"""Skill version history + skills used per turn.

Skills are ``Skills/<name>.md`` pages (src/vault/skill_pages.py): each page write is a vault-history
version; ``skill_page_versions`` marks it with the skill's author / op / provenance / trust mark.
``skill_versions`` (pre-page SKILL.md versions) is read-only: listed and restorable (ids negative), never
written.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from starlette.requests import Request

from src.vault.history import _hash

logger = logging.getLogger(__name__)

AUTHORS = ("user", "agent", "audit", "teacher", "import", "system")
HISTORY_FIELDS = ("description", "when_to_use", "procedure", "pitfalls", "verification",
                  "body_extra", "requires_toolsets", "requires_any_toolsets",
                  "fallback_for_toolsets", "platforms", "tags")

_ACTOR: ContextVar[Optional[Dict[str, Any]]] = ContextVar("skill_history_actor", default=None)
_JOB: ContextVar[Optional[str]] = ContextVar("skill_history_job", default=None)
_APPROVED: ContextVar[bool] = ContextVar("skill_history_approved", default=False)
_DB_LOCK = threading.RLock()
_last_turn_prune = 0.0

_SCHEMA = """
CREATE TABLE IF NOT EXISTS skill_versions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    owner        TEXT NOT NULL,
    name         TEXT NOT NULL,
    ts           REAL NOT NULL,
    author       TEXT NOT NULL,
    op           TEXT NOT NULL,
    job          TEXT,
    session      TEXT,
    reason       TEXT,
    hash         TEXT NOT NULL,
    ckey         TEXT NOT NULL,
    fp           TEXT NOT NULL,
    size         INTEGER,
    outside      INTEGER NOT NULL DEFAULT 0,
    user_trusted INTEGER NOT NULL DEFAULT 0,
    trusted_refs TEXT
);
CREATE INDEX IF NOT EXISTS ix_skill_versions_skill ON skill_versions (owner, name, id);
CREATE INDEX IF NOT EXISTS ix_skill_versions_job ON skill_versions (owner, job);
CREATE TABLE IF NOT EXISTS skill_page_versions (
    owner        TEXT NOT NULL,
    name         TEXT NOT NULL,
    page_id      TEXT NOT NULL,
    vv           INTEGER NOT NULL,
    ts           REAL NOT NULL,
    author       TEXT NOT NULL,
    op           TEXT NOT NULL,
    job          TEXT,
    session      TEXT,
    reason       TEXT,
    ckey         TEXT NOT NULL,
    fp           TEXT NOT NULL,
    outside      INTEGER NOT NULL DEFAULT 0,
    user_trusted INTEGER NOT NULL DEFAULT 0,
    trusted_refs TEXT,
    PRIMARY KEY (owner, page_id, vv)
);
CREATE INDEX IF NOT EXISTS ix_skill_page_versions_skill ON skill_page_versions (owner, name, vv);
CREATE INDEX IF NOT EXISTS ix_skill_page_versions_job ON skill_page_versions (owner, job);
CREATE TABLE IF NOT EXISTS skill_turn_marks (
    owner   TEXT NOT NULL,
    session TEXT NOT NULL,
    turn    TEXT NOT NULL,
    kind    TEXT NOT NULL,
    ts      REAL NOT NULL,
    PRIMARY KEY (owner, session, turn, kind)
);
"""


class HistoryError(Exception):
    """History request refused (unknown version, text gone, ...)."""


class HistoryConflict(HistoryError):
    """Skill changed since caller looked."""


def _owner(owner) -> str:
    return str(owner or "").strip()


# ── who is writing ────────────────────────────────────────────────────────

def _authority():
    try:
        from src.tools.runtime.authority import active_request_authority
        return active_request_authority()
    except Exception:
        return None


@contextmanager
def actor(author: str, *, op: Optional[str] = None, job: Optional[str] = None,
          session: Optional[str] = None, reason: Optional[str] = None, outside: Optional[bool] = None):
    """Attribute skill writes in block. ``outside``: writer read outside content."""
    if author not in AUTHORS:
        raise ValueError(f"unknown author {author!r}")
    auth = _authority()
    token = _ACTOR.set({"author": author, "op": op, "job": job,
                        "session": session or (getattr(auth, "session_id", None) or None),
                        "reason": reason, "outside": outside})
    try:
        yield
    finally:
        _ACTOR.reset(token)


@contextmanager
def job_scope(job: Optional[str]):
    """Versions recorded in block carry ``job``."""
    token = _JOB.set(job or None)
    try:
        yield
    finally:
        _JOB.reset(token)


async def as_user(request: Request) -> None:
    """Router dependency: request's skill writes are user's (internal token = agent)."""
    from core.deps import is_agent_request
    author = "agent" if is_agent_request(request) else "user"
    _ACTOR.set({"author": author, "op": None, "job": None, "session": None, "reason": None, "outside": None})


@contextmanager
def approved_by_user():
    """Writes in block = user-saved card proposal."""
    token = _APPROVED.set(True)
    try:
        yield
    finally:
        _APPROVED.reset(token)


def _as_approval(who: Dict[str, Any]) -> Dict[str, Any]:
    proposer = who.get("author") or "agent"
    if proposer == "user" or who.get("op") in ("restore", "undo"):
        return who
    note = f"proposed by {HISTORY_PROPOSERS.get(proposer, proposer)}"
    if who.get("reason"):
        note += f": {who['reason']}"
    return dict(who, author="user", op="approve", reason=note[:300])


HISTORY_PROPOSERS = {"agent": "the agent", "audit": "the audit", "teacher": "the teacher",
                     "import": "an import", "system": "the app"}


def current() -> Dict[str, Any]:
    explicit = _ACTOR.get()
    if explicit:
        out = dict(explicit)
    else:
        auth = _authority()
        if auth is not None:
            out = {"author": "agent", "session": getattr(auth, "session_id", None) or None,
                   "job": getattr(auth, "request_id", None) or None, "op": None, "reason": None,
                   "outside": None}
        else:
            out = {"author": "system", "session": None, "job": None, "op": None, "reason": None,
                   "outside": None}
    if _JOB.get():
        out["job"] = _JOB.get()
    if _APPROVED.get():
        out = _as_approval(out)
    return out


# ── storage ───────────────────────────────────────────────────────────────

def history_root() -> Path:
    from src import constants
    return Path(constants.SKILL_HISTORY_DIR)


@contextmanager
def _db():
    root = history_root()
    root.mkdir(parents=True, exist_ok=True)
    with _DB_LOCK:
        conn = sqlite3.connect(str(root / "history.db"), timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            conn.executescript(_SCHEMA)
            yield conn
            conn.commit()
        finally:
            conn.close()


def _blob_path(digest: str) -> Path:
    return history_root() / "blobs" / digest[:2] / f"{digest}.md"


def _read_blob(digest: Optional[str]) -> Optional[str]:
    if not digest:
        return None
    try:
        return _blob_path(digest).read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return None


def _drop_unreferenced(conn, digests: Iterable[str]) -> None:
    for d in set(digests):
        if not d:
            continue
        if conn.execute("SELECT 1 FROM skill_versions WHERE hash=? LIMIT 1", (d,)).fetchone():
            continue
        try:
            _blob_path(d).unlink()
        except OSError:
            pass


def content_key(skill: Dict[str, Any]) -> str:
    """Hash of skill's HISTORY_FIELDS (new-version key)."""
    payload = {k: skill.get(k) for k in HISTORY_FIELDS}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def _parse(text: str):
    from src.skills.format import Skill
    return Skill.from_markdown(text)


