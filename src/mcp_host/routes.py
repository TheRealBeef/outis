"""MCP server management routes."""
import json
import os
import uuid
from src.ui.branding import BRAND_NAME
from src.constants import FAVICON_LINK_HTML
import urllib.parse
import html
from pathlib import Path
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, HTMLResponse
import logging
import httpx

from core.atomic_io import atomic_write_json
from core.database import McpServer, SessionLocal
from core.middleware import require_admin
from src.constants import DATA_DIR, MCP_OAUTH_DIR
from src.mcp_host.connect import connect_reporting_failure
from src.mcp_host.manager import McpManager, server_request_headers
from src.constants import MCP_CHAT_USES, MCP_MAX_REQUEST_HEADERS, MCP_MAX_HEADER_VALUE_CHARS
from core.request_body import json_object

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/mcp", tags=["mcp"])


def _mcp_oauth_base_dir() -> Path:
    """Dir for Outis-managed OAuth files."""
    return Path(MCP_OAUTH_DIR).resolve(strict=False)


def _resolve_mcp_oauth_path(raw_path, field_name: str) -> str:
    """Resolve MCP OAuth path, confined to DATA_DIR/mcp_oauth."""
    raw = str(raw_path or "").strip()
    if not raw:
        return ""

    base = _mcp_oauth_base_dir()
    path = Path(os.path.expanduser(raw))
    if not path.is_absolute():
        path = base / path
    resolved = path.resolve(strict=False)

    try:
        resolved.relative_to(base)
    except ValueError as exc:
        raise HTTPException(
            400,
            f"Invalid OAuth {field_name}: path must stay under {base}",
        ) from exc
    return str(resolved)


def _sanitize_mcp_oauth_config(oauth_cfg):
    """OAuth config copy with paths confined to mcp_oauth."""
    if not oauth_cfg:
        return oauth_cfg
    if not isinstance(oauth_cfg, dict):
        return {}
    sanitized = dict(oauth_cfg)
    for field_name in ("keys_file", "token_file"):
        if sanitized.get(field_name):
            sanitized[field_name] = _resolve_mcp_oauth_path(
                sanitized[field_name],
                field_name,
            )
    return sanitized


def _mcp_oauth_token_missing(oauth_cfg, *, strict: bool = True) -> bool:
    """Token exists? Legacy bad paths must not break listing."""
    if not isinstance(oauth_cfg, dict):
        return False
    try:
        token_file = _resolve_mcp_oauth_path(oauth_cfg.get("token_file", ""), "token_file")
    except HTTPException:
        if strict:
            raise
        logger.warning("Ignoring MCP OAuth config with unsafe token_file")
        return True
    return bool(token_file and not os.path.exists(token_file))


def _apply_mcp_oauth_env(env: dict, oauth_cfg) -> None:
    """Pass sanitized Gmail package paths to MCP servers."""
    if not oauth_cfg or not isinstance(env, dict):
        return
    keys_file = oauth_cfg.get("keys_file")
    token_file = oauth_cfg.get("token_file")
    if keys_file:
        env["GMAIL_OAUTH_PATH"] = keys_file
    if token_file:
        env["GMAIL_CREDENTIALS_PATH"] = token_file


def _load_disabled_map():
    """Per-server disabled tool sets from DB."""
    with SessionLocal() as db:
        disabled_map = {}
        for srv in db.query(McpServer).all():
            if srv.disabled_tools:
                try:
                    names = json.loads(srv.disabled_tools)
                    if names:
                        disabled_map[srv.id] = set(names)
                except (json.JSONDecodeError, TypeError):
                    pass
        return disabled_map


def _mcp_oauth_redirect_uri() -> str:
    """Shared callback URL, legacy Google and generic MCP OAuth."""
    from src.mcp_host.oauth import redirect_uri
    return redirect_uri()


import re as _re
_HEADER_NAME_RE = _re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]{1,128}")
# Visible ASCII + SP/HTAB only (httpx fails opaquely otherwise); transport-set headers reserved.
_HEADER_VALUE_RE = _re.compile(r"[\x20-\x7e\t]*")
_RESERVED_HEADER_NAMES = frozenset({
    "host", "content-length", "content-type", "transfer-encoding", "connection", "keep-alive",
    "upgrade", "te", "trailer", "proxy-connection", "accept", "accept-encoding",
    "mcp-session-id", "mcp-protocol-version", "last-event-id",
})


