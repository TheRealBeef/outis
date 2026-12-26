"""Task changes from background jobs.

Every call applies directly; the run's net changes = one ``TaskChangeRun`` row, undone together
(creates -> Trash, deletes -> restored, updates -> prior values; items changed since are skipped).
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from src.constants import TASK_CHANGE_RUNS_KEEP, TASK_CHANGE_RUNS_LIST
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

INVITATION = "invitation"
CREATING = ("duplicate", "use_template")
_SNAP = ("list_id", "parent_id", "column_id", "kind", "title", "content", "desc", "start_at", "due_at", "all_day",
         "timezone", "rrule", "repeat_from", "reminders", "priority", "tags", "status", "completed_at", "checklist",
         "sort_order", "deleted_at", "undo_due_at", "undo_start_at", "undo_checklist", "undo_at")
_RESTORE = tuple(f for f in _SNAP if f != "deleted_at")
_VERB = {"created": "Added", "updated": "Changed", "deleted": "Deleted"}


class BatchError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def created_id(result: Dict[str, Any]) -> Optional[str]:
    """New task id from an add result."""
    text = str((result or {}).get("output") or "")
    m = re.search(r"#todo-([A-Za-z0-9_-]+)\)", text) or re.search(r"\(id: ([0-9a-f]{32})\)", text)
    return m.group(1) if m else None


def ok(result: Dict[str, Any]) -> bool:
    return isinstance(result, dict) and result.get("exit_code", 0) == 0 and not result.get("error")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    from core.database import utc_iso
    return utc_iso(dt, z=True)


def _val(v: Any) -> Any:
    return v.isoformat() if isinstance(v, datetime) else v


def _snaps(owner: str, ids: List[str]) -> Dict[str, Optional[Dict[str, Any]]]:
    """{id: fields | None (missing / other owner)}."""
    from core.database import SessionLocal, TaskItem
    ids = [i for i in dict.fromkeys(ids) if i]
    if not ids:
        return {}
    with SessionLocal() as db:
        rows = {r.id: r for r in db.query(TaskItem).filter(TaskItem.id.in_(ids)).all()}
    return {i: ({f: _val(getattr(rows[i], f)) for f in _SNAP} if i in rows and rows[i].owner == owner else None)
            for i in ids}


async def _targets(call: Dict[str, Any]) -> List[str]:
    """Existing task ids a call may change."""
    if str(call.get("action") or "").lower() == INVITATION:
        try:
            from src.mail.calendar_import import invitation_targets
            return await invitation_targets(call)
        except Exception:  # noqa: BLE001
            logger.debug("invitation targets unknown", exc_info=True)
            return []
    tid = call.get("id") or call.get("task_id")
    return [str(tid)] if tid else []


def _touched(call: Dict[str, Any], result: Dict[str, Any]) -> List[str]:
    if not ok(result):
        return []
    made = [str(i) for i in (result.get("created_ids") or []) if i]
    return list(dict.fromkeys([str(i) for i in (result.get("id"), result.get("uid"), created_id(result)) if i] + made))


async def _run(owner: str, call: Dict[str, Any]) -> Dict[str, Any]:
    from src.tools.impl.todos import run_task_action
    try:
        if str(call.get("action") or "").lower() == INVITATION:
            from src.mail.calendar_import import run_call
            result = await run_call(owner, call)
        else:
            link = call.get("email_link")
            result = await run_task_action(json.dumps({k: v for k, v in call.items() if k != "email_link"}),
                                           owner=owner)
            if isinstance(link, dict) and isinstance(result, dict) and ok(result) and created_id(result):
                from src.mail.pollers import _note_calendar_uid
                _note_calendar_uid(str(link.get("message_id") or ""), str(link.get("owner") or ""),
                                   created_id(result))
    except Exception as exc:  # noqa: BLE001  # one failed call never stops the run
        logger.warning("background task change failed", exc_info=True)
        result = {"error": f"{type(exc).__name__}", "exit_code": 1}
    return result if isinstance(result, dict) else {"error": str(result), "exit_code": 1}


def _changes(first: Dict[str, Optional[Dict[str, Any]]], last: Dict[str, Optional[Dict[str, Any]]],
             made: set) -> List[Dict[str, Any]]:
    out = []
    for tid, after in last.items():
        if after is None:
            continue
        before = first.get(tid)
        if tid not in first and tid not in made:
            continue
        if before is None:
            change = None if after.get("deleted_at") else "created"
        elif not before.get("deleted_at") and after.get("deleted_at"):
            change = "deleted"
        elif before.get("deleted_at") or before == after:
            change = None
        else:
            change = "updated"
        if change:
            out.append({"id": tid, "change": change, "title": str(after.get("title") or "")[:200],
                        "before": before, "after": after})
    return out


async def apply(owner: str, calls: List[Dict[str, Any]], *, job: str, label: str,
                untrusted: bool = False) -> Dict[str, Any]:
    """``owner``: Tasks owner. ``calls``: task-engine args (todos.run_task_action), run in order.
    Returns ``{"results": [one per call], "run": run view | None}`` (None = nothing changed)."""
    calls = [dict(c) for c in calls if isinstance(c, dict)]
    if not calls:
        return {"results": [], "run": None}
    first: Dict[str, Optional[Dict[str, Any]]] = {}
    last: Dict[str, Optional[Dict[str, Any]]] = {}
    made: set = set()
    results = []
    try:
        for call in calls:
            before = _snaps(owner, [t for t in (await _targets(call)) if t not in first and t not in made])
            first.update(before)
            result = await _run(owner, call)
            results.append(result)
            touched = _touched(call, result)
            if not before and str(call.get("action") or "").lower() in ("add", "create", INVITATION):
                made.update(t for t in touched if t not in first)
            elif str(call.get("action") or "").lower() in CREATING:
                made.update(t for t in (result.get("created_ids") or []) if t not in first)
            last.update(_snaps(owner, list(dict.fromkeys(list(before) + touched))))
    finally:
        run = _record(owner, _changes(first, last, made), job=job, label=label, untrusted=untrusted,
                      stopped=len(results) < len(calls), total=len(calls))
    return {"results": results, "run": run}


def _record(owner: str, changes: List[Dict[str, Any]], *, job: str, label: str, untrusted: bool,
            stopped: bool = False, total: int = 0) -> Optional[Dict[str, Any]]:
    if not changes:
        return None
    from core.database import SessionLocal, TaskChangeRun
    try:
        with SessionLocal() as db:
            row = TaskChangeRun(id="tr_" + uuid.uuid4().hex[:16], owner=owner or "", job=str(job or "")[:60],
                                label=str(label or "")[:120], untrusted=bool(untrusted),
                                changes=json.dumps(changes, ensure_ascii=False), created_at=_now(),
                                undo_result=json.dumps({"stopped": total}) if stopped else None)
            db.add(row)
            db.flush()
            old = (db.query(TaskChangeRun.id).filter(TaskChangeRun.owner == (owner or ""))
                   .order_by(TaskChangeRun.created_at.desc()).offset(TASK_CHANGE_RUNS_KEEP).all())
            if old:
                db.query(TaskChangeRun).filter(TaskChangeRun.id.in_([r[0] for r in old])).delete(
                    synchronize_session=False)
            db.commit()
            return _public(row)
    except Exception:  # noqa: BLE001  # changes stand; only the Undo is lost
        logger.warning("task change run not recorded", exc_info=True)
        return None


def _public(row) -> Dict[str, Any]:
    changes = loads_or(row.changes, [])
    extra = loads_or(row.undo_result, {}) or {}
    counts: Dict[str, int] = {}
    for c in changes:
        counts[c["change"]] = counts.get(c["change"], 0) + 1
    out = {"id": row.id, "job": row.job, "label": row.label, "count": len(changes), "counts": counts,
           "items": [{"id": c.get("id"), "change": c["change"], "title": c.get("title") or ""} for c in changes],
           "lines": [f'{_VERB.get(c["change"], "Changed")} "{c.get("title") or "task"}"' for c in changes],
           "outside_content": bool(row.untrusted), "created_at": _iso(row.created_at),
           "undone_at": _iso(row.undone_at)}
    if extra.get("stopped"):
        out["stopped"] = int(extra["stopped"])
    if row.undone_at is not None:
        out["undone"] = int(extra.get("undone") or 0)
        out["skipped"] = list(extra.get("skipped") or [])
    return out


def summary(run: Optional[Dict[str, Any]]) -> str:
    """"3 added, 1 changed" for a job's result line."""
    if not run:
        return ""
    names = {"created": "added", "updated": "changed", "deleted": "deleted"}
    return ", ".join(f"{n} {names.get(k, k)}" for k, n in (run.get("counts") or {}).items())


