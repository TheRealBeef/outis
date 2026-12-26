"""Projects board: one card with its details, and asking the agent to rewrite card summaries (TLDR + size).
Owner-scoped.

``GET /api/projects/{pid}/card`` -> ``{project (the board's row), tasks [{id, title, due}], log [entry], every
[rhythms]}``: what the project review shows of the project it is at.
``PUT /api/projects/{pid}/card/summary`` ``{summary}``: the summary as it was, its writer kept (Undo of an edit).

``POST /api/projects/summaries/refresh`` body ``{}`` = stale cards (none yet / older than the project's last
activity; owner-written ones kept), ``{"pid": id}`` = that card, the owner's own text included. Runs in the
background (human only); each card's write pings ``code``. 429 with ``retry_after`` inside the cooldown.
"""
import asyncio

from fastapi import APIRouter, HTTPException, Request

from core.deps import owner_of, require_human
from core.request_body import json_object
from src.projects import board as project_board
from src.projects import code as project_code
from src.projects import store as projects

_HUMAN = "Card summaries are refreshed from the board (not agent tools or API tokens)."
_TASKS: set = set()


def setup_project_board_routes() -> APIRouter:
    router = APIRouter(prefix="/api/projects", tags=["projects"])

    @router.post("/summaries/refresh")
    async def refresh(request: Request):
        require_human(request, message=_HUMAN)
        owner = owner_of(request, empty="")
        data = await json_object(request, required=False)
        pid = str(data.get("pid") or "")
        if pid:
            try:
                await asyncio.to_thread(projects.get, owner, pid, detail=False)
            except projects.ProjectError as exc:
                raise HTTPException(exc.status, str(exc))
            pids = [pid]
        else:
            pids = await asyncio.to_thread(project_board.stale_ids, owner)
        if not pids:
            return {"started": [], "message": "Every card is up to date."}
        wait = project_board.take_refresh(owner, pid or "*")
        if wait:
            raise HTTPException(429, {"message": f"Asked a moment ago; try again in {wait} s.", "retry_after": wait})
        task = asyncio.create_task(project_board.refresh_many(owner, pids, force=bool(pid)))
        _TASKS.add(task)
        task.add_done_callback(_TASKS.discard)
        return {"started": pids}

    @router.get("/{pid}/card")
    async def card(request: Request, pid: str):
        owner = owner_of(request, empty="")
        try:
            return await asyncio.to_thread(project_board.card_view, owner, pid)
        except projects.ProjectError as exc:
            raise HTTPException(exc.status, str(exc))

    @router.put("/{pid}/card/summary")
    async def restore_summary(request: Request, pid: str):
        require_human(request, message=_HUMAN)
        data = await json_object(request)
        try:
            await asyncio.to_thread(project_code.restore_summary, owner_of(request, empty=""), pid, data.get("summary") or {})
        except project_code.CodeError as exc:
            raise HTTPException(exc.status, str(exc))
        return {"ok": True}

    return router
