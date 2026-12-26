"""/api/timeline. Owner from ``require_user``; writes are the user's (the agent loopback is refused: the agent
writes with ``manage_timeline``)."""
from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from core.deps import require_user


def setup_timeline_routes() -> APIRouter:
    from src.constants import (TIMELINE_ALL_LIMIT, TIMELINE_ALL_LIMIT_MAX, TIMELINE_STATUSES,
                               TIMELINE_UPCOMING_DAYS)
    from src.timeline import store
    router = APIRouter(prefix="/api/timeline", tags=["timeline"])

    def _writer(request: Request) -> str:
        owner = require_user(request)
        from core.deps import is_agent_request
        if is_agent_request(request):
            raise HTTPException(403, "Timeline edits here are the user's; the agent uses manage_timeline.")
        return owner

    async def _call(fn, *args, user: bool = False, **kwargs):
        def run():
            if not user:
                return fn(*args, **kwargs)
            from src.vault import history as vault_history
            with vault_history.actor("user", reason="timeline"):
                return fn(*args, **kwargs)
        try:
            return await asyncio.to_thread(run)
        except store.TimelineError as e:
            raise HTTPException(e.status, str(e))

    def _body(body: Any) -> Dict[str, Any]:
        return body if isinstance(body, dict) else {}

    @router.get("/upcoming")
    async def upcoming(request: Request, days: int = Query(TIMELINE_UPCOMING_DAYS, ge=0)):
        owner = require_user(request)
        return await _call(store.upcoming, owner, days)

    @router.get("/entries")
    async def entries(request: Request, subject: str = "entity", entity_kind: str = "", kind: str = "",
                      start: str = Query("", alias="from"), end: str = Query("", alias="to"),
                      limit: int = Query(TIMELINE_ALL_LIMIT, ge=1, le=TIMELINE_ALL_LIMIT_MAX),
                      offset: int = Query(0, ge=0)):
        """Every readable entity's stored entries on one list: open goals / deadlines first, then newest first."""
        owner = require_user(request)
        return await _call(store.entries, owner, subject=subject, entity_kind=entity_kind.strip() or None,
                           kind=kind.strip() or None, start=start.strip() or None, end=end.strip() or None,
                           limit=limit, offset=offset)

    @router.get("/{subject_type}/{subject_id:path}")
    async def read(request: Request, subject_type: str, subject_id: str):
        owner = require_user(request)
        return await _call(store.read, owner, {"type": subject_type, "id": subject_id})

    @router.post("/{subject_type}/{subject_id:path}")
    async def add(request: Request, subject_type: str, subject_id: str, body: Optional[dict] = None):
        """New entry, the user's. ``restore: true`` (Undo of a Remove) puts back the removed entry's ``source``,
        ``confirmed`` and ``trusted`` as they were."""
        owner = _writer(request)
        body = _body(body)
        entry = {k: v for k, v in body.items() if k in ("kind", "when", "end", "approx", "rel", "status", "text")}
        source, confirmed, trusted = "you", True, True
        if body.get("restore") is True and subject_type != "memory":
            source = str(body.get("source") or "").strip()[:300] or "you"
            confirmed = body.get("confirmed") is True
            trusted = body.get("trusted") is not False
        return await _call(store.add, owner, {"type": subject_type, "id": subject_id}, entry, source=source,
                           confirmed=confirmed, trusted=trusted, user=True)

    @router.patch("/entry/{entry_id}")
    async def edit(request: Request, entry_id: str, body: Optional[dict] = None):
        """Fields to change; ``confirm: true`` vouches for it; ``status`` alone marks met / missed / dropped."""
        owner = _writer(request)
        body = _body(body)
        fields = {k: v for k, v in body.items() if k in ("kind", "when", "end", "approx", "rel", "status", "text")}
        if "status" in fields and fields["status"] not in TIMELINE_STATUSES:
            raise HTTPException(400, f"status: one of {', '.join(TIMELINE_STATUSES)}")
        if not fields:
            if body.get("confirm"):
                return await _call(store.confirm, owner, entry_id, user=True)
            raise HTTPException(400, "nothing to change")
        if not entry_id.startswith("mem:") and (body.get("confirm") or set(fields) - {"status"}):
            fields.update(confirmed=True, trusted=True)
        return await _call(store.update, owner, entry_id, user=True, **fields)

    @router.delete("/entry/{entry_id}")
    async def delete(request: Request, entry_id: str):
        owner = _writer(request)
        await _call(store.remove, owner, entry_id, user=True)
        return {"ok": True}

    return router
