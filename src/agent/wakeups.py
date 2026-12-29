"""Wakeups and loops. Fires only when chat idle and under daily
budget; authority = sealed ∩ current.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import json
import logging
import os
import re
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import or_
from core.jsonutil import loads_or
from core import private_chats
from src.constants import GUIDED_RUN_ORIGIN
from src.settings.read import setting_int

logger = logging.getLogger(__name__)

TICKET_HEADER = "X-Outis-Continuation"
KINDS = ("turn_end", "time", "helpers", "helper", "job", "file", "approval", "event", "helper_result",
         "approval_timeout")
_LIVE = ("pending", "due", "firing")
_QUEUED = ("pending", "due")
_CANCELLABLE = _LIVE + ("paused",)
_USER_GEN: Dict[str, int] = {}
_TURN_ERRORED: Dict[str, bool] = {}
_TURN_STOPPED: Dict[str, bool] = {}
_BG_RUNS: Dict[str, str] = {}

_APP = None
_KICK: Optional[asyncio.Event] = None
_RUNNER: Optional[asyncio.Task] = None
_LOOP: Optional[asyncio.AbstractEventLoop] = None
_FIRING: set = set()
_TASKS: set = set()
_TICKETS: Dict[str, dict] = {}
_TICKET_LOCK = threading.Lock()
_ADD_LOCK = threading.Lock()

FRAME = ("[Wakeup] You asked to continue {trigger} (set {at}). Your note: {note}\n{status}")
SERVER_FRAME = "[Wakeup] {note}\n{status}"  # the user or the server started the turn, not the agent's own wakeup
HELPER_FRAME = "[Wakeup] {trigger}\n{status}"
LOOP_STATUS = ("Continuation {k} of {n} (pre-armed loop): the next one is armed already, don't re-arm. "
               "Done early: schedule_wakeup action=cancel (kills the remaining continuations), then report.")
LOOP_LAST_STATUS = ("Last pre-armed continuation ({k} of {n}): if work remains, re-arm (schedule_wakeup "
                    "when=turn_end repeat=N, N = turns you still need) before you finish; otherwise wrap up "
                    "with a short report for the user.")
SINGLE_STATUS = ("Single continuation: if more work remains, re-arm with schedule_wakeup when=turn_end repeat=N; "
                 "done: end with a short report for the user.")
GOAL_STATUS = "The server continues the goal after this turn until it is confirmed; don't arm wakeups."
PLAN_STATUS = ("The plan's next open step continues by itself after this turn as long as the work moves on; don't arm "
               "wakeups. Stuck: say what blocks the step, or ask_user.")
PLAN_HELPERS_STATUS = ("Every other open step of the plan is with a helper: each report continues you by itself; don't arm "
                       "wakeups.")
HELPERS_STATUS = ("Helpers still work: each report continues you by itself; don't arm a wakeup for them. Work of your own "
                  "left over: schedule_wakeup when=turn_end repeat=N.")
SLEEP_STATUS = "Do what this asks, then end the turn: the work goes on when the user acts."


def loop_status(k: Any, n: Any) -> str:
    """Status line of the agent's own continuation (hop k of n, or single)."""
    k, n = int(k or 0), int(n or 0)
    if not (k and n):
        return SINGLE_STATUS
    return (LOOP_LAST_STATUS if k >= n else LOOP_STATUS).format(k=k, n=n)


def next_turn_status(session_id: Optional[str], owner: Any = None, *, origin: str = "", k: Any = 0, n: Any = 0) -> str:
    """What follows this continuation turn, from the chat's state: the one rule on arming wakeups it reads."""
    if origin == "agent" and k and n:
        return loop_status(k, n)
    from src.agent import autonomy, goals
    from src.projects import guided
    if guided.sleeps(session_id):
        return SLEEP_STATUS
    if goals.active(session_id) is not None:
        return GOAL_STATUS
    plan = autonomy.plan_flow(session_id, owner)
    if plan:
        return PLAN_STATUS if plan == autonomy.GOES_ON else PLAN_HELPERS_STATUS
    from src.agent import subagents
    return HELPERS_STATUS if subagents.any_working(session_id) else loop_status(0, 0)


def loop_cap(repeat: Any) -> int:
    """``repeat`` clamped to 1..``WAKEUP_REPEAT_MAX``."""
    from src.constants import WAKEUP_REPEAT_MAX
    try:
        n = int(repeat)
    except (TypeError, ValueError):
        n = 1
    return max(1, min(n, WAKEUP_REPEAT_MAX))


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _owner(value: Any) -> str:
    from core.owner_identity import row_owner
    return row_owner(value)


def _db():
    from core.database import SessionLocal
    return SessionLocal()


# ── parsing `when` ────────────────────────────────────────────────────────

_TURN_END = {"", "turn_end", "turn end", "now", "after this", "after this turn", "when done", "next",
             "asap", "immediately", "end of turn", "after turn", "when this turn ends", "continue"}
_HELPERS = {"helpers", "all helpers", "when helpers finish", "helpers finish", "when all helpers finish",
            "when helpers are done", "helpers done", "after helpers"}
_APPROVAL = {"approval", "when approved", "approval answered", "when the approval is answered",
             "after approval", "when answered"}
WHEN_HELP = ('Use turn_end, helpers, helper:#1, job:<id>, file:<path>, approval, event:<name>, '
             'automation:<name>, minutes ("30"), or a time like "in 20m" / "14:20" / "tomorrow 9am".')


class WhenError(ValueError):
    pass


def parse_when(value: Any, *, now: Optional[datetime] = None, tz: Optional[str] = None) -> Tuple[str, Optional[str], Optional[datetime]]:
    """(kind, arg, due_at UTC) for a ``when`` value. Raises WhenError."""
    raw = " ".join(str(value if value is not None else "").split())
    low = raw.lower().rstrip(".")
    if low in _TURN_END:
        return "turn_end", None, None
    if low in _HELPERS:
        return "helpers", None, None
    if low in _APPROVAL:
        return "approval", None, None
    m = re.fullmatch(r"(?:when\s+)?(?:helper\s*:?\s*)?#\s*(\d+)(?:\s+(?:finishes|is done|ends|done))?"
                     r"|helper\s*:?\s*#?\s*(\d+)", low)
    if m:
        return "helper", str(int(m.group(1) or m.group(2))), None
    m = re.fullmatch(r"(?:job\s*:\s*|when\s+job\s+)([A-Za-z0-9_-]{4,64})(?:\s+(?:finishes|is done|ends))?", raw, re.I)
    if m:
        return "job", m.group(1), None
    m = re.fullmatch(r"file\s*:\s*(.+)", raw, re.I) or re.fullmatch(
        r"when\s+(\S+\.\S+|\S*/\S+)\s+(?:changes|appears|exists|is written|is created|updates)", raw, re.I)
    if m:
        return "file", m.group(1).strip().strip("'\"`"), None
    m = re.fullmatch(r"(event|automation)\s*:\s*(.+)", raw, re.I)
    if m:
        kind = m.group(1).lower()
        arg = m.group(2).strip()
        return "event", (f"automation:{arg}" if kind == "automation" else arg), None
    if not tz:
        from src.settings.user_time import user_zone_name
        tz = user_zone_name()
    due = _parse_time(raw, now=now, tz=tz)
    if due is None:
        raise WhenError(f"Can't read when={raw!r}. {WHEN_HELP}")
    return "time", None, due


def _parse_time(raw: str, *, now: Optional[datetime], tz: Optional[str]) -> Optional[datetime]:
    """The one time grammar (src/settings/when.py) plus wakeup extras: a bare number = minutes; a bare clock
    already past today = tomorrow."""
    from src.settings.when import WhenError, read_moment, to_utc_naive
    now = now or _utcnow()
    low = raw.strip().lower()
    if re.fullmatch(r"\d+(?:\.\d+)?", low):
        return now + timedelta(minutes=float(low))
    now_aware = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now
    try:
        due, _ = read_moment(raw, zone=_zone_for(tz), now=now_aware)
    except WhenError:
        return None
    due = to_utc_naive(due)
    naive_now = to_utc_naive(now_aware)
    if due <= naive_now and re.fullmatch(r"(?:at\s+)?\d{1,2}(?:[:.]\d{2})?\s*(?:[ap]\.?\s*m\.?)?", low):
        due += timedelta(days=1)
    return due


def _zone_for(tz: Optional[str]):
    """Named zone, else the user's (request, stored, else server)."""
    if tz:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(tz)
        except Exception:
            pass
    from src.settings.user_time import user_timezone
    return user_timezone()


