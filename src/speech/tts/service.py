"""Multi-provider server TTS: local Kokoro or an OpenAI-compatible /audio/speech host."""

import json
import logging
import hashlib
import httpx
from pathlib import Path
from typing import Optional, Dict, Any

from core import private_chats
from src.constants import (
    KOKORO_DROPPED_LANGS, KOKORO_VOICES, SPEECH_PROVIDER_NONE, TTS_CACHE_DIR, TTS_DEFAULT_VOICES,
    TTS_REQUEST_TIMEOUT_SECONDS, TTS_TEXT_MAX_CHARS,
)
from src.speech.errors import SpeechError, reason
from src.speech.tts.kokoro import KokoroEngine, kokoro_lang, missing_reason

logger = logging.getLogger(__name__)


def _safe_speed(value, default: float = 1.0) -> float:
    """Stored tts_speed, defensive: non-numeric config must not raise."""
    try:
        speed = float(value)
    except (TypeError, ValueError):
        return default
    return speed if speed > 0 else default


def server_provider(value) -> str:
    """Local | endpoint:<id> | none (anything else: devices speak)."""
    if isinstance(value, str) and (value == "local" or value.startswith("endpoint:")):
        return value
    return SPEECH_PROVIDER_NONE


_OPENAI_VOICES = frozenset({"alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer", "verse"})


def resolve_voice(provider: str, voice) -> str:
    """Voice for the provider; "" or another provider's name -> its default. Local: a voice this server does
    not offer (an OpenAI name, a dropped Japanese / Chinese voice, a typo) -> the default (``voice_note``
    says why)."""
    voice = voice.strip() if isinstance(voice, str) else ""
    if provider == "local":
        return voice if voice in KOKORO_VOICES else TTS_DEFAULT_VOICES["local"]
    if provider.startswith("endpoint:"):
        return voice or TTS_DEFAULT_VOICES["endpoint"]
    return voice


def voice_note(provider: str, voice) -> str:
    """Why the stored voice is not the one speaking ("" = it is)."""
    voice = voice.strip() if isinstance(voice, str) else ""
    if provider != "local" or not voice or voice in KOKORO_VOICES:
        return ""
    default = TTS_DEFAULT_VOICES["local"]
    lang = KOKORO_DROPPED_LANGS.get(voice[:1].lower()) if voice[1:2] in ("f", "m") else None
    if lang:
        return (f"Voice {voice} is {lang}: this server offers no Japanese or Chinese voices (espeak-ng cannot "
                f"pronounce them for Kokoro), so {default} speaks. Pick another voice.")
    if voice.lower() in _OPENAI_VOICES:
        return f"{voice} is a speech-host voice, not a Kokoro one, so {default} speaks. Pick a Kokoro voice."
    return f"Voice {voice} is not one of this server's Kokoro voices, so {default} speaks. Pick one from the list."


def _cache_max_bytes() -> int:
    """tts_cache_max_mb setting (0 = no limit)."""
    from src.settings.specs import read
    return int(read("tts_cache_max_mb")) * 1024 * 1024


