"""The one server time formatter.

Stored and sent times are UTC with an offset; user text and prompts use the
user's zone (``time.user_zone`` hook: request headers > stored zone; else server
zone) and a fixed 24 h English form:
``Monday 1 June 2026``, ``19:16``, ``16/11/2026``. Naive datetimes are UTC.
"""

from __future__ import annotations

from datetime import date, datetime, timezone, tzinfo
from typing import Optional, Union

from core import hooks
from core.database import utc_iso
from src import constants as C

DateLike = Union[date, datetime]


def user_zone() -> tzinfo:
    """User's zone for this request (feature hook), else the server zone."""
    for zone_of in hooks.callbacks("time.user_zone"):
        zone = zone_of()
        if zone is not None:
            return zone
    return datetime.now().astimezone().tzinfo or timezone.utc


def to_user(dt: datetime, *, zone: Optional[tzinfo] = None) -> datetime:
    """Aware datetime in the user's zone; naive input is UTC."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(zone or user_zone())


def user_now(now_utc: Optional[datetime] = None, *, zone: Optional[tzinfo] = None) -> datetime:
    """Now (or ``now_utc``) in the user's zone."""
    return to_user(now_utc or datetime.now(timezone.utc), zone=zone)


def user_today(now_utc: Optional[datetime] = None, *, zone: Optional[tzinfo] = None) -> date:
    """The user's calendar day."""
    return user_now(now_utc, zone=zone).date()


def _as_user_date(value: DateLike, zone: Optional[tzinfo]) -> date:
    if isinstance(value, datetime):
        return to_user(value, zone=zone).date()
    return value


def label_date(value: DateLike, *, zone: Optional[tzinfo] = None, weekday: bool = True) -> str:
    """``Monday 1 June 2026`` (``weekday=False``: ``1 June 2026``)."""
    d = _as_user_date(value, zone)
    text = f"{d.day} {C.DISPLAY_MONTHS[d.month - 1]} {d.year}"
    return f"{C.DISPLAY_WEEKDAYS[d.weekday()]} {text}" if weekday else text


def label_date_short(value: DateLike, *, zone: Optional[tzinfo] = None, year: bool = False) -> str:
    """``4 Sep`` (``year=True``: ``4 Sep 2026``)."""
    d = _as_user_date(value, zone)
    text = f"{d.day} {C.DISPLAY_MONTHS[d.month - 1][:3]}"
    return f"{text} {d.year}" if year else text


def label_date_num(value: DateLike, *, zone: Optional[tzinfo] = None) -> str:
    """``16/11/2026``."""
    return _as_user_date(value, zone).strftime(C.DISPLAY_DATE_NUM_FMT)


def label_time(value: datetime, *, zone: Optional[tzinfo] = None) -> str:
    """``19:16`` in the user's zone."""
    return to_user(value, zone=zone).strftime(C.DISPLAY_TIME_FMT)


def label_dt(value: datetime, *, zone: Optional[tzinfo] = None, weekday: bool = True) -> str:
    """``Monday 1 June 2026, 19:16`` in the user's zone."""
    local = to_user(value, zone=zone)
    return f"{label_date(local, zone=local.tzinfo, weekday=weekday)}, {label_time(local, zone=local.tzinfo)}"


def iso_utc(value: Optional[datetime], *, timespec: str = "auto") -> Optional[str]:
    """Wire/storage ISO in UTC with ``Z``; naive = UTC."""
    return utc_iso(value, z=True, timespec=timespec)


def parse_iso(value: object) -> Optional[datetime]:
    """Aware UTC datetime from ISO text (``Z`` / offset / date only) or a datetime; naive = UTC; None when
    empty or unreadable."""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime(value.year, value.month, value.day)
    else:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def now_iso(timespec: str = "seconds") -> str:
    """Current UTC time as ISO with ``Z`` (stored timestamps)."""
    return utc_iso(datetime.now(timezone.utc), z=True, timespec=timespec)


def file_stamp(value: Optional[datetime] = None) -> str:
    """UTC ``YYYYMMDD-HHMMSS`` for file names."""
    value = value or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime(C.DISPLAY_FILE_STAMP_FMT)
