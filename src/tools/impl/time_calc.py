"""``time_calc``: exact date/time math (zones, durations, business days, occurrences, ISO weeks).

Read-only, no model, no network. Default zone = user's (request, else stored, else server).
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any, Dict, List, Optional, Tuple

from src.tools.utils import invalid_args, tool_args

OPS = ("convert", "diff", "add", "business_days", "next_occurrences", "week")
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class TimeCalcError(ValueError):
    """Bad argument; message for the model."""


def _err(msg: str) -> Dict[str, Any]:
    """Every time_calc error is an argument error (read-only, nothing ran)."""
    return invalid_args(msg, prefix="time_calc: ")


def _default_zone_name() -> Optional[str]:
    """The user's zone name (request, else stored); None = offset or server zone."""
    from src.settings.user_time import user_zone_name
    name = user_zone_name()
    if name:
        try:
            _zone(name)
            return name
        except TimeCalcError:
            return None
    return None


def _zone(name: Any) -> tzinfo:
    text = str(name or "").strip()
    if not text or text.lower() in ("local", "user", "default"):
        dflt = _default_zone_name()
        if dflt:
            return _zone(dflt)
        from src.settings.user_time import user_timezone
        return user_timezone()
    if text.upper() in ("UTC", "Z", "GMT"):
        return timezone.utc
    m = re.fullmatch(r"(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d{2}))?", text, re.I)
    if m:
        minutes = int(m.group(2)) * 60 + int(m.group(3) or 0)
        if minutes > 14 * 60:
            raise TimeCalcError(f"offset {text!r} out of range")
        return timezone(timedelta(minutes=minutes if m.group(1) == "+" else -minutes))
    from zoneinfo import ZoneInfo
    try:
        return ZoneInfo(text)
    except Exception:
        raise TimeCalcError(f"unknown timezone {text!r}; use an IANA name (Europe/London, America/New_York), "
                            "UTC or an offset like +05:30")


def _zone_label(z: tzinfo) -> str:
    return getattr(z, "key", None) or ("UTC" if z is timezone.utc else str(z))


def _parse_when(text: Any, zone: tzinfo, now: datetime) -> datetime:
    """The one time grammar (src/settings/when.py) plus epoch seconds / ms."""
    from src.settings.when import WhenError, parse_moment
    raw = str(text if text is not None else "").strip()
    if not raw:
        return now.astimezone(zone)
    if re.fullmatch(r"\d{10}(\d{3})?", raw):
        secs = int(raw) / (1000 if len(raw) == 13 else 1)
        return datetime.fromtimestamp(secs, timezone.utc).astimezone(zone)
    try:
        return parse_moment(raw, zone=zone, now=now)
    except WhenError as exc:
        raise TimeCalcError(str(exc)) from None


def _localize(naive: datetime, zone: tzinfo) -> datetime:
    """Wall time in zone; a DST-gap time moves forward like a clock does."""
    aware = naive.replace(tzinfo=zone)
    return aware.astimezone(timezone.utc).astimezone(zone)


_UNITS = {"y": "years", "yr": "years", "yrs": "years", "year": "years", "years": "years",
          "mo": "months", "mon": "months", "month": "months", "months": "months",
          "w": "weeks", "wk": "weeks", "wks": "weeks", "week": "weeks", "weeks": "weeks",
          "d": "days", "day": "days", "days": "days",
          "h": "hours", "hr": "hours", "hrs": "hours", "hour": "hours", "hours": "hours",
          "m": "minutes", "min": "minutes", "mins": "minutes", "minute": "minutes", "minutes": "minutes",
          "s": "seconds", "sec": "seconds", "secs": "seconds", "second": "seconds", "seconds": "seconds"}
_ISO_DUR = re.compile(r"([+-])?P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)W)?(?:(\d+)D)?"
                      r"(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?", re.I)


