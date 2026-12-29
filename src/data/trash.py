"""One Trash over every area (source registry).

Owner ``""`` / ``None`` = single-user mode: every row matches."""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core.json_store import JsonStore, register_owner_store
from src.settings.read import setting_int

logger = logging.getLogger(__name__)


class TrashError(Exception):
    """``status`` = HTTP status routes answer with."""

    def __init__(self, message: str, status: int = 400, data: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.status = status
        self.data = data or {}  # structured extras for the client (e.g. a confirm it must ask)


def _not_found(what: str = "Item") -> TrashError:
    return TrashError(f"{what} not found in the Trash.", 404)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _from_ts(ts: float) -> datetime:
    return datetime.fromtimestamp(float(ts or 0), timezone.utc)


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _db():
    from core import database
    _install_listeners()
    return database.SessionLocal()


@dataclass
class Source:
    key: str
    label: str
    list: Callable[[Optional[str]], List[Dict[str, Any]]]
    restore: Callable[[Optional[str], str], Dict[str, Any]]
    purge: Callable[[Optional[str], str], None]
    trash: Optional[Callable[[Optional[str], str], Dict[str, Any]]] = None
    available: Callable[[], bool] = field(default=lambda: True)
    reliable_ts: bool = True


_SOURCES: Dict[str, Source] = {}
_SESSION_MANAGER = None
_AUTH_MANAGER = None


def register(source: Source) -> None:
    _SOURCES[source.key] = source


def configure(*, session_manager=None, auth_manager=None) -> None:
    """Live managers from app.py (chats) and auth routes (users)."""
    global _SESSION_MANAGER, _AUTH_MANAGER
    if session_manager is not None:
        _SESSION_MANAGER = session_manager
    if auth_manager is not None:
        _AUTH_MANAGER = auth_manager
    _install_listeners()


# ── first-seen ledger ─────────────────────────────────────────────────────

_LEDGER_LOCK = threading.RLock()


def _ledger_path() -> Path:
    from src import constants
    return Path(constants.TRASH_LEDGER_FILE)


_LEDGER = JsonStore(_ledger_path, separators=(",", ":"))


def _ledger_read() -> Dict[str, Dict[str, Any]]:
    return _LEDGER.read()


def _ledger_write(data: Dict[str, Dict[str, Any]]) -> None:
    try:
        _LEDGER.write(data)
    except OSError as exc:
        logger.warning("Trash: ledger not saved: %s", exc)


def _key(source: str, item_id: Any) -> str:
    return f"{source}:{item_id}"


def stamp(owner: Optional[str], source: str, item_id: Any, *, when: Optional[datetime] = None,
          overwrite: bool = True) -> None:
    """Stamp ``source``/``item_id`` entered Trash at ``when`` (now)."""
    with _LEDGER_LOCK:
        data = _ledger_read()
        key = _key(source, item_id)
        if key in data and not overwrite:
            return
        data[key] = {"ts": _iso(when or datetime.now(timezone.utc)), "owner": owner or ""}
        _ledger_write(data)


def forget(source: str, item_id: Any) -> None:
    with _LEDGER_LOCK:
        data = _ledger_read()
        if data.pop(_key(source, item_id), None) is not None:
            _ledger_write(data)


def first_seen(owner: Optional[str], items: List[Dict[str, Any]],
               now: Optional[datetime] = None) -> Dict[str, str]:
    """``"<source>:<id>"`` -> ISO time entered Trash; unseen items stamped ``now``."""
    stamp_ts = _iso(now or datetime.now(timezone.utc))
    with _LEDGER_LOCK:
        data = _ledger_read()
        changed = False
        out: Dict[str, str] = {}
        for item in items:
            key = _key(item["source"], item["id"])
            entry = data.get(key)
            if not isinstance(entry, dict) or not entry.get("ts"):
                entry = {"ts": stamp_ts, "owner": owner or ""}
                data[key] = entry
                changed = True
            out[key] = str(entry["ts"])
        if changed:
            _ledger_write(data)
    return out


def _ledger_prune(owner: Optional[str], listed: Dict[str, set]) -> None:
    """Drop entries of fully listed sources whose item left Trash."""
    with _LEDGER_LOCK:
        data = _ledger_read()
        drop = []
        for key, entry in data.items():
            src, _, item_id = key.partition(":")
            if src not in listed or item_id in listed[src]:
                continue
            if owner and (entry or {}).get("owner", "") != owner:
                continue
            drop.append(key)
        if drop:
            for key in drop:
                data.pop(key, None)
            _ledger_write(data)


def ledger_move_owner(old: Optional[str], new: Optional[str]) -> int:
    """re-own ledger rows ``old`` -> ``new`` (None drops). Returns rows touched."""
    if not old or old == new:
        return 0
    with _LEDGER_LOCK:
        data = _ledger_read()
        keys = [k for k, e in data.items() if isinstance(e, dict) and e.get("owner", "") == old]
        for key in keys:
            if new:
                data[key]["owner"] = new
            else:
                data.pop(key, None)
        if keys:
            _ledger_write(data)
        return len(keys)


register_owner_store("trash_ledger", ledger_move_owner)


def _row_active_listener(source: str):
    def on_set(target, value, oldvalue, initiator):
        try:
            item_id = getattr(target, "id", None)
            if item_id is None:
                return
            if value is False and oldvalue is not False:
                stamp(getattr(target, "owner", None), source, item_id)
            elif value is True and oldvalue is False:
                forget(source, item_id)
        except Exception as exc:  # bookkeeping never breaks write
            logger.debug("Trash: ledger listener: %s", exc)
    return on_set


_LISTENERS: Dict[int, Any] = {}


def _install_listeners() -> None:
    """Stamp/forget on ORM flip of Document.is_active."""
    try:
        from sqlalchemy import event
        from core.database import Document
    except Exception:
        return
    for model, source in ((Document, "documents"),):
        attr = model.is_active
        if id(attr) in _LISTENERS:
            continue
        fn = _row_active_listener(source)
        event.listen(attr, "set", fn)
        _LISTENERS[id(attr)] = fn


def sources() -> List[Source]:
    return [s for s in _SOURCES.values() if _safe_available(s)]


def _safe_available(s: Source) -> bool:
    try:
        return bool(s.available())
    except Exception:
        return False


def get_source(key: str) -> Source:
    s = _SOURCES.get(str(key or ""))
    if s is None or not _safe_available(s):
        raise TrashError(f"Unknown Trash source: {key}", 404)
    return s


def _item(source: Source, raw: Dict[str, Any]) -> Dict[str, Any]:
    return {"source": source.key, "source_label": source.label, "id": str(raw["id"]),
            "title": raw.get("title") or "Untitled", "detail": raw.get("detail") or "",
            "deleted_at": raw.get("deleted_at")}


def _collect(owner: Optional[str], source: Optional[str], limit: Optional[int]):
    """(items, keys of sources listed without error); ``limit`` None = all."""
    out: List[Dict[str, Any]] = []
    ok: List[str] = []
    for s in sources():
        if source and s.key != source:
            continue
        try:
            out.extend(_item(s, raw) for raw in s.list(owner, limit))
            ok.append(s.key)
        except Exception as exc:
            logger.warning("Trash: listing %s failed: %s", s.key, exc)
    return out, ok


def _effective(items: List[Dict[str, Any]], seen: Dict[str, str]) -> None:
    """Set deleted_at to Trash entry time."""
    for item in items:
        ledger_ts = seen.get(_key(item["source"], item["id"]))
        s = _SOURCES.get(item["source"])
        own = item.get("deleted_at") if (s is not None and s.reliable_ts) else None
        item["deleted_at"] = max(t for t in (ledger_ts, own) if t) if (ledger_ts or own) else None


def list_items(owner: Optional[str], source: Optional[str] = None,
               limit: Optional[int] = -1) -> List[Dict[str, Any]]:
    """Owner's deleted items, newest first (``limit`` None = all)."""
    if limit == -1:
        from src.constants import TRASH_LIST_LIMIT
        limit = TRASH_LIST_LIMIT
    out, _ok = _collect(owner, source, limit)
    try:
        _effective(out, first_seen(owner, out))
    except Exception as exc:
        logger.warning("Trash: ledger lookup failed: %s", exc)
    out.sort(key=lambda i: i.get("deleted_at") or "", reverse=True)
    return out


def trash(owner: Optional[str], source: str, item_id: str) -> Dict[str, Any]:
    s = get_source(source)
    if s.trash is None:
        raise TrashError(f"{s.label} can't be moved to the Trash here.", 405)
    out = {"source": s.key, "id": item_id, **(s.trash(owner, item_id) or {})}
    stamp(owner, s.key, item_id)
    return out


def restore(owner: Optional[str], source: str, item_id: str) -> Dict[str, Any]:
    s = get_source(source)
    out = {"source": s.key, "id": item_id, "restored": True, **(s.restore(owner, item_id) or {})}
    forget(s.key, item_id)
    return out


_SEEN_LISTS = {"chats": ("chats",), "documents": ("documents",), "pages": ("wiki", "entities"),
               "memories": ("memory",), "skills": ("skills",)}


def forget_seen(source: str, item_ids: List[Any]) -> None:
    """Seen marks of purged items go (every owner: ids are unique per list). Never raises."""
    keys = _SEEN_LISTS.get(source)
    if not keys:
        return
    try:
        from core import seen
        seen.forget_items(keys, item_ids)
    except Exception as exc:
        logger.debug("Trash: seen marks of %s not pruned: %s", source, exc)


def purge(owner: Optional[str], source: str, item_id: str, *, with_knowledge: bool = False) -> None:
    """``with_knowledge``: a chat's knowledge goes too (atoms with its session id, skills first written in it)."""
    s = get_source(source)
    if s.key == "chats":
        _chats_purge(owner, item_id)
        if with_knowledge:
            from src.data import lifecycle
            lifecycle.remove_chat_knowledge(owner, item_id)
    else:
        s.purge(owner, item_id)
    forget(s.key, item_id)
    forget_seen(s.key, [item_id])


def _busy(exc: BaseException) -> bool:
    """Database locked / busy (structured: status 503 or a SQLAlchemy OperationalError)."""
    if isinstance(exc, TrashError):
        return exc.status == 503
    try:
        from sqlalchemy.exc import OperationalError
    except Exception:
        return False
    return isinstance(exc, OperationalError)


def _kept(item: Dict[str, Any], exc: BaseException) -> Dict[str, Any]:
    """Item Empty Trash left, with why and the action that clears it."""
    from src import constants as C
    if _busy(exc):
        reason, action = C.TRASH_KEPT_BUSY_REASON, C.TRASH_KEPT_RETRY
    else:
        reason, action = (str(exc) if isinstance(exc, TrashError) else "could not be deleted"), C.TRASH_KEPT_RETRY
    return {**item, "reason": reason, "action": action, "action_label": C.TRASH_KEPT_ACTION_LABELS.get(action, "")}


def empty_message(purged: int, kept: List[Dict[str, Any]]) -> str:
    """'Deleted N for good. K kept: <reason> [action]; ...'"""
    text = f"Deleted {purged} for good."
    if not kept:
        return text
    groups: Dict[tuple, int] = {}
    for k in kept:
        sig = (k.get("reason") or "", k.get("action_label") or "")
        groups[sig] = groups.get(sig, 0) + 1
    parts = []
    for (reason, label), n in groups.items():
        parts.append((f"{n} x " if n > 1 else "") + reason + (f" [{label}]" if label else ""))
    return f"{text} {len(kept)} kept: " + "; ".join(parts) + "."


def empty(owner: Optional[str], source: Optional[str] = None,
          gone: Optional[List[Dict[str, Any]]] = None,
          kept: Optional[List[Dict[str, Any]]] = None) -> Dict[str, int]:
    """Purge whole Trash (or one source); ``gone`` collects (source, id, title); ``kept`` the items left, each with
    ``reason`` / ``action`` / ``action_label`` (busy database)."""
    counts: Dict[str, int] = {}
    items, _ok = _collect(owner, source, None)
    for item in items:
        try:
            purge(owner, item["source"], item["id"])
            counts[item["source"]] = counts.get(item["source"], 0) + 1
            if gone is not None:
                gone.append(item)
        except Exception as exc:
            logger.warning("Trash: purging %s/%s failed: %s", item["source"], item["id"], exc)
            if kept is not None:
                kept.append(_kept(item, exc))
    return counts


def keep_days() -> int:
    """Setting trash_keep_days (0 = keep until emptied)."""
    return setting_int("trash_keep_days", 0, 3650)


def auto_purge(owner: Optional[str], days: Optional[int] = None,
               now: Optional[datetime] = None, gone: Optional[List[Dict[str, Any]]] = None) -> Dict[str, int]:
    """Purge items deleted more than ``days`` ago; ``gone`` as in :func:`empty`."""
    days = keep_days() if days is None else int(days)
    if days <= 0:
        return {}
    now = now or datetime.now(timezone.utc)
    cutoff = _iso(now - timedelta(days=days))
    counts: Dict[str, int] = {}
    items, ok = _collect(owner, None, None)
    _effective(items, first_seen(owner, items, now=now))
    listed: Dict[str, set] = {k: set() for k in ok}
    for item in items:
        listed.setdefault(item["source"], set()).add(item["id"])
    _ledger_prune(owner, listed)
    for item in items:
        if not item.get("deleted_at") or item["deleted_at"] >= cutoff:
            continue
        try:
            purge(owner, item["source"], item["id"])
            counts[item["source"]] = counts.get(item["source"], 0) + 1
            if gone is not None:
                gone.append(item)
        except Exception as exc:
            logger.warning("Trash: auto-purge of %s/%s failed: %s", item["source"], item["id"], exc)
    return counts


# ── pages (wiki pages and notes) ──────────────────────────────────────────

def _vault_owner(owner):
    return owner or None


def _vault_on() -> bool:
    from src.vault import store as vault_store
    return vault_store.enabled()


def _pages_list(owner, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    from src.vault import history as vault_history
    with vault_history._db() as conn:
        owner_dir = vault_history._vs().owner_dir_name(_vault_owner(owner))
        rows = conn.execute(
            "SELECT v.* FROM vault_versions v JOIN (SELECT page_id, MAX(id) AS mid FROM vault_versions "
            "WHERE owner_dir=? GROUP BY page_id) m ON v.id = m.mid WHERE v.op='delete' ORDER BY v.id DESC LIMIT ?",
            (owner_dir, -1 if limit is None else int(limit))).fetchall()
    out = []
    for r in rows:
        path = r["path"] or ""
        folder = path.rsplit("/", 1)[0] if "/" in path else ""
        out.append({"id": r["page_id"], "title": Path(path).stem or "Untitled",
                    "detail": f"Page in {folder}" if folder else "Page",
                    "deleted_at": _iso(_from_ts(r["ts"]))})
    return out


def _page_delete_row(owner, page_id: str):
    from src.vault import history as vault_history
    owner_dir = vault_history._vs().owner_dir_name(_vault_owner(owner))
    with vault_history._db() as conn:
        row = conn.execute("SELECT * FROM vault_versions WHERE owner_dir=? AND page_id=? ORDER BY id DESC LIMIT 1",
                           (owner_dir, page_id)).fetchone()
    if row is None or row["op"] != "delete":
        raise _not_found("Page")
    return row


def _pages_restore(owner, page_id: str) -> Dict[str, Any]:
    from src.vault import history as vault_history, store as vault_store, trash as vault_trash
    row = _page_delete_row(owner, page_id)
    try:
        out = vault_history.restore(_vault_owner(owner), page_id, int(row["id"]))
    except (vault_history.HistoryError, vault_store.VaultError) as exc:
        raise TrashError(str(exc), 409) from exc
    vault_trash.remove_page_copy(_vault_owner(owner), page_id)
    from src.vault import attachments as vault_attachments
    vault_attachments.restore_trashed(_vault_owner(owner), page_id)
    return {"path": out.get("path")}


def _pages_purge(owner, page_id: str) -> None:
    from src.vault import history as vault_history, trash as vault_trash
    row = _page_delete_row(owner, page_id)
    vault_trash.remove_page_copy(_vault_owner(owner), page_id)
    from src.vault import attachments as vault_attachments
    vault_attachments.purge_trashed(_vault_owner(owner), page_id)
    vault_history.purge_page(_vault_owner(owner), page_id)
    from src.entities import vault_entities
    vault_entities.forget_trashed_links([page_id])
    path = str(row["path"] or "")
    if path.split("/", 1)[0].casefold() == vault_entities.folder_name().casefold():
        try:
            from src.entities import store as entity_store
            entity_store.drop_relations_to_stem(vault_entities.entity_owner(_vault_owner(owner)), Path(path).stem)
        except Exception as exc:
            logger.warning("Trash: relations to purged entity %s not dropped: %s", page_id, exc)


def _pages_trash(owner, page_id: str) -> Dict[str, Any]:
    from src.vault import notes as vault_notes, store as vault_store
    try:
        found = vault_notes.delete_note(page_id, _vault_owner(owner) if owner else vault_notes.ANY)
    except vault_store.VaultError as exc:
        raise TrashError(str(exc), 409) from exc
    if not found:
        raise TrashError("Page not found.", 404)
    return {}


# ── folders (wiki) ────────────────────────────────────────────────────────

def _folders_list(owner, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    from src.vault import trash as vault_trash
    return [{**i, "deleted_at": _iso(_from_ts(i["deleted_ts"]))}
            for i in vault_trash.list_folders(_vault_owner(owner))][:limit]


def _folders_restore(owner, token: str) -> Dict[str, Any]:
    from src.vault import trash as vault_trash
    try:
        return vault_trash.restore_folder(_vault_owner(owner), token)
    except KeyError:
        raise _not_found("Folder")


def _folders_purge(owner, token: str) -> None:
    from src.vault import trash as vault_trash
    try:
        vault_trash.purge_folder(_vault_owner(owner), token)
    except KeyError:
        raise _not_found("Folder")


# ── wiki files (deleted from the Gallery or the wiki tree) ────────────────

def _images_list(owner, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    from src.vault import trash as vault_trash
    return [{**i, "deleted_at": _iso(_from_ts(i["deleted_ts"]))}
            for i in vault_trash.list_files(_vault_owner(owner))][:limit]


def _images_restore(owner, token: str) -> Dict[str, Any]:
    from src.vault import trash as vault_trash
    try:
        return vault_trash.restore_file(_vault_owner(owner), token)
    except KeyError:
        raise _not_found("Image")


def _images_purge(owner, token: str) -> None:
    from src.vault import trash as vault_trash
    try:
        vault_trash.purge_file(_vault_owner(owner), token)
    except KeyError:
        raise _not_found("Image")


# ── documents ─────────────────────────────────────────────────────────────

def _doc_query(db, owner):
    from core.database import Document
    q = db.query(Document)
    return q.filter(Document.owner == owner) if owner else q


def _documents_list(owner, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    from core.database import Document
    db = _db()
    try:
        rows = _doc_query(db, owner).filter(Document.is_active == False)  # noqa: E712
        rows = rows.order_by(Document.updated_at.desc())
        rows = (rows.limit(limit) if limit is not None else rows).all()
        return [{"id": d.id, "title": d.title or "Untitled",
                 "detail": f"Document, {len(d.current_content or '')} chars",
                 "deleted_at": _iso(d.updated_at)} for d in rows]
    finally:
        db.close()


def _document(db, owner, doc_id: str, *, active: bool):
    from core.database import Document
    doc = _doc_query(db, owner).filter(Document.id == doc_id).first()
    if doc is None or bool(doc.is_active) != active:
        raise _not_found("Document") if not active else TrashError("Document not found.", 404)
    return doc


def _documents_restore(owner, doc_id: str) -> Dict[str, Any]:
    db = _db()
    try:
        doc = _document(db, owner, doc_id, active=False)
        doc.is_active = True
        if getattr(doc, "tidy_verdict", None) == "junk":
            doc.tidy_verdict = "keep"
        db.commit()
        return {}
    finally:
        db.close()


def _documents_purge(owner, doc_id: str) -> None:
    db = _db()
    try:
        doc = _document(db, owner, doc_id, active=False)
        doc_owner, content = doc.owner, doc.current_content
        db.delete(doc)
        db.commit()
    finally:
        db.close()
    from src.research import images as research_images
    research_images.release_documents(doc_owner, [content])


def _documents_trash(owner, doc_id: str) -> Dict[str, Any]:
    db = _db()
    try:
        doc = _document(db, owner, doc_id, active=True)
        doc.is_active = False
        db.commit()
    finally:
        db.close()
    try:
        from src.tools.impl.document_tools import clear_active_document
        clear_active_document(doc_id)
    except Exception:
        pass
    return {}


# ── chats ─────────────────────────────────────────────────────────────────

def _chat_query(db, owner):
    from core.database import Session as DbSession
    q = db.query(DbSession)
    return q.filter(DbSession.owner == owner) if owner else q


def _chats_list(owner, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    from core.database import Session as DbSession
    db = _db()
    try:
        rows = _chat_query(db, owner).filter(DbSession.trashed_at.isnot(None))
        rows = rows.order_by(DbSession.trashed_at.desc())
        rows = (rows.limit(limit) if limit is not None else rows).all()
        return [{"id": s.id, "title": s.name or "Untitled chat",
                 "detail": f"Chat, {s.message_count or 0} messages",
                 "deleted_at": _iso(s.trashed_at)} for s in rows]
    finally:
        db.close()


def _chat(db, owner, sid: str, *, trashed: bool):
    from core.database import Session as DbSession
    row = _chat_query(db, owner).filter(DbSession.id == sid).first()
    if row is None or (row.trashed_at is not None) != trashed:
        raise _not_found("Chat") if trashed else TrashError("Chat not found.", 404)
    return row


def chat_in_trash(owner, sid: str) -> None:
    """TrashError (404) unless ``sid`` is the owner's trashed chat."""
    db = _db()
    try:
        _chat(db, owner, sid, trashed=True)
    finally:
        db.close()


def _mem_session(sid: str):
    sm = _SESSION_MANAGER
    return getattr(sm, "sessions", {}).get(sid) if sm is not None else None


def _chats_trash(owner, sid: str) -> Dict[str, Any]:
    db = _db()
    try:
        row = _chat(db, owner, sid, trashed=False)
        if row.is_important:
            raise TrashError("Unfavorite the chat before deleting it.", 409)
        row.trashed_from_archive = bool(row.archived)
        row.trashed_at = _utcnow_naive()
        if not row.archived:
            row.archived_at = row.trashed_at
        row.archived = True
        chat_owner = row.owner
        db.commit()
    finally:
        db.close()
    mem = _mem_session(sid)
    if mem is not None:
        mem.archived = True
    from src.models import ninfer_wire
    ninfer_wire.forget_session(sid)
    from src.workspace import files as workspace_files
    workspace_files.trash_chat_folder(chat_owner, sid)
    try:
        from src.chat import steer as chat_steer
        chat_steer.trash(sid)
    except Exception:
        logger.warning("Queued messages of chat %s not moved to the Trash", sid, exc_info=True)
    from src import constants as C
    from src.data import lifecycle
    lifecycle.park(sid, chat_owner, why=C.CHAT_TRASHED_REASON, stop_goal=True)
    return {}


def _chats_restore(owner, sid: str) -> Dict[str, Any]:
    db = _db()
    try:
        row = _chat(db, owner, sid, trashed=True)
        archived = bool(row.trashed_from_archive)
        chat_owner = row.owner
        since = row.archived_at or row.trashed_at
        if not archived:
            row.archived_at = None
        row.archived = archived
        row.trashed_at = None
        row.trashed_from_archive = None
        db.commit()
    finally:
        db.close()
    mem = _mem_session(sid)
    if mem is not None:
        mem.archived = archived
    elif not archived and _SESSION_MANAGER is not None:
        try:
            _SESSION_MANAGER._load_session_from_db(sid)
        except Exception:
            pass
    try:
        from src.chat import steer as chat_steer
        chat_steer.restore(sid)
    except Exception:
        logger.warning("Queued messages of chat %s not restored", sid, exc_info=True)
    # Folder back from Trash, never overwrite
    from src.workspace import files as workspace_files
    workspace_files.restore_trashed_chat_folder(chat_owner, sid)
    if not archived:
        workspace_files.restore_chat_folder(owner, sid)
        from src.data import lifecycle
        lifecycle.unpark(sid, chat_owner, since=since)
    return {"archived": archived}


def _chats_purge(owner, sid: str) -> None:
    """Chat alone; its project stays."""
    db = _db()
    try:
        _chat(db, owner, sid, trashed=True)
    finally:
        db.close()
    purge_chat(owner, sid)


def _session_exists(sid: str) -> bool:
    from core.database import Session as DbSession
    db = _db()
    try:
        return db.query(DbSession.id).filter(DbSession.id == sid).first() is not None
    finally:
        db.close()


def purge_chat(owner, sid: str) -> None:
    """Delete chat for good: session, SFT trace rows, Lookout state. TrashError when the session row survives."""
    sm = _SESSION_MANAGER
    if sm is None:
        from core.session_manager import SessionManager
        sm = SessionManager.__new__(SessionManager)
        sm.sessions = {}
    if not retry_busy(lambda: sm.delete_session(sid) or not _session_exists(sid)):
        raise TrashError("The chat could not be deleted (database busy). Try again.", 503)
    after_chat_purge(owner, sid)


def retry_busy(attempt: Callable[[], Any]) -> Any:
    """``attempt()`` until truthy, TRASH_PURGE_ATTEMPTS tries with doubling backoff; a busy database error
    counts as a failed try, other errors raise. Returns the last result."""
    import time
    from src import constants as C
    wait = float(C.TRASH_PURGE_BACKOFF_SECONDS)
    out: Any = None
    for n in range(max(1, int(C.TRASH_PURGE_ATTEMPTS))):
        if n:
            time.sleep(wait)
            wait *= 2
        try:
            out = attempt()
        except Exception as exc:
            if not _busy(exc):
                raise
            logger.info("Trash: database busy (try %d): %s", n + 1, exc)
            out = None
        if out:
            return out
    return out


def chats_deleting(sids: List[str]) -> List[Callable[[], Any]]:
    """``session.ending`` (work ends, own connections), then ``session.deleting`` (images detached, on ``db``) of
    chats about to go together, each in its own short transaction before the delete holds the write lock.
    Returns after-commit callables."""
    from core import hooks
    after: List[Callable[[], Any]] = []
    for sid in sids:
        hooks.run("session.ending", sid)
        db = _db()
        try:
            after += [fn for fn in hooks.run("session.deleting", sid, db) if callable(fn)]
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.warning("Trash: deleting hooks of chat %s: %s", sid, exc)
        finally:
            db.close()
    return after


def delete_chat_rows(db, sids: List[str]) -> None:
    """Stage the delete of chats' rows on ``db`` (caller commits once); mirrors SessionManager.delete_session:
    documents kept as orphans, messages / archive / summaries / session go."""
    from core.database import ChatMessage, ChatMessageArchive, ChatSummary, Document, Session as DbSession
    if not sids:
        return
    db.query(Document).filter(Document.session_id.in_(sids)).update(
        {Document.session_id: None}, synchronize_session=False)
    for model in (ChatMessage, ChatMessageArchive, ChatSummary):
        db.query(model).filter(model.session_id.in_(sids)).delete(synchronize_session=False)
    db.query(DbSession).filter(DbSession.id.in_(sids)).delete(synchronize_session=False)


def chats_deleted(owner, sids: List[str], after: List[Callable[[], Any]]) -> None:
    """After the commit of :func:`delete_chat_rows`: memory cache, after-commit work, ``session.deleted`` hooks,
    then each chat's files and state."""
    from core import hooks
    sm = _SESSION_MANAGER
    for sid in sids:
        if sm is not None:
            getattr(sm, "sessions", {}).pop(sid, None)
    for fn in after:
        try:
            fn()
        except Exception as exc:
            logger.warning("Trash: cleanup after deleting chats failed: %s", exc)
    for sid in sids:
        hooks.run("session.deleted", sid)
        after_chat_purge(owner, sid)


def after_chat_purge(owner, sid: str) -> None:
    try:
        from src.chat.request import remove_session_sft_trace_rows
        remove_session_sft_trace_rows(owner, sid)
    except Exception:
        pass
    try:
        from src.lookout import core as lookout
        lookout.purge(sid)
    except Exception:
        pass
    try:
        from src.chat import steer as chat_steer
        chat_steer.purge(sid)
    except Exception:
        pass
    try:
        from src.sandbox import python_packages
        python_packages.forget_scope("chat", sid)
    except Exception:
        pass
    try:
        from src.workspace import files as workspace_files
        workspace_files.purge_chat_folder(owner, sid)
    except Exception:
        pass
    forget_seen("chats", [sid])


register(Source("pages", "Wiki pages and notes", _pages_list, _pages_restore, _pages_purge,
                _pages_trash, available=_vault_on))
register(Source("folders", "Wiki folders", _folders_list, _folders_restore, _folders_purge,
                None, available=_vault_on))
register(Source("wiki_images", "Wiki files", _images_list, _images_restore, _images_purge,
                None, available=_vault_on))
register(Source("documents", "Documents", _documents_list, _documents_restore, _documents_purge,
                _documents_trash, reliable_ts=False))
register(Source("chats", "Chats", _chats_list, _chats_restore, _chats_purge, _chats_trash))


def _projects():
    from src.projects import store as projects
    return projects


register(Source("projects", "Projects", lambda o, n=None: _projects().trash_list(o, n),
                lambda o, i: _projects().trash_restore(o, i), lambda o, i: _projects().trash_purge(o, i),
                lambda o, i: _projects().trash_project(o, i)))
register(Source("project_files", "Project files", lambda o, n=None: _projects().files_trash_list(o, n),
                lambda o, i: _projects().files_trash_restore(o, i),
                lambda o, i: _projects().files_trash_purge(o, i)))
def _task_owner(owner: Optional[str]) -> str:
    from src.tasks.store import task_owner
    return task_owner(owner)


def _task_run(owner: Optional[str], fn, what: str):
    from src.tasks import write as tasks_write
    key = _task_owner(owner)
    with tasks_write.owner_lock(key):
        db = _db()
        try:
            out = fn(db, key, tasks_write)
            db.commit()
        except tasks_write.TodoError:
            db.rollback()
            raise _not_found(what)
        finally:
            db.close()
    try:
        from src.tasks import external
        external.changed(key)
    except Exception:
        pass
    return out


def _tasks_list(owner, limit=None):
    from src.tasks import write as tasks_write
    db = _db()
    try:
        rows = tasks_write.trashed_items(db, _task_owner(owner), limit)
        return [{"id": r.id, "title": r.title,
                 "detail": ("Note" if r.kind == "note" else "Task") + (f" in {l.name}" if l is not None else ""),
                 "deleted_at": _iso(r.deleted_at)} for r, l in rows]
    finally:
        db.close()


def _task_lists_list(owner, limit=None):
    from src.tasks import write as tasks_write
    db = _db()
    try:
        rows = tasks_write.trashed_lists(db, _task_owner(owner), limit)
        return [{"id": l.id, "title": l.name, "detail": f"Task list, {n} task{'' if n == 1 else 's'}",
                 "deleted_at": _iso(l.deleted_at)} for l, n in rows]
    finally:
        db.close()


def _tasks_trash(owner, item_id):
    _task_run(owner, lambda db, k, w: w.delete_item(db, k, item_id), "Task")
    return {}


def _tasks_restore(owner, item_id):
    _task_run(owner, lambda db, k, w: w.restore_item(db, k, item_id), "Task")
    return {}


def _task_lists_restore(owner, list_id):
    _task_run(owner, lambda db, k, w: w.restore_list(db, k, list_id), "List")
    return {}


register(Source("tasks", "Tasks", _tasks_list, _tasks_restore,
                lambda o, i: _task_run(o, lambda db, k, w: w.purge_item(db, k, i), "Task"), _tasks_trash))
register(Source("task_lists", "Task lists", _task_lists_list, _task_lists_restore,
                lambda o, i: _task_run(o, lambda db, k, w: w.purge_list(db, k, i), "List")))
def _research_call(fn, *args):
    from src.research import trash as research_trash
    try:
        return fn(research_trash, *args)
    except research_trash.ResearchTrashError as exc:
        raise TrashError(str(exc), exc.status) from exc


def _research_list(owner, limit=None):
    rows = _research_call(lambda m: m.list_trashed(owner or None, limit))
    return [{"id": r["id"], "title": r["title"],
             "detail": f"Research report, {r['sources']} source{'' if r['sources'] == 1 else 's'}",
             "deleted_at": _iso(_from_ts(r["trashed_at"]))} for r in rows]


register(Source("research", "Research reports", _research_list,
                lambda o, i: _research_call(lambda m: m.restore(o or None, i)),
                lambda o, i: _research_call(lambda m: m.purge(o or None, i)),
                lambda o, i: _research_call(lambda m: m.trash_report(o or None, i))))


def _memory_call(fn):
    from src.memory import trash as memory_trash
    try:
        return fn(memory_trash)
    except memory_trash.MemoryTrashError as exc:
        raise TrashError(str(exc), exc.status) from exc


def _memories_list(owner, limit=None):
    rows = _memory_call(lambda m: m.list_trashed(owner or None, limit))
    return [{"id": r["entry"]["id"], "title": (r["entry"].get("text") or "")[:120],
             "detail": f"Memory, {r['entry'].get('kind') or 'fact'}",
             "deleted_at": _iso(_from_ts(r.get("trashed_at") or 0))} for r in rows]


def _memories_available() -> bool:
    from src.memory import trash as memory_trash
    return memory_trash.available()


register(Source("memories", "Memories", _memories_list,
                lambda o, i: _memory_call(lambda m: m.restore(o or None, i)),
                lambda o, i: _memory_call(lambda m: m.purge(o or None, i)),
                lambda o, i: _memory_call(lambda m: m.trash_memory(o or None, i)),
                available=_memories_available))


def _skill_call(fn):
    from src.skills import trash as skill_trash
    try:
        return fn(skill_trash)
    except skill_trash.SkillTrashError as exc:
        raise TrashError(str(exc), exc.status) from exc


def _skills_list(owner, limit=None):
    rows = _skill_call(lambda m: m.list_binned(owner or None, limit))
    return [{"id": s["name"], "title": s["name"],
             "detail": "Skill" + (f": {str(s.get('description') or '')[:80]}" if s.get("description") else ""),
             "deleted_at": _iso(_from_ts(s["archived_at"])) if s.get("archived_at") else None} for s in rows]


def _skills_available() -> bool:
    from src.skills import trash as skill_trash
    return skill_trash.available()


register(Source("skills", "Skills", _skills_list,
                lambda o, i: _skill_call(lambda m: m.restore(o or None, i)),
                lambda o, i: _skill_call(lambda m: m.purge(o or None, i)),
                lambda o, i: _skill_call(lambda m: m.trash_skill(o or None, i)),
                available=_skills_available))


def _draft_query(db, owner):
    from core.database import EditorDraft
    q = db.query(EditorDraft)
    return q.filter(EditorDraft.owner == owner) if owner else q


def _drafts_list(owner, limit=None):
    from core.database import EditorDraft
    db = _db()
    try:
        rows = _draft_query(db, owner).filter(EditorDraft.is_active == False)  # noqa: E712
        rows = rows.order_by(EditorDraft.updated_at.desc())
        rows = (rows.limit(limit) if limit is not None else rows).all()
        return [{"id": d.id, "title": d.name or "Untitled",
                 "detail": "Image editor project" + (f", {d.width}x{d.height}" if d.width and d.height else ""),
                 "deleted_at": _iso(d.updated_at)} for d in rows]
    finally:
        db.close()


def _drafts_set(owner, draft_id: str, *, active: bool, purge: bool = False) -> Dict[str, Any]:
    from core.database import EditorDraft
    db = _db()
    try:
        d = _draft_query(db, owner).filter(EditorDraft.id == draft_id).first()
        if d is None or bool(d.is_active) == active:
            raise _not_found("Project") if active else TrashError("Project not found.", 404)
        if purge:
            db.delete(d)
        else:
            _draft_query(db, owner).filter(EditorDraft.id == draft_id).update(
                {EditorDraft.is_active: active, EditorDraft.updated_at: EditorDraft.updated_at},
                synchronize_session=False)
        db.commit()
        return {}
    finally:
        db.close()


register(Source("editor_drafts", "Image editor projects", _drafts_list,
                lambda o, i: _drafts_set(o, i, active=True),
                lambda o, i: _drafts_set(o, i, active=True, purge=True),
                lambda o, i: _drafts_set(o, i, active=False), reliable_ts=False))


def _run_trash_call(fn):
    from src.automations import run_trash
    try:
        return fn(run_trash)
    except run_trash.RunTrashError as exc:
        raise TrashError(str(exc), exc.status) from exc


register(Source("automation_runs", "Automation runs",
                lambda o, n=None: _run_trash_call(lambda m: m.trash_list(o or None, n)),
                lambda o, i: _run_trash_call(lambda m: m.restore(o or None, i)),
                lambda o, i: _run_trash_call(lambda m: m.purge(o or None, i))))


def _automation_trash_call(fn):
    from src.automations import automation_trash
    try:
        return fn(automation_trash)
    except automation_trash.AutomationTrashError as exc:
        raise TrashError(str(exc), exc.status) from exc


register(Source("automations", "Automations",
                lambda o, n=None: _automation_trash_call(lambda m: m.trash_list(o or None, n)),
                lambda o, i: _automation_trash_call(lambda m: m.restore(o or None, i)),
                lambda o, i: _automation_trash_call(lambda m: m.purge(o or None, i))))


def _users_admin(owner) -> bool:
    am = _AUTH_MANAGER
    if am is None:
        return False
    try:
        from core.deps import _auth_disabled
        if _auth_disabled():
            return True
    except Exception:
        pass
    return bool(owner) and bool(am.is_admin(owner))


def _users_list(owner, limit=None):
    if not _users_admin(owner):
        return []
    rows = []
    for name, entry in _AUTH_MANAGER.trashed_users.items():
        entry = entry if isinstance(entry, dict) else {}
        row = entry.get("row") if isinstance(entry.get("row"), dict) else {}
        by = entry.get("trashed_by") or ""
        rows.append({"id": name, "title": name,
                     "detail": ("Admin user" if row.get("is_admin") else "User") + (f", removed by {by}" if by else ""),
                     "deleted_at": _iso(_from_ts(entry.get("trashed_at") or 0))})
    rows.sort(key=lambda r: r["deleted_at"] or "", reverse=True)
    return rows if limit is None else rows[:int(limit)]


def _users_restore(owner, name: str) -> Dict[str, Any]:
    if not _users_admin(owner):
        raise _not_found("User")
    status = _AUTH_MANAGER.restore_user(name)
    if status == "missing":
        raise _not_found("User")
    if status == "taken":
        raise TrashError("A new account has this name; rename it first.", 409)
    return {}


def owner_in_trash(owner: Any) -> bool:
    """``owner`` is a removed user still in the Trash (their automations hold)."""
    am = _AUTH_MANAGER
    name = str(owner or "").strip().lower()
    if am is None or not name:
        return False
    try:
        return name in am.trashed_users
    except Exception:
        return False


def _users_purge(owner, name: str) -> None:
    if not _users_admin(owner) or not _AUTH_MANAGER.purge_trashed_user(name):
        raise _not_found("User")
    try:
        from src.data.owner_data import purge_owner_data
        purge_owner_data(str(name).strip().lower())
    except Exception as exc:
        logger.warning("Trash: data of purged user %s not removed: %s", name, exc)


register(Source("users", "Users", _users_list, _users_restore, _users_purge,
                available=lambda: _AUTH_MANAGER is not None))
_install_listeners()


def gone_record(gone: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Purged items as run record (no Undo)."""
    from src.data import housekeeping_runs as hr
    labels = {src.key: src.label for src in _SOURCES.values()}
    return hr.new_record("trash", [hr.item("deleted", it.get("title") or it.get("id"),
                                           before=labels.get(it.get("source"), it.get("source")),
                                           after="deleted for good", kind=str(it.get("source") or ""))
                                   for it in gone])
