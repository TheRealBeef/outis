"""A project's code: forge repo, where it lives, agent work mode, issue sync, board summary.

Stored as JSON in ``projects.code``.

Interface (other modules code against this):

- ``get_code(owner, pid) -> dict``: stored, validated shape (``EMPTY`` defaults filled):
  ``{"repo": {"full_name", "default_branch", "url"} | None,
     "locations": [{"id", "machine", "path", "role", "note",
                    "claude_code": {"commands": [str], "tmux_session": str} | None}],
     "agent_work": {"mode": none|sandbox|host_path, "host_path", "machine"},
     "issues_sync": {"enabled": bool, "task_list_id", "last_sync"},
     "notes": str,
     "summary": {"tldr", "size": ""|S|M|L|XL, "size_reason", "updated_at", "by"},
     "setup": {"state": ""|running|done|failed, "at", "message", "log"}}``
- ``set_code(owner, pid, patch, *, by="user") -> dict``: top-level keys of ``patch`` replace stored ones
  (``None`` clears one); validated (``CodeError``, status 400); returns ``get_code``. ``by="user"`` can't set
  ``issues_sync.task_list_id`` / ``last_sync`` nor ``setup`` (kept).
- ``set_issues_sync(owner, pid, **fields)`` (ISSUES): ``enabled`` / ``task_list_id`` / ``last_sync``.
- ``set_summary(owner, pid, *, tldr=, size=, size_reason=, by="agent"|"user")`` (BOARD).
- ``code_summary(owner, pid) -> dict`` (cards, agent context): ``{"linked", "repo", "where": [{"id",
  "machine", "role", "path", "claude_code", "tmux_session"}], "agent_work", "issues": {"enabled",
  "task_list_id", "open", "done", "last_sync"}, "notes", "summary", "setup"}``.
- ``context_lines(owner, pid)``: agent Code block.
- ``host_workdir(workspace)``: Run on host start folder for a host_path project's chats ("" otherwise).

Routes (``src/projects/code_routes.py``): ``GET /api/projects/{pid}/code`` -> ``{"code", "summary", "forge":
{"configured", "url"}, "machines": [names]}``; ``PUT`` same path, body = patch (human only, never an
API token) -> same shape + ``"warnings"``; ``POST /api/projects/{pid}/code/setup`` (human) starts the sandbox
clone + venv + install, poll ``GET`` (``code.setup``).
"""
from __future__ import annotations

import json
import logging
import posixpath
import re
import secrets
import threading
from typing import Any, Dict, List, Optional

from core.timefmt import now_iso
from src import constants as C

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_REPO_RE = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
_BRANCH_RE = re.compile(r"(?!.*\.\.)(?!-)(?!/)[A-Za-z0-9._/-]{1,200}(?<!/)(?<!\.lock)")
_MACHINE_RE = re.compile(C.MACHINE_NAME_RE)
_SESSION_RE = re.compile(C.CC_SESSION_NAME_RE)
_LOC_ID_RE = re.compile(r"loc_[0-9a-f]{4,16}")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_CTRL_KEEP_NL_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")
SETUP_STATES = ("", "running", "done", "failed")
_TOP_KEYS = ("repo", "locations", "agent_work", "issues_sync", "notes", "summary", "setup")
_RUNNING: set = set()
_TASKS: set = set()


