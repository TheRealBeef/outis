"""Chat "Branch from here" / "Save to wiki" actions and header lines."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from src.chat.routes.sessions import get_owned_session_or_404, verify_session_owner
from core.deps import effective_user, require_chat_api_token_scope
from src.vault import history as vault_history
from core.request_body import json_object

logger = logging.getLogger(__name__)


def setup_chat_branch_routes(session_manager):
    router = APIRouter(prefix="/api/session", tags=["chat-branch"],
                       dependencies=[Depends(require_chat_api_token_scope),
                                     Depends(vault_history.as_user)])

    def _session(request: Request, session_id: str):
        return get_owned_session_or_404(request, session_id, session_manager)

    @router.post("/{session_id}/branch")
    async def branch(request: Request, session_id: str):
        """New chat with history up to one message. Body: message_id, anchor + users_after, or empty."""
        from src.chat import branch as chat_branch
        _session(request, session_id)
        data = await json_object(request, required=False)
        users_after = data.get("users_after")
        try:
            users_after = int(users_after) if users_after is not None else None
        except (TypeError, ValueError):
            raise HTTPException(400, "users_after must be a number")
        try:
            return chat_branch.branch(session_manager, session_id,
                                      message_id=str(data.get("message_id") or "") or None,
                                      anchor=str(data.get("anchor") or ""), users_after=users_after,
                                      empty=data.get("empty") is True)
        except chat_branch.BranchError as e:
            raise HTTPException(400, str(e))
        except Exception as e:
            logger.error("Branch of %s failed: %s", session_id, e)
            raise HTTPException(500, "Could not branch the chat")

    @router.get("/{session_id}/branch-info")
    async def branch_info(request: Request, session_id: str):
        """{"branch_of": {...} | null}: source chat."""
        from src.chat import branch as chat_branch
        verify_session_owner(request, session_id)
        return {"branch_of": chat_branch.branch_info(session_id)}

    @router.get("/{session_id}/outside-content")
    async def outside_content(request: Request, session_id: str):
        """{"outside_content", "at", "sources"}; server-set, read-only."""
        import asyncio
        from src.trust import taint
        verify_session_owner(request, session_id)
        return await asyncio.to_thread(taint.public, session_id)

    @router.get("/{session_id}/tool-grants")
    async def tool_grants(request: Request, session_id: str):
        import asyncio
        from src.trust import chat_grants
        session = _session(request, session_id)
        owner = getattr(session, "owner", None) or effective_user(request)
        return await asyncio.to_thread(chat_grants.public, session_id, list(session.history or []), owner)

    @router.post("/{session_id}/tool-grants/remove")
    async def tool_grant_remove(request: Request, session_id: str):
        import asyncio
        from src.trust import chat_grants
        _session(request, session_id)
        name = str((await json_object(request, required=False)).get("name") or "").strip()
        if not name:
            raise HTTPException(400, "Tool name required")
        token = await asyncio.to_thread(chat_grants.remove, session_id, name)
        if token is None:
            raise HTTPException(404, "Not granted in this chat")
        return {"removed": name, "undo_token": token}

    @router.post("/{session_id}/tool-grants/restore")
    async def tool_grant_restore(request: Request, session_id: str):
        import asyncio
        from src.trust import chat_grants
        _session(request, session_id)
        token = str((await json_object(request, required=False)).get("undo_token") or "")
        if not await asyncio.to_thread(chat_grants.restore, session_id, token):
            raise HTTPException(409, "Nothing to undo")
        return {"restored": True}

    @router.post("/{session_id}/save-answer")
    async def save_answer(request: Request, session_id: str):
        """Save one answer as wiki Knowledge page."""
        from src.chat import branch as chat_branch
        session = _session(request, session_id)
        data = await json_object(request, required=False)
        text = str(data.get("text") or "")
        if len(text) > 400_000:
            raise HTTPException(400, "Answer too long")
        owner = getattr(session, "owner", None) or effective_user(request)
        try:
            body = chat_branch.answer_text(session_manager, session_id,
                                           str(data.get("message_id") or "") or None, text)
            return {"page": await chat_branch.save_answer(owner, session_id, body)}
        except chat_branch.BranchError as e:
            raise HTTPException(400, str(e))
        except Exception as e:
            logger.error("Save answer of %s failed: %s", session_id, e)
            raise HTTPException(500, "Could not save the answer")

    return router