def describe(kind: str, arg: Optional[str], due_at: Optional[datetime]) -> str:
    """Trigger in words ("after this turn", "when helper #1 finishes")."""
    if kind == "turn_end":
        return "after this turn"
    if kind == "helpers":
        return "when the helpers finish"
    if kind == "helper":
        return f"when helper #{arg} finishes"
    if kind == "helper_result":
        return "when a helper finished"
    if kind == "job":
        return f"when job {arg} finishes"
    if kind == "file":
        return f"when {arg} changes"
    if kind == "approval":
        return "when an approval is answered"
    if kind == "approval_timeout":
        return "when an approval card timed out"
    if kind == "event":
        a = str(arg or "")
        return f"when automation {a.split(':', 1)[1]} runs" if a.startswith("automation:") else f"on event {a}"
    if kind == "time" and due_at is not None:
        return "at " + _local_clock(due_at)
    return kind


def _local_clock(due_at: datetime) -> str:
    from core.timefmt import label_date_short, label_time, to_user, user_today
    local = to_user(due_at)
    if local.date() == user_today():
        return label_time(local)
    return f"{local:%a} {label_date_short(local)} {label_time(local)}"


# ── rows ──────────────────────────────────────────────────────────────────

def _loop_left(row) -> int:
    """Continuations left in row's loop (incl. this one while waiting)."""
    k, n = int(row.loop_k or 0), int(row.loop_n or 0)
    if not (k and n):
        return 0
    return max(0, n - k + (0 if row.status == "firing" else 1))


def _view(row) -> Dict[str, Any]:
    k, n = int(getattr(row, "loop_k", None) or 0), int(getattr(row, "loop_n", None) or 0)
    left = _loop_left(row) if k and n else 0
    return {"id": row.id, "kind": row.kind, "arg": row.arg, "note": row.note or "", "origin": row.origin,
            "loop_k": k or None, "loop_n": n or None, "loop_left": left if n else None,
            "loop_text": (f"{left} of {n} left" if left else f"last of {n}") if n else "",
            "status": row.status, "due_at": (row.due_at.isoformat() + "Z") if row.due_at else None,
            "when_text": describe(row.kind, row.arg, row.due_at),
            "created_at": row.created_at.isoformat() + "Z" if row.created_at else None,
            "fired_at": row.fired_at.isoformat() + "Z" if row.fired_at else None, "reason": row.reason or ""}


def list_for_chat(session_id: str, *, pending_only: bool = True, limit: int = 20) -> List[Dict[str, Any]]:
    from core.database import ChatWakeup
    db = _db()
    try:
        q = db.query(ChatWakeup).filter(ChatWakeup.session_id == session_id)
        if pending_only:
            q = q.filter(ChatWakeup.status.in_(_LIVE), ChatWakeup.kind != "helper_result")
        rows = q.order_by(ChatWakeup.created_at.desc()).limit(limit).all()
        return [_view(r) for r in reversed(rows)]
    finally:
        db.close()


def _move(expect: tuple, values: dict, *where) -> int:
    """Rows still in one of the ``expect`` statuses get ``values``, in one statement: what the user cancelled
    meanwhile stays cancelled."""
    from core.database import ChatWakeup
    with contextlib.closing(_db()) as db:
        n = db.query(ChatWakeup).filter(ChatWakeup.status.in_(expect), *where).update(
            values, synchronize_session=False)
        db.commit()
    return int(n or 0)


def waits_for_helper(session_id: str, number: int) -> bool:
    """A wakeup not fired yet was set for this helper's end (one that fires now has read the chat already)."""
    from core.database import ChatWakeup
    db = _db()
    try:
        rows = db.query(ChatWakeup.kind, ChatWakeup.arg).filter(
            ChatWakeup.session_id == session_id, ChatWakeup.status.in_(_QUEUED),
            ChatWakeup.kind.in_(("helpers", "helper"))).all()
        return any(kind == "helpers" or str(arg) == str(number) for kind, arg in rows)
    finally:
        db.close()


def get(wakeup_id: str) -> Optional[Dict[str, Any]]:
    from core.database import ChatWakeup
    db = _db()
    try:
        row = db.query(ChatWakeup).filter(ChatWakeup.id == wakeup_id).first()
        return _view(row) if row else None
    finally:
        db.close()


def _authority_json(authority: Any) -> Optional[str]:
    if isinstance(authority, str):
        return authority or None
    if authority is None:
        try:
            from src.tools.runtime.authority import active_request_authority
            authority = active_request_authority()
        except Exception:
            authority = None
    if authority is None:
        return None
    try:
        return json.dumps(authority.to_dict())
    except Exception:
        return None


def _request_json(request: Optional[dict], session_id: Optional[str] = None) -> Optional[str]:
    if request is None:
        from src.agent.autonomy import TURN_REQUEST
        request = TURN_REQUEST.get()
    private = private_chats.has(session_id)
    if not isinstance(request, dict):
        return json.dumps({private_chats.FIELD: "true"}) if private else None
    from src.agent.autonomy import REQUEST_FIELDS
    clean = {k: str(v) for k, v in request.items() if k in REQUEST_FIELDS and v not in (None, "")}
    if private:
        clean[private_chats.FIELD] = "true"
    return json.dumps(clean)


def add(session_id: str, owner: Any, *, when: Any = None, note: str = "", origin: str = "agent",
        authority: Any = None, request: Optional[dict] = None, turn_id: Optional[str] = None,
        repeat: Any = None) -> Dict[str, Any]:
    """Schedule wakeup (tool ``add``). Returns {wakeup, existing, notes} or {error}.
    Budgets / caps enforced here, never trusted to model.
    """
    from core.database import ChatWakeup
    from src.agent import autonomy
    from src.constants import WAKEUP_MAX_DELAY_DAYS, WAKEUP_NOTE_MAX_CHARS
    note = " ".join(str(note or "").split())
    if len(note) > WAKEUP_NOTE_MAX_CHARS:  # Refused, never cut
        return {"error": f"note is {len(note)} characters; the limit is {WAKEUP_NOTE_MAX_CHARS}. Shorten it "
                         "(what to do then, one or two sentences; details belong in the plan or a file)."}
    try:
        kind, arg, due = parse_when(when)
    except WhenError as exc:
        return {"error": str(exc)}
    if kind == "turn_end" and not note:
        note = "Carry on with the task."
    if not note:
        return {"error": "Say what to do then: note=\"...\" (your own words, one or two sentences)."}
    why = autonomy.chat_usable(session_id)
    if why:
        return {"error": f"No wakeups here: {why}."}
    if autonomy.paused(session_id):
        return {"error": "The user stopped background work in this chat; it starts again when they write. "
                         "Finish this turn with a short status instead."}
    notes: List[str] = []
    loop_k = loop_n = None
    if kind == "turn_end":
        try:
            asked = int(repeat) if repeat not in (None, "") else 1
        except (TypeError, ValueError):
            return {"error": "repeat must be a whole number of turns (1, 2, ...)."}
        n = loop_cap(asked)
        if asked > n:
            notes.append(f"repeat lowered to {n}; re-arm on the last turn.")
        loop_k, loop_n = 1, max(1, n)
    now = _utcnow()
    if kind == "time":
        lo = now + timedelta(minutes=max(1, setting_int("wakeup_min_delay_minutes"))) \
            - timedelta(seconds=5)
        if due < lo:
            return {"error": f"Too soon: the shortest delay is {setting_int('wakeup_min_delay_minutes')} "
                             "min. For right after this turn use when=\"turn_end\"."}
        if due > now + timedelta(days=WAKEUP_MAX_DELAY_DAYS):
            return {"error": f"Too far: at most {WAKEUP_MAX_DELAY_DAYS} days ahead. A recurring job is an automation "
                             "(save_automation)."}
    auth_json = _authority_json(authority)
    baseline = None
    if kind == "file":
        resolved, err = _file_target(arg, auth_json)
        if err:
            return {"error": err}
        arg = resolved
        baseline = json.dumps(_stat(resolved))
    if kind == "helper":
        from src.agent import subagents
        if subagents.get_by_number(session_id, int(arg)) is None:
            return {"error": f"No helper #{arg} in this chat. {subagents.roster_text(session_id)}"}
    if kind == "job":
        try:
            from src.sandbox import bg_jobs
            rec = bg_jobs.peek(arg)
        except Exception:
            rec = None
        if not rec or str(rec.get("session_id") or "") != str(session_id):
            return {"error": f"No background job {arg} in this chat (manage_bg_jobs list shows them)."}
    db = _db()
    try:
        live = db.query(ChatWakeup).filter(ChatWakeup.session_id == session_id,
                                           ChatWakeup.status.in_(_QUEUED),
                                           ChatWakeup.kind != "helper_result").all()
        for row in live:
            if row.kind == kind and (row.arg or None) == (arg or None) and (row.note or "") == note:
                if loop_n and (row.loop_k, row.loop_n) != (loop_k, loop_n):
                    row.loop_k, row.loop_n = loop_k, loop_n
                    db.commit()
                return {"wakeup": _view(row), "existing": True, "notes": notes}
        if kind == "turn_end":
            for row in live:
                if row.kind == "turn_end":
                    row.status, row.reason = "cancelled", "replaced by a newer turn_end wakeup"
            live = [r for r in live if r.kind != "turn_end"]
        cap = max(1, setting_int("wakeup_max_pending"))
        if len(live) >= cap:
            names = "; ".join(f"{r.id[:6]} {describe(r.kind, r.arg, r.due_at)}" for r in live)
            db.commit()
            return {"error": f"{len(live)} wakeups already wait in this chat ({names}). Cancel one "
                             "(schedule_wakeup action=cancel id=...) or wait."}
        row = ChatWakeup(id=uuid.uuid4().hex[:12], session_id=session_id, owner=_owner(owner) or None,
                         kind=kind, arg=arg, due_at=due, note=note, origin=origin, status="pending",
                         authority_json=auth_json, request_json=_request_json(request, session_id),
                         baseline=baseline, turn_id=turn_id, loop_k=loop_k, loop_n=loop_n)
        db.add(row)
        db.commit()
        view = _view(row)
    finally:
        db.close()
    autonomy.log(session_id, owner, "wakeup_added", ref=view["id"], by=origin,
                 detail=f"{view['when_text']}{' x' + str(loop_n) if loop_n else ''}: {note[:200]}")
    kick()
    return {"wakeup": view, "existing": False, "notes": notes}


