"""Local hosts' prompt-cache reuse per (endpoint, model, workload). Diagnostic only.

Streamed and plain calls both record. Reads llama.cpp-style response ``timings`` (llama.cpp, NInfer):
``cache_n`` reused, ``prompt_n`` processed; never changes a request.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict, deque
from typing import Any, Deque, Dict, List, Optional, Tuple

from src.constants import (
    PROMPT_CACHE_REPROCESS_MAX_SHARE, PROMPT_CACHE_REPROCESS_MIN_TOKENS, PROMPT_CACHE_STATS_LAST,
    PROMPT_CACHE_STATS_SESSIONS,
)

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_STATS: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
_SESSIONS: "OrderedDict[str, int]" = OrderedDict()


def _count(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return int(value)


def reprocessed(cache_n: int, prompt_n: int, *, follow_up: bool) -> bool:
    """Later turn of a session that re-read a big prompt with ~nothing reused."""
    total = cache_n + prompt_n
    return (follow_up and prompt_n >= PROMPT_CACHE_REPROCESS_MIN_TOKENS
            and cache_n <= total * PROMPT_CACHE_REPROCESS_MAX_SHARE)


def record(endpoint: str, model: str, workload: str, session: Optional[str],
           timings: Any) -> Optional[Dict[str, Any]]:
    """One response's ``timings`` -> stored sample (None without ``cache_n`` / ``prompt_n``)."""
    if not isinstance(timings, dict):
        return None
    cache_n, prompt_n = _count(timings.get("cache_n")), _count(timings.get("prompt_n"))
    if cache_n is None or prompt_n is None:
        return None
    key = (str(endpoint or ""), str(model or ""), str(workload or "foreground"))
    with _LOCK:
        follow_up = False
        if session:
            seen = _SESSIONS.pop(session, 0)
            follow_up = seen > 0
            _SESSIONS[session] = seen + 1
            while len(_SESSIONS) > PROMPT_CACHE_STATS_SESSIONS:
                _SESSIONS.popitem(last=False)
        sample = {"cache_n": cache_n, "prompt_n": prompt_n, "at": time.time(),
                  "reprocessed": reprocessed(cache_n, prompt_n, follow_up=follow_up)}
        row = _STATS.setdefault(key, {"requests": 0, "reprocessed": 0,
                                      "last": deque(maxlen=PROMPT_CACHE_STATS_LAST)})
        row["requests"] += 1
        row["reprocessed"] += int(sample["reprocessed"])
        row["last"].append(sample)
    total = cache_n + prompt_n
    logger.debug("[prompt-cache] %s %s %s cache_n=%s prompt_n=%s (%.0f%% reused)%s", key[0], key[1], key[2],
                 cache_n, prompt_n, 100.0 * cache_n / total if total else 0.0,
                 " REPROCESSED" if sample["reprocessed"] else "")
    if sample["reprocessed"]:
        logger.info("[prompt-cache] %s %s re-processed %s prompt tokens on a later turn (cache_n=%s)",
                    key[0], key[1], prompt_n, cache_n)
    return sample


def snapshot() -> List[Dict[str, Any]]:
    """Per (endpoint, model, workload): hit ratio over last N, re-processed count, last sample."""
    with _LOCK:
        rows = [(k, v["requests"], v["reprocessed"], list(v["last"])) for k, v in _STATS.items()]
    out = []
    for (endpoint, model, workload), requests, repro, last in sorted(rows):
        reused = sum(s["cache_n"] for s in last)
        total = reused + sum(s["prompt_n"] for s in last)
        out.append({
            "endpoint": endpoint, "model": model, "workload": workload, "requests": requests,
            "window": len(last), "hit_ratio": round(reused / total, 3) if total else None,
            "reprocessed": repro, "reprocessed_recent": sum(1 for s in last if s["reprocessed"]),
            "last": dict(last[-1]) if last else None,
        })
    return out


def reset() -> None:
    """Tests."""
    with _LOCK:
        _STATS.clear()
        _SESSIONS.clear()
