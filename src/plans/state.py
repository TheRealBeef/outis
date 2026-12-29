"""What a chat does with the next message (``auto`` | ``ask`` | ``plan`` | ``goal`` | ``research``), per chat.

NULL / unknown = auto. A running goal owns the chat: the type is ``goal`` and no change of type touches it
(only Stop ends a goal, src/agent/goals.py). A stored ``goal`` / ``research`` waits for the user's next message,
which starts it. ``plan_approval``: who approves a Plan chat's plan (``ask`` = the user, ``auto`` = auto-review,
NULL = the approval setting). ``plan_state_by``: ``agent`` = the agent picked the type; ``undo`` = the user took
the agent's switch back, so it only suggests from then on.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional, Tuple

from src.constants import LEGACY_PLAN_STATES, PLAN_APPROVALS, PLAN_STATE_DEFAULT, PLAN_STATES

logger = logging.getLogger(__name__)
KEEP = object()
BY_AGENT, BY_UNDO = "agent", "undo"


def parse(value: Any) -> Tuple[Optional[str], Any]:
    """(known state or None, approval an older value carried or KEEP)."""
    v = str(value or "").strip().lower()
    if v in LEGACY_PLAN_STATES:
        return LEGACY_PLAN_STATES[v]
    return (v if v in PLAN_STATES else None), KEEP


def clean(value: Any) -> Optional[str]:
    """Known state or None."""
    return parse(value)[0]


def clean_approval(value: Any) -> Optional[str]:
    v = str(value or "").strip().lower()
    return v if v in PLAN_APPROVALS else None


def _row(db, session_id: str, owner: Any):
    from core.database import Session as DBSession
    q = db.query(DBSession).filter(DBSession.id == session_id)
    return (q.filter(DBSession.owner == owner) if owner else q).first()


def default_approval() -> str:
    """Who approves a plan by the approval setting."""
    try:
        from src.trust.approvals.reviewer import review_enabled
        return "auto" if review_enabled() else "ask"
    except Exception:
        return "ask"


def view(session_id: Optional[str], owner: Any = None) -> Dict[str, Any]:
    """``{state, approval, approval_set, by, running}``; ``approval`` = the one that counts. ``owner`` given: only
    the owner's chat, else auto."""
    out = {"state": PLAN_STATE_DEFAULT, "approval": "", "approval_set": False, "by": "", "running": False}
    if session_id:
        try:
            from core.database import SessionLocal
            with SessionLocal() as db:
                row = _row(db, session_id, owner)
                if row is not None:
                    state, approval = parse(row.plan_state)
                    approval = clean_approval(row.plan_approval) or (approval if approval is not KEEP else None)
                    out.update(state=state or PLAN_STATE_DEFAULT, approval=approval or "",
                               approval_set=bool(approval), by=row.plan_state_by or "")
        except Exception:
            logger.warning("chat type not read for %s", session_id, exc_info=True)
        from src.agent import goals
        if goals.active(session_id, owner) is not None:
            out.update(state="goal", running=True)
    out["approval"] = out["approval"] or default_approval()
    return out


def get(session_id: Optional[str], owner: Any = None) -> str:
    """Chat's type; ``goal`` while a goal runs or the next message sets it."""
    return view(session_id, owner)["state"]


def for_resume(session_id: Optional[str], owner: Any = None) -> str:
    """Type of a resumed / continued turn: the chat's own; no goal or research starts there."""
    now = view(session_id, owner)
    return now["state"] if now["running"] or now["state"] in ("ask", "plan") else PLAN_STATE_DEFAULT


def reads_only(session_id: Optional[str], owner: Any = None) -> str:
    """The chat's type when its turns only read now ("" = they may write)."""
    state = get(session_id, owner)
    return state if plan_mode(state, session_id=session_id, owner=owner) else ""


def plan_mode(state: Any, *, session_id: Optional[str] = None, owner: Any = None) -> bool:
    """The turn only reads: Ask always; Plan unless an approved plan is being carried out or the agent itself picked
    Plan (its plan card waits; the user may just answer)."""
    if state == "ask":
        return True
    if state != "plan":
        return False
    if not session_id:
        return True
    from src.plans import store
    return view(session_id, owner)["by"] != BY_AGENT and store.active_plan(owner, session_id) is None


def plan_review(state: Any, session_id: Optional[str], owner: Any = None) -> Optional[bool]:
    """Auto-review decides the turn's plan: True / False, None = by the approval setting. A type the agent picked
    never changes who approves."""
    if state not in ("plan", "goal"):
        return None
    now = view(session_id, owner)
    if now["by"] == BY_AGENT:
        return None
    if state == "goal":
        return True
    return now["approval"] == "auto" if now["approval_set"] else None


def refused(session_id: Optional[str], state: Any) -> str:
    """Why this chat can't have the type ("" = it can)."""
    from core import private_chats
    return private_refusal(state) if private_chats.has(session_id) else ""


def private_refusal(state: Any) -> str:
    from src.constants import CHAT_TYPE_LABELS, PRIVATE_TYPE_REFUSED
    why = PRIVATE_TYPE_REFUSED.get(str(state or ""))
    return f"{CHAT_TYPE_LABELS[state]} is not available in a Nobody chat: {why}." if why else ""


def set(session_id: Optional[str], state: Any, owner: Any = None, *,  # noqa: A001
        approval: Any = KEEP, by: Optional[str] = None) -> Optional[str]:
    """Save the chat's type; returns the one it has now, or None (unknown type / no chat). While a goal runs
    nothing changes. ``by``: "" = the user picked it just now; None = who picked it stays while the type does."""
    state, carried = parse(state)
    if state is None or not session_id:
        return None
    from src.agent import goals
    if goals.active(session_id, owner) is not None:
        return "goal"
    if refused(session_id, state):
        return None
    try:
        from core.database import SessionLocal
        with SessionLocal() as db:
            row = _row(db, session_id, owner)
            if row is None:
                return None
            approval = carried if approval is KEEP else clean_approval(approval)
            same = parse(row.plan_state)[0] or PLAN_STATE_DEFAULT
            if same != state or by is not None:
                row.plan_state, row.plan_state_by = state, by or None
            if approval is not KEEP:
                row.plan_approval = approval
            db.commit()
    except Exception:
        logger.warning("chat type not saved for %s", session_id, exc_info=True)
        return None
    return state


def agent_plan_settled(session_id: Optional[str], owner: Any = None) -> None:
    """The plan the agent switched the chat for is approved or dropped: back to Auto. The user's Plan stays."""
    now = view(session_id, owner)
    if now["state"] == "plan" and now["by"] == BY_AGENT:
        set(session_id, PLAN_STATE_DEFAULT, owner)
