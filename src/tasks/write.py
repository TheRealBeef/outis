"""Tasks local edits (TickTick mirror).

Edits mark ``sync_pending``; callers commit, then ``external.changed(owner)`` (outside syncs push).
"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from src.constants import TODO_DRAFT_MAX_AGE_HOURS
from src.tasks.fields import PRIORITY_VALUES, STATUS_ABANDONED, STATUS_DONE, STATUS_OPEN, check_rrule, clean_color
from core.jsonutil import loads_or
from src.tasks import moves as _moves

_moves.install()

EDITABLE = ("title", "content", "desc", "kind", "start_at", "due_at", "all_day", "timezone", "rrule",
            "repeat_from", "reminders", "priority", "tags", "checklist", "parent_id", "column_id", "list_id",
            "sort_order")
KINDS = ("text", "checklist", "note")


class TodoError(ValueError):
    pass


_OWNER_LOCKS: dict[str, threading.Lock] = {}
_OWNER_LOCKS_GUARD = threading.Lock()


def owner_lock(owner: str) -> threading.Lock:
    """Serialize owner's edits with sync DB writes. Hold only around short DB work."""
    with _OWNER_LOCKS_GUARD:
        return _OWNER_LOCKS.setdefault(owner or "", threading.Lock())


def _color(value: Any) -> str | None:
    if value in (None, ""):
        return None
    color = clean_color(value)
    if color is None:
        raise TodoError("color must be a hex colour like #4772fa")
    return color


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _owned(db, model, owner: str, row_id: str):
    row = db.get(model, row_id) if row_id else None
    if row is None or row.owner != owner or getattr(row, "deleted_at", None) is not None:
        return None
    return row


def _owned_column(db, owner: str, column_id: str):
    """pending-delete section counts as gone."""
    from core.database import TaskColumn
    row = _owned(db, TaskColumn, owner, column_id)
    if row is None or row.sync_pending == "delete":
        return None
    return row


def priority_value(value: Any) -> int:
    if value in (None, ""):
        return 0
    if isinstance(value, int) and value in (0, 1, 3, 5):
        return value
    key = str(value).strip().lower()
    if key in PRIORITY_VALUES:
        return PRIORITY_VALUES[key]
    raise TodoError("priority must be none, low, medium or high")


def _clean(changes: dict, db, owner: str) -> dict:
    from core.database import TaskItem, TaskList
    out: dict[str, Any] = {}
    for key, value in changes.items():
        if key not in EDITABLE:
            raise TodoError(f"unknown field: {key}")
        if key == "title":
            value = str(value or "").strip()
            if not value:
                raise TodoError("title is required")
        elif key == "kind":
            value = str(value or "text").lower()
            if value not in KINDS:
                raise TodoError("kind must be text, checklist or note")
        elif key in ("start_at", "due_at"):
            if value is not None and not isinstance(value, datetime):
                raise TodoError(f"{key} must be a datetime")
            if isinstance(value, datetime) and value.tzinfo is not None:
                value = value.astimezone(timezone.utc).replace(tzinfo=None)
        elif key == "priority":
            value = priority_value(value)
        elif key in ("tags", "reminders"):
            value = json.dumps(sorted({str(v).strip() for v in (value or []) if str(v).strip()})
                               if key == "tags" else [str(v) for v in (value or [])])
        elif key == "checklist":
            items = []
            for i, item in enumerate(value or []):
                if isinstance(item, str):
                    item = {"title": item}
                if not isinstance(item, dict) or not str(item.get("title") or "").strip():
                    raise TodoError("checklist items need a title")
                # Refuse bad date/order here, not at push.
                try:
                    sort_order = int(item.get("sort_order") or i)
                except (TypeError, ValueError):
                    raise TodoError("checklist sort_order must be a number") from None
                start_at = item.get("start_at") or None
                if start_at is not None:
                    try:
                        parsed = (start_at if isinstance(start_at, datetime)
                                  else datetime.fromisoformat(str(start_at).strip().replace("Z", "+00:00")))
                    except ValueError:
                        raise TodoError("checklist start_at must be an ISO date-time") from None
                    if parsed.tzinfo is not None:
                        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
                    start_at = parsed.isoformat()
                items.append({"id": item.get("id") or uuid.uuid4().hex[:24], "title": str(item["title"]).strip(),
                              "done": bool(item.get("done")), "sort_order": sort_order,
                              "start_at": start_at, "all_day": bool(item.get("all_day"))})
            value = json.dumps(items)
        elif key == "list_id":
            if _owned(db, TaskList, owner, value) is None:
                raise TodoError("unknown list")
        elif key == "parent_id" and value:
            if _owned(db, TaskItem, owner, value) is None:
                raise TodoError("unknown parent task")
        elif key == "column_id":
            value = value or None
            if value is not None:
                if _owned_column(db, owner, value) is None:
                    raise TodoError("unknown section")
        elif key == "all_day":
            value = bool(value)
        elif key == "rrule":
            try:
                value = check_rrule(value)
            except ValueError as exc:
                raise TodoError(str(exc)) from None
        out[key] = value
    return out


def _mark(row, op: str) -> None:
    # Never-pushed stays create; edits don't undo pending delete. First edit makes "+ New" draft real.
    row.draft_at = None
    if row.sync_pending == "create" or not row.remote_id:
        row.sync_pending = "create"
    elif row.sync_pending != "delete":
        row.sync_pending = op
    row.sync_error = None


