"""Binned skills in shared Trash; Restore returns pre-bin status."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.json_store import JsonStore, register_owner_store

_LOCK = threading.RLock()
_MANAGER = None
_RESTORABLE = {"draft", "published"}


class SkillTrashError(Exception):
    def __init__(self, message: str, status: int = 404):
        super().__init__(message)
        self.status = status


def configure(skills_manager) -> None:
    global _MANAGER
    _MANAGER = skills_manager


def available() -> bool:
    return _MANAGER is not None


def _path() -> Path:
    from src import constants
    return Path(constants.SKILL_TRASH_STATUS_FILE)


_STORE = JsonStore(_path)


def _read() -> Dict[str, str]:
    return _STORE.read()


def _write(data: Dict[str, str]) -> None:
    _STORE.write(data)


def _key(owner: Optional[str], name: str) -> str:
    return f"{owner or ''}\x1f{name}"


def _mgr():
    if _MANAGER is None:
        raise SkillTrashError("Skills are not available.", 503)
    return _MANAGER


def _find(owner: Optional[str], name: str) -> Dict[str, Any]:
    for sk in _mgr().load(owner=owner or None):
        if sk.get("name") == name:
            return sk
    raise SkillTrashError("Skill not found.", 404)


def list_binned(owner: Optional[str], limit: Optional[int] = None) -> List[Dict[str, Any]]:
    rows = [s for s in _mgr().load(owner=owner or None)
            if s.get("status") == "binned"]
    rows.sort(key=lambda s: s.get("archived_at") or 0, reverse=True)
    return rows if limit is None else rows[:int(limit)]


def remember_status(owner: Optional[str], name: str, status: Any) -> None:
    """Pre-bin status for Restore (a skill binned outside :func:`trash_skill`)."""
    with _LOCK:
        data = _read()
        data[_key(owner, name)] = str(status or "draft")
        _write(data)


def trash_skill(owner: Optional[str], name: str) -> Dict[str, Any]:
    """Bin skill, remembering status for Undo."""
    sk = _find(owner, name)
    if sk.get("status") == "binned":
        raise SkillTrashError("Skill is already in the Trash.", 409)
    with _LOCK:
        if not _mgr().archive_skill(name, owner=sk.get("owner")):
            raise SkillTrashError("Skill not found.", 404)
        data = _read()
        data[_key(sk.get("owner"), name)] = str(sk.get("status") or "draft")
        _write(data)
    return {}


def restore(owner: Optional[str], name: str) -> Dict[str, Any]:
    sk = _find(owner, name)
    if sk.get("status") != "binned":
        raise SkillTrashError("Skill not found in the Trash.", 404)
    mgr = _mgr()
    with _LOCK:
        data = _read()
        prior = data.pop(_key(sk.get("owner"), name), None)
        if not mgr.restore_skill(name, owner=sk.get("owner")):
            raise SkillTrashError("Could not restore the skill.", 500)
        if prior in _RESTORABLE and prior != "draft":
            mgr.update_skill(name, {"status": prior}, owner=sk.get("owner"))
        _write(data)
    return {"status": prior if prior in _RESTORABLE else "draft"}


def purge(owner: Optional[str], name: str) -> None:
    sk = _find(owner, name)
    if sk.get("status") != "binned":
        raise SkillTrashError("Skill not found in the Trash.", 404)
    with _LOCK:
        if not _mgr().delete_skill(name, owner=sk.get("owner")):
            raise SkillTrashError("Could not delete the skill.", 500)
        data = _read()
        if data.pop(_key(sk.get("owner"), name), None) is not None:
            _write(data)


def purge_owner(owner: Optional[str]) -> int:
    """Drop deleted user's recorded statuses (src/data/owner_data.py)."""
    if not owner:
        return 0
    prefix = _key(owner, "")
    with _LOCK:
        data = _read()
        keep = {k: v for k, v in data.items() if not k.startswith(prefix)}
        if len(keep) != len(data):
            _write(keep)
        return len(data) - len(keep)


def rename_owner(old: Optional[str], new: Optional[str]) -> int:
    """Recorded statuses follow user rename (``new``'s entry wins)."""
    if not old or not new or old == new:
        return 0
    src, dst = _key(old, ""), _key(new, "")
    with _LOCK:
        data, n = _read(), 0
        for k in [k for k in data if k.startswith(src)]:
            value = data.pop(k)
            data.setdefault(dst + k[len(src):], value)
            n += 1
        if n:
            _write(data)
        return n


register_owner_store("skill_trash", purge=purge_owner, rename=rename_owner)
