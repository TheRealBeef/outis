"""Archive & Trash window, the Archive half: one list of archived items over every kind.

Mirrors ``src/data/trash.py``: one ``Source`` per kind (``ARCHIVE_KINDS``). Trash goes through the Trash
registry so its Undo is the Trash restore. Owner ``""`` / ``None`` = single-user mode: every row matches.
(``src/data/archive.py`` is the export / backup zip.)
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)


class ArchiveError(Exception):
    """``status`` = HTTP status routes answer with."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class Source:
    key: str
    list: Callable[[Optional[str]], List[Dict[str, Any]]]
    restore: Callable[[Optional[str], str], Dict[str, Any]]
    archive: Callable[[Optional[str], str], Dict[str, Any]]
    trash: Callable[[Optional[str], str], Dict[str, Any]]
    available: Callable[[], bool] = field(default=lambda: True)

    @property
    def label(self) -> str:
        return C.ARCHIVE_KIND_LABELS.get(self.key, self.key)


_SOURCES: Dict[str, Source] = {}


def register(source: Source) -> None:
    _SOURCES[source.key] = source


def _safe_available(s: Source) -> bool:
    try:
        return bool(s.available())
    except Exception:
        return False


def sources() -> List[Source]:
    return [_SOURCES[k] for k in C.ARCHIVE_KINDS if k in _SOURCES and _safe_available(_SOURCES[k])]


def get_source(kind: str) -> Source:
    s = _SOURCES.get(kind)
    if s is None or kind not in C.ARCHIVE_KINDS or not _safe_available(s):
        raise ArchiveError(f"Unknown archive kind: {kind}", 404)
    return s


def _iso(dt: Any) -> Optional[str]:
    if dt is None or dt == "":
        return None
    if isinstance(dt, (int, float)):
        dt = datetime.fromtimestamp(float(dt), timezone.utc)
    if isinstance(dt, str):
        return dt
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _sort_key(item: Dict[str, Any]) -> float:
    raw = item.get("archived_at")
    if not raw:
        return 0.0
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def list_items(owner: Optional[str], kind: Optional[str] = None, search: str = "") -> Dict[str, Any]:
    """``{items, kinds: [{key, label, count}], total}``; items newest archived first, at most
    ``ARCHIVE_LIST_MAX``. Counts are per kind after search, before the kind filter."""
    if kind:
        get_source(kind)
    needle = str(search or "").strip().lower()
    every: List[Dict[str, Any]] = []
    kinds = []
    for s in sources():
        try:
            rows = s.list(owner)
        except Exception:
            logger.warning("Archive: %s list failed", s.key, exc_info=True)
            rows = []
        rows = [{**r, "kind": s.key} for r in rows]
        if needle:
            rows = [r for r in rows if needle in f"{r.get('title') or ''} {r.get('detail') or ''}".lower()]
        kinds.append({"key": s.key, "label": s.label, "count": len(rows)})
        if not kind or kind == s.key:
            every.extend(rows)
    every.sort(key=_sort_key, reverse=True)
    return {"items": every[:C.ARCHIVE_LIST_MAX], "kinds": kinds, "total": len(every)}


def restore(owner: Optional[str], kind: str, item_id: str) -> Dict[str, Any]:
    return {"restored": True, "kind": kind, "id": item_id, **(get_source(kind).restore(owner, item_id) or {})}


def archive(owner: Optional[str], kind: str, item_id: str) -> Dict[str, Any]:
    return {"archived": True, "kind": kind, "id": item_id, **(get_source(kind).archive(owner, item_id) or {})}


def trash(owner: Optional[str], kind: str, item_id: str) -> Dict[str, Any]:
    return {"trashed": True, "kind": kind, "id": item_id, **(get_source(kind).trash(owner, item_id) or {})}


def _via_trash(source: str):
    """Trash through the Trash registry; Undo = its restore."""
    def run(owner, item_id):
        from src.data import trash as data_trash
        try:
            data_trash.trash(owner, source, item_id)
        except data_trash.TrashError as exc:
            raise ArchiveError(str(exc), exc.status) from exc
        return {"undo": {"source": source, "id": item_id}}
    return run


# ── chats ─────────────────────────────────────────────────────────────────

def _db():
    from core import database
    return database.SessionLocal()


def _chat_query(db, owner):
    from core.database import Session as DbSession
    q = db.query(DbSession)
    return q.filter(DbSession.owner == owner) if owner else q