def add_server(session_id: str, owner: Any, *, kind: str, origin: str, note: str,
               arg: Optional[str] = None, request: Optional[dict] = None, authority: Any = None,
               dedupe: bool = True, loop_k: Optional[int] = None, loop_n: Optional[int] = None,
               due: bool = False, baseline: Optional[str] = None, once: bool = False) -> Optional[str]:
    """Server-added wakeup. ``due``: fires at the next pass. ``once``: one for this ``arg``, also while it fires."""
    from core.database import ChatWakeup
    _ADD_LOCK.acquire()
    db = _db()
    try:
        same = db.query(ChatWakeup).filter(
            ChatWakeup.session_id == session_id, ChatWakeup.status.in_(_LIVE if once else _QUEUED),
            ChatWakeup.kind == kind, ChatWakeup.origin == origin)
        if once:
            same = same.filter(ChatWakeup.arg == arg)
        exists = same.first() if dedupe or once else None
        if exists is not None:
            return exists.id
        row = ChatWakeup(id=uuid.uuid4().hex[:12], session_id=session_id, owner=_owner(owner) or None,
                         kind=kind, arg=arg, note=note, origin=origin, status="due" if due else "pending",
                         due_at=_utcnow() if due else None, baseline=baseline,
                         authority_json=_authority_json(authority), request_json=_request_json(request, session_id),
                         loop_k=loop_k, loop_n=loop_n)
        db.add(row)
        db.commit()
        wid = row.id
    finally:
        db.close()
        _ADD_LOCK.release()
    from src.agent import autonomy
    autonomy.log(session_id, owner, "wakeup_added", ref=wid, by="server",
                 detail=f"{origin}{f' {loop_k}/{loop_n}' if loop_n else ''}: {note[:200]}")
    kick()
    return wid


def prune(days: Optional[int] = None) -> int:
    """Drop finished rows past their age; waiting and paused ones stay."""
    from core.database import ChatWakeup
    from src.constants import WAKEUP_KEEP_DAYS
    cut = _utcnow() - timedelta(days=days or WAKEUP_KEEP_DAYS)
    db = _db()
    try:
        n = db.query(ChatWakeup).filter(ChatWakeup.status.in_(("fired", "failed", "cancelled", "missed")),
                                        ChatWakeup.created_at < cut).delete(synchronize_session=False)
        db.commit()
        return int(n or 0)
    finally:
        db.close()


JOB_ORIGIN = "job"


def add_job_result(session_id: str, owner: Any, job_id: str, *, note: str, result: str, authority: Any) -> str:
    """A finished background job continues the chat with its output, once per job: the agent's own ``job:<id>``
    wakeup carries it, else a row of the server's."""
    from core.database import ChatWakeup
    from src.agent import autonomy
    db = _db()
    try:
        rows = db.query(ChatWakeup).filter(ChatWakeup.session_id == session_id, ChatWakeup.kind == "job",
                                           ChatWakeup.arg == str(job_id)).all()
        told = next((r.id for r in rows if r.baseline), None)
        own = [r for r in rows if r.status in ("pending", "paused")]
        if told is None and own:
            told = own[0].id
            for r in own:
                r.baseline = result
                if r.status == "pending":
                    r.status, r.due_at = "due", _utcnow()
            db.commit()
    finally:
        db.close()
    if told is None:
        told = add_server(session_id, owner, kind="job", origin=JOB_ORIGIN, arg=str(job_id), note=note,
                          request=autonomy.last_sealed(session_id)[0], authority=authority, dedupe=False, due=True,
                          baseline=result or "(no output)")
    kick()
    return told


def cancel(session_id: str, owner: Any, wakeup_id: Optional[str] = None, *, by: str = "agent",
           reason: str = "") -> List[str]:
    """Cancel one wakeup (id or unique prefix) or all pending. Returns cancelled ids."""
    from core.database import ChatWakeup
    db = _db()
    try:
        q = db.query(ChatWakeup).filter(ChatWakeup.session_id == session_id, ChatWakeup.status.in_(_CANCELLABLE))
        rows = q.all()
        if wakeup_id and str(wakeup_id).lower() != "all":
            key = str(wakeup_id).strip().lower()
            rows = [r for r in rows if r.id == key or r.id.startswith(key)]
        out = []
        goal_rows = [r.id for r in rows if r.origin == "goal"]
        for r in rows:
            r.status = "cancelled"
            r.reason = reason or f"cancelled by {'you' if by == 'user' else by}"
            out.append(r.id)
            if by == "user":
                _CANCELLED_AT[r.id] = time.monotonic()
        db.commit()
    finally:
        db.close()
    if out:
        from src.agent import autonomy
        for wid in out:
            autonomy.log(session_id, owner, "wakeup_cancelled", ref=wid, by=by, detail=reason)
        if by == "user" and goal_rows:
            from src.agent import goals
            goals.stop(session_id, owner, by="user", reason="you cancelled its next turn")
    return out


def goal_stopped(session_id: str, numbers: List[int]) -> None:
    """The goal's helpers (``numbers``) stopped with it: no turn follows for their results, or for the runs its
    pause held."""
    from core.database import ChatWakeup as W
    from sqlalchemy import and_, or_
    from src.agent import subagents
    done = [and_(W.kind == "helper", W.arg.in_([str(n) for n in numbers])),
            and_(W.status == "paused", W.reason == CHAT_PAUSED_REASON, W.kind.in_(("turn_end", "helper_result")))]
    if numbers and not [h for h in subagents.list_for_chat(session_id, live_only=True) if h["number"] not in numbers]:
        done.append(W.kind.in_(("helper_result", "helpers")))
    _move(_CANCELLABLE, {"status": "cancelled", "reason": "the goal was stopped"}, W.session_id == session_id,
          or_(*done))


def cancel_where(session_id: str, *, kind: Optional[str] = None, origin: Optional[str] = None,
                 reason: str = "") -> int:
    from core.database import ChatWakeup
    where = [ChatWakeup.session_id == session_id]
    if kind:
        where.append(ChatWakeup.kind == kind)
    if origin:
        where.append(ChatWakeup.origin == origin)
    n = _move(_CANCELLABLE, {"status": "cancelled", "reason": reason or "cancelled"}, *where)
    if n:
        from src.agent import autonomy
        autonomy.log(session_id, None, "wakeup_cancelled", by="server", detail=f"{n}: {reason}")
    return n


def on_user_turn(session_id: str) -> None:
    """User wrote: drop wakeups waiting on earlier turn end. Bumps user generation so earlier claim never starts
    (``may_start``).
    """
    _USER_GEN[str(session_id)] = _USER_GEN.get(str(session_id), 0) + 1
    cancel_where(session_id, kind="turn_end", reason="you wrote in the chat")
    cancel_where(session_id, kind="helper_result", reason="you wrote in the chat")


def user_generation(session_id: str) -> int:
    return _USER_GEN.get(str(session_id), 0)


