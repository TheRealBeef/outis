"""Automation results: which finished runs count as New in Running > Activity (seen list ``activity``,
src/app/routes/activity.py). Not a Needs-you source (Needs you = decisions only).

Counted: every finished model run and every failure in the last ``AUTOMATION_RESULTS_WINDOW_DAYS``; action
automations only when they changed something or went wrong; infra built-ins never; superseded retry
attempts never; automations with ``needs_you`` off never. Read / unread lives in the seen service.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

RESULT_STATUSES = ("success", "partial", "error", "failed", "aborted")
BAD_STATUSES = ("partial", "error", "failed")
STATUS_WORDS = {"success": "Done", "partial": "Partial", "error": "Failed", "failed": "Failed", "aborted": "Stopped"}


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _owner_eq(column, owner: str):
    """``column`` belongs to ``owner`` ("" also matches NULL)."""
    return column == owner if owner else ((column.is_(None)) | (column == ""))


def _query(db, owner: str, after: Optional[float] = None):
    from datetime import timedelta
    from sqlalchemy import or_
    from core.database import Automation, AutomationRun, utcnow_naive
    from src.constants import AUTOMATION_INFRA_ACTIONS, AUTOMATION_RESULTS_WINDOW_DAYS
    since = utcnow_naive() - timedelta(days=AUTOMATION_RESULTS_WINDOW_DAYS)
    if after is not None:
        since = max(since, datetime.fromtimestamp(float(after), timezone.utc).replace(tzinfo=None))
    return (db.query(AutomationRun, Automation.name, Automation.automation_type, Automation.retry_attempt)
            .join(Automation, Automation.id == AutomationRun.automation_id)
            .filter(_owner_eq(Automation.owner, owner), Automation.needs_you.isnot(False),
                    AutomationRun.status.in_(RESULT_STATUSES),
                    AutomationRun.dry_run.isnot(True),
                    AutomationRun.finished_at.isnot(None),
                    AutomationRun.finished_at > since if after is not None else AutomationRun.finished_at >= since,
                    # infra built-ins never list
                    or_(Automation.automation_type.is_(None), Automation.automation_type != "action",
                        Automation.action.is_(None), Automation.action.notin_(AUTOMATION_INFRA_ACTIONS))))


def _superseded(db, rows, cache: Optional[Dict[str, Any]] = None) -> set:
    """Run ids not the last attempt of a retry chain. ``cache``: per-automation start maxima across pages."""
    from core.database import AutomationRun
    cache = {} if cache is None else cache
    ids = {run.automation_id for run, *_ in rows} - set(cache)
    if ids:
        for tid in ids:
            cache[tid] = ({}, None)
        for tid, att, started in (db.query(AutomationRun.automation_id, AutomationRun.attempt, AutomationRun.started_at)
                                  .filter(AutomationRun.automation_id.in_(list(ids)), AutomationRun.status != "queued").all()):
            if started is None:
                continue
            per_att, newest = cache[tid]
            a = int(att or 1)
            if per_att.get(a) is None or started > per_att[a]:
                per_att[a] = started
            cache[tid] = (per_att, started if newest is None or started > newest else newest)
    out = set()
    for run, _name, _type, retry_attempt in rows:
        att = int(getattr(run, "attempt", 1) or 1)
        per_att, newest = cache.get(run.automation_id) or ({}, None)
        nxt = per_att.get(att + 1)
        if nxt is not None and run.started_at is not None and nxt > run.started_at:
            out.add(run.id)
            continue
        if (run.status in BAD_STATUSES and int(retry_attempt or 0) >= att and newest is not None
                and run.started_at is not None and run.started_at >= newest):
            out.add(run.id)
    return out


def _changes(run, automation_type: str) -> Optional[int]:
    """Run's change count if listed, else None (action runs: only with changes or trouble)."""
    from src.automations import run_changes
    bad = run.status in BAD_STATUSES or str(run.delivery_status or "").startswith("failed")
    try:
        details = json.loads(run.details) if run.details else {}
    except (TypeError, ValueError):
        details = {}
    n = run_changes.count(details if isinstance(details, dict) else {})
    if (automation_type or "llm") == "action":
        return n if (n or bad) else None
    return n


