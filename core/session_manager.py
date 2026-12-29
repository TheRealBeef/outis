"""Session business logic and DB persistence: load, messages, lifecycle."""

import json
import uuid
import logging
from datetime import datetime, timezone, timedelta
from typing import Dict, Optional

from sqlalchemy import func

from .database import Session as DbSession, ChatMessage as DbChatMessage, Document as DbDocument, SessionLocal, utcnow_naive
from .models import Session, ChatMessage
from core import hooks, private_chats, private_rows
from core.attachment_refs import persistable_message_content
from core.jsonutil import clean_text

from .models import set_session_manager_instance, get_session_manager_instance

logger = logging.getLogger(__name__)


def _message_timestamp_iso(value: Optional[datetime]) -> Optional[str]:
    """Stable ISO timestamp for message metadata."""
    if not value:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


def drop_unsaved(session, message) -> None:
    """Remove a message that failed to persist from in-memory history (by identity). A user row stays: the running
    turn answers it (the error is logged)."""
    if getattr(message, "role", None) == "user":
        return
    hist = getattr(session, "history", None) or []
    for i in range(len(hist) - 1, -1, -1):
        if hist[i] is message:
            del hist[i]
            break
    session.message_count = len(hist)


def marker_insert_index(history: list) -> int:
    """Compaction marker index; before trailing user message, else end."""
    if history:
        last = history[-1]
        role = last.get("role") if isinstance(last, dict) else getattr(last, "role", None)
        if role == "user":
            return len(history) - 1
    return len(history)


def _parse_msg_content(raw):
    """Message content from DB; JSON arrays back to multimodal lists."""
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str) and raw.startswith('[{') and '"type"' in raw:
        try:
            parsed = json.loads(raw)
            _BLOCK_TYPES = {
                "text", "image", "image_url", "audio", "input_audio",
                "input_image", "document", "file",
            }
            if (isinstance(parsed, list) and parsed
                    and all(isinstance(p, dict) and p.get("type") in _BLOCK_TYPES
                            for p in parsed)):
                return parsed
        except (json.JSONDecodeError, ValueError):
            pass
    return raw


