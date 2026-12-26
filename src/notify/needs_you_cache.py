"""per-owner cache of the Needs-you roll-up (``needs_you.collect``) for ``GET /api/needs-you``.

A busy backlog makes ``collect`` slow (every source, seen marks); every open window polls it after each ping. Kept
``NEEDS_YOU_CACHE_SECONDS``; dropped at once by any live ping of that owner (owner "" = everyone) outside
``NEEDS_YOU_CACHE_KEEP_AREAS`` and by the route's own writes (Decide later, Bring back, Dismiss). The win: the
windows, tabs and phone that all refetch after one ping share one computation. One computation per owner
at a time: concurrent polls wait for it instead of filling the thread pool (``/api/status`` keeps its threads).
``etag`` = hash of the roll-up without ``as_of``: an unchanged roll-up answers 304.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

from src import constants as C

_LOCK = threading.Lock()
_OWNER_LOCKS: Dict[str, threading.Lock] = {}
_CACHE: Dict[str, Tuple[float, Any, Dict[str, Any], str]] = {}
_GEN: Dict[str, int] = {}
_ALL = [0]


def _key(owner: Any) -> str:
    return str(owner or "")


def _gen(owner: str) -> Tuple[int, int]:
    return _GEN.get(owner, 0), _ALL[0]


def invalidate(owner: Optional[Any] = None) -> None:
    """Drop ``owner``'s roll-up; None or "" = every owner's."""
    with _LOCK:
        if not owner:
            _ALL[0] += 1
            _CACHE.clear()
        else:
            o = _key(owner)
            _GEN[o] = _GEN.get(o, 0) + 1
            _CACHE.pop(o, None)


def on_ping(owner: str, area: str, _ids, whats) -> None:
    """Live ping listener (registered by ``src/app/core_hooks.register_core_hooks``)."""
    if area in C.NEEDS_YOU_CACHE_KEEP_AREAS or (whats and set(whats) <= {C.LIVE_BOOKKEEPING_WHAT}):
        return
    keep = C.NEEDS_YOU_CACHE_KEEP_WHATS.get(area)
    if keep and whats and set(whats) <= keep:
        return
    invalidate(owner or None)


def etag_of(result: Dict[str, Any]) -> str:
    body = {k: v for k, v in result.items() if k != "as_of"}
    digest = hashlib.sha1(json.dumps(body, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:20]
    return f'W/"{digest}"'


def get(owner: Any, compute: Callable[[str], Dict[str, Any]]) -> Tuple[Dict[str, Any], str]:
    """``(roll-up, etag)``; fresh cache entry or one ``compute(owner)`` (others for that owner wait on it)."""
    o = _key(owner)
    with _LOCK:
        lock = _OWNER_LOCKS.setdefault(o, threading.Lock())
    with lock:
        with _LOCK:
            hit = _CACHE.get(o)
            gen = _gen(o)
            if hit is not None and time.monotonic() - hit[0] < C.NEEDS_YOU_CACHE_SECONDS and hit[1] == gen:
                return hit[2], hit[3]
        result = compute(o)
        tag = etag_of(result)
        with _LOCK:
            if _gen(o) == gen:
                _CACHE[o] = (time.monotonic(), gen, result, tag)
        return result, tag
