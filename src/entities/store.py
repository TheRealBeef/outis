"""Entities store; one vault page per entity.

Trust from writer, never page. Own rows only; ``sft_`` never sees shared.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, Any, Iterable

from src.constants import (
    ENTITY_FACTS_MAX, ENTITY_KINDS, ENTITY_LINK_TARGETS, ENTITY_LINKS_MAX, ENTITY_LIST_MAX_ITEMS,
    ENTITY_NAME_MAX_CHARS, ENTITY_RELATIONS_MAX, ENTITY_STATUSES, ENTITY_TEXT_MAX_CHARS,
    ENTITY_ID_MAX_CHARS, ENTITY_EXTRA_FIELDS, ENTITY_FIELD_MAX_CHARS, LEGACY_ENTITY_KINDS,
)
from core.jsonutil import loads_or

_KEEPABLE_ID = re.compile(r"[A-Za-z0-9_.:@-]{1,%d}" % ENTITY_ID_MAX_CHARS)


def keepable_id(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    return text if _KEEPABLE_ID.fullmatch(text) else None

LIST_FIELDS = ("aliases", "context_words", "emails", "phones")
TEXT_FIELDS = ("summary", "address", "birthday", "org", "title", "notes")


class EntityError(ValueError):
    """Request the store refuses (bad kind, unknown id, ...)."""


def norm_owner(owner: Any) -> str:
    """owner-less = the single user when exactly one."""
    from src.entities.vault_entities import home_owner
    return home_owner(owner)


def shared_access(owner: str) -> bool:
    """May ``owner`` see/write shared rows? Never ``sft_``."""
    owner = norm_owner(owner)
    if not owner:
        return True
    if owner.startswith("sft_"):
        return False
    try:
        from src.trust.security import owner_is_admin_or_single_user
        return bool(owner_is_admin_or_single_user(owner))
    except Exception:
        return False


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _new_id() -> str:
    return uuid.uuid4().hex


def _dumps(values: list) -> str:
    return json.dumps(values, ensure_ascii=False)


def _key(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


def _alias_keys(aliases: list) -> str:
    keys = [_key(a) for a in aliases if _key(a)]
    return ("\n" + "\n".join(keys) + "\n") if keys else ""


def _clean_list(values: Any) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    out: list[str] = []
    seen = set()
    for value in values if isinstance(values, (list, tuple)) else []:
        text = str(value or "").strip()[:ENTITY_NAME_MAX_CHARS]
        if text and text.lower() not in seen:
            seen.add(text.lower())
            out.append(text)
    return out[:ENTITY_LIST_MAX_ITEMS]


def _kind(value: Any, current: Any = None) -> str:
    """Kind for a write; an old row may keep its legacy kind, never gain one."""
    kind = str(value or "person").strip().lower()
    if kind not in ENTITY_KINDS and not (kind in LEGACY_ENTITY_KINDS and kind == current):
        raise EntityError(f"kind must be one of: {', '.join(ENTITY_KINDS)}")
    return kind


def _read_kind(value: Any) -> str:
    """Kind filter on reads; legacy kinds listed too."""
    kind = str(value or "").strip().lower()
    if kind not in ENTITY_KINDS and kind not in LEGACY_ENTITY_KINDS:
        raise EntityError(f"kind must be one of: {', '.join(ENTITY_KINDS)}")
    return kind


def _clean_fields(current: Any, values: Any) -> dict:
    """Merge per-kind extra fields; empty value drops the key."""
    if not isinstance(values, dict):
        raise EntityError("fields must be an object")
    from src.entities.vault_entities import MULTI_EXTRA
    out = dict(current or {})
    for key, value in values.items():
        key = str(key or "").strip().lower()
        if key not in ENTITY_EXTRA_FIELDS:
            raise EntityError(f"unknown field {key}; fields: {', '.join(ENTITY_EXTRA_FIELDS)}")
        if key in MULTI_EXTRA:
            clean = [v[:ENTITY_FIELD_MAX_CHARS] for v in _clean_list(value)]
        else:
            clean = " ".join(str(value if value is not None else "").split())[:ENTITY_FIELD_MAX_CHARS]
        if clean:
            out[key] = clean
        else:
            out.pop(key, None)
    return out


def _status(value: Any) -> str:
    status = str(value or "confirmed").strip().lower()
    if status not in ENTITY_STATUSES:
        raise EntityError(f"status must be one of: {', '.join(ENTITY_STATUSES)}")
    return status


_SHARED_MOVED: set = set()
_SHARED_LOCK = threading.Lock()


def _ensure_shared_moved() -> None:
    """Single user adopts owner-less pages."""
    from core import database
    key = id(database.engine)
    if key in _SHARED_MOVED:
        return
    with _SHARED_LOCK:
        if key in _SHARED_MOVED:
            return
        from src.entities import vault_entities
        try:
            vault_entities.move_shared_entities()
            _SHARED_MOVED.add(key)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("Moving shared entities into the user's vault failed: %s", exc)


def _session():
    from core.database import SessionLocal
    _ensure_shared_moved()
    return SessionLocal()


def _visible(query, model, owner: str):
    from sqlalchemy import or_
    if shared_access(owner):
        if not owner:
            return query.filter(or_(model.owner == "", model.owner.is_(None)))
        return query.filter(or_(model.owner == owner, model.owner == "", model.owner.is_(None)))
    return query.filter(model.owner == owner)


def _visible_read(query, model, owner: str):
    """Read visibility; contacts-book persons readable by all non-``sft_``."""
    from core.database import EntityIndex
    from sqlalchemy import and_, or_
    if shared_access(owner) or model is not EntityIndex or not owner or owner.startswith("sft_"):
        return _visible(query, model, owner)
    return query.filter(or_(
        model.owner == owner,
        and_(or_(model.owner == "", model.owner.is_(None)),
             model.kind == "person", model.origin == "contacts")))


def _iso(value: datetime | None) -> str | None:
    from core.database import utc_iso
    return utc_iso(value)


_DICT_COLUMNS = ("id", "kind", "name", "data", "status", "origin", "text_source", "owner", "created_at",
                 "updated_at", "last_seen_at", "path")


def entity_dict(row, data: dict | None = None) -> dict:
    """Entity from one ``entity_index`` row (trusted sources); ``data`` = its parsed ``data`` if at hand."""
    if data is None:
        data = loads_or(row.data, {})
    out = {
        "id": row.id,
        "kind": data.get("kind") or row.kind or "person",
        "name": data.get("name") or row.name or "",
        "aliases": list(data.get("aliases") or []),
        "summary": data.get("summary") or "",
        "context_words": list(data.get("context_words") or []),
        "facts": list(data.get("facts") or []),
        "emails": list(data.get("emails") or []),
        "phones": list(data.get("phones") or []),
        "address": data.get("address") or "",
        "birthday": data.get("birthday") or "",
        "org": data.get("org") or "",
        "title": data.get("title") or "",
        "notes": data.get("notes") or "",
        "fields": dict(data.get("fields") or {}),
        "status": data.get("status") or row.status or "confirmed",
        "origin": row.origin or "",
        "text_source": row.text_source or row.origin or "user",
        "owner": row.owner or "",
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
        "last_seen_at": _iso(row.last_seen_at),
        "page_path": row.path or "",
    }
    return out


def _clean(entity: dict, data: dict) -> bool:
    """Apply ``data`` fields to entity dict; True if changed."""
    changed = False

    def put(field, value):
        nonlocal changed
        if entity.get(field) != value:
            entity[field] = value
            changed = True

    if "name" in data:
        name = str(data.get("name") or "").strip()[:ENTITY_NAME_MAX_CHARS]
        if not name:
            raise EntityError("name is required")
        put("name", name)
    if "kind" in data:
        put("kind", _kind(data["kind"], entity.get("kind")))
    if "fields" in data and data["fields"] is not None:
        put("fields", _clean_fields(entity.get("fields"), data["fields"]))
    for field in LIST_FIELDS:
        if field in data:
            put(field, _clean_list(data[field]))
    for field in TEXT_FIELDS:
        if field in data:
            put(field, str(data.get(field) or "").strip()[:ENTITY_TEXT_MAX_CHARS])
    if "status" in data:
        status = _status(data["status"])
        if entity.get("status") != status:
            entity["archived"] = _iso(_now()) if status == "archived" else None
        put("status", status)
    return changed


def _get_row(db, owner: str, entity_id: str, *, write: bool = True):
    from core.database import EntityIndex
    visible = _visible if write else _visible_read
    row = visible(db.query(EntityIndex), EntityIndex, owner).filter(EntityIndex.id == str(entity_id or "")).first()
    if row is None:
        raise EntityError("entity not found")
    return row


def backfill_keys() -> int:
    """Lookup keys from pages."""
    return 0


def _page_session():
    from src.vault import store as vs
    _ensure_shared_moved()
    return vs._default_session()


def _edit(owner: Any, entity_id: str, change, *, source: str = "user") -> dict:
    """Apply ``change(sess, row, entity, relations)`` to writable entity; return stored."""
    from core.database import EntityIndex
    from src.entities import vault_entities as ve
    from src.vault import store as vs
    owner = norm_owner(owner)
    with vs._LOCK, ve.writing(source):
        sess = _page_session()
        try:
            row = _get_row(sess, owner, entity_id)
            if ve.refresh(sess, row):
                row = sess.get(EntityIndex, row.id)
            entity = ve.entity_from_row(row)
            relations = ve.relations_on_page(sess, row.id)
            if change(sess, row, entity, relations) is not False:
                ve.write_page(sess, row.owner or "", entity, relations, row=row)
            sess.commit()
            return entity_dict(sess.get(EntityIndex, row.id))
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()


# ── reads ─────────────────────────────────────────────────────────────────

def list_entities(owner: Any, *, kind: str | None = None, status: str | None = None,
                  q: str | None = None, include_archived: bool = False,
                  ids: Iterable[str] | None = None) -> list[dict]:
    """Visible entities by name; archived excluded unless asked."""
    from core.database import EntityIndex
    owner = norm_owner(owner)
    with _session() as db:
        query = _visible_read(db.query(*[getattr(EntityIndex, c) for c in _DICT_COLUMNS]), EntityIndex, owner)
        if kind:
            query = query.filter(EntityIndex.kind == _read_kind(kind))
        if status:
            query = query.filter(EntityIndex.status == _status(status))
        elif not include_archived:
            query = query.filter(EntityIndex.status != "archived")
        if ids is not None:
            query = query.filter(EntityIndex.id.in_(list(ids)))
        raw = query.all()
    if q:
        needle = str(q).strip().lower()
        rows = []
        for r in raw:
            data = loads_or(r.data, {})
            if _data_matches(r, data, needle) or needle in r.id.lower():
                rows.append(entity_dict(r, data))
    else:
        rows = [entity_dict(r) for r in raw]
    rows.sort(key=lambda r: (r["name"].lower(), r["id"]))
    return rows


def _data_matches(row, data: dict, needle: str) -> bool:
    """``_matches`` on a row's parsed data (same fields as ``entity_dict`` gives)."""
    hay = [data.get("name") or row.name or "", data.get("summary") or "", data.get("org") or "",
           data.get("title") or ""]
    for key in ("aliases", "emails", "phones", "context_words"):
        hay += list(data.get(key) or [])
    for value in (data.get("fields") or {}).values():
        hay += list(value) if isinstance(value, list) else [value]
    return any(needle in str(h or "").lower() for h in hay)


