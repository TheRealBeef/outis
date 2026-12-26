"""Process identity: is this pid still the process we started?

Verdicts OWNED / GONE / FOREIGN / UNVERIFIABLE; UNVERIFIABLE = never signal.
Reuse within one start-time tick undetectable.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from typing import Any, Iterable, Mapping, NamedTuple, Optional

from core.platform_compat import IS_WINDOWS, PROC_ROOT, has_procfs

logger = logging.getLogger(__name__)


# ── Verdicts ──────────────────────────────────────────────────────────────
OWNED = "owned"
GONE = "gone"
# : pid recycled to stranger; never signal
FOREIGN = "foreign"
UNVERIFIABLE = "unverifiable"

SIGNALLABLE = frozenset({OWNED})


# ── Inspection mechanisms ─────────────────────────────────────────────────
MECHANISM_PROCFS = "procfs"
MECHANISM_PS = "ps"
MECHANISM_WIN32 = "win32"
MECHANISM_NONE = "none"

# failure path only: wedged `ps` must not block teardown
_PS_TIMEOUT_S = 5

_PROC_STAT_STARTTIME_INDEX = 19


class InspectionUnavailable(RuntimeError):
    """Host cannot inspect processes. Raised (not returned) so it can't read as "gone";
    :func:`verify` maps it to :data:`UNVERIFIABLE`."""

    def __init__(self, what: str) -> None:
        super().__init__(f"process inspection unavailable: cannot read {what}")
        self.what = what


def inspection_mechanism() -> str:
    """Identity mechanism on this host. Probed per call (tests swap ``PROC_ROOT``)."""
    if IS_WINDOWS:
        return MECHANISM_WIN32
    if has_procfs():
        return MECHANISM_PROCFS
    if shutil.which("ps"):
        return MECHANISM_PS
    return MECHANISM_NONE


def inspection_available() -> bool:
    return inspection_mechanism() != MECHANISM_NONE


# ── Start tokens ──────────────────────────────────────────────────────────
def _procfs_token(pid: int) -> Optional[str]:
    try:
        raw = (PROC_ROOT / str(pid) / "stat").read_text(encoding="utf-8", errors="replace")
    except (FileNotFoundError, ProcessLookupError):
        return None
    except (OSError, PermissionError) as exc:
        raise InspectionUnavailable(f"/proc/{pid}/stat ({exc})") from exc
    _, _, rest = raw.rpartition(")")
    fields = rest.split()
    try:
        ticks = fields[_PROC_STAT_STARTTIME_INDEX]
    except IndexError:
        raise InspectionUnavailable(f"/proc/{pid}/stat (unexpected layout)") from None
    try:
        boot = (PROC_ROOT / "sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    except OSError as exc:
        raise InspectionUnavailable(f"boot identity ({exc})") from exc
    if not boot:
        raise InspectionUnavailable("boot identity (empty)")
    return f"procfs:{boot}:{ticks}"


def _ps_token(pid: int) -> Optional[str]:
    try:
        completed = subprocess.run(
            ["ps", "-p", str(pid), "-o", "lstart="],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=_PS_TIMEOUT_S,
            text=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise InspectionUnavailable(f"ps -p {pid} ({exc})") from exc
    value = (completed.stdout or "").strip()
    if completed.returncode != 0:
        if not value:
            return None
        raise InspectionUnavailable(f"ps -p {pid} (exit {completed.returncode})")
    if not value:
        return None
    return f"ps:{' '.join(value.split())}"


def _win32_token(pid: int) -> Optional[str]:
    import ctypes
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return None
    try:
        creation = wintypes.FILETIME()
        exit_time = wintypes.FILETIME()
        kernel_time = wintypes.FILETIME()
        user_time = wintypes.FILETIME()
        ok = kernel32.GetProcessTimes(
            handle,
            ctypes.byref(creation),
            ctypes.byref(exit_time),
            ctypes.byref(kernel_time),
            ctypes.byref(user_time),
        )
        if not ok:
            raise InspectionUnavailable(f"GetProcessTimes({pid})")
        stamp = (int(creation.dwHighDateTime) << 32) | int(creation.dwLowDateTime)
        return f"win32:{stamp}"
    finally:
        kernel32.CloseHandle(handle)


def start_token(pid: Optional[int]) -> Optional[str]:
    """Opaque token for process now holding ``pid``; None = no process.
    Raises :class:`InspectionUnavailable` when host cannot answer. Record at launch, compare before signal."""
    if not pid:
        return None
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    if pid <= 0:
        return None
    mechanism = inspection_mechanism()
    if mechanism == MECHANISM_WIN32:
        return _win32_token(pid)
    if mechanism == MECHANISM_PROCFS:
        return _procfs_token(pid)
    if mechanism == MECHANISM_PS:
        return _ps_token(pid)
    raise InspectionUnavailable("process start time on this host")


def verify(pid: Optional[int], token: Optional[str]) -> str:
    """Is process now on ``pid`` the one ``token`` came from?
    Returns OWNED / GONE / FOREIGN / UNVERIFIABLE; only OWNED permits signal.
    Missing token = UNVERIFIABLE, never OWNED."""
    if not pid:
        return GONE
    if not token:
        return UNVERIFIABLE
    try:
        current = start_token(pid)
    except InspectionUnavailable as exc:
        logger.warning("process_ownership: cannot verify pid %s: %s", pid, exc)
        return UNVERIFIABLE
    if current is None:
        return GONE
    return OWNED if current == str(token) else FOREIGN


def verify_record(
    record: Mapping[str, Any], *, pid_key: str = "pid", token_key: str = "start_token",
) -> str:
    """:func:`verify` against stored record (reaper helper)."""
    return verify((record or {}).get(pid_key), (record or {}).get(token_key))


def capture(pid: Optional[int]) -> dict[str, Any]:
    """Identity fields to persist at launch. Both keys always; ``start_token`` None if unavailable."""
    try:
        token = start_token(pid)
    except InspectionUnavailable as exc:
        logger.warning("process_ownership: launched pid %s without an identity: %s", pid, exc)
        token = None
    return {"pid": int(pid) if pid else None, "start_token": token}


# ── The process table ─────────────────────────────────────────────────────
class ProcessInfo(NamedTuple):
    pid: int
    ppid: int
    command: str


_PROC_STAT_PPID_INDEX = 1


def _procfs_process_table() -> dict[int, ProcessInfo]:
    if not has_procfs():
        raise InspectionUnavailable(f"the process table via {PROC_ROOT}")
    table: dict[int, ProcessInfo] = {}
    for entry in os.listdir(PROC_ROOT):
        if not entry.isdigit():
            continue
        pid = int(entry)
        try:
            raw = (PROC_ROOT / entry / "cmdline").read_bytes()
            command = raw.replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
        except (OSError, PermissionError):
            continue
        ppid = 0
        try:
            stat = (PROC_ROOT / entry / "stat").read_text(encoding="utf-8", errors="replace")
            _, _, rest = stat.rpartition(")")
            ppid = int(rest.split()[_PROC_STAT_PPID_INDEX])
        except (OSError, PermissionError, IndexError, ValueError):
            pass
        if command:
            table[pid] = ProcessInfo(pid=pid, ppid=ppid, command=command)
    return table


def _ps_process_table() -> dict[int, ProcessInfo]:
    try:
        completed = subprocess.run(
            ["ps", "-axww", "-o", "pid=,ppid=,command="],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=_PS_TIMEOUT_S,
            text=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise InspectionUnavailable(f"ps -axww ({exc})") from exc
    if completed.returncode != 0:
        raise InspectionUnavailable(f"ps -axww (exit {completed.returncode})")
    table: dict[int, ProcessInfo] = {}
    for line in (completed.stdout or "").splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit() or not parts[1].isdigit():
            continue
        command = parts[2].strip()
        if command:
            pid = int(parts[0])
            table[pid] = ProcessInfo(pid=pid, ppid=int(parts[1]), command=command)
    return table


def process_table() -> dict[int, ProcessInfo]:
    """Every visible process by pid: parent + full command line.
    Raises :class:`InspectionUnavailable` when host cannot enumerate.
    """
    mechanism = inspection_mechanism()
    if mechanism == MECHANISM_PROCFS:
        return _procfs_process_table()
    if mechanism == MECHANISM_PS:
        return _ps_process_table()
    # Windows: no full cmdline without WMI; empty table would read "no survivors"
    raise InspectionUnavailable(f"the process table via {mechanism}")


def command_lines() -> dict[int, str]:
    """Every visible pid -> full command line."""
    return {pid: info.command for pid, info in process_table().items()}


def descendants(
    roots: "Iterable[int]", *, table: Optional[Mapping[int, ProcessInfo]] = None,
) -> list[int]:
    """Processes under ``roots`` (included), breadth-first, from one table snapshot.
    Capture before teardown (reparenting between calls loses children). Cycles end walk."""
    rows = dict(table) if table is not None else process_table()
    children: dict[int, list[int]] = {}
    for info in rows.values():
        children.setdefault(info.ppid, []).append(info.pid)

    found: list[int] = []
    seen: set[int] = set()
    queue = [int(root) for root in roots if root]
    while queue:
        pid = queue.pop(0)
        if pid in seen:
            continue
        seen.add(pid)
        found.append(pid)
        queue.extend(child for child in children.get(pid, ()) if child not in seen)
    return found
