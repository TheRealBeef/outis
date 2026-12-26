"""An ``agent:run`` API token or a signed-in user."""
from __future__ import annotations

import json
import logging
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.constants import API_TOKEN_RUN_SCOPE, RUN_API_MAX_BODY_BYTES, RUN_API_MAX_REQUEST_BYTES

logger = logging.getLogger(__name__)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


async def _capped_body(request: Request) -> bytes:
    """Body counted while it streams (chunked requests carry no length); OverflowError past the cap."""
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > RUN_API_MAX_REQUEST_BYTES:
            raise OverflowError
        chunks.append(chunk)
    return b"".join(chunks)


def setup_run_routes(vision_check=None) -> APIRouter:
    """``vision_check(model, url) -> bool``: the app's image-input check (documents need it)."""
    from src.agent import run_api
    if vision_check is not None:
        run_api.set_vision_check(vision_check)
    router = APIRouter(prefix="/api/v1", tags=["run"])

    @router.post("/run")
    async def run(request: Request):
        from core.deps import effective_user, is_delegated_credential, require_user
        from src.agent import run_api
        run_id = uuid.uuid4().hex
        delegated = is_delegated_credential(request)
        if delegated:
            if API_TOKEN_RUN_SCOPE not in set(getattr(request.state, "api_token_scopes", []) or []):
                return _error(403, "forbidden", f"API token is not scoped for {API_TOKEN_RUN_SCOPE}")
            owner = getattr(request.state, "api_token_owner", None)
            if not owner:
                return _error(403, "forbidden", "API token has no owner")
        else:
            require_user(request)
            owner = effective_user(request) or None
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > RUN_API_MAX_REQUEST_BYTES:
            return _error(413, "too_large", "Request is over 25 MB")
        ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
        try:
            raw = await _capped_body(request)
            if ctype == "multipart/form-data":
                # The parser reads the capped bytes, never the open stream
                request._body = raw
                form = await request.form(max_files=50, max_fields=10, max_part_size=RUN_API_MAX_BODY_BYTES)
                try:
                    field = form.get("request")
                    if hasattr(field, "read"):
                        field = (await field.read()).decode("utf-8", "replace")
                    body = json.loads(field) if isinstance(field, str) and field.strip() else None
                    files = []
                    for item in form.getlist("files"):
                        if not hasattr(item, "read"):
                            continue
                        files.append((item.filename or "", item.content_type or "", await item.read()))
                finally:
                    await form.close()
                if body is None:
                    return _error(400, "invalid_request", "Multipart field 'request' must hold the JSON body")
            else:
                body, files = json.loads(raw or b"null"), []
        except OverflowError:
            return _error(413, "too_large", "Request is over 25 MB")
        except ValueError:
            return _error(400, "invalid_request", "Body is not valid JSON")
        except Exception as exc:
            logger.info("Run %s: body refused: %s", run_id, type(exc).__name__)
            return _error(400, "invalid_request", "Could not read the multipart body")
        try:
            req = run_api.parse_request(body, files)
            logger.info("Run %s: start owner=%s documents=%s bytes=%s tools=%s ocr=%s schema=%s",
                        run_id, owner or "-", len(req.documents), sum(len(d.data) for d in req.documents),
                        bool(req.mcp_server), req.ocr, req.output_schema is not None)
            result = await run_api.execute(req, owner, run_id, delegated=delegated)
        except run_api.RunError as exc:
            logger.info("Run %s: %s %s", run_id, exc.status, exc.code)
            return _error(exc.status, exc.code, exc.message)
        return JSONResponse(result, headers={"X-Outis-Run-Id": run_id})

    return router
