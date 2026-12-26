"""Task engine for TickTick-synced Tasks (agent tools in ``src/tools/impl/task_tools.py``).

Task = calendar item: ``start``..``due`` span, date-only = all-day, no date = unscheduled.
Reads local mirror; edits pushed to TickTick right away.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from typing import Any
from core.jsonutil import loads_or
from src.tools.utils import invalid_args, tool_args, tool_err, tool_ok

from src.constants import TASK_ACTION_ALIASES, TASK_TOOL_ACTIONS

TASK_TOOL_OF = {a: tool for tool, acts in TASK_TOOL_ACTIONS.items() for a in acts} | {"use_template": "change_task"}
_ACTIONS = tuple(TASK_TOOL_OF)
_ALIASES = TASK_ACTION_ALIASES
_WEEKDAYS = {"mon": "MO", "tue": "TU", "wed": "WE", "thu": "TH", "fri": "FR", "sat": "SA", "sun": "SU"}
_DATE_HINT = ("resend with an ISO date ('2026-11-20', '2026-11-20 14:00') or words ('tomorrow 9am', 'friday'), "
              "or '' for no date")
_TIMED = re.compile(r"\d{1,2}:\d{2}|\b\d{1,2}\s*(?:am|pm)\b|\b(?:noon|midnight|morning|evening|tonight|"
                    r"afternoon|hours?|minutes?|mins?)\b|T\d{2}", re.I)


def _error(message: str) -> dict:
    return tool_err(message, trust="own")


class BadTaskArgs(ValueError):
    """model's args rejected before anything ran (result flagged invalid_input)."""


def _ok(text: str, *, untrusted: bool = False) -> dict:
    # others-writable text untrusted; owner's own TickTick data arms nothing
    return tool_ok(text, trust="untrusted" if untrusted else "own")


# This thread's run touched a Forgejo issue list (its result is never trusted as TickTick data)
_ISSUE_ROWS = threading.local()


def _issue_rows_reset() -> None:
    _ISSUE_ROWS.seen = False


def _issue_rows_seen() -> bool:
    return bool(getattr(_ISSUE_ROWS, "seen", False))


def _shared_list(lst) -> bool:
    """List others write: TickTick share (``permission``) or a Forgejo issue list (issue authors)."""
    if lst is None:
        return False
    if getattr(lst, "permission", None):
        return True
    from src.integrations.forge_issues_sync import is_synced_list
    if is_synced_list(getattr(lst, "id", None)):
        _ISSUE_ROWS.seen = True
        return True
    return False


def _mark_issue_source(result: dict, seen: bool) -> dict:
    """Issue text read: source "stored_outside" (locked untrusted, like find_issues), whatever TickTick's trust."""
    if seen and result.get("untrusted_content"):
        from src.trust.source_trust import STORED_OUTSIDE
        result["trust_source"] = STORED_OUTSIDE
    return result


def _items_outside(items, lists: dict) -> bool:
    """Shown task on shared / issue list or assigned? Unknown list fails closed."""
    for item in items or ():
        get = item.get if isinstance(item, dict) else (lambda k, _i=item: getattr(_i, k, None))
        list_id = get("list_id")
        if list_id not in lists or _shared_list(lists.get(list_id)) or get("assignee"):
            return True
    return False


# ── parsing helpers ───────────────────────────────────────────────────────

def parse_when(value: Any, *, now: datetime | None = None) -> tuple[datetime | None, bool, str | None]:
    """'tomorrow 9am' / ISO -> (naive UTC, all_day, tz name). Date-only = all-day."""
    from src.settings.user_time import get_user_tz_name, user_timezone
    from src.settings.when import WhenError, read_moment, to_utc_naive
    text = str(value or "").strip()
    if not text:
        return None, False, None
    from src.integrations.ticktick.mapping import is_clear_date
    tz_name = get_user_tz_name() or None
    zone = user_timezone()
    try:
        moment, timed = read_moment(text, zone=zone, now=now)
        all_day = not (timed or _TIMED.search(text))
        if all_day:
            moment = moment.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
        moment = to_utc_naive(moment)
    except (WhenError, OverflowError):
        raise BadTaskArgs(f"can't read the date '{text}'; {_DATE_HINT}") from None
    if is_clear_date(moment):
        raise BadTaskArgs(f"'{text}' is not a usable date (1970-01-01 means 'no date'); {_DATE_HINT}")
    from src.constants import TASK_DATE_YEARS
    if not TASK_DATE_YEARS[0] <= moment.year <= TASK_DATE_YEARS[1]:
        raise BadTaskArgs(f"'{text}' is outside the years {TASK_DATE_YEARS[0]}-{TASK_DATE_YEARS[1]} "
                          f"(typo?); {_DATE_HINT}")
    return moment, all_day, tz_name


