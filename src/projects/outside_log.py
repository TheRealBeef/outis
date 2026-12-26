"""Session summaries from outside agents (Claude Code, ...) into a project Log or a chat.

Body ``{project? | folder + machine, chat?, text, kind?, session?, commits?, agent?}``.

- Project: explicit ``project`` (id or exact name), else the session's ``folder`` on ``machine`` matched against
  project code locations (same machine, folder equal to or under the location path; longest path wins; a tie
  between projects = ask for ``project``). Structural match only; the text is never read for routing.
- Posted text is outside content: the Log line is written under a pinned ``untrusted:outside agent`` level
  (page history, so the agent reads it as outside text); a chat row carries ``trusted: False`` like automation
  output. Author = ``"<agent> on <machine>"`` (default agent "Claude Code").
- Caps: body, text, commits, per-owner posts per hour (``LOG_API_*``).
"""
from __future__ import annotations

import json
import logging
import posixpath
import re
import threading
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Tuple

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src import constants as C

logger = logging.getLogger(__name__)

_MACHINE_RE = re.compile(C.MACHINE_NAME_RE)
_AGENT_RE = re.compile(C.LOG_API_AGENT_RE)
_KIND_RE = re.compile(r"[A-Za-z][A-Za-z0-9 ._-]{0,%d}" % (C.LOG_API_MAX_KIND_CHARS - 1))
_SHA_RE = re.compile(r"[0-9a-fA-F]{7,40}")
_SESSION_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,%d}" % (C.LOG_API_MAX_SESSION_CHARS - 1))
_CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_KEYS = frozenset({"project", "folder", "machine", "chat", "text", "kind", "session", "commits", "agent"})
_RATE: Dict[str, Deque[float]] = {}
_RATE_LOCK = threading.Lock()


class LogError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code = status, code


# ── body ──────────────────────────────────────────────────────────────────

def _str(body: Dict[str, Any], key: str) -> str:
    value = body.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise LogError(400, "invalid_request", f"'{key}' must be a string")
    return value.strip()


def validate(body: Any) -> Dict[str, Any]:
    """Clean body or LogError(400)."""
    if not isinstance(body, dict):
        raise LogError(400, "invalid_request", "Body must be a JSON object")
    extra = sorted(set(body) - _KEYS)
    if extra:
        raise LogError(400, "invalid_request", f"Unknown field(s): {', '.join(extra)}")
    text = _CTRL_RE.sub("", _str(body, "text")).strip()
    if not text:
        raise LogError(400, "invalid_request", "'text' is required")
    if len(text) > C.LOG_API_MAX_TEXT_CHARS:
        raise LogError(413, "too_large", f"'text' is over {C.LOG_API_MAX_TEXT_CHARS} characters")
    machine = _str(body, "machine").lower()
    if not machine or not _MACHINE_RE.fullmatch(machine):
        raise LogError(400, "invalid_request", "'machine' is required (lower-case machine name)")
    folder = _str(body, "folder")
    if folder:
        if not folder.startswith("/") or "\x00" in folder or len(folder) > 4096:
            raise LogError(400, "invalid_request", "'folder' must be an absolute path")
        folder = posixpath.normpath(folder)
    agent = _str(body, "agent") or C.LOG_API_DEFAULT_AGENT
    if not _AGENT_RE.fullmatch(agent):
        raise LogError(400, "invalid_request", "'agent' must be a short plain name")
    kind = _str(body, "kind") or C.LOG_API_DEFAULT_KIND
    if not _KIND_RE.fullmatch(kind):
        raise LogError(400, "invalid_request", "'kind' must be a short plain word")
    session = _str(body, "session")
    if session and not _SESSION_RE.fullmatch(session):
        raise LogError(400, "invalid_request", "'session' must be a plain id")
    commits = body.get("commits") or []
    if not isinstance(commits, list) or not all(isinstance(c, str) and _SHA_RE.fullmatch(c.strip())
                                                for c in commits):
        raise LogError(400, "invalid_request", "'commits' must be a list of commit hashes")
    if len(commits) > C.LOG_API_MAX_COMMITS:
        raise LogError(413, "too_large", f"At most {C.LOG_API_MAX_COMMITS} commits")
    project, chat = _str(body, "project"), _str(body, "chat")
    if not (project or folder or chat):
        raise LogError(400, "invalid_request", "Name a 'project', a 'folder' to match, or a 'chat'")
    return {"text": text, "machine": machine, "folder": folder, "agent": agent, "kind": kind,
            "session": session, "commits": [c.strip().lower()[:12] for c in commits],
            "project": project, "chat": chat}


