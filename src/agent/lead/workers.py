"""Project lead: worker lifecycle hooks (goal end, turn end, reconcile)."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional
from src.agent import lead as _lead
from .state import (
    LIVE,
    LeadError,
    WORKER_ORIGIN,
    _LOCK,
    _active_run_for_lead_chat,
    _clip,
    _ids_of,
    _numbers_of,
    _owner,
    _ping_run,
    _run_row,
    _short,
    _utcnow,
    _where,
    _where_of,
)

logger = logging.getLogger(__name__)


# ── worker lifecycle (hooks from goals / autonomy) ────────────────────────

def stop_worker(worker_id: str, *, by: str = "user", reason: str = "") -> Dict[str, Any]:
    """Worker stops: its goal, wakeups and running turn; the next queued one may start."""
    from core.database import LeadWorker
    from src.agent import autonomy
    db = _lead._db()
    try:
        w = db.query(LeadWorker).filter(LeadWorker.id == worker_id).first()
        if w is None:
            raise LeadError("No such worker.", 404)
        was_live = w.status in LIVE
        if was_live:
            w.status, w.ended_at = "stopped", _utcnow()
            db.commit()
        sid, owner, lead_id = w.session_id, w.owner, w.lead_id
        view = _worker_view(w)
    finally:
        db.close()
    if was_live:
        _ping_run(lead_id, "worker")
    if was_live:
        from src.agent import goals
        if goals.active(sid) is not None:
            goals.finish(sid, owner, "stopped", reason or "stopped", by=by, notice=False)
        autonomy.stop_chat(sid, owner, by=by if by == "user" else "server", reason=reason or "stopped")
        try:
            from src.agent import runs as agent_runs
            run_id = agent_runs.get_run_id(sid)
            if run_id:
                agent_runs.stop(sid, run_id)
        except Exception:
            logger.debug("worker turn not stopped", exc_info=True)
        _touch_plan(lead_id)
        if by == "user":
            _event(lead_id, "stopped", f'W{view["number"]} "{view["name"]}" was stopped by the user.',
                   worker_id=worker_id)
            _wake_run(lead_id, "A worker was stopped by the user.")
        if by != "lead" or "run ended" not in reason:
            _lead._spawn(schedule(lead_id))
    return view


def on_goal_end(session_id: str, owner: Any, status: str, reason: str, *, by: str = "server") -> None:
    """goals.finish hook: a worker's goal or the lead's ended."""
    if not _lead.in_run(session_id):
        return
    try:
        _on_goal_end(session_id, owner, status, reason, by=by)
    except Exception:
        logger.warning("lead goal-end hook failed for %s", session_id, exc_info=True)


def _on_goal_end(session_id: str, owner: Any, status: str, reason: str, *, by: str) -> None:
    from core.database import LeadWorker
    from src.constants import LEAD_RESULT_MAX_CHARS
    db = _lead._db()
    try:
        run = _active_run_for_lead_chat(db, session_id)
        if run is not None:
            run_id = run.id
        else:
            run_id = None
            w = _lead._worker_for_chat(db, session_id)
    finally:
        db.close()
    if run_id:
        if status == "met":
            end_run(run_id, "done", reason, by=by)
        else:
            if status == "limit":
                _lead.pause_run(run_id, "limit", "turns" if "turn" in str(reason or "") else "hours")
            else:
                _lead.pause_run(run_id, "user", _short(reason, 200))
        return
    if w is None or w.status not in LIVE:
        return
    answer = _last_report(session_id)
    with _LOCK:
        db = _lead._db()
        try:
            w = db.query(LeadWorker).filter(LeadWorker.id == w.id).first()
            if w is None or w.status not in LIVE:
                return
            new = {"met": "checking", "limit": "failed"}.get(status, "stopped")
            w.status, w.ended_at = new, _utcnow()
            w.result = _clip(answer, LEAD_RESULT_MAX_CHARS) if answer else w.result
            w.last_line = _last_line(session_id) or w.last_line
            db.commit()
            wid, number, name, check, lead_id = w.id, w.number, w.name, w.check, w.lead_id
            nums = _numbers_of(w)
            result = w.result or ""
        finally:
            db.close()
    _ping_run(lead_id, "worker")
    _touch_plan(lead_id)
    step = nums[0] if nums else None
    label = f'W{number} "{name}"' + _where(nums)
    if new == "checking":
        text = (f"{label} met its goal (its checker: {_short(reason, 200)}). Done-check to judge: "
                f"{check or '(none given)'}. Its report:\n{_clip(result, LEAD_RESULT_MAX_CHARS)}")
        _add_step_result(w_step=step, lead_id=lead_id, owner=owner, text=f"W{number}: {_tail(result, 600)}")
    elif new == "failed":
        text = f"{label} ended at a limit ({_short(reason, 200)}). Last report:\n{_clip(result, 3000)}"
    else:
        if by == "lead" or "the lead stopped" in str(reason or ""):
            return
        text = f"{label} stopped ({_short(reason, 200)})."
    _event(lead_id, "finished" if new == "checking" else new, text, worker_id=wid)
    _wake_run(lead_id, f"{label} {('finished' if new == 'checking' else new)}.")
    _lead._spawn(schedule(lead_id))


def _add_step_result(*, w_step: Optional[int], lead_id: str, owner: Any, text: str) -> None:
    if not w_step:
        return
    try:
        from src.plans import store as plans_store
        db = _lead._db()
        try:
            run = _run_row(db, lead_id)
            lead_sid = run.session_id if run else None
        finally:
            db.close()
        if lead_sid:
            plans_store.append_note(_owner(owner) or None, lead_sid, kind="note", text=text, step=w_step, by="helper")
    except Exception:
        logger.debug("worker result not added to the step", exc_info=True)


def on_turn_end(obs: Any) -> None:
    """autonomy turn-end hook: worker blocked on a card -> event; lead: leftover steers become a user turn."""
    if not _lead.in_run(getattr(obs, "session_id", None)):
        return
    try:
        _on_turn_end(obs)
    except Exception:
        logger.debug("lead turn-end hook failed for %s", getattr(obs, "session_id", None), exc_info=True)


def _on_turn_end(obs: Any) -> None:
    from core.database import LeadWorker
    sid = obs.session_id
    db = _lead._db()
    try:
        lead = _active_run_for_lead_chat(db, sid)
        w = None if lead is not None else _lead._worker_for_chat(db, sid)
        lead_id = lead.id if lead is not None else None
        lead_owner = lead.owner if lead is not None else None
    finally:
        db.close()
    if lead_id:
        _lead_turn_ended(lead_id)
        reconcile(lead_id)
        saw = bool(getattr(obs, "tool_calls", 0) or str(getattr(obs, "preview", "") or "").strip())
        if not _lead._leftover_steers(sid, lead_owner) and saw:
            mark_answers_read(lead_id)
            _settle_pending(lead_id)
        _lead._spawn(schedule(lead_id))
        _lead._spawn(_results_while_waiting(lead_id))
        return
    if w is None or w.status not in ("running", "blocked"):
        return
    _lead._leftover_steers(sid, w.owner, worker=True)
    line = _last_line(sid)
    blocked_now = bool(getattr(obs, "awaiting_user", False))
    with _LOCK:
        db = _lead._db()
        try:
            w = db.query(LeadWorker).filter(LeadWorker.id == w.id).first()
            if w is None or w.status not in ("running", "blocked"):
                return
            was = w.status
            w.last_line = line or w.last_line
            w.status = "blocked" if blocked_now or w.waiting_lead else "running"
            db.commit()
            changed = w.status != was
            wid, number, name, lead_id = w.id, w.number, w.name, w.lead_id
            where = _where_of(w) if changed else ""
        finally:
            db.close()
    if changed:
        _ping_run(lead_id, "worker")
        _touch_plan(lead_id)
    if blocked_now and changed:
        ask = getattr(obs, "ask", None) or {}
        what = {"approval": "an approval card", "question": "a question for the user", "plan": "a plan card",
                "card": "a card"}.get(getattr(obs, "waiting", "") or "", "the user")
        q = _short(ask.get("question") or ask.get("title") or "", 300) if isinstance(ask, dict) else ""
        text = (f'W{number} "{name}"' + where + f" is blocked: it waits on {what}"
                + (f': "{q}"' if q else "") + ". The user can answer in its chat; work around it or steer it.")
        _event(lead_id, "blocked", text, worker_id=wid)
        _wake_run(lead_id, f'W{number} "{name}" is blocked.')


def _lead_turn_ended(run_id: str) -> None:
    """A lead turn ended: a walk turn is banked, the working-time clock follows the run's state."""
    db = _lead._db()
    try:
        row = _run_row(db, run_id)
        if row is not None and (_lead.take_walk_turn(db, row) | _lead.sync_clock(db, row)):
            db.commit()
    finally:
        db.close()


