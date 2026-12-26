"""Desktop presence; focused desktop browser window, in memory."""
from __future__ import annotations

import hashlib
import threading
import time
from typing import Dict, Optional, Tuple

from src.constants import DESKTOP_PRESENCE_MAX_WINDOWS, DESKTOP_PRESENCE_TTL_SECONDS

_LOCK = threading.Lock()
_WINDOWS: Dict[str, Dict[str, Tuple[bool, float]]] = {}


def window_key(session_token: str, tab: object = "") -> str:
    """Window key; never raw session token."""
    digest = hashlib.sha256(str(session_token or "").encode("utf-8")).hexdigest()[:24]
    tab_id = "".join(ch for ch in str(tab or "")[:64] if ch.isalnum() or ch in "-_")
    return f"{digest}:{tab_id}"


def report(owner: str, key: str, focused: bool, *, now: Optional[float] = None) -> None:
    """Record one window; drop stale / surplus."""
    if not owner or not key:
        return
    t = time.monotonic() if now is None else float(now)
    with _LOCK:
        windows = _WINDOWS.setdefault(owner, {})
        windows.pop(key, None)
        windows[key] = (bool(focused), t)
        for k in [k for k, (_f, seen) in windows.items() if t - seen >= DESKTOP_PRESENCE_TTL_SECONDS]:
            windows.pop(k, None)
        while len(windows) > DESKTOP_PRESENCE_MAX_WINDOWS:
            windows.pop(next(iter(windows)))


def is_present(owner: Optional[str], *, now: Optional[float] = None) -> bool:
    """True while any window focused within ``DESKTOP_PRESENCE_TTL_SECONDS``."""
    if not owner:
        return False
    t = time.monotonic() if now is None else float(now)
    with _LOCK:
        windows = list((_WINDOWS.get(owner) or {}).values())
    return any(focused and t - seen < DESKTOP_PRESENCE_TTL_SECONDS for focused, seen in windows)


def note_heartbeat(request, body: object, auth_manager) -> bool:
    """Record heartbeat focus for desktop browser only. True when recorded."""
    if not isinstance(body, dict) or "focused" not in body:
        return False
    state = getattr(request, "state", None)
    if getattr(state, "auth_kind", None) or getattr(state, "api_token", False) or getattr(state, "device_id", None):
        return False
    from src.app.routes.auth import session_token
    token = session_token(request)
    if not token or auth_manager is None:
        return False
    try:
        owner = auth_manager.get_username_for_token(token)
        if not owner or owner != getattr(state, "current_user", None):
            return False
        if auth_manager.session_device_id(token):
            return False
    except Exception:
        return False
    focused = body.get("focused") is True and body.get("visible") is not False
    report(owner, window_key(token, body.get("tab")), focused)
    return True


def clear() -> None:
    with _LOCK:
        _WINDOWS.clear()