def recent(owner: str, limit: int = TASK_CHANGE_RUNS_LIST) -> List[Dict[str, Any]]:
    from core.database import SessionLocal, TaskChangeRun
    with SessionLocal() as db:
        rows = (db.query(TaskChangeRun).filter(TaskChangeRun.owner == (owner or ""))
                .order_by(TaskChangeRun.created_at.desc()).limit(max(1, int(limit))).all())
        return [_public(r) for r in rows]


def undone_ids(run_ids) -> set:
    """Of ``run_ids``, those undone (or dropped)."""
    return set(undone_counts(run_ids))


def undone_counts(run_ids) -> Dict[str, int]:
    """Of ``run_ids``, undone (or dropped) ones -> tasks put back (dropped: 0)."""
    from core.database import SessionLocal, TaskChangeRun
    ids = {str(i) for i in run_ids if i}
    if not ids:
        return {}
    with SessionLocal() as db:
        rows = db.query(TaskChangeRun.id, TaskChangeRun.undone_at, TaskChangeRun.undo_result) \
            .filter(TaskChangeRun.id.in_(ids)).all()
    live = {r[0] for r in rows if r[1] is None}
    done = {}
    for r in rows:
        if r[1] is not None:
            res = loads_or(r[2], {})
            done[r[0]] = int(res.get("undone") or 0) if isinstance(res, dict) else 0
    return {i: done.get(i, 0) for i in ids - live}


