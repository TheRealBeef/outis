"""A project's weekly review switch (src/projects/weekly_review.py). Owner-scoped; writes human only."""
import asyncio

from fastapi import APIRouter, HTTPException, Request

from core.deps import owner_of, require_human
from core.request_body import json_object

_HUMAN = "The weekly review switch is the owner's own (not agent tools or API tokens)."


async def _run(fn, *args, **kwargs):
    from src.projects import store as projects, weekly_review
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except (weekly_review.ReviewError, projects.ProjectError) as exc:
        raise HTTPException(exc.status, str(exc))


def setup_project_review_routes() -> APIRouter:
    from src.projects import weekly_review
    router = APIRouter(prefix="/api/projects", tags=["projects"])

    @router.get("/{pid}/review")
    async def get_review(request: Request, pid: str):
        from src.projects import store as projects
        owner = owner_of(request, empty="")
        await _run(lambda: projects.get(owner, pid, detail=False))
        return await _run(weekly_review.view, owner, pid)

    @router.put("/{pid}/review")
    async def put_review(request: Request, pid: str):
        require_human(request, message=_HUMAN)
        owner = owner_of(request, empty="")
        body = await json_object(request, required=True)
        if not isinstance(body.get("enabled"), bool):
            raise HTTPException(400, "enabled (true / false) is required.")
        return await _run(weekly_review.set_review, owner, pid, enabled=body["enabled"],
                          day=body.get("day"), time=body.get("time"))

    return router
