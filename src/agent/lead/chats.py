"""Project lead: slots, lead / worker chats, hand off, waking the lead."""
from __future__ import annotations

import asyncio
import logging
import re
import uuid
from typing import Any, Dict, Optional
from core.jsonutil import loads_or
from src.agent import lead as _lead
from .state import (
    AWAITING,
    LIVE,
    LeadError,
    ORIGIN,
    SCOPING,
    WORKING,
    _active_run_for_lead_chat,
    _forget_members,
    _limit_arg,
    _owner,
    _ping,
    _run_row,
    _short,
    _utcnow,
    _workers,
    default_limits,
    limit_caps,
)

logger = logging.getLogger(__name__)


# ── slots ─────────────────────────────────────────────────────────────────

async def slots(run: Dict[str, Any]) -> Dict[str, Any]:
    """Workers at once: the lead host's slots minus one for Lookout / the lead (remote: a fixed cap)."""
    from src.constants import LEAD_REMOTE_PARALLEL, LEAD_SLOT_RESERVE
    url, model = "", None
    try:
        from core.database import Session as DbSession
        db = _lead._db()
        try:
            row = db.query(DbSession.endpoint_url, DbSession.model).filter(DbSession.id == run["session_id"]).first()
            if row:
                url, model = str(row[0] or ""), (row[1] or None)
        finally:
            db.close()
    except Exception:
        url, model = "", None
    total, source = None, "unknown"
    try:
        from src.automations.run_gate import probe_slots
        info = await probe_slots(url or None, model)
        total, source = info.get("total"), str(info.get("source") or "")
    except Exception:
        logger.debug("slot probe failed for the lead", exc_info=True)
    if total is None:
        host = LEAD_REMOTE_PARALLEL
    else:
        host = max(1, int(total) - LEAD_SLOT_RESERVE)
    parallel = max(1, min(host, int(run["limits"]["chats"])))
    mode = worker_mode(run.get("project_id"))
    cache_local = bool(total is not None and url and _local_cache_host(url))
    suggest = cache_local and parallel > 1 and not mode
    if mode == WORKERS_SERIAL:
        parallel = host = 1
    return {"total": total, "parallel": parallel, "host_parallel": host, "reserve": LEAD_SLOT_RESERVE,
            "source": source, "worker_mode": mode or "", "suggest_one_at_a_time": suggest}


WORKERS_SERIAL, WORKERS_PARALLEL = "serial", "parallel"


def _local_cache_host(url: str) -> bool:
    """Local server whose shared KV cache workers would evict from each other."""
    try:
        from src.models.llm.hosts import _is_managed_stream_endpoint
        return _is_managed_stream_endpoint(url)
    except Exception:
        return False


def worker_mode(project_id: Optional[str]) -> str:
    """Project's lead worker mode: "" (not chosen: parallel), parallel or serial."""
    if not project_id:
        return ""
    try:
        from core.database import Project
        db = _lead._db()
        try:
            value = db.query(Project.worker_mode).filter(Project.id == project_id).scalar()
        finally:
            db.close()
    except Exception:
        return ""
    return value if value in (WORKERS_SERIAL, WORKERS_PARALLEL) else ""


def set_worker_mode(project_id: str, mode: str) -> str:
    """User's choice on the Overview suggestion; ValueError on an unknown mode."""
    if mode not in (WORKERS_SERIAL, WORKERS_PARALLEL):
        raise ValueError("mode must be serial or parallel")
    from core.database import Project
    db = _lead._db()
    try:
        row = db.query(Project).filter(Project.id == project_id).first()
        if row is None:
            raise ValueError("No such project.")
        row.worker_mode = mode
        db.commit()
    finally:
        db.close()
    return mode


# ── chats ─────────────────────────────────────────────────────────────────

def _session_manager():
    from core.models import get_session_manager_instance
    return get_session_manager_instance()


