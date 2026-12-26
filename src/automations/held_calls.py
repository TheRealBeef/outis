"""scheduled-automation tool calls held for approval.

Approved call passes once on next run; entry removed only on finish.
"""

from __future__ import annotations

import logging
import threading
import time

from core.json_store import read_json, register_owner_store, write_json
from core.lru import FileCache

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_CACHE = FileCache()


def _path():
    from src.constants import AUTOMATION_HELD_CALLS_FILE
    return AUTOMATION_HELD_CALLS_FILE


def _load() -> dict:
    """Store, cached on (path, mtime, size)."""
    return _CACHE.get(_path(), lambda path: read_json(path, dict))


def _save(data: dict) -> None:
    path = _path()
    try:
        write_json(path, data)
    except Exception:
        logger.warning("held automation calls: cannot write %s", path, exc_info=True)


def save_verified(data: dict) -> None:
    """``_save``, raises if file lacks ``data`` after."""
    _save(data)
    if _load() != data:
        raise OSError(f"held automation calls: {_path()} was not written")


def hold(automation_id, *, owner, tool, content, review=None, decision_id=None, run_id=None,
         reply_run_id=None) -> dict:
    """Held call of a run, or of a reply turn on run ``reply_run_id`` (Approve then answers that reply again)."""
    entry = {
        "owner": str(owner or ""),
        "tool": str(tool or ""),
        "content": str(content or ""),
        "review": review if isinstance(review, dict) else None,
        "held_at": time.time(),
        "approved": False,
        "decision_id": str(decision_id) if decision_id else None,
        "run_id": str(run_id) if run_id else None,
        "reply_run_id": str(reply_run_id) if reply_run_id else None,
    }
    with _LOCK:
        data = _load()
        data[str(automation_id)] = entry
        _save(data)
    return entry


def get(automation_id) -> dict | None:
    return _load().get(str(automation_id))


def snapshot() -> dict:
    """All held entries ({automation id: entry}) from one read."""
    return _load()


def approve(automation_id, *, owner) -> bool:
    with _LOCK:
        data = _load()
        entry = data.get(str(automation_id))
        if not entry or entry.get("owner", "") != str(owner or ""):
            return False
        entry["approved"] = True
        _save(data)
    return True


def dismiss(automation_id, *, owner) -> bool:
    with _LOCK:
        data = _load()
        entry = data.get(str(automation_id))
        if not entry or entry.get("owner", "") != str(owner or ""):
            return False
        data.pop(str(automation_id), None)
        _save(data)
    return True


def take_for_run(automation_id) -> set:
    """Remove automation entry; return {(tool, content)} if approved, else empty."""
    with _LOCK:
        data = _load()
        entry = data.pop(str(automation_id), None)
        if entry is None:
            return set()
        _save(data)
    if not entry.get("approved"):
        return set()
    return {(entry["tool"], entry["content"])}


def peek_for_run(automation_id, reply_run_id=None) -> tuple[set, float | None]:
    """take_for_run without removing -> (approved set, token). Caller runs finish_run(automation_id, token) when
    done. A reply's held call serves only the reply turn on its run (``reply_run_id``); a run's only the
    next run.
    """
    entry = get(automation_id)
    if entry is None or (entry.get("reply_run_id") or None) != (str(reply_run_id) if reply_run_id else None):
        return set(), None
    token = entry.get("held_at")
    if not entry.get("approved"):
        return set(), token
    return {(entry["tool"], entry["content"])}, token


def finish_run(automation_id, token) -> None:
    """Drop entry by its held_at token; newer entry kept."""
    if token is None:
        return
    with _LOCK:
        data = _load()
        entry = data.get(str(automation_id))
        if entry is None or entry.get("held_at") != token:
            return
        data.pop(str(automation_id), None)
        _save(data)


def clear(automation_id) -> None:
    with _LOCK:
        data = _load()
        if data.pop(str(automation_id), None) is not None:
            _save(data)


def public(entry: dict | None) -> dict | None:
    """Automations UI view (no owner)."""
    if not entry:
        return None
    review = entry.get("review") or {}
    return {
        "tool": entry.get("tool", ""),
        "command": entry.get("content", ""),
        "reason": review.get("reason") if review.get("action") in ("ask",) and not review.get("failed")
        else (review.get("held") or "Held by the approval gate (outside content was read earlier in the run)."),
        "review": review or None,
        "held_at": entry.get("held_at"),
        "approved": bool(entry.get("approved")),
        "reply_run_id": entry.get("reply_run_id") or None,
        "remember_as": _remember_as(entry),
    }


def _remember_as(entry: dict) -> str:
    try:
        from src.automations.approval_rules import call_shape, describe
        return describe(call_shape(entry.get("tool", ""), entry.get("content", "")))
    except Exception:
        return ""


def move_owner(old, new) -> int:
    """Held calls of ``old`` follow a rename; ``new`` None drops them."""
    okey = str(old or "")
    with _LOCK:
        data = _load()
        ids = [k for k, e in data.items() if isinstance(e, dict) and e.get("owner", "") == okey]
        for k in ids:
            if new is None:
                data.pop(k)
            else:
                data[k]["owner"] = str(new)
        if ids:
            _save(data)
        return len(ids)


register_owner_store("automation_held_calls", move_owner)
