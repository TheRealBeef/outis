"""Project lead: one run state (``run_control``), pauses (by you / limit / model host / restart), Resume, the
working-time clock and turn-only stops in run chats (Run state).

Only "goal met" and the user's Stop run end a run; limits, host outages and a restart pause it."""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from typing import Any, Dict, List, Optional
from core.jsonutil import loads_or
from src.agent import lead as _lead
from .state import (
    AWAITING,
    HOLD,
    LIVE,
    LeadError,
    _LOCK,
    _chats_used,
    _counted_from,
    _forget_members,
    _iso,
    _limit_arg,
    _limits,
    _ping,
    _run_row,
    _short,
    _turns_used,
    _utcnow,
    _workers,
    default_limits,
    limit_caps,
)

logger = logging.getLogger(__name__)

PAUSE_USER, PAUSE_LIMIT, PAUSE_HOST, PAUSE_RESTART = "user", "limit", "host", "restart"
ARCHIVED_REASON = "the project was archived"
STOPPED_BY_USER = "you stopped the project"


# ── working-time clock (the hours limit) ──────────────────────────────────

def _open_questions(row) -> List[dict]:
    """The run's open question cards the user sees (src/questions/; a walk card while its page is current)."""
    try:
        from src.questions import store as qstore
        cs = qstore.open_cards(run_id=row.id, any_owner=True)
        if any(c.get("source") == "walk" for c in cs):
            page = qstore._walk_page(row.owner, row.project_id)
            cs = [c for c in cs if qstore.mirrored(c, page)]
        return cs
    except Exception:
        logger.debug("run questions not read for %s", row.id, exc_info=True)
        return []


def _waits_on_user(db, row) -> bool:
    """The lead's wait, open questions or a brief waiting for Start, and no worker at work: the run waits on
    the user."""
    from core.database import LeadWorker
    if row.status != "active" or row.paused_at:
        return False
    if not (_lead.live_wait(row) or _open_questions(row) or _phase(row) == AWAITING):
        return False
    return db.query(LeadWorker.id).filter(LeadWorker.lead_id == row.id, LeadWorker.status == "running").first() is None


def _clock_on(db, row) -> bool:
    if row.status != "active" or row.paused_at or _waits_on_user(db, row):
        return False
    if walked_alone(db, row) and not _turn_running(row.session_id):  # the user is walking
        return not (_walk(db, row) or {}).get("active")
    return True


def _legacy_seconds(row, now: datetime) -> float:
    since = _counted_from(row)
    end = row.paused_at or row.ended_at or now
    return max(0.0, (end - since).total_seconds()) if since else 0.0


def sync_clock(db, row, now: Optional[datetime] = None) -> bool:
    """Bank working time up to now and start / stop the clock for the run's state. True = row changed."""
    now = now or _utcnow()
    changed = False
    if row.worked_seconds is None:
        row.worked_seconds, row.worked_since, changed = _legacy_seconds(row, now), None, True
    on = _clock_on(db, row)
    if row.worked_since is not None and not on:
        row.worked_seconds = float(row.worked_seconds or 0) + max(0.0, (now - row.worked_since).total_seconds())
        row.worked_since, changed = None, True
    elif on and row.worked_since is None:
        row.worked_since, changed = now, True
    return changed


def hours_used(row, now: Optional[datetime] = None) -> float:
    """Working hours: not paused, not waiting on the user."""
    now = now or _utcnow()
    if row.worked_seconds is None:
        secs = _legacy_seconds(row, now)
    else:
        secs = float(row.worked_seconds or 0)
        if row.worked_since is not None and row.status == "active":
            secs += max(0.0, (now - row.worked_since).total_seconds())
    return secs / 3600


def clock_project(owner: Any, project_id: Optional[str]) -> None:
    """A project ping: the active run's clock follows its state (questions, Start, workers)."""
    if not project_id:
        return
    from core.database import LeadRun
    try:
        db = _lead._db()
        try:
            q = db.query(LeadRun).filter(LeadRun.project_id == project_id, LeadRun.status == "active")
            for row in q.all():
                if sync_clock(db, row):
                    db.commit()
        finally:
            db.close()
    except Exception:
        logger.debug("lead clock not synced for %s", project_id, exc_info=True)


