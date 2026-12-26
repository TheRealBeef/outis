"""Health checks: readiness (``GET /api/ready``), SQLite storage. Service probes: src/app/service_health.py.

Storage: only real corruption fails readiness; busy / locked = "unknown", retried.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import os
import socket
import sqlite3
import ssl
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote, urlparse

from core import hooks
from src.constants import (
    SQLITE_WAL_RESET_BUG_RANGE, STORAGE_HEALTH_MAX_BYTES, STORAGE_HEALTH_RETRIES,
    STORAGE_HEALTH_RETRY_SECONDS,
)

logger = logging.getLogger(__name__)


def check_readiness() -> Dict[str, object]:
    """Readiness report (JSON-serialisable).
    ``ready`` only when database and data_dir pass (+ tool index if ``OUTIS_REQUIRE_TOOL_INDEX_READY=1``).
    """
    from src.constants import APP_VERSION, DATA_DIR
    from core.database import DATABASE_URL, engine
    from sqlalchemy import text as sql_text

    checks: Dict[str, Dict[str, object]] = {}

    try:
        with engine.connect() as conn:
            conn.execute(sql_text("SELECT 1"))
        checks["database"] = {"ok": True}
    except Exception as e:
        logger.warning("Readiness database check failed: %s", e)
        checks["database"] = {"ok": False, "error_type": type(e).__name__}

    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        probe = os.path.join(DATA_DIR, f".ready_probe_{uuid.uuid4().hex}")
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
        checks["data_dir"] = {"ok": True, "path": DATA_DIR}
    except Exception as e:
        logger.warning("Readiness data_dir check failed: %s", e)
        checks["data_dir"] = {"ok": False, "error_type": type(e).__name__}

    local_first = (
        DATABASE_URL.startswith("sqlite")
        or "localhost" in DATABASE_URL
        or "127.0.0.1" in DATABASE_URL
    )
    checks["local_first"] = {"ok": True, "local": local_first}

    require_tool_index = str(
        os.environ.get("OUTIS_REQUIRE_TOOL_INDEX_READY", "")
    ).strip().lower() in {"1", "true", "yes", "on"}
    try:
        probe = next(iter(hooks.callbacks("readiness.tool_index")), None)
        if probe is None:
            raise LookupError("no tool index probe")
        tool_index = probe()
    except Exception as e:
        tool_index = {
            "state": "unavailable",
            "ready": False,
            "error_type": type(e).__name__,
            "prewarm_enabled": False,
        }
    tool_index["ok"] = bool(tool_index.get("ready"))
    tool_index["critical"] = require_tool_index
    checks["tool_index"] = tool_index

    try:
        storage = storage_status()
    except Exception as e:
        storage = {"state": "unavailable", "damaged": False, "error_type": type(e).__name__}
    storage["ok"] = not storage.get("damaged")
    if storage.get("damaged"):
        storage["message"] = "storage damaged"
    checks["storage"] = storage

    critical_names = ["database", "data_dir", "storage"]
    if require_tool_index:
        critical_names.append("tool_index")
    ready = all(bool(checks[name].get("ok")) for name in critical_names)
    return {
        "ready": ready,
        "version": APP_VERSION,
        "checks": checks,
        "timestamp": datetime.utcnow().isoformat(),
    }


_STORAGE_LOCK = threading.Lock()
_STORAGE_STATE: dict = {"state": "pending", "damaged": False}
_CORRUPTION_WORDS = ("malformed", "not a database", "corrupt")


def _version_tuple(text: str) -> tuple[int, ...]:
    parts = []
    for piece in str(text or "").split("."):
        try:
            parts.append(int(piece))
        except ValueError:
            break
    return tuple(parts)


def wal_reset_bug(version: str | None = None) -> bool:
    v = _version_tuple(version or sqlite3.sqlite_version)
    low, high = SQLITE_WAL_RESET_BUG_RANGE
    return bool(v) and low <= v <= high


def _db_path(url: str) -> str | None:
    if not str(url or "").startswith("sqlite"):
        return None
    path = url.split("///", 1)[1] if "///" in url else ""
    path = path.split("?", 1)[0]
    if not path or path == ":memory:" or path.startswith("file::memory:"):
        return None
    return path


def check_storage(url: str | None = None, *, _attempt: int = 1) -> dict:
    """Run check now; returns and stores result. Off event loop (reads DB file)."""
    if url is None:
        from core.database import DATABASE_URL
        url = DATABASE_URL
    path = _db_path(url)
    result: dict = {"checked_at": time.time(), "sqlite_version": sqlite3.sqlite_version,
                    "wal_reset_bug": wal_reset_bug()}
    if path is None:
        result.update(state="skipped", damaged=False, reason="not a SQLite file database")
    else:
        started = time.monotonic()
        try:
            size = os.path.getsize(path)
        except OSError:
            size = None
        try:
            conn = sqlite3.connect(f"file:{quote(path)}?mode=ro", uri=True, timeout=30)
            try:
                journal = (conn.execute("PRAGMA journal_mode").fetchone() or [""])[0]
                if size is not None and size > STORAGE_HEALTH_MAX_BYTES:
                    rows = None
                else:
                    rows = [r[0] for r in conn.execute("PRAGMA quick_check").fetchall()]
            finally:
                conn.close()
            if rows is None:
                result.update(state="skipped", damaged=False, journal_mode=str(journal).lower(),
                              reason=f"database is {size} bytes; full check skipped")
            else:
                ok = rows == ["ok"]
                result.update(state="ok" if ok else "damaged", damaged=not ok,
                              journal_mode=str(journal).lower(),
                              problems=[] if ok else [str(r)[:300] for r in rows[:20]],
                              seconds=round(time.monotonic() - started, 2))
        except sqlite3.DatabaseError as exc:
            text = str(exc)
            if any(word in text.lower() for word in _CORRUPTION_WORDS):
                result.update(state="damaged", damaged=True, problems=[text[:300]])
            else:
                # Locked / busy / can't open: not damage.
                result.update(state="unknown", damaged=False, error=text[:300], attempt=_attempt)
        except Exception as exc:  # report, don't claim damage
            result.update(state="error", damaged=False, error=str(exc)[:300])
    with _STORAGE_LOCK:
        _STORAGE_STATE.clear()
        _STORAGE_STATE.update(result)
    if result.get("damaged"):
        logger.error("Storage damaged: SQLite quick_check failed for %s: %s",
                     path, "; ".join(result.get("problems") or []))
    elif result.get("state") == "unknown":
        logger.warning("SQLite health check could not run (%s); trying again later", result.get("error"))
        if _attempt < STORAGE_HEALTH_RETRIES:
            timer = threading.Timer(STORAGE_HEALTH_RETRY_SECONDS, check_storage, args=(url,),
                                    kwargs={"_attempt": _attempt + 1})
            timer.daemon = True
            timer.start()
    elif result.get("journal_mode") not in ("wal", None):
        logger.warning("SQLite journal mode is %s, expected wal", result.get("journal_mode"))
    if result.get("wal_reset_bug"):
        logger.warning("SQLite %s has the WAL-reset corruption bug (fixed in 3.44.1); "
                       "upgrade SQLite/Python to avoid database damage", sqlite3.sqlite_version)
    return dict(result)


def storage_status() -> dict:
    with _STORAGE_LOCK:
        return dict(_STORAGE_STATE)


def storage_damaged() -> bool:
    with _STORAGE_LOCK:
        return bool(_STORAGE_STATE.get("damaged"))
