"""/api/home dashboard reads, scoped to signed-in user."""
from __future__ import annotations

import asyncio
from datetime import datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request

from src.settings.user_time import browser_timezone, user_timezone
from core.deps import effective_user, get_current_user, owner_of, require_user
from src.constants import HOME_DASHBOARD_PREF_KEY
from src.ui import home_dashboard as hd


def _layout_for(request: Request) -> dict:
    from src.settings.routes.prefs import _load_for_user
    return hd.stored_layout(_load_for_user(get_current_user(request)).get(HOME_DASHBOARD_PREF_KEY))


def _task_row(item: dict, today: str) -> dict:
    return {"id": item["id"], "title": item["title"], "list": item.get("list"), "day": item.get("day"),
            "start": item.get("start"), "due": item.get("due"), "all_day": item.get("all_day"), "priority": item.get("priority"),
            "repeat": item.get("repeat"), "overdue": bool(item.get("day") and item["day"] < today)}


def _agenda_row(entry: dict, is_task: bool) -> dict:
    row = {"kind": "task" if is_task else "event", "title": entry.get("summary") or "",
           "start": entry.get("dtstart"), "end": entry.get("dtend"), "all_day": bool(entry.get("all_day")),
           "day": entry.get("day")}
    if is_task:
        row.update(id=entry.get("todo_id"), list=entry.get("list"), priority=entry.get("priority"))
    else:
        row.update(id=entry.get("series_uid") or entry.get("uid"), uid=entry.get("uid"),
                   calendar=entry.get("calendar"), location=entry.get("location") or "")
    return row


def merge_today(due: list, feed: list, events: list, *, day: str, days: int, limit: int, moment) -> dict:
    """Today rows + agenda rows -> one ordered list. Overdue first; then per day all-day events, timed tasks
    and events by time, untimed tasks. A task shows once (first place wins)."""
    seen: set = set()
    keyed = []
    for t in due:
        seen.add(t["id"])
        row = {**t, "kind": "task", "day": t["day"] if t["overdue"] else max(t["day"] or day, day)}
        at = t.get("start") or t.get("due")
        if t["overdue"]:
            key = (0, t["day"] or "", 0, at or "")
        elif t.get("all_day") or not at:
            key = (1, row["day"], 2, "")
        else:
            key = (1, row["day"], 1, moment(at, False).astimezone(timezone.utc).isoformat())
        keyed.append((key, row))
    n_events = 0
    for e in feed + events:
        is_task = bool(e.get("is_todo"))
        if is_task and (e.get("todo_id") in seen or not e.get("todo_id")):
            continue
        if is_task:
            seen.add(e["todo_id"])
        else:
            n_events += 1
        row = _agenda_row(e, is_task)
        row["overdue"] = False
        if row["all_day"]:
            key = (1, row["day"] or day, 0 if not is_task else 2, "")
        else:
            key = (1, row["day"] or day, 1, moment(row["start"], False).astimezone(timezone.utc).isoformat())
        keyed.append((key, row))
    keyed.sort(key=lambda pair: pair[0])
    items = [r for _k, r in keyed]
    tasks = [r for r in items if r["kind"] == "task"]
    overdue = sum(1 for r in tasks if r.get("overdue"))
    due_today = sum(1 for r in tasks if not r.get("overdue") and r.get("day") == day)
    return {"day": day, "days": days, "count": len(items), "overdue": overdue, "due": due_today,
            "tasks": len(tasks), "events": n_events, "items": items[:limit]}