# ── the one run state ─────────────────────────────────────────────────────

def _labels() -> Dict[str, str]:
    from src.constants import LEAD_CONTROL_LABELS
    return LEAD_CONTROL_LABELS


def _action(kind: Optional[str], **extra) -> Optional[Dict[str, Any]]:
    from src.constants import LEAD_ACTION_LABELS
    return {"kind": kind, "label": LEAD_ACTION_LABELS[kind], **extra} if kind else None


def _turn_running(sid: str) -> bool:
    try:
        from src.agent import runs as agent_runs
        return bool(agent_runs.is_active(sid))
    except Exception:
        return False


def _restart_paused(run_sid: str, ws: list) -> bool:
    """The lead or a live worker paused by a restart (autonomy pause, no run pause)."""
    try:
        from src.agent import autonomy
        sids = [run_sid] + [w.session_id for w in ws if w.status in ("queued", "running", "blocked")]
        return any(autonomy.paused(s) for s in sids)
    except Exception:
        return False


def run_control(db, row, ws: Optional[list] = None) -> Dict[str, Any]:
    """{state, reason, label, detail, action {kind, label, question?} | None, can_stop, since, limit?, auto_resume?}.
    Same on the Overview head, lead-chat strip, Goal tab, Needs you and Android."""
    from src.constants import LEAD_LIMIT_WORDS
    lab = _labels()
    out: Dict[str, Any] = {"state": "", "reason": "", "label": "", "detail": "", "action": None,
                           "can_stop": row.status == "active", "since": None}
    if row.status != "active":
        reason = ("goal_met" if row.status == "done"
                  else "archived" if ARCHIVED_REASON in str(row.reason or "") else "stopped")
        out.update(state="ended", reason=reason, label=lab[f"ended:{reason}"], since=_iso(row.ended_at),
                   detail=_short(row.reason, 200) if reason == "stopped" and row.reason != STOPPED_BY_USER else "",
                   action=_action("hand_off"), secondary=[_action("restart")] if _restartable(db, row) else [])
        return out
    ws = _workers(db, row.id) if ws is None else ws
    if row.paused_at:
        reason = row.pause_reason if row.pause_reason in (PAUSE_USER, PAUSE_LIMIT, PAUSE_HOST, PAUSE_RESTART) else PAUSE_USER
        out.update(state="paused", reason=reason, since=_iso(row.paused_at))
        if reason == PAUSE_LIMIT:
            which = row.pause_detail if row.pause_detail in LEAD_LIMIT_WORDS else "turns"
            lim = _limits(row)
            used = {"hours": round(hours_used(row), 2), "turns": _turns_used(db, row), "chats": _chats_used(row, ws)}
            out.update(label=lab["paused:limit"].format(which=LEAD_LIMIT_WORDS[which]), action=_action("reset"),
                       limit={"which": which, "used": used[which], "limit": lim[which]},
                       detail=f"{used[which]:g} of {lim[which]} {LEAD_LIMIT_WORDS[which]} used")
        else:
            out.update(label=lab[f"paused:{reason}"], action=_action("resume"))
            if reason == PAUSE_HOST:
                out["auto_resume"] = not str(row.pause_detail or "").startswith("refused")
                out["detail"] = ("Resumes by itself when the model host answers again." if out["auto_resume"]
                                 else _short(row.pause_detail, 200))
            elif reason == PAUSE_USER and row.pause_detail:
                out["detail"] = _short(row.pause_detail, 200)
        return out
    if _restart_paused(row.session_id, ws):
        out.update(state="paused", reason=PAUSE_RESTART, label=lab["paused:restart"], action=_action("resume"))
        return out
    if _waits_on_user(db, row):
        qs = _open_questions(row)
        held = _lead.live_wait(row)
        if held:
            q = next((c for c in qs if c.get("id") == held.get("question")), None)
            out.update(state="waiting", reason="lead", label=lab["waiting:lead"],
                       detail=_short(held.get("note"), 200),
                       action=_action("answer", question=str(q["id"]), tab="overview") if q else _action("resume"))
        elif qs:
            out.update(state="waiting", reason="question", label=lab["waiting"],
                       detail=_short(qs[0].get("title"), 160),
                       action=_action("answer", question=str(qs[0].get("id") or ""),
                                      tab="review" if qs[0].get("source") == "walk" else "overview"))
        else:
            out.update(state="waiting", reason="start", label=lab["waiting"],
                       detail="The proposal waits for your Start.", action=_action("start"))
        return out
    busy = _turn_running(row.session_id) or any(_turn_running(w.session_id) for w in ws if w.status in LIVE)
    out.update(state="running" if busy else "sleeping", label=lab["running" if busy else "sleeping"],
               action=_action("pause"))
    if not busy:
        out["detail"] = ("Waiting for its workers." if any(w.status in LIVE for w in ws)
                         else "Between turns.")
    return out


