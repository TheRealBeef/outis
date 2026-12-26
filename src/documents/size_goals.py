"""Text size goals, not limits."""
from __future__ import annotations

from typing import Any, Mapping, Optional

from src.constants import SIZE_GOAL_REASON_KEY


def over(size: int, goal: int) -> bool:
    try:
        return int(goal) > 0 and int(size) > int(goal)
    except (TypeError, ValueError):
        return False


def note(size: int, goal: int) -> str:
    """One-line note for agent write over goal ("" when not)."""
    if not over(size, goal):
        return ""
    return f"Note: over the size goal ({int(size)} > {int(goal)}); split it if that reads better."


def reason_of(frontmatter: Optional[Mapping[str, Any]]) -> str:
    """Written reason shipped file may pass goal ("" = none)."""
    if not frontmatter:
        return ""
    value = frontmatter.get(SIZE_GOAL_REASON_KEY)
    return " ".join(str(value).split()) if value not in (None, "", False) else ""


def reason_in_markdown(markdown: Optional[str]) -> str:
    """``reason_of`` for whole Markdown file (parses frontmatter)."""
    if not markdown or not markdown.startswith("---"):
        return ""
    try:
        from src.vault import store as vs
        fm_text, _ = vs.split_frontmatter(markdown)
        return reason_of(vs.parse_frontmatter(fm_text))
    except Exception:
        return ""
