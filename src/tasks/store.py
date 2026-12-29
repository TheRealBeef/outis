"""Tasks store reads (TickTick mirror)."""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from src.tasks.fields import PRIORITIES, clean_color, mirrored, pushes
from core.jsonutil import loads_or

VIEWS = ("today", "tomorrow", "upcoming", "overdue", "inbox", "all", "completed", "list", "notes", "unscheduled",
         "wont_do")


def _zone(name: str | None, fallback: tzinfo) -> tzinfo:
    if name:
        try:
            return ZoneInfo(name)
        except Exception:
            pass
    return fallback


def anchor(item) -> datetime | None:
    """UTC moment placing task on a day (due, else start)."""
    return item.due_at or item.start_at


def is_calendar_entry(item) -> bool:
    """Calendar occasion (timed span or yearly all-day); passing day not late."""
    start, due = getattr(item, "start_at", None), getattr(item, "due_at", None)
    if not item.all_day and start is not None and due is not None and start < due:
        return True
    rule = str(getattr(item, "rrule", "") or "").upper()
    return bool(item.all_day) and "FREQ=YEARLY" in rule


def is_late(item, day: date | None, today: date) -> bool:
    """Open task whose day has passed, planned time spans included; birthdays and other yearly days are not."""
    if day is None or day >= today:
        return False
    return not (item.all_day and is_calendar_entry(item))


def day_of(moment: datetime, *, all_day: bool, tz_name: str | None, viewer_tz: tzinfo) -> date:
    """Calendar day of UTC moment: all-day by task tz, timed by viewer tz."""
    tz = _zone(tz_name, viewer_tz) if all_day else viewer_tz
    return moment.replace(tzinfo=timezone.utc).astimezone(tz).date()


def local_day(item, viewer_tz: tzinfo) -> date | None:
    moment = anchor(item)
    if moment is None:
        return None
    return day_of(moment, all_day=bool(item.all_day), tz_name=item.timezone, viewer_tz=viewer_tz)


def _iso(value: datetime | None) -> str | None:
    from core.database import utc_iso
    return utc_iso(value)


def task_owner(owner: str | None) -> str:
    """Other store's owner -> Tasks owner ("" single-user)."""
    from src.tasks.routes.calendar import FALLBACK_OWNER
    return "" if not owner or owner == FALLBACK_OWNER else owner


