""""Clear old runs" and Trash of cleared runs."""
from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional
from core.jsonutil import loads_or

ACTIVE_STATUSES = ("queued", "running")
MODES = ("older", "keep")


class RunTrashError(Exception):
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


def clamp(mode: str, value: Any) -> int:
    """Clear's N, clamped to caps (>= 1)."""
    from src.constants import (
        AUTOMATION_RUNS_CLEAR_DEFAULT_DAYS, AUTOMATION_RUNS_CLEAR_DEFAULT_KEEP,
        AUTOMATION_RUNS_CLEAR_MAX_DAYS, AUTOMATION_RUNS_CLEAR_MAX_KEEP,
    )
    default, cap = ((AUTOMATION_RUNS_CLEAR_DEFAULT_DAYS, AUTOMATION_RUNS_CLEAR_MAX_DAYS) if mode == "older"
                    else (AUTOMATION_RUNS_CLEAR_DEFAULT_KEEP, AUTOMATION_RUNS_CLEAR_MAX_KEEP))
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = default
    return max(1, min(cap, n))


def _finished(db, automation_id: str) -> List[Any]:
    from core.database import AutomationRun
    return (db.query(AutomationRun).filter(AutomationRun.automation_id == automation_id,
                                     AutomationRun.status.notin_(ACTIVE_STATUSES))
            .order_by(AutomationRun.started_at.desc()).all())


def kept_run_ids(automation, finished: List[Any]) -> set:
    """Run ids no clear may take (``finished`` newest first)."""
    if not finished:
        return set()
    keep = {finished[0].id}
    last_ok = getattr(automation, "last_success_at", None)
    ack = next((r for r in finished if getattr(r, "dismissed_at", None)), None)
    if ack is not None and (last_ok is None or (ack.started_at and ack.started_at > last_ok)):
        keep.add(ack.id)
    return keep


def kept_ids_for(db, automation_ids: Iterable[str]) -> set:
    """Kept run ids of these automations."""
    from core.database import Automation, AutomationRun
    keep: set = set()
    for automation_id in {t for t in automation_ids if t}:
        base = db.query(AutomationRun).filter(AutomationRun.automation_id == automation_id, AutomationRun.status.notin_(ACTIVE_STATUSES))
        newest = base.order_by(AutomationRun.started_at.desc()).first()
        if newest is None:
            continue
        ack = base.filter(AutomationRun.dismissed_at.isnot(None)).order_by(AutomationRun.started_at.desc()).first()
        automation = db.query(Automation).filter(Automation.id == automation_id).first()
        keep |= kept_run_ids(automation, [newest] + ([ack] if ack is not None and ack.id != newest.id else []))
    return keep


def without_kept(db, runs: Iterable[Any]) -> List[Any]:
    """``runs`` minus each automation's kept runs (``kept_run_ids``)."""
    runs = [r for r in runs if r is not None]
    keep = kept_ids_for(db, {r.automation_id for r in runs})
    return [r for r in runs if r.id not in keep]


def clearable_count(db, run_query) -> int:
    """Runs of ``run_query`` a "Clear all of this kind" would move (minus kept)."""
    from core.database import AutomationRun
    total = run_query.count()
    if not total:
        return 0
    automation_ids = [t for (t,) in run_query.with_entities(AutomationRun.automation_id).distinct().all()]
    keep = kept_ids_for(db, automation_ids)
    kept_here = run_query.filter(AutomationRun.id.in_(list(keep))).count() if keep else 0
    return max(0, total - kept_here)


def runs_to_clear(db, automation, mode: str, value: Any, *, now: Optional[datetime] = None) -> List[Any]:
    """Runs a clear would trash, newest first."""
    if mode not in MODES:
        raise RunTrashError("mode must be 'older' or 'keep'")
    n = clamp(mode, value)
    finished = _finished(db, automation.id)
    if len(finished) <= 1:
        return []
    keep = kept_run_ids(automation, finished)
    if mode == "older":
        cutoff = (now or _utcnow()) - timedelta(days=n)
        picked = [r for r in finished[1:] if r.started_at and r.started_at < cutoff]
    else:
        picked = finished[n:]
    return [r for r in picked if r.id not in keep]


