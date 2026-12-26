"""Trigger catalogue, structured event filters, time windows, calendar offsets.

Filter: ``{"match": "all"|"any", "conditions": [{"field", "op", "value"}]}`` over the event payload; fields come
from ``EVENTS[event]["fields"]`` (pickers, never parsed from free text). Text ops ignore case.
Window: ``{"from": "HH:MM", "to": "HH:MM", "days": [0..6]}`` (0 = Monday) in the automation's zone; ``to`` before
``from`` = overnight, belonging to the day it starts. Outside it an event / webhook start is deferred to the next
window start (triggers queue and run together), never dropped.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from typing import Any, Optional

from src.constants import (
    AUTOMATION_CALENDAR_OFFSET_MAX_MINUTES, AUTOMATION_DATE_OFFSET_MAX_MINUTES, AUTOMATION_EXPECT_EVERY,
    AUTOMATION_EXPECT_HOURS_MAX, AUTOMATION_FILTER_MAX_CONDITIONS, AUTOMATION_FILTER_ONE_OF_MAX,
    AUTOMATION_FILE_EVENTS, AUTOMATION_FILTER_NUMBER_OPS, AUTOMATION_FILTER_OPS, AUTOMATION_FILTER_REGEX_TEXT_MAX, AUTOMATION_FILTER_VALUE_MAX,
    ENTITY_FACT_DATE_KINDS,
    ENTITY_KINDS,
)


_TASK = [
    {"name": "title", "label": "Title"},
    {"name": "list", "label": "List", "suggest": "task_lists"},
    {"name": "tags", "label": "Tags", "type": "list", "suggest": "task_tags"},
    {"name": "priority", "label": "Priority", "choices": ["low", "medium", "high"]},
    {"name": "notes", "label": "Notes"},
]
_CALENDAR = _TASK + [{"name": "type", "label": "Kind", "choices": ["event", "task"]}]
_ENTITY_DATE = [
    {"name": "entity", "label": "Entity"},
    {"name": "entity_kind", "label": "Entity kind", "choices": list(ENTITY_KINDS)},
    {"name": "fact", "label": "Fact"},
    {"name": "date_kind", "label": "Date kind", "choices": list(ENTITY_FACT_DATE_KINDS)},
]
_NOTE = [
    {"name": "title", "label": "Title"},
    {"name": "folder", "label": "Folder"},
    {"name": "tags", "label": "Tags", "type": "list"},
    {"name": "path", "label": "Path"},
]
_FILE = [
    {"name": "name", "label": "File name"},
    {"name": "ext", "label": "Extension"},
    {"name": "mime", "label": "Type (MIME)"},
    {"name": "size_kb", "label": "Size (KB)", "type": "number"},
    {"name": "folder", "label": "Watched folder"},
    {"name": "path", "label": "Path"},
]
FILE_EVENTS = AUTOMATION_FILE_EVENTS
CALENDAR_EVENTS = ("todo_starts", "todo_ends", "entity_date", "note_follow_up")
DATE_EVENTS = ("entity_date", "note_follow_up")
EXPECT_EVENT = "event_missing"

EVENTS: dict = {
    "session_created": {"description": "Fires when a new chat session is created",
                        "fields": [{"name": "name", "label": "Chat name"}]},
    "message_sent": {"description": "Fires when a user sends a message", "fields": []},
    "document_created": {"description": "Fires when a document is created",
                         "fields": [{"name": "title", "label": "Title"}]},
    "memory_added": {"description": "Fires when a memory is added", "fields": []},
    "research_completed": {"description": "Fires when a research report completes",
                           "fields": [{"name": "query", "label": "Question"},
                                      {"name": "automation", "label": "Automation"}]},
    "email_received": {"description": "Fires when new inbox mail is observed",
                       "fields": [{"name": "from", "label": "Sender"}, {"name": "subject", "label": "Subject"},
                                  {"name": "account", "label": "Account"}, {"name": "folder", "label": "Folder"}]},
    "skill_added": {"description": "Fires when a new skill is created", "fields": []},
    "todo_completed": {"description": "Fires when a task in Tasks is completed", "fields": _TASK},
    "todo_overdue": {"description": "Fires when a task in Tasks passes its due time while still open",
                     "fields": _TASK},
    "todo_moved": {"description": "Fires when a task in Tasks moves to another list or board section",
                   "fields": _TASK + [{"name": "column", "label": "Section it went to"},
                                      {"name": "from_list", "label": "List it left", "suggest": "task_lists"},
                                      {"name": "from_column", "label": "Section it left"}]},
    "todo_starts": {"description": "Fires a set number of minutes before or after a calendar event or dated "
                                   "task starts", "fields": _CALENDAR, "offset": True},
    "todo_ends": {"description": "Fires a set number of minutes before or after a calendar event or dated task "
                                 "ends", "fields": _CALENDAR, "offset": True},
    "entity_date": {"description": "Fires a set time before or after a dated fact on an entity (expiry, renewal, "
                                   "deadline, birthday); yearly dates recur", "fields": _ENTITY_DATE,
                    "offset": True, "offset_max": AUTOMATION_DATE_OFFSET_MAX_MINUTES},
    "note_follow_up": {"description": "Fires a set time before or after a note's or wiki page's follow-up date",
                       "fields": _NOTE, "offset": True, "offset_max": AUTOMATION_DATE_OFFSET_MAX_MINUTES},
    "event_missing": {"description": "Fires when an expected event did not happen by a deadline (the filter "
                                     "tests the watched event)", "fields": [], "expect": True},
    "webhook_received": {"description": "Fires when another automation's webhook URL is called",
                         "fields": [{"name": "automation", "label": "Automation"}]},
    "meter_due": {"description": "Fires when an entity's meter (mileage, runtime hours, page count) reaches its "
                                 "service point or comes within its margin; once until it is marked serviced",
                  "fields": [{"name": "entity", "label": "Entity"},
                             {"name": "kind", "label": "Entity kind", "choices": list(ENTITY_KINDS)},
                             {"name": "meter", "label": "Meter"},
                             {"name": "state", "label": "State", "choices": ["soon", "due"]}]},
    "file_added": {"description": "Fires when a new file has settled in a watched folder (once per file version)",
                   "fields": _FILE, "folder": True},
    "file_changed": {"description": "Fires when a file already seen in a watched folder changes",
                     "fields": _FILE, "folder": True},
}

_ANCHOR = {"todo_starts": "a calendar event or dated task starts", "todo_ends": "a calendar event or dated task ends",
           "entity_date": "an entity's dated fact falls due", "note_follow_up": "a note's follow-up date comes"}

OP_LABELS = {"equals": "is", "not_equals": "is not", "contains": "contains", "starts_with": "starts with",
             "one_of": "is one of", "regex": "matches", "at_least": "is at least", "at_most": "is at most"}


def event_catalogue() -> list:
    """[{name, description, fields, offset?}] for /meta/events and pickers."""
    return [{"name": k, **v} for k, v in EVENTS.items()]


def fields_for(event: Optional[str], expect=None) -> dict:
    """Filter fields of ``event``; event_missing tests its watched event (``expect.watch``)."""
    if event == EXPECT_EVENT:
        event = watched_event(expect)
    return {f["name"]: f for f in (EVENTS.get(event or "") or {}).get("fields") or ()}


def _regex_problem(pattern: str) -> Optional[str]:
    """Why ``pattern`` is refused (bad, back-reference, repeat around a repeat / alternation), else None."""
    try:
        from re import _constants as c, _parser as p
    except ImportError:  # pragma: no cover
        import sre_constants as c  # type: ignore
        import sre_parse as p  # type: ignore
    try:
        tree = p.parse(pattern)
    except re.error as exc:
        return f"is not a valid pattern ({exc})"
    repeats = {c.MAX_REPEAT, c.MIN_REPEAT} | ({c.POSSESSIVE_REPEAT} if hasattr(c, "POSSESSIVE_REPEAT") else set())

    def walk(items, in_repeat: bool) -> Optional[str]:
        for op, av in items:
            if op in (c.GROUPREF, c.GROUPREF_EXISTS):
                return "uses a back-reference"
            if op in repeats:
                _lo, hi, sub = av
                many = hi > 1
                if many and in_repeat:
                    return "repeats something that already repeats (like (a+)+)"
                bad = walk(sub, in_repeat or many)
            elif op == c.SUBPATTERN:
                bad = walk(av[-1], in_repeat)
            elif op == c.BRANCH:
                if in_repeat:
                    return "repeats an alternation (like (a|ab)+)"
                bad = next((b for b in (walk(x, in_repeat) for x in av[1]) if b), None)
            elif op in (c.ASSERT, c.ASSERT_NOT):
                bad = walk(av[1], in_repeat)
            elif hasattr(c, "ATOMIC_GROUP") and op == c.ATOMIC_GROUP:
                bad = walk(av, in_repeat)
            else:
                bad = None
            if bad:
                return bad
        return None
    return walk(tree, False)


@lru_cache(maxsize=256)
def _compiled(pattern: str):
    return re.compile(pattern, re.IGNORECASE)


def _example(event: Optional[str], expect=None) -> str:
    field = next(iter(fields_for(event, expect)), "title")
    return json.dumps({"match": "all", "conditions": [{"field": field, "op": "contains", "value": "..."}]})


def normalise_filter(value, event: Optional[str], expect=None) -> Optional[dict]:
    """Checked filter dict, or None (empty). ValueError naming the problem."""
    if value in (None, "", {}):
        return None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise ValueError(f"event_filter must be an object such as {_example(event, expect)}")
    if not isinstance(value, dict):
        raise ValueError(f"event_filter must be an object such as {_example(event, expect)}")
    extra = sorted(set(value) - {"match", "conditions"})
    if extra:
        raise ValueError(f"event_filter takes only match and conditions (got {', '.join(extra)}), "
                         f"e.g. {_example(event, expect)}")
    match = str(value.get("match") or "all").strip().lower()
    if match not in ("all", "any"):
        raise ValueError("event_filter.match must be \"all\" or \"any\"")
    conds = value.get("conditions")
    if conds in (None, []):
        return None
    if not isinstance(conds, list):
        raise ValueError("event_filter.conditions must be a list of {field, op, value}")
    if len(conds) > AUTOMATION_FILTER_MAX_CONDITIONS:
        raise ValueError(f"event_filter has too many conditions (at most {AUTOMATION_FILTER_MAX_CONDITIONS})")
    fields = fields_for(event, expect)
    if not fields:
        if event == EXPECT_EVENT:
            raise ValueError("event_filter: pick the watched event (trigger_expect.watch) first")
        raise ValueError(f"event_filter: the {event or 'chosen'} trigger has no fields to filter on")
    out = []
    for n, cond in enumerate(conds, 1):
        if not isinstance(cond, dict):
            raise ValueError(f"event_filter condition {n} must be an object {{field, op, value}}")
        field = str(cond.get("field") or "").strip()
        if field not in fields:
            raise ValueError(f"event_filter condition {n}: field {field!r} is not one of {', '.join(fields)}")
        op = str(cond.get("op") or "").strip().lower()
        if op not in AUTOMATION_FILTER_OPS:
            raise ValueError(f"event_filter condition {n}: op must be one of {', '.join(AUTOMATION_FILTER_OPS)}")
        raw = cond.get("value")
        if fields[field].get("type") == "number" or op in ("at_least", "at_most"):
            if fields[field].get("type") != "number":
                raise ValueError(f"event_filter condition {n}: {op} works only on number fields")
            if op not in AUTOMATION_FILTER_NUMBER_OPS:
                raise ValueError(f"event_filter condition {n}: {field} is a number; op must be one of "
                                 f"{', '.join(AUTOMATION_FILTER_NUMBER_OPS)}")
            num = _number(raw)
            if num is None:
                raise ValueError(f"event_filter condition {n}: value must be a number")
            out.append({"field": field, "op": op, "value": num})
            continue
        if op == "one_of":
            if not isinstance(raw, list) or not raw or not all(isinstance(v, str) for v in raw):
                raise ValueError(f"event_filter condition {n}: one_of takes a list of text values")
            vals = [v.strip() for v in raw if v.strip()][:AUTOMATION_FILTER_ONE_OF_MAX + 1]
            if not vals or len(vals) > AUTOMATION_FILTER_ONE_OF_MAX:
                raise ValueError(f"event_filter condition {n}: one_of takes 1 to {AUTOMATION_FILTER_ONE_OF_MAX} "
                                 "values")
            if any(len(v) > AUTOMATION_FILTER_VALUE_MAX for v in vals):
                raise ValueError(f"event_filter condition {n}: a value is too long "
                                 f"(at most {AUTOMATION_FILTER_VALUE_MAX})")
            out.append({"field": field, "op": op, "value": vals})
            continue
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"event_filter condition {n}: value must be non-empty text")
        if len(raw) > AUTOMATION_FILTER_VALUE_MAX:
            raise ValueError(f"event_filter condition {n}: value is too long (at most {AUTOMATION_FILTER_VALUE_MAX})")
        val = raw if op == "regex" else raw.strip()
        if op == "regex":
            bad = _regex_problem(val)
            if bad:
                raise ValueError(f"event_filter condition {n}: the regex {bad}")
        out.append({"field": field, "op": op, "value": val})
    return {"match": match, "conditions": out}


def _number(raw) -> Optional[float]:
    """Whole or decimal number from a number / numeric text, else None."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
    else:
        try:
            val = float(str(raw or "").strip())
        except ValueError:
            return None
    if val != val or val in (float("inf"), float("-inf")):
        return None
    return int(val) if val.is_integer() else val


