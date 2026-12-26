"""Zips in backups folder and single data job.

Jobs (export, backup, import, reset) run one at a time in a thread.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

KINDS = ("backup", "export")
_ID_RE = re.compile(r"^outis-(backup|export)-\d{8}-\d{6}(-\d{1,3})?$")
_UPLOAD_RE = re.compile(r"^[0-9a-f]{32}$")


def _c():
    from src import constants
    return constants


def backups_dir() -> Path:
    """Scheduled backups folder, else BACKUPS_DIR. Raises FolderMissing."""
    from src.data import backup_schedule as data_backup_schedule
    return data_backup_schedule.folder()


def valid_id(backup_id: str) -> bool:
    return bool(_ID_RE.match(str(backup_id or "")))


def path_for(backup_id: str) -> Path:
    from src.data.backup_schedule import FolderMissing
    if not valid_id(backup_id):
        raise FileNotFoundError(backup_id)
    try:
        path = backups_dir() / f"{backup_id}.zip"
    except FolderMissing:
        raise FileNotFoundError(backup_id)
    if not path.is_file() or path.is_symlink():
        raise FileNotFoundError(backup_id)
    return path


def new_path(kind: str) -> Path:
    from src.data.archive import default_name
    base = default_name(kind)[:-4]
    path = backups_dir() / f"{base}.zip"
    n = 1
    while path.exists():
        n += 1
        path = backups_dir() / f"{base}-{n}.zip"
    return path


def _summary(path: Path) -> Optional[Dict[str, Any]]:
    try:
        with zipfile.ZipFile(path) as zf:
            m = json.loads(zf.read("manifest.json").decode("utf-8"))
    except Exception:
        m = {}
    st = path.stat()
    return {"id": path.stem, "kind": m.get("kind") or path.stem.split("-")[1], "size": st.st_size,
            "created_at": m.get("created_at"), "created_by": m.get("created_by") or "",
            "areas": m.get("areas") or [], "secrets": m.get("secrets") or "none",
            "mtime": st.st_mtime}


def list_backups() -> List[Dict[str, Any]]:
    from src.data.backup_schedule import FolderMissing
    out = []
    try:
        found = list(backups_dir().glob("outis-*.zip"))
    except (FolderMissing, OSError):
        return out
    for path in found:
        if path.is_file() and not path.is_symlink() and valid_id(path.stem):
            s = _summary(path)
            if s:
                out.append(s)
    return sorted(out, key=lambda s: s["mtime"], reverse=True)


def pinned() -> List[str]:
    """Backup ids rotation keeps (one-time move backups)."""
    try:
        got = json.loads(Path(_c().BACKUP_PINNED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(x) for x in got if isinstance(x, str)] if isinstance(got, list) else []


def pin(backup_id: str) -> None:
    """``backup_id`` kept by ``prune`` (deleting it by hand still works)."""
    have = pinned()
    if backup_id in have:
        return
    path = Path(_c().BACKUP_PINNED_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(have + [str(backup_id)]), encoding="utf-8")


def prune(keep: Optional[int] = None, max_bytes: Optional[int] = None) -> List[str]:
    """Keep newest ``keep`` zips per kind, then drop the oldest until all fit ``max_bytes`` (0 = no cap; the
    newest zip always stays). Old one-off purge copies go too. Returns removed ids."""
    from src.data import backup_schedule as data_backup_schedule
    keep = int(data_backup_schedule.keep() if keep is None else keep)
    cap = int(data_backup_schedule.max_bytes() if max_bytes is None else max_bytes)
    removed: List[str] = []

    def drop(s: Dict[str, Any]) -> bool:
        try:
            (backups_dir() / f"{s['id']}.zip").unlink()
            removed.append(s["id"])
            return True
        except OSError as exc:
            logger.warning("Could not remove old backup %s: %s", s["id"], exc)
            return False
    by_kind: Dict[str, List[Dict[str, Any]]] = {}
    keep_ids = set(pinned())
    for s in list_backups():
        if s["id"] in keep_ids:
            continue
        by_kind.setdefault(s["kind"], []).append(s)
    for items in by_kind.values():
        for s in items[keep:]:
            drop(s)
    if cap > 0:
        left = [s for s in list_backups() if s["id"] not in keep_ids]
        total = sum(s["size"] for s in left)
        for s in reversed(left[1:]):
            if total <= cap:
                break
            if drop(s):
                total -= s["size"]
    prune_purge_copies()
    return removed


def storage() -> Dict[str, Any]:
    """{"folder", "used" (backup zips), "count", "free" (that disk; None when unknown), "purge_copies"}."""
    import shutil
    from src.data.backup_schedule import FolderMissing
    found = list_backups()
    out: Dict[str, Any] = {"used": sum(s["size"] for s in found), "count": len(found), "free": None,
                           "folder": "", "purge_copies": purge_copies()}
    try:
        folder = backups_dir()
        out["folder"] = str(folder)
        out["free"] = shutil.disk_usage(folder).free
    except (FolderMissing, OSError):
        pass
    return out


_STAMP = re.compile(r"^\d{8}-\d{6}$")


def _purge_root() -> Path:
    return Path(_c().DB_PURGE_BACKUPS_DIR)


def purge_copies() -> List[Dict[str, Any]]:
    """[{id (stamp), size, files, mtime}] newest first."""
    root = _purge_root()
    out = []
    try:
        dirs = [d for d in root.iterdir() if d.is_dir() and not d.is_symlink() and _STAMP.match(d.name)]
    except OSError:
        return out
    for d in dirs:
        files = [f for f in d.rglob("*") if f.is_file() and not f.is_symlink()]
        try:
            out.append({"id": d.name, "size": sum(f.stat().st_size for f in files), "files": len(files),
                        "mtime": d.stat().st_mtime})
        except OSError:
            continue
    return sorted(out, key=lambda x: x["mtime"], reverse=True)


def delete_purge_copy(copy_id: str) -> None:
    import shutil
    if not _STAMP.match(str(copy_id or "")):
        raise FileNotFoundError(copy_id)
    path = _purge_root() / copy_id
    if not path.is_dir() or path.is_symlink():
        raise FileNotFoundError(copy_id)
    shutil.rmtree(path)


def prune_purge_copies(now: Optional[float] = None) -> List[str]:
    """Purge copies older than ``DB_PURGE_COPY_DAYS``."""
    now = time.time() if now is None else now
    limit = int(_c().DB_PURGE_COPY_DAYS) * 86400
    gone = []
    for c in purge_copies():
        if now - c["mtime"] > limit:
            try:
                delete_purge_copy(c["id"])
                gone.append(c["id"])
            except OSError as exc:
                logger.warning("Could not remove old purge copy %s: %s", c["id"], exc)
    return gone


def delete(backup_id: str) -> None:
    path_for(backup_id).unlink()


PART_SUFFIX = ".part"


def drop_partials() -> int:
    from src.data.backup_schedule import FolderMissing
    stale = time.time() - float(_c().DATA_BACKUP_PART_STALE_SECONDS)
    n = 0
    try:
        found = list(backups_dir().glob(f"outis-*.zip*{PART_SUFFIX}"))
    except (FolderMissing, OSError):
        return 0
    for path in found:
        try:
            if path.is_file() and not path.is_symlink() and path.stat().st_mtime < stale:
                path.unlink()
                n += 1
        except OSError:
            continue
    if n:
        logger.info("Removed %d unfinished backup file(s)", n)
    return n


def create(kind: str, *, area_ids, user: Optional[str], passphrase: Optional[str] = None,
           progress: Optional[Callable[[str], None]] = None, include_vectors: bool = False,
           prune_old: bool = True) -> Dict[str, Any]:
    """Write export / backup zip; return summary. ``prune_old``."""
    from src.data import archive as data_archive
    if kind not in KINDS:
        raise ValueError("kind must be backup or export")
    area_ids = list(area_ids)
    data_archive.check_free_space(str(backups_dir()), area_ids)
    drop_partials()
    path = new_path(kind)
    part = path.with_name(f"{path.name}.{secrets.token_hex(6)}{PART_SUFFIX}")
    try:
        data_archive.write_archive(str(part), area_ids=area_ids, user=user, kind=kind,
                                   passphrase=passphrase, progress=progress, include_vectors=include_vectors)
        os.replace(part, path)
    finally:
        try:
            part.unlink()
        except OSError:
            pass
    if prune_old:
        prune()
    return _summary(path) or {"id": path.stem}


# ── uploads ───────────────────────────────────────────────────────────────

def upload_dir() -> Path:
    path = Path(_c().DATA_IMPORT_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def new_upload() -> tuple:
    upload_id = uuid.uuid4().hex
    return upload_id, upload_dir() / f"{upload_id}.zip"


def upload_path(upload_id: str) -> Path:
    if not _UPLOAD_RE.match(str(upload_id or "")):
        raise FileNotFoundError(upload_id)
    path = upload_dir() / f"{upload_id}.zip"
    if not path.is_file():
        raise FileNotFoundError(upload_id)
    return path


def prune_uploads(now: Optional[float] = None) -> int:
    now = time.time() if now is None else now
    ttl = int(_c().DATA_UPLOAD_TTL_SECONDS)
    n = 0
    for path in upload_dir().glob("*.zip"):
        try:
            if now - path.stat().st_mtime > ttl:
                path.unlink()
                n += 1
        except OSError:
            continue
    return n


# ── one job at a time ─────────────────────────────────────────────────────

_job_lock = threading.Lock()
_job: Optional[Dict[str, Any]] = None


class JobBusy(RuntimeError):
    pass


def job_status() -> Dict[str, Any]:
    with _job_lock:
        job = dict(_job) if _job else None
    return {"job": job, "running": bool(job and job["state"] == "running")}


def _set(**fields: Any) -> None:
    with _job_lock:
        if _job is not None:
            _job.update(fields)


def start_job(kind: str, fn: Callable[[Callable[[str], None]], Dict[str, Any]], *,
              wait: bool = False) -> Dict[str, Any]:
    """Run ``fn(progress)`` as data job. ``wait`` runs inline (tests)."""
    global _job
    with _job_lock:
        if _job is not None and _job["state"] == "running":
            raise JobBusy(f"A {_job['kind']} is already running.")
        _job = {"id": uuid.uuid4().hex[:12], "kind": kind, "state": "running", "step": "",
                "started_at": time.time(), "finished_at": None, "result": None, "error": ""}

    def run() -> None:
        try:
            result = fn(lambda step: _set(step=str(step)[:200]))
            _set(state="done", result=result, finished_at=time.time(), step="")
        except Exception as exc:
            from core.disk_full import message_for
            logger.warning("Data %s failed: %s", kind, exc, exc_info=not _is_user_error(exc))
            _set(state="error", error=message_for(exc)[:500], finished_at=time.time())

    if wait:
        run()
    else:
        threading.Thread(target=run, name=f"data-{kind}", daemon=True).start()
    return job_status()


def _is_user_error(exc: Exception) -> bool:
    from src.data.archive import ArchiveError
    from src.data.maintenance import MaintenanceBusy
    from src.data.backup_schedule import FolderMissing
    return isinstance(exc, (ArchiveError, MaintenanceBusy, FolderMissing))