def _restartable(db, row) -> bool:
    """An ended run can reopen (Restart) while its lead chat leads no other active run and works in none."""
    from core.database import LeadRun, LeadWorker
    if row.status == "active":
        return False
    if (db.query(LeadRun.id).filter(LeadRun.session_id == row.session_id, LeadRun.status == "active")
            .first() is not None):
        return False
    return (db.query(LeadWorker.id).join(LeadRun, LeadRun.id == LeadWorker.lead_id)
            .filter(LeadWorker.session_id == row.session_id, LeadWorker.status.in_(LIVE),
                    LeadRun.status == "active").first()) is None


def control_for_run(run_id: str) -> Optional[Dict[str, Any]]:
    db = _lead._db()
    try:
        row = _run_row(db, run_id)
        return run_control(db, row) if row is not None else None
    finally:
        db.close()


# ── pause ─────────────────────────────────────────────────────────────────

def _run_chat_ids(db, row) -> List[str]:
    from core.database import LeadWorker
    ws = db.query(LeadWorker.session_id).filter(LeadWorker.lead_id == row.id, LeadWorker.status.in_(LIVE)).all()
    return [row.session_id] + [r[0] for r in ws]


def pause_run(run_id: str, reason: str, detail: str = "", *, by: str = "server") -> bool:
    """Hold the run: waiting wakeups pause, no worker starts, running turns finish their step. A limit pause
    replaces a softer one; otherwise the first reason stays. True = it paused now (or its reason changed)."""
    with _LOCK:
        db = _lead._db()
        try:
            row = _run_row(db, run_id)
            if row is None or row.status != "active":
                return False
            if row.paused_at and not (reason == PAUSE_LIMIT and row.pause_reason != PAUSE_LIMIT):
                return False
            sync_clock(db, row)
            row.paused_at = row.paused_at or _utcnow()
            row.pause_reason, row.pause_detail = reason, str(detail or "")[:300] or None
            sync_clock(db, row)
            db.commit()
            sids, sid, owner, pid = _run_chat_ids(db, row), row.session_id, row.owner, row.project_id
            text = run_control(db, row)["label"]
        finally:
            db.close()
    _lead._hold_wakeups(sids, HOLD)
    _log(sid, owner, "lead_paused", ref=run_id, detail=f"{reason}: {detail}"[:300])
    _ping(owner, pid, "lead")
    if reason in (PAUSE_LIMIT, PAUSE_HOST):
        _notify(owner, pid, f"{_project_name(pid) or 'Project'}: {text}",
                "Raise the limit and resume on the project's Overview." if reason == PAUSE_LIMIT
                else "The run goes on when the model host answers again (or Resume on the Overview).",
                ref=f"lead-pause:{run_id}", run_id=run_id)
    return True