class SessionManager:
    """Chat sessions with DB persistence."""

    def __init__(self, sessions_file: str = None):
        self.sessions: Dict[str, Session] = {}
        self.upload_handler = None
        self.load_sessions()


    def _reserve_message_uploads(self, owner, content, metadata) -> Optional[str]:
        """Owner-reserve uploads a message names; first missing id, None when all held or no handler."""
        handler = getattr(self, "upload_handler", None)
        return handler.reserve_message_references(owner, content, metadata) if handler is not None else None

    def load_sessions(self):
        """Load recent session metadata only; `get_session` hydrates messages."""
        with SessionLocal() as db:
            try:
                db_sessions = db.query(DbSession).filter(
                    DbSession.archived == False,
                    DbSession.messages.any(),
                ).order_by(DbSession.last_accessed.desc()).limit(100).all()

                message_counts = {}
                if db_sessions:
                    message_counts = dict(
                        db.query(DbChatMessage.session_id, func.count(DbChatMessage.id))
                        .filter(DbChatMessage.session_id.in_([row.id for row in db_sessions]))
                        .group_by(DbChatMessage.session_id)
                        .all()
                    )

                loaded_count = 0
                for db_session in db_sessions:
                    try:
                        session = self._db_to_session_meta(db_session)
                        if session is not None:
                            session.message_count = message_counts[db_session.id]
                            self.sessions[db_session.id] = session
                            loaded_count += 1
                    except Exception as e:
                        logger.error(f"Error loading session {db_session.id}: {e}")
                        continue

                logger.info(f"Loaded {loaded_count} session(s) (metadata only)")

            except Exception as e:
                logger.error(f"Error loading sessions: {e}")
                self.sessions = {}

    def _db_to_session_meta(self, db_session: DbSession) -> Optional[Session]:
        """Session with empty history; `get_session` hydrates on first read."""
        headers = db_session.headers
        if isinstance(headers, str):
            try:
                headers = json.loads(headers)
            except json.JSONDecodeError:
                headers = {}
        session = Session(
            id=db_session.id,
            name=db_session.name,
            endpoint_url=db_session.endpoint_url,
            model=db_session.model,
            archived=db_session.archived,
            headers=headers,
            history=[],
            owner=getattr(db_session, "owner", None),
            is_important=getattr(db_session, "is_important", False) or False,
            memory_extraction_enabled=getattr(db_session, "memory_extraction_enabled", True) is not False,
            memory_injection_enabled=getattr(db_session, "memory_injection_enabled", True) is not False,
            skill_injection_enabled=getattr(db_session, "skill_injection_enabled", True) is not False,
            thinking_mode=getattr(db_session, "thinking_mode", "") or "",
            temperature_override=getattr(db_session, "temperature_override", None),
            cwd=getattr(db_session, "cwd", None) or None,
            endpoint_id=getattr(db_session, "endpoint_id", None) or None,
        )
        session.message_count = getattr(db_session, "message_count", 0) or 0
        return session

    def _db_to_session(self, db_session: DbSession, db) -> Optional[Session]:
        """DB session to Session."""
        history = []

        if db_session.messages:
            for db_msg in sorted(db_session.messages, key=lambda r: (r.timestamp is None, r.timestamp or 0)):
                meta = json.loads(db_msg.meta_data) if db_msg.meta_data else {}
                if meta is None: meta = {}
                meta['_db_id'] = db_msg.id
                meta.setdefault('timestamp', _message_timestamp_iso(db_msg.timestamp))
                history.append(ChatMessage(
                    role=db_msg.role,
                    content=_parse_msg_content(db_msg.content),
                    metadata=meta,
                ))
        else:
            db_messages = db.query(DbChatMessage).filter(
                DbChatMessage.session_id == db_session.id
            ).order_by(DbChatMessage.timestamp).all()

            for db_msg in db_messages:
                meta = json.loads(db_msg.meta_data) if db_msg.meta_data else {}
                if meta is None: meta = {}
                meta['_db_id'] = db_msg.id
                meta.setdefault('timestamp', _message_timestamp_iso(db_msg.timestamp))
                history.append(ChatMessage(
                    role=db_msg.role,
                    content=_parse_msg_content(db_msg.content),
                    metadata=meta,
                ))

        if not history:
            return None

        headers = db_session.headers
        if isinstance(headers, str):
            try:
                headers = json.loads(headers)
            except json.JSONDecodeError:
                headers = {}

        session = Session(
            id=db_session.id,
            name=db_session.name,
            endpoint_url=db_session.endpoint_url,
            model=db_session.model,
            archived=db_session.archived,
            headers=headers,
            history=history,
            owner=getattr(db_session, 'owner', None),
            is_important=getattr(db_session, 'is_important', False) or False,
            memory_extraction_enabled=getattr(db_session, 'memory_extraction_enabled', True) is not False,
            memory_injection_enabled=getattr(db_session, 'memory_injection_enabled', True) is not False,
            skill_injection_enabled=getattr(db_session, 'skill_injection_enabled', True) is not False,
            thinking_mode=getattr(db_session, "thinking_mode", "") or "",
            temperature_override=getattr(db_session, "temperature_override", None),
            cwd=getattr(db_session, "cwd", None) or None,
            endpoint_id=getattr(db_session, "endpoint_id", None) or None,
        )

        session.message_count = len(history)
        return session


    def add_message(self, session_id: str, message: ChatMessage):
        """Append message and persist."""
        session = self.get_session(session_id)
        session.history.append(message)
        session._history = session.history
        session.message_count = len(session.history)

        if self._persist_message(session_id, message) is False:
            drop_unsaved(session, message)

    def _persist_message(self, session_id: str, message: ChatMessage) -> Optional[bool]:
        """Persist one message. True = saved; False = save failed (caller drops it from memory);
        None = no session row to save into (in-memory or deleted session: kept as is), or an incognito chat's."""
        if private_chats.has(session_id):
            private_rows.keep_message(session_id, message.role, message.content, message.metadata)
            session = self.sessions.get(session_id)
            if session is not None:  # its history is the one in memory, not this list
                session.history = session._history = [m for m in session.history if m is not message]
                session.message_count = len(session.history)
            return None
        with SessionLocal() as db:
            try:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session is None:
                    self.sessions.pop(session_id, None)
                    logger.warning("Dropping message for deleted session %s", session_id)
                    return None

                missing_upload_id = self._reserve_message_uploads(
                    getattr(db_session, "owner", None), message.content, message.metadata)
                if missing_upload_id:
                    raise ValueError(
                        f"Referenced upload is no longer available: {missing_upload_id}"
                    )

                msg_id = str(uuid.uuid4())
                msg_time = datetime.utcnow()
                message.content = clean_text(message.content)
                message.metadata = clean_text(message.metadata) if message.metadata is not None else {}
                message.metadata.setdefault('timestamp', _message_timestamp_iso(msg_time))
                _content = persistable_message_content(message.content, message.metadata)
                db_message = DbChatMessage(
                    id=msg_id,
                    session_id=session_id,
                    role=message.role,
                    content=_content,
                    meta_data=json.dumps(message.metadata) if message.metadata else None,
                    timestamp=msg_time,
                )
                db.add(db_message)

                db.flush()
                db_session.message_count = db.query(DbChatMessage).filter(
                    DbChatMessage.session_id == session_id).count()
                _now = datetime.now(timezone.utc)
                db_session.last_accessed = _now
                db_session.last_message_at = _now
                for settle in hooks.callbacks("message.saving"):
                    settle(db, session_id, message)

                db.commit()

                message.metadata['_db_id'] = msg_id

                logger.debug(f"Persisted message to session {session_id}")
                return True

            except Exception as e:
                logger.error(f"Error persisting message: {e}")
                db.rollback()
                cached = self.sessions.get(session_id)
                if cached is not None:
                    drop_unsaved(cached, message)
                return False

    def truncate_messages(self, session_id: str, keep_count: int) -> bool:
        """Truncate history to first `keep_count` messages."""
        session = self.get_session(session_id)

        if keep_count < 0:
            return False

        with SessionLocal() as db:
            try:
                db_messages = db.query(DbChatMessage).filter(
                    DbChatMessage.session_id == session_id
                ).order_by(DbChatMessage.timestamp).all()

                deleted = 0
                for fn in hooks.callbacks("messages.removing"):
                    fn(db, session_id, db_messages[keep_count:])
                for msg in db_messages[keep_count:]:
                    db.delete(msg)
                    deleted += 1

                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session:
                    db_session.message_count = min(keep_count, len(db_messages))
                    db_session.updated_at = datetime.now(timezone.utc)

                db.commit()

                session.history = session.history[:keep_count]
                session._history = session.history

                logger.info(f"Truncated session {session_id} to {keep_count} messages")
                return True

            except Exception as e:
                logger.error(f"Error truncating session: {e}")
                db.rollback()
                return False

    def replace_messages(self, session_id: str, messages: list) -> bool:
        """Replace persisted and in-memory history atomically."""
        session = self.get_session(session_id)
        with SessionLocal() as db:
            try:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session is None:
                    logger.warning("Cannot replace history for missing session %s", session_id)
                    return False

                for message in messages:
                    missing_upload_id = self._reserve_message_uploads(
                        getattr(db_session, "owner", None), message.content, message.metadata)
                    if missing_upload_id:
                        raise ValueError(
                            f"Referenced upload is no longer available: {missing_upload_id}"
                        )

                db.query(DbChatMessage).filter(DbChatMessage.session_id == session_id).delete()
                now = datetime.now(timezone.utc)
                for i, message in enumerate(messages):
                    msg_id = str(uuid.uuid4())
                    db_message = DbChatMessage(
                        id=msg_id,
                        session_id=session_id,
                        role=message.role,
                        content=persistable_message_content(message.content, message.metadata),
                        meta_data=json.dumps(message.metadata) if message.metadata else None,
                        timestamp=now + timedelta(microseconds=i),
                    )
                    db.add(db_message)
                    if message.metadata is None:
                        message.metadata = {}
                    message.metadata["_db_id"] = msg_id

                db_session.message_count = len(messages)
                db_session.updated_at = now
                db_session.last_accessed = now
                db_session.last_message_at = now

                db.commit()
                session.history = list(messages)
                session._history = session.history
                session.message_count = len(messages)
                logger.info("Replaced session %s history with %d messages", session_id, len(messages))
                return True
            except Exception as e:
                logger.error("Error replacing session history: %s", e)
                db.rollback()
                return False

    def compact_history(self, session_id: str, archived: list, summary_message: ChatMessage,
                        *, summary_id: str, event_message: Optional[ChatMessage] = None,
                        before: Optional[ChatMessage] = None) -> bool:
        """Replace ``archived`` messages with ``summary_message``; originals to archive table."""
        from .database import ChatMessageArchive as DbArchive
        session = self.get_session(session_id)
        archived_objs = {id(m) for m in archived}
        archived_ids = {str((m.metadata or {}).get("_db_id")) for m in archived
                        if (m.metadata or {}).get("_db_id")}
        if not archived_objs:
            return False
        with SessionLocal() as db:
            try:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session is None:
                    return False
                rows = []
                if archived_ids:
                    rows = (db.query(DbChatMessage)
                            .filter(DbChatMessage.session_id == session_id, DbChatMessage.id.in_(archived_ids))
                            .order_by(DbChatMessage.timestamp).all())
                now = utcnow_naive()
                for row in rows:
                    db.add(DbArchive(id=row.id, session_id=session_id, summary_id=summary_id, role=row.role,
                                     content=row.content or "", meta_data=row.meta_data,
                                     timestamp=row.timestamp, archived_at=now))
                    db.delete(row)
                first_time = rows[0].timestamp if rows else now
                before_id = str(((before.metadata or {}).get("_db_id")) or "") if before is not None else ""
                before_row = (db.query(DbChatMessage.timestamp)
                              .filter(DbChatMessage.session_id == session_id, DbChatMessage.id == before_id)
                              .first()) if before_id else None
                if before_row and before_row[0] and before_row[0] < first_time:
                    first_time = before_row[0] - timedelta(microseconds=2)
                msg_id = str(uuid.uuid4())
                if summary_message.metadata is None:
                    summary_message.metadata = {}
                summary_message.metadata.setdefault("timestamp", _message_timestamp_iso(first_time))
                db.add(DbChatMessage(
                    id=msg_id, session_id=session_id, role=summary_message.role,
                    content=persistable_message_content(summary_message.content, summary_message.metadata),
                    meta_data=json.dumps(summary_message.metadata), timestamp=first_time,
                ))
                new_history = []
                inserted = False
                for m in session.history:
                    if id(m) in archived_objs or str((m.metadata or {}).get("_db_id")) in archived_ids:
                        if not inserted:
                            new_history.append(summary_message)
                            inserted = True
                        continue
                    new_history.append(m)
                if not inserted:
                    new_history.insert(0, summary_message)
                if before is not None and any(m is before for m in new_history):
                    at = next(i for i, m in enumerate(new_history) if m is before)
                    own = next(i for i, m in enumerate(new_history) if m is summary_message)
                    if own > at:
                        new_history.insert(at, new_history.pop(own))
                event_id = None
                if event_message is not None:
                    at = marker_insert_index(new_history)
                    event_time = now
                    if at < len(new_history):
                        nxt_id = str((new_history[at].metadata or {}).get("_db_id") or "")
                        nxt = (db.query(DbChatMessage.timestamp)
                               .filter(DbChatMessage.session_id == session_id, DbChatMessage.id == nxt_id)
                               .first()) if nxt_id else None
                        if nxt and nxt[0]:
                            event_time = nxt[0] - timedelta(microseconds=1)
                    if event_message.metadata is None:
                        event_message.metadata = {}
                    event_message.metadata.setdefault("timestamp", _message_timestamp_iso(event_time))
                    event_id = str(uuid.uuid4())
                    db.add(DbChatMessage(
                        id=event_id, session_id=session_id, role=event_message.role,
                        content=persistable_message_content(event_message.content, event_message.metadata),
                        meta_data=json.dumps(event_message.metadata), timestamp=event_time,
                    ))
                    new_history.insert(at, event_message)
                db_session.message_count = len(new_history)
                db_session.updated_at = datetime.now(timezone.utc)
                db.commit()
                summary_message.metadata["_db_id"] = msg_id
                if event_id:
                    event_message.metadata["_db_id"] = event_id
                session.history = new_history
                session._history = session.history
                session.message_count = len(new_history)
                logger.info("Compacted session %s: %d messages archived", session_id, len(archived_objs))
                return True
            except Exception as e:
                logger.error("Error compacting session history: %s", e)
                db.rollback()
                return False

    def update_message_content(self, session_id: str, db_id: str, content: str, metadata_update: Optional[dict] = None) -> bool:
        """Rewrite one message (edited summary) in DB and memory."""
        session = self.get_session(session_id)
        with SessionLocal() as db:
            try:
                row = db.query(DbChatMessage).filter(DbChatMessage.session_id == session_id,
                                                     DbChatMessage.id == db_id).first()
                if row is None:
                    return False
                meta = json.loads(row.meta_data) if row.meta_data else {}
                meta.update(metadata_update or {})
                row.content = content
                row.meta_data = json.dumps(meta)
                db.commit()
                for m in session.history:
                    if (m.metadata or {}).get("_db_id") == db_id:
                        m.content = content
                        m.metadata.update(metadata_update or {})
                return True
            except Exception as e:
                logger.error("Error updating message: %s", e)
                db.rollback()
                return False


    def get_session(self, session_id: str) -> Session:
        """Session by ID, hydrating DB history when cache short."""
        if session_id not in self.sessions:
            self._load_session_from_db(session_id)

        self.sync_session_metadata(session_id)

        cached = self.sessions[session_id]
        cached_count = len(cached.history or [])
        stored_count = int(getattr(cached, "message_count", 0) or 0)
        if cached_count < stored_count:
            self._load_session_from_db(session_id)

        self._touch_session(session_id)

        return self.sessions[session_id]

    def sync_session_metadata(self, session_id: str) -> bool:
        """Refresh non-message fields from DB; ``message_count`` from real rows."""
        session = self.sessions.get(session_id)
        if session is None:
            return False
        with SessionLocal() as db:
            try:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session is None:
                    return False
                headers = db_session.headers
                if isinstance(headers, str):
                    try:
                        headers = json.loads(headers)
                    except json.JSONDecodeError:
                        headers = {}
                session.name = db_session.name
                session.endpoint_url = db_session.endpoint_url or ""
                session.endpoint_id = getattr(db_session, "endpoint_id", None) or None
                session.model = db_session.model or ""
                session.headers = headers or {}
                session.archived = db_session.archived
                session.owner = getattr(db_session, "owner", None)
                session.is_important = getattr(db_session, "is_important", False) or False
                session.cwd = getattr(db_session, "cwd", None) or None
                session.message_count = (
                    db.query(DbChatMessage)
                    .filter(DbChatMessage.session_id == session_id)
                    .count()
                )
                return True
            except Exception as e:
                logger.error(f"Error syncing session metadata {session_id}: {e}")
                return False

    def _load_session_from_db(self, session_id: str):
        """Hydrate one session with messages from DB."""
        with SessionLocal() as db:
            try:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session is None:
                    raise KeyError(f"Session {session_id} not found")

                session = self._db_to_session(db_session, db)
                if session:
                    self.sessions[session_id] = session
                else:
                    meta = self._db_to_session_meta(db_session)
                    if meta is None:
                        raise KeyError(f"Session {session_id} could not be loaded")
                    self.sessions[session_id] = meta

            except KeyError:
                raise
            except Exception as e:
                logger.error(f"Error loading session {session_id}: {e}")
                raise

    def _remember_history(self, session_id: str) -> None:
        """Chats with loaded history, least recently used first; past SESSION_HISTORY_CACHE_MAX chats or
        SESSION_HISTORY_CACHE_MESSAGES messages the oldest idle ones drop their history (metadata stays;
        get_session reloads it)."""
        import threading as _threading
        from collections import OrderedDict
        lru = self.__dict__.get("_lru")
        if lru is None:
            lru = self.__dict__["_lru"] = OrderedDict()
        import time as _time
        lru[session_id] = _time.monotonic()
        lru.move_to_end(session_id)
        lock = self.__dict__.setdefault("_lru_lock", _threading.Lock())
        if not lock.acquire(blocking=False):
            return
        try:
            self._trim_history(lru, session_id)
        finally:
            lock.release()

    def _trim_history(self, lru, session_id: str) -> None:
        import time as _time
        from src.constants import (SESSION_HISTORY_CACHE_MAX, SESSION_HISTORY_CACHE_MESSAGES,
                                   SESSION_HISTORY_IDLE_SECONDS)
        now = _time.monotonic()
        total = sum(len(getattr(self.sessions.get(k), "history", None) or []) for k in lru)
        for sid, seen in list(lru.items()):
            if len(lru) <= SESSION_HISTORY_CACHE_MAX and total <= SESSION_HISTORY_CACHE_MESSAGES:
                break
            if now - seen < SESSION_HISTORY_IDLE_SECONDS:
                break
            if sid == session_id or self._busy(sid):
                continue
            sess = self.sessions.get(sid)
            n = len(getattr(sess, "history", None) or [])
            if sess is not None and n:
                sess.history = []
            total -= n
            del lru[sid]

    @staticmethod
    def _busy(session_id: str) -> bool:
        """A run is live in the chat (hook ``chat.run_active``); unknown = busy (kept)."""
        from core import hooks
        fns = hooks.callbacks("chat.run_active")
        if not fns:
            return True
        try:
            return any(bool(fn(session_id)) for fn in fns)
        except Exception:
            return True

    def _touch_session(self, session_id: str):
        import time as _time
        from src.constants import SESSION_TOUCH_SECONDS
        now = _time.monotonic()
        touched = self.__dict__.setdefault("_touched", {})
        self._remember_history(session_id)
        if now - touched.get(session_id, -1e9) < SESSION_TOUCH_SECONDS:
            return
        touched[session_id] = now
        with SessionLocal() as db:
            try:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session:
                    db_session.last_accessed = datetime.now(timezone.utc)
                    db.commit()
            except Exception as e:
                logger.error(f"Error updating last_accessed: {e}")
                db.rollback()

    def create_session(
        self,
        session_id: str,
        name: str,
        endpoint_url: str,
        model: str,
        owner: str = None,
        cwd: str = None,
        headers: Optional[Dict[str, str]] = None,
        endpoint_id: Optional[str] = None,
        incognito: bool = False,
    ) -> Session:
        """Create session and persist."""
        if incognito:
            private_chats.begin(session_id, temp=True)
        session_headers = dict(headers or {})
        endpoint_id = (endpoint_id or "").strip() or None
        with SessionLocal() as db:
            try:
                db_session = DbSession(
                    id=session_id,
                    name=name,
                    endpoint_url=endpoint_url,
                    model=model,
                    headers=session_headers,
                    owner=owner,
                    cwd=cwd or None,
                    endpoint_id=endpoint_id,
                    incognito=True if incognito else None,
                    incognito_temp=True if incognito else None,
                    created_at=datetime.now(timezone.utc),
                    updated_at=datetime.now(timezone.utc)
                )
                db.add(db_session)
                db.commit()

                session = Session(
                    id=session_id,
                    name=name,
                    endpoint_url=endpoint_url,
                    model=model,
                    headers=session_headers,
                    owner=owner,
                    cwd=cwd or None,
                    endpoint_id=endpoint_id,
                )

                self.sessions[session_id] = session
                return session

            except Exception as e:
                db.rollback()
                logger.error(f"Error creating session: {e}")
                raise

    def delete_session(self, session_id: str) -> bool:
        """Delete session and its messages. Images stay. ``session.ending`` (may write on its own connections)
        runs before the delete's transaction opens; ``session.deleting`` writes on ``db`` only."""
        hooks.run("session.ending", session_id)
        with SessionLocal() as db:
            try:
                after_commit = [fn for fn in hooks.run("session.deleting", session_id, db) if callable(fn)]

                db.query(DbDocument).filter(DbDocument.session_id == session_id).update(
                    {DbDocument.session_id: None}, synchronize_session=False
                )

                db.query(DbChatMessage).filter(DbChatMessage.session_id == session_id).delete()
                from .database import ChatMessageArchive as _DbArchive, ChatSummary as _DbSummary
                db.query(_DbArchive).filter(_DbArchive.session_id == session_id).delete()
                db.query(_DbSummary).filter(_DbSummary.session_id == session_id).delete()

                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session:
                    db.delete(db_session)

                removed_in_memory = self.sessions.pop(session_id, None) is not None

                if db_session or removed_in_memory:
                    db.commit()
                    logger.info(f"Deleted session {session_id}")
                    for fn in after_commit:
                        try:
                            fn()
                        except Exception as e:
                            logger.warning(f"Cleanup after deleting session {session_id} failed: {e}")
                    hooks.run("session.deleted", session_id)
                    return True
                return False

            except Exception as e:
                logger.error(f"Error deleting session: {e}")
                db.rollback()
                return False


    def update_session_name(self, session_id: str, name: str):
        if session_id not in self.sessions:
            return

        with SessionLocal() as db:
            try:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session:
                    db_session.name = name
                    db_session.updated_at = datetime.now(timezone.utc)
                    db.commit()
                    self.sessions[session_id].name = name
            except Exception as e:
                db.rollback()
                logger.error(f"Error updating session name: {e}")
                raise

    def mark_important(self, session_id: str, important: bool = True):
        with SessionLocal() as db:
            try:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session:
                    db_session.is_important = important
                    db_session.updated_at = datetime.now(timezone.utc)
                    db.commit()

                    if session_id in self.sessions:
                        self.sessions[session_id].is_important = important
                else:
                    raise KeyError(f"Session {session_id} not found")
            except Exception as e:
                db.rollback()
                logger.error(f"Error marking session important: {e}")
                raise


    def get_sessions_for_user(self, username: Optional[str] = None) -> Dict[str, Session]:
        """Sessions for a user (all if None)."""
        if username is None:
            return self.sessions
        return {
            sid: s for sid, s in self.sessions.items()
            if s.owner == username
        }

    def save_sessions(self):
        """No-op (DB-backed)."""

    def ensure_automation_session(self, session_id: str, name: str, endpoint_url: str, model: str, owner: str = None, automation: object = None) -> Session:
        """Automation session: cached or created; never overwrites cache."""
        if session_id in self.sessions:
            return self.sessions[session_id]
        try:
            self._load_session_from_db(session_id)
            if automation is not None:
                automation.session_id = session_id
            return self.sessions[session_id]
        except Exception:
            pass

        session = self.create_session(session_id, name, endpoint_url, model, owner=owner)
        if automation is not None:
            automation.session_id = session_id
        return session
