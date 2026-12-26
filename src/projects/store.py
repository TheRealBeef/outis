"""Projects, shared multi-chat workspaces.

Naive UTC; entry points take ``now``.
"""
from __future__ import annotations

import hashlib
import json
import logging
import mimetypes
import os
import re
import shutil
import stat
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, BinaryIO, Dict, Iterable, List, Optional, Tuple

from src import constants as C
from src.projects import events as _events
from src.projects import board as _board
from core.jsonutil import loads_or
from src.settings.read import setting_int

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_ID_RE = re.compile(r"^pj-[0-9a-f]{12}$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_UNSET = object()
_RECAP_RUNNING: set = set()

ACTIVE, ARCHIVED, TRASHED = "active", "archived", "trashed"

_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".tif", ".tiff", ".heic"}
_TEXT_EXT = {".md", ".markdown", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".html", ".htm",
             ".css", ".js", ".ts", ".py", ".sh", ".toml", ".ini", ".cfg", ".log", ".tex", ".rst", ".sql"}
_OFFICE_EXT = {".docx", ".doc", ".odt", ".xlsx", ".xls", ".ods", ".pptx", ".ppt", ".odp", ".rtf"}


class ProjectError(Exception):
    """``status`` = HTTP status routes answer with."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ── small helpers ─────────────────────────────────────────────────────────

def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _iso(dt: Optional[datetime]) -> Optional[str]:
    from core.database import utc_iso
    return utc_iso(dt, z=True, timespec="seconds")


def _owner(owner: Optional[str]) -> str:
    return str(owner or "").strip()


def _db():
    from core import database
    return database.SessionLocal()


def delete_days_setting() -> int:
    return setting_int("project_delete_days", 0, 3650)


def warn_days_setting() -> int:
    return setting_int("project_warn_days", 0, 365)


def recap_every_setting() -> int:
    return setting_int("project_recap_every", 0, 1000)


def settings() -> Dict[str, int]:
    return {"delete_days": delete_days_setting(), "warn_days": warn_days_setting(), "recap_every": recap_every_setting()}


def _days_arg(value: Any, label: str) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        days = int(value)
    except (TypeError, ValueError):
        raise ProjectError(f"{label} must be a whole number of days.")
    if days < 0 or days > 3650:
        raise ProjectError(f"{label} must be between 0 and 3650 days.")
    return days


def _clean_name(name: Any) -> str:
    text = " ".join(str(name or "").split())
    if not text:
        raise ProjectError("A project needs a name.")
    if _CTRL_RE.search(text):
        raise ProjectError("The project name has control characters.")
    return text[:C.PROJECT_NAME_MAX]


# ── paths ─────────────────────────────────────────────────────────────────

def valid_id(pid: Any) -> bool:
    return bool(_ID_RE.match(str(pid or "")))


def project_root(pid: str) -> Path:
    if not valid_id(pid):
        raise ProjectError("Unknown project.", 404)
    return Path(C.PROJECTS_DIR) / pid


def workspace_root() -> Optional[str]:
    """Default workspace holding ``Projects/``, or None if unusable."""
    try:
        from src.tools.execution import vet_workspace
        return vet_workspace(os.path.realpath(str(workspace_base().parent)))
    except Exception:
        return None


def workspace_base() -> Path:
    """Workspace folder holding every project's files (``PROJECTS_WORKSPACE_DIR``)."""
    return Path(C.PROJECTS_WORKSPACE_DIR)


def _dir_flags() -> int:
    return (os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0))


def _refuse_link(path: Path) -> None:
    try:
        if stat.S_ISLNK(os.lstat(path).st_mode):
            raise ProjectError("Bad file path.")
    except FileNotFoundError:
        pass
    except OSError:
        raise ProjectError("Bad file path.")


def _make_shared_dir(path: Path) -> None:
    """mkdir like Workspace window: group rwx + setgid so agent shell can use it."""
    from src.workspace import files as wf
    fd = os.open(str(path.parent), _dir_flags())
    try:
        try:
            wf._mkdir(path.name, fd)
        except FileExistsError:
            pass
    finally:
        os.close(fd)


def files_dir(pid: str, *, create: bool = False) -> Path:
    """Project files folder ``PROJECTS_WORKSPACE_DIR/<id>``; neither it nor ``Projects`` may be a link."""
    project_root(pid)
    base = workspace_base()
    path = base / pid
    if create:
        try:
            if not base.is_dir():
                base.parent.mkdir(parents=True, exist_ok=True)
                _refuse_link(base)
                _make_shared_dir(base)
            _refuse_link(base)
            _refuse_link(path)
            _make_shared_dir(path)
        except ProjectError:
            raise
        except OSError:
            raise ProjectError("The project folder can't be made in the workspace.", 500)
    _refuse_link(base)
    _refuse_link(path)
    return path


def _history_dir(pid: str) -> Path:
    return project_root(pid) / "history"


def _trash_dir(pid: str) -> Path:
    return project_root(pid) / "trash"


def _trashed_files_dir(pid: str) -> Path:
    """Trashed files folder, in app state out of agent reach."""
    return project_root(pid) / "trashed-files"


def _remove_dirs(pid: str) -> None:
    """Purge app-state folder and workspace files folder. Never raises."""
    shutil.rmtree(project_root(pid), ignore_errors=True)
    path = workspace_base() / pid
    try:
        if path.is_symlink():
            path.unlink()
        elif path.is_dir() and not workspace_base().is_symlink():
            shutil.rmtree(path, ignore_errors=True)
    except OSError as exc:
        logger.warning("Project %s: files folder not removed: %s", pid, exc)


def _stash_files(pid: str) -> None:
    """Move trashed project's files out of workspace into app state. Never raises."""
    try:
        src = files_dir(pid)
        if not src.is_dir():
            return
        dest = _trashed_files_dir(pid)
        if os.path.lexists(dest):
            logger.warning("Project %s: %s exists; files folder left in the workspace.", pid, dest)
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        dfd = os.open(str(dest.parent), _dir_flags())
        try:
            _move_between(src.parent, src.name, dfd, dest.name)
        finally:
            os.close(dfd)
    except (OSError, ProjectError) as exc:
        logger.warning("Project %s: files folder not moved to the Trash: %s", pid, exc)


def _unstash_files(pid: str) -> None:
    """Trash restore: stashed files back to workspace, shared mode. Never raises."""
    try:
        slot = _trashed_files_dir(pid)
        if not slot.is_dir() or slot.is_symlink():
            return
        base = workspace_base()
        if not base.is_dir():
            base.parent.mkdir(parents=True, exist_ok=True)
            _make_shared_dir(base)
        _refuse_link(base)
        if os.path.lexists(base / pid):
            logger.warning("Project %s: %s exists; the trashed files stay in %s.", pid, base / pid, slot)
            return
        dfd = os.open(str(base), _dir_flags())
        try:
            _move_between(slot.parent, slot.name, dfd, pid)
        finally:
            os.close(dfd)
    except (OSError, ProjectError) as exc:
        logger.warning("Project %s: files folder not brought back from the Trash: %s", pid, exc)


def clean_rel(rel: Any) -> str:
    """Clean project path: relative, ``/``, no ``..``/``.``, no hidden parts, no control chars."""
    from core.path_policy import RelPathRules, clean_rel_path
    return clean_rel_path(rel, RelPathRules(absolute="strip", spaces="keep", max_len=400, error=ProjectError,
                                            message="Bad file path.", empty_message="Bad file path."))


def resolve_file(pid: str, rel: Any, *, must_exist: bool = True) -> Tuple[Path, str]:
    """(abs path, clean rel path) inside files folder; symlinks and escapes refused."""
    from core.path_policy import _is_sensitive_path
    from core.path_confinement import confine
    rel = clean_rel(rel)
    base = files_dir(pid, create=True)
    # refuse link anywhere on path: alias can't bypass main-doc guards
    cur = base
    for part in rel.split("/"):
        cur = cur / part
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            break
        except OSError:
            raise ProjectError("Bad file path.")
        if stat.S_ISLNK(st.st_mode):
            raise ProjectError("Bad file path.")
    try:
        resolved = confine(str(base), str(base / rel), allow_root=False)
    except (ValueError, OSError):
        raise ProjectError("Bad file path.")
    path = Path(resolved)
    if _is_sensitive_path(resolved):
        raise ProjectError("That file name is not allowed here.")
    if must_exist and not path.is_file():
        raise ProjectError("File not found.", 404)
    if path.exists() and not (path.is_file() or path.is_dir()):
        raise ProjectError("Bad file path.")
    try:
        rel = path.relative_to(Path(os.path.realpath(str(base)))).as_posix()
    except ValueError:
        raise ProjectError("Bad file path.")
    return path, rel


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    for n in range(2, 10000):
        cand = path.with_name(f"{stem} ({n}){suffix}")
        if not cand.exists():
            return cand
    raise ProjectError("Too many files with that name.", 409)


def file_kind(name: str) -> str:
    ext = os.path.splitext(name)[1].lower()
    if ext in _IMAGE_EXT:
        return "image"
    if ext == ".pdf":
        return "pdf"
    if ext in _OFFICE_EXT:
        return "office"
    if ext in _TEXT_EXT:
        return "text"
    return "other"


def _scan(base: str, prefix: str = ""):
    """(rel, abs path, DirEntry) of visible regular files: files of a folder first, then its subfolders, sorted."""
    try:
        with os.scandir(base) as it:
            entries = list(it)
    except OSError:
        return
    files, dirs = [], []
    for e in entries:
        if e.name.startswith("."):
            continue
        try:
            if e.is_dir(follow_symlinks=False):
                dirs.append(e)
            elif not e.is_symlink() and e.is_file(follow_symlinks=False):
                files.append(e)
        except OSError:
            continue
    for e in sorted(files, key=lambda e: e.name):
        yield prefix + e.name, e.path, e
    for d in sorted(dirs, key=lambda e: e.name):
        yield from _scan(d.path, prefix + d.name + "/")


def _walk(base: Path) -> Iterable[Tuple[str, Path]]:
    """(rel path, path) of every visible regular file under ``base``."""
    if not base.is_dir():
        return
    for rel, path, _e in _scan(str(base)):
        yield rel, Path(path)