def _parse_mcp_request_headers(raw_headers) -> dict:
    """Validate static remote-MCP headers (single-line string names/values)."""
    if raw_headers is None:
        return {}
    if isinstance(raw_headers, dict):
        headers = raw_headers
    else:
        if not isinstance(raw_headers, str) or not raw_headers.strip():
            return {}
        try:
            headers = json.loads(raw_headers)
        except json.JSONDecodeError as exc:
            raise HTTPException(400, "headers must be a JSON object, e.g. {\"Authorization\": \"Bearer ...\"}") from exc
    if not isinstance(headers, dict):
        raise HTTPException(400, "headers must be a JSON object")
    if len(headers) > MCP_MAX_REQUEST_HEADERS:
        raise HTTPException(400, f"at most {MCP_MAX_REQUEST_HEADERS} headers")
    clean = {}
    seen = set()
    for key, value in headers.items():
        if not (isinstance(key, str) and isinstance(value, str)):
            raise HTTPException(400, "header names and values must be strings")
        name = key.strip()
        if (not _HEADER_NAME_RE.fullmatch(name) or not _HEADER_VALUE_RE.fullmatch(value)
                or len(value) > MCP_MAX_HEADER_VALUE_CHARS):
            raise HTTPException(400, f"invalid header {name[:40]!r}: names are tokens, values one line "
                                     f"of visible ASCII, at most {MCP_MAX_HEADER_VALUE_CHARS} characters")
        lowered = name.lower()
        if lowered in _RESERVED_HEADER_NAMES:
            raise HTTPException(400, f"header {name!r} is set by the MCP transport and can't be overridden")
        if lowered in seen:
            raise HTTPException(400, f"header {name!r} is given twice (names are case-insensitive)")
        seen.add(lowered)
        clean[name] = value
    return clean


def _with_token(headers: dict, token) -> dict:
    """``token`` as the Authorization header (a pasted "Bearer " prefix is fine)."""
    if not isinstance(token, str):
        return headers
    value = _re.sub(r"^\s*(authorization\s*:\s*)?bearer\s+", "", token, flags=_re.IGNORECASE).strip()
    if not value:
        return headers
    if any(name.lower() == "authorization" for name in headers):
        raise HTTPException(400, "Give the token once: as Token or as an Authorization header, not both")
    return _parse_mcp_request_headers({**headers, "Authorization": f"Bearer {value}"})


def _header_names(srv) -> list:
    from src.mcp_host.manager import server_request_headers
    return sorted(server_request_headers(srv).keys())


def _chat_use(value) -> str:
    if value not in MCP_CHAT_USES:
        raise HTTPException(400, f"chat_use is one of: {', '.join(MCP_CHAT_USES)}")
    return value


