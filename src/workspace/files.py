"""Workspace window file API. App-side; O_NOFOLLOW writes, admin-only non-project roots."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import threading
import time
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, BinaryIO, Dict, Iterable, Iterator, List, Optional, Tuple

from src import constants as C
from core.path_policy import clean_rel_path
from core.path_confinement import is_under
from src.settings.read import setting_int
from src.trust import security as trust_security

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_CHUNK = 1024 * 1024
_DIR_FLAGS = (os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
              | getattr(os, "O_CLOEXEC", 0))
_NEW_FILE_FLAGS = (os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
                   | getattr(os, "O_CLOEXEC", 0))
TRASH_SOURCE = "workspace_files"


class WorkspaceError(Exception):
    """status = HTTP status for routes."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _bad(msg: str = "Bad path.") -> WorkspaceError:
    return WorkspaceError(msg, 400)


# OS refusal = 403; sandbox fixes group rw, retry once.
_DENIED_ERRNOS = frozenset({13, 1, 30})


class _Denied(WorkspaceError):
    """OS 403; fix_paths = app paths sandbox may normalise."""

    def __init__(self, message: str, fix_paths: List[str]):
        super().__init__(message, 403)
        self.fix_paths = fix_paths


def _os_fail(exc: OSError, rel: str = "", root: Optional["Root"] = None,
             fix: Optional[Iterable[str]] = None) -> WorkspaceError:
    """WorkspaceError for write OSError; fix = folders sandbox may normalise."""
    import errno
    if exc.errno in _DENIED_ERRNOS:
        where = f"{C.WORKSPACE_MOUNT}/{rel}" if rel else "this folder"
        fix = [os.path.join(root.path, r) if r else root.path
               for r in (fix if fix is not None else [rel])] if root else []
        return _Denied(
            f"No permission to change {where}: another account owns it and the shared workspace "
            "group does not give the app write access (set it up: README.md, \"Let the agent run bash commands in a sandbox\").", fix)
    if exc.errno == errno.ELOOP:
        return _bad("Links are not followed here.")
    if exc.errno == errno.ENOSPC:
        return WorkspaceError("The workspace disk is full.", 507)
    return _bad()


def _sandbox_path(path: str) -> Optional[str]:
    """Sandbox path for app path in default workspace, else None."""
    from core.path_confinement import is_inside
    base = default_root_path()
    real = os.path.realpath(path)
    if not base or not is_inside(base, real):
        return None
    rel = os.path.relpath(real, base)
    ws = (os.environ.get("OUTIS_SHELL_WORKDIR", "") or C.WORKSPACE_MOUNT).rstrip("/") or "/"
    return ws if rel == "." else f"{ws}/{rel.replace(os.sep, '/')}"


def shell_dir(root: "Root", rel: Any = "") -> Dict[str, Any]:
    """Sandbox shell path of a workspace folder (Open terminal here)."""
    path, rel = resolve(root, rel, allow_root=True)
    if not path.is_dir():
        raise WorkspaceError("Not a folder.", 400)
    from src.sandbox import remote_shell
    from core.path_confinement import is_inside
    if remote_shell.remote_target():
        mapped = _sandbox_path(str(path))
    else:
        base = os.path.realpath(C.AGENT_WORKSPACE_DIR)
        mapped = None
        if is_inside(base, str(path)):
            inner = os.path.relpath(str(path), base)
            mapped = C.WORKSPACE_MOUNT if inner == "." else f"{C.WORKSPACE_MOUNT}/{inner.replace(os.sep, '/')}"
    if not mapped:
        raise WorkspaceError("This folder is outside the sandbox's workspace.", 409)
    return {"cwd": mapped, "display": root.display(rel)}


def _sandbox_fix(paths: Iterable[str]) -> bool:
    """Sandbox gives workspace group rw. True when ran; never raises."""
    from src.sandbox import remote_shell
    if not remote_shell.remote_target():
        return False
    ws = (os.environ.get("OUTIS_SHELL_WORKDIR", "") or C.WORKSPACE_MOUNT).rstrip("/") or "/"
    targets: List[str] = []
    for path in paths:
        folder = path if os.path.isdir(path) and not os.path.islink(path) else os.path.dirname(path)
        mapped = _sandbox_path(folder)
        if mapped and mapped not in targets:
            targets.append(mapped)
    if not targets:
        return False
    import subprocess
    script = "; ".join(remote_shell.ws_fix_command(t, ws_root=ws) for t in targets)
    try:
        proc = subprocess.run(remote_shell.ssh_argv(script), stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=C.SANDBOX_WS_FIX_TIMEOUT * len(targets) + 15)
    except Exception as exc:  # noqa: BLE001
        logger.info("workspace: sandbox group fix not run: %s", exc)
        return False
    if proc.returncode == 255:
        logger.info("workspace: sandbox unreachable for the group fix")
        return False
    return True


def _retry_denied(call):
    """Retry once after sandbox fix; only for no-change-on-failure steps."""
    try:
        return call()
    except _Denied as exc:
        if not exc.fix_paths or not _sandbox_fix(exc.fix_paths):
            raise
    return call()


def _shared_folder(st: os.stat_result) -> bool:
    """Folder of the shared workspace (setgid, or the workspace group)."""
    return bool(st.st_mode & stat.S_ISGID) or st.st_gid == C.SANDBOX_WS_GID


def _share_fd(fd: int, parent: os.stat_result, *, new_dir: bool = False) -> bool:
    """folder's group + group rw (folders rwx + setgid) on fd. True when changed; never raises."""
    try:
        st = os.fstat(fd)
        changed = False
        if st.st_gid != parent.st_gid:
            try:
                os.fchown(fd, -1, parent.st_gid)
                changed = True
            except OSError:
                pass
        mode = stat.S_IMODE(st.st_mode)
        if stat.S_ISDIR(st.st_mode):
            want = C.WORKSPACE_SHARED_DIR_MODE if new_dir else mode | C.WORKSPACE_SHARED_DIR_BITS
        else:
            want = mode | C.WORKSPACE_SHARED_FILE_BITS
        if want != mode or changed:
            os.fchmod(fd, want)
            changed = True
        return changed
    except OSError:
        return False


def _share_new_file(fd: int, dir_fd: int) -> None:
    """folder's group + group rw on new file in shared folder; no umask reliance. Never raises."""
    try:
        parent = os.fstat(dir_fd)
    except OSError:
        return
    if _shared_folder(parent):
        _share_fd(fd, parent)


def _mkdir(name: str, dir_fd: int) -> None:
    """Mkdir in dir_fd. Shared folder's group, setgid shared mode."""
    os.mkdir(name, 0o755, dir_fd=dir_fd)
    try:
        parent = os.fstat(dir_fd)
        if not _shared_folder(parent):
            return
        nfd = os.open(name, _DIR_FLAGS, dir_fd=dir_fd)
        try:
            _share_fd(nfd, parent, new_dir=True)
        finally:
            os.close(nfd)
    except OSError:
        pass


def _share_tree(dir_fd: int, name: str, parent: Optional[os.stat_result] = None) -> None:
    """Own entries moved into a shared folder (and their contents) get its group/modes. Never raises."""
    try:
        if parent is None:
            parent = os.fstat(dir_fd)
            if not _shared_folder(parent):
                return
        st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        is_dir = stat.S_ISDIR(st.st_mode)
        if not (is_dir or stat.S_ISREG(st.st_mode)):
            return
        flags = _DIR_FLAGS if is_dir else os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        fd = os.open(name, flags, dir_fd=dir_fd)
    except OSError:
        return
    try:
        if os.fstat(fd).st_uid == os.geteuid():
            _share_fd(fd, parent)
        if is_dir:
            here = os.fstat(fd)
            for child in os.listdir(fd):
                _share_tree(fd, child, here)
    except OSError:
        pass
    finally:
        os.close(fd)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), timezone.utc).isoformat(timespec="seconds")


def owner_key(owner: Optional[str]) -> str:
    raw = str(owner or "")
    label = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("_.")[:40] or "shared"
    return f"{label}-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]}"


@dataclass(frozen=True)
class Root:
    path: str
    kind: str
    session_id: str = ""
    project_id: str = ""
    alias: bool = True
    owner: Optional[str] = None
    prefix: str = ""
    read_only: bool = False

    def display(self, rel: str = "") -> str:
        """Agent path for rel: /workspace alias, or real path when unaliased."""
        if not self.alias:
            return os.path.join(self.path, rel) if rel else self.path
        inner = "/".join(p for p in (self.prefix, rel) if p)
        return C.WORKSPACE_MOUNT + (f"/{inner}" if inner else "")

    def view(self) -> Dict[str, Any]:
        return {"kind": self.kind, "path": self.path, "session_id": self.session_id or None,
                "project_id": self.project_id or None, "display": self.display(), "read_only": self.read_only,
                "is_default": self.path == default_root_path()}


def data_owner(owner: Optional[str], root: "Root") -> Optional[str]:
    """Owner of root's data; root owner for admin, else caller."""
    if root.owner is None or (root.owner or "") == (owner or "") or not trust_security.owner_is_admin_or_single_user(owner):
        return owner
    return root.owner


def _vet(path: Optional[str]) -> Optional[str]:
    from src.tools.execution import vet_workspace
    from src.workspace.paths import backend_workspace_path
    text = str(path or "").strip()
    if not text:
        return None
    return vet_workspace(backend_workspace_path(text) or text)


def default_root_path() -> Optional[str]:
    """Configured default workspace, else agent's workspace folder."""
    configured = os.environ.get("OUTIS_WORKSPACE_DEFAULT", "").strip()
    if configured:
        vetted = _vet(configured)
        if vetted:
            return vetted
    try:
        os.makedirs(C.AGENT_WORKSPACE_DIR, exist_ok=True)
    except OSError:
        return None
    return _vet(C.AGENT_WORKSPACE_DIR)


def _session_row(owner: Optional[str], session_id: str) -> Dict[str, Any]:
    from core.database import Session, SessionLocal
    with SessionLocal() as db:
        row = db.get(Session, str(session_id))
        if row is None or (owner and row.owner not in (owner,) and not trust_security.owner_is_admin_or_single_user(owner)):
            raise WorkspaceError("Chat not found.", 404)
        return {"id": row.id, "name": row.name or "", "owner": row.owner, "archived": bool(row.archived),
                "trashed": row.trashed_at is not None, "cwd": getattr(row, "cwd", None) or ""}


def resolve_root(owner: Optional[str], *, session_id: Optional[str] = None,
                 root: Optional[str] = None) -> Root:
    """Workspace folder for request. ``root="project:<id>"`` = that project's files folder (its owner)."""
    if root and str(root).startswith(PROJECT_ROOT_PREFIX):
        return _project_root(owner, str(root)[len(PROJECT_ROOT_PREFIX):])
    if root:
        if not trust_security.owner_is_admin_or_single_user(owner):
            raise WorkspaceError("Workspace files are admin-only.", 403)
        vetted = _vet(root)
        if not vetted:
            raise WorkspaceError("Not a usable workspace folder.", 400)
        return Root(vetted, "path", alias=vetted == default_root_path())
    if session_id:
        sid = str(session_id)
        row = _session_row(owner, sid)
        from src.projects import store as projects
        ws, status = projects.workspace_for_session(sid, row["owner"] or owner or None)
        if ws:
            real = os.path.realpath(ws)
            return Root(real, "project", sid, projects.project_for_workspace(ws) or "",
                        owner=row["owner"], prefix=_prefix_of(real))
        if status:
            raise WorkspaceError("This chat's project is archived. Restore the project first.", 409)
        if not trust_security.owner_is_admin_or_single_user(owner):
            raise WorkspaceError("Workspace files are admin-only.", 403)
        vetted = _vet(row["cwd"]) or default_root_path()
        if not vetted:
            raise WorkspaceError("No workspace folder is set up.", 404)
        return Root(vetted, "chat", sid, owner=row["owner"])
    if not trust_security.owner_is_admin_or_single_user(owner):
        raise WorkspaceError("Workspace files are admin-only.", 403)
    path = default_root_path()
    if not path:
        raise WorkspaceError("No workspace folder is set up.", 404)
    return Root(path, "default")


PROJECT_ROOT_PREFIX = "project:"


def _project_root(owner: Optional[str], pid: str) -> Root:
    """The Projects window Files tab browses the project folder; archived = read-only."""
    from dataclasses import replace
    from src.projects import store as projects
    try:
        info = projects.get(owner, pid, detail=False)
        root = projects.files_root(owner, pid)
    except projects.ProjectError as exc:
        raise WorkspaceError(str(exc), exc.status)
    return replace(root, read_only=info["status"] != projects.ACTIVE)


def require_writable(root: Root) -> None:
    if root.read_only:
        raise WorkspaceError("This project is archived: its files are read-only. Restore it first.", 409)


FIND_KINDS = ("folder", "image", "pdf", "text", "office", "other")


def find(owner: Optional[str], root: Root, q: Any, *, limit: int = 0, under: Any = "",
         kind: Any = "", days: Any = None) -> Dict[str, Any]:
    """Files and folders whose path contains ``q`` (case-insensitive), capped. ``under`` = only inside that folder;
    ``kind`` (FIND_KINDS) and ``days`` (modified within) narrow it; either may stand without ``q``."""
    needle = str(q or "").strip().lower()
    limit = limit or C.WORKSPACE_FIND_MAX
    kind = str(kind or "").strip().lower()
    if kind and kind not in FIND_KINDS:
        raise _bad("kind must be one of " + ", ".join(FIND_KINDS) + ".")
    try:
        days = None if days in (None, "") else max(0, min(C.WORKSPACE_FIND_DAYS_MAX, int(days)))
    except (TypeError, ValueError):
        raise _bad("days must be a number.")
    base_path, under = resolve(root, under, allow_root=True)
    if not base_path.is_dir():
        raise _bad("Not a folder.")
    out: List[Dict[str, Any]] = []
    view = {"root": root.view(), "q": needle, "under": under, "kind": kind, "days": days}
    if not needle and not kind and not days:
        return {**view, "entries": [], "truncated": False}
    since = time.time() - days * 86400 if days else None
    prov = dict(_prov_read().get(owner_key(data_owner(owner, root))) or {})
    snap = _snapshot()
    truncated = False
    from src.tools.execution import readable_roots_memo
    with readable_roots_memo():
        for cur, dirs, files in os.walk(str(base_path), followlinks=False):
            dirs[:] = sorted(d for d in dirs if not _hidden(d) and not os.path.islink(os.path.join(cur, d))
                             and not _denied(root, os.path.join(cur, d), snap))
            rel_dir = os.path.relpath(cur, root.path).replace(os.sep, "/")
            rel_dir = "" if rel_dir == "." else rel_dir
            for name in dirs + sorted(files):
                rel = f"{rel_dir}/{name}" if rel_dir else name
                shown = rel[len(under) + 1:] if under else rel
                if (needle and needle not in shown.lower()) or _hidden(name):
                    continue
                full = os.path.join(cur, name)
                try:
                    st = os.stat(full, follow_symlinks=False)
                except OSError:
                    continue
                is_dir = stat.S_ISDIR(st.st_mode)
                if not (is_dir or stat.S_ISREG(st.st_mode)) or (not is_dir and _denied(root, full, snap)):
                    continue
                if kind and ("folder" if is_dir else _kind(name)) != kind:
                    continue
                if since is not None and st.st_mtime < since:
                    continue
                if len(out) >= limit:
                    truncated = True
                    break
                out.append(_entry(root, rel, st, is_dir, prov))
            if truncated:
                break
    return {**view, "entries": out, "truncated": truncated}


