"""Folder watch trigger (``file_added`` / ``file_changed``).

Config ``Automation.trigger_folder`` = ``{"folders": [...], "settle_seconds": N, "recursive": bool}``. A folder is a
path in the default workspace (``Shared/Inbox``, ``/workspace/Shared/Inbox``) or an absolute path inside a
configured mount (``OUTIS_WORKSPACE_MOUNTS``); anything else is refused (workspace path rules: no links, no denied
paths). Admin / single-user only, like the Workspace window.

Scan (polling every ``FOLDER_WATCH_POLL_SECONDS``; inotify, when the kernel has it, only wakes the scan early):
a file counts once its size and mtime stayed the same for ``settle_seconds`` (half-written files and download
temp names wait). Each settled file version (sha256, else size + mtime) fires once: the fired versions are kept
per automation in ``FOLDER_WATCH_STATE_FILE``, so a restart fires nothing twice. The first scan of a new or
changed config records what is there without firing (Run now handles files already waiting). Events go only to
their own automation (``automation_id`` in the payload; src/automations/event_bus.py).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import mimetypes
import os
import stat
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional, Tuple

from src import constants as C

logger = logging.getLogger(__name__)

SKIP_SUFFIXES = (".part", ".partial", ".crdownload", ".download", ".tmp", ".temp", ".swp", ".opdownload")
_LOCK = threading.Lock()
_PENDING: Dict[Tuple[str, str], Tuple[int, int, float]] = {}


class AdminOnly(ValueError):
    """Refused for the account, not the arguments (no example call)."""
    refusal = True


def _is_admin(owner: Optional[str]) -> bool:
    from src.trust import security as trust_security
    return trust_security.owner_is_admin_or_single_user(owner)


def resolve_folder(owner: Optional[str], spec: Any, *, create: bool = False, missing_ok: bool = False):
    """(Root, rel) of a watched folder spec; ValueError naming why it is refused. ``missing_ok``: a folder not
    made yet passes (dry runs plan into it)."""
    from src.workspace import files
    from src.workspace.paths import workspace_mount_pairs
    text = str(spec or "").strip()
    if not text or "\n" in text or "\x00" in text:
        raise ValueError("a watched folder needs a path")
    if not _is_admin(owner):
        raise ValueError("watched folders are admin-only (workspace files)")
    rel = None
    if text.startswith(C.WORKSPACE_MOUNT + "/") or text == C.WORKSPACE_MOUNT:
        rel = text[len(C.WORKSPACE_MOUNT):].strip("/")
    elif not text.startswith("/"):
        rel = text.strip("/")
    if rel is not None:
        base = files.default_root_path()
        if not base:
            raise ValueError("no workspace folder is set up")
        root = files.Root(base, "default")
    else:
        real = os.path.realpath(text)
        root = None
        from core.path_confinement import is_inside
        for _host, mount in workspace_mount_pairs():
            vetted = files._vet(mount)
            if vetted and is_inside(vetted, real):
                root = files.Root(vetted, "path", alias=False)
                rel = os.path.relpath(real, vetted)
                rel = "" if rel == "." else rel
                break
        if root is None:
            raise ValueError(f"{text} is outside the workspace and its configured mounts")
    try:
        path, rel = files.resolve(root, rel, must_exist=False, allow_root=True)
    except files.WorkspaceError as exc:
        raise ValueError(f"{text}: {exc}") from exc
    if not path.exists():
        if missing_ok and rel:
            return root, rel
        if not create or not rel:
            raise ValueError(f"{text} does not exist")
        try:
            files.make_folder(root, rel)
        except files.WorkspaceError as exc:
            if exc.status != 409:
                raise ValueError(f"{text}: {exc}") from exc
    if not path.is_dir():
        raise ValueError(f"{text} is not a folder")
    return root, rel


def normalise(value, trigger_type: Optional[str], event: Optional[str], owner: Optional[str] = None,
              *, create: bool = True) -> Optional[dict]:
    """Checked config dict for file events, else None. ValueError naming the problem."""
    from src.automations.triggers import FILE_EVENTS
    if (trigger_type or "schedule") != "event" or event not in FILE_EVENTS:
        if value not in (None, "", {}):
            raise ValueError("trigger_folder works only with the file_added and file_changed events")
        return None
    if not _is_admin(owner):
        raise AdminOnly("Not saved: folder triggers need an admin account (they read workspace files). Tell the "
                        "user; don't retry with another trigger.")
    example = '{"folders": ["Shared/Inbox"], "settle_seconds": 30}'
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = None
    if isinstance(value, dict) and isinstance(value.get("folders"), str):
        value = {**value, "folders": [value["folders"]]}
    if not isinstance(value, dict) or not value.get("folders"):
        raise ValueError(f"{event} needs trigger_folder with at least one folder, e.g. {example}")
    extra = sorted(set(value) - {"folders", "settle_seconds", "recursive"})
    if extra:
        raise ValueError(f"trigger_folder takes only folders, settle_seconds, recursive (got {', '.join(extra)})")
    folders = value.get("folders")
    if not isinstance(folders, list) or not all(isinstance(f, str) for f in folders):
        raise ValueError("trigger_folder.folders must be a list of folder paths")
    clean = list(dict.fromkeys(f.strip() for f in folders if f.strip()))
    if not clean or len(clean) > C.FOLDER_WATCH_MAX_FOLDERS:
        raise ValueError(f"trigger_folder.folders takes 1 to {C.FOLDER_WATCH_MAX_FOLDERS} folders")
    for f in clean:
        resolve_folder(owner, f, create=create, missing_ok=not create)
    settle = value.get("settle_seconds", C.FOLDER_WATCH_SETTLE_DEFAULT)
    if isinstance(settle, str) and settle.strip().isdigit():
        settle = int(settle)
    if isinstance(settle, bool) or not isinstance(settle, int) or not 0 <= settle <= C.FOLDER_WATCH_SETTLE_MAX:
        raise ValueError(f"trigger_folder.settle_seconds must be a whole number 0..{C.FOLDER_WATCH_SETTLE_MAX}")
    return {"folders": clean, "settle_seconds": settle, "recursive": bool(value.get("recursive"))}


def config_of(automation) -> Optional[dict]:
    return parse(getattr(automation, "trigger_folder", None))


def parse(raw) -> Optional[dict]:
    """Stored config (JSON text or dict) -> dict, else None."""
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) and value.get("folders") else None


def describe(value) -> str:
    """'Watches Shared/Inbox (waits 30 s for a file to settle)' ('' for none)."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return ""
    if not isinstance(value, dict) or not value.get("folders"):
        return ""
    sub = " and its subfolders" if value.get("recursive") else ""
    return (f"Watches {', '.join(value['folders'])}{sub} (a file counts once unchanged for "
            f"{int(value.get('settle_seconds', C.FOLDER_WATCH_SETTLE_DEFAULT))} s)")


