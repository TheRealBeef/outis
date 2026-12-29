"""Guided runs: a wiki / list review or a wiki Restructure as a normal chat of its project.

A run = one chat with a goal, a plan that waits for the user's Start (src/plans/brief.py) and helpers. The project
keeps only which chat it is (``projects.state["run"]`` = ``{id, session_id, goal, done_when, started_at}``); its
status is the chat's goal, its phase the plan: scoping (no plan yet: changes are refused, src/plans/start_gate.py),
awaiting_start, working. A review the user walks alone has no plan and no scoping.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core.jsonutil import loads_or
from src import constants as C

logger = logging.getLogger(__name__)

SCOPING, AWAITING, WORKING = "scoping", "awaiting_start", "working"
ACTIVE, DONE, STOPPED = "active", "done", "stopped"
ROUND_DONE = ("answered", "dismissed")
BY_USER = ("you stopped it", "you pressed Stop")
START_KINDS = frozenset(C.REVIEW_PROJECT_KIND_SET - C.REVIEW_SELF_WALK_KINDS) | {C.PROJECT_KIND_WIKI_STRUCTURE}
KINDS = START_KINDS | C.REVIEW_SELF_WALK_KINDS

START_TEXT = "Start: go ahead with the plan."
REVIEW_START_TEXT = "Start: go ahead with the plan and walk it with me."
CHANGE_TEXT = "Change the plan before I start it:\n"


class RunError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _now() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z"


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _none(owner: Any) -> Optional[str]:
    return owner or None


# ── which chat ────────────────────────────────────────────────────────────

def _record(row) -> Dict[str, Any]:
    got = loads_or(getattr(row, "state", None), {}).get("run")
    return got if isinstance(got, dict) and got.get("session_id") else {}


def _facts(db, row) -> Optional[Dict[str, Any]]:
    """The project's run with its live status and phase; None = never had one (or its chat is gone)."""
    from core.database import ChatGoal, Session as DbSession
    rec = _record(row)
    if not rec or db.query(DbSession.id).filter(DbSession.id == rec["session_id"]).first() is None:
        return None
    goal = (db.query(ChatGoal).filter(ChatGoal.session_id == rec["session_id"])
            .order_by((ChatGoal.status == ACTIVE).desc(), ChatGoal.started_at.desc()).first())
    status = STOPPED if goal is None else ACTIVE if goal.status == ACTIVE else DONE if goal.status == "met" else STOPPED
    ended = goal.ended_at.isoformat() + "Z" if goal is not None and goal.ended_at and status != ACTIVE else None
    shown = shown_texts(row.kind or "", loads_or(row.slice, None))
    return {**rec, "shown_goal": shown[0], "shown_done": shown[1], "project_id": row.id, "owner": row.owner or "", "kind": row.kind or "", "status": status,
            "reason": (goal.reason or "") if goal is not None and status != ACTIVE else "", "ended_at": ended,
            "turns": int(goal.turns or 0) if goal is not None else 0}


def shown_texts(kind: str, sl: Any) -> tuple:
    """(goal, done when) of a run in the user's words; the run's own ``goal`` / ``done_when`` are for the model."""
    from src.projects import review_lists
    return C.WIKI_STRUCTURE_SHOWN if kind == C.PROJECT_KIND_WIKI_STRUCTURE else review_lists.shown(sl if isinstance(sl, dict) else {})


def shown_goal(session_id: str, text: str) -> str:
    """User words of the chat's goal ``text`` when it is its run's own goal, else ''."""
    run = of_chat(session_id)
    return run["shown_goal"] if run and text == _goal_text(run.get("goal") or "", run.get("done_when") or "") else ""


def latest(owner: Any, pid: str) -> Optional[Dict[str, Any]]:
    """The project's newest run, or None."""
    from core.database import Project
    db = _db()
    try:
        row = db.get(Project, pid)
        if row is None or (row.owner or "") != (owner or ""):
            return None
        return _facts(db, row)
    finally:
        db.close()


