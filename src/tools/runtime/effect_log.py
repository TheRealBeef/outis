"""Durable append-only effect log per root run lineage.

Claim fsynced before backend call; failure = refuse call. Appends under
exclusive ``flock`` (POSIX only).
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import threading
import weakref
from typing import Any, Callable

try:
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None

from src.constants import DATA_DIR
from src.tools.runtime.effects import (
    EffectAssessment, EffectClaim, EffectHistory, EffectOutcome, ExecutionOutcome, Observation, assess_all,
    replay_interrupted,
)
from src.tools.runtime.resources import ResourceIdentityError


EFFECTS_DIR = os.path.join(DATA_DIR, "effects")
_RUN_ID = re.compile(r"[a-f0-9]{32}")
_TYPES = {"claim": EffectClaim, "outcome": EffectOutcome, "observation": Observation}
_VERSION = 1


def _fsync_directory(directory: str | os.PathLike) -> None:
    """Make directory entries durable. POSIX only; no-op elsewhere."""
    if os.name != "posix":
        return
    descriptor = os.open(os.fspath(directory), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _ensure_directory(directory: Path) -> None:
    """Create ``directory``, make new entries durable."""
    missing = []
    current = directory
    while not current.exists():
        missing.append(current)
        if current.parent == current:
            break
        current = current.parent
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for created in reversed(missing):
        _fsync_directory(created.parent)


class EffectPersistenceError(ResourceIdentityError):
    """Pre-invocation claim not durable; don't invoke."""


def effects_dir() -> Path:
    return Path(EFFECTS_DIR)


def _write_owner_file(base: Path, run_id: str, owner: str) -> bool:
    """Atomic ``owner-<run>.json`` usage-file write. False on failure."""
    target = base / f"owner-{run_id}.json"
    temporary = target.with_suffix(".tmp")
    data = json.dumps({"run_id": run_id, "owner": owner}, sort_keys=True).encode()
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        descriptor = os.open(temporary, flags, 0o600)
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(descriptor, view):]
        finally:
            os.close(descriptor)
        os.replace(temporary, target)
    except OSError:
        return False
    return True


def _parse(line: bytes) -> tuple[str, Any]:
    entry = json.loads(line.decode("utf-8"))
    if (not isinstance(entry, dict) or set(entry) != {"v", "type", "record"}
            or entry["v"] != _VERSION or entry["type"] not in _TYPES):
        raise ValueError("unsupported effect record")
    return entry["type"], _TYPES[entry["type"]].from_dict(entry["record"])


class _Index:
    """Incremental consistency of append-ordered record stream."""

    def __init__(self) -> None:
        self.positions: set[int] = set()
        self.claims: dict[str, int] = {}
        self.settled: set[str] = set()
        self.last: dict[str, int] = {}

    def accepts(self, kind: str, record: Any) -> bool:
        if record.sequence in self.positions:
            return False
        if kind == "claim":
            return record.effect_id not in self.claims
        if kind == "outcome":
            effect = record.effect_id
            return (effect in self.claims and record.sequence > self.claims[effect]
                    and effect not in self.settled and record.sequence > self.last.get(effect, -1))
        return True

    def add(self, kind: str, record: Any) -> None:
        self.positions.add(record.sequence)
        if kind == "claim":
            self.claims[record.effect_id] = record.sequence
        elif kind == "outcome":
            self.last[record.effect_id] = record.sequence
            if record.execution is not ExecutionOutcome.RUNNING:
                self.settled.add(record.effect_id)


def _records() -> dict[str, list]:
    return {"claim": [], "outcome": [], "observation": []}


