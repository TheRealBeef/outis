"""One status record per running thing.

Built on read from existing state (run registry, turn phase, rows, in-memory jobs); no table of its own.
Clients draw ``label`` / ``phase.label`` / ``progress[].label`` as given and never build status words.
Changes reach clients as ``status`` pings (``changed``); row writes ping through ``live_events.TABLE_AREAS``.

Record: ``{key, kind, id, session_id, project_id, title, state, reason, label, detail, since, started_at,
ended_at, phase, steps, progress, action, href}``. Elapsed = ``(ended_at or now) - started_at``.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src import constants as C

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_TURN_ENDS: Dict[str, float] = {}
_PREP_SINCE: Dict[str, float] = {}
_HANDLERS: Dict[str, Any] = {"research": None}

_PHASE_WAITS = {"cache_wait": ("waiting", "cache"), "retry": ("waiting", "host"),
                "server_queue": ("waiting", "host"), "queued": ("waiting", "host"),
                "waking": ("waiting", "model"), "loading": ("waiting", "model")}
_HELPER_STATES = {"queued": "queued", "running": "running", "waiting": "waiting_you", "done": "done",
                  "failed": "failed", "stopped": "stopped", "interrupted": "stopped"}
_RESEARCH_LIVE = ("running", "writing", "awaiting_answers")
_RESEARCH_ENDED = {"done": "done", "error": "failed", "cancelled": "stopped"}
_AUTOMATION_LIVE = ("running", "queued", "pending")
_AUTOMATION_ENDED = {"success": "done", "partial": "done", "error": "failed", "failed": "failed",
                     "aborted": "stopped", "skipped": "done", "needs_approval": "waiting_you"}
_KIND_ORDER = {k: i for i, k in enumerate(C.STATUS_KINDS)}


# ── shape ─────────────────────────────────────────────────────────────────

def _iso(value: Any) -> Optional[str]:
    """UTC ISO text with Z from a naive-UTC datetime, an epoch or ISO text."""
    if value in (None, "", 0):
        return None
    if isinstance(value, str):
        return value if value.endswith("Z") or "+" in value[10:] else value + "Z"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = datetime.fromtimestamp(float(value), tz=timezone.utc).replace(tzinfo=None)
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value.isoformat(timespec="seconds") + "Z"
    return None


def _epoch(value: Any) -> Optional[float]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) or None
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc).timestamp() if value.tzinfo is None else value.timestamp()
    if isinstance(value, str) and value:
        try:
            dt = datetime.fromisoformat(value.rstrip("Z"))
        except ValueError:
            return None
        return dt.replace(tzinfo=timezone.utc).timestamp() if dt.tzinfo is None else dt.timestamp()
    return None


def label_for(state: str, reason: str = "", **fmt: Any) -> str:
    """Server words of ``state`` (``state:reason`` first)."""
    text = C.STATUS_LABELS.get(f"{state}:{reason}") if reason else None
    text = text or C.STATUS_LABELS.get(state) or state
    try:
        return text.format(**fmt) if fmt else text
    except (KeyError, IndexError, ValueError):
        return text


def _action(kind: Optional[str], **extra: Any) -> Optional[Dict[str, Any]]:
    if not kind:
        return None
    return {"kind": kind, "label": C.STATUS_ACTIONS.get(kind, kind), **extra}


def fact(done: Any, total: Any = None, unit: str = "", label: str = "") -> Dict[str, Any]:
    return {"source": "facts", "done": done, "total": total, "unit": unit, "label": label}


def model_claim(done: Any, total: Any = None, unit: str = "", label: str = "") -> Dict[str, Any]:
    return {"source": "model", "done": done, "total": total, "unit": unit, "label": label}


def _ordered(progress: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Facts first, then the model's report."""
    items = [p for p in progress if isinstance(p, dict) and p.get("source") in C.STATUS_SOURCES]
    return sorted(items, key=lambda p: C.STATUS_SOURCES.index(p["source"]))


def chat_href(session_id: Optional[str]) -> Optional[str]:
    return f"#open=chat:{session_id}" if session_id else None


def record(kind: str, rid: Any, *, state: str, reason: str = "", label: str = "", detail: str = "",
           session_id: Optional[str] = None, project_id: Optional[str] = None, title: str = "",
           since: Any = None, started_at: Any = None, ended_at: Any = None,
           phase: Optional[Dict[str, Any]] = None, steps: Optional[Dict[str, Any]] = None,
           progress: Iterable[Dict[str, Any]] = (), action: Optional[Dict[str, Any]] = None,
           href: Optional[str] = None) -> Dict[str, Any]:
    rid = str(rid or "")
    return {"key": f"{kind}:{rid}", "kind": kind, "id": rid, "session_id": session_id or None,
            "project_id": project_id or None, "title": " ".join(str(title or "").split())[:160],
            "state": state, "reason": reason or "", "label": label or label_for(state, reason),
            "detail": " ".join(str(detail or "").split())[:300],
            "since": _iso(since) or _iso(started_at), "started_at": _iso(started_at), "ended_at": _iso(ended_at),
            "phase": phase or None, "steps": steps or None, "progress": _ordered(progress), "action": action,
            "href": href if href is not None else chat_href(session_id)}


def is_live(rec: Dict[str, Any]) -> bool:
    return rec.get("state") in C.STATUS_LIVE_STATES


# ── pings ─────────────────────────────────────────────────────────────────

def _project_of(session_id: Optional[str]) -> Optional[str]:
    if not session_id:
        return None
    try:
        from src.projects import events as project_events
        hit = project_events.project_of_chat(session_id)
        return hit[1] if hit else None
    except Exception:
        return None


def changed(owner: Any, *, session_id: Optional[str] = None, project_id: Optional[str] = None,
            ids: Iterable[Any] = (), what: str = "") -> None:
    """A record changed outside a DB commit: ping ``status`` (ids = record ids + chat + project).
    ``owner`` None with ``session_id``: the chat's owner (looked up off the loop). Never raises."""
    try:
        from src.app import live_events
        sid = str(session_id or "") or None

        def _send(who: Any) -> None:
            pid = project_id or _project_of(sid)
            live_events.publish(who, C.STATUS_PING_AREA, [*[i for i in ids if i], sid, pid], what or None)

        if owner is not None or not sid:
            _send(owner or "")
            return

        def _work() -> None:
            try:
                who = live_events._chat_owner(sid)
            except Exception:
                logger.debug("status owner lookup failed for %s", sid, exc_info=True)
                return
            if who is not None:
                _send(who)

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            _work()
            return
        from core.off_loop import spawn
        spawn(asyncio.to_thread(_work), loop=loop)
    except Exception:
        logger.debug("status ping not sent", exc_info=True)


def note_turn(session_id: Any, running: bool) -> None:
    """Chat run started / ended (``live_events.chat_run``): end time freezes the turn's clock."""
    sid = str(session_id or "")
    if not sid:
        return
    with _LOCK:
        _PREP_SINCE.pop(sid, None)
        if running:
            _TURN_ENDS.pop(sid, None)
            return
        _TURN_ENDS[sid] = time.time()
        while len(_TURN_ENDS) > C.STATUS_TURN_ENDS_KEPT:
            _TURN_ENDS.pop(next(iter(_TURN_ENDS)))


def note_preparing(session_id: Any, on: bool) -> None:
    """Chat's turn began / stopped preparing (its clock starts here)."""
    sid = str(session_id or "")
    if not sid:
        return
    with _LOCK:
        if on:
            _PREP_SINCE.setdefault(sid, time.time())
        else:
            _PREP_SINCE.pop(sid, None)


