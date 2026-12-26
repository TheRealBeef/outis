"""JSON file stores: atomic writes, a ``.bak`` of the last good file, owner moves.

``JsonStore``: one file. ``OwnerKeyedStore``: one file, ``{owner: value}``.
``OwnerFileStore``: one file per owner. ``OwnerDirStore``: one folder per owner.
A bad file falls back to ``.bak`` (the file as it was before the last write). With no usable
backup, ``on_corrupt`` picks: "quarantine" (default: the bad file is moved aside to
``<name>.corrupt-<ts>`` and the store starts from its default, as the stores did before they
shared this module), "default" (start empty, file left; caches), "raise" (``StoreCorrupt``).
A missing file is empty; deleting a store file means deleting its ``.bak`` too (``remove_json``).

``register_owner_store`` lists every per-owner store; user delete / rename walk it
(``src.data.owner_data``).
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
from typing import Any, Callable, Dict, Optional, Union

from core.atomic_io import atomic_write_json

logger = logging.getLogger(__name__)

PathLike = Union[str, os.PathLike, Callable[[], Union[str, os.PathLike]]]

BAK_SUFFIX = ".bak"


class StoreCorrupt(RuntimeError):
    """File and its ``.bak`` both unreadable: refuse to start empty over them."""


_LOCKS: Dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def path_lock(path: str) -> threading.RLock:
    """One RLock per absolute path, shared by every store on that file."""
    key = os.path.abspath(str(path))
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def _resolve(path: PathLike) -> str:
    return os.fspath(path() if callable(path) else path)


def _parse(path: str, expect: Optional[type]) -> Any:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if expect is not None and not isinstance(data, expect):
        raise ValueError(f"expected {expect.__name__}, got {type(data).__name__}")
    return data


def _quarantine(path: str, expect: Optional[type]) -> bool:
    """Move a still-bad ``path`` aside -> True when it is gone (moved, or already removed)."""
    with path_lock(path):
        try:
            _parse(path, expect)
            return False
        except FileNotFoundError:
            return True
        except ValueError:
            pass
        except OSError:
            return False
        aside = f"{path}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
        try:
            os.replace(path, aside)
        except OSError as exc:
            logger.error("JSON store %s not moved aside: %s", path, exc)
            return False
        logger.warning("JSON store %s unreadable, no usable backup; moved to %s, starting empty", path, aside)
        return True


def read_json(path: PathLike, default: Callable[[], Any] = dict, *, expect: Optional[type] = None,
              on_corrupt: str = "quarantine") -> Any:
    """File -> data; missing -> ``default()``; unreadable -> ``.bak``, else per ``on_corrupt``."""
    path = _resolve(path)
    if expect is None:
        sample = default()
        expect = type(sample) if isinstance(sample, (dict, list)) else None
    try:
        return _parse(path, expect)
    except FileNotFoundError:  # deleted on purpose (reset, purge): never resurrect the backup
        return default()
    except (OSError, ValueError) as exc:
        err: Exception = exc
    try:
        data = _parse(path + BAK_SUFFIX, expect)
        logger.error("JSON store %s unreadable (%s); using its backup", path, err)
        return data
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as exc:
        logger.error("JSON store backup %s unreadable: %s", path + BAK_SUFFIX, exc)
    if on_corrupt == "default":
        logger.warning("JSON store %s unreadable (%s); starting empty", path, err)
        return default()
    if on_corrupt == "quarantine" and isinstance(err, ValueError) and _quarantine(path, expect):
        return default()
    logger.error("JSON store %s unreadable and no usable backup: %s", path, err)
    raise StoreCorrupt(f"{path}: {err}")


def _keep_backup(path: str) -> None:
    if not os.path.isfile(path):
        return
    bak = path + BAK_SUFFIX
    tmp = f"{bak}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        try:
            os.link(path, tmp)
        except OSError:
            shutil.copy2(path, tmp)
        os.replace(tmp, bak)
    except OSError as exc:
        logger.warning("JSON store backup of %s not kept: %s", path, exc)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def write_json(path: PathLike, data: Any, *, backup: bool = True, indent: Optional[int] = None,
               mode: Optional[int] = None, **dump_kw: Any) -> None:
    """Atomic write (unique tmp, fsync, replace, tmp removed on failure); ``backup`` keeps the old file as ``.bak``."""
    path = _resolve(path)
    if backup:
        _keep_backup(path)
    atomic_write_json(path, data, indent=indent, mode=mode, **dump_kw)


def remove_json(path: PathLike) -> bool:
    """Delete file and its backup -> True when the file was there."""
    path = _resolve(path)
    had = os.path.exists(path)
    for p in (path, path + BAK_SUFFIX):
        try:
            os.remove(p)
        except FileNotFoundError:
            pass
    return had


class JsonStore:
    """One JSON file; ``path`` may be a callable (resolved per call, so tests can repoint constants)."""

    def __init__(self, path: PathLike, *, default: Callable[[], Any] = dict, expect: Optional[type] = None,
                 backup: bool = True, on_corrupt: str = "quarantine", indent: Optional[int] = None,
                 json_default: Optional[Callable[[Any], Any]] = None, **dump_kw: Any):
        self._path = path
        self.default = default
        self.expect = expect
        self.backup = backup
        self.on_corrupt = on_corrupt
        self.indent = indent
        self.dump_kw = dict(dump_kw, default=json_default) if json_default else dump_kw

    @property
    def path(self) -> str:
        return _resolve(self._path)

    @property
    def lock(self) -> threading.RLock:
        return path_lock(self.path)

    def read(self) -> Any:
        return read_json(self.path, self.default, expect=self.expect, on_corrupt=self.on_corrupt)

    def write(self, data: Any) -> None:
        with self.lock:
            write_json(self.path, data, backup=self.backup, indent=self.indent, **self.dump_kw)

    def update(self, fn: Callable[[Any], Any]) -> Any:
        """Locked read -> ``fn(data)`` mutates in place -> write; returns ``fn``'s result."""
        with self.lock:
            data = self.read()
            out = fn(data)
            self.write(data)
            return out

    def remove(self) -> bool:
        with self.lock:
            return remove_json(self.path)


