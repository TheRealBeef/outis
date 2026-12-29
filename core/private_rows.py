"""Rows of incognito chats. Their text stays in this process: the database gets the row with empty text, and a row
read back gets its text again. Messages get no row at all."""
from __future__ import annotations

import threading
from typing import Any, Dict, Tuple

from sqlalchemy import Text, event, inspect, select
from sqlalchemy.orm import Session as OrmSession
from sqlalchemy.orm.attributes import set_committed_value

from core import hooks

NAME = "Nobody"  # what the database holds as an incognito chat's name

# chat-owned tables: besides every Text column, these String ones; helper texts: src/agent/subagents.py
_TABLES: Dict[str, Tuple[str, ...]] = {
    "ChatPlan": (), "ChatGoal": (), "ChatEvidence": ("subject",), "ChatSummary": (), "ChatWakeup": (),
    "ChatQueueItem": (), "ChatAutonomy": (), "ChatAutonomyLog": (), "UserQuestion": (), "PendingDraft": (),
    "PendingToolApprovalRow": (), "BackgroundToolJob": (), "ActivityEvent": ("title",), "LookoutDelivery": (),
}
# worthless without their text
_DROP_AT_START = ("ChatPlan", "ChatGoal", "ChatSummary", "ChatQueueItem", "UserQuestion", "PendingDraft",
                  "PendingToolApprovalRow", "BackgroundToolJob")
# read by SQL or after a restart; no words of the chat
_STAY = {"ChatWakeup": ("arg", "reason", "request_json", "authority_json"), "ChatQueueItem": ("reason",)}

_LOCK = threading.Lock()
_TEXT: Dict[Tuple[str, Any], Dict[str, Any]] = {}
_CHAT_OF: Dict[Tuple[str, Any], str] = {}
_installed = False


def _columns(cls, extra) -> Tuple[str, ...]:
    skip = _STAY.get(cls.__name__, ())
    return tuple(p.key for p in inspect(cls).column_attrs
                 if p.key not in skip and (isinstance(p.columns[0].type, Text) or p.key in extra))


def _listen(cls, cols: Tuple[str, ...]) -> None:
    from core import private_chats
    pk = inspect(cls).primary_key[0].key
    chat_key = "id" if cls.__name__ == "Session" else "session_id"

    def chat_of(conn, row) -> Any:
        """A row changed after a commit has only its changed columns loaded."""
        if chat_key in row.__dict__:
            return row.__dict__[chat_key]
        ident = inspect(row).identity
        return conn.scalar(select(getattr(cls, chat_key)).where(getattr(cls, pk) == ident[0])) if ident else None

    def hide(_mapper, conn, row) -> None:
        data = row.__dict__
        if not private_chats.any_open():
            return
        chat = chat_of(conn, row)
        if not private_chats.has(chat) or (cls.__name__ == "Session" and not private_chats.is_temp(chat)):
            return
        held = {c: data[c] for c in cols if c in data}
        row._private_text = (str(chat), held)
        for c in [c for c in held if held[c]]:
            data[c] = NAME if (cls.__name__, c) == ("Session", "name") else ""

    def show(_mapper, _conn, row) -> None:
        chat, held = row.__dict__.pop("_private_text", (None, None))
        if held is None:
            return
        state = inspect(row)
        data, key = row.__dict__, (cls.__name__, state.identity[0] if state.identity else row.__dict__[pk])
        with _LOCK:
            kept = _TEXT.setdefault(key, {})
            for c, value in held.items():
                if value:
                    kept[c] = value
                else:
                    kept.pop(c, None)
            _CHAT_OF[key] = chat
        data.update(held)

    def fill(row, *_a) -> None:
        state = inspect(row)
        for c, value in (_TEXT.get((cls.__name__, state.identity[0] if state.identity else None)) or {}).items():
            if c in row.__dict__ and c not in state.committed_state:
                set_committed_value(row, c, value)

    for name in ("before_insert", "before_update"):
        event.listen(cls, name, hide)
    for name in ("after_insert", "after_update"):
        event.listen(cls, name, show)
    event.listen(cls, "load", fill)
    event.listen(cls, "refresh", fill)


def _keep_messages(db, _ctx, _instances) -> None:
    from core import private_chats
    from core.database import ChatMessage, ChatMessageArchive
    for row in [r for r in db.new if isinstance(r, (ChatMessage, ChatMessageArchive))]:
        if private_chats.has(row.session_id):
            db.expunge(row)
            if isinstance(row, ChatMessage):
                keep_message(row.session_id, row.role, row.content, _meta(row.meta_data))


def _meta(raw: Any) -> dict:
    from core.jsonutil import loads_or
    meta = loads_or(raw, None)
    return meta if isinstance(meta, dict) else {}


def keep_message(session_id: Any, role: str, content: Any, metadata: Any = None) -> None:
    """Into the chat's history in memory (hook ``private.message``)."""
    for keep in hooks.callbacks("private.message"):
        keep(str(session_id), role, content, metadata or None)


def install() -> None:
    global _installed
    with _LOCK:
        if _installed:
            return
        _installed = True
    from core import database
    for name, extra in _TABLES.items():
        cls = getattr(database, name)
        _listen(cls, _columns(cls, extra))
    _listen(database.Session, ("name",))  # outside_content stays: a safety mark
    event.listen(OrmSession, "before_flush", _keep_messages)


def drop_empty(chat_ids) -> None:
    """App start: rows whose text went with the last process."""
    from core import database
    with database.SessionLocal() as db:
        for name in _DROP_AT_START:
            cls = getattr(database, name)
            texts = [getattr(cls, c) for c in _columns(cls, _TABLES[name])]
            q = db.query(cls).filter(cls.session_id.in_(list(chat_ids)))
            for col in texts:
                q = q.filter((col.is_(None)) | (col == "") | (col == "[]"))
            q.delete(synchronize_session=False)
        db.commit()


def forget_row(table: str, row_id: str) -> None:
    with _LOCK:
        _CHAT_OF.pop((table, row_id), None)
        _TEXT.pop((table, row_id), None)


def forget(session_id: str) -> None:
    with _LOCK:
        for key in [k for k, sid in _CHAT_OF.items() if sid == session_id]:
            _CHAT_OF.pop(key, None)
            _TEXT.pop(key, None)