def turn_failed(session_id: str, owner: Any, why: str, *, refused: bool = False) -> bool:
    """A lead / worker turn failed twice (or its continuation was refused): the run pauses for the model host
    instead of ending. True = handled here (the caller ends nothing)."""
    if not _lead.in_run(session_id):
        return False
    try:
        db = _lead._db()
        try:
            row = _run_of_chat_row(db, session_id)
            run_id = row.id if row is not None else None
        finally:
            db.close()
    except Exception:
        return False
    if not run_id:
        return False
    pause_run(run_id, PAUSE_HOST, ("refused: " if refused else "") + _short(why, 200))
    return True


def host_up(session_id: str) -> Optional[bool]:
    """The lead chat's model host answers (True), not (False), unknown (None). One live probe."""
    import asyncio
    from core.database import Session as DbSession
    db = _lead._db()
    try:
        url = str(db.query(DbSession.endpoint_url).filter(DbSession.id == session_id).scalar() or "")
    finally:
        db.close()
    if not url:
        return None
    try:
        from src.models import hosts
        key = hosts.host_key(url)
        eps = [e for e in hosts._endpoint_rows() if hosts.host_key(getattr(e, "base_url", "") or "") == key]

        async def _probe():
            if eps:
                return await hosts.endpoint_status(eps[0], force=True)
            return await hosts.probe_host(url)
        try:
            asyncio.get_running_loop()
            return None
        except RuntimeError:
            st = asyncio.run(_probe())
        return st.get("state") in ("up", "waking") if st.get("state") not in (None, "unknown") else None
    except Exception:
        logger.debug("model host not probed for %s", session_id, exc_info=True)
        return None


_LAST_HOST_SWEEP = {"at": 0.0}


def host_sweep(force: bool = False) -> List[str]:
    """Wakeup runner pass: runs paused for the model host resume once it answers (every
    LEAD_HOST_POLL_SECONDS at most). Returns resumed run ids."""
    from core.database import LeadRun
    from src.constants import LEAD_HOST_POLL_SECONDS
    now = time.monotonic()
    if not force and now - _LAST_HOST_SWEEP["at"] < LEAD_HOST_POLL_SECONDS:
        return []
    _LAST_HOST_SWEEP["at"] = now
    db = _lead._db()
    try:
        rows = [(r.id, r.owner, r.project_id, r.session_id) for r in db.query(LeadRun).filter(
            LeadRun.status == "active", LeadRun.pause_reason == PAUSE_HOST, LeadRun.paused_at.isnot(None)).all()
            if not str(r.pause_detail or "").startswith("refused")]
    finally:
        db.close()
    out = []
    for run_id, owner, pid, sid in rows:
        if _lead.host_up(sid) is True:
            try:
                resume(owner, run_id, by="server")
                out.append(run_id)
            except LeadError as exc:
                if getattr(exc, "limit", ""):
                    pause_run(run_id, PAUSE_LIMIT, exc.limit)
                else:
                    logger.debug("lead run %s not resumed after the host came back", run_id, exc_info=True)
    return out


# ── resume ────────────────────────────────────────────────────────────────

def _apply_limits(row, limits: Optional[dict]) -> None:
    if not isinstance(limits, dict):
        return
    d, cap, old = default_limits(), limit_caps(), _limits(row)
    row.max_hours = _limit_arg(limits.get("hours"), old["hours"] or d["hours"], cap["hours"])
    row.max_turns = _limit_arg(limits.get("turns"), old["turns"] or d["turns"], cap["turns"])
    row.max_chats = _limit_arg(limits.get("chats"), old["chats"] or d["chats"], cap["chats"])


def _reset_counts(db, row) -> None:
    """Reset & resume / Restart: hours worked, turns and chats all count afresh from now (a fresh window: any
    other near-full counter would pause the run again at once). Limits themselves stay unless raised."""
    row.worked_seconds, row.worked_since = 0.0, None
    row.turns_base = int(row.turns_base or 0) + _turns_used(db, row)
    row.chats_base = len(_workers(db, row.id))


def _over(db, row) -> str:
    """The first limit the run has reached ('' = none)."""
    lim = _limits(row)
    if hours_used(row) >= lim["hours"]:
        return "hours"
    if _turns_used(db, row) >= lim["turns"]:
        return "turns"
    return ""


