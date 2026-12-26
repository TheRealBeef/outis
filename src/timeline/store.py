"""The one Timeline read / write path (routes, ``manage_timeline``, the extractor, Organise).

Subjects: ``{"type": entity|project|page|memory, "id": ...}`` (a page may be named by id or path). Page entries
are ``## Timeline`` lines written through the vault write path (page history = undo; the caller's vault actor
is the author); a memory's from / until go through the memory store. Writes return the public entry.
"""
from __future__ import annotations

import json
import logging
import threading
import zlib
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

from src.timeline import dates, derive, index as tl_index, page as tl_page, rollup

logger = logging.getLogger(__name__)

_FIELDS = ("kind", "when", "end", "approx", "rel", "status", "text", "source", "confirmed", "trusted")


class TimelineError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class Subject:
    type: str
    id: str
    title: str = ""
    v_owner: Optional[str] = None
    page: Optional[Dict[str, Any]] = None
    writable: bool = True
    data: Dict[str, Any] = field(default_factory=dict)

    def public(self) -> Dict[str, Any]:
        return {"type": self.type, "id": self.id, "title": self.title, "writable": self.writable,
                "page": {"id": self.page["id"], "path": self.page["path"]} if self.page else None}


# ── subjects ──────────────────────────────────────────────────────────────

def _subject_parts(subject: Any) -> Tuple[str, str]:
    from src.constants import TIMELINE_SUBJECT_TYPES
    if isinstance(subject, Subject):
        return subject.type, subject.id
    if isinstance(subject, dict):
        stype, sid = subject.get("type"), subject.get("id") or subject.get("ref")
    elif isinstance(subject, (tuple, list)) and len(subject) == 2:
        stype, sid = subject
    else:
        raise TimelineError("subject: {type, id}")
    stype, sid = str(stype or "").strip().lower(), str(sid or "").strip()
    if stype not in TIMELINE_SUBJECT_TYPES:
        raise TimelineError(f"subject type: one of {', '.join(TIMELINE_SUBJECT_TYPES)}")
    if not sid:
        raise TimelineError("subject id missing")
    return stype, sid


def _page_info(sess, row) -> Dict[str, Any]:
    def _j(value, default):
        try:
            out = json.loads(value) if value else default
        except ValueError:
            out = default
        return out if isinstance(out, type(default)) else default
    return {"id": row.id, "path": row.path, "title": row.title or "", "aliases": _j(row.aliases, []),
            "frontmatter": _j(row.frontmatter, {}), "open_items": _j(row.open_items, []), "hash": row.hash}


def _page_by(v_owner, *, page_id: Optional[str] = None, path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    from core.database import VaultPage
    from src.vault import store as vs
    sess = vs._default_session()
    try:
        q = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, v_owner or None)
        row = q.filter(VaultPage.id == page_id).first() if page_id else q.filter(VaultPage.path == path).first()
        return _page_info(sess, row) if row is not None else None
    finally:
        sess.close()


def resolve(owner, subject: Any, *, write: bool = False) -> Subject:
    """The subject as ``owner`` may see it (404 otherwise); ``write``: as they may change it."""
    stype, sid = _subject_parts(subject)
    return {"entity": _entity, "project": _project, "page": _page, "memory": _memory}[stype](owner, sid, write)


def _entity(owner, sid: str, write: bool) -> Subject:
    from src.entities import store as es, vault_entities as ve
    norm = es.norm_owner(owner)
    with es._session() as db:
        try:
            row = es._get_row(db, norm, sid, write=False)
        except es.EntityError:
            raise TimelineError("Entity not found.", 404)
        try:
            es._get_row(db, norm, sid, write=True)
            writable = True
        except es.EntityError:
            writable = False
        ent = es.entity_dict(row)
        v_owner = ve.vault_owner(row.owner)
    if write and not writable:
        raise TimelineError("This entity is read-only for you.", 403)
    page = _page_by(v_owner, page_id=sid)
    return Subject("entity", sid, ent.get("name") or "", v_owner, page, writable, ent)


