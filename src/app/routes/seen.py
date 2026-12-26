"""Seen service routes (core/seen.py): /api/seen*."""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

from core import seen
from core.deps import require_user
from src.constants import SEEN_VIEWED_IDS_MAX


def _known(key: str) -> str:
    if not seen.known(key):
        raise HTTPException(404, "Unknown list")
    return key


def _agent(request: Request) -> bool:
    """Agent loopback: never the user's own view."""
    try:
        from src.tools.runtime.authority import is_internal_tool_request
        return bool(is_internal_tool_request(request))
    except Exception:
        return True


def setup_seen_routes() -> APIRouter:
    router = APIRouter(prefix="/api/seen", tags=["seen"])
    from src.automations import seen_list as _automations_seen
    from src.research import seen_list as _research_seen
    _automations_seen.register()
    _research_seen.register()

    @router.get("")
    async def seen_counts(request: Request):
        """{counts: {list: n}, areas: {list: live area}}."""
        owner = require_user(request)
        counts = await asyncio.to_thread(seen.counts, owner)
        return {"counts": counts, "areas": {k: a for k, a in seen.lists().items() if seen.counted(k)}}

    @router.get("/{key}")
    async def seen_state(key: str, request: Request):
        owner = require_user(request)
        return await asyncio.to_thread(seen.state, owner, _known(key))

    @router.post("/{key}")
    async def seen_mark(key: str, request: Request, body: Optional[dict] = None):
        """{ids: [...]} marks those ({undo: true} = with an undo token); {all: true} marks the whole list (returns
        undo)."""
        owner = require_user(request)
        _known(key)
        body = body or {}
        if body.get("all") is True:
            return await asyncio.to_thread(seen.mark_all, owner, key)
        ids = body.get("ids")
        if not isinstance(ids, list):
            raise HTTPException(400, "ids must be a list (or all: true)")
        ids = [str(i) for i in ids if isinstance(i, (str, int)) and str(i)]
        if body.get("undo") is True:
            return await asyncio.to_thread(seen.mark_undoable, owner, key, ids)
        n = await asyncio.to_thread(seen.mark, owner, key, ids)
        return {"marked": n}

    @router.post("/{key}/viewed")
    async def seen_viewed(key: str, request: Request, body: Optional[dict] = None):
        """{ids} the user opened now (web, Android) -> {viewed}; baseline of "since you last looked"."""
        owner = require_user(request)
        _known(key)
        ids = (body or {}).get("ids")
        if not isinstance(ids, list):
            raise HTTPException(400, "ids must be a list")
        if _agent(request):
            return {"viewed": 0}
        ids = [str(i) for i in ids if isinstance(i, (str, int)) and str(i)][:SEEN_VIEWED_IDS_MAX]
        return {"viewed": await asyncio.to_thread(seen.viewed, owner, key, ids)}

    @router.get("/{key}/viewed")
    async def seen_last_viewed(key: str, request: Request, ids: Optional[str] = None):
        """{viewed: {id: epoch}} (ids = comma list; none = every view of the list)."""
        owner = require_user(request)
        _known(key)
        wanted = [i for i in (ids or "").split(",") if i] if ids is not None else None
        return {"viewed": await asyncio.to_thread(seen.last_viewed, owner, key, wanted)}

    @router.post("/{key}/undo")
    async def seen_undo(key: str, request: Request, body: Optional[dict] = None):
        owner = require_user(request)
        _known(key)
        token = str((body or {}).get("undo") or "")
        if not token or not await asyncio.to_thread(seen.undo, owner, key, token):
            raise HTTPException(404, "Nothing to undo")
        return {"ok": True}

    return router