def same_root(owner: Optional[str], root: "Root", chat_id: Optional[str]) -> bool:
    """True when chat resolves /workspace to root folder (chip paths valid)."""
    if not chat_id:
        return False
    try:
        def base(r: "Root") -> Optional[str]:
            return default_root_path() if r.prefix else r.path
        return base(resolve_root(owner, session_id=str(chat_id))) == base(root)
    except WorkspaceError:
        return False


def _snapshot():
    from src.tools.runtime.resources import _control_plane_snapshot
    return _control_plane_snapshot()


def _denied(root: "Root", path: str, snap=None) -> bool:
    """File tools' deny list."""
    from src.tools import execution as te
    token = te._active_project_dir.set(root.path) if root.kind == "project" else None
    try:
        return te._is_denied_tool_path(path, snapshot=snap)
    finally:
        if token is not None:
            te._active_project_dir.reset(token)


def clean(rel: Any, *, allow_empty: bool = False) -> str:
    try:
        return clean_rel_path(rel, allow_empty=allow_empty)
    except ValueError:
        raise _bad()


def _hidden(name: str) -> bool:
    """Hidden from listings: dot names, edge spaces."""
    return name.startswith(".") or name != name.strip()


def _clean_dot(rel: Any) -> str:
    """``clean`` that lets the last name start with a dot; its folders stay visible ones."""
    head, _, name = str(rel or "").rpartition("/")
    if not name.startswith(".") or name in (".", ".."):
        return clean(rel)
    parents, name = _split(clean(f"{head}/_{name}" if head else f"_{name}"))
    return "/".join([*parents, name[1:]])


def resolve(root: Root, rel: Any, *, must_exist: bool = True, allow_root: bool = False,
            dot_name: bool = False) -> Tuple[Path, str]:
    """(absolute path, clean rel) of rel inside root; ``dot_name``: its last name may be hidden."""
    rel = _clean_dot(rel) if dot_name else clean(rel, allow_empty=allow_root)
    base = Path(root.path)
    cur = base
    for part in rel.split("/") if rel else ():
        cur = cur / part
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            break
        except OSError:
            raise _bad()
        if stat.S_ISLNK(st.st_mode):
            raise _bad("Links are not followed here.")
    real = os.path.realpath(str(base / rel) if rel else str(base))
    from core.path_confinement import is_inside
    if not is_inside(root.path, real):
        raise _bad()
    if rel and _denied(root, real):
        raise WorkspaceError("That path is not allowed here.", 403)
    path = Path(real)
    if must_exist and not os.path.lexists(real):
        raise WorkspaceError("Not found.", 404)
    if os.path.lexists(real) and not (path.is_file() or path.is_dir()):
        raise _bad()
    return path, rel


def _split(rel: str) -> Tuple[List[str], str]:
    parts = rel.split("/")
    return parts[:-1], parts[-1]


def _open_dir(root: Root, parts: Iterable[str], *, create: bool = False,
              made: Optional[List[str]] = None) -> int:
    """Dir fd for root/parts; refuses symlinks. made collects created folders."""
    fd = os.open(root.path, _DIR_FLAGS)
    walked: List[str] = []
    try:
        for part in parts:
            walked.append(part)
            if create:
                try:
                    _mkdir(part, fd)
                    if made is not None:
                        made.append("/".join(walked))
                except FileExistsError:
                    pass
            nfd = os.open(part, _DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = nfd
        return fd
    except OSError as exc:
        os.close(fd)
        raise _os_fail(exc, "/".join(walked[:-1]), root)
    except BaseException:
        os.close(fd)
        raise


def _candidates(name: str) -> Iterator[str]:
    yield name
    stem, dot, ext = name.rpartition(".")
    if not stem:
        stem, dot, ext = name, "", ""
    for n in range(2, 10000):
        yield f"{stem} ({n}){dot}{ext}"
    raise WorkspaceError("Too many files with that name.", 409)


def _free_name(dir_fd: int, name: str) -> str:
    for cand in _candidates(name):
        try:
            os.stat(cand, dir_fd=dir_fd, follow_symlinks=False)
        except FileNotFoundError:
            return cand
    raise WorkspaceError("Too many files with that name.", 409)


_AT_FDCWD = -100
_RENAME_NOREPLACE = 1
_renameat2 = None
try:
    import ctypes
    _libc = ctypes.CDLL(None, use_errno=True)
    _renameat2 = getattr(_libc, "renameat2", None)
    if _renameat2 is not None:
        _renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        _renameat2.restype = ctypes.c_int
except Exception:
    _renameat2 = None


def _rename_noreplace(src: str, dst: str, *, src_fd: Optional[int] = None, dst_fd: Optional[int] = None) -> None:
    """rename(2) without replace: FileExistsError; EXDEV across fs."""
    import errno
    if _renameat2 is not None:
        rc = _renameat2(_AT_FDCWD if src_fd is None else src_fd, os.fsencode(src),
                        _AT_FDCWD if dst_fd is None else dst_fd, os.fsencode(dst), _RENAME_NOREPLACE)
        if rc == 0:
            return
        err = ctypes.get_errno()
        if err not in (errno.ENOSYS, errno.EINVAL):
            raise OSError(err, os.strerror(err), dst)
    st = os.stat(src, dir_fd=src_fd, follow_symlinks=False)
    if stat.S_ISREG(st.st_mode):
        # link() never replaces
        os.link(src, dst, src_dir_fd=src_fd, dst_dir_fd=dst_fd, follow_symlinks=False)
        os.unlink(src, dir_fd=src_fd)
        return
    try:
        os.stat(dst, dir_fd=dst_fd, follow_symlinks=False)
        raise FileExistsError(errno.EEXIST, "exists", dst)
    except FileNotFoundError:
        pass
    os.rename(src, dst, src_dir_fd=src_fd, dst_dir_fd=dst_fd)


def _copy_tree_fd(src_fd: int, name: str, dst_fd: int, dst_name: str) -> None:
    """Copy without follow / replace. Links copied as links."""
    st = os.stat(name, dir_fd=src_fd, follow_symlinks=False)
    if stat.S_ISREG(st.st_mode):
        ifd = os.open(name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0), dir_fd=src_fd)
        with os.fdopen(ifd, "rb") as fin:
            ofd = os.open(dst_name, _NEW_FILE_FLAGS, 0o644, dir_fd=dst_fd)
            _share_new_file(ofd, dst_fd)
            if st.st_mode & 0o111:
                os.fchmod(ofd, stat.S_IMODE(os.fstat(ofd).st_mode) | (st.st_mode & 0o111))
            with os.fdopen(ofd, "wb") as fout:
                shutil.copyfileobj(fin, fout, _CHUNK)
        return
    if stat.S_ISLNK(st.st_mode):
        os.symlink(os.readlink(name, dir_fd=src_fd), dst_name, dir_fd=dst_fd)
        return
    if not stat.S_ISDIR(st.st_mode):
        import errno
        raise PermissionError(errno.EPERM, "special file not moved", name)
    _mkdir(dst_name, dst_fd)
    sfd = os.open(name, _DIR_FLAGS, dir_fd=src_fd)
    try:
        dfd = os.open(dst_name, _DIR_FLAGS, dir_fd=dst_fd)
        try:
            for child in os.listdir(sfd):
                _copy_tree_fd(sfd, child, dfd, child)
        finally:
            os.close(dfd)
    finally:
        os.close(sfd)


def _remove_at(dir_fd: int, name: str) -> None:
    st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    if stat.S_ISDIR(st.st_mode):
        shutil.rmtree(name, dir_fd=dir_fd)
    else:
        os.unlink(name, dir_fd=dir_fd)


class _PartialMove(OSError):

    def __init__(self, name: str, remaining: List[str]):
        super().__init__(f"{name}: copied, but {len(remaining)} item(s) could not be removed")
        self.remaining = remaining


def _remove_left(dir_fd: int, name: str, prefix: str = "") -> List[str]:
    here = f"{prefix}{name}"
    try:
        st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        return []
    except OSError:
        return [here]
    left: List[str] = []
    if stat.S_ISDIR(st.st_mode):
        try:
            sub = os.open(name, _DIR_FLAGS, dir_fd=dir_fd)
        except OSError:
            return [here]
        try:
            for child in os.listdir(sub):
                left += _remove_left(sub, child, here + "/")
        except OSError:
            left.append(here)
        finally:
            os.close(sub)
        if left:
            return left + [here]
        try:
            os.rmdir(name, dir_fd=dir_fd)
        except OSError:
            return [here]
        return []
    try:
        os.unlink(name, dir_fd=dir_fd)
    except OSError:
        return [here]
    return []


def _move_at(src_fd: int, name: str, dst_fd: int, dst_name: str) -> None:
    """Move between dir fds; no follow, no replace; copy + remove across fs."""
    import errno
    try:
        _rename_noreplace(name, dst_name, src_fd=src_fd, dst_fd=dst_fd)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
        _check_removable(src_fd, name)
        _copy_tree_fd(src_fd, name, dst_fd, dst_name)
        left = _remove_left(src_fd, name)
        if left:
            raise _PartialMove(name, left)
    else:
        _share_moved_in(dst_fd, dst_name)


def _share_moved_in(dst_fd: int, name: str) -> None:
    """Entry renamed into a shared folder from elsewhere -> shared tree. Never raises."""
    try:
        parent = os.fstat(dst_fd)
        if not _shared_folder(parent):
            return
        st = os.stat(name, dir_fd=dst_fd, follow_symlinks=False)
        bits = C.WORKSPACE_SHARED_DIR_BITS if stat.S_ISDIR(st.st_mode) else C.WORKSPACE_SHARED_FILE_BITS
        if st.st_gid == parent.st_gid and stat.S_IMODE(st.st_mode) & bits == bits:
            return
    except OSError:
        return
    _share_tree(dst_fd, name, parent)


def _check_removable(dir_fd: int, name: str, _dev: Optional[int] = None) -> None:
    """PermissionError unless name (and contents) removable.  sticky, mounts, special files."""
    import errno
    if not os.access(".", os.W_OK | os.X_OK, dir_fd=dir_fd):
        raise PermissionError(errno.EACCES, "not removable", name)
    parent = os.stat(".", dir_fd=dir_fd)
    st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    uid = os.geteuid() if hasattr(os, "geteuid") else None
    if uid not in (None, 0) and parent.st_mode & stat.S_ISVTX and uid not in (st.st_uid, parent.st_uid):
        raise PermissionError(errno.EPERM, "not removable (sticky folder)", name)
    if not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode)):
        raise PermissionError(errno.EPERM, "special file not moved", name)
    if not stat.S_ISDIR(st.st_mode):
        return
    if _dev is not None and st.st_dev != _dev:
        raise OSError(errno.EBUSY, "mount point not moved", name)
    sub = os.open(name, _DIR_FLAGS, dir_fd=dir_fd)
    try:
        if not os.access(".", os.W_OK | os.X_OK | os.R_OK, dir_fd=sub):
            raise PermissionError(errno.EACCES, "not removable", name)
        for child in os.listdir(sub):
            _check_removable(sub, child, st.st_dev)
    finally:
        os.close(sub)


def upload_max_files() -> int:
    """Files per upload, zip members incl. (setting workspace_upload_max_files)."""
    return setting_int("workspace_upload_max_files", *C.WORKSPACE_UPLOAD_MAX_FILES_RANGE)


def upload_max_bytes() -> int:
    """Bytes per upload (setting workspace_upload_max_mb)."""
    mb = setting_int("workspace_upload_max_mb", *C.WORKSPACE_UPLOAD_MAX_MB_RANGE)
    return mb * C.BYTES_PER_MB


def size_text(n: int) -> str:
    if n >= 1024 ** 3 and n % (1024 ** 3) == 0:
        return f"{n // 1024 ** 3} GB"
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f} GB"
    return f"{max(1, n // C.BYTES_PER_MB)} MB"


def too_many_files_error(limit: int) -> "WorkspaceError":
    return WorkspaceError(f"More than {limit} files in one upload ({C.UPLOAD_MAX_FILES_SETTING_PATH}).", 413)


def too_large_error(limit: int) -> "WorkspaceError":
    return WorkspaceError(f"The upload is larger than {size_text(limit)} ({C.UPLOAD_MAX_SIZE_SETTING_PATH}).", 413)


class _Budget:
    def __init__(self, files: Optional[int] = None, size: Optional[int] = None):
        self.max_files = upload_max_files() if files is None else files
        self.max_bytes = upload_max_bytes() if size is None else size
        self.files, self.bytes = self.max_files, self.max_bytes

    def take_file(self) -> None:
        if self.files <= 0:
            raise too_many_files_error(self.max_files)
        self.files -= 1


def _write_new(root: Root, rel: str, stream: BinaryIO, budget: _Budget,
               made: Optional[List[str]] = None) -> Tuple[str, int, str]:
    """Write stream as new file at rel (free name). Returns (rel, size, sha256)."""
    resolve(root, rel, must_exist=False)
    parents, name = _split(rel)
    budget.take_file()
    try:
        fd = _retry_denied(lambda: _open_dir(root, parents, create=True, made=made))
    except WorkspaceError:
        budget.files += 1
        raise
    try:
        final = None
        for cand in _candidates(name):
            resolve(root, "/".join([*parents, cand]), must_exist=False)
            def _create(c=cand):
                try:
                    nfd = os.open(c, _NEW_FILE_FLAGS, 0o644, dir_fd=fd)
                    _share_new_file(nfd, fd)
                    return nfd
                except FileExistsError:
                    return None
                except OSError as exc:
                    raise _os_fail(exc, "/".join(parents), root)
            try:
                ofd = _retry_denied(_create)
            except WorkspaceError:
                budget.files += 1
                raise
            if ofd is None:
                continue
            final = cand
            break
        sha, size = hashlib.sha256(), 0
        try:
            with os.fdopen(ofd, "wb") as out:
                while True:
                    chunk = stream.read(_CHUNK)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > budget.bytes:
                        raise too_large_error(budget.max_bytes)
                    sha.update(chunk)
                    out.write(chunk)
        except BaseException:
            try:
                os.unlink(final, dir_fd=fd)
            except OSError:
                pass
            raise
        budget.bytes -= size
        return "/".join([*parents, final]), size, sha.hexdigest()
    finally:
        os.close(fd)