def bind(*, research_handler: Any = None) -> None:
    """In-memory sources the builders read (app start)."""
    if research_handler is not None:
        _HANDLERS["research"] = research_handler


# ── chat turn ─────────────────────────────────────────────────────────────

def _turn_steps(session_id: str) -> Optional[Dict[str, Any]]:
    """Live step count + current activity: turn steps (src/chat/turn/steps.py), else the run's tool events."""
    live = None
    try:
        from src.chat.turn import steps as turn_steps
    except ImportError:
        turn_steps = None
    if turn_steps is not None:
        try:
            live = turn_steps.live(session_id)
        except Exception:
            logger.debug("turn steps not read for %s", session_id, exc_info=True)
    if isinstance(live, dict):
        return {"n": int(live.get("n") or 0), "current": str(live.get("current") or "")[:120],
                "kind": str(live.get("kind") or "")}
    try:
        from src.agent import runs as agent_runs
        act = agent_runs.activity(session_id)
    except Exception:
        act = None
    if not act or not act.get("calls"):
        return None
    return {"n": int(act.get("calls") or 0), "current": str(act.get("tool") or "")[:120], "kind": "tool"}


def _run_clock(session_id: str) -> Tuple[Optional[float], Optional[float]]:
    """(started, ended) epochs of the chat's kept run record."""
    from src.agent import runs as agent_runs
    run = agent_runs.get_run(session_id)
    started = None
    if run is not None:
        try:
            age = agent_runs.elapsed(run)
        except Exception:
            age = None
        started = time.time() - age if age is not None else None
    with _LOCK:
        ended = _TURN_ENDS.get(session_id)
    return started, ended


def _turn_core(session_id: str, waiting: str = "", *, steps: bool = True) -> Dict[str, Any]:
    """State, reason, label, clock, phase, steps and action of the chat's turn (no DB reads)."""
    from src.agent import runs as agent_runs, turn_status
    sid = str(session_id)
    now = time.time()
    out: Dict[str, Any] = {"phase": None, "steps": None, "action": None, "since": None,
                           "started_at": None, "ended_at": None, "label": "", "detail": ""}
    if agent_runs.is_active(sid):
        started, _ended = _run_clock(sid)
        out["started_at"] = out["since"] = started
        snap = turn_status.snapshot(sid)
        if snap.get("state"):
            psince = now - float(snap.get("wait_seconds") or 0.0)
            out["phase"] = {"state": snap["state"], "label": snap.get("label") or "",
                            "detail": snap.get("detail") or "", "since": _iso(psince)}
        out["steps"] = _turn_steps(sid) if steps else None
        wait = _PHASE_WAITS.get(snap.get("state") or "")
        if waiting == "approval":
            state, reason = "waiting_you", "approval"
            out["action"] = _action("answer")
        elif wait:
            state, reason = wait
            out["since"] = psince
            out["action"] = _action("run_anyway" if reason == "cache" else "stop")
        else:
            state, reason = "running", ""
            out["action"] = _action("stop")
        base = label_for(state, reason)
        more = ((out["phase"] or {}).get("label") if state == "running" else "") or (
            (out["steps"] or {}).get("current") if state == "running" else "")
        out["label"] = f"{base} · {more}" if more else base
        if out["phase"] and out["phase"].get("detail"):
            out["detail"] = out["phase"]["detail"]
    elif agent_runs.is_preparing(sid):
        state, reason = "preparing", ""
        with _LOCK:
            since = _PREP_SINCE.setdefault(sid, now)
        out["started_at"] = out["since"] = since
        out["label"] = label_for(state)
    elif waiting:
        state = "waiting_you"
        reason = waiting if waiting in ("approval", "answer", "plan") else "card"
        started, ended = _run_clock(sid)
        out.update(started_at=started, ended_at=ended, since=ended, action=_action("answer"),
                   label=label_for(state, reason))
    else:
        last = agent_runs.outcome(sid)
        state = {"done": "done", "running": "done", "stopped": "stopped", "error": "failed"}.get(last or "", "idle")
        reason = ""
        started, ended = _run_clock(sid)
        if state != "idle":
            out.update(started_at=started, ended_at=ended or now, since=ended)
        out["label"] = label_for(state)
    out["state"], out["reason"] = state, reason
    if out["steps"] and out["steps"].get("n"):
        n = out["steps"]["n"]
        out["progress"] = [fact(n, None, "steps", f"{n} step{'s' if n != 1 else ''}")]
    else:
        out["progress"] = []
    return out


def turn_brief(session_id: str, waiting: str = "") -> Dict[str, str]:
    """``{state, reason, label}`` of the chat's turn (chat lists; no DB reads)."""
    core = _turn_core(session_id, waiting, steps=False)
    return {"state": core["state"], "reason": core["reason"], "label": core["label"]}


def _loaded_sessions(session_ids: Iterable[str]) -> Dict[str, Any]:
    try:
        from src.agent.ai_interaction import get_session_manager
        sm = get_session_manager()
        held = getattr(sm, "sessions", None) or {}
        return {sid: held[sid] for sid in session_ids if sid in held}
    except Exception:
        return {}


def waiting_map(owner: Any, sessions: Any = None) -> Dict[str, str]:
    """Per-chat wait for the user ('approval' / 'plan' / 'answer'): approvals, plans, the loaded chats' last
    answers, and every open question card of a chat (Needs you lists them all)."""
    from src.agent import turn_status
    try:
        out = turn_status.waiting_by_session(owner or "", sessions)
    except Exception:
        out = {}
    try:
        from src.questions import store as questions_store
        for c in questions_store.open_cards(owner=owner or ""):
            if c.get("session_id"):
                out.setdefault(str(c["session_id"]), "answer")
    except Exception:
        logger.debug("open question cards not read", exc_info=True)
    return out


def _msg_parts(msg: Any) -> Tuple[str, Dict[str, Any], Any]:
    if isinstance(msg, dict):
        role, meta, at = msg.get("role"), msg.get("metadata"), None
    else:
        role, meta, at = getattr(msg, "role", None), getattr(msg, "metadata", None), None
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except (TypeError, ValueError):
            meta = None
    meta = meta if isinstance(meta, dict) else {}
    return str(role or ""), meta, meta.get("timestamp")


def _last_stored_message(session_id: str, history: Any) -> Any:
    """The chat's last message: given history, the loaded chat's, else one DB row."""
    if history is None:
        sess = _loaded_sessions([session_id]).get(session_id)
        history = getattr(sess, "history", None) if sess is not None else None
    if history is not None:
        items = list(history or [])
        return items[-1] if items else None
    try:
        from core.database import SessionLocal, ChatMessage
        with SessionLocal() as db:
            row = (db.query(ChatMessage.role, ChatMessage.meta_data, ChatMessage.timestamp)
                   .filter(ChatMessage.session_id == session_id)
                   .order_by(ChatMessage.timestamp.desc()).first())
        if row is None:
            return None
        return {"role": row[0], "metadata": row[1], "_at": row[2]}
    except Exception:
        logger.debug("last message not read", exc_info=True)
        return None


def stored_end(session_id: str, history: Any = None) -> Optional[Dict[str, Any]]:
    """Failed / stopped end of the chat's last turn from the stored message (no run kept, e.g. after a restart).
    ``{state, detail, ended_at}`` or None (finished, or nothing stored)."""
    msg = _last_stored_message(session_id, history)
    if msg is None:
        return None
    role, meta, at = _msg_parts(msg)
    if at is None and isinstance(msg, dict):
        at = msg.get("_at")
    if role == "user" and meta.get("turn_end") == "error":
        return {"state": "failed", "detail": str(meta.get("turn_end_error") or ""),
                "ended_at": meta.get("turn_end_at")}
    if role != "assistant":
        return None
    failure = meta.get("failure")
    if isinstance(failure, dict) or meta.get("failed"):
        failure = failure if isinstance(failure, dict) else {}
        return {"state": "failed", "detail": str(failure.get("message") or failure.get("reason") or ""),
                "ended_at": at}
    if meta.get("stopped"):
        return {"state": "stopped", "detail": "", "ended_at": at}
    return None