def _held_messages(sid: str, since: Optional[datetime]) -> int:
    """The user's messages saved in the lead chat while paused (they wait for Resume)."""
    if since is None:
        return 0
    try:
        from core.database import ChatMessage
        db = _lead._db()
        try:
            return db.query(ChatMessage.id).filter(ChatMessage.session_id == sid, ChatMessage.role == "user",
                                                   ChatMessage.timestamp >= since).count()
        finally:
            db.close()
    except Exception:
        return 0


def resume(owner: Any, run_id: str, *, limits: Optional[dict] = None, reset: bool = False,
           by: str = "user") -> Dict[str, Any]:
    """One Resume for every pause: ``reset`` counts hours, turns and chats afresh (Reset & resume), ``limits``
    raise them; a limit pause needs one or the other (409 when the counts are neither reset nor below the limits); held wakeups fire, restart-paused chats go on, the lead's Goal is re-armed when it ended, workers an
    older limit end stopped queue again, and the lead wakes when it has news (a limit / host pause, held
    messages), or its own wait ends (Resume = go on)."""
    from src.agent import autonomy, goals, wakeups
    from src.projects import store as projects
    from src.constants import LEAD_LIMIT_WORDS
    run = _lead._user_run(owner, run_id)
    project_id = run["project_id"]
    if run["status"] != "active":
        raise LeadError("This run has ended; Hand off again for new work.", 409)
    try:
        project = projects.get(owner, project_id, detail=False)
    except projects.ProjectError as exc:
        raise LeadError(str(exc), getattr(exc, "status", 404))
    if project.get("status") != projects.ACTIVE:
        raise LeadError("The project is archived; restore it first.", 409)
    with _LOCK:
        db = _lead._db()
        try:
            row = _run_row(db, run["id"])
            reason, paused_at = (row.pause_reason or PAUSE_USER) if row.paused_at else "", row.paused_at
            _apply_limits(row, limits)
            if reset:
                _reset_counts(db, row)
            over = _over(db, row)
            if (not over and reason == PAUSE_LIMIT and row.pause_detail == "chats"
                    and _chats_used(row, _workers(db, row.id)) >= _limits(row)["chats"]):
                over = "chats"
            if over:
                lim = _limits(row)
                used = {"hours": f"{hours_used(row):.1f} h", "turns": str(_turns_used(db, row)),
                        "chats": str(_chats_used(row, _workers(db, row.id)))}[over]
                db.rollback()
                raise LeadError(f"Reset the counts, or raise the {LEAD_LIMIT_WORDS[over]} limit above {used} "
                                f"(it is {lim[over]}).", 409, limit=over)
            row.paused_at, row.pause_reason, row.pause_detail = None, None, None
            back = []
            before = loads_or(row.ended_live, {})
            if isinstance(before, dict) and before:
                for w in _workers(db, row.id):
                    if w.id in before and w.status == "stopped":
                        w.status, w.ended_at = ("checking" if before[w.id] == "checking" else "queued"), None
                        back.append(f'W{int(w.number or 0)} "{w.name or ""}"')
                row.ended_live = None
            sync_clock(db, row)
            db.commit()
            sid, goal, done_when, run_id = row.session_id, row.goal, row.done_when, row.id
            new = _limits(row)
            sids = _run_chat_ids(db, row)
        finally:
            db.close()
    if back:
        _forget_members()
    waited = _lead.end_wait(run_id, "resume") if by == "user" else False
    for s in sids:
        try:
            wakeups.unpause(s, user_turn=False)
        except Exception:
            logger.debug("lead chat %s wakeups not resumed", s, exc_info=True)
    for s in paused_chats(_lead.get(owner, run_id) or run):
        try:
            autonomy.resume_after_restart(s, owner)
        except Exception:
            logger.debug("lead chat %s not resumed", s, exc_info=True)
    autonomy.resume(sid, owner)
    if goals.active(sid) is None:
        goals.start(sid, owner, _goal_text(goal, done_when))
    held = _held_messages(sid, paused_at)
    if reason in (PAUSE_LIMIT, PAUSE_HOST) or back or held or waited:
        why = {PAUSE_LIMIT: (f"after its limit ({'counts reset, ' if reset else ''}limits now {new['hours']} h, "
                             f"{new['turns']} turns, {new['chats']} chats)"),
               PAUSE_HOST: "after the model host was unavailable"}.get(reason, "")
        note = (f"[Lead] The run was resumed {why or 'by the user'}."
                + (f" Workers queued again: {', '.join(back)}." if back else "")
                + (" The user wrote while it was paused: read their messages above and act on them." if held else "")
                + (" Your wait is over: the user wants you to go on." if waited else "")
                + " Pick up where the run left off.")
        _wake_now(sid, owner, note=note)
    if reason == PAUSE_HOST:
        for w in (_lead.get(owner, run_id) or {}).get("workers") or []:
            if w["status"] == "running" and not _turn_running(w["session_id"]) and goals.active(w["session_id"]):
                if not any(x.get("status") in ("pending", "due") for x in wakeups.list_for_chat(w["session_id"])):
                    goals.arm(w["session_id"], owner)
    _log(sid, owner, "lead_resumed", ref=run_id, detail=f"{reason or 'restart'} by {by}" + (" (reset)" if reset else ""))
    _ping(owner, project_id, "lead")
    _lead._spawn(_lead.schedule(run_id))
    return _lead.get(owner, run_id)


