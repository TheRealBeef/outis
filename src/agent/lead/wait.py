"""Project lead: the lead's wait (``lead_workers wait``, or its own blocking ask_user card).

Waiting is a state the lead enters itself (the model reads the user's "hold on while I review" and calls it; no
parsing of the user's words). While it waits nothing continues the lead: no Goal continuation, loop hop or plan
loop after its turns (``autonomy._on_turn_end``), no goal / lead wakeup fires (``before_fire`` holds them), worker
events don't wake it and no queued worker starts unless it chose ``workers`` (worker results still wake it);
the run's working clock stops while no worker runs, and its turns don't count as idle. What ends it: the user's
next message in the lead chat or from the project page (steer, an answer, a dismissal, Start / Change), Resume
on the Overview, the until time (``time_sweep``); the run's end clears it. The lead can't end its own wait.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Optional
from core.jsonutil import loads_or
from src.agent import lead as _lead
from .state import LeadError, ORIGIN, _LOCK, _active_run_for_lead_chat, _iso, _ping, _run_row, _short, _utcnow

logger = logging.getLogger(__name__)


def wait_of(row) -> Optional[Dict[str, Any]]:
    """The run's stored wait (None: not waiting, or the run ended)."""
    if row is None or row.status != "active":
        return None
    w = loads_or(getattr(row, "wait", None), None)
    return w if isinstance(w, dict) and w.get("until") else None


def live_wait(row) -> Optional[Dict[str, Any]]:
    """The wait still in force: an answer wait whose card was settled elsewhere, or a passed time, is over."""
    w = wait_of(row)
    if w is None:
        return None
    if w["until"] == "time" and w.get("at") and str(w["at"]) <= (_iso(_utcnow()) or ""):
        return None
    if w["until"] == "answer" and w.get("question"):
        try:
            from src.questions import store as questions
            if not any(c["id"] == w["question"]
                       for c in questions.cards(run_id=row.id, status=("open",), any_owner=True)):
                return None
        except Exception:
            logger.debug("wait question not read for %s", row.id, exc_info=True)
    return w


def holds_events(row) -> bool:
    """Waiting without worker results: events stay queued, no worker starts."""
    w = live_wait(row)
    return bool(w) and not w.get("workers")


