"""cross-process wake for background loops.

``notify(channel)`` touches ``WAKE_SIGNAL_DIR/<channel>``; every app process watches that folder with
inotify (``start()``; a reader on the loop, no timer) and calls the callbacks subscribed to the channel.
So a job, research run or queue item written by another process (second worker, CLI, external
automation runner) wakes the loops at once instead of at their idle backstop. No inotify (not Linux):
callbacks never fire; the backstop polls still run.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import logging
import os
import struct
import sys
import threading
from typing import Callable, Dict, List

logger = logging.getLogger(__name__)

_IN_ATTRIB = 0x00000004
_IN_CLOSE_WRITE = 0x00000008
_IN_MOVED_TO = 0x00000080
_IN_NONBLOCK = 0o4000
_IN_CLOEXEC = 0o2000000
_HEADER = struct.Struct("iIII")

_SUBS: Dict[str, List[Callable[[], None]]] = {}
_LOCK = threading.Lock()
_STATE: dict = {}


def _dir() -> str:
    from src.constants import WAKE_SIGNAL_DIR
    return WAKE_SIGNAL_DIR


def notify(channel: str) -> None:
    """Touch the channel file (any process, any thread). Best effort."""
    try:
        path = os.path.join(_dir(), channel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="ascii") as fh:
            fh.write(str(os.getpid()))
    except OSError:
        logger.debug("wake signal %s not written", channel, exc_info=True)


def subscribe(channel: str, callback: Callable[[], None]) -> None:
    """``callback`` runs on the listening loop when ``channel`` is touched (by any process)."""
    with _LOCK:
        subs = _SUBS.setdefault(channel, [])
        if callback not in subs:
            subs.append(callback)


def _libc():
    if not sys.platform.startswith("linux"):
        return None
    try:
        lib = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
        lib.inotify_init1.argtypes = [ctypes.c_int]
        lib.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        return lib
    except (OSError, AttributeError):
        return None


def _drain() -> None:
    fd = _STATE.get("fd", -1)
    names = set()
    while True:
        try:
            buf = os.read(fd, 65536)
        except BlockingIOError:
            break
        except OSError:
            return
        if not buf:
            break
        pos = 0
        while pos + _HEADER.size <= len(buf):
            _wd, _mask, _cookie, length = _HEADER.unpack_from(buf, pos)
            name = buf[pos + _HEADER.size:pos + _HEADER.size + length].split(b"\0", 1)[0]
            pos += _HEADER.size + length
            if name:
                names.add(os.fsdecode(name))
    for name in names:
        with _LOCK:
            subs = list(_SUBS.get(name, ()))
        for cb in subs:
            try:
                cb()
            except Exception:
                logger.debug("wake callback for %s failed", name, exc_info=True)


def start(loop=None) -> bool:
    """Watch WAKE_SIGNAL_DIR on ``loop`` (default: running loop). Idempotent; False when unsupported."""
    import asyncio
    if _STATE.get("fd", -1) >= 0:
        return True
    lib = _libc()
    if lib is None:
        return False
    loop = loop or asyncio.get_running_loop()
    try:
        os.makedirs(_dir(), exist_ok=True)
    except OSError:
        return False
    fd = lib.inotify_init1(_IN_NONBLOCK | _IN_CLOEXEC)
    if fd < 0:
        return False
    if lib.inotify_add_watch(fd, os.fsencode(_dir()), _IN_CLOSE_WRITE | _IN_MOVED_TO | _IN_ATTRIB) < 0:
        os.close(fd)
        return False
    try:
        loop.add_reader(fd, _drain)
    except (NotImplementedError, OSError, RuntimeError):
        os.close(fd)
        return False
    _STATE.update(fd=fd, loop=loop)
    return True


def stop() -> None:
    fd = _STATE.pop("fd", -1)
    loop = _STATE.pop("loop", None)
    if fd < 0:
        return
    try:
        if loop is not None and not loop.is_closed():
            loop.remove_reader(fd)
    except (OSError, RuntimeError, ValueError):
        pass
    try:
        os.close(fd)
    except OSError:
        pass
