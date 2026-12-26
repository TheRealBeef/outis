"""Web Push subscriptions; owned by caller, tied to device session."""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core.deps import owner_of


class PushKeys(BaseModel):
    p256dh: str = ""
    auth: str = ""


class SubscribeBody(BaseModel):
    endpoint: str
    p256dh: Optional[str] = None
    auth: Optional[str] = None
    keys: Optional[PushKeys] = None
    device_id: Optional[str] = None


class UnsubscribeBody(BaseModel):
    endpoint: str


def _owner(request: Request) -> str:
    owner = owner_of(request)
    if not owner:
        raise HTTPException(401, "Sign in to receive push notifications")
    return owner


def _device(request: Request) -> Optional[str]:
    state = request.state
    return getattr(state, "device_id", None) if getattr(state, "auth_kind", None) == "device" else None


def setup_push_routes() -> APIRouter:
    router = APIRouter(prefix="/api/push", tags=["push"])

    @router.get("/vapid")
    async def vapid(request: Request):
        _owner(request)
        from src.notify import web_push
        return {"public_key": await asyncio.to_thread(web_push.vapid_public_key)}

    @router.post("/subscribe")
    async def subscribe(request: Request, body: SubscribeBody):
        owner = _owner(request)
        from src.notify import web_push
        p256dh = body.p256dh or (body.keys.p256dh if body.keys else "")
        auth = body.auth or (body.keys.auth if body.keys else "")
        try:
            sub_id = await asyncio.to_thread(web_push.subscribe, owner, body.endpoint, p256dh, auth,
                                             device_id=_device(request))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"ok": True, "id": sub_id}

    @router.delete("/subscribe")
    async def unsubscribe(request: Request, body: UnsubscribeBody):
        owner = _owner(request)
        from src.notify import web_push
        removed = await asyncio.to_thread(web_push.unsubscribe, owner, body.endpoint)
        return {"ok": True, "removed": removed}

    return router
