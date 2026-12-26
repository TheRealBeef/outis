"""STT routes: server Whisper or a transcription host. Devices transcribe on their own."""

import asyncio
import logging

from fastapi import APIRouter, File, HTTPException, UploadFile
from core.error_shape import server_error

from src.documents.upload_limits import read_upload_limited, STT_MAX_AUDIO_BYTES
from src.speech.errors import SpeechError, reason

logger = logging.getLogger(__name__)


def setup_stt_routes(stt_service):
    router = APIRouter(prefix="/api/stt", tags=["stt"])

    @router.get("/stats")
    async def get_stt_stats():
        try:
            return await asyncio.to_thread(stt_service.get_stats)
        except Exception as e:
            logger.error(f"Failed to get STT stats: {e}")
            raise server_error("Reading STT stats failed", e) from e

    @router.post("/transcribe")
    async def transcribe_audio(file: UploadFile = File(...)):
        """Transcribe uploaded audio on the server. {"text": ""} = no speech heard."""
        if not await asyncio.to_thread(lambda: stt_service.available):
            raise HTTPException(status_code=503, detail={
                "error_code": "no_server_stt",
                "message": "Speech to text has no server engine. Turn it on in Settings > Voice, or use this device's."})
        audio_bytes = await read_upload_limited(file, STT_MAX_AUDIO_BYTES, "Audio file")
        if not audio_bytes:
            raise HTTPException(status_code=400, detail={"message": "Empty audio file"})
        try:
            text = await asyncio.to_thread(stt_service.transcribe, audio_bytes, file.filename, file.content_type)
        except SpeechError as e:
            code = "server_stt_failed" if e.code == "failed" else e.code
            raise HTTPException(status_code=e.status, detail={"error_code": code, "message": e.message}) from e
        except Exception as e:
            logger.error(f"Transcription error: {e}", exc_info=True)
            raise HTTPException(status_code=502, detail={"error_code": "server_stt_failed",
                                                         "message": f"Transcription failed: {reason(e)}"}) from e
        return {"text": text or ""}

    return router