class EffectLog:
    _LIVE: "weakref.WeakValueDictionary[tuple[str, str], EffectLog]" = weakref.WeakValueDictionary()
    _OPEN_LOCK = threading.Lock()

    def __init__(self, run_id: str, *, durable: bool = True, directory: str | os.PathLike | None = None,
                 owner: str | None = None) -> None:
        if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id):
            raise ValueError("Effect log requires a server-generated run identifier")
        self.run_id = run_id
        self.owner = owner
        self._owner_written = owner is None
        self.path = (Path(directory) if directory is not None else effects_dir()) / f"{run_id}.jsonl" if durable else None
        if self.path is not None:
            self._LIVE[(str(self.path.parent), run_id)] = self
        self._durable, self._durable_index = _records(), _Index()
        self._offset = 0
        self._volatile: list[tuple[str, Any]] = []
        self._view, self._view_index = _records(), _Index()
        self._max_sequence = 0
        self._descriptor: int | None = None
        self._directory_synced = False
        self.degraded = False
        self._lock = threading.RLock()


    def _rebuild_view(self) -> None:
        self._view, self._view_index = _records(), _Index()
        durable = sorted(((kind, r) for kind, records in self._durable.items() for r in records),
                         key=lambda pair: pair[1].sequence)
        for kind, record in durable:
            self._view[kind].append(record)
            self._view_index.add(kind, record)
        for kind, record in self._volatile:
            if self._view_index.accepts(kind, record):
                self._view_index.add(kind, record)
                self._view[kind].append(record)

    def _add_durable(self, kind: str, record: Any) -> None:
        self._durable[kind].append(record)
        self._durable_index.add(kind, record)
        self._view[kind].append(record)
        self._view_index.add(kind, record)
        self._max_sequence = max(self._max_sequence, record.sequence)

    def _add_volatile(self, kind: str, record: Any) -> None:
        self._volatile.append((kind, record))
        self._view[kind].append(record)
        self._view_index.add(kind, record)
        self._max_sequence = max(self._max_sequence, record.sequence)

    def _merged_history(self) -> EffectHistory:
        return EffectHistory(tuple(self._view["claim"]), tuple(self._view["outcome"]),
                             tuple(self._view["observation"]))


    def _read_tail(self, descriptor: int, *, repair: bool) -> None:
        """Merge complete records other writers appended past our offset.

        ``repair`` (exclusive lock) truncates trailing partial line.
        """
        info = os.fstat(descriptor)
        if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
            raise OSError("Effect log is aliased")
        if info.st_size < self._offset:
            raise OSError("Effect log shrank under its writer")
        if info.st_size == self._offset:
            return
        os.lseek(descriptor, self._offset, os.SEEK_SET)
        remaining, chunks = info.st_size - self._offset, []
        while remaining:
            chunk = os.read(descriptor, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        complete = data[:data.rfind(b"\n") + 1]
        if repair and len(complete) != len(data):
            os.ftruncate(descriptor, self._offset + len(complete))
            os.fsync(descriptor)
        added: list[tuple[str, Any]] = []
        for line in complete.splitlines():
            try:
                kind, record = _parse(line)
            except (ValueError, TypeError, KeyError, UnicodeDecodeError) as error:
                raise OSError("Effect log tail is corrupt") from error
            if not self._durable_index.accepts(kind, record):
                raise OSError("Effect log tail is inconsistent")
            self._durable[kind].append(record)
            self._durable_index.add(kind, record)
            self._max_sequence = max(self._max_sequence, record.sequence)
            added.append((kind, record))
        self._offset += len(complete)
        if added:
            self._rebuild_view()

    @contextmanager
    def _locked(self):
        """Hold file exclusively, all durable records merged."""
        assert self.path is not None
        _ensure_directory(self.path.parent)
        flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        descriptor = os.open(self.path, flags, 0o600)
        try:
            if fcntl is not None:
                fcntl.flock(descriptor, fcntl.LOCK_EX)
            self._read_tail(descriptor, repair=True)
            self._descriptor = descriptor
            yield
        finally:
            self._descriptor = None
            os.close(descriptor)

    def _write(self, kind: str, record: Any) -> None:
        """Append one record under held lock, make durable."""
        descriptor = self._descriptor
        assert descriptor is not None
        line = json.dumps({"v": _VERSION, "type": kind, "record": record.to_dict()},
                          sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
        data = line.encode("utf-8")
        start = os.fstat(descriptor).st_size
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(descriptor, view):]
            if kind == "observation" and self._directory_synced:
                # A lost read observation only makes a later write ask for a fresh read (fail-safe); claims /
                # outcomes stay fsynced. Next fsync covers it.
                self._offset = start + len(data)
                return
            os.fsync(descriptor)
            if not self._directory_synced:
                _fsync_directory(self.path.parent)
                self._directory_synced = True
        except OSError:
            try:
                os.ftruncate(descriptor, start)
                os.fsync(descriptor)
            except OSError:
                pass
            raise
        self._offset = start + len(data)

    def _append(self, kind: str, build: Callable[[int, "EffectLog"], Any], *, required: bool):
        """Allocate, validate, persist one record"""
        with self._lock:
            durable = self.path is not None and (kind != "observation" or self._view["claim"]
                                                 or self.path.exists())
            if not durable:
                return self._append_volatile(kind, build, required=required)
            try:
                with self._locked():
                    record = build(self._max_sequence + 1, self)
                    if record is None:
                        return None
                    if not (self._view_index.accepts(kind, record) and self._durable_index.accepts(kind, record)):
                        if required:
                            raise ValueError("Effect record conflicts with the durable history")
                        return None
                    try:
                        self._write(kind, record)
                    except OSError:
                        if required:
                            raise
                        self.degraded = True
                        self._add_volatile(kind, record)
                        return record
                    self._add_durable(kind, record)
                    if not self._owner_written:
                        self._write_owner()
                    return record
            except (OSError, ValueError) as error:
                if required:
                    raise EffectPersistenceError("Effect claim could not be persisted durably") from error
                self.degraded = True
                return self._append_volatile(kind, build, required=False)

    def _append_volatile(self, kind: str, build, *, required: bool):
        record = build(self._max_sequence + 1, self)
        if record is None:
            return None
        if not self._view_index.accepts(kind, record):
            if required:
                raise ValueError("Effect record conflicts with the history")
            return None
        self._add_volatile(kind, record)
        return record


    def claim(self, **fields: Any) -> EffectClaim:
        """Persist claim before invocation; raises if not durable."""
        run_id = fields.pop("run_id", self.run_id)
        return self._append("claim", lambda seq, _h: EffectClaim(sequence=seq, run_id=run_id, **fields),
                            required=True)

    def outcome(self, **fields: Any) -> EffectOutcome | None:
        """Append outcome; ``None`` if already settled."""
        return self._append("outcome", lambda seq, _h: EffectOutcome(sequence=seq, **fields), required=False)

    def observe(self, **fields: Any) -> Observation | None:
        return self._append("observation", lambda seq, _h: Observation(sequence=seq, **fields), required=False)

    def refresh(self) -> None:
        """Merge others' records (shared lock, no repair)."""
        if self.path is None:
            return
        with self._lock:
            try:
                descriptor = os.open(self.path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                                     | getattr(os, "O_CLOEXEC", 0))
            except FileNotFoundError:
                return
            except OSError:
                self.degraded = True
                return
            try:
                if fcntl is not None:
                    fcntl.flock(descriptor, fcntl.LOCK_SH)
                self._read_tail(descriptor, repair=False)
            except OSError:
                self.degraded = True
            finally:
                os.close(descriptor)

    def history(self) -> EffectHistory:
        self.refresh()
        with self._lock:
            return self._merged_history()

    def assessments(self) -> tuple[EffectAssessment, ...]:
        return assess_all(self.history())


    @classmethod
    def load(cls, run_id: str, *, directory: str | os.PathLike | None = None) -> "EffectLog":
        """Reload persisted log. Malformed record fails closed; torn final line tolerated."""
        log = cls(run_id, directory=directory)
        assert log.path is not None
        try:
            descriptor = os.open(log.path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0))
        except FileNotFoundError:
            return log
        except OSError as error:
            raise EffectPersistenceError("Effect log is unreadable") from error
        try:
            if fcntl is not None:
                fcntl.flock(descriptor, fcntl.LOCK_SH)
            info = os.fstat(descriptor)
            if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
                raise EffectPersistenceError("Effect log is aliased")
            with os.fdopen(descriptor, "rb") as stream:
                descriptor = None
                raw = stream.read()
        except OSError as error:
            raise EffectPersistenceError("Effect log is unreadable") from error
        finally:
            if descriptor is not None:
                os.close(descriptor)
        complete = raw[:raw.rfind(b"\n") + 1]
        for line in complete.splitlines():
            try:
                kind, record = _parse(line)
            except (ValueError, TypeError, KeyError, UnicodeDecodeError) as error:
                raise EffectPersistenceError("Effect log is corrupt") from error
            if not log._durable_index.accepts(kind, record):
                raise EffectPersistenceError("Effect log history is inconsistent")
            log._durable[kind].append(record)
            log._durable_index.add(kind, record)
            log._max_sequence = max(log._max_sequence, record.sequence)
        try:
            log._rebuild_view()
            log._merged_history()
        except ValueError as error:
            raise EffectPersistenceError("Effect log history is inconsistent") from error
        log._offset = len(complete)
        return log

    @classmethod
    def open(cls, run_id: str, *, directory: str | os.PathLike | None = None) -> "EffectLog":
        """Live log for run, or its replayed durable history (unsettled -> interrupted)."""
        base = Path(directory) if directory is not None else effects_dir()
        with cls._OPEN_LOCK:
            live = cls._LIVE.get((str(base), run_id))
            if live is not None:
                return live
            log = cls.load(run_id, directory=base)
            log.recover_interrupted()
            return log


    def index_launch(self, generation: str, effect_id: str) -> None:
        """Durably map exact launch generation to its claim."""
        if self.path is None:
            return
        if not _RUN_ID.fullmatch(generation or ""):
            raise ValueError("Malformed launch generation")
        target = self.path.parent / f"launch-{generation}.json"
        temporary = target.with_suffix(".tmp")
        data = json.dumps({"run_id": self.run_id, "effect_id": effect_id}, sort_keys=True).encode()
        _ensure_directory(target.parent)
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        descriptor = os.open(temporary, flags, 0o600)
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(descriptor, view):]
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        os.replace(temporary, target)
        _fsync_directory(target.parent)


    def _write_owner(self) -> None:
        """Best effort: owner file is reporting index; failure leaves run unowned."""
        self._owner_written = True
        if self.path is None:
            return
        _write_owner_file(self.path.parent, self.run_id, str(self.owner or ""))

    @staticmethod
    def move_owner(old: str, new: str | None, *, directory: str | os.PathLike | None = None) -> int:
        """Move owner files ``old`` -> ``new``; ``new`` None removes. Returns count."""
        old = str(old or "")
        drop = new is None
        new = str(new or "")
        if not old or (not drop and (not new or old == new)):
            return 0
        base = Path(directory) if directory is not None else effects_dir()
        if not base.is_dir():
            return 0
        moved = 0
        for path in base.glob("owner-*.json"):
            run_id = path.stem[len("owner-"):]
            if EffectLog.owner_of(run_id, directory=base) != old:
                continue
            if drop:
                try:
                    path.unlink()
                except OSError:
                    continue
                moved += 1
            elif _write_owner_file(base, run_id, new):
                moved += 1
        return moved

    @staticmethod
    def owner_of(run_id: str, *, directory: str | os.PathLike | None = None) -> str | None:
        """Recorded owner ("" = no user, auth off); None if none or not plain file."""
        if not _RUN_ID.fullmatch(run_id or ""):
            return None
        base = Path(directory) if directory is not None else effects_dir()
        try:
            descriptor = os.open(base / f"owner-{run_id}.json", os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(descriptor, "rb") as stream:
                if os.fstat(stream.fileno()).st_nlink != 1:
                    return None
                value = json.loads(stream.read(4096))
        except (OSError, ValueError):
            return None
        if (not isinstance(value, dict) or value.get("run_id") != run_id
                or not isinstance(value.get("owner"), str)):
            return None
        return value["owner"]

    @staticmethod
    def launch_owner(generation: str, *, directory: str | os.PathLike | None = None) -> tuple[str, str] | None:
        if not _RUN_ID.fullmatch(generation or ""):
            return None
        base = Path(directory) if directory is not None else effects_dir()
        try:
            descriptor = os.open(base / f"launch-{generation}.json", os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(descriptor, "rb") as stream:
                if os.fstat(stream.fileno()).st_nlink != 1:
                    return None
                value = json.loads(stream.read(4096))
        except (OSError, ValueError):
            return None
        if (not isinstance(value, dict) or set(value) != {"run_id", "effect_id"}
                or not isinstance(value["run_id"], str) or not _RUN_ID.fullmatch(value["run_id"])
                or not isinstance(value["effect_id"], str)):
            return None
        return value["run_id"], value["effect_id"]

    def recover_interrupted(self) -> tuple[EffectOutcome, ...]:
        """Append INTERRUPTED outcomes for never-settled claims, rechecked under lock."""
        with self._lock:
            appended = []
            for pending in replay_interrupted(self.history(), self._max_sequence + 1):
                def build(seq: int, log: "EffectLog", o: EffectOutcome = pending) -> EffectOutcome | None:
                    if o.effect_id in log._view_index.last or o.effect_id in log._durable_index.last:
                        return None
                    return EffectOutcome(o.effect_id, seq, o.execution, o.impact, replayed=True)
                record = self._append("outcome", build, required=False)
                if record is not None:
                    appended.append(record)
            return tuple(appended)
