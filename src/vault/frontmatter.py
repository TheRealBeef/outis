"""YAML frontmatter split, a leaf module (no vault store import)."""
from __future__ import annotations

import re
from typing import Optional, Tuple

# ── closing fence: a line of only ``---`` (``----`` / ``--- x`` stay in the frontmatter) ───


def split_frontmatter(text: str) -> Tuple[Optional[str], str]:
    """(frontmatter text without --- fences, or None; body)."""
    if not text.startswith("---"):
        return None, text
    first_nl = text.find("\n")
    if first_nl < 0 or text[:first_nl].strip() != "---":
        return None, text
    m = re.search(r"^---\s*$", text[first_nl + 1:], re.MULTILINE)
    if not m:
        return None, text
    fm = text[first_nl + 1:first_nl + 1 + m.start()]
    body = text[first_nl + 1 + m.end():]
    if body.startswith("\r\n"):
        body = body[2:]
    elif body.startswith("\n"):
        body = body[1:]
    return fm.rstrip("\n"), body
