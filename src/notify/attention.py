"""Inbox attention: what a notification asks of the user.

One definition for the web inbox, the phone payloads and every badge:
- ``routine``: a routine success (entry ``data.silent``): listed, never pings, never counts;
- ``info``: the rest, read-only.
Read from the entry's kind / source / status / data only, never its text."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from src.constants import (NOTIFY_ALERT_SOURCES, NOTIFY_ALERT_STATUSES, NOTIFY_ALERTS_MAX, NOTIFY_DECISION_KINDS)

ACTION, INFO, ROUTINE = "action", "info", "routine"
ALERTS_SOURCE = "alerts"
_STATUS_HEAD = {"error": "Automation failed", "delivery_failed": "Result not delivered"}


def _is_notify(item: Dict[str, Any]) -> bool:
    return str(item.get("automation_id") or "").startswith("notify:")


def is_decision(item: Dict[str, Any]) -> bool:
    """Ping of a decision a Needs-you source lists (approval, question, plan, card, held automation call)."""
    return item.get("kind") in NOTIFY_DECISION_KINDS or (
        not _is_notify(item) and item.get("status") == "needs_approval")


def is_alert(item: Dict[str, Any]) -> bool:
    """A failure the entry alone reports: automation entries by status, ``notify()`` entries by source."""
    if is_decision(item):
        return False
    if _is_notify(item):
        return item.get("source") in NOTIFY_ALERT_SOURCES
    return item.get("status") in NOTIFY_ALERT_STATUSES


def is_routine(item: Dict[str, Any]) -> bool:
    data = item.get("data")
    return isinstance(data, dict) and bool(data.get("silent"))


def of(item: Dict[str, Any]) -> str:
    """``action`` / ``routine`` / ``info`` of a feed entry (``feed.item_dict`` shape)."""
    if is_decision(item) or is_alert(item):
        return ACTION
    return ROUTINE if is_routine(item) else INFO


def headline(item: Dict[str, Any]) -> str:
    head = "" if _is_notify(item) else _STATUS_HEAD.get(str(item.get("status") or ""), "")
    title = str(item.get("title") or "Notification")
    return f"{head}: {title}" if head else title


# ── Needs-you source "alerts" ─────────────────────────────────────────────

def _owner_col(column, owner: str):
    return column == owner if owner else column.is_(None)


def unread_alerts(owner: str, limit: int = NOTIFY_ALERTS_MAX) -> List[Dict[str, Any]]:
    """Owner's unread alert entries (web ones), newest first."""
    from sqlalchemy import or_
    from core.database import NotificationFeedItem as F, SessionLocal
    from src.notify import feed
    with SessionLocal() as db:
        rows = (db.query(F).filter(_owner_col(F.owner, owner), F.read_at.is_(None), F.web.is_(True),
                                   or_(F.source.in_(NOTIFY_ALERT_SOURCES), F.status.in_(NOTIFY_ALERT_STATUSES)))
                .order_by(F.id.desc()).limit(max(1, int(limit))).all())
        items = [feed.item_dict(r) for r in rows]
    return [i for i in items if is_alert(i)]


def needs_you_items(owner: str) -> Tuple[int, List[Dict[str, Any]]]:
    """Provider of the Needs-you source ``alerts``: one row per unread failure; Dismiss = read, Undo = unread."""
    out = []
    for it in unread_alerts(owner):
        link = {"kind": "notification", "id": it["id"], "url": it.get("url") or "",
                "automation_id": it.get("automation_id") or ""}
        row: Dict[str, Any] = {"id": str(it["id"]), "title": headline(it), "detail": it.get("summary") or "",
                               "at": it.get("created_at"), "snooze": False, "link": link}
        if it.get("chat_id"):
            row["scope"] = {"session_id": it["chat_id"]}
        out.append(row)
    return len(out), out


def _feed_id(item_id: Any) -> Optional[int]:
    try:
        return int(str(item_id))
    except (TypeError, ValueError):
        return None


def dismiss(owner: str, item_id: str) -> bool:
    from src.notify import feed
    fid = _feed_id(item_id)
    return bool(fid is not None and feed.mark_read(owner or None, ids=[fid]))


def restore(owner: str, item_id: str) -> bool:
    from src.notify import feed
    fid = _feed_id(item_id)
    return bool(fid is not None and feed.mark_unread(owner or None, [fid]))
