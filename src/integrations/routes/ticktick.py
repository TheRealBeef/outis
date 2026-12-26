"""/api/integrations/ticktick, the TickTick integration (Settings > Integrations).

Per-user token, sync interval, status, Sync now, Disconnect / Undo; comments live in TickTick.
Every manual / interval / connect sync is a Running record (kind ticktick_sync) and ends with a `tasks` ping.
"""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core.deps import require_user


class TokenBody(BaseModel):
    token: str = ""


class SyncSettingsBody(BaseModel):
    interval_minutes: Optional[int] = None
    mirror_details: Optional[str] = None


class CommentBody(BaseModel):
    text: str = ""


def _utc_stamp(value):
    """Append 'Z' to naive UTC so browsers don't read local."""
    if isinstance(value, str) and value and "+" not in value[10:] and not value.endswith("Z"):
        return value + "Z"
    return value


def _iso_epoch(ts):
    if not ts:
        return None
    from datetime import datetime, timezone
    return datetime.fromtimestamp(float(ts), timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def status_for(owner: str) -> dict:
    """Blocking (prefs read + token decrypt)."""
    from src.integrations.ticktick import sync
    state = sync.load_state(owner)
    until = sync.parked_until(owner)
    return {
        "configured": bool(sync.load_token(owner)),
        "disconnected_until": _iso_epoch(until),
        "interval_minutes": sync.sync_interval_minutes(owner),
        "mirror_details": sync.mirror_details(owner),
        "syncing": (owner or "") in sync.busy_owners(),
        "status_key": f"ticktick_sync:{sync.status_id(owner)}",
        **{k: state.get(k) for k in ("last_error", "counts", "failed_lists")},
        **{k: _utc_stamp(state.get(k)) for k in ("last_pull_at", "last_attempt_at", "completed_sweep_at")},
    }


def setup_ticktick_routes() -> APIRouter:
    router = APIRouter(prefix="/api/integrations/ticktick", tags=["integrations"])

    @router.get("/status")
    async def status(request: Request):
        owner = require_user(request)
        return await asyncio.to_thread(status_for, owner)

    @router.post("/token")
    async def set_token(request: Request, body: TokenBody):
        """A token connects (checked against TickTick first); "" disconnects with Undo."""
        owner = require_user(request)
        from src.integrations.ticktick import sync
        from src.integrations.ticktick.client import TickTickClient, TickTickError
        token = (body.token or "").strip()
        if not token:
            until = await asyncio.to_thread(sync.disconnect, owner)
            return {"configured": False, "disconnected_until": _iso_epoch(until)}
        try:
            async with TickTickClient(token) as client:
                await client.projects()
        except TickTickError as exc:
            raise HTTPException(400, f"TickTick rejected the token ({exc.status or 'network error'})")
        await asyncio.to_thread(sync.save_token, owner, token)
        return {"configured": True, "sync": await sync.pull(owner)}

    @router.post("/reconnect")
    async def reconnect(request: Request):
        """Undo of Disconnect."""
        owner = require_user(request)
        from src.integrations.ticktick import sync
        if not await asyncio.to_thread(sync.undo_disconnect, owner):
            raise HTTPException(410, "The disconnected token is gone; paste it again to connect.")
        return {"configured": True, "sync": await sync.pull(owner)}

    @router.post("/settings")
    async def set_settings(request: Request, body: SyncSettingsBody):
        owner = require_user(request)
        from src.integrations.ticktick import sync
        if body.interval_minutes is not None and not 0 <= body.interval_minutes <= 1440:
            raise HTTPException(400, "interval_minutes must be 0-1440 (0 = only on demand)")
        from src.constants import TICKTICK_MIRROR_DETAILS
        if body.mirror_details is not None and body.mirror_details not in TICKTICK_MIRROR_DETAILS:
            raise HTTPException(400, f"mirror_details must be one of {', '.join(TICKTICK_MIRROR_DETAILS)}")
        await asyncio.to_thread(lambda: sync.save_sync_settings(owner, interval_minutes=body.interval_minutes,
                                                                mirror_details=body.mirror_details))
        return await asyncio.to_thread(status_for, owner)

    @router.post("/sync")
    async def sync_now(request: Request):
        owner = require_user(request)
        from src.integrations.ticktick import sync
        return await sync.pull(owner)

    def _remote_task(owner: str, item_id: str):
        from core.database import SessionLocal, TaskItem, TaskList
        from src.integrations.ticktick import sync
        with SessionLocal() as db:
            row = db.get(TaskItem, item_id)
            if row is None or row.owner != owner or row.deleted_at is not None:
                raise HTTPException(404, "Task not found")
            lst = db.get(TaskList, row.list_id)
            ids = (lst.remote_id if lst is not None else None, row.remote_id)
        token = sync.load_token(owner)
        if not token or not all(ids):
            raise HTTPException(409, "Comments need TickTick connected and the task synced")
        return token, ids

    @router.get("/tasks/{item_id}/comments")
    async def get_comments(request: Request, item_id: str):
        owner = require_user(request)
        from src.integrations.ticktick.client import TickTickClient, TickTickError
        token, (list_rid, task_rid) = await asyncio.to_thread(_remote_task, owner, item_id)
        try:
            async with TickTickClient(token) as client:
                rows = await client.comments(list_rid, task_rid)
        except TickTickError as exc:
            raise HTTPException(502, str(exc))
        return {"comments": [{"id": c.get("id"), "text": c.get("title") or c.get("content") or "",
                              "created": c.get("createdTime"), "author": c.get("userName") or c.get("author")}
                             for c in rows if isinstance(c, dict)]}

    @router.post("/tasks/{item_id}/comments")
    async def add_comment(request: Request, item_id: str, body: CommentBody):
        owner = require_user(request)
        text = (body.text or "").strip()
        if not text or len(text) > 1024:
            raise HTTPException(400, "comment text is required (max 1024 characters)")
        from src.integrations.ticktick.client import TickTickClient, TickTickError
        token, (list_rid, task_rid) = await asyncio.to_thread(_remote_task, owner, item_id)
        try:
            async with TickTickClient(token) as client:
                await client.add_comment(list_rid, task_rid, text)
        except TickTickError as exc:
            raise HTTPException(502, str(exc))
        return {"ok": True}

    return router
