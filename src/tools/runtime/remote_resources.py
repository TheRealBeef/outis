"""Backend resolution and pinning. Discovery never grants."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4
import hashlib
import hmac
import secrets
import json

from src.tools.runtime.resources import ExternalResource, NativeBackendResource, ResourceIdentityError


def endpoint_identity(url):
    """Credential-free origin; paths may hold access tokens."""
    if not isinstance(url, str) or any(c in url for c in ("\0", "\n", "\r")):
        raise ValueError("Malformed resource endpoint")
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Resource endpoint requires an HTTP origin")
    host = parsed.hostname.lower()
    if ":" in host:
        host = "[" + host + "]"
    port = parsed.port
    if port and port != (443 if parsed.scheme == "https" else 80):
        host += f":{port}"
    return urlunsplit((parsed.scheme, host, "", "", ""))


_CLIENT_ENDPOINTS = {}
_CONFIG_KEY = secrets.token_bytes(32)


def configuration_incarnation(value):
    """Opaque in-process config identity, incl. secret URL changes."""
    return hmac.new(_CONFIG_KEY, str(value).encode(), hashlib.sha256).hexdigest()


_FINGERPRINT_KEYS = {}


def _fingerprint_key():
    import logging
    import os
    from src import constants
    path = constants.RESOURCE_FINGERPRINT_KEY_FILE
    key = _FINGERPRINT_KEYS.get(path)
    if key is not None:
        return key
    try:
        try:
            with open(path, "r", encoding="ascii") as handle:
                key = bytes.fromhex(handle.read().strip())
        except FileNotFoundError:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            fresh = secrets.token_bytes(32)
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
            except FileExistsError:
                with open(path, "r", encoding="ascii") as handle:
                    key = bytes.fromhex(handle.read().strip())
            else:
                with os.fdopen(fd, "w", encoding="ascii") as handle:
                    handle.write(fresh.hex())
                key = fresh
        if len(key) < 32:
            raise ValueError("fingerprint key too short")
    except (OSError, ValueError) as exc:
        logging.getLogger(__name__).warning(
            "Resource fingerprint key unavailable (%s); stored task backends will not be re-attached", exc)
        return _CONFIG_KEY
    _FINGERPRINT_KEYS[path] = key
    return key


def config_fingerprint(value):
    """restart-stable HMAC-SHA256 of backend config."""
    canonical = json.dumps(value, sort_keys=True, default=str, separators=(",", ":"))
    return hmac.new(_fingerprint_key(), canonical.encode(), hashlib.sha256).hexdigest()


def mcp_config_fingerprint(transport, url, command, args, env, headers=None):
    """MCP config fingerprint. Header names only, so token rotation keeps it."""
    data = {"kind": "mcp", "transport": transport, "url": url, "command": command,
            "args": list(args or []), "env": sorted((env or {}).items())}
    if headers:
        data["header_names"] = sorted({str(k).strip().lower() for k in headers})
    return config_fingerprint(data)


def _client_resource(tool, context, *, admission):
    from src.tools.execution import _client_bridge, _tui_host_bridge_patch_url, _ROUTED_BRIDGE_TOOLS
    bridge = _client_bridge(context)
    target = _tui_host_bridge_patch_url(context) if tool == "apply_patch" else None
    if target is not None:
        url = target[0]
    elif bridge is not None and (tool in _ROUTED_BRIDGE_TOOLS or tool == "host_shell"):
        url = bridge["url"]
    else:
        return None
    endpoint = endpoint_identity(url)
    key = configuration_incarnation((url, bridge.get("token") if bridge else None))
    if admission:
        _CLIENT_ENDPOINTS.setdefault(key, uuid4().hex)
    incarnation = _CLIENT_ENDPOINTS.get(key)
    if incarnation is None:
        raise ResourceIdentityError("External bridge endpoint is not sealed")
    return ExternalResource("client_bridge", endpoint, "tui", tool, incarnation)


def http_bridge_resource(tool, context, *, admission=False):
    config = context.get("external_execution_bridge") if isinstance(context, dict) else None
    if not isinstance(config, dict) or tool not in (config.get("supported_tools") or ()):
        return None
    url, token = config.get("url"), config.get("token")
    if not isinstance(token, str) or not token:
        raise ResourceIdentityError("External HTTP bridge has no server configuration")
    epoch = configuration_incarnation((url, token, tuple(sorted(config["supported_tools"]))))
    if admission:
        _CLIENT_ENDPOINTS.setdefault(epoch, epoch)
    if epoch not in _CLIENT_ENDPOINTS:
        raise ResourceIdentityError("External HTTP bridge configuration is not sealed")
    return ExternalResource("execution_bridge", endpoint_identity(url), "request_local_http", tool, epoch)


def integration_resource(config):
    if not isinstance(config, dict) or not config.get("enabled", True) or not isinstance(config.get("id"), str) or not config["id"]:
        raise ResourceIdentityError("Integration identity is unresolved")
    endpoint = endpoint_identity(config.get("base_url"))
    canonical = json.dumps(config, sort_keys=True, allow_nan=False)
    epoch = configuration_incarnation(canonical)
    return ExternalResource("integration", endpoint, config["id"], "api_call", epoch,
                            fingerprint=config_fingerprint({"kind": "integration", "config": canonical}))


def api_arguments(content):
    if content.lstrip().startswith("{"):
        args = json.loads(content)
    else:
        lines = content.strip().split("\n", 2)
        args = {"integration": lines[0].strip()}
        if len(lines) > 1:
            method, _, path = lines[1].strip().partition(" ")
            args.update(method=method, path=path or "/")
        if len(lines) > 2:
            args["body"] = json.loads(lines[2])
    selector = args.get("integration")
    if not isinstance(selector, str) or not selector.strip():
        raise ResourceIdentityError("Integration selector is unresolved")
    return args


def resolve_backend(tool, *, context=None, admission=False, content="", owner=None):
    from src.tools.execution import get_active_execution_bridge, get_mcp_manager, _MCP_TOOL_MAP
    from src.trust.security import BUILTIN_EMAIL_TOOLS
    bridge = get_active_execution_bridge()
    if bridge is not None and tool in bridge.supported_tools:
        return bridge.resource_identity(tool)
    configured_bridge = http_bridge_resource(tool, context, admission=admission)
    if configured_bridge is not None:
        return configured_bridge
    client = _client_resource(tool, context, admission=admission)
    if client is not None:
        return client
    if tool == "api_call":
        from src.integrations.store import api_integrations
        selector = api_arguments(content)["integration"]
        available = api_integrations(owner)
        rows = [row for row in available if row.get("id") == selector
                or str(row.get("name", "")).casefold() == selector.casefold()]
        if len(rows) > 1:
            raise ResourceIdentityError(f"Integration name '{selector}' matches {len(rows)} integrations; use its id")
        if not rows:
            names = ", ".join(sorted({str(r.get("name") or r.get("id")) for r in available})) or "none"
            raise ResourceIdentityError(
                f"No integration named '{selector}' (configured: {names}). api_call only reaches "
                "Settings > Integrations (TickTick once connected there); Outis's own API is the app_api tool, "
                "calendar and email have their own tools.")
        return integration_resource(rows[0])
    qualified = tool
    required = tool.startswith("mcp__") or tool in BUILTIN_EMAIL_TOOLS
    if tool in BUILTIN_EMAIL_TOOLS:
        qualified = "mcp__email__" + tool
    elif tool in _MCP_TOOL_MAP and tool not in {"read_file", "write_file"}:
        server, name = _MCP_TOOL_MAP[tool]
        qualified = f"mcp__{server}__{name}"
    if qualified.startswith("mcp__"):
        manager = get_mcp_manager()
        identity = manager.resource_identity(qualified) if manager is not None else None
        if isinstance(identity, ExternalResource):
            if identity.owner and owner != identity.owner:
                raise ResourceIdentityError("MCP backend belongs to another owner")
            return identity
        if required:
            raise ResourceIdentityError("MCP backend/tool identity is unresolved")
    if tool == "host_shell":
        raise ResourceIdentityError("Host-shell backend identity is unresolved")
    return NativeBackendResource(tool)


def _env_and_setting_names(env_name: str, setting_key: str) -> list:
    """comma-separated env var union Settings list."""
    import os
    names = [n for n in os.environ.get(env_name, "").split(",")]
    from src.settings.read import setting
    extra = setting(setting_key) or []
    if isinstance(extra, list):
        names += [str(n) for n in extra]
    out = []
    for n in names:
        n = n.strip().casefold()
        if n and n not in out:
            out.append(n)
    return out


def trusted_integration_names() -> tuple:
    """operator-trusted api_call integrations (env + Settings)."""
    return tuple(_env_and_setting_names("OUTIS_TRUSTED_INTEGRATIONS", "trusted_integrations"))


def trusted_integration_resources(owner=None) -> list:
    names = trusted_integration_names()
    if not names:
        return []
    from src.integrations.store import api_integrations
    out = []
    for row in api_integrations(owner):
        if (str(row.get("id", "")).casefold() in names
                or str(row.get("name", "")).casefold() in names):
            try:
                out.append(integration_resource(row))
            except (ValueError, TypeError):
                continue
    return out


def trusted_mcp_tool_names() -> tuple:
    """Tools of trusted MCP servers. Calls still gated."""
    servers = set(_env_and_setting_names("OUTIS_TRUSTED_MCP_SERVERS", "trusted_mcp_servers"))
    if not servers:
        return ()
    try:
        from src.tools.execution import get_mcp_manager
        manager = get_mcp_manager()
        tools = manager.get_all_tools() if manager is not None else []
    except Exception:
        return ()
    from src.mcp_host.policy import can_be_trusted
    return tuple(sorted(
        t["qualified_name"] for t in tools
        if (str(t.get("server_name") or "").casefold() in servers
            or str(t.get("server_id") or "").casefold() in servers)
        and str(t.get("qualified_name") or "").startswith("mcp__")
        and can_be_trusted(t.get("server_id"))
    ))


def seal_backends(tools, *, context=None, owner=None):
    result = []
    for tool in tools:
        try:
            if tool == "api_call":
                result.extend(trusted_integration_resources(owner))
                continue
            result.append(resolve_backend(tool, context=context, admission=True, owner=owner))
        except (ValueError, TypeError, AttributeError):
            continue
    return tuple(dict.fromkeys(result))


def refresh_automation_backends(backends, tools, *, owner=""):
    """re-attach stored automation backends to live incarnations.

    Only incarnation changes; identity and fingerprint must match.
    """
    backends = tuple(backends or ())
    integrations = None
    manager = None
    try:
        from src.mcp_host.manager import mcp_auto_reconnect_enabled
        mcp_refresh = mcp_auto_reconnect_enabled()
    except Exception:
        mcp_refresh = True
    try:
        from src.tools.execution import get_mcp_manager
        manager = get_mcp_manager() if mcp_refresh else None
    except Exception:
        pass
    result = []
    for resource in backends:
        current = None
        if isinstance(resource, ExternalResource):
            try:
                if resource.namespace == "mcp" and manager is not None:
                    current = manager.resource_identity(resource.tool_id)
                elif resource.namespace == "integration":
                    if integrations is None:
                        from src.integrations.store import api_integrations
                        integrations = api_integrations(owner)
                    rows = [row for row in integrations if row.get("id") == resource.server_id]
                    current = integration_resource(rows[0]) if len(rows) == 1 else None
            except (ValueError, TypeError, AttributeError):
                current = None
        if (isinstance(current, ExternalResource)
                and (current.namespace, current.endpoint_id, current.server_id, current.tool_id, current.owner)
                == (resource.namespace, resource.endpoint_id, resource.server_id, resource.tool_id, resource.owner)
                and (not resource.fingerprint or resource.fingerprint == current.fingerprint)):
            if not resource.fingerprint:
                import logging
                logging.getLogger(__name__).warning(
                    "Automation backend %s/%s has no config fingerprint (sealed by an older version); "
                    "re-attached on identity alone. Re-save the task to reseal it.",
                    resource.namespace, resource.tool_id)
            result.append(current)
        else:
            result.append(resource)
    tools = set(tools or ())
    trusted_mcp = set(trusted_mcp_tool_names()) if mcp_refresh else set()
    for tool in sorted(tools):
        try:
            if tool == "api_call":
                result.extend(trusted_integration_resources(owner))
                continue
            if not trusted_mcp:
                continue
            current = resolve_backend(tool, admission=True, owner=owner)
        except (ValueError, TypeError, AttributeError):
            continue
        if (isinstance(current, ExternalResource) and current.namespace == "mcp"
                and current.tool_id in trusted_mcp and (not current.owner or current.owner == owner)):
            result.append(current)
    return tuple(dict.fromkeys(result))


def unfingerprinted_backends(backends) -> list:
    """Labels of backends lacking fingerprint, for task warning."""
    out = []
    for resource in backends or ():
        if (isinstance(resource, ExternalResource) and resource.namespace in {"mcp", "integration"}
                and not resource.fingerprint):
            label = f"{resource.namespace}:{resource.server_id}"
            if label not in out:
                out.append(label)
    return out


def mcp_resource_supersedes(sealed, current, *, manager=None):
    """``current`` is ``sealed`` or its MCP reconnect successor."""
    if sealed == current:
        return True
    if not (isinstance(sealed, ExternalResource) and isinstance(current, ExternalResource)):
        return False
    if sealed.namespace != "mcp" or (
            (sealed.namespace, sealed.endpoint_id, sealed.server_id, sealed.tool_id, sealed.owner)
            != (current.namespace, current.endpoint_id, current.server_id, current.tool_id, current.owner)):
        return False
    if sealed.fingerprint and sealed.fingerprint != current.fingerprint:
        return False
    if manager is None:
        try:
            from src.tools.execution import get_mcp_manager
            manager = get_mcp_manager()
        except Exception:
            return False
    check = getattr(manager, "incarnation_superseded_by", None)
    if not callable(check):
        return False
    try:
        return bool(check(sealed.server_id, sealed.incarnation, current.incarnation))
    except Exception:
        return False


@dataclass(frozen=True)
class BoundBackendOperation:
    resource: ExternalResource | NativeBackendResource
    request_id: str
    owner: str
    session_id: str
    transport_tool: str
    exact_input: str

    def __post_init__(self):
        if not isinstance(self.resource, (ExternalResource, NativeBackendResource)):
            raise ValueError("Malformed bound backend operation")
        if any(not isinstance(v, str) for v in (self.request_id, self.owner, self.session_id, self.transport_tool, self.exact_input)):
            raise ValueError("Malformed backend operation binding")

    def to_dict(self):
        return {"resource": self.resource.to_dict(), "request_id": self.request_id,
                "owner": self.owner, "session_id": self.session_id, "tool": self.transport_tool,
                "input_digest": configuration_incarnation(self.exact_input)}

    def validate(self, context=None):
        current = resolve_backend(self.transport_tool, context=context, content=self.exact_input, owner=self.owner)
        if current != self.resource and not mcp_resource_supersedes(self.resource, current):
            if isinstance(self.resource, NativeBackendResource) and isinstance(current, ExternalResource) and current.namespace == "mcp":
                return
            raise ResourceIdentityError("Backend resource identity changed")


def bind_backend_for_operation(authority, operation, *, context=None, approved=None, exact_admission=False):
    current = resolve_backend(operation.transport_tool, context=context, content=operation.input, owner=authority.owner)
    native = NativeBackendResource(operation.transport_tool)
    superseded = False
    if approved is not None:
        if (not isinstance(approved, BoundBackendOperation)
                or (approved.request_id and approved.request_id != authority.request_id)
                or (approved.owner, approved.session_id) != (authority.owner, authority.session_id)
                or (approved.transport_tool, approved.exact_input) != (operation.transport_tool, operation.input)):
            raise ResourceIdentityError("Approved backend binding changed")
        selected = approved.resource
    elif current in authority.backend_resources:
        selected = current
    elif isinstance(current, ExternalResource) and current.namespace == "mcp" and any(
            mcp_resource_supersedes(sealed, current) for sealed in authority.backend_resources):
        selected = current
        superseded = True
    elif native in authority.backend_resources:
        selected = native
    elif isinstance(current, NativeBackendResource) and not authority.inherited:
        selected = current
    else:
        raise ResourceIdentityError("External backend is outside sealed request scope")
    if isinstance(selected, ExternalResource) and selected not in authority.backend_resources and not superseded:
        if not (exact_admission and approved is not None and not authority.inherited):
            raise ResourceIdentityError("External backend exceeds parent/request scope")
    bound = BoundBackendOperation(selected, authority.request_id, authority.owner, authority.session_id,
                                  operation.transport_tool, operation.input)
    bound.validate(context)
    return bound


_ACTIVE = ContextVar("backend_resource_operation", default=None)


def active_backend_operation():
    return _ACTIVE.get()


@contextmanager
def bind_backend_operation(operation):
    if operation is not None and not isinstance(operation, BoundBackendOperation):
        raise TypeError("Backend operation must be server-owned")
    token = _ACTIVE.set(operation)
    try:
        yield operation
    finally:
        _ACTIVE.reset(token)
