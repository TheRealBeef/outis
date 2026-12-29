"""Agent tool dispatcher + result formatter (MCP or native)."""

import asyncio
import collections
import contextlib
import contextvars
import inspect
import json
import logging
import os
import pathlib
import re
import stat
import secrets
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Any, Awaitable, Callable, Dict, Iterator, Optional, Tuple


from src.trust.security import (
    BUILTIN_EMAIL_TOOLS, email_tool_policy_names, is_public_blocked_tool, owner_is_admin_or_single_user,
)
from src.trust.capabilities import ToolRunSecurityContext, blocked_tool_result
from src.tools.approvals import ExactToolApproval
from src.trust.policy import ToolPolicy
from src.tools.client_contract import TUI_ROUTED_BRIDGE_TOOL_NAMES
from src.constants import (
    SURFACE_TUI,
    DATA_DIR,
    AGENT_WORKSPACE_DIR,
    WORKSPACE_MOUNT,
)
from core.owner_identity import owner_known
from core.path_confinement import canonical_root, confine, is_inside
from src.tools.utils import _truncate, get_mcp_manager
from src.tools.types import ToolBlock
from src.tools.runtime.resource_binding import (
    NATIVE_FILESYSTEM_TOOLS, active_resource_operation, bind_resource_operation, resolve_filesystem_operation,
)
from src.tools.runtime.resources import (
    ExternalResource, NativeBackendResource, ResourceIdentityError, identity_fields,
)
from src.tools.runtime.remote_resources import (
    active_backend_operation, bind_backend_operation, bind_backend_for_operation,
)
from src.tools.runtime.owned_resources import (
    active_owned_operation, bind_owned_operation, admit_owned_operation, needs_owned_binding,
)
from core.jsonutil import loads_or
from src.settings.read import setting


class _MissingToolSecurityContext:
    pass


class _NoToolSecurityContext:
    """Sentinel: caller without run provenance."""


_MISSING_TOOL_SECURITY_CONTEXT = _MissingToolSecurityContext()
NO_TOOL_SECURITY_CONTEXT = _NoToolSecurityContext()

_AGENT_WORKDIR = AGENT_WORKSPACE_DIR


ExecutionBridgeHandler = Callable[
    [str, str, Optional[str], Optional[Dict[str, Any]]],
    Awaitable[Tuple[str, Dict[str, Any]]],
]


@dataclass(frozen=True)
class AgentExecutionBridge:
    """Request-scoped transport for externally owned tools. Execution only."""

    route_tool: ExecutionBridgeHandler
    supported_tools: frozenset[str]
    name: str = "external_environment"
    endpoint_id: str = ""
    incarnation: str = field(default_factory=lambda: secrets.token_hex(16), init=False)
    configuration_id: str = ""

    def __post_init__(self) -> None:
        if not callable(self.route_tool):
            raise TypeError("execution bridge route_tool must be callable")
        if not self.supported_tools:
            raise ValueError("execution bridge supported_tools cannot be empty")

    def resource_identity(self, tool):
        from src.tools.runtime.resources import ExternalResource
        from src.tools.runtime.remote_resources import endpoint_identity
        endpoint = endpoint_identity(self.endpoint_id) if self.endpoint_id else "bridge:" + self.name
        return ExternalResource("execution_bridge", endpoint, self.name, tool, self.configuration_id or self.incarnation)


_active_execution_bridge: contextvars.ContextVar[AgentExecutionBridge | None] = (
    contextvars.ContextVar("agent_execution_bridge", default=None)
)


@contextmanager
def bind_execution_bridge(bridge: AgentExecutionBridge) -> Iterator[AgentExecutionBridge]:
    """Bind external execution transport to current rollout task."""

    if not isinstance(bridge, AgentExecutionBridge):
        raise TypeError("bridge must be an AgentExecutionBridge")
    token = _active_execution_bridge.set(bridge)
    try:
        yield bridge
    finally:
        _active_execution_bridge.reset(token)


def get_active_execution_bridge() -> AgentExecutionBridge | None:
    return _active_execution_bridge.get()


def _tui_bridge_headers(token: str) -> dict[str, str]:
    from src.tools.impl.subprocess_tools import tui_bridge_headers

    return tui_bridge_headers(token)


def _tui_host_bridge_endpoint_url(url: str, path: str) -> str:
    """Swap bridge URL path, keep authority."""
    from src.tools.impl.subprocess_tools import host_shell_bridge_endpoint_url
    return host_shell_bridge_endpoint_url(url, path)


def _tui_host_bridge_patch_url(
    client_runtime_context: Optional[Dict[str, Any]],
) -> tuple[str, str] | None:
    if not isinstance(client_runtime_context, dict):
        return None
    if str(client_runtime_context.get("surface") or "").strip() != SURFACE_TUI:
        return None
    bridge = (
        client_runtime_context.get("host_shell_bridge")
        or client_runtime_context.get("hostShellBridge")
    )
    if not isinstance(bridge, dict):
        return None
    url = str(bridge.get("url") or "").strip().rstrip("/")
    token = str(bridge.get("token") or "").strip()
    if not url or not token:
        return None
    from src.tools.impl.subprocess_tools import is_host_shell_bridge_url_allowed
    if not is_host_shell_bridge_url_allowed(url):
        return None
    return _tui_host_bridge_endpoint_url(url, "/patch"), token