def mark_fired(wakeup_id: str, *, errored: bool = False, stopped: bool = False) -> None:
    """Wakeup's continuation turn ended; ``errored`` retried once; ``stopped``: ended by Stop (logged as
    ``wakeup_stopped``, never retried)."""
    from core.database import ChatWakeup
    if stopped:
        _TURN_STOPPED[str(wakeup_id)] = True
        if len(_TURN_STOPPED) > 500:
            _TURN_STOPPED.clear()
    if errored:
        _TURN_ERRORED[str(wakeup_id)] = True
        if len(_TURN_ERRORED) > 500:
            _TURN_ERRORED.clear()
    _move(("firing",), {"status": "fired"}, ChatWakeup.id == wakeup_id)


def _held_filter(q, held: bool):
    """Rows paused by archive / Trash (``held``) or every other paused row."""
    from core.database import ChatWakeup
    from src.constants import LIFECYCLE_HOLD_REASONS
    reasons = list(LIFECYCLE_HOLD_REASONS)
    if held:
        return q.filter(ChatWakeup.reason.in_(reasons))
    return q.filter((ChatWakeup.reason.is_(None)) | (~ChatWakeup.reason.in_(reasons)))


def list_paused(session_id: str, *, include_held: bool = False) -> List[Dict[str, Any]]:
    """Restart-paused wakeups (Resume fires them). ``include_held``: also archive / Trash-held rows."""
    from core.database import ChatWakeup
    db = _db()
    try:
        q = db.query(ChatWakeup).filter(ChatWakeup.session_id == session_id, ChatWakeup.status == "paused")
        if not include_held:
            q = _held_filter(q, False)
        rows = q.order_by(ChatWakeup.created_at).limit(20).all()
        return [_view(r) for r in rows]
    finally:
        db.close()


def pause_where(session_id: str, *, reason: str) -> int:
    """Archive / Trash: waiting rows hold (``paused`` with ``reason``), not cancelled. Returns held rows."""
    from core.database import ChatWakeup
    n = _move(_QUEUED, {"status": "paused", "reason": reason}, ChatWakeup.session_id == session_id)
    if n:
        from src.agent import autonomy
        autonomy.log(session_id, None, "wakeup_held", by="server", detail=f"{n}: {reason}")
    return n


def unpause_where(session_id: str, *, reason: Any = None) -> int:
    """Restore: rows held for ``reason`` (str or tuple; default every archive / Trash reason) wait again;
    turn-end / helper-result ones due now. Other paused rows (restart, project run) keep waiting for Resume."""
    from core.database import ChatWakeup
    from src.constants import LIFECYCLE_HOLD_REASONS
    reasons = [reason] if isinstance(reason, str) else list(reason or LIFECYCLE_HOLD_REASONS)
    db = _db()
    try:
        rows = db.query(ChatWakeup).filter(ChatWakeup.session_id == session_id, ChatWakeup.status == "paused",
                                           ChatWakeup.reason.in_(reasons)).all()
        now = _utcnow()
        for r in rows:
            if r.kind in ("turn_end", "helper_result"):
                r.status, r.due_at, r.reason = "due", now, "restored"
            else:
                r.status, r.reason = "pending", "restored"
                r.due_at = r.due_at if r.kind == "time" else now
        db.commit()
        n = len(rows)
    finally:
        db.close()
    if n:
        from src.agent import autonomy
        autonomy.log(session_id, None, "wakeup_restored", by="server", detail=str(n))
        kick()
    return n


REVIEW_WAIT_REASON = "waiting for the progress review"
CHAT_PAUSED_REASON = "the chat is paused"


def unpause(session_id: str, *, user_turn: bool) -> int:
    """Paused rows wait again (not archive / Trash-held ones), a row that waited for its progress review fires now.
    Returns re-waiting rows."""
    from core.database import ChatWakeup
    db = _db()
    try:
        late = db.query(ChatWakeup).filter(ChatWakeup.session_id == session_id, ChatWakeup.status == "due",
                                           ChatWakeup.reason == REVIEW_WAIT_REASON).all()
        for r in late:
            r.due_at, r.reason = _utcnow(), None
        rows = _held_filter(db.query(ChatWakeup).filter(ChatWakeup.session_id == session_id,
                                                        ChatWakeup.status == "paused"), False).all()
        n = len(late)
        for r in rows:
            if r.kind in ("turn_end", "helper_result"):
                if user_turn:
                    r.status, r.reason = "cancelled", "you wrote in the chat"
                    continue
                r.status, r.due_at, r.reason = "due", _utcnow(), "resumed by you"
            else:
                r.status, r.reason = "pending", "resumed"
                r.due_at = r.due_at if r.kind == "time" else _utcnow()  # waits from now
            n += 1
        db.commit()
    finally:
        db.close()
    if n:
        kick()
    return n


def last_sealed(session_id: str) -> Tuple[Optional[dict], Optional[str]]:
    """(request fields, authority JSON) of chat's newest wakeup row."""
    from core.database import ChatWakeup
    db = _db()
    try:
        row = (db.query(ChatWakeup).filter(ChatWakeup.session_id == session_id,
                                           ChatWakeup.request_json.isnot(None))
               .order_by(ChatWakeup.created_at.desc()).first())
        if row is None:
            return None, None
        try:
            req = loads_or(row.request_json, {})
        except ValueError:
            req = {}
        return (req if isinstance(req, dict) else {}), row.authority_json
    finally:
        db.close()


def restore(session_id: str, owner: Any, wakeup_id: str) -> Optional[Dict[str, Any]]:
    """Undo user's cancel within ``WAKEUP_UNDO_SECONDS`` if cap has room."""
    from core.database import ChatWakeup
    from src.constants import WAKEUP_UNDO_SECONDS
    db = _db()
    try:
        row = db.query(ChatWakeup).filter(ChatWakeup.id == wakeup_id, ChatWakeup.session_id == session_id).first()
        if row is None or row.status != "cancelled" or (row.reason or "") != "cancelled by you":
            return None
        cancelled_at = _CANCELLED_AT.get(row.id)
        if cancelled_at is None or time.monotonic() - cancelled_at > WAKEUP_UNDO_SECONDS:
            return None
        live = db.query(ChatWakeup).filter(ChatWakeup.session_id == session_id, ChatWakeup.status.in_(_QUEUED),
                                           ChatWakeup.kind != "helper_result").count()
        if live >= max(1, setting_int("wakeup_max_pending")):
            return None
        row.status, row.reason = "pending", None
        if row.kind == "turn_end":
            try:
                from src.agent import runs as agent_runs
                if not agent_runs.is_active(session_id):
                    row.status, row.due_at = "due", _utcnow()
            except Exception:
                pass
        db.commit()
        view = _view(row)
    finally:
        db.close()
    _CANCELLED_AT.pop(wakeup_id, None)
    from src.agent import autonomy
    autonomy.log(session_id, owner, "wakeup_restored", ref=wakeup_id, by="user")
    kick()
    return view


_CANCELLED_AT: Dict[str, float] = {}


def fire_turn_end(session_id: str, *, turn_id: Optional[str] = None) -> int:
    """Chat turn ended: its turn_end wakeups become due."""
    from core.database import ChatWakeup
    n = _move(("pending",), {"status": "due", "due_at": _utcnow()}, ChatWakeup.session_id == session_id,
              ChatWakeup.kind == "turn_end")
    if n:
        kick()
    return n


def trigger(session_id: str, kind: str, arg: Optional[str] = None) -> int:
    """Chat event (approval answered, helper finished): matching wakeups due."""
    from core.database import ChatWakeup
    n = _move(("pending",), {"status": "due", "due_at": _utcnow()}, ChatWakeup.session_id == session_id,
              ChatWakeup.kind == kind, *([] if arg is None else [ChatWakeup.arg == str(arg)]))
    if n:
        kick()
    return n


def on_bus_event(event_name: str, owner: Any, data: Optional[dict] = None) -> int:
    """event_bus hook: wakeups waiting on this event / automation."""
    from core.database import ChatWakeup
    names = {str(event_name or "")}
    if isinstance(data, dict):
        for key in ("automation_id", "automation_name", "automation"):
            if data.get(key):
                names.add(f"automation:{data[key]}")
    o = _owner(owner)
    db = _db()
    try:
        rows = db.query(ChatWakeup).filter(ChatWakeup.status == "pending", ChatWakeup.kind == "event").all()
        lower = {n.lower() for n in names}
        hit = [r for r in rows if str(r.arg or "").lower() in lower and _owner(r.owner) == o]
        payload = _event_payload(event_name, data)
        for r in hit:
            r.status, r.due_at = "due", _utcnow()
            r.baseline = payload  # trigger data, untrusted
        db.commit()
        n = len(hit)
    finally:
        db.close()
    if n:
        kick()
    return n


