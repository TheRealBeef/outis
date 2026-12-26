"""Saved memories as vault pages; source never read from file."""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import re
import shutil
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.vault import store as vs
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

ANY = object()

_PAGE_FIELDS = ("id", "text", "timestamp", "kind", "archived", "session_id", "owner")
# stored but unused, or derived on read: never copied to extra
_DROPPED_FIELDS = ("pinned", "category", "as_of")
_ROW_FIELDS = ("uses", "used", "source")

_ITEM_START = re.compile(r"^[-*+][ \t]+(.*)$")
_COMMENT = re.compile(r"\s*<!--\s*mem:([A-Za-z0-9][A-Za-z0-9._:-]{0,79})\s*((?:;[^>]*?)?)\s*-->\s*$")
_SAFE_SESSION = re.compile(r"^[A-Za-z0-9._:-]{1,120}$")
_SAFE_REF = re.compile(r"^[A-Za-z0-9._%+=@$:/!#&'*?^`{|}~-]{1,200}$")


def safe_ref(value: Any) -> str:
    """``value`` if safe as back link, else ""."""
    ref = str(value or "").strip()
    return ref if _SAFE_REF.match(ref) and "--" not in ref else ""

_PENDING: ContextVar[Optional[Dict[str, Dict[str, Any]]]] = ContextVar("vault_memories_pending", default=None)
_vector_store = None


class MemoryIndexUnavailable(RuntimeError):
    """Memory index unreadable (database error)."""


# ── page format ───────────────────────────────────────────────────────────

def is_memory_page(fm: Dict[str, Any]) -> bool:
    return str((fm or {}).get("type") or "").strip().lower() == "memory"


def facts_rel() -> str:
    """Atom page path: ``Memory/Facts.md``."""
    from src.constants import MEMORY_FACTS_PAGE, VAULT_MEMORY_FOLDER
    return f"{VAULT_MEMORY_FOLDER}/{MEMORY_FACTS_PAGE}.md"


def _kind(value: Any) -> str:
    from src.memory.context import clean_kind
    return clean_kind(value) or "fact"


def _date(ts: Any) -> str:
    try:
        ts = float(ts or 0)
    except (TypeError, ValueError):
        ts = 0
    if ts <= 0:
        return ""
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return ""


def _date_ts(value: str) -> Optional[float]:
    try:
        return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def _clean_text(text: Any) -> str:
    """Memory text fit for one list item."""
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("<!--", "<! --").replace("-->", "-- >")
    lines = [ln.rstrip() for ln in text.strip().split("\n")]
    return "\n".join(ln for ln in lines if ln.strip())


def _text_hash(text: str) -> str:
    try:
        return _text_hash_memo(text)
    except TypeError:
        return _text_hash_raw(text)


@functools.lru_cache(maxsize=65536)
def _text_hash_memo(text: str) -> str:
    return _text_hash_raw(text)


def _text_hash_raw(text) -> str:
    return hashlib.sha256(_clean_text(text).encode("utf-8")).hexdigest()


def derived_id(page_id: str, text: str) -> str:
    return "mem-" + hashlib.sha1(f"{page_id}\n{_clean_text(text)}".encode("utf-8")).hexdigest()[:24]


_RENDERED: Dict[str, str] = {}
_RENDER_KEYS = ("id", "text", "timestamp", "archived", "kind", "scope", "subject", "review_by", "session_id",
                "source_ref", "true_from", "true_until", "expires")


def render_item(entry: Dict[str, Any]) -> str:
    """List item (may span lines) for entry. Memo by the fields it reads (every save re-renders every atom to diff
    the Facts page)."""
    key = repr(tuple(entry.get(k) for k in _RENDER_KEYS))
    line = _RENDERED.get(key)
    if line is None:
        if len(_RENDERED) > 50000:
            _RENDERED.clear()
        line = _RENDERED[key] = _render_item(entry)
    return line


def _render_item(entry: Dict[str, Any]) -> str:
    text = _clean_text(entry.get("text"))
    lines = text.split("\n") if text else [""]
    meta = [f"mem:{entry['id']}"]
    date = _date(entry.get("timestamp"))
    if date:
        meta.append(f"saved:{date}")
    if entry.get("archived"):
        meta.append("archived")
    kind = _kind(entry.get("kind"))
    if kind != "fact":
        meta.append(f"kind:{kind}")
    from src.memory.context import clean_scope, clean_subject
    scope = clean_scope(entry.get("scope"))
    if scope and scope != "global":
        meta.append(f"scope:{scope}")
    subject = clean_subject(entry.get("subject"))
    if subject:
        meta.append(f"subject:{subject}")
    review = str(entry.get("review_by") or "").strip()
    if _date_ts(review) is not None:
        meta.append(f"review:{review}")
    expires = str(entry.get("expires") or "").strip()
    if _date_ts(expires) is not None:
        meta.append(f"expires:{expires}")
    from src.timeline import dates as tl_dates
    for key, word in (("true_from", "from"), ("true_until", "until")):
        when = tl_dates.clean_fuzzy(entry.get(key))
        if when:
            meta.append(f"{word}:{when}")
    session = str(entry.get("session_id") or "").strip()
    if session and _SAFE_SESSION.match(session):
        meta.append(f"session:{session}")
    ref = safe_ref(entry.get("source_ref"))
    if ref:
        meta.append(f"ref:{ref}")
    out = [f"- {lines[0]}"] + [f"  {ln.strip()}" for ln in lines[1:]]
    out[-1] = f"{out[-1]} <!-- {'; '.join(meta)} -->"
    return "\n".join(out)