def _note_origin(db, row, event: str) -> None:
    """Record automation-run change (own trigger skips)."""
    from src.tasks.events import note_origin
    note_origin(db, row, event)


def create_item(db, owner: str, *, list_id: str, title: str, draft: bool = False, **fields) -> Any:
    """``draft`` = Calendar "+ New" placeholder, unlisted until first edit."""
    from core.database import TaskItem
    clean = _clean({"title": title, "list_id": list_id, **fields}, db, owner)
    row = TaskItem(id=uuid.uuid4().hex, owner=owner, status=STATUS_OPEN, kind=clean.pop("kind", "text"))
    for key, value in clean.items():
        setattr(row, key, value)
    row._moved_to_rule = align_to_rule(row)
    if draft:
        discard_drafts(db, owner, older_than=DRAFT_MAX_AGE)  # left by closed tab / crash
        row.draft_at = _now()
        row.sync_pending = None
    else:
        row.sync_pending = "create"
    if row.parent_id:
        parent = db.get(TaskItem, row.parent_id)
        if parent is not None and parent.draft_at is not None:
            _mark(parent, "update")
    db.add(row)
    if row.due_at is not None:
        _note_origin(db, row, "todo_overdue")
    db.flush()
    return row


def update_item(db, owner: str, item_id: str, changes: dict) -> Any:
    from core.database import TaskItem
    row = _owned(db, TaskItem, owner, item_id)
    if row is None:
        raise TodoError("task not found")
    cleaned = _clean(changes, db, owner)
    if "list_id" in cleaned and cleaned["list_id"] != row.list_id and "column_id" not in cleaned:
        cleaned["column_id"] = None
    for key, value in cleaned.items():
        setattr(row, key, value)
    if row.column_id:
        from core.database import TaskColumn
        column = db.get(TaskColumn, row.column_id)
        if column is None or column.list_id != row.list_id:
            raise TodoError("that section is in another list")
    row._moved_to_rule = False
    if {"start_at", "due_at", "rrule"} & set(cleaned):
        clear_undo(row)  # new schedule: undo would revert this edit
        row._moved_to_rule = align_to_rule(row)
    if "due_at" in cleaned and row.due_at is not None:
        _note_origin(db, row, "todo_overdue")
    _mark(row, "update")
    db.flush()
    return row


def remember_undo(row) -> None:
    row.undo_due_at = row.due_at
    row.undo_start_at = row.start_at
    row.undo_checklist = row.checklist
    row.undo_at = _now()


def clear_undo(row) -> None:
    row.undo_due_at = row.undo_start_at = row.undo_checklist = row.undo_at = None


def has_undo(row) -> bool:
    return bool(getattr(row, "undo_at", None) and row.rrule and (row.undo_due_at or row.undo_start_at))


def next_occurrence_shift(row, *, inclusive: bool = False):
    """Shift of repeating task's dates to next occurrence (None if none); task tz.
    ``inclusive``: first on or after its date.
    """
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    from dateutil.rrule import rrulestr
    base = row.due_at or row.start_at
    if not row.rrule or base is None:
        return None
    from src.settings.user_time import user_timezone
    try:
        tz = ZoneInfo(row.timezone) if row.timezone else user_timezone()
    except Exception:
        tz = user_timezone()
    local = base.replace(tzinfo=timezone.utc).astimezone(tz)
    from src.tasks.fields import rule_for_dateutil
    body = rule_for_dateutil(row.rrule)
    if not body:
        return None
    try:
        rule = rrulestr(body, dtstart=local)
        nxt = rule.after(local, inc=inclusive)
    except Exception:
        return None
    if nxt is None:
        return None
    shift = nxt.astimezone(timezone.utc).replace(tzinfo=None) - base
    return shift if shift > timedelta(0) else None


def align_to_rule(row) -> bool:
    """Move repeating task off non-rule day to first rule day. True if moved."""
    if not row.rrule or not (row.due_at or row.start_at):
        return False
    shift = next_occurrence_shift(row, inclusive=True)
    if shift is None:
        return False
    row.due_at = row.due_at + shift if row.due_at else None
    row.start_at = row.start_at + shift if row.start_at else None
    return True


def count_as_until(row) -> str | None:
    """COUNT=N rule -> UNTIL of last occurrence; None without COUNT."""
    import re
    from zoneinfo import ZoneInfo
    from dateutil.rrule import rrulestr
    from src.tasks.fields import rule_for_dateutil
    text = str(row.rrule or "")
    body = rule_for_dateutil(text)
    base = row.due_at or row.start_at
    found = re.search(r"(?i)(?:^|;|:)COUNT=(\d+)", text)
    if not body or base is None or not found or int(found.group(1)) > 10000:
        return None
    try:
        tz = ZoneInfo(row.timezone) if row.timezone else timezone.utc
    except Exception:
        tz = timezone.utc
    try:
        occurrences = list(rrulestr(body, dtstart=base.replace(tzinfo=timezone.utc).astimezone(tz)))
    except Exception:
        return None
    if not occurrences:
        return None
    until = occurrences[-1].astimezone(timezone.utc).strftime("UNTIL=%Y%m%dT%H%M%SZ")
    return re.sub(r"(?i)COUNT=\d+", until, text, count=1)


