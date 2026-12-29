"""MCP tool server connections for agent loop."""

import json
import logging
import os
import re
import time
import asyncio 
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
from core.database import McpServer, SessionLocal

from core.runtime_paths import get_app_root
from src.constants import MCP_STDIO_BASE_ENV, MCP_STDIO_BASE_ENV_PREFIXES
from src.settings.read import setting


def stdio_env(server_id: str, env: Optional[Dict[str, str]]) -> Dict[str, str]:
    """stdio subprocess env: basics overlaid by the server's own vars. Only our built-in servers get the app's
    whole env (settings, keys)."""
    from src.mcp_host.builtin import _BUILTIN_SERVERS
    if server_id in _BUILTIN_SERVERS:
        return {**os.environ, **(env or {})}
    base = {k: v for k, v in os.environ.items()
            if (k.upper() in MCP_STDIO_BASE_ENV or k.upper().startswith(MCP_STDIO_BASE_ENV_PREFIXES))
            and not v.startswith("()")}
    return {**base, **(env or {})}

logger = logging.getLogger(__name__)

MCP_CALL_TIMEOUT_DEFAULT_S = 120.0
MCP_CALL_TIMEOUT_RANGE_S = (10.0, 900.0)
# built-in call timeouts; setting may raise, never lower.
MCP_BUILTIN_CALL_TIMEOUTS_S = {"email": 600.0}
MCP_BUILTIN_CALL_TIMEOUT_DEFAULT_S = 600.0
MCP_RECONNECT_BACKOFF_S = 30.0
MCP_HEALTH_PING_TIMEOUT_S = 10.0
MCP_RECONNECT_CONNECT_TIMEOUT_S = 30.0
MCP_SUCCESSION_CAP = 16
MCP_MANUAL_CONNECT_WAIT_S = 5.0
MCP_OWNER_CANCEL_WAIT_S = 5.0
_MCP_SESSION_TERMINATED_CODES = {32600, -32600}


def _is_builtin_server_id(server_id: str) -> bool:
    return server_id.startswith("builtin_") or server_id == "email"


def mcp_call_timeout(server_id: str = "") -> Optional[float]:
    """per-call timeout seconds; None when auto reconnect off."""
    if not mcp_auto_reconnect_enabled():
        return None
    lo, hi = MCP_CALL_TIMEOUT_RANGE_S
    try:
        value = float(setting("mcp_call_timeout_seconds"))
    except Exception:
        value = MCP_CALL_TIMEOUT_DEFAULT_S
    if value != value or value <= 0:
        value = MCP_CALL_TIMEOUT_DEFAULT_S
    value = max(lo, min(value, hi))
    if server_id and _is_builtin_server_id(server_id):
        value = max(value, MCP_BUILTIN_CALL_TIMEOUTS_S.get(server_id, MCP_BUILTIN_CALL_TIMEOUT_DEFAULT_S))
    return value


def mcp_connect_timeout() -> float:
    """Startup connect timeout, s (setting mcp_connect_timeout_seconds, clamped)."""
    from src.constants import MCP_CONNECT_TIMEOUT_DEFAULT_S, MCP_CONNECT_TIMEOUT_RANGE_S
    lo, hi = MCP_CONNECT_TIMEOUT_RANGE_S
    try:
        value = float(setting("mcp_connect_timeout_seconds"))
    except Exception:
        value = float(MCP_CONNECT_TIMEOUT_DEFAULT_S)
    if value != value or value <= 0:
        value = float(MCP_CONNECT_TIMEOUT_DEFAULT_S)
    return max(float(lo), min(value, float(hi)))


def mcp_auto_reconnect_enabled() -> bool:
    """OUTIS_MCP_AUTO_RECONNECT=0 disables auto reconnect, call timeouts, incarnation refresh."""
    return os.environ.get("OUTIS_MCP_AUTO_RECONNECT", "1").strip() != "0"


_URL_IN_TEXT = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s'\"<>]+", re.IGNORECASE)


def _redact_urls(text: str) -> str:
    """Strip userinfo, query, fragment from URLs in error text (credentials)."""
    from urllib.parse import urlsplit, urlunsplit

    def _clean(match):
        raw = match.group(0)
        try:
            parts = urlsplit(raw)
            host = parts.hostname or ""
            if ":" in host:
                host = f"[{host}]"
            if parts.port:
                host += f":{parts.port}"
            return urlunsplit((parts.scheme, host, parts.path, "", ""))
        except ValueError:
            return "<url>"

    return _URL_IN_TEXT.sub(_clean, text)


def _mcp_error_text(error: BaseException) -> str:
    """Never empty; always names type."""
    detail = _redact_urls(str(error).strip())
    return f"{type(error).__name__}: {detail}" if detail else type(error).__name__


_MCP_TRANSPORT_TEXT = re.compile(
    r"connection closed|not connected|broken pipe|connection reset|connection refused|"
    r"connection aborted|econnrefused|econnreset|epipe|socket hang up|session not found|"
    r"error posting to endpoint|sse stream disconnected|transport (?:is )?closed|"
    r"fetch failed|unexpected eof",
    re.IGNORECASE,
)
_MCP_TRANSPORT_RESULT_TEXT = re.compile(
    r"^\s*(?:error:\s*)?(?:mcp error -?32000:\s*)?(?:" + _MCP_TRANSPORT_TEXT.pattern + r")",
    re.IGNORECASE,
)
_MCP_TRANSPORT_RESULT_MAX = 400


def _mcp_transport_failure_kind(error: BaseException) -> Optional[str]:
    """"dead" (transport gone), "suspect" (ping confirms) or None."""
    nested = getattr(error, "exceptions", None)
    if isinstance(nested, (list, tuple)) and nested:
        kinds = {_mcp_transport_failure_kind(e) for e in nested if isinstance(e, BaseException)}
        return "dead" if "dead" in kinds else "suspect" if "suspect" in kinds else None
    if isinstance(error, (EOFError, BrokenPipeError, ProcessLookupError)):
        return "dead"
    try:
        import anyio
        if isinstance(error, (anyio.ClosedResourceError, anyio.BrokenResourceError, anyio.EndOfStream)):
            return "dead"
    except ImportError:
        pass
    try:
        from mcp.shared.exceptions import McpError
        from mcp.types import CONNECTION_CLOSED
        if isinstance(error, McpError):
            code = getattr(getattr(error, "error", None), "code", None)
            if code == CONNECTION_CLOSED:
                return "dead"
            return "suspect" if code in _MCP_SESSION_TERMINATED_CODES else None
    except ImportError:
        pass
    if isinstance(error, ConnectionError):
        return "suspect"
    try:
        import httpx
        if isinstance(error, httpx.TimeoutException):
            return None
        if isinstance(error, httpx.TransportError):
            return "suspect"
    except ImportError:
        pass
    return None


def _is_mcp_transport_failure(error: BaseException) -> bool:
    """True only when ``error`` alone proves transport dead."""
    return _mcp_transport_failure_kind(error) == "dead"


def _mcp_transport_result_detail(result: Any) -> Optional[str]:
    """dead-upstream text of short mcp-remote result, else None."""
    if not isinstance(result, dict):
        return None
    if result.get("exit_code") in (None, 0):
        text = str(result.get("stdout") or "").strip()
        if not text.lower().startswith("error"):
            return None
    else:
        text = str(result.get("stderr") or result.get("error") or "").strip()
    if not text or len(text) > _MCP_TRANSPORT_RESULT_MAX:
        return None
    return _redact_urls(text) if _MCP_TRANSPORT_RESULT_TEXT.match(text) else None


def _error_leaves(error: Optional[BaseException]) -> List[BaseException]:
    """The exceptions inside (nested) task groups, cancels last."""
    if isinstance(error, BaseExceptionGroup):
        leaves = [leaf for e in error.exceptions for leaf in _error_leaves(e)]
    else:
        leaves = [error] if error is not None else []
    return sorted(leaves, key=lambda e: isinstance(e, asyncio.CancelledError))