def span_minutes(item) -> int | None:
    """Timed task length (start..due) in minutes, else None."""
    if item.all_day or not (item.start_at and item.due_at) or item.due_at <= item.start_at:
        return None
    return int((item.due_at - item.start_at).total_seconds() // 60)


def source_of(item, lst) -> str:
    """One source per task: wiki | timeline | mirrored | outis (Outis-only) | ticktick (synced list)."""
    if wiki_ref(item):
        return "wiki"
    if timeline_ref(item):
        return "timeline"
    if mirrored(item, lst):
        return "mirrored"
    return "ticktick" if pushes(item, lst) else "outis"


def due_bucket(item, today: date, viewer_tz: tzinfo) -> str:
    """Overdue | today | tomorrow | week (2-6 days) | later | none (board lanes, saved filters)."""
    day = local_day(item, viewer_tz)
    if day is None:
        return "none"
    if day < today:
        return "overdue"
    delta = (day - today).days
    return "today" if delta == 0 else "tomorrow" if delta == 1 else "week" if delta < 7 else "later"


def item_dict(item, lists_by_id: dict | None = None, *, viewer_tz: tzinfo = timezone.utc) -> dict:
    lst = (lists_by_id or {}).get(item.list_id)
    day = local_day(item, viewer_tz)
    start_day = day_of(item.start_at, all_day=bool(item.all_day), tz_name=item.timezone, viewer_tz=viewer_tz) \
        if item.start_at else None
    return {
        "id": item.id,
        "list_id": item.list_id,
        "list": lst.name if lst is not None else None,
        "parent_id": item.parent_id,
        "column_id": item.column_id,
        "kind": item.kind,
        "title": item.title,
        "content": item.content or "",
        "start": _iso(item.start_at),
        "due": _iso(item.due_at),
        "day": day.isoformat() if day else None,
        "start_day": start_day.isoformat() if start_day else None,
        "duration_minutes": span_minutes(item),
        "all_day": bool(item.all_day),
        "timezone": item.timezone,
        "repeat": item.rrule or None,
        "repeat_from": item.repeat_from,
        "reminders": loads_or(item.reminders, []),
        "priority": PRIORITIES.get(int(item.priority or 0), "none"),
        "tags": loads_or(item.tags, []),
        "status": {0: "open", 2: "done", -1: "abandoned"}.get(int(item.status or 0), "open"),
        "completed_at": _iso(item.completed_at),
        "checklist": loads_or(item.checklist, []),
        "sort_order": int(item.sort_order or 0),
        "sync_pending": item.sync_pending,
        "sync_error": item.sync_error,
        "conflict": json.loads(item.conflict) if item.conflict else None,
        "wiki": wiki_ref(item),
        "mirror": getattr(item, "mirror", None),
        "mirror_list": getattr(item, "mirror_list", None),
        "mirrored": mirrored(item, lst),
        "in_ticktick": pushes(item, lst),
        "source": source_of(item, lst),
        "timeline": timeline_ref(item),
        # Outis-only data (pinned never synced; project / blockers / estimate ride as ids in the block)
        "pinned": bool(getattr(item, "pinned_at", None)),
        "created_at": _iso(getattr(item, "created_at", None)),
        **_meta_fields(item),
    }


def _meta_fields(item) -> dict:
    from src.tasks.write import task_meta
    meta = task_meta(item)
    return {"project_id": meta["project"], "blocked_by": meta["blocked_by"], "estimate_minutes": meta["estimate"]}


def annotate(db, owner: str, dicts: list[dict]) -> list[dict]:
    """``blockers`` [{id, title, open}], ``project`` {id, name}, ``section`` (name) and ``attachments`` [{id, kind,
    ref, title}] for serialized tasks (one query each)."""
    from core.database import Project, TaskColumn, TaskItem
    dep_ids = {d for x in dicts for d in (x.get("blocked_by") or [])}
    pj_ids = {x["project_id"] for x in dicts if x.get("project_id")}
    deps = {}
    if dep_ids:
        deps = {r.id: r for r in db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.id.in_(dep_ids)).all()}
    projects = {}
    if pj_ids:
        projects = {p.id: p for p in db.query(Project).filter(Project.id.in_(pj_ids)).all()
                    if (p.owner or "") == (owner or "") and p.status != "trashed"}
    col_ids = {x["column_id"] for x in dicts if x.get("column_id")}
    cols = {c.id: c.name for c in db.query(TaskColumn).filter(TaskColumn.owner == owner, TaskColumn.id.in_(col_ids)).all()
            if c.sync_pending != "delete"} if col_ids else {}
    from src.tasks.attachments import for_items
    links = for_items(db, owner, [x.get("id") for x in dicts])
    for x in dicts:
        x["attachments"] = links.get(x.get("id"), [])
        x["section"] = cols.get(x.get("column_id") or "")
        x["blockers"] = [{"id": d, "title": deps[d].title, "open": int(deps[d].status or 0) == 0}
                         for d in (x.get("blocked_by") or []) if d in deps and deps[d].deleted_at is None]
        pj = projects.get(x.get("project_id") or "")
        x["project"] = {"id": pj.id, "name": pj.name} if pj is not None else None
    return dicts


def wiki_ref(item) -> dict | None:
    """{path, block} of the wiki line a task was scheduled from (src/vault/open_items_links.py)."""
    link = loads_or(getattr(item, "wiki_link", None), {}) or {}
    if not link.get("block") or link.get("off"):
        return None
    return {"path": link.get("path") or "", "block": link["block"]}


def timeline_ref(item) -> dict | None:
    """{id, subject, when} of the Timeline entry a task was scheduled from (src/timeline/task_links.py)."""
    link = loads_or(getattr(item, "timeline_link", None), {}) or {}
    if not link.get("tl"):
        return None
    return {"id": link["tl"], "subject": link.get("subject") or None, "when": link.get("when") or None}


