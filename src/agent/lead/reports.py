"""Project lead: reports, waiting workers and the lead's turn first."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from core.jsonutil import loads_or
from src.agent import lead as _lead
from .state import LIVE, _LOCK, _iso, _ping, _run_row, _short, _utcnow, _where_of, _workers

logger = logging.getLogger(__name__)


# ── reports ───────────────────────────────────────────────────────────────

def _changes_of(owner: Any, session_id: str) -> List[dict]:
    """What a worker chat changed: wiki pages (History has Undo), documents, files."""
    try:
        from core.database import SessionLocal
        from src.plans import results as plan_results
        with SessionLocal() as db:
            rows = plan_results._turns(db, session_id)
        metas = [loads_or(r["meta"], {}) for r in rows if r["role"] == "assistant"]
        jobs = [m.get("skill_turn") for m in metas if isinstance(m.get("skill_turn"), str)]
        items = plan_results._page_items(owner, jobs) + plan_results._file_items(metas)
        for it in items:
            it.pop("diff", None)
        return items[:20]
    except Exception:
        logger.debug("worker changes not read", exc_info=True)
        return []


def report(run_id: str) -> Optional[Dict[str, Any]]:
    """Morning report: done, changed (+ Undo via History), blocked, next."""
    from src.plans import store as plans_store
    db = _lead._db()
    try:
        row = _run_row(db, run_id)
        if row is None:
            return None
        view = _run_view(db, row)
        since = loads_or(row.last_report, {}).get("at")
        owner = row.owner
    finally:
        db.close()
    plan = plans_store.current(owner, view["session_id"])
    steps = (plan or {}).get("steps") or []
    done = [f"Step {i}: {s.get('text')}" for i, s in enumerate(steps, 1) if s.get("done")]
    nxt = [f"Step {i}: {s.get('text')}" for i, s in enumerate(steps, 1) if not s.get("done")][:3]
    blocked, changed = [], []
    for w in view["workers"]:
        if w["status"] in ("blocked", "failed"):
            blocked.append(f'W{w["number"]} {w["name"]}: {w["status"]}' + (f" · {w['last_line']}" if w["last_line"] else ""))
        if since and w.get("ended_at") and w["ended_at"] < since and w["status"] not in LIVE:
            continue
        for it in _changes_of(owner, w["session_id"]):
            changed.append({**it, "worker": w["label"], "chat": w["session_id"]})
    waiting = [q for q in view["waiting"] if q.get("status") == "open"]
    summary = f"{len(done)}/{len(steps)} steps done" if steps else ""
    title = f"Project lead: {summary}" if steps else "Project lead report"
    lines = [f"Goal: {view['goal']}", f"Status: {view['status']}" + (f" ({view['reason']})" if view["reason"] else "")]
    if done:
        lines += ["Done:"] + [f"- {d}" for d in done[-8:]]
    if changed:
        lines += ["Changed (Undo in each page's History):"] + [
            f"- {c['worker']}: {c['label']} ({c['change']})" for c in changed[:12]]
    if blocked:
        lines += ["Blocked:"] + [f"- {b}" for b in blocked]
    if waiting:
        lines += ["Waiting on you:"] + [f"- {q['title']}" for q in waiting[:5]]
    if nxt and view["status"] == "active":
        lines += ["Next:"] + [f"- {n}" for n in nxt]
    return {"at": _iso(_utcnow()), "title": title, "summary": summary, "body": "\n".join(lines), "done": done, "changed": changed,
            "blocked": blocked, "next": nxt, "waiting": len(waiting)}


def send_report(run_id: str, *, final: bool = False) -> Optional[Dict[str, Any]]:
    rep = report(run_id)
    if rep is None:
        return None
    db = _lead._db()
    try:
        row = _run_row(db, run_id)
        if row is None:
            return None
        row.last_report = json.dumps({k: rep[k] for k in ("at", "title", "summary", "body")})
        row.report_day = _local_day()
        db.commit()
        owner, pid, status, goal = row.owner, row.project_id, row.status, row.goal
    finally:
        db.close()
    _ping(owner, pid, "report")
    name = _project_name(pid)
    title = rep["title"] if not final else (
        (f"{name}: " if name else "") + "project lead finished" + (f", {rep['summary']}" if rep.get("summary") else "")
        + f' ("{_short(goal, 60)}")')
    body = rep["body"]
    if final:
        body += "\n\nHand off again from the project's Overview for new work."
    if final:
        _notify(owner, pid, title, body, run_id=run_id)
    return rep


def _zone():
    """Fixed automation timezone, else the user's zone (stored device zone, else server)."""
    try:
        from zoneinfo import ZoneInfo
        from src.automations.scheduler import default_automation_timezone
        name = default_automation_timezone()
        if name:
            return ZoneInfo(name)
    except Exception:
        pass
    from core.timefmt import user_zone
    return user_zone()


def _local_now() -> datetime:
    tz = _zone()
    return datetime.now(tz) if tz else datetime.now()


def _local_day() -> str:
    return _local_now().date().isoformat()


def _report_clock() -> Tuple[int, int]:
    from src.constants import LEAD_REPORT_CLOCK
    h, m = LEAD_REPORT_CLOCK.split(":")
    return int(h), int(m)


_LAST_SWEEP = [0.0]


