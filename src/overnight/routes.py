"""Overnight queue routes. ``/api/overnight`` (owner-scoped, the user's own controls) and the
token-authenticated podcast feed ``/api/podcast/{token}/...`` (auth-exempt in app.py; uniform 404)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response

from src import constants as C


def _owner(request: Request) -> str:
    from core.deps import owner_of, require_human
    require_human(request, message="These controls are the user's own.")
    return owner_of(request, empty="")


def _plan_until() -> datetime:
    """End of the coming window (naive UTC), or now + 24 h without a window."""
    from core.timefmt import user_now
    from src.overnight import worker
    now = datetime.now(timezone.utc)
    win = worker.window()
    if win is None:
        return (now + timedelta(hours=24)).replace(tzinfo=None)
    local = user_now(now)
    _start, end = win
    end_dt = local.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if end_dt <= local:
        end_dt += timedelta(days=1)
    return end_dt.astimezone(timezone.utc).replace(tzinfo=None)


def listing(owner: str) -> dict:
    from src.overnight import automations, store, worker
    out = store.listing(owner)
    queued = {(j.get("payload") or {}).get("automation_id") for j in out["jobs"] if j["kind"] == "automation_run"}
    try:
        plan = [p for p in automations.planned(owner or None, _plan_until()) if p["automation_id"] not in queued]
    except Exception:
        plan = []
    out["planned"] = plan
    out["status"] = worker.status()
    out["kinds"] = [{"kind": k, "label": v[0], "needs": v[1]} for k, v in C.OVERNIGHT_JOB_KINDS.items()
                    if k != "automation_run"]
    return out


def _bad(exc: Exception):
    raise HTTPException(400, str(exc))


def setup_overnight_routes() -> APIRouter:
    from src.overnight import podcast, store
    router = APIRouter(tags=["overnight"])

    @router.get("/api/overnight")
    async def overnight_list(request: Request):
        return await asyncio.to_thread(listing, _owner(request))

    @router.post("/api/overnight/jobs")
    async def overnight_add(request: Request, body: Optional[dict] = None):
        owner = _owner(request)
        body = body or {}
        kind = str(body.get("kind") or "")
        if kind == "automation_run":
            raise HTTPException(400, "Set an automation to run in the overnight window in its editor instead.")
        try:
            return await asyncio.to_thread(store.enqueue, kind, body.get("payload") or {}, owner or None,
                                           body.get("priority"), created_by="user", title=str(body.get("title") or ""))
        except ValueError as exc:
            _bad(exc)

    async def _job_call(fn, *args):
        try:
            return await asyncio.to_thread(fn, *args)
        except KeyError:
            raise HTTPException(404, "No such open job")

    @router.post("/api/overnight/jobs/{job_id}/cancel")
    async def overnight_cancel(request: Request, job_id: str):
        return await _job_call(store.cancel, job_id, _owner(request) or None)

    @router.post("/api/overnight/jobs/{job_id}/pause")
    async def overnight_hold(request: Request, job_id: str):
        return await _job_call(store.hold, job_id, _owner(request) or None, True)

    @router.post("/api/overnight/jobs/{job_id}/resume")
    async def overnight_resume(request: Request, job_id: str):
        return await _job_call(store.hold, job_id, _owner(request) or None, False)

    @router.post("/api/overnight/jobs/{job_id}/move")
    async def overnight_move(request: Request, job_id: str, body: Optional[dict] = None):
        delta = int((body or {}).get("delta") or 0)
        if delta not in (-1, 1):
            raise HTTPException(400, "delta must be -1 (up) or 1 (down)")
        return {"jobs": await _job_call(store.move, job_id, _owner(request) or None, delta)}

    @router.post("/api/overnight/reorder")
    async def overnight_reorder(request: Request, body: Optional[dict] = None):
        ids = (body or {}).get("ids")
        if not isinstance(ids, list):
            raise HTTPException(400, "ids must be a list of job ids")
        return {"jobs": await asyncio.to_thread(store.reorder, _owner(request) or None, [str(i) for i in ids])}

    @router.post("/api/overnight/pause")
    async def overnight_pause_all(request: Request, body: Optional[dict] = None):
        paused = bool((body or {}).get("paused", True))
        return {"paused": await asyncio.to_thread(store.set_paused_all, _owner(request) or None, paused)}


    def _feed_url(request: Request, owner: str) -> str:
        from src.settings.env import public_base_url
        base = public_base_url() or str(request.base_url).rstrip("/")
        return f"{base}/api/podcast/{podcast.token(owner or None)}/feed.xml"

    @router.get("/api/overnight/podcast")
    async def podcast_list(request: Request):
        owner = _owner(request)
        items = await asyncio.to_thread(podcast.items, owner or None)
        return {"items": items, "feed_url": await asyncio.to_thread(_feed_url, request, owner)}

    @router.post("/api/overnight/podcast")
    async def podcast_add(request: Request, body: Optional[dict] = None):
        owner = _owner(request)
        body = body or {}
        try:
            return await asyncio.to_thread(podcast.add_item, owner or None, body.get("url"),
                                           title=body.get("title") or "", added_by="user")
        except ValueError as exc:
            _bad(exc)

    @router.delete("/api/overnight/podcast/{item_id}")
    async def podcast_remove(request: Request, item_id: str):
        if not await asyncio.to_thread(podcast.remove_item, _owner(request) or None, item_id):
            raise HTTPException(404, "No such link")
        return {"ok": True}

    @router.post("/api/overnight/podcast/rotate")
    async def podcast_rotate(request: Request):
        owner = _owner(request)
        await asyncio.to_thread(podcast.token, owner or None, rotate=True)
        return {"feed_url": await asyncio.to_thread(_feed_url, request, owner)}


    def _not_found():
        raise HTTPException(404, "Not found")

    @router.get("/api/podcast/{tok}/feed.xml")
    async def podcast_feed(request: Request, tok: str):
        found, owner = await asyncio.to_thread(podcast.owner_for_token, tok)
        if not found:
            _not_found()
        from src.settings.env import public_base_url
        base = public_base_url() or str(request.base_url).rstrip("/")
        xml = await asyncio.to_thread(podcast.feed_xml, owner, base, tok)
        return Response(xml, media_type="application/rss+xml; charset=utf-8",
                        headers={"Cache-Control": "private, no-store"})

    @router.get("/api/podcast/{tok}/audio/{name}")
    async def podcast_audio(tok: str, name: str):
        found, owner = await asyncio.to_thread(podcast.owner_for_token, tok)
        hit = await asyncio.to_thread(podcast.audio_file, owner, name) if found else None
        if not hit:
            _not_found()
        return FileResponse(hit[0], media_type=hit[1], headers={"Cache-Control": "private, no-store"})

    return router
