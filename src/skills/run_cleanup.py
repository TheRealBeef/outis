"""
Changing calls recorded as automation runs record them (src/automations/run_changes.py); known inverses
applied by src/automations/run_undo.py; the rest handed to one cleanup turn of the same agent.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Dict, List, Optional

from core.sse import iter_events
from src.constants import SKILL_TEST_CLEANUP_CALL_CHARS, SKILL_TEST_CLEANUP_ROUNDS

logger = logging.getLogger(__name__)

CARD_KEYS = ("tool", "command", "exit_code", "held", "blocked", "describe", "desc", "diff", "call_id")
LOG_OUTPUT = 4000
CLEANUP_SESSION = "skill-test-cleanup"
JOB_PREFIX = "skill-test:"
TEST_RUN_NOTE = (
    "This is a test run. Prefer read-only steps: look up, list, search, preview, draft without sending. "
    "Write only when the skill can't be shown working without it; then create one small new item named so it "
    "is clearly a test (e.g. starting \"Outis test\"), never edit, delete or send anything that existed "
    "before. The app removes what the run created afterwards; leave that to it."
)
_CLEANUP_ASK = (
    "The test run is over. The app removed what it could; the changes in the context block above are left. "
    "Remove only items this run itself created, picked by the exact id or name shown in the run's own tool "
    "output, one call each. Do not delete, edit or restore anything else, search broadly, or bulk-delete: "
    "when an item can't be pinned to the run's output, or the change was to something that existed before, "
    "leave it and say so. The user checks the rest by hand."
)
_SINK: ContextVar[Optional[list]] = ContextVar("skill_run_cleanup_sink", default=None)


def card_event(d: Dict[str, Any]) -> Dict[str, Any]:
    """Test-log entry for one ``tool_output`` event."""
    out = {"type": "tool_output", "output": str(d.get("output") or "")[:LOG_OUTPUT]}
    for k in CARD_KEYS:
        if d.get(k) is not None:
            out[k] = d[k]
    if isinstance(d.get("review"), dict):
        out["review"] = d["review"]
    if isinstance(d.get("ask_user"), dict):
        out["ask_user"] = d["ask_user"]
    return out


class ArmChanges:
    """Changing calls of one arm + its vault job."""

    def __init__(self) -> None:
        self.job = JOB_PREFIX + uuid.uuid4().hex
        self.info: Dict[str, Any] = {"changes_job": self.job}

    def observe(self, event: Dict[str, Any]) -> None:
        from src.automations import run_changes
        before = len(self.info.get("changes") or [])
        if run_changes.observe(self.info, event):
            changes = self.info.get("changes") or []
            if len(changes) > before:
                changes[-1]["call"] = str(event.get("command") or "")[:SKILL_TEST_CLEANUP_CALL_CHARS]

    @contextmanager
    def bound(self):
        """Agent page writes in block carry this arm's vault job."""
        from src.vault import history as vault_history
        token = vault_history.run_job(self.job)
        try:
            yield self
        finally:
            vault_history.reset_run_job(token)

    def details(self, owner: Optional[str]) -> Dict[str, Any]:
        changes = [dict(r) for r in self.info.get("changes") or []]
        try:
            from src.automations.run_changes import is_vault_record
            from src.vault import history as vault_history
            if not any(is_vault_record(r) for r in changes) and vault_history.job_has_rows(owner or None, self.job):
                changes.append({"tool": "write_wiki", "title": "Wiki, notes and memory pages", "vault": True})
        except Exception:
            logger.debug("skill test cleanup: vault history unavailable", exc_info=True)
        out: Dict[str, Any] = {"changes": changes, "changes_job": self.job}
        if self.info.get("changes_more"):
            out["changes_more"] = int(self.info["changes_more"])
        return out


def _left(details: Dict[str, Any], outcome: Dict[str, Any]) -> List[Dict[str, Any]]:
    from src.automations import run_undo
    recs = details.get("changes") or []
    out = []
    for item in run_undo.left_over(outcome):
        rec = recs[item["pos"]] if isinstance(item.get("pos"), int) and 0 <= item["pos"] < len(recs) else {}
        entry = {"label": str(item.get("label") or rec.get("title") or "Change")[:200],
                 "message": str(item.get("message") or "")[:300], "tool": str(rec.get("tool") or "")}
        if rec.get("call"):
            entry["call"] = rec["call"]
        out.append(entry)
    if outcome.get("not_recorded"):
        out.append({"label": f"{outcome['not_recorded']} more change(s)", "tool": "",
                    "message": "Too many changes to record; not undone."})
    return out


def _deny(approval: Dict[str, Any], owner) -> None:
    try:
        from src.tools.approvals import tool_approval_store
        tool_approval_store.consume(approval.get("approval_id"), decision="deny", owner=owner, session_id=None,
                                    record_decision=False)
    except Exception:
        logger.debug("skill test cleanup: approval not retired", exc_info=True)


