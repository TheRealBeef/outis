""""Save replies to note" (``Automation.reply_note``).

Each user reply on one of the automation's run threads is appended to a wiki page as a dated section with the
question it answered (first line of the agent's last word before it, cut). No model call. Targets: ``note:<page>``
(created on the first reply when missing) or ``note:daily``; one page per reply (``note:new``) is refused.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def normalise(value: Any) -> Optional[str]:
    """Stored target or None ("" / None clears); a bare page name means ``note:<page>``. ValueError when bad."""
    text = str(value or "").strip()
    if not text:
        return None
    from src.automations.note_delivery import NOTE_NEW, is_note_target, normalize_note_target
    target = normalize_note_target(text if is_note_target(text) else f"note:{text}")
    if target.startswith(NOTE_NEW):
        raise ValueError("Replies go to one page (note:<page> or note:daily), not a new page per reply.")
    return target


def question_of(thread: List[Dict[str, Any]], sent: List[Dict[str, Any]]) -> str:
    """What the newest user reply answered: the agent's last thread entry before it, else the run's last message."""
    from src.constants import AUTOMATION_REPLY_NOTE_QUESTION_CHARS
    last_user = max((i for i, e in enumerate(thread) if e.get("role") == "user"), default=len(thread))
    before = [e for e in thread[:last_user] if e.get("role") == "agent" and str(e.get("text") or "").strip()]
    text = str(before[-1]["text"] if before else (sent[-1].get("text") if sent else "") or "")
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    if len(line) > AUTOMATION_REPLY_NOTE_QUESTION_CHARS:
        line = line[:AUTOMATION_REPLY_NOTE_QUESTION_CHARS - 1].rstrip() + "…"
    return line


def section(question: str, reply: str) -> str:
    quoted = f"> {question}\n\n" if question else ""
    return quoted + str(reply or "").strip()


def save(automation, reply: str, question: str) -> Optional[Dict[str, Any]]:
    """Append the reply to the automation's reply note; {"path", "created"} or None (off / failed: logged)."""
    target = getattr(automation, "reply_note", None)
    if not target or not str(reply or "").strip():
        return None
    from src.automations import note_delivery
    from src.automations.scheduler import automation_timezone_for
    try:
        tz_name = automation_timezone_for(getattr(automation, "owner", None))
    except Exception:
        tz_name = None
    try:
        return note_delivery.save_answer(automation, target, section(question, reply), tz_name=tz_name)
    except Exception:
        logger.warning("Automation %s: reply not saved to %s", getattr(automation, "id", ""), target, exc_info=True)
        return None