def _code_mask(lines: List[str]) -> List[bool]:
    mask, fence = [], None
    for ln in lines:
        m = re.match(r"^\s*(```+|~~~+)", ln)
        if fence is None and m:
            fence = m.group(1)[0] * 3
            mask.append(True)
            continue
        if fence is not None:
            mask.append(True)
            if ln.strip().startswith(fence):
                fence = None
            continue
        mask.append(False)
    return mask


def parse_items(body: str, page_id: str = "") -> List[Dict[str, Any]]:
    """Page body's memory items in order, with line spans."""
    lines = (body or "").split("\n")
    code = _code_mask(lines)
    items: List[Dict[str, Any]] = []
    i = 0
    while i < len(lines):
        m = _ITEM_START.match(lines[i]) if not code[i] else None
        if not m:
            i += 1
            continue
        start = i
        parts = [m.group(1)]
        i += 1
        while i < len(lines) and not code[i] and lines[i].strip() and lines[i][:1] in (" ", "\t") \
                and not _ITEM_START.match(lines[i]):
            parts.append(lines[i].strip())
            i += 1
        raw = "\n".join(parts)
        item: Dict[str, Any] = {"start": start, "end": i, "archived": False,
                                "date": "", "session_id": None}
        cm = _COMMENT.search(raw)
        if cm:
            raw = raw[:cm.start()]
            item["id"] = cm.group(1)
            for opt in (cm.group(2) or "").split(";"):
                opt = opt.strip()
                if opt == "archived":
                    item["archived"] = True
                elif opt.startswith("kind:"):
                    item["kind"] = _kind(opt[5:])
                elif opt.startswith("scope:"):
                    from src.memory.context import clean_scope
                    scope = clean_scope(opt[6:])
                    if scope and scope != "global":
                        item["scope"] = scope
                elif opt.startswith("subject:"):
                    from src.memory.context import clean_subject
                    subject = clean_subject(opt[8:])
                    if subject:
                        item["subject"] = subject
                elif opt.startswith("saved:"):
                    item["date"] = opt[6:].strip()
                elif opt.startswith("review:"):
                    review = opt[7:].strip()
                    if _date_ts(review) is not None:
                        item["review_by"] = review
                elif opt.startswith("expires:"):
                    expires = opt[8:].strip()
                    if _date_ts(expires) is not None:
                        item["expires"] = expires
                elif opt.startswith("session:"):
                    sid = opt[8:].strip()
                    item["session_id"] = sid if _SAFE_SESSION.match(sid) else None
                elif opt.startswith("ref:"):
                    ref = safe_ref(opt[4:])
                    if ref:
                        item["source_ref"] = ref
                elif opt.startswith(("from:", "until:")):
                    from src.timeline import dates as tl_dates
                    word, _, value = opt.partition(":")
                    when = tl_dates.clean_fuzzy(value)
                    if when:
                        item["true_" + word] = when
        text = _clean_text(raw)
        if not text:
            continue
        item["text"] = text
        if not item.get("id"):
            item["id"] = derived_id(page_id, text)
            item["derived"] = True
        items.append(item)
    return items


def page_text(title: str, page_id: str, items: Iterable[str]) -> str:
    fm = vs.edit_frontmatter(None, {"id": page_id, "type": "memory", "title": title})
    body = f"# {title}\n\n" + "\n".join(items) + "\n"
    return vs.join_frontmatter(fm, body)


def rewrite_body(body: str, page_id: str, replace: Dict[str, str], remove: Iterable[str],
                 append: List[str]) -> str:
    """``body`` with items replaced / removed / appended."""
    remove = set(remove)
    lines = (body or "").split("\n")
    items = parse_items(body, page_id)
    out: List[str] = []
    cursor = 0
    last_item_end = None
    for it in items:
        out.extend(lines[cursor:it["start"]])
        if it["id"] in remove:
            pass
        elif it["id"] in replace:
            out.extend(replace[it["id"]].split("\n"))
            last_item_end = len(out)
        else:
            out.extend(lines[it["start"]:it["end"]])
            last_item_end = len(out)
        cursor = it["end"]
    out.extend(lines[cursor:])
    if append:
        add = [ln for item in append for ln in item.split("\n")]
        if last_item_end is None:
            while out and not out[-1].strip():
                out.pop()
            if out:
                out.append("")
            out.extend(add)
            out.append("")
        else:
            out[last_item_end:last_item_end] = add
    text = "\n".join(out)
    return text if text.endswith("\n") else text + "\n"


