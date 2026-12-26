"""Tools and endpoint an unattended automation run may use; tool / service failure checks."""

import logging
import re
from src.constants import AUTOMATION_TOOL_FAILURE_CHARS
from src.settings.read import setting
from src.automations import scheduler as _sched

logger = logging.getLogger(__name__)


# shell/file tools offered by default; RAG never picks them blocked_tools_for_owner() still strips them for
# non-admins
AUTOMATION_DEFAULT_SHELL_TOOLS = frozenset({
    "bash", "python", "read_file", "write_file", "edit_file",
    "grep", "glob", "ls", "get_workspace",
})


def _all_tool_names() -> set:
    """Every tool a run could be offered."""
    names: set = set()
    try:
        from src.tools.index import BUILTIN_TOOL_DESCRIPTIONS
        names |= set(BUILTIN_TOOL_DESCRIPTIONS)
    except Exception:
        pass
    try:
        from src.tools.impl import TOOL_HANDLERS
        names |= set(TOOL_HANDLERS)
    except Exception:
        pass
    try:
        from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
        for schema in FUNCTION_TOOL_SCHEMAS:
            name = (schema.get("function") or schema).get("name")
            if name:
                names.add(name)
    except Exception:
        pass
    try:
        from src.tools.utils import get_mcp_manager
        mcp = get_mcp_manager()
        for tool in (mcp.get_all_tools() if mcp else []):
            if tool.get("qualified_name"):
                names.add(tool["qualified_name"])
    except Exception:
        logger.debug("MCP tool names unavailable for the automation tool set", exc_info=True)
    return names


def compose_automation_relevant_tools(rag_tools, assistant_always, disabled_tools):
    """Automation agent tools: RAG + always-available + shell group, minus disabled."""
    tools = set(rag_tools) | set(assistant_always) | set(AUTOMATION_DEFAULT_SHELL_TOOLS)
    if disabled_tools:
        tools -= set(disabled_tools)
    return tools


def _normalize_chat_endpoint(url: str) -> str:
    """Repair automation endpoint to full chat-completions URL.

    Ollama and concrete endpoints untouched.
    """
    if not url:
        return url
    from urllib.parse import urlparse
    from src.models.endpoints import normalize_base, build_chat_url
    path = (urlparse(url).path or "").rstrip("/")
    if path == "/api" or path.startswith("/api/"):
        return url
    if path.endswith(("/chat/completions", "/messages", "/responses", "/completions")):
        return url
    try:
        return build_chat_url(normalize_base(url))
    except Exception:
        logger.debug("automation endpoint normalization failed for %r; using as-is", url, exc_info=True)
        return url


def _resolve_unattended_tools() -> set:
    """Tools automation runs may use without approval card.

    OUTIS_AUTOMATION_UNATTENDED_TOOLS: name or <mcp server>:<tool>; no wildcards.
    """
    allowed: set = set()
    for names in _sched.unattended_tool_entries().values():
        allowed |= names
    return allowed


def unattended_tool_entries() -> dict:
    """{entry: resolved tool names} for unattended list (env + Settings)."""
    import os
    raw = os.environ.get("OUTIS_AUTOMATION_UNATTENDED_TOOLS", "")
    wanted = [e.strip() for e in raw.split(",") if e.strip()]
    try:
        # Settings > Security > Approve (Advanced); merged with env
        extra = setting("automation_unattended_tools") or []
        if isinstance(extra, list):
            wanted += [str(e).strip() for e in extra if str(e).strip() and str(e).strip() not in wanted]
    except Exception:
        pass
    if not wanted:
        return {}
    entries: dict = {}
    mcp_pairs = {}
    for entry in wanted:
        if ":" in entry:
            server, tool = entry.split(":", 1)
            mcp_pairs[(server.strip(), tool.strip())] = entry
            entries[entry] = set()
        else:
            entries[entry] = {entry}
    if mcp_pairs:
        try:
            from src.tools.utils import get_mcp_manager
            mgr = get_mcp_manager()
            for t in (mgr.get_all_tools() if mgr else []):
                entry = mcp_pairs.get((t.get("server_name"), t.get("name")))
                if entry:
                    entries[entry].add(t["qualified_name"])
        except Exception:
            logger.warning("unattended tools: MCP lookup failed", exc_info=True)
    return entries

