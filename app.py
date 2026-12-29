from core.off_loop import off_loop
import hashlib
import mimetypes
import os
import re
import sys
import asyncio
import time
import shutil
import socket

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())


def register_static_mime_types() -> None:
    """Force JS MIME types; stale Windows registry breaks ES modules."""

    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("application/javascript", ".mjs")


register_static_mime_types()

if os.name == "nt":
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS", "1")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from src.models.onnx_runtime import quiet_env as _ort_quiet_env
_ort_quiet_env()

from dotenv import load_dotenv
load_dotenv(encoding="utf-8-sig")

from core import server_tick as _server_tick
_server_tick.install()

import asyncio
import logging
import secrets
from datetime import datetime, timezone
from typing import Dict

from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.gzip import GZipMiddleware

from src.constants import (
    BASE_DIR, STATIC_DIR, SESSIONS_FILE,
    REQUEST_TIMEOUT, OPENAI_API_KEY, AUTH_FILE,
)
from core.database import SessionLocal, ApiToken
from core.middleware import (
    CrossSiteRequestMiddleware,
    SecurityHeadersMiddleware,
    get_application_route_path,
    is_cors_preflight,
    path_is_route_or_child,
    with_asgi_root_path,
)
from core.auth import AuthManager, normalize_known_username
from core.log_safety import redact_url
from core.exceptions import (
    SessionNotFoundError, InvalidFileUploadError,
    LLMServiceError, WebSearchError,
)

import bcrypt as _bcrypt

from src.app.helpers import abs_join, serve_html_with_nonce
from core.owner_identity import auth_disabled
from starlette.responses import RedirectResponse

# ── LOGGING ───────────────────────────────────────────────────────────────
import logging.handlers
from src.constants import DATA_DIR, API_TOKEN_PREFIXES

_root_logger = logging.getLogger()
_root_logger.setLevel(logging.INFO)
_formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')

for _h in list(_root_logger.handlers):
    _root_logger.removeHandler(_h)

_console_h = logging.StreamHandler()
_console_h.setFormatter(_formatter)
_root_logger.addHandler(_console_h)

try:
    _log_dir = os.path.join(DATA_DIR, "logs")
    os.makedirs(_log_dir, exist_ok=True)
    _log_file = os.path.join(_log_dir, "app.log")

    _file_h = logging.handlers.RotatingFileHandler(
        _log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    _file_h.setFormatter(_formatter)
    _root_logger.addHandler(_file_h)
except Exception as e:
    _root_logger.warning(f"Failed to initialize file logging handler (falling back to console-only): {e}")

from core.log_safety import install as _install_log_redaction
_install_log_redaction()

logger = logging.getLogger(__name__)

try:
    from src.settings.env import warn_legacy_env as _warn_legacy_env
    _warn_legacy_env()
except Exception:
    logger.debug("Legacy env check failed", exc_info=True)

# ── APP ───────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Outis",
    description="Self-hosted AI chat, agents, projects, and more",
    version="1.0.0",
)

# ── CORS ──────────────────────────────────────────────────────────────────
CORS_ALLOW_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]
allowed_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost,http://127.0.0.1").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=CORS_ALLOW_METHODS,
    allow_headers=[
        "Accept",
        "Authorization",
        "Content-Type",
        "X-API-Key",
        "X-Auth-Token",
        "X-Outis-Internal-Token",
        "X-Outis-Owner",
        "X-Requested-With",
        "X-TZ-Offset",
    ],
)

from core.middleware import ApiETagMiddleware  # noqa: E402
app.add_middleware(ApiETagMiddleware)

# ── RESPONSE COMPRESSION (gzip) ───────────────────────────────────────────
# SSE never buffered
if os.getenv("RESPONSE_COMPRESSION_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}:
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)

# ── SECURITY HEADERS MIDDLEWARE ───────────────────────────────────────────
app.add_middleware(SecurityHeadersMiddleware)
# Refuse cross-origin cookie-authed unsafe /api/ calls
app.add_middleware(CrossSiteRequestMiddleware)


# ── REQUEST TIMEOUT (FALLBACK FOR HUNG HANDLERS) ──────────────────────────
import asyncio as _asyncio
from starlette.middleware.base import BaseHTTPMiddleware as _BaseHTTPMiddleware
from starlette.responses import JSONResponse as _JSONResponse

REQUEST_HARD_TIMEOUT = float(os.getenv("REQUEST_HARD_TIMEOUT", "45"))
_TIMEOUT_EXEMPT_PREFIXES = (
    "/api/chat",
    "/api/events/stream",
    "/api/research",
    "/api/model/probe",
    "/api/model-endpoints",
    "/api/upload",
    "/api/image",
    "/api/memory/audit",
    # Own limits; cancel would orphan work
    "/api/documents/import-office",
    "/api/integrations/ticktick/sync",
    "/api/data/import",
    "/api/lookout/pane/review",
    "/api/lookout/pane/ask",
    "/api/visuals/fill",
    "/api/block-edit",
    "/api/diagrams/markdown-zip",
    "/api/email/messages-download-bulk",
    "/api/skills/actions/",
    "/api/skills/assist",
    "/api/skills/from-chat",
    "/api/trust/check",
    "/api/stt/transcribe",
    "/api/tts/synthesize",
    "/api/speech/assets/",
)
_TIMEOUT_EXEMPT_RE = re.compile(r"^/api/document/[^/]+/(?:convert-original/|print-pdf$)"
                                r"|^/api/model-hosts/[^/]+/(?:load|unload|switch)$"
                                r"|^/api/session/[^/]+/compact$")


