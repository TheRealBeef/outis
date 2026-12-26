"""Queued chat messages (src/chat/steer.py).

Owner's browser only: tokens/loopback must never queue words read as user's.
"""
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request

from src.chat import steer as chat_steer
from core.request_body import json_object


def setup_chat_steer_routes(session_manager) -> APIRouter:
    from src.chat.routes.sessions import verify_session_owner
    from core.deps import effective_user, is_delegated_credential
    from src.data.maintenance import refuse_writes_during
    router = APIRouter(prefix="/api/chat/queue", tags=["chat"])

    async def _guard(request: Request, session_id: str) -> None:
        from src.tools.runtime.authority import require_user_approval_request
        require_user_approval_request(request)
        if is_delegated_credential(request):
            raise HTTPException(403, "API tokens cannot queue chat messages.")
        verify_session_owner(request, session_id, session_manager)

    async def _require_open(request: Request, session_id: str) -> None:
        import asyncio
        from src.projects import store as _projects
        try:
            await asyncio.to_thread(_projects.require_open_chat, session_id, effective_user(request) or "")
        except _projects.ProjectError as exc:
            raise HTTPException(exc.status, str(exc))

    async def _text(request: Request) -> Any:
        return (await json_object(request, required=False)).get("text")

    def _run(fn, *args):
        try:
            return fn(*args)
        except chat_steer.SteerError as exc:
            raise HTTPException(exc.status, exc.message)

    @router.get("/{session_id}")
    async def list_queue(request: Request, session_id: str) -> Dict[str, Any]:
        await _guard(request, session_id)
        return {"items": chat_steer.listing(session_id)}

    @router.post("/{session_id}", dependencies=[Depends(refuse_writes_during)])
    async def add_item(request: Request, session_id: str) -> Dict[str, Any]:
        await _guard(request, session_id)
        await _require_open(request, session_id)
        body = await json_object(request, required=False)
        try:
            return {"item": chat_steer.add(session_id, body.get("text"), back=body.get("back") is True)}
        except chat_steer.SteerError as exc:
            raise HTTPException(exc.status, exc.message)

    @router.post("/{session_id}/claim", dependencies=[Depends(refuse_writes_during)])
    async def claim_items(request: Request, session_id: str) -> Dict[str, Any]:
        await _guard(request, session_id)
        return {"items": chat_steer.claim(session_id)}

    @router.patch("/{session_id}/{item_id}", dependencies=[Depends(refuse_writes_during)])
    async def edit_item(request: Request, session_id: str, item_id: str) -> Dict[str, Any]:
        await _guard(request, session_id)
        return {"item": _run(chat_steer.edit, session_id, item_id, await _text(request))}

    @router.delete("/{session_id}/{item_id}", dependencies=[Depends(refuse_writes_during)])
    async def remove_item(request: Request, session_id: str, item_id: str) -> Dict[str, Any]:
        await _guard(request, session_id)
        return {"item": _run(chat_steer.remove, session_id, item_id)}

    return router
