"""Vault change detector for the background scan (no dependency).

Linux: inotify through ctypes, one watch per folder; a poll reads the queued events and returns the
changed relative paths, so an idle poll touches no file. Anything it can't vouch for (no inotify, watch
limit reached, queue overflow, a watch lost) returns None and the caller walks every file as before.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import errno
import logging
import os
import struct
import sys
import threading
from typing import Dict, Optional, Set

logger = logging.getLogger(__name__)

IN_MODIFY = 0x00000002
IN_ATTRIB = 0x00000004
IN_CLOSE_WRITE = 0x00000008
IN_MOVED_FROM = 0x00000040
IN_MOVED_TO = 0x00000080
IN_CREATE = 0x00000100
IN_DELETE = 0x00000200
IN_DELETE_SELF = 0x00000400
IN_MOVE_SELF = 0x00000800
IN_Q_OVERFLOW = 0x00004000
IN_IGNORED = 0x00008000
IN_ONLYDIR = 0x01000000
IN_ISDIR = 0x40000000
IN_NONBLOCK = 0o4000
IN_CLOEXEC = 0o2000000

_MASK = (IN_MODIFY | IN_ATTRIB | IN_CLOSE_WRITE | IN_MOVED_FROM | IN_MOVED_TO | IN_CREATE | IN_DELETE
         | IN_DELETE_SELF | IN_MOVE_SELF | IN_ONLYDIR)
_HEADER = struct.Struct("iIII")

_libc = None


def _lib():
    global _libc
    if _libc is None:
        if not sys.platform.startswith("linux"):
            _libc = False
        else:
            try:
                lib = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
                lib.inotify_init1.argtypes = [ctypes.c_int]
                lib.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
                _libc = lib
            except (OSError, AttributeError):
                _libc = False
    return _libc


class Watcher:
    """Watches every folder under ``root``. ``changes()`` = changed relative paths (files or folders,
    ``""`` = root itself) since the last call, or None when it can't tell (caller walks everything)."""

    def __init__(self, root: str):
        self.root = root
        self.fd = -1
        self.wd: Dict[int, str] = {}
        self.ok = False
        lib = _lib()
        if not lib:
            return
        fd = lib.inotify_init1(IN_NONBLOCK | IN_CLOEXEC)
        if fd < 0:
            return
        self.fd = fd
        self.ok = self._watch_tree("") is not None

    def _add(self, rel: str) -> bool:
        path = os.path.join(self.root, rel) if rel else self.root
        wd = _lib().inotify_add_watch(self.fd, os.fsencode(path), _MASK)
        if wd < 0:
            err = ctypes.get_errno()
            if err in (errno.ENOENT, errno.ENOTDIR):
                return True
            logger.info("Vault watch off (%s): background scans walk every file",
                        os.strerror(err) or err)
            return False
        self.wd[wd] = rel
        return True

    def _watch_tree(self, rel: str) -> Optional[Set[str]]:
        """Watch ``rel`` and every folder below; the relative paths seen (files and folders)."""
        seen: Set[str] = set()
        stack = [rel]
        while stack:
            cur = stack.pop()
            if not self._add(cur):
                return None
            path = os.path.join(self.root, cur) if cur else self.root
            try:
                with os.scandir(path) as it:
                    for e in it:
                        child = f"{cur}/{e.name}" if cur else e.name
                        seen.add(child)
                        try:
                            if e.is_dir(follow_symlinks=False):
                                stack.append(child)
                        except OSError:
                            continue
            except OSError:
                continue
        return seen

    def changes(self) -> Optional[Set[str]]:
        if not self.ok:
            return None
        out: Set[str] = set()
        while True:
            try:
                buf = os.read(self.fd, 65536)
            except BlockingIOError:
                break
            except OSError:
                self.close()
                return None
            if not buf:
                break
            pos = 0
            while pos + _HEADER.size <= len(buf):
                wd, mask, _cookie, length = _HEADER.unpack_from(buf, pos)
                name = buf[pos + _HEADER.size:pos + _HEADER.size + length].split(b"\0", 1)[0]
                pos += _HEADER.size + length
                if mask & IN_Q_OVERFLOW:
                    self.close()  # lost events: the caller walks; the next scan re-arms
                    return None
                folder = self.wd.get(wd)
                if folder is None:
                    continue
                if mask & IN_IGNORED:
                    self.wd.pop(wd, None)
                    continue
                if mask & (IN_DELETE_SELF | IN_MOVE_SELF):
                    out.add(folder)
                    continue
                rel = f"{folder}/{os.fsdecode(name)}" if folder and name else (os.fsdecode(name) if name else folder)
                out.add(rel)
                if mask & IN_ISDIR and mask & (IN_CREATE | IN_MOVED_TO):
                    found = self._watch_tree(rel)
                    if found is None:
                        self.close()
                        return None
                    out |= found
        return out

    def close(self) -> None:
        if self.fd >= 0:
            try:
                os.close(self.fd)
            except OSError:
                pass
        self.fd = -1
        self.ok = False
        self.wd.clear()


_WATCHERS: Dict[str, Watcher] = {}
_FAILED_AT: Dict[str, float] = {}
_LOCK = threading.Lock()


def changes(root: str) -> Optional[Set[str]]:
    """Changed relative paths under ``root`` since the last call, or None (walk). The first call arms the
    watch and returns None; a watch that failed re-arms on the next call."""
    import time
    from src.constants import VAULT_WATCH_RETRY_SECONDS
    with _LOCK:
        w = _WATCHERS.get(root)
        if w is None or not w.ok:
            if time.monotonic() - _FAILED_AT.get(root, -1e9) < VAULT_WATCH_RETRY_SECONDS:
                return None  # no inotify / watch limit: don't re-add thousands of watches every poll
            if w is not None:
                w.close()
            w = _WATCHERS[root] = Watcher(root)
            if not w.ok:
                _FAILED_AT[root] = time.monotonic()
            return None
        out = w.changes()
        if out is None:
            _FAILED_AT.pop(root, None)  # overflow / lost watch: re-arm next poll
        return out


def armed_fds(roots) -> Optional[list]:
    """Inotify fds watching every one of ``roots``; None when any is unwatched (caller polls)."""
    out = []
    with _LOCK:
        for root in roots:
            w = _WATCHERS.get(root)
            if w is None or not w.ok or w.fd < 0:
                return None
            out.append(w.fd)
    return out


def forget(root: Optional[str] = None) -> None:
    """Drop the watch(es): the next call re-arms and walks (tests, resets)."""
    with _LOCK:
        for key in ([root] if root else list(_WATCHERS)):
            w = _WATCHERS.pop(key, None)
            _FAILED_AT.pop(key, None)
            if w is not None:
                w.close()
