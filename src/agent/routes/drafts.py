"""Draft card Save/Discard/Undo routes.

Owner-scoped; loopback/API tokens can't resolve (browser click = consent)."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core.deps import is_delegated_credential, require_user


class ResolveBody(BaseModel):
    decision: str
    args: Optional[Dict[str, Any]] = None
    remember: Optional[str] = None  # "chat" | "object": save and don't ask again
    result_id: Optional[str] = None
    session_id: Optional[str] = None
    on_conflict: Optional[str] = None
    card_digest: Optional[str] = None
    reason: Optional[str] = None
    resume: Optional[str] = None


class AmendBody(BaseModel):
    session_id: Optional[str] = None
    args: Optional[Dict[str, Any]] = None


class UndoBody(BaseModel):
    session_id: Optional[str] = None


def _guard(request: Request) -> str:
    from src.tools.runtime.authority import require_user_approval_request
    owner = require_user(request)
    require_user_approval_request(request)
    if is_delegated_credential(request):
        raise HTTPException(403, "API tokens cannot resolve draft cards.")
    return owner


def setup_draft_routes() -> APIRouter:
    from src.agent.draft_cards import cards as draft_cards

    router = APIRouter(prefix="/api/drafts", tags=["drafts"])

    @router.get("/skips")
    async def list_skips(request: Request):
        owner = require_user(request)
        return {"skips": draft_cards.list_skips(owner)}

    @router.delete("/skips/{skip_id}")
    async def revoke_skip(skip_id: int, request: Request):
        owner = _guard(request)
        if not draft_cards.revoke_skip(skip_id, owner):
            raise HTTPException(404, "Rule not found.")
        return {"ok": True}

    @router.get("/{draft_id}")
    async def get_draft(draft_id: str, request: Request):
        owner = require_user(request)
        row = draft_cards.get_draft(draft_id, owner)
        if row is None:
            raise HTTPException(404, "Draft not found.")
        payload = draft_cards.public_payload(row)
        from src.automations import review_updates
        payload["stale"] = (review_updates.is_stale(row) if review_updates.is_review_draft(row)
                            else draft_cards.is_stale(row))
        return payload

    @router.post("/{draft_id}/resolve")
    async def resolve_draft(draft_id: str, body: ResolveBody, request: Request):
        owner = _guard(request)
        if body.remember not in (None, "", "chat", "object"):
            raise HTTPException(400, "remember must be chat or object")
        if not body.session_id:
            raise HTTPException(400, "session_id is required.")
        if body.on_conflict not in (None, "", "new_version"):
            raise HTTPException(400, "on_conflict must be new_version")
        current = draft_cards.get_draft(draft_id, owner)
        if current is None or current.status != "pending":
            from core.exceptions import StaleDecision
            raise StaleDecision(ref=f"draft_cards:{draft_id}")
        try:
            from src.automations import review_updates
            if review_updates.is_review_draft(current):
                return await review_updates.resolve(
                    draft_id, owner=owner, session_id=body.session_id, decision=body.decision,
                    edited_args=body.args, result_id=body.result_id, expected_digest=body.card_digest)
            row = current
            out = await draft_cards.resolve(
                draft_id, owner=owner, session_id=body.session_id, decision=body.decision,
                edited_args=body.args, remember=body.remember or None, result_id=body.result_id,
                on_conflict=body.on_conflict or None, expected_digest=body.card_digest,
                reason=body.reason or "")
            from src.agent.draft_cards import resume as card_resume
            if card_resume.server_resume_wanted(out, body.resume):
                card_resume.spawn_server_resume(request, body.session_id, "draft", draft_id)
            if body.decision in ("save", "edited") and getattr(row, "tool", "") == "save_automation":
                from src.automations import wizard as automation_wizard
                automation_wizard.stop(owner, body.session_id)
            return out
        except draft_cards.DraftError as exc:
            raise HTTPException(exc.status, str(exc))

    @router.post("/{draft_id}/amend")
    async def amend_draft(draft_id: str, body: AmendBody, request: Request):
        """Change saved object from its card."""
        from src.agent.draft_cards import adapters as draft_adapters
        owner = _guard(request)
        if not body.session_id:
            raise HTTPException(400, "session_id is required.")
        try:
            return await draft_adapters.amend(draft_id, owner=owner, session_id=body.session_id,
                                              edited=body.args or {})
        except draft_cards.DraftError as exc:
            raise HTTPException(exc.status, str(exc))

    @router.post("/{draft_id}/undo")
    async def undo_draft(draft_id: str, request: Request, body: Optional[UndoBody] = None):
        owner = _guard(request)
        if body is None or not body.session_id:
            raise HTTPException(400, "session_id is required.")
        try:
            import asyncio
            return await asyncio.to_thread(draft_cards.undo, draft_id, owner=owner, session_id=body.session_id)
        except draft_cards.DraftError as exc:
            raise HTTPException(exc.status, str(exc))

    return router
