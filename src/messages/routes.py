"""/api/messages (src/messages/store.py). Replies to an automation message use the run's reply route (``POST
/api/automations/runs/{run_id}/reply``)."""
from __future__ import annotations

import asyncio
from typing import Any, Optional

from fastapi import APIRouter, Body, HTTPException, Query, Request

from core.deps import require_user


def setup_message_routes() -> APIRouter:
    from src.messages import store
    router = APIRouter(prefix="/api/messages", tags=["messages"])

    async def _call(fn, *args, **kwargs):
        try:
            return await asyncio.to_thread(fn, *args, **kwargs)
        except store.MessageError as e:
            raise HTTPException(e.status, str(e))

    @router.get("")
    async def list_messages(request: Request, archived: bool = False, limit: Optional[int] = Query(default=None, ge=1),
                            before: Optional[str] = None):
        return await _call(store.list_messages, require_user(request), archived=archived, limit=limit, before=before)

    @router.get("/unread")
    async def unread(request: Request):
        return {"unread": await _call(store.unread_count, require_user(request))}

    @router.post("/read-all")
    async def read_all(request: Request):
        return {"changed": await _call(store.mark_read, require_user(request), None)}

    @router.get("/{message_id}")
    async def get_message(request: Request, message_id: str):
        return await _call(store.get, require_user(request), message_id)

    @router.post("/{message_id}/read")
    async def read_one(request: Request, message_id: str, body: Any = Body(default=None)):
        read = not (isinstance(body, dict) and body.get("read") is False)
        return {"changed": await _call(store.mark_read, require_user(request), [message_id], read=read)}

    @router.post("/{message_id}/answer")
    async def answer(request: Request, message_id: str, body: Any = Body(default=None)):
        """Questions in messages: the user's answers, once (``already``: answered before, nothing sent; a reply
        corrects). Automation message -> the run's reply turn; chat message -> a turn in that chat."""
        from core.deps import is_agent_request
        if is_agent_request(request):
            raise HTTPException(403, "Answering a message's questions is the user's.")
        user = require_user(request)
        rows = body.get("answers") if isinstance(body, dict) else None
        out = await _call(store.answer, user, message_id, rows)
        msg = out["message"]
        if not out["fresh"]:
            return {"message": msg, "already": True}
        try:
            delivered = await _deliver(user, msg, out["text"])
        except HTTPException:
            await asyncio.to_thread(store.unanswer, user, message_id)
            raise
        return {"message": msg, "already": False, "delivered": delivered}

    async def _deliver(user: str, msg: dict, text: str) -> str:
        if msg["source_kind"] == "automation" and msg.get("run_id"):
            from src.automations import messages as automsg
            from src.automations.event_bus import get_automation_scheduler
            scheduler = get_automation_scheduler()
            if scheduler is None:
                raise HTTPException(503, "Automations are not running; try again in a moment.")
            try:
                rep = await asyncio.to_thread(automsg.add_reply, user, msg["run_id"], text, kind="answers")
            except automsg.ReplyError as e:
                raise HTTPException(e.status, str(e))
            await asyncio.to_thread(automsg.mark_answered, msg["run_id"], msg["id"], msg.get("answers") or [])
            scheduler._spawn(automsg.answer_reply(scheduler, msg["run_id"], rep["entry_id"]))
            return "reply"
        sid = msg.get("source_id") or ""
        from src import constants as C
        from src.agent import autonomy
        if not sid or autonomy.held(autonomy.chat_usable(str(sid))):
            raise HTTPException(409, C.PARKED_ACTION_REFUSAL + " Then submit the answers again.")
        from src.questions.store import deliver_to_chat
        how = await asyncio.to_thread(deliver_to_chat, user, sid, text, {"message_answers": msg["id"]},
                                      "The user answered the questions in your message: act on them.")
        if not how:
            raise HTTPException(409, "That chat is gone; the answers were not sent. Reply in a new chat instead.")
        return how

    @router.post("/{message_id}/archive")
    async def archive(request: Request, message_id: str, body: Any = Body(default=None)):
        archived = not (isinstance(body, dict) and body.get("archived") is False)
        return await _call(store.set_archived, require_user(request), message_id, archived)

    @router.delete("/{message_id}")
    async def delete(request: Request, message_id: str):
        from core.deps import is_agent_request
        if is_agent_request(request):
            raise HTTPException(403, "Deleting messages is the user's.")
        await _call(store.delete, require_user(request), message_id)
        return {"ok": True}

    return router
