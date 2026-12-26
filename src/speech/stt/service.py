"""Multi-provider server STT: local Whisper or an OpenAI-compatible host (Whisper, Parakeet ...)."""

import importlib.util
import io
import logging
import httpx
from pathlib import Path
from typing import Optional, Dict, Any

from src.constants import (
    SPEECH_PROVIDER_NONE, STT_LANGUAGE_CODES, STT_REQUEST_TIMEOUT_SECONDS, STT_VAD_FILTER_DEFAULT,
)
from src.speech.errors import SpeechError, reason

logger = logging.getLogger(__name__)


_EXT_FORMATS = {
    ".webm": (".webm", "audio/webm"), ".weba": (".webm", "audio/webm"),
    ".ogg": (".ogg", "audio/ogg"), ".oga": (".ogg", "audio/ogg"), ".opus": (".ogg", "audio/ogg"),
    ".m4a": (".m4a", "audio/mp4"), ".mp4": (".m4a", "audio/mp4"), ".aac": (".aac", "audio/aac"),
    ".3gp": (".m4a", "audio/mp4"), ".wav": (".wav", "audio/wav"), ".mp3": (".mp3", "audio/mpeg"),
    ".flac": (".flac", "audio/flac"),
}
_TYPE_FORMATS = {
    "audio/webm": (".webm", "audio/webm"), "video/webm": (".webm", "audio/webm"),
    "audio/ogg": (".ogg", "audio/ogg"), "application/ogg": (".ogg", "audio/ogg"), "audio/opus": (".ogg", "audio/ogg"),
    "audio/mp4": (".m4a", "audio/mp4"), "audio/m4a": (".m4a", "audio/mp4"), "audio/x-m4a": (".m4a", "audio/mp4"),
    "video/mp4": (".m4a", "audio/mp4"), "audio/aac": (".aac", "audio/aac"), "audio/wav": (".wav", "audio/wav"),
    "audio/x-wav": (".wav", "audio/wav"), "audio/wave": (".wav", "audio/wav"), "audio/mpeg": (".mp3", "audio/mpeg"),
    "audio/flac": (".flac", "audio/flac"),
}
DEFAULT_AUDIO_FORMAT = (".webm", "audio/webm")


def detect_audio_format(audio_bytes: bytes, filename: Optional[str] = None,
                        content_type: Optional[str] = None) -> tuple[str, str]:
    """``(suffix, content type)``: magic bytes, name, claimed type, else webm."""
    head = bytes(audio_bytes[:16] or b"")
    if head.startswith(b"OggS"):
        return ".ogg", "audio/ogg"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return ".webm", "audio/webm"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return ".m4a", "audio/mp4"
    if head.startswith(b"RIFF") and head[8:12] == b"WAVE":
        return ".wav", "audio/wav"
    if head.startswith(b"fLaC"):
        return ".flac", "audio/flac"
    if head.startswith(b"ID3"):
        return ".mp3", "audio/mpeg"
    if len(head) >= 2 and head[0] == 0xFF and head[1] in (0xF1, 0xF9):
        return ".aac", "audio/aac"
    if len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0:
        return ".mp3", "audio/mpeg"
    suffix = Path(str(filename or "")).suffix.lower()
    if suffix in _EXT_FORMATS:
        return _EXT_FORMATS[suffix]
    ctype = str(content_type or "").split(";")[0].strip().lower()
    return _TYPE_FORMATS.get(ctype, DEFAULT_AUDIO_FORMAT)


def server_provider(value) -> str:
    """Local | endpoint:<id> | none (anything else: devices only)."""
    if isinstance(value, str) and (value == "local" or value.startswith("endpoint:")):
        return value
    return SPEECH_PROVIDER_NONE


def _host_error(exc: Exception) -> str:
    """Endpoint failure in one line: status + the host's own words when it sent any."""
    resp = getattr(exc, "response", None)
    if resp is not None:
        body = " ".join((resp.text or "").split())[:200]
        return f"HTTP {resp.status_code}" + (f": {body}" if body else "")
    return reason(exc)


