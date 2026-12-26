"""Preset routes: /api/presets, custom overrides, group presets, /api/personas."""

import asyncio
import logging
import uuid
from typing import Dict, Any, List, Optional

from fastapi import APIRouter, HTTPException, Request, Depends
from pydantic import BaseModel, Field

from src.chat.request_models import PresetUpdateRequest
from core.middleware import is_admin_request, require_admin
from core.deps import effective_user, require_user
from src.constants import PERSONA_ICONS
from core.request_body import json_object

logger = logging.getLogger(__name__)


_PRIVATE_PRESET_KEYS = ("persona_state", "persona_overrides", "user_templates")


class PersonaEditRequest(BaseModel):
    """persona's editable fields; ``personas.clean_edit`` caps lengths."""
    name: str = Field(..., min_length=1, max_length=100)
    icon: str = Field("user", max_length=40)
    description: str = Field("", max_length=400)
    intro: str = Field("", max_length=1000)
    instructions: str = Field("", max_length=10000)
    mode: str = Field("agent", pattern="^(chat|agent)$")
    preferred_categories: List[str] = Field(default_factory=list, max_length=30)
    skills: List[str] = Field(default_factory=list, max_length=20)
    plan_default: bool = False
    lookout: str = Field("default", max_length=10)
    greeting: str = Field("", max_length=600)
    avoid: str = Field("", max_length=1000)
    operating_prompt: str = Field("inherit", pattern="^(inherit|compact|off)$")
    tidy_lens: Optional[str] = Field(None, max_length=2000)
    review_lens: Optional[str] = Field(None, max_length=2000)
    working_style: Optional[str] = Field(None, max_length=4000)
    use_when: Optional[str] = Field(None, max_length=2000)
    use_when_examples: Optional[List[str]] = Field(None, max_length=20)
    hand_back: Optional[str] = Field(None, max_length=2000)


def _own_session_ids(owner: str, ids) -> set:
    """``ids`` owned by ``owner``. Uploaded persona map from shared browser profile can't attach or reveal other
    users' chats."""
    ids = [str(i) for i in (ids or []) if i]
    if not ids:
        return set()
    from core.database import SessionLocal, Session as DbSession
    with SessionLocal() as db:
        rows = db.query(DbSession.id, DbSession.owner).filter(DbSession.id.in_(ids)).all()
    return {sid for sid, sess_owner in rows if (sess_owner or "") == (owner or "")}


