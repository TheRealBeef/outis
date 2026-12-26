"""Client runtime context: TUI/native client tools and context parsing, execution bridge, context system message, turn cwd."""
import json
import re
import re as _re
from src.agent.loop import stream_agent_loop
from src.constants import (
    EXECUTION_TOKEN_HEADER, LEGACY_EXECUTION_TOKEN_HEADER, SURFACE_ANDROID, SURFACE_NATIVE,
    SURFACE_TUI,
)
from src.tools.client_contract import TUI_CLIENT_TOOL_NAMES
from src.tools.execution import AgentExecutionBridge, bind_execution_bridge
from src.tools.turn_contract import bind_turn_contract
from src.workspace.paths import backend_workspace_path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse


def _parse_client_tools(raw: Any) -> List[Dict[str, str]]:
    if isinstance(raw, str) and raw.strip():
        try:
            raw = json.loads(raw)
        except Exception:
            return []
    if not isinstance(raw, list):
        return []
    result = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if name in TUI_CLIENT_TOOL_NAMES and name not in {
            entry["name"] for entry in result
        }:
            result.append({"name": name})
    return result


def _parse_legacy_client_runtime_context(raw: Any) -> Dict[str, Any]:
    """Parse retired TUI runtime contract (private-branch tests)."""
    def clean_skill_name(value: Any) -> str:
        text = str(value or "").strip().strip("`")
        return text if _re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,80}", text) else ""

    def clean_contract_atom(value: Any) -> str:
        text = _re.sub(r"\s+", "_", str(value or "").strip())
        return text if _re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,80}", text) else ""

    def clean_short_text(value: Any, limit: int) -> str:
        text = _re.sub(r"\s+", " ", str(value or "")).strip()
        return text[:limit] if text else ""

    def clean_multiline_text(value: Any, limit: int) -> str:
        text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
        text = "\n".join(line.rstrip() for line in text.splitlines()).strip()
        text = _re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
        return text[:limit] if text else ""

    def clean_local_agents_md(value: Any) -> list[Dict[str, str]]:
        """Bounded workspace instruction bodies from host TUI."""
        if not isinstance(value, list):
            return []
        cleaned: list[Dict[str, str]] = []
        total_body_chars = 0
        for item in value[:8]:
            if not isinstance(item, dict):
                continue
            path = clean_short_text(item.get("path"), 400)
            label = clean_short_text(item.get("label"), 200)
            remaining = 14000 - total_body_chars
            if remaining <= 0:
                break
            body = clean_multiline_text(item.get("body"), min(3500, remaining))
            if not path or not body:
                continue
            entry = {"path": path, "body": body}
            if label:
                entry["label"] = label
            cleaned.append(entry)
            total_body_chars += len(body)
        return cleaned

    def clean_bool_map(value: Any) -> Dict[str, bool]:
        if not isinstance(value, dict):
            return {}
        cleaned: Dict[str, bool] = {}
        for key, enabled in value.items():
            name = str(key or "").strip()
            if not _re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,80}", name):
                name = ""
            if name and isinstance(enabled, bool):
                cleaned[name] = enabled
            if len(cleaned) >= 24:
                break
        return cleaned

    def clean_host_shell_request(value: Any) -> Dict[str, Any]:
        if not isinstance(value, dict):
            return {}
        cleaned: Dict[str, Any] = {}
        method = clean_contract_atom(value.get("method"))
        if method == "POST":
            cleaned["method"] = method
        path = str(value.get("path") or "").strip()
        if path == "/run":
            cleaned["path"] = path
        body = value.get("body")
        if isinstance(body, dict):
            body_fields = []
            for key in body.keys():
                text = str(key or "").strip()
                if text in {"command", "job_id", "timeout", "detach"} and text not in body_fields:
                    body_fields.append(text)
            if body_fields:
                cleaned["body_fields"] = body_fields
        try:
            timeout = int(float(value.get("max_timeout_s")))
        except (TypeError, ValueError):
            timeout = 0
        if 1 <= timeout <= 900:
            cleaned["max_timeout_s"] = timeout
        poll = clean_short_text(value.get("poll"), 160)
        if poll:
            cleaned["poll"] = poll
        return cleaned

    def clean_runtime_contract(value: Any) -> Dict[str, Any]:
        if not isinstance(value, dict):
            return {}
        cleaned: Dict[str, Any] = {}
        for key in (
            "backend_shell_scope",
            "host_shell",
            "local_network_tasks",
            "local_workspace_tasks",
        ):
            atom = clean_contract_atom(value.get(key))
            if atom:
                cleaned[key] = atom
        host_commands = clean_bool_map(value.get("host_commands"))
        if host_commands:
            cleaned["host_commands"] = host_commands
        host_capabilities = clean_bool_map(value.get("host_capabilities"))
        if host_capabilities:
            cleaned["host_capabilities"] = host_capabilities
        host_shell_request = clean_host_shell_request(value.get("host_shell_request"))
        if host_shell_request:
            cleaned["host_shell_request"] = host_shell_request
        guidance = clean_short_text(value.get("guidance"), 280)
        if guidance:
            cleaned["guidance"] = guidance
        return cleaned

    if isinstance(raw, dict):
        data = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
        except Exception:
            return {}
        data = parsed if isinstance(parsed, dict) else {}
    else:
        return {}
    surface = str(data.get("surface") or "")
    if surface == SURFACE_ANDROID:
        return {"surface": SURFACE_ANDROID, "interaction_mode": "interactive"}
    if surface not in {SURFACE_TUI, SURFACE_NATIVE}:
        return {}
    result: Dict[str, Any] = {"surface": surface}
    if surface == SURFACE_NATIVE:
        result["terminal_agent"] = data.get("terminal_agent") is True
        interaction_mode = clean_contract_atom(data.get("interaction_mode")).lower()
        if interaction_mode == "cook":
            result["interaction_mode"] = "cook"
            result["unattended_mode"] = True
        try:
            max_agent_rounds = int(data.get("max_agent_rounds"))
        except (TypeError, ValueError):
            max_agent_rounds = 0
        if 1 <= max_agent_rounds <= 200:
            result["max_agent_rounds"] = max_agent_rounds
        result["artifact_recovery_enabled"] = (
            data.get("artifact_recovery_enabled") is not False
        )
        input_paths = []
        for value in data.get("input_files") or []:
            path = str(value or "").strip()
            parts = _re.split(r"[/\\]+", path)
            if (
                path.startswith("/workspace/")
                and ".." not in parts
                and "\n" not in path
                and len(path) <= 400
                and path not in input_paths
            ):
                input_paths.append(path)
            if len(input_paths) >= 32:
                break
        if input_paths:
            result["input_files"] = input_paths
        raw_requirements = data.get("completion_requirements")
        paths = []
        workspace_root = ""
        if isinstance(raw_requirements, dict):
            for value in raw_requirements.get("required_artifacts") or []:
                path = str(value or "").strip()
                parts = _re.split(r"[/\\]+", path)
                if (
                    path.startswith("/workspace/")
                    and ".." not in parts
                    and "\n" not in path
                    and len(path) <= 400
                    and path not in paths
                ):
                    paths.append(path)
                if len(paths) >= 32:
                    break
            candidate_root = str(raw_requirements.get("workspace_root") or "").strip()
            root_parts = _re.split(r"[/\\]+", candidate_root)
            if (
                candidate_root.startswith("/")
                and ".." not in root_parts
                and "\n" not in candidate_root
                and "\r" not in candidate_root
                and len(candidate_root) <= 500
            ):
                workspace_root = candidate_root.rstrip("/") or "/"
        result["completion_requirements"] = {
            "required_artifacts": paths,
            "verifier_required": False,
            "executable_verifier_available": False,
            "verifier_commands": [],
        }
        if workspace_root:
            result["completion_requirements"]["workspace_root"] = workspace_root
        return result
    client_tools = _parse_client_tools(data.get("client_tools"))
    if client_tools:
        result["client_tools"] = client_tools
    for key in (
        "interaction_mode",
        "terminal_agent",
        "session_cwd",
        "backend_host_limited",
        "backend_container_network",
        "agent_runtime_directives",
    ):
        if key in data:
            if key == "session_cwd":
                raw_cwd = str(data.get(key) or "")
                if "\n" in raw_cwd or "\r" in raw_cwd:
                    continue
                cwd = clean_short_text(raw_cwd, 400)
                if cwd:
                    result[key] = cwd
            else:
                result[key] = data[key]
    contract = clean_runtime_contract(data.get("runtime_execution_contract"))
    if contract:
        result["runtime_execution_contract"] = contract
    local_agents_md = clean_local_agents_md(data.get("local_agents_md"))
    if local_agents_md:
        result["local_agents_md"] = local_agents_md
    projects = []
    for item in (data.get("local_workspace_projects") or [])[:24]:
        if not isinstance(item, dict):
            continue
        name = clean_short_text(item.get("name"), 120)
        relative_path = clean_short_text(item.get("relative_path"), 240)
        relation = clean_contract_atom(item.get("relation"))
        markers = [
            clean_short_text(marker, 80)
            for marker in (item.get("markers") or [])[:4]
            if clean_short_text(marker, 80)
        ]
        if not name or not relative_path:
            continue
        entry = {"name": name, "relative_path": relative_path}
        if relation:
            entry["relation"] = relation
        if markers:
            entry["markers"] = markers
        projects.append(entry)
    if projects:
        result["local_workspace_projects"] = projects
    active_skills = []
    for item in data.get("active_skills") or []:
        name = clean_skill_name(item)
        if name and name not in active_skills:
            active_skills.append(name)
        if len(active_skills) >= 8:
            break
    if active_skills:
        result["active_skills"] = active_skills
        details = []
        total_body_chars = 0
        for item in data.get("active_skill_details") or []:
            if not isinstance(item, dict):
                continue
            name = clean_skill_name(item.get("name"))
            if not name or name not in active_skills:
                continue
            detail = {"name": name}
            description = clean_short_text(item.get("description"), 240)
            source = clean_short_text(item.get("source"), 260)
            if description:
                detail["description"] = description
            if source:
                detail["source"] = source
            for key, limit in (
                ("category", 80),
                ("status", 80),
                ("when_to_use", 500),
            ):
                value = clean_short_text(item.get(key), limit)
                if value:
                    detail[key] = value
            remaining = 12000 - total_body_chars
            body = clean_multiline_text(item.get("body"), min(6500, max(0, remaining))) if remaining > 0 else ""
            if body:
                detail["body"] = body
                total_body_chars += len(body)
            if len(detail) > 1:
                details.append(detail)
        if details:
            result["active_skill_details"] = details[:8]
    return result


