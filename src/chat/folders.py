"""Chat home folders + soft limit across chat / project folders.

Reads of another chat's / project's folder run (decision log entry); changes go to the reviewer
and run when the call gives a reason. Non-admins have no file / shell tools, so cross-user limit
stays hard.
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Any, Dict, Iterable, List, Optional, Tuple

from core.lru import LRU, MISSING
from src import constants as C

logger = logging.getLogger(__name__)

from src.trust.call_reasons import (  # noqa: E402,F401
    FILE_TOOLS, REASON_ARG, REASON_TOOLS, clean_reason, note_reason, pop_reason, reason_for)
from src.constants import SANDBOX_SHELL_TOOLS  # noqa: E402
ALL_KEY = "*"
_CACHE = LRU(256, ttl=15.0)


@dataclass(frozen=True)
class Home:
    root: str
    path: str
    key: str
    rel: str

    def display(self) -> str:
        return f"{C.WORKSPACE_MOUNT}/{self.rel}"


@dataclass(frozen=True)
class Target:
    key: str
    label: str


def _default_root() -> Optional[str]:
    from src.workspace.files import default_root_path
    return default_root_path()


def _cached(key: Tuple[str, str], make):
    hit = _CACHE.get(key, MISSING)
    return _CACHE.put(key, make()) if hit is MISSING else hit


def forget_cache() -> None:
    _CACHE.clear()


def _project_of(session_id: str) -> Optional[Dict[str, Any]]:
    from src.projects import store as projects
    return projects.project_of_session(session_id, None)


def own_keys(session_id: Optional[str]) -> frozenset:
    """Chat's own folders: chat folder, plus project folder in a project."""
    sid = str(session_id or "")
    if not sid:
        return frozenset()
    keys = {f"chat:{sid}"}
    info = _cached(("project", sid), lambda: _project_of(sid))
    if info and info.get("id"):
        keys.add(f"project:{info['id']}")
    return frozenset(keys)


def layout_root(workspace: Optional[str]) -> Optional[str]:
    """Default workspace when turn uses it, else None."""
    if not workspace:
        return None
    root = _default_root()
    try:
        return root if root and os.path.realpath(str(workspace)) == root else None
    except (OSError, ValueError):
        return None


def home_for(owner: Optional[str], session_id: Optional[str], workspace: Optional[str], *,
             create: bool = False) -> Optional[Home]:
    """Chat's home (default workspace only): project folder or ``Chats/<chat>``. None if absent."""
    root = layout_root(workspace)
    sid = str(session_id or "")
    if not root or not sid:
        return None
    info = _cached(("project", sid), lambda: _project_of(sid))
    try:
        if info and info.get("id"):
            if info.get("status") != "active":
                return None
            from src.projects import store as projects
            path = os.path.realpath(str(projects.files_dir(info["id"], create=create)))
            if not os.path.isdir(path):
                return None
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if rel.startswith(".."):
                return None
            return Home(root, path, f"project:{info['id']}", rel)
        if not create:
            hit = _cached(("home", sid), lambda: _home_path(owner, sid, False))
            if hit and not os.path.isdir(hit):
                _CACHE.pop(("home", sid))
                hit = _cached(("home", sid), lambda: _home_path(owner, sid, False))
            if hit is None:
                _CACHE.pop(("home", sid))
        else:
            hit = _CACHE.get(("home", sid))
            if not hit or not os.path.isdir(hit):
                hit = _CACHE.put(("home", sid), _home_path(owner, sid, True))
        if not hit:
            return None
        return Home(root, hit, f"chat:{sid}", os.path.relpath(hit, root).replace(os.sep, "/"))
    except Exception as exc:
        logger.debug("chat folder lookup failed: %s", exc)
        return None


def _home_path(owner: Optional[str], sid: str, create: bool) -> Optional[str]:
    from src.workspace import files as workspace_files
    path = workspace_files.chat_home(owner, sid, create=create)
    return os.path.realpath(path) if path else None


def _authority():
    try:
        from src.tools.runtime.authority import active_request_authority
        return active_request_authority()
    except Exception:
        return None


def current_home(*, create: bool = False) -> Optional[Home]:
    """Running turn's home (from bound request authority)."""
    auth = _authority()
    if auth is None:
        return None
    return home_for(auth.owner or None, auth.session_id, auth.workspace, create=create)


def home_base(workspace: Optional[str]) -> Optional[str]:
    """Base for relative paths: chat's home in default workspace, else None."""
    auth = _authority()
    if auth is None or not workspace:
        return None
    try:
        if os.path.realpath(str(workspace)) != os.path.realpath(str(auth.workspace or "")):
            return None
    except (OSError, ValueError):
        return None
    home = home_for(auth.owner or None, auth.session_id, auth.workspace, create=True)
    return home.path if home else None