def _new_chat(owner: Any, name: str, *, project_id: str, source_sid: Optional[str] = None) -> str:
    """Agent chat in the project with the source chat's model (else the default chat model)."""
    from src.tools.impl import session_tools
    from src.projects import store as projects
    sm = _lead._session_manager()
    if sm is None:
        raise LeadError("The chat store is not ready.", 503)
    source = None
    if source_sid:
        try:
            source = sm.get_session(source_sid)
        except Exception:
            source = None
    if source is not None and str(getattr(source, "model", "") or ""):
        url, model = str(getattr(source, "endpoint_url", "") or ""), str(source.model)
        headers, endpoint_id = dict(getattr(source, "headers", None) or {}), getattr(source, "endpoint_id", None)
    else:
        runtime = session_tools._default_chat_runtime(_owner(owner) or None)
        if runtime is None:
            source = _newest_project_chat(sm, owner, project_id)
        if runtime is None and source is None:
            raise LeadError("No default chat model is set (Settings > Roles > Main).", 409)
        if runtime is not None:
            url, model, headers, endpoint_id = runtime
        else:
            url, model = str(getattr(source, "endpoint_url", "") or ""), str(source.model)
            headers, endpoint_id = dict(getattr(source, "headers", None) or {}), getattr(source, "endpoint_id", None)
    sid = uuid.uuid4().hex[:8]
    sm.create_session(session_id=sid, name=name[:80] or "Worker", endpoint_url=url, model=model,
                      owner=_owner(owner) or None, headers=headers, endpoint_id=endpoint_id)
    if source is not None:
        try:
            session_tools._copy_session_settings(sm, sid, source)
        except Exception:
            logger.debug("worker chat settings not copied", exc_info=True)
    _set_agent_mode(sid)
    projects.add_chat(_owner(owner) or None, project_id, sid)
    return sid


def _newest_project_chat(sm, owner: Any, project_id: str):
    try:
        from src.projects import store as projects
        rows = [c for c in projects.chats(_owner(owner) or None, project_id) if not c.get("trashed")]
        rows.sort(key=lambda c: c.get("last_message_at") or "", reverse=True)
        for c in rows:
            sess = sm.get_session(c["id"])
            if sess is not None and str(getattr(sess, "model", "") or ""):
                return sess
    except Exception:
        logger.debug("project chat model not found", exc_info=True)
    return None


def _set_agent_mode(session_id: str) -> None:
    from core.database import Session as DbSession
    db = _lead._db()
    try:
        row = db.query(DbSession).filter(DbSession.id == session_id).first()
        if row is not None:
            row.mode = "agent"
            db.commit()
    finally:
        db.close()
    try:
        mem = _lead._session_manager().sessions.get(session_id)
        if mem is not None:
            mem.mode = "agent"
    except Exception:
        pass


def _save_message(session_id: str, role: str, text: str, meta: Optional[dict] = None) -> bool:
    try:
        from core.models import ChatMessage
        sm = _lead._session_manager()
        if sm is None or sm.get_session(session_id) is None:
            return False
        sm.add_message(session_id, ChatMessage(role, text, metadata=meta or None))
        sm.save_sessions()
        return True
    except Exception:
        logger.debug("lead message not saved in %s", session_id, exc_info=True)
        return False


def _last_report(session_id: str) -> str:
    """Newest answer of the chat itself; server notices (the goal's end card) skipped."""
    try:
        from core.database import ChatMessage, SessionLocal
        with SessionLocal() as db:
            rows = (db.query(ChatMessage.content, ChatMessage.meta_data)
                    .filter(ChatMessage.session_id == session_id, ChatMessage.role == "assistant")
                    .order_by(ChatMessage.timestamp.desc()).limit(8).all())
    except Exception:
        return ""
    for content, meta in rows:
        if meta and '"autonomy_notice"' in str(meta):
            continue
        if str(content or "").strip():
            return str(content)
    return ""


_MARKS = re.compile(r"(\*\*|__|`+|^\s*(?:#{1,6}|>)\s*)", re.M)


def _plain(text: Any) -> str:
    """One display line without markdown marks."""
    return " ".join(_MARKS.sub("", str(text or "")).split())


