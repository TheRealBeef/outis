"""/api/items/{type}/{id}/talk, Tell / Ask on items (src/items/talk.py). The user's own; agent loopback refused
(the agent has the manage_* tools)."""
from __future__ import annotations

import asyncio
from core.sse import format_sse
import logging
import uuid
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from core.deps import require_user

logger = logging.getLogger(__name__)


def _sse(body: Dict[str, Any]) -> str:
    return format_sse(body, ensure_ascii=False, default=str)


def setup_item_talk_routes(memory_manager=None, memory_vector=None, skills_manager=None,
                           preset_manager=None) -> APIRouter:
    from src.constants import ITEM_TALK_STATUS_POLL_SECONDS
    from src.items import adapters, answer_queue, talk
    adapters.configure(memory_manager, memory_vector, skills_manager, preset_manager)
    from fastapi import Depends
    from src.settings.user_time import browser_timezone
    router = APIRouter(prefix="/api/items", tags=["items"], dependencies=[Depends(browser_timezone)])

    def _owner(request: Request, item_type: str = "") -> str:
        owner = require_user(request)
        if item_type == "persona":
            from core.middleware import require_admin
            require_admin(request)
        try:
            from src.tools.runtime.authority import is_internal_tool_request
            agent = is_internal_tool_request(request)
        except Exception:
            agent = True  # fail closed
        if agent:
            raise HTTPException(403, "Tell / Ask is the user's; the agent edits items with its manage_* tools.")
        return owner

    async def _run(fn, *args, **kwargs):
        try:
            out = fn(*args, **kwargs)
            return await out if asyncio.iscoroutine(out) else out
        except talk.TalkError as e:
            raise HTTPException(e.status, str(e))

    async def _iq(fn, *args, **kwargs):
        from src.items import questions as item_questions
        try:
            out = fn(*args, **kwargs)
            return await out if asyncio.iscoroutine(out) else out
        except item_questions.ItemQuestionError as e:
            raise HTTPException(e.status, str(e))

    @router.get("/questions")
    async def list_questions(request: Request):
        from src.items import questions as item_questions
        owner = _owner(request)
        rows = await asyncio.to_thread(item_questions.pending, owner, shown=True)
        return {"questions": rows, "count": len(rows)}

    @router.post("/questions/{question_id}/answer")
    async def answer_question(request: Request, question_id: str, body: Optional[dict] = None):
        """Answer queue: stored at once (202 {answer_id, status}), taken in by intake."""
        owner = _owner(request)
        body = body if isinstance(body, dict) else {}
        out = await _aq(asyncio.to_thread, answer_queue.submit, owner, "item", question_id,
                        option=body.get("option") if isinstance(body.get("option"), str) else None,
                        text=body.get("text") if isinstance(body.get("text"), str) else None)
        return JSONResponse(out, status_code=202)

    async def _aq(fn, *args, **kwargs):
        try:
            out = fn(*args, **kwargs)
            return await out if asyncio.iscoroutine(out) else out
        except answer_queue.AnswerError as e:
            raise HTTPException(e.status, str(e))

    def _body_text(body: Optional[dict]) -> str:
        return body.get("text") if isinstance(body, dict) and isinstance(body.get("text"), str) else ""

    @router.get("/answers")
    async def list_answers(request: Request):
        owner = _owner(request)
        return await asyncio.to_thread(answer_queue.listing, owner)

    @router.get("/answers/{answer_id}")
    async def get_answer(request: Request, answer_id: str):
        owner = _owner(request)
        return await _aq(asyncio.to_thread, answer_queue.get, owner, answer_id)

    @router.post("/answers/{answer_id}/undo")
    async def undo_answer(request: Request, answer_id: str):
        owner = _owner(request)
        return await _aq(asyncio.to_thread, answer_queue.undo, owner, answer_id)

    @router.post("/answers/{answer_id}/dismiss")
    async def dismiss_answer(request: Request, answer_id: str):
        """A needs-you / failed answer off Needs you (status ``closed``); nothing undone."""
        owner = _owner(request)
        return await _aq(asyncio.to_thread, answer_queue.dismiss, owner, answer_id)

    @router.post("/answers/{answer_id}/reopen")
    async def reopen_answer(request: Request, answer_id: str):
        """Undo of Dismiss: the closed answer waits on you again."""
        owner = _owner(request)
        return await _aq(asyncio.to_thread, answer_queue.reopen, owner, answer_id)

    @router.post("/answers/{answer_id}/adjust")
    async def adjust_answer(request: Request, answer_id: str, body: Optional[dict] = None):
        owner = _owner(request)
        out = await _aq(asyncio.to_thread, answer_queue.adjust, owner, answer_id, _body_text(body))
        return JSONResponse(out, status_code=202)

    @router.post("/answers/{answer_id}/retry")
    async def retry_answer(request: Request, answer_id: str, body: Optional[dict] = None):
        owner = _owner(request)
        text = _body_text(body) or None
        out = await _aq(asyncio.to_thread, answer_queue.retry, owner, answer_id, text)
        return JSONResponse(out, status_code=202)

    @router.post("/questions/{question_id}/skip")
    async def skip_question(request: Request, question_id: str):
        from src.items import questions as item_questions
        owner = _owner(request)
        return {"question": await _iq(asyncio.to_thread, item_questions.skip, owner, question_id)}

    @router.post("/questions/{question_id}/unskip")
    async def unskip_question(request: Request, question_id: str):
        """Undo of a skip."""
        from src.items import questions as item_questions
        owner = _owner(request)
        return {"question": await _iq(asyncio.to_thread, item_questions.unskip, owner, question_id)}

    @router.post("/questions/{question_id}/unsure")
    async def unsure_question(request: Request, question_id: str):
        """"Not sure": never asked again; the item stays unconfirmed."""
        from src.items import questions as item_questions
        owner = _owner(request)
        return {"question": await _iq(asyncio.to_thread, item_questions.unsure, owner, question_id)}

    @router.get("/{item_type}/{item_id:path}/talk")
    async def get_talk(request: Request, item_type: str, item_id: str):
        owner = _owner(request, item_type)
        ad = await _run(talk.adapter_for, item_type)
        item = await _run(asyncio.to_thread, ad.load, owner, item_id)
        out = await asyncio.to_thread(talk.view, owner, item_type, item_id)
        out["fields"] = [{k: s[k] for k in ("field", "label", "type") if k in s} for s in ad.schema(item)]
        if item.get("read_only"):
            out["read_only"] = item["read_only"] if isinstance(item["read_only"], str) else "Read-only."
        return out

    @router.delete("/{item_type}/{item_id:path}/talk")
    async def clear_talk(request: Request, item_type: str, item_id: str):
        owner = _owner(request, item_type)
        await _run(asyncio.to_thread, talk.clear_thread, owner, item_type, item_id)
        return {"ok": True}

    @router.post("/{item_type}/{item_id:path}/talk/undo")
    async def undo_talk(request: Request, item_type: str, item_id: str, body: Optional[dict] = None):
        owner = _owner(request, item_type)
        exchange = str((body or {}).get("exchange") or "")
        return await _run(asyncio.to_thread, talk.undo, owner, item_type, item_id, exchange)

    @router.post("/{item_type}/{item_id:path}/talk")
    async def post_talk(request: Request, item_type: str, item_id: str, body: Optional[dict] = None):
        owner = _owner(request, item_type)
        await _run(talk.adapter_for, item_type)
        body = body if isinstance(body, dict) else {}
        text = body.get("text") if isinstance(body.get("text"), str) else ""
        answers = body.get("answers")
        interview = body.get("interview") is True
        if "text/event-stream" not in (request.headers.get("accept") or ""):
            return await _run(talk.talk, owner, item_type, item_id, text=text, answers=answers, interview=interview)
        return StreamingResponse(_stream(owner, item_type, item_id, text, answers, interview),
                                 media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    async def _stream(owner, item_type, item_id, text, answers, interview=False):
        from src.agent import turn_status
        sid = f"itemtalk:{uuid.uuid4().hex[:12]}"
        queue: asyncio.Queue = asyncio.Queue()

        def status(state: str, label: str) -> None:
            queue.put_nowait({"type": "status", "state": state, "label": label})

        async def work():
            turn_status.bind(sid)
            return await talk.talk(owner, item_type, item_id, text=text, answers=answers, status=status,
                                   interview=interview)

        task = asyncio.create_task(work())
        live = ""
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(queue.get(), ITEM_TALK_STATUS_POLL_SECONDS)
                    yield _sse(ev)
                    continue
                except asyncio.TimeoutError:
                    pass
                snap = turn_status.snapshot(sid)
                label = str(snap.get("label") or "")
                if label != live:
                    live = label
                    if label:
                        yield _sse({"type": "status", "state": "model", "label": label})
                if task.done() and queue.empty():
                    break
            try:
                out = task.result()
                yield _sse({"type": "done", **out})
            except talk.TalkError as e:
                yield _sse({"type": "error", "status": e.status, "message": str(e)})
            except Exception:
                logger.warning("item talk failed", exc_info=True)
                yield _sse({"type": "error", "status": 500, "message": "Could not update the item."})
        finally:
            turn_status.forget(sid)

    return router
