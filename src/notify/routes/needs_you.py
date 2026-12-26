""""needs you" registry routes: list, Decide later, Bring back, Apply, Dismiss, Undo of both."""
from __future__ import annotations

import asyncio
import inspect
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response

from core.deps import _is_api_token_request, is_internal_tool_request, require_user


def _pair(body: Optional[dict]) -> tuple:
    body = body or {}
    source, item_id = str(body.get("source") or "").strip(), str(body.get("id") or "").strip()
    if not source or not item_id:
        raise HTTPException(400, "source and id are required")
    return source, item_id


def setup_needs_you_routes(memory_manager=None) -> APIRouter:
    from src.notify import needs_you, needs_you_cache
    needs_you.bind(memory_manager=memory_manager)
    router = APIRouter(prefix="/api/needs-you", tags=["needs-you"])

    async def _call(fn, owner, body):
        source, item_id = _pair(body)
        try:
            if inspect.iscoroutinefunction(fn):
                return await fn(owner, source, item_id)
            return await asyncio.to_thread(fn, owner, source, item_id)
        except needs_you.NeedsYouError as exc:
            raise HTTPException(exc.status, exc.message)
        finally:
            needs_you_cache.invalidate(owner)

    @router.get("")
    async def needs_you_list(request: Request):
        """Roll-up (``needs_you.collect`` shape), cached per owner; ETag / If-None-Match -> 304."""
        owner = require_user(request)
        result, etag = await asyncio.to_thread(needs_you_cache.get, owner, needs_you.collect)
        headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
        if etag in [t.strip() for t in request.headers.get("if-none-match", "").split(",")]:
            return Response(status_code=304, headers=headers)
        return JSONResponse(jsonable_encoder(result), headers=headers)

    @router.post("/later")
    async def needs_you_later(request: Request, body: Optional[dict] = None):
        """Decide later: ``{source, id}`` -> ``{source, id, key, title, until, at}``; gone item = 409 stale."""
        return await _call(needs_you.later, require_user(request), body)

    @router.post("/wake")
    async def needs_you_wake(request: Request, body: Optional[dict] = None):
        """Bring back (Undo of Decide later): ``{source, id}`` -> ``{woke}``."""
        return await _call(needs_you.wake, require_user(request), body)

    @router.post("/dismiss")
    async def needs_you_dismiss(request: Request, body: Optional[dict] = None):
        """Per-item Dismiss (sources registered with one): ``{source, id}`` -> ``{dismissed}``."""
        return await _call(needs_you.dismiss, require_user(request), body)

    @router.post("/apply")
    async def needs_you_apply(request: Request, body: Optional[dict] = None):
        """Per-item Apply (sources registered with one): ``{source, id}`` -> ``{applied, restorable}``."""
        owner = require_user(request)
        if _is_api_token_request(request) or is_internal_tool_request(request):
            raise HTTPException(403, "This is answered by a person, not a token or the agent")
        return await _call(needs_you.apply, owner, body)

    @router.post("/restore")
    async def needs_you_restore(request: Request, body: Optional[dict] = None):
        """Undo of a Dismiss or Apply (sources registered with ``restore``): ``{source, id}`` -> ``{restored}``."""
        return await _call(needs_you.restore, require_user(request), body)

    return router
