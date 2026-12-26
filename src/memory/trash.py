"""Trash for deleted memories; restore keeps id and source."""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.json_store import JsonStore, register_owner_store

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_MANAGER = None
_VECTOR = None


class MemoryTrashError(Exception):
    def __init__(self, message: str, status: int = 404):
        super().__init__(message)
        self.status = status


def configure(memory_manager, memory_vector=None) -> None:
    """Live store from src/memory/routes.py."""
    global _MANAGER, _VECTOR
    _MANAGER = memory_manager
    _VECTOR = memory_vector


def available() -> bool:
    return _MANAGER is not None


def _path() -> Path:
    from src import constants
    return Path(constants.MEMORY_TRASH_FILE)


_STORE = JsonStore(_path, default=list, ensure_ascii=False)


def _read() -> List[Dict[str, Any]]:
    return [r for r in _STORE.read() if isinstance(r, dict) and isinstance(r.get("entry"), dict)]


def _write(rows: List[Dict[str, Any]]) -> None:
    _STORE.write(rows)


def _mine(row: Dict[str, Any], owner: Optional[str]) -> bool:
    from core.owner_identity import owns
    return owns((row.get("entry") or {}).get("owner"), owner, empty="all")


def _vector(op: str, mid: str, text: str = "") -> None:
    v = _VECTOR
    if v is None or not getattr(v, "healthy", False):
        return
    try:
        v.remove(mid) if op == "remove" else v.add(mid, text)
    except Exception as exc:
        logger.debug("Memory trash: vector %s failed: %s", op, exc)


def _manager():
    if _MANAGER is None:
        raise MemoryTrashError("Memories are not available.", 503)
    return _MANAGER


def keep(entry: Dict[str, Any]) -> None:
    """Keep just-deleted memory."""
    with _LOCK:
        rows = [r for r in _read() if (r.get("entry") or {}).get("id") != entry.get("id")]
        rows.append({"entry": dict(entry), "trashed_at": time.time()})
        _write(rows)


def trash_memory(owner: Optional[str], memory_id: str) -> Dict[str, Any]:
    """Delete one memory into Trash. 404 when not owner's."""
    from src.vault import history as vault_history
    mm = _manager()
    with _LOCK:
        entries = mm.load_all_for_update()
        target = next((m for m in entries if m.get("id") == memory_id), None)
        if target is None or (owner and target.get("owner") != owner):
            raise MemoryTrashError("Memory not found.", 404)
        cur = vault_history.current()
        author = cur.get("author") if cur.get("author") in vault_history.AUTHORS else "user"
        with vault_history.actor(author, session=cur.get("session"), reason="delete memory"):
            mm.save([m for m in entries if m.get("id") != memory_id])
        keep(target)
    _vector("remove", memory_id)
    return {"title": target.get("text") or ""}


def trash_many(owner: Optional[str], ids) -> List[Dict[str, Any]]:
    """owner's live atoms ``ids`` into Trash in one save (kept in the Trash first: a failed save takes them out
    again, a failed keep deletes nothing); returns the trashed entries."""
    from src.vault import history as vault_history
    want = {str(i) for i in ids or () if str(i or "").strip()}
    mm = _manager()
    with _LOCK:
        entries = mm.load_all_for_update()
        gone = [m for m in entries if m.get("id") in want and (not owner or m.get("owner") == owner)]
        if not gone:
            return []
        drop = {m["id"] for m in gone}
        before = _read()
        rows = [r for r in before if (r.get("entry") or {}).get("id") not in drop]
        now = time.time()
        _write(rows + [{"entry": dict(m), "trashed_at": now} for m in gone])
        cur = vault_history.current()
        author = cur.get("author") if cur.get("author") in vault_history.AUTHORS else "user"
        try:
            with vault_history.actor(author, session=cur.get("session"), reason="delete memories"):
                mm.save([m for m in entries if m.get("id") not in drop])
        except Exception:
            _write(before)
            raise
    for m in gone:
        _vector("remove", str(m["id"]))
    return gone


UNFOLD_KEY = "trash_unfold"