def _parked_project_chats(db) -> set:
    """Chats of archived / trashed projects: they come back with their project."""
    from core.database import Project, ProjectChat
    rows = (db.query(ProjectChat.session_id).join(Project, Project.id == ProjectChat.project_id)
            .filter(Project.status != "active").all())
    return {r[0] for r in rows}


def _chats_list(owner) -> List[Dict[str, Any]]:
    from core.database import Session as DbSession
    db = _db()
    try:
        rows = (_chat_query(db, owner)
                .filter(DbSession.archived == True, DbSession.trashed_at.is_(None))  # noqa: E712
                .all())
        skip = _parked_project_chats(db) if rows else set()
        out = []
        for s in rows:
            if s.id in skip:
                continue
            n = int(s.message_count or 0)
            out.append({"id": s.id, "title": s.name or "Untitled chat",
                        "detail": f"{n} message{'' if n == 1 else 's'}",
                        "archived_at": _iso(getattr(s, "archived_at", None) or s.updated_at),
                        "href": f"#open=chat:{s.id}"})
        return out
    finally:
        db.close()


def _chat_row(db, owner, sid: str):
    from core.database import Session as DbSession
    row = _chat_query(db, owner).filter(DbSession.id == sid).first()
    if row is None or row.trashed_at is not None:
        raise ArchiveError("Chat not found.", 404)
    return row


def _lifecycle(name: str):
    """``src.data.lifecycle.<name>`` or None (module not there yet)."""
    try:
        from src.data import lifecycle
        return getattr(lifecycle, name)
    except (ImportError, AttributeError):
        logger.debug("Archive: lifecycle.%s missing; column write", name)
        return None


def _chats_restore(owner, sid: str) -> Dict[str, Any]:
    db = _db()
    try:
        row = _chat_row(db, owner, sid)
        if sid in _parked_project_chats(db):
            raise ArchiveError("This chat's project is archived; restore the project.", 409)
        if not row.archived:
            return {}
        chat_owner = row.owner
    finally:
        db.close()
    fn = _lifecycle("unarchive_chat")
    if fn is not None:
        fn(chat_owner, sid, by="user")
        return {}
    _chats_set(owner, sid, False)
    from src.workspace import files as workspace_files
    workspace_files.restore_chat_folder(chat_owner, sid)
    return {}


def _chats_set(owner, sid: str, archived: bool) -> None:
    """Column write when the lifecycle module is not there."""
    from core.database import utcnow_naive
    from src.data import trash as data_trash
    db = _db()
    try:
        row = _chat_row(db, owner, sid)
        row.archived = archived
        if hasattr(row, "archived_at"):
            row.archived_at = utcnow_naive() if archived else None
        if not archived:
            row.trashed_from_archive = None
        row.updated_at = utcnow_naive()
        db.commit()
    finally:
        db.close()
    mem = data_trash._mem_session(sid)
    if mem is not None:
        mem.archived = archived


def _chats_archive(owner, sid: str) -> Dict[str, Any]:
    db = _db()
    try:
        chat_owner = _chat_row(db, owner, sid).owner
    finally:
        db.close()
    fn = _lifecycle("archive_chat")
    if fn is not None:
        fn(chat_owner, sid, by="user")
    else:
        _chats_set(owner, sid, True)
    return {}


register(Source("chats", _chats_list, _chats_restore, _chats_archive, _via_trash("chats")))


# ── projects ──────────────────────────────────────────────────────────────

def _projects():
    from src.projects import store
    return store


def _project_call(fn):
    store = _projects()
    try:
        return fn(store)
    except store.ProjectError as exc:
        raise ArchiveError(str(exc), getattr(exc, "status", 400)) from exc


def _projects_list(owner) -> List[Dict[str, Any]]:
    rows = _project_call(lambda s: s.list_projects(owner or "", s.ARCHIVED))
    out = []
    for p in rows:
        n = len(p.get("chat_ids") or [])
        out.append({"id": p["id"], "title": p.get("name") or "Project",
                    "detail": f"{n} chat{'' if n == 1 else 's'}",
                    "archived_at": p.get("archived_at"), "expires_at": p.get("delete_on"),
                    "href": f"#open=project:{p['id']}"})
    return out


register(Source("projects", _projects_list,
                lambda o, i: (_project_call(lambda s: s.restore(o or "", i)), {})[1],
                lambda o, i: (_project_call(lambda s: s.archive(o or "", i)), {})[1],
                _via_trash("projects")))


# ── research reports ──────────────────────────────────────────────────────

