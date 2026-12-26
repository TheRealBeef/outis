"""Automation time zones and next-run computation (cron, interval, once)."""

import logging
import threading
from datetime import datetime, timedelta, timezone
from src.settings.read import setting
from src.automations import scheduler as _sched

logger = logging.getLogger(__name__)


def default_automation_timezone() -> str | None:
    """Settings automation timezone override (IANA). Blank = each owner's device zone."""
    try:
        name = str(setting("automation_timezone") or "").strip()
    except Exception:
        return None
    if not name:
        return None
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(name)
    except Exception:
        logger.warning("automation_timezone %r is not a valid IANA zone; using UTC", name)
        return None
    return name


_TZ_ADOPT_LOCK = threading.Lock()


def update_settings_converting_automations(updates: dict, *, when=None, load=None, save=None) -> dict | None:
    """Sole path to save automation_timezone change.

    Blocking: call off event loop. Errors propagate.
    """
    if load is None or save is None:
        from src.settings.store import load_settings, save_settings
        load, save = load or load_settings, save or save_settings
    from src.settings.store import settings_lock
    with _TZ_ADOPT_LOCK, settings_lock():
        current = dict(load())
        if when is not None and not when(current):
            return None
        old_tz = str(current.get("automation_timezone") or "").strip()
        current.update(updates)
        new_tz = str(current.get("automation_timezone") or "").strip()
        converted = False
        if "automation_timezone" in updates and new_tz != old_tz:
            changed = _sched.convert_automation_times(old_tz or None, new_tz or None)
            converted = True
            logger.info("Automation timezone %s -> %s: %d automation(s) converted", old_tz or "UTC", new_tz or "UTC", changed)
        try:
            save(current)
        except Exception:
            if converted:
                try:
                    _sched.convert_automation_times(new_tz or None, old_tz or None)
                except Exception:
                    logger.error("Rolling back automation times to %s failed", old_tz or "UTC", exc_info=True)
            raise
        return current


def convert_automation_times(old_tz: str | None, new_tz: str | None) -> int:
    """Zone change keeps daily/weekly/monthly automations at same instant.

    Cron left as written. Returns count changed.
    """
    from zoneinfo import ZoneInfo
    from datetime import time as dtime
    from core.database import SessionLocal, Automation
    changed = 0

    def _name_of(name, owner):
        """Unset setting: each automation runs in its owner's stored zone."""
        return name or _sched.owner_automation_timezone(owner)

    def _zone_of(name, owner):
        name = _name_of(name, owner)
        return ZoneInfo(name) if name else timezone.utc
    db = SessionLocal()

    def _pending_off_schedule(automation) -> bool:
        return bool(int(getattr(automation, "retry_attempt", 0) or 0) or int(getattr(automation, "hop_count", 0) or 0))

    try:
        for automation in db.query(Automation).all():
            if automation.schedule not in ("daily", "weekly", "monthly"):
                continue
            try:
                hour, minute = (int(x) for x in str(automation.scheduled_time or "").split(":")[:2])
            except ValueError:
                continue
            src, dst = _zone_of(old_tz, automation.owner), _zone_of(new_tz, automation.owner)
            today = datetime.now(timezone.utc).astimezone(src).date()
            day = today
            if automation.schedule == "weekly" and automation.scheduled_day is not None:
                day = today + timedelta(days=(int(automation.scheduled_day) - today.weekday()) % 7)
            elif automation.schedule == "monthly" and automation.scheduled_day:
                import calendar as _calendar
                last = _calendar.monthrange(today.year, today.month)[1]
                day = today.replace(day=min(int(automation.scheduled_day), last))
            local = datetime.combine(day, dtime(hour, minute), tzinfo=src)
            moved = local.astimezone(dst)
            automation.scheduled_time = moved.strftime("%H:%M")
            shift = (moved.date() - local.date()).days
            if automation.schedule == "weekly" and automation.scheduled_day is not None:
                automation.scheduled_day = moved.weekday()
            elif automation.schedule == "monthly" and automation.scheduled_day and shift:
                moved_day = int(automation.scheduled_day) + shift
                automation.scheduled_day = 1 if moved_day > 31 else 31 if moved_day < 1 else moved_day
            if not _pending_off_schedule(automation):
                automation.next_run = compute_next_run(
                    automation.schedule, automation.scheduled_time, automation.scheduled_day, automation.scheduled_date,
                    cron_expression=automation.cron_expression, tz_name=_name_of(new_tz, automation.owner) or "UTC")
            changed += 1
        for automation in db.query(Automation).filter(Automation.schedule == "cron").all():
            if automation.cron_expression and not _pending_off_schedule(automation):
                automation.next_run = compute_next_run("cron", automation.scheduled_time, cron_expression=automation.cron_expression,
                                                 tz_name=_name_of(new_tz, automation.owner) or "UTC")
        db.commit()
    finally:
        db.close()
    return changed