def listed(owner: str, after: Optional[float] = None) -> List[Tuple[Any, int, str]]:
    """(run, change count, automation name) of runs that count as results, newest first; ``after`` = epoch:
    finished after it only."""
    from core.database import AutomationRun
    from src.constants import AUTOMATION_RESULTS_SCAN_ROWS
    from itertools import islice
    from sqlalchemy.orm import load_only
    out: List[Tuple[Any, int, str]] = []
    db = _db()
    try:
        q = (_query(db, str(owner or ""), after)
             .options(load_only(AutomationRun.id, AutomationRun.automation_id, AutomationRun.started_at,
                                AutomationRun.finished_at, AutomationRun.status, AutomationRun.attempt,
                                AutomationRun.delivery_status, AutomationRun.details))
             .order_by(AutomationRun.finished_at.desc(), AutomationRun.id)
             .yield_per(AUTOMATION_RESULTS_SCAN_ROWS))
        starts: Dict[str, Any] = {}
        it = iter(q)
        while rows := list(islice(it, AUTOMATION_RESULTS_SCAN_ROWS)):
            skip = _superseded(db, rows, starts)
            for run, name, automation_type, _retry in rows:
                if run.id in skip:
                    continue
                n = _changes(run, automation_type)
                if n is not None:
                    out.append((run, n, name))
    finally:
        db.close()
    return out


def not_delivered(run) -> bool:
    """Undelivered success = partial with delivery_status "failed: ..."."""
    return run.status in ("success", "partial") and str(run.delivery_status or "").startswith("failed")


def result_item(run, n: int, name: str) -> Dict[str, Any]:
    word = STATUS_WORDS.get(run.status, run.status or "Done")
    if not_delivered(run):
        word = "Not delivered"
    what = f"{n} change{'s' if n != 1 else ''}" if n else "no changes"
    return {"id": run.id, "title": name or "Automation", "detail": f"{word} · {what}",
            "link": {"kind": "automation_run", "automation_id": run.automation_id, "run_id": run.id}}


RUN_PREFIX = "run:"
LIST_KEY = "activity"


def _epoch(dt) -> Optional[float]:
    return dt.replace(tzinfo=timezone.utc).timestamp() if dt is not None else None


def seen_items(owner: Any, since: float) -> List[Dict[str, Any]]:
    """Seen-list items (``run:<id>``, finished time) of result runs finished after ``since``."""
    return [{"id": RUN_PREFIX + run.id, "at": _epoch(run.finished_at)} for run, _n, _name in listed(owner, since)]


def _activity_items(owner: str, since: float) -> List[Dict[str, Any]]:
    from core import activity_log
    return seen_items(owner, since) + activity_log.seen_items(owner, since)


def register_list() -> None:
    """Seen list ``activity`` (area ``activity``): ``run:<id>`` result runs + ``ev:<id>`` endings."""
    from core import seen
    from src.constants import ACTIVITY_PING_AREA
    seen.register_list(LIST_KEY, _activity_items, area=ACTIVITY_PING_AREA)


def new_run_ids(owner: Any) -> set:
    """Run ids New in Activity for ``owner`` (empty when the list is not registered or fails)."""
    from core import seen
    if not seen.known(LIST_KEY):
        return set()
    try:
        items = seen.state(str(owner or ""), LIST_KEY)["items"]
    except Exception:
        logger.debug("activity seen state not read", exc_info=True)
        return set()
    return {i["id"][len(RUN_PREFIX):] for i in items if str(i["id"]).startswith(RUN_PREFIX)}


def mark_seen(owner: Any, run_ids: List[str]) -> int:
    """Opened / dismissed runs leave Activity New (no-op for runs that do not count)."""
    from core import seen
    ids = [RUN_PREFIX + str(i) for i in run_ids or [] if i]
    if not ids or not seen.known(LIST_KEY):
        return 0
    try:
        return seen.mark(str(owner or ""), LIST_KEY, ids)
    except Exception:
        logger.debug("runs not marked seen", exc_info=True)
        return 0
