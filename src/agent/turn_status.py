"""Live chat turn wait state (turn_status SSE event)."""
from __future__ import annotations

import contextvars
import json
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional

from src.constants import TURN_STATUS_WAKE_STATES

_SESSION: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "outis_turn_session", default=None)
_WAITS: Dict[str, Dict[str, Any]] = {}
_TASKS: Dict[str, Dict[str, Any]] = {}

STATES = ("queued", "server_queue", "retry", "task", "prefill", "writing",
          "cache_wait",
          *TURN_STATUS_WAKE_STATES)


def bind(session_id: Optional[str]) -> contextvars.Token:
    """Bind current task (and its children) to this chat's turn."""
    return _SESSION.set(str(session_id) if session_id else None)


def current_session() -> Optional[str]:
    return _SESSION.get()


def note(state: str, label: str, detail: str = "", **extra: Any) -> None:
    """Bound turn now waits on / does `state`; pushed live."""
    note_for(_SESSION.get(), state, label, detail, **extra)


def note_for(session_id: Optional[str], state: str, label: str, detail: str = "", **extra: Any) -> None:
    """`note` for an explicit chat (pollers outside the turn's task)."""
    if not session_id or state not in STATES:
        return
    from src.constants import TURN_STATUS_PUSH_MIN_SECONDS
    now = time.time()
    cur = _WAITS.get(session_id)
    same = bool(cur) and cur.get("state") == state
    entry = {"state": state, "label": str(label or "")[:120], "detail": str(detail or "")[:240],
             "since": cur["since"] if same else now, "pushed": cur.get("pushed", 0.0) if same else 0.0,
             "extra": {k: v for k, v in extra.items() if isinstance(v, (int, float, str)) and not isinstance(v, bool)}}
    if same and entry["label"] == cur.get("label") and entry["detail"] == cur.get("detail"):
        return
    _WAITS[session_id] = entry
    if not same or now - entry["pushed"] >= TURN_STATUS_PUSH_MIN_SECONDS:
        entry["pushed"] = now
        _push(session_id)
    if not same:
        _status_ping(session_id)


def clear(state: Optional[str] = None) -> None:
    """Bound turn stops waiting on `state` (any when None)."""
    clear_for(_SESSION.get(), state)


def clear_for(session_id: Optional[str], state: Optional[str] = None) -> None:
    if not session_id:
        return
    cur = _WAITS.get(session_id)
    if cur and (state is None or cur.get("state") == state):
        _WAITS.pop(session_id, None)
        _push(session_id)
        _status_ping(session_id)


@contextmanager
def task(label: str, detail: str = "") -> Iterator[None]:
    """Bound turn runs a side job (review, compaction); shown under any model wait inside it."""
    sid = _SESSION.get()
    if not sid or sid in _TASKS:
        yield
        return
    _TASKS[sid] = {"label": str(label or "")[:120], "detail": str(detail or "")[:240], "since": time.time()}
    if sid not in _WAITS:
        _push(sid)
        _status_ping(sid)
    try:
        yield
    finally:
        _TASKS.pop(sid, None)
        if sid not in _WAITS:
            _push(sid)
            _status_ping(sid)


def task_detail(detail: str) -> None:
    """Running side job's detail changed (e.g. "part 2 of 5"); pushed live."""
    sid = _SESSION.get()
    cur = _TASKS.get(sid) if sid else None
    if cur is None or cur.get("detail") == str(detail or "")[:240]:
        return
    cur["detail"] = str(detail or "")[:240]
    if sid not in _WAITS:
        _push(sid)


def stream_phase(url: str):
    """NInfer stream request's phase tracker (``line`` / ``progress`` / ``output`` / ``done``)."""
    from src.agent.live_status import StreamPhase
    return StreamPhase(url)


def wake_watch(url: str, model: str):
    """Model request with no byte yet: ``waking`` / ``loading`` from host probes; ``.stop()`` on first byte."""
    from src.agent.live_status import WakeWatch
    return WakeWatch(url, model)


def gate_wait(url: str, fallback: str = "") -> None:
    from src.agent.live_status import gate_wait as _gate_wait
    _gate_wait(url, fallback)


def retry_wait(wait: float, status: Any, attempt: int) -> None:
    from src.agent.live_status import retry as _retry
    _retry(wait, status, attempt)


def forget(session_id: str) -> None:
    """Run ended: drop its wait."""
    _WAITS.pop(str(session_id or ""), None)
    _TASKS.pop(str(session_id or ""), None)


def snapshot(session_id: str) -> Dict[str, Any]:
    cur = _WAITS.get(str(session_id or "")) or _TASKS.get(str(session_id or ""))
    if cur and "state" not in cur:
        cur = {**cur, "state": "task"}
    if not cur:
        return {"state": "", "label": ""}
    out = {"state": cur["state"], "label": cur["label"],
           "wait_seconds": round(max(0.0, time.time() - cur["since"]), 1)}
    if cur.get("detail"):
        out["detail"] = cur["detail"]
    for key, value in (cur.get("extra") or {}).items():
        out.setdefault(key, value)
    return out


def event(session_id: str, *, elapsed: Optional[float] = None, heartbeat: int = 0) -> str:
    """One SSE ``turn_status`` event for `session_id`."""
    body: Dict[str, Any] = {"type": "turn_status", **snapshot(session_id)}
    if elapsed is not None:
        body["elapsed"] = round(max(0.0, float(elapsed)), 1)
    if heartbeat:
        body["heartbeat"] = int(heartbeat)
    from core.sse import format_sse
    return format_sse(body)