def _project(owner, sid: str, write: bool) -> Subject:
    from src.projects import store as projects
    from src.vault import library
    try:
        proj = projects.get(owner, sid, detail=False)
    except projects.ProjectError:
        raise TimelineError("Project not found.", 404)
    writable = proj.get("status") in (None, "active")
    if write and not writable:
        raise TimelineError("This project is archived (read-only). Restore it first.", 409)
    v_owner = owner or None
    rel = library.project_pages(owner).get(sid)
    page = _page_by(v_owner, path=rel) if rel else None
    if page is None and write:
        made = library.ensure_project_page(owner, sid, proj.get("name") or "")
        page = _page_by(v_owner, page_id=made["id"]) if made else None
        if page is None:
            raise TimelineError("The project has no page to hold its Timeline.", 409)
    return Subject("project", sid, proj.get("name") or "", v_owner, page, writable, proj)


def _page(owner, sid: str, write: bool) -> Subject:
    v_owner = owner or None
    page = _page_by(v_owner, page_id=sid)
    if page is None and ("/" in sid or sid.lower().endswith(".md")):
        rel = sid if sid.lower().endswith(".md") else sid + ".md"
        page = _page_by(v_owner, path=rel)
    if page is None:
        raise TimelineError("Page not found.", 404)
    return Subject("page", page["id"], page["title"], v_owner, page, True, {})


def _memory(owner, sid: str, write: bool) -> Subject:
    from core.database import MemoryIndex
    from src.vault import store as vs
    sess = vs._default_session()
    try:
        row = sess.get(MemoryIndex, sid)
        if row is None or row.removed or str(row.owner or "") != str(owner or ""):
            raise TimelineError("Memory not found.", 404)
        try:
            extra = json.loads(row.extra or "{}") or {}
        except ValueError:
            extra = {}
        data = {"text": row.text, "source": row.source or "", "page_id": row.page_id,
                "true_from": extra.get("true_from"), "true_until": extra.get("true_until")}
    finally:
        sess.close()
    return Subject("memory", sid, " ".join(str(data["text"] or "").split())[:120], owner or None, None, True, data)


# ── entries ───────────────────────────────────────────────────────────────

