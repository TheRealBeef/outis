import json
import os
import logging
import sqlite3
import threading
import weakref
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import unquote, urlparse
from sqlalchemy import DDL, event, create_engine, Column, String, Text, Boolean, DateTime, Integer, BigInteger, Float, ForeignKey, JSON, Index, UniqueConstraint, func, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.pool import StaticPool
from sqlalchemy.types import TypeDecorator
from sqlalchemy.ext.declarative import declarative_base, declared_attr
from sqlalchemy.orm import relationship, sessionmaker, backref, deferred

from core import hooks
from core.runtime_paths import get_app_root
from core.platform_compat import safe_chmod, IS_WINDOWS

logger = logging.getLogger(__name__)

Base = declarative_base()


def utcnow_naive() -> datetime:
    """Naive UTC for existing DateTime columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def utc_iso(value: Optional[datetime], *, z: bool = False, timespec: str = "auto") -> Optional[str]:
    """ISO in UTC (browsers read naive as local). Naive = UTC; aware converted, never re-labelled.
    ``z``: "Z" suffix instead of "+00:00" (never both)."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    out = value.astimezone(timezone.utc).isoformat(timespec=timespec)
    return out[:-6] + "Z" if z else out


def naive_utc(value: Optional[datetime]) -> Optional[datetime]:
    """Naive UTC for DateTime columns: aware converted, naive kept."""
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def like_escape(value: str) -> str:
    """LIKE literal: ``\\``, ``%``, ``_`` escaped (pair with ``escape="\\"``)."""
    return str(value).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def contains(column, value: str, *, ci: bool = True):
    """``column`` holds ``value`` literally (wildcards escaped); case-insensitive by default."""
    pattern = "%" + like_escape(value) + "%"
    return column.ilike(pattern, escape="\\") if ci else column.like(pattern, escape="\\")


def contains_words(value: str, *columns):
    """Every word of ``value`` is in at least one of ``columns`` (any order; wildcards literal). No words = true."""
    from sqlalchemy import and_, or_, true
    return and_(true(), *(or_(*(contains(c, word) for c in columns)) for word in str(value or "").split()))


def endswith(column, value: str, *, ci: bool = True):
    pattern = "%" + like_escape(value)
    return column.ilike(pattern, escape="\\") if ci else column.like(pattern, escape="\\")


def startswith(column, value: str, *, ci: bool = True):
    pattern = like_escape(value) + "%"
    return column.ilike(pattern, escape="\\") if ci else column.like(pattern, escape="\\")


def in_chunks(ids, size: Optional[int] = None):
    """``ids`` as lists of at most ``size`` (SQL_IN_CHUNK) for ``IN (...)`` filters."""
    from src.constants import SQL_IN_CHUNK
    step = int(size or SQL_IN_CHUNK)
    seq = list(ids)
    for start in range(0, len(seq), step):
        yield seq[start:start + step]


def query_in(fetch, ids, *, size: Optional[int] = None) -> list:
    """``fetch(chunk)`` per chunk of ``ids`` (an ``IN (...)`` query), results concatenated."""
    out: list = []
    for part in in_chunks(ids, size):
        out.extend(fetch(part))
    return out


def row_snapshot(row, skip=()) -> dict:
    """Column values of ORM ``row`` as JSON-ready dict (datetimes as ISO text)."""
    out = {}
    for col in row.__table__.columns:
        if col.key in skip:
            continue
        value = getattr(row, col.key, None)
        if value and isinstance(col.type, EncryptedText):
            from core.secret_storage import encrypt
            value = encrypt(value)
        out[col.key] = value.isoformat() if isinstance(value, datetime) else value
    return out


def row_from_snapshot(model, data: dict):
    """``model`` instance from :func:`row_snapshot` data; unknown keys dropped, bad dates = None."""
    kwargs = {}
    for col in model.__table__.columns:
        if col.key not in data:
            continue
        value = data[col.key]
        if value is not None and isinstance(col.type, DateTime) and isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                value = None
        if value and isinstance(col.type, EncryptedText):
            from core.secret_storage import decrypt
            value = decrypt(value)
        kwargs[col.key] = value
    return model(**kwargs)


class TimestampMixin:
    """created_at / updated_at columns."""
    @declared_attr
    def created_at(cls):
        return Column(DateTime, default=utcnow_naive, nullable=False)
    
    @declared_attr
    def updated_at(cls):
        return Column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)

from src.constants import DATA_DIR, APP_DB, USER_PREFS_FILE, SETTINGS_FILE, SQLITE_JOURNAL_SIZE_LIMIT
Path(DATA_DIR).mkdir(parents=True, exist_ok=True)


def _default_database_url() -> str:
    return f"sqlite:///{APP_DB}"


def _normalize_sqlite_url(url: str) -> str:
    """Resolve relative plain SQLite paths; URI filenames untouched."""
    try:
        parsed = make_url(url)
    except Exception:
        return url

    if parsed.get_backend_name() != "sqlite":
        return url

    db_path = parsed.database
    if (
        not db_path
        or db_path == ":memory:"
        or str(db_path).lower().startswith("file:")
        or os.path.isabs(str(db_path))
    ):
        return url

    absolute_path = (Path(get_app_root()) / str(db_path)).resolve().as_posix()
    return parsed.set(database=absolute_path).render_as_string(
        hide_password=False
    )


DATABASE_URL = _normalize_sqlite_url(os.getenv("DATABASE_URL", _default_database_url()))

def _is_plain_sqlite_memory_url(url: str) -> bool:
    """True for ``sqlite://`` / ``sqlite:///:memory:``."""
    try:
        parsed = make_url(url)
    except Exception:
        return False
    return parsed.get_backend_name() == "sqlite" and parsed.database in (None, "", ":memory:")


def _engine_kwargs(url: str) -> dict:
    kwargs = {
        "connect_args": {"check_same_thread": False, "timeout": 30} if "sqlite" in url else {}
    }
    if _is_plain_sqlite_memory_url(url):
        kwargs["poolclass"] = StaticPool
    return kwargs


engine = create_engine(DATABASE_URL, **_engine_kwargs(DATABASE_URL))


_SQLITE_EXTRA_FILES = ("-journal", "-wal", "-shm")


def _sqlite_db_path(url) -> Optional[str]:
    """Filesystem path for a file-backed SQLite URL."""
    if url.get_backend_name() != "sqlite":
        return None

    db_path = url.database
    if not db_path or db_path == ":memory:":
        return None

    db_path = str(db_path)
    query = {
        str(key).lower(): str(value).strip().lower()
        for key, value in dict(getattr(url, "query", {}) or {}).items()
    }
    uri_enabled = query.get("uri") in {"1", "true", "yes", "on"}
    is_file_uri = db_path.lower().startswith("file:")

    if not uri_enabled or not is_file_uri:
        return db_path

    if (
        db_path.lower().startswith("file::memory:")
        or query.get("mode") == "memory"
    ):
        return None

    parsed = urlparse(db_path)
    fs_path = parsed.path or ""
    if not fs_path or fs_path == ":memory:":
        return None

    authority = parsed.netloc
    if authority and authority.lower() != "localhost":
        fs_path = f"//{authority}{fs_path}"

    return unquote(fs_path)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


_TABLES_READY: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()
_TABLES_READY_LOCK = threading.Lock()


def ensure_tables(bind, *tables) -> None:
    """Create ``tables`` (Table / model) once per engine. Keyed on the Engine object, never ``id()``. A Session
    runs the DDL on its own connection (a second connection would wait on the session's own SQLite write
    lock for the whole busy timeout)."""
    ddl = bind
    if hasattr(bind, "get_bind") and hasattr(bind, "connection"):
        ddl, bind = bind.connection(), bind.get_bind()
    engine_ = getattr(bind, "engine", bind)
    names = [getattr(t, "__table__", t) for t in tables]
    try:
        done = _TABLES_READY.setdefault(engine_, set())
    except TypeError:
        done = set()
    if all(t.name in done for t in names):
        return
    with _TABLES_READY_LOCK:
        todo = [t for t in names if t.name not in done]
        if todo:
            todo[0].metadata.create_all(bind=ddl if ddl is not bind else engine_, tables=todo,
                                        checkfirst=True)
            done.update(t.name for t in todo)


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute(f"PRAGMA journal_size_limit={SQLITE_JOURNAL_SIZE_LIMIT}")
        cursor.close()


