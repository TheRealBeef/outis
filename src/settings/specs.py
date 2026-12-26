"""Settings replacing old env switches."""
from __future__ import annotations

import re
from typing import Any

from src.constants import (
    FIRST_TOKEN_TIMEOUT_MAX_SECONDS,
    STT_MEDIA_MODELS,
    TTS_CACHE_MAX_MB_LIMIT,
    VISUAL_EVIDENCE_MAX,
)

CHOICES: dict[str, tuple] = {
    "stt_media_model": STT_MEDIA_MODELS,
}
NUMBERS: dict[str, tuple] = {
    "vision_evidence_images": (1, VISUAL_EVIDENCE_MAX, int),
    "vision_evidence_frames": (1, VISUAL_EVIDENCE_MAX, int),
    "skill_semantic_threshold": (0.0, 1.0, float),
    "knowledge_word_only_floor": (0.0, 1.0, float),
    "first_token_timeout_seconds": (0.0, float(FIRST_TOKEN_TIMEOUT_MAX_SECONDS), float),
    "tts_cache_max_mb": (0, TTS_CACHE_MAX_MB_LIMIT, int),
}
BOOLS = frozenset({"skill_semantic_retrieval"})
MODEL_IDS = frozenset({"image_grounding_model", "image_mask_model"})

KEYS = frozenset(CHOICES) | frozenset(NUMBERS) | BOOLS | MODEL_IDS

_MODEL_ID_RE = re.compile(r"[A-Za-z0-9][\w.-]{0,95}(?:/[A-Za-z0-9][\w.-]{0,95})?")


def _label(key: str) -> str:
    try:
        from src.settings.sections import label_of
        return label_of(key)
    except Exception:
        return key


def clean(key: str, value: Any) -> Any:
    """Value to store for ``key``; ValueError with user message."""
    label = _label(key)
    if key in CHOICES:
        allowed = CHOICES[key]
        if not isinstance(value, str) or value not in allowed:
            shown = ", ".join(a or '"" (auto)' for a in allowed)
            raise ValueError(f"{label} must be one of {shown} ({key})")
        return value
    if key in NUMBERS:
        lo, hi, kind = NUMBERS[key]
        what = ("a whole number" if kind is int else "a number") + f" from {lo:g} to {hi:g}"
        if isinstance(value, bool):
            raise ValueError(f"{label} must be {what} ({key})")
        try:
            number = kind(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"{label} must be {what} ({key})")
        if kind is int and isinstance(value, float) and value != number:
            raise ValueError(f"{label} must be {what} ({key})")
        if not lo <= number <= hi:
            raise ValueError(f"{label} must be {what} ({key})")
        return number
    if key in BOOLS:
        if not isinstance(value, bool):
            raise ValueError(f"{label} must be true or false ({key})")
        return value
    if key in MODEL_IDS:
        text = str(value or "").strip() if isinstance(value, str) else None
        if not text or not _MODEL_ID_RE.fullmatch(text) or ".." in text:
            raise ValueError(f"{label} must be a Hugging Face model id like org/model ({key})")
        return text
    raise KeyError(key)


def read(key: str) -> Any:
    """Saved value of ``key``, or default when missing / unusable."""
    from src.settings.store import DEFAULT_SETTINGS, get_setting
    default = DEFAULT_SETTINGS[key]
    try:
        return clean(key, get_setting(key, default))
    except (ValueError, TypeError):
        return default
