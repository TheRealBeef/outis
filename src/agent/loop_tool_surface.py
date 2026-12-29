"""Agent loop tool surface: model tool modes, native tool names and aliases, route tool mode."""

import difflib
import json
import os
import re
import time
import logging
from dataclasses import replace
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set
from urllib.parse import urlparse
from src.constants import AGENT_ADMIN_TOOLS
from src.constants import PLAN_TOOLS, TOOL_RETIRED, UNKNOWN_TOOL_LIST_MAX, UNKNOWN_TOOL_SUGGEST_CUTOFF
from src.models.llm_core import _is_ollama_native_url
from src.models.profiles import is_odysseus_merged_tools_model
from src.trust.policy import ToolPolicy
from src.trust.capabilities import capabilities_for_action
from src.agent.loop_common import _binary_artifact_path, _safe_runtime_value

logger = logging.getLogger("src.agent.loop")


_MODEL_TOOL_SURFACES = {"none", "compact", "full"}
_NO_THINKING_COMPACT_DOMAINS = {
    "email",
    "notes_calendar_tasks",
    "memory",
    "contacts",
    "documents",
}


def _normalize_model_tool_surface(value: Any) -> str:
    value = str(value or "").strip().lower()
    return value if value in _MODEL_TOOL_SURFACES else ""


def _route_thinking_policy(url: str = "") -> str:
    """Host option ``qwen_route_thinking`` of the host serving ``url`` (auto | on | off)."""
    from src.models.hosts import host_option_for_url
    return str(host_option_for_url(url, "qwen_route_thinking") or "auto") if url else "auto"


def _thinking_mode_for_route(
    *,
    model: str,
    tool_surface: str,
    domains: Set[str],
    direct: bool = False,
    url: str = "",
) -> Optional[str]:
    """Qwen thinking mode for agent route; the host's ``qwen_route_thinking`` can force on/off."""

    model_name = str(model or "").lower()
    qwen35_family = bool(re.search(r"(?:qwen3\.5|qwen35)", model_name))
    if not (_is_qwen38_tool_router(model) or qwen35_family):
        return None
    # Pre-Heretic control: no reasoning parser; thinking would leak.
    if is_odysseus_merged_tools_model(model_name):
        return "off"
    policy = _route_thinking_policy(url)
    if policy in {"on", "off"}:
        return policy
    if tool_surface == "compact" and (set(domains or set()) & _NO_THINKING_COMPACT_DOMAINS):
        return "off"
    if direct and "qwen35-email" in model_name:
        return "off"
    return None


def _qwen_tool_router_output_budget(requested: int | None) -> int:
    """Keep an explicit agent budget; default only when none was requested."""

    try:
        value = int(requested or 0)
    except (TypeError, ValueError):
        value = 0
    return value if value > 0 else 1024


def _allow_visual_tool_evidence_for_model(model: str) -> bool:
    """Keep pixels for multimodal odysseus-qwen routers; older routers stay text-only."""

    return is_odysseus_merged_tools_model(model) or not _is_qwen38_tool_router(model)


def _malformed_native_tool_recovery_instruction(names: Set[str]) -> str:
    """Targeted schema-level recovery for dropped native calls."""

    if "write_file" in set(names or ()):
        return (
            "Your previous write_file call was incomplete or malformed. Call "
            "write_file once with both path and content. Keep the file within "
            "the output budget by using loops, reusable functions, CSS, or data "
            "arrays instead of repeating generated markup. Do not restate the plan."
        )
    return ""


def _malformed_write_needs_body_handoff(
    names: Set[str],
    missing_artifacts: Sequence[str],
    *,
    attempts: int,
) -> bool:
    """Use raw-body recovery once instead of repeating truncated tool JSON."""

    missing = [str(path or "").strip() for path in missing_artifacts]
    return bool(
        attempts == 0
        and "write_file" in set(names or ())
        and len(missing) == 1
        and missing[0]
        and not _binary_artifact_path(missing[0])
    )


def _post_finish_inspection_should_converge(
    *,
    finish_nudge_sent: bool,
    correction_seen: bool,
    force_answer: bool,
    verification_only: bool,
    current_inspection: bool,
    can_complete: bool,
) -> bool:
    """Bound repeated inspection after a completed artifact's finish nudge."""

    return bool(
        finish_nudge_sent
        and not correction_seen
        and not force_answer
        and verification_only
        and current_inspection
        and can_complete
    )


def _parse_model_tool_modes(raw: Any) -> Dict[str, str]:
    if not raw:
        return {}
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    modes: Dict[str, str] = {}
    for key, value in data.items():
        model_id = str(key or "").strip()
        mode = _normalize_model_tool_surface(value)
        if model_id and mode:
            modes[model_id] = mode
    return modes