def owner_key(owner: Any) -> str:
    """Store key for an owner: None -> ""."""
    return str(owner or "").strip()


class OwnerKeyedStore(JsonStore):
    """One file ``{owner: value}``."""

    def __init__(self, path: PathLike, **kw: Any):
        kw.setdefault("default", dict)
        kw.setdefault("expect", dict)
        super().__init__(path, **kw)

    def get(self, owner: Any, default: Any = None) -> Any:
        return self.read().get(owner_key(owner), default)

    def put(self, owner: Any, value: Any) -> None:
        """``value`` None drops the owner."""
        def _put(data):
            if value is None:
                data.pop(owner_key(owner), None)
            else:
                data[owner_key(owner)] = value
        self.update(_put)

    def move_owner(self, old: Any, new: Optional[str]) -> int:
        """Rekey ``old`` -> ``new`` (an existing ``new`` wins); ``new`` None drops ``old``."""
        old_k = owner_key(old)
        with self.lock:
            if not os.path.exists(self.path):
                return 0
            data = self.read()
            if old_k not in data:
                return 0
            value = data.pop(old_k)
            if new is not None and owner_key(new) not in data:
                data[owner_key(new)] = value
            self.write(data)
            return 1


class OwnerFileStore:
    """One JSON file per owner in ``folder``, named by ``name(owner)``.
    ``owner_field``: the file also records its owner under that key (rewritten on move)."""

    def __init__(self, folder: PathLike, name: Callable[[str], str], *, owner_field: Optional[str] = None,
                 **store_kw: Any):
        self._folder = folder
        self._name = name
        self.owner_field = owner_field
        self.store_kw = store_kw

    @property
    def folder(self) -> str:
        return _resolve(self._folder)

    def path(self, owner: Any) -> str:
        return os.path.join(self.folder, self._name(owner_key(owner)))

    def store(self, owner: Any) -> JsonStore:
        return JsonStore(self.path(owner), **self.store_kw)

    def read(self, owner: Any) -> Any:
        return self.store(owner).read()

    def write(self, owner: Any, data: Any) -> None:
        self.store(owner).write(data)

    def update(self, owner: Any, fn: Callable[[Any], Any]) -> Any:
        return self.store(owner).update(fn)

    def lock(self, owner: Any) -> threading.RLock:
        return path_lock(self.path(owner))

    def move_owner(self, old: Any, new: Optional[str]) -> int:
        """Rename ``old``'s file to ``new``'s (an existing ``new`` file wins); ``new`` None deletes."""
        src = self.store(old)
        with src.lock:
            if not os.path.exists(src.path):
                return 0
            if new is None:
                return int(src.remove())
            dst = self.store(new)
            if dst.path == src.path:
                return 0
            with dst.lock:
                if not os.path.exists(dst.path):
                    data = src.read()
                    if self.owner_field and isinstance(data, dict):
                        data[self.owner_field] = owner_key(new)
                    dst.write(data)
                src.remove()
            return 1