def _fp_of(sk_dict: Dict[str, Any]) -> str:
    from src.skills.store import skill_trust_fingerprint
    return skill_trust_fingerprint(sk_dict)


# ── page versions (vault history) ─────────────────────────────────────────

def _page_id_for(owner, name: str) -> Optional[str]:
    """Id of ``owner``'s page ``Skills/<name>.md``."""
    from src.vault import skill_pages as pages
    try:
        path = pages.page_path(_owner(owner) or None, name)
        return pages.page_id_of(path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else None
    except Exception:
        return None


def _vault_rows(owner, page_id: str, limit: Optional[int] = None) -> List[Any]:
    from src.vault import history as vault_history
    from src.vault import store as vs
    with vault_history._db() as conn:
        return conn.execute("SELECT * FROM vault_versions WHERE owner_dir=? AND page_id=? ORDER BY id DESC LIMIT ?",
                            (vs.owner_dir_name(_owner(owner) or None), page_id,
                             -1 if limit is None else int(limit))).fetchall()


def _vault_text(owner, page_id: str, row) -> Optional[str]:
    from src.vault import history as vault_history
    data = vault_history._read_blob(row["owner_dir"], page_id, row["blob"])
    return data.decode("utf-8", errors="replace") if data is not None else None


def _marks(conn, owner: str, page_id: str) -> Dict[int, Any]:
    rows = conn.execute("SELECT * FROM skill_page_versions WHERE owner=? AND page_id=?", (owner, page_id)).fetchall()
    return {int(r["vv"]): r for r in rows}


def _page_versions(owner, name: str, page_id: Optional[str], limit: int = 200) -> List[Dict[str, Any]]:
    """Content versions of the page, newest first: ``{v, ts, author, op, ..., ckey, fp, text}``."""
    from src.vault import trust as vault_trust
    page_id = page_id or _page_id_for(owner, name)
    if not page_id:
        return []
    rows = _vault_rows(owner, page_id)
    with _db() as conn:
        marks = _marks(conn, _owner(owner), page_id)
    out: List[Dict[str, Any]] = []
    for i, r in enumerate(rows):
        if r["op"] in ("delete", "move") or r["blob"] is None:
            continue
        older = next((x for x in rows[i + 1:] if x["op"] not in ("delete", "move")), None)
        m = marks.get(int(r["id"]))
        if m is None and older is not None and older["hash"] == r["hash"]:
            continue
        text = _vault_text(owner, page_id, r)
        if text is None:
            continue
        d = _parse(text).to_dict()
        level = vault_trust._row_level(r)
        external = r["author"] in ("external", "user")
        out.append({
            "v": int(r["id"]), "ts": datetime.fromtimestamp(r["ts"], timezone.utc).isoformat(timespec="seconds"),
            "author": m["author"] if m else ("user" if external else ("system" if r["op"] == "baseline"
                                                                      else r["author"] if r["author"] in AUTHORS
                                                                      else "system")),
            "op": m["op"] if m else (r["op"] if r["op"] in ("baseline", "create") else "edit"),
            "job": m["job"] if m else r["job"],
            "reason": m["reason"] if m else (r["reason"] or ("changed outside Outis" if r["author"] == "external"
                                                             else None)),
            "size": r["size"],
            "outside": bool(m["outside"]) if m else not vault_trust.is_trusted(level),
            "user_trusted": bool(m["user_trusted"]) if m else False,
            "trusted_refs": m["trusted_refs"] if m else None,
            "ckey": content_key(d), "fp": _fp_of(d), "text": text, "hash": r["hash"],
        })
        if len(out) >= limit:
            break
    return out


# ── recording ─────────────────────────────────────────────────────────────

def record(owner, name: str, text: str, *, old_text: Optional[str] = None, op: str = "edit",
           outside: bool = False) -> Optional[int]:
    """Mark the page version just written with the skill's author / op. Never raises."""
    del old_text
    try:
        from src.vault import skill_pages as pages
        owner = _owner(owner)
        page_id = pages.page_id_of(text)
        if not page_id:
            return None
        latest = pages.latest_version(owner or None, page_id)
        if latest is None or latest[1] != _hash(text.encode("utf-8")):
            return None
        who = current()
        op = who.get("op") or op
        outside = bool(outside) or bool(who.get("outside"))
        d = _parse(text).to_dict()
        with _db() as conn:
            if conn.execute("SELECT 1 FROM skill_page_versions WHERE owner=? AND page_id=? AND vv=?",
                            (owner, page_id, latest[0])).fetchone():
                if outside:
                    conn.execute("UPDATE skill_page_versions SET outside=1 WHERE owner=? AND page_id=? AND vv=?",
                                 (owner, page_id, latest[0]))
                return latest[0]
            conn.execute(
                "INSERT INTO skill_page_versions (owner, name, page_id, vv, ts, author, op, job, session, reason,"
                " ckey, fp, outside) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (owner, name, page_id, latest[0], time.time(), who.get("author") or "system", op, who.get("job"),
                 who.get("session"), who.get("reason"), content_key(d), _fp_of(d), 1 if outside else 0))
        return latest[0]
    except Exception as exc:
        logger.warning("Skill history: recording %s failed: %s", name, exc)
        return None


