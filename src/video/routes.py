"""/api/video/* for the timeline window (web) and the project Video tab. Owner-scoped: a chat must be the
caller's, a project the caller's. Saves carry the version they started from (409 + the current one on a
conflict). Rendering refuses with a clear message when no sandbox container is set up."""
from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from core.deps import owner_of
from core.request_body import json_object
from src import constants as C


def _scope(request: Request, chat: Optional[str], project: Optional[str]):
    from src.video import store
    owner = owner_of(request)
    if chat:
        from src.chat.routes.sessions import verify_session_owner
        verify_session_owner(request, chat)
    try:
        return store.scope_for(owner, session_id=chat or None, project_id=project or None)
    except store.ScopeError as exc:
        raise HTTPException(exc.status, str(exc))


def _granted(chat: Optional[str]) -> bool:
    if not chat:
        return False
    try:
        from src.trust import chat_grants
        from src.trust.chat_grants import _history_of
        return any(e.get("name") in C.VIDEO_TOOLS for e in chat_grants.effective(chat, _history_of(chat) or []))
    except Exception:
        return False


def state(scope, vid: Optional[str], *, chat: Optional[str]) -> Dict[str, Any]:
    from src.video import jobs, store
    videos = store.list_videos(scope)
    pick = store.clean_id(vid) if vid else (videos[0]["id"] if videos else C.VIDEO_DEFAULT_ID)
    cur = store.read(scope, pick, who="ui")
    from src.video.freshness import render_key
    key = render_key(scope, cur)
    # available = an edit list exists here; a grant alone (request_tools "media" grants video tools with every
    # media tool) must not offer an empty timeline
    return {"scope": scope.public(), "granted": _granted(chat), "available": bool(videos), "videos": videos,
            "sandbox": jobs.sandbox_ready(),
            "video": ({"id": pick, "spec": cur["spec"], "hash": cur["hash"], "error": cur.get("error"),
                       "notes": cur.get("notes") or [], "updated_at": cur.get("updated_at") or ""}
                      if cur else {"id": pick, "spec": None, "hash": None}),
            "render_key": key,
            "preview": jobs.shown_render(scope, pick, key),
            "job": jobs.live_job(scope, pick) or jobs.last_job(scope, pick),
            "presets": {k: list(v) for k, v in C.VIDEO_PRESETS.items()}}


def setup_video_routes() -> APIRouter:
    router = APIRouter(prefix="/api/video", tags=["video"])

    @router.get("/state")
    async def video_state(request: Request, chat: str = "", project: str = "", video: str = ""):
        scope = await asyncio.to_thread(_scope, request, chat, project)
        return await asyncio.to_thread(state, scope, video or None, chat=chat or None)

    @router.put("/edit")
    async def video_save(request: Request, chat: str = "", project: str = "", video: str = ""):
        from src.video import store
        from src.video.spec import VideoError
        body = await json_object(request)
        scope = await asyncio.to_thread(_scope, request, chat, project)
        base = body.get("version")
        try:
            r = await asyncio.to_thread(store.save, scope, video or C.VIDEO_DEFAULT_ID, body.get("spec"),
                                        base="" if base is None else str(base), who="ui")
        except store.Conflict as exc:
            raise HTTPException(409, {"message": str(exc).replace("edit_video action=get, or ", ""),
                                      "current": exc.current})
        except VideoError as exc:
            raise HTTPException(400, "; ".join(exc.errors[:12]))
        except store.ScopeError as exc:
            raise HTTPException(exc.status, str(exc))
        return {"video": {"id": r["id"], "spec": r["spec"], "hash": r["hash"], "notes": r.get("notes") or []}}

    @router.post("/new")
    async def video_new(request: Request, chat: str = "", project: str = ""):
        from src.video import store
        body = await json_object(request, required=False)
        scope = await asyncio.to_thread(_scope, request, chat, project)
        title = " ".join(str(body.get("title") or "").split())[:120] or "New video"
        taken = {v["id"] for v in await asyncio.to_thread(store.list_videos, scope)}
        base = store.clean_id(body.get("video") or ("main" if "main" not in taken else title))
        vid, n = base, 2
        while vid in taken:
            vid, n = f"{base}-{n}", n + 1
        spec = {"title": title, "preset": body.get("preset") or C.VIDEO_DEFAULT_PRESET,
                "tracks": [{"kind": "video", "clips": []}, {"kind": "text", "clips": []},
                           {"kind": "audio", "clips": []}]}
        r = await asyncio.to_thread(store.save, scope, vid, spec, base="", who="ui")
        return {"video": {"id": r["id"], "spec": r["spec"], "hash": r["hash"]}}

    @router.post("/render")
    async def video_render(request: Request, chat: str = "", project: str = "", video: str = ""):
        from src.video import jobs
        from src.video.spec import VideoError
        body = await json_object(request, required=False)
        scope = await asyncio.to_thread(_scope, request, chat, project)
        try:
            j = jobs.start(scope, video or C.VIDEO_DEFAULT_ID, mode=str(body.get("mode") or "preview"),
                           owner=owner_of(request), session_id=chat or None)
        except VideoError as exc:
            raise HTTPException(409 if isinstance(exc, jobs.NoSandbox) else 400, "; ".join(exc.errors))
        return {"job": j}

    @router.post("/cancel/{job_id}")
    async def video_cancel(request: Request, job_id: str):
        from src.video import jobs
        owner = owner_of(request)
        j = jobs.cancel(job_id, owner, by="route")
        if j is None:
            raise HTTPException(404, "Nothing like that is rendering.")
        return {"job": await jobs.wait_end(job_id, owner, C.VIDEO_CANCEL_WAIT_SECONDS) or j}

    @router.get("/preview")
    async def video_preview(request: Request, chat: str = "", project: str = "", video: str = ""):
        from src.video import store
        scope = await asyncio.to_thread(_scope, request, chat, project)
        path = store.preview_path(scope, video or C.VIDEO_DEFAULT_ID)
        if path is None:
            raise HTTPException(404, "No preview yet: Render preview first.")
        media = "video/webm" if path.suffix == ".webm" else "video/mp4"
        return FileResponse(str(path), media_type=media, headers={"Cache-Control": "private, max-age=60"})

    @router.post("/from-gallery/{image_id}")
    async def video_from_gallery(request: Request, image_id: str):
        """Gallery "Open in timeline" / "Render again": the render's edit list back on its chat's / project's
        timeline (a new id when that one holds something else); ``render`` = start a final render of it."""
        from src.video import jobs, store
        from src.video.spec import VideoError
        body = await json_object(request, required=False)
        owner = owner_of(request)
        try:
            scope, r = await asyncio.to_thread(store.from_gallery, owner, image_id, who="ui")
        except store.ScopeError as exc:
            raise HTTPException(exc.status, str(exc))
        except VideoError as exc:
            raise HTTPException(400, "; ".join(exc.errors[:12]))
        out: Dict[str, Any] = {"scope": scope.public(), "video": {"id": r["id"], "hash": r["hash"]}, "job": None}
        if body.get("render"):
            try:
                out["job"] = jobs.start(scope, r["id"], mode="final", owner=owner, session_id=scope.session_id or None)
            except VideoError as exc:
                raise HTTPException(409 if isinstance(exc, jobs.NoSandbox) else 400, "; ".join(exc.errors))
        return out

    @router.get("/media")
    async def video_media(request: Request, chat: str = "", project: str = ""):
        from src.video import store
        scope = await asyncio.to_thread(_scope, request, chat, project)
        return {"items": await asyncio.to_thread(store.media_bin, scope)}

    return router