# ── restart an ended run ──────────────────────────────────────────────────

def restart(owner: Any, run_id: str, *, message: Any = "", limits: Optional[dict] = None,
            by: str = "user") -> Dict[str, Any]:
    """Restart (a stopped or goal-met run): the same run reopens with its goal, brief and
    plan; counts start afresh (limits may be raised); workers its end stopped queue again; the lead's Goal is
    re-armed and it wakes, with ``message`` as the user's words when given (Restart the run and send)."""
    from src.agent import autonomy, goals
    from src.constants import LEAD_TEXT_MAX_CHARS
    from src.projects import store as projects
    text = str(message or "").strip()[:LEAD_TEXT_MAX_CHARS * 2]
    last = _lead._user_run(owner, run_id)
    project_id = last["project_id"]
    try:
        project = projects.get(owner, project_id, detail=False)
    except projects.ProjectError as exc:
        raise LeadError(str(exc), getattr(exc, "status", 404))
    if project.get("status") != projects.ACTIVE:
        raise LeadError("The project is archived; restore it first.", 409)
    if last["status"] == "active":
        raise LeadError("This run is still open; resume or steer it.", 409)
    _lead._refuse_busy_chat(last["session_id"])
    with _LOCK:
        db = _lead._db()
        try:
            row = _run_row(db, last["id"])
            if row is None or row.status == "active" or not _restartable(db, row):
                raise LeadError("That run changed meanwhile; reload.", 409)
            was = row.status
            hist = loads_or(row.history, [])
            hist.append({"at": _iso(row.ended_at), "status": row.status, "reason": row.reason or "",
                         "limits": _limits(row)})
            row.history = json.dumps(hist[-20:])
            _apply_limits(row, limits)
            row.status, row.reason, row.ended_at = "active", "", None
            row.continued = int(row.continued or 0) + 1
            back = []
            before = loads_or(row.ended_live, {})
            for w in _workers(db, row.id):
                if isinstance(before, dict) and w.id in before and w.status == "stopped":
                    w.status, w.ended_at = ("checking" if before[w.id] == "checking" else "queued"), None
                    back.append(f'W{int(w.number or 0)} "{w.name or ""}"')
            row.ended_live = None
            _reset_counts(db, row)
            sync_clock(db, row)
            db.commit()
            sid, goal, done_when, run_id = row.session_id, row.goal, row.done_when, row.id
            new = _limits(row)
        finally:
            db.close()
    _forget_members()
    autonomy.resume(sid, owner)
    if goals.active(sid) is None:
        goals.start(sid, owner, _goal_text(goal, done_when))
    if text:
        _lead._save_message(sid, "user", text, {"lead_steer": True, "lead_restart": run_id})
    note = (f"[Lead] The user restarted the run ({'after it reached its goal' if was == 'done' else 'after a stop'}): "
            f"same goal, brief and plan; counts start afresh (limits {new['hours']} h, {new['turns']} turns, "
            f"{new['chats']} chats)."
            + (f" Workers queued again: {', '.join(back)}." if back else "")
            + (" Their message above says what to do now; act on it." if text else " Pick up where the run left off.")
            + (" The goal was met before: judge what is left against the done-when; claim it met again only with "
               "new evidence." if was == "done" else ""))
    _wake_now(sid, owner, note=note)
    _log(sid, owner, "lead_restarted", ref=run_id, detail=f"after {was} by {by}")
    _ping(owner, project_id, "lead")
    _lead._spawn(_lead.schedule(run_id))
    return _lead.get(owner, run_id)


