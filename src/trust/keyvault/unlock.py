"""re-auth before a Vault value is shown (sign-in on).

Reveal / copy needs the account password once per browser session or paired phone, then a few
minutes (`KEYVAULT_UNLOCK_SECONDS`). Wrong passwords lock unlocking for a while; reveals per
session are rate limited. The phone app also asks for its screen lock first. In-process only:
a restart locks again.
"""
from __future__ import annotations

import hashlib
import threading
import time
from typing import Any, Dict, List, Optional

from src import constants as C

_LOCK = threading.Lock()
_UNLOCKED: Dict[str, float] = {}
_FAILS: Dict[str, List[float]] = {}
_LOCKED: Dict[str, float] = {}
_REVEALS: Dict[str, List[float]] = {}


class UnlockError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _session_key(request: Any, owner: str = "") -> str:
    """Hash of owner + browser session (``request.state.session_key``, auth middleware) or paired device."""
    state = getattr(request, "state", None)
    token = str(getattr(state, "session_key", "") or "")
    if not token and device_request(request) and getattr(state, "device_id", None):
        token = f"device:{state.device_id}"
    if not token:
        return ""
    return hashlib.sha256(f"outis-vault-unlock:{owner}\0{token}".encode("utf-8")).hexdigest()


def device_request(request: Any) -> bool:
    try:
        from core.device_sessions import AUTH_KIND
        return getattr(request.state, "auth_kind", None) == AUTH_KIND
    except Exception:
        return False


def required(request: Any, owner: str) -> bool:
    """Signed in (browser or phone app): yes. Sign-in off: no (reveal refused there anyway)."""
    return bool(owner)


def unlocked_until(request: Any, owner: str) -> float:
    if not required(request, owner):
        return float("inf")
    key = _session_key(request, owner)
    now = time.time()
    with _LOCK:
        until = _UNLOCKED.get(key, 0.0) if key else 0.0
        if until and until < now:
            _UNLOCKED.pop(key, None)
            until = 0.0
    return until


def locked_until(owner: str) -> float:
    with _LOCK:
        until = _LOCKED.get(owner, 0.0)
    return until if until > time.time() else 0.0


def status(request: Any, owner: str) -> Dict[str, Any]:
    until = unlocked_until(request, owner)
    now = time.time()
    return {"required": required(request, owner),
            "unlocked": until > now,
            "seconds_left": None if until == float("inf") else max(0, int(until - now)),
            "locked_seconds": max(0, int(locked_until(owner) - now)) if locked_until(owner) else 0}


def unlock(request: Any, owner: str, password: Any) -> Dict[str, Any]:
    """Check the account password; opens this session for `KEYVAULT_UNLOCK_SECONDS`."""
    if not required(request, owner):
        return status(request, owner)
    now = time.time()
    if locked_until(owner):
        raise UnlockError(429, f"Too many wrong passwords; try again in "
                               f"{max(1, int(locked_until(owner) - now) // 60 + 1)} min.")
    key = _session_key(request, owner)
    if not key:
        raise UnlockError(403, "Unlocking needs a signed-in browser session or paired phone.")
    auth = getattr(getattr(request, "app", None), "state", None)
    auth = getattr(auth, "auth_manager", None)
    ok = False
    try:
        ok = bool(auth is not None and isinstance(password, str) and password
                  and auth.verify_password(owner, password))
    except Exception:
        ok = False
    from src.trust.keyvault import store as keyvault
    if not ok:
        with _LOCK:
            fails = [t for t in _FAILS.get(owner, []) if t > now - C.KEYVAULT_UNLOCK_LOCKOUT_SECONDS] + [now]
            _FAILS[owner] = fails
            locked = len(fails) >= C.KEYVAULT_UNLOCK_MAX_FAILS
            if locked:
                _LOCKED[owner] = now + C.KEYVAULT_UNLOCK_LOCKOUT_SECONDS
                _FAILS.pop(owner, None)
        keyvault.note_audit(owner, "unlock_failed", "", by="user", detail="locked" if locked else None)
        _notify(owner, "Keys: wrong password" + ("; unlocking locked" if locked else ""),
                ("Someone signed in as you typed a wrong password to unlock Keys"
                 + (f" {C.KEYVAULT_UNLOCK_MAX_FAILS} times; unlocking is locked for "
                    f"{C.KEYVAULT_UNLOCK_LOCKOUT_SECONDS // 60} min." if locked else ".")))
        raise UnlockError(429 if locked else 403, "Wrong password." if not locked else
                          "Too many wrong passwords; unlocking is locked for a while.")
    with _LOCK:
        _FAILS.pop(owner, None)
        _UNLOCKED[key] = now + C.KEYVAULT_UNLOCK_SECONDS
        for k in [k for k, v in _UNLOCKED.items() if v < now]:
            _UNLOCKED.pop(k, None)
    keyvault.note_audit(owner, "unlock", "", by="user")
    return status(request, owner)


def lock(request: Any, owner: str = "") -> None:
    key = _session_key(request, owner)
    with _LOCK:
        _UNLOCKED.pop(key, None)


def require_unlocked(request: Any, owner: str) -> None:
    if unlocked_until(request, owner) <= time.time():
        raise UnlockError(428, "Unlock Keys with your password first.")


def count_reveal(request: Any, owner: str, what: str) -> None:
    """Rate limit (per signed-in session; a new one needs the password) + notification per shown value.
    Raises ``UnlockError`` (429) over the limit."""
    now = time.time()
    window = C.KEYVAULT_REVEAL_WINDOW_SECONDS
    key = f"{owner}\0{_session_key(request, owner)}"
    with _LOCK:
        times = [t for t in _REVEALS.get(key, []) if t > now - window]
        over = len(times) >= C.KEYVAULT_REVEALS_PER_WINDOW
        if not over:
            times.append(now)
        _REVEALS[key] = times
    if over:
        _notify(owner, "Keys: reveal limit reached",
                f"More than {C.KEYVAULT_REVEALS_PER_WINDOW} values were asked for within {window // 60} min; "
                "Keys refuses more for now.")
        raise UnlockError(429, f"At most {C.KEYVAULT_REVEALS_PER_WINDOW} values per {window // 60} min; "
                               "try again later.")
    _notify(owner, f"Keys: {what} revealed", f"The value of {what} was shown in the app.")


def _notify(owner: str, title: str, body: str) -> None:
    try:
        from src.notify.notifications import spawn
        spawn("vault", title, body, owner=owner or None)
    except Exception:
        pass


def reset() -> None:
    """Tests."""
    with _LOCK:
        _UNLOCKED.clear()
        _FAILS.clear()
        _LOCKED.clear()
        _REVEALS.clear()
