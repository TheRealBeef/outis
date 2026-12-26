"""app's own skill folder (``outis``)."""
from __future__ import annotations

from typing import Any

APP_CATEGORIES = frozenset({"outis"})


def display_category(category: Any, *, builtin: bool) -> str:
    """Category model sees."""
    cat = str(category or "general")
    if cat.casefold() in APP_CATEGORIES:
        return "app" if builtin else "general"
    return cat


def is_app_category(category: Any) -> bool:
    """App's own skill folder: built-ins only."""
    return str(category or "").strip().strip("/").casefold() in APP_CATEGORIES


__all__ = ["APP_CATEGORIES", "display_category", "is_app_category"]
