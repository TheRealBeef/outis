"""Foreground activity gate: background work waits for UI/API traffic to settle."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, contextmanager
import contextvars
import time


_ACTIVE_REQUESTS = 0
_LAST_ACTIVITY = 0.0
_REQUEST_SEQ = 0
# Requests that change something; an open page refetching on live events only reads
_ACTIVE_WRITES = 0
_WRITE_SEQ = 0
_LAST_WRITE = 0.0
_READ_METHODS = frozenset({"GET", "HEAD"})
_LAST_BROWSER_ACTIVITY = 0.0
_COND: asyncio.Condition | None = None
_COND_LOOP: asyncio.AbstractEventLoop | None = None
# Automation run past start gate; never pauses
_STARTED_AUTOMATION_RUN: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "outis_started_automation_run", default=False)


AUTOMATION_MODEL_WAIT_MODES = ("never", "slots", "wait", "cancel", "queue")
_AUTOMATION_MODEL_WAIT: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "outis_automation_model_wait", default=None)


@contextmanager
def started_automation_run(*, model_wait: str | None = None, on_wait=None):
    """Mark context as started automation run."""
    token = _STARTED_AUTOMATION_RUN.set(True)
    wait_token = _AUTOMATION_MODEL_WAIT.set(
        {"mode": model_wait if model_wait in AUTOMATION_MODEL_WAIT_MODES else "wait", "on_wait": on_wait}
        if model_wait is not None or on_wait is not None else None)
    try:
        yield
    finally:
        _AUTOMATION_MODEL_WAIT.reset(wait_token)
        _STARTED_AUTOMATION_RUN.reset(token)


_SIDE_MODEL_WORK: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "outis_side_model_work", default=False)


@contextmanager
def side_model_work():
    """Run block as side model work."""
    token = _SIDE_MODEL_WORK.set(True)
    wait_token = _AUTOMATION_MODEL_WAIT.set({"mode": "wait", "on_wait": None})
    try:
        yield
    finally:
        _AUTOMATION_MODEL_WAIT.reset(wait_token)
        _SIDE_MODEL_WORK.reset(token)


def automation_model_wait_mode() -> str | None:
    """Running automation's local-model wait mode; None outside run."""
    info = _AUTOMATION_MODEL_WAIT.get()
    return info.get("mode") if info else None


def automation_model_wait_info() -> dict | None:
    """Running automation's {mode, on_wait}; None outside run."""
    info = _AUTOMATION_MODEL_WAIT.get()
    return dict(info) if info else None


def note_automation_model_wait(reason: str | None) -> None:
    """Tell running automation its call waits or stopped. Never raises."""
    info = _AUTOMATION_MODEL_WAIT.get()
    callback = info.get("on_wait") if info else None
    if callback is None:
        return
    try:
        callback(reason)
    except Exception:
        pass


GATE_ENABLED = True


def _enabled() -> bool:
    return GATE_ENABLED


def _quiet_seconds() -> float:
    from src.constants import FOREGROUND_QUIET_SECONDS
    return FOREGROUND_QUIET_SECONDS


def _browser_active_seconds() -> float:
    """Visible browser heartbeat block time."""
    from src.constants import FOREGROUND_BROWSER_ACTIVE_SECONDS
    return FOREGROUND_BROWSER_ACTIVE_SECONDS


def _stale_foreground_seconds() -> float:
    """stream/run older than this stops counting."""
    from src.constants import FOREGROUND_STALE_SECONDS
    return FOREGROUND_STALE_SECONDS


def _condition() -> asyncio.Condition:
    global _COND, _COND_LOOP
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if _COND is None or _COND_LOOP is not loop:
        _COND = asyncio.Condition()
        _COND_LOOP = loop
    return _COND


_PASSIVE_EXACT_PATHS = {
    "/api/activity/heartbeat",
    "/api/client-perf",
    "/api/automations/notifications",
    "/api/notifications/feed",
    "/api/events/stream",
    "/api/events/presence",
    "/api/projects/events",
    "/api/live/events",
    "/api/status",
    "/api/automations/runs/recent",
    "/api/research/active",
    "/api/email/urgency-state",
    "/api/email/unread-state",
    "/api/needs-you",
    "/api/seen",
    "/api/trust/batch",
    "/api/overnight",
}

