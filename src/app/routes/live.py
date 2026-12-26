"""app-wide change feed for the signed-in web page (src/app/live_events.py)."""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from core.deps import effective_user, require_human, require_user


def setup_live_routes() -> APIRouter:
    router = APIRouter(prefix="/api/live", tags=["live"])

    @router.get("/events")
    async def live_events_stream(request: Request, since: str = ""):
        from src.app import live_events
        require_user(request)
        require_human(request, message="Only the signed-in page can open the live events stream.")
        sub = live_events.subscribe(effective_user(request) or "", since=since[:64] or None)
        return StreamingResponse(live_events.stream(sub), media_type="text/event-stream", headers={
            "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})

    return router
