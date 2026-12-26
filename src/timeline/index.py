"""``timeline_index`` kept in step with pages (``## Timeline``) and memories (``from:`` / ``until:``).

Rows of a page are rebuilt when the page is indexed (``on_indexed``, called from ``vault.store._index_page``);
memory rows from ``vault.memories.on_indexed`` (``sync_memory``). Page delete / scan removal / reset call
``prune`` (reads also join ``vault_pages``). A copied page (an entry id already on another, older page) gets new
ids for those lines after the index commits (``rekey``), so edits by id hit the right page.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, Iterable, List, Optional

from src import constants as C
from src.timeline import dates, page as tl_page

logger = logging.getLogger(__name__)


def _ensure(sess) -> None:
    from core.database import TimelineIndex, ensure_tables
    ensure_tables(sess, TimelineIndex)


def subject_of(owner, rel: str, fm: Dict[str, Any], page_id: str) -> tuple:
    """(subject type, subject id) of a page's own entries."""
    try:
        from src.entities import vault_entities
        if vault_entities.is_entity_page(fm):
            return "entity", page_id
    except Exception:
        pass
    pid = str((fm or {}).get("project") or "").strip()
    if pid:
        from src.vault import library
        if library.spot_shaped(rel):
            return "project", pid
    return "page", page_id


def _row_values(entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    try:
        start, last, precision = dates.span(entry["when"], entry.get("end"))
    except ValueError:
        return None
    return {"tl": entry["id"], "kind": entry["kind"], "when": entry["when"], "end": entry.get("end"),
            "start_at": start, "end_at": last, "precision": precision, "approx": bool(entry.get("approx")),
            "rel": entry.get("rel") or "at", "status": entry.get("status"), "text": entry["text"],
            "source": entry.get("source") or "", "confirmed": bool(entry.get("confirmed")),
            "trusted": entry.get("trusted") is not False}


def _sync(sess, existing: List[Any], wanted: Dict[str, Dict[str, Any]]) -> bool:
    """Make rows match ``wanted`` {row id: values}; True when anything changed."""
    from core.database import TimelineIndex
    changed = False
    have = {r.id: r for r in existing}
    now = time.time()
    for rid, row in have.items():
        if rid not in wanted:
            sess.delete(row)
            changed = True
    for rid, values in wanted.items():
        row = have.get(rid)
        if row is None:
            row = TimelineIndex(id=rid, created=now)
            sess.add(row)
            changed = True
        for key, value in values.items():
            if getattr(row, key) != value:
                setattr(row, key, value)
                changed = True
    return changed


def on_indexed(sess, v_owner, page_id: str, rel: str, fm: Dict[str, Any], body: str, file_hash: str = "") -> None:
    """Rebuild the page's rows from its ``## Timeline`` section."""
    from core.database import TimelineIndex
    try:
        from src.vault import memories as vault_memories
        if vault_memories.is_memory_page(fm):
            return
    except Exception:
        pass
    _ensure(sess)
    has_section = "timeline" in str(body or "").casefold()
    existing = sess.query(TimelineIndex).filter(TimelineIndex.page_id == page_id,
                                                TimelineIndex.subject_type != "memory").all()
    if not has_section and not existing:
        return
    subject_type, subject_id = subject_of(v_owner, rel, fm, page_id)
    owner = str(v_owner or "")
    wanted: Dict[str, Dict[str, Any]] = {}
    tagged: List[str] = []
    for entry in tl_page.parse(body, page_id) if has_section else []:
        values = _row_values(entry)
        if values is None:
            continue
        values.update(owner=owner, subject_type=subject_type, subject_id=subject_id, page_id=page_id,
                      line=entry["line"])
        wanted[f"{page_id}:{entry['id']}"] = values
        if entry.get("tagged"):
            tagged.append(entry["id"])
    _sync(sess, existing, wanted)
    copied = _copied_ids(sess, page_id, existing, tagged)
    if copied:
        _rekey_after_commit(sess, v_owner, page_id, copied)


def _copied_ids(sess, page_id: str, existing: List[Any], ids: List[str]) -> List[str]:
    """Ids of this page's lines that an older live page holds too (this page is the copy)."""
    from core.database import TimelineIndex
    if not ids:
        return []
    mine = {r.tl: (r.created or 0.0) for r in existing}
    others = live_rows(sess, sess.query(TimelineIndex.tl, TimelineIndex.created, TimelineIndex.page_id).filter(
        TimelineIndex.tl.in_(ids), TimelineIndex.page_id != page_id,
        TimelineIndex.subject_type != "memory")).all()
    out = set()
    for tl, created, other_page in others:
        own = mine.get(tl)
        if own is None or (own, page_id) > ((created or 0.0), other_page):
            out.add(tl)
    return sorted(out)


def _rekey_after_commit(sess, v_owner, page_id: str, ids: List[str]) -> None:
    from sqlalchemy import event
    pending = sess.info.setdefault("timeline_rekey", {})
    if not pending:
        event.listen(sess, "after_commit", _after_commit, once=True)
    pending.setdefault((v_owner, page_id), set()).update(ids)


def _after_commit(sess) -> None:
    pending = sess.info.pop("timeline_rekey", None) or {}
    for (v_owner, page_id), ids in pending.items():
        threading.Thread(target=rekey, args=(v_owner, page_id, sorted(ids)), daemon=True,
                         name="timeline-rekey").start()


def rekey(v_owner, page_id: str, ids: Iterable[str]) -> int:
    """New ids for ``ids`` on the page (a system vault write); lines kept as they are. Count changed."""
    from core.database import VaultPage
    from core.exceptions import VaultError
    from src.vault import editor as vault_editor, history as vault_history, store as vs
    sess = vs._default_session()
    try:
        row = sess.get(VaultPage, page_id)
        rel = row.path if row is not None else None
    finally:
        sess.close()
    if not rel:
        return 0
    for attempt in range(2):
        try:
            data = vs.confine(vs.owner_root(v_owner), rel).read_bytes()
        except (OSError, VaultError):
            return 0
        body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))[1]
        taken = {e["id"] for e in tl_page.parse(body, page_id)}
        new_body, n = body, 0
        for tl in ids:
            old = tl_page.find(new_body, tl, page_id)
            if old is None:
                continue
            fresh = tl_page.new_id()
            while fresh in taken:
                fresh = tl_page.new_id()
            taken.add(fresh)
            new_body = tl_page.replace(new_body, tl, {**old, "id": fresh}, page_id)
            n += 1
        if not n:
            return 0
        try:
            with vault_history.actor("system", reason="timeline"), \
                    vault_history.bookkeeping(C.VAULT_BOOKKEEPING_TIMELINE):
                vault_editor.save_page(v_owner, rel, body=new_body, base_hash=vs._hash(data), view=False)
            return n
        except vs.VaultConflict:
            if attempt:
                logger.info("Timeline re-key of %s skipped: page kept changing", page_id)
        except Exception:
            logger.warning("Timeline re-key of %s failed", page_id, exc_info=True)
            return 0
    return 0


