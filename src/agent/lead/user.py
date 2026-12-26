"""Project lead: the user's actions from the project page (steer, answer, start, pause, stop, continue)."""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Tuple
from core.jsonutil import loads_or
from src.agent import lead as _lead
from .state import (
    AWAITING,
    HOLD,
    LIVE,
    LeadError,
    WORKER_ORIGIN,
    WORKING,
    _LOCK,
    _forget_members,
    _iso,
    _limits,
    _owner,
    _ping,
    _ping_run,
    _run_row,
    _short,
    _turns_used,
    _utcnow,
)

logger = logging.getLogger(__name__)


# ── the user (project page) ───────────────────────────────────────────────

def _user_run(owner: Any, run_id: str) -> Dict[str, Any]:
    """The owner's run by id (404 when it is someone else's or gone); every user action names its run."""
    run = get(owner, str(run_id or ""))
    if run is None:
        raise LeadError("No such project run.", 404)
    return run


def user_steer(owner: Any, run_id: str, message: Any, meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Steer box: the user's words reach the lead (its running turn's next step, else a new turn). ``meta``:
    display data saved with the user message (``question_answers``: the chat shows an answer block)."""
    from src.constants import LEAD_TEXT_MAX_CHARS
    text = str(message or "").strip()[:LEAD_TEXT_MAX_CHARS * 2]
    if not text:
        raise LeadError("Write the message first.")
    run = _user_run(owner, run_id)
    if run["status"] != "active":
        raise LeadError("The lead's run has ended; hand off again to start a new one.", 409)
    sid = run["session_id"]
    _lead.end_wait(run["id"], "user")
    walk = run.get("review_walk") or {}
    if walk.get("started") and not walk.get("done"):
        _lead.note_walk_turn(run["id"])
    try:
        from src.agent import runs as agent_runs
        busy = agent_runs.is_active(sid)
    except Exception:
        busy = False
    if busy:
        from src.chat import steer
        item = steer.add(sid, text, meta=meta)
        _PAGE_STEERS.add(item["id"])
        return {"delivered": "next_step", "run": get(owner, run["id"])}
    try:
        from src.agent import autonomy
        autonomy.resume(sid, owner)
    except Exception:
        pass
    _save_message(sid, "user", text, {"lead_steer": True, **(meta or {})})
    _wake_now(sid, owner, note="The user wrote to you from the project page: answer and act on it.")
    return {"delivered": "new_turn", "run": get(owner, run["id"])}


def user_steer_worker(owner: Any, run_id: str, worker_id: str, message: Any,
                      meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Step panel's Steer: the user's words reach one live worker (its running turn's next step, else a new
    turn in its chat). Queued or ended workers: message the lead instead (409)."""
    from core.database import LeadWorker
    from src.constants import LEAD_TEXT_MAX_CHARS
    text = str(message or "").strip()[:LEAD_TEXT_MAX_CHARS * 2]
    if not text:
        raise LeadError("Write the message first.")
    run = _user_run(owner, run_id)
    if run["status"] != "active":
        raise LeadError("The lead's run has ended; hand off again to start a new one.", 409)
    db = _lead._db()
    try:
        w = db.query(LeadWorker).filter(LeadWorker.id == str(worker_id), LeadWorker.lead_id == run["id"]).first()
        if w is None:
            raise LeadError("No such worker in this run.", 404)
        sid, status, label = w.session_id, w.status, f"W{int(w.number or 0)}"
    finally:
        db.close()
    if status not in ("running", "blocked"):
        raise LeadError(f"{label} is not at work ({status}); message the lead to start or reopen it.", 409)
    try:
        from src.agent import runs as agent_runs
        busy = agent_runs.is_active(sid)
    except Exception:
        busy = False
    if busy:
        from src.chat import steer
        item = steer.add(sid, text, meta=meta)
        _PAGE_STEERS.add(item["id"])
        _ping_run(run["id"], "worker")
        return {"delivered": "next_step", "run": get(owner, run["id"])}
    try:
        from src.agent import autonomy
        autonomy.resume(sid, owner)
    except Exception:
        pass
    _save_message(sid, "user", text, {"lead_steer": True, **(meta or {})})
    _wake_now(sid, owner, note=USER_NOTE, origin=WORKER_ORIGIN)
    _ping_run(run["id"], "worker")
    return {"delivered": "new_turn", "run": get(owner, run["id"])}