_SENTENCE = re.compile(r"(?<=[.!?])\s*(?=[A-Z])")


def _tail(text: Any, limit: int) -> str:
    """End of an answer, at most ``limit`` chars from a sentence start: a worker's report ends its final answer
    (a turn's rounds are saved run together, so its last paragraph can hold all of them)."""
    parts = [p.strip() for p in re.split(r"\n\s*\n", str(text or "")) if p.strip()]
    value = " ".join(_plain(parts[-1]).split()) if parts else ""
    if len(value) <= limit:
        return value
    window = value[-(limit - 1):]
    m = _SENTENCE.search(window)
    return "…" + (window[m.end():] if m and m.end() < len(window) - 20 else window)


def _last_line(session_id: str) -> str:
    from src.constants import LEAD_LAST_LINE_CHARS
    lines = [ln.strip() for ln in _last_report(session_id).split("\n") if ln.strip()]
    return _short(_plain(lines[-1]), LEAD_LAST_LINE_CHARS) if lines else ""


# ── hand off (the user) ───────────────────────────────────────────────────

def _goal_text(goal: str, done_when: str) -> str:
    return goal + (f"\nDone when: {done_when}" if done_when else "")


def _how_to(project_id: Optional[str]) -> str:
    """Lead-only instructions of a project kind (kept out of the user-facing goal)."""
    from src.constants import PROJECT_KIND_WIKI_REVIEW, REVIEW_LIST_INSTRUCTIONS, WIKI_REVIEW_INSTRUCTIONS
    from src.projects.review_lists import list_of_kind, self_walk
    db = _lead._db()
    try:
        kind = _project_kind(db, project_id)
    finally:
        db.close()
    if kind == PROJECT_KIND_WIKI_REVIEW:
        return WIKI_REVIEW_INSTRUCTIONS
    lst = list_of_kind(kind)
    if self_walk(lst):
        return REVIEW_LIST_INSTRUCTIONS[lst]
    return ("How to review: scope (manage_review pack), one question round, the brief, the user's Start, then "
            "walk the items with the user. " + REVIEW_LIST_INSTRUCTIONS[lst]) if lst in REVIEW_LIST_INSTRUCTIONS else ""


async def hand_off(owner: Any, project_id: str, *, goal: Any, done_when: Any = "", session_id: Any = None,
                   limits: Optional[dict] = None, persona: Any = None, wait: bool = False) -> Dict[str, Any]:
    """New run: lead chat (given or new) with the project Goal; its first turn starts now. ``wait``: a run with no
    brief to write (a review the user walks alone) sleeps until the user's first answer."""
    from core.database import LeadRun
    from src.agent import goals
    from src.constants import LEAD_TEXT_MAX_CHARS
    from src.projects import store as projects
    goal = str(goal or "").strip()[:LEAD_TEXT_MAX_CHARS]
    done_when = str(done_when or "").strip()[:LEAD_TEXT_MAX_CHARS]
    if not goal:
        raise LeadError("Say what the project should reach (goal).")
    try:
        project = await asyncio.to_thread(projects.get, owner, project_id, detail=False)
    except projects.ProjectError as exc:
        raise LeadError(str(exc), getattr(exc, "status", 404))
    if project.get("status") != projects.ACTIVE:
        raise LeadError("The project is archived; restore it first.", 409)
    if _lead.active_run_ids(owner, project_id) and _one_run_kind(project_id):
        raise LeadError("This kind of project runs one lead at a time (its walk and Start are the project's): "
                        "steer or resume it, or Stop it first.", 409)
    sid = str(session_id or "").strip()
    if sid:
        _refuse_busy_chat(sid)
        info = projects.project_of_session(sid, _owner(owner) or None)
        if info is None or info["id"] != project_id:
            try:
                await asyncio.to_thread(projects.add_chat, _owner(owner) or None, project_id, sid)
            except projects.ProjectError as exc:
                raise LeadError(str(exc), getattr(exc, "status", 409))
        _set_agent_mode(sid)
    else:
        sid = await asyncio.to_thread(_new_chat, owner, f"Lead: {_short(goal, 60)}", project_id=project_id)
    d, cap = default_limits(), limit_caps()
    lim = limits or {}
    row = LeadRun(id="ld-" + uuid.uuid4().hex[:10], kind="project", project_id=project_id, session_id=sid,
                  owner=_owner(owner) or None, goal=goal, done_when=done_when, status="active",
                  max_hours=_limit_arg(lim.get("hours"), d["hours"], cap["hours"]),
                  max_turns=_limit_arg(lim.get("turns"), d["turns"], cap["turns"]),
                  max_chats=_limit_arg(lim.get("chats"), d["chats"], cap["chats"]),
                  phase=WORKING if wait else SCOPING)
    db = _lead._db()
    try:
        db.add(row)
        db.commit()
        run_id = row.id
    finally:
        db.close()
    _forget_members()
    _ping(owner, project_id, "lead")
    how = await asyncio.to_thread(_how_to, project_id)
    await asyncio.to_thread(goals.start, sid, owner, _goal_text(goal, done_when))
    text = f"Hand off: {goal}" + (f"\n\nDone when: {done_when}" if done_when else "")
    await asyncio.to_thread(_save_message, sid, "user", text, {"lead_handoff": run_id})
    request = {"mode": "agent"}
    if persona:
        request["preset_id"] = _persona_id(persona)
    _log(sid, owner, "lead_started", ref=run_id, detail=goal[:300])
    if wait:
        return get(owner, run_id)
    _wake_now(sid, owner, note=("The user handed the project to you. Read the project first; clear enough: "
                                "write the brief, plan and start the workers; not clear: ask what you need."
                                + (f" {how}" if how else "")),
              request=request, authority=None)
    return get(owner, run_id)