def list_dict(lst, *, open_count: int = 0) -> dict:
    return {
        "id": lst.id, "name": lst.name, "color": clean_color(lst.color), "icon": getattr(lst, "icon", None),
        "kind": lst.kind, "folder_id": lst.folder_id,
        "view_mode": lst.view_mode, "sort_order": int(lst.sort_order or 0), "closed": bool(lst.closed),
        "is_inbox": bool(lst.is_inbox), "open_count": open_count,
        "local_only": bool(getattr(lst, "local_only", False)),  # Never synced to TickTick
    }


def load_lists(db, owner: str, *, include_closed: bool = False) -> list:
    from core.database import TaskList
    q = db.query(TaskList).filter(TaskList.owner == owner, TaskList.deleted_at.is_(None))
    rows = q.all()
    if not include_closed:
        rows = [l for l in rows if not l.closed]
    return sorted(rows, key=lambda l: (not l.is_inbox, int(l.sort_order or 0), (l.name or "").lower()))


def ensure_inbox(db, owner: str):
    """User's inbox list; made locally before first sync."""
    from core.database import TaskList
    import uuid
    inbox = db.query(TaskList).filter(TaskList.owner == owner, TaskList.is_inbox.is_(True),
                                      TaskList.deleted_at.is_(None)).first()
    if inbox is None:
        inbox = TaskList(id=uuid.uuid4().hex, owner=owner, name="Inbox", kind="task", is_inbox=True,
                         sort_order=-1)
        db.add(inbox)
        db.flush()
    return inbox


def ensure_local_list(db, owner: str, name: str):
    """The Outis-only list ``name`` (TASK_LIST_WIKI / TASK_LIST_TIMELINE), made on first use."""
    from core.database import TaskList
    import uuid
    row = (db.query(TaskList).filter(TaskList.owner == owner, TaskList.name == name, TaskList.local_only.is_(True),
                                     TaskList.deleted_at.is_(None)).first())
    if row is None:
        row = TaskList(id=uuid.uuid4().hex, owner=owner, name=name, kind="task", local_only=True)
        db.add(row)
        db.flush()
    elif row.closed:
        row.closed = False
    return row


def find_list(db, owner: str, name_or_id: str | None):
    """List by id, exact name, then case-insensitive prefix; inbox for empty."""
    if not name_or_id or str(name_or_id).strip().lower() in ("inbox", ""):
        return ensure_inbox(db, owner)
    lists = load_lists(db, owner, include_closed=True)
    key = str(name_or_id).strip()
    for l in lists:
        if l.id == key or l.name == key:
            return l
    low = key.lower()
    matches = [l for l in lists if (l.name or "").lower() == low] or \
              [l for l in lists if (l.name or "").lower().startswith(low)]
    return matches[0] if len(matches) == 1 else None


