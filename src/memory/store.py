import json
import logging
import os
import time
import uuid
import threading
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)


class MemoryStoreUnreadable(RuntimeError):
    """Memory store unreadable: contents unknown, not empty. Callers fail closed."""


MEMORY_STORE_LOCK = threading.RLock()
_SNAPSHOTS = threading.local()
_SNAPSHOT_KEEP = 4


def _entry_key(entry: Dict) -> str:
    return json.dumps(entry, sort_keys=True, ensure_ascii=False, default=str)


def _remember_snapshot(memory_file: str, entries: List[Dict]) -> None:
    store = getattr(_SNAPSHOTS, "by_list", None)
    if store is None:
        store = _SNAPSHOTS.by_list = {}
    store[id(entries)] = (memory_file, entries, {
        str(e.get("id")): _entry_key(e) for e in entries if isinstance(e, dict) and e.get("id")})
    while len(store) > _SNAPSHOT_KEEP:
        store.pop(next(iter(store)))


def _take_snapshot(memory_file: str, entries: List[Dict]):
    """Snapshot this thread loaded for this save."""
    store = getattr(_SNAPSHOTS, "by_list", None)
    if not store:
        return None
    snap = store.get(id(entries))
    if snap is None or snap[0] != memory_file or snap[1] is not entries:
        snap = None
        for key in reversed(list(store)):
            if store[key][0] == memory_file:
                snap = store[key]
                break
    if snap is None:
        return None
    for key in [k for k, v in store.items() if v[0] == memory_file]:
        store.pop(key, None)
    return snap[2]


def merge_memory_entries(base: Dict[str, str], mine: List[Dict], current: List[Dict]) -> List[Dict]:
    """Three-way merge by id: ``base`` (loaded), ``mine`` (to save), ``current`` (disk)."""
    mine_by_id = {str(e.get("id")): e for e in mine if isinstance(e, dict) and e.get("id")}
    out: List[Dict] = []
    placed = set()
    for entry in current:
        if not isinstance(entry, dict):
            continue
        cid = str(entry.get("id"))
        if cid in mine_by_id:
            mine_entry = mine_by_id[cid]
            out.append(mine_entry if _entry_key(mine_entry) != base.get(cid) else entry)
            placed.add(cid)
        elif cid in base:
            continue
        else:
            out.append(entry)
    for entry in mine:
        if not isinstance(entry, dict):
            continue
        mid = str(entry.get("id"))
        if mid in placed:
            continue
        if mid not in base or _entry_key(entry) != base.get(mid):
            out.append(entry)
    return out


def _clean_atom(entry: Dict) -> None:
    """Stored forms: text (rendered metadata stripped), kind, about, scope (dropped when global / bad; ``chat:``
    only on targets), subject (bare title), ``expires`` (chat-only targets only)."""
    from src.memory.context import (ABOUT_KEY, clean_about, clean_anchor, clean_kind, clean_scope, clean_subject,
                                    stamp_expiry, strip_rendered)
    if isinstance(entry.get("text"), str):
        entry["text"] = strip_rendered(entry["text"]) or entry["text"]
    entry["kind"] = clean_kind(entry.get("kind")) or "fact"
    if clean_about(entry.get(ABOUT_KEY)):
        entry[ABOUT_KEY] = clean_about(entry[ABOUT_KEY])
    else:
        entry.pop(ABOUT_KEY, None)
    anchor = clean_anchor(entry.get("anchor")) if entry["kind"] in ("rule", "pref") else ""
    for key, value in (("scope", clean_scope(entry.get("scope"))), ("subject", clean_subject(entry.get("subject"))),
                       ("anchor", anchor)):
        if value and value != "global":
            entry[key] = value
        else:
            entry.pop(key, None)
    stamp_expiry(entry)


def _stamp_review(entry: Dict) -> Dict:
    from src.memory.context import stamp_review
    return stamp_review(entry)


