"""Human schedule text <-> Automation columns.

Weekly days 0 = Monday; cron dow 0 = Sunday.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from src.constants import AUTOMATION_DEFAULT_OUTPUT_TARGET

DAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAY_ALIASES = {name[:3]: i for i, name in enumerate(DAY_NAMES)}
_DAY_ALIASES.update({name: i for i, name in enumerate(DAY_NAMES)})
_DAY_ALIASES.update({"tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3})

EXAMPLES = ('"in 15m", "tomorrow 09:00", "once 2026-10-10 09:00", "daily 07:30", '
            '"every weekday 07:00", "every mon,fri 14:00", "monthly 1 09:00", '
            '"first monday of the month 09:00", "every 30m", "cron: 0 7 * * 1-5"')
_EXAMPLES_BY_KIND = {
    "delay": ('"in 15m"', '"in 2h"'),
    "interval": ('"every 15m"', '"every 2h"'),
    "once": ('"tomorrow 09:00"', '"once 2026-10-10 09:00"'),
    "daily": ('"daily 07:30"', '"every weekday 07:00"'),
    "weekly": ('"every mon,fri 14:00"', '"every monday 09:00"'),
    "monthly": ('"monthly 1 09:00"', '"first monday of the month 09:00"'),
    "cron": ('"cron: 0 7 * * 1-5"', '"cron: */15 * * * *"'),
}
_MAX_DELAY_DAYS = 366
_DEFAULT_CLOCK = "09:00"

_UNIT_MINUTES = {"m": 1, "min": 1, "mins": 1, "minute": 1, "minutes": 1,
                 "h": 60, "hr": 60, "hrs": 60, "hour": 60, "hours": 60,
                 "d": 1440, "day": 1440, "days": 1440}


def _error(msg: str, kind: str = "daily") -> ValueError:
    a, b = _EXAMPLES_BY_KIND.get(kind) or _EXAMPLES_BY_KIND["daily"]
    return ValueError(f"{msg}. Examples: {a}, {b}")


def _zone(tz: str | None):
    """(ZoneInfo or UTC, label). None/"" = fixed automation timezone, else the user's zone, else server."""
    from zoneinfo import ZoneInfo
    name = (tz or "").strip()
    if not name:
        from src.automations.scheduler import default_automation_timezone
        from src.settings.user_time import server_zone_name, user_zone_name
        name = default_automation_timezone() or user_zone_name() or server_zone_name() or ""
    if not name or name.upper() == "UTC":
        return timezone.utc, "UTC", None
    try:
        return ZoneInfo(name), name, name
    except Exception:
        raise ValueError(f"Unknown timezone {name!r}; use an IANA name such as Europe/London")


def validate_cron(expr) -> str:
    """The one cron check (REST, save_automation, schedule text): exactly 5 fields.

    Returns the trimmed expression; ValueError names the rule."""
    text = " ".join(str(expr or "").split())
    if len(text.split()) != 5:
        raise ValueError(f"Cron expression {text!r} must have 5 fields (minute hour day month weekday, 0=Sun)")
    try:
        from croniter import croniter
        croniter(text)
    except Exception:
        raise ValueError(f"Invalid cron expression {text!r} (5 fields: minute hour day month weekday, 0=Sun)") \
            from None
    return text


def same_zone(a: str | None, b: str | None) -> bool:
    """"", None and "UTC" all mean UTC."""
    def norm(v):
        v = str(v or "").strip()
        return "" if v.upper() == "UTC" else v
    return norm(a) == norm(b)


def _parse_clock(text: str, kind: str = "daily") -> str:
    """'7', '07:30', '7:30pm', '7am' -> 'HH:MM'; bare number = hour."""
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?", text.strip())
    if not m:
        raise _error(f"Cannot read the time {text!r} (use HH:MM)", kind)
    hour, minute, ampm = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(".", "")
    if ampm:
        if not 1 <= hour <= 12:
            raise _error(f"Invalid time {text!r}", kind)
        hour = hour % 12 + (12 if ampm == "pm" else 0)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise _error(f"Invalid time {text!r}", kind)
    return f"{hour:02d}:{minute:02d}"


_CLOCK_RX = r"\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?"
_ORDINALS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3,
             "fourth": 4, "4th": 4, "fifth": 5, "5th": 5, "last": "L"}
