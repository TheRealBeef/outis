"""Saved task filters (smart lists), per user in prefs ``TASK_FILTERS_PREF``.

A filter = {id, name, lists, tags, priority, due, sources, status}; every part optional (empty = any).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone, tzinfo
from typing import Any

from src.constants import (TASK_FILTER_DUE, TASK_FILTER_NAME_CHARS, TASK_FILTER_SOURCES, TASK_FILTER_STATUSES,
                           TASK_FILTERS_MAX, TASK_FILTERS_PREF)
from src.tasks.fields import PRIORITY_VALUES


class FilterError(ValueError):
    pass


def _strs(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise FilterError("expected a list")
    return list(dict.fromkeys(str(v).strip() for v in value if str(v).strip()))


def clean(raw: Any, *, keep_id: str | None = None) -> dict:
    if not isinstance(raw, dict):
        raise FilterError("a filter is an object")
    name = " ".join(str(raw.get("name") or "").split())[:TASK_FILTER_NAME_CHARS]
    if not name:
        raise FilterError("a filter needs a name")
    prio = [p.lower() for p in _strs(raw.get("priority"))]
    if any(p not in PRIORITY_VALUES for p in prio):
        raise FilterError("priority must be none, low, medium or high")
    sources = [s.lower() for s in _strs(raw.get("sources"))]
    if any(s not in TASK_FILTER_SOURCES for s in sources):
        raise FilterError(f"sources must be among {', '.join(TASK_FILTER_SOURCES)}")
    due = str(raw.get("due") or "any").lower()
    if due not in TASK_FILTER_DUE:
        raise FilterError(f"due must be one of {', '.join(TASK_FILTER_DUE)}")
    status = str(raw.get("status") or "open").lower()
    if status not in TASK_FILTER_STATUSES:
        raise FilterError(f"status must be one of {', '.join(TASK_FILTER_STATUSES)}")
    return {"id": keep_id or str(raw.get("id") or "") or uuid.uuid4().hex[:12], "name": name,
            "lists": _strs(raw.get("lists")), "tags": [t.lstrip("#").lower() for t in _strs(raw.get("tags"))],
            "priority": prio, "due": due, "sources": sources, "status": status}


def load(owner: str) -> list[dict]:
    from src.tasks.prefs import load_prefs
    out = []
    for raw in (load_prefs(owner).get(TASK_FILTERS_PREF) or []):
        try:
            out.append(clean(raw, keep_id=str(raw.get("id") or "") or None))
        except (FilterError, AttributeError):
            continue
    return out


def find(owner: str, key: str) -> dict | None:
    """By id, else name (case-insensitive)."""
    key = str(key or "").strip()
    rows = load(owner)
    for f in rows:
        if f["id"] == key:
            return f
    named = [f for f in rows if f["name"].casefold() == key.casefold()]
    return named[0] if named else None


def save(owner: str, raw: Any, *, filter_id: str | None = None) -> dict:
    """Create (no id) or replace ``filter_id``; names unique per user."""
    from src.tasks.prefs import update_prefs
    item = clean(raw, keep_id=filter_id)
    out: dict = {}

    def _fn(prefs):
        rows = [r for r in (prefs.get(TASK_FILTERS_PREF) or []) if isinstance(r, dict)]
        if filter_id and not any(r.get("id") == filter_id for r in rows):
            raise FilterError("filter not found")
        if any(r.get("id") != item["id"] and str(r.get("name") or "").casefold() == item["name"].casefold()
               for r in rows):
            raise FilterError(f"a filter named {item['name']!r} exists")
        if filter_id:
            rows = [item if r.get("id") == filter_id else r for r in rows]
        else:
            if len(rows) >= TASK_FILTERS_MAX:
                raise FilterError(f"at most {TASK_FILTERS_MAX} filters")
            rows.append(item)
        prefs[TASK_FILTERS_PREF] = rows
        out.update(item)
    update_prefs(owner, _fn)
    return out


def delete(owner: str, filter_id: str) -> dict:
    from src.tasks.prefs import update_prefs
    gone: dict = {}

    def _fn(prefs):
        rows = [r for r in (prefs.get(TASK_FILTERS_PREF) or []) if isinstance(r, dict)]
        hit = [r for r in rows if r.get("id") == filter_id]
        if not hit:
            raise FilterError("filter not found")
        gone.update(hit[0])
        prefs[TASK_FILTERS_PREF] = [r for r in rows if r.get("id") != filter_id]
    update_prefs(owner, _fn)
    return gone


def query(db, owner: str, f: dict, *, viewer_tz: tzinfo = timezone.utc, now: datetime | None = None,
          search: str | None = None) -> list:
    """Task rows matching ``f`` (store order)."""
    from core.jsonutil import loads_or
    from src.tasks import store
    view = {"done": "completed", "wont_do": "wont_do"}.get(f.get("status") or "open", "all")
    rows = store.query_items(db, owner, view, viewer_tz=viewer_tz, now=now, search=search, limit=None)
    if f.get("status") == "done":
        rows = [r for r in rows if int(r.status or 0) == 2]
    lists = store.lists_by_id(db, owner)
    want_lists, want_tags = set(f.get("lists") or []), set(f.get("tags") or [])
    want_prio = {PRIORITY_VALUES[p] for p in (f.get("priority") or [])}
    sources, due = set(f.get("sources") or []), f.get("due") or "any"
    today = (now or datetime.now(timezone.utc)).astimezone(viewer_tz).date()
    out = []
    for r in rows:
        if want_lists and r.list_id not in want_lists:
            continue
        if want_tags and not want_tags & {str(t).lower() for t in loads_or(r.tags, [])}:
            continue
        if want_prio and int(r.priority or 0) not in want_prio:
            continue
        if sources and store.source_of(r, lists.get(r.list_id)) not in sources:
            continue
        if due != "any":
            bucket = store.due_bucket(r, today, viewer_tz)
            if due == "week":
                if bucket not in ("today", "tomorrow", "week"):
                    continue
            elif bucket != due:
                continue
        out.append(r)
    return out


def card(owner: str, filter_id: str, *, limit: int, viewer_tz: tzinfo = timezone.utc,
         now: datetime | None = None) -> dict:
    """Home "Saved filter" card: name, counts and the first ``limit`` rows; {"missing": True} when gone."""
    from core.database import SessionLocal
    from src.tasks import store
    saved = find(owner, filter_id) if filter_id else None
    if saved is None:
        return {"configured": bool(filter_id), "missing": bool(filter_id)}
    today = (now or datetime.now(timezone.utc)).astimezone(viewer_tz).date().isoformat()
    with SessionLocal() as db:
        rows = query(db, owner, saved, viewer_tz=viewer_tz, now=now)
        items = store.serialize(rows, store.lists_by_id(db, owner), viewer_tz)
    out = [{"id": d["id"], "title": d["title"], "list": d.get("list"), "day": d.get("day"), "start": d.get("start"),
            "due": d.get("due"), "all_day": d.get("all_day"), "priority": d.get("priority"),
            "status": d.get("status"), "overdue": bool(d.get("day") and d["day"] < today and d.get("status") == "open")}
           for d in items]
    return {"configured": True, "id": saved["id"], "name": saved["name"], "status": saved["status"],
            "count": len(out), "overdue": sum(1 for d in out if d["overdue"]), "items": out[:limit]}


def input_text(owner: str, filter_id: str, *, viewer_tz: tzinfo = timezone.utc) -> tuple[str, bool]:
    """Automation input: the filter's current tasks as dense lines (task ids), and whether any row is
    others' text (shared list / assignee). Missing filter -> a line saying so."""
    from core.database import SessionLocal
    from src.constants import AUTOMATION_TASK_FILTER_ROWS
    from src.tasks import store
    from src.tools.impl.todos import _items_outside, _line
    saved = find(owner, filter_id) if filter_id else None
    if saved is None:
        return (f"Saved task filter {filter_id!r} no longer exists; tell the user the automation's task input "
                "needs a new filter."), False
    with SessionLocal() as db:
        rows = query(db, owner, saved, viewer_tz=viewer_tz)
        lists = store.lists_by_id(db, owner)
        items = store.annotate(db, owner, store.serialize(rows[:AUTOMATION_TASK_FILTER_ROWS], lists, viewer_tz))
        outside = _items_outside(rows[:AUTOMATION_TASK_FILTER_ROWS], lists)
    head = (f"Input: saved task filter \"{saved['name']}\" ({saved['status']}), {len(rows)} task(s) now"
            + (f"; first {len(items)} shown" if len(rows) > len(items) else "")
            + ". Change them with change_task by id.")
    if not items:
        return head + "\nNo tasks match right now.", outside
    return head + "\n" + "\n".join("- " + _line(d) for d in items), outside


def automation_message(automation) -> dict | None:
    """Context message for an automation with a ``task_filter`` input, or None."""
    filter_id = str(getattr(automation, "task_filter", None) or "").strip()
    if not filter_id:
        return None
    from src.settings.user_time import user_timezone
    from src.trust.prompt_security import untrusted_context_message
    text, outside = input_text(str(getattr(automation, "owner", "") or ""), filter_id, viewer_tz=user_timezone())
    return untrusted_context_message("saved task filter", text, arm_tool_gate=outside)


def resolve_ref(owner: str, value: Any) -> str:
    """Form / tool value (id or name; "" clears) -> stored filter id. FilterError when unknown."""
    key = str(value or "").strip()
    if not key:
        return ""
    saved = find(owner, key)
    if saved is None:
        names = ", ".join(f["name"] for f in load(owner))
        raise FilterError(f"no saved task filter {key!r}; saved: {names or 'none'}")
    return saved["id"]