TRIGGER_DATA_MAX_CHARS = 2000


def _event_payload(event_name: Any, data: Any) -> str:
    try:
        body = json.dumps(data, ensure_ascii=False, default=str) if isinstance(data, dict) else ""
    except (TypeError, ValueError):
        body = ""
    return json.dumps({"event": str(event_name or ""), "data": body[:TRIGGER_DATA_MAX_CHARS]})


def _label_trusted(label: str) -> bool:
    try:
        from src.trust.source_trust import label_trusted
        return label_trusted(label)
    except Exception:
        return False


def trigger_source_label(kind: str, arg: Optional[str]) -> str:
    """Prompt label for trigger data by real source."""
    if kind == "job":
        return "background job output"
    if kind == "file":
        try:
            from src.trust import upload_trust
            from src.workspace import files as workspace_files
            real = os.path.realpath(str(arg or ""))
            marked = any((entries or {}).get(real, {}).get("outside")
                         for entries in workspace_files._prov_read().values() if isinstance(entries, dict))
            marked = marked or any(upload_trust.state(r) == upload_trust.OUTSIDE
                                   for r in upload_trust._rows_for_path(real))
        except Exception:
            marked = True
        return "file marked from outside" if marked else "wakeup trigger data"
    return "automation trigger data"


def trigger_data(kind: str, arg: Optional[str], baseline: Optional[str]) -> str:
    """Trigger payload as untrusted data; '' for none."""
    try:
        if kind == "event":
            info = loads_or(baseline, {})
            if isinstance(info, dict) and info.get("data"):
                return f"Event {info.get('event') or arg}: {info['data']}"[:TRIGGER_DATA_MAX_CHARS]
            return ""
        if kind == "job":
            if baseline:
                return str(baseline)
            from src.sandbox import bg_jobs
            rec = bg_jobs.peek(str(arg or "")) or {}
            if not rec:
                return ""
            tail = ""
            try:
                tail = str(bg_jobs._read_output(rec) or "")[-1500:]
            except Exception:
                tail = ""
            return (f"Job {arg}: {rec.get('status') or '?'}, exit code {rec.get('exit_code')}."
                    + (f" Output (end):\n{tail}" if tail else ""))[:TRIGGER_DATA_MAX_CHARS]
        if kind == "file" and arg and os.path.isfile(str(arg)):
            with open(str(arg), "rb") as fh:
                head = fh.read(TRIGGER_DATA_MAX_CHARS)
            if b"\x00" in head:
                return f"{arg} changed (binary, {os.path.getsize(str(arg))} bytes)."
            return f"{arg} (start):\n" + head.decode("utf-8", "replace")
    except Exception:
        logger.debug("wakeup trigger data not read", exc_info=True)
    return ""


# ── file triggers ─────────────────────────────────────────────────────────

def _file_target(arg: Optional[str], authority_json: Optional[str]) -> Tuple[Optional[str], str]:
    path = str(arg or "").strip()
    if not path:
        return None, "Name the file: when=\"file:build/log.txt\" (inside the chat's workspace)."
    root = str(loads_or(authority_json, {}).get("workspace") or "")
    if not root:
        return None, "This chat has no workspace folder, so a file trigger has nothing to watch."
    from core.path_confinement import is_under
    full = os.path.realpath(os.path.join(root, path) if not os.path.isabs(path) else path)
    if not is_under(os.path.realpath(root), full):
        return None, f"{path} is outside the chat's workspace ({root})."
    return full, ""


def _stat(path: str) -> Dict[str, Any]:
    try:
        st = os.stat(path)
        return {"exists": True, "size": st.st_size, "mtime": st.st_mtime}
    except OSError:
        return {"exists": False}


# ── tickets (in-process continuation posts) ───────────────────────────────

def issue_ticket(owner: Any, session_id: str, wakeup_id: str) -> str:
    from src.constants import WAKEUP_TICKET_TTL_SECONDS
    token = secrets.token_urlsafe(32)
    with _TICKET_LOCK:
        now = time.monotonic()
        for key in [k for k, v in _TICKETS.items() if v["expires"] < now]:
            _TICKETS.pop(key, None)
        _TICKETS[token] = {"owner": _owner(owner), "session_id": session_id, "wakeup_id": wakeup_id,
                           "expires": now + WAKEUP_TICKET_TTL_SECONDS}
    return token


def peek_ticket(token: Any) -> Optional[dict]:
    """Ticket binding while valid (auth middleware)."""
    key = str(token or "")
    if not key:
        return None
    with _TICKET_LOCK:
        rec = _TICKETS.get(key)
        if rec is None or rec["expires"] < time.monotonic():
            return None
        return dict(rec)


def claim_ticket(token: Any, *, session_id: str, wakeup_id: str, owner: Any) -> bool:
    """Single use: ticket matches chat, wakeup, owner."""
    key = str(token or "")
    with _TICKET_LOCK:
        rec = _TICKETS.pop(key, None)
    return bool(rec and rec["expires"] >= time.monotonic() and rec["session_id"] == str(session_id)
                and rec["wakeup_id"] == str(wakeup_id) and rec["owner"] == _owner(owner))


# ── the continuation the chat route runs ──────────────────────────────────

@dataclass
class Continuation:
    id: str
    kind: str
    trigger: str
    note: str
    origin: str
    tainted: bool = False
    authority_json: Optional[str] = None
    request: Dict[str, Any] = field(default_factory=dict)
    created_at: Optional[datetime] = None
    trigger_data: str = ""
    user_gen: int = 0
    loop_k: Optional[int] = None
    loop_n: Optional[int] = None
    trigger_label: str = ""
    session_id: str = ""
    owner: str = ""
    card: Dict[str, Any] = field(default_factory=dict)

    @property
    def query(self) -> str:
        return self.note or "(continuation)"

    def meta(self) -> Dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "trigger": self.trigger, "note": self.note,
                "origin": self.origin, "request": dict(self.request), "loop_k": self.loop_k,
                "loop_n": self.loop_n}

    def messages(self) -> List[Dict[str, Any]]:
        at = _local_clock(self.created_at) if self.created_at else "earlier"
        if self.origin == "verify":
            text = "[Wakeup] Server continuation: the plan check (frame follows)."
        elif self.origin == "goal":
            from src.agent.goals import FRAME as text
        else:
            status = next_turn_status(self.session_id, self.owner, origin=self.origin, k=self.loop_k, n=self.loop_n)
            if self.kind == "helper_result":
                from src.agent.subagents import wake_text
                text = HELPER_FRAME.format(trigger=wake_text(self.session_id), status=status)
            elif self.origin == "agent":
                text = FRAME.format(trigger=self.trigger, at=at, note=json.dumps(self.note, ensure_ascii=False),
                                    status=status)
            else:
                text = SERVER_FRAME.format(note=self.note, status=status)
        out = [{"role": "system", "content": text, "metadata": {"wakeup": self.id}}]
        if self.trigger_data:
            from src.trust.prompt_security import untrusted_context_message
            out.append(untrusted_context_message(self.trigger_label or "wakeup trigger data", self.trigger_data,
                                                 arm_tool_gate=self.tainted))
        return out

    def tool_ceiling(self, owner: Any) -> Optional[Tuple[frozenset, bool]]:
        """(tool names, MCP off) sealed turn allows, or None if unsealed. Route withholds the rest so request_tools
        never exceeds seal. What only Ask / Plan refused stays listed, as in the turn before (prompt cache); the
        authority refuses it.
        """
        from src.tools.runtime.authority import RequestAuthority, drop_turn_local, mode_refused, runnable_tools
        from src.constants import TURN_LOCAL_TOOLS
        if not self.authority_json:
            return None
        try:
            sealed = RequestAuthority.from_dict(json.loads(self.authority_json))
        except Exception:
            return frozenset(), True
        if sealed.owner != str(owner or "").strip().casefold():
            return frozenset(), True
        sealed = drop_turn_local(sealed)
        if sealed.block_all:
            return frozenset(), True
        return frozenset(runnable_tools(sealed) | mode_refused(sealed) | TURN_LOCAL_TOOLS), bool(sealed.disable_mcp)

    def seal(self, fresh):
        """Turn authority: chat's current ∩ scheduling turn's. File roots intersected; never a root scheduling turn
        lacked.
        """
        from dataclasses import replace
        from src.tools.runtime.authority import RequestAuthority, drop_turn_local, reattach
        from src.tools.runtime.resources import intersect_roots
        if not self.authority_json:
            return fresh
        try:
            sealed = RequestAuthority.from_dict(json.loads(self.authority_json))
        except Exception:
            logger.warning("wakeup %s: sealed authority unreadable; the turn gets no tool grants", self.id)
            return RequestAuthority.empty(owner=fresh.owner, session_id=fresh.session_id, workspace=fresh.workspace)
        sealed = reattach(drop_turn_local(sealed, fresh))
        if (sealed.owner, sealed.session_id, sealed.workspace) == (fresh.owner, fresh.session_id, fresh.workspace):
            return fresh.intersect(sealed)
        if sealed.owner != fresh.owner:
            return RequestAuthority.empty(owner=fresh.owner, session_id=fresh.session_id, workspace=fresh.workspace)
        theirs = {g.tool: g for g in sealed.grants}
        return replace(fresh, grants=tuple(g.intersect(theirs[g.tool]) for g in fresh.grants if g.tool in theirs),
                       denied=fresh.denied | sealed.denied, block_all=fresh.block_all or sealed.block_all,
                       disable_mcp=fresh.disable_mcp or sealed.disable_mcp, inherited=True,
                       resource_roots=intersect_roots(fresh.resource_roots, sealed.resource_roots),
                       review_tools=fresh.review_tools | sealed.review_tools,
                       denial_causes=fresh.denial_causes + tuple(
                           p for p in sealed.denial_causes if p not in fresh.denial_causes))

    def sealed_authority(self):
        """The scheduling turn's authority as stored (RequestAuthority), None when unsealed or unreadable. A plan
        check's follow-ups are sealed with this, not with the check's read-only limits."""
        from src.tools.runtime.authority import RequestAuthority
        if not self.authority_json:
            return None
        try:
            return RequestAuthority.from_dict(json.loads(self.authority_json))
        except Exception:
            return None