def _store():
    from core.json_store import JsonStore
    return JsonStore(C.FOLDER_WATCH_STATE_FILE)


def _cfg_hash(cfg: dict) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:16]


def forget(automation_id: str) -> None:
    """Drop an automation's fired versions (deleted automation)."""
    def _drop(data):
        data.pop(str(automation_id), None)
        return data
    _store().update(_drop)


def _skip(name: str) -> bool:
    low = name.lower()
    return name.startswith(".") or name.startswith("~$") or low.endswith(SKIP_SUFFIXES)


def _walk(base: str, recursive: bool) -> Iterator[Tuple[str, os.stat_result]]:
    """(rel to base, stat) of regular files; links and hidden names skipped."""
    count = 0
    stack: List[Tuple[str, int]] = [("", 0)]
    while stack:
        sub, depth = stack.pop()
        try:
            with os.scandir(os.path.join(base, sub) if sub else base) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            continue
        for e in entries:
            if _skip(e.name):
                continue
            rel = f"{sub}/{e.name}" if sub else e.name
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISDIR(st.st_mode):
                if recursive and depth + 1 < C.FOLDER_WATCH_MAX_DEPTH:
                    stack.append((rel, depth + 1))
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            count += 1
            if count > C.FOLDER_WATCH_MAX_FILES:
                return
            yield rel, st