def list_files(pid: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    base = files_dir(pid)
    if not base.is_dir():
        return out
    for rel, _path, entry in _scan(str(base)):
        try:
            st = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        out.append({"path": rel, "name": entry.name, "size": st.st_size,
                    "modified": _iso(datetime.fromtimestamp(st.st_mtime, timezone.utc)),
                    "kind": file_kind(entry.name), "main": rel == C.PROJECT_MAIN_DOC_NAME})
        if len(out) >= C.PROJECT_MAX_FILES:
            break
    out.sort(key=lambda f: (not f["main"], f["path"].casefold()))
    return out


def _file_stats(pid: str) -> Tuple[Optional[datetime], int]:
    """(newest change, file count). Future mtimes clamped so project can't stay open forever."""
    newest = 0.0
    n = 0
    cap = time.time()
    try:
        base = files_dir(pid)
    except ProjectError:
        return None, 0
    if not base.is_dir():
        return None, 0
    for _rel, _path, entry in _scan(str(base)):
        try:
            newest = max(newest, min(entry.stat(follow_symlinks=False).st_mtime, cap))
        except OSError:
            pass
        n += 1
    when = datetime.fromtimestamp(newest, timezone.utc).replace(tzinfo=None) if newest else None
    return when, n


def _newest_mtime(pid: str) -> Optional[datetime]:
    return _file_stats(pid)[0]


# ── rows ──────────────────────────────────────────────────────────────────

def _query(db, owner: str):
    from core.database import Project
    q = db.query(Project)
    return q.filter(Project.owner == owner) if owner else q


def _row(db, owner: str, pid: str, *, statuses: Optional[Iterable[str]] = None):
    from core.database import Project
    if not valid_id(pid):
        raise ProjectError("Unknown project.", 404)
    row = _query(db, _owner(owner)).filter(Project.id == pid).first()
    if row is None or (statuses is not None and row.status not in tuple(statuses)):
        raise ProjectError("Unknown project.", 404)
    return row


def _writable(row) -> None:
    if row.status == ARCHIVED:
        raise ProjectError("This project is archived (read-only). Restore it first.", 409)
    if row.status != ACTIVE:
        raise ProjectError("This project is in the Trash.", 409)


def _chat_rows(db, pid: str):
    from core.database import ProjectChat, Session as DbSession
    return (db.query(DbSession).join(ProjectChat, ProjectChat.session_id == DbSession.id)
            .filter(ProjectChat.project_id == pid).order_by(DbSession.created_at).all())


def _chat_rows_of(db, pids: List[str]) -> Dict[str, list]:
    """:func:`_chat_rows` of many projects, one query."""
    from core.database import ProjectChat, Session as DbSession
    out: Dict[str, list] = {pid: [] for pid in pids}
    from core.database import in_chunks
    for part in in_chunks(pids):
        for pid, s in (db.query(ProjectChat.project_id, DbSession)
                       .join(DbSession, ProjectChat.session_id == DbSession.id)
                       .filter(ProjectChat.project_id.in_(part))
                       .order_by(DbSession.created_at).all()):
            out[pid].append(s)
    return out


def _chat_dict(s) -> Dict[str, Any]:
    return {"id": s.id, "name": s.name or "Untitled chat", "last_message_at": _iso(s.last_message_at),
            "message_count": int(s.message_count or 0), "archived": bool(s.archived),
            "trashed": s.trashed_at is not None}


def _delete_days(row) -> int:
    """Days an archived project waits before it moves to the Trash (row override, else the setting; 0 = never)."""
    return int(row.delete_days) if row.delete_days is not None else delete_days_setting()


def effective_activity(db, row, *, chats=None, newest=_UNSET, wiki_newest=_UNSET) -> datetime:
    """Newest of stored activity (Log entries touch it), member chats' last message, newest file change, newest
    page change in the project's wiki folder. Chats are optional: a project without any stays alive by these."""
    times = [_naive(row.last_activity) or _naive(row.created_at) or _now()]
    spot = getattr(row, "wiki_folder", None)
    if spot:
        try:
            from src.projects import spot as project_spot
            times.append(project_spot.newest_edit(row.owner or None, spot) if wiki_newest is _UNSET
                         else wiki_newest)
        except Exception:
            logger.debug("project wiki activity not read", exc_info=True)
    for s in (chats if chats is not None else _chat_rows(db, row.id)):
        if s.last_message_at:
            times.append(_naive(s.last_message_at))
    if newest is _UNSET:
        newest = _newest_mtime(row.id)
    if newest:
        times.append(newest)
    return max(t for t in times if t)


def _schedule(row, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Archived projects only: when it moves to the Trash, and whether that is inside the warning window."""
    now = now or _now()
    out: Dict[str, Any] = {"delete_on": None, "expiring": False}
    if row.status == ARCHIVED:
        days = _delete_days(row)
        if days > 0 and row.archived_at:
            delete_on = _naive(row.archived_at) + timedelta(days=days)
            out["delete_on"] = delete_on
            out["expiring"] = now >= delete_on - timedelta(days=warn_days_setting())
    return out


def to_dict(db, row, now: Optional[datetime] = None, *, chats=None, wiki_newest=_UNSET) -> Dict[str, Any]:
    chats = _chat_rows(db, row.id) if chats is None else chats
    newest, n_files = _file_stats(row.id)
    activity = effective_activity(db, row, chats=chats, newest=newest, wiki_newest=wiki_newest)
    sched = _schedule(row, now)
    return {
        "id": row.id, "name": row.name, "owner": row.owner or "", "status": row.status,
        "created_at": _iso(row.created_at), "last_activity": _iso(activity),
        "archived_at": _iso(row.archived_at), "trashed_at": _iso(row.trashed_at),
        "delete_days": _delete_days(row), "delete_days_override": row.delete_days,
        "delete_on": _iso(sched["delete_on"]),
        "expiring": sched["expiring"], "chat_ids": [s.id for s in chats],
        "file_count": min(n_files, C.PROJECT_MAX_FILES), "kind": row.kind or "",
        "slice": _slice(row),
        "code_summary": _code_summary(row),
        "sections": _sections_on(row),
        "place": _section_place(row),
        **_marks(row),
        "nav": _nav(row),
        "stage": stage_of(row), "board_status": ARCHIVED if row.status == ARCHIVED else stage_of(row),
        "spot": row.wiki_folder or "", "category": (row.wiki_folder or "").rpartition("/")[0],
    }


def stage_of(row) -> str:
    stage = getattr(row, "stage", None) or C.PROJECT_STAGES[0]
    return stage if stage in C.PROJECT_STAGES else C.PROJECT_STAGES[0]


def stored_spot(owner: Optional[str], pid: str) -> str:
    """Last known wiki spot of the project ('' = none)."""
    from core.database import Project
    db = _db()
    try:
        row = db.get(Project, pid)
        return (row.wiki_folder or "") if row is not None and (row.owner or "") == _owner(owner) else ""
    finally:
        db.close()


def remember_spot(owner: Optional[str], pid: str, spot: str) -> None:
    from core.database import Project
    db = _db()
    try:
        row = db.get(Project, pid)
        if row is not None and (row.owner or "") == _owner(owner) and row.wiki_folder != spot:
            row.wiki_folder = spot or None
            db.commit()
    finally:
        db.close()


def _marks(row) -> Dict[str, Any]:
    from src.projects import marks, sections
    return {**marks.of_row(row), "target": sections.dates_of(row).get("target") or ""}


def _nav(row) -> Dict[str, Any]:
    from src.projects import nav
    return nav.of_row(row)


def _code_summary(row) -> Optional[Dict[str, Any]]:
    raw = getattr(row, "code", None)
    if not raw:
        return None
    try:
        from src.projects import code as project_code
        return project_code.summary_of(project_code._load(raw), row.owner or None, with_counts=False)
    except Exception:
        logger.debug("project code summary not read", exc_info=True)
        return None


def _sections_on(row) -> List[str]:
    try:
        from src.projects import sections as project_sections
        return project_sections.on_of(row)
    except Exception:
        logger.debug("project sections not read", exc_info=True)
        return []


def _section_place(row) -> Optional[Dict[str, Any]]:
    try:
        from src.projects import sections as project_sections
        return project_sections.place_of(row)
    except Exception:
        logger.debug("project place not read", exc_info=True)
        return None


def _slice(row) -> Optional[Dict[str, Any]]:
    try:
        value = json.loads(getattr(row, "slice", None) or "null")
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def touch(pid: str, when: Optional[datetime] = None) -> None:
    from core.database import Project
    db = _db()
    try:
        row = db.get(Project, pid)
        if row is not None:
            row.last_activity = _naive(when) or _now()
            db.commit()
    finally:
        db.close()


# ── projects ──────────────────────────────────────────────────────────────

@_events.pings("project")
def create(owner: Optional[str], name: Any, *, goals: str = "",
           delete_days: Any = None, now: Optional[datetime] = None, kind: Optional[str] = None,
           slice: Optional[Dict[str, Any]] = None, category: Optional[str] = None,
           folder: Optional[str] = None) -> Dict[str, Any]:
    """New project; its wiki spot is made under ``category`` (default ``PROJECT_DEFAULT_CATEGORY``), or the
    existing wiki ``folder`` becomes it."""
    from core.database import Project
    name = _clean_name(name)
    if category:  # Refused before anything is made
        from src.projects import spot as project_spot
        try:
            category = project_spot._clean_category(category)
        except project_spot.SpotError as exc:
            raise ProjectError(str(exc))
    d_days = _days_arg(delete_days, "Delete after")
    now = _naive(now) or _now()
    pid = "pj-" + uuid.uuid4().hex[:12]
    files_dir(pid, create=True)
    _write_main_text(pid, render_main(name), source="create")
    db = _db()
    try:
        row = Project(id=pid, owner=_owner(owner), name=name, status=ACTIVE, created_at=now,
                      last_activity=now, delete_days=d_days, kind=kind or None,
                      slice=json.dumps(slice) if slice else None)
        db.add(row)
        db.commit()
        out = to_dict(db, row, now)
    except Exception:
        db.rollback()
        _remove_dirs(pid)
        raise
    finally:
        db.close()
    from src.vault import library
    from src.projects import spot as project_spot
    try:
        if folder:
            project_spot.attach(owner, pid, folder)
        else:
            project_spot.ensure_spot(owner, pid, name, category)
    except project_spot.SpotError as exc:
        logger.warning("Project %s wiki folder not made: %s", pid, exc)
    if str(goals or "").strip():
        try:
            library.set_project_state(owner, pid, name, goals=str(goals).strip(), reason="project")
        except Exception as exc:
            logger.warning("Project %s goals not written to its page: %s", pid, exc)
    db = _db()
    try:
        out = to_dict(db, db.get(Project, pid), now)
    finally:
        db.close()
    return out


def _follow_spots(db, rows) -> None:
    """Stored wiki folders follow the pages (a folder moved in the wiki, an undone move)."""
    from src.vault import library
    changed = False
    for owner in {r.owner or "" for r in rows}:
        pages = library.project_pages(owner)
        for r in rows:
            page = pages.get(r.id, "") if (r.owner or "") == owner else ""
            if "/" in page and r.wiki_folder != page.rsplit("/", 1)[0]:
                r.wiki_folder, changed = page.rsplit("/", 1)[0], True
    if changed:
        db.commit()


def list_projects(owner: Optional[str], status: str = ACTIVE, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    from core.database import Project
    db = _db()
    try:
        q = _query(db, _owner(owner))
        if status == "all":
            q = q.filter(Project.status != TRASHED)
        elif status in (ACTIVE, ARCHIVED):
            q = q.filter(Project.status == status)
        else:
            raise ProjectError("status is active, archived or all.")
        rows = q.order_by(Project.created_at.desc()).all()
        chats = _chat_rows_of(db, [r.id for r in rows])
        _follow_spots(db, rows)
        from src.projects import spot as project_spot
        wiki = {o: project_spot.newest_edits(o or None, [r.wiki_folder for r in rows if (r.owner or "") == o])
                for o in {r.owner or "" for r in rows if r.wiki_folder}}
        out = [to_dict(db, r, now, chats=chats[r.id], wiki_newest=wiki.get(r.owner or "", {}).get(r.wiki_folder))
               for r in rows]
        out.sort(key=lambda p: p["last_activity"] or "", reverse=True)
        return out
    finally:
        db.close()


def get(owner: Optional[str], pid: str, *, detail: bool = True) -> Dict[str, Any]:
    db = _db()
    try:
        row = _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
        out = to_dict(db, row)
        if detail:
            out["chats"] = [_chat_dict(s) for s in _chat_rows(db, pid)]
            out["files"] = list_files(pid)
            out["main"] = read_main(pid)
            out["state"] = _state(owner, pid, row.name)
            out["videos"] = _video_count(pid)
            out["storyboards"] = _storyboard_count(pid)
        return out
    finally:
        db.close()


def _video_count(pid: str) -> int:
    """Video edit lists in the project folder (``videos/*.json``)."""
    try:
        d = files_dir(pid) / C.VIDEO_SCOPE_FOLDER
        return sum(1 for p in d.glob("*.json") if not p.name.startswith(".")) if d.is_dir() else 0
    except Exception:
        return 0


def _storyboard_count(pid: str) -> int:
    """Storyboards in the project folder."""
    try:
        from src.storyboard.store import count
        return count(files_dir(pid))
    except Exception:
        return 0


def is_worker_chat(session_id: Any) -> bool:
    """The chat is a lead's worker (LeadWorker)."""
    from core.database import LeadWorker
    if not session_id:
        return False
    db = _db()
    try:
        return db.query(LeadWorker.id).filter(LeadWorker.session_id == str(session_id)).first() is not None
    finally:
        db.close()


def named(owner: Optional[str], name: Any) -> List[Dict[str, Any]]:
    """Live (active / archived) projects of this name, case and spacing ignored."""
    from core.database import Project
    want = " ".join(str(name or "").split()).casefold()
    db = _db()
    try:
        return [{"id": r.id, "name": r.name, "status": r.status}
                for r in _query(db, _owner(owner)).filter(Project.status != TRASHED).all()
                if " ".join((r.name or "").split()).casefold() == want]
    finally:
        db.close()


def resolve(owner: Optional[str], ref: Any) -> str:
    """Project id from an id or a unique name."""
    ref = str(ref or "").strip()
    if valid_id(ref):
        return ref
    hits = named(owner, ref)
    if len(hits) == 1:
        return hits[0]["id"]
    if hits:
        raise ProjectError(f"several projects are named {ref!r}: " + ", ".join(h["id"] for h in hits) + ". Pass the id.")
    raise ProjectError(f"no project {ref!r} (see action=list).", 404)


def exists(owner: Optional[str], pid: str) -> bool:
    """Row present in any status (the Trash included)."""
    db = _db()
    try:
        _row(db, owner, pid)
        return True
    except ProjectError:
        return False
    finally:
        db.close()


@_events.pings("project")
def update(owner: Optional[str], pid: str, *, name: Any = _UNSET, delete_days: Any = _UNSET, stage: Any = _UNSET, category: Any = _UNSET, folder: Any = None,
           marks: Optional[Dict[str, Any]] = None, target: Any = _UNSET) -> Dict[str, Any]:
    """Name / limits / stage (active, paused, done) / ``marks`` ({progress | waiting | priority | picture: checked
    value}, None clears that one; ``progress`` adds a mark, or ``{drop, add}``, None takes the newest back) / ``target`` date (Place and time's, "" clears); ``category`` moves the wiki folder,
    ``folder`` = an existing wiki folder the project joins (result ``moved``: ``{spot, job, joined?}`` for Undo)."""
    if stage is not _UNSET and stage is not None and stage not in C.PROJECT_STAGES:
        raise ProjectError(f"stage: one of {', '.join(C.PROJECT_STAGES)}.")
    name = name if name is _UNSET else _clean_name(name)
    delete_days = delete_days if delete_days is _UNSET else _days_arg(delete_days, "Delete after")
    if target is not _UNSET:
        from src.projects import sections as project_sections
        try:
            target = project_sections._day(target, "Target date")
        except project_sections.SectionError as exc:
            raise ProjectError(str(exc), exc.status)
    moved = None
    if folder or category is not _UNSET and category is not None:
        from src.projects import spot as project_spot
        db = _db()
        try:
            _writable(_row(db, owner, pid, statuses=(ACTIVE, ARCHIVED)))
        finally:
            db.close()
        try:
            moved = project_spot.attach(owner, pid, folder) if folder else project_spot.set_category(owner, pid, category)
        except project_spot.SpotError as exc:
            raise ProjectError(str(exc), exc.status)
    if target is not _UNSET:
        try:
            project_sections.set_target(owner, pid, target)
        except project_sections.SectionError as exc:
            raise ProjectError(str(exc), exc.status)
    with _LOCK:
        db = _db()
        try:
            row = _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
            old_name = row.name
            if stage is not _UNSET and stage is not None:
                row.stage = None if stage == C.PROJECT_STAGES[0] else stage
            if marks:
                _writable(row)
                from src.projects.marks import merged
                row.marks = merged(row.marks, marks)
            if name is not _UNSET:
                _writable(row)
                row.name = name
            if delete_days is not _UNSET:
                row.delete_days = delete_days
            db.commit()
            out = to_dict(db, row)
        finally:
            db.close()
    if out.get("name") != old_name:
        from src.vault import library
        library.rename_project_page(owner, pid, old_name, out["name"])
        db = _db()
        try:
            out = to_dict(db, _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED)))
        finally:
            db.close()
    if moved is not None:
        out["moved"] = moved
        out["spot"] = moved.get("spot") or out.get("spot")
        out["category"] = str(out.get("spot") or "").rpartition("/")[0]
    return out


def _session_manager():
    try:
        from core.models import get_session_manager_instance
        return get_session_manager_instance()
    except Exception:
        return None


def _set_chats_archived(db, sids: Iterable[str], archived: bool,
                        now: Optional[datetime] = None) -> Dict[str, Optional[datetime]]:
    """Set the chats' archive flag and ``archived_at``; returns {sid: archived_at before}."""
    from core.database import Session as DbSession
    sids = list(sids)
    if not sids:
        return {}
    before = {}
    for s in db.query(DbSession).filter(DbSession.id.in_(sids)).all():
        before[s.id] = s.archived_at
        s.archived = archived
        s.archived_at = (now or _now()) if archived else None
    sm = _session_manager()
    for sid in sids:
        mem = getattr(sm, "sessions", {}).get(sid) if sm is not None else None
        if mem is not None:
            mem.archived = archived
    return before


def _archive_row(db, row, now: datetime) -> List[str]:
    """Archive the project and its live chats; returns the chats it archived."""
    chats = [s for s in _chat_rows(db, row.id) if not s.archived and s.trashed_at is None]
    state = loads_or(row.state, {})
    state["archived_chats"] = sorted(set(state.get("archived_chats") or []) | {s.id for s in chats})
    row.state = json.dumps(state)
    _set_chats_archived(db, [s.id for s in chats], True, now)
    row.status = ARCHIVED
    row.archived_at = now
    return [s.id for s in chats]


def _park_chats(owner: Optional[str], sids: Iterable[str], *, stop_goal: bool = False) -> None:
    """Member chats of an archived / trashed project: their work is held (src/data/lifecycle.py)."""
    from src import constants as C
    from src.data import lifecycle
    for sid in sids:
        lifecycle.park(sid, owner, why=C.PROJECT_ARCHIVED_REASON, stop_goal=stop_goal)


@_events.pings("project", chats=True)
def archive(owner: Optional[str], pid: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    """The files are sorted and kept first (``_keep_files``, archiving: copies; rebuildable folders removed), then
    the project is archived. A failure leaves it active (ProjectError 409, Needs you)."""
    now = _naive(now) or _now()
    lock = _sort_lock(pid)
    if not lock.acquire(blocking=False):
        raise ProjectError("This project's files are being sorted already.", 409)
    try:
        db = _db()
        try:
            row = _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
            if row.status == ACTIVE:
                try:
                    _keep_files(db, row, when=now, archiving=True)
                except _SortFailed as exc:
                    _sort_failed(owner, pid, row.name, exc.why, archiving=True)
                    raise ProjectError(f'"{row.name}" was not archived: {exc.why}. It stays active (see Needs you).',
                                       409)
                _state_update(pid, {}, drop=("archive_failed",))
                db.expire_all()
                row = _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
            archived = row.status == ACTIVE
            took, row_owner = [], row.owner
            if archived:
                took = _archive_row(db, row, now)
                db.commit()
            out = to_dict(db, row, now)
        finally:
            db.close()
    finally:
        lock.release()
    if archived:
        _stop_lead(owner, pid)
        _park_chats(row_owner or owner, took)
    return out


def _stop_lead(owner: Optional[str], pid: str) -> None:
    """An archived project's active lead runs pause (Resume after Restore)."""
    try:
        from src.agent import lead
        for rid in lead.active_run_ids(owner, pid):
            lead.pause_run(rid, "user", lead.ARCHIVED_REASON, by="user")
    except Exception:
        logger.warning("lead run of archived project %s not paused", pid, exc_info=True)


@_events.pings("project", chats=True)
def restore(owner: Optional[str], pid: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Archived -> active; counts as activity, archived chats return."""
    now = _naive(now) or _now()
    db = _db()
    try:
        row = _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
        if row.status == ARCHIVED:
            state = loads_or(row.state, {})
            mine = set(state.pop("archived_chats", None) or [])
            members = {s.id for s in _chat_rows(db, row.id) if s.trashed_at is None}
            since = _set_chats_archived(db, mine & members, False)
            row.state = json.dumps(state)
            row.status = ACTIVE
            row.archived_at = None
            row.last_activity = now
            db.commit()
            from src.data import lifecycle
            from src.workspace import files as workspace_files
            for sid in sorted(mine & members):
                workspace_files.restore_chat_folder(owner, sid)
                lifecycle.unpark(sid, row.owner or owner, since=since.get(sid))
            restored = True
        else:
            restored = False
        out = to_dict(db, row, now)
        row_owner = row.owner
    finally:
        db.close()
    if restored:
        _resume_lead(row_owner or owner, pid)
    return out


def _resume_lead(owner: Optional[str], pid: str) -> None:
    """The lead run the archive paused resumes (its hours clock skipped the pause)."""
    try:
        from core.database import LeadRun
        from src.agent import lead
        db = _db()
        try:
            held = [r[0] for r in db.query(LeadRun.id).filter(
                LeadRun.project_id == pid, LeadRun.status == "active", LeadRun.paused_at.isnot(None),
                LeadRun.pause_reason == lead.PAUSE_USER, LeadRun.pause_detail == lead.ARCHIVED_REASON).all()]
        finally:
            db.close()
        for rid in held:
            lead.resume(owner, rid, by="restore")
    except Exception:
        logger.warning("lead run of restored project %s not resumed", pid, exc_info=True)


def project_of_session(session_id: Optional[str], owner: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """``{"id", "name", "status", "owner", "kind"}`` of chat's project, or None."""
    from core.database import Project, ProjectChat
    if not session_id:
        return None
    db = _db()
    try:
        hit = (db.query(Project).join(ProjectChat, ProjectChat.project_id == Project.id)
               .filter(ProjectChat.session_id == str(session_id)).first())
        if hit is None:
            return None
        if _owner(owner) and (hit.owner or "") != _owner(owner):
            return None
        return {"id": hit.id, "name": hit.name, "status": hit.status, "owner": hit.owner or "",
                "kind": getattr(hit, "kind", None) or ""}
    except Exception as exc:  # missing table (old test DB) never breaks turn
        logger.debug("project lookup failed: %s", exc)
        return None
    finally:
        db.close()


def chats(owner: Optional[str], pid: str) -> List[Dict[str, Any]]:
    db = _db()
    try:
        _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
        return [_chat_dict(s) for s in _chat_rows(db, pid)]
    finally:
        db.close()


@_events.pings("chats", chats=True)
def add_chat(owner: Optional[str], pid: str, session_id: str, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Move chat into project, out of any other."""
    from core.database import ProjectChat, Session as DbSession
    owner = _owner(owner)
    db = _db()
    try:
        row = _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
        _writable(row)
        q = db.query(DbSession).filter(DbSession.id == str(session_id or ""))
        if owner:
            q = q.filter(DbSession.owner == owner)
        sess = q.first()
        if sess is None or sess.trashed_at is not None:
            raise ProjectError("Chat not found.", 404)
        from core.database import Automation
        if db.query(Automation.id).filter(Automation.session_id == sess.id).first() is not None:
            raise ProjectError("That chat belongs to an automation; it can't join a project.", 409)
        link = db.get(ProjectChat, sess.id)
        if link is None:
            db.add(ProjectChat(session_id=sess.id, project_id=pid, added_at=_naive(now) or _now()))
        elif link.project_id != pid:
            other = _row(db, owner, link.project_id)
            if other.status == ARCHIVED:
                raise ProjectError("That chat is in an archived project. Restore it first.", 409)
            link.project_id = pid
            link.added_at = _naive(now) or _now()
        row.last_activity = _naive(now) or _now()
        db.commit()
        return [_chat_dict(s) for s in _chat_rows(db, pid)]
    finally:
        db.close()


@_events.pings("chats", chats=True)
def remove_chat(owner: Optional[str], pid: str, session_id: str) -> List[Dict[str, Any]]:
    from core.database import ProjectChat
    db = _db()
    try:
        row = _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
        _writable(row)
        link = db.get(ProjectChat, str(session_id or ""))
        if link is None or link.project_id != pid:
            raise ProjectError("That chat is not in this project.", 404)
        db.delete(link)
        db.commit()
        return [_chat_dict(s) for s in _chat_rows(db, pid)]
    finally:
        db.close()


# ── files ─────────────────────────────────────────────────────────────────

def active_row_for_write(owner: Optional[str], pid: str) -> None:
    db = _db()
    try:
        _writable(_row(db, owner, pid, statuses=(ACTIVE, ARCHIVED)))
    finally:
        db.close()


def _file_dict(pid: str, rel: str) -> Dict[str, Any]:
    path = files_dir(pid) / rel
    st = path.stat()
    return {"path": rel, "name": path.name, "size": st.st_size,
            "modified": _iso(datetime.fromtimestamp(st.st_mtime, timezone.utc)),
            "kind": file_kind(path.name), "main": rel == C.PROJECT_MAIN_DOC_NAME}


def _spool(src: BinaryIO, pid: str) -> Path:
    """Size-capped copy into spool file, outside ``_LOCK``. Spool in ``PROJECTS_DIR/.tmp`` so swapped-in symlink
    gets no write.
    """
    tmp_dir = Path(C.PROJECTS_DIR) / C.PROJECTS_TMP_DIRNAME
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tmp_dir / f"{pid}-{uuid.uuid4().hex}.tmp"
    from src.workspace import files as wf
    limit = wf.upload_max_bytes()
    total = 0
    try:
        with open(tmp, "wb") as out:
            while True:
                chunk = src.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise ProjectError(str(wf.too_large_error(limit)), 413)
                out.write(chunk)
    except BaseException:
        _unlink_quiet(tmp)
        raise
    return tmp


def _dir_fd(pid: str, parts: Iterable[str], *, create: bool = False) -> int:
    """Dir fd for ``<files folder>/<parts>``, no link followed. Caller closes."""
    from src.workspace import files as wf
    base = files_dir(pid, create=True)
    try:
        fd = os.open(str(base), _dir_flags())
    except OSError:
        raise ProjectError("Bad file path.")
    try:
        for part in parts:
            if create:
                try:
                    wf._mkdir(part, fd)
                except FileExistsError:
                    pass
            nfd = os.open(part, _dir_flags(), dir_fd=fd)
            os.close(fd)
            fd = nfd
    except OSError:
        os.close(fd)
        raise ProjectError("Bad file path.")
    return fd


def _parent_parts(pid: str, path: Path) -> Tuple[str, ...]:
    base = Path(os.path.realpath(str(files_dir(pid, create=True))))
    try:
        return path.parent.relative_to(base).parts
    except ValueError:
        raise ProjectError("Bad file path.")


def _install(dir_fd: int, name: str, src: BinaryIO) -> None:
    """Write ``src`` as ``name`` via hidden temp file renamed over (separate mount)."""
    from src.workspace import files as wf
    tmp = f".outis-put-{uuid.uuid4().hex}.tmp"
    ofd = os.open(tmp, wf._NEW_FILE_FLAGS, 0o644, dir_fd=dir_fd)
    try:
        wf._share_new_file(ofd, dir_fd)
        with os.fdopen(ofd, "wb") as out:
            shutil.copyfileobj(src, out, 1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
    except BaseException:
        try:
            os.unlink(tmp, dir_fd=dir_fd)
        except OSError:
            pass
        raise


def _place(pid: str, tmp: Path, path: Path) -> None:
    """Under ``_LOCK`` after ``resolve_file``: make parents (no links), copy spool in."""
    fd = _dir_fd(pid, _parent_parts(pid, path), create=True)
    try:
        with open(tmp, "rb") as fh:
            _install(fd, path.name, fh)
    except OSError:
        raise ProjectError("The file could not be saved.", 500)
    finally:
        os.close(fd)


def _move_between(src_dir: Path, name: str, dst_dir_fd: int, dst_name: str) -> None:
    """Move without following links or replacing; copy + remove across mounts."""
    from src.workspace import files as wf
    sfd = os.open(str(src_dir), _dir_flags())
    try:
        wf._move_at(sfd, name, dst_dir_fd, dst_name)
    finally:
        os.close(sfd)


def _unlink_quiet(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def files_root(owner: Optional[str], pid: str):
    """Workspace :class:`Root` of the project files folder."""
    from src.workspace import files as wf
    real = os.path.realpath(str(files_dir(pid, create=True)))
    return wf.Root(real, "project", "", pid, owner=_owner(owner) or None, prefix=wf._prefix_of(real))


@_events.pings("files")
def upload(owner: Optional[str], pid: str, items: List[Tuple[str, BinaryIO]], *, folder: str = "",
           unzip: bool = True) -> Dict[str, Any]:
    """Workspace upload into the files folder: streamed, .zip unpacked when unzip, workspace caps.
    Names may carry rel paths; free name on clash; over a cap keeps nothing (413).
    """
    from src.workspace import files as wf
    active_row_for_write(owner, pid)
    root = files_root(owner, pid)
    try:
        out = wf.upload(owner, root, items, folder=folder or "", unzip=unzip)
    except wf.WorkspaceError as exc:
        raise ProjectError(str(exc), exc.status)
    touch(pid)
    files = []
    for entry in out.get("files") or []:
        try:
            files.append(_file_dict(pid, entry["path"]))
        except (OSError, KeyError):
            continue
    errors = [{"name": s.get("name") or "file", "detail": s.get("reason") or ""} for s in out.get("skipped") or []]
    return {"files": files, "errors": errors, "extracted": out.get("extracted") or [], "folder": out.get("folder") or ""}


@_events.pings("files")
def write_file(owner: Optional[str], pid: str, rel: Any, data: Any) -> Dict[str, Any]:
    """Create or replace file. Main doc goes via :func:`write_main` (history)."""
    import io
    active_row_for_write(owner, pid)
    path, rel = resolve_file(pid, rel, must_exist=False)
    if rel == C.PROJECT_MAIN_DOC_NAME:
        raw = data if isinstance(data, (bytes, bytearray)) else data.read(C.PROJECT_MAIN_MAX_CHARS * 4 + 1)
        write_main(owner, pid, bytes(raw).decode("utf-8", errors="replace"), source="user")
        return _file_dict(pid, rel)
    if path.is_dir():
        raise ProjectError("That is a folder.")
    tmp = _spool(io.BytesIO(data) if isinstance(data, (bytes, bytearray)) else data, pid)
    try:
        with _LOCK:
            path, rel = resolve_file(pid, rel, must_exist=False)
            if path.is_dir():
                raise ProjectError("That is a folder.")
            _place(pid, tmp, path)
    finally:
        _unlink_quiet(tmp)
    touch(pid)
    return _file_dict(pid, rel)


def file_path(owner: Optional[str], pid: str, rel: Any) -> Tuple[Path, str]:
    db = _db()
    try:
        _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
    finally:
        db.close()
    return resolve_file(pid, rel)


SNAPSHOT_CHUNK = 256 * 1024


def open_snapshot(path: Path) -> Tuple[BinaryIO, int]:
    """Open file for download, return (handle, size). Handle keeps one whole version."""
    fh = open(path, "rb")
    try:
        size = os.fstat(fh.fileno()).st_size
    except Exception:
        fh.close()
        raise
    return fh, size


def iter_snapshot(fh: BinaryIO, size: int, chunk: int = SNAPSHOT_CHUNK) -> Iterable[bytes]:
    """Read ``size`` bytes of snapshot handle, then close. Truncated file ends early."""
    left = max(0, int(size))
    try:
        while left > 0:
            data = fh.read(min(chunk, left))
            if not data:
                break
            left -= len(data)
            yield data
    finally:
        fh.close()


@_events.pings("files")
def rename_file(owner: Optional[str], pid: str, rel: Any, to: Any) -> Dict[str, Any]:
    active_row_for_write(owner, pid)
    src, rel = resolve_file(pid, rel)
    target = str(to or "").strip()
    if "/" not in target.replace("\\", "/"):
        parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
        target = f"{parent}/{target}" if parent else target
    dest, new_rel = resolve_file(pid, target, must_exist=False)
    if rel == C.PROJECT_MAIN_DOC_NAME or new_rel == C.PROJECT_MAIN_DOC_NAME:
        raise ProjectError(f"{C.PROJECT_MAIN_DOC_NAME} holds the workspace notes; it keeps its name.", 409)
    if dest.exists():
        raise ProjectError("A file with that name exists.", 409)
    with _LOCK:
        sfd = _dir_fd(pid, _parent_parts(pid, src))
        try:
            dfd = _dir_fd(pid, _parent_parts(pid, dest), create=True)
            try:
                os.replace(src.name, dest.name, src_dir_fd=sfd, dst_dir_fd=dfd)
            except OSError:
                raise ProjectError("The file could not be renamed.", 500)
            finally:
                os.close(dfd)
        finally:
            os.close(sfd)
    touch(pid)
    return _file_dict(pid, new_rel)


@_events.pings("files")
def delete_file(owner: Optional[str], pid: str, rel: Any, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Move file to Trash slot in ``PROJECTS_DIR/<id>/trash`` (out of agent reach)."""
    active_row_for_write(owner, pid)
    path, rel = resolve_file(pid, rel)
    if rel == C.PROJECT_MAIN_DOC_NAME:
        raise ProjectError("The workspace notes can't be deleted; clear them instead.", 409)
    token = uuid.uuid4().hex[:12]
    slot = _trash_dir(pid) / token
    with _LOCK:
        slot.mkdir(parents=True, exist_ok=True)
        dfd = os.open(str(slot), _dir_flags())
        try:
            _move_between(path.parent, path.name, dfd, "blob")
        except OSError:
            shutil.rmtree(slot, ignore_errors=True)
            raise ProjectError("The file could not be moved to the Trash.", 500)
        finally:
            os.close(dfd)
        meta = {"path": rel, "deleted_at": _iso(_naive(now) or _now())}
        (slot / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        _prune_empty_dirs(files_dir(pid), path.parent)
    touch(pid)
    return {"trashed": True, "undo": {"source": "project_files", "id": f"{pid}.{token}"}}


def _prune_empty_dirs(base: Path, start: Path) -> None:
    cur = start
    while cur != base and base in cur.parents:
        try:
            cur.rmdir()
        except OSError:
            break
        cur = cur.parent


# ── main document: PROJECT.md, workspace notes only ───────────────────────

def render_main(name: str) -> str:
    return (f"# {name}\n\nWorkspace notes: what is where in this folder and how to work here. Goals, rules "
            f"and the Log live in the project's wiki folder.\n")


def _main_path(pid: str) -> Path:
    return files_dir(pid) / C.PROJECT_MAIN_DOC_NAME


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _versions(pid: str) -> List[Path]:
    d = _history_dir(pid)
    if not d.is_dir():
        return []
    return sorted((p for p in d.glob("*.md") if p.is_file()), key=lambda p: p.name)


def _snapshot(pid: str, text: str, source: str) -> None:
    d = _history_dir(pid)
    d.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time() * 1000)
    path = d / f"{stamp:013d}-{source}.md"
    while path.exists():
        stamp += 1
        path = d / f"{stamp:013d}-{source}.md"
    path.write_text(text, encoding="utf-8")
    for old in _versions(pid)[:-C.PROJECT_HISTORY_KEEP]:
        try:
            old.unlink()
        except OSError:
            pass


def _read_main_raw(pid: str) -> str:
    """Main doc text, or "" if missing, link, irregular or over cap."""
    path = _main_path(pid)
    try:
        fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return ""
    try:
        st = os.fstat(fd)
        cap = C.PROJECT_MAIN_MAX_CHARS * 4
        if not stat.S_ISREG(st.st_mode) or st.st_size > cap:
            return ""
        with os.fdopen(fd, "rb", closefd=False) as fh:
            data = fh.read(cap + 1)
    except OSError:
        return ""
    finally:
        os.close(fd)
    if len(data) > cap:
        return ""
    return data.decode("utf-8", errors="replace")


def _sync_history(pid: str) -> str:
    """Current main doc; outside edits recorded as ``workspace`` version first."""
    text = _read_main_raw(pid)
    versions = _versions(pid)
    last = versions[-1].read_text(encoding="utf-8", errors="replace") if versions else None
    if text and text != last:
        _snapshot(pid, text, "workspace")
    return text


def _write_main_text(pid: str, text: str, *, source: str) -> None:
    import io
    with _LOCK:
        files_dir(pid, create=True)
        _sync_history(pid)
        fd = _dir_fd(pid, ())
        try:
            _install(fd, C.PROJECT_MAIN_DOC_NAME, io.BytesIO(text.encode("utf-8")))
        except OSError:
            raise ProjectError("The workspace notes could not be saved.", 500)
        finally:
            os.close(fd)
        _snapshot(pid, text, source)


def read_main(pid: str) -> Dict[str, Any]:
    with _LOCK:
        text = _sync_history(pid)
    try:
        st = os.lstat(_main_path(pid))
        updated = _iso(datetime.fromtimestamp(st.st_mtime, timezone.utc)) if stat.S_ISREG(st.st_mode) else None
    except OSError:
        updated = None
    return {"content": text, "hash": _hash(text), "updated": updated}


def main_of(owner: Optional[str], pid: str) -> Dict[str, Any]:
    db = _db()
    try:
        _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
    finally:
        db.close()
    return read_main(pid)


@_events.pings("main")
def write_main(owner: Optional[str], pid: str, content: str, *, base_hash: Optional[str] = None,
               source: str = "user") -> Dict[str, Any]:
    """Save PROJECT.md (workspace notes)."""
    active_row_for_write(owner, pid)
    with _LOCK:
        current = _sync_history(pid)
        if base_hash and base_hash != _hash(current):
            raise ProjectError("The workspace notes changed meanwhile; reload them.", 409)
        text = str(content or "")
        if len(text) > C.PROJECT_MAIN_MAX_CHARS:
            raise ProjectError("The workspace notes are too long.", 413)
        if text != current:
            _write_main_text(pid, text, source=source)
    touch(pid)
    return read_main(pid)


_STATE_AUTHORS = {"user": "user", "agent": "agent", "recap": "agent"}


def _state(owner: Optional[str], pid: str, name: str) -> Dict[str, Any]:
    from src.vault import library
    try:
        return library.project_state(owner, pid, name)
    except Exception as exc:
        logger.debug("project page of %s not read: %s", pid, exc)
        return {"path": "", "page": "", "spot": "", "category": "", "goals": "", "rules": "", "preferences": "",
                "related": "", "status": "", "summary": "", "hash": "", "updated": None, "log": "", "log_path": ""}


def state_of(owner: Optional[str], pid: str) -> Dict[str, Any]:
    db = _db()
    try:
        name = _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED)).name
    finally:
        db.close()
    return _state(owner, pid, name)


def _chat_level(source: str, session_id: Optional[str]) -> Optional[str]:
    """Agent / recap write: level from the source chat's own outside-content state (clean chat = agent)."""
    if source == "user" or not session_id:
        return None
    from src.trust import taint
    from src.vault import trust as vault_trust
    return vault_trust.AGENT_TAINTED if taint.is_tainted(session_id) else vault_trust.AGENT


@_events.pings("page")
def write_state(owner: Optional[str], pid: str, *, goals: Optional[str] = None, notes: Optional[str] = None,
                base_hash: Optional[str] = None, source: str = "user",
                session_id: Optional[str] = None) -> Dict[str, Any]:
    """Replace Goals / Notes on the project page (vault history; author by ``source``)."""
    from src.vault import library, store as vs
    active_row_for_write(owner, pid)
    db = _db()
    try:
        name = _row(db, owner, pid).name
    finally:
        db.close()
    try:
        out = library.set_project_state(owner, pid, name, goals=goals, notes=notes, base_hash=base_hash,
                                        author=_STATE_AUTHORS.get(source, "agent"), reason=f"project:{source}",
                                        session=session_id, trust=_chat_level(source, session_id))
    except vs.VaultConflict:
        raise ProjectError("The project page changed meanwhile; reload it.", 409)
    except library.LibraryError as exc:
        raise ProjectError(str(exc), 409)
    except vs.VaultError as exc:
        raise ProjectError(f"The project page could not be saved: {exc}", 409)
    touch(pid)
    return out


def history(owner: Optional[str], pid: str) -> List[Dict[str, Any]]:
    main_of(owner, pid)
    out = []
    for p in reversed(_versions(pid)):
        stamp, _, source = p.stem.partition("-")
        try:
            at = datetime.fromtimestamp(int(stamp) / 1000, timezone.utc)
        except ValueError:
            continue
        out.append({"id": p.stem, "at": _iso(at), "source": source or "user", "size": p.stat().st_size})
    return out


def _version_path(pid: str, vid: str) -> Path:
    if not re.match(r"^\d{13}-[a-z]{1,20}$", str(vid or "")):
        raise ProjectError("Unknown version.", 404)
    path = _history_dir(pid) / f"{vid}.md"
    if not path.is_file():
        raise ProjectError("Unknown version.", 404)
    return path


def history_version(owner: Optional[str], pid: str, vid: str) -> Dict[str, Any]:
    main_of(owner, pid)
    path = _version_path(pid, vid)
    stamp, _, source = vid.partition("-")
    return {"id": vid, "at": _iso(datetime.fromtimestamp(int(stamp) / 1000, timezone.utc)), "source": source,
            "content": path.read_text(encoding="utf-8", errors="replace")}


@_events.pings("main")
def restore_version(owner: Optional[str], pid: str, vid: str) -> Dict[str, Any]:
    active_row_for_write(owner, pid)
    text = _version_path(pid, vid).read_text(encoding="utf-8", errors="replace")
    return write_main(owner, pid, text, source="restore")


# ── recap: the chat's results into the project Log ────────────────────────

RECAP_FOCUS = (
    "This recap updates the project's page (Goals) and its Log. Write only: an optional first line "
    "'GOALS: <the project's goal in one sentence>' when the chat makes it clear, then short '- ' "
    "bullet points of what was done or decided in this chat: results, decisions with why, what was tried and "
    "failed and why, files made or changed (keep a link to a picture, file or commit that shows it). A bullet "
    "where the project itself moved on (something made, built, bought, solved or finished; not talk, planning or "
    "tidying tasks) starts 'Progress: '. No headings, no other text."
)
_BULLET_RE = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+(.*\S)\s*$")


def _norm(line: str) -> str:
    m = _BULLET_RE.match(line)
    text = m.group(1) if m else line
    text = re.sub(r"^\[[ xX]\]\s*", "", text)
    return re.sub(r"[\W_]+", " ", text).strip().casefold()


def parse_recap(text: str) -> Tuple[str, List[str]]:
    """(goals line or "", bullets) from recap answer."""
    goals, bullets = "", []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.upper().startswith("GOALS:"):
            goals = goals or line[6:].strip()
            continue
        if _board.card_line(line):
            continue
        m = _BULLET_RE.match(line)
        if m:
            bullets.append(m.group(1))
        elif not line.startswith("#"):
            bullets.append(line)
    return goals, bullets[:20]


def write_log(owner: Optional[str], pid: str, lines: Iterable[str], *, source: str = "agent",
              session_id: Optional[str] = None, kind: Optional[str] = None) -> int:
    """Dated Log entries (recap, plan events) at the source chat's level; ones already in the Log skipped. Returns
    entries added."""
    from src.projects import spot as project_spot
    from src.vault import history as vault_history
    active_row_for_write(owner, pid)
    author = _STATE_AUTHORS.get(source, "agent")
    entries = [project_spot.entry_line(b, author="user" if author == "user" else "", kind=kind, chat=session_id)
               for b in lines if str(b or "").strip()]
    if not entries:
        return 0
    with vault_history.actor(author, reason=f"project:{source}", session=session_id,
                             trust=_chat_level(source, session_id)):
        try:
            added = project_spot.append_lines(owner, pid, entries, skip_known=True)
        except project_spot.SpotError as exc:
            raise ProjectError(str(exc), exc.status)
    if source == "recap":
        from core.text_clip import clip
        from src.projects import marks, record
        for line in added:
            head, _sep, said = line.partition(": ")[2].partition(": ")
            if said and record.is_progress(head):
                words = project_spot._CHAT_LINK_RE.sub("", said).strip()
                update(owner, pid, marks={"progress": marks.progress(clip(words, C.PROJECT_CODE_TEXT_MAX), by="agent",
                                                                     session_id=session_id)})
    return len(added)


async def _recap_text(session, owner: Optional[str]) -> str:
    """Summary model recap with project focus (tests replace)."""
    from src.chat.summaries import _context_parts
    from src.agent.context.compactor import summarize
    summaries, convo = _context_parts(session)
    if len([m for m in convo if m.get("role") in ("user", "assistant")]) < 2:
        raise ProjectError("Not enough in this chat to recap yet.", 409)
    from src.projects.board import RECAP_CARD
    info = project_of_session(session.id, owner)
    text = await summarize(
        convo, summaries, owner=owner, endpoint_url=session.endpoint_url, model=session.model,
        headers=getattr(session, "headers", None),
        recap_focus=RECAP_FOCUS + _recap_log_guide(owner, info["id"] if info else "") + RECAP_CARD)
    return text


def _recap_log_guide(owner: Optional[str], pid: str) -> str:
    """The project's Log writing guide (trusted text) for the recap's bullets; '' when none."""
    try:
        from src.vault import formats as vault_formats
        got = vault_formats.resolve_format(owner or None, C.FORMAT_LOG, pid or None)
    except Exception:
        logger.debug("log guide not read", exc_info=True)
        return ""
    if not got or not got["text"]:
        return ""
    return ("\n\nWord each bullet as this Log writing guide says (the app adds the date and author, so no dates in "
            "the bullets; a kind goes first as 'Kind: '):\n" + got["text"][:C.FORMAT_CONTEXT_MAX_CHARS])


def _message_count(session) -> int:
    hist = getattr(session, "history", None) or []
    return len([m for m in hist if (getattr(m, "role", None) or (m.get("role") if isinstance(m, dict) else "")) in
                ("user", "assistant")])


def recap_due(pid: str, session) -> bool:
    every = recap_every_setting()
    if every <= 0:
        return False
    from core.database import Project
    db = _db()
    try:
        row = db.get(Project, pid)
        done_at = int((loads_or(row.recap if row else None, {})).get(str(session.id)) or 0)
    finally:
        db.close()
    count = _message_count(session)
    if count < done_at:
        _note_recap(pid, session, count)
        return False
    return count - done_at >= every


def recap_running(pid: str, session_id: Any) -> bool:
    with _LOCK:
        return (pid, str(session_id)) in _RECAP_RUNNING


def _note_recap(pid: str, session, count: Optional[int] = None) -> None:
    from core.database import Project
    db = _db()
    try:
        row = db.get(Project, pid)
        if row is not None:
            data = loads_or(row.recap, {})
            data[str(session.id)] = _message_count(session) if count is None else int(count)
            row.recap = json.dumps(data)
            db.commit()
    finally:
        db.close()


def _plan_line(owner: Optional[str], pid: str) -> str:
    """"Recipe site · 1/4 done; now step 2: Build the site" of each active lead run's plan (several runs: one per
    line, newest first); ''."""
    try:
        from core.database import LeadRun
        from src.plans import store as plans_store
        db = _db()
        try:
            sids = [r[0] for r in db.query(LeadRun.session_id).filter(LeadRun.project_id == pid,
                                                                      LeadRun.status == "active")
                    .order_by(LeadRun.started_at.desc()).all()]
        finally:
            db.close()
        lines = []
        for sid in sids:
            plan = plans_store.current(owner or None, sid)
            steps = (plan or {}).get("steps") or []
            if not steps:
                continue
            cur = plan.get("current")
            now = f"; now step {cur + 1}: {' '.join(str(steps[cur]['text']).split())[:120]}" \
                if isinstance(cur, int) and 0 <= cur < len(steps) else ""
            lines.append(f"{plan.get('title') or 'Plan'} · {sum(1 for x in steps if x.get('done'))}/{len(steps)} "
                         f"done{now}")
        return " | ".join(lines)
    except Exception:
        logger.debug("project plan line not read", exc_info=True)
        return ""


def note_progress(owner: Optional[str], pid: str, lines: Iterable[str], *, session_id: Optional[str] = None) -> int:
    """Plan events (lead step done, plan change approved) as Log entries, written like a recap's (agent-authored at
    the chat's level); entries already there skipped. Returns entries added."""
    with _LOCK:
        return write_log(owner, pid, lines, source="agent", session_id=session_id)


def note_goal(owner: Optional[str], pid: str, briefs: Iterable[tuple], *, session_id: Optional[str] = None) -> bool:
    """Each active lead run's brief (goal, done-when) as Goals lines (older lead lines replaced, user lines kept; a
    project may run several leads)."""
    from src.constants import LEAD_GOALS_LINES
    marks = tuple(f"- {m}" for m in LEAD_GOALS_LINES)
    with _LOCK:
        state = state_of(owner, pid)
        kept = [ln for ln in (state["goals"] or "").splitlines() if not ln.strip().startswith(marks)]
        while kept and not kept[-1].strip():
            kept.pop()
        new = []
        for goal, done_when in briefs:
            new.append(f"{marks[0]}{' '.join(str(goal).split())}")
            if str(done_when or "").strip():
                new.append(f"{marks[1]}{' '.join(str(done_when).split())}")
        text = "\n".join(kept + ([""] if kept else []) + new)
        if text.strip() == (state["goals"] or "").strip():
            return False
        write_state(owner, pid, goals=text, source="agent", session_id=session_id)
    return True


async def recap(owner: Optional[str], pid: str, session) -> Dict[str, Any]:
    """Log entries (and empty Goals of the project page) from one project chat."""
    info = project_of_session(session.id, owner)
    if info is None or info["id"] != pid:
        raise ProjectError("That chat is not in this project.", 404)
    active_row_for_write(owner, pid)
    key = (pid, str(session.id))
    with _LOCK:
        if key in _RECAP_RUNNING:
            return {"updated": False, "added": 0, "reason": "running", "state": state_of(owner, pid)}
        _RECAP_RUNNING.add(key)
    added, goals = 0, None
    try:
        count = _message_count(session)
        text = await _recap_text(session, owner)
        goals_line, bullets = parse_recap(text)
        tldr, size, size_reason = _board.parse_card(text)
        from src.trust.keyvault import guard as vault_guard
        kept = await vault_guard.screen(owner, [goals_line, tldr, size_reason] + list(bullets), source={
            "type": "recap", "label": "project recap", "session_id": str(session.id)})
        goals_line, tldr, size_reason = kept[0] or "", kept[1] or "", kept[2] or ""
        bullets = [b for b in kept[3:] if b]
        with _LOCK:
            state = state_of(owner, pid)
            added = write_log(owner, pid, bullets, source="recap", session_id=str(session.id))
            if goals_line and not state["goals"].strip():
                goals = goals_line
                state = write_state(owner, pid, goals=goals, source="recap", session_id=str(session.id))
            elif added:
                state = state_of(owner, pid)
        _note_recap(pid, session, count)
        _board.apply_agent_summary(owner, pid, tldr, size, size_reason)
    finally:
        with _LOCK:
            _RECAP_RUNNING.discard(key)
    return {"updated": bool(added or goals), "added": added, "state": state}


# ── lifecycle ─────────────────────────────────────────────────────────────

def run_lifecycle(now: Optional[datetime] = None) -> Dict[str, int]:
    """Trash long-archived projects (their files were kept when they were archived). Projects are never archived
    automatically."""
    from core.database import Project
    from src.data import trash
    now = _naive(now) or _now()
    counts = {"trashed": 0}
    db = _db()
    try:
        for row in db.query(Project).filter(Project.status == ARCHIVED).all():
            try:
                sched = _schedule(row, now)
                if sched["delete_on"] and now >= sched["delete_on"]:
                    row.status = TRASHED
                    row.trashed_at = now
                    db.commit()
                    trash.stamp(row.owner or "", "projects", row.id,
                                when=now.replace(tzinfo=timezone.utc))
                    _stash_files(row.id)
                    counts["trashed"] += 1
                elif sched["expiring"]:
                    _expiry_notice(db, row, sched["delete_on"])
            except Exception as exc:
                db.rollback()
                logger.warning("Project lifecycle failed for %s: %s", row.id, exc)
    finally:
        db.close()
    return counts


def _expiry_notice(db, row, delete_on: datetime) -> None:
    """One ``projects`` notification per archive when the project enters the pre-delete warning window."""
    state = loads_or(row.state, {})
    mark = _iso(row.archived_at)
    if state.get("expiry_noticed") == mark:
        return
    state["expiry_noticed"] = mark
    row.state = json.dumps(state)
    db.commit()
    from src.notify import notifications
    notifications.spawn("projects", f"{row.name}: goes to the Trash on {str(_iso(delete_on))[:10]}",
                        "Archived project (its files were kept when it was archived); restore it to keep the "
                        "project itself.", owner=row.owner or None,
                        ref=f"project-expiring:{row.id}", open=f"#open=projects&id={row.id}")


def expiring(owner: Optional[str], now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Archived projects inside pre-delete warning window."""
    from core.database import Project
    now = _naive(now) or _now()
    db = _db()
    try:
        out = []
        for row in _query(db, _owner(owner)).filter(Project.status == ARCHIVED).all():
            sched = _schedule(row, now)
            if sched["expiring"]:
                out.append({"id": row.id, "name": row.name, "delete_on": _iso(sched["delete_on"])})
        return out
    finally:
        db.close()


# ── Trash sources ─────────────────────────────────────────────────────────

@_events.pings("project", chats=True)
def trash_project(owner: Optional[str], pid: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    from src.data import trash
    db = _db()
    try:
        row = _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
        now = _naive(now) or _now()
        row_owner = row.owner
        if row.status == ACTIVE:
            _archive_row(db, row, now)
        members = [s.id for s in _chat_rows(db, row.id) if s.trashed_at is None]
        row.status = TRASHED
        row.trashed_at = now
        db.commit()
        trash.stamp(row.owner or "", "projects", pid)
    finally:
        db.close()
    from src import constants as C
    from src.data import lifecycle
    lifecycle.end_project_lead(pid, C.PROJECT_TRASHED_REASON)
    _park_chats(row_owner or owner, members, stop_goal=True)
    _stash_files(pid)
    return {"trashed": True, "undo": {"source": "projects", "id": pid}}


def delete_project(owner: Optional[str], pid: str, *, wiki: str = "keep") -> Dict[str, Any]:
    """Project delete = its wiki folder kept (default), archived (``PROJECT_ARCHIVE_FOLDER``) or binned (wiki
    Trash; its Trash token stays on the row so a restore brings it back), then the project to the Trash
    (chats, files, record; restorable)."""
    from src.projects import spot as project_spot
    if wiki not in C.PROJECT_WIKI_ON_DELETE:
        raise ProjectError(f"wiki: one of {', '.join(C.PROJECT_WIKI_ON_DELETE)}.")
    db = _db()
    try:
        _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
    finally:
        db.close()
    try:
        done = project_spot.apply_on_delete(owner, pid, wiki)
    except project_spot.SpotError as exc:
        raise ProjectError(str(exc), exc.status)
    out = trash_project(owner, pid)
    token = (done.get("trash") or {}).get("id") if done.get("wiki") == "delete" else None
    if token:
        _state_update(pid, {"wiki_trash": token})
    return {**out, "wiki": done}


def _state_update(pid: str, values: Dict[str, Any], drop: Iterable[str] = ()) -> None:
    """Keys of the row's ``state`` JSON set / dropped (any status)."""
    from core.database import Project
    with _LOCK:
        db = _db()
        try:
            row = db.get(Project, pid)
            if row is None:
                return
            state = loads_or(row.state, {})
            state.update(values)
            for key in drop:
                state.pop(key, None)
            row.state = json.dumps(state)
            db.commit()
        finally:
            db.close()


def _restore_wiki_folder(owner: Optional[str], pid: str, token: str) -> None:
    """The wiki folder the delete binned comes back with the project; one page per project (a page made for
    it meanwhile stops being its page). Never raises."""
    from src.vault import history as vault_history, library, structure, trash as vault_trash
    from src.vault import trust as vault_trust
    try:
        before = library.project_pages(owner).get(pid)
        try:
            got = vault_trash.restore_folder(owner or None, token)
        except KeyError:
            logger.info("Project %s: its wiki folder is no longer in the wiki Trash", pid)
            return
        folder = got["path"]
        note = structure.note_rel(folder)
        with vault_history.actor("system", reason="project restored", trust=vault_trust.APP):
            if library._page_pid(owner, note) != pid:
                from src.vault import editor as vault_editor, store as vs
                base = vs.confine(vs.owner_root(owner or None), folder)
                old = next((f"{folder}/{p.name}" for p in sorted(base.glob("*.md"))
                            if library._page_pid(owner, f"{folder}/{p.name}") == pid), "")
                if not old:
                    return
                note = vault_editor.move_page(owner or None, old, title=folder.rsplit("/", 1)[-1],
                                              special=True).get("path") or note
            if before and before.lower() != note.lower():
                library.set_props(owner, before, {}, remove=["project"])
        remember_spot(owner, pid, folder)
    except Exception:
        logger.warning("Project %s: wiki folder not restored", pid, exc_info=True)


def trash_list(owner: Optional[str], limit: Optional[int] = None) -> List[Dict[str, Any]]:
    from core.database import Project
    db = _db()
    try:
        rows = (_query(db, _owner(owner)).filter(Project.status == TRASHED)
                .order_by(Project.trashed_at.desc()))
        rows = (rows.limit(limit) if limit is not None else rows).all()
        return [{"id": r.id, "title": r.name, "detail": f"Project, {len(_chat_rows(db, r.id))} chats",
                 "deleted_at": _iso(r.trashed_at).replace("Z", "+00:00") if r.trashed_at else None}
                for r in rows]
    finally:
        db.close()


def trash_restore(owner: Optional[str], pid: str) -> Dict[str, Any]:
    """Back from Trash: archived, fresh archive date."""
    from src.data.trash import TrashError
    db = _db()
    try:
        try:
            row = _row(db, owner, pid, statuses=(TRASHED,))
        except ProjectError:
            raise TrashError("Project not found in the Trash.", 404)
        row.status = ARCHIVED
        row.trashed_at = None
        row.archived_at = _now()
        state = loads_or(row.state, {})
        token = state.pop("wiki_trash", None)
        state.pop("purge_failed", None)
        if isinstance(state.get("purge_memo"), dict):
            state["purge_memo"].pop("logged", None)
        row.state = json.dumps(state)
        db.commit()
        _unstash_files(pid)
        if token:
            _restore_wiki_folder(owner, pid, str(token))
        return {"status": ARCHIVED}
    finally:
        db.close()


def files_now(pid: str) -> Path:
    """The project's files: the workspace folder, or the Trash's copy of it."""
    slot = _trashed_files_dir(pid)
    return slot if slot.is_dir() and not slot.is_symlink() else workspace_base() / pid


def _page_mirror(row) -> Dict[str, Any]:
    """What the page keeps of the project's settings: tags, repo, code places."""
    out: Dict[str, Any] = {}
    tags = _nav(row).get("tags") or []
    if tags:
        out["tags"] = list(tags)
    try:
        from src.projects import code as project_code
        code = project_code._load(getattr(row, "code", None))
    except Exception:
        code = {}
    repo = (code or {}).get("repo") or {}
    if repo.get("full_name"):
        out["repo"] = repo["full_name"]
        if repo.get("url"):
            out["repo_url"] = repo["url"]
    places = [f"{loc.get('machine')}:{loc.get('path')}" for loc in (code or {}).get("locations") or []
              if loc.get("machine") and loc.get("path")]
    if places:
        out["code_places"] = places
    return out


class _SortFailed(Exception):
    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


def _keep_files(db, row, *, when: Optional[datetime], archiving: bool) -> Dict[str, Any]:
    """The files sorted and kept (src/projects/purge_sort.py) with the user's plan, else by structure: at archive
    copies (the folder stays, minus rebuildable folders), at purge moves. Each finished step writes a Log line;
    what was kept is remembered (``purge_memo``), so a purge after an archive only keeps what changed since and a
    retry reuses forge repos and bundles made. _SortFailed(why) on a failure. -> what the page keeps."""
    from src.projects import purge_sort, spot as project_spot
    from src.vault import trust as vault_trust
    owner, pid, name = row.owner or None, row.id, row.name
    state = loads_or(row.state, {})
    plan, memo = state.get("purge_plan"), dict(state.get("purge_memo") or {})
    keep = _page_mirror(row)
    linked = [x for x in (keep.get("repo"), keep.get("repo_url")) if x]
    db.rollback()
    try:
        spot = project_spot.spot_path(owner, pid, create=False)
    except Exception:
        spot = ""

    def progress(line: str) -> None:
        if not spot:
            return
        try:
            project_spot.append_log(owner, pid, line, author="Outis", trust=vault_trust.GENERATED)
        except Exception:
            logger.warning("Project %s: files Log line not written", pid, exc_info=True)
    try:
        purge_sort.run(owner, pid, files_now(pid), name=name, spot=spot, plan=plan, now=when, linked=linked,
                       memo=memo, save_memo=lambda m: _state_update(pid, {"purge_memo": m}), progress=progress,
                       archiving=archiving)
    except Exception as exc:
        known = isinstance(exc, purge_sort.PurgeSortError)
        why = str(exc) if known else f"unexpected {type(exc).__name__}"
        logger.warning("Project %s files not kept: %s", pid, why, exc_info=not known)
        raise _SortFailed(why)
    if archiving:
        memo.pop("logged", None)
        _state_update(pid, {"purge_memo": memo})
    return keep


def _sort_files(db, row) -> Dict[str, Any]:
    """Purge step one: the files kept (``_keep_files``). A failure keeps the project (TrashError 409) and shows in
    Needs you."""
    from src.data.trash import TrashError
    try:
        return _keep_files(db, row, when=row.trashed_at, archiving=False)
    except _SortFailed as exc:
        _sort_failed(row.owner or None, row.id, row.name, exc.why, archiving=False)
        raise TrashError(f'"{row.name}" was not deleted: {exc.why}. It stays in the Trash (see Needs you).', 409)


def _sort_failed(owner: Optional[str], pid: str, name: str, why: str, *, archiving: bool) -> None:
    key, what = ("archive_failed", "not archived") if archiving else ("purge_failed", "not deleted")
    _state_update(pid, {key: {"at": _iso(_now()), "why": why[:500]}})
    try:
        from src.notify import notifications
        notifications.spawn("failures", f"{name}: {what}", why[:500], owner=owner,
                            ref=f"project-{'archive' if archiving else 'purge'}:{pid}",
                            open=f"#open=projects&id={pid}" if archiving else "#open=trash")
    except Exception:
        logger.debug("project files failure notice not sent", exc_info=True)


def purge_needs_you(owner: str):
    """Needs-you provider: projects whose files could not be kept: an archive that failed (still active) or a
    delete for good that failed (in the Trash). Dismiss = forget the failure; the next try reports again."""
    from core.database import Project
    items = []
    db = _db()
    try:
        for row in _query(db, _owner(owner)).filter(Project.status.in_((ACTIVE, TRASHED))).all():
            state = loads_or(row.state, {})
            failed = state.get("purge_failed" if row.status == TRASHED else "archive_failed")
            if not isinstance(failed, dict):
                continue
            if row.status == TRASHED:
                title, link = f"{row.name}: not deleted", {"kind": "trash", "source": "projects"}
            else:
                title, link = f"{row.name}: not archived", {"kind": "project", "project_id": row.id, "tab": "overview"}
            items.append({"id": row.id, "title": title, "detail": failed.get("why") or "", "at": failed.get("at"),
                          "link": link})
    finally:
        db.close()
    return len(items), items


def purge_needs_you_dismiss(owner: str, pid: str) -> bool:
    db = _db()
    try:
        _row(db, owner, pid, statuses=(ACTIVE, TRASHED))
    except ProjectError:
        return False
    finally:
        db.close()
    _state_update(pid, {}, drop=("purge_failed", "archive_failed"))
    return True


def purge_sort_view(owner: Optional[str], pid: str) -> Dict[str, Any]:
    """Archive / delete dialogs: the files sorted with the stored plan, the group names, where things go;
    ``kept`` = an earlier archive kept them (a delete keeps only what changed since)."""
    from src.integrations import forge
    from src.projects import purge_sort, spot as project_spot
    db = _db()
    try:
        row = _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED, TRASHED))
        state = loads_or(row.state, {})
        plan, memo = state.get("purge_plan"), state.get("purge_memo") or {}
    finally:
        db.close()
    kept = any(memo.get(k) for k in ("code", "wiki", "zipped")) if isinstance(memo, dict) else False
    items = purge_sort.apply_plan(purge_sort.sort_folder(files_now(pid)), plan)
    try:
        spot = project_spot.spot_path(owner, pid, create=False)
    except Exception:
        spot = ""
    archive = purge_sort.archive_folder()
    try:
        archive_rel = archive.relative_to(workspace_base().parent).as_posix()
    except ValueError:
        archive_rel = str(archive)
    return {"items": items, "groups": [{"key": k, "label": C.PROJECT_PURGE_GROUP_LABELS[k]}
                                       for k in C.PROJECT_PURGE_GROUPS],
            "wiki": f"{spot}/{C.PROJECT_PURGE_WIKI_SUBFOLDER}" if spot else "", "archive": archive_rel,
            "forge": bool(forge.forge_url()), "kept": kept}


def set_purge_plan(owner: Optional[str], pid: str, plan: Any) -> Dict[str, Any]:
    from src.projects import purge_sort
    try:
        clean = purge_sort.clean_plan(plan)
    except purge_sort.PurgeSortError as exc:
        raise ProjectError(str(exc))
    db = _db()
    try:
        _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED, TRASHED))
    finally:
        db.close()
    _state_update(pid, {"purge_plan": clean})
    return {"plan": clean}


def _purge_row(db, row, *, keep: Optional[Dict[str, Any]] = None) -> bool:
    """Delete trashed project's chats and row in one transaction (busy database: retried with backoff; still
    busy = nothing deleted), then its folder, page and atoms."""
    from core.database import Project
    from src.data import lifecycle, trash
    owner, pid = row.owner or None, row.id
    sids = [s.id for s in _chat_rows(db, pid)]
    db.close()
    lifecycle.on_project_purge(owner, pid)
    after = trash.chats_deleting(sids)

    def _commit() -> bool:
        tx = _db()
        try:
            trash.delete_chat_rows(tx, sids)
            tx.query(Project).filter(Project.id == pid).delete(synchronize_session=False)
            tx.commit()
            return True
        except Exception:
            tx.rollback()
            raise
        finally:
            tx.close()

    if not trash.retry_busy(_commit):
        return False
    trash.chats_deleted(owner or "", sids, after)
    _remove_dirs(pid)
    _purge_knowledge(owner, pid, keep or {})
    try:
        from src.sandbox import python_packages
        python_packages.forget_scope("project", pid)
    except Exception as exc:
        logger.warning("Project purge: venv of %s not removed: %s", pid, exc)
    return True


def _purge_knowledge(owner: Optional[str], pid: str, keep: Optional[Dict[str, Any]] = None) -> None:
    """Purged project: its wiki folder stays where the delete left it (the page loses ``project:`` and becomes an
    ordinary folder note marked ``former_project``: a new same-name project takes a fresh folder; it keeps the
    project's tags, repo and code places, ``keep``); its scoped atoms go to Memory Trash."""
    from src.vault import history as vault_history, library, store as vs, trust as vault_trust
    try:
        rel = library.project_pages(owner).get(pid) if vs.enabled() else None
        if rel:
            props: Dict[str, Any] = {C.PROJECT_FORMER_KEY: pid, **(keep or {})}
            if props.get("tags"):
                have = (library._page_fm(owner, rel) or {}).get("tags") or []
                have = [have] if isinstance(have, str) else list(have)
                seen = {str(h).lower() for h in have}
                props["tags"] = have + [t for t in props["tags"] if t.lower() not in seen]
            with vault_history.actor("system", reason="project purged", trust=vault_trust.APP):
                library.set_props(owner, rel, props, remove=["project"])
    except Exception as exc:
        logger.warning("Project purge: page of %s not released: %s", pid, exc)
    try:
        from src.memory import trash as memory_trash
        memory_trash.trash_scope(owner, f"project:{pid}")
    except Exception as exc:
        logger.warning("Project purge: atoms of %s not binned: %s", pid, exc)
    try:
        from src.projects import nav
        nav.forget_project(owner, pid)
    except Exception as exc:
        logger.warning("Project purge: links to %s not removed: %s", pid, exc)


_PURGING: Dict[str, threading.Lock] = {}


def _sort_lock(pid: str) -> threading.Lock:
    with _LOCK:
        return _PURGING.setdefault(pid, threading.Lock())


def trash_purge(owner: Optional[str], pid: str) -> None:
    """Delete forever (button, Empty Trash, auto-purge): its files sorted first (purge_sort; what the archive
    kept is reused), then the rest. A second purge of the same project while one runs: TrashError 409."""
    from src.data.trash import TrashError
    lock = _sort_lock(pid)
    if not lock.acquire(blocking=False):
        raise TrashError("This project is being deleted already.", 409)
    try:
        _trash_purge(owner, pid)
    finally:
        lock.release()


def _trash_purge(owner: Optional[str], pid: str) -> None:
    from src.data.trash import TrashError
    db = _db()
    try:
        try:
            row = _row(db, owner, pid, statuses=(TRASHED,))
        except ProjectError:
            raise TrashError("Project not found in the Trash.", 404)
        keep = _sort_files(db, row)
        if not _purge_row(db, row, keep=keep):
            raise TrashError("The project could not be deleted (database busy); nothing was deleted. Try again.",
                             503)
    finally:
        db.close()


def _file_token(item_id: str) -> Tuple[str, str]:
    pid, _, token = str(item_id or "").partition(".")
    if not valid_id(pid) or not re.match(r"^[0-9a-f]{12}$", token):
        from src.data.trash import TrashError
        raise TrashError("File not found in the Trash.", 404)
    return pid, token


def files_trash_list(owner: Optional[str], limit: Optional[int] = None) -> List[Dict[str, Any]]:
    from core.database import Project
    db = _db()
    try:
        rows = _query(db, _owner(owner)).filter(Project.status != TRASHED).all()
    finally:
        db.close()
    out = []
    for row in rows:
        d = _trash_dir(row.id)
        if not d.is_dir():
            continue
        for slot in d.iterdir():
            meta = loads_or((slot / "meta.json").read_text(encoding="utf-8"), {}) if (slot / "meta.json").is_file() else {}
            if not meta or not (slot / "blob").is_file():
                continue
            out.append({"id": f"{row.id}.{slot.name}", "title": os.path.basename(meta.get("path") or "file"),
                        "detail": f"File in project {row.name}",
                        "deleted_at": (meta.get("deleted_at") or "").replace("Z", "+00:00") or None})
    out.sort(key=lambda i: i.get("deleted_at") or "", reverse=True)
    return out[:limit] if limit is not None else out


def _file_slot(owner: Optional[str], item_id: str) -> Tuple[str, Path, Dict[str, Any]]:
    from src.data.trash import TrashError
    pid, token = _file_token(item_id)
    db = _db()
    try:
        try:
            _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
        except ProjectError:
            raise TrashError("File not found in the Trash.", 404)
    finally:
        db.close()
    slot = _trash_dir(pid) / token
    if not (slot / "blob").is_file():
        raise TrashError("File not found in the Trash.", 404)
    return pid, slot, loads_or((slot / "meta.json").read_text(encoding="utf-8"), {})


def files_trash_restore(owner: Optional[str], item_id: str) -> Dict[str, Any]:
    from src.data.trash import TrashError
    pid, slot, meta = _file_slot(owner, item_id)
    db = _db()
    try:
        row = _row(db, owner, pid)
        if row.status != ACTIVE:
            raise TrashError("Restore the project first.", 409)
    finally:
        db.close()
    with _LOCK:
        dest, rel = resolve_file(pid, meta.get("path") or "restored", must_exist=False)
        dest = _unique(dest)
        fd = _dir_fd(pid, _parent_parts(pid, dest), create=True)
        try:
            with open(slot / "blob", "rb") as fh:
                _install(fd, dest.name, fh)
        except OSError:
            raise TrashError("The file could not be put back.", 500)
        finally:
            os.close(fd)
        shutil.rmtree(slot, ignore_errors=True)
    touch(pid)
    return {"path": dest.relative_to(files_dir(pid)).as_posix(), "project_id": pid}


def files_trash_purge(owner: Optional[str], item_id: str) -> None:
    _pid, slot, _meta = _file_slot(owner, item_id)
    shutil.rmtree(slot, ignore_errors=True)


# ── wiki ──────────────────────────────────────────────────────────────────

def file_to_wiki(owner: Optional[str], pid: str, rel: Any, session_id: Optional[str] = None) -> Dict[str, Any]:
    """Copy project file into wiki: text -> page; other files -> ``Attachments/``."""
    from src.vault import editor as vault_editor, history as vault_history, trust as vault_trust
    from src.vault import store as vs
    from src.vault.store import VaultError
    if not vs.enabled():
        raise ProjectError("The wiki is off.", 409)
    db = _db()
    try:
        row = _row(db, owner, pid, statuses=(ACTIVE, ARCHIVED))
        name = row.name
    finally:
        db.close()
    path, rel = resolve_file(pid, rel)
    from src.projects import spot as project_spot
    folder = project_spot.ensure_spot(owner, pid, name)
    if not folder:
        raise ProjectError("The project has no wiki folder.", 409)
    props = {"source": "project", "project": pid, "created": _iso(_now())}
    if session_id:
        props["session"] = session_id
    stem = vs.safe_filename(path.stem) or "file"
    try:
        # agent-writable files filed untrusted until user edits page.
        who = vault_history.actor("agent", session=session_id, reason="project") if session_id \
            else vault_history.actor("user", reason="project", trust=vault_trust.GENERATED)
        with who:
            if file_kind(path.name) == "text" and path.stat().st_size <= C.PROJECT_MAIN_MAX_CHARS:
                body = path.read_text(encoding="utf-8", errors="replace")
                if path.suffix.lower() not in (".md", ".markdown", ".txt"):
                    lang = path.suffix.lower().lstrip(".")
                    body = f"```{lang}\n{body}\n```\n"
                page = vault_editor.create_page(owner or None, folder, stem, body, props)
            else:
                root = vs.owner_root(owner or None, create=True)
                att = vs.confine(root, vs.media_folder())
                att.mkdir(parents=True, exist_ok=True)
                dest = vs._unique(att / f"{stem}{path.suffix.lower()}")
                shutil.copyfile(path, dest)
                link = f"![[{dest.name}]]" if file_kind(path.name) == "image" else f"[[{dest.name}]]"
                page = vault_editor.create_page(owner or None, folder, stem,
                                                f"From project {name}: `{rel}`\n\n{link}\n", props)
    except VaultError as exc:
        raise ProjectError(str(exc), 409)
    return {"page": {"id": page.get("id"), "path": page.get("path")}}


# ── agent: workspace and context ──────────────────────────────────────────

def workspace_for_session(session_id: Optional[str], owner: Optional[str] = None) -> Tuple[Optional[str], str]:
    """(chat's project workspace or None, status or "")."""
    info = project_of_session(session_id, owner)
    if info is None:
        return None, ""
    if info["status"] != ACTIVE:
        return None, info["status"]
    return os.path.realpath(str(files_dir(info["id"], create=True))), ACTIVE


def require_open_chat(session_id: Optional[str], owner: Optional[str] = None) -> None:
    """409 when chat's project archived or trashed; non-project chats pass."""
    info = project_of_session(session_id, owner)
    if info is not None and info["status"] != ACTIVE:
        raise ProjectError("This chat's project is archived. Restore the project to continue.", 409)


def project_for_workspace(workspace: Optional[str]) -> Optional[str]:
    """Project id when ``workspace`` is a project files folder."""
    if not workspace:
        return None
    try:
        real = Path(os.path.realpath(str(workspace)))
        base = Path(os.path.realpath(str(workspace_base())))
    except (OSError, ValueError):
        return None
    if real.parent != base or not valid_id(real.name):
        return None
    return real.name


def bound_project_dir(workspace: Optional[str], session_id: Optional[str], owner: Optional[str]) -> Optional[str]:
    """Real path of project files folder when turn workspace is exactly own active project's."""
    pid = project_for_workspace(workspace)
    if not pid or not session_id:
        return None
    info = project_of_session(session_id, owner)
    if info is None or info["id"] != pid or info["status"] != ACTIVE:
        return None
    try:
        folder = files_dir(pid)
    except ProjectError:
        return None
    real = os.path.realpath(str(folder))
    return real if os.path.isdir(real) and not os.path.islink(str(folder)) else None


def agent_folder(pid: str) -> str:
    """Project folder as agent sees it, ``/workspace/Projects/<id>``."""
    try:
        from src.workspace.files import agent_path
        return agent_path(str(files_dir(pid)))
    except Exception:
        return f"{C.WORKSPACE_MOUNT}/{C.PROJECTS_WORKSPACE_FOLDER}/{pid}"


def _project_doc_cap() -> int:
    """Project doc size budget in chat context (0 = auto, fraction of window)."""
    try:
        from src.agent.context.settings import number as _context_number
        fixed = int(_context_number("context_project_doc_chars") or 0)
    except Exception:
        fixed = 0
    if fixed > 0:
        return fixed
    from src.tools.budget import active_window
    window = active_window()
    if window <= 0:
        return C.PROJECT_CONTEXT_MIN_CHARS
    share = int(window * C.TOOL_BUDGET_CHARS_PER_TOKEN * C.PROJECT_CONTEXT_WINDOW_FRACTION)
    return max(C.PROJECT_CONTEXT_MIN_CHARS, min(share, C.PROJECT_CONTEXT_MAX_CHARS))


def context_text(workspace: Optional[str]) -> Optional[Tuple[str, str]]:
    """Project context for agent turn: (app lines: trusted, sent as a system row; page / file text: guarded)."""
    from core.database import Project
    pid = project_for_workspace(workspace)
    if not pid:
        return None
    db = _db()
    try:
        row = db.get(Project, pid)
        if row is None:
            return None
        name, n_chats, owner = row.name, len(_chat_rows(db, pid)), row.owner
        code_raw = getattr(row, "code", None)
        sections_raw = getattr(row, "sections", None)
        tags = _nav(row)["tags"]
    finally:
        db.close()
    state = _state(owner or None, pid, name)
    main = read_main(pid)["content"]
    main_cap = _project_doc_cap()
    where = agent_folder(pid)
    if len(main) > main_cap:
        main = main[:main_cap] + f"\n[... cut; read {where}/{C.PROJECT_MAIN_DOC_NAME} for the rest]"
    goals, progress = state["goals"].strip(), state["log"].strip()
    if len(goals) > main_cap:
        goals = goals[:main_cap] + "\n[... cut; read the project page for the rest]"
    if len(progress) > main_cap:
        progress = progress[-main_cap:]
    files = list_files(pid)
    log_rel = state.get("log_path") or "Log.md"
    app = [f"Project: {name} (id {pid}); {n_chats} chat{'s' if n_chats != 1 else ''} share it.",
           f"Your folder: {where}/ (the project's, shared by all its chats; relative paths and the shell "
           f"start there; uploads in {C.WORKSPACE_UPLOADS_FOLDER}/). {C.WORKSPACE_MOUNT}/{C.SHARED_WORKSPACE_FOLDER}/ "
           "is for every chat. Another chat's or project's folder: add reason=...; it is reviewed.",
           (f"Wiki folder {state['spot']}/ (its notes, reports, parts pages): project page {state['path']} "
            f"(write_wiki; Goals also manage_project update_main), history {log_rel} (manage_project log)."
            if state.get("path") and state.get("spot") else "Wiki is off: no project page or Log."),
           *_nav_lines(owner, pid, tags),
           *_code_lines(owner, pid, code_raw),
           *_section_lines(owner, pid, sections_raw, code_raw),
           *_format_lines(owner, pid)]
    pages = [*([f"About: {' '.join(state['summary'].split())}"] if state.get("summary") else []),
             # Live status lines, read from the page each turn (never a stale summary)
             *([f"Now: {state['status']}"] if state.get("status") else []),
             *([f"Plan (lead): {plan_line}"] if (plan_line := _plan_line(owner, pid)) else []),
             "Goals:", goals or "(none yet)",
             f"Log (newest {C.PROJECT_LOG_CONTEXT_LINES}; older in {log_rel}):",
             progress or "(none yet)",
             f"Workspace notes {where}/{C.PROJECT_MAIN_DOC_NAME}:",
             "---", main.strip() or "(empty)", "---",
             f"Files in {where} ({len(files)}):"]
    for f in files[:C.PROJECT_CONTEXT_MAX_FILES]:
        pages.append(f"- {f['path']} ({f['kind']}, {f['size']} bytes)")
    if len(files) > C.PROJECT_CONTEXT_MAX_FILES:
        pages.append(f"- ... {len(files) - C.PROJECT_CONTEXT_MAX_FILES} more (use ls / glob)")
    return "\n".join(app), "\n".join(pages)


def _nav_lines(owner: Optional[str], pid: str, tags: List[str]) -> List[str]:
    """"Tags: ... · Linked: ..." ([] when neither)."""
    try:
        from src.projects import nav as project_nav
        links = project_nav.links_of(owner or None, pid)
    except Exception:
        logger.debug("project links not read", exc_info=True)
        links = []
    bits = ([f"Tags: {', '.join(tags)}"] if tags else []) + \
        ([("Linked: " + ", ".join(f"{ln['kind']} {ln['name']} ({ln['id']})" for ln in links))] if links else [])
    return [" · ".join(bits)] if bits else []


def _format_lines(owner: Optional[str], pid: str) -> List[str]:
    try:
        from src.vault import formats as vault_formats
        return vault_formats.project_context_lines(owner or None, pid)
    except Exception:
        logger.debug("project formats skipped", exc_info=True)
        return []


def _section_lines(owner: Optional[str], pid: str, raw: Any, code_raw: Any) -> List[str]:
    try:
        from src.projects import sections as project_sections
        return project_sections.context_lines(owner or None, pid, raw, code_raw)
    except Exception:
        logger.debug("project sections block skipped", exc_info=True)
        return []


def _code_lines(owner: Optional[str], pid: str, raw: Any) -> List[str]:
    if not raw:
        return []
    try:
        from src.projects import code as project_code
        return project_code.context_lines(owner or None, pid, raw)
    except Exception:
        logger.debug("project code block skipped", exc_info=True)
        return []


# ── data lifecycle ────────────────────────────────────────────────────────

def purge_owner(owner: str) -> int:
    """User delete: user's projects (rows, folders); chats go with user's chats."""
    from core.database import Project
    owner = _owner(owner)
    if not owner:
        return 0
    db = _db()
    try:
        rows = db.query(Project).filter(Project.owner == owner).all()
        for row in rows:
            db.delete(row)
            _remove_dirs(row.id)
        db.commit()
        return len(rows)
    finally:
        db.close()


def mime_of(path: Path) -> str:
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"