def set_done(db, owner: str, item_id: str, done: bool = True, *, roll_forward: bool = False) -> Any:
    """Complete / reopen. ``roll_forward``: completed repeat moves to next occurrence."""
    from core.database import TaskItem
    row = _owned(db, TaskItem, owner, item_id)
    if row is None:
        raise TodoError("task not found")
    row._undone = False
    if not done and has_undo(row):
        row.due_at = row.undo_due_at
        row.start_at = row.undo_start_at
        if row.undo_checklist is not None:
            row.checklist = row.undo_checklist
        clear_undo(row)
        row.status = STATUS_OPEN
        row.completed_at = None
        row._undone = True
        _mark(row, "update")
        db.flush()
        return row
    if done:
        _note_origin(db, row, "todo_completed")
    if done and row.rrule and int(row.status or 0) == STATUS_OPEN and (row.due_at or row.start_at):
        remember_undo(row)
    elif done:
        clear_undo(row)
    if done and roll_forward and int(row.status or 0) == STATUS_OPEN:
        shift = next_occurrence_shift(row)
        if shift is not None:
            until_rule = count_as_until(row)
            if until_rule:
                row.rrule = until_rule
            row.due_at = row.due_at + shift if row.due_at else None
            row.start_at = row.start_at + shift if row.start_at else None
            items = loads_or(row.checklist, [])
            if items:
                for item in items:
                    item["done"] = False
                row.checklist = json.dumps(items)
            _mark(row, "update")
            db.flush()
            return row
    row.status = STATUS_DONE if done else STATUS_OPEN
    row.completed_at = _now() if done else None
    _mark(row, "update")
    db.flush()
    return row


def set_wont_do(db, owner: str, item_id: str, on: bool = True) -> Any:
    """Won't do (status -1) on / off; off reopens. Repeats don't roll forward."""
    from core.database import TaskItem
    row = _owned(db, TaskItem, owner, item_id)
    if row is None:
        raise TodoError("task not found")
    want = STATUS_ABANDONED if on else STATUS_OPEN
    if int(row.status or 0) == want:
        return row
    clear_undo(row)
    row.status = want
    row.completed_at = _now() if on else None
    _mark(row, "update")
    db.flush()
    return row


def reorder_items(db, owner: str, item_ids: list) -> list:
    """Board lane order; given tasks get evenly spaced sort_order in that order."""
    from core.database import TaskItem
    rows = []
    for item_id in item_ids or []:
        row = _owned(db, TaskItem, owner, str(item_id))
        if row is None:
            raise TodoError("task not found")
        if row not in rows:
            rows.append(row)
    for i, row in enumerate(rows):
        value = (i + 1) * ORDER_STEP
        if int(row.sort_order or 0) == value:
            continue
        row.sort_order = value
        _mark(row, "update")
    db.flush()
    return rows


def set_checklist_item(db, owner: str, item_id: str, index_or_id: Any, done: bool = True) -> Any:
    from core.database import TaskItem
    row = _owned(db, TaskItem, owner, item_id)
    if row is None:
        raise TodoError("task not found")
    items = loads_or(row.checklist, [])
    target = None
    for i, item in enumerate(items):
        if str(item.get("id")) == str(index_or_id) or (str(index_or_id).isdigit() and i == int(index_or_id)):
            target = item
            break
    if target is None:
        raise TodoError("checklist item not found")
    target["done"] = bool(done)
    row.checklist = json.dumps(items)
    _mark(row, "update")
    db.flush()
    return row


def set_mirror(db, owner: str, item_id: str, mode: str | None = None, *, mirror_list: str | None = None) -> Any:
    """per-task TickTick mirror. ``mode`` on = in TickTick even from an Outis-only list, off = kept out of TickTick
    in a synced list, list = follow the list. ``mirror_list``: local id of the synced list a mirrored task
    lives in there ("" = the Inbox). Turning it off deletes the TickTick copy (decision a; the next push's
    ``unlink`` job); the task stays here."""
    from core.database import TaskItem, TaskList
    from src.constants import TASK_MIRROR_CHOICES
    from src.tasks.fields import pushes
    row = _owned(db, TaskItem, owner, item_id)
    if row is None:
        raise TodoError("task not found")
    lst = _owned(db, TaskList, owner, row.list_id)
    before = pushes(row, lst)
    if mode is not None:
        if mode not in TASK_MIRROR_CHOICES:
            raise TodoError(f"mirror must be one of {', '.join(TASK_MIRROR_CHOICES)}")
        row.mirror = {"on": True, "off": False}.get(mode)
    moved = False
    if mirror_list is not None:
        target = None
        if mirror_list:
            target = _owned(db, TaskList, owner, mirror_list)
            if target is None:
                raise TodoError("unknown list")
            if target.local_only:
                raise TodoError("mirror_list must be a list that syncs to TickTick")
            target = None if target.is_inbox else target
        new = target.id if target is not None else None
        moved = new != row.mirror_list
        row.mirror_list = new
    after = pushes(row, lst)
    if after:
        link = loads_or(getattr(row, "timeline_link", None), {}) or {}
        when = str(link.get("when") or "")
        if when and len(when) != 10:
            raise TodoError(f"its Timeline date ({when}) is not an exact day: vague-dated Timeline items are "
                            "never mirrored to TickTick")
    if before and not after:
        row.sync_pending = "update" if row.remote_id else None
        row.sync_error = None
    elif after and not before and row.remote_id:
        _mark(row, "update")
    elif after and not before:
        row.remote_id = row.remote_etag = row.base_snapshot = None
        meta = loads_or(getattr(row, "outis_meta", None), {}) or {}
        if meta.get("_noblock") or meta.get("_drops"):
            meta = {k: v for k, v in meta.items() if k not in ("_noblock", "_drops")}
            row.outis_meta = json.dumps(meta, ensure_ascii=False) if meta else None
        row.sync_pending = "create"
        row.sync_error = None
        row.draft_at = None
    elif after and moved:
        _mark(row, "update")
    db.flush()
    return row