# ── tables / sessions ─────────────────────────────────────────────────────

def _ensure_tables(bind) -> None:
    from core import database
    database.ensure_tables(bind, database.MemoryIndex, database.VaultPage, database.VaultLink,
                           database.VaultDocLink)


def _session():
    sess = vs._default_session()
    try:
        _ensure_tables(sess)
    except Exception:
        sess.close()
        raise
    return sess


def _root_key() -> str:
    return str(vs.vault_root())


# ── trust ─────────────────────────────────────────────────────────────────

def _history():
    from src.vault import history as vault_history
    return vault_history


def _gate_exempt() -> frozenset:
    from src.memory.context import GATE_EXEMPT_SOURCES
    return GATE_EXEMPT_SOURCES


def cap_source(source: Any) -> str:
    """Recordable source; never user's during agent request."""
    from src.memory.context import agent_source
    source = str(source or "").strip().lower() or "unknown"
    if source in _gate_exempt() and _history().current().get("author") == "agent":
        return agent_source()
    return source


def _history_author(owner, page_id: str, file_hash: str) -> Optional[str]:
    """Author of version with this text ("restored" for restore / undo)."""
    try:
        vh = _history()
        with vh._db() as conn:
            row = conn.execute("SELECT author, op FROM vault_versions WHERE owner_dir=? AND page_id=? AND hash=? "
                               "ORDER BY id DESC LIMIT 1",
                               (vs.owner_dir_name(owner), page_id, file_hash)).fetchone()
        if row is None:
            return None
        return "restored" if row["op"] in ("restore", "undo") else row["author"]
    except Exception:
        return None


def _changed_source(owner, page_id: str, file_hash: str) -> str:
    """Source of page-side memory text, from who changed page."""
    from src.vault import trust as vault_trust
    cur = _history().current()
    author = cur.get("author") or "system"
    if author == "external":
        recorded = _history_author(owner, page_id, file_hash)
        if recorded and vault_trust.author_source(recorded) != "user":
            author = recorded
    source = vault_trust.author_source(author, cur.get("op"))
    if source == "agent":
        from src.memory.context import agent_source
        return agent_source()
    return source


@contextmanager
def _pending(values: Dict[str, Dict[str, Any]]):
    token = _PENDING.set(values)
    try:
        yield
    finally:
        _PENDING.reset(token)


# ── vectors ───────────────────────────────────────────────────────────────

def set_vector_store(store) -> None:
    """Memory vector store, synced with page text."""
    global _vector_store
    _vector_store = store


def _vector_sync(changed: List[Tuple[str, Optional[str]]]) -> None:
    store = _vector_store
    if store is None or not changed:
        return
    try:
        if not getattr(store, "initialized", False) or not getattr(store, "healthy", False):
            return
        for mid, text in changed:
            store.remove(mid)
            if text:
                store.add(mid, text)
    except Exception as exc:
        logger.debug("Memory vector sync failed: %s", exc)


# ── index hooks (called by vault_store) ───────────────────────────────────

def _next_seq(sess, root: str) -> int:
    from core.database import MemoryIndex
    from sqlalchemy import func
    cur = sess.query(func.max(MemoryIndex.seq)).filter(MemoryIndex.root == root).scalar()
    return int(cur or 0) + 1


def _still_on_other_page(row, memory_id: str) -> bool:
    """True when row's page still holds item (copy, not move)."""
    if not row.path:
        return False
    try:
        path = vs.confine(vs.owner_root(row.owner), row.path)
        return path.is_file() and f"mem:{memory_id}" in path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return False


_PRIOR_KEEP = 8
_ROW_ONLY_EXTRA = ("prior", "deleted", "unfolded")  # bookkeeping, never entry field
_ROW_KEPT_EXTRA = ("folded",)


def _prior_of(extra: Dict[str, Any], text_hash: str) -> Optional[Dict[str, Any]]:
    for p in extra.get("prior") or []:
        if isinstance(p, dict) and p.get("h") == text_hash:
            return p
    return None


def _remember_prior(extra: Dict[str, Any], text_hash: str, source: Any, created: Any) -> None:
    """Remember outgoing wording for restore."""
    prior = [p for p in (extra.get("prior") or []) if isinstance(p, dict) and p.get("h") != text_hash]
    prior.append({"h": text_hash, "s": source or None, "c": created})
    extra["prior"] = prior[-_PRIOR_KEEP:]


_INDEXED: Dict[Tuple[str, str, str], Tuple[Any, tuple]] = {}


_SIG_COLS = ("root", "owner", "page_id", "path", "category", "text", "text_hash", "source", "archived",
             "session_id", "extra", "created", "removed", "removed_at", "bare")
_SIG_BOOLS = frozenset({"archived", "removed", "bare"})


def _sig_of(values: Dict[str, Any]) -> tuple:
    return tuple(bool(values[c]) if c in _SIG_BOOLS else values[c] for c in _SIG_COLS)


def _row_sig(row) -> tuple:
    return _sig_of({c: getattr(row, c) for c in _SIG_COLS})


