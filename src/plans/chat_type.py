"""The agent's own change of a chat's type: a switch in an Auto chat (one line with Undo), else a suggestion the
user accepts. Never a wider right: approvals and the reviewer stay as they were (``state.plan_review``)."""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from core.text_clip import clip
from src.constants import CHAT_TYPE_LABELS, CHAT_TYPE_TEXT_CHARS
from src.plans import state

logger = logging.getLogger(__name__)
KEY = "chat_type"
LINE_CHARS = 200


class ChangeError(Exception):
    """The line's action is not possible any more."""


class NothingLeft(ChangeError):
    """What the line started is over; ``line`` = the line as it is now."""

    def __init__(self, text: str, line: Dict[str, Any]):
        super().__init__(text)
        self.line = line


def _session(session_id: str):
    from core.models import get_session_manager_instance
    sm = get_session_manager_instance()
    try:
        return sm, (sm.get_session(session_id) if sm else None)
    except Exception:
        return sm, None


def _chat_turn(session_id: Optional[str]) -> bool:
    """A chat turn of the main agent (no helper, no automation run)."""
    from src.agent.subagents import current_helper
    from src.tools.impl.delegate import DELEGATE_RUN, in_delegated_run
    run = DELEGATE_RUN.get() or {}
    return bool(session_id and current_helper() is None and not in_delegated_run()
                and run.get("review_source") in (None, "chat"))


def user_request(session_id: str) -> str:
    """The user's last own message."""
    _sm, sess = _session(session_id)
    for m in reversed(list(getattr(sess, "history", None) or [])):
        if m.role == "user" and isinstance(m.content, str) and (m.metadata or {}).get("source") != "slash":
            return m.content.strip()
    return ""


def _line(kind: str, to: str, text: str) -> str:
    name, tail = CHAT_TYPE_LABELS[to], f": {clip(text, LINE_CHARS, flat=True)}" if text else ""
    return f"Switched to {name}{tail}" if kind == "switched" else f"{name} may fit better{tail}"