def set_pinned(db, owner: str, item_id: str, on: bool = True) -> Any:
    """Pin to the top of its views. Outis only: no sync mark."""
    from core.database import TaskItem
    row = _owned(db, TaskItem, owner, item_id)
    if row is None:
        raise TodoError("task not found")
    if bool(row.pinned_at) != bool(on):
        row.pinned_at = _now() if on else None
    db.flush()
    return row


_UNSET = object()


def task_meta(row) -> dict:
    """Outis-only task data in ``outis_meta``: {project, blocked_by, estimate}."""
    from src.constants import TASK_META_BLOCKED_BY, TASK_META_ESTIMATE, TASK_META_PROJECT
    meta = loads_or(getattr(row, "outis_meta", None), {}) or {}
    deps = meta.get(TASK_META_BLOCKED_BY)
    est = meta.get(TASK_META_ESTIMATE)
    return {"project": meta.get(TASK_META_PROJECT) or None,
            "blocked_by": [str(d) for d in deps] if isinstance(deps, list) else [],
            "estimate": int(est) if isinstance(est, int) and est > 0 else None}


def _find_project(db, owner: str, value: str):
    from core.database import Project
    key = str(value or "").strip()
    rows = db.query(Project).filter(Project.owner == (owner or ""), Project.status != "trashed").all()
    for p in rows:
        if p.id == key:
            return p
    low = key.casefold()
    named = [p for p in rows if (p.name or "").casefold() == low]
    return named[0] if len(named) == 1 else None


def set_meta(db, owner: str, item_id: str, *, project: Any = _UNSET, blocked_by: Any = _UNSET,
             estimate: Any = _UNSET) -> Any:
    """Project link (id or name; "" clears), blockers (task ids; [] clears), estimate (minutes; 0 / None clears).
    Stored as ids in ``outis_meta`` (the ```outis block mirrors them)."""
    from core.database import TaskItem
    from src.constants import (TASK_BLOCKERS_MAX, TASK_ESTIMATE_MAX_MINUTES, TASK_META_BLOCKED_BY,
                               TASK_META_ESTIMATE, TASK_META_PROJECT)
    row = _owned(db, TaskItem, owner, item_id)
    if row is None:
        raise TodoError("task not found")
    meta = loads_or(getattr(row, "outis_meta", None), {}) or {}
    if project is not _UNSET:
        if project in (None, ""):
            meta.pop(TASK_META_PROJECT, None)
        else:
            found = _find_project(db, owner, project)
            if found is None:
                raise TodoError(f"no project {project!r}")
            meta[TASK_META_PROJECT] = found.id
    if blocked_by is not _UNSET:
        ids = [str(i).strip() for i in (blocked_by or []) if str(i).strip()]
        ids = list(dict.fromkeys(ids))
        if len(ids) > TASK_BLOCKERS_MAX:
            raise TodoError(f"at most {TASK_BLOCKERS_MAX} blockers")
        for dep in ids:
            if dep == row.id:
                raise TodoError("a task can't block itself")
            if _owned(db, TaskItem, owner, dep) is None:
                raise TodoError(f"no task {dep!r} to wait for")
        seen, todo = set(), list(ids)
        while todo:
            cur = todo.pop()
            if cur == row.id:
                raise TodoError("that would make the tasks wait for each other")
            if cur in seen:
                continue
            seen.add(cur)
            other = db.get(TaskItem, cur)
            if other is not None:
                todo += task_meta(other)["blocked_by"]
        if ids:
            meta[TASK_META_BLOCKED_BY] = ids
        else:
            meta.pop(TASK_META_BLOCKED_BY, None)
    if estimate is not _UNSET:
        try:
            minutes = int(estimate or 0)
        except (TypeError, ValueError):
            raise TodoError("estimate must be minutes") from None
        if minutes < 0 or minutes > TASK_ESTIMATE_MAX_MINUTES:
            raise TodoError(f"estimate must be 0-{TASK_ESTIMATE_MAX_MINUTES} minutes")
        if minutes:
            meta[TASK_META_ESTIMATE] = minutes
        else:
            meta.pop(TASK_META_ESTIMATE, None)
    text = json.dumps(meta, ensure_ascii=False) if meta else None
    if text != row.outis_meta:
        row.outis_meta = text
        _mark(row, "update")
    db.flush()
    return row


def delete_item(db, owner: str, item_id: str) -> None:
    from core.database import TaskItem
    row = _owned(db, TaskItem, owner, item_id)
    if row is None:
        raise TodoError("task not found")
    # Always soft: never-pushed create may be in flight.
    row.deleted_at = _now()
    row.sync_pending = "delete"
    row.draft_at = None
    db.flush()


DRAFT_MAX_AGE = timedelta(hours=TODO_DRAFT_MAX_AGE_HOURS)


