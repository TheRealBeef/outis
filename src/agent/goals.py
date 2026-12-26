"""Chat goals (Plan control orange).

The chat keeps working turn after turn: after every turn the server fires the next one
(wakeup origin ``goal``) until a checker confirms the agent's claim, a hard user limit
(``goal_max_turns`` / ``goal_max_hours``) is reached, or the user stops it.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from core.jsonutil import loads_or
from src.constants import ACCEPTANCE_DRAFT_RULE, GOAL_CHECK_UNCHECKED

logger = logging.getLogger(__name__)

ORIGIN = "goal"
NOTE = "Continue working toward the chat's goal."
FRAME = ("[Goal] Server continuation toward this chat's goal (the [Background] status has it with your "
         "progress). Do the next part of the work, record progress with update_goal (done/total/remaining/next), "
         "then end the turn; when the goal is met: update_goal claim_met=true + evidence. Don't arm wakeups "
         "for it: the server continues after every turn until a checker confirms the goal is met.")
NO_POINTS = (" No acceptance points yet (update_acceptance {\"acceptance\": [...]} for the user's, "
             "{\"proposed_acceptance\": [...]} for your drafts): "
             + ACCEPTANCE_DRAFT_RULE + "; the checker gets them.")
ACTIVE = "active"
ENDED = ("met", "stopped", "limit")
_FIELDS = ("done", "total", "remaining", "next")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _owner(value: Any) -> str:
    from core.owner_identity import row_owner
    return row_owner(value)


def limits(row: Any = None) -> Dict[str, Any]:
    """User limits: turns, hours (hard) and idle turns (note only). ``row`` of a project lead / worker chat: the
    run's limits (src/agent/lead/ ``goal_limits``).
    """
    from src.settings.read import setting_int
    base = {"turns": max(1, setting_int("goal_max_turns")),
            "hours": max(1, setting_int("goal_max_hours")),
            "idle": max(1, setting_int("goal_max_idle")), "source": "goal"}
    if row is not None:
        try:
            from src.agent import lead
            over = lead.goal_limits(row.session_id, base, started_at=row.started_at, turns=int(row.turns or 0))
            if over:
                base.update(over)
        except Exception:
            logger.debug("lead goal limits not read", exc_info=True)
    return base


def _hours_text(h: Any) -> str:
    return f"{h:g}" if isinstance(h, (int, float)) else str(h)


def _num(value: Any) -> Optional[float]:
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        n = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return int(n) if n.is_integer() else round(n, 3)


def _fmt(n: Any) -> str:
    return str(n) if n is not None else "?"


def _dur(seconds: float) -> str:
    secs = int(max(0, seconds))
    return f"{secs // 3600}h{(secs % 3600) // 60:02d}m" if secs >= 3600 else f"{max(1, secs // 60)}m"


def _ago(start: Optional[datetime], end: Optional[datetime] = None) -> str:
    return _dur(((end or _utcnow()) - start).total_seconds()) if start is not None else ""


def progress_text(progress: dict) -> str:
    """'340/1200' / '340 done' / ''."""
    done, total = progress.get("done"), progress.get("total")
    if total is not None:
        return f"{_fmt(done if done is not None else 0)}/{_fmt(total)}"
    return f"{_fmt(done)} done" if done is not None else ""


def duration_words(seconds: float) -> str:
    """'1 h 10 m' / '5 m' / '8 h'."""
    mins = int(max(0, seconds)) // 60
    h, m = divmod(mins, 60)
    return f"{h} h {m} m" if h and m else f"{h} h" if h else f"{max(1, m)} m"


def _turn_no(turns: int, status: str) -> int:
    return turns + (1 if status == ACTIVE else 0)


def progress_list(goal: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Status record progress (src/app/status.py): facts (turns, hours of the limits) first, then the model's
    own count, marked."""
    from src.constants import STATUS_MODEL_MARK
    out: List[Dict[str, Any]] = []
    turn = _turn_no(int(goal.get("turns") or 0), str(goal.get("status") or ""))
    max_turns = goal.get("max_turns")
    if turn:
        out.append({"source": "facts", "done": turn, "total": max_turns, "unit": "turns",
                    "label": f"turn {turn} of {max_turns}" if max_turns else f"turn {turn}"})
    secs = _elapsed_seconds(goal.get("started_at"), goal.get("ended_at"))
    if secs is not None:
        max_h = goal.get("max_hours")
        out.append({"source": "facts", "done": round(secs / 3600, 2), "total": max_h, "unit": "hours",
                    "label": duration_words(secs) + (f" of {_hours_text(max_h)} h" if max_h else "")})
    prog = goal.get("progress") or {}
    text = progress_text(prog)
    if text:
        out.append({"source": "model", "done": prog.get("done"), "total": prog.get("total"), "unit": "",
                    "label": f"{STATUS_MODEL_MARK} {text}"})
    return out


