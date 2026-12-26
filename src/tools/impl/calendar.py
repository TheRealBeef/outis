"""Calendar agenda helpers (tasks + read-only calendars)."""
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Optional


AGENDA_MAX_DAYS = 400
_START_KEYS = ("start", "start_date", "start_time", "range_start", "from", "since", "dtstart")
_END_KEYS = ("end", "end_date", "end_time", "range_end", "to", "until", "dtend")


def calendar_owner(owner: Optional[str]) -> str:
    """Owner -> subscribed-calendar owner column."""
    from src.tasks.routes.calendar import FALLBACK_OWNER
    return owner or FALLBACK_OWNER


def _event_moment(value: str, all_day: bool, viewer_tz: tzinfo) -> datetime:
    """Event dtstart/dtend -> aware datetime."""
    text = str(value or "")
    if all_day or len(text) == 10:
        return datetime.combine(date.fromisoformat(text[:10]), time.min, viewer_tz)
    if text.endswith("Z"):
        return datetime.fromisoformat(text[:-1]).replace(tzinfo=timezone.utc)
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.replace(tzinfo=viewer_tz)


def subscribed_occurrences(db, owner: Optional[str], start: datetime, end: datetime, *,
                           viewer_tz: tzinfo = timezone.utc, calendar: Optional[str] = None,
                           search: Optional[str] = None, limit: Optional[int] = None) -> list[dict]:
    """Subscribed occurrences in naive-UTC [start, end), repeats expanded."""
    from sqlalchemy import and_, or_
    from core.database import CalendarCal, CalendarEvent
    from src.tasks.routes.calendar import _expand_rrule
    lo, hi = start - timedelta(days=1), end + timedelta(days=1)
    q = db.query(CalendarEvent).join(CalendarCal).filter(
        CalendarCal.owner == calendar_owner(owner), CalendarEvent.status != "cancelled",
        or_(and_(or_(CalendarEvent.rrule == "", CalendarEvent.rrule.is_(None)),
                 CalendarEvent.dtstart < hi, CalendarEvent.dtend > lo),
            and_(CalendarEvent.rrule.isnot(None), CalendarEvent.rrule != "", CalendarEvent.dtstart < hi)))
    if calendar:
        q = q.filter((CalendarEvent.calendar_id == calendar) | (CalendarCal.name == calendar))
    window_start = start.replace(tzinfo=timezone.utc)
    window_end = end.replace(tzinfo=timezone.utc)
    needle = (search or "").strip().lower()
    out: list[dict] = []
    for ev in q.order_by(CalendarEvent.dtstart).all():
        if needle and not any(needle in (v or "").lower() for v in (ev.summary, ev.description, ev.location)):
            continue
        for occ in _expand_rrule(ev, lo, hi):
            s_at = _event_moment(occ["dtstart"], occ["all_day"], viewer_tz)
            e_at = _event_moment(occ["dtend"], occ["all_day"], viewer_tz)
            if not (s_at < window_end and (e_at > window_start or (e_at == s_at and s_at >= window_start))):
                continue
            occ["day"] = max(s_at, window_start).astimezone(viewer_tz).date().isoformat()
            out.append(occ)
            if limit is not None and len(out) >= limit:
                return out
    return out


def _local(iso: str, tz: tzinfo) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(tz)


def _task_when(t: dict, tz: tzinfo) -> str:
    if t["all_day"]:
        return t["dtstart"] + (f" to {t['dtend']}" if t["dtend"] != t["dtstart"] else "") + " (all day)"
    if t["dtstart"] == t["dtend"]:
        return _local(t["dtend"], tz).strftime("%Y-%m-%d %H:%M")
    return f"{t['dtstart']} -> {t['dtend']}"


def _event_when(ev: dict) -> str:
    if ev.get("all_day"):
        last = (date.fromisoformat(ev["dtend"][:10]) - timedelta(days=1)).isoformat()
        return ev["dtstart"] + (f" to {last}" if last > ev["dtstart"] else "") + " (all day)"
    return f"{ev['dtstart']} -> {ev.get('dtend', '')}"


