"""Overnight queue worker. One job at a time, only while Outis is idle (and inside the overnight window when
one is set); the user coming back stops the job at its next safe checkpoint and it resumes later.

Idle = no request that changes something (tracker of the foreground gate; passive paths do not count), no live chat
stream or agent run, no running automation, for ``overnight_idle_minutes``. A visible tab's heartbeat and its reads
do not count: a tab left open overnight is not the user, and it refetches whenever a job saves something. While a
job runs, a new such request or live model work counts as the user coming back. Model calls inside a job run as background work in an idle-slot
block (``llm.gate.idle_slot_only``), so a chat on a one-slot host also cancels the call itself; the job then
waits again. ``overnight_allow_model_swap`` (default on) lets a job load the model it needs while idle (wait mode
``never`` for ``swap_defer``); off = the call waits until something else loads it.
"""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import contextmanager
from datetime import datetime, time as dtime
from typing import Any, Dict, Optional

from src import constants as C
from src.overnight import store

logger = logging.getLogger(__name__)

_TASK: Optional[asyncio.Task] = None
_SCHEDULER: Any = None
_LAST_BUSY = time.monotonic()
_RUNNING: Dict[str, Any] = {}
_STATUS: Dict[str, Any] = {"waiting": "", "job": None}


class Pause(Exception):
    """Job stopped at a checkpoint; it resumes from the saved cursor."""


class Stopped(Exception):
    """Job cancelled by the user."""


def _setting(key: str, default: Any) -> Any:
    try:
        from src.settings.read import setting
        value = setting(key)
        return default if value is None else value
    except Exception:
        return default


def enabled() -> bool:
    return bool(_setting("overnight_queue_enabled", True))


def idle_minutes() -> int:
    try:
        return max(0, int(_setting("overnight_idle_minutes", 15)))
    except (TypeError, ValueError):
        return 15


def allow_swap() -> bool:
    return bool(_setting("overnight_allow_model_swap", True))


def _clock(text: Any) -> Optional[dtime]:
    try:
        hh, mm = str(text or "").strip().split(":")
        return dtime(int(hh), int(mm))
    except (TypeError, ValueError):
        return None


def window() -> Optional[tuple]:
    """(from, to) wall clock in the user's zone, or None = any idle time."""
    start, end = _clock(_setting("overnight_window_from", "")), _clock(_setting("overnight_window_to", ""))
    if start is None or end is None or start == end:
        return None
    return start, end


def in_window(now_local: Optional[datetime] = None) -> bool:
    win = window()
    if win is None:
        return True
    if now_local is None:
        from core.timefmt import user_now
        now_local = user_now()
    t = now_local.time().replace(second=0, microsecond=0)
    start, end = win
    return start <= t < end if start < end else (t >= start or t < end)


def _activity() -> tuple:
    """(busy now, request sequence, monotonic of the last tracked request)."""
    try:
        from src.models import interactive_gate as ig
        active, seq, last = ig.request_activity()
        live = bool(ig._live_foreground_work())
    except Exception:
        return False, 0, 0.0
    return bool(active > 0 or live), seq, last


def _automation_running() -> bool:
    """An automation run the queue did not start (it has the model; the queue waits, without resetting idle)."""
    sched = _SCHEDULER
    if sched is None:
        return False
    try:
        from src.overnight.automations import QUEUE_RUNS
        return bool(set(getattr(sched, "_running_now", None) or ()) - QUEUE_RUNS)
    except Exception:
        return False


def idle_seconds(now: Optional[float] = None) -> float:
    global _LAST_BUSY
    t = time.monotonic() if now is None else now
    busy, _seq, last = _activity()
    if busy:
        _LAST_BUSY = t
        return 0.0
    return max(0.0, t - max(_LAST_BUSY, last or 0.0))


def blocked_reason(now: Optional[float] = None) -> str:
    """Why no job may start now ("" = may start)."""
    if not enabled():
        return "The overnight queue is off (Settings > Automations)."
    try:
        from core import app_pause
        if app_pause.paused():
            return "Outis is paused."
    except Exception:
        pass
    if not in_window():
        win = window()
        return "Waits for the overnight window."
    need = idle_minutes() * 60
    idle = idle_seconds(now)
    if idle < need:
        return f"Waits until Outis has been idle for {idle_minutes()} min."
    if _automation_running():
        return "Waits for a running automation to finish."
    return ""