def _elapsed_seconds(started: Any, ended: Any = None) -> Optional[float]:
    def parse(v):
        try:
            return datetime.fromisoformat(str(v).rstrip("Z")) if v else None
        except ValueError:
            return None
    start = parse(started)
    if start is None:
        return None
    return max(0.0, ((parse(ended) or _utcnow()) - start).total_seconds())


def _label(view: Dict[str, Any]) -> str:
    """'Goal · turn 7 of 60 · 1 h 10 m of 8 h · agent reports 340/1200' (facts first, the model's count marked)."""
    return " · ".join(["Goal"] + [p["label"] for p in progress_list(view)])


def _view(row) -> Dict[str, Any]:
    lim = limits(row)
    progress = loads_or(row.progress, {})
    turns = int(row.turns or 0)
    claim = loads_or(row.claim, {}) or None
    checked = loads_or(row.checked, {}) or None
    prog = progress_text(progress)
    view = {"id": row.id, "session_id": row.session_id, "text": row.text or "", "status": row.status,
            "turns": turns, "max_turns": lim["turns"], "max_hours": lim["hours"], "limit_source": lim["source"],
            "idle_turns": int(row.idle_turns or 0), "progress": progress, "progress_text": prog,
            "wait": loads_or(getattr(row, "wait", None), None) or None,
            "claim": claim, "checked": checked, "checking": bool(claim), "reason": row.reason or "",
            "elapsed": _ago(row.started_at, row.ended_at),
            "started_at": row.started_at.isoformat() + "Z" if row.started_at else None,
            "ended_at": row.ended_at.isoformat() + "Z" if row.ended_at else None}
    view["label"] = _label(view)
    return view


def _active_row(db, session_id: str):
    from core.database import ChatGoal
    return (db.query(ChatGoal).filter(ChatGoal.session_id == session_id, ChatGoal.status == ACTIVE)
            .order_by(ChatGoal.started_at.desc()).first())


def active(session_id: Optional[str], owner: Any = None) -> Optional[Dict[str, Any]]:
    """Chat's active goal (``owner`` given: only owner's), or None."""
    if not session_id:
        return None
    try:
        db = _db()
        try:
            row = _active_row(db, str(session_id))
            if row is None or (owner is not None and _owner(row.owner) != _owner(owner)):
                return None
            return _view(row)
        finally:
            db.close()
    except Exception:
        logger.debug("goal not read for %s", session_id, exc_info=True)
        return None


def latest(session_id: str) -> Optional[Dict[str, Any]]:
    from core.database import ChatGoal
    db = _db()
    try:
        row = (db.query(ChatGoal).filter(ChatGoal.session_id == session_id)
               .order_by(ChatGoal.started_at.desc()).first())
        return _view(row) if row else None
    finally:
        db.close()