def _status_ping(session_id: str) -> None:
    """Phase entered / left: ``status`` ping for the chat's turn record (same-state updates stay SSE-only)."""
    from core import hooks
    hooks.run("status.changed", None, session_id=session_id, what="chat_turn")


def _push(session_id: str) -> None:
    try:
        from src.agent import runs as agent_runs
        agent_runs.publish_live(session_id, event(session_id, elapsed=agent_runs.elapsed(session_id)))
    except Exception:
        pass


def open_ask(history: Any) -> str:
    """Chat's last answer waits on: 'approval', 'answer' or ''."""
    last = None
    for msg in reversed(list(history or [])):
        role = getattr(msg, "role", None) if not isinstance(msg, dict) else msg.get("role")
        if role in ("user", "assistant"):
            last = msg
            break
    if last is None:
        return ""
    role = getattr(last, "role", None) if not isinstance(last, dict) else last.get("role")
    meta = (getattr(last, "metadata", None) if not isinstance(last, dict) else last.get("metadata")) or {}
    if role != "assistant" or not isinstance(meta, dict):
        return ""
    for ev in reversed(meta.get("tool_events") or []):
        ask = ev.get("ask_user") if isinstance(ev, dict) else None
        if not isinstance(ask, dict) or ask.get("resolved") or ask.get("blocking") is False:
            continue
        if ask.get("kind") != "tool_approval":
            return "answer"
        try:
            from src.tools.approvals import tool_approval_store
            if ask.get("approval_id") and tool_approval_store.peek(ask.get("approval_id")) is not None:
                return "approval"
        except Exception:
            return ""
    return ""


def is_error_chunk(chunk: Any) -> bool:
    """SSE chunk ending turn in error."""
    return isinstance(chunk, str) and chunk.startswith("event: error")


def error_reason(chunk: Any) -> str:
    """One-line reason an errored turn keeps; never provider error body (may echo credentials)."""
    if not is_error_chunk(chunk):
        return ""
    data: Dict[str, Any] = {}
    for line in str(chunk).splitlines():
        if line.startswith("data:"):
            try:
                parsed = json.loads(line[5:].strip())
            except (TypeError, ValueError):
                parsed = {}
            data = parsed if isinstance(parsed, dict) else {}
            break
    reason = data.get("user_reason")
    reason = " ".join(reason.split()) if isinstance(reason, str) else ""
    if len(reason) > 240:
        reason = reason[:239].rstrip() + "…"
    if reason:
        return reason
    status = data.get("status")
    return f"Request failed (HTTP {int(status)})" if isinstance(status, int) and not isinstance(status, bool) else ""


def mark_error_end(session: Any, session_id: str, ended_at: Optional[float] = None,
                   reason: str = "") -> bool:
    """Stamp errored, answerless turn's end on user's message. True when stored."""
    history = list(getattr(session, "history", None) or [])
    last = history[-1] if history else None
    if last is None:
        return False
    role = last.get("role") if isinstance(last, dict) else getattr(last, "role", None)
    meta = (last.get("metadata") if isinstance(last, dict) else getattr(last, "metadata", None))
    if role != "user" or not isinstance(meta, dict) or not meta.get("_db_id"):
        return False
    from datetime import datetime, timezone
    at = datetime.fromtimestamp(ended_at if ended_at is not None else time.time(), tz=timezone.utc)
    update = {"turn_end_at": at.isoformat().replace("+00:00", "Z"), "turn_end": "error"}
    reason = " ".join(str(reason or "").split())[:240]
    if reason:
        update["turn_end_error"] = reason
    from core.database import SessionLocal, ChatMessage as DbChatMessage
    with SessionLocal() as db:
        try:
            row = db.query(DbChatMessage).filter(DbChatMessage.session_id == session_id,
                                                 DbChatMessage.id == meta["_db_id"]).first()
            if row is None:
                return False
            try:
                stored = json.loads(row.meta_data) if row.meta_data else {}
            except (TypeError, ValueError):
                stored = {}
            if not isinstance(stored, dict):
                stored = {}
            stored.update(update)
            row.meta_data = json.dumps(stored)
            db.commit()
        except Exception:
            db.rollback()
            return False
    meta.update(update)
    return True


def idle_status(session_id: str, history: Any = None) -> Dict[str, Any]:
    """stream_status for chat with no live run; ``last``: done | stopped | error | unknown."""
    from src.agent import runs as agent_runs
    out: Dict[str, Any] = {"status": "idle", "last": agent_runs.outcome(session_id) or "unknown"}
    if out["last"] == "running":
        out["last"] = "done"
    try:
        waiting = open_ask(history)
    except Exception:
        waiting = ""
    if waiting:
        out["waiting"] = waiting
    return out


def waiting_by_session(owner: Any, sessions: Any = None) -> Dict[str, str]:
    """per-chat wait ('approval' / 'plan' / 'answer') for chat list; fixed lookup count."""
    out: Dict[str, str] = {}
    norm_owner = str(owner or "")
    try:
        from src.tools.approvals import tool_approval_store
        for pending in tool_approval_store.pending_for(norm_owner):
            if pending.session_id:
                out.setdefault(str(pending.session_id), "approval")
    except Exception:
        pass
    try:
        from src.plans import store as plans_store
        for plan in [*plans_store.proposed(norm_owner), *plans_store.pending_changes(norm_owner)]:
            sid = plan.get("session_id") if isinstance(plan, dict) else None
            if sid:
                out.setdefault(str(sid), "plan")
    except Exception:
        pass
    for sid, sess in (sessions or {}).items():
        if sid in out:
            continue
        try:
            waiting = open_ask(getattr(sess, "history", None))
        except Exception:
            waiting = ""
        if waiting == "answer":
            out[str(sid)] = waiting
    return out