_STREAM_ERROR_MARK = "*[Stream error:"


def _marked_cut(text: str, limit: int) -> str:
    """Cut ``text`` to ``limit`` with visible marker."""
    from src.constants import AUTOMATION_TEXT_CUT_MARKER
    return text if len(text) <= limit else text[:limit].rstrip() + AUTOMATION_TEXT_CUT_MARKER


def _tool_failure(event: dict) -> dict | None:
    """{tool, error} for failed / blocked tool_output (holds excluded)."""
    if isinstance(event.get("ask_user"), dict):
        return None
    code = event.get("exit_code")
    from src.constants import SHELL_TOOLS
    ran = str(event.get("tool") or "") in SHELL_TOOLS and not event.get("error")
    failed = (code not in (None, 0) and not ran) or event.get("blocked") is True or event.get("error") is True
    if not failed:
        return None
    detail = event.get("error") if isinstance(event.get("error"), str) else ""
    detail = detail or event.get("stderr") or event.get("output") or event.get("stdout") or ""
    if not isinstance(detail, str):
        detail = str(detail)
    entry = {"tool": str(event.get("tool") or "?"), "error": _marked_cut(detail.strip(), AUTOMATION_TOOL_FAILURE_CHARS)}
    if code not in (None, 0):
        entry["exit_code"] = code
    if event.get("blocked") is True:
        entry["blocked"] = True
    return entry


def _exit_failure(event: dict) -> dict | None:
    """``_tool_failure``, or a shell command that ran and exited non-zero ({tool, error}): for write / retry safety
    the command may not have finished (never for the run's outcome)."""
    failure = _tool_failure(event)
    if failure or event.get("exit_code") in (None, 0):
        return failure
    detail = event.get("stderr") or event.get("output") or event.get("stdout") or ""
    return {"tool": str(event.get("tool") or "?"), "error": str(detail).strip()[:AUTOMATION_TOOL_FAILURE_CHARS],
            "exit_code": event.get("exit_code")}


def _service_failed(outcomes: list) -> bool:
    """The run's tools never worked: every call failed, none succeeded or was refused. Then the answer can only
    report the failure: retried. One failed call among working ones is the model's to judge."""
    return bool(outcomes) and all(item == "failed" for item in outcomes)


def _continuation_context_message(automation) -> dict | None:
    """previous-run notes message, or None.

    May carry outside content: wrapped untrusted.
    """
    notes = str(getattr(automation, "state_json", None) or "").strip()
    if not notes:
        return None
    from src.constants import AUTOMATION_DEFAULT_MAX_HOPS
    from src.trust.prompt_security import untrusted_context_message
    hop = int(getattr(automation, "hop_count", 0) or 0)
    max_hops = int(getattr(automation, "max_hops", None) or AUTOMATION_DEFAULT_MAX_HOPS)
    return untrusted_context_message(
        "automation continuation notes",
        f"Notes carried from the previous run (hop {hop}/{max_hops}):\n{notes}")


def _only_runnable(tools, runnable):
    """``tools`` minus what authority can't run (None kept)."""
    if tools is None:
        return None
    from src.tools.turn_contract import canonical_tool
    return {t for t in tools if canonical_tool(t) in runnable}


def _mcp_servers_in_authority(snapshot) -> list:
    """MCP server ids a sealed automation authority names."""
    found = []
    for server in re.findall(r"mcp__((?:(?!__)[A-Za-z0-9_.-])+)__", str(snapshot or "")):
        if server not in found:
            found.append(server)
    return found