def agenda_text(db, owner: Optional[str], start: datetime, end: datetime, *, viewer_tz: tzinfo,
                query: Optional[str] = None, calendar: Optional[str] = None,
                list_id: Optional[str] = None) -> tuple[str, list, list]:
    """Agenda for naive-UTC [start, end) -> (text, tasks, events)."""
    from src.tasks.store import calendar_feed, task_owner
    tasks = [] if calendar else calendar_feed(db, task_owner(owner), start, end, viewer_tz=viewer_tz,
                                              include_done=False)
    if list_id:
        tasks = [t for t in tasks if t.get("list_id") == list_id]
    needle = (query or "").strip().lower()
    if needle:
        tasks = [t for t in tasks if needle in (t.get("summary") or "").lower()]
    events = [] if list_id else subscribed_occurrences(db, owner, start, end, viewer_tz=viewer_tz,
                                                       calendar=calendar, search=query)
    first = start.replace(tzinfo=timezone.utc).astimezone(viewer_tz).date().isoformat()
    last = (end.replace(tzinfo=timezone.utc).astimezone(viewer_tz) - timedelta(seconds=1)).date().isoformat()
    span = first if first == last else f"{first} and {last}"
    if not tasks and not events:
        return f"No tasks or events between {span}.", tasks, events
    rows = []
    for t in tasks:
        line = f"- {_task_when(t, viewer_tz)}: [{t['summary'] or '(untitled)'}](#todo-{t['todo_id']})"
        if t.get("list"):
            line += f" · list {t['list']}"
        if t.get("priority") not in (None, "none"):
            line += f" · {t['priority']} priority"
        if t.get("repeat"):
            line += " · repeats " + t["repeat"].removeprefix("RRULE:")
        moment = (datetime.combine(date.fromisoformat(t["dtstart"]), time.min, viewer_tz) if t["all_day"]
                  else _local(t["dtstart"], viewer_tz))
        rows.append((moment, line + f" (task id: {t['todo_id']})"))
    for ev in events:
        line = f"- {_event_when(ev)}: [{ev['summary'] or '(untitled)'}](#event-{ev['uid']})"
        if ev.get("location"):
            line += f" @ {ev['location']}"
        line += f" ({ev.get('calendar') or 'subscribed'}, subscribed, read-only)"
        if ev.get("description"):
            desc = ev["description"].strip().replace("\n", " ")
            line += "\n    " + (desc[:117] + "..." if len(desc) > 120 else desc)
        rows.append((_event_moment(ev["dtstart"], ev["all_day"], viewer_tz), line))
    rows.sort(key=lambda pair: pair[0])
    head = (f"Found {len(tasks) + len(events)} item(s) between {span}: {len(tasks)} task(s) "
            f"(change them with change_task), {len(events)} subscribed event(s) (read-only):")
    return "\n".join([head] + [line for _moment, line in rows]), tasks, events


def agenda_range(args: dict, viewer_tz: tzinfo, *, default_days: int) -> tuple[datetime, datetime]:
    """Words/ISO or ``days`` -> naive-UTC bounds."""
    from src.tools.impl.todos import parse_when
    start_raw = next((args[k] for k in _START_KEYS if args.get(k)), None)
    end_raw = next((args[k] for k in _END_KEYS if args.get(k)), None)
    if start_raw:
        start, _all_day, _tz = parse_when(start_raw)
    else:
        today = datetime.now(timezone.utc).astimezone(viewer_tz).date()
        start = datetime.combine(today, time.min, viewer_tz).astimezone(timezone.utc).replace(tzinfo=None)
    if end_raw:
        end, end_all_day, _tz = parse_when(end_raw)
        if end_all_day:
            end += timedelta(days=1)
    else:
        end = start + timedelta(days=int(args.get("days") or default_days))
    if end <= start:
        raise ValueError("end must be after start")
    if (end - start).days > AGENDA_MAX_DAYS:
        raise ValueError(f"a range of at most {AGENDA_MAX_DAYS} days")
    return start, end
