"""Settings > Agent Tools > System prompt. Admin only."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from core.deps import owner_of
from core.middleware import require_admin
from core.request_body import json_object


def _refuse_agent_tools(request: Request) -> None:
    from core.deps import require_human
    require_human(request)


def _require_human_admin(request: Request) -> None:
    _refuse_agent_tools(request)
    require_admin(request)


def setup_system_prompt_routes() -> APIRouter:
    router = APIRouter(prefix="/api/agent/system-prompt", tags=["agent-system-prompt"])

    @router.get("/preview")
    async def preview(request: Request, context: str = "chat", variant: str = ""):
        _require_human_admin(request)
        from src.agent.prompt.system_prompt import preview as render_preview
        return render_preview(context, variant or None, owner=owner_of(request))

    @router.post("/preview")
    async def preview_with_persona(request: Request):
        """Preview as persona's chat gets it (editor's unsaved fields)."""
        _require_human_admin(request)
        body = await json_object(request)
        persona = body.get("persona")
        if persona is not None and not isinstance(persona, dict):
            raise HTTPException(400, "persona must be an object")
        from src.agent.prompt.system_prompt import preview as render_preview
        return render_preview(str(body.get("context") or "chat"), str(body.get("variant") or "") or None,
                              owner=owner_of(request), persona=persona if persona is not None else {})

    @router.get("/sections")
    async def sections(request: Request):
        _require_human_admin(request)
        from src.agent.prompt.system_prompt import section_status
        return section_status(owner=owner_of(request))

    @router.post("/sections/{section_id}")
    async def set_section(section_id: str, request: Request):
        _require_human_admin(request)
        body = await json_object(request)
        from src.agent.prompt import system_prompt as sp
        try:
            sp.set_section(section_id, str(body.get("mode") or ""), body.get("text"))
        except KeyError:
            raise HTTPException(404, f"Unknown section: {section_id}")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return sp.section_status(owner=owner_of(request))

    @router.post("/sections/{section_id}/reset")
    async def reset_section(section_id: str, request: Request):
        _require_human_admin(request)
        from src.agent.prompt import system_prompt as sp
        try:
            sp.reset_section(section_id)
        except KeyError:
            raise HTTPException(404, f"Unknown section: {section_id}")
        return sp.section_status(owner=owner_of(request))

    @router.get("/export")
    async def export(request: Request):
        _require_human_admin(request)
        from src.agent.prompt.system_prompt import export_config
        return export_config()

    @router.post("/import")
    async def import_(request: Request):
        _require_human_admin(request)
        body = await json_object(request)
        from src.agent.prompt.system_prompt import import_config
        try:
            return import_config(body)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @router.get("/proposals")
    async def proposals(request: Request):
        _require_human_admin(request)
        from src.agent.prompt.system_prompt import list_proposals
        return {"proposals": list_proposals()}

    @router.post("/proposals")
    async def add_proposal(request: Request):
        _require_human_admin(request)
        body = await json_object(request)
        from src.agent.prompt.system_prompt import add_proposal as store
        try:
            return store(str(body.get("section_id") or ""), body.get("text"),
                         str(body.get("reason") or ""), source="admin")
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/proposals/{proposal_id}/accept")
    async def accept_proposal(proposal_id: str, request: Request):
        _require_human_admin(request)
        from src.agent.prompt import system_prompt as sp
        try:
            sp.accept_proposal(proposal_id)
        except KeyError:
            raise HTTPException(404, "Unknown proposal")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return sp.section_status(owner=owner_of(request))

    @router.delete("/proposals/{proposal_id}")
    async def delete_proposal(proposal_id: str, request: Request):
        _require_human_admin(request)
        from src.agent.prompt.system_prompt import delete_proposal as drop
        if not drop(proposal_id):
            raise HTTPException(404, "Unknown proposal")
        return {"ok": True}

    return router


def setup_user_profile_routes() -> APIRouter:
    """GET/PUT /api/agent/profile: user's "About the user" text."""
    router = APIRouter(prefix="/api/agent/profile", tags=["agent-profile"])

    def _user(request: Request) -> str:
        _refuse_agent_tools(request)
        from core.deps import require_user, storage_owner_for_request
        user = require_user(request) or owner_of(request) or storage_owner_for_request(request) or ""
        if not user:
            raise HTTPException(401, "Sign in to keep a profile")
        return user

    @router.get("")
    async def get_profile(request: Request):
        user = _user(request)
        from src.agent.prompt.system_prompt import PROFILE_MAX_CHARS, get_user_profile
        return {"user": user, "profile": get_user_profile(user), "max_chars": PROFILE_MAX_CHARS}

    @router.put("")
    async def put_profile(request: Request):
        user = _user(request)
        body = await json_object(request)
        from src.agent.prompt.system_prompt import get_user_profile, set_user_profile
        try:
            set_user_profile(user, body.get("profile", ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"user": user, "profile": get_user_profile(user)}

    return router
