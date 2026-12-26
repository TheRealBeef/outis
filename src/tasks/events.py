"""Tasks automation events (todo_completed, todo_overdue, todo_moved, todo_starts, todo_ends) and the other
dated triggers sharing this scan: entity_date (src/entities/date_facts.py), note_follow_up
(src/vault/follow_up.py), event_missing (src/automations/expectations.py).

Each transition fires once (``todo_event_seen``); owner's first scan records only. Moves come from the
``task_moves`` log (src/tasks/moves.py). Calendar / dated events fire per watched offset (``<event>@<minutes>``
watch keys) from each item's current date, so edits, moves and deletes reschedule or cancel by themselves.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from src.constants import (
    AUTOMATION_CALENDAR_CATCHUP_MINUTES, TODO_EVENT_LOOKBACK_HOURS, TODO_EVENT_MAX_PER_PASS, TODO_EVENT_SEEN_KEEP_DAYS,
)

logger = logging.getLogger(__name__)

from src.tasks import moves as _moves  # noqa: E402

_moves.install()

CALENDAR = ("todo_starts", "todo_ends")
DATED = ("entity_date", "note_follow_up")
OFFSET_EVENTS = CALENDAR + DATED
EVENTS = ("todo_completed", "todo_overdue", "todo_moved") + OFFSET_EVENTS
STATUS_OPEN = 0
STATUS_DONE = 2
_NOTES_MAX = 500


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(dt) -> str:
    from core.database import utc_iso
    return utc_iso(dt, z=True, timespec="seconds") if dt else ""


def note_origin(db, row, event: str) -> None:
    """Record ``row`` transition as made by current run. Never raises; caller commits."""
    try:
        from src.automations.scheduler import current_automation_run
        run = current_automation_run()
    except Exception:
        run = None
    if not run or not run.get("automation_id") or event not in EVENTS:
        return
    try:
        from core.database import TodoEventOrigin
        owner = getattr(row, "owner", None) or ""
        origin = db.get(TodoEventOrigin, (owner, row.id, event))
        if origin is None:
            origin = TodoEventOrigin(owner=owner, item_id=row.id, event=event)
            db.add(origin)
        origin.automation_id = str(run["automation_id"])
        origin.hop = int(run.get("hop") or 0)
        origin.title = str(row.title or "")[:300]
        origin.list_id = row.list_id
        origin.at = _utcnow()
    except Exception:
        logger.debug("todo event origin not recorded", exc_info=True)


def _find_origin(origins: list, item, event: str):
    if item is None:
        return None
    for origin in origins:
        if origin.event != event:
            continue
        if origin.item_id == item.id:
            return origin
        if event == "todo_completed" and origin.title and origin.title == str(item.title or "")[:300] \
                and origin.list_id == item.list_id:
            return origin
    return None


def watch_key(event: str, offset=None) -> str:
    """Seen / baseline key: the event, or ``todo_starts@-30`` for a calendar offset."""
    return f"{event}@{int(offset or 0)}" if event in OFFSET_EVENTS else event


def _split_key(key: str) -> tuple:
    event, _, off = str(key).partition("@")
    try:
        return event, int(off) if off else 0
    except ValueError:
        return event, 0


def watched_owners(db) -> dict:
    """{task owner (None ok): watch keys} of active todo event automations."""
    from core.database import Automation
    rows = (db.query(Automation.owner, Automation.trigger_event, Automation.trigger_offset)
            .filter(Automation.trigger_type == "event", Automation.trigger_event.in_(EVENTS),
                    Automation.status == "active").distinct().all())
    out: dict = {}
    for owner, event, offset in rows:
        out.setdefault(owner, set()).add(watch_key(event, offset))
    return out


def _event_data(item, lists: dict) -> dict:
    try:
        tags = json.loads(item.tags) if item.tags else []
    except (TypeError, ValueError):
        tags = []
    data = {"id": getattr(item, "id", None), "title": str(item.title or "")[:300], "list": lists.get(item.list_id, ""),
            "tags": [str(t)[:60] for t in tags if isinstance(t, str)][:20]}
    if item.due_at:
        if item.all_day:
            from src.tasks import store as tasks_store
            from src.settings.user_time import user_timezone
            data["due"] = tasks_store.day_of(item.due_at, all_day=True, tz_name=item.timezone,
                                            viewer_tz=user_timezone()).isoformat()
        else:
            data["due"] = _iso(item.due_at)
    if item.priority:
        data["priority"] = {1: "low", 3: "medium", 5: "high"}.get(int(item.priority), str(item.priority))
    notes = str(item.content or item.desc or "").strip()
    if notes:
        data["notes"] = notes[:_NOTES_MAX]
    return data


def transitions(db, owner_key: str, events, now: datetime) -> list:
    """[(item_id, event, key, data, row)] for owner's tasks completed / overdue within lookback."""
    from core.database import TaskItem, TaskList
    from sqlalchemy import and_, or_
    cutoff = now - timedelta(hours=TODO_EVENT_LOOKBACK_HOURS)
    base = (db.query(TaskItem)
            .filter(TaskItem.owner == owner_key, TaskItem.deleted_at.is_(None), TaskItem.kind != "note",
                    TaskItem.draft_at.is_(None)))
    lists = {l.id: str(l.name or "") for l in db.query(TaskList).filter(TaskList.owner == owner_key).all()}
    out = []
    if "todo_completed" in events:
        done = base.filter(or_(and_(TaskItem.status == STATUS_DONE, TaskItem.completed_at >= cutoff),
                               and_(TaskItem.status == STATUS_OPEN, TaskItem.undo_at >= cutoff))).all()
        for item in done:
            when = item.completed_at if int(item.status or 0) == STATUS_DONE else item.undo_at
            if when is None or when > now:
                continue
            data = _event_data(item, lists)
            data["completed_at"] = _iso(when)
            out.append((item.id, "todo_completed", _iso(when), data, item))
    if "todo_overdue" in events:
        late = base.filter(TaskItem.status == STATUS_OPEN, TaskItem.due_at.isnot(None),
                           TaskItem.due_at <= now, TaskItem.due_at >= cutoff - timedelta(days=1)).all()
        for item in late:
            from src.tasks.store import is_calendar_entry
            if is_calendar_entry(item):
                continue
            deadline = item.due_at + timedelta(days=1) if item.all_day else item.due_at
            if not cutoff <= deadline <= now:
                continue
            out.append((item.id, "todo_overdue", _iso(item.due_at), _event_data(item, lists), item))
    if "todo_moved" in events:
        out += _moves(db, owner_key, lists, cutoff, now)
    cal = [k for k in events if _split_key(k)[0] in CALENDAR]
    if cal:
        out += _calendar(db, owner_key, lists, cal, now)
    dated = [k for k in events if _split_key(k)[0] in DATED]
    if dated:
        out += _dated(db, owner_key, dated, now)
    return out