_PASSIVE_PREFIXES = (
    "/api/chat/stream_status",
    "/api/status/chat/",
    "/api/health",
    "/api/prefs",
    "/api/home/",
)


async def maybe_stop_automations_for_heartbeat(stop_background) -> bool:
    """Stop background work on browser activity if gate enabled."""
    if not _enabled():
        return False

    await stop_background(reason="browser heartbeat")
    return True


def should_track_interactive_request(path: str, method: str = "GET") -> bool:
    if not _enabled():
        return False
    if (method or "").upper() == "OPTIONS":
        return False
    if path in _PASSIVE_EXACT_PATHS:
        return False
    if any(path.startswith(prefix) for prefix in _PASSIVE_PREFIXES):
        return False
    return True


async def mark_browser_activity() -> None:
    """Record visible authenticated browser use."""
    global _LAST_BROWSER_ACTIVITY
    if not _enabled():
        return
    cond = _condition()
    async with cond:
        _LAST_BROWSER_ACTIVITY = time.monotonic()
        cond.notify_all()


def _has_recent_browser_activity(now: float | None = None) -> bool:
    ttl = _browser_active_seconds()
    if ttl <= 0 or _LAST_BROWSER_ACTIVITY <= 0:
        return False
    return ((now if now is not None else time.monotonic()) - _LAST_BROWSER_ACTIVITY) < ttl


def has_foreground_activity(now: float | None = None) -> bool:
    """True when foreground work should stop background jobs."""
    if not _enabled():
        return False
    if _SIDE_MODEL_WORK.get():
        return _has_active_chat_stream()
    t = now if now is not None else time.monotonic()
    if _ACTIVE_REQUESTS > 0:
        return True
    if _LAST_ACTIVITY > 0 and (t - _LAST_ACTIVITY) < _quiet_seconds():
        return True
    return _has_recent_browser_activity(t) or _has_active_chat_stream()


def _live_foreground_work(now: float | None = None) -> dict:
    """long-lived foreground model work {key: description}."""
    t = now if now is not None else time.monotonic()
    stale = _stale_foreground_seconds()
    live: dict = {}
    try:
        from src.chat.routes import chat as _chat_routes
        for sid, rec in list((getattr(_chat_routes, "_active_streams", {}) or {}).items()):
            rec = rec if isinstance(rec, dict) else {}
            if rec.get("status", "streaming") != "streaming":
                continue
            started = rec.get("started_monotonic")
            age = (t - started) if isinstance(started, (int, float)) else None
            if stale and age is not None and age > stale:
                continue
            live[f"stream:{sid}"] = f"chat stream {sid}" + (f" ({int(age)}s)" if age is not None else "")
    except Exception:
        pass
    try:
        from src.agent import runs as agent_runs
        for sid, run in list((getattr(agent_runs, "_RUNS", {}) or {}).items()):
            if getattr(run, "status", None) != "running":
                continue
            task = getattr(run, "task", None)
            if task is not None and task.done():
                continue
            started = getattr(run, "started_monotonic", None)
            age = (t - started) if isinstance(started, (int, float)) else None
            if stale and age is not None and age > stale:
                continue
            live[f"run:{sid}"] = f"agent run {sid}" + (f" ({int(age)}s)" if age is not None else "")
    except Exception:
        pass
    return live


def _has_active_chat_stream() -> bool:
    """Foreground model work outliving its request (detached streams)."""
    return bool(_live_foreground_work())


def request_activity() -> tuple:
    """(writes in flight, writes ever started, monotonic of the last one); overnight queue. Reads are left out: a
    page left open refetches whenever a job saves something."""
    return _ACTIVE_WRITES, _WRITE_SEQ, _LAST_WRITE


def foreground_activity_reasons(now: float | None = None) -> list:
    """Why Outis counts as busy (empty = idle)."""
    if not _enabled():
        return []
    t = now if now is not None else time.monotonic()
    reasons = []
    if _ACTIVE_REQUESTS > 0:
        reasons.append(f"{_ACTIVE_REQUESTS} request(s) in progress")
    if _LAST_ACTIVITY > 0 and (t - _LAST_ACTIVITY) < _quiet_seconds():
        reasons.append(f"request {t - _LAST_ACTIVITY:.1f}s ago")
    if _has_recent_browser_activity(t):
        reasons.append(f"browser tab active {t - _LAST_BROWSER_ACTIVITY:.0f}s ago")
    reasons.extend(_live_foreground_work(t).values())
    return reasons


