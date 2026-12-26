"""Completed tasks later deleted in TickTick -> Trash here.

Open lists never show completed tasks, so a completed task deleted in TickTick (bulk clean-outs)
is caught by a sweep: once per ``TICKTICK_COMPLETED_SWEEP_HOURS``, local done tasks are checked
window by window against ``/task/completed`` (``TICKTICK_COMPLETED_SWEEP_WINDOW_DAYS`` each, at most
``TICKTICK_COMPLETED_SWEEP_WINDOWS`` per pull; cursor in sync state). Absent from its window = deleted
there, after a GET (404 / ``deleted`` / still done in that window = gone, to the Trash; reopened or completed
at another time = stays). At most ``TICKTICK_SWEEP_GETS_PER_PULL`` GETs per pull: a big clean-out carries
on over the next pulls (cursor stays at the first unchecked task; checked-and-live ids skipped for the round).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from src.constants import (
    TICKTICK_COMPLETED_SWEEP_HOURS, TICKTICK_COMPLETED_SWEEP_WINDOW_DAYS, TICKTICK_COMPLETED_SWEEP_WINDOWS,
    TICKTICK_COMPLETED_WINDOW_MAX, TICKTICK_GET_CONCURRENCY, TICKTICK_SWEEP_GETS_PER_PULL,
)
from src.integrations.ticktick.client import TickTickClient, TickTickError
from src.integrations.ticktick.mapping import format_date, parse_date

logger = logging.getLogger(__name__)

STATE_AT = "completed_sweep_at"
STATE_CURSOR = "completed_sweep_cursor"
STATE_LIVE = "completed_sweep_live"
_PAD = timedelta(days=1)


def _day(value: datetime) -> datetime:
    return value.replace(hour=0, minute=0, second=0, microsecond=0)


def candidates(db, owner: str, since: datetime | None, skip: set) -> list[tuple[str, datetime]]:
    """(remote id, completed_at) of synced done tasks in readable lists, oldest first."""
    from core.database import TaskItem, TaskList
    from src.tasks.fields import STATUS_DONE
    lists = {l.id: l for l in db.query(TaskList).filter(TaskList.owner == owner).all()}
    q = db.query(TaskItem.remote_id, TaskItem.completed_at, TaskItem.list_id, TaskItem.mirror,
                 TaskItem.mirror_list).filter(
        TaskItem.owner == owner, TaskItem.status == STATUS_DONE, TaskItem.remote_id.isnot(None),
        TaskItem.deleted_at.is_(None), TaskItem.completed_at.isnot(None),
        (TaskItem.sync_pending.is_(None)) | (TaskItem.sync_pending == ""))
    if since is not None:
        q = q.filter(TaskItem.completed_at >= since)
    out = []
    from src.integrations.ticktick.sync import mirror_target
    for remote_id, done_at, list_id, mirror, mirror_list in q.order_by(TaskItem.completed_at).all():
        lst = lists.get(list_id)
        if mirror and lst is not None and lst.local_only:
            lst = mirror_target(mirror_list, lists)
        if remote_id in skip or lst is None or not lst.remote_id or lst.closed or lst.deleted_at is not None:
            continue
        out.append((remote_id, done_at))
    return out


def due(state: dict, now: datetime) -> bool:
    if state.get(STATE_CURSOR):
        return True
    last = state.get(STATE_AT)
    try:
        return not last or now - datetime.fromisoformat(last) >= timedelta(hours=TICKTICK_COMPLETED_SWEEP_HOURS)
    except ValueError:
        return True


async def _listing(client: TickTickClient, start: datetime, end: datetime) -> tuple[set, datetime] | None:
    """Completed ids of [start, end), window halved while the answer may be cut; None = unsure."""
    while True:
        rows = await client.completed_tasks(format_date(start - _PAD), format_date(end + _PAD))
        ids = {t["id"] for t in rows or [] if isinstance(t, dict) and t.get("id")}
        if len(rows or []) < TICKTICK_COMPLETED_WINDOW_MAX:
            return ids, end
        if end - start <= timedelta(days=1):
            return None
        end = start + (end - start) / 2


async def _confirm(client: TickTickClient, owner: str, remote_ids: list[str],
                   windows: dict[str, tuple[datetime, datetime]]) -> list[str]:
    """GET each absent task: 404 / deleted / still completed in its window = gone."""
    from src.tasks.fields import STATUS_DONE
    lists = await asyncio.to_thread(_list_of, owner, remote_ids)
    gate = asyncio.Semaphore(TICKTICK_GET_CONCURRENCY)

    async def one(rid):
        async with gate:
            try:
                remote = await client.get_task(lists.get(rid) or "", rid)
            except TickTickError as exc:
                return rid if exc.status == 404 else None
        if not isinstance(remote, dict) or not remote.get("id") or remote.get("deleted"):
            return rid
        try:
            status = int(remote.get("status") or 0)
        except (TypeError, ValueError):
            return None
        done_at = parse_date(remote.get("completedTime"))
        start, end = windows[rid]
        if status == STATUS_DONE and done_at and start - _PAD <= done_at < end + _PAD:
            return rid
        return None
    return [rid for rid in await asyncio.gather(*(one(r) for r in remote_ids)) if rid]


def _list_of(owner: str, remote_ids: list[str]) -> dict[str, str]:
    from core.database import SessionLocal, TaskItem, TaskList
    from src.integrations.ticktick.sync import home_list
    with SessionLocal() as db:
        lists = {l.id: l for l in db.query(TaskList).filter(TaskList.owner == owner).all()}
        out = {}
        for row in db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.remote_id.in_(remote_ids)).all():
            home = home_list(row, lists)
            out[row.remote_id] = home.remote_id if home is not None else None
        return out


def trash(db, owner: str, remote_ids, now: datetime, unmirrored: list | None = None) -> int:
    """Move these synced tasks to the Trash (unsent local changes: left). A mirrored task of an Outis-only list
    stops mirroring instead and stays (decision c); its id goes to ``unmirrored``."""
    from core.database import TaskItem, TaskList
    from src.integrations.ticktick.sync import _mirror_off, _mirrored
    n = 0
    lists = {l.id: l for l in db.query(TaskList).filter(TaskList.owner == owner).all()}
    for row in db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.remote_id.in_(list(remote_ids)),
                                         TaskItem.deleted_at.is_(None)).all():
        if row.sync_pending:
            continue
        if _mirrored(row, lists.get(row.list_id)):
            _mirror_off(row)
            if unmirrored is not None:
                unmirrored.append(row.id)
            continue
        row.deleted_at = now
        n += 1
    return n


async def sweep(owner: str, client: TickTickClient, state: dict, *, seen: set, now: datetime) -> dict:
    """One pull's share of the sweep -> {"state": updates, "counts": {...}}; {} when not due."""
    from core.database import SessionLocal
    if not due(state, now):
        return {}
    cursor = None
    if state.get(STATE_CURSOR):
        try:
            cursor = datetime.fromisoformat(state[STATE_CURSOR])
        except ValueError:
            cursor = None
    live = set(state.get(STATE_LIVE) or []) if cursor else set()
    skip = set(seen) | live

    def _rows():
        with SessionLocal() as db:
            return candidates(db, owner, cursor, skip)
    rows = await asyncio.to_thread(_rows)
    absent: list[tuple[str, datetime]] = []
    windows: dict[str, tuple[datetime, datetime]] = {}
    done = True
    for _ in range(TICKTICK_COMPLETED_SWEEP_WINDOWS):
        if not rows or len(absent) >= TICKTICK_SWEEP_GETS_PER_PULL:
            break
        start = _day(rows[0][1])
        end = min(start + timedelta(days=TICKTICK_COMPLETED_SWEEP_WINDOW_DAYS), _day(now) + timedelta(days=1))
        end = max(end, start + timedelta(days=1))
        try:
            got = await _listing(client, start, end)
        except TickTickError as exc:
            logger.info("TickTick completed sweep stopped: %s", exc)
            cursor, done = start, False
            rows = []
            break
        if got is not None:
            listed, end = got
            for rid, done_at in rows:
                if done_at >= end:
                    break
                if rid not in listed:
                    absent.append((rid, done_at))
                    windows[rid] = (start, end)
        rows = [(rid, d) for rid, d in rows if d >= end]
        cursor = end
    if rows:
        done = False
        cursor = _day(rows[0][1])
    if len(absent) > TICKTICK_SWEEP_GETS_PER_PULL:
        rest = absent[TICKTICK_SWEEP_GETS_PER_PULL:]
        absent = absent[:TICKTICK_SWEEP_GETS_PER_PULL]
        cursor, done = _day(rest[0][1]), False
    removed = 0
    unmirrored: list = []
    ids = [rid for rid, _d in absent]
    if ids:
        gone = set(await _confirm(client, owner, ids, windows))
        live |= set(ids) - gone
        if gone:
            def _apply():
                from src.integrations.ticktick.sync import owner_lock
                with owner_lock(owner), SessionLocal() as db:
                    n = trash(db, owner, gone, now, unmirrored)
                    db.commit()
                    return n
            removed = await asyncio.to_thread(_apply)
    if done:
        updates = {STATE_AT: now.isoformat(), STATE_CURSOR: None, STATE_LIVE: []}
    else:
        updates = {STATE_CURSOR: cursor.isoformat() if cursor else None, STATE_LIVE: sorted(live)}
    counts = {"completed_removed": removed}
    if unmirrored:
        counts["mirror_off"] = len(unmirrored)
    return {"state": updates, "counts": counts}