def trash_folded(owner: Optional[str], memory_id: str) -> Dict[str, Any]:
    """MemoryTrashError 404 when it is not a folded atom of ``owner``."""
    from core.database import MemoryIndex
    from src.organise import fold
    from src.vault import memories as vault_memories
    row = fold.find_folded(owner, memory_id)
    if row is None or row["id"] != str(memory_id):
        raise MemoryTrashError("Memory not found.", 404)
    sess = vault_memories._session()
    try:
        r = sess.get(MemoryIndex, row["id"])
        entry = vault_memories.entry_from_row(r) if r is not None else None
    finally:
        sess.close()
    if entry is None or (owner and entry.get("owner") != owner):
        raise MemoryTrashError("Memory not found.", 404)
    try:
        got = fold.delete_folded(owner, row["id"])
    except fold.FoldError as exc:
        raise MemoryTrashError(str(exc), 409)
    for k in ("folded", "fold_rest", "fold_conflict"):
        entry.pop(k, None)
    if got.get("job"):
        entry[UNFOLD_KEY] = {"job": got["job"], "path": got.get("path") or ""}
    keep(entry)
    return {"entry": entry, "path": got.get("path") or "", "leftovers": got.get("leftovers") or []}


def trash_scope(owner: Optional[str], scope: str, *, reason: str = "project purged") -> int:
    """Every atom with ``scope`` (``project:<pj-id>`` / ``chat:<sid>``) into Trash; returns how many."""
    from src.vault import history as vault_history
    mm = _MANAGER
    if mm is None:
        from src.organise.harvest import _memory_manager
        mm = _memory_manager()[0]
    with _LOCK:
        entries = mm.load_all_for_update()
        gone = [m for m in entries if str(m.get("scope") or "") == scope
                and (not owner or not m.get("owner") or m.get("owner") == owner)]
        if not gone:
            return 0
        ids = {m.get("id") for m in gone}
        with vault_history.actor("system", reason=reason):
            mm.save([m for m in entries if m.get("id") not in ids])
        for m in gone:
            keep(m)
    for m in gone:
        _vector("remove", str(m.get("id") or ""))
    return len(gone)


def list_trashed(owner: Optional[str], limit: Optional[int] = None) -> List[Dict[str, Any]]:
    rows = sorted((r for r in _read() if _mine(r, owner)), key=lambda r: r.get("trashed_at") or 0, reverse=True)
    return rows if limit is None else rows[:int(limit)]


def _take(owner: Optional[str], memory_id: str) -> Dict[str, Any]:
    for row in _read():
        if (row.get("entry") or {}).get("id") == memory_id and _mine(row, owner):
            return row
    raise MemoryTrashError("Memory not found in the Trash.", 404)


def restore(owner: Optional[str], memory_id: str) -> Dict[str, Any]:
    from src.vault import history as vault_history
    mm = _manager()
    with _LOCK:
        entry = dict(_take(owner, memory_id)["entry"])
        unfold = entry.pop(UNFOLD_KEY, None)
        if isinstance(unfold, dict) and unfold.get("job") and _refold(owner, memory_id, unfold["job"]):
            _write([r for r in _read() if (r.get("entry") or {}).get("id") != memory_id])
            return {}
        entries = mm.load_all_for_update()
        if not any(m.get("id") == memory_id for m in entries):
            cur = vault_history.current()
            author = cur.get("author") if cur.get("author") in vault_history.AUTHORS else "user"
            with vault_history.actor(author, session=cur.get("session"), reason="restore memory"):
                mm.save(entries + [entry])
        _write([r for r in _read() if (r.get("entry") or {}).get("id") != memory_id])
    _vector("add", memory_id, entry.get("text") or "")
    return {}


def _refold(owner: Optional[str], memory_id: str, job: str) -> bool:
    """A folded atom's lines back on their page (its vault job undone); False = page changed or gone (the caller
    puts the atom back on the Facts page)."""
    from src.organise import fold
    try:
        got = fold.undo_delete(owner, memory_id, job)
    except Exception as exc:
        logger.info("Memory trash: lines of %s not put back (%s); back on the Facts page", memory_id, exc)
        return False
    return not int((got or {}).get("conflicts") or 0)


def purge(owner: Optional[str], memory_id: str) -> None:
    with _LOCK:
        _take(owner, memory_id)
        _write([r for r in _read() if (r.get("entry") or {}).get("id") != memory_id])


def purge_owner(owner: Optional[str]) -> int:
    """Purge deleted user's trash; same-name account never sees it."""
    if not owner:
        return 0
    with _LOCK:
        rows = _read()
        keep_rows = [r for r in rows if (r.get("entry") or {}).get("owner") != owner]
        if len(keep_rows) != len(rows):
            _write(keep_rows)
        return len(rows) - len(keep_rows)


def rename_owner(old: Optional[str], new: Optional[str]) -> int:
    """Trashed memories follow user rename."""
    if not old or not new or old == new:
        return 0
    with _LOCK:
        rows, n = _read(), 0
        for r in rows:
            if r["entry"].get("owner") == old:
                r["entry"]["owner"] = new
                n += 1
        if n:
            _write(rows)
        return n


register_owner_store("memory_trash", purge=purge_owner, rename=rename_owner)
