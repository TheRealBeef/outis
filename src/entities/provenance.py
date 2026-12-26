"""Where each entity field value and relation came from (``entity_provenance``).

One row per change (set / cleared / added / removed / dated / confirmed), written with the entity's index
row in ``vault_entities.on_indexed`` (same session). The writer is a ``source()`` context (extractor:
``chat:<id>``, ``email:<id>``, ``wiki:<path>`` ..., unconfirmed) or, without one, the vault history actor:
the user (Entities window, Tell / Ask, an edit outside Outis) = "you", confirmed; the assistant = its
chat, unconfirmed; a bare system write (index rebuild) records nothing. The current provenance of a value
is its newest row; the history is all rows (+ facts, + page versions with no row).
"""
from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.constants import (
    ENTITY_PROVENANCE_REJECTED, ENTITY_CHECK_QUESTION_FIELDS, ENTITY_EXTRA_FIELDS, ENTITY_FACT_HISTORY_KEY, ENTITY_KIND_SPEC, ENTITY_PROVENANCE_LABEL_CHARS,
    ENTITY_PROVENANCE_VALUE_CHARS, ENTITY_RELATION_LABELS, ENTITY_HISTORY_MAX, ENTITY_HISTORY_PAGE_EDIT_GAP_S,
)
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

YOU = "you"
REJECTED = ENTITY_PROVENANCE_REJECTED
SCALAR_CORE = ("name", "kind", "summary", "address", "birthday", "org", "title")
LIST_CORE = ("aliases", "context_words", "emails", "phones")
_MULTI_EXTRA = frozenset(f["key"] for k in ENTITY_KIND_SPEC for f in k["fields"] if f["multi"] and not f["core"])
_CHECK_FIELDS = frozenset(ENTITY_CHECK_QUESTION_FIELDS) | frozenset(ENTITY_EXTRA_FIELDS)
_KIND_WORDS = {"chat": "Chat", "email": "Email", "wiki": "Wiki page", "note": "Note", "task": "Task",
               "doc": "Document", "research": "Research", "organise": "Organise", "automation": "Automation",
               "import": "Import", "contacts": "Contacts", "agent": "Assistant", "merge": "Merge",
               "question": "Your answer"}
OPENABLE = ("chat", "email", "wiki", "note", "doc", "research", "task", "automation")

_CTX: ContextVar[Optional[Dict[str, Any]]] = ContextVar("entity_provenance_source", default=None)
_CREATING: ContextVar[bool] = ContextVar("entity_provenance_creating", default=False)
_NEW: ContextVar[Optional[List[Dict[str, Any]]]] = ContextVar("entity_provenance_new", default=None)


def _labels() -> Dict[str, str]:
    out = {"name": "Name", "kind": "Kind", "summary": "Summary", "aliases": "Also known as",
           "context_words": "Context words"}
    for spec in ENTITY_KIND_SPEC:
        for f in spec["fields"]:
            out.setdefault(f["key"], f["label"])
    return out


FIELD_LABELS = _labels()


# ── writer context ────────────────────────────────────────────────────────

def bare_ref(ref: Any) -> str:
    from src.constants import ENTITY_CLEAN_SOURCE_PREFIX
    return str(ref or "").strip().removeprefix(ENTITY_CLEAN_SOURCE_PREFIX)[:300]


@contextmanager
def source(ref: Any, label: Any = None, *, confirmed: Optional[bool] = False):
    """Writes in the block come from ``ref``; ``confirmed`` None = keep a value's earlier state."""
    token = _CTX.set({"source": bare_ref(ref) or "system",
                      "label": " ".join(str(label or "").split())[:ENTITY_PROVENANCE_LABEL_CHARS] or None,
                      "confirmed": confirmed})
    try:
        yield
    finally:
        _CTX.reset(token)


@contextmanager
def creating():
    """A new entity page: its first index row records its values."""
    token = _CREATING.set(True)
    try:
        yield
    finally:
        _CREATING.reset(token)


@contextmanager
def collect():
    """Unconfirmed detail changes written in the block (for "Is this right?" questions)."""
    box: List[Dict[str, Any]] = []
    token = _NEW.set(box)
    try:
        yield box
    finally:
        _NEW.reset(token)


def writer() -> Optional[Dict[str, Any]]:
    """{source, label, confirmed} of the current write, or None (system write: not recorded)."""
    ctx = _CTX.get()
    if ctx:
        return dict(ctx)
    from src.vault import history as vault_history
    cur = vault_history.current()
    author = cur.get("author") or "system"
    reason = str(cur.get("reason") or "")
    src = reason[len("entity:"):] if reason.startswith("entity:") else ""
    if author == "user":
        if src in ("import", "contacts"):
            return {"source": src, "label": None, "confirmed": True}
        talk = str(cur.get("job") or "").startswith("item-talk")
        return {"source": YOU, "label": "You, in Tell or ask" if talk else "You", "confirmed": True}
    if author == "external":
        return {"source": YOU, "label": "You, edited the page", "confirmed": True}
    if author == "agent":
        sid = cur.get("session")
        return {"source": f"chat:{sid}" if sid else "agent", "label": "Assistant", "confirmed": False}
    return None


# ── record (on_indexed, caller's session) ─────────────────────────────────