def _hash_file(path: str, cap: int = C.WORKSPACE_OWN_HASH_MAX_BYTES) -> Optional[str]:
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0))
    except OSError:
        return None
    sha, size = hashlib.sha256(), 0
    with os.fdopen(fd, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            return None
        while True:
            chunk = fh.read(_CHUNK)
            if not chunk:
                break
            size += len(chunk)
            if size > cap:
                return None
            sha.update(chunk)
    return sha.hexdigest()


def _prov_read() -> Dict[str, Dict[str, Dict[str, Any]]]:
    from core.json_store import read_json
    return read_json(C.WORKSPACE_PROVENANCE_FILE, dict)


def _prov_write(data: Dict[str, Any]) -> None:
    from core.json_store import write_json
    write_json(C.WORKSPACE_PROVENANCE_FILE, data)


def _prov_id(path: str) -> str:
    return hashlib.sha256(path.encode("utf-8")).hexdigest()[:20]


def _record(owner: Optional[str], root: Root, entries: List[Tuple[str, int, str]], outside: bool,
            *, agent: bool = False, label: str = "", display: str = "") -> None:
    if not entries:
        return
    at = _now().isoformat(timespec="seconds")
    with _LOCK:
        data = _prov_read()
        mine = data.setdefault(owner_key(owner), {})
        for rel, size, sha in entries:
            abs_path = os.path.join(root.path, rel)
            mine[abs_path] = {"id": _prov_id(abs_path), "sha": sha, "size": size, "outside": bool(outside),
                              "at": at, "root": root.path, "rel": rel}
            if agent:
                mine[abs_path]["agent"] = True
            if label:
                mine[abs_path]["label"] = label
            if display:
                mine[abs_path]["display"] = display
        _prov_write(data)


def _prov_move(owner: Optional[str], src: str, dst: str) -> None:
    """Re-key ledger entries under src to dst."""
    with _LOCK:
        data = _prov_read()
        mine = data.get(owner_key(owner)) or {}
        changed = False
        for key in list(mine):
            if is_under(src, key):
                entry = mine.pop(key)
                new = dst + key[len(src):]
                entry["id"] = _prov_id(new)
                entry["rel"] = os.path.relpath(new, entry.get("root") or os.path.dirname(new)).replace(os.sep, "/")
                mine[new] = entry
                changed = True
        if changed:
            _prov_write(data)


def _prov_take(owner: Optional[str], src: str) -> Dict[str, Dict[str, Any]]:
    """Pop entries under src (relative keys)."""
    with _LOCK:
        data = _prov_read()
        mine = data.get(owner_key(owner)) or {}
        out = {}
        for key in list(mine):
            if is_under(src, key):
                out[os.path.relpath(key, src) if key != src else "."] = mine.pop(key)
        if out:
            _prov_write(data)
        return out


def _prov_put(owner: Optional[str], dst: str, taken: Dict[str, Dict[str, Any]]) -> None:
    if not taken:
        return
    with _LOCK:
        data = _prov_read()
        mine = data.setdefault(owner_key(owner), {})
        for sub, entry in taken.items():
            new = dst if sub == "." else os.path.join(dst, sub)
            entry = dict(entry, id=_prov_id(new))
            mine[new] = entry
        _prov_write(data)


def purge_owner(owner: Optional[str]) -> int:
    """Drop deleted user's Trash slots and provenance. Returns entries removed."""
    shutil.rmtree(_trash_dir(owner), ignore_errors=True)
    try:
        from src.data import trash
        with trash._LEDGER_LOCK:
            ledger = trash._ledger_read()
            mine = [k for k, e in ledger.items()
                    if k.startswith(TRASH_SOURCE + ":") and (e or {}).get("owner") == owner]
            for k in mine:
                ledger.pop(k, None)
            if mine:
                trash._ledger_write(ledger)
    except Exception:
        logger.debug("workspace trash ledger purge failed", exc_info=True)
    with _LOCK:
        data = _prov_read()
        gone = data.pop(owner_key(owner), None)
        if gone is not None:
            _prov_write(data)
    return len(gone or {})


def rename_owner(old: str, new: str) -> int:
    """Move Trash slots and provenance to renamed user. Returns entries moved."""
    src, dst = _trash_dir(old), _trash_dir(new)
    if src.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
        for slot in list(src.iterdir()):
            if not (dst / slot.name).exists():
                os.replace(slot, dst / slot.name)
        shutil.rmtree(src, ignore_errors=True)
        try:
            from src.data import trash
            with trash._LEDGER_LOCK:
                data = trash._ledger_read()
                changed = False
                for key, entry in data.items():
                    if key.startswith(TRASH_SOURCE + ":") and (entry or {}).get("owner") == old:
                        entry["owner"] = new
                        changed = True
                if changed:
                    trash._ledger_write(data)
        except Exception:
            logger.debug("workspace trash ledger owner move failed", exc_info=True)
    with _LOCK:
        data = _prov_read()
        moved = data.pop(owner_key(old), None)
        if moved:
            data.setdefault(owner_key(new), {}).update(moved)
        if moved is not None:
            _prov_write(data)
    return len(moved or {})


def notify_changed(owner: Optional[str], *, root: Optional["Root"] = None, session_id: Optional[str] = None) -> None:
    """Open Workspace / project Files views refetch ("workspace" live area, project "files" ping). ``root`` = a
    user change through the routes; ``session_id`` = an agent write in that chat. Never raises."""
    try:
        from core import hooks
        hooks.run("live.publish", owner, "workspace", None, "files", phone=False)
    except Exception:
        logger.debug("workspace ping not sent", exc_info=True)
    try:
        from src.projects import events as project_events
        if root is not None and root.kind == "project" and root.project_id:
            project_events.publish(owner, root.project_id, "files")
        elif session_id:
            project_events.chat_changed(session_id, "files")
    except Exception:
        logger.debug("project files ping not sent", exc_info=True)


_SHELL_PINGS: Dict[str, Any] = {}


def shell_exited(owner: Optional[str], session_id: Optional[str]) -> None:
    """An agent shell call ended (it may have written files): ping open views once, at most every
    ``WORKSPACE_SHELL_PING_SECONDS`` per chat; exits inside that window ride on the pending ping. Never
    raises."""
    key = str(session_id or owner or "")
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        notify_changed(owner, session_id=session_id)
        return
    pending = _SHELL_PINGS.get(key)
    if pending is not None and pending[0] is loop and not loop.is_closed() and not pending[1].cancelled():
        return

    def fire():
        _SHELL_PINGS.pop(key, None)
        notify_changed(owner, session_id=session_id)
    _SHELL_PINGS[key] = (loop, loop.call_later(C.WORKSPACE_SHELL_PING_SECONDS, fire))


def mark_agent_written(owner: Optional[str], paths: Iterable[str], *, ws: Optional[str] = None) -> int:
    """Mark tainted-run agent writes as outside. Never raises; returns entries written."""
    try:
        from src.vault import trust as vault_trust
        if vault_trust.run_taint() is False:
            return 0
        if ws is None:
            from src.tools.execution import get_active_workspace
            ws = get_active_workspace()
        if not ws:
            return 0
        root = Root(os.path.realpath(ws), "path", alias=True)
        entries: List[Tuple[str, int, str]] = []
        for raw in paths:
            real = os.path.realpath(str(raw))
            rel = os.path.relpath(real, root.path)
            if rel in (".", "..") or rel.startswith(".." + os.sep) or os.path.isabs(rel):
                continue
            if not os.path.isfile(real) or os.path.islink(str(raw)):
                continue
            sha = _hash_file(real) or ""
            entries.append((rel.replace(os.sep, "/"), os.path.getsize(real), sha))
        _record(owner, root, entries, True, agent=True)
        return len(entries)
    except Exception:
        logger.debug("workspace: agent write provenance not recorded", exc_info=True)
        return 0


def mark_tool_output_outside(owner: Optional[str], path: str, label: str, *, display: str = "") -> bool:
    """Record untrusted tool-output spill as outside. Never raises; True when recorded."""
    try:
        real = os.path.realpath(str(path))
        if not os.path.isfile(real) or os.path.islink(str(path)):
            return False
        base = default_root_path()
        from core.path_confinement import is_inside
        if base and is_inside(base, real):
            root = Root(base, "default")
        else:
            root = Root(os.path.dirname(real), "path", alias=False)
        rel = os.path.relpath(real, root.path).replace(os.sep, "/")
        _record(owner, root, [(rel, os.path.getsize(real), _hash_file(real) or "")], True,
                agent=True, label=str(label or "tool output"), display=display)
        return True
    except Exception:
        logger.debug("workspace: tool output provenance not recorded", exc_info=True)
        return False


def share_agent_written(paths: Iterable[str], *, ws: Optional[str] = None,
                        made_dirs: Iterable[str] = ()) -> int:
    """Group rw on agent file-tool output. Never raises; returns entries changed."""
    changed = 0
    try:
        own_dirs = {os.path.realpath(str(d)) for d in made_dirs}
        if ws is None:
            from src.tools.execution import get_active_workspace
            ws = get_active_workspace()
        if not ws:
            return 0
        base = os.path.realpath(ws)
        uid = os.geteuid() if hasattr(os, "geteuid") else None
        from core.path_confinement import is_inside
        for raw in [*paths, *own_dirs]:
            real = os.path.realpath(str(raw))
            if real == base or not is_inside(base, real) or os.path.islink(str(raw)):
                continue
            chain = [real]
            cur = os.path.dirname(real)
            while cur != base and is_inside(base, cur):
                chain.append(cur)
                cur = os.path.dirname(cur)
            for path in reversed(chain):
                try:
                    st = os.lstat(path)
                    parent = os.lstat(os.path.dirname(path))
                    if not _shared_folder(parent) or st.st_uid != uid or \
                            not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
                        continue
                    flags = _DIR_FLAGS if stat.S_ISDIR(st.st_mode) else \
                        os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
                    fd = os.open(path, flags)
                    try:
                        changed += _share_fd(fd, parent)
                    finally:
                        os.close(fd)
                except OSError:
                    continue
    except Exception:
        logger.debug("workspace: agent write not shared with the group", exc_info=True)
    return changed


def provenance(owner: Optional[str], path: str) -> Optional[Dict[str, Any]]:
    return (_prov_read().get(owner_key(owner)) or {}).get(os.path.realpath(path))


def is_own_upload(owner: Optional[str], path: str) -> bool:
    """True when path is unchanged own upload of owner (hash match)."""
    entry = provenance(owner, path)
    if not entry or entry.get("outside"):
        return False
    try:
        st = os.stat(path, follow_symlinks=False)
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode) or st.st_size != entry.get("size"):
        return False
    return _hash_file(path) == entry.get("sha")


def _kind(name: str) -> str:
    from src.projects.store import file_kind
    return file_kind(name)


def _entry(root: Root, rel: str, st: os.stat_result, is_dir: bool, prov: Dict[str, Any]) -> Dict[str, Any]:
    abs_path = os.path.join(root.path, rel)
    out = {"name": rel.rsplit("/", 1)[-1], "path": rel, "kind": "folder" if is_dir else _kind(rel),
           "size": None if is_dir else st.st_size, "modified": _iso(st.st_mtime),
           "workspace_path": root.display(rel)}
    entry = prov.get(abs_path)
    if entry:
        out["outside"] = bool(entry.get("outside"))
    if not os.access(abs_path, os.W_OK):
        out["read_only"] = True
    return out


def list_dir(owner: Optional[str], root: Root, rel: Any = "", *, hidden: bool = False) -> Dict[str, Any]:
    """Folder listing; ``hidden`` (admin) adds dot names flagged ``hidden`` (shown, not opened here)."""
    path, rel = resolve(root, rel, allow_root=True)
    if not path.is_dir():
        raise _bad("Not a folder.")
    prov = dict(_prov_read().get(owner_key(data_owner(owner, root))) or {})
    try:
        from src.trust import upload_trust
        who = data_owner(owner, root) or ""
        for row in upload_trust._index().values():
            if (isinstance(row, dict) and row.get("workspace") and str(row.get("owner") or "") == who
                    and upload_trust.state(row) == upload_trust.OUTSIDE and row.get("path")):
                prov.setdefault(os.path.realpath(str(row["path"])), {"outside": True})
    except Exception:
        logger.debug("workspace: upload trust marks not read", exc_info=True)
    entries: List[Dict[str, Any]] = []
    truncated = False
    snap = _snapshot()
    from src.tools.execution import readable_roots_memo
    with readable_roots_memo(), os.scandir(path) as it:
        for e in it:
            dot = _hidden(e.name)
            if dot and not hidden:
                continue
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            is_dir = stat.S_ISDIR(st.st_mode)
            if not (is_dir or stat.S_ISREG(st.st_mode)):
                continue
            child = f"{rel}/{e.name}" if rel else e.name
            if _denied(root, os.path.join(root.path, child), snap):
                continue
            if len(entries) >= C.WORKSPACE_LIST_MAX_ENTRIES:
                truncated = True
                break
            item = _entry(root, child, st, is_dir, prov)
            if dot:
                item.update(hidden=True, read_only=True)
            entries.append(item)
    entries.sort(key=lambda x: (x["kind"] != "folder", x["name"].lower()))
    return {"root": root.view(), "path": rel, "entries": entries, "truncated": truncated}


def tree(root: Root) -> Dict[str, Any]:
    """Visible folders (relative, sorted), capped."""
    base = root.path
    snap = _snapshot()
    from src.tools.execution import readable_roots_memo
    with readable_roots_memo():
        return _tree_walk(root, base, snap)


def _tree_walk(root: Root, base: str, snap) -> Dict[str, Any]:
    out: List[str] = []
    truncated = False
    for cur, dirs, _files in os.walk(base, followlinks=False):
        keep = []
        for d in sorted(dirs):
            full = os.path.join(cur, d)
            if _hidden(d) or os.path.islink(full) or _denied(root, full, snap):
                continue
            keep.append(d)
        dirs[:] = keep
        for d in keep:
            if len(out) >= C.WORKSPACE_TREE_MAX_DIRS:
                truncated = True
                break
            out.append(os.path.relpath(os.path.join(cur, d), base).replace(os.sep, "/"))
        if truncated:
            break
    return {"root": root.view(), "folders": sorted(out, key=str.lower), "truncated": truncated}


def open_file(root: Root, rel: Any) -> Tuple[BinaryIO, int, Path, str]:
    """(open handle, size, path, rel); handle is version sent."""
    path, rel = resolve(root, rel)
    if not path.is_file():
        raise _bad("Not a file.")
    try:
        fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0))
    except OSError:
        raise WorkspaceError("Not found.", 404)
    fh = os.fdopen(fd, "rb")
    return fh, os.fstat(fh.fileno()).st_size, path, rel


def iter_handle(fh: BinaryIO, size: int) -> Iterator[bytes]:
    left = max(0, int(size))
    try:
        while left > 0:
            data = fh.read(min(_CHUNK, left))
            if not data:
                break
            left -= len(data)
            yield data
    finally:
        fh.close()


def preview(owner: Optional[str], root: Root, rel: Any) -> Dict[str, Any]:
    """Viewer payload: text / markdown inline (capped), else kind."""
    fh, size, path, rel = open_file(root, rel)
    kind = _kind(path.name)
    st = os.fstat(fh.fileno())
    out: Dict[str, Any] = {"path": rel, "name": path.name, "kind": kind, "size": size,
                           "workspace_path": root.display(rel),
                           "modified": _iso(st.st_mtime), "version": str(st.st_mtime_ns)}
    entry = provenance(data_owner(owner, root), str(path))
    if entry:
        out["outside"] = bool(entry.get("outside"))
    try:
        if kind == "text" or (kind == "other" and size <= C.WORKSPACE_PREVIEW_TEXT_MAX_BYTES):
            data = fh.read(C.WORKSPACE_PREVIEW_TEXT_MAX_BYTES + 1)
            if kind == "other" and b"\x00" in data[:8192]:
                return out
            out["text"] = data[:C.WORKSPACE_PREVIEW_TEXT_MAX_BYTES].decode("utf-8", errors="replace")
            out["truncated"] = len(data) > C.WORKSPACE_PREVIEW_TEXT_MAX_BYTES
            out["markdown"] = path.suffix.lower() in (".md", ".markdown")
            if kind == "other":
                out["kind"] = "text"
    finally:
        fh.close()
    return out


