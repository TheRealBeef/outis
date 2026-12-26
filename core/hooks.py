"""Feature callbacks core runs without importing src.

Features register at startup (src/app/core_hooks.py); core calls them by event name.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any, Callable, DefaultDict, List, Tuple

logger = logging.getLogger(__name__)

_HOOKS: DefaultDict[str, List[Callable[..., Any]]] = defaultdict(list)


def register(event: str, fn: Callable[..., Any]) -> None:
    """Add ``fn`` for ``event``; registering the same function again is a no-op."""
    if fn not in _HOOKS[event]:
        _HOOKS[event].append(fn)


def callbacks(event: str) -> Tuple[Callable[..., Any], ...]:
    return tuple(_HOOKS[event])


def run(event: str, *args: Any, **kwargs: Any) -> List[Any]:
    """Call each callback; a failing one is logged and skipped. Returns the results that worked."""
    results = []
    for fn in callbacks(event):
        try:
            results.append(fn(*args, **kwargs))
        except Exception as exc:
            logger.warning("%s hook %s failed: %s", event, getattr(fn, "__qualname__", fn), exc)
    return results