# ── turn-only stops in run chats ──────────────────────────────────────────

def keeps_goal(session_id: Optional[str]) -> bool:
    """The chat leads, or works in, an active run: its Goal belongs to the run (only Stop run ends it)."""
    if not session_id or not _lead.in_run(session_id):
        return False
    try:
        from src.agent import goals
        if goals.active(session_id) is None:
            return False
    except Exception:
        return False
    return bool(_lead.is_lead_chat(session_id) or _lead.is_live_worker_chat(session_id))


def chat_run_control(session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """{project_id, run_id, role lead | worker, control} for the Goal tab of a lead / live worker chat, else None."""
    if not session_id or not _lead.in_run(session_id):
        return None
    db = _lead._db()
    try:
        from .state import _active_run_for_lead_chat
        row = _active_run_for_lead_chat(db, session_id)
        role = "lead"
        if row is None:
            w = _lead._worker_for_chat(db, session_id)
            row = _run_row(db, w.lead_id) if w is not None and w.status in LIVE else None
            role = "worker"
        if row is None or row.status != "active":
            return None
        return {"project_id": row.project_id, "run_id": row.id, "role": role, "control": run_control(db, row),
                "limits": _limits(row), "limit_caps": limit_caps()}
    finally:
        db.close()


def stop_turn(session_id: str) -> bool:
    """Stop the chat's running turn only."""
    try:
        from src.agent import runs as agent_runs
        rid = agent_runs.get_run_id(session_id)
        return bool(rid and agent_runs.stop(session_id, rid))
    except Exception:
        logger.debug("turn not stopped in %s", session_id, exc_info=True)
        return False


def paused_lead_refusal(session_id: Optional[str]) -> str:
    """The user's message in a lead chat whose run is paused: held (the chat offers Resume and send / send as a
    plain message). '' = send as usual."""
    if not session_id or not _lead.in_run(session_id):
        return ""
    try:
        db = _lead._db()
        try:
            from .state import _active_run_for_lead_chat
            row = _active_run_for_lead_chat(db, session_id)
            if row is None or not row.paused_at:
                return ""
            label = run_control(db, row)["label"]
        finally:
            db.close()
    except Exception:
        return ""
    return (f"The project run is paused ({label}). Resume the run and send, or send it as a plain message: "
            "it waits in the chat until Resume.")


def note_walk_turn(run_id: str) -> None:
    """The user's walk answer or move woke the lead: that turn doesn't count against the run's turns."""
    _WALK_DUE.add(run_id)


def take_walk_turn(db, row) -> bool:
    """Lead turn end: one walk turn banked when the user's walk input started it."""
    if row.id not in _WALK_DUE:
        return False
    _WALK_DUE.discard(row.id)
    row.walk_turns = int(row.walk_turns or 0) + 1
    return True


_WALK_DUE: set = set()


from .views import _phase, _run_of_chat_row, _walk, walked_alone  # noqa: E402
from .chats import _goal_text, _log, _wake_now  # noqa: E402
from .brief import _notify, _project_name  # noqa: E402
from .user import paused_chats  # noqa: E402