class _Sink:
    """Write-only zip sink (no tell/seek: data descriptors)."""

    def __init__(self):
        self.buf = bytearray()

    def write(self, data) -> int:
        self.buf += data
        return len(data)

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        out = bytes(self.buf)
        self.buf.clear()
        return out


def zip_members(root: Root, rel: Any) -> Tuple[List[Tuple[str, str]], str]:
    """Folder download (arcname, path) pairs plus zip base name."""
    path, rel = resolve(root, rel, allow_root=True)
    if not path.is_dir():
        raise _bad("Not a folder.")
    if rel:
        name = path.name
    elif root.kind == "project":
        name = "project-files"
    elif root.alias:
        name = "workspace"
    else:
        name = os.path.basename(root.path) or "workspace"
    members: List[Tuple[str, str]] = []
    total = 0
    snap = _snapshot()
    for cur, dirs, files in os.walk(str(path), followlinks=False):
        dirs[:] = sorted(d for d in dirs if not _hidden(d)
                         and not os.path.islink(os.path.join(cur, d)) and not _denied(root, os.path.join(cur, d), snap))
        for f in sorted(files):
            full = os.path.join(cur, f)
            if _hidden(f):
                continue
            try:
                st = os.lstat(full)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode) or _denied(root, full, snap):
                continue
            total += st.st_size
            members.append((os.path.relpath(full, str(path)).replace(os.sep, "/"), full))
            if len(members) > C.WORKSPACE_ZIP_DOWNLOAD_MAX_FILES or total > C.WORKSPACE_ZIP_DOWNLOAD_MAX_BYTES:
                raise WorkspaceError("The folder is too big to download as one zip.", 413)
    return members, name


def iter_zip(members: List[Tuple[str, str]]) -> Iterator[bytes]:
    sink = _Sink()
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        for arc, full in members:
            try:
                fd = os.open(full, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0))
            except OSError:
                continue
            with os.fdopen(fd, "rb") as src:
                st = os.fstat(src.fileno())
                if not stat.S_ISREG(st.st_mode):
                    continue
                info = zipfile.ZipInfo(arc, date_time=datetime.fromtimestamp(max(st.st_mtime, 315532800)).timetuple()[:6])
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                with zf.open(info, "w", force_zip64=True) as dst:
                    while True:
                        chunk = src.read(_CHUNK)
                        if not chunk:
                            break
                        dst.write(chunk)
                        if sink.buf:
                            yield sink.take()
            if sink.buf:
                yield sink.take()
    if sink.buf:
        yield sink.take()


def _is_link_member(info: zipfile.ZipInfo) -> bool:
    return stat.S_ISLNK(info.external_attr >> 16)


def zip_entry_cap(budget: "_Budget") -> int:
    """Entries per archive: folders count too, so twice the file cap."""
    return max(C.WORKSPACE_ZIP_MAX_ENTRIES, 2 * budget.max_files)


def _extract_zip(root: Root, folder: str, name: str, stream: BinaryIO, budget: _Budget,
                 written: List[Tuple[str, int, str]], skipped: List[Dict[str, str]],
                 made: Optional[List[str]] = None) -> str:
    """Extract upload .zip into new folder; skips zip-slip, links, hidden, encrypted, bombs."""
    try:
        zf = zipfile.ZipFile(stream)
    except (zipfile.BadZipFile, OSError):
        raise WorkspaceError(f"{name}: not a readable zip file.", 400)
    with zf:
        infos = zf.infolist()
        cap = zip_entry_cap(budget)
        if len(infos) > cap:
            raise WorkspaceError(f"{name}: more than {cap} entries ({C.UPLOAD_MAX_FILES_SETTING_PATH}).", 413)
        stem = name[:-4] if name.lower().endswith(".zip") else name
        stem = clean(stem.replace("/", "_").strip()) if stem.strip() else "archive"
        base = f"{folder}/{stem}" if folder else stem
        resolve(root, base, must_exist=False)
        parents, last = _split(base)
        fd = _open_dir(root, parents, create=True, made=made)
        try:
            last = _free_name(fd, last)
            try:
                _mkdir(last, fd)
            except OSError:
                raise _bad()
        finally:
            os.close(fd)
        target = "/".join([*parents, last])
        if made is not None:
            made.append(target)
        for info in infos:
            if info.is_dir():
                continue
            label = info.filename[:200]
            try:
                member = clean(info.filename)
            except WorkspaceError:
                skipped.append({"name": label, "reason": "unsafe or hidden path"})
                continue
            if _is_link_member(info):
                skipped.append({"name": label, "reason": "symbolic link"})
                continue
            if info.flag_bits & 0x1:
                skipped.append({"name": label, "reason": "encrypted"})
                continue
            if info.file_size > max(info.compress_size, 1) * C.WORKSPACE_ZIP_MAX_RATIO:
                skipped.append({"name": label, "reason": "compression ratio too high"})
                continue
            try:
                with zf.open(info) as src:
                    written.append(_write_new(root, f"{target}/{member}", src, budget, made))
            except WorkspaceError as exc:
                if exc.status == 413:
                    raise
                skipped.append({"name": label, "reason": str(exc)})
            except (zipfile.BadZipFile, RuntimeError, OSError, EOFError) as exc:
                skipped.append({"name": label, "reason": f"unreadable ({type(exc).__name__})"})
        return target


def _placeholder_name(name: str) -> bool:
    """Name the web app replaces with an auto-title."""
    name = str(name or "").strip()
    if not name or name == "Chat" or name.startswith("Chat:"):
        return True
    return bool(re.match(r"^.+ \d{1,2}:\d{2}:\d{2}$", name))


def _slug(name: str) -> str:
    from core.text_keys import safe_name
    return safe_name(name, "Chat", allowed=r"\w .,()-", repl=" ", strip=" .", collapse_space=True, max_len=40)


