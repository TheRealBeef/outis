"""Memory "New" = seen list ``memory`` (core/seen.py).

Memories carry no change time, so ``at`` = ``created`` (a memory saved after you looked is New) and memories you
have seen (marked) are always listed, so a change to one (text, kind, page) is "Changed" with a diff. Memories
saved by you (source ``user`` / ``approved``) are marked seen as they are.
"""
from __future__ import annotations

from typing import Any, Dict, List

from core import seen

SEEN_LIST = "memory"
SEEN_AREA = "memory"


def snap_of(row) -> Dict[str, str]:
    from src.vault import memories as vault_memories
    return {"text": str(row.text or ""), "kind": vault_memories._kind(row.category), "page": str(row.path or "")}


def _at(created) -> float:
    """Whole-second save stamps: a save in the second of your look counts as after it."""
    value = float(created or 0.0)
    return value + 1.0 if value.is_integer() else value


def _provider(owner: str, since: float) -> List[Dict[str, Any]]:
    from core.database import MemoryIndex
    from src.memory.context import USER_ONLY_SOURCES
    from src.vault import memories as vault_memories
    owner = str(owner or "")
    marked = list(seen.marks_of(owner, SEEN_LIST))
    sess = vault_memories._session()
    try:
        def query(cond):
            q = sess.query(MemoryIndex).filter(MemoryIndex.root == vault_memories._root_key(),
                                               MemoryIndex.removed.is_(False), MemoryIndex.archived.is_(False), cond)
            return (q.filter(MemoryIndex.owner == owner) if owner else q.filter(MemoryIndex.owner.is_(None))).all()
        rows = {r.id: r for r in query(MemoryIndex.created > float(since) - 1.0)}
        for start in range(0, len(marked), 500):
            rows.update({r.id: r for r in query(MemoryIndex.id.in_(marked[start:start + 500]))})
        items, own = [], []
        for r in rows.values():
            item = {"id": r.id, "at": _at(r.created), "snap": snap_of(r)}
            items.append(item)
            if str(r.source or "").strip().lower() in USER_ONLY_SOURCES:
                own.append(item)
    finally:
        sess.close()
    if own:
        seen.put_marks(owner, SEEN_LIST, own, since=since)
    return items


def register() -> None:
    seen.register_list(SEEN_LIST, _provider, area=SEEN_AREA)


register()
