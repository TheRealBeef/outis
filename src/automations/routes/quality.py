"""Automation versions, run feedback (lessons), Improve and Compare (/api/automations/...)."""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Body, HTTPException, Request

from core.database import Automation, AutomationRun
from core.deps import is_agent_request, owner_of, require_human


def SessionLocal():
    """The app's session factory, read per call (tests bind their own)."""
    import core.database as database
    return database.SessionLocal()


def _automation(db, user, automation_id: str):
    automation = db.query(Automation).filter(Automation.id == automation_id).first()
    if automation is None:
        raise HTTPException(404, "Automation not found")
    if user and automation.owner != user:
        raise HTTPException(403, "Access denied")
    return automation


def setup_automation_quality_routes(automation_scheduler) -> APIRouter:
    from src.automations import improve, lessons, versions

    router = APIRouter(prefix="/api/automations", tags=["automations"])


    @router.get("/{automation_id}/versions")
    async def list_versions(request: Request, automation_id: str):
        user = owner_of(request)

        def _list():
            with SessionLocal() as db:
                automation = _automation(db, user, automation_id)
                return {"current": automation.version, "versions": versions.list_versions(db, automation)}
        return await asyncio.to_thread(_list)

    @router.post("/{automation_id}/versions/{number}/rollback")
    async def rollback(request: Request, automation_id: str, number: int):
        require_human(request)
        user = owner_of(request)

        def _do():
            with SessionLocal() as db:
                automation = _automation(db, user, automation_id)
                if (automation.status or "") == "trashed":
                    raise HTTPException(409, "This automation is in the Trash")
                with versions.as_source("rollback", f"Back to version {number}"):
                    try:
                        versions.rollback(db, automation, number)
                    except versions.RollbackError as exc:
                        raise HTTPException(exc.status, str(exc))
                    db.commit()
                return {"ok": True, "version": automation.version, "restored": number}
        return await asyncio.to_thread(_do)


    @router.post("/runs/{run_id}/feedback")
    async def run_feedback(request: Request, run_id: str, body: dict = Body(default=None)):
        """{rating: up|down|null, comment, edited}: stored on the run; a thumbs down, comment or edit asks the
        Utility model for one lesson, proposed to the user (never applied by itself)."""
        if is_agent_request(request):
            raise HTTPException(403, "Feedback is the user's")
        user = owner_of(request)
        body = body or {}
        try:
            out = await asyncio.to_thread(lessons.save_feedback, user, run_id, rating=body.get("rating"),
                                          comment=body.get("comment"), edited=body.get("edited"))
        except lessons.LessonError as exc:
            raise HTTPException(exc.status, str(exc))
        if out["propose"]:
            lessons.spawn(user, run_id)
        return {"feedback": out["feedback"], "proposing": out["propose"]}


    @router.post("/{automation_id}/improve")
    async def improve_automation(request: Request, automation_id: str):
        """A rewrite of the instructions as a clear spec: returned only; apply = the normal update with
        ``version_source`` improve and ``base_version``."""
        user = owner_of(request)
        try:
            return await improve.propose(user, automation_id)
        except improve.ImproveError as exc:
            raise HTTPException(exc.status, str(exc))


    @router.post("/{automation_id}/compare")
    async def compare(request: Request, automation_id: str, body: dict = Body(default=None)):
        """{prompt, run_id?}: current vs ``prompt`` as two dry runs on the same input (that run's stored
        trigger data, else none). Nothing is delivered or changed."""
        user = owner_of(request)
        body = body or {}
        prompt = str(body.get("prompt") or "")
        run_id: Optional[str] = str(body.get("run_id") or "") or None
        from src.automations.run_modes import run_input

        def _check():
            with SessionLocal() as db:
                automation = _automation(db, user, automation_id)
                if (automation.automation_type or "llm") != "llm":
                    raise HTTPException(400, "Compare works for prompt automations")
                if getattr(automation, "is_draft", False):
                    raise HTTPException(400, "Create the automation first")
                if not run_id:
                    return None
                run = db.query(AutomationRun).filter(AutomationRun.id == run_id,
                                                     AutomationRun.automation_id == automation.id).first()
                if run is None:
                    raise HTTPException(404, "Run not found")
                items = run_input(run.trigger_input)
                if not items:
                    raise HTTPException(400, "This run had no trigger input to use again")
                return {"run_id": run_id, "items": items}
        replay = await asyncio.to_thread(_check)
        try:
            return improve.start_compare(automation_scheduler, user, automation_id, prompt, replay)
        except improve.ImproveError as exc:
            raise HTTPException(exc.status, str(exc))

    @router.get("/compare/{compare_id}")
    async def compare_state(request: Request, compare_id: str):
        user = owner_of(request)
        found = await asyncio.to_thread(improve.get_compare, user, compare_id)
        if found is None:
            raise HTTPException(404, "Compare not found")
        return found

    return router