def clean_entry(entry: Dict[str, Any], *, base: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Validated entry (``base`` + ``entry``); TimelineError on a bad field."""
    from src.constants import TIMELINE_KINDS, TIMELINE_RELS, TIMELINE_STATUS_KINDS, TIMELINE_STATUSES
    if not isinstance(entry, dict):
        raise TimelineError("entry: an object")
    out = dict(base or {})
    out.update({k: entry[k] for k in _FIELDS if k in entry})
    kind = str(out.get("kind") or "event").strip().lower()
    if kind not in TIMELINE_KINDS:
        raise TimelineError(f"kind: one of {', '.join(TIMELINE_KINDS)}")
    when = dates.normalise(out.get("when"))
    if not when:
        raise TimelineError("when: YYYY, YYYY-Qn, YYYY-MM or YYYY-MM-DD")
    end = None
    if out.get("end"):
        end = dates.normalise(out.get("end"))
        if not end:
            raise TimelineError("end: YYYY, YYYY-Qn, YYYY-MM or YYYY-MM-DD")
        if dates.parse(end)[1] < dates.parse(when)[0]:
            raise TimelineError("end is before when")
    rel = str(out.get("rel") or "at").strip().lower()
    if rel not in TIMELINE_RELS:
        raise TimelineError(f"rel: one of {', '.join(TIMELINE_RELS)}")
    status = out.get("status") or None
    if kind in TIMELINE_STATUS_KINDS:
        status = str(status or "open").strip().lower()
        if status not in TIMELINE_STATUSES:
            raise TimelineError(f"status: one of {', '.join(TIMELINE_STATUSES)}")
    elif status not in (None, "", "open"):
        raise TimelineError("status is for goals and deadlines")
    else:
        status = None
    text = tl_page.clean_text(out.get("text"))
    if not text:
        raise TimelineError("text missing")
    return {**out, "kind": kind, "when": when, "end": end, "approx": bool(out.get("approx")), "rel": rel,
            "status": status, "text": text, "source": str(out.get("source") or "").strip()[:300],
            "confirmed": bool(out.get("confirmed")), "trusted": out.get("trusted") is not False}


def _norm_text(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


_YOU_SOURCES = frozenset({"you", "user", "approved", "contacts"})
_SOURCE_WORDS = {"question": "your answer", "auto": "a chat", "auto_outside": "a chat", "agent": "the assistant",
                 "ai_agent": "the assistant", "ai_agent_clean": "the assistant",
                 "ai_agent_outside": "the assistant", "learned": "the assistant", "lookout": "Lookout",
                 "organise": "Tidy", "system": "Outis", "restored": "a restore", "import": "an import",
                 "merge": "a merge"}
_REF_WORDS = {"chat": ("chat", "a chat"), "email": ("email", "an email"), "wiki": ("page", "a wiki page"),
              "note": ("page", "a wiki page"), "task": ("task", "a task"), "event": ("event", "a calendar event"),
              "memory": ("memory", "a memory"), "doc": ("document", "a document"),
              "research": ("research", "a research run"), "automation": ("automation", "an automation"),
              "organise": ("Tidy", "Tidy"), "import": ("import", "an import")}


def source_label(src: Any, titles: Optional[Dict[str, str]] = None) -> str:
    """Lowercase words for "from …": ``you``, ``a chat``, ``chat 'Trip'``, ``Tidy`` ('' when no source)."""
    from src.entities import provenance
    ref = provenance.bare_ref(src)
    if not ref:
        return ""
    kind, sep, rest = ref.partition(":")
    kind = kind.strip().lower()
    if kind in _YOU_SOURCES:
        return "you"
    if not sep or not rest:
        return _SOURCE_WORDS.get(kind) or _REF_WORDS.get(kind, ("", ""))[1] or kind.replace("_", " ")
    word, vague = _REF_WORDS.get(kind, ("", ""))
    if not word:
        return _SOURCE_WORDS.get(kind) or kind.replace("_", " ")
    title = (titles or {}).get(ref) or ""
    if not title and kind in ("wiki", "note") and rest.lower().endswith(".md"):
        title = rest.rsplit("/", 1)[-1][:-3]
    return f"{word} '{title}'" if title and word != vague else vague


def _labels(entries: List[Dict[str, Any]]) -> None:
    """Add ``label``, ``start``, ``source_label`` in place."""
    from src.entities import provenance
    titles = provenance._titles([provenance.bare_ref(e.get("source")) for e in entries])
    for e in entries:
        e["label"] = dates.label(e)
        try:
            e["start"], e["end_at"], e["precision"] = dates.span(e["when"], e.get("end"))
        except ValueError:
            e["start"], e["end_at"], e["precision"] = "", "", ""
        e["source_label"] = source_label(e.get("source"), titles)


def public(entry: Dict[str, Any], *, origin: str = "stored", editable: bool = True) -> Dict[str, Any]:
    out = {k: entry.get(k) for k in ("id", *_FIELDS)}
    out.update(origin=origin, editable=editable, basis=entry.get("basis") or "page", link=entry.get("link"))
    _labels([out])
    return out


# ── page writes ───────────────────────────────────────────────────────────

_EDIT_LOCKS: Tuple[threading.Lock, ...] = ()


def _edit_lock(v_owner: Optional[str], rel: str) -> threading.Lock:
    """One page's Timeline edits (user, agent, Tidy) read-change-save one at a time in this process."""
    global _EDIT_LOCKS
    from src.constants import TIMELINE_EDIT_LOCKS
    if not _EDIT_LOCKS:
        _EDIT_LOCKS = tuple(threading.Lock() for _ in range(TIMELINE_EDIT_LOCKS))
    return _EDIT_LOCKS[zlib.crc32(f"{v_owner or ''}\n{rel}".encode("utf-8")) % len(_EDIT_LOCKS)]


def _edit_page(subject: Subject, change) -> Any:
    """Apply ``change(body) -> (new body, result)`` to the subject's page; edits of one page queue on its lock,
    a save raced by an outside write (editor, sync) is read and tried again."""
    from src.constants import TIMELINE_EDIT_TRIES
    from src.vault import editor as vault_editor, store as vs
    from core.exceptions import VaultError
    if not subject.page:
        raise TimelineError("No page holds this Timeline.", 409)
    rel = subject.page["path"]
    with _edit_lock(subject.v_owner, rel):
        for attempt in range(TIMELINE_EDIT_TRIES):
            try:
                path = vs.confine(vs.owner_root(subject.v_owner), rel)
                data = path.read_bytes()
            except (OSError, VaultError):
                raise TimelineError("Page not found.", 404)
            body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))[1]
            new_body, result = change(body)
            if new_body == body:
                return result
            try:
                vault_editor.save_page(subject.v_owner, rel, body=new_body, base_hash=vs._hash(data), view=False)
                return result
            except vs.VaultConflict:
                if attempt == TIMELINE_EDIT_TRIES - 1:
                    raise TimelineError("The page changed meanwhile; try again.", 409)
            except VaultError as e:
                raise TimelineError(str(e), 403)
    return None


