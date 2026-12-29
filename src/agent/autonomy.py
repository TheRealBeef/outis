"""per-chat background state (loops, plans, helpers, Stop)."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import time
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional
from src.settings.read import setting_int

logger = logging.getLogger(__name__)

TURN_REQUEST: ContextVar[Optional[dict]] = ContextVar("outis_autonomy_turn_request", default=None)
CONTINUATION: ContextVar[Optional[dict]] = ContextVar("outis_autonomy_continuation", default=None)
TURN: ContextVar[Any] = ContextVar("outis_chat_turn", default=None)  # the running chat turn, by identity


def begin_turn() -> Any:
    turn = object()
    TURN.set(turn)
    return turn


def end_turn(turn: Any) -> int:
    """After the turn's answer is saved. Returns how much helper news it took without saving it."""
    try:
        from src.agent import subagents
        return subagents.release_taken(turn)
    except Exception:
        logger.warning("helper news of an ended turn not released", exc_info=True)
        return 0
QUEUED: ContextVar[Optional[dict]] = ContextVar("outis_autonomy_queued", default=None)

REQUEST_FIELDS = ("preset_id", "mode", "use_web", "allow_web_search", "allow_bash", "workspace",
                  "thinking_mode", "reasoning_effort", "selected_endpoint_id")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


from core.owner_identity import row_owner as norm_owner
from core.jsonutil import loads_or
from src.constants import PLAN_TOOLS

_owner = norm_owner


def owner_clause(column, owner: Any):
    """SQL filter for ``owner`` rows (NULL and '' = ownerless)."""
    from core.owner_identity import owner_clause as _clause
    return _clause(column, norm_owner(owner), empty="ownerless")


def _db():
    from core.database import SessionLocal
    return SessionLocal()


# ── per-chat row ──────────────────────────────────────────────────────────

def _row(db, session_id: str, owner: Any = None, *, create: bool = True):
    from core.database import ChatAutonomy, Session as DbSession
    row = db.query(ChatAutonomy).filter(ChatAutonomy.session_id == session_id).first()
    if row is None and create:
        if db.query(DbSession.id).filter(DbSession.id == session_id).first() is None:
            return None
        row = ChatAutonomy(session_id=session_id, owner=_owner(owner) or None)
        db.add(row)
        db.flush()
    return row


def chat_owner(session_id: str) -> str:
    """Chat's owner (normalized), '' when unknown."""
    try:
        from core.database import Session as DbSession
        db = _db()
        try:
            value = db.query(DbSession.owner).filter(DbSession.id == session_id).scalar()
        finally:
            db.close()
        return _owner(value)
    except Exception:
        return ""


def chat_usable(session_id: str) -> str:
    """'' when background work may run, else reason. Archive / Trash reasons (``LIFECYCLE_HOLD_REASONS``):
    waiting work holds (``held``), never cancelled; restore resumes it."""
    from src.constants import CHAT_ARCHIVED_REASON, CHAT_TRASHED_REASON
    try:
        from core.database import Session as DbSession
        db = _db()
        try:
            row = db.query(DbSession).filter(DbSession.id == session_id).first()
        finally:
            db.close()
    except Exception:
        return "the chat could not be read"
    if row is None:
        return "the chat is gone"
    if getattr(row, "trashed_at", None) is not None:
        return CHAT_TRASHED_REASON
    try:
        from src.projects import store as _projects
        why = _projects.hold_reason(_projects.project_of_session(session_id, getattr(row, "owner", "") or ""))
        if why:
            return why
    except Exception:
        pass
    if getattr(row, "archived", False):
        return CHAT_ARCHIVED_REASON
    if str(getattr(row, "mode", "") or "") == "chat":
        return "the chat is in chat mode (no tools)"
    return ""


def held(why: Any) -> bool:
    """``chat_usable`` reason that holds waiting work (archive / Trash), not ends it."""
    from src.constants import LIFECYCLE_HOLD_REASONS
    return bool(why) and why in LIFECYCLE_HOLD_REASONS


def state(session_id: str, owner: Any = None) -> Dict[str, Any]:
    """Chat's plan-auto / pause / run count state (read-only)."""
    out = {"warning": "", "plan_auto": True, "paused": False, "runs_in_row": 0, "silent": 0, "pause": None,
           "idle_in_row": 0}
    if not session_id:
        return out
    db = _db()
    try:
        row = _row(db, session_id, owner, create=False)
        if row is None:
            return out
        out.update(plan_auto=bool(row.plan_auto), paused=bool(row.paused),
                   runs_in_row=int(row.runs_in_row or 0), silent=_silent(row), pause=loads_or(row.pause_info, None),
                   idle_in_row=int(row.idle_in_row or 0), warning=row.warning or "")
        return out
    finally:
        db.close()


def set_plan_auto(session_id: str, owner: Any, on: bool, *, by: str = "user") -> Dict[str, Any]:
    db = _db()
    try:
        row = _row(db, session_id, owner)
        if row is None:
            return {"error": "chat not found"}
        row.plan_auto = bool(on)
        db.commit()
    finally:
        db.close()
    if not on:
        try:
            from src.agent import wakeups
            wakeups.cancel_where(session_id, origin="plan", reason=f"plan auto-continue turned off by {by}")
        except Exception:
            logger.debug("plan wakeups not cancelled", exc_info=True)
    log(session_id, owner, "plan_auto_on" if on else "plan_auto_off", by=by)
    return state(session_id, owner)


def resume(session_id: str, owner: Any) -> None:
    """User wrote; unpause, restart-paused wakeups wait again."""
    if not session_id:
        return
    try:
        from src.agent import goals
        goals.end_wait(session_id, "the user wrote")
    except Exception:
        logger.debug("goal wait not ended for %s", session_id, exc_info=True)
    try:
        db = _db()
        try:
            row = _row(db, session_id, owner, create=False)
            if row is not None and (row.paused or row.idle_in_row or row.failed_in_row or row.warning
                                    or row.runs_in_row or row.pause_info):
                row.paused = False
                row.runs_in_row, row.pause_info = 0, None
                row.idle_in_row = 0
                row.failed_in_row = 0
                row.warning = None
                db.commit()
        finally:
            db.close()
        from src.agent import subagents, wakeups
        subagents.resume_paused(session_id, owner)
        wakeups.unpause(session_id, user_turn=True)
    except Exception:
        logger.debug("autonomy resume failed for %s", session_id, exc_info=True)


def paused(session_id: str) -> bool:
    return bool(state(session_id).get("paused"))


def background_active(session_id: str) -> bool:
    """Something runs or waits in chat (turn, live helper, waiting wakeup)."""
    from src.agent import subagents
    from core.database import ChatHelper, ChatWakeup
    try:
        from src.agent import runs as agent_runs
        if agent_runs.is_active(session_id):
            return True
    except Exception:
        pass
    db = _db()
    try:
        if db.query(ChatHelper.id).filter(ChatHelper.session_id == session_id,
                                          ChatHelper.status.in_(subagents.WORKING)).first():
            return True
        return db.query(ChatWakeup.id).filter(ChatWakeup.session_id == session_id,
                                              ChatWakeup.status.in_(("pending", "due", "firing"))).first() is not None
    finally:
        db.close()


def clear_warning(session_id: str) -> None:
    """No-progress note handled (Lookout verdict) or chat idle: not shown/rechecked."""
    db = _db()
    try:
        row = _row(db, session_id, None, create=False)
        if row is not None and row.warning:
            row.warning = None
            row.idle_in_row = 0
            db.commit()
    finally:
        db.close()


def count_run(session_id: str, owner: Any, n: int = 1) -> int:
    """One more run without the user (``n`` = -1: it did not start). Returns the count."""
    db = _db()
    try:
        row = _row(db, session_id, owner)
        if row is None:
            return 0
        row.runs_in_row = max(0, int(row.runs_in_row or 0) + n)
        db.commit()
        return int(row.runs_in_row)
    finally:
        db.close()


def _silent(row) -> int:
    """Own runs in a row that made no call (``last_progress.silent``)."""
    data = loads_or(row.last_progress, {})
    return int(data.get("silent") or 0) if isinstance(data, dict) else 0


def _set_silent(session_id: str, owner: Any, n: int) -> None:
    db = _db()
    try:
        row = _row(db, session_id, owner, create=n > 0)
        if row is not None and _silent(row) != n:
            data = loads_or(row.last_progress, {})
            row.last_progress = json.dumps({**(data if isinstance(data, dict) else {}), "silent": n})
            db.commit()
    finally:
        db.close()


def _count_silent(obs: "TurnObserver") -> None:
    """One more own run that called nothing and had something to do; any other turn starts the count again."""
    n = state(obs.session_id, obs.owner)["silent"]
    if not obs.continuation or obs.tool_calls or obs.progress():
        _set_silent(obs.session_id, obs.owner, 0)
    elif not obs.errored and not nothing_expected(obs.session_id):
        _set_silent(obs.session_id, obs.owner, n + 1)


async def review_runs(session_id: str, owner: Any) -> str:
    """Progress review once ``autonomous_run_check`` runs passed without the user, or ``IDLE_RUNS_CHECK`` in a row made
    no call (once until one does): "" = go on, "wait" = the reviewer does not answer (ask again later), "paused" =
    the user decides."""
    from src.constants import IDLE_RUNS_CHECK
    from src.lookout import watch
    st = state(session_id, owner)
    count, silent = st["runs_in_row"], st["silent"] == IDLE_RUNS_CHECK
    if count < max(1, setting_int("autonomous_run_check")) and not silent:
        return ""
    item = {"kind": "chat", "id": session_id, "session_id": session_id, "owner": owner,
            "count": max(count, IDLE_RUNS_CHECK) if silent else count, "silent": IDLE_RUNS_CHECK if silent else 0}
    verdict = await watch.review(item)
    now = state(session_id, owner)
    if now["paused"] or now["runs_in_row"] < count or (silent and now["silent"] != st["silent"]):
        return ""  # stopped, or the user wrote meanwhile: their word counts
    if verdict is None:
        _review_waits(session_id, owner, count, item.get("failed") or "", now["pause"])
        return "wait"
    if silent:
        _set_silent(session_id, owner, IDLE_RUNS_CHECK + 1)
    if verdict["verdict"] == "pause":
        pause_chat(session_id, owner, reason=verdict["reason"] or "no real progress", count=count)
        return "paused"
    _set_row(session_id, owner, runs_in_row=0, pause_info=None)
    hint = verdict.get("hint") if verdict["verdict"] == "steer" else ""
    if hint:
        watch._HINTS[session_id] = hint
    words = f"going on with a hint: {hint}" if hint else f"real progress, going on. {verdict['reason']}"
    log(session_id, owner, "runs_reviewed", by="lookout", detail=f"{item['count']} runs: {words}".strip())
    return ""


