"""Scheduled backups ("Data Backup" automation, action ``data_backup``).

Admin only, no model. Zip verified after write, oldest pruned to ``keep``.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)

ACTION = "data_backup"
PASSPHRASE_MIN = 8
PASSPHRASE_MAX = 1024


class FolderMissing(RuntimeError):
    """Configured backup folder missing."""


def _c():
    from src import constants
    return constants


# ── options ───────────────────────────────────────────────────────────────

def _defaults() -> Dict[str, Any]:
    return {"folder": "", "keep": int(_c().DATA_BACKUPS_KEEP), "max_gb": 0, "include_vectors": False, "passphrase": ""}


def load_config() -> Dict[str, Any]:
    out = _defaults()
    try:
        with open(_c().DATA_BACKUP_CONFIG_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return out
    if isinstance(data, dict):
        if isinstance(data.get("folder"), str):
            out["folder"] = data["folder"]
        keep = data.get("keep")
        if isinstance(keep, int) and not isinstance(keep, bool) and 1 <= keep <= _c().DATA_BACKUPS_KEEP_MAX:
            out["keep"] = keep
        cap = data.get("max_gb")
        if isinstance(cap, (int, float)) and not isinstance(cap, bool) and 0 <= cap <= _c().DATA_BACKUPS_MAX_GB_MAX:
            out["max_gb"] = cap
        out["include_vectors"] = data.get("include_vectors") is True
        if isinstance(data.get("passphrase"), str):
            out["passphrase"] = data["passphrase"]
    return out


def _write_config(cfg: Dict[str, Any]) -> None:
    from core.atomic_io import atomic_write_json
    path = _c().DATA_BACKUP_CONFIG_FILE
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, cfg, indent=1, mode=0o600)  # Never umask-readable


def _inside(path: str, root: str) -> bool:
    from core.path_confinement import is_inside
    return is_inside(root, path)


def check_folder(folder: str) -> str:
    """Clean user-typed folder; ValueError with readable reason."""
    c = _c()
    folder = str(folder or "").strip()
    if not folder:
        return ""
    if "\x00" in folder or len(folder) > 1024:
        raise ValueError("That folder name is not valid.")
    if not os.path.isabs(folder):
        raise ValueError("Give the full path of the folder (starting with /).")
    folder = os.path.normpath(folder)
    if os.path.realpath(folder) == os.path.realpath(c.BACKUPS_DIR):
        return ""
    if os.path.realpath(folder) == os.path.realpath(os.sep):
        raise ValueError("Pick a folder, not the root of the disk.")
    for root, what in ((c.DATA_DIR, "the data folder"), (c.VAULT_DIR, "the wiki folder")):
        if _inside(folder, root) or _inside(root, folder):
            raise ValueError(f"The backup folder must be outside {what} ({root}).")
    # never created here: a missing folder is often an unmounted drive
    if not os.path.isdir(folder):
        raise ValueError(f"The folder {folder} is not there. Create it first (or mount the drive).")
    try:
        probe = os.path.join(folder, f".outis-write-test-{os.getpid()}")
        with open(probe, "wb"):
            pass
        os.remove(probe)
    except OSError as exc:
        raise ValueError(f"Outis can't write to {folder}: {exc.strerror or exc}.")
    return folder


def _folder_changed(typed: str, saved: str) -> bool:
    typed = str(typed or "").strip()
    if not typed or not saved:
        return typed != saved
    return os.path.normpath(typed) != saved


def save_config(*, folder: Optional[str] = None, keep: Any = None, include_vectors: Any = None,
                passphrase: Optional[str] = None, clear_passphrase: bool = False, max_gb: Any = None) -> Dict[str, Any]:
    """Change given options (None = unchanged). Raises ValueError."""
    cfg = load_config()
    if folder is not None and _folder_changed(folder, cfg["folder"]):
        cfg["folder"] = check_folder(folder)
    if keep is not None:
        hi = int(_c().DATA_BACKUPS_KEEP_MAX)
        if isinstance(keep, bool) or not isinstance(keep, int) or not 1 <= keep <= hi:
            raise ValueError(f"Keep must be a whole number from 1 to {hi}.")
        cfg["keep"] = keep
    if max_gb is not None:
        hi = int(_c().DATA_BACKUPS_MAX_GB_MAX)
        if isinstance(max_gb, bool) or not isinstance(max_gb, (int, float)) or not 0 <= max_gb <= hi:
            raise ValueError(f"The size cap must be a number of GB from 0 (no cap) to {hi}.")
        cfg["max_gb"] = max_gb
    if include_vectors is not None:
        if not isinstance(include_vectors, bool):
            raise ValueError("include_vectors must be true or false.")
        cfg["include_vectors"] = include_vectors
    if clear_passphrase:
        cfg["passphrase"] = ""
    elif passphrase:
        if not isinstance(passphrase, str) or not PASSPHRASE_MIN <= len(passphrase) <= PASSPHRASE_MAX:
            raise ValueError(f"The passphrase must be {PASSPHRASE_MIN} to {PASSPHRASE_MAX} characters.")
        from core import secret_storage
        cfg["passphrase"] = secret_storage.encrypt(passphrase)
    _write_config(cfg)
    return public_config(cfg)


def stored_passphrase(cfg: Optional[Dict[str, Any]] = None) -> Optional[str]:
    value = (cfg or load_config()).get("passphrase") or ""
    if not value:
        return None
    try:
        from core import secret_storage
        return secret_storage.decrypt(value) or None
    except Exception:
        logger.warning("The stored backup passphrase can't be read; this backup leaves keys out")
        return None


def full_backup_options(passphrase: Optional[str] = None) -> Dict[str, Any]:
    """Every full backup (manual, pre-reset, scheduled): typed passphrase, else the stored one; vectors option."""
    cfg = load_config()
    return {"passphrase": passphrase or stored_passphrase(cfg), "include_vectors": cfg["include_vectors"]}


def public_config(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = cfg or load_config()
    return {"folder": cfg["folder"], "default_folder": str(_c().BACKUPS_DIR), "keep": cfg["keep"],
            "keep_max": int(_c().DATA_BACKUPS_KEEP_MAX), "include_vectors": cfg["include_vectors"],
            "max_gb": cfg["max_gb"],
            "passphrase_set": bool(cfg.get("passphrase"))}


def folder() -> Path:
    """Backup zip folder. Configured one must exist (else fills data volume)."""
    custom = load_config()["folder"]
    if not custom:
        path = Path(_c().BACKUPS_DIR)
        path.mkdir(parents=True, exist_ok=True)
        return path
    path = Path(custom)
    if not path.is_dir():
        raise FolderMissing(f"The backup folder {custom} is not there (is the drive mounted?). "
                            "Settings > Data > Backups > Advanced > Backup folder.")
    return path


def keep() -> int:
    return int(load_config()["keep"])


def max_bytes() -> int:
    """Total size cap of the backup zips in bytes; 0 = none."""
    return int(float(load_config()["max_gb"]) * 1024 ** 3)


# ── automation ────────────────────────────────────────────────────────────

def run(owner: Optional[str], say: Callable[[str], None] = lambda _m: None) -> Dict[str, Any]:
    """One scheduled backup as data job. Raises on failure so alert goes out."""
    from src.data import archive as data_archive, backups as data_backups, reset as data_reset
    cfg = load_config()
    passphrase = stored_passphrase(cfg)
    box: Dict[str, Any] = {}

    def job(job_say):
        def both(step):
            job_say(step)
            say(step)
        box["result"] = data_reset.make_backup(user=owner, passphrase=passphrase, say=both,
                                               include_vectors=cfg["include_vectors"],
                                               prune_old=False)
        return box["result"]

    status = data_backups.start_job("backup", job, wait=True)
    if "result" not in box:
        err = (status.get("job") or {}).get("error") or "the backup did not finish"
        raise RuntimeError(f"Backup failed: {err}")
    summary = box["result"]
    path = data_backups.path_for(summary["id"])
    say("Checking the backup")
    with data_archive.Archive(str(path)) as arc:
        if not arc.trusted:
            raise RuntimeError(f"Backup {summary['id']} does not verify; it was kept for a look.")
        arc.verify_all()
    data_backups.prune()
    return {**summary, "folder": str(path.parent), "verified": True}


def automation_info(owner: Optional[str]) -> Optional[Dict[str, Any]]:
    """Owner's Data Backup automation, or None."""
    try:
        from core.database import SessionLocal, Automation, AutomationRun
        with SessionLocal() as db:
            automation = (db.query(Automation)
                          .filter(Automation.owner.is_(None) if owner is None else Automation.owner == owner,
                                  Automation.automation_type == "action",
                                  Automation.action == ACTION)
                          .first())
            if automation is None:
                return None
            last = (db.query(AutomationRun).filter(AutomationRun.automation_id == automation.id)
                    .order_by(AutomationRun.started_at.desc()).first())

            def iso(v):
                if v is None or not hasattr(v, "isoformat"):
                    return None
                return v.isoformat() + ("Z" if getattr(v, "tzinfo", None) is None else "")
            return {"id": automation.id, "name": automation.name, "status": automation.status,
                    "next_run": iso(automation.next_run),
                    "schedule": automation.schedule, "scheduled_time": automation.scheduled_time,
                    "cron_expression": automation.cron_expression,
                    "last_run": {"status": last.status, "at": iso(last.started_at),
                                 "error": (last.error or "")[:300]} if last is not None else None}
    except Exception:
        logger.debug("Data Backup automation not read", exc_info=True)
        return None