def author_of(clean: Dict[str, Any]) -> str:
    return f"{clean['agent']} on {clean['machine']}"


# ── project choice ────────────────────────────────────────────────────────

def _active_rows(db, owner: str):
    from core.database import Project
    from src.projects import store as projects
    return projects._query(db, owner).filter(Project.status == projects.ACTIVE).all()


def match_project(owner: Optional[str], machine: str, folder: str) -> Tuple[Optional[Dict[str, str]], List[str]]:
    """``({"id", "name"} | None, tied project names)``: active project whose location holds ``folder``."""
    from src.projects import code as project_code
    folder = posixpath.normpath(folder)
    best: Dict[str, Tuple[int, str]] = {}
    for loc in project_code.locations_of(owner or "", machine=machine, live=True):
        if project_code.path_inside(folder, loc["path"]):
            depth = len(posixpath.normpath(loc["path"]))
            if depth > best.get(loc["pid"], (-1, ""))[0]:
                best[loc["pid"]] = (depth, loc["project"])
    if not best:
        return None, []
    top = max(d for d, _n in best.values())
    winners = [(pid, name) for pid, (d, name) in best.items() if d == top]
    if len(winners) > 1:
        return None, sorted(name for _pid, name in winners)
    return {"id": winners[0][0], "name": winners[0][1]}, []


def find_project(owner: Optional[str], ref: str) -> Dict[str, str]:
    """Active project by id or exact name (case ignored); LogError otherwise."""
    from src.projects import store as projects
    db = projects._db()
    try:
        rows = _active_rows(db, owner or "")
    finally:
        db.close()
    for row in rows:
        if row.id == ref:
            return {"id": row.id, "name": row.name}
    named = [r for r in rows if (r.name or "").strip().casefold() == ref.casefold()]
    if len(named) == 1:
        return {"id": named[0].id, "name": named[0].name}
    if len(named) > 1:
        raise LogError(409, "ambiguous", "Several projects have that name; send the project id")
    raise LogError(404, "not_found", "No active project with that id or name")


def choose_project(owner: Optional[str], clean: Dict[str, Any]) -> Optional[Dict[str, str]]:
    if clean["project"]:
        return find_project(owner, clean["project"])
    if not clean["folder"]:
        return None
    found, tied = match_project(owner, clean["machine"], clean["folder"])
    if tied:
        raise LogError(409, "ambiguous", "The folder matches several projects (" + ", ".join(tied)
                       + "); send 'project'")
    if found is None and not clean["chat"]:
        raise LogError(404, "no_match", f"No project has a location on {clean['machine']} holding that folder; "
                                        "add one in the project's Code section or send 'project'")
    return found


# ── writing ───────────────────────────────────────────────────────────────

def _tail(clean: Dict[str, Any]) -> str:
    bits = []
    if clean["session"]:
        bits.append(f"session {clean['session']}")
    if clean["commits"]:
        bits.append("commits " + ", ".join(clean["commits"]))
    return f" [{'; '.join(bits)}]" if bits else ""


def log_line_text(clean: Dict[str, Any]) -> str:
    """One Log line: the summary's lines joined, session / commits after it."""
    flat = " / ".join(part.strip(" -*\t") for part in clean["text"].splitlines() if part.strip(" -*\t"))
    return flat + _tail(clean)