def _model_id_tokens(value: Any) -> List[str]:
    leaf = os.path.basename(str(value or "").strip().rstrip("/")).lower()
    return [part for part in re.split(r"[^a-z0-9]+", leaf) if part]


def _model_tool_mode_for_model(modes: Dict[str, str], model: str) -> str:
    """Resolve a per-model tool mode across exact ids and runtime aliases."""

    model = str(model or "").strip()
    if not model or not modes:
        return ""
    exact = modes.get(model)
    if exact:
        return exact
    lowered = model.lower()
    for key, mode in modes.items():
        if str(key or "").strip().lower() == lowered:
            return mode

    requested_tokens = _model_id_tokens(model)
    if not requested_tokens:
        return ""
    matches: List[str] = []
    for key, mode in modes.items():
        configured_tokens = _model_id_tokens(key)
        if not configured_tokens:
            continue
        if configured_tokens == requested_tokens:
            matches.append(mode)
        elif (
            len(requested_tokens) >= 2
            and len(configured_tokens) > len(requested_tokens)
            and configured_tokens[: len(requested_tokens)] == requested_tokens
        ):
            matches.append(mode)
    return matches[0] if len(matches) == 1 else ""


def _apply_tool_surface_to_schemas(
    schemas: List[Dict[str, Any]],
    surface: str,
) -> List[Dict[str, Any]]:
    surface = _normalize_model_tool_surface(surface)
    if surface == "none":
        return []
    if surface == "compact":
        from src.tools import detail as tool_detail
        keep = tool_detail.array_full_names() | tool_detail.ALWAYS_FULL
        return [schema if tool_detail.schema_name(schema) in keep else _compact_openai_tool_schema(schema)
                for schema in (schemas or [])]
    return list(schemas or [])


def _contract_prompt_domains(contract) -> Set[str]:
    """Map resolved capabilities to legacy prompt-domain names."""
    aliases = {
        "notes": "notes_calendar_tasks", "calendar": "notes_calendar_tasks",
        "tasks": "notes_calendar_tasks", "search_browser": "web",
        "shell_files": "files",
    }
    return {aliases.get(family, family) for family in contract.capabilities}


def _contract_allows_single_action_terminal(contract) -> bool:
    return contract is None or len(contract.capabilities) <= 1


def _request_has_compound_actions(text: str) -> bool:
    """Whether turn requests multiple semantic operations."""
    value = str(text or "")
    if (
        len(re.findall(r"\bhttps?://[^\s<>\"']+", value, re.IGNORECASE)) >= 2
        and re.search(
            r"\b(?:compare|contrast|synthesi[sz]e|cite|citing|evidence)\b",
            value,
            re.IGNORECASE,
        )
    ):
        return True
    groups = (
        r"\b(?:create|add|make|write|draft|schedule|book|set\s+up)\b",
        r"\b(?:list|search|find|locate|look\s+up)\b",
        r"\b(?:read|open|inspect|view|download)\b",
        r"\b(?:edit|update|change|replace|rewrite|append)\b",
        r"\b(?:suggest|recommend|propose)\b",
        r"\b(?:pause|disable|suspend)\b",
        r"\b(?:resume|re-enable|bring\s+(?:it|them)\s+back)\b",
        r"\b(?:delete|remove|cancel|get\s+rid\s+of)\b",
        r"\b(?:verify|confirm|check)\b",
    )
    return sum(bool(re.search(pattern, value, re.IGNORECASE)) for pattern in groups) >= 2


def _steps_on(block) -> bool:
    """The call moves on from where things are now: the same words again are the next step, not a repeat."""
    if block.tool_type != "manage_review":
        return False
    from src.tools.impl.review import moves_on
    try:
        return moves_on(json.loads(block.content or ""))
    except (TypeError, ValueError):
        return False