class EncryptedText(TypeDecorator):
    """Text column Fernet-encrypted at rest (`enc:` prefix); plaintext passes until next write."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        from core.secret_storage import encrypt
        return encrypt(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        from core.secret_storage import decrypt
        return decrypt(value)


class PublicHeaders(TypeDecorator):
    """JSON headers without credentials, both ways. Auth comes from the bound endpoint at call time
    (``core.models.Session.headers``), never from this column."""
    impl = JSON
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        from core.secret_storage import public_headers
        return public_headers(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        from core.secret_storage import public_headers
        return public_headers(value)


class Session(TimestampMixin, Base):
    """Chat session: configuration and metadata."""
    __tablename__ = "sessions"
    
    id = Column(String, primary_key=True, index=True)
    
    name = Column(String, nullable=False)
    endpoint_url = Column(String, nullable=False)
    model = Column(String, nullable=False)
    owner = Column(String, nullable=True, index=True)
    
    archived = Column(Boolean, default=False)
    trashed_at = Column(DateTime, nullable=True, default=None)
    trashed_from_archive = Column(Boolean, nullable=True, default=None)
    archived_at = Column(DateTime, nullable=True, default=None)
    harvested_at = Column(DateTime, nullable=True, default=None)
    harvest_hash = Column(String, nullable=True, default=None)
    tags = Column(Text, nullable=True, default=None)
    memory_extraction_enabled = Column(Boolean, default=True)
    memory_injection_enabled = Column(Boolean, default=True)
    skill_injection_enabled = Column(Boolean, default=True)
    thinking_mode = Column(String, nullable=True, default="")
    temperature_override = Column(Float, nullable=True, default=None)

    folder = Column(String, nullable=True, default=None)
    cwd = Column(String, nullable=True, default=None)
    ref_pins = Column(Text, nullable=True, default=None)
    wizard = Column(Text, nullable=True, default=None)
    branch_of = Column(Text, nullable=True, default=None)
    last_prompt = Column(Text, nullable=True, default=None)
    # outside-content taint {at, sources}; never branched
    outside_content = Column(Text, nullable=True, default=None)
    tool_grants = Column(Text, nullable=True, default=None)
    plan_state = Column(String, nullable=True, default=None)
    extracted_count = Column(Integer, nullable=True, default=None)
    # Bound ModelEndpoint id; URL can't tell accounts apart.
    endpoint_id = Column(String, nullable=True, index=True)
    
    # JSON headers;  never credentials (PublicHeaders)
    headers = Column(PublicHeaders, default=dict)
    
    last_accessed = Column(DateTime, default=func.now(), onupdate=func.now())
    last_message_at = Column(DateTime, nullable=True, default=None)
    
    
    __table_args__ = (
        Index('ix_sessions_active', 'archived', 'last_accessed'),
        Index('ix_sessions_search', 'name', 'archived'),
    )
    
    is_important = Column(Boolean, default=False)
    message_count = Column(Integer, default=0)
    total_input_tokens = Column(Integer, default=0)
    total_output_tokens = Column(Integer, default=0)
    total_cost_usd = Column(Float, default=0.0)
    mode = Column(String, nullable=True)

    messages = relationship("ChatMessage", back_populates="session", cascade="all, delete-orphan")
    
    @property
    def is_active(self):
        return not self.archived
    
    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'model': self.model,
            'endpoint_url': self.endpoint_url,
            'archived': self.archived,
            'memory_extraction_enabled': self.memory_extraction_enabled is not False,
            'memory_injection_enabled': self.memory_injection_enabled is not False,
            'skill_injection_enabled': self.skill_injection_enabled is not False,
            'thinking_mode': self.thinking_mode or '',
            'temperature_override': self.temperature_override,
            'created_at': utc_iso(self.created_at, z=True),
            'updated_at': utc_iso(self.updated_at, z=True),
            'last_accessed': utc_iso(self.last_accessed, z=True),
            'last_message_at': utc_iso(self.last_message_at, z=True),
            'message_count': self.message_count,
            'is_important': self.is_important,
            'folder': self.folder,
            'total_input_tokens': self.total_input_tokens or 0,
            'total_output_tokens': self.total_output_tokens or 0,
            'total_cost_usd': self.total_cost_usd or 0.0,
        }

class ChatMessage(Base):
    """Chat message in a session."""
    __tablename__ = "chat_messages"
    
    id = Column(String, primary_key=True, index=True)
    
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    
    role = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    meta_data = Column("metadata", Text, nullable=True)

    timestamp = Column(DateTime, default=utcnow_naive)
    
    session = relationship("Session", back_populates="messages")
    
    __table_args__ = (
        Index('ix_messages_session_time', 'session_id', 'timestamp'),
    )

class ChatSummary(Base):
    """One summary per compaction or /recap."""
    __tablename__ = "chat_summaries"

    id = Column(String, primary_key=True, index=True)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = Column(String, nullable=True, index=True)
    mode = Column(String, nullable=False, default="auto")
    status = Column(String, nullable=False, default="active")
    content = Column(Text, nullable=False, default="")
    focus = Column(Text, nullable=True)
    edited = Column(Boolean, default=False)
    summarized_count = Column(Integer, default=0)
    message_id = Column(String, nullable=True)
    covers_until = Column(DateTime, nullable=True)
    taint = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow_naive)
    updated_at = Column(DateTime, default=utcnow_naive)


class ChatMessageArchive(Base):
    """chat_messages rows replaced by a summary; never sent as history."""
    __tablename__ = "chat_message_archive"

    id = Column(String, primary_key=True)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    summary_id = Column(String, nullable=True, index=True)
    role = Column(String, nullable=False)
    content = Column(Text, nullable=False, default="")
    meta_data = Column("metadata", Text, nullable=True)
    timestamp = Column(DateTime, nullable=True)
    archived_at = Column(DateTime, default=utcnow_naive)

    __table_args__ = (
        Index('ix_message_archive_session_time', 'session_id', 'timestamp'),
    )


class BackgroundToolJob(Base):
    """Durable origin and once-only chat delivery for background tool work."""
    __tablename__ = "background_tool_jobs"
    id = Column(String, primary_key=True)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = Column(String, nullable=False, index=True)
    tool = Column(String, nullable=False)
    query = Column(Text, nullable=False)
    rounds = Column(Integer, nullable=True)
    status = Column(String, nullable=False, default="running", index=True)
    payload = Column(Text, nullable=True)
    summary = Column(Text, nullable=True)
    message_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=utcnow_naive)


class ChatPlan(TimestampMixin, Base):
    """Plan or checklist kept with its chat."""
    __tablename__ = "chat_plans"
    id = Column(String, primary_key=True)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=True, index=True)
    owner = Column(String, nullable=True, index=True)
    kind = Column(String, nullable=False, default="plan")
    status = Column(String, nullable=False, default="proposed", index=True)
    title = Column(Text, nullable=False, default="")
    goal = Column(Text, nullable=True)
    steps = Column(Text, nullable=False, default="[]")
    risks = Column(Text, nullable=True)
    notebook_job = Column(Text, nullable=True)
    wiki_path = Column(Text, nullable=True)
    note_id = Column(String, nullable=True)
    version = Column(Integer, nullable=False, default=0, server_default="0")
    edited_by = Column(String, nullable=True)
    agent_seen = Column(Integer, nullable=False, default=0, server_default="0")
    untrusted = Column(Boolean, nullable=False, default=False, server_default="0")
    pending_change = Column(Text, nullable=True)
    change_undo = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    log = Column(Text, nullable=True)
    user_seen = Column(Text, nullable=True)
    verify = Column(Text, nullable=True)
    acceptance = Column(Text, nullable=True)
    persona = Column(Text, nullable=True)


class ChatEvidence(Base):
    """What a tool call in a chat observed; acceptance ticks cite these ids."""
    __tablename__ = "chat_evidence"
    id = Column(String, primary_key=True)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = Column(String, nullable=True, index=True)
    kind = Column(String, nullable=False)
    tool = Column(String, nullable=False, default="")
    subject = Column(String, nullable=False, default="")
    file_hash = Column(String, nullable=True)
    times = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    summary = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)


class ChatAutonomy(Base):
    """One row per chat that ever used wakeups or helpers."""
    __tablename__ = "chat_autonomy"
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)
    owner = Column(String, nullable=True, index=True)
    plan_auto = Column(Boolean, nullable=False, default=True, server_default="1")
    paused = Column(Boolean, nullable=False, default=False, server_default="0")
    day = Column(String, nullable=True)
    wakeups_today = Column(Integer, nullable=False, default=0, server_default="0")
    helpers_today = Column(Integer, nullable=False, default=0, server_default="0")
    idle_in_row = Column(Integer, nullable=False, default=0, server_default="0")
    failed_in_row = Column(Integer, nullable=False, default=0, server_default="0")
    next_helper_no = Column(Integer, nullable=False, default=1, server_default="1")
    last_progress = Column(Text, nullable=True)
    warning = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)


class ChatWakeup(Base):
    """A pending (or past) continuation of a chat the agent asked for."""
    __tablename__ = "chat_wakeups"
    id = Column(String, primary_key=True)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = Column(String, nullable=True, index=True)
    kind = Column(String, nullable=False)
    arg = Column(Text, nullable=True)
    due_at = Column(DateTime, nullable=True, index=True)
    note = Column(Text, nullable=False, default="")
    origin = Column(String, nullable=False, default="agent")
    status = Column(String, nullable=False, default="pending", index=True)
    authority_json = Column(Text, nullable=True)
    request_json = Column(Text, nullable=True)
    baseline = Column(Text, nullable=True)
    turn_id = Column(String, nullable=True)
    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)
    fired_at = Column(DateTime, nullable=True)
    loop_k = Column(Integer, nullable=True)
    loop_n = Column(Integer, nullable=True)


class ChatHelper(Base):
    """A background helper (sub-agent) of a chat."""
    __tablename__ = "chat_helpers"
    id = Column(String, primary_key=True)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = Column(String, nullable=True, index=True)
    number = Column(Integer, nullable=False)
    name = Column(String, nullable=False, default="")
    task = Column(Text, nullable=False, default="")
    tools = Column(Text, nullable=True)
    model_choice = Column(String, nullable=False, default="default")
    model = Column(String, nullable=True)
    host = Column(String, nullable=True)
    plan_id = Column(String, nullable=True)
    plan_step = Column(Integer, nullable=True)
    status = Column(String, nullable=False, default="queued", index=True)
    sync = Column(Boolean, nullable=False, default=False, server_default="0")
    rounds = Column(Integer, nullable=False, default=0, server_default="0")
    max_rounds = Column(Integer, nullable=False, default=30)
    steps = Column(Text, nullable=True)
    calls = Column(Text, nullable=True)
    summary = Column(Text, nullable=True)
    result = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    stopped = Column(Text, nullable=True)
    approval_id = Column(String, nullable=True)
    approval = Column(Text, nullable=True)
    delivered = Column(Boolean, nullable=False, default=False, server_default="0")
    stop_requested = Column(Boolean, nullable=False, default=False, server_default="0")
    outside_content = Column(Boolean, nullable=False, default=False, server_default="0")
    mode = Column(String, nullable=True)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)


class ChatAutonomyLog(Base):
    """Audit trail of wakeups, loops and helpers (Running panel, Lookout)."""
    __tablename__ = "chat_autonomy_log"
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = Column(String, nullable=True, index=True)
    at = Column(DateTime, default=utcnow_naive, nullable=False, index=True)
    event = Column(String, nullable=False)
    ref = Column(String, nullable=True)
    by = Column(String, nullable=True)
    detail = Column(Text, nullable=True)


class ChatGoal(Base):
    """Chat goal (src/agent/goals.py); one active per chat."""
    __tablename__ = "chat_goals"
    id = Column(String, primary_key=True)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = Column(String, nullable=True, index=True)
    text = Column(Text, nullable=False, default="")
    status = Column(String, nullable=False, default="active", index=True)
    turns = Column(Integer, nullable=False, default=0, server_default="0")
    idle_turns = Column(Integer, nullable=False, default=0, server_default="0")
    moved = Column(Boolean, nullable=False, default=False, server_default="0")
    progress = Column(Text, nullable=True)
    claim = Column(Text, nullable=True)
    checked = Column(Text, nullable=True)
    wait = Column(Text, nullable=True)
    reason = Column(Text, nullable=True)
    started_at = Column(DateTime, default=utcnow_naive, nullable=False)
    ended_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)


class ChatQueueItem(Base):
    """Queued chat turn (src/agent/queue.py); one runs at a time."""
    __tablename__ = "chat_queue_items"
    id = Column(String, primary_key=True)
    owner = Column(String, nullable=True, index=True)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String, nullable=False, default="followup")
    message = Column(Text, nullable=False, default="")
    request_json = Column(Text, nullable=True)
    authority_json = Column(Text, nullable=True)
    start_kind = Column(String, nullable=False, default="free")
    start_session_id = Column(String, nullable=True)
    start_at = Column(DateTime, nullable=True)
    position = Column(Integer, nullable=False, default=0)
    status = Column(String, nullable=False, default="queued", index=True)
    reason = Column(Text, nullable=True)
    result = Column(Text, nullable=True)
    digested = Column(Boolean, nullable=False, default=False, server_default="0")
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)


class ChatQueueState(Base):
    """per-owner queue switches and last digest."""
    __tablename__ = "chat_queue_state"
    owner = Column(String, primary_key=True)
    paused = Column(Boolean, nullable=False, default=False, server_default="0")
    paused_reason = Column(Text, nullable=True)
    hold_clock = Column(String, nullable=True)
    hold_until = Column(DateTime, nullable=True)
    digest_clock = Column(String, nullable=True)
    digest_day = Column(String, nullable=True)
    tz = Column(String, nullable=True)
    last_digest = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)


class Document(TimestampMixin, Base):
    """Living document the AI creates and edits in place."""
    __tablename__ = "documents"

    id              = Column(String, primary_key=True, index=True)
    session_id      = Column(String, ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    title           = Column(String, nullable=False, default="Untitled")
    language        = Column(String, nullable=True)
    current_content = Column(Text, nullable=False, default="")
    version_count   = Column(Integer, default=1)
    is_active       = Column(Boolean, default=True)
    archived        = Column(Boolean, default=False)
    owner           = Column(String, nullable=True, index=True)
    tidy_verdict    = Column(String, nullable=True)
    search_text     = Column(Text, nullable=True)
    tags            = Column(Text, nullable=True, default=None)
    folder_id       = Column(String, ForeignKey("document_folders.id", ondelete="SET NULL"), nullable=True, index=True)
    area            = Column(String, nullable=False, default="library", server_default="library", index=True)
    research_kind   = Column(String, nullable=True)
    source_email_uid         = Column(String, nullable=True)
    source_email_folder      = Column(String, nullable=True)
    source_email_account_id  = Column(String, nullable=True)
    source_email_message_id  = Column(String, nullable=True, index=True)

    session  = relationship("Session", backref=backref("documents", cascade="save-update, merge"))
    versions = relationship("DocumentVersion", back_populates="document",
                           cascade="all, delete-orphan", order_by="DocumentVersion.version_number")


def _document_search_text(target) -> None:
    from core.document_text import visible_text
    target.search_text = visible_text(target.current_content or "")


@event.listens_for(Document, "before_insert")
def _document_search_text_on_insert(mapper, connection, target):
    _document_search_text(target)


@event.listens_for(Document, "before_update")
def _document_search_text_on_update(mapper, connection, target):
    if inspect(target).attrs.current_content.history.has_changes() or target.search_text is None:
        _document_search_text(target)


class DocumentVersion(Base):
    """Immutable document snapshot."""
    __tablename__ = "document_versions"

    id             = Column(String, primary_key=True, index=True)
    document_id    = Column(String, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number = Column(Integer, nullable=False)
    content        = Column(Text, nullable=False)
    summary        = Column(String, nullable=True)
    source         = Column(String, default="ai")
    created_at     = Column(DateTime, default=utcnow_naive)
    source_msg     = Column(String, nullable=True)

    document = relationship("Document", back_populates="versions")


@event.listens_for(DocumentVersion, "before_insert")
def _document_version_turn(mapper, connection, target):
    if getattr(target, "source_msg", None):
        return
    for turn_of in hooks.callbacks("document_version.turn"):
        try:
            target.source_msg = turn_of(connection)
        except Exception:
            pass


class TrustMark(Base):
    """One Trust window decision (history + Undo)."""
    __tablename__ = "trust_marks"

    id        = Column(String, primary_key=True)
    owner     = Column(String, nullable=True, index=True)
    store     = Column(String, nullable=False, index=True)
    item_id   = Column(String, nullable=False, index=True)
    title     = Column(String, nullable=True)
    action    = Column(String, nullable=False, default="trusted")
    fp        = Column(String, nullable=True)
    ref       = Column(String, nullable=True)
    prev      = Column(Text, nullable=True)
    at        = Column(DateTime, nullable=False, default=utcnow_naive)
    undone_at = Column(DateTime, nullable=True)


class DocumentComment(Base):
    """Document comment or reply; root carries anchor."""
    __tablename__ = "document_comments"

    id          = Column(String, primary_key=True, index=True)
    document_id = Column(String, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_id   = Column(String, nullable=True, index=True)
    author      = Column(String, nullable=True)
    author_kind = Column(String, nullable=False, default="user")
    body        = Column(Text, nullable=False, default="")
    quote       = Column(Text, nullable=True)
    prefix      = Column(String, nullable=True)
    suffix      = Column(String, nullable=True)
    anchor_offset = Column(Integer, nullable=True)
    status      = Column(String, nullable=False, default="open")
    share_link_id = Column(String, nullable=True)
    created_at  = Column(DateTime, default=utcnow_naive)
    updated_at  = Column(DateTime, default=utcnow_naive, onupdate=utcnow_naive)


class DocumentShareLink(Base):
    """Revocable read-only share link; only token SHA-256 stored."""
    __tablename__ = "document_share_links"

    id          = Column(String, primary_key=True, index=True)
    document_id = Column(String, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash  = Column(String, nullable=False, unique=True, index=True)
    mode        = Column(String, nullable=False, default="view")
    created_by  = Column(String, nullable=True)
    created_at  = Column(DateTime, default=utcnow_naive)
    expires_at  = Column(DateTime, nullable=True)
    revoked_at  = Column(DateTime, nullable=True)
    last_used_at = Column(DateTime, nullable=True)


class GalleryAlbum(TimestampMixin, Base):
    """Photo album / folder."""
    __tablename__ = "gallery_albums"

    id          = Column(String, primary_key=True, index=True)
    name        = Column(String, nullable=False)
    description = Column(Text, default="")
    cover_id    = Column(String, nullable=True)
    owner       = Column(String, nullable=True, index=True)
    sort        = Column(String, nullable=True)
    folder      = Column(String, nullable=True)

    images = relationship("GalleryImage", back_populates="album")


class GalleryImage(TimestampMixin, Base):
    """Photo and AI-image metadata."""
    __tablename__ = "gallery_images"

    id         = Column(String, primary_key=True, index=True)
    filename   = Column(String, nullable=False, unique=True)
    prompt     = Column(Text, nullable=False, default="")
    caption    = Column(Text, nullable=True, default="")
    model      = Column(String, nullable=True)
    size       = Column(String, nullable=True)
    quality    = Column(String, nullable=True)
    tags       = Column(String, nullable=True, default="")
    ai_tags    = Column(Text, nullable=True, default="")
    session_id = Column(String, ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    album_id   = Column(String, ForeignKey("gallery_albums.id", ondelete="SET NULL"), nullable=True, index=True)
    owner      = Column(String, nullable=True, index=True)
    is_active  = Column(Boolean, default=True)
    favorite   = Column(Boolean, default=False)

    file_hash  = Column(String(64), nullable=True, index=True)

    taken_at       = Column(DateTime, nullable=True, index=True)
    camera_make    = Column(String, nullable=True)
    camera_model   = Column(String, nullable=True)
    gps_lat        = Column(String, nullable=True)
    gps_lng        = Column(String, nullable=True)
    width          = Column(Integer, nullable=True)
    height         = Column(Integer, nullable=True)
    file_size      = Column(Integer, nullable=True)

    vault_path     = Column(String, nullable=True, index=True)
    source         = Column(String, nullable=True)
    # Caption author; NULL with caption = untrusted
    caption_source = Column(String, nullable=True)
    origin         = Column(String, nullable=True, index=True)
    animated       = Column(Boolean, nullable=True)
    album_pos      = Column(Integer, nullable=True)
    ocr_text       = Column(Text, nullable=True)
    vision_read_at = Column(DateTime, nullable=True)

    session = relationship("Session", backref=backref("gallery_images"))
    album   = relationship("GalleryAlbum", back_populates="images")

    __table_args__ = (
        Index('ix_gallery_images_tags', 'tags'),
        Index('ix_gallery_images_model', 'model'),
        Index('ix_gallery_images_active', 'is_active', 'created_at'),
        Index('ix_gallery_images_hash_source', 'file_hash', 'source', 'is_active'),
    )


class EmailAccount(TimestampMixin, Base):
    """IMAP/SMTP account; one is_default per owner. Passwords Fernet-encrypted."""
    __tablename__ = "email_accounts"

    id             = Column(String, primary_key=True, index=True)
    owner          = Column(String, nullable=True, index=True)
    name           = Column(String, nullable=False)
    is_default     = Column(Boolean, default=False, nullable=False)
    enabled        = Column(Boolean, default=True, nullable=False)

    imap_host      = Column(String, default="")
    imap_port      = Column(Integer, default=993)
    imap_user      = Column(String, default="")
    imap_password  = Column(String, default="")
    imap_starttls  = Column(Boolean, default=True)

    smtp_host      = Column(String, default="")
    smtp_port      = Column(Integer, default=465)
    smtp_security  = Column(String, default="ssl")
    smtp_user      = Column(String, default="")
    smtp_password  = Column(String, default="")

    from_address   = Column(String, default="")
    display_name   = Column(String, nullable=True)

    oauth_provider      = Column(String, nullable=True)
    oauth_access_token  = Column(String, nullable=True)
    oauth_refresh_token = Column(String, nullable=True)
    oauth_token_expiry  = Column(String, nullable=True)

    __table_args__ = (
        Index('ix_email_accounts_owner_default', 'owner', 'is_default'),
    )


class EmailAccountOwnerLock(Base):
    """Durable per-owner mutex for default-account changes."""
    __tablename__ = "email_account_owner_locks"

    owner_key = Column(String, primary_key=True)


_EMAIL_ACCOUNT_DEFAULT_INDEX = "ux_email_accounts_one_default_per_owner"
_EMAIL_ACCOUNT_DEFAULT_INDEX_DDL = {
    "sqlite": (
        f"CREATE UNIQUE INDEX IF NOT EXISTS {_EMAIL_ACCOUNT_DEFAULT_INDEX} "
        "ON email_accounts (COALESCE(owner, '')) WHERE is_default = 1"
    ),
    "postgresql": (
        f"CREATE UNIQUE INDEX IF NOT EXISTS {_EMAIL_ACCOUNT_DEFAULT_INDEX} "
        "ON email_accounts ((COALESCE(owner, ''))) WHERE is_default IS TRUE"
    ),
}


for _dialect_name, _index_ddl in _EMAIL_ACCOUNT_DEFAULT_INDEX_DDL.items():
    event.listen(
        EmailAccount.__table__,
        "after_create",
        DDL(_index_ddl).execute_if(dialect=_dialect_name),
    )


def lock_email_account_owner_mutations(db, *owners: str) -> None:
    """Lock owner scopes in sorted order (no deadlock). NULL and "" one scope."""
    from sqlalchemy.exc import IntegrityError

    owner_keys = sorted({owner or "" for owner in owners} or {""})
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
        return

    for owner_key in owner_keys:
        lock_row = db.get(
            EmailAccountOwnerLock,
            owner_key,
            with_for_update=True,
        )
        if lock_row is not None:
            continue

        inserted = False
        try:
            with db.begin_nested():
                db.add(EmailAccountOwnerLock(owner_key=owner_key))
                db.flush()
                inserted = True
        except IntegrityError:
            pass

        if not inserted:
            (
                db.query(EmailAccountOwnerLock)
                .filter(EmailAccountOwnerLock.owner_key == owner_key)
                .with_for_update()
                .one()
            )


class ModelEndpoint(TimestampMixin, Base):
    __tablename__ = "model_endpoints"

    id = Column(String, primary_key=True, index=True)
    name = Column(String, nullable=False)
    base_url = Column(String, nullable=False)
    api_key = Column(EncryptedText, nullable=True)
    is_enabled = Column(Boolean, default=True)
    hidden_models = Column(Text, nullable=True)
    cached_models = Column(Text, nullable=True)
    pinned_models = Column(Text, nullable=True)
    model_type = Column(String, nullable=True, default="llm")
    endpoint_kind = Column(String, nullable=True, default="auto")
    model_refresh_mode = Column(String, nullable=True, default="auto")
    model_refresh_interval = Column(Integer, nullable=True, default=None)
    model_refresh_timeout = Column(Integer, nullable=True, default=None)
    supports_tools = Column(Boolean, nullable=True, default=None)
    model_tool_modes = Column(Text, nullable=True)
    owner = Column(String, nullable=True, index=True)


class McpServer(TimestampMixin, Base):
    """Admin MCP tool servers."""
    __tablename__ = "mcp_servers"

    id = Column(String, primary_key=True, index=True)
    name = Column(String, nullable=False)
    transport = Column(String, nullable=False, default="stdio")
    command = Column(String, nullable=True)
    args = Column(Text, nullable=True)
    env = Column(Text, nullable=True)
    url = Column(String, nullable=True)
    is_enabled = Column(Boolean, default=True)
    oauth_config = Column(Text, nullable=True)
    disabled_tools = Column(Text, nullable=True)
    oauth_tokens = Column(EncryptedText, nullable=True)
    request_headers = Column(EncryptedText, nullable=True)


class Signature(TimestampMixin, Base):
    """Saved signature images; Fernet-encrypted at rest."""
    __tablename__ = "signatures"

    id = Column(String, primary_key=True, index=True)
    owner = Column(String, nullable=True, index=True)
    name = Column(String, nullable=False, default="Signature")
    data_png = Column(EncryptedText, nullable=False)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    svg = Column(EncryptedText, nullable=True)


class ApiToken(TimestampMixin, Base):
    """API tokens for integrations (n8n, Make, ...)."""
    __tablename__ = "api_tokens"

    id = Column(String, primary_key=True, index=True)
    owner = Column(String, nullable=True, index=True)
    name = Column(String, nullable=False)
    token_hash = Column(String, nullable=False)
    token_prefix = Column(String, nullable=False)
    scopes = Column(String, nullable=False, default="chat")
    is_active = Column(Boolean, default=True)
    last_used_at = Column(DateTime, nullable=True)


class DeviceSession(TimestampMixin, Base):
    """Native client long-lived login; only token hash stored."""
    __tablename__ = "device_sessions"

    id = Column(String, primary_key=True, index=True)
    owner = Column(String, nullable=False, index=True)
    name = Column(String, nullable=False, default="")
    platform = Column(String, nullable=False, default="")
    app_version = Column(String, nullable=False, default="")
    last_seen_at = Column(DateTime, nullable=True)
    last_ip = Column(String, nullable=True)
    token_prefix = Column(String, nullable=False, index=True)
    token_hash = Column(String, nullable=False)
    revoked_at = Column(DateTime, nullable=True)


class Webhook(TimestampMixin, Base):
    """Outgoing event webhooks."""
    __tablename__ = "webhooks"

    id = Column(String, primary_key=True, index=True)
    name = Column(String, nullable=False)
    url = Column(String, nullable=False)
    secret = Column(EncryptedText, nullable=True)
    events = Column(String, nullable=False)
    is_active = Column(Boolean, default=True)
    last_triggered_at = Column(DateTime, nullable=True)
    last_status_code = Column(Integer, nullable=True)
    last_error = Column(String, nullable=True)


class UserTool(TimestampMixin, Base):
    """User sandboxed mini-apps."""
    __tablename__ = "user_tools"

    id            = Column(String, primary_key=True, index=True)
    name          = Column(String, nullable=False)
    description   = Column(Text, nullable=True)
    icon          = Column(String, nullable=True, default="")
    html_content  = Column(Text, nullable=False)
    scope         = Column(String, nullable=False, default="global")
    session_id    = Column(String, ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True)
    owner         = Column(String, nullable=True, index=True)
    is_pinned     = Column(Boolean, default=False)
    is_active     = Column(Boolean, default=True)
    version       = Column(Integer, default=1)
    author        = Column(String, nullable=True, default="ai")

    session = relationship("Session", backref=backref("user_tools", cascade="all, delete-orphan"))

    __table_args__ = (
        Index('ix_user_tools_scope', 'scope'),
        Index('ix_user_tools_active', 'is_active'),
    )


class UserToolData(Base):
    """Key-value data for user tools."""
    __tablename__ = "user_tool_data"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    tool_id    = Column(String, ForeignKey("user_tools.id", ondelete="CASCADE"), nullable=False)
    key        = Column(String, nullable=False)
    value      = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow_naive)
    updated_at = Column(DateTime, default=utcnow_naive, onupdate=utcnow_naive)

    tool = relationship("UserTool", backref=backref("data_entries", cascade="all, delete-orphan"))

    __table_args__ = (
        Index('ix_user_tool_data_tool_key', 'tool_id', 'key', unique=True),
    )


class Automation(TimestampMixin, Base):
    """Automation: LLM or action, time or event triggered."""
    __tablename__ = "automations"

    id             = Column(String, primary_key=True, index=True)
    owner          = Column(String, nullable=True, index=True)
    name           = Column(String, nullable=False, default="Untitled automation")
    prompt         = Column(Text, nullable=True)
    request_authority_json = Column(Text, nullable=True)
    automation_type      = Column(String, default="llm")
    action         = Column(String, nullable=True)
    schedule       = Column(String, nullable=True)
    scheduled_time = Column(String, nullable=True)
    scheduled_day  = Column(Integer, nullable=True)
    scheduled_date = Column(DateTime, nullable=True)
    trigger_type   = Column(String, default="schedule")
    trigger_event  = Column(String, nullable=True)
    trigger_count  = Column(Integer, nullable=True)
    trigger_counter = Column(Integer, default=0)
    next_run       = Column(DateTime, nullable=True, index=True)
    last_run       = Column(DateTime, nullable=True)
    status         = Column(String, default="active")
    output_target  = Column(String, default="inbox")
    session_id     = Column(String, ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True)
    model          = Column(String, nullable=True)
    endpoint_url   = Column(String, nullable=True)
    run_count      = Column(Integer, default=0)

    cron_expression = Column(String, nullable=True)
    then_automation_id   = Column(String, ForeignKey("automations.id", ondelete="SET NULL"), nullable=True)
    webhook_token  = Column(EncryptedText, nullable=True)
    # no ForeignKey: table never existed
    character_id   = Column(String, nullable=True)
    max_steps      = Column(Integer, nullable=True)
    email_results  = Column(Boolean, default=True)
    notifications_enabled = Column(Boolean, default=True)
    needs_you        = Column(Boolean, default=True)
    max_retries      = Column(Integer, default=2)
    retry_delays_min = Column(String, default="5,15")
    retry_attempt    = Column(Integer, default=0)
    state_json       = Column(Text, nullable=True)
    hop_count        = Column(Integer, default=0)
    max_hops         = Column(Integer, default=10)
    tool_families    = Column(Text, nullable=True)
    use_memory       = Column(Boolean, default=False)
    trigger_payload  = Column(Text, nullable=True)
    builtin_customized = Column(Boolean, default=False)
    created_via      = Column(String, nullable=True)
    tool_names       = Column(Text, nullable=True)
    outside_tools    = Column(String, nullable=True, default="review")
    pending_trigger  = Column(Integer, default=0)
    event_filter     = Column(Text, nullable=True)
    approval_rules   = Column(Text, nullable=True)
    monitor_json     = Column(Text, nullable=True)
    monitor_state    = Column(Text, nullable=True)
    monitor_review   = Column(Text, nullable=True)
    research_spec    = Column(Text, nullable=True)
    research_watch   = Column(Text, nullable=True)
    save_to          = Column(String, nullable=True)
    last_success_at  = Column(DateTime, nullable=True)
    consecutive_failures = Column(Integer, default=0)
    alert_after_failures = Column(Integer, nullable=True)
    mute_until       = Column(DateTime, nullable=True)
    mute_until_success = Column(Boolean, nullable=True)
    unreachable_since = Column(DateTime, nullable=True)
    category         = Column(String, nullable=True)
    tags             = Column(Text, nullable=True)
    # Autosaved form (paused, never runs until Create)
    is_draft         = Column(Boolean, nullable=False, default=False, server_default="0")
    keep_runs        = Column(Integer, nullable=True)
    task_filter      = Column(String, nullable=True)
    format_guide     = Column(String, nullable=True)
    trigger_window   = Column(Text, nullable=True)
    trigger_offset   = Column(Integer, nullable=True)
    trigger_expect   = Column(Text, nullable=True)
    expect_state     = Column(Text, nullable=True)
    run_mode         = Column(String, nullable=True)
    trigger_batch    = Column(Text, nullable=True)
    self_check       = Column(Boolean, nullable=True)
    output_checks    = Column(Text, nullable=True)
    no_repeats       = Column(Boolean, nullable=True)
    reported_items   = deferred(Column(Text, nullable=True))
    lessons          = Column(Text, nullable=True)
    lessons_rejected = Column(Text, nullable=True)
    version          = Column(Integer, nullable=True)
    gather_context   = Column(Boolean, nullable=True)
    reply_note       = Column(String, nullable=True)
    since_viewed     = Column(Boolean, nullable=True)
    overnight        = Column(Boolean, nullable=True)
    trigger_folder   = Column(Text, nullable=True)

    session = relationship("Session", backref=backref("automations", cascade="save-update, merge"))
    then_automation = relationship("Automation", remote_side=[id], foreign_keys=[then_automation_id])

    __table_args__ = (
        Index('ix_automations_due', 'status', 'next_run'),
        Index('ix_automations_event', 'trigger_type', 'trigger_event', 'status'),
    )


class EditorDraft(TimestampMixin, Base):
    """Saved gallery-editor session: layers JSON (base64 PNGs) + list thumbnail."""
    __tablename__ = "editor_drafts"

    id              = Column(String, primary_key=True, index=True)
    owner           = Column(String, nullable=True, index=True)
    name            = Column(String, nullable=False, default="Untitled")
    source_image_id = Column(String, nullable=True, index=True)
    width           = Column(Integer, nullable=True)
    height          = Column(Integer, nullable=True)
    payload         = Column(Text, nullable=False, default="")
    thumbnail       = Column(Text, nullable=True)
    is_active       = Column(Boolean, default=True)

    __table_args__ = (
        Index('ix_editor_drafts_owner_updated', 'owner', 'is_active', 'updated_at'),
    )


class AutomationRun(Base):
    """One Automation execution."""
    __tablename__ = "automation_runs"

    id          = Column(String, primary_key=True, index=True)
    automation_id     = Column(String, ForeignKey("automations.id", ondelete="CASCADE"), nullable=False)
    started_at  = Column(DateTime, nullable=False, default=utcnow_naive)
    finished_at = Column(DateTime, nullable=True)
    status      = Column(String, default="running")
    result      = Column(Text, nullable=True)
    error       = Column(Text, nullable=True)
    tokens_used = Column(Integer, nullable=True)
    steps       = Column(Text, nullable=True)
    model       = Column(String, nullable=True)
    attempt         = Column(Integer, nullable=True)
    delivery_status = Column(String, nullable=True)
    tool_failures   = Column(Text, nullable=True)
    duration_ms     = Column(Integer, nullable=True)
    waiting_reason  = Column(String, nullable=True)
    warnings        = Column(Text, nullable=True)
    details         = Column(Text, nullable=True)
    dismissed_at    = Column(DateTime, nullable=True)
    dry_run         = Column(Boolean, nullable=True)
    replay_of       = Column(String, nullable=True)
    trigger_input   = deferred(Column(Text, nullable=True))  # lists never load it
    version         = Column(Integer, nullable=True)

    automation = relationship("Automation", backref=backref("runs", cascade="all, delete-orphan",
                        order_by="AutomationRun.started_at.desc()"))

    __table_args__ = (
        Index('ix_automation_runs_automation', 'automation_id', 'started_at'),
    )


class AutomationVersion(Base):
    """One saved definition of an automation (src/automations/versions.py)."""
    __tablename__ = "automation_versions"

    id            = Column(Integer, primary_key=True, autoincrement=True)
    automation_id = Column(String, nullable=False, index=True)
    owner         = Column(String, nullable=True)
    number        = Column(Integer, nullable=False)
    source        = Column(String, nullable=True)
    note          = Column(String, nullable=True)
    snapshot      = Column(Text, nullable=False)
    created_at    = Column(DateTime, nullable=False, default=utcnow_naive)

    __table_args__ = (
        Index('ix_automation_versions_number', 'automation_id', 'number'),
    )


class AutomationRunTrash(Base):
    """Cleared automation runs (restorable)."""
    __tablename__ = "automation_run_trash"

    id         = Column(String, primary_key=True, index=True)
    owner      = Column(String, nullable=True, index=True)
    automation_id    = Column(String, nullable=False, index=True)
    automation_name  = Column(String, nullable=True)
    count      = Column(Integer, nullable=False, default=0)
    oldest_at  = Column(DateTime, nullable=True)
    newest_at  = Column(DateTime, nullable=True)
    rows_json  = Column(Text, nullable=False)
    trashed_at = Column(DateTime, nullable=False, default=utcnow_naive)


class AutomationTrash(Base):
    """Deleted automation in Trash."""
    __tablename__ = "automation_trash"

    id         = Column(String, primary_key=True, index=True)
    owner      = Column(String, nullable=True, index=True)
    automation_id    = Column(String, nullable=False, index=True)
    automation_name  = Column(String, nullable=True)
    automation_json  = Column(Text, nullable=False)
    runs_json  = Column(Text, nullable=False, default="[]")
    links_json = Column(Text, nullable=False, default="[]")
    trashed_at = Column(DateTime, nullable=False, default=utcnow_naive)


class NotificationLog(Base):
    """Automation notifications incl. completion / error text."""
    __tablename__ = "notification_logs"

    id         = Column(String, primary_key=True, index=True)
    owner      = Column(String, nullable=True, index=True)
    automation_name  = Column(String, nullable=False)
    automation_id    = Column(String, nullable=True, index=True)
    status     = Column(String, nullable=False, default="success")
    body       = Column(Text, nullable=True)
    timestamp  = Column(DateTime, nullable=False, default=utcnow_naive, index=True)

    __table_args__ = (
        Index('ix_notification_logs_owner_time', 'owner', 'timestamp'),
    )


class NotificationFeedItem(Base):
    """Stored notification feed; ``id`` only grows (client cursors)."""
    __tablename__ = "notification_feed"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    owner      = Column(String, nullable=True, index=True)
    source     = Column(String, nullable=False, default="automation")
    title      = Column(String, nullable=False, default="")
    body       = Column(Text, nullable=True)
    status     = Column(String, nullable=False, default="success")
    automation_id    = Column(String, nullable=True)
    automation_type  = Column(String, nullable=True)
    chat_id    = Column(String, nullable=True)
    item_id    = Column(String, nullable=True)
    url        = Column(String, nullable=True)
    kind       = Column(String, nullable=True)
    web        = Column(Boolean, nullable=False, default=True)
    app        = Column(Boolean, nullable=False, default=False)
    data       = Column(Text, nullable=True)
    read_at    = Column(DateTime, nullable=True)
    quiet      = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive, index=True)

    __table_args__ = (
        Index('ix_notification_feed_owner_id', 'owner', 'id'),
        # ids never reused: client cursors stay valid
        {"sqlite_autoincrement": True},
    )


class UserMessage(Base):
    """Messages: what Outis sent the user with ``send_user`` (automations, chats, ...); markdown body, read /
    archived state (src/messages/)."""
    __tablename__ = "user_messages"

    id          = Column(String, primary_key=True, index=True)
    owner       = Column(String, nullable=False, default="", index=True)
    source_kind = Column(String, nullable=False, default="automation")
    source_id   = Column(String, nullable=True, index=True)
    source_name = Column(String, nullable=False, default="")
    run_id      = Column(String, nullable=True, index=True)
    body        = Column(Text, nullable=False, default="")
    attachments = Column(Text, nullable=True)
    questions   = Column(Text, nullable=True)
    answers     = Column(Text, nullable=True)
    answered_at = Column(DateTime, nullable=True)
    read_at     = Column(DateTime, nullable=True)
    archived_at = Column(DateTime, nullable=True)
    created_at  = Column(DateTime, nullable=False, default=utcnow_naive, index=True)

    __table_args__ = (
        Index('ix_user_messages_owner_time', 'owner', 'created_at'),
    )


class PushSubscription(Base):
    """owner's Web Push endpoint + keys."""
    __tablename__ = "push_subscriptions"

    id           = Column(String, primary_key=True, index=True)
    owner        = Column(String, nullable=False, index=True)
    device_id    = Column(String, nullable=True, index=True)
    endpoint     = Column(Text, nullable=False, unique=True)
    p256dh       = Column(String, nullable=False)
    auth         = Column(String, nullable=False)
    created_at   = Column(DateTime, nullable=False, default=utcnow_naive)
    last_sent_at = Column(DateTime, nullable=True)
    last_error   = Column(String, nullable=True)


