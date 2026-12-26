"""Automations that run in the overnight window. The automation stays an automation (history, pause, Activity,
failure handling, run modes); the queue only decides when its due run starts.

A due run of an automation with ``overnight`` set (schedule due check, or an event / webhook / chain start) joins
the queue as one ``automation_run`` job instead of starting; the schedule moves on as if it had run, so a run that
did not fit tonight stays queued (carried over) and the next night's due run finds it (one job, not two).
Built-ins carry ``overnight`` {rank, yields, after} in ``HOUSEKEEPING_DEFAULTS``: rank = order they join in,
``after`` = built-in actions whose queued run goes first, ``yields`` = the run may be stopped when the user comes
back and started again later (incremental passes that continue where they stopped); other runs, once started,
finish (their own foreground policy applies, as for any automation).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional, Set

from src import constants as C

logger = logging.getLogger(__name__)

STARTING: Set[str] = set()
QUEUE_RUNS: Set[str] = set()
USER_RANK = 1000


def meta(automation: Any) -> Dict[str, Any]:
    """{"rank", "yields", "after"} of an overnight automation."""
    action = str(getattr(automation, "action", "") or "")
    if (getattr(automation, "automation_type", "") or "") == "action" and action:
        try:
            from src.automations.scheduler.defaults import HOUSEKEEPING_DEFAULTS
            spec = (HOUSEKEEPING_DEFAULTS.get(action) or {}).get("overnight")
        except Exception:
            spec = None
        if isinstance(spec, dict):
            return {"rank": int(spec.get("rank") or 0), "yields": bool(spec.get("yields")),
                    "after": list(spec.get("after") or [])}
    return {"rank": USER_RANK, "yields": False, "after": []}


def rank(automation: Any) -> int:
    return meta(automation)["rank"] if getattr(automation, "overnight", None) else 0


def may_swap(automation_id: str) -> bool:
    """A queue-started run may load the model it needs (wait mode never)."""
    if automation_id not in QUEUE_RUNS:
        return False
    from src.overnight.worker import allow_swap
    return allow_swap()


def wants_queue(automation: Any) -> bool:
    return bool(getattr(automation, "overnight", None)) and str(getattr(automation, "id", "")) not in STARTING


def enqueue_due(automation: Any) -> Optional[Dict[str, Any]]:
    """Queue the automation's due run (an open job for it is reused). None when the queue refuses."""
    from src.overnight.store import enqueue
    try:
        return enqueue("automation_run", {"automation_id": str(automation.id)}, getattr(automation, "owner", None),
                       created_by="automation", title=str(getattr(automation, "name", "") or ""))
    except ValueError as exc:
        logger.warning("Overnight queue refused automation %s: %s", getattr(automation, "id", "?"), exc)
        return None


def defer_start(automation_id: str, source: str = "") -> bool:
    """Event / webhook / chain start of an overnight automation: queue it instead. True when queued."""
    if automation_id in STARTING:
        return False
    from core.database import Automation, SessionLocal
    with SessionLocal() as db:
        automation = db.query(Automation).filter(Automation.id == automation_id).first()
        if automation is None or not wants_queue(automation):
            return False
        if source in ("event", "webhook") and (automation.trigger_type or "schedule") != source:
            return False
        return enqueue_due(automation) is not None


def after_ids(owner: Optional[str], actions: List[str]) -> List[str]:
    """Automation ids of ``owner``'s built-ins with these actions."""
    if not actions:
        return []
    from core.database import Automation, SessionLocal
    with SessionLocal() as db:
        rows = db.query(Automation.id).filter(Automation.action.in_(list(actions)),
                                              Automation.owner == owner if owner else Automation.owner.is_(None)).all()
        return [r[0] for r in rows]


def planned(owner: Optional[str], until_utc) -> List[Dict[str, Any]]:
    """Overnight automations of ``owner`` due before ``until_utc`` (naive UTC), in rank order."""
    from core.database import Automation, SessionLocal
    with SessionLocal() as db:
        q = db.query(Automation).filter(Automation.overnight.is_(True), Automation.status == "active",
                                        Automation.next_run.isnot(None), Automation.next_run <= until_utc)
        q = q.filter(Automation.owner == owner) if owner else q.filter(Automation.owner.is_(None))
        rows = sorted(q.all(), key=lambda a: (rank(a), a.next_run, a.name or ""))
        from core.timefmt import iso_utc
        from datetime import timezone
        return [{"automation_id": a.id, "title": a.name or "", "joins_at": iso_utc(a.next_run.replace(tzinfo=timezone.utc)),
                 "rank": rank(a)} for a in rows]


async def run(ctx) -> str:
    """``automation_run`` job: start the automation's run now and wait for it to end."""
    from src.overnight.kinds import JobError
    from src.overnight import worker
    sched = worker._SCHEDULER
    aid = str(ctx.payload.get("automation_id") or "")
    if sched is None:
        raise JobError("The automation scheduler is not running in this process.")
    from core.database import Automation, AutomationRun, SessionLocal
    with SessionLocal() as db:
        automation = db.query(Automation).filter(Automation.id == aid).first()
        if automation is None:
            raise JobError("The automation is gone.")
        if (automation.status or "active") != "active":
            return f"Skipped: {automation.name} is paused."
        info = meta(automation)
        if not automation.overnight:
            info = {**info, "yields": False}
        name = automation.name or aid
    if sched.is_busy(aid):
        raise worker.Pause("Waits: this automation is running already")
    stopped = ""
    with ctx.shield():
        STARTING.add(aid)
        QUEUE_RUNS.add(aid)
        try:
            started = await sched.run_automation_now(aid, source="schedule")
            if not started:
                raise worker.Pause("Waits: the automation could not start now (paused or held)")
            ctx.progress(note=f"{name}: running")
            STARTING.discard(aid)
            while sched.is_busy(aid):
                if ctx.stop_reason == "cancel" or (ctx.stop_reason and info["yields"]):
                    stopped = ctx.stop_reason
                    reason = ("Stopped: its overnight queue job was cancelled" if stopped == "cancel"
                              else "Stopped for you: the overnight queue runs it again later")
                    await sched.stop_for_restart(aid, reason)
                    break
                await asyncio.sleep(1.0)
        finally:
            STARTING.discard(aid)
            QUEUE_RUNS.discard(aid)
    if stopped:
        ctx.check()
    with SessionLocal() as db:
        last = (db.query(AutomationRun).filter(AutomationRun.automation_id == aid)
                .order_by(AutomationRun.started_at.desc()).first())
        status = (last.status if last else "") or "finished"
        run_id = last.id if last else ""
    ctx.result(f"{name}: {status}", "#open=automations", run_id=run_id, status=status)
    if status in ("error", "failed"):
        raise JobError(f"{name}: the run failed (see its run in Automations).")
    return f"{name}: {status}"
