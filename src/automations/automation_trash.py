"""Deleted automations go to Trash."""
from __future__ import annotations

import json
import logging
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from core.database import row_from_snapshot, row_snapshot
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

SOURCE = "automations"
_OPEN_RUN_STATUSES = ("running", "queued", "pending")


class AutomationTrashError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    from core.database import utc_iso
    return utc_iso(dt, timespec="seconds")


def _owner_ok(row_owner: Optional[str], owner: Optional[str]) -> bool:
    from core.owner_identity import owns
    return owns(row_owner, owner, empty="all")


def _drop_side_state(automation_id: str) -> None:
    for module, func in (("held_calls", "clear"), ("incidents", "forget")):
        try:
            getattr(__import__(f"src.automations.{module}", fromlist=[func]), func)(automation_id)
        except Exception:
            logger.debug("automation delete: %s.%s failed", module, func, exc_info=True)


def cancel_live_run(automation_id: str) -> bool:
    """Cancel executor for automation_id. True if cancelled."""
    import asyncio
    try:
        from src.automations.event_bus import get_automation_scheduler
        sched = get_automation_scheduler()
        handle = (getattr(sched, "_automation_handles", None) or {}).get(automation_id) if sched is not None else None
        if handle is None or handle.done():
            return False
        try:
            here = asyncio.get_running_loop()
        except RuntimeError:
            here = None
        loop = handle.get_loop()
        if here is loop:
            if handle is asyncio.current_task():
                return False
            if not handle.cancelling():
                handle.cancel()
        else:
            loop.call_soon_threadsafe(handle.cancel)
        return True
    except Exception:
        logger.debug("automation delete: live run not cancelled", exc_info=True)
        return False


def _defer_self_delete(automation_id: str) -> bool:
    """Own run trashes at run end. True when queued."""
    try:
        from src.automations.event_bus import get_automation_scheduler
        from src.automations.scheduler import current_automation_run
        info = current_automation_run()
        sched = get_automation_scheduler()
        if not info or info.get("automation_id") != automation_id or sched is None:
            return False
        sched._attr("_self_deletes", set).add(automation_id)
        return True
    except Exception:
        logger.debug("automation delete: self-delete not deferred", exc_info=True)
        return False