class MemoryManager:
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self._snapshot_key = os.path.join(data_dir, "memory_index")
        self.ensure_file_exists()
        
    def ensure_file_exists(self):
        """Memories live in vault; no memory.json. Kept for callers."""
        return None


    def _read_entries(self) -> List[Dict]:
        """All memories; raises MemoryStoreUnreadable if index unavailable."""
        from src.vault import memories as vault_memories
        try:
            return vault_memories.load()
        except vault_memories.MemoryIndexUnavailable as e:
            raise MemoryStoreUnreadable(f"memory index unavailable: {e}") from e

    def load_all(self) -> List[Dict]:
        """All entries; unreadable store -> []. Never save back from this."""
        try:
            return self._read_entries()
        except MemoryStoreUnreadable as e:
            logger.error("Error loading memories: %s", e)
            return []

    def _has_unsaved_ids(self) -> bool:
        return False

    def load_all_for_update(self) -> List[Dict]:
        """Records load for merge. Raises MemoryStoreUnreadable, never []."""
        with MEMORY_STORE_LOCK:
            entries = self._read_entries()
            _remember_snapshot(self._snapshot_key, entries)
            return entries

    def load(self, owner: str = None) -> List[Dict]:
        """Entries, optionally filtered by owner."""
        entries = self.load_all()
        if owner is None:
            return entries
        return [e for e in entries if e.get("owner") == owner]

    def count(self, owner: str = None) -> int:
        """Entry count from SQL; unreadable store -> 0."""
        from src.vault import memories as vault_memories
        try:
            return vault_memories.count() if owner is None else vault_memories.count(owner)
        except vault_memories.MemoryIndexUnavailable as e:
            logger.error("Error counting memories: %s", e)
            return 0

    def _validate_entries(self, entries: List[Dict]) -> List[Dict]:
        """Fill required fields."""
        validated = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if "id" not in entry:
                entry["id"] = str(uuid.uuid4())
            if "timestamp" not in entry:
                entry["timestamp"] = int(time.time())
            if "source" not in entry:
                entry["source"] = "unknown"
            if "kind" not in entry:
                entry["kind"] = "fact"
            if "uses" not in entry:
                entry["uses"] = 0
            validated.append(entry)
        return validated
    
    def save(self, entries: List[Dict]):
        """Save whole store; vault pages made to hold exactly these."""
        from src.vault import memories as vault_memories
        for entry in entries:
            if "id" not in entry:
                entry["id"] = str(uuid.uuid4())
            if "timestamp" not in entry:
                entry["timestamp"] = int(time.time())
            if "source" not in entry:
                entry["source"] = "user"
            if "kind" not in entry:
                entry["kind"] = "fact"
            _clean_atom(entry)
            _stamp_review(entry)

        with MEMORY_STORE_LOCK:
            base = _take_snapshot(self._snapshot_key, entries)
            if base is not None:
                try:
                    current = self._read_entries()
                except MemoryStoreUnreadable:
                    current = None
                if current is not None:
                    entries = merge_memory_entries(base, entries, current)
            try:
                vault_memories.apply(entries)
            except vault_memories.MemoryIndexUnavailable as e:
                raise MemoryStoreUnreadable(f"memory index unavailable: {e}") from e

    def add_entry(self, text: str, source: str = "user", kind: str = "fact", owner: str = None, *,
                  scope: Optional[str] = None, subject: Optional[str] = None, anchor: str = "",
                  about: str = "", evidence=()) -> Dict:
        """New atom (not saved). ``scope``: ``project:<pj-id>`` or global; ``subject``: page title; ``anchor``:
        ``tool:<name>`` / ``folder:<Folder>`` (rules, preferences); ``about``: ``MEMORY_ABOUT_VALUES``;
        ``evidence``: the turn's evidence ids (provenance, with the app / manual versions)."""
        from src.memory.context import ABOUT_KEY, clean_about, stamp_provenance, strip_rendered
        text = strip_rendered(text)  # Rendered metadata never saved back
        if not text.strip():
            raise ValueError("Memory text cannot be empty")

        entry = {
            "id": str(uuid.uuid4()),
            "text": text.strip(),
            "timestamp": int(time.time()),
            "source": source,
            "kind": kind,
            "uses": 0,
        }
        if scope and scope != "global":
            entry["scope"] = scope
        if subject:
            entry["subject"] = subject
        if anchor:
            entry["anchor"] = anchor
        if clean_about(about):
            entry[ABOUT_KEY] = clean_about(about)
        if owner:
            entry["owner"] = owner
        stamp_provenance(entry, evidence=evidence)
        return _stamp_review(entry)

    def increment_uses(self, ids: List[str]) -> None:
        """Bump uses per id after context injection. Index row only."""
        if not ids:
            return
        try:
            from src.vault import memories as vault_memories
            vault_memories.bump_uses(ids)
        except Exception as e:
            logger.error("Skipping uses bump: %s", e)

    def find_duplicates(self, text: str, entries: List[Dict] = None) -> List[Dict]:
        """Duplicate entries, near-duplicates included (src/memory/dedupe.py)."""
        from src.memory.dedupe import compare, signature
        if entries is None:
            entries = self.load()
        sig = signature(text)
        return [entry for entry in entries
                if entry.get("text") and compare(sig, signature(entry["text"])) in ("same", "near")]
            
    def open_conflicts(self, owner) -> List[Dict]:
        """owner's open conflict pairs (src/memory/dedupe.py)."""
        from src.memory.dedupe import conflicts
        return conflicts(self.load_all(), owner)

    def get_relevant_memories(self, query: str, memories: list, max_items: Optional[int] = 8,
                              memory_vector=None) -> List[Dict]:
        """Memories relevant to ``query``, best first: recall's scorer (BM25 + vector RRF)."""
        from src.memory.context import score_memories
        accepted, _rejected = score_memories(query, memories, memory_vector=memory_vector, k=max_items)
        return [hit["memory"] for hit in accepted]