class ForegroundSnapshot(frozenset):
    """long-lived foreground work at one moment."""

    request_seq = None
    browser_at = 0.0


def foreground_snapshot() -> frozenset:
    """long-lived foreground work now."""
    snap = ForegroundSnapshot(_live_foreground_work())
    snap.request_seq = _REQUEST_SEQ
    snap.browser_at = _LAST_BROWSER_ACTIVITY
    return snap


def has_new_foreground_activity(baseline: frozenset, now: float | None = None) -> bool:
    """Foreground activity new since ``baseline``."""
    if not _enabled():
        return False
    t = now if now is not None else time.monotonic()
    seq = getattr(baseline, "request_seq", None)
    if seq is None:
        if _ACTIVE_REQUESTS > 0:
            return True
        if _LAST_ACTIVITY > 0 and (t - _LAST_ACTIVITY) < _quiet_seconds():
            return True
        if _has_recent_browser_activity(t):
            return True
    else:
        if _REQUEST_SEQ > seq:
            return True
        if _LAST_BROWSER_ACTIVITY > float(getattr(baseline, "browser_at", 0.0) or 0.0) \
                and _has_recent_browser_activity(t):
            return True
    return bool(set(_live_foreground_work(t)) - set(baseline or ()))


def max_wait_seconds() -> float:
    """Scheduler max wait (automation_max_wait_minutes; 0 = no bound)."""
    from src.automations.run_gate import max_wait_seconds as _automation_max_wait
    return _automation_max_wait()


@asynccontextmanager
async def track_interactive_request(path: str = "", method: str = ""):
    global _ACTIVE_REQUESTS, _LAST_ACTIVITY, _REQUEST_SEQ, _ACTIVE_WRITES, _WRITE_SEQ, _LAST_WRITE
    if not _enabled():
        yield
        return

    write = (method or "").upper() not in _READ_METHODS
    cond = _condition()
    async with cond:
        _ACTIVE_REQUESTS += 1
        _REQUEST_SEQ += 1
        _LAST_ACTIVITY = time.monotonic()
        if write:
            _ACTIVE_WRITES += 1
            _WRITE_SEQ += 1
            _LAST_WRITE = _LAST_ACTIVITY
        cond.notify_all()
    try:
        yield
    finally:
        async with cond:
            _ACTIVE_REQUESTS = max(0, _ACTIVE_REQUESTS - 1)
            _LAST_ACTIVITY = time.monotonic()
            if write:
                _ACTIVE_WRITES = max(0, _ACTIVE_WRITES - 1)
                _LAST_WRITE = _LAST_ACTIVITY
            cond.notify_all()


async def wait_for_interactive_quiet(label: str = "") -> bool:
    """Wait until foreground quiet. True if it waited."""
    if not _enabled() or _STARTED_AUTOMATION_RUN.get():  # Started runs never pause
        return False

    quiet = _quiet_seconds()
    max_wait = max_wait_seconds()
    deadline = time.monotonic() + max_wait if max_wait > 0 else None
    cond = _condition()
    waited = False

    while True:
        async with cond:
            now = time.monotonic()
            quiet_remaining = quiet - (now - _LAST_ACTIVITY)
            active_stream = _has_active_chat_stream()
            browser_active = _has_recent_browser_activity(now)
            if _ACTIVE_REQUESTS <= 0 and quiet_remaining <= 0 and not active_stream and not browser_active:
                return waited

            waited = True
            timeout = 0.25 if (_ACTIVE_REQUESTS > 0 or active_stream or browser_active) else min(max(quiet_remaining, 0.05), 0.5)
            if deadline is not None:
                remaining = deadline - now
                if remaining <= 0:
                    return waited
                timeout = min(timeout, remaining)
            try:
                await asyncio.wait_for(cond.wait(), timeout=timeout)
            except asyncio.TimeoutError:
                pass
