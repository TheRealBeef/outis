"""Timeline entries scheduled as tasks.

An exactly dated entry becomes a task in the Outis-only "Timeline" list (TASK_LIST_TIMELINE);
``task_items.timeline_link`` {tl, subject, when, t, e} links both ways and ``outis_meta`` {k: tl, tl, s} rides in the
TickTick notes block when the task is mirrored. ``sync(owner)`` settles status like the wiki links
(src/vault/open_items_links.py): task done -> met, Won't do -> dropped, reopened -> open; met -> done,
missed / dropped -> Won't do, open -> reopened. ``t`` / ``e`` = the last agreed task / entry state; both changed =
the task wins. The entry's day moved -> the task's due follows; a vague date (YYYY, YYYY-Qn, YYYY-MM) turns its
mirror off (decision d: never mirrored). A gone entry leaves the task alone.
"""
from __future__ import annotations

import json
import logging
import threading
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

_LOCKS: Dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()

TASK_TO_ENTRY = {"done": "met", "wont": "dropped", "open": "open"}
ENTRY_TO_TASK = {"met": "done", "missed": "wont", "dropped": "wont", "open": "open"}


def _lock(owner: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(owner, threading.Lock())


def _task_owner(owner) -> str:
    from src.tasks.store import task_owner
    return task_owner(owner or None)


def task_state(status: Any) -> str:
    status = int(status or 0)
    return "done" if status == 2 else "wont" if status == -1 else "open"


def exact_day(when: Any) -> bool:
    from src.timeline import dates
    try:
        return dates.parse(when)[2] == "day"
    except ValueError:
        return False


def meta_for(entry: Dict[str, Any]) -> Dict[str, Any]:
    """``outis_meta`` of a scheduled entry: ids; ``n`` (subject title) only shown at the "names" detail level."""
    subj = entry.get("subject") or {}
    meta = {"k": "tl", "tl": entry["id"], "s": f"{subj.get('type')}:{subj.get('id')}"}
    if subj.get("title"):
        meta["n"] = str(subj["title"])[:120]
    return meta


def link_for(entry: Dict[str, Any], task_status: Any = 0) -> Dict[str, Any]:
    subj = entry.get("subject") or {}
    return {"tl": entry["id"], "subject": {"type": subj.get("type"), "id": subj.get("id"),
                                           "title": subj.get("title") or ""},
            "when": entry.get("when"), "t": task_state(task_status), "e": entry.get("status")}


def linked_task(owner, tl_id: str) -> Optional[Dict[str, Any]]:
    """{id, status, mirror} of the live task scheduled from entry ``tl_id``, None when none."""
    from core.database import SessionLocal, TaskItem
    towner = _task_owner(owner)
    with SessionLocal() as db:
        for row in db.query(TaskItem).filter(TaskItem.owner == towner, TaskItem.timeline_link.isnot(None),
                                             TaskItem.deleted_at.is_(None)).all():
            link = _link(row)
            if link.get("tl") == tl_id:
                return {"id": row.id, "status": int(row.status or 0), "mirror": row.mirror}
    return None


def _link(row) -> Dict[str, Any]:
    try:
        link = json.loads(row.timeline_link or "{}")
    except ValueError:
        return {}
    return link if isinstance(link, dict) else {}


def set_link(owner, task_id: str, entry: Dict[str, Any]) -> None:
    """Link the task to ``entry`` and give it the entry's Outis refs (pushed when it is mirrored)."""
    from core.database import SessionLocal, TaskItem
    from src.tasks import write
    towner = _task_owner(owner)
    with write.owner_lock(towner), SessionLocal() as db:
        row = db.get(TaskItem, task_id)
        if row is None or row.owner != towner:
            raise ValueError("task not found")
        row.timeline_link = json.dumps(link_for(entry, row.status), ensure_ascii=False)
        row.outis_meta = json.dumps(meta_for(entry), ensure_ascii=False)
        if row.remote_id and row.sync_pending not in ("create", "delete", "purge"):
            row.sync_pending = "update"
        db.commit()


# ── sync ──────────────────────────────────────────────────────────────────

def sync(owner) -> Dict[str, int]:
    """Settle every linked entry / task pair of ``owner``. Never raises."""
    key = str(owner or "")
    lock = _lock(key)
    if not lock.acquire(blocking=False):
        return {}
    try:
        return _sync(owner)
    except Exception:
        logger.warning("timeline task sync for %r failed", key, exc_info=True)
        return {}
    finally:
        lock.release()


def _sync(owner) -> Dict[str, int]:
    from core.database import SessionLocal, TaskItem
    from src.timeline import store as tl
    towner = _task_owner(owner)
    with SessionLocal() as db:
        rows = [(r.id, _link(r), int(r.status or 0), r.due_at, bool(r.all_day))
                for r in db.query(TaskItem).filter(TaskItem.owner == towner, TaskItem.timeline_link.isnot(None),
                                                   TaskItem.deleted_at.is_(None)).all()]
    out = {"entries": 0, "tasks": 0}
    if not rows:
        return out
    entry_status: Dict[str, str] = {}
    task_set: Dict[str, str] = {}
    due_set: Dict[str, str] = {}
    unmirror: list = []
    links: Dict[str, Dict[str, Any]] = {}
    for tid, link, status, _due, _all_day in rows:
        tl_id = str(link.get("tl") or "")
        if not tl_id:
            continue
        try:
            entry = tl.get_entry(owner, tl_id)
        except tl.TimelineError:
            continue
        new = dict(link)
        t_now, e_now = task_state(status), entry.get("status")
        lt, le = link.get("t"), link.get("e")
        if e_now is not None and ENTRY_TO_TASK.get(e_now) != t_now:
            if t_now != lt:  # the task changed (alone, or both did: the task wins)
                entry_status[tl_id] = e_now = TASK_TO_ENTRY[t_now]
            elif e_now != le:
                task_set[tid] = t_now = ENTRY_TO_TASK.get(e_now, "open")
        new["t"], new["e"] = t_now, e_now
        when = entry.get("when")
        if when != link.get("when"):
            if exact_day(when):
                due_set[tid] = when
            else:
                unmirror.append(tid)
            new["when"] = when
        if new != link:
            links[tid] = new
    with _sync_actor():
        for tl_id, status in entry_status.items():
            try:
                tl.update(owner, tl_id, status=status)
                out["entries"] += 1
            except Exception:
                logger.info("timeline entry %s status not set", tl_id, exc_info=True)
    if task_set or due_set or unmirror or links:
        _write_tasks(towner, task_set, due_set, unmirror, links, out)
    return out


def _write_tasks(towner: str, task_set: dict, due_set: dict, unmirror: list, links: dict, out: dict) -> None:
    from core.database import SessionLocal, TaskItem
    from src.tasks import external, write
    changed = False
    with write.owner_lock(towner), SessionLocal() as db:
        for tid, state in task_set.items():
            try:
                if state == "wont":
                    write.set_wont_do(db, towner, tid, True)
                else:
                    write.set_done(db, towner, tid, state == "done")
                out["tasks"] += 1
                changed = True
            except write.TodoError:
                pass
        for tid, day in due_set.items():
            row = db.get(TaskItem, tid)
            if row is None:
                continue
            try:
                write.update_item(db, towner, tid, {"due_at": _moved_due(row, day), "start_at": None})
                changed = True
            except write.TodoError:
                logger.info("due of timeline task %s not moved", tid, exc_info=True)
        for tid in unmirror:
            row = db.get(TaskItem, tid)
            if row is not None and row.mirror:
                write.set_mirror(db, towner, tid, "list")  # decision (d): vague dates never in TickTick
                changed = True
        for tid, link in links.items():
            row = db.get(TaskItem, tid)
            if row is not None:
                row.timeline_link = json.dumps(link, ensure_ascii=False)
        db.commit()
    if changed:
        try:
            external.changed(towner)
        except Exception:
            logger.debug("task sync push not queued", exc_info=True)


def _moved_due(row, day: str):
    """Due on ``day`` (naive UTC), keeping the task's time of day (user zone) when it has one."""
    from datetime import date, datetime, time, timezone
    from src.settings.user_time import user_timezone
    tz = user_timezone()
    at = time(0)
    if row.due_at is not None and not row.all_day:
        at = row.due_at.replace(tzinfo=timezone.utc).astimezone(tz).time()
    local = datetime.combine(date.fromisoformat(day), at, tz)
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def _sync_actor():
    from src.vault import history as vault_history
    return vault_history.default_actor("system", reason="task sync")


def tick() -> None:
    """``tasks.tick``: owners with linked tasks."""
    from core.database import SessionLocal, TaskItem
    try:
        with SessionLocal() as db:
            owners = {o or "" for (o,) in db.query(TaskItem.owner).filter(
                TaskItem.timeline_link.isnot(None), TaskItem.deleted_at.is_(None)).distinct()}
    except Exception:
        owners = set()
    for owner in owners:
        sync(owner or None)


def on_tasks_changed(owner) -> None:
    """``tasks.changed``: a local task write; settle its links now (off the caller's thread)."""
    from core import off_loop
    try:
        off_loop.fire(sync, owner or None)
    except Exception:
        logger.debug("timeline task sync not started", exc_info=True)

