"""app-wide pause of new work ("Pause all" in Running; the image fallback's preset switch).

While any hold is set, no new agent turn, continuation (wakeup, goal, plan loop), chat queue item or
automation run starts; work already running finishes. A hold names its reason and who set it; a hold may
exempt chats (the chat whose turn needs the pause). The user's hold (``MANUAL``) survives a restart
(``APP_PAUSE_FILE``); other holds live in this process. Lifting the last hold runs the ``app_pause.lifted``
hook (held wakeups, queue items and due automations start).
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

MANUAL = "manual"

_LOCK = threading.Lock()
_HOLDS: Dict[str, Dict[str, Any]] = {}
_LOADED = False


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _file() -> str:
    from src.constants import APP_PAUSE_FILE
    return str(APP_PAUSE_FILE)


def _load() -> None:
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    try:
        with open(_file(), encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and data.get("reason") is not None:
            _HOLDS[MANUAL] = {"key": MANUAL, "reason": str(data.get("reason") or ""), "by": str(data.get("by") or ""),
                              "since": str(data.get("since") or _now()), "exempt": []}
    except (OSError, ValueError):
        pass


def _save() -> None:
    hold_ = _HOLDS.get(MANUAL)
    path = _file()
    try:
        if hold_ is None:
            if os.path.exists(path):
                os.remove(path)
            return
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({k: hold_[k] for k in ("reason", "by", "since")}, fh)
        os.replace(tmp, path)
    except OSError:
        logger.warning("app pause not saved", exc_info=True)


def _changed() -> None:
    from core import hooks
    try:
        hooks.run("status.changed", "", what="app_pause")
    except Exception:
        logger.debug("app pause ping failed", exc_info=True)


def hold(key: str, *, reason: str, by: str, exempt: Iterable[str] = ()) -> Dict[str, Any]:
    """Set (or replace) hold ``key``; returns the state."""
    with _LOCK:
        _load()
        _HOLDS[key] = {"key": key, "reason": " ".join(str(reason or "").split())[:200], "by": str(by or "")[:80],
                       "since": _HOLDS.get(key, {}).get("since") or _now(),
                       "exempt": sorted({str(s) for s in exempt if s})}
        if key == MANUAL:
            _save()
    logger.info("app pause: hold %s (%s, by %s)", key, reason, by)
    _changed()
    return state()


def release(key: str) -> bool:
    """Lift hold ``key``; True when it was set. The last one lifted runs ``app_pause.lifted``."""
    with _LOCK:
        _load()
        gone = _HOLDS.pop(key, None) is not None
        if gone and key == MANUAL:
            _save()
        lifted = gone and not _HOLDS
    if gone:
        logger.info("app pause: released %s", key)
        _changed()
    if lifted:
        from core import hooks
        try:
            hooks.run("app_pause.lifted")
        except Exception:
            logger.warning("app pause: held work not restarted", exc_info=True)
    return gone


def holds() -> List[Dict[str, Any]]:
    with _LOCK:
        _load()
        return [dict(h) for h in sorted(_HOLDS.values(), key=lambda h: h["since"])]


def paused() -> bool:
    return bool(holds())


def blocks(session_id: Optional[str] = None) -> str:
    """'' when new work may start (no hold, or every hold exempts ``session_id``), else why not."""
    for h in holds():
        if session_id and str(session_id) in h["exempt"]:
            continue
        return refusal(h)
    return ""


def refusal(h: Dict[str, Any]) -> str:
    who = f" by {h['by']}" if h.get("by") else ""
    why = f": {h['reason']}" if h.get("reason") else ""
    return f"Outis is paused{who}{why}. New work starts when it resumes (Running > Resume all)."


def state() -> Dict[str, Any]:
    hs = holds()
    first = hs[0] if hs else {}
    return {"paused": bool(hs), "reason": first.get("reason", ""), "by": first.get("by", ""),
            "since": first.get("since"), "manual": any(h["key"] == MANUAL for h in hs),
            "holds": [{k: h[k] for k in ("key", "reason", "by", "since")} for h in hs]}