def discard_drafts(db, owner: str, *, ids: list | None = None, older_than: timedelta | None = None) -> int:
    """Hard-delete owner's unedited drafts; returns count.
    ``ids`` only those, ``older_than`` only stale, neither = all.
    """
    from core.database import TaskItem
    q = db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.draft_at.isnot(None),
                                  TaskItem.remote_id.is_(None))
    if ids is not None:
        q = q.filter(TaskItem.id.in_([str(i) for i in ids] or [""]))
    if older_than is not None:
        q = q.filter(TaskItem.draft_at < _now() - older_than)
    rows = q.all()
    for row in rows:
        db.delete(row)
    db.flush()
    return len(rows)


def dismiss_conflict(db, owner: str, item_id: str) -> None:
    from core.database import TaskItem
    row = _owned(db, TaskItem, owner, item_id)
    if row is not None:
        row.conflict = None
        db.flush()


# ── lists ─────────────────────────────────────────────────────────────────

def _icon(value: Any) -> str | None:
    """List icon from LIST_ICONS ('' = none)."""
    from src.constants import LIST_ICONS
    if value in (None, ""):
        return None
    if str(value) not in LIST_ICONS:
        raise TodoError("icon must be one of: " + ", ".join(LIST_ICONS))
    return str(value)


def create_list(db, owner: str, name: str, *, kind: str = "task", color: str | None = None,
                icon: str | None = None, folder_id: str | None = None, local_only: bool = False) -> Any:
    from core.database import TaskFolder, TaskList
    name = str(name or "").strip()
    if not name:
        raise TodoError("list name is required")
    if kind not in ("task", "note"):
        raise TodoError("kind must be task or note")
    if folder_id and _owned(db, TaskFolder, owner, folder_id) is None:
        raise TodoError("folder not found")
    row = TaskList(id=uuid.uuid4().hex, owner=owner, name=name, kind=kind, color=_color(color),
                   icon=_icon(icon), folder_id=folder_id or None, local_only=bool(local_only),
                   sync_pending=None if local_only else "create")
    db.add(row)
    db.flush()
    return row


def update_list(db, owner: str, list_id: str, *, name: str | None = None, color: str | None = None,
                closed: bool | None = None, folder_id: str | None = None,
                view_mode: str | None = None, icon: str | None = None, local_only: bool | None = None) -> Any:
    from core.database import TaskList
    row = _owned(db, TaskList, owner, list_id)
    if row is None:
        raise TodoError("list not found")
    if row.is_inbox:
        raise TodoError("the inbox can't be renamed or archived")
    if local_only is not None and bool(local_only) != bool(row.local_only):
        set_local_only(db, row, bool(local_only))
    if icon is not None:
        row.icon = _icon(icon)
    if name is color is closed is folder_id is view_mode is None:
        db.flush()
        return row
    if name is not None:
        if not str(name).strip():
            raise TodoError("list name is required")
        row.name = str(name).strip()
    if color is not None:
        row.color = _color(color)
    if closed is not None:
        row.closed = bool(closed)
    if view_mode is not None:
        if view_mode not in ("list", "kanban", "timeline"):
            raise TodoError("view_mode must be list, kanban or timeline")
        row.view_mode = view_mode
    if folder_id is not None:
        from core.database import TaskFolder
        if folder_id and _owned(db, TaskFolder, owner, folder_id) is None:
            raise TodoError("folder not found")
        row.folder_id = folder_id or None
    if row.local_only:
        pass  # never pushed
    elif row.sync_pending not in ("create", "unlink"):
        row.sync_pending = "update"
    db.flush()
    return row


def set_local_only(db, row, local: bool) -> None:
    """Outis-only switch. On: the TickTick copy goes (``unlink`` job deletes the project there; tasks and sections
    stay here, unlinked). Off: list, sections and tasks are created in TickTick on the next sync; off again
    before the unlink went: ids kept, local edits pushed as updates."""
    from core.database import TaskColumn, TaskItem
    if row.is_inbox:
        raise TodoError("the inbox always syncs")
    row.local_only = local
    items = db.query(TaskItem).filter(TaskItem.owner == row.owner, TaskItem.list_id == row.id).all()
    cols = db.query(TaskColumn).filter(TaskColumn.owner == row.owner, TaskColumn.list_id == row.id).all()
    if local:
        row.sync_pending = "unlink" if row.remote_id else None
        for r in items:
            # mirrored tasks of a never-synced list still go to TickTick (the unlink re-creates the others'
            # mirrors)
            if r.sync_pending in ("create", "update") and not (r.mirror and not row.remote_id):
                r.sync_pending = None
        if not row.remote_id:
            _unlink_columns(cols)
        return
    if row.remote_id and row.sync_pending == "unlink":
        row.sync_pending, row.sync_error = "update", None
        for r in items:
            if r.deleted_at is None and r.mirror is not False and r.sync_pending not in ("delete", "purge"):
                r.sync_pending, r.sync_error = ("update" if r.remote_id else "create"), None
        return
    row.remote_id, row.sync_pending, row.sync_error = None, "create", None
    for r in items:
        if r.deleted_at is None:
            if r.mirror is False:
                continue
            if r.mirror and r.remote_id:
                r.sync_pending = "update"
                continue
            r.remote_id = r.remote_etag = r.base_snapshot = None
            r.sync_pending, r.sync_error = "create", None
    for c in cols:
        if c.sync_pending != "delete":
            c.remote_id, c.sync_pending = None, "create"