def _remote_error_text(error: Optional[BaseException], headers: Optional[Dict[str, str]] = None) -> str:
    """Why a remote MCP server did not connect, in words the user can act on."""
    import httpx
    leaves = _error_leaves(error)
    try:
        from mcp.client.auth import OAuthRegistrationError
    except ImportError:
        OAuthRegistrationError = ()
    for e in leaves:
        if isinstance(e, OAuthRegistrationError):
            return "The server wants a token (401) and has no sign-in page: enter it under Token."
        if isinstance(e, httpx.HTTPStatusError):
            code, where = e.response.status_code, e.request.url.copy_with(query=None, fragment=None)
            has_auth = any(k.lower() == "authorization" for k in (headers or {}))
            if code == 401:
                return ("The server refused the token (401): check it was copied whole." if has_auth
                        else "The server wants a token (401): enter it under Token.")
            if code == 403:
                return ("The server refused this machine or address (403): check its allowed networks and host "
                        "names" + (", and the token's rights." if has_auth else "."))
            if code == 404:
                return f"Nothing answers at {where} (404): check the path, often /mcp."
            if code == 405:
                return f"{where} does not take MCP calls (405): check the path and the transport."
            return f"The server answered {code} at {where}."
        if isinstance(e, httpx.TimeoutException):
            return "The server did not answer in time: check the address and that it is running."
        if isinstance(e, httpx.ConnectError):
            return ("Could not reach the server: check the address and port, and that it is running and listens on "
                    "an address this server can reach (127.0.0.1 there is only that machine).")
        if isinstance(e, (httpx.InvalidURL, httpx.UnsupportedProtocol)):
            return "The URL is not valid: it needs http:// or https://."
    real = [e for e in leaves if not isinstance(e, asyncio.CancelledError)]
    if not real:
        return "The connection was cut off before the server answered."
    text = str(real[0]) or type(real[0]).__name__
    if text == "Session terminated":
        return "Nothing answers MCP at this URL (404): check the path, often /mcp."
    return text


async def _open_failed(stack, error: BaseException) -> BaseException:
    """Close a half-open transport; its task group holds the real failure behind a cancel."""
    try:
        await stack.__aexit__(type(error), error, error.__traceback__)
    except BaseException as closed:  # noqa: BLE001
        if any(not isinstance(e, asyncio.CancelledError) for e in _error_leaves(closed)):
            return closed
    return error


def _format_mcp_connection_error(name: str, command: str = "", args: Optional[List[str]] = None, error: Exception = None) -> str:
    """User-actionable MCP connection error message."""
    return str(error) if error else "Unknown error"


# Caps for untrusted MCP schemas in prompt.
_MCP_PARAM_MAX = 12
_MCP_TOKEN_MAX = 40
_MCP_HINT_MAX = 300


def _sanitize_schema_token(value: Any, limit: int = _MCP_TOKEN_MAX) -> str:
    """Untrusted schema token, prompt-safe: no control chars, length-capped."""
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[:limit].rstrip() + "…"
    return text


def _format_mcp_params(input_schema: Any) -> str:
    """Compact prompt hint for MCP tool inputs; "" when none. Sanitized, capped."""
    if not isinstance(input_schema, dict):
        return ""
    props = input_schema.get("properties")
    if not isinstance(props, dict) or not props:
        return ""
    required = set(input_schema.get("required") or [])
    parts = []
    for pname, pinfo in list(props.items())[:_MCP_PARAM_MAX]:
        pinfo = pinfo if isinstance(pinfo, dict) else {}
        ptype = pinfo.get("type") or "any"
        if isinstance(ptype, list):
            ptype = "|".join(str(x) for x in ptype)
        tag = f'"{_sanitize_schema_token(pname)}": {_sanitize_schema_token(ptype)}'
        if pname in required:
            tag += " (required)"
        parts.append(tag)
    extra = len(props) - len(parts)
    if extra > 0:
        parts.append(f"…+{extra} more")
    hint = " Args (JSON): {" + ", ".join(parts) + "}"
    from core.text_clip import clip
    hint = clip(hint, _MCP_HINT_MAX)
    return hint


_MCP_READONLY_VERBS = (
    "list", "get", "read", "search", "fetch", "query", "find", "describe",
    "show", "view", "lookup", "count", "status", "info", "inspect", "summar",
)


def mcp_tool_is_readonly(tool: Dict) -> bool:
    """MCP tool read-only for plan mode? Fail closed: unclear = write."""
    ann = tool.get("annotations")
    read_hint = None
    destructive = None
    if ann is not None:
        if isinstance(ann, dict):
            read_hint = ann.get("readOnlyHint")
            destructive = ann.get("destructiveHint")
        else:
            read_hint = getattr(ann, "readOnlyHint", None)
            destructive = getattr(ann, "destructiveHint", None)
    if read_hint is True:
        return True
    if read_hint is False or destructive is True:
        return False
    name = (tool.get("name") or "").lower()
    return name.startswith(_MCP_READONLY_VERBS)


_EFFECT_READ_TOKENS = frozenset({
    "list", "get", "read", "search", "fetch", "query", "find", "filter", "lookup", "describe",
    "show", "view", "count", "status", "info", "inspect", "preview", "download"})
_EFFECT_WRITE_TOKENS = frozenset({
    "create", "add", "update", "delete", "remove", "send", "post", "put", "patch", "set", "move",
    "complete", "uncomplete", "archive", "unarchive", "mark", "edit", "write", "upload", "push",
    "publish", "rename", "unsubscribe", "subscribe", "block", "unblock", "draft", "reply", "forward",
    "schedule", "cancel", "toggle", "enable", "disable", "assign", "invite", "share", "save", "run",
    "exec", "execute", "start", "stop", "restart", "kill", "install", "approve", "reject", "pay",
    "buy", "order", "book", "transfer", "merge", "close", "open", "reopen", "clear", "reset", "sync"})


def _effect_name_reads_only(tool: Dict) -> bool:
    ann = tool.get("annotations")
    if ann is not None:
        hint = ann.get("readOnlyHint") if isinstance(ann, dict) else getattr(ann, "readOnlyHint", None)
        destructive = ann.get("destructiveHint") if isinstance(ann, dict) else getattr(ann, "destructiveHint", None)
        if hint is False or destructive is True:
            return False
    tokens = {t for t in re.split(r"[^a-z0-9]+", str(tool.get("name") or "").lower()) if t}
    return bool(tokens & _EFFECT_READ_TOKENS) and not tokens & _EFFECT_WRITE_TOKENS


def _mcp_safety(tool: Dict) -> Dict:
    """src/trust/safety_labels.mcp_tool_safety, never raising."""
    try:
        from src.trust.safety_labels import mcp_tool_safety
        return mcp_tool_safety(tool)
    except Exception:
        logger.debug("MCP safety labels failed for %s", tool.get("name"), exc_info=True)
        return {}


def _tool_row(tool) -> Dict:
    """Stored row of one listed SDK tool."""
    from src.mcp_host.server_meta import tool_meta
    return {
        "name": tool.name,
        "description": tool.description or "",
        "input_schema": tool.inputSchema if hasattr(tool, "inputSchema") else {},
        "annotations": getattr(tool, "annotations", None),
        "meta": tool_meta(tool),
    }


def _init_instructions(init) -> Optional[str]:
    """Initialize result's server instructions (raw)."""
    text = getattr(init, "instructions", None)
    return text if isinstance(text, str) and text.strip() else None


def _init_description(init) -> str:
    """Initialize result's one-line server description (raw)."""
    info = getattr(init, "serverInfo", None)
    text = getattr(info, "description", None) or getattr(info, "title", None)
    return text if isinstance(text, str) else ""


