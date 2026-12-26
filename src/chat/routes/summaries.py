"""/recap cards and compaction summaries."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from src.chat.routes.sessions import _reject_compact_during_active_run, get_owned_session_or_404, verify_session_owner
from core.deps import effective_user, require_chat_api_token_scope
from core.request_body import json_object

logger = logging.getLogger(__name__)


def setup_summary_routes(session_manager):
    router = APIRouter(prefix="/api/session", tags=["summaries"],
                       dependencies=[Depends(require_chat_api_token_scope)])

    def _session(request: Request, session_id: str):
        return get_owned_session_or_404(request, session_id, session_manager)

    @router.get("/{session_id}/summaries")
    async def list_summaries(request: Request, session_id: str):
        """``{"draft": pinned recap or null, "summaries": [...]}``."""
        from src.chat import summaries as chat_summaries
        verify_session_owner(request, session_id)
        return {"draft": chat_summaries.latest_draft(session_id),
                "summaries": chat_summaries.list_for(session_id)}

    @router.post("/{session_id}/recap")
    async def recap(request: Request, session_id: str):
        """Recap whole chat. Optional ``{"focus": "..."}``."""
        from src.chat import summaries as chat_summaries
        session = _session(request, session_id)
        _reject_compact_during_active_run(session_id)
        focus = str((await json_object(request, required=False)).get("focus") or "")[:500]
        owner = getattr(session, "owner", None) or effective_user(request)
        try:
            return {"draft": await chat_summaries.create_recap(session, owner, focus)}
        except ValueError as e:
            raise HTTPException(400, str(e))
        except Exception as e:
            logger.error("Recap failed for %s: %s", session_id, e)
            raise HTTPException(502, "The summary model did not answer; try again in a moment.")

    @router.post("/{session_id}/summaries/{summary_id}/use")
    async def use(request: Request, session_id: str, summary_id: str):
        """Recap becomes context; covered turns archived."""
        from src.chat import summaries as chat_summaries
        session = _session(request, session_id)
        _reject_compact_during_active_run(session_id)
        try:
            return chat_summaries.use_recap(session, summary_id)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @router.put("/{session_id}/summaries/{summary_id}")
    async def edit(request: Request, session_id: str, summary_id: str):
        """Save ``{"content"}``; active summary's context message follows."""
        from src.chat import summaries as chat_summaries
        session = _session(request, session_id)
        content = str((await json_object(request, required=False)).get("content") or "")
        if len(content) > 60000:
            raise HTTPException(400, "Summary too long")
        try:
            return {"summary": chat_summaries.edit(session, summary_id, content)}
        except ValueError as e:
            raise HTTPException(400, str(e))

    @router.post("/{session_id}/summaries/{summary_id}/dismiss")
    async def dismiss(request: Request, session_id: str, summary_id: str):
        from src.chat import summaries as chat_summaries
        verify_session_owner(request, session_id)
        if not chat_summaries.dismiss(session_id, summary_id):
            raise HTTPException(404, "No open recap card")
        return {"ok": True}

    @router.get("/{session_id}/summaries/{summary_id}/originals")
    async def originals(request: Request, session_id: str, summary_id: str):
        """Archived messages a summary replaced; display only."""
        from src.chat import summaries as chat_summaries
        verify_session_owner(request, session_id)
        return {"messages": chat_summaries.originals(session_id, summary_id)}

    return router