def _db_key(sess) -> str:
    try:
        return str(sess.get_bind().url)
    except Exception:
        return ""


def _unchanged_items(sess, page_id: str, items: List[Dict[str, Any]], rel: str, v_owner, root: str,
                     pending: Dict[str, Any]) -> set:
    db = _db_key(sess)
    """Ids whose item and row are as the last sync left them (column read, no row objects)."""
    from core.database import MemoryIndex
    first: Dict[str, str] = {}
    counts: Dict[str, int] = {}
    for it in items:
        counts[it["id"]] = counts.get(it["id"], 0) + 1
    for it in items:
        mid = it["id"]
        if counts[mid] == 1 and mid not in pending and (db, page_id, mid) in _INDEXED:
            first[mid] = repr(it)
    if not first:
        return set()
    cols = [getattr(MemoryIndex, c) for c in ("id",) + _SIG_COLS]
    out = set()
    for values in sess.query(*cols).filter(MemoryIndex.id.in_(list(first))).all():
        mid = values[0]
        sig = _sig_of(dict(zip(_SIG_COLS, values[1:])))
        if _INDEXED.get((db, page_id, mid)) == ((first[mid], rel, v_owner, root), sig):
            out.add(mid)
    return out


def on_indexed(sess, v_owner, page_id: str, rel: str, fm: Dict[str, Any], body: str, file_hash: str) -> None:
    """Sync memory page items' ``memory_index`` rows to file."""
    from core.database import MemoryIndex
    _ensure_tables(sess)
    root = _root_key()
    items = parse_items(body, page_id)
    pending = _PENDING.get() or {}
    restoring: Optional[bool] = _history().current().get("op") in ("restore", "undo")
    same = set() if restoring else _unchanged_items(sess, page_id, items, rel, v_owner, root, pending)
    db = _db_key(sess)
    ids = [it["id"] for it in items if it["id"] not in same]
    known = {r.id: r for r in sess.query(MemoryIndex).filter(MemoryIndex.id.in_(ids)).all()} if ids else {}
    change_src: Optional[str] = None
    seq = None
    seen: set = set()
    vec: List[Tuple[str, Optional[str]]] = []
    now = time.time()
    created_new = False
    for it in items:
        mid = it["id"]
        if mid in same and mid not in seen:
            seen.add(mid)
            continue
        row = known.get(mid)
        if row is not None and row.root != root:
            sess.delete(row)
            sess.flush()
            row = None
        clash = row is not None and mid not in pending and (
            (row.owner or None) != (v_owner or None)
            or (not row.removed and row.page_id not in (None, page_id) and _still_on_other_page(row, mid)))
        if mid in seen or clash:
            mid = derived_id(page_id, f"{it['text']}\n{len(seen)}")
            row = sess.get(MemoryIndex, mid)
        seen.add(mid)
        item_sig = (repr(it), rel, v_owner, root)
        if row is not None and mid not in pending and _INDEXED.get((db, page_id, mid)) == (item_sig, _row_sig(row)):
            if restoring is None:
                restoring = _history().current().get("op") in ("restore", "undo")
            if not restoring:
                continue
        th = _text_hash(it["text"])
        meta = pending.get(mid) or {}
        if row is None:
            if seq is None:
                seq = _next_seq(sess, root)
            else:
                seq += 1
            row = MemoryIndex(id=mid, root=root, owner=v_owner, seq=seq, uses=0)
            sess.add(row)
            created_new = created_new or seq
        try:
            extra = loads_or(row.extra, {})
        except ValueError:
            extra = {}
        if not isinstance(extra, dict):
            extra = {}
        if row.removed:
            extra.pop("folded", None)
            extra.pop("unfolded", None)
        prior_hit = None
        if restoring is None:
            restoring = _history().current().get("op") in ("restore", "undo")
        deleted = bool(extra.pop("deleted", False)) and bool(row.removed)
        if meta:
            source = meta.get("source") or "unknown"
        elif row.text_hash == th and row.source and (restoring or not deleted):
            source = row.source
        else:
            prior_hit = _prior_of(extra, th) if restoring else None
            if prior_hit is not None:
                source = prior_hit.get("s") or "restored"
            else:
                if change_src is None:
                    change_src = _changed_source(v_owner, page_id, file_hash)
                source = change_src
        if row.text_hash and row.text_hash != th:
            _remember_prior(extra, row.text_hash, row.source, row.created)
        if row.text_hash != th and not meta:
            vec.append((mid, it["text"]))
        row.root = root
        row.owner = v_owner
        row.page_id = page_id
        row.path = rel
        row.category = it.get("kind") or "fact"
        row.text = it["text"]
        row.text_hash = th
        row.source = source
        row.archived = bool(it["archived"])
        row.session_id = it.get("session_id")
        if it.get("review_by"):
            extra["review_by"] = it["review_by"]
        else:
            extra.pop("review_by", None)
        if it.get("source_ref"):
            extra["source_ref"] = it["source_ref"]
        else:
            extra.pop("source_ref", None)
        for key in ("scope", "subject", "true_from", "true_until", "expires"):
            if it.get(key):
                extra[key] = it[key]
            else:
                extra.pop(key, None)
        extra_json = json.dumps(extra, ensure_ascii=False, default=str, sort_keys=True) if extra else None
        if row.extra != extra_json:
            row.extra = extra_json
        if meta.get("created"):
            row.created = float(meta["created"])
        elif prior_hit is not None and prior_hit.get("c") is not None:
            row.created = float(prior_hit["c"])
        else:
            day = _date_ts(it.get("date") or "")
            if day is None:
                row.created = row.created or now
            elif row.created is None or _date(row.created) != it["date"]:
                row.created = day
        row.removed = False
        row.removed_at = None
        row.bare = bool(it.get("derived"))
        if len(_INDEXED) > 200000:
            _INDEXED.clear()
        _INDEXED[(db, page_id, mid)] = (item_sig, _row_sig(row))
    gone = [i for (i,) in sess.query(MemoryIndex.id).filter(
        MemoryIndex.root == root, MemoryIndex.page_id == page_id, MemoryIndex.removed.is_(False)).all()
        if i not in seen]
    stale = sess.query(MemoryIndex).filter(MemoryIndex.id.in_(gone)).all() if gone else []
    for row in stale:
        if row.id not in seen:
            row.removed = True
            row.removed_at = now
            if row.id not in pending:
                vec.append((row.id, None))
    try:
        from src.timeline import index as timeline_index
        timeline_index.sync_memory(sess, v_owner, page_id, items)
    except Exception as exc:
        logger.warning("Timeline index of memory page %s failed: %s", page_id, exc)
    sess.flush()
    _vector_sync(vec)
    if created_new:
        from src.trust import review as trust_review
        trust_review.memory_written(v_owner, first_seq=created_new)


