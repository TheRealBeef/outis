import os
import secrets
from collections.abc import Mapping

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response
from starlette.routing import get_route_path

from core import hooks
from core.owner_identity import INTERNAL_TOOL_USER, auth_disabled
from src.constants import DOC_SHARE_PUBLIC_CSP


# Per-process tool loopback token; never persisted.
INTERNAL_TOOL_TOKEN = os.environ.get("OUTIS_INTERNAL_TOKEN") or secrets.token_hex(32)
INTERNAL_TOOL_HEADER = "X-Outis-Internal-Token"

PYODIDE_CDN_SOURCE = "https://cdn.jsdelivr.net/pyodide/"


def get_application_route_path(scope: Mapping[str, object]) -> str:
    """App-relative route path (no ASGI root_path)."""
    return get_route_path(scope)


def with_asgi_root_path(scope: Mapping[str, object], path: str) -> str:
    """Prefix app path for client-facing redirect."""
    root_path = scope.get("root_path", "")
    if not isinstance(root_path, str) or not root_path:
        return path
    return f"{root_path.rstrip('/')}{path}"


def path_is_route_or_child(path: str, prefix: str) -> bool:
    """``path`` is ``prefix`` or below it."""
    return path == prefix or path.startswith(prefix + "/")


def is_cors_preflight(method: str, headers) -> bool:
    """Genuine CORS preflight; must reach CORSMiddleware."""
    return method == "OPTIONS" and "access-control-request-method" in headers


def require_admin(request: Request):
    """403 unless admin, auth disabled, or internal-tool token."""
    try:
        hdr = request.headers.get(INTERNAL_TOOL_HEADER)
        if hdr and secrets.compare_digest(hdr, INTERNAL_TOOL_TOKEN):
            return
        if getattr(request.state, "current_user", None) == INTERNAL_TOOL_USER:
            return
    except Exception:
        pass

    auth_mgr = getattr(request.app.state, "auth_manager", None)
    if auth_disabled():
        return
    if not auth_mgr or not auth_mgr.is_configured:
        raise HTTPException(403, "Admin only")
    user = getattr(request.state, "current_user", None)
    if not user or not auth_mgr.is_admin(user):
        raise HTTPException(403, "Admin only")


