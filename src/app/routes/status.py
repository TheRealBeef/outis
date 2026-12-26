"""Status records (src/app/status.py): the owner's running things, one chat's records, and the one action each
record offers. Human-only, owner-scoped (like /api/autonomy)."""
from __future__ import annotations

import asyncio
import time
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request

from src import constants as C


def _owner(request: Request) -> str:
    from core.deps import owner_of, require_human
    require_human(request, message="These controls are the user's own.")
    return owner_of(request, empty="") or ""


def _chat(request: Request, sid: str) -> str:
    owner = _owner(request)
    from src.chat.routes.sessions import verify_session_owner
    verify_session_owner(request, sid)
    return owner


def _missing() -> HTTPException:
    return HTTPException(404, "Nothing like that is running here.")


def _raise(res: Any) -> Any:
    if isinstance(res, dict) and res.get("error"):
        raise HTTPException(int(res.get("status") or 400), res["error"])
    return res


def _row_session(model, rid: str, owner: str) -> Optional[str]:
    """Chat of an owned row of ``model`` (helpers, wakeups, goals), else None."""
    from core.database import SessionLocal
    from src.agent.autonomy import owner_clause
    with SessionLocal() as db:
        row = db.query(model.session_id).filter(model.id == rid, owner_clause(model.owner, owner)).first()
    return str(row[0]) if row else None


def _refuse_parked(sid: Optional[str]) -> None:
    """409 on a record of an archived / trashed chat (or archived project): restore first, like the UI."""
    if not sid:
        return
    from src.agent import autonomy
    if autonomy.held(autonomy.chat_usable(str(sid))):
        raise HTTPException(409, C.PARKED_ACTION_REFUSAL)


def _stop_turn(sid: str) -> bool:
    from src.agent import runs as agent_runs
    run_id = agent_runs.get_run_id(sid)
    return bool(run_id and agent_runs.stop(sid, run_id))


async def _act(request: Request, owner: str, kind: str, rid: str, action: str) -> Any:
    """Dispatch to the existing control; raises 404 for ids the owner doesn't hold, 409 for an action the
    record doesn't offer or a record of a parked chat."""
    from core import database as D
    bad = HTTPException(409, f"'{action}' isn't an action of this {kind.replace('_', ' ')}.")
    if kind == "chat_turn":
        _chat(request, rid)
        await asyncio.to_thread(_refuse_parked, rid)
        if action == "stop":
            return {"stopped": await asyncio.to_thread(_stop_turn, rid)}
        if action == "run_anyway":
            from src.models import kv_admission
            return {"released": kv_admission.run_anyway(rid)}
        raise bad
    if kind == "helper":
        from src.agent import subagents
        sid = await asyncio.to_thread(_row_session, D.ChatHelper, rid, owner)
        if not sid:
            raise _missing()
        await asyncio.to_thread(_refuse_parked, sid)
        if action != "stop":
            raise bad
        return _raise(subagents.stop(rid, owner=owner or None, by="user"))
    if kind == "wakeup":
        from src.agent import wakeups
        sid = await asyncio.to_thread(_row_session, D.ChatWakeup, rid, owner)
        if not sid:
            raise _missing()
        await asyncio.to_thread(_refuse_parked, sid)
        if action != "cancel":
            raise bad
        ids = await asyncio.to_thread(wakeups.cancel, sid, owner, rid, by="user", reason="cancelled by you")
        if not ids:
            raise HTTPException(409, "This continuation isn't waiting any more.")
        return {"cancelled": ids}
    if kind == "goal":
        from src.agent import goals
        sid = await asyncio.to_thread(_row_session, D.ChatGoal, rid, owner)
        if not sid:
            raise _missing()
        await asyncio.to_thread(_refuse_parked, sid)
        if action != "stop":
            raise bad
        goal = await asyncio.to_thread(goals.stop, sid, owner, by="user", reason="you stopped it")
        if goal is None:
            raise HTTPException(409, "This goal has ended already.")
        return {"goal": goal, "run": int(await asyncio.to_thread(_stop_turn, sid))}
    if kind == "bg_job":
        from src.agent import autonomy
        from src.sandbox import bg_jobs
        rec = bg_jobs.peek(rid)
        sid = rec.get("session_id") if isinstance(rec, dict) else None
        if not sid:
            raise _missing()
        _chat(request, sid)
        await asyncio.to_thread(_refuse_parked, sid)
        if action != "stop":
            raise bad
        return _raise(await asyncio.to_thread(autonomy.stop_job, sid, owner, rid))
    if kind == "queue_item":
        from src.agent import chat_queue
        item = await asyncio.to_thread(chat_queue.get, rid, owner)
        if item is None:
            raise _missing()
        await asyncio.to_thread(_refuse_parked, item.get("session_id"))
        if action == "stop":
            return _raise(await asyncio.to_thread(chat_queue.stop, owner, rid))
        if action == "cancel":
            return _raise(await asyncio.to_thread(chat_queue.remove, owner, rid))
        raise bad
    if kind == "research":
        return await _research(request, owner, rid, action, bad)
    if kind == "automation_run":
        return await _automation(owner, rid, action, bad)
    if kind == C.APP_PAUSE_STATUS_KIND:
        from core import app_pause
        from core.middleware import require_admin
        require_admin(request)
        if action != "resume":
            raise bad
        return {"resumed": app_pause.release(app_pause.MANUAL), "pause": app_pause.state()}
    if kind == "lead_run":
        return await _lead(owner, rid, action, bad)
    if action == "cancel":
        from src.app import status
        done = status.cancel_job(kind, rid, owner or None)
        if done is not None:
            return {"cancelled": done, "record": status.job_get(f"{kind}:{rid}")}
    raise _missing()