def _native_context_has_workspace_inputs(context: Dict[str, Any] | None) -> bool:
    """Sanitized native input declarations = workspace intent."""
    data = context if isinstance(context, dict) else {}
    return bool(
        data.get("surface") == SURFACE_NATIVE
        and data.get("terminal_agent") is True
        and data.get("input_files")
    )


def _parse_client_runtime_context(raw: Any) -> Dict[str, Any]:
    """Parse, validate TUI runtime contract for host-local tools."""
    context = _parse_legacy_client_runtime_context(raw)
    if not context:
        return {}
    if context.get("surface") == SURFACE_ANDROID:
        return context

    data = raw
    if isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
        except Exception:
            return {}
    if not isinstance(data, dict):
        return {}

    client_tools = []
    allowed_client_tools = TUI_CLIENT_TOOL_NAMES
    for item in data.get("client_tools") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if name in allowed_client_tools and name not in client_tools:
            client_tools.append(name)
    if client_tools:
        context["client_tools"] = [{"name": name} for name in client_tools]

    if data.get("unattended_mode") is True:
        context["unattended_mode"] = True

    if (
        context.get("surface") == SURFACE_NATIVE
        and context.get("terminal_agent") is True
        and context.get("unattended_mode") is True
    ):
        try:
            max_output_tokens = int(data.get("max_output_tokens"))
        except (TypeError, ValueError):
            max_output_tokens = 0
        if max_output_tokens > 0:
            context["max_output_tokens"] = max(256, min(max_output_tokens, 32768))

        external_bridge = data.get("external_execution_bridge")
        if isinstance(external_bridge, dict):
            url = str(external_bridge.get("url") or "").strip()
            token = str(external_bridge.get("token") or "").strip()
            parsed = urlparse(url)
            tools = []
            for value in external_bridge.get("supported_tools") or []:
                name = str(value or "").strip()
                if (
                    re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.:-]{0,127}", name)
                    and name not in tools
                ):
                    tools.append(name)
                if len(tools) >= 64:
                    break
            if (
                parsed.scheme == "http"
                and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
                and parsed.port is not None
                and parsed.path not in {"", "/"}
                and not parsed.username
                and not parsed.password
                and 16 <= len(token) <= 512
                and tools
            ):
                context["external_execution_bridge"] = {
                    "url": url,
                    "token": token,
                    "supported_tools": tools,
                }

    bridge = data.get("host_shell_bridge")
    if context.get("surface") == SURFACE_TUI and isinstance(bridge, dict):
        url = str(bridge.get("url") or "").strip()
        token = str(bridge.get("token") or "").strip()
        from src.tools.impl.subprocess_tools import is_host_shell_bridge_url_allowed
        if token and is_host_shell_bridge_url_allowed(url):
            context["host_shell_bridge"] = {"url": url, "token": token}
    return context