async def cleanup_turn(owner, left: List[Dict[str, Any]], *, messages: List[Dict[str, Any]], transcript: str,
                       url, model, headers, workload: str = "foreground", forced_tools=None,
                       emit: Optional[Callable[[Dict[str, Any]], None]] = None) -> Dict[str, Any]:
    """One agent turn reversing ``left``; held calls denied. {calls, failed, denied}."""
    from src.agent.loop import stream_agent_loop
    from src.automations import run_changes
    from src.skills.routes import _skill_run_tool_policy
    from src.tools.runtime.authority import create_request_authority
    from src.trust.prompt_security import untrusted_context_message

    listing = json.dumps([{k: v for k, v in e.items() if k in ("label", "tool", "call", "message")} for e in left],
                         ensure_ascii=False, indent=1)
    msgs = list(messages or [])
    if transcript:
        msgs.append(untrusted_context_message("skill test transcript", transcript))
    msgs.append(untrusted_context_message("changes the test run left", listing))
    msgs.append({"role": "user", "content": _CLEANUP_ASK})
    policy = _skill_run_tool_policy(owner)
    stats = {"calls": 0, "failed": 0, "denied": 0}
    seen: Dict[str, Any] = {}
    say: List[str] = []

    def _flush():
        if say and emit:
            emit({"type": "say", "text": "".join(say)})
        say.clear()
    try:
        async for chunk in stream_agent_loop(
            url, model, msgs, headers=headers, temperature=0.2, max_tokens=4096,
            max_rounds=SKILL_TEST_CLEANUP_ROUNDS, owner=owner, workload=workload, suppress_skills=True,
            review_source="skill test cleanup", forced_tools=forced_tools or None,
            request_authority=create_request_authority(owner=owner, chat=False, policy=policy),
            tool_policy=policy, disabled_tools=set(policy.disabled_tools),
        ):
            for d in [e.payload for e in iter_events(chunk) if e.payload is not None and not e.is_error]:
                if d.get("delta"):
                    say.append(d["delta"])
                elif d.get("type") == "tool_start":
                    _flush()
                    if emit:
                        emit({"type": "tool_start", "tool": d.get("tool"),
                              "command": str(d.get("command") or d.get("args") or "")[:300]})
                elif d.get("type") == "tool_output":
                    _flush()
                    if emit:
                        emit(card_event(d))
                    if isinstance(d.get("ask_user"), dict):
                        if d["ask_user"].get("kind") == "tool_approval":
                            _deny(d["ask_user"], owner)
                            stats["denied"] += 1
                            break
                        continue
                    if run_changes.observe(seen, d):
                        stats["calls"] += 1
                    elif d.get("exit_code") not in (None, 0) or d.get("blocked") is True:
                        stats["failed"] += 1
            else:
                continue
            break
        _flush()
    except Exception as exc:
        _flush()
        logger.warning("skill test cleanup turn failed: %s", exc)
        stats["error"] = str(exc)[:300]
    return stats


async def revert(owner, changes: Optional[ArmChanges], *, messages=None, transcript: str = "", url=None,
                 model=None, headers=None, workload: str = "foreground", forced_tools=None,
                 emit: Optional[Callable[[Dict[str, Any]], None]] = None, turn: bool = True,
                 runner=None) -> Optional[Dict[str, Any]]:
    """None = nothing changed."""
    from src.automations import run_undo
    if changes is None:
        return None
    details = await asyncio.to_thread(changes.details, owner)
    if not details["changes"] and not details.get("changes_more"):
        if emit:
            emit({"type": "cleanup_done", "undone": 0, "left": []})
        return None
    if emit:
        emit({"type": "cleanup_start"})
    try:
        outcome = await run_undo.undo_changes(owner or "", details, session_id=CLEANUP_SESSION, runner=runner)
        left = _left(details, outcome)
        undone = int(outcome.get("undone") or 0)
    except Exception as exc:
        logger.warning("skill test cleanup failed", exc_info=True)
        left = [{"label": str(r.get("title") or r.get("tool") or "Change")[:200], "tool": str(r.get("tool") or ""),
                 "message": f"Undo failed: {str(exc)[:200]}", **({"call": r["call"]} if r.get("call") else {})}
                for r in details["changes"]]
        undone = 0
    result: Dict[str, Any] = {"undone": undone, "left": left}
    if left and turn and url and model:
        stats = await cleanup_turn(owner, left, messages=messages, transcript=transcript, url=url, model=model,
                                   headers=headers, workload=workload, forced_tools=forced_tools, emit=emit)
        result["turn"] = stats
        note = ("The agent was asked to reverse it; its cleanup call needed an approval and was denied."
                if stats.get("denied") else
                f"The agent was asked to reverse it ({stats['calls']} change call(s)); check it."
                if stats.get("calls") else "The agent was asked to reverse it but made no change.")
        for e in left:
            e["message"] = (e["message"] + " " + note).strip()
    if emit:
        emit({"type": "cleanup_done", **result})
    sink = _SINK.get()
    if sink is not None:
        sink.append(result)
    return result


@contextmanager
def collect():
    """Arms' cleanup results in block -> yielded list."""
    found: list = []
    token = _SINK.set(found)
    try:
        yield found
    finally:
        _SINK.reset(token)


def leftovers(results) -> List[Dict[str, Any]]:
    """Leftover entries of several cleanup results."""
    return [e for r in results or [] if isinstance(r, dict) for e in r.get("left") or []]


def summary(results) -> str:
    """"Cleaned up: 3 undone, 1 left"."""
    results = [r for r in results or [] if isinstance(r, dict)]
    undone = sum(int(r.get("undone") or 0) for r in results)
    left = len(leftovers(results))
    return f"Cleaned up: {undone} undone, {left} left" if (undone or left) else ""