def reconcile(run_id: str) -> int:
    """Checking workers whose plan steps the lead ticked (all it covers) are done."""
    from core.database import LeadWorker
    from src.plans import store as plans_store
    db = _lead._db()
    try:
        run = _run_row(db, run_id)
        if run is None:
            return 0
        plan = plans_store.current(run.owner, run.session_id)
        done = {str(x.get("id")) for x in (plan or {}).get("steps") or [] if x.get("done") and x.get("id")}
        n = 0
        for w in db.query(LeadWorker).filter(LeadWorker.lead_id == run_id, LeadWorker.status == "checking").all():
            ids = _ids_of(w)
            if ids and all(x in done for x in ids):
                w.status = "done"
                n += 1
        if n:
            db.commit()
            _ping_run(run_id, "worker")
        return n
    finally:
        db.close()


def _leftover_steers(session_id: str, owner: Any, *, worker: bool = False) -> bool:
    """Steer-box messages a lead turn ended before taking: saved as the user's message, then a wakeup.
    True when some were left over."""
    try:
        from src.chat import steer
        items = [i for i in steer.listing(session_id) if i.get("status") == "queued" and not i.get("back")
                 and (i.get("id") in _PAGE_STEERS)]
        if not items:
            return False
        claimed = [i for i in steer.claim(session_id)]
    except Exception:
        return False
    keep = [i for i in claimed if i.get("id") not in _PAGE_STEERS]
    for i in keep:
        try:
            steer.add(session_id, i.get("text") or "")
        except Exception:
            pass
    mine = [i for i in claimed if i.get("id") in _PAGE_STEERS]
    for i in mine:
        _PAGE_STEERS.discard(i.get("id"))
    if mine:
        answers = [a for i in mine for a in ((i.get("meta") or {}).get("question_answers") or [])]
        _save_message(session_id, "user", "\n\n".join(str(i.get("text") or "") for i in mine),
                      {"lead_steer": True, **({"question_answers": answers} if answers else {}),
                       **({"question_skip": True} if any((i.get("meta") or {}).get("question_skip") for i in mine)
                          else {})})
        _lead._spawn(_wake_later(session_id, owner, worker=worker))
    return bool(mine)