def user_start(owner: Any, run_id: str) -> Dict[str, Any]:
    """Start on the brief (START_KINDS projects): workers may start; the lead plans and starts them."""
    run = _user_run(owner, run_id)
    if run["status"] != "active":
        raise LeadError("The lead's run has ended; hand off again to start a new one.", 409)
    if run.get("phase") != AWAITING:
        raise LeadError("Nothing waits for Start: the lead hasn't written its proposal yet, or it has started.", 409)
    block = (run.get("start") or {}).get("block")
    if block == "questions":
        raise LeadError("The lead asked more questions: answer them (or Skip all) first.", 409)
    if block == "revising":
        raise LeadError("The lead is revising after what you sent; Start once it has.", 409)
    db = _lead._db()
    try:
        row = _run_row(db, run["id"])
        row.phase = WORKING
        brief = loads_or(row.brief, {})
        brief["started_at"] = _iso(_utcnow())
        row.brief = json.dumps(brief)
        db.commit()
    finally:
        db.close()
    _ping(owner, run["project_id"], "lead")
    _log(run["session_id"], owner, "lead_user_start", ref=run["id"])
    kind = run.get("project_kind")
    _lead.user_steer(owner, run["id"], REVIEW_START_TEXT if kind == _review_kind() else
                     REVIEW_LIST_START_TEXT if _list_review(kind) else START_TEXT)
    return get(owner, run["id"])


def user_change(owner: Any, run_id: str, message: Any, exclude: Any = None) -> Dict[str, Any]:
    """Change on the brief: the user's words and / or Exclude ticks on the proposal (structured); the lead
    revises the brief, Start still waits."""
    from src.constants import LEAD_TEXT_MAX_CHARS
    from src.vault import proposal_tree
    text = str(message or "").strip()[:LEAD_TEXT_MAX_CHARS * 2]
    left_out = proposal_tree.exclusions(exclude)
    if left_out:
        text = (text + "\n\n" if text else "") + "Leave these out of the proposal:\n" + "\n".join(
            proposal_tree.exclusion_lines(left_out))
    if not text:
        raise LeadError("Say what to change first.")
    run = _user_run(owner, run_id)
    if run["status"] != "active" or run.get("phase") != AWAITING:
        raise LeadError("Nothing waits for Start; message the lead instead.", 409)
    _mark_pending(run["id"], owner, "change", message or text)
    _lead.user_steer(owner, run["id"], (REVIEW_CHANGE_TEXT if _list_review(run.get("project_kind")) or run.get("project_kind") == _review_kind() else CHANGE_TEXT)
               + text)
    return get(owner, run["id"])


PROPOSAL_SHAPE_TEXT = (
    "This project's brief needs proposal: {moves: [{from, to}] (from = a folder: the whole folder moves / is "
    "renamed to `to`, an existing `to` = merged into it; from = a page: to = the folder it goes into, or a path "
    "ending in .md = renamed), merges: [{pages: [...], into: page path (may be new), also?: [more pages], why}] "
    "(consolidated by subject, or split over into + also; every fact kept), compacts: [{pages, into, why}] (key "
    "points into a heading of into, page to Trash), removes: [{pages, why}] (to Trash; why = what makes it not "
    "worth keeping, never only that it is unused), rewrites: [{page, why}], new_folders: [...], keep: [paths that "
    "deliberately stay], why}. Every page that moves needs a destination; a page leaves one way only; the user "
    "sees the resulting tree (Now | Proposed) with each item and presses Start.")
ROUND_FIRST_TEXT = (
    "Ask before the brief: one question round first (one ask_user call, its `questions` list holding every "
    "question), answered or skipped by the user. Ask about what you don't understand: pages or folders whose "
    "subject, owner or purpose is unclear, names / terms / abbreviations you can't place, areas whose boundaries "
    "overlap, anything you would otherwise guess (per question: about = the page / folder / term, excerpt = a "
    "short quote). Options only when the choice is the user's preference. Then end the turn: the answers wake "
    "you.")


START_TEXT = ("Start: go ahead with the proposed structure. Plan it (one step per area, a done-check each), "
              "then start the workers.")
CHANGE_TEXT = "Change the proposal before I start it; revise the brief (lead_workers brief with proposal):\n"
REVIEW_START_TEXT = ("Start: go ahead with the slice brief. Plan it (one step per section, a done-check each), "
                     "then start the workers; walk the pages with me (manage_review walk go=start), mark each slice "
                     "page with manage_review mark, close with manage_review close.")
REVIEW_LIST_START_TEXT = ("Start: go ahead with the slice brief. Walk the items with me (manage_review walk "
                          "go=start), fix each with the normal tools, mark each item with manage_review mark "
                          "path=<item ref>, close with manage_review close.")