def query_items(db, owner: str, view: str = "today", *, list_id: str | None = None, days: int = 7,
                viewer_tz: tzinfo = timezone.utc, now: datetime | None = None,
                search: str | None = None, tag: str | None = None, limit: int | None = 500) -> list:
    from core.database import TaskItem, TaskList
    view = view if view in VIEWS else "today"
    q = db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.deleted_at.is_(None),
                                  TaskItem.draft_at.is_(None))
    if view == "completed":
        q = q.filter(TaskItem.status != 0)
    elif view == "wont_do":
        q = q.filter(TaskItem.status == -1)
    else:
        q = q.filter(TaskItem.status == 0)
    if list_id:
        q = q.filter(TaskItem.list_id == list_id)
    rows = q.all()
    if view == "notes":
        rows = [r for r in rows if r.kind == "note"]
    elif view != "list":
        rows = [r for r in rows if r.kind != "note"]
    if search:
        low = search.lower()
        rows = [r for r in rows if low in (r.title or "").lower() or low in (r.content or "").lower()]
    if tag:
        want = str(tag).lstrip("#").strip().lower()
        rows = [r for r in rows if want in (str(t).lower() for t in loads_or(r.tags, []))]
    today = (now or datetime.now(timezone.utc)).astimezone(viewer_tz).date()
    if view == "inbox":
        inbox_ids = {l.id for l in db.query(TaskList).filter(TaskList.owner == owner, TaskList.is_inbox).all()}
        rows = [r for r in rows if r.list_id in inbox_ids]
    elif view == "unscheduled":
        rows = [r for r in rows if anchor(r) is None]
    elif view in ("today", "tomorrow", "upcoming", "overdue"):
        start = today + timedelta(days=1) if view == "tomorrow" else today
        end = {"today": today, "tomorrow": today + timedelta(days=1),
               "upcoming": today + timedelta(days=max(1, days) - 1)}.get(view)
        kept = []
        for r in rows:
            day = local_day(r, viewer_tz)
            if day is None:
                continue
            first = day
            if r.start_at is not None:
                first = min(day, day_of(r.start_at, all_day=bool(r.all_day), tz_name=r.timezone,
                                        viewer_tz=viewer_tz))
                if not r.all_day and r.due_at is not None and r.due_at > r.start_at:
                    day = max(first, day_of(r.due_at - timedelta(seconds=1), all_day=False,
                                            tz_name=r.timezone, viewer_tz=viewer_tz))
            late = is_late(r, day, today)
            if view == "overdue":
                if late:
                    kept.append(r)
            elif view == "today":
                if late or first <= today <= day:
                    kept.append(r)
            elif first <= end and day >= start:
                kept.append(r)
        rows = kept
    if view in ("completed", "wont_do"):
        rows.sort(key=lambda r: r.completed_at or datetime.min, reverse=True)
    else:
        rows.sort(key=lambda r: (getattr(r, "pinned_at", None) is None,
                                 anchor(r) is None, r.start_at or anchor(r) or datetime.max,
                                 -int(r.priority or 0), int(r.sort_order or 0)))
    return rows if limit is None else rows[:limit]


def open_counts(db, owner: str) -> dict[str, int]:
    from core.database import TaskItem
    counts: dict[str, int] = {}
    for (list_id,) in db.query(TaskItem.list_id).filter(
            TaskItem.owner == owner, TaskItem.status == 0, TaskItem.deleted_at.is_(None),
            TaskItem.draft_at.is_(None)).all():
        counts[list_id] = counts.get(list_id, 0) + 1
    return counts


def list_delete_info(db, owner: str, list_id: str) -> dict | None:
    """What list delete takes along (confirm counts); None if not owner's."""
    from core.database import TaskItem, TaskList
    lst = db.get(TaskList, list_id)
    if lst is None or lst.owner != owner or lst.deleted_at is not None:
        return None
    rows = db.query(TaskItem.status, TaskItem.kind).filter(
        TaskItem.owner == owner, TaskItem.list_id == list_id, TaskItem.deleted_at.is_(None),
        TaskItem.draft_at.is_(None)).all()
    notes = sum(1 for _status, kind in rows if kind == "note")
    open_ = sum(1 for status, kind in rows if kind != "note" and int(status or 0) == 0)
    return {"id": lst.id, "name": lst.name, "tasks": len(rows) - notes, "open": open_,
            "done": len(rows) - notes - open_, "notes": notes, "synced": bool(lst.remote_id),
            "is_inbox": bool(lst.is_inbox)}


def lists_by_id(db, owner: str) -> dict:
    return {l.id: l for l in load_lists(db, owner, include_closed=True)}


def serialize(items: Iterable, lists: dict, viewer_tz: tzinfo) -> list[dict]:
    return [item_dict(i, lists, viewer_tz=viewer_tz) for i in items]


def day_bounds(day: date, tz: tzinfo) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tz).astimezone(timezone.utc).replace(tzinfo=None)
    return start, start + timedelta(days=1)


# ── calendar feed ─────────────────────────────────────────────────────────

CALENDAR_MAX_OCCURRENCES = 400
CALENDAR_MAX_EVENTS = 3000
_SUB_DAILY_FREQS = (4, 5, 6)