REVIEW_WAIT_WHY = {"unreachable": "the reviewer model does not answer",
                   "unreadable": "the reviewer model answers, but not in the form the review needs"}


def _review_waits(session_id: str, owner: Any, count: int, failed: str, pause: Optional[dict]) -> None:
    """The due progress review has no verdict: the chat's runs wait; after a while the user is told, once."""
    from src.constants import PROGRESS_REVIEW_ASK_USER_SECONDS
    why = REVIEW_WAIT_WHY.get(failed, REVIEW_WAIT_WHY["unreachable"])
    held = pause if (pause or {}).get("kind") == "review_wait" else None
    info = {"kind": "review_wait", "at": _utcnow().isoformat() + "Z", "ask_user": False, **(held or {}),
            "count": count, "reason": f"The progress review is due, but {why}. It is asked again."}
    waited = (_utcnow() - datetime.fromisoformat(info["at"].rstrip("Z"))).total_seconds()
    tell = not info["ask_user"] and waited >= PROGRESS_REVIEW_ASK_USER_SECONDS
    info["ask_user"] = bool(info["ask_user"] or tell)
    _set_row(session_id, owner, pause_info=json.dumps(info))
    if held is None or held.get("reason") != info["reason"]:
        log(session_id, owner, "review_waits", by="server", detail=f"{count} runs: {why}")
    if tell:
        notify(session_id, owner, f"{chat_title(session_id)} waits for its progress review",
               info["reason"] + " Continue goes on without it.", source="waiting_for_you", kind="paused")


def review_retry_seconds(session_id: str) -> int:
    from src.constants import PROGRESS_REVIEW_RETRY_SECONDS, PROGRESS_REVIEW_SLOW_RETRY_SECONDS
    slow = (state(session_id)["pause"] or {}).get("ask_user")
    return PROGRESS_REVIEW_SLOW_RETRY_SECONDS if slow else PROGRESS_REVIEW_RETRY_SECONDS


USER_PAUSED = "you paused the goal"
CONTINUE_WHERE = "Press Continue in the tab above the message box"