def _sha(path: str, size: int) -> Optional[str]:
    if size > C.FOLDER_WATCH_HASH_MAX_BYTES:
        return None
    from src.workspace.files import _hash_file
    return _hash_file(path, C.FOLDER_WATCH_HASH_MAX_BYTES)


def _payload(automation_id: str, root, folder: str, folder_rel: str, rel: str, st, sha: Optional[str]) -> dict:
    full_rel = f"{folder_rel}/{rel}" if folder_rel else rel
    name = rel.rsplit("/", 1)[-1]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name.strip(".") else ""
    modified = datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return {"automation_id": automation_id, "folder": folder, "root": root.path, "rel": full_rel,
            "path": root.display(full_rel), "name": name, "ext": ext,
            "mime": mimetypes.guess_type(name)[0] or "application/octet-stream",
            "size": int(st.st_size), "size_kb": round(st.st_size / 1024, 1), "sha256": sha or "",
            "modified": modified}


def _version(sha: Optional[str], st) -> str:
    return sha or f"{st.st_size}:{st.st_mtime_ns}"


def scan_automation(automation_id: str, owner: Optional[str], event: str, cfg: dict, state: dict,
                    now: float) -> Tuple[List[Tuple[str, dict]], dict]:
    """(events to fire [(event, payload)], new state) for one automation. ``state`` = its stored entry."""
    from src.automations.triggers import FILE_EVENTS
    fired: List[Tuple[str, dict]] = []
    settle = int(cfg.get("settle_seconds", C.FOLDER_WATCH_SETTLE_DEFAULT))
    first = state.get("cfg") != _cfg_hash(cfg)
    known: Dict[str, dict] = {} if first else dict(state.get("files") or {})
    seen_keys = set()
    for folder in cfg.get("folders") or []:
        try:
            root, folder_rel = resolve_folder(owner, folder)
        except ValueError as exc:
            logger.info("folder watch %s: %s", automation_id, exc)
            seen_keys.update(k for k in known if k.startswith(folder + "\x1f"))
            continue
        base = os.path.join(root.path, folder_rel) if folder_rel else root.path
        for rel, st in _walk(base, bool(cfg.get("recursive"))):
            key = f"{folder}\x1f{rel}"
            seen_keys.add(key)
            prev = known.get(key)
            if prev and prev.get("size") == st.st_size and prev.get("mtime_ns") == st.st_mtime_ns:
                _PENDING.pop((automation_id, key), None)
                continue
            if first:
                known[key] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns,
                              "v": _version(_sha(os.path.join(base, rel), st.st_size), st)}
                continue
            pend = _PENDING.get((automation_id, key))
            if pend is None or pend[0] != st.st_size or pend[1] != st.st_mtime_ns:
                _PENDING[(automation_id, key)] = (st.st_size, st.st_mtime_ns, now)
                if settle > 0:
                    continue
                pend = _PENDING[(automation_id, key)]
            if now - pend[2] < settle or now - st.st_mtime < settle:
                continue
            _PENDING.pop((automation_id, key), None)
            sha = _sha(os.path.join(base, rel), st.st_size)
            version = _version(sha, st)
            known[key] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "v": version}
            if prev and prev.get("v") == version:
                continue
            kind = "file_changed" if prev else "file_added"
            if kind == event and kind in FILE_EVENTS:
                fired.append((kind, _payload(automation_id, root, folder, folder_rel, rel, st, sha)))
    for key in list(known):
        if key not in seen_keys:
            known.pop(key, None)
            _PENDING.pop((automation_id, key), None)
    return fired, {"cfg": _cfg_hash(cfg), "files": known}


def _watched() -> List[dict]:
    from core.database import Automation, SessionLocal
    from src.automations.triggers import FILE_EVENTS
    with SessionLocal() as db:
        rows = (db.query(Automation.id, Automation.owner, Automation.trigger_event, Automation.trigger_folder)
                .filter(Automation.trigger_type == "event", Automation.trigger_event.in_(FILE_EVENTS),
                        Automation.status == "active", Automation.trigger_folder.isnot(None)).all())
    out = []
    for aid, owner, event, raw in rows:
        cfg = parse(raw)
        if cfg:
            out.append({"id": aid, "owner": owner, "event": event, "cfg": cfg})
    return out