def parse_repeat(value: Any) -> str | None:
    """Plain words or RRULE -> 'RRULE:...' ('' / none -> None)."""
    text = str(value or "").strip()
    low = text.lower()
    if not low or low in ("none", "off", "no", "never"):
        return None
    if low.startswith("rrule:") or low.startswith("freq="):
        from src.tasks.fields import check_rrule
        try:
            return check_rrule(text)
        except ValueError as exc:
            raise BadTaskArgs(str(exc)) from None
    if low in ("daily", "every day"):
        return "RRULE:FREQ=DAILY;INTERVAL=1"
    if low in ("weekdays", "every weekday", "workdays"):
        return "RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,TU,WE,TH,FR"
    if low in ("weekly", "every week"):
        return "RRULE:FREQ=WEEKLY;INTERVAL=1"
    if low in ("monthly", "every month"):
        return "RRULE:FREQ=MONTHLY;INTERVAL=1"
    if low in ("yearly", "annually", "every year"):
        return "RRULE:FREQ=YEARLY;INTERVAL=1"
    m = re.fullmatch(r"every\s+(\d+)\s+(day|week|month|year)s?", low)
    if m:
        freq = {"day": "DAILY", "week": "WEEKLY", "month": "MONTHLY", "year": "YEARLY"}[m.group(2)]
        return f"RRULE:FREQ={freq};INTERVAL={int(m.group(1))}"
    days = [d for d in re.findall(r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*", low)]
    if days and re.match(r"(every|weekly|each|on)\b", low):
        byday = ",".join(dict.fromkeys(_WEEKDAYS[d] for d in days))
        interval = 2 if "other" in low or "2 weeks" in low else 1
        return f"RRULE:FREQ=WEEKLY;INTERVAL={interval};BYDAY={byday}"
    raise BadTaskArgs("repeat: use daily, weekdays, weekly, monthly, yearly, 'every 2 weeks', "
                     "'every mon,fri' or an RRULE")


_DURATION_PART = re.compile(r"(\d+(?:\.\d+)?)\s*(days?|d|hours?|hrs?|h|minutes?|mins?|m)(?![a-z])", re.I)


def parse_duration(value: Any):
    """'90m' / '1h30m' / '2 hours' / '45' (minutes) / '2d' -> timedelta."""
    from datetime import timedelta
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minutes = float(value)
    else:
        text = str(value or "").strip().lower()
        if not text:
            return None
        if re.fullmatch(r"\d+(?:\.\d+)?", text):
            minutes = float(text)
        else:
            parts = _DURATION_PART.findall(text)
            if not parts or _DURATION_PART.sub("", text).strip(" ,and") != "":
                raise BadTaskArgs("duration: use '30m', '1h', '1h30m', '2 hours', '2d' or minutes")
            minutes = 0.0
            for number, unit in parts:
                factor = {"d": 1440, "h": 60, "m": 1}[unit[0]]
                minutes += float(number) * factor
    if minutes <= 0 or minutes > 366 * 1440:
        raise BadTaskArgs("duration must be more than 0 and at most a year")
    return timedelta(minutes=minutes)


def _all_day_trigger(days_before: int, hhmm: str) -> str:
    hour, minute = (int(x) for x in hhmm.split(":"))
    offset = days_before * 24 * 60 - (hour * 60 + minute)
    if offset <= 0:
        return f"TRIGGER:P0DT{hour}H{minute}M0S"
    return f"TRIGGER:-P{offset // 1440}DT{offset % 1440 // 60}H{offset % 60}M0S"


def parse_reminder(value: Any, *, all_day: bool) -> str:
    """Reminder words / TRIGGER:... -> TickTick trigger. All-day fires at ALL_DAY_REMINDER_TIME."""
    from src.constants import ALL_DAY_REMINDER_TIME
    text = str(value or "").strip()
    low = text.lower()
    if low.startswith("trigger:"):
        return text
    if low in ("at time", "on time", "at start", "0", "now", "on the day"):
        return _all_day_trigger(0, ALL_DAY_REMINDER_TIME) if all_day else "TRIGGER:PT0S"
    m = re.fullmatch(r"(\d+)\s*(m|min|mins|minutes?|h|hours?|d|days?)\s*(before|early)?", low)
    if m and all_day and m.group(2)[0] == "d":
        return _all_day_trigger(int(m.group(1)), ALL_DAY_REMINDER_TIME)
    if m:
        n, unit = int(m.group(1)), m.group(2)[0]
        hours, minutes, days = (n, 0, 0) if unit == "h" else ((0, n, 0) if unit == "m" else (0, 0, n))
        return f"TRIGGER:-P{days}DT{hours}H{minutes}M0S"
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?:\s*(on the day|day before))?", low)
    if m and all_day:
        hhmm = f"{int(m.group(1))}:{int(m.group(2)):02d}"
        return _all_day_trigger(1 if m.group(3) == "day before" else 0, hhmm)
    raise BadTaskArgs("reminders: use 'at time', '15m before', '1h before', '1d before', or for an all-day "
                     "task '9:00' (that day) / '9:00 day before'")


_MOVED_NOTE = " (date moved to the repeat's first day)"


# ── formatting ────────────────────────────────────────────────────────────

def _when(d: dict) -> str | None:
    """Task date text: day, all-day span, time, or time span."""
    if not d.get("day"):
        return None
    if d.get("all_day"):
        first, last = d.get("start_day"), d["day"]
        return f"{first} to {last}" if first and first < last else last
    from src.settings.user_time import user_timezone
    tz = user_timezone()
    start, due = d.get("start"), d.get("due")
    end = datetime.fromisoformat(due or start).astimezone(tz)
    if start and due and start != due:
        begin = datetime.fromisoformat(start).astimezone(tz)
        if begin.date() == end.date():
            return f"{begin:%Y-%m-%d %H:%M}-{end:%H:%M}"
        return f"{begin:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M}"
    return f"{end:%Y-%m-%d %H:%M}"


def _line(d: dict) -> str:
    bits = [f"[{d['title']}](#todo-{d['id']})"]
    when = _when(d)
    if when:
        bits.append(when)
    if d.get("list"):
        bits.append(f"list {d['list']}")
    if d.get("section"):
        bits.append(f"section {d['section']}")
    if d.get("priority") not in (None, "none"):
        bits.append(f"{d['priority']} priority")
    if d.get("repeat"):
        bits.append("repeats " + d["repeat"].removeprefix("RRULE:"))
    if d.get("tags"):
        bits.append("#" + " #".join(d["tags"]))
    if d.get("status") != "open":
        bits.append("won't do" if d.get("status") == "abandoned" else d.get("status"))
    if d.get("checklist"):
        done = sum(1 for c in d["checklist"] if c.get("done"))
        bits.append(f"checklist {done}/{len(d['checklist'])}")
    if d.get("sync_error"):
        bits.append("not synced yet")
    if d.get("mirrored"):
        bits.append("mirrored to TickTick")
    elif d.get("mirror") is False:
        bits.append("kept out of TickTick")
    if d.get("timeline"):
        bits.append(f"from Timeline {d['timeline']['id']}")
    if d.get("pinned"):
        bits.append("pinned")
    if d.get("estimate_minutes"):
        bits.append(f"estimate {d['estimate_minutes']}m")
    if d.get("parent_id"):
        bits.append(f"subtask of {d['parent_id']}")
    if d.get("project_id"):
        bits.append(f"project {(d.get('project') or {}).get('name') or d['project_id']}")
    if d.get("blocked_by"):
        bits.append("blocked by " + ", ".join(d["blocked_by"]))
    if d.get("attachments"):
        bits.append(f"{len(d['attachments'])} attachment(s)")
    return " · ".join(bits) + f" (id: {d['id']})"


_TASK_ID = re.compile(r"[0-9a-f]{32}")


def _blockers_by_id(db, owner: str, meta: dict) -> dict:
    """``blocked_by`` exact titles -> ids."""
    if meta.get("blocked_by"):
        meta["blocked_by"] = [x if _TASK_ID.fullmatch(str(x)) else _resolve(db, owner, {"id": x}).id
                              for x in meta["blocked_by"]]
    return meta


def _project_rows(db, owner: str, value, rows: list) -> list:
    """Tasks linked to the project (id or name) or in its synced issue list; a parent just before its subtasks."""
    from src.projects import code as project_code
    from src.tasks import write
    found = write._find_project(db, owner, value)
    if found is None:
        raise ValueError(f"no project '{value}'; manage_project action=list shows them")
    sync = project_code.get_code(owner, found.id).get("issues_sync") or {}
    issues = sync.get("task_list_id") if sync.get("enabled") else None
    rows = [r for r in rows if write.task_meta(r)["project"] == found.id or (issues and r.list_id == issues)]
    ids = {r.id for r in rows}
    below: dict = {}
    for r in rows:
        below.setdefault(r.parent_id if r.parent_id in ids else None, []).append(r)
    out: list = []

    def walk(parent) -> None:
        for r in below.pop(parent, []):
            out.append(r)
            walk(r.id)
    walk(None)
    return out


def _meta_args(args: dict) -> dict:
    """Project / blocked_by / estimate args -> write.set_meta kwargs (only those given)."""
    out: dict[str, Any] = {}
    if "project" in args and args["project"] is not None:
        out["project"] = str(args["project"]).strip()
    if "blocked_by" in args and args["blocked_by"] is not None:
        raw = args["blocked_by"]
        words = [x for x in re.split(r"[,\s]+", str(raw)) if x]
        out["blocked_by"] = raw if isinstance(raw, list) else \
            words if all(_TASK_ID.fullmatch(x) for x in words) else [str(raw).strip()]
    if "estimate" in args and args["estimate"] is not None:
        raw = args["estimate"]
        if raw in ("", 0, "0"):
            out["estimate"] = 0
        else:
            span = parse_duration(raw)
            out["estimate"] = int(span.total_seconds() // 60) if span else 0
    return out


def _detail(d: dict) -> str:
    lines = [_line(d)]
    if d.get("content"):
        lines.append(d["content"])
    for i, c in enumerate(d.get("checklist") or []):
        lines.append(f"  {i}. [{'x' if c.get('done') else ' '}] {c.get('title')} (item id: {c.get('id')})")
    if d.get("reminders"):
        lines.append("reminders: " + ", ".join(d["reminders"]))
    for a in d.get("attachments") or []:
        lines.append(f"attachment {a['kind']}: {a['ref']}" + (f" ({a['title']})" if a.get("title") else ""))
    if d.get("conflict"):
        lines.append("note: TickTick changed this task too; its values won for: "
                     + ", ".join(sorted((d["conflict"] or {}).get("local", {}))))
    return "\n".join(lines)


# ── tool ──────────────────────────────────────────────────────────────────

def _fields(args: dict, row_all_day: bool | None = None) -> dict:
    """Agent args -> todo_write fields."""
    out: dict[str, Any] = {}
    if "title" in args and args["title"] is not None:
        out["title"] = args["title"]
    if "content" in args or "notes" in args:
        out["content"] = str(args.get("content", args.get("notes")) or "")
    if args.get("kind"):
        out["kind"] = {"task": "text", "todo": "text"}.get(str(args["kind"]).lower(), str(args["kind"]).lower())
    all_day = None
    for key, column in (("due", "due_at"), ("start", "start_at")):
        if key in args:
            moment, is_all_day, tz_name = parse_when(args[key])
            out[column] = moment
            if moment is not None:
                all_day = is_all_day if all_day is None else (all_day and is_all_day)
                if tz_name:
                    out["timezone"] = tz_name
    if "all_day" in args:
        out["all_day"] = bool(args["all_day"])
    elif all_day is not None:
        out["all_day"] = all_day
    if args.get("timezone"):
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(str(args["timezone"]))
            out["timezone"] = str(args["timezone"])
        except Exception:
            raise BadTaskArgs(f"unknown timezone '{args['timezone']}'") from None
    elif "timezone" in args and args["timezone"] is not None:
        out["timezone"] = None
    if "repeat" in args:
        out["rrule"] = parse_repeat(args["repeat"])
    if args.get("repeat_from"):
        out["repeat_from"] = {"due": "0", "due date": "0", "completion": "1", "completed": "1",
                              "calendar": "2"}.get(str(args["repeat_from"]).lower(), str(args["repeat_from"]))
    if "reminders" in args:
        raw = args["reminders"] if isinstance(args["reminders"], list) else [args["reminders"]]
        out["reminders"] = [parse_reminder(r, all_day=bool(out.get("all_day", row_all_day))) for r in raw if str(r).strip()]
    if "priority" in args:
        out["priority"] = args["priority"]
    if "tags" in args:
        tags = args["tags"]
        out["tags"] = [t.lstrip("#") for t in (tags if isinstance(tags, list) else re.split(r"[,\s]+", str(tags)))
                       if str(t).strip()]
    if "checklist" in args:
        out["checklist"] = args["checklist"] if isinstance(args["checklist"], list) else \
            [s for s in str(args["checklist"]).split("\n") if s.strip()]
        out.setdefault("kind", "checklist")
    return out


def _schedule(fields: dict, args: dict, row=None) -> None:
    """Task time span; new start alone moves task, keeps span."""
    from datetime import timedelta
    has_start, has_due = "start_at" in fields, "due_at" in fields
    all_day = bool(fields.get("all_day", row.all_day if row is not None else False))
    raw = args.get("duration")
    if raw not in (None, ""):
        duration = parse_duration(raw)
        step = timedelta(days=max(1, round(duration.total_seconds() / 86400)) - 1) if all_day else duration
        if has_start and fields["start_at"] is not None:
            fields["due_at"] = fields["start_at"] + step
        elif has_due and fields["due_at"] is not None:
            fields["start_at"] = fields["due_at"] - step
        elif row is not None and (row.start_at or row.due_at):
            fields["start_at"] = row.start_at or row.due_at
            fields["due_at"] = fields["start_at"] + step
        else:
            raise (BadTaskArgs if row is None else ValueError)("duration needs a start or due date")
        return
    if row is None or has_start == has_due:
        return
    same_mode = bool(row.all_day) == all_day
    if has_start:
        new_start = fields["start_at"]
        if new_start is None or row.due_at is None:
            return
        if not same_mode:
            fields["due_at"] = new_start
        elif row.start_at is None:
            if new_start > row.due_at:
                fields["due_at"] = new_start
        elif row.due_at > row.start_at:
            fields["due_at"] = new_start + (row.due_at - row.start_at)
        else:
            fields["due_at"] = new_start
        return
    new_due = fields["due_at"]
    if new_due is None or row.start_at is None:
        return
    if not same_mode or new_due < row.start_at:
        fields["start_at"] = new_due


def _iso_utc(value: datetime | None) -> str:
    from core.database import utc_iso
    return utc_iso(value) or ""


def _previous_args(row, fields: dict) -> dict:
    """Old values of changed columns as update args (same call undoes)."""
    out: dict[str, Any] = {}
    cols = set(fields)
    if cols & {"start_at", "due_at", "all_day", "timezone"}:
        out["start"] = _iso_utc(row.start_at)
        out["due"] = _iso_utc(row.due_at)
        out["all_day"] = bool(row.all_day)
        out["timezone"] = row.timezone or ""
    if "title" in cols:
        out["new_title"] = row.title or ""
    if "content" in cols:
        out["content"] = row.content or ""
    if "kind" in cols:
        out["kind"] = row.kind or "text"
    if "rrule" in cols:
        out["repeat"] = row.rrule or "none"
    if "repeat_from" in cols and row.repeat_from:
        out["repeat_from"] = row.repeat_from
    if "reminders" in cols:
        out["reminders"] = loads_or(row.reminders, [])
    if "priority" in cols:
        out["priority"] = int(row.priority or 0)
    if "tags" in cols:
        out["tags"] = loads_or(row.tags, [])
    if "checklist" in cols:
        out["checklist"] = loads_or(row.checklist, [])
    if "list_id" in cols:
        out["list"] = row.list_id
    if cols & {"list_id", "column_id"}:
        out["column"] = row.column_id or ""
    if "mirror" in cols:
        out["mirror"] = {True: "on", False: "off"}.get(row.mirror, "list")
    if "mirror_list" in cols:
        out["mirror_list"] = row.mirror_list or "inbox"
    return out


def _mirror_args(db, owner: str, args: dict) -> "tuple[str | None, str | None]":
    """``mirror`` / ``mirror_list`` args -> (mode, local list id; "" = Inbox), None when not given."""
    from src.constants import TASK_MIRROR_CHOICES
    mode = None
    if "mirror" in args and args["mirror"] not in (None, ""):
        raw = args["mirror"]
        mode = {True: "on", False: "off"}.get(raw) if isinstance(raw, bool) else str(raw).strip().lower()
        if mode not in TASK_MIRROR_CHOICES:
            raise BadTaskArgs(f"mirror must be one of {', '.join(TASK_MIRROR_CHOICES)}")
    target = None
    if "mirror_list" in args and args["mirror_list"] is not None:
        name = str(args["mirror_list"]).strip()
        lst = _list_or_error(db, owner, name) if name else None
        if lst is not None and lst.local_only:
            raise ValueError(f"list '{lst.name}' is Outis-only; mirror_list must be a list that syncs to TickTick")
        target = "" if lst is None or lst.is_inbox else lst.id
    return mode, target


def _agenda(db, owner: str, args: dict, lists: dict, tz) -> tuple[str, list, list]:
    """Dated tasks + subscribed events in range. Returns (text, tasks, events)."""
    from src.tasks import store
    from src.constants import AGENDA_DEFAULT_DAYS
    from src.tools.impl.calendar import agenda_range, agenda_text
    start, end = agenda_range(args, tz, default_days=AGENDA_DEFAULT_DAYS)
    list_id = None
    if args.get("list"):
        lst = store.find_list(db, owner, args["list"])
        if lst is None:
            raise ValueError(f"no list '{args['list']}'; find_tasks action=lists shows them")
        list_id = lst.id
    return agenda_text(db, owner, start, end, viewer_tz=tz, query=args.get("query"),
                       calendar=args.get("calendar") or None, list_id=list_id)


def _calendars(db, owner: str) -> tuple[str, list]:
    """Subscribed calendars, read-only. Returns (text, rows)."""
    from core.database import CalendarCal
    from src.tools.impl.calendar import calendar_owner
    cals = db.query(CalendarCal).filter(CalendarCal.owner == calendar_owner(owner)).all()
    rows = [{"name": c.name, "id": c.id, "source": c.source or "caldav", "read_only": True} for c in cals]
    if not rows:
        return ("No subscribed calendars (CalDAV / imported .ics). The user's own calendar items are "
                "dated tasks."), rows
    lines = [f"Found {len(rows)} subscribed calendar(s) (read-only; their events show in find_tasks action=agenda):"]
    lines += [f"- {c['name']} ({c['source']}, calendar id: {c['id']})" for c in rows]
    return "\n".join(lines), rows


def _column_id(db, owner: str, list_id: str, value) -> str | None:
    """List's kanban column by id or name ("" = none)."""
    from core.database import TaskColumn
    key = str(value or "").strip()
    if not key:
        return None
    for col in db.query(TaskColumn).filter(TaskColumn.owner == owner, TaskColumn.list_id == list_id,
                                           TaskColumn.sync_pending.is_distinct_from("delete")).all():
        if col.id == key or (col.name or "").lower() == key.lower():
            return col.id
    from src.tasks.arrange import sections_of
    names = ", ".join(c.name for c in sections_of(db, owner, list_id).get(list_id, []))
    raise ValueError(f"no section '{key}' in that list; its sections: {names or 'none'} "
                     "(organise_tasks update_list sections makes them)")


def _list_or_error(db, owner: str, name) -> Any:
    """List by name / id, else an error naming the lists there are."""
    from src.tasks import store
    lst = store.find_list(db, owner, name)
    if lst is None:
        names = ", ".join(l.name for l in store.load_lists(db, owner) if l.name)
        raise ValueError(f"no list '{name}'; resend with one of: {names or 'inbox'} "
                         "(or organise_tasks create_list first if the user wants a new one)")
    return lst


def _resolve(db, owner: str, args: dict):
    from core.database import TaskItem
    key = str(args.get("id") or args.get("task_id") or "").strip()
    rows = db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.deleted_at.is_(None))
    if key:
        row = rows.filter(TaskItem.id == key).first()
        if row is not None:
            return row
    name = key or str(args.get("title") or "").strip()
    if not name:
        raise BadTaskArgs("give the task id (or its exact title)")
    matches = [r for r in rows.filter(TaskItem.draft_at.is_(None)).all()
               if (r.title or "").strip().lower() == name.lower()]
    open_matches = [r for r in matches if int(r.status or 0) == 0] or matches
    if len(open_matches) == 1:
        return open_matches[0]
    if not open_matches:
        raise ValueError(f"no task named '{name}'; find_tasks action=search finds it")
    raise ValueError(f"{len(open_matches)} tasks are named '{name}'; use the id")


def canonical_action(raw: Any, default: str = "") -> str:
    """Action name as sent -> engine action (aliases read)."""
    action = str(raw or default).strip().lower()
    return _ALIASES.get(action, action)


async def run_task_action(content: str, owner: str = "", *, draft: bool = False, agent: bool = False,
                          confirmed: bool = False) -> dict:
    """One task action, any of the three tools' (the shared engine under find_tasks / change_task / organise_tasks;
    app routes call it too). ``draft`` = Calendar "+ New" placeholder (never agent arg). ``agent``: model's
    call: add needs an explicit list (inbox only by name) unless ``confirmed`` (the user approved this exact
    call, e.g. a Lookout card: inbox default); unknown params are the tool's check.
    """
    import asyncio
    from core.database import SessionLocal
    from src.tasks import arrange, external, store, write
    from src.settings.user_time import user_timezone

    owner = owner or ""
    try:
        args = tool_args(content)
    except ValueError as exc:
        return _error(str(exc))
    action = canonical_action(args.get("action"), "today")
    if action not in _ACTIONS:
        return invalid_args(f"unknown action '{action}'; use one of: {', '.join(_ACTIONS)}")
    tool = TASK_TOOL_OF[action]
    wiki_ids = _wiki_ids(args)
    if wiki_ids is not None:
        return await _wiki_item_call(owner, action, args, wiki_ids)
    from src.tools import list_forms
    if tool in list_forms.UNDO_ARG_TOOLS and action != "bulk_update" and list_forms.undo_requested(args):
        out = await asyncio.to_thread(list_forms.undo, owner, list_forms.undo_requested(args))
        if out.get("response"):
            out["output"] = out.pop("response")
        return out
    from src.tools.impl import task_batch

    async def run_one(single):
        if agent and action == "update":
            from src.tools.schemas import unknown_params_error
            if bad := unknown_params_error(tool, single):
                return invalid_args(bad)
        return await run_task_action(json.dumps(single), owner, agent=agent, confirmed=confirmed)
    if action == "add" and task_batch.wants(args) and not draft:
        try:
            items = task_batch.flatten({**args, "action": action})
        except ValueError as exc:
            return invalid_args(f"{exc}; nothing was added")
        batch = task_batch.Batch(run_one, items, check_names=agent)
        out = await list_forms.run(tool, action, {"action": action, "items": items}, batch.one, owner=owner)
        out["output"] = "\n".join([out.pop("response"), *(f"Note: {n}" for n in await batch.finish())])
        out["created_ids"] = list(batch.made.values())
        return out
    if list_forms.form_for(tool, action, args) and not draft:
        out = await list_forms.run(tool, action, {**args, "action": action}, run_one, owner=owner)
        out["output"] = out.pop("response")
        return out
    tz = user_timezone()
    configured = await asyncio.to_thread(external.synced, owner)
    if action == "bulk_update":
        from src.data import bulk_tidy

        def _bulk(owner_value, a):
            _issue_rows_reset()
            out, changed = bulk_tidy.tasks_bulk_update(owner_value, a)
            out["_changed"] = changed
            out["_issue_rows"] = _issue_rows_seen()
            return out

        result = await asyncio.to_thread(bulk_tidy.run_action, _bulk, owner, args)
        if (result.pop("_changed", False) or result.get("bulk_undo")) and configured:
            external.changed(owner)
        outside = bool(result.pop("_outside", False))
        issue_rows = bool(result.pop("_issue_rows", False))
        if result.get("response"):
            result["output"] = result.pop("response")
            if outside:
                result["untrusted_content"] = True
            else:
                result["own_data_result"] = True
        return _mark_issue_source(result, issue_rows)

    if action == "plan_day":
        return await _plan_day(owner, args)

    created_ids: list[str] = []
    conflicts: list[str] = []
    trashed_ids: list[str] = []
    read_rows: dict = {}
    previous: dict = {}
    list_undo: dict = {}
    template_gone: dict = {}
    arranged: dict = {}

    def _run():
        undo_note = ""
        with SessionLocal() as db:
            lists = store.lists_by_id(db, owner)
            if action == "lists":
                counts = store.open_counts(db, owner)
                rows = store.load_lists(db, owner, include_closed=True)
                if not rows:
                    return "No lists yet.", False, False
                return _lists_text(db, owner, rows, counts, lists), False, any(_shared_list(l) for l in rows)
            if action in ("today", "tomorrow", "upcoming", "overdue", "inbox", "all", "list", "search", "completed",
                          "notes", "unscheduled"):
                list_id = None
                if action == "list" or args.get("list"):
                    lst = store.find_list(db, owner, args.get("list"))
                    if lst is None:
                        raise ValueError(f"no list '{args.get('list')}'; find_tasks action=lists shows them")
                    list_id = lst.id
                query = str(args.get("query") or "").strip() or None
                if action == "search" and not query:
                    raise BadTaskArgs("search needs a query")
                view = {"search": "all"}.get(action, action)
                rows = store.query_items(db, owner, view, list_id=list_id, days=int(args.get("days") or 7),
                                         viewer_tz=tz, search=query, tag=args.get("tag") or None,
                                         limit=None)
                if args.get("project"):
                    rows = _project_rows(db, owner, args["project"], rows)
                total = len(rows)
                try:
                    limit = max(0, int(args.get("limit") or 0))
                except (TypeError, ValueError):
                    limit = 0
                if limit:
                    rows = rows[:limit]
                items = store.annotate(db, owner, store.serialize(rows, lists, tz))
                wiki = "" if args.get("project") else _wiki_section(owner, action, args, lst if list_id else None, tz)
                if not items:
                    return (f"No tasks ({action})." + wiki), False, False
                head = (f"{total} tasks ({action}); showing {len(items)} (limit=0 lists all):\n"
                        if len(items) < total else "")
                return (head + "\n".join("- " + _line(d) for d in items) + wiki), False, \
                    _items_outside(rows, lists)
            if action == "filter":
                from src.tasks import filters as task_filters
                key = str(args.get("name") or args.get("id") or "").strip()
                saved = task_filters.find(owner, key) if key else None
                if saved is None:
                    names = ", ".join(f["name"] for f in task_filters.load(owner))
                    raise ValueError(f"no saved filter '{key}'; saved: {names or 'none'}")
                rows = task_filters.query(db, owner, saved, viewer_tz=tz,
                                          search=str(args.get("query") or "").strip() or None)
                items = store.annotate(db, owner, store.serialize(rows, lists, tz))
                if not items:
                    return f"No tasks (filter {saved['name']}).", False, False
                return (f"Filter {saved['name']}: {len(items)} task(s)\n"
                        + "\n".join("- " + _line(d) for d in items)), False, _items_outside(rows, lists)
            if action == "agenda":
                text, tasks, events = _agenda(db, owner, args, lists, tz)
                read_rows.update(tasks=tasks, events=events)
                return text, False, bool(events) or _items_outside(tasks, lists)
            if action == "calendars":
                text, cals = _calendars(db, owner)
                read_rows["calendars"] = cals
                return text, False, bool(cals)
            if action == "create_list":
                name = str(args.get("name") or args.get("new_name") or args.get("list") or "").strip()
                row = write.create_list(db, owner, name, kind=str(args.get("kind") or "task").lower(),
                                        color=args.get("color"), local_only=_sync_off(args) is True)
                parts = arrange.arrange_list(db, owner, row, args)
                db.commit()
                arranged.update(label=row.name, step="task_new_list", id=row.id,
                                args={"list_id": row.id, "new_folder": parts.get("new_folder")})
                return (f"Created list '{row.name}'" + (" (Outis only, not in TickTick)" if row.local_only else "")
                        + _arranged_text(db, owner, row, parts) + f" (list id: {row.id})."), True, False
            if action in ("update_folder", "delete_folder"):
                folder = arrange.need_folder(db, owner, args.get("folder"))
                old, fid = folder.name, folder.id
                if action == "update_folder":
                    if not str(args.get("new_name") or "").strip():
                        raise BadTaskArgs("update_folder needs folder and new_name; a list moves folder with update_list")
                    new = write.rename_folder(db, owner, fid, args["new_name"]).name
                    undo_args = {"folder_id": fid, "renamed": [old, new]}
                    text = f"Renamed the list folder '{old}' to '{new}'."
                else:
                    gone = write.delete_folder(db, owner, fid)
                    undo_args = {"folder_id": fid, "deleted": gone}
                    text = f"Deleted the list folder '{old}'; its {len(gone['members'])} list(s) stay, in no folder."
                db.commit()
                arranged.update(label=old, step="task_folder", args=undo_args)
                return text, True, False
            if action in ("save_filter", "delete_filter"):
                from src.tasks import filters as task_filters
                key = str(args.get("name") or args.get("id") or "").strip()
                if action == "save_filter":
                    if not key:
                        raise BadTaskArgs("save_filter needs name and where")
                    before, after = arrange.save_filter(db, owner, key, args.get("where"), args.get("new_name"))
                    text = (f"{'Changed' if before else 'Saved'} the filter {arrange.filter_text(after, lists)}. "
                            "It is in the Tasks window; read it with find_tasks filter.")
                else:
                    before, after = task_filters.find(owner, key) if key else None, None
                    if before is None:
                        names = ", ".join(f["name"] for f in task_filters.load(owner))
                        raise ValueError(f"no saved filter '{key}'; saved: {names or 'none'}")
                    task_filters.delete(owner, before["id"])
                    text = f"Deleted the saved filter '{before['name']}'; its tasks stay."
                arranged.update(label=(after or before)["name"], step="task_filter",
                                args={"before": before, "after": after})
                return text, False, False
            if action in ("update_list", "delete_list"):
                lst = store.find_list(db, owner, args.get("list") or args.get("id"))
                if lst is None or (not args.get("list") and not args.get("id")):
                    raise ValueError(f"no list '{args.get('list') or args.get('id') or ''}'; find_tasks action=lists shows them")
                if action == "update_list":
                    archived = args.get("archived")
                    base = any(k in args for k in ("new_name", "archived", "color", "sync"))
                    if not base and not any(k in args for k in ("sections", "remove_sections", "folder", "view")):
                        raise BadTaskArgs("update_list needs new_name, archived, color, sync, sections, "
                                          "remove_sections, folder or view")
                    old = dict(list_id=lst.id, name=lst.name, color=lst.color, closed=bool(lst.closed),
                               local_only=bool(lst.local_only))
                    if base:
                        write.update_list(db, owner, lst.id, name=args.get("new_name") or None,
                                          color=args.get("color"),
                                          closed=None if archived is None else bool(archived),
                                          local_only=_sync_off(args))
                    parts = arrange.arrange_list(db, owner, lst, args)
                    db.commit()
                    db.refresh(lst)
                    if base:
                        list_undo.update(old, set_name=lst.name)
                    if parts:
                        arranged.update(label=lst.name, step="task_arrange", id=lst.id,
                                        args={"list_id": lst.id, "undo": parts})
                    return (f"Updated list '{lst.name}'" + (" (archived)" if lst.closed else "")
                            + (" (Outis only, not in TickTick)" if lst.local_only else "")
                            + _arranged_text(db, owner, lst, parts)
                            + f" (list id: {lst.id})."), True, _shared_list(lst)
                info = store.list_delete_info(db, owner, lst.id)
                if info["is_inbox"]:
                    raise ValueError("the inbox can't be deleted")
                where = " here and in TickTick" if info["synced"] and configured else ""
                if not args.get("confirm"):
                    return (f"Deleting list '{info['name']}' also deletes its {info['tasks']} task(s) "
                            f"({info['open']} open) and {info['notes']} note(s){where}. Ask the user; "
                            "when they confirm, call delete_list again with confirm=true."), False, _shared_list(lst)
                write.delete_list(db, owner, lst.id)
                db.commit()
                return (f"Moved list '{info['name']}' and its {info['tasks']} task(s) and "
                        f"{info['notes']} note(s) to the Trash (deleted{where}; restorable)."), True, \
                    _shared_list(lst)
            if action in _T16_ACTIONS:
                return _t16(db, owner, action, args, lists, tz, created_ids, template_gone)
            if action == "view":
                row = _resolve(db, owner, args)
                return _detail(store.annotate(db, owner, [store.item_dict(row, lists, viewer_tz=tz)])[0]), False, \
                    _items_outside([row], lists)
            if action == "add":
                fields = _fields(args)
                title = fields.pop("title", None)
                if not title:
                    raise BadTaskArgs("add needs a title")
                if agent and not confirmed and not str(args.get("list") or "").strip():
                    names = ", ".join(l.name for l in store.load_lists(db, owner) if l.name)
                    raise BadTaskArgs("add needs list: nothing was added. Resend with the list it belongs in "
                                     f"({names or 'inbox'}); list='inbox' only when the user asked for the "
                                     "Inbox. Not sure which list: ask_user.")
                lst = _list_or_error(db, owner, args.get("list"))
                if args.get("column"):
                    fields["column_id"] = _column_id(db, owner, lst.id, args["column"])
                if args.get("parent"):
                    fields["parent_id"] = _resolve(db, owner, {"id": args["parent"]}).id
                _schedule(fields, args)
                mode, target = _mirror_args(db, owner, args)
                meta = _blockers_by_id(db, owner, _meta_args(args))
                row = write.create_item(db, owner, list_id=lst.id, title=title, draft=draft, **fields)
                if mode is not None or target is not None:
                    write.set_mirror(db, owner, row.id, mode, mirror_list=target)
                if meta:
                    write.set_meta(db, owner, row.id, **meta)
                moved = _MOVED_NOTE if getattr(row, "_moved_to_rule", False) else ""
                db.commit()
                created_ids.append(row.id)
                lists = store.lists_by_id(db, owner)
                return ("Added " + _line(store.item_dict(row, lists, viewer_tz=tz)) + moved, True,
                        _items_outside([row], lists))
            row = _resolve(db, owner, args)
            if action == "update":
                changes = {k: v for k, v in args.items()
                           if k not in ("id", "task_id", "title", "new_title", "list", "column")}
                if args.get("new_title"):
                    changes["title"] = args["new_title"]
                elif (args.get("id") or args.get("task_id")) and args.get("title"):
                    changes["title"] = args["title"]
                fields = _fields(changes, row_all_day=bool(row.all_day))
                _schedule(fields, args, row)
                if args.get("list"):
                    fields["list_id"] = _list_or_error(db, owner, args["list"]).id
                if "column" in args:
                    fields["column_id"] = _column_id(db, owner, fields.get("list_id") or row.list_id, args["column"])
                mode, target = _mirror_args(db, owner, args)
                mirror_cols = {k: 1 for k, v in (("mirror", mode), ("mirror_list", target)) if v is not None}
                meta = _blockers_by_id(db, owner, _meta_args(args))
                if not fields and not mirror_cols and not meta:
                    raise BadTaskArgs("nothing to change")
                previous.update(_previous_args(row, {**fields, **mirror_cols}), _id=row.id)
                if meta:
                    old = write.task_meta(row)
                    previous.update({k: (old[k] or ("" if k == "project" else 0 if k == "estimate" else []))
                                     for k in meta})
                if fields:
                    write.update_item(db, owner, row.id, fields)
                if mirror_cols:
                    write.set_mirror(db, owner, row.id, mode, mirror_list=target)
                if meta:
                    write.set_meta(db, owner, row.id, **meta)
                verb = "Updated"
            elif action == "wont_do":
                if int(row.status or 0) != 0:
                    raise ValueError(f"'{row.title}' is not open (already done or won't do); reopen it first")
                write.set_wont_do(db, owner, row.id, True)
                verb = "Won't do:"
            elif action in ("complete", "reopen"):
                before = row.due_at or row.start_at
                write.set_done(db, owner, row.id, done=action == "complete", roll_forward=not configured)
                verb = "Completed" if action == "complete" else "Reopened"
                if action == "complete" and int(row.status or 0) == 0 and (row.due_at or row.start_at) != before:
                    verb = "Completed this occurrence; next one:"
                if action == "reopen" and getattr(row, "_undone", False):
                    verb = "Undid the last completion; back to"
                    if configured:
                        undo_note = ("\n(TickTick may still list the completed occurrence in its"
                                     " Completed view; it is not removed there.)")
            elif action in ("check_item", "uncheck_item"):
                write.set_checklist_item(db, owner, row.id, args.get("item", 0), done=action == "check_item")
                verb = "Checked off an item in" if action == "check_item" else "Unchecked an item in"
            else:
                title = row.title
                outside = _items_outside([row], lists)
                write.delete_item(db, owner, row.id)
                db.commit()
                trashed_ids.append(row.id)
                return f"Moved '{title}' to the Trash (restorable).", True, outside
            db.commit()
            db.refresh(row)
            moved = _MOVED_NOTE if getattr(row, "_moved_to_rule", False) else ""
            lists = store.lists_by_id(db, owner)
            shown = store.item_dict(row, lists, viewer_tz=tz)
            if shown.get("conflict"):
                conflicts.extend(sorted((shown["conflict"] or {}).get("local", {})))
            return (f"{verb} " + _line(shown)
                    + moved + undo_note), True, _items_outside([row], lists)

    def _locked():
        _issue_rows_reset()
        with write.owner_lock(owner):
            return (*_run(), _issue_rows_seen())

    try:
        text, changed, untrusted, issue_rows = await asyncio.to_thread(_locked)
    except BadTaskArgs as exc:
        return invalid_args(str(exc))
    except (ValueError, write.TodoError) as exc:
        return _error(str(exc))
    if changed and configured:
        external.changed(owner)
    result = _mark_issue_source(_ok(text, untrusted=untrusted), issue_rows)
    if conflicts:
        from src.tools import outcome as _outcome
        _outcome.set_outcome(result, "changed", "TickTick's values kept")
        _outcome.add_note(result, "changed", "TickTick changed this task too; its values won for: "
                          + ", ".join(conflicts))
    if created_ids:
        result["id"] = created_ids[0]
        result["created_ids"] = list(created_ids)
    if previous:
        result["id"] = previous.pop("_id")
        result["previous"] = previous
    if list_undo:
        result["id"] = list_undo["list_id"]
        result["previous"] = {"action": "update_list", "list": list_undo["list_id"], "new_name": list_undo["name"],
                              "archived": list_undo["closed"],
                              **({"color": list_undo["color"]} if list_undo["color"] else {})}
    if arranged.get("id"):
        result["id"] = arranged["id"]
    steps = [{"op": "internal", "name": "task_list", "label": list_undo["name"], "args": list_undo}] \
        if list_undo else []
    if arranged:
        steps.append({"op": "internal", "name": arranged["step"], "label": arranged["label"], "args": arranged["args"]})
    if steps:
        from src.tools import list_forms
        undo = list_forms.single_undo("organise_tasks", action, arranged.get("label") or list_undo["set_name"], steps,
                                      owner=owner)
        if undo:
            result["output"] = str(result.get("output") or "") + "\n" + undo.pop("undo_hint")
            result.update(undo)
    if template_gone:
        from src.tools import list_forms
        result["template"] = dict(template_gone)
        undo = list_forms.single_undo("organise_tasks", "delete_template", template_gone["name"],
                                      [{"op": "internal", "name": "task_template", "label": template_gone["name"],
                                        "args": {"template": dict(template_gone)}}], owner=owner)
        if undo:
            result["output"] = str(result.get("output") or "") + "\n" + undo.pop("undo_hint")
            result.update(undo)
    if trashed_ids:
        result["id"] = trashed_ids[0]
        result["trash"] = {"source": "tasks", "id": trashed_ids[0]}
    result.update(read_rows)
    if result.get("events") or result.get("calendars"):
        # Mixed agenda: stricter source wins
        from src.trust.source_trust import is_trusted
        if is_trusted("ticktick"):
            result["trust_source"] = "caldav"
    return result


def _lists_text(db, owner: str, rows: list, counts: dict, lists: dict) -> str:
    """Every list with its folder and sections, then the empty folders and the saved filters."""
    from src.tasks import arrange, filters
    cols = arrange.sections_of(db, owner)
    folders = {f.id: f.name for f in arrange.folders_of(db, owner)}
    out = []
    for l in rows:
        where = f", folder {folders[l.folder_id]}" if l.folder_id in folders else ""
        secs = f", sections: {' | '.join(c.name for c in cols[l.id])}" if cols.get(l.id) else ""
        out.append(f"- {l.name}{' (inbox)' if l.is_inbox else ''}{' [notes]' if l.kind == 'note' else ''}"
                   f"{' [archived]' if l.closed else ''}: {counts.get(l.id, 0)} open{where}{secs} (list id: {l.id})")
    empty = [name for fid, name in folders.items() if not any(l.folder_id == fid for l in rows)]
    if empty:
        out.append("Empty folders: " + ", ".join(empty))
    saved = filters.load(owner)
    if saved:
        out += ["Saved filters (find_tasks filter):", *(f"- {arrange.filter_text(f, lists)}" for f in saved)]
    return "\n".join(out)


def _arranged_text(db, owner: str, lst, parts: dict) -> str:
    """What a create_list / update_list call set beside the list itself."""
    from src.constants import TASK_LIST_VIEWS
    from src.tasks import arrange
    bits = []
    if "sections" in parts:
        cols = arrange.sections_of(db, owner, lst.id).get(lst.id, [])
        bits.append("sections: " + (" | ".join(c.name for c in cols) or "none"))
    if "folder" in parts:
        folder = arrange.find_folder(db, owner, lst.folder_id) if lst.folder_id else None
        bits.append(f"folder {folder.name}{' (new)' if parts.get('new_folder') else ''}" if folder else "no folder")
    if "view" in parts:
        bits.append("shown as a " + next(k for k, v in TASK_LIST_VIEWS.items() if v == parts["view"][1]))
    return ", " + ", ".join(bits) if bits else ""


async def _plan_day(owner: str, args: dict) -> dict:
    """The agent's order of today's tasks, applied as one Undo run (src/tasks/plan_day.py)."""
    import asyncio
    from src.tasks import plan_day
    from src.tools import list_forms
    steps = args.get("steps")
    if not isinstance(steps, list) or not steps or not all(isinstance(s, dict) and s.get("id") for s in steps):
        return invalid_args("plan_day needs steps: [{id, time: 'HH:MM'}, ...], today's open tasks (find_tasks today) "
                            "in the order to do them; a task without time only moves to today")
    today = {t["id"]: t for t in await asyncio.to_thread(plan_day.candidates, owner)}
    left = []
    for step in steps:
        tid, time = str(step["id"]).strip(), str(step.get("time") or "").strip()
        task = today.get(tid)
        if time and not plan_day.is_time(time):
            return invalid_args(f"time '{time}' is not HH:MM (24 h); nothing was changed")
        if task is None:
            left.append(f"{tid}: not an open task of today or overdue (give it a date first: change_task update)")
        elif task.get("repeat"):
            left.append(f"{task['title']}: repeats, keeps its own time")
    out = await plan_day.apply(owner, steps)
    run = out.get("run")
    rows = [today[i["id"]]["title"] for i in (run or {}).get("items") or [] if i["id"] in today]
    text = f"Planned today: {len(rows)} task(s) changed" + (": " + ", ".join(rows) if rows else "") + "."
    if left:
        text += "\nLeft as they are:\n" + "\n".join(f"- {line}" for line in left)
    result = _ok(text)
    if run:
        undo = list_forms.single_undo("organise_tasks", "plan_day", "Plan my day",
                                      [{"op": "internal", "name": "task_day_plan", "label": "Plan my day",
                                        "args": {"run_id": run["id"]}}], owner=owner)
        if undo:
            result["output"] += "\n" + undo.pop("undo_hint")
            result.update(undo)
    return result


_T16_ACTIONS = ("duplicate", "templates", "save_template", "use_template", "delete_template", "attach", "detach")


def _template_line(t: dict) -> str:
    if t["kind"] == "list":
        cols = f", sections {', '.join(t['columns'])}" if t.get("columns") else ""
        return f"- list template '{t['name']}': {t['tasks']} task(s){cols} (template id: {t['id']})"
    bits = [f"title '{t['title']}'"]
    if t.get("subtasks"):
        bits.append(f"{t['subtasks']} subtask(s)")
    if t.get("checklist"):
        bits.append(f"checklist of {t['checklist']}")
    return f"- task template '{t['name']}': " + ", ".join(bits) + f" (template id: {t['id']})"


def _t16(db, owner: str, action: str, args: dict, lists: dict, tz, created_ids: list,
         template_gone: dict | None = None):
    """-> (text, changed, untrusted) like ``_run``'s other branches; ``template_gone`` gets delete_template's body."""
    from src.tasks import attachments, store, templates
    try:
        if action == "templates":
            rows = templates.load(db, owner)
            return ("\n".join(_template_line(t) for t in rows) if rows else "No templates yet."), False, False
        if action == "delete_template":
            gone = templates.delete(db, owner, args.get("name") or args.get("id"))
            db.commit()
            if template_gone is not None:
                template_gone.update(gone)
            return f"Deleted the {gone['kind']} template '{gone['name']}'.", True, False
        if action == "save_template":
            if args.get("id") or (args.get("title") and not args.get("list")):
                row = _resolve(db, owner, args)
                saved = templates.save_task(db, owner, row.id, args.get("name"))
            elif args.get("list"):
                lst = _list_or_error(db, owner, args["list"])
                saved = templates.save_list(db, owner, lst.id, args.get("name"))
            else:
                raise BadTaskArgs("save_template needs id (a task template) or list (a list template)")
            db.commit()
            return f"Saved {_template_line(templates.public(saved))[2:]}.", True, False
        if action == "use_template":
            tpl = templates.find(db, owner, args.get("name") or args.get("id"))
            if tpl is None:
                names = ", ".join(t["name"] for t in templates.load(db, owner))
                raise ValueError(f"no template '{args.get('name') or args.get('id') or ''}'; saved: {names or 'none'}")
            if tpl.kind == "list":
                lst, made = templates.apply_list(db, owner, tpl, name=args.get("new_name") or None)
                db.commit()
                created_ids.extend(r.id for r in made)
                return (f"Created list '{lst.name}' (list id: {lst.id}) from template '{tpl.name}' with "
                        f"{len(made)} task(s)."), True, False
            target = _list_or_error(db, owner, args["list"]).id if args.get("list") else None
            fields = _fields({k: args[k] for k in ("due", "start", "all_day") if k in args})
            _schedule(fields, args)
            made = templates.apply_task(db, owner, tpl, list_id=target, title=args.get("new_title") or None,
                                        extra={k: v for k, v in fields.items() if v is not None})
            db.commit()
            created_ids.extend(r.id for r in made)
            lists = store.lists_by_id(db, owner)
            extra = f" (+{len(made) - 1} subtask(s))" if len(made) > 1 else ""
            return f"Added from template '{tpl.name}': " + _line(store.item_dict(made[0], lists, viewer_tz=tz)) \
                + extra, True, False
        ids = [str(i) for i in (args.get("ids") or []) if str(i).strip()] if action == "duplicate" else []
        rows = [_resolve(db, owner, {"id": i}) for i in ids] if ids else [_resolve(db, owner, args)]
        if action == "duplicate":
            out = []
            for row in rows:
                made = templates.duplicate(db, owner, row.id)
                created_ids.extend(r.id for r in made)
                out.append(made[0])
            db.commit()
            lists = store.lists_by_id(db, owner)
            return "\n".join("Duplicated as " + _line(store.item_dict(r, lists, viewer_tz=tz)) for r in out), True, \
                _items_outside(rows, lists)
        row = rows[0]
        if action == "attach":
            link = attachments.add(db, owner, row.id, args.get("ref_kind"), args.get("ref"), args.get("ref_title"))
            db.commit()
            return f"Attached {link['kind']} {link['ref']} to '{row.title}' (attachment id: {link['id']}).", True, False
        gone = attachments.remove(db, owner, row.id, args.get("ref") or "")
        db.commit()
        return f"Removed {gone['kind']} {gone['ref']} from '{row.title}'.", True, False
    except (templates.TemplateError, attachments.AttachmentError) as exc:
        raise ValueError(str(exc)) from None


def _wiki_ids(args) -> "list[str] | None":
    """The call's ids when any is a wiki to-do (``oi:``), else None."""
    from src.constants import OPEN_ITEM_TASK_ID_PREFIX as P
    ids = [str(args.get("id") or "").strip()] + [str(i).strip() for i in (args.get("ids") or []) if i]
    ids = [i for i in ids if i]
    return ids if any(i.startswith(P) for i in ids) else None


async def _wiki_item_call(owner: str, action: str, args: dict, ids: list) -> dict:
    """A task action on wiki to-do lines: complete / reopen tick the page line, update with a date schedules it (a
    task in "From the wiki"), view shows it; the rest is the page's (one-line pointer)."""
    from src.constants import OPEN_ITEM_TASK_ID_PREFIX as P
    from src.tools.impl import open_items as oit
    from src.vault import open_items as oi, store as vs
    if not all(i.startswith(P) for i in ids):
        return invalid_args("wiki to-dos (oi: ids) and tasks can't share one call: send them separately.")
    handles = [i[len(P):] for i in ids]
    when = args.get("start") or args.get("due")
    act = {"complete": "tick", "reopen": "untick"}.get(action) or (
        "schedule" if action == "update" and when else "view" if action == "view" else None)
    if act is None:
        return invalid_args(f"{ids[0]} is a wiki to-do (a line on a wiki page), not a TickTick task: complete / reopen "
                            "it, update it with due to schedule it, or view it; change or remove its text on the page "
                            "(manage_open_items / write_wiki).")
    if act == "view":
        from src.vault import open_items_store as ois
        lines = []
        for h in handles:
            try:
                path, _a, _p, _items, item = ois.resolve(owner or None, h)
            except (oi.ItemError, vs.VaultError) as exc:
                return _error(f"{P}{h}: {exc}")
            lines.append(f"[wiki to-do, {item.get('status')}] {item.get('text') or ''} · page {path}"
                         + (f" · due {item['due']}" if item.get("due") else "") + f"  (id: {P}{h})")
        return _ok("\n".join(lines))
    texts, last = [], {}
    for h in handles:
        a = {"handle": h}
        if act == "schedule":
            a.update(when=str(when), **({"duration": args["duration"]} if args.get("duration") else {}))
        try:
            last = await oit.run_change(owner or None, act, a)
        except (oi.ItemError, vs.VaultError) as exc:
            return _error(f"{P}{h}: {exc}")
        texts.append(str(last.get("text") or ""))
    out = _ok("\n".join(texts))
    if len(handles) == 1:
        out.update({k: v for k, v in last.items() if k != "text"})
    return out


def _wiki_section(owner: str, action: str, args: dict, lst, tz) -> str:
    """Open wiki to-do lines a task read also shows (own block, oi: ids): dated reads by their date, the "From the
    wiki" list all of them, search by text. Lines with a task show as that task. Never raises."""
    from datetime import timedelta
    from src.constants import OPEN_ITEM_TASK_ID_PREFIX as P, TASK_LIST_WIKI
    try:
        from src.vault import open_items_store as ois
        today = datetime.now(tz).date()
        kw: dict = {"type": "task", "status": "open"}
        if action in ("today", "tomorrow", "overdue", "upcoming"):
            day = today + timedelta(days=1) if action == "tomorrow" else today
            if action == "overdue":
                kw.update(before=(today - timedelta(days=1)).isoformat(), dated=True)
            elif action == "upcoming":
                kw.update(after=today.isoformat(),
                          before=(today + timedelta(days=int(args.get("days") or 7))).isoformat(), dated=True)
            else:
                kw.update(after=day.isoformat(), before=day.isoformat(), dated=True)
        elif action == "list" and lst is not None and lst.name == TASK_LIST_WIKI:
            pass
        elif action == "search" and str(args.get("query") or "").strip():
            kw["text"] = str(args["query"]).strip()
        else:
            return ""
        rows = [r for r in ois.query(owner or None, **kw)["items"] if not r.get("task") and r.get("form") != "fm"]
    except Exception:
        return ""
    if not rows:
        return ""
    out = ["", "Wiki to-dos (lines on wiki pages, not TickTick tasks; complete / reopen / update due work "
               "with these ids):"]
    for r in rows:
        day = r.get("due") or r.get("scheduled")
        out.append(f"- {r['text']}" + (f" · {'due' if r.get('due') else 'scheduled'} {day}" if day else "")
                   + f" · page {r['path']}  (id: {P}{r['handle']})")
    return "\n".join(out)


def _sync_off(args) -> "bool | None":
    """``sync`` arg -> local_only (True = Outis-only), None when not given."""
    raw = str((args or {}).get("sync") or "").strip().lower()
    return None if not raw else raw in ("off", "false", "no", "local")


def undo_template_delete(owner, *, template: dict) -> None:
    """Undo of one delete_template (src/data/bulk_tidy._INTERNAL_UNDO); saved again since = left."""
    from core.database import SessionLocal
    from src.tasks import templates, write
    with write.owner_lock(owner):
        with SessionLocal() as db:
            if templates.find(db, owner, str((template or {}).get("id") or "")) is not None:
                raise ValueError("template exists again")
            templates.restore(db, owner, template)
            db.commit()


def undo_list_update(owner, *, list_id: str, name: str, color, closed: bool, set_name: str,
                     local_only: bool | None = None) -> None:
    """Undo of one update_list (src/data/bulk_tidy._INTERNAL_UNDO); renamed again since = left."""
    from core.database import SessionLocal, TaskList
    from src.tasks import external, write
    with write.owner_lock(owner):
        with SessionLocal() as db:
            row = write._owned(db, TaskList, owner, list_id)
            if row is None:
                raise ValueError("list not found")
            if row.name != set_name:
                raise ValueError("list changed again since")
            write.update_list(db, owner, list_id, name=name, closed=bool(closed), local_only=local_only)
            row.color = color or None
            db.commit()
    try:
        if external.synced(owner):
            external.changed(owner)
    except Exception:
        pass
