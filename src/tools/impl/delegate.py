"""``delegate_task``, hand work to sub-agent.

Subset within parent's executable tools; parent's authority and approval gate.
Refuses unless parent loop binds :data:`DELEGATE_RUN`.
"""
from __future__ import annotations

import asyncio
import json
from core.sse import iter_events
import logging
import time
from contextlib import aclosing
from contextvars import ContextVar
from typing import Any, Awaitable, Callable, Optional

from src.tools.utils import invalid_args, tool_args, tool_err

from src.constants import (
    DELEGATE_MAX_DEPTH, DELEGATE_MAX_ROUNDS, DELEGATE_MAX_TOKENS, DELEGATE_MAX_TOOL_CALLS,
    DELEGATE_PROGRESS_LINES, DELEGATE_TASK_MAX_CHARS,
    DELEGATE_TIMEOUT_SECONDS, DELEGATED_TASK_HEAD, HELPER_ONLY_TOOLS, PLAN_TOOLS,
)

logger = logging.getLogger(__name__)

TOOL_NAME = "delegate_task"
# Never handed down
NEVER_DELEGATED = frozenset({TOOL_NAME, "ask_user", "propose_plan",
                             "schedule_wakeup",
                             "ask_lookout",  # Never in sub-agents
                             # the talk with the user and other chats is the main agent's; another model's view
                             # would start work nobody follows
                             "send_user", "create_session", "send_to_session", "chat_with_model",
                             "update_goal"}) | PLAN_TOOLS  # the plan and its ticks are the main agent's

DELEGATE_RUN: ContextVar[Optional[dict]] = ContextVar("delegate_run", default=None)
_DEPTH: ContextVar[int] = ContextVar("delegate_depth", default=0)

SUBAGENT_BRIEF = (
    "You are a sub-agent working for the main assistant. Do only the task below, "
    "with the tools you have. Don't ask the user anything; if something needs the "
    "user (an approval, a choice), stop and say so. Finish with a short summary: "
    "what you did, what you found, and every change you made (names or ids)."
)


def delegation_depth() -> int:
    return _DEPTH.get()


def in_delegated_run() -> bool:
    return _DEPTH.get() > 0


def parent_mode(run: Optional[dict] = None) -> str:
    """Restricted mode of the turn starting a helper; "" = none known. The child gets the same
    limits; this names them on its row / card."""
    from src.constants import INHERITED_MODE_PLAN
    from src.trust.security import inherited_mode, is_ask
    run = run if run is not None else DELEGATE_RUN.get()
    if run and run.get("plan_mode") and not is_ask(run.get("disabled")):
        return INHERITED_MODE_PLAN
    denied = set((run or {}).get("disabled") or ())
    try:
        from src.tools.runtime.authority import active_request_authority
        authority = active_request_authority()
        denied |= set(getattr(authority, "denied", None) or ())
    except Exception:
        logger.debug("parent authority not read", exc_info=True)
    return inherited_mode(denied)


def _error(message: str) -> dict:
    return tool_err(message, trust="own")


def _invalid(message: str) -> dict:
    return invalid_args(message)