def _read_marker(dir_fd: int) -> Optional[str]:
    try:
        fd = os.open(C.WORKSPACE_CHAT_MARKER, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=dir_fd)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as fh:
        try:
            data = json.loads(fh.read(4096).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
    sid = data.get("session_id") if isinstance(data, dict) else None
    return str(sid) if sid else None


def _archived_base(base: str) -> str:
    return f"{base}/{C.WORKSPACE_ARCHIVED_FOLDER}"


def _folder_bases(base: str) -> Tuple[str, ...]:
    return (base, _archived_base(base)) if base == C.CHATS_WORKSPACE_FOLDER else (base,)


def _chat_folders(root: Root, base: str = C.CHATS_WORKSPACE_FOLDER) -> List[Tuple[str, str]]:
    """(rel folder, session id) of chat folders under base (+ Chats/Archived)."""
    out: List[Tuple[str, str]] = []
    for where in _folder_bases(base):
        out += _scan_chat_folders(root, where)
    return out


def _scan_chat_folders(root: Root, where: str, needle: str = "") -> List[Tuple[str, str]]:
    try:
        path, _ = resolve(root, where)
    except WorkspaceError:
        return []
    if not path.is_dir():
        return []
    try:
        with os.scandir(path) as it:
            names = sorted(e.name for e in it if not _hidden(e.name) and e.is_dir(follow_symlinks=False)
                           and (not needle or needle in e.name))
    except OSError:
        return []
    out = []
    for name in names:
        rel = f"{where}/{name}"
        try:
            fd = _open_dir(root, rel.split("/"))
        except WorkspaceError:
            continue
        try:
            sid = _read_marker(fd)
        finally:
            os.close(fd)
        if sid:
            out.append((rel, sid))
    return out


def find_chat_folder(root: Root, session_id: str, base: str = C.CHATS_WORKSPACE_FOLDER) -> Optional[str]:
    """Chat's folder under base (or Archived), else None."""
    sid = str(session_id or "")
    if not sid:
        return None
    needle = f"({sid[:8]})"
    hits: List[str] = []
    for where in _folder_bases(base):
        hits += [rel for rel, s in _scan_chat_folders(root, where, needle) if s == sid]
    live = [r for r in hits if not r.startswith(_archived_base(base) + "/")]
    return (live or hits or [None])[0]


def chat_folder(owner: Optional[str], root: Root, session_id: str, *,
                base: str = C.CHATS_WORKSPACE_FOLDER) -> str:
    """Chat's folder, made on first use."""
    return _retry_denied(lambda: _chat_folder(owner, root, session_id, base))


def _chat_folder(owner: Optional[str], root: Root, session_id: str, base: str) -> str:
    row = _session_row(owner, session_id)
    rel = find_chat_folder(root, row["id"], base)
    if rel and not rel.startswith(_archived_base(base) + "/"):
        return rel
    with _LOCK:
        return _make_chat_folder(owner, root, row, base)


def _make_chat_folder(owner: Optional[str], root: Root, row: Dict[str, Any], base: str) -> str:
    rel = find_chat_folder(root, row["id"], base)
    if rel and not rel.startswith(_archived_base(base) + "/"):
        return rel
    if rel:
        return _unarchive_folder(owner, root, rel, base)
    title = "Chat" if _placeholder_name(row["name"]) else _slug(row["name"])
    name = f"{title} ({row['id'][:8]})"
    fd = _open_dir(root, base.split("/"), create=True)
    try:
        name = _free_name(fd, clean(name))
        _mkdir(name, fd)
        cfd = os.open(name, _DIR_FLAGS, dir_fd=fd)
        try:
            mfd = os.open(C.WORKSPACE_CHAT_MARKER, _NEW_FILE_FLAGS, 0o644, dir_fd=cfd)
            _share_new_file(mfd, cfd)
            with os.fdopen(mfd, "w", encoding="utf-8") as fh:
                json.dump({"session_id": row["id"]}, fh)
        finally:
            os.close(cfd)
    except OSError as exc:
        raise _os_fail(exc, base, root)
    finally:
        os.close(fd)
    return f"{base}/{name}"


def _unarchive_folder(owner: Optional[str], root: Root, rel: str, base: str = C.CHATS_WORKSPACE_FOLDER) -> str:
    """<base>/Archived/<name> -> <base>/<free name>; never replaces."""
    with _LOCK:
        for _ in range(20):
            fd = _open_dir(root, base.split("/"))
            try:
                name = _free_name(fd, _split(rel)[1])
            finally:
                os.close(fd)
            dst = f"{base}/{name}"
            try:
                _rename(owner, root, rel, dst)
                return dst
            except WorkspaceError as exc:
                if exc.status != 409:
                    raise
        raise WorkspaceError("Too many files with that name.", 409)


def default_root() -> Optional[Root]:
    """Default workspace Root, or None."""
    path = default_root_path()
    return Root(path, "default") if path else None


def ensure_shared_folder(root: Root) -> None:
    """Shared/ in default workspace. Never raises."""
    try:
        os.close(_open_dir(root, [C.SHARED_WORKSPACE_FOLDER], create=True))
    except Exception:
        logger.debug("workspace: Shared/ not made", exc_info=True)


def chat_home(owner: Optional[str], session_id: str, *, create: bool = True) -> Optional[str]:
    """Real path of chat's folder; made when create, else None if missing."""
    root = default_root()
    if root is None or not session_id:
        return None
    if create:
        rel = chat_folder(owner, root, str(session_id))
        ensure_shared_folder(root)
    else:
        rel = find_chat_folder(root, str(session_id))
        if rel is None or rel.startswith(_archived_base(C.CHATS_WORKSPACE_FOLDER) + "/"):
            return None
    return os.path.join(root.path, rel)


def restore_chat_folder(owner: Optional[str], session_id: str) -> Optional[str]:
    """Restore chat folder from Chats/Archived/. New folder or None; never raises."""
    try:
        root = default_root()
        if root is None:
            return None
        rel = find_chat_folder(root, str(session_id))
        if not rel or not rel.startswith(_archived_base(C.CHATS_WORKSPACE_FOLDER) + "/"):
            return None
        return _unarchive_folder(owner, root, rel)
    except Exception as exc:
        logger.info("workspace: chat %s folder not brought back: %s", session_id, exc)
        return None


def _chat_slots(owner: Optional[str], session_id: str) -> List[Tuple[Path, Dict[str, Any]]]:
    base = _trash_dir(owner)
    out: List[Tuple[Path, Dict[str, Any]]] = []
    if not base.is_dir():
        return out
    for slot in base.iterdir():
        try:
            meta = json.loads((slot / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if meta.get("chat_session") == str(session_id):
            out.append((slot, meta))
    return out


def trash_chat_folder(owner: Optional[str], session_id: str, *, now: Optional[datetime] = None) -> Optional[str]:
    """Move chat folder to owner's workspace Trash. Slot id or None. Never raises."""
    try:
        root = default_root()
        if root is None:
            return None
        rel = find_chat_folder(root, str(session_id))
        if not rel:
            return None
        out = trash_paths(owner, root, [rel], now=now)
        token = out["trashed"][0]["id"]
        slot = _trash_dir(owner) / token
        meta = json.loads((slot / "meta.json").read_text(encoding="utf-8"))
        meta["chat_session"] = str(session_id)
        (slot / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        try:
            from src.data import trash
            trash.forget(TRASH_SOURCE, token)
        except Exception:
            logger.debug("workspace trash ledger forget failed", exc_info=True)
        return token
    except Exception as exc:
        logger.warning("workspace: chat %s folder not moved to the Trash: %s", session_id, exc)
        return None


def restore_trashed_chat_folder(owner: Optional[str], session_id: str) -> Optional[str]:
    """Restore trashed chat folder (free name). Path or None. Never raises."""
    done = None
    for slot, _meta in _chat_slots(owner, session_id):
        try:
            done = trash_restore(owner, slot.name)["path"]
        except Exception as exc:
            logger.warning("workspace: chat %s folder not restored from the Trash: %s", session_id, exc)
    return done


def purge_chat_folder(owner: Optional[str], session_id: str) -> int:
    """Purged chat: drop its Trash slots and workspace folder. Never raises."""
    removed = 0
    for slot, _meta in _chat_slots(owner, session_id):
        shutil.rmtree(slot, ignore_errors=True)
        removed += 1
    try:
        root = default_root()
        rel = find_chat_folder(root, str(session_id)) if root is not None else None
        if rel:
            parents, name = _split(rel)
            fd = _open_dir(root, parents)
            try:
                _remove_at(fd, name)
            finally:
                os.close(fd)
            _prov_take(owner, os.path.join(root.path, rel))
            removed += 1
    except Exception as exc:
        logger.warning("workspace: chat %s folder not removed: %s", session_id, exc)
    try:
        from src.tools.utils import get_upload_handler
        handler = get_upload_handler()
        if handler is not None and hasattr(handler, "forget_chat_rows"):
            handler.forget_chat_rows(str(session_id))
    except Exception:
        logger.debug("workspace: upload rows of chat %s not dropped", session_id, exc_info=True)
    return removed


def _prefix_of(path: str) -> str:
    """path relative to default workspace ("" outside)."""
    from core.path_confinement import is_inside
    base = default_root_path()
    if not base or not is_inside(base, path) or os.path.realpath(path) == base:
        return ""
    return os.path.relpath(os.path.realpath(path), base).replace(os.sep, "/")


def agent_path(path: str) -> str:
    """Agent name for path: /workspace/<rel> in default, else real path."""
    real = os.path.realpath(str(path))
    base = default_root_path()
    if base and real == base:
        return C.WORKSPACE_MOUNT
    rel = _prefix_of(real)
    return f"{C.WORKSPACE_MOUNT}/{rel}" if rel else real


def chat_upload_location(owner: Optional[str], session_id: str) -> Tuple[Root, str]:
    """(root, folder) for chat attachments, made on use."""
    return _chat_sub_location(owner, session_id, C.WORKSPACE_UPLOADS_FOLDER)


def chat_tool_output_location(owner: Optional[str], session_id: str) -> Tuple[Root, str]:
    """(root, folder) for chat tool-output spill; chat folder made on use."""
    return _chat_sub_location(owner, session_id, C.TOOL_OUTPUT_FOLDER)


def _chat_sub_location(owner: Optional[str], session_id: str, sub: str) -> Tuple[Root, str]:
    sid = str(session_id)
    row = _session_row(owner, sid)
    from src.projects import store as projects
    ws, status = projects.workspace_for_session(sid, row["owner"] or owner or None)
    if ws:
        real = os.path.realpath(ws)
        root = Root(real, "project", sid, projects.project_for_workspace(ws) or "",
                    owner=row["owner"], prefix=_prefix_of(real))
        return root, chat_folder(owner, root, sid, base=sub)
    if status:
        raise WorkspaceError("This chat's project is archived. Restore the project first.", 409)
    root = default_root()
    if root is None:
        raise WorkspaceError("No workspace folder is set up.", 404)
    folder = chat_folder(owner, root, sid)
    ensure_shared_folder(root)
    return root, f"{folder}/{sub}"


def _upload_areas() -> List[str]:
    """Real paths where stored chat attachments may live."""
    out = []
    root = default_root_path()
    if root:
        out.append(os.path.join(root, C.CHATS_WORKSPACE_FOLDER))
    try:
        from src.projects import store as projects
        out.append(os.path.realpath(str(projects.workspace_base())))
    except Exception:
        pass
    return out


def is_chat_upload_path(path: Any) -> bool:
    """Path is canonical, regular, single-link file in chat Uploads folder."""
    from core.path_confinement import is_inside
    text = str(path or "")
    if not text or not os.path.isabs(text):
        return False
    try:
        real = os.path.realpath(text)
        if real != os.path.normpath(text):
            return False
        st = os.lstat(real)
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1:
        return False
    for area in _upload_areas():
        if area and is_inside(area, real) and real != area:
            parts = os.path.relpath(real, area).split(os.sep)
            if C.WORKSPACE_UPLOADS_FOLDER in parts[:-1] and not any(_hidden(p) for p in parts):
                return True
    return False


def _same_file(dir_fd: int, name: str, size: int, sha: str) -> bool:
    try:
        st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode) or st.st_size != size:
        return False
    try:
        fd = os.open(name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0), dir_fd=dir_fd)
    except OSError:
        return False
    h = hashlib.sha256()
    with os.fdopen(fd, "rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK), b""):
            h.update(chunk)
    return h.hexdigest() == sha


def _sha_of(path: str) -> Tuple[int, str]:
    h, size = hashlib.sha256(), 0
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0))
    with os.fdopen(fd, "rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK), b""):
            size += len(chunk)
            h.update(chunk)
    return size, h.hexdigest()


def _upload_name(name: Any) -> str:
    base = os.path.basename(str(name or "").replace("\\", "/")).strip() or "upload"
    try:
        return clean(base)
    except WorkspaceError:
        return "upload" + (os.path.splitext(base)[1] if not base.startswith(".") else "")


def _store_in_folder(root: Root, folder: str, src_path: str, name: str, size: int, sha: str) -> Tuple[str, bool]:
    """Copy src_path into folder, sha-checked. Returns (rel, new)."""
    base = _upload_name(name)
    with _LOCK:
        fd = _retry_denied(lambda: _open_dir(root, folder.split("/"), create=True))
        try:
            for n, cand in enumerate(_candidates(base)):
                if n >= 50 or not os.path.lexists(os.path.join(root.path, folder, cand)):
                    break
                if _same_file(fd, cand, size, sha):
                    return f"{folder}/{cand}", False
        finally:
            os.close(fd)
        with open(src_path, "rb") as fh:
            rel, wsize, wsha = _write_new(root, f"{folder}/{base}", fh,
                                          _Budget(1, max(size, upload_max_bytes())))
    if (wsize, wsha) != (size, sha):
        _rollback(root, [(rel, wsize, wsha)], [])
        raise WorkspaceError("The stored copy does not match the upload.", 500)
    return rel, True


def place_chat_upload(owner: Optional[str], session_id: Optional[str], upload_id: str,
                      handler: Any) -> Optional[str]:
    """Move pending attachment into chat upload folder. Stored path or None; never raises."""
    if not session_id or handler is None:
        return None
    try:
        info = handler.get_upload_info(str(upload_id))
        if not isinstance(info, dict):
            return None
        if info.get("workspace"):
            return str(info.get("path") or "") or None
        src = str(info.get("path") or "")
        if not src or not os.path.isfile(src) or os.path.islink(src) or not handler._inside_upload_dir(src):
            return None
        if (info.get("owner") or "") != (_session_row(None, str(session_id))["owner"] or ""):
            return None
        size, sha = _sha_of(src)
        want = str(info.get("hash") or info.get("checksum_sha256") or "")
        if want and want != sha:
            logger.warning("workspace: upload %s bytes differ from its index hash; not moved", upload_id)
            return None
        root, folder = chat_upload_location(owner, str(session_id))
        rel, new = _store_in_folder(root, folder, src,
                                    str(info.get("original_name") or info.get("name") or ""), size, sha)
        real = os.path.realpath(os.path.join(root.path, rel))
        chat_dir = folder[:-len("/" + C.WORKSPACE_UPLOADS_FOLDER)] if root.kind != "project" else folder
        meta = {"session_id": str(session_id), "root": root.path, "rel": rel,
                "in_folder": os.path.relpath(rel, chat_dir).replace(os.sep, "/"),
                "project_id": root.project_id or "", "at": _now().isoformat(timespec="seconds")}
        if not handler.place_upload(str(upload_id), real, meta):
            if new:
                _rollback(root, [(rel, size, sha)], [])
            return None
        return real
    except Exception as exc:
        logger.info("workspace: chat upload %s not stored in the workspace: %s", upload_id, exc)
        return None


def refind_chat_upload(row: Dict[str, Any]) -> Optional[str]:
    """Refind moved attachment by chat folder + hash. None otherwise."""
    meta = row.get("workspace") if isinstance(row, dict) else None
    if not isinstance(meta, dict) or not meta.get("session_id") or not meta.get("in_folder"):
        return None
    try:
        sid = str(meta["session_id"])
        pid = str(meta.get("project_id") or "")
        if pid:
            from src.projects import store as projects
            root = Root(os.path.realpath(str(projects.files_dir(pid))), "project", sid, pid)
            folder = find_chat_folder(root, sid, base=C.WORKSPACE_UPLOADS_FOLDER)
        else:
            root = default_root()
            folder = find_chat_folder(root, sid) if root is not None else None
        if not folder:
            return None
        inner = clean(str(meta["in_folder"]))
        cand = os.path.join(root.path, folder, inner)
        if not is_chat_upload_path(cand):
            return None
        want = str(row.get("hash") or row.get("checksum_sha256") or "")
        if want and _sha_of(cand)[1] != want:
            return None
        return cand
    except Exception:
        logger.debug("workspace: stored attachment not found again", exc_info=True)
        return None


def copy_into_chat(owner: Optional[str], session_id: str, src_path: str, name: str) -> Optional[str]:
    """Copy attachment from another chat's folder. Copy path or None; never raises."""
    try:
        if not is_chat_upload_path(src_path):
            return None
        root, folder = chat_upload_location(owner, str(session_id))
        if os.path.dirname(os.path.realpath(src_path)) == os.path.realpath(os.path.join(root.path, folder)):
            return os.path.realpath(src_path)
        size, sha = _sha_of(src_path)
        rel, _new = _store_in_folder(root, folder, src_path, name, size, sha)
        return os.path.realpath(os.path.join(root.path, rel))
    except Exception as exc:
        logger.info("workspace: attachment not copied into chat %s: %s", session_id, exc)
        return None


def chip(root: Root, rels: List[str], label: str) -> Dict[str, Any]:
    """Composer chip telling agent about paths."""
    paths = [root.display(r) for r in rels[:C.WORKSPACE_ACTION_MAX_FILES]]
    more = len(rels) - len(paths)
    text = "Workspace files: " + ", ".join(paths) + (f" (+{more} more)" if more > 0 else "")
    return {"kind": "workspace_files", "label": label, "paths": paths, "text": text}


def _rollback(root: Root, written: List[Tuple[str, int, str]], made: List[str]) -> None:
    """Remove upload-written files, then its empty folders (no-follow fds)."""
    for rel, _size, _sha in written:
        parents, name = _split(rel)
        try:
            fd = _open_dir(root, parents)
        except WorkspaceError:
            continue
        try:
            os.unlink(name, dir_fd=fd)
        except OSError:
            pass
        finally:
            os.close(fd)
    for rel in sorted(set(made), key=lambda r: r.count("/"), reverse=True):
        parents, name = _split(rel)
        try:
            fd = _open_dir(root, parents)
        except WorkspaceError:
            continue
        try:
            os.rmdir(name, dir_fd=fd)
        except OSError:
            pass
        finally:
            os.close(fd)


def upload(owner: Optional[str], root: Root, files: List[Tuple[str, BinaryIO]], *, folder: Any = "",
           outside: bool = False, unzip: bool = True) -> Dict[str, Any]:
    """Store uploads under folder. Names may carry rel paths; .zip extracted when unzip."""
    folder = clean(folder, allow_empty=True)
    if folder:
        fpath, folder = resolve(root, folder, must_exist=False)
        if fpath.exists() and not fpath.is_dir():
            raise _bad("Not a folder.")
    budget = _Budget()
    written: List[Tuple[str, int, str]] = []
    skipped: List[Dict[str, str]] = []
    folders: List[str] = []
    made: List[str] = []
    try:
        for name, stream in files:
            label = str(name or "file")[:200]
            try:
                rel = clean(name)
            except WorkspaceError:
                skipped.append({"name": label, "reason": "unsafe or hidden path"})
                continue
            target = f"{folder}/{rel}" if folder else rel
            try:
                if unzip and rel.lower().endswith(".zip"):
                    parents, last = _split(target)
                    folders.append(_extract_zip(root, "/".join(parents), last, stream, budget, written, skipped, made))
                else:
                    written.append(_write_new(root, target, stream, budget, made))
            except WorkspaceError as exc:
                if exc.status == 413:
                    raise
                skipped.append({"name": label, "reason": str(exc)})
    except WorkspaceError as exc:
        if exc.status != 413:
            raise
        _rollback(root, written, made)
        raise WorkspaceError(f"{exc} Nothing from this upload was kept.", 413)
    _record(data_owner(owner, root), root, written, outside)
    prov = _prov_read().get(owner_key(data_owner(owner, root))) or {}
    entries = []
    for rel, _size, _sha in written:
        try:
            st = os.stat(os.path.join(root.path, rel), follow_symlinks=False)
        except OSError:
            continue
        entries.append(_entry(root, rel, st, False, prov))
    n = len(written)
    where = root.display(folder)
    label = f"{n} file{'' if n == 1 else 's'} added to {where}"
    return {"files": entries, "skipped": skipped, "folder": folder, "extracted": folders,
            "chip": chip(root, folders + [r for r, _s, _h in written if not any(r.startswith(f + "/") for f in folders)],
                         label) if n else None}


def make_folder(root: Root, rel: Any) -> Dict[str, Any]:
    return _retry_denied(lambda: _make_folder(root, rel))


def _make_folder(root: Root, rel: Any) -> Dict[str, Any]:
    path, rel = resolve(root, rel, must_exist=False)
    if os.path.lexists(str(path)):
        raise WorkspaceError("Something with that name exists.", 409)
    parents, name = _split(rel)
    fd = _open_dir(root, parents, create=True)
    try:
        _mkdir(name, fd)
    except FileExistsError:
        raise WorkspaceError("Something with that name exists.", 409)
    except OSError as exc:
        raise _os_fail(exc, "/".join(parents), root)
    finally:
        os.close(fd)
    return {"path": rel, "workspace_path": root.display(rel),
            "undo": [{"op": "trash_new", "path": rel}]}


def _rename(owner: Optional[str], root: Root, src_rel: str, dst_rel: str) -> None:
    _retry_denied(lambda: _rename_once(owner, root, src_rel, dst_rel))


def _rename_once(owner: Optional[str], root: Root, src_rel: str, dst_rel: str) -> None:
    src, src_rel = resolve(root, src_rel)
    dst, dst_rel = resolve(root, dst_rel, must_exist=False)
    if os.path.lexists(str(dst)):
        raise WorkspaceError("Something with that name exists.", 409)
    if src.is_dir() and (dst_rel + "/").startswith(src_rel + "/"):
        raise _bad("A folder can't go inside itself.")
    sp, sn = _split(src_rel)
    dp, dn = _split(dst_rel)
    sfd = _open_dir(root, sp)
    try:
        dfd = _open_dir(root, dp)
        try:
            st = os.stat(sn, dir_fd=sfd, follow_symlinks=False)
            if stat.S_ISLNK(st.st_mode):
                raise _bad("Links are not followed here.")
            _rename_noreplace(sn, dn, src_fd=sfd, dst_fd=dfd)
        except FileExistsError:
            raise WorkspaceError("Something with that name exists.", 409)
        except OSError as exc:
            raise _os_fail(exc, src_rel, root, fix=["/".join(sp), "/".join(dp)])
        finally:
            os.close(dfd)
    finally:
        os.close(sfd)
    _prov_move(data_owner(owner, root), str(src), os.path.join(root.path, dst_rel))


def rename(owner: Optional[str], root: Root, rel: Any, new_name: Any) -> Dict[str, Any]:
    _src, rel = resolve(root, rel)
    name = str(new_name or "").strip()
    if not name or "/" in name or "\\" in name:
        raise _bad("Give a new name (no folders).")
    parents, old = _split(rel)
    dst = "/".join([*parents, clean(name)])
    with _LOCK:
        _rename(owner, root, rel, dst)
    return {"path": dst, "workspace_path": root.display(dst),
            "undo": [{"op": "move", "from": dst, "to": rel}]}


def move(owner: Optional[str], root: Root, rels: Iterable[Any], to_folder: Any) -> Dict[str, Any]:
    dest, to_folder = resolve(root, to_folder, allow_root=True)
    if not dest.is_dir():
        raise _bad("Not a folder.")
    moved, undo = [], []
    with _LOCK:
        for raw in rels:
            _src, rel = resolve(root, raw)
            parents, name = _split(rel)
            if "/".join(parents) == to_folder:
                continue
            fd = _open_dir(root, to_folder.split("/") if to_folder else [])
            try:
                free = _free_name(fd, name)
            finally:
                os.close(fd)
            dst = f"{to_folder}/{free}" if to_folder else free
            _rename(owner, root, rel, dst)
            moved.append({"from": rel, "path": dst})
            undo.append({"op": "move", "from": dst, "to": rel})
    return {"moved": moved, "undo": list(reversed(undo))}


CONFLICT_MODES = ("keep_both", "replace", "skip", "ask")


def conflict_mode(raw: Any) -> str:
    mode = str(raw or "keep_both")
    if mode not in CONFLICT_MODES:
        raise _bad("on_conflict must be keep_both, replace, skip or ask.")
    return mode


def clashes(root: Root, rels: Iterable[Any], to_folder: Any) -> List[str]:
    """Names in rels already taken in to_folder (excluding an item already there)."""
    dest, to_folder = resolve(root, to_folder, allow_root=True)
    if not dest.is_dir():
        raise _bad("Not a folder.")
    out = []
    for raw in rels:
        _src, rel = resolve(root, raw)
        parents, name = _split(rel)
        if "/".join(parents) == to_folder:
            continue
        if os.path.lexists(os.path.join(str(dest), name)):
            out.append(name)
    return out


def _target_name(root: Root, to_folder: str, name: str, mode: str,
                 owner: Optional[str], undo_after: List[Dict[str, Any]],
                 sources: Iterable[str] = ()) -> Optional[str]:
    """Free / replaced / None (skip) name for name in to_folder. ``sources``: every rel of the move / copy
    (a clash holding one of them is never replaced)."""
    dst = f"{to_folder}/{name}" if to_folder else name
    path, _ = resolve(root, dst, must_exist=False)
    if not os.path.lexists(str(path)):
        return name
    if mode == "skip":
        return None
    if mode == "replace":
        held = next((s for s in sources if s == dst or s.startswith(dst + "/")), None)
        if held is not None:
            raise WorkspaceError(f"{dst} holds {held}, so it can't be replaced by it.", 409)
        out = trash_paths(owner, root, [dst])
        undo_after.extend(out["undo"])
        return name
    fd = _open_dir(root, to_folder.split("/") if to_folder else [])
    try:
        return _free_name(fd, name)
    finally:
        os.close(fd)


def _put_replaced_back(owner: Optional[str], restore: List[Dict[str, Any]], since: int) -> None:
    """Failed move / copy: the item it replaced comes back from the Trash."""
    for entry in restore[since:]:
        if entry.get("op") == "trash_restore":
            try:
                trash_restore(owner, entry["id"])
            except Exception:
                logger.warning("replaced item not put back from the Trash", exc_info=True)
    del restore[since:]


def move_items(owner: Optional[str], root: Root, rels: Iterable[Any], to_folder: Any,
               on_conflict: Any = "keep_both") -> Dict[str, Any]:
    """move() with a clash policy: keep_both (free name), replace (old one to the Trash), skip."""
    mode = conflict_mode(on_conflict)
    if mode == "keep_both":
        return move(owner, root, rels, to_folder)
    dest, to_folder = resolve(root, to_folder, allow_root=True)
    if not dest.is_dir():
        raise _bad("Not a folder.")
    moved, skipped, undo, restore = [], [], [], []
    with _LOCK:
        picked = [resolve(root, raw) for raw in rels]
        sources = [rel for _src, rel in picked]
        for _src, rel in picked:
            parents, name = _split(rel)
            if "/".join(parents) == to_folder:
                continue
            if _src.is_dir() and (to_folder + "/").startswith(rel + "/"):
                raise _bad("A folder can't go inside itself.")
            since = len(restore)
            free = _target_name(root, to_folder, name, mode, owner, restore, sources)
            if free is None:
                skipped.append(rel)
                continue
            dst = f"{to_folder}/{free}" if to_folder else free
            try:
                _rename(owner, root, rel, dst)
            except Exception:
                _put_replaced_back(owner, restore, since)
                raise
            moved.append({"from": rel, "path": dst})
            undo.append({"op": "move", "from": dst, "to": rel})
    return {"moved": moved, "skipped": skipped, "undo": list(reversed(undo)) + restore}


def _tree_size(path: str, budget: _Budget) -> None:
    """Charge a copy of path to budget (files, bytes); raises past the caps."""
    st = os.lstat(path)
    if stat.S_ISDIR(st.st_mode):
        for cur, dirs, files in os.walk(path, followlinks=False):
            for f in files:
                budget.take_file()
                try:
                    budget.bytes -= os.lstat(os.path.join(cur, f)).st_size
                except OSError:
                    continue
                if budget.bytes < 0:
                    raise too_large_error(budget.max_bytes)
        return
    budget.take_file()
    budget.bytes -= st.st_size
    if budget.bytes < 0:
        raise too_large_error(budget.max_bytes)


def _prov_copy(owner: Optional[str], src: str, dst: str) -> None:
    """Copies keep their sources' trust marks (outside stays outside)."""
    with _LOCK:
        data = _prov_read()
        mine = data.get(owner_key(owner)) or {}
        add = {}
        for key, entry in mine.items():
            if is_under(src, key):
                new = dst + key[len(src):]
                add[new] = dict(entry, id=_prov_id(new),
                                rel=os.path.relpath(new, entry.get("root") or os.path.dirname(new)).replace(os.sep, "/"))
        if add:
            mine.update(add)
            data[owner_key(owner)] = mine
            _prov_write(data)


def copy_items(owner: Optional[str], root: Root, rels: Iterable[Any], to_folder: Any,
               on_conflict: Any = "keep_both") -> Dict[str, Any]:
    """Copy files / folders into to_folder (same root). Same folder = duplicate (free name)."""
    mode = conflict_mode(on_conflict)
    dest, to_folder = resolve(root, to_folder, allow_root=True)
    if not dest.is_dir():
        raise _bad("Not a folder.")
    budget = _Budget()
    items = []
    for raw in rels:
        src, rel = resolve(root, raw)
        if src.is_dir() and (to_folder + "/").startswith(rel + "/"):
            raise _bad("A folder can't be copied inside itself.")
        _tree_size(str(src), budget)
        items.append((src, rel))
    copied, skipped, undo, restore = [], [], [], []
    who = data_owner(owner, root)
    with _LOCK:
        for src, rel in items:
            parents, name = _split(rel)
            same = "/".join(parents) == to_folder
            since = len(restore)
            free = _target_name(root, to_folder, name, "keep_both" if same else mode, owner, restore,
                                [r for _s, r in items])
            if free is None:
                skipped.append(rel)
                continue
            dst = f"{to_folder}/{free}" if to_folder else free

            def _do(rel=rel, parents=parents, name=name, free=free):
                sfd = _open_dir(root, parents)
                try:
                    dfd = _open_dir(root, to_folder.split("/") if to_folder else [])
                    try:
                        st = os.stat(name, dir_fd=sfd, follow_symlinks=False)
                        if stat.S_ISLNK(st.st_mode):
                            raise _bad("Links are not followed here.")
                        try:
                            _copy_tree_fd(sfd, name, dfd, free)
                        except FileExistsError:
                            raise WorkspaceError("Something with that name exists.", 409)
                        except OSError as exc:
                            try:
                                _remove_at(dfd, free)
                            except OSError:
                                pass
                            raise _os_fail(exc, to_folder, root, fix=[to_folder])
                    finally:
                        os.close(dfd)
                finally:
                    os.close(sfd)
            try:
                resolve(root, dst, must_exist=False)
                _retry_denied(_do)
            except Exception:
                _put_replaced_back(owner, restore, since)
                raise
            _prov_copy(who, str(src), os.path.join(root.path, dst))
            copied.append({"from": rel, "path": dst})
            undo.append({"op": "trash_new", "path": dst})
    return {"copied": copied, "skipped": skipped, "undo": list(reversed(undo)) + restore}


def write_text(owner: Optional[str], root: Root, rel: Any, content: Any, *,
               base_mtime: Any = None, create: bool = False) -> Dict[str, Any]:
    """Save a text file. base_mtime (the `modified` the editor loaded) must still match, else 409.
    create: a new file (409 if the name is taken)."""
    text = content if isinstance(content, str) else None
    if text is None:
        raise _bad("content must be text.")
    data = text.encode("utf-8")
    if len(data) > C.WORKSPACE_TEXT_SAVE_MAX_BYTES:
        raise WorkspaceError(f"Too large to save here (over {size_text(C.WORKSPACE_TEXT_SAVE_MAX_BYTES)}).", 413)
    path, rel = resolve(root, rel, must_exist=False)
    if not rel:
        raise _bad()
    parents, name = _split(rel)
    if _hidden(name):
        raise _bad("A name can't start with a dot.")
    exists = os.path.lexists(str(path))
    if create and exists:
        raise WorkspaceError("Something with that name exists.", 409)
    if not create and not exists:
        raise WorkspaceError("Not found.", 404)

    def _save():
        fd = _open_dir(root, parents, create=create)
        try:
            mode = 0o644
            if exists:
                st = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if not stat.S_ISREG(st.st_mode):
                    raise _bad("Not a file.")
                if base_mtime not in (None, "") and str(base_mtime) not in (_iso(st.st_mtime), str(st.st_mtime_ns)):
                    raise WorkspaceError("The file changed since you opened it. Reload it, or save a copy.", 409)
                mode = stat.S_IMODE(st.st_mode)
            tmp = f".outis-save-{uuid.uuid4().hex[:12]}"
            try:
                tfd = os.open(tmp, _NEW_FILE_FLAGS, mode, dir_fd=fd)
            except OSError as exc:
                raise _os_fail(exc, "/".join(parents), root)
            try:
                _share_new_file(tfd, fd)
                with os.fdopen(tfd, "wb") as out:
                    out.write(data)
                    out.flush()
                    os.fsync(out.fileno())
                if exists:
                    os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
                else:
                    _rename_noreplace(tmp, name, src_fd=fd, dst_fd=fd)
            except FileExistsError:
                raise WorkspaceError("Something with that name exists.", 409)
            except OSError as exc:
                raise _os_fail(exc, "/".join(parents), root)
            finally:
                try:
                    os.unlink(tmp, dir_fd=fd)
                except OSError:
                    pass
            st = os.stat(name, dir_fd=fd, follow_symlinks=False)
            return st
        finally:
            os.close(fd)

    with _LOCK:
        st = _retry_denied(_save)
    out = {"path": rel, "workspace_path": root.display(rel), "size": st.st_size, "modified": _iso(st.st_mtime),
           "version": str(st.st_mtime_ns)}
    if not exists:
        out["undo"] = [{"op": "trash_new", "path": rel}]
    return out


def tree_children(root: Root, rel: Any = "") -> Dict[str, Any]:
    """Lazy tree: visible sub-folders of one folder, each with has_children."""
    path, rel = resolve(root, rel, allow_root=True)
    if not path.is_dir():
        raise _bad("Not a folder.")
    snap = _snapshot()
    from src.tools.execution import readable_roots_memo

    def _visible_dirs(p: str) -> Iterator[str]:
        with os.scandir(p) as it:
            for e in it:
                if _hidden(e.name) or not e.is_dir(follow_symlinks=False):
                    continue
                if _denied(root, os.path.join(p, e.name), snap):
                    continue
                yield e.name

    out: List[Dict[str, Any]] = []
    truncated = False
    with readable_roots_memo():
        try:
            names = sorted(_visible_dirs(str(path)), key=str.lower)
        except OSError:
            names = []
        for name in names:
            if len(out) >= C.WORKSPACE_LIST_MAX_ENTRIES:
                truncated = True
                break
            child = f"{rel}/{name}" if rel else name
            try:
                has = next(_visible_dirs(os.path.join(str(path), name)), None) is not None
            except OSError:
                has = False
            out.append({"path": child, "name": name, "has_children": has})
    return {"root": root.view(), "path": rel, "folders": out, "truncated": truncated}


def places(owner: Optional[str], root: Root) -> Dict[str, Any]:
    """Places for the sidebar: this chat's own folder (made on first use), Shared, Projects."""
    home = None
    if root.kind == "chat" and root.session_id and root.alias:
        try:
            home = chat_folder(owner, root, root.session_id)
        except WorkspaceError:
            home = None
    have = {}
    for key, name in (("shared", C.SHARED_WORKSPACE_FOLDER), ("projects", C.PROJECTS_WORKSPACE_FOLDER)):
        have[key] = root.alias and os.path.isdir(os.path.join(root.path, name)) and root.kind != "project"
    return {"root": root.view(), "home": home, "shared": C.SHARED_WORKSPACE_FOLDER if have["shared"] else None,
            "projects": C.PROJECTS_WORKSPACE_FOLDER if have["projects"] else None}


def zip_selection(root: Root, rels: Iterable[Any]) -> Tuple[List[Tuple[str, str]], str]:
    """Several files / folders as one zip: (arcname, path) pairs plus zip base name."""
    members: List[Tuple[str, str]] = []
    seen = set()
    first_parent = None
    total = 0
    for raw in list(rels)[:C.WORKSPACE_ZIP_DOWNLOAD_MAX_FILES]:
        path, rel = resolve(root, raw)
        parents, name = _split(rel)
        if first_parent is None:
            first_parent = parents
        if path.is_dir():
            inner, _n = zip_members(root, rel)
            pairs = [(f"{name}/{arc}", full) for arc, full in inner]
        else:
            pairs = [(name, str(path))]
        for arc, full in pairs:
            if arc in seen:
                continue
            seen.add(arc)
            try:
                total += os.lstat(full).st_size
            except OSError:
                continue
            members.append((arc, full))
            if len(members) > C.WORKSPACE_ZIP_DOWNLOAD_MAX_FILES or total > C.WORKSPACE_ZIP_DOWNLOAD_MAX_BYTES:
                raise WorkspaceError("The selection is too big to download as one zip.", 413)
    if not members:
        raise _bad("Nothing to download.")
    base = (first_parent or [""])[-1] if first_parent else ""
    return members, f"{base or 'workspace'}-selection"


def _trash_dir(owner: Optional[str]) -> Path:
    return Path(C.WORKSPACE_TRASH_DIR) / owner_key(owner)


def _trash_move(root: Root, rel: str, slot: Path) -> None:
    """root/rel -> slot/item via no-follow fd; swapped parent moves nothing."""
    parents, name = _split(rel)
    sfd = _open_dir(root, parents)
    try:
        st = os.stat(name, dir_fd=sfd, follow_symlinks=False)
        if not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)):
            raise _bad("Links are not followed here.")
        dfd = os.open(str(slot), _DIR_FLAGS)
        try:
            _move_at(sfd, name, dfd, "item")
        finally:
            os.close(dfd)
    finally:
        os.close(sfd)


