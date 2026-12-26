"""per-user speech engine choice (``/api/prefs/speech``); devices may override locally."""
from __future__ import annotations

from typing import Any

from src.constants import SPEECH_ENGINES, SPEECH_MIC_MODES, SPEECH_STT_MODEL_PACKS

DEFAULT_PREF = {"stt_engine": "auto", "tts_engine": "auto", "stt_device_model": "", "mic_mode": "toggle",
                "tts_device_voice": ""}


def clean_pref(value: Any) -> dict | None:
    """Known keys only; null resets."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("speech must be an object")
    out = {}
    for key, raw in value.items():
        if key not in DEFAULT_PREF:
            raise ValueError(f"Unknown speech preference: {key}")
        if key in ("stt_engine", "tts_engine"):
            if raw not in SPEECH_ENGINES:
                raise ValueError(f"{key} must be one of: {', '.join(SPEECH_ENGINES)}")
        elif key == "mic_mode":
            if raw not in SPEECH_MIC_MODES:
                raise ValueError(f"mic_mode must be one of: {', '.join(SPEECH_MIC_MODES)}")
        elif key == "stt_device_model":
            if raw not in ("", *SPEECH_STT_MODEL_PACKS):
                raise ValueError("stt_device_model must be a speech model id or empty")
        elif not isinstance(raw, str) or len(raw) > 200:
            raise ValueError(f"{key} must be text")
        out[key] = raw
    return out