def filter_fits(value, event: Optional[str], expect=None) -> bool:
    """Every condition names a field ``event`` has."""
    try:
        return normalise_filter(value, event, expect) is not None
    except ValueError:
        return False


def _texts(data: dict, field: str) -> list:
    v = data.get(field)
    if isinstance(v, (list, tuple)):
        items = [str(x) for x in v]
        if field == "tags":
            items = [x.lstrip("#").strip() for x in items]
        return [x.casefold() for x in items]
    if v is None:
        return [""]
    if isinstance(v, bool):
        v = "true" if v else "false"
    return [str(v).strip().casefold()]


def _cond_matches(cond: dict, data: dict) -> bool:
    op, field, raw = cond.get("op"), cond.get("field"), cond.get("value")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        # Number condition; a missing / non-number field never matches
        have = _number(data.get(field))
        if have is None:
            return op == "not_equals"
        return {"equals": have == raw, "not_equals": have != raw, "at_least": have >= raw,
                "at_most": have <= raw}.get(op, False)
    texts = _texts(data, field)
    if op == "regex":
        try:
            rx = _compiled(str(raw))
        except re.error:
            return False
        return any(rx.search(t[:AUTOMATION_FILTER_REGEX_TEXT_MAX]) for t in texts)
    if op == "one_of":
        want = {str(x).lstrip("#" if field == "tags" else "").strip().casefold() for x in (raw or [])}
        return any(t in want for t in texts)
    val = str(raw or "").strip()
    if field == "tags":
        val = val.lstrip("#").strip()
    val = val.casefold()
    if op == "equals":
        return any(t == val for t in texts)
    if op == "not_equals":
        return all(t != val for t in texts)
    if op == "contains":
        return any(val in t for t in texts)
    if op == "starts_with":
        return any(t.startswith(val) for t in texts)
    return False


