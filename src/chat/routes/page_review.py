"""Page review chats + rewrite cards (src/vault/page_review.py, src/vault/rewrites.py). The user's own; agent
loopback refused (the agent proposes with write_wiki, it never decides its own card). Lives with chat: it
makes the chat."""
from __future__ import annotations

import asyncio
import uuid
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from core.deps import require_user


def new_review_chat(owner: str, name: str) -> str:
    """Agent chat on the default chat model, for a page review."""
    from core.database import Session as DbSession, SessionLocal
    from core.models import get_session_manager_instance
    from src.tools.impl import session_tools
    from src.vault.page_review import PageReviewError
    sm = get_session_manager_instance()
    if sm is None:
        raise PageReviewError("The chat store is not ready.", 503)
    runtime = session_tools._default_chat_runtime(owner or None)
    if runtime is None:
        raise PageReviewError("No default chat model is set (Settings > Roles > Main).", 409)
    url, model, headers, endpoint_id = runtime
    sid = uuid.uuid4().hex[:8]
    sm.create_session(session_id=sid, name=name, endpoint_url=url, model=model, owner=owner or None,
                      headers=headers, endpoint_id=endpoint_id)
    with SessionLocal() as db:
        row = db.get(DbSession, sid)
        if row is not None:
            row.mode = "agent"
            db.commit()
    return sid


def setup_page_review_routes() -> APIRouter:
    from src.vault import page_review, rewrites
    router = APIRouter(prefix="/api/vault", tags=["vault"])

    def _owner(request: Request, *, write: bool = False) -> str:
        owner = require_user(request)
        if write:
            try:
                from src.tools.runtime.authority import is_internal_tool_request
                agent = is_internal_tool_request(request)
            except Exception:
                agent = True  # fail closed
            if agent:
                raise HTTPException(403, "Rewrite cards and review chats are the user's.")
        return owner

    async def _call(fn, *args, **kwargs):
        try:
            return await asyncio.to_thread(fn, *args, **kwargs)
        except page_review.PageReviewError as e:
            raise HTTPException(e.status, str(e))
        except rewrites.RewriteError as e:
            if e.extra:
                return JSONResponse(status_code=e.status, content={"detail": str(e), **e.extra})
            raise HTTPException(e.status, str(e))

    @router.get("/page-review")
    async def review_summary(request: Request, path: str = "", id: str = ""):
        return await _call(page_review.summary, _owner(request), path=path, page_id=id)

    @router.post("/page-review")
    async def review_open(request: Request, body: Optional[dict] = None):
        body = body if isinstance(body, dict) else {}
        return await _call(page_review.open_chat, _owner(request, write=True), path=str(body.get("path") or ""),
                           page_id=str(body.get("id") or ""), new=bool(body.get("new")), make_chat=new_review_chat)

    @router.get("/rewrites/{rid}")
    async def rewrite_view(request: Request, rid: str):
        return await _call(rewrites.view, _owner(request), rid)

    @router.post("/rewrites/{rid}/{act}")
    async def rewrite_act(request: Request, rid: str, act: str, body: Optional[dict] = None):
        owner = _owner(request, write=True)
        body = body if isinstance(body, dict) else {}
        index: Any = body.get("index")
        if act in ("choice", "put_back", "undo_put"):
            try:
                index = int(index)
            except (TypeError, ValueError):
                raise HTTPException(400, "index is required")
        if act == "apply":
            return await _call(rewrites.apply, owner, rid, by="user")
        if act == "discard":
            return await _call(rewrites.discard, owner, rid)
        if act == "edit":
            return await _call(rewrites.edit, owner, rid)
        if act == "undo":
            return await _call(rewrites.undo, owner, rid)
        if act == "choice":
            return await _call(rewrites.set_choice, owner, rid, index, str(body.get("choice") or ""))
        if act == "put_back":
            return await _call(rewrites.put_back, owner, rid, index, str(body.get("where") or "keep"))
        if act == "undo_put":
            return await _call(rewrites.undo_put, owner, rid, index)
        raise HTTPException(404, "Unknown action")

    return router
