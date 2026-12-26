"""One process per data dir runs background loops."""
from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)
_HELD: dict = {}


def acquire_background_lock(path: str | None = None) -> bool:
    """True when this process holds the lock."""
    if _HELD.get("fh") is not None:
        return True
    from src.constants import BACKGROUND_LOCK_FILE
    path = path or BACKGROUND_LOCK_FILE
    try:
        import fcntl
    except ImportError:
        return True
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        fh = open(path, "a+")
    except OSError as exc:
        logger.warning("Background lock %s not available (%s); running the loops anyway", path, exc)
        return True
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        logger.warning(
            "Another Outis process holds %s: this process skips the scheduler and TickTick "
            "sync. Outis supports one uvicorn worker per data dir.", path)
        return False
    _HELD["fh"] = fh
    return True


def release_background_lock() -> None:
    fh = _HELD.pop("fh", None)
    if fh is None:
        return
    try:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass
    try:
        fh.close()
    except Exception:
        pass