class Memory(Base):
    """Persistent memory entry."""
    __tablename__ = "memories"
    
    id = Column(String, primary_key=True, index=True)
    
    text = Column(Text, nullable=False)
    
    category = Column(String, default='fact')
    source = Column(String, default='user')

    owner = Column(String, nullable=True, index=True)

    session_id = Column(String, ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True, index=True)

    timestamp = Column(Integer, default=lambda: int(utcnow_naive().timestamp()))

    session = relationship("Session", backref="memories")

    __table_args__ = (
        Index('ix_memories_lookup', 'category', 'timestamp'),
        Index('ix_memories_session', 'session_id', 'timestamp'),
    )


def legacy_owner_admin() -> Optional[str]:
    """First admin (else first user): who gets ownerless data. None without users."""
    from core.owner_identity import first_admin
    return first_admin()


def _migrate_assign_legacy_owner():
    """Assign null-owner data to first admin. Returns {table: rows}. Auth-off ("") feature stores:
    src/data/owner_data.adopt_single_user_data (app startup)."""
    import sqlite3
    import json as _json
    assigned = {}

    admin_user = legacy_owner_admin()
    if not admin_user:
        return assigned

    db_path = DATABASE_URL.replace("sqlite:///", "")
    if not os.path.exists(db_path):
        return assigned

    logger = logging.getLogger(__name__)
    conn = None
    try:
        conn = sqlite3.connect(db_path)
        tables = [
            "sessions", "memories", "gallery_images", "user_tools",
            "documents", "signatures",
            "calendars", "calendar_events", "integrations",
            "automations", "automation_runs", "automation_run_trash",
            "automation_trash",
            "gallery_albums", "gallery_people", "user_tool_data",
            "api_tokens", "webhooks",
        ]
        for table in tables:
            try:
                cursor = conn.execute(f"PRAGMA table_info({table})")
                columns = [row[1] for row in cursor.fetchall()]
                if "owner" in columns:
                    res = conn.execute(f"UPDATE {table} SET owner = ? WHERE owner IS NULL", (admin_user,))
                    if res.rowcount > 0:
                        assigned[table] = res.rowcount
                        logger.info(f"Assigned {res.rowcount} legacy rows in {table} to '{admin_user}'")
            except Exception as e:
                logger.warning(f"Legacy owner assignment for {table} failed: {e}")
        conn.commit()
    except Exception as e:
        logger.warning(f"Legacy owner migration failed: {e}")
    finally:
        try:
            conn.close()
        except Exception:
            pass

    prefs_path = USER_PREFS_FILE
    try:
        if os.path.exists(prefs_path):
            with open(prefs_path, "r", encoding="utf-8") as f:
                prefs = _json.load(f)
            if "_users" not in prefs and prefs:
                new_prefs = {"_users": {admin_user: dict(prefs)}}
                with open(prefs_path, "w", encoding="utf-8") as f:
                    _json.dump(new_prefs, f, indent=2)
                logger.info(f"Migrated user_prefs.json to per-user format under '{admin_user}'")
    except Exception as e:
        logger.warning(f"user_prefs.json migration failed: {e}")
    return assigned


