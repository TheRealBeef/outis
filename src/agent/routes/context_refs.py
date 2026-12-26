"""/attach picker search, chat-pinned refs (src/agent/context/refs.py)."""
from fastapi import APIRouter, HTTPException, Query, Request

from core.deps import get_current_user
from src.constants import CONTEXT_REF_KINDS
from core.request_body import json_object


def setup_context_ref_routes():
    router = APIRouter(prefix="/api/refs", tags=["refs"])

    @router.get("/search")
    async def search(request: Request, kind: str = Query(...), q: str = Query(default=""),
                     workspace: str = Query(default=""), session_id: str = Query(default="")):
        """Attachable items of one kind: ``{"items": [{kind, id, label, detail}]}``."""
        from src.agent.context import refs as context_refs
        if kind not in CONTEXT_REF_KINDS or kind == "url":
            raise HTTPException(400, "Unknown reference kind")
        owner = get_current_user(request)
        root = ""
        if kind == "file":
            sess = None
            if session_id:
                from core.database import Session, SessionLocal
                with SessionLocal() as db:
                    sess = context_refs._owner_filter(db.query(Session), Session, owner) \
                        .filter(Session.id == session_id).first()
                    sess = type("S", (), {"cwd": sess.cwd})() if sess else None
            root = context_refs.workspace_for(owner, workspace, sess)
        return {"items": await context_refs.search(owner, kind, q[:200], workspace=root, session_id=session_id),
                "workspace": root if kind == "file" else None}

    @router.get("/pins")
    async def get_pins(request: Request, session_id: str = Query(...)):
        """Refs pinned to user's chat: ``{"pins": [...]}``."""
        from src.agent.context import refs as context_refs
        pins = context_refs.get_pins(get_current_user(request), session_id)
        if pins is None:
            raise HTTPException(404, "Chat not found")
        return {"pins": pins}

    @router.put("/pins")
    async def put_pins(request: Request):
        """Replace chat's pins. Body ``{"session_id", "pins": [{kind, id, label}]}``."""
        from src.agent.context import refs as context_refs
        body = await json_object(request, required=False)
        if not isinstance(body, dict) or not isinstance(body.get("session_id"), str):
            raise HTTPException(400, "session_id and pins are required")
        pins = context_refs.set_pins(get_current_user(request), body["session_id"], body.get("pins") or [])
        if pins is None:
            raise HTTPException(404, "Chat not found")
        return {"pins": pins}

    return router
