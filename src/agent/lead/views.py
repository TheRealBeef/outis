"""Project lead: run / worker views, activity, chat roles, plan trees, goal limits."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from core.jsonutil import loads_or
from src.agent import lead as _lead
from .state import (
    AWAITING,
    LIVE,
    RESCOPING,
    SCOPING,
    WORKING,
    _active_run_for_lead_chat,
    _chat_names,
    _chats_used,
    _ids_of,
    _iso,
    _limits,
    _numbers,
    _owner,
    _plan_order,
    _run_row,
    _short,
    _turns_used,
    _utcnow,
    _workers,
)

logger = logging.getLogger(__name__)


def _mode_label(mode: Any) -> str:
    from src.constants import INHERITED_MODE_LABELS
    return INHERITED_MODE_LABELS.get(str(mode or ""), "")


def _worker_view(w, *, names: Optional[Dict[str, str]] = None, full: bool = False,
                 order: Optional[List[str]] = None) -> Dict[str, Any]:
    try:
        from src.agent import runs as agent_runs
        busy = agent_runs.is_active(w.session_id)
    except Exception:
        busy = False
    out = {"id": w.id, "number": int(w.number or 0), "label": f"W{int(w.number or 0)}", "name": w.name or "",
           "step_ids": _ids_of(w), "reason": w.reason or "", "status": w.status, "goal": w.goal or "", "check": w.check or "",
           "persona": w.persona or "", "session_id": w.session_id,
           "chat": (names or {}).get(w.session_id, ""), "last_line": w.last_line or "",
           "turn_running": bool(busy), "started_at": _iso(w.started_at), "ended_at": _iso(w.ended_at),
           "created_at": _iso(w.created_at), "has_result": bool(w.result), "outside": bool(w.outside),
           "updated_at": _iso(getattr(w, "updated_at", None)), "read_only": bool(getattr(w, "read_only", False)),
           "mode": getattr(w, "mode", None) or "", "mode_label": _mode_label(getattr(w, "mode", None)),
           "result_line": _tail(next((ln.strip() for ln in reversed(str(w.result or "").splitlines()) if ln.strip()), ""), 200),
           "waiting_lead": bool(getattr(w, "waiting_lead", None)) and w.status in LIVE,
           "activity": turn_activity(w.session_id) if busy and w.status in LIVE else None}
    nums = _numbers(order, out["step_ids"]) if order is not None else []
    out["steps"], out["step"] = nums, (nums[0] if nums else None)
    if full:
        out["result"] = w.result or ""
        out["brief"] = w.brief or ""
    return out


def _run_view(db, row, *, workers: bool = True) -> Dict[str, Any]:
    lim = _limits(row)
    ws = _workers(db, row.id) if workers else []
    names = _chat_names(db, [row.session_id] + [w.session_id for w in ws])
    order = _plan_order(row.owner, row.session_id) if ws else []
    return {"id": row.id, "kind": row.kind, "project_id": row.project_id, "session_id": row.session_id,
            "chat": names.get(row.session_id, ""), "goal": row.goal or "", "done_when": row.done_when or "",
            "status": row.status, "reason": row.reason or "", "limits": lim,
            "used": {"turns": _turns_used(db, row), "chats": _chats_used(row, ws),
                     "hours": round(_lead.hours_used(row), 2), "walk_turns": int(row.walk_turns or 0)},
            "started_at": _iso(row.started_at), "ended_at": _iso(row.ended_at),
            "waiting": run_questions(db, row),
            "last_report": loads_or(row.last_report, {}) or None,
            "phase": _phase(row), "brief": loads_or(row.brief, {}) or None,
            "project_kind": _project_kind(db, row.project_id), "needs_start": _phase(row) == AWAITING,
            "review_slice": _review_slice(db, row), "review_walk": _walk_view(db, row),
            "questions_answered": rounds_answered(row),
            "start": start_state(row), "round": current_round(row), "activity": lead_activity(row),
            "approvals": run_approvals(row, ws, names),
            "control": _lead.run_control(db, row, ws if workers else None),
            "paused_at": _iso(row.paused_at) if row.status == "active" else None,
            "wait": _lead.wait_view(row),
            "workers": [_worker_view(w, names=names, order=order) for w in ws]}


def run_questions(db, row) -> List[Dict[str, Any]]:
    """The run's question cards (src/questions/): the project's (its member chats' too); a walk card while its page
    is current."""
    from src.questions import store as questions
    page = None
    if _is_review(db, row):
        cur = (_walk_view(db, row) or {}).get("current")
        page = cur.get("path") if isinstance(cur, dict) else None
    cards = questions.cards(project_id=row.project_id, scope="project", any_owner=True) if row.project_id \
        else questions.run_cards(row.id)
    return [c for c in cards if c.get("run_id") in (row.id, None) and questions.mirrored(c, page)]


def turn_activity(session_id: str) -> Optional[Dict[str, Any]]:
    """A chat's running turn: {running, seconds, calls, what?, done?}; None when no turn runs."""
    try:
        from src.agent import runs as agent_runs
        now = agent_runs.activity(session_id)
    except Exception:
        now = None
    if now is None:
        return None
    out = {"running": True, "seconds": now["seconds"], "calls": now.get("calls", 0)}
    if now.get("tool"):
        try:
            from src.tools.describe import describe_call
            what = describe_call(now["tool"], now.get("args") or "").get("asked") or ""
        except Exception:
            what = ""
        out.update(what=_short(what or now["tool"], 160), done=bool(now.get("done")))
    return out


def _turn_error(session_id: str) -> str:
    """The chat's last turn ended in an error with no answer: its reason, else ''."""
    try:
        from core.database import ChatMessage, SessionLocal
        with SessionLocal() as db:
            row = (db.query(ChatMessage.role, ChatMessage.meta_data).filter(ChatMessage.session_id == session_id)
                   .order_by(ChatMessage.timestamp.desc()).first())
    except Exception:
        return ""
    if row is None or row[0] != "user":
        return ""
    meta = loads_or(row[1], {})
    if not isinstance(meta, dict) or meta.get("turn_end") != "error":
        return ""
    return _short(meta.get("turn_end_error") or "the model call failed", 240)


def _next_wake(session_id: str) -> Optional[Dict[str, Any]]:
    """Soonest waiting wakeup of the chat: {at, why}, else None."""
    try:
        from src.agent import wakeups
        rows = [w for w in wakeups.list_for_chat(session_id) if w.get("due_at")]
    except Exception:
        return None
    if not rows:
        return None
    w = min(rows, key=lambda r: r["due_at"])
    return {"at": w["due_at"], "why": w.get("reason") or w.get("note") or ""}


def run_approvals(row, ws: list, names: Dict[str, str]) -> List[Dict[str, Any]]:
    """Approval cards waiting in the lead chat or a worker chat of an active run [{id, session_id, chat, tool,
    who}] (oldest first); the Overview says the run waits on them."""
    if row.status != "active":
        return []
    chats = {row.session_id: "The lead"}
    for w in ws:
        if w.session_id:
            chats[w.session_id] = str(getattr(w, "name", "") or f"Worker {getattr(w, 'number', '')}").strip()
    try:
        from src.tools.approvals import tool_approval_store
        pending = tool_approval_store.pending_for(row.owner)
    except Exception:
        logger.debug("lead: pending approvals not read", exc_info=True)
        return []
    return [{"id": p.approval_id, "session_id": p.session_id, "chat": names.get(p.session_id, ""),
             "tool": p.tool_name, "who": chats[p.session_id]} for p in pending if p.session_id in chats]


def lead_activity(row) -> Optional[Dict[str, Any]]:
    """The lead's live turn, any phase: {running, seconds?, calls?, what?, done?}; between turns {running: False,
    error?, next?} when its last turn failed (error text, the retry's time). None once the run ended."""
    if row.status != "active":
        return None
    now = turn_activity(row.session_id)
    if now:
        return now
    out: Dict[str, Any] = {"running": False}
    err = _turn_error(row.session_id)
    if err:
        out["error"] = err
        nxt = _next_wake(row.session_id)
        if nxt:
            out["next"] = nxt
    return out


def _review_slice(db, row) -> Optional[Dict[str, Any]]:
    """A review project's slice {list?, kind, value, name}, else None."""
    if not _is_review(db, row):
        return None
    from core.database import Project
    p = db.get(Project, row.project_id)
    value = loads_or(getattr(p, "slice", None), {}) if p is not None else None
    return value or None


def _walk(db, row) -> Optional[Dict[str, Any]]:
    """A review project's walk state (projects.review_walk), else None."""
    if not _is_review(db, row):
        return None
    from core.database import Project
    from src.projects import review_walk
    p = db.get(Project, row.project_id)
    return review_walk.parse_row(p) if p is not None else None


def _walk_view(db, row) -> Optional[Dict[str, Any]]:
    walk = _walk(db, row)
    if walk is None:
        return None
    from src.projects import review_walk
    return review_walk.view_of(review_walk._fresh_paths(row.owner, walk), row.owner or "")


def _phase(row) -> str:
    """scoping (until the first brief) | awaiting_start | working | rescoping; older runs = working."""
    return row.phase if row.phase in (SCOPING, RESCOPING, AWAITING) else WORKING


def _project_kind(db, project_id: Optional[str]) -> str:
    if not project_id:
        return ""
    from core.database import Project
    row = db.get(Project, project_id)
    return str(getattr(row, "kind", "") or "") if row is not None else ""


def _start_kinds() -> Tuple[str, ...]:
    """Project kinds whose lead waits for the user's Start on the brief."""
    from src.constants import PROJECT_KIND_WIKI_STRUCTURE, REVIEW_PROJECT_KINDS, REVIEW_SELF_WALK_KINDS
    return (PROJECT_KIND_WIKI_STRUCTURE, *(k for k in REVIEW_PROJECT_KINDS.values() if k not in REVIEW_SELF_WALK_KINDS))


def _is_review(db, row) -> bool:
    """Any review kind (wiki or a list review)."""
    from src.constants import REVIEW_PROJECT_KIND_SET
    return _project_kind(db, row.project_id) in REVIEW_PROJECT_KIND_SET


def walked_alone(db, row) -> bool:
    """A review the user walks alone (projects)."""
    from src.constants import REVIEW_SELF_WALK_KINDS
    return _project_kind(db, row.project_id) in REVIEW_SELF_WALK_KINDS


def needs_start(db, row) -> bool:
    return _project_kind(db, row.project_id) in _start_kinds()


def run_for_chat(session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Active run the chat leads, or None."""
    if not _lead.in_run(session_id):
        return None
    try:
        db = _lead._db()
        try:
            row = _active_run_for_lead_chat(db, session_id)
            return _run_view(db, row, workers=False) if row is not None else None
        finally:
            db.close()
    except Exception:
        logger.debug("lead run not read for %s", session_id, exc_info=True)
        return None


def is_lead_chat(session_id: Optional[str]) -> bool:
    return run_for_chat(session_id) is not None


def is_live_worker_chat(session_id: Optional[str]) -> bool:
    """A live worker (queued / running / blocked / checking) of an active run; a former worker chat is not."""
    if not _lead.in_run(session_id):
        return False
    try:
        db = _lead._db()
        try:
            w = _lead._worker_for_chat(db, session_id)
            if w is None or w.status not in LIVE:
                return False
            run = _run_row(db, w.lead_id)
            return run is not None and run.status == "active"
        finally:
            db.close()
    except Exception:
        logger.debug("worker check failed for %s", session_id, exc_info=True)
        return False


def lead_tool_absence(session_id: Optional[str]) -> str:
    """Why lead_workers doesn't apply in this chat, with the next step; "" = it applies. Reads the database, not
    the membership cache."""
    from core.database import LeadRun
    if not session_id:
        return "no chat: lead_workers works only in a project's lead chat or a worker chat of a running lead."
    try:
        db = _lead._db()
        try:
            if _active_run_for_lead_chat(db, session_id) is not None:
                return ""
            w = _lead._worker_for_chat(db, session_id)
            if w is not None:
                run = _run_row(db, w.lead_id)
                if run is not None and run.status == "active":
                    if w.status in LIVE:
                        return ""
                    return (f"this worker chat's work has ended ({w.status}); only the lead gives it more "
                            "(lead_workers steer from the lead's chat). Say what is left in your answer.")
                return "this worker chat's lead run has ended; " + _ended_next_step(run)
            last = (db.query(LeadRun).filter(LeadRun.session_id == str(session_id))
                    .order_by(LeadRun.started_at.desc()).first())
            if last is not None:
                return "this chat's lead run " + _ended_text(last) + "; " + _ended_next_step(last)
        finally:
            db.close()
    except Exception:
        logger.debug("lead_workers absence not read for %s", session_id, exc_info=True)
        return ""
    return ("no lead run for this chat: lead_workers works only in a project's lead chat (Hand off on the "
            "project Overview) or a worker chat of a running lead.")


def _ended_text(row) -> str:
    why = _short(getattr(row, "reason", "") or "", 160)
    if row.status == "stopped":
        return "was stopped" + (f" ({why})" if why else "")
    if row.status == "done":
        return "reached its goal"
    return f"ended ({row.status})"


def _ended_next_step(row) -> str:
    if row is None:
        return "hand off on the project Overview to start a new run."
    return "stop here and say what is left in your answer; the user can hand off again on the project Overview."


def worker_of(session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Worker row of the chat (any status) with its run id, or None."""
    if not session_id:
        return None
    try:
        db = _lead._db()
        try:
            w = _lead._worker_for_chat(db, session_id)
            if w is None:
                return None
            view = _worker_view(w, full=True)
            view["lead_id"] = w.lead_id
            return view
        finally:
            db.close()
    except Exception:
        logger.debug("worker not read for %s", session_id, exc_info=True)
        return None


def _project_runs_q(db, owner: Any, project_id: str):
    from core.database import LeadRun
    q = db.query(LeadRun).filter(LeadRun.project_id == project_id)
    return q.filter(LeadRun.owner == _owner(owner)) if _owner(owner) else q


def run_summary(db, row) -> Dict[str, Any]:
    """One row of the Overview's run list: goal, state, result, plan progress (one plan read)."""
    from src.plans import store as plans_store
    ws = _workers(db, row.id)
    plan = plans_store.current(row.owner, row.session_id) or {}
    steps = plan.get("steps") or [] if plan.get("kind") == "plan" else []
    names = _chat_names(db, [row.session_id])
    rep = loads_or(row.last_report, {}) or {}
    return {"id": row.id, "goal": row.goal or "", "done_when": row.done_when or "", "status": row.status,
            "reason": row.reason or "", "session_id": row.session_id, "chat": names.get(row.session_id, ""),
            "started_at": _iso(row.started_at), "ended_at": _iso(row.ended_at), "phase": _phase(row),
            "control": _lead.run_control(db, row, ws), "wait": _lead.wait_view(row),
            "steps_done": sum(1 for s in steps if s.get("done")), "steps_total": len(steps),
            "workers_live": sum(1 for w in ws if w.status in LIVE), "workers": len(ws),
            "result": rep.get("summary") or ""}


def runs_for_project(owner: Any, project_id: str) -> List[Dict[str, Any]]:
    """The project's runs for the Overview list: active first (newest first), then ended ones, newest first."""
    db = _lead._db()
    try:
        rows = _project_runs_q(db, owner, project_id).all()
        rows.sort(key=lambda r: (r.status == "active", r.started_at or datetime.min), reverse=True)
        return [run_summary(db, r) for r in rows]
    finally:
        db.close()


def active_run_ids(owner: Any, project_id: str) -> List[str]:
    """Ids of the project's active runs, newest first."""
    from core.database import LeadRun
    db = _lead._db()
    try:
        rows = (_project_runs_q(db, owner, project_id).filter(LeadRun.status == "active")
                .order_by(LeadRun.started_at.desc()).all())
        return [r.id for r in rows]
    finally:
        db.close()


def run_in_project(owner: Any, project_id: str, run_id: str) -> Optional[Dict[str, Any]]:
    """Full view of the owner's run ``run_id`` when it belongs to ``project_id``, else None."""
    db = _lead._db()
    try:
        row = _run_row(db, str(run_id or ""))
        if row is None or row.project_id != project_id or (_owner(owner) and _owner(row.owner) != _owner(owner)):
            return None
        if reconcile(row.id):
            db.expire_all()
        return _run_view(db, row)
    finally:
        db.close()


def latest_for_project(owner: Any, project_id: str) -> Optional[Dict[str, Any]]:
    """Newest run of the project (active first), full view. Review / restructure projects keep one active run;
    other projects pick by run id (``run_in_project``)."""
    from core.database import LeadRun
    db = _lead._db()
    try:
        q = db.query(LeadRun).filter(LeadRun.project_id == project_id)
        if _owner(owner):
            q = q.filter(LeadRun.owner == _owner(owner))
        row = (q.filter(LeadRun.status == "active").order_by(LeadRun.started_at.desc()).first()
               or q.order_by(LeadRun.started_at.desc()).first())
        if row is None:
            return None
        if reconcile(row.id):
            db.expire_all()
        return _run_view(db, row)
    finally:
        db.close()


def _lead_said(w) -> str:
    """One line: the lead's newest message to the worker, else its brief."""
    items = [i for i in loads_or(w.messages, []) if isinstance(i, dict) and i.get("text")]
    text = items[-1]["text"] if items else (w.brief or "")
    line = next((ln.strip() for ln in str(text).split("\n") if ln.strip()), "")
    return _short(line, 200)


def chat_role(owner: Any, project_id: str, session_id: str, project_name: str = "") -> Dict[str, Any]:
    """Project strip of a chat: lead / worker / member, its run, worker step, lead chat."""
    from core.database import LeadRun, LeadWorker
    out: Dict[str, Any] = {"kind": "member", "project_id": project_id, "project_name": project_name,
                           "lead_chat": None, "lead_name": "", "run": None, "worker": None,
                           "lead_said": "", "waiting": [], "report": None}
    db = _lead._db()
    try:
        q = db.query(LeadRun).filter(LeadRun.project_id == project_id)
        if _owner(owner):
            q = q.filter(LeadRun.owner == _owner(owner))
        mine = q.filter(LeadRun.session_id == str(session_id)).order_by(LeadRun.started_at.desc()).first()
        w = None
        if mine is None:
            w = (db.query(LeadWorker).join(LeadRun, LeadRun.id == LeadWorker.lead_id)
                 .filter(LeadWorker.session_id == str(session_id), LeadRun.project_id == project_id)
                 .order_by(LeadWorker.created_at.desc()).first())
        row = mine or (_run_row(db, w.lead_id) if w is not None else None)
        if row is None:
            row = (q.filter(LeadRun.status == "active").order_by(LeadRun.started_at.desc()).first()
                   or q.order_by(LeadRun.started_at.desc()).first())
        if row is None:
            return out
        names = _chat_names(db, [row.session_id])
        out.update(lead_chat=row.session_id, lead_name=names.get(row.session_id, ""),
                   run={"id": row.id, "status": row.status, "goal": row.goal or "", "done_when": row.done_when or "",
                        "phase": _phase(row), "reason": row.reason or "", "wait": _lead.wait_view(row),
                        "control": _lead.run_control(db, row), "limits": _limits(row),
                        "limit_caps": _lead.limit_caps()})
        if mine is not None:
            out["kind"] = "lead"
            out["waiting"] = [c for c in run_questions(db, row) if c["status"] == "open"] \
                if row.status == "active" else []
            out["report"] = loads_or(row.last_report, {}) or None
        elif w is not None:
            out["kind"] = "worker"
            step_text, nums = "", []
            try:
                from src.plans import store as plans_store
                steps = (plans_store.current(row.owner, row.session_id) or {}).get("steps") or []
                nums = _numbers([str(x.get("id") or "") for x in steps], _ids_of(w))
                if nums:
                    step_text = str(steps[nums[0] - 1].get("text") or "")
            except Exception:
                logger.debug("plan step not read for %s", session_id, exc_info=True)
            out["worker"] = {"id": w.id, "label": f"W{int(w.number or 0)}", "name": w.name or "",
                             "number": int(w.number or 0), "step": nums[0] if nums else None, "steps": nums,
                             "step_text": step_text, "status": w.status}
            out["lead_said"] = _lead_said(w)
            from src.constants import LEAD_TALK_SHOWN
            out["talk"] = talk_of(w, LEAD_TALK_SHOWN)
            out["worker"]["waiting_lead"] = bool(w.waiting_lead) and w.status in LIVE
        return out
    finally:
        db.close()


def plan_tree(owner: Any, plan: Optional[dict], workers: List[Dict[str, Any]]) -> Optional[dict]:
    """Lead plan with each step's ``state``, ``workers`` (full, each with its chat's own plan as ``subplan``)
    and ``pointers``; ``other`` = workers on no step (lead_tree.place). One plan query for the worker plans."""
    from src.agent.lead_tree import place
    from src.plans import store as plans_store
    if not plan:
        return plan
    try:
        subs = plans_store.current_for_chats(owner or None, [w["session_id"] for w in workers if w.get("session_id")])
    except Exception:
        logger.debug("worker plans not read", exc_info=True)
        subs = {}
    tree = place(plan.get("steps") or [], workers, {sid: _sub_view(p) for sid, p in subs.items()})
    return {**plan, "steps": tree["steps"], "other": tree["other"]}


def tree_for_chat(owner: Any, session_id: str, plan: Optional[dict]) -> Optional[dict]:
    """The lead chat's rail plan as the tree (newest run of that lead chat); other chats' plans as they are."""
    if not plan or plan.get("kind") != "plan":
        return plan
    from core.database import LeadRun
    db = _lead._db()
    try:
        row = (db.query(LeadRun).filter(LeadRun.session_id == str(session_id))
               .order_by(LeadRun.started_at.desc()).first())
        if row is None:
            return plan
        view = _run_view(db, row)
    finally:
        db.close()
    return plan_tree(owner, plan, view["workers"])


def page_lines(plan: dict) -> List[str]:
    """Plan note ``## Workers``: per step its state, the workers shown there (slot, link, covers), pointers,
    done-check; then Other work. Same labels as the Plan tab."""
    from src.agent.lead_tree import place
    from core.database import LeadRun
    db = _lead._db()
    try:
        row = (db.query(LeadRun).filter(LeadRun.session_id == str(plan.get("session_id") or ""))
               .order_by(LeadRun.started_at.desc()).first())
        ws = [_worker_view(w) for w in _workers(db, row.id)] if row is not None else []
    finally:
        db.close()
    tree = place(plan.get("steps") or [], ws)
    link = lambda w: f"[{w['label']} {_md(w['name'])}](#open=chat:{w['session_id']})"  # noqa: E731
    out = []
    for st in tree["steps"]:
        if not (st["workers"] or st["pointers"] or st.get("check")):
            continue
        bits = [f"Step {st['n']}", st["state"]]
        bits += [f"{w['slot']} {link(w)} {w['status']}" + (f" (covers {w['covers']})" if w["covers"] else "")
                 for w in st["workers"]]
        bits += [f"↳ {p['label']}, shown under {p['under']}" for p in st["pointers"]]
        if st.get("check"):
            bits.append(f"check: {st['check']}")
        out.append("- " + " · ".join(bits))
    for w in tree["other"]:
        why = "step removed" if w["removed"] else (w.get("reason") or "")
        out.append(f"- Other work · {link(w)} {w['status']}" + (f" · {why}" if why else ""))
    return out


def _md(text: Any) -> str:
    return str(text or "chat").replace("[", "(").replace("]", ")")


def _sub_view(sub: dict) -> Dict[str, Any]:
    """A chat's plan, read-only and short: title, status, ticks, each step's note / result (first line), its
    vault note (``note`` path: Open plan), chat, and a change waiting for approval (``pending`` change id)."""
    items = [{"text": str(x.get("text") or ""), "done": bool(x.get("done")),
              "state": "done" if x.get("done") else ("current" if i == sub.get("current") else "todo"),
              "result": next((ln.strip() for ln in str(x.get("result") or "").splitlines() if ln.strip()), "")}
             for i, x in enumerate(sub.get("steps") or [])]
    change = sub.get("pending_change") or {}
    return {"id": sub["id"], "title": sub.get("title") or "", "status": sub.get("status") or "",
            "kind": sub.get("kind") or "plan", "done": sum(1 for x in items if x["done"]),
            "total": len(items), "steps": items, "note": str((sub.get("note") or {}).get("path") or ""),
            "session_id": str(sub.get("session_id") or ""), "updated_at": sub.get("updated_at"),
            "pending": str(change.get("id") or "") if change.get("status") == "pending" else "",
            "pending_diff": (change.get("diff") or []) if change.get("status") == "pending" else []}


def member_plans(owner: Any, project_id: str) -> List[Dict[str, Any]]:
    """Overview Plans: the current plan of each project chat that leads no run and works in none (those sit in
    their run's lead plan). One plan query."""
    from core.database import LeadRun, LeadWorker
    from src.plans import store as plans_store
    from src.projects import store as projects
    db = _lead._db()
    try:
        ids = [r.id for r in _project_runs_q(db, owner, project_id).all()]
        skip = {r[0] for r in db.query(LeadRun.session_id).filter(LeadRun.id.in_(ids)).all()} if ids else set()
        if ids:
            skip.update(r[0] for r in db.query(LeadWorker.session_id).filter(LeadWorker.lead_id.in_(ids)).all())
    finally:
        db.close()
    try:
        chats = [c for c in projects.chats(owner, project_id) if not c["trashed"] and c["id"] not in skip]
        subs = plans_store.current_for_chats(owner or None, [c["id"] for c in chats])
    except Exception:
        logger.debug("project chat plans not read", exc_info=True)
        return []
    out = [{"session_id": c["id"], "chat": c["name"], "archived": c["archived"],
            "updated_at": subs[c["id"]].get("updated_at"), "plan": _sub_view(subs[c["id"]])}
           for c in chats if c["id"] in subs]
    out.sort(key=lambda x: x["updated_at"] or "", reverse=True)
    return out


def project_roles(owner: Any, project_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """Chat list grouping: the project's active runs (none: its newest run): ``leads`` [{run_id, session_id,
    status, goal}], every worker of them (``run_id`` each), ``status`` active when any run is, ``session_id`` /
    ``run_id`` of the newest. Two queries."""
    from core.database import LeadRun, LeadWorker
    if not project_ids:
        return {}
    db = _lead._db()
    try:
        q = db.query(LeadRun).filter(LeadRun.project_id.in_(list(project_ids)))
        if _owner(owner):
            q = q.filter(LeadRun.owner == _owner(owner))
        picked: Dict[str, list] = {}
        for r in sorted(q.all(), key=lambda r: (r.status == "active", r.started_at or datetime.min), reverse=True):
            have = picked.setdefault(r.project_id, [])
            if not have or (r.status == "active" and have[0].status == "active"):
                have.append(r)
        if not picked:
            return {}
        by_run: Dict[str, list] = {r.id: [] for rs in picked.values() for r in rs}
        for w in (db.query(LeadWorker).filter(LeadWorker.lead_id.in_(list(by_run)))
                  .order_by(LeadWorker.number.asc()).all()):
            by_run[w.lead_id].append({"session_id": w.session_id, "label": f"W{int(w.number or 0)}",
                                      "name": w.name or "", "status": w.status, "run_id": w.lead_id})
        return {pid: {"run_id": rs[0].id, "status": rs[0].status, "session_id": rs[0].session_id,
                      "leads": [{"run_id": r.id, "session_id": r.session_id, "status": r.status,
                                 "goal": _short(r.goal, 120)} for r in rs],
                      "workers": [w for r in rs for w in by_run[r.id]]}
                for pid, rs in picked.items()}
    except Exception:
        logger.debug("lead roles not read", exc_info=True)
        return {}
    finally:
        db.close()


def _run_of_chat_row(db, session_id: str):
    """Active run where the chat is the lead or a worker."""
    row = _active_run_for_lead_chat(db, session_id)
    if row is not None:
        return row
    w = _lead._worker_for_chat(db, session_id)
    if w is None:
        return None
    run = _run_row(db, w.lead_id)
    return run if run is not None and run.status == "active" else None


def goal_limits(session_id: str, base: Dict[str, Any], *, started_at: Optional[datetime] = None,
                turns: int = 0) -> Optional[Dict[str, Any]]:
    """Goal limits of a lead / worker chat: the lead's = the run's; a worker's own, within the run's rest."""
    if not _lead.in_run(session_id):
        return None
    db = _lead._db()
    try:
        lead_row = _active_run_for_lead_chat(db, session_id)
        if lead_row is not None:
            lim = _limits(lead_row)
            return {"turns": lim["turns"], "hours": lim["hours"], "source": "lead_run"}
        row = _run_of_chat_row(db, session_id)
        if row is None:
            return None
        lim = _limits(row)
        used = _turns_used(db, row)
        run_left_h = lim["hours"] - _lead.hours_used(row)
    finally:
        db.close()
    goal_h = ((_utcnow() - started_at).total_seconds() / 3600) if started_at else 0
    turns_cap = min(int(base["turns"]), turns + max(0, lim["turns"] - used))
    hours_cap = min(float(base["hours"]), round(goal_h + max(0.0, run_left_h), 2))
    if turns_cap >= int(base["turns"]) and hours_cap >= float(base["hours"]):
        return None
    return {"turns": max(1, turns_cap), "hours": max(0.01, hours_cap), "source": "lead"}


from .chats import _tail
from .tool import talk_of
from .brief import current_round, rounds_answered, start_state
from .workers import reconcile