class VaultPage(Base):
    """Index row of one vault .md file; files are truth."""
    __tablename__ = "vault_pages"

    id          = Column(String, primary_key=True, index=True)
    owner       = Column(String, nullable=True, index=True)
    path        = Column(String, nullable=False, index=True)
    title       = Column(String, default="")
    aliases     = Column(Text, nullable=True)
    tags        = Column(Text, nullable=True)
    frontmatter = Column(Text, nullable=True)
    mtime_ns    = Column(BigInteger, default=0)
    size        = Column(Integer, default=0)
    hash        = Column(String, nullable=True)
    indexed_at  = Column(DateTime, default=utcnow_naive)
    sort_order  = Column(Integer, default=0)
    trust       = Column(String, nullable=True)
    trust_hash  = Column(String, nullable=True)
    unconfirmed = Column(Integer, default=0)
    open_items  = Column(Text, nullable=True)


class VaultLink(Base):
    """One [[link]] or ![[embed]] in a vault page."""
    __tablename__ = "vault_links"

    pk        = Column(Integer, primary_key=True, autoincrement=True)
    owner     = Column(String, nullable=True, index=True)
    src_id    = Column(String, nullable=False, index=True)
    target    = Column(String, nullable=False)
    target_id = Column(String, nullable=True, index=True)
    heading   = Column(String, nullable=True)
    kind      = Column(String, default="link")


class VaultDocLink(Base):
    """One ``[label](doc:<id>#page=N)`` link in a vault page (reference shelf)."""
    __tablename__ = "vault_doc_links"

    pk        = Column(Integer, primary_key=True, autoincrement=True)
    owner     = Column(String, nullable=True, index=True)
    src_id    = Column(String, nullable=False, index=True)
    doc_id    = Column(String, nullable=False, index=True)
    page      = Column(Integer, nullable=True)
    label     = Column(String, nullable=True)


from sqlalchemy import LargeBinary  # noqa: E402


class VaultChunk(Base):
    """One heading section of a vault page (search unit)."""
    __tablename__ = "vault_chunks"

    pk           = Column(Integer, primary_key=True, autoincrement=True)
    owner        = Column(String, nullable=True, index=True)
    page_id      = Column(String, nullable=False, index=True)
    ord          = Column(Integer, default=0)
    heading_path = Column(Text, nullable=True)
    anchor       = Column(String, nullable=True)
    text         = Column(Text, nullable=True)
    page_hash    = Column(String, nullable=True)
    vec          = Column(LargeBinary, nullable=True)
    vec_model    = Column(String, nullable=True)


class CalendarCal(TimestampMixin, Base):
    """Subscribed calendar, CalDAV or .ics. Read-only."""
    __tablename__ = "calendars"

    id    = Column(String, primary_key=True, index=True)
    owner = Column(String, nullable=True, index=True)
    name  = Column(String, nullable=False)
    color = Column(String, default="#5b8abf")
    source = Column(String, default="caldav")
    account_id = Column(String, nullable=True, index=True)
    caldav_base_url = Column(String, nullable=True)

    events = relationship("CalendarEvent", back_populates="calendar", cascade="all, delete-orphan")


class CalendarEvent(TimestampMixin, Base):
    """Subscribed calendar event (read-only cache)."""
    __tablename__ = "calendar_events"

    uid         = Column(String, primary_key=True, index=True)
    calendar_id = Column(String, ForeignKey("calendars.id"), nullable=False, index=True)
    source_uid  = Column(String, nullable=True)
    tzid        = Column(String, nullable=True)
    summary     = Column(String, nullable=False, default="")
    description = Column(Text, default="")
    location    = Column(String, default="")
    dtstart     = Column(DateTime, nullable=False, index=True)
    dtend       = Column(DateTime, nullable=False)
    all_day     = Column(Boolean, default=False)
    is_utc      = Column(Boolean, default=False, nullable=False)
    rrule       = Column(String, default="")
    recurrence_exdates = Column(Text, default="")
    color       = Column(String, nullable=True)
    status      = Column(String, default="confirmed")
    remote_href = Column(String, nullable=True)
    remote_etag = Column(String, nullable=True)

    calendar = relationship("CalendarCal", back_populates="events")

    __table_args__ = (Index("ix_calendar_events_cal_source_uid", "calendar_id", "source_uid"),)


class EmailCalendarInvitation(TimestampMixin, Base):
    """Revision / tombstone state of one owner's email invitation source."""
    __tablename__ = "email_calendar_invitations"

    id = Column(String, primary_key=True)
    owner = Column(String, nullable=False, index=True)
    sender = Column(String, nullable=False)
    source_uid = Column(String, nullable=False)
    recurrence_id = Column(String, nullable=False, default="")
    item_id = Column(String, nullable=True)
    sequence = Column(Integer, nullable=False, default=0)
    stamp = Column(String, nullable=False, default="")
    cancelled = Column(Boolean, nullable=False, default=False)


class TaskFolder(TimestampMixin, Base):
    """A folder of lists (TickTick project group)."""
    __tablename__ = "task_folders"

    id           = Column(String, primary_key=True, index=True)
    owner        = Column(String, nullable=True, index=True)
    name         = Column(String, nullable=False, default="")
    sort_order   = Column(BigInteger, default=0)
    remote_id    = Column(String, nullable=True, index=True)
    sync_pending = Column(String, nullable=True)
    deleted_at   = Column(DateTime, nullable=True)


class TaskList(TimestampMixin, Base):
    """A list (TickTick project): kind "task" or "note"."""
    __tablename__ = "task_lists"

    id           = Column(String, primary_key=True, index=True)
    owner        = Column(String, nullable=True, index=True)
    name         = Column(String, nullable=False, default="")
    color        = Column(String, nullable=True)
    icon         = Column(String, nullable=True)
    kind         = Column(String, nullable=False, default="task")
    folder_id    = Column(String, nullable=True, index=True)
    view_mode    = Column(String, nullable=True)
    sort_order   = Column(BigInteger, default=0)
    closed       = Column(Boolean, default=False)
    is_inbox     = Column(Boolean, default=False)
    permission   = Column(String, nullable=True)
    # Outis-only list, never pushed to TickTick; "unlink" job removes it there
    local_only   = Column(Boolean, nullable=False, default=False)
    remote_id    = Column(String, nullable=True, index=True)
    sync_pending = Column(String, nullable=True)
    sync_error   = Column(Text, nullable=True)
    deleted_at   = Column(DateTime, nullable=True)


class TaskColumn(TimestampMixin, Base):
    """A kanban section of a list."""
    __tablename__ = "task_columns"

    id           = Column(String, primary_key=True, index=True)
    owner        = Column(String, nullable=True, index=True)
    list_id      = Column(String, nullable=False, index=True)
    name         = Column(String, nullable=False, default="")
    sort_order   = Column(BigInteger, default=0)
    remote_id    = Column(String, nullable=True, index=True)
    sync_pending = Column(String, nullable=True)


class TaskTag(TimestampMixin, Base):
    """A tag (TickTick tags are owned by name)."""
    __tablename__ = "task_tags"

    id           = Column(String, primary_key=True, index=True)
    owner        = Column(String, nullable=True, index=True)
    name         = Column(String, nullable=False)
    label        = Column(String, nullable=True)
    color        = Column(String, nullable=True)
    parent       = Column(String, nullable=True)
    sort_order   = Column(BigInteger, default=0)
    sync_pending = Column(String, nullable=True)


class TaskItem(TimestampMixin, Base):
    """A task or a TickTick note (kind text | checklist | note)."""
    __tablename__ = "task_items"

    id            = Column(String, primary_key=True, index=True)
    owner         = Column(String, nullable=True, index=True)
    list_id       = Column(String, nullable=False, index=True)
    parent_id     = Column(String, nullable=True, index=True)
    column_id     = Column(String, nullable=True)
    kind          = Column(String, nullable=False, default="text")
    title         = Column(String, nullable=False, default="")
    content       = Column(Text, nullable=True)
    desc          = Column(Text, nullable=True)
    start_at      = Column(DateTime, nullable=True, index=True)
    due_at        = Column(DateTime, nullable=True, index=True)
    all_day       = Column(Boolean, default=False)
    timezone      = Column(String, nullable=True)
    rrule         = Column(String, nullable=True)
    repeat_from   = Column(String, nullable=True)
    reminders     = Column(Text, nullable=True)
    priority      = Column(Integer, default=0)
    tags          = Column(Text, nullable=True)
    status        = Column(Integer, default=0, index=True)
    completed_at  = Column(DateTime, nullable=True)
    sort_order    = Column(BigInteger, default=0)
    checklist     = Column(Text, nullable=True)
    assignee      = Column(String, nullable=True)
    remote_id     = Column(String, nullable=True, index=True)
    remote_etag   = Column(String, nullable=True)
    base_snapshot = Column(Text, nullable=True)
    sync_pending  = Column(String, nullable=True)
    sync_error    = Column(Text, nullable=True)
    conflict      = Column(Text, nullable=True)
    deleted_at    = Column(DateTime, nullable=True)
    undo_due_at    = Column(DateTime, nullable=True)
    undo_start_at  = Column(DateTime, nullable=True)
    undo_checklist = Column(Text, nullable=True)
    undo_at        = Column(DateTime, nullable=True)
    draft_at       = Column(DateTime, nullable=True)
    wiki_link      = Column(Text, nullable=True)
    mirror         = Column(Boolean, nullable=True)
    mirror_list    = Column(String, nullable=True)
    outis_meta     = Column(Text, nullable=True)
    timeline_link  = Column(Text, nullable=True)
    # Pinned to the top of its views (Outis only, never synced)
    pinned_at      = Column(DateTime, nullable=True)


# Tasks T15 / T16, Outis only (never pushed to TickTick)
class TaskMove(Base):
    """A task moved between lists / sections (todo_moved events; src/tasks/moves.py)."""
    __tablename__ = "task_moves"
    id          = Column(Integer, primary_key=True, autoincrement=True)
    owner       = Column(String, nullable=False, default="", index=True)
    item_id     = Column(String, nullable=False, index=True)
    from_list   = Column(String, nullable=True)
    to_list     = Column(String, nullable=True)
    from_column = Column(String, nullable=True)
    to_column   = Column(String, nullable=True)
    at          = Column(DateTime, nullable=False, index=True)


class TaskAttachment(Base):
    """A link from a task to a workspace file, wiki page or email (src/tasks/attachments.py)."""
    __tablename__ = "task_attachments"
    id         = Column(String, primary_key=True)
    owner      = Column(String, nullable=False, default="", index=True)
    item_id    = Column(String, nullable=False, index=True)
    kind       = Column(String, nullable=False)
    ref        = Column(String, nullable=False)
    title      = Column(String, nullable=True)
    created_at = Column(DateTime, nullable=False)


class TaskTemplate(Base):
    """A saved task or list template (src/tasks/templates.py)."""
    __tablename__ = "task_templates"
    id         = Column(String, primary_key=True)
    owner      = Column(String, nullable=False, default="", index=True)
    kind       = Column(String, nullable=False, default="task")
    name       = Column(String, nullable=False)
    body       = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)


class TaskChangeRun(Base):
    __tablename__ = "task_change_runs"
    id         = Column(String, primary_key=True)
    owner      = Column(String, nullable=False, default="", index=True)
    job        = Column(String, nullable=False, default="")
    label      = Column(String, nullable=False, default="")
    untrusted  = Column(Boolean, nullable=False, default=False)
    changes    = Column(Text, nullable=False, default="[]")
    created_at = Column(DateTime, nullable=False, index=True)
    undone_at  = Column(DateTime, nullable=True)
    undo_result = Column(Text, nullable=True)


class TodoEventSeen(Base):
    __tablename__ = "todo_event_seen"
    owner      = Column(String, primary_key=True, default="")
    item_id    = Column(String, primary_key=True)
    event      = Column(String, primary_key=True)
    key        = Column(String, primary_key=True)
    seen_at    = Column(DateTime, nullable=False, index=True)


class TodoEventOrigin(Base):
    __tablename__ = "todo_event_origin"
    owner      = Column(String, primary_key=True, default="")
    item_id    = Column(String, primary_key=True)
    event      = Column(String, primary_key=True)
    automation_id    = Column(String, nullable=False)
    hop        = Column(Integer, nullable=False, default=0)
    title      = Column(String, nullable=True)
    list_id    = Column(String, nullable=True)
    at         = Column(DateTime, nullable=False, index=True)


class PendingDraft(Base):
    __tablename__ = "pending_drafts"
    draft_id = Column(String, primary_key=True, index=True)
    owner = Column(String, nullable=False, default="", index=True)
    session_id = Column(String, nullable=False, default="", index=True)
    origin_run_id = Column(String, nullable=True)
    tool = Column(String, nullable=False)
    action = Column(String, nullable=False)
    target_id = Column(String, nullable=True)
    object_type = Column(String, nullable=False, default="automations")
    proposed_args = Column(Text, nullable=False)
    args_digest = Column(String, nullable=True, index=True)
    preview_json = Column(Text, nullable=True)
    base_snapshot = Column(Text, nullable=True)
    base_digest = Column(String, nullable=True)
    request_authority_json = Column(Text, nullable=True)
    untrusted_seen = Column(Boolean, default=False)
    source = Column(String, nullable=False, default="chat")
    status = Column(String, nullable=False, default="pending", index=True)
    resolved_args = Column(Text, nullable=True)
    result_ref = Column(String, nullable=True)
    result_text = Column(Text, nullable=True)
    undo_snapshot = Column(Text, nullable=True)
    saved_digest = Column(String, nullable=True)
    receipt_json = Column(Text, nullable=True)
    typed_ok = Column(Boolean, default=True)
    user_turn = Column(Integer, nullable=True)
    turn_message_id = Column(String, nullable=True)
    undone = Column(Boolean, default=False)
    reported = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    resolved_at = Column(DateTime, nullable=True)


class DocumentFolder(TimestampMixin, Base):
    __tablename__ = "document_folders"
    id = Column(String, primary_key=True, index=True)
    owner = Column(String, nullable=False, default="", index=True)
    parent_id = Column(String, ForeignKey("document_folders.id", ondelete="CASCADE"), nullable=True, index=True)
    name = Column(String, nullable=False)
    area = Column(String, nullable=False, default="library", index=True)
    sort_order = Column(Integer, nullable=False, default=0)
    pinned = Column(Boolean, nullable=False, default=False)
    archived = Column(Boolean, nullable=False, default=False)


class ResearchProject(TimestampMixin, Base):
    __tablename__ = "research_projects"
    id = Column(String, primary_key=True, index=True)
    owner = Column(String, nullable=False, default="", index=True)
    folder_id = Column(String, ForeignKey("document_folders.id", ondelete="SET NULL"), nullable=True, index=True)
    title = Column(String, nullable=False, default="Untitled research")
    question = Column(Text, nullable=False, default="")
    spec_json = Column(Text, nullable=False, default="{}")
    status = Column(String, nullable=False, default="draft", index=True)
    phase = Column(String, nullable=True)
    questions_json = Column(Text, nullable=True)
    run_id = Column(String, nullable=True, index=True)
    session_id = Column(String, nullable=True)
    pinned = Column(Boolean, nullable=False, default=False)
    archived = Column(Boolean, nullable=False, default=False)
    tidied_at = Column(DateTime, nullable=True)
    current_draft_id = Column(String, nullable=True)
    legacy_id = Column(String, nullable=True, index=True)
    error = Column(Text, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class ResearchSource(Base):
    __tablename__ = "research_sources"
    id = Column(String, primary_key=True, index=True)
    project_id = Column(String, ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String, nullable=False, default="web")
    url = Column(Text, nullable=True)
    doc_id = Column(String, nullable=True)
    upload_id = Column(String, nullable=True)
    title = Column(Text, nullable=True)
    source_class = Column(String, nullable=False, default="unknown")
    class_reasons_json = Column(Text, nullable=True)
    score = Column(Integer, nullable=False, default=40)
    included = Column(Boolean, nullable=False, default=True)
    user_override = Column(String, nullable=True)
    agent_excluded = Column(Boolean, nullable=False, default=False)
    agent_reason = Column(Text, nullable=True)
    revision = Column(Integer, nullable=True)
    topic = Column(String, nullable=True)
    retrieval = Column(String, nullable=True)
    published = Column(String, nullable=True)
    image_url = Column(Text, nullable=True)
    images_json = Column(Text, nullable=True)
    fetched_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)


