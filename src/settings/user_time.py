"""Per-request user-local time. Chat routes set it from browser headers."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import threading
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Dict, Iterator, Optional

from fastapi import Request


_USER_TZ_OFFSET_MIN: ContextVar[Optional[int]] = ContextVar("user_tz_offset_min", default=None)
_USER_TZ_NAME: ContextVar[Optional[str]] = ContextVar("user_tz_name", default=None)
_ZONE_OWNER: ContextVar[Optional[str]] = ContextVar("user_zone_owner", default=None)


def set_user_tz_offset(offset_min) -> None:
    """Set user's UTC offset (minutes east)."""
    if offset_min in (None, ""):
        _USER_TZ_OFFSET_MIN.set(None)
        return
    try:
        value = int(offset_min)
    except (TypeError, ValueError):
        return
    if -14 * 60 <= value <= 14 * 60:
        _USER_TZ_OFFSET_MIN.set(value)


def get_user_tz_offset() -> Optional[int]:
    """User's minutes east of UTC, if known."""
    return _USER_TZ_OFFSET_MIN.get()


def set_user_tz_name(name) -> None:
    """Set safe IANA timezone label for request."""
    if not name:
        _USER_TZ_NAME.set(None)
        return
    first_token = str(name).strip().split()[0] if str(name).strip() else ""
    cleaned = re.sub(r"[^A-Za-z0-9_+\-./]", "", first_token)[:80]
    _USER_TZ_NAME.set(cleaned or None)


def set_user_timezone(iana_name: str | None, offset_min: int | str | None = None) -> None:
    """Set both timezone fields for request."""
    set_user_tz_name(iana_name)
    set_user_tz_offset(offset_min)


def get_user_tz_name() -> Optional[str]:
    """User's browser timezone name, if given."""
    return _USER_TZ_NAME.get()


def clear_user_time_context() -> None:
    """Clear time context."""
    _USER_TZ_OFFSET_MIN.set(None)
    _USER_TZ_NAME.set(None)


async def browser_timezone(request: Request) -> None:
    """Route dependency: request-scoped viewer tz from X-Tz-Name / X-Tz-Offset. Not persisted."""
    clear_user_time_context()
    offset = request.headers.get("x-tz-offset")
    name = request.headers.get("x-tz-name")
    if offset is not None:
        set_user_tz_offset(offset)
    if name:
        set_user_tz_name(name)


def format_utc_offset(offset_min: Optional[int]) -> str:
    """Minutes east of UTC as +HH:MM / -HH:MM."""
    if offset_min is None:
        offset_min = 0
    sign = "+" if offset_min >= 0 else "-"
    total = abs(int(offset_min))
    hours, minutes = divmod(total, 60)
    return f"{sign}{hours:02d}:{minutes:02d}"


def _zoneinfo_from_name():
    """ZoneInfo for request's IANA name, or None if missing / invalid."""
    name = get_user_tz_name()
    if not name:
        return None
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        return None


def user_timezone() -> tzinfo:
    """Best known user timezone: request IANA name > request offset > stored zone > server zone."""
    zone = _zoneinfo_from_name()
    if zone is not None:
        return zone
    offset = get_user_tz_offset()
    if offset is not None:
        return timezone(timedelta(minutes=offset))
    stored = _zoneinfo(stored_user_zone(_ZONE_OWNER.get()))
    if stored is not None:
        return stored
    return datetime.now().astimezone().tzinfo or timezone.utc


def user_zone_name() -> Optional[str]:
    """IANA name of the user's zone (request, else stored), or None when only an offset is known."""
    if _zoneinfo_from_name() is not None:
        return get_user_tz_name()
    if get_user_tz_offset() is not None:
        return None
    return stored_user_zone(_ZONE_OWNER.get())


_ZONES_LOCK = threading.Lock()
_ZONES_CACHE: Dict[str, Dict[str, str]] = {}


def _zoneinfo(name: Optional[str]):
    if not name:
        return None
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        return None


def _clean_zone(name) -> Optional[str]:
    token = str(name or "").strip().split()
    cleaned = re.sub(r"[^A-Za-z0-9_+\-./]", "", token[0])[:80] if token else ""
    return cleaned if _zoneinfo(cleaned) is not None else None


def _zones_path() -> str:
    from src import constants as C
    return C.USER_ZONES_FILE


def _zones() -> Dict[str, str]:
    path = _zones_path()
    cached = _ZONES_CACHE.get(path)
    if cached is not None:
        return cached
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        raw = {}
    zones = {str(k): v for k, v in (raw.items() if isinstance(raw, dict) else ()) if _clean_zone(v) == v}
    _ZONES_CACHE[path] = zones
    return zones


