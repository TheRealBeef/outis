"""TickTick <-> local Tasks field mapping (no I/O)."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from src.constants import (
    OUTIS_BLOCK_HASH_CHARS, OUTIS_BLOCK_INFO, OUTIS_BLOCK_MAX_BYTES, OUTIS_BLOCK_VERSION,
    TICKTICK_CLEAR_DATE_WINDOW_HOURS,
)
from core.jsonutil import loads_or

TASK_FIELDS = (
    "title", "content", "desc", "kind", "start_at", "due_at", "all_day", "timezone", "rrule",
    "repeat_from", "reminders", "priority", "tags", "status", "completed_at", "sort_order",
    "checklist", "parent_remote_id", "column_remote_id", "assignee", "list_remote_id",
)


def _fields():
    from src.tasks import fields
    return fields


_EPOCH = datetime(1970, 1, 1)


def parse_date(value: Any) -> datetime | None:
    """TickTick date -> naive UTC (None if empty/bad or the 1970 no-date value)."""
    parsed = _parse_date(value)
    return None if is_clear_date(parsed) else parsed


def is_clear_date(value: Any) -> bool:
    """Naive UTC date that is really the 1970 no-date value (any zone's shift of it)."""
    return isinstance(value, datetime) and abs(value - _EPOCH) <= timedelta(hours=TICKTICK_CLEAR_DATE_WINDOW_HOURS)


def date_problem(fields: dict) -> str | None:
    """A local date TickTick would misread (1970 = its no-date value, years outside
    ``TASK_DATE_YEARS`` = a typo, unreadable text) -> reason; None = fine to send."""
    from src.constants import TASK_DATE_YEARS
    for key, label in (("start_at", "start"), ("due_at", "due")):
        value = fields.get(key)
        if value in (None, ""):
            continue
        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                return f"unreadable {label} date '{value}'"
        if not isinstance(value, datetime):
            return f"unreadable {label} date"
        if is_clear_date(value.replace(tzinfo=None)):
            return f"{label} date {value:%Y-%m-%d} reads as 'no date' at TickTick"
        if not TASK_DATE_YEARS[0] <= value.year <= TASK_DATE_YEARS[1]:
            return f"{label} date {value:%Y-%m-%d} is outside {TASK_DATE_YEARS[0]}-{TASK_DATE_YEARS[1]}"
    return None


def has_clear_date(remote: dict) -> bool:
    """TickTick task holding the 1970 no-date value: needs a push without it."""
    return any(is_clear_date(_parse_date(remote.get(k))) for k in ("startDate", "dueDate") if remote.get(k))


def _parse_date(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(text, fmt).astimezone(timezone.utc).replace(tzinfo=None)
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def format_date(value: datetime | None) -> str | None:
    """Naive UTC -> TickTick date string."""
    if value is None:
        return None
    return value.strftime("%Y-%m-%dT%H:%M:%S.000+0000")


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def checklist_from_remote(items: Any) -> list[dict]:
    out = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        out.append({
            "id": item.get("id") or "",
            "title": item.get("title") or "",
            "done": item.get("status") == 1,
            "start_at": _iso(parse_date(item.get("startDate"))),
            "all_day": bool(item.get("isAllDay")),
            "completed_at": _iso(parse_date(item.get("completedTime"))),
            "sort_order": int(item.get("sortOrder") or 0),
        })
    return out


def checklist_to_remote(items: list[dict]) -> list[dict]:
    out = []
    for item in items or []:
        row = {"title": item.get("title") or "", "status": 1 if item.get("done") else 0,
               "sortOrder": int(item.get("sort_order") or 0), "isAllDay": bool(item.get("all_day"))}
        if item.get("id"):
            row["id"] = item["id"]
        if item.get("start_at"):
            row["startDate"] = format_date(datetime.fromisoformat(item["start_at"]))
        out.append(row)
    return out


# ── ```outis notes block  ── One fenced block, info string ``outis``, at the end of a task's TickTick notes:
# one line of compact JSON {v, id, k, refs..., h}. Rendered on push, stripped on pull: local ``content`` and
# merge snapshots never hold it.
_FENCE = r"(?:\\?`){3}"
_OPEN = re.compile(r"(?:^|\n)[ \t]*" + _FENCE + r"[ \t]*" + re.escape(OUTIS_BLOCK_INFO) + r"[ \t]*\r?\n")
_CLOSE = re.compile(r"\r?\n[ \t]*" + _FENCE + r"[ \t]*\Z")
BLOCK_NAME_KEYS = ("n", "p")


def split_block(content: Any) -> tuple[str, str | None]:
    """(free text, raw block JSON or None): the last ```outis fence ending the notes (trailing space allowed;
    \\r\\n, NBSP and escaped backticks tolerated). A fence elsewhere is the user's text."""
    text = str(content or "")
    body = text.rstrip()
    opens = list(_OPEN.finditer(body))
    if not opens:
        return text, None
    head = opens[-1]
    rest = body[head.end():]
    close = _CLOSE.search(rest)
    if close is None or "\n" in rest[:close.start()].strip():
        return text, None
    raw = rest[:close.start()].replace("\u00a0", " ").strip()
    return body[:head.start()].rstrip(), raw


def _canonical(meta: dict) -> str:
    return json.dumps({k: v for k, v in meta.items() if k != "h"}, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def block_hash(meta: dict) -> str:
    return hashlib.sha1(_canonical(meta).encode("utf-8")).hexdigest()[:OUTIS_BLOCK_HASH_CHARS]


def parse_block(raw: Any) -> dict | None:
    """Block JSON -> dict (v, id, ...), None when unreadable."""
    try:
        meta = json.loads(str(raw or ""))
    except ValueError:
        return None
    if not isinstance(meta, dict) or not isinstance(meta.get("v"), int) or not str(meta.get("id") or ""):
        return None
    return meta


def block_state(raw: str | None, task_id: str) -> str:
    """missing | edited (unreadable / hash off) | newer (a later format: keep verbatim) | foreign (another
    task's id: a duplicate or a paste) | ok."""
    if raw is None:
        return "missing"
    meta = parse_block(raw)
    if meta is None:
        return "edited"
    if meta["v"] > OUTIS_BLOCK_VERSION:
        return "newer"
    if str(meta["id"]) != str(task_id):
        return "foreign"
    return "ok" if meta.get("h") == block_hash(meta) else "edited"


def render_block(meta: dict) -> str:
    """{id, k, refs...} -> the fenced block text (``_`` keys are local only; over the cap, names go first)."""
    out = {"v": OUTIS_BLOCK_VERSION, **{k: v for k, v in meta.items() if not str(k).startswith("_") and k != "h"}}

    def size(m):
        return len(_canonical(m).encode("utf-8")) + 20
    if size(out) > OUTIS_BLOCK_MAX_BYTES:
        out = {k: v for k, v in out.items() if k not in BLOCK_NAME_KEYS}
    if size(out) > OUTIS_BLOCK_MAX_BYTES:
        out = {k: out[k] for k in ("v", "id", "k") if k in out}
    lead = ("v", "id", "k")
    out = {**{k: out[k] for k in lead if k in out}, **{k: out[k] for k in sorted(out) if k not in lead}}
    out["h"] = block_hash(out)
    return fence(json.dumps(out, separators=(",", ":"), ensure_ascii=False))


def fence(raw: str) -> str:
    return f"```{OUTIS_BLOCK_INFO}\n{raw}\n```"


def with_block(content: Any, block: str | None) -> str:
    free = str(content or "")
    if not block:
        return free
    return f"{free.rstrip()}\n\n{block}" if free.strip() else block


def raw_of(block: str | None) -> str | None:
    """The JSON line of a rendered block."""
    return split_block(block)[1] if block else None


def task_from_remote(remote: dict) -> dict:
    """Remote task JSON -> TASK_FIELDS dict (``content`` without the ```outis block; ``_block`` = its raw JSON)."""
    status = remote.get("status")
    start, due = parse_date(remote.get("startDate")), parse_date(remote.get("dueDate"))
    free, block = split_block(remote.get("content") or "")
    return {
        "_block": block,
        "title": remote.get("title") or "",
        "content": free,
        "desc": remote.get("desc") or "",
        "kind": str(remote.get("kind") or "TEXT").lower(),
        "start_at": None if start == due else start,
        "due_at": due,
        "all_day": bool(remote.get("isAllDay")),
        "timezone": remote.get("timeZone") or None,
        "rrule": remote.get("repeatFlag") or None,
        "repeat_from": (str(remote["repeatFrom"]) if remote.get("repeatFrom") not in (None, "") else None),
        "reminders": [r for r in (remote.get("reminders") or []) if isinstance(r, str)],
        "priority": int(remote.get("priority") or 0),
        "tags": sorted(str(t) for t in (remote.get("tags") or [])),
        "status": int(status) if isinstance(status, int) else _fields().STATUS_OPEN,
        "completed_at": parse_date(remote.get("completedTime")),
        "sort_order": int(remote.get("sortOrder") or 0),
        "checklist": checklist_from_remote(remote.get("items")),
        "parent_remote_id": remote.get("parentId") or None,
        "column_remote_id": remote.get("columnId") or None,
        "assignee": remote.get("assigneeUsername") or None,
        "list_remote_id": remote.get("projectId") or None,
    }


def snapshot(fields: dict) -> dict:
    """Comparable JSON-safe TASK_FIELDS form."""
    out = {}
    for key in TASK_FIELDS:
        value = fields.get(key)
        if isinstance(value, datetime):
            value = value.isoformat()
        out[key] = value
    return out


def local_fields(item) -> dict:
    """TaskItem row -> TASK_FIELDS dict; caller sets remote-id keys."""
    return {
        "title": item.title or "",
        "content": item.content or "",
        "desc": item.desc or "",
        "kind": item.kind or "text",
        "start_at": item.start_at,
        "due_at": item.due_at,
        "all_day": bool(item.all_day),
        "timezone": item.timezone or None,
        "rrule": item.rrule or None,
        "repeat_from": item.repeat_from or None,
        "reminders": loads_or(item.reminders, []),
        "priority": int(item.priority or 0),
        "tags": sorted(loads_or(item.tags, [])),
        "status": int(item.status or 0),
        "completed_at": item.completed_at,
        "sort_order": int(item.sort_order or 0),
        "checklist": loads_or(item.checklist, []),
        "parent_remote_id": getattr(item, "_parent_remote_id", None),
        "column_remote_id": getattr(item, "_column_remote_id", None),
        "assignee": item.assignee or None,
        "list_remote_id": getattr(item, "_list_remote_id", None),
    }


def apply_fields(item, fields: dict) -> None:
    """Write TASK_FIELDS onto TaskItem; caller passes local parent_id / column_id / list_id."""
    item.title = fields.get("title") or ""
    item.content = fields.get("content") or ""
    item.desc = fields.get("desc") or ""
    item.kind = fields.get("kind") or "text"
    item.start_at = fields.get("start_at")
    item.due_at = fields.get("due_at")
    item.all_day = bool(fields.get("all_day"))
    item.timezone = fields.get("timezone")
    item.rrule = fields.get("rrule")
    item.repeat_from = fields.get("repeat_from")
    item.reminders = json.dumps(fields.get("reminders") or [])
    item.priority = int(fields.get("priority") or 0)
    item.tags = json.dumps(sorted(fields.get("tags") or []))
    item.status = int(fields.get("status") or 0)
    item.completed_at = fields.get("completed_at")
    item.sort_order = int(fields.get("sort_order") or 0)
    item.checklist = json.dumps(fields.get("checklist") or [])
    item.assignee = fields.get("assignee")


def task_to_remote(fields: dict, *, remote_id: str | None = None) -> dict:
    """TASK_FIELDS -> TickTick create/update payload."""
    payload: dict[str, Any] = {
        "title": fields.get("title") or "",
        "content": with_block(fields.get("content") or "", fields.get("_block")),
        "kind": str(fields.get("kind") or "text").upper(),
        "isAllDay": bool(fields.get("all_day")),
        "priority": int(fields.get("priority") or 0),
        "tags": list(fields.get("tags") or []),
        "reminders": list(fields.get("reminders") or []),
        "sortOrder": int(fields.get("sort_order") or 0),
    }
    if remote_id:
        payload["id"] = remote_id
    if fields.get("list_remote_id"):
        payload["projectId"] = fields["list_remote_id"]
    if fields.get("desc"):
        payload["desc"] = fields["desc"]
    dates = {}
    for key in ("start_at", "due_at"):
        value = fields.get(key)
        dates[key] = datetime.fromisoformat(value) if isinstance(value, str) else value
    # one date: both fields carry it. Undated: create leaves both out (TickTick's own undated form), update
    # clears them with null; never the 1970 value (TickTick keeps it as a real date)
    start = dates["start_at"] or dates["due_at"]
    due = dates["due_at"] or dates["start_at"]
    if start or remote_id:
        payload["startDate"] = format_date(start) if start else None
        payload["dueDate"] = format_date(due) if due else None
    if fields.get("timezone"):
        payload["timeZone"] = fields["timezone"]
    payload["repeatFlag"] = fields.get("rrule") or ""
    if fields.get("repeat_from") not in (None, ""):
        payload["repeatFrom"] = str(fields["repeat_from"])
    if fields.get("kind") == "checklist" or fields.get("checklist"):
        payload["items"] = checklist_to_remote(fields.get("checklist") or [])
    payload["parentId"] = fields.get("parent_remote_id") or ""
    if fields.get("column_remote_id"):
        payload["columnId"] = fields["column_remote_id"]
    return payload


def list_from_remote(project: dict) -> dict:
    return {
        "name": project.get("name") or "",
        "color": _fields().clean_color(project.get("color")),
        "kind": "note" if str(project.get("kind") or "").upper() == "NOTE" else "task",
        "folder_remote_id": project.get("groupId") or None,
        "view_mode": project.get("viewMode") or None,
        "sort_order": int(project.get("sortOrder") or 0),
        "closed": bool(project.get("closed")),
        "permission": project.get("permission") or None,
    }