class CodeError(Exception):
    """``status`` = HTTP status routes answer with."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def empty() -> Dict[str, Any]:
    return {"repo": None, "locations": [],
            "agent_work": {"mode": "none", "host_path": "", "machine": ""},
            "issues_sync": {"enabled": False, "task_list_id": "", "last_sync": ""},
            "notes": "", "summary": {"tldr": "", "size": "", "size_reason": "", "updated_at": "", "by": ""},
            "setup": {"state": "", "at": "", "message": "", "log": ""}}


# ── validation ────────────────────────────────────────────────────────────

def _text(value: Any, label: str, limit: int = C.PROJECT_CODE_TEXT_MAX, *, lines: bool = False) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise CodeError(f"{label} must be text.")
    text = value.strip()
    if len(text) > limit:
        raise CodeError(f"{label} is too long (at most {limit} characters).")
    return (_CTRL_KEEP_NL_RE if lines else _CTRL_RE).sub("" if lines else " ", text).strip()


def machine_names() -> List[str]:
    """Settings > Integrations > Machines names."""
    from src.machines import store as machines_store
    return [str(n) for n in machines_store.names()]


def _machine(value: Any, label: str, known: Optional[List[str]], *, required: bool = True) -> str:
    name = _text(value, label, 64).lower()
    if not name:
        if required:
            raise CodeError(f"{label}: pick a machine.")
        return ""
    if not _MACHINE_RE.fullmatch(name):
        raise CodeError(f"{label} must be a machine name (a-z, digits, _ -; at most 32).")
    if known is not None and name not in known:
        raise CodeError(f"{label}: no machine named {name} (add it in Settings > Integrations > Machines).")
    return name


def _abs_path(value: Any, label: str, *, required: bool = True) -> str:
    path = _text(value, label)
    if not path:
        if required:
            raise CodeError(f"{label}: give the folder's full path.")
        return ""
    if not (path.startswith("/") or path.startswith("~/") or re.match(r"[A-Za-z]:[\\/]", path)):
        raise CodeError(f"{label} must be a full path (/..., ~/... or C:\\...).")
    return path


def _repo(value: Any) -> Optional[Dict[str, str]]:
    if value is None or value == "" or value == {}:
        return None
    if isinstance(value, str):
        value = {"full_name": value}
    if not isinstance(value, dict):
        raise CodeError("repo must be {full_name, default_branch?}.")
    full = _text(value.get("full_name"), "Repository", 201).strip("/")
    if full.endswith(".git"):
        full = full[:-4]
    if not _REPO_RE.fullmatch(full) or ".." in full:
        raise CodeError("Repository must be owner/name on the forge.")
    branch = _text(value.get("default_branch"), "Default branch", 200) or "main"
    if not _BRANCH_RE.fullmatch(branch):
        raise CodeError("Default branch is not a valid branch name.")
    return {"full_name": full, "default_branch": branch, "url": repo_url(full)}


def repo_url(full_name: str) -> str:
    try:
        from src.integrations import forge
        base = forge.forge_url()
    except Exception:
        base = ""
    return f"{base}/{full_name}" if base and full_name else ""


def _claude_code(value: Any, fallback_session: str) -> Optional[Dict[str, Any]]:
    if value is None or value == {} or value is False:
        return None
    if not isinstance(value, dict):
        raise CodeError("Claude Code must be {commands, tmux_session}.")
    raw = value.get("commands") or []
    if isinstance(raw, str):
        raise CodeError("Claude Code commands must be a list of lines.")
    if not isinstance(raw, list) or len(raw) > C.CC_COMMANDS_MAX:
        raise CodeError(f"Claude Code takes at most {C.CC_COMMANDS_MAX} command lines.")
    commands = []
    for line in raw:
        if not isinstance(line, str):
            raise CodeError("Each Claude Code command must be one line of text.")
        if "\n" in line.strip() or "\r" in line:
            raise CodeError("Each Claude Code command must be one line.")
        text = _text(line, "Claude Code command", C.CC_COMMAND_MAX_CHARS)
        if text:
            commands.append(text)
    if not commands:
        raise CodeError("Claude Code needs at least one command line (e.g. claude --continue).")
    session = _text(value.get("tmux_session"), "tmux session", 64) or fallback_session
    if not _SESSION_RE.fullmatch(session or ""):
        raise CodeError("tmux session must be 1-64 letters, digits, _ - (not starting with -).")
    return {"commands": commands, "tmux_session": session}


def _session_from(path: str, repo: Optional[Dict[str, str]]) -> str:
    base = (repo or {}).get("full_name", "").rsplit("/", 1)[-1] or posixpath.basename(path.rstrip("/\\"))
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", base).strip("-")[:64]
    return name or "outis"


def _locations(value: Any, repo: Optional[Dict[str, str]], known: Optional[List[str]]) -> List[Dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise CodeError("locations must be a list.")
    if len(value) > C.PROJECT_CODE_MAX_LOCATIONS:
        raise CodeError(f"At most {C.PROJECT_CODE_MAX_LOCATIONS} places.")
    out, ids, sessions = [], set(), {}
    for i, item in enumerate(value, 1):
        if not isinstance(item, dict):
            raise CodeError("Each place must be {machine, path, role, note?, claude_code?}.")
        label = f"Place {i}"
        machine = _machine(item.get("machine"), f"{label} machine", known)
        path = _abs_path(item.get("path"), f"{label} path")
        role = _text(item.get("role"), f"{label} role", 20) or "dev"
        if role not in C.PROJECT_CODE_ROLES:
            raise CodeError(f"{label} role must be one of {', '.join(C.PROJECT_CODE_ROLES)}.")
        lid = str(item.get("id") or "")
        if not _LOC_ID_RE.fullmatch(lid) or lid in ids:
            lid = "loc_" + secrets.token_hex(3)
        ids.add(lid)
        cc = _claude_code(item.get("claude_code"), _session_from(path, repo))
        if cc is not None and not path.startswith("/"):
            raise CodeError(f"{label}: a Claude Code place needs a path starting with / (the machine's folder).")
        if cc is not None:
            key = (machine, cc["tmux_session"])
            if key in sessions:
                raise CodeError(f"{label}: tmux session {cc['tmux_session']} is already used on {machine}.")
            sessions[key] = lid
        out.append({"id": lid, "machine": machine, "path": path, "role": role,
                    "note": _text(item.get("note"), f"{label} note"), "claude_code": cc})
    return out


def _agent_work(value: Any, known: Optional[List[str]]) -> Dict[str, str]:
    if value is None:
        return dict(empty()["agent_work"])
    if not isinstance(value, dict):
        raise CodeError("agent_work must be {mode, host_path?, machine?}.")
    mode = _text(value.get("mode"), "Agent work", 20) or "none"
    if mode not in C.PROJECT_CODE_AGENT_MODES:
        raise CodeError(f"Agent work must be one of {', '.join(C.PROJECT_CODE_AGENT_MODES)}.")
    if mode != "host_path":
        return {"mode": mode, "host_path": "", "machine": ""}
    path = _abs_path(value.get("host_path"), "Host path")
    if not path.startswith("/"):
        raise CodeError("Host path must start with / (a folder on the Run on host machine).")
    return {"mode": mode, "host_path": path,
            "machine": _machine(value.get("machine"), "Host machine", known, required=False)}


def _issues_sync(value: Any, old: Dict[str, Any], *, system: bool) -> Dict[str, Any]:
    out = dict(empty()["issues_sync"])
    out.update({k: old.get(k, out[k]) for k in out})
    if value is None:
        out["enabled"] = False
        return out
    if not isinstance(value, dict):
        raise CodeError("issues_sync must be {enabled}.")
    if "enabled" in value:
        out["enabled"] = bool(value.get("enabled"))
    if system:
        for k in ("task_list_id", "last_sync"):
            if k in value:
                out[k] = _text(value.get(k), k, 100)
    return out


def _summary(value: Any, old: Dict[str, Any], by: str) -> Dict[str, str]:
    out = dict(empty()["summary"])
    if value is None:
        return out
    if not isinstance(value, dict):
        raise CodeError("summary must be {tldr, size, size_reason}.")
    out.update({k: str(old.get(k) or "") for k in out})
    if "tldr" in value:
        out["tldr"] = _text(value.get("tldr"), "TLDR", C.PROJECT_CODE_TLDR_MAX, lines=True)
    if "size" in value:
        size = _text(value.get("size"), "Size", 4).upper()
        if size and size not in C.PROJECT_CODE_SIZES:
            raise CodeError(f"Size must be one of {', '.join(C.PROJECT_CODE_SIZES)}.")
        out["size"] = size
    if "size_reason" in value:
        out["size_reason"] = _text(value.get("size_reason"), "Size reason")
    out["updated_at"], out["by"] = now_iso(), by
    return out


def _setup(value: Any) -> Dict[str, str]:
    out = dict(empty()["setup"])
    if isinstance(value, dict):
        state = str(value.get("state") or "")
        out.update(state=state if state in SETUP_STATES else "", at=str(value.get("at") or "")[:40],
                   message=str(value.get("message") or "")[:C.PROJECT_CODE_TEXT_MAX],
                   log=str(value.get("log") or "")[-C.PROJECT_CODE_SETUP_LOG_CHARS:])
    return out


def validate(patch: Any, old: Optional[Dict[str, Any]] = None, *, by: str = "user",
             known: Any = "lookup") -> Dict[str, Any]:
    """Merged + validated code dict (``old`` = stored, already valid)."""
    if not isinstance(patch, dict):
        raise CodeError("Send a JSON object.")
    unknown = sorted(set(patch) - set(_TOP_KEYS))
    if unknown:
        raise CodeError(f"Unknown field(s): {', '.join(unknown)}.")
    old = old or empty()
    system = by == "system"
    if known == "lookup":
        known = machine_names()
    out = {k: old.get(k, v) for k, v in empty().items()}
    if "repo" in patch:
        out["repo"] = _repo(patch["repo"])
    if "locations" in patch:
        out["locations"] = _locations(patch["locations"], out["repo"], known)
    if "agent_work" in patch:
        out["agent_work"] = _agent_work(patch["agent_work"], known)
    if "issues_sync" in patch:
        out["issues_sync"] = _issues_sync(patch["issues_sync"], old.get("issues_sync") or {}, system=system)
    if "notes" in patch:
        out["notes"] = _text(patch["notes"], "Notes", C.PROJECT_CODE_NOTES_MAX, lines=True)
    if "summary" in patch:
        out["summary"] = _summary(patch["summary"], old.get("summary") or {}, "agent" if by == "agent" else
                                  "user" if by == "user" else by)
    if "setup" in patch and system:
        out["setup"] = _setup(patch["setup"])
    if out["issues_sync"]["enabled"] and not (out["repo"] or {}).get("full_name"):
        raise CodeError("Issue sync needs a linked repository.")
    if out["agent_work"]["mode"] == "sandbox" and not (out["repo"] or {}).get("full_name"):
        raise CodeError("Sandbox clone needs a linked repository.")
    return out


# ── storage ───────────────────────────────────────────────────────────────

def _load(raw: Any) -> Dict[str, Any]:
    """Stored JSON as a full dict; broken / missing = empty (never raises)."""
    try:
        data = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        data = {}
    out = empty()
    if isinstance(data, dict):
        for k, v in out.items():
            if isinstance(v, dict) and isinstance(data.get(k), dict):
                out[k] = {**v, **{kk: data[k].get(kk, vv) for kk, vv in v.items()}}
            elif k in data and (data[k] is None or isinstance(data[k], type(v)) or (k == "repo" and
                                                                                   isinstance(data[k], dict))):
                out[k] = data[k]
    if isinstance(out.get("repo"), dict):
        out["repo"] = {**out["repo"], "url": repo_url(str(out["repo"].get("full_name") or ""))}
    return out


def _row(db, owner: Optional[str], pid: str, *, write: bool):
    from src.projects import store as projects
    row = projects._row(db, owner or "", pid, statuses=(projects.ACTIVE, projects.ARCHIVED))
    if write:
        projects._writable(row)
    return row


def _wrap(fn):
    def inner(*a, **kw):
        from src.projects import store as projects
        try:
            return fn(*a, **kw)
        except projects.ProjectError as exc:
            raise CodeError(str(exc), exc.status)
    inner.__name__, inner.__doc__ = fn.__name__, fn.__doc__
    return inner


@_wrap
def get_code(owner: Optional[str], pid: str) -> Dict[str, Any]:
    from src.projects import store as projects
    db = projects._db()
    try:
        return _load(_row(db, owner, pid, write=False).code)
    finally:
        db.close()


def _write(owner: Optional[str], pid: str, patch: Dict[str, Any], *, by: str,
           known: Any = "lookup", require_active: bool = True) -> Dict[str, Any]:
    from src.projects import store as projects
    with _LOCK:
        db = projects._db()
        try:
            row = _row(db, owner, pid, write=require_active)
            new = validate(patch, _load(row.code), by=by, known=known)
            row.code = json.dumps(new, separators=(",", ":"))
            db.commit()
        finally:
            db.close()
    try:
        from src.projects import events
        events.publish(str(owner or "").strip(), pid, "code")
    except Exception:
        logger.debug("project ping skipped", exc_info=True)
    return _load(json.dumps(new))


@_wrap
def set_code(owner: Optional[str], pid: str, patch: Any, *, by: str = "user") -> Dict[str, Any]:
    """Validated top-level replace; see module doc."""
    if not isinstance(patch, dict):
        raise CodeError("Send a JSON object.")
    if by != "system":
        patch = {k: v for k, v in patch.items() if k != "setup"}
    return _write(owner, pid, patch, by=by)


@_wrap
def set_issues_sync(owner: Optional[str], pid: str, **fields) -> Dict[str, Any]:
    """ISSUES: ``enabled`` / ``task_list_id`` / ``last_sync``."""
    cur = get_code(owner, pid)["issues_sync"]
    out = _write(owner, pid, {"issues_sync": {**cur, **fields}}, by="system", known=None,
                 require_active=False)
    from src.integrations import forge_issues_sync
    forge_issues_sync.forget_synced_lists()
    return out


@_wrap
def set_summary(owner: Optional[str], pid: str, *, by: str = "agent", **fields) -> Dict[str, Any]:
    """BOARD: ``tldr`` / ``size`` / ``size_reason``."""
    return _write(owner, pid, {"summary": fields}, by=by, known=None, require_active=False)


@_wrap
def restore_summary(owner: Optional[str], pid: str, summary: Dict[str, Any]) -> None:
    """Undo of an agent card change: the summary as it was, its writer kept (a user-set one stays the user's)."""
    from src.projects import store as projects
    with _LOCK:
        db = projects._db()
        try:
            row = _row(db, owner, pid, write=True)
            data = _load(row.code)
            data["summary"] = {k: str((summary or {}).get(k) or "") for k in empty()["summary"]}
            row.code = json.dumps(data, separators=(",", ":"))
            db.commit()
        finally:
            db.close()
    projects._events.publish(str(owner or "").strip(), pid, "code")


def _set_setup(owner: Optional[str], pid: str, **fields) -> None:
    try:
        cur = get_code(owner, pid)["setup"]
        _write(owner, pid, {"setup": {**cur, **fields, "at": now_iso()}}, by="system", known=None,
               require_active=False)
    except Exception:
        logger.warning("project %s setup state not saved", pid, exc_info=True)


# ── summary + agent context ───────────────────────────────────────────────

def _task_counts(owner: Optional[str], list_id: str) -> Dict[str, Optional[int]]:
    if not list_id:
        return {"open": None, "done": None}
    try:
        from core import database
        from core.database import TaskItem
        with database.SessionLocal() as db:
            q = db.query(TaskItem.status).filter(TaskItem.list_id == list_id, TaskItem.deleted_at.is_(None),
                                                 TaskItem.parent_id.is_(None))
            if owner:
                q = q.filter(TaskItem.owner == owner)
            states = [s for (s,) in q.all()]
        return {"open": sum(1 for s in states if (s or 0) == 0), "done": sum(1 for s in states if s == 2)}
    except Exception:
        logger.debug("task counts not read", exc_info=True)
        return {"open": None, "done": None}


def summary_of(code: Dict[str, Any], owner: Optional[str] = None, *, with_counts: bool = True) -> Dict[str, Any]:
    """``with_counts`` False: issue open / done left None (list rows; the board counts them with its task read)."""
    sync = code.get("issues_sync") or {}
    counts = _task_counts(owner, str(sync.get("task_list_id") or "")) if sync.get("enabled") and with_counts else \
        {"open": None, "done": None}
    return {
        "linked": bool((code.get("repo") or {}).get("full_name")),
        "repo": code.get("repo"),
        "where": [{"id": loc["id"], "machine": loc["machine"], "role": loc["role"], "path": loc["path"],
                   "claude_code": bool(loc.get("claude_code")),
                   "tmux_session": (loc.get("claude_code") or {}).get("tmux_session", "")}
                  for loc in code.get("locations") or []],
        "agent_work": code.get("agent_work"),
        "issues": {"enabled": bool(sync.get("enabled")), "task_list_id": sync.get("task_list_id") or "",
                   "last_sync": sync.get("last_sync") or "", **counts},
        "notes": code.get("notes") or "", "summary": code.get("summary"), "setup": code.get("setup"),
    }


@_wrap
def code_summary(owner: Optional[str], pid: str) -> Dict[str, Any]:
    return summary_of(get_code(owner, pid), owner)


def _has_any(code: Dict[str, Any]) -> bool:
    return bool((code.get("repo") or {}).get("full_name") or code.get("locations")
                or (code.get("agent_work") or {}).get("mode", "none") != "none" or code.get("notes"))


def context_lines(owner: Optional[str], pid: str, raw: Any = None) -> List[str]:
    """Compact Code block for the project context ([] when nothing is set)."""
    code = _load(raw) if raw is not None else _safe_get(owner, pid)
    if not code or not _has_any(code):
        return []
    s = summary_of(code, owner)
    lines = ["Code:"]
    repo = s["repo"] or {}
    if repo.get("full_name"):
        lines.append(f"- Repo: {repo['full_name']} (default branch {repo['default_branch']})"
                     + (f" {repo['url']}" if repo.get("url") else ""))
    if s["where"]:
        parts = []
        for loc in code.get("locations") or []:
            cc = loc.get("claude_code")
            parts.append(f"{loc['machine']} {loc['path']} ({loc['role']}"
                         + (f"; Claude Code session {cc['tmux_session']}, started by the user" if cc else "")
                         + (f"; {loc['note']}" if loc.get("note") else "") + ")")
        lines.append("- Lives: " + "; ".join(parts))
    work = s["agent_work"] or {}
    mode = work.get("mode") or "none"
    if mode == "sandbox":
        from src.projects import store as projects
        where = f"{projects.agent_folder(pid)}/{C.PROJECT_CODE_REPO_DIR}"
        setup = code.get("setup") or {}
        ready = "set up" if setup.get("state") == "done" else "not set up yet (the user presses Set up)"
        lines.append(f"- Your work: sandbox clone at {where} ({ready}); project venv project:{pid}.")
    elif mode == "host_path":
        lines.append(f"- Your work: {work['host_path']} on the host"
                     + (f" ({work['machine']})" if work.get("machine") else "")
                     + "; use run_scope=host for it (starts in that folder; host runs are approved as usual).")
    else:
        lines.append("- Your work: none set (read only unless the user says otherwise).")
    issues = s["issues"]
    if issues["enabled"]:
        count = f"{issues['open']} open" if issues["open"] is not None else "count unknown"
        name = _list_name(owner, issues["task_list_id"])
        lines.append(f"- Issues: synced with the task list {name or 'of the project'} ({count}); closing a task "
                     "closes its issue.")
    if s["notes"]:
        note = " ".join(s["notes"].split())
        lines.append("- Notes: " + (note[:C.PROJECT_CODE_TEXT_MAX] + " ..." if len(note) > C.PROJECT_CODE_TEXT_MAX
                                    else note))
    return lines


def _list_name(owner: Optional[str], list_id: str) -> str:
    """'"Name" (id)' of a task list, '' when unknown."""
    if not list_id:
        return ""
    try:
        from core import database
        from core.database import TaskList
        with database.SessionLocal() as db:
            row = db.get(TaskList, list_id)
            return f'"{row.name}" ({list_id})' if row is not None and (not owner or row.owner == owner) else ""
    except Exception:
        logger.debug("task list name not read", exc_info=True)
        return ""


def _safe_get(owner: Optional[str], pid: str) -> Optional[Dict[str, Any]]:
    try:
        return get_code(owner, pid)
    except Exception:
        logger.debug("project code not read", exc_info=True)
        return None


def path_inside(child: str, parent: str) -> bool:
    """``child`` is ``parent`` or below it (POSIX paths, normalised)."""
    c, p = posixpath.normpath(str(child or "")), posixpath.normpath(str(parent or ""))
    return c == p or c.startswith(p.rstrip("/") + "/")


def _code_rows(owner: Optional[str], statuses: tuple) -> List[Any]:
    """(owner, pid, name, code dict) of projects with code; ``owner`` "" / None = every owner."""
    from core.database import Project
    from src.projects import store as projects
    db = projects._db()
    try:
        rows = projects._query(db, projects._owner(owner)).filter(
            Project.code.isnot(None), Project.status.in_(statuses)).with_entities(
            Project.owner, Project.id, Project.name, Project.code).all()
    finally:
        db.close()
    return [(o or "", pid, name or "", _load(raw)) for o, pid, name, raw in rows]


def locations_of(owner: Optional[str], *, machine: str = "", live: bool = False) -> List[Dict[str, Any]]:
    """Projects' code places with a full path (/...): ``[{owner, pid, project, id, machine, path, role}]``.
    Active + archived projects; ``live``: active only. ``machine``: that machine only."""
    from src.projects import store as projects
    statuses = (projects.ACTIVE,) if live else (projects.ACTIVE, projects.ARCHIVED)
    out = []
    for o, pid, name, code in _code_rows(owner, statuses):
        for loc in code.get("locations") or []:
            path = str(loc.get("path") or "")
            if path.startswith("/") and (not machine or loc.get("machine") == machine):
                out.append({"owner": o, "pid": pid, "project": name, "id": loc.get("id"), "machine": loc["machine"],
                            "path": path, "role": loc.get("role") or ""})
    return out


def repos_of(owner: Optional[str]) -> List[Dict[str, Any]]:
    """Active projects' linked repos: ``[{owner, pid, project, repo: {full_name, default_branch, url}}]``."""
    from src.projects import store as projects
    return [{"owner": o, "pid": pid, "project": name, "repo": code["repo"]}
            for o, pid, name, code in _code_rows(owner, (projects.ACTIVE,))
            if isinstance(code.get("repo"), dict) and code["repo"].get("full_name")]


def host_workdir(workspace: Optional[str]) -> str:
    """Run on host start folder when ``workspace`` is a host_path project's folder; "" otherwise."""
    try:
        from core.database import Project
        from src.projects import store as projects
        pid = projects.project_for_workspace(workspace)
        if not pid:
            return ""
        db = projects._db()
        try:
            row = db.get(Project, pid)
            raw = row.code if row is not None and row.status == projects.ACTIVE else None
        finally:
            db.close()
        work = _load(raw)["agent_work"] if raw else {}
        return work.get("host_path", "") if work.get("mode") == "host_path" else ""
    except Exception:
        logger.debug("project host path not read", exc_info=True)
        return ""


# ── forge check ───────────────────────────────────────────────────────────

def forge_repo(owner: Optional[str], full_name: str) -> Dict[str, Any]:
    """``{"ok", "found", "default_branch", "error"}`` from the forge's repo API (``forge.client_for``; anonymous
    when no scoped token: public repos still answer); ``ok`` False = forge not reachable / not set (caller saves
    anyway with a warning)."""
    from src.integrations import forge
    from src.integrations.forge_issues import ForgeIssuesError
    try:
        with forge.client_for(owner or "", by="project-code", anonymous_ok=True) as client:
            data = client.get_repo(full_name)
    except ForgeIssuesError as exc:
        if exc.status == 404:
            return {"ok": True, "found": False, "default_branch": "", "error": f"{full_name} not found on the forge"}
        return {"ok": False, "found": False, "default_branch": "", "error": exc.message}
    branch = str((data or {}).get("default_branch") or "") if isinstance(data, dict) else ""
    return {"ok": True, "found": True, "default_branch": branch if _BRANCH_RE.fullmatch(branch or "") else "",
            "error": ""}


# ── sandbox setup: clone + project venv + requirements ────────────────────

def read_requirements(repo_dir, root=None) -> List[str]:
    """Package specs from ``requirements.txt`` and ``pyproject.toml`` ``[project] dependencies`` (specs pip
    can't take from a name alone, ``-r`` / ``-e`` / URLs / paths, are left out).

    With ``root``, the repo dir must resolve inside it (agent-made symlink = nothing read)."""
    from pathlib import Path
    from src.sandbox import python_packages as pp
    specs: List[str] = []
    base = Path(repo_dir)
    if root is not None:
        try:
            if base.is_symlink() or not base.resolve().is_relative_to(Path(root).resolve()):
                logger.warning("project setup: %s is outside %s; requirements not read", base, root)
                return []
        except OSError:
            return []
        base = base.resolve()
    req = base / "requirements.txt"
    if req.is_file() and not req.is_symlink():
        for line in req.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.split(" #", 1)[0].strip()
            if not line or line.startswith(("#", "-")):
                continue
            specs.append(line)
    py = base / "pyproject.toml"
    if py.is_file() and not py.is_symlink():
        try:
            import tomllib
            data = tomllib.loads(py.read_text(encoding="utf-8", errors="replace"))
            deps = (data.get("project") or {}).get("dependencies") or []
            specs.extend(str(d) for d in deps if isinstance(d, str))
        except Exception:
            logger.info("pyproject.toml not read in %s", base, exc_info=True)
    out, seen = [], set()
    for spec in specs:
        try:
            parsed = pp.parse_spec(spec)
        except Exception:
            continue
        if parsed.canonical in seen:
            continue
        seen.add(parsed.canonical)
        out.append(str(parsed))
        if len(out) >= C.PROJECT_CODE_MAX_REQUIREMENTS:
            break
    return out


def clone_script(sandbox_dir: str, clone_url: str, branch: str, forge_base: str = "") -> str:
    """Clone (or fast-forward) ``<sandbox_dir>/repo`` from the forge.

    The token never meets the agent-writable clone. It is moved to an unexported shell variable, used only
    by one ``git fetch`` into a fresh bare mirror (no system / global config, hooks and fsmonitor off,
    header scoped to ``forge_base``); the work tree is then cloned / fast-forwarded from that mirror with no
    token anywhere in its environment, so planted hooks, fsmonitor, insteadOf or include.path see nothing."""
    import shlex
    from src.constants import FORGE_TOKEN_ENV
    q = shlex.quote
    dest = posixpath.join(sandbox_dir, C.PROJECT_CODE_REPO_DIR)
    scope = (forge_base or clone_url).rstrip("/") + "/"
    ref = f"refs/heads/{branch}"
    track = f"refs/remotes/origin/{branch}"
    safe = "git -c core.hooksPath=/dev/null -c core.fsmonitor=false -c protocol.ext.allow=never"
    return (
        f'ody_tok="${{{FORGE_TOKEN_ENV}:-}}"; unset {FORGE_TOKEN_ENV}; '
        "unset GIT_DIR GIT_WORK_TREE GIT_CONFIG GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT GIT_SSH GIT_SSH_COMMAND "
        "GIT_ASKPASS GIT_EXEC_PATH GIT_TEMPLATE_DIR GIT_PROXY_COMMAND; "
        "export PATH=/usr/local/bin:/usr/bin:/bin GIT_TERMINAL_PROMPT=0 GIT_CONFIG_NOSYSTEM=1 "
        "GIT_CONFIG_GLOBAL=/dev/null; "
        f"cd {q(sandbox_dir)} || exit 1; "
        'ody_m="$(mktemp -d)" || exit 1; trap \'rm -rf "$ody_m"\' EXIT; '
        f'{safe} init -q --bare "$ody_m/m.git" || exit 1; '
        'if [ -n "$ody_tok" ]; then '
        f'GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0={q("http." + scope + ".extraHeader")} '
        'GIT_CONFIG_VALUE_0="Authorization: token $ody_tok" '
        f'{safe} -C "$ody_m/m.git" fetch -q --no-tags -- {q(clone_url)} {q("+" + ref + ":" + ref)} 2>&1; '
        f'else {safe} -C "$ody_m/m.git" fetch -q --no-tags -- {q(clone_url)} {q("+" + ref + ":" + ref)} 2>&1; fi '
        '|| exit 1; unset ody_tok; umask 0002; '
        f"if [ -d {q(dest)}/.git ]; then "
        f'{safe} -C {q(dest)} fetch -q --no-tags -- "$ody_m/m.git" {q("+" + ref + ":" + track)} 2>&1 || exit 1; '
        f'if [ "$({safe} -C {q(dest)} symbolic-ref -q --short HEAD)" = {q(branch)} ]; then '
        f"{safe} -C {q(dest)} merge --ff-only {q(track)} 2>&1; "
        f"else echo {q('Fetched origin/' + branch + '; work tree is on another branch, not merged.')}; fi; "
        f'else {safe} clone -q --no-hardlinks --branch {q(branch)} -- "$ody_m/m.git" '
        f"{q(C.PROJECT_CODE_REPO_DIR)} 2>&1 && "
        f"{safe} -C {q(dest)} remote set-url origin {q(clone_url)}; fi")


async def _sandbox_bash(owner: Optional[str], script: str) -> Dict[str, Any]:
    """Run ``script`` in the sandbox with the forge token bound (``forge.token_for``: scoped Keys entry), when
    there is one."""
    from src.integrations import forge
    from src.sandbox.remote_shell import run_remote
    from src.trust.keyvault.bound_values import BoundValues, bind
    try:
        token = forge.token_for(owner or "", by="project-setup")
    except forge.ForgeTokenError as exc:
        token = ""
        logger.info("project setup: cloning without the forge token (%s)", exc)
    if not token:
        return await run_remote(script, tool="bash", timeout=C.PROJECT_CODE_SETUP_TIMEOUT_SECONDS,
                                pyenv=False, raw=True)
    bound = BoundValues(env={C.FORGE_TOKEN_ENV: token}, labels={C.FORGE_TOKEN_ENV: forge.vault_entry()})
    with bind(bound) as scrub:
        res = await run_remote(script, tool="bash", timeout=C.PROJECT_CODE_SETUP_TIMEOUT_SECONDS,
                               pyenv=False, raw=True)
        return {k: scrub.scrub(v) if isinstance(v, str) else v for k, v in res.items()}


async def run_setup(owner: Optional[str], pid: str) -> Dict[str, Any]:
    """Clone the repo into the project folder, make the project venv, install its requirements."""
    from src.integrations import forge
    from src.projects import store as projects
    from src.sandbox import python_packages as pp
    code = get_code(owner, pid)
    repo = code.get("repo") or {}
    base = forge.forge_url()
    if not repo.get("full_name") or not base:
        raise CodeError("Set up needs a linked repository and the forge URL (Settings > Integrations).")
    folder = projects.files_dir(pid, create=True)
    sandbox_dir = projects.agent_folder(pid)
    _set_setup(owner, pid, state="running", message="Cloning", log="")
    res = await _sandbox_bash(owner, clone_script(sandbox_dir, f"{base}/{repo['full_name']}.git",
                                                  repo.get("default_branch") or "main", base))
    log = str(res.get("output") or "")
    if res.get("error") or int(res.get("exit_code") or 0) != 0:
        msg = str(res.get("error") or f"git exited {res.get('exit_code')}")
        _set_setup(owner, pid, state="failed", message=f"Clone failed: {msg}"[:C.PROJECT_CODE_TEXT_MAX], log=log)
        return get_code(owner, pid)
    key = pp.scope_key("project", pid)
    specs = read_requirements(folder / C.PROJECT_CODE_REPO_DIR, root=folder)
    _set_setup(owner, pid, state="running", message=f"Making the project venv ({len(specs)} packages)", log=log)
    try:
        out = await pp.run("create", key, specs=specs, by=owner or "", origin="project_setup")
    except Exception as exc:
        _set_setup(owner, pid, state="failed", message=f"Venv failed: {exc}"[:C.PROJECT_CODE_TEXT_MAX], log=log)
        return get_code(owner, pid)
    last = out.get("last_run") or {}
    fails = last.get("failures") or {}
    log = (log + "\n" + str(last.get("log") or "")).strip()
    if last.get("error"):
        _set_setup(owner, pid, state="failed", message=f"Venv failed: {last['error']}"[:C.PROJECT_CODE_TEXT_MAX],
                   log=log)
    else:
        msg = f"Cloned; venv project:{pid} with {len(specs)} package{'' if len(specs) == 1 else 's'}" + \
              (f"; {len(fails)} failed: {', '.join(sorted(fails))[:200]}" if fails else "")
        _set_setup(owner, pid, state="done", message=msg, log=log)
    return get_code(owner, pid)


def recover_setups() -> int:
    """Startup: a Set up cut off by a restart reads failed (its thread is gone), not running forever."""
    from core.database import Project, SessionLocal
    n = 0
    with SessionLocal() as db:
        for row in db.query(Project).filter(Project.code.isnot(None)).all():
            code = _load(row.code)
            if code["setup"]["state"] != "running":
                continue
            code["setup"].update(state="failed", at=now_iso(), message="Set up was cut off by a restart; run it again.")
            row.code = json.dumps(code, separators=(",", ":"))
            n += 1
        if n:
            db.commit()
    return n


def start_setup(owner: Optional[str], pid: str) -> Dict[str, Any]:
    """Background :func:`run_setup` (page polls ``code.setup``). Refusals raise now."""
    import asyncio
    from src.integrations import forge
    from src.sandbox import python_packages as pp
    code = get_code(owner, pid)
    _row_active(owner, pid)
    if (code.get("agent_work") or {}).get("mode") != "sandbox":
        raise CodeError("Set up is for projects whose agent work is a sandbox clone.")
    if not (code.get("repo") or {}).get("full_name") or not forge.forge_url():
        raise CodeError("Set up needs a linked repository and the forge URL (Settings > Integrations).")
    if not pp.sandbox_available():
        raise CodeError("Set up needs the sandbox shell (OUTIS_SHELL_SSH_TARGET).", 409)
    with _LOCK:
        if pid in _RUNNING:
            return {"started": False, "message": "Set up is already running."}
        _RUNNING.add(pid)

    async def _go():
        try:
            await run_setup(owner, pid)
        except Exception as exc:
            logger.warning("project %s setup failed: %s", pid, exc)
            _set_setup(owner, pid, state="failed", message=str(exc)[:C.PROJECT_CODE_TEXT_MAX])
        finally:
            with _LOCK:
                _RUNNING.discard(pid)

    from core.off_loop import spawn
    try:
        spawn(_go(), keep=_TASKS, loop=asyncio.get_running_loop())
    except BaseException:
        with _LOCK:
            _RUNNING.discard(pid)
        raise
    return {"started": True, "message": ""}


@_wrap
def _row_active(owner: Optional[str], pid: str) -> None:
    from src.projects import store as projects
    db = projects._db()
    try:
        _row(db, owner, pid, write=True)
    finally:
        db.close()
