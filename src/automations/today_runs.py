"""Latest run per automation for the home / Today card."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

from src.constants import AUTOMATION_RESULTS_WINDOW_DAYS, HOME_AUTOMATION_SUMMARY_CHARS

FINISHED = ("success", "partial", "error", "failed", "aborted")
BAD = ("partial", "error", "failed")
_WORDS = {"success": "Done", "partial": "Partial", "error": "Failed", "failed": "Failed", "aborted": "Stopped"}
_MARKUP = re.compile(r"^(?:#{1,6}\s+|>\s*|[-*+]\s+|\d+[.)]\s+)+")
_EMPHASIS = re.compile(r"\*\*|__|`")


def _naive_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def summary(run) -> str:
    """First text line of the result (error when failed), markup trimmed, clipped."""
    text = run.error if run.status in ("error", "failed", "aborted") and run.error else (run.result or run.error or "")
    from src.automations.messages import NO_MESSAGE_WORDS, no_message
    if run.status in ("success", "partial") and no_message(getattr(run, "details", None)):
        return NO_MESSAGE_WORDS
    for line in str(text).splitlines():
        line = _EMPHASIS.sub("", _MARKUP.sub("", line.strip())).strip()
        if line:
            from core.text_clip import clip
            return clip(line, HOME_AUTOMATION_SUMMARY_CHARS)
    return ""


def _has_message(run) -> bool:
    from src.automations.messages import messages_of
    return run.status in ("success", "partial") and bool(messages_of(getattr(run, "details", None)))


def _changes(run) -> int:
    from src.automations import run_changes
    try:
        details = json.loads(run.details) if run.details else {}
    except (TypeError, ValueError):
        details = {}
    return run_changes.count(details if isinstance(details, dict) else {})


def status_label(run) -> str:
    if run.status in ("success", "partial") and str(run.delivery_status or "").startswith("failed"):
        return "Not delivered"
    return _WORDS.get(run.status, run.status or "Done")


def latest(owner: str, tz, limit: int) -> Dict[str, Any]:
    """Newest finished run of each automation that finished today (``tz`` day) or is still unread.

    Automations with notifications off (built-ins) count only by their failed runs.

    ``count`` = automations listed in all, ``unread`` = how many of those latest runs are unread.
    """
    from sqlalchemy import and_, func, or_
    from core.database import Automation, AutomationRun, SessionLocal, utcnow_naive

    now = datetime.now(timezone.utc).astimezone(tz)
    midnight = _naive_utc(now.replace(hour=0, minute=0, second=0, microsecond=0))
    since = utcnow_naive() - timedelta(days=AUTOMATION_RESULTS_WINDOW_DAYS)
    mine = Automation.owner == owner if owner else or_(Automation.owner.is_(None), Automation.owner == "")
    loud = or_(Automation.notifications_enabled.is_(True), Automation.notifications_enabled.is_(None),
               AutomationRun.status.in_(BAD))
    from src.automations.results import new_run_ids
    unread = new_run_ids(owner)
    window = and_(AutomationRun.status.in_(FINISHED), AutomationRun.finished_at.isnot(None), loud,
                  AutomationRun.dry_run.isnot(True),
                  or_(AutomationRun.finished_at >= midnight,
                      and_(AutomationRun.id.in_(sorted(unread)), AutomationRun.finished_at >= since)))
    with SessionLocal() as db:
        newest = (db.query(AutomationRun.automation_id.label("aid"),
                           func.max(AutomationRun.finished_at).label("at"))
                  .join(Automation, Automation.id == AutomationRun.automation_id)
                  .filter(mine, window).group_by(AutomationRun.automation_id).subquery())
        rows = (db.query(AutomationRun, Automation)
                .join(newest, and_(AutomationRun.automation_id == newest.c.aid,
                                   AutomationRun.finished_at == newest.c.at))
                .join(Automation, Automation.id == AutomationRun.automation_id)
                .filter(window)
                .order_by(AutomationRun.finished_at.desc(), AutomationRun.id).all())
        seen, items = set(), []
        for run, auto in rows:
            if auto.id in seen:
                continue
            seen.add(auto.id)
            items.append({
                "run_id": run.id, "automation_id": auto.id, "name": auto.name or "Automation",
                "status": run.status, "status_label": status_label(run),
                "bad": run.status in BAD or str(run.delivery_status or "").startswith("failed"),
                "summary": summary(run), "changes": _changes(run),
                "message": _has_message(run),
                "finished_at": run.finished_at.isoformat() + "Z", "unread": run.id in unread,
            })
    return {"day": now.date().isoformat(), "count": len(items),
            "unread": sum(1 for i in items if i["unread"]), "items": items[:limit],
            "as_of": datetime.now(timezone.utc).timestamp()}
