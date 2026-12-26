"""one-line text for organise prompts and labels."""
from __future__ import annotations

from typing import Any

from core.text_clip import clip, one_line


def flat(text: Any, limit: int = 0) -> str:
    """Whitespace runs -> one space; over ``limit`` (0 = none) cut to ``limit`` chars ending in '~'."""
    return clip(text, limit, ellipsis="~", flat=True) if limit else one_line(text)
