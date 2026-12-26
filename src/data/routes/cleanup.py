"""Session cleanup routes."""
import logging
from fastapi import APIRouter, HTTPException, Request
from src.data.cleanup import get_cleanup_preview, cleanup_sessions
from core.deps import get_current_user

logger = logging.getLogger(__name__)

def setup_cleanup_routes(session_manager):
    """Build cleanup router."""
    router = APIRouter(prefix="/api/cleanup")

    @router.get("/preview")
    async def cleanup_preview(request: Request):
        """Dry run: sessions to archive/delete, est. space saved."""
        user = get_current_user(request)
        try:
            preview = await get_cleanup_preview(owner=user)
            return preview
        except Exception as e:
            logger.error(f"Cleanup preview failed: {e}")
            raise HTTPException(500, "Cleanup preview generation failed")

    @router.post("")
    async def cleanup_endpoint(request: Request):
        """Archive idle 7d+; delete archived, unimportant, idle 14d+, <10 msgs."""
        user = get_current_user(request)
        try:
            archived_count, deleted_count, space_freed_mb = await cleanup_sessions(session_manager, owner=user)
            return {
                "archived_count": archived_count,
                "deleted_count": deleted_count,
                "space_freed_mb": round(space_freed_mb, 2)
            }
        except Exception as e:
            logger.error(f"Cleanup failed: {e}")
            raise HTTPException(500, "Cleanup operation failed")

    return router
