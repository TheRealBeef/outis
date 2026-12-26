"""GET /api/app/spec (src/app/spec.py), ETag-cached, signed-in."""
from fastapi import APIRouter, Request
from fastapi.responses import Response

from core.deps import require_user


def setup_app_spec_routes() -> APIRouter:
    router = APIRouter(prefix="/api/app", tags=["app"])

    @router.get("/spec")
    async def app_spec(request: Request):
        from src.app import spec
        require_user(request)
        body, etag = spec.body_and_etag()
        headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
        if spec.etag_matches(request.headers.get("if-none-match"), etag):
            return Response(status_code=304, headers=headers)
        return Response(content=body, media_type="application/json", headers=headers)

    return router