def prune(sess, page_ids: Optional[Iterable[str]] = None) -> None:
    """Drop rows of removed pages."""
    from core.database import TimelineIndex, VaultPage
    _ensure(sess)
    q = sess.query(TimelineIndex)
    if page_ids is None:
        q = q.filter(~TimelineIndex.page_id.in_(sess.query(VaultPage.id)))
    else:
        ids = [str(p) for p in page_ids if p]
        if not ids:
            return
        q = q.filter(TimelineIndex.page_id.in_(ids))
    q.delete(synchronize_session=False)


def memory_entry(memory_id: str, true_from: Any, true_until: Any) -> Optional[Dict[str, Any]]:
    """The one Timeline entry of a memory's from / until, or None."""
    f_when, f_approx = dates.split_fuzzy(true_from)
    u_when, u_approx = dates.split_fuzzy(true_until)
    if not f_when and not u_when:
        return None
    if f_when and u_when:
        when, end, rel = f_when, u_when, "at"
    elif f_when:
        when, end, rel = f_when, None, "from"
    else:
        when, end, rel = u_when, None, "until"
    return {"id": f"mem:{memory_id}", "kind": "change", "when": when, "end": end,
            "approx": bool(f_approx or u_approx), "rel": rel, "status": None}


def sync_memory(sess, v_owner, page_id: str, items: Iterable[Dict[str, Any]]) -> None:
    """Memory page indexed: rows for its items' ``from:`` / ``until:``."""
    from core.database import TimelineIndex
    items = [it for it in items if isinstance(it, dict)]
    dated = [it for it in items if it.get("true_from") or it.get("true_until")]
    _ensure(sess)
    existing = sess.query(TimelineIndex).filter(TimelineIndex.page_id == page_id,
                                                TimelineIndex.subject_type == "memory").all()
    if not dated and not existing:
        return
    owner = str(v_owner or "")
    wanted: Dict[str, Dict[str, Any]] = {}
    for it in dated:
        entry = memory_entry(it["id"], it.get("true_from"), it.get("true_until"))
        if entry is None:
            continue
        entry["text"] = tl_page.clean_text(it.get("text")) or it["id"]
        values = _row_values(entry)
        if values is None:
            continue
        values.update(owner=owner, subject_type="memory", subject_id=it["id"], page_id=page_id, line=None,
                      source="memory:" + str(it["id"]), confirmed=True, trusted=True)
        wanted[entry["id"]] = values
    others = {r.id for r in sess.query(TimelineIndex).filter(TimelineIndex.id.in_(list(wanted)),
                                                             TimelineIndex.page_id != page_id).all()} \
        if wanted else set()
    for rid in others:
        row = sess.get(TimelineIndex, rid)
        if row is not None:
            sess.delete(row)
    if others:
        sess.flush()
    _sync(sess, existing, wanted)


def live_rows(sess, query):
    """``query`` on TimelineIndex limited to rows whose page is still in the vault."""
    from core.database import TimelineIndex, VaultPage
    return query.filter(TimelineIndex.page_id.in_(sess.query(VaultPage.id)))


def entity_rows(sess, owner: str, *, entity_kind: Optional[str] = None, kind: Optional[str] = None,
                start: Optional[str] = None, end: Optional[str] = None):
    """Live entity rows ``owner`` may read, joined with their entity: query of (TimelineIndex, EntityIndex).
    ``start`` / ``end`` (YYYY-MM-DD): entries overlapping that span."""
    from core.database import EntityIndex, TimelineIndex
    from src.entities import store as es
    q = sess.query(TimelineIndex, EntityIndex).join(EntityIndex, EntityIndex.id == TimelineIndex.subject_id).filter(
        TimelineIndex.subject_type == "entity", EntityIndex.status != "archived")
    q = es._visible_read(q, EntityIndex, owner)
    if entity_kind:
        q = q.filter(EntityIndex.kind == entity_kind)
    if kind:
        q = q.filter(TimelineIndex.kind == kind)
    if start:
        q = q.filter(TimelineIndex.end_at >= start)
    if end:
        q = q.filter(TimelineIndex.start_at <= end)
    return live_rows(sess, q)