def start(session_id: str, owner: Any, text: str) -> Optional[Dict[str, Any]]:
    """New active goal from the user's message (an older active one ends)."""
    from core.database import ChatGoal, Session as DbSession
    from src.agent import autonomy
    from src.constants import GOAL_TEXT_MAX_CHARS
    text = str(text or "").strip()[:GOAL_TEXT_MAX_CHARS]
    if not text or not session_id:
        return None
    db = _db()
    try:
        chat = db.query(DbSession).filter(DbSession.id == session_id).first()
        if chat is None:
            return None
        old = _active_row(db, session_id)
        if old is not None:
            old.status, old.reason, old.ended_at = "stopped", "replaced by a new goal", _utcnow()
        row = ChatGoal(id=uuid.uuid4().hex[:12], session_id=session_id, owner=_owner(owner) or None,
                       text=text, status=ACTIVE)
        db.add(row)
        chat.plan_state = "auto"
        db.commit()
        view = _view(row)
    finally:
        db.close()
    autonomy.log(session_id, owner, "goal_started", ref=view["id"], by="user", detail=text[:300])
    return view


def ensure_started(session_id: str, owner: Any, text: str) -> Optional[Dict[str, Any]]:
    """User turn with the control orange: the active goal, else a new one from ``text``."""
    return active(session_id) or start(session_id, owner, text)


def _write(session_id: str, fn) -> Optional[Dict[str, Any]]:
    db = _db()
    try:
        row = _active_row(db, session_id)
        if row is None:
            return None
        out = fn(row)
        db.commit()
        return out if out is not None else _view(row)
    finally:
        db.close()


# ── the agent's tool ──────────────────────────────────────────────────────

def _truthy(value: Any) -> bool:
    return value is True or str(value or "").strip().lower() in ("true", "1", "yes", "on")


def update(session_id: Optional[str], owner: Any, args: dict) -> tuple:
    """``update_goal`` -> (desc, result)."""
    from src.constants import GOAL_FIELD_MAX_CHARS
    try:
        from src.agent.subagents import current_helper
        if current_helper() is not None:
            return "update_goal: helper", {"error": "Helpers don't own the chat's goal; report to the main agent.",
                                           "exit_code": 1}
    except Exception:
        pass
    goal = active(session_id)
    if goal is None:
        return "update_goal: no goal", {"error": "This chat has no active goal.", "exit_code": 1}
    fields: Dict[str, Any] = {}
    for key in ("done", "total"):
        if key in args and args[key] not in (None, ""):
            n = _num(args[key])
            if n is None:
                return "update_goal: bad number", {"error": f"{key} must be a number.", "exit_code": 1}
            fields[key] = n
    for key in ("remaining", "next"):
        if key in args and args[key] is not None:
            fields[key] = " ".join(str(args[key]).split())[:GOAL_FIELD_MAX_CHARS]
    wait = " ".join(str(args.get("wait") or "").split())[:GOAL_FIELD_MAX_CHARS]
    if wait:
        from src.agent import lead
        if lead.in_run(str(session_id)):
            return "update_goal: wait", {"error": "In a project run use lead_workers (lead: wait; worker: "
                                                  "message_lead).", "exit_code": 1}
        if _truthy(args.get("claim_met")):
            return "update_goal: wait or claim", {"error": "Send wait or claim_met, not both.", "exit_code": 1}
    claim = _truthy(args.get("claim_met"))
    evidence = " ".join(str(args.get("evidence") or "").split())[:GOAL_FIELD_MAX_CHARS * 4]
    if claim and not evidence:
        return "update_goal: evidence missing", {
            "error": "claim_met needs evidence: what shows the goal is met (files, results, checks).", "exit_code": 1}
    if not fields and not claim and not wait:
        return "update_goal: nothing", {"error": "Send done/total/remaining/next, wait, or claim_met + evidence.",
                                        "exit_code": 1}

    def apply(row):
        old = loads_or(row.progress, {})
        new = {**old, **fields}
        if any(new.get(k) != old.get(k) for k in _FIELDS):
            row.moved = True
        new.update(turn=int(row.turns or 0) + 1, at=_utcnow().isoformat() + "Z")
        row.progress = json.dumps(new)
        if wait:
            row.wait = json.dumps({"note": wait, "since": _utcnow().isoformat() + "Z"})
        if claim:
            row.claim = json.dumps({"evidence": evidence, "turn": int(row.turns or 0) + 1,
                                    "at": _utcnow().isoformat() + "Z"})
        return None

    view = _write(str(session_id), apply)
    if view is None:
        return "update_goal: no goal", {"error": "This chat has no active goal.", "exit_code": 1}
    line = progress_text(view["progress"])
    if wait:
        from src.agent import autonomy, wakeups
        wakeups.cancel_where(str(session_id), kind="turn_end", reason="the goal waits for the user")
        autonomy.log(session_id, owner, "goal_wait", ref=view["id"], by="agent", detail=wait)
        return "update_goal: waiting for the user", {
            "output": "Waiting: nothing continues the goal and its clock stops until the user writes or presses "
                      "Resume. End the turn now.", "exit_code": 0, "goal": view}
    if claim:
        out = ("Claim recorded. A checker judges it against the goal when this turn ends: met = the goal ends; "
               "not met = its reason is in the next turn's status and the goal continues. End the turn with a "
               "short report.")
        return "update_goal: claim met", {"output": out, "exit_code": 0, "goal": view}
    out = f"Progress recorded{(': ' + line) if line else ''}. Carry on; the server continues the goal after this turn."
    return f"update_goal: {line or 'progress'}", {"output": out, "exit_code": 0, "goal": view}