def report_sweep(now: Optional[datetime] = None) -> int:
    """Once a day after the report clock: one report per active run (wakeup runner pass, throttled)."""
    import time as _time
    from core.database import LeadRun
    if now is None:
        if _time.monotonic() - _LAST_SWEEP[0] < 60:
            return 0
        _LAST_SWEEP[0] = _time.monotonic()
        now = _local_now()
    h, m = _report_clock()
    if (now.hour, now.minute) < (h, m):
        return 0
    day = now.date().isoformat()
    db = _lead._db()
    try:
        ids = [r.id for r in db.query(LeadRun).filter(LeadRun.status == "active").all()
               if (r.report_day or "") != day and r.started_at and (_utcnow() - r.started_at).total_seconds() > 3600]
    finally:
        db.close()
    for rid in ids:
        try:
            send_report(rid)
        except Exception:
            logger.debug("lead report %s not sent", rid, exc_info=True)
    return len(ids)


# ── waiting workers and the lead's turn first ─────────────────────────────

_LAST_WAIT_SWEEP = [0.0]


def _lead_pending(db, row) -> bool:
    """The lead has something to process: a due wakeup or worker events it hasn't read (not while it waits)."""
    from core.database import ChatWakeup
    if _lead.holds_events(row):
        return False
    due = (db.query(ChatWakeup.id).filter(ChatWakeup.session_id == row.session_id,
                                          ChatWakeup.status.in_(("pending", "due")),
                                          ChatWakeup.kind == "turn_end").first() is not None)
    return due or bool(_undelivered(db, row.id))


def _turn_active(session_id: str) -> bool:
    try:
        from src.agent import runs as agent_runs
        return bool(agent_runs.is_active(session_id))
    except Exception:
        return False


def wait_sweep(now: Optional[datetime] = None) -> int:
    """A worker waiting for the lead's reply past LEAD_WAIT_NUDGE_MINUTES nudges the lead once (only when the
    lead's turn isn't running: then it never got a slot or missed the message). Returns nudges sent."""
    import time as _time
    from core.database import LeadRun, LeadWorker
    from src.constants import LEAD_WAIT_NUDGE_MINUTES
    if now is None:
        if _time.monotonic() - _LAST_WAIT_SWEEP[0] < 60:
            return 0
        _LAST_WAIT_SWEEP[0] = _time.monotonic()
        now = _utcnow()
    cutoff = now - timedelta(minutes=LEAD_WAIT_NUDGE_MINUTES)
    nudges = []
    with _LOCK:
        db = _lead._db()
        try:
            rows = (db.query(LeadWorker).join(LeadRun, LeadRun.id == LeadWorker.lead_id)
                    .filter(LeadRun.status == "active", LeadWorker.waiting_lead.isnot(None),
                            LeadWorker.waiting_lead <= cutoff).all())
            for w in rows:
                if w.status not in LIVE:
                    continue
                items = [i for i in loads_or(w.talk, []) if isinstance(i, dict)]
                last = next((i for i in reversed(items) if i.get("by") == "worker" and i.get("wait")), None)
                if last is None or last.get("nudged"):
                    continue
                run = _run_row(db, w.lead_id)
                if run is None or _lead._turn_active(run.session_id):
                    continue
                last["nudged"] = True
                w.talk = json.dumps(items)
                nudges.append((w.lead_id, w.id, f'W{w.number} "{w.name}"' + _where_of(w),
                               int((now - w.waiting_lead).total_seconds() // 60), str(last.get("text") or "")))
            db.commit()
        finally:
            db.close()
    for lead_id, wid, label, mins, text in nudges:
        _event(lead_id, "message", f'{label} has waited {mins} min for your reply to: "{_short(text, 300)}" '
               "Reply with lead_workers reply, or steer it to go on without.", worker_id=wid)
        _wake_run(lead_id, f"{label} waits for your reply.")
    return len(nudges)


async def hold_for_lead(session_id: str) -> bool:
    """A worker's due turn waits while its lead has something to process and the host has no free slot
    beside the run's running turns: the lead's turn takes the next free slot. Never preempts; held at most
    LEAD_PRIORITY_HOLD_SECONDS; remote hosts (no slot count) never hold."""
    if not _lead.in_run(session_id):
        return False
    from src.constants import LEAD_PRIORITY_HOLD_SECONDS
    try:
        db = _lead._db()
        try:
            w = _lead._worker_for_chat(db, session_id)
            row = _run_row(db, w.lead_id) if w is not None else None
            if w is None or w.status not in LIVE or row is None or row.status != "active":
                return False
            lead_sid = row.session_id
            if _lead._turn_active(lead_sid) or not _lead_pending(db, row):
                return False
            from src.agent import autonomy
            if autonomy.paused(lead_sid):
                return False
            since = min([e.at for e in _undelivered(db, row.id) if e.at] or [_utcnow()])
            if (_utcnow() - since).total_seconds() > LEAD_PRIORITY_HOLD_SECONDS:
                return False
            run = _run_view(db, row, workers=False)
            sids = [x.session_id for x in _workers(db, row.id)]
        finally:
            db.close()
        sl = await _lead.slots(run)
        total = sl.get("total")
        if total is None:
            return False
        busy = sum(1 for s in sids if s != session_id and _lead._turn_active(s))
        return busy + 1 > int(total) - 1  # this turn would take the slot the lead needs
    except Exception:
        logger.debug("lead priority check failed for %s", session_id, exc_info=True)
        return False


def lead_first(session_ids: List[str]) -> Dict[str, int]:
    """Sort key per chat for the wakeup runner: run leads (0) before everything else (1)."""
    out = {}
    for sid in session_ids:
        out[sid] = 0 if _lead.in_run(sid) and _lead.is_lead_chat(sid) else 1
    return out


from .views import _run_view
from .chats import _event, _undelivered, _wake_run
from .brief import _notify, _project_name