def active(owner: Any, pid: str) -> Optional[Dict[str, Any]]:
    run = latest(owner, pid)
    return run if run and run["status"] == ACTIVE else None


def of_chat(session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """The run this chat is, active or ended; None for any other chat."""
    from core.database import Project, ProjectChat
    if not session_id:
        return None
    db = _db()
    try:
        row = (db.query(Project).join(ProjectChat, ProjectChat.project_id == Project.id)
               .filter(ProjectChat.session_id == str(session_id), Project.kind.in_(tuple(KINDS))).first())
        if row is None or _record(row).get("session_id") != str(session_id):
            return None
        return _facts(db, row)
    finally:
        db.close()


def live(session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    run = of_chat(session_id)
    return run if run and run["status"] == ACTIVE else None


def phase(run: Dict[str, Any]) -> str:
    from src.plans import brief
    if run["kind"] not in START_KINDS:
        return WORKING
    cur = brief.current(run["session_id"])
    if cur is None:
        return SCOPING
    return AWAITING if cur["status"] == brief.WAITING else WORKING


def scoping(session_id: Optional[str]) -> bool:
    """An active run whose plan has not been written yet."""
    run = live(session_id)
    return bool(run) and phase(run) == SCOPING


def next_before_start(session_id: Optional[str]) -> str:
    return ("The question round is done: propose_plan now." if round_done(session_id)
            else "Read, then ask one question round (ask_user), then propose_plan.")


def brief_kind(session_id: Optional[str]) -> str:
    """What the run's plan must carry: "proposal" | "slice" | "" (no run, or one without a Start)."""
    run = live(session_id)
    if not run or run["kind"] not in START_KINDS:
        return ""
    return "proposal" if run["kind"] == C.PROJECT_KIND_WIKI_STRUCTURE else "slice"


def of_wiki_slice(session_id: Optional[str]) -> bool:
    return (live(session_id) or {}).get("kind") == C.PROJECT_KIND_WIKI_REVIEW


def shown_texts_of(session_id: Optional[str]) -> tuple:
    """(goal, done when) of the chat's run in the user's words, ('', '') for any other chat."""
    run = of_chat(session_id) or {}
    return run.get("shown_goal") or "", run.get("shown_done") or ""


def paused(run: Dict[str, Any]) -> bool:
    from src.agent import autonomy
    return bool(autonomy.state(run["session_id"])["paused"])


# ── questions ─────────────────────────────────────────────────────────────

def _cards(run: Dict[str, Any]) -> List[Dict[str, Any]]:
    from src.questions import store as questions
    return [c for c in questions.run_cards(run["id"]) if c.get("scoping")]


def round_cards(session_id: Optional[str]) -> List[Dict[str, Any]]:
    """Cards Start waits for: a run's scoping rounds, else the chat's open blocking questions."""
    run = of_chat(session_id)
    if run:
        return _cards(run)
    from src.questions import store as questions
    return [c for c in questions.open_cards(session_id=session_id, any_owner=True) if c.get("blocking")] \
        if session_id else []


def round_done(session_id: Optional[str]) -> bool:
    """The user answered or skipped one question round (needed before the plan)."""
    return any(c.get("status") in ROUND_DONE for c in round_cards(session_id))


def questions_of(run: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The project's question cards; of the open ones those that wait for the user now."""
    from src.questions import store as questions
    return questions.asked_now([c for c in questions.cards(project_id=run["project_id"], scope="project", any_owner=True)
                                if c.get("run_id") in (run["id"], None)])


def close_scoping(session_id: str) -> None:
    """The plan settles the questions still open."""
    run = of_chat(session_id)
    if run:
        from src.questions import store as questions
        questions.close([c["id"] for c in _cards(run) if c.get("status") == "open" and c.get("scoping")],
                        "settled by the plan")


# ── start of a run ────────────────────────────────────────────────────────

def how_to(run: Dict[str, Any]) -> str:
    """Working instructions of the run's present phase, for the agent (``manage_review guide``)."""
    from src.projects import guided_texts as texts
    where = phase(run)
    if where == WORKING:
        return texts.text(run["kind"], texts.WORK)
    asked = where == AWAITING or round_done(run["session_id"])
    return texts.text(run["kind"], texts.PLAN if asked else texts.ASK)


def _goal_text(goal_text: str, done: str) -> str:
    return goal_text + (f"\nDone when: {done}" if done else "")


async def begin(owner: Any, pid: str, *, goal: str, done_when: str = "", wait: bool = False) -> Dict[str, Any]:
    """New run: a chat in the project with the goal; its first turn starts now. ``wait``: nothing to scope (a review
    the user walks alone), so it sleeps until the first answer."""
    from src.agent import goals
    from src.projects import store as projects
    try:
        project = await asyncio.to_thread(projects.get, owner, pid, detail=False)
    except projects.ProjectError as exc:
        raise RunError(str(exc), getattr(exc, "status", 404))
    if project.get("status") != projects.ACTIVE:
        raise RunError(projects.closed_text(project.get("status")), 409)
    if await asyncio.to_thread(active, owner, pid):
        raise RunError("This review runs already: go on in its chat, or stop it first.", 409)
    sid = await asyncio.to_thread(new_chat, owner, project["name"], pid)
    rec = {"id": "rr-" + uuid.uuid4().hex[:10], "session_id": sid, "goal": goal, "done_when": done_when,
           "started_at": _now()}
    await asyncio.to_thread(projects._state_update, pid, {"run": rec})
    await asyncio.to_thread(goals.start, sid, owner, _goal_text(goal, done_when))
    run = await asyncio.to_thread(latest, owner, pid)
    await asyncio.to_thread(_say, sid, f"{run['shown_goal']}\n\nDone when: {run['shown_done']}", {"guided_run": rec["id"]})
    _ping(owner, pid)
    if not wait:
        wake(sid, owner, f"The user started this run. The goal in full: {_goal_text(goal, done_when)}\n" + how_to(run),
             request={"mode": "agent"})
    return await asyncio.to_thread(latest, owner, pid)


def new_chat(owner: Any, name: str, pid: str) -> str:
    """Agent chat in the project with the default chat model (none set: the project's newest chat's)."""
    from core.models import get_session_manager_instance
    from src.projects import store as projects
    from src.tools.impl import session_tools
    sm = get_session_manager_instance()
    if sm is None:
        raise RunError("The chat store is not ready.", 503)
    source, runtime = None, session_tools._default_chat_runtime(_none(owner))
    if runtime is None:
        source = _newest_chat(sm, owner, pid)
        if source is None:
            raise RunError("No default chat model is set (Settings > Roles > Main).", 409)
        runtime = (str(source.endpoint_url or ""), str(source.model), dict(getattr(source, "headers", None) or {}),
                   getattr(source, "endpoint_id", None))
    url, model, headers, endpoint_id = runtime
    sid = uuid.uuid4().hex[:8]
    sm.create_session(session_id=sid, name=name[:80] or "Review", endpoint_url=url, model=model, owner=_none(owner),
                      headers=headers, endpoint_id=endpoint_id)
    if source is not None:
        session_tools._copy_session_settings(sm, sid, source)
    _agent_mode(sm, sid)
    projects.add_chat(_none(owner), pid, sid)
    return sid


def _newest_chat(sm, owner: Any, pid: str):
    from src.projects import store as projects
    rows = [c for c in projects.chats(_none(owner), pid) if not c.get("trashed")]
    for c in sorted(rows, key=lambda c: c.get("last_message_at") or "", reverse=True):
        sess = sm.get_session(c["id"])
        if sess is not None and str(getattr(sess, "model", "") or ""):
            return sess
    return None


def _agent_mode(sm, session_id: str) -> None:
    from core.database import Session as DbSession
    db = _db()
    try:
        row = db.query(DbSession).filter(DbSession.id == session_id).first()
        if row is not None:
            row.mode = "agent"
            db.commit()
    finally:
        db.close()
    mem = sm.sessions.get(session_id)
    if mem is not None:
        mem.mode = "agent"


def _say(session_id: str, text: str, meta: Optional[dict] = None) -> bool:
    from src.questions.store import _save_message
    return _save_message(session_id, text, meta or {})


def wake(session_id: str, owner: Any, note: str, *, request: Any = None) -> Optional[str]:
    """One turn now; a running turn reads the new message at its next step instead."""
    from src.agent import autonomy, runs as agent_runs, wakeups
    if agent_runs.is_active(session_id):
        return None
    authority = None
    if request is None:
        request, authority = autonomy.last_sealed(session_id)
    wid = wakeups.add_server(session_id, owner, kind="turn_end", origin=C.GUIDED_RUN_ORIGIN, note=note, request=request,
                             authority=authority)
    wakeups.fire_turn_end(session_id, turn_id=None)
    return wid


def _ping(owner: Any, pid: str) -> None:
    from src.projects import events
    events.publish(owner, pid, "run")


# ── the user's actions ────────────────────────────────────────────────────

def _own(owner: Any, pid: str, *, live: bool = False) -> Dict[str, Any]:
    run = latest(owner, pid)
    if run is None:
        raise RunError("This project has no review run.", 404)
    if live and run["status"] != ACTIVE:
        raise RunError("The run has ended; Restart it first.", 409)
    return run


def tell(owner: Any, pid: str, text: str, meta: Optional[Dict[str, Any]] = None, *,
         note: str = "The user wrote to you from the project page: answer and act on it.") -> str:
    """The user's words reach the run's chat (its running turn's next step, else a new turn)."""
    from src.questions import store as questions
    text = str(text or "").strip()[:C.BRIEF_TEXT_MAX_CHARS * 4]
    if not text:
        raise RunError("Write the message first.")
    run = _own(owner, pid, live=True)
    return questions.deliver_to_chat(owner, run["session_id"], text, {"guided_run": run["id"], **(meta or {})},
                                     note)


def reopen(session_id: Optional[str], owner: Any) -> bool:
    """An ended run whose plan still waits for Start goes on (the user pressed Start or Change). True = it did."""
    from src.agent import autonomy, goals
    from src.projects import store as projects
    run = of_chat(session_id)
    if run is None or run["status"] == ACTIVE or run["kind"] not in START_KINDS or phase(run) != AWAITING:
        return False
    status = projects.get(owner, run["project_id"], detail=False).get("status")
    if status != projects.ACTIVE:
        raise RunError(projects.closed_text(status), 409)
    autonomy.resume(session_id, owner)
    goals.start(session_id, owner, _goal_text(run.get("goal") or "", run.get("done_when") or ""))
    return True


def _waiting(owner: Any, pid: str) -> Dict[str, Any]:
    """The run whose plan the user starts or changes, open again when it had ended."""
    reopen(_own(owner, pid)["session_id"], owner)
    return _own(owner, pid, live=True)


def start(owner: Any, pid: str) -> Dict[str, Any]:
    """The user's Start on the run's plan."""
    from src.plans import brief, store as plans
    run = _waiting(owner, pid)
    cur = brief.current(run["session_id"])
    if cur is None or cur["status"] != brief.WAITING:
        raise RunError("Nothing waits for Start: the plan isn't written yet, or it has started.", 409)
    try:
        plans.approve(_none(owner), cur["plan_id"], by="user")
    except plans.PlanError as exc:
        raise RunError(str(exc), 409)
    tell(owner, pid, START_TEXT if run["kind"] == C.PROJECT_KIND_WIKI_STRUCTURE else REVIEW_START_TEXT,
         note="The user pressed Start: carry out the plan.\n" + how_to(run))
    _ping(owner, pid)
    return run


def change(owner: Any, pid: str, message: Any, exclude: Any = None) -> Dict[str, Any]:
    """Change request on the waiting plan: the user's words and / or left-out rows; Start still waits."""
    from src.plans import brief
    from src.vault import proposal_tree
    text = str(message or "").strip()[:C.BRIEF_TEXT_MAX_CHARS * 2]
    left_out = proposal_tree.exclusions(exclude)
    if left_out:
        text = (text + "\n\n" if text else "") + "Leave these out of the plan:\n" + "\n".join(
            proposal_tree.exclusion_lines(left_out))
    if not text:
        raise RunError("Say what to change first.")
    run = _waiting(owner, pid)
    if not brief.mark_pending(run["session_id"], "change", message or text):
        raise RunError("Nothing waits for Start; write in the chat instead.", 409)
    part = "proposal" if run["kind"] == C.PROJECT_KIND_WIKI_STRUCTURE else "slice"
    tell(owner, pid, CHANGE_TEXT + text,
         note=f"The user asks for a change to the plan before Start: revise it with propose_plan ({part}), then end the turn.")
    _ping(owner, pid)
    return run


def pause(owner: Any, pid: str) -> Dict[str, Any]:
    from src.agent import autonomy
    run = _own(owner, pid, live=True)
    autonomy.pause_goal(run["session_id"], owner)
    _ping(owner, pid)
    return run


def resume(owner: Any, pid: str) -> Dict[str, Any]:
    from src.agent import autonomy
    run = _own(owner, pid, live=True)
    out = autonomy.resume_after_restart(run["session_id"], owner)
    if out.get("error"):
        raise RunError(out["error"], int(out.get("status") or 409))
    _ping(owner, pid)
    return run


def stop(owner: Any, pid: str) -> Dict[str, Any]:
    """The run ends (its running turn and helpers too); its plan, questions and walk stay for Restart."""
    from src.agent import autonomy, runs as agent_runs
    run = _own(owner, pid)
    sid = run["session_id"]
    if run["status"] == ACTIVE or _at_work(sid):
        autonomy.stop_chat(sid, owner, by="user", reason="you stopped it")
        rid = agent_runs.get_run_id(sid)
        if rid:
            agent_runs.stop(sid, rid)
        _ping(owner, pid)
    return run


def go_on(owner: Any, pid: str, run: Optional[Dict[str, Any]]) -> str:
    """The button that starts such a run was pressed again: what became of the present one, '' = it is finished (or
    there is none) and a new one is due. An unfinished run is never replaced."""
    if run is None or run["status"] == DONE:
        return ""
    if run["status"] == ACTIVE:
        if not paused(run):
            return "opened"
        resume(owner, pid)
        return "resumed"
    if phase(run) == AWAITING:
        return "opened"
    restart(owner, pid)
    return "resumed"


def restart(owner: Any, pid: str, message: Any = "") -> Dict[str, Any]:
    """An ended run goes on in its chat: same goal, plan, answers and walk."""
    from src.agent import autonomy, goals
    from src.projects import store as projects
    run = _own(owner, pid)
    if run["status"] == ACTIVE:
        raise RunError("This run is still open; resume it or write in its chat.", 409)
    status = projects.get(owner, pid, detail=False).get("status")
    if status != projects.ACTIVE:
        raise RunError(projects.closed_text(status), 409)
    sid, text = run["session_id"], str(message or "").strip()[:C.BRIEF_TEXT_MAX_CHARS * 2]
    autonomy.resume(sid, owner)
    goals.start(sid, owner, _goal_text(run.get("goal") or "", run.get("done_when") or ""))
    if text:
        _say(sid, text, {"guided_run": run["id"]})
    wake(sid, owner, "The user started this run again: same goal, plan and answers."
         + (" Their message above says what to do now." if text else " Pick up where it left off.")
         + (" The goal was met before: claim it again only with new evidence." if run["status"] == DONE else "")
         + "\n" + how_to(run))
    _ping(owner, pid)
    return run


# ── turn end ──────────────────────────────────────────────────────────────

def _walk(run: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from src.projects import review_walk
    if run["kind"] not in C.REVIEW_PROJECT_KIND_SET:
        return None
    return review_walk.load(run["owner"], run["project_id"])


def sleeps(session_id: Optional[str]) -> bool:
    """No goal turn follows: a plan waits for Start, the user is walking, or a question of the run waits for them."""
    from src.plans import brief
    from src.questions import store as questions
    if brief.waits(session_id):
        return True
    run = live(session_id)
    if run is None:
        return False
    walk = _walk(run)
    if walk and walk["active"] and not walk["paused"] and phase(run) == WORKING:
        return True
    return bool(questions.waiting(run_id=run["id"], any_owner=True))


def close_walked(session_id: Optional[str], *, turn_ended: bool = False) -> bool:
    """End a review the user walked alone once they reached its end and every answer is carried out. True = ended."""
    from src.agent import goals, runs as agent_runs
    from src.projects import review_lists
    from src.questions import store as questions
    run = live(session_id)
    if run is None or run["kind"] not in C.REVIEW_SELF_WALK_KINDS or (not turn_ended and agent_runs.is_active(session_id)):
        return False
    walk = _walk(run)
    if (not walk or not walk.get("done") or not review_lists.self_walk(walk.get("list"))
            or questions.cards(run_id=run["id"], status=("open",), any_owner=True, limit=1)):
        return False
    goals.finish(session_id, run["owner"], "met", "You reached the end of the review.", by="user", notice=False)
    return True


def on_goal_end(session_id: str) -> None:
    """The chat's goal ended: the run's open questions close (a stopped scoping round is asked again)."""
    run = of_chat(session_id)
    if run is None:
        return
    from src.questions import store as questions
    questions.close_run(run["id"])
    _ping(run["owner"], run["project_id"])


def status_line(session_id: Optional[str]) -> str:
    """Run state in the chat's [Background] note; '' for any other chat."""
    run = live(session_id)
    if run is None:
        return ""
    where = phase(run)
    text = {SCOPING: next_before_start(session_id) + " Changes are refused until the user's Start",
            AWAITING: "The plan waits for the user's Start; end the turn. A change request or answers: revise it with "
                      "propose_plan, or say why it stands",
            WORKING: "The plan is started" if run["kind"] in START_KINDS else "The user walks this review"}[where]
    walk = _walk(run)
    if walk and where == WORKING:
        from src.projects import review_walk
        note = review_walk.note_text(review_walk._fresh_paths(run["owner"], walk))
        text += ". " + note if note else ""
    return text + ". How to work now: manage_review guide."


# ── views ─────────────────────────────────────────────────────────────────

def _at_work(session_id: str) -> bool:
    """A turn or a helper of the chat is under way."""
    from src.agent import runs as agent_runs, subagents
    return agent_runs.is_active(session_id) or bool(subagents.list_for_chat(session_id, live_only=True))


def _control(run: Dict[str, Any], where: str, waiting: List[Dict[str, Any]]) -> Dict[str, Any]:
    """{state, reason, label, detail, action {kind, label, question?}, secondary, can_stop, since}."""
    from src.agent import autonomy, runs as agent_runs, subagents
    sid = run["session_id"]

    def out(state: str, reason: str = "", *, detail: str = "", action: str = "", **extra: Any) -> Dict[str, Any]:
        act = {"kind": action, "label": C.GUIDED_ACTION_LABELS[action], **extra} if action else None
        return {"state": state, "reason": reason, "label": C.GUIDED_CONTROL_LABELS[f"{state}:{reason}" if reason else state],
                "detail": detail, "action": act, "secondary": [], "can_stop": run["status"] == ACTIVE or _at_work(sid),
                "since": run.get("ended_at")}
    if run["status"] != ACTIVE:
        if _at_work(sid):
            return out("running", detail="The run is over; what it started still works.")
        why = run["reason"] if run["status"] == STOPPED and run["reason"] not in BY_USER else ""
        return out("ended", "goal_met" if run["status"] == DONE else "server" if why else "stopped", detail=why[:200], action="restart")
    st = autonomy.state(sid)
    if st["paused"]:
        pause = autonomy.pause_view(st) or {}
        kind = pause.get("kind") if pause.get("kind") in C.PAUSE_HEADS else "restart"
        return out("paused", kind, detail=pause.get("detail") or "", action="resume")
    if agent_runs.is_active(sid):
        return out("running", action="pause")
    q = next((c for c in waiting if c.get("status") == "open"), None)
    if q:
        return out("waiting", "question", detail=str(q.get("title") or "")[:160], action="answer", question=str(q["id"]),
                   tab="review" if q.get("source") == "walk" else "work")
    if where == AWAITING:
        return out("waiting", "start", detail="The plan waits for your Start.", action="start")
    live = [h for h in subagents.list_for_chat(sid, live_only=True) if h["status"] in subagents.WORKING]
    return out("sleeping", detail="Waiting for its helpers." if live else "", action="pause")


def view(owner: Any, pid: str) -> Optional[Dict[str, Any]]:
    """The run for the review and Restructure screens: phase, brief with its table, Start state, questions, walk."""
    from src.agent import subagents
    from src.plans import brief
    from src.projects import review_slice, review_walk
    run = latest(owner, pid)
    if run is None:
        return None
    sid, where = run["session_id"], phase(run)
    cur = brief.current(sid)
    b = {**cur["brief"], "goal": cur["brief"].get("goal") or cur["goal"], "risks": cur["risks"]} if cur else None
    waiting = questions_of(run)
    rounds = _cards(run)
    ready: Dict[str, Any] = {"ready": False, "block": ""}
    if where == AWAITING:
        block = _block(sid)
        ready = {"ready": not block, "block": block}
        ready.update({k: b[k] for k in ("pending", "kept") if isinstance(b.get(k), dict)})
    walk = _walk(run)
    return {"id": run["id"], "project_id": pid, "project_kind": run["kind"], "session_id": sid,
            "goal": run["shown_goal"], "done_when": run["shown_done"], "status": run["status"],
            "reason": run["reason"], "started_at": run.get("started_at"), "ended_at": run["ended_at"],
            "phase": where, "needs_start": where == AWAITING, "start": ready, "brief": b,
            "plan_id": cur["plan_id"] if cur else None, "waiting": waiting,
            "questions_answered": sum(1 for c in rounds if c.get("status") in ROUND_DONE),
            "round": max((int(c.get("round") or 1) for c in rounds), default=0),
            "review_slice": review_slice.slice_for_project(run["owner"], pid),
            "review_walk": review_walk.view_of(review_walk._fresh_paths(run["owner"], walk), run["owner"]) if walk else None,
            "control": _control(run, where, waiting), "turns": run["turns"],
            "helpers": subagents.list_for_chat(sid, limit=C.GUIDED_HELPERS_SHOWN)}


def _block(session_id: str) -> str:
    from core.database import ChatPlan
    from src.plans import brief
    db = _db()
    try:
        row = (db.query(ChatPlan).filter(ChatPlan.session_id == session_id, ChatPlan.brief.isnot(None),
                                         ChatPlan.status == brief.WAITING)
               .order_by(ChatPlan.updated_at.desc()).first())
        return brief.start_block(row) if row is not None else ""
    finally:
        db.close()


def tree(owner: Any, pid: str) -> Dict[str, Any]:
    """Resulting wiki tree of the plan's table over the wiki now; ``{}`` without one."""
    from src.plans import brief
    from src.vault import structure
    run = _own(owner, pid)
    b = (brief.current(run["session_id"]) or {}).get("brief") or {}
    prop = brief.table(b)
    if not prop:
        return {}
    review = not b.get("proposal")
    if review and not any(prop.get(k) for k in brief.CHANGE_KEYS):
        return {}
    out = structure.proposal_tree(run["owner"] or None, {k: prop.get(k) or [] for k in brief.TABLE_KEYS}, unplaced=not review)
    out.update(revision=int(b.get("revision") or 1), review=review, why=str(prop.get("why") or ""))
    return out
