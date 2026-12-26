"""/api/questions: the user's question cards (src/questions/store.py). Answer / dismiss are the user's; the
agent's loopback is refused (it asks, it never answers itself)."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from core.deps import require_user

logger = logging.getLogger(__name__)


def setup_question_routes() -> APIRouter:
    from src.questions import store
    router = APIRouter(prefix="/api/questions", tags=["questions"])

    def _user(request: Request, *, write: bool = False) -> str:
        owner = require_user(request)
        if write:  # the user's own answer: never a tool loopback or an API token
            from core.deps import is_delegated_credential
            from src.tools.runtime.authority import require_user_approval_request
            require_user_approval_request(request)
            if is_delegated_credential(request):
                raise HTTPException(403, "API tokens cannot answer questions.")
        return owner

    async def _run(fn, *args, **kwargs):
        try:
            return await asyncio.to_thread(fn, *args, **kwargs)
        except store.StaleQuestion as e:
            from core.exceptions import StaleDecision
            raise StaleDecision(ref=f"questions:{e.qid}" if e.qid else None) from None
        except store.QuestionError as e:
            raise HTTPException(e.status, str(e))

    async def _body(request: Request) -> Dict[str, Any]:
        try:
            data = await request.json()
        except Exception:
            data = {}
        return data if isinstance(data, dict) else {}

    @router.get("")
    async def list_questions(request: Request, session_id: str = "", project_id: str = "", status: str = "open"):
        owner = _user(request)
        statuses = None if status == "all" else tuple(s for s in status.split(",") if s) or ("open",)
        out = await _run(store.cards, owner, session_id=session_id or None, project_id=project_id or None,
                         status=statuses)
        return {"questions": [store.public(c) for c in out]}

    @router.get("/{qid}")
    async def get_question(request: Request, qid: str):
        return store.public(await _run(store.get, _user(request), qid))

    @router.post("/{qid}/answer")
    async def answer_question(request: Request, qid: str):
        owner = _user(request, write=True)
        data = await _body(request)
        out = await _run(store.answer, owner, qid, answers=data.get("answers"), text=data.get("text") or "",
                         via=str(data.get("via") or ""))
        return store.public(out)

    @router.post("/{qid}/dismiss")
    async def dismiss_question(request: Request, qid: str):
        owner = _user(request, write=True)
        data = await _body(request)
        out = await _run(store.dismiss, owner, qid, via=str(data.get("via") or ""), skip=bool(data.get("skip")))
        return store.public(out)

    return router
