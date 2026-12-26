"""per-file vault history (agent writes unapproved)."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from starlette.requests import Request

logger = logging.getLogger(__name__)

AUTHORS = ("user", "agent", "external", "system", "improve")
_ACTOR: ContextVar[Optional[Dict[str, Any]]] = ContextVar("vault_history_actor", default=None)
_RUN_JOB: ContextVar[Optional[str]] = ContextVar("vault_history_run_job", default=None)
_DB_LOCK = threading.RLock()
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_last_prune = 0.0
_SCHEMA_VERSION = 5

_SCHEMA = """
CREATE TABLE IF NOT EXISTS vault_versions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_dir TEXT NOT NULL,
    owner     TEXT,
    page_id   TEXT NOT NULL,
    path      TEXT,
    prev_path TEXT,
    ts        REAL NOT NULL,
    author    TEXT NOT NULL,
    session   TEXT,
    job       TEXT,
    reason    TEXT,
    op        TEXT NOT NULL,
    hash      TEXT,
    size      INTEGER,
    blob      TEXT,
    trust     TEXT,
    added     INTEGER,
    removed   INTEGER,
    internal  INTEGER,
    kind      TEXT
);
CREATE INDEX IF NOT EXISTS ix_vault_versions_page ON vault_versions (owner_dir, page_id, id);
CREATE INDEX IF NOT EXISTS ix_vault_versions_job ON vault_versions (owner_dir, job);
CREATE INDEX IF NOT EXISTS ix_vault_versions_session ON vault_versions (owner_dir, session);
CREATE INDEX IF NOT EXISTS ix_vault_versions_hash ON vault_versions (owner_dir, hash);
CREATE TABLE IF NOT EXISTS vault_undos (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_dir TEXT NOT NULL,
    job       TEXT NOT NULL,
    ts        REAL NOT NULL,
    undone    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_vault_undos_ts ON vault_undos (owner_dir, ts);
CREATE TABLE IF NOT EXISTS vault_media (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_dir TEXT NOT NULL,
    path      TEXT NOT NULL,
    ts        REAL NOT NULL,
    author    TEXT NOT NULL,
    session   TEXT,
    job       TEXT,
    hash      TEXT,
    trust     TEXT,
    undone    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_vault_media_job ON vault_media (owner_dir, job);
CREATE TABLE IF NOT EXISTS vault_job_docs (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_dir TEXT NOT NULL,
    job       TEXT NOT NULL,
    doc_id    TEXT NOT NULL,
    ts        REAL NOT NULL,
    author    TEXT NOT NULL,
    session   TEXT,
    undone    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_vault_job_docs_job ON vault_job_docs (owner_dir, job);
CREATE TABLE IF NOT EXISTS vault_file_ops (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_dir TEXT NOT NULL,
    op        TEXT NOT NULL,
    src       TEXT NOT NULL,
    dest      TEXT NOT NULL,
    page_id   TEXT,
    hash      TEXT,
    ts        REAL NOT NULL,
    author    TEXT NOT NULL,
    session   TEXT,
    job       TEXT,
    undone    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_vault_file_ops_job ON vault_file_ops (owner_dir, job);
CREATE INDEX IF NOT EXISTS ix_vault_file_ops_page ON vault_file_ops (owner_dir, page_id);
"""


class HistoryError(Exception):
    """History request refused (unknown version, generated page, ...)."""


# ── who is writing ────────────────────────────────────────────────────────

@contextmanager
def actor(author: str, *, session: Optional[str] = None, job: Optional[str] = None,
          reason: Optional[str] = None, op: Optional[str] = None, trust: Optional[str] = None):
    """Attribute vault writes in block. ``trust`` pins level."""
    if author not in AUTHORS:
        raise ValueError(f"unknown author {author!r}")
    token = _ACTOR.set({"author": author, "session": session, "job": job, "reason": reason, "op": op,
                        "trust": trust})
    try:
        yield
    finally:
        _ACTOR.reset(token)


@contextmanager
def with_reason(reason: str):
    """Keep the author, mark writes in block with ``reason`` (shown in the page's history)."""
    token = _ACTOR.set({**current(), "reason": reason})
    try:
        yield
    finally:
        _ACTOR.reset(token)


@contextmanager
def bookkeeping(kind: str):
    """Writes in block are upkeep (``kind`` in C.VAULT_BOOKKEEPING_KINDS: summary, link, tag, timeline index
    rewrites): kept in history, never news (seen lists, live pings). Keeps the author."""
    token = _ACTOR.set({**current(), "kind": kind})
    try:
        yield
    finally:
        _ACTOR.reset(token)


def bookkeeping_kind() -> Optional[str]:
    """Kind of the ``bookkeeping`` block this code runs in, else None."""
    return (_ACTOR.get() or {}).get("kind") or None


def bookkeeping_hash(page_id: Any) -> Optional[str]:
    """File hash of ``page_id``'s latest bookkeeping write in this process (live pings)."""
    return _QUIET_HASHES.get(str(page_id or ""))


_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
_QUIET_HASHES: Dict[str, str] = {}


def _note_quiet(page_id: str, digest: str) -> None:
    from src.constants import VAULT_BOOKKEEPING_HASHES_MAX
    _QUIET_HASHES.pop(page_id, None)
    _QUIET_HASHES[page_id] = digest
    while len(_QUIET_HASHES) > VAULT_BOOKKEEPING_HASHES_MAX:
        _QUIET_HASHES.pop(next(iter(_QUIET_HASHES)))


def write_kind(old_text: Optional[str], new_text: Optional[str], who: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Bookkeeping kind of a write: the block's, or provenance when only ``<!-- -->`` comments changed (app / agent
    writes; the user's own never)."""
    from src.constants import VAULT_BOOKKEEPING_PROVENANCE
    who = who or current()
    if who.get("kind"):
        return str(who["kind"])
    if who.get("author") in ("user", "external"):
        return None
    if (old_text is not None and new_text is not None and old_text != new_text
            and _COMMENT_RE.sub("", old_text) == _COMMENT_RE.sub("", new_text)):
        return VAULT_BOOKKEEPING_PROVENANCE
    return None


@contextmanager
def default_actor(author: str, **kw):
    """``actor`` only when none set (scanner)."""
    if _ACTOR.get() is not None:
        yield
        return
    with actor(author, **kw):
        yield


@contextmanager
def _with_op(op: str, reason: Optional[str] = None, restore_trust: Optional[str] = None):
    """Keep author, mark writes with ``op`` (restore / undo). ``restore_trust`` = level the restored text keeps
    (user restore of a trusted version)."""
    cur = current()
    token = _ACTOR.set({**cur, "op": op, "reason": reason or cur.get("reason"), "restore_trust": restore_trust})
    try:
        yield
    finally:
        _ACTOR.reset(token)


async def as_user(request: Request) -> None:
    """FastAPI dependency: request writes are user's. Async: context inherited."""
    author = "user"
    try:
        from core.middleware import INTERNAL_TOOL_HEADER
        from core.owner_identity import INTERNAL_TOOL_USER
        if (getattr(request.state, "current_user", None) == INTERNAL_TOOL_USER
                or request.headers.get(INTERNAL_TOOL_HEADER)):
            author = "agent"
    except Exception:
        pass
    _ACTOR.set({"author": author, "session": None, "job": None, "reason": None, "op": None})


def run_job(job: Optional[str]):
    """Agent writes carry ``job``. Returns reset token."""
    return _RUN_JOB.set(str(job) if job else None)


def reset_run_job(token) -> None:
    try:
        _RUN_JOB.reset(token)
    except (ValueError, RuntimeError):
        _RUN_JOB.set(None)


def current() -> Dict[str, Any]:
    explicit = _ACTOR.get()
    if explicit:
        return dict(explicit)
    try:
        from src.tools.runtime.authority import active_request_authority
        auth = active_request_authority()
    except Exception:
        auth = None
    if auth is not None:
        return {"author": "agent", "session": getattr(auth, "session_id", None) or None,
                "job": _RUN_JOB.get() or getattr(auth, "request_id", None) or None, "reason": None, "op": None}
    return {"author": "system", "session": None, "job": None, "reason": None, "op": None}


def request_turn() -> Optional[Tuple[str, str, str]]:
    """(owner, chat, turn id) of the active request authority, or None (src/vault/uses.py)."""
    try:
        from src.tools.runtime.authority import active_request_authority
        auth = active_request_authority()
    except Exception:
        return None
    turn = getattr(auth, "request_id", None) if auth is not None else None
    if not turn:
        return None
    return str(getattr(auth, "owner", None) or ""), str(getattr(auth, "session_id", None) or ""), str(turn)


# ── storage ───────────────────────────────────────────────────────────────

def history_root() -> Path:
    from src import constants
    return Path(constants.VAULT_HISTORY_DIR)


@contextmanager
def _db():
    root = history_root()
    root.mkdir(parents=True, exist_ok=True)
    with _DB_LOCK:
        conn = sqlite3.connect(str(root / "history.db"), timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            if conn.execute("PRAGMA user_version").fetchone()[0] != _SCHEMA_VERSION:
                conn.executescript(_SCHEMA)
                have = {r[1] for r in conn.execute("PRAGMA table_info(vault_versions)")}
                for col in ("added", "removed", "internal"):
                    if col not in have:
                        conn.execute(f"ALTER TABLE vault_versions ADD COLUMN {col} INTEGER")
                if "kind" not in have:
                    conn.execute("ALTER TABLE vault_versions ADD COLUMN kind TEXT")
                conn.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
            yield conn
            conn.commit()
        finally:
            conn.close()


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dir_part(value: str) -> str:
    value = str(value or "")
    if _SAFE_ID.match(value) and value not in (".", ".."):
        return value
    return "x-" + hashlib.sha1(value.encode("utf-8")).hexdigest()[:16]


def _blob_dir(owner_dir: str, page_id: str) -> Path:
    return history_root() / _dir_part(owner_dir) / _dir_part(page_id)


def _write_blob(owner_dir: str, page_id: str, data: bytes) -> str:
    folder = _blob_dir(owner_dir, page_id)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    name = f"{stamp}.md"
    n = 1
    while (folder / name).exists():
        n += 1
        name = f"{stamp}-{n}.md"
    tmp = folder / f".{name}.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, folder / name)
    return name


def _read_blob(owner_dir: str, page_id: str, blob: Optional[str]) -> Optional[bytes]:
    if not blob:
        return None
    try:
        return (_blob_dir(owner_dir, page_id) / blob).read_bytes()
    except OSError:
        return None


# ── locating a vault file ─────────────────────────────────────────────────

def _vs():
    from src.vault import store as vault_store
    return vault_store


def _locate(path: Path) -> Optional[Tuple[str, Optional[str], Path, str]]:
    """(owner dir, owner, owner root, page path); None outside or hidden."""
    vs = _vs()
    base = os.path.realpath(vs.vault_root())
    path = Path(path)
    real = os.path.join(os.path.realpath(path.parent), path.name)
    from core.path_confinement import is_under
    if not is_under(base, real, allow_root=False):
        return None
    parts = Path(os.path.relpath(real, base)).parts
    if len(parts) < 2 or any(p.startswith(".") for p in parts):
        return None
    owner_dir = parts[0]
    root = Path(base) / owner_dir
    owner = None
    try:
        import json
        from src.vault.store import owner_marker_path
        owner = json.loads(owner_marker_path(root).read_text(encoding="utf-8")).get("owner")
    except Exception:
        pass
    return owner_dir, owner, root, "/".join(parts[1:])


def _frontmatter(text: str) -> Dict[str, Any]:
    vs = _vs()
    try:
        return vs.parse_frontmatter(vs.split_frontmatter(text)[0])
    except Exception:
        return {}


def _page_id(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    value = str(_frontmatter(text).get("id") or "").strip()
    return value or None


def _is_mirror_text(text: Optional[str]) -> bool:
    if not text:
        return False
    try:
        from src.entities import vault_entities
        return bool(vault_entities.is_mirror(_frontmatter(text)))
    except Exception:
        return False


def _decode(data: Optional[bytes]) -> Optional[str]:
    return None if data is None else data.decode("utf-8", errors="replace")


# ── recording ─────────────────────────────────────────────────────────────

def _body_lines(data: Optional[bytes]) -> List[str]:
    text = _decode(data)
    if text is None:
        return []
    return _vs().split_frontmatter(text)[1].splitlines()


def _line_counts(conn, owner_dir: str, page_id: str, data: Optional[bytes]) -> Tuple[Optional[int], Optional[int]]:
    """(+lines, -lines) of the body against the last stored text; multiset of lines (O(n), moved lines don't
    count). History list shows them without a diff per row."""
    if data is None:
        return None, None
    prev = conn.execute("SELECT blob FROM vault_versions WHERE owner_dir=? AND page_id=? AND blob IS NOT NULL "
                        "ORDER BY id DESC LIMIT 1", (owner_dir, page_id)).fetchone()
    from collections import Counter
    old = Counter(_body_lines(_read_blob(owner_dir, page_id, prev["blob"]) if prev else None))
    new = Counter(_body_lines(data))
    return sum((new - old).values()), sum((old - new).values())


def _last_row(conn, owner_dir: str, page_id: str):
    return conn.execute("SELECT * FROM vault_versions WHERE owner_dir=? AND page_id=? ORDER BY id DESC LIMIT 1",
                        (owner_dir, page_id)).fetchone()


def _record(owner_dir: str, owner: Optional[str], page_id: str, rel: Optional[str], op: str,
            data: Optional[bytes], *, prev_path: Optional[str] = None, who: Optional[Dict[str, Any]] = None,
            blob: Optional[str] = None, digest: Optional[str] = None, force: bool = False,
            internal: bool = False, kind: Optional[str] = None) -> Optional[int]:
    who = who or current()
    with _db() as conn:
        last = _last_row(conn, owner_dir, page_id)
        h = digest if digest is not None else (_hash(data) if data is not None else None)
        if (not force and last is not None and op in ("write", "external", "create", "restore", "undo", "baseline")
                and last["op"] != "delete" and last["hash"] == h and last["path"] == rel):
            return None
        if blob is None and data is not None:
            same = conn.execute("SELECT blob FROM vault_versions WHERE owner_dir=? AND page_id=? AND hash=? "
                                "AND blob IS NOT NULL ORDER BY id DESC LIMIT 1", (owner_dir, page_id, h)).fetchone()
            blob = same["blob"] if same and (_blob_dir(owner_dir, page_id) / same["blob"]).is_file() \
                else _write_blob(owner_dir, page_id, data)
        # Trust level from code path, never file.
        from src.vault import trust as vault_trust
        trust = vault_trust.level_for_write(who, op, last=last, digest=h)
        added, removed = _line_counts(conn, owner_dir, page_id, data)
        cur = conn.execute(
            "INSERT INTO vault_versions (owner_dir, owner, page_id, path, prev_path, ts, author, session, job,"
            " reason, op, hash, size, blob, trust, added, removed, internal, kind)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (owner_dir, owner, page_id, rel, prev_path, time.time(), who.get("author") or "system",
             who.get("session"), who.get("job"), who.get("reason"), op, h,
             len(data) if data is not None else None, blob, trust, added, removed, 1 if internal else 0, kind))
        if (kind or internal) and h:
            _note_quiet(page_id, h)
        return cur.lastrowid


def rekey_page(old_owner, new_owner, page_id: str) -> None:
    """Page moved to another owner's vault; versions follow."""
    vs = _vs()
    old_dir, new_dir = vs.owner_dir_name(old_owner), vs.owner_dir_name(new_owner)
    if old_dir == new_dir:
        return
    with _db() as conn:
        conn.execute("UPDATE vault_versions SET owner_dir=?, owner=? WHERE owner_dir=? AND page_id=?",
                     (new_dir, new_owner, old_dir, page_id))
    src, dst = _blob_dir(old_dir, page_id), _blob_dir(new_dir, page_id)
    if not src.is_dir():
        return
    dst.mkdir(parents=True, exist_ok=True)
    for blob in src.iterdir():
        target = dst / blob.name
        if not target.exists():
            os.replace(blob, target)
    try:
        src.rmdir()
    except OSError:
        pass


def _has_rows(owner_dir: str, page_id: str) -> bool:
    with _db() as conn:
        return _last_row(conn, owner_dir, page_id) is not None


def is_internal_write(rel: Optional[str], old_text: Optional[str], new_text: Optional[str],
                      who: Optional[Dict[str, Any]] = None) -> bool:
    """App / agent write changing only internal frontmatter (summary); the user's own never."""
    who = who or current()
    if who.get("author") in ("user", "external"):
        return False
    return _vs().internal_only_change(old_text, new_text, rel)


def record_write(path: Path, old: Optional[bytes], new_text: str) -> bool:
    """``vault_store._atomic_write`` wrote ``new_text`` over ``old``. True = internal-only write."""
    try:
        where = _locate(path)
        if where is not None and _canvas().is_canvas(path):
            return _record_canvas(where, old, new_text)
        if where is None or not str(path).lower().endswith(".md"):
            return False
        owner_dir, owner, _root, rel = where
        new = new_text.encode("utf-8")
        if old == new or _is_mirror_text(new_text):
            return False
        old_text = _decode(old)
        page_id = _page_id(new_text) or _page_id(old_text)
        if not page_id:
            return False
        if old is not None and not _has_rows(owner_dir, page_id) and _page_id(old_text) == page_id:
            _record(owner_dir, owner, page_id, rel, "baseline", old,
                    who={"author": "system", "reason": "text before the first recorded change"})
        who = current()
        op = who.get("op") or ("create" if old is None else "write")
        internal = is_internal_write(rel, old_text, new_text, who)
        kind = None if old is None or internal else write_kind(old_text, new_text, who)
        _record(owner_dir, owner, page_id, rel, op, new, who=who, internal=internal, kind=kind)
        return internal
    except Exception as exc:
        logger.warning("Vault history: recording %s failed: %s", path, exc)
        return False


def _canvas():
    from src.vault import canvas as vault_canvas
    return vault_canvas


def _record_canvas(where, old: Optional[bytes], new_text: str) -> bool:
    """A canvas save = a version under its path id (no frontmatter, no line counts)."""
    owner_dir, owner, _root, rel = where
    new = new_text.encode("utf-8")
    if old == new:
        return False
    page_id = _canvas().canvas_id(rel)
    if old is not None and not _has_rows(owner_dir, page_id):
        _record(owner_dir, owner, page_id, rel, "baseline", old,
                who={"author": "system", "reason": "text before the first recorded change"})
    who = current()
    _record(owner_dir, owner, page_id, rel, who.get("op") or ("create" if old is None else "write"), new, who=who)
    return False


def move_canvas(owner, old_rel: str, new_rel: str) -> None:
    """Canvas moved / renamed: its versions follow (re-keyed to the new path id) + a move row."""
    vs = _vs()
    old_id, new_id = _canvas().canvas_id(old_rel), _canvas().canvas_id(new_rel)
    if old_id == new_id:
        return
    owner_dir = vs.owner_dir_name(owner or None)
    with _db() as conn:
        conn.execute("UPDATE vault_versions SET page_id=? WHERE owner_dir=? AND page_id=?", (new_id, owner_dir, old_id))
    try:
        data = vs.confine(vs.owner_root(owner or None), new_rel).read_bytes()
    except Exception:
        return
    _record(owner_dir, owner or None, new_id, new_rel, "move", data, prev_path=old_rel, force=True)


def record_current(owner, page_id: str, rel: str, data: bytes) -> None:
    """Record ``data`` as new version even if bytes match."""
    vs = _vs()
    _record(vs.owner_dir_name(owner), owner, page_id, rel, "write", data, force=True)


CHECK_OPS = ("checked", "unchecked")


def record_check(owner, page_id: str, rel: str, data: bytes, *, level: str,
                 op: Optional[str] = None, author: str = "user", reason: str = "trust review") -> Optional[int]:
    """Checked mark / removal (user's, or Trust triage's as ``system``); trust routes only."""
    from src.vault import trust as vault_trust
    op = op or ("checked" if level == vault_trust.USER else "unchecked")
    vs = _vs()
    return _record(vs.owner_dir_name(owner), owner, page_id, rel, op, data, force=True,
                   who={"author": author if author in AUTHORS else "user", "session": None, "job": None,
                        "reason": reason, "op": op, "trust": level})


def record_move(src: Path, dest: Path) -> None:
    """Page file moved ``src`` -> ``dest``."""
    try:
        where = _locate(dest)
        before = _locate(src)
        if where is None:
            return
        owner_dir, owner, _root, rel = where
        data = Path(dest).read_bytes()
        text = _decode(data)
        page_id = _page_id(text)
        if not page_id or _is_mirror_text(text):
            return
        prev = before[3] if before else None
        if not _has_rows(owner_dir, page_id):
            _record(owner_dir, owner, page_id, prev, "baseline", data,
                    who={"author": "system", "reason": "text before the first recorded change"})
        _record(owner_dir, owner, page_id, rel, "move", data, prev_path=prev)
    except Exception as exc:
        logger.warning("Vault history: recording the move of %s failed: %s", src, exc)


def moved_paths(owner) -> Dict[str, str]:
    """``{old path: page id}`` of owner's moves."""
    owner_dir = _vs().owner_dir_name(owner or None)
    with _db() as conn:
        rows = conn.execute("SELECT page_id, prev_path FROM vault_versions WHERE owner_dir=? AND op='move' "
                            "AND prev_path IS NOT NULL ORDER BY id", (owner_dir,)).fetchall()
    return {r["prev_path"]: r["page_id"] for r in rows}


def record_delete(path: Path, data: Optional[bytes]) -> None:
    """Page ``path`` (text ``data``) removed."""
    try:
        where = _locate(path)
        if where is None or data is None:
            return
        owner_dir, owner, _root, rel = where
        text = _decode(data)
        page_id = _canvas().canvas_id(rel) if _canvas().is_canvas(rel) else _page_id(text)
        if not page_id or _is_mirror_text(text):
            return
        _record(owner_dir, owner, page_id, rel, "delete", data)
    except Exception as exc:
        logger.warning("Vault history: recording the delete of %s failed: %s", path, exc)


def record_external(path: Path, data: bytes, page_id: str) -> None:
    """Scanner read file changed outside app."""
    try:
        where = _locate(path)
        if where is None:
            return
        owner_dir, owner, _root, rel = where
        text = _decode(data)
        if _is_mirror_text(text):
            return
        op = "external" if _has_rows(owner_dir, page_id) else "baseline"
        who = {"author": "external", "reason": "changed outside Outis"}
        _record(owner_dir, owner, page_id, rel, op, data, who=who)
    except Exception as exc:
        logger.warning("Vault history: recording the outside change of %s failed: %s", path, exc)


def record_external_delete(owner: Optional[str], page_id: str, rel: str) -> None:
    """Scanner found page gone; keep last text."""
    try:
        owner_dir = _vs().owner_dir_name(owner)
        with _db() as conn:
            last = _last_row(conn, owner_dir, page_id)
        if last is None or last["op"] == "delete":
            return
        who = {"author": "external", "reason": "deleted outside Outis"}
        _record(owner_dir, owner, page_id, rel, "delete", None, blob=last["blob"], digest=last["hash"], who=who)
        with _db() as conn:
            conn.execute("UPDATE vault_versions SET size=? WHERE id=(SELECT MAX(id) FROM vault_versions "
                         "WHERE owner_dir=? AND page_id=?)", (last["size"], owner_dir, page_id))
    except Exception as exc:
        logger.warning("Vault history: recording the outside delete of %s failed: %s", rel, exc)


def record_media(owner, rel: str, digest: str, *, outside: bool = False) -> Optional[int]:
    """Media file a job added (``organise_wiki attach``); its Undo trashes it. ``outside`` = copied from an
    untrusted source."""
    _vs().bump()
    from src.vault import trust as vault_trust
    who = current()
    level = vault_trust.AGENT_TAINTED if outside else vault_trust.level_for_write(who, "create")
    with _db() as conn:
        cur = conn.execute("INSERT INTO vault_media (owner_dir, path, ts, author, session, job, hash, trust) "
                           "VALUES (?,?,?,?,?,?,?,?)",
                           (_vs().owner_dir_name(owner), rel, time.time(), who.get("author") or "system",
                            who.get("session"), who.get("job"), digest, level))
        return cur.lastrowid


def mark_media(owner, rel: str, digest: str, level: str) -> None:
    """Trust of a copied media file (chat upload -> Gallery, Send to wiki figure) for ``media_level``; no job, so
    no Undo touches it."""
    with _db() as conn:
        conn.execute("INSERT INTO vault_media (owner_dir, path, ts, author, session, job, hash, trust) "
                     "VALUES (?,?,?,?,?,?,?,?)",
                     (_vs().owner_dir_name(owner), rel, time.time(), "system", None, None, digest, level))


def record_job_doc(owner, job: str, doc_id: str) -> None:
    """Library document a wiki job added (reference shelf); that job's Undo trashes it."""
    who = current()
    with _db() as conn:
        conn.execute("INSERT INTO vault_job_docs (owner_dir, job, doc_id, ts, author, session) VALUES (?,?,?,?,?,?)",
                     (_vs().owner_dir_name(owner), job, doc_id, time.time(), who.get("author") or "system",
                      who.get("session")))


def record_file_op(owner, op: str, src: str, dest: str, *, page_id: Optional[str] = None,
                   digest: Optional[str] = None) -> Optional[int]:
    """Attachment file / folder moved (``move``) or copied (``copy``) ``src`` -> ``dest`` (vault paths; a trashed
    note's folder: ``.trash/...``); the job's Undo reverses it (src/vault/attachments.py)."""
    _vs().bump()
    who = current()
    with _db() as conn:
        cur = conn.execute("INSERT INTO vault_file_ops (owner_dir, op, src, dest, page_id, hash, ts, author, session, "
                           "job) VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (_vs().owner_dir_name(owner), op, src, dest, page_id, digest, time.time(),
                            who.get("author") or "system", who.get("session"), who.get("job")))
        return cur.lastrowid


def last_job_page(owner, job: str) -> Optional[str]:
    """Path of the page ``job`` last wrote (still there), or None."""
    with _db() as conn:
        row = conn.execute("SELECT path FROM vault_versions WHERE owner_dir=? AND job=? AND op NOT IN ('delete', "
                           "'baseline') ORDER BY id DESC LIMIT 1", (_vs().owner_dir_name(owner), job)).fetchone()
    if row is None or not row["path"]:
        return None
    try:
        return row["path"] if _vs().confine(_vs().owner_root(owner), row["path"]).is_file() else None
    except Exception:
        return None


def file_ops(owner, *, page_id: Optional[str] = None, job: Optional[str] = None) -> List[Any]:
    """Live file op rows of a page or a job, newest first."""
    od = _vs().owner_dir_name(owner)
    key, value = ("page_id", page_id) if page_id else ("job", job)
    with _db() as conn:
        return conn.execute(f"SELECT * FROM vault_file_ops WHERE owner_dir=? AND {key}=? AND undone=0 "
                            "ORDER BY id DESC", (od, value)).fetchall()


def mark_file_op(owner, op_id: int) -> None:
    with _db() as conn:
        conn.execute("UPDATE vault_file_ops SET undone=1 WHERE owner_dir=? AND id=?",
                     (_vs().owner_dir_name(owner), int(op_id)))


def _undo_docs(owner, rows) -> List[Dict[str, Any]]:
    """Trash (restorable) the Library documents a job added."""
    from core.database import Document, SessionLocal
    out = []
    with SessionLocal() as db:
        for r in rows:
            item = {"id": f"doc:{r['doc_id']}", "path": f"Library document {r['doc_id'][:8]}"}
            doc = db.query(Document).filter(Document.id == r["doc_id"]).first()
            if doc is not None and (doc.owner or None) == (owner or None) and doc.is_active:
                doc.is_active = False
                db.commit()
                item["path"] = f"Library document {doc.title or ''}".strip()
                out.append({**item, "status": "removed"})
            with _db() as conn:
                conn.execute("UPDATE vault_job_docs SET undone=1 WHERE id=?", (r["id"],))
    return out


def media_level(owner, rel: str) -> Optional[str]:
    """Trust level of the newest recorded copy at ``rel``, or None."""
    with _db() as conn:
        row = conn.execute("SELECT trust FROM vault_media WHERE owner_dir=? AND path=? AND undone=0 "
                           "ORDER BY id DESC LIMIT 1", (_vs().owner_dir_name(owner), rel)).fetchone()
    return row["trust"] if row else None


def file_origin(owner, rel: str) -> Optional[str]:
    """Where the file at ``rel`` was moved / copied from (newest live file op whose destination is ``rel`` or a
    folder holding it), or None."""
    with _db() as conn:
        row = conn.execute("SELECT src, dest FROM vault_file_ops WHERE owner_dir=? AND undone=0 AND "
                           "(dest=? OR substr(?, 1, length(dest) + 1) = dest || '/') ORDER BY id DESC LIMIT 1",
                           (_vs().owner_dir_name(owner), rel, rel)).fetchone()
    if row is None:
        return None
    return row["src"] + rel[len(row["dest"]):]


def _undo_media(owner, rows) -> List[Dict[str, Any]]:
    """Trash a job's media copies still unchanged and embedded nowhere."""
    from src.vault import gallery as vault_gallery
    vs = _vs()
    root = vs.owner_root(owner)
    out = []
    for r in rows:
        item = {"id": f"media:{r['path']}", "path": r["path"]}
        try:
            path = vs.confine(root, r["path"])
            same = path.is_file() and not path.is_symlink() and _hash(path.read_bytes()) == r["hash"]
        except Exception:
            same = False
        if not same:
            out.append({**item, "status": "conflict", "message": "Changed or gone since; left as it is."})
            continue
        if vault_gallery.usage(owner, r["path"]):
            out.append({**item, "status": "conflict", "message": "Still embedded in a page; left as it is."})
            continue
        try:
            vault_gallery.trash_image(owner, r["path"])
        except Exception as exc:
            out.append({**item, "status": "failed", "message": str(exc)})
            continue
        with _db() as conn:
            conn.execute("UPDATE vault_media SET undone=1 WHERE id=?", (r["id"],))
        out.append({**item, "status": "removed"})
    return out


# ── reading ───────────────────────────────────────────────────────────────

def _row_view(row, current_hash: Optional[str] = None) -> Dict[str, Any]:
    return {"v": row["id"], "ts": datetime.fromtimestamp(row["ts"], timezone.utc).isoformat(timespec="seconds"),
            "author": row["author"], "session": row["session"], "job": row["job"], "reason": row["reason"],
            "op": row["op"], "path": row["path"], "prev_path": row["prev_path"], "hash": row["hash"],
            "size": row["size"],
            "added": row["added"] if "added" in row.keys() else None,
            "removed": row["removed"] if "removed" in row.keys() else None,
            "internal": _is_internal(row),
            "kind": row["kind"] if "kind" in row.keys() else None,
            "current": bool(current_hash) and row["op"] != "delete" and row["hash"] == current_hash}


def _is_internal(row) -> bool:
    """Row changed only internal frontmatter (hidden from user-facing lists)."""
    try:
        return bool(row["internal"])
    except (IndexError, KeyError):
        return False


_VISIBLE = " AND COALESCE(internal, 0)=0"


def text_for_hash(owner, page_id: str, digest: str) -> Optional[str]:
    """Stored text of ``page_id`` whose file hash was ``digest``, or None."""
    if not digest:
        return None
    owner_dir = _vs().owner_dir_name(owner)
    with _db() as conn:
        row = conn.execute("SELECT blob FROM vault_versions WHERE owner_dir=? AND hash=? AND page_id=? "
                           "AND blob IS NOT NULL ORDER BY id DESC LIMIT 1", (owner_dir, digest, page_id)).fetchone()
    return _decode(_read_blob(owner_dir, page_id, row["blob"])) if row is not None else None


def _current_file(owner, page_id: str) -> Optional[Path]:
    """Page's current file (index, else last recorded path)."""
    vs = _vs()
    root = vs.owner_root(owner)
    try:
        from core.database import VaultPage
        sess = vs._default_session()
        try:
            page = sess.get(VaultPage, page_id)
            if page is not None and (page.owner or None) == (owner or None):
                path = vs.confine(root, page.path)
                if path.is_file():
                    return path
        finally:
            sess.close()
    except Exception:
        pass
    with _db() as conn:
        last = _last_row(conn, vs.owner_dir_name(owner), page_id)
    if last is not None and last["op"] != "delete" and last["path"]:
        try:
            path = vs.confine(root, last["path"])
        except Exception:
            return None
        if path.is_file() and _canvas().is_canvas_id(page_id):
            return path if _canvas().canvas_id(last["path"]) == page_id else None
        if path.is_file() and _page_id(path.read_text(encoding="utf-8", errors="replace")) == page_id:
            return path
    return None


def history(owner, page_id: str, *, limit: Optional[int] = 200, internal: bool = False) -> Dict[str, Any]:
    """Versions of page, newest first. ``limit=None`` = all; internal-only rows (summary writes) left out unless
    ``internal``; the newest shown row is current when only those came after."""
    owner_dir = _vs().owner_dir_name(owner)
    cur = _current_file(owner, page_id)
    cur_hash = _hash(cur.read_bytes()) if cur is not None else None
    with _db() as conn:
        rows = conn.execute("SELECT * FROM vault_versions WHERE owner_dir=? AND page_id=?"
                            + ("" if internal else _VISIBLE) + " ORDER BY id DESC LIMIT ?",
                            (owner_dir, page_id, -1 if limit is None else max(1, min(int(limit), 1000)))).fetchall()
        newest = None if internal or not rows else _last_row(conn, owner_dir, page_id)
    root = _vs().owner_root(owner)
    versions = [_row_view(r, cur_hash) for r in rows]
    if (newest is not None and _is_internal(newest) and newest["hash"] == cur_hash and versions
            and versions[0]["op"] != "delete"):
        versions[0]["current"] = True
    return {"id": page_id, "path": _vs().rel_path(root, cur) if cur is not None else None,
            "deleted": cur is None and bool(rows), "hash": cur_hash, "versions": versions}


def _get_row(owner, page_id: str, v: int):
    with _db() as conn:
        row = conn.execute("SELECT * FROM vault_versions WHERE owner_dir=? AND page_id=? AND id=?",
                           (_vs().owner_dir_name(owner), page_id, int(v))).fetchone()
    if row is None:
        raise HistoryError("No such version of this page.")
    return row


def version(owner, page_id: str, v: int) -> Dict[str, Any]:
    row = _get_row(owner, page_id, v)
    data = _read_blob(row["owner_dir"], page_id, row["blob"])
    if data is None:
        raise HistoryError("The text of this version is no longer kept.")
    out = _row_view(row)
    out["text"] = data.decode("utf-8", errors="replace")
    return out


def last_trusted(owner, page_id: str) -> Optional[str]:
    """Text of the page's newest trusted content version; None if none kept."""
    from src.vault import trust as vault_trust
    owner_dir = _vs().owner_dir_name(owner)
    ops = vault_trust._CONTENT_OPS
    with _db() as conn:
        rows = conn.execute(
            f"SELECT * FROM vault_versions WHERE owner_dir=? AND page_id=? AND op IN ({','.join('?' * len(ops))}) "
            "ORDER BY id DESC LIMIT 200", (owner_dir, page_id, *ops)).fetchall()
    for row in rows:
        if not vault_trust.is_trusted(vault_trust._row_level(row)):
            continue
        data = _read_blob(owner_dir, page_id, row["blob"])
        if data is not None:
            return data.decode("utf-8", errors="replace")
    return None


def deleted_pages(owner, *, limit: int = 100) -> List[Dict[str, Any]]:
    """Pages whose newest version is delete (restorable)."""
    owner_dir = _vs().owner_dir_name(owner)
    with _db() as conn:
        rows = conn.execute(
            "SELECT v.* FROM vault_versions v JOIN (SELECT page_id, MAX(id) AS mid FROM vault_versions "
            "WHERE owner_dir=? GROUP BY page_id) m ON v.id = m.mid WHERE v.op='delete' ORDER BY v.id DESC LIMIT ?",
            (owner_dir, int(limit))).fetchall()
    return [_row_view(r) for r in rows]


# ── restore and undo ──────────────────────────────────────────────────────

def _reindex(owner) -> None:
    try:
        _vs().scan_owner(owner)
    except Exception as exc:
        logger.warning("Vault history: re-index after restore failed: %s", exc)


def _trash(owner, path: Path) -> None:
    from src.constants import VAULT_TRASH_FOLDER
    vs = _vs()
    root = vs.owner_root(owner)
    data = path.read_bytes()
    trash = root / VAULT_TRASH_FOLDER
    trash.mkdir(parents=True, exist_ok=True)
    os.replace(path, vs._unique(trash / path.name))
    record_delete(path, data)


def _write_back(owner, page_id: str, text: str, rel_hint: Optional[str], cur: Optional[Path]) -> Path:
    """Write ``text`` back: over current file, else old path (free name if taken)."""
    vs = _vs()
    root = vs.owner_root(owner, create=True)
    if cur is not None:
        target = cur
        if rel_hint:
            wanted = vs.confine(root, rel_hint)
            if wanted != cur:
                if vs.case_taken(wanted, ignore=cur):
                    wanted = vs._unique(wanted, ignore=cur)
                wanted.parent.mkdir(parents=True, exist_ok=True)
                os.replace(cur, wanted)
                record_move(cur, wanted)
                target = wanted
    else:
        target = vs.confine(root, rel_hint or f"Restored/{page_id}.md")
        if vs.case_taken(target):
            target = vs._unique(target)
    vs._atomic_write(target, text)
    return target


def restore(owner, page_id: str, v: int, *, base_hash: Optional[str] = None) -> Dict[str, Any]:
    """Make version ``v`` current; changed page (``base_hash``) not overwritten."""
    vs = _vs()
    row = _get_row(owner, page_id, v)
    data = _read_blob(row["owner_dir"], page_id, row["blob"])
    if data is None:
        raise HistoryError("The text of this version is no longer kept.")
    text = data.decode("utf-8", errors="replace")
    if _is_mirror_text(text):
        raise HistoryError("Generated entity pages are not restored; edit the entity instead.")
    from src.vault import trust as vault_trust
    level = vault_trust._row_level(row)
    keep = level if current().get("author") == "user" and level in (vault_trust.USER, vault_trust.AGENT) else None
    with vs._LOCK:
        cur = _current_file(owner, page_id)
        if cur is not None and base_hash and _hash(cur.read_bytes()) != base_hash:
            raise vs.VaultConflict("The page changed since you opened its history; reload and try again.")
        if cur is not None and _hash(cur.read_bytes()) == row["hash"]:
            target = cur
        else:
            with _with_op("restore", reason=f"restored version {v}", restore_trust=keep):
                target = _write_back(owner, page_id, text, None if cur is not None else row["path"], cur)
    with _with_op("restore", reason=f"restored version {v}", restore_trust=keep):
        _reindex(owner)
    if cur is None:
        from src.vault import attachments as vault_attachments
        vault_attachments.restore_trashed(owner, page_id)
    root = vs.owner_root(owner)
    return {"id": page_id, "path": vs.rel_path(root, target), "restored": int(v),
            "hash": _hash(target.read_bytes())}


def latest_job(owner, session: str) -> Optional[str]:
    owner_dir = _vs().owner_dir_name(owner)
    with _db() as conn:
        row = conn.execute("SELECT job, ts FROM vault_versions WHERE owner_dir=? AND session=? AND job IS NOT NULL"
                           + _VISIBLE + " ORDER BY id DESC LIMIT 1", (owner_dir, session)).fetchone()
        media = conn.execute("SELECT job, ts FROM vault_media WHERE owner_dir=? AND session=? AND job IS NOT NULL "
                             "AND undone=0 ORDER BY id DESC LIMIT 1", (owner_dir, session)).fetchone()
    if media is not None and (row is None or media["ts"] > row["ts"]):
        return media["job"]
    return row["job"] if row else None


def job_changes(owner, job: str, *, internal: bool = False) -> List[Dict[str, Any]]:
    """Pages a job changed: [{id, path, ops}], first-change order.  internal-only rows (summary writes) only with
    ``internal``."""
    with _db() as conn:
        rows = conn.execute("SELECT * FROM vault_versions WHERE owner_dir=? AND job=?"
                            + ("" if internal else _VISIBLE) + " ORDER BY id",
                            (_vs().owner_dir_name(owner), job)).fetchall()
    pages: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        item = pages.setdefault(r["page_id"], {"id": r["page_id"], "path": r["path"], "ops": []})
        item["path"] = r["path"] or item["path"]
        item["ops"].append(r["op"])
    return list(pages.values())


def job_texts(owner, job: str, page_id: str) -> Tuple[Optional[str], Optional[str]]:
    """(text before the job's first write, text after its last) of one page; None = no page then."""
    owner_dir = _vs().owner_dir_name(owner)
    with _db() as conn:
        rows = conn.execute("SELECT * FROM vault_versions WHERE owner_dir=? AND job=? AND page_id=? ORDER BY id",
                            (owner_dir, job, page_id)).fetchall()
        if not rows:
            return None, None
        before = rows[0] if rows[0]["op"] == "baseline" else conn.execute(
            "SELECT * FROM vault_versions WHERE owner_dir=? AND page_id=? AND id<? ORDER BY id DESC LIMIT 1",
            (owner_dir, page_id, rows[0]["id"])).fetchone()
    last = rows[-1]
    pre = None if before is None or before["op"] == "delete" else _decode(_read_blob(owner_dir, page_id, before["blob"]))
    post = None if last["op"] == "delete" else _decode(_read_blob(owner_dir, page_id, last["blob"]))
    return pre, post


def session_changes(owner, sessions: List[str], *, limit: int = 2000) -> List[Dict[str, Any]]:
    """Pages these chats changed: [{id, path, session, ops, first, last}] (ts), newest first. One query (project
    Overview outputs)."""
    sids = [s for s in dict.fromkeys(sessions or []) if s]
    if not sids:
        return []
    marks = ",".join("?" for _ in sids)
    with _db() as conn:
        rows = conn.execute(f"SELECT page_id, path, session, op, ts FROM vault_versions WHERE owner_dir=? "
                            f"AND session IN ({marks}){_VISIBLE} ORDER BY id DESC LIMIT ?",
                            (_vs().owner_dir_name(owner), *sids, int(limit))).fetchall()
    pages: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        p = pages.setdefault(r["page_id"], {"id": r["page_id"], "path": r["path"] or "", "session": r["session"],
                                            "ops": [], "last": float(r["ts"]), "first": float(r["ts"])})
        p["ops"].insert(0, r["op"])
        p["first"] = float(r["ts"])
        p["path"] = p["path"] or r["path"] or ""
    return list(pages.values())


def agent_undos(owner, since: float, until: float, *, limit: int = 500) -> List[Dict[str, Any]]:
    """Undone jobs in the window that held agent writes (quality signal).

    One per job: {ts, job, session, path, undone}; session / path of the job's first agent row.
    """
    owner_dir = _vs().owner_dir_name(owner)
    out: List[Dict[str, Any]] = []
    with _db() as conn:
        rows = conn.execute("SELECT job, ts, undone FROM vault_undos WHERE owner_dir=? AND ts>=? AND ts<? "
                            "ORDER BY id LIMIT ?", (owner_dir, float(since), float(until), int(limit))).fetchall()
        for r in rows:
            first = conn.execute("SELECT session, path FROM vault_versions WHERE owner_dir=? AND job=? "
                                 "AND author='agent' ORDER BY id LIMIT 1", (owner_dir, r["job"])).fetchone()
            if first is None:
                continue
            out.append({"ts": float(r["ts"]), "job": r["job"], "session": first["session"] or "",
                        "path": first["path"] or "", "undone": int(r["undone"] or 0)})
    return out


def window_changes(owner, session: Optional[str], since: float, until: float, *,
                   limit: Optional[int] = None, job: Optional[str] = None) -> List[Dict[str, Any]]:
    """Pages agent changed in ``session`` in one run. ``before``/``after`` None = new/deleted."""
    from src.constants import RUN_CHANGES_MAX
    limit = RUN_CHANGES_MAX if limit is None else limit
    owner_dir = _vs().owner_dir_name(owner)
    with _db() as conn:
        if job:
            rows = conn.execute("SELECT * FROM vault_versions WHERE owner_dir=? AND job=?" + _VISIBLE
                                + " ORDER BY id", (owner_dir, job)).fetchall()
        else:
            q = ("SELECT * FROM vault_versions WHERE owner_dir=? AND author='agent' AND ts>=? AND ts<=?"
                 + (" AND session=?" if session else "") + _VISIBLE + " ORDER BY id")
            rows = conn.execute(q, (owner_dir, float(since), float(until),
                                    *([session] if session else []))).fetchall()
        pages: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            p = pages.get(r["page_id"])
            if p is None:
                if len(pages) >= max(1, int(limit)):
                    continue
                prev = conn.execute("SELECT * FROM vault_versions WHERE owner_dir=? AND page_id=? AND id<? "
                                    "ORDER BY id DESC LIMIT 1", (owner_dir, r["page_id"], r["id"])).fetchone()
                p = pages[r["page_id"]] = {"id": r["page_id"], "path": r["path"], "ops": [], "_first": r,
                                           "_prev": prev if prev is not None and prev["op"] != "delete" else None}
            if r["op"] != "baseline":
                p["ops"].append(r["op"])
            p["path"] = r["path"] or p["path"]
            p["_last"] = r
    out = []
    for p in pages.values():
        first, prev, last = p.pop("_first"), p.pop("_prev"), p.pop("_last")
        base = first if first["op"] == "baseline" else prev
        p["before"] = _decode(_read_blob(owner_dir, p["id"], base["blob"])) if base is not None else None
        p["after"] = None if last["op"] == "delete" else _decode(_read_blob(owner_dir, p["id"], last["blob"]))
        p["deleted"] = _current_file(owner, p["id"]) is None
        if p["ops"]:
            out.append(p)
    return out


def window_jobs(owner, session: str, since: float, until: float) -> List[str]:
    """Agent jobs that changed pages in ``session``, oldest first."""
    if not session:
        return []
    with _db() as conn:
        rows = conn.execute("SELECT job, MIN(id) AS first FROM vault_versions WHERE owner_dir=? AND author='agent' "
                            "AND session=? AND job IS NOT NULL AND ts>=? AND ts<=? GROUP BY job ORDER BY first",
                            (_vs().owner_dir_name(owner), session, float(since), float(until))).fetchall()
        media = conn.execute("SELECT job FROM vault_media WHERE owner_dir=? AND author='agent' AND session=? "
                             "AND job IS NOT NULL AND undone=0 AND ts>=? AND ts<=? GROUP BY job ORDER BY MIN(id)",
                             (_vs().owner_dir_name(owner), session, float(since), float(until))).fetchall()
        docs = conn.execute("SELECT job FROM vault_job_docs WHERE owner_dir=? AND author='agent' AND session=? "
                            "AND undone=0 AND ts>=? AND ts<=? GROUP BY job ORDER BY MIN(id)",
                            (_vs().owner_dir_name(owner), session, float(since), float(until))).fetchall()
    jobs = [r["job"] for r in rows]
    jobs += [r["job"] for r in media if r["job"] not in jobs]
    return jobs + [r["job"] for r in docs if r["job"] not in jobs]


def job_has_rows(owner, job: str) -> bool:
    """Whether ``job`` changed any page."""
    if not job:
        return False
    with _db() as conn:
        od = _vs().owner_dir_name(owner)
        row = conn.execute("SELECT 1 FROM vault_versions WHERE owner_dir=? AND job=? UNION ALL "
                           "SELECT 1 FROM vault_media WHERE owner_dir=? AND job=? AND undone=0 UNION ALL "
                           "SELECT 1 FROM vault_job_docs WHERE owner_dir=? AND job=? AND undone=0 UNION ALL "
                           "SELECT 1 FROM vault_file_ops WHERE owner_dir=? AND job=? AND undone=0 LIMIT 1",
                           (od, job, od, job, od, job, od, job)).fetchone()
    return row is not None


def undo(owner, *, job: Optional[str] = None, session: Optional[str] = None,
         since: Optional[float] = None, until: Optional[float] = None,
         only: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    """Revert pages a job changed; changed-since pages reported as conflicts."""
    vs = _vs()
    only_ids = None if only is None else {str(p) for p in only}
    if not job and session:
        job = latest_job(owner, session)
    if not job:
        raise HistoryError("Nothing to undo: no changes recorded for that job.")
    owner_dir = vs.owner_dir_name(owner)
    window = "" if since is None or until is None else " AND ts>=? AND ts<=?"
    with _db() as conn:
        rows = conn.execute("SELECT * FROM vault_versions WHERE owner_dir=? AND job=?" + window + " ORDER BY id",
                            (owner_dir, job, *(() if not window else (float(since), float(until))))).fetchall()
        media_rows = conn.execute("SELECT * FROM vault_media WHERE owner_dir=? AND job=? AND undone=0" + window
                                  + " ORDER BY id DESC",
                                  (owner_dir, job, *(() if not window else (float(since), float(until))))).fetchall()
        doc_rows = conn.execute("SELECT * FROM vault_job_docs WHERE owner_dir=? AND job=? AND undone=0" + window
                                + " ORDER BY id",
                                (owner_dir, job, *(() if not window else (float(since), float(until))))).fetchall()
        file_rows = conn.execute("SELECT * FROM vault_file_ops WHERE owner_dir=? AND job=? AND undone=0" + window
                                 + " ORDER BY id DESC",
                                 (owner_dir, job, *(() if not window else (float(since), float(until))))).fetchall()
    if only_ids is not None:
        media_rows = [r for r in media_rows if f"media:{r['path']}" in only_ids]
        doc_rows = [r for r in doc_rows if f"doc:{r['doc_id']}" in only_ids]
        file_rows = [r for r in file_rows if r["page_id"] in only_ids or f"file:{r['dest']}" in only_ids]
    if not rows and not media_rows and not doc_rows and not file_rows:
        raise HistoryError("Nothing to undo: no changes recorded for that job.")
    groups: Dict[str, List[Any]] = {}
    for r in rows:
        if only_ids is not None and r["page_id"] not in only_ids:
            continue
        groups.setdefault(r["page_id"], []).append(r)
    results = []
    media: List[str] = []
    with vs._LOCK, _with_op("undo", reason=f"undo of job {job}"):
        for page_id, page_rows in groups.items():
            first, last = page_rows[0], page_rows[-1]
            with _db() as conn:
                before = conn.execute("SELECT * FROM vault_versions WHERE owner_dir=? AND page_id=? AND id<? "
                                      "ORDER BY id DESC LIMIT 1", (owner_dir, page_id, first["id"])).fetchone()
            if first["op"] == "baseline":
                before = first
            pre = None if before is None or before["op"] == "delete" else before
            cur = _current_file(owner, page_id)
            cur_hash = _hash(cur.read_bytes()) if cur is not None else None
            expected = None if last["op"] == "delete" else last["hash"]
            item = {"id": page_id, "path": last["path"] or first["path"]}
            if cur_hash != expected:
                results.append({**item, "status": "conflict",
                                "message": "Changed again after this job; left as it is."})
                continue
            try:
                if pre is None:
                    if cur is not None:
                        if job.startswith("doc-wiki:"):
                            images = _frontmatter(cur.read_text(encoding="utf-8", errors="replace")).get("images")
                            media.extend(str(x) for x in (images if isinstance(images, list) else []))
                        _trash(owner, cur)
                    results.append({**item, "status": "removed"})
                else:
                    data = _read_blob(owner_dir, page_id, pre["blob"])
                    if data is None:
                        results.append({**item, "status": "failed", "message": "Earlier text no longer kept."})
                        continue
                    if job.startswith("doc-wiki:") and cur is not None:
                        def _imgs(text):
                            got = _frontmatter(text).get("images")
                            return [str(x) for x in got] if isinstance(got, list) else []
                        before_imgs = set(_imgs(data.decode("utf-8", errors="replace")))
                        media.extend(x for x in _imgs(cur.read_text(encoding="utf-8", errors="replace"))
                                     if x not in before_imgs)
                    target = _write_back(owner, page_id, data.decode("utf-8", errors="replace"), pre["path"], cur)
                    results.append({**item, "status": "restored", "path": vs.rel_path(vs.owner_root(owner), target)})
            except Exception as exc:
                results.append({**item, "status": "failed", "message": str(exc)})
        if rows:
            _reindex(owner)
        results += _undo_media(owner, media_rows)
        results += _undo_docs(owner, doc_rows)
        if file_rows:
            from src.vault import attachments as vault_attachments
            results += vault_attachments.undo_ops(owner, file_rows)
    if media:
        from src.documents import wiki as document_wiki
        document_wiki.trash_media(owner, media)
    undone = sum(1 for r in results if r["status"] in ("restored", "removed"))
    if undone:
        try:
            with _db() as conn:
                conn.execute("INSERT INTO vault_undos (owner_dir, job, ts, undone) VALUES (?,?,?,?)",
                             (owner_dir, job, time.time(), undone))
        except sqlite3.Error:
            logger.debug("vault undo not logged", exc_info=True)
    return {"job": job, "pages": results, "undone": undone,
            "conflicts": sum(1 for r in results if r["status"] == "conflict")}


def purge_page(owner, page_id: str) -> int:
    """Forget page fully (entity "Forget"). Returns rows removed."""
    import shutil
    owner_dir = _vs().owner_dir_name(owner)
    with _db() as conn:
        n = conn.execute("DELETE FROM vault_versions WHERE owner_dir=? AND page_id=?",
                         (owner_dir, page_id)).rowcount
    shutil.rmtree(_blob_dir(owner_dir, page_id), ignore_errors=True)
    return int(n or 0)


def purge_text(owner, page_id: str, pattern) -> int:
    """Drop every line matching ``pattern`` (compiled regex) from the page's kept versions. Rewritten versions get
    their new hash. Returns versions changed."""
    owner_dir = _vs().owner_dir_name(owner)
    folder = _blob_dir(owner_dir, page_id)
    changed = 0
    with _db() as conn:
        rows = conn.execute("SELECT id, blob FROM vault_versions WHERE owner_dir=? AND page_id=? AND blob IS NOT NULL",
                            (owner_dir, page_id)).fetchall()
        by_blob: Dict[str, List[int]] = {}
        for r in rows:
            by_blob.setdefault(r["blob"], []).append(r["id"])
        for blob, ids in by_blob.items():
            data = _read_blob(owner_dir, page_id, blob)
            if data is None:
                continue
            text = data.decode("utf-8", errors="replace")
            if not pattern.search(text):
                continue
            new = "".join(ln for ln in text.splitlines(keepends=True) if not pattern.search(ln)).encode("utf-8")
            tmp = folder / f".{blob}.tmp"
            tmp.write_bytes(new)
            os.replace(tmp, folder / blob)
            conn.executemany("UPDATE vault_versions SET hash=?, size=? WHERE id=?",
                             [(_hash(new), len(new), i) for i in ids])
            changed += len(ids)
    return changed


# ── retention ─────────────────────────────────────────────────────────────

def prune(now: Optional[float] = None) -> int:
    """Drop old / excess versions. Trash entries kept. Returns rows removed."""
    from src.constants import VAULT_HISTORY_KEEP_DAYS, VAULT_HISTORY_MAX_PER_PAGE
    now = time.time() if now is None else now
    cutoff = now - VAULT_HISTORY_KEEP_DAYS * 86400
    removed = 0
    with _db() as conn:
        pages = conn.execute("SELECT DISTINCT owner_dir, page_id FROM vault_versions").fetchall()
        for p in pages:
            rows = conn.execute("SELECT id, ts, op, blob FROM vault_versions WHERE owner_dir=? AND page_id=? "
                                "ORDER BY id DESC", (p["owner_dir"], p["page_id"])).fetchall()
            drop = []
            in_trash = bool(rows) and rows[0]["op"] == "delete"
            for i, r in enumerate(rows):
                if i == 0 or (in_trash and i == 1):
                    continue
                if i >= VAULT_HISTORY_MAX_PER_PAGE or r["ts"] < cutoff:
                    drop.append(r)
            if not drop:
                continue
            conn.executemany("DELETE FROM vault_versions WHERE id=?", [(r["id"],) for r in drop])
            removed += len(drop)
            kept = {r["blob"] for r in conn.execute(
                "SELECT blob FROM vault_versions WHERE owner_dir=? AND page_id=?", (p["owner_dir"], p["page_id"]))}
            folder = _blob_dir(p["owner_dir"], p["page_id"])
            for r in drop:
                if r["blob"] and r["blob"] not in kept:
                    try:
                        (folder / r["blob"]).unlink()
                    except OSError:
                        pass
            try:
                if folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
            except OSError:
                pass
    return removed


def maybe_prune() -> None:
    """From vault sync loop; at most every VAULT_HISTORY_PRUNE_SECONDS."""
    global _last_prune
    from src.constants import VAULT_HISTORY_PRUNE_SECONDS
    if time.time() - _last_prune < VAULT_HISTORY_PRUNE_SECONDS:
        return
    _last_prune = time.time()
    try:
        n = prune()
        if n:
            logger.info("Vault history: pruned %d old versions", n)
    except Exception as exc:
        logger.warning("Vault history prune failed: %s", exc)