def _research_list(owner) -> List[Dict[str, Any]]:
    from src.research import trash as research_trash
    out = []
    for rid, data in research_trash.list_reports(owner or None):
        if not data.get("archived"):
            continue
        n = len(data.get("sources") or [])
        out.append({"id": rid, "title": data.get("query") or "Research",
                    "detail": f"{n} source{'' if n == 1 else 's'}",
                    "archived_at": _iso(data.get("archived_at") or data.get("completed_at")
                                        or data.get("started_at") or None),
                    "href": f"#research-{rid}"})
    return out


def _research_set(owner, rid: str, archived: bool) -> Dict[str, Any]:
    from src.research import trash as research_trash
    from src.research.handler import update_research_json
    if research_trash.load_report(owner or None, rid) is None:
        raise ArchiveError("Research not found.", 404)

    def mutate(data):
        data["archived"] = archived
    try:
        if update_research_json(rid, mutate, create=False) is None:
            raise ArchiveError("Research not found.", 404)
    except ValueError as exc:
        raise ArchiveError("Research not found.", 404) from exc
    return {}


register(Source("research", _research_list,
                lambda o, i: _research_set(o, i, False),
                lambda o, i: _research_set(o, i, True),
                _via_trash("research")))


def _vault_on() -> bool:
    from src.vault import store as vault_store
    return vault_store.enabled()


# ── entities ──────────────────────────────────────────────────────────────

def _entity_call(fn):
    from src.entities import store as es
    try:
        return fn(es)
    except LookupError as exc:
        raise ArchiveError("Entity not found.", 404) from exc
    except es.EntityError as exc:
        raise ArchiveError(str(exc), 400) from exc


def _entities_list(owner) -> List[Dict[str, Any]]:
    rows = _entity_call(lambda es: es.list_entities(owner or "", status="archived"))
    return [{"id": e["id"], "title": e.get("name") or "Entity",
             "detail": str(e.get("kind") or "").replace("_", " ").capitalize(),
             "archived_at": e.get("updated_at"), "href": f"#open=entity:{e['id']}"} for e in rows]


def _entity_owned(owner, eid: str) -> None:
    rows = _entity_call(lambda es: es.list_entities(owner or "", include_archived=True, ids=[eid]))
    if not rows:
        raise ArchiveError("Entity not found.", 404)


def _entities_set(owner, eid: str, status: str) -> Dict[str, Any]:
    _entity_owned(owner, eid)
    _entity_call(lambda es: es.update_entity(owner or "", eid, {"status": status}))
    return {}


def _entities_trash(owner, eid: str) -> Dict[str, Any]:
    _entity_owned(owner, eid)
    _entity_call(lambda es: es.delete_entity(owner or "", eid))
    return {"undo": {"source": "pages", "id": eid}}


register(Source("entities", _entities_list,
                lambda o, i: _entities_set(o, i, "confirmed"),
                lambda o, i: _entities_set(o, i, "archived"),
                _entities_trash, available=_vault_on))


# ── memories ──────────────────────────────────────────────────────────────

def _memory_trash():
    from src.memory import trash as memory_trash
    return memory_trash


def _memories_available() -> bool:
    return _memory_trash().available()


def _memories_list(owner) -> List[Dict[str, Any]]:
    mm = _memory_trash()._manager()
    out = []
    for m in mm.load(owner=owner or None):
        if not m.get("archived"):
            continue
        out.append({"id": m.get("id"), "title": (m.get("text") or "")[:200] or "Memory",
                    "detail": str(m.get("kind") or "fact").capitalize(),
                    "archived_at": _iso(m.get("archived_at") or m.get("updated_at") or m.get("timestamp")),
                    "href": f"#open=memory:{m.get('id')}"})
    return out


def _memories_set(owner, mid: str, archived: bool) -> Dict[str, Any]:
    mt = _memory_trash()
    try:
        mm = mt._manager()
    except mt.MemoryTrashError as exc:
        raise ArchiveError(str(exc), exc.status) from exc
    with mt._LOCK:
        entries = mm.load_all_for_update()
        target = next((m for m in entries if m.get("id") == mid), None)
        if target is None or (owner and target.get("owner") != owner):
            raise ArchiveError("Memory not found.", 404)
        if bool(target.get("archived")) == archived:
            return {}
        if archived:
            target["archived"] = True
        else:
            target.pop("archived", None)
        mm.save(entries)
    return {}


register(Source("memories", _memories_list,
                lambda o, i: _memories_set(o, i, False),
                lambda o, i: _memories_set(o, i, True),
                _via_trash("memories"), available=_memories_available))