def waiting(session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """The lead chat's wait in force, else None (cheap for chats in no run)."""
    if not session_id or not _lead.in_run(session_id):
        return None
    try:
        db = _lead._db()
        try:
            row = _active_run_for_lead_chat(db, session_id)
            return live_wait(row) if row is not None else None
        finally:
            db.close()
    except Exception:
        logger.debug("lead wait not read for %s", session_id, exc_info=True)
        return None


def wait_view(row) -> Optional[Dict[str, Any]]:
    w = live_wait(row)
    if w is None:
        return None
    return {"until": w["until"], "note": w.get("note") or "", "at": w.get("at"), "question": w.get("question"),
            "workers": bool(w.get("workers")), "since": w.get("since"), "by": w.get("by") or "lead"}


def _until_words(w: Dict[str, Any]) -> str:
    if w["until"] == "answer":
        return f"the user's answer to {w.get('question')}" if w.get("question") else "the user's answer"
    if w["until"] == "time":
        try:
            from core import timefmt
            at = timefmt.parse_iso(w.get("at"))
            return "until " + (timefmt.label_dt(at, weekday=False) if at else str(w.get("at")))
        except Exception:
            return f"until {w.get('at')}"
    return "the user's next message"


def note_line(w: Dict[str, Any]) -> str:
    """[Lead] note / Goal line while waiting (model-facing)."""
    return (f'You are waiting for {_until_words(w)} ("{_short(w.get("note"), 160)}"): don\'t work toward the goal, '
            "start or steer workers, or claim it met; "
            + ("handle only the worker results that woke you, " if w.get("workers") else "")
            + "end the turn. The user's message, answer or Resume ends the wait.")


def start_wait(run_id: str, *, until: str, note: str, minutes: Any = None, workers: bool = False,
               question: Optional[str] = None, by: str = "lead") -> Dict[str, Any]:
    """Enter the wait (replaces an earlier one). ``by`` lead | question (its own blocking card)."""
    from src.agent import wakeups
    from src.constants import LEAD_WAIT_MAX_MINUTES, LEAD_WAIT_NOTE_CHARS, LEAD_WAIT_UNTIL
    if until not in LEAD_WAIT_UNTIL:
        raise LeadError(f"until: one of {', '.join(LEAD_WAIT_UNTIL)}.")
    at = None
    if until == "time":
        try:
            mins = int(float(minutes))
        except (TypeError, ValueError):
            raise LeadError("until time needs minutes (how long to wait).")
        if not 1 <= mins <= LEAD_WAIT_MAX_MINUTES:
            raise LeadError(f"minutes: 1 to {LEAD_WAIT_MAX_MINUTES}.")
        at = _iso(_utcnow() + timedelta(minutes=mins))
    text = " ".join(str(note or "").split())[:LEAD_WAIT_NOTE_CHARS]
    if not text:
        raise LeadError("Say what you wait for (note), e.g. \"your review of the plan\".")
    with _LOCK:
        db = _lead._db()
        try:
            row = _run_row(db, run_id)
            if row is None or row.status != "active":
                raise LeadError("This run has ended.", 409)
            _lead.sync_clock(db, row)
            w = {"until": until, "note": text, "at": at, "question": question, "workers": bool(workers),
                 "since": _iso(_utcnow()), "by": by}
            row.wait = json.dumps(w)
            _lead.sync_clock(db, row)
            db.commit()
            sid, owner, pid = row.session_id, row.owner, row.project_id
        finally:
            db.close()
    try:
        wakeups.cancel_where(sid, kind="turn_end", reason="the lead chose to wait")
    except Exception:
        logger.debug("lead turn-end wakeups not cancelled", exc_info=True)
    _log(sid, owner, "lead_wait", ref=run_id, detail=f"{until}: {text}"[:300])
    _ping(owner, pid, "lead")
    return w


def end_wait(run_id: str, why: str, *, wake_note: str = "") -> bool:
    """The wait ends (``why`` user | resume | time | answer | ended). ``wake_note``: the lead wakes with it
    (the user's own message wakes it by itself). True = it was waiting."""
    from core.database import ChatWakeup
    from src.constants import LEAD_WAIT_HOLD
    with _LOCK:
        db = _lead._db()
        try:
            row = _run_row(db, run_id)
            if row is None or not getattr(row, "wait", None):
                return False
            _lead.sync_clock(db, row)
            row.wait = None
            _lead.sync_clock(db, row)
            sid, owner, pid, active = row.session_id, row.owner, row.project_id, row.status == "active"
            for r in db.query(ChatWakeup).filter(ChatWakeup.session_id == sid, ChatWakeup.status == "paused",
                                                 ChatWakeup.reason == LEAD_WAIT_HOLD).all():
                r.status, r.reason = "cancelled", "the wait ended: a new turn starts"
            db.commit()
        finally:
            db.close()
    _log(sid, owner, "lead_wait_ended", ref=run_id, detail=why)
    _ping(owner, pid, "lead")
    if active and wake_note:
        _lead._wake_now(sid, owner, note=wake_note)
    if active:
        _lead._spawn(_lead.schedule(run_id))
    return True


def wait_for_question(run_id: str, card: Dict[str, Any]) -> None:
    """The lead's blocking ask_user card: it waits for that answer."""
    try:
        start_wait(run_id, until="answer", note=card.get("title") or "your answer", question=card.get("id"),
                   by="question")
    except LeadError:
        logger.debug("question wait not set for %s", run_id, exc_info=True)


def on_user_message(session_id: Optional[str]) -> bool:
    """The user's message in a lead chat ends its wait (their turn runs now)."""
    if not session_id or not _lead.in_run(session_id):
        return False
    db = _lead._db()
    try:
        row = _active_run_for_lead_chat(db, session_id)
        run_id = row.id if row is not None and getattr(row, "wait", None) else None
    finally:
        db.close()
    return end_wait(run_id, "user") if run_id else False


def hold_fire(session_id: str, origin: str, row) -> bool:
    """before_fire: a goal / lead / plan continuation of a waiting lead waits (a lead event wake only when it
    chose worker results)."""
    if row is None or row.session_id != session_id:
        return False
    w = live_wait(row)
    if w is None:
        return False
    if origin == ORIGIN:
        return not w.get("workers")
    return origin in ("goal", "plan", "plan_verify")


def time_sweep(now: Optional[datetime] = None) -> int:
    """Wakeup runner pass: a time wait that came due ends and wakes the lead; an answer wait whose card was
    settled elsewhere (closed) ends quietly. Returns waits ended."""
    from core.database import LeadRun
    db = _lead._db()
    try:
        rows = db.query(LeadRun).filter(LeadRun.status == "active", LeadRun.wait.isnot(None)).all()
        due = [(r.id, wait_of(r)) for r in rows if wait_of(r) is not None and live_wait(r) is None]
    finally:
        db.close()
    n = 0
    for run_id, w in due:
        note = (f'[Lead] Your wait ended: the time came ("{_short(w.get("note"), 160)}"). Pick up where the run '
                "left off.") if w["until"] == "time" else ""
        n += int(end_wait(run_id, "time" if w["until"] == "time" else "answer", wake_note=note))
    return n


from .chats import _log  # noqa: E402
