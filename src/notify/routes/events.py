"""Android app connection: SSE stream, approvals, replies, presence.

Device token or web cookie only; API tokens and agent tool requests refused.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from src import constants as C

logger = logging.getLogger(__name__)

DECISIONS = ("approve_task", "approve", "deny")


class DecideBody(BaseModel):
    decision: str
    reason: Optional[str] = None


class ReplyBody(BaseModel):
    text: str


class PresenceBody(BaseModel):
    foreground: bool


def _interactive_user(request: Request) -> str:
    """Signed-in owner of interactive session (device or cookie)."""
    from core.deps import require_human
    require_human(request, message="Tool requests cannot answer for the user.")
    if getattr(request.state, "api_token", False):
        raise HTTPException(403, "API tokens can't use this route; sign in to use it.")
    from core.deps import get_current_user
    user = get_current_user(request)
    if not user:
        raise HTTPException(401, "Not authenticated")
    return user


def _after(request: Request, after: Optional[int]) -> Optional[int]:
    if after is None:
        raw = request.headers.get("last-event-id")
        if raw is None or not str(raw).strip():
            return None
        try:
            after = int(str(raw).strip())
        except ValueError:
            raise HTTPException(400, "Last-Event-ID must be a feed id")
    if after < 0:
        raise HTTPException(400, "after must be 0 or more")
    return after


def _chat_owner(chat_id: str) -> Optional[str]:
    from core.database import Session as DbSession, SessionLocal
    with SessionLocal() as db:
        row = db.query(DbSession.owner).filter(DbSession.id == chat_id).first()
    return None if row is None else (row[0] or "")


def setup_events_routes(preset_manager=None) -> APIRouter:
    router = APIRouter(tags=["app-events"])
    from src.notify import app_events
    from core import device_sessions
    device_sessions.on_revoke(app_events.drop_devices)

    @router.get("/api/events/stream")
    async def events_stream(request: Request, after: Optional[int] = None):
        state = request.state
        if getattr(state, "auth_kind", None) != device_sessions.AUTH_KIND or not getattr(state, "device_id", None):
            raise HTTPException(403, "Only a device session can open the events stream")
        owner = getattr(state, "current_user", None) or ""
        if not owner:
            raise HTTPException(401, "Not authenticated")
        cursor = _after(request, after)
        conn = app_events.connect(owner, str(state.device_id))
        return StreamingResponse(app_events.stream(conn, cursor), media_type="text/event-stream", headers={
            "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})

    @router.post("/api/events/presence")
    async def presence(request: Request, body: PresenceBody):
        state = request.state
        if getattr(state, "auth_kind", None) != device_sessions.AUTH_KIND or not getattr(state, "device_id", None):
            raise HTTPException(403, "Only a device session can report app presence")
        owner = getattr(state, "current_user", None) or ""
        if not owner:
            raise HTTPException(401, "Not authenticated")
        app_events.set_foreground(owner, str(state.device_id), bool(body.foreground))
        return {"ok": True, "foreground": bool(body.foreground)}

    @router.post("/api/approvals/{approval_id}/decide")
    async def decide(request: Request, approval_id: str, body: DecideBody):
        user = _interactive_user(request)
        decision = str(body.decision or "").strip().lower()
        if decision not in DECISIONS:
            raise HTTPException(400, f"decision must be one of {', '.join(DECISIONS)}")
        reason = " ".join(str(body.reason or "").split())[:1000]
        if approval_id.startswith("held:"):
            return await _decide_held(request, user, approval_id[5:], decision, reason)
        from src.tools.approvals import tool_approval_store
        pending = tool_approval_store.peek(approval_id)
        if pending is None or str(pending.owner or "") != str(user):
            from core.exceptions import StaleDecision
            raise StaleDecision(ref=f"tool_approvals:{approval_id}")
        form = {"message": "", "session": pending.session_id, "mode": "agent",
                "tool_approval_id": approval_id, "tool_approval_decision": decision}
        if reason and decision == "deny":
            form["tool_approval_reason"] = reason
        from src.notify import app_actions
        result = await app_actions.start_chat_turn(request, form)
        if not result["ok"]:
            return JSONResponse(status_code=result["status"],
                                content={"ok": False, "detail": result["error"], "error": result["error"]})
        return {"ok": True, "chat_id": pending.session_id, "decision": decision, "run_id": result.get("run_id")}

    async def _decide_held(request: Request, user: str, automation_id: str, decision: str, reason: str):
        from src.notify import app_actions
        from src.automations import held_calls
        entry = held_calls.get(automation_id)
        if not entry or str(entry.get("owner", "")) != str(user):
            from core.exceptions import StaleDecision
            raise StaleDecision(ref=f"held_automation_calls:{automation_id}")
        from urllib.parse import quote
        verb = "deny-held" if decision == "deny" else "approve-held"
        payload = {"held_at": entry.get("held_at")}
        if reason:
            payload["note"] = reason[:300]
        result = await app_actions.call(request, "POST", f"/api/automations/{quote(automation_id, safe='')}/{verb}",
                                        json_body=payload)
        if result["status"] == 0 or result["status"] >= 300:
            status = result["status"] or 504
            text = app_actions.error_text(result) if result["status"] else "The automation did not answer in time"
            return JSONResponse(status_code=status, content={"ok": False, "detail": text, "error": text})
        return {"ok": True, "chat_id": None, "decision": decision, "automation_id": automation_id}

    @router.post("/api/chat/{chat_id}/reply")
    async def reply(request: Request, chat_id: str, body: ReplyBody):
        user = _interactive_user(request)
        text = str(body.text or "").strip()
        if not text:
            raise HTTPException(400, "text is empty")
        if len(text) > C.APP_REPLY_MAX_CHARS:
            raise HTTPException(413, f"text is longer than {C.APP_REPLY_MAX_CHARS} characters")
        owner = await asyncio.to_thread(_chat_owner, chat_id)
        if owner is None or owner != str(user):
            raise HTTPException(404, "Chat not found")
        form = {"message": text, "session": chat_id}
        if preset_manager is not None:
            from src.agent.personas.handoff import chat_persona
            form["preset_id"] = chat_persona(preset_manager, user, chat_id)
        from src.notify import app_actions
        result = await app_actions.start_chat_turn(request, form)
        if not result["ok"]:
            return JSONResponse(status_code=result["status"],
                                content={"ok": False, "detail": result["error"], "error": result["error"]})
        return {"ok": True, "chat_id": chat_id, "run_id": result.get("run_id")}

    return router