def setup_mcp_routes(mcp_manager: McpManager):

    async def _connect_reporting_failure(**kwargs) -> bool:
        return await connect_reporting_failure(mcp_manager, **kwargs)

    @router.get("/servers")
    def list_servers(request: Request):
        """Configured MCP servers with connection status."""
        require_admin(request)
        with SessionLocal() as db:
            servers = db.query(McpServer).all()
            result = []
            for srv in servers:
                status = mcp_manager.get_server_status(srv.id)
                oauth_cfg = json.loads(srv.oauth_config) if srv.oauth_config else None
                needs_oauth = False
                if oauth_cfg:
                    needs_oauth = _mcp_oauth_token_missing(oauth_cfg, strict=False)
                disabled_list = json.loads(srv.disabled_tools) if srv.disabled_tools else []
                total_tools = status.get("tool_count", 0)
                result.append({
                    "id": srv.id,
                    "name": srv.name,
                    "transport": srv.transport,
                    "command": srv.command,
                    "args": json.loads(srv.args) if srv.args else [],
                    "env": json.loads(srv.env) if srv.env else {},
                    "url": srv.url,
                    "request_header_names": _header_names(srv),
                    "is_enabled": srv.is_enabled,
                    "chat_use": srv.chat_use or MCP_CHAT_USES[0],
                    "status": status.get("status", "disconnected"),
                    "tool_count": total_tools,
                    "disabled_tool_count": len(disabled_list),
                    "enabled_tool_count": max(0, total_tools - len(disabled_list)),
                    "error": status.get("error"),
                    "auth_url": status.get("auth_url"),
                    "has_oauth": oauth_cfg is not None,
                    "needs_oauth": needs_oauth,
                })
            return result

    @router.post("/servers")
    async def add_server(
        request: Request,
        name: str = Form(...),
        transport: str = Form("stdio"),
        command: str = Form(None),
        args: str = Form("[]"),
        env: str = Form("{}"),
        url: str = Form(None),
        oauth_file: str = Form(None),
        oauth_config: str = Form(None),
        headers: str = Form(None),
        token: str = Form(None),
        chat_use: str = Form(MCP_CHAT_USES[0]),
    ):
        """Add MCP server and connect. Admin only: stdio server = arbitrary host binaries."""
        require_admin(request)
        _chat_use(chat_use)
        server_id = str(uuid.uuid4())[:8]

        if transport == "stdio" and not command:
            raise HTTPException(400, "command is required for stdio transport")
        if transport == "sse" and not url:
            raise HTTPException(400, "url is required for SSE transport")
        if transport == "http" and not url:
            raise HTTPException(400, "url is required for HTTP transport")

        if args:
            try:
                parsed_args = json.loads(args)
            except json.JSONDecodeError:
                raise HTTPException(400, "args must be valid JSON, e.g. [\"-y\", \"pkg\"]")
            if not isinstance(parsed_args, list):
                raise HTTPException(400, "args must be a JSON array, e.g. [\"-y\", \"pkg\"]")
        else:
            parsed_args = []
        try:
            parsed_env = json.loads(env) if env else {}
        except json.JSONDecodeError:
            parsed_env = {}
        if not isinstance(parsed_env, dict):
            parsed_env = {}
        parsed_headers = _with_token(_parse_mcp_request_headers(headers), token)
        url = url.strip() if isinstance(url, str) else url
        if parsed_headers and transport not in {"sse", "http"}:
            raise HTTPException(400, "headers are supported only for SSE or Streamable HTTP servers")

        parsed_oauth_config = None
        if oauth_config:
            try:
                parsed_oauth_config = _sanitize_mcp_oauth_config(json.loads(oauth_config))
            except json.JSONDecodeError:
                pass
        _apply_mcp_oauth_env(parsed_env, parsed_oauth_config)

        logger.info(f"MCP add_server: oauth_file={oauth_file!r}")
        if oauth_file:
            try:
                oauth_data = json.loads(oauth_file)
                oauth_dir = _resolve_mcp_oauth_path(oauth_data.get("dir", ""), "dir")
                oauth_filename = oauth_data.get("filename", "")
                client_id = oauth_data.get("client_id", "")
                client_secret = oauth_data.get("client_secret", "")
                if oauth_dir and oauth_filename and client_id and client_secret:
                    filepath = _resolve_mcp_oauth_path(
                        Path(oauth_dir) / str(oauth_filename),
                        "filename",
                    )
                    os.makedirs(os.path.dirname(filepath), exist_ok=True)
                    creds = {
                        "installed": {
                            "client_id": client_id,
                            "client_secret": client_secret,
                            "redirect_uris": ["http://localhost"],
                            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                            "token_uri": "https://accounts.google.com/o/oauth2/token",
                        }
                    }
                    atomic_write_json(filepath, creds, indent=2, mode=0o600)
                    logger.info(f"Wrote OAuth credentials to {filepath}")
                    parsed_env.pop("GOOGLE_CLIENT_ID", None)
                    parsed_env.pop("GOOGLE_CLIENT_SECRET", None)
            except (json.JSONDecodeError, OSError) as e:
                logger.warning(f"Failed to write OAuth file: {e}")

        with SessionLocal() as db:
            srv = McpServer(
                id=server_id,
                name=name,
                transport=transport,
                command=command,
                args=json.dumps(parsed_args),
                env=json.dumps(parsed_env),
                url=url,
                is_enabled=True,
                chat_use=chat_use,
                oauth_config=json.dumps(parsed_oauth_config) if parsed_oauth_config else None,
                request_headers=json.dumps(parsed_headers) if parsed_headers else None,
            )
            db.add(srv)
            db.commit()

        needs_oauth = False
        if parsed_oauth_config:
            needs_oauth = _mcp_oauth_token_missing(parsed_oauth_config)

        connected = False
        if not needs_oauth:
            connected = await _connect_reporting_failure(
                server_id=server_id,
                name=name,
                transport=transport,
                command=command,
                args=parsed_args,
                env=parsed_env,
                url=url,
                headers=parsed_headers,
            )

        status = mcp_manager.get_server_status(server_id)
        needs_auth = status.get("status") == "needs_auth"
        return {
            "id": server_id,
            "name": name,
            "connected": connected,
            "status": "needs_oauth" if needs_oauth else status.get("status", "disconnected"),
            "tool_count": status.get("tool_count", 0),
            "error": "OAuth authorization required" if needs_oauth else status.get("error"),
            "needs_oauth": needs_oauth,
            "needs_auth": needs_auth,
            "auth_url": status.get("auth_url"),
        }

    @router.post("/servers/{server_id}/reconnect")
    async def reconnect_server(server_id: str, request: Request):
        require_admin(request)
        with SessionLocal() as db:
            srv = db.query(McpServer).filter(McpServer.id == server_id).first()
            if not srv:
                raise HTTPException(404, "Server not found")

            await mcp_manager.disconnect_server(server_id)

            args = json.loads(srv.args) if srv.args else []
            env = json.loads(srv.env) if srv.env else {}
            connected = await _connect_reporting_failure(
                server_id=server_id,
                name=srv.name,
                transport=srv.transport,
                command=srv.command,
                args=args,
                env=env,
                url=srv.url,
                headers=server_request_headers(srv),
            )

            status = mcp_manager.get_server_status(server_id)
            return {
                "connected": connected,
                "status": status.get("status", "disconnected"),
                "tool_count": status.get("tool_count", 0),
                "error": status.get("error"),
                "auth_url": status.get("auth_url"),
                "needs_auth": status.get("status") == "needs_auth",
            }

    @router.patch("/servers/{server_id}")
    async def update_server(server_id: str, request: Request, is_enabled: str = Form(None),
                            chat_use: str = Form(None)):
        """Switch a server on / off, or set how chats connect it (``chat_use``)."""
        require_admin(request)
        if is_enabled is None and chat_use is None:
            raise HTTPException(400, "is_enabled or chat_use is required")
        with SessionLocal() as db:
            srv = db.query(McpServer).filter(McpServer.id == server_id).first()
            if not srv:
                raise HTTPException(404, "Server not found")

            if chat_use is not None:
                srv.chat_use = _chat_use(chat_use)
                db.commit()
            if is_enabled is None:
                return {"id": server_id, "is_enabled": srv.is_enabled, "chat_use": srv.chat_use}
            enabled = str(is_enabled).lower() == "true"
            srv.is_enabled = enabled
            db.commit()

            if enabled:
                args = json.loads(srv.args) if srv.args else []
                env = json.loads(srv.env) if srv.env else {}
                await _connect_reporting_failure(
                    server_id=server_id,
                    name=srv.name,
                    transport=srv.transport,
                    command=srv.command,
                    args=args,
                    env=env,
                    url=srv.url,
                    headers=server_request_headers(srv),
                )
            else:
                await mcp_manager.disconnect_server(server_id)

            return {"id": server_id, "is_enabled": enabled, "chat_use": srv.chat_use or MCP_CHAT_USES[0]}

    @router.put("/servers/{server_id}/headers")
    async def set_server_headers(server_id: str, request: Request):
        """Replace / clear ({}) remote server static headers; reconnect if enabled. Body {"headers": {...}, "keep"?:
        ["Name"], "token"?: "...", "url"?: "..."}: keep = existing values browser never saw, token =
        Authorization: Bearer (replaces a kept one), url = new address. Admin only."""
        require_admin(request)
        body = await json_object(request)
        parsed = _with_token(_parse_mcp_request_headers(body.get("headers") or {}), body.get("token"))
        url = body.get("url")
        if url is not None and not (isinstance(url, str) and url.strip()):
            raise HTTPException(400, "url must be the server's address")
        keep = body.get("keep") or []
        if not isinstance(keep, list):
            raise HTTPException(400, "keep must be a list of header names")
        with SessionLocal() as db:
            srv = db.query(McpServer).filter(McpServer.id == server_id).first()
            if not srv:
                raise HTTPException(404, "Server not found")
            if srv.transport not in {"sse", "http"} and (parsed or keep or url):
                raise HTTPException(400, "headers are supported only for SSE or Streamable HTTP servers")
            current = server_request_headers(srv)
            # Kept name dropped if request sets it (any case); merged set revalidated so pre-validation values
            # can't slip through.
            new_lower = {name.lower() for name in parsed}
            merged = {name: current[name] for name in keep
                      if isinstance(name, str) and name in current and name.lower() not in new_lower}
            merged.update(parsed)
            merged = _parse_mcp_request_headers(merged)
            srv.request_headers = json.dumps(merged) if merged else None
            if url:
                srv.url = url.strip()
            db.commit()
            enabled = bool(srv.is_enabled)
            connect = dict(server_id=server_id, name=srv.name, transport=srv.transport,
                           command=srv.command, args=json.loads(srv.args) if srv.args else [],
                           env=json.loads(srv.env) if srv.env else {}, url=srv.url,
                           headers=merged)
        connected = False
        if enabled:
            await mcp_manager.disconnect_server(server_id)
            connected = await _connect_reporting_failure(**connect)
        status = mcp_manager.get_server_status(server_id)
        return {"id": server_id, "request_header_names": sorted(merged), "connected": connected,
                "status": status.get("status", "disconnected"), "tool_count": status.get("tool_count", 0),
                "error": status.get("error"), "needs_auth": status.get("status") == "needs_auth",
                "auth_url": status.get("auth_url")}

    @router.delete("/servers/{server_id}")
    async def delete_server(server_id: str, request: Request):
        require_admin(request)
        with SessionLocal() as db:
            srv = db.query(McpServer).filter(McpServer.id == server_id).first()
            if not srv:
                raise HTTPException(404, "Server not found")

            await mcp_manager.disconnect_server(server_id)

            db.delete(srv)
            db.commit()
            return {"status": "deleted"}

    @router.get("/tools")
    def list_tools(request: Request):
        """Discovered MCP tools across connected servers."""
        require_admin(request)
        disabled_map = _load_disabled_map()
        return mcp_manager.get_all_tools(disabled_map)

    @router.get("/servers/{server_id}/tools")
    def list_server_tools(server_id: str, request: Request):
        """One server's tools with enabled state."""
        require_admin(request)
        with SessionLocal() as db:
            srv = db.query(McpServer).filter(McpServer.id == server_id).first()
            if not srv:
                raise HTTPException(404, "Server not found")
            disabled_list = json.loads(srv.disabled_tools) if srv.disabled_tools else []
            disabled_set = set(disabled_list)

        all_tools = mcp_manager.get_all_tools()
        server_tools = [t for t in all_tools if t["server_id"] == server_id]
        from src.mcp_host import policy as mcp_policy
        policies = mcp_policy.policies_for_server(server_id, mcp_manager)
        for t in server_tools:
            t["is_disabled"] = t["name"] in disabled_set
            if t["name"] in policies:
                t["trust_policy"] = policies[t["name"]]
        return server_tools

    @router.put("/servers/{server_id}/tools/{tool_name}/policy")
    async def set_tool_policy(server_id: str, tool_name: str, request: Request):
        """MCP trust rule override. Body: {"policy": "default" | "run" | "ask" | "off"}."""
        require_admin(request)
        body = await json_object(request)
        from src.mcp_host import policy as mcp_policy
        try:
            mcp_policy.set_override(server_id, tool_name, str(body.get("policy") or ""))
        except LookupError:
            raise HTTPException(404, "Server not found")
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"id": server_id, "tool": tool_name,
                "trust_policy": mcp_policy.policies_for_server(server_id, mcp_manager).get(tool_name),
                "policy": mcp_policy.tool_policy(server_id, tool_name, mcp_manager)}


    def _held_owner(request: Request) -> str:
        require_admin(request)
        from core.deps import _is_api_token_request, get_current_user
        if _is_api_token_request(request):
            raise HTTPException(403, "Held calls are answered by a person, not an API token")
        return str(get_current_user(request) or "")

    @router.post("/held/{entry_id}/approve")
    async def approve_held(entry_id: str, request: Request):
        """Owner's Yes on an Outis-side hold: runs exactly that call once."""
        owner = _held_owner(request)
        from src.mcp_host import held
        out = await held.approve(entry_id, owner)
        if not out.get("ok") and out.get("error") in ("No such held call.",):
            raise HTTPException(404, out["error"])
        return out

    @router.post("/held/{entry_id}/deny")
    def deny_held(entry_id: str, request: Request):
        owner = _held_owner(request)
        from src.mcp_host import held
        if not held.dismiss(owner, entry_id):
            raise HTTPException(404, "No such waiting held call")
        return {"ok": True}

    @router.patch("/servers/{server_id}/tools")
    async def update_disabled_tools(server_id: str, request: Request):
        """Bulk set server disabled tools. Body: {"disabled": ["tool_name", ...]}."""
        require_admin(request)
        with SessionLocal() as db:
            srv = db.query(McpServer).filter(McpServer.id == server_id).first()
            if not srv:
                raise HTTPException(404, "Server not found")

            body = await json_object(request)
            disabled = body.get("disabled", [])
            if not isinstance(disabled, list):
                raise HTTPException(400, "disabled must be a list of tool names")

            srv.disabled_tools = json.dumps(disabled) if disabled else None
            db.commit()

            return {"id": server_id, "disabled_count": len(disabled)}

    # ── OAuth flow for Google MCP servers ─────────────────────────────────────

    @router.get("/oauth/authorize/{server_id}")
    def oauth_authorize(server_id: str, request: Request):
        """OAuth authorization page with Google sign-in link."""
        require_admin(request)
        with SessionLocal() as db:
            srv = db.query(McpServer).filter(McpServer.id == server_id).first()
            if not srv:
                raise HTTPException(404, "Server not found")
            if not srv.oauth_config:
                raise HTTPException(400, "Server has no OAuth config")

            oauth_cfg = _sanitize_mcp_oauth_config(json.loads(srv.oauth_config))
            keys_file = oauth_cfg.get("keys_file", "")
            if not keys_file or not os.path.exists(keys_file):
                raise HTTPException(400, "OAuth keys file not found")

            with open(keys_file, encoding="utf-8") as f:
                keys_data = json.load(f)
            keys = keys_data.get("installed") or keys_data.get("web")
            if not keys:
                raise HTTPException(400, "Invalid OAuth keys file format")

            client_id = keys["client_id"]
            scopes = oauth_cfg.get("scopes", [])

            redirect_uri = _mcp_oauth_redirect_uri()

            params = {
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": " ".join(scopes),
                "access_type": "offline",
                "prompt": "consent",
                "state": server_id,
            }
            auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)

            host = request.headers.get("host", "")
            is_local = host.startswith("localhost") or host.startswith("127.0.0.1")

            if is_local:
                return RedirectResponse(auth_url)
            else:
                return HTMLResponse(_oauth_authorize_page(auth_url, server_id, redirect_uri))

    def _is_google_flow(server_id: str) -> bool:
        with SessionLocal() as db:
            srv = db.query(McpServer).filter(McpServer.id == server_id).first()
            return bool(srv and srv.oauth_config)

    def _expired() -> HTMLResponse:
        return HTMLResponse(_oauth_result_page(
            "Sign-in expired",
            "This sign-in link is no longer valid. Press Reconnect on the MCP server in Outis and try again.",
        ), status_code=400)

    @router.get("/oauth/callback")
    async def oauth_callback(request: Request, code: str = "", state: str = "", error: str = "",
                             error_description: str = ""):
        """OAuth callback. Generic flows via pending-state registry; else legacy Google."""
        require_admin(request)
        from src.mcp_host.oauth import refuse_pending, resolve_pending
        if error or not code:
            refuse_pending(state)
            return HTMLResponse(_oauth_refused_page(error, error_description), status_code=400)
        if resolve_pending(state, code):
            return HTMLResponse(_oauth_result_page(
                "Authorization Successful",
                "The MCP server is connecting. You can close this window and return to Outis.",
                success=True,
            ))
        if not _is_google_flow(state):
            return _expired()
        return await _exchange_and_connect(state, code, request)

    @router.post("/oauth/exchange/{server_id}")
    async def oauth_exchange(server_id: str, request: Request, callback_url: str = Form(...)):
        """Manual code exchange from pasted callback URL."""
        require_admin(request)
        try:
            parsed = urllib.parse.urlparse(callback_url)
            params = urllib.parse.parse_qs(parsed.query)
            code = params.get("code", [None])[0]
            if params.get("error"):
                return HTMLResponse(_oauth_refused_page(params["error"][0]), status_code=400)
            if not code:
                return HTMLResponse(_oauth_result_page("Error", "No authorization code found in the URL. Make sure you copied the full URL from your browser."), status_code=400)
        except Exception:
            return HTMLResponse(_oauth_result_page("Error", "Invalid URL format."), status_code=400)

        state = params.get("state", [None])[0]
        from src.mcp_host.oauth import resolve_pending
        if state and resolve_pending(state, code):
            return HTMLResponse(_oauth_result_page(
                "Authorization Successful",
                "The MCP server is connecting. You can close this window and return to Outis.",
                success=True,
            ))

        if not _is_google_flow(server_id):
            return _expired()
        return await _exchange_and_connect(server_id, code, request)

    async def _exchange_and_connect(server_id: str, code: str, request: Request):
        """Exchange auth code for tokens, connect server."""
        with SessionLocal() as db:
            try:
                srv = db.query(McpServer).filter(McpServer.id == server_id).first()
                if not srv:
                    return HTMLResponse(_oauth_result_page("Error", "Server not found."), status_code=404)
                if not srv.oauth_config:
                    return HTMLResponse(_oauth_result_page("Error", "No OAuth config."), status_code=400)

                oauth_cfg = _sanitize_mcp_oauth_config(json.loads(srv.oauth_config))
                keys_file = oauth_cfg.get("keys_file", "")
                token_file = oauth_cfg.get("token_file", "")
                if not keys_file or not token_file:
                    raise HTTPException(400, "OAuth keys/token file not configured")

                with open(keys_file, encoding="utf-8") as f:
                    keys_data = json.load(f)
                keys = keys_data.get("installed") or keys_data.get("web")
                client_id = keys["client_id"]
                client_secret = keys["client_secret"]

                redirect_uri = _mcp_oauth_redirect_uri()

                async with httpx.AsyncClient() as client:
                    resp = await client.post(
                        "https://oauth2.googleapis.com/token",
                        data={
                            "code": code,
                            "client_id": client_id,
                            "client_secret": client_secret,
                            "redirect_uri": redirect_uri,
                            "grant_type": "authorization_code",
                        },
                    )

                if resp.status_code != 200:
                    err = resp.text
                    logger.error(f"OAuth token exchange failed: {err}")
                    return HTMLResponse(_oauth_result_page("Authorization Failed", f"Google returned an error: {err}"), status_code=400)

                tokens = resp.json()
                logger.info(f"OAuth tokens received for server {server_id}")

                os.makedirs(os.path.dirname(token_file), exist_ok=True)
                atomic_write_json(token_file, tokens, indent=2, mode=0o600)
                logger.info(f"Saved OAuth tokens to {token_file}")

                args = json.loads(srv.args) if srv.args else []
                env = json.loads(srv.env) if srv.env else {}
                connected = await _connect_reporting_failure(
                    server_id=server_id,
                    name=srv.name,
                    transport=srv.transport,
                    command=srv.command,
                    args=args,
                    env=env,
                    url=srv.url,
                    headers=server_request_headers(srv),
                )

                if connected:
                    status = mcp_manager.get_server_status(server_id)
                    tool_count = status.get("tool_count", 0)
                    return HTMLResponse(_oauth_result_page(
                        "Authorization Successful",
                        f"{srv.name} connected with {tool_count} tools. You can close this window.",
                        success=True,
                    ))
                else:
                    status = mcp_manager.get_server_status(server_id)
                    return HTMLResponse(_oauth_result_page(
                        "Authorized but Connection Failed",
                        f"Tokens saved, but the server failed to connect: {status.get('error', 'unknown error')}. Try reconnecting from Settings.",
                    ))
            except HTTPException as e:
                logger.warning(f"OAuth callback rejected: {e.detail}")
                return HTMLResponse(_oauth_result_page("Error", str(e.detail)), status_code=e.status_code)
            except Exception as e:
                logger.exception(f"OAuth callback error: {e}")
                return HTMLResponse(_oauth_result_page("Error", str(e)), status_code=500)

    return router