def add(owner, subject: Any, entry: Dict[str, Any], *, source: str, confirmed: bool,
        trusted: Optional[bool] = None) -> Dict[str, Any]:
    """New entry on the subject (``added`` False = same kind / date / text already there, nothing changed)."""
    subj = subject if isinstance(subject, Subject) else resolve(owner, subject, write=True)
    if not subj.writable:
        raise TimelineError("This Timeline is read-only for you.", 403)
    fresh = clean_entry({**entry, "source": source, "confirmed": confirmed,
                         **({"trusted": trusted} if trusted is not None else {})})
    if subj.type == "memory":
        return _memory_write(owner, subj, fresh, added=True)

    def change(body):
        for old in tl_page.parse(body, subj.page["id"]):
            if old["kind"] == fresh["kind"] and old["when"] == fresh["when"] \
                    and _norm_text(old["text"]) == _norm_text(fresh["text"]):
                return body, {**public(old), "added": False}
        new = {**fresh, "id": _fresh_id(body, subj.page["id"])}
        return tl_page.add(body, new), {**public(new), "added": True}
    return _edit_page(subj, change)


def _fresh_id(body: str, page_id: str) -> str:
    taken = {e["id"] for e in tl_page.parse(body, page_id)}
    while True:
        tl = tl_page.new_id()
        if tl not in taken:
            return tl


def _locate(owner, tl_id: str) -> Tuple[Subject, Optional[Any]]:
    """(subject, index row) of an entry ``owner`` may change; 404 when none."""
    from core.database import TimelineIndex
    from src.vault import store as vs
    tl_id = str(tl_id or "").strip()
    if tl_id.startswith("mem:"):
        return resolve(owner, {"type": "memory", "id": tl_id[4:]}, write=True), None
    sess = vs._default_session()
    try:
        tl_index._ensure(sess)
        rows = tl_index.live_rows(sess, sess.query(TimelineIndex).filter(
            TimelineIndex.tl == tl_id, TimelineIndex.subject_type != "memory")).all()
        rows = [(r.subject_type, r.subject_id, r.page_id) for r in rows]
    finally:
        sess.close()
    for stype, sid, page_id in rows:
        try:
            subj = resolve(owner, {"type": stype, "id": sid if stype != "page" else page_id}, write=True)
        except TimelineError:
            continue
        if subj.page and subj.page["id"] == page_id:
            return subj, page_id
    raise TimelineError("Timeline entry not found.", 404)


def get_entry(owner, tl_id: str) -> Dict[str, Any]:
    """One stored page entry ``owner`` may change, with ``subject`` (public) and ``precision``; TimelineError 404
    when none (memory dates are not entries of a page)."""
    from core.database import TimelineIndex
    from src.vault import store as vs
    subj, page_id = _locate(owner, tl_id)
    if subj.type == "memory" or not page_id:
        raise TimelineError("A memory's dates are not a page entry.", 404)
    sess = vs._default_session()
    try:
        row = sess.query(TimelineIndex).filter(TimelineIndex.tl == str(tl_id).strip(),
                                               TimelineIndex.page_id == page_id).first()
        out = derive.row_entry(row) if row is not None else None
    finally:
        sess.close()
    if out is None:
        raise TimelineError("Timeline entry not found.", 404)
    _labels([out])
    out["subject"] = subj.public()
    return out


