"""One reader for a moment in time ("tomorrow 9am", ISO, "in 20m", "friday").

change_task, schedule_wakeup, time_calc and save_automation one-offs all read through here,
so the same text gives the same instant. Naive input is wall clock in ``zone`` (default: the user's).
Tool-only extras stay with their tool (wakeup bare minutes, time_calc epoch seconds).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Optional, Tuple

from src.constants import DISPLAY_WEEKDAYS, WHEN_EXAMPLES, WHEN_IN_UNITS


class WhenError(ValueError):
    """Unreadable moment; message names the shared examples."""


_DAYS = {name.lower(): i for i, name in enumerate(DISPLAY_WEEKDAYS)}
_DAYS.update({name.lower()[:3]: i for i, name in enumerate(DISPLAY_WEEKDAYS)})
_DAYS.update({"tues": 1, "weds": 2, "thur": 3, "thurs": 3})
_REL = {"today": 0, "tonight": 0, "tomorrow": 1, "tmrw": 1, "yesterday": -1}
_DAY_WORD = r"(?:today|tonight|tomorrow|tmrw|yesterday|(?:on\s+|next\s+|this\s+)?[a-z]{3,9})"


def _error(text: str) -> WhenError:
    return WhenError(f"can't read the time {text!r}; use ISO or words like {WHEN_EXAMPLES}")


def _zone(zone) -> tzinfo:
    if zone is None:
        from core.timefmt import user_zone
        return user_zone()
    if isinstance(zone, str):
        if zone.strip().upper() in ("", "UTC", "Z"):
            return timezone.utc
        from zoneinfo import ZoneInfo
        return ZoneInfo(zone.strip())
    return zone


def _clock(text: str) -> Optional[Tuple[int, int]]:
    """'9am', '9:30 p.m.', '21:30', '7.30', '9' -> (hour, minute); else None."""
    t = re.sub(r"\b([ap])\s*\.?\s*m\b\.?", r"\1m", text.strip().lower())
    m = re.fullmatch(r"(?:at\s+)?(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?", t)
    if not m:
        return None
    hour, minute, ampm = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ampm:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ampm == "pm" else 0)
    if hour > 23 or minute > 59:
        return None
    return hour, minute


def _at(day: date, clock: Optional[Tuple[int, int]], zone: tzinfo) -> datetime:
    """Wall time in zone; a DST-gap time moves forward like a clock does."""
    hour, minute = clock or (0, 0)
    aware = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
    return aware.astimezone(timezone.utc).astimezone(zone)


def _day_of(word: str, local_now: datetime) -> Optional[date]:
    """'today' / 'tomorrow' / 'friday' / 'next friday' / 'on fri' -> date (weekday: next one, today counts)."""
    word = word.strip()
    if word in _REL:
        return local_now.date() + timedelta(days=_REL[word])
    m = re.fullmatch(r"(on\s+|next\s+|this\s+)?([a-z]+)", word)
    if not m or m.group(2) not in _DAYS:
        return None
    ahead = (_DAYS[m.group(2)] - local_now.weekday()) % 7
    if ahead == 0 and (m.group(1) or "").strip() == "next":
        ahead = 7
    return local_now.date() + timedelta(days=ahead)


def read_moment(text, *, zone=None, now: Optional[datetime] = None) -> Tuple[datetime, bool]:
    """(aware datetime, timed). ``timed`` False = a day with no clock (midnight in ``zone``, or
    "in N days/weeks" from now).

    Aware ISO input keeps its own offset; everything else is in ``zone``. Raises WhenError.
    """
    raw = " ".join(str(text if text is not None else "").split())
    if not raw:
        raise _error(raw)
    try:
        tz = _zone(zone)
    except Exception:
        raise WhenError(f"unknown timezone {zone!r}; use an IANA name such as Europe/London") from None
    now_utc = now or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    local_now = now_utc.astimezone(tz)
    low = raw.lower().rstrip(".")

    if low == "now":
        return local_now, True
    try:
        iso = datetime.fromisoformat(raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw)
    except ValueError:
        iso = None
    if iso is not None:
        if iso.tzinfo is not None:
            return iso, True
        timed = bool(re.search(r"[T\s]\d", raw.strip(), re.I))
        return _at(iso.date(), (iso.hour, iso.minute) if timed else None, tz), timed
    m = re.fullmatch(r"(\d{4})-w(\d{2})(?:-(\d))?", low)
    if m:
        try:
            return _at(date.fromisocalendar(int(m.group(1)), int(m.group(2)), int(m.group(3) or 1)), None, tz), False
        except ValueError:
            raise _error(raw) from None
    m = re.fullmatch(r"(in\s+)?(\d+(?:\.\d+)?)\s*([a-z]+)", low)
    unit = WHEN_IN_UNITS.get(m.group(3)) if m else None
    if m and unit is None and m.group(1):
        raise _error(raw)
    if unit is not None:
        try:
            return local_now + timedelta(seconds=float(m.group(2)) * unit), unit < 86400
        except OverflowError:
            raise _error(raw) from None
    m = re.fullmatch(rf"({_DAY_WORD})(?:\s+(.+))?", low)
    if m:
        day = _day_of(m.group(1), local_now)
        clock = _clock(m.group(2)) if m.group(2) else None
        if day is not None and (clock is not None or not m.group(2)):
            return _at(day, clock, tz), clock is not None
    m = re.fullmatch(rf"(?:at\s+)?(.+?)\s+(?:on\s+)?({_DAY_WORD})", low)
    if m:
        clock, day = _clock(m.group(1)), _day_of(m.group(2), local_now)
        if clock is not None and day is not None:
            return _at(day, clock, tz), True
    clock = _clock(low)
    if clock is not None:
        return _at(local_now.date(), clock, tz), True
    try:
        from dateutil import parser as du
        parsed = du.parse(raw, default=datetime(local_now.year, local_now.month, local_now.day))
    except (ValueError, OverflowError, TypeError):
        raise _error(raw) from None
    timed = bool(parsed.hour or parsed.minute or re.search(r"\d:\d|\d\s*[ap]\.?m", low))
    if parsed.tzinfo is not None:
        return parsed, timed
    return _at(parsed.date(), (parsed.hour, parsed.minute) if timed else None, tz), timed


def parse_moment(text, *, zone=None, now: Optional[datetime] = None) -> datetime:
    """Aware datetime for ``text`` (see ``read_moment``). Raises WhenError."""
    return read_moment(text, zone=zone, now=now)[0]


def to_utc_naive(moment: datetime) -> datetime:
    """Aware -> naive UTC (storage form)."""
    return moment.astimezone(timezone.utc).replace(tzinfo=None)
