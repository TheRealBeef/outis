"""Running > Activity chat-side endings (core/activity_log.py): ``GET /api/activity/log``.

Seen list ``activity`` (registered by src/automations/results.py ``register_list``, with the automation routes):
result runs ``run:<id>`` and ending events ``ev:<id>``; New = arrived since you looked and not opened.
"""
from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request

from core import activity_log, seen
from core.deps import require_user
from src.constants import ACTIVITY_LOG_LIMIT

LIST_KEY = "activity"


def new_ids(owner: Any) -> set:
    """Seen-list ids that are New (or changed) for ``owner``; empty on failure."""
    if not seen.known(LIST_KEY):
        return set()
    try:
        return {i["id"] for i in seen.state(owner, LIST_KEY)["items"]}
    except Exception:
        return set()


def log(owner: Any, *, limit: int = ACTIVITY_LOG_LIMIT, before: Optional[float] = None) -> Dict[str, Any]:
    """``{events, new: n}``; each event gains ``seen_state`` ("new" / None)."""
    rows = activity_log.events(owner, limit=limit, before=before)
    fresh = new_ids(owner)
    for r in rows:
        r["seen_state"] = "new" if r["key"] in fresh else None
    return {"events": rows, "new": len(fresh)}


def setup_activity_routes() -> APIRouter:
    router = APIRouter(prefix="/api/activity", tags=["activity"])

    @router.get("/log")
    async def activity_log_route(request: Request, limit: int = ACTIVITY_LOG_LIMIT, before: Optional[float] = None):
        """Chat-side endings, newest first: ``{events: [...], new}`` (``new`` = Activity New count)."""
        owner = require_user(request)
        try:
            limit = max(1, min(int(limit), ACTIVITY_LOG_LIMIT))
        except (TypeError, ValueError):
            raise HTTPException(400, "limit must be a number")
        return await asyncio.to_thread(log, owner, limit=limit, before=before)

    return router