_ORDINAL_RX = r"(?:first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|last)"
_ORDINAL_WORDS = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", "L": "last"}


def _split_time(rest: str, kind: str = "weekly") -> tuple[str, str | None]:
    """'mon,fri at 14:00' -> ('mon,fri', '14:00'); no time -> (rest, None)."""
    m = re.fullmatch(rf"(.*?)\s*(?:\bat\s+)?({_CLOCK_RX})", rest.strip())
    if not m or not m.group(1).strip():
        return rest.strip(), None
    return m.group(1).strip(), _parse_clock(m.group(2), kind)


def _days(text: str) -> list[int]:
    text = text.lower().strip()
    if re.fullmatch(r"(?:week\s*days?|weekdays|working\s+days|work\s*days)", text):
        return [0, 1, 2, 3, 4]
    if re.fullmatch(r"(?:week\s*ends?|weekends)", text):
        return [5, 6]
    parts = [p for p in re.split(r"[,\s/&]+|\band\b", text) if p and p != "and"]
    if not parts:
        raise _error("Missing weekday", "weekly")
    out = []

    def day(p):
        p = p.rstrip("s") if p.rstrip("s") in _DAY_ALIASES else p
        if p not in _DAY_ALIASES:
            raise _error(f"Unknown weekday {p!r}", "weekly")
        return _DAY_ALIASES[p]

    for p in parts:
        if "-" in p:
            lo, _, hi = p.partition("-")
            a, b = day(lo), day(hi)
            out.extend(range(a, b + 1) if a <= b else [*range(a, 7), *range(0, b + 1)])
        else:
            out.append(day(p))
    return sorted(set(out))


def _fields(schedule, *, tz_label, scheduled_time=None, scheduled_day=None,
            cron_expression=None, scheduled_date=None, **extra) -> dict:
    out = {
        "schedule": schedule,
        "scheduled_time": scheduled_time,
        "scheduled_day": scheduled_day,
        "cron_expression": cron_expression,
        "scheduled_date": (scheduled_date.replace(tzinfo=None).isoformat() + "Z") if scheduled_date else None,
        "timezone": tz_label,
    }
    out.update(extra)
    return out


def _cron_for_days(days: list[int], clock: str) -> str:
    hour, minute = (int(x) for x in clock.split(":"))
    cron_days = ",".join(str((d + 1) % 7) for d in days)
    if days == [0, 1, 2, 3, 4]:
        cron_days = "1-5"
    return f"{minute} {hour} * * {cron_days}"


def _default_clock(clock, extra: dict) -> str:
    if clock:
        return clock
    extra["note"] = f"No time given; using {_DEFAULT_CLOCK}."
    return _DEFAULT_CLOCK


_LEAD_WORDS = re.compile(r"^(?:please\s+)?(?:remind\s+me(?:\s+to)?|run(?:\s+it|\s+this)?|do\s+it|repeat|schedule(?:\s+it)?)\s+")


def _normalize(low: str) -> str:
    """Drop leading filler; "7am weekdays" -> "weekdays 7am"."""
    low = _LEAD_WORDS.sub("", low).strip()
    m = re.fullmatch(rf"(?:at\s+)?({_CLOCK_RX})\s+(?:on\s+|every\s+)?(?=[a-z])(.+)", low)
    if m and not re.match(r"(?:m|min|mins|minutes?|h|hrs?|hours?|d|days?)\b", m.group(2)):
        rest = m.group(2).strip()
        if rest in ("daily", "every day", "each day", "today", "tomorrow") or not rest.startswith(("in ", "once ")):
            prefix = "every " if re.fullmatch(r"[a-z,\s/&-]+", rest) and not rest.startswith(
                ("every", "daily", "weekly", "monthly", "on ", "today", "tomorrow", "weekday", "weekend")) else ""
            return f"{prefix}{rest} {m.group(1)}"
    return low


