"""Free tags on chats and Library documents."""
from __future__ import annotations

import json
from typing import Any, List, Optional

from src.constants import ITEM_TAGS_MAX


def clean(values: Any) -> List[str]:
    """Clean, de-duplicated tags from list or comma/space string."""
    from src.organise.cards import clean_tag
    if isinstance(values, str):
        values = values.replace(",", " ").split()
    elif not isinstance(values, (list, tuple)):
        values = []
    out: List[str] = []
    for v in values:
        t = clean_tag(v) if isinstance(v, str) else ""
        if t and t not in out:
            out.append(t)
    return out[:ITEM_TAGS_MAX]


def load(raw: Any) -> List[str]:
    """Column tags ([] for NULL / bad JSON)."""
    try:
        value = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        return []
    return clean(value) if isinstance(value, list) else []


def query_tag(query: Any) -> str:
    """Clean tag a query names (``#`` optional, spaces -> ``-``); "" if none."""
    from src.organise.cards import clean_tag
    return clean_tag(query) if isinstance(query, str) else ""


def like_pattern(query: Any) -> Optional[str]:
    """LIKE pattern (escape ``\\``) for tag prefix; None = no tag search."""
    tag = query_tag(query)
    if not tag:
        return None
    from core.database import like_escape
    return '%"' + like_escape(tag) + "%"


def matching(query: Any, tags: Any) -> List[str]:
    """Tags the query names (prefix rule as ``like_pattern``)."""
    want = query_tag(query)
    if not want:
        return []
    got = clean(tags) if isinstance(tags, (list, tuple)) else load(tags)
    return [t for t in got if t.startswith(want)]


def dump(tags: Any) -> Optional[str]:
    """Column value (None for no tags)."""
    got = clean(tags)
    return json.dumps(got) if got else None
