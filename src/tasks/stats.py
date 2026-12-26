"""Tasks Stats view (T16): completions per day (heatmap), streaks, open / overdue per list.

From ``completed_at`` of done tasks (TickTick completions arrive the same way after a pull); a repeating task
that rolled on counts its last completion (``undo_at``). Days in the viewer's zone. Notes and drafts never count.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo

from src.constants import TASK_STATS_DAYS, TASK_STATS_DAYS_MAX


def _day(moment: datetime, tz: tzinfo) -> date:
    return moment.replace(tzinfo=timezone.utc).astimezone(tz).date()


def _streaks(days: set, today: date) -> tuple[int, int]:
    """(current, best): current counts back from today, or from yesterday when today has none yet."""
    best = run = 0
    prev = None
    for d in sorted(days):
        run = run + 1 if prev is not None and d == prev + timedelta(days=1) else 1
        best = max(best, run)
        prev = d
    cur = 0
    probe = today if today in days else today - timedelta(days=1)
    while probe in days:
        cur += 1
        probe -= timedelta(days=1)
    return cur, best


def compute(db, owner: str, *, days: int = TASK_STATS_DAYS, viewer_tz: tzinfo = timezone.utc,
            now: datetime | None = None) -> dict:
    from core.database import TaskItem
    from src.tasks import store
    days = max(7, min(int(days or TASK_STATS_DAYS), TASK_STATS_DAYS_MAX))
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(viewer_tz).date()
    start = today - timedelta(days=days - 1)
    since = datetime.combine(start, datetime.min.time()) - timedelta(days=1)
    rows = (db.query(TaskItem.list_id, TaskItem.status, TaskItem.completed_at, TaskItem.undo_at, TaskItem.kind)
            .filter(TaskItem.owner == owner, TaskItem.deleted_at.is_(None), TaskItem.draft_at.is_(None))
            .filter(((TaskItem.status == 2) & (TaskItem.completed_at >= since))
                    | ((TaskItem.status == 0) & (TaskItem.undo_at >= since))
                    | ((TaskItem.status == -1) & (TaskItem.completed_at >= since)))
            .all())
    per_day: dict[date, int] = {}
    done_by_list: dict[str, int] = {}
    wont = 0
    for list_id, status, completed_at, undo_at, kind in rows:
        if kind == "note":
            continue
        when = completed_at if int(status or 0) != 0 else undo_at
        if when is None:
            continue
        d = _day(when, viewer_tz)
        if not start <= d <= today:
            continue
        if int(status or 0) == -1:
            wont += 1
            continue
        per_day[d] = per_day.get(d, 0) + 1
        done_by_list[list_id] = done_by_list.get(list_id, 0) + 1
    lists = {l.id: l for l in store.load_lists(db, owner, include_closed=True)}
    open_by = store.open_counts(db, owner)
    overdue_rows = store.query_items(db, owner, "overdue", viewer_tz=viewer_tz, now=now, limit=None)
    overdue_by: dict[str, int] = {}
    for r in overdue_rows:
        overdue_by[r.list_id] = overdue_by.get(r.list_id, 0) + 1
    per_list = []
    for lid in set(open_by) | set(done_by_list) | set(overdue_by):
        lst = lists.get(lid)
        if lst is None or lst.kind == "note":
            continue
        per_list.append({"id": lid, "name": lst.name, "color": lst.color, "open": open_by.get(lid, 0),
                         "overdue": overdue_by.get(lid, 0), "done": done_by_list.get(lid, 0),
                         "closed": bool(lst.closed)})
    per_list.sort(key=lambda x: (-x["open"], -x["done"], (x["name"] or "").casefold()))
    current, best = _streaks(set(per_day), today)
    week = sum(n for d, n in per_day.items() if d > today - timedelta(days=7))
    open_tasks = sum(x["open"] for x in per_list)
    return {
        "days": days, "start": start.isoformat(), "end": today.isoformat(),
        "completed": [{"day": d.isoformat(), "count": n} for d, n in sorted(per_day.items())],
        "total": sum(per_day.values()), "today": per_day.get(today, 0), "week": week, "wont_do": wont,
        "streak": {"current": current, "best": best},
        "open": open_tasks, "overdue": len(overdue_rows), "lists": per_list,
    }
