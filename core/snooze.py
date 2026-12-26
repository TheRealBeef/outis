""""Decide later" for Needs-you items.

One table (``decision_snoozes``), keyed by owner + Needs-you source + item id. A snoozed item leaves Needs you
Now and lists under Later until ``until``; no timer: the next Needs-you read after ``until`` shows it again.
Rows past ``until`` and rows whose item is gone are pruned by ``prune`` (Needs-you ``collect``). Writes ping
area ``needs_you`` through the table's live-feed mapping (src/app/live_events.py).
"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, Iterable, Optional, Tuple

from src.constants import DECIDE_LATER_SECONDS, NEEDS_YOU_TITLE_CHARS

logger = logging.getLogger(__name__)

Key = Tuple[str, str]


def _owner(owner: Any) -> str:
    return str(owner or "").strip()


def _db():
    from core.database import DecisionSnooze, get_db_session
    return DecisionSnooze, get_db_session


def _row(r) -> Dict[str, Any]:
    return {"source": r.source, "id": r.item_id, "title": r.title or "", "until": float(r.until), "at": float(r.at)}


def snooze(owner: Any, source: str, item_id: str, title: str = "", seconds: Optional[float] = None,
           *, now: Optional[float] = None) -> Dict[str, Any]:
    """Snooze one item; again on a snoozed one restarts its clock. Returns ``{source, id, title, until, at}``."""
    from core.text_clip import clip
    Snooze, get_db_session = _db()
    now = time.time() if now is None else float(now)
    until = now + float(DECIDE_LATER_SECONDS if seconds is None else seconds)
    owner, source, item_id = _owner(owner), str(source or ""), str(item_id or "")
    if not source or not item_id:
        raise ValueError("source and id required")
    title = clip(title or "", NEEDS_YOU_TITLE_CHARS, flat=True)
    with get_db_session() as db:
        row = db.get(Snooze, (owner, source, item_id))
        if row is None:
            row = Snooze(owner=owner, source=source, item_id=item_id)
            db.add(row)
        row.title, row.until, row.at = title, until, now
        return {"source": source, "id": item_id, "title": title, "until": until, "at": now}


def wake(owner: Any, source: str, item_id: str) -> bool:
    """Bring back now ("Bring back", Undo of Decide later). True when a snooze was there."""
    Snooze, get_db_session = _db()
    with get_db_session() as db:
        row = db.get(Snooze, (_owner(owner), str(source or ""), str(item_id or "")))
        if row is None:
            return False
        db.delete(row)
        return True


drop = wake


def active(owner: Any, *, now: Optional[float] = None) -> Dict[Key, Dict[str, Any]]:
    """{(source, id): row} of the owner's snoozes still running."""
    Snooze, get_db_session = _db()
    now = time.time() if now is None else float(now)
    with get_db_session() as db:
        rows = db.query(Snooze).filter(Snooze.owner == _owner(owner), Snooze.until > now).all()
        return {(r.source, r.item_id): _row(r) for r in rows}


def until_of(owner: Any, source: str, *, now: Optional[float] = None) -> Dict[str, float]:
    """{item id: until} of one source's running snoozes (feature lists show "Later · back <time>")."""
    return {i: row["until"] for (s, i), row in active(owner, now=now).items() if s == source}


def prune(owner: Any = None, live: Optional[Dict[str, Iterable[str]]] = None, *, now: Optional[float] = None) -> int:
    """Drop rows past ``until`` (every owner when ``owner`` is None) and, with ``live`` = {source: current item
    ids} for one owner, that owner's rows of those sources whose item is gone. Returns rows dropped."""
    Snooze, get_db_session = _db()
    now = time.time() if now is None else float(now)
    n = 0
    try:
        with get_db_session() as db:
            q = db.query(Snooze).filter(Snooze.until <= now)
            if owner is not None:
                q = q.filter(Snooze.owner == _owner(owner))
            for r in q.all():
                db.delete(r)
                n += 1
            if owner is not None and live:
                ids = {s: {str(i) for i in v} for s, v in live.items()}
                for r in db.query(Snooze).filter(Snooze.owner == _owner(owner), Snooze.source.in_(list(ids))).all():
                    if r.item_id not in ids[r.source]:
                        db.delete(r)
                        n += 1
    except Exception:
        logger.debug("snooze prune failed", exc_info=True)
        return 0
    return n
