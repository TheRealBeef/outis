"""/api/sfx/* (sound-effects library: bundled CC0 set + the owner's uploads) and /api/sound/beats (beat markers
of an audio file in a chat / project folder, for the video timeline). Owner-scoped like /api/video/*."""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from core.deps import owner_of
from core.request_body import json_object

_MEDIA = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".oga": "audio/ogg",
          ".flac": "audio/flac", ".m4a": "audio/mp4", ".opus": "audio/ogg", ".aac": "audio/aac",
          ".webm": "audio/webm"}


def setup_sound_routes() -> APIRouter:
    router = APIRouter(tags=["video"])

    @router.get("/api/sfx")
    async def list_sfx(request: Request, q: Optional[str] = None):
        from src.gallery import sfx
        return {"sounds": sfx.list_sounds(owner_of(request), query=q or "")}

    @router.get("/api/sfx/{name}/file")
    async def sfx_file(request: Request, name: str):
        import os
        from src.gallery import sfx
        try:
            path = sfx.resolve(owner_of(request), sfx.PREFIX + name)
        except sfx.SfxError as exc:
            raise HTTPException(404, str(exc))
        return FileResponse(str(path), media_type=_MEDIA.get(os.path.splitext(str(path))[1].lower(), "audio/wav"))

    @router.post("/api/sfx")
    async def upload_sfx(request: Request):
        from src.gallery import sfx
        form = await request.form()
        up = form.get("file")
        if up is None or not hasattr(up, "read"):
            raise HTTPException(400, "file: the sound file")
        from src import constants as C
        from src.documents.upload_limits import read_upload_limited
        data = await read_upload_limited(up, C.SFX_UPLOAD_MAX_BYTES, "Sound upload")
        try:
            return await asyncio.to_thread(sfx.save_upload, owner_of(request), getattr(up, "filename", "") or "",
                                           data, str(form.get("name") or ""))
        except sfx.SfxError as exc:
            raise HTTPException(400, str(exc))

    @router.delete("/api/sfx/{name}")
    async def delete_sfx(request: Request, name: str):
        from src.gallery import sfx
        try:
            return await asyncio.to_thread(sfx.delete, owner_of(request), name)
        except sfx.SfxError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/api/sfx/{name}/restore")
    async def restore_sfx(request: Request, name: str):
        from src.gallery import sfx
        try:
            return await asyncio.to_thread(sfx.restore, owner_of(request), name)
        except sfx.SfxError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/api/sound/beats")
    async def beats(request: Request):
        """{src, chat | project, meter}: beat + downbeat markers of a workspace / Gallery audio file."""
        from src.gallery.visuals import soundsync as S
        from src.video.routes import _scope
        from src.video.sources import SourceError, resolve
        body = await json_object(request)
        scope = _scope(request, body.get("chat"), body.get("project"))
        try:
            path = resolve(scope, str(body.get("src") or ""))
            meter = int(body.get("meter") or 4)
            res = await asyncio.to_thread(S.analyse_file, str(path), decode=S.sandbox_decoder, meter=meter)
        except SourceError as exc:
            raise HTTPException(400, exc.text())
        except (S.SoundError, ValueError) as exc:
            raise HTTPException(400, str(exc))
        return {"tempo": res["tempo"], "meter": res["meter"], "duration": res["duration"],
                "markers": S.markers_of(res, source=str(body.get("clip") or ""))}

    return router