def fire_moment(anchor: datetime, offset: int, now: datetime):
    """Anchor + offset when due now, else None. Shared by every offset trigger: due once the moment passes, up to
    AUTOMATION_CALENDAR_CATCHUP_MINUTES late (Outis down); a "before" trigger never fires once its anchor
    has passed."""
    fire = anchor + timedelta(minutes=offset)
    catchup = timedelta(minutes=AUTOMATION_CALENDAR_CATCHUP_MINUTES)
    if fire > now or now - fire > catchup or (offset < 0 and anchor <= now):
        return None
    return fire


def _dated(db, owner_key: str, keys, now: datetime) -> list:
    """entity_date / note_follow_up per watched offset; item ids from the source, key = fire moment."""
    from src.entities import date_facts
    from src.vault import follow_up
    sources = {"entity_date": date_facts.anchors, "note_follow_up": follow_up.anchors}
    by_event: dict = {}
    for key in keys:
        event, offset = _split_key(key)
        by_event.setdefault(event, []).append((key, offset))
    from zoneinfo import ZoneInfo
    try:
        from src.automations.scheduler import automation_timezone_for
        name = automation_timezone_for(owner_key or None)
        tz = ZoneInfo(name) if name else timezone.utc
    except Exception:
        tz = timezone.utc
    out = []
    for event, pairs in by_event.items():
        reach = max(abs(o) for _k, o in pairs) + AUTOMATION_CALENDAR_CATCHUP_MINUTES
        for item_id, anchor, data in sources[event](db, owner_key, now, reach, tz):
            for key, offset in pairs:
                fire = fire_moment(anchor, offset, now)
                if fire is None:
                    continue
                d = dict(data, offset_minutes=offset, fires_at=_iso(fire))
                out.append((item_id, key, _iso(fire), d, None))
    return out