class TTSService:
    """Multi-provider TTS; settings read per call.

    Provider "none" = clients speak on the device (/api/tts/synthesize -> 409); failures raise SpeechError
    (reason shown to the user).
    """

    def __init__(self, cache_dir: str = TTS_CACHE_DIR):
        self.cache_dir = Path(cache_dir)
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.warning("TTS cache dir unavailable: %s", exc)
        self._kokoro = KokoroEngine()

    @property
    def max_cache_bytes(self) -> int:
        return _cache_max_bytes()


    def _load_settings(self) -> dict:
        from src.settings.store import load_settings
        saved = load_settings()
        return {
            "tts_enabled": saved.get("tts_enabled", False),
            "tts_provider": saved.get("tts_provider", SPEECH_PROVIDER_NONE),
            "tts_model": saved.get("tts_model", "tts-1"),
            "tts_voice": saved.get("tts_voice", ""),
            "tts_speed": saved.get("tts_speed", "1"),
        }

    @property
    def available(self) -> bool:
        return not self.unavailable_reason()

    def unavailable_reason(self, settings: Optional[dict] = None) -> str:
        """Why the server cannot speak ("" = it can). Cheap: installed, not loaded."""
        settings = settings or self._load_settings()
        if not settings.get("tts_enabled"):
            return "Text to speech is off (Settings > Voice)."
        provider = server_provider(settings["tts_provider"])
        if provider == "local":
            return missing_reason()
        if provider.startswith("endpoint:"):
            return ""
        return "Text to speech has no server engine (Settings > Voice)."


    def _cache_key(self, text: str, provider: str, model: str, voice: str, speed: float = 1.0) -> str:
        raw = f"{provider}|{model}|{voice}|{speed}|{text}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def _get_cached(self, key: str) -> Optional[bytes]:
        for ext in (".mp3", ".wav"):
            path = self.cache_dir / f"{key}{ext}"
            if path.exists():
                return path.read_bytes()
        return None

    def _put_cache(self, key: str, data: bytes, words: Optional[list] = None):
        if private_chats.private_work():
            return
        ext = ".mp3" if (len(data) >= 3 and (data[:3] == b'ID3' or (data[0] == 0xff and (data[1] & 0xe0) == 0xe0))) else ".wav"
        try:
            (self.cache_dir / f"{key}{ext}").write_bytes(data)
            if words:
                (self.cache_dir / f"{key}.words.json").write_text(json.dumps(words), encoding="utf-8")
        except OSError as exc:  # a full / read-only cache never fails the speech itself
            logger.warning("TTS cache write failed: %s", exc)
            return
        self._enforce_cache_limit()

    def _enforce_cache_limit(self):
            """Evict oldest files over byte limit."""
            if self.max_cache_bytes <= 0:
                return

            try:
                files = []
                total_size = 0

                for f in self.cache_dir.iterdir():
                    try:
                        if f.is_file() and f.suffix.lower() in (".mp3", ".wav"):
                            files.append(f)
                            total_size += f.stat().st_size
                    except OSError:
                        continue

                if total_size > self.max_cache_bytes:
                    logger.info(
                        f"TTS cache ({total_size} bytes) exceeded limit ({self.max_cache_bytes} bytes). Evicting oldest files."
                    )

                    try:
                        files.sort(key=lambda f: f.stat().st_mtime)
                    except OSError as e:
                        logger.warning(f"Failed to sort cache files by mtime: {e}")

                    target_size = self.max_cache_bytes * 0.8

                    while files and total_size > target_size:
                        f = files.pop(0)
                        try:
                            size = f.stat().st_size
                            f.unlink()
                            (f.parent / f"{f.stem}.words.json").unlink(missing_ok=True)
                            total_size -= size
                        except OSError as e:
                            logger.warning(f"Failed to evict cache file {f}: {e}")
                            continue

            except Exception as e:
                logger.warning(f"Error enforcing TTS cache limit: {e}", exc_info=True)

    def clear_cache(self):
        count = 0
        for f in self.cache_dir.glob("*.*"):
            f.unlink()
            count += 1
        logger.info(f"Cleared {count} cached TTS files")


    def _synthesize_api(self, text: str, endpoint_id: str, model: str, voice: str, speed: float = 1.0) -> bytes:
        from core.database import SessionLocal, ModelEndpoint

        with SessionLocal() as db:
            ep = db.query(ModelEndpoint).filter(ModelEndpoint.id == endpoint_id).first()
            if not ep:
                raise SpeechError("no_engine", "The text-to-speech host in Settings > Voice no longer exists.")
            base_url = ep.base_url.rstrip("/")
            api_key = ep.api_key

        url = base_url + "/audio/speech"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        payload = {
            "model": model,
            "input": text,
            "voice": voice,
            "response_format": "mp3",
            "speed": speed,
        }

        try:
            r = httpx.post(url, json=payload, headers=headers, timeout=TTS_REQUEST_TIMEOUT_SECONDS)
            r.raise_for_status()
        except Exception as e:
            logger.error(f"API TTS synthesis failed: {e}")
            resp = getattr(e, "response", None)
            why = (f"HTTP {resp.status_code}: " + " ".join((resp.text or "").split())[:200]) if resp is not None else reason(e)
            raise SpeechError("failed", f"The text-to-speech host failed: {why}") from e
        if not r.content:
            raise SpeechError("failed", "The text-to-speech host sent no audio.")
        logger.info(f"API TTS: {len(r.content)} bytes from {base_url}")
        return r.content


    def _ready(self, text: str, voice: Optional[str]) -> tuple[dict, str, str, float, str]:
        """(settings, provider, voice, speed, text) or SpeechError (off, no engine, empty, too long)."""
        settings = self._load_settings()
        why = self.unavailable_reason(settings)
        if why:
            raise SpeechError("off" if not settings.get("tts_enabled") else "no_engine", why)
        provider = server_provider(settings["tts_provider"])
        text = str(text or "").strip()
        if not text:
            raise SpeechError("empty", "There is no text to speak.")
        if len(text) > TTS_TEXT_MAX_CHARS:
            raise SpeechError("too_long", f"Text to speech takes at most {TTS_TEXT_MAX_CHARS} characters at a "
                                          f"time (got {len(text)}); split it into shorter pieces.")
        # per-call voice (text_to_speech tool, edit_video narration); provider's default when unset. A
        # per-call name this server lacks is refused (named); a stored one falls back (voice_note).
        asked = voice.strip() if isinstance(voice, str) else ""
        if provider == "local" and asked and asked not in KOKORO_VOICES and asked.lower() not in _OPENAI_VOICES:
            kokoro_lang(asked)
        voice = resolve_voice(provider, asked or settings["tts_voice"])
        return settings, provider, voice, _safe_speed(settings.get("tts_speed", "1")), text

    def synthesize(self, text: str, use_cache: bool = True, voice: Optional[str] = None) -> bytes:
        """Audio bytes (WAV from Kokoro, MP3 from a host); SpeechError with the reason otherwise."""
        settings, provider, voice, speed, text = self._ready(text, voice)
        model = settings["tts_model"]
        key = self._cache_key(text, provider, model, voice, speed)
        if use_cache:
            cached = self._get_cached(key)
            if cached:
                logger.info(f"TTS cache hit ({len(text)} chars)")
                return cached
        if provider == "local":
            res = self._kokoro.speak(text, voice, speed)
            if use_cache:
                self._put_cache(key, res["audio"], res.get("words"))
            return res["audio"]
        audio_data = self._synthesize_api(text, provider.split(":", 1)[1], model, voice, speed)
        if use_cache:
            self._put_cache(key, audio_data)
        return audio_data

    def synthesize_timed(self, text: str, voice: Optional[str] = None) -> Dict[str, Any]:
        """{"audio": bytes, "words": [{word, start, end}] | None} for lip sync. Word times from the local Kokoro
        durations (cached beside the audio); other engines give none (callers estimate from the audio).
        SpeechError when it cannot speak."""
        settings, provider, voice_r, speed, text = self._ready(text, voice)
        if provider != "local":
            return {"audio": self.synthesize(text, voice=voice), "words": None}
        key = self._cache_key(text, provider, settings["tts_model"], voice_r, speed)
        words_path = self.cache_dir / f"{key}.words.json"
        audio = self._get_cached(key)
        if audio and words_path.exists():
            try:
                return {"audio": audio, "words": json.loads(words_path.read_text(encoding="utf-8")) or None}
            except (OSError, ValueError):
                pass
        res = self._kokoro.speak(text, voice_r, speed)
        self._put_cache(key, res["audio"], res.get("words"))
        return res

    def get_stats(self) -> Dict[str, Any]:
        """Never loads a model: every app start reads this."""
        settings = self._load_settings()
        provider = server_provider(settings["tts_provider"])
        tts_enabled = bool(settings.get("tts_enabled"))

        cache_files = list(self.cache_dir.glob("*.wav")) + list(self.cache_dir.glob("*.mp3"))
        cache_size = sum(f.stat().st_size for f in cache_files)

        why = self.unavailable_reason(settings)
        stats = {
            "enabled": tts_enabled,
            "available": tts_enabled,
            "ready": tts_enabled,
            "server": not why,
            "server_reason": why if tts_enabled and provider != SPEECH_PROVIDER_NONE else "",
            "provider": provider if tts_enabled else "disabled",
            "model": settings["tts_model"],
            "voice": resolve_voice(provider, settings["tts_voice"]),
            "speed": _safe_speed(settings.get("tts_speed", "1")),
            "max_chars": TTS_TEXT_MAX_CHARS,
            "cache_entries": len(cache_files),
            "cache_size_mb": round(cache_size / (1024 * 1024), 2),
        }
        if provider == "local":
            stats["model"] = "Kokoro-82M (int8, CPU)" + (" loaded" if self._kokoro.loaded() else "")
            stats["engine"] = "Kokoro-82M on this server"
            stats["voices"] = list(KOKORO_VOICES)
            stats["voice_note"] = voice_note(provider, settings["tts_voice"])
        elif provider.startswith("endpoint:"):
            stats["endpoint_id"] = provider.split(":", 1)[1]
            stats["engine"] = f"{settings['tts_model']} on a host you added"
        else:
            stats["model"] = "Device voices"
            stats["engine"] = ""
        return stats

    def stored_voice_note(self) -> str:
        """voice_note for the saved voice ("" = it speaks as saved)."""
        settings = self._load_settings()
        return voice_note(server_provider(settings["tts_provider"]), settings["tts_voice"])

    def speaks_on_device(self) -> bool:
        """TTS on and no server engine: the client speaks itself."""
        settings = self._load_settings()
        return bool(settings.get("tts_enabled")) and server_provider(settings.get("tts_provider")) == SPEECH_PROVIDER_NONE


_tts_service = None

def get_tts_service() -> TTSService:
    global _tts_service
    if _tts_service is None:
        _tts_service = TTSService()
    return _tts_service