def _clip(value: Any) -> str:
    from core.text_clip import one_line
    return one_line(value)[:ENTITY_PROVENANCE_VALUE_CHARS]


def _list(value: Any) -> List[str]:
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if str(v or "").strip()]
    return [str(value)] if str(value or "").strip() else []


def _values(ent: Optional[Dict[str, Any]]) -> Tuple[Dict[str, str], Dict[str, List[str]]]:
    """(scalars, lists) of tracked fields."""
    ent = ent or {}
    scalars = {f: str(ent.get(f) or "") for f in SCALAR_CORE}
    lists = {f: _list(ent.get(f)) for f in LIST_CORE}
    extra = ent.get("fields") if isinstance(ent.get("fields"), dict) else {}
    for key in ENTITY_EXTRA_FIELDS:
        if key in _MULTI_EXTRA:
            lists[key] = _list(extra.get(key))
        else:
            scalars[key] = str(extra.get(key) or "")
    return scalars, lists


def dates_text(since: Any, until: Any) -> str:
    s, u = str(since or ""), str(until or "")
    if s and u:
        return f"{s}–{u}"
    if s:
        return f"since {s}"
    return f"until {u}" if u else ""


def record(sess, entity_id: str, owner: str, prev: Optional[Dict[str, Any]], ent: Dict[str, Any],
           prev_rels: List[Dict[str, Any]], rels: List[Dict[str, Any]]) -> int:
    """Rows for what changed between ``prev`` and ``ent`` (+ relations). Returns rows written."""
    if prev is not None:
        try:
            sweep_checks(sess, entity_id, prev_rels, rels)
        except Exception:
            logger.warning("Entity %s: check cards not re-keyed", entity_id, exc_info=True)
    who = writer()
    if who is None or (prev is None and not _CREATING.get()):
        return 0
    from core.database import EntityProvenance
    now = time.time()
    changes: List[Dict[str, Any]] = []
    old_s, old_l = _values(prev)
    new_s, new_l = _values(ent)
    for f, value in new_s.items():
        if value != old_s.get(f, ""):
            changes.append({"key": f"field:{f}", "action": "set" if value else "cleared",
                            "value": value or old_s.get(f, "")})
    for f, values in new_l.items():
        before = {v.casefold() for v in old_l.get(f, [])}
        after = {v.casefold() for v in values}
        changes += [{"key": f"field:{f}", "action": "added", "value": v} for v in values if v.casefold() not in before]
        changes += [{"key": f"field:{f}", "action": "removed", "value": v} for v in old_l.get(f, [])
                    if v.casefold() not in after]
    old_r = {r["id"]: r for r in prev_rels}
    new_r = {r["id"]: r for r in rels}
    for rid, r in new_r.items():
        o = old_r.get(rid)
        base = {"key": f"rel:{rid}", "value": r["type"], "other_id": r.get("to_id"), "other_name": r.get("stem")}
        if o is None:
            changes.append({**base, "action": "added", "dates": dates_text(r.get("since"), r.get("until"))})
        elif (o.get("since") or "", o.get("until") or "") != (r.get("since") or "", r.get("until") or ""):
            changes.append({**base, "action": "dated", "dates": dates_text(r.get("since"), r.get("until"))})
    for rid, o in old_r.items():
        if rid not in new_r:
            changes.append({"key": f"rel:{rid}", "value": o["type"], "other_id": o.get("to_id"),
                            "other_name": o.get("stem"), "action": "removed"})
    if not changes:
        return 0
    inherit: Dict[Tuple[str, str], bool] = {}
    if who.get("confirmed") is None:
        for row in sess.query(EntityProvenance).filter(EntityProvenance.entity_id == entity_id).order_by(
                EntityProvenance.id).all():
            inherit[(row.key, (row.value or "").casefold())] = bool(row.confirmed)
    box = _NEW.get()
    from src.items import backing
    said = backing.current()
    names = [ent.get("name") or "", *(ent.get("aliases") or [])]
    for c in changes:
        confirmed = who.get("confirmed")
        if c["action"] in ("removed", "cleared"):
            confirmed = True if confirmed is None else confirmed
        elif confirmed is None:
            confirmed = inherit.get((c["key"], c["value"].casefold()), False)
        if not confirmed and said is not None and c["action"] in ("set", "added") and said.entity_value(
                names, c.get("other_name") or "" if c["key"].startswith("rel:") else c["value"]):
            confirmed = True
        value = c["value"] if not c.get("dates") else f"{c['value']}|{c['dates']}"
        sess.add(EntityProvenance(owner=owner or "", entity_id=entity_id, key=c["key"], action=c["action"],
                                  value=_clip(value), other_id=c.get("other_id"), other_name=c.get("other_name"),
                                  source=who["source"], label=who.get("label"), at=now, confirmed=bool(confirmed)))
        if box is not None and not confirmed and c["action"] in ("set", "added"):
            f = c["key"].split(":", 1)[1]
            if c["key"].startswith("rel:") or f in _CHECK_FIELDS:
                box.append({"entity_id": entity_id, **c})
    return len(changes)


