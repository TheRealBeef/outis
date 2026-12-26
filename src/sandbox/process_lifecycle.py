"""Process lifecycle: identity, liveness, signalling, verified death.

Fail closed: signal only when OWNED; UNVERIFIABLE never death; EPERM probe = alive;
server's own group never signalled.
"""

from __future__ import annotations

import asyncio
import logging
import os
import select
import signal
import subprocess
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Iterable, Mapping, Optional, Sequence

from core import platform_compat
from core.platform_compat import IS_WINDOWS, pid_alive

from src.sandbox import process_ownership

logger = logging.getLogger(__name__)

OWNED = process_ownership.OWNED
GONE = process_ownership.GONE
FOREIGN = process_ownership.FOREIGN
UNVERIFIABLE = process_ownership.UNVERIFIABLE

POLL_S = 0.05
KILL_WAIT_S = 1.0


# ── Receipt ───────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class TerminationOutcome:
    """Whether target is actually gone, not whether signalled."""

    dead: bool
    escalated: bool
    survivors: tuple[int, ...] = ()
    mechanism: str = ""
    ownership: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "dead": self.dead,
            "escalated": self.escalated,
            "survivors": list(self.survivors),
            "mechanism": self.mechanism,
            "ownership": self.ownership,
        }


# ── Identity ──────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ProcessIdentity:
    """Process as durable claim: pid slot + its occupant.
    ``start_token`` binds pid to one process per boot; no token = UNVERIFIABLE, never signals."""

    pid: int
    start_token: Optional[str]
    pgid: Optional[int] = None

    @classmethod
    def capture(cls, pid: int, *, pgid: Optional[int] = None) -> "ProcessIdentity":
        """Identity of current ``pid`` holder; take at launch or snapshot."""
        return cls(pid=int(pid), start_token=process_ownership.capture(pid)["start_token"],
                   pgid=pgid)

    @classmethod
    def from_record(
        cls, record: Mapping[str, Any], *, pid_key: str = "pid",
        token_key: str = "start_token", pgid_key: str = "pgid",
    ) -> Optional["ProcessIdentity"]:
        """Identity a durable record claims, or None."""
        record = record or {}
        try:
            pid = int(record.get(pid_key) or 0)
        except (TypeError, ValueError):
            pid = 0
        if pid <= 0:
            return None
        try:
            pgid = int(record.get(pgid_key) or 0) or None
        except (TypeError, ValueError):
            pgid = None
        return cls(pid=pid, start_token=record.get(token_key) or None, pgid=pgid)

    def verdict(self) -> str:
        return process_ownership.verify(self.pid, self.start_token)

    def owned(self) -> bool:
        return self.verdict() == OWNED

    def exited(self) -> bool:
        """True once named process observably ended.
        GONE / FOREIGN / zombie = ended; UNVERIFIABLE is not."""
        verdict = self.verdict()
        if verdict in (GONE, FOREIGN):
            return True
        return verdict == OWNED and is_zombie(self.pid)

    def to_record(self) -> dict[str, Any]:
        return {"pid": self.pid, "start_token": self.start_token, "pgid": self.pgid}


@dataclass(frozen=True)
class Observation:
    """Process facts bound to identity read from."""

    identity: ProcessIdentity
    facts: Any


def observe(pid: int, read: Callable[[int], Any]) -> Optional[Observation]:
    """Read facts about ``pid`` bound to that process; None if exited / reissued mid-read."""
    try:
        before = process_ownership.start_token(pid)
    except process_ownership.InspectionUnavailable:
        before = None
        unverifiable = True
    else:
        unverifiable = False
        if before is None:
            return None
    facts = read(pid)
    if facts is None:
        return None
    if not unverifiable:
        try:
            after = process_ownership.start_token(pid)
        except process_ownership.InspectionUnavailable:
            after, before = None, None
        else:
            if after != before:
                return None
    return Observation(identity=ProcessIdentity(pid=int(pid), start_token=before), facts=facts)