def matches(event_filter, data: Optional[dict]) -> bool:
    """Event payload passes the filter? No / unreadable filter = match."""
    if not event_filter:
        return True
    try:
        f = json.loads(event_filter) if isinstance(event_filter, str) else event_filter
    except (TypeError, ValueError):
        return True
    conds = (f or {}).get("conditions") if isinstance(f, dict) else None
    if not conds:
        return True
    data = data if isinstance(data, dict) else {}
    hits = [_cond_matches(c, data) for c in conds if isinstance(c, dict)]
    return any(hits) if f.get("match") == "any" else all(hits)


def describe_filter(value, event: Optional[str] = None, expect=None) -> str:
    """One line: 'Only when Sender contains "x" and Tags is "y"' ('' for none)."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return ""
    if not isinstance(value, dict) or not value.get("conditions"):
        return ""
    labels = {k: f["label"] for k, f in fields_for(event, expect).items()}
    bits = []
    for c in value["conditions"]:
        v = c.get("value")
        shown = ", ".join(f"\"{x}\"" for x in v) if isinstance(v, list) else f"\"{v}\""
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            shown = str(v)
        bits.append(f"{labels.get(c.get('field'), c.get('field'))} {OP_LABELS.get(c.get('op'), c.get('op'))} {shown}")
    return "Only when " + (" or " if value.get("match") == "any" else " and ").join(bits)


_CLOCK = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _clock(value, key: str, where: str = "trigger_window") -> str:
    m = _CLOCK.match(str(value or "").strip())
    if not m:
        raise ValueError(f"{where}.{key} must be HH:MM (24 h)")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def normalise_window(value, trigger_type: Optional[str]) -> Optional[dict]:
    """Checked window dict, or None (empty / cleared). ValueError naming the problem."""
    if value in (None, "", {}):
        return None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise ValueError("trigger_window must be an object such as "
                             "{\"from\": \"09:00\", \"to\": \"17:00\", \"days\": [0, 1, 2, 3, 4]}")
    if not isinstance(value, dict):
        raise ValueError("trigger_window must be an object {from, to, days}")
    extra = sorted(set(value) - {"from", "to", "days"})
    if extra:
        raise ValueError(f"trigger_window takes only from, to and days (got {', '.join(extra)})")
    start, end = _clock(value.get("from"), "from"), _clock(value.get("to"), "to")
    if start == end:
        raise ValueError("trigger_window.from and to must differ (leave the window out for any time)")
    days = value.get("days")
    if days in (None, []):
        days = list(range(7))
    if not isinstance(days, list) or not all(isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6
                                             for d in days):
        raise ValueError("trigger_window.days must list weekdays 0..6 (0 = Monday)")
    if (trigger_type or "schedule") not in ("event", "webhook"):
        raise ValueError("trigger_window works only with event and webhook triggers")
    return {"from": start, "to": end, "days": sorted(set(days))}


def _hm(text: str) -> time:
    h, m = text.split(":")
    return time(int(h), int(m))


def in_window(window: dict, local: datetime) -> bool:
    """Wall-clock ``local`` inside the window? Overnight part after midnight belongs to the previous day."""
    start, end = _hm(window["from"]), _hm(window["to"])
    days = set(window.get("days") or range(7))
    t, d = local.time().replace(second=0, microsecond=0), local.weekday()
    if start < end:
        return d in days and start <= t < end
    return (d in days and t >= start) or ((d - 1) % 7 in days and t < end)


def _zone(tz_name: Optional[str]):
    from zoneinfo import ZoneInfo
    try:
        return ZoneInfo(tz_name) if tz_name else timezone.utc
    except Exception:
        return timezone.utc


def defer_until(window, now: datetime, tz_name: Optional[str]) -> Optional[datetime]:
    """None when ``now`` (naive UTC) is inside the window (or there is none), else its next start (naive UTC)."""
    if isinstance(window, str):
        try:
            window = json.loads(window)
        except ValueError:
            return None
    if not isinstance(window, dict) or not window.get("from") or not window.get("to"):
        return None
    tz = _zone(tz_name)
    local = now.replace(tzinfo=timezone.utc).astimezone(tz)
    if in_window(window, local):
        return None
    start = _hm(window["from"])
    days = set(window.get("days") or range(7))
    today: date = local.date()
    for k in range(8):
        day = today + timedelta(days=k)
        if day.weekday() not in days:
            continue
        cand = datetime.combine(day, start, tz).astimezone(timezone.utc).replace(tzinfo=None)
        if cand <= now:
            continue
        step = timedelta(minutes=1)
        for _ in range(180):
            prev = cand - step
            if prev <= now or not in_window(window, prev.replace(tzinfo=timezone.utc).astimezone(tz)):
                break
            cand = prev
        return cand
    return None


def window_opens(automation, now: Optional[datetime] = None) -> Optional[datetime]:
    """Next window start (naive UTC) when an event / webhook automation is outside its window, else None."""
    window = getattr(automation, "trigger_window", None)
    if not window or (getattr(automation, "trigger_type", None) or "schedule") not in ("event", "webhook"):
        return None
    from src.automations import scheduler as _sched
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    return defer_until(window, now, _sched.automation_timezone_for(getattr(automation, "owner", None)))


def describe_window(value) -> str:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return ""
    if not isinstance(value, dict) or not value.get("from"):
        return ""
    days = value.get("days") or list(range(7))
    when = "every day" if len(days) == 7 else ("weekdays" if days == [0, 1, 2, 3, 4]
                                                else ", ".join(DAY_NAMES[d] for d in days))
    return f"Only between {value['from']} and {value['to']}, {when} (outside it: runs when the window opens)"


_UNIT = {"m": 1, "h": 60, "d": 1440}


def offset_max(event: Optional[str]) -> int:
    return int((EVENTS.get(event or "") or {}).get("offset_max") or AUTOMATION_CALENDAR_OFFSET_MAX_MINUTES)


def normalise_offset(value, trigger_type: Optional[str], event: Optional[str]) -> Optional[int]:
    """Minutes (negative = before) for calendar / dated events; None for other triggers.

    Text may carry a unit (``-30d``, ``2h``, ``45m``): starters fill offsets from a days answer."""
    if (trigger_type or "schedule") != "event" or event not in CALENDAR_EVENTS:
        if value not in (None, "", 0):
            raise ValueError("trigger_offset works only with the " + ", ".join(CALENDAR_EVENTS) + " events")
        return None
    if value in (None, ""):
        return 0
    if isinstance(value, str):
        m = re.fullmatch(r"\s*([-+]?\d+)\s*([mhd]?)\s*", value.lower())
        if m:
            value = int(m.group(1)) * _UNIT[m.group(2) or "m"]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
        raise ValueError("trigger_offset must be whole minutes (negative = before)")
    value = int(value)
    top = offset_max(event)
    if abs(value) > top:
        raise ValueError(f"trigger_offset is at most {top} minutes ({top // 1440} days) either way for {event}")
    return value


def _span(n: int, event: Optional[str]) -> str:
    if event in DATE_EVENTS and n % 1440 == 0:
        return f"{n // 1440} day{'s' if n != 1440 else ''}"
    if event in DATE_EVENTS and n % 60 == 0:
        return f"{n // 60} h"
    return f"{n} min"


def describe_offset(offset, event: Optional[str]) -> str:
    if event not in CALENDAR_EVENTS:
        return ""
    n = int(offset or 0)
    if n == 0:
        return f"When {_ANCHOR[event]}"
    return f"{_span(abs(n), event)} {'before' if n < 0 else 'after'} {_ANCHOR[event]}"


def watched_event(expect) -> Optional[str]:
    if isinstance(expect, str):
        try:
            expect = json.loads(expect)
        except ValueError:
            return None
    return str(expect.get("watch") or "") or None if isinstance(expect, dict) else None


def watchable_events() -> list:
    """Events an expectation may watch: plain events (not dated / calendar ones, not itself)."""
    return [k for k, v in EVENTS.items() if not v.get("offset") and not v.get("expect") and not v.get("folder")]


def normalise_expect(value, trigger_type: Optional[str], event: Optional[str]) -> Optional[dict]:
    """Checked expectation for event_missing, else None. ValueError naming the problem.

    ``{"watch": event, "every": "day"|"week"|"month", "at": "HH:MM", "day": weekday 0..6 | month day 1..31}``
    or ``{"watch": event, "every": "hours", "hours": N}`` (N hours since the last matching one)."""
    if (trigger_type or "schedule") != "event" or event != EXPECT_EVENT:
        if value not in (None, "", {}):
            raise ValueError("trigger_expect works only with the event_missing event")
        return None
    example = ('{"watch": "email_received", "every": "month", "day": 28, "at": "09:00"} or '
               '{"watch": "webhook_received", "every": "hours", "hours": 24}')
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = None
    if not isinstance(value, dict) or not value:
        raise ValueError(f"event_missing needs trigger_expect, e.g. {example}")
    extra = sorted(set(value) - {"watch", "every", "at", "day", "hours"})
    if extra:
        raise ValueError(f"trigger_expect takes only watch, every, at, day, hours (got {', '.join(extra)})")
    watch = str(value.get("watch") or "").strip()
    if watch not in watchable_events():
        raise ValueError(f"trigger_expect.watch must be one of {', '.join(watchable_events())}")
    every = str(value.get("every") or "").strip().lower()
    if every not in AUTOMATION_EXPECT_EVERY:
        raise ValueError(f"trigger_expect.every must be one of {', '.join(AUTOMATION_EXPECT_EVERY)}")

    def whole(key, lo, hi):
        v = value.get(key)
        if isinstance(v, str) and v.strip().isdigit():
            v = int(v)
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            raise ValueError(f"trigger_expect.{key} must be a whole number {lo}..{hi}")
        return v
    if every == "hours":
        return {"watch": watch, "every": "hours", "hours": whole("hours", 1, AUTOMATION_EXPECT_HOURS_MAX)}
    out = {"watch": watch, "every": every, "at": _clock(value.get("at") or "09:00", "at", "trigger_expect")}
    if every == "week":
        out["day"] = whole("day", 0, 6)
    elif every == "month":
        out["day"] = whole("day", 1, 31)
    return out


def describe_expect(expect) -> str:
    """'Expects Email received by 09:00 on day 28 of each month' ('' for none)."""
    if isinstance(expect, str):
        try:
            expect = json.loads(expect)
        except ValueError:
            return ""
    if not isinstance(expect, dict) or not expect.get("watch"):
        return ""
    what = str(expect["watch"]).replace("_", " ")
    what = what[:1].upper() + what[1:]
    every = expect.get("every")
    if every == "hours":
        return f"Expects {what} at least every {expect.get('hours')} h (fires once per silent stretch)"
    when = {"day": "each day",
            "week": f"each {('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')[int(expect.get('day') or 0) % 7]}",
            "month": f"on day {expect.get('day')} of each month"}.get(every, "")
    return f"Expects {what} by {expect.get('at')} {when} (fires once per missed period)"


_OLD_KEYS = {"from_contains": ("from", "contains"), "subject_contains": ("subject", "contains"),
             "list": ("list", "equals"), "tag": ("tags", "equals"), "title_contains": ("title", "contains"),
             "column": ("column", "equals")}


def convert_stored_filters(db) -> int:
    """Rewrite stored old-style filters ({from_contains: ...}) as conditions. Caller commits."""
    from core.database import Automation
    n = 0
    for row in db.query(Automation).filter(Automation.event_filter.isnot(None)).all():
        try:
            value = json.loads(row.event_filter)
        except (TypeError, ValueError):
            row.event_filter = None
            n += 1
            continue
        if not isinstance(value, dict) or "conditions" in value:
            continue
        conds = [{"field": _OLD_KEYS[k][0], "op": _OLD_KEYS[k][1], "value": str(v).lstrip("#").strip()}
                 for k, v in value.items() if k in _OLD_KEYS and str(v or "").strip()]
        row.event_filter = json.dumps({"match": "all", "conditions": conds}, ensure_ascii=False) if conds else None
        n += 1
    return n