def claim_for_request(request: Any, *, session_id: str, owner: Any, wakeup_id: str) -> Optional[Continuation]:
    """Route check for ``resume_kind=wakeup``: valid ticket for this wakeup, which is firing."""
    from core.database import ChatWakeup
    token = request.headers.get(TICKET_HEADER) if request is not None else None
    if not claim_ticket(token, session_id=session_id, wakeup_id=wakeup_id, owner=owner):
        return None
    db = _db()
    try:
        row = db.query(ChatWakeup).filter(ChatWakeup.id == wakeup_id, ChatWakeup.session_id == session_id).first()
        if row is None or row.status != "firing":
            return None
        try:
            req = loads_or(row.request_json, {})
        except ValueError:
            req = {}
        data = trigger_data(row.kind, row.arg, row.baseline)
        label = trigger_source_label(row.kind, row.arg)
        return Continuation(id=row.id, kind=row.kind, trigger=describe(row.kind, row.arg, row.due_at),
                            note=row.note or "", origin=row.origin or "agent", authority_json=row.authority_json,
                            request=req if isinstance(req, dict) else {}, created_at=row.created_at,
                            trigger_data=data, tainted=bool(data) and not _label_trusted(label),
                            trigger_label=label, user_gen=user_generation(session_id),
                            loop_k=row.loop_k, loop_n=row.loop_n, session_id=str(session_id), owner=row.owner or "",
                            card=_card_of(row))
    finally:
        db.close()


def _card_of(row) -> Dict[str, Any]:
    """approval_timeout row's card {approval_id, tool, text, tainted, query}; else {}."""
    if row.kind != "approval_timeout":
        return {}
    try:
        data = loads_or(row.baseline, {})
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {**data, "approval_id": str(row.arg or "")}


def may_start(cont: Optional[Continuation], session_id: str) -> bool:
    """Final pre-start check, user wins. No await before ``agent_runs.start``."""
    from core.database import ChatWakeup
    if cont is None:
        return True
    try:
        from src.agent import runs as agent_runs
        if agent_runs.is_active(session_id):
            return False
    except Exception:
        pass
    if user_generation(session_id) != cont.user_gen:
        return False
    db = _db()
    try:
        row = db.query(ChatWakeup.status).filter(ChatWakeup.id == cont.id).first()
        return bool(row and row[0] == "firing")
    finally:
        db.close()


def note_background_run(session_id: str, run_id: Optional[str]) -> None:
    """Mark chat's just-started run as wakeup turn."""
    if run_id:
        _BG_RUNS[str(session_id)] = str(run_id)
        if len(_BG_RUNS) > 500:
            _BG_RUNS.clear()


def is_background_run(session_id: str) -> bool:
    """Streaming run is wakeup turn (user may replace it; never the reverse)."""
    try:
        from src.agent import runs as agent_runs
        run_id = agent_runs.get_run_id(session_id)
        return bool(run_id) and agent_runs.is_active(session_id) and _BG_RUNS.get(str(session_id)) == run_id
    except Exception:
        return False


def is_ticket_request(request: Any) -> bool:
    try:
        return bool(request.headers.get(TICKET_HEADER))
    except Exception:
        return False


# ── runner ────────────────────────────────────────────────────────────────

def bind_app(app) -> None:
    global _APP
    _APP = app


def app_loop() -> Optional[asyncio.AbstractEventLoop]:
    """The loop background work runs in; None before start."""
    return _LOOP if _LOOP is not None and not _LOOP.is_closed() else None


def kick() -> None:
    if _KICK is not None:
        try:
            loop = _LOOP
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if loop is not None and running is not loop and not loop.is_closed():
                loop.call_soon_threadsafe(_KICK.set)
            else:
                _KICK.set()
        except Exception:
            pass


def start() -> Optional[asyncio.Task]:
    """Start runner (app startup); recover interrupted rows."""
    global _RUNNER, _KICK, _LOOP
    if _RUNNER is not None and not _RUNNER.done():
        return _RUNNER
    _KICK = asyncio.Event()
    _LOOP = asyncio.get_running_loop()
    try:
        recover()
    except Exception:
        logger.warning("wakeup recovery failed", exc_info=True)
    try:
        from src.chat import open_turns
        open_turns.recover()
    except Exception:
        logger.warning("cut turns not shown", exc_info=True)
    try:
        from src.agent import autonomy
        autonomy.pause_after_restart()
    except Exception:
        logger.warning("restart pause failed", exc_info=True)
    _RUNNER = asyncio.get_running_loop().create_task(_loop(), context=contextvars.Context())
    return _RUNNER


async def stop() -> None:
    global _RUNNER
    if _RUNNER is not None:
        _RUNNER.cancel()
        try:
            await _RUNNER
        except (asyncio.CancelledError, Exception):
            pass
    _RUNNER = None
    # a turn cut off by the shutdown keeps its row ``firing``: the next start finds it
    for task in list(_TASKS):
        task.cancel()


def recover(now: Optional[datetime] = None) -> Dict[str, int]:
    """After restart: old time wakeups missed. Killed turn's continuations paused; Resume fires them."""
    from core.database import ChatWakeup
    now = now or _utcnow()
    catchup = max(0, setting_int("automation_catchup_max_minutes"))
    out, missed = {"paused": 0, "failed": 0, "missed": 0}, []
    db = _db()
    try:
        for row in db.query(ChatWakeup).filter(ChatWakeup.status.in_(("firing", *_QUEUED, "paused"))).all():
            if loads_or(row.request_json, {}).get(private_chats.FIELD):
                row.status, row.reason = "cancelled", "its Nobody chat ended with the restart"
        db.flush()
        for row in db.query(ChatWakeup).filter(ChatWakeup.status == "firing").all():
            if int(row.attempts or 0) >= _tries(row.kind, row.baseline):
                row.status, row.reason = "failed", f"interrupted by a restart, try {int(row.attempts)}"
                out["failed"] += 1
            else:
                row.status, row.reason = "paused", "its turn was cut off by a restart"
                out["paused"] += 1
        for row in db.query(ChatWakeup).filter(ChatWakeup.status.in_(_QUEUED),
                                               ChatWakeup.kind.in_(("turn_end", "helper_result"))).all():
            row.status, row.reason = "paused", "paused after a restart"
            out["paused"] += 1
        for row in db.query(ChatWakeup).filter(ChatWakeup.status == "pending", ChatWakeup.kind == "time").all():
            if row.due_at and row.due_at < now - timedelta(minutes=catchup):
                row.status, row.reason = "missed", "Outis was not running at that time"
                missed.append(row)
        out["missed"] = len(missed)
        db.commit()
        for row in missed:
            _tell_missed(row, "did not fire: Outis was not running then")
    finally:
        db.close()
    out["results"] = _tell_results(now)
    return out


