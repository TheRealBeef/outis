"""Shared re-index job; admin only."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from core.middleware import require_admin
from src.models import reindex_job
from core.request_body import json_object


def setup_reindex_routes(*, memory_manager=None, memory_vector=None) -> APIRouter:
    reindex_job.configure(memory_manager=memory_manager, memory_vector=memory_vector)
    router = APIRouter(prefix="/api/reindex", tags=["reindex"])

    @router.get("")
    async def reindex_status(request: Request):
        require_admin(request)
        return {**reindex_job.status(), "steps": [{"id": s, "label": label} for s, label in reindex_job.STEPS]}

    @router.post("")
    async def reindex_start(request: Request):
        require_admin(request)
        body = await json_object(request, required=False)
        steps = body.get("steps")
        if steps is not None and (not isinstance(steps, list) or not all(isinstance(s, str) for s in steps)):
            raise HTTPException(400, "steps must be a list of step ids")
        try:
            return reindex_job.start(reason=str(body.get("reason") or ""), steps=steps,
                                     owner=getattr(request.state, "current_user", None))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    return router