class ResearchFinding(Base):
    __tablename__ = "research_findings"
    id = Column(String, primary_key=True, index=True)
    project_id = Column(String, ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    source_id = Column(String, ForeignKey("research_sources.id", ondelete="SET NULL"), nullable=True, index=True)
    claim = Column(Text, nullable=False)
    quote = Column(Text, nullable=True)
    quote_verified = Column(Boolean, nullable=False, default=False)
    confidence = Column(Float, nullable=True)
    topic = Column(String, nullable=True)
    round = Column(Integer, nullable=False, default=1)
    focus = Column(Text, nullable=True)
    group_id = Column(String, nullable=True, index=True)
    contradicts_json = Column(Text, nullable=True)
    status = Column(String, nullable=False, default="active")
    drop_reason = Column(Text, nullable=True)
    prev_status = Column(String, nullable=True)
    history_json = Column(Text, nullable=True)
    revision = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)


class ResearchDraft(Base):
    __tablename__ = "research_drafts"
    id = Column(String, primary_key=True, index=True)
    project_id = Column(String, ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    number = Column(Integer, nullable=False, default=1)
    doc_id = Column(String, nullable=True)
    spec_json = Column(Text, nullable=False, default="{}")
    feedback = Column(Text, nullable=True)
    outline_json = Column(Text, nullable=True)
    markdown = Column(Text, nullable=True)
    finding_ids_json = Column(Text, nullable=True)
    check_report_json = Column(Text, nullable=True)
    parent_draft_id = Column(String, nullable=True)
    status = Column(String, nullable=False, default="writing")
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)


class ResearchEvent(Base):
    __tablename__ = "research_events"
    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(String, ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    phase = Column(String, nullable=False)
    message = Column(Text, nullable=True)
    elapsed_ms = Column(Integer, nullable=True)
    counts_json = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    change = Column(String, nullable=True)
    target_id = Column(String, nullable=True)
    data_json = Column(Text, nullable=True)
    revision = Column(Integer, nullable=True)
    reverted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)


class DraftCardSkip(Base):
    """"Save and don't ask again" scopes."""
    __tablename__ = "draft_card_skips"
    id = Column(Integer, primary_key=True, autoincrement=True)
    owner = Column(String, nullable=False, default="", index=True)
    tool = Column(String, nullable=False)
    scope_kind = Column(String, nullable=False)
    scope_id = Column(String, nullable=False)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)
    expires_at = Column(DateTime, nullable=True)


class PromptPartText(Base):
    """Full text of one model-request part; owner-checked reads only."""
    __tablename__ = "prompt_part_texts"
    hash = Column(String, primary_key=True)
    kind = Column(String, nullable=False, default="")
    text = Column(Text, nullable=False, default="")
    chars = Column(Integer, nullable=False, default=0)
    truncated = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)
    last_seen = Column(DateTime, default=utcnow_naive, nullable=False, index=True)


class ReviewSkip(Base):
    """Skipped "Review for updates" proposal."""
    __tablename__ = "review_skips"
    id = Column(Integer, primary_key=True, autoincrement=True)
    owner = Column(String, nullable=False, default="", index=True)
    object_type = Column(String, nullable=False)
    object_id = Column(String, nullable=False)
    object_digest = Column(String, nullable=False)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)


class PendingToolApprovalRow(Base):
    """Pending chat tool approval, HMAC-sealed; bad mac never loaded."""
    __tablename__ = "pending_tool_approvals"
    approval_id = Column(String, primary_key=True)
    owner = Column(String, nullable=False, default="", index=True)
    session_id = Column(String, nullable=False, default="", index=True)
    tool_name = Column(String, nullable=False, default="")
    record_json = Column(Text, nullable=False)
    mac = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending", index=True)
    created_at = Column(Float, nullable=False)


# Entities index of vault pages; trust from change authors, never file.
class EntityIndex(Base):
    """One entity page."""
    __tablename__ = "entity_index"

    id            = Column(String, primary_key=True, index=True)
    owner         = Column(String, nullable=True, index=True)
    path          = Column(String, nullable=False, default="")
    kind          = Column(String, nullable=False, default="person", index=True)
    name          = Column(String, nullable=False, default="")
    status        = Column(String, nullable=False, default="confirmed", index=True)
    origin        = Column(String, nullable=True, index=True)
    text_source   = Column(String, nullable=True)
    name_key      = Column(String, nullable=True, index=True)
    alias_keys    = Column(Text, nullable=True)
    emails        = Column(Text, nullable=True)
    phones        = Column(Text, nullable=True)
    data          = Column(Text, nullable=True)
    trust         = Column(Text, nullable=True)
    hash          = Column(String, nullable=True)
    created_at    = Column(DateTime, nullable=True)
    updated_at    = Column(DateTime, nullable=True)
    last_seen_at  = Column(DateTime, nullable=True)
    archived_at   = Column(DateTime, nullable=True)


class EntityRelIndex(Base):
    """Typed edge on ``from`` entity page; ``to_id`` null while unresolved."""
    __tablename__ = "entity_rel_index"

    id      = Column(String, primary_key=True, index=True)
    owner   = Column(String, nullable=True, index=True)
    from_id = Column(String, nullable=False, index=True)
    to_id   = Column(String, nullable=True, index=True)
    to_stem = Column(String, nullable=True, index=True)
    type    = Column(String, nullable=False, default="related_to")
    note    = Column(Text, nullable=True)
    source  = Column(String, nullable=True)
    since   = Column(String, nullable=True)
    until   = Column(String, nullable=True)


class EntityDetail(Base):
    """Normalised detail of an entity (phone, email, address, domain, geo); shared-detail links."""
    __tablename__ = "entity_detail_index"
    __table_args__ = (Index("ix_entity_detail_value", "owner", "detail", "value"),)

    id        = Column(Integer, primary_key=True, autoincrement=True)
    owner     = Column(String, nullable=False, default="", index=True)
    entity_id = Column(String, nullable=False, index=True)
    detail    = Column(String, nullable=False)
    value     = Column(String, nullable=False, default="")
    shown     = Column(String, nullable=True)
    lat       = Column(Float, nullable=True)
    lon       = Column(Float, nullable=True)


class EntityProvenance(Base):
    """One change of an entity field / relation with its source (src/entities/provenance.py)."""
    __tablename__ = "entity_provenance"
    __table_args__ = (Index("ix_entity_provenance_key", "entity_id", "key"),)

    id        = Column(Integer, primary_key=True, autoincrement=True)
    owner     = Column(String, nullable=False, default="", index=True)
    entity_id = Column(String, nullable=False, index=True)
    key       = Column(String, nullable=False)
    action    = Column(String, nullable=False, default="set")
    value     = Column(Text, nullable=True)
    other_id  = Column(String, nullable=True, index=True)
    other_name = Column(String, nullable=True)
    source    = Column(String, nullable=False, default="")
    label     = Column(String, nullable=True)
    at        = Column(Float, nullable=False)
    confirmed = Column(Boolean, nullable=False, default=False)
    note      = Column(Text, nullable=True)


class EntityMeter(Base):
    """Meter / counter fact of an entity: a number with a unit that changes over time (src/entities/meters.py).
    Service rule: due every ``every`` units since ``serviced_value``."""
    __tablename__ = "entity_meters"

    id             = Column(String, primary_key=True)
    owner          = Column(String, nullable=False, default="", index=True)
    entity_id      = Column(String, nullable=False, index=True)
    name           = Column(String, nullable=False)
    unit           = Column(String, nullable=False, default="")
    value          = Column(Float, nullable=True)
    value_at       = Column(Float, nullable=True)
    every          = Column(Float, nullable=True)
    margin         = Column(Float, nullable=True)
    serviced_value = Column(Float, nullable=True)
    serviced_at    = Column(Float, nullable=True)
    due_fired_for  = Column(Float, nullable=True)
    token          = Column(EncryptedText, nullable=True)
    created_at     = Column(Float, nullable=False)
    updated_at     = Column(Float, nullable=False)


class EntityMeterReading(Base):
    """One meter reading or service (history)."""
    __tablename__ = "entity_meter_readings"
    __table_args__ = (Index("ix_entity_meter_readings_meter", "meter_id", "at"),)

    id       = Column(Integer, primary_key=True, autoincrement=True)
    meter_id = Column(String, nullable=False)
    kind     = Column(String, nullable=False, default="reading")
    value    = Column(Float, nullable=True)
    at       = Column(Float, nullable=False)
    source   = Column(String, nullable=False, default="user")
    note     = Column(Text, nullable=True)


class EntityNotSame(Base):
    __tablename__ = "entity_not_same"

    id    = Column(String, primary_key=True)
    owner = Column(String, nullable=False, default="", index=True)
    at    = Column(Float, nullable=False)


class TimelineIndex(Base):
    """One Timeline entry: a ``## Timeline`` page line or a memory's from / until (src/timeline/index.py; pages
    canonical, rebuilt per page)."""
    __tablename__ = "timeline_index"

    id           = Column(String, primary_key=True)
    tl           = Column(String, nullable=False, index=True)
    owner        = Column(String, nullable=False, default="", index=True)
    subject_type = Column(String, nullable=False)
    subject_id   = Column(String, nullable=False, index=True)
    page_id      = Column(String, nullable=True, index=True)
    line         = Column(Integer, nullable=True)
    kind         = Column(String, nullable=False, default="event")
    when         = Column(String, nullable=False)
    end          = Column(String, nullable=True)
    start_at     = Column(String, nullable=False, index=True)
    end_at       = Column(String, nullable=False)
    precision    = Column(String, nullable=False, default="day")
    approx       = Column(Boolean, nullable=False, default=False)
    rel          = Column(String, nullable=False, default="at")
    status       = Column(String, nullable=True)
    text         = Column(Text, nullable=False, default="")
    source       = Column(String, nullable=False, default="")
    confirmed    = Column(Boolean, nullable=False, default=False)
    trusted      = Column(Boolean, nullable=False, default=True)
    created      = Column(Float, nullable=True)


class MemoryIndex(Base):
    """Saved memory, index of ``Memory/`` page items."""
    __tablename__ = "memory_index"

    id         = Column(String, primary_key=True, index=True)
    root       = Column(String, nullable=False, default="", index=True)
    owner      = Column(String, nullable=True, index=True)
    page_id    = Column(String, nullable=True, index=True)
    path       = Column(String, nullable=True)
    category   = Column(String, nullable=False, default="fact")
    text       = Column(Text, nullable=False, default="")
    text_hash  = Column(String, nullable=True)
    created    = Column(Float, nullable=True)
    archived   = Column(Boolean, nullable=False, default=False)
    session_id = Column(String, nullable=True)
    source     = Column(String, nullable=True)
    uses       = Column(Integer, nullable=False, default=0)
    extra      = Column(Text, nullable=True)
    seq        = Column(Integer, nullable=False, default=0)
    removed    = Column(Boolean, nullable=False, default=False, index=True)
    removed_at = Column(Float, nullable=True)
    bare       = Column(Boolean, nullable=False, default=False)
    used       = Column(Integer, nullable=False, default=0)


class KnowledgeUse(Base):
    """Knowledge item shown to / used by the agent in one turn (src/vault/uses.py)."""
    __tablename__ = "knowledge_uses"
    __table_args__ = (UniqueConstraint("owner", "session", "turn", "kind", "item", "event",
                                       name="uq_knowledge_uses_turn_item"),)

    pk      = Column(Integer, primary_key=True, autoincrement=True)
    owner   = Column(String, nullable=False, default="", index=True)
    session = Column(String, nullable=False, default="")
    turn    = Column(String, nullable=False, default="")
    kind    = Column(String, nullable=False)
    item    = Column(String, nullable=False)
    event   = Column(String, nullable=False)
    via     = Column(String, nullable=False, default="")
    handle  = Column(String, nullable=True)  # exact text a citation must carry
    ts      = Column(Float, nullable=False, index=True)
    cost    = Column(Integer, nullable=True)


class OrganiseCard(Base):
    """Organise card per item; rebuilt on ``hash`` change."""
    __tablename__ = "organise_cards"

    id         = Column(String, primary_key=True, index=True)
    owner      = Column(String, nullable=True, index=True)
    area       = Column(String, nullable=False, index=True)
    item_id    = Column(String, nullable=False)
    title      = Column(String, nullable=False, default="")
    path       = Column(String, nullable=True)
    folder     = Column(String, nullable=True)
    summary    = Column(Text, nullable=True)
    facts      = Column(Text, nullable=True)
    tags       = Column(Text, nullable=True)
    entities   = Column(Text, nullable=True)
    model_tags = Column(Text, nullable=True)
    model_entities = Column(Text, nullable=True)
    links_out  = Column(Text, nullable=True)
    links_in   = Column(Text, nullable=True)
    neighbours = Column(Text, nullable=True)
    vec        = Column(LargeBinary, nullable=True)
    vec_model  = Column(String, nullable=True)
    size       = Column(Integer, nullable=False, default=0)
    updated    = Column(Float, nullable=True)
    source     = Column(String, nullable=True)
    trust      = Column(String, nullable=True)
    marker     = Column(String, nullable=True)
    hash       = Column(String, nullable=True)
    status     = Column(String, nullable=False, default="new")
    model      = Column(String, nullable=True)
    built_at   = Column(Float, nullable=True)
    fm_summary = Column(Text, nullable=True)


class OrganiseHarvestMark(Base):
    """Organise harvest state per non-chat item."""
    __tablename__ = "organise_harvest_marks"

    __table_args__ = (Index("ix_organise_harvest_marks_item", "owner", "source", "item_id", unique=True),)

    id           = Column(Integer, primary_key=True, autoincrement=True)
    owner        = Column(String, nullable=False, default="", index=True)
    source       = Column(String, nullable=False)
    item_id      = Column(String, nullable=False)
    hash         = Column(String, nullable=True)
    marker       = Column(String, nullable=True)
    harvested_at = Column(DateTime, nullable=True)
    attempts     = Column(Integer, nullable=False, default=0)
    failed_hash  = Column(String, nullable=True)


class EntityLink(TimestampMixin, Base):
    """Entity linked to an app item (note, task, event, email, ...)."""
    __tablename__ = "entity_links"

    id          = Column(String, primary_key=True, index=True)
    owner       = Column(String, nullable=True, index=True)
    entity_id   = Column(String, nullable=False, index=True)
    target_type = Column(String, nullable=False)
    target_id   = Column(String, nullable=False)
    note        = Column(Text, nullable=True)


class EntityTrashedLink(TimestampMixin, Base):
    """Links of trashed entity page, kept until restore or purge."""
    __tablename__ = "entity_trashed_links"

    id          = Column(String, primary_key=True, index=True)
    owner       = Column(String, nullable=True, index=True)
    entity_id   = Column(String, nullable=False, index=True)
    target_type = Column(String, nullable=False)
    target_id   = Column(String, nullable=False)
    note        = Column(Text, nullable=True)


class EntityQuestion(Base):
    """Extractor unsure about an entity: draft held as a question (src/entities/questions.py)."""
    __tablename__ = "entity_questions"

    id          = Column(String, primary_key=True, index=True)
    owner       = Column(String, nullable=False, default="", index=True)
    status      = Column(String, nullable=False, default="pending", index=True)
    key         = Column(String, nullable=False, index=True)
    name        = Column(String, nullable=False)
    question    = Column(Text, nullable=False)
    about       = Column(String, nullable=False, default="other")
    options     = Column(Text, nullable=True)
    target      = Column(String, nullable=True)
    draft       = Column(Text, nullable=False)
    sources     = Column(Text, nullable=True)
    count       = Column(Integer, nullable=False, default=1)
    trusted     = Column(Boolean, nullable=False, default=False)
    answer      = Column(Text, nullable=True)
    result      = Column(Text, nullable=True)
    created_at  = Column(Float, nullable=False)
    updated_at  = Column(Float, nullable=False)


class ItemTalk(Base):
    """Tell / Ask mini-thread of one item (src/items/talk.py); not a chat session."""
    __tablename__ = "item_talk"

    id         = Column(String, primary_key=True)
    owner      = Column(String, nullable=False, default="", index=True)
    item_type  = Column(String, nullable=False)
    item_id    = Column(String, nullable=False)
    thread     = Column(Text, nullable=False, default="[]")
    updated_at = Column(Float, nullable=False)


class ItemQuestion(Base):
    """A question about one item (memory, wiki page), answered via Tell / Ask (src/items/questions.py)."""
    __tablename__ = "item_questions"

    id          = Column(String, primary_key=True)
    owner       = Column(String, nullable=False, default="", index=True)
    item_type   = Column(String, nullable=False)
    item_id     = Column(String, nullable=False, index=True)
    kind        = Column(String, nullable=False)
    key         = Column(String, nullable=False)
    status      = Column(String, nullable=False, default="pending", index=True)
    question    = Column(Text, nullable=False)
    options     = Column(Text, nullable=True)
    context     = Column(Text, nullable=True)
    item_hash   = Column(String, nullable=True)
    trusted     = Column(Boolean, nullable=False, default=True)
    followup    = Column(Text, nullable=True)
    answer      = Column(Text, nullable=True)
    result      = Column(Text, nullable=True)
    asked_at    = Column(Float, nullable=False)
    updated_at  = Column(Float, nullable=False)