def _mark(session_id: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from core.models import ChatMessage
    _sm, sess = _session(session_id)
    if sess is None:
        return None
    msg = ChatMessage("system", data["line"], metadata={KEY: data})
    sess.add_message(msg)
    return {**data, "marker_id": (msg.metadata or {}).get("_db_id")}


def may_switch(session_id: Optional[str], owner: Any) -> bool:
    """The agent may change this chat's type itself: Auto, not taken back by the user, no outside content read."""
    from src.tools.execution import chat_outside_seen
    now = state.view(session_id, owner)
    return now["state"] == "auto" and now["by"] != state.BY_UNDO and not chat_outside_seen()


def switched(session_id: str, owner: Any, to: str, text: str, *, ref: str = "") -> Optional[Dict[str, Any]]:
    """The chat's line for a switch the agent just made."""
    return _mark(session_id, {"kind": "switched", "to": to, "text": text[:CHAT_TYPE_TEXT_CHARS], "ref": ref,
                              "line": _line("switched", to, text)})


def suggest(session_id: Optional[str], owner: Any, to: str, text: str) -> Optional[Dict[str, Any]]:
    """The chat's line with a button; None = no chat turn, or the same one still waits."""
    if not _chat_turn(session_id):
        return None
    _sm, sess = _session(session_id)
    for m in reversed(list(getattr(sess, "history", None) or [])[-20:]):
        old = (m.metadata or {}).get(KEY)
        if isinstance(old, dict) and old.get("kind") == "suggested" and not old.get("done") and old.get("to") == to:
            return None
    return _mark(session_id, {"kind": "suggested", "to": to, "text": text[:CHAT_TYPE_TEXT_CHARS],
                              "line": _line("suggested", to, text)})


def plan_proposed(session_id: Optional[str], owner: Any, card: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """An Auto chat's agent proposed a plan: the chat is on Plan until the card is answered."""
    if not _chat_turn(session_id) or not may_switch(session_id, owner):
        return None
    if state.set(session_id, "plan", owner, by=state.BY_AGENT) != "plan":
        return None
    return switched(session_id, owner, "plan", str(card.get("title") or ""), ref=str(card.get("id") or ""))


def research_started(session_id: Optional[str], owner: Any, topic: str, project_id: str) -> Optional[Dict[str, Any]]:
    """An Auto chat's agent started a research run."""
    if not _chat_turn(session_id) or state.view(session_id, owner)["state"] != "auto":
        return None
    return switched(session_id, owner, "research", topic, ref=project_id)


def start_goal(session_id: Optional[str], owner: Any, text: str) -> tuple:
    """``update_goal start`` -> (desc, result)."""
    text = " ".join(str(text or "").split())[:CHAT_TYPE_TEXT_CHARS]
    if not _chat_turn(session_id):
        return "update_goal: no goal", {"error": "Only the main agent of a chat can start a goal.", "exit_code": 1}
    if not may_switch(session_id, owner):
        event = suggest(session_id, owner, "goal", text)
        return "update_goal: suggested", {
            "output": "Not started: the type of this chat is the user's choice, or outside content was read here. "
                      "Goal is suggested to them with a button; carry on as you are.", "exit_code": 0,
            **({KEY: event} if event else {})}
    from src.agent import goals
    asked = user_request(session_id)
    full = text if not asked or " ".join(asked.split()) == text else f"{text}\n\nThe user's request: {asked}"
    goal = goals.start(session_id, owner, full, by="agent")
    if goal is None:
        return "update_goal: not started", {"error": "The goal was not started.", "exit_code": 1}
    event = switched(session_id, owner, "goal", text, ref=goal["id"])
    return "update_goal: started", {
        "output": "Goal started; the user sees it with Undo. Do the first part of the work now and record progress "
                  "with update_goal; the server continues the chat after every turn until a checker confirms it.",
        "exit_code": 0, "goal": goal, **({KEY: event} if event else {})}


def _marker(session_id: str, marker_id: str, kind: str):
    sm, sess = _session(session_id)
    for m in reversed(list(getattr(sess, "history", None) or [])):
        meta = m.metadata or {}
        if meta.get("_db_id") == marker_id and (meta.get(KEY) or {}).get("kind") == kind:
            if meta[KEY].get("done"):
                raise ChangeError("Already done.")
            return sm, m, dict(meta[KEY])
    raise KeyError("No such line in this chat")


def _settle(sm, session_id: str, marker_id: str, message, data: Dict[str, Any], done: str) -> Dict[str, Any]:
    data = {**data, "done": done}
    sm.update_message_content(session_id, marker_id, message.content, {KEY: data})
    return data


OVER = {"approved": "This plan has already been approved.", "dropped": "This plan was already dropped.",
        "ended": "This is already over."}


def _over(session_id: str, owner: Any, data: Dict[str, Any]) -> str:
    """Why nothing is left to undo of a switch (key of ``OVER``), or ""."""
    to, ref = data.get("to"), data.get("ref") or ""
    if to == "goal":
        from src.agent import goals
        goal = goals.active(session_id)
        return "" if goal and goal["id"] == ref else "ended"
    if to == "plan":
        from src.plans import store
        status = (store.get(owner, ref) or {}).get("status") if ref else ""
        return {"proposed": "", "dropped": "dropped"}.get(status, "approved") if status else "ended"
    from src.research import store as research_store
    project = research_store.get_project(owner, ref) if ref else None
    return "" if project and project.get("status") not in ("done", "error", "cancelled") else "ended"


def view(session_id: str, owner: Any) -> Dict[str, Any]:
    """``state.view`` + ``lines``: marker id -> what became of the switch ("" = Undo still works)."""
    return {**state.view(session_id, owner), "lines": _lines(session_id, owner)}


def _lines(session_id: str, owner: Any) -> Dict[str, str]:
    from core.models import get_session_manager_instance
    sm = get_session_manager_instance()
    sess = (getattr(sm, "sessions", None) or {}).get(session_id)
    if sess is None or (owner and getattr(sess, "owner", None) != owner):
        return {}
    out: Dict[str, str] = {}
    for m in list(getattr(sess, "history", None) or []):
        meta = m.metadata or {}
        data, mid = meta.get(KEY), meta.get("_db_id")
        if not isinstance(data, dict) or not mid:
            continue
        done = data.get("done") or ""
        if not done and data.get("kind") == "switched":
            try:
                done = _over(session_id, owner, data)
                if done:
                    _settle(sm, session_id, mid, m, dict(data), done)
            except Exception:
                logger.debug("chat type line not checked", exc_info=True)
        out[str(mid)] = done
    return out


def _tell(session_id: str, owner: Any) -> None:
    """Every open page and phone of the chat reads its type and lines again."""
    from src.app import live_events
    live_events.publish(owner, live_events.STATUS_AREA, [session_id], KEY)


async def undo(session_id: str, owner: Any, marker_id: str) -> Dict[str, Any]:
    """Take the agent's switch back: end what it started; the type goes back only while it is still the agent's.
    Work already done stays. -> {state view, line}."""
    import asyncio
    sm, message, data = _marker(session_id, marker_id, "switched")
    to, ref = data["to"], data.get("ref") or ""
    over = await asyncio.to_thread(_over, session_id, owner, data)
    if over:
        data = await asyncio.to_thread(_settle, sm, session_id, marker_id, message, data, over)
        await asyncio.to_thread(_back, session_id, owner, to)
        _tell(session_id, owner)
        raise NothingLeft(f"{OVER[over]} There is nothing left to undo.", data)
    if to == "goal":
        from src.agent import goals, runs
        await asyncio.to_thread(goals.stop, session_id, owner, by="user", reason="you took the switch back")
        run_id = runs.get_run_id(session_id)
        if run_id:
            runs.stop(session_id, run_id)
    elif to == "plan":
        from src.plans import store
        await asyncio.to_thread(store.set_status, owner, ref, "dropped")
    else:
        from src.research import contract as rc
        from src.tools.impl.research import _api, _failed
        status, _data, _text = await _api("POST", f"{rc.PROJECTS}/{ref}/cancel", owner, json={})
        if _failed(status):
            raise ChangeError("The research could not be stopped; try again.")
    data = await asyncio.to_thread(_settle, sm, session_id, marker_id, message, data, "undone")
    await asyncio.to_thread(_back, session_id, owner, to, True)
    _tell(session_id, owner)
    return {**await asyncio.to_thread(view, session_id, owner), "line": data}


def _back(session_id: str, owner: Any, to: str, undone: bool = False) -> None:
    now = state.view(session_id, owner)
    if (undone and now["state"] == "auto") or (now["state"] == to and now["by"] == state.BY_AGENT):
        state.set(session_id, "auto", owner, by=state.BY_UNDO)


def accept(session_id: str, owner: Any, marker_id: str) -> Dict[str, Any]:
    """The user takes a suggestion: the type is theirs; ``send`` is the message that starts it."""
    sm, message, data = _marker(session_id, marker_id, "suggested")
    no = state.refused(session_id, data["to"])
    if no:
        raise ChangeError(no)
    if state.set(session_id, data["to"], owner, by="") != data["to"]:
        raise ChangeError("A goal runs in this chat; stop it first.")
    data = _settle(sm, session_id, marker_id, message, data, "accepted")
    _tell(session_id, owner)
    return {**state.view(session_id, owner), "line": data, "send": data.get("text") or ""}
