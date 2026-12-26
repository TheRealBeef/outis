"""per-user prefs access for tasks and the syncs built on them."""
from __future__ import annotations

from src.settings.routes.prefs import PREFS_LOCK


def load_prefs(owner: str) -> dict:
    from src.settings.routes.prefs import _load_for_user
    from src.data.owner_data import prefs_user
    return _load_for_user(prefs_user(owner)) or {}


def update_prefs(owner: str, fn) -> dict:
    """Load ``owner`` prefs, ``fn`` mutates, save. All prefs writes here (whole-file rewrite)."""
    from src.settings.routes.prefs import _load_for_user, _save_for_user
    from src.data.owner_data import prefs_user
    user = prefs_user(owner)
    with PREFS_LOCK:
        prefs = _load_for_user(user) or {}
        fn(prefs)
        _save_for_user(user, prefs)
        return prefs


def pref_owners(predicate, *, include_unsaved: bool = False) -> list[str]:
    """Owners whose prefs match ``predicate(name, prefs)``. Auth on: only users still in auth.json."""
    from src.settings.routes.prefs import _load, _load_for_user
    from core.owner_identity import auth_disabled
    if auth_disabled():
        prefs = _load_for_user(None) or {}
        return [""] if predicate("", prefs) else []
    users = (_load() or {}).get("_users")
    if not isinstance(users, dict):
        users = {}
    known = known_users()
    names = list(users)
    if include_unsaved and known:
        names += sorted(n for n in known if n not in users)
    out = []
    for name in names:
        prefs = users.get(name)
        if prefs is None:
            prefs = {}
        if (name and isinstance(prefs, dict) and (known is None or name in known)
                and predicate(name, prefs)):
            out.append(name)
    return out


def known_users() -> set[str] | None:
    """Account names; None without accounts (no filter)."""
    from core.owner_identity import auth_users
    return set(auth_users()) or None
