"""Unread finished chats = seen list ``chats`` (core/seen.py).

A chat is unread when its last stored message is the assistant's and that answer is newer than the owner's
mark of the chat (``at`` = answer time, fp = that time). A tab showing the chat marks it seen
(``POST /api/seen/chats``) when it is opened and when its turn ends while visible.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Set

from core import seen

logger = logging.getLogger(__name__)

SEEN_LIST = "chats"
SEEN_AREA = "chats"
ANSWER_ROLE = "assistant"


def _naive_utc(epoch: float) -> datetime:
    return datetime.fromtimestamp(float(epoch or 0), tz=timezone.utc).replace(tzinfo=None)


def last_answers(db, session_ids: Iterable[str]) -> Dict[str, datetime]:
    """{chat id: time of its last message} for chats whose last stored message is the assistant's."""
    from sqlalchemy import and_, func
    from core.database import ChatMessage
    ids = [str(i) for i in session_ids if i]
    out: Dict[str, datetime] = {}
    for start in range(0, len(ids), 500):
        part = ids[start:start + 500]
        last = (db.query(ChatMessage.session_id.label("sid"), func.max(ChatMessage.timestamp).label("t"))
                .filter(ChatMessage.session_id.in_(part)).group_by(ChatMessage.session_id).subquery())
        rows = (db.query(ChatMessage.session_id, ChatMessage.role, ChatMessage.timestamp)
                .join(last, and_(ChatMessage.session_id == last.c.sid, ChatMessage.timestamp == last.c.t)).all())
        roles: Dict[str, Set[str]] = {}
        for sid, role, ts in rows:
            roles.setdefault(sid, set()).add(role)
            if ts is not None:
                out[sid] = ts
        for sid, have in roles.items():
            if have != {ANSWER_ROLE}:
                out.pop(sid, None)
    return out


def _provider(owner: str, since: float) -> List[Dict[str, Any]]:
    """Chats (not archived) whose last answer may be newer than ``since``."""
    from core.database import Session as DbSession, SessionLocal
    from core.deps import owner_filter
    with SessionLocal() as db:
        q = db.query(DbSession.id).filter(DbSession.archived == False,  # noqa: E712
                                          DbSession.last_message_at != None,  # noqa: E711
                                          DbSession.last_message_at > _naive_utc(since))
        ids = [r[0] for r in owner_filter(q, DbSession, owner or "").all()]
        answers = last_answers(db, ids)
    return [{"id": sid, "at": at} for sid, at in answers.items()]


def unread_ids(owner: Any, session_ids: Iterable[str], *, db=None) -> Set[str]:
    """Ids among ``session_ids`` with an answer the owner has not seen."""
    ids = [str(i) for i in session_ids if i]
    if not ids:
        seen.since(owner, SEEN_LIST)
        return set()
    if db is None:
        from core.database import SessionLocal
        with SessionLocal() as own:
            answers = last_answers(own, ids)
    else:
        answers = last_answers(db, ids)
    rows = [{"id": sid, "at": at} for sid, at in answers.items()]
    seen.annotate(owner, SEEN_LIST, rows)
    return {r["id"] for r in rows if r.get("seen_state")}


def mark_seen(owner: Any, session_id: str) -> int:
    """Mark one chat seen (its current answer)."""
    return seen.mark(owner, SEEN_LIST, [session_id])


def register() -> None:
    seen.register_list(SEEN_LIST, _provider, area=SEEN_AREA)


register()
