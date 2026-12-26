"""Duplicate a task, and task / list templates (Outis only; T16).

A copy is a new open task (subtasks too, checklist unticked) with the same fields, list, section, dates,
Outis data and attachments; it syncs like any new task.

- task: ``{title, content, kind, priority, tags, checklist: [titles], estimate, project, list_id,
  attachments: [{kind, ref, title}], subtasks: [task body...]}`` (no dates, no ids of other tasks)
- list: ``{name, color, kind, view_mode, columns: [names], tasks: [task body + column name]}``
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from core.jsonutil import loads_or
from src.constants import (TASK_TEMPLATE_KINDS, TASK_TEMPLATE_MAX_TASKS, TASK_TEMPLATE_NAME_CHARS,
                           TASK_TEMPLATES_MAX)

_DEPTH = 5


class TemplateError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _children(db, owner: str, parent_id: str) -> list:
    from core.database import TaskItem
    rows = db.query(TaskItem).filter(TaskItem.owner == (owner or ""), TaskItem.parent_id == parent_id,
                                     TaskItem.deleted_at.is_(None), TaskItem.draft_at.is_(None)).all()
    return sorted(rows, key=lambda r: int(r.sort_order or 0))


def _checklist_titles(row) -> list[str]:
    return [str(c.get("title") or "").strip() for c in loads_or(row.checklist, []) or []
            if isinstance(c, dict) and str(c.get("title") or "").strip()]


def task_body(db, owner: str, row, *, depth: int = 0, budget: list | None = None) -> dict:
    """Template body of ``row`` (with its subtasks)."""
    from src.tasks.attachments import for_items
    from src.tasks.fields import PRIORITIES
    from src.tasks.write import task_meta
    budget = budget if budget is not None else [TASK_TEMPLATE_MAX_TASKS]
    budget[0] -= 1
    meta = task_meta(row)
    body = {"title": row.title or "", "content": row.content or "", "kind": row.kind or "text",
            "priority": PRIORITIES.get(int(row.priority or 0), "none"), "tags": loads_or(row.tags, []) or [],
            "checklist": _checklist_titles(row), "estimate": meta["estimate"], "project": meta["project"],
            "list_id": row.list_id,
            "attachments": [{k: a[k] for k in ("kind", "ref", "title")}
                            for a in for_items(db, owner, [row.id]).get(row.id, [])],
            "subtasks": []}
    if depth < _DEPTH:
        for child in _children(db, owner, row.id):
            if budget[0] <= 0:
                break
            body["subtasks"].append(task_body(db, owner, child, depth=depth + 1, budget=budget))
    return body


def _create(db, owner: str, body: dict, *, list_id: str, parent_id: str | None = None, column_id: str | None = None,
            title: str | None = None, extra: dict | None = None, depth: int = 0, made: list | None = None) -> list:
    """Create ``body`` (and its subtasks) -> created rows, top first."""
    from src.tasks import attachments, write
    made = made if made is not None else []
    if len(made) >= TASK_TEMPLATE_MAX_TASKS:
        return made
    fields: dict[str, Any] = {"content": str(body.get("content") or "") or None,
                              "kind": body.get("kind") if body.get("kind") in ("text", "checklist", "note") else "text",
                              "priority": body.get("priority") or "none",
                              "tags": [str(t) for t in body.get("tags") or [] if str(t).strip()],
                              "checklist": [str(t) for t in body.get("checklist") or [] if str(t).strip()]}
    if not fields["checklist"]:
        fields.pop("checklist")
    if parent_id:
        fields["parent_id"] = parent_id
    if column_id:
        fields["column_id"] = column_id
    fields.update(extra or {})
    name = str(title or body.get("title") or "").strip() or "Untitled"
    row = write.create_item(db, owner, list_id=list_id, title=name, **fields)
    made.append(row)
    meta: dict[str, Any] = {}
    if body.get("estimate"):
        meta["estimate"] = int(body["estimate"])
    if body.get("project"):
        meta["project"] = str(body["project"])
    if body.get("blocked_by"):
        meta["blocked_by"] = list(body["blocked_by"])
    if meta:
        try:
            write.set_meta(db, owner, row.id, **meta)
        except write.TodoError:
            pass
    for a in body.get("attachments") or []:
        try:
            attachments.add(db, owner, row.id, a.get("kind"), a.get("ref"), a.get("title"))
        except attachments.AttachmentError:
            pass
    if depth < _DEPTH:
        for sub in body.get("subtasks") or []:
            if isinstance(sub, dict):
                _create(db, owner, sub, list_id=list_id, parent_id=row.id, depth=depth + 1, made=made)
    return made


def duplicate(db, owner: str, item_id: str) -> list:
    """Copy one task with its subtasks -> created rows (copy first). Caller commits."""
    from core.database import TaskItem
    from src.tasks import write
    row = db.get(TaskItem, str(item_id or ""))
    if row is None or (row.owner or "") != (owner or "") or row.deleted_at is not None:
        raise TemplateError("task not found")
    body = task_body(db, owner, row)
    body["blocked_by"] = write.task_meta(row)["blocked_by"]
    extra = {"start_at": row.start_at, "due_at": row.due_at, "all_day": bool(row.all_day), "timezone": row.timezone,
             "rrule": row.rrule, "repeat_from": row.repeat_from, "reminders": loads_or(row.reminders, []) or []}
    made = _create(db, owner, body, list_id=row.list_id, parent_id=row.parent_id, column_id=row.column_id,
                   extra={k: v for k, v in extra.items() if v not in (None, "")})
    if row.mirror is not None or row.mirror_list:
        try:
            write.set_mirror(db, owner, made[0].id, {True: "on", False: "off"}.get(row.mirror),
                             mirror_list=row.mirror_list or None)
        except write.TodoError:
            pass
    db.flush()
    return made


def _clean_name(value: Any) -> str:
    name = " ".join(str(value or "").split())[:TASK_TEMPLATE_NAME_CHARS]
    if not name:
        raise TemplateError("a template needs a name")
    return name


def public(row) -> dict:
    body = loads_or(row.body, {}) or {}
    out = {"id": row.id, "kind": row.kind, "name": row.name, "created_at": _iso(row.created_at),
           "updated_at": _iso(row.updated_at)}
    if row.kind == "list":
        tasks = body.get("tasks") or []
        out.update(columns=list(body.get("columns") or []), tasks=_count(tasks), list_kind=body.get("kind") or "task")
    else:
        out.update(title=body.get("title") or "", subtasks=_count(body.get("subtasks") or []),
                   checklist=len(body.get("checklist") or []), list_id=body.get("list_id"),
                   priority=body.get("priority") or "none", tags=list(body.get("tags") or []))
    return out


def _count(bodies: list) -> int:
    return sum(1 + _count(b.get("subtasks") or []) for b in bodies if isinstance(b, dict))


def _iso(dt) -> str | None:
    from core.database import utc_iso
    return utc_iso(dt, z=True) if dt else None


def load(db, owner: str) -> list[dict]:
    from core.database import TaskTemplate
    rows = db.query(TaskTemplate).filter(TaskTemplate.owner == (owner or "")).all()
    rows.sort(key=lambda r: (r.kind != "task", (r.name or "").casefold()))
    return [public(r) for r in rows]


def find(db, owner: str, key: Any, kind: str | None = None):
    """Template row by id, else by name (case-insensitive, unique)."""
    from core.database import TaskTemplate
    key = str(key or "").strip()
    if not key:
        return None
    q = db.query(TaskTemplate).filter(TaskTemplate.owner == (owner or ""))
    if kind:
        q = q.filter(TaskTemplate.kind == kind)
    rows = q.all()
    for r in rows:
        if r.id == key:
            return r
    named = [r for r in rows if (r.name or "").casefold() == key.casefold()]
    return named[0] if len(named) == 1 else None


def _store(db, owner: str, kind: str, name: str, body: dict, template_id: str | None = None):
    from core.database import TaskTemplate
    if kind not in TASK_TEMPLATE_KINDS:
        raise TemplateError(f"kind must be one of {', '.join(TASK_TEMPLATE_KINDS)}")
    rows = db.query(TaskTemplate).filter(TaskTemplate.owner == (owner or "")).all()
    same = [r for r in rows if r.kind == kind and (r.name or "").casefold() == name.casefold() and r.id != template_id]
    if same:
        raise TemplateError(f"there is already a {kind} template named '{name}'")
    if template_id is None and len(rows) >= TASK_TEMPLATES_MAX:
        raise TemplateError(f"at most {TASK_TEMPLATES_MAX} templates")
    now = _now()
    row = next((r for r in rows if r.id == template_id), None) if template_id else None
    if row is None:
        row = TaskTemplate(id=template_id or "tt_" + uuid.uuid4().hex[:16], owner=owner or "", kind=kind,
                           created_at=now)
        db.add(row)
    row.name, row.body, row.updated_at = name, json.dumps(body, ensure_ascii=False), now
    db.flush()
    return row


def save_task(db, owner: str, item_id: str, name: Any = None):
    """Task (with subtasks, checklist, tags, priority, list) -> task template row. Caller commits."""
    from core.database import TaskItem
    row = db.get(TaskItem, str(item_id or ""))
    if row is None or (row.owner or "") != (owner or "") or row.deleted_at is not None:
        raise TemplateError("task not found")
    if row.kind == "note":
        raise TemplateError("a note can't be a task template")
    return _store(db, owner, "task", _clean_name(name or row.title), task_body(db, owner, row))


def save_list(db, owner: str, list_id: str, name: Any = None):
    """List (sections + open top-level tasks with subtasks) -> list template row. Caller commits."""
    from core.database import TaskColumn, TaskItem, TaskList
    lst = db.get(TaskList, str(list_id or ""))
    if lst is None or (lst.owner or "") != (owner or "") or lst.deleted_at is not None:
        raise TemplateError("list not found")
    from src.tasks.write import column_visible
    cols = sorted((c for c in db.query(TaskColumn).filter(TaskColumn.owner == (owner or ""),
                                                            TaskColumn.list_id == lst.id).all() if column_visible(c)),
                  key=lambda c: int(c.sort_order or 0))
    names = {c.id: c.name for c in cols}
    tops = db.query(TaskItem).filter(TaskItem.owner == (owner or ""), TaskItem.list_id == lst.id,
                                     TaskItem.parent_id.is_(None), TaskItem.deleted_at.is_(None),
                                     TaskItem.draft_at.is_(None), TaskItem.status == 0).all()
    tops.sort(key=lambda r: int(r.sort_order or 0))
    budget = [TASK_TEMPLATE_MAX_TASKS]
    tasks = []
    for r in tops:
        if budget[0] <= 0:
            break
        b = task_body(db, owner, r, budget=budget)
        b.pop("list_id", None)
        if r.column_id in names:
            b["column"] = names[r.column_id]
        tasks.append(b)
    body = {"name": lst.name, "color": lst.color, "kind": lst.kind or "task", "view_mode": lst.view_mode,
            "columns": [c.name for c in cols], "tasks": tasks}
    return _store(db, owner, "list", _clean_name(name or lst.name), body)


def rename(db, owner: str, template_id: str, name: Any):
    row = find(db, owner, template_id)
    if row is None:
        raise TemplateError("template not found")
    return _store(db, owner, row.kind, _clean_name(name), loads_or(row.body, {}) or {}, template_id=row.id)


def delete(db, owner: str, key: Any) -> dict:
    """Remove -> ``{id, kind, name, body}`` (Undo: :func:`restore`). Caller commits."""
    row = find(db, owner, key)
    if row is None:
        raise TemplateError("template not found")
    out = {"id": row.id, "kind": row.kind, "name": row.name, "body": loads_or(row.body, {}) or {}}
    db.delete(row)
    db.flush()
    return out


def restore(db, owner: str, data: Any):
    """Undo of :func:`delete`."""
    data = data if isinstance(data, dict) else {}
    body = data.get("body") if isinstance(data.get("body"), dict) else {}
    tid = str(data.get("id") or "")
    if not tid.startswith("tt_"):
        raise TemplateError("not a template")
    return _store(db, owner, str(data.get("kind") or "task"), _clean_name(data.get("name")), body, template_id=tid)


def apply_task(db, owner: str, row, *, list_id: str | None = None, title: str | None = None,
               extra: dict | None = None) -> list:
    """New task (with subtasks) from a task template -> created rows. Caller commits."""
    from core.database import TaskList
    from src.tasks import store
    body = loads_or(row.body, {}) or {}
    target = list_id or body.get("list_id")
    lst = db.get(TaskList, target) if target else None
    if lst is None or (lst.owner or "") != (owner or "") or lst.deleted_at is not None or lst.closed:
        lst = store.ensure_inbox(db, owner)
    return _create(db, owner, body, list_id=lst.id, title=title, extra=extra)


def apply_list(db, owner: str, row, *, name: str | None = None) -> tuple[Any, list]:
    """New list (sections, tasks) from a list template -> (list row, created task rows). Caller commits."""
    from src.tasks import write
    body = loads_or(row.body, {}) or {}
    lst = write.create_list(db, owner, str(name or body.get("name") or row.name).strip() or row.name,
                            kind=body.get("kind") if body.get("kind") in ("task", "note") else "task",
                            color=body.get("color"))
    if body.get("view_mode") in ("list", "kanban", "timeline"):
        lst.view_mode = body["view_mode"]
    cols = {}
    for cname in body.get("columns") or []:
        if str(cname).strip() and str(cname) not in cols:
            cols[str(cname)] = write.create_column(db, owner, lst.id, str(cname)).id
    made: list = []
    for t in body.get("tasks") or []:
        if isinstance(t, dict):
            _create(db, owner, t, list_id=lst.id, column_id=cols.get(str(t.get("column") or "")), made=made)
    db.flush()
    return lst, made