class _RequestTimeoutMiddleware(_BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        path = request.url.path or ""
        if any(path.startswith(p) for p in _TIMEOUT_EXEMPT_PREFIXES) or _TIMEOUT_EXEMPT_RE.match(path):
            return await call_next(request)
        try:
            return await _asyncio.wait_for(call_next(request), timeout=REQUEST_HARD_TIMEOUT)
        except _asyncio.TimeoutError:
            return _JSONResponse(
                {"detail": f"Request exceeded {REQUEST_HARD_TIMEOUT:.0f}s timeout"},
                status_code=504,
            )


class _InteractiveActivityMiddleware(_BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        from src.models.interactive_gate import should_track_interactive_request, track_interactive_request

        path = request.url.path or ""
        if not should_track_interactive_request(path, request.method):
            return await call_next(request)
        async def _stop_background():
            try:
                await automation_scheduler.preempt_for_foreground(reason=f"foreground request {request.method} {path}")
            except Exception:
                logging.getLogger("app.foreground_gate").debug("foreground automation stop failed", exc_info=True)
        asyncio.create_task(_stop_background())
        async with track_interactive_request(path, request.method):
            return await call_next(request)


class _SlowRequestLogMiddleware(_BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = getattr(response, "status_code", 0) or 0
            return response
        finally:
            elapsed = time.perf_counter() - start
            try:
                threshold = float(os.getenv("OUTIS_SLOW_REQUEST_LOG_SECONDS", "0.75") or "0.75")
            except Exception:
                threshold = 0.75
            if elapsed >= threshold:
                logging.getLogger("app.slow_request").warning(
                    "slow_request method=%s path=%s status=%s elapsed=%.3fs",
                    request.method,
                    request.url.path,
                    status,
                    elapsed,
                )


app.add_middleware(_RequestTimeoutMiddleware)
app.add_middleware(_InteractiveActivityMiddleware)
app.add_middleware(_SlowRequestLogMiddleware)

# ── AUTH ──────────────────────────────────────────────────────────────────
from src.app.routes.auth import (
    setup_auth_routes, session_token, uses_legacy_session_cookie, reissue_session_cookie,
    reissued_cookie_max_age,
)

auth_manager = AuthManager()
app.state.auth_manager = auth_manager
AUTH_ENABLED = not auth_disabled()
LOCALHOST_BYPASS = os.getenv("LOCALHOST_BYPASS", "false").lower() == "true"
if LOCALHOST_BYPASS:
    logger.warning("LOCALHOST_BYPASS is enabled, loopback requests bypass authentication. Do not expose this instance to a network.")

if AUTH_ENABLED:
    AUTH_EXEMPT_EXACT = {
        "/api/auth/setup",
        "/api/auth/signup",
        "/api/auth/login",
        "/api/auth/logout",
        "/api/auth/status",
        "/api/auth/policy",
        "/api/auth/device/login",
        "/api/auth/integrations/presets",
        "/api/health",
        "/api/version",
        "/login",
        "/favicon.ico",
    }
    AUTH_EXEMPT_PREFIXES = ["/static"]
    import re as _re
    AUTH_EXEMPT_PATTERNS = [
        _re.compile(r"^/api/automations/[^/]+/webhook/[^/]+/?$"),
        _re.compile(r"^/api/meters/[^/]+/webhook/[^/]+/?$"),
        _re.compile(r"^/api/podcast/[^/]+/(?:feed\.xml|audio/[^/]+)$"),
        _re.compile(r"^/share/d/[A-Za-z0-9_-]{1,200}(?:/comments)?/?$"),
        _re.compile(r"^/share/?$"),
        _re.compile(r"^/(?:carddav(?:/.*)?|\.well-known/carddav/?)$"),
    ]

    def _is_auth_exempt(path: str) -> bool:
        if path in AUTH_EXEMPT_EXACT:
            return True
        if any(path_is_route_or_child(path, p) for p in AUTH_EXEMPT_PREFIXES):
            return True
        return any(p.match(path) for p in AUTH_EXEMPT_PATTERNS)

    _token_cache: dict = {}
    _token_cache_lock = _asyncio.Lock()
    _token_cache_dirty = True

    def _token_cache_invalidate():
        nonlocal_dict = app.state.__dict__
        nonlocal_dict["_token_cache_dirty"] = True
    app.state.invalidate_token_cache = _token_cache_invalidate
    app.state._token_cache = _token_cache
    app.state._token_cache_dirty = True

    def _refresh_token_cache():
        """Rebuild prefix map from DB."""
        global _token_cache
        from collections import defaultdict
        new_map = defaultdict(list)
        with SessionLocal() as db:
            rows = db.query(ApiToken).filter(ApiToken.is_active == True).all()
            for r in rows:
                owner_key = normalize_known_username(auth_manager.users, getattr(r, "owner", None))
                if not owner_key:
                    logger.warning(
                        "Ignoring active API token '%s' for unknown auth user '%s'",
                        getattr(r, "id", ""),
                        getattr(r, "owner", None),
                    )
                    continue
                scopes = [s.strip() for s in (getattr(r, "scopes", "") or "chat").split(",") if s.strip()]
                new_map[r.token_prefix].append((r.id, r.token_hash, owner_key, scopes))
        _token_cache = dict(new_map)
        app.state._token_cache = _token_cache
        app.state._token_cache_dirty = False

    # Proxy headers: tunnels connect from loopback, so loopback alone untrusted.
    _PROXY_FWD_HEADERS = (
        "cf-connecting-ip", "cf-ray", "cf-visitor",
        "x-forwarded-for", "x-forwarded-host", "x-real-ip", "forwarded",
    )

    def _is_trusted_loopback(request: Request) -> bool:
        """Direct loopback without proxy headers; tunnels would bypass auth."""
        host = request.client.host if request.client else None
        if host not in ("127.0.0.1", "::1"):
            return False
        for _h in _PROXY_FWD_HEADERS:
            if request.headers.get(_h):
                return False
        return True

    class AuthMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next):
            path = get_application_route_path(request.scope)
            if is_cors_preflight(request.method, request.headers):
                return await call_next(request)
            if _is_auth_exempt(path):
                return await call_next(request)
            try:
                from core.middleware import INTERNAL_TOOL_HEADER, INTERNAL_TOOL_TOKEN as _ITT, INTERNAL_TOOL_USER
                _hdr = request.headers.get(INTERNAL_TOOL_HEADER)
                if _hdr and secrets.compare_digest(_hdr, _ITT) and _is_trusted_loopback(request):
                    _impersonate = (request.headers.get("X-Outis-Owner") or "").strip()
                    _auth_mgr = getattr(request.app.state, "auth_manager", None) or auth_manager
                    if _impersonate and _impersonate in getattr(_auth_mgr, "users", {}):
                        request.state.current_user = _impersonate
                    else:
                        request.state.current_user = INTERNAL_TOOL_USER
                    request.state.api_token = False
                    return await call_next(request)
            except Exception as _e:
                logger.warning("Internal tool auth header check failed", exc_info=_e)
            try:
                from src.agent.wakeups import TICKET_HEADER as _WTH, peek_ticket as _peek_wake_ticket
                _wake_hdr = request.headers.get(_WTH)
                if _wake_hdr:
                    _wake = _peek_wake_ticket(_wake_hdr) if _is_trusted_loopback(request) else None
                    if _wake is None:
                        return JSONResponse(status_code=403, content={"error": "Invalid continuation ticket"})
                    if path != "/api/chat_stream":
                        return JSONResponse(status_code=403, content={"error": "Continuation tickets open chat turns only"})
                    _wake_auth = getattr(request.app.state, "auth_manager", None) or auth_manager
                    if _wake["owner"] and _wake["owner"] in {str(u).casefold() for u in getattr(_wake_auth, "users", {})}:
                        _wake_user = next(u for u in getattr(_wake_auth, "users", {}) if str(u).casefold() == _wake["owner"])
                        request.state.current_user = _wake_user
                    request.state.api_token = False
                    return await call_next(request)
            except Exception as _e:
                logger.warning("Continuation ticket check failed", exc_info=_e)
                return JSONResponse(status_code=403, content={"error": "Invalid continuation ticket"})
            if LOCALHOST_BYPASS and _is_trusted_loopback(request):
                return await call_next(request)
            if not auth_manager.is_configured:
                if not path.startswith("/api/"):
                    return RedirectResponse(
                        url=with_asgi_root_path(request.scope, "/login"),
                        status_code=302,
                    )
                return JSONResponse(status_code=401, content={"error": "Setup required"})

            # ── Bearer token auth (API tokens) ────────────────────────────────────────
            auth_header = request.headers.get("authorization", "")
            if auth_header.startswith(tuple("Bearer " + p for p in API_TOKEN_PREFIXES)):
                raw_token = auth_header[7:]
                if len(raw_token) < 12 or len(raw_token) > 100:
                    return JSONResponse(status_code=401, content={"error": "Invalid API token"})
                prefix = raw_token[:8]
                try:
                    if app.state._token_cache_dirty:
                        async with _token_cache_lock:
                            if app.state._token_cache_dirty:
                                await _asyncio.to_thread(_refresh_token_cache)
                    candidates = list(_token_cache.get(prefix, ()))
                    matched_id = None
                    matched_owner = None
                    matched_scopes = []
                    for tid, thash, owner, scopes in candidates:
                        if _bcrypt.checkpw(raw_token.encode(), thash.encode()):
                            matched_id = tid
                            matched_owner = owner
                            matched_scopes = scopes or []
                            break
                    if matched_id:
                        async def _touch_last_used(tid: str):
                            def _do():
                                with SessionLocal() as _db:
                                    _db.query(ApiToken).filter(ApiToken.id == tid).update(
                                        {"last_used_at": datetime.utcnow()}
                                    )
                                    _db.commit()
                            try:
                                await _asyncio.to_thread(_do)
                            except Exception as _e:
                                logger.debug("Failed to update token last_used_at", exc_info=_e)
                        _asyncio.create_task(_touch_last_used(matched_id))
                        request.state.current_user = "api"
                        request.state.api_token = True
                        request.state.api_token_id = matched_id
                        request.state.api_token_owner = matched_owner
                        request.state.api_token_scopes = matched_scopes
                        from core.api_token_gate import refusal as _token_refusal
                        _refused = _token_refusal(path, matched_scopes)
                        if _refused:
                            return JSONResponse(status_code=403, content={"error": _refused, "detail": _refused})
                        return await call_next(request)
                except Exception:
                    logger.warning("API token auth error", exc_info=False)
                return JSONResponse(status_code=401, content={"error": "Invalid API token"})

            # ── device session (Authorization: Device <token>) ────────────────────────
            from core import device_sessions as _devices
            if _devices.is_device_header(auth_header):
                _dev = None
                _dev_token = _devices.token_from_header(auth_header)
                if _dev_token:
                    try:
                        _dev = await _asyncio.to_thread(
                            _devices.authenticate, _dev_token,
                            request.client.host if request.client else "",
                            list(getattr(auth_manager, "users", {})))
                    except Exception:
                        logger.warning("Device session auth error", exc_info=False)
                if not _dev:
                    return JSONResponse(status_code=401, content={"error": "Not authenticated", "error_code": "not_authenticated"})
                request.state.current_user = _dev["owner"]
                request.state.api_token = False
                request.state.auth_kind = _devices.AUTH_KIND
                request.state.device_id = _dev["id"]
                return await call_next(request)

            # ── Cookie-based session auth ─────────────────────────────────────────────
            token = session_token(request)
            if not auth_manager.validate_token(token):
                if path.startswith("/api/"):
                    return JSONResponse(status_code=401, content={"error": "Not authenticated", "error_code": "not_authenticated"})
                return RedirectResponse(
                    url=with_asgi_root_path(request.scope, "/login"),
                    status_code=302,
                )

            request.state.current_user = auth_manager.get_username_for_token(token)
            request.state.api_token = False
            request.state.session_key = hashlib.sha256(("outis-session:" + token).encode("utf-8")).hexdigest()
            response = await call_next(request)
            if uses_legacy_session_cookie(request):
                try:
                    reissue_session_cookie(
                        request, response, token,
                        max_age=reissued_cookie_max_age(auth_manager, token),
                    )
                except Exception:
                    logger.debug("Legacy session cookie re-issue failed", exc_info=True)
            return response

    app.add_middleware(AuthMiddleware)
    logger.info("Auth middleware enabled (AUTH_ENABLED=true)")
else:
    logger.info("Auth middleware disabled (set AUTH_ENABLED=true to enable)")
from src.settings.user_time import UserTimeMiddleware  # noqa: E402
app.add_middleware(UserTimeMiddleware)
from src.app.shutdown import EndStreamsMiddleware  # noqa: E402
app.add_middleware(EndStreamsMiddleware)

# ── STATIC FILES ──────────────────────────────────────────────────────────
os.makedirs(STATIC_DIR, exist_ok=True)


def _query_hash(scope) -> str:
    from urllib.parse import parse_qs
    try:
        return (parse_qs((scope.get("query_string") or b"").decode("latin-1")).get("h") or [""])[0][:64]
    except Exception:
        return ""


class _RevalidatingStatic(StaticFiles):
    """Force revalidation of .js/.css/.html; no versioned URLs."""

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        if path.endswith((".js", ".css", ".html")):
            resp.headers["Cache-Control"] = "no-cache"
            h = _query_hash(scope)
            if h and resp.status_code == 200:
                from src.app import static_versions
                if static_versions.is_current("/static/" + path.replace(os.sep, "/"), h):
                    from src.constants import STATIC_IMMUTABLE_MAX_AGE
                    resp.headers["Cache-Control"] = f"public, max-age={STATIC_IMMUTABLE_MAX_AGE}, immutable"
        if path == "sw.js":
            resp.headers["Service-Worker-Allowed"] = "/"
        return resp


app.mount("/static", _RevalidatingStatic(directory=STATIC_DIR), name="static")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    from fastapi.responses import FileResponse
    from src.constants import FAVICON_FILE
    return FileResponse(FAVICON_FILE, media_type="image/x-icon", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/static-versions.json", include_in_schema=False)
async def static_versions_manifest():
    from fastapi.responses import JSONResponse
    from src.app import static_versions
    table = await asyncio.to_thread(static_versions.manifest)
    return JSONResponse(table, headers={"Cache-Control": "no-cache"})


# ── YOUTUBE INIT ──────────────────────────────────────────────────────────

# ── COMPONENT INITIALIZATION ──────────────────────────────────────────────
from src.app.initializer import initialize_managers

components = initialize_managers(BASE_DIR, lazy_vectors=True)

session_manager   = components["session_manager"]
from core.models import set_session_manager_instance
set_session_manager_instance(session_manager)
app.state.session_manager = session_manager
memory_manager    = components["memory_manager"]
memory_vector     = components.get("memory_vector")
upload_handler    = components["upload_handler"]
app.state.upload_handler = upload_handler
api_key_manager   = components["api_key_manager"]
preset_manager    = components["preset_manager"]
from src.data.owner_data import bind_preset_manager as _bind_preset_manager
_bind_preset_manager(preset_manager)
chat_processor    = components["chat_processor"]
research_handler  = components["research_handler"]
app.state.research_handler = research_handler
chat_handler      = components["chat_handler"]
model_discovery   = components["model_discovery"]
skills_manager    = components["skills_manager"]

from src.speech.tts.service import get_tts_service

tts_service = get_tts_service()
logger.info("TTS service initialized (provider managed via admin settings)")

# ── EXCEPTION HANDLERS ────────────────────────────────────────────────────
@app.exception_handler(SessionNotFoundError)
async def session_not_found_handler(request: Request, exc: SessionNotFoundError):
    return JSONResponse(status_code=404, content={"error": "SESSION_NOT_FOUND", "message": str(exc)})

@app.exception_handler(InvalidFileUploadError)
async def invalid_file_upload_handler(request: Request, exc: InvalidFileUploadError):
    return JSONResponse(status_code=400, content={"error": "INVALID_FILE_UPLOAD", "message": str(exc)})

@app.exception_handler(LLMServiceError)
async def llm_service_error_handler(request: Request, exc: LLMServiceError):
    return JSONResponse(status_code=502, content={"error": "LLM_SERVICE_ERROR", "message": str(exc)})

@app.exception_handler(WebSearchError)
async def web_search_error_handler(request: Request, exc: WebSearchError):
    return JSONResponse(status_code=502, content={"error": "WEB_SEARCH_ERROR", "message": str(exc)})

from core.secret_storage import SecretKeyUnavailable

@app.exception_handler(SecretKeyUnavailable)
async def secret_key_unavailable_handler(request: Request, exc: SecretKeyUnavailable):
    logger.error("%s", exc)
    return JSONResponse(status_code=503, content={"error": str(exc), "detail": str(exc)})

from core import disk_full as _disk_full
_disk_full.install(app)
from core import error_shape as _error_shape
_error_shape.install(app)
from core.exceptions import install_stale_handler as _install_stale_handler
_install_stale_handler(app)

# ── WEBHOOK MANAGER ───────────────────────────────────────────────────────
from src.automations.webhooks import WebhookManager

webhook_manager = WebhookManager()

# ── INCLUDE ROUTERS ───────────────────────────────────────────────────────

auth_router = setup_auth_routes(auth_manager)
app.include_router(auth_router)


@app.post("/api/activity/heartbeat")
async def activity_heartbeat(request: Request):
    from src.models.interactive_gate import mark_browser_activity, maybe_stop_automations_for_heartbeat

    try:
        body = await request.json()
    except Exception:
        body = {}
    try:
        from src.notify import desktop_presence
        desktop_presence.note_heartbeat(request, body, auth_manager if AUTH_ENABLED else None)
    except Exception:
        logging.getLogger("app.foreground_gate").debug("desktop presence failed", exc_info=True)
    if isinstance(body, dict) and body.get("visible") is False:
        return {"ok": True}

    await mark_browser_activity()

    async def _stop_background():
        try:
            await maybe_stop_automations_for_heartbeat(
                automation_scheduler.preempt_for_foreground
            )
        except Exception:
            logging.getLogger("app.foreground_gate").debug(
                "heartbeat automation stop failed",
                exc_info=True,
            )

    asyncio.create_task(_stop_background())
    return {"ok": True}


from src.documents.routes.uploads import setup_upload_routes
upload_router, upload_cleanup_func = setup_upload_routes(upload_handler)
app.include_router(upload_router)
upload_cleanup_task = None

from src.ui.routes.emoji import setup_emoji_routes
app.include_router(setup_emoji_routes())

from src.chat.routes.sessions import setup_session_routes
session_config = {"REQUEST_TIMEOUT": REQUEST_TIMEOUT, "OPENAI_API_KEY": OPENAI_API_KEY, "SESSIONS_FILE": SESSIONS_FILE}
app.include_router(setup_session_routes(
    session_manager,
    session_config,
    webhook_manager=webhook_manager,
    upload_handler=upload_handler,
    skills_manager=skills_manager,
))

from src.memory.routes import setup_memory_routes
memory_router = setup_memory_routes(memory_manager, session_manager, memory_vector=memory_vector)
app.include_router(memory_router)
from src.skills.routes import setup_skills_routes
app.include_router(setup_skills_routes(skills_manager))
from src.trust.routes.trust import setup_trust_routes
app.include_router(setup_trust_routes(memory_manager, skills_manager))

from src.chat.routes.chat import setup_chat_routes
app.include_router(setup_chat_routes(
    session_manager, chat_handler, chat_processor,
    memory_manager, research_handler, upload_handler,
    memory_vector=memory_vector,
    webhook_manager=webhook_manager,
    skills_manager=skills_manager,
))
from src.chat.routes.steer import setup_chat_steer_routes
app.include_router(setup_chat_steer_routes(session_manager))

from src.research.routes import setup_research_routes
app.include_router(setup_research_routes(research_handler, session_manager=session_manager))

from src.chat.routes.history import setup_history_routes
app.include_router(setup_history_routes(session_manager, upload_handler=upload_handler))

from src.search.routes.search import setup_search_routes
app.include_router(setup_search_routes())

from src.chat.routes.presets import setup_preset_routes, setup_persona_switch_routes
app.include_router(setup_preset_routes(preset_manager))
app.include_router(setup_persona_switch_routes(preset_manager, session_manager))
from src.lookout.routes import setup_lookout_routes
app.include_router(setup_lookout_routes(session_manager, memory_manager=memory_manager,
                                       skills_manager=skills_manager, preset_manager=preset_manager,
                                       memory_vector=memory_vector))

from src.app.routes.diagnostics import setup_diagnostics_routes
app.include_router(setup_diagnostics_routes(memory_vector))

from src.data.routes.cleanup import setup_cleanup_routes
app.include_router(setup_cleanup_routes(session_manager))

from src.models.routes.embeddings import setup_embedding_routes
app.include_router(setup_embedding_routes())

from src.models.routes.models import setup_model_routes
app.include_router(setup_model_routes(model_discovery))

from src.speech.routes.tts import setup_tts_routes
app.include_router(setup_tts_routes(tts_service))

from src.speech.stt.service import get_stt_service
stt_service = get_stt_service()
from src.speech.routes.stt import setup_stt_routes
app.include_router(setup_stt_routes(stt_service))
from src.speech.routes.assets import setup_speech_asset_routes
app.include_router(setup_speech_asset_routes())
logger.info("STT service initialized (provider managed via settings)")

from src.documents.routes.folders import setup_folder_routes
app.include_router(setup_folder_routes())
from src.documents.routes.reference import setup_reference_routes
app.include_router(setup_reference_routes(upload_handler))
from src.documents.routes.documents import setup_document_routes
document_router = setup_document_routes(session_manager, upload_handler)
app.include_router(document_router)
from src.documents.routes.comments import setup_document_comment_routes
app.include_router(setup_document_comment_routes())

from src.documents.routes.signatures import setup_signature_routes
app.include_router(setup_signature_routes())

from src.documents.routes.latex import setup_latex_routes
app.include_router(setup_latex_routes())

from src.gallery.routes.gallery import setup_gallery_routes
app.include_router(setup_gallery_routes())
from src.gallery.routes.visual_library import setup_visual_library_routes
app.include_router(setup_visual_library_routes())
from src.gallery.routes.autorig import setup_autorig_routes
app.include_router(setup_autorig_routes())
from src.gallery.routes.visuals import setup_visuals_routes
app.include_router(setup_visuals_routes())
from src.video.routes import setup_video_routes
app.include_router(setup_video_routes())
from src.video.sound_routes import setup_sound_routes
app.include_router(setup_sound_routes())
from src.studio.routes import setup_studio_routes
app.include_router(setup_studio_routes())
from src.storyboard.routes import setup_storyboard_routes
app.include_router(setup_storyboard_routes())
from src.vault.routes.block_edit import setup_block_edit_routes
app.include_router(setup_block_edit_routes())
from src.vault.routes.open_items import setup_open_items_routes
from src.tools.impl import open_items as open_items_tool
app.include_router(setup_open_items_routes(open_items_tool.run_change, open_items_tool.WRITE_ACTIONS))
from src.vault.routes.formats import setup_formats_routes
app.include_router(setup_formats_routes())
from src.vault.routes.canvas import setup_canvas_routes
app.include_router(setup_canvas_routes())
from src.vault.routes.pdf import setup_pdf_routes
app.include_router(setup_pdf_routes())
from src.vault.routes.query import setup_vault_query_routes
app.include_router(setup_vault_query_routes())

from src.gallery.routes.editor_drafts import setup_editor_draft_routes
app.include_router(setup_editor_draft_routes())

from src.automations.scheduler import AutomationScheduler
automation_scheduler = AutomationScheduler(session_manager)
from src.automations.event_bus import set_automation_scheduler
set_automation_scheduler(automation_scheduler)
from src.automations.routes.automations import setup_automation_routes
app.include_router(setup_automation_routes(automation_scheduler))
from src.automations.routes.quality import setup_automation_quality_routes
app.include_router(setup_automation_quality_routes(automation_scheduler))

from src.tasks.routes.calendar import setup_calendar_routes
calendar_router = setup_calendar_routes(upload_handler=upload_handler)
app.include_router(calendar_router)
from src.tasks.routes.tasks import setup_todo_routes
app.include_router(setup_todo_routes())
from src.integrations.routes.ticktick import setup_ticktick_routes
app.include_router(setup_ticktick_routes())
from src.notify.routes.notifications import setup_notification_routes
app.include_router(setup_notification_routes())
from src.messages.routes import setup_message_routes
app.include_router(setup_message_routes())
from src.notify.routes.push import setup_push_routes
app.include_router(setup_push_routes())
from src.notify.routes.events import setup_events_routes
app.include_router(setup_events_routes(preset_manager))
from src.entities.routes import setup_entity_routes
app.include_router(setup_entity_routes(memory_manager, memory_vector=memory_vector))
from src.entities.meter_routes import setup_meter_routes
app.include_router(setup_meter_routes())
from src.entities.routes import setup_carddav_routes
app.include_router(setup_carddav_routes())
from src.items.routes import setup_item_talk_routes
app.include_router(setup_item_talk_routes(memory_manager, memory_vector=memory_vector, skills_manager=skills_manager,
                                          preset_manager=preset_manager))
from src.timeline.routes import setup_timeline_routes
app.include_router(setup_timeline_routes())
from src.questions.routes import setup_question_routes
app.include_router(setup_question_routes())
from src.chat.routes.page_review import setup_page_review_routes
app.include_router(setup_page_review_routes())
from src.notify.routes.needs_you import setup_needs_you_routes
app.include_router(setup_needs_you_routes(memory_manager))
from src.app.routes.seen import setup_seen_routes
app.include_router(setup_seen_routes())
from src.app.routes.activity import setup_activity_routes
app.include_router(setup_activity_routes())
from src.agent.routes.autonomy import setup_autonomy_routes
app.include_router(setup_autonomy_routes())
from src.agent.routes.queue import setup_queue_routes
app.include_router(setup_queue_routes())
from src.agent.routes.run import setup_run_routes
from src.chat.helpers import model_supports_vision as _run_vision_check
app.include_router(setup_run_routes(vision_check=_run_vision_check))
from src.projects.outside_log import setup_log_routes
app.include_router(setup_log_routes(session_manager))
from src.overnight.routes import setup_overnight_routes
app.include_router(setup_overnight_routes())
from src.agent.routes.drafts import setup_draft_routes
app.include_router(setup_draft_routes())
from src.automations.routes.review_updates import setup_review_updates_routes
app.include_router(setup_review_updates_routes())
from src.trust.routes.keyvault import setup_keyvault_routes
app.include_router(setup_keyvault_routes())
from src.integrations.routes.forge import setup_forge_routes
app.include_router(setup_forge_routes())
from src.machines.routes import setup_machines_routes
app.include_router(setup_machines_routes())

from src.sandbox.routes.shell import setup_shell_routes
app.include_router(setup_shell_routes())
from src.sandbox.routes.python_packages import setup_python_packages_routes
app.include_router(setup_python_packages_routes())

from src.workspace.routes import setup_workspace_routes
app.include_router(setup_workspace_routes())
from src.agent.routes.context_refs import setup_context_ref_routes
app.include_router(setup_context_ref_routes())
from src.search.routes.search_all import setup_search_all_routes
app.include_router(setup_search_all_routes())
from src.vault.routes.vault import setup_notes_vault_routes
app.include_router(setup_notes_vault_routes())
from src.data.routes.trash import setup_trash_routes
app.include_router(setup_trash_routes(session_manager, auth_manager))
from src.data.routes.archive import setup_archive_routes
app.include_router(setup_archive_routes())
from src.projects.views_routes import setup_project_views_routes
app.include_router(setup_project_views_routes())
from src.projects.routes import setup_project_routes
app.include_router(setup_project_routes(session_manager))
from src.projects.code_routes import setup_project_code_routes
app.include_router(setup_project_code_routes())
from src.projects.sections_routes import setup_project_sections_routes
app.include_router(setup_project_sections_routes())
from src.projects.board_routes import setup_project_board_routes
app.include_router(setup_project_board_routes())
from src.projects.review_routes import setup_project_review_routes
app.include_router(setup_project_review_routes())
from src.projects.nav_routes import setup_project_nav_routes
app.include_router(setup_project_nav_routes())
from src.integrations.routes.forge_issues import setup_forge_issues_routes
app.include_router(setup_forge_issues_routes())
from src.integrations.routes.forge_watch import setup_forge_watch_routes
app.include_router(setup_forge_watch_routes())
from src.app.routes.live import setup_live_routes
app.include_router(setup_live_routes())
from src.app.routes.status import setup_status_routes
app.include_router(setup_status_routes(research_handler))
from src.data.routes.bulk_tidy import setup_bulk_tidy_routes
app.include_router(setup_bulk_tidy_routes())
from src.notify.routes.share import setup_share_routes
app.include_router(setup_share_routes())
from src.vault.routes.prompt_templates import setup_prompt_template_routes
app.include_router(setup_prompt_template_routes())
from src.plans.routes import setup_plan_routes
app.include_router(setup_plan_routes())
from src.chat.routes.summaries import setup_summary_routes
app.include_router(setup_summary_routes(session_manager))
from src.chat.routes.branch import setup_chat_branch_routes
app.include_router(setup_chat_branch_routes(session_manager))
from src.settings.routes.wizards import setup_wizard_routes
app.include_router(setup_wizard_routes())
from src.settings.routes.setup import setup_setup_routes
app.include_router(setup_setup_routes())

from src.settings.routes.prefs import setup_prefs_routes
app.include_router(setup_prefs_routes())
from src.ui.routes.home import setup_home_routes
app.include_router(setup_home_routes())

from src.data.routes.data import setup_data_routes
app.include_router(setup_data_routes(session_manager=session_manager, preset_manager=preset_manager,
                                     skills_manager=skills_manager, automation_scheduler=automation_scheduler))

from src.ui.routes.fonts import setup_font_routes
app.include_router(setup_font_routes())
from src.ui.routes.theme_css import setup_theme_css_routes
app.include_router(setup_theme_css_routes())


from src.mcp_host.manager import McpManager
from src.tools.utils import set_mcp_manager
from src.mcp_host.routes import setup_mcp_routes

mcp_manager = McpManager()
set_mcp_manager(mcp_manager)
app.include_router(setup_mcp_routes(mcp_manager))
from src.mcp_host.chat_routes import setup_chat_mcp_routes
app.include_router(setup_chat_mcp_routes(session_manager, mcp_manager))
logger.info("MCP routes initialized")

from src.agent.ai_interaction import (
    set_session_manager as set_ai_session_manager, set_memory_manager as set_ai_memory_manager,
)
set_ai_session_manager(session_manager)
set_ai_memory_manager(memory_manager, memory_vector)
logger.info("AI interaction tools initialized (session, memory, UI control)")

from src.automations.routes.webhooks import setup_webhook_routes
app.include_router(setup_webhook_routes(webhook_manager, auth_manager, session_manager))

from src.app.routes.api_tokens import setup_api_token_routes
app.include_router(setup_api_token_routes())
from src.app.routes.spec import setup_app_spec_routes
app.include_router(setup_app_spec_routes())

from src.trust.routes.approval_review import setup_approval_review_routes
app.include_router(setup_approval_review_routes())

from src.agent.routes.system_prompt import setup_system_prompt_routes, setup_user_profile_routes
app.include_router(setup_system_prompt_routes())
app.include_router(setup_user_profile_routes())

from src.models.routes.hosts import setup_model_host_routes
app.include_router(setup_model_host_routes())
from src.models.routes.reindex import setup_reindex_routes
app.include_router(setup_reindex_routes(memory_manager=memory_manager, memory_vector=memory_vector))

logger.info("Webhook & API token routes initialized")


from src.mail.routes import setup_email_routes
email_router = setup_email_routes()
app.include_router(email_router)

from src.notify.routes.companion import setup_companion_routes
app.include_router(setup_companion_routes())

# ── ROUTES (kept in app.py) ───────────────────────────────────────────────

@app.get("/")
async def serve_index(request: Request):
    static_path = abs_join(BASE_DIR, "static/index.html")
    if os.path.exists(static_path):
        return serve_html_with_nonce(request, static_path)
    return serve_html_with_nonce(request, abs_join(BASE_DIR, "index.html"))

@app.get("/notes")
async def serve_notes(request: Request):
    return await serve_index(request)

@app.get("/calendar")
async def serve_calendar(request: Request):
    return await serve_index(request)

@app.get("/email")
async def serve_email(request: Request):
    return await serve_index(request)

@app.get("/memory")
async def serve_memory(request: Request):
    return await serve_index(request)

@app.get("/gallery")
async def serve_gallery(request: Request):
    return await serve_index(request)

@app.get("/tasks")
async def serve_tasks(request: Request):
    return await serve_index(request)

@app.get("/automations")
async def serve_automations(request: Request):
    return await serve_index(request)

@app.get("/library")
async def serve_library(request: Request):
    return await serve_index(request)

@app.get("/login")
async def serve_login(request: Request):
    if not AUTH_ENABLED:
        return RedirectResponse(url="/", status_code=302)
    return serve_html_with_nonce(request, abs_join(BASE_DIR, "static/login.html"))

@app.get("/api/version")
async def get_version():
    from src.constants import APP_BUILD_VERSION, APP_SOURCE_COMMIT, APP_VERSION
    from src.constants import APP_API_LEVEL, MIN_APP_API_LEVEL
    from src.app.handshake import server_features
    from src.ui import branding
    return {
        "version": APP_VERSION,
        "build": APP_BUILD_VERSION,
        "source_commit": APP_SOURCE_COMMIT,
        "name": branding.BRAND_NAME,
        "credit": branding.FORK_CREDIT,
        "upstream_url": branding.UPSTREAM_URL,
        "license": branding.LICENSE_NAME,
        "license_url": branding.LICENSE_URL,
        "source_url": branding.SOURCE_URL,
        "api_level": APP_API_LEVEL,
        "min_app_api_level": MIN_APP_API_LEVEL,
        "features": server_features(),
    }

@app.get("/api/health")
async def health_check() -> Dict[str, str]:
    out = {"status": "healthy", "timestamp": datetime.now(timezone.utc).isoformat()}
    from core.health import storage_damaged
    if storage_damaged():
        out["storage"] = "damaged"
    return out

@app.post("/api/client-perf")
async def client_perf(request: Request):
    """Frontend timing reports for pre-SSE stalls."""
    try:
        data = await request.json()
    except Exception:
        data = {}
    try:
        kind = str(data.get("type") or "client").replace("\n", " ")[:80]
        total_ms = float(data.get("total_ms") or 0)
        stages = data.get("stages") if isinstance(data.get("stages"), list) else []
        stage_txt = " ".join(
            f"{str(s.get('name') or '')[:40]}={float(s.get('delta_ms') or 0):.0f}ms"
            for s in stages[:20]
            if isinstance(s, dict)
        )
        extra = str(data.get("extra") or "").replace("\n", " ")[:200]
        logging.getLogger("app.client_perf").warning(
            "client_perf type=%s total=%.0fms %s%s",
            kind,
            total_ms,
            stage_txt,
            f" extra={extra}" if extra else "",
        )
    except Exception:
        logging.getLogger("app.client_perf").debug("client_perf log failed", exc_info=True)
    return {"ok": True}

@app.get("/api/ready")
async def readiness_check() -> JSONResponse:
    """Readiness: 503 unless DB, data dir, storage OK."""
    from core.health import check_readiness
    result = check_readiness()
    return JSONResponse(status_code=200 if result.get("ready") else 503, content=result)

@app.get("/api/runtime")
@off_loop
async def runtime_info() -> Dict[str, object]:
    in_docker = os.path.exists("/.dockerenv")
    if not in_docker:
        try:
            with open("/proc/1/cgroup", "r", encoding="utf-8", errors="ignore") as fh:
                cg = fh.read()
            in_docker = any(marker in cg for marker in ("docker", "containerd", "kubepods"))
        except Exception:
            in_docker = False
    ollama_url = (
        os.getenv("OLLAMA_BASE_URL")
        or os.getenv("OLLAMA_URL")
        or ("http://host.docker.internal:11434/v1" if in_docker else "http://127.0.0.1:11434/v1")
    )
    network_mode = os.getenv("OUTIS_CONTAINER_NETWORK_MODE", "").strip()
    host_gateway_reachable = False
    host_gateway_address = ""
    if in_docker and network_mode != "host":
        try:
            resolved = socket.getaddrinfo("host.docker.internal", None)
            for item in resolved:
                sockaddr = item[4] if len(item) >= 5 else ()
                candidate = sockaddr[0] if sockaddr else ""
                if candidate:
                    host_gateway_address = str(candidate)
                    break
            host_gateway_reachable = True
        except OSError:
            host_gateway_reachable = False
        if not host_gateway_address:
            host_gateway_address = _docker_default_gateway_ip()
    container: Dict[str, object] = {
        "engine": "docker" if in_docker else "",
        "networkMode": network_mode,
        "hostAccess": bool(in_docker and network_mode == "host"),
        "hostGatewayReachable": host_gateway_reachable,
    }
    if host_gateway_address:
        container["hostGatewayAddress"] = host_gateway_address
    command_names = (
        "ip",
        "ss",
        "arp",
        "nmap",
        "ping",
        "dig",
        "ssh",
        "git",
        "docker",
    )
    commands = {name: bool(shutil.which(name)) for name in command_names}
    capabilities = {
        "networkInspection": bool(commands["ip"] and (commands["ss"] or commands["arp"])),
        "lanScan": bool(commands["nmap"]),
        "dnsLookup": bool(commands["dig"]),
        "sshClient": bool(commands["ssh"]),
        "git": bool(commands["git"]),
        "dockerClient": bool(commands["docker"]),
    }
    return {
        "in_docker": in_docker,
        "ollama_base_url": redact_url(ollama_url),
        "container": container,
        "commands": commands,
        "capabilities": capabilities,
    }


def _docker_default_gateway_ip() -> str:
    try:
        with open("/proc/net/route", "r", encoding="utf-8", errors="ignore") as fh:
            for line in fh.readlines()[1:]:
                parts = line.split()
                if len(parts) < 3 or parts[1] != "00000000":
                    continue
                raw = parts[2]
                if len(raw) != 8:
                    continue
                octets = [str(int(raw[i:i + 2], 16)) for i in range(6, -1, -2)]
                return ".".join(octets)
    except Exception:
        return ""
    return ""

# ── LIFECYCLE ─────────────────────────────────────────────────────────────

@asynccontextmanager
async def _lifespan(app):
    """App startup and shutdown."""
    from src.app.shutdown import watch_signals
    watch_signals()
    await _startup_event()
    yield
    await _shutdown_event()

app.router.lifespan_context = _lifespan


def _warm_vector_stores():
    """Background ChromaDB connect."""
    try:
        if memory_vector is not None:
            memory_vector.ensure_ready()
    except Exception as e:
        logger.warning(f"Memory vector warm-up failed: {e}")


async def _startup_event():
    global upload_cleanup_task
    _install_log_redaction()
    logger.info("Application starting up...")
    from core.health import check_storage
    asyncio.get_running_loop().run_in_executor(None, check_storage)
    from core.secret_storage import check_key_at_start
    asyncio.get_running_loop().run_in_executor(None, check_key_at_start)
    from src.app import static_versions as _static_versions
    asyncio.get_running_loop().run_in_executor(None, _static_versions.import_map)
    if os.environ.get("OUTIS_VECTOR_WARMUP", "1").strip().lower() not in ("0", "false", "no", "off"):
        asyncio.get_running_loop().run_in_executor(None, _warm_vector_stores)
    webhook_manager.set_loop(asyncio.get_running_loop())
    from core import wake_signal as _wake_signal
    _wake_signal.start()
    try:
        from core.database import SessionLocal as _SL, Session as _DbSess
        _db = _SL()
        try:
            _ghosts = _db.query(_DbSess).filter(_DbSess.name.in_(("Nobody", "Incognito"))).all()
            _ghosts = [(_g.id, _g.owner) for _g in _ghosts]
        finally:
            _db.close()
        if _ghosts:
            from src.chat.routes.sessions import _purge_ghosts
            logger.info(f"Purged {_purge_ghosts(_ghosts)} leftover incognito session(s)")
    except Exception as e:
        logger.debug(f"Incognito purge skipped: {e}")
    _startup_tasks: list[asyncio.Task] = getattr(app.state, "_startup_tasks", [])
    app.state._startup_tasks = _startup_tasks
    from src.sandbox.background_tool_jobs import BackgroundToolJobs
    from src.chat.routes.chat import _active_streams
    from src.agent import runs as agent_runs
    app.state.background_tool_jobs = BackgroundToolJobs(
        is_busy=lambda sid: sid in _active_streams or agent_runs.is_active(sid),
        session_manager=session_manager, research_handler=research_handler,
    )
    app.state.background_tool_delivery_task = asyncio.create_task(app.state.background_tool_jobs.run())
    _startup_tasks.append(app.state.background_tool_delivery_task)
    if upload_cleanup_func:
        upload_cleanup_task = asyncio.create_task(upload_cleanup_func())
    try:
        from src.sandbox.bg_monitor import start_bg_monitor
        _startup_tasks.append(start_bg_monitor())
    except Exception as _e:
        logger.warning("Failed to start background-job monitor: %s", _e)
    try:
        from core import private_chats as _private_chats, private_files as _private_files
        _private_files.drop()
        _private_chats.load()
    except Exception as _e:
        logger.warning("Incognito chats not read: %s", _e)
    try:
        from src.agent import subagents as _chat_helpers_mod, wakeups as _wakeups_mod
        _chat_helpers_mod.recover()
        _wakeups_mod.bind_app(app)
        _startup_tasks.append(_wakeups_mod.start())
    except Exception as _e:
        logger.warning("Failed to start the wakeup runner: %s", _e)
    try:
        from src.agent import chat_queue as _chat_queue_mod
        _chat_queue_mod.bind_app(app)
        _startup_tasks.append(_chat_queue_mod.start())
    except Exception as _e:
        logger.warning("Failed to start the chat queue runner: %s", _e)
    try:
        from src.items import answer_queue as _answer_queue_mod
        _startup_tasks.append(_answer_queue_mod.start())
    except Exception as _e:
        logger.warning("Failed to start the answer queue: %s", _e)
    try:
        from src.vault.store import sync_loop as _vault_sync_loop
        _startup_tasks.append(asyncio.create_task(_vault_sync_loop()))
    except Exception as _e:
        logger.warning("Failed to start vault sync: %s", _e)
    try:
        from src.data.knowledge_migration import startup_loop as _knowledge_migration
        _startup_tasks.append(asyncio.create_task(_knowledge_migration()))
    except Exception as _e:
        logger.warning("Failed to start the knowledge library migration: %s", _e)
    try:
        from src.projects.spot_move import startup_loop as _project_spot_move
        _startup_tasks.append(asyncio.create_task(_project_spot_move()))
    except Exception as _e:
        logger.warning("Failed to start the project folder move: %s", _e)
    try:
        from src.vault.retire_notes import startup_loop as _retire_notes
        _startup_tasks.append(asyncio.create_task(_retire_notes()))
    except Exception as _e:
        logger.warning("Failed to start the move of the old notes: %s", _e)
    try:
        from src.projects.code import recover_setups as _project_setups
        asyncio.get_running_loop().run_in_executor(None, _project_setups)
    except Exception as _e:
        logger.warning("Project setup recovery failed: %s", _e)
    try:
        from src.memory.sources import backfill_titles as _memory_titles
        _startup_tasks.append(asyncio.create_task(asyncio.to_thread(_memory_titles)))
    except Exception as _e:
        logger.warning("Failed to start the memory title backfill: %s", _e)
    try:
        from src.trust.triage import loop as _trust_triage_loop
        _startup_tasks.append(asyncio.create_task(_trust_triage_loop()))
    except Exception as _e:
        logger.warning("Failed to start Trust triage: %s", _e)
    async def _startup_mcp_connections():
        try:
            from src.mcp_host.builtin import register_builtin_servers
            await register_builtin_servers(mcp_manager)
        except BaseException as e:
            logger.warning(f"Built-in MCP registration failed (non-critical): {type(e).__name__}: {e}")
        try:
            await mcp_manager.connect_all_enabled()
        except asyncio.TimeoutError:
            logger.warning("User MCP startup timed out (non-critical)")
        except BaseException as e:
            logger.warning(f"MCP startup failed (non-critical): {type(e).__name__}: {e}")

    _startup_tasks.append(asyncio.create_task(_startup_mcp_connections()))
    from src.entities.extraction import bind_loop as _bind_entity_scan_loop
    _bind_entity_scan_loop(asyncio.get_running_loop())

    from src.tools.index import prewarm_tool_index, tool_index_prewarm_enabled
    from src.models.vector_switches import tool_vectors_enabled as _tool_vectors_enabled
    if not _tool_vectors_enabled():
        logger.info("Tool index prewarm skipped (semantic tool search is off)")
    elif tool_index_prewarm_enabled():
        async def _warmup_tool_index():
            status = await asyncio.to_thread(prewarm_tool_index)
            if status.get("ready"):
                logger.info(
                    "[startup] Tool index pre-warmed lanes=%s tools=%s duration_ms=%s",
                    [lane.get("name") for lane in status.get("lanes", [])],
                    status.get("builtin_tools"),
                    status.get("duration_ms"),
                )
            else:
                logger.warning(
                    "Tool index warmup degraded (non-critical): %s",
                    status.get("error_type") or status.get("state"),
                )

        _startup_tasks.append(asyncio.create_task(_warmup_tool_index()))
    else:
        logger.info("Tool index prewarm disabled (OUTIS_TOOL_INDEX_PREWARM=0)")

    _startup_warmups_enabled = str(os.getenv("OUTIS_STARTUP_WARMUPS", "")).lower() in {"1", "true", "yes", "on"}
    if _startup_warmups_enabled:
        async def _warmup_endpoints():
            try:
                import httpx
                urls = (
                    await asyncio.to_thread(model_discovery.warmup_ping_urls)
                    if model_discovery else []
                )
                for url in urls:
                    try:
                        async with httpx.AsyncClient(timeout=5.0) as client:
                            await client.get(url)
                        logger.info(f"Warmup ping OK: {url}")
                    except Exception as e:
                        logger.debug(f"Warmup ping failed for endpoint: {e}")
            except Exception as e:
                logger.debug(f"Warmup ping skipped: {e}")

        _startup_tasks.append(asyncio.create_task(_warmup_endpoints()))
    else:
        logger.info("Model endpoint warmups disabled (set OUTIS_STARTUP_WARMUPS=1 to enable)")

    _keepalive_enabled = str(os.getenv("OUTIS_MODEL_KEEPALIVE", "")).lower() in {"1", "true", "yes", "on"}
    if _keepalive_enabled:
        async def _keepalive_loop():
            while True:
                try:
                    await asyncio.sleep(60)
                    await _warmup_endpoints()
                except Exception as e:
                    logger.warning(f"Keepalive loop error: {e}")
                    await asyncio.sleep(300)

        _startup_tasks.append(asyncio.create_task(_keepalive_loop()))

    try:
        from src.models.hosts import maintenance_loop as _host_maintenance_loop
        _startup_tasks.append(asyncio.create_task(_host_maintenance_loop()))
    except Exception as e:
        logger.debug(f"Model host maintenance not started: {e}")

    async def _ensure_default_automations():
        owners = set()
        try:
            import json as _json
            auth_path = AUTH_FILE
            with open(auth_path, encoding="utf-8") as f:
                users = _json.load(f).get("users", {})
            owners.update(users.keys())
        except Exception as e:
            logger.debug(f"Default automation auth-owner scan: {e}")

        try:
            from core.database import SessionLocal, Automation
            from src.automations.scheduler import HOUSEKEEPING_DEFAULTS
            builtin_names = []
            for defs in HOUSEKEEPING_DEFAULTS.values():
                builtin_names.append(defs["name"])
                builtin_names.extend(defs.get("legacy_names") or [])
            with SessionLocal() as db_seed:
                rows = db_seed.query(Automation.owner).filter(
                    (Automation.action.in_(list(HOUSEKEEPING_DEFAULTS.keys())))
                    | (Automation.name.in_(builtin_names))
                ).distinct().all()
                owners.update(row[0] for row in rows if row[0])
        except Exception as e:
            logger.debug(f"Default automation existing-owner scan: {e}")

        try:
            for uname in sorted(owners):
                try:
                    await automation_scheduler.ensure_defaults(uname)
                except Exception as e:
                    logger.debug(f"ensure_defaults({uname}): {e}")
        except Exception as e:
            logger.debug(f"Default automations: {e}")

    await _ensure_default_automations()

    try:
        from src.skills.builtin import install_builtin_skills
        installed = install_builtin_skills(skills_manager, ())
        if installed:
            logger.info("Installed %s built-in skill file(s)", installed)
    except Exception as e:
        logger.debug(f"Built-in skill installation skipped: {e}")

    try:
        import json as _json
        auth_path = AUTH_FILE
        with open(auth_path, encoding="utf-8") as f:
            users = _json.load(f).get("users", {})
        primary_owner = None
        for uname, udata in users.items():
            if udata.get("is_admin") is True:
                primary_owner = uname
                break
        if not primary_owner and users:
            primary_owner = next(iter(users))
        if primary_owner:
            changed = skills_manager.backfill_owner(primary_owner, set(users.keys()))
            if changed:
                logger.info("Assigned %s legacy skill file(s) to %s", changed, primary_owner)
    except Exception as e:
        logger.debug(f"Skill owner backfill skipped: {e}")

    from core.instance_lock import acquire_background_lock
    _runs_background = acquire_background_lock()
    if _runs_background:
        try:
            from src.data.reset import resume_interrupted
            await asyncio.to_thread(resume_interrupted)
        except Exception:
            logger.warning("Finishing an interrupted data reset failed", exc_info=True)
    try:
        import threading as _threading
        from core.database import backfill_document_search_text
        _threading.Thread(target=backfill_document_search_text, name="doc-search-text-backfill",
                          daemon=True).start()
    except Exception:
        logger.warning("Document search_text backfill did not start", exc_info=True)

    _automations_inprocess = os.environ.get("OUTIS_INPROCESS_AUTOMATIONS", "1").strip().lower()
    if not _runs_background:
        logger.warning("Automation scheduler not started: another process on this data dir runs it")
    elif _automations_inprocess not in ("0", "false", "no", "off", ""):
        await automation_scheduler.start()
    else:
        logger.info(
            "In-process automation scheduler disabled (OUTIS_INPROCESS_AUTOMATIONS=0); "
            "drive automation runs externally (e.g. cron)."
        )
    if _runs_background:
        from src.tasks.reminders import run_reminder_loop
        app.state.task_reminder_task = asyncio.create_task(run_reminder_loop())
    if _runs_background:
        from src.tasks.caldav_sync import caldav_pull_loop
        app.state.caldav_pull_task = asyncio.create_task(caldav_pull_loop())
    if _runs_background:
        from src.overnight import worker as _overnight_worker
        _overnight_worker.start(scheduler=automation_scheduler)
    if _runs_background:
        from src.automations.folder_watch import run_loop as _folder_watch_loop
        app.state.folder_watch_task = asyncio.create_task(_folder_watch_loop())


    from core.heap import trim_loop as _heap_trim_loop
    _startup_tasks.append(asyncio.create_task(_heap_trim_loop()))

    from src.sandbox.process_reaper import reap_orphans_at_startup
    _startup_tasks.append(asyncio.create_task(reap_orphans_at_startup()))

    logger.info("Application startup complete")

async def _shutdown_event():
    logger.info("Application shutting down...")
    from src.app.shutdown import end_streams
    end_streams()
    try:
        from src.agent import wakeups as _wakeups_stop
        await _wakeups_stop.stop()
    except Exception:
        logger.debug("wakeup runner not stopped", exc_info=True)
    try:
        from src.agent import subagents as _helpers_stop
        from src.constants import HELPERS_SAVE_SECONDS
        await _helpers_stop.go_down(HELPERS_SAVE_SECONDS)
    except Exception:
        logger.warning("helpers not ended", exc_info=True)
    try:
        from src.overnight import worker as _overnight_stop
        await _overnight_stop.stop()
    except Exception:
        logger.debug("overnight queue worker not stopped", exc_info=True)
    try:
        from src.agent import chat_queue as _chat_queue_stop
        await _chat_queue_stop.stop_runner()
    except Exception:
        logger.debug("chat queue runner not stopped", exc_info=True)
    try:
        from src.agent import runs as _runs_stop
        from src.constants import TURNS_SAVE_SECONDS
        await _runs_stop.go_down(TURNS_SAVE_SECONDS)
    except Exception:
        logger.warning("running turns not ended", exc_info=True)
    background_delivery = getattr(app.state, 'background_tool_delivery_task', None)
    if background_delivery:
        background_delivery.cancel()
        try:
            await background_delivery
        except asyncio.CancelledError:
            pass
    if upload_cleanup_task:
        upload_cleanup_task.cancel()
        try:
            await upload_cleanup_task
        except asyncio.CancelledError:
            pass
    try:
        from src.tasks.reminders import shutdown_loop
        from src.integrations.ticktick.sync import shutdown_sync_tasks
        await shutdown_loop(getattr(app.state, "task_reminder_task", None))
        await shutdown_sync_tasks()
        caldav_task = getattr(app.state, "caldav_pull_task", None)
        if caldav_task is not None:
            caldav_task.cancel()
        await shutdown_loop(getattr(app.state, "folder_watch_task", None))
    except Exception as e:
        logger.warning(f"Task loop / TickTick sync shutdown error: {e}")
    try:
        await automation_scheduler.stop()
    except Exception:
        pass
    try:
        await webhook_manager.close()
    except Exception as e:
        logger.warning(f"Webhook manager shutdown error: {e}")
    try:
        await mcp_manager.disconnect_all()
    except Exception as e:
        logger.warning(f"MCP shutdown error: {e}")
    try:
        from src.sandbox.remote_shell import close_masters
        await close_masters()
    except Exception:
        logger.debug("sandbox ssh masters not closed", exc_info=True)
    logger.info("Application shutdown complete")


if __name__ == "__main__":
    import uvicorn

    bind_host = os.getenv("APP_BIND", "127.0.0.1")
    bind_port = int(os.getenv("APP_PORT", "7011"))

    from src.constants import SHUTDOWN_GRACE_SECONDS
    uvicorn.run(app, host=bind_host, port=bind_port, log_level="info",
                timeout_graceful_shutdown=SHUTDOWN_GRACE_SECONDS)