def _trash_move_mapped(root: Root, rel: str, slot: Path) -> None:
    """_trash_move with refusal as _Denied (retryable)."""
    left = slot / "item"
    if os.path.lexists(str(left)):
        if os.path.isdir(str(left)) and not os.path.islink(str(left)):
            shutil.rmtree(str(left), ignore_errors=True)
        else:
            os.unlink(str(left))
    try:
        _trash_move(root, rel, slot)
    except _PartialMove:
        raise
    except OSError as exc:
        raise _os_fail(exc, rel, root, fix=[rel.rsplit("/", 1)[0] if "/" in rel else ""])


def _restore_move(slot: Path, root: Root, rel: str, *, dot_name: bool = False) -> str:
    """slot/item -> free name at root/rel via no-follow fd; returns final rel."""
    parents, name = _split(rel)
    dfd = _open_dir(root, parents, create=True)
    try:
        sfd = os.open(str(slot), _DIR_FLAGS)
        try:
            for cand in _candidates(name):
                final = "/".join([*parents, cand])
                resolve(root, final, must_exist=False, dot_name=dot_name)
                try:
                    _move_at(sfd, "item", dfd, cand)
                    return final
                except _PartialMove:
                    return final
                except FileExistsError:
                    continue
        finally:
            os.close(sfd)
    finally:
        os.close(dfd)
    raise WorkspaceError("Too many files with that name.", 409)


