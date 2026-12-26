"""per-chat Plan state (``auto`` | ``plan`` | ``autoplan`` | ``goal``). NULL / unknown = auto.

``goal`` is never stored: the chat's active ``ChatGoal`` row is the one owner (src/agent/goals.py).
A stored legacy ``goal`` reads as auto.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from src.constants import PLAN_STATE_DEFAULT, PLAN_STATES

logger = logging.getLogger(__name__)


def clean(value: Any) -> Optional[str]:
    """Known state or None."""
    v = str(value or "").strip().lower()
    return v if v in PLAN_STATES else None


def get(session_id: Optional[str], owner: Any = None) -> str:
    """Chat's state (``owner`` given: only owner's chat; else auto). ``goal`` exactly when a goal is active."""
    if not session_id:
        return PLAN_STATE_DEFAULT
    from src.agent import goals
    if goals.active(session_id, owner) is not None:
        return "goal"
    try:
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            q = db.query(DBSession.plan_state).filter(DBSession.id == session_id)
            if owner:
                q = q.filter(DBSession.owner == owner)
            row = q.first()
    except Exception:
        logger.warning("plan state not read for %s", session_id, exc_info=True)
        return PLAN_STATE_DEFAULT
    stored = clean(row[0] if row is not None else None)
    return stored if stored and stored != "goal" else PLAN_STATE_DEFAULT


def for_resume(session_id: Optional[str], owner: Any = None) -> str:
    """Resumed / continued turn state: chat's, never plan (autoplan: no Plan mode, see plan_mode)."""
    state = get(session_id, owner)
    return PLAN_STATE_DEFAULT if state == "plan" else state


def plan_mode(state: Any, *, user_turn: bool) -> bool:
    """Plan mode turn: red always, green only for a user's message."""
    return state == "plan" or (state == "autoplan" and user_turn)


def plan_review(state: Any) -> bool:
    """Auto-review decides the turn's plan (green, orange; any approval mode)."""
    return state in ("autoplan", "goal")


def set(session_id: Optional[str], state: Any, owner: Any = None) -> Optional[str]:  # noqa: A001
    """Save chat's state; returns it, or None (unknown state / no chat).

    ``goal`` stores the auto base (the next user message starts the goal: goals.ensure_started);
    leaving orange ends the active goal and stores the new state in one transaction (goals.leave_control).
    """
    state = clean(state)
    if state is None or not session_id:
        return None
    if state != "goal":
        from src.agent import goals
        if goals.active(session_id, owner) is not None:
            return goals.leave_control(session_id, owner, state)
    base = PLAN_STATE_DEFAULT if state == "goal" else state
    try:
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            q = db.query(DBSession).filter(DBSession.id == session_id)
            if owner:
                q = q.filter(DBSession.owner == owner)
            row = q.first()
            if row is None:
                return None
            if (row.plan_state or None) != base:
                row.plan_state = base
                db.commit()
    except Exception:
        logger.warning("plan state not saved for %s", session_id, exc_info=True)
        return None
    return state