def _unlink_columns(cols) -> None:
    for c in cols:
        if c.sync_pending == "delete" and not c.remote_id:
            continue
        c.remote_id, c.sync_pending = None, None


def unlink_list_rows(db, row) -> None:
    """After the ``unlink`` job: list, its tasks and sections forget their TickTick ids (kept here); tasks of other
    lists mirrored into it lost their copy with the project: made again in the Inbox."""
    from core.database import TaskColumn, TaskItem
    old_remote = row.remote_id
    row.remote_id, row.sync_pending, row.sync_error = None, None, None
    for r in db.query(TaskItem).filter(TaskItem.owner == row.owner, TaskItem.list_id == row.id).all():
        r.remote_id = r.remote_etag = r.base_snapshot = None
        if r.sync_pending != "purge":
            r.sync_pending = "create" if r.mirror and r.deleted_at is None else None
        r.sync_error = None
    _unlink_columns(db.query(TaskColumn).filter(TaskColumn.owner == row.owner, TaskColumn.list_id == row.id).all())
    for r in db.query(TaskItem).filter(TaskItem.owner == row.owner, TaskItem.mirror_list == row.id,
                                       TaskItem.list_id != row.id).all():
        r.mirror_list = None
        base = loads_or(r.base_snapshot, {}) if r.base_snapshot else {}
        if not r.remote_id or not old_remote or base.get("list_remote_id") != old_remote:
            continue  # copy elsewhere (already moved) or never sent
        r.remote_id = r.remote_etag = r.base_snapshot = None
        if r.sync_pending != "purge":
            r.sync_pending = "create" if r.deleted_at is None else None
        r.sync_error = None


def delete_list(db, owner: str, list_id: str) -> None:
    """Delete list and all its tasks, dated too."""
    from core.database import TaskItem, TaskList
    row = _owned(db, TaskList, owner, list_id)
    if row is None:
        raise TodoError("list not found")
    if row.is_inbox:
        raise TodoError("the inbox can't be deleted")
    now = _now()
    for item in db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.list_id == row.id).all():
        item.deleted_at = item.deleted_at or now
        base = loads_or(item.base_snapshot, {}) if item.base_snapshot else {}
        synced_here = bool(item.remote_id) and (not base or base.get("list_remote_id") == row.remote_id)
        item.sync_pending = None if synced_here else "delete"
    row.deleted_at = now
    row.sync_pending = "delete"
    db.flush()


# ── folders, tags ─────────────────────────────────────────────────────────

def create_folder(db, owner: str, name: str) -> Any:
    from core.database import TaskFolder
    name = str(name or "").strip()
    if not name or len(name) > 64:
        raise TodoError("folder name is required (max 64 characters)")
    row = TaskFolder(id=uuid.uuid4().hex, owner=owner, name=name, sync_pending="create")
    db.add(row)
    db.flush()
    return row


def rename_folder(db, owner: str, folder_id: str, name: str) -> Any:
    from core.database import TaskFolder
    row = _owned(db, TaskFolder, owner, folder_id)
    if row is None:
        raise TodoError("folder not found")
    name = str(name or "").strip()
    if not name or len(name) > 64:
        raise TodoError("folder name is required (max 64 characters)")
    row.name = name
    if row.sync_pending != "create":
        row.sync_pending = "update"
    db.flush()
    return row


def delete_folder(db, owner: str, folder_id: str) -> dict:
    """Delete folder; lists stay ungrouped. Returns :func:`restore_folder` input."""
    from core.database import TaskFolder, TaskList
    row = _owned(db, TaskFolder, owner, folder_id)
    if row is None:
        raise TodoError("folder not found")
    members = []
    for lst in db.query(TaskList).filter(TaskList.owner == owner, TaskList.folder_id == row.id).all():
        members.append(lst.id)
        lst.folder_id = None
        if lst.sync_pending != "create":
            lst.sync_pending = "update"
    row.deleted_at = _now()
    row.sync_pending = "delete"
    db.flush()
    return {"id": row.id, "name": row.name, "sort_order": int(row.sort_order or 0), "members": members}


def restore_folder(db, owner: str, undo: dict) -> Any:
    """Undo :func:`delete_folder`."""
    from core.database import TaskFolder, TaskList
    undo = undo if isinstance(undo, dict) else {}
    fid = str(undo.get("id") or "")
    row = db.get(TaskFolder, fid) if fid else None
    if row is not None and row.owner != owner:
        raise TodoError("folder not found")
    if row is None:
        name = str(undo.get("name") or "").strip()[:64]
        if not fid or not name:
            raise TodoError("folder not found")
        row = TaskFolder(id=fid, owner=owner, name=name, sort_order=int(undo.get("sort_order") or 0),
                         sync_pending="create")
        db.add(row)
    elif row.deleted_at is not None or row.sync_pending in ("delete", "purge"):
        row.sync_pending = "update" if row.remote_id and row.sync_pending == "delete" else "create"
        if row.sync_pending == "create":
            row.remote_id = None
        row.deleted_at = None
    for list_id in undo.get("members") or []:
        lst = _owned(db, TaskList, owner, str(list_id))
        if lst is not None and lst.folder_id is None:
            lst.folder_id = row.id
            if lst.sync_pending != "create":
                lst.sync_pending = "update"
    db.flush()
    return row