def setup_home_routes() -> APIRouter:
    router = APIRouter(prefix="/api/home", tags=["home"], dependencies=[Depends(browser_timezone)])

    @router.get("/config")
    async def config(request: Request):
        require_user(request)
        return {"widgets": hd.catalog(), "layout": _layout_for(request)}

    @router.get("/weather")
    async def weather(request: Request):
        owner = require_user(request)
        opts = hd.widget_opts(_layout_for(request), "weather")
        city = (opts.get("city") or "").strip()
        units = opts.get("units") or "metric"
        if not city:
            return {"configured": False}
        answer = await asyncio.to_thread(hd.WEATHER_CACHE.get, owner, city, units)
        return {"configured": True, "city": city, "units": units, **answer}

    @router.get("/today")
    async def today(request: Request, days: int = Query(1, ge=1, le=hd.TODAY_DAYS_MAX),
                    limit: int = Query(5, ge=1, le=hd.ROWS_MAX)):
        """One Today block: today's and overdue tasks, then dated tasks and events of the next ``days``."""
        owner = require_user(request)
        from core.database import SessionLocal
        from src.tasks import store
        from src.tools.impl.calendar import _event_moment, agenda_text
        tz = user_timezone()
        first = datetime.now(timezone.utc).astimezone(tz).date()
        day = first.isoformat()
        lo = datetime.combine(first, time.min, tz).astimezone(timezone.utc).replace(tzinfo=None)
        hi = datetime.combine(first + timedelta(days=days), time.min, tz).astimezone(timezone.utc).replace(tzinfo=None)

        def _read():
            with SessionLocal() as db:
                rows = store.query_items(db, owner, "today", viewer_tz=tz)
                due = [_task_row(i, day) for i in store.serialize(rows, store.lists_by_id(db, owner), tz)]
                _text, feed, events = agenda_text(db, owner, lo, hi, viewer_tz=tz)
            return merge_today(due, feed, events, day=day, days=days, limit=limit,
                               moment=lambda v, all_day: _event_moment(v, all_day, tz))
        return await asyncio.to_thread(_read)

    @router.get("/task-filter")
    async def task_filter(request: Request, limit: int = Query(5, ge=1, le=hd.ROWS_MAX)):
        """The Saved filter card: the filter picked in its options (src/tasks/filters.py card)."""
        owner = require_user(request)
        from src.tasks import filters
        filter_id = (hd.widget_opts(_layout_for(request), "task_filter").get("filter") or "").strip()
        return await asyncio.to_thread(filters.card, owner, filter_id, limit=limit, viewer_tz=user_timezone())

    @router.get("/projects")
    async def home_projects(request: Request, limit: int = Query(5, ge=1, le=hd.ROWS_MAX)):
        """Active projects by last activity, each with a live goal's record (src/app/status.py)."""
        require_user(request)
        owner = owner_of(request, empty="")
        from src.projects import store as projects
        from src.app import status

        def _read():
            rows = projects.list_projects(owner, projects.ACTIVE)
            goals = {r.get("project_id"): r for r in status.for_owner(owner or "")
                     if r.get("kind") == "goal" and r.get("project_id")}
            items = [{"id": p["id"], "name": p["name"], "chats": len(p.get("chat_ids") or []),
                      "last_activity": p.get("last_activity"), "goal": goals.get(p["id"])} for p in rows]
            running = sum(1 for i in items if i["goal"] and i["goal"].get("state") in ("running", "preparing", "queued"))
            waiting = sum(1 for i in items if i["goal"] and i["goal"].get("state") == "waiting_you")
            return {"count": len(items), "running": running, "waiting": waiting, "items": items[:limit]}
        return await asyncio.to_thread(_read)

    @router.get("/automations")
    async def automations(request: Request, limit: int = Query(5, ge=1, le=hd.ROWS_MAX)):
        """Latest run per automation: finished today or still unread."""
        owner = require_user(request)
        from src.automations import today_runs
        return await asyncio.to_thread(today_runs.latest, owner or "", user_timezone(), limit)

    @router.get("/recent-chats")
    async def recent_chats(request: Request, limit: int = Query(5, ge=1, le=hd.ROWS_MAX),
                           detail: str = Query("rows", pattern="^(rows|counts)$")):
        require_user(request)
        user = effective_user(request)
        from sqlalchemy import func, or_
        from core.database import Session as DbSession, SessionLocal
        from src.chat.routes.sessions import _is_hidden_session_name
        from src.chat.private_cleanup import disposable
        from core.deps import owner_filter
        from src.constants import AUTOMATIONS_CHAT_FOLDER
        tz = user_timezone()
        midnight = datetime.combine(datetime.now(timezone.utc).astimezone(tz).date(), time.min, tz)
        day_start = midnight.astimezone(timezone.utc).replace(tzinfo=None)
        week_start = (midnight - timedelta(days=6)).astimezone(timezone.utc).replace(tzinfo=None)

        def _read():
            with SessionLocal() as db:
                last = func.coalesce(DbSession.last_message_at, DbSession.updated_at, DbSession.created_at)
                q = owner_filter(db.query(DbSession).filter(DbSession.archived == False,  # noqa: E712
                                                            DbSession.trashed_at.is_(None),
                                                            or_(DbSession.folder.is_(None),
                                                                DbSession.folder != AUTOMATIONS_CHAT_FOLDER)),
                                 DbSession, user)
                if detail == "counts":
                    week = [(name, stamp) for name, stamp in
                            q.filter(DbSession.message_count > 0)
                            .with_entities(DbSession.name, last)
                            .filter(last >= week_start).all()
                            if not _is_hidden_session_name(name)]
                    return {"today": sum(1 for _n, stamp in week if stamp >= day_start),
                            "week": len(week)}
                chats = []
                rows = q.order_by(last.desc()).limit(limit + 20).all()
                private = disposable(db, [s.id for s in rows])
                for s in rows:
                    if _is_hidden_session_name(s.name) or s.id in private:
                        continue
                    stamp = s.last_message_at or s.updated_at or s.created_at
                    chats.append({"id": s.id, "name": s.name, "mode": s.mode,
                                  "is_important": bool(s.is_important),
                                  "last_message_at": stamp.isoformat() + "Z" if stamp else None})
                    if len(chats) >= limit:
                        break
                return {"chats": chats}
        return await asyncio.to_thread(_read)

    return router
