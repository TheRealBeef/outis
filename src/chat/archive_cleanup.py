"""Archived chats unchanged ``archive_trash_days`` -> Trash.

Never pinned, project or automation chats. Clock = ``sessions.updated_at``.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from src import constants as C
from src.settings.read import setting_int

logger = logging.getLogger(__name__)


def days() -> int:
    """Setting archive_trash_days, 0-3650 (0 = off)."""
    return setting_int("archive_trash_days", 0, 3650)


def run(owner: Optional[str], *, record: Optional[Dict[str, Any]] = None, now: Optional[datetime] = None,
        keep_days: Optional[int] = None) -> Dict[str, Any]:
    """Trash owner's due archived chats. Returns {"trashed", "days", "record"}."""
    from core.database import ProjectChat, Automation, Session, SessionLocal, utcnow_naive
    from src.data import housekeeping_runs, trash
    rec = record if record is not None else housekeeping_runs.new_record("chats")
    d = days() if keep_days is None else max(0, int(keep_days))
    out: Dict[str, Any] = {"trashed": 0, "days": d, "record": rec}
    if d <= 0:
        return out
    cutoff = (now or utcnow_naive()) - timedelta(days=d)
    with SessionLocal() as db:
        q = db.query(Session.id, Session.name, Session.is_important).filter(
            Session.archived == True, Session.trashed_at.is_(None), Session.updated_at <= cutoff)  # noqa: E712
        if owner:
            q = q.filter(Session.owner == owner)
        rows = [(sid, name) for sid, name, pinned in q.all() if not pinned]
        ids = [sid for sid, _n in rows]
        keep = set()
        if ids:
            keep = {r[0] for r in db.query(ProjectChat.session_id).filter(ProjectChat.session_id.in_(ids)).all()}
            keep |= {r[0] for r in db.query(Automation.session_id).filter(Automation.session_id.in_(ids)).all()}
    for sid, name in rows:
        if sid in keep:
            continue
        try:
            trash.trash(owner or None, "chats", sid)
        except Exception as exc:
            logger.debug("archive cleanup: chat %s not trashed: %s", sid, exc)
            continue
        rec.setdefault("undo", []).append({"op": "trash_restore", "source": "chats", "id": sid})
        it = housekeeping_runs.item("trashed", name or "Chat", kind="chat")
        it["step"] = len(rec["undo"]) - 1
        rec.setdefault("items", []).append(it)
        out["trashed"] += 1
    return out