def update(owner, tl_id: str, **fields) -> Dict[str, Any]:
    """Change fields of a stored entry (kind, when, end, approx, rel, status, text, source, confirmed, trusted)."""
    subj, _ = _locate(owner, tl_id)
    if subj.type == "memory":
        return _memory_write(owner, subj, fields, added=False)

    def change(body):
        old = tl_page.find(body, tl_id, subj.page["id"])
        if old is None:
            raise TimelineError("Timeline entry not found.", 404)
        new = {**clean_entry(fields, base=old), "id": old["id"]}
        return tl_page.replace(body, tl_id, new, subj.page["id"]), public(new)
    return _edit_page(subj, change)


def confirm(owner, tl_id: str) -> Dict[str, Any]:
    """The user vouches for it: confirmed and trusted."""
    if str(tl_id).startswith("mem:"):
        raise TimelineError("A memory's dates are confirmed with the memory, in Memory.")
    return update(owner, tl_id, confirmed=True, trusted=True)


def set_status(owner, tl_id: str, status: str) -> Dict[str, Any]:
    from src.constants import TIMELINE_STATUSES
    if str(status or "") not in TIMELINE_STATUSES:
        raise TimelineError(f"status: one of {', '.join(TIMELINE_STATUSES)}")
    if str(tl_id).startswith("mem:"):
        raise TimelineError("status is for goals and deadlines")
    return update(owner, tl_id, status=status)


def remove(owner, tl_id: str) -> None:
    subj, _ = _locate(owner, tl_id)
    if subj.type == "memory":
        _memory_write(owner, subj, None, added=False)
        return

    def change(body):
        if tl_page.find(body, tl_id, subj.page["id"]) is None:
            raise TimelineError("Timeline entry not found.", 404)
        return tl_page.remove(body, tl_id, subj.page["id"]), None
    _edit_page(subj, change)


# ── memory dates ──────────────────────────────────────────────────────────

def _memory_dates(entry: Dict[str, Any]) -> Tuple[str, str]:
    """(true_from, true_until) of an entry: from / at = from, by / until = until, ``end`` = until."""
    approx = "~" if entry.get("approx") else ""
    when = f"{approx}{entry['when']}"
    end = f"{approx}{entry['end']}" if entry.get("end") else ""
    if entry.get("rel") in ("by", "until"):
        return "", when
    return when, end


def _memory_write(owner, subj: Subject, fields: Optional[Dict[str, Any]], *, added: bool) -> Dict[str, Any]:
    """Set (``fields``) or clear (None) a memory's from / until through the memory store."""
    from src.constants import DATA_DIR
    from src.memory.store import MemoryManager, MemoryStoreUnreadable
    if fields is None:
        true_from = true_until = ""
    else:
        cur = tl_index.memory_entry(subj.id, subj.data.get("true_from"), subj.data.get("true_until"))
        base = {**cur, "kind": "change", "status": None} if (cur and not added) else {}
        base["text"] = subj.title or subj.id
        entry = clean_entry({k: v for k, v in fields.items() if k in ("when", "end", "approx", "rel")}, base=base)
        true_from, true_until = _memory_dates(entry)
    mm = MemoryManager(DATA_DIR)
    try:
        entries = mm.load_all_for_update()
    except MemoryStoreUnreadable:
        raise TimelineError("Memory store is temporarily unreadable; nothing changed.", 503)
    hit = next((e for e in entries if e.get("id") == subj.id and str(e.get("owner") or "") == str(owner or "")),
               None)
    if hit is None:
        raise TimelineError("Memory not found.", 404)
    for key, value in (("true_from", true_from), ("true_until", true_until)):
        if value:
            hit[key] = value
        else:
            hit.pop(key, None)
    mm.save(entries)
    if fields is None:
        return {}
    out = tl_index.memory_entry(subj.id, true_from, true_until) or {}
    if not out:
        return {}
    out.update(text=subj.title, source=f"memory:{subj.id}", confirmed=True, trusted=True)
    return {**public(out, origin="memory"), "added": added}