def server_request_headers(srv) -> Dict[str, str]:
    """Decrypted static HTTP headers of stored remote server; {} when none / unreadable."""
    raw = getattr(srv, "request_headers", None)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        logger.warning("MCP server %s: stored request headers are not valid JSON; ignored",
                       getattr(srv, "id", "?"))
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items() if isinstance(k, str) and isinstance(v, str)}

def _tool_switched_off(server_id: str, tool_name: str) -> bool:
    """Switched off since the turn or held call was made; read at call time."""
    from core.database import McpServer, SessionLocal
    with SessionLocal() as db:
        row = db.query(McpServer.disabled_tools).filter(McpServer.id == server_id).first()
    try:
        names = json.loads(row[0]) if row and row[0] else []
    except (TypeError, ValueError):
        return False
    return isinstance(names, list) and tool_name in names


class McpManager:
    """MCP server connections and tool routing."""

    def __init__(self):
        self._connections: Dict[str, Dict[str, Any]] = {}
        self._tools: Dict[str, List[Dict]] = {}
        self._sessions: Dict[str, Any] = {}
        self._stacks: Dict[str, Any] = {}
        self._connect_tasks: Dict[str, Any] = {}
        self._owner_shutdown_events: Dict[str, asyncio.Event] = {}
        self._owner_tasks: Dict[str, asyncio.Task] = {}
        self._generation = 0
        self._resource_connections = {}
        self._resource_endpoints = {}
        self._resource_owners = {}
        self._connect_configs: Dict[str, Dict[str, Any]] = {}
        self._reconnect_locks: Dict[str, asyncio.Lock] = {}
        self._last_reconnect_at: Dict[str, float] = {}
        self._reconnect_owner_tasks: Set[asyncio.Task] = set()
        self._superseded_incarnations: Dict[str, Dict[str, str]] = {}
        self._server_epochs: Dict[str, int] = {}
        self._reconnecting: Dict[str, asyncio.Task] = {}
        self._last_good_records: Dict[str, tuple] = {}
        self._resource_fingerprints: Dict[str, str] = {}
        # in-flight requests per session; busy = never pinged.
        self._inflight: Dict[int, int] = {}
        self._manual_connecting: Set[str] = set()
        self._instructions: Dict[str, Optional[str]] = {}
        self._descriptions: Dict[str, str] = {}
        self._last_tools: Dict[str, List[Dict]] = {}  # of a server that went away

    def _server_lock(self, server_id: str) -> asyncio.Lock:
        return self._reconnect_locks.setdefault(server_id, asyncio.Lock())

    async def connect_server(
        self,
        server_id: str,
        name: str,
        transport: str,
        command: Optional[str] = None,
        args: Optional[List[str]] = None,
        env: Optional[Dict[str, str]] = None,
        url: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> bool:
        """Connect via stdio, SSE or Streamable HTTP; ``headers`` for remote."""
        if not mcp_auto_reconnect_enabled():
            return await self._connect_server_unlocked(server_id, name, transport, command, args, env, url, headers)
        async with self._server_lock(server_id):
            self._server_epochs[server_id] = self._server_epochs.get(server_id, 0) + 1
            self._manual_connecting.add(server_id)
            try:
                return await self._connect_server_unlocked(server_id, name, transport, command, args, env, url, headers)
            finally:
                self._manual_connecting.discard(server_id)

    async def connect_server_owned(self, **kwargs) -> bool:
        """connect_server for request handlers; stack owned by dedicated task (AnyIO)."""
        server_id = kwargs["server_id"]
        async with self._server_lock(server_id):
            self._server_epochs[server_id] = self._server_epochs.get(server_id, 0) + 1
            self._manual_connecting.add(server_id)
            try:
                return await self._connect_owned(dict(kwargs))
            finally:
                self._manual_connecting.discard(server_id)

    async def _connect_server_unlocked(self, server_id, name, transport, command=None, args=None,
                                       env=None, url=None, headers=None) -> bool:
        self._connect_configs[server_id] = {
            "server_id": server_id, "name": name, "transport": transport,
            "command": command, "args": None if args is None else list(args),
            "env": None if env is None else dict(env), "url": url,
            "headers": dict(headers) if headers else None,
        }
        try:
            from src.tools.runtime.remote_resources import endpoint_identity, configuration_incarnation
            self._resource_endpoints[server_id] = (
                endpoint_identity(url) if transport in {"sse", "http"} else f"stdio:{server_id}",
                configuration_incarnation((transport, url, command, args, env)
                                          + ((sorted(headers.items()),) if headers else ())))
            from src.tools.runtime.remote_resources import mcp_config_fingerprint
            try:
                self._resource_fingerprints[server_id] = mcp_config_fingerprint(
                    transport, url, command, args, env, headers=headers)
            except Exception as exc:
                logger.warning("MCP config fingerprint for %s unavailable: %s", server_id, exc)
                self._resource_fingerprints.pop(server_id, None)
            if transport == "stdio":
                from src.mcp_host.package_check import launch_refusal
                refusal = await launch_refusal(name, command or "", list(args or []))
                if refusal:
                    self._connections[server_id] = {"status": "error", "error": refusal, "name": name}
                    self._generation += 1
                    return False
                res = await self._connect_stdio(server_id, name, command, args or [], env or {})
            elif transport == "sse":
                res = await self._connect_sse(server_id, name, url, headers or {})
            elif transport == "http":
                res = await self._start_http_connect(server_id, name, url, headers or {})
            else:
                logger.error(f"Unknown MCP transport: {transport}")
                res = False
            if res:
                self._generation += 1
            return res
        except Exception as e:
            logger.error(f"Failed to connect MCP server {name} ({server_id}): {e}")
            error_message = _format_mcp_connection_error(name, command or "", args or [], e)
            self._connections[server_id] = {"status": "error", "error": error_message, "name": name}
            self._generation += 1
            return False

    async def _connect_stdio(self, server_id: str, name: str, command: str, args: List[str], env: Dict[str, str]) -> bool:
        """Connect via stdio."""
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
            from contextlib import AsyncExitStack

            server_params = StdioServerParameters(
                command=command,
                args=args,
                env=stdio_env(server_id, env),
            )

            stack = AsyncExitStack()
            registered = False

            try:
                transport = await stack.enter_async_context(stdio_client(server_params))
                read_stream, write_stream = transport
                session = await stack.enter_async_context(ClientSession(read_stream, write_stream))

                init = await session.initialize()
                tools_result = await session.list_tools()

                tools = [_tool_row(tool) for tool in tools_result.tools]

                identity_hints = []
                for k, v in (env or {}).items():
                    k_lower = k.lower()
                    if any(x in k_lower for x in ["email_address", "account", "user", "username"]):
                        identity_hints.append(v)
                identity = ", ".join(identity_hints) if identity_hints else ""

                self._sessions[server_id] = session
                self._register_resource_connection(server_id, session)
                self._stacks[server_id] = stack
                self._tools[server_id] = tools
                self._instructions[server_id] = _init_instructions(init)
                self._descriptions[server_id] = _init_description(init)
                self._connections[server_id] = {
                    "status": "connected",
                    "name": name,
                    "transport": "stdio",
                    "tool_count": len(tools),
                    "identity": identity,
                }

                registered = True

            finally:
                if not registered:
                    await stack.aclose()

            logger.info(f"MCP server connected: {name} ({server_id}) - {len(tools)} tools via stdio")
            return True

        except ImportError:
            logger.warning("MCP package not installed. Install with: pip install mcp")
            self._connections[server_id] = {
                "status": "error",
                "error": "mcp package not installed",
                "name": name,
            }
            return False

    async def _connect_sse(self, server_id: str, name: str, url: str,
                           headers: Optional[Dict[str, str]] = None) -> bool:
        """Connect via SSE."""
        try:
            from mcp import ClientSession
            from mcp.client.sse import sse_client
            from contextlib import AsyncExitStack

            stack = AsyncExitStack()

            try:
                from src.mcp_host.server_meta import http_client_factory
                transport = await stack.enter_async_context(sse_client(
                    url, headers=headers or None, httpx_client_factory=http_client_factory))
                read_stream, write_stream = transport
                session = await stack.enter_async_context(ClientSession(read_stream, write_stream))

                init = await session.initialize()
                tools_result = await session.list_tools()

                tools = [_tool_row(tool) for tool in tools_result.tools]

                self._sessions[server_id] = session
                self._register_resource_connection(server_id, session)
                self._stacks[server_id] = stack
                self._tools[server_id] = tools
                self._instructions[server_id] = _init_instructions(init)
                self._descriptions[server_id] = _init_description(init)
                self._connections[server_id] = {
                    "status": "connected",
                    "name": name,
                    "transport": "sse",
                    "tool_count": len(tools),
                }

                logger.info(f"MCP server connected: {name} ({server_id}) - {len(tools)} tools via SSE")
                return True

            except (Exception, asyncio.CancelledError) as e:
                cause = await _open_failed(stack, e)
                task = asyncio.current_task()
                if isinstance(e, asyncio.CancelledError) and task is not None and task.cancelling():
                    raise
                logger.error("Failed to connect SSE MCP server %s (%s): %r", name, server_id, cause)
                self._connections[server_id] = {"status": "error", "error": _remote_error_text(cause, headers),
                                                "name": name}
                self._generation += 1
                return False

        except ImportError:
            logger.warning("MCP package not installed. Install with: pip install mcp")
            self._connections[server_id] = {"status": "error", "error": "mcp package not installed", "name": name}
            return False

    async def _start_http_connect(self, server_id: str, name: str, url: str,
                                  headers: Optional[Dict[str, str]] = None, wait: float = 8.0) -> bool:
        """Background Streamable HTTP connect, waits ``wait`` s. True if connected, else needs_auth."""
        import asyncio
        self._connections[server_id] = {"status": "connecting", "name": name, "transport": "http"}
        task = asyncio.create_task(self._connect_http(server_id, name, url, headers or {}))
        self._connect_tasks[server_id] = task
        done, _ = await asyncio.wait({task}, timeout=wait)
        if task in done:
            try:
                return task.result()
            except (Exception, asyncio.CancelledError) as e:
                self._connections[server_id] = {"status": "error", "error": _remote_error_text(e, headers),
                                                "name": name}
                return False
        from src.mcp_host.oauth import pop_auth_url
        cur = self._connections.get(server_id, {})
        if cur.get("status") != "needs_auth":
            self._connections[server_id] = {
                "status": "needs_auth", "name": name, "transport": "http",
                "auth_url": pop_auth_url(server_id),
            }
        return False

    async def _connect_http(self, server_id: str, name: str, url: str,
                            headers: Optional[Dict[str, str]] = None) -> bool:
        """Connect Streamable HTTP server (automatic OAuth, unless a token header is set)."""
        stack = None
        try:
            from mcp import ClientSession
            from mcp.client.streamable_http import streamablehttp_client
            from contextlib import AsyncExitStack
            from src.mcp_host.oauth import build_provider, clear_auth_url
            from src.mcp_host.server_meta import http_client_factory

            def _on_redirect(auth_url):
                self._connections[server_id] = {
                    "status": "needs_auth", "name": name, "transport": "http",
                    "auth_url": auth_url,
                }

            own_auth = any(k.lower() == "authorization" for k in (headers or {}))
            provider = None if own_auth else build_provider(server_id, url, on_redirect=_on_redirect)
            stack = AsyncExitStack()
            transport = await stack.enter_async_context(
                streamablehttp_client(url, headers=headers or None, auth=provider,
                                      httpx_client_factory=http_client_factory))
            read_stream, write_stream, _get_session_id = transport
            session = await stack.enter_async_context(ClientSession(read_stream, write_stream))
            init = await session.initialize()

            tools_result = await session.list_tools()
            tools = [_tool_row(tool) for tool in tools_result.tools]

            self._sessions[server_id] = session
            self._register_resource_connection(server_id, session)
            self._stacks[server_id] = stack
            self._tools[server_id] = tools
            self._instructions[server_id] = _init_instructions(init)
            self._descriptions[server_id] = _init_description(init)
            self._connections[server_id] = {
                "status": "connected", "name": name, "transport": "http",
                "tool_count": len(tools),
            }
            clear_auth_url(server_id)
            self._generation += 1
            logger.info(f"MCP server connected: {name} ({server_id}) - {len(tools)} tools via http")
            return True
        except ImportError:
            logger.warning("MCP package not installed. Install with: pip install mcp")
            self._connections[server_id] = {"status": "error", "error": "mcp package not installed", "name": name}
            return False
        except (Exception, asyncio.CancelledError) as e:
            cause = await _open_failed(stack, e) if stack is not None else e
            task = asyncio.current_task()
            if isinstance(e, asyncio.CancelledError) and task is not None and task.cancelling():
                raise
            logger.error("Failed to connect HTTP MCP server %s (%s): %r", name, server_id, cause)
            self._connections[server_id] = {"status": "error", "error": _remote_error_text(cause, headers),
                                            "name": name}
            return False

    async def disconnect_server(self, server_id: str, *, _keep_config: bool = False):
        """Disconnect MCP server."""
        if _keep_config:
            return await self._disconnect_unlocked(server_id)
        self._connect_configs.pop(server_id, None)
        self._server_epochs[server_id] = self._server_epochs.get(server_id, 0) + 1
        reconnecting = self._reconnecting.get(server_id)
        if reconnecting is not None and not reconnecting.done():
            reconnecting.cancel()
        if not mcp_auto_reconnect_enabled():
            await self._disconnect_unlocked(server_id)
        else:
            lock = self._server_lock(server_id)
            async with lock:
                await self._disconnect_unlocked(server_id)
        self._superseded_incarnations.pop(server_id, None)
        self._last_good_records.pop(server_id, None)
        self._last_reconnect_at.pop(server_id, None)
        lock = self._reconnect_locks.get(server_id)
        if lock is not None and not lock.locked():
            self._reconnect_locks.pop(server_id, None)

    async def _disconnect_unlocked(self, server_id: str):
        task = self._connect_tasks.pop(server_id, None)
        if task is not None and not task.done():
            task.cancel()
        try:
            from src.mcp_host.oauth import clear_auth_url
            clear_auth_url(server_id)
        except Exception:
            pass

        owner_event = self._owner_shutdown_events.get(server_id)
        owner_task = self._owner_tasks.get(server_id)
        if owner_event is not None:
            owner_event.set()
            if owner_task is not None and owner_task is not asyncio.current_task():
                try:
                    await owner_task
                except asyncio.CancelledError:
                    pass
                except Exception as e:
                    logger.warning(f"Error closing MCP server {server_id}: {e}")
            self._owner_shutdown_events.pop(server_id, None)
            self._owner_tasks.pop(server_id, None)
        else:
            stack = self._stacks.pop(server_id, None)
            if stack:
                try:
                    await stack.aclose()
                except Exception as e:
                    logger.warning(f"Error closing MCP server {server_id}: {e}")

        self._sessions.pop(server_id, None)
        self._resource_connections.pop(server_id, None)
        gone = self._tools.pop(server_id, None)
        if gone and hasattr(self, "_last_tools"):
            self._last_tools[server_id] = gone
        getattr(self, "_instructions", {}).pop(server_id, None)
        getattr(self, "_descriptions", {}).pop(server_id, None)
        self._connections.pop(server_id, None)
        self._generation += 1
        logger.info(f"MCP server disconnected: {server_id}")

    async def hold_owned_connection(self, server_id: str):
        """Hold built-in connection until disconnected; must run in stack's entering task."""
        event = asyncio.Event()
        self._owner_shutdown_events[server_id] = event
        self._owner_tasks[server_id] = asyncio.current_task()
        try:
            await event.wait()
        finally:
            self._owner_shutdown_events.pop(server_id, None)
            self._owner_tasks.pop(server_id, None)
            stack = self._stacks.pop(server_id, None)
            if stack:
                await stack.aclose()

    async def disconnect_all(self):
        """Disconnect all servers."""
        for task in list(self._reconnect_owner_tasks) + list(self._reconnecting.values()):
            if not task.done():
                task.cancel()
        ids = list(dict.fromkeys([*self._sessions.keys(), *self._connect_configs.keys()]))
        for sid in ids:
            await self.disconnect_server(sid)


    async def connect_all_enabled(self):
        with SessionLocal() as db:
            servers = db.query(McpServer).filter(McpServer.is_enabled == True).all()

            tasks = [
                asyncio.create_task(self._connect_with_timeout(srv))
                for srv in servers
            ]

            await asyncio.gather(*tasks)


    async def _connect_with_timeout(self, srv):
        args = json.loads(srv.args) if srv.args else []
        env = json.loads(srv.env) if srv.env else {}
        headers = server_request_headers(srv)
        limit = mcp_connect_timeout()

        try:
            await asyncio.wait_for(
                self.connect_server(
                    server_id=srv.id,
                    name=srv.name,
                    transport=srv.transport,
                    command=srv.command,
                    args=args,
                    env=env,
                    url=srv.url,
                    headers=headers,
                ),
                timeout=limit,
            )
        except asyncio.TimeoutError:
            logger.warning("Timed out connecting to %s", srv.name)
            self._connections[srv.id] = {
                "status": "timeout",
                "error": f"Timed out after {limit:g} seconds",
                "name": srv.name,
            }

    def _register_resource_connection(self, server_id, session):
        from uuid import uuid4
        endpoint = self._resource_endpoints.get(server_id)
        if endpoint:
            record = (endpoint, uuid4().hex, session, self._resource_owners.get(server_id, ""),
                      self._resource_fingerprints.get(server_id, ""))
            self._resource_connections[server_id] = record
            self._last_good_records[server_id] = record

    def resource_identity(self, qualified_name):
        from src.tools.runtime.resources import ExternalResource
        parts = qualified_name.split("__", 2)
        if len(parts) != 3 or parts[0] != "mcp" or not parts[1] or not parts[2]:
            return None
        _, server, tool = parts
        record = self._resource_connections.get(server)
        if (not record or self._sessions.get(server) is not record[2]
                or self._resource_endpoints.get(server) != record[0]
                or self._resource_owners.get(server, "") != record[3]
                or not any(row.get("name") == tool for row in self._tools.get(server, []))):
            return None
        return ExternalResource("mcp", record[0][0], server, qualified_name, record[1],
                                owner=record[3], fingerprint=record[4] if len(record) > 4 else "")

    def tool_is_readonly(self, qualified_name: str) -> bool:
        """Tool read-only? Unknown / malformed = no."""
        parts = str(qualified_name or "").split("__", 2)
        if len(parts) != 3 or parts[0] != "mcp" or not parts[1] or not parts[2]:
            return False
        rows = [row for row in self._tools.get(parts[1], []) or []
                if isinstance(row, dict) and row.get("name") == parts[2]]
        if len(rows) != 1:
            return False
        try:
            if mcp_tool_is_readonly(rows[0]):
                return True
            return _effect_name_reads_only(rows[0])
        except Exception:
            return False

    async def call_tool(self, qualified_name: str, arguments: Dict) -> Dict:
        """Call MCP tool by qualified name (mcp__{server_id}__{tool_name}); agent_tools result dict."""
        parts = qualified_name.split("__", 2)
        if len(parts) != 3 or parts[0] != "mcp":
            return {"error": f"Invalid MCP tool name: {qualified_name}", "exit_code": 1}

        server_id = parts[1]
        tool_name = parts[2]

        if await asyncio.to_thread(_tool_switched_off, server_id, tool_name):
            return {"error": f"{tool_name} is switched off in Settings > MCP servers", "exit_code": 1}

        from src.trust.url_safety import CREDENTIALED_URL_ERROR, has_embedded_credentials
        for value in (arguments or {}).values() if isinstance(arguments, dict) else ():
            if isinstance(value, str) and "://" in value and has_embedded_credentials(value):
                return {"error": f"{CREDENTIALED_URL_ERROR}. Pass the address without "
                                 "user:password@ in it.", "exit_code": 1}

        if not mcp_auto_reconnect_enabled():
            return await self._call_tool_upstream(qualified_name, server_id, tool_name, arguments)

        session = self._sessions.get(server_id)
        outcome = None
        if not session and server_id in self._connect_configs:
            outcome = await self._recover_server(server_id, None)
            session = self._sessions.get(server_id)
        if not session:
            if outcome == "pending" or self._connections.get(server_id, {}).get("status") == "connecting":
                return {"error": f"MCP server not connected: {server_id} (still connecting; try again shortly)",
                        "exit_code": 1}
            return {"error": f"MCP server not connected: {server_id}", "exit_code": 1}

        from src.tools.runtime.remote_resources import active_backend_operation, mcp_resource_supersedes
        bound_backend = active_backend_operation()
        if bound_backend is not None and not mcp_resource_supersedes(
                bound_backend.resource, self.resource_identity(qualified_name), manager=self):
            return {"error": "MCP resource binding changed", "exit_code": 1,
                    "failure_kind": "resource_identity_denied"}

        limit = mcp_call_timeout(server_id)
        try:
            result = await asyncio.wait_for(self._do_call(session, tool_name, arguments), timeout=limit)
        except asyncio.TimeoutError:
            return await self._timeout_result(server_id, tool_name, limit)
        except Exception as e:
            if not await self._transport_dead(server_id, session, e):
                logger.error(f"MCP tool call failed: {qualified_name}: {_mcp_error_text(e)}")
                return {"error": _mcp_error_text(e), "exit_code": 1}
            return await self._transport_failure_result(
                qualified_name, server_id, tool_name, arguments, session, _mcp_error_text(e))
        detail = await self._dead_upstream_detail(server_id, session, result)
        if detail is not None:
            return await self._transport_failure_result(
                qualified_name, server_id, tool_name, arguments, session, detail)
        return result

    async def _call_tool_upstream(self, qualified_name: str, server_id: str, tool_name: str,
                                  arguments: Dict) -> Dict:
        """Upstream path when OUTIS_MCP_AUTO_RECONNECT=0."""
        session = self._sessions.get(server_id)
        if not session:
            return {"error": f"MCP server not connected: {server_id}", "exit_code": 1}

        from src.tools.runtime.remote_resources import active_backend_operation
        bound_backend = active_backend_operation()
        if bound_backend is not None and self.resource_identity(qualified_name) != bound_backend.resource:
            return {"error": "MCP resource binding changed", "exit_code": 1,
                    "failure_kind": "resource_identity_denied"}

        try:
            result = await self._do_call(session, tool_name, arguments)
        except Exception as e:
            if bound_backend is None and self.is_builtin(server_id):
                logger.warning(f"MCP call failed for {qualified_name}, attempting reconnect: {e}")
                reconnected = await self._reconnect_builtin(server_id)
                if reconnected:
                    session = self._sessions.get(server_id)
                    if session:
                        try:
                            result = await self._do_call(session, tool_name, arguments)
                        except Exception as e2:
                            logger.error(f"MCP tool call failed after reconnect: {qualified_name}: {e2}")
                            return {"error": str(e2), "exit_code": 1}
                    else:
                        return {"error": f"Reconnected but no session for {server_id}", "exit_code": 1}
                else:
                    logger.error(f"MCP reconnect failed for {server_id}")
                    return {"error": f"MCP server crashed and reconnect failed: {server_id}", "exit_code": 1}
            else:
                logger.error(f"MCP tool call failed: {qualified_name}: {e}")
                return {"error": str(e), "exit_code": 1}

        return result


    def _server_display_name(self, server_id: str) -> str:
        return str(self._connections.get(server_id, {}).get("name")
                   or self._connect_configs.get(server_id, {}).get("name") or server_id)

    def _tool_is_readonly(self, server_id: str, tool_name: str) -> bool:
        """Repeat safe only on explicit readOnlyHint=true."""
        for tool in self._tools.get(server_id, []):
            if tool.get("name") == tool_name:
                ann = tool.get("annotations")
                hint = ann.get("readOnlyHint") if isinstance(ann, dict) else getattr(ann, "readOnlyHint", None)
                return hint is True
        return False

    def _is_mcp_remote(self, server_id: str) -> bool:
        cfg = self._connect_configs.get(server_id) or {}
        command_line = " ".join([str(cfg.get("command") or ""), *map(str, cfg.get("args") or [])])
        return "mcp-remote" in command_line.lower()

    def _session_busy(self, session: Any) -> bool:
        return session is not None and self._inflight.get(id(session), 0) > 0

    async def _probe(self, session: Any, server_id: str = "") -> str:
        """"alive", "busy" or "dead". In-flight / ping timeout = busy; failed ping = dead."""
        if session is None:
            return "dead"
        if self._session_busy(session):
            return "busy"
        try:
            await asyncio.wait_for(session.list_tools(), timeout=MCP_HEALTH_PING_TIMEOUT_S)
            return "alive"
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError:
            logger.warning("MCP health check of %s timed out; treating the server as busy", server_id or "server")
            return "busy"
        except Exception as e:
            logger.warning("MCP health check of %s failed: %s", server_id or "server", _mcp_error_text(e))
            return "dead"

    async def _session_answers(self, session: Any, server_id: str = "") -> bool:
        """False only when ping proves session dead (busy = answering)."""
        return await self._probe(session, server_id) != "dead"

    def _is_http_transport(self, server_id: str) -> bool:
        cfg = self._connect_configs.get(server_id) or {}
        transport = cfg.get("transport") or self._connections.get(server_id, {}).get("transport")
        return transport in {"http", "sse"}

    async def _transport_dead(self, server_id: str, session: Any, error: BaseException) -> bool:
        kind = _mcp_transport_failure_kind(error)
        if kind == "dead":
            return True
        if kind is None and self._is_http_transport(server_id):
            try:
                from mcp.shared.exceptions import McpError
                if isinstance(error, McpError):
                    kind = "suspect"
            except ImportError:
                pass
        if kind == "suspect":
            return not await self._session_answers(session, server_id)
        return False

    async def _dead_upstream_detail(self, server_id: str, session: Any, result: Any) -> Optional[str]:
        """mcp-remote reports lost upstream as tool result; believe only if ping fails too."""
        if not self._is_mcp_remote(server_id):
            return None
        detail = _mcp_transport_result_detail(result)
        if detail is None or await self._session_answers(session, server_id):
            return None
        return detail

    def incarnation_superseded_by(self, server_id: str, old: str, new: str) -> bool:
        """True when auto reconnects led ``old`` -> ``new`` incarnation."""
        if not mcp_auto_reconnect_enabled():
            return False
        chain = self._superseded_incarnations.get(server_id, {})
        current, seen = old, set()
        while current in chain and current not in seen:
            seen.add(current)
            current = chain[current]
            if current == new:
                return True
        return False

    async def _connect_owned(self, cfg: Dict[str, Any]) -> bool:
        """Connect from ``cfg`` in dedicated owner task (AnyIO stack affinity)."""
        server_id = cfg["server_id"]
        loop = asyncio.get_running_loop()
        ready = loop.create_future()
        hold = cfg.get("transport") in {"stdio", "sse"}
        connect_args = {k: cfg.get(k) for k in ("server_id", "name", "transport", "command", "args", "env", "url",
                                                "headers")}

        epoch = self._server_epochs.get(server_id, 0)

        async def _owner():
            try:
                ok = await self._connect_server_unlocked(**connect_args)
                if ok and (self._server_epochs.get(server_id, 0) != epoch
                           or server_id not in self._connect_configs):
                    # Changed meanwhile: never register; close own stack.
                    logger.info("MCP server %s changed during automatic reconnect; closing it", server_id)
                    await self._disconnect_unlocked(server_id)
                    ok = False
            except asyncio.CancelledError:
                if not ready.done():
                    ready.set_result(False)
                raise
            except Exception as e:
                logger.error("MCP reconnect of %s failed: %s", server_id, _mcp_error_text(e))
                ok = False
            if not ready.done():
                ready.set_result(bool(ok))
            if ok and hold:
                await self.hold_owned_connection(server_id)

        task = asyncio.create_task(_owner())
        self._reconnect_owner_tasks.add(task)
        self._reconnecting[server_id] = task

        def _done(t):
            if not ready.done():
                ready.set_result(False)
            self._reconnect_owner_tasks.discard(t)
            if self._reconnecting.get(server_id) is t:
                self._reconnecting.pop(server_id, None)
            if not t.cancelled() and t.exception() is not None:  # retrieve: avoid "never retrieved"
                logger.warning("MCP connection owner for %s ended: %s", server_id, _mcp_error_text(t.exception()))

        task.add_done_callback(_done)
        try:
            return await asyncio.wait_for(asyncio.shield(ready), timeout=MCP_RECONNECT_CONNECT_TIMEOUT_S)
        except asyncio.TimeoutError:
            await self._abort_owner(server_id, task, "automatic reconnect failed")
            return False
        except asyncio.CancelledError:
            await self._abort_owner(server_id, task)
            raise
        finally:
            if self._reconnecting.get(server_id) is task:
                self._reconnecting.pop(server_id, None)

    async def _abort_owner(self, server_id: str, task: "asyncio.Task",
                           reason: str = "automatic reconnect interrupted") -> None:
        """Cancel auto-reconnect owner, bounded wait, drop its connection. Caller holds lock."""
        task.cancel()
        try:
            await asyncio.wait({task}, timeout=MCP_OWNER_CANCEL_WAIT_S)
        except asyncio.CancelledError:
            pass
        if server_id in self._sessions or server_id in self._connect_tasks:
            try:
                await self._disconnect_unlocked(server_id)
            except Exception as e:
                logger.warning("MCP cleanup of %s after a cancelled reconnect failed: %s",
                               server_id, _mcp_error_text(e))
        if server_id in self._connect_configs:
            cfg = self._connect_configs[server_id]
            self._connections[server_id] = {"status": "error", "name": cfg.get("name") or server_id,
                                            "error": reason}

    async def _reconnect_from_config(self, server_id: str) -> bool:
        """Caller holds the server lock."""
        cfg = dict(self._connect_configs.get(server_id) or {})
        if not cfg:
            return False
        epoch = self._server_epochs.get(server_id, 0)
        old_record = self._resource_connections.get(server_id) or self._last_good_records.get(server_id)
        await self._disconnect_unlocked(server_id)
        self._connections[server_id] = {"status": "connecting", "name": cfg.get("name") or server_id,
                                        "transport": cfg.get("transport")}
        try:
            ok = await self._connect_owned(cfg)
        except Exception as e:
            logger.error("MCP reconnect of %s failed: %s", server_id, _mcp_error_text(e))
            ok = False
        if self._server_epochs.get(server_id, 0) != epoch or server_id not in self._connect_configs:
            # Changed meanwhile: never resurrect; tear down attempt.
            logger.info("MCP server %s changed during automatic reconnect; discarding it", server_id)
            await self._disconnect_unlocked(server_id)
            return False
        if not ok and self._connections.get(server_id, {}).get("status") == "connecting":
            self._connections[server_id] = {"status": "error", "name": cfg.get("name") or server_id,
                                            "error": "automatic reconnect failed"}
        new_record = self._resource_connections.get(server_id)
        if ok and old_record and new_record and self._sessions.get(server_id) is new_record[2]:
            if (old_record[0], old_record[3], old_record[4:5]) == (new_record[0], new_record[3], new_record[4:5]):
                chain = self._superseded_incarnations.setdefault(server_id, {})
                chain[old_record[1]] = new_record[1]
                while len(chain) > MCP_SUCCESSION_CAP:
                    chain.pop(next(iter(chain)))
        logger.info("MCP server %s automatic reconnect %s", server_id, "succeeded" if ok else "failed")
        return ok

    async def _recover_server(self, server_id: str, failed_session: Any) -> str:
        """Reconnect dead server once, under per-server lock.
        Returns "reused" | "reconnected" | "failed" | "backoff" | "pending" | "disabled" | "unavailable".
        """
        if not mcp_auto_reconnect_enabled():
            return "disabled"
        if server_id not in self._connect_configs:
            return "unavailable"
        pending = self._connect_tasks.get(server_id)
        if pending is not None and not pending.done():
            # HTTP/OAuth connect running; don't cancel.
            return "pending"
        lock = self._server_lock(server_id)
        if server_id in self._manual_connecting:
            try:
                await asyncio.wait_for(lock.acquire(), timeout=MCP_MANUAL_CONNECT_WAIT_S)
            except asyncio.TimeoutError:
                return "pending"
        else:
            await lock.acquire()
        try:
            if server_id not in self._connect_configs:
                return "unavailable"
            current = self._sessions.get(server_id)
            if current is not None and current is not failed_session:
                return "reused"
            now = time.monotonic()
            last = self._last_reconnect_at.get(server_id)
            if last is not None and now - last < MCP_RECONNECT_BACKOFF_S:
                return "backoff"
            self._last_reconnect_at[server_id] = now
            return "reconnected" if await self._reconnect_from_config(server_id) else "failed"
        finally:
            lock.release()

    @staticmethod
    def _recovery_phrase(outcome: str) -> str:
        return {
            "reused": "reconnect succeeded",
            "reconnected": "reconnect succeeded",
            "failed": "reconnect failed",
            "backoff": f"reconnect failed (last attempt under {MCP_RECONNECT_BACKOFF_S:g}s ago; try again later)",
            "pending": "reconnect pending (the server is still connecting or awaiting authorization)",
            "disabled": "reconnect failed (automatic reconnect is off: OUTIS_MCP_AUTO_RECONNECT=0)",
            "unavailable": "reconnect failed (no stored connection config)",
        }.get(outcome, "reconnect failed")

    async def _transport_failure_result(self, qualified_name: str, server_id: str, tool_name: str,
                                        arguments: Dict, failed_session: Any, detail: str) -> Dict:
        name = self._server_display_name(server_id)
        logger.warning("MCP transport failure on %s: %s", qualified_name, detail)
        outcome = await self._recover_server(server_id, failed_session)
        message = f"MCP server '{name}' connection lost ({detail}); {self._recovery_phrase(outcome)}"
        failure = {"exit_code": 1, "failure_kind": "mcp_transport"}
        session = self._sessions.get(server_id)
        if outcome not in {"reused", "reconnected"} or session is None:
            return {**failure, "error": message + ". Do not retry this tool until the server is reconnected."}
        from src.tools.runtime.remote_resources import active_backend_operation, mcp_resource_supersedes
        bound_backend = active_backend_operation()
        if bound_backend is not None and not mcp_resource_supersedes(
                bound_backend.resource, self.resource_identity(qualified_name), manager=self):
            return {"error": message + "; the reconnected server no longer matches this run's "
                    "bound backend, so the call was not retried", "exit_code": 1,
                    "failure_kind": "resource_identity_denied"}
        if not self._tool_is_readonly(server_id, tool_name):
            return {**failure, "error": message + ". The call was not retried because it may change "
                    "data; check whether it took effect before calling it again."}
        limit = mcp_call_timeout(server_id)
        try:
            result = await asyncio.wait_for(self._do_call(session, tool_name, arguments), timeout=limit)
        except asyncio.TimeoutError:
            return {**failure, "failure_kind": "mcp_timeout",
                    "error": f"{message}; the read-only retry did not answer within {limit:g}s (tool {tool_name})"}
        except Exception as e:
            return {**failure, "error": f"{message}; the read-only retry failed ({_mcp_error_text(e)})"}
        retry_detail = await self._dead_upstream_detail(server_id, session, result)
        if retry_detail is not None:
            return {**failure, "error": f"{message}; the read-only retry failed ({retry_detail})"}
        return result

    async def _timeout_result(self, server_id: str, tool_name: str, limit: float) -> Dict:
        name = self._server_display_name(server_id)
        logger.warning("MCP call %s on %s timed out after %ss", tool_name, server_id, limit)
        message = (f"MCP server '{name}' did not answer within {limit:g}s (tool {tool_name}). "
                   "The call was abandoned, not retried; it may still have taken effect")
        if not self._tool_is_readonly(server_id, tool_name):
            # Slow write may still run; don't reconnect.
            return {"error": message + ".", "exit_code": 1, "failure_kind": "mcp_timeout"}
        alive, outcome = await self._ping_and_recover(server_id)
        if alive and outcome is None:
            message += "; the server still answers a health check"
        elif outcome == "busy":
            message += "; the server is still busy (left connected)"
        elif outcome is not None:
            message += f"; the server failed a health check, {self._recovery_phrase(outcome)}"
        return {"error": message + ".", "exit_code": 1, "failure_kind": "mcp_timeout"}

    async def _ping_and_recover(self, server_id: str) -> Tuple[bool, Optional[str]]:
        """(alive, recovery outcome or None). Busy = (True, "busy")."""
        session = self._sessions.get(server_id)
        if session is not None:
            state = await self._probe(session, server_id)
            if state == "alive":
                return True, None
            if state == "busy":
                return True, "busy"
        outcome = await self._recover_server(server_id, session)
        return outcome in {"reused", "reconnected"} and self._sessions.get(server_id) is not None, outcome

    async def ensure_server_alive(self, server_id: str) -> bool:
        """Cheap liveness check for scheduler; reconnects dead server. True if alive or busy."""
        alive, _ = await self._ping_and_recover(server_id)
        return alive

    async def _do_call(self, session, tool_name: str, arguments: Dict) -> Dict:
        """Run one MCP tool call; result dict."""
        key = id(session)
        self._inflight[key] = self._inflight.get(key, 0) + 1
        try:
            from src.mcp_host.server_meta import accepts_meta, call_meta
            meta = call_meta()
            if meta and accepts_meta(session.call_tool):
                result = await session.call_tool(tool_name, arguments, meta=meta)
            else:
                result = await session.call_tool(tool_name, arguments)
        finally:
            left = self._inflight.get(key, 1) - 1
            if left > 0:
                self._inflight[key] = left
            else:
                self._inflight.pop(key, None)
        from src.mcp_host.result_media import collect
        output_parts, images, media = await asyncio.to_thread(collect, result.content)

        from src.mcp_host.server_meta import result_text
        structured = getattr(result, "structuredContent", None)
        output = result_text(structured, output_parts)
        if output is None:
            output = "\n".join(output_parts)
        is_error = getattr(result, 'isError', False)

        result_dict = {
            "stdout": output if not is_error else "",
            "stderr": output if is_error else "",
            "exit_code": 1 if is_error else 0,
        }
        if is_error and output:
            result_dict["untrusted_content"] = True
        if images:
            result_dict["images"] = images
        if media:
            result_dict["media"] = media
        if isinstance(structured, dict):
            result_dict["structured_content"] = structured
        if isinstance(structured, dict) and not is_error:
            from src.constants import TOOL_OUTCOME_KEY, TOOL_OUTCOME_REASON_KEY, TOOL_OUTCOMES
            if structured.get(TOOL_OUTCOME_KEY) in TOOL_OUTCOMES:
                result_dict[TOOL_OUTCOME_KEY] = structured[TOOL_OUTCOME_KEY]
                result_dict[TOOL_OUTCOME_REASON_KEY] = str(structured.get(TOOL_OUTCOME_REASON_KEY) or "")[:300]
        return result_dict

    async def _reconnect_builtin(self, server_id: str) -> bool:
        """Tear down and reconnect crashed built-in server."""
        import sys
        from src.mcp_host.builtin import _BUILTIN_SERVERS, builtin_python_env

        if server_id not in _BUILTIN_SERVERS:
            return False

        script_rel, name = _BUILTIN_SERVERS[server_id]
        base_dir = get_app_root()
        script_path = os.path.join(base_dir, script_rel)

        await self.disconnect_server(server_id)

        try:
            ok = await self.connect_server(
                server_id=server_id,
                name=name,
                transport="stdio",
                command=sys.executable,
                args=[script_path],
                env=builtin_python_env(base_dir),
            )
            if ok:
                logger.info(f"Reconnected builtin MCP server: {name}")
            return ok
        except Exception as e:
            logger.error(f"Failed to reconnect builtin MCP server {name}: {e}")
            return False

    def get_all_openai_schemas(self, disabled_map: Optional[Dict[str, set]] = None) -> List[Dict]:
        """All MCP tools in OpenAI function format; ``disabled_map`` filters."""
        schemas = []
        for server_id, tools in self._tools.items():
            if self.is_builtin(server_id) and server_id != "email":
                continue
            schemas += self._schemas_of(server_id, tools, (disabled_map or {}).get(server_id, set()))
        return schemas

    def _schemas_of(self, server_id: str, tools: List[Dict], disabled: Iterable[str] = ()) -> List[Dict]:
        conn = self._connections.get(server_id) or {}
        labels = self.__dict__.setdefault("_labels", {})
        if conn.get("status") == "connected" or server_id not in labels:
            name, identity = conn.get("name", server_id), conn.get("identity", "")
            labels[server_id] = f"{name} ({identity})" if identity else name
        return [{
            "type": "function",
            "function": {
                "name": f"mcp__{server_id}__{tool['name']}",
                "description": f"[MCP:{labels[server_id]}] {tool['description']}",
                "parameters": tool.get("input_schema", {"type": "object", "properties": {}}),
            },
        } for tool in tools if tool["name"] not in disabled]

    def get_all_tools(self, disabled_map: Optional[Dict[str, set]] = None) -> List[Dict]:
        """Flat list of discovered tools with server info."""
        result = []
        for server_id, tools in self._tools.items():
            conn = self._connections.get(server_id, {})
            disabled = (disabled_map or {}).get(server_id, set())
            for tool in tools:
                result.append({
                    "server_id": server_id,
                    "server_name": conn.get("name", server_id),
                    "name": tool["name"],
                    "qualified_name": f"mcp__{server_id}__{tool['name']}",
                    "description": tool.get("description", ""),
                    "input_schema": tool.get("input_schema") or {},
                    "is_disabled": tool["name"] in disabled,
                    "safety": _mcp_safety(tool),
                })
        return result

    def plan_mode_blocked_mcp(self) -> Tuple[Dict[str, Set[str]], Set[str]]:
        """Plan mode: block MCP tools a trusted server does not mark read-only.
        Returns (disabled_map {server_id: {tool}}, qualified_names {"mcp__<server>__<tool>"}).
        """
        from src.mcp_host import policy
        disabled_map: Dict[str, Set[str]] = {}
        qualified: Set[str] = set()
        for server_id, tools in self._tools.items():
            for tool in tools:
                if not policy.reads(server_id, tool["name"], self):
                    disabled_map.setdefault(server_id, set()).add(tool["name"])
                    qualified.add(f"mcp__{server_id}__{tool['name']}")
        return disabled_map, qualified

    def is_builtin(self, server_id: str) -> bool:
        return _is_builtin_server_id(server_id)


    def server_instructions(self, server_id: str) -> Optional[str]:
        """Raw initialize instructions; callers gate on trust (server_meta.instructions_block)."""
        return (getattr(self, "_instructions", None) or {}).get(server_id)

    def server_description(self, server_id: str) -> str:
        """Raw; callers gate on trust."""
        return (getattr(self, "_descriptions", None) or {}).get(server_id) or ""

    def last_schemas(self, names: Set[str]) -> List[Dict]:
        """Definitions of tools whose server is away, as last connected."""
        away = {sid: rows for sid, rows in self._last_tools.items() if sid not in self._tools}
        return [s for sid, rows in away.items() for s in self._schemas_of(sid, rows)
                if s["function"]["name"] in names]

    def server_modules(self, server_id: str, disabled: Optional[Set[str]] = None) -> Dict[str, List[str]]:
        """{module: [tool names]} from tool _meta.module; {} for servers without modules."""
        from src.mcp_host.server_meta import group_modules
        rows = [r for r in self._tools.get(server_id, []) or []
                if isinstance(r, dict) and r.get("name") not in (disabled or ())]
        return group_modules(rows)

    def tool_module(self, qualified_name: str) -> str:
        """Module of ``mcp__<server>__<tool>`` ("" = none)."""
        from src.mcp_host.server_meta import tool_module
        parts = str(qualified_name or "").split("__", 2)
        if len(parts) != 3 or parts[0] != "mcp":
            return ""
        for row in self._tools.get(parts[1], []) or []:
            if isinstance(row, dict) and row.get("name") == parts[2]:
                return tool_module(row)
        return ""

    def get_server_status(self, server_id: str) -> Dict:
        return self._connections.get(server_id, {"status": "disconnected"})

    def get_all_statuses(self) -> Dict[str, Dict]:
        return dict(self._connections)

    _cached_prompt_desc = None
    _cached_prompt_desc_key = None

    def get_tool_descriptions_for_prompt(
        self,
        disabled_map: Optional[Dict[str, set]] = None,
        allowed_names: Optional[set[str]] = None,
    ) -> str:
        """Untrusted MCP prose catalog; must match per-turn schema selection."""
        cache_key = (
            frozenset((k, frozenset(v)) for k, v in (disabled_map or {}).items()),
            len(self._tools),
            self._generation,
            frozenset(allowed_names) if allowed_names is not None else None,
        )
        if self._cached_prompt_desc is not None and self._cached_prompt_desc_key == cache_key:
            return self._cached_prompt_desc
        tools = self.get_all_tools(disabled_map)
        if not tools:
            return ""

        lines = ["\n\nYou also have access to external MCP tool servers. These tools are called via native function calling:"]
        by_server = {}
        for t in tools:
            if self.is_builtin(t["server_id"]) and t["server_id"] != "email":
                continue
            if t.get("is_disabled"):
                continue
            sn = t["server_name"]
            if sn not in by_server:
                by_server[sn] = []
            by_server[sn].append(t)

        if not by_server:
            return ""

        for server_name, server_tools in by_server.items():
            sid = server_tools[0]["server_id"] if server_tools else ""
            identity = self._connections.get(sid, {}).get("identity", "")
            label = f"{server_name} ({identity})" if identity else server_name
            lines.append(f"\n**{label}:**")
            for t in server_tools:
                qualified = f"mcp__{t['server_id']}__{t['name']}"
                if allowed_names is not None and not (
                    t["name"] in allowed_names or qualified in allowed_names
                ):
                    continue
                desc = t['description'][:120] + '...' if len(t['description']) > 120 else t['description']
                args_hint = _format_mcp_params(t.get("input_schema"))
                lines.append(f"  - {t['qualified_name']}: {desc}{args_hint}")

        result = "\n".join(lines)
        self._cached_prompt_desc = result
        self._cached_prompt_desc_key = cache_key
        return result