def chat_turn(session_id: str, owner: Any, *, history: Any = None, waiting: Optional[str] = None,
              title: Optional[str] = None) -> Dict[str, Any]:
    """The chat's turn record (live, waiting for you, the kept run's end, the stored end, or idle)."""
    sid = str(session_id)
    if waiting is None:
        if history is not None:
            from types import SimpleNamespace
            sessions = {sid: SimpleNamespace(history=history)}
        else:
            sessions = _loaded_sessions([sid])
        waiting = waiting_map(owner, sessions).get(sid, "")
    core = _turn_core(sid, waiting)
    if core["state"] in ("idle", "failed", "stopped") and not core["detail"]:
        end = _safe(lambda: stored_end(sid, history), None)
        if end and (core["state"] == "idle" or core["state"] == end["state"]):
            core["state"], core["reason"], core["detail"] = end["state"], "", end["detail"]
            core["label"] = label_for(end["state"])
            if core["started_at"] is None:
                core["ended_at"] = core["since"] = end["ended_at"]
    if title is None:
        title = _chat_titles([sid]).get(sid, "")
    return record("chat_turn", sid, state=core["state"], reason=core["reason"], label=core["label"],
                  detail=core["detail"], session_id=sid, project_id=_project_of(sid), title=title,
                  since=core["since"], started_at=core["started_at"], ended_at=core["ended_at"],
                  phase=core["phase"], steps=core["steps"], progress=core["progress"], action=core["action"])


def _chat_titles(session_ids: Iterable[str]) -> Dict[str, str]:
    sids = [s for s in dict.fromkeys(session_ids) if s]
    if not sids:
        return {}
    try:
        from core.database import Session as DbSession, SessionLocal
        with SessionLocal() as db:
            rows = db.query(DbSession.id, DbSession.name).filter(DbSession.id.in_(sids)).all()
        return {str(i): str(n or "") for i, n in rows}
    except Exception:
        logger.debug("chat titles not read", exc_info=True)
        return {}


# ── chat background work ──────────────────────────────────────────────────

def helper_record(h: Dict[str, Any], session_id: str, project_id: Optional[str] = None) -> Dict[str, Any]:
    state = _HELPER_STATES.get(str(h.get("status") or ""), "running")
    reason = "approval" if state == "waiting_you" else ""
    current = str(h.get("current") or "")
    base = label_for(state, reason)
    label = f"{base} · {current}" if state == "running" and current else base
    tail = h.get("tail") or []
    n = int((tail[-1] or {}).get("n") or 0) if tail else 0
    progress = []
    if h.get("max_rounds"):
        progress.append(fact(int(h.get("rounds") or 0), int(h["max_rounds"]), "rounds",
                             f"round {int(h.get('rounds') or 0)} of {int(h['max_rounds'])}"))
    if n:
        progress.append(fact(n, None, "steps", f"{n} step{'s' if n != 1 else ''}"))
    action = (_action("stop") if state in ("queued", "running") else _action("answer") if state == "waiting_you"
              else None)
    detail = h.get("stopped") or h.get("error") or "" if state in C.STATUS_TERMINAL_STATES else ""
    return record("helper", h.get("id"), state=state, reason=reason, label=label, detail=detail,
                  session_id=session_id, project_id=project_id, title=h.get("label") or h.get("name") or "Helper",
                  started_at=h.get("created_at"), ended_at=h.get("finished_at"),
                  steps={"n": n, "current": current[:120], "kind": "tool"} if n or current else None,
                  progress=progress, action=action)


def wakeup_record(w: Dict[str, Any], session_id: str, project_id: Optional[str] = None) -> Dict[str, Any]:
    status = str(w.get("status") or "")
    if status == "paused":
        state, reason, label = "paused", "restart", label_for("paused", "restart")
    elif status == "firing":
        state, reason, label = "running", "", label_for("running")
    else:
        state = "waiting"
        reason = "time" if w.get("kind") == "time" else "next_turn"
        label = (label_for("waiting", "time", when=w["when_text"]) if w.get("when_text")
                 else label_for("waiting", reason))
    progress = []
    if w.get("loop_n"):
        k, n = int(w.get("loop_k") or 0), int(w["loop_n"])
        progress.append(fact(k, n, "turns", f"turn {k} of {n}"))
    return record("wakeup", w.get("id"), state=state, reason=reason, label=label, session_id=session_id,
                  project_id=project_id, title=w.get("note") or "Continuation", detail=w.get("loop_text") or "",
                  started_at=w.get("created_at"), progress=progress, action=_action("cancel"))


def bg_job_record(j: Dict[str, Any], session_id: str, project_id: Optional[str] = None) -> Dict[str, Any]:
    state = {"running": "running", "done": "done", "failed": "failed"}.get(str(j.get("status") or ""), "stopped")
    started = _epoch(j.get("started_at"))
    ended = (started + float(j.get("elapsed_s") or 0)) if started and state != "running" else None
    detail = f"exit code {j['exit_code']}" if state == "failed" and j.get("exit_code") is not None else ""
    return record("bg_job", j.get("id"), state=state, session_id=session_id, project_id=project_id,
                  title=j.get("command") or "Background job", detail=detail, started_at=started, ended_at=ended,
                  action=_action("stop") if state == "running" else None)


def queue_record(q: Dict[str, Any], *, paused: bool = False, project_id: Optional[str] = None) -> Dict[str, Any]:
    status = str(q.get("status") or "")
    if status == "running":
        state, reason, action = "running", "", _action("stop")
    elif status == "queued":
        state, reason, action = ("paused", "user", _action("cancel")) if paused else ("queued", "", _action("cancel"))
    else:
        state = {"done": "done", "failed": "failed", "attention": "waiting_you"}.get(status, "stopped")
        reason, action = ("card" if state == "waiting_you" else ""), None
    sid = q.get("session_id")
    kind = C.STATUS_QUEUE_KIND_WORDS.get(str(q.get("kind") or ""), "")
    when = q.get("start_text") if state == "queued" else ""
    return record("queue_item", q.get("id"), state=state, reason=reason, session_id=sid, project_id=project_id,
                  title=q.get("chat") or "Queued message", detail=" · ".join(w for w in (kind, when) if w),
                  started_at=q.get("started_at") or q.get("created_at"), action=action)


def queue_records(items: Iterable[Dict[str, Any]], *, paused: bool = False) -> List[Dict[str, Any]]:
    """Records of the owner's queue items (every chat): the Background tab draws each queued chat the same."""
    items = [q for q in items or [] if isinstance(q, dict)]
    pids = {str(q.get("session_id")): _project_of(q.get("session_id")) for q in items if q.get("session_id")}
    return [queue_record(q, paused=paused, project_id=pids.get(str(q.get("session_id")))) for q in items]