def _occurrences(item, start: datetime, end: datetime, viewer_tz: tzinfo) -> list[datetime]:
    """UTC anchors of ``item`` in [start, end); repeats expanded in task tz."""
    base = anchor(item)
    if base is None:
        return []
    if not item.rrule:
        return [base] if start <= base < end else []
    from dateutil.rrule import rrulestr
    from src.tasks.fields import rule_for_dateutil, rule_never_occurs
    tz = _zone(item.timezone, viewer_tz)
    local_start = base.replace(tzinfo=timezone.utc).astimezone(tz)
    rule_text = rule_for_dateutil(item.rrule)
    try:
        rule = rrulestr(rule_text, dtstart=local_start) if rule_text else None
    except Exception:
        rule = None
    if rule is None or getattr(rule, "_freq", None) in _SUB_DAILY_FREQS:
        return [base] if start <= base < end else []
    if rule_never_occurs(rule_text, local_start):
        # dateutil would search to year 9999 every load.
        return [base] if start <= base < end else []
    window_start = start.replace(tzinfo=timezone.utc).astimezone(tz)
    window_end = end.replace(tzinfo=timezone.utc).astimezone(tz)
    out = []
    for moment in rule.xafter(window_start, inc=True):
        if moment > window_end:
            break
        out.append(moment.astimezone(timezone.utc).replace(tzinfo=None))
        if len(out) >= CALENDAR_MAX_OCCURRENCES:
            break
    return out


def calendar_feed(db, owner: str, start: datetime, end: datetime, *, viewer_tz: tzinfo = timezone.utc,
                  include_done: bool = True) -> list[dict]:
    """Dated tasks as calendar entries in naive-UTC [start, end); open repeats expanded."""
    from core.database import TaskItem
    q = db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.deleted_at.is_(None),
                                  TaskItem.kind != "note", TaskItem.draft_at.is_(None))
    if not include_done:
        q = q.filter(TaskItem.status == 0)
    lists = lists_by_id(db, owner)
    out = []
    for item in q.all():
        if anchor(item) is None:
            continue
        span = (item.due_at - item.start_at) if (item.start_at and item.due_at and item.due_at > item.start_at) else None
        reach = end + span if span else end
        if int(item.status or 0) != 0:
            moments = [anchor(item)] if start <= anchor(item) < reach else []
        else:
            moments = _occurrences(item, start, reach, viewer_tz)
        if span:
            moments = [m for m in moments if m - span < end]
        lst = lists.get(item.list_id)
        priority = PRIORITIES.get(int(item.priority or 0), "none")
        for moment in moments:
            first = moment == anchor(item)
            begin = (moment - span) if span else moment
            day = day_of(moment, all_day=bool(item.all_day), tz_name=item.timezone, viewer_tz=viewer_tz)
            if item.all_day:
                first_day = day_of(begin, all_day=True, tz_name=item.timezone, viewer_tz=viewer_tz)
                dtstart, dtend = first_day.isoformat(), day.isoformat()
            else:
                dtstart = begin.isoformat() + "Z"
                dtend = moment.isoformat() + "Z"
            out.append({
                "uid": f"todo:{item.id}" + ("" if first else f"::{moment.isoformat()}"),
                "is_todo": True,
                "todo_id": item.id,
                "summary": item.title,
                "dtstart": dtstart,
                "dtend": dtend,
                "all_day": bool(item.all_day),
                "is_utc": not item.all_day,
                "day": day.isoformat(),
                "done": int(item.status or 0) != 0,
                "priority": priority,
                "calendar": "Tasks" + (f" · {lst.name}" if lst is not None else ""),
                "calendar_href": "todos",
                "list": lst.name if lst is not None else None,
                "list_id": item.list_id,
                "color": clean_color(lst.color) if lst is not None else None,
                "is_recurrence": not first,
                "repeat": item.rrule or None,
                "tags": loads_or(item.tags, []),
                "duration_minutes": span_minutes(item),
                "read_only": False,
            })
            if len(out) >= CALENDAR_MAX_EVENTS:
                break
        if len(out) >= CALENDAR_MAX_EVENTS:
            break
    out.sort(key=lambda e: e["dtstart"])
    return out
