"""Undo for deleted chat messages.

Rows server-held, restored unchanged; file keyed by token hash.
"""
from __future__ import annotations

import hashlib
import logging
import secrets
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from core.json_store import JsonStore, register_owner_store

logger = logging.getLogger(__name__)

_MAX_HELD = 200
_lock = threading.RLock()
_DT_KEY = "__datetime__"


def _path() -> str:
    from src import constants
    return constants.MESSAGE_UNDO_FILE


_STORE = JsonStore(_path, separators=(",", ":"), ensure_ascii=False)


def _read() -> Dict[str, Dict[str, Any]]:
    return _STORE.read()


def _write(data: Dict[str, Dict[str, Any]]) -> None:
    try:
        _STORE.write(data)
    except OSError as exc:
        logger.warning("Message undo store not saved: %s", exc)


def _encode(value: Any) -> Any:
    if isinstance(value, datetime):
        return {_DT_KEY: value.isoformat()}
    return value


def _decode(value: Any) -> Any:
    if isinstance(value, dict) and set(value) == {_DT_KEY}:
        try:
            return datetime.fromisoformat(value[_DT_KEY])
        except (TypeError, ValueError):
            return None
    return value


def snapshot(rows: List[Any]) -> List[Dict[str, Any]]:
    """Column copies of message rows; take before delete commits."""
    from sqlalchemy import inspect as sa_inspect
    return [{attr.key: _encode(getattr(row, attr.key)) for attr in sa_inspect(row).mapper.column_attrs}
            for row in rows]


def removing(db, session_id: str, rows: List[Any]) -> None:
    """In the delete's own transaction."""
    from core import hooks
    for fn in hooks.callbacks("messages.removing"):
        fn(db, session_id, rows)


def restoring(db, session_id: str, rows: List[Any]) -> None:
    from core import hooks
    for fn in hooks.callbacks("messages.restoring"):
        fn(db, session_id, rows)


def _digest(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def _prune(data: Dict[str, Dict[str, Any]], now: float) -> None:
    for key in [k for k, item in data.items() if float(item.get("expires") or 0) <= now]:
        data.pop(key, None)
    while len(data) > _MAX_HELD:
        oldest = min(data, key=lambda k: float(data[k].get("expires") or 0))
        data.pop(oldest, None)


def hold(owner: Optional[str], session_id: str, copies: List[Dict[str, Any]],
         sft_lines: Optional[List[str]] = None, *, kind: str = "delete",
         ttl: Optional[float] = None, extra: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Store ``copies`` + removed SFT lines; returns undo token or None. ``kind`` scopes token."""
    if not copies:
        return None
    from src.constants import MESSAGE_UNDO_SECONDS
    token = secrets.token_urlsafe(18)
    now = time.time()
    with _lock:
        data = _read()
        _prune(data, now)
        data[_digest(token)] = {"owner": owner or "", "session_id": session_id, "rows": copies,
                                "sft_lines": [str(x) for x in (sft_lines or [])], "kind": kind,
                                "extra": dict(extra or {}),
                                "expires": now + (MESSAGE_UNDO_SECONDS if ttl is None else ttl)}
        _prune(data, now)
        _write(data)
    return token


def take(owner: Optional[str], session_id: str, token: str, *, kind: str = "delete") -> Optional[Dict[str, Any]]:
    """``{"rows", "sft_lines", "extra"}`` for ``token`` (once), or None."""
    with _lock:
        data = _read()
        before = len(data)
        _prune(data, time.time())
        key = _digest(token)
        item = data.get(key) if token else None
        if not item or item.get("session_id") != session_id or item.get("owner") != (owner or "") \
                or (item.get("kind") or "delete") != kind:
            if len(data) != before:
                _write(data)
            return None
        data.pop(key, None)
        _write(data)
    rows = [{k: _decode(v) for k, v in row.items()} for row in item.get("rows") or []]
    return {"rows": rows, "sft_lines": list(item.get("sft_lines") or []),
            "extra": dict(item.get("extra") or {}), "_item": item}


def move_owner(old: Optional[str], new: Optional[str]) -> int:
    """Held rows follow rename, or go with deleted user (``new`` None)."""
    if not old or old == new:
        return 0
    with _lock:
        data, n = _read(), 0
        for key in [k for k, item in data.items() if item.get("owner") == old]:
            if new:
                data[key]["owner"] = new
            else:
                data.pop(key, None)
            n += 1
        if n:
            _write(data)
        return n


register_owner_store("message_undo", move_owner)


def give_back(token: str, held: Dict[str, Any]) -> None:
    """Put :func:`take` result back under its token (Undo retryable)."""
    item = held.get("_item") if isinstance(held, dict) else None
    if not token or not isinstance(item, dict):
        return
    with _lock:
        data = _read()
        data[_digest(token)] = item
        _prune(data, time.time())
        _write(data)