def get(owner: str, run_id: str) -> Dict[str, Any]:
    from core.database import SessionLocal, TaskChangeRun
    with SessionLocal() as db:
        row = db.get(TaskChangeRun, str(run_id or ""))
        if row is None or (row.owner or "") != (owner or ""):
            raise BatchError("Task changes not found.", 404)
        return _public(row)


def _parse(field: str, value: Any) -> Any:
    if isinstance(value, str) and (field.endswith("_at")):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return value


def undo(owner: str, run_id: str) -> Dict[str, Any]:
    """Revert the whole run; items changed since (or gone) are skipped and named."""
    from core.database import SessionLocal, TaskChangeRun, TaskItem
    from src.tasks import external, write
    owner = owner or ""
    undone, skipped = 0, []
    with write.owner_lock(owner), SessionLocal() as db:
        row = db.get(TaskChangeRun, str(run_id or ""))
        if row is None or (row.owner or "") != owner:
            raise BatchError("Task changes not found.", 404)
        from src.data.run_records import claim_column
        if not claim_column(db, TaskChangeRun, row.id, "undone_at", _now()):
            raise BatchError("These task changes are undone already.", 409)
        for c in reversed(loads_or(row.changes, [])):
            item = db.get(TaskItem, str(c.get("id") or ""))
            now = {f: _val(getattr(item, f)) for f in _SNAP} if item is not None and item.owner == owner else None
            if now is None or now != c.get("after"):
                skipped.append(str(c.get("title") or "task"))
                continue
            try:
                if c["change"] == "created":
                    write.delete_item(db, owner, item.id)
                elif c["change"] == "deleted":
                    write.restore_item(db, owner, item.id)
                else:
                    for f in _RESTORE:
                        setattr(item, f, _parse(f, (c.get("before") or {}).get(f)))
                    write._mark(item, "update")
                    db.flush()
                undone += 1
            except write.TodoError:
                skipped.append(str(c.get("title") or "task"))
        extra = loads_or(row.undo_result, {}) or {}
        row.undo_result = json.dumps({**extra, "undone": undone, "skipped": skipped}, ensure_ascii=False)
        db.commit()
        db.refresh(row)
        out = _public(row)
    try:
        external.changed(owner)
    except Exception:  # noqa: BLE001
        logger.debug("task sync nudge failed", exc_info=True)
    return out


def note_on_automation_run(run: Optional[Dict[str, Any]], run_id: Optional[str] = None) -> None:
    """Run's task changes on its automation run record: Activity's Undo reverts the whole run.
    ``run_id`` None = current automation run, if any."""
    if not run:
        return
    if run_id is None:
        try:
            from src.automations import scheduler
            if scheduler.current_automation_run() is None:
                return
            run_id = (scheduler._RUN_INFO.get() or {}).get("run_id")
        except Exception:  # noqa: BLE001
            return
    if not run_id:
        return
    from src.data import housekeeping_runs
    names = {"created": "created", "updated": "changed", "deleted": "deleted"}
    items = [housekeeping_runs.item(names.get(c["change"], "changed"), c.get("title") or "task", kind="task")
             for c in run.get("items") or []]
    housekeeping_runs.save(run_id, housekeeping_runs.new_record(
        "tasks", items, [{"op": "task_run", "id": run["id"]}]))