class JobContext:
    """What a kind's runner gets: payload, saved cursor, checkpoint / result / progress helpers."""

    def __init__(self, job: Dict[str, Any]):
        self.job = job
        self.id = job["id"]
        self.owner = job.get("owner")
        self.payload = dict(job.get("payload") or {})
        self.cursor = job.get("cursor")
        self.stop_reason = ""
        self.shielded = 0  # >0: inside work that must finish (thread / started run)
        self.task: Optional[asyncio.Task] = None

    def _save(self, **fields) -> None:
        def go(data):
            job = store._find(data, self.id, any_owner=True)
            if job is not None:
                job.update(fields, updated_at=store._now())
        store.update(go)

    def progress(self, done: Optional[int] = None, total: Optional[int] = None, note: Optional[str] = None) -> None:
        prog = dict(self.job.get("progress") or {})
        if done is not None:
            prog["done"] = int(done)
        if total is not None:
            prog["total"] = int(total)
        if note is not None:
            prog["note"] = str(note)[:300]
        self.job["progress"] = prog
        self._save(progress=prog)
        store._ping(self.owner)

    def checkpoint(self, cursor: Any = None, **progress) -> None:
        """Save where the job is; stop here when the user came back or cancelled."""
        if cursor is not None:
            self.cursor = cursor
            self._save(cursor=cursor)
        if progress:
            self.progress(**progress)
        self.check()

    def check(self) -> None:
        if self.stop_reason == "cancel":
            raise Stopped()
        if self.stop_reason:
            raise Pause(self.stop_reason)

    def result(self, label: str, url: str = "", **extra) -> None:
        results = list(self.job.get("results") or [])
        results.append({"label": str(label)[:300], "url": str(url or ""), **extra})
        self.job["results"] = results[-C.OVERNIGHT_RESULTS_MAX:]
        self._save(results=self.job["results"])

    @contextmanager
    def shield(self):
        """Work the watcher must not cancel mid-way (a thread, a started automation run)."""
        self.shielded += 1
        try:
            yield
        finally:
            self.shielded -= 1

    async def thread(self, fn, *args, **kw):
        """Run blocking work in a thread, never cancelled half-way; a stop takes effect after it."""
        with self.shield():
            return await asyncio.to_thread(fn, *args, **kw)


def cancel_running(job_id: str, *, pause: bool = False) -> bool:
    ctx = _RUNNING.get(job_id)
    if ctx is None:
        return False
    _stop(ctx, "Paused by you" if pause else "cancel")
    return True


def _stop(ctx: JobContext, reason: str) -> None:
    if ctx.stop_reason == "cancel":
        return
    ctx.stop_reason = reason
    if ctx.shielded <= 0 and ctx.task is not None and not ctx.task.done():
        ctx.task.cancel()


def status() -> Dict[str, Any]:
    """{"waiting": why nothing starts, "job": running job id, "idle_minutes", "window", "enabled"}."""
    win = window()
    return {"waiting": _STATUS.get("waiting") or "", "job": _STATUS.get("job"), "enabled": enabled(),
            "idle_minutes": idle_minutes(), "allow_swap": allow_swap(),
            "window": {"from": win[0].strftime("%H:%M"), "to": win[1].strftime("%H:%M")} if win else None}


def next_job() -> Optional[Dict[str, Any]]:
    """First queued job (queue order) of an owner who has not paused the queue, whose ``after`` automations
    have no open job ahead of it."""
    def pick(data):
        paused = {k for k, v in data["owners"].items() if isinstance(v, dict) and v.get("paused")}
        rows = sorted((j for j in data["jobs"] if j.get("state") == "queued"
                       and store.owner_key(j.get("owner")) not in paused), key=lambda j: j.get("position", 0))
        open_runs = {(store.owner_key(j.get("owner")), (j.get("payload") or {}).get("automation_id"))
                     for j in data["jobs"] if j.get("kind") == "automation_run"
                     and j.get("state") in C.OVERNIGHT_OPEN_STATES}
        return rows, open_runs
    rows, open_runs = store.read(pick)
    for job in rows:
        if job.get("kind") == "automation_run" and _waits_on(job, open_runs):
            continue
        return job
    return None


def _waits_on(job: Dict[str, Any], open_runs: set) -> bool:
    try:
        from core.database import Automation, SessionLocal
        from src.overnight import automations
        aid = (job.get("payload") or {}).get("automation_id")
        with SessionLocal() as db:
            row = db.query(Automation).filter(Automation.id == aid).first()
            after = automations.meta(row)["after"] if row is not None else []
        ids = automations.after_ids(job.get("owner"), after)
    except Exception:
        return False
    key = store.owner_key(job.get("owner"))
    return any((key, i) in open_runs for i in ids if i != aid)