def _anchor(item, edge: str):
    """Naive-UTC start / end of a dated item. All-day: midnight starting the first day / ending the last."""
    first = item.start_at or item.due_at
    last = item.due_at or item.start_at
    if first is None:
        return None
    if edge == "start":
        return first
    if not item.all_day:
        return last
    from datetime import datetime as _dt, time as _time
    from src.tasks.reminders import _zone
    tz = _zone(item)
    day = last.replace(tzinfo=timezone.utc).astimezone(tz).date() + timedelta(days=1)
    return _dt.combine(day, _time.min, tz).astimezone(timezone.utc).replace(tzinfo=None)


def _calendar(db, owner_key: str, lists: dict, keys, now: datetime) -> list:
    """todo_starts / todo_ends per watched offset: fire = start / end + offset.

    Due once the moment passes, up to AUTOMATION_CALENDAR_CATCHUP_MINUTES late (Outis down); a "before" trigger
    never fires once its start / end has passed. Key = the fire moment, so a moved item fires for its new time.
    """
    from core.database import TaskItem
    from sqlalchemy import and_, or_
    from src.tasks.store import is_calendar_entry
    catchup = timedelta(minutes=AUTOMATION_CALENDAR_CATCHUP_MINUTES)
    span = max(abs(_split_key(k)[1]) for k in keys)
    lo = now - timedelta(minutes=span) - catchup - timedelta(days=2)
    hi = now + timedelta(minutes=span) + timedelta(days=2)
    rows = (db.query(TaskItem)
            .filter(TaskItem.owner == owner_key, TaskItem.deleted_at.is_(None), TaskItem.kind != "note",
                    TaskItem.draft_at.is_(None), TaskItem.status == STATUS_OPEN,
                    or_(and_(TaskItem.start_at >= lo, TaskItem.start_at <= hi),
                        and_(TaskItem.due_at >= lo, TaskItem.due_at <= hi)))
            .all())
    out = []
    for key in sorted(keys):
        event, offset = _split_key(key)
        edge = "start" if event == "todo_starts" else "end"
        for item in rows:
            anchor = _anchor(item, edge)
            if anchor is None:
                continue
            fire = fire_moment(anchor, offset, now)
            if fire is None:
                continue
            data = _event_data(item, lists)
            start, end = _anchor(item, "start"), _anchor(item, "end")
            data.update(start=_iso(start), end=_iso(end), all_day=bool(item.all_day),
                        type="event" if is_calendar_entry(item) else "task",
                        offset_minutes=offset, fires_at=_iso(fire))
            out.append((item.id, key, _iso(fire), data, item))
    return out


def _moves(db, owner_key: str, lists: dict, cutoff: datetime, now: datetime) -> list:
    """One transition per ``task_moves`` row; data names both ends (ids and names)."""
    from core.database import TaskColumn, TaskItem, TaskMove
    moves = (db.query(TaskMove).filter(TaskMove.owner == owner_key, TaskMove.at >= cutoff, TaskMove.at <= now)
             .order_by(TaskMove.id).all())
    if not moves:
        return []
    items = {r.id: r for r in db.query(TaskItem).filter(TaskItem.id.in_({m.item_id for m in moves})).all()}
    col_ids = {c for m in moves for c in (m.from_column, m.to_column) if c}
    cols = {c.id: str(c.name or "") for c in db.query(TaskColumn).filter(TaskColumn.id.in_(col_ids)).all()} \
        if col_ids else {}
    out = []
    for m in moves:
        item = items.get(m.item_id)
        if item is None or item.deleted_at is not None or item.kind == "note" or item.draft_at is not None:
            continue
        data = _event_data(item, lists)
        data.update(from_list_id=m.from_list, to_list_id=m.to_list, from_list=lists.get(m.from_list, ""),
                    to_list=lists.get(m.to_list, ""), from_column_id=m.from_column, to_column_id=m.to_column,
                    from_column=cols.get(m.from_column or "", ""), column=cols.get(m.to_column or "", ""),
                    moved_at=_iso(m.at))
        out.append((item.id, "todo_moved", f"m{m.id}", data, item))
    return out


