"""/api/review-updates; owner-scoped automation/skill review."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core.deps import is_delegated_credential, require_user


class StartBody(BaseModel):
    object_type: str = "automations"
    limit: Optional[int] = None


def _type(value: Optional[str]) -> str:
    from src.automations.review_updates import OBJECT_TYPES
    value = str(value or "automations").strip().lower()
    if value not in OBJECT_TYPES:
        raise HTTPException(400, "object_type must be automations or skills")
    return value


def setup_review_updates_routes() -> APIRouter:
    import asyncio

    from src.automations import review_updates

    router = APIRouter(prefix="/api/review-updates", tags=["review-updates"])

    @router.get("/estimate")
    async def estimate(request: Request, object_type: str = "automations"):
        owner = require_user(request)
        return await asyncio.to_thread(review_updates.estimate, owner, _type(object_type))

    @router.post("/start")
    async def start(body: StartBody, request: Request):
        owner = require_user(request)
        if is_delegated_credential(request):
            raise HTTPException(403, "API tokens cannot start a review.")
        try:
            return review_updates.start_job(owner, _type(body.object_type), limit=body.limit)
        except review_updates.ReviewError as exc:
            raise HTTPException(exc.status, str(exc))

    @router.get("/jobs/latest")
    async def latest(request: Request, object_type: str = "automations"):
        owner = require_user(request)
        return {"job": review_updates.latest_job(owner, _type(object_type))}

    @router.get("/jobs/{job_id}")
    async def job(job_id: str, request: Request):
        owner = require_user(request)
        found = review_updates.get_job(job_id, owner)
        if found is None:
            raise HTTPException(404, "Review not found.")
        return found

    @router.post("/jobs/{job_id}/cancel")
    async def cancel(job_id: str, request: Request):
        owner = require_user(request)
        found = review_updates.cancel_job(job_id, owner)
        if found is None:
            raise HTTPException(404, "Review not found.")
        return found

    @router.get("/proposals")
    async def proposals(request: Request, object_type: str = "automations"):
        owner = require_user(request)
        return {"proposals": await asyncio.to_thread(review_updates.list_proposals, owner, _type(object_type))}

    return router
