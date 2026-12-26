"""Chat queue routes (src/agent/chat_queue.py). Owner-scoped; no API tokens or tool loopback."""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

from src.agent.routes.autonomy import _chat, _owner, _raise


def _item(owner: str, item_id: str) -> dict:
    from src.agent import chat_queue
    view = chat_queue.get(item_id, owner)
    if view is None:
        raise HTTPException(404, "No such queued item")
    return view


def _start_fields(request: Request, body: dict) -> dict:
    kind = body.get("start_kind")
    target = str(body.get("start_session_id") or "").strip() or None
    if kind == "after_chat" and target:
        _chat(request, target)
    return {"start_kind": kind, "start_session_id": target, "start_at": body.get("start_at")}


def setup_queue_routes() -> APIRouter:
    from src.agent import chat_queue
    router = APIRouter(prefix="/api/queue", tags=["queue"])

    @router.get("")
    async def queue_list(request: Request):
        owner = _owner(request)
        return await asyncio.to_thread(chat_queue.listing, owner)

    @router.get("/chat/{sid}")
    async def queue_for_chat(request: Request, sid: str):
        owner = _chat(request, sid)
        return {"items": await asyncio.to_thread(chat_queue.for_chat, owner, sid)}

    @router.post("")
    async def queue_add(request: Request, body: Optional[dict] = None):
        body = body or {}
        sid = str(body.get("session_id") or "").strip()
        if not sid:
            raise HTTPException(400, "session_id is required")
        owner = _chat(request, sid)
        req = body.get("request") if isinstance(body.get("request"), dict) else {}
        return _raise(await asyncio.to_thread(
            chat_queue.add, owner, sid, kind=str(body.get("kind") or "followup"),
            message=str(body.get("message") or ""), request=req, **_start_fields(request, body)))

    @router.patch("/{item_id}")
    async def queue_update(request: Request, item_id: str, body: Optional[dict] = None):
        body = body or {}
        owner = _owner(request)
        _item(owner, item_id)
        start = _start_fields(request, body) if "start_kind" in body else {}
        return _raise(await asyncio.to_thread(chat_queue.update, owner, item_id, message=body.get("message"),
                                              **start))

    @router.post("/reorder")
    async def queue_reorder(request: Request, body: Optional[dict] = None):
        owner = _owner(request)
        ids = (body or {}).get("ids")
        if not isinstance(ids, list):
            raise HTTPException(400, "ids must be a list")
        return await asyncio.to_thread(chat_queue.reorder, owner, [str(i) for i in ids])

    @router.delete("/{item_id}")
    async def queue_remove(request: Request, item_id: str):
        owner = _owner(request)
        return _raise(await asyncio.to_thread(chat_queue.remove, owner, item_id))

    @router.post("/{item_id}/stop")
    async def queue_stop(request: Request, item_id: str):
        owner = _owner(request)
        _chat(request, _item(owner, item_id)["session_id"])
        return _raise(await asyncio.to_thread(chat_queue.stop, owner, item_id))

    @router.post("/{item_id}/run_now")
    async def queue_run_now(request: Request, item_id: str):
        owner = _owner(request)
        return _raise(await asyncio.to_thread(chat_queue.run_now, owner, item_id))

    @router.post("/pause")
    async def queue_pause(request: Request, body: Optional[dict] = None):
        owner = _owner(request)
        return await asyncio.to_thread(chat_queue.set_paused, owner, bool((body or {}).get("paused", True)))

    @router.post("/hold")
    async def queue_hold(request: Request, body: Optional[dict] = None):
        owner = _owner(request)
        body = body or {}
        return _raise(await asyncio.to_thread(chat_queue.set_hold, owner, body.get("clock"), body.get("tz")))

    @router.post("/digest")
    async def queue_digest(request: Request, body: Optional[dict] = None):
        owner = _owner(request)
        body = body or {}
        return _raise(await asyncio.to_thread(chat_queue.set_digest, owner, body.get("clock"), body.get("tz")))

    return router