def bind_descendants(
    roots: Iterable[int], *, exclude: Iterable[int] = (),
) -> list[Observation]:
    """Processes under ``roots``, each bound to identity. No token: reportable, never signallable.
    Raises process_ownership.InspectionUnavailable (no process table).
    """
    roots = [int(root) for root in roots if root]
    excluded = {int(pid) for pid in exclude}
    first = process_ownership.process_table()
    candidates = [pid for pid in process_ownership.descendants(roots, table=first)
                  if pid not in excluded]
    tokens: dict[int, Optional[str]] = {}
    for pid in candidates:
        try:
            token = process_ownership.start_token(pid)
        except process_ownership.InspectionUnavailable:
            tokens[pid] = None  # reportable, never signallable
            continue
        if token is not None:
            tokens[pid] = token
    second = process_ownership.process_table()
    confirmed = set(process_ownership.descendants(roots, table=second))
    bound: list[Observation] = []
    for pid in candidates:
        if pid not in tokens or pid not in confirmed or pid not in second or pid not in first:
            continue
        if second[pid].ppid != first[pid].ppid:
            continue
        token = tokens[pid]
        if token is not None:
            verdict = process_ownership.verify(pid, token)
            if verdict in (GONE, FOREIGN):
                continue
            if verdict != OWNED:
                token = None
        bound.append(Observation(identity=ProcessIdentity(pid=pid, start_token=token),
                                 facts=second[pid]))
    return bound