REVIEW_CHANGE_TEXT = "Change the slice brief before I start it; revise it (lead_workers brief with slice):\n"


def _review_kind() -> str:
    from src.constants import PROJECT_KIND_WIKI_REVIEW
    return PROJECT_KIND_WIKI_REVIEW


def _list_review(kind) -> bool:
    """A list review (memories, entities, rules, skills)."""
    from src.constants import PROJECT_KIND_WIKI_REVIEW, REVIEW_PROJECT_KIND_SET
    return kind in REVIEW_PROJECT_KIND_SET and kind != PROJECT_KIND_WIKI_REVIEW


def needs_you_items(owner: str) -> Tuple[int, List[Dict[str, Any]]]:
    """Needs you "Project leads": a paused run, a proposal waiting for Start or a lead waiting for you (one item
    per run, `control` = the run's state and its one action; labelled with the run's goal: a project may run
    several leads). Its questions are cards under "Questions for you" (src/questions/)."""
    from core.database import LeadRun, Project
    db = _lead._db()
    try:
        q = db.query(LeadRun).filter(LeadRun.status == "active")
        q = q.filter(LeadRun.owner == _owner(owner)) if _owner(owner) else q.filter(LeadRun.owner.is_(None))
        rows = q.all()
        names = dict(db.query(Project.id, Project.name).filter(Project.id.in_([r.project_id for r in rows])).all()) \
            if rows else {}
        items = []
        for r in rows:
            name = names.get(r.project_id) or "project"
            link = {"kind": "project", "project_id": r.project_id, "tab": "lead", "run_id": r.id}
            ctl = _lead.run_control(db, r)
            ask = (ctl.get("action") or {}).get("kind") == "answer"
            if ctl["state"] == "paused" or (ctl["state"] == "waiting" and (ctl["reason"] == "start" or (
                    ctl["reason"] == "lead" and not ask))):
                items.append({"id": f"{r.id}:{ctl['state'] if ctl['state'] == 'paused' else ctl['reason']}",
                              "title": f"Project lead: {ctl['label']}" + (f" · {ctl['detail']}" if ctl["detail"] else ""),
                              "detail": f"Project lead · {name} · {_short(r.goal, 80)}", "link": link,
                              "control": ctl, "project_id": r.project_id, "run_id": r.id})
    finally:
        db.close()
    return len(items), items


def paused_chats(run: Dict[str, Any]) -> List[str]:
    """Lead and live worker chats paused (after a restart): what Resume continues."""
    from src.agent import autonomy
    sids = [run["session_id"]] + [w["session_id"] for w in run.get("workers") or []
                                  if w["status"] in ("queued", "running", "blocked")]
    return [sid for sid in sids if autonomy.paused(sid)]


def _run_chats(run: Dict[str, Any]) -> List[str]:
    """The lead chat and its live workers' chats."""
    return [run["session_id"]] + [w["session_id"] for w in run.get("workers") or []
                                  if w["status"] in ("queued", "running", "blocked", "checking")]


def _hold_wakeups(sids: List[str], reason: str) -> int:
    """Waiting wakeups of these chats wait for Resume (status paused, as after a restart)."""
    from core.database import ChatWakeup
    db = _lead._db()
    try:
        rows = db.query(ChatWakeup).filter(ChatWakeup.session_id.in_(sids), ChatWakeup.status.in_(("pending", "due"))).all()
        for r in rows:
            r.status, r.reason = "paused", reason
        db.commit()
        return len(rows)
    finally:
        db.close()


def user_pause(owner: Any, run_id: str) -> Dict[str, Any]:
    """Pause the run: no new lead / worker turn and no worker start until Resume; turns running now finish
    their step. The run's hours stop counting while paused."""
    run = _user_run(owner, run_id)
    if run["status"] != "active":
        raise LeadError("This run has ended; nothing to pause.", 409)
    _lead.pause_run(run["id"], "user", by="user")
    return get(owner, run["id"])


def user_resume(owner: Any, run_id: str, limits: Optional[dict] = None, reset: bool = False) -> Dict[str, Any]:
    """Resume (any pause); ``reset`` counts afresh and ``limits`` raise the run's limits (Reset & resume)."""
    return _lead.resume(owner, run_id, limits=limits, reset=reset, by="user")