def on_page_removed(sess, v_owner, page_id: str) -> None:
    """Memory page left vault: items become tombstones."""
    from core.database import MemoryIndex
    try:
        _ensure_tables(sess)
        now = time.time()
        rows = sess.query(MemoryIndex).filter(MemoryIndex.root == _root_key(), MemoryIndex.page_id == page_id,
                                              MemoryIndex.removed.is_(False)).all()
        for row in rows:
            row.removed = True
            row.removed_at = now
        sess.flush()
        _vector_sync([(r.id, None) for r in rows])
    except Exception as exc:
        logger.warning("Memory index removal for page %s failed: %s", page_id, exc)


def prune_tombstones(sess, now: Optional[float] = None) -> int:
    from core.database import MemoryIndex
    from src.constants import VAULT_MEMORY_TOMBSTONE_DAYS
    now = time.time() if now is None else now
    cutoff = now - VAULT_MEMORY_TOMBSTONE_DAYS * 86400
    return sess.query(MemoryIndex).filter(MemoryIndex.removed.is_(True), MemoryIndex.removed_at < cutoff) \
        .delete(synchronize_session=False)


# ── reading ───────────────────────────────────────────────────────────────

def entry_from_row(row) -> Dict[str, Any]:
    entry: Dict[str, Any] = {}
    try:
        extra = loads_or(row.extra, {})
        if isinstance(extra, dict):
            entry.update({k: v for k, v in extra.items() if k not in _ROW_ONLY_EXTRA})
    except ValueError:
        pass
    entry.update({
        "id": row.id,
        "text": row.text,
        "timestamp": int(row.created or 0),
        "source": row.source or "unknown",
        "kind": _kind(row.category),
        "as_of": _date(row.created),
        "uses": int(row.uses or 0),
        "used": int(getattr(row, "used", 0) or 0),
    })
    if row.owner:
        entry["owner"] = row.owner
    if row.archived:
        entry["archived"] = True
    if row.session_id:
        entry["session_id"] = row.session_id
    return entry


def load(owner: Any = ANY) -> List[Dict[str, Any]]:
    """All ``owner`` memories, oldest first, from index."""
    from core.database import MemoryIndex
    try:
        sess = _session()
    except Exception as exc:
        raise MemoryIndexUnavailable(str(exc)) from exc
    try:
        from sqlalchemy import select
        t = MemoryIndex.__table__
        q = select(t).where(t.c.root == _root_key(), t.c.removed.is_(False))
        if owner is not ANY:
            q = q.where(t.c.owner.is_(None)) if not owner else q.where(t.c.owner == owner)
        return [entry_from_row(r) for r in sess.execute(q.order_by(t.c.seq.asc(), t.c.created.asc()))]
    except Exception as exc:
        raise MemoryIndexUnavailable(str(exc)) from exc
    finally:
        sess.close()


def count(owner: Any = ANY) -> int:
    """Live memories of ``owner``, counted in SQL."""
    from sqlalchemy import func
    from core.database import MemoryIndex
    try:
        sess = _session()
    except Exception as exc:
        raise MemoryIndexUnavailable(str(exc)) from exc
    try:
        q = sess.query(func.count(MemoryIndex.id)).filter(MemoryIndex.root == _root_key(),
                                                          MemoryIndex.removed.is_(False))
        if owner is not ANY:
            q = q.filter(MemoryIndex.owner.is_(None)) if not owner else q.filter(MemoryIndex.owner == owner)
        return int(q.scalar() or 0)
    except Exception as exc:
        raise MemoryIndexUnavailable(str(exc)) from exc
    finally:
        sess.close()