def get_entity(owner: Any, entity_id: str, *, with_graph: bool = False) -> dict:
    owner = norm_owner(owner)
    with _session() as db:
        out = entity_dict(_get_row(db, owner, entity_id, write=False))
    if with_graph:
        from src.entities import provenance, shared
        out["relations"] = relations_of(owner, entity_id)
        out["links"] = links_of(owner, entity_id, titles=True)
        out["provenance"] = provenance.for_entity(owner, entity_id, [r["id"] for r in out["relations"]])
        out["shared"] = shared.for_entity(owner, entity_id)
        out["merge_suggestions"] = shared.suggestions(owner, entity_id)
    return out


def find_by_name(owner: Any, name: str) -> list[dict]:
    """Visible non-archived entities whose name/alias equals ``name`` (case-insensitive)."""
    from sqlalchemy import or_
    from core.database import EntityIndex
    key = _key(name)
    if not key:
        return []
    owner = norm_owner(owner)
    with _session() as db:
        rows = _visible_read(db.query(EntityIndex), EntityIndex, owner).filter(
            EntityIndex.status != "archived",
            or_(EntityIndex.name_key == key, EntityIndex.alias_keys.contains(f"\n{key}\n"))).all()
        out = [entity_dict(r) for r in rows]
    out.sort(key=lambda r: (r["name"].lower(), r["id"]))
    return out


def name_key(name: Any) -> str:
    """Match key of a name / alias (case and spacing folded)."""
    return _key(name)


def get_entities(owner: Any, entity_ids: Iterable[str]) -> dict[str, dict]:
    """:func:`get_entity` for many ids in one read; ids not found / not visible left out."""
    from core.database import EntityIndex, query_in
    ids = sorted({str(i) for i in entity_ids if i})
    if not ids:
        return {}
    owner = norm_owner(owner)
    with _session() as db:
        rows = query_in(lambda part: _visible_read(db.query(EntityIndex), EntityIndex, owner).filter(
            EntityIndex.id.in_(part)).all(), ids)
        return {r.id: entity_dict(r) for r in rows}


def find_by_names(owner: Any, names: Iterable[str]) -> dict[str, list[dict]]:
    """:func:`find_by_name` for many names in one read; keyed by :func:`name_key`."""
    from sqlalchemy import or_
    from core.database import EntityIndex, query_in
    from src.constants import ENTITY_NAMES_PER_QUERY
    keys = sorted({k for k in (_key(n) for n in names) if k})
    if not keys:
        return {}
    owner = norm_owner(owner)
    with _session() as db:
        rows = query_in(lambda part: _visible_read(db.query(EntityIndex), EntityIndex, owner).filter(
            EntityIndex.status != "archived",
            or_(EntityIndex.name_key.in_(part), *[EntityIndex.alias_keys.contains(f"\n{k}\n") for k in part])).all(),
            keys, size=ENTITY_NAMES_PER_QUERY)
        found = {r.id: r for r in rows}.values()
        out: dict[str, list[dict]] = {k: [] for k in keys}
        for r in found:
            d = entity_dict(r)
            for k in keys:
                if r.name_key == k or f"\n{k}\n" in (r.alias_keys or ""):
                    out[k].append(d)
    for v in out.values():
        v.sort(key=lambda r: (r["name"].lower(), r["id"]))
    return out


def find_person_by_card(owner: Any, emails: Iterable[str], phones: Iterable[str]) -> dict | None:
    """Visible non-archived person with one of these emails or phones."""
    from core.database import EntityIndex
    emails = {str(e).strip().lower() for e in emails if str(e or "").strip()}
    phones = {str(p).strip() for p in phones if str(p or "").strip()}
    if not emails and not phones:
        return None
    owner = norm_owner(owner)
    with _session() as db:
        query = _visible(db.query(EntityIndex), EntityIndex, owner).filter(
            EntityIndex.kind == "person", EntityIndex.status != "archived")
        for row in query.order_by(EntityIndex.name, EntityIndex.id).all():
            if emails & set(loads_or(row.emails, [])) or phones & set(loads_or(row.phones, [])):
                return entity_dict(row)
    return None


def graph_summary(owner: Any, entity_ids: Iterable[str]) -> dict[str, dict]:
    """Per id: related names, link count, ``last_seen_at`` (bulk ranking)."""
    from core.database import EntityIndex, EntityLink, EntityRelIndex
    from sqlalchemy import func
    ids = [str(i) for i in entity_ids if i]
    out = {i: {"related_names": [], "link_count": 0} for i in ids}
    if not ids:
        return out
    owner = norm_owner(owner)
    with _session() as db:
        rels = _visible(db.query(EntityRelIndex), EntityRelIndex, owner).filter(
            EntityRelIndex.to_id.isnot(None),
            EntityRelIndex.from_id.in_(ids) | EntityRelIndex.to_id.in_(ids)).all()
        other_ids = {r.to_id for r in rels} | {r.from_id for r in rels}
        names = dict(_visible(db.query(EntityIndex), EntityIndex, owner).filter(EntityIndex.id.in_(other_ids))
                     .with_entities(EntityIndex.id, EntityIndex.name).all())
        for r in rels:
            for this, other in ((r.from_id, r.to_id), (r.to_id, r.from_id)):
                if this in out and other in names:
                    out[this]["related_names"].append(names[other])
        counts_ = _visible(db.query(EntityLink), EntityLink, owner).filter(EntityLink.entity_id.in_(ids)) \
            .with_entities(EntityLink.entity_id, func.count(EntityLink.id)).group_by(EntityLink.entity_id).all()
        for entity_id, count in counts_:
            out[entity_id]["link_count"] = int(count)
        for entity_id, seen in _visible(db.query(EntityIndex), EntityIndex, owner).filter(EntityIndex.id.in_(ids)) \
                .with_entities(EntityIndex.id, EntityIndex.last_seen_at).all():
            out[entity_id]["last_seen_at"] = _iso(seen)
    return out