def goal_record(g: Dict[str, Any], *, busy: bool = False, paused: bool = False,
                project_id: Optional[str] = None) -> Dict[str, Any]:
    from src.agent import goals
    sid = g.get("session_id")
    status = str(g.get("status") or "")
    if status != goals.ACTIVE:
        state = {"met": "done", "limit": "stopped", "stopped": "stopped"}.get(status, "done")
        reason = "limit" if status == "limit" else ""
        action = None
    elif g.get("checking"):
        state, reason, action = "running", "claim", _action("stop")
    elif busy:
        state, reason, action = "running", "", _action("stop")
    elif paused:
        state, reason, action = "paused", "", _action("stop")
    elif g.get("wait"):
        state, reason, action = "paused", "answer", _action("stop")
    else:
        state, reason, action = "waiting", "next_turn", _action("stop")
    return record("goal", g.get("id"), state=state, reason=reason, session_id=sid, project_id=project_id,
                  title=g.get("text") or "Goal", detail=g.get("reason") or (g.get("wait") or {}).get("note") or "",
                  started_at=g.get("started_at"), ended_at=g.get("ended_at"),
                  progress=goals.progress_list(g), action=action)


def _turns_since(session_id: str, started_at: Any) -> Optional[int]:
    start = _epoch(started_at)
    if not session_id or start is None:
        return None
    try:
        from core.database import ChatMessage, SessionLocal
        since = datetime.fromtimestamp(start, tz=timezone.utc).replace(tzinfo=None)
        with SessionLocal() as db:
            return int(db.query(ChatMessage.id).filter(ChatMessage.session_id == session_id,
                                                       ChatMessage.role == "assistant",
                                                       ChatMessage.timestamp >= since).count())
    except Exception:
        logger.debug("plan turns not counted for %s", session_id, exc_info=True)
        return None


def _last_message_at(session_id: str) -> Any:
    try:
        from core.database import Session as DbSession, SessionLocal
        with SessionLocal() as db:
            row = db.query(DbSession.last_message_at, DbSession.updated_at).filter(
                DbSession.id == session_id).first()
        return (row[0] or row[1]) if row else None
    except Exception:
        return None


def plan_record(plan: Dict[str, Any], *, running: bool = False, project_id: Optional[str] = None) -> Dict[str, Any]:
    """``running`` = the chat has a live turn, helper, wakeup or goal; an approved plan with nothing running is
    ``idle`` and its clock stops at the chat's last message."""
    sid = plan.get("session_id")
    status = str(plan.get("status") or "")
    ended = None
    action = _action("open")
    if status == "proposed":
        state, reason = "waiting_you", "plan"
    elif status == "verifying":
        state, reason = "running", "verify"
    elif status == "approved":
        state, reason = ("running", "") if running else ("idle", "")
        if not running:
            ended = _last_message_at(sid) if sid else None
            ended = ended or plan.get("updated_at")
    else:
        state, reason = ("done" if status == "done" else "stopped"), ""
        ended = plan.get("updated_at")
    steps = [s for s in plan.get("steps") or [] if isinstance(s, dict)]
    ticked = sum(1 for s in steps if s.get("done"))
    progress = []
    if status in ("approved", "verifying", "done") and plan.get("started_at"):
        turns = _turns_since(sid, plan.get("started_at"))
        if turns is not None:
            progress.append(fact(turns, None, "turns", f"{turns} turn{'s' if turns != 1 else ''} since approval"))
    if steps:
        progress.append(model_claim(ticked, len(steps), "steps",
                                    f"{ticked} of {len(steps)} {C.STATUS_PLAN_MODEL_MARK}"))
    start = plan.get("started_at") or plan.get("created_at")
    s_ep, e_ep = _epoch(start), _epoch(ended)
    if s_ep is not None and e_ep is not None and e_ep - s_ep < 1:
        start = None  # never ran (ended before it began): no clock rather than "0 s"
    return record("plan", plan.get("id"), state=state, reason=reason, session_id=sid, project_id=project_id,
                  title=plan.get("title") or "Plan", started_at=start,
                  since=ended if state == "idle" else None, ended_at=ended, progress=progress, action=action)


# ── research, automations, lead runs, Lookout ─────────────────────────────

def _research_handler():
    return _HANDLERS.get("research")


def research_entry_record(key: str, entry: Dict[str, Any], session_id: Optional[str] = None) -> Dict[str, Any]:
    status = str(entry.get("status") or "")
    prog = entry.get("progress") if isinstance(entry.get("progress"), dict) else {}
    if status == "running":
        state = "running"
    else:
        state = {"done": "done", "stopped": "stopped", "cancelled": "stopped", "error": "failed"}.get(status, "done")
    phase_word = entry.get("phase_label") or C.STATUS_RESEARCH_PHASE_LABELS.get(str(prog.get("phase") or ""), "")
    base = label_for(state)
    label = f"{base} · {phase_word}" if state == "running" and phase_word and phase_word != base else base
    if "chat_id" in entry:
        session_id = entry.get("chat_id") or None
    progress = []
    if prog.get("round"):
        progress.append(fact(int(prog["round"]), None, "rounds", f"round {int(prog['round'])}"))
    if prog.get("total_sources"):
        n = int(prog["total_sources"])
        progress.append(fact(n, None, "sources", f"{n} source{'s' if n != 1 else ''}"))
    return record("research", key, state=state, label=label, session_id=session_id,
                  project_id=_project_of(session_id), title=entry.get("query") or "Research",
                  detail=str(prog.get("message") or "") if prog.get("phase") in ("warning", "error") else "",
                  started_at=entry.get("started_at"), progress=progress,
                  ended_at=entry.get("ended_at") if state != "running" else None,
                  action=_action("stop") if state == "running" else None,
                  href=None if session_id else f"#research-{key}")


def research_project_record(row: Any) -> Dict[str, Any]:
    status = str(row.status or "")
    if status == "awaiting_answers":
        state, reason, action = "waiting_you", "answer", _action("answer")
    elif status in ("running", "writing"):
        state, reason, action = "running", "", _action("stop")
    else:
        state, reason, action = _RESEARCH_ENDED.get(status, "done"), "", None
    phase_word = C.RESEARCH_PHASE_LABELS.get(str(row.phase or ""), "")
    base = label_for(state, reason)
    label = f"{base} · {phase_word}" if state == "running" and phase_word else base
    sid = row.session_id or None
    return record("research", row.id, state=state, reason=reason, label=label, session_id=sid,
                  project_id=_project_of(sid), title=row.title or row.question or "Research",
                  detail=row.error or "" if state == "failed" else "",
                  started_at=row.created_at, ended_at=row.finished_at if state in C.STATUS_TERMINAL_STATES else None,
                  action=action, href=f"#open=research:{row.id}")


def app_pause_records() -> List[Dict[str, Any]]:
    """Resume on the user's own hold."""
    from core import app_pause
    st = app_pause.state()
    if not st["paused"]:
        return []
    bits = [(h["reason"] or "Paused") + (f" (by {h['by']})" if h["by"] else "") for h in st["holds"]]
    return [record(C.APP_PAUSE_STATUS_KIND, "app", state="paused", reason=C.APP_PAUSE_STATUS_REASON,
                   title="Held until Resume all", detail="; ".join(bits) + ". Running work finishes; new turns, "
                   "continuations, queued chats and automations start after Resume.",
                   since=st["since"], started_at=st["since"],
                   action=_action("resume", label="Resume all") if st["manual"] else None, href="")]