def _contract_mutation_signature(block, contract):
    """Dedupe exact successful mutation for rest of turn. A trusted MCP server's read is none: it may run again."""
    from src.mcp_host.policy import trusted_read
    if trusted_read(block.tool_type):
        return None
    from src.trust.capabilities import ToolEffect, capabilities_for_action
    effects = capabilities_for_action(block.tool_type, block.content).effects
    if not effects & {ToolEffect.WRITE_PRIVATE, ToolEffect.WRITE_WORKSPACE,
                      ToolEffect.EXTERNAL_SIDE_EFFECT, ToolEffect.ADMIN_CHANGE,
                      ToolEffect.DESTRUCTIVE} or _steps_on(block):
        return None
    content = block.content or ""
    try:
        content = json.dumps(json.loads(content), sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        pass
    return block.tool_type, content


def _tool_rejection_reason(tool_name, policy_names, tool_policy, contract=None):
    from src.trust.policy import disabled_tool_reason
    from src.constants import PLAN_TOOLS
    switched = contract.mcp_refusal(tool_name) if contract is not None else ""
    if switched:
        return switched
    if contract is not None and not contract.permits(tool_name):
        if getattr(contract, "selection_mode", "") == "model":
            from src.tools.request import mode_refusal
            from src.tools.impl.delegate import in_delegated_run
            known = (getattr(contract, "reasons", None) or {}).get(tool_name) or mode_refusal(
                tool_name, helper=in_delegated_run())
            if not known:
                from src.tools.runtime.authority import cause_sentence
                known = cause_sentence(tool_name).removeprefix(f"{tool_name} is ")
            return f"Tool '{tool_name}': {known or disabled_tool_reason(tool_name)}"
        offered = sorted(
            name for name in (contract.offered or ())
            if name != "ask_user" and name not in PLAN_TOOLS
        )
        available = (
            f" Available tool{'s' if len(offered) != 1 else ''} for this turn: "
            + ", ".join(offered)
            + "."
            if offered else ""
        )
        return (
            f"Tool '{tool_name}' is outside the requested turn capabilities."
            f"{available}"
        )
    if tool_policy is not None:
        blocked_name = next((name for name in policy_names if tool_policy.blocks(name)), None)
        if blocked_name is not None:
            return tool_policy.reason_for(blocked_name)
    from src.tools.runtime.authority import DENIAL_AFTER, cause_sentence
    return cause_sentence(tool_name) or f"Tool '{tool_name}' is off for this turn." + DENIAL_AFTER


_LEGACY_NATIVE_EMAIL_ALIASES = {
    "list_email_accounts",
    "list_emails",
    "read_email",
    "send_email",
    "reply_to_email",
    "manage_email",
    "email_list_accounts",
    "email_list_messages",
    "email_get_message",
    "email_send_message",
    "email_reply_to_message",
}


_NATIVE_EMAIL_ALIAS_TO_MCP = {
    "list_email_accounts": "mcp__email__list_email_accounts",
    "list_emails": "mcp__email__list_emails",
    "read_email": "mcp__email__read_email",
    "send_email": "mcp__email__send_email",
    "reply_to_email": "mcp__email__reply_to_email",
    "manage_email": "mcp__email__manage_email",
    "download_attachment": "mcp__email__download_attachment",
    "search_emails": "mcp__email__search_emails",
    "scan_email_unsubscribes": "mcp__email__scan_email_unsubscribes",
    "scan_spam": "mcp__email__scan_spam",
    "unsubscribe_email": "mcp__email__unsubscribe_email",
    "email_list_accounts": "mcp__email__list_email_accounts",
    "email_list_messages": "mcp__email__list_emails",
    "email_get_message": "mcp__email__read_email",
    "create_draft": "mcp__email__draft_email",
    "email_create_draft": "mcp__email__draft_email",
    "mcp__email__create_draft": "mcp__email__draft_email",
    "email_send_message": "mcp__email__send_email",
    "email_reply_to_message": "mcp__email__reply_to_email",
}

def _canonical_native_tool_name_for_offered(
    name: str,
    offered_tool_names: Optional[Set[str]],
) -> str:
    """Map native aliases onto a tool offered this turn."""

    value = str(name or "").strip()
    if not value or not offered_tool_names or value in offered_tool_names:
        return value
    mapped = _NATIVE_EMAIL_ALIAS_TO_MCP.get(value)
    if mapped and mapped in offered_tool_names:
        return mapped
    return value


def _unoffered_native_call_names(
    native_tool_calls,
    offered_tool_names: Set[str],
    accepted_names: Set[str],
    recoverable: Optional[Set[str]] = None,
) -> List[str]:
    """Native calls dropped as unoffered (not malformed / recovered)."""
    offered = set(offered_tool_names or ())
    if not offered:
        return []
    names = []
    for call in native_tool_calls or ():
        raw = str((call or {}).get("name") or "").strip()
        if not raw or raw in set(recoverable or ()):
            continue
        name = _canonical_native_tool_name_for_offered(raw, offered)
        if name in offered or _native_tool_name_was_accepted(raw, accepted_names):
            continue
        if raw not in names:
            names.append(raw)
    return names


def _malformed_offered_call_usage(
    native_tool_calls,
    offered_tool_names: Set[str],
    accepted_names: Set[str],
) -> str:
    """Tool error with full usage for malformed native calls, once per tool."""
    from src.tools import detail as tool_detail
    offered = set(offered_tool_names or ())
    parts = []
    for call in native_tool_calls or ():
        raw = str((call or {}).get("name") or "").strip()
        if not raw or raw == "write_file" or _native_tool_name_was_accepted(raw, accepted_names):
            continue
        name = _canonical_native_tool_name_for_offered(raw, offered)
        if name not in offered:
            continue
        usage = tool_detail.usage_once(name)
        if usage:
            parts.append(f"[Usage of {name}]\n{usage}")
    if not parts:
        return ""
    return ("Tool error: the arguments of your last call did not match the tool's schema, so it did "
            "not run. Call it again with valid arguments.\n" + "\n".join(parts))


def _callable_tool_names(contract, sent: Iterable[str] = ()) -> Set[str]:
    """Names a call may use: model mode = executable (granted on call), else offered."""
    if contract is None:
        return set(sent or ())
    if getattr(contract, "selection_mode", "") == "model":
        return set(contract.executable)
    return set(contract.offered)


def _tools_instead(names: Sequence[str], sent: Iterable[str], callable_names: Iterable[str]) -> str:
    """The turn's tools (when few enough to list) and callable names close to the ones asked for."""
    listed, pool = sorted(sent or ()), sorted(callable_names or ())
    close = [m for n in list(names)[:5]
             for m in difflib.get_close_matches(str(n), pool, n=2, cutoff=UNKNOWN_TOOL_SUGGEST_CUTOFF)]
    out = f"Did you mean {' or '.join(dict.fromkeys(close))}? " if close else ""
    return out + (f"Your tools now: {', '.join(listed)}. " if 0 < len(listed) <= UNKNOWN_TOOL_LIST_MAX else "")


def _unoffered_call_feedback(names: Sequence[str], sent: Iterable[str] = (),
                             callable_names: Iterable[str] = ()) -> str:
    """Tool error for unoffered call."""
    retired = [TOOL_RETIRED[n] for n in dict.fromkeys(names) if n in TOOL_RETIRED]
    if retired:
        return "Tool error: " + " ".join(retired)
    from src.tools.request import _mcp_refusal
    from src.tools.turn_contract import active_turn_contract
    switched = list(dict.fromkeys(filter(None, (
        _mcp_refusal(active_turn_contract(), n) for n in names if n.startswith("mcp__")))))
    if switched:
        return f"Tool error: the call did not run: {'. '.join(switched)}. Do not claim the call ran."
    shown = ", ".join(f"`{_safe_runtime_value(n, limit=80)}`" for n in list(names)[:5])
    return (
        f"Tool error: {shown} is not available in this turn, so the call did not run. "
        + _tools_instead(names, sent, callable_names)
        + (
            "Only tools in the TOOL CATALOG can run; a tool missing there is switched off or not "
            "available here. "
            if _model_selection_active() else
            "Use a tool from this turn's tool list, or tell the user which tool is "
            "missing and why you need it. "
        )
        + "Do not claim the call ran."
    )


def _model_selection_active() -> bool:
    """Whether bound turn contract is model-selection."""
    try:
        from src.tools.turn_contract import active_turn_contract
        contract = active_turn_contract()
    except Exception:
        return False
    return bool(contract is not None and contract.selection_mode == "model")


def _native_tool_name_was_accepted(name: str, accepted_names: Set[str]) -> bool:
    """Match native and namespaced spellings of same executed tool."""
    requested = str(name or "").strip()
    if not requested:
        return False
    if requested in accepted_names:
        return True
    requested_leaf = requested.removeprefix("mcp__").split("__")[-1]
    return any(
        accepted.removeprefix("mcp__").split("__")[-1] == requested_leaf
        for accepted in accepted_names
    )


def _drop_legacy_email_alias_schemas_when_mcp_available(
    schemas: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """One canonical email function surface in native tool calls."""

    names = {
        (schema.get("function") or {}).get("name") or schema.get("name")
        for schema in (schemas or [])
        if isinstance(schema, dict)
    }
    if not any(str(name or "").startswith("mcp__email__") for name in names):
        return list(schemas or [])
    return [
        schema for schema in (schemas or [])
        if ((schema.get("function") or {}).get("name") or schema.get("name"))
        not in _LEGACY_NATIVE_EMAIL_ALIASES
    ]


_QWEN38_TOOL_ROUTER_PROMPT = (
    "Outis tools. Emit one native tool call, then stop. After a successful tool result, answer from it; "
    "never repeat the same tool with the same arguments. "
    "HARD CODING ORDER: when the user asks to add, change, or fix code, "
    "the next calls must be read_file then edit_file or apply_patch, then "
    "host_shell for tests. Never call host_shell for pytest, builds, or "
    "verification before the requested mutation has succeeded. If a file "
    "was just read, your next call must be edit_file/apply_patch; do not "
    "repeat the read and do not verify yet. "
    "write_wiki: notes and knowledge (new page, no place given: Inbox). manage_documents: document "
    "library; actions are list/read/delete/tidy/export/diff, use list+search to find by title/content. "
    "create_document: create editor-panel documents with title/content. "
    "edit_document: edit active editor document using command="
    "<<<FIND>>>old<<<REPLACE>>>new<<<END>>> or edits=[{find,replace}]. "
    "update_document: full active-document rewrite only. Tasks / calendar: its items are tasks: add/update/"
    "delete them with change_task (start, due, duration); find_tasks reads (action=agenda = the calendar: dated "
    "tasks plus subscribed calendars); organise_tasks: lists, templates, many at once. save_automation: "
    "scheduled/recurring automations; action=create, name, prompt (the request, no schedule or delivery "
    "words), when: one phrase like \"every weekday 07:00\" or \"in 2h\" (or watch / on / on_files / expect / "
    "webhook), deliver (inbox/session/app/notification/email); preview validates without saving; edit uses "
    "automation_id. find_automations lists / gets them (find the id first; edit it, never a duplicate); "
    "automation_settings: retries, windows, checks, memory of one; control_automation "
    "runs, pauses, resumes or deletes one. manage_memory: saved memories. "
    "find_entities / change_entity / entity_facts / link_entities: entities (people with contact cards, orgs; read, save, facts, relations). manage_research: research in the Research panel (list, status, sources, drafts; saved reports too). "
    "manage_settings: app settings. manage_models: models (available models), hosts, roles. "
    "manage_mcp: MCP servers. manage_skills: skills. manage_webhooks: webhooks. manage_bg_jobs: running/background jobs. install_packages: Python packages for the sandbox (pip etc. in the shell are refused). "
    "search_chats: past chats. web_search: public web lookup, URLs, links; web_fetch: fetch a concrete URL/domain. "
    "youtube_tool: YouTube comments, transcripts, metadata, and latest channel video. "
    "read_file: workspace text, PDF, or Office document path; edit_file: exact replacement in an existing "
    "workspace file; write_file: create or fully rewrite a workspace file; "
    "apply_patch: related multi-file workspace edits; host_shell: run tests, "
    "builds, and verification in the active workspace. For coding tasks, use "
    "read_file -> edit_file/apply_patch -> host_shell; use write_file only for "
    "a new file or a deliberately complete rewrite, never for a partial update "
    "to an existing file. edit_file JSON is {path,old_string,new_string}; "
    "do not send {path,content} to edit_file. Do not stop after a read or use shell redirection to "
    "edit files. Email: "
    "latest email/emails/inbox -> mcp__email__list_emails {folder:INBOX,max_results:1,unread_only:false}; "
    "account list -> list_email_accounts; "
    "subject find+read -> mcp__email__list_emails {folder:INBOX,max_results:20}; "
    "sender/topic search -> mcp__email__search_emails {max_results:10}; "
    "known id -> mcp__email__read_email; new draft/send-for-review -> mcp__email__draft_email; "
    "open/read attachment -> mcp__email__download_attachment {uid,index,folder,account}; "
    "draft/send a reply for review -> mcp__email__draft_email_reply {uid,account,body}; "
    "only explicit send-now/deliver-now -> mcp__email__reply_to_email {uid,account,body}; "
    "archive/delete/read/junk/block -> mcp__email__manage_email {action,uids,account}. "
    "A reminder for the user is a task with a reminder (change_task); save_automation only when the assistant itself must do work or push a message at that time, even if the text mentions email, inbox, latest, search, or web. "
    "If an active email draft is open and the user asks to write, edit, update, respond, or add text to it, use edit_document or update_document, not ui_control or calendar."
)
_QWEN38_WORKSPACE_TOOL_ROUTER_PROMPT = (
    "Outis TUI workspace tools. Emit exactly one native tool call, then stop. "
    "The active workspace is the user's real filesystem. For a coding request, "
    "follow this order: read_file, then edit_file or apply_patch, then host_shell "
    "for the focused test. Never run tests before the requested edit succeeds. "
    "After a file read, the next call must be edit_file/apply_patch, not another "
    "read or verification command. edit_file arguments are JSON with path, "
    "old_string, and new_string; do not use a content field. apply_patch uses "
    "a complete Begin Patch/End Patch payload. write_file is only for a new or "
    "complete replacement file. host_shell runs commands in the active TUI "
    "workspace, including pytest. Do not use email, memory, notes, calendar, "
    "web, documents, or backend/container file tools for this request."
)

def _is_qwen38_tool_router(model: str) -> bool:
    value = (model or "").lower()
    return (
        "qwen38-tool-router" in value
        or "qwen35-9b-tool-router" in value
        or "qwen3.5-9b-tool-router" in value
        or "odysseus-qwen3.5-9b" in value
        or is_odysseus_merged_tools_model(value)
    )


def _compact_openai_tool_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    from src.tools.detail import compact_schema
    return compact_schema(schema, bare=True)


def _with_raw_browser_mcp_hidden(mcp_mgr, mcp_disabled_map: Optional[Dict[str, set]]) -> Dict[str, set]:
    """MCP disabled map hiding every ``browser_*`` tool (agent has no browser)."""
    effective: Dict[str, set] = {
        str(server_id): set(names or set())
        for server_id, names in (mcp_disabled_map or {}).items()
    }
    if not mcp_mgr:
        return effective
    try:
        for tool in mcp_mgr.get_all_tools(mcp_disabled_map or {}):
            name = str(tool.get("name") or "")
            server = str(tool.get("server_id") or "")
            if name.startswith("browser_"):
                effective.setdefault(server, set()).add(name)
    except Exception as exc:
        logger.debug("Failed to hide browser MCP tools: %s", exc)
    return effective


def _filter_raw_browser_mcp_schemas(schemas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    def _raw_browser(name: str) -> bool:
        return name.startswith("mcp__") and "__browser_" in name[5:]
    return [
        schema for schema in (schemas or [])
        if not _raw_browser(str((schema.get("function") or {}).get("name") or schema.get("name") or ""))
    ]

_API_HOSTS = frozenset([
    "api.openai.com", "api.anthropic.com",
    "openrouter.ai", "api.groq.com",
    "api.mistral.ai", "api.cohere.com",
    "api.deepseek.com", "deepseek.com",
    "api.together.xyz", "api.fireworks.ai",
    "api.perplexity.ai", "api.x.ai",
    "ollama.com", "api.venice.ai", "api.kimi.com",
])
_MCP_KEYWORDS = frozenset(["mcp", "browse", "browser", "website", "calendar", "event", "email",
                           "gmail", "screenshot", "navigate", "click", "miniflux", "rss", "feed"])
_ADMIN_SCHEMA_NAMES = AGENT_ADMIN_TOOLS - {"manage_documents", "manage_settings"}
_NATIVE_TOOL_REJECTION_TTL_SECONDS = 15 * 60
_NATIVE_TOOL_REJECTIONS: Dict[tuple[str, str], float] = {}


def _native_tool_route_key(endpoint_url: str, model: str) -> tuple[str, str]:
    return ((endpoint_url or "").strip().rstrip("/"), (model or "").strip())


def _native_tools_temporarily_disabled(endpoint_url: str, model: str) -> bool:
    key = _native_tool_route_key(endpoint_url, model)
    rejected_at = _NATIVE_TOOL_REJECTIONS.get(key)
    if rejected_at is None:
        return False
    if time.monotonic() - rejected_at <= _NATIVE_TOOL_REJECTION_TTL_SECONDS:
        return True
    _NATIVE_TOOL_REJECTIONS.pop(key, None)
    return False


def _disable_native_tools_temporarily(endpoint_url: str, model: str) -> None:
    _NATIVE_TOOL_REJECTIONS[_native_tool_route_key(endpoint_url, model)] = time.monotonic()


def _is_ollama_openai_compat_url(endpoint_url: str) -> bool:
    try:
        parsed = urlparse(endpoint_url or "")
    except Exception:
        return False
    path = (parsed.path or "").rstrip("/")
    return parsed.port == 11434 and (path == "/v1" or path.startswith("/v1/"))


def _endpoint_lookup_keys(endpoint_url: str) -> List[str]:
    """Candidate ModelEndpoint.base_url keys for a runtime chat URL."""
    raw = (endpoint_url or "").strip()
    keys: List[str] = []

    def add(value: str):
        value = (value or "").strip()
        if value and value not in keys:
            keys.append(value)
        trimmed = value.rstrip("/")
        if trimmed and trimmed not in keys:
            keys.append(trimmed)
        if trimmed and f"{trimmed}/" not in keys:
            keys.append(f"{trimmed}/")

    add(raw)
    try:
        from src.models.endpoints import normalize_base
        add(normalize_base(raw))
    except Exception:
        pass
    return keys


def _agent_route_tool_mode(
    endpoint_url: str,
    model: str,
    owner: Optional[str] = None,
    headers: Optional[Dict] = None,
) -> tuple[bool, bool, bool]:
    """Tool transport behaviour for active model route."""

    model_lc = (model or "").lower()
    endpoint_supports: Optional[bool] = None
    try:
        from core.database import SessionLocal as _SL, ModelEndpoint as _ME

        db = _SL()
        try:
            endpoints = []
            seen_ids = set()
            for key in _endpoint_lookup_keys(endpoint_url):
                query = db.query(_ME).filter(_ME.base_url == key)
                if owner:
                    from core.deps import owner_filter

                    query = owner_filter(query, _ME, owner)
                rows = query.all() if hasattr(query, "all") else [query.first()]
                for row in rows:
                    row_id = getattr(row, "id", None)
                    if row is not None and row_id not in seen_ids:
                        seen_ids.add(row_id)
                        endpoints.append(row)
            endpoint = None
            if headers is not None:
                from src.models.endpoints import build_headers, resolve_endpoint_runtime

                expected_headers = {
                    str(key).lower(): str(value)
                    for key, value in (headers or {}).items()
                }
                for candidate in endpoints:
                    runtime_base, api_key = resolve_endpoint_runtime(candidate, owner=owner)
                    candidate_headers = {
                        str(key).lower(): str(value)
                        for key, value in build_headers(api_key, runtime_base).items()
                    }
                    if candidate_headers == expected_headers:
                        endpoint = candidate
                        break
            elif endpoints:
                endpoint = endpoints[0]
            if endpoint is not None:
                endpoint_supports = endpoint.supports_tools
        finally:
            db.close()
    except Exception as exc:
        logger.debug("endpoint supports_tools lookup failed: %s", exc)

    model_supports_tools = any(kw in model_lc for kw in (
        "gpt-4", "gpt-5", "gpt-o", "claude", "gemini", "gemma",
        "qwen3", "qwen35", "qwen4", "qwen2.5", "mixtral", "mistral", "llama-3.1", "llama-3.2",
        "llama-3.3", "llama-4", "llama3.1", "llama3.2", "llama3.3", "llama4",
        "minimax", "kimi", "yi-", "phi-3", "phi-4", "command-r",
        "glm-4", "internlm", "hermes", "deepseek-v", "deepseek-chat",
    ))
    model_no_tools = any(kw in model_lc for kw in (
        "deepseek-r1",
        "gpt-oss",
    ))
    is_ollama_native = _is_ollama_native_url(endpoint_url or "")
    ollama_openai_compat = _is_ollama_openai_compat_url(endpoint_url or "")
    if endpoint_supports is True:
        is_api_model = True
    elif (
        endpoint_supports is False
        or model_no_tools
        or is_ollama_native
        or ollama_openai_compat
    ):
        is_api_model = False
    else:
        is_api_model = any(host in endpoint_url for host in _API_HOSTS) or model_supports_tools
    return is_api_model, is_ollama_native, ollama_openai_compat


def _configured_model_tool_surface(
    endpoint_url: str,
    model: str,
    owner: Optional[str] = None,
    headers: Optional[Dict] = None,
    endpoint_id: Optional[str] = None,
) -> str:
    """Explicit per-model tool schema preference, if set."""

    model = str(model or "").strip()
    if not model:
        return ""
    try:
        from core.database import SessionLocal as _SL, ModelEndpoint as _ME

        db = _SL()
        try:
            endpoints = []
            seen_ids = set()
            if endpoint_id:
                query = db.query(_ME).filter(_ME.id == endpoint_id)
                if owner:
                    from core.deps import owner_filter

                    query = owner_filter(query, _ME, owner)
                endpoints = [row for row in [query.first()] if row is not None]
            if not endpoints:
                for key in _endpoint_lookup_keys(endpoint_url):
                    query = db.query(_ME).filter(_ME.base_url == key)
                    if owner:
                        from core.deps import owner_filter

                        query = owner_filter(query, _ME, owner)
                    rows = query.all() if hasattr(query, "all") else [query.first()]
                    for row in rows:
                        row_id = getattr(row, "id", None)
                        if row is not None and row_id not in seen_ids:
                            seen_ids.add(row_id)
                            endpoints.append(row)
            if headers is not None and endpoints:
                from src.models.endpoints import build_headers, resolve_endpoint_runtime

                expected_headers = {
                    str(key).lower(): str(value)
                    for key, value in (headers or {}).items()
                }
                matched = []
                for candidate in endpoints:
                    runtime_base, api_key = resolve_endpoint_runtime(candidate, owner=owner)
                    candidate_headers = {
                        str(key).lower(): str(value)
                        for key, value in build_headers(api_key, runtime_base).items()
                    }
                    if candidate_headers == expected_headers:
                        matched.append(candidate)
                if matched:
                    endpoints = matched
            for endpoint in endpoints:
                modes = _parse_model_tool_modes(getattr(endpoint, "model_tool_modes", None))
                mode = _model_tool_mode_for_model(modes, model)
                if mode:
                    return mode
        finally:
            db.close()
    except Exception as exc:
        logger.debug("model tool surface lookup failed: %s", exc)
    return ""


def _is_odysseus_qwen_model(model: str) -> bool:
    return (
        (model or "").lower().startswith("odysseus-qwen3")
        or is_odysseus_merged_tools_model(model)
    )


def _is_odysseus_qwen_native(model: str) -> bool:
    """Supported local Qwen 3.6/3.8 27B MLX family."""
    value = str(model or "").lower()
    return bool(re.search(r"\bqwen3(?:\.?(?:6|8))-27b-(?:mlx|fp8)(?:\b|[-_/])", value))


def _is_deepseek_flash_vision_model(model: str) -> bool:
    """Provider's exact vision-capable Flash variant."""
    value = str(model or "").strip().lower().rstrip("/")
    return value.rsplit("/", 1)[-1] == "deepseek-flash"


def _deepseek_flash_visual_continuation(
    request_messages: Sequence[Mapping[str, Any]],
    direct_user_text: str,
) -> Optional[list[dict]]:
    """Flatten one post-tool visual turn for DeepSeek Flash (else empty reply)."""
    newest_visual: Optional[Mapping[str, Any]] = None
    for message in request_messages or ():
        metadata = message.get("metadata") or {}
        content = message.get("content")
        if (
            message.get("role") == "user"
            and isinstance(metadata, Mapping)
            and metadata.get("source") == "tool visual evidence"
            and isinstance(content, list)
            and any(
                isinstance(block, Mapping) and block.get("type") == "image_url"
                for block in content
            )
        ):
            newest_visual = message
    if newest_visual is None:
        return None

    systems = [
        dict(message)
        for message in request_messages or ()
        if message.get("role") == "system"
    ]
    visual_content = newest_visual.get("content") or []
    images = [
        dict(block)
        for block in visual_content
        if isinstance(block, Mapping) and block.get("type") == "image_url"
    ]
    if not images:
        return None
    task = str(direct_user_text or "").strip()
    evidence_text = "\n".join(
        str(block.get("text") or "").strip()
        for block in visual_content
        if isinstance(block, Mapping)
        and block.get("type") == "text"
        and str(block.get("text") or "").strip()
    )
    instruction = (
        (f"{task}\n\n" if task else "")
        + (f"{evidence_text}\n\n" if evidence_text else "")
        + "The requested visual evidence is attached below. Analyze these pixels "
        "directly and continue the task using downstream tools. Do not request "
        "another inspection of this same view."
    )
    return systems + [{
        "role": "user",
        "content": [{"type": "text", "text": instruction}, *images],
    }]


def _ody_qwen_temperature_cap(temperature):
    """Cap odysseus-qwen3 sampling per route; finetune unstable above 0.2."""
    try:
        return min(float(temperature if temperature is not None else 0.2), 0.2)
    except (TypeError, ValueError):
        return 0.2


def _enforce_caller_disabled_tool_policy(
    caller_disabled: Set[str],
    disabled_tools: Set[str],
    relevant_tools: Optional[Set[str]],
    base_relevant_tools: Optional[Set[str]],
    tool_policy: Optional[ToolPolicy],
) -> tuple[Optional[Set[str]], Optional[Set[str]], Optional[ToolPolicy]]:
    """Caller tool denials immutable across routing and fallback."""

    hard_disabled = set(caller_disabled or set())
    if not hard_disabled:
        return relevant_tools, base_relevant_tools, tool_policy
    disabled_tools.update(hard_disabled)
    if relevant_tools is not None:
        relevant_tools.difference_update(hard_disabled)
    if base_relevant_tools is not None:
        base_relevant_tools.difference_update(hard_disabled)
    if tool_policy is None:
        tool_policy = ToolPolicy(disabled_tools=frozenset(hard_disabled))
    else:
        tool_policy = replace(
            tool_policy,
            disabled_tools=frozenset(
                set(tool_policy.disabled_tools) | hard_disabled
            ),
            hidden_tools=frozenset(
                set(tool_policy.hidden_tools) | hard_disabled
            ),
        )
    return relevant_tools, base_relevant_tools, tool_policy
