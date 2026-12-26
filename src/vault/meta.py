"""Notebook page frontmatter schema."""
from __future__ import annotations

from typing import Any, Dict, List

FIELDS: Dict[str, str] = {
    "project": "pj-id of the project whose page this is (set by the app on the folder note of the project's wiki folder)",
    "summary": "one line saying what the page holds",
    "tags": "list of lower-case topic tags",
    "aliases": "other names the page is linked by",
    "entities": "entity names the page is about ([[Entities/...]] pages)",
    "related": "[[links]] to closely related pages",
    "status": "open | active | done | archived (or any short word)",
    "source": "user | agent | chat | web | share",
    "source_url": "where the content came from, when it came from the web",
    "sources": "list of {id, url, title}: the outside sources the page draws on",
    "created": "YYYY-MM-DD (or ISO time)",
    "updated": "YYYY-MM-DD (or ISO time)",
    "reviewed": "YYYY-MM-DD of the last full review",
    "review_every": "week | month | year | never",
    "review": "needs_more | in_review",
    "review_note": "short: what needs_more lacks",
    "todo": "list of short open to-dos (done ones removed)",
    "expects": "MOC only: list of what its area must contain",
}

ENRICHED = ("tags",)

# searchable date fields (first present wins)
DATE_FIELDS = ("updated", "created")

AGENT_SOURCES = ("agent", "chat")


def as_list(value: Any) -> List[str]:
    if value in (None, ""):
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [s.strip() for s in str(value).split(",") if s.strip()]


def missing(fm: Dict[str, Any]) -> List[str]:
    """Enrichable fields absent or empty."""
    return [k for k in ENRICHED if not as_list(fm.get(k)) and not str(fm.get(k) or "").strip()]


def schema_line() -> str:
    """Prompt text: frontmatter keys. A special page is known by where it lives, not by a key."""
    return "Frontmatter: " + ", ".join(FIELDS) + "."
