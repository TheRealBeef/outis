"""Timeline roll-ups. Dated items that live in Tasks / Calendar show as one row per source (count, overdue,
next, first few), never one row each. Linked = structural only: a task scheduled from the page
(``task_items.wiki_link``) or a ``[[page]]`` link in a task's / event's text."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_REPEAT_WORDS = {"DAILY": "daily", "WEEKLY": "weekly", "MONTHLY": "monthly", "YEARLY": "yearly",
                 "HOURLY": "hourly"}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _repeat(rrule: Any) -> Optional[str]:
    text = str(rrule or "").upper()
    if "FREQ=" not in text:
        return None
    freq = text.split("FREQ=", 1)[1].split(";", 1)[0].strip()
    return _REPEAT_WORDS.get(freq, "repeats")


def _names(page: Dict[str, Any]) -> set:
    """Casefolded link targets that mean the page."""
    path = str(page.get("path") or "")
    stem = path.rsplit("/", 1)[-1]
    stem = stem[:-3] if stem.lower().endswith(".md") else stem
    out = {stem, path, path[:-3] if path.lower().endswith(".md") else path, str(page.get("title") or "")}
    out.update(str(a) for a in page.get("aliases") or [])
    return {n.strip().casefold() for n in out if n and n.strip()}


def _links_page(text: Any, names: set) -> bool:
    if "[[" not in str(text or ""):
        return False
    from src.vault import store as vs
    for link in vs.parse_links(str(text)):
        target = str(link.get("target") or "").strip()
        bare = target[:-3] if target.lower().endswith(".md") else target
        if bare.casefold() in names or bare.rsplit("/", 1)[-1].casefold() in names:
            return True
    return False


def _iso(value: Optional[datetime], all_day: bool) -> Optional[str]:
    if value is None:
        return None
    if all_day:
        return value.date().isoformat()
    from core.database import utc_iso
    return utc_iso(value, z=True)


def _overdue(due: Optional[datetime], all_day: bool, now: datetime) -> bool:
    if due is None:
        return False
    return due.date() < now.date() if all_day else due < now


def _rollup(key: str, label: str, items: List[Dict[str, Any]]) -> Dict[str, Any]:
    from src.constants import TIMELINE_ROLLUP_SHOW
    items.sort(key=lambda it: (it.get("due") is None, it.get("_sort") or datetime.max))
    nxt = next((it for it in items if it.get("due") and not it.get("overdue") and not it.get("past")), None)
    for it in items:
        it.pop("_sort", None)
    return {"key": key, "label": label, "count": len(items), "overdue": sum(1 for it in items if it.get("overdue")),
            "next": {"title": nxt["title"], "due": nxt["due"], "id": nxt["id"]} if nxt else None,
            "items": items[:TIMELINE_ROLLUP_SHOW]}


def tasks(owner, page: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Open tasks scheduled from the page or linking it; a repeating task counts once."""
    from sqlalchemy import or_
    from core.database import SessionLocal, TaskItem
    from src.tasks.store import task_owner
    names = _names(page)
    now = _now()
    out: List[Dict[str, Any]] = []
    with SessionLocal() as db:
        rows = db.query(TaskItem).filter(
            TaskItem.owner == task_owner(owner), TaskItem.deleted_at.is_(None), TaskItem.status == 0,
            TaskItem.draft_at.is_(None),
            or_(TaskItem.wiki_link.isnot(None), TaskItem.title.contains("[["), TaskItem.content.contains("[["),
                TaskItem.desc.contains("[["))).all()
        for row in rows:
            try:
                link = json.loads(row.wiki_link or "{}") or {}
            except ValueError:
                link = {}
            linked = isinstance(link, dict) and link.get("page") == page.get("id")
            if not linked and not any(_links_page(t, names) for t in (row.title, row.content, row.desc)):
                continue
            all_day = bool(row.all_day)
            out.append({"id": row.id, "title": row.title or "", "due": _iso(row.due_at, all_day), "all_day": all_day,
                        "repeat": _repeat(row.rrule), "overdue": _overdue(row.due_at, all_day, now),
                        "_sort": row.due_at})
    return _rollup("tasks", "Tasks", out) if out else None


def calendar(owner, page: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Events whose description links the page; a series counts once (next occurrence shown)."""
    from core.database import CalendarCal, CalendarEvent, SessionLocal
    from src.tools.impl.calendar import calendar_owner
    names = _names(page)
    now = _now()
    out: List[Dict[str, Any]] = []
    with SessionLocal() as db:
        rows = db.query(CalendarEvent).join(CalendarCal).filter(
            CalendarCal.owner == calendar_owner(owner), CalendarEvent.status != "cancelled",
            CalendarEvent.description.contains("[[")).all()
        for ev in rows:
            if not _links_page(ev.description, names):
                continue
            start = ev.dtstart
            repeat = _repeat(ev.rrule)
            if repeat:
                start = _next_occurrence(db, owner, ev, now) or ev.dtstart
            all_day = bool(ev.all_day)
            out.append({"id": ev.uid, "title": ev.summary or "", "due": _iso(start, all_day), "all_day": all_day,
                        "repeat": repeat, "overdue": False, "past": start is not None and start < now,
                        "_sort": start})
    return _rollup("calendar", "Calendar", out) if out else None


def _next_occurrence(db, owner, ev, now: datetime) -> Optional[datetime]:
    try:
        from src.tasks.routes.calendar import _expand_rrule
        occ = _expand_rrule(ev, now, now + timedelta(days=400), db=db, owner=owner)
    except Exception:
        logger.debug("series %s not expanded", ev.uid, exc_info=True)
        return None
    starts = []
    for o in occ:
        try:
            s = datetime.fromisoformat(str(o.get("start") or o.get("dtstart") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        starts.append(s.astimezone(timezone.utc).replace(tzinfo=None) if s.tzinfo else s)
    starts = [s for s in starts if s >= now]
    return min(starts) if starts else None


def for_page(owner, page: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Roll-ups of a subject's page ({id, path, title, aliases}); none without a page."""
    if not page or not page.get("id"):
        return []
    out = []
    for fn in (tasks, calendar):
        try:
            r = fn(owner, page)
        except Exception:
            logger.warning("Timeline %s roll-up failed", fn.__name__, exc_info=True)
            r = None
        if r:
            out.append(r)
    return out
