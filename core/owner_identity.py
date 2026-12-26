"""Owner identity constants + helpers."""

from __future__ import annotations

import copy
import json
import os
import threading
from typing import Optional


DEFAULT_LOCAL_OWNER = "__odysseus_local__"
DEFAULT_LOCAL_OWNER_LABEL = "Local"
INTERNAL_TOOL_USER = "internal-tool"

REQUEST_SENTINEL_OWNERS = frozenset({INTERNAL_TOOL_USER, "api", "demo", "system"})
RESERVED_AUTH_USERNAMES = REQUEST_SENTINEL_OWNERS | {DEFAULT_LOCAL_OWNER}


def auth_disabled() -> bool:
    """True only when auth explicitly disabled."""
    return os.getenv("AUTH_ENABLED", "true").strip().lower() == "false"


_AUTH_USERS: dict = {"key": None, "users": {}}
_AUTH_USERS_LOCK = threading.Lock()
SFT_FIXTURE_PREFIX = "sft_"


def auth_users() -> dict:
    """``users`` map of the auth file (copy), re-read when the file changes. ``{}`` when missing / unreadable /
    malformed. The one reader of the auth file outside core/auth."""
    from src import constants
    path = constants.AUTH_FILE
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        return {}
    with _AUTH_USERS_LOCK:
        if _AUTH_USERS["key"] == key:
            return copy.deepcopy(_AUTH_USERS["users"])
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        users = data.get("users") if isinstance(data, dict) else None
        users = {str(k): (v if isinstance(v, dict) else {}) for k, v in users.items()} \
            if isinstance(users, dict) else {}
    except (OSError, ValueError):
        users = {}
    with _AUTH_USERS_LOCK:
        _AUTH_USERS.update(key=key, users=users)
    return copy.deepcopy(users)


def _real_names(users: dict, include_fixtures: bool) -> list:
    reserved = {n.casefold() for n in RESERVED_AUTH_USERNAMES}
    return [n for n in users if n.strip() and n.strip().casefold() not in reserved
            and (include_fixtures or not n.strip().casefold().startswith(SFT_FIXTURE_PREFIX))]


def account_names(*, include_fixtures: bool = False) -> list:
    """Real account names in auth-file order; reserved names (and SFT fixture users) left out."""
    return _real_names(auth_users(), include_fixtures)


def first_admin() -> Optional[str]:
    """First admin account, else first account; None without accounts. Owner of ownerless data."""
    users = auth_users()
    names = _real_names(users, False)
    return next((n for n in names if users[n].get("is_admin") is True), names[0] if names else None)


def multi_user() -> bool:
    """Auth on, 2+ accounts (shared folders hold several people's files)."""
    if auth_disabled():
        return False
    return len(auth_users()) > 1


def normalize_owner(owner: str | None) -> Optional[str]:
    """Normalize owner-like value; no fallback identity."""
    value = str(owner or "").strip()
    return value or None


def owner_key(owner: str | None) -> Optional[str]:
    normalized = normalize_owner(owner)
    return normalized.lower() if normalized else None


def is_request_sentinel_owner(owner: str | None) -> bool:
    return owner_key(owner) in REQUEST_SENTINEL_OWNERS


def effective_storage_owner(owner: str | None, *, auth_is_disabled: bool | None = None) -> Optional[str]:
    """Owner for storage writes needing real bucket.
    ``None`` = unauthenticated when auth on; no-login mode = reserved local owner (not legacy NULL rows)."""
    normalized = normalize_owner(owner)
    if normalized:
        if is_request_sentinel_owner(normalized):
            return None
        return normalized
    disabled = auth_disabled() if auth_is_disabled is None else auth_is_disabled
    if disabled:
        return DEFAULT_LOCAL_OWNER
    return None


def is_default_local_owner(owner: str | None) -> bool:
    return owner_key(owner) == DEFAULT_LOCAL_OWNER


# ── owner matching (one rule, explicit empty-owner mode) ── empty owner = no login (auth off) or unresolved
# caller. Each call picks what that sees: "ownerless": rows with NULL / '' owner only "all":       every row
# (auth-off single user) "none":      nothing (fail closed)
EMPTY_OWNER_MODES = ("ownerless", "all", "none")


def row_owner(value) -> str:
    """Owner key for comparing: '' for NULL / blank / local owner, else stripped casefold."""
    text = str(value or "").strip().casefold()
    return "" if text == DEFAULT_LOCAL_OWNER.casefold() else text


def _empty_mode(empty: str) -> str:
    if empty not in EMPTY_OWNER_MODES:
        raise ValueError(f"empty must be one of {EMPTY_OWNER_MODES}")
    return empty


def owner_clause(column, owner, *, empty: str, with_ownerless: bool = False, blank_ownerless: bool = True):
    """SQL filter on ``column`` for ``owner`` (compared stripped, as given).
    ``with_ownerless``: a named owner also sees NULL / '' (shared) rows.
    ``blank_ownerless=False``: only NULL is ownerless ('' is nobody's, never shared)."""
    from sqlalchemy import false, or_, true
    mode = _empty_mode(empty)
    key = str(owner or "").strip()
    ownerless = or_(column.is_(None), column == "") if blank_ownerless else column.is_(None)
    if key:
        return or_(column == key, ownerless) if with_ownerless else column == key
    return {"ownerless": ownerless, "all": true(), "none": false()}[mode]


def owner_known(owner) -> bool:
    """Named owner, or nobody while sign-in is off (one user, ownerless records)."""
    return bool(owner) or auth_disabled()


def own_rows(column, owner):
    """SQL filter: the owner's rows; sign-in off: ownerless rows; unresolved caller: nothing."""
    return owner_clause(column, owner, empty="ownerless" if auth_disabled() else "none")


def owns(value, owner, *, empty: str, with_ownerless: bool = False) -> bool:
    """Python twin of ``owner_clause`` for dict / JSON rows."""
    mode = _empty_mode(empty)
    have, key = str(value or "").strip(), str(owner or "").strip()
    if key:
        return have == key or (with_ownerless and not have)
    return {"ownerless": not have, "all": True, "none": False}[mode]