def mark_outside(owner, name: str) -> None:
    """Latest text is from outside content (sticky flag set)."""
    try:
        with _db() as conn:
            last = conn.execute("SELECT page_id, vv, outside FROM skill_page_versions WHERE owner=? AND name=? "
                                "ORDER BY vv DESC LIMIT 1", (_owner(owner), name)).fetchone()
            if last is not None and not last["outside"]:
                conn.execute("UPDATE skill_page_versions SET outside=1 WHERE owner=? AND page_id=? AND vv=?",
                             (_owner(owner), last["page_id"], last["vv"]))
    except Exception as exc:
        logger.warning("Skill history: marking %s outside failed: %s", name, exc)


def set_trusted(owner, name: str, fp: Optional[str], refs: Optional[str], trusted: bool) -> None:
    """Mark versions with fingerprint ``fp`` (un)trusted; None clears all (old versions too)."""
    try:
        with _db() as conn:
            if trusted and fp:
                page_id = _page_id_for(owner, name)
                if page_id:
                    have = _marks(conn, _owner(owner), page_id)
                    for r in _vault_rows(owner, page_id, 200):
                        if int(r["id"]) in have or r["op"] in ("delete", "move"):
                            continue
                        text = _vault_text(owner, page_id, r)
                        d = _parse(text).to_dict() if text else None
                        if d is not None and _fp_of(d) == fp:
                            conn.execute(
                                "INSERT OR IGNORE INTO skill_page_versions (owner, name, page_id, vv, ts, author, op,"
                                " ckey, fp) VALUES (?,?,?,?,?,?,?,?,?)",
                                (_owner(owner), name, page_id, int(r["id"]), r["ts"],
                                 "user" if r["author"] in ("user", "external") else "system", "edit",
                                 content_key(d), fp))
                conn.execute("UPDATE skill_page_versions SET user_trusted=1, trusted_refs=? WHERE owner=? AND name=? "
                             "AND fp=?", (refs, _owner(owner), name, fp))
            elif not trusted:
                for table in ("skill_page_versions", "skill_versions"):
                    if fp is None:
                        conn.execute(f"UPDATE {table} SET user_trusted=0, trusted_refs=NULL WHERE owner=? "
                                     "AND name=?", (_owner(owner), name))
                    else:
                        conn.execute(f"UPDATE {table} SET user_trusted=0, trusted_refs=NULL WHERE owner=? "
                                     "AND name=? AND fp=?", (_owner(owner), name, fp))
    except Exception as exc:
        logger.warning("Skill history: trust mark of %s failed: %s", name, exc)


