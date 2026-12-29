"""One text clipper. Result never longer than the limit."""
from __future__ import annotations

import re
from typing import Any

ELLIPSIS = "…"


def one_line(text: Any) -> str:
    """Whitespace runs (newlines too) collapsed to one space; None -> ""."""
    return " ".join(str(text if text is not None else "").split())


def clip(text: Any, n: int, *, ellipsis: str = ELLIPSIS, word: bool = False, flat: bool = False) -> str:
    """``text`` within ``n`` chars; a cut ends with ``ellipsis`` (counted in ``n``).

    word: cut on a word boundary when one sits in the back half. flat: one_line first.
    n <= 0 -> "". No room for the marker -> the marker alone, trimmed to ``n``.
    """
    value = one_line(text) if flat else str(text if text is not None else "")
    n = int(n or 0)
    if n <= 0:
        return ""
    if len(value) <= n:
        return value
    keep = n - len(ellipsis)
    if keep <= 0:
        return ellipsis[:n]
    cut = value[:keep]
    if word:
        if " " in cut[keep // 2:]:
            cut = cut[:cut.rfind(" ")]
        cut = cut.rstrip(" ,;:-")
    return cut.rstrip() + ellipsis


_HEADING = re.compile(r"^[ \t]*#{1,6}[ \t]+(.+?)[ \t#]*$", re.M)


def lead_text(markdown: Any, n: int) -> str:
    """What a report says first, on one line: its first section with text, no headings."""
    parts = _HEADING.split(str(markdown or ""))
    return clip(next((p for p in parts[0::2] if p.strip()), ""), n, flat=True)


def flat_report(markdown: Any, n: int) -> str:
    """A report on one line; headings as "Findings:"."""
    return clip(_HEADING.sub(r"\1:", str(markdown or "")), n, flat=True)