class KnowledgeAnswer(Base):
    """One answer to an entity / item question, queued and taken in by intake (src/items/answer_queue.py); the
    Needs you > Answered row."""
    __tablename__ = "knowledge_answers"

    id          = Column(String, primary_key=True)
    owner       = Column(String, nullable=False, default="", index=True)
    kind        = Column(String, nullable=False)
    question_id = Column(String, nullable=False, index=True)
    subject     = Column(String, nullable=False, index=True)
    question    = Column(Text, nullable=False)
    title       = Column(String, nullable=False, default="")
    answer      = Column(Text, nullable=False)
    option      = Column(String, nullable=True)
    adjust      = Column(Text, nullable=True)
    status      = Column(String, nullable=False, default="queued", index=True)
    attempts    = Column(Integer, nullable=False, default=0)
    next_at     = Column(Float, nullable=False, default=0.0)
    error       = Column(Text, nullable=True)
    result      = Column(Text, nullable=True)
    group_id    = Column(String, nullable=True, index=True)
    created_at  = Column(Float, nullable=False)
    updated_at  = Column(Float, nullable=False)


class UserQuestion(Base):
    """One question card for the user (src/questions/): ask_user anywhere, a review page's checks. The asking chat
    shows it; project scope mirrors the same row on the Overview, strip, Needs you, phone."""
    __tablename__ = "user_questions"

    id          = Column(String, primary_key=True)
    owner       = Column(String, nullable=False, default="", index=True)
    session_id  = Column(String, nullable=True, index=True)
    project_id  = Column(String, nullable=True, index=True)
    run_id      = Column(String, nullable=True, index=True)
    worker_id   = Column(String, nullable=True)
    asker       = Column(String, nullable=False, default="agent")
    asker_label = Column(String, nullable=True)
    scope       = Column(String, nullable=False, default="chat")
    blocking    = Column(Boolean, nullable=False, default=True)
    source      = Column(String, nullable=False, default="ask_user")
    page        = Column(String, nullable=True)
    scoping     = Column(Boolean, nullable=False, default=False)
    round       = Column(Integer, nullable=True)
    status      = Column(String, nullable=False, default="open", index=True)
    form        = Column(Text, nullable=False)
    answer      = Column(Text, nullable=True)
    closed_reason = Column(Text, nullable=True)
    created_at  = Column(DateTime, default=utcnow_naive, nullable=False)
    answered_at = Column(DateTime, nullable=True)
    read_at     = Column(DateTime, nullable=True)


class PageReviewChat(Base):
    """Chat bound to one wiki page (src/vault/page_review.py); kept out of the Chats lists."""
    __tablename__ = "page_review_chats"
    __table_args__ = (Index("ix_page_review_page", "owner", "page_id"),)

    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)
    owner      = Column(String, nullable=False, default="", index=True)
    page_id    = Column(String, nullable=False)
    page_path  = Column(String, nullable=False, default="")  # last known; the id wins
    created_at = Column(Float, nullable=False)


class WikiRewrite(Base):
    """whole-page rewrite the agent proposed (src/vault/rewrites.py); card in its chat."""
    __tablename__ = "wiki_rewrites"
    __table_args__ = (Index("ix_wiki_rewrites_state", "owner", "status"),)

    id         = Column(String, primary_key=True)
    owner      = Column(String, nullable=False, default="", index=True)
    session_id = Column(String, nullable=False, default="", index=True)
    page_id    = Column(String, nullable=False, default="", index=True)
    page_path  = Column(String, nullable=False, default="")
    title      = Column(String, nullable=False, default="")
    base_hash  = Column(String, nullable=False, default="")
    old_body   = Column(Text, nullable=False, default="")
    new_body   = Column(Text, nullable=False, default="")
    reason     = Column(Text, nullable=True)
    missing    = Column(Text, nullable=False, default="[]")
    choices    = Column(Text, nullable=False, default="{}")
    review     = Column(Text, nullable=True)
    status     = Column(String, nullable=False, default="waiting")
    job        = Column(String, nullable=True)
    untrusted  = Column(Boolean, nullable=False, default=False)
    reported   = Column(Boolean, nullable=False, default=False)
    created_at = Column(Float, nullable=False)
    decided_at = Column(Float, nullable=True)


class Integration(TimestampMixin, Base):
    """External service connection (email, RSS, webhook, ...)."""
    __tablename__ = "integrations"

    id     = Column(String, primary_key=True, index=True)
    owner  = Column(String, nullable=True, index=True)
    name   = Column(String, nullable=False)
    type   = Column(String, nullable=False)
    config = Column(JSON, nullable=True)
    enabled = Column(Boolean, default=True)


class Project(Base):
    """Project workspace shared by chats."""
    __tablename__ = "projects"

    id            = Column(String, primary_key=True, index=True)
    owner         = Column(String, nullable=False, default="", index=True)
    name          = Column(String, nullable=False)
    status        = Column(String, nullable=False, default="active", index=True)
    created_at    = Column(DateTime, default=utcnow_naive, nullable=False)
    last_activity = Column(DateTime, default=utcnow_naive, nullable=False)
    archived_at   = Column(DateTime, nullable=True)
    trashed_at    = Column(DateTime, nullable=True)
    delete_days   = Column(Integer, nullable=True)
    state         = Column(Text, nullable=True)
    recap         = Column(Text, nullable=True)
    kind          = Column(String, nullable=True)
    slice         = Column(Text, nullable=True)
    review_walk   = Column(Text, nullable=True)
    overview_seen_at = Column(DateTime, nullable=True)
    worker_mode   = Column(String, nullable=True)
    code          = Column(Text, nullable=True)
    sections      = Column(Text, nullable=True)
    nav           = Column(Text, nullable=True)
    stage         = Column(String, nullable=True)
    wiki_folder   = Column(String, nullable=True)
    marks         = Column(Text, nullable=True)


class ProjectChat(Base):
    """chat's project (at most one)."""
    __tablename__ = "project_chats"

    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    added_at   = Column(DateTime, default=utcnow_naive, nullable=False)


class LeadRun(Base):
    """Lead chat over worker chats (src/agent/lead/); several active per project, one per lead chat."""
    __tablename__ = "lead_runs"

    id          = Column(String, primary_key=True)
    kind        = Column(String, nullable=False, default="project")
    project_id  = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    session_id  = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    owner       = Column(String, nullable=True, index=True)
    goal        = Column(Text, nullable=False, default="")
    done_when   = Column(Text, nullable=False, default="")
    status      = Column(String, nullable=False, default="active", index=True)
    reason      = Column(Text, nullable=True)
    max_hours   = Column(Integer, nullable=True)
    max_turns   = Column(Integer, nullable=True)
    max_chats   = Column(Integer, nullable=True)
    report_day  = Column(String, nullable=True)
    last_report = Column(Text, nullable=True)
    phase       = Column(String, nullable=True)
    brief       = Column(Text, nullable=True)
    started_at  = Column(DateTime, default=utcnow_naive, nullable=False)
    ended_at    = Column(DateTime, nullable=True)
    continued    = Column(Integer, nullable=False, default=0)
    counted_from = Column(DateTime, nullable=True)
    chats_base   = Column(Integer, nullable=False, default=0)
    ended_live   = Column(Text, nullable=True)
    history      = Column(Text, nullable=True)
    paused_at    = Column(DateTime, nullable=True)
    pause_reason = Column(String, nullable=True)
    pause_detail = Column(String, nullable=True)
    worked_seconds = Column(Float, nullable=True)
    worked_since = Column(DateTime, nullable=True)
    walk_turns   = Column(Integer, nullable=False, default=0)
    turns_base   = Column(Integer, nullable=False, default=0)
    wait         = Column(Text, nullable=True)


class LeadWorker(Base):
    """Worker chat a lead started."""
    __tablename__ = "lead_workers"

    id         = Column(String, primary_key=True)
    lead_id    = Column(String, ForeignKey("lead_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    owner      = Column(String, nullable=True)
    number     = Column(Integer, nullable=False, default=1)
    name       = Column(String, nullable=False, default="")
    step       = Column(Integer, nullable=True)
    step_ids   = Column(Text, nullable=True)
    reason     = Column(Text, nullable=True)
    goal       = Column(Text, nullable=False, default="")
    check      = Column(Text, nullable=True)
    brief      = Column(Text, nullable=True)
    persona    = Column(String, nullable=True)
    status     = Column(String, nullable=False, default="queued", index=True)
    last_line  = Column(Text, nullable=True)
    result     = Column(Text, nullable=True)
    messages   = Column(Text, nullable=True)
    request_json   = Column(Text, nullable=True)
    authority_json = Column(Text, nullable=True)
    outside    = Column(Boolean, nullable=False, default=False, server_default="0")
    read_only  = Column(Boolean, nullable=False, default=False, server_default="0")
    mode       = Column(String, nullable=True)
    scope      = Column(Text, nullable=True)
    talk       = Column(Text, nullable=True)
    waiting_lead = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)
    started_at = Column(DateTime, nullable=True)
    ended_at   = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=True, default=utcnow_naive, onupdate=utcnow_naive)


class LookoutDelivery(Base):
    """A Lookout card that reached the agent, and what the agent did next (src/lookout/effects.py)."""
    __tablename__ = "lookout_deliveries"

    id           = Column(String, primary_key=True)
    owner        = Column(String, nullable=False, default="", index=True)
    card_id      = Column(String, nullable=False, default="", index=True)
    note_id      = Column(String, nullable=False, default="")
    kind         = Column(String, nullable=False, default="")
    area         = Column(String, nullable=False, default="")
    how          = Column(String, nullable=False, default="")
    sender       = Column(String, nullable=False, default="")
    untrusted    = Column(Boolean, nullable=False, default=False, server_default="0")
    session_id   = Column(String, nullable=False, default="", index=True)
    round        = Column(Integer, nullable=True)
    turn_n       = Column(Integer, nullable=True)
    run_id       = Column(String, nullable=True)
    delivered_at = Column(DateTime, default=utcnow_naive, nullable=False, index=True)
    text         = Column(Text, nullable=False, default="")
    evidence     = Column(Text, nullable=True)
    message_id   = Column(String, nullable=True)
    settled_at   = Column(DateTime, nullable=True, index=True)
    response     = Column(String, nullable=True)
    reaction     = Column(Text, nullable=True)
    label        = Column(String, nullable=True)
    label_reason = Column(Text, nullable=True)
    compacted_at = Column(DateTime, nullable=True)
    size         = Column(Integer, nullable=False, default=0, server_default="0")