def parse_duration(text: Any) -> Dict[str, float]:
    raw = str(text or "").strip()
    if not raw:
        raise TimeCalcError("add needs a duration, e.g. \"3d 4h\", \"-2w\", \"1 month\" or P1DT2H")
    m = _ISO_DUR.fullmatch(raw)
    if m and any(m.groups()[1:]):
        sign = -1 if m.group(1) == "-" else 1
        keys = ("years", "months", "weeks", "days", "hours", "minutes", "seconds")
        return {k: sign * float(v) for k, v in zip(keys, m.groups()[1:]) if v}
    out: Dict[str, float] = {}
    rest = re.sub(r"\band\b|,", " ", raw.lower())
    pos = 0
    for tok in re.finditer(r"([+-]?\s*\d+(?:\.\d+)?)\s*([a-z]+)", rest):
        if rest[pos:tok.start()].strip():
            break
        unit = _UNITS.get(tok.group(2))
        if unit is None:
            raise TimeCalcError(f"unknown unit {tok.group(2)!r} in {raw!r}")
        out[unit] = out.get(unit, 0) + float(tok.group(1).replace(" ", ""))
        pos = tok.end()
    if not out or rest[pos:].strip():
        raise TimeCalcError(f"cannot read the duration {raw!r}; e.g. \"3d 4h\", \"-90m\", \"1 month 2 days\"")
    return out


def _add(dt: datetime, dur: Dict[str, float]) -> datetime:
    """Calendar units on wall time, clock units as elapsed time."""
    from dateutil.relativedelta import relativedelta
    zone = dt.tzinfo
    for key in ("years", "months"):
        if dur.get(key, 0) != int(dur.get(key, 0)):
            raise TimeCalcError(f"{key} must be whole")
    wall = dt.replace(tzinfo=None) + relativedelta(years=int(dur.get("years", 0)), months=int(dur.get("months", 0)))
    wall += timedelta(weeks=dur.get("weeks", 0), days=dur.get("days", 0))
    out = _localize(wall, zone)
    out = out.astimezone(timezone.utc) + timedelta(hours=dur.get("hours", 0), minutes=dur.get("minutes", 0),
                                                   seconds=dur.get("seconds", 0))
    return out.astimezone(zone)