def _names(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [part for part in value.replace(";", ",").split(",")]
    if not isinstance(value, (list, tuple, set)):
        return []
    out = []
    for item in value:
        name = str(item or "").strip()
        if name and name not in out:
            out.append(name)
    return out


def _context_text(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return "\n\n".join(str(item).strip() for item in value if str(item or "").strip())
    return str(value or "").strip()


def _canonical(name: str) -> str:
    try:
        from src.tools.turn_contract import canonical_tool
        return canonical_tool(name)
    except Exception:
        return name


def parent_executable_tools(run: dict) -> frozenset[str]:
    """Tools parent may execute; sub-agent ceiling."""
    from src.tools.turn_contract import active_turn_contract
    contract = active_turn_contract()
    if contract is not None:
        names = set(contract.executable)
    else:
        from src.tools.types import TOOL_TAGS
        names = set(TOOL_TAGS)
    names -= HELPER_ONLY_TOOLS
    disabled = set(run.get("disabled") or ())
    policy = run.get("tool_policy")
    # Child runs under parent's authority (inherited: grants only); never offer what it refuses
    from src.tools.runtime.authority import active_request_authority, grants_tool
    authority = active_request_authority()
    allowed = set()
    for name in names:
        if name in disabled or _canonical(name) in disabled or name in NEVER_DELEGATED:
            continue
        if authority is not None and (not grants_tool(authority, _canonical(name)) or (
                authority.disable_mcp and name.startswith("mcp__"))):
            continue
        try:
            if policy is not None and policy.blocks(name):
                continue
        except Exception:
            continue
        allowed.add(name)
    return frozenset(allowed)


def _schema_for(name: str, contract) -> Optional[dict]:
    if contract is not None:
        raw = (getattr(contract, "inventory_json", None) or {}).get(name)
        if raw:
            return json.loads(raw)
        for schema in contract.schemas():
            if (schema.get("function") or {}).get("name") == name:
                return schema
    from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    for schema in FUNCTION_TOOL_SCHEMAS:
        if (schema.get("function") or {}).get("name") == name:
            return json.loads(json.dumps(schema))
    return None


def child_contract(tools: list[str], *, requestable=None, own: tuple = ()):
    """``(contract, kept, dropped)`` offering exactly ``tools`` (plus ``own``, a helper's own tools), its tools[]
    fixed for the child's life.

    ``requestable`` + model-mode parent -> model-mode contract.
    """
    from types import MappingProxyType
    from src.tools.turn_contract import TurnContract, _families_for_tool, active_turn_contract
    parent = active_turn_contract()
    model = bool(requestable is not None and parent is not None and parent.selection_mode == "model"
                 and "request_tools" in set(requestable))
    tools = [*tools, *(t for t in own if t not in tools)]
    if model:
        # Later grants stay out of tools[]: they are called through use_tool
        tools = [*tools, *(t for t in ("request_tools", "use_tool") if t not in tools
                           and (t == "request_tools" or t in set(requestable)))]
    schemas, kept, dropped = [], [], []
    for name in tools:
        schema = _schema_for(name, parent)
        if schema is None:
            dropped.append(name)
            continue
        schemas.append(schema)
        kept.append(name)
    if not set(kept) - set(own):
        return None, kept, dropped
    families: set[str] = set()
    for name in kept:
        families |= set(_families_for_tool(name))
    if model:
        inventory = {}
        for name in set(requestable) | set(kept):
            schema = _schema_for(name, parent)
            if schema is not None:
                inventory[name] = json.dumps(schema, sort_keys=True)
        contract = TurnContract(
            capabilities=frozenset(families), required=frozenset(), offered=frozenset(kept),
            executable=frozenset(inventory), unavailable=frozenset(),
            schema_json=tuple(inventory[n] for n in kept), selection_mode="model",
            inventory_json=MappingProxyType(inventory),
        )
        contract.fix_array()
        from src.mcp_host.chat_servers import child_view
        contract.set_mcp(child_view(parent.mcp, kept))
        return contract, kept, dropped
    contract = TurnContract(
        capabilities=frozenset(families), required=frozenset(), offered=frozenset(kept),
        executable=frozenset(kept), unavailable=frozenset(),
        schema_json=tuple(json.dumps(schema) for schema in schemas),
    )
    contract.fix_array()
    return contract, kept, dropped


def _is_change(tool: str, command: Any) -> bool:
    from src.trust.capabilities import ToolEffect, capabilities_for_action
    reads = {ToolEffect.READ_PUBLIC, ToolEffect.READ_WORKSPACE, ToolEffect.READ_PRIVATE,
             ToolEffect.BROKERED_NETWORK_READ, ToolEffect.USER_INTERACTION}
    try:
        effects = capabilities_for_action(tool, command).effects
    except Exception:
        return True
    return bool(set(effects) - reads)


def _rounds(value: Any) -> int:
    """Bad max_rounds -> default."""
    try:
        return max(1, min(int(value or DELEGATE_MAX_ROUNDS), DELEGATE_MAX_ROUNDS))
    except (TypeError, ValueError):
        return DELEGATE_MAX_ROUNDS


def _short(text: Any, limit: int = 160) -> str:
    from core.text_clip import clip
    return clip(text, limit, flat=True)


def resolve_child_model(run: dict, owner, model_choice: str = "default") -> tuple:
    """(url, model, headers): parent's, or utility role for ``fast``."""
    url, model, headers = run.get("endpoint_url"), run.get("model"), run.get("headers")
    if model_choice == "fast":
        try:
            from src.models.endpoints import resolve_endpoint
            util_url, util_model, util_headers = resolve_endpoint("utility", owner=owner)
            if util_url and util_model:
                url, model, headers = util_url, util_model, util_headers
        except Exception:  # noqa: BLE001
            logger.debug("delegate_task: utility model not resolvable", exc_info=True)
    return url, model, headers


async def run_subagent(*, task: str, tools: list[str], run: dict, owner, session_id,
                       model_choice: str = "default", max_rounds: Optional[int] = DELEGATE_MAX_ROUNDS,
                       progress_cb: Optional[Callable[[dict], Awaitable[None]]] = None,
                       stop_event: Optional[asyncio.Event] = None,
                       on_event: Optional[Callable[[str, dict], None]] = None,
                       keep_held: bool = False, exact_approval=None,
                       extra_messages: Optional[list] = None, endpoint: Optional[tuple] = None,
                       max_tool_calls: int = DELEGATE_MAX_TOOL_CALLS,
                       timeout_s: Optional[float] = None, contract=None, brief: str = "",
                       helper_run: bool = False, agent_id: str = "",
                       max_tokens: int = DELEGATE_MAX_TOKENS, keeper=None, resume_messages: Optional[list] = None,
                       authority=None) -> dict:
    """Run sub-agent, collect what it did. Returns plain dict. A chat's helper (``keeper``) has no step, time or
    call limit; ``resume_messages`` + ``authority``: it goes on from its saved request with re-checked rights.

    ``report`` = "model" / "wrapup" / "steps" / "held" / "".
    """
    from src.tools.runtime.journal import adopt_child_actions, collect_child_journals, current_journal

    if contract is not None:
        kept, dropped = sorted(contract.offered), []
    else:
        contract, kept, dropped = child_contract(tools)
    if contract is None:
        return {"error": "none of the requested tools can be given to a sub-agent", "dropped": dropped}

    url, model, headers = endpoint if endpoint else resolve_child_model(run, owner, model_choice)
    if not url or not model:
        return {"error": "no model available for the sub-agent"}
    timeout_s = None if keeper is not None else float(timeout_s or DELEGATE_TIMEOUT_SECONDS)

    review_context: list = []
    try:
        from src.trust.approvals.reviewer import review_messages
        review_context = review_messages(run.get("parent_messages") or [], limit=8000)
    except Exception:  # noqa: BLE001
        logger.debug("delegate_task: parent conversation not available", exc_info=True)
    messages = [{"role": "user", "content": (brief or SUBAGENT_BRIEF) + DELEGATED_TASK_HEAD + task,
                 "metadata": {"delegated_task": True, "review_context": review_context}}]
    if contract.selection_mode == "model":
        from src.tools.request import catalog_text
        catalog = catalog_text(contract)
        if catalog:
            messages.insert(0, {"role": "system", "content": catalog})
    from src.trust.prompt_security import UNTRUSTED_CONTEXT_POLICY
    messages.insert(0, {"role": "system", "content": UNTRUSTED_CONTEXT_POLICY})
    messages.extend(extra_messages or ())
    disabled = set(run.get("disabled") or ()) | set(NEVER_DELEGATED)
    try:
        from src.trust.security import run_denied_tools
        disabled |= run_denied_tools(owner)
    except Exception:  # noqa: BLE001
        logger.debug("delegate_task: account denials not read", exc_info=True)
    if keeper is not None:
        disabled -= HELPER_ONLY_TOOLS
    steps: list[str] = []
    calls: list[dict] = []
    held_ids: list[str] = []
    held: list[dict] = []
    parts: list[str] = []
    tail: list[str] = []
    thinking_tail: list[str] = []
    evidence: list[dict] = []
    state = {"final_text": None, "status": "", "stopped": "", "error": "", "stand_in": False,
             "cut_off": False, "rounds": 0, "unreachable": False}
    started = time.monotonic()

    async def progress():
        if progress_cb is None:
            return
        try:
            await progress_cb({
                "message": "Sub-agent working",
                "tail": "\n".join(steps[-DELEGATE_PROGRESS_LINES:]),
                "elapsed_s": int(time.monotonic() - started),
            })
        except Exception:  # noqa: BLE001
            pass

    def note(kind: str, data: dict) -> None:
        if on_event is None:
            return
        try:
            on_event(kind, data)
        except Exception:  # noqa: BLE001
            logger.debug("sub-agent progress callback failed", exc_info=True)

    from src.agent.loop import stream_agent_loop
    parent_journal = current_journal()
    depth_token = _DEPTH.set(_DEPTH.get() + 1)
    from uuid import uuid4
    from src.models.conversation import key_for, own_conversation
    own_key = key_for(session_id, agent_id or uuid4().hex[:12])

    async def consume(stream) -> None:
        async with aclosing(stream) as events:
            async for chunk in events:
                for ev in iter_events(chunk):
                    if ev.is_error:
                        state["error"] = _short(ev.error_text, 300)
                        state["unreachable"] |= bool((ev.payload or {}).get("unreachable"))
                        continue
                    data = ev.payload
                    if data is None:
                        continue
                    kind = data.get("type")
                    if isinstance(data.get("round"), int) and data["round"] > state["rounds"]:
                        state["rounds"] = data["round"]
                    if kind in ("tool_start", "tool_output"):
                        tail.clear()
                        thinking_tail.clear()
                    if kind == "tool_start":
                        steps.append(f"> {data.get('tool')}: {_short(data.get('command'), 90)}")
                        note("tool_start", data)
                        await progress()
                    elif kind == "tool_output" and data.get("waiting"):
                        note("tool_output", data)
                    elif kind == "tool_output":
                        is_held = bool(data.get("ask_user") or data.get("approval_required"))
                        ask = data.get("ask_user")
                        if isinstance(ask, dict) and ask.get("approval_id"):
                            held_ids.append(str(ask["approval_id"]))
                            held.append({"approval_id": str(ask["approval_id"]), "tool": str(data.get("tool") or ""),
                                         "command": data.get("command"), "card": ask})
                        failed = bool(data.get("error")) or data.get("exit_code") not in (0, None)
                        if data.get("firsthand"):
                            # Read untrusted source first-hand
                            state["firsthand"] = True
                        calls.append({"tool": str(data.get("tool") or ""),
                                      "command": data.get("command"),
                                      "held": is_held, "failed": failed and not is_held,
                                      "output": _short(data.get("output") or data.get("error"), 200)})
                        st = "needs approval" if is_held else ("failed" if failed else "done")
                        steps.append(f"  {data.get('tool')}: {st}")
                        evidence.append({"tool": str(data.get("tool") or ""), "command": data.get("command"),
                                         "state": st, "output": str(data.get("output") or data.get("error") or "")})
                        if not is_held:
                            try:
                                from src.automations import run_changes as _run_changes
                                _run_changes.note_helper(data, run.get("helper_number"))
                            except Exception:  # noqa: BLE001
                                logger.debug("helper change record failed", exc_info=True)
                        note("tool_output", data)
                        await progress()
                    elif kind == "loop_breaker_triggered" and data.get("final"):
                        state["stopped"] = state["stopped"] or str(data.get("message") or "it repeated itself")
                    elif kind == "budget_exceeded":
                        state["stopped"] = state["stopped"] or "tool-call budget reached"
                    elif kind == "completion_decision":
                        state["status"] = str((data.get("data") or {}).get("status") or state["status"])
                    elif kind == "final_response":
                        state["final_text"] = str(data.get("content") or "")
                        state["stand_in"] = data.get("failed") is True
                        state["cut_off"] = data.get("cut_off") is True
                    elif "delta" in data and data.get("thinking") is not True:
                        parts.append(str(data.get("delta") or ""))
                        tail.append(str(data.get("delta") or ""))
                        note("delta", data)
                    elif "delta" in data:
                        thinking_tail.append(str(data.get("delta") or ""))
                        note("thinking", data)
                    elif kind in ("agent_step", "tool_progress", "steer_taken", "compacted"):
                        note(kind, data)

    from contextlib import nullcontext
    from src.agent.helper_work import KEEPER
    from src.tools.runtime.authority import (active_request_authority, bind_request_authority,
                                             replace_active_authority, with_run_tool)
    authority = authority or active_request_authority()
    keeper_token = KEEPER.set(keeper)
    try:
        with (collect_child_journals() as children, own_conversation(own_key, chat_waits=not helper_run),
              bind_request_authority(authority) if authority is not None else nullcontext()):
            if keeper is not None and authority is not None:
                for own in HELPER_ONLY_TOOLS:
                    replace_active_authority(with_run_tool(active_request_authority(), own))
            stream = stream_agent_loop(
                url, model, messages, headers=headers,
                max_tokens=max_tokens,
                max_rounds=(None if keeper is not None else max(1, int(max_rounds or DELEGATE_MAX_ROUNDS))),
                max_tool_calls=max_tool_calls,
                session_id=session_id, owner=owner,
                disabled_tools=disabled,
                tool_policy=run.get("tool_policy"),
                workspace=run.get("workspace"),
                turn_contract=contract,
                plan_mode=bool(run.get("plan_mode")),
                delegated_credential=bool(run.get("delegated_credential")),
                external_untrusted_context_seen=bool(run.get("external_untrusted")),
                client_runtime_context=dict(run.get("client_runtime_context") or {}),
                unattended_tools=run.get("unattended_tools"),
                approval_rules=run.get("approval_rules"),
                review_source=run.get("review_source") or "chat",
                thinking_mode=run.get("thinking_mode"),
                reasoning_effort=run.get("reasoning_effort"),
                suppress_skills=True,
                _parent_run_id=getattr(parent_journal, "run_id", None) or "delegate",
                _is_teacher_run=True,
                exact_approval=exact_approval,
                resume_messages=resume_messages,
            )
            worker = asyncio.ensure_future(consume(stream))
            waiters = {worker}
            stop_waiter = None
            if stop_event is not None:
                stop_waiter = asyncio.ensure_future(stop_event.wait())
                waiters.add(stop_waiter)
            try:
                done, _pending = await asyncio.wait(waiters, timeout=timeout_s,
                                                    return_when=asyncio.FIRST_COMPLETED)
                if worker not in done:
                    worker.cancel()
                    try:
                        await worker
                    except (asyncio.CancelledError, Exception):
                        pass
                    if stop_waiter is not None and stop_waiter in done:
                        state["stopped"] = "stopped"
                    else:
                        state["stopped"] = f"time budget ({int(timeout_s)}s) reached"
                else:
                    exc = worker.exception()
                    if exc is not None and not isinstance(exc, asyncio.CancelledError):
                        state["error"] = state["error"] or _short(str(exc) or type(exc).__name__, 300)
            finally:
                if stop_waiter is not None and not stop_waiter.done():
                    stop_waiter.cancel()
                if not worker.done():
                    worker.cancel()
        if not helper_run:
            adopt_child_actions(parent_journal, children)
    finally:
        KEEPER.reset(keeper_token)
        _DEPTH.reset(depth_token)
        if held_ids and not keep_held:
            try:
                from src.tools.approvals import tool_approval_store
                tool_approval_store.discard(held_ids, owner=owner)
            except Exception:  # noqa: BLE001
                logger.debug("delegate_task: held approvals not discarded", exc_info=True)

    final_text, stopped, error = state["final_text"], state["stopped"], state["error"]
    summary = (final_text if final_text is not None else "".join(parts)).strip()
    try:
        from src.tools.parsing import strip_tool_blocks
        summary = strip_tool_blocks(summary).strip()
    except Exception:  # noqa: BLE001
        pass
    summary = _report_text(summary)
    if state["stand_in"]:
        error, summary = error or _short(summary, 300) or "the model provider failed", ""
        stopped = stopped or "the model failed"
    elif state["cut_off"] and summary:
        stopped = stopped or "the model failed mid-answer"
    if state["status"] == "exhausted" and not stopped:
        stopped = "round budget reached"
    report = "model" if summary else ""
    tail_text = _report_text("".join(tail))
    if tail_text.startswith(LOOP_STAND_INS):
        tail_text = ""
    if not tail_text and summary and not summary.startswith(LOOP_STAND_INS) and not _echoes_output(summary, evidence):
        tail_text = summary
    user_stopped = stop_event is not None and stop_event.is_set()
    if tail_text and evidence and tail_text != summary:
        summary, report = tail_text, "model"
    lost_host = keeper is not None and bool(state["unreachable"] or state["stand_in"] or state["cut_off"])
    if held and keep_held and not user_stopped:
        report = "held"
    elif lost_host:
        report = ""
    elif not tail_text and (evidence or not summary):
        thinking = _report_text("".join(thinking_tail))
        summary, report = "", ""
        if not user_stopped:
            summary = await _wrap_up(task=task, brief=brief or SUBAGENT_BRIEF, evidence=evidence,
                                     thinking=thinking, endpoint=(url, model, headers),
                                     why=stopped or error or "")
            report = "wrapup" if summary else ""
        if not summary and (evidence or thinking or not error):
            summary, report = _steps_report(evidence, thinking, stopped or error), "steps"
        if summary:
            note("report", {"text": summary, "source": report})
    no_answer = not evidence and not error and not tail_text and summary.startswith(LOOP_STAND_INS)
    if no_answer:
        error, summary, report = _short(summary, 300), "", ""
    return {
        "summary": summary, "tools": kept, "dropped": dropped,
        "calls": calls, "status": state["status"], "stopped": stopped, "error": error,
        "model": model, "held": held, "rounds": state["rounds"], "steps": steps,
        "journals": list(children) if helper_run else [], "report": report,
        "outside_content": bool(state.get("firsthand")), "model_failed": lost_host, "no_answer": no_answer,
    }


LOOP_STAND_INS = ("No answer: ", "No answer. These steps failed",
                  "I gathered some search results but couldn't pull a clean answer",
                  "The model returned an empty response")


def _echoes_output(text: str, evidence: list) -> bool:
    """Empty-answer fallback echoes tool output."""
    key = " ".join(str(text or "").split())
    return any(key and key in " ".join(str(ev.get("output") or "").split()) for ev in evidence)


def _report_text(text: str) -> str:
    """Visible answer text only."""
    try:
        from src.tools.parsing import strip_tool_blocks
        text = strip_tool_blocks(text)
    except Exception:  # noqa: BLE001
        pass
    try:
        from src.models.text_helpers import strip_helper_reply
        text = strip_helper_reply(text)
    except Exception:  # noqa: BLE001
        pass
    return str(text or "").strip()


REPORT_FORMAT = ("Findings: what you found or did, the answer first.\n"
                 "Evidence: the ids, paths, names, URLs and numbers it rests on; every change you made.\n"
                 "Not done: what is left, failed or needs the user (omit when nothing).")

WRAPUP_ASK = ("You ended without your report. Do not call tools. Write the report now from the steps above, "
              "in this format:\n" + REPORT_FORMAT + "\nSay plainly where the evidence is incomplete.")


def _evidence_text(evidence: list, budget: int) -> str:
    """Calls oldest first; newest kept within ``budget`` chars."""
    lines: list[str] = []
    used = 0
    for i, ev in enumerate(reversed(evidence)):
        out = ev.get("output") or ""
        per = max(300, budget // max(1, min(len(evidence), 12)))
        line = (f"{len(evidence) - i}. {ev.get('tool')}: {_short(ev.get('command'), 300)} -> {ev.get('state')}\n"
                + (out if len(out) <= per else out[:per] + f"\n[{len(out) - per} more characters]"))
        if used + len(line) > budget and lines:
            lines.append(f"[{len(evidence) - i} earlier steps not shown]")
            break
        lines.append(line)
        used += len(line)
    return "\n\n".join(reversed(lines))


async def _wrap_up(*, task: str, brief: str, evidence: list, thinking: str, endpoint: tuple, why: str) -> str:
    """One tool-less call for missing report. "" on failure."""
    from src.constants import (HELPER_WRAPUP_EVIDENCE_CHARS, HELPER_WRAPUP_TIMEOUT_SECONDS,
                               HELPER_WRAPUP_TOKENS)
    url, model, headers = endpoint
    body = brief + DELEGATED_TASK_HEAD + task + "\n\n"
    body += ("Your steps and their results (oldest first):\n" + _evidence_text(evidence, HELPER_WRAPUP_EVIDENCE_CHARS)
             if evidence else "You made no tool calls.")
    if thinking:
        body += "\n\nYour last notes (your own reasoning; check it against the results):\n" + thinking[-3000:]
    if why:
        body += f"\n\nThe run ended early: {why}."
    body += "\n\n" + WRAPUP_ASK
    try:
        from src.models.llm_core import helper_llm_call_async
        raw = await asyncio.wait_for(helper_llm_call_async(
            url, model, [{"role": "user", "content": body}], answer_tokens=HELPER_WRAPUP_TOKENS,
            headers=headers, temperature=0.2, timeout=HELPER_WRAPUP_TIMEOUT_SECONDS, max_retries=1),
            timeout=HELPER_WRAPUP_TIMEOUT_SECONDS + 10)
    except Exception:  # noqa: BLE001
        logger.info("sub-agent wrap-up call failed", exc_info=True)
        return ""
    return _report_text(raw)


def _steps_report(evidence: list, thinking: str, why: str) -> str:
    """last-resort report, never empty."""
    head = "No report from the sub-agent" + (f" ({why})" if why else "") + "; Outis listed its steps instead."
    lines = [head]
    if evidence:
        lines.append(f"Steps ({len(evidence)}):")
        shown = evidence[-30:]
        if len(evidence) > len(shown):
            lines.append(f"- ({len(evidence) - len(shown)} earlier steps not listed)")
        for ev in shown:
            out = _short(ev.get("output"), 400)
            lines.append(f"- {ev.get('tool')}: {_short(ev.get('command'), 160)} -> {ev.get('state')}"
                         + (f": {out}" if out else ""))
    else:
        lines.append("It made no tool calls.")
    if thinking:
        lines.append("Its last reasoning (unchecked): " + _short(thinking, 1200))
    return "\n".join(lines)


def problem_lines(result: dict) -> list[tuple[str, str]]:
    """(note kind, line) for stop / error / failed calls / tools not given; worst first."""
    out: list[tuple[str, str]] = []
    if result.get("stopped"):
        out.append(("lost", "Stopped early: " + str(result["stopped"]) + "; the work may be unfinished."))
    if result.get("error"):
        out.append(("lost", "Error: " + str(result["error"])))
    failed = [c for c in result.get("calls") or [] if c.get("failed")]
    if failed:
        out.append(("lost", f"{len(failed)} call(s) failed (listed below)."))
    if result.get("dropped"):
        out.append(("changed", "Not available to the sub-agent: " + ", ".join(result["dropped"]) + "."))
    return out


def outcome_of(result: dict) -> tuple[str, str]:
    """(outcome, reason) from stopped / error keys; failed when nothing came back."""
    if not result.get("summary") and not result.get("calls"):
        return "failed", "no result"
    if result.get("stopped"):
        return "partial", "stopped: " + _short(result["stopped"], 80)
    if result.get("error"):
        return "partial", "ended with an error"
    return "ok", ""


NO_CHANGES = "The sub-agent made no changes."


def _render(result: dict, *, problems_first: bool = True) -> str:
    """Report text. ``problems_first``: stop / error lines lead (stored helper text); else the caller notes them."""
    lines = [line for _kind, line in problem_lines(result)] if problems_first else []
    lines.append("Sub-agent summary (written by the sub-agent; reference, check before relying on it):")
    lines.append(result.get("summary") or "(the sub-agent gave no summary)")
    calls = result.get("calls") or []
    changes = [c for c in calls if not c["held"] and not c["failed"] and _is_change(c["tool"], c["command"])]
    held = [c for c in calls if c["held"]]
    failed = [c for c in calls if c["failed"]]
    if changes:
        lines.append("\nChanges made by the sub-agent:")
        lines += [f"- {c['tool']}: {_short(c['command'], 200)}" for c in changes]
    else:
        lines.append("\n" + NO_CHANGES)
    if held:
        lines.append("\nNot run, needs the user's approval (call these yourself so the user can approve them):")
        lines += [f"- {c['tool']}: {_short(c['command'], 200)}" for c in held]
    if failed:
        lines.append("\nFailed calls:")
        lines += [f"- {c['tool']}: {c['output']}" for c in failed]
    reads = len(calls) - len(changes) - len(held) - len(failed)
    lines.append(f"\nTool calls: {len(calls)} ({max(reads, 0)} reads). Tools given: {', '.join(result.get('tools') or [])}.")
    return "\n".join(lines)


def resolve_tools(args: dict, run: dict) -> tuple[list[str], list[str], str]:
    """(tools, refused, error): requested within parent executable."""
    executable = parent_executable_tools(run)
    requested = [n for n in _names(args.get("tools")) if n not in HELPER_ONLY_TOOLS]  # every helper has them
    if not requested:
        from src.tools.turn_contract import active_turn_contract
        contract = active_turn_contract()
        if contract is None:
            return [], [], "Name the tools the sub-agent needs in tools (e.g. [\"web_search\", \"read_file\"])."
        requested = sorted(n for n in contract.offered if n not in NEVER_DELEGATED)
    tools, refused = [], []
    for name in requested:
        match = name if name in executable else next(
            (t for t in executable if _canonical(t) == _canonical(name)), None)
        if match is None:
            refused.append(name)
        elif match not in tools:
            tools.append(match)
    if not tools:
        return [], refused, ("None of the requested tools can be given to a sub-agent"
                             + (f" (not available in this turn: {', '.join(refused)})" if refused else "") + ".")
    return tools, refused, ""


def task_text(args: dict) -> str:
    task = str(args.get("task") or "").strip()
    context = _context_text(args.get("context"))
    if task and context:
        task += "\n\nContext from the main assistant (reference):\n" + context
    if len(task) > DELEGATE_TASK_MAX_CHARS:
        task = task[:DELEGATE_TASK_MAX_CHARS] + "\n[task text cut at the size limit]"
    return task


ACTIONS = ("spawn", "status", "wait", "steer", "continue", "stop", "result", "retry")
_ACTION_ALIASES = {"run": "spawn", "start": "spawn", "new": "spawn", "list": "status", "check": "status",
                   "cancel": "stop", "get": "result", "show": "result", "rerun": "retry", "again": "retry", "resume": "continue", "answer": "steer",
                   "message": "steer"}


def _action(args: dict) -> str:
    raw = str(args.get("action") or "").strip().lower().replace("-", "_")
    return _ACTION_ALIASES.get(raw, raw) or "spawn"


def _truthy(value: Any) -> bool:
    return value is True or str(value or "").strip().lower() in {"true", "1", "yes"}


async def do_delegate_task(content: Any, *, owner=None, session_id=None,
                           progress_cb: Optional[Callable[[dict], Awaitable[None]]] = None) -> dict:
    try:
        args = tool_args(content, text_key="task", fallback=lambda text: {"task": text})
    except ValueError as exc:
        return _invalid(str(exc))
    action = _action(args)
    if action not in ACTIONS:
        return _invalid(f"Unknown action {action!r}; use one of {', '.join(ACTIONS)}.")
    if _DEPTH.get() >= DELEGATE_MAX_DEPTH:
        return _error("A sub-agent can't delegate again; do the work yourself.")
    from src.agent.subagents import current_helper
    if current_helper() is not None:
        return _error("Helpers can't start helpers; do the work yourself, or say in your report what is needed.")
    run = DELEGATE_RUN.get()
    if run is None:
        return _error("delegate_task only works inside an agent turn")
    chat_turn = bool(session_id) and run.get("review_source") in (None, "chat")
    automation_turn = bool(session_id) and run.get("review_source") == "automation"
    if action != "spawn":
        if not chat_turn:
            return _error("Helpers are controlled only in chats; here delegate_task runs a helper to the end "
                          "(action=spawn).")
        from src.agent import subagents
        return await subagents.control(action, args, owner=owner, session_id=session_id, run=run)

    task = task_text(args)
    if not task and (args.get("plan_step") in (None, "") or not chat_turn):
        return _invalid("delegate_task needs `task`: what the helper should do and report (or plan_step=[N]).")
    if chat_turn or automation_turn:
        from src.agent import subagents
        return await subagents.spawn(args, run=run, owner=owner, session_id=session_id,
                                        background=chat_turn and not _truthy(args.get("wait")),
                                        progress_cb=progress_cb, automation=automation_turn)
    if not task:
        plan, step_text = None, ""
        if chat_turn:
            from src.agent.subagents import _plan_step_task
            plan, step_text, err = _plan_step_task(owner, session_id, args.get("plan_step"))
            if err:
                return _error(err)
        task = step_text

    tools, refused, err = resolve_tools(args, run)
    if err:
        return _error(err)
    model_choice = str(args.get("model") or "default").strip().lower()
    result = await run_subagent(
        task=task, tools=tools, run=run, owner=owner, session_id=session_id,
        model_choice="fast" if model_choice == "fast" else "default",
        max_rounds=_rounds(args.get("max_rounds")), progress_cb=progress_cb)
    return render_tool_result(result, refused)


def render_tool_result(result: dict, refused: list[str] = ()) -> dict:
    if result.get("error") and not result.get("summary") and not result.get("calls"):
        return _error("Sub-agent failed: " + str(result["error"]))
    result["dropped"] = list(dict.fromkeys([*refused, *(result.get("dropped") or [])]))
    output = _render(result, problems_first=False)
    ok = bool(result.get("summary")) or bool(result.get("calls"))
    out = {
        "output": output, "exit_code": 0 if ok else 1,
        "delegated": {
            "tools": result.get("tools") or [], "dropped": result["dropped"],
            "status": result.get("status") or "", "stopped": result.get("stopped") or "",
            "calls": [{"tool": c["tool"], "held": c["held"], "failed": c["failed"]}
                      for c in result.get("calls") or []],
        },
        # Outside content only if read untrusted first-hand
        "untrusted_content": bool(result.get("outside_content")),
        "outside_secondhand": True,
    }
    from src.tools import outcome as _outcome
    for kind, line in problem_lines(result):
        _outcome.add_note(out, kind, line)
    state, reason = outcome_of(result)
    if state != "ok":
        _outcome.set_outcome(out, state, reason)
    return out