def rename(owner, old: str, new: str) -> None:
    if old == new:
        return
    with _db() as conn:
        for table in ("skill_versions", "skill_page_versions"):
            conn.execute(f"UPDATE {table} SET name=? WHERE owner=? AND name=?", (new, _owner(owner), old))


def purge_skill(owner, name: str) -> int:
    """Skill deleted for good: versions go too (page history: src/vault/skill_pages.remove)."""
    with _db() as conn:
        rows = conn.execute("SELECT hash FROM skill_versions WHERE owner=? AND name=?",
                            (_owner(owner), name)).fetchall()
        conn.execute("DELETE FROM skill_versions WHERE owner=? AND name=?", (_owner(owner), name))
        conn.execute("DELETE FROM skill_page_versions WHERE owner=? AND name=?", (_owner(owner), name))
        _drop_unreferenced(conn, [r["hash"] for r in rows])
    return len(rows)


def purge_owner(owner) -> int:
    owner = _owner(owner)
    if not owner:
        return 0
    with _db() as conn:
        rows = conn.execute("SELECT hash FROM skill_versions WHERE owner=?", (owner,)).fetchall()
        conn.execute("DELETE FROM skill_versions WHERE owner=?", (owner,))
        conn.execute("DELETE FROM skill_page_versions WHERE owner=?", (owner,))
        conn.execute("DELETE FROM skill_turn_marks WHERE owner=?", (owner,))
        _drop_unreferenced(conn, [r["hash"] for r in rows])
    return len(rows)


