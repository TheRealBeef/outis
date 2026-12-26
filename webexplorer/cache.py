"""WebExplorer SQLite page cache. Sanitized output only."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from pathlib import Path

_SOURCES = ("sanitize.py", "staticcss.py", "pdfsift.py", "fetcher.py", "access.py", "impersonate.py",
            "render.py", "feed.py")


def _source_fingerprint(here: Path | None = None) -> str:
    """Hash of the modules whose logic shapes cached output."""
    h = hashlib.sha256()
    here = here or Path(__file__).resolve().parent
    for name in _SOURCES:
        try:
            h.update((here / name).read_bytes())
        except OSError:
            h.update(name.encode())
    return h.hexdigest()[:12]


PIPELINE_VERSION = "2026-10-14+" + _source_fingerprint()
PRUNE_EVERY = 200


def _key(*parts) -> str:
    h = hashlib.sha256()
    for p in (PIPELINE_VERSION, *parts):
        h.update(json.dumps(p, sort_keys=True, ensure_ascii=False, default=str).encode())
        h.update(b"\x00")
    return h.hexdigest()


class PageCache:
    def __init__(self, directory: Path | str, ttl: float = 86_400, max_mb: float = 200):
        self.ttl = float(ttl)
        self.max_bytes = float(max_mb) * 1_000_000
        d = Path(directory).expanduser()
        d.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(d, 0o700)
        except OSError:
            pass
        self.path = d / "pages.sqlite3"
        self._lock = threading.Lock()
        self.db = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS page (k TEXT PRIMARY KEY, ts REAL, v TEXT)")
        self.db.commit()
        self.hits = self.misses = 0
        self._puts = 0
        self.prune()

    @staticmethod
    def page_key(url: str, max_chars: int, variant: dict) -> str:
        return _key("page", url, max_chars, variant)

    def get(self, key: str) -> tuple[dict, float] | None:
        """(value, age_seconds), or None when missing or expired."""
        with self._lock:
            row = self.db.execute("SELECT ts, v FROM page WHERE k=?", (key,)).fetchone()
            if row and time.time() - row[0] <= self.ttl:
                self.hits += 1
                return json.loads(row[1]), time.time() - row[0]
            self.misses += 1
            return None

    def put(self, key: str, value: dict) -> None:
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO page (k, ts, v) VALUES (?, ?, ?)",
                            (key, time.time(), json.dumps(value, ensure_ascii=False)))
            self.db.commit()
            self._puts += 1
            due = self._puts % PRUNE_EVERY == 0
        if due:
            self.prune()

    def prune(self) -> None:
        with self._lock:
            now = time.time()
            self.db.execute("DELETE FROM page WHERE ts < ?", (now - self.ttl,))
            self.db.commit()
            self._compact()
            while self._size() > self.max_bytes:
                n = self.db.execute("SELECT COUNT(*) FROM page").fetchone()[0]
                if n <= 1:
                    break
                drop = max(1, n // 4)
                self.db.execute("DELETE FROM page WHERE k IN (SELECT k FROM page ORDER BY ts LIMIT ?)", (drop,))
                self.db.commit()
                self._compact()

    def _compact(self) -> None:
        self.db.execute("VACUUM")
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def _size(self) -> int:
        return sum(p.stat().st_size for p in self.path.parent.glob(self.path.name + "*"))

    def stats(self) -> dict:
        with self._lock:
            n = self.db.execute("SELECT COUNT(*) FROM page").fetchone()[0]
            return {"entries": n, "bytes": self._size(), "hits": self.hits, "misses": self.misses,
                    "ttl_seconds": self.ttl, "max_bytes": int(self.max_bytes)}

    def clear(self) -> int:
        with self._lock:
            n = self.db.execute("SELECT COUNT(*) FROM page").fetchone()[0]
            self.db.execute("DELETE FROM page")
            self.db.commit()
            self._compact()
            return n

    def close(self) -> None:
        with self._lock:
            if self.db is not None:
                self.db.close()
                self.db = None