class OwnerDirStore:
    """One folder per owner under ``base``, named by ``name(owner)``."""

    def __init__(self, base: PathLike, name: Callable[[str], str]):
        self._base = base
        self._name = name

    def path(self, owner: Any) -> str:
        return os.path.join(_resolve(self._base), self._name(owner_key(owner)))

    def move_owner(self, old: Any, new: Optional[str]) -> int:
        """Move ``old``'s folder to ``new`` (entries ``new`` already has stay); ``new`` None deletes."""
        src = self.path(old)
        if not os.path.isdir(src) or os.path.islink(src):
            return 0
        if new is None:
            shutil.rmtree(src, ignore_errors=True)
            return 1
        dst = self.path(new)
        if dst == src:
            return 0
        if not os.path.exists(dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.replace(src, dst)
            return 1
        for name in os.listdir(src):
            target = os.path.join(dst, name)
            if os.path.exists(target):
                logger.warning("Owner folder move: %s already there, left in place", target)
                continue
            os.replace(os.path.join(src, name), target)
        try:
            os.rmdir(src)
        except OSError:
            pass
        return 1


class OwnerStore:
    """Registered per-owner store: ``move(old, new)`` with ``new`` None = delete."""

    __slots__ = ("name", "move", "rename_too", "store", "order")

    def __init__(self, name: str, move: Callable[[str, Optional[str]], Any], *, rename_too: bool, store: Any,
                 order: int = 0):
        self.name = name
        self.move = move
        self.rename_too = rename_too
        self.store = store
        self.order = order


_OWNER_STORES: Dict[str, OwnerStore] = {}
_REGISTRY_LOCK = threading.Lock()


def register_owner_store(name: str, move: Any = None, *, purge: Optional[Callable[[str], Any]] = None,
                         rename: Optional[Callable[[str, str], Any]] = None,
                         rename_too: bool = True, order: int = 0) -> Any:
    """Register a per-owner store for user delete / rename.

    ``move``: a store object with ``move_owner(old, new)`` or a callable ``(old, new|None)``.
    Or ``purge(owner)`` + optional ``rename(old, new)``. ``rename_too=False``: rename is done
    elsewhere (e.g. the SQL owner sweep). ``order``: lower runs first. Returns ``move``."""
    store = None
    if move is not None and hasattr(move, "move_owner"):
        store, fn = move, move.move_owner
    elif move is not None:
        fn = move
    else:
        if purge is None:
            raise ValueError("register_owner_store needs move or purge")

        def fn(old, new, _purge=purge, _rename=rename):
            if new is None:
                return _purge(old)
            return _rename(old, new) if _rename is not None else 0
        rename_too = rename_too and rename is not None
    with _REGISTRY_LOCK:
        _OWNER_STORES[name] = OwnerStore(name, fn, rename_too=rename_too, store=store, order=order)
    return move


def owner_stores() -> Dict[str, OwnerStore]:
    with _REGISTRY_LOCK:
        return dict(_OWNER_STORES)