def scan_owner(db, owner_key: str, events, now: datetime | None = None) -> list:
    """Record new transitions -> [(event, data, origin)] to fire. Commits session."""
    from core.database import TodoEventOrigin, TodoEventSeen
    now = now or _utcnow()
    events = {e for e in events if _split_key(e)[0] in EVENTS}
    if not events:
        return []
    found = transitions(db, owner_key, events, now)
    seen_rows = (db.query(TodoEventSeen.item_id, TodoEventSeen.event, TodoEventSeen.key)
                 .filter(TodoEventSeen.owner == owner_key).all())
    seen = {(r[0], r[1], r[2]) for r in seen_rows}
    baselined = {e for e in events if ("", f"baseline:{e}", "") in seen}
    window = now - timedelta(hours=TODO_EVENT_LOOKBACK_HOURS)
    origins = (db.query(TodoEventOrigin)
               .filter(TodoEventOrigin.owner == owner_key, TodoEventOrigin.at >= window).all())
    fire, dropped = [], 0
    for item_id, event, key, data, item in found:
        if (item_id, event, key) in seen:
            continue
        seen.add((item_id, event, key))
        db.add(TodoEventSeen(owner=owner_key, item_id=item_id, event=event, key=key, seen_at=now))
        if event not in baselined:
            continue
        if len(fire) >= TODO_EVENT_MAX_PER_PASS:
            dropped += 1
            continue
        origin = _find_origin(origins, item, event)
        if origin is not None:
            origins.remove(origin)
            db.delete(origin)
            origin = {"automation_id": origin.automation_id, "hop": int(origin.hop or 0)}
        if _split_key(event)[0] == "note_follow_up":
            from src.vault import follow_up
            data = follow_up.with_content(owner_key, data)
        fire.append((_split_key(event)[0], data, origin))
    for event in events - baselined:
        db.add(TodoEventSeen(owner=owner_key, item_id="", event=f"baseline:{event}", key="", seen_at=now))
    (db.query(TodoEventOrigin)
     .filter(TodoEventOrigin.owner == owner_key, TodoEventOrigin.at < window)
     .delete(synchronize_session=False))
    (db.query(TodoEventSeen)
     .filter(TodoEventSeen.owner == owner_key, TodoEventSeen.item_id != "",
             TodoEventSeen.seen_at < now - timedelta(days=TODO_EVENT_SEEN_KEEP_DAYS))
     .delete(synchronize_session=False))
    db.commit()
    if dropped:
        logger.info("Tasks events for %r: %d more transition(s) not fired this pass (cap %d)",
                    owner_key, dropped, TODO_EVENT_MAX_PER_PASS)
    return fire


def collect(now: datetime | None = None) -> list:
    """[(task owner, event, data, origin)] for watched owners. Blocking: worker thread."""
    from core.database import SessionLocal
    db = SessionLocal()
    out = []
    try:
        try:
            from src.tasks.moves import prune
            if prune(db, now):
                db.commit()
        except Exception:
            db.rollback()
            logger.debug("task move log not pruned", exc_info=True)
        for owner, events in watched_owners(db).items():
            try:
                for event, data, origin in scan_owner(db, owner or "", events, now):
                    out.append((owner, event, data, origin))
            except Exception:
                db.rollback()
                logger.warning("Tasks event scan for %r failed", owner, exc_info=True)
        try:
            from src.automations import expectations
            out += [(owner, expectations.EVENT, data, None) for owner, data in expectations.collect(db, now)]
        except Exception:
            db.rollback()
            logger.warning("Expectation scan failed", exc_info=True)
    finally:
        db.close()
    return out


async def check_all(now: datetime | None = None, fire=None) -> int:
    """Scan and fire; returns fired count. Never raises."""
    import asyncio
    try:
        found = await asyncio.to_thread(collect, now)
    except Exception:
        logger.warning("Tasks event scan failed", exc_info=True)
        return 0
    if fire is None:
        from src.automations.event_bus import fire_event as fire
    for owner, event, data, origin in found:
        try:
            if origin:
                fire(event, owner, data=data, origin_automation_id=origin["automation_id"], hop=origin["hop"] + 1)
            else:
                fire(event, owner, data=data)
        except Exception:
            logger.debug("%s event dispatch failed", event, exc_info=True)
    return len(found)