def waiting(session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """The active goal's wait {note, since}, else None."""
    goal = active(session_id)
    return goal.get("wait") if goal else None


def end_wait(session_id: Optional[str], why: str) -> bool:
    """The user wrote / pressed Resume: the goal goes on; the waited time leaves its hours clock."""
    if waiting(session_id) is None:
        return False
    out: Dict[str, Any] = {}

    def apply(row):
        w = loads_or(row.wait, None) or {}
        row.wait = None
        try:
            waited = _utcnow() - datetime.fromisoformat(str(w.get("since")).rstrip("Z"))
            row.started_at = min(_utcnow(), row.started_at + max(waited, timedelta(0)))
        except (TypeError, ValueError):
            logger.debug("goal wait without a start", exc_info=True)
        out.update(owner=row.owner, id=row.id)
        return None

    if _write(str(session_id), apply) is None:
        return False
    from src.agent import autonomy
    autonomy.log(session_id, out.get("owner"), "goal_wait_ended", ref=out.get("id"), by="user", detail=why)
    return True


# ── status line (each round's [Background] block) ─────────────────────────

def plan_points(owner: Any, session_id: Optional[str]) -> List[Dict[str, Any]]:
    """Acceptance points of the chat's plan / checklist ([] when none or unreadable)."""
    try:
        from src.plans import acceptance
        return acceptance.items(acceptance.target(owner, session_id))
    except Exception:
        logger.debug("goal: acceptance points not read", exc_info=True)
        return []


def _row_owner(session_id: str) -> Any:
    db = _db()
    try:
        row = _active_row(db, session_id)
        return row.owner if row is not None else None
    finally:
        db.close()


def status_line(session_id: str) -> str:
    """'Goal: <text> · 340/1200 · turn 14 of 60 · ...' or ''."""
    from src.constants import GOAL_LINE_TEXT_CHARS
    goal = active(session_id)
    if goal is None:
        return ""
    lim = {"turns": goal["max_turns"], "hours": goal["max_hours"]}
    from core.text_clip import clip
    text = clip(goal["text"], GOAL_LINE_TEXT_CHARS, flat=True)
    bits = [f'Goal: "{text}"']
    if goal["progress_text"]:
        bits.append(goal["progress_text"])
    bits.append(f"turn {goal['turns'] + 1} of {lim['turns']}")
    try:
        started = datetime.fromisoformat(goal["started_at"].rstrip("Z"))
        left = lim["hours"] * 3600 - (_utcnow() - started).total_seconds()
        bits.append(f"{_dur(left)} left" if left > 0 else "time is up")
    except Exception:
        pass
    p = goal["progress"]
    if p.get("remaining"):
        bits.append(f"remaining: {p['remaining']}")
    if p.get("next"):
        bits.append(f"next: {p['next']}")
    line = " · ".join(bits) + "."
    checked = goal.get("checked") or {}
    if checked.get("failed") and not goal["checking"]:
        from src.trust.authority_messages import fault_sentence
        line += f" Checker (turn {checked.get('turn')}) could not check: {fault_sentence('checker_outage')}"
    elif checked.get("verdict") == "not_met" and not goal["checking"]:
        line += f" Checker (turn {checked.get('turn')}): not met: {checked.get('reason') or 'no reason'}."
    from src.agent import lead
    held = lead.waiting(session_id)
    if goal["checking"]:
        line += " Claim met recorded: checked when this turn ends."
    elif held:
        line += " " + lead.note_line(held)
    elif goal.get("wait"):
        line += (f' You wait for the user ("{goal["wait"].get("note")}"): do nothing toward the goal and end the '
                 "turn; their message or Resume ends the wait.")
    else:
        line += " Record progress with update_goal; claim_met + evidence when met."
        if not plan_points(_row_owner(session_id), session_id):
            line += NO_POINTS
    return line


# ── turn end ──────────────────────────────────────────────────────────────

def note_turn(session_id: str, owner: Any) -> Optional[Dict[str, Any]]:
    """A turn of the goal chat ended: count it; progress unchanged N turns in a row = note + Lookout flag."""
    lim = limits()
    from src.agent import lead
    held = lead.waiting(session_id) is not None or waiting(session_id) is not None

    def apply(row):
        row.turns = int(row.turns or 0) + 1
        row.idle_turns = 0 if row.moved else int(row.idle_turns or 0) + (0 if held else 1)
        row.moved = False
        return None

    view = _write(session_id, apply)
    if view is None:
        return None
    if view["idle_turns"] >= lim["idle"]:
        _flag(session_id, owner, view["idle_turns"])
    elif view["idle_turns"] == 0:
        _unflag(session_id, owner)
    return view


_FLAG_HEAD = "No progress in the last "
_FLAG_TAIL = " goal turns (update_goal unchanged)"


def _flag(session_id: str, owner: Any, idle: int) -> None:
    """Strong note in the next status block; makes the chat a Lookout candidate. Never a stop."""
    from src.agent import autonomy
    text = f"{_FLAG_HEAD}{idle}{_FLAG_TAIL}: change the approach, split the work differently, or " + _stuck_ask(session_id)
    db = _db()
    try:
        row = autonomy._row(db, session_id, owner)
        if row is not None and row.warning != text:
            row.warning = text
            db.commit()
    finally:
        db.close()
    autonomy.log(session_id, owner, "no_progress_flag", by="server", detail=text)


def _stuck_ask(session_id: str) -> str:
    """Who a stuck chat asks: a worker its lead, a lead the user without blocking."""
    try:
        from src.agent import lead
        if lead.is_live_worker_chat(session_id):
            return "ask your lead (lead_workers message_lead) if you are stuck."
        if lead.is_lead_chat(session_id):
            return ("ask the user with ask_user if you are stuck (you wait for the answer; blocking=false only "
                    "for a side question you can work around).")
    except Exception:
        pass
    return "ask the user with ask_user if you are stuck."


def _unflag(session_id: str, owner: Any) -> None:
    """Progress again: the goal's no-progress note goes."""
    from src.agent import autonomy
    if _FLAG_TAIL in (autonomy.state(session_id, owner).get("warning") or ""):
        autonomy.clear_warning(session_id)


def arm(session_id: str, owner: Any, *, request: Any = None, authority: Any = None) -> Optional[str]:
    """Next goal turn, fired now (one waiting at most); none while the goal or the chat's project lead waits."""
    from src.agent import lead, wakeups
    if active(session_id) is None or waiting(session_id) is not None or lead.waiting(session_id) is not None:
        return None
    wid = wakeups.add_server(session_id, owner, kind="turn_end", origin=ORIGIN, note=NOTE,
                             request=request, authority=authority)
    wakeups.fire_turn_end(session_id, turn_id=None)
    return wid


def on_turn_end(obs: Any, *, armed: bool) -> bool:
    """Goal part of ``autonomy._on_turn_end`` (counted already). True = a goal turn or check follows."""
    sid, owner = obs.session_id, obs.owner
    goal = active(sid)
    if goal is None:
        return False
    from src.agent import lead
    if lead.close_walked(sid, turn_ended=True):
        return False
    if goal["checking"]:
        _spawn(check_and_continue(sid, owner, _evidence(obs), request=obs.request, authority=obs.authority,
                                  continue_after=not armed))
        return True
    if armed:
        return False
    if lead.sleeps(sid):
        return False
    return bool(arm(sid, owner, request=obs.request, authority=obs.authority))


def _evidence(obs: Any) -> dict:
    """What the checker sees of the turn: answer + tool calls with result tails."""
    from src.agent.autonomy import _last_answer
    _mid, answer = _last_answer(obs.session_id)
    return {"answer": answer or getattr(obs, "preview", ""), "results": list(getattr(obs, "results", []) or [])}


def _spawn(coro) -> None:
    from core.off_loop import spawn
    spawn(coro, keep=_TASKS, thread_fallback=True, name="outis-goal-check")


_TASKS: set = set()


async def check_and_continue(session_id: str, owner: Any, evidence: dict, *, request: Any = None,
                             authority: Any = None, continue_after: bool = True) -> str:
    """Checker verdict on the pending claim: met = end; not met = reason noted, next turn. Returns verdict."""
    from src.agent import goal_check
    goal = active(session_id)
    if goal is None or not goal["checking"]:
        return ""
    await _settle(session_id)
    try:
        verdict = await goal_check.judge(session_id, owner, goal, evidence)
    except Exception:
        logger.warning("goal check crashed for %s", session_id, exc_info=True)
        verdict = {"verdict": "not_met", "reason": goal_check.NO_VERDICT_REASON, "failed": True}
    now = _utcnow().isoformat() + "Z"
    record = {"verdict": verdict["verdict"], "reason": verdict.get("reason") or "",
              "turn": (goal.get("claim") or {}).get("turn") or goal["turns"], "at": now}
    if verdict.get("failed"):
        record["failed"] = True

    def apply(row):
        row.claim = None
        row.checked = json.dumps(record)
        return None

    if _write(session_id, apply) is None:
        return ""
    from src.agent import autonomy
    _said = "could not check" if record.get("failed") else verdict["verdict"]
    autonomy.log(session_id, owner, "goal_checked", ref=goal["id"], by="checker",
                 detail=f"{_said}: {record['reason']}"[:400])
    if verdict["verdict"] == "met":
        finish(session_id, owner, "met", record["reason"] or "the checker confirmed it", by="checker")
        return "met"
    if continue_after:
        await asyncio.to_thread(arm, session_id, owner, request=request, authority=authority)
    return GOAL_CHECK_UNCHECKED if record.get("failed") else "not_met"


async def _settle(session_id: str, seconds: float = 10.0) -> None:
    """Wait for the ended turn's run to unwind (chat lines skip a streaming chat)."""
    try:
        from src.agent import runs as agent_runs
    except Exception:
        return
    waited = 0.0
    while waited < seconds and agent_runs.is_active(session_id):
        await asyncio.sleep(0.2)
        waited += 0.2


# ── ending ────────────────────────────────────────────────────────────────

_END_TITLE = {"met": "Goal met", "limit": "Goal ended at a limit", "stopped": "Goal stopped"}


def finish(session_id: str, owner: Any, status: str, reason: str, *, by: str = "server",
           notice: bool = True, activity: bool = True, control: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """End the active goal (met / limit / stopped): row, wakeups, chat card, notification; the control
    leaves orange with the row. ``control``: chat's new Plan state, saved in the same commit.
    ``activity`` False: no Activity row (a project lead run's end logs the run instead)."""
    from src.agent import autonomy, wakeups

    def apply(row):
        row.status, row.reason, row.ended_at, row.claim = status, str(reason or "")[:1000], _utcnow(), None
        if control is not None:
            from sqlalchemy.orm import object_session
            from core.database import Session as DbSession
            chat = object_session(row).get(DbSession, session_id)
            if chat is not None:
                chat.plan_state = control
        return None

    view = _write(session_id, apply)
    if view is None:
        return None
    view = latest(session_id) or view
    try:
        wakeups.cancel_where(session_id, origin=ORIGIN, reason=f"the goal ended ({status})")
    except Exception:
        logger.debug("goal wakeups not cancelled", exc_info=True)
    autonomy.log(session_id, owner, f"goal_{status}", ref=view["id"], by=by, detail=str(reason or "")[:400])
    if activity and view.get("limit_source") != "lead_run":
        from core import activity_log
        text = " ".join(str(view.get("text") or "").split())
        activity_log.record(owner, "goal", status, ref=view["id"], session_id=session_id,
                            title=f"{text[:100] or 'Goal'} in {autonomy.chat_title(session_id)}", detail=reason)
    if notice:
        card = summary(view)
        extra = {"goal_summary": {k: view.get(k) for k in
                                  ("id", "status", "text", "turns", "progress_text", "elapsed", "reason")}}
        from src.agent import runs as agent_runs
        if agent_runs.is_active(session_id):
            _spawn(_notice_after_run(session_id, card, f"goal_{status}", extra))
        else:
            autonomy.chat_notice(session_id, card, kind=f"goal_{status}", extra=extra)
        title = f"{_END_TITLE.get(status, 'Goal ended')} in {autonomy.chat_title(session_id)}"
        from src.agent import lead
        if not lead.is_live_worker_chat(session_id):
            autonomy.notify(session_id, owner, title, _notice_body(view), source="goal")
    from src.agent import lead
    lead.on_goal_end(session_id, owner, status, reason, by=by)
    return view


async def _notice_after_run(session_id: str, card: str, kind: str, extra: dict) -> None:
    from src.agent import autonomy
    await _settle(session_id, seconds=30.0)
    await asyncio.to_thread(autonomy.chat_notice, session_id, card, kind=kind, extra=extra)


def _notice_body(goal: dict) -> str:
    """Plain notification body: goal, turns / progress, why."""
    text = " ".join(str(goal.get("text") or "").split())
    meta = " · ".join(x for x in (f"{goal.get('turns') or 0} turns", goal.get("progress_text") or "") if x)
    return f"{text[:160]}{'…' if len(text) > 160 else ''} ({meta}). {goal.get('reason') or ''}".strip()


def summary(goal: dict) -> str:
    """Goal end card text (markdown)."""
    head = {"met": "**Goal met**", "limit": "**Goal ended at a limit**", "stopped": "**Goal stopped**"}.get(
        goal.get("status"), "**Goal ended**")
    meta = [f"{goal.get('turns') or 0} turn{'s' if goal.get('turns') != 1 else ''}"]
    if goal.get("elapsed"):
        meta.append(goal["elapsed"])
    if goal.get("progress_text"):
        meta.append(goal["progress_text"])
    text = " ".join(str(goal.get("text") or "").split())
    lines = [f"{head} · " + " · ".join(meta), "", "> " + (text[:400] + ("…" if len(text) > 400 else ""))]
    if goal.get("reason"):
        lines += ["", ("Checker: " if goal.get("status") == "met" else "Why: ") + str(goal["reason"])]
    rem = (goal.get("progress") or {}).get("remaining")
    if rem and goal.get("status") != "met":
        lines += ["", f"Remaining: {rem}"]
    return "\n".join(lines)


def stop(session_id: Optional[str], owner: Any = None, *, by: str = "user", reason: str = "") -> Optional[dict]:
    """User Stop / control off / dock Cancel: goal ends as stopped. In a project run's lead or worker chat the
    user's stop ends the running turn only (the Goal is the run's: Stop run ends it); returns the goal with
    ``turn_only``."""
    if not session_id or active(session_id) is None:
        return None
    if by == "user":
        from src.agent import lead
        if lead.keeps_goal(str(session_id)):
            lead.stop_turn(str(session_id))
            return {**(active(session_id) or {}), "turn_only": True}
    return finish(str(session_id), owner, "stopped", reason or ("you stopped it" if by == "user" else by), by=by)


def leave_control(session_id: str, owner: Any, state: str) -> str:
    """The Plan control left orange: the goal ends and ``state`` is saved in one commit. A project run's chat keeps
    its Goal (the user's click stops the running turn only); returns the state."""
    from src.agent import lead
    if lead.keeps_goal(str(session_id)):
        lead.stop_turn(str(session_id))
        return "goal"
    if finish(str(session_id), owner, "stopped", "you turned the Goal control off", by="user",
              control=state) is None:
        from src.plans import state as plan_state
        return plan_state.set(session_id, state, owner) or state
    return state


def before_fire(session_id: str, owner: Any) -> str:
    """Wakeup runner, goal row due: '' = fire (no daily wakeup budget); else why not (limit ends it)."""
    goal = active(session_id)
    if goal is None:
        return "the goal ended"
    if goal.get("wait"):
        return "the goal waits for the user"
    if goal.get("limit_source") == "lead_run":
        return ""
    lim = {"turns": goal["max_turns"], "hours": goal["max_hours"]}
    where = ("the project lead run's limits" if goal.get("limit_source") == "lead"
             else "Settings > Agent Tools > Long runs")
    if goal["turns"] >= lim["turns"]:
        finish(session_id, owner, "limit", f"reached {lim['turns']} turns (limit set in {where})")
        return "goal turn limit"
    try:
        started = datetime.fromisoformat(goal["started_at"].rstrip("Z"))
    except Exception:
        started = None
    if started is not None and (_utcnow() - started).total_seconds() >= lim["hours"] * 3600:
        finish(session_id, owner, "limit", f"reached {_hours_text(lim['hours'])} h (limit set in {where})")
        return "goal time limit"
    return ""


def shift_clock(session_id: str, seconds: float) -> Optional[Dict[str, Any]]:
    """Restore: the active goal's hours clock skips ``seconds`` (archived time never counts toward max_hours)."""
    seconds = float(seconds or 0)
    if not session_id or seconds <= 0:
        return None

    def apply(row):
        if row.started_at is not None:
            row.started_at = min(_utcnow(), row.started_at + timedelta(seconds=seconds))
    try:
        return _write(str(session_id), apply)
    except Exception:
        logger.debug("goal clock not shifted for %s", session_id, exc_info=True)
        return None


def active_chats() -> List[tuple]:
    """(session_id, owner) of every active goal (restart pause)."""
    from core.database import ChatGoal
    db = _db()
    try:
        return [(r.session_id, r.owner) for r in db.query(ChatGoal).filter(ChatGoal.status == ACTIVE).all()]
    finally:
        db.close()
