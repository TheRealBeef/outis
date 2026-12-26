"""chat-side endings for Running > Activity.

One table (``activity_events``): a helper finished / stopped / failed, a goal met / stopped / ended at a limit,
a plan done, a research run ended, a project lead run ended. Each ending site calls ``record`` once; it never
raises. Rows ping area ``activity`` through the table's live-feed mapping (src/app/live_events.py).
Activity lists them beside automation runs; "New" comes from the seen list ``activity`` (src/app/routes/activity.py).
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Dict, List, Optional

from src.constants import (ACTIVITY_EVENT_DEDUPE_SECONDS, ACTIVITY_EVENT_KINDS, ACTIVITY_EVENT_STATES,
                           ACTIVITY_EVENTS_KEEP_DAYS, ACTIVITY_LOG_LIMIT, ACTIVITY_STATE_LABELS)

logger = logging.getLogger(__name__)

ID_PREFIX = "ev:"
_TITLE_CHARS = 160
_DETAIL_CHARS = 400


def _owner(owner: Any) -> str:
    return str(owner or "").strip()


def _flat(text: Any, n: int) -> str:
    out = " ".join(str(text or "").split())
    return out if len(out) <= n else out[:n - 1].rstrip() + "…"


def _db():
    from core.database import ActivityEvent, get_db_session
    return ActivityEvent, get_db_session


def _project_of(db, session_id: Optional[str]) -> Optional[str]:
    if not session_id:
        return None
    from core.database import ProjectChat
    row = db.query(ProjectChat.project_id).filter(ProjectChat.session_id == session_id).first()
    return str(row[0]) if row and row[0] else None


def public(row) -> Dict[str, Any]:
    """Event row as the API shows it."""
    return {"id": row.id, "key": ID_PREFIX + row.id, "kind": row.kind, "ref": row.ref or "",
            "session_id": row.session_id or None, "project_id": row.project_id or None, "state": row.state,
            "label": ACTIVITY_STATE_LABELS.get(row.state, row.state), "title": row.title or "",
            "detail": row.detail or "", "href": row.href or "", "at": float(row.at)}


def record(owner: Any, kind: str, state: str, *, ref: Any = "", session_id: Optional[str] = None,
           project_id: Optional[str] = None, title: Any = "", detail: Any = "", href: Optional[str] = None,
           at: Optional[float] = None) -> Optional[str]:
    """Log one ending; returns the event id, None when skipped (bad kind / state, a repeat, an error).

    ``href`` defaults to the chat (``#open=chat:<id>``); ``project_id`` to the chat's project.
    The same ending of the same thing within ACTIVITY_EVENT_DEDUPE_SECONDS is one row.
    """
    try:
        if kind not in ACTIVITY_EVENT_KINDS or state not in ACTIVITY_EVENT_STATES:
            logger.debug("activity event skipped: %s / %s", kind, state)
            return None
        Event, get_db_session = _db()
        owner, ref = _owner(owner), str(ref or "")[:200]
        now = time.time() if at is None else float(at)
        sid = str(session_id or "") or None
        with get_db_session() as db:
            if ref:
                last = (db.query(Event).filter(Event.owner == owner, Event.kind == kind, Event.ref == ref)
                        .order_by(Event.at.desc()).first())
                if last is not None and last.state == state and now - float(last.at) < ACTIVITY_EVENT_DEDUPE_SECONDS:
                    return None
            row = Event(id=uuid.uuid4().hex, owner=owner, kind=kind, ref=ref, session_id=sid,
                        project_id=str(project_id or "") or _project_of(db, sid), state=state,
                        title=_flat(title, _TITLE_CHARS), detail=_flat(detail, _DETAIL_CHARS),
                        href=str(href if href is not None else (f"#open=chat:{sid}" if sid else ""))[:300], at=now)
            db.add(row)
            return row.id
    except Exception:
        logger.warning("activity event not recorded (%s %s)", kind, state, exc_info=True)
        return None


def events(owner: Any, *, limit: int = ACTIVITY_LOG_LIMIT, before: Optional[float] = None,
           since: Optional[float] = None) -> List[Dict[str, Any]]:
    """Owner's events, newest first; ``before`` / ``since`` = epoch bounds (exclusive)."""
    Event, get_db_session = _db()
    limit = max(1, min(int(limit or ACTIVITY_LOG_LIMIT), ACTIVITY_LOG_LIMIT))
    with get_db_session() as db:
        q = db.query(Event).filter(Event.owner == _owner(owner))
        if before is not None:
            q = q.filter(Event.at < float(before))
        if since is not None:
            q = q.filter(Event.at > float(since))
        return [public(r) for r in q.order_by(Event.at.desc(), Event.id).limit(limit).all()]


def seen_items(owner: Any, since: float) -> List[Dict[str, Any]]:
    """Seen-list items (``ev:<id>``, at) of events after ``since``."""
    Event, get_db_session = _db()
    with get_db_session() as db:
        rows = (db.query(Event.id, Event.at).filter(Event.owner == _owner(owner), Event.at > float(since or 0))
                .all())
    return [{"id": ID_PREFIX + rid, "at": float(at)} for rid, at in rows]


def prune(days: Optional[float] = None, *, now: Optional[float] = None) -> int:
    """Drop events older than ``days`` (default ACTIVITY_EVENTS_KEEP_DAYS). Returns how many."""
    Event, get_db_session = _db()
    cutoff = (time.time() if now is None else float(now)) - float(ACTIVITY_EVENTS_KEEP_DAYS if days is None
                                                                   else days) * 86400
    with get_db_session() as db:
        return int(db.query(Event).filter(Event.at < cutoff).delete(synchronize_session=False) or 0)


def forget_session(session_id: Any, *_args: Any, **_kw: Any) -> int:
    """``session.deleted``: drop the chat's events (its links would lead nowhere)."""
    sid = str(session_id or "")
    if not sid:
        return 0
    try:
        Event, get_db_session = _db()
        with get_db_session() as db:
            return int(db.query(Event).filter(Event.session_id == sid).delete(synchronize_session=False) or 0)
    except Exception:
        logger.warning("activity events of %s not removed", sid, exc_info=True)
        return 0


def forget_project(project_id: Any) -> int:
    """Project purge: drop its events (chat-less ones too; their links would lead nowhere)."""
    pid = str(project_id or "")
    if not pid:
        return 0
    try:
        Event, get_db_session = _db()
        with get_db_session() as db:
            return int(db.query(Event).filter(Event.project_id == pid).delete(synchronize_session=False) or 0)
    except Exception:
        logger.warning("activity events of project %s not removed", pid, exc_info=True)
        return 0


def forget_links(*hrefs: str) -> int:
    """Purged item (automation, research report): drop events whose link opens it (exact, or with extra ``&``
    params); their links would open an empty window."""
    hrefs = tuple(str(h) for h in hrefs if h)
    if not hrefs:
        return 0
    try:
        from sqlalchemy import or_
        Event, get_db_session = _db()
        conds = []
        for h in hrefs:
            esc = h.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            conds += [Event.href == h, Event.href.like(esc + "&%", escape="\\")]
        with get_db_session() as db:
            return int(db.query(Event).filter(or_(*conds)).delete(synchronize_session=False) or 0)
    except Exception:
        logger.warning("activity events of %s not removed", hrefs, exc_info=True)
        return 0