def _tell_results(now: datetime) -> int:
    """A helper ended and Outis went down before its wakeup was written: the result waits for Continue as others."""
    from core.database import ChatHelper, ChatWakeup
    from src.agent import autonomy, subagents
    from src.constants import WAKEUP_KEEP_DAYS
    chats: Dict[str, Any] = {}
    with contextlib.closing(_db()) as db:
        # older wakeup rows are pruned, so nothing is known about older ends
        for h in db.query(ChatHelper).filter(ChatHelper.status.in_(subagents.TERMINAL), ChatHelper.delivered.is_(False),
                                             ChatHelper.finished_at >= now - timedelta(days=WAKEUP_KEEP_DAYS)).all():
            if h.status == "interrupted" or h.session_id in chats:
                continue
            told = db.query(ChatWakeup.id).filter(
                ChatWakeup.session_id == h.session_id, ChatWakeup.kind.in_(("helper_result", "helper", "helpers")),
                or_(ChatWakeup.status.in_((*_QUEUED, "paused")), ChatWakeup.created_at >= h.finished_at,
                    ChatWakeup.fired_at >= h.finished_at)).first()
            if told is None:
                authority = (loads_or(h.run_state, None) or {}).get("authority")
                chats[h.session_id] = (h.owner, json.dumps(authority) if authority else None)
    n = 0
    for sid, (owner, authority) in chats.items():
        if autonomy.chat_usable(sid):
            continue
        request, sealed = last_sealed(sid)
        wid = add_server(sid, owner, kind="helper_result", origin="helper", note=subagents.WAKE_NOTE,
                         request=request or {}, authority=sealed or authority)
        n += _move(_QUEUED, {"status": "paused", "reason": "paused after a restart"}, ChatWakeup.id == wid)
    return n


async def _loop() -> None:
    from src.constants import WAKEUP_POLL_SECONDS
    while True:
        try:
            await tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("wakeup tick failed", exc_info=True)
        try:
            await asyncio.wait_for(_KICK.wait(), timeout=WAKEUP_POLL_SECONDS)
        except asyncio.TimeoutError:
            pass
        _KICK.clear()


_CAN_EXPIRE = ("helpers", "helper", "job", "file", "approval", "event")  # what they wait for may never come


def _due_rows(now: datetime) -> List[Any]:
    from core.database import ChatWakeup
    from src.constants import WAKEUP_MAX_DELAY_DAYS
    with contextlib.closing(_db()) as db:
        rows = db.query(ChatWakeup).filter(ChatWakeup.status.in_(_QUEUED)).all()
        db.expunge_all()
    out, missed = [], []
    for r in rows:
        if r.status == "due":
            if r.due_at is None or r.due_at <= now:
                out.append(r)
            continue
        hit = (r.due_at is not None and r.due_at <= now if r.kind == "time" else
               _helpers_done(r) if r.kind in ("helpers", "helper", "helper_result") else
               _job_done(r.arg) if r.kind == "job" else
               _file_changed(r) if r.kind == "file" else False)
        if hit:
            at = r.due_at if r.kind == "time" else now
            if _move(("pending",), {"status": "due", "due_at": at}, ChatWakeup.id == r.id):
                r.due_at = at
                out.append(r)
        elif (r.kind in _CAN_EXPIRE
              and max(r.created_at or now, r.due_at or r.created_at or now) < now - timedelta(days=WAKEUP_MAX_DELAY_DAYS)
              and _move(("pending",), {"status": "missed", "reason": "waited too long"}, ChatWakeup.id == r.id)):
            missed.append(r)
    for r in missed:
        _tell_missed(r, f"waited {WAKEUP_MAX_DELAY_DAYS} days in vain and is off")
    return [{"id": r.id, "session_id": r.session_id, "kind": r.kind, "at": r.due_at or r.created_at or now}
            for r in out]


def _tell_missed(row, what: str) -> None:
    from src.agent import autonomy
    when = describe(row.kind, row.arg, row.due_at)
    autonomy.log(row.session_id, row.owner, "wakeup_missed", ref=row.id, by="server", detail=f"{when}: {what}")
    autonomy.chat_notice(row.session_id, f"The wakeup {when} {what}. Its note: {row.note or '-'}", kind="wakeup_missed")


def _helpers_done(row) -> bool:
    from src.agent import subagents
    if row.kind == "helper":
        h = subagents.get_by_number(row.session_id, int(row.arg or 0))
        return h is None or h["status"] in (*subagents.TERMINAL, "paused")
    if row.kind == "helper_result":
        return subagents.undelivered(row.session_id) and not subagents.reports_wait(row.session_id, row.owner)
    return not subagents.any_working(row.session_id)


def _job_done(job_id: Optional[str]) -> bool:
    try:
        from src.sandbox import bg_jobs
        rec = bg_jobs.peek(str(job_id or ""))
    except Exception:
        return False
    if rec is None:
        return True
    if str(rec.get("status") or "") not in ("done", "failed", "killed", "timeout"):
        return False
    return bool(rec.get("followed_up") or rec.get("followup_state") == "terminal_unfollowable")


def _file_changed(row) -> bool:
    try:
        base = loads_or(row.baseline, {})
    except ValueError:
        base = {}
    now = _stat(str(row.arg or ""))
    if not now.get("exists"):
        return False
    return (not base.get("exists") or now.get("size") != base.get("size") or now.get("mtime") != base.get("mtime"))


async def tick() -> int:
    """One pass: fire due wakeups of idle chats."""
    _spawn_lookout_watch()
    try:
        from src.agent import card_timeout
        await card_timeout.sweep()
    except Exception:
        logger.debug("approval card timeout sweep failed", exc_info=True)
    try:
        from src.agent import autonomy
        await autonomy.host_sweep()
    except Exception:
        logger.debug("model host sweep failed", exc_info=True)
    from src.data import maintenance as data_maintenance
    if data_maintenance.active():
        return 0
    rows = await asyncio.to_thread(_due_rows, _utcnow())
    started = 0
    seen = set()
    from core import app_pause
    for row in sorted(rows, key=lambda r: r["at"]):
        if row["session_id"] in seen or row["session_id"] in _FIRING:
            continue
        if app_pause.blocks(row["session_id"]):
            continue
        seen.add(row["session_id"])
        if row.get("kind") == "time":
            from src.agent import chat_queue
            if await asyncio.to_thread(chat_queue.defer_wakeup, row["session_id"]):
                continue
        if _spawn_fire(row["id"], row["session_id"]):
            started += 1
    return started


_LOOKOUT_TASK: Optional[asyncio.Task] = None


def _spawn_lookout_watch() -> None:
    """Lookout watch of long helpers, backgrounded."""
    global _LOOKOUT_TASK
    if _LOOKOUT_TASK is not None and not _LOOKOUT_TASK.done():
        return
    try:
        from src.lookout import watch as lookout_watch
        _LOOKOUT_TASK = asyncio.get_running_loop().create_task(lookout_watch.tick(),
                                                               context=contextvars.Context())
    except Exception:
        logger.debug("Lookout watch not started", exc_info=True)


def _spawn_fire(wakeup_id: str, session_id: str) -> bool:
    try:
        from src.agent import runs as agent_runs
        if agent_runs.is_active(session_id):
            return False
    except Exception:
        pass
    _FIRING.add(session_id)
    from core.off_loop import spawn
    spawn(_fire(wakeup_id, session_id), keep=_TASKS, context=contextvars.Context())
    return True


async def _fire(wakeup_id: str, session_id: str) -> str:
    try:
        return await fire(wakeup_id)
    finally:
        _FIRING.discard(session_id)
        kick()


def _set(wakeup_id: str, *expect: str, **values) -> bool:
    """False: the row left the ``expect`` statuses meanwhile (cancelled, paused) and stays as it is."""
    from core.database import ChatWakeup
    return bool(_move(expect, values, ChatWakeup.id == wakeup_id))


def _note_wakeup_delay(session_id: str, due_at: Optional[datetime]) -> None:
    """Time ledger wait from due to fired."""
    if due_at is None:
        return
    try:
        from src.models import time_ledger
        waited = (_utcnow() - due_at).total_seconds()
        time_ledger.record_wait("wakeup_delay", time_ledger.wall_ago(waited), waited, chat_id=session_id)
    except Exception:
        logger.debug("wakeup delay not recorded", exc_info=True)


def _end(wakeup_id: str, expect: str, status: str, reason: str) -> str:
    _set(wakeup_id, expect, status=status, reason=reason)
    return _status(wakeup_id)


