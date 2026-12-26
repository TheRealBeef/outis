"""Quiesce app while Reset data or import rewrites data dir.

``window(reason)``: while open ``active()`` true; one window at a time, else ``MaintenanceBusy``.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from contextlib import contextmanager
from typing import Any, Awaitable, Callable, Dict, Optional

from starlette.requests import Request

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_state: Dict[str, Any] = {"active": False, "reason": "", "since": 0.0}


class MaintenanceBusy(RuntimeError):
    """Another reset or import running."""


_scheduler: Any = None


def configure(*, scheduler: Any = None) -> None:
    global _scheduler
    if scheduler is not None:
        _scheduler = scheduler


def scheduler() -> Any:
    return _scheduler


def active() -> bool:
    return bool(_state["active"])


def status() -> Dict[str, Any]:
    with _lock:
        return dict(_state)


def _save_window(started: float, ended: float, reason: str) -> None:
    from src import constants
    from core.atomic_io import atomic_write_json
    try:
        with open(constants.DATA_MAINTENANCE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data.update({"last_started": started, "last_ended": ended, "reason": reason})
    try:
        import os
        os.makedirs(os.path.dirname(constants.DATA_MAINTENANCE_FILE), exist_ok=True)
        atomic_write_json(constants.DATA_MAINTENANCE_FILE, data, indent=2)
    except Exception:
        logger.warning("Could not save the maintenance window", exc_info=True)


def last_window_end() -> Optional[float]:
    """Unix time last reset / import finished (None: never)."""
    from src import constants
    try:
        with open(constants.DATA_MAINTENANCE_FILE, encoding="utf-8") as fh:
            value = json.load(fh).get("last_ended")
        return float(value) if value else None
    except (OSError, ValueError, TypeError, AttributeError):
        return None


@contextmanager
def window(reason: str):
    with _lock:
        if _state["active"]:
            raise MaintenanceBusy(f"Busy: {_state['reason'] or 'another data job'} is running.")
        started = time.time()
        _state.update(active=True, reason=str(reason or "")[:60], since=started)
    logger.info("Data maintenance started (%s): automations, pollers, Lookout and the wiki scan pause", reason)
    try:
        yield
    finally:
        ended = time.time()
        _save_window(started, ended, str(reason or ""))
        with _lock:
            _state.update(active=False, reason="", since=0.0)
        logger.info("Data maintenance finished (%s) after %.1fs", reason, ended - started)


def refuse_writes_during(request: Request) -> None:
    """FastAPI dependency: POST during open window gets 503."""
    if active() and getattr(request, "method", "GET") != "GET":
        from fastapi import HTTPException
        raise HTTPException(503, "Paused while your data is reset or imported; try again in a minute.")


# ── automation runs ───────────────────────────────────────────────────────

def _scheduler_loop(sched: Any):
    """Scheduler's running loop, or None."""
    task = getattr(sched, "_task", None)
    if task is None:
        return None
    try:
        loop = task.get_loop()
    except Exception:
        return None
    if loop.is_closed() or not loop.is_running():
        return None
    return loop


def on_scheduler(make: Callable[[], Awaitable[Any]], *, timeout: float) -> Any:
    """Run ``make()`` on scheduler loop from worker thread and wait. Never from scheduler loop."""
    loop = _scheduler_loop(_scheduler)
    try:
        here = asyncio.get_running_loop()
    except RuntimeError:
        here = None
    if here is not None and (loop is None or here is loop):
        raise RuntimeError("on_scheduler() needs a worker thread")
    if loop is None:
        return asyncio.run(make())
    return asyncio.run_coroutine_threadsafe(make(), loop).result(timeout)


def _abort_left_runs(message: str) -> int:
    """Mark leftover ``running`` / ``queued`` rows ``aborted``."""
    from src.data.archive import _raw_db, existing_tables
    with _raw_db() as raw:
        if "automation_runs" not in existing_tables(raw):
            return 0
        cur = raw.cursor()
        n = cur.execute(
            "UPDATE automation_runs SET status = 'aborted', error = ?, result = COALESCE(result, ?), "
            "finished_at = COALESCE(finished_at, CURRENT_TIMESTAMP) "
            "WHERE status IN ('running', 'queued')", (message, message)).rowcount
        raw.commit()
    return int(n or 0)


def cancel_automation_runs(message: str = "Cancelled: your data is being reset") -> int:
    """Cancel live automation runs; return count. Call inside window."""
    from src.constants import DATA_RESET_CANCEL_WAIT_SECONDS
    wait = float(DATA_RESET_CANCEL_WAIT_SECONDS)
    sched = _scheduler
    stopped = 0
    if sched is not None and _scheduler_loop(sched) is not None:
        async def _cancel() -> int:
            async with sched._executing_guard():
                ids = list(sched._executing)
            handles = [h for h in (sched._automation_handles.get(i) for i in ids) if h is not None and not h.done()]
            count = 0
            for automation_id in ids:
                try:
                    if await sched.stop_automation(automation_id):
                        count += 1
                except Exception:
                    logger.warning("Could not stop automation %s", automation_id, exc_info=True)
            if handles:
                _done, pending = await asyncio.wait(handles, timeout=wait)
                if pending:
                    logger.warning("%d automation run(s) did not stop in %.0fs", len(pending), wait)
            return count
        try:
            stopped = int(on_scheduler(_cancel, timeout=wait + 5) or 0)
        except Exception:
            logger.warning("Cancelling the running automations failed", exc_info=True)
    try:
        stopped += _abort_left_runs(message)
    except Exception:
        logger.warning("Could not mark the left automation runs aborted", exc_info=True)
    if stopped:
        logger.info("Data maintenance: %d automation run(s) cancelled", stopped)
    return stopped


# ── TickTick syncs ────────────────────────────────────────────────────────

def wait_task_syncs(timeout: Optional[float] = None) -> bool:
    """Wait until no TickTick pull mid-run. False on timeout."""
    try:
        from src.integrations.ticktick import sync as ticktick_sync
    except Exception:
        return True
    if timeout is None:
        from src.constants import DATA_RESET_CANCEL_WAIT_SECONDS
        timeout = float(DATA_RESET_CANCEL_WAIT_SECONDS)
    deadline = time.monotonic() + timeout
    while ticktick_sync.busy_owners():
        if time.monotonic() >= deadline:
            logger.warning("A TickTick sync is still running after %.0fs", timeout)
            return False
        time.sleep(0.1)
    return True


def resume_task_syncs() -> int:
    """After window: one sync per owner with held edits."""
    try:
        from src.integrations.ticktick import sync as ticktick_sync
    except Exception:
        return 0
    owners = ticktick_sync.take_held()
    if not owners:
        return 0

    async def _kick() -> None:
        for owner in owners:
            ticktick_sync.sync_soon(owner)
    try:
        if _scheduler_loop(_scheduler) is not None:
            on_scheduler(_kick, timeout=5)
    except Exception:
        logger.info("Held TickTick syncs not restarted", exc_info=True)
    return len(owners)
