"""Files of incognito chats: on a RAM file system, one folder per chat, never in the data folder. Gone with the chat,
a restart, or the machine's power."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import stat
from typing import Any, Optional

logger = logging.getLogger(__name__)
_IN_MEMORY = ("tmpfs", "ramfs")


def base() -> Optional[str]:
    """This install's folder; None where there is no RAM file system."""
    from src.constants import DATA_DIR, PRIVATE_FILES_ROOT
    try:
        with open("/proc/mounts", encoding="utf-8") as fh:
            kinds = {p[1]: p[2] for p in (line.split() for line in fh) if len(p) > 2}
    except OSError:
        return None
    if kinds.get(PRIVATE_FILES_ROOT) not in _IN_MEMORY:
        return None
    key = hashlib.sha256(os.path.realpath(DATA_DIR).encode("utf-8")).hexdigest()[:12]
    return os.path.join(PRIVATE_FILES_ROOT, f"outis-private-{key}")


def _own_dir(path: str) -> bool:
    st = os.lstat(path)
    return stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o077


def folder(session_id: Any, what: str) -> Optional[str]:
    """The chat's folder for ``what``, made when missing; None = nothing may be written."""
    path = base()
    if path is None or not str(session_id or ""):
        return None
    try:
        for part in ("", re.sub(r"[^A-Za-z0-9_-]", "_", str(session_id))[:80], what):
            path = os.path.join(path, part) if part else path
            try:
                os.mkdir(path, 0o700)
            except FileExistsError:
                pass
            if not _own_dir(path):
                logger.warning("private files: %s is not a folder of this user only", path)
                return None
    except OSError as exc:
        logger.warning("private files: no folder (%s)", type(exc).__name__)
        return None
    return path


def folders(what: str) -> list[str]:
    """Every chat's folder for ``what``."""
    path = base()
    if path is None:
        return []
    try:
        chats = sorted(os.listdir(path)) if _own_dir(path) else []
    except OSError:
        return []
    return [p for c in chats if os.path.isdir(p := os.path.join(path, c, what))]


def drop(session_id: Any = None) -> None:
    """One chat's files; without an id everything (app start)."""
    path = base()
    if path is None:
        return
    if session_id is not None:
        path = os.path.join(path, re.sub(r"[^A-Za-z0-9_-]", "_", str(session_id))[:80])
    try:
        if _own_dir(path):
            shutil.rmtree(path, ignore_errors=True)
    except OSError:
        pass