# ── reads ─────────────────────────────────────────────────────────────────

def read(owner, subject: Any) -> Dict[str, Any]:
    """``{subject, entries, rollups}``: stored + derived entries, oldest first; Tasks / Calendar roll-ups."""
    from core.database import MemoryIndex, TimelineIndex
    from src.constants import TIMELINE_ENTRIES_MAX
    from src.vault import store as vs
    subj = resolve(owner, subject)
    entries: List[Dict[str, Any]] = []
    sess = vs._default_session()
    try:
        tl_index._ensure(sess)
        if subj.type == "memory":
            rows = tl_index.live_rows(sess, sess.query(TimelineIndex).filter(
                TimelineIndex.subject_type == "memory", TimelineIndex.subject_id == subj.id)).all()
            mem = sess.get(MemoryIndex, subj.id)
            entries.extend(derive.memory_entry(r, mem) for r in rows)
        elif subj.page:
            rows = tl_index.live_rows(sess, sess.query(TimelineIndex).filter(
                TimelineIndex.page_id == subj.page["id"], TimelineIndex.subject_type != "memory")).all()
            for r in rows:
                e = derive.row_entry(r)
                e["editable"] = subj.writable
                entries.append(e)
    finally:
        sess.close()
    try:
        if subj.type == "entity":
            entries.extend(derive.for_entity(owner, subj.data))
        elif subj.type == "project":
            entries.extend(derive.for_project(owner, subj.id))
        if subj.page:
            entries.extend(derive.for_page(subj.page))
    except Exception:
        logger.warning("Timeline derived entries of %s %s failed", subj.type, subj.id, exc_info=True)
    _labels(entries)
    entries.sort(key=lambda e: (e.get("start") or "9999", e.get("end_at") or "", e.get("text") or ""))
    rollups = rollup.for_page(owner, subj.page) if subj.type != "memory" else []
    return {"subject": subj.public(), "entries": entries[:TIMELINE_ENTRIES_MAX], "rollups": rollups}


def upcoming(owner, days: int = 30) -> Dict[str, Any]:
    """Open goals and deadlines across subjects up to ``days`` ahead (overdue ones included, flagged)."""
    from core.database import TimelineIndex, VaultPage
    from src.constants import TIMELINE_STATUS_KINDS, TIMELINE_UPCOMING_MAX_DAYS
    from src.entities import store as es
    from src.vault import store as vs
    days = max(0, min(int(days or 0), TIMELINE_UPCOMING_MAX_DAYS))
    today = derive._today()
    horizon = (today + timedelta(days=days)).isoformat()
    owners = [str(owner or "")]
    if owner and es.shared_access(owner):
        owners.append("")
    sess = vs._default_session()
    try:
        tl_index._ensure(sess)
        rows = tl_index.live_rows(sess, sess.query(TimelineIndex).filter(
            TimelineIndex.kind.in_(TIMELINE_STATUS_KINDS), TimelineIndex.status == "open",
            TimelineIndex.owner.in_(owners), TimelineIndex.start_at <= horizon)).all()
        pages = {i: (t, p) for i, t, p in sess.query(VaultPage.id, VaultPage.title, VaultPage.path).filter(
            VaultPage.id.in_({r.page_id for r in rows})).all()} if rows else {}
        out = []
        for r in rows:
            if r.subject_type == "entity" and r.owner == "" and str(owner or ""):
                try:
                    resolve(owner, {"type": "entity", "id": r.subject_id})
                except TimelineError:
                    continue
            title, path = pages.get(r.page_id) or ("", "")
            e = derive.row_entry(r)
            e["subject"] = {"type": r.subject_type, "id": r.subject_id, "title": title or "",
                            "href": subject_href(r.subject_type, r.subject_id, path)}
            e["overdue"] = r.end_at < today.isoformat()
            out.append(e)
    finally:
        sess.close()
    _labels(out)
    out.sort(key=lambda e: (e.get("end_at") or "", e.get("text") or ""))
    return {"days": days, "entries": out}