def parse_schedule(text: str, tz: str | None = None, now: datetime | None = None) -> dict:
    """Schedule phrase -> Automation column values. ValueError with examples."""
    raw = " ".join(str(text or "").strip().split())
    if not raw:
        raise _error("Empty schedule")
    zone, label, _ = _zone(tz)
    now_utc = now or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    now_local = now_utc.astimezone(zone)
    low = raw.lower()

    m = re.fullmatch(r"cron:?\s+(.+)", low)
    if m:
        try:
            expr = validate_cron(m.group(1))
        except ValueError as exc:
            raise _error(str(exc), "cron") from None
        return _fields("cron", tz_label=label, cron_expression=expr)

    low = _normalize(low)

    once = _one_off(low, raw, zone, label, now_utc)
    if once is not None:
        return once

    m = re.fullmatch(r"every\s+(\d+)\s*([a-z]+)", low)
    if m and _UNIT_MINUTES.get(m.group(2)):
        minutes = int(m.group(1)) * _UNIT_MINUTES[m.group(2)]
        if minutes <= 0:
            raise _error("Interval must be positive", "interval")
        if minutes < 60 and 60 % minutes == 0:
            expr = "* * * * *" if minutes == 1 else f"*/{minutes} * * * *"
        elif minutes % 60 == 0 and minutes < 1440 and 24 % (minutes // 60) == 0:
            hours = minutes // 60
            expr = "0 * * * *" if hours == 1 else f"0 */{hours} * * *"
        elif minutes == 1440:
            raise _error("For once a day give a time, e.g. \"daily 07:30\"", "daily")
        elif minutes < 60:
            near = max(d for d in (1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30) if d <= minutes)
            raise ValueError(
                f"Interval {raw!r} does not divide an hour, so the runs could not stay evenly spaced "
                f"(the clock restarts at :00). Use \"every {near}m\", or a cron with the exact minutes, e.g. "
                f"\"cron: {','.join(str(x) for x in range(0, 60, minutes))} * * * *\". Examples: "
                + ", ".join(_EXAMPLES_BY_KIND["interval"]))
        else:
            raise _error(f"Interval {raw!r} must divide an hour (e.g. 5m, 15m, 30m) or a day "
                         "(e.g. 2h, 6h)", "interval")
        return _fields("cron", tz_label=label, cron_expression=expr)

    m = re.fullmatch(r"(?:daily|every\s*day|each\s+day)(?:\s+(?:at\s+)?(.+))?", low)
    if m:
        extra = {}
        clock = _default_clock(_parse_clock(m.group(1), "daily") if m.group(1) else None, extra)
        return _fields("daily", tz_label=label, scheduled_time=clock, **extra)

    m = re.fullmatch(r"(?:monthly|every\s+month)(?:\s+on)?(?:\s+the)?(?:\s+day)?\s+(\d{1,2})(?:st|nd|rd|th)?"
                     r"(?:\s+(?:at\s+)?(.+))?", low)
    if m:
        dom = int(m.group(1))
        if not 1 <= dom <= 31:
            raise _error("Day of month must be 1..31", "monthly")
        extra = {}
        clock = _default_clock(_parse_clock(m.group(2), "monthly") if m.group(2) else None, extra)
        return _fields("monthly", tz_label=label, scheduled_time=clock, scheduled_day=dom, day_of_month=dom, **extra)

    m = re.fullmatch(rf"(?:every\s+|each\s+|on\s+)?(?:the\s+)?({_ORDINAL_RX}(?:\s*(?:,|and|&)\s*{_ORDINAL_RX})*)"
                     rf"\s+([a-z]+)\s+(?:of\s+|in\s+)?(?:the\s+|each\s+|every\s+)?month(?:\s+(?:at\s+)?(.+))?",
                     low)
    if m:
        ordinals = [o for o in re.split(r"\s*(?:,|and|&)\s*", m.group(1)) if o]
        day_word = m.group(2).rstrip("s") if m.group(2).rstrip("s") in _DAY_ALIASES else m.group(2)
        if day_word not in _DAY_ALIASES:
            raise _error(f"Unknown weekday {m.group(2)!r}", "monthly")
        day = _DAY_ALIASES[day_word]
        extra = {}
        clock = _default_clock(_parse_clock(m.group(3), "monthly") if m.group(3) else None, extra)
        hour, minute = (int(x) for x in clock.split(":"))
        cron_day = (day + 1) % 7
        parts = []
        for o in ordinals:
            part = f"L{cron_day}" if _ORDINALS[o] == "L" else f"{cron_day}#{_ORDINALS[o]}"
            if part not in parts:
                parts.append(part)
        return _fields("cron", tz_label=label, scheduled_time=clock,
                       cron_expression=f"{minute} {hour} * * {','.join(parts)}", **extra)

    m = re.fullmatch(r"(?:every\s+)?(?:other|second|alternate)\s+(?:week\s+(?:on\s+)?)?([a-z]+)(?:\s+.*)?", low)
    if m and (m.group(1) in _DAY_ALIASES or m.group(1).rstrip("s") in _DAY_ALIASES):
        # Cron can't count weeks
        name = DAY_NAMES[_DAY_ALIASES.get(m.group(1), _DAY_ALIASES.get(m.group(1).rstrip("s"), 0))]
        raise ValueError(
            f"Every other week is not supported (a schedule cannot count weeks). Use "
            f"\"first and third {name} of the month 09:00\" (close to every two weeks), or "
            f"\"every {name} 09:00\" and let the automation skip alternate weeks.")

    m = re.fullmatch(r"on\s+(.+)", low)
    if m and not re.match(r"(?:week\s*days?|weekdays|week\s*ends?|weekends)\b", m.group(1)):
        day_text, _clock = _split_time(m.group(1), "weekly")
        if len(_days(day_text)) == 1:
            return _once_at(low, raw, zone, label, now_utc)
        low = "every " + m.group(1)

    m = re.fullmatch(r"(?:every|each|weekly(?:\s+on)?|on)\s+(.+)|((?:week\s*days?|weekdays|week\s*ends?|weekends)"
                     r"(?:\s+.+)?)", low)
    if m:
        day_text, clock = _split_time(m.group(1) or m.group(2), "weekly")
        days = _days(day_text)
        extra = {}
        clock = _default_clock(clock, extra)
        if len(days) == 1:
            return _fields("weekly", tz_label=label, scheduled_time=clock, scheduled_day=days[0],
                           weekdays=[DAY_NAMES[days[0]]], **extra)
        if len(days) == 7:
            return _fields("daily", tz_label=label, scheduled_time=clock, **extra)
        return _fields("cron", tz_label=label, scheduled_time=clock,
                       cron_expression=_cron_for_days(days, clock), weekdays=[DAY_NAMES[d] for d in days], **extra)

    first = re.split(r"[\s,/&-]+", low)[0]
    if first in _DAY_ALIASES or first.rstrip("s") in _DAY_ALIASES:
        return parse_schedule("every " + low, tz, now)
    raise _error(f"Cannot understand the schedule {raw!r}")


def _once(day, clock, zone, label, now_utc) -> dict:
    hour, minute = (int(x) for x in clock.split(":"))
    local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
    when = local.astimezone(timezone.utc)
    if when <= now_utc:
        raise _error(f"{local.strftime('%Y-%m-%d %H:%M')} ({label}) is in the past", "once")
    return _fields("once", tz_label=label, scheduled_time=clock, scheduled_date=when)


_ONE_OFF_RX = re.compile(r"(?:once\s+|on\s+)*(?:\d{4}-\d{2}-\d{2}(?![\d-])|in\s+\d|(?:today|tomorrow|tmrw)\b|next\s+[a-z])")


def _one_off(low: str, raw: str, zone, label, now_utc) -> dict | None:
    """one-off phrases or None."""
    if not _ONE_OFF_RX.match(low):
        return None
    return _once_at(low, raw, zone, label, now_utc)


def _once_at(low: str, raw: str, zone, label, now_utc) -> dict:
    from src.settings.when import WhenError, read_moment
    text = re.sub(r"^(?:once\s+|on\s+)+", "", low)
    from src.constants import WHEN_IN_UNITS
    m = re.fullmatch(r"in\s+(\d+(?:\.\d+)?)\s*([a-z]+)", text)
    if m and WHEN_IN_UNITS.get(m.group(2)) and float(m.group(1)) * WHEN_IN_UNITS[m.group(2)] > _MAX_DELAY_DAYS * 86400:
        raise _error(f"Delay {raw!r} is too long (at most {_MAX_DELAY_DAYS} days)", "delay")
    try:
        moment, timed = read_moment(text, zone=zone, now=now_utc)
    except WhenError:
        raise _error(f"Cannot read the time {raw!r}", "once") from None
    if text.startswith("in "):
        if moment - now_utc > timedelta(days=_MAX_DELAY_DAYS):
            raise _error(f"Delay {raw!r} is too long (at most {_MAX_DELAY_DAYS} days)", "delay")
        if moment <= now_utc:
            raise _error(f"Cannot read the delay {raw!r}", "delay")
        when = moment.astimezone(timezone.utc).replace(second=0, microsecond=0)
        return _fields("once", tz_label=label, scheduled_date=when)
    extra: dict = {}
    local = moment.astimezone(zone)
    clock = _default_clock(f"{local.hour:02d}:{local.minute:02d}" if timed else None, extra)
    return {**_once(local.date(), clock, zone, label, now_utc), **extra}


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _as_utc(value) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _describe_cron(expr: str) -> str:
    parts = expr.split()
    if len(parts) != 5:
        return f"Cron {expr}"
    minute, hour, dom, month, dow = parts
    if dom == month == "*" and minute.isdigit() and hour.isdigit():
        clock = f"{int(hour):02d}:{int(minute):02d}"
        if dow == "*":
            return f"Every day at {clock}"
        if dow == "1-5":
            return f"Every weekday at {clock}"
        if re.fullmatch(r"\d(,\d)*", dow) and all(0 <= int(d) <= 7 for d in dow.split(",")):
            names = [DAY_NAMES[(int(d) - 1) % 7][:3].capitalize() for d in dow.split(",")]
            return f"Every {', '.join(names)} at {clock}"
        nth = [re.fullmatch(r"([0-7])#([1-5])|L([0-7])", p) for p in dow.split(",")]
        if nth and all(nth):
            days = {(mm.group(1) or mm.group(3)) for mm in nth}
            if len(days) == 1:
                name = DAY_NAMES[(int(days.pop()) - 1) % 7].capitalize()
                words = [_ORDINAL_WORDS[int(mm.group(2))] if mm.group(2) else "last" for mm in nth]
                which = words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
                return f"The {which} {name} of the month at {clock}"
    if parts[1:] == ["*", "*", "*", "*"]:
        if minute == "*":
            return "Every minute"
        step = minute[2:] if minute.startswith("*/") else ""
        if step.isdigit() and int(step) > 0:
            if 60 % int(step) == 0:
                return f"Every {int(step)} minutes"
            return f"Every hour at :00 and every {int(step)} minutes after (last at :{(59 // int(step)) * int(step):02d})"
    if minute.isdigit() and dom == month == dow == "*":
        at = "" if minute == "0" else f" at :{int(minute):02d}"
        if hour == "*":
            return f"Every hour{at}"
        step = hour[2:] if hour.startswith("*/") else ""
        if step.isdigit() and int(step) > 0:
            if 24 % int(step) == 0:
                return f"Every {int(step)} hours{at}"
            return f"Every {int(step)} hours{at} from 00:00 (restarts each day)"
    return f"Cron {expr}"


def describe_schedule(automation_or_fields, tz: str | None = None) -> str:
    """Human sentence: "Every weekday at 07:00 (Europe/London)"."""
    trigger = _get(automation_or_fields, "trigger_type") or "schedule"
    if trigger == "event":
        from src.constants import AUTOMATION_EVENT_NOUNS
        event = _get(automation_or_fields, "trigger_event") or ""
        count = _get(automation_or_fields, "trigger_count") or 1
        one, many = AUTOMATION_EVENT_NOUNS.get(event, (f"'{event or 'app'}' event", f"'{event or 'app'}' events"))
        return f"On each {one}" if count == 1 else f"After every {count} {many}"
    if trigger == "webhook":
        return "When its webhook is called"
    try:
        zone, label, _ = _zone(tz)
    except ValueError:
        zone, label = timezone.utc, "UTC"
    schedule = _get(automation_or_fields, "schedule")
    clock = _get(automation_or_fields, "scheduled_time") or ""
    day = _get(automation_or_fields, "scheduled_day")
    if schedule == "daily":
        text = f"Every day at {clock}"
    elif schedule == "weekly":
        idx = int(day) if day is not None else 0
        text = f"Every {DAY_NAMES[idx % 7].capitalize()} at {clock}"
    elif schedule == "monthly":
        text = f"Monthly on day {int(day) if day is not None else 1} at {clock}"
    elif schedule == "once":
        when = _as_utc(_get(automation_or_fields, "scheduled_date"))
        if not when:
            return "Once (no date set)"
        text = f"Once on {when.astimezone(zone).strftime('%a %Y-%m-%d %H:%M')}"
    elif schedule == "cron":
        expr = _get(automation_or_fields, "cron_expression") or ""
        text = _describe_cron(expr) if expr else "Cron (no expression)"
    else:
        return "Not scheduled"
    return f"{text} ({label})"


def next_runs(fields, tz: str | None = None, n: int = 3, after: datetime | None = None) -> list[datetime]:
    """Next ``n`` run times, aware UTC."""
    from src.automations.scheduler import compute_next_run
    schedule = _get(fields, "schedule")
    if not schedule or (_get(fields, "trigger_type") or "schedule") != "schedule":
        return []
    try:
        _, label, tz_name = _zone(tz)
    except ValueError:
        tz_name = None
    tz_arg = tz_name or "UTC"
    start = after or datetime.now(timezone.utc)
    if start.tzinfo is not None:
        start = start.astimezone(timezone.utc).replace(tzinfo=None)
    if schedule == "once":
        when = _as_utc(_get(fields, "scheduled_date"))
        return [when] if when and when.replace(tzinfo=None) > start else []
    out: list[datetime] = []
    cursor = start
    seen_local = set()
    try:
        zone = _zone(tz)[0]
    except ValueError:
        zone = timezone.utc
    for _ in range(max(0, int(n)) * 3):
        if len(out) >= max(0, int(n)):
            break
        nxt = compute_next_run(schedule, _get(fields, "scheduled_time"), _get(fields, "scheduled_day"),
                               None, after=cursor, cron_expression=_get(fields, "cron_expression"),
                               tz_name=tz_arg)
        if nxt is None or (out and nxt.replace(tzinfo=timezone.utc) <= out[-1]):
            break
        cursor = nxt
        local = nxt.replace(tzinfo=timezone.utc).astimezone(zone).strftime("%Y-%m-%d %H:%M")
        if local in seen_local:
            continue
        seen_local.add(local)
        out.append(nxt.replace(tzinfo=timezone.utc))
    return out


_EMAIL_TARGET = re.compile(r"email:(?:self|[^@\s|]+@[^@\s|]+\.[^@\s|]+)(?:\|account=[\w.-]+)?")
_DELIVERY_VERBS = ("send", "notify", "post", "publish", "draft", "dispatch", "deliver")
_NON_DELIVERY = ("search", "list", "get", "find", "read", "fetch", "view",
                 "tag", "label", "move", "archive", "delete", "mark", "schedule")


def _email_send_status(owner=None) -> tuple[bool, str]:
    """(available, reason) for "Email me" (needs SMTP)."""
    try:
        from src.mail.routes import _resolve_send_config
        _resolve_send_config(owner=owner or "")
        return True, ""
    except ValueError:
        return False, "Add an email account that can send (SMTP) first"
    except Exception:
        return False, "Email sending is not available"


def delivery_choices(owner=None, *, check_email: bool = True) -> list[dict]:
    """built-in delivery choices with availability."""
    out = [
        {"value": "inbox", "label": "Results",
         "description": "Keep the result in Results (Running > Activity), unread until you open it", "available": True,
         "reason": "", "setup": ""},
        {"value": "session", "label": "Automation chat",
         "description": "Save the result in the automation's own chat (you can reply there)", "available": True,
         "reason": "", "setup": ""},
        {"value": "notification", "label": "Notify me",
         "description": "Send the result on your notification channels (Settings > Notifications; "
                        "also in Results)",
         "available": True, "reason": "", "setup": ""},
    ]
    out.append({"value": "app", "label": "Outis app",
                "description": "Send the result to the Outis app (also in Results)",
                "available": True, "reason": "", "setup": ""})
    email = {"value": "email", "label": "Email me", "available": True, "reason": "", "setup": "",
             "description": "Email the result to your own address"}
    if check_email:
        ok, why = _email_send_status(owner)
        if not ok:
            email.update(available=False, reason=why, setup="email")
    out.append(email)
    out.append({"value": "doc", "label": "Document or wiki page", "available": True, "reason": "", "setup": "",
                "description": "Save each answer to a Library document or a wiki page: a dated section "
                               "appended to one, today's daily note, or a new one per run (also in "
                               "Results)"})
    return out


def available_output_targets(owner=None, *, check_email: bool = False) -> list[dict]:
    """Available targets: built-ins + MCP delivery-verb tools."""
    targets = [{k: c[k] for k in ("value", "label", "description", "available")}
               for c in delivery_choices(owner, check_email=check_email) if c["available"]]
    try:
        from src.tools.utils import get_mcp_manager
        mcp = get_mcp_manager()
        for tool in (mcp.get_all_tools() if mcp else []):
            tokens = set(re.split(r"[^a-z0-9]+", tool.get("name", "").lower()))
            if tokens & set(_NON_DELIVERY) or not tokens & set(_DELIVERY_VERBS):
                continue
            targets.append({"value": tool["qualified_name"],
                            "label": f"{tool['server_name']} → {tool['name']}",
                            "description": tool.get("description", ""), "available": True})
    except Exception:
        pass
    return targets


def chat_session_name(session_id, owner=None) -> str | None:
    """Chat name if exists (and owner's), else None."""
    sid = str(session_id or "").strip()
    if not sid or len(sid) > 100:
        return None
    try:
        from core.database import SessionLocal, Session as DbSession
        with SessionLocal() as db:
            row = db.query(DbSession).filter(DbSession.id == sid).first()
            if row is None or (owner is not None and (row.owner or None) != owner):
                return None
            return str(row.name or "chat")
    except Exception:
        return None


def validate_output_target(value, owner=None) -> str:
    """Canonical target, or ValueError; shared channels admin-only."""
    if value is not None and not isinstance(value, str):
        raise ValueError("deliver must be text such as \"session\", \"email\" or \"app\"")
    target = str(value or "").strip()
    if len(target) > 300:
        raise ValueError("deliver is too long (at most 300 characters)")
    if not target:
        return AUTOMATION_DEFAULT_OUTPUT_TARGET
    head, sep, rest = target.partition(":")
    if head.lower() in ("session", "inbox", "notification", "email", "none", "app"):
        target = head.lower() + sep + (rest.lower() if rest.lower() == "self" else rest)
    elif head.lower() == "chat" and sep:
        sid = rest.strip()
        if not chat_session_name(sid, owner):
            raise ValueError(f"Unknown chat {sid!r} for deliver=chat:<id>. From a chat, use "
                             "deliver=\"this_chat\" to deliver to that chat.")
        return "chat:" + sid
    elif head.lower() == "doc":
        from src.automations.doc_delivery import validate_doc_target
        return validate_doc_target(target, owner)
    elif head.lower() == "note" and sep:
        from src.automations.note_delivery import normalize_note_target
        return normalize_note_target(target)
    elif target[:5].lower() == "mcp__":
        target = "mcp__" + target[5:]
    if target in ("email:self",) or _EMAIL_TARGET.fullmatch(target) or target == "none":
        return target
    valid = [t["value"] for t in available_output_targets()]
    if target in valid:
        return target
    hint = ""
    if "@" in target:
        hint = f" For an address use \"email:{target.removeprefix('email:')}\"."
    raise ValueError(f"Unknown deliver target {target!r}.{hint} Valid: "
                     + ", ".join([v for v in valid if v != "doc"]
                                 + ["email:<address>", "doc:<title or id>", "doc:new",
                                    "note:daily", "note:<page>", "note:new:<folder>"]))


def describe_output_target(target, automation_name: str = "") -> str:
    """Human phrase for where a run's final answer goes."""
    target = str(target or AUTOMATION_DEFAULT_OUTPUT_TARGET).strip() or AUTOMATION_DEFAULT_OUTPUT_TARGET
    if target == "session":
        return f"the chat session \"[Automation] {automation_name}\"" if automation_name else "the automation's chat session"
    session = "Results (Running > Activity)"
    if target == "inbox":
        return "Results (Running > Activity; the user opens it there)"
    if target == "notification":
        return f"a notification on the channels of Settings > Notifications (also kept in {session})"
    if target == "app":
        return f"a message in the Outis app (also kept in {session})"
    if target in ("email", "email:self"):
        return "an email to the user's own address (configured SMTP account)"
    if target.startswith("email:"):
        return f"an email to {target.split(':', 1)[1].split('|', 1)[0]}"
    if target.startswith("chat:"):
        name = chat_session_name(target.split(":", 1)[1]) or "(chat not found)"
        return f"the chat \"{name}\" (also kept in {session})"
    if target.startswith("mcp__"):
        return f"the MCP tool {target}"
    if target[:4].lower() == "doc:" or target[:5].lower() == "note:":
        from src.automations.doc_delivery import describe_doc_target
        return f"{describe_doc_target(target)} (also kept in {session})"
    if target == "none":
        return "nowhere (kept only in the run history)"
    return target