def _resolve_trashable(root: Root, raw: Any) -> Tuple[Path, str]:
    """``resolve``, plus the one hidden thing a person may delete here: a folder a tool can make again."""
    path, rel = resolve(root, raw, dot_name=True)
    if _hidden(path.name):
        from src.projects import purge_sort
        if not path.is_dir() or not purge_sort.disposable(path):
            raise WorkspaceError(f"{rel}: of hidden items, only folders a tool can make again can be moved to "
                                 "the Trash here, and only when all of it can be read and no git repository is inside.", 403)
    return path, rel


def trash_paths(owner: Optional[str], root: Root, rels: Iterable[Any], *, now: Optional[datetime] = None,
                hidden_rebuildable: bool = False) -> Dict[str, Any]:
    """Move to the Trash. ``hidden_rebuildable`` (the delete route only): see ``_resolve_trashable``."""
    from src.data import trash
    out, undo = [], []
    owner = data_owner(owner, root)
    find_path = _resolve_trashable if hidden_rebuildable else resolve
    with _LOCK:
        rels = list(rels)
        if hidden_rebuildable:  # a refusal comes before anything moved
            for raw in rels:
                find_path(root, raw)
        for raw in rels:
            path, rel = find_path(root, raw)
            token = uuid.uuid4().hex[:16]
            slot = _trash_dir(owner) / token
            slot.mkdir(parents=True, exist_ok=False)
            is_dir = path.is_dir()
            taken = _prov_take(owner, str(path))
            partial: List[str] = []
            try:
                _retry_denied(lambda: _trash_move_mapped(root, rel, slot))
            except _PartialMove as exc:
                parent = rel.rsplit("/", 1)[0] + "/" if "/" in rel else ""
                partial = [parent + r for r in exc.remaining]
                _prov_put(owner, str(path), taken)
            except Exception as exc:
                _prov_put(owner, str(path), taken)
                shutil.rmtree(slot, ignore_errors=True)
                if isinstance(exc, OSError):
                    exc = _os_fail(exc, rel, root, fix=[rel.rsplit("/", 1)[0] if "/" in rel else ""])
                if isinstance(exc, WorkspaceError) and exc.status != 400:
                    raise WorkspaceError(f"{rel}: not moved to the Trash. {exc}", exc.status)
                raise WorkspaceError(f"{rel}: could not move it to the Trash.", 500)
            meta = {"root": root.path, "root_kind": root.kind, "project_id": root.project_id, "rel": rel, "kind": "folder" if is_dir else "file",
                    "deleted_at": (now or _now()).isoformat(timespec="seconds"), "prov": taken}
            if _hidden(path.name):
                meta["dot_name"] = True
            if partial:
                meta["partial"] = True
                meta["remaining"] = partial
            (slot / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
            try:
                trash.stamp(owner, TRASH_SOURCE, token, when=now)
            except Exception:
                logger.debug("workspace trash ledger stamp failed", exc_info=True)
            entry = {"path": rel, "id": token}
            if partial:
                entry.update(partial=True, remaining=partial)
            out.append(entry)
            undo.append({"op": "trash_restore", "source": TRASH_SOURCE, "id": token})
    return {"trashed": out, "undo": list(reversed(undo))}


def _slot(owner: Optional[str], token: str) -> Tuple[Path, Dict[str, Any]]:
    from src.data.trash import TrashError
    if not re.fullmatch(r"[0-9a-f]{16}", str(token or "")):
        raise TrashError("Item not found in the Trash.", 404)
    slot = _trash_dir(owner) / token
    try:
        meta = json.loads((slot / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise TrashError("Item not found in the Trash.", 404)
    if not os.path.lexists(str(slot / "item")):
        raise TrashError("Item not found in the Trash.", 404)
    return slot, meta


def trash_list(owner: Optional[str], limit: Optional[int] = None) -> List[Dict[str, Any]]:
    base = _trash_dir(owner)
    out = []
    if base.is_dir():
        for slot in base.iterdir():
            try:
                meta = json.loads((slot / "meta.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if meta.get("chat_session"):
                continue
            rel = str(meta.get("rel") or "")
            out.append({"id": slot.name, "title": rel.rsplit("/", 1)[-1] or "file",
                        "detail": f"Workspace {meta.get('kind') or 'file'} {C.WORKSPACE_MOUNT}/{rel}",
                        "deleted_at": meta.get("deleted_at")})
    out.sort(key=lambda i: i.get("deleted_at") or "", reverse=True)
    return out[:limit] if limit is not None else out


def trash_restore(owner: Optional[str], token: str) -> Dict[str, Any]:
    from src.data.trash import TrashError
    with _LOCK:
        slot, meta = _slot(owner, token)
        root = _restore_root(owner, meta)
        if root is None:
            raise TrashError("Its workspace folder is gone (or its project is archived).", 409)
        dot_name = bool(meta.get("dot_name"))

        def _put_back() -> str:
            _dest, want = resolve(root, meta.get("rel"), must_exist=False, dot_name=dot_name)
            try:
                return _restore_move(slot, root, want, dot_name=dot_name)
            except OSError as exc:
                mapped = _os_fail(exc, want, root, fix=[want.rsplit("/", 1)[0] if "/" in want else ""])
                if isinstance(mapped, _Denied):
                    raise mapped
                raise
        try:
            rel = _retry_denied(_put_back)
        except WorkspaceError as exc:
            raise TrashError(str(exc), exc.status)
        except OSError as exc:
            mapped = _os_fail(exc, str(meta.get("rel") or ""))
            raise TrashError("Could not put it back." if mapped.status == 400 else str(mapped),
                             500 if mapped.status == 400 else mapped.status)
        _prov_put(owner, os.path.join(root.path, rel), meta.get("prov") or {})
        shutil.rmtree(slot, ignore_errors=True)
    return {"path": rel, "workspace_path": root.display(rel), "root": root.path}


def _restore_root(owner: Optional[str], meta: Dict[str, Any]) -> Optional[Root]:
    if meta.get("root_kind") == "project":
        from src.projects import store as projects
        pid = str(meta.get("project_id") or "")
        try:
            info = projects.get(owner or None, pid, detail=False)
        except Exception:
            return None
        if info.get("status") != "active":
            return None
        real = os.path.realpath(str(projects.files_dir(pid, create=True)))
        return Root(real, "project", project_id=pid, prefix=_prefix_of(real)) if real == meta.get("root") else None
    vetted = _vet(meta.get("root"))
    return Root(vetted, "path", alias=vetted == default_root_path()) if vetted else None


def trash_purge(owner: Optional[str], token: str) -> None:
    slot, _meta = _slot(owner, token)
    shutil.rmtree(slot, ignore_errors=True)


def _slot_here(owner: Optional[str], root: Root, token: str) -> Tuple[Path, Dict[str, Any]]:
    """A Trash slot that came from this root (else 404)."""
    from src.data.trash import TrashError
    try:
        slot, meta = _slot(owner, token)
    except TrashError:
        raise WorkspaceError("Item not found in the Trash.", 404)
    if meta.get("chat_session") or os.path.realpath(str(meta.get("root") or "")) != root.path:
        raise WorkspaceError("Item not found in the Trash.", 404)
    return slot, meta


def trash_items(owner: Optional[str], root: Root) -> Dict[str, Any]:
    """in-window Trash: what was deleted from this root, newest first."""
    owner = data_owner(owner, root)
    base = _trash_dir(owner)
    out: List[Dict[str, Any]] = []
    if base.is_dir():
        for slot in base.iterdir():
            try:
                meta = json.loads((slot / "meta.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if meta.get("chat_session") or os.path.realpath(str(meta.get("root") or "")) != root.path:
                continue
            if not os.path.lexists(str(slot / "item")):
                continue
            rel = str(meta.get("rel") or "")
            size = None
            if meta.get("kind") != "folder":
                try:
                    size = os.lstat(str(slot / "item")).st_size
                except OSError:
                    size = None
            out.append({"id": slot.name, "name": rel.rsplit("/", 1)[-1] or "file", "path": rel,
                        "kind": "folder" if meta.get("kind") == "folder" else _kind(rel),
                        "size": size, "deleted_at": meta.get("deleted_at"),
                        "workspace_path": root.display(rel), "partial": bool(meta.get("partial"))})
    out.sort(key=lambda i: i.get("deleted_at") or "", reverse=True)
    return {"root": root.view(), "items": out[:C.WORKSPACE_LIST_MAX_ENTRIES],
            "truncated": len(out) > C.WORKSPACE_LIST_MAX_ENTRIES}


def trash_restore_here(owner: Optional[str], root: Root, tokens: Iterable[Any]) -> Dict[str, Any]:
    """Put these Trash items of this root back (shared Trash restore, so its ledger agrees)."""
    from src.data import trash
    owner = data_owner(owner, root)
    done, failed = [], []
    for token in list(tokens)[:C.WORKSPACE_LIST_MAX_ENTRIES]:
        token = str(token)
        _slot_here(owner, root, token)
        try:
            out = trash.restore(owner, TRASH_SOURCE, token)
            done.append({"id": token, "path": out.get("path"), "workspace_path": out.get("workspace_path")})
        except trash.TrashError as exc:
            failed.append({"id": token, "error": str(exc)})
    return {"restored": done, "failed": failed}


def trash_purge_here(owner: Optional[str], root: Root, tokens: Iterable[Any]) -> Dict[str, Any]:
    """Delete these Trash items of this root forever."""
    from src.data import trash
    owner = data_owner(owner, root)
    tokens = [str(t) for t in list(tokens)[:C.WORKSPACE_LIST_MAX_ENTRIES]]
    for token in tokens:
        _slot_here(owner, root, token)
    for token in tokens:
        trash.purge(owner, TRASH_SOURCE, token)
    return {"purged": len(tokens)}


def thumb_side(size: Any) -> int:
    """Requested size snapped up to one of WORKSPACE_THUMB_SIZES."""
    try:
        want = int(size)
    except (TypeError, ValueError):
        want = C.WORKSPACE_THUMB_SIZES[1]
    for side in C.WORKSPACE_THUMB_SIZES:
        if want <= side:
            return side
    return C.WORKSPACE_THUMB_SIZES[-1]


def _thumb_render(data: bytes, kind: str, side: int, out: str) -> str:
    """Thumbnail of image / PDF bytes to ``out``; returns its media type."""
    from src.gallery import image_worker
    if kind == "pdf":
        import io
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(data)
        try:
            if len(doc) < 1:
                raise WorkspaceError("No thumbnail for this file.", 415)
            page = doc[0]
            w, h = page.get_size()
            scale = max(0.05, min(4.0, side / max(w, h, 1)))
            img = page.render(scale=scale).to_pil().convert("RGB")
            buf = io.BytesIO()
            img.save(buf, "PNG")
            data = buf.getvalue()
        except WorkspaceError:
            raise
        except Exception:
            raise WorkspaceError("No thumbnail for this file.", 415)
        finally:
            doc.close()
    try:
        res = image_worker.thumbnail(data, out, size=side, quality=C.WORKSPACE_THUMB_QUALITY, still=False, keep_alpha=True)
    except image_worker.ImageFailed:
        raise WorkspaceError("No thumbnail for this file.", 415)
    return "image/webp" if res.get("format") == "WEBP" else "image/jpeg"


def thumb(root: Root, rel: Any, size: Any = None) -> Tuple[bytes, str]:
    """(thumbnail bytes, media type) of an image or a PDF's first page; cached under WORKSPACE_THUMB_DIR per
    file version and side (a new version drops the old ones). 415 for other kinds."""
    fh, fsize, path, rel = open_file(root, rel)
    try:
        kind = _kind(path.name)
        if kind not in ("image", "pdf") or path.suffix.lower() == ".svg":
            raise WorkspaceError("No thumbnail for this file.", 415)
        if fsize > C.WORKSPACE_THUMB_MAX_SOURCE_BYTES:
            raise WorkspaceError("Too large for a thumbnail.", 413)
        st = os.fstat(fh.fileno())
        side = thumb_side(size)
        key = hashlib.sha256(f"{root.path}\0{rel}".encode("utf-8", "surrogateescape")).hexdigest()
        folder = Path(C.WORKSPACE_THUMB_DIR) / key[:2]
        version = f"{key}-{st.st_mtime_ns}-{st.st_size}-"
        stem = f"{version}{side}"
        for ext, media in ((".jpg", "image/jpeg"), (".webp", "image/webp")):
            hit = folder / (stem + ext)
            try:
                return hit.read_bytes(), media
            except OSError:
                continue
        data = fh.read(C.WORKSPACE_THUMB_MAX_SOURCE_BYTES + 1)
    finally:
        fh.close()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.iterdir():
            if (old.name.startswith(key + "-") and not old.name.startswith(version)
                    and old.suffix in (".jpg", ".webp")):
                old.unlink(missing_ok=True)
        out_dir = None
    except OSError:
        import tempfile
        out_dir = tempfile.mkdtemp(prefix="outis-thumb-")
    target = os.path.join(out_dir or str(folder), f"{stem}.{uuid.uuid4().hex[:12]}.new")
    try:
        media = _thumb_render(data, kind, side, target)
        body = Path(target).read_bytes()
        if out_dir is None:
            try:
                os.replace(target, str(folder / (stem + (".webp" if media == "image/webp" else ".jpg"))))
            except OSError:
                pass
        return body, media
    finally:
        for left in (target, target + ".part"):
            try:
                os.unlink(left)
            except OSError:
                pass
        if out_dir:
            shutil.rmtree(out_dir, ignore_errors=True)


def _register_trash() -> None:
    from src.data import trash
    trash.register(trash.Source(TRASH_SOURCE, "Workspace files", trash_list, trash_restore, trash_purge))


_register_trash()


def undo(owner: Optional[str], root: Root, steps: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Apply route Undo steps in order."""
    from src.data import trash
    done, failed, renamed = 0, [], []
    for step in list(steps or [])[:C.WORKSPACE_UPLOAD_MAX_FILES]:
        if not isinstance(step, dict):
            continue
        op = step.get("op")
        try:
            if op == "move":
                with _LOCK:
                    _undo_move(owner, root, step.get("from"), step.get("to"), renamed)
            elif op == "trash_restore" and step.get("source") == TRASH_SOURCE:
                trash_restore(data_owner(owner, root), str(step.get("id") or ""))
            elif op == "trash_new":
                trash_paths(owner, root, [step.get("path")])
            elif op == "trash_item" and step.get("source") == "documents":
                trash.trash(data_owner(owner, root) or None, "documents", str(step.get("id") or ""))
            else:
                failed.append({"op": op, "reason": "unknown step"})
                continue
            done += 1
        except Exception as exc:
            failed.append({"op": op, "reason": str(exc)[:200]})
    return {"undone": done, "failed": failed, "renamed": renamed}


def _undo_move(owner: Optional[str], root: Root, src: Any, dst: Any, renamed: List[Dict[str, str]]) -> None:
    """Undo move to taken place gets free name; already back = done."""
    try:
        _rename(owner, root, src, dst)
        return
    except WorkspaceError as exc:
        if exc.status == 404:
            try:
                resolve(root, dst)
                return
            except WorkspaceError:
                raise exc
        if exc.status != 409:
            raise
    parents, name = _split(clean(dst))
    fd = _open_dir(root, parents)
    try:
        free = _free_name(fd, name)
    finally:
        os.close(fd)
    target = "/".join([*parents, free])
    _rename(owner, root, src, target)
    renamed.append({"from": clean(dst), "to": target})


def cleanup_days() -> int:
    """workspace_cleanup_days setting (0 = off)."""
    return setting_int("workspace_cleanup_days", 0, 3650)


def _chat_states(owner: Optional[str], sids: List[str]) -> Dict[str, str]:
    """session id -> active / archived / deleted / foreign (left alone)."""
    from core.database import Session, SessionLocal
    out = {sid: "deleted" for sid in sids}
    if not sids:
        return out
    with SessionLocal() as db:
        for row in db.query(Session).filter(Session.id.in_(sids)).all():
            if owner and row.owner != owner:
                out[row.id] = "foreign"
                continue
            out[row.id] = "deleted" if row.trashed_at is not None else ("archived" if row.archived else "active")
    return out


def _newest_mtime(path: str) -> float:
    try:
        newest = os.lstat(path).st_mtime
    except OSError:
        return 0.0
    if os.path.isdir(path) and not os.path.islink(path):
        for cur, dirs, files in os.walk(path, followlinks=False):
            for n in dirs + files:
                try:
                    newest = max(newest, os.lstat(os.path.join(cur, n)).st_mtime)
                except OSError:
                    continue
    return newest


def cleanup_preview(owner: Optional[str], root: Root, *, days: Optional[int] = None,
                    now: Optional[datetime] = None) -> Dict[str, Any]:
    """"Clean up now" preview. Live chat folders never trashed by age."""
    d = cleanup_days() if days is None else max(0, int(days))
    items: List[Dict[str, Any]] = []
    archived_base = _archived_base(C.CHATS_WORKSPACE_FOLDER)
    folders = _chat_folders(root)
    states = _chat_states(owner, [sid for _r, sid in folders])
    moving = set()
    foreign = {rel for rel, sid in folders if states.get(sid) == "foreign"}
    for rel, sid in folders:
        if rel.startswith(archived_base + "/"):
            continue
        state = states.get(sid, "deleted")
        if state not in ("active", "foreign"):
            items.append({"path": rel, "action": "archive", "reason": f"chat {state}"})
            moving.add(rel)
    if d > 0:
        cutoff = ((now or _now()) - timedelta(days=d)).timestamp()
        for base in (archived_base,):
            try:
                path, _ = resolve(root, base)
            except WorkspaceError:
                continue
            if not path.is_dir():
                continue
            with os.scandir(path) as it:
                names = sorted(e.name for e in it if not _hidden(e.name)
                               and not e.is_symlink())
            for name in names:
                rel = f"{base}/{name}"
                if rel == archived_base or rel in foreign:
                    continue
                if _newest_mtime(os.path.join(root.path, rel)) <= cutoff:
                    items = [i for i in items if i["path"] != rel]
                    items.append({"path": rel, "action": "trash", "reason": f"unchanged for {d}+ days"})
    return {"root": root.view(), "days": d, "items": items}


def cleanup_run(owner: Optional[str], root: Root, *, paths: Optional[Iterable[str]] = None,
                days: Optional[int] = None, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Apply preview (only paths when given). Returns done items + Undo steps."""
    plan = cleanup_preview(owner, root, days=days, now=now)
    wanted = None if paths is None else {str(p) for p in paths}
    done, undo_steps = [], []
    archived_base = _archived_base(C.CHATS_WORKSPACE_FOLDER)
    for item in plan["items"]:
        if wanted is not None and item["path"] not in wanted:
            continue
        try:
            if item["action"] == "trash":
                out = trash_paths(owner, root, [item["path"]], now=now)
                undo_steps = out["undo"] + undo_steps
                done.append({**item, "id": out["trashed"][0]["id"]})
            else:
                out = move(owner, root, [item["path"]], archived_base) if _ensure_folder(root, archived_base) else None
                if out and out["moved"]:
                    undo_steps = out["undo"] + undo_steps
                    done.append({**item, "to": out["moved"][0]["path"]})
        except Exception as exc:
            logger.info("workspace cleanup: %s skipped: %s", item["path"], exc)
    return {"done": done, "undo": undo_steps, "days": plan["days"]}


def _ensure_folder(root: Root, rel: str) -> bool:
    try:
        fd = _open_dir(root, rel.split("/"), create=True)
    except WorkspaceError:
        return False
    os.close(fd)
    return True


def auto_cleanup(owner: Optional[str], *, record: Optional[Dict[str, Any]] = None,
                 now: Optional[datetime] = None) -> int:
    """Daily cleanup on default workspace; Trash moves recorded for Undo."""
    if not trust_security.owner_is_admin_or_single_user(owner):
        return 0
    path = default_root_path()
    if not path:
        return 0
    out = cleanup_run(owner, Root(path, "default"), now=now)
    if record is not None:
        from src.data import housekeeping_runs
        for item in out["done"]:
            if item["action"] == "trash":
                record.setdefault("undo", []).append(
                    {"op": "trash_restore", "source": TRASH_SOURCE, "id": item["id"]})
                it = housekeeping_runs.item("trashed", item["path"], kind="workspace file")
                it["step"] = len(record["undo"]) - 1
            else:
                it = housekeeping_runs.item("moved", item["path"], after=item.get("to"), kind="workspace folder")
            record.setdefault("items", []).append(it)
    return len(out["done"])


def _expand_files(root: Root, rels: Iterable[Any]) -> List[Tuple[Path, str]]:
    out: List[Tuple[Path, str]] = []
    for raw in rels:
        path, rel = resolve(root, raw)
        if path.is_file():
            out.append((path, rel))
        else:
            for cur, dirs, files in os.walk(str(path), followlinks=False):
                dirs[:] = sorted(d for d in dirs if not _hidden(d)
                                 and not os.path.islink(os.path.join(cur, d)))
                for f in sorted(files):
                    if _hidden(f):
                        continue
                    sub = os.path.relpath(os.path.join(cur, f), root.path).replace(os.sep, "/")
                    try:
                        p, r = resolve(root, sub)
                    except WorkspaceError:
                        continue
                    if p.is_file():
                        out.append((p, r))
        if len(out) > C.WORKSPACE_ACTION_MAX_FILES:
            raise WorkspaceError(f"More than {C.WORKSPACE_ACTION_MAX_FILES} files; pick fewer.", 413)
    return list(dict.fromkeys(out))


_STRUCTURED = {".pdf", ".docx", ".doc", ".pptx", ".xlsx", ".xls", ".epub"}


def _file_text(path: Path, owner: Optional[str]) -> Optional[str]:
    ext = path.suffix.lower()
    if ext in _STRUCTURED:
        from src.documents.processor import extract_local_document
        text = extract_local_document(str(path), display_name=path.name, owner=owner or None)
        return text or None
    if _kind(path.name) != "text":
        return None
    with open(path, "rb") as fh:
        data = fh.read(C.WORKSPACE_LIBRARY_MAX_CHARS * 4 + 1)
    if b"\x00" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def _library_version_source(owner: Optional[str], path: str) -> str:
    """Library version source: outside, upload, else file."""
    from src.trust import upload_trust
    from src.documents.wiki import OUTSIDE_VERSION_SOURCE
    entry = provenance(owner, path) or {}
    if entry.get("outside") or upload_trust.ref_marked_outside(owner, os.path.realpath(path)):
        return OUTSIDE_VERSION_SOURCE
    if upload_trust._rows_for_path(path):
        return "upload"
    return "file"


def _source_trusted(version_source: str) -> bool:
    from src.trust import source_trust
    from src.documents.wiki import VERSION_TRUST_SOURCES
    return source_trust.is_trusted(VERSION_TRUST_SOURCES.get(version_source))


def add_to_library(owner: Optional[str], root: Root, rels: Iterable[Any], *,
                   session_id: Optional[str] = None) -> Dict[str, Any]:
    """Import files as Library documents. Outside files untrusted; data_owner's Library."""
    import uuid as _uuid
    from core.database import Document, DocumentVersion, SessionLocal
    files = _expand_files(root, rels)
    owner = data_owner(owner, root)
    created, skipped, undo_steps = [], [], []
    with SessionLocal() as db:
        for path, rel in files:
            try:
                text = _file_text(path, owner)
            except Exception as exc:
                skipped.append({"path": rel, "reason": f"could not read it ({type(exc).__name__})"})
                continue
            if not text or not text.strip():
                skipped.append({"path": rel, "reason": "no readable text"})
                continue
            if len(text) > C.WORKSPACE_LIBRARY_MAX_CHARS:
                skipped.append({"path": rel, "reason": "too large to import"})
                continue
            ext = path.suffix.lower()
            if ext in (".md", ".markdown", ".txt") or ext in _STRUCTURED:
                language = "markdown"
            else:
                from src.tools.impl.document_tools import _sniff_doc_language
                language = _sniff_doc_language(text)
            source = _library_version_source(owner, str(path))
            doc_id = str(_uuid.uuid4())
            db.add(Document(id=doc_id, session_id=None, title=path.name[:200], language=language,
                            current_content=text, version_count=1, is_active=True, owner=owner or None,
                            area="library"))
            db.add(DocumentVersion(id=str(_uuid.uuid4()), document_id=doc_id, version_number=1, content=text,
                                   summary=f"Imported from {root.display(rel)}", source=source))
            db.commit()
            created.append({"id": doc_id, "title": path.name[:200], "path": rel, "trusted": _source_trusted(source)})
            undo_steps.insert(0, {"op": "trash_item", "source": "documents", "id": doc_id})
    for doc in created:
        try:
            from src.automations.event_bus import fire_event
            fire_event("document_created", owner or None, data={"document_id": doc["id"], "title": doc["title"]})
        except Exception:
            logger.debug("document_created event dispatch failed", exc_info=True)
    return {"documents": created, "skipped": skipped, "undo": undo_steps}


async def file_into_library(owner: Optional[str], root: Root, rels: Iterable[Any], *,
                            session_id: Optional[str] = None) -> Dict[str, Any]:
    """Import files, then Organise run on exactly those docs."""
    import asyncio
    from src.organise import entry as organise_entry
    rels = list(rels)
    picked = await asyncio.to_thread(_expand_files, root, rels)
    if len(picked) > C.ORGANISE_SCOPE_PATHS:
        raise WorkspaceError(f"More than {C.ORGANISE_SCOPE_PATHS} files to file in one run; pick fewer.", 413)
    out = await asyncio.to_thread(add_to_library, owner, root, rels, session_id=session_id)
    owner = data_owner(owner, root)
    ids = [d["id"] for d in out["documents"]]
    if not ids:
        return {**out, "run": None}
    params: Dict[str, Any] = {"area": "documents", "paths": ids, "exact": True}
    if session_id:
        params["session_id"] = str(session_id)
    try:
        run = await organise_entry.start(owner, params)
    except organise_entry.EntryError as exc:
        return {**out, "run": None, "error": str(exc)}
    return {**out, "run": run}


def ask_agent(root: Root, rels: Iterable[Any]) -> Dict[str, Any]:
    """Chip payload handing selection to agent."""
    checked = [resolve(root, raw)[1] for raw in list(rels)[:C.WORKSPACE_ACTION_MAX_FILES + 1]]
    if not checked:
        raise _bad("Pick at least one file or folder.")
    if len(checked) > C.WORKSPACE_ACTION_MAX_FILES:
        raise WorkspaceError(f"More than {C.WORKSPACE_ACTION_MAX_FILES} items; pick fewer.", 413)
    n = len(checked)
    label = checked[0].rsplit("/", 1)[-1] if n == 1 else f"{n} workspace items"
    return {"chip": chip(root, checked, label), "session_id": root.session_id or None}


def _fp(path: str) -> str:
    try:
        st = os.stat(path, follow_symlinks=False)
    except OSError:
        return ""
    return f"{st.st_size}:{st.st_mtime_ns}"


def trust_items(owner: Optional[str]) -> List[Dict[str, Any]]:
    from src.trust import review as trust_review
    out = []
    for abs_path, entry in (_prov_read().get(owner_key(owner)) or {}).items():
        if not entry.get("outside") or not os.path.isfile(abs_path) or os.path.islink(abs_path):
            continue
        label = entry.get("label")
        out.append(trust_review._item(
            "workspace", entry.get("id") or _prov_id(abs_path),
            entry.get("display") or f"{C.WORKSPACE_MOUNT}/{entry.get('rel') or ''}",
            label or "upload from outside sources",
            f"Oversized {label} saved to a file." if label else "Uploaded to the workspace marked as from outside sources.",
            entry.get("at"), _fp(abs_path)))
    return out


def _trust_find(owner: Optional[str], item_id: str) -> Tuple[str, Dict[str, Any]]:
    from src.trust.review import TrustError
    for abs_path, entry in (_prov_read().get(owner_key(owner)) or {}).items():
        if entry.get("id") == item_id:
            return abs_path, entry
    raise TrustError(404, "No such workspace file")


def trust_detail(owner: Optional[str], item_id: str) -> Tuple[Dict[str, Any], str]:
    from src.trust import review as trust_review
    abs_path, entry = _trust_find(owner, item_id)
    text = ""
    try:
        text = _file_text(Path(abs_path), owner) or ""
    except Exception:
        text = ""
    label = entry.get("label")
    item = trust_review._item("workspace", item_id,
                              entry.get("display") or f"{C.WORKSPACE_MOUNT}/{entry.get('rel') or ''}",
                              label or ("upload from outside sources" if entry.get("outside") else "own upload"),
                              f"Oversized {label} saved to a file." if label else "Uploaded to the workspace.",
                              entry.get("at"), _fp(abs_path),
                              trusted=not entry.get("outside"))
    return item, text[:200_000]


def _set_outside(owner: Optional[str], item_id: str, outside: bool, *, fp: Optional[str] = None) -> Tuple[str, Dict[str, Any]]:
    from src.trust.review import TrustError
    with _LOCK:
        data = _prov_read()
        mine = data.get(owner_key(owner)) or {}
        for abs_path, entry in mine.items():
            if entry.get("id") != item_id:
                continue
            if fp is not None and fp != _fp(abs_path):
                raise TrustError(409, "The file changed since you looked. Look at it again first.")
            if not outside:
                sha = _hash_file(abs_path)
                if sha is None:
                    raise TrustError(409, "The file can't be checked (missing or too large).")
                entry["sha"], entry["size"] = sha, os.path.getsize(abs_path)
            entry["outside"] = bool(outside)
            _prov_write(data)
            return abs_path, entry
    raise TrustError(404, "No such workspace file")


def trust_mark(owner: Optional[str], item_id: str, fp: str) -> Dict[str, Any]:
    from src.trust import review as trust_review
    _abs, entry = _set_outside(owner, item_id, False, fp=fp)
    return trust_review._record_mark(owner, "workspace", item_id, f"{C.WORKSPACE_MOUNT}/{entry.get('rel') or ''}",
                                     fp, prev={"outside": True})


def trust_undo(owner: Optional[str], mark: Any) -> None:
    _set_outside(owner, str(mark.item_id), True)