def subject_href(stype: str, sid: str, path: Optional[str] = None) -> Optional[str]:
    """Web link (lazyModules openHref form) that opens the subject; None when there is none."""
    from urllib.parse import quote
    q = quote(str(sid or ""), safe="")
    if stype == "entity":
        return f"#open=entity:{q}"
    if stype == "project":
        return f"#open=projects&id={q}"
    if stype == "memory":
        return f"#open=memory:{q}"
    if stype == "page" and path:
        return "#open=library&tab=wiki&page=" + quote(path, safe="")
    return None


def entries(owner, *, subject: str = "entity", entity_kind: Optional[str] = None, kind: Optional[str] = None,
            start: Optional[str] = None, end: Optional[str] = None, limit: Optional[int] = None,
            offset: int = 0) -> Dict[str, Any]:
    """Stored entries of every subject of a type ``owner`` may read (index only, no page reads):
    ``{entries, total}``; open goals and deadlines first (soonest first), then the rest newest first."""
    from sqlalchemy import and_, case
    from core.database import TimelineIndex
    from src.constants import (ENTITY_KINDS, LEGACY_ENTITY_KINDS, TIMELINE_ALL_LIMIT, TIMELINE_ALL_LIMIT_MAX,
                               TIMELINE_ALL_SUBJECTS, TIMELINE_KINDS, TIMELINE_STATUS_KINDS)
    from src.entities import store as es
    from src.vault import store as vs
    if subject not in TIMELINE_ALL_SUBJECTS:
        raise TimelineError(f"subject: one of {', '.join(TIMELINE_ALL_SUBJECTS)}")
    if entity_kind and entity_kind not in (*ENTITY_KINDS, *LEGACY_ENTITY_KINDS):
        raise TimelineError(f"entity_kind: one of {', '.join(ENTITY_KINDS)}")
    if kind and kind not in TIMELINE_KINDS:
        raise TimelineError(f"kind: one of {', '.join(TIMELINE_KINDS)}")
    for name, value in (("from", start), ("to", end)):
        if value and (dates.normalise(value) != value or len(value) != 10):
            raise TimelineError(f"{name}: YYYY-MM-DD")
    limit = max(1, min(int(limit or TIMELINE_ALL_LIMIT), TIMELINE_ALL_LIMIT_MAX))
    offset = max(0, int(offset or 0))
    norm = es.norm_owner(owner)
    shared = es.shared_access(norm)
    today = derive._today().isoformat()
    sess = vs._default_session()
    try:
        tl_index._ensure(sess)
        q = tl_index.entity_rows(sess, norm, entity_kind=entity_kind or None, kind=kind or None,
                                 start=start or None, end=end or None)
        total = q.count()
        is_open = and_(TimelineIndex.kind.in_(TIMELINE_STATUS_KINDS), TimelineIndex.status == "open")
        rows = q.order_by(case((is_open, 0), else_=1), case((is_open, TimelineIndex.end_at), else_=""),
                          TimelineIndex.start_at.desc(), TimelineIndex.end_at.desc(), TimelineIndex.text,
                          TimelineIndex.id).offset(offset).limit(limit).all()
        out = []
        for r, ent in rows:
            e = derive.row_entry(r)
            e["editable"] = (ent.owner or "") == norm or (not ent.owner and shared)
            e["overdue"] = bool(r.kind in TIMELINE_STATUS_KINDS and r.status == "open" and r.end_at < today)
            e["subject"] = {"type": "entity", "id": ent.id, "title": ent.name or "", "entity_kind": ent.kind,
                            "href": subject_href("entity", ent.id)}
            out.append(e)
    finally:
        sess.close()
    _labels(out)
    return {"entries": out, "total": total, "limit": limit, "offset": offset}