def compute_next_run(schedule: str, scheduled_time: str,
                     scheduled_day: int = None,
                     scheduled_date: datetime = None,
                     after: datetime = None,
                     cron_expression: str = None,
                     tz_name: str = None) -> datetime | None:
    """Next run as naive UTC; tz_name None = naive-UTC wall clock."""
    try:
        from zoneinfo import ZoneInfo
    except ImportError:
        ZoneInfo = None

    if tz_name is None:
        tz_name = _sched.default_automation_timezone()
    tz = None
    if tz_name and ZoneInfo is not None:
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = None

    if tz is not None:
        now_utc = after or _sched._utcnow()
        if now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=timezone.utc)
        now = now_utc.astimezone(tz)
    else:
        now = after or _sched._utcnow()

    def _to_utc_naive(dt: datetime) -> datetime:
        """Aware -> naive UTC."""
        if dt.tzinfo is None:
            return dt
        return dt.astimezone(timezone.utc).replace(tzinfo=None)

    if schedule == "cron" and cron_expression:
        try:
            from croniter import croniter
            cron = croniter(cron_expression, now)
            nxt = cron.get_next(datetime)
            if tz is not None and nxt.tzinfo is None:
                nxt = nxt.replace(tzinfo=tz)
            if tz is not None and getattr(now, "tzinfo", None) is not None and nxt.tzinfo is not None:
                wall = lambda d: d.astimezone(tz).replace(tzinfo=None, second=0, microsecond=0)
                gap = nxt.astimezone(timezone.utc) - now.astimezone(timezone.utc)
                if wall(nxt) == wall(now) and gap >= timedelta(minutes=50):
                    nxt = cron.get_next(datetime)
            return _to_utc_naive(nxt) if tz is not None else nxt
        except Exception as e:
            logger.warning(f"Invalid cron expression '{cron_expression}': {e}")
            return None

    if schedule == "once":
        if scheduled_date and scheduled_date > (_to_utc_naive(now) if tz is not None else now):
            return scheduled_date
        return None

    if not scheduled_time:
        return None

    # fail closed on malformed HH:MM
    parts = scheduled_time.split(":")
    try:
        hour, minute = int(parts[0]), int(parts[1])
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError("hour/minute out of range")
    except (ValueError, IndexError):
        logger.warning(f"Invalid scheduled_time '{scheduled_time}'")
        return None

    def _at(day, _h=hour, _m=minute):
        base = datetime(day.year, day.month, day.day, _h, _m)
        return base.replace(tzinfo=tz) if tz is not None else base

    def _instant(dt):
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else dt

    def _out(dt):
        return _to_utc_naive(dt) if tz is not None else dt

    today = now.date()
    if schedule == "daily":
        day = today
        candidate = _at(day)
        while _instant(candidate) <= _instant(now):
            day += timedelta(days=1)
            candidate = _at(day)
        return _out(candidate)

    if schedule == "weekly":
        weekday = scheduled_day if scheduled_day is not None else 0
        day = today + timedelta(days=(weekday - today.weekday()) % 7)
        candidate = _at(day)
        while _instant(candidate) <= _instant(now):
            day += timedelta(days=7)
            candidate = _at(day)
        return _out(candidate)

    if schedule == "monthly":
        try:
            want = max(1, min(31, int(scheduled_day if scheduled_day is not None else 1)))
        except (TypeError, ValueError):
            want = 1
        import calendar as _calendar

        def _month_day(year, month):
            return datetime(year, month, min(int(want), _calendar.monthrange(year, month)[1])).date()

        year, month = today.year, today.month
        candidate = _at(_month_day(year, month))
        for _ in range(3):
            if _instant(candidate) > _instant(now):
                break
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
            candidate = _at(_month_day(year, month))
        return _out(candidate)

    return None


def owner_automation_timezone(owner) -> str | None:
    """owner's stored zone (last sent by their browser / phone), valid IANA, else None."""
    try:
        from zoneinfo import ZoneInfo
        from src.settings.user_time import stored_user_zone
        name = stored_user_zone(str(owner) if owner is not None else None)
        if name:
            ZoneInfo(name)
        return name or None
    except Exception:
        return None


def automation_timezone_for(owner) -> str | None:
    """Schedule zone of ``owner``'s automations: Settings override, else their device zone (stored), else the
    server zone, else None (naive UTC)."""
    from src.settings.user_time import server_zone_name
    return _sched.default_automation_timezone() or _sched.owner_automation_timezone(owner) or server_zone_name()


def _resolve_automation_timezone(db, automation) -> str | None:
    """IANA zone for automation schedules (override, else the owner's device zone, else server)."""
    return _sched.automation_timezone_for(getattr(automation, "owner", None))


def recompute_owner_next_runs(owner, zone=None) -> int:
    """owner's device zone changed: wall-clock schedules move with it (no stored conversion).

    No-op while the Settings override is set. Pending retries / continuations keep ``next_run``.
    Returns the number of automations moved.
    """
    if _sched.default_automation_timezone():
        return 0
    from core.database import SessionLocal, Automation
    from core.owner_identity import owner_clause
    tz_name = _sched.automation_timezone_for(owner)
    db = SessionLocal()
    moved = 0
    try:
        rows = (db.query(Automation)
                .filter(owner_clause(Automation.owner, owner, empty="ownerless"))
                .filter(Automation.schedule.in_(("daily", "weekly", "monthly", "cron")))
                .all())
        for automation in rows:
            if str(getattr(automation, "status", "") or "active") != "active":
                continue
            if int(getattr(automation, "retry_attempt", 0) or 0) or int(getattr(automation, "hop_count", 0) or 0):
                continue
            nxt = compute_next_run(automation.schedule, automation.scheduled_time, automation.scheduled_day,
                                   automation.scheduled_date, cron_expression=automation.cron_expression,
                                   tz_name=tz_name or "UTC")
            if nxt is not None and nxt != automation.next_run:
                automation.next_run = nxt
                moved += 1
        db.commit()
    finally:
        db.close()
    if moved:
        logger.info("Device zone %s: %d automation(s) rescheduled", tz_name or "UTC", moved)
    return moved