def chat_message(clean: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    text = f"**{author_of(clean)}** ({clean['kind']})\n\n{clean['text']}"
    tail = _tail(clean)
    if tail:
        text += f"\n\n{tail.strip()}"
    meta = {"source": author_of(clean), "trusted": False, "tool_gate_untrusted": True,
            "outside_log": {"machine": clean["machine"], "agent": clean["agent"], "session": clean["session"],
                            "commits": clean["commits"]}}
    return text, meta


def write_chat(owner: Optional[str], session_id: str, clean: Dict[str, Any], session_manager) -> str:
    """Assistant row in the owner's chat (outside content); returns its id."""
    from core.database import Session as DbSession, SessionLocal
    from core.models import ChatMessage as MemChatMessage
    with SessionLocal() as db:
        row = db.query(DbSession).filter(DbSession.id == session_id).first()
        if row is None or (row.owner or "") != (owner or ""):
            raise LogError(404, "not_found", "No such chat")
    try:
        from src.projects import store as projects
        info = projects.project_of_session(session_id, owner or "")
    except Exception:
        info = None
    if info is not None and info.get("status") != projects.ACTIVE:
        raise LogError(409, "archived", "The chat's project is archived")
    text, meta = chat_message(clean)
    if session_manager is None:
        raise LogError(503, "unavailable", "Chats are not available")
    posted = MemChatMessage("assistant", text, metadata=dict(meta))
    session_manager.add_message(session_id, posted)
    return str((posted.metadata or {}).get("_db_id") or "")


def take_rate(owner: Optional[str], now: Optional[float] = None) -> bool:
    """False when the owner posted LOG_API_MAX_PER_HOUR times in the last hour."""
    now = time.time() if now is None else now
    with _RATE_LOCK:
        q = _RATE.setdefault(owner or "", deque())
        while q and q[0] <= now - 3600:
            q.popleft()
        if len(q) >= C.LOG_API_MAX_PER_HOUR:
            return False
        q.append(now)
        return True


def post(owner: Optional[str], body: Any, *, session_manager=None) -> Dict[str, Any]:
    clean = validate(body)
    target = choose_project(owner, clean)
    if not take_rate(owner):
        raise LogError(429, "rate_limited", f"Over {C.LOG_API_MAX_PER_HOUR} posts in the last hour")
    out: Dict[str, Any] = {"ok": True, "author": author_of(clean), "project": None, "log": None, "chat": None}
    if target is not None:
        try:
            from src.projects import spot
            from src.vault import trust as vault_trust
            written = spot.append_log(owner, target["id"], log_line_text(clean), author=author_of(clean),
                                      kind=clean["kind"], trust=vault_trust.OUTSIDE_AGENT)
        except LogError:
            raise
        except Exception as exc:
            logger.warning("outside log for %s not written: %s", target["id"], type(exc).__name__)
            raise LogError(500, "write_failed", "The project Log could not be written")
        out["project"], out["log"] = target, {k: written.get(k) for k in ("path", "line") if k in written}
    if clean["chat"]:
        out["chat"] = {"id": clean["chat"], "message_id": write_chat(owner, clean["chat"], clean, session_manager)}
    logger.info("outside log: owner=%s project=%s chat=%s chars=%d commits=%d", owner or "-",
                (target or {}).get("id", "-"), "yes" if clean["chat"] else "no", len(clean["text"]),
                len(clean["commits"]))
    return out


# ── route ─────────────────────────────────────────────────────────────────

def setup_log_routes(session_manager=None):
    router = APIRouter(prefix="/api/v1", tags=["log"])

    def _error(status: int, code: str, message: str) -> JSONResponse:
        return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})

    @router.post("/log")
    async def post_log(request: Request):
        import asyncio
        from core.deps import effective_user, is_delegated_credential, require_user
        if is_delegated_credential(request):
            if C.API_TOKEN_LOG_SCOPE not in set(getattr(request.state, "api_token_scopes", []) or []):
                return _error(403, "forbidden", f"API token is not scoped for {C.API_TOKEN_LOG_SCOPE}")
            owner = getattr(request.state, "api_token_owner", None)
            if not owner:
                return _error(403, "forbidden", "API token has no owner")
        else:
            require_user(request)
            owner = effective_user(request) or None
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > C.LOG_API_MAX_BODY_BYTES:
            return _error(413, "too_large", "Request body is too large")
        raw, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > C.LOG_API_MAX_BODY_BYTES:
                return _error(413, "too_large", "Request body is too large")
            raw.append(chunk)
        try:
            body = json.loads(b"".join(raw) or b"null")
        except ValueError:
            return _error(400, "invalid_request", "Body must be JSON")
        try:
            return await asyncio.to_thread(post, owner, body, session_manager=session_manager)
        except LogError as exc:
            return _error(exc.status, exc.code, str(exc))

    return router