def rename_owner(old, new) -> int:
    old, new = _owner(old), _owner(new)
    if not old or not new or old == new:
        return 0
    with _db() as conn:
        n = conn.execute("UPDATE skill_versions SET owner=? WHERE owner=?", (new, old)).rowcount
        conn.execute("UPDATE OR IGNORE skill_page_versions SET owner=? WHERE owner=?", (new, old))
        conn.execute("DELETE FROM skill_page_versions WHERE owner=?", (old,))
        conn.execute("UPDATE OR IGNORE skill_turn_marks SET owner=? WHERE owner=?", (new, old))
        conn.execute("DELETE FROM skill_turn_marks WHERE owner=?", (old,))
    return int(n or 0)


# ── reading ───────────────────────────────────────────────────────────────

_VIEW_KEYS = ("v", "ts", "author", "op", "job", "reason", "size", "outside", "user_trusted")


def _view(row, current_ckey: Optional[str] = None) -> Dict[str, Any]:
    """Old (pre-page) version row; id shown negative."""
    return {"v": -int(row["id"]), "ts": datetime.fromtimestamp(row["ts"], timezone.utc).isoformat(timespec="seconds"),
            "author": row["author"], "op": row["op"], "job": row["job"], "reason": row["reason"],
            "size": row["size"], "outside": bool(row["outside"]), "user_trusted": bool(row["user_trusted"]),
            "current": bool(current_ckey) and row["ckey"] == current_ckey, "old": True}


def _legacy_rows(owner, name: str, limit: int = 200) -> List[Any]:
    with _db() as conn:
        return conn.execute("SELECT * FROM skill_versions WHERE owner=? AND name=? ORDER BY id DESC LIMIT ?",
                            (_owner(owner), name, max(1, min(int(limit), 1000)))).fetchall()