# ── writes ────────────────────────────────────────────────────────────────

def _id_taken(sess, entity_id: str) -> bool:
    from core.database import EntityIndex, VaultPage
    return sess.get(EntityIndex, entity_id) is not None or sess.get(VaultPage, entity_id) is not None


def create_entity(owner: Any, data: dict, *, origin: str = "user", entity_id: str | None = None) -> dict:
    """New entity page; ``entity_id`` kept if free, else minted."""
    from core.database import EntityIndex
    from src.entities import vault_entities as ve
    from src.vault import store as vs
    owner = norm_owner(owner)
    if not str((data or {}).get("name") or "").strip():
        raise EntityError("name is required")
    entity = {"kind": "person", "name": "", "status": "confirmed", "origin": origin, "facts": [], "notes": "",
              "aliases": [], "context_words": [], "emails": [], "phones": [],
              "summary": "", "address": "", "birthday": "", "org": "", "title": "", "fields": {}}
    _clean(entity, {"kind": "person", **(data or {})})
    with vs._LOCK, ve.writing(origin):
        sess = _page_session()
        try:
            row_id = keepable_id(entity_id) or _new_id()
            if _id_taken(sess, row_id):
                row_id = _new_id()
            entity["id"] = row_id
            from src.entities import provenance
            with provenance.creating():
                ve.write_page(sess, owner, entity, [], row=None)
            sess.commit()
            row = sess.get(EntityIndex, row_id)
            if row is None:
                raise EntityError("the entity page could not be indexed")
            return entity_dict(row)
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()


_PROMPT_TEXT_FIELDS = ("name", "aliases", "summary", "notes", "context_words", "org", "title")


def _drop_possible_duplicates(sess, entity_id: str, relations: list) -> None:
    """Accepting entity settles its duplicate hints."""
    from core.database import EntityIndex, EntityRelIndex
    from src.entities import vault_entities as ve
    relations[:] = [r for r in relations if r.get("type") != "possible_duplicate"]
    for src in {r.from_id for r in sess.query(EntityRelIndex).filter(
            EntityRelIndex.type == "possible_duplicate", EntityRelIndex.to_id == entity_id).all()}:
        other = sess.get(EntityIndex, src)
        if other is not None and other.id != entity_id:
            ve.rewrite_relations(sess, other, lambda rels: [
                r for r in rels if not (r.get("type") == "possible_duplicate" and r.get("to_id") == entity_id)])


def update_entity(owner: Any, entity_id: str, data: dict, *, source: str = "user") -> dict:
    """Partial update of present ``data`` keys; ``source`` = who new text counts as."""
    def change(sess, row, entity, relations):
        was_new = entity.get("status") == "new"
        _clean(entity, data or {})
        if was_new and entity.get("status") == "confirmed":
            _drop_possible_duplicates(sess, row.id, relations)
    return _edit(owner, entity_id, change, source=source)


def archive_entity(owner: Any, entity_id: str) -> dict:
    return update_entity(owner, entity_id, {"status": "archived"})