def _oauth_authorize_page(
    auth_url: str,
    server_id: str,
    redirect_uri: str,
) -> str:
    """Google sign-in link + URL paste-back form, remote access."""
    # escape: server_id from OAuth state, untrusted
    auth_url = html.escape(auth_url, quote=True)
    server_id = html.escape(server_id, quote=True)
    redirect_uri = html.escape(redirect_uri, quote=True)
    return f"""<!DOCTYPE html>
<html><head>
<meta charset="UTF-8">{FAVICON_LINK_HTML}<title>Authorize — {BRAND_NAME}</title>
<style>
  body {{ font-family: 'Fira Code', monospace; background: #0f0f0f; color: #e0e0e0;
    display: flex; justify-content: center; align-items: center; min-height: 100vh; }}
  .card {{ background: #1a1a1a; border: 1px solid #333; border-radius: 12px;
    padding: 2rem; max-width: 480px; text-align: center; }}
  h2 {{ color: #e06c75; margin-bottom: 0.5rem; font-size: 1.1rem; }}
  p {{ color: #aaa; font-size: 0.82rem; line-height: 1.6; margin: 0.8rem 0; }}
  .step {{ text-align: left; color: #ccc; font-size: 0.82rem; line-height: 1.7; margin: 1rem 0; }}
  .step b {{ color: #e06c75; }}
  a.auth-link {{
    display: inline-block; margin: 1rem 0; padding: 0.6rem 1.5rem;
    background: #e06c75; color: #fff; text-decoration: none; border-radius: 6px;
    font-weight: 600; font-size: 0.9rem;
  }}
  a.auth-link:hover {{ background: #c55; }}
  input[type=text] {{
    width: 100%; padding: 0.5rem; margin: 0.5rem 0;
    background: #0f0f0f; border: 1px solid #333; border-radius: 6px;
    color: #e0e0e0; font-family: 'Fira Code', monospace; font-size: 0.8rem;
  }}
  input:focus {{ outline: none; border-color: #e06c75; }}
  button {{
    padding: 0.5rem 1.5rem; border: none; border-radius: 6px;
    background: #e06c75; color: #fff; font-weight: 600; cursor: pointer;
    font-family: 'Fira Code', monospace; font-size: 0.85rem; margin-top: 0.3rem;
  }}
  button:hover {{ background: #c55; }}
  .divider {{ border-top: 1px solid #333; margin: 1.2rem 0; }}
</style></head>
<body><div class="card">
  <h2>Authorize Google Account</h2>
  <div class="step">
    <b>1.</b> Click the button below to sign in with Google<br>
    <b>2.</b> After approving, your browser will show an error page — that's normal<br>
    <b>3.</b> Copy the full URL from your browser's address bar<br>
    <b>4.</b> Paste it below and click Connect
  </div>
  <a class="auth-link" href="{auth_url}" target="_blank" rel="noopener">Sign in with Google</a>
  <div class="divider"></div>
  <!-- Relative action: the browser resolves it against the origin this page was
       served from, so the form follows the user through any proxy without the
       app having to know the scheme or the host. An absolute http:// action is
       blocked as mixed content on exactly the HTTPS deployments that need
       paste-back, and request.url.scheme cannot be trusted to spot them —
       uvicorn only honours X-Forwarded-Proto from a peer in
       --forwarded-allow-ips, which defaults to 127.0.0.1 and excludes a proxy
       arriving over the Docker bridge. -->
  <form method="POST" action="/api/mcp/oauth/exchange/{server_id}">
    <p>Paste the URL from your browser after signing in:</p>
    <input type="text" name="callback_url" placeholder="{redirect_uri}?code=..." required>
    <br><button type="submit">Connect</button>
  </form>
</div></body></html>"""