def page_of(memory_id: str) -> Optional[Dict[str, Any]]:
    """``{path, page_id, owner}`` of memory's page ("Open as page")."""
    from core.database import MemoryIndex
    sess = _session()
    try:
        row = sess.get(MemoryIndex, memory_id)
        if row is None or row.removed or row.root != _root_key():
            return None
        return {"path": row.path, "page_id": row.page_id, "owner": row.owner}
    finally:
        sess.close()


# ── writing ───────────────────────────────────────────────────────────────

def _owner_key(owner: Any) -> Optional[str]:
    owner = str(owner or "").strip()
    return owner or None


def _memory_pages(sess, owner) -> List[Tuple[Any, Dict[str, Any]]]:
    """(VaultPage row, frontmatter) of owner's existing memory pages."""
    from core.database import VaultPage
    root = vs.owner_root(owner)
    out = []
    for p in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all():
        try:
            fm = loads_or(p.frontmatter, {})
        except ValueError:
            continue
        if not is_memory_page(fm):
            continue
        try:
            if vs.confine(root, p.path).is_file():
                out.append((p, fm))
        except vs.VaultError:
            continue
    out.sort(key=lambda pf: pf[0].path)
    return out


_ROW_RENDERED: Dict[Any, str] = {}


def _render_row(row) -> str:
    """Memo by the row fields rendering reads."""
    key = (row.id, row.text, row.created, row.archived, row.category, row.extra, row.session_id)
    line = _ROW_RENDERED.get(key)
    if line is None:
        if len(_ROW_RENDERED) > 50000:
            _ROW_RENDERED.clear()
        line = _ROW_RENDERED[key] = render_item(entry_from_row(row))
    return line


class _PagePlan:
    def __init__(self, owner, rel: str, page_id: str, title: str, exists: bool):
        self.owner, self.rel, self.page_id = owner, rel, page_id
        self.title, self.exists = title, exists
        self.replace: Dict[str, str] = {}
        self.remove: List[str] = []
        self.append: List[str] = []

    def dirty(self) -> bool:
        return bool(self.replace or self.remove or self.append)


def _target_page(sess, owner, plans: Dict[Tuple, _PagePlan]) -> _PagePlan:
    """Owner's Facts page for a new atom (created if needed)."""
    from src.constants import MEMORY_FACTS_PAGE
    rel = facts_rel()
    key = (owner, rel)
    if key in plans:
        return plans[key]
    from core.database import VaultPage
    for page in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).filter(VaultPage.path == rel).all():
        try:
            fm = loads_or(page.frontmatter, {})
        except ValueError:
            continue
        try:
            on_disk = vs.confine(vs.owner_root(owner), page.path).is_file()
        except vs.VaultError:
            on_disk = False
        if is_memory_page(fm) and on_disk:
            plans[key] = _PagePlan(owner, page.path, page.id, page.title, True)
            return plans[key]
    root = vs.owner_root(owner, create=True)
    path = vs.confine(root, rel)
    exists = path.is_file()
    page_id = str(uuid.uuid4())
    if exists:
        fm = vs.parse_frontmatter(vs.split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))[0])
        page_id = str(fm.get("id") or "").strip() or page_id
    plans[key] = _PagePlan(owner, rel, page_id, MEMORY_FACTS_PAGE, exists)
    return plans[key]


def _commit_page(sess, plan: _PagePlan) -> None:
    root = vs.owner_root(plan.owner, create=True)
    path = vs.confine(root, plan.rel)
    if plan.exists and path.is_file():
        text = path.read_text(encoding="utf-8", errors="replace")
        fm_text, body = vs.split_frontmatter(text)
        fm = vs.parse_frontmatter(fm_text)
        page_id = str(fm.get("id") or "").strip() or plan.page_id
        new_body = rewrite_body(body, page_id, plan.replace, plan.remove, plan.append)
        new_fm = vs.edit_frontmatter(fm_text, {"id": page_id}) if fm.get("id") != page_id else fm_text
        new_text = vs.join_frontmatter(new_fm, new_body) if new_fm is not None else new_body
        if new_text == text:
            return
    else:
        page_id = plan.page_id
        new_text = page_text(plan.title, page_id, plan.append)
    path.parent.mkdir(parents=True, exist_ok=True)
    vs._atomic_write(path, new_text)
    data = path.read_bytes()
    vs._ingest(sess, plan.owner, root, path, data.decode("utf-8", errors="replace"), data, page_id=page_id)