def undo_fingerprint(owner: Any, entity_id: str) -> Optional[str]:
    """Hash of user-changeable state, for Undo check. None when gone."""
    import hashlib
    owner = norm_owner(owner)
    try:
        ent = get_entity(owner, entity_id)
    except EntityError:
        return None
    for key in ("created_at", "updated_at", "last_seen_at", "page_path"):
        ent.pop(key, None)
    rels = sorted((r["id"], r["type"], r["direction"], r["other_id"], r["note"])
                  for r in relations_of(owner, entity_id) if r["type"] != "possible_duplicate")
    links = sorted((r["target_type"], r["target_id"], r["note"]) for r in links_of(owner, entity_id))
    blob = json.dumps({"entity": ent, "relations": rels, "links": links}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def delete_entity(owner: Any, entity_id: str, *, purge: bool = False, source: str = "user") -> None:
    """Page to vault trash; ``purge`` deletes page, links, history for good.

    Other pages' relations to it are rewritten only on purge; on trash they wait (pending, by name) and come
    back with a restore / Undo."""
    from core.database import EntityIndex, EntityRelIndex
    from src.entities import vault_entities as ve
    from src.vault import store as vs
    owner = norm_owner(owner)
    with vs._LOCK, ve.writing(source):
        sess = _page_session()
        try:
            row = _get_row(sess, owner, entity_id)
            if purge:
                for src in {r.from_id for r in sess.query(EntityRelIndex).filter(EntityRelIndex.to_id == row.id).all()}:
                    other = sess.get(EntityIndex, src)
                    if other is not None and other.id != row.id:
                        ve.rewrite_relations(sess, other, lambda rels: [r for r in rels if r.get("to_id") != row.id])
            if purge:
                ve.purge_page(sess, row)
            else:
                ve.trash_page(sess, row)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()


def drop_relations_to_stem(e_owner: Any, stem: str, *, source: str = "system") -> int:
    """A trashed entity page purged: pending relations naming it (by page name) go from the other pages. Returns
    pages rewritten."""
    from core.database import EntityIndex, EntityRelIndex
    from src.entities import vault_entities as ve
    from src.vault import store as vs
    e_owner, key = norm_owner(e_owner), str(stem or "").strip().lower()
    if not key:
        return 0
    done = 0
    with vs._LOCK, ve.writing(source):
        sess = _page_session()
        try:
            rows = sess.query(EntityRelIndex.from_id, EntityRelIndex.to_stem).filter(
                EntityRelIndex.to_id.is_(None), EntityRelIndex.owner == e_owner).all()
            for from_id in {r.from_id for r in rows if (r.to_stem or "").lower() == key}:
                other = sess.get(EntityIndex, from_id)
                if other is None:
                    continue
                ve.rewrite_relations(sess, other, lambda rels: [
                    r for r in rels if r.get("to_id") or (r.get("stem") or "").lower() != key])
                done += 1
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    return done


_ENTITY_ONLY_KEYS = ("type", "kind", "status", "origin", "relation_notes", "relation_dates", "emails", "phones", "context_words",
                     "org", "title", "address", "birthday", "name", "archived", "last_seen") + ENTITY_EXTRA_FIELDS


def _detail_lines(fm: dict) -> list[str]:
    from src.constants import ENTITY_KIND_SPEC
    from src.entities import vault_entities as ve
    labels: dict = {}
    for spec in ENTITY_KIND_SPEC:
        for f in spec["fields"]:
            labels.setdefault(f["key"], f["label"])
    out = []
    for key in ("emails", "phones", "title", "org", "address", "birthday") + ENTITY_EXTRA_FIELDS:
        value = ", ".join(ve._list(fm.get(key))) if isinstance(fm.get(key), list) else ve._text(fm.get(key))
        if value:
            out.append(f"- {labels.get(key, key)}: {' '.join(value.split())}")
    return out


def move_to_wiki(owner: Any, entity_id: str, *, folder: str | None = None, source: str = "user") -> dict:
    """Entity page -> plain wiki page (``folder``, default Knowledge/): card fields under ``## Details``,
    relations under ``## Links``; links to the entity stay wiki links. Returns {path}."""
    from src.constants import VAULT_KNOWLEDGE_FOLDER
    from src.entities import vault_entities as ve
    from src.vault import editor as vault_editor, store as vs
    owner = norm_owner(owner)
    with _session() as db:
        row = _get_row(db, owner, entity_id)
        e_owner, rel, name = row.owner or "", row.path or "", row.name or ""
    if not rel:
        raise EntityError("this entity has no page")
    v_owner = ve.vault_owner(e_owner)
    path = vs.confine(vs.owner_root(v_owner), rel)
    data = path.read_bytes()
    fm_text, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
    fm = vs.parse_frontmatter(fm_text)
    links = [f"- {r['type'].replace('_', ' ')} [[{r['stem']}]]" + (f": {r['note']}" if r.get("note") else "")
             for r in ve.parse_relations(fm) if r["type"] != "possible_duplicate"]
    details = _detail_lines(fm)
    new_body = body.rstrip("\n")
    if details:
        new_body = (new_body + "\n\n## Details\n" + "\n".join(details)).strip("\n")
    if links:
        new_body = (new_body + "\n\n## Links\n" + "\n".join(links)).strip("\n")
    tags = [t for t in ve._list(fm.get("tags")) if not str(t).startswith("entity/")]
    remove = set(_ENTITY_ONLY_KEYS) | set(ve._relation_keys(fm)) | ({"tags"} if not tags and fm.get("tags") else set())
    with ve.writing(source):
        vault_editor.save_page(v_owner, rel, body=new_body + "\n", base_hash=vs._hash(data),
                               set_props={"tags": tags} if tags else None, remove_props=sorted(remove), view=False)
        with vs._LOCK:
            sess = _page_session()
            try:
                ve.on_page_removed(sess, v_owner, entity_id)
                sess.commit()
            except Exception:
                sess.rollback()
                raise
            finally:
                sess.close()
        moved = vault_editor.move_page(v_owner, rel, folder=folder or VAULT_KNOWLEDGE_FOLDER,
                                       title=name if vs.safe_filename(name) else None)
    return {"path": moved.get("path") or rel, "id": entity_id}


_FACT_STOP = frozenset(
    "a an the and or of to in on at by for with from as is are was were be been being has have had "
    "do does did this that these those it its their his her he she they them we our you your i my "
    "who which what also each every very just user user's s".split())
_FACT_NEGATIONS = frozenset("not no never none nobody nothing neither nor without cannot".split())
_FACT_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?", re.UNICODE)


def _fact_words(text: str) -> tuple[frozenset, frozenset]:
    """(content stems, numbers) of fact."""
    import unicodedata
    words, numbers = set(), set()
    for w in _FACT_WORD.findall(unicodedata.normalize("NFKC", str(text or "")).casefold()):
        if w.endswith("n't"):
            words.add("not")
            w = w[:-3]
        if w == "cannot":
            words.add("not")
        w = w.split("'", 1)[0]
        if not w or w in _FACT_STOP:
            continue
        if w.isdigit():
            numbers.add(w.lstrip("0") or "0")
            continue
        for end in ("ing", "ed", "es", "s"):
            if len(w) > len(end) + 2 and w.endswith(end):
                w = w[:-len(end)]
                break
        words.add(w)
    return frozenset(words), frozenset(numbers)


def fact_known(text: str, facts: Iterable[Any], *, similar: bool = True) -> bool:
    """Is ``text`` already in ``facts`` (or, ``similar``, a rewording)?"""
    from src.constants import ENTITY_FACT_SIMILAR
    flat = " ".join(str(text or "").casefold().split())
    words, numbers = _fact_words(text) if similar else (frozenset(), frozenset())
    for fact in facts or []:
        other = fact.get("text") if isinstance(fact, dict) else fact
        if not isinstance(other, str) or not other.strip():
            continue
        if " ".join(other.casefold().split()) == flat:
            return True
        if not similar or not words:
            continue
        o_words, o_numbers = _fact_words(other)
        if o_numbers != numbers or not o_words or (o_words & _FACT_NEGATIONS) != (words & _FACT_NEGATIONS):
            continue
        if words <= o_words or len(words & o_words) / len(words | o_words) >= ENTITY_FACT_SIMILAR:
            return True
    return False


_HUMAN_FACT_SOURCES = ("user", "contacts")


def add_fact(owner: Any, entity_id: str, text: str, *, source: str = "user", date_meta: Optional[dict] = None) -> dict:
    """Add fact to ``## Facts`` unless already known. ``date_meta`` (date_facts.clean_meta): the fact's structured
    date; an exactly known fact gets the date instead."""
    text = " ".join(str(text or "").split())[:ENTITY_TEXT_MAX_CHARS]
    if not text:
        raise EntityError("fact text is required")
    similar = str(source or "user") not in _HUMAN_FACT_SOURCES
    fact = {"text": text, "source": str(source or "user")[:80], "at": _iso(_now()), **(date_meta or {})}

    def change(sess, row, entity, relations):
        facts = list(entity.get("facts") or [])
        if fact_known(text, [f for f in facts if isinstance(f, dict)], similar=similar):
            fold = " ".join(text.casefold().split())
            same = next((f for f in facts if isinstance(f, dict)
                         and " ".join(str(f.get("text") or "").casefold().split()) == fold), None)
            if not date_meta or same is None:
                return False
            same.update(date_meta)
            entity["facts"] = facts
            return None
        facts.append(fact)
        entity["facts"] = facts[-ENTITY_FACTS_MAX:]
    return _edit(owner, entity_id, change, source=source)


def add_facts(owner: Any, entity_id: str, facts: Iterable[tuple[str, str]]) -> dict:
    """Many facts in one write (import); newest ENTITY_FACTS_MAX kept."""
    items = list(facts)[-ENTITY_FACTS_MAX:]

    def change(sess, row, entity, relations):
        current = list(entity.get("facts") or [])
        seen = {str(f.get("text") or "").lower() for f in current if isinstance(f, dict)}
        now = _iso(_now())
        added = False
        for text, source in items:
            text = str(text or "").strip()[:ENTITY_TEXT_MAX_CHARS]
            if not text or text.lower() in seen:
                continue
            seen.add(text.lower())
            current.append({"text": text, "source": str(source or "user")[:80], "at": now})
            added = True
        if not added:
            return False
        entity["facts"] = current[-ENTITY_FACTS_MAX:]
    sources = {str(src or "user") for _t, src in items}
    return _edit(owner, entity_id, change, source=sources.pop() if len(sources) == 1 else "import")


def set_facts(owner: Any, entity_id: str, facts: list, *, source: str = "user") -> dict:
    """Replace fact list (draft-card undo)."""
    def change(sess, row, entity, relations):
        entity["facts"] = [f for f in (facts or []) if isinstance(f, dict) and str(f.get("text") or "").strip()]
    return _edit(owner, entity_id, change, source=source)


def add_alias(owner: Any, entity_id: str, alias: str, *, source: str = "user") -> dict:
    current = get_entity(owner, entity_id)
    return update_entity(owner, entity_id, {"aliases": current["aliases"] + [alias]}, source=source)


def touch(owner: Any, entity_ids: Iterable[str]) -> None:
    """Record recency on index row, never page."""
    from core.database import EntityIndex
    ids = [str(i) for i in entity_ids if i]
    if not ids:
        return
    owner = norm_owner(owner)
    from src.constants import ENTITY_TOUCH_MIN_SECONDS
    now = _now()
    with _session() as db:
        due = []
        for row in _visible(db.query(EntityIndex), EntityIndex, owner).filter(EntityIndex.id.in_(ids)).all():
            seen = row.last_seen_at
            if seen is None or (now - seen).total_seconds() >= ENTITY_TOUCH_MIN_SECONDS:
                due.append(row.id)
        if due:
            from sqlalchemy import update as sa_update
            db.execute(sa_update(EntityIndex).where(EntityIndex.id.in_(due))
                       .values(last_seen_at=now).execution_options(synchronize_session=False))
            db.commit()


# ── relations ─────────────────────────────────────────────────────────────

def _stem_of(sess, entity_id: str) -> str:
    from pathlib import Path
    from core.database import EntityIndex
    row = sess.get(EntityIndex, entity_id)
    return Path(row.path).stem if row is not None and row.path else ""


def relation_type(value: Any) -> str:
    """Normalised relation; one of ENTITY_RELATIONS or EntityError."""
    from src.constants import ENTITY_DUPLICATE_RELATION, ENTITY_RELATIONS
    rel = "_".join(str(value or "related_to").strip().lower().split()) or "related_to"
    if rel not in ENTITY_RELATIONS and rel != ENTITY_DUPLICATE_RELATION:
        raise EntityError(f"relation must be one of: {', '.join(ENTITY_RELATIONS)}")
    return rel


def _dates(since: Any, until: Any) -> tuple[Optional[str], Optional[str]]:
    """checked (since, until); YYYY[-MM[-DD]], since <= until."""
    from src.entities.vault_entities import partial_date
    try:
        a, b = partial_date(since), partial_date(until)
    except ValueError as exc:
        raise EntityError(str(exc)) from None
    if a and b and a[:len(b)] > b:
        raise EntityError("since must not be after until")
    return a, b


_KEEP = object()


def _relate_on_page(sess, owner: str, from_id: str, to_id: str, rel_type: str, note: str,
                    since: Any = _KEEP, until: Any = _KEEP) -> tuple[dict, str]:
    """Add relation to ``from`` page (open page session); an existing one takes given dates."""
    from core.database import EntityIndex, EntityRelIndex
    from src.entities import vault_entities as ve
    rel_type = relation_type(rel_type)
    if str(from_id) == str(to_id):
        raise EntityError("an entity cannot relate to itself")
    row = _get_row(sess, owner, from_id)
    _get_row(sess, owner, to_id)
    ve.refresh(sess, row)
    row = sess.get(EntityIndex, from_id)
    relations = ve.relations_on_page(sess, from_id)
    dated = since is not _KEEP or until is not _KEEP
    new_since, new_until = _dates(None if since is _KEEP else since, None if until is _KEEP else until)
    for r in relations:
        if r.get("to_id") == to_id and r.get("type") == rel_type:
            if dated and (r.get("since"), r.get("until")) != (
                    new_since if since is not _KEEP else r.get("since"), new_until if until is not _KEEP else r.get("until")):
                if since is not _KEEP:
                    r["since"] = new_since
                if until is not _KEEP:
                    r["until"] = new_until
                ve.write_page(sess, row.owner or "", ve.entity_from_row(row), relations, row=row)
            return {"id": ve._rel_id(from_id, rel_type, r.get("stem") or ""), "from_id": from_id, "to_id": to_id,
                    "type": rel_type, "note": r.get("note") or "", "since": r.get("since"),
                    "until": r.get("until")}, rel_type
    count = sess.query(EntityRelIndex).filter(
        (EntityRelIndex.from_id == from_id) | (EntityRelIndex.to_id == from_id)).count()
    if count >= ENTITY_RELATIONS_MAX:
        raise EntityError(f"an entity can have at most {ENTITY_RELATIONS_MAX} relations")
    stem = _stem_of(sess, to_id)
    note = " ".join(str(note or "").split())[:ENTITY_TEXT_MAX_CHARS]
    relations.append({"type": rel_type, "to_id": to_id, "stem": stem, "note": note, "since": new_since,
                      "until": new_until})
    ve.write_page(sess, row.owner or "", ve.entity_from_row(row), relations, row=row)
    return {"id": ve._rel_id(from_id, rel_type, stem), "from_id": from_id, "to_id": to_id, "type": rel_type,
            "note": note, "since": new_since, "until": new_until}, rel_type


def relate(owner: Any, from_id: str, to_id: str, rel_type: str = "related_to", note: str = "",
           *, source: str = "user", since: Any = _KEEP, until: Any = _KEEP) -> dict:
    """``since`` / ``until`` (YYYY[-MM[-DD]], "" clears) set on a new or existing relation."""
    from src.entities import vault_entities as ve
    from src.vault import store as vs
    owner = norm_owner(owner)
    with vs._LOCK, ve.writing(source):
        sess = _page_session()
        try:
            out, _ = _relate_on_page(sess, owner, from_id, to_id, rel_type, note, since, until)
            sess.commit()
            return out
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()


def relate_many(owner: Any, relations: Iterable[tuple]) -> int:
    """Import relations; invalid skipped. Returns stored count."""
    from src.entities import vault_entities as ve
    from src.vault import store as vs
    owner = norm_owner(owner)
    stored = 0
    with vs._LOCK, ve.writing("import"):
        sess = _page_session()
        try:
            for rel in relations:
                try:
                    try:
                        _relate_on_page(sess, owner, *rel[:6])
                    except EntityError:
                        if len(rel) <= 4:
                            raise
                        _relate_on_page(sess, owner, *rel[:4])
                    stored += 1
                except EntityError:
                    continue
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    return stored


def set_relation_dates(owner: Any, relation_id: str, since: Any = _KEEP, until: Any = _KEEP,
                       *, source: str = "user") -> dict:
    """Dates of one relation (either end may edit it); returns the relation."""
    from core.database import EntityRelIndex
    from src.entities import vault_entities as ve
    from src.vault import store as vs
    owner = norm_owner(owner)
    with vs._LOCK, ve.writing(source):
        sess = _page_session()
        try:
            rel = _visible(sess.query(EntityRelIndex), EntityRelIndex, owner).filter(
                EntityRelIndex.id == relation_id).first()
            if rel is None or not rel.to_id:
                raise EntityError("relation not found")
            args = (rel.from_id, rel.to_id, rel.type, rel.note or "")
            sess.expunge(rel)
            out, _ = _relate_on_page(sess, owner, *args, since, until)
            sess.commit()
            return out
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()


def unrelate(owner: Any, relation_id: str) -> None:
    from core.database import EntityIndex, EntityRelIndex
    from src.entities import vault_entities as ve
    from src.vault import store as vs
    owner = norm_owner(owner)
    with vs._LOCK, ve.writing("user"):
        sess = _page_session()
        try:
            rel = _visible(sess.query(EntityRelIndex), EntityRelIndex, owner).filter(
                EntityRelIndex.id == relation_id).first()
            if rel is None:
                raise EntityError("relation not found")
            row = sess.get(EntityIndex, rel.from_id)
            if row is None:
                raise EntityError("relation not found")
            gone_type, gone_stem = rel.type, (rel.to_stem or "").lower()
            ve.rewrite_relations(sess, row, lambda rels: [
                r for r in rels if not (r.get("type") == gone_type and (
                    (rel.to_id and r.get("to_id") == rel.to_id) or (r.get("stem") or "").lower() == gone_stem))])
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()


def relations_of(owner: Any, entity_id: str) -> list[dict]:
    """Both directions, with other entity's name and kind."""
    from core.database import EntityIndex, EntityRelIndex
    from src.entities import vault_entities as ve
    owner = norm_owner(owner)
    with _session() as db:
        rows = _visible(db.query(EntityRelIndex), EntityRelIndex, owner).filter(
            EntityRelIndex.to_id.isnot(None),
            (EntityRelIndex.from_id == entity_id) | (EntityRelIndex.to_id == entity_id)).all()
        other_ids = {r.to_id if r.from_id == entity_id else r.from_id for r in rows}
        others = {e.id: e for e in _visible(db.query(EntityIndex), EntityIndex, owner).filter(
            EntityIndex.id.in_(other_ids)).all()}
        out = []
        for r in rows:
            other_id = r.to_id if r.from_id == entity_id else r.from_id
            other = others.get(other_id)
            if other is None:
                continue
            out.append({"id": r.id, "type": r.type, "direction": "out" if r.from_id == entity_id else "in",
                        "other_id": other_id, "other_name": other.name, "other_kind": other.kind,
                        "note": r.note or "",
                        "since": r.since or None, "until": r.until or None,
                        "current": ve.relation_current(r.until),
                        "source": r.source or "system",
                        "other_origin": other.origin or "system",
                        "other_text_source": other.text_source or other.origin or "system"})
        return out


def possible_duplicates(owner: Any, entity_ids: Iterable[str]) -> dict[str, list[dict]]:
    """Per id, visible ``possible_duplicate`` partners (either way)."""
    from core.database import EntityIndex, EntityRelIndex
    ids = [str(i) for i in entity_ids if i]
    if not ids:
        return {}
    owner = norm_owner(owner)
    with _session() as db:
        rels = _visible(db.query(EntityRelIndex), EntityRelIndex, owner).filter(
            EntityRelIndex.type == "possible_duplicate", EntityRelIndex.to_id.isnot(None),
            (EntityRelIndex.from_id.in_(ids)) | (EntityRelIndex.to_id.in_(ids))).all()
        other_ids = {r.to_id if r.from_id in ids else r.from_id for r in rels}
        others = {e.id: e for e in _visible(db.query(EntityIndex), EntityIndex, owner).filter(
            EntityIndex.id.in_(other_ids), EntityIndex.status != "archived").all()}
        out: dict[str, list[dict]] = {}
        for r in rels:
            mine, other_id = (r.from_id, r.to_id) if r.from_id in ids else (r.to_id, r.from_id)
            other = others.get(other_id)
            if other is None or any(d["id"] == other_id for d in out.get(mine, [])):
                continue
            summary = (loads_or(other.data, {}).get("summary") or "")[:160]
            out.setdefault(mine, []).append({"id": other.id, "name": other.name, "kind": other.kind,
                                             "summary": summary})
        return out


def _owned_by(row_owner: Any, owner: str) -> bool:
    row_owner = norm_owner(row_owner)
    return row_owner == owner or (not row_owner and shared_access(owner))


def _memory_entries(memory_manager=None) -> list[dict]:
    """Memories via MemoryManager."""
    if memory_manager is None:
        try:
            from src.agent import ai_interaction
            memory_manager = getattr(ai_interaction, "_memory_manager", None)
        except Exception:
            memory_manager = None
    if memory_manager is not None:
        try:
            return [e for e in memory_manager.load_all() if isinstance(e, dict)]
        except Exception:
            return []
    try:
        from src.vault import memories as vault_memories
        return [e for e in vault_memories.load() if isinstance(e, dict)]
    except Exception:
        return []


def _own_memory(owner: str, memory_id: str, memory_manager=None) -> Optional[dict]:
    for entry in _memory_entries(memory_manager):
        if str(entry.get("id")) == str(memory_id):
            return entry if _owned_by(entry.get("owner"), owner) else None
    return None


def _target_exists(db, owner: str, target_type: str, target_id: str, memory_manager=None) -> bool:
    """Linked item exists and caller may see it; emails/files opaque, re-check."""
    from core import database as m
    if target_type in ("email", "file"):
        return True
    if target_type == "memory":
        return _own_memory(owner, target_id, memory_manager) is not None
    if target_type == "event":
        row = db.query(m.CalendarEvent).filter(m.CalendarEvent.uid == target_id).first()
        if row is None:
            return False
        cal = db.query(m.CalendarCal).filter(m.CalendarCal.id == row.calendar_id).first()
        return cal is not None and _owned_by(cal.owner, owner)
    if target_type == "note":
        from src.vault import notes as vault_notes
        note = vault_notes.get_note(target_id)
        return note is not None and _owned_by(note.owner, owner)
    if target_type == "project":
        row = db.query(m.Project).filter(m.Project.id == target_id).first()
        return row is not None and row.status != "trashed" and _owned_by(row.owner, owner)
    model = {"task": m.TaskItem, "document": m.Document,
             "chat": m.Session}.get(target_type)
    if model is None:
        return False
    row = db.query(model).filter(model.id == target_id).first()
    if row is None or getattr(row, "deleted_at", None) is not None:
        return False
    return _owned_by(getattr(row, "owner", None), owner)


def _link_in(db, owner: str, entity_id: str, target_type: str, target_id: str, note: str = "",
             memory_manager=None):
    from core.database import EntityLink
    target_type = str(target_type or "").strip().lower()
    if target_type not in ENTITY_LINK_TARGETS:
        raise EntityError(f"target_type must be one of: {', '.join(ENTITY_LINK_TARGETS)}")
    target_id = str(target_id or "").strip()[:ENTITY_NAME_MAX_CHARS]
    if not target_id:
        raise EntityError("target_id is required")
    _get_row(db, owner, entity_id)
    if not _target_exists(db, owner, target_type, target_id, memory_manager):
        raise EntityError(f"{target_type} {target_id} not found")
    existing = db.query(EntityLink).filter(
        EntityLink.owner == owner, EntityLink.entity_id == entity_id,
        EntityLink.target_type == target_type, EntityLink.target_id == target_id).first()
    if existing is None:
        if db.query(EntityLink).filter(EntityLink.entity_id == entity_id).count() >= ENTITY_LINKS_MAX:
            raise EntityError(f"an entity can have at most {ENTITY_LINKS_MAX} links")
        existing = EntityLink(id=_new_id(), owner=owner, entity_id=entity_id, target_type=target_type,
                              target_id=target_id, note=str(note or "")[:ENTITY_TEXT_MAX_CHARS] or None)
        db.add(existing)
        db.flush()
    return existing, target_type, target_id


def link(owner: Any, entity_id: str, target_type: str, target_id: str, note: str = "",
         *, memory_manager=None) -> dict:
    from core.database import EntityLink
    owner = norm_owner(owner)
    with _session() as db:
        before = {r[0] for r in db.query(EntityLink.id).filter(EntityLink.entity_id == entity_id).all()}
        existing, target_type, target_id = _link_in(db, owner, entity_id, target_type, target_id, note,
                                                    memory_manager)
        db.commit()
        return {"id": existing.id, "entity_id": entity_id, "target_type": target_type,
                "target_id": target_id, "note": existing.note or "",
                "created": existing.id not in before}


def undo_link(owner: Any, *, link_id: str) -> None:
    """Undo of one agent ``link`` (src/data/bulk_tidy._INTERNAL_UNDO): that link only."""
    unlink(owner, link_id)


def link_many(owner: Any, links: Iterable[tuple[str, str, str, str]], *, memory_manager=None) -> int:
    """Import links in one transaction; each target still checked."""
    owner = norm_owner(owner)
    stored = 0
    with _session() as db:
        for entity_id, target_type, target_id, note in links:
            try:  # all refusals before any add
                _link_in(db, owner, entity_id, target_type, target_id, note, memory_manager)
                stored += 1
            except EntityError:
                continue
        db.commit()
    return stored


def unlink(owner: Any, link_id: str) -> dict:
    """Remove one link -> what it was (entity_id, target_type, target_id, note)."""
    from core.database import EntityLink
    owner = norm_owner(owner)
    with _session() as db:
        row = _visible(db.query(EntityLink), EntityLink, owner).filter(EntityLink.id == link_id).first()
        if row is None:
            raise EntityError("link not found")
        gone = {"entity_id": row.entity_id, "target_type": row.target_type, "target_id": row.target_id,
                "note": row.note or ""}
        db.delete(row)
        db.commit()
        return gone


def undo_unlink(owner: Any, *, entity_id: str, target_type: str, target_id: str, note: str = "") -> None:
    """Undo of one agent ``unlink`` (src/data/bulk_tidy._INTERNAL_UNDO): the link back."""
    link(owner, entity_id, target_type, target_id, note)


def links_of(owner: Any, entity_id: str, *, titles: bool = False) -> list[dict]:
    """Links from entity; ``titles`` adds visible item titles."""
    from core.database import EntityLink
    owner = norm_owner(owner)
    with _session() as db:
        rows = _visible(db.query(EntityLink), EntityLink, owner).filter(EntityLink.entity_id == entity_id).all()
        out = [{"id": r.id, "target_type": r.target_type, "target_id": r.target_id, "note": r.note or ""}
               for r in rows]
        if titles:
            names = _target_titles(db, owner, [(r["target_type"], r["target_id"]) for r in out])
            for r in out:
                r["title"] = names.get((r["target_type"], r["target_id"]), "")
        return out


_TITLE_MAX = 120


def _target_titles(db, owner: str, targets: list[tuple[str, str]]) -> dict[tuple[str, str], str]:
    """(type, id) -> short title for visible linked items. Emails/files: id is label."""
    from core import database as m
    by_type: dict[str, set[str]] = {}
    for t_type, t_id in targets:
        by_type.setdefault(t_type, set()).add(t_id)
    out: dict[tuple[str, str], str] = {}
    specs = {"task": (m.TaskItem, m.TaskItem.id, "title"),
             "document": (m.Document, m.Document.id, "title"),
             "chat": (m.Session, m.Session.id, "name"),
             "project": (m.Project, m.Project.id, "name")}
    for t_type, ids in by_type.items():
        if t_type in ("email", "file"):
            for t_id in ids:
                out[(t_type, t_id)] = t_id[:_TITLE_MAX]
        elif t_type == "memory":
            for entry in _memory_entries():
                mid = str(entry.get("id"))
                if mid in ids and _owned_by(entry.get("owner"), owner):
                    out[("memory", mid)] = str(entry.get("text") or "").strip()[:_TITLE_MAX]
        elif t_type == "event":
            rows = db.query(m.CalendarEvent).filter(m.CalendarEvent.uid.in_(ids)).all()
            cals = {c.id: c for c in db.query(m.CalendarCal).filter(
                m.CalendarCal.id.in_({r.calendar_id for r in rows})).all()}
            for r in rows:
                cal = cals.get(r.calendar_id)
                if cal is not None and _owned_by(cal.owner, owner):
                    out[("event", r.uid)] = (r.summary or "")[:_TITLE_MAX]
        elif t_type == "note":
            from src.vault import notes as vault_notes
            for n in vault_notes.list_notes(vault_notes.ANY, archived=None, ids=ids):
                if _owned_by(n.owner, owner):
                    out[("note", n.id)] = str(n.title or "").strip()[:_TITLE_MAX]
        elif t_type in specs:
            model, id_col, field = specs[t_type]
            for r in db.query(model).filter(id_col.in_(ids)).all():
                if getattr(r, "deleted_at", None) is not None:
                    continue
                if _owned_by(getattr(r, "owner", None), owner):
                    out[(t_type, r.id)] = str(getattr(r, field, "") or "").strip()[:_TITLE_MAX]
    return out


def entities_for_target(owner: Any, target_type: str, target_id: str) -> list[dict]:
    """Caller's visible non-archived entities linked to item, with link id."""
    from core.database import EntityIndex, EntityLink
    owner = norm_owner(owner)
    target_type = str(target_type or "").strip().lower()
    if target_type not in ENTITY_LINK_TARGETS:
        raise EntityError(f"target_type must be one of: {', '.join(ENTITY_LINK_TARGETS)}")
    with _session() as db:
        links = _visible(db.query(EntityLink), EntityLink, owner).filter(
            EntityLink.target_type == target_type, EntityLink.target_id == str(target_id or "")).all()
        if not links:
            return []
        rows = {r.id: r for r in _visible(db.query(EntityIndex), EntityIndex, owner).filter(
            EntityIndex.id.in_({ln.entity_id for ln in links}), EntityIndex.status != "archived").all()}
        out = []
        for ln in links:
            row = rows.get(ln.entity_id)
            if row is not None:
                out.append({"link_id": ln.id, "id": row.id, "name": row.name or "", "kind": row.kind,
                            "status": row.status or "confirmed"})
    out.sort(key=lambda r: (r["name"].lower(), r["id"]))
    return out


def entities_by_target(owner: Any, target_type: str) -> dict[str, list[dict]]:
    """Target id -> linked entities, one type (memory list chips)."""
    from core.database import EntityIndex, EntityLink
    owner = norm_owner(owner)
    target_type = str(target_type or "").strip().lower()
    if target_type not in ENTITY_LINK_TARGETS:
        raise EntityError(f"target_type must be one of: {', '.join(ENTITY_LINK_TARGETS)}")
    with _session() as db:
        links = _visible(db.query(EntityLink), EntityLink, owner).filter(
            EntityLink.target_type == target_type).all()
        if not links:
            return {}
        rows = {r.id: r for r in _visible(db.query(EntityIndex), EntityIndex, owner).filter(
            EntityIndex.id.in_({ln.entity_id for ln in links}), EntityIndex.status != "archived").all()}
    out: dict[str, list[dict]] = {}
    for ln in links:
        row = rows.get(ln.entity_id)
        if row is not None:
            out.setdefault(ln.target_id, []).append({"id": row.id, "name": row.name or "", "kind": row.kind})
    for items in out.values():
        items.sort(key=lambda r: (r["name"].lower(), r["id"]))
    return out


def graph_pairs(owner: Any) -> list[tuple[str, str]]:
    """(entity page id, vault page id) per memory / note link; memory = its category page."""
    from core.database import EntityLink
    owner = norm_owner(owner)
    with _session() as db:
        links = [(ln.entity_id, ln.target_type, ln.target_id) for ln in _visible(
            db.query(EntityLink), EntityLink, owner).filter(EntityLink.target_type.in_(("memory", "note"))).all()]
    mem_ids = {t_id for _e, t_type, t_id in links if t_type == "memory"}
    pages: dict[str, str] = {}
    if mem_ids:
        try:
            from core.database import MemoryIndex
            from src.vault import memories as vault_memories
            sess = vault_memories._session()
            try:
                for r in sess.query(MemoryIndex).filter(
                        MemoryIndex.id.in_(mem_ids), MemoryIndex.root == vault_memories._root_key(),
                        MemoryIndex.removed.is_(False)).all():
                    if r.page_id and _owned_by(r.owner, owner):
                        pages[r.id] = r.page_id
            finally:
                sess.close()
        except Exception:
            import logging
            logging.getLogger(__name__).warning("entity graph: memory pages unavailable", exc_info=True)
    out = []
    for entity_id, t_type, t_id in links:
        page = pages.get(t_id) if t_type == "memory" else t_id
        if page and page != entity_id:
            out.append((entity_id, page))
    return out


def target_ids(owner: Any, entity_id: str, target_type: str) -> list[str]:
    """Ids of linked items of one type (filters)."""
    return [ln["target_id"] for ln in links_of(owner, entity_id) if ln["target_type"] == target_type]


_STALE_CHECKED: dict[str, float] = {}
_STALE_LOCK = threading.Lock()


def _stale_due(owner: str) -> bool:
    """reads (counts / inbox / extraction) run the pass once per ENTITY_AUTO_ACCEPT_CHECK_SECONDS."""
    import time
    from src.constants import ENTITY_AUTO_ACCEPT_CHECK_SECONDS
    now = time.monotonic()
    with _STALE_LOCK:
        last = _STALE_CHECKED.get(owner)
        if last is not None and now - last < ENTITY_AUTO_ACCEPT_CHECK_SECONDS:
            return False
        _STALE_CHECKED[owner] = now
        return True


def _page_level(entity_id: str) -> Optional[str]:
    """Current trust level of the entity's page (status rewrite keeps it)."""
    from core.database import VaultPage
    from src.vault import trust as vault_trust
    with _session() as db:
        page = db.get(VaultPage, entity_id)
        if page is None:
            return None
        return vault_trust.page_levels(db, page.owner, [page], commit=False).get(entity_id)


def accept_stale_new(owner: Any) -> int:
    """Entities are accepted at once; any page still marked "new" (made before that, or edited by hand) ->
    confirmed. Page trust level unchanged. Returns count. Never raises."""
    from core.database import EntityIndex
    from src.vault import history as vault_history
    owner = norm_owner(owner)
    try:
        with _session() as db:
            ids = [r[0] for r in _visible(db.query(EntityIndex.id), EntityIndex, owner)
                   .filter(EntityIndex.status == "new").all()]
    except Exception:
        import logging
        logging.getLogger(__name__).warning("stale new entities not checked", exc_info=True)
        return 0
    done = 0
    for entity_id in ids:
        try:
            level = _page_level(entity_id)
            with vault_history.actor("system", reason="entity:auto-accept", trust=level):
                update_entity(owner, entity_id, {"status": "confirmed"}, source="auto-accept")
            done += 1
        except Exception:
            import logging
            logging.getLogger(__name__).warning("new entity %s not auto-accepted", entity_id, exc_info=True)
    return done


def _accept_stale_throttled(owner: str) -> None:
    if _stale_due(owner):
        accept_stale_new(owner)


def new_inbox(owner: Any, limit: int) -> tuple[int, list[dict]]:
    """"New" inbox size + newest ``limit`` rows."""
    from sqlalchemy import func
    from core.database import EntityIndex
    owner = norm_owner(owner)
    _accept_stale_throttled(owner)
    with _session() as db:
        query = _visible(db.query(EntityIndex), EntityIndex, owner).filter(EntityIndex.status == "new")
        total = int(query.with_entities(func.count(EntityIndex.id)).scalar() or 0)
        rows = [] if not total or limit <= 0 else [
            entity_dict(r) for r in query.order_by(EntityIndex.created_at.desc(), EntityIndex.id)
            .limit(int(limit)).all()]
    return total, rows


def counts(owner: Any) -> dict:
    """Panel counters: non-archived per kind, ``new`` inbox, archive."""
    from sqlalchemy import func
    from core.database import EntityIndex
    owner = norm_owner(owner)
    _accept_stale_throttled(owner)
    with _session() as db:
        rows = _visible(db.query(EntityIndex), EntityIndex, owner).with_entities(
            EntityIndex.kind, EntityIndex.status, func.count(EntityIndex.id)).group_by(
            EntityIndex.kind, EntityIndex.status).all()
    by_kind = {k: 0 for k in ENTITY_KINDS}
    out = {"by_kind": by_kind, "all": 0, "new": 0, "archived": 0}
    for kind, status, n in rows:
        if status == "archived":
            out["archived"] += int(n)
            continue
        if status == "new":
            out["new"] += int(n)
        by_kind[kind] = by_kind.get(kind, 0) + int(n)
        out["all"] += int(n)
    return out


class FactMismatch(EntityError):
    """Fact at index isn't the one caller saw (list moved)."""


def remove_fact(owner: Any, entity_id: str, index: int, text: Optional[str] = None) -> dict:
    """Drop fact at ``index``; ``text`` must still match, else FactMismatch."""
    def change(sess, row, entity, relations):
        facts = list(entity.get("facts") or [])
        if not 0 <= int(index) < len(facts):
            raise EntityError("fact not found")
        if text is not None:
            current = facts[int(index)]
            current_text = current.get("text") if isinstance(current, dict) else str(current)
            if (current_text or "") != text:
                raise FactMismatch("that fact changed; reload the entity and try again")
        del facts[int(index)]
        entity["facts"] = facts
    return _edit(owner, entity_id, change, source="user")


def _move_provenance(sess, keep_id: str, drop_id: str, keep_stem: str) -> None:
    """Merge: drop's provenance rows onto keep, relation keys re-made for the new ends."""
    from core.database import EntityProvenance
    from src.entities import vault_entities as ve
    for row in sess.query(EntityProvenance).filter(EntityProvenance.entity_id == drop_id).all():
        row.entity_id = keep_id
        if row.key.startswith("rel:"):
            row.key = f"rel:{ve._rel_id(keep_id, (row.value or '').split('|', 1)[0], row.other_name or '')}"
    for row in sess.query(EntityProvenance).filter(EntityProvenance.other_id == drop_id).all():
        row.key = f"rel:{ve._rel_id(row.entity_id, (row.value or '').split('|', 1)[0], keep_stem)}"
        row.other_id, row.other_name = keep_id, keep_stem
    sess.flush()


_MERGE_LINK_COLS = ("id", "owner", "entity_id", "target_type", "target_id", "note")
_MERGE_PROV_COLS = ("id", "entity_id", "key", "other_id", "other_name")
_MERGE_CHECK_COLS = ("id", "status", "draft", "target", "updated_at")


def _merge_snapshot(sess, keep_id: str, drop_id: str) -> dict:
    """DB rows a merge rewrites (links, provenance, open checks, not-same marks), for its Undo. Pages are covered
    by the merge's vault job."""
    from sqlalchemy import or_
    from core.database import EntityLink, EntityNotSame, EntityProvenance, EntityQuestion
    from src.constants import ENTITY_CHECK_ABOUT

    def cols(row, names):
        return {c: getattr(row, c) for c in names}
    links = [cols(r, _MERGE_LINK_COLS) for r in sess.query(EntityLink).filter(
        EntityLink.entity_id.in_((keep_id, drop_id))).all()]
    prov = [cols(r, _MERGE_PROV_COLS) for r in sess.query(EntityProvenance).filter(
        or_(EntityProvenance.entity_id == drop_id, EntityProvenance.other_id == drop_id)).all()]
    checks = [cols(r, _MERGE_CHECK_COLS) for r in sess.query(EntityQuestion).filter(
        EntityQuestion.status == "pending", EntityQuestion.about == ENTITY_CHECK_ABOUT).all()
        if r.target == drop_id or drop_id in (r.draft or "")]
    not_same = [{"id": r.id, "owner": r.owner, "at": r.at} for r in sess.query(EntityNotSame).filter(
        or_(EntityNotSame.id.like(f"{drop_id}|%"), EntityNotSame.id.like(f"%|{drop_id}"))).all()]
    return {"keep_id": keep_id, "drop_id": drop_id, "links": links, "provenance": prov, "checks": checks,
            "not_same": not_same}


def undo_merge(owner: Any, *, keep_id: str, drop_id: str, links: list, provenance: list, checks: list,
               not_same: list) -> None:
    """Undo of one ``merge`` (src/data/bulk_tidy._INTERNAL_UNDO), after its vault job put the pages back: links,
    provenance, open checks and not-same marks return to their pre-merge rows."""
    from core.database import EntityIndex, EntityLink, EntityNotSame, EntityProvenance, EntityQuestion
    owner = norm_owner(owner)
    with _session() as db:
        if db.get(EntityIndex, drop_id) is None:
            raise EntityError("the merged entity's page was not restored (changed since?)")
        for item in links:
            row = db.get(EntityLink, item["id"])
            if row is None:
                db.add(EntityLink(**item))
            else:
                for k, v in item.items():
                    setattr(row, k, v)
        for item in provenance:
            row = db.get(EntityProvenance, item["id"])
            if row is not None:
                for k, v in item.items():
                    setattr(row, k, v)
        for item in checks:
            row = db.get(EntityQuestion, item["id"])
            if row is not None:
                for k, v in item.items():
                    setattr(row, k, v)
        for item in not_same:
            if db.get(EntityNotSame, item["id"]) is None:
                db.add(EntityNotSame(**item))
        db.commit()


def merge(owner: Any, keep_id: str, drop_id: str, *, undo_out: Optional[dict] = None) -> dict:
    """Fold ``drop`` into ``keep``; same owner only, private facts never reach shared. ``undo_out``  receives the
    DB snapshot ``undo_merge`` needs."""
    from pathlib import Path
    from core.database import EntityIndex, EntityLink, EntityRelIndex
    from src.entities import vault_entities as ve
    from src.vault import store as vs
    owner = norm_owner(owner)
    if str(keep_id) == str(drop_id):
        raise EntityError("cannot merge an entity into itself")
    from contextlib import ExitStack
    from src.entities import provenance, shared
    with vs._LOCK, ve.writing("user"), ExitStack() as stack:
        sess = _page_session()
        try:
            keep_row = _get_row(sess, owner, keep_id)
            drop_row = _get_row(sess, owner, drop_id)
            if norm_owner(keep_row.owner) != norm_owner(drop_row.owner):
                raise EntityError("can only merge entities with the same owner (a shared one and a private one stay apart)")
            for r in (keep_row, drop_row):
                ve.refresh(sess, r)
            keep_row, drop_row = sess.get(EntityIndex, keep_id), sess.get(EntityIndex, drop_id)
            keep, drop = ve.entity_from_row(keep_row), ve.entity_from_row(drop_row)
            if undo_out is not None:
                undo_out.update(_merge_snapshot(sess, keep_id, drop_id))
            stack.enter_context(provenance.source("merge", f"Merged from {drop.get('name') or ''}", confirmed=None))
            aliases = list(keep.get("aliases") or []) + [drop.get("name") or ""] + list(drop.get("aliases") or [])
            keep["aliases"] = [a for a in _clean_list(aliases) if a.lower() != (keep.get("name") or "").lower()]
            for field in ("context_words", "emails", "phones"):
                keep[field] = _clean_list(list(keep.get(field) or []) + list(drop.get(field) or []))
            facts = list(keep.get("facts") or [])
            seen = {str(f.get("text") or "").lower() for f in facts if isinstance(f, dict)}
            for fact in drop.get("facts") or []:
                if isinstance(fact, dict) and str(fact.get("text") or "").lower() not in seen:
                    facts.append(fact)
            keep["facts"] = facts[-ENTITY_FACTS_MAX:]
            for field in TEXT_FIELDS:
                if not keep.get(field) and drop.get(field):
                    keep[field] = drop[field]
            keep["fields"] = {**(drop.get("fields") or {}), **(keep.get("fields") or {})}
            keep_stem = _stem_of(sess, keep_id)
            rels = [r for r in ve.relations_on_page(sess, keep_id) if r.get("to_id") != drop_id]
            have = {(r["type"], r.get("to_id") or (r.get("stem") or "").lower()) for r in rels}
            for r in ve.relations_on_page(sess, drop_id):
                if r.get("type") == "possible_duplicate" or r.get("to_id") == keep_id:
                    continue
                sig = (r["type"], r.get("to_id") or (r.get("stem") or "").lower())
                if sig not in have:
                    have.add(sig)
                    rels.append(r)
            _move_provenance(sess, keep_id, drop_id, keep_stem)
            provenance.move_checks(sess, keep_id, drop_id, keep_stem)
            shared.drop_not_same(sess, [drop_id])
            ve.write_page(sess, keep_row.owner or "", keep, rels, row=keep_row)

            def retarget(items):
                out, sigs = [], set()
                for r in items:
                    if r.get("to_id") == drop_id:
                        if r.get("type") == "possible_duplicate":
                            continue
                        r = {**r, "to_id": keep_id, "stem": keep_stem}
                    sig = (r["type"], r.get("to_id") or (r.get("stem") or "").lower())
                    if sig in sigs:
                        continue
                    sigs.add(sig)
                    out.append(r)
                return out
            for src in {r.from_id for r in sess.query(EntityRelIndex).filter(EntityRelIndex.to_id == drop_id).all()}:
                other = sess.get(EntityIndex, src)
                if other is not None and other.id not in (keep_id, drop_id):
                    ve.rewrite_relations(sess, other, retarget)
            link_seen = {(ln.owner, ln.target_type, ln.target_id) for ln in sess.query(EntityLink).filter(
                EntityLink.entity_id == keep_id).all()}
            for ln in sess.query(EntityLink).filter(EntityLink.entity_id == drop_id).all():
                sig = (ln.owner, ln.target_type, ln.target_id)
                if sig in link_seen:
                    sess.delete(ln)
                else:
                    ln.entity_id = keep_id
                    link_seen.add(sig)
            v_owner = ve.vault_owner(drop_row.owner)
            sess.flush()
            vs._rename_links(sess, v_owner, vs.owner_root(v_owner), drop_id, Path(drop_row.path).stem, keep_stem)
            seen_at = [d for d in (keep_row.last_seen_at, drop_row.last_seen_at) if d]
            ve.trash_page(sess, sess.get(EntityIndex, drop_id))
            keep_row = sess.get(EntityIndex, keep_id)
            if seen_at:
                keep_row.last_seen_at = max(seen_at)
            sess.commit()
            return entity_dict(sess.get(EntityIndex, keep_id))
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()


# ── people as contacts (email reply context) ──────────────────────────────

def person_contacts(owner: Any = None) -> list[dict]:
    """Non-archived persons as contacts. ``owner`` None = all owners (caller filters)."""
    from core.database import EntityIndex
    with _session() as db:
        query = db.query(EntityIndex).filter(EntityIndex.kind == "person", EntityIndex.status != "archived")
        if owner is not None:
            query = _visible_read(query, EntityIndex, norm_owner(owner))
        rows = query.all()
        out = []
        for r in rows:
            e = entity_dict(r)
            contact = {"uid": r.id, "name": e["name"], "emails": e["emails"], "phones": e["phones"],
                       "address": e["address"]}
            if r.owner:
                contact["owner"] = r.owner
            out.append(contact)
    out.sort(key=lambda c: (c["name"].lower(), c["uid"]))
    return out

