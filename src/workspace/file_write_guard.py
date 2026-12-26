"""stale-write guard for agent file tools.

write_file needs full unchanged read; edits need unchanged since seen.
"""
from __future__ import annotations

import hashlib
import os
import threading
from collections import OrderedDict

from src.constants import FILE_GUARD_HASH_MAX_BYTES, FILE_GUARD_MAX_FILES, FILE_GUARD_MAX_SESSIONS
from src.settings.read import setting_bool

_LOCK = threading.Lock()
_SEEN: "OrderedDict[str, OrderedDict[str, tuple[tuple[int, int, str], bool]]]" = OrderedDict()


def guard_enabled() -> bool:
    return setting_bool("file_write_guard")


def _session_key(ctx) -> str | None:
    if not isinstance(ctx, dict):
        return None
    session = ctx.get("session_id")
    if not session:
        return None
    return f"{ctx.get('owner') or ''}\x1f{session}"


def _fingerprint(path: str) -> tuple[int, int, str] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    digest = ""
    if st.st_size <= FILE_GUARD_HASH_MAX_BYTES:
        try:
            h = hashlib.sha256()
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            digest = h.hexdigest()
        except OSError:
            digest = ""
    return st.st_mtime_ns, st.st_size, digest


def remember(ctx, path: str, *, full: bool = True, keep_full: bool = False) -> None:
    """Record ``path`` state as seen. ``keep_full``: edit never grants full write."""
    key = _session_key(ctx)
    if key is None:
        return
    real = os.path.realpath(path)
    fp = _fingerprint(real)
    if fp is None:
        return
    with _LOCK:
        files = _SEEN.pop(key, None) or OrderedDict()
        _SEEN[key] = files
        earlier = files.pop(real, None)
        if keep_full:
            full = bool(earlier is not None and earlier[1])
        elif not full and earlier is not None and earlier[1] and not _changed(earlier[0], fp):
            full = True
        files[real] = (fp, full)
        while len(files) > FILE_GUARD_MAX_FILES:
            files.popitem(last=False)
        while len(_SEEN) > FILE_GUARD_MAX_SESSIONS:
            _SEEN.popitem(last=False)


def forget(ctx, path: str) -> None:
    """Agent deleted ``path``: forget it."""
    key = _session_key(ctx)
    if key is None:
        return
    with _LOCK:
        (_SEEN.get(key) or {}).pop(os.path.realpath(path), None)


def _changed(recorded: tuple[int, int, str], current: tuple[int, int, str]) -> bool:
    if recorded[:2] == current[:2]:
        return False
    if recorded[2] and current[2]:
        return recorded[2] != current[2]
    return True


def check(ctx, path: str, tool: str, *, require_read: bool) -> str | None:
    """Refusal message, or None."""
    key = _session_key(ctx)
    if key is None or not guard_enabled():
        return None
    real = os.path.realpath(path)
    try:
        st = os.stat(real)
    except OSError:
        return None
    if not os.path.isfile(real) or st.st_size == 0:
        return None
    with _LOCK:
        entry = (_SEEN.get(key) or {}).get(real)
    if entry is None:
        if not require_read:
            return None
        return (f"{tool}: {path} already exists and you have not read it in this chat. "
                "Read it with read_file first (so nothing in it is lost), then write again.")
    recorded, full = entry
    current = _fingerprint(real)
    if current is not None and _changed(recorded, current):
        return (f"{tool}: {path} changed since you last read it (by another program, a person, or "
                "your own shell command). Read it again with read_file, then redo the change on the "
                "current text.")
    if require_read and not full and tool == "write_file":
        return (f"{tool}: you have read only part of {path} (offset/limit, or the read was cut at the "
                "read limit), so write_file would replace text you have not seen. Read the whole file "
                "first, or change it with edit_file / apply_patch.")
    return None


def forget_session(ctx) -> None:
    key = _session_key(ctx)
    if key is None:
        return
    with _LOCK:
        _SEEN.pop(key, None)
