"""One text clipper. Result never longer than the limit."""
from __future__ import annotations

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
