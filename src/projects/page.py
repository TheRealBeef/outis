"""What the project page shows of the work in all the project's chats.

- ``page(owner, pid)``: ``needs`` (Needs you items of this project, by source), ``running`` (goals, helpers and turns
  under way, by chat), ``plans`` (every chat's plans; finished ones last), ``next`` (open tasks, dated first),
  ``latest`` (newest Log entries) and ``counts``.
- ``entries(owner, pid)``: the whole Log, newest first, as ``log_book.parse`` rows.
- ``needs_counts(owner)``: open Needs you items per project (the Board's "Needs me" order).
Pause and Continue of a chat are the chat's own (``/api/autonomy/chat/{sid}/goal/pause`` | ``/resume``).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from core.jsonutil import loads_or
from core.text_clip import clip
from src import constants as C
from src.projects import log_book, spot, store as projects

logger = logging.getLogger(__name__)

PLAN_ORDER = {"approved": 0, "verifying": 1, "proposed": 2, "done": 3}
LIVE_HELPER = ("queued", "running", "waiting", "paused")


def _part(name: str, fn, empty: Any) -> Any:
    try:
        return fn()
    except projects.ProjectError:
        raise
    except Exception:
        logger.warning("project page: %s not read", name, exc_info=True)
        return empty


def _every_need(owner: Optional[str]) -> List[Dict[str, Any]]:
    from src.notify import needs_you
    return needs_you.collect(owner, limit=C.PROJECT_PAGE_NEEDS)["sources"]


def needs(owner: Optional[str], pid: str) -> List[Dict[str, Any]]:
    out = []
    for src in _every_need(owner):
        items = [i for i in src["items"] if (i.get("scope") or {}).get("project_id") == pid]
        if not items:
            continue
        out.append({"key": src["key"], "label": src["label"], "items": items})
    return out


def needs_counts(owner: Optional[str]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for src in _every_need(owner):
        for i in src["items"]:
            pid = (i.get("scope") or {}).get("project_id")
            if pid:
                out[pid] = out.get(pid, 0) + 1
    return out


def _helper(h: Dict[str, Any]) -> Dict[str, Any]:
    return {k: h.get(k) for k in ("id", "label", "name", "status", "rounds", "current", "plan_id", "plan_step")}


def _plan(card: Dict[str, Any], chat: Dict[str, Any], helpers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    steps = []
    for i, s in enumerate(card.get("steps") or []):
        ref = s.get("helper") or {}
        h = helpers.get(ref.get("id") or "")
        steps.append({"text": s.get("text") or "", "done": bool(s.get("done")), "current": i == card.get("current") and not s.get("done"),
                      "result": clip(next((ln.strip() for ln in str(s.get("result") or "").splitlines() if ln.strip()), ""), 200),
                      "helper": _helper(h) if h else None})
    change = card.get("pending_change") or {}
    waiting = change.get("status") == "pending"
    return {"id": card["id"], "title": card.get("title") or "", "status": card["status"], "kind": card.get("kind") or "plan",
            "session_id": chat["id"], "chat": chat["name"], "steps": steps, "done": sum(1 for s in steps if s["done"]),
            "total": len(steps), "updated_at": card.get("updated_at"), "note": (card.get("note") or {}).get("path") or "",
            "change": {"id": change.get("id"), "diff": change.get("diff") or []} if waiting else None}


def _state(goal: Optional[Dict[str, Any]], held: str, busy: bool, live: List[Dict[str, Any]], asks: bool) -> str:
    """running | pausing | paused | waiting | idle. ``held``: what paused the chat, "" when nothing did; the user's
    own pause ("goal") stops helpers at their next step. ``asks``: a plan or question waits for the user."""
    if held:
        return "pausing" if held == "goal" and (busy or any(h["status"] == "running" for h in live)) else "paused"
    if busy or any(h["status"] in ("queued", "running") for h in live):
        return "running"
    if asks or any(h["status"] in ("waiting", "paused") for h in live) or (goal or {}).get("wait"):
        return "waiting"
    return "running" if goal else "idle"


def _asks(owner: Optional[str], ids: List[str]) -> Dict[str, str]:
    """Goal chats that wait for the user: {chat: what for}."""
    from src.agent import turn_status
    from src.projects import guided
    if not ids:
        return {}
    words = {"plan": "The plan waits for your Start.", "approval": "It asks for your approval.", "answer": "It waits for your answer."}
    waiting = turn_status.waiting_by_session(owner)
    return {i: words.get(waiting.get(i, ""), words["answer"]) for i in ids if i in waiting or guided.sleeps(i)}


def _helpers_of(db, ids: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    """Per chat: helpers under way and those a plan names, only the columns the page shows."""
    from sqlalchemy import or_
    from core.database import ChatHelper as H
    from src.agent import subagents
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in db.query(H.id, H.session_id, H.number, H.name, H.status, H.rounds, H.steps, H.plan_id, H.plan_step).filter(
            H.session_id.in_(ids), or_(H.status.in_(LIVE_HELPER), H.plan_id.isnot(None))).order_by(H.number).all():
        row, live = subagents.shown(r), subagents._LIVE_BY_ID.get(r.id)
        steps = (live.steps if live is not None else None) or loads_or(row.steps, [])
        name = row.name or f"Helper #{r.number}"
        out.setdefault(r.session_id, []).append({
            "id": r.id, "label": subagents.label({"name": name, "number": r.number}), "name": name, "status": r.status,
            "rounds": int(live.rounds if live is not None else r.rounds or 0),
            "current": next((x.get("text", "") for x in reversed(steps) if x.get("kind") != "text"), ""),
            "plan_id": r.plan_id, "plan_step": r.plan_step})
    return out


def work(owner: Optional[str], chats: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """``running`` and ``plans`` of these chats; one query per table, whatever their number."""
    from core.database import ChatAutonomy, ChatGoal, ChatWakeup, SessionLocal
    from src.agent import autonomy, goals, runs as agent_runs
    from src.constants import LIFECYCLE_HOLD_REASONS
    from src.plans import store as plans_store
    ids = [c["id"] for c in chats]
    if not ids:
        return {"running": [], "plans": []}
    with SessionLocal() as db:
        helpers_of = _helpers_of(db, ids)
        goal_of = {g.session_id: goals._view(g) for g in db.query(ChatGoal).filter(
            ChatGoal.session_id.in_(ids), ChatGoal.status == goals.ACTIVE).order_by(ChatGoal.started_at).all()}
        paused = {sid: loads_or(info, None) for sid, info in db.query(
            ChatAutonomy.session_id, ChatAutonomy.pause_info).filter(
            ChatAutonomy.session_id.in_(ids), ChatAutonomy.paused.is_(True)).all()}
        waits = {sid for sid, why in db.query(ChatWakeup.session_id, ChatWakeup.reason).filter(
            ChatWakeup.session_id.in_(list(paused)), ChatWakeup.status == "paused").all()
            if why not in LIFECYCLE_HOLD_REASONS} if paused else set()
    plans_of = plans_store.for_chats(owner or None, ids)
    asks_of = _asks(owner, [i for i in goal_of if i not in paused])
    running, plans = [], []
    for chat in chats:
        sid = chat["id"]
        busy = agent_runs.is_active(sid)
        helpers, goal, pause = helpers_of.get(sid, []), goal_of.get(sid), paused.get(sid) or {}
        if not (busy or goal or sid in plans_of or any(h["status"] in LIVE_HELPER for h in helpers)):
            continue
        by_id = {h["id"]: h for h in helpers}
        own = [_plan(c, chat, by_id) for c in plans_of.get(sid, []) if c["status"] in PLAN_ORDER]
        live = [_helper(h) for h in helpers if h["status"] in LIVE_HELPER]
        held = bool(sid in paused and (goal or pause or sid in waits))
        asks = asks_of.get(sid, "")
        state = _state(goal, (pause.get("kind") or "chat") if held else "", busy, live, bool(asks))
        plan = next((p for p in own if p["status"] in ("approved", "verifying")), None)
        for p in own:
            p["state"] = state if p is plan else ""
            p["goal"] = bool(goal) and p is plan
            p["helpers"] = sum(1 for h in live if h["plan_id"] == p["id"]) if p is plan else 0
        plans += own
        if goal or live or busy or held:
            told = (goal or {}).get("progress") or {}
            bar = {"done": told.get("done") or 0, "total": told["total"]} if told.get("total") else \
                {"done": plan["done"], "total": plan["total"]} if plan and plan["total"] else None
            view = (autonomy.pause_view({"paused": True, "pause": pause}) or {}) if held else {}
            running.append({"session_id": sid, "chat": chat["name"], "state": state, "busy": busy, "paused": held,
                            "text": (goal or {}).get("shown") or (plan or {}).get("title") or "", "goal": bool(goal),
                            "head": view.get("head") or "",
                            "wait": view.get("detail") or "" if held else ((goal or {}).get("wait") or {}).get("note") or asks, "progress": bar, "helpers": live})
    plans.sort(key=lambda p: p["updated_at"] or "", reverse=True)
    plans.sort(key=lambda p: PLAN_ORDER[p["status"]] == PLAN_ORDER["done"])
    running.sort(key=lambda r: r["paused"])
    return {"running": running, "plans": plans}


def _tasks(owner: Optional[str], pid: str) -> List[Dict[str, Any]]:
    """Open tasks: dated first, then in their own order."""
    from core.database import SessionLocal
    from src.settings.user_time import user_timezone
    from src.tasks import store
    from src.tasks.write import task_meta
    tz = user_timezone()
    with SessionLocal() as db:
        rows = [r for r in store.query_items(db, owner or "", "all", viewer_tz=tz, limit=None) if task_meta(r)["project"] == pid]
        items = store.serialize(rows, {}, tz)
    keep = ("id", "title", "status", "day", "start_day", "start", "due", "all_day", "priority")
    return [{k: x.get(k) for k in keep} for x in sorted(items, key=lambda x: (not x["day"], x["day"] or ""))]


def _open_items(owner: Optional[str], pid: str) -> int:
    from src.vault import open_items_store
    return sum(open_items_store.query(owner, project=pid, limit=1)["open"].values())


def entries(owner: Optional[str], pid: str) -> Dict[str, Any]:
    projects.get(owner, pid, detail=False)
    where = spot.spot_path(owner, pid)
    rows = [log_book.parse(ln) for ln in spot.in_order(spot.entries(owner, pid))]
    return {"path": spot.log_file(owner, where), "entries": rows[::-1]}


def page(owner: Optional[str], pid: str) -> Dict[str, Any]:
    chats = [c for c in projects.chats(owner, pid) if not c["trashed"]]
    did = _part("chats' work", lambda: work(owner, chats), {"running": [], "plans": []})
    tasks = _part("tasks", lambda: _tasks(owner, pid), [])
    items = _part("open items", lambda: _open_items(owner, pid), 0)
    log = _part("the Log", lambda: entries(owner, pid)["entries"], [])
    open_plans = sum(1 for p in did["plans"] if p["status"] != "done")
    return {"needs": _part("Needs you", lambda: needs(owner, pid), []), **did,
            "next": tasks[:C.PROJECT_PAGE_NEXT], "latest": log[:C.PROJECT_PAGE_LATEST],
            "counts": {"tasks": len(tasks), "items": items, "plans": open_plans, "work": len(tasks) + items + open_plans, "log": len(log)}}

