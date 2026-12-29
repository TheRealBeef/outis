"""Incognito chats: nothing of one is stored, whoever writes it (core/private_rows.py). A chat is one from its
creation or its first incognito turn, until it is deleted; only a chat without saved messages can become one. The
mark is on the chat's row: a turn the server starts, or a restart, does not turn it into a normal chat."""
from __future__ import annotations

import logging
import threading
from datetime import timedelta
from typing import Any, Iterable

from fastapi import HTTPException

from core import hooks, log_safety, private_files, private_rows

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_CHATS: set = set()
_TEMP: set = set()  # private since this version made them so, not renamed: name not stored, may be cleaned up
_RENAMED: set = set()  # renamed by the user before their first private turn
FIELD = "incognito"
REFUSED = ("This chat has saved messages, so it can't take a private one. Your message was not sent and not saved. "
           "Start a new Nobody chat for it.")
KEPT_NOTE = "This chat is private: its messages are not saved and are gone after a restart of Outis."
NO_RESEARCH = ("Research is not available in a private (Nobody) chat: it stores the question, the sources and a report. "
               "Search and read pages here instead, or ask the user to start the research in an ordinary chat.")
NO_MESSAGE = ("A private (Nobody) chat sends nothing to Messages: it would be stored there. Say it in this chat.")
NO_COPY = "An incognito chat is not saved, so it can't be copied into a new chat."


def of_turn(session_id: Any, form_says: bool) -> bool:
    """Whether this turn is incognito."""
    sid = str(session_id or "")
    if not form_says or not sid or has(sid):
        return form_says or has(sid)
    if has_saved(sid):
        raise HTTPException(400, REFUSED)
    _mark(sid)
    return True


def begin(session_id: Any, *, temp: bool = False) -> None:
    """From here on nothing of the chat is stored."""
    private_rows.install()
    with _LOCK:
        _CHATS.add(str(session_id))
        if temp:
            _TEMP.add(str(session_id))


def is_temp(session_id: Any) -> bool:
    return str(session_id or "") in _TEMP


def renamed(session_id: Any) -> bool:
    """The user gave the chat a name: they want to keep it. A private one gets its name stored and is never cleaned
    up by itself; its messages stay unsaved. Returns whether it is private."""
    from core.database import Session, SessionLocal
    sid = str(session_id)
    with _LOCK:
        _RENAMED.add(sid)
    if not has(sid):
        return False
    with SessionLocal() as db:
        db.query(Session).filter(Session.id == sid).update({"incognito_temp": None}, synchronize_session=False)
        db.commit()
    with _LOCK:
        _TEMP.discard(sid)
    private_rows.forget_row("Session", sid)
    return True


def hide_log_text() -> None:
    """Rest of this task: log lines without their text."""
    log_safety.HIDE_TEXT.set(True)


def text_hidden() -> bool:
    return log_safety.HIDE_TEXT.get()


def private_work(*session_ids: Any) -> bool:
    """The one question every writer and sender asks: is this for an incognito chat? True inside such a chat's turn
    (whatever it calls), or when one of the ids is such a chat."""
    return text_hidden() or any(has(s) for s in session_ids)


def has_saved(session_id: Any) -> bool:
    from core.database import ChatMessage, SessionLocal
    with SessionLocal() as db:
        return db.query(ChatMessage.id).filter(ChatMessage.session_id == str(session_id)).first() is not None


def _mark(sid: str) -> None:
    from core.database import Session, SessionLocal, utcnow_naive
    from src.constants import INCOGNITO_IDLE_SECONDS
    begin(sid)
    try:
        with SessionLocal() as db:
            row = db.query(Session).filter(Session.id == sid).first()
            if row is not None:
                new = bool(row.created_at) and utcnow_naive() - row.created_at < timedelta(seconds=INCOGNITO_IDLE_SECONDS)
                row.incognito, row.updated_at = True, row.updated_at
                if not new or sid in _RENAMED:  # an older chat, or one with the user's name: kept
                    db.commit()
                    return
                row.incognito_temp = True
                begin(sid, temp=True)
                name, row.name = row.name, private_rows.NAME
                db.flush()
                row.name = name  # the real one stays in memory
                db.commit()
    except Exception:
        logger.warning("chat %s not marked incognito on disk", sid, exc_info=True)


def _was_ordinary(rows: Iterable[tuple]) -> bool:
    """Whether stored messages prove the chat was a normal one before the mark: they begin with a message the user
    typed and the model's answer to it. Commands, notices and pasted-in rows prove nothing."""
    from core.jsonutil import loads_or
    asked = False
    for role, raw in rows:
        meta = loads_or(raw, None)
        meta = meta if isinstance(meta, dict) else {}
        if meta.get("source") or meta.get("hidden") or meta.get("autonomy_notice"):
            continue
        if role == "user" and not asked:
            asked = True
        elif role == "assistant" and asked:
            # only the server writes prompt_manifest
            return bool(meta.get("prompt_manifest")) and not meta.get("continuation")
        else:
            return False
    return False


def load() -> int:
    """App start, before anything runs, and after a backup import."""
    from core.database import ChatMessage, Session, SessionLocal
    with SessionLocal() as db:
        temp = dict(db.query(Session.id, Session.incognito_temp).filter(Session.incognito.is_(True)).all())
        ids = [sid for sid in temp if not has(sid)]
        wrong = [sid for sid in ids if _was_ordinary(
            db.query(ChatMessage.role, ChatMessage.meta_data).filter(ChatMessage.session_id == sid)
            .order_by(ChatMessage.timestamp))]
        if wrong:
            db.query(Session).filter(Session.id.in_(wrong)).update(
                {"incognito": None, "updated_at": Session.updated_at}, synchronize_session=False)
            db.commit()
    ids = [sid for sid in ids if sid not in wrong]
    for sid in ids:
        begin(sid, temp=bool(temp[sid]))
    if ids:
        private_rows.drop_empty(ids)
    return len(ids)


def has(session_id: Any) -> bool:
    return str(session_id or "") in _CHATS


def any_open() -> bool:
    return bool(_CHATS)


def forget(session_id: Any) -> None:
    sid = str(session_id or "")
    with _LOCK:
        _CHATS.discard(sid)
        _TEMP.discard(sid)
        _RENAMED.discard(sid)
    private_rows.forget(sid)
    private_files.drop(sid)
    hooks.run("private.forgotten", sid)