def create_tag(db, owner: str, name: str, *, color: str | None = None) -> Any:
    from core.database import TaskTag
    label = str(name or "").strip().lstrip("#")
    if not label or len(label) > 64:
        raise TodoError("tag name is required (max 64 characters)")
    key = label.lower()
    existing = db.query(TaskTag).filter(TaskTag.owner == owner, TaskTag.name == key).first()
    if existing is not None:
        return existing
    row = TaskTag(id=uuid.uuid4().hex, owner=owner, name=key, label=label, color=_color(color),
                  sync_pending="create")
    db.add(row)
    db.flush()
    return row


# ── list order, kanban sections ───────────────────────────────────────────
ORDER_STEP = 1 << 16
COLUMN_NAME_MAX = 1000


def reorder_lists(db, owner: str, list_ids: list) -> list:
    """Order given lists (inbox keeps place)."""
    from core.database import TaskList
    rows = []
    for list_id in list_ids or []:
        row = _owned(db, TaskList, owner, str(list_id))
        if row is None:
            raise TodoError("list not found")
        if not row.is_inbox and row not in rows:
            rows.append(row)
    given = {r.id for r in rows}
    rest = [r for r in db.query(TaskList).filter(TaskList.owner == owner, TaskList.deleted_at.is_(None)).all()
            if r.id not in given and not r.is_inbox]
    rest.sort(key=lambda r: (int(r.sort_order or 0), r.name or ""))
    for i, row in enumerate(rows + rest):
        value = (i + 1) * ORDER_STEP
        if int(row.sort_order or 0) == value:
            continue
        row.sort_order = value
        if row.sync_pending not in ("create", "delete"):
            row.sync_pending = "update"
    db.flush()
    return rows


def _column_name(name: Any) -> str:
    name = str(name or "").strip()
    if not name or len(name) > COLUMN_NAME_MAX:
        raise TodoError(f"section name is required (max {COLUMN_NAME_MAX} characters)")
    return name


def create_column(db, owner: str, list_id: str, name: str) -> Any:
    from core.database import TaskColumn, TaskList
    lst = _owned(db, TaskList, owner, list_id)
    if lst is None:
        raise TodoError("list not found")
    if lst.kind == "note":
        raise TodoError("note lists have no sections")
    last = max((int(c.sort_order or 0) for c in db.query(TaskColumn).filter(
        TaskColumn.owner == owner, TaskColumn.list_id == lst.id).all()
        if c.sync_pending != "delete"), default=0)
    row = TaskColumn(id=uuid.uuid4().hex, owner=owner, list_id=lst.id, name=_column_name(name),
                     sort_order=last + ORDER_STEP, sync_pending="create")
    db.add(row)
    db.flush()
    return row


def rename_column(db, owner: str, column_id: str, name: str) -> Any:
    row = _owned_column(db, owner, column_id)
    if row is None:
        raise TodoError("section not found")
    row.name = _column_name(name)
    if row.sync_pending != "create":
        row.sync_pending = "update"
    db.flush()
    return row


def reorder_columns(db, owner: str, list_id: str, column_ids: list) -> list:
    from core.database import TaskColumn
    rows = []
    for column_id in column_ids or []:
        row = _owned(db, TaskColumn, owner, str(column_id))
        if row is not None and row.sync_pending == "delete":
            continue
        if row is None or row.list_id != list_id:
            raise TodoError("section not found in that list")
        if row not in rows:
            rows.append(row)
    for i, row in enumerate(rows):
        value = (i + 1) * ORDER_STEP
        if int(row.sort_order or 0) == value:
            continue
        row.sort_order = value
        if row.sync_pending != "create":
            row.sync_pending = "update"
    db.flush()
    return rows


def delete_column(db, owner: str, column_id: str) -> dict:
    """Delete section; tasks stay. Returns :func:`restore_column` input. Section already in TickTick refused (no
    Open API delete).
    """
    from core.database import TaskItem
    row = _owned_column(db, owner, column_id)
    if row is None:
        raise TodoError("section not found")
    if row.remote_id:
        raise TodoError("this section is synced with TickTick, whose API can't delete sections: "
                        "delete it in TickTick and the next sync removes it here")
    members = []
    for item in db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.column_id == row.id).all():
        members.append(item.id)
        _moves.quiet(item)
        item.column_id = None
        if item.sync_pending is None and item.remote_id:
            item.sync_pending = "update"
    undo = {"id": row.id, "list_id": row.list_id, "name": row.name,
            "sort_order": int(row.sort_order or 0), "members": members}
    row.sync_pending = "delete"
    db.flush()
    return undo


def restore_column(db, owner: str, undo: dict) -> Any:
    """Undo :func:`delete_column`."""
    from core.database import TaskColumn, TaskItem, TaskList
    undo = undo if isinstance(undo, dict) else {}
    cid = str(undo.get("id") or "")
    row = db.get(TaskColumn, cid) if cid else None
    if row is not None and row.owner != owner:
        raise TodoError("section not found")
    if row is None:
        lst = _owned(db, TaskList, owner, str(undo.get("list_id") or ""))
        if not cid or lst is None:
            raise TodoError("section not found")
        row = TaskColumn(id=cid, owner=owner, list_id=lst.id, name=_column_name(undo.get("name")),
                         sort_order=int(undo.get("sort_order") or 0), sync_pending="create")
        db.add(row)
    elif row.sync_pending == "delete":
        row.sync_pending = "update" if row.remote_id else "create"
    for item_id in undo.get("members") or []:
        item = _owned(db, TaskItem, owner, str(item_id))
        if item is not None and item.column_id is None and item.list_id == row.list_id:
            _moves.quiet(item)
            item.column_id = row.id
            if item.sync_pending is None and item.remote_id:
                item.sync_pending = "update"
    db.flush()
    return row