def forget(sess, entity_ids: Iterable[str]) -> None:
    from core.database import EntityProvenance
    ids = [i for i in entity_ids if i]
    if ids:
        sess.query(EntityProvenance).filter(EntityProvenance.entity_id.in_(ids)).delete(synchronize_session=False)
        sess.query(EntityProvenance).filter(EntityProvenance.other_id.in_(ids)).update(
            {EntityProvenance.other_id: None}, synchronize_session=False)


# ── read ──────────────────────────────────────────────────────────────────

def _iso(ts: Optional[float]) -> Optional[str]:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds") if ts else None


def _titles(refs: Iterable[str]) -> Dict[str, str]:
    """Chat titles for ``chat:<id>`` refs (one query)."""
    ids = {r.split(":", 1)[1] for r in refs if r.startswith("chat:") and ":" in r}
    if not ids:
        return {}
    try:
        from core.database import Session as ChatSession, SessionLocal
        with SessionLocal() as db:
            return {f"chat:{i}": n for i, n in db.query(ChatSession.id, ChatSession.name).filter(
                ChatSession.id.in_(ids)).all()}
    except Exception:
        logger.debug("chat titles not read", exc_info=True)
        return {}


def describe(src: str, label: Optional[str], titles: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """{source, kind, label, link}: ``label`` reads "Chat 'Trip'", "You", "Email 'Re: flat'"."""
    src = bare_ref(src)
    kind, _, rest = src.partition(":")
    if src == YOU:
        return {"source": YOU, "kind": "you", "label": label or "You", "link": None}
    word = _KIND_WORDS.get(kind, kind.capitalize() or "Source")
    title = (titles or {}).get(src) or ""
    if not title and kind in ("wiki", "note") and rest.endswith(".md"):
        title = rest.rsplit("/", 1)[-1][:-3]
    if label and label not in ("Assistant",):
        text = f"{word} '{label}'" if kind in OPENABLE else label
    elif label == "Assistant":
        text = f"Assistant in chat '{title}'" if kind == "chat" and title else ("Assistant in a chat" if kind == "chat"
                                                                               else "Assistant")
    else:
        text = f"{word} '{title}'" if title else word
    return {"source": src, "kind": kind or src, "label": text,
            "link": src if kind in OPENABLE and rest else None}


def _public(row, titles: Dict[str, str]) -> Dict[str, Any]:
    return {**describe(row.source, row.label, titles), "at": _iso(row.at), "confirmed": bool(row.confirmed)}


def _rows(db, entity_ids: Iterable[str], *, both: bool = False):
    from core.database import EntityProvenance
    ids = list(entity_ids)
    q = db.query(EntityProvenance)
    q = q.filter(EntityProvenance.entity_id.in_(ids) | EntityProvenance.other_id.in_(ids)) if both else \
        q.filter(EntityProvenance.entity_id.in_(ids))
    return q.order_by(EntityProvenance.id).all()


def current_rows(db, entity_id: str, rel_ids: Iterable[str] = ()) -> Dict[str, Dict[str, Any]]:
    """Newest live row per ``field:<f>`` (scalar), ``field:<f>|<value casefold>`` (list item), ``rel:<id>``."""
    from core.database import EntityProvenance
    rel_keys = [f"rel:{r}" for r in rel_ids]
    rows = db.query(EntityProvenance).filter(
        (EntityProvenance.entity_id == entity_id) | EntityProvenance.key.in_(rel_keys or ["-"])).order_by(
        EntityProvenance.id).all()
    live: Dict[str, Any] = {}
    for row in rows:
        if row.key == ENTITY_FACT_HISTORY_KEY or row.action == REJECTED:
            continue
        f = row.key.split(":", 1)[1] if row.key.startswith("field:") else None
        is_list = f is not None and (f in LIST_CORE or f in _MULTI_EXTRA)
        k = f"{row.key}|{(row.value or '').casefold()}" if is_list else row.key
        if row.action in ("removed", "cleared"):
            live.pop(k, None)
        else:
            live[k] = row
    return live


def for_entity(owner: Any, entity_id: str, rel_ids: Iterable[str] = ()) -> Dict[str, Any]:
    """{fields: {f: P}, values: {f: {value casefold: P}}, relations: {id: P}}; P = {source, kind, label, link, at,
    confirmed}. Values with no row (written before tracking) are absent."""
    from src.entities import store as es
    with es._session() as db:
        live = current_rows(db, entity_id, rel_ids)
    titles = _titles(r.source for r in live.values())
    out: Dict[str, Any] = {"fields": {}, "values": {}, "relations": {}}
    for k, row in live.items():
        p = _public(row, titles)
        if k.startswith("rel:"):
            out["relations"][k[4:]] = p
        elif "|" in k:
            f, value = k[len("field:"):].split("|", 1)
            out["values"].setdefault(f, {})[value] = p
        else:
            out["fields"][k[len("field:"):]] = p
    return out


def unconfirmed(owner: Any) -> List[Dict[str, Any]]:
    """Entities with live unconfirmed values: [{id, name, kind, count}], most first (one read)."""
    from core.database import EntityIndex, EntityProvenance, EntityRelIndex
    from src.entities import store as es
    owner = es.norm_owner(owner)
    with es._session() as db:
        ents = {i: (n, k) for i, n, k in es._visible(db.query(EntityIndex.id, EntityIndex.name, EntityIndex.kind),
                                                     EntityIndex, owner).filter(EntityIndex.status != "archived").all()}
        if not ents:
            return []
        rows = db.query(EntityProvenance).filter(EntityProvenance.entity_id.in_(list(ents))).order_by(
            EntityProvenance.id).all()
        rels = {i for (i,) in db.query(EntityRelIndex.id).filter(EntityRelIndex.from_id.in_(list(ents))).all()}
    live: Dict[Tuple[str, str], Any] = {}
    for row in rows:
        if row.key == ENTITY_FACT_HISTORY_KEY or row.action == REJECTED:
            continue
        f = row.key.split(":", 1)[1] if row.key.startswith("field:") else None
        is_list = f is not None and (f in LIST_CORE or f in _MULTI_EXTRA)
        k = (row.entity_id, f"{row.key}|{(row.value or '').casefold()}" if is_list else row.key)
        if row.action in ("removed", "cleared"):
            live.pop(k, None)
        else:
            live[k] = row
    counts: Dict[str, int] = {}
    for (eid, key), row in live.items():
        if not row.confirmed and (not key.startswith("rel:") or key[4:] in rels):
            counts[eid] = counts.get(eid, 0) + 1
    out = [{"id": i, "name": ents[i][0], "kind": ents[i][1], "count": n} for i, n in counts.items()]
    out.sort(key=lambda e: (-e["count"], e["name"].casefold()))
    return out


def unconfirmed_count(owner: Any) -> int:
    """Live unconfirmed values over the owner's entities."""
    return sum(e["count"] for e in unconfirmed(owner))


# ── confirm ───────────────────────────────────────────────────────────────

def _current_value(ent: Dict[str, Any], f: str) -> Any:
    if f in SCALAR_CORE or f in LIST_CORE:
        return ent.get(f)
    return (ent.get("fields") or {}).get(f)


def confirm(owner: Any, entity_id: str, key: str, value: Optional[str] = None, *, source: str = YOU,
            label: Optional[str] = "You") -> Dict[str, Any]:
    """The user says a value / relation is right: a ``confirmed`` row (no page write). ``source`` / ``label``:
    who vouched (the nightly homework: the record that answered it)."""
    source = bare_ref(source) or YOU
    from core.database import EntityProvenance, EntityRelIndex
    from src.entities import store as es
    owner = es.norm_owner(owner)
    key = str(key or "")
    ent = es.get_entity(owner, entity_id)
    with es._session() as db:
        es._get_row(db, owner, entity_id)
        if key.startswith("rel:"):
            rel = db.get(EntityRelIndex, key[4:])
            if rel is None or entity_id not in (rel.from_id, rel.to_id):
                raise es.EntityError("relation not found")
            row = EntityProvenance(owner=owner, entity_id=rel.from_id, key=key, action="confirmed", value=rel.type,
                                   other_id=rel.to_id, other_name=rel.to_stem, source=source, label=label,
                                   at=time.time(), confirmed=True)
        elif key.startswith("field:"):
            f = key[len("field:"):]
            if f not in SCALAR_CORE and f not in LIST_CORE and f not in ENTITY_EXTRA_FIELDS:
                raise es.EntityError("unknown field")
            current = _current_value(ent, f)
            if isinstance(current, list):
                hit = [v for v in current if str(v).casefold() == str(value or "").casefold()]
                if not hit:
                    raise es.EntityError("that value is not on the entity any more")
                current = hit[0]
            if not str(current or "").strip():
                raise es.EntityError("that field is empty")
            row = EntityProvenance(owner=owner, entity_id=entity_id, key=key, action="confirmed",
                                   value=_clip(current), source=source, label=label, at=time.time(), confirmed=True)
        else:
            raise es.EntityError("key must be field:<name> or rel:<id>")
        db.add(row)
        db.commit()
    _close_check_questions(owner, entity_id, key, value)
    return for_entity(owner, entity_id, [r["id"] for r in es.relations_of(owner, entity_id)])


def reject(owner: Any, entity_id: str, key: str, value: Optional[str] = None) -> Dict[str, Any]:
    """The user says it is wrong: the value / relation goes (normal write path, page history)."""
    from core.database import EntityRelIndex
    from src.entities import store as es
    from src.vault import history as vault_history
    owner = es.norm_owner(owner)
    job = (vault_history._ACTOR.get() or {}).get("job")
    rel = None
    with vault_history.actor("user", job=job, reason="entity: not right"):
        if key.startswith("rel:"):
            with es._session() as db:
                row = db.get(EntityRelIndex, key[4:])
                if row is None or entity_id not in (row.from_id, row.to_id):
                    raise es.EntityError("relation not found")
                rel = {"from_id": row.from_id, "type": row.type, "to_id": row.to_id, "to_stem": row.to_stem}
            es.unrelate(owner, key[4:])
        elif key.startswith("field:"):
            f = key[len("field:"):]
            ent = es.get_entity(owner, entity_id)
            current = _current_value(ent, f)
            if isinstance(current, list):
                new = [v for v in current if str(v).casefold() != str(value or "").casefold()]
                patch = {f: new} if f in LIST_CORE else {"fields": {f: new}}
            else:
                value = value or str(current or "")
                patch = {f: ""} if f in SCALAR_CORE else {"fields": {f: ""}}
            es.update_entity(owner, entity_id, patch)
        else:
            raise es.EntityError("key must be field:<name> or rel:<id>")
    _note_rejected(owner, entity_id, key, value, rel)
    _close_check_questions(owner, entity_id, key, value)
    return {"ok": True}


def _note_rejected(owner: str, entity_id: str, key: str, value: Optional[str], rel) -> None:
    """A ``rejected`` row: the extractor never writes or asks about this value again (P2)."""
    from core.database import EntityProvenance
    from src.entities import store as es
    if rel is not None:
        row = EntityProvenance(owner=owner, entity_id=rel["from_id"], key=key, action=REJECTED, value=rel["type"],
                               other_id=rel["to_id"], other_name=rel["to_stem"], source=YOU, label="You",
                               at=time.time(), confirmed=True)
    else:
        row = EntityProvenance(owner=owner, entity_id=entity_id, key=key, action=REJECTED, value=_clip(value or ""),
                               source=YOU, label="You", at=time.time(), confirmed=True)
    try:
        with es._session() as db:
            db.add(row)
            db.commit()
    except Exception:
        logger.warning("Entity %s: rejected value not remembered", entity_id, exc_info=True)


def rejected(owner: Any, entity_ids: Iterable[str]) -> Dict[str, set]:
    from core.database import EntityProvenance
    from src.entities import store as es
    ids = [i for i in entity_ids if i]
    out: Dict[str, set] = {}
    if not ids:
        return out
    with es._session() as db:
        rows = db.query(EntityProvenance).filter(EntityProvenance.entity_id.in_(ids),
                                                 EntityProvenance.action == REJECTED).all()
    for r in rows:
        if r.key.startswith("rel:"):
            mark = {("rel:" + (r.value or ""), r.other_id or ""), ("rel:" + (r.value or ""), (r.other_name or "").casefold())}
        else:
            mark = {(r.key, (r.value or "").casefold())}
        out.setdefault(r.entity_id, set()).update(m for m in mark if m[1])
    return out


def is_rejected(marks: Dict[str, set], entity_id: str, key: str, value: Any, other_id: Any = None,
                other_name: Any = None) -> bool:
    got = marks.get(entity_id) or set()
    if key.startswith("rel:"):
        return ("rel:" + str(value or ""), str(other_id or "")) in got or \
            ("rel:" + str(value or ""), str(other_name or "").casefold()) in got
    return (key, str(value or "").casefold()) in got


# ── "Is this right?" questions (entity questions, about = check) ──────────

def check_text(name: str, c: Dict[str, Any]) -> str:
    if c["key"].startswith("rel:"):
        out, _ = ENTITY_RELATION_LABELS.get(c["value"], (c["value"].replace("_", " "), ""))
        return f"Is this right: {name} {out} {c.get('other_name') or 'them'}?"
    f = c["key"].split(":", 1)[1]
    return f"Is this right: {name}'s {FIELD_LABELS.get(f, f).lower()} is {c['value']}?"


def ask_checks(owner: Any, found: List[Dict[str, Any]], *, ref: str, label: Optional[str] = None,
               trusted: bool = False, hold: bool = True) -> int:
    """One "Is this right?" question per new unconfirmed detail / relation (deduped, capped by the questions);
    ``hold``: waits for the nightly homework (src/items/homework.py). A value the user rejected is never asked."""
    from src.constants import ENTITY_CHECK_ABOUT, QUESTION_NOT_SURE_OPTION
    from src.entities import questions as entity_questions, store as es
    asked = 0
    names: Dict[str, str] = {}
    marks = rejected(owner, {c["entity_id"] for c in found})
    for c in found:
        eid = c["entity_id"]
        if is_rejected(marks, eid, c["key"], c["value"], c.get("other_id"), c.get("other_name")):
            continue
        if eid not in names:
            try:
                names[eid] = es.get_entity(owner, eid)["name"]
            except es.EntityError:
                continue
        name = names[eid]
        check = {"entity_id": eid, "key": c["key"], "value": c["value"]}
        if c["key"].startswith("rel:"):
            check["rel"] = {"from_id": eid, "type": c["value"], "to_id": c.get("other_id"),
                            "to_stem": c.get("other_name") or ""}
        item = {"name": name, "kind": "", "summary": "", "facts": [], "aliases": [], "context_words": [],
                "relations": [], "check": check,
                "unsure": {"question": check_text(name, c), "about": ENTITY_CHECK_ABOUT,
                           "options": ["Yes", "No", QUESTION_NOT_SURE_OPTION], "target": eid}}
        if entity_questions.ask(owner, item, source=ref, trusted=trusted, hold=hold,
                                context={"title": label} if label else None) is not None:
            asked += 1
    return asked


def _close_check_questions(owner: str, entity_id: str, key: str, value: Optional[str]) -> None:
    """Confirm / reject in the Entities window settles its pending question."""
    from core.database import EntityQuestion
    from src.constants import ENTITY_CHECK_ABOUT
    from src.entities import questions as entity_questions
    try:
        db = entity_questions._db()
        try:
            for row in db.query(EntityQuestion).filter(EntityQuestion.owner == owner, EntityQuestion.status == "pending",
                                                       EntityQuestion.about == ENTITY_CHECK_ABOUT,
                                                       EntityQuestion.target == entity_id).all():
                chk = (loads_or(row.draft, {}).get("check") or {})
                if chk.get("key") == key and (value is None or str(chk.get("value") or "").casefold()
                                              == str(value).casefold() or key.startswith("rel:")):
                    row.status, row.answer, row.updated_at = "answered", "settled in Entities", time.time()
            db.commit()
        finally:
            db.close()
    except Exception:
        logger.debug("check question not closed", exc_info=True)


# ── stale check cards ─────────────────────────────────────────────────────

def check_key(chk: Dict[str, Any]) -> str:
    """Dedupe key of a check card: one pending card per entity + detail (+ list value)."""
    key = str(chk.get("key") or "")
    value = "" if key.startswith("rel:") else str(chk.get("value") or "").casefold()
    return f"check\n{chk.get('entity_id') or ''}\n{key}\n{value}"[:500]


def _rel_match(db, rel: Dict[str, Any]):
    """The live relation a card's content names (from, type, to id or stem), or None."""
    from core.database import EntityRelIndex
    if not rel.get("from_id") or not rel.get("type"):
        return None
    stem = str(rel.get("to_stem") or "").casefold()
    for r in db.query(EntityRelIndex).filter(EntityRelIndex.from_id == rel["from_id"],
                                             EntityRelIndex.type == rel["type"]).all():
        if (rel.get("to_id") and r.to_id == rel["to_id"]) or (
                not (rel.get("to_id") and r.to_id) and stem and (r.to_stem or "").casefold() == stem):
            return r
    return None


def resolve_check(owner: Any, chk: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """(entity id, key) of the detail a check card asks about as it is now; None = changed or gone (stale).
    Relations: the id, else the content (from, type, other end); fields: the value still on the entity."""
    from core.database import EntityRelIndex
    from src.entities import store as es
    eid, key = str(chk.get("entity_id") or ""), str(chk.get("key") or "")
    if key.startswith("rel:"):
        with es._session() as db:
            rel = db.get(EntityRelIndex, key[4:])
            if rel is not None and eid in (rel.from_id, rel.to_id):
                return eid, key
            rel = _rel_match(db, chk.get("rel") or {})
            return (rel.from_id, f"rel:{rel.id}") if rel is not None else None
    if not key.startswith("field:"):
        return None
    try:
        ent = es.get_entity(owner, eid)
    except es.EntityError:
        return None
    current = _current_value(ent, key[len("field:"):])
    want = str(chk.get("value") or "").casefold()
    if isinstance(current, list):
        return (eid, key) if any(str(v).casefold() == want for v in current) else None
    return (eid, key) if str(current or "").strip() and str(current).casefold() == want else None


def _pending_checks(sess, entity_ids: Iterable[str]):
    from core.database import EntityQuestion
    from src.constants import ENTITY_CHECK_ABOUT
    ids = [i for i in entity_ids if i]
    if not ids:
        return []
    return sess.query(EntityQuestion).filter(EntityQuestion.status == "pending",
                                             EntityQuestion.about == ENTITY_CHECK_ABOUT,
                                             EntityQuestion.target.in_(ids)).all()


def _close_stale_row(row, now: float) -> None:
    from src.constants import DECISION_STALE_TEXT, ENTITY_QUESTION_STALE
    row.status, row.answer, row.updated_at = ENTITY_QUESTION_STALE, DECISION_STALE_TEXT.lower(), now


def _rekey(sess, row, draft: Dict[str, Any], chk: Dict[str, Any], now: float) -> None:
    """Card follows its detail; a pending twin with the same key = this one closes (dedupe)."""
    import json
    from core.database import EntityQuestion
    new_key = check_key(chk)
    twin = sess.query(EntityQuestion).filter(EntityQuestion.owner == row.owner, EntityQuestion.status == "pending",
                                             EntityQuestion.key == new_key, EntityQuestion.id != row.id).first()
    if twin is not None:
        _close_stale_row(row, now)
        return
    draft["check"] = chk
    row.draft, row.key, row.target, row.updated_at = json.dumps(draft, ensure_ascii=False), new_key, \
        chk.get("entity_id") or row.target, now


def sweep_checks(sess, entity_id: str, prev_rels: List[Dict[str, Any]], rels: List[Dict[str, Any]]) -> int:
    """Relations gone from ``entity_id``'s page (unrelate, type change, other end renamed, agent edit): their
    pending check cards re-key to the same relation under its new id (same type + other end), else close as
    stale. Caller's session (the index write). Returns cards touched."""
    gone = {r["id"]: r for r in prev_rels if r["id"] not in {n["id"] for n in rels}}
    if not gone:
        return 0
    now = time.time()
    touched = 0
    for row in _pending_checks(sess, [entity_id]):
        draft = loads_or(row.draft, {})
        chk = draft.get("check") if isinstance(draft.get("check"), dict) else {}
        key = str(chk.get("key") or "")
        if not key.startswith("rel:") or key[4:] not in gone:
            continue
        old = gone[key[4:]]
        to_id = old.get("to_id") or (chk.get("rel") or {}).get("to_id")
        same = next((r for r in rels if r["type"] == old.get("type") and to_id and r.get("to_id") == to_id), None)
        if same is None:
            _close_stale_row(row, now)
        else:
            _rekey(sess, row, draft, {**chk, "key": f"rel:{same['id']}",
                                      "rel": {"from_id": entity_id, "type": same["type"], "to_id": same.get("to_id"),
                                              "to_stem": same.get("stem") or ""}}, now)
        touched += 1
    return touched


def move_checks(sess, keep_id: str, drop_id: str, keep_stem: str) -> int:
    """Merge: pending check cards about ``drop`` (or pointing at it) follow to ``keep`` (same transaction as
    ``store._move_provenance``); a relation that becomes keep -> keep closes as stale."""
    from core.database import EntityQuestion
    from src.constants import ENTITY_CHECK_ABOUT
    from src.entities import vault_entities as ve
    now = time.time()
    touched = 0
    rows = sess.query(EntityQuestion).filter(EntityQuestion.status == "pending",
                                             EntityQuestion.about == ENTITY_CHECK_ABOUT).all()
    for row in rows:
        draft = loads_or(row.draft, {})
        chk = draft.get("check") if isinstance(draft.get("check"), dict) else {}
        rel = dict(chk.get("rel") or {})
        if drop_id not in (chk.get("entity_id"), row.target, rel.get("to_id")):
            continue
        chk = {**chk, "entity_id": keep_id if chk.get("entity_id") == drop_id else chk.get("entity_id")}
        if str(chk.get("key") or "").startswith("rel:") and rel:
            if rel.get("from_id") == drop_id:
                rel["from_id"] = keep_id
            if rel.get("to_id") == drop_id:
                rel["to_id"], rel["to_stem"] = keep_id, keep_stem
            if rel.get("from_id") == rel.get("to_id"):
                _close_stale_row(row, now)
                touched += 1
                continue
            chk["rel"] = rel
            chk["key"] = f"rel:{ve._rel_id(rel['from_id'], rel['type'], rel.get('to_stem') or '')}"
        if row.target == drop_id:
            row.target = keep_id
        _rekey(sess, row, draft, chk, now)
        touched += 1
    sess.flush()
    return touched


def log_fact(sess, owner: str, entity_id: str, action: str, text: str, *, other: str = "", reason: str = "",
             fallback: str = "user") -> None:
    """One fact row (removed / changed / moved / moved_in / dropped) in the caller's write session."""
    from core.database import EntityProvenance
    who = writer() or {"source": bare_ref(fallback) or "system", "label": None}
    sess.add(EntityProvenance(owner=owner or "", entity_id=entity_id, key=ENTITY_FACT_HISTORY_KEY, action=action,
                              value=_clip(text), other_name=_clip(other) or None, source=who["source"],
                              label=who.get("label"), at=time.time(), confirmed=True,
                              note=_clip(reason) or None))


def sweep_fact_checks(sess, entity_id: str, name: str, texts: Iterable[str]) -> int:
    """Pending questions about facts now removed / changed on ``entity_id`` close as stale: a check card on that
    fact, or an extraction "fact" question whose proposed facts include one. Caller's session."""
    from core.database import EntityQuestion
    from src.constants import ENTITY_CHECK_ABOUT
    gone = {" ".join(str(t or "").casefold().split()) for t in texts}
    gone.discard("")
    if not gone:
        return 0
    who = {entity_id, " ".join(str(name or "").casefold().split())}
    now = time.time()
    touched = 0
    for row in sess.query(EntityQuestion).filter(EntityQuestion.status == "pending",
                                                 EntityQuestion.about.in_((ENTITY_CHECK_ABOUT, "fact"))).all():
        draft = loads_or(row.draft, {})
        if row.about == ENTITY_CHECK_ABOUT:
            chk = draft.get("check") if isinstance(draft.get("check"), dict) else {}
            hit = chk.get("entity_id") == entity_id and chk.get("key") == ENTITY_FACT_HISTORY_KEY and \
                " ".join(str(chk.get("value") or "").casefold().split()) in gone
        else:
            mine = row.target == entity_id or " ".join(str(row.target or row.name or "").casefold().split()) in who
            hit = mine and any(" ".join(str(f or "").casefold().split()) in gone for f in draft.get("facts") or [])
        if hit:
            _close_stale_row(row, now)
            touched += 1
    return touched


# ── history ───────────────────────────────────────────────────────────────

def _event_text(row, entity_id: str, names: Dict[str, str]) -> Tuple[str, str]:
    """(field label, line) of one row."""
    if row.key == ENTITY_FACT_HISTORY_KEY:
        text, other = row.value or "", row.other_name or "?"
        line = {"removed": f"Fact removed: {text}", "changed": f"Fact changed: {text} -> {other}",
                "moved": f"Fact moved to {other}: {text}", "moved_in": f"Fact moved here from {other}: {text}",
                "dropped": f"Fact removed, already on {other}: {text}"}.get(row.action, f"Fact: {text}")
        note = getattr(row, "note", None)
        return "Fact", line + (f" (reason: {note})" if note else "")
    if row.key.startswith("rel:"):
        rel_type, _, dates = (row.value or "").partition("|")
        out_w, in_w = ENTITY_RELATION_LABELS.get(rel_type, (rel_type.replace("_", " "), rel_type.replace("_", " ")))
        if row.entity_id == entity_id:
            other = names.get(row.other_id or "") or row.other_name or "?"
            words = f"{out_w} {other}"
        else:
            words = f"{in_w} {names.get(row.entity_id) or '?'}"
        line = {"added": f"{words}", "removed": f"no longer {words}", "dated": f"{words}",
                "confirmed": f"{words} (confirmed)", REJECTED: f"{words} (you said this is wrong)"}.get(row.action, words)
        if dates and row.action in ("added", "dated"):
            line += f" · {dates}"
        return "Relation", line
    f = row.key.split(":", 1)[1]
    label = FIELD_LABELS.get(f, f)
    value = row.value or ""
    line = {"set": f"{label}: {value}", "cleared": f"{label} cleared (was {value})",
            "added": f"{label}: added {value}", "removed": f"{label}: removed {value}",
            "confirmed": f"{label}: {value} (confirmed)",
            REJECTED: f"{label}: {value} (you said this is wrong)"}.get(row.action, f"{label}: {value}")
    return label, line


def history(owner: Any, entity_id: str) -> Dict[str, Any]:
    """Newest first: field / relation changes, facts, and page versions with no recorded change."""
    from core.database import EntityIndex
    from src.entities import store as es
    from src.vault import history as vault_history
    owner = es.norm_owner(owner)
    ent = es.get_entity(owner, entity_id)
    with es._session() as db:
        rows = _rows(db, [entity_id], both=True)[-ENTITY_HISTORY_MAX:]
        ids = {r.entity_id for r in rows} | {r.other_id for r in rows if r.other_id}
        names = {i: n for i, n in es._visible(db.query(EntityIndex.id, EntityIndex.name), EntityIndex, owner).filter(
            EntityIndex.id.in_(ids)).all()} if ids else {}
    titles = _titles([r.source for r in rows] + [bare_ref(f.get("source")) for f in ent.get("facts") or []
                                                 if isinstance(f, dict)])
    events: List[Dict[str, Any]] = []
    first = next((r for r in rows if r.entity_id == entity_id), None)
    born = {first.at} if first is not None and any(
        r.at == first.at and r.key == "field:name" and r.action == "set" for r in rows) else set()
    kinds = {r.at: r.value for r in rows if r.key == "field:kind" and r.at in born}
    for r in rows:
        if r.key == "field:kind" and r.at in born:
            continue
        label, line = _event_text(r, entity_id, names)
        if r.key == "field:name" and r.at in born:
            line = f"Created: {r.value}" + (f" ({kinds[r.at]})" if kinds.get(r.at) else "")
        if r.key == ENTITY_FACT_HISTORY_KEY and r.entity_id != entity_id:
            continue
        kind = "relation" if r.key.startswith("rel:") else "fact" if r.key == ENTITY_FACT_HISTORY_KEY else "field"
        events.append({"at": _iso(r.at), "ts": r.at, "type": kind, "note": getattr(r, "note", None) or None,
                       "key": r.key, "field": label, "action": r.action, "text": line,
                       "other_id": (r.other_id if r.entity_id == entity_id else r.entity_id)
                       if r.key.startswith("rel:") else None,
                       **describe(r.source, r.label, titles), "confirmed": bool(r.confirmed)})
    for fact in ent.get("facts") or []:
        if not isinstance(fact, dict) or not fact.get("at"):
            continue
        try:
            ts = datetime.fromisoformat(str(fact["at"]).replace("Z", "+00:00"))
            ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        src = bare_ref(fact.get("source"))
        who = describe(YOU if src in ("user", "") else src, None, titles)
        events.append({"at": _iso(ts.timestamp()), "ts": ts.timestamp(), "type": "fact", "key": "fact",
                       "field": "Fact", "action": "added", "text": str(fact.get("text") or ""), "other_id": None,
                       **who, "confirmed": src in ("user", "", "contacts")})
    try:
        if ent.get("page_path") and (es.norm_owner(ent.get("owner")) or None) == (owner or None):
            hist = vault_history.history(owner or None, entity_id, limit=ENTITY_HISTORY_MAX)
            stamps = [e["ts"] for e in events]
            for v in hist.get("versions") or []:
                try:
                    ts = datetime.fromisoformat(v["ts"]).timestamp()
                except (TypeError, ValueError):
                    continue
                if any(abs(ts - s) <= ENTITY_HISTORY_PAGE_EDIT_GAP_S for s in stamps):
                    continue
                author = v.get("author") or "system"
                who = {"user": "You", "external": "You, outside Outis", "agent": "Assistant"}.get(author, "Outis")
                src = f"chat:{v['session']}" if author == "agent" and v.get("session") else (
                    YOU if author in ("user", "external") else "system")
                d = describe(src, "Assistant" if author == "agent" else who, titles)
                events.append({"at": v["ts"], "ts": ts, "type": "page", "key": "page", "field": "Page",
                               "action": v.get("op") or "write",
                               "text": "Page created" if v.get("op") == "create" else (
                                   "Page restored" if v.get("op") in ("restore", "undo") else "Page edited"),
                               "other_id": None, "version": v.get("v"), **d,
                               "confirmed": author in ("user", "external")})
    except Exception:
        logger.debug("entity history: page history not read", exc_info=True)
    events.sort(key=lambda e: e["ts"], reverse=True)
    for e in events:
        e.pop("ts", None)
    return {"id": entity_id, "events": events[:ENTITY_HISTORY_MAX]}
