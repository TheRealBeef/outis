"""Vault pages as flat records (title, content, items, tags as ``label``)."""
from __future__ import annotations

import json
import logging
import stat as stat_mod
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Iterable, List, Optional

from src.vault import store as vs
from core.timefmt import iso_utc
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

ANY = object()

FIELDS = ("title", "content", "items", "note_type", "color", "label", "pinned", "archived",
          "source", "session_id", "image_url", "gallery_id",
          "agent_session_id")


class NoteNotFound(Exception):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _is_mirror(page) -> bool:
    """Entity page (``type: entity``) not a note."""
    try:
        fm = loads_or(page.frontmatter, {})
    except Exception:
        return False
    if str((fm or {}).get("type") or "").strip().lower() == "memory":
        return True
    from src.entities import vault_entities
    for check in ("is_entity_page", "is_mirror"):
        fn = getattr(vault_entities, check, None)
        if fn is not None and fn(fm):
            return True
    return False


def _owners_filter(query, column, owner):
    if owner is ANY:
        return query
    if isinstance(owner, (list, tuple, set)):
        owners = list(owner)
        conds = [column.is_(None)] if None in owners else []
        named = [o for o in owners if o is not None]
        if named:
            conds.append(column.in_(named))
        from sqlalchemy import or_
        return query.filter(or_(*conds)) if conds else query.filter(False)
    return vs._owner_filter(query, column, owner)


def _indexed_fm(page, st) -> Optional[dict]:
    """Frontmatter from the index row when the row was read from this exact file (same mtime and size): skips
    the YAML parse, most of a whole-vault listing."""
    if st is None or not page.frontmatter or page.mtime_ns != st.st_mtime_ns or page.size != st.st_size:
        return None
    try:
        fm = json.loads(page.frontmatter)
    except (TypeError, ValueError):
        return None
    return fm if isinstance(fm, dict) else None


def _record(page, *, text: Optional[str] = None, readers: Optional[dict] = None) -> Optional[SimpleNamespace]:
    """Note view of index row (reads file). ``readers``: owner -> ConfinedReader for a pass over many pages."""
    st = None
    try:
        if readers is None:
            path = vs.confine(vs.owner_root(page.owner), page.path)
        else:
            reader = readers.get(page.owner)
            if reader is None:
                reader = readers[page.owner] = vs.ConfinedReader(vs.owner_root(page.owner))
            path, st = reader.lstat(page.path)
    except vs.VaultError:
        return None
    if text is None:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
    if st is not None and stat_mod.S_ISREG(st.st_mode):
        fields = vs.note_fields_from_file(text, page.path, _indexed_fm(page, st))
        mtime = vs._from_ts(st.st_mtime)
    else:
        fields = vs.note_fields_from_file(text, page.path)
        try:
            mtime = vs._from_ts(path.stat().st_mtime)
        except OSError:
            mtime = None
    fields["id"] = page.id
    fields["owner"] = page.owner
    fields["sort_order"] = int(getattr(page, "sort_order", 0) or 0)
    fields["updated_at"] = fields.get("updated_at") or mtime
    fields["created_at"] = fields.get("created_at") or fields["updated_at"]
    fields["vault_hash"] = page.hash
    fields["vault_path"] = page.path
    return SimpleNamespace(**fields)


def _sort_key(n):
    ts = n.updated_at.timestamp() if n.updated_at else 0
    return (not n.pinned, n.sort_order or 0, -ts)


def list_notes(owner=ANY, *, archived: Optional[bool] = False, label: Optional[str] = None,
               ids: Optional[Iterable[str]] = None, sess=None) -> List[SimpleNamespace]:
    """Notes of ``owner``; pinned, card order, newest."""
    from core.database import VaultPage
    own = sess is None
    sess = sess or vs._default_session()
    try:
        q = _owners_filter(sess.query(VaultPage), VaultPage.owner, owner)
        if ids is not None:
            ids = [i for i in ids if i]
            if not ids:
                return []
            q = q.filter(VaultPage.id.in_(ids))
        if label:
            for word in label.split():
                if word.isascii() and word.isprintable() and '"' not in word and "\\" not in word:
                    q = q.filter(VaultPage.tags.contains(word, autoescape=True))
        out = []
        readers: dict = {}
        for page in q.all():
            if _is_mirror(page):
                continue
            rec = _record(page, readers=readers)
            if rec is None:
                continue
            if archived is not None and bool(rec.archived) != archived:
                continue
            if label and (rec.label or "") != label:
                continue
            out.append(rec)
        out.sort(key=_sort_key)
        return out
    finally:
        if own:
            sess.close()