def is_zombie(pid: Optional[int]) -> bool:
    """True when procfs says ``pid`` state ``Z``; False if unknown."""
    if not pid or not platform_compat.has_procfs():
        return False
    try:
        raw = (platform_compat.PROC_ROOT / str(int(pid)) / "stat").read_text(
            encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return False
    fields = raw.rpartition(")")[2].split()
    return bool(fields) and fields[0] == "Z"


# ── Groups ────────────────────────────────────────────────────────────────
def own_pgid() -> int:
    try:
        return os.getpgid(0)
    except (OSError, AttributeError):  # pragma: no cover
        return -1


def pgid_of(pid: Optional[int]) -> Optional[int]:
    """Process group of ``pid``, or None. Read before leader reaped."""
    if not pid or IS_WINDOWS:
        return None
    try:
        return os.getpgid(int(pid))
    except (OSError, ProcessLookupError, ValueError, AttributeError):
        return None


def group_present(pgid: Optional[int], *, own: Optional[int] = None) -> bool:
    """True while any process remains in ``pgid``.
    Only ProcessLookupError proves empty (EPERM = live). Own group never reported."""
    if not pgid or pgid <= 0 or IS_WINDOWS:
        return False
    if pgid == (own_pgid() if own is None else own):
        return False
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except OSError:
        return True


def signal_group(pid: Optional[int], pgid: Optional[int], sig: int, *,
                 own: Optional[int] = None) -> bool:
    """Signal whole group, else leader alone. Returns delivered.
    Server's own group never signalled."""
    if pgid and pgid > 0 and pgid != (own_pgid() if own is None else own):
        try:
            os.killpg(pgid, sig)
            return True
        except ProcessLookupError:
            pass
        except OSError:
            pass  # group refused; try lone pid
    if pid:
        try:
            os.kill(int(pid), sig)
            return True
        except (OSError, ValueError):
            pass
    return False


def reap_if_child(pid: Optional[int]) -> None:
    """Reap zombie we parented, so "alive" means running.
    Sync teardown only; awaited child reaped by its waiter."""
    if not pid or IS_WINDOWS:
        return
    try:
        os.waitpid(int(pid), os.WNOHANG)
    except (ChildProcessError, OSError, ValueError):
        pass


def tree_gone(pid: Optional[int], pgid: Optional[int], *, reap: bool = False,
              own: Optional[int] = None) -> bool:
    if reap:
        reap_if_child(pid)
    return not group_present(pgid, own=own) and not pid_alive(pid)


def group_ownership_verdict(
    pid: Optional[int], pgid: Optional[int], token: Optional[str], *,
    pgid_of: Callable[[Optional[int]], Optional[int]] = pgid_of,
) -> str:
    """May recorded (pid, pgid, token) be signalled as group?
    Leader must verify and still own recorded pgid; else UNVERIFIABLE."""
    verdict = process_ownership.verify(pid, token)
    if verdict == OWNED and not IS_WINDOWS and pgid and pgid_of(pid) != pgid:
        return UNVERIFIABLE
    return verdict


# ── pidfd ─────────────────────────────────────────────────────────────────
def pidfd_supported() -> bool:
    return hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal")


def open_pidfd(pid: Optional[int]) -> Optional[int]:
    """pidfd for ``pid``, or None (unsupported / gone).
    Verify identity after opening: then handle is that process."""
    if not pid or not pidfd_supported():
        return None
    try:
        return os.pidfd_open(int(pid))
    except (OSError, ValueError):
        return None


def pidfd_exited(fd: int) -> bool:
    return bool(select.select([fd], [], [], 0)[0])


def pidfd_signal(fd: int, sig: int) -> bool:
    try:
        signal.pidfd_send_signal(fd, sig)
        return True
    except OSError:
        return False


def close_fd(fd: Optional[int]) -> None:
    if fd is not None:
        try:
            os.close(fd)
        except OSError:
            pass


# ── Windows ───────────────────────────────────────────────────────────────
def taskkill_tree(pid: int) -> None:
    """``taskkill /F /T``: Windows has only forced tree kill."""
    try:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        logger.warning("process_lifecycle: taskkill failed for pid %s", pid, exc_info=True)


# ── Escalation ────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Escalation:
    """Escalation result. ``refusal`` = caller re-gate result."""

    dead: bool
    escalated: bool
    refusal: Any = None


def term_kill_steps(grace_s: float, kill_wait_s: float = KILL_WAIT_S) -> tuple[tuple[int, float], ...]:
    """POSIX ladder: SIGTERM, ``grace_s``, SIGKILL, ``kill_wait_s``."""
    return ((signal.SIGTERM, max(float(grace_s), 0.0)),
            (signal.SIGKILL, max(float(kill_wait_s), 0.0)))


def escalate(
    gone: Callable[[], bool],
    send: Callable[[int], Optional[bool]],
    *,
    steps: Sequence[tuple[int, float]],
    poll_s: float = POLL_S,
    precheck: bool = True,
    before_step: Optional[Callable[[int], Any]] = None,
) -> Escalation:
    """Signal through ``steps`` until ``gone()``; report observed outcome. Sync.
    ``before_step`` re-verifies identity before each later step; non-None aborts as :attr:`Escalation.refusal`.
    """
    escalated = False
    for index, (sig, wait_s) in enumerate(steps):
        if (precheck or index) and gone():
            return Escalation(dead=True, escalated=escalated)
        if index:
            escalated = True
            if before_step is not None:
                refusal = before_step(sig)
                if refusal is not None:
                    return Escalation(dead=False, escalated=escalated, refusal=refusal)
        if send(sig) is False:
            break
        deadline = time.monotonic() + max(wait_s, 0.0)
        while time.monotonic() < deadline and not gone():
            time.sleep(poll_s)
    return Escalation(dead=gone(), escalated=escalated)


async def escalate_async(
    gone: Callable[[], bool],
    send: Callable[[int], Optional[bool]],
    *,
    steps: Sequence[tuple[int, float]],
    wait: Optional[Callable[[], Awaitable[Any]]] = None,
    poll_s: float = POLL_S,
    precheck: bool = False,
    before_step: Optional[Callable[[int], Any]] = None,
    wait_floor_s: float = 0.05,
) -> Escalation:
    """:func:`escalate` for child this coroutine owns; ``wait()`` awaited per step."""
    escalated = False
    loop = asyncio.get_running_loop()
    for index, (sig, wait_s) in enumerate(steps):
        if (precheck or index) and gone():
            return Escalation(dead=True, escalated=escalated)
        if index:
            escalated = True
            if before_step is not None:
                refusal = before_step(sig)
                if refusal is not None:
                    return Escalation(dead=False, escalated=escalated, refusal=refusal)
        if send(sig) is False:
            break
        window = max(wait_s, wait_floor_s if wait is not None else 0.0)
        deadline = loop.time() + window
        if wait is not None:
            try:
                await asyncio.wait_for(wait(), timeout=max(deadline - loop.time(), 0.0))
            except (asyncio.TimeoutError, ProcessLookupError, ChildProcessError):
                pass
        while loop.time() < deadline and not gone():
            await asyncio.sleep(poll_s)
    return Escalation(dead=gone(), escalated=escalated)


# ── Snapshot identities ───────────────────────────────────────────────────
@dataclass(frozen=True)
class IdentitySweep:
    """Per-identity :func:`terminate_identities` result.
    ``killed`` signalled + exited; ``survivors`` still live; ``unverified`` never signalled.
    """

    killed: tuple[int, ...] = ()
    survivors: tuple[int, ...] = ()
    unverified: tuple[int, ...] = ()

    @property
    def dead(self) -> bool:
        return not self.survivors and not self.unverified


def signal_identity(identity: ProcessIdentity, sig: int) -> bool:
    """Signal ``identity`` only while it re-verifies OWNED; no token / uninspectable never."""
    if identity.verdict() != OWNED:
        return False
    try:
        os.kill(identity.pid, sig)
        return True
    except (OSError, ValueError):
        return False


def terminate_identities(
    identities: Iterable[ProcessIdentity],
    *,
    steps: Sequence[tuple[int, float]],
    poll_s: float = POLL_S,
) -> IdentitySweep:
    """Escalate across snapshot of identified processes. Fresh verify before every signal."""
    targets = list(dict.fromkeys(identities))
    unverified = [ident for ident in targets if ident.verdict() == UNVERIFIABLE]
    pending = [ident for ident in targets if ident not in unverified and not ident.exited()]
    signalled: list[ProcessIdentity] = []
    for sig, wait_s in steps:
        pending = [ident for ident in pending if not ident.exited()]
        if not pending:
            break
        for ident in pending:
            if signal_identity(ident, sig) and ident not in signalled:
                signalled.append(ident)
        deadline = time.monotonic() + max(wait_s, 0.0)
        while time.monotonic() < deadline and any(not ident.exited() for ident in pending):
            time.sleep(poll_s)
    survivors: list[int] = []
    for ident in pending:
        if ident.exited():
            continue
        if ident.verdict() == UNVERIFIABLE:
            unverified.append(ident)
        else:
            survivors.append(ident.pid)
    return IdentitySweep(
        killed=tuple(ident.pid for ident in signalled if ident.pid not in survivors
                     and ident not in unverified),
        survivors=tuple(survivors),
        unverified=tuple(dict.fromkeys(ident.pid for ident in unverified)),
    )


# ── Compatibility teardown ────────────────────────────────────────────────
def terminate_tree(
    pid: Optional[int],
    *,
    pgid: Optional[int] = None,
    start_token: Optional[str] = None,
    require_identity: bool = False,
    grace_s: float = 2.0,
    mechanism: Optional[str] = None,
) -> TerminationOutcome:
    """Escalating group teardown for non-grant pid.
    ``require_identity``: no signal unless :func:`group_ownership_verdict` passes.
    """
    name = mechanism or ("windows_tree" if IS_WINDOWS else "process_group")
    try:
        pid = int(pid) if pid else 0
    except (TypeError, ValueError):
        pid = 0
    if pid <= 0:
        return TerminationOutcome(dead=True, escalated=False, mechanism=name)
    if not pgid:
        pgid = pgid_of(pid)

    def refusal() -> Optional[TerminationOutcome]:
        if not require_identity:
            return None
        verdict = group_ownership_verdict(pid, pgid, start_token)
        if verdict == OWNED:
            return None
        if verdict == GONE:
            alive = group_present(pgid)
            return TerminationOutcome(dead=not alive, escalated=False, mechanism=name,
                                      survivors=(pgid,) if alive and pgid else (),
                                      ownership=verdict)
        # never list foreign / unidentified pid as survivor
        return TerminationOutcome(dead=False, escalated=False, mechanism=name, ownership=verdict)

    refused = refusal()
    if refused is not None:
        return refused
    if IS_WINDOWS:
        taskkill_tree(pid)
        deadline = time.monotonic() + max(grace_s, 0.0)
        while time.monotonic() < deadline and pid_alive(pid):
            time.sleep(POLL_S)
        return TerminationOutcome(dead=not pid_alive(pid), escalated=True, mechanism=name)
    result = escalate(
        lambda: tree_gone(pid, pgid, reap=True),
        lambda sig: signal_group(pid, pgid, sig),
        steps=term_kill_steps(grace_s),
        before_step=lambda _sig: refusal(),
    )
    if result.refusal is not None:
        return result.refusal
    survivors = () if result.dead else tuple(dict.fromkeys(v for v in (pid, pgid) if v))
    return TerminationOutcome(dead=result.dead, escalated=result.escalated,
                              survivors=survivors, mechanism=name)
