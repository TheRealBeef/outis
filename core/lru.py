"""Bounded in-memory caches (LRU with optional TTL) and stat-keyed file caches."""
from __future__ import annotations

import copy as _copy
import os
import threading
import time
from collections import OrderedDict
from typing import Any, Callable, Hashable, Iterator, Optional

MISSING = object()


class LRU:
    """Thread-safe LRU, at most ``maxsize`` entries; ``ttl`` seconds (monotonic) per entry when set."""

    def __init__(self, maxsize: int, *, ttl: Optional[float] = None):
        if maxsize < 1:
            raise ValueError("maxsize must be >= 1")
        self.maxsize = int(maxsize)
        self.ttl = ttl
        self._data: "OrderedDict[Hashable, tuple]" = OrderedDict()
        self._lock = threading.RLock()

    def _live(self, key: Hashable, now: float):
        item = self._data.get(key)
        if item is None:
            return None
        if item[0] is not None and item[0] <= now:
            del self._data[key]
            return None
        return item

    def get(self, key: Hashable, default: Any = None) -> Any:
        with self._lock:
            item = self._live(key, time.monotonic())
            if item is None:
                return default
            self._data.move_to_end(key)
            return item[1]

    def put(self, key: Hashable, value: Any, *, ttl: Optional[float] = None) -> Any:
        """Store ``value`` (newest); evicts expired, then oldest past ``maxsize``. Returns ``value``."""
        life = self.ttl if ttl is None else ttl
        now = time.monotonic()
        with self._lock:
            self._data[key] = (now + life if life is not None else None, value)
            self._data.move_to_end(key)
            if len(self._data) > self.maxsize:
                for k in [k for k, (exp, _) in self._data.items() if exp is not None and exp <= now]:
                    del self._data[k]
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)
        return value

    def pop(self, key: Hashable, default: Any = None) -> Any:
        with self._lock:
            item = self._data.pop(key, None)
        return default if item is None else item[1]

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def fresh(self) -> "LRU":
        """New empty cache, same limits (tests swap one in)."""
        return LRU(self.maxsize, ttl=self.ttl)

    def keys(self) -> list:
        with self._lock:
            now = time.monotonic()
            return [k for k, (exp, _) in self._data.items() if exp is None or exp > now]

    def __contains__(self, key: Hashable) -> bool:
        with self._lock:
            return self._live(key, time.monotonic()) is not None

    def __len__(self) -> int:
        return len(self.keys())

    def __iter__(self) -> Iterator:
        return iter(self.keys())


def stat_key(path: str) -> Optional[tuple]:
    """(mtime_ns, size, inode) of ``path``; None when it can't be stat'ed."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


class FileCache:
    """Parsed file contents, re-read when the file's (mtime, size, inode) changes.

    ``get(path, load)``: ``load(path)`` result (deep copy unless ``copy=False``); ``missing()`` when the
    file can't be stat'ed."""

    def __init__(self, *, maxsize: int = 64, copy: bool = True, missing: Callable[[], Any] = dict):
        self._cache = LRU(maxsize)
        self._copy = copy
        self._missing = missing

    def get(self, path: str, load: Callable[[str], Any]) -> Any:
        path = os.fspath(path)
        key = stat_key(path)
        if key is None:
            self._cache.pop(path)
            return self._missing()
        hit = self._cache.get(path)
        if hit is not None and hit[0] == key:
            data = hit[1]
        else:
            data = load(path)
            self._cache.put(path, (key, data))
        return _copy.deepcopy(data) if self._copy else data

    def forget(self, path: Optional[str] = None) -> None:
        if path is None:
            self._cache.clear()
        else:
            self._cache.pop(os.fspath(path))