def history(owner, name: str, *, current_ckey: Optional[str] = None, limit: int = 200,
            page_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Skill versions, newest first: page versions, then old (pre-page) versions."""
    out, seen = [], False
    for item in _page_versions(owner, name, page_id, limit):
        view = {k: item[k] for k in _VIEW_KEYS}
        view["current"] = not seen and bool(current_ckey) and item["ckey"] == current_ckey
        seen = seen or view["current"]
        out.append(view)
    for r in _legacy_rows(owner, name, max(1, limit - len(out))) if len(out) < limit else []:
        item = _view(r, None if seen else current_ckey)
        seen = seen or item["current"]
        out.append(item)
    return out


def row(owner, name: str, v: int):
    """Old (pre-page) version row by its (positive) id."""
    with _db() as conn:
        r = conn.execute("SELECT * FROM skill_versions WHERE owner=? AND name=? AND id=?",
                         (_owner(owner), name, abs(int(v)))).fetchone()
    if r is None:
        raise HistoryError("No such version of this skill.")
    return r


def version(owner, name: str, v: int, *, page_id: Optional[str] = None) -> Dict[str, Any]:
    v = int(v)
    if v > 0:
        item = next((x for x in _page_versions(owner, name, page_id, 1000) if x["v"] == v), None)
        if item is None:
            raise HistoryError("No such version of this skill.")
        out = {k: item[k] for k in _VIEW_KEYS}
        out.update(text=item["text"], ckey=item["ckey"], fp=item["fp"], trusted_refs=item["trusted_refs"])
        return out
    r = row(owner, name, v)
    text = _read_blob(r["hash"])
    if text is None:
        raise HistoryError("The text of this version is no longer kept.")
    out = _view(r)
    out["text"] = text
    out["ckey"] = r["ckey"]
    out["fp"] = r["fp"]
    out["trusted_refs"] = r["trusted_refs"]
    return out


def latest_with_key(owner, name: str, ckey: str, *, page_id: Optional[str] = None) -> Optional[int]:
    item = next((x for x in _page_versions(owner, name, page_id, 1000) if x["ckey"] == ckey), None)
    if item is not None:
        return item["v"]
    with _db() as conn:
        r = conn.execute("SELECT id FROM skill_versions WHERE owner=? AND name=? AND ckey=? ORDER BY id DESC LIMIT 1",
                         (_owner(owner), name, ckey)).fetchone()
    return -int(r["id"]) if r else None


def job_changes(owner, job: str) -> List[Dict[str, Any]]:
    if not job:
        return []
    owner = _owner(owner)
    out: Dict[str, Dict[str, Any]] = {}
    with _db() as conn:
        rows = conn.execute("SELECT * FROM skill_page_versions WHERE owner=? AND job=? ORDER BY vv",
                            (owner, job)).fetchall()
        legacy = conn.execute("SELECT * FROM skill_versions WHERE owner=? AND job=? ORDER BY id",
                              (owner, job)).fetchall()
    for r in rows:
        item = out.get(r["name"])
        if item is None:
            before = next((int(x["id"]) for x in _vault_rows(owner, r["page_id"])
                           if int(x["id"]) < int(r["vv"]) and x["op"] not in ("delete", "move")), None)
            if before is None:
                old = _legacy_rows(owner, r["name"], 1)
                before = -int(old[0]["id"]) if old else None
            item = out[r["name"]] = {"name": r["name"], "ops": [], "authors": [], "first_v": int(r["vv"]),
                                     "before_v": before}
        item["ops"].append(r["op"])
        if r["author"] not in item["authors"]:
            item["authors"].append(r["author"])
        item["last_v"], item["last_ckey"] = int(r["vv"]), r["ckey"]
    with _db() as conn:
        for r in legacy:
            if r["name"] in out and out[r["name"]].get("_page", True) and out[r["name"]]["first_v"] > 0:
                continue
            item = out.get(r["name"])
            if item is None:
                before = conn.execute("SELECT id FROM skill_versions WHERE owner=? AND name=? AND id<? "
                                      "ORDER BY id DESC LIMIT 1", (owner, r["name"], r["id"])).fetchone()
                item = out[r["name"]] = {"name": r["name"], "ops": [], "authors": [], "first_v": -int(r["id"]),
                                         "before_v": -int(before["id"]) if before else None, "_page": False}
            item["ops"].append(r["op"])
            if r["author"] not in item["authors"]:
                item["authors"].append(r["author"])
            item["last_v"], item["last_ckey"] = -int(r["id"]), r["ckey"]
    for item in out.values():
        item.pop("_page", None)
    return list(out.values())


def diff_lines(old: str, new: str) -> List[Dict[str, Any]]:
    """Line diff rows [{t, s}]; ``~`` rows mark gaps."""
    import difflib
    out: List[Dict[str, Any]] = []
    a, b = (old or "").splitlines(), (new or "").splitlines()
    for group in difflib.SequenceMatcher(None, a, b, autojunk=False).get_grouped_opcodes(2):
        _tag, i1, _i2, j1, _j2 = group[0]
        if out or i1 or j1:
            out.append({"t": "~", "s": "", "a": i1 + 1, "b": j1 + 1})
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                out.extend({"t": " ", "s": s} for s in a[i1:i2])
                continue
            if tag in ("replace", "delete"):
                out.extend({"t": "-", "s": s} for s in a[i1:i2])
            if tag in ("replace", "insert"):
                out.extend({"t": "+", "s": s} for s in b[j1:j2])
    return out


def source_session(owner, name: str) -> str:
    """Chat the skill was first written in ('' = none recorded)."""
    try:
        with _db() as conn:
            got = conn.execute("SELECT session FROM skill_page_versions WHERE owner=? AND name=? AND session IS NOT "
                               "NULL AND session != '' ORDER BY ts, vv LIMIT 1", (_owner(owner), name)).fetchone()
    except Exception:
        return ""
    return str(got["session"]) if got else ""


def made_in(owner, session: str) -> List[str]:
    """Names of skills first written in chat ``session``."""
    session = str(session or "")
    if not session:
        return []
    try:
        with _db() as conn:
            rows = conn.execute("SELECT name, session FROM skill_page_versions WHERE owner=? AND session IS NOT NULL "
                                "AND session != '' ORDER BY ts, vv", (_owner(owner),)).fetchall()
    except Exception:
        return []
    first: Dict[str, str] = {}
    for r in rows:
        first.setdefault(r["name"], r["session"])
    return sorted(n for n, s in first.items() if s == session)


def mark_turn(owner, session: str, turn: str, kind: str) -> bool:
    """Add mark to turn (a user signal, or a review claim); False when present (claim taken once)."""
    global _last_turn_prune
    session, turn = str(session or ""), str(turn or "")
    if not session or not turn or not kind:
        return False
    try:
        with _db() as conn:
            now = time.time()
            if now - _last_turn_prune > 3600:
                from src.constants import SKILL_TURN_MARKS_KEEP_DAYS
                _last_turn_prune = now
                conn.execute("DELETE FROM skill_turn_marks WHERE ts < ?", (now - SKILL_TURN_MARKS_KEEP_DAYS * 86400,))
            cur = conn.execute("INSERT OR IGNORE INTO skill_turn_marks (owner, session, turn, kind, ts) "
                               "VALUES (?,?,?,?,?)", (_owner(owner), session, turn, str(kind)[:60], time.time()))
            return cur.rowcount == 1
    except Exception as exc:
        logger.warning("Skill history: marking turn %s failed: %s", turn[:12], exc)
        return False


def turn_marks(owner, session: str, turn: str) -> List[str]:
    """Turn's marks, oldest first."""
    with _db() as conn:
        rows = conn.execute("SELECT kind FROM skill_turn_marks WHERE owner=? AND session=? AND turn=? "
                            "ORDER BY ts, rowid", (_owner(owner), str(session or ""), str(turn or ""))).fetchall()
    return [r["kind"] for r in rows]


def signals_since(owner, since: float, kinds: Iterable[str]) -> List[Dict[str, Any]]:
    """Owner's turn signals of ``kinds`` at or after ``since``: [{session, turn, kind, ts}], oldest first."""
    kinds = [str(k) for k in kinds or () if k]
    if not kinds:
        return []
    with _db() as conn:
        rows = conn.execute(
            "SELECT session, turn, kind, ts FROM skill_turn_marks WHERE owner=? AND ts>=? AND kind IN ("
            + ",".join("?" * len(kinds)) + ") ORDER BY ts, rowid", (_owner(owner), float(since), *kinds)).fetchall()
    return [{"session": r["session"], "turn": r["turn"], "kind": r["kind"], "ts": float(r["ts"])} for r in rows]


def _register_turn_marks() -> None:
    """Turn marks for ``vault.uses.corrected`` (vault sits below skills: read through a core hook)."""
    from core import hooks
    from src.vault.uses import TURN_MARKS_HOOK
    hooks.register(TURN_MARKS_HOOK, signals_since)


_register_turn_marks()
