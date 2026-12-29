"""Lead and worker chats of earlier versions become normal chats (first start after the update).

Their runs, goals, wakeups and helpers end; chats, messages, files, plans and questions stay. A review / Restructure
project keeps its newest run as ``state["run"]`` with the brief on the chat's plan, so Restart goes on there; one that
waits for the user's Start stays open. Another lead's scope and risks become a note of its plan. One transaction: a
killed start leaves nothing half done, a second one finds nothing to do. Runs again after a restore, which brings old
goals and projects back. The ``lead_*`` rows go with their chat or project (foreign keys). Words the old code wrote for
the model or about a lead (goal texts, chat names, notices) become what a new run writes; only text that is exactly
its own.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import text

from core.jsonutil import loads_or
from src import constants as C

logger = logging.getLogger(__name__)

RUNS, WORKERS = "lead_runs", "lead_workers"
LIVE_RUN = ("active", "limit")
LIVE_WORKER = ("queued", "running", "blocked", "checking")
AWAITING = ("awaiting_start", "rescoping")


def _rows(db, table: str) -> List[Dict[str, Any]]:
    if db.execute(text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:t"), {"t": table}).first() is None:
        return []
    return [dict(r) for r in db.execute(text(f"SELECT * FROM {table}")).mappings()]


def _end_work(db, reasons: Dict[str, str], waiting: Dict[str, Dict[str, Any]], now) -> None:
    """The work of these chats ends (``reasons``: chat -> why); the goal of a run that waits for Start stays open."""
    from core.database import ChatAutonomy, ChatGoal, ChatHelper, ChatWakeup
    from src.agent import subagents
    for sid, why in reasons.items():
        kept = None
        for g in db.query(ChatGoal).filter(ChatGoal.session_id == sid, ChatGoal.status == "active"):
            g.claim, g.wait = None, None
            if sid in waiting:
                kept = g
            else:
                g.status, g.reason, g.ended_at = "stopped", why, now
        run = waiting.get(sid)
        if run is not None and kept is None:
            from core.database import Project
            from src.projects.guided import _goal_text
            goal, done = _run_words(db.get(Project, run["project_id"]))
            db.add(ChatGoal(id=uuid.uuid4().hex[:12], session_id=sid, owner=run.get("owner"), status="active",
                            text=_goal_text(goal, done)))
        for w in db.query(ChatWakeup).filter(ChatWakeup.session_id == sid, ChatWakeup.status.in_(
                ("pending", "due", "firing", "paused"))):
            w.status, w.reason = "cancelled", why
        for h in db.query(ChatHelper).filter(ChatHelper.session_id == sid, ChatHelper.status.in_(subagents.LIVE)):
            h.status, h.stopped, h.finished_at, h.delivered = "stopped", why, now, True
        row = db.get(ChatAutonomy, sid)
        if row is not None:
            row.paused, row.pause_info = False, None


def _plan_row(db, run: Dict[str, Any], name: str, goal: str, statuses: tuple):
    """The chat's newest open plan, else a new approved one."""
    from core.database import ChatPlan
    from src.plans import store as plans
    row = (db.query(ChatPlan).filter(ChatPlan.session_id == run["session_id"], ChatPlan.kind == "plan",
                                     ChatPlan.status.in_(statuses))
           .order_by((ChatPlan.status == "done"), ChatPlan.created_at.desc()).first())
    if row is None:
        row = ChatPlan(id=str(uuid.uuid4()), session_id=run["session_id"], owner=run.get("owner"), kind="plan",
                       status="approved", title=name, goal=goal, version=1,
                       steps=json.dumps(plans.normalize_steps([{"text": C.LEAD_PLAN_STEP}])))
        db.add(row)
    return row


def _keep_note(db, run: Dict[str, Any], now) -> None:
    """Scope, constraints, assumptions and risks of an ordinary lead's brief: a note of its chat's plan."""
    from core.database import Session as DbSession
    brief = loads_or(run.get("brief"), {})
    if not isinstance(brief, dict) or not any(brief.get(k) for k in list(C.LEAD_BRIEF_LABELS)[1:]):
        return
    if db.get(DbSession, run["session_id"]) is None:
        return
    lines = [f"{label}: {'; '.join(map(str, v)) if isinstance(v, list) else v}"
             for label, v in ((label, brief.get(k)) for k, label in C.LEAD_BRIEF_LABELS.items()) if v]
    goal = str(brief.get("goal") or run.get("goal") or "")
    row = _plan_row(db, run, goal[:80] or "Plan", goal, ("proposed", "approved", "verifying", "done"))
    notes, nid = loads_or(row.notes, []), f"brief-{run['id']}"[:24]
    if not any(n.get("id") == nid for n in notes if isinstance(n, dict)):
        notes.append({"id": nid, "kind": "note", "text": "\n".join(lines), "step": None, "by": "agent", "run": None,
                      "at": now.isoformat() + "Z", "outside": False, "done": False, "turn": 0})
        row.notes = json.dumps(notes)