def stored_user_zone(owner: Optional[str] = None) -> Optional[str]:
    """Owner's last-seen zone; without that owner, the one zone every stored user shares (else None)."""
    zones = _zones()
    if owner is not None and str(owner) in zones:
        return zones[str(owner)]
    values = set(zones.values())
    return next(iter(values)) if len(values) == 1 else None


def remember_user_zone(owner: Optional[str], name) -> bool:
    """Store ``owner``'s zone when it changed (owner "" = single-user, auth off). True when written."""
    zone = _clean_zone(name)
    key = str(owner or "")
    if zone is None or _zones().get(key) == zone:
        return False
    from core.atomic_io import atomic_write_json
    with _ZONES_LOCK:
        path = _zones_path()
        zones = dict(_zones())
        zones[key] = zone
        try:
            atomic_write_json(path, zones, indent=2)
        except OSError:
            return False
        _ZONES_CACHE[path] = zones
    from core import hooks
    hooks.run("time.zone_changed", key, zone)
    return True


def server_zone_name() -> Optional[str]:
    """server's IANA zone (``TZ``, else /etc/localtime), or None (UTC)."""
    import os
    name = _clean_zone((os.environ.get("TZ") or "").lstrip(":"))
    if name:
        return name
    try:
        target = os.path.realpath("/etc/localtime")
    except OSError:
        return None
    marker = "zoneinfo/"
    return _clean_zone(target.split(marker, 1)[1]) if marker in target else None


@contextlib.contextmanager
def owner_zone_scope(owner: Optional[str] = None, name: Optional[str] = None) -> Iterator[Optional[str]]:
    """Background work: the run's zone (``name``, else ``owner``'s stored zone). No-op inside a request zone."""
    if get_user_tz_name() or get_user_tz_offset() is not None:
        yield get_user_tz_name()
        return
    zone = _clean_zone(name) or stored_user_zone(owner)
    owner_token = _ZONE_OWNER.set(str(owner) if owner is not None else None)
    name_token = _USER_TZ_NAME.set(zone)
    try:
        yield zone
    finally:
        for var, token in ((_USER_TZ_NAME, name_token), (_ZONE_OWNER, owner_token)):
            try:
                var.reset(token)
            except ValueError:
                var.set(None)


class UserTimeMiddleware:
    """Every request's X-Tz-Name / X-Tz-Offset -> request zone; the zone is stored per user."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        name = offset = None
        for key, value in scope.get("headers") or ():
            if key == b"x-tz-name":
                name = value.decode("latin-1")
            elif key == b"x-tz-offset":
                offset = value.decode("latin-1")
        tokens = (_USER_TZ_NAME.set(None), _USER_TZ_OFFSET_MIN.set(None), _ZONE_OWNER.set(None))
        if offset is not None:
            set_user_tz_offset(offset)
        if name:
            set_user_tz_name(name)
        try:
            await self.app(scope, receive, send)
        finally:
            for var, token in zip((_USER_TZ_NAME, _USER_TZ_OFFSET_MIN, _ZONE_OWNER), tokens):
                try:
                    var.reset(token)
                except ValueError:
                    pass
            if name:
                await _remember_from_scope(scope, name)


async def _remember_from_scope(scope, name: str) -> None:
    from core.owner_identity import INTERNAL_TOOL_USER, auth_disabled
    state = scope.get("state") or {}
    user = state.get("current_user")
    if state.get("api_token") or user == INTERNAL_TOOL_USER:
        return
    if not user and not auth_disabled():
        return
    zone = _clean_zone(name)
    if zone is None or _zones().get(str(user or "")) == zone:
        return
    try:
        await asyncio.to_thread(remember_user_zone, user, zone)
    except Exception:
        pass


def now_user_local(now_utc: Optional[datetime] = None) -> datetime:
    """Now in user's timezone."""
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    elif now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    return now_utc.astimezone(user_timezone())


def _date_label(dt: datetime) -> str:
    from core.timefmt import label_date
    return label_date(dt.date())


def _clock_label(dt: datetime) -> str:
    from core.timefmt import label_time
    return label_time(dt, zone=dt.tzinfo)


