"""Trash for research reports. Owner ``""`` / None = single-user."""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_ID_RE = re.compile(r"^[a-zA-Z0-9-]{1,128}$")


class ResearchTrashError(Exception):
    def __init__(self, message: str, status: int = 404):
        super().__init__(message)
        self.status = status


def _dirs(root=None) -> tuple[Path, Path]:
    """(reports dir, trash dir); ``root`` puts trash at ``root/.trash``."""
    from src import constants
    if root is not None:
        return Path(root), Path(root) / Path(constants.RESEARCH_TRASH_DIR).name
    return Path(constants.DEEP_RESEARCH_DIR), Path(constants.RESEARCH_TRASH_DIR)


def _plain_file(path: Path, parent: Path) -> bool:
    """Regular file directly in ``parent``: no symlink, nothing outside."""
    try:
        return (path.is_file() and not path.is_symlink()
                and path.resolve().parent == parent.resolve())
    except OSError:
        return False


def _check_id(rid: str) -> str:
    rid = str(rid or "")
    if not _ID_RE.fullmatch(rid):
        raise ResearchTrashError("Research not found.", 404)
    return rid


def _load(path: Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _owns(data: Dict[str, Any], owner: Optional[str]) -> bool:
    from core.owner_identity import owns
    return owns(data.get("owner"), owner, empty="all")


def _write(path: Path, data: Dict[str, Any]) -> None:
    from core.atomic_io import atomic_write_json
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(str(path), data)


def load_report(owner: Optional[str], rid: str, root=None) -> Optional[Dict[str, Any]]:
    """owner's live report, else None (missing / foreign: same answer)."""
    if not _ID_RE.fullmatch(str(rid or "")):
        return None
    root, _bin = _dirs(root)
    path = root / f"{rid}.json"
    data = _load(path) if _plain_file(path, root) else None
    return data if data is not None and _owns(data, owner) else None


def list_reports(owner: Optional[str], root=None) -> List[tuple[str, Dict[str, Any]]]:
    """(id, data) of owner's live reports."""
    root, _bin = _dirs(root)
    out = []
    if root.is_dir():
        for path in root.glob("*.json"):
            if not _ID_RE.fullmatch(path.stem) or not _plain_file(path, root):
                continue
            data = _load(path)
            if data is not None and _owns(data, owner):
                out.append((path.stem, data))
    return out


def trash_report(owner: Optional[str], rid: str, root=None) -> Dict[str, Any]:
    """Move report to Trash. ResearchTrashError(404) if missing or foreign (no existence leak)."""
    rid = _check_id(rid)
    root, bin_dir = _dirs(root)
    src = root / f"{rid}.json"
    data = _load(src) if _plain_file(src, root) else None
    if data is None or not _owns(data, owner):
        raise ResearchTrashError("Research not found.", 404)
    data["trashed_at"] = time.time()
    _write(bin_dir / f"{rid}.json", data)
    os.unlink(src)
    return {"id": rid, "title": data.get("query") or "Research"}


def _trashed(owner: Optional[str], rid: str, root=None) -> tuple[Path, Dict[str, Any]]:
    rid = _check_id(rid)
    _root, bin_dir = _dirs(root)
    path = bin_dir / f"{rid}.json"
    data = _load(path) if _plain_file(path, bin_dir) else None
    if data is None or not _owns(data, owner):
        raise ResearchTrashError("Research not found in the Trash.", 404)
    return path, data


def list_trashed(owner: Optional[str], limit: Optional[int] = None, root=None) -> List[Dict[str, Any]]:
    """Owner's trashed reports, newest first: {id, title, sources, trashed_at}."""
    _root, bin_dir = _dirs(root)
    out = []
    if bin_dir.is_dir():
        for path in bin_dir.glob("*.json"):
            data = _load(path) if _plain_file(path, bin_dir) else None
            if data is None or not _owns(data, owner) or not _ID_RE.fullmatch(path.stem):
                continue
            out.append({"id": path.stem, "title": data.get("query") or "Research",
                        "sources": len(data.get("sources") or []),
                        "trashed_at": float(data.get("trashed_at") or path.stat().st_mtime)})
    out.sort(key=lambda r: r["trashed_at"], reverse=True)
    return out if limit is None else out[:int(limit)]


def restore(owner: Optional[str], rid: str, root=None) -> Dict[str, Any]:
    path, data = _trashed(owner, rid, root)
    root, _bin = _dirs(root)
    dest = root / f"{path.stem}.json"
    if dest.exists():
        raise ResearchTrashError("A report with this id exists again; delete it first.", 409)
    data.pop("trashed_at", None)
    _write(dest, data)
    os.unlink(path)
    return {"id": path.stem}


def purge(owner: Optional[str], rid: str, root=None) -> None:
    """Deleted for good; notification entries and Activity events that open it go too."""
    path, _data = _trashed(owner, rid, root)
    os.unlink(path)
    try:
        from core import activity_log
        from src.notify import feed
        feed.forget_research(path.stem)
        activity_log.forget_links(f"#research-{path.stem}", f"#open=research:{path.stem}")
    except Exception:
        logger.debug("research purge: notification entries not dropped", exc_info=True)
