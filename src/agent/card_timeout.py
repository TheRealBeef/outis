"""auto-review approval card denies itself after ``approval_card_timeout_minutes``.

Wakeup runner pass (``wakeups.tick``) claims cards past ``deny_at``, marks the saved card denied and,
when the chat wants to continue (continued / queued turn, goal, project lead or worker, plan loop),
resumes the turn with the denial as the held call's result through an ``approval_timeout`` wakeup.
Plain attended chat: card ends denied, turn stays ended.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, List, Optional

logger = logging.getLogger(__name__)

KIND = "approval_timeout"
NOTE = "An approval card timed out unanswered; its call did not run (its result says the choices)."
_GOAL_ORIGINS = ("goal", "lead", "worker")


async def sweep(now: Optional[float] = None) -> int:
    """Expire due cards. Helper cards answered in the loop thread; chat cards in a worker thread."""
    from src.agent import subagents
    from src.tools.approvals import tool_approval_store
    taken = await asyncio.to_thread(tool_approval_store.take_timed_out, now, held_chat)
    chat_cards = [p for p in taken if not subagents.time_out_approval(p.approval_id)]
    if chat_cards:
        await asyncio.to_thread(_expire_all, chat_cards)
    return len(taken)


def held_chat(session_id: str) -> bool:
    """Archived / trashed chat (or archived project): its cards are hidden, their timer waits for restore."""
    if not session_id:
        return False
    from src.agent import autonomy
    return autonomy.held(autonomy.chat_usable(session_id))


def _expire_all(cards: List[Any]) -> None:
    for pending in cards:
        try:
            expire(pending)
        except Exception:
            logger.warning("timed-out approval %s not handled", pending.approval_id[:8], exc_info=True)


def minutes_waited(pending: Any) -> int:
    """The card's timeout in minutes (setting at expiry)."""
    deny_at = float(getattr(pending, "deny_at", 0) or 0)
    return max(1, round((deny_at - float(pending.created_at)) / 60)) if deny_at else 1


def expire(pending: Any) -> Optional[str]:
    """Claimed timed-out card: mark saved card, resume when wanted. Returns resume wakeup id or None."""
    from src.agent import autonomy, wakeups
    from src.agent.draft_cards import resume as card_resume
    sid, owner = str(pending.session_id or ""), pending.owner
    text = card_resume.timeout_denial(pending.tool_name, minutes_waited(pending))
    sess = _session(sid)
    marked = bool(sess is not None and card_resume.mark_timed_out(sess, pending.approval_id, text))
    autonomy.log(sid, owner, "approval_timeout", ref=pending.approval_id, by="server", detail=pending.tool_name)
    origin = continue_origin(pending) if marked else ""
    if not origin:
        wakeups.trigger(sid, "approval")
        return None
    request, authority = autonomy._last_sealed(sid)
    card = {"tool": pending.tool_name, "text": text, "query": pending.continuation_query,
            "tainted": bool(pending.external_untrusted_context_seen)}
    return wakeups.add_server(sid, owner, kind=KIND, origin=origin, note=NOTE, arg=pending.approval_id,
                              request=request or {}, authority=authority, dedupe=False, due=True,
                              baseline=json.dumps(card, ensure_ascii=False))


def continue_origin(pending: Any) -> str:
    """Origin to resume as when the chat wants to continue; '' = leave the turn ended."""
    from src.agent import autonomy, goals, lead
    sid, owner = str(pending.session_id or ""), pending.owner
    if not sid or autonomy.chat_usable(sid) or autonomy.paused(sid):
        return ""
    if lead.is_lead_chat(sid):
        return "lead"
    if lead.is_live_worker_chat(sid):
        return "worker"
    if goals.active(sid) is not None:
        return goals.ORIGIN
    origin = str(getattr(pending, "resume_origin", "") or "")
    if origin in _GOAL_ORIGINS:
        return ""
    if autonomy._plan_open(sid, owner) and (origin == "plan" or autonomy.state(sid, owner).get("plan_auto")):
        return "plan"
    return "agent" if origin else ""


def _session(session_id: str):
    try:
        from core.models import get_session_manager_instance
        sm = get_session_manager_instance()
        return sm.get_session(session_id) if sm is not None and session_id else None
    except Exception:
        return None