def automation_run_record(run: Any, name: str = "") -> Dict[str, Any]:
    from core import run_steps
    from src.automations.scheduler.context import run_open_link
    status = str(run.status or "")
    reason = ""
    if status in _AUTOMATION_LIVE:
        state = "queued" if status in ("queued", "pending") else "running"
        if state == "running" and run.waiting_reason:
            state, reason = "waiting", "host"
    else:
        state = _AUTOMATION_ENDED.get(status, "done")
        reason = "approval" if state == "waiting_you" else ""
    try:
        summ = run_steps.summary(run.steps)
    except Exception:
        summ = {}
    n = int(summ.get("n") or 0)
    progress = [fact(n, None, "steps", f"{n} step{'s' if n != 1 else ''}")] if n else []
    return record("automation_run", run.id, state=state, reason=reason, title=name or "Automation",
                  detail=run.waiting_reason or "" if state == "waiting" else "",
                  started_at=run.started_at, ended_at=run.finished_at, progress=progress,
                  action=_action("stop") if status in _AUTOMATION_LIVE else None,
                  href=run_open_link(run.automation_id, run.id))


def lead_record(row: Any, control: Dict[str, Any], *, workers_live: bool = False,
                title: str = "") -> Dict[str, Any]:
    cstate = str(control.get("state") or "")
    creason = str(control.get("reason") or "")
    if cstate == "running":
        state, reason = "running", ""
    elif cstate == "sleeping":
        state, reason = "waiting", ("workers" if workers_live else "next_turn")
    elif cstate == "paused":
        state, reason = "paused", creason if creason in ("user", "limit", "restart") else "host"
    elif cstate == "waiting":
        state, reason = "waiting_you", ("answer" if creason == "question" else "card")
    else:
        state, reason = ("done" if creason == "goal_met" else "stopped"), ""
    act = control.get("action")
    action = dict(act) if isinstance(act, dict) else None
    progress = []
    lim = control.get("limit")
    if isinstance(lim, dict) and lim.get("limit"):
        progress.append(fact(lim.get("used"), lim.get("limit"), str(lim.get("which") or ""),
                             str(control.get("detail") or "")))
    return record("lead_run", row.id, state=state, reason=reason, label=control.get("label") or "",
                  detail="" if progress else control.get("detail") or "", session_id=row.session_id,
                  project_id=row.project_id, title=title or "Project lead", since=control.get("since"),
                  started_at=row.started_at, ended_at=row.ended_at, progress=progress, action=action,
                  href=f"#open=project:{row.project_id}" if row.project_id else None)