def scan_all(now: Optional[float] = None, *, fire=None) -> int:
    """One pass over every watching automation; returns events fired. State saved before firing."""
    now = time.time() if now is None else now
    if fire is None:
        from src.automations.event_bus import fire_event as fire
    watched = _watched()
    with _LOCK:
        store = _store()
        data = store.read() or {}
        out: List[Tuple[str, Optional[str], dict]] = []
        live = set()
        for w in watched:
            live.add(w["id"])
            try:
                events, data[w["id"]] = scan_automation(w["id"], w["owner"], w["event"], w["cfg"],
                                                        data.get(w["id"]) or {}, now)
            except Exception:
                logger.warning("folder watch scan failed for %s", w["id"], exc_info=True)
                continue
            out.extend((e, w["owner"], p) for e, p in events)
        for aid in [k for k in data if k not in live]:
            data.pop(aid, None)
        for key in [k for k in _PENDING if k[0] not in live]:
            _PENDING.pop(key, None)
        store.write(data)
    for event, owner, payload in out:
        try:
            fire(event, owner or None, payload)
        except Exception:
            logger.warning("folder watch: %s not fired", event, exc_info=True)
    return len(out)


def next_due(now: float) -> Optional[float]:
    """Seconds to the next look while a file settles (None: nothing settling)."""
    return C.FOLDER_WATCH_SETTLE_TICK_SECONDS if _PENDING else None


def watched_dirs() -> List[str]:
    """Absolute folder paths being watched (inotify)."""
    dirs = []
    for w in _watched():
        for folder in w["cfg"].get("folders") or []:
            try:
                root, rel = resolve_folder(w["owner"], folder)
            except ValueError:
                continue
            dirs.append(os.path.join(root.path, rel) if rel else root.path)
    return list(dict.fromkeys(dirs))


class _Inotify:
    """Minimal inotify via libc; None-safe. Only wakes the scan."""
    _MASK = 0x00000008 | 0x00000080 | 0x00000100 | 0x00000002

    def __init__(self):
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        self._add = libc.inotify_add_watch
        self._add.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        self._rm = libc.inotify_rm_watch
        self._rm.argtypes = [ctypes.c_int, ctypes.c_int]
        fd = libc.inotify_init1(os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
        if fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1")
        self.fd = fd
        self.watches: Dict[str, int] = {}

    def sync(self, dirs: List[str]) -> None:
        for d in [d for d in self.watches if d not in dirs]:
            self._rm(self.fd, self.watches.pop(d))
        for d in dirs:
            if d not in self.watches:
                wd = self._add(self.fd, os.fsencode(d), self._MASK)
                if wd >= 0:
                    self.watches[d] = wd

    def drain(self) -> None:
        try:
            while os.read(self.fd, 65536):
                pass
        except (BlockingIOError, OSError):
            pass

    def close(self) -> None:
        try:
            os.close(self.fd)
        except OSError:
            pass


def _inotify() -> Optional[_Inotify]:
    try:
        return _Inotify()
    except Exception:
        logger.info("folder watch: inotify unavailable; polling every %ss", C.FOLDER_WATCH_POLL_SECONDS)
        return None


async def run_loop() -> None:
    """Scan forever (never raises): poll interval, sooner after an inotify wake or while files settle."""
    from src.data import maintenance as data_maintenance
    loop = asyncio.get_running_loop()
    wake = asyncio.Event()
    ino = _inotify()
    if ino is not None:
        loop.add_reader(ino.fd, lambda: (ino.drain(), wake.set()))
    try:
        while True:
            if not data_maintenance.active():
                try:
                    await asyncio.to_thread(scan_all)
                    if ino is not None:
                        ino.sync(await asyncio.to_thread(watched_dirs))
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.warning("folder watch pass failed", exc_info=True)
            wait = C.FOLDER_WATCH_POLL_SECONDS
            due = next_due(time.time())
            if due is not None:
                wait = min(wait, max(1.0, due))
            wake.clear()
            try:
                await asyncio.wait_for(wake.wait(), timeout=wait)
            except asyncio.TimeoutError:
                pass
    finally:
        if ino is not None:
            try:
                loop.remove_reader(ino.fd)
            except Exception:
                pass
            ino.close()
