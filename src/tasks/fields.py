"""Task fields shared by every store reader / writer (no I/O).

Shape follows TickTick's model (priorities 0/1/3/5, RRULE repeats, no sub-daily).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

PRIORITIES = {0: "none", 1: "low", 3: "medium", 5: "high"}
PRIORITY_VALUES = {v: k for k, v in PRIORITIES.items()}
STATUS_OPEN, STATUS_DONE, STATUS_ABANDONED = 0, 2, -1
_HEX_COLOR = re.compile(r"^#(?:[0-9A-Fa-f]{3,4}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")
# Sub-daily repeats refused: TickTick lacks them.
_SUB_DAILY = {"SECONDLY", "MINUTELY", "HOURLY"}


def clean_color(value: Any) -> str | None:
    """Hex colour or None (reaches HTML style attrs)."""
    text = str(value or "").strip()
    return text if _HEX_COLOR.match(text) else None


def rule_for_dateutil(value: Any) -> str | None:
    """Dateutil-expandable rule part; None for TickTick-only (lunar) rule."""
    text = str(value or "").strip()
    if not text or text.upper().startswith("ERRULE:"):
        return None
    body = text[6:] if text.upper().startswith("RRULE:") else text
    return ";".join(part for part in body.split(";") if part and not part.upper().startswith("TT_"))


_NEVER_CACHE: dict[tuple, bool] = {}
_CALENDAR_CYCLE_YEARS = 400


def rule_never_occurs(body: str, dtstart: datetime) -> bool:
    """True if rule never occurs (e.g. 30 February). Cached."""
    from dateutil.rrule import rrulestr
    probe_body = ";".join(p for p in body.split(";") if p and p.split("=")[0].upper() not in ("UNTIL", "COUNT"))
    key = (probe_body.upper(), dtstart.month, dtstart.day, dtstart.hour, dtstart.minute, str(dtstart.tzinfo))
    if key in _NEVER_CACHE:
        return _NEVER_CACHE[key]
    years_back = 9999 - dtstart.year - _CALENDAR_CYCLE_YEARS - 2
    shift = max(0, years_back // _CALENDAR_CYCLE_YEARS) * _CALENDAR_CYCLE_YEARS
    try:
        start = dtstart.replace(year=dtstart.year + shift)
        verdict = rrulestr(probe_body, dtstart=start).after(start, inc=True) is None
    except Exception:
        verdict = False
    if len(_NEVER_CACHE) > 2048:
        _NEVER_CACHE.clear()
    _NEVER_CACHE[key] = verdict
    return verdict


def check_rrule(value: Any) -> str | None:
    """Normalize to 'RRULE:...'; None for empty.
    Raises ValueError: unreadable, sub-daily, or never occurs.
    """
    text = str(value or "").strip()
    if not text:
        return None
    if "\n" in text or "\r" in text or len(text) > 500:
        raise ValueError("repeat rule must be a single RRULE line")
    if text.upper().startswith("ERRULE:"):
        return text
    body = text[6:] if text.upper().startswith("RRULE:") else text
    freq = re.search(r"(?:^|;)FREQ=([A-Z]+)", body.upper())
    if not freq:
        raise ValueError("repeat rule needs FREQ=")
    if freq.group(1) in _SUB_DAILY:
        raise ValueError("repeats more often than daily are not supported")
    from dateutil.rrule import rrulestr
    plain = rule_for_dateutil(body)
    utc_until = bool(re.search(r"(?:^|;)UNTIL=[0-9T]+Z(?:;|$)", plain.upper()))
    dtstart = datetime(2026, 1, 1, 9, tzinfo=timezone.utc if utc_until else None)
    try:
        rrulestr(plain, dtstart=dtstart)
    except Exception as exc:
        raise ValueError(f"can't read the repeat rule: {exc}") from None
    if rule_never_occurs(plain, dtstart):
        raise ValueError("the repeat rule never occurs")
    return "RRULE:" + body


def pushes(row, lst) -> bool:
    """The task goes to TickTick: its own ``mirror`` switch when set, else its list's (an Outis-only list keeps it
    here). ``lst`` None = unknown list: follows the default (synced)."""
    mirror = getattr(row, "mirror", None)
    if mirror is not None:
        return bool(mirror)
    return not bool(getattr(lst, "local_only", False))


def mirrored(row, lst) -> bool:
    """An Outis-only list's task mirrored to TickTick (lives in ``mirror_list`` / the Inbox there)."""
    return bool(getattr(row, "mirror", None)) and bool(getattr(lst, "local_only", False))