def _keep_plan(db, run: Dict[str, Any], name: str, now) -> None:
    """The run's brief on the chat's plan (a plan is made when it had none), waiting for Start unless it had it."""
    brief = loads_or(run.get("brief"), {})
    if not isinstance(brief, dict) or not brief:
        return
    for key in ("pending", "kept", "rescoping"):
        brief.pop(key, None)
    waiting = run.get("phase") in AWAITING
    row = _plan_row(db, run, name, str(brief.get("goal") or run.get("goal") or ""),
                    ("proposed", "approved", "verifying", "done"))
    if waiting and row.status != "done":
        row.status = "proposed"
    elif row.status != "proposed":
        brief.setdefault("started_at", now.isoformat() + "Z")
    if brief.get("risks") and not loads_or(row.risks, []):
        row.risks = json.dumps(brief["risks"])
    row.brief = json.dumps(brief)


def _run_words(project) -> tuple:
    """(goal, done when) a new run of this review / Restructure gets."""
    from src.projects import review_lists
    if project.kind == C.PROJECT_KIND_WIKI_STRUCTURE:
        return C.WIKI_STRUCTURE_GOAL, C.WIKI_STRUCTURE_DONE_WHEN
    sl = loads_or(project.slice, None) or {}
    return review_lists.goal(sl), review_lists.done_when(sl)


def _plain_goals(project, text_: str, runs: List[Dict[str, Any]]) -> str:
    """A project's Goal without the lead's lines; its generated instructions as a new run's words."""
    from src.projects import guided
    lines = text_.splitlines()
    lead = [ln.strip() for ln in lines if ln.strip().startswith((C.LEGACY_LEAD_GOAL, C.LEGACY_LEAD_DONE))]
    out = "\n".join(ln for ln in lines if ln.strip() not in lead).strip() if lead else text_
    if project.kind in guided.KINDS:
        shown = "{}\n\nDone when: {}".format(*guided.shown_texts(project.kind, loads_or(project.slice, None)))
        for r in runs:
            made = f"{r.get('goal') or ''}\n\nDone when: {r.get('done_when') or ''}"
            if r.get("goal") and made in out:
                out = out.replace(made, shown)
    elif lead and not out:
        out = "\n".join(ln.replace(C.LEGACY_LEAD_GOAL, "").replace(C.LEGACY_LEAD_DONE, "\nDone when: ") for ln in lead)
    return out


def _words(db, runs: List[Dict[str, Any]], workers: List[Dict[str, Any]]) -> None:
    from core.database import ChatPlan, NotificationFeedItem, NotificationLog, Project, Session as DbSession
    from core.text_clip import clip
    from src.projects import guided
    projects = {p.id: p for p in db.query(Project).filter(Project.id.in_({r["project_id"] for r in runs}))}
    for pid, p in projects.items():
        state = loads_or(p.state, {})
        local = state.get("local") if isinstance(state.get("local"), dict) else {}
        plain = _plain_goals(p, str(local.get("goals") or ""), [r for r in runs if r["project_id"] == pid])
        if local and plain != str(local.get("goals") or ""):
            local["goals"] = plain
            p.state = json.dumps(state)
    names = {}
    for r in runs:
        p, short = projects.get(r["project_id"]), clip(r.get("goal"), 60, flat=True)
        names[r["session_id"]] = (f"Lead: {short}"[:80], (p.name if p is not None and p.kind in guided.KINDS else short)[:80])
    for w in workers:
        names.setdefault(w["session_id"], (f"W{w['number']} {w['name']}"[:80], str(w["name"] or "")[:80]))
    for s in db.query(DbSession).filter(DbSession.id.in_(names)):
        made, plain = names[s.id]
        if s.name == made and plain:
            s.name = plain
    for row in db.query(ChatPlan).filter(ChatPlan.session_id.in_({r["session_id"] for r in runs}),
                                         ChatPlan.steps.contains(C.LEGACY_LEAD_STEP)):
        row.steps = json.dumps([{**s, "text": C.LEAD_PLAN_STEP} if s.get("text") == C.LEGACY_LEAD_STEP else s
                                for s in loads_or(row.steps, [])])
    for table, title, own in ((NotificationFeedItem, NotificationFeedItem.title,
                               NotificationFeedItem.source == C.LEGACY_LEAD_SOURCE),
                              (NotificationLog, NotificationLog.automation_name,
                               NotificationLog.automation_id == f"notify:{C.LEGACY_LEAD_SOURCE}")):
        db.query(table).filter(own, title.in_(C.LEGACY_LEAD_START_TITLES)).delete(synchronize_session=False)
        for row in db.query(table).filter(own, title.startswith(C.LEGACY_LEAD_TITLE)):
            setattr(row, title.key, getattr(row, title.key)[len(C.LEGACY_LEAD_TITLE):])
    for row in db.query(NotificationFeedItem).filter(NotificationFeedItem.source == C.LEGACY_LEAD_SOURCE,
                                                     NotificationFeedItem.url.contains("&tab=lead")):
        row.url = row.url.replace("&tab=lead", "&tab=work")