def apply(entries: List[Dict[str, Any]]) -> None:
    """Make pages hold exactly ``entries`` (all owners)."""
    from core.database import MemoryIndex
    root_key = _root_key()
    desired: Dict[str, Dict[str, Any]] = {}
    for e in entries:
        if isinstance(e, dict) and e.get("id") and _clean_text(e.get("text")):
            desired[str(e["id"])] = e
    with vs._LOCK:
        try:
            sess = _session()
        except Exception as exc:
            raise MemoryIndexUnavailable(str(exc)) from exc
        try:
            current = {r.id: r for r in sess.query(MemoryIndex).filter(MemoryIndex.root == root_key,
                                                                       MemoryIndex.removed.is_(False)).all()}
            plans: Dict[Tuple, _PagePlan] = {}
            pending: Dict[str, Dict[str, Any]] = {}

            def plan_for(row) -> _PagePlan:
                key = (row.owner, row.path)
                if key not in plans:
                    plans[key] = _PagePlan(row.owner, row.path, row.page_id, Path(row.path).stem, True)
                return plans[key]

            for mid, row in current.items():
                if mid not in desired:
                    plan_for(row).remove.append(mid)
            for mid, e in desired.items():
                owner = _owner_key(e.get("owner"))
                row = current.get(mid)
                line = render_item({**e, "id": mid})
                text_changed = row is None or row.text_hash != _text_hash(e.get("text"))
                stays = row is not None and (row.owner or None) == owner and bool(row.path)
                if row is not None and stays:
                    if row.bare or _render_row(row) != line:
                        plan_for(row).replace[mid] = line
                else:
                    if row is not None:
                        plan_for(row).remove.append(mid)
                        if not text_changed:
                            pending[mid] = {"source": row.source or cap_source(e.get("source")),
                                            "created": e.get("timestamp") or row.created}
                    _target_page(sess, owner, plans).append.append(line)
                if mid in pending:
                    pass
                elif text_changed or row is None:
                    pending[mid] = {"source": cap_source(e.get("source")), "created": e.get("timestamp")}
                elif row is not None and e.get("timestamp") and int(row.created or 0) != int(e["timestamp"]):
                    pending[mid] = {"source": row.source or cap_source(e.get("source")),
                                    "created": e.get("timestamp")}
            with _pending(pending):
                for plan in plans.values():
                    if plan.dirty():
                        _commit_page(sess, plan)
            sess.flush()
            for mid, e in desired.items():
                row = sess.get(MemoryIndex, mid)
                if row is None:
                    continue
                extra = {k: v for k, v in e.items() if k not in _PAGE_FIELDS + _ROW_FIELDS + _ROW_ONLY_EXTRA + _DROPPED_FIELDS}
                try:
                    had = json.loads(row.extra or "{}")
                except ValueError:
                    had = {}
                if isinstance(had, dict):
                    for key in ("prior", *_ROW_KEPT_EXTRA):
                        if had.get(key):
                            extra[key] = had[key]
                extra_json = json.dumps(extra, ensure_ascii=False, default=str, sort_keys=True) if extra else None
                if row.extra != extra_json:
                    row.extra = extra_json
                try:
                    uses = int(e.get("uses") or 0)
                except (TypeError, ValueError):
                    uses = 0
                if int(row.uses or 0) != uses:
                    row.uses = uses
                try:
                    used = int(e.get("used") or 0)
                except (TypeError, ValueError):
                    used = 0
                if int(row.used or 0) != used:
                    row.used = used
                from src.memory.context import USER_ONLY_SOURCES
                want = str(e.get("source") or "").strip().lower()
                if (want in USER_ONLY_SOURCES and row.source != want
                        and _history().current().get("author") != "agent"):
                    row.source = want
            gone = [mid for mid in current if mid not in desired]
            now = time.time()
            for row in (sess.query(MemoryIndex).filter(MemoryIndex.id.in_(gone)).all() if gone else []):
                try:
                    extra = json.loads(row.extra or "{}")
                except ValueError:
                    extra = {}
                if not isinstance(extra, dict):
                    extra = {}
                extra["deleted"] = True
                row.extra = json.dumps(extra, ensure_ascii=False, default=str, sort_keys=True)
                if not row.removed:
                    row.removed = True
                    row.removed_at = now
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()


def move_to_facts(changes: Dict[str, Dict[str, Any]]) -> List[str]:
    """Items ``{id: field overrides (kind / scope / subject)}`` moved from their page to the owner's
    Facts page; id, source, saved date, uses / used and row extras kept. Returns the moved ids."""
    from core.database import MemoryIndex
    moved: List[str] = []
    with vs._LOCK:
        sess = _session()
        try:
            rows = {r.id: r for r in sess.query(MemoryIndex).filter(
                MemoryIndex.root == _root_key(), MemoryIndex.removed.is_(False),
                MemoryIndex.id.in_(list(changes))).all()} if changes else {}
            plans: Dict[Tuple, _PagePlan] = {}
            pending: Dict[str, Dict[str, Any]] = {}
            for mid, over in changes.items():
                row = rows.get(mid)
                if row is None or not row.path or row.path == facts_rel():
                    continue
                key = (row.owner, row.path)
                if key not in plans:
                    plans[key] = _PagePlan(row.owner, row.path, row.page_id, Path(row.path).stem, True)
                plans[key].remove.append(mid)
                entry = {**entry_from_row(row), **{k: v for k, v in (over or {}).items() if v is not None}}
                _target_page(sess, row.owner, plans).append.append(render_item(entry))
                pending[mid] = {"source": row.source or "unknown", "created": row.created}
                moved.append(mid)
            with _pending(pending):
                for plan in plans.values():
                    if plan.dirty():
                        _commit_page(sess, plan)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    return moved