class STTService:
    """Multi-provider STT; settings read per call.

    Failures raise SpeechError (reason shown to the user); "" = no speech heard."""


    def _load_settings(self) -> dict:
        from src.settings.store import load_settings
        saved = load_settings()
        return {
            "stt_enabled": saved.get("stt_enabled", False),
            "stt_provider": saved.get("stt_provider", SPEECH_PROVIDER_NONE),
            "stt_model": saved.get("stt_model", "base"),
            "stt_language": saved.get("stt_language", ""),
            "stt_vad_filter": saved.get("stt_vad_filter", STT_VAD_FILTER_DEFAULT),
        }

    @property
    def available(self) -> bool:
        """Server can transcribe. Cheap: never loads a model (stats call this)."""
        return not self.unavailable_reason()

    def unavailable_reason(self, settings: Optional[dict] = None) -> str:
        """Why the server cannot transcribe ("" = it can). Cheap."""
        settings = settings or self._load_settings()
        if not settings.get("stt_enabled"):
            return "Speech to text is off (Settings > Voice)."
        provider = server_provider(settings["stt_provider"])
        if provider == "local":
            if importlib.util.find_spec("faster_whisper") is None:
                return "faster-whisper is not installed on this server."
            return ""
        if provider.startswith("endpoint:"):
            return ""
        return "Speech to text has no server engine (Settings > Voice)."

    def _ready(self) -> tuple[dict, str, str]:
        """(settings, provider, language) or SpeechError."""
        settings = self._load_settings()
        why = self.unavailable_reason(settings)
        if why:
            raise SpeechError("off" if not settings.get("stt_enabled") else "no_engine", why)
        raw = str(settings.get("stt_language") or "").strip()
        language = raw.lower()
        if language and language not in STT_LANGUAGE_CODES:
            raise SpeechError("bad_language", f"Speech-to-text language {raw!r} is not a Whisper language "
                                              "code (en, de, sv ...). Fix it in Settings > Voice.")
        return settings, server_provider(settings["stt_provider"]), language


    def _get_whisper(self, model_size: str):
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise SpeechError("no_engine", "faster-whisper is not installed on this server.") from exc
        try:
            import torch
            use_cuda = torch.cuda.is_available()
        except Exception:
            use_cuda = False
        device = "cuda" if use_cuda else "cpu"
        compute_type = "float16" if device == "cuda" else "int8"
        from src.models.cache import WHISPER_MODELS
        key = model_size if (device, compute_type) == ("cpu", "int8") else (model_size, device, compute_type)

        def _load():
            model = WhisperModel(model_size, device=device, compute_type=compute_type)
            logger.info(f"faster-whisper model '{model_size}' loaded on {device}")
            return model

        try:
            return WHISPER_MODELS.get_or_load(key, _load)
        except Exception as exc:
            logger.error("Failed to load whisper model %r: %s", model_size, exc, exc_info=True)
            raise SpeechError("failed", f"Could not load the faster-whisper model {model_size!r}: {reason(exc)}") from exc

    def _decode(self, model, audio_bytes: bytes, audio_format: tuple[str, str]):
        """Bytes -> 16 kHz mono samples (in memory, no temp file); unreadable audio = bad_audio."""
        from faster_whisper.audio import decode_audio
        try:
            return decode_audio(io.BytesIO(audio_bytes), sampling_rate=model.feature_extractor.sampling_rate)
        except Exception as exc:
            logger.warning("STT could not decode %s audio: %s", audio_format[0], exc)
            why = getattr(exc, "strerror", None) or reason(exc)
            raise SpeechError("bad_audio", f"The server could not read this audio ({audio_format[0][1:]}): "
                                           f"{why}.") from exc

    def _run_local(self, audio_bytes: bytes, settings: dict, language: str,
                   audio_format: tuple[str, str], *, words: bool):
        model = self._get_whisper(str(settings.get("stt_model") or "base"))
        samples = self._decode(model, audio_bytes, audio_format)
        kwargs = {"word_timestamps": True} if words else {}
        if settings.get("stt_vad_filter", STT_VAD_FILTER_DEFAULT) is not False:
            kwargs["vad_filter"] = True
        if language:
            kwargs["language"] = language
        from src.models.cache import WHISPER_MODELS
        try:
            with WHISPER_MODELS.hold_model(model):
                segments, info = model.transcribe(samples, **kwargs)
                segments = list(segments)
        except Exception as exc:
            logger.error("Local STT failed: %s", exc, exc_info=True)
            raise SpeechError("failed", f"faster-whisper failed: {reason(exc)}") from exc
        logger.info("Local STT: %d segments, lang=%s, prob=%.2f", len(segments), info.language,
                    info.language_probability)
        return segments


    def _post_endpoint(self, audio_bytes: bytes, endpoint_id: str, data: dict,
                       audio_format: tuple[str, str]) -> dict:
        from core.database import SessionLocal, ModelEndpoint

        with SessionLocal() as db:
            ep = db.query(ModelEndpoint).filter(ModelEndpoint.id == endpoint_id).first()
            if not ep:
                raise SpeechError("no_engine", "The speech-to-text host in Settings > Voice no longer exists.")
            base_url = ep.base_url.rstrip("/")
            api_key = ep.api_key
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        files = {"file": ("audio" + audio_format[0], io.BytesIO(audio_bytes), audio_format[1])}
        try:
            r = httpx.post(base_url + "/audio/transcriptions", headers=headers, files=files, data=data,
                           timeout=STT_REQUEST_TIMEOUT_SECONDS)
            r.raise_for_status()
            out = r.json()
        except Exception as exc:
            logger.error("API STT failed (%s): %s", base_url, exc)
            raise SpeechError("failed", f"The speech-to-text host failed: {_host_error(exc)}") from exc
        if not isinstance(out, dict):
            raise SpeechError("failed", "The speech-to-text host sent no transcript.")
        return out


    def transcribe(self, audio_bytes: bytes, filename: Optional[str] = None,
                   content_type: Optional[str] = None) -> str:
        """Text ("" = no speech heard); SpeechError with the reason otherwise."""
        if not audio_bytes:
            raise SpeechError("empty", "Empty audio file")
        settings, provider, language = self._ready()
        audio_format = detect_audio_format(audio_bytes, filename, content_type)
        if provider == "local":
            segments = self._run_local(audio_bytes, settings, language, audio_format, words=False)
            return " ".join(t for t in (seg.text.strip() for seg in segments) if t)
        data = {"model": settings["stt_model"] or "whisper-1"}
        if language:
            data["language"] = language
        out = self._post_endpoint(audio_bytes, provider.split(":", 1)[1], data, audio_format)
        return str(out.get("text") or "").strip()

    def transcribe_words(self, audio_bytes: bytes, filename: Optional[str] = None,
                         content_type: Optional[str] = None) -> Optional[list]:
        """[{word, start, end}] (seconds) for lip sync; None = no words heard / the host gives no word times. Local
        faster-whisper ``word_timestamps``; an endpoint ``verbose_json`` + word granularity. SpeechError
        when it cannot run."""
        if not audio_bytes:
            raise SpeechError("empty", "Empty audio file")
        settings, provider, language = self._ready()
        audio_format = detect_audio_format(audio_bytes, filename, content_type)
        if provider == "local":
            segments = self._run_local(audio_bytes, settings, language, audio_format, words=True)
            out = [{"word": str(w.word).strip(), "start": round(float(w.start), 3), "end": round(float(w.end), 3)}
                   for seg in segments for w in (getattr(seg, "words", None) or []) if str(w.word).strip()]
            return out or None
        data = {"model": settings["stt_model"] or "whisper-1", "response_format": "verbose_json",
                "timestamp_granularities[]": "word"}
        if language:
            data["language"] = language
        words = self._post_endpoint(audio_bytes, provider.split(":", 1)[1], data, audio_format).get("words") or []
        out = [{"word": str(w.get("word", "")).strip(), "start": round(float(w["start"]), 3),
                "end": round(float(w["end"]), 3)}
               for w in words if isinstance(w, dict) and "start" in w and "end" in w]
        return out or None

    def _model_loaded(self, model_size: str) -> bool:
        from src.models.cache import WHISPER_MODELS
        return any(k == model_size or (isinstance(k, tuple) and k[:1] == (model_size,)) for k in WHISPER_MODELS.keys())

    def get_stats(self) -> Dict[str, Any]:
        """Never loads a model: the page and every app start read this."""
        settings = self._load_settings()
        stt_enabled = bool(settings.get("stt_enabled", False))
        provider = server_provider(settings["stt_provider"])
        why = self.unavailable_reason(settings)
        server = not why
        stats = {
            "enabled": stt_enabled,
            "available": server,
            "server_reason": why if stt_enabled and provider != SPEECH_PROVIDER_NONE else "",
            "provider": provider if stt_enabled else "disabled",
            "model": settings["stt_model"],
            "language": settings.get("stt_language", ""),
        }
        if provider == "local":
            stats["model_loaded"] = self._model_loaded(settings["stt_model"])
            stats["engine"] = f"faster-whisper {settings['stt_model']} on this server"
        elif provider.startswith("endpoint:"):
            stats["endpoint_id"] = provider.split(":", 1)[1]
            stats["engine"] = f"{settings['stt_model'] or 'whisper-1'} on a host you added"
        else:
            stats["engine"] = ""
        from src.speech import assets
        from src.constants import SPEECH_DEFAULT_DEVICE_STT_MODEL, SPEECH_STT_MODEL_PACKS
        stats["device_models"] = [m for m in SPEECH_STT_MODEL_PACKS if assets.browser_ready(m)]
        stats["device_default"] = SPEECH_DEFAULT_DEVICE_STT_MODEL
        return stats


_stt_service = None

def get_stt_service() -> STTService:
    global _stt_service
    if _stt_service is None:
        _stt_service = STTService()
    return _stt_service