def _one_run_kind(project_id: str) -> bool:
    """Review / restructure projects: one active run (the walk, slice and Start belong to the project)."""
    from src.constants import REVIEW_SELF_WALK_KINDS
    db = _lead._db()
    try:
        return _project_kind(db, project_id) in (*_start_kinds(), *REVIEW_SELF_WALK_KINDS)
    finally:
        db.close()


def _refuse_busy_chat(sid: str) -> None:
    """A chat leading or working in another active run can't become a lead (that run would be orphaned)."""
    db = _lead._db()
    try:
        if _active_run_for_lead_chat(db, sid) is not None:
            raise LeadError("That chat already leads another run; stop that run first.", 409)
        w = _lead._worker_for_chat(db, sid)
        run = _run_row(db, w.lead_id) if w is not None and w.status in LIVE else None
        if run is not None and run.status == "active":
            raise LeadError("That chat is a worker of a project lead at work; pick another chat.", 409)
    finally:
        db.close()


def get(owner: Any, run_id: str) -> Optional[Dict[str, Any]]:
    db = _lead._db()
    try:
        row = _run_row(db, run_id)
        if row is None or (_owner(owner) and _owner(row.owner) != _owner(owner)):
            return None
        return _run_view(db, row)
    finally:
        db.close()


def _persona_id(value: Any) -> str:
    from src.agent.personas import registry as personas
    text = str(value or "").strip()
    return text if personas.is_persona_id(text) else (personas.PREFIX + text if text else "")


def _log(session_id: str, owner: Any, event: str, *, ref: str = "", detail: str = "") -> None:
    try:
        from src.agent import autonomy
        autonomy.log(session_id, owner, event, ref=ref or None, by="lead", detail=detail)
    except Exception:
        pass


# ── waking the lead ───────────────────────────────────────────────────────

def _wake_now(session_id: str, owner: Any, *, note: str, request: Any = None, authority: Any = None,
              origin: str = ORIGIN) -> Optional[str]:
    """One lead wakeup, fired now (a run streaming there takes the events at its next step instead)."""
    from src.agent import autonomy, wakeups
    try:
        from src.agent import runs as agent_runs
        if agent_runs.is_active(session_id):
            return None
    except Exception:
        pass
    if request is None and authority is None:
        request, authority = autonomy._last_sealed(session_id)
    _drop_later_retry(session_id, origin)
    wid = wakeups.add_server(session_id, owner, kind="turn_end", origin=origin, note=note,
                             request=request, authority=authority)
    wakeups.fire_turn_end(session_id, turn_id=None)
    return wid