def set_source(memory_id: str, source: str) -> bool:
    """Set memory trust source on index row. Trust routes only."""
    from core.database import MemoryIndex
    with vs._LOCK:
        sess = _session()
        try:
            row = sess.get(MemoryIndex, str(memory_id or ""))
            if row is None or row.removed:
                return False
            row.source = str(source or "unknown")[:40]
            sess.commit()
            return True
        finally:
            sess.close()


def bump_uses(ids: Iterable[str]) -> None:
    """``uses`` += 1 (index only; no page write)."""
    from core.database import MemoryIndex
    ids = [str(i) for i in ids if i]
    if not ids:
        return
    sess = _session()
    try:
        for row in sess.query(MemoryIndex).filter(MemoryIndex.root == _root_key(), MemoryIndex.id.in_(ids)).all():
            row.uses = int(row.uses or 0) + 1
        sess.commit()
    finally:
        sess.close()


def bump_used(ids: Iterable[str]) -> None:
    """``used`` += 1 (index only); caller counts once per turn."""
    from core.database import MemoryIndex
    ids = [str(i) for i in ids if i]
    if not ids:
        return
    sess = _session()
    try:
        for row in sess.query(MemoryIndex).filter(MemoryIndex.root == _root_key(), MemoryIndex.id.in_(ids)).all():
            row.used = int(row.used or 0) + 1
        sess.commit()
    finally:
        sess.close()


def rescan() -> None:
    """Read in memory pages changed outside (vault scan)."""
    vs.scan_all()


def kinds(owner: Any) -> List[Dict[str, Any]]:
    """Owner's live atoms per kind ``[{kind, count}]`` in MEMORY_KINDS order."""
    from core.database import MemoryIndex
    from sqlalchemy import func
    from src.constants import MEMORY_KINDS
    owner = _owner_key(owner)
    counts = {k: 0 for k in MEMORY_KINDS}
    sess = _session()
    try:
        q = sess.query(MemoryIndex.category, func.count(MemoryIndex.id)).filter(
            MemoryIndex.root == _root_key(), MemoryIndex.removed.is_(False))
        q = q.filter(MemoryIndex.owner.is_(None)) if not owner else q.filter(MemoryIndex.owner == owner)
        for kind, n in q.group_by(MemoryIndex.category).all():
            counts[_kind(kind)] += int(n or 0)
    finally:
        sess.close()
    return [{"kind": k, "count": counts[k]} for k in MEMORY_KINDS]


def mark_folded(memory_id: str, page_id: str, anchor: str, prior: str = "") -> None:
    """Record where a removed atom went (``extra.folded``; ``prior`` = the line a resolve replaced, put back
    when this atom's line is deleted)."""
    from core.database import MemoryIndex
    with vs._LOCK:
        sess = _session()
        try:
            row = sess.get(MemoryIndex, str(memory_id or ""))
            if row is None:
                return
            try:
                extra = loads_or(row.extra, {})
            except ValueError:
                extra = {}
            if not isinstance(extra, dict):
                extra = {}
            extra.pop("deleted", None)
            extra.pop("unfolded", None)
            extra["folded"] = {"page": page_id, "anchor": anchor, **({"prior": prior} if prior else {})}
            row.extra = json.dumps(extra, ensure_ascii=False, default=str, sort_keys=True)
            sess.commit()
        finally:
            sess.close()


def wipe() -> int:
    """Admin wipe: memory pages to trash, index cleared. Returns count."""
    from core.database import MemoryIndex
    from src.constants import VAULT_TRASH_FOLDER
    moved = 0
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    with vs._LOCK:
        for _owner, root in vs.known_owner_roots():
            dest = root / VAULT_TRASH_FOLDER / f"wipe-memory-{stamp}"
            for path in list(vs._iter_md(root)):
                if not vs._is_memory_file(path):
                    continue
                target = dest / path.relative_to(root)
                target.parent.mkdir(parents=True, exist_ok=True)
                data = path.read_bytes()
                shutil.move(str(path), str(target))
                _history().record_delete(path, data)
                moved += 1
        sess = _session()
        try:
            sess.query(MemoryIndex).filter(MemoryIndex.root == _root_key()).delete(synchronize_session=False)
            sess.commit()
        finally:
            sess.close()
    try:
        vs.scan_all()
    except Exception as exc:
        logger.warning("Vault scan after the memory wipe failed: %s", exc)
    return moved


def maintain() -> None:
    """Sync-loop upkeep: drop old tombstones."""
    sess = _session()
    try:
        if prune_tombstones(sess):
            sess.commit()
    finally:
        sess.close()