def plain_pages() -> None:
    """The lead's lines leave the Goals of project pages too (files, so after the transaction; none left = nothing done)."""
    from core.database import Project, SessionLocal
    from src.projects import store as projects
    from src.vault import library
    with SessionLocal() as db:
        runs = _rows(db, RUNS)
        rows = db.query(Project).filter(Project.id.in_({r["project_id"] for r in runs})).all() if runs else []
        db.expunge_all()
    for p in rows:
        try:
            goals = projects.state_of(p.owner or None, p.id)["goals"] or ""
            plain = _plain_goals(p, goals, [r for r in runs if r["project_id"] == p.id])
            if plain != goals:
                library.set_project_state(p.owner or None, p.id, p.name, goals=plain, author="agent",
                                          reason="project:agent")
        except Exception:
            logger.warning("Goal of project %s keeps an earlier version's words", p.id, exc_info=True)


def _keep_run(db, run: Dict[str, Any], now) -> bool:
    from core.database import ChatGoal, Project, Session as DbSession
    from src.projects import guided
    project = db.get(Project, run["project_id"]) if run.get("project_id") else None
    if project is None or project.kind not in guided.KINDS or db.get(DbSession, run["session_id"]) is None:
        return False
    state = loads_or(project.state, {})
    if state.get("run"):
        return False
    goal, done = _run_words(project)
    was = guided._goal_text(run.get("goal") or "", run.get("done_when") or "")
    db.query(ChatGoal).filter(ChatGoal.session_id == run["session_id"], ChatGoal.text == was).update(
        {"text": guided._goal_text(goal, done)}, synchronize_session="fetch")
    state["run"] = {"id": run["id"], "session_id": run["session_id"], "goal": goal, "done_when": done,
                    "started_at": str(run.get("started_at") or now).replace(" ", "T") + "Z"}
    project.state = json.dumps(state)
    if project.kind in guided.START_KINDS:
        _keep_plan(db, run, project.name or "Review", now)
    return True


def _at(value: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def _came_back(db, rows: List[Dict[str, Any]]) -> set:
    """Chats whose goal is open though it started before their run was ended here: a restore brought it back.
    A run the project keeps already is a present-day one."""
    from core.database import ChatGoal, Project
    kept = {(loads_or(state, {}).get("run") or {}).get("session_id") for (state,) in db.query(Project.state)}
    ended = {r["session_id"]: _at(r.get("ended_at")) for r in rows if r.get("ended_at") and r["session_id"] not in kept}
    goals = db.query(ChatGoal.session_id, ChatGoal.started_at).filter(ChatGoal.status == "active").all()
    return {sid for sid, at in goals if ended.get(sid) and at and at < ended[sid]}


def convert(*, restored: bool = False) -> int:
    """Number of runs ended or carried over (0: nothing left to do)."""
    from core.database import SessionLocal, UserQuestion, utcnow_naive
    now = utcnow_naive()
    with SessionLocal() as db:
        runs = _rows(db, RUNS)
        if not runs:
            return 0
        workers = _rows(db, WORKERS)
        back = _came_back(db, runs + workers) if restored else set()
        live = {r["id"] for r in runs if r["status"] in LIVE_RUN or r["session_id"] in back}
        newest: Dict[str, Dict[str, Any]] = {}
        for r in sorted(runs, key=lambda r: (r["id"] in live, str(r.get("started_at") or ""))):
            if r.get("project_id"):
                newest[r["project_id"]] = r
        kept = [r for r in newest.values() if _keep_run(db, r, now)]
        waiting = {r["session_id"]: r for r in kept if r["id"] in live and r.get("phase") in AWAITING
                   and loads_or(r.get("brief"), {})}
        reasons = {w["session_id"]: C.LEAD_CHATS_ENDED for w in workers
                   if w["lead_id"] in live or w["status"] in LIVE_WORKER or w["session_id"] in back}
        for r in runs:
            if r["id"] in live:
                reasons[r["session_id"]] = C.LEAD_RUNS_ENDED if r in kept else C.LEAD_CHATS_ENDED
                if r not in kept:
                    _keep_note(db, r, now)
        _end_work(db, reasons, waiting, now)
        _words(db, runs, workers)
        db.query(UserQuestion).filter(UserQuestion.asker.in_(("lead", "worker"))).update(
            {"asker": "agent", "asker_label": None}, synchronize_session=False)
        db.execute(text(f"UPDATE {RUNS} SET status='stopped', reason=:why, ended_at=:now WHERE status IN ('active', 'limit')"),
                   {"why": C.LEAD_CHATS_ENDED, "now": now})
        if workers:
            marks = ", ".join(f"'{s}'" for s in LIVE_WORKER)
            db.execute(text(f"UPDATE {WORKERS} SET status='stopped', ended_at=:now WHERE status IN ({marks})"), {"now": now})
        db.commit()
    if live or kept:
        logger.warning("Lead chats are normal chats now: %d open run(s) ended, %d chat(s) quiet, %d review run(s) kept",
                       len(live), len(reasons), len(kept))
    return len(live) + len(kept)
