"""Client spec (GET /api/app/spec): server tables the web and the phone app read instead of copying.

Static per build: one canonical JSON body and its ETag, built once.
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from typing import Any

APP_SPEC_VERSION = 1


def build() -> dict[str, Any]:
    """The spec dict (plain JSON types)."""
    from src import constants as C
    from src.documents.upload_limits import DEFAULT_CHAT_UPLOAD_MAX_BYTES
    channels = [{"id": cid, "label": label, "description": desc, "important": important}
                for cid, label, desc, important in C.APP_NOTIFY_CHANNELS]
    sources = [{"key": key, "label": label, "channel": C.NOTIFY_SOURCE_CHANNELS[key],
                "security": key in C.NOTIFY_SECURITY_SOURCES}
               for key, label in C.NOTIFY_SOURCES.items()]
    tags = [{"tag": t, "label": label} for t, label in C.EMAIL_VISIBLE_TAGS]
    filters = ([{"value": v, "label": label} for v, label in C.EMAIL_LIST_FILTERS]
               + [{"value": f"tag:{t['tag']}", "label": t["label"]} for t in tags]
               + [{"value": C.EMAIL_SPAM_FILTER[0], "label": C.EMAIL_SPAM_FILTER[1]}])
    return {
        "version": APP_SPEC_VERSION,
        "notify": {"channels": channels, "sources": sources},
        "needs_you": {
            "open": {kind: {"feature": feature, "arg": arg, "needed": needed}
                     for kind, (feature, arg, needed) in C.NEEDS_YOU_APP_OPEN.items()},
            "targets": dict(C.NEEDS_YOU_APP_TARGETS),
        },
        "wiki": {"tool_folders": list(C.VAULT_TOOL_FOLDERS)},
        "email": {"presets": [json.loads(json.dumps(p)) for p in C.EMAIL_PROVIDER_PRESETS],
                  "tags": tags, "filters": filters, "print_max": C.MAIL_PRINT_MAX_MESSAGES},
        "leads": {"caps": {"hours": C.LEAD_MAX_HOURS_CAP, "turns": C.LEAD_MAX_TURNS_CAP, "chats": C.LEAD_MAX_CHATS_CAP},
                  "state_words": dict(C.LEAD_STATE_WORDS)},
        "events": {"heartbeat_seconds": C.EVENTS_HEARTBEAT_SECONDS},
        "personas": {
            "caps": {"name": C.PERSONA_NAME_MAX, "intro": C.PERSONA_INTRO_MAX,
                     "instructions": C.PERSONA_INSTRUCTIONS_MAX, "skills": C.PERSONA_SKILLS_MAX,
                     "greeting": C.PERSONA_GREETING_MAX, "avoid": C.PERSONA_AVOID_MAX,
                     "working_style": C.PERSONA_WORKING_STYLE_MAX, "use_when": C.PERSONA_USE_WHEN_MAX,
                     "use_when_examples": C.PERSONA_USE_WHEN_EXAMPLES_MAX,
                     "use_when_example_chars": C.PERSONA_USE_WHEN_EXAMPLE_CHARS,
                     "hand_back": C.PERSONA_HAND_BACK_MAX, "tidy_lens": C.PERSONA_TIDY_LENS_MAX,
                     "review_lens": C.PERSONA_REVIEW_LENS_MAX},
            "icons": list(C.PERSONA_ICONS),
            "perspectives_max": C.ORGANISE_MAX_PERSPECTIVES,
        },
        "research": {"status_labels": dict(C.RESEARCH_STATUS_LABELS), "phase_labels": dict(C.RESEARCH_PHASE_LABELS),
                     "filters": [{"value": v, "label": label} for v, label in C.RESEARCH_HUB_FILTERS]},
        "approvals": {"answers": dict(C.APPROVAL_ANSWER_LABELS)},
        "uploads": {"chat_max_bytes": DEFAULT_CHAT_UPLOAD_MAX_BYTES,
                    "share_max_file_bytes": C.SHARE_MAX_FILE_BYTES,
                    "share_max_total_bytes": C.SHARE_MAX_TOTAL_BYTES,
                    "share_types": list(C.SHARE_ACCEPT_TYPES)},
        "documents": {"pdf_margin_mm": {"min": C.DOC_PDF_MARGIN_MM_RANGE[0], "max": C.DOC_PDF_MARGIN_MM_RANGE[1],
                                        "default": C.DOC_PDF_MARGIN_MM_DEFAULT},
                      "pdf_page_sizes": list(C.DOC_PDF_PAGE_SIZES)},
        "status": {"kinds": list(C.STATUS_KINDS), "states": list(C.STATUS_STATES),
                   "live_states": list(C.STATUS_LIVE_STATES), "labels": dict(C.STATUS_LABELS),
                   "actions": dict(C.STATUS_ACTIONS), "sources": list(C.STATUS_SOURCES),
                   "model_mark": C.STATUS_MODEL_MARK, "ping_area": C.STATUS_PING_AREA,
                   "backstop_seconds": C.STATUS_BACKSTOP_SECONDS},
        "inbox": {"decide_later_seconds": C.DECIDE_LATER_SECONDS, "decide_later_label": C.DECIDE_LATER_LABEL,
                  "seen_lists": list(C.SEEN_LISTS), "stale_code": C.DECISION_STALE_CODE,
                  "stale_text": C.DECISION_STALE_TEXT, "sources": list(C.NEEDS_YOU_DECISION_SOURCES)},
        "entities": {"relation_labels": {t: {"out": a, "in": b} for t, (a, b) in C.ENTITY_RELATION_LABELS.items()}},
    }


@lru_cache(maxsize=1)
def body_and_etag() -> tuple[bytes, str]:
    """Canonical JSON body and its strong ETag."""
    body = json.dumps(build(), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return body, '"' + hashlib.sha256(body).hexdigest()[:32] + '"'


def etag_matches(if_none_match: str | None, etag: str) -> bool:
    """If-None-Match holds ``etag`` (or ``*``); weak tags compare equal."""
    if not if_none_match:
        return False
    tags = [t.strip() for t in if_none_match.split(",")]
    return "*" in tags or any(t.removeprefix("W/") == etag for t in tags)