def get_note(note_id: str, owner=ANY, *, sess=None) -> Optional[SimpleNamespace]:
    if not note_id:
        return None
    found = list_notes(owner, archived=None, ids=[str(note_id)], sess=sess)
    return found[0] if found else None


def _write(fields: Dict[str, Any], *, expected_hash: Optional[str] = None,
           sort_order: Optional[int] = None, sess=None) -> SimpleNamespace:
    """Write note file and index row; ``sess`` joins caller's transaction."""
    from core.database import VaultPage
    if sess is not None:
        with vs._LOCK:
            vs.write_note(sess, fields, expected_hash=expected_hash)
            page = sess.get(VaultPage, fields["id"])
            if page is not None and sort_order is not None:
                page.sort_order = int(sort_order)
            sess.flush()
            rec = _record(page) if page is not None else None
        if rec is None:
            raise vs.VaultError("The note could not be written")
        return rec
    with vs._LOCK:
        sess = vs._default_session()
        try:
            try:
                vs.write_note(sess, fields, expected_hash=expected_hash)
            except vs.VaultConflict:
                sess.commit()
                raise
            page = sess.get(VaultPage, fields["id"])
            if page is not None and sort_order is not None:
                page.sort_order = int(sort_order)
            sess.commit()
            page = sess.get(VaultPage, fields["id"])
            rec = _record(page) if page is not None else None
        except vs.VaultConflict:
            raise
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    if rec is None:
        raise vs.VaultError("The note could not be written")
    return rec


def create_note(owner, *, sort_order: Optional[int] = None, sess=None, **values) -> SimpleNamespace:
    """New note page. ``values`` = note fields (``items`` list or JSON)."""
    now = _utcnow()
    fields: Dict[str, Any] = {k: None for k in FIELDS}
    fields.update({"note_type": "note", "pinned": False, "archived": False, "source": "user",
                   "title": ""})
    for key, value in values.items():
        if key in FIELDS:
            fields[key] = value
    if isinstance(fields.get("items"), (list, tuple)):
        fields["items"] = json.dumps(list(fields["items"]))
    fields["id"] = str(values.get("id") or uuid.uuid4())
    fields["owner"] = owner
    fields["created_at"] = values.get("created_at") or now
    fields["updated_at"] = now
    return _write(fields, sort_order=0 if sort_order is None else sort_order, sess=sess)


def update_note(note_id: str, owner=ANY, *, expected_hash: Optional[str] = None,
                sort_order: Optional[int] = None, **changes) -> SimpleNamespace:
    """Change note fields. Raises NoteNotFound / VaultConflict."""
    if expected_hash is None:
        sess = vs._default_session()
        try:
            vs.refresh_if_stale(sess, str(note_id))
        finally:
            sess.close()
    cur = get_note(note_id, owner)
    if cur is None:
        raise NoteNotFound(note_id)
    fields = {k: getattr(cur, k, None) for k in FIELDS}
    for key, value in changes.items():
        if key in FIELDS:
            fields[key] = value
    if isinstance(fields.get("items"), (list, tuple)):
        fields["items"] = json.dumps(list(fields["items"]))
    fields.update({"id": cur.id, "owner": cur.owner, "created_at": cur.created_at,
                   "updated_at": _utcnow()})
    return _write(fields, expected_hash=expected_hash, sort_order=sort_order)


def delete_note(note_id: str, owner=ANY, *, sess=None) -> bool:
    """Trash note file; False if not found. A Skills/ page or a special page (user, Rules, project): VaultError."""
    cur = get_note(note_id, owner, sess=sess)
    if cur is None:
        return False
    from src.vault import skill_pages
    from src.vault import library
    skill_pages.guard_wiki(getattr(cur, "vault_path", None))
    library.guard_wiki(cur.owner, getattr(cur, "vault_path", None))
    if sess is not None:
        with vs._LOCK:
            vs.delete_note_file(sess, cur.id, cur.owner)
        return True
    with vs._LOCK:
        sess = vs._default_session()
        try:
            vs.delete_note_file(sess, cur.id, cur.owner)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    return True


def page_path(note) -> Optional[Path]:
    try:
        return vs.confine(vs.owner_root(note.owner), note.vault_path)
    except Exception:
        return None