async def _results_while_waiting(run_id: str) -> None:
    """A lead that waits but chose worker results: results that came after its last step wake it (no Goal
    turn follows a waiting lead's turn)."""
    from src.agent import goals
    db = _lead._db()
    try:
        row = _run_row(db, run_id)
        w = _lead.live_wait(row) if row is not None else None
        if w is None or not w.get("workers") or not _undelivered(db, run_id):
            return
        sid = row.session_id
    finally:
        db.close()
    await goals._settle(sid)
    await asyncio.to_thread(_wake_run, run_id, "Worker results arrived while you wait.")


async def _wake_later(session_id: str, owner: Any, *, worker: bool = False) -> None:
    from src.agent import goals
    await goals._settle(session_id)
    if not worker:
        _lead.on_user_message(session_id)
    if worker:
        await asyncio.to_thread(_wake_now, session_id, owner, note=USER_NOTE, origin=WORKER_ORIGIN)
    else:
        await asyncio.to_thread(_wake_now, session_id, owner, note="The user wrote to you from the project page.")


_PAGE_STEERS: set = set()


from .views import _worker_view
from .chats import _event, _last_line, _last_report, _save_message, _tail, _undelivered, _wake_now, _wake_run
from .rounds import USER_NOTE
from .tool import _touch_plan, schedule
from .brief import _settle_pending, mark_answers_read
from .user import end_run