def trash_runs(db, runs: Iterable[Any], *, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Trash ``runs``, one batch per automation. Commits.

    Returns [{"id", "automation_id", "automation_name", "count"}].
    """
    from core.database import Automation, AutomationRun, AutomationRunTrash, row_snapshot
    by_automation: Dict[str, List[Any]] = {}
    for r in runs:
        if r is None or r.status in ACTIVE_STATUSES:
            continue
        by_automation.setdefault(r.automation_id, []).append(r)
    out: List[Dict[str, Any]] = []
    when = now or _utcnow()
    for automation_id, rows in by_automation.items():
        automation = db.query(Automation).filter(Automation.id == automation_id).first()
        starts = [r.started_at for r in rows if r.started_at]
        batch = AutomationRunTrash(
            id="rt_" + secrets.token_urlsafe(10), owner=getattr(automation, "owner", None) or None,
            automation_id=automation_id, automation_name=getattr(automation, "name", None) or "Automation", count=len(rows),
            oldest_at=min(starts) if starts else None, newest_at=max(starts) if starts else None,
            rows_json=json.dumps([row_snapshot(r) for r in rows]), trashed_at=when,
        )
        db.add(batch)
        db.query(AutomationRun).filter(AutomationRun.id.in_([r.id for r in rows])).delete(synchronize_session=False)
        out.append({"id": batch.id, "automation_id": automation_id, "automation_name": batch.automation_name, "count": len(rows)})
    db.commit()
    return out


def clear_old(db, automation, mode: str, value: Any, *, dry_run: bool = False,
              now: Optional[datetime] = None) -> Dict[str, Any]:
    """Clear old runs. Returns {"count", "batch_id", "mode", "value"}."""
    picked = runs_to_clear(db, automation, mode, value, now=now)
    out = {"count": len(picked), "batch_id": None, "mode": mode, "value": clamp(mode, value)}
    if dry_run or not picked:
        return out
    batches = trash_runs(db, picked, now=now)
    out["batch_id"] = batches[0]["id"] if batches else None
    return out


# ── Trash source (src/data/trash.py "automation_runs") ────────────────────

def _range_text(row) -> str:
    def day(dt):
        return dt.strftime("%Y-%m-%d") if dt else "?"
    if row.oldest_at and row.newest_at and day(row.oldest_at) != day(row.newest_at):
        return f"{day(row.oldest_at)} to {day(row.newest_at)}"
    return day(row.newest_at or row.oldest_at)


def trash_list(owner: Optional[str], limit: Optional[int] = None) -> List[Dict[str, Any]]:
    from core.database import SessionLocal, AutomationRunTrash
    with SessionLocal() as db:
        q = db.query(AutomationRunTrash)
        if owner:
            q = q.filter(AutomationRunTrash.owner == owner)
        q = q.order_by(AutomationRunTrash.trashed_at.desc())
        if limit is not None:
            q = q.limit(int(limit))
        return [{"id": r.id,
                 "title": f"{r.count} run{'' if r.count == 1 else 's'} of {r.automation_name or 'Automation'}",
                 "detail": f"Automation runs, {_range_text(r)}",
                 "deleted_at": _iso(r.trashed_at)} for r in q.all()]


def _batch(db, owner: Optional[str], batch_id: str):
    from core.database import AutomationRunTrash
    row = db.query(AutomationRunTrash).filter(AutomationRunTrash.id == str(batch_id or "")).first()
    if row is None or not _owner_ok(row.owner, owner):
        raise RunTrashError("Runs not found in the Trash.", 404)
    return row


def restore(owner: Optional[str], batch_id: str) -> Dict[str, Any]:
    """Restore cleared batch; runs keep ids."""
    from core.database import Automation, SessionLocal, AutomationRun, row_from_snapshot
    with SessionLocal() as db:
        row = _batch(db, owner, batch_id)
        automation = db.query(Automation).filter(Automation.id == row.automation_id).first()
        if automation is None:
            raise RunTrashError("The automation was deleted, so its runs can't come back.", 409)
        try:
            items = loads_or(row.rows_json, [])
        except ValueError:
            items = []
        ids = [str(i.get("id")) for i in items if isinstance(i, dict) and i.get("id")]
        present = {r.id for r in db.query(AutomationRun.id).filter(AutomationRun.id.in_(ids)).all()} if ids else set()
        restored = 0
        for item in items:
            if not isinstance(item, dict) or not item.get("id") or str(item["id"]) in present:
                continue
            item = dict(item, automation_id=row.automation_id)
            db.add(row_from_snapshot(AutomationRun, item))
            restored += 1
        db.delete(row)
        db.commit()
        return {"automation_id": row.automation_id, "restored": restored}


def purge(owner: Optional[str], batch_id: str) -> None:
    from core.database import SessionLocal
    with SessionLocal() as db:
        db.delete(_batch(db, owner, batch_id))
        db.commit()


def forget(automation_id: str) -> int:
    """Drop Trash entries of deleted automation. Returns count."""
    from core.database import SessionLocal, AutomationRunTrash
    with SessionLocal() as db:
        n = db.query(AutomationRunTrash).filter(AutomationRunTrash.automation_id == str(automation_id or "")).delete(
            synchronize_session=False)
        db.commit()
        return int(n or 0)