def _oauth_refused_page(error: str, description: str = "") -> str:
    if error == "access_denied":
        return _oauth_result_page("Sign-in cancelled", "Access was not granted, so the MCP server is not connected. "
                                                       "Press Reconnect on it in Outis to try again.")
    reason = description or error
    return _oauth_result_page(
        "Sign-in failed",
        (f"The sign-in service reported: {reason[:300]}. " if reason else "The sign-in service sent no code back. ")
        + "Press Reconnect on the MCP server in Outis to try again.")


def _oauth_result_page(title: str, message: str, success: bool = False) -> str:
    """Simple OAuth result HTML page."""
    safe_title = html.escape(title)
    safe_message = html.escape(message)
    color = "#00661a" if success else "#e06c75"
    icon = "&#10003;" if success else "&#10007;"
    return f"""<!DOCTYPE html>
<html><head>
<meta charset="UTF-8">{FAVICON_LINK_HTML}<title>{safe_title}</title>
<style>
  body {{ font-family: 'Fira Code', monospace; background: #0f0f0f; color: #e0e0e0;
    display: flex; justify-content: center; align-items: center; min-height: 100vh; }}
  .card {{ background: #1a1a1a; border: 1px solid #333; border-radius: 12px;
    padding: 2rem; max-width: 420px; text-align: center; }}
  .icon {{ font-size: 3rem; color: {color}; margin-bottom: 1rem; }}
  h2 {{ color: {color}; margin-bottom: 0.5rem; font-size: 1.1rem; }}
  p {{ color: #aaa; font-size: 0.85rem; line-height: 1.5; }}
</style></head>
<body><div class="card">
  <div class="icon">{icon}</div>
  <h2>{safe_title}</h2>
  <p>{safe_message}</p>
</div></body></html>"""