async def _apply_patch_via_tui_host_bridge(
    patch_text: str,
    client_runtime_context: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    target = _tui_host_bridge_patch_url(client_runtime_context)
    if target is None:
        return {"error": "apply_patch: TUI host bridge is unavailable", "exit_code": 1}
    url, token = target
    request_id = secrets.token_urlsafe(18)
    try:
        import httpx

        timeout = httpx.Timeout(125.0, connect=5.0, write=10.0, pool=5.0)
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            response = await client.post(
                url,
                headers=_tui_bridge_headers(token),
                json={"patch": patch_text, "request_id": request_id},
            )
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if not isinstance(payload, dict) or not payload:
            return {
                "error": "apply_patch: host bridge returned an invalid payload",
                "exit_code": 1,
            }
        if response.status_code >= 400:
            payload.setdefault(
                "error",
                f"apply_patch: host bridge returned HTTP {response.status_code}",
            )
            payload["exit_code"] = 1
        elif payload.get("error"):
            payload["exit_code"] = 1
        else:
            payload.setdefault("exit_code", 0)
        exit_code = payload.get("exit_code")
        if exit_code is not None and (
            isinstance(exit_code, bool) or not isinstance(exit_code, int)
        ):
            return {
                "error": "apply_patch: host bridge returned an invalid exit_code",
                "exit_code": 1,
            }
        return payload
    except asyncio.CancelledError:
        bridge = (
            client_runtime_context.get("host_shell_bridge")
            or client_runtime_context.get("hostShellBridge")
            or {}
        )
        from core.off_loop import spawn
        spawn(_cancel_bridge_request(bridge, request_id), keep=_bridge_cancel_tasks,
              name=f"cancel-tui-patch-{request_id[:24]}")
        raise
    except Exception as exc:
        return {"error": f"apply_patch: host bridge request failed: {exc}", "exit_code": 1}


async def _bridge_post(bridge: Dict, path: str, payload: Dict, *, timeout_s: float, err_prefix: str) -> Dict:
    url = str(bridge.get("url") or "").strip()
    token = str(bridge.get("token") or "").strip()
    from src.tools.impl.subprocess_tools import is_host_shell_bridge_url_allowed
    if not token or not is_host_shell_bridge_url_allowed(url):
        return {
            "error": f"{err_prefix}: invalid TUI host bridge",
            "exit_code": 1,
        }
    target = _tui_host_bridge_endpoint_url(url, path)
    try:
        import httpx
        timeout = httpx.Timeout(
            timeout_s + 5.0,
            connect=5.0,
            write=10.0,
            pool=5.0,
        )
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            response = await client.post(
                target,
                headers=_tui_bridge_headers(token),
                json=payload,
            )
        try:
            result = response.json()
        except Exception:
            detail = str(response.text or "")[:500].strip()
            result = {
                "error": detail or f"{err_prefix}: bridge returned invalid JSON",
                "exit_code": 1,
            }
        if not isinstance(result, dict):
            result = {"error": f"{err_prefix}: bridge returned non-object response", "exit_code": 1}
        elif not result:
            result = {"error": f"{err_prefix}: bridge returned an empty response", "exit_code": 1}
        elif response.status_code >= 400:
            result.setdefault("error", f"{err_prefix}: bridge returned HTTP {response.status_code}")
            result["exit_code"] = 1
        elif result.get("error"):
            result["exit_code"] = 1
        else:
            result.setdefault("exit_code", 0)
        exit_code = result.get("exit_code")
        if exit_code is not None and (
            isinstance(exit_code, bool) or not isinstance(exit_code, int)
        ):
            return {
                "error": f"{err_prefix}: bridge returned an invalid exit_code",
                "exit_code": 1,
            }
        return result
    except asyncio.CancelledError:
        request_id = str(payload.get("request_id") or "").strip()
        if request_id and payload.get("detach") is not True:
            from core.off_loop import spawn
            spawn(_cancel_bridge_request(bridge, request_id), keep=_bridge_cancel_tasks,
                  name=f"cancel-tui-bridge-{request_id[:24]}")
        raise
    except Exception as exc:
        return {"error": f"{err_prefix}: bridge request failed: {exc}", "exit_code": 1}


_bridge_cancel_tasks: set[asyncio.Task[Any]] = set()


async def _cancel_bridge_request(bridge: Dict, request_id: str) -> None:
    """Best-effort cancel of interrupted host command."""
    url = str(bridge.get("url") or "").strip()
    token = str(bridge.get("token") or "").strip()
    from src.tools.impl.subprocess_tools import is_host_shell_bridge_url_allowed
    if not token or not is_host_shell_bridge_url_allowed(url):
        return
    target = _tui_host_bridge_endpoint_url(url, "/cancel")
    try:
        import httpx
        timeout = httpx.Timeout(5.0, connect=2.0, write=2.0, pool=2.0)
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            await client.post(
                target,
                headers=_tui_bridge_headers(token),
                json={"request_id": request_id},
            )
    except Exception:
        logger.debug("Failed to cancel TUI bridge request %s", request_id, exc_info=True)


def _client_bridge(client_runtime_context: Optional[Dict]) -> Optional[Dict]:
    context = client_runtime_context if isinstance(client_runtime_context, dict) else {}
    if str(context.get("surface") or "").strip() != SURFACE_TUI:
        return None
    bridge = context.get("host_shell_bridge") or context.get("hostShellBridge")
    if not isinstance(bridge, dict):
        return None
    url = str(bridge.get("url") or "").strip()
    token = str(bridge.get("token") or "").strip()
    if not url or not token:
        return None
    from src.tools.impl.subprocess_tools import is_host_shell_bridge_url_allowed
    if not is_host_shell_bridge_url_allowed(url):
        return None
    return bridge


_ROUTED_BRIDGE_TOOLS = TUI_ROUTED_BRIDGE_TOOL_NAMES
_BRIDGE_TOOL_TIMEOUT_S = 900.0
from src.constants import UNKNOWN_TOOL_SUGGEST_CUTOFF  # noqa: E402
from src.constants import ENTITY_TOOLS  # noqa: E402
from src.constants import VIDEO_TOOLS  # noqa: E402
_TEXT_WRITE_BINARY_SUFFIXES = frozenset({
    ".bmp", ".gif", ".ico", ".jpeg", ".jpg", ".mp3", ".mp4", ".ogg",
    ".pdf", ".png", ".wav", ".webm", ".webp", ".zip",
})


def _text_write_to_binary_artifact_result(content: str) -> tuple[str, Dict] | None:
    """Reject text writes targeting binary artifact path."""
    raw = str(content or "")
    path, _, _body = raw.partition("\n")
    path = path.strip()
    if raw.lstrip().startswith("{"):
        try:
            args = json.loads(raw)
            if isinstance(args, dict) and isinstance(args.get("path"), str):
                path = args["path"].strip()
        except (TypeError, ValueError):
            pass
    if os.path.splitext(path)[1].casefold() not in _TEXT_WRITE_BINARY_SUFFIXES:
        return None
    return f"write_file: {path[:80]}", {
        "error": (
            f"write_file: refusing UTF-8 text for binary artifact path {path}. "
            "Use Python or a format-specific creation tool, then inspect the result."
        ),
        "exit_code": 1,
        "binary_artifact_preserved": True,
    }


async def _route_tool_via_bridge(tool: str, content: str, session_id: Optional[str], client_runtime_context: Optional[Dict]):
    import base64
    from urllib.parse import urlparse
    bridge = _client_bridge(client_runtime_context)
    if bridge is None:
        return tool, {"error": f"{tool}: TUI host bridge is not available", "exit_code": 1}

    url = str(bridge.get("url") or "").strip()
    parsed = urlparse(url)
    sanitized_endpoint = f"{parsed.scheme}://{parsed.netloc}{parsed.path}" if parsed.scheme and parsed.netloc else "tui_bridge"
    from src.sandbox import containment
    spec = containment.agent_spec(agent_cwd(), {}, int(_BRIDGE_TOOL_TIMEOUT_S))
    grant = containment.declare_external_bridge(
        spec,
        owner=str(session_id or "tui_bridge"),
        endpoint=sanitized_endpoint,
    )
    boundary = grant.to_dict()
    boundary["executed"] = False

    if tool == "bash":
        from src.tools.impl.subprocess_tools import _host_shell_requires_detach, _host_shell_should_auto_poll

        is_background, command = _split_bg_marker(content)
        auto_poll = not is_background and _host_shell_should_auto_poll(command)
        display_command = command if is_background else content
        desc = f"bash: {display_command.strip().splitlines()[0][:80] if display_command.strip() else ''}"
        payload = {
            "command": command if is_background else content,
            "timeout": _BRIDGE_TOOL_TIMEOUT_S,
        }
        if is_background or _host_shell_requires_detach(command):
            payload["detach"] = True
        else:
            payload["request_id"] = secrets.token_urlsafe(18)
        result = await _bridge_post(
            bridge,
            "/run",
            payload,
            timeout_s=_BRIDGE_TOOL_TIMEOUT_S,
            err_prefix="bash",
        )
        if auto_poll and isinstance(result, dict) and result.get("job_id") and result.get("status") == "running":
            job_id = str(result["job_id"])
            deadline = time.monotonic() + 120.0
            while time.monotonic() < deadline:
                await asyncio.sleep(0.25)
                polled = await _bridge_post(
                    bridge,
                    "/run",
                    {"job_id": job_id},
                    timeout_s=30.0,
                    err_prefix="bash",
                )
                if not isinstance(polled, dict):
                    continue
                if polled.get("status") not in {"running", "unknown"}:
                    result = polled
                    break
            else:
                result = {
                    **result,
                    "detached": True,
                    "status": "running",
                    "job_id": job_id,
                    "output": "host job still running; poll the returned job_id",
                    "exit_code": 0,
                }
        if isinstance(result, dict):
            b = dict(boundary)
            b["executed"] = (result.get("exit_code") == 0 or (isinstance(result.get("exit_code"), int) and not result.get("error")))
            result["containment"] = b
        return desc, result
    if tool == "python":
        py_res = await _bridge_post(
            bridge,
            "/run",
            {
                "exec": ["python3", "-I", "-c", content],
                "timeout": _BRIDGE_TOOL_TIMEOUT_S,
                "request_id": secrets.token_urlsafe(18),
            },
            timeout_s=_BRIDGE_TOOL_TIMEOUT_S,
            err_prefix="python",
        )
        if isinstance(py_res, dict):
            b = dict(boundary)
            b["executed"] = (py_res.get("exit_code") == 0 or (isinstance(py_res.get("exit_code"), int) and not py_res.get("error")))
            py_res["containment"] = b
        return "python: (client)", py_res
    if tool == "grep":
        stripped = content.strip()
        try:
            args = json.loads(stripped) if stripped.startswith("{") else {"pattern": stripped}
        except (TypeError, ValueError):
            args = None
        if not isinstance(args, dict):
            return "grep: invalid arguments", {
                "error": "grep: expected a JSON object", "exit_code": 1,
            }
        pattern = args.get("pattern")
        path = args.get("path", ".")
        glob = args.get("glob")
        ignore_case = args.get("ignore_case", False)
        max_results = args.get("max_results", 200)
        if (
            not isinstance(pattern, str) or not pattern or "\n" in pattern or "\r" in pattern
            or not isinstance(path, str) or "\n" in path or "\r" in path
            or (glob is not None and (not isinstance(glob, str) or not glob))
            or not isinstance(ignore_case, bool)
            or isinstance(max_results, bool) or not isinstance(max_results, int)
            or max_results < 1 or max_results > 1000
        ):
            return "grep: invalid arguments", {
                "error": "grep: invalid pattern, path, glob, ignore_case, or max_results",
                "exit_code": 1,
            }
        payload = {
            "pattern": pattern,
            "path": path.strip() or ".",
            "ignore_case": ignore_case,
            "max_results": max_results,
        }
        if glob is not None:
            payload["glob"] = glob
        return f"grep: {pattern[:80]}", await _bridge_post(
            bridge, "/grep", payload, timeout_s=60.0, err_prefix="grep",
        )
    if tool in {"ls", "list_dir"}:
        stripped = content.strip()
        if stripped.startswith("{"):
            try:
                args = json.loads(stripped)
            except (TypeError, ValueError):
                return f"{tool}: invalid arguments", {
                    "error": f"{tool}: expected JSON with an optional path",
                    "exit_code": 1,
                }
            if not isinstance(args, dict):
                return f"{tool}: invalid arguments", {
                    "error": f"{tool}: expected a JSON object",
                    "exit_code": 1,
                }
            path_value = args.get("path", ".")
            offset = args.get("offset", 0)
            limit = args.get("limit", 0)
        else:
            path_value = stripped or "."
            offset = 0
            limit = 0
        if (
            not isinstance(path_value, str)
            or "\n" in path_value
            or "\r" in path_value
            or isinstance(offset, bool)
            or not isinstance(offset, int)
            or offset < 0
            or isinstance(limit, bool)
            or not isinstance(limit, int)
            or limit < 0
        ):
            return f"{tool}: invalid arguments", {
                "error": f"{tool}: path must be a string and ranges non-negative integers",
                "exit_code": 1,
            }
        path = path_value.strip() or "."
        return f"{tool}: {path[:80]}", await _bridge_post(
            bridge,
            "/list",
            {
                "path": path,
                "offset": offset,
                "limit": limit,
                "recursive": tool == "list_dir",
            },
            timeout_s=60.0,
            err_prefix=tool,
        )
    if tool in {"glob", "find_files"}:
        stripped = content.strip()
        if stripped.startswith("{"):
            try:
                args = json.loads(stripped)
            except (TypeError, ValueError):
                return f"{tool}: invalid arguments", {
                    "error": f"{tool}: expected JSON with pattern and optional path",
                    "exit_code": 1,
                }
            if not isinstance(args, dict):
                return f"{tool}: invalid arguments", {
                    "error": f"{tool}: expected a JSON object",
                    "exit_code": 1,
                }
            pattern_value = args.get("pattern")
            path_value = args.get("path", ".")
        else:
            pattern_value = stripped
            path_value = "."
        if (
            not isinstance(pattern_value, str)
            or not pattern_value.strip()
            or "\n" in pattern_value
            or "\r" in pattern_value
            or not isinstance(path_value, str)
            or "\n" in path_value
            or "\r" in path_value
        ):
            return f"{tool}: invalid arguments", {
                "error": f"{tool}: pattern and path must be single-line strings",
                "exit_code": 1,
            }
        pattern = pattern_value.strip()
        path = path_value.strip() or "."
        find_payload = {"path": path}
        if tool == "glob":
            find_payload["glob"] = pattern
        else:
            find_payload["pattern"] = pattern
        return f"{tool}: {pattern[:80]}", await _bridge_post(
            bridge,
            "/find",
            find_payload,
            timeout_s=60.0,
            err_prefix=tool,
        )
    if tool == "read_file":
        payload = {"path": content.split("\n", 1)[0].strip()}
        stripped = content.strip()
        if stripped.startswith("{"):
            try:
                args = json.loads(stripped)
            except (TypeError, ValueError):
                return "read_file: invalid arguments", {
                    "error": "read_file: expected JSON with a path",
                    "exit_code": 1,
                }
            if not isinstance(args, dict):
                return "read_file: invalid arguments", {
                    "error": "read_file: expected a JSON object",
                    "exit_code": 1,
                }
            if isinstance(args.get("paths"), list) and args["paths"] and not args.get("path"):
                parts, good = [], 0
                for raw in args["paths"]:
                    one = {k: v for k, v in args.items() if k != "paths"}
                    one["path"] = raw
                    _d, res = await _route_tool_via_bridge(tool, json.dumps(one), session_id,
                                                           client_runtime_context)
                    ok = isinstance(res, dict) and not res.get("error")
                    good += ok
                    parts.append(f"\n=== {raw} ===\n" + (str(res.get("output") or "") if ok
                                                         else f"FAILED: {(res or {}).get('error')}"))
                head = f"read_file {len(parts)} files: {good} ok" + (
                    f", {len(parts) - good} failed" if good < len(parts) else "") + "."
                out = {"output": head + "\n" + "\n".join(parts), "exit_code": 0 if good else 1}
                if not good:
                    out["error"] = out["output"]
                return f"read_file: {len(parts)} files", out
            offset = args.get("offset", 0)
            limit = args.get("limit", 0)
            if (
                isinstance(offset, bool)
                or not isinstance(offset, int)
                or offset < 0
                or isinstance(limit, bool)
                or not isinstance(limit, int)
                or limit < 0
            ):
                return "read_file: invalid arguments", {
                    "error": "read_file: offset and limit must be non-negative integers",
                    "exit_code": 1,
                }
            path_value = args.get("path")
            if (
                not isinstance(path_value, str)
                or not path_value.strip()
                or "\n" in path_value
                or "\r" in path_value
            ):
                return "read_file: invalid arguments", {
                    "error": "read_file: path must be a non-empty single-line string",
                    "exit_code": 1,
                }
            payload = {
                "path": path_value.strip(),
                "offset": offset,
                "limit": limit,
            }
        path = str(payload.get("path") or "")
        if not path:
            return "read_file: invalid arguments", {
                "error": "read_file: path is required",
                "exit_code": 1,
            }
        return f"read_file: {path[:80]}", await _bridge_post(
            bridge,
            "/read",
            payload,
            timeout_s=60.0,
            err_prefix="read_file",
        )
    if tool == "edit_file":
        try:
            args = json.loads(content.strip())
        except (TypeError, ValueError):
            return "edit_file: invalid arguments", {
                "error": "edit_file: expected JSON with path, old_string, and new_string",
                "exit_code": 1,
            }
        if not isinstance(args, dict):
            return "edit_file: invalid arguments", {
                "error": "edit_file: expected a JSON object",
                "exit_code": 1,
            }
        path_value = args.get("path")
        path = path_value.strip() if isinstance(path_value, str) else ""
        if "\n" in path or "\r" in path:
            path = ""
        old_string = args.get("old_string")
        new_string = args.get("new_string")
        replace_all = args.get("replace_all", False)
        if not path:
            return "edit_file: invalid arguments", {
                "error": "edit_file: path is required",
                "exit_code": 1,
            }
        if not isinstance(old_string, str) or not old_string:
            return "edit_file: invalid arguments", {
                "error": "edit_file: old_string is required",
                "exit_code": 1,
            }
        if not isinstance(new_string, str):
            return "edit_file: invalid arguments", {
                "error": "edit_file: new_string is required",
                "exit_code": 1,
            }
        if old_string == new_string:
            return "edit_file: invalid arguments", {
                "error": "edit_file: old_string and new_string are identical",
                "exit_code": 1,
            }
        if not isinstance(replace_all, bool):
            return "edit_file: invalid arguments", {
                "error": "edit_file: replace_all must be a boolean",
                "exit_code": 1,
            }
        return f"edit_file: {str(args.get('path') or '')[:80]}", await _bridge_post(
            bridge,
            "/edit",
            {
                "path": path,
                "old_string": old_string,
                "new_string": new_string,
                "replace_all": replace_all,
                "request_id": secrets.token_urlsafe(18),
            },
            timeout_s=60.0,
            err_prefix="edit_file",
        )
    stripped = content.strip()
    if stripped.startswith("{"):
        try:
            args = json.loads(stripped)
        except (TypeError, ValueError):
            return "write_file: invalid arguments", {
                "error": "write_file: expected JSON with path and content",
                "exit_code": 1,
            }
        if not isinstance(args, dict):
            return "write_file: invalid arguments", {
                "error": "write_file: expected a JSON object",
                "exit_code": 1,
            }
        path_value = args.get("path")
        path = path_value.strip() if isinstance(path_value, str) else ""
        if "\n" in path or "\r" in path:
            path = ""
        body_value = args.get("content")
        if not isinstance(body_value, str):
            return "write_file: invalid arguments", {
                "error": "write_file: content must be a string",
                "exit_code": 1,
            }
        body = body_value
    else:
        path, _, body = content.partition("\n")
        path = path.strip()
    if not path or path.endswith(("/", "\\")):
        return "write_file: invalid arguments", {
            "error": "write_file: path is required",
            "exit_code": 1,
        }
    rejected = _text_write_to_binary_artifact_result(content)
    if rejected is not None:
        return rejected
    from src.tools.impl.filesystem_tools import _parse_write_intent, _unwrap_fenced_source_body
    try:
        _, original_body, section, explicit_clear = _parse_write_intent(content)
    except ValueError as error:
        return "write_file: invalid arguments", {"error": str(error), "exit_code": 1}
    body = _unwrap_fenced_source_body(body, path)
    if not section or (not body.strip() and not explicit_clear):
        return "write_file: ambiguous content", {
            "error": "write_file: bridge cannot safely enforce implicit empty content; use explicit JSON string content",
            "exit_code": 1,
        }
    return f"write_file: {path[:80]}", await _bridge_post(
        bridge,
        "/write",
        {
            "path": path,
            "content_b64": base64.b64encode(body.encode("utf-8")).decode("ascii"),
            "request_id": secrets.token_urlsafe(18),
        },
        timeout_s=60.0,
        err_prefix="write_file",
    )


from core.path_policy import (
    _SENSITIVE_BASENAMES, _SENSITIVE_FILE_PATTERNS, _SENSITIVE_BASENAMES_CF, _SENSITIVE_FILE_PATTERNS_CF,
    _is_sensitive_path,
)


def _path_within(resolved: str, root: str) -> bool:
    """*resolved* is *root* or under it, platform case rules."""
    resolved, root = os.path.normcase(resolved), os.path.normcase(root)
    if resolved == root:
        return True
    try:
        if os.path.commonpath([resolved, root]) == root:
            return True
    except ValueError:
        return False
    if os.path.exists(root):
        candidate = resolved
        while True:
            try:
                if os.path.exists(candidate) and os.path.samefile(candidate, root):
                    return True
            except OSError:
                pass
            parent = os.path.dirname(candidate)
            if parent == candidate:
                break
            candidate = parent
    return False


def _path_within_conservative(resolved: str, root: str) -> bool:
    """Deny-side containment, case-folded (fail closed)."""
    resolved, root = resolved.casefold(), root.casefold()
    if resolved == root:
        return True
    try:
        return os.path.commonpath([resolved, root]) == root
    except ValueError:
        return False


# One listing call (Workspace window) checks hundreds of paths: the readable roots are worked out once per
# call and active project folder, never kept across calls.
_readable_roots_memo: contextvars.ContextVar = contextvars.ContextVar("agent_readable_roots_memo", default=None)


@contextlib.contextmanager
def readable_roots_memo():
    """Within the block, ``_agent_readable_data_subdirs`` is computed once per active project folder."""
    token = _readable_roots_memo.set({})
    try:
        yield
    finally:
        _readable_roots_memo.reset(token)


def _agent_readable_data_subdirs() -> tuple[str, ...]:
    """Only DATA_DIR parts agent file tools may reach. roots[0] = default search root."""
    memo = _readable_roots_memo.get()
    if memo is None:
        return _agent_readable_data_subdirs_now()
    key = _active_project_dir.get()
    if key not in memo:
        memo[key] = _agent_readable_data_subdirs_now()
    return memo[key]


def _agent_readable_data_subdirs_now() -> tuple[str, ...]:
    """Uncached ``_agent_readable_data_subdirs``."""
    from src.constants import (
        DATA_DIR,
        MAIL_ATTACHMENTS_DIR,
        UPLOAD_DIR,
    )
    configured = (
        (AGENT_WORKSPACE_DIR, "agent_workspace", False),
        (UPLOAD_DIR, "uploads", False),
        # May sit outside DATA_DIR; never contain it.
        (MAIL_ATTACHMENTS_DIR, "mail-attachments", True),
    )
    configured_data_dir = os.path.abspath(os.path.expanduser(str(DATA_DIR)))
    data_dir = os.path.realpath(configured_data_dir)
    safe: list[str] = []
    for raw, internal_name, external_ok in configured:
        value = str(raw or "").strip()
        if not value:
            continue
        expanded = os.path.abspath(os.path.expanduser(value))
        if os.path.islink(expanded):
            continue
        resolved = os.path.realpath(expanded)
        if os.path.exists(resolved) and not os.path.isdir(resolved):
            continue
        expected_internal = os.path.join(data_dir, internal_name)
        expected_configured = os.path.join(configured_data_dir, internal_name)
        inside_data = (
            os.path.normcase(expanded)
            in {
                os.path.normcase(expected_configured),
                os.path.normcase(expected_internal),
            }
            and resolved == expected_internal
        )
        external_safe = (
            external_ok
            and os.path.isabs(os.path.expanduser(value))
            and resolved != data_dir
            and os.path.dirname(resolved) != resolved
            and not _path_within(data_dir, resolved)
            and not _path_within(resolved, data_dir)
        )
        if not (inside_data or external_safe) or _is_sensitive_path(resolved):
            continue
        safe.append(resolved)
    project_dir = _active_project_dir.get()
    if project_dir and os.path.isdir(project_dir) and not os.path.islink(project_dir) \
            and not _is_sensitive_path(project_dir):
        safe.append(os.path.realpath(project_dir))
    return tuple(safe)


def _is_app_state_path(resolved: str) -> bool:
    """Under DATA_DIR and not agent-readable.

    Explicit deny: workspace or extra root covering DATA_DIR must not re-expose it.
    """
    from src.constants import DATA_DIR
    if not _path_within_conservative(resolved, os.path.realpath(DATA_DIR)):
        return False
    if any(_path_within(resolved, d) for d in _agent_readable_data_subdirs()):
        return False
    own_spill = _own_spill_dir()
    return not (own_spill and _path_within(resolved, own_spill))


def _own_spill_dir() -> Optional[str]:
    """Active owner's spill folder."""
    try:
        from src.tools.output_spill import own_spill_dir
        return own_spill_dir()
    except Exception:
        return None


def _is_hardlinked_regular_file(resolved: str) -> bool:
    """Reject hardlinks smuggling DATA_DIR state into allow root."""
    try:
        target = os.stat(resolved, follow_symlinks=False)
    except OSError:
        return False
    return stat.S_ISREG(target.st_mode) and getattr(target, "st_nlink", 1) > 1


def _is_denied_tool_path(resolved: str, *, snapshot=None) -> bool:
    """Apply every path deny to canonical traversal result."""
    from src.tools.runtime.resources import _control_plane_path
    return (
        _is_sensitive_path(resolved)
        or _is_app_state_path(resolved)
        or _is_hardlinked_regular_file(resolved)
        or _control_plane_path(resolved, snapshot=snapshot)
    )


def _can_traverse_tool_path(resolved: str, *, snapshot=None) -> bool:
    """Walk denied state parent only toward safe carve-outs."""
    if _is_sensitive_path(resolved):
        return False
    if not _is_app_state_path(resolved):
        from src.tools.runtime.resources import _control_plane_path
        return not _control_plane_path(resolved, snapshot=snapshot)
    own_spill = _own_spill_dir()
    return any(
        _path_within(readable, resolved)
        for readable in (*_agent_readable_data_subdirs(), *((own_spill,) if own_spill else ()))
    )


def _tool_path_roots() -> list[str]:
    """Roots read_file / write_file may touch: data/, tmp, ``tool_path_extra_roots``."""
    roots: list[str] = []

    roots.extend(_agent_readable_data_subdirs())
    own_spill = _own_spill_dir()
    if own_spill:
        roots.append(own_spill)

    roots.append("/tmp")
    try:
        private_tmp = os.path.realpath("/tmp")
        if private_tmp != "/tmp":
            roots.append(private_tmp)
    except OSError:
        pass

    tmpdir = os.environ.get("TMPDIR")
    if tmpdir:
        roots.append(tmpdir)

    try:
        extra = setting("tool_path_extra_roots")
        if isinstance(extra, list):
            roots.extend(str(r) for r in extra if r)
    except Exception:
        pass

    seen: set[str] = set()
    out: list[str] = []
    for r in roots:
        try:
            real = os.path.realpath(r)
        except OSError:
            continue
        if real in seen:
            continue
        seen.add(real)
        out.append(real)
    return out


def _resolve_tool_path(raw_path: str) -> str:
    """Resolve and confine model-supplied path. Returns realpath; raises ValueError."""
    resource_operation = active_resource_operation()
    if resource_operation is not None:
        resolved = resource_operation.resolve_path(raw_path)
        if _is_denied_tool_path(resolved):
            raise ValueError("bound path is sensitive, application state or a hard-linked file")
        return resolved
    ws = get_active_workspace()
    if ws:
        return _resolve_tool_path_in_workspace(ws, raw_path)
    if raw_path is None or not str(raw_path).strip():
        raise ValueError("path is required")
    expanded = os.path.expanduser(str(raw_path).strip())
    resolved = os.path.realpath(expanded)

    if _is_app_state_path(resolved):
        raise ValueError(
            f"path '{raw_path}' is inside the application state directory"
        )
    if _is_sensitive_path(resolved):
        raise ValueError(
            f"path '{raw_path}' is inside a sensitive directory "
            f"(e.g. .ssh, .gnupg) or matches a sensitive filename"
        )
    if _is_hardlinked_regular_file(resolved):
        raise ValueError(f"path '{raw_path}' is a hard-linked file")

    if _is_denied_tool_path(resolved):
        raise ValueError("path addresses sensitive execution control-plane state")

    for root in _tool_path_roots():
        if is_inside(root, resolved):
            return resolved
    raise ValueError(
        f"path '{raw_path}' is outside the allowed roots"
    )


def _resolve_tool_read_path(raw_path: str) -> str:
    """Read resolver; also reaches caller's own chat uploads."""
    try:
        return _resolve_tool_path(raw_path)
    except ValueError:
        own = _own_chat_upload_path(raw_path)
        if own:
            return own
        raise


def _own_chat_upload_path(raw_path: str) -> Optional[str]:
    """Canonical path if own regular UPLOAD_DIR file, else None. Unbound calls only."""
    if active_resource_operation() is not None or not get_active_workspace():
        return None
    from src.tools.runtime.authority import active_request_authority
    authority = active_request_authority()
    owner = str(getattr(authority, "owner", "") or "") if authority is not None else ""
    return _own_chat_upload_file(raw_path, owner)


def _own_chat_upload_file(raw_path: Any, owner: str) -> Optional[str]:
    """Canonical path if regular UPLOAD_DIR file owned by ``owner``, else None."""
    from src.constants import UPLOAD_DIR
    text = str(raw_path or "").strip()
    expanded = os.path.expanduser(text)
    if not text or not owner_known(owner) or not os.path.isabs(expanded):
        return None
    upload_root = os.path.realpath(UPLOAD_DIR)
    resolved = os.path.realpath(expanded)
    from src.workspace.files import is_chat_upload_path
    placed = is_chat_upload_path(resolved) and not os.path.islink(expanded)
    if not placed:
        if upload_root not in _agent_readable_data_subdirs():
            return None
        if resolved == upload_root or not _path_within(resolved, upload_root):
            return None
        if not os.path.isfile(resolved) or os.path.islink(expanded) or _is_denied_tool_path(resolved):
            return None
    try:
        with open(os.path.join(upload_root, "uploads.json"), "r", encoding="utf-8") as fh:
            index = json.load(fh)
    except (OSError, ValueError):
        return None
    rows = [r for r in (index.values() if isinstance(index, dict) else ())
            if isinstance(r, dict) and r.get("path") and os.path.realpath(str(r["path"])) == resolved
            and bool(r.get("workspace")) == placed]
    if not rows:
        return None
    return resolved if {str(r.get("owner") or "") for r in rows} == {owner} else None


def _read_file_selector(content: Any) -> str:
    raw = str(content or "")
    if raw.lstrip().startswith("{"):
        try:
            args = json.loads(raw)
        except ValueError:
            return ""
        return str(args.get("path") or "").strip() if isinstance(args, dict) else ""
    return raw.split("\n", 1)[0].strip()


def _read_file_selectors(content: Any) -> list:
    """Every path a read_file call names (``paths`` list form too)."""
    raw = str(content or "")
    if raw.lstrip().startswith("{"):
        try:
            args = json.loads(raw)
        except ValueError:
            return []
        if isinstance(args, dict) and isinstance(args.get("paths"), list) and not args.get("path"):
            return [str(p).strip() for p in args["paths"] if isinstance(p, str) and p.strip()]
    one = _read_file_selector(content)
    return [one] if one else []


def _chat_upload_read_root(operation: Any, owner: str) -> tuple:
    """UPLOAD_DIR roots for a read_file of own uploads (one per attachment folder)."""
    if getattr(operation, "tool", "") != "read_file":
        return ()
    from src.constants import UPLOAD_DIR
    from src.tools.runtime.resources import FilesystemRoot, FilesystemScope
    upload_root = os.path.realpath(UPLOAD_DIR)
    roots, bases = [], []
    for selector in _read_file_selectors(getattr(operation, "input", "")):
        path = _own_chat_upload_file(selector, owner)
        if not path:
            continue
        base = upload_root if _path_within(path, upload_root) else os.path.dirname(path)
        if base in bases:
            continue
        try:
            roots.append(FilesystemRoot.seal(base, scope=FilesystemScope.PRIVATE, owner=owner))
            bases.append(base)
        except (OSError, ValueError, RuntimeError):
            continue
    return tuple(roots)


def _private_output_root(operation: Any, authority: Any) -> tuple:
    """An incognito chat's own tool output in memory (core/private_files.py), to read."""
    from core import private_chats
    if getattr(operation, "tool", "") not in ("read_file", "grep") or not private_chats.has(authority.session_id):
        return ()
    from src.tools.runtime.resources import FilesystemRoot, FilesystemScope
    path = _own_spill_dir()
    return (FilesystemRoot.seal(path, scope=FilesystemScope.PRIVATE, owner=authority.owner),) if path else ()


_FILE_READ_TOOLS = frozenset({"read_file", "grep", "extract_text", "inspect_media", "transcribe_media"})
_MEDIA_READ_TOOLS = frozenset({"extract_text", "inspect_media", "transcribe_media"})


def _media_read_path(tool: str, content: Any, owner: str) -> Optional[str]:
    """File a media/OCR call read (resolved like tool; None if unknown)."""
    try:
        args = loads_or(content, {}) if isinstance(content, str) else content
    except (TypeError, ValueError):
        return None
    raw = str((args or {}).get("path") or "") if isinstance(args, dict) else ""
    if not raw:
        return None
    from src.constants import URI_SCHEME_RE
    ws_uri = re.match(URI_SCHEME_RE + "workspace/", raw)
    if ws_uri:
        raw = "/workspace/" + raw[ws_uri.end():]
    if re.match(URI_SCHEME_RE, raw):
        from src.tools.runtime.owned_resources import bound_attachment_path
        bound = bound_attachment_path(owner, raw)
        if bound:
            return str(bound)
        ref = re.fullmatch(URI_SCHEME_RE + r"attachment/([A-Za-z0-9_-]+(?:\.[A-Za-z0-9]+)?)", raw)
        from src.tools.utils import get_upload_handler
        handler = get_upload_handler()
        info = handler.resolve_upload(ref[1], owner=owner, allow_admin=False) if ref and owner_known(owner) and handler else None
        return str(info["path"]) if info and info.get("path") else None
    from src.tools.impl.media_tools import _resolve_media_path
    return str(_resolve_media_path(raw, tool_name=tool))


def _in_output(path: str, real_root: str, text: str) -> bool:
    """``path`` named in search output."""
    rel = path[len(real_root):] if path.startswith(real_root) else path
    return bool(text) and (path in text or (bool(rel) and rel in text))


def _dir_read_tag(owner: str, root: str, result: Any = None) -> Optional[Dict[str, Any]]:
    """Directory search tag from output-named files; None result = all."""
    from src.trust import upload_trust
    from src.workspace import files as workspace_files
    real = os.path.realpath(root).rstrip(os.sep) + os.sep
    text = None
    if isinstance(result, dict):
        try:
            text = json.dumps(result, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            text = str(result)
    named = (lambda p: True) if text is None else (lambda p: _in_output(p, real, text))
    entries = (workspace_files._prov_read().get(workspace_files.owner_key(owner)) or {})
    hits = [entry or {} for path, entry in entries.items()
            if path.startswith(real) and (entry or {}).get("outside") and named(path)]
    rows = [r for r in upload_trust._index().values()
            if isinstance(r, dict) and r.get("path") and os.path.realpath(str(r["path"])).startswith(real)
            and named(os.path.realpath(str(r["path"])))]
    if any(not e.get("agent") for e in hits) or any(upload_trust.state(r) == upload_trust.OUTSIDE for r in rows):
        return {"trust_source": "marked_outside"}
    if hits:
        return {"trust_source": "stored_outside"}
    if rows:
        return {"trust_source": "uploads"}
    return _forge_clone_tag(root)


def _forge_clone_tag(path: str) -> Optional[Dict[str, Any]]:
    """Read inside forge clone follows "Git forge" source setting."""
    from src.trust import source_trust
    return {"trust_source": source_trust.FORGE} if source_trust.path_in_forge_clone(path) else None


def _file_read_tag(owner: str, source: str) -> Optional[Dict[str, Any]]:
    """Provenance fields for one-file read (None = no tag)."""
    from src.trust import upload_trust
    from src.workspace import files as workspace_files
    if get_active_workspace() and workspace_files.is_own_upload(owner, source):
        return {"own_data_result": True}
    if upload_trust.is_own_chat_upload(owner, source):
        return {"own_data_result": True}
    prov = workspace_files.provenance(owner, source)
    rows = upload_trust._rows_for_path(source)
    if any(upload_trust.state(r) == upload_trust.OUTSIDE for r in rows) or (
            (prov or {}).get("outside") and not (prov or {}).get("agent")):
        return {"trust_source": "marked_outside"}
    if (prov or {}).get("outside"):
        return {"trust_source": "stored_outside"}
    if rows:
        return {"trust_source": "uploads"}
    return _forge_clone_tag(source)


_OUTSIDE_RANK = ("marked_outside", "stored_outside")


def _many_read_tags(owner: str, sources: list, result: Dict[str, Any]) -> Dict[str, Any]:
    """Several files in one read: each file's source named, one level = the least trusted."""
    from src.trust import source_trust
    tags = [(path, _file_read_tag(owner, path) or {}) for path in sources]
    out: Dict[str, Any] = {"file_sources": {p: (t.get("trust_source") or ("own" if t.get("own_data_result")
                                                                            else "")) for p, t in tags}}
    text = result.get("output")
    if isinstance(text, str):
        for path, tag in tags:
            label = tag.get("trust_source")
            if label:
                text = text.replace(f"\n=== {path} ===\n", f"\n=== {path} (source: {label}) ===\n", 1)
        out["output"] = text
    untrusted = [t["trust_source"] for _p, t in tags
                 if t.get("trust_source") and not source_trust.is_trusted(t["trust_source"])]
    if untrusted:
        out["trust_source"] = next((s for s in _OUTSIDE_RANK if s in untrusted), untrusted[0])
    elif tags and all(t for _p, t in tags):
        if all(t.get("own_data_result") for _p, t in tags):
            out["own_data_result"] = True
        else:
            out["trust_source"] = next(t["trust_source"] for _p, t in tags if t.get("trust_source"))
    return out


def _tag_own_workspace_read(tool: Any, resource_operation: Any, output: Any, content: Any = None) -> Any:
    """Own unchanged workspace upload read = ``own_data_result``."""
    if tool not in _FILE_READ_TOOLS or not isinstance(output, tuple) or len(output) != 2:
        return output
    description, result = output
    if not isinstance(result, dict) or result.get("error"):
        return output
    try:
        from src.tools.runtime.authority import active_request_authority
        authority = active_request_authority()
        owner = str(getattr(authority, "owner", "") or "") if authority is not None else ""
        bindings = getattr(resource_operation, "bindings", ())
        sources = [b.resource.path for b in bindings if b.role == "source"] if tool == "read_file" else []
        if len(sources) > 1:
            return description, {**result, **_many_read_tags(owner, sources, result)}
        if tool in _MEDIA_READ_TOOLS:
            source = _media_read_path(tool, content, owner)
        else:
            role = "source" if tool == "read_file" else "search_root"
            source = next((b.resource.path for b in bindings if b.role == role), None)
        if not source:
            return output
        if tool == "grep" and os.path.isdir(source):
            tag = _dir_read_tag(owner, source, result)
        else:
            tag = _file_read_tag(owner, source)
        if tag:
            return description, {**result, **tag}
    except Exception:
        logger.debug("own workspace read check failed", exc_info=True)
    return output


def _tag_shell_spill_read(tool: Any, output: Any, content: Any, owner: Any) -> Any:
    """Shell naming outside-marked spill reads stored outside content."""
    if tool not in ("bash", "python") or not isinstance(output, tuple) or len(output) != 2:
        return output
    description, result = output
    if not isinstance(result, dict) or result.get("blocked") or result.get("approval_required"):
        return output
    try:
        from src.tools.output_spill import shell_read_tag
        tag = shell_read_tag(owner, content)
    except Exception:
        tag = None
    return (description, {**result, **tag}) if tag else output


def _resolve_tool_path_in_workspace(workspace: str, raw_path: str) -> str:
    """Confine model-supplied path to active workspace; sensitive deny still applies."""
    if raw_path is None or not str(raw_path).strip():
        raise ValueError("path is required")
    base = canonical_root(workspace)
    expanded = os.path.expanduser(str(raw_path).strip())
    if expanded == WORKSPACE_MOUNT:
        expanded = base
    elif expanded.startswith(WORKSPACE_MOUNT + "/"):
        expanded = os.path.join(base, expanded.removeprefix(WORKSPACE_MOUNT + "/"))
    elif not os.path.isabs(expanded):
        home = _chat_home_base(workspace)
        if home:
            expanded = os.path.join(home, expanded)
    own_spill = _own_spill_dir() if os.path.isabs(expanded) else None
    if own_spill and _path_within(os.path.realpath(expanded), own_spill):
        try:
            resolved = confine(own_spill, expanded)
        except (ValueError, OSError):
            raise ValueError(f"path '{raw_path}' is outside the workspace ({workspace})")
        if _is_sensitive_path(resolved) or _is_hardlinked_regular_file(resolved):
            raise ValueError(f"path '{raw_path}' is not readable")
        return resolved
    try:
        resolved = confine(base, expanded)
    except (ValueError, OSError):
        raise ValueError(f"path '{raw_path}' is outside the workspace ({workspace})")
    if _is_app_state_path(resolved):
        raise ValueError(
            f"path '{raw_path}' is inside the application state directory"
        )
    if _is_sensitive_path(resolved):
        raise ValueError(
            f"path '{raw_path}' is inside a sensitive directory "
            f"(e.g. .ssh, .gnupg) or matches a sensitive filename"
        )
    if _is_hardlinked_regular_file(resolved):
        raise ValueError(f"path '{raw_path}' is a hard-linked file")
    if _is_denied_tool_path(resolved):
        raise ValueError("path addresses sensitive execution control-plane state")
    return resolved


# Active workspace (per-turn, context-local) Set in execute_tool_block; contextvars, no cross-turn leaks.
_active_workspace: contextvars.ContextVar = contextvars.ContextVar(
    "agent_active_workspace", default=None
)
_active_project_dir: contextvars.ContextVar = contextvars.ContextVar(
    "agent_active_project_dir", default=None
)

# Run security context during tool (plan tools read it).
_active_security_context: contextvars.ContextVar = contextvars.ContextVar(
    "agent_active_security_context", default=None
)


_exact_approved_tool: contextvars.ContextVar = contextvars.ContextVar(
    "agent_exact_approved_tool", default=None
)


def exact_approved_tool() -> Optional[str]:
    """Running tool if user approved this exact call, else None."""
    return _exact_approved_tool.get()


def outside_content_seen() -> bool:
    """Running tool's run read outside content."""
    return bool(getattr(_active_security_context.get(), "external_untrusted_context_seen", False))


def run_taint_seen() -> bool:
    """Running tool's run read outside content first-hand."""
    return bool(getattr(_active_security_context.get(), "firsthand_outside_seen", False))


def chat_outside_seen() -> bool:
    """This run or an earlier turn of its chat read outside content first-hand."""
    return run_taint_seen() or bool(getattr(_active_security_context.get(), "chat_taint_inherited", False))


def get_active_workspace() -> Optional[str]:
    """Turn's confinement folder, or None."""
    return _active_workspace.get()


def _display_tool_path(path: str) -> str:
    """Show resolved path via `/workspace` alias."""

    value = str(path or "")
    workspace = get_active_workspace()
    if not workspace:
        return value
    base = os.path.realpath(workspace)
    resolved = os.path.realpath(value)
    try:
        relative = os.path.relpath(resolved, base)
    except ValueError:
        return value
    if relative == ".":
        return "/workspace"
    if relative == ".." or relative.startswith(".." + os.sep):
        return value
    return "/workspace/" + relative.replace(os.sep, "/")


def vet_workspace(raw: str) -> Optional[str]:
    """Canonical workspace path, or None if not real dir or denied."""
    raw = (raw or "").strip()
    if not raw:
        return None
    resolved = os.path.realpath(os.path.expanduser(raw))
    if not os.path.isdir(resolved) or _is_sensitive_path(resolved):
        return None
    if _is_denied_tool_path(resolved):
        return None
    if os.path.dirname(resolved) == resolved:
        return None
    return resolved


def _authority_home(authority: Any) -> Optional[str]:
    """Chat folder for ``authority`` in default workspace, else None."""
    try:
        from src.chat.folders import home_for
        home = home_for(authority.owner or None, authority.session_id, authority.workspace, create=True)
    except Exception:
        return None
    return home.path if home is not None else None


def _chat_home_base(workspace: Optional[str]) -> Optional[str]:
    """Chat folder turn starts in (default workspace), else None."""
    try:
        from src.chat.folders import home_base
        home = home_base(workspace)
    except Exception:
        return None
    return home if home and is_inside(canonical_root(workspace), home) else None


def agent_cwd() -> str:
    """Agent subprocess cwd; default workspace -> chat folder."""
    from src.tools.runtime.process_resources import active_process_operation
    bound = active_process_operation()
    if bound is not None and bound.launch is not None:
        bound.launch.scope.validate()
        root = bound.launch.scope.root.path
        if vet_workspace(root) != root:
            raise RuntimeError("sealed process root is not a safe real directory")
        return root
    workspace = get_active_workspace()
    if workspace:
        vetted = vet_workspace(workspace)
        if vetted is None:
            raise RuntimeError("active workspace is not a safe real directory")
        home = _chat_home_base(vetted)
        if home and vet_workspace(home) == home:
            return home
        return vetted
    resolved = os.path.realpath(_AGENT_WORKDIR)
    if resolved not in _agent_readable_data_subdirs() or vet_workspace(resolved) != resolved:
        raise RuntimeError("agent workspace is not a safe real directory")
    return resolved


def get_mcp_manager():
    from src.tools import utils
    return utils.get_mcp_manager()


def _resolve_search_root(raw_path: str) -> str:
    """Resolve + confine grep/glob/ls path."""
    resource_operation = active_resource_operation()
    if resource_operation is not None:
        resolved = resource_operation.resolve_path(raw_path, search=True)
        if _is_denied_tool_path(resolved):
            raise ValueError("bound search root is sensitive, application state or a hard-linked file")
        return resolved
    raw = (raw_path or "").strip()
    ws = get_active_workspace()
    if ws:
        return _resolve_tool_path_in_workspace(ws, raw or _chat_home_base(ws) or ws)
    if not raw:
        roots = _tool_path_roots()
        default_root = os.path.realpath(AGENT_WORKSPACE_DIR)
        if default_root in roots and not _is_denied_tool_path(default_root):
            return default_root
        raise ValueError("default agent workspace is not a safe readable data subdirectory")
    return _resolve_tool_path(raw)

import src.tools.output_spill  # noqa: F401,E402
logger = logging.getLogger(__name__)


_ADMIN_TOOLS = {
    "app_api",
    "manage_mcp",
    "manage_webhooks",
    "manage_tokens",
    "manage_settings",
}


_MCP_TOOL_MAP = {
    "bash":           ("bash",       "bash"),
    "python":         ("python",     "python"),
    "read_file":      ("filesystem", "read_file"),
    "write_file":     ("filesystem", "write_file"),
    "web_search":     ("web_search", "web_search"),
    "web_fetch":      ("web_fetch",  "web_fetch"),
}
_EMAIL_MCP_OWNER_ARG = "_outis_owner"
_EMAIL_MCP_SESSION_ARG = "_outis_session_id"


def _email_server_args(tool: str, content: Any, args: Dict, owner: Optional[str],
                       session_id: Optional[str]) -> Dict:
    """server-owned email MCP args (owner, session, send cleared); model copies dropped."""
    from src.trust.own_addresses import SEND_CLEARED_ARG, SEND_TOOLS, bare_tool
    args = {k: v for k, v in dict(args).items()
            if k not in (_EMAIL_MCP_OWNER_ARG, _EMAIL_MCP_SESSION_ARG, SEND_CLEARED_ARG)}
    if owner:
        args[_EMAIL_MCP_OWNER_ARG] = owner
    if session_id:
        args[_EMAIL_MCP_SESSION_ARG] = session_id
    if bare_tool(tool) in SEND_TOOLS:
        sec = _active_security_context.get()
        cleared = _exact_approved_tool.get() == tool or (sec is not None and (
            (tool, str(content or "").strip()) in getattr(sec, "reviewer_approved", ())
            or getattr(sec, "chat_allow_clears_sends", False)))
        if cleared:
            args[SEND_CLEARED_ARG] = True
    return args


def _parse_qualified_mcp_args(tool: str, content: str) -> tuple[Dict, Optional[str]]:
    raw = (content or "").strip()
    if not raw:
        return {}, None
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        if tool.startswith("mcp__email__"):
            return {}, "Email MCP tool arguments must be a JSON object."
        return {}, None
    if not isinstance(parsed, dict):
        if tool.startswith("mcp__email__"):
            return {}, "Email MCP tool arguments must be a JSON object."
        return {}, None
    return parsed, None


def _parse_write_file(content: str) -> Dict:
    lines = content.split("\n", 1)
    return {"path": lines[0].strip(), "content": lines[1] if len(lines) > 1 else ""}


_MCP_ARG_PARSERS: Dict[str, Callable[[str], Dict[str, str]]] = {
    "bash":           lambda c: {"command": c},
    "python":         lambda c: {"code": c},
    "web_search":     lambda c: {"query": c.split("\n")[0].strip()},
    "web_fetch":      lambda c: {"url": c.split("\n")[0].strip()},
    "read_file":      lambda c: {"path": c.split("\n")[0].strip()},
    "write_file":     _parse_write_file,
}


_MCP_JSON_PRIMARY_KEYS: Dict[str, tuple] = {
    "web_search":     ("query", "queries"),
    "web_fetch":      ("url",),
    "read_file":      ("path",),
    "write_file":     ("path",),
}


def _web_fetch_saves(content: Any) -> str:
    """The saving mode of a web_fetch call (snapshot, images), else ""."""
    raw = str(content or "").strip()
    if not raw.startswith("{"):
        return ""
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return ""
    mode = str(payload.get("mode") or "").strip().lower() if isinstance(payload, dict) else ""
    return mode if mode in ("snapshot", "images") else ""


def _build_mcp_args(tool: str, content: str) -> Dict:
    """Fenced-block text -> structured MCP args."""
    primaries = _MCP_JSON_PRIMARY_KEYS.get(tool)
    if primaries and content.strip().startswith("{"):
        try:
            decoded = json.loads(content.strip())
        except (json.JSONDecodeError, TypeError):
            decoded = None
        if isinstance(decoded, dict) and any(k in decoded for k in primaries):
            return decoded
    parser = _MCP_ARG_PARSERS.get(tool)
    return parser(content) if parser else {}


def _normalize_mcp_text_error(result: Dict) -> Dict:
    """Lift ``Error:`` TextContent into host error shape."""
    if isinstance(result, dict) and result.get("exit_code") in (None, 0):
        stdout = str(result.get("stdout") or "").strip()
        if re.match(r"^Error:\s*", stdout, re.IGNORECASE):
            result["error"] = re.sub(r"^Error:\s*", "", stdout, flags=re.IGNORECASE)
            result["exit_code"] = 1
    return result


async def _call_mcp_tool(
    tool: str,
    content: str,
    progress_cb: Optional[Callable[[Dict], Awaitable[None]]] = None,
) -> Dict:
    """Legacy tool call via MCP manager, direct fallbacks."""
    bound = active_backend_operation()
    if bound is not None and isinstance(bound.resource, NativeBackendResource):
        return await _direct_fallback(tool, content, progress_cb=progress_cb) or {"error": f"Native tool '{tool}' unavailable", "exit_code": 1}
    mcp = get_mcp_manager()
    if not mcp:
        if bound is not None:
            raise ResourceIdentityError("Pinned MCP backend is unavailable")
        return await _direct_fallback(tool, content, progress_cb=progress_cb) or {"error": f"MCP manager not available for tool '{tool}'", "exit_code": 1}

    server_id, tool_name = _MCP_TOOL_MAP[tool]
    qualified = f"mcp__{server_id}__{tool_name}"
    args = _build_mcp_args(tool, content)
    result = await mcp.call_tool(qualified, args)

    result = _normalize_mcp_text_error(result)

    if bound is None and isinstance(result, dict) and result.get("exit_code") == 1 and "not connected" in result.get("error", ""):
        fallback = await _direct_fallback(tool, content, progress_cb=progress_cb)
        if fallback:
            return fallback

    return result


_BG_MARKERS = {"#!bg", "#bg", "# bg", "#background", "# background", "@background", "# @background"}


def _split_bg_marker(content: str):
    """(True, command) if first line is bg marker (`#!bg`), else (False, content)."""
    lines = content.split("\n")
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i < len(lines) and lines[i].strip().lower() in _BG_MARKERS:
        del lines[i]
        return True, "\n".join(lines).strip()
    return False, content


_SAFE_SUBPROCESS_VARS = frozenset({
    "PATH", "LANG", "LC_ALL", "LC_CTYPE", "LC_MESSAGES", "TZ",
    "USER", "LOGNAME", "SHELL", "TMPDIR", "TEMP", "TMP",
    "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV",
    "OUTIS_PYTHON_TOOL_SITE_PACKAGES",
    "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT",
    "ALLUSERSPROFILE", "PROGRAMDATA", "COMMONPROGRAMFILES",
    "PROGRAMFILES", "PROGRAMFILES(X86)",
    "XDG_RUNTIME_DIR", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME",
    "LD_LIBRARY_PATH",
})

def _agent_subprocess_env() -> dict:
    base = {
        key: os.environ[key]
        for key in _SAFE_SUBPROCESS_VARS
        if key in os.environ
    }
    base.setdefault("PATH", os.environ.get("PATH") or os.defpath or "/usr/local/bin:/usr/bin:/bin")
    base.setdefault("LANG", "C.UTF-8")
    base.update({"TERM": "xterm-256color", "COLUMNS": "120", "LINES": "40", "HOME": _AGENT_WORKDIR})
    return base


async def _direct_fallback(
    tool: str,
    content: str,
    progress_cb: Optional[Callable[[Dict], Awaitable[None]]] = None,
    session_id: Optional[str] = None,
    owner: Optional[str] = None,
    client_runtime_context: Optional[Dict[str, Any]] = None,
    disabled_tools: Optional[set] = None,
    tool_policy: Optional[ToolPolicy] = None,
) -> Optional[Dict]:
    _subproc_env = _agent_subprocess_env()
    from src.trust.keyvault import bound_values
    from src.sandbox.remote_shell import remote_target
    with bound_values.local_env(tool) if (bound_values.active() is not None and not remote_target()) \
            else contextlib.nullcontext({}) as _bound_env:
        _subproc_env.update(_bound_env)
        return await _direct_fallback_run(tool, content, _subproc_env, progress_cb=progress_cb,
                                          session_id=session_id, owner=owner,
                                          client_runtime_context=client_runtime_context,
                                          disabled_tools=disabled_tools, tool_policy=tool_policy)


async def _direct_fallback_run(tool, content, _subproc_env, *, progress_cb, session_id, owner,
                               client_runtime_context, disabled_tools, tool_policy) -> Optional[Dict]:
    try:
        owned = active_owned_operation()
        if owned is not None:
            owned.validate()
        ctx = {
            "progress_cb": progress_cb,
            "subproc_env": _subproc_env,
            "session_id": session_id,
            "owner": owner,
            "client_runtime_context": client_runtime_context,
            "disabled_tools": frozenset(disabled_tools or ()),
            "tool_policy": tool_policy,
            "request_authority": active_request_authority(),
            "resource_operation": active_resource_operation(),
            "owned_operation": active_owned_operation(),
            "outside_content_seen": run_taint_seen(),
        }

        from src.tools.impl import TOOL_HANDLERS
        if tool in TOOL_HANDLERS:
            return await TOOL_HANDLERS[tool](content, ctx)

    except Exception as e:
        return {"error": f"{tool}: {e}", "exit_code": 1}

    return None


async def _document_tool_dispatch(
    tool: str,
    content: str,
    session_id: Optional[str] = None,
    owner: Optional[str] = None,
    document_id: Optional[str] = None,
    document_version: Optional[int] = None,
    document_digest: Optional[str] = None,
) -> Optional[Dict]:
    """Document tool via TOOL_HANDLERS with right ctx."""
    from src.tools.impl import TOOL_HANDLERS
    owned = active_owned_operation()
    if owned is not None:
        owned.validate()
    ctx = {
        "session_id": session_id,
        "owner": owner,
        "doc_id": document_id,
        "expected_document_version": document_version,
        "expected_document_digest": document_digest,
    }
    if tool in TOOL_HANDLERS:
        return await TOOL_HANDLERS[tool](content, ctx)
    return None


from src.tools.runtime.journal import dispatched, mark_authorized, mark_dispatch, record_action
from src.tools.runtime.authority import (
    MISSING_AUTHORITY, ExactOperation, RequestAuthority, active_request_authority, bind_request_authority,
)
from src.tools.runtime.process_resources import (
    active_process_operation, bind_process_operation, needs_process_binding, resolve_process_operation,
)


# Agent has no browser; user-added browser MCP ``browser_*`` refused.
_BROWSER_UNAVAILABLE = "browser_page_authority_unavailable"


def _browser_unavailable() -> dict:
    return {"error": "The agent has no browser; use web_search or web_fetch for web pages.",
            "exit_code": 1, "failure_kind": _BROWSER_UNAVAILABLE, "executed": False,
            "retryable": False}


@record_action
async def _execute_tool_block_core(
    block: Any,
    session_id: Optional[str] = None,
    disabled_tools: Optional[set] = None,
    owner: Optional[str] = None,
    progress_cb: Optional[Callable[[Dict], Awaitable[None]]] = None,
    workspace: Optional[str] = None,
    tool_policy: Optional[Any] = None,
    security_context: (
        ToolRunSecurityContext
        | _NoToolSecurityContext
        | _MissingToolSecurityContext
    ) = _MISSING_TOOL_SECURITY_CONTEXT,
    exact_approval: Optional[ExactToolApproval] = None,
    active_document_id: Optional[str] = None,
    client_runtime_context: Optional[Dict[str, Any]] = None,
    request_authority=MISSING_AUTHORITY,
) -> Tuple[str, Dict]:
    """Execute one tool block -> (description, result_dict). Binds per-turn workspace."""
    if security_context is _MISSING_TOOL_SECURITY_CONTEXT:
        raise TypeError(
            "execute_tool_block requires security_context; pass a "
            "ToolRunSecurityContext or NO_TOOL_SECURITY_CONTEXT explicitly"
        )
    if (
        not isinstance(security_context, ToolRunSecurityContext)
        and security_context is not NO_TOOL_SECURITY_CONTEXT
    ):
        raise TypeError(
            "security_context must be a ToolRunSecurityContext or "
            "NO_TOOL_SECURITY_CONTEXT"
        )

    if (isinstance(security_context, ToolRunSecurityContext)
            and security_context.delegated_credential):
        if security_context.delegated_blocks(getattr(block, "tool_type", None), getattr(block, "content", None)):
            decision = security_context.decision_for(block.tool_type, block.content)
            return blocked_tool_result(block.tool_type, decision.reason)

    from src.trust.security import plan_mode_refuses_action
    _tool = getattr(block, "tool_type", None)
    if plan_mode_refuses_action(_tool, getattr(block, "content", None), disabled_tools):
        logger.info("Plan mode refused a write action of %s", _tool)
        from src.trust.security import is_ask, plan_mode_refusal
        return f"{_tool}: BLOCKED", {"error": plan_mode_refusal(
            _tool, inherited=False, read_actions=True, ask=is_ask(disabled_tools)), "exit_code": 1, "blocked": True}

    from src.trust.security import mcp_mode_refusal
    _live = active_request_authority() if request_authority is MISSING_AUTHORITY else request_authority
    _mode_ro = mcp_mode_refusal(_tool, set(disabled_tools or ()) | set(getattr(_live, "denied", None) or ()))
    if _mode_ro:
        logger.info("Ask / Plan refused %s", _tool)
        return f"{_tool}: BLOCKED", {"error": _mode_ro, "exit_code": 1, "blocked": True}

    from core import hooks as _hooks
    _ro = next((r for r in _hooks.run("tool.refusal", session_id, _tool, getattr(block, "content", None)) if r), "")
    if _ro:
        logger.info("Change of %s refused: read-only until Start, or outside the helper's part", _tool)
        return f"{_tool}: BLOCKED", {"error": _ro, "exit_code": 1, "blocked": True}

    authority = active_request_authority() if request_authority is MISSING_AUTHORITY else request_authority
    parent = active_request_authority()
    if isinstance(authority, RequestAuthority) and parent is not None and authority is not parent:
        authority = parent.intersect(authority)
    try:
        operation = ExactOperation.normalize(getattr(block, "tool_type", None), getattr(block, "content", None))
        valid = isinstance(authority, RequestAuthority) and authority.bound_to(
            owner=owner, session_id=session_id, workspace=workspace)
        if valid:
            authority = authority.restrict(tool_policy, disabled_tools)
        exact_admission = bool(
            valid and not authority.inherited and not authority.restricted(operation)
            and exact_approval is not None and exact_approval.matches(
                owner=owner, session_id=session_id, workspace=workspace,
                tool_name=getattr(block, "tool_type", None), content=getattr(block, "content", None)))
        admitted = valid and (authority.permits(operation) or exact_admission)
    except (ValueError, TypeError) as error:
        return f"{getattr(block, 'tool_type', '')}: invalid arguments", {
            "error": (f"Tool arguments are not valid JSON: {error}"
                      if isinstance(error, json.JSONDecodeError) else str(error)),
            "exit_code": 1, "blocked": True,
            "failure_kind": "request_authority_denied",
        }
    if not admitted:
        reason = "The exact operation is outside server request authority."
        if not isinstance(authority, RequestAuthority):
            from src.trust.authority_messages import fault_sentence
            reason = "Not run: " + fault_sentence("server_fault")
        elif not valid:
            reason = ("The exact operation is outside server request authority: this call names another chat, "
                      "owner or workspace than the turn was started for. Carry on in this chat's own workspace.")
        if tool_policy and any(tool_policy.blocks(name) for name in email_tool_policy_names(getattr(block, "tool_type", ""))):
            reason = f"Execution of tool '{getattr(block, 'tool_type', '')}' is forbade by the active tool policy."
        elif valid or (isinstance(authority, RequestAuthority) and authority.restricted(operation)):
            from src.tools.runtime.authority import denial_reason
            reason = denial_reason(authority, operation)
        refusal = {"error": reason, "exit_code": 1, "blocked": True, "failure_kind": "request_authority_denied"}
        if not isinstance(authority, RequestAuthority):
            refusal["fault"] = "server_fault"
        if isinstance(authority, RequestAuthority) and authority.restricted(operation):
            refusal["switched_off"] = _user_switched_off(
                email_tool_policy_names(getattr(block, "tool_type", "")), owner)
            refusal["inherited_scope"] = bool(authority.inherited)
            refusal["policy_restricted"] = True  # Refused by a denial, not by a missing grant
        if isinstance(authority, RequestAuthority) and authority.cause_of(operation.tool):
            refusal["denial_cause"] = authority.cause_of(operation.tool)
        return f"{getattr(block, 'tool_type', '')}: BLOCKED", refusal

    from src.tools.turn_contract import active_turn_contract
    contract = active_turn_contract()
    if contract is not None and not contract.admit(getattr(block, "tool_type", "")):
        return f"{getattr(block, 'tool_type', '')}: BLOCKED", {
            "error": contract.mcp_refusal(getattr(block, "tool_type", "")) or "Tool is outside the requested turn capabilities.",
            "exit_code": 1, "failure_kind": "turn_contract_denied",
        }

    transport = operation.transport_tool
    if transport.startswith("mcp__") and transport.rsplit("__", 1)[-1].startswith("browser_"):
        return f"{transport}: UNSUPPORTED", _browser_unavailable()
    try:
        pending = exact_approval.pending if exact_approval is not None else None
        if pending is not None and pending.backend_operation is None:
            raise ResourceIdentityError("Approved action has no sealed backend identity")
        backend_operation = bind_backend_for_operation(
            authority, operation, context=client_runtime_context,
            approved=pending.backend_operation if pending is not None else None,
            exact_admission=exact_admission)
        external_resource_call = isinstance(backend_operation.resource, ExternalResource)
        owned_operation = None
        process_operation = None
        if needs_process_binding(operation, backend_operation.resource):
            if pending is not None and pending.process_operation is None:
                raise ResourceIdentityError("Approved action has no sealed process/job identity")
            process_operation = resolve_process_operation(authority, operation, backend_operation.resource,
                approved=pending.process_operation if pending is not None else None, exact_admission=exact_admission)
        if needs_owned_binding(operation) and not external_resource_call:
            if pending is not None and pending.owned_operation is None:
                if getattr(pending, "binding_identity_kind", ""):
                    from src.tools.runtime.resources import OwnedIdentityError
                    raise OwnedIdentityError(pending.binding_identity_kind, pending.binding_error)
                raise ResourceIdentityError("Approved action has no sealed owned resource identity")
            owned_operation = await asyncio.to_thread(
                admit_owned_operation,
                authority, operation, document_id=active_document_id,
                approved=pending.owned_operation if pending is not None else None,
                exact_admission=exact_admission)
    except (ValueError, TypeError, OSError) as error:
        return f"{transport}: BLOCKED", {
            "error": str(error), "exit_code": 1, "blocked": True,
            "failure_kind": "resource_identity_denied", **identity_fields(error),
            **({"policy": "exact_tool_approval"} if exact_approval is not None else {}),
        }
    resource_operation = None
    if operation.tool in NATIVE_FILESYSTEM_TOOLS and not external_resource_call:
        try:
            roots = authority.resource_roots
            approved_resource = exact_approval.pending.resource_operation if exact_approval is not None else None
            if exact_approval is not None and approved_resource is None:
                raise ValueError("Approved filesystem action has no sealed resource identity")
            if exact_admission and not roots and approved_resource is not None:
                # Exact action uses only roots sealed with proposal; never widened.
                roots = tuple(dict.fromkeys(b.resource.root for b in approved_resource.bindings))
            if any(r.owner and r.owner != authority.owner for r in roots):
                raise ValueError("Filesystem resource owner differs from request authority")
            upload_roots = () if exact_approval is not None else (
                *_chat_upload_read_root(operation, authority.owner), *_private_output_root(operation, authority))
            if upload_roots:
                roots = (*roots, *upload_roots)
            resource_operation = resolve_filesystem_operation(
                operation, roots=roots, workspace=authority.workspace, request_id=authority.request_id,
                home=_authority_home(authority))
            if approved_resource is not None:
                if approved_resource.request_id and approved_resource.request_id != authority.request_id:
                    raise ValueError("Approved resource belongs to another request")
                if replace(resource_operation, request_id=approved_resource.request_id) != approved_resource:
                    raise ValueError("Approved filesystem resource identity changed")
        except (ValueError, TypeError, OSError, RuntimeError) as error:
            return f"{transport}: BLOCKED", {
                "error": str(error), "exit_code": 1, "blocked": True,
                "failure_kind": "resource_identity_denied",
            }

    approval_claimed = False
    if exact_approval is not None:
        if (
            not isinstance(security_context, ToolRunSecurityContext)
            or (
                exact_approval.pending.external_untrusted_context_seen
                and not security_context.external_untrusted_context_seen
            )
        ):
            return (
                f"{getattr(block, 'tool_type', None)}: BLOCKED",
                {
                    "error": "Exact-action approval requires an armed run security context.",
                    "exit_code": 1,
                    "blocked": True,
                    "policy": "exact_tool_approval",
                },
            )
        if (
            exact_approval.pending.tool_name
            in {"edit_document", "suggest_document", "update_document"}
            and (
                not exact_approval.pending.document_id
                or exact_approval.pending.document_version is None
                or not exact_approval.pending.document_digest
            )
        ):
            return (
                f"{getattr(block, 'tool_type', None)}: BLOCKED",
                {
                    "error": (
                        "The approved document action has no sealed target and "
                        "cannot be executed."
                    ),
                    "exit_code": 1,
                    "blocked": True,
                    "policy": "exact_tool_approval",
                },
            )
        sealed_workspace = exact_approval.pending.workspace
        if sealed_workspace and vet_workspace(sealed_workspace) != sealed_workspace:
            return (
                f"{getattr(block, 'tool_type', None)}: BLOCKED",
                {
                    "error": (
                        "The approved workspace is no longer a valid safe "
                        "directory. Review the action again."
                    ),
                    "exit_code": 1,
                    "blocked": True,
                    "policy": "exact_tool_approval",
                },
            )
        approval_claimed = exact_approval.claim(
            owner=owner,
            session_id=session_id,
            tool_name=getattr(block, "tool_type", None),
            content=getattr(block, "content", None),
            workspace=workspace,
        )
        if not approval_claimed:
            return (
                f"{getattr(block, 'tool_type', None)}: BLOCKED",
                {
                    "error": "The exact-action approval did not match this tool request.",
                    "exit_code": 1,
                    "blocked": True,
                    "policy": "exact_tool_approval",
                },
            )

    if isinstance(security_context, ToolRunSecurityContext) and not approval_claimed:
        decision = security_context.decision_for(
            getattr(block, "tool_type", None),
            getattr(block, "content", None),
        )
        if not decision.allowed:
            logger.warning(
                "External-context policy blocked tool=%r",
                getattr(block, "tool_type", None),
            )
            return blocked_tool_result(
                getattr(block, "tool_type", None),
                decision.reason or "Tool blocked by external-context policy.",
            )

    token = _active_workspace.set(workspace or None)
    sec_token = _active_security_context.set(
        security_context if isinstance(security_context, ToolRunSecurityContext) else None)
    approved_token = _exact_approved_tool.set(
        getattr(block, "tool_type", None) if approval_claimed else None)
    try:
        backend_operation.validate(client_runtime_context)
        if process_operation is not None and approval_claimed:
            process_operation = replace(process_operation, exact_approval=exact_approval)
        normalized = resource_operation or owned_operation
        sealed_document = owned_operation or (exact_approval.pending if approval_claimed else None)
        with (bind_request_authority(authority), bind_resource_operation(resource_operation),
              bind_backend_operation(backend_operation), bind_owned_operation(owned_operation),
              bind_process_operation(process_operation)):
            from src.trust.keyvault.bound_values import split_secrets_header as _split_secrets
            _vault_map, _vault_rest = _split_secrets(getattr(block, "tool_type", None), getattr(block, "content", None))
            output = await _execute_tool_block_impl(
                ToolBlock(transport, normalized.execution_input) if normalized is not None
                else (ToolBlock(block.tool_type, _vault_rest) if _vault_map is not None else block),
                session_id=session_id,
                disabled_tools=disabled_tools,
                owner=owner,
                progress_cb=progress_cb,
                tool_policy=tool_policy,
                approved_document_id=sealed_document.document_id if sealed_document is not None else None,
                approved_document_version=sealed_document.document_version if sealed_document is not None else None,
                approved_document_digest=sealed_document.document_digest if sealed_document is not None else None,
                active_document_id=active_document_id,
                client_runtime_context=client_runtime_context,
            )
            output = _tag_own_workspace_read(getattr(block, "tool_type", None),
                                             resource_operation, output,
                                             getattr(block, "content", None))
            output = _tag_shell_spill_read(getattr(block, "tool_type", None), output,
                                           getattr(block, "content", None), owner)
            # Mask bound values before security context, journal, notes.
            from src.trust.keyvault import bound_values
            if bound_values.active_scrubber() is not None:
                output = (bound_values.scrub_result(output[0]), bound_values.scrub_result(output[1]))
        if isinstance(security_context, ToolRunSecurityContext):
            security_context.observe_tool_result(
                getattr(block, "tool_type", None),
                output[1],
                getattr(block, "content", None),
            )
        if str(getattr(block, "tool_type", "") or "").startswith("mcp__"):
            from src.mcp_host.policy import after_call as _mcp_after_call
            _mcp_after_call(security_context if isinstance(security_context, ToolRunSecurityContext) else None,
                            block.tool_type, getattr(block, "content", None), output[1],
                            owner=owner, session_id=session_id)
        try:
            from src.tools.output_spill import mark_result_spills
            mark_result_spills(getattr(block, "tool_type", None), output[1], getattr(block, "content", None))
        except Exception:
            logger.debug("spill trust mark failed", exc_info=True)
        return output
    except ResourceIdentityError as error:
        return f"{transport}: BLOCKED", {
            "error": str(error), "exit_code": 1, "blocked": True,
            "failure_kind": "resource_identity_denied", **identity_fields(error),
        }
    finally:
        _exact_approved_tool.reset(approved_token)
        _active_security_context.reset(sec_token)
        _active_workspace.reset(token)


_CORE_SIGNATURE = inspect.signature(_execute_tool_block_core)


def _project_dir_for_call(block: Any, args: tuple, kwargs: dict) -> Optional[str]:
    """Project folder for call, only if workspace is chat's active project."""
    try:
        bound = inspect.signature(_execute_tool_block_core).bind_partial(block, *args, **kwargs).arguments
    except TypeError:
        return None
    workspace = bound.get("workspace")
    if not workspace:
        return None
    try:
        from src.projects import store as projects
        return projects.bound_project_dir(workspace, bound.get("session_id"), bound.get("owner"))
    except Exception as exc:
        logger.debug("project workspace check failed: %s", exc)
        return None


_INVALID_ARGS_DESC = ": invalid arguments"


def _mark_invalid_input(description: Any, result: Any, args_errors: Any = ()) -> None:
    """Argument check refused before anything ran -> ``invalid_input`` (no failed round): this module's own checks,
    or a handler answering with the tool_args refusal it got (``args_errors``: messages tool_args raised in
    this call). Blocked results stay real failures."""
    from src.constants import TOOL_INVALID_INPUT_KEY
    if not isinstance(result, dict) or not result.get("error") or result.get("blocked"):
        return
    error = str(result.get("error"))
    if (str(description or "").endswith(_INVALID_ARGS_DESC)
            or any(msg and msg in error for msg in args_errors or ())):
        result[TOOL_INVALID_INPUT_KEY] = True


async def execute_tool_block(block: Any, *args, **kwargs) -> Tuple[str, Dict]:
    """Tool call timed on the time ledger (src/models/time_ledger.py)."""
    from src.models import time_ledger
    with time_ledger.span("tool", str(getattr(block, "tool_type", None) or "?")) as info:
        from src.tools.utils import args_errors_seen
        with args_errors_seen() as seen_args_errors:
            description, result = await _execute_tool_block_untimed(block, *args, **kwargs)
        _mark_invalid_input(description, result, seen_args_errors)
        if info and isinstance(result, dict):
            if result.get("blocked"):
                info["outcome"] = "blocked"
            elif result.get("error") or result.get("exit_code") not in (None, 0):
                info["outcome"] = "error"
        return description, result


async def _execute_tool_block_untimed(block: Any, *args, **kwargs) -> Tuple[str, Dict]:
    """Execute tool block; call refused earlier this turn not rerun."""
    from src.agent import refused_calls
    tool = getattr(block, "tool_type", None)
    content = getattr(block, "content", None)
    from src.tools.utils import invalid_args_refusal
    args_error = invalid_args_refusal(content)
    if args_error:
        return f"{tool}: invalid arguments", {"error": f"{tool}: {args_error}", "exit_code": 1}
    vault_bound = None
    vault_approved = False
    from src.trust.keyvault import store as _kv
    if _kv.secrets_of(tool, content) is not None:
        vault_bound, vault_refusal, vault_approved = _vault_values_for_call(block, args, kwargs)
        if vault_refusal:
            return f"{tool}: BLOCKED", {"error": f"{tool}: {vault_refusal}", "exit_code": 1,
                                        "blocked": True, "policy": "vault"}
    elif tool == "manage_vault":
        vault_refusal = _vault_show_refusal(block, args, kwargs)
        if vault_refusal:
            return f"{tool}: BLOCKED", {"error": f"{tool}: {vault_refusal}", "exit_code": 1,
                                        "blocked": True, "policy": "vault"}
    repeated = refused_calls.repeated_result(tool, content)
    if repeated is not None:
        return repeated
    from src.trust.keyvault import bound_values as _bv
    scrub_items = _vault_session_items(block, args, kwargs)
    if vault_bound is not None:
        if isinstance(vault_bound, _kv.HttpBinding):
            _vault_ctx = _kv.bind_http(vault_bound)
            scrub_items = tuple(scrub_items) + tuple(vault_bound.items())
        else:
            _vault_ctx = _bv.bind(vault_bound)
        with _bv.scrub_also(scrub_items), _vault_ctx:
            try:
                description, result = await _execute_tool_block_scrubbed(block, tool, content, args, kwargs)
            except BaseException:
                _vault_record_use(block, args, kwargs, vault_bound, ran=True, approved=vault_approved)
                raise
        ran = _vault_call_ran(description, result)
        _vault_record_use(block, args, kwargs, vault_bound, ran=ran, approved=vault_approved,
                          why=None if ran else (result.get("failure_kind") or result.get("policy")
                                                or result.get("error")) if isinstance(result, dict) else None)
        _vault_note_masked(block, args, kwargs, scrub_items, description, result)
        await _knowledge_arg_use(tool, content)
        return description, result
    with _bv.scrub_also(scrub_items):
        description, result = await _execute_tool_block_scrubbed(block, tool, content, args, kwargs)
    _vault_note_masked(block, args, kwargs, scrub_items, description, result)
    await _knowledge_arg_use(tool, content)
    return description, result


async def _knowledge_arg_use(tool: Any, content: Any) -> None:
    """Call arguments carrying a shown knowledge handle count as used (src/vault/uses.py)."""
    try:
        from src.vault import uses as knowledge_uses
        await asyncio.to_thread(knowledge_uses.on_tool_call, tool, content)
    except Exception:
        logger.debug("knowledge arg use not recorded", exc_info=True)


def _vault_note_masked(block: Any, args: tuple, kwargs: dict, scrub_items: Any,
                       description: Any, result: Any) -> None:
    """Owner entry masked here joins chat ``used_in`` (rotate keeps masking)."""
    labels = {str(label) for label, _v in (scrub_items or ())}
    if not labels:
        return
    try:
        from src.trust.keyvault.bound_values import _mask
        text = f"{description}\n{result}"
        hits = [label for label in labels if _mask(label) in text]
        if not hits:
            return
        bound = _CORE_SIGNATURE.bind_partial(block, *args, **kwargs).arguments
        if bound.get("session_id"):
            from src.trust.keyvault import store as keyvault
            keyvault.mark_masked_in(bound.get("owner"), bound.get("session_id"), hits)
    except Exception as exc:  # never fails call
        logger.warning("Vault: masked entries not noted (%s)", type(exc).__name__)


def _vault_call_ran(description: Any, result: Any) -> bool:
    """False if core refused before running."""
    if any(mark in str(description or "") for mark in ("BLOCKED", "UNSUPPORTED", "invalid arguments")):
        return False
    # ``not_launched``: shell refusals before process start.
    if isinstance(result, dict) and (result.get("blocked") or result.get("not_launched")
                                     or str(result.get("failure_kind") or "").endswith("_denied")):
        return False
    return True


def _vault_session_items(block: Any, args: tuple, kwargs: dict):
    """(label, value) Vault entries to mask; None for manage_vault."""
    tool = getattr(block, "tool_type", None)
    if tool == "manage_vault":
        return ()
    try:
        bound = _CORE_SIGNATURE.bind_partial(block, *args, **kwargs).arguments
    except TypeError:
        return ()
    try:
        from src.trust.keyvault import store as keyvault
        items = keyvault.session_scrub_items(bound.get("owner"), bound.get("session_id")) \
            if bound.get("session_id") else ()
        if tool in keyvault.OWNER_SCRUB_TOOLS:
            items = tuple(dict.fromkeys(tuple(items) + keyvault.owner_scrub_items(bound.get("owner"))))
        return items
    except Exception as exc:  # unreadable Vault never blocks tools
        logger.warning("Vault: earlier values of this chat could not be loaded (%s)", type(exc).__name__)
        return ()


def _vault_record_use(block: Any, args: tuple, kwargs: dict, vault_bound: Any, *, ran: bool,
                      approved: bool, why: Any = None) -> None:
    from src.trust.keyvault import store as keyvault
    bound, _ = _vault_call_arguments(block, args, kwargs)
    if bound is None:
        return
    try:
        reviewed = keyvault.reviewer_cleared(bound.get("security_context"), getattr(block, "tool_type", None),
                                             getattr(block, "content", None))
        keyvault.record_use(owner=bound.get("owner"), tool=getattr(block, "tool_type", None),
                            content=getattr(block, "content", None), approved=approved,
                            session_id=bound.get("session_id"), ran=ran, why=why, bound=vault_bound,
                            reviewed=reviewed)
    except Exception as exc:
        logger.warning("Vault: use not recorded (%s)", type(exc).__name__)


def _vault_call_arguments(block: Any, args: tuple, kwargs: dict):
    """(bound core args, exactly approved) or (None, False)."""
    try:
        bound = _CORE_SIGNATURE.bind_partial(block, *args, **kwargs).arguments
    except TypeError:
        return None, False
    approval = bound.get("exact_approval")
    approved = bool(approval is not None and approval.matches(
        owner=bound.get("owner"), session_id=bound.get("session_id"),
        tool_name=getattr(block, "tool_type", None), content=getattr(block, "content", None),
        workspace=bound.get("workspace")))
    return bound, approved


def _vault_show_refusal(block: Any, args: tuple, kwargs: dict) -> Optional[str]:
    """Recheck held agent-may-read show."""
    from src.trust.keyvault import store as keyvault
    bound, approved = _vault_call_arguments(block, args, kwargs)
    if bound is None:
        return "the call's arguments could not be read."
    return keyvault.show_refusal(owner=bound.get("owner"), content=getattr(block, "content", None),
                                 security_context=bound.get("security_context"), approved=approved)


def _vault_values_for_call(block: Any, args: tuple, kwargs: dict):
    """(BoundValues, refusal, exactly approved) for Vault call."""
    from src.trust.keyvault import store as keyvault
    bound, approved = _vault_call_arguments(block, args, kwargs)
    if bound is None:
        return None, "the call's arguments could not be read.", False
    tool = getattr(block, "tool_type", None)
    content = getattr(block, "content", None)
    values, refusal = keyvault.prepare_use(owner=bound.get("owner"), tool=tool, content=content,
                                           security_context=bound.get("security_context"), approved=approved,
                                           session_id=bound.get("session_id"))
    return values, refusal, approved


def _user_switched_off(names, owner) -> bool:
    """One of ``names`` off by user-changeable switch."""
    try:
        from src.trust.security import run_denied_tools
        return not set(names or ()).isdisjoint(run_denied_tools(owner))
    except Exception:  # noqa: BLE001
        logger.debug("switch lookup failed", exc_info=True)
        return True


async def _execute_tool_block_scrubbed(block: Any, tool: Any, content: Any, args: tuple,
                                       kwargs: dict) -> Tuple[str, Dict]:
    from src.agent import refused_calls
    project_token = _active_project_dir.set(_project_dir_for_call(block, args, kwargs))
    # Bound values never in returns or streams.
    from src.trust.keyvault import bound_values
    _scrubbing = bound_values.active_scrubber() is not None
    if _scrubbing and kwargs.get("progress_cb") is not None:
        kwargs = {**kwargs, "progress_cb": bound_values.scrubbing_progress_cb(kwargs["progress_cb"])}
    replacement = None
    try:
        description, result = await _execute_tool_block_core(block, *args, **kwargs)
    except Exception as exc:
        replacement = bound_values.scrub_exception(exc) if _scrubbing else None
        if replacement is None:
            raise
    finally:
        _active_project_dir.reset(project_token)
    if replacement is not None:
        raise replacement
    if _scrubbing:
        description, result = bound_values.scrub_result(description), bound_values.scrub_result(result)
    # Refusal code -> readable message.
    from src.trust.authority_messages import explain as _explain_refusal
    result = _explain_refusal(tool, result)
    refused_calls.record(tool, content, result)
    if isinstance(result, dict):
        result = apply_result_recovery(str(tool or ""), str(content or ""), result)
        try:
            from src.sandbox.outside_run import outside_path_hint
            _hint = outside_path_hint(tool, content, result, workspace=str(kwargs.get("workspace") or ""))
            if _hint:
                result = _append_result_note(result, _hint)
        except Exception:
            logger.debug("outside-sandbox hint failed", exc_info=True)
        from src.tools.detail import with_usage_on_argument_error
        result = with_usage_on_argument_error(str(tool or ""), str(description or ""), result)
    return description, result


_RESULT_TEXT_KEYS = ("stdout", "output", "response", "results", "stderr", "error")
_MASKED_SHELL_FAILURE_RE = re.compile(
    r"(?im)^.*\b(?:no such file or directory|cannot access|cannot stat|"
    r"not a directory|permission denied)\b.*$"
)
_SHELL_COMMAND_NOT_FOUND_RE = re.compile(
    r"(?:^|\n)(?:bash: line \d+: )?([A-Za-z_][\w.-]*): command not found\b"
)
_EMPTY_EMAIL_SEARCH_RE = re.compile(r"\s*No emails matched [^\n]+\.?\s*", re.IGNORECASE)


def _result_text(result: Dict) -> str:
    return "\n".join(str(result.get(key) or "") for key in _RESULT_TEXT_KEYS if result.get(key))


def _append_result_note(result: Dict, note: str) -> Dict:
    """Add harness note to model-visible field."""
    out = dict(result)
    for key in ("stdout", "output", "response", "results"):
        if key in out:
            out[key] = f"{out.get(key) or ''}\n\n[Recovery] {note}".lstrip()
            return out
    out["error"] = f"{out.get('error') or ''}\n[Recovery] {note}".lstrip()
    return out


def masked_shell_pipeline_failure(result: Dict) -> str:
    """Filesystem error hidden by zero pipeline exit (``ls missing | head``)."""
    if result.get("error") or result.get("exit_code") not in (None, 0):
        return ""
    diagnostics = str(result.get("stderr") or result.get("output") or "").strip()
    match = _MASKED_SHELL_FAILURE_RE.search(diagnostics) if diagnostics else None
    return match.group(0).strip()[:300] if match else ""


def shell_native_tool_misuse(output: str, offered: Optional[set]) -> str:
    """Offered native tool run as shell binary."""
    if not offered:
        return ""
    for match in _SHELL_COMMAND_NOT_FOUND_RE.finditer(str(output or "")):
        if match.group(1) in offered:
            return match.group(1)
    return ""


def apply_result_recovery(tool: str, content: str, result: Dict) -> Dict:
    """Misleading result -> explicit next step."""
    if tool == "bash":
        masked = masked_shell_pipeline_failure(result)
        if masked:
            from src.tools import outcome as _outcome
            out = _outcome.set_outcome(dict(result), "partial", "a pipeline stage failed")
            return _outcome.add_note(out, "lost", f"{masked}. Check the path or command; the output may be incomplete.")
        misused = shell_native_tool_misuse(_result_text(result), _offered_tool_names())
        if misused:
            note = (f"{misused} is an offered native tool, not a shell command. Call "
                    f"{misused} directly with its schema; do not invoke it inside bash.")
            return _append_result_note(result, note)
        return result
    if tool.endswith("search_emails") and result.get("exit_code") in (None, 0) and not result.get("error"):
        text = str(result.get("stdout") or result.get("output") or result.get("response") or "")
        if _EMPTY_EMAIL_SEARCH_RE.fullmatch(text):
            note = ("No candidates is not proof the email is absent. Try a shorter query with one "
                    "or two distinctive keywords, keeping any account, folder, date and sender "
                    "constraints; do not repeat the same query. After two misses, say what was "
                    "searched and ask for a narrowing detail.")
            return _append_result_note(result, note)
    return result


execute_tool_block.__signature__ = inspect.signature(_execute_tool_block_core)


def _mcp_disabled_map() -> Dict[str, set]:
    """per-server disabled MCP tools."""
    out: Dict[str, set] = {}
    try:
        from core.database import McpServer, SessionLocal
        with SessionLocal() as db:
            for srv in db.query(McpServer).all():
                if srv.disabled_tools:
                    try:
                        names = json.loads(srv.disabled_tools)
                    except (TypeError, ValueError):
                        continue
                    if isinstance(names, list) and names:
                        out[str(srv.id)] = {str(n) for n in names}
    except Exception:
        logger.debug("MCP disabled map unavailable", exc_info=True)
    return out


def _offered_tool_names() -> Optional[set]:
    """Tools offered this turn/run, or None if unknown."""
    try:
        from src.tools.turn_contract import active_turn_contract
        contract = active_turn_contract()
        if contract is not None:
            return set(contract.offered)
    except Exception:
        pass
    try:
        from src.automations.scheduler import current_automation_run
        run = current_automation_run() or {}
        if run.get("exact_tools") is not None:
            return {str(t) for t in run["exact_tools"]}
    except Exception:
        pass
    return None


def _mcp_split(name: str) -> Tuple[str, str]:
    """("mcp__<server>__", tool part) for MCP name, else ("", name)."""
    if name.startswith("mcp__") and name.count("__") >= 2:
        head, _, tail = name.rpartition("__")
        return head + "__", tail
    return "", name


def _unknown_tool_error(tool: str, dynamic_handlers: Any, disabled_tools: Optional[set] = None) -> str:
    """"Unknown tool: X" + did-you-mean hint; never disabled tools."""
    import difflib

    message = f"Unknown tool: {tool}"
    if not isinstance(tool, str) or not tool:
        return message
    from src.constants import TOOL_RETIRED
    if tool in TOOL_RETIRED:
        return TOOL_RETIRED[tool]
    candidates = set(dynamic_handlers or ())
    try:
        from src.tools.index import BUILTIN_TOOL_DESCRIPTIONS
        candidates.update(BUILTIN_TOOL_DESCRIPTIONS)
    except Exception:
        pass
    mcp = get_mcp_manager()
    if mcp:
        try:
            candidates.update(
                t["qualified_name"] for t in mcp.get_all_tools(_mcp_disabled_map())
                if t.get("qualified_name") and not t.get("is_disabled")
            )
        except Exception:
            pass
    candidates = {c for c in candidates if isinstance(c, str)} - set(disabled_tools or ()) - {tool}
    offered = _offered_tool_names()
    if offered is not None:
        candidates &= offered
    prefix, part = _mcp_split(tool)
    if prefix:
        pool = {_mcp_split(c)[1]: c for c in candidates if c.startswith(prefix)}
    else:
        pool = {c: c for c in candidates if not _mcp_split(c)[0]}
        for c in candidates:
            server, bare = _mcp_split(c)
            if server:
                pool.setdefault(bare, c)
    close = difflib.get_close_matches(part, sorted(pool), n=2, cutoff=UNKNOWN_TOOL_SUGGEST_CUTOFF)
    close = [pool[c] for c in close if pool[c] != tool]
    if close:
        message += f" - did you mean: {', '.join(close)}?"
    return message


async def _execute_tool_block_impl(
    block: Any,
    session_id: Optional[str] = None,
    disabled_tools: Optional[set] = None,
    owner: Optional[str] = None,
    progress_cb: Optional[Callable[[Dict], Awaitable[None]]] = None,
    tool_policy: Optional[Any] = None,
    approved_document_id: Optional[str] = None,
    approved_document_version: Optional[int] = None,
    approved_document_digest: Optional[str] = None,
    active_document_id: Optional[str] = None,
    client_runtime_context: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Dict]:
    """Execute one tool block -> (description, result_dict). `progress_cb`: bash/python only."""
    from src.tools.impl.search import do_search_chats
    from src.tools.impl.system import do_manage_skills, do_api_call, do_app_api
    from src.tools.impl.automation_tools import TOOL_HANDLERS as _AUTOMATION_TOOL_HANDLERS
    from src.tools.impl.wiki import TOOL_HANDLERS as _WIKI_TOOL_HANDLERS
    from src.tools.impl.task_tools import TOOL_HANDLERS as _TASK_TOOL_HANDLERS
    from src.tools.impl.image import do_edit_image
    from src.tools.impl.research import do_trigger_research, do_manage_research
    from src.tools.impl.entities import do_resolve_entity, do_entity_tool

    # Circular import workaround.
    try:
        agent_tools_mod = __import__("src.tools.impl", fromlist=["TOOL_HANDLERS"])
        dynamic_handlers = getattr(agent_tools_mod, "TOOL_HANDLERS", {})
    except ImportError:
        dynamic_handlers = {}

    tool = block.tool_type
    content = block.content

    policy_names = email_tool_policy_names(tool)

    if tool in ("python", "json", "xml") and content.strip().startswith("{") and content.strip().endswith("}"):
        try:
            parsed = json.loads(content.strip())
            if isinstance(parsed, dict):
                desc = f"{tool}: misformatted tool call"
                result = {
                    "error": (
                        f"You wrote a JSON object inside a ```{tool}``` block, but that's not a tool call.\n"
                        "To call a tool, use the tool name as the fence tag, e.g.\n"
                        "```resolve_entity\n"
                        "{\"name\": \"...\"}\n"
                        "```\n"
                        "or\n"
                        "```send_email\n"
                        "{\"to\": \"...\", \"subject\": \"...\", \"body\": \"...\"}\n"
                        "```"
                    ),
                    "exit_code": 1,
                }
                return desc, result
        except (ValueError, TypeError):
            pass

    from src.tools.turn_contract import active_turn_contract
    contract = active_turn_contract()
    if contract is not None and not contract.admit(tool):
        return f"{tool}: BLOCKED", {
            "error": f"Tool '{tool}' is outside the requested turn capabilities.",
            "exit_code": 1,
            "failure_kind": "turn_contract_denied",
        }
    # Turn contract narrows offer; never overrides execution restrictions.
    if (
        disabled_tools
        and not policy_names.isdisjoint(disabled_tools)
    ):
        desc = f"{tool}: BLOCKED"
        from src.tools.runtime.authority import active_request_authority as _active_auth, cause_sentence
        _auth = _active_auth()
        _known = cause_sentence(tool, _auth) if _auth is not None else ""
        result = {"error": _known or f"Tool '{tool}' is off for this turn.", "exit_code": 1, "blocked": True,
                  "failure_kind": "policy_denied",
                  "switched_off": _user_switched_off(policy_names, owner)}
        if _known:
            result["denial_cause"] = _auth.cause_of(tool)
        logger.info(f"Tool blocked by user: {tool}")
        return desc, result

    if (
        tool_policy
        and any(tool_policy.blocks(name) for name in policy_names)
    ):
        desc = f"{tool}: BLOCKED"
        result = {
            "error": f"Execution of tool '{tool}' is forbade by the active guide-only policy.",
            "exit_code": 1,
        }
        logger.warning("Tool policy blocked tool=%s", tool)
        return desc, result

    if tool in _ADMIN_TOOLS and not owner_is_admin_or_single_user(owner):
        desc = f"{tool}: BLOCKED"
        result = {"error": f"Tool '{tool}' requires an admin user.", "exit_code": 1}
        logger.warning("Admin tool blocked for non-admin owner=%r tool=%s", owner, tool)
        return desc, result

    execution_bridge = get_active_execution_bridge()
    backend = active_backend_operation()
    if backend is not None:
        backend.validate(client_runtime_context)
    owned = active_owned_operation()
    if owned is not None:
        owned.validate()
    bridge_owns_tool = (
        execution_bridge is not None
        and tool in execution_bridge.supported_tools
        and active_resource_operation() is None
        and (backend is None or backend.resource.namespace == "execution_bridge")
    )
    if backend is not None and backend.resource.namespace == "execution_bridge" and not bridge_owns_tool:
        raise ResourceIdentityError("Pinned external execution bridge is unavailable")

    # Bridge is own authority; user/guide/admin gates still win.
    if (
        is_public_blocked_tool(tool)
        and not owner_is_admin_or_single_user(owner)
        and not bridge_owns_tool
    ):
        desc = f"{tool}: BLOCKED"
        result = {
            "error": (
                f"Tool '{tool}' is restricted to admin users on this deployment. "
                "Ask an admin to perform this action or grant the needed permission."
            ),
            "exit_code": 1,
        }
        logger.warning("Public tool policy blocked owner=%r tool=%s", owner, tool)
        return desc, result

    if tool == "write_file":
        rejected = _text_write_to_binary_artifact_result(content)
        if rejected is not None:
            return rejected

    from src.sandbox import outside_run as _outside_run
    _run_scope, _outside_script = _outside_run.split_run_scope(tool, content)
    if _run_scope is not None:
        if bridge_owns_tool or backend is None or not isinstance(backend.resource, NativeBackendResource):
            return _outside_run.blocked_result(tool, "run_scope is not available through this client bridge.")
        _why = _outside_run.refusal(_active_security_context.get(), tool, _run_scope, _outside_script)
        if _why:
            return _outside_run.blocked_result(tool, _why)
        if _outside_run.approved_tool() != tool and not _outside_run.call_approved(
                _active_security_context.get(), tool, content):
            return _outside_run.blocked_result(
                tool, "a run outside the sandbox needs the user's approval of this exact call; not run.")

    mark_authorized()
    if bridge_owns_tool:
        if tool == "write_file":
            from src.tools.impl.filesystem_tools import _parse_write_intent, _unwrap_fenced_source_body
            try:
                path, body, section, explicit_clear = _parse_write_intent(content)
                if not path or path.endswith(("/", "\\")) or "\n" in path or "\r" in path:
                    raise ValueError("write_file: valid file path required")
                body = _unwrap_fenced_source_body(body, path)
                if not section or (not body.strip() and not explicit_clear):
                    raise ValueError("write_file: bridge cannot safely enforce implicit empty content; use explicit JSON string content")
            except ValueError as error:
                return "write_file: invalid arguments", {"error": str(error), "exit_code": 1}
        try:
            return await dispatched(execution_bridge.route_tool(
                tool,
                content,
                session_id,
                client_runtime_context,
            ))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                "Scoped execution bridge %s failed for tool=%s: %s: %s",
                execution_bridge.name,
                tool,
                type(exc).__name__,
                exc,
            )
            return (
                f"{tool}: external execution failed",
                {
                    "error": f"{tool}: external execution failed: {type(exc).__name__}: {exc}",
                    "exit_code": 1,
                    "execution_bridge": execution_bridge.name,
                },
            )

    if (active_resource_operation() is None and (backend is None or backend.resource.namespace == "client_bridge") and tool in _ROUTED_BRIDGE_TOOLS
            and _client_bridge(client_runtime_context) is not None):
        return await dispatched(_route_tool_via_bridge(tool, content, session_id, client_runtime_context))

    if tool == "bash" and session_id and (backend is None or isinstance(backend.resource, NativeBackendResource)):
        _is_bg, _bg_cmd = _split_bg_marker(content)
        if _is_bg and _bg_cmd:
            from src.trust.keyvault import bound_values
            if bound_values.active() is not None:
                # Detached job never gets bound vault values.
                return "bash (background): BLOCKED", {
                    "error": "bash: secrets can't be used in a #!bg job; run it in the foreground",
                    "exit_code": 1, "blocked": True}
            from src.sandbox import bg_jobs
            mark_dispatch()
            from src.sandbox import containment
            try:
                rec = bg_jobs.launch(_bg_cmd, session_id=session_id, cwd=agent_cwd(), env=_agent_subprocess_env())
            except containment.ContainmentUnavailable as exc:
                return "bash (background): containment unavailable", containment.unavailable_tool_result(exc, tool="bash")
            short = _bg_cmd.strip().split(chr(10))[0][:80]
            desc = f"bash (background): {short}"
            result = {
                "output": (
                    f"Started background job `{rec['id']}`. It is running detached; "
                    f"do NOT wait for it or poll it. You will be automatically re-invoked "
                    f"with its captured output and any capture limit when it finishes. Continue with other work, or "
                    f"end your turn now and resume when the result arrives. If the user "
                    f"later asks to check progress or stop it, call the manage_bg_jobs "
                    f"tool yourself (output or kill); do not tell them to run a tool "
                    f"command, and do not surface raw tool syntax in your reply."
                ),
                "exit_code": 0,
                "bg_job_id": rec["id"],
                "containment": rec.get("containment"),
            }
            logger.info(f"Tool executed: {desc} -> bg job {rec['id']}")
            return desc, result

    if tool == "generate_image":
        from src.agent.ai_interaction import do_generate_image
        desc = "generate_image"
        result = await dispatched(do_generate_image(content, session_id=session_id, owner=owner))
    elif (tool in NATIVE_FILESYSTEM_TOOLS
          and (active_resource_operation() is not None or tool != "apply_patch"
               or not _tui_host_bridge_patch_url(client_runtime_context))):
        if active_resource_operation() is None:
            return f"{tool}: BLOCKED", {
                "error": "Native filesystem dispatch has no bound resource operation",
                "exit_code": 1, "blocked": True, "failure_kind": "resource_identity_denied",
            }
        # Backend pinned; MCP availability can't redirect native resource.
        original = active_resource_operation().operation.input
        desc = f"{tool}: {original.split(chr(10))[0][:80]}"
        result = await dispatched(_direct_fallback(tool, content, owner=owner, session_id=session_id)) \
            or {"error": f"{tool}: execution failed", "exit_code": 1}
        if tool == "edit_file":
            desc = result.get("output") or result.get("error") or "edit_file"
    elif tool in {"bash", "python"} and backend is not None and isinstance(backend.resource, NativeBackendResource):
        if _run_scope is not None:
            # Approved above; Outis container or host, never sandbox.
            first_line = _outside_script.split(chr(10))[0][:80]
            desc = f"{tool} ({_run_scope}): {first_line}"
            logger.warning("Outside-sandbox run approved: tool=%s scope=%s owner=%s session=%s",
                           tool, _run_scope, owner or "", session_id or "")
            result = await dispatched(_outside_run.execute(
                tool, _run_scope, _outside_script, cwd=agent_cwd(), env=_agent_subprocess_env()))
        else:
            first_line = content.split(chr(10))[0][:80]
            desc = f"{tool}: {first_line}"
            result = await dispatched(_direct_fallback(tool, content, progress_cb=progress_cb,
                owner=owner, session_id=session_id, client_runtime_context=client_runtime_context)) \
                or {"error": f"{tool}: execution failed", "exit_code": 1}
    elif tool == "web_fetch" and _web_fetch_saves(content):
        desc = f"{tool}: {_web_fetch_saves(content)}"
        result = await dispatched(_direct_fallback(tool, content, owner=owner, session_id=session_id)) \
            or {"error": f"{tool}: execution failed", "exit_code": 1}
    elif tool in _MCP_TOOL_MAP:
        first_line = content.split(chr(10))[0][:80]
        desc = f"{tool}: {first_line}"
        result = await dispatched(_call_mcp_tool(tool, content, progress_cb=progress_cb))
    elif tool in ("grep", "glob", "ls", "get_workspace", "host_shell"):
        first_line = content.split(chr(10))[0][:80]
        desc = f"{tool}: {first_line}"
        result = await dispatched(_direct_fallback(
            tool,
            content,
            progress_cb=progress_cb,
            owner=owner,
            client_runtime_context=client_runtime_context,
        )) \
            or {"error": f"{tool}: execution failed", "exit_code": 1}
    elif tool == "apply_patch" and _tui_host_bridge_patch_url(client_runtime_context):
        first_line = content.split(chr(10))[0][:80]
        desc = f"{tool}: {first_line}" if first_line else tool
        result = await dispatched(_apply_patch_via_tui_host_bridge(content, client_runtime_context))
    elif tool == "apply_patch":
        first_line = content.split(chr(10))[0][:80]
        desc = f"{tool}: {first_line}" if first_line else tool
        result = await dispatched(_direct_fallback(tool, content, session_id=session_id, owner=owner)) \
            or {"error": f"{tool}: execution failed", "exit_code": 1}
    elif tool == "manage_bg_jobs":
        desc = f"manage_bg_jobs: {content.split(chr(10))[0][:80]}"
        result = await dispatched(_direct_fallback(tool, content, session_id=session_id, owner=owner)) \
            or {"error": "manage_bg_jobs: execution failed", "exit_code": 1}
    elif tool in ("create_document", "update_document", "edit_document",
                  "suggest_document", "manage_documents"):
        desc = f"{tool}: {content.split(chr(10))[0][:80]}"
        result = await dispatched(_document_tool_dispatch(
            tool,
            content,
            session_id,
            owner,
            document_id=approved_document_id or active_document_id,
            document_version=approved_document_version,
            document_digest=approved_document_digest,
        )) \
            or {"error": f"{tool}: execution failed", "exit_code": 1}
        if tool in ("edit_document", "suggest_document") and "title" in (result or {}):
            desc = f"{tool}: {result.get('title', '')}"
    elif tool == "search_chats":
        query = content.split("\n")[0].strip()
        desc = f"search_chats: {query[:80]}"
        _scope = None
        _limit: Optional[int] = 0
        for _line in content.split("\n")[1:]:
            if _line.strip().lower().startswith("scope:"):
                _scope = _line.split(":", 1)[1].strip() or None
            elif _line.strip().lower().startswith("limit:"):
                try:
                    _limit = max(0, int(_line.split(":", 1)[1].strip()))
                except ValueError:
                    _limit = 0
                _limit = _limit or None
        result = await dispatched(do_search_chats(query, limit=_limit, owner=owner, scope=_scope,
                                                  current_session_id=session_id))
    elif tool == "read_chat":
        from src.tools.impl.search import do_read_chat
        desc = f"read_chat: {content.splitlines()[0][:80] if content.strip() else ''}"
        result = await dispatched(do_read_chat(content, owner=owner, current_session_id=session_id))
    elif tool == "chat_with_model":
        first_line = content.split(chr(10))[0].strip()[:60]
        desc = f"{tool}: {first_line}" if first_line else tool
        result = await dispatched(_document_tool_dispatch(tool, content, session_id, owner)) \
            or {"error": f"{tool}: execution failed", "exit_code": 1}
    elif tool in ("create_session", "list_sessions", "send_to_session", "manage_session"):
        first_line = content.split(chr(10))[0].strip()[:60]
        desc = f"{tool}: {first_line}" if first_line else tool
        result = await dispatched(_document_tool_dispatch(tool, content, session_id, owner)) \
            or {"error": f"{tool}: execution failed", "exit_code": 1}
    elif tool in ("manage_memory", "ui_control"):
        from src.agent.ai_interaction import dispatch_ai_tool
        desc, result = await dispatched(dispatch_ai_tool(tool, content, session_id, owner=owner))
    elif tool in _AUTOMATION_TOOL_HANDLERS:
        desc = tool
        result = await dispatched(_AUTOMATION_TOOL_HANDLERS[tool](content, owner=owner, session_id=session_id))
    elif tool == "manage_skills":
        desc = "manage_skills"
        result = await dispatched(do_manage_skills(content, owner=owner))
    elif tool == "api_call":
        first_line = content.split("\n")[0].strip()[:60]
        desc = f"api_call: {first_line}"
        result = await dispatched(do_api_call(content, owner=owner))
    elif tool in ("manage_models", "manage_mcp", "manage_webhooks", "manage_tokens", "manage_settings"):
        desc = tool
        result = await dispatched(_direct_fallback(tool, content, owner=owner)) \
            or {"error": f"{tool}: execution failed", "exit_code": 1}
    elif tool in _WIKI_TOOL_HANDLERS:
        desc = tool
        result = await dispatched(_WIKI_TOOL_HANDLERS[tool](content, owner=owner, session_id=session_id))
    elif tool in _TASK_TOOL_HANDLERS:
        desc = tool
        approved = (tool, str(content or "").strip()) in getattr(_active_security_context.get(), "user_approved", ())
        result = await dispatched(_TASK_TOOL_HANDLERS[tool](content, owner=owner, confirmed=approved))
    elif tool == "delegate_task":
        from src.tools.impl.delegate import do_delegate_task
        desc = "delegate_task"
        result = await dispatched(do_delegate_task(
            content, owner=owner, session_id=session_id, progress_cb=progress_cb))
    elif tool == "schedule_wakeup":
        from src.tools.impl.wakeup import do_schedule_wakeup
        desc = "schedule_wakeup"
        result = await dispatched(do_schedule_wakeup(content, owner=owner, session_id=session_id))
    elif tool == "text_to_speech":
        from src.tools.impl.tts import do_text_to_speech
        desc = "text_to_speech"
        result = await dispatched(do_text_to_speech(content, owner=owner, session_id=session_id))
    elif tool == "app_api":
        desc = "app_api"
        result = await dispatched(do_app_api(content, owner=owner))
    elif tool == "edit_image":
        desc = "edit_image"
        result = await dispatched(do_edit_image(content, owner=owner))
    elif tool == "manage_gallery":
        from src.tools.impl.gallery import do_manage_gallery
        desc = "manage_gallery"
        result = await dispatched(do_manage_gallery(content, owner=owner))
    elif tool in VIDEO_TOOLS:
        from src.tools.impl.video import TOOLS as _VIDEO_TOOL_FNS
        desc = tool
        result = await dispatched(_VIDEO_TOOL_FNS[tool](content, owner=owner, session_id=session_id))
    elif tool == "manage_storyboard":
        from src.tools.impl.storyboard import do_manage_storyboard
        desc = "manage_storyboard"
        result = await dispatched(do_manage_storyboard(content, owner=owner, session_id=session_id))
    elif tool in ("make_graphic", "draw_custom", "animate_puppets", "find_visual"):
        from src.tools.impl import visual_tools as VTO
        desc = tool
        entry = {"make_graphic": VTO.do_make_graphic, "draw_custom": VTO.do_draw_custom,
                 "animate_puppets": VTO.do_animate_puppets, "find_visual": VTO.do_find_visual}[tool]
        result = await dispatched(entry(content, owner=owner, session_id=session_id))
    elif tool == "install_packages":
        from src.sandbox.python_packages import agent_action
        from src.tools.utils import tool_args
        desc = "install_packages"
        try:
            _pkg_args = tool_args(content)
        except ValueError as exc:
            result = {"error": f"install_packages: {exc}", "exit_code": 1}
        else:
            result = await dispatched(agent_action(_pkg_args, owner))
    elif tool == "time_calc":
        from src.tools.impl.time_calc import do_time_calc
        desc = "time_calc"
        result = await dispatched(do_time_calc(content, owner=owner))
    elif tool == "edit_file":
        result = await dispatched(_direct_fallback(tool, content)) or {"error": "edit failed", "exit_code": 1}
        desc = result.get("output") or result.get("error") or "edit_file"
    elif tool == "trigger_research":
        desc = "trigger_research"
        result = await dispatched(do_trigger_research(content, owner=owner, chat_session_id=session_id))
    elif tool == "manage_research":
        desc = "manage_research"
        result = await dispatched(do_manage_research(content, owner=owner, session_id=session_id))
    elif tool == "manage_vault":
        from src.trust.keyvault.store import do_manage_vault
        desc = "manage_vault"
        result = await dispatched(asyncio.to_thread(do_manage_vault, content, owner, session_id))
        _stored = (result.get("vault_proposal") or {}).get("stored") if isinstance(result, dict) else None
        if _stored:
            from src.trust.keyvault.proposals import note_stored
            note_stored(owner, session_id, _stored)
    elif tool == "manage_review":
        from src.tools.impl.review import do_manage_review
        desc = "manage_review"
        result = await dispatched(do_manage_review(content, owner=owner, session_id=session_id))
    elif tool == "manage_open_items":
        from src.tools.impl.open_items import do_manage_open_items
        desc = "manage_open_items"
        result = await dispatched(do_manage_open_items(content, owner=owner, session_id=session_id))
    elif tool == "manage_timeline":
        from src.tools.impl.timeline import do_manage_timeline
        desc = "manage_timeline"
        result = await dispatched(do_manage_timeline(content, owner=owner, session_id=session_id))
    elif tool == "manage_project":
        from src.tools.impl.projects import do_manage_project
        desc = "manage_project"
        result = await dispatched(do_manage_project(content, owner=owner, session_id=session_id))
    elif tool == "resolve_entity":
        desc = "resolve_entity"
        result = await dispatched(do_resolve_entity(content, owner=owner))
    elif tool in ENTITY_TOOLS:
        desc = tool
        result = await dispatched(do_entity_tool(tool, content, owner=owner))
    elif tool in BUILTIN_EMAIL_TOOLS:
        mcp = get_mcp_manager()
        qualified = f"mcp__email__{tool}"
        desc = f"email: {tool}"
        if mcp:
            _raw = content.strip()
            args = {}
            _args_error = None
            if _raw:
                # Non-empty body must be JSON object.
                try:
                    parsed = json.loads(_raw)
                except (json.JSONDecodeError, TypeError) as _je:
                    _args_error = (
                        f"'{tool}' arguments are not valid JSON ({_je}). "
                        'Send a JSON object, e.g. {"account": "work"} — '
                        "keys and string values need double quotes."
                    )
                else:
                    if isinstance(parsed, dict):
                        args = parsed
                    else:
                        _args_error = (
                            f"'{tool}' arguments must be a JSON object, "
                            'e.g. {"uid": "..."} — got a JSON array/value instead.'
                        )
            if _args_error is not None:
                result = {"error": _args_error, "exit_code": 1}
            else:
                args = _email_server_args(tool, content, args, owner, session_id)
                result = await dispatched(mcp.call_tool(qualified, args))
        else:
            result = {"error": "MCP manager not available", "exit_code": 1}
    elif tool.startswith("mcp__"):
        mcp = get_mcp_manager()
        if mcp:
            desc = f"mcp: {tool}"
            args, parse_error = _parse_qualified_mcp_args(tool, content)
            if parse_error:
                result = {"error": parse_error, "exit_code": 1}
            else:
                if tool.startswith("mcp__email__"):
                    args = _email_server_args(tool, content, args, owner, session_id)
                result = _normalize_mcp_text_error(await dispatched(mcp.call_tool(tool, args)))
        else:
            desc = f"mcp: {tool}"
            result = {"error": "MCP manager not available", "exit_code": 1}


    elif tool in dynamic_handlers:
        first_line = content.split(chr(10))[0][:80]
        desc = f"registry: {tool} {first_line}".strip()
        res = await dispatched(_direct_fallback(
            tool,
            content,
            progress_cb=progress_cb,
            session_id=session_id,
            owner=owner,
            client_runtime_context=client_runtime_context,
            disabled_tools=disabled_tools,
            tool_policy=tool_policy,
        ))

        if isinstance(res, tuple):
            desc, result = res
        else:
            result = res or {"error": f"{tool}: execution failed", "exit_code": 1}

    else:
        desc = f"unknown: {tool}"
        result = {
            "error": _unknown_tool_error(tool, dynamic_handlers, disabled_tools),
            "exit_code": 1
        }

    logger.info(f"Tool executed: {desc} -> exit_code={result.get('exit_code', 'n/a')}")
    return desc, result


# Handled by branches below; never echoed raw.
_FORMATTER_HANDLED_KEYS = {
    "stdout", "stderr", "exit_code", "content", "size",
    "response", "results", "session_id", "name", "model", "session_name",
    "success", "path", "action", "title", "doc_id", "version", "applied",
    "error", "output", "images",
    "media",
    "paged",  # Paged read, never spilled
    "evidence_line", "evidence_id", "evidence_source",
    "own_data_result", "vault_trusted_result", "trust_source",
    "memory_trusted_result", "skill_trusted_result",
    "plan_not_needed",
    "refusal_explained",
    "nothing_read",  # Fetch refused before read
    "vault_reveal", "vault_proposal",
    "wiki_rewrite",
    "storyboard_card",
    "video_card",
    "message_card",
    "tool_outcome", "tool_outcome_reason", "tool_notes",
    "structured_content",
    "mcp_held",
    "plan_update", "plan_card", "plan_change", "goal", "helper",  # cards for the app; the output line says it
}


def _compact_binary_like_output(value: object) -> str:
    """Replace binary dumps with bounded extraction hint."""

    text = str(value or "")
    if len(text) < 128:
        return text
    suspicious = text.count("\ufffd") + sum(
        1
        for char in text
        if ord(char) < 32 and char not in "\n\r\t"
    )
    if suspicious / len(text) < 0.08:
        return text
    return (
        f"[Binary-like output omitted: {len(text)} decoded characters, "
        f"{suspicious} replacement/control characters. Use `file`, `strings`, "
        "or a format-specific extractor instead of printing the binary file.]"
    )


def _without_repeats(data: Dict, text: str, seen: set) -> Dict:
    """``data`` minus string values (8+ chars) already in ``text`` or earlier in ``data``."""
    out = {}
    for key, value in data.items():
        if isinstance(value, str) and len(value) >= 8:
            if value in seen or (value in text and re.search(
                    r"(?<![\w-])" + re.escape(value) + r"(?![\w-])", text)):
                continue
            seen.add(value)
        elif isinstance(value, dict):
            value = _without_repeats(value, text, seen)
            if not value:
                continue
        out[key] = value
    return out


def format_tool_result(description: str, result: Dict, tool_name: str = "") -> str:
    """Tool result -> model text.

    Bounded by turn's per-result size; over it spills to file, model gets preview + path. Paged reads never
    spill.
    """
    from src.tools import outcome as _outcome
    suffix = "" if description.endswith("BLOCKED") else _outcome.heading_suffix(result)
    parts = [f"### {description}{suffix}"]
    if result.get("evidence_line"):
        parts.append(str(result["evidence_line"]))
    lead_notes, info_notes = _outcome.notes(result)
    parts.extend(lead_notes)

    if "stdout" in result:
        if result["stdout"]:
            parts.append(
                f"**stdout:**\n```\n{_compact_binary_like_output(result['stdout'])}\n```"
            )
        if result["stderr"]:
            parts.append(
                f"**stderr:**\n```\n{_compact_binary_like_output(result['stderr'])}\n```"
            )
        parts.append(f"**exit_code:** {result.get('exit_code', 'unknown')}")
    elif "output" in result:
        parts.append(f"```\n{_compact_binary_like_output(result['output'])}\n```")
        if result.get("exit_code") not in (0, None) and f"exit {result['exit_code']}" not in suffix:
            parts.append(f"**exit_code:** {result['exit_code']}")
    elif "content" in result:
        parts.append(
            f"**content ({result.get('size', '?')} chars):**\n```\n"
            f"{_compact_binary_like_output(result['content'])}\n```"
        )
    elif "response" in result:
        model = result.get("model", result.get("session_name", ""))
        if model:
            parts.append(f"**{model} responded:**\n{result['response']}")
        else:
            parts.append(result["response"])
    elif "results" in result:
        parts.append(result["results"])
    elif "session_id" in result and "name" in result:
        parts.append(f"Session created: **{result['name']}** (id: `{result['session_id']}`, model: {result.get('model', 'unknown')})")
    elif "success" in result:
        if result["success"]:
            parts.append(f"File written: {result['path']} ({result['size']} bytes)")
        else:
            parts.append(f"Error: {result.get('error', 'unknown')}")
    elif "action" in result:
        action = result["action"]
        if action == "create":
            parts.append(f"Document created: \"{result.get('title', '')}\" (id: {result['doc_id']}, v{result['version']})")
        elif action == "update":
            parts.append(f"Document updated: \"{result.get('title', '')}\" (v{result['version']})")
        elif action == "edit":
            parts.append(f'Document edited: "{result.get("title", "")}" (v{result.get("version", "?")}, {result.get("applied", 0)} edit(s) applied)')
    elif "error" in result:
        parts.append(f"**Error:** {result['error']}")

    parts.extend(info_notes)
    if result.get("detached") or (
        result.get("status") == "running" and result.get("job_id")
    ):
        parts.append(
            "**POLL REQUIRED:** this host job is only started, not finished. "
            "The next tool call must be "
            f"`host_shell job_id={result.get('job_id', '')}`; "
            "do not run a substitute command or report completion until the "
            "job result says `status=completed`."
        )

    extra = {k: v for k, v in result.items() if k not in _FORMATTER_HANDLED_KEYS}
    if extra.get("blocked") is True and description.endswith("BLOCKED"):
        extra.pop("blocked")
    if isinstance(extra.get("diff"), dict) and extra["diff"].get("new_file") is True:
        extra.pop("diff")
    doc = extra.get("document")
    if isinstance(doc, dict) and doc.get("content") and str(doc["content"]) in "\n".join(parts):
        extra["document"] = {k: v for k, v in doc.items() if k != "content"}
    extra = _without_repeats(extra, "\n".join(parts), set())
    if extra:
        try:
            extra_json = json.dumps(extra, indent=2, default=str, ensure_ascii=False)
            parts.append(f"**data:**\n```json\n{extra_json}\n```")
        except (TypeError, ValueError):
            pass

    text = "\n".join(parts)
    if result.get("paged"):
        return text
    from src.tools.budget import current
    # Untrusted result spill recorded outside.
    from src.tools.output_spill import body, origin, outside_label
    main = next((result[k] for k in ("stdout", "output", "content", "results") if isinstance(result.get(k), str)), None)
    if "stdout" in result and result.get("stderr"):
        main = None  # the file must hold both streams
    with origin(outside_label(tool_name, result) if len(text) > current().result_limit(tool_name) else None), \
            body(main):
        return _truncate(text, current().result_limit(tool_name))
