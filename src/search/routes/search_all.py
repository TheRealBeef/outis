"""GET /api/search/all, Ctrl+K search (src/search/search_all.py)."""
import asyncio

from fastapi import APIRouter, Query, Request

from core.deps import effective_user, get_current_user


def setup_search_all_routes():
    router = APIRouter(prefix="/api/search", tags=["search"])

    @router.get("/all")
    async def search_all(request: Request, q: str = Query(default=""),
                         limit: int = Query(default=5, ge=1, le=25), kinds: str = Query(default="")):
        """``{"groups": [{"kind", "items": [{kind, id, title, snippet, detail, ref_kind, path}]}]}``."""
        from src.search import search_all as sa
        wanted = [k.strip() for k in kinds.split(",") if k.strip()] or None
        return await asyncio.to_thread(sa.search_all, get_current_user(request), q, limit=limit,
                                       kinds=wanted, chat_owner=effective_user(request))

    return router