def timezone_label(dt: Optional[datetime] = None) -> str:
    """Display label, e.g. UTC+10:00."""
    if dt is None:
        dt = now_user_local()
    offset = int((dt.utcoffset() or timedelta()).total_seconds() // 60)
    offset_label = f"UTC{format_utc_offset(offset)}"
    name = user_zone_name()
    return f"{name}, {offset_label}" if name else offset_label


_RELATIVE_DATE_RULE = (
    "Resolve 'today', 'tonight', 'this week' and other relative dates against this; "
    "Do not ask for an exact date because the user gave a relative one.\n")


def current_datetime_prompt(now_utc: Optional[datetime] = None) -> str:
    """System prompt text for date / time reasoning."""
    if now_utc is None:
        utc_now = datetime.now(timezone.utc)
    elif now_utc.tzinfo is None:
        utc_now = now_utc.replace(tzinfo=timezone.utc)
    else:
        utc_now = now_utc.astimezone(timezone.utc)

    local_now = now_user_local(utc_now)
    tomorrow = local_now + timedelta(days=1)
    return (
        "## Current date and time\n"
        f"Today is {_date_label(local_now)} ({local_now.strftime('%Y-%m-%d')}). "
        f"User local time is {_clock_label(local_now)} ({timezone_label(local_now)}); "
        f"current UTC time is {utc_now.strftime('%H:%M')}.\n"
        f"Tomorrow is {_date_label(tomorrow)} ({tomorrow.strftime('%Y-%m-%d')}).\n"
        + _RELATIVE_DATE_RULE
        + ("Calendar items (change_task): pass local ISO datetimes.\n"
           if _calendar_configured() else "")
        + (_automation_time_instruction() if not _operating_prompt_on() else "\n")
    )


def _calendar_configured() -> bool:
    """change_task (the hint's tool) enabled in Settings."""
    try:
        from src.settings.store import get_setting
        disabled = get_setting("disabled_tools", []) or []
    except Exception:
        return True
    return "change_task" not in {str(t) for t in disabled} if isinstance(
        disabled, (list, tuple, set)) else True


def _operating_prompt_on() -> bool:
    """Operating prompt active."""
    try:
        from src.agent.prompt.system_prompt import is_enabled, preset_mode
        return bool(is_enabled()) and preset_mode() != "off"
    except Exception:
        return False


def automation_timezone_sentence(zone: Optional[str] = None, *, lookup: bool = True) -> str:
    """How save_automation reads times."""
    if zone is None and lookup:
        try:
            from src.automations.scheduler import default_automation_timezone
            zone = default_automation_timezone()
        except Exception:
            zone = None
    if zone:
        return f"Times are wall-clock in {zone}; pass the user's time as said."
    return "Times are wall-clock in the user's zone (date/time context); pass the user's time as said."


def _automation_time_instruction() -> str:
    return "Automations (save_automation): " + automation_timezone_sentence() + "\n\n"


def current_datetime_context_message_for_tz(
    iana_tz_name: Optional[str],
    now_utc: Optional[datetime] = None,
) -> Dict[str, str]:
    """Date / time user message for explicit zone; no ContextVar. Bad zone -> UTC."""
    if now_utc is None:
        utc_now = datetime.now(timezone.utc)
    elif now_utc.tzinfo is None:
        utc_now = now_utc.replace(tzinfo=timezone.utc)
    else:
        utc_now = now_utc.astimezone(timezone.utc)

    tz = timezone.utc
    resolved_name: Optional[str] = None
    if iana_tz_name:
        try:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo(iana_tz_name)
            resolved_name = iana_tz_name
        except Exception:
            tz = timezone.utc

    local_now = utc_now.astimezone(tz)
    tomorrow = local_now + timedelta(days=1)

    _utc_offset = local_now.utcoffset()
    offset_min = int(_utc_offset.total_seconds() // 60) if _utc_offset is not None else 0
    offset_label = f"UTC{format_utc_offset(offset_min)}"
    tz_label = f"{resolved_name}, {offset_label}" if resolved_name else offset_label

    prompt = (
        "## Current date and time\n"
        f"Today is {_date_label(local_now)} ({local_now.strftime('%Y-%m-%d')}). "
        f"Local time is {_clock_label(local_now)} ({tz_label}); "
        f"current UTC time is {utc_now.strftime('%H:%M')}.\n"
        f"Tomorrow is {_date_label(tomorrow)} ({tomorrow.strftime('%Y-%m-%d')}).\n"
        + _RELATIVE_DATE_RULE + "\n"
    )
    return {
        "role": "user",
        "content": (
            "[Context — current date/time, refreshed each turn; not part of "
            "your instructions]\n" + prompt
        ),
    }


CHAT_DATETIME_END_LABEL = "\n[End of context. The user's message follows.]"


def current_datetime_context_message(now_utc: Optional[datetime] = None) -> Dict[str, str]:
    """Date / time as user-role message; keeps system prompt KV-cache stable."""
    return {
        "role": "user",
        "content": (
            "[Context — current date/time, refreshed each turn; not part of "
            "your instructions]\n" + current_datetime_prompt(now_utc)
        ),
    }