class LeadEvent(Base):
    """Event for the lead (worker finished / blocked / asked, user answer)."""
    __tablename__ = "lead_events"

    id        = Column(Integer, primary_key=True, autoincrement=True)
    lead_id   = Column(String, ForeignKey("lead_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    worker_id = Column(String, nullable=True)
    kind      = Column(String, nullable=False)
    text      = Column(Text, nullable=False, default="")
    delivered = Column(Boolean, nullable=False, default=False, server_default="0")
    at        = Column(DateTime, default=utcnow_naive, nullable=False)


class SeenMark(Base):
    """Seen service (core/seen.py). item_id "" = the list row (cutoff in seen_at)."""
    __tablename__ = "seen_marks"

    owner     = Column(String, primary_key=True, default="")
    list_key  = Column(String, primary_key=True)
    item_id   = Column(String, primary_key=True, default="")
    fp        = Column(String, nullable=False, default="")
    snap      = Column(Text, nullable=False, default="")
    seen_at   = Column(Float, nullable=False)
    viewed_at = Column(Float, nullable=True)


class DecisionSnooze(Base):
    """"Decide later" on a Needs-you item (core/snooze.py); keyed by source + item id."""
    __tablename__ = "decision_snoozes"

    owner     = Column(String, primary_key=True, default="")
    source    = Column(String, primary_key=True)
    item_id   = Column(String, primary_key=True)
    title     = Column(String, nullable=False, default="")
    until     = Column(Float, nullable=False, index=True)
    at        = Column(Float, nullable=False)


class ForgeIssueLink(Base):
    """Project task <-> Forgejo issue (src/integrations/forge_issues_sync.py). ``base`` = values as last synced
    (title / open / labels / due / body hash); ``unlinked_at`` = tombstone (task deleted: neither side is
    made again)."""
    __tablename__ = "forge_issue_links"

    id           = Column(String, primary_key=True)
    owner        = Column(String, nullable=False, default="", index=True)
    project_id   = Column(String, nullable=False, index=True)
    task_id      = Column(String, nullable=True, index=True)
    repo         = Column(String, nullable=False)
    number       = Column(Integer, nullable=False)
    base         = Column(Text, nullable=True)
    issue_updated = Column(String, nullable=True)
    unlinked_at  = Column(DateTime, nullable=True)
    created_at   = Column(DateTime, default=utcnow_naive, nullable=False)


class ActivityEvent(Base):
    """chat-side ending for Running > Activity (core/activity_log.py): helper, goal, plan, research, lead run."""
    __tablename__ = "activity_events"

    id         = Column(String, primary_key=True)
    owner      = Column(String, nullable=False, default="", index=True)
    kind       = Column(String, nullable=False)
    ref        = Column(String, nullable=False, default="")
    session_id = Column(String, nullable=True, index=True)
    project_id = Column(String, nullable=True)
    state      = Column(String, nullable=False)
    title      = Column(String, nullable=False, default="")
    detail     = Column(Text, nullable=False, default="")
    href       = Column(String, nullable=False, default="")
    at         = Column(Float, nullable=False, index=True)


def _migrate_email_account_default_invariant():
    """Dedupe legacy default accounts; install unique index."""
    dialect_name = engine.dialect.name
    index_ddl = _EMAIL_ACCOUNT_DEFAULT_INDEX_DDL.get(dialect_name)
    if index_ddl is None:
        logger.warning(
            "Email-account default uniqueness is not available for database "
            "dialect %s; mutations remain serialized but are not protected by "
            "a database constraint",
            dialect_name,
        )
        return

    try:
        with engine.begin() as conn:
            if not inspect(conn).has_table(EmailAccount.__tablename__):
                return
            default_rows = conn.execute(text("""
                SELECT id, owner
                FROM email_accounts
                WHERE is_default IS TRUE
                ORDER BY
                    COALESCE(owner, ''),
                    CASE WHEN created_at IS NULL THEN 1 ELSE 0 END,
                    created_at,
                    id
            """)).mappings()
            seen_owner_keys = set()
            duplicate_ids = []
            for row in default_rows:
                owner_key = row["owner"] or ""
                if owner_key in seen_owner_keys:
                    duplicate_ids.append(row["id"])
                else:
                    seen_owner_keys.add(owner_key)

            for account_id in duplicate_ids:
                conn.execute(
                    text("UPDATE email_accounts SET is_default = :value WHERE id = :id"),
                    {"value": False, "id": account_id},
                )
            conn.execute(text(index_ddl))

        if duplicate_ids:
            logger.warning(
                "Normalized %d duplicate default email account(s) before "
                "installing %s",
                len(duplicate_ids),
                _EMAIL_ACCOUNT_DEFAULT_INDEX,
            )
    except Exception:
        # fail startup: no constraint = race
        logger.exception("Failed to enforce the email-account default invariant")
        raise


def _migrate_m16_one_item_type():
    """Drop old native calendar events store; runs once on old shape."""
    try:
        with engine.connect() as conn:
            cols = [r[1] for r in conn.execute(text("PRAGMA table_info(calendar_events)"))]
            inv_cols = [r[1] for r in conn.execute(text("PRAGMA table_info(email_calendar_invitations)"))]
            old_event_cols = {"list_id", "origin", "importance", "caldav_sync_pending", "source_email_uid"}
            if not (set(cols) & old_event_cols) and not (inv_cols and "item_id" not in inv_cols):
                return
            for table in ("calendar_events", "calendar_task_links", "caldav_deleted_events",
                          "email_calendar_invitations"):
                conn.execute(text(f"DROP TABLE IF EXISTS {table}"))
            conn.execute(text("DELETE FROM calendars WHERE COALESCE(source, 'local') != 'caldav'"))
            conn.commit()
        logging.getLogger(__name__).info("Todo M16: native calendar events dropped (Outis items are tasks now)")
    except Exception as e:
        logging.getLogger(__name__).warning(f"M16 calendar events drop: {e}")


LEAD_LIMIT_TO_PAUSED_SQL = (
    "UPDATE lead_runs SET "
    "status = CASE WHEN {newest} THEN 'active' ELSE 'stopped' END, "
    "paused_at = CASE WHEN {newest} THEN COALESCE(ended_at, started_at) END, "
    "pause_reason = CASE WHEN {newest} THEN 'limit' END, "
    "pause_detail = CASE WHEN {newest} THEN (CASE WHEN reason LIKE '%turns%' THEN 'turns' ELSE 'hours' END) END, "
    "ended_at = CASE WHEN {newest} THEN NULL ELSE ended_at END "
    "WHERE status = 'limit'").format(newest=(
        "(NOT EXISTS (SELECT 1 FROM lead_runs o WHERE o.project_id = lead_runs.project_id "
        "AND (o.status = 'active' OR o.started_at > lead_runs.started_at)))"))


LATE_COLUMNS = (("sessions", "trashed_at", "DATETIME"),
                ("sessions", "trashed_from_archive", "BOOLEAN"),
                ("sessions", "archived_at", "DATETIME"),
                ("sessions", "harvested_at", "DATETIME"),
                ("sessions", "harvest_hash", "VARCHAR"),
                ("sessions", "last_prompt", "TEXT"),
                ("sessions", "outside_content", "TEXT"),
                ("sessions", "extracted_count", "INTEGER"),
                ("sessions", "tags", "TEXT"),
                ("documents", "tags", "TEXT"),
                ("notification_feed", "app", "BOOLEAN NOT NULL DEFAULT 0"),
                ("notification_feed", "data", "TEXT"),
                ("notification_feed", "read_at", "DATETIME"),
                ("notification_feed", "quiet", "BOOLEAN NOT NULL DEFAULT 0"),
                ("gallery_images", "caption", "TEXT DEFAULT ''"),
                ("gallery_images", "vault_path", "VARCHAR"),
                ("gallery_images", "source", "VARCHAR"),
                ("gallery_images", "caption_source", "VARCHAR"),
                ("gallery_images", "ocr_text", "TEXT"),
                ("gallery_images", "vision_read_at", "DATETIME"),
                ("calendar_events", "source_uid", "VARCHAR"),
                ("calendar_events", "tzid", "VARCHAR"),
                ("task_lists", "icon", "VARCHAR"),
                ("task_items", "draft_at", "DATETIME"),
                ("chat_plans", "pending_change", "TEXT"),
                ("chat_plans", "change_undo", "TEXT"),
                ("chat_plans", "notes", "TEXT"),
                ("chat_plans", "log", "TEXT"),
                ("chat_plans", "user_seen", "TEXT"),
                ("chat_plans", "verify", "TEXT"),
                ("chat_plans", "acceptance", "TEXT"),
                ("chat_plans", "persona", "TEXT"),
                ("research_sources", "image_url", "TEXT"),
                ("research_sources", "images_json", "TEXT"),
                ("chat_wakeups", "loop_k", "INTEGER"),
                ("chat_wakeups", "loop_n", "INTEGER"),
                ("memory_index", "bare", "BOOLEAN NOT NULL DEFAULT 0"),
                ("memory_index", "used", "INTEGER NOT NULL DEFAULT 0"),
                ("organise_harvest_marks", "attempts", "INTEGER NOT NULL DEFAULT 0"),
                ("organise_harvest_marks", "failed_hash", "VARCHAR"),
                ("organise_cards", "model_tags", "TEXT"),
                ("organise_cards", "model_entities", "TEXT"),
                ("chat_plans", "version", "INTEGER NOT NULL DEFAULT 0"),
                ("chat_plans", "edited_by", "VARCHAR"),
                ("chat_plans", "agent_seen", "INTEGER NOT NULL DEFAULT 0"),
                ("chat_plans", "untrusted", "BOOLEAN NOT NULL DEFAULT 0"),
                ("chat_plans", "note_id", "VARCHAR"),
                ("sessions", "tool_grants", "TEXT"),
                ("sessions", "plan_state", "VARCHAR"),
                ("document_versions", "source_msg", "VARCHAR"),
                ("pending_drafts", "turn_message_id", "VARCHAR"),
                ("projects", "kind", "VARCHAR"),
                ("lead_runs", "phase", "VARCHAR"),
                ("lead_runs", "brief", "TEXT"),
                ("lead_runs", "continued", "INTEGER NOT NULL DEFAULT 0"),
                ("lead_runs", "counted_from", "DATETIME"),
                ("lead_runs", "chats_base", "INTEGER NOT NULL DEFAULT 0"),
                ("lead_runs", "ended_live", "TEXT"),
                ("lead_runs", "history", "TEXT"),
                ("lead_runs", "paused_at", "DATETIME"),
                ("lead_runs", "pause_reason", "VARCHAR"),
                ("lead_runs", "pause_detail", "VARCHAR"),
                ("lead_runs", "worked_seconds", "FLOAT"),
                ("lead_runs", "worked_since", "DATETIME"),
                ("lead_runs", "walk_turns", "INTEGER NOT NULL DEFAULT 0"),
                ("lead_runs", "turns_base", "INTEGER NOT NULL DEFAULT 0"),
                ("chat_goals", "wait", "TEXT"),
                ("lead_runs", "wait", "TEXT"),
                ("lead_workers", "step_ids", "TEXT"),
                ("lead_workers", "reason", "TEXT"),
                ("lead_workers", "updated_at", "DATETIME"),
                ("projects", "overview_seen_at", "DATETIME"),
                ("projects", "worker_mode", "VARCHAR"),
                ("projects", "slice", "TEXT"),
                ("lead_workers", "read_only", "BOOLEAN NOT NULL DEFAULT 0"),
                ("lead_workers", "scope", "TEXT"),
                ("lead_workers", "talk", "TEXT"),
                ("lead_workers", "waiting_lead", "DATETIME"),
                ("lead_workers", "mode", "VARCHAR"),
                ("chat_helpers", "mode", "VARCHAR"),
                ("vault_pages", "unconfirmed", "INTEGER NOT NULL DEFAULT 0"),
                ("vault_pages", "open_items", "TEXT"),
                ("task_items", "wiki_link", "TEXT"),
                ("task_lists", "local_only", "BOOLEAN NOT NULL DEFAULT 0"),
                ("task_items", "mirror", "BOOLEAN"),
                ("task_items", "mirror_list", "VARCHAR"),
                ("task_items", "outis_meta", "TEXT"),
                ("task_items", "timeline_link", "TEXT"),
                ("task_items", "pinned_at", "DATETIME"),
                ("projects", "review_walk", "TEXT"),
                ("projects", "code", "TEXT"),
                ("projects", "sections", "TEXT"),
                ("projects", "nav", "TEXT"),
                ("projects", "stage", "VARCHAR"),
                ("projects", "wiki_folder", "VARCHAR"),
                ("projects", "marks", "TEXT"),
                ("automations", "is_draft", "BOOLEAN NOT NULL DEFAULT 0"),
                ("automations", "keep_runs", "INTEGER"),
                ("automations", "task_filter", "VARCHAR"),
                ("automations", "format_guide", "VARCHAR"),
                ("automations", "alert_after_failures", "INTEGER"),
                ("automations", "mute_until", "DATETIME"),
                ("automations", "mute_until_success", "BOOLEAN"),
                ("automations", "unreachable_since", "DATETIME"),
                ("automations", "trigger_window", "TEXT"),
                ("automations", "trigger_offset", "INTEGER"),
                ("automations", "trigger_expect", "TEXT"),
                ("automations", "expect_state", "TEXT"),
                ("automations", "run_mode", "VARCHAR"),
                ("automations", "trigger_batch", "TEXT"),
                ("automations", "self_check", "BOOLEAN"),
                ("automations", "output_checks", "TEXT"),
                ("automations", "no_repeats", "BOOLEAN"),
                ("automations", "reported_items", "TEXT"),
                ("automation_runs", "dry_run", "BOOLEAN"),
                ("automation_runs", "replay_of", "VARCHAR"),
                ("automation_runs", "trigger_input", "TEXT"),
                ("automations", "lessons", "TEXT"),
                ("automations", "lessons_rejected", "TEXT"),
                ("automations", "version", "INTEGER"),
                ("automation_runs", "version", "INTEGER"),
                ("automations", "gather_context", "BOOLEAN"),
                ("automations", "reply_note", "VARCHAR"),
                ("automations", "since_viewed", "BOOLEAN"),
                ("automations", "overnight", "BOOLEAN"),
                ("automations", "trigger_folder", "TEXT"),
                ("seen_marks", "viewed_at", "FLOAT"),
                ("entity_rel_index", "since", "VARCHAR"),
                ("entity_rel_index", "until", "VARCHAR"),
                ("entity_provenance", "note", "TEXT"),
                ("knowledge_uses", "cost", "INTEGER"),
                ("gallery_images", "origin", "VARCHAR"),
                ("gallery_images", "animated", "BOOLEAN"),
                ("gallery_images", "album_pos", "INTEGER"),
                ("gallery_albums", "sort", "VARCHAR"),
                ("gallery_albums", "folder", "VARCHAR"),
                ("user_messages", "attachments", "TEXT"),
                ("user_messages", "questions", "TEXT"),
                ("user_messages", "answers", "TEXT"),
                ("user_messages", "answered_at", "DATETIME"))


def _migrate_add_late_columns():
    """Later columns on deployed tables (added / dropped); guarded ALTERs."""
    late = LATE_COLUMNS
    dropped = (("memory_index", "pinned"),)
    renamed = (("lead_runs", "max_workers", "max_chats"),)
    on_add = {("calendar_events", "source_uid"): "UPDATE calendar_events SET source_uid = uid",
              ("lead_runs", "walk_turns"): LEAD_LIMIT_TO_PAUSED_SQL}
    indexes = (("gallery_images", "CREATE INDEX IF NOT EXISTS ix_gallery_images_vault_path ON gallery_images (vault_path)"),
               ("gallery_images", "CREATE INDEX IF NOT EXISTS ix_gallery_images_origin ON gallery_images (origin)"),
               ("gallery_images", "CREATE INDEX IF NOT EXISTS ix_gallery_images_hash_source "
                                  "ON gallery_images (file_hash, source, is_active)"),
               ("calendar_events", "CREATE INDEX IF NOT EXISTS ix_calendar_events_cal_source_uid "
                                   "ON calendar_events (calendar_id, source_uid)"))
    # bound engine (never a path cut from DATABASE_URL); one PRAGMA per table; one table's failure skips only
    # it
    cols: dict = {}

    def _cols(conn, table):
        if table not in cols:
            cols[table] = [r[1] for r in conn.execute(text(f"PRAGMA table_info({table})"))]
        return cols[table]

    def _step(conn, label, fn):
        try:
            fn()
            conn.commit()
        except Exception as e:
            conn.rollback()
            logging.getLogger(__name__).warning(f"late columns migration ({label}): {e}")

    try:
        with engine.connect() as conn:
            for table, old, new in renamed:
                def _rename(table=table, old=old, new=new):
                    have = _cols(conn, table)
                    if old in have and new not in have:
                        conn.execute(text(f"ALTER TABLE {table} RENAME COLUMN {old} TO {new}"))
                        cols.pop(table, None)
                _step(conn, table, _rename)
            for table, col_name, col_def in late:
                def _add(table=table, col_name=col_name, col_def=col_def):
                    have = _cols(conn, table)
                    if have and col_name not in have:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}"))
                        have.append(col_name)
                        if (table, col_name) in on_add:
                            conn.execute(text(on_add[(table, col_name)]))
                _step(conn, f"{table}.{col_name}", _add)
            for table, col_name in dropped:
                def _drop(table=table, col_name=col_name):
                    have = _cols(conn, table)
                    if col_name in have:
                        conn.execute(text(f"ALTER TABLE {table} DROP COLUMN {col_name}"))
                        have.remove(col_name)
                _step(conn, f"{table}.{col_name}", _drop)
            for table, sql in indexes:
                _step(conn, table, lambda table=table, sql=sql: _cols(conn, table) and conn.execute(text(sql)))
    except Exception as e:
        logging.getLogger(__name__).warning(f"late columns migration: {e}")


def backfill_document_search_text(batch: int = 200, limit: Optional[int] = None) -> int:
    """Fill missing search_text; returns rows filled."""
    from core.document_text import visible_text
    done = 0
    while True:
        with SessionLocal() as db:
            try:
                rows = (db.query(Document.id, Document.current_content)
                        .filter(Document.search_text.is_(None)).limit(batch).all())
                db.rollback()
                if not rows:
                    return done
                texts = [(doc_id, visible_text(content or "")) for doc_id, content in rows]
                for doc_id, text in texts:
                    db.query(Document).filter(Document.id == doc_id, Document.search_text.is_(None)).update(
                        {Document.search_text: text}, synchronize_session=False)
                db.commit()
                done += len(rows)
                if limit is not None and done >= limit:
                    return done
            except Exception as e:
                db.rollback()
                logging.getLogger(__name__).warning(f"document search_text backfill: {e}")
                return done


def _legacy_automation_settings() -> Optional[dict]:
    """settings.json when it still holds pre-rename task_* automation keys, else None."""
    from src.constants import LEGACY_AUTOMATION_SETTING_KEYS
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return None
    if isinstance(saved, dict) and any(k in saved for k in LEGACY_AUTOMATION_SETTING_KEYS):
        return saved
    return None


def _purge_legacy_automation_store():
    """Drop pre-rename automation tables (and tables with old task_* columns), files and settings keys;
    app.db / settings.json copied to DB_PURGE_BACKUPS_DIR first."""
    from core.atomic_io import atomic_write_json
    from src.constants import (DB_PURGE_BACKUPS_DIR, LEGACY_AUTOMATION_COLUMNS, LEGACY_AUTOMATION_FILES,
                               LEGACY_AUTOMATION_SETTING_KEYS, LEGACY_AUTOMATION_TABLES)
    log = logging.getLogger(__name__)
    try:
        with engine.connect() as conn:
            found = [t for t in LEGACY_AUTOMATION_TABLES
                     if conn.execute(text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:n"),
                                     {"n": t}).first()]
            found += [t for t, col in LEGACY_AUTOMATION_COLUMNS.items()
                      if any(r[1] == col for r in conn.execute(text(f'PRAGMA table_info("{t}")')))]
    except Exception as e:
        log.warning(f"Legacy automation tables check: {e}")
        return
    files = [os.path.join(DATA_DIR, f) for f in LEGACY_AUTOMATION_FILES if os.path.isfile(os.path.join(DATA_DIR, f))]
    settings = _legacy_automation_settings()
    if not found and not files and settings is None:
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(DB_PURGE_BACKUPS_DIR, stamp)
    db_path = _sqlite_db_path(engine.url)
    try:
        if (found and db_path) or files or settings is not None:
            os.makedirs(dest, exist_ok=True)
        if found and db_path:
            raw = engine.raw_connection()
            try:
                out = sqlite3.connect(os.path.join(dest, "app.db"))
                try:
                    raw.driver_connection.backup(out)
                finally:
                    out.close()
            finally:
                raw.close()
            safe_chmod(os.path.join(dest, "app.db"), 0o600)
        if settings is not None:
            atomic_write_json(os.path.join(dest, "settings.json"), settings, indent=2, mode=0o600)
        for f in files:
            os.replace(f, os.path.join(dest, os.path.basename(f)))
    except Exception as e:
        log.error(f"Legacy automation store kept, backup to {dest} failed: {e}")
        return
    if found:
        with engine.connect() as conn:
            conn.execute(text("PRAGMA foreign_keys=OFF"))
            for t in found:
                conn.execute(text(f"DROP TABLE IF EXISTS {t}"))
            conn.commit()
            conn.execute(text("PRAGMA foreign_keys=ON"))
    if settings is not None:
        atomic_write_json(SETTINGS_FILE, {k: v for k, v in settings.items()
                                          if k not in LEGACY_AUTOMATION_SETTING_KEYS}, indent=2)
    log.warning(f"Old automations purged (tables {', '.join(found) or '-'}, {len(files)} file(s), "
                f"settings keys {'dropped' if settings is not None else '-'}); copy in {dest}")


def _refuse_foreign_database():
    """Chats table Outis can't use (Odysseus data): stop before anything is changed."""
    with engine.connect() as conn:
        have = {r[1] for r in conn.execute(text("PRAGMA table_info(sessions)"))}
    late = {col for table, col, _ in LATE_COLUMNS if table == "sessions"}
    missing = {c.name for c in Session.__table__.columns} - have - late
    if have and missing:
        raise SystemExit(
            "This data folder was made by Odysseus or a version Outis can't open.\n"
            "The database was not changed. Start Outis with an empty data folder.\n"
            f"Missing in the chats table: {', '.join(sorted(missing))}")


def init_db():
    """Create all tables; call at startup."""
    _refuse_foreign_database()
    _purge_legacy_automation_store()
    _migrate_m16_one_item_type()
    Base.metadata.create_all(bind=engine)
    # Lock DB file + WAL/journal to 0o600; must stay after create_all.
    db_path = _sqlite_db_path(engine.url)
    if db_path is not None:
        if not safe_chmod(db_path, 0o600) and not IS_WINDOWS:
            logger.warning(
                "Could not restrict %s to 0o600; it holds secrets and may be "
                "world-readable. Check filesystem permissions and ownership.",
                db_path,
            )
        for suffix in _SQLITE_EXTRA_FILES:
            extra = db_path + suffix
            if (
                os.path.exists(extra)
                and not safe_chmod(extra, 0o600)
                and not IS_WINDOWS
            ):
                logger.warning(
                    "Could not restrict %s to 0o600; it may expose DB pages.",
                    extra,
                )
    _migrate_assign_legacy_owner()
    _migrate_add_late_columns()
    _migrate_email_account_default_invariant()
    _migrate_chat_messages_fts()
    _migrate_vault_link_target_indexes()
    _migrate_encrypt_email_passwords()
    _migrate_encrypt_signatures()
    _migrate_encrypt_endpoint_keys()
    purge_session_secret_headers()
    _seal_webhook_secrets()
    _optimize_query_planner()


def _optimize_query_planner():
    """Bounded ANALYZE (``PRAGMA optimize``) at start: without table stats SQLite guessed index choice (the
    Gallery's duplicate probe scanned every image per image). ~15 ms on a 300 MB DB."""
    if not DATABASE_URL.startswith("sqlite"):
        return
    try:
        with engine.begin() as conn:
            conn.execute(text("PRAGMA analysis_limit=400"))
            conn.execute(text("PRAGMA optimize=0x10002"))
    except Exception as e:
        logging.getLogger(__name__).warning(f"query planner stats not refreshed: {e}")


def _migrate_vault_link_target_indexes():
    """Expression indexes for ``lower(target)`` / ``lower(trim(target))`` link lookups (MOC backlinks, "also linked
    by name"); they scanned every link per page view / memory add."""
    if not DATABASE_URL.startswith("sqlite"):
        return
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_vault_links_target_lower ON vault_links (lower(target))"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_vault_links_target_lower_trim "
                              "ON vault_links (lower(trim(target)))"))
    except Exception as e:
        logging.getLogger(__name__).warning(f"vault_links target indexes not made: {e}")