async def run_job(job: Dict[str, Any]) -> str:
    """Run one job until it ends or yields. Returns its state after."""
    from src.overnight import kinds
    ctx = JobContext(job)
    _RUNNING[ctx.id] = ctx
    _STATUS["job"] = ctx.id
    ctx._save(state="running", started_at=job.get("started_at") or store._now(), note="", error="")
    store._ping(ctx.owner)
    _busy0, seq0, _last0 = _activity()

    ctx.task = asyncio.create_task(kinds.run(job["kind"], ctx))
    try:
        while True:
            done, _ = await asyncio.wait({ctx.task}, timeout=C.OVERNIGHT_WATCH_SECONDS)
            if done:
                break
            busy, seq, _last = _activity()
            if busy or seq != seq0:
                global _LAST_BUSY
                _LAST_BUSY = time.monotonic()
                _stop(ctx, "Paused: you came back")
            elif not in_window() or not enabled():
                _stop(ctx, "Paused: outside the overnight window" if enabled() else "Paused: the queue is off")
        state, fields = _outcome(ctx)
    finally:
        _RUNNING.pop(ctx.id, None)
        _STATUS["job"] = None
    current = store.get(ctx.id, any_owner=True) or {}
    if current.get("state") in ("cancelled", "paused") and state != "done":
        state = current["state"]
        fields = {k: v for k, v in fields.items() if k in ("attempts", "error", "cursor")}
    def go(data):
        row = store._find(data, ctx.id, any_owner=True)
        if row is not None:
            row.update(fields, state=state, updated_at=store._now())
            if state in ("done", "failed") and not row.get("finished_at"):
                row["finished_at"] = store._now()
        store.prune(data)
    store.update(go)
    store._ping(ctx.owner)
    return state


def _outcome(ctx: JobContext) -> tuple:
    task = ctx.task
    exc = None
    try:
        summary = task.result()
    except asyncio.CancelledError:
        summary, exc = None, Pause(ctx.stop_reason or "Paused: yielded to a chat")
    except (Pause, Stopped) as e:
        summary, exc = None, e
    except Exception as e:  # noqa: BLE001
        summary, exc = None, e
    if exc is None:
        note = str(summary or "")[:500]
        prog = dict(ctx.job.get("progress") or {})
        if note:
            prog["note"] = note
        return "done", {"progress": prog, "note": "", "cursor": None}
    if isinstance(exc, Stopped) or ctx.stop_reason == "cancel":
        return "cancelled", {"finished_at": store._now(), "note": ""}
    if isinstance(exc, Pause):
        state = "paused" if str(exc) == "Paused by you" else "queued"
        return state, {"note": str(exc) or "Paused"}
    attempts = int(ctx.job.get("attempts") or 0) + 1
    from src.overnight.kinds import JobError
    final = isinstance(exc, JobError) or attempts >= C.OVERNIGHT_ATTEMPTS_MAX
    logger.warning("Overnight job %s (%s) failed: %s", ctx.id, ctx.job.get("kind"), exc)
    text = str(exc) or type(exc).__name__
    if final:
        return "failed", {"attempts": attempts, "error": text[:500], "note": ""}
    return "queued", {"attempts": attempts, "error": text[:500],
                      "note": f"Failed (attempt {attempts} of {C.OVERNIGHT_ATTEMPTS_MAX}); tries again later"}


async def tick() -> Optional[str]:
    """One worker step: morning card, then at most one job. Returns the job's state or None."""
    try:
        from src.overnight import morning
        await morning.maybe_send()
    except Exception:
        logger.debug("overnight morning card failed", exc_info=True)
    why = blocked_reason()
    _STATUS["waiting"] = why
    if why:
        return None
    job = next_job()
    if job is None:
        return None
    return await run_job(job)


async def _loop() -> None:
    try:
        await asyncio.to_thread(store.recover)
    except Exception:
        logger.warning("overnight queue recovery failed", exc_info=True)
    while True:
        try:
            state = await tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("overnight queue tick failed", exc_info=True)
            state = None
        await asyncio.sleep(0.5 if state == "done" else C.OVERNIGHT_TICK_SECONDS)


def configure(*, scheduler: Any = None) -> None:
    global _SCHEDULER
    _SCHEDULER = scheduler


def start(*, scheduler: Any = None) -> None:
    global _TASK
    configure(scheduler=scheduler)
    if _TASK is None or _TASK.done():
        _TASK = asyncio.create_task(_loop())


async def stop() -> None:
    global _TASK
    task, _TASK = _TASK, None
    for ctx in list(_RUNNING.values()):
        _stop(ctx, "Paused: Outis restarted")
    if task is not None:
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass
