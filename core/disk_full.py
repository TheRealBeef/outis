"""Full disk answers 507 with clear message."""
from __future__ import annotations

import errno
import logging
import sqlite3

logger = logging.getLogger(__name__)

MESSAGE = ("The server's disk is full, so this was not saved. The previous version is kept. "
           "Free some space (old backups, the gallery, model files) and try again.")


def is_disk_full(exc: BaseException) -> bool:
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT):
            return True
        if isinstance(exc, sqlite3.OperationalError) and "disk is full" in str(exc).lower():
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def message_for(exc: BaseException) -> str:
    """``MESSAGE`` for full disk, else exception text."""
    return MESSAGE if is_disk_full(exc) else (str(exc) or exc.__class__.__name__)


def install(app) -> None:
    """Answer full disk with 507, not bare 500."""
    from fastapi import Request
    from fastapi.responses import JSONResponse

    async def _handler(request: Request, exc: Exception):
        if not is_disk_full(exc):
            raise exc
        logger.error("Disk full while handling %s %s: %s", request.method, request.url.path, exc)
        return JSONResponse(status_code=507, content={"error": "DISK_FULL", "detail": MESSAGE})

    app.add_exception_handler(OSError, _handler)
    app.add_exception_handler(sqlite3.OperationalError, _handler)
    try:
        from sqlalchemy.exc import OperationalError as SAOperationalError
    except ImportError:
        return
    app.add_exception_handler(SAOperationalError, _handler)
