"""One error shape for HTTP errors.

Adds ``error_code`` + ``message``; no top-level ``error`` key (string elsewhere).
"""
from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

STATUS_CODES = {
    400: "bad_request", 401: "not_authenticated", 403: "forbidden", 404: "not_found",
    405: "method_not_allowed", 406: "not_acceptable", 408: "timeout", 409: "conflict", 410: "gone",
    413: "too_large", 415: "unsupported_media_type", 422: "validation_error", 423: "locked",
    428: "precondition_required", 429: "rate_limited", 500: "server_error", 501: "not_implemented",
    502: "bad_gateway", 503: "unavailable", 504: "timeout", 507: "disk_full",
}


def code_for(status: int, detail: Any = None) -> str:
    if isinstance(detail, dict):
        own = detail.get("code") or detail.get("error_code")
        if isinstance(own, str) and own.strip():
            return own.strip().lower()[:64]
    return STATUS_CODES.get(int(status), f"http_{int(status)}")


def message_for(detail: Any, status: int) -> str:
    if isinstance(detail, str) and detail.strip():
        return detail
    if isinstance(detail, dict):
        for key in ("message", "error", "detail", "reason"):
            if isinstance(detail.get(key), str) and detail[key].strip():
                return detail[key]
    if isinstance(detail, list) and detail and isinstance(detail[0], dict):
        msg = str(detail[0].get("msg") or "")
        loc = [str(p) for p in detail[0].get("loc") or () if p not in ("body", "query", "path")]
        return f"{'.'.join(loc)}: {msg}" if loc and msg else msg or "The request is not valid"
    try:
        from http import HTTPStatus
        return HTTPStatus(int(status)).phrase
    except ValueError:
        return "Request failed"


def shaped(body: dict, status: int) -> dict:
    """``body`` plus ``error_code`` / ``message``; existing keys win."""
    detail = body.get("detail")
    out = dict(body)
    out.setdefault("error_code", code_for(status, detail))
    out.setdefault("message", message_for(detail, status))
    return out


def install(app) -> None:
    from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import JSONResponse
    from starlette.exceptions import HTTPException as StarletteHTTPException

    def _reshape(response, status: int):
        if not isinstance(response, JSONResponse):
            return response
        try:
            body = json.loads(response.body)
        except ValueError:
            return response
        if not isinstance(body, dict):
            return response
        headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-length", "content-type")}
        return JSONResponse(shaped(body, status), status_code=status, headers=headers)

    async def _http(request, exc: StarletteHTTPException):
        return _reshape(await http_exception_handler(request, exc), exc.status_code)

    async def _validation(request, exc: RequestValidationError):
        return _reshape(await request_validation_exception_handler(request, exc), 422)

    app.add_exception_handler(StarletteHTTPException, _http)
    app.add_exception_handler(RequestValidationError, _validation)


def server_error(message: str, exc: BaseException, *, status: int = 500):
    """5xx for an unexpected failure. Logs the exception; the client gets ``message`` (names the action), never the
    exception text (paths, SQL, hosts)."""
    from fastapi import HTTPException
    logger.error("%s: %s", message, type(exc).__name__, exc_info=exc)
    return HTTPException(status, message)
