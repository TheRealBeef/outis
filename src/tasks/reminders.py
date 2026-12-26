"""Outis delivery of Tasks reminders."""
from __future__ import annotations

import logging
import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

PREF_SENT = "ticktick_reminders_sent"
LOOP_TICK_SECONDS = 30
_DURATION = re.compile(r"^(-)?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
LATE_GRACE = timedelta(minutes=15)


def trigger_offset(trigger: str) -> timedelta | None:
    text = str(trigger or "").strip().upper().removeprefix("TRIGGER:")
    m = _DURATION.match(text)
    if not m or text in ("P", "-P", "PT"):
        return None
    sign, weeks, days, hours, minutes, seconds = m.groups()
    delta = timedelta(weeks=int(weeks or 0), days=int(days or 0), hours=int(hours or 0),
                      minutes=int(minutes or 0), seconds=int(seconds or 0))
    return -delta if sign else delta


def _zone(item, fallback_tz=None):
    """Task's own zone, else ``fallback_tz``, else the user's (as write.next_occurrence)."""
    if fallback_tz is None:
        from src.settings.user_time import user_timezone
        fallback_tz = user_timezone()
    try:
        return ZoneInfo(item.timezone) if item.timezone else fallback_tz
    except Exception:
        return fallback_tz


def fire_times(item, fallback_tz=None) -> list[datetime]:
    """Naive-UTC fire moments of task's reminders. All-day without own zone: user's zone."""
    import json
    try:
        triggers = loads_or(item.reminders, [])
    except ValueError:
        return []
    if not triggers:
        return []
    if item.all_day:
        moment = item.start_at or item.due_at
        if moment is None:
            return []
        tz = _zone(item, fallback_tz)
        day = moment.replace(tzinfo=timezone.utc).astimezone(tz).date()
        base = datetime.combine(day, time.min, tz)
    else:
        moment = item.start_at or item.due_at
        if moment is None:
            return []
        base = moment.replace(tzinfo=timezone.utc)
    out = []
    for trigger in triggers:
        offset = trigger_offset(trigger)
        if offset is not None:
            out.append((base + offset).astimezone(timezone.utc).replace(tzinfo=None))
    return sorted(set(out))


def due_reminders(db, owner: str, now: datetime, sent: dict) -> list[tuple]:
    """(item, fire) pairs due now, unsent."""
    from core.database import TaskItem
    rows = db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.status == 0,
                                     TaskItem.deleted_at.is_(None), TaskItem.reminders.isnot(None),
                                     TaskItem.draft_at.is_(None)).all()
    out = []
    for item in rows:
        for fire in fire_times(item):
            key = f"{item.id}@{fire.isoformat()}"
            if fire <= now and now - fire <= LATE_GRACE and key not in sent:
                out.append((item, fire, key))
    return out


def _message(item, fire: datetime) -> tuple[str, str]:
    when = item.due_at or item.start_at
    if item.all_day:
        tz = _zone(item)

        def _day(value):
            return value.replace(tzinfo=timezone.utc).astimezone(tz).date()
        first = item.start_at or item.due_at
        if first is None:
            detail = "today"
        elif _day(fire) >= _day(first):
            detail = "today"
        else:
            detail = "due " + _day(when).isoformat()
    else:
        minutes = int(((item.start_at or item.due_at) - fire).total_seconds() // 60) if when else 0
        detail = "now" if minutes <= 0 else f"in {minutes} min"
    body = (item.content or "").strip()[:300]
    return f"Task: {item.title}", f"{detail}" + (f"\n{body}" if body else "")


async def deliver_due(owner: str, now: datetime | None = None) -> int:
    """Send owner's due reminders; returns sent count."""
    import asyncio
    from core.database import SessionLocal
    from src.settings.routes.prefs import _load_for_user
    from src.tasks.prefs import update_prefs
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    if not await asyncio.to_thread(reminders_allowed, owner):
        return 0

    def _collect():
        from src.data.owner_data import prefs_user
        prefs = _load_for_user(prefs_user(owner)) or {}
        sent = dict(prefs.get(PREF_SENT) or {})
        with SessionLocal() as db:
            found = due_reminders(db, owner, now, sent)
            return [(_message(item, fire), key) for item, fire, key in found], sent
    pending, sent = await asyncio.to_thread(_collect)
    if not pending:
        return 0
    count = 0
    from src.notify import notifications
    cutoff = (now - timedelta(days=3)).isoformat()

    def _mark(key):
        def _set(prefs):
            merged = {**dict(prefs.get(PREF_SENT) or {}), key: now.isoformat()}
            prefs[PREF_SENT] = {k: v for k, v in merged.items() if v >= cutoff}
        return _set
    for (title, body), key in pending:
        # Key saved before send: a slow channel (loop timeout) or crash never re-sends it
        await asyncio.to_thread(update_prefs, owner, _mark(key))
        result = await notifications.notify("reminders", title, body, owner=owner, priority="high",
                                            tags="bell", ref=key, force=True)
        count += int(bool(result.get("delivered")))
    return count


def reminders_on(owner: str) -> bool:
    """"Task reminders" setting; "auto" = on while no outside sync (TickTick) owns the tasks."""
    from src.notify.notifications import source_enabled
    from src.tasks import external
    return source_enabled("reminders", ticktick=external.synced(owner))


def reminders_allowed(owner: str) -> bool:
    """Admin / single-user only: uses operator's notification channels."""
    try:
        from src.trust.security import owner_is_admin_or_single_user
        return bool(owner_is_admin_or_single_user(owner))
    except Exception:
        return False


def reminders_enabled(owner: str) -> bool:
    return reminders_on(owner) and reminders_allowed(owner)


def reminder_owners() -> list[str]:
    """Users with Outis reminder delivery on."""
    from src.tasks.prefs import pref_owners
    return pref_owners(lambda name, prefs: reminders_on(name) and reminders_allowed(name),
                       include_unsaved=True)


async def run_reminder_loop() -> None:
    """Deliver due reminders each tick. Never raises."""
    import asyncio
    from src.tasks import events as tasks_events, external
    from src.data import maintenance as data_maintenance
    while True:
        if data_maintenance.active():
            await asyncio.sleep(LOOP_TICK_SECONDS)
            continue
        # todo_completed / todo_overdue events. Never raises.
        await tasks_events.check_all()
        try:
            await asyncio.to_thread(external.tick)
        except Exception:
            logger.warning("Task sync tick failed", exc_info=True)
        try:
            for owner in await asyncio.to_thread(reminder_owners):
                try:
                    await asyncio.wait_for(deliver_due(owner), timeout=LOOP_TICK_SECONDS * 2)
                except asyncio.TimeoutError:
                    logger.warning("Task reminders for %s took too long; retried next tick", owner)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("Task reminder loop error", exc_info=True)
        await asyncio.sleep(LOOP_TICK_SECONDS)


async def shutdown_loop(loop_task=None, timeout: float = 10.0) -> None:
    if loop_task is None or loop_task.done():
        return
    import asyncio
    loop_task.cancel()
    await asyncio.wait([loop_task], timeout=timeout)