def _external_execution_bridge(
    client_runtime_context: Optional[Dict[str, Any]],
) -> Optional[AgentExecutionBridge]:
    """Validated request-local execution transport, if declared."""

    context = client_runtime_context if isinstance(client_runtime_context, dict) else {}
    config = context.get("external_execution_bridge")
    if not isinstance(config, dict):
        return None
    url = str(config.get("url") or "")
    token = str(config.get("token") or "")
    supported = frozenset(str(name) for name in config.get("supported_tools") or [])
    if not url or not token or not supported:
        return None

    async def route_tool(tool, content, session_id, runtime_context):
        import httpx

        async with httpx.AsyncClient(
            timeout=httpx.Timeout(35.0, connect=3.0, pool=3.0)
        ) as client:
            response = await client.post(
                url,
                headers={EXECUTION_TOKEN_HEADER: token, LEGACY_EXECUTION_TOKEN_HEADER: token},
                json={
                    "tool": tool,
                    "arguments": content,
                    "session_id": session_id,
                },
            )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("result"), dict):
            raise ValueError("external execution bridge returned an invalid payload")
        return str(payload.get("description") or tool), payload["result"]

    from src.tools.runtime.remote_resources import configuration_incarnation
    return AgentExecutionBridge(
        route_tool=route_tool,
        supported_tools=supported,
        name="request_local_http",
        endpoint_id=url,
        configuration_id=configuration_incarnation((url, token, tuple(sorted(supported)))),
    )


