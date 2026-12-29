"""TTS API routes: server Kokoro or a speech host; "none" = devices speak."""

from fastapi import APIRouter, HTTPException, Request
from core import private_chats
from core.error_shape import server_error
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
import asyncio
import logging

from core.middleware import require_admin
from src.speech.errors import SpeechError

logger = logging.getLogger(__name__)

class TTSRequest(BaseModel):
    text: str
    format: str = "audio"
    session: str = ""  # the chat it reads out; none named = audio not cached, it could be a private one

def setup_tts_routes(tts_service):
    router = APIRouter(prefix="/api/tts", tags=["tts"])

    @router.get("/stats")
    async def get_tts_stats():
        try:
            return await asyncio.to_thread(tts_service.get_stats)
        except Exception as e:
            logger.error(f"Failed to get TTS stats: {e}")
            raise server_error("Reading TTS stats failed", e) from e

    @router.post("/synthesize")
    async def synthesize_speech(request: TTSRequest):
        speaks_on_device = getattr(tts_service, "speaks_on_device", None)
        if callable(speaks_on_device) and await asyncio.to_thread(speaks_on_device):
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=409, content={
                "error": "device_tts", "error_code": "device_tts",
                "detail": "Text to speech has no server engine: speak it on this device."})
        why = await asyncio.to_thread(tts_service.unavailable_reason)
        if why:
            raise HTTPException(status_code=503, detail={"error_code": "no_server_tts", "message": why})
        try:
            if not request.session or private_chats.has(request.session):
                private_chats.hide_log_text()
            audio_data = await asyncio.to_thread(tts_service.synthesize, request.text)
        except SpeechError as e:
            code = {"failed": "server_tts_failed", "too_long": "tts_text_too_long"}.get(e.code, e.code)
            raise HTTPException(status_code=e.status, detail={"error_code": code, "message": e.message}) from e
        except Exception as e:
            raise server_error("Synthesis failed", e) from e
        if request.format == "base64":
            import base64
            return {"audio": base64.b64encode(audio_data).decode("ascii")}
        is_mp3 = audio_data[:3] == b'ID3' or (len(audio_data) >= 2 and audio_data[0] == 0xff and (audio_data[1] & 0xe0) == 0xe0)
        mime = "audio/mpeg" if is_mp3 else "audio/wav"
        return Response(content=audio_data, media_type=mime, headers={
            "Content-Disposition": "inline; filename=speech.mp3" if is_mp3 else "inline; filename=speech.wav"})

    @router.get("/audio/{audio_id}")
    async def get_spoken_audio(audio_id: str, request: Request):
        """text_to_speech tool audio (deliver "chat"), owner only."""
        from core.deps import require_user
        from src.tools.impl.tts import audio_kind, find_audio, sweep_all
        owner = require_user(request)
        await asyncio.to_thread(sweep_all)
        path = find_audio(owner, audio_id)
        if not path:
            raise HTTPException(status_code=404, detail="audio not found")
        with open(path, "rb") as fh:
            head = fh.read(4)
        _ext, mime = audio_kind(head)
        return FileResponse(path, media_type=mime, headers={"Cache-Control": "private, max-age=86400"})

    @router.post("/clear-cache")
    async def clear_tts_cache(request: Request):
        require_admin(request)
        try:
            await asyncio.to_thread(tts_service.clear_cache)
            return {"success": True, "message": "Cache cleared"}
        except Exception as e:
            logger.error(f"Failed to clear cache: {e}")
            raise server_error("Clearing the TTS cache failed", e) from e

    return router