def user_stop_worker(owner: Any, run_id: str, worker_id: str) -> Dict[str, Any]:
    run = _user_run(owner, run_id)
    if not any(w["id"] == worker_id for w in run.get("workers") or []):
        raise LeadError("No such worker in this project.", 404)
    stop_worker(worker_id, by="user", reason="you stopped it")
    return get(owner, run["id"])


def user_stop(owner: Any, run_id: str) -> Dict[str, Any]:
    """Stop run: the run ends (its lead's running turn too); Hand off starts a new one."""
    run = _user_run(owner, run_id)
    if run["status"] == "active":
        end_run(run["id"], "stopped", _lead.STOPPED_BY_USER, by="user")
        _lead.stop_turn(run["session_id"])
    return get(owner, run["id"])


def end_run(run_id: str, status: str, reason: str, *, by: str = "server", report: bool = True) -> None:
    """Run ends (done / stopped): live workers stop, the lead's goal ends, a report goes out (``report`` False:
    silent; project Trash / purge, src/data/lifecycle.py)."""
    from core.database import LeadWorker
    from src.agent import goals
    with _LOCK:
        db = _lead._db()
        try:
            row = _run_row(db, run_id)
            if row is None or row.status != "active":
                return
            _lead.sync_clock(db, row)
            row.status, row.reason, row.ended_at = status, str(reason or "")[:1000], _utcnow()
            was_paused, row.paused_at, row.pause_reason, row.pause_detail = bool(row.paused_at), None, None, None
            was_waiting, row.wait = bool(getattr(row, "wait", None)), None
            _lead.sync_clock(db, row)
            sid, owner, pid = row.session_id, row.owner, row.project_id
            live_rows = db.query(LeadWorker).filter(LeadWorker.lead_id == run_id, LeadWorker.status.in_(LIVE)).all()
            live = [w.id for w in live_rows]
            row.ended_live = json.dumps({w.id: w.status for w in live_rows})
            db.commit()
            _forget_members()
        finally:
            db.close()
    from src.questions import store as questions
    questions.close_run(run_id)
    if was_paused or was_waiting:
        from src.agent import wakeups
        wakeups.cancel_where(sid, reason=f"the project lead's run ended ({status})")
    _ping(owner, pid, "lead")
    for wid in live:
        try:
            stop_worker(wid, by="lead", reason=f"the project lead's run ended ({status})")
        except Exception:
            logger.debug("worker not stopped at run end", exc_info=True)
    if goals.active(sid) is not None:
        goals.finish(sid, owner, "met" if status == "done" else "stopped", reason, by=by, notice=report,
                     activity=False)
    _log(sid, owner, f"lead_{status}", ref=run_id, detail=str(reason or "")[:300])
    from core import activity_log
    from .brief import _project_name
    activity_log.record(owner, "lead_run", status if status in ("done", "stopped", "failed") else "stopped",
                        ref=run_id, session_id=sid, project_id=pid,
                        title=f"Project lead: {_project_name(pid) or 'project'}", detail=reason,
                        href=f"#open=project:{pid}" if pid else None)
    if not report:
        return
    try:
        send_report(run_id, final=True)
    except Exception:
        logger.debug("final lead report not sent", exc_info=True)


def before_fire(session_id: str, owner: Any, origin: str = "") -> str:
    """Wakeup of a lead or worker chat due: '' = fire; HOLD = the run is paused (a reached hours / turns
    limit pauses it here); LEAD_WAIT_HOLD = the lead waits for the user (``origin`` a continuation)."""
    if not _lead.in_run(session_id):
        return ""
    try:
        db = _lead._db()
        try:
            row = _run_of_chat_row(db, session_id)
            if row is None:
                return ""
            if row.paused_at:
                return HOLD
            if _lead.hold_fire(session_id, origin, row):
                from src.constants import LEAD_WAIT_HOLD
                return LEAD_WAIT_HOLD
            if _lead.sync_clock(db, row):
                db.commit()
            lim = _limits(row)
            which = ("hours" if _lead.hours_used(row) >= lim["hours"]
                     else "turns" if _turns_used(db, row) >= lim["turns"] else "")
            run_id = row.id
        finally:
            db.close()
    except Exception:
        logger.debug("lead limit check failed for %s", session_id, exc_info=True)
        return ""
    if which:
        _lead.pause_run(run_id, "limit", which)
        return HOLD
    return ""


from .views import _phase, _run_of_chat_row, latest_for_project
from .chats import _log, _save_message, _wake_now, get
from .rounds import USER_NOTE
from .brief import _mark_pending
from .workers import _PAGE_STEERS, stop_worker
from .reports import send_report