def column_visible(row) -> bool:
    """Section not user-deleted (pending-delete hidden)."""
    return getattr(row, "sync_pending", None) != "delete"


# ── Trash ─────────────────────────────────────────────────────────────────

def _trashed(db, model, owner: str, row_id: str):
    row = db.get(model, row_id) if row_id else None
    if row is None or row.owner != owner or row.deleted_at is None or row.sync_pending == "purge":
        return None
    return row


def _revive(row) -> None:
    if row.sync_pending == "delete" and row.remote_id:
        row.sync_pending = "update"
    else:
        row.remote_id = None
        for attr in ("remote_etag", "base_snapshot"):
            if hasattr(row, attr):
                setattr(row, attr, None)
        row.sync_pending = "create"
    row.sync_error = None
    row.deleted_at = None


def _purge_row(db, row) -> None:
    from core.database import TaskAttachment, TaskItem
    if isinstance(row, TaskItem):
        db.query(TaskAttachment).filter(TaskAttachment.item_id == row.id).delete(synchronize_session=False)
    if row.sync_pending == "delete" and row.remote_id:
        row.sync_pending = "purge"
    else:
        db.delete(row)


def trashed_items(db, owner: str, limit: int | None = None) -> list:
    """Deleted tasks and notes, newest first; list-deleted ones under list's entry."""
    from core.database import TaskItem, TaskList
    lists = {l.id: l for l in db.query(TaskList).filter(TaskList.owner == owner).all()}
    q = (db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.deleted_at.isnot(None),
                                   TaskItem.sync_pending.is_distinct_from("purge"))
         .order_by(TaskItem.deleted_at.desc()))
    out = []
    for row in q.all():
        lst = lists.get(row.list_id)
        if lst is not None and lst.deleted_at is not None and lst.deleted_at == row.deleted_at:
            continue
        out.append((row, lst))
        if limit is not None and len(out) >= limit:
            break
    return out


def trashed_lists(db, owner: str, limit: int | None = None) -> list:
    from core.database import TaskItem, TaskList
    q = (db.query(TaskList).filter(TaskList.owner == owner, TaskList.deleted_at.isnot(None),
                                   TaskList.sync_pending.is_distinct_from("purge"))
         .order_by(TaskList.deleted_at.desc()))
    rows = q.limit(limit).all() if limit is not None else q.all()
    out = []
    for lst in rows:
        n = db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.list_id == lst.id,
                                      TaskItem.deleted_at == lst.deleted_at,
                                      TaskItem.sync_pending.is_distinct_from("purge")).count()
        out.append((lst, n))
    return out


def restore_item(db, owner: str, item_id: str) -> Any:
    """Restore from Trash; inbox if list gone."""
    from core.database import TaskItem, TaskList
    row = _trashed(db, TaskItem, owner, item_id)
    if row is None:
        raise TodoError("task not found in the Trash")
    if _owned(db, TaskList, owner, row.list_id) is None:
        row.list_id = ensure_inbox_id(db, owner)
        row.column_id = None
    if row.parent_id and _owned(db, TaskItem, owner, row.parent_id) is None:
        row.parent_id = None
    if row.column_id and _owned_column(db, owner, row.column_id) is None:
        row.column_id = None
    _revive(row)
    db.flush()
    return row


def ensure_inbox_id(db, owner: str) -> str:
    from src.tasks.store import ensure_inbox
    return ensure_inbox(db, owner).id


def restore_list(db, owner: str, list_id: str) -> Any:
    """Restore from Trash with tasks deleted alongside."""
    from core.database import TaskFolder, TaskItem, TaskList
    row = _trashed(db, TaskList, owner, list_id)
    if row is None:
        raise TodoError("list not found in the Trash")
    stamp = row.deleted_at
    still_remote = row.sync_pending == "delete" and bool(row.remote_id)
    _revive(row)
    if row.folder_id and _owned(db, TaskFolder, owner, row.folder_id) is None:
        row.folder_id = None
    for item in db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.list_id == row.id,
                                          TaskItem.deleted_at == stamp).all():
        if item.sync_pending == "purge":
            continue
        if still_remote and item.sync_pending is None and item.remote_id:
            item.deleted_at = None
        else:
            _revive(item)
    db.flush()
    return row


def purge_item(db, owner: str, item_id: str) -> None:
    from core.database import TaskItem
    row = _trashed(db, TaskItem, owner, item_id)
    if row is None:
        raise TodoError("task not found in the Trash")
    _purge_row(db, row)
    db.flush()


def purge_list(db, owner: str, list_id: str) -> None:
    from core.database import TaskItem, TaskList
    row = _trashed(db, TaskList, owner, list_id)
    if row is None:
        raise TodoError("list not found in the Trash")
    for item in db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.list_id == row.id,
                                          TaskItem.deleted_at == row.deleted_at).all():
        if item.sync_pending != "purge":
            _purge_row(db, item)
    _purge_row(db, row)
    db.flush()