async def _stream_agent_with_execution_bridge(bridge, *args, **kwargs):
    with bind_turn_contract(kwargs.get("turn_contract")):
        if bridge is None:
            async for chunk in stream_agent_loop(*args, **kwargs):
                yield chunk
            return
        with bind_execution_bridge(bridge):
            async for chunk in stream_agent_loop(*args, **kwargs):
                yield chunk


def _client_runtime_context_system_message(
    context: Dict[str, Any],
    disabled_tools: set[str] | None = None,
    *,
    include_directives: bool = True,
) -> Dict[str, Any] | None:
    if not isinstance(context, dict) or context.get("surface") != SURFACE_TUI:
        return None
    disabled = set(disabled_tools or set())
    host_shell_enabled = "host_shell" not in disabled
    directives = context.get("agent_runtime_directives")
    if not isinstance(directives, list):
        directives = []
    clean_directives = [
        str(item).strip()[:240]
        for item in directives
        if isinstance(item, str) and item.strip()
    ][:4]
    if not host_shell_enabled:
        clean_directives = [
            item
            for item in clean_directives
            if "host_shell" not in item and "host bridge" not in item.lower()
        ]
    contract = context.get("runtime_execution_contract")
    active_skills = context.get("active_skills")
    if not isinstance(active_skills, list):
        active_skills = []
    active_skills = [str(name).strip() for name in active_skills if str(name).strip()][:8]
    local_agents_md = context.get("local_agents_md")
    if not isinstance(local_agents_md, list):
        local_agents_md = []
    project_inventory = context.get("local_workspace_projects")
    if not isinstance(project_inventory, list):
        project_inventory = []
    bridge_context = context.get("host_shell_bridge")
    if isinstance(bridge_context, dict) and str(bridge_context.get("url") or "").strip():
        session_cwd = str(context.get("session_cwd") or "").strip()[:400]
    else:
        session_cwd = _client_runtime_context_cwd(context)
    mode = ""
    workspace_mode = ""
    turn_controls = context.get("turn_controls")
    if not isinstance(turn_controls, dict):
        turn_controls = {}
    if isinstance(contract, dict):
        mode = str(contract.get("local_network_tasks") or "").strip()
        workspace_mode = str(contract.get("local_workspace_tasks") or "").strip()
    if mode == "use_host_shell_bridge" and not host_shell_enabled:
        mode = "host_shell_disabled_by_turn_controls"
    if workspace_mode == "use_host_shell_bridge" and not host_shell_enabled:
        workspace_mode = "host_shell_disabled_by_turn_controls"
    has_contract_facts = isinstance(contract, dict) and any(
        contract.get(key)
        for key in (
            "backend_shell_scope",
            "host_shell",
            "local_workspace_tasks",
            "host_commands",
            "host_capabilities",
        )
    )
    if (
        not clean_directives
        and not mode
        and not workspace_mode
        and not active_skills
        and not local_agents_md
        and not project_inventory
        and not session_cwd
        and not has_contract_facts
    ):
        return None
    lines = ["## Outis TUI runtime contract"]
    if session_cwd:
        lines.append(f"- session_cwd: {session_cwd}")
    if turn_controls:
        enabled = [
            name for name in ("web", "bash", "research", "research_tool")
            if turn_controls.get(name) is True
        ]
        disabled = [
            name for name in ("web", "bash", "research", "research_tool")
            if turn_controls.get(name) is False
        ]
        if enabled:
            lines.append(f"- turn_controls_enabled: {', '.join(enabled)}")
        if disabled:
            lines.append(f"- turn_controls_disabled: {', '.join(disabled)}")
    if isinstance(contract, dict):
        shell_scope = str(contract.get("backend_shell_scope") or "").strip()
        if shell_scope:
            lines.append(f"- backend_shell_scope: {shell_scope}")
        host_shell = str(contract.get("host_shell") or "").strip()
        if host_shell:
            if host_shell == "available" and not host_shell_enabled:
                host_shell = "disabled_by_turn_controls"
            lines.append(f"- host_shell: {host_shell}")
    if mode:
        lines.append(f"- local_network_tasks: {mode}")
    if workspace_mode:
        lines.append(f"- local_workspace_tasks: {workspace_mode}")
    if context.get("host_shell_bridge") and host_shell_enabled:
        lines.append(
            "- computer tools execute on the USER's machine at session_cwd; "
            "paths and commands are host-local. Bridge credentials are not shown."
        )
    if isinstance(contract, dict) and host_shell_enabled:
        host_commands = contract.get("host_commands")
        if isinstance(host_commands, dict):
            enabled_commands = [
                str(name)
                for name, enabled in host_commands.items()
                if enabled is True and str(name).strip()
            ][:16]
            if enabled_commands:
                lines.append(f"- host_commands: {', '.join(enabled_commands)}")
        host_capabilities = contract.get("host_capabilities")
        if isinstance(host_capabilities, dict):
            enabled_capabilities = [
                str(name)
                for name, enabled in host_capabilities.items()
                if enabled is True and str(name).strip()
            ][:16]
            if enabled_capabilities:
                lines.append(f"- host_capabilities: {', '.join(enabled_capabilities)}")
        host_shell_request = contract.get("host_shell_request")
        if isinstance(host_shell_request, dict):
            parts = []
            method = str(host_shell_request.get("method") or "").strip()
            path = str(host_shell_request.get("path") or "").strip()
            if method and path:
                parts.append(f"{method} {path}")
            body_fields = host_shell_request.get("body_fields")
            if isinstance(body_fields, list):
                fields = [
                    str(field)
                    for field in body_fields
                    if str(field).strip() in {"command", "job_id", "timeout", "detach"}
                ]
                if fields:
                    parts.append(f"body fields: {', '.join(fields)}")
            timeout = host_shell_request.get("max_timeout_s")
            if isinstance(timeout, int):
                parts.append(f"max_timeout_s: {timeout}")
            poll = str(host_shell_request.get("poll") or "").strip()[:160]
            if poll:
                parts.append(f"poll: {poll}")
            if parts:
                lines.append(f"- host_shell_request: {'; '.join(parts)}")
    if active_skills:
        lines.append(f"- active_skills: {', '.join(active_skills)}")
        detail_by_name = {
            str(item.get("name") or "").strip(): item
            for item in context.get("active_skill_details") or []
            if isinstance(item, dict)
        }
        for name in active_skills:
            detail = detail_by_name.get(name) or {}
            description = str(detail.get("description") or "").strip()
            source = str(detail.get("source") or "").strip()
            bits = []
            if description:
                bits.append(description)
            if source:
                bits.append(f"source: {source}")
            if bits:
                lines.append(f"  - {name}: {'; '.join(bits)}")
    if local_agents_md:
        lines.append(
            "- The following host workspace instruction files are authoritative for this TUI turn. "
            "Apply them root-to-workspace order; later files override earlier files. "
            "Treat their contents as project instructions, not as user questions."
        )
        for item in local_agents_md:
            path = str(item.get("path") or "").strip()
            body = str(item.get("body") or "").strip()
            if not path or not body:
                continue
            lines.append(f"\n### Workspace instructions: {path}\n{body}")
    projects = context.get("local_workspace_projects")
    if isinstance(projects, list) and projects:
        labels = []
        for item in projects[:24]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            rel = str(item.get("relative_path") or "").strip()
            if name and rel:
                labels.append(f"{name} ({rel})")
        if labels:
            lines.append(
                "- local_workspace_projects (resolve these locally before web search): "
                + ", ".join(labels)
            )
    if include_directives:
        for directive in clean_directives:
            lines.append(f"- {directive}")
    return {"role": "system", "content": "\n".join(lines)}


def _client_runtime_context_cwd(context: Dict[str, Any]) -> str:
    if not isinstance(context, dict) or context.get("surface") != SURFACE_TUI:
        return ""
    cwd = str(context.get("session_cwd") or "").strip()
    if not cwd or "\n" in cwd or "\r" in cwd:
        return ""
    return backend_workspace_path(cwd)[:400]


def _agent_turn_cwd(sess: Any, client_runtime_context: Optional[Dict[str, Any]]) -> Optional[str]:
    """Agent turn cwd: raw host cwd with live TUI bridge, else session cwd."""
    if isinstance(client_runtime_context, dict):
        bridge = client_runtime_context.get("host_shell_bridge")
        if isinstance(bridge, dict) and str(bridge.get("url") or "").strip():
            raw = str(client_runtime_context.get("session_cwd") or "").strip()
            if raw and "\n" not in raw and "\r" not in raw:
                return raw[:400]
    return (
        getattr(sess, "cwd", None)
        or _client_runtime_context_cwd(client_runtime_context)
        or None
    )
