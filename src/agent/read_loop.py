"""Short read-only agent run for side features (item questions, Tell / Ask).

Same pattern as Lookout's ``_call_model`` (src/lookout/core.py): the real agent loop with a child turn
contract offering exactly ``tools``, the read-only denylist (manage_* tools limited to read actions, no shell,
no children, nobody to ask), a ``RequestAuthority`` granting only those tools, and the trust gate armed when the
prompt already holds outside content. Every call goes through the normal tool gate; nothing calls an impl.
File tools need ``workspace`` (read-only there); without one they are not offered.

-> {"text", "calls", "untrusted", "model", "tools": [{"tool", "command", "ok"}]}. ``untrusted`` = any tool
result was outside content (fail closed: unknown counts as outside).
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from contextlib import aclosing, nullcontext
from typing import Any, Callable, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

# never offered here, whatever ``tools`` says
NEVER = frozenset({"ask_lookout", "delegate_task", "lead_workers", "ask_user", "propose_plan",
                   "web_search", "web_fetch", "bash", "python"})


class ReadLoopError(RuntimeError):
    """No model (``status`` 503), provider failure or cut-off answer (502)."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def offered_tools(tools: Iterable[str], workspace: Optional[str]) -> List[str]:
    """``tools`` minus never-offered ones; file tools only with a workspace."""
    from src.constants import ITEM_READ_WORKSPACE_TOOLS
    out: List[str] = []
    for t in tools:
        t = str(t)
        if t in NEVER or t in out or (t in ITEM_READ_WORKSPACE_TOOLS and not workspace):
            continue
        out.append(t)
    return out


def disabled_tools(tools: Iterable[str]) -> set:
    from src.trust.security import read_only_disabled_tools
    out = read_only_disabled_tools(tuple(tools))
    out |= set(NEVER)
    return out


def _untrusted(event: Dict[str, Any]) -> bool:
    from src.lookout.core import tool_event_untrusted
    return tool_event_untrusted(event)


async def run_read_only(owner: Any, messages: List[Dict[str, Any]], *, tools: Iterable[str],
                        session_id: str = "", workspace: Optional[str] = None, role: str = "utility",
                        max_rounds: int, max_tool_calls: int, timeout: float, untrusted: bool,
                        model_wait: str = "slots", background: bool, max_tokens: int = 1500,
                        purpose: str = "", on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
                        thinking_mode: Optional[str] = "off") -> Dict[str, Any]:
    """One read-only run on ``role``'s model (see module doc). ``session_id`` = id the run is filed under
    (a stand-in when empty; never a chat's turn). ``on_event`` gets each ``tool_start`` / ``tool_output``.
    ``background``: model sharing consumer + automation-run wait (as ``role_call``). ``thinking_mode``: "off",
    "on", or None = the model's own setting (per-model thinking settings)."""
    from src.agent.loop import stream_agent_loop
    from core.sse import iter_events
    from src.models.endpoints import resolve_endpoint
    from src.models.side_call import missing_model_message
    from src.tools.impl.delegate import child_contract
    from src.tools.runtime.authority import OperationGrant, RequestAuthority, _owner
    from src.vault import history as vault_history
    url, mdl, hdrs = resolve_endpoint(role, owner=owner or None)
    if not url or not mdl:
        raise ReadLoopError(missing_model_message(role), 503)
    workspace = workspace or None
    offered = offered_tools(tools, workspace)
    contract, kept, _dropped = child_contract(offered)
    run_id = "read-" + uuid.uuid4().hex[:10]
    sid = str(session_id or run_id)
    authority = None
    if contract is not None:
        authority = RequestAuthority(run_id, _owner(owner), sid, workspace or "",
                                     tuple(OperationGrant(n) for n in sorted(set(kept))))
    disabled = disabled_tools(kept)
    if background:
        from src.models.interactive_gate import automation_model_wait_info, started_automation_run
        from src.models.sharing import model_consumer, wait_mode
        outer = automation_model_wait_info() or {}
        mode = "never" if outer.get("mode") == "never" or model_wait == "never" else wait_mode("background")
        gate, consumer = started_automation_run(model_wait=mode, on_wait=outer.get("on_wait")), \
            model_consumer("background")
    else:
        gate, consumer = nullcontext(), nullcontext()
    if purpose:
        from src.models import time_ledger
        span = time_ledger.purpose(purpose)
    else:
        span = nullcontext()
    parts: List[tuple] = []
    final_text: Optional[str] = None
    failure, reason, cut = "", "", False
    calls = 0
    seen_untrusted = False
    used: List[Dict[str, Any]] = []
    with gate, consumer, span, vault_history.actor("agent", job=run_id, reason="Item check"):
        async with asyncio.timeout(timeout):
            stream = stream_agent_loop(
                url, mdl, messages, headers=hdrs, max_tokens=max_tokens,
                max_rounds=max_rounds, max_tool_calls=max_tool_calls,
                session_id=sid, owner=owner, disabled_tools=disabled, workspace=workspace,
                turn_contract=contract, request_authority=authority,
                review_source="item check", suppress_skills=True,
                workload="background" if background else "foreground", thinking_mode=thinking_mode,
                external_untrusted_context_seen=bool(untrusted),
            )
            async with aclosing(stream) as events:
                async for chunk in events:
                    for ev in iter_events(chunk):
                        data = ev.payload
                        if data is None or ev.is_error:
                            continue
                        kind = data.get("type")
                        if kind in ("tool_start", "tool_output") and on_event is not None:
                            try:
                                on_event(data)
                            except Exception:
                                logger.debug("read loop event hook failed", exc_info=True)
                        if kind == "tool_output":
                            calls += 1
                            seen_untrusted = seen_untrusted or _untrusted(data)
                            code = data.get("exit_code")
                            used.append({"tool": str(data.get("tool") or ""),
                                         "command": str(data.get("command") or "")[:200],
                                         "ok": code in (None, 0) and not data.get("blocked")
                                         and not data.get("error")})
                        elif kind == "final_response":
                            final_text = str(data.get("content") or "")
                            failure = ("failed" if data.get("failed") is True else
                                       "cut_off" if data.get("cut_off") is True else "")
                            reason = str(data.get("reason") or reason or "")
                        elif kind == "server_check" and any(
                                isinstance(n, dict) and n.get("kind") == "cut_off" for n in data.get("notes") or []):
                            cut = True
                        elif kind == "agent_terminal":
                            fail = (data.get("data") or {}).get("failure") or {}
                            reason = str(fail.get("reason") or fail.get("message") or reason or "")
                        elif "delta" in data and data.get("thinking") is not True:
                            parts.append((data.get("round"), str(data.get("delta") or "")))
    rounds = [r for r, _ in parts if isinstance(r, int)]
    last = max(rounds) if rounds else None
    text = final_text if final_text is not None else "".join(
        t for r, t in parts if last is None or r == last or not isinstance(r, int))
    if failure == "failed":
        raise ReadLoopError(" ".join((reason or final_text or "").split()) or "the model provider failed")
    if failure == "cut_off":
        raise ReadLoopError("the model provider failed mid-answer")
    if cut:
        raise ReadLoopError(f"the answer hit the reply limit ({max_tokens} tokens)")
    return {"text": text, "calls": calls, "untrusted": seen_untrusted, "model": mdl, "tools": used}