def pause_view(st: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """What people see of a chat's pause: ``{kind, head, reason, detail, ask_user, at, ...}``; None = nothing to lift."""
    from src.constants import PAUSE_HEADS
    pause = st.get("pause") or None
    if pause is None or not (st.get("paused") or pause.get("ask_user")):
        return None
    kind, reason = str(pause.get("kind") or ""), str(pause.get("reason") or "")
    return {**pause, "head": PAUSE_HEADS.get(kind, "Paused"),
            "detail": "It goes on by itself once the host answers." if kind == "host"
            else "Write what to change, or Continue." if kind == "dropped" else "" if reason == USER_PAUSED else reason}


def pause_chat(session_id: str, owner: Any, *, reason: str, count: int = 0) -> None:
    """No real progress: the chat's own runs wait for the user (Needs you); nothing is thrown away."""
    _set_row(session_id, owner, paused=True, pause_info=json.dumps(
        {"kind": "review", "reason": reason, "count": count, "at": _utcnow().isoformat() + "Z"}))
    log(session_id, owner, "runs_paused", by="lookout", detail=f"{count} runs: {reason}")
    chat_notice(session_id, f"Paused{f' after {count} runs' if count else ''}: no real progress. {reason} "
                            f"{CONTINUE_WHERE} to go on, or write what to do.",
                kind="progress_review")
    notify(session_id, owner, f"{chat_title(session_id)} is paused", reason, source="waiting_for_you",
           kind="paused")


def paused_for_user(owner: Any) -> List[Dict[str, Any]]:
    """Paused chats and helpers, and goals that wait for the user (``kind``: why)."""
    from core.database import ChatAutonomy, ChatGoal, ChatHelper
    from src.agent import subagents
    db = _db()
    try:
        chats = [(r.session_id, loads_or(r.pause_info, {})) for r in db.query(ChatAutonomy).filter(
            owner_clause(ChatAutonomy.owner, owner), ChatAutonomy.pause_info.isnot(None)).all()]
        # one asked about stays while the main agent lets it go on, until the user acts or it makes progress
        helpers = [(r.id, r.session_id, subagents.label({"name": r.name, "number": r.number}),
                    loads_or(r.pause, {}) if r.status == "paused" and loads_or(r.pause, {}).get("ask_user")
                    else loads_or(r.asked, {}))
                   for r in map(subagents.shown, db.query(ChatHelper).filter(
                       owner_clause(ChatHelper.owner, owner), ChatHelper.status.in_(subagents.LIVE),
                       ChatHelper.pause.isnot(None) | ChatHelper.asked.isnot(None)).all())]
        goals = [(sid, loads_or(wait, {})) for sid, wait in db.query(ChatGoal.session_id, ChatGoal.wait).filter(
            owner_clause(ChatGoal.owner, owner), ChatGoal.status == "active", ChatGoal.wait.isnot(None)).all()]
    finally:
        db.close()
    out = [{"id": sid, "session_id": sid, "label": "", "reason": p.get("reason") or "", "at": p.get("at"),
            "kind": p.get("kind")} for sid, p in chats if p.get("kind") == "review" or p.get("ask_user")]
    asked = {x["id"] for x in out if x["kind"] in ("restart", "dropped")}  # Continue there starts its helpers too
    held = {sid for sid, p in chats if p}
    out += [{"id": sid, "session_id": sid, "label": "", "reason": w["note"], "at": w.get("since"), "kind": "goal_wait"}
            for sid, w in goals if w.get("note") and sid not in held]
    return out + [{"id": hid, "session_id": sid, "label": who, "reason": p.get("reason") or "", "at": p.get("at"),
                   "kind": p.get("kind")}
                  for hid, sid, who, p in helpers if p and sid not in asked]


def park_goal(session_id: str, owner: Any, why: str) -> bool:
    """Archive: the active goal is paused, not ended; after the restore it waits for Continue or a message."""
    from src.agent import goals
    if goals.active(session_id) is None or paused(session_id):
        return False
    _set_row(session_id, owner, paused=True, pause_info=json.dumps(
        {"kind": "goal", "reason": why, "at": _utcnow().isoformat() + "Z"}))
    log(session_id, owner, "goal_paused", by="server", detail=why)
    return True


def pause_goal(session_id: str, owner: Any) -> Dict[str, Any]:
    """The user's Pause on a goal: no further turn, its helpers hold at their next step."""
    from src.agent import goals, subagents
    if goals.active(session_id) is None:
        return {"error": "This chat has no active goal.", "status": 409}
    _set_row(session_id, owner, paused=True, pause_info=json.dumps(
        {"kind": "goal", "reason": USER_PAUSED, "at": _utcnow().isoformat() + "Z"}))
    held = subagents.pause_all(session_id)
    log(session_id, owner, "goal_paused", by="user", detail=f"{held} helpers held")
    return {"ok": True, "helpers": held}


def plan_dropped(session_id: Optional[str], owner: Any, title: str = "") -> bool:
    """The user dropped the plan of a chat that works on a goal: it waits for what they want instead."""
    from src.agent import goals, subagents
    from src.constants import PAUSE_DROPPED_REASON
    if not session_id or goals.active(session_id) is None:
        return False
    _set_row(session_id, owner, paused=True, pause_info=json.dumps(
        {"kind": "dropped", "reason": PAUSE_DROPPED_REASON, "ask_user": True, "at": _utcnow().isoformat() + "Z"}))
    held = subagents.pause_all(session_id)
    log(session_id, owner, "plan_dropped", by="user", detail=f"{title[:200]}; {held} helpers held")
    chat_notice(session_id, f'You dropped the plan{f" “{title}”" if title else ""}. The goal is paused: write what to '
                            "change, or press Continue and the agent works out another way.", kind="plan_dropped")
    return True


GOAL_PAUSES = ("goal", "dropped", "host", "model")


def goal_ended(session_id: str, owner: Any, goal: Dict[str, Any]) -> None:
    """The goal is over: stopped, its helpers stop too. A pause that only held it is lifted; one that holds other
    work (a restart, a progress review, Stop on the chat) stays."""
    from src.agent import subagents, wakeups
    if goal.get("status") == "stopped":
        wakeups.goal_stopped(session_id, subagents.stop_for_goal(session_id, goal.get("started_at")))
    pause = state(session_id)["pause"] or {}
    if not pause:
        return
    waiting = wakeups.list_paused(session_id)
    if pause.get("kind") in GOAL_PAUSES:
        if any(w["reason"] != wakeups.CHAT_PAUSED_REASON for w in waiting):  # a restart held them before
            _set_row(session_id, owner, pause_info=json.dumps(
                {"kind": "restart", "reason": "", "ask_user": True, "at": _utcnow().isoformat() + "Z"}))
            return
    elif waiting:
        return
    _set_row(session_id, owner, paused=False, pause_info=None)
    subagents.resume_paused(session_id, owner, by="server")
    wakeups.unpause_where(session_id, reason=wakeups.CHAT_PAUSED_REASON)


def _failed_goal_turns(session_id: str, owner: Any) -> int:
    """One more goal turn failed for good. Only a good turn or the user starts the count again."""
    db = _db()
    try:
        row = _row(db, session_id, owner)
        if row is None:
            return 1
        row.failed_in_row = int(row.failed_in_row or 0) + 1
        db.commit()
        return int(row.failed_in_row)
    finally:
        db.close()


def goal_turn_went_well(session_id: str) -> None:
    db = _db()
    try:
        row = _row(db, session_id, create=False)
        if row is not None and row.failed_in_row:
            row.failed_in_row = 0
            db.commit()
    finally:
        db.close()


async def pause_failing_goal(session_id: str, owner: Any, why: str) -> bool:
    """The goal's turn failed twice. Host unreachable: wait for it (``host``). Host answers: the calls themselves
    fail (``model``), so the next try waits longer each time and the user is told once."""
    from src.agent import goals, subagents
    from src.constants import GOAL_FAILED_ASK_USER, GOAL_FAILED_RETRY_MAX_SECONDS, GOAL_FAILED_RETRY_SECONDS
    if goals.active(session_id) is None:
        return False
    failed = _failed_goal_turns(session_id, owner)
    now = _utcnow()
    if not await _host_answers(session_id):
        info = {"kind": "host", "reason": f"the model host does not answer ({why})", "at": now.isoformat() + "Z"}
        subagents.pause_all(session_id)
        words = ("The model host does not answer. The goal waits and goes on by itself once it does. "
                 f"{CONTINUE_WHERE} to try now.") if failed == 1 else ""
    else:
        wait = min(GOAL_FAILED_RETRY_SECONDS * 2 ** min(failed - 1, 20), GOAL_FAILED_RETRY_MAX_SECONDS)
        ask = failed >= GOAL_FAILED_ASK_USER
        reason = (f"The model host answers, but the goal's turns fail ({why}; {failed} in a row). Check the chat's "
                  "model and the error in the chat.")
        info = {"kind": "model", "reason": reason, "at": now.isoformat() + "Z", "ask_user": ask, "failed": failed,
                "retry_at": (now + timedelta(seconds=wait)).isoformat() + "Z"}
        words = (f"{reason} It is tried again now and then. {CONTINUE_WHERE} to try now."
                 if failed == GOAL_FAILED_ASK_USER else "")
    _set_row(session_id, owner, paused=True, pause_info=json.dumps(info))
    log(session_id, owner, f"{info['kind']}_paused", by="server", detail=f"{failed} in a row: {why}")
    if words:
        chat_notice(session_id, words, kind="host_paused")
        if info.get("ask_user"):
            notify(session_id, owner, f"The goal in {chat_title(session_id)} is stuck", info["reason"],
                   source="waiting_for_you", kind="paused")
    return True


_HOST_SWEEP = {"at": 0.0}


async def host_sweep(force: bool = False) -> List[str]:
    """Goals paused for the model host go on once it answers, failing ones at their next try. Returns their chats."""
    from core.database import ChatAutonomy
    from src.constants import GOAL_HOST_POLL_SECONDS
    if not force and time.monotonic() - _HOST_SWEEP["at"] < GOAL_HOST_POLL_SECONDS:
        return []
    _HOST_SWEEP["at"] = time.monotonic()

    def rows():
        with contextlib.closing(_db()) as db:
            return [(r.session_id, r.owner, loads_or(r.pause_info, {})) for r in db.query(ChatAutonomy).filter(
                ChatAutonomy.paused.is_(True), ChatAutonomy.pause_info.isnot(None)).all()]
    out, now = [], _utcnow().isoformat() + "Z"
    for sid, owner, info in await asyncio.to_thread(rows):
        kind = info.get("kind")
        if kind not in ("host", "model") or (kind == "model" and str(info.get("retry_at") or "") > now):
            continue
        if await _host_answers(sid):
            await asyncio.to_thread(resume_after_restart, sid, owner, by="server")
            out.append(sid)
    return out


async def _host_answers(session_id: str) -> bool:
    from core.database import Session as DbSession
    from src.models import hosts
    with contextlib.closing(_db()) as db:
        url = str(db.query(DbSession.endpoint_url).filter(DbSession.id == session_id).scalar() or "")
    if not url:
        return False
    try:
        key = hosts.host_key(url)
        eps = [e for e in hosts._endpoint_rows() if hosts.host_key(getattr(e, "base_url", "") or "") == key]
        st = await (hosts.endpoint_status(eps[0], force=True) if eps else hosts.probe_host(url))
    except Exception:
        logger.debug("model host not probed for %s", session_id, exc_info=True)
        return False
    return st.get("state") in ("up", "waking", "error")  # error: it refuses the token, so it is there


def _set_row(session_id: str, owner: Any, **values) -> None:
    db = _db()
    try:
        row = _row(db, session_id, owner)
        if row is not None:
            for k, v in values.items():
                setattr(row, k, v)
            db.commit()
    finally:
        db.close()


def next_helper_number(session_id: str, owner: Any) -> int:
    db = _db()
    try:
        row = _row(db, session_id, owner)
        if row is None:
            return 1
        number = int(row.next_helper_no or 1)
        row.next_helper_no = number + 1
        db.commit()
        return number
    finally:
        db.close()


# ── held calls in a continued turn or a helper ────────────────────────────

def denies_holds(session_id: Optional[str]) -> bool:
    """Auto-review hold = denial (not card) where no card can wait: automation's helper. Elsewhere a timed card
    (``approval_card_timeout_minutes``) waits.
    """
    try:
        from src.agent.subagents import current_helper, helper_parks
        helper = current_helper()
        if helper is not None:
            return not helper_parks(helper.get("id"))
    except Exception:
        pass
    return False


def hold_origin() -> str:
    """Origin a held card's turn resumes as after its timeout ('' = attended turn)."""
    cont = CONTINUATION.get()
    if cont:
        return str(cont.get("origin") or "agent")
    return "queue" if QUEUED.get() else ""


def run_origin() -> str:
    """Kind of run this context is ('' = none known); log detail for child-approval refusals."""
    try:
        from src.agent import subagents
        from src.tools.impl.delegate import in_delegated_run
        if subagents.HELPER_CTX.get() is not None:
            return "helper"
        if in_delegated_run():
            return "delegated run"
        cont = CONTINUATION.get()
        if cont:
            return f"continuation ({cont.get('origin') or '?'} / {cont.get('kind') or '?'})"
        if QUEUED.get():
            return "queued turn"
        if TURN_REQUEST.get() is not None:
            return "chat turn"
    except Exception:  # noqa: BLE001
        pass
    return ""


def denied_hold_result(tool: str, content: Any, review: Optional[dict], *, session_id: Optional[str] = None,
                       owner: Any = None) -> Dict[str, Any]:
    """Denied held call result: reviewer reason + alternative. Logged."""
    review = review if isinstance(review, dict) else {}
    if review.get("failed"):
        from src.trust.authority_messages import fault_sentence
        if session_id:
            log(str(session_id), owner, "auto_denied", by="review", detail=f"{tool}: reviewer outage")
        return {"error": "Not run: " + fault_sentence("reviewer_outage"), "exit_code": 1, "blocked": True,
                "policy": "continuation_review_denied", "fault": "reviewer_outage",
                "review": {k: review.get(k) for k in ("action", "reason", "risk", "failed") if k in review}}
    reason = " ".join(str(review.get("reason") or "it needs the user's OK").split())[:400]
    try:
        from src.agent.subagents import current_helper
        in_helper = current_helper() is not None
    except Exception:
        in_helper = False
    after = ("say so in your report; the main agent can ask the user." if in_helper else
             "if it really needs the user's OK, ask with ask_user blocking=false (the card waits for them; "
             "their answer wakes you) and carry on with what doesn't need it.")
    if session_id:
        log(str(session_id), owner, "auto_denied", by="review",
            detail=f"{tool}: {reason}"[:400])
    return {
        "error": (f"Not run: auto-review held this call ({reason}). Here no approval card can wait, so a held call "
                  "is denied.\nNext: change the approach or narrow the call; "
                  + after),
        "exit_code": 1, "blocked": True, "policy": "continuation_review_denied",
        "review": {k: review.get(k) for k in ("action", "reason", "risk", "failed") if k in review},
    }


# ── audit log and notices ─────────────────────────────────────────────────

def log(session_id: str, owner: Any, event: str, *, ref: Optional[str] = None, by: Optional[str] = None,
        detail: str = "") -> None:
    from src.agent.subagents import is_private
    from core import private_chats
    if is_private(ref) or private_chats.has(session_id):
        detail = ""
    try:
        from core.database import ChatAutonomyLog
        db = _db()
        try:
            db.add(ChatAutonomyLog(session_id=session_id, owner=_owner(owner) or None, event=event,
                                   ref=ref, by=by, detail=str(detail or "")[:1000]))
            db.commit()
        finally:
            db.close()
    except Exception:
        logger.debug("autonomy log %s not written", event, exc_info=True)
    logger.info("[autonomy] %s %s %s %s", session_id, event, ref or "", (detail or "")[:120])


def events(session_id: str, *, since: Optional[datetime] = None, limit: int = 200) -> List[dict]:
    from core.database import ChatAutonomyLog
    db = _db()
    try:
        q = db.query(ChatAutonomyLog).filter(ChatAutonomyLog.session_id == session_id)
        if since is not None:
            q = q.filter(ChatAutonomyLog.at >= since)
        rows = q.order_by(ChatAutonomyLog.id.desc()).limit(limit).all()
        return [{"at": r.at.isoformat() + "Z", "event": r.event, "ref": r.ref, "by": r.by,
                 "detail": r.detail or ""} for r in reversed(rows)]
    finally:
        db.close()


def chat_title(session_id: str) -> str:
    try:
        from core.database import Session as DbSession
        db = _db()
        try:
            return str(db.query(DbSession.name).filter(DbSession.id == session_id).scalar() or "a chat")
        finally:
            db.close()
    except Exception:
        return "a chat"


def notify(session_id: str, owner: Any, title: str, body: str = "", *, always: bool = True,
           source: str = "background_work", kind: str = "", item_id: str = "",
           data: Optional[dict] = None, loud: bool = False, channels: Optional[list] = None) -> None:
    """Background-work notice.

    ``kind`` / ``item_id`` go into feed entry + push payload (Allow this time / Deny)
    ``loud``: phone too while at the desktop (agent waits on a deadline); ``channels``: only these.
    """
    try:
        from src.notify import notifications
        extra = {"channels": channels} if channels is not None else {}
        notifications.spawn(source, title, body, owner=_owner(owner) or None,
                            open=f"#open=chat:{session_id}", ref=item_id or "", kind=kind or "", data=data,
                            loud=loud, **extra)
    except Exception:
        logger.debug("background notice not sent", exc_info=True)


def chat_notice(session_id: str, text: str, *, kind: str = "notice", extra: Optional[dict] = None) -> bool:
    """Server line in chat. A busy chat (turn running / preparing) gets it after that turn, never inside it (keeps
    the turn's rows together, the cached prefix stable) and never dropped."""
    try:
        from src.agent import runs as agent_runs
        if agent_runs.is_busy(session_id):
            _defer_notice(session_id, text, kind, extra)
            return True
        return _post_notice(session_id, text, kind, extra)
    except Exception:
        logger.debug("chat notice not saved for %s", session_id, exc_info=True)
        return False


_DEFERRED_NOTICES: Dict[str, list] = {}


def _defer_notice(session_id: str, text: str, kind: str, extra: Optional[dict]) -> None:
    import threading
    first = session_id not in _DEFERRED_NOTICES
    _DEFERRED_NOTICES.setdefault(session_id, []).append((text, kind, extra))
    if first:
        threading.Thread(target=_flush_after_turn, args=(session_id,), daemon=True,
                         name=f"chat-notice-{session_id[:8]}").start()


def _flush_after_turn(session_id: str) -> None:
    from src.agent import runs as agent_runs
    from src.constants import CHAT_NOTICE_POLL_SECONDS, CHAT_NOTICE_WAIT_SECONDS
    deadline = time.monotonic() + CHAT_NOTICE_WAIT_SECONDS
    while agent_runs.is_busy(session_id) and time.monotonic() < deadline:
        time.sleep(CHAT_NOTICE_POLL_SECONDS)
    for text, kind, extra in _DEFERRED_NOTICES.pop(session_id, []):
        if not _post_notice(session_id, text, kind, extra):
            logger.warning("chat notice for %s not saved: %s", session_id, text[:80])


def _post_notice(session_id: str, text: str, kind: str, extra: Optional[dict]) -> bool:
    try:
        from src.agent.ai_interaction import get_session_manager
        from core.models import ChatMessage
        sm = get_session_manager()
        if sm is None or sm.get_session(session_id) is None:
            return False
        sm.add_message(session_id, ChatMessage("assistant", text, metadata={
            **(extra or {}), "autonomy_notice": {"kind": kind, "at": _utcnow().isoformat() + "Z"}}))
        sm.save_sessions()
        return True
    except Exception:
        logger.debug("chat notice not saved for %s", session_id, exc_info=True)
        return False


# ── stop ──────────────────────────────────────────────────────────────────

def stop_chat(session_id: str, owner: Any, *, by: str = "user", reason: str = "") -> Dict[str, int]:
    """Stop chat background work until user writes. Caller stops own turn."""
    from src.agent import subagents, wakeups
    why = reason or f"stopped by {'you' if by == 'user' else by}"
    helpers = subagents.stop_all(session_id, owner, by=by, reason=why)
    cancelled = wakeups.cancel_where(session_id, reason=why)
    db = _db()
    try:
        row = _row(db, session_id, owner)
        if row is not None:
            row.paused, row.pause_info = True, None
            db.commit()
    finally:
        db.close()
    log(session_id, owner, "stopped", by=by, detail=why)
    try:
        from src.plans import verify as plan_verify
        plan_verify.stop(session_id, owner, by="user" if by == "user" else "server")
    except Exception:
        logger.debug("plan check not stopped for %s", session_id, exc_info=True)
    try:
        from src.agent import goals
        goals.stop(session_id, owner, by=by, reason=why)
    except Exception:
        logger.debug("goal not stopped for %s", session_id, exc_info=True)
    return {"helpers": helpers, "wakeups": cancelled}


# ── turn end: loops, loop guard, plan auto-continue ───────────────────────

class TurnObserver:
    """Watches one chat turn's SSE events (src/chat/routes/chat._safe_stream)."""

    def __init__(self, session_id: str, owner: Any, *, continuation: Optional[dict] = None,
                 turn_id: Optional[str] = None, request: Optional[dict] = None, authority: Any = None):
        self.session_id = session_id
        self.owner = owner
        self.continuation = continuation
        self.turn_id = turn_id
        self.request = request
        self.authority = authority
        self.awaiting_user = False
        self.exhausted = False
        self.errored = False
        self.released = 0
        self.changes = 0
        self.ticks = 0
        self.tool_calls = 0
        self.rounds = 0
        self.calls: set = set()
        self.plan_work = False
        self.preview = ""
        self.waiting = ""
        self.approval_id = ""
        self.waiting_notified = False
        self.ask: Optional[dict] = None
        self.followup = False
        self.loop_ended = False
        self.results: list = []
        self.check_failed = False

    def see(self, chunk: Any) -> None:
        text = str(chunk or "")
        if text.startswith("event: error"):
            self.errored = True
            return
        if not text.startswith("data: {"):
            return
        try:
            data = json.loads(text[6:])
        except ValueError:
            return
        if not isinstance(data, dict):
            return
        kind = data.get("type")
        if kind in (None, "delta") and isinstance(data.get("delta"), str) and len(self.preview) < 300:
            self.preview += data["delta"]
        if isinstance(data.get("round"), int) and data["round"] > self.rounds:
            self.rounds = data["round"]
        if kind == "rounds_exhausted":
            self.exhausted = True
        elif kind == "plan_update":
            verify = (((data.get("data") or {}).get("plan_card") or {}).get("verify") or {})
            if isinstance(verify, dict) and verify.get("state") == "failed" and not verify.get("stalled"):
                self.check_failed = True
        elif kind in ("draft_card", "plan_change", "plan_card"):
            if kind == "plan_card" and (data.get("data") or {}).get("status") == "approved":
                return
            if kind != "draft_card" or (data.get("data") or {}).get("draft_pending", True):
                self.awaiting_user = True
                self.waiting = self.waiting or ("card" if kind == "draft_card" else "plan")
        elif kind in ("agent_terminal", "chat_terminal"):
            self.errored = True
        elif kind == "tool_output":
            self.tool_calls += 1
            tool = str(data.get("tool") or "")
            if len(self.results) < 40:
                self.results.append((tool, str(data.get("command") or "")[:300],
                                     str(data.get("output") or data.get("error") or "")[-600:]))
            if isinstance(data.get("ask_user"), dict) and data["ask_user"].get("blocking") is False:
                return
            if isinstance(data.get("ask_user"), dict) or data.get("approval_required"):
                self.awaiting_user = True
                approval = data.get("approval_required") or (
                    isinstance(data.get("ask_user"), dict) and data["ask_user"].get("kind") == "tool_approval")
                self.waiting = self.waiting or ("approval" if approval else "question")
                if self.ask is None and isinstance(data.get("ask_user"), dict):
                    self.ask = data["ask_user"]
                if isinstance(data.get("ask_user"), dict) and data["ask_user"].get("kind") == "tool_approval":
                    approval_id = str(data["ask_user"].get("approval_id") or "")
                    self.approval_id = self.approval_id or approval_id
                    log(self.session_id, self.owner, "approval_waited", ref=approval_id, detail=tool)
                    if self.continuation:
                        self.waiting_notified = True
                        title = f"Waiting for you in {chat_title(self.session_id)}"
                        deny_at = _deny_at(self.ask)
                        notify(self.session_id, self.owner, title,
                               f"{tool} needs your approval" + (f"; denied at {_clock(deny_at)} if unanswered."
                                                                if deny_at else "."),
                               kind="approval", item_id=approval_id, loud=bool(deny_at),
                               data=app_event_data(self.session_id, "approval", self.ask, title, approval_id))
                return
            if tool == "propose_plan" and (data.get("plan_card") or {}).get("status") == "approved":
                self.plan_work = True
                return
            failed = bool(data.get("error")) or data.get("exit_code") not in (0, None) or data.get("blocked")
            if failed:
                return  # refused ask_user / propose_plan: nothing waits on the user
            if tool == "propose_plan" and not data.get("plan_card"):
                return  # adjusted while it runs: no new Start, nothing waits
            if tool in ("ask_user", "propose_plan"):
                if tool == "ask_user" and self.ask is None and isinstance(data.get("ask_user"), dict):
                    self.ask = data["ask_user"]
                self.awaiting_user = True
                self.waiting = self.waiting or ("question" if tool == "ask_user" else "plan")
                return
            if tool in PLAN_TOOLS or tool == "update_goal":
                self.ticks += 1
            elif tool in ("delegate_task", "schedule_wakeup"):
                if tool == "delegate_task" and "plan_step" in str(data.get("command") or ""):
                    self.plan_work = True
            else:
                self.calls.add(f"{tool}:{' '.join(str(data.get('command') or '').split())[:300]}")
                try:
                    from src.tools.impl.delegate import _is_change
                    if _is_change(tool, data.get("command")):
                        self.changes += 1
                except Exception:
                    pass

    def progress(self) -> bool:
        return bool(self.changes or self.ticks)


def on_turn_end(obs: TurnObserver, *, stopped: bool = False) -> None:
    """After saved turn: wakeups, loop guard, plan continue. Never raises."""
    from src.agent import runs as agent_runs
    if agent_runs.going_down():
        return  # cut off, not ended: its wakeup stays ``firing`` and the next start puts the chat on hold
    try:
        _on_turn_end(obs, stopped=stopped)
    except Exception:
        logger.warning("autonomy turn-end hook failed for %s", obs.session_id, exc_info=True)
    try:
        notify_if_away(obs, stopped=stopped)
    except Exception:
        logger.debug("away notice failed for %s", obs.session_id, exc_info=True)
    try:
        from src.agent import chat_queue
        chat_queue.note_turn_end(obs, stopped=stopped)
    except Exception:
        logger.debug("queue turn end not noted for %s", obs.session_id, exc_info=True)


def on_incognito_turn_end(session_id: str, owner: Any) -> None:
    """No loop, goal or plan runs there; a helper told about still gets its answer or goes to the user."""
    from src.agent import runs as agent_runs, subagents
    try:
        if not agent_runs.going_down():
            subagents.main_turn_ended(session_id, owner)
    except Exception:
        logger.warning("helpers of %s not told of the turn's end", session_id, exc_info=True)


def client_attached(session_id: str) -> bool:
    """app/tab subscribed to chat's running turn."""
    try:
        from src.agent import runs as agent_runs
        run = agent_runs.get_active_run(session_id)
        return run is None or bool(run.subscribers)
    except Exception:
        return True


def _tab_holds_stream(session_id: str) -> bool:
    """A live run with an app/tab subscribed (not "no run")."""
    try:
        from src.agent import runs as agent_runs
        run = agent_runs.get_active_run(session_id)
        return run is not None and bool(run.subscribers)
    except Exception:
        return False


_WAITING_TEXT = {"approval": "A tool call needs your approval.", "question": "The agent asked you a question.",
                 "plan": "A plan waits for your Start.", "card": "A card waits for your answer."}
_WAITING_KIND = {"approval": "approval", "question": "ask_user", "plan": "plan", "card": "card"}


def app_event_data(session_id: str, kind: str, ask: Optional[dict], title: str,
                   approval_id: str = "") -> Optional[dict]:
    """App event for waiting approval / ask_user; else None."""
    try:
        from src.notify import app_events
        ask = ask if isinstance(ask, dict) else {}
        if kind == "approval" and approval_id:
            expires = None
            effects = ask.get("effect_words") or (ask.get("action") or {}).get("effects") or []
            summary = ask.get("summary") or ""
            try:
                from src.tools.approvals import tool_approval_store
                pending = tool_approval_store.peek(approval_id)
                if pending is not None:
                    expires = pending.deny_at or pending.expires_at
                    if not summary or not effects:
                        payload = pending.public_payload()
                        summary = summary or payload.get("summary") or ""
                        effects = effects or payload.get("effect_words") or []
            except Exception:
                pass
            return app_events.approval_data(chat_id=session_id, approval_id=approval_id, title=title,
                                            summary=summary or ask.get("question") or "A tool call needs your approval.",
                                            effects=effects, expires_at=expires)
        if kind == "ask_user" and ask.get("question"):
            options = ask.get("options")
            qs = ask.get("questions") if isinstance(ask.get("questions"), list) else []
            if not options and len(qs) == 1 and qs[0].get("kind") == "single":
                options = qs[0].get("options")
            return app_events.ask_user_data(chat_id=session_id, question=ask.get("question"),
                                            options=options, title=title, question_id=ask.get("question_id") or "")
    except Exception:
        logger.debug("app event data failed for %s", session_id, exc_info=True)
    return None


def _last_answer(session_id: str) -> tuple:
    """Chat's newest saved assistant row: (id, content), ("", "") if none."""
    try:
        from core.database import ChatMessage, SessionLocal
        with SessionLocal() as db:
            row = (db.query(ChatMessage.id, ChatMessage.content)
                   .filter(ChatMessage.session_id == session_id, ChatMessage.role == "assistant")
                   .order_by(ChatMessage.timestamp.desc()).first())
        return (str(row[0]), str(row[1] or "")) if row else ("", "")
    except Exception:
        return "", ""


def _message_source(continuation: Optional[dict]) -> str:
    """``event: message`` source of continuation turn: helper / wakeup / continuation."""
    origin = str((continuation or {}).get("origin") or "")
    kind = str((continuation or {}).get("kind") or "")
    if "helper" in origin or "helper" in kind:
        return "helper"
    if kind in ("timer", "at", "turn_end") or origin in ("agent", "plan", "goal"):
        return "wakeup"
    return "continuation"


def _deny_at(ask: Optional[dict]) -> float:
    """Approval card's self-deny epoch, 0 = none."""
    try:
        return float((ask or {}).get("deny_at") or 0) if isinstance(ask, dict) else 0.0
    except (TypeError, ValueError):
        return 0.0


def _clock(epoch: float) -> str:
    """HH:MM in the app's timezone."""
    from src.agent.wakeups import _local_clock
    return _local_clock(datetime.fromtimestamp(epoch, timezone.utc).replace(tzinfo=None))


_WAIT_TOLD: Dict[str, Any] = {}  # chat -> since of the goal wait already told


def notify_if_away(obs: TurnObserver, *, stopped: bool = False) -> None:
    """Notify when turn ends with no app/tab open. A tab holding the stream gets the finished turn as a web
    Notifications row only (the tab showing the chat marks it read)."""
    sid = obs.session_id
    if stopped or not sid:
        return
    if client_attached(sid):
        if _tab_holds_stream(sid) and not (obs.awaiting_user or obs.followup or obs.loop_ended
                                           or obs.continuation) and not _goal_waits(sid, obs, ["browser"]):
            _turn_done(sid, obs, channels=["browser"])
        return
    if obs.awaiting_user:
        if not obs.waiting_notified:
            kind = _WAITING_KIND.get(obs.waiting, "card")
            title = f"Waiting for you in {chat_title(sid)}"
            deny_at = _deny_at(obs.ask) if kind == "approval" else 0.0
            body = _WAITING_TEXT.get(obs.waiting, _WAITING_TEXT["card"])
            if deny_at:
                body = body[:-1] + f"; denied at {_clock(deny_at)} if unanswered."
            notify(sid, obs.owner, title, body, source="waiting_for_you",
                   kind=kind, item_id=obs.approval_id if kind == "approval" else "", loud=bool(deny_at),
                   data=app_event_data(sid, kind, obs.ask, title, obs.approval_id))
        return
    if _goal_waits(sid, obs):
        return
    if obs.followup:
        return
    if obs.loop_ended:
        cont = obs.continuation or {}
        notify(sid, obs.owner, f"Loop finished in {chat_title(sid)}",
               f"{cont.get('loop_k')} of {cont.get('loop_n')} turns done." + (" The last one failed." if obs.errored else ""))
        return
    if obs.continuation and not obs.errored:
        msg_id, text = _last_answer(sid)
        if msg_id:
            from src.notify import app_events
            title = f"New message in {chat_title(sid)}"
            app_events.send_message(_owner(obs.owner) or None, chat_id=sid, message_id=msg_id, title=title,
                                    text=text or obs.preview, source=_message_source(obs.continuation),
                                    notify_source="turn_done")
            return
    _turn_done(sid, obs)


def _goal_waits(sid: str, obs: TurnObserver, channels: Optional[list] = None) -> bool:
    """The chat's goal waits for the user: one notice per wait with its note, instead of "Answer ready"."""
    from src.agent import goals
    wait = goals.waiting(sid)
    if not wait:
        return False
    if _WAIT_TOLD.get(sid) != wait.get("since"):
        _WAIT_TOLD[sid] = wait.get("since")
        notify(sid, obs.owner, f"Waiting for you in {chat_title(sid)}", str(wait.get("note") or ""),
               source="waiting_for_you", kind="goal_wait", channels=channels)
    return True


def _turn_done(sid: str, obs: TurnObserver, *, channels: Optional[list] = None) -> None:
    """"Answer ready" / "A turn failed" notice; ``channels`` limits where it goes."""
    preview = " ".join(obs.preview.split())[:240]
    if obs.errored:
        title, body = f"A turn failed in {chat_title(sid)}", preview or "Open the chat to see why."
    else:
        title, body = f"Answer ready in {chat_title(sid)}", preview or "Open the chat to read it."
    notify(sid, obs.owner, title, body, source="turn_done", channels=channels)


_LAST_TURN: Dict[str, tuple] = {}


def keep_turn(session_id: str, owner: Any, request: Any, authority: Any, *, first: bool = True) -> None:
    """Save the turn's request and sealed rights, so a wakeup after a restart has the same ones. ``first``: starts
    keeping them (a chat with a saved helper); else only renews."""
    from src.agent import wakeups
    db = _db()
    try:
        row = _row(db, session_id, owner, create=first)
        if row is None or not (first or row.last_turn):
            return
        row.last_turn = json.dumps({"request": wakeups._request_json(request or {}),
                                    "authority": wakeups._authority_json(authority) if authority is not None else None})
        db.commit()
    except Exception as e:
        db.rollback()
        logger.warning("last turn of chat %s not saved: %s", session_id, e)
    finally:
        db.close()


PLAN_NOTE = "Continue with the next step of the approved plan."


def _on_turn_end(obs: TurnObserver, *, stopped: bool) -> None:
    """Arm at most one continuation: own wakeup > loop hop > plan loop."""
    from src.agent import wakeups
    sid, owner = obs.session_id, obs.owner
    if not sid:
        return
    cont = obs.continuation or {}
    if cont.get("id"):
        wakeups.mark_fired(str(cont["id"]), errored=obs.errored and not stopped, stopped=stopped)
    if obs.request is not None or obs.authority is not None:
        _LAST_TURN[sid] = (obs.request, obs.authority)
        if len(_LAST_TURN) > 500:
            _LAST_TURN.clear()
        keep_turn(sid, owner, obs.request, obs.authority, first=False)
    from src.agent import goals
    from src.plans import brief
    brief.settle_pending(sid)
    if stopped:
        wakeups.cancel_where(sid, kind="turn_end", reason="the turn was stopped")
        try:
            from src.agent import runs as agent_runs
            if agent_runs.user_stopped(sid):
                goals.stop(sid, owner, by="user", reason="you pressed Stop")
        except Exception:
            logger.debug("goal not stopped for %s", sid, exc_info=True)
        return
    if obs.continuation:
        log(sid, owner, "turn_end", ref=str(obs.continuation.get("id") or ""), by="server",
            detail=f"{obs.tool_calls} calls, {obs.changes} changes")
    if obs.changes:
        log(sid, owner, "change", by="agent", detail=str(obs.changes))
    from src.agent import subagents
    _count_silent(obs)
    if not (obs.awaiting_user or waits_for_user(sid)):
        subagents.main_turn_ended(sid, owner)
    st = state(sid, owner)
    goal = goals.note_turn(sid, owner)
    if obs.awaiting_user:
        pause_plan_for_question(sid)
        return
    if st["paused"]:
        return
    if obs.released and not (cont and obs.errored):
        wakeups.add_server(sid, owner, kind="helper_result", origin="helper", note=subagents.WAKE_NOTE,
                           request=obs.request, authority=obs.authority)
    if goals.waiting(sid) is not None:
        return
    if obs.continuation and cont.get("origin") != goals.ORIGIN:
        _progress_check(obs)
    _arm_next(obs, st, cont)
    if goal is not None and goals.on_turn_end(obs, armed=obs.followup):
        obs.followup = True


def _arm_next(obs: TurnObserver, st: Dict[str, Any], cont: dict) -> None:
    """Own wakeup > retry > plan check > loop hop > plan loop; sets ``obs.followup``."""
    from src.agent import wakeups
    sid, owner = obs.session_id, obs.owner
    fired = wakeups.fire_turn_end(sid, turn_id=obs.turn_id)
    if fired:
        obs.followup = True
        return
    if obs.continuation and obs.errored:
        obs.followup = True
        return
    from src.plans import verify as plan_verify
    if cont.get("origin") == plan_verify.ORIGIN:
        if obs.check_failed and _verifying(sid, owner):
            obs.followup = bool(plan_verify.arm(sid, owner, request=obs.request, authority=obs.authority))
            return
        if plan_verify.stalled(sid, owner):
            obs.loop_ended = True
            return
        if plan_verify.end_without_verdict(sid, owner) is not None:
            obs.loop_ended = True
            return
    elif _verifying(sid, owner):
        obs.followup = bool(plan_verify.arm(sid, owner, request=obs.request, authority=obs.authority))
        return
    k, n = int(cont.get("loop_k") or 0), int(cont.get("loop_n") or 0)
    plan_hop = cont.get("origin") == "plan"
    if cont.get("origin") != "agent" and only_waits(obs):
        return
    if k and n:
        if plan_hop and plan_flow(sid, owner) == HELPERS_DO_IT:
            return
        plan_done = plan_hop and not _plan_open(sid, owner)
        if k < n and not plan_done and (wakeups.get(str(cont.get("id"))) or {}).get("status") != "cancelled":
            wakeups.add_server(sid, owner, kind="turn_end", origin=str(cont.get("origin") or "agent"),
                               note=str(cont.get("note") or PLAN_NOTE), request=obs.request,
                               authority=obs.authority, dedupe=False, loop_k=k + 1, loop_n=n)
            wakeups.fire_turn_end(sid, turn_id=None)
            obs.followup = True
        else:
            obs.loop_ended = True
        return
    from src.projects import guided
    if guided.sleeps(sid):
        return
    if plan_flow(sid, owner) == GOES_ON and _plan_turn(obs, _active_plan(sid, owner)):
        obs.followup = bool(arm_plan_loop(sid, owner, request=obs.request, authority=obs.authority))


def waits_for_user(session_id: str) -> bool:
    """The chat asked the user something that holds it, or its last turn left a card open."""
    from core.database import UserQuestion
    from src.agent import chat_queue
    if (chat_queue._ENDS.get(session_id) or {}).get("awaiting_user"):
        return True
    with contextlib.closing(_db()) as db:
        return db.query(UserQuestion.id).filter(
            UserQuestion.session_id == session_id, UserQuestion.status == "open",
            UserQuestion.blocking.is_(True)).first() is not None


def carry_on(session_id: str, owner: Any) -> Optional[str]:
    """Nothing runs or waits, but a goal or an open plan is left: its next turn."""
    from src.agent import subagents, wakeups
    if (paused(session_id) or subagents.any_working(session_id) or waits_for_user(session_id)
            or wakeups.list_for_chat(session_id, pending_only=True)):
        return None
    return _next_work(session_id, owner)


def _next_work(session_id: str, owner: Any) -> Optional[str]:
    from src.agent import goals
    from src.projects import guided
    if guided.sleeps(session_id):
        return None
    request, authority = last_sealed(session_id)
    if state(session_id, owner)["plan_auto"] and _plan_open(session_id, owner):
        return arm_plan_loop(session_id, owner, request=request, authority=authority)
    return goals.arm(session_id, owner, request=request, authority=authority)


QUESTION_PAUSE_REASON = "waiting for the user's answer"


def pause_plan_for_question(session_id: Optional[str]) -> int:
    """A blocking question pauses the plan loop (its pending hops are cancelled); the answer's turn arms it again
    when steps stay open. The agent never cancels a wakeup to ask."""
    if not session_id:
        return 0
    from src.agent import wakeups
    try:
        return wakeups.cancel_where(session_id, kind="turn_end", origin="plan", reason=QUESTION_PAUSE_REASON)
    except Exception:
        logger.debug("plan loop not paused for %s", session_id, exc_info=True)
        return 0


def arm_plan_loop(session_id: str, owner: Any, *, request: Any = None, authority: Any = None) -> Optional[str]:
    """Loop of approved plan's open steps (one turn each), fired now."""
    from src.agent import wakeups
    plan = _active_plan(session_id, owner)
    left = len(_open_steps(plan))
    if not left or not _free_steps(session_id, plan):
        return None
    n = wakeups.loop_cap(left)
    wid = wakeups.add_server(session_id, owner, kind="turn_end", origin="plan", note=PLAN_NOTE,
                             request=request, authority=authority, loop_k=1, loop_n=n)
    wakeups.fire_turn_end(session_id, turn_id=None)
    return wid


def only_waits(obs: TurnObserver) -> bool:
    """The turn moved nothing itself (no call, tick or plan step handed out) and helpers are at it: their results
    are the next turn."""
    from src.agent import subagents
    if obs.calls or obs.errored or obs.ticks or obs.plan_work:
        return False
    return subagents.any_working(obs.session_id)


GOES_ON, HELPERS_DO_IT = "goes_on", "helpers"


def _free_steps(session_id: str, plan: Optional[dict]) -> List[tuple]:
    """Open steps no helper is working on."""
    from src.agent import subagents
    if not plan:
        return []
    busy = subagents.step_helpers(session_id, plan.get("id"))
    return [s for s in _open_steps(plan) if s[0] not in busy]


def plan_flow(session_id: Optional[str], owner: Any) -> str:
    """How the approved plan goes on after a turn: GOES_ON (its loop takes the next free step), HELPERS_DO_IT (every
    open step has a working helper, whose report wakes the chat), "" (no open plan, or it doesn't continue)."""
    from src.projects import guided
    if not session_id or not state(session_id, owner)["plan_auto"] or guided.sleeps(session_id):
        return ""
    plan = _active_plan(session_id, owner)
    if not _open_steps(plan):
        return ""
    return GOES_ON if _free_steps(session_id, plan) else HELPERS_DO_IT


def nothing_expected(session_id: str) -> bool:
    """A turn without a change is right here: a guided run before Start, or helpers do the work."""
    from src.agent import subagents
    from src.projects import guided
    return guided.sleeps(session_id) or guided.scoping(session_id) or subagents.any_working(session_id)


def _plan_turn(obs: TurnObserver, plan: Optional[dict]) -> bool:
    """Turn worked on approved plan."""
    if (obs.continuation or {}).get("origin") in ("plan", "helper", "job") or obs.ticks or obs.plan_work:
        return True
    if not plan:
        return False
    from src.agent import subagents
    reported = subagents.step_helpers(obs.session_id, plan.get("id"), statuses=subagents.TERMINAL)
    return (not any(s.get("done") for s in plan.get("steps") or [])
            or any(n in reported for n, _ in _open_steps(plan)))


NO_PROGRESS_HEAD = "No progress in the last "
# for the model only, after the warning the user sees
WARNING_ADVICE = (". Change the approach, split the work differently, or stop with a summary of what is blocked (ask_user "
                  "only if what blocks it is a choice or information only the user has).")


def _progress_check(obs: TurnObserver) -> None:
    """Flag no-progress / repeated note / failing turns; never stops."""
    from src.constants import WAKEUP_FAILED_MAX
    sid, owner = obs.session_id, obs.owner
    cont = obs.continuation or {}
    waits = nothing_expected(sid)
    db = _db()
    try:
        row = _row(db, sid, owner)
        if row is None:
            return
        try:
            data = loads_or(row.last_progress, {})
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        prev_calls = {str(c) for c in (data.get("calls") or [])}
        row.failed_in_row = int(row.failed_in_row or 0) + 1 if obs.errored else 0
        new_calls = obs.calls - prev_calls
        if obs.progress() or new_calls:
            row.idle_in_row = 0
        elif not waits:
            row.idle_in_row = int(row.idle_in_row or 0) + 1
        row.last_progress = json.dumps({**data, "calls": sorted(obs.calls)[:60]})
        idle, failed = int(row.idle_in_row), int(row.failed_in_row)
        limit = max(1, setting_int("wakeup_max_idle"))
        warning = ""
        if failed >= WAKEUP_FAILED_MAX:
            warning = f"The last {failed} runs ended in errors"
        elif idle >= limit:
            warning = f"{NO_PROGRESS_HEAD}{idle} runs"
        row.warning = warning or None
        db.commit()
    finally:
        db.close()
    if warning:
        log(sid, owner, "no_progress_flag", by="server", detail=warning)


def _active_plan(session_id: str, owner: Any) -> Optional[dict]:
    """Chat's approved plan (not checklist), or None."""
    try:
        from src.plans import store as plans_store
        plan = plans_store.active_plan(owner, session_id)
    except Exception:
        return None
    if not plan or plan.get("kind", "plan") != "plan" or plan.get("status") != "approved":
        return None
    return plan


def _open_steps(plan: Optional[dict]) -> List[tuple]:
    """(1-based number, text) of plan's open steps."""
    if not plan:
        return []
    return [(i + 1, str(s.get("text") or "")) for i, s in enumerate(plan.get("steps") or []) if not s.get("done")]


def _verifying(session_id: str, owner: Any) -> bool:
    try:
        from src.plans import store as plans_store
        return plans_store.verifying_plan(owner, session_id) is not None
    except Exception:
        return False


def _plan_open(session_id: str, owner: Any) -> bool:
    return bool(_open_steps(_active_plan(session_id, owner)))


def _plan_started(session_id: str, owner: Any) -> bool:
    """Some approved-plan step done (its first turn ran)."""
    plan = _active_plan(session_id, owner)
    return bool(plan) and any(s.get("done") for s in plan.get("steps") or [])


# ── the live status block (each model round of the main chat) ─────────────

def _ago(seconds: float) -> str:
    seconds = int(max(0, seconds))
    if seconds < 90:
        return f"{seconds}s"
    if seconds < 5400:
        return f"{seconds // 60}m"
    return f"{seconds // 3600}h{(seconds % 3600) // 60:02d}m"


def status_block(session_id: str, owner: Any = None) -> str:
    """'' when nothing runs/waits; else compact [Background] note."""
    from src.agent import goals, subagents, wakeups
    from src.projects import guided
    from src.constants import AUTONOMY_STATUS_HELPERS, AUTONOMY_STATUS_MAX_CHARS
    lines = []  # (rank, text): the lowest ranks go whole when the note is too long
    parts = {True: [], False: []}
    for h in subagents.list_for_chat(session_id, live_only=False, limit=50):
        if h["status"] in subagents.TERMINAL and h.get("delivered"):
            continue
        steps = ", ".join(str(n) for n in h.get("plan_steps") or [])
        name = f'#{h["number"]} "{h["name"][:40]}"' + (f" (plan step {steps})" if steps else "")
        decide = h["status"] == "paused" and (h.get("pause") or {}).get("kind") in ("review", "ask")
        how = {"running": f"running, {h['rounds']} rounds, {_ago(h['elapsed_s'])}",
               "queued": "queued" + (f" ({h['queue_ahead']} ahead)" if h.get("queue_ahead") else ""),
               "waiting": "waiting for the user's approval",
               "paused": "paused" + (": decide (steer, continue or stop)" if decide else "; goes on by itself")}
        parts[decide].append(f"{name} {how.get(h['status'], h['status'] + ', result follows')}")
    if parts[True] or parts[False]:
        shown = parts[True] + parts[False]
        more = len(shown) - AUTONOMY_STATUS_HELPERS
        lines.append((0, "Helpers: " + " · ".join(shown[:AUTONOMY_STATUS_HELPERS])
                      + (f" · {more} more (delegate_task action=status)" if more > 0 else "") + "."))
    st = state(session_id, owner)
    if st.get("warning"):
        lines.append((1, f"Note: {st['warning']}{WARNING_ADVICE}"))
    goal_line = goals.status_line(session_id)
    if goal_line:
        lines.append((0, goal_line))
    plan_line = _plan_line(session_id, owner, goal=bool(goal_line))
    if plan_line:
        lines.append((0, plan_line))
    ws = [w for w in wakeups.list_for_chat(session_id, pending_only=True)
          if w.get("origin") == "agent" and w.get("status") != "firing"]
    if ws:
        lines.append((2, "Wakeups: " + " · ".join(
            f'{w["when_text"]}{" (loop " + w["loop_text"] + ")" if w.get("loop_text") else ""} "{w["note"][:50]}"'
            for w in ws[:3]) + "."))
    try:
        from src.lookout import watch as lookout_watch
        hint = lookout_watch.hint_for(session_id)
    except Exception:
        hint = ""
    if hint:
        lines.append((3, f"Lookout suggests: {hint}"))
    while len(lines) > 1 and sum(len(x) + 1 for _, x in lines) > AUTONOMY_STATUS_MAX_CHARS and max(lines)[0] > 0:
        lines.remove(max(lines, key=lambda x: x[0]))
    text = "[Background] " + " ".join(x for _, x in lines) if lines else ""
    run = guided.status_line(session_id)
    return f"{text}\n[Review] {run}".strip() if run else text


PLAN_GO_ON = ("Plan: take the first open step no helper works on (steps marked helper next to it: start their helpers "
              "together), do it or a part of it, tick what is finished with update_steps + its result, then end the "
              "turn: the next step continues by itself (don't arm it). Need the user: ask_user pauses the plan and the "
              "answer resumes it.")
PLAN_GO_ON_AGAIN = "Plan: go on with the first open step no helper works on, same rules as before."


def _plan_line(session_id: str, owner: Any, *, goal: bool) -> str:
    """The approved plan's rule for this turn; the pinned plan has the steps."""
    flow = plan_flow(session_id, owner)
    if not flow:
        from src.plans import store as plans_store
        plan = _active_plan(session_id, owner) if goal else None
        return f"Plan: {plans_store.ticked_note(plan)}" if plan and plans_store.ticked_note(plan) else ""
    if flow == HELPERS_DO_IT:
        return ("Plan: a helper works on every open step; leave those to them. Do what is left besides, or wait with "
                "a turn without a call: the reports continue you.")
    if goal or (CONTINUATION.get() or {}).get("origin") not in (None, "agent") or not _plan_started(session_id, owner):
        return PLAN_GO_ON
    no, step = _free_steps(session_id, _active_plan(session_id, owner))[0]
    return (f'Plan: open steps are left (next: step {no} "{step[:60]}"). Work on it and tick it with update_steps: then '
            "the next step continues by itself. A turn that only answers leaves the plan waiting; to go on after it: "
            "schedule_wakeup when=turn_end repeat=1.")


_LAST_STATUS: Dict[str, str] = {}
# a helper's rounds and time alone don't add a new status message
_COUNTING = re.compile(r"running, \d+ rounds, \w+")


def step_messages(*, session_id: Optional[str], round_num: int, run_id: Optional[str],
                  parent_run_id: Optional[str], review_source: Any, is_teacher: bool) -> List[dict]:
    """Messages joining model round at step boundary (steers, background, helper results)."""
    from src.agent import subagents
    helper = subagents.current_helper()
    if helper is not None:
        return subagents.take_steer_messages(helper["id"])
    if not session_id or review_source is not None or parent_run_id is not None or is_teacher:
        return []
    out = []
    try:
        text = status_block(session_id)
    except Exception:
        logger.debug("status block not built", exc_info=True)
        text = ""
    key = f"{run_id or ''}:{session_id}"
    seen = _COUNTING.sub("running", text)
    if text and _LAST_STATUS.get(key) != seen:
        _LAST_STATUS[key] = seen
        try:
            from src.lookout import watch as lookout_watch
            lookout_watch.take_hint(session_id)
        except Exception:
            pass
        if len(_LAST_STATUS) > 500:
            _LAST_STATUS.clear()
        out.append({"role": "system", "content": text, "metadata": {"autonomy_status": True}})
    taken = list(subagents.take_results_for_turn(session_id))
    _note_step_context(session_id, run_id, round_num, taken)
    return out + taken


_STEP_CONTEXT: Dict[str, dict] = {}


def _note_step_context(session_id: str, run_id: Optional[str], round_num: int, msgs: List[dict]) -> None:
    held = _STEP_CONTEXT.get(session_id)
    if held is None or held["run"] != (run_id or ""):
        held = _STEP_CONTEXT[session_id] = {"run": run_id or "", "items": []}
    for m in msgs:
        if not isinstance(m, dict) or not isinstance(m.get("content"), str) or not m.get("content"):
            continue
        if (m.get("metadata") or {}).get("autonomy_status"):
            continue
        held["items"].append(
            {"round": int(round_num or 1), "role": m.get("role") or "user", "content": m["content"],
             **({"metadata": dict(m["metadata"])} if isinstance(m.get("metadata"), dict) else {})})


def take_step_context(session_id: Optional[str]) -> List[dict]:
    """Pop what the chat's turn took (save of its answer row)."""
    held = _STEP_CONTEXT.pop(str(session_id), None) if session_id else None
    return list(held["items"]) if held else []


# ── views for the API ─────────────────────────────────────────────────────

def snapshot(session_id: str, owner: Any) -> Dict[str, Any]:
    """Everything chat's banner, cards, chips and plan rail show."""
    from src.agent import runs as agent_runs, subagents, wakeups
    st = state(session_id, owner)
    helpers = subagents.list_for_chat(session_id, live_only=False, limit=50)
    pending = wakeups.list_for_chat(session_id, pending_only=True)
    paused_rows = wakeups.list_paused(session_id)
    run_active = agent_runs.is_active(session_id)
    plan_open = _plan_open(session_id, owner)
    if st["paused"] and not st["pause"] and (paused_rows or _last_pause(session_id) == "restart_paused"):
        st["pause"] = {"kind": "restart", "reason": ""}  # paused before the kind was kept
    pause = pause_view(st)
    restart_paused = bool(st["paused"]) and (st["pause"] or {}).get("kind") == "restart"
    plan = _plan_key(session_id, owner)
    bg = _shell_jobs(session_id, owner)
    queued = _queued_here(session_id, owner)
    queue = _queue_summary(owner)
    goal = _goal_here(session_id)
    queue = {**queue, "records": _queue_records(queue)}
    turn, statuses = _status_records(session_id, owner, helpers=helpers, wakeups=pending, paused=paused_rows,
                                     bg_jobs=bg, queued=queued, queue_paused=bool(queue.get("paused")
                                                                                  or queue.get("hold_clock")),
                                     goal=goal)
    return {
        "plan_id": plan[0], "plan_version": plan[1], "plan_status": plan[2],
        "bg_jobs": bg,
        "session_id": session_id, "warning": st["warning"],
        "plan_auto": st["plan_auto"], "plan_open": plan_open, "paused": st["paused"],
        "plan_waiting": bool(plan_open and st["plan_auto"] and not run_active and not pending
                             and not st["paused"] and _plan_started(session_id, owner)),
        "restart_paused": restart_paused, "paused_wakeups": paused_rows,
        "run_active": run_active,
        "helpers": helpers, "wakeups": pending,
        "pause": pause, "last_review": _last_review(session_id) if pending or goal else None,
        "runs_in_row": st["runs_in_row"], "run_check": max(1, setting_int("autonomous_run_check")),
        "queued": queued,
        "queue": queue,
        "goal": goal, "chat_type": _chat_type(session_id, owner),
        "turn": turn, "statuses": statuses,
    }


def _status_records(session_id: str, owner: Any, **parts: Any) -> tuple:
    try:
        from core import hooks
        turn = (hooks.run("status.chat_turn", session_id, owner) or [None])[0]
        records = (hooks.run("status.for_chat", session_id, owner, parts={"turn": turn, **parts}) or [[]])[0]
        return turn, records
    except Exception:
        logger.debug("status records not built for %s", session_id, exc_info=True)
        return None, []


def _queue_records(queue: dict) -> list:
    """Status records of the owner's whole queue (every chat), for the Background tab rows."""
    try:
        from core import hooks
        items = queue.get("items") or []
        if not items:
            return []
        paused = bool(queue.get("paused") or queue.get("hold_clock"))
        return (hooks.run("status.queue_records", items, paused=paused) or [[]])[0]
    except Exception:
        logger.debug("queue records not built", exc_info=True)
        return []


def _chat_type(session_id: str, owner: Any) -> dict:
    from src.plans import chat_type
    return chat_type.view(session_id, owner)


def _goal_here(session_id: str) -> Optional[dict]:
    try:
        from src.agent import goals
        return goals.active(session_id)
    except Exception:
        return None


def _queued_here(session_id: str, owner: Any) -> List[dict]:
    try:
        from src.agent import chat_queue
        return chat_queue.for_chat(owner, session_id)
    except Exception:
        return []


def _queue_summary(owner: Any) -> dict:
    try:
        from src.agent import chat_queue
        return chat_queue.live_summary(owner)
    except Exception:
        return {"items": [], "paused": False, "hold_clock": ""}


def _plan_key(session_id: str, owner: Any) -> tuple:
    """(id, version, status) of chat's rail plan; ("", 0, "") if none."""
    try:
        from src.plans import store as plans_store
        plan = plans_store.current(owner, session_id)
    except Exception:
        return "", 0, ""
    return (plan["id"], int(plan.get("version") or 0), plan["status"]) if plan else ("", 0, "")


def _shell_jobs(session_id: str, owner: Any) -> List[dict]:
    """chat's shell background jobs (running + recently ended)."""
    try:
        from src.sandbox import bg_jobs
        return bg_jobs.list_for_chat(session_id, owner)
    except Exception:
        logger.debug("bg jobs not listed for %s", session_id, exc_info=True)
        return []


def stop_job(session_id: str, owner: Any, job_id: str) -> Dict[str, Any]:
    """User stops one shell background job of this chat (Background tab).

    Same exact-identity kill as manage_bg_jobs; job must belong to chat and owner."""
    from src.sandbox import bg_jobs
    from src.tools.runtime.process_resources import job_from_record
    from src.tools.runtime.resources import ResourceIdentityError
    missing = {"error": "No such background job in this chat", "status": 404}
    rec = bg_jobs.peek(str(job_id or ""))
    if not isinstance(rec, dict) or rec.get("session_id") != session_id:
        return missing
    try:
        resource = job_from_record(rec)
    except ResourceIdentityError:
        return {"error": "This job's process can't be verified, so it isn't signalled.", "status": 409}
    if resource.thread_id != session_id or norm_owner(resource.owner) not in ("", norm_owner(owner)):
        return missing
    if rec.get("status") != "running":
        return {"stopped": False, "job_status": rec.get("status")}
    try:
        killed = bg_jobs.kill(job_id, expected=resource)
    except (ResourceIdentityError, OSError, ValueError) as error:
        return {"error": f"Not stopped: {error}", "status": 409}
    if not killed or not killed.get("killed"):
        return {"error": "Could not verify that the job stopped.", "status": 500}
    log(session_id, owner, "job_stopped", ref=job_id, by="user",
        detail=" ".join(str(killed.get("command") or "").split())[:200])
    return {"stopped": True, "job_status": killed.get("status")}


def _last_pause(session_id: str) -> str:
    """Latest of 'stopped' / 'restart_paused' / 'resumed' in log."""
    return _last_event(session_id, ("stopped", "restart_paused", "resumed"))


def _last_review(session_id: str) -> Optional[Dict[str, Any]]:
    """The newest progress review that let the chat go on: ``{text, at}``."""
    from core.database import ChatAutonomyLog as Log
    with contextlib.closing(_db()) as db:
        row = (db.query(Log.detail, Log.at).filter(Log.session_id == session_id, Log.event == "runs_reviewed")
               .order_by(Log.id.desc()).first())
    return {"text": row[0] or "", "at": row[1].isoformat() + "Z" if row[1] else None} if row else None


def _last_event(session_id: str, names: tuple) -> str:
    from core.database import ChatAutonomyLog
    db = _db()
    try:
        row = (db.query(ChatAutonomyLog.event)
               .filter(ChatAutonomyLog.session_id == session_id,
                       ChatAutonomyLog.event.in_(names))
               .order_by(ChatAutonomyLog.id.desc()).first())
        return str(row[0]) if row else ""
    finally:
        db.close()


def running(owner: Any) -> Dict[str, Any]:
    """Global Running panel: needs you / running / waiting across chats."""
    from core.database import ChatHelper, ChatWakeup
    from src.agent import subagents, wakeups
    db = _db()
    try:
        sids = {r[0] for r in db.query(ChatHelper.session_id).filter(
            owner_clause(ChatHelper.owner, owner), ChatHelper.status.in_(subagents.LIVE)).all()}
        sids |= {r[0] for r in db.query(ChatWakeup.session_id).filter(
            owner_clause(ChatWakeup.owner, owner), ChatWakeup.status.in_(("pending", "due", "paused"))).all()}
    finally:
        db.close()
    needs, live, waiting = [], [], []
    for sid in sorted(sids):
        if held(chat_usable(sid)):
            continue
        title = chat_title(sid)
        for h in subagents.list_for_chat(sid, live_only=True, limit=20):
            item = {"session_id": sid, "chat": title, **h}
            (needs if h["status"] == "waiting" or h.get("asked") or (h.get("pause") or {}).get("ask_user") else live).append(item)
        for w in wakeups.list_for_chat(sid, pending_only=True) + wakeups.list_paused(sid):
            waiting.append({"session_id": sid, "chat": title, **w})
    for p in paused_for_user(owner):
        if not p["label"] and not held(chat_usable(p["session_id"])):
            needs.append({"session_id": p["session_id"], "chat": chat_title(p["session_id"]), "id": "",
                          "status": "paused", "name": "Waiting for you" if p["kind"] == "goal_wait" else "Paused",
                          "current": p["reason"], "pause": {"reason": p["reason"]}})
    return {"needs_you": needs, "running": live, "waiting": waiting,
            "total": len(needs) + len(live) + len(waiting)}


# ── restart: background work waits for the user ───────────────────────────

def pause_after_restart() -> List[str]:
    """After restart, pause interrupted chats until Continue: one Needs you row per chat, one notification per
    owner. Returns the chats it paused."""
    from core.database import ChatHelper, ChatWakeup
    from src.agent import wakeups
    now = _utcnow()
    db = _db()
    try:
        paused_w: Dict[str, Any] = {}
        for r in db.query(ChatWakeup).filter(ChatWakeup.status == "paused").all():
            paused_w.setdefault(r.session_id, r.owner)
        interrupted: Dict[str, int] = {}
        owners: Dict[str, Any] = {}
        for r in db.query(ChatHelper).filter(ChatHelper.status == "interrupted", ChatHelper.delivered.is_(False),
                                             ChatHelper.stopped == "interrupted by a restart").all():
            if r.finished_at and (now - r.finished_at).total_seconds() < 600:
                interrupted[r.session_id] = interrupted.get(r.session_id, 0) + 1
                owners.setdefault(r.session_id, r.owner)
        from src.agent import goals
        from src.projects import guided
        for sid, gowner in goals.active_chats():
            if not (goals.waiting(sid) or guided.sleeps(sid)):  # nothing was at work: it waits for the user anyway
                paused_w.setdefault(sid, gowner)
        for sid in set(paused_w) | set(interrupted):
            for r in db.query(ChatWakeup).filter(ChatWakeup.session_id == sid,
                                                 ChatWakeup.status.in_(("pending", "due"))).all():
                r.status, r.reason = "paused", "paused after a restart"
                paused_w.setdefault(sid, r.owner)
        db.commit()
    finally:
        db.close()
    done: List[str] = []
    told: Dict[Any, List[str]] = {}
    for sid in sorted(set(paused_w) | set(interrupted)):
        owner = paused_w.get(sid) or owners.get(sid)
        if chat_usable(sid):
            continue
        was = state(sid, owner)
        if was["paused"] and was["pause"]:
            continue  # it waits already, and says why
        done.append(sid)
        told.setdefault(_owner(owner), []).append(sid)
        log(sid, owner, "restart_paused", by="server", detail="Outis restarted")
        bits = []
        n = len(wakeups.list_paused(sid))
        if goals.active(sid):
            bits.append("the goal")
            n -= sum(1 for w in wakeups.list_paused(sid) if w.get("origin") == goals.ORIGIN)
        if n:
            bits.append(f"{n} waiting continuation{'s' if n != 1 else ''}")
        if interrupted.get(sid):
            bits.append(f"{interrupted[sid]} helper{'s' if interrupted[sid] != 1 else ''}")
        what = " and ".join(([", ".join(bits[:-1])] if bits[1:] else []) + bits[-1:])
        _set_row(sid, owner, paused=True, pause_info=json.dumps(
            {"kind": "restart", "reason": f"On hold: {what}. Work goes on where it was." if what else "",
             "ask_user": True, "at": now.isoformat() + "Z"}))
        chat_notice(sid, "Outis restarted, so this chat's own work is on hold" + (f": {what}" if what else "")
                    + f". {CONTINUE_WHERE}, or write.", kind="restart_paused")
    for owner, chats in told.items():
        names = [chat_title(s) for s in chats]
        notify(chats[0], owner, f"Paused after a restart: {names[0]}" if len(names) == 1
               else f"Paused after a restart: {len(names)} chats",
               "Press Continue there to go on." if len(names) == 1 else ", ".join(names[:5])
               + (f" and {len(names) - 5} more" if len(names) > 5 else "") + ". Continue is in Needs you.",
               source="waiting_for_you", kind="paused")
    return done


def last_sealed(session_id: str) -> tuple:
    """(request, authority) for button continuation: last turn (in memory, then saved), else newest wakeup row."""
    request, authority = _LAST_TURN.get(session_id, (None, None))
    if request is not None or authority is not None:
        return request, authority
    db = _db()
    try:
        row = _row(db, session_id, create=False)
        saved = loads_or(row.last_turn, {}) if row is not None and row.last_turn else {}
    finally:
        db.close()
    if saved:
        return loads_or(saved.get("request"), {}), saved.get("authority")
    from src.agent import wakeups
    return wakeups.last_sealed(session_id)


def resume_after_restart(session_id: str, owner: Any, *, by: str = "user") -> Dict[str, Any]:
    """Continue: paused wakeups fire, else helper results / plan continue. The user's starts every count again, the
    server's (``by``) keeps them."""
    from src.agent import subagents, wakeups
    why = chat_usable(session_id)
    if why:
        return {"error": f"Nothing can run here: {why}.", "status": 409}
    db = _db()
    try:
        row = _row(db, session_id, owner)
        if row is not None:
            row.paused = False
            row.pause_info = None
            if by == "user":
                row.idle_in_row = row.failed_in_row = row.runs_in_row = 0
            db.commit()
    finally:
        db.close()
    if by == "user":
        _set_silent(session_id, owner, 0)
    log(session_id, owner, "resumed", by=by)
    helpers = subagents.resume_paused(session_id, owner, by=by) + subagents.resume_interrupted(session_id, owner)
    from src.agent import goals as _goals
    _goals.end_wait(session_id, "Continue")
    n = wakeups.unpause(session_id, user_turn=False)
    added = None
    if not n:
        if subagents.undelivered(session_id):
            request, authority = last_sealed(session_id)
            added = wakeups.add_server(session_id, owner, kind="helper_result", origin="helper",
                                       note=subagents.WAKE_NOTE, request=request,
                                       authority=authority)
            if added:
                wakeups.fire_turn_end(session_id)
        else:
            added = _next_work(session_id, owner)
    wakeups.kick()
    return {"ok": True, "resumed": n + int(bool(added)) + helpers}


def continue_plan(session_id: str, owner: Any) -> Dict[str, Any]:
    """Plan rail Continue: loop of open steps."""
    from src.agent import wakeups
    why = chat_usable(session_id)
    if why:
        return {"error": f"Nothing can run here: {why}.", "status": 409}
    if not _plan_open(session_id, owner):
        return {"error": "This chat has no approved plan with open steps.", "status": 409}
    resume(session_id, owner)
    request, authority = last_sealed(session_id)
    wid = arm_plan_loop(session_id, owner, request=request, authority=authority)
    return {"ok": True, "wakeup": wid}


def retry_helper(session_id: str, owner: Any, helper_id: str) -> Dict[str, Any]:
    """Helper card Retry: continuation restarting helper with same brief."""
    from src.agent import subagents, wakeups
    h = subagents.get(helper_id, steps=False)
    if h is None or str(h.get("session_id")) != str(session_id):
        return {"error": "helper not found", "status": 404}
    if h["status"] not in ("failed", "interrupted", "stopped"):
        return {"error": "Only a failed, stopped or interrupted helper can be retried.", "status": 409}
    why = chat_usable(session_id)
    if why:
        return {"error": f"Nothing can run here: {why}.", "status": 409}
    resume(session_id, owner)
    request, authority = last_sealed(session_id)
    wid = wakeups.add_server(session_id, owner, kind="turn_end", origin="retry",
                             note=(f'The user pressed Start again on helper #{h["number"]} ("{h["name"][:80]}"). '
                                   f'Start it again: delegate_task action=retry helper=#{h["number"]}.'),
                             request=request, authority=authority, arg=helper_id, once=True)
    wakeups.fire_turn_end(session_id)
    log(session_id, owner, "helper_retry", ref=helper_id, by="user", detail=f"#{h['number']}")
    return {"ok": True, "wakeup": wid}


def stop_all(owner: Any, *, by: str = "user") -> Dict[str, int]:
    out = {"chats": 0, "helpers": 0, "wakeups": 0}
    data = running(owner)
    sids = {i["session_id"] for k in ("needs_you", "running", "waiting") for i in data[k]}
    for sid in sids:
        res = stop_chat(sid, owner, by=by)
        out["chats"] += 1
        for k in ("helpers", "wakeups"):
            out[k] += int(res.get(k, 0))
    return out


def forget_session(session_id: str) -> None:
    """Deleted chat (purge): stop helpers, cancel wakeups. Archive / Trash park instead (src/data/lifecycle.py)."""
    from src.agent import subagents, wakeups
    from core import private_chats
    why = "the chat was removed"
    for step in (lambda: subagents.stop_all(session_id, None, by="server", reason=why),
                 lambda: subagents.forget_private(session_id),
                 lambda: wakeups.cancel_where(session_id, reason=why),
                 lambda: private_chats.forget(session_id)):
        try:
            step()
        except Exception:
            logger.warning("background work of %s not cleared", session_id, exc_info=True)


def prune_log(days: Optional[int] = None) -> int:
    from core.database import ChatAutonomyLog
    from src.constants import AUTONOMY_LOG_KEEP_DAYS
    cut = _utcnow() - timedelta(days=days or AUTONOMY_LOG_KEEP_DAYS)
    db = _db()
    try:
        n = db.query(ChatAutonomyLog).filter(ChatAutonomyLog.at < cut).delete(synchronize_session=False)
        db.commit()
        return int(n or 0)
    finally:
        db.close()


def plain_ids(values: Iterable[Any]) -> List[str]:
    return [str(v) for v in values if str(v or "").strip()]