def trash_automation(db, automation, *, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Trash automation. Commits.

    Returns {"id", "automation_id", "name", "runs", "cancelled"}; own run: id None, "deferred": True.
    """
    from core.database import AutomationRun
    automation_id, name = automation.id, automation.name or "Automation"
    runs = db.query(AutomationRun).filter(AutomationRun.automation_id == automation_id).count()
    if _defer_self_delete(automation_id):
        return {"id": None, "automation_id": automation_id, "name": name, "runs": runs, "cancelled": False,
                "deferred": True}
    out = _trash_without_commit(db, automation, now=now)
    db.commit()
    _drop_side_state(automation_id)
    return {"id": out["id"], "automation_id": automation_id, "name": name, "runs": runs, "cancelled": out["cancelled"]}


def purge_automation(db, automation) -> None:
    """Hard delete (test-run vehicle). Commits."""
    automation_id = automation.id
    cancel_live_run(automation_id)
    db.delete(automation)
    db.commit()
    _drop_side_state(automation_id)
    _forget_runs(automation_id)


def _forget_runs(automation_id: str) -> None:
    """Purged for good: cleared runs, notification entries and Activity links to it go."""
    try:
        from src.automations import run_trash
        run_trash.forget(automation_id)
    except Exception:
        logger.debug("automation purge: cleared runs not dropped", exc_info=True)
    try:
        from core import activity_log
        from src.notify import feed
        feed.forget_automation(automation_id)
        activity_log.forget_links(f"#open=automation:{automation_id}")
    except Exception:
        logger.debug("automation purge: notification entries not dropped", exc_info=True)


# ── Trash source (src/data/trash.py "automations") ────────────────────────

def trash_list(owner: Optional[str], limit: Optional[int] = None) -> List[Dict[str, Any]]:
    from core.database import AutomationTrash, SessionLocal
    with SessionLocal() as db:
        q = db.query(AutomationTrash)
        if owner:
            q = q.filter(AutomationTrash.owner == owner)
        q = q.order_by(AutomationTrash.trashed_at.desc())
        if limit is not None:
            q = q.limit(int(limit))
        out = []
        for r in q.all():
            try:
                n = len(loads_or(r.runs_json, []))
            except ValueError:
                n = 0
            out.append({"id": r.id, "title": r.automation_name or "Automation",
                        "detail": f"Automation, {n} run{'' if n == 1 else 's'}",
                        "deleted_at": _iso(r.trashed_at)})
        return out


def _entry(db, owner: Optional[str], entry_id: str):
    from core.database import AutomationTrash
    row = db.query(AutomationTrash).filter(AutomationTrash.id == str(entry_id or "")).first()
    if row is None or not _owner_ok(row.owner, owner):
        raise AutomationTrashError("Automation not found in the Trash.", 404)
    return row


def restore(owner: Optional[str], entry_id: str) -> Dict[str, Any]:
    """Restore automation with id and runs."""
    from core.database import Automation, Session as DbSession, SessionLocal, AutomationRun
    with SessionLocal() as db:
        row = _entry(db, owner, entry_id)
        if db.query(Automation.id).filter(Automation.id == row.automation_id).first() is not None:
            raise AutomationTrashError("An automation with this id exists again.", 409)
        data = loads_or(row.automation_json, {})
        if not data:
            raise AutomationTrashError("This Trash entry is unreadable.", 409)
        automation = row_from_snapshot(Automation, dict(data, id=row.automation_id, owner=row.owner))
        replaced = _replace_reseeded_builtin(db, automation)
        if automation.session_id and db.query(DbSession.id).filter(DbSession.id == automation.session_id).first() is None:
            automation.session_id = None
        if automation.then_automation_id and db.query(Automation.id).filter(
                Automation.id == automation.then_automation_id).first() is None:
            automation.then_automation_id = None
        if automation.webhook_token and automation.webhook_token in {
                t for (t,) in db.query(Automation.webhook_token).filter(Automation.webhook_token.isnot(None))}:
            automation.webhook_token = None
        paused = False
        if (automation.trigger_type or "schedule") == "schedule" and automation.status == "active":
            try:
                from src.automations.scheduler import _resolve_automation_timezone, compute_next_run
                automation.next_run = compute_next_run(
                    automation.schedule, automation.scheduled_time, automation.scheduled_day, automation.scheduled_date,
                    cron_expression=automation.cron_expression, tz_name=_resolve_automation_timezone(db, automation))
            except Exception:
                logger.warning("automation restore: next_run not recomputed", exc_info=True)
                automation.next_run = None
            if automation.next_run is None:
                automation.status, paused = "paused", True
        automation.retry_attempt = 0
        db.add(automation)
        db.flush()
        runs = 0
        for item in loads_or(row.runs_json, []):
            if not isinstance(item, dict) or not item.get("id"):
                continue
            if db.query(AutomationRun.id).filter(AutomationRun.id == str(item["id"])).first() is not None:
                continue
            run = row_from_snapshot(AutomationRun, dict(item, automation_id=row.automation_id))
            if (run.status or "running") in _OPEN_RUN_STATUSES:
                run.error = f"Interrupted: automation deleted while {run.status or 'running'}"
                run.status = "aborted"
                run.finished_at = run.finished_at or row.trashed_at or _utcnow()
                run.waiting_reason = None
            db.add(run)
            runs += 1
        links = [str(i) for i in loads_or(row.links_json, []) if i]
        if links:
            (db.query(Automation)
             .filter(Automation.id.in_(links), Automation.then_automation_id.is_(None))
             .update({"then_automation_id": row.automation_id}, synchronize_session=False))
        automation_id = row.automation_id
        db.delete(row)
        db.commit()
        out = {"automation_id": automation_id, "runs": runs, "paused": paused}
        if replaced:
            out["replaced"] = replaced
        return out


def _replace_reseeded_builtin(db, automation) -> Optional[Dict[str, Any]]:
    """Trash built-in copy re-seeded since delete. No commit.

    Returns Trash entry for Undo, else None."""
    from core.database import Automation
    if (automation.automation_type or "") != "action" or not automation.action:
        return None
    try:
        from src.automations.scheduler import HOUSEKEEPING_DEFAULTS
    except Exception:
        return None
    if automation.action not in HOUSEKEEPING_DEFAULTS:
        return None
    q = db.query(Automation).filter(Automation.automation_type == "action", Automation.action == automation.action,
                                       Automation.id != automation.id)
    q = q.filter(Automation.owner == automation.owner) if automation.owner else q.filter(
        (Automation.owner.is_(None)) | (Automation.owner == ""))
    live = q.all()
    if not live:
        return None
    entries = [_trash_without_commit(db, other) for other in live]
    first = entries[0]
    return {"source": SOURCE, "id": first["id"], "title": first["name"], "ids": [e["id"] for e in entries]}


def _trash_without_commit(db, automation, *, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Trash row for automation + runs + chain links."""
    from core.database import Automation, AutomationTrash, AutomationRun, Session as DbSession
    from src.constants import AUTOMATIONS_CHAT_FOLDER
    automation_id, name = automation.id, automation.name or "Automation"
    cancelled = cancel_live_run(automation_id)
    runs = db.query(AutomationRun).filter(AutomationRun.automation_id == automation_id).all()
    links = [r[0] for r in db.query(Automation.id).filter(Automation.then_automation_id == automation_id).all()]
    entry_id = "at_" + secrets.token_urlsafe(10)
    db.add(AutomationTrash(
        id=entry_id, owner=automation.owner or None, automation_id=automation_id, automation_name=name,
        automation_json=json.dumps(row_snapshot(automation)), runs_json=json.dumps([row_snapshot(r) for r in runs]),
        links_json=json.dumps(links), trashed_at=now or _utcnow()))
    db.query(AutomationRun).filter(AutomationRun.automation_id == automation_id).delete(synchronize_session=False)
    if automation.session_id:
        db.query(DbSession).filter(DbSession.id == automation.session_id).update(
            {DbSession.folder: AUTOMATIONS_CHAT_FOLDER}, synchronize_session=False)
    db.delete(automation)
    db.flush()
    return {"id": entry_id, "automation_id": automation_id, "name": name, "cancelled": cancelled}


def purge(owner: Optional[str], entry_id: str) -> None:
    from core.database import Automation, SessionLocal
    with SessionLocal() as db:
        row = _entry(db, owner, entry_id)
        automation_id = row.automation_id
        live = db.query(Automation.id).filter(Automation.id == automation_id).first() is not None
        db.delete(row)
        db.commit()
    if not live:
        _forget_runs(automation_id)