def _drop_later_retry(session_id: str, origin: str) -> None:
    """A failed turn's retry, due later, would swallow this wakeup (dedupe) and keep it waiting: it goes;
    the new turn runs now and a failure of it counts as a first one."""
    from core.database import ChatWakeup
    db = _lead._db()
    try:
        rows = db.query(ChatWakeup).filter(ChatWakeup.session_id == session_id, ChatWakeup.status == "due",
                                           ChatWakeup.kind == "turn_end", ChatWakeup.origin == origin,
                                           ChatWakeup.due_at > _utcnow()).all()
        for r in rows:
            r.status, r.reason = "cancelled", "a new turn starts now"
        db.commit()
    finally:
        db.close()


def _event(run_id: str, kind: str, text: str, *, worker_id: Optional[str] = None) -> None:
    from core.database import LeadEvent
    db = _lead._db()
    try:
        db.add(LeadEvent(lead_id=run_id, worker_id=worker_id, kind=kind, text=str(text or "")))
        db.commit()
    finally:
        db.close()


def _wake_run(run_id: str, note: str) -> None:
    db = _lead._db()
    try:
        row = _run_row(db, run_id)
        if row is None or row.status != "active":
            return
        if _lead.holds_events(row):
            return
        sid, owner = row.session_id, row.owner
    finally:
        db.close()
    _wake_now(sid, owner, note=note)


def _undelivered(db, run_id: str) -> list:
    from core.database import LeadEvent
    return (db.query(LeadEvent).filter(LeadEvent.lead_id == run_id, LeadEvent.delivered.is_(False))
            .order_by(LeadEvent.id.asc()).all())


def close_walked(session_id: str, *, turn_ended: bool = False) -> bool:
    """End the run of a review the user walked alone, once they reached its end and every answer is carried out.
    True = ended. ``turn_ended``: called as the lead's turn ends."""
    if not _lead.in_run(session_id) or (not turn_ended and _lead._turn_running(session_id)):
        return False
    from src.projects import review_lists
    from src.questions import store as questions
    db = _lead._db()
    try:
        row = _active_run_for_lead_chat(db, session_id)
        walk = _walk(db, row) if row is not None else None
        if (not walk or not walk.get("done") or not review_lists.self_walk(walk.get("list")) or _undelivered(db, row.id)
                or questions.cards(run_id=row.id, status=("open",), any_owner=True, limit=1)):
            return False
        run_id = row.id
    finally:
        db.close()
    _lead.end_run(run_id, "done", "You reached the end of the review.", report=False)
    return True


def sleeps(session_id: str) -> bool:
    """Lead turn ended: True = sleep (workers at work or waiting on the user, no news) instead of a goal turn."""
    if not _lead.in_run(session_id):
        return False
    try:
        db = _lead._db()
        try:
            row = _active_run_for_lead_chat(db, session_id)
            if row is None:
                w = _lead._worker_for_chat(db, session_id)
                return bool(w is not None and w.status in LIVE and w.waiting_lead)
            if _lead.live_wait(row) is not None:
                return True
            if _undelivered(db, row.id):
                return False
            if _phase(row) == AWAITING:
                return True
            walk = _walk(db, row)
            if walk and walk["active"] and not walk["paused"] and _phase(row) == WORKING:
                return True
            from src.questions import store as questions
            waiting = bool(questions.cards(run_id=row.id, status=("open",), any_owner=True, limit=1))
            live = [w for w in _workers(db, row.id) if w.status in ("queued", "running", "blocked")]
            return bool(live) or waiting
        finally:
            db.close()
    except Exception:
        logger.debug("lead sleep check failed for %s", session_id, exc_info=True)
        return False


from .views import _phase, _project_kind, _run_view, _start_kinds, _walk