def setup_preset_routes(preset_manager) -> APIRouter:
    router = APIRouter(tags=["presets"])

    @router.get("/api/presets")
    async def get_presets() -> Dict[str, Any]:
        return {k: v for k, v in preset_manager.presets.items() if k not in _PRIVATE_PRESET_KEYS}

    @router.post("/api/presets/custom")
    async def update_custom_preset(preset_update: PresetUpdateRequest, _admin: None = Depends(require_admin)) -> Dict[str, Any]:
        """Save Chat Overrides (prefix / suffix)."""
        try:
            if preset_manager.update_custom(preset_update.inject_prefix, preset_update.inject_suffix,
                                            preset_update.enabled):
                return {"success": True, "message": "Chat Overrides saved"}
            return {"success": False, "message": "Failed to save the Chat Overrides"}
        except Exception as e:
            logger.error(f"Preset update error: {e}")
            raise HTTPException(500, "Failed to save the Chat Overrides")

    @router.get("/api/personas")
    async def list_personas(request: Request, session_id: str = "",
                            user: str = Depends(require_user)) -> Dict[str, Any]:
        """Built-in + user personas; with ``session_id``, chat's persona."""
        from src.agent.personas import registry as personas
        from src.agent.personas.handoff import auto_switch_mode, chat_persona
        from src.tools.categories import CATEGORIES
        owner = effective_user(request) or user or ""
        hidden = set(preset_manager.get_persona_state(owner).get("hidden") or [])
        plist = []
        for p in personas.list_personas(preset_manager):
            fields = personas.editable(p)
            plist.append({**p, **{k: fields[k] for k in ("intro", "instructions", "lookout", "greeting",
                                                         "avoid", "operating_prompt")},
                          "hidden": (personas.PREFIX + p["id"]) in hidden})
        out: Dict[str, Any] = {"personas": plist,
                               "default": personas.PREFIX + personas.DEFAULT_ID,
                               "auto_switch": auto_switch_mode(),
                               "can_edit": is_admin_request(request),
                               "icons": list(PERSONA_ICONS),
                               "categories": [{"id": cid, "label": label} for cid, label, _d in CATEGORIES]}
        if session_id:
            mine = await asyncio.to_thread(_own_session_ids, owner, [session_id])
            if session_id in mine:
                out["current"] = chat_persona(preset_manager, owner, session_id)
        return out

    def _user_template(pid: str):
        return next((t for t in preset_manager.get_user_templates()
                     if isinstance(t, dict) and str(t.get("id")) == pid), None)

    def _persona_out(pid: str) -> Dict[str, Any]:
        from src.agent.personas import registry as personas
        p = personas.resolve(pid, preset_manager)
        return {**p, **personas.editable(p)}

    @router.post("/api/personas")
    async def create_persona(req: PersonaEditRequest, _admin: None = Depends(require_admin)) -> Dict[str, Any]:
        from src.agent.personas import registry as personas
        if not personas.valid_lookout(req.lookout):
            raise HTTPException(400, "Lookout must be default, off or a review every 1 to 5 messages")
        fields = personas.clean_edit(req.model_dump())
        if not fields["name"]:
            raise HTTPException(400, "A persona needs a name")
        pid = f"user-{uuid.uuid4().hex[:8]}"
        if not preset_manager.save_user_template(personas.template_from(fields, None, pid)):
            raise HTTPException(500, "Failed to save persona")
        preset_manager.push_persona_history(pid, "create", None)
        return {"success": True, "persona": _persona_out(pid)}

    @router.put("/api/personas/{pid}")
    async def edit_persona(pid: str, req: PersonaEditRequest,
                           _admin: None = Depends(require_admin)) -> Dict[str, Any]:
        """Built-in edit stored as override; user persona updated in place. Previous version to history."""
        from src.agent.personas import registry as personas
        if not personas.valid_lookout(req.lookout):
            raise HTTPException(400, "Lookout must be default, off or a review every 1 to 5 messages")
        pid = personas.bare_id(pid)
        fields = personas.clean_edit(req.model_dump())
        if req.tidy_lens is None:
            fields["tidy_lens"] = personas.tidy_lens(personas.resolve(pid, preset_manager))
        if req.review_lens is None:
            fields["review_lens"] = personas.review_lens(personas.resolve(pid, preset_manager))
        if any(getattr(req, k) is None for k in personas.KEEP_IF_UNSENT):
            current = personas.editable(personas.resolve(pid, preset_manager))
            for k in personas.KEEP_IF_UNSENT:
                if getattr(req, k) is None:
                    fields[k] = current[k]
        if not fields["name"]:
            raise HTTPException(400, "A persona needs a name")
        try:
            pid, ok = personas.save_edit(preset_manager, pid, fields)
        except KeyError:
            raise HTTPException(404, "No such persona")
        if not ok:
            raise HTTPException(500, "Failed to save persona")
        return {"success": True, "persona": _persona_out(pid)}

    @router.post("/api/personas/{pid}/reset")
    async def reset_persona(pid: str, _admin: None = Depends(require_admin)) -> Dict[str, Any]:
        """Back to shipped built-in (edit stays in history)."""
        from src.agent.personas import registry as personas
        found = personas.builtin(pid)
        if not found:
            raise HTTPException(400, "Only built-in personas have a default")
        old = preset_manager.get_persona_overrides().get(found["id"])
        if old is not None:
            preset_manager.push_persona_history(found["id"], "reset", old)
            if not preset_manager.set_persona_override(found["id"], None):
                raise HTTPException(500, "Failed to reset persona")
        return {"success": True, "persona": _persona_out(found["id"])}

    @router.delete("/api/personas/{pid}")
    async def remove_persona(pid: str, request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        """Built-in: hidden for caller (restore undoes). User persona: deleted (admins; undo restores)."""
        from src.agent.personas import registry as personas
        bare = personas.bare_id(pid)
        found = personas.builtin(bare)
        if found:
            if found["id"] == personas.DEFAULT_ID:
                raise HTTPException(400, "The Generalist can't be removed")
            owner = effective_user(request) or user or ""
            preset_manager.update_persona_state(owner, hidden_add=[personas.PREFIX + found["id"]])
            return {"success": True, "hidden": True}
        require_admin(request)
        old = _user_template(bare)
        if old is None:
            raise HTTPException(404, "No such persona")
        preset_manager.push_persona_history(bare, "delete", old)
        if not preset_manager.delete_user_template(bare):
            raise HTTPException(500, "Failed to delete persona")
        return {"success": True, "deleted": True}

    @router.post("/api/personas/{pid}/restore")
    async def restore_persona(pid: str, request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        """Unhide built-in (caller's own list)."""
        from src.agent.personas import registry as personas
        found = personas.builtin(pid)
        if not found:
            raise HTTPException(400, "Only built-in personas are hidden")
        owner = effective_user(request) or user or ""
        preset_manager.update_persona_state(owner, hidden_remove=[personas.PREFIX + found["id"]])
        return {"success": True}

    @router.get("/api/personas/{pid}/history")
    async def persona_history(pid: str, user: str = Depends(require_user)) -> Dict[str, Any]:
        from src.agent.personas import registry as personas
        key = (personas.builtin(pid) or {}).get("id") or personas.bare_id(pid)
        return {"history": [{"ts": e.get("ts"), "action": e.get("action"),
                             "name": (e.get("state") or {}).get("name") or ""}
                            for e in preset_manager.persona_history(key)]}

    @router.post("/api/personas/{pid}/undo")
    async def undo_persona(pid: str, _admin: None = Depends(require_admin)) -> Dict[str, Any]:
        """Restore version before last edit / reset / create / delete."""
        from src.agent.personas import registry as personas
        found = personas.builtin(pid)
        key = found["id"] if found else personas.bare_id(pid)
        entry = preset_manager.pop_persona_history(key)
        if entry is None:
            raise HTTPException(404, "Nothing to undo")
        state = entry.get("state")
        try:
            if found:
                ok = preset_manager.set_persona_override(
                    key, personas.with_lens_bases(key, personas.restorable(state), state) if state else None)
            elif state is None:
                ok = preset_manager.delete_user_template(key)
            else:
                ok = preset_manager.save_user_template({**state, "id": key})
        except Exception:
            logger.exception("Persona undo failed")
            ok = False
        if not ok:
            preset_manager.restore_persona_history(key, entry)
            raise HTTPException(500, "Failed to undo")
        exists = bool(found) or _user_template(key) is not None
        return {"success": True, "action": entry.get("action"),
                "persona": _persona_out(key) if exists else None}

    @router.get("/api/presets/groups")
    async def get_group_presets():
        return {"groups": preset_manager.get_group_presets()}

    @router.post("/api/presets/groups")
    async def save_group_presets(request: Request, _admin: None = Depends(require_admin)):
        data = await json_object(request)
        preset_manager.save_group_presets(data.get("groups", []))
        return {"ok": True}

    @router.post("/api/presets/groups/add")
    async def add_group_preset(request: Request, _admin: None = Depends(require_admin)):
        data = await json_object(request)
        preset = data.get("preset") if isinstance(data, dict) else None
        if not isinstance(preset, dict) or not isinstance(preset.get("participants"), list):
            raise HTTPException(400, "preset with participants is required")
        try:
            added = preset_manager.add_group_preset(preset)
        except OSError:
            raise HTTPException(500, "Could not save the presets.")
        return {"ok": True, "added": added}

    @router.post("/api/presets/groups/remove")
    async def remove_group_preset(request: Request, _admin: None = Depends(require_admin)):
        data = await json_object(request)
        try:
            out = preset_manager.remove_group_preset(str(data.get("key") or ""))
        except OSError:
            raise HTTPException(500, "Could not save the presets.")
        if out is None:
            raise HTTPException(404, "That preset is gone already.")
        return {"ok": True, "undo": out}

    @router.post("/api/presets/groups/restore")
    async def restore_group_preset(request: Request, _admin: None = Depends(require_admin)):
        data = await json_object(request)
        preset = data.get("preset")
        if not isinstance(preset, dict):
            raise HTTPException(400, "preset is required")
        try:
            put = preset_manager.restore_group_preset(preset, int(data.get("index") or 0), data.get("after"))
        except OSError:
            raise HTTPException(500, "Could not save the presets.")
        return {"ok": True, "restored": put}

    return router


def setup_persona_switch_routes(preset_manager, session_manager) -> APIRouter:
    """Switch chat persona (with handoff card); undo switch."""
    from src.chat.routes.sessions import get_owned_session_or_404
    router = APIRouter(tags=["personas"])

    def _session(request: Request, session_id: str):
        return get_owned_session_or_404(request, session_id, session_manager)

    def _owner(request: Request, sess) -> str:
        return effective_user(request) or getattr(sess, "owner", None) or ""

    @router.post("/api/personas/switch")
    async def switch_persona(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        from src.agent.personas import handoff as persona_handoff
        data = await json_object(request, required=False)
        session_id = str((data or {}).get("session_id") or "")
        persona = str((data or {}).get("persona") or "")
        if not session_id or not persona:
            raise HTTPException(400, "session_id and persona are required")
        sess = _session(request, session_id)
        return persona_handoff.switch(session_manager, sess, _owner(request, sess), persona, preset_manager)

    @router.get("/api/personas/handoff/{session_id}/{marker_id}")
    async def get_handoff(request: Request, session_id: str, marker_id: str,
                          user: str = Depends(require_user)) -> Dict[str, Any]:
        from src.agent.personas import handoff as persona_handoff
        sess = _session(request, session_id)
        marker = persona_handoff.get_marker(sess, marker_id)
        if not marker:
            raise HTTPException(404, "No such handoff")
        return marker

    @router.post("/api/personas/handoff/{session_id}/{marker_id}/undo")
    async def undo_handoff(request: Request, session_id: str, marker_id: str,
                           user: str = Depends(require_user)) -> Dict[str, Any]:
        from src.agent.personas import handoff as persona_handoff
        sess = _session(request, session_id)
        try:
            return persona_handoff.undo(session_manager, sess, _owner(request, sess), marker_id, preset_manager)
        except KeyError as e:
            raise HTTPException(404, str(e))

    return router