def _fmt(dt: datetime) -> str:
    off = dt.utcoffset() or timedelta(0)
    mins = int(off.total_seconds() // 60)
    sign = "+" if mins >= 0 else "-"
    offset = f"UTC{sign}{abs(mins) // 60:02d}:{abs(mins) % 60:02d}"
    clock = dt.strftime("%H:%M:%S") if dt.second else dt.strftime("%H:%M")
    abbr = dt.tzname() or ""
    zone = _zone_label(dt.tzinfo)
    label = zone if abbr in ("", zone) else f"{zone} {abbr}"
    return f"{dt:%Y-%m-%d} {clock} {_DAYS[dt.weekday()]} {label} ({offset})"


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _span(seconds: float) -> str:
    sign = "-" if seconds < 0 else ""
    s = int(round(abs(seconds)))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    parts = [f"{d}d"] * bool(d) + [f"{h}h"] * bool(h) + [f"{m}m"] * bool(m) + [f"{s}s"] * bool(s)
    return sign + (" ".join(parts) or "0s")


def _weekend(args) -> set:
    raw = args.get("weekend")
    if raw in (None, ""):
        return {5, 6}
    names = [str(x).strip()[:3].title() for x in (raw if isinstance(raw, list) else str(raw).split(","))]
    try:
        return {_DAYS.index(n) for n in names if n}
    except ValueError:
        raise TimeCalcError("weekend: weekday names like [\"Fri\", \"Sat\"]")


def _holidays(args, zone, now) -> set:
    out = set()
    for h in args.get("holidays") or []:
        out.add(_parse_when(h, zone, now).date())
    return out


def _op_business_days(args, start: datetime, zone, now) -> Tuple[List[str], Dict[str, Any]]:
    off, hol = _weekend(args), _holidays(args, zone, now)

    def working(d: date) -> bool:
        return d.weekday() not in off and d not in hol
    if args.get("days") not in (None, ""):
        try:
            n = int(args["days"])
        except (TypeError, ValueError):
            raise TimeCalcError("days must be a whole number of business days")
        d, step, left = start.date(), (1 if n >= 0 else -1), abs(n)
        while left:
            d += timedelta(days=step)
            if working(d):
                left -= 1
        res = _localize(datetime.combine(d, start.timetz().replace(tzinfo=None)), zone)
        return ([f"{start:%Y-%m-%d} {_DAYS[start.weekday()]} {'+' if n >= 0 else ''}{n} business days = "
                 f"{d:%Y-%m-%d} {_DAYS[d.weekday()]}"], {"result": _iso(res), "date": d.isoformat()})
    if args.get("end") in (None, ""):
        raise TimeCalcError("business_days needs end (count between) or days (add business days)")
    end = _parse_when(args["end"], zone, now).astimezone(zone)
    a, b = sorted((start.date(), end.date()))
    count = sum(1 for i in range((b - a).days + 1) if working(a + timedelta(days=i)))
    return ([f"Business days {a:%Y-%m-%d} .. {b:%Y-%m-%d} (both counted): {count}",
             f"Calendar days between: {(b - a).days}"], {"business_days": count, "calendar_days": (b - a).days})


def _op_next(args, start: datetime, zone, now, count: int, out_zone) -> Tuple[List[str], Dict[str, Any]]:
    rule, phrase = str(args.get("rrule") or "").strip(), str(args.get("schedule") or "").strip()
    if bool(rule) == bool(phrase):
        raise TimeCalcError("next_occurrences needs one of rrule (RFC 5545, e.g. FREQ=MONTHLY;BYDAY=-1FR) "
                            "or schedule (\"every weekday 07:00\", \"monthly 1 09:00\", \"cron: 0 7 * * 1-5\")")
    if rule:
        from dateutil.rrule import rrulestr
        try:
            r = rrulestr(rule if rule.upper().startswith(("RRULE:", "DTSTART")) else "RRULE:" + rule,
                         dtstart=start.replace(tzinfo=None))
        except (ValueError, TypeError) as exc:
            raise TimeCalcError(f"bad rrule: {exc}")
        runs, cursor = [], start.replace(tzinfo=None) - timedelta(seconds=1)
        while len(runs) < count:
            nxt = r.after(cursor)
            if nxt is None:
                break
            cursor = nxt
            runs.append(_localize(nxt, zone))
    else:
        from src.automations.schedule import next_runs, parse_schedule
        name = getattr(zone, "key", None) or ("UTC" if zone is timezone.utc else None)
        if name is None:
            raise TimeCalcError("schedule needs an IANA timezone (tz_from), not a fixed offset")
        try:
            fields = parse_schedule(phrase, tz=name, now=start.astimezone(timezone.utc))
        except ValueError as exc:
            raise TimeCalcError(str(exc))
        runs = next_runs(fields, tz=name, n=count, after=start.astimezone(timezone.utc))
    runs = [r.astimezone(out_zone) for r in runs if r is not None]
    if not runs:
        return ["No occurrence after " + _fmt(start)], {"occurrences": []}
    return [f"{i}. {_fmt(r)}" for i, r in enumerate(runs, 1)], {"occurrences": [_iso(r) for r in runs]}


def _op_week(start: datetime) -> Tuple[List[str], Dict[str, Any]]:
    d = start.date()
    y, w, wd = d.isocalendar()
    mon = d - timedelta(days=wd - 1)
    sun = mon + timedelta(days=6)
    q = (d.month - 1) // 3 + 1
    doy = d.timetuple().tm_yday
    days_in_year = 366 if (d.year % 4 == 0 and (d.year % 100 != 0 or d.year % 400 == 0)) else 365
    return ([f"{d:%Y-%m-%d} {_DAYS[d.weekday()]}: ISO week {y}-W{w:02d} (day {wd}), "
             f"Mon {mon:%Y-%m-%d} .. Sun {sun:%Y-%m-%d}; Q{q}; day {doy} of {days_in_year}"],
            {"iso_year": y, "iso_week": w, "iso_weekday": wd, "week_start": mon.isoformat(),
             "week_end": sun.isoformat(), "quarter": q, "day_of_year": doy})


def calc(args: Dict[str, Any], now: Optional[datetime] = None) -> Dict[str, Any]:
    from src.constants import TIME_CALC_MAX_OCCURRENCES
    op = str(args.get("op") or args.get("action") or "").strip().lower()
    if op not in OPS:
        raise TimeCalcError(f"op must be one of {', '.join(OPS)}")
    now = now or datetime.now(timezone.utc)
    zone_in = _zone(args.get("tz_from") or args.get("tz"))
    targets = args.get("tz_to")
    targets = targets if isinstance(targets, list) else ([targets] if targets else [])
    zone_out = _zone(targets[0]) if targets else zone_in
    start = _parse_when(args.get("when"), zone_in, now)
    lines: List[str]
    data: Dict[str, Any]
    if op == "convert":
        zones = [_zone(t) for t in targets] or [zone_in]
        lines = [f"{_fmt(start)}"] + [f"= {_fmt(start.astimezone(z))}" for z in zones]
        data = {"input": _iso(start), "results": [_iso(start.astimezone(z)) for z in zones]}
    elif op == "diff":
        if args.get("end") in (None, ""):
            raise TimeCalcError("diff needs end")
        end = _parse_when(args["end"], zone_in, now)
        secs = (end.astimezone(timezone.utc) - start.astimezone(timezone.utc)).total_seconds()
        from dateutil.relativedelta import relativedelta
        a, b = (start, end.astimezone(start.tzinfo)) if secs >= 0 else (end.astimezone(start.tzinfo), start)
        rd = relativedelta(b.replace(tzinfo=None), a.replace(tzinfo=None))
        cal = " ".join(f"{v}{k}" for k, v in (("y", rd.years), ("mo", rd.months), ("d", rd.days),
                                              ("h", rd.hours), ("m", rd.minutes)) if v) or "0"
        lines = [f"From {_fmt(start)}", f"to   {_fmt(end)}",
                 f"Elapsed: {_span(secs)} = {secs / 86400:.4g} days = {secs / 3600:.6g} hours",
                 f"Calendar: {'-' if secs < 0 else ''}{cal}"]
        data = {"seconds": secs, "days": secs / 86400}
    elif op == "add":
        dur = parse_duration(args.get("duration") or args.get("add"))
        res = _add(start, dur).astimezone(zone_out)
        lines = [f"{_fmt(start)} + {args.get('duration') or args.get('add')} = {_fmt(res)}"]
        data = {"result": _iso(res)}
    elif op == "business_days":
        lines, data = _op_business_days(args, start, zone_in, now)
    elif op == "next_occurrences":
        try:
            count = int(args.get("count") or 5)
        except (TypeError, ValueError):
            raise TimeCalcError("count must be a whole number")
        if not 1 <= count <= TIME_CALC_MAX_OCCURRENCES:
            raise TimeCalcError(f"count must be 1-{TIME_CALC_MAX_OCCURRENCES} (asked {count})")
        lines, data = _op_next(args, start, zone_in, now, count, zone_out)
    else:
        lines, data = _op_week(start.astimezone(zone_out))
    return {"output": "\n".join(lines), "exit_code": 0, "op": op, **data}


async def do_time_calc(content: str, owner: Optional[str] = None) -> Dict[str, Any]:
    """Tool entry point."""
    try:
        args = tool_args(content)
    except ValueError as exc:
        return _err(f"{exc}. Pass JSON like {{\"op\": \"convert\", \"when\": \"2026-11-03 15:00\", "
                    "\"tz_from\": \"Europe/London\", \"tz_to\": \"America/New_York\"}")
    if not isinstance(args, dict):
        return _err("arguments must be a JSON object")
    try:
        return calc(args)
    except TimeCalcError as exc:
        return _err(str(exc))
