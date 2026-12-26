"""Settings > Notifications helpers. Status/test admin only."""
from __future__ import annotations

import asyncio
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core.middleware import require_admin
from core.deps import require_user
from src.constants import NOTIFICATION_FEED_KEEP_PER_OWNER


class TestBody(BaseModel):
    channels: Optional[List[str]] = None


class ReadBody(BaseModel):
    ids: Optional[List[int]] = None
    before: Optional[int] = None


def _channel_status(owner: str, settings: dict) -> dict:
    from src.notify import notifications
    from src.integrations.store import load_integrations
    out = {"browser": {"available": True, "reason": ""}}
    try:
        from src.notify import app_events
        devices = app_events.connected_devices(owner or None)
    except Exception:
        devices = 0
    out["app"] = {"available": True, "connected": devices,
                  "reason": "" if devices else "No Outis app connected right now; it gets these when it connects"}
    try:
        from src.mail.routes import _smtp_ready
        account_id = str(settings.get("notify_email_account_id") or "").strip() or None
        ready = _smtp_ready(notifications._email_config(owner, account_id))
    except Exception:
        ready = False
    out["email"] = {"available": ready, "reason": "" if ready else "Add an email account with SMTP (Email)"}
    hooks = notifications.webhook_targets(load_integrations())
    ready = [i for i in hooks if notifications.webhook_has_template(i, settings)]
    reason = ("" if ready else "Pick the integration and a payload below" if hooks
              else "Add a Discord webhook or an API service in Integrations")
    out["webhook"] = {"available": bool(ready), "reason": reason, "targets": len(hooks)}
    return out


def setup_notification_routes() -> APIRouter:
    router = APIRouter(prefix="/api/notifications", tags=["notifications"])

    @router.get("/feed")
    async def feed(request: Request, after: Optional[int] = None, limit: int = 50):
        """``{"items", "last_id"}``: after ``after`` oldest first, else newest ``limit``."""
        from src.notify import feed as notification_feed
        from core.deps import get_current_user
        if after is not None and after < 0:
            raise HTTPException(400, "after must be 0 or more")
        if limit < 0:
            raise HTTPException(400, "limit must be 0 or more")
        owner = get_current_user(request) or None
        return await asyncio.to_thread(notification_feed.feed, owner, after=after, limit=limit)

    @router.post("/feed/read")
    async def feed_read(request: Request, body: ReadBody):
        """Mark read by ``ids`` and/or ``before``."""
        from src.notify import feed as notification_feed
        owner = require_user(request) or None
        if not body.ids and body.before is None:
            raise HTTPException(400, "Give ids or before")
        if body.before is not None and body.before < 0:
            raise HTTPException(400, "before must be 0 or more")
        if body.ids and len(body.ids) > 500:
            raise HTTPException(400, "At most 500 ids at once")
        marked = await asyncio.to_thread(notification_feed.mark_read, owner, ids=body.ids, before=body.before)
        return {"ok": True, "updated": len(marked), "ids": marked}

    @router.post("/feed/unread")
    async def feed_unread(request: Request, body: ReadBody):
        """Undo of a read mark: ``ids`` unread again."""
        from src.notify import feed as notification_feed
        owner = require_user(request) or None
        if not body.ids:
            raise HTTPException(400, "Give ids")
        if len(body.ids) > NOTIFICATION_FEED_KEEP_PER_OWNER:
            raise HTTPException(400, f"At most {NOTIFICATION_FEED_KEEP_PER_OWNER} ids at once")
        n = await asyncio.to_thread(notification_feed.mark_unread, owner, body.ids)
        return {"ok": True, "updated": n}

    @router.get("/status")
    async def status(request: Request):
        require_admin(request)
        owner = require_user(request)
        from src.notify import notifications
        from src.constants import NOTIFY_SECURITY_SOURCES, NOTIFY_SOURCES
        from src.settings.store import load_settings

        def _read():
            settings = load_settings()
            return {
                "channels": _channel_status(owner, settings),
                "picked": notifications.enabled_channels(settings),
                "sources": [{"id": key, "label": label,
                             "value": (settings.get("notify_sources") or {}).get(
                                 key, notifications.source_default(key)),
                             "on": notifications.source_enabled(key, owner=owner, settings=settings),
                             "group": "security" if key in NOTIFY_SECURITY_SOURCES else ""}
                            for key, label in NOTIFY_SOURCES.items()],
                "ticktick_connected": notifications.ticktick_connected(owner),
            }
        return await asyncio.to_thread(_read)

    @router.post("/test")
    async def test(request: Request, body: TestBody):
        require_admin(request)
        owner = require_user(request)
        from src.notify import notifications
        channels = None
        if body.channels is not None:
            try:
                channels = notifications.clean_channels(body.channels)
            except ValueError as exc:
                raise HTTPException(400, str(exc))
        result = await notifications.notify(
            "test", "Test notification", "This is a test from Settings > Notifications.",
            owner=owner, tags="white_check_mark", force=True, channels=channels)
        return result

    return router