async def _research(request: Request, owner: str, rid: str, action: str, bad: HTTPException) -> Any:
    from src.app import status
    if action != "stop":
        raise bad
    if rid.startswith("rp-"):
        from src.research import pipeline
        from src.research import store as research_store
        if not research_store.get_project(owner, rid):
            raise _missing()
        return {"cancelled": await asyncio.to_thread(pipeline.cancel, owner, rid)}
    handler = status._research_handler()
    entry = (getattr(handler, "_active_tasks", None) or {}).get(rid) if handler is not None else None
    if not isinstance(entry, dict) or not status._same_owner(entry.get("owner"), owner):
        raise _missing()
    return {"cancelled": bool(handler.cancel_research(rid))}


async def _automation(owner: str, rid: str, action: str, bad: HTTPException) -> Any:
    from core.database import Automation, AutomationRun, SessionLocal
    from src.agent.autonomy import owner_clause

    def _find():
        with SessionLocal() as db:
            row = (db.query(AutomationRun.automation_id, AutomationRun.status)
                   .join(Automation, AutomationRun.automation_id == Automation.id)
                   .filter(AutomationRun.id == rid, owner_clause(Automation.owner, owner)).first())
        return (str(row[0]), str(row[1] or "")) if row else None
    hit = await asyncio.to_thread(_find)
    if hit is None:
        raise _missing()
    if action != "stop":
        raise bad
    from src.automations.event_bus import get_automation_scheduler
    scheduler = get_automation_scheduler()
    if scheduler is None:
        raise HTTPException(503, "The automation runner isn't up.")
    if not await scheduler.stop_automation(hit[0]):
        raise HTTPException(409, "This automation isn't running.")
    return {"stopped": True}


async def _lead(owner: str, rid: str, action: str, bad: HTTPException) -> Any:
    from core.database import LeadRun, SessionLocal
    from src.agent import lead
    from src.agent.autonomy import owner_clause

    def _find():
        with SessionLocal() as db:
            row = (db.query(LeadRun.project_id)
                   .filter(LeadRun.id == rid, owner_clause(LeadRun.owner, owner)).first())
        return str(row[0]) if row and row[0] else None
    pid = await asyncio.to_thread(_find)
    if not pid:
        raise _missing()
    fn = {"pause": lambda: lead.user_pause(owner, rid), "resume": lambda: lead.user_resume(owner, rid, None, False),
          "stop": lambda: lead.user_stop(owner, rid)}.get(action)
    if fn is None:
        raise bad
    try:
        return await asyncio.to_thread(fn)
    except lead.LeadError as exc:
        raise HTTPException(409, str(exc))


def setup_status_routes(research_handler: Any = None) -> APIRouter:
    from src.app import status
    status.bind(research_handler=research_handler)
    router = APIRouter(prefix="/api/status", tags=["status"])

    @router.get("")
    async def status_list(request: Request, all: int = 0):
        """Owner's live records (``all=1``: plus those ended within the last hour)."""
        owner = _owner(request)
        records = await asyncio.to_thread(status.for_owner, owner, live_only=not all)
        return {"records": records, "count": status.count(records),
                "at": status._iso(time.time())}

    @router.get("/chat/{sid}")
    async def status_chat(request: Request, sid: str):
        owner = _chat(request, sid)
        records = await asyncio.to_thread(status.for_chat, sid, owner)
        return {"records": records, "turn": records[0] if records else None}

    @router.get("/pause")
    async def pause_state(request: Request):
        _owner(request)
        from core import app_pause
        return app_pause.state()

    @router.post("/pause")
    async def pause_all(request: Request, body: Optional[dict] = None):
        owner = _owner(request)
        from core import app_pause
        from core.middleware import require_admin
        require_admin(request)
        reason = str((body or {}).get("reason") or "").strip() or C.APP_PAUSE_MANUAL_REASON
        return app_pause.hold(app_pause.MANUAL, reason=reason, by=owner or "you")

    @router.delete("/pause")
    async def resume_all(request: Request):
        _owner(request)
        from core import app_pause
        from core.middleware import require_admin
        require_admin(request)
        app_pause.release(app_pause.MANUAL)
        return app_pause.state()

    @router.post("/{kind}/{rid}/{action}")
    async def status_action(request: Request, kind: str, rid: str, action: str):
        owner = _owner(request)
        if kind not in C.STATUS_KINDS:
            raise _missing()
        result = await _act(request, owner, kind, rid, action)
        rec = await asyncio.to_thread(status.find, owner, kind, rid)
        status.changed(owner, session_id=(rec or {}).get("session_id"), project_id=(rec or {}).get("project_id"),
                       ids=[rid], what=kind)
        return {"ok": True, "result": result, "record": rec}

    return router