def lookout_record(session_id: str, state_doc: Dict[str, Any], *,
                   project_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The chat's Lookout review while it runs (server stale guard), else None."""
    since = float(state_doc.get("running_since") or 0)
    if not since or time.time() - since > C.LOOKOUT_STALE_SECONDS:
        return None
    from src.lookout.core import LOOKOUT_RUNNING_LABELS
    if state_doc.get("model_waiting"):
        state, reason, word = "waiting", "host", ""
    else:
        state, reason = "running", ""
        word = LOOKOUT_RUNNING_LABELS.get(str(state_doc.get("running_kind") or ""), LOOKOUT_RUNNING_LABELS["review"])
    base = label_for(state, reason)
    return record("lookout_review", session_id, state=state, reason=reason,
                  label=f"{base} · {word}" if word else base, session_id=session_id, project_id=project_id,
                  title="Lookout", started_at=since)


def system_review_record(owner: Any) -> Optional[Dict[str, Any]]:
    try:
        from src.lookout import review
        if not review.running(owner):
            return None
    except Exception:
        return None
    return record("lookout_review", "system", state="running", title="System review", href="#open=lookout")


# ── in-memory jobs (item talk rounds, automation replies) ─────────────────

_JOBS: Dict[str, Dict[str, Any]] = {}
_JOB_PINGED: Dict[str, float] = {}


def job_start(kind: str, rid: Any, owner: Any, *, title: str = "", base: str = "", href: Optional[str] = None,
              session_id: Optional[str] = None, cancel: Optional[Any] = None) -> str:
    """Live record of ``kind:rid`` for ``owner`` (``base`` = its running words). Returns the key. ``cancel`` =
    callable; the running record then offers Cancel (``cancel_job``)."""
    key = f"{kind}:{rid}"
    now = time.time()
    with _LOCK:
        _JOBS.pop(key, None)
        _JOBS[key] = {"kind": kind, "id": str(rid), "owner": owner, "title": title, "base": base,
                      "href": href, "session_id": session_id, "state": "running", "current": "", "n": 0,
                      "detail": "", "started_at": now, "ended_at": None, "cancel": cancel}
        while len(_JOBS) > C.STATUS_JOBS_KEPT:
            _JOBS.pop(next(iter(_JOBS)))
    changed(owner if owner is not None else "", session_id=session_id, ids=[str(rid)], what=kind)
    return key


def job_step(key: str, current: str = "", *, count: bool = True, force: bool = False) -> None:
    """The job's current activity (one step more when ``count``); pings at most every STATUS_STEPS_PING_SECONDS
    (``force``: now, e.g. the next item of a queue)."""
    now = time.time()
    with _LOCK:
        j = _JOBS.get(key)
        if j is None or j["state"] != "running":
            return
        j["current"] = " ".join(str(current or "").split())[:120]
        if count:
            j["n"] += 1
        if not force and now - _JOB_PINGED.get(key, 0.0) < C.STATUS_STEPS_PING_SECONDS:
            return
        _JOB_PINGED[key] = now
        owner, sid, rid, kind = j["owner"], j["session_id"], j["id"], j["kind"]
    changed(owner if owner is not None else "", session_id=sid, ids=[rid], what=kind)


def job_state(key: str, state: str, reason: str = "") -> None:
    """A live job waits (``waiting_you`` + reason, e.g. approval) or runs again (``running``); pings at once."""
    if state not in C.STATUS_LIVE_STATES:
        return
    with _LOCK:
        j = _JOBS.get(key)
        if j is None or j["state"] not in C.STATUS_LIVE_STATES:
            return
        if j["state"] == state and j.get("reason", "") == (reason or ""):
            return
        j.update(state=state, reason=reason or "", since=time.time())
        _JOB_PINGED.pop(key, None)
        owner, sid, rid, kind = j["owner"], j["session_id"], j["id"], j["kind"]
    changed(owner if owner is not None else "", session_id=sid, ids=[rid], what=kind)


def job_get(key: str) -> Optional[Dict[str, Any]]:
    """The job's record (None when unknown)."""
    with _LOCK:
        j = _JOBS.get(key)
        j = dict(j) if j is not None else None
    return job_record(j) if j is not None else None


def cancel_job(kind: str, rid: Any, owner: Any) -> Optional[bool]:
    """Run a live job's ``cancel``; None = no such job of ``owner`` or not cancellable."""
    with _LOCK:
        j = _JOBS.get(f"{kind}:{rid}")
        fn = j.get("cancel") if j and j["state"] == "running" and _same_owner(j.get("owner"), owner) else None
    if fn is None:
        return None
    return bool(fn())


def job_end(key: str, state: str = "done", detail: str = "") -> None:
    with _LOCK:
        j = _JOBS.get(key)
        if j is None or j["state"] not in C.STATUS_LIVE_STATES:
            return
        j.update(state=state if state in C.STATUS_TERMINAL_STATES else "done", reason="", ended_at=time.time(),
                 detail=str(detail or "")[:300])
        _JOB_PINGED.pop(key, None)
        owner, sid, rid, kind = j["owner"], j["session_id"], j["id"], j["kind"]
    changed(owner if owner is not None else "", session_id=sid, ids=[rid], what=kind)


def job_record(j: Dict[str, Any]) -> Dict[str, Any]:
    state = j["state"]
    reason = j.get("reason") or ""
    base = j.get("base") or label_for(state)
    if state == "running":
        label = f"{base} · {j['current']}" if j.get("current") else base
    else:
        label = label_for(state, reason)
    n = int(j.get("n") or 0)
    progress = [fact(n, None, "steps", f"{n} step{'s' if n != 1 else ''}")] if n else []
    action = _action("open", href=j.get("href")) if state == "waiting_you" and j.get("href") else None
    if action is None and state == "running" and j.get("cancel") is not None:
        action = _action("cancel")
    return record(j["kind"], j["id"], state=state, reason=reason, label=label, detail=j.get("detail") or "",
                  session_id=j.get("session_id"), project_id=_project_of(j.get("session_id")),
                  title=j.get("title") or "", since=j.get("since"), started_at=j["started_at"],
                  ended_at=j.get("ended_at"),
                  steps={"n": n, "current": j.get("current") or "", "kind": "tool"} if n else None,
                  progress=progress, action=action, href=j.get("href"))


def waiting_jobs(owner: Any, kind: str) -> List[Dict[str, Any]]:
    """Live ``kind`` job records of ``owner`` that wait on the user (Needs you reads these)."""
    return [r for r in _owner_jobs(owner, True) if r.get("kind") == kind and r.get("state") == "waiting_you"]


def _owner_jobs(owner: Any, live_only: bool) -> List[Dict[str, Any]]:
    cutoff = time.time() - C.STATUS_RECENT_SECONDS
    with _LOCK:
        jobs = [dict(j) for j in _JOBS.values()]
    out = []
    for j in jobs:
        if not _same_owner(j.get("owner"), owner):
            continue
        if j["state"] not in C.STATUS_LIVE_STATES and (live_only or (j.get("ended_at") or 0) < cutoff):
            continue
        out.append(job_record(j))
    return out


# ── per chat ──────────────────────────────────────────────────────────────

def _safe(fn, default):
    try:
        return fn()
    except Exception:
        logger.debug("status source not read", exc_info=True)
        return default


def for_chat(session_id: str, owner: Any, *, parts: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Every record of one chat: its turn (live, waiting or last end), helpers, wakeups, jobs, queue, goal,
    plan (idle too), research, lead run, Lookout. ``parts``: sources the caller already read (snapshot)."""
    from src.agent import autonomy, runs as agent_runs, subagents, wakeups
    sid = str(session_id)
    p = dict(parts or {})
    pid = _project_of(sid)
    turn = p.get("turn") or chat_turn(sid, owner)
    out = [turn]
    helpers = p["helpers"] if "helpers" in p else _safe(lambda: subagents.list_for_chat(sid, limit=50), [])
    for h in helpers:
        out.append(helper_record(h, sid, pid))
    pending = p["wakeups"] if "wakeups" in p else _safe(lambda: wakeups.list_for_chat(sid, pending_only=True), [])
    paused_rows = p["paused"] if "paused" in p else _safe(lambda: wakeups.list_paused(sid), [])
    for w in list(pending) + list(paused_rows):
        if w.get("origin") != "goal":
            out.append(wakeup_record(w, sid, pid))
    jobs = p["bg_jobs"] if "bg_jobs" in p else _safe(lambda: _bg_jobs(sid, owner), [])
    for j in jobs:
        out.append(bg_job_record(j, sid, pid))
    queued = p["queued"] if "queued" in p else _safe(lambda: _queue_for_chat(owner, sid), [])
    qpaused = bool(p.get("queue_paused")) if "queue_paused" in p else _safe(lambda: _queue_paused(owner), False)
    for q in queued:
        out.append(queue_record(q, paused=qpaused, project_id=pid))
    busy = agent_runs.is_busy(sid)
    goal = p["goal"] if "goal" in p else _safe(lambda: _goal(sid), None)
    chat_paused = _safe(lambda: autonomy.paused(sid), False)
    if goal:
        out.append(goal_record(goal, busy=busy, paused=chat_paused, project_id=pid))
    live_helpers = any(h.get("status") in subagents.LIVE for h in helpers)
    plan = p["plan"] if "plan" in p else _safe(lambda: _plan(owner, sid), None)
    if plan:
        running = busy or live_helpers or bool(pending) or bool(goal and goal.get("status") == "active")
        out.append(plan_record(plan, running=running, project_id=pid))
    out.extend(_research_for_chat(sid, owner))
    lead = p["project_run"] if "project_run" in p else _safe(lambda: _lead_for_chat(sid), None)
    if lead:
        rec = _lead_from_chat_control(lead, sid)
        if rec:
            out.append(rec)
    look = _safe(lambda: _lookout_for_chat(sid, pid), None)
    if look:
        out.append(look)
    parked = _safe(lambda: _parked_since(sid), None)
    if parked is not None:
        have = {r["key"] for r in out}
        held = _safe(lambda: wakeups.list_paused(sid, include_held=True), [])
        out.extend(wakeup_record(w, sid, pid) for w in held
                   if w.get("origin") != "goal" and f"wakeup:{w.get('id')}" not in have)
        out = [_parked(r, parked[0]) for r in out]
    return out


_PARKED_KINDS = ("plan", "goal", "wakeup", "queue_item")


def _parked_since(sid: str) -> Optional[Tuple[Any]]:
    """(archived_at,) of an archived / trashed chat (``(None,)`` when unknown), else None (live or gone)."""
    from src.data import lifecycle_reads
    hit = lifecycle_reads.parked_chats([sid])
    return (hit[sid],) if sid in hit else None


def _parked(rec: Dict[str, Any], at: Any) -> Dict[str, Any]:
    """Plan / goal / wakeup / queue record of an archived chat: ``paused:archived``, clock frozen at ``at``,
    no action (restore first)."""
    if rec.get("kind") not in _PARKED_KINDS:
        return rec
    if rec["kind"] == "plan":
        if rec.get("state") not in ("waiting_you", "running", "idle"):
            return rec
    elif not is_live(rec):
        return rec
    frozen = _iso(at) or rec.get("ended_at") or _iso(time.time())
    if rec.get("ended_at") and (_epoch(rec["ended_at"]) or 0) < (_epoch(frozen) or 0):
        frozen = rec["ended_at"]
    return {**rec, "state": "paused", "reason": "archived", "label": label_for("paused", "archived"),
            "since": frozen, "ended_at": frozen, "action": None}


def _bg_jobs(sid: str, owner: Any) -> List[dict]:
    from src.sandbox import bg_jobs
    return bg_jobs.list_for_chat(sid, owner)


def _queue_for_chat(owner: Any, sid: str) -> List[dict]:
    from src.agent import chat_queue
    return chat_queue.for_chat(owner, sid)


def _queue_paused(owner: Any) -> bool:
    from src.agent import chat_queue
    st = chat_queue.state(owner)
    return bool(st.get("paused") or st.get("hold_until"))


def _goal(sid: str) -> Optional[dict]:
    from src.agent import goals
    return goals.active(sid)


def _plan(owner: Any, sid: str) -> Optional[dict]:
    from src.plans import store as plans_store
    return plans_store.current(owner, sid)


def _lead_for_chat(sid: str) -> Optional[dict]:
    from src.agent import lead
    return lead.chat_run_control(sid)


def _lead_from_chat_control(lead: Dict[str, Any], sid: str) -> Optional[Dict[str, Any]]:
    """Lead record from ``lead.chat_run_control`` (Goal tab payload)."""
    from types import SimpleNamespace
    control = lead.get("control") or {}
    run_id = lead.get("run_id")
    if not run_id:
        return None
    row = None
    try:
        from core.database import LeadRun, SessionLocal
        with SessionLocal() as db:
            row = db.query(LeadRun).filter(LeadRun.id == run_id).first()
            if row is not None:
                db.expunge(row)
    except Exception:
        row = None
    row = row or SimpleNamespace(id=run_id, session_id=sid, project_id=lead.get("project_id"),
                                 started_at=None, ended_at=None)
    return lead_record(row, control, workers_live=bool(_live_workers([run_id]).get(run_id)),
                       title=_project_names([row.project_id]).get(row.project_id or "", ""))


def _lookout_for_chat(sid: str, pid: Optional[str]) -> Optional[Dict[str, Any]]:
    from src.lookout import core as lookout
    if not os.path.exists(lookout._path(sid)):
        return None
    return lookout_record(sid, lookout.load(sid), project_id=pid)


def _research_for_chat(sid: str, owner: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    handler = _research_handler()
    tasks = dict(getattr(handler, "_active_tasks", None) or {}) if handler is not None else {}
    for key, entry in tasks.items():
        if not isinstance(entry, dict) or entry.get("status") != "running" or entry.get("project_id"):
            continue
        if (key == sid or entry.get("chat_id") == sid) and _same_owner(entry.get("owner"), owner):
            out.append(research_entry_record(key, entry, sid))
    try:
        from core.database import ResearchProject, SessionLocal
        from src.agent.autonomy import owner_clause
        with SessionLocal() as db:
            rows = (db.query(ResearchProject).filter(ResearchProject.session_id == sid,
                                                     owner_clause(ResearchProject.owner, owner),
                                                     ResearchProject.status.in_(_RESEARCH_LIVE)).all())
        out.extend(research_project_record(r) for r in rows)
    except Exception:
        logger.debug("research projects not read for %s", sid, exc_info=True)
    return out


def _same_owner(a: Any, b: Any) -> bool:
    from core.owner_identity import row_owner
    return row_owner(a) == row_owner(b)


# ── per owner ─────────────────────────────────────────────────────────────

def _live_workers(run_ids: List[str]) -> Dict[str, bool]:
    if not run_ids:
        return {}
    try:
        from core.database import LeadWorker, SessionLocal
        from src.agent.lead.state import LIVE
        with SessionLocal() as db:
            rows = db.query(LeadWorker.lead_id).filter(LeadWorker.lead_id.in_(run_ids),
                                                       LeadWorker.status.in_(LIVE)).distinct().all()
        return {str(r[0]): True for r in rows}
    except Exception:
        return {}


def _project_names(pids: Iterable[Optional[str]]) -> Dict[str, str]:
    ids = [p for p in dict.fromkeys(pids) if p]
    if not ids:
        return {}
    try:
        from core.database import Project, SessionLocal
        with SessionLocal() as db:
            return {str(i): str(n or "") for i, n in db.query(Project.id, Project.name).filter(Project.id.in_(ids))}
    except Exception:
        return {}


def _owned_chats(owner: Any, sids: Iterable[str]) -> Dict[str, str]:
    """{chat id: title} of ``sids`` the owner holds."""
    ids = [s for s in dict.fromkeys(sids) if s]
    if not ids:
        return {}
    from core.database import Session as DbSession, SessionLocal
    from src.agent.autonomy import owner_clause
    with SessionLocal() as db:
        rows = (db.query(DbSession.id, DbSession.name)
                .filter(DbSession.id.in_(ids), owner_clause(DbSession.owner, owner)).all())
    return {str(i): str(n or "") for i, n in rows}


def _owner_turns(owner: Any, waiting: Dict[str, str], live_only: bool) -> List[Dict[str, Any]]:
    from src.agent import runs as agent_runs
    sids = set(agent_runs._RUNS) | set(agent_runs._PREPARING) | set(waiting)
    titles = _owned_chats(owner, sids)
    out = []
    for sid, title in titles.items():
        core = _turn_core(sid, waiting.get(sid, ""))
        if core["state"] == "idle" or (live_only and core["state"] not in C.STATUS_LIVE_STATES):
            continue
        if core["state"] == "waiting_you" and core["reason"] == "plan":
            continue
        out.append(record("chat_turn", sid, state=core["state"], reason=core["reason"], label=core["label"],
                          detail=core["detail"], session_id=sid, project_id=_project_of(sid), title=title,
                          since=core["since"], started_at=core["started_at"], ended_at=core["ended_at"],
                          phase=core["phase"], steps=core["steps"], progress=core["progress"],
                          action=core["action"]))
    return out


def _owner_rows(owner: Any, live_only: bool) -> Dict[str, list]:
    """Owner's background rows in one session: helpers, wakeups, goals, plans, lead runs, research projects,
    automation runs (live; ``live_only=False`` adds the recently ended)."""
    from core.database import (Automation, AutomationRun, ChatGoal, ChatHelper, ChatPlan, ChatWakeup, LeadRun,
                               ResearchProject, SessionLocal)
    from src.agent.autonomy import owner_clause
    from src.agent import subagents
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=C.STATUS_RECENT_SECONDS)
    out: Dict[str, list] = {}
    with SessionLocal() as db:
        hq = db.query(ChatHelper.session_id).filter(owner_clause(ChatHelper.owner, owner))
        hq = hq.filter(ChatHelper.status.in_(subagents.LIVE)) if live_only else hq.filter(
            (ChatHelper.status.in_(subagents.LIVE)) | (ChatHelper.finished_at >= cutoff))
        out["helper_chats"] = sorted({r[0] for r in hq.distinct().all()})
        out["wakeup_chats"] = sorted({r[0] for r in db.query(ChatWakeup.session_id).filter(
            owner_clause(ChatWakeup.owner, owner),
            ChatWakeup.status.in_(("pending", "due", "firing", "paused"))).distinct().all()})
        out["goal_chats"] = sorted({r[0] for r in db.query(ChatGoal.session_id).filter(
            owner_clause(ChatGoal.owner, owner), ChatGoal.status == "active").distinct().all()})
        out["plan_chats"] = sorted({r[0] for r in db.query(ChatPlan.session_id).filter(
            owner_clause(ChatPlan.owner, owner), ChatPlan.session_id.isnot(None),
            ChatPlan.status.in_(("approved", "verifying", "proposed"))).distinct().all()})
        lq = db.query(LeadRun).filter(owner_clause(LeadRun.owner, owner))
        lq = lq.filter(LeadRun.status == "active") if live_only else lq.filter(
            (LeadRun.status == "active") | (LeadRun.ended_at >= cutoff))
        out["lead_runs"] = []
        from src.agent.lead.control import run_control
        for r in lq.all():
            try:
                out["lead_runs"].append((r, run_control(db, r)))
            except Exception:
                logger.debug("lead run control not read for %s", r.id, exc_info=True)
        rq = db.query(ResearchProject).filter(owner_clause(ResearchProject.owner, owner))
        rq = rq.filter(ResearchProject.status.in_(_RESEARCH_LIVE)) if live_only else rq.filter(
            (ResearchProject.status.in_(_RESEARCH_LIVE)) | (ResearchProject.finished_at >= cutoff))
        out["research_projects"] = rq.all()
        aq = (db.query(AutomationRun, Automation.name).join(Automation, AutomationRun.automation_id == Automation.id)
              .filter(owner_clause(Automation.owner, owner)))
        aq = aq.filter(AutomationRun.status.in_(_AUTOMATION_LIVE)) if live_only else aq.filter(
            (AutomationRun.status.in_(_AUTOMATION_LIVE)) | (AutomationRun.finished_at >= cutoff))
        out["automation_runs"] = aq.order_by(AutomationRun.started_at.desc()).limit(C.STATUS_LIST_MAX).all()
        for r in [x for x, _c in out["lead_runs"]] + out["research_projects"] + [a for a, _n in out["automation_runs"]]:
            db.expunge(r)
    return out


def _owner_bg_chats(owner: Any) -> List[str]:
    try:
        from src.sandbox import bg_jobs
        who = str(owner or "").strip().casefold()
        return sorted({str(r.get("session_id")) for r in bg_jobs._load().values()
                       if r.get("session_id") and (not who or str(bg_jobs._owner_of(r) or "").strip().casefold()
                                                   in ("", who))})
    except Exception:
        return []


def _owner_lookout(owner: Any) -> List[Dict[str, Any]]:
    """Chats whose Lookout runs: state files written within the stale guard."""
    from src.lookout import core as lookout
    try:
        names = os.listdir(C.LOOKOUT_DIR)
    except OSError:
        return []
    now = time.time()
    docs = {}
    for name in names:
        path = os.path.join(C.LOOKOUT_DIR, name)
        if not name.endswith(".json"):
            continue
        try:
            if now - os.path.getmtime(path) > C.LOOKOUT_STALE_SECONDS:
                continue
        except OSError:
            continue
        doc = lookout.load(name[:-5])
        sid = str(doc.get("session_id") or "")
        if sid and doc.get("running_since"):
            docs[sid] = doc
    owned = _owned_chats(owner, docs)
    out = []
    for sid in owned:
        rec = lookout_record(sid, docs[sid], project_id=_project_of(sid))
        if rec:
            out.append(rec)
    return out


def for_owner(owner: Any, *, live_only: bool = True) -> List[Dict[str, Any]]:
    """Owner's records across chats, projects, research and automations (Running list, badge count).
    ``live_only=False`` adds records that ended within ``STATUS_RECENT_SECONDS``."""
    from src.agent import autonomy, chat_queue, runs as agent_runs, subagents, wakeups, goals
    from src.plans import store as plans_store
    waiting = _safe(lambda: waiting_map(owner, None), {})
    out: List[Dict[str, Any]] = _safe(lambda: _owner_turns(owner, waiting, live_only), [])
    rows = _safe(lambda: _owner_rows(owner, live_only), {})
    titles = _safe(lambda: _owned_chats(owner, set(rows.get("helper_chats", [])) | set(rows.get("wakeup_chats", []))
                                        | set(rows.get("goal_chats", [])) | set(rows.get("plan_chats", []))
                                        | set(_owner_bg_chats(owner))), {})
    cutoff = time.time() - C.STATUS_RECENT_SECONDS
    busy_chats = set()
    for sid in rows.get("helper_chats", []):
        for h in _safe(lambda: subagents.list_for_chat(sid, live_only=live_only, limit=50), []):
            rec = helper_record(h, sid, _project_of(sid))
            if is_live(rec) or (_epoch(rec["ended_at"]) or 0) >= cutoff:
                out.append(rec)
            if h.get("status") in subagents.LIVE:
                busy_chats.add(sid)
    for sid in rows.get("wakeup_chats", []):
        ws = _safe(lambda: wakeups.list_for_chat(sid, pending_only=True), []) + _safe(
            lambda: wakeups.list_paused(sid), [])
        if ws:
            busy_chats.add(sid)
        out.extend(wakeup_record(w, sid, _project_of(sid)) for w in ws if w.get("origin") != "goal")
    for sid in _owner_bg_chats(owner):
        if sid not in titles:
            continue
        for j in _safe(lambda: _bg_jobs(sid, owner), []):
            rec = bg_job_record(j, sid, _project_of(sid))
            if not live_only or is_live(rec):
                out.append(rec)
    summary = _safe(lambda: chat_queue.live_summary(owner), {"items": [], "paused": False, "hold_clock": ""})
    qpaused = bool(summary.get("paused") or summary.get("hold_clock"))
    out.extend(queue_record(q, paused=qpaused, project_id=_project_of(q.get("session_id")))
               for q in summary.get("items") or [])
    for sid in rows.get("goal_chats", []):
        g = _safe(lambda: goals.active(sid), None)
        if g:
            busy_chats.add(sid)
            out.append(goal_record(g, busy=agent_runs.is_busy(sid), paused=_safe(lambda: autonomy.paused(sid), False),
                                   project_id=_project_of(sid)))
    plan_sids = [s for s in rows.get("plan_chats", []) if s in titles]
    plans = _safe(lambda: plans_store.current_for_chats(owner, plan_sids), {})
    for sid, plan in plans.items():
        running = agent_runs.is_busy(sid) or sid in busy_chats
        rec = plan_record(plan, running=running, project_id=_project_of(sid))
        if not live_only or is_live(rec):
            out.append(rec)
    out.extend(_owner_research(owner, rows.get("research_projects", []), live_only))
    for run, name in rows.get("automation_runs", []):
        out.append(automation_run_record(run, name))
    lead_rows = rows.get("lead_runs", [])
    live_ws = _live_workers([r.id for r, _c in lead_rows])
    names = _project_names(r.project_id for r, _c in lead_rows)
    for r, control in lead_rows:
        out.append(lead_record(r, control, workers_live=bool(live_ws.get(r.id)),
                               title=names.get(r.project_id or "", "")))
    out.extend(_safe(lambda: _owner_lookout(owner), []))
    sysrev = system_review_record(owner)
    if sysrev:
        out.append(sysrev)
    out.extend(_safe(lambda: _model_hosts(owner), []))
    out.extend(_safe(lambda: _owner_jobs(owner, live_only), []))
    out.extend(_safe(lambda: app_pause_records(), []))
    if live_only:
        out = [r for r in out if is_live(r)]
    out = _safe(lambda: _without_parked(owner, out), out)
    for r in out:
        if r.get("session_id") and not r.get("title") and r["kind"] == "chat_turn":
            r["title"] = titles.get(r["session_id"], "")
    out.sort(key=lambda r: (r.get("project_id") or "", r.get("session_id") or "", _KIND_ORDER.get(r["kind"], 99),
                            r.get("started_at") or ""))
    return out[:C.STATUS_LIST_MAX]


def _without_parked(owner: Any, records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Running lists nothing of archived / trashed chats or projects."""
    from src.data import lifecycle, lifecycle_reads
    chats = set(lifecycle_reads.parked_chats({r["session_id"] for r in records if r.get("session_id")}))
    projects = lifecycle.hidden_project_ids(owner or None) if any(r.get("project_id") for r in records) else set()
    if not chats and not projects:
        return records
    return [r for r in records if r.get("session_id") not in chats and r.get("project_id") not in projects]


def _model_hosts(owner: Any) -> List[Dict[str, Any]]:
    from src.models import autofit
    return autofit.status_records(owner)


def _owner_research(owner: Any, project_rows: list, live_only: bool) -> List[Dict[str, Any]]:
    out = [research_project_record(r) for r in project_rows]
    run_ids = {r.run_id for r in project_rows if r.run_id}
    handler = _research_handler()
    for key, entry in list((getattr(handler, "_active_tasks", None) or {}).items()):
        if not isinstance(entry, dict) or entry.get("project_id") or key in run_ids:
            continue
        if not _same_owner(entry.get("owner"), owner):
            continue
        if entry.get("status") != "running" and live_only:
            continue
        out.append(research_entry_record(key, entry, key))
    return out


def count(records: Iterable[Dict[str, Any]]) -> int:
    return sum(1 for r in records if is_live(r))


def find(owner: Any, kind: str, rid: str) -> Optional[Dict[str, Any]]:
    """One record of the owner by kind + id (after an action), else None."""
    key = f"{kind}:{rid}"
    if kind == "chat_turn":
        return chat_turn(rid, owner)
    for rec in for_owner(owner, live_only=False):
        if rec["key"] == key:
            return rec
    return None