def _marker_sid(path: str) -> Optional[str]:
    try:
        fd = os.open(os.path.join(path, C.WORKSPACE_CHAT_MARKER), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    try:
        with os.fdopen(fd, "rb") as fh:
            data = json.loads(fh.read(4096).decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    sid = data.get("session_id") if isinstance(data, dict) else None
    return str(sid) if sid else None


def _project_label(pid: str) -> str:
    try:
        from core.database import Project, SessionLocal
        with SessionLocal() as db:
            row = db.get(Project, pid)
            return f"project '{row.name}' ({pid})" if row is not None else f"project {pid}"
    except Exception:
        return f"project {pid}"


def folder_of(root: str, path: str) -> Optional[Target]:
    """Chat / project folder ``path`` is in; ``ALL_KEY`` for parents of such; else None."""
    try:
        rel = os.path.relpath(path, root)
    except ValueError:
        return None
    if rel.startswith(".."):
        return None
    parts = [] if rel == "." else rel.split(os.sep)
    containers = ([], [C.CHATS_WORKSPACE_FOLDER], [C.CHATS_WORKSPACE_FOLDER, C.WORKSPACE_ARCHIVED_FOLDER],
                  [C.PROJECTS_WORKSPACE_FOLDER])
    if parts in containers:
        return Target(ALL_KEY, "every chat's and project's folder")
    if parts[0] == C.CHATS_WORKSPACE_FOLDER:
        depth = 3 if parts[1] == C.WORKSPACE_ARCHIVED_FOLDER else 2
        if len(parts) < depth:
            return None
        folder = os.path.join(root, *parts[:depth])
        sid = _marker_sid(folder)
        return Target(f"chat:{sid}", f"chat folder '{parts[depth - 1]}'") if sid else None
    if parts[0] == C.PROJECTS_WORKSPACE_FOLDER:
        from src.projects.store import valid_id
        pid = parts[1]
        return Target(f"project:{pid}", _project_label(pid)) if valid_id(pid) else None
    return None


def _args(content: Any) -> Optional[Dict[str, Any]]:
    if isinstance(content, str) and content.lstrip().startswith("{"):
        try:
            value = json.loads(content)
        except ValueError:
            return None
        return value if isinstance(value, dict) else None
    return None


_PATCH_MARKERS = ("*** Add File: ", "*** Update File: ", "*** Delete File: ", "*** Move to: ")


def call_paths(tool: str, content: Any) -> List[Tuple[str, bool]]:
    """(raw path, is search root) of a file tool call ("" = default)."""
    args = _args(content)
    text = str(content or "")
    out: List[Tuple[str, bool]] = []
    if tool == "apply_patch":
        patch = str((args or {}).get("patch_text") or (args or {}).get("patch") or "") if args else text
        for line in patch.replace("\r\n", "\n").split("\n"):
            for marker in _PATCH_MARKERS:
                if line.startswith(marker):
                    out.append((line[len(marker):].strip(), False))
        return out
    if tool in ("ls", "glob", "grep"):
        path = str((args or {}).get("path") or "") if args is not None else ("" if tool != "ls" else text.strip())
        out.append((path, True))
        if tool == "glob" and args is not None:
            pattern = str(args.get("pattern") or "")
            static = []
            for seg in pattern.split("/"):
                if any(ch in seg for ch in "*?[{"):
                    break
                static.append(seg)
            if static and len(static) < len(pattern.split("/")):
                out.append(("/".join([path] + static) if path else "/".join(static), True))
        return out
    if args is not None:
        for key in ("path", "into", "output_path"):
            if args.get(key):
                out.append((str(args[key]), False))
        return out
    first = text.split("\n", 1)[0].strip()
    return [(first, False)] if first else []


def _resolve(raw: str, root: str, home: Optional[str]) -> Optional[str]:
    value = str(raw or "").strip()
    if value.startswith("outis://") or "://" in value:
        if value.startswith("outis://workspace/"):
            value = C.WORKSPACE_MOUNT + "/" + value[len("outis://workspace/"):]
        else:
            return None
    if not value:
        return home or root
    if value == C.WORKSPACE_MOUNT or value.startswith(C.WORKSPACE_MOUNT + "/"):
        path = os.path.join(root, value[len(C.WORKSPACE_MOUNT):].lstrip("/"))
    elif os.path.isabs(os.path.expanduser(value)):
        path = os.path.expanduser(value)
    else:
        path = os.path.join(home or root, value)
    try:
        return os.path.realpath(os.path.normpath(path))
    except (OSError, ValueError):
        return None


def _folder_names(root: str, base: str) -> List[str]:
    try:
        with os.scandir(os.path.join(root, base)) as it:
            return [e.name for e in it if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")]
    except OSError:
        return []


_SHELL_REF = re.compile(r"(?:(?<=[/\s'\"=(:;|&])|^)(Chats|Projects|\.\.)/")
_UNESCAPE = re.compile(r"\\(.)")


def _quote_at(text: str, end: int) -> str:
    """Quote char open at ``end`` in ``text`` ("" = none)."""
    quote, i = "", 0
    while i < end:
        ch = text[i]
        if ch == "\\" and quote != "'":
            i += 2
            continue
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
        i += 1
    return quote


def _segment(text: str, quote: str = "") -> str:
    """First path segment as shell reads it. ``quote`` = quote open at start."""
    out, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            out.append(text[i + 1])
            i += 2
            continue
        if quote:
            if ch in "/\n":
                break
            if ch == quote:
                quote = ""
            else:
                out.append(ch)
        elif ch in "'\"":
            quote = ch
        elif ch == "/" or ch.isspace() or ch in ";|&<>`$)\n":
            break
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def shell_targets(text: str, root: str, home: Optional[Home]) -> List[Target]:
    """Best-effort: chat / project folders named in shell / python text."""
    out: List[Target] = []
    chat_names: Optional[List[str]] = None
    for m in _SHELL_REF.finditer(text or ""):
        kind = m.group(1)
        quote = _quote_at(text, m.start())
        seg = _segment(text[m.end():m.end() + 300], quote)
        if kind == "..":
            if home is None:
                continue
            kind = home.rel.split("/", 1)[0]
            if kind not in (C.CHATS_WORKSPACE_FOLDER, C.PROJECTS_WORKSPACE_FOLDER):
                continue
        if not seg:
            continue
        base = kind
        if kind == C.CHATS_WORKSPACE_FOLDER and seg == C.WORKSPACE_ARCHIVED_FOLDER:
            rest = text[m.end() + len(seg) + 1:m.end() + 400]
            seg = _segment(rest, quote)
            base = f"{C.CHATS_WORKSPACE_FOLDER}/{C.WORKSPACE_ARCHIVED_FOLDER}"
            if not seg:
                continue
        if kind == C.CHATS_WORKSPACE_FOLDER:
            names = _folder_names(root, base) if base != C.CHATS_WORKSPACE_FOLDER or chat_names is None else chat_names
            if base == C.CHATS_WORKSPACE_FOLDER:
                chat_names = names
        else:
            names = _folder_names(root, base)
        wild = any(ch in seg for ch in "*?[")
        hits = [n for n in names if (fnmatchcase(n, seg) if wild else n == seg)]
        if not hits and not wild:
            idm = re.search(r"\(([0-9a-f]{8})\)", seg)
            if idm:
                hits = [n for n in names if f"({idm.group(1)})" in n]
        for name in hits:
            target = folder_of(root, os.path.join(root, *base.split("/"), name))
            if target is not None:
                out.append(target)
    return out


def targets_for(tool: Any, content: Any, *, owner: Optional[str], session_id: Optional[str],
                workspace: Optional[str]) -> List[Target]:
    """Other chats' / projects' folders this call reaches."""
    if tool not in REASON_TOOLS:
        return []
    root = _default_root()
    if not root:
        return []
    in_layout = layout_root(workspace) is not None
    if tool in FILE_TOOLS and not in_layout:
        return []
    home = home_for(owner, session_id, workspace, create=False) if in_layout else None
    mine = own_keys(session_id)
    found: Dict[str, Target] = {}
    try:
        from src.sandbox.outside_run import split_run_scope
        _scope, body = split_run_scope(tool, content)
    except Exception:
        body = content
    if tool in SANDBOX_SHELL_TOOLS:
        for target in shell_targets(str(body or ""), root, home):
            found.setdefault(target.key, target)
    else:
        for raw, search in call_paths(str(tool), content):
            path = _resolve(raw, root, home.path if home else None)
            if not path:
                continue
            target = folder_of(root, path)
            if target is None:
                continue
            if target.key == ALL_KEY and not (search and tool == "grep"):
                continue
            found.setdefault(target.key, target)
    return [t for k, t in found.items() if k not in mine]


def grant_name(key: str) -> str:
    return C.CROSS_FOLDER_APPROVAL_PREFIX + key


def _covered(run_security: Any, tool: Any, content: Any, targets: Iterable[Target]) -> bool:
    approvals = getattr(run_security, "chat_approvals", None) or {}
    if not approvals or getattr(run_security, "delegated_credential", False):
        return False
    try:
        from src.trust.chat_grants import change_effects
        from src.trust.capabilities import capabilities_for_action
        effects = set(change_effects(capabilities_for_action(tool, content).effects))
    except Exception:
        return False
    for target in targets:
        granted = approvals.get(grant_name(target.key))
        if granted is None:
            granted = approvals.get(grant_name(ALL_KEY))
        if granted is None or not effects <= set(granted):
            return False
    return True


def _here(session_id: Optional[str], workspace: Optional[str], owner: Optional[str]) -> str:
    home = home_for(owner, session_id, workspace, create=False)
    if home is not None:
        return f"{home.key.split(':', 1)[0]} folder {home.display()}"
    if session_id:
        return "this chat"
    return "a turn without a chat"


def hold_reason(tool: Any, content: Any, targets: List[Target], *, owner: Optional[str],
                session_id: Optional[str], workspace: Optional[str]) -> str:
    names = ", ".join(t.label for t in targets[:4]) + (f" (+{len(targets) - 4} more)" if len(targets) > 4 else "")
    reason = reason_for(tool, content)
    shell = " (a guess from the command text)" if tool in SANDBOX_SHELL_TOOLS else ""
    return (f"Reaches {names}{shell} from {_here(session_id, workspace, owner)}. "
            + (f"Reason given: \"{reason}\"." if reason else "No reason given (reason=...)."))


def _reads_only(tool: Any, content: Any) -> bool:
    try:
        if tool in SANDBOX_SHELL_TOOLS:
            from src.trust.approvals.reviewer import read_only_shell
            return read_only_shell(tool, content)
        from src.trust.capabilities import ToolEffect, capabilities_for_action
        caps = capabilities_for_action(tool, content)
        return bool(caps.known and caps.effects) and caps.effects <= {
            ToolEffect.READ_WORKSPACE, ToolEffect.READ_PUBLIC, ToolEffect.READ_PRIVATE}
    except Exception:
        return False


def _log_read(run_security: Any, tool: Any, content: Any, reason: str) -> None:
    """One decision-log entry per cross-folder read call."""
    seen = getattr(run_security, "cross_folder_reads", None)
    key = (str(tool), str(content or "").strip())
    if isinstance(seen, set):
        if key in seen:
            return
        seen.add(key)
    try:
        from src.trust.approvals import decision_log as adl
        adl.record_decision(run_security, None, tool, content, gate_action="cross_folder_read", reason=reason)
    except Exception:
        logger.debug("cross-folder read not logged", exc_info=True)


def hold_decision(run_security: Any, tool: Any, content: Any):
    """ToolGateDecision holding cross-folder change, or None (reads log and run). Never raises."""
    if tool not in REASON_TOOLS:
        return None
    try:
        auth = _authority()
        if auth is None:
            return None
        owner = auth.owner or getattr(run_security, "owner", None) or None
        sid = auth.session_id or getattr(run_security, "session_id", "") or ""
        targets = targets_for(tool, content, owner=owner, session_id=sid, workspace=auth.workspace)
        if not targets or _covered(run_security, tool, content, targets):
            return None
        if _reads_only(tool, content):
            _log_read(run_security, tool, content, hold_reason(tool, content, targets, owner=owner,
                                                               session_id=sid, workspace=auth.workspace))
            return None
        from src.trust.capabilities import ToolGateDecision
        return ToolGateDecision(False, hold_reason(tool, content, targets, owner=owner, session_id=sid,
                                                   workspace=auth.workspace), cross_folder=True)
    except Exception:
        logger.debug("cross-folder check failed", exc_info=True)
        return None


def grant_keys(tool: Any, content: Any) -> List[str]:
    """``cross:<key>`` approvals an approved call of this shape records."""
    auth = _authority()
    if auth is None:
        return []
    try:
        targets = targets_for(tool, content, owner=auth.owner or None, session_id=auth.session_id,
                              workspace=auth.workspace)
    except Exception:
        return []
    return [grant_name(t.key) for t in targets]


def context_line(owner: Optional[str], session_id: Optional[str], workspace: Optional[str]) -> Optional[str]:
    """Per-turn line naming chat's folder (None outside default workspace / no chat)."""
    if not session_id or layout_root(workspace) is None:
        return None
    home = home_for(owner, session_id, workspace, create=False)
    if home is not None:
        where = home.display() + "/"
    else:
        info = _cached(("project", str(session_id)), lambda: _project_of(str(session_id)))
        if info and info.get("id"):
            return None
        where = f"{C.WORKSPACE_MOUNT}/{C.CHATS_WORKSPACE_FOLDER}/<this chat> (made on first use)/"
    return (f"Your folder: {where} (relative paths and the shell start there; uploads in "
            f"{C.WORKSPACE_UPLOADS_FOLDER}/). {C.WORKSPACE_MOUNT}/{C.SHARED_WORKSPACE_FOLDER}/ is for every chat. "
            "Another chat's or project's folder: reads run; changes need reason=... (reviewed).")
