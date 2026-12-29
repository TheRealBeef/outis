"""MCP servers of one chat, for the Connections menu."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request

from core.database import McpServer, SessionLocal
from core.deps import effective_user, require_chat_api_token_scope, require_human
from src.chat.routes.sessions import get_owned_session_or_404
from src.mcp_host import chat_servers
from src.trust.security import blocked_tools_for_owner


def setup_chat_mcp_routes(session_manager, mcp_manager):
    router = APIRouter(prefix="/api", tags=["chat-mcp"], dependencies=[Depends(require_chat_api_token_scope)])

    async def _list(user, session=None) -> dict:
        if blocked_tools_for_owner(user):
            return {"servers": [], "connected": 0}
        history = list(session.history or []) if session is not None else []
        return await asyncio.to_thread(chat_servers.public, session.id if session is not None else "", history)

    async def _change(request: Request, session_id: str, server_id: str):
        require_human(request, message="Only the user switches MCP servers of a chat")
        session = get_owned_session_or_404(request, session_id, session_manager)
        user = getattr(session, "owner", None) or effective_user(request)
        if blocked_tools_for_owner(user):
            raise HTTPException(403, "MCP servers are not available to this account")
        if server_id not in await asyncio.to_thread(chat_servers.servers):
            raise HTTPException(404, "Server not found")
        return session, user

    @router.get("/mcp/chat")
    async def new_chat(request: Request):
        """Before the first message; the choices go with POST /api/session (``mcp``)."""
        return await _list(effective_user(request))

    @router.get("/session/{session_id}/mcp")
    async def chat(request: Request, session_id: str):
        """{"servers": [{id, name, purpose, tools, state: connected | available | off | user_only | unreachable,
        connected, by: user | agent | setting, reachable, chat_use}], "connected": n}"""
        session = get_owned_session_or_404(request, session_id, session_manager)
        return await _list(getattr(session, "owner", None) or effective_user(request), session)

    async def _switch(request: Request, session_id: str, server_id: str, on: bool):
        session, user = await _change(request, session_id, server_id)
        if not await asyncio.to_thread(chat_servers.set_link, session_id, server_id, on, by="user",
                                       history=list(session.history or [])):
            raise HTTPException(500, "Could not save the change")
        return await _list(user, session)

    @router.post("/session/{session_id}/mcp/{server_id}/connect")
    async def connect(request: Request, session_id: str, server_id: str):
        return await _switch(request, session_id, server_id, True)

    @router.post("/session/{session_id}/mcp/{server_id}/disconnect")
    async def disconnect(request: Request, session_id: str, server_id: str):
        return await _switch(request, session_id, server_id, False)

    async def _reconnect(server_id: str) -> None:
        from src.mcp_host.connect import reconnect_saved, saved_config
        with SessionLocal() as db:
            row = db.query(McpServer).filter(McpServer.id == server_id).first()
            config = saved_config(row) if row is not None else None
        if config:
            await reconnect_saved(mcp_manager, config)

    @router.post("/mcp/chat/{server_id}/retry")
    async def retry_new(request: Request, server_id: str):
        require_human(request)
        user = effective_user(request)
        if blocked_tools_for_owner(user):
            raise HTTPException(403, "MCP servers are not available to this account")
        await _reconnect(server_id)
        return await _list(user)

    @router.post("/session/{session_id}/mcp/{server_id}/retry")
    async def retry(request: Request, session_id: str, server_id: str):
        session, user = await _change(request, session_id, server_id)
        await _reconnect(server_id)
        return await _list(user, session)

    return router
