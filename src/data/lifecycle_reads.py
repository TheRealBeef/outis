"""Read filters of the chat / project lifecycle (src/data/lifecycle.py): work items of archived, trashed or
gone chats and archived / trashed projects leave Needs you; knowledge sources stay
(``LIFECYCLE_KEEP_SOURCES``). Restore brings them back (rows are never touched here)."""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, Set

from src import constants as C

logger = logging.getLogger(__name__)

NEEDS_YOU_FILTER = "archived"


def needs_you_hidden(owner: Any, items: Iterable[Dict[str, Any]]) -> Set[str]:
    """Keys of Needs-you items whose ``scope`` names an archived / trashed chat or project (two queries)."""
    from src.data import lifecycle
    work = [i for i in items or () if isinstance(i, dict) and i.get("source") not in C.LIFECYCLE_KEEP_SOURCES]
    scoped = [(i, i.get("scope") or {}) for i in work]
    scoped = [(i, s) for i, s in scoped if isinstance(s, dict) and (s.get("session_id") or s.get("project_id"))]
    if not scoped:
        return set()
    sids = {str(s["session_id"]) for _i, s in scoped if s.get("session_id")}
    hidden_s = set(parked_chats(sids))
    hidden_p = lifecycle.hidden_project_ids(owner or None) if any(s.get("project_id") for _i, s in scoped) else set()
    return {str(i.get("key")) for i, s in scoped
            if str(s.get("session_id") or "") in hidden_s or str(s.get("project_id") or "") in hidden_p}


def install() -> None:
    """Register the Needs-you filter; idempotent."""
    from src.notify import needs_you
    needs_you.add_filter(NEEDS_YOU_FILTER, needs_you_hidden)


def plan_chat_states(chat_ids: Iterable[str]) -> Dict[str, str]:
    """{chat id: "live" | "archived" | "trashed" | "gone"} in one query."""
    from core.database import Session as DbSession, SessionLocal
    from src.data import lifecycle
    ids = [str(i) for i in dict.fromkeys(chat_ids) if i]
    if not ids:
        return {}
    with SessionLocal() as db:
        rows = {r[0]: r for r in db.query(DbSession.id, DbSession.archived, DbSession.trashed_at)
                .filter(DbSession.id.in_(ids)).all()}
    return {sid: lifecycle._state_of(rows.get(sid)) for sid in ids}


def parked_chats(chat_ids: Iterable[str]) -> Dict[str, Any]:
    """{chat id: parked since (datetime or None)} of archived / trashed chats among ``chat_ids``."""
    from core.database import Session as DbSession, SessionLocal
    ids = [str(i) for i in dict.fromkeys(chat_ids) if i]
    if not ids:
        return {}
    with SessionLocal() as db:
        rows = (db.query(DbSession.id, DbSession.archived, DbSession.archived_at, DbSession.trashed_at)
                .filter(DbSession.id.in_(ids)).all())
    return {sid: (at or trashed) for sid, archived, at, trashed in rows if archived or trashed}


def parked_project_chats(db) -> Set[str]:
    """Chats of archived / trashed projects: they come back with their project."""
    from core.database import Project, ProjectChat
    return {r[0] for r in db.query(ProjectChat.session_id).join(Project, Project.id == ProjectChat.project_id)
            .filter(Project.status != "active").all()}