def is_admin_request(request: Request) -> bool:
    """``require_admin`` as a yes/no (UI ``can_edit`` flags)."""
    try:
        require_admin(request)
    except HTTPException:
        return False
    return True


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Standard security headers on every response."""

    async def dispatch(self, request: Request, call_next) -> Response:
        nonce = secrets.token_hex(16)
        request.state.csp_nonce = nonce

        response = await call_next(request)
        path = get_application_route_path(request.scope)

        is_document_pdf_preview = path.startswith("/api/document/") and path.endswith("/render-pdf")
        is_report = path.startswith("/api/research/report/")
        is_doc_share = path.startswith("/share/d/")

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=()"

        is_https = (
            request.url.scheme == "https"
            or request.headers.get("X-Forwarded-Proto") == "https"
        )
        if is_https:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        if is_doc_share:
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Content-Security-Policy"] = DOC_SHARE_PUBLIC_CSP
        elif is_report:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; "
                "font-src 'self'; "
                "img-src 'self' data: blob: https:; "
                "connect-src 'self'; "
                "frame-ancestors 'none'"
            )
        elif is_document_pdf_preview:
            response.headers["X-Frame-Options"] = "SAMEORIGIN"
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; "
                "frame-ancestors 'self'"
            )
        else:
            own = response.headers.get("Content-Security-Policy", "")
            response.headers["X-Frame-Options"] = "SAMEORIGIN" if "frame-ancestors 'self'" in own else "DENY"
            # Inline styles allowed; visual risk only.  route's own sandbox CSP wins.
            response.headers.setdefault("Content-Security-Policy", (
                "default-src 'self'; "
                f"script-src 'self' 'nonce-{nonce}' 'wasm-unsafe-eval' {PYODIDE_CDN_SOURCE}; "
                "style-src 'self' 'unsafe-inline'; "
                "font-src 'self'; "
                "img-src 'self' data: blob: https:; "
                "media-src 'self' blob:; "
                f"connect-src 'self' {PYODIDE_CDN_SOURCE}; "
                "frame-src 'self'; "
                "object-src 'none'; "
                "base-uri 'self'; "
                "form-action 'self'; "
                "frame-ancestors 'none'"
            ))
        if path.startswith("/api/") and getattr(request, "method", "GET") in ("GET", "HEAD"):
            response.headers.setdefault("Cache-Control", "no-cache")
        return response


# ──  cross-site request gate ── Unsafe cookie /api/ requests must be same-origin (sibling subdomains).
# OUTIS_CSRF_GATE=0 disables.
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _netloc(value: str) -> str:
    from urllib.parse import urlsplit
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw if "//" in raw else f"//{raw}")
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return ""
    if not host:
        return ""
    if ":" in host:
        host = f"[{host}]"
    if port and not ((parts.scheme == "https" and port == 443) or (parts.scheme == "http" and port == 80)
                     or (not parts.scheme and port in (80, 443))):
        return f"{host}:{port}"
    return host


def cross_site_refusal(method: str, path: str, headers: Mapping[str, str], public_url: str = "") -> str | None:
    """Reason request looks cross-site, or None."""
    if str(os.environ.get("OUTIS_CSRF_GATE", "")).strip().lower() in {"0", "false", "no", "off"}:
        return None
    if str(method or "").upper() not in _UNSAFE_METHODS or not path_is_route_or_child(path, "/api"):
        return None
    if str(headers.get("authorization") or "").lower().startswith(("bearer ", "device ")) \
            or headers.get("x-api-key") or headers.get(INTERNAL_TOOL_HEADER.lower()):
        return None
    site = str(headers.get("sec-fetch-site") or "").strip().lower()
    if site in {"cross-site", "same-site"}:
        return "Cross-site request refused."
    origin = headers.get("origin")
    if origin is None:
        return None
    mine = {_netloc(headers.get("host") or ""), _netloc(public_url)}
    forwarded = str(headers.get("x-forwarded-host") or "").split(",")[0]
    mine.add(_netloc(forwarded))
    mine.discard("")
    if origin.strip().lower() == "null" or _netloc(origin) not in mine:
        return "Cross-site request refused."
    return None


class CrossSiteRequestMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        public_url = ""
        if request.method.upper() in _UNSAFE_METHODS:
            public_url = str(next(iter(hooks.run("app_public_url")), "") or "")
        reason = cross_site_refusal(request.method, get_application_route_path(request.scope),
                                    request.headers, public_url)
        if reason:
            from starlette.responses import JSONResponse
            return JSONResponse(status_code=403, content={"detail": reason})
        return await call_next(request)


class ApiETagMiddleware:
    """Weak ETag on GET /api/ JSON bodies >= ``API_ETAG_MIN_BYTES``; matching If-None-Match -> 304.
    Saves the transfer (big trees / lists over slow links), not the server work. Streams untouched."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope.get("method") != "GET"
                or not scope.get("path", "").startswith("/api/")):
            return await self.app(scope, receive, send)
        from src.constants import API_ETAG_MIN_BYTES
        start = {}
        chunks = []
        passthrough = {"on": False}

        async def _send(msg):
            if passthrough["on"]:
                return await send(msg)
            if msg["type"] == "http.response.start":
                headers = {k.lower(): v for k, v in msg.get("headers", [])}
                ctype = headers.get(b"content-type", b"")
                if (msg.get("status") != 200 or not ctype.startswith(b"application/json")
                        or b"etag" in headers or int(headers.get(b"content-length", b"0") or 0) < API_ETAG_MIN_BYTES):
                    passthrough["on"] = True
                    return await send(msg)
                start.update(msg)
                return None
            if msg["type"] == "http.response.body":
                chunks.append(msg.get("body", b""))
                if msg.get("more_body"):
                    return None
                import hashlib
                body = b"".join(chunks)
                digest = lambda: hashlib.blake2b(body, digest_size=12).hexdigest().encode()  # noqa: E731
                if len(body) > (1 << 20):
                    import asyncio
                    digest_hex = await asyncio.to_thread(digest)
                else:
                    digest_hex = digest()
                tag = b'W/"' + digest_hex + b'"'
                want = dict((k.lower(), v) for k, v in scope.get("headers", [])).get(b"if-none-match", b"")
                headers = [(k, v) for k, v in start.get("headers", []) if k.lower() != b"content-length"]
                headers.append((b"etag", tag))
                if want and tag in [t.strip() for t in want.split(b",")]:
                    keep = {b"etag", b"cache-control", b"vary", b"set-cookie"}
                    await send({"type": "http.response.start", "status": 304,
                                "headers": [(k, v) for k, v in headers if k.lower() in keep]})
                    return await send({"type": "http.response.body", "body": b""})
                headers.append((b"content-length", str(len(body)).encode()))
                await send({"type": "http.response.start", "status": 200, "headers": headers})
                return await send({"type": "http.response.body", "body": body})
            return await send(msg)

        return await self.app(scope, receive, _send)
