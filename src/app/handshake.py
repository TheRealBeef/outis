"""``GET /api/version`` features list.

Auth-exempt: area names only, no settings / env values.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

BUILT_IN_FEATURES = (
    "chat", "tasks", "calendar", "notes", "documents", "email", "research", "gallery",
    "memory", "skills", "entities", "projects", "automations", "device_sessions",
    "resume_after", "sessions_running", "delta_type", "thinking_split",
    "notifications_feed", "web_push", "share_api", "web_session", "tts_device", "speech_engines",
    "events_stream", "app_channel", "approval_decide", "chat_reply",
    "app_presence", "notify_summary",
)


def server_features() -> list[str]:
    features = list(BUILT_IN_FEATURES)
    try:
        from src.settings.store import load_settings
        settings = load_settings()
        if settings.get("tts_enabled"):
            features.append("tts")
        if settings.get("stt_enabled"):
            features.append("stt")
    except Exception:
        logger.debug("features: settings unavailable", exc_info=True)
    return features