def _migrate_chat_messages_fts():
    """Create and backfill session transcript FTS index (SQLite)."""
    if not DATABASE_URL.startswith("sqlite"):
        return

    db_path = DATABASE_URL.replace("sqlite:///", "")
    if db_path == ":memory:":
        return
    from src.constants import CHAT_SEARCH_MEDIA_PLACEHOLDER
    conn = None
    try:
        conn = sqlite3.connect(db_path)
        fts_content_expr_new = (
            "CASE WHEN instr(COALESCE(new.content, ''), ';base64,') > 0 "
            "OR instr(COALESCE(new.content, ''), 'data:image/') > 0 "
            "OR instr(COALESCE(new.content, ''), 'data:audio/') > 0 "
            f"THEN '{CHAT_SEARCH_MEDIA_PLACEHOLDER}' "
            "ELSE COALESCE(new.content, '') END"
        )
        fts_content_expr_cm = (
            "CASE WHEN instr(COALESCE(cm.content, ''), ';base64,') > 0 "
            "OR instr(COALESCE(cm.content, ''), 'data:image/') > 0 "
            "OR instr(COALESCE(cm.content, ''), 'data:audio/') > 0 "
            f"THEN '{CHAT_SEARCH_MEDIA_PLACEHOLDER}' "
            "ELSE COALESCE(cm.content, '') END"
        )
        try:
            conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp._outis_fts5_probe USING fts5(content)")
            conn.execute("DROP TABLE IF EXISTS temp._outis_fts5_probe")
        except Exception as e:
            logging.getLogger(__name__).warning(f"chat_messages FTS migration skipped; FTS5 unavailable: {e}")
            return

        had_map = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='chat_messages_fts_map'").fetchone()
        from src.constants import CHAT_TRIGRAM_TABLE as trgm
        had_trgm = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (trgm,)).fetchone()
        try:
            conn.execute(f"CREATE VIRTUAL TABLE IF NOT EXISTS {trgm} USING fts5("
                         "content, tokenize='trigram', content='', contentless_delete=1, detail=none)")
            use_trgm = True
        except Exception as e:
            logging.getLogger(__name__).info(f"chat_messages trigram index skipped: {e}")
            use_trgm = False
        rid_new = "(SELECT rid FROM chat_messages_fts_map WHERE message_id = new.id)"
        rid_old = "(SELECT rid FROM chat_messages_fts_map WHERE message_id = old.id)"
        trgm_add = (f"INSERT INTO {trgm}(rowid, content) VALUES ({rid_new}, {fts_content_expr_new});"
                    if use_trgm else "")
        trgm_drop = f"DELETE FROM {trgm} WHERE rowid = {rid_old};" if use_trgm else ""
        conn.executescript(
            f"""
            CREATE VIRTUAL TABLE IF NOT EXISTS chat_messages_fts USING fts5(
                content,
                message_id UNINDEXED,
                session_id UNINDEXED,
                role UNINDEXED
            );
            CREATE TABLE IF NOT EXISTS chat_messages_fts_map (
                message_id TEXT PRIMARY KEY,
                rid INTEGER NOT NULL
            ) WITHOUT ROWID;

            DROP TRIGGER IF EXISTS chat_messages_fts_ai;
            DROP TRIGGER IF EXISTS chat_messages_fts_ad;
            DROP TRIGGER IF EXISTS chat_messages_fts_au;

            CREATE TRIGGER IF NOT EXISTS chat_messages_fts_ai
            AFTER INSERT ON chat_messages BEGIN
                INSERT INTO chat_messages_fts(content, message_id, session_id, role)
                VALUES ({fts_content_expr_new}, new.id, new.session_id, new.role);
                INSERT OR REPLACE INTO chat_messages_fts_map(message_id, rid) VALUES (new.id, last_insert_rowid());
                {trgm_add}
            END;

            CREATE TRIGGER IF NOT EXISTS chat_messages_fts_ad
            AFTER DELETE ON chat_messages BEGIN
                {trgm_drop}
                DELETE FROM chat_messages_fts
                 WHERE rowid = (SELECT rid FROM chat_messages_fts_map WHERE message_id = old.id);
                DELETE FROM chat_messages_fts_map WHERE message_id = old.id;
            END;

            CREATE TRIGGER IF NOT EXISTS chat_messages_fts_au
            AFTER UPDATE OF content, session_id, role, id ON chat_messages BEGIN
                {trgm_drop}
                DELETE FROM chat_messages_fts
                 WHERE rowid = (SELECT rid FROM chat_messages_fts_map WHERE message_id = old.id);
                DELETE FROM chat_messages_fts_map WHERE message_id = old.id;
                INSERT INTO chat_messages_fts(content, message_id, session_id, role)
                VALUES ({fts_content_expr_new}, new.id, new.session_id, new.role);
                INSERT OR REPLACE INTO chat_messages_fts_map(message_id, rid) VALUES (new.id, last_insert_rowid());
                {trgm_add}
            END;
            """
        )
        chat_count = conn.execute("SELECT COUNT(*) FROM chat_messages").fetchone()[0]
        map_count = conn.execute("SELECT COUNT(*) FROM chat_messages_fts_map").fetchone()[0]
        fts_count = conn.execute("SELECT COUNT(*) FROM chat_messages_fts").fetchone()[0]
        rebuilt = not had_map or not (chat_count == map_count == fts_count)
        if rebuilt:
            conn.execute("DELETE FROM chat_messages_fts")
            conn.execute("DELETE FROM chat_messages_fts_map")
            conn.execute(
                f"""
                INSERT INTO chat_messages_fts(rowid, content, message_id, session_id, role)
                SELECT cm.rowid, {fts_content_expr_cm}, cm.id, cm.session_id, cm.role
                FROM chat_messages cm
                """
            )
            conn.execute("INSERT INTO chat_messages_fts_map(message_id, rid) SELECT id, rowid FROM chat_messages")
        if use_trgm and (rebuilt or not had_trgm
                         or conn.execute(f"SELECT COUNT(*) FROM {trgm}").fetchone()[0] != chat_count):
            conn.execute(f"DELETE FROM {trgm}")
            conn.execute(
                f"""
                INSERT INTO {trgm}(rowid, content)
                SELECT m.rid, {fts_content_expr_cm}
                FROM chat_messages cm JOIN chat_messages_fts_map m ON m.message_id = cm.id
                """
            )
        _scrub_legacy_chat_message_fts_media(conn)
        conn.commit()
    except Exception as e:
        logging.getLogger(__name__).warning(f"chat_messages FTS migration failed: {e}")
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _scrub_legacy_chat_message_fts_media(conn) -> None:
    """Indexed inline-media rows to searchable text only (rows still holding the trigger's placeholder)."""
    try:
        from core.attachment_refs import search_index_text
        from src.constants import CHAT_SEARCH_MEDIA_PLACEHOLDER
    except Exception as e:
        logging.getLogger(__name__).warning(f"chat_messages FTS media scrub skipped: {e}")
        return

    try:
        phrase = '"' + CHAT_SEARCH_MEDIA_PLACEHOLDER.replace('"', '""') + '"'
        rows = conn.execute(
            """
            SELECT f.rowid, cm.content
            FROM chat_messages_fts f
            JOIN chat_messages cm ON cm.id = f.message_id
            JOIN chat_messages_fts_map m ON m.message_id = cm.id AND m.rid = f.rowid
            WHERE chat_messages_fts MATCH ?
              AND f.content = ?
              AND (instr(COALESCE(cm.content, ''), ';base64,') > 0
               OR instr(COALESCE(cm.content, ''), 'data:image/') > 0
               OR instr(COALESCE(cm.content, ''), 'data:audio/') > 0)
            """, (phrase, CHAT_SEARCH_MEDIA_PLACEHOLDER)
        ).fetchall()
        for rid, content in rows:
            conn.execute("UPDATE chat_messages_fts SET content = ? WHERE rowid = ?",
                         (search_index_text(content), rid))
    except Exception as e:
        logging.getLogger(__name__).warning(f"chat_messages FTS media scrub failed: {e}")


def purge_session_secret_headers() -> int:
    """Strip credential headers stored on session rows (raw column text, so rows written before ``PublicHeaders``
    are rewritten). Idempotent; never logs a value. Returns rows rewritten."""
    import json as _json
    from core.secret_storage import public_headers
    rewritten = 0
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT id, headers FROM sessions WHERE headers IS NOT NULL")).fetchall()
            for rid, raw in rows:
                kept = public_headers(raw)
                try:
                    before = _json.loads(raw) if isinstance(raw, str) else raw
                except (TypeError, ValueError):
                    before = None
                if before == kept:
                    continue
                conn.execute(text("UPDATE sessions SET headers = :h WHERE id = :id"),
                             {"h": _json.dumps(kept), "id": rid})
                rewritten += 1
            if rewritten:
                conn.commit()
                logger.info("Removed stored credential headers from %d session row(s)", rewritten)
    except Exception as e:
        logger.warning("Session header purge skipped: %s", type(e).__name__)
    return rewritten


def _seal_webhook_secrets() -> None:
    """Plaintext automation webhook tokens get encrypted in place (callers keep their URL). Outgoing webhook keys
    without the ``enc:`` prefix came from the old separate key file, unreadable here: the key is dropped and
    the webhook switched off (never sends unsigned); the user makes it again. Idempotent."""
    try:
        from core.secret_storage import encrypt, is_encrypted
        with engine.connect() as conn:
            sealed = 0
            for rid, token in conn.execute(text(
                    "SELECT id, webhook_token FROM automations WHERE webhook_token IS NOT NULL")).fetchall():
                if token and not is_encrypted(token):
                    conn.execute(text("UPDATE automations SET webhook_token = :t WHERE id = :id"),
                                 {"t": encrypt(token), "id": rid})
                    sealed += 1
            dropped = 0
            for rid, secret in conn.execute(text(
                    "SELECT id, secret FROM webhooks WHERE secret IS NOT NULL AND secret != ''")).fetchall():
                if not is_encrypted(secret):
                    conn.execute(text("UPDATE webhooks SET secret = NULL, is_active = 0, last_error = :e "
                                      "WHERE id = :id"),
                                 {"e": "Signing secret unreadable after an update; make this webhook again",
                                  "id": rid})
                    dropped += 1
            if sealed or dropped:
                conn.commit()
                logger.info("Webhook secrets: %d token(s) encrypted, %d unreadable signing key(s) dropped",
                            sealed, dropped)
    except Exception as e:
        logger.warning("Webhook secret sealing skipped: %s", type(e).__name__)


def _migrate_encrypt_endpoint_keys():
    """Encrypt plaintext endpoint API keys. Idempotent."""
    try:
        from core.secret_storage import encrypt, is_encrypted
    except Exception as e:
        logger.warning(f"secret_storage import failed; skipping endpoint-key migration: {e}")
        return
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT id, api_key FROM model_endpoints")).fetchall()
            migrated = 0
            for rid, key in rows:
                if key and not is_encrypted(key):
                    conn.execute(text("UPDATE model_endpoints SET api_key = :k WHERE id = :id"),
                                 {"k": encrypt(key), "id": rid})
                    migrated += 1
            if migrated:
                conn.commit()
                logger.info(f"Encrypted plaintext API key on {migrated} endpoint row(s)")
    except Exception as e:
        logger.warning(f"Endpoint-key encryption migration skipped: {e}")


def _migrate_encrypt_signatures():
    """Encrypt plaintext signatures. Idempotent."""
    try:
        from core.secret_storage import encrypt, is_encrypted
    except Exception as e:
        logger.warning(f"secret_storage import failed; skipping signature migration: {e}")
        return
    try:
        with engine.connect() as conn:
            rows = conn.execute(text(
                "SELECT id, data_png, svg FROM signatures"
            )).fetchall()
            migrated = 0
            for rid, data_png, svg in rows:
                updates = {}
                if data_png and not is_encrypted(data_png):
                    updates["data_png"] = encrypt(data_png)
                if svg and not is_encrypted(svg):
                    updates["svg"] = encrypt(svg)
                if updates:
                    sets = ", ".join(f"{k} = :{k}" for k in updates)
                    conn.execute(text(f"UPDATE signatures SET {sets} WHERE id = :id"), {**updates, "id": rid})
                    migrated += 1
            if migrated:
                conn.commit()
                logger.info(f"Encrypted plaintext signature(s) on {migrated} row(s)")
    except Exception as e:
        logger.warning(f"Signature encryption migration skipped: {e}")


def _migrate_encrypt_email_passwords():
    """Encrypt plaintext IMAP/SMTP passwords. Idempotent."""
    try:
        from core.secret_storage import encrypt, is_encrypted
    except Exception as e:
        logger.warning(f"secret_storage import failed; skipping password migration: {e}")
        return
    try:
        with engine.connect() as conn:
            rows = conn.execute(text(
                "SELECT id, imap_password, smtp_password FROM email_accounts"
            )).fetchall()
            migrated = 0
            for row in rows:
                rid, imap_pw, smtp_pw = row
                updates = {}
                if imap_pw and not is_encrypted(imap_pw):
                    updates["imap_password"] = encrypt(imap_pw)
                if smtp_pw and not is_encrypted(smtp_pw):
                    updates["smtp_password"] = encrypt(smtp_pw)
                if updates:
                    sets = ", ".join(f"{k} = :{k}" for k in updates)
                    params = {**updates, "id": rid}
                    conn.execute(text(f"UPDATE email_accounts SET {sets} WHERE id = :id"), params)
                    migrated += 1
            if migrated:
                conn.commit()
                logger.info(f"Encrypted plaintext passwords on {migrated} email account row(s)")
    except Exception as e:
        logger.warning(f"Password migration failed (will retry next start): {e}")


def get_db():
    """FastAPI dependency: DB session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

from contextlib import contextmanager
from typing import Generator

@contextmanager
def get_db_session() -> Generator:
    """DB session context manager."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

def bulk_insert_messages(session_id: str, messages: list):
    """Bulk insert messages."""
    with get_db_session() as db:
        db.bulk_insert_mappings(
            ChatMessage,
            [
                {
                    'session_id': session_id,
                    'role': msg['role'],
                    'content': msg['content'],
                    'timestamp': utcnow_naive()
                }
                for msg in messages
            ]
        )

def get_session_stats():
    """Database statistics."""
    with get_db_session() as db:
        stats = {
            'total_sessions': db.query(Session).count(),
            'active_sessions': db.query(Session).filter(Session.archived == False).count(),
            'archived_sessions': db.query(Session).filter(Session.archived == True).count(),
            'total_messages': db.query(ChatMessage).count(),
            'total_memories': db.query(Memory).count()
        }
        return stats

def get_detailed_stats():
    """Stats plus DB file size."""
    stats = get_session_stats()
    
    db_size_mb = 0.0
    if "sqlite" in DATABASE_URL:
        db_path = DATABASE_URL.replace("sqlite:///", "")
        if not os.path.isabs(db_path):
            db_path = os.path.abspath(db_path)
        
        if os.path.exists(db_path):
            db_size = os.path.getsize(db_path)
            db_size_mb = round(db_size / (1024 * 1024), 2)
    
    stats['database_size_mb'] = db_size_mb
    return stats

def update_session_last_accessed(session_id: str):
    with get_db_session() as db:
        db_session = db.query(Session).filter(Session.id == session_id).first()
        if db_session:
            db_session.last_accessed = utcnow_naive()
            db.commit()
            return True
    return False

def get_session_mode(session_id: str):
    """Persisted session `mode`, or None. Never raises."""
    try:
        with get_db_session() as db:
            return db.query(Session.mode).filter(Session.id == session_id).scalar()
    except Exception:
        logger.warning("Failed to read mode for session %s", session_id)
        return None

def set_session_mode(session_id: str, mode: str) -> bool:
    """Persist session `mode`; never raises, returns success."""
    try:
        with get_db_session() as db:
            db.query(Session).filter(Session.id == session_id).update({"mode": mode})
        return True
    except Exception:
        logger.warning("Failed to persist mode %r for session %s", mode, session_id)
        return False

def get_session_by_id(session_id: str):
    with get_db_session() as db:
        return db.query(Session).filter(Session.id == session_id).first()

def get_upcoming_dated_tasks(owner, horizon_days: int = 60, limit: int = 40):
    """owner's upcoming open dated tasks {id, title, start}, soonest first."""
    from datetime import timedelta
    now = utcnow_naive()
    horizon = now + timedelta(days=horizon_days)
    with get_db_session() as db:
        rows = db.query(TaskItem).filter(
            TaskItem.owner == (owner or ""), TaskItem.status == 0, TaskItem.deleted_at.is_(None),
            TaskItem.kind != "note", TaskItem.draft_at.is_(None),
        ).all()
        dated = []
        for r in rows:
            moment = r.start_at or r.due_at
            if moment is not None and now - timedelta(days=1) <= moment <= horizon:
                dated.append((moment, r))
        dated.sort(key=lambda pair: pair[0])
        return [{"id": r.id, "title": r.title or "", "start": moment.isoformat() + "Z"}
                for moment, r in dated[:limit]]

init_db()

