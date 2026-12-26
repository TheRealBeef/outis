"""Automation categories and tags."""
from __future__ import annotations

import json
import re
from typing import Any, List, Optional

from src.constants import AUTOMATION_CATEGORIES

DEFAULT_CATEGORY = "Custom"

ACTION_CATEGORY = {
    "housekeeping": "Housekeeping", "bulk_tidy": "Housekeeping", "chats_tidy": "Housekeeping",
    "memory_tidy": "Knowledge", "wiki_tidy": "Knowledge",
    "documents_tidy": "Knowledge", "entities_tidy": "Knowledge",
    "email_assistant": "Email", "learn_sender_signatures": "Email",
    "daily_brief": "Briefings",
    "consolidate_memory": "Knowledge", "test_skills": "Knowledge", "audit_skills": "Knowledge",
    "memory_extract": "Knowledge",
    "notebook_file_chats": "Knowledge", "notebook_file_email": "Knowledge", "notebook_file_research": "Knowledge",
    "vault_enrich": "Knowledge", "organise_tidy": "Knowledge",
    "organise_cards": "Knowledge", "organise_harvest": "Knowledge",
    "photo_read": "Knowledge", "second_pass": "Monitoring",
    "lookout_system_review": "Monitoring",
    "suggest_automations": "Housekeeping",
    "watch_feed": "Monitoring", "watch_page": "Monitoring", "watch_price": "Monitoring",
    "watch_release": "Monitoring",
    "ticktick_sync": "Sync", "email_starred_tasks": "Sync",
    "data_backup": "Backups",
    "system_status": "Monitoring",
    "file_inbox": "Housekeeping", "voice_memo_inbox": "Knowledge",
    "project_review": "Briefings",
}

STARTER_CATEGORY = {name.lower(): name for name in AUTOMATION_CATEGORIES}

MAX_TAGS = 8
MAX_TAG_CHARS = 24
_TAG_RE = re.compile(r"[^\w .+-]", re.UNICODE)


def default_category(automation_type: Optional[str], action: Optional[str]) -> str:
    """Category when none picked."""
    if (automation_type or "llm") == "action" and action:
        return ACTION_CATEGORY.get(action, DEFAULT_CATEGORY)
    return DEFAULT_CATEGORY


def clean_category(value: Any) -> Optional[str]:
    """Picked category -> canonical name; None = default. ValueError if unknown."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("category must be text")
    text = value.strip()
    if not text:
        return None
    for name in AUTOMATION_CATEGORIES:
        if name.lower() == text.lower():
            return name
    raise ValueError(f"Unknown category {text!r}; one of: {', '.join(AUTOMATION_CATEGORIES)}")


def clean_tags(value: Any) -> List[str]:
    """Tags (list or comma text) -> trimmed, deduped. ValueError if bad or too many."""
    if value is None:
        return []
    if isinstance(value, str):
        items = value.split(",")
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        raise ValueError("tags must be a list of short words")
    out: List[str] = []
    seen = set()
    for item in items:
        if not isinstance(item, str):
            raise ValueError("tags must be text")
        tag = " ".join(_TAG_RE.sub("", item.replace("#", " ")).split())[:MAX_TAG_CHARS].strip()
        if not tag or tag.lower() in seen:
            continue
        seen.add(tag.lower())
        out.append(tag)
    if len(out) > MAX_TAGS:
        raise ValueError(f"At most {MAX_TAGS} tags")
    return out


def tags_json(tags: List[str]) -> Optional[str]:
    return json.dumps(tags, ensure_ascii=False) if tags else None


def tags_of(automation: Any) -> List[str]:
    raw = getattr(automation, "tags", None)
    try:
        value = json.loads(raw) if isinstance(raw, str) and raw else (raw or [])
    except (TypeError, ValueError):
        return []
    return [str(t) for t in value if isinstance(t, str)] if isinstance(value, list) else []


def is_builtin(automation: Any) -> bool:
    try:
        from src.automations.scheduler import HOUSEKEEPING_DEFAULTS
    except Exception:
        return False
    from src.constants import RETIRED_BUILTIN_ACTIONS
    action = getattr(automation, "action", None) or ""
    return (getattr(automation, "automation_type", None) or "llm") == "action" and \
        (action in HOUSEKEEPING_DEFAULTS or action in RETIRED_BUILTIN_ACTIONS)


def category_of(automation: Any) -> str:
    """Built-ins: from seed; others: stored, else default."""
    automation_type = getattr(automation, "automation_type", None) or "llm"
    action = getattr(automation, "action", None)
    if is_builtin(automation):
        return default_category(automation_type, action)
    stored = getattr(automation, "category", None)
    if isinstance(stored, str) and stored in AUTOMATION_CATEGORIES:
        return stored
    return default_category(automation_type, action)