async def fire(wakeup_id: str) -> str:
    """Run one due wakeup as continuation turn. Returns new status."""
    from core.database import ChatWakeup
    from src.agent import autonomy
    db = _db()
    try:
        row = db.query(ChatWakeup).filter(ChatWakeup.id == wakeup_id).first()
        if row is None or row.status != "due":
            return getattr(row, "status", "gone")
        session_id, owner = row.session_id, row.owner or autonomy.chat_owner(row.session_id)
        kind, request_json, origin, baseline = row.kind, row.request_json, row.origin, row.baseline
        _note_wakeup_delay(session_id, row.due_at)
        sealed_authority = row.authority_json
        attempts = int(row.attempts or 0)
    finally:
        db.close()
    why = autonomy.chat_usable(session_id)
    if not why and autonomy.paused(session_id):
        if autonomy.state(session_id)["pause"] or (kind == "job" and baseline):
            return _end(wakeup_id, "due", "paused", CHAT_PAUSED_REASON)
        why = "you stopped background work in this chat"
    if not why and kind == "helper_result":
        from src.agent import subagents
        # its own turn failed after it read them: that turn is done again
        if not attempts and not subagents.undelivered(session_id):
            status = _end(wakeup_id, "due", "cancelled", "the results were already delivered")
            autonomy.carry_on(session_id, owner)
            return status
    if not why and origin == "goal":
        from src.agent import goals
        why = goals.before_fire(session_id, owner)
    if autonomy.held(why):
        return _end(wakeup_id, "due", "paused", why)
    if why:
        if not _set(wakeup_id, "due", status="cancelled", reason=why):
            return _status(wakeup_id)
        autonomy.log(session_id, owner, "wakeup_cancelled", ref=wakeup_id, by="server", detail=why)
        _check_dropped(origin, session_id, owner)
        return "cancelled"
    held = await autonomy.review_runs(session_id, owner)
    if _status(wakeup_id) != "due":
        return _status(wakeup_id)
    if held == "wait":
        _set(wakeup_id, "due", due_at=_utcnow() + timedelta(seconds=autonomy.review_retry_seconds(session_id)),
             reason=REVIEW_WAIT_REASON)
        return _status(wakeup_id)
    if held or autonomy.paused(session_id):
        return _end(wakeup_id, "due", "paused", CHAT_PAUSED_REASON)
    if not _set(wakeup_id, "due", status="firing", fired_at=_utcnow(), attempts=attempts + 1):
        return _status(wakeup_id)
    autonomy.count_run(session_id, owner)
    try:
        status, stream_errored = await _post(session_id, owner, wakeup_id, request_json)
    except Exception as exc:
        logger.warning("wakeup %s post failed: %s", wakeup_id, exc)
        status, stream_errored = 0, False
    from src.constants import WAKEUP_BUSY_RETRY_SECONDS, WAKEUP_RETRY_SECONDS
    current = _status(wakeup_id)
    if status in (403, 409):
        autonomy.count_run(session_id, owner, -1)
        if current == "firing":
            if status == 409:
                _set(wakeup_id, "firing", status="due", attempts=attempts,
                     due_at=_utcnow() + timedelta(seconds=WAKEUP_BUSY_RETRY_SECONDS),
                     reason="the chat was busy; after its turn")
                return _status(wakeup_id)
            _set(wakeup_id, "firing", status="failed", reason="the continuation was refused (HTTP 403)")
            if origin in ("goal", GUIDED_RUN_ORIGIN):
                from src.agent import goals
                goals.finish(session_id, owner, "stopped", "its continuation was refused (HTTP 403)")
            return "failed"
        return current
    if _TURN_STOPPED.pop(wakeup_id, False):
        _TURN_ERRORED.pop(wakeup_id, None)
        autonomy.log(session_id, owner, "wakeup_stopped", ref=wakeup_id, by="server", detail=f"{kind}/{origin}")
        return _status(wakeup_id)
    autonomy.log(session_id, owner, "wakeup_fired", ref=wakeup_id, by="server", detail=f"{kind}/{origin}")
    errored = bool(_TURN_ERRORED.pop(wakeup_id, False) or stream_errored)
    if 200 <= status < 300 and not errored:
        autonomy.goal_turn_went_well(session_id)
        _set(wakeup_id, "firing", status="fired")
        return _status(wakeup_id)
    if current not in ("firing", "fired"):
        return current
    why_text = f"the turn could not start (HTTP {status})" if not 200 <= status < 300 else "the turn ended in an error"
    if attempts + 1 < TRIES:
        _set(wakeup_id, "firing", "fired", status="due", due_at=_utcnow() + timedelta(seconds=WAKEUP_RETRY_SECONDS),
             reason=f"{why_text}; trying once more")
        return _status(wakeup_id)
    if not _set(wakeup_id, "firing", "fired", **_after_failures(kind, baseline, attempts + 1, why_text)):
        return _status(wakeup_id)
    autonomy.log(session_id, owner, "wakeup_failed", ref=wakeup_id, by="server", detail=why_text)
    if await autonomy.pause_failing_goal(session_id, owner, why_text):
        return _status(wakeup_id)
    if attempts + 1 == TRIES:
        autonomy.notify(session_id, owner, f"A wakeup failed in {autonomy.chat_title(session_id)}",
                        f"The continuation failed twice ({why_text}).")
    return _status(wakeup_id)


TRIES = 2


def _tries(kind: str, baseline: Any) -> int:
    """How often a turn is tried. A background job's output is not lost to a failing model or restarts."""
    from src.constants import JOB_RESULT_TRIES
    return JOB_RESULT_TRIES if kind == "job" and baseline else TRIES


def _after_failures(kind: str, baseline: Any, tries: int, why: str) -> dict:
    from src.constants import GOAL_FAILED_RETRY_MAX_SECONDS, GOAL_FAILED_RETRY_SECONDS
    if tries >= _tries(kind, baseline):
        return {"status": "failed", "reason": why}
    wait = min(GOAL_FAILED_RETRY_SECONDS * 2 ** max(tries - 2, 0), GOAL_FAILED_RETRY_MAX_SECONDS)
    return {"status": "due", "due_at": _utcnow() + timedelta(seconds=wait), "reason": f"{why}; tried again later"}


def _check_dropped(origin: Any, session_id: str, owner: Any) -> None:
    """Plan check never ran: marked unchecked, plan open and paused."""
    if origin != "verify":
        return
    try:
        from src.plans import verify
        verify.end_without_verdict(session_id, owner)
    except Exception:
        logger.debug("plan check end not recorded", exc_info=True)


def _status(wakeup_id: str) -> str:
    from core.database import ChatWakeup
    db = _db()
    try:
        row = db.query(ChatWakeup.status).filter(ChatWakeup.id == wakeup_id).first()
        return str(row[0]) if row else "gone"
    finally:
        db.close()


_FAILURE_MARKS = ("\nevent: error", '"type": "agent_terminal"', '"type": "chat_terminal"')


def stream_failed(text: str) -> bool:
    """SSE text (or tail) carries loop's terminal failure."""
    value = "\n" + str(text or "")
    return any(mark in value for mark in _FAILURE_MARKS)


def _chat_persona_field(owner: Any, session_id: str, preset_id: Any) -> Dict[str, str]:
    """A persona request runs as the chat's persona now (switched since it was stored)."""
    from src.agent.personas import registry as personas
    if not personas.is_persona_id(preset_id):
        return {}
    try:
        from src.agent.personas.handoff import stored_chat_persona
        from src.data.owner_data import _preset_manager
        stored = stored_chat_persona(_preset_manager(), owner, session_id)
        return {"preset_id": stored} if stored else {}
    except Exception:
        logger.debug("chat persona not read", exc_info=True)
        return {}


async def _post(session_id: str, owner: Any, wakeup_id: str, request_json: Optional[str]) -> Tuple[int, bool]:
    """In-process chat_stream post; waits for turn end. Returns (HTTP status, errored)."""
    import httpx
    if _APP is None:
        raise RuntimeError("the app is not bound (wakeups.bind_app)")
    try:
        req = loads_or(request_json, {})
    except ValueError:
        req = {}
    data = {k: str(v) for k, v in (req if isinstance(req, dict) else {}).items()}
    data.update({"message": "", "session": session_id, "mode": "agent",
                 "resume_kind": "wakeup", "resume_id": wakeup_id})
    # Stored plan state, never Plan mode
    data.pop("plan_state", None)
    data.update(_chat_persona_field(owner, session_id, data.get("preset_id")))
    token = issue_ticket(owner, session_id, wakeup_id)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=_APP), base_url="http://outis.internal",
                                 headers={TICKET_HEADER: token}, timeout=None) as client:
        async with client.stream("POST", "/api/chat_stream", data=data) as resp:
            errored, tail = False, ""
            async for chunk in resp.aiter_bytes():
                text = tail + chunk.decode("utf-8", "replace")
                errored = errored or stream_failed(text)
                tail = text[-80:]
            return resp.status_code, errored
