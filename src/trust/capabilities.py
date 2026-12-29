"""Tool capability metadata + run-local integrity gates.
Model output requests actions; never supplies authority.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Any, Iterable, Mapping

from src.trust.approvals.scopes import CHAT_SESSION_APPROVAL_CONTEXT_MARKER
from core.tool_outcome import succeeded
from src.trust.approvals.denials import ReviewDenials
from src.trust.security import BUILTIN_EMAIL_TOOLS, is_public_blocked_tool
from src.constants import MANAGE_EMAIL_MESSAGE_ACTIONS
from src.constants import URI_SCHEME_RE
from src.constants import PLAN_TOOLS
from src.constants import WIKI_TOOL_ACTIONS, WIKI_TOOLS, WIKI_UNDO_ACTION, WIKI_WRITE_TOOLS
from src.constants import VIDEO_TOOLS
from src.constants import PROJECT_TOOL_READ_ACTIONS, PROJECT_TOOL_WRITE_ACTIONS
from src.constants import VISUAL_MAKE_TOOLS, VISUAL_TOOLS
from src.constants import ENTITY_TOOLS, ENTITY_TOOL_ACTIONS, ENTITY_WRITE_TOOLS
from src.constants import (TASK_ACTION_ALIASES, TASK_CHANGE_ACTIONS, TASK_FIND_ACTIONS,
                           TASK_ORGANISE_ACTIONS, TASK_TOOL_ACTIONS, TASK_TOOLS, TASK_WRITE_TOOLS)


class ToolEffect(str, Enum):
    READ_PUBLIC = "read_public"
    READ_WORKSPACE = "read_workspace"
    READ_PRIVATE = "read_private"
    WRITE_WORKSPACE = "write_workspace"
    WRITE_PRIVATE = "write_private"
    EXECUTE_CODE = "execute_code"
    BROKERED_NETWORK_READ = "brokered_network_read"
    NETWORK_EGRESS = "network_egress"
    EXTERNAL_SIDE_EFFECT = "external_side_effect"
    UI_SIDE_EFFECT = "ui_side_effect"
    ADMIN_CHANGE = "admin_change"
    DESTRUCTIVE = "destructive"
    USER_INTERACTION = "user_interaction"


class ResultIntegrity(str, Enum):
    SYSTEM = "system"
    WORKSPACE_UNTRUSTED = "workspace_untrusted"
    EXTERNAL_UNTRUSTED = "external_untrusted"


@dataclass(frozen=True)
class ToolCapabilities:
    effects: frozenset[ToolEffect]
    result_integrity: ResultIntegrity = ResultIntegrity.SYSTEM
    known: bool = True


def _capabilities(
    *effects: ToolEffect,
    result_integrity: ResultIntegrity = ResultIntegrity.SYSTEM,
) -> ToolCapabilities:
    return ToolCapabilities(frozenset(effects), result_integrity)


_REGISTRY: dict[str, ToolCapabilities] = {}


def _register(
    names: Iterable[str],
    *effects: ToolEffect,
    result_integrity: ResultIntegrity = ResultIntegrity.SYSTEM,
) -> None:
    capabilities = _capabilities(*effects, result_integrity=result_integrity)
    for name in names:
        if name in _REGISTRY:
            raise RuntimeError(f"Duplicate tool capability classification: {name}")
        _REGISTRY[name] = capabilities


_register(
    {"ask_user", "request_tools", "use_tool", "propose_plan", "suggest_persona", "set_delivery",
     "send_user", "update_goal", "ask_main", "continue_later"} | PLAN_TOOLS,
    ToolEffect.USER_INTERACTION,
)
_register(
    {"get_workspace", "glob", "grep", "ls", "read_file"},
    ToolEffect.READ_WORKSPACE,
    result_integrity=ResultIntegrity.WORKSPACE_UNTRUSTED,
)
_register(
    {"get_weather", "web_search", "youtube_tool"},
    ToolEffect.BROKERED_NETWORK_READ,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register(
    {"web_fetch"},
    ToolEffect.BROKERED_NETWORK_READ,
    ToolEffect.NETWORK_EGRESS,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register(
    {"inspect_media", "extract_text", "transcribe_media"},
    ToolEffect.READ_WORKSPACE,
    result_integrity=ResultIntegrity.WORKSPACE_UNTRUSTED,
)
_register(
    {"ask_lookout"},
    ToolEffect.READ_PRIVATE,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register({"manage_vault"}, ToolEffect.READ_PRIVATE)
_register({"find_entities"}, ToolEffect.READ_PRIVATE)
_register({"find_automations"}, ToolEffect.READ_PRIVATE)
_register({"find_tasks"}, ToolEffect.READ_PRIVATE)
_register({"find_wiki"}, ToolEffect.READ_PRIVATE)  # Wiki reads (untrusted pages marked by the producer)
_register({"control_automation"}, ToolEffect.WRITE_PRIVATE)
_register(
    {
        "list_email_accounts",
        "list_emails",
        "read_email",
        "scan_spam",
        "resolve_entity",
        "scan_email_unsubscribes",
        "search_chats",
        "read_chat",
        "search_emails",
        "list_sessions",
    },
    ToolEffect.READ_PRIVATE,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register(
    {"bash", "host_shell", "manage_bg_jobs", "python"},
    ToolEffect.EXECUTE_CODE,
    result_integrity=ResultIntegrity.WORKSPACE_UNTRUSTED,
)
_register(
    {"extract_archive"},
    ToolEffect.READ_WORKSPACE,
    ToolEffect.WRITE_WORKSPACE,
    result_integrity=ResultIntegrity.WORKSPACE_UNTRUSTED,
)
_register(
    {"apply_patch", "edit_file", "write_file"},
    ToolEffect.WRITE_WORKSPACE,
    result_integrity=ResultIntegrity.WORKSPACE_UNTRUSTED,
)
_register(
    {
        "create_document",
        *ENTITY_WRITE_TOOLS,
        "manage_documents",
        "manage_memory",
        *WIKI_WRITE_TOOLS,
        "manage_research",
        "manage_project",
        "manage_review",
        "manage_open_items",
        "manage_timeline",
        "manage_gallery",
        *VIDEO_TOOLS,
        "manage_storyboard",
        "manage_session",
        "manage_skills",
        "save_automation",
        "automation_settings",
        "overnight_queue",
        *TASK_WRITE_TOOLS,
        "suggest_document",
    },
    ToolEffect.WRITE_PRIVATE,
)
_register(
    {
        "create_session",
        "draft_email",
        "draft_email_reply",
    },
    ToolEffect.WRITE_PRIVATE,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register(
    {"edit_document", "update_document"},
    ToolEffect.WRITE_PRIVATE,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register(
    {"send_to_session"},
    ToolEffect.NETWORK_EGRESS,
    ToolEffect.WRITE_PRIVATE,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register(
    {"chat_with_model"},
    ToolEffect.NETWORK_EGRESS,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register(
    {"download_attachment"},
    ToolEffect.READ_PRIVATE,
    ToolEffect.WRITE_WORKSPACE,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register(
    {"text_to_speech"},
    ToolEffect.WRITE_PRIVATE,
    ToolEffect.WRITE_WORKSPACE,
    ToolEffect.EXTERNAL_SIDE_EFFECT,
)
_register({"schedule_wakeup"}, ToolEffect.USER_INTERACTION)
_register(
    {"delegate_task"},
    ToolEffect.NETWORK_EGRESS,
    ToolEffect.WRITE_WORKSPACE,
    ToolEffect.WRITE_PRIVATE,
    ToolEffect.EXECUTE_CODE,
    ToolEffect.EXTERNAL_SIDE_EFFECT,
    ToolEffect.ADMIN_CHANGE,
    ToolEffect.DESTRUCTIVE,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register(set(VISUAL_TOOLS), ToolEffect.WRITE_PRIVATE)
_register({"time_calc"}, ToolEffect.READ_PUBLIC)
_register(
    {"install_packages"},
    ToolEffect.EXECUTE_CODE,
    ToolEffect.NETWORK_EGRESS,
    ToolEffect.WRITE_PRIVATE,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register(
    {"edit_image", "generate_image", "trigger_research"},
    ToolEffect.NETWORK_EGRESS,
    ToolEffect.WRITE_PRIVATE,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register(
    {
        "manage_email",
        "reply_to_email",
        "send_email",
        "unsubscribe_email",
    },
    ToolEffect.EXTERNAL_SIDE_EFFECT,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register({"find_issues"}, ToolEffect.READ_PRIVATE, result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED)
_register({"change_issue"}, ToolEffect.WRITE_PRIVATE, ToolEffect.EXTERNAL_SIDE_EFFECT,
          result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED)
_register(
    {"ui_control"},
    ToolEffect.UI_SIDE_EFFECT,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_register(
    {
        "api_call",
        "app_api",
        "manage_models",
        "manage_mcp",
        "manage_settings",
        "manage_tokens",
        "manage_webhooks",
    },
    ToolEffect.ADMIN_CHANGE,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)


TOOL_CAPABILITIES: Mapping[str, ToolCapabilities] = MappingProxyType(dict(_REGISTRY))
KNOWN_CAPABILITY_TOOLS = frozenset(TOOL_CAPABILITIES)

_UNKNOWN_CAPABILITIES = _capabilities(
    ToolEffect.READ_PRIVATE,
    ToolEffect.WRITE_WORKSPACE,
    ToolEffect.WRITE_PRIVATE,
    ToolEffect.EXECUTE_CODE,
    ToolEffect.NETWORK_EGRESS,
    ToolEffect.EXTERNAL_SIDE_EFFECT,
    ToolEffect.ADMIN_CHANGE,
    ToolEffect.DESTRUCTIVE,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_UNKNOWN_CAPABILITIES = ToolCapabilities(
    _UNKNOWN_CAPABILITIES.effects,
    _UNKNOWN_CAPABILITIES.result_integrity,
    known=False,
)
_BROKERED_READ_CAPABILITIES = _capabilities(
    ToolEffect.BROKERED_NETWORK_READ,
    result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
)
_BROKERED_READ_TOOLS = frozenset({"youtube_tool"})


def capabilities_for_tool(tool_name: Any) -> ToolCapabilities:
    """Deterministic capabilities; malformed/unknown tools fail high."""
    if not isinstance(tool_name, str) or not tool_name:
        return _UNKNOWN_CAPABILITIES
    capabilities = TOOL_CAPABILITIES.get(tool_name)
    if capabilities is not None:
        return capabilities
    if tool_name.startswith("mcp__email__"):
        bare_name = tool_name[len("mcp__email__"):]
        capabilities = TOOL_CAPABILITIES.get(bare_name)
        if bare_name in BUILTIN_EMAIL_TOOLS and capabilities is not None:
            return capabilities
    if tool_name in _BROKERED_READ_TOOLS:
        return _BROKERED_READ_CAPABILITIES
    return _UNKNOWN_CAPABILITIES


_PRIVATE_ACTION_READS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "find_entities": frozenset(ENTITY_TOOL_ACTIONS["find_entities"]),
        **{t: frozenset() for t in ENTITY_WRITE_TOOLS},
        "manage_documents": frozenset({"list", "read", "view", "open", "get", "comments",
                                       "diff"}),
        "manage_memory": frozenset({"list", "search", "sources"}),
        "find_wiki": WIKI_TOOL_ACTIONS["find_wiki"],
        "write_wiki": frozenset(),
        "organise_wiki": frozenset({"lint"}),
        "file_to_wiki": frozenset({"okf_export"}),
        "wiki_canvas": frozenset({"canvas"}),
        "find_tasks": frozenset(TASK_FIND_ACTIONS),
        **{t: frozenset() for t in TASK_WRITE_TOOLS},
        "manage_research": frozenset({"list", "read", "open", "view", "get", "status", "sources",
                                      "findings", "proposals"}),
        "manage_project": PROJECT_TOOL_READ_ACTIONS,
        "manage_review": frozenset({"queue", "pack", "issues", "guide", "table"}),
        "manage_open_items": frozenset({"query"}),
        "manage_timeline": frozenset({"list"}),
        "manage_gallery": frozenset({"albums", "list"}),
        "edit_video": frozenset({"help", "get", "list", "validate", "media"}),
        "render_video": frozenset({"status", "chapters", "draft"}),
        "find_cuts": frozenset({"probe", "scenes", "silences", "loudness", "sfx"}),
        "manage_storyboard": frozenset({"help", "list", "read", "history", "changes"}),
        "manage_session": frozenset({"list", "switch", "open", "select", "view"}),
        "manage_skills": frozenset({"list", "index", "view", "view_ref", "search"}),
        "save_automation": frozenset({"preview"}),
        "automation_settings": frozenset({"get"}),
        "find_automations": frozenset({"list", "get", "versions", "audit", "starters"}),
        "overnight_queue": frozenset({"list"}),
        "manage_email": frozenset({"list_blocked"}),
        "manage_models": frozenset({"models", "hosts", "roles"}),
        "manage_mcp": frozenset({"list", "list_tools"}),
        "manage_tokens": frozenset({"list"}),
        "manage_webhooks": frozenset({"list"}),
        "manage_settings": frozenset({"list", "get", "list_tools", "open"}),
        "install_packages": frozenset({"list", "info"}),
    }
)

_PRIVATE_ACTION_WRITES: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        **{t: frozenset(ENTITY_TOOL_ACTIONS[t]) for t in ENTITY_WRITE_TOOLS},
        "manage_documents": frozenset({"delete", "tidy", "comment_reply", "comment_resolve", "comment_reopen",
                                       "bulk_move",
                                       "to_wiki",
                                       "import",
                                       "export"}),
        "manage_memory": frozenset({"add", "edit", "delete", "dedupe", "fold"}),
        "write_wiki": WIKI_TOOL_ACTIONS["write_wiki"] | {WIKI_UNDO_ACTION},
        "organise_wiki": (WIKI_TOOL_ACTIONS["organise_wiki"] - {"lint"}) | {WIKI_UNDO_ACTION},
        "file_to_wiki": (WIKI_TOOL_ACTIONS["file_to_wiki"] - {"okf_export"}) | {WIKI_UNDO_ACTION},
        "wiki_canvas": frozenset({"canvas_edit", WIKI_UNDO_ACTION}),
        "change_task": frozenset(TASK_CHANGE_ACTIONS),
        "organise_tasks": frozenset(TASK_ORGANISE_ACTIONS),
        "manage_research": frozenset({"answer", "draft", "dig", "revise", "set_source", "pin", "unpin",
                                      "archive", "unarchive", "delete"}),
        "manage_project": PROJECT_TOOL_WRITE_ACTIONS,
        "manage_review": frozenset({"mark", "move_section", "close", "checks", "walk", "confirm", "correct",
                                    "ripple", "ripple_apply", "clear_issues",
                                    "restore_issues"}),
        "manage_open_items": frozenset({"tick", "untick", "answer", "move", "schedule", "unschedule"}),
        "manage_timeline": frozenset({"add", "update", "remove", "set_status", "schedule", "unschedule"}),
        "manage_gallery": frozenset({"create", "add", "remove", "trash"}),
        "edit_video": frozenset({"save", "open"}),
        "render_video": frozenset({"render", "cancel", "thumbnail"}),
        "find_cuts": frozenset({"beats"}),
        "manage_storyboard": frozenset({"new", "seed", "update", "save", "restore", "save_as", "duplicate", "rename", "delete", "undelete", "refresh_preview"}),
        "manage_session": frozenset(
            {
                "rename",
                "archive",
                "unarchive",
                "delete",
                "important",
                "unimportant",
                "truncate",
                "fork",
            }
        ),
        "manage_skills": frozenset({"add", "edit", "patch", "publish", "delete"}),
        "save_automation": frozenset({"create", "edit"}),
        "automation_settings": frozenset({"set"}),
        "overnight_queue": frozenset({"add", "cancel"}),
        "manage_email": frozenset(MANAGE_EMAIL_MESSAGE_ACTIONS) | {"block", "unblock"},
        "manage_models": frozenset({"add_host", "delete_host", "enable", "disable"}),
        "manage_mcp": frozenset({"add", "delete", "enable", "disable", "reconnect"}),
        "manage_settings": frozenset(
            {"set", "delete", "reset", "disable_tool", "enable_tool"}
        ),
        "manage_tokens": frozenset({"create", "delete"}),
        "manage_webhooks": frozenset({"add", "delete", "enable", "disable"}),
        "install_packages": frozenset({"install"}),
    }
)

_ACTION_DESTRUCTIVE: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "change_entity": frozenset({"delete", "archive", "merge"}),
        "entity_facts": frozenset({"remove_fact", "remove_alias"}),
        "link_entities": frozenset({"unlink", "unrelate"}),
        "manage_email": frozenset({"delete"}),
        "manage_documents": frozenset({"delete", "tidy"}),
        "manage_models": frozenset({"delete_host"}),
        "manage_bg_jobs": frozenset({"kill", "stop", "cancel", "terminate"}),
        "manage_memory": frozenset({"delete"}),
        "manage_mcp": frozenset({"delete"}),
        "organise_wiki": frozenset({"delete"}),
        "manage_project": frozenset({"delete"}),
        "change_task": frozenset({"delete"}),
        "organise_tasks": frozenset({"delete_list", "delete_template", "delete_folder", "delete_filter"}),
        "manage_open_items": frozenset({"unschedule"}),
        "manage_timeline": frozenset({"unschedule"}),
        "manage_gallery": frozenset({"trash"}),
        "manage_research": frozenset({"delete"}),
        "manage_session": frozenset({"delete", "truncate"}),
        "manage_settings": frozenset({"delete", "reset"}),
        "manage_skills": frozenset({"delete"}),
        "control_automation": frozenset({"delete"}),
        "manage_tokens": frozenset({"delete"}),
        "manage_webhooks": frozenset({"delete"}),
    }
)

_ACTION_EGRESS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "manage_research": frozenset({"answer", "dig", "revise"}),
    }
)

_ACTION_DEFAULTS: Mapping[str, str] = MappingProxyType(
    {
        "manage_documents": "list",
        "manage_research": "list",
        "manage_project": "status",
        "manage_review": "queue",
        "manage_open_items": "query",
        "manage_timeline": "list",
        "manage_gallery": "albums",
        "edit_video": "help", "render_video": "render", "find_cuts": "probe",
        "manage_storyboard": "help",
        "find_automations": "list",
        "overnight_queue": "list",
        "find_tasks": "today",
        "install_packages": "install",
    }
)

_ACTION_ALIASES: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {
        "manage_research": MappingProxyType(
            {"answers": "answer", "skip": "answer", "regenerate": "draft", "new_draft": "draft",
             "redraft": "draft", "dig_deeper": "dig", "deeper": "dig", "source": "set_source",
             "classify": "set_source", "override": "set_source", "save": "pin", "remove": "delete",
             "proposal": "proposals", "research_more": "revise", "more": "revise", "revision": "revise"}
        ),
        **{tool: MappingProxyType({k: v for k, v in TASK_ACTION_ALIASES.items() if v in actions}
                                  | ({"use_template": "add"} if tool == "change_task" else {}))
           for tool, actions in TASK_TOOL_ACTIONS.items()},
    }
)

_LINE_ACTION_TOOLS = frozenset({"manage_memory", "manage_session"})


def _action_from_content(tool_name: str, content: Any) -> str | None:
    """Action discriminator, same input shapes as tools."""
    if isinstance(content, Mapping):
        payload: Any = dict(content)
    elif isinstance(content, str):
        raw = content.strip()
        if tool_name in _LINE_ACTION_TOOLS and raw and not raw.startswith("{"):
            return raw.splitlines()[0].strip().replace("-", "_").casefold() or None
        try:
            payload = json.loads(raw) if raw else {}
        except (TypeError, ValueError):
            return None
    else:
        payload = {}

    if not isinstance(payload, dict):
        return None
    if (
        len(payload) == 1
        and isinstance(payload.get("body"), dict)
        and "action" in payload["body"]
    ):
        payload = payload["body"]

    if tool_name in ENTITY_TOOLS:
        from src.entities.tool_args import entity_action
        return entity_action(tool_name, payload) or None
    if tool_name == "automation_settings":
        return "get" if set(payload) <= {"automation_id", "action"} else "set"
    if tool_name in WIKI_TOOLS:
        from src.tools import wiki_actions
        return wiki_actions.resolve(tool_name, payload) or None
    action = payload.get("action")
    if (not isinstance(action, str) or not action.strip()) and tool_name in VIDEO_TOOLS:
        from src.tools.video_actions import infer_action
        action = infer_action(tool_name, payload) or None
    if not isinstance(action, str) or not action.strip():
        action = _ACTION_DEFAULTS.get(tool_name)
    if not action:
        return None
    normalized = action.strip().replace("-", "_").casefold()
    return _ACTION_ALIASES.get(tool_name, {}).get(normalized, normalized)


def _reply_is_public(content: Any) -> bool:
    payload = content
    if isinstance(content, str):
        try:
            payload = json.loads(content) if content.strip() else {}
        except (TypeError, ValueError):
            return True
    if not isinstance(payload, Mapping):
        return True
    from src.documents.comments import shared_publicly
    return shared_publicly(payload.get("document_id") or payload.get("id"), payload.get("comment_id"))


def _visual_help_call(content: Any) -> bool:
    """Visual tool reference call: template=help (list / templates / ?), or ``about`` with nothing to render;
    never one with an ``action`` (shared with src/tools/impl/visuals.is_help_call)."""
    from src.constants import VISUAL_BUILD_KEYS, VISUAL_HELP_TEMPLATES
    payload = content
    if isinstance(content, str):
        try:
            payload = json.loads(content) if content.strip() else {}
        except (TypeError, ValueError):
            return False
    if not isinstance(payload, Mapping) or str(payload.get("action") or "").strip():
        return False
    if str(payload.get("template") or "").strip().lower() in VISUAL_HELP_TEMPLATES:
        return True
    return bool(str(payload.get("about") or "").strip()) and not any(
        payload.get(k) not in (None, "", {}, []) for k in VISUAL_BUILD_KEYS)


def _visual_library_read(tool_name: str, content: Any) -> bool:
    """find_visual list / show / search (also its old list_* / show_* names, and no action = list or show);
    animate_puppets split_image (piece boxes, nothing saved)."""
    payload = content
    if isinstance(content, str):
        try:
            payload = json.loads(content) if content.strip() else {}
        except (TypeError, ValueError):
            return False
    if not isinstance(payload, Mapping):
        return False
    action = str(payload.get("action") or "").strip().lower()
    if tool_name == "animate_puppets":
        return action == "split_image"
    return tool_name == "find_visual" and (action in ("", "list", "show", "search", "list_library")
                                           or action.startswith(("list_", "show_")))


def _visual_generates(content: Any) -> bool:
    """Visual tool args holding {"generate": prompt} anywhere (twin of src/gallery/visual_generate.wants)."""
    payload = content
    if isinstance(content, str):
        try:
            payload = json.loads(content) if content.strip() else {}
        except (TypeError, ValueError):
            return False

    def has(v, depth=0):
        if depth > 12:
            return False
        if isinstance(v, Mapping):
            g = v.get("generate")
            return isinstance(g, str) and bool(g.strip()) or any(has(x, depth + 1) for x in v.values())
        return isinstance(v, list) and any(has(x, depth + 1) for x in v)
    return has(payload)


def project_tasks_call(content: Any) -> bool:
    """A ``manage_project`` create that also adds tasks."""
    payload = content
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (TypeError, ValueError):
            return False
    if not isinstance(payload, Mapping):
        return False
    many = payload.get("projects")
    return any(isinstance(p, Mapping) and bool(p.get("tasks"))
               for p in [payload, *(many if isinstance(many, list) else [])])


def undoes(content: Any) -> bool:
    """Non-empty ``undo`` argument: tools run it before their action."""
    from src.tools.wiki_actions import payload
    return payload(content).get("undo") not in (None, "", False, [], {})


def capabilities_for_action(tool_name: Any, content: Any) -> ToolCapabilities:
    """Classify sealed multiplexed action; ambiguous fails high. ``undo`` = a write, whatever the action."""
    caps = _action_capabilities(tool_name, content)
    if isinstance(tool_name, str) and undoes(content):
        caps = ToolCapabilities(frozenset(set(caps.effects) | {ToolEffect.WRITE_PRIVATE}), caps.result_integrity,
                                known=caps.known)
    if tool_name in ("change_task", "organise_tasks") or tool_name == "manage_project" and project_tasks_call(content):
        payload = content
        if isinstance(payload, str):
            try:
                payload = json.loads(payload) if payload.strip().startswith("{") else None
            except (TypeError, ValueError):
                payload = None
        from src.integrations.forge_issues_sync import agent_write_publishes
        if agent_write_publishes(tool_name, payload):
            return ToolCapabilities(frozenset(set(caps.effects) | {ToolEffect.EXTERNAL_SIDE_EFFECT}),
                                    caps.result_integrity, known=caps.known)
    return caps


def _action_capabilities(tool_name: Any, content: Any) -> ToolCapabilities:
    base = capabilities_for_tool(tool_name)
    if not isinstance(tool_name, str):
        return base

    # Visual help (template=help / about) is reference text (no file): a read, never reviewed.
    if tool_name in VISUAL_TOOLS and (_visual_help_call(content) or _visual_library_read(tool_name, content)):
        return _capabilities(ToolEffect.READ_PRIVATE)
    if tool_name in VISUAL_MAKE_TOOLS and _visual_generates(content):
        gen = capabilities_for_tool("generate_image")
        return ToolCapabilities(frozenset(set(base.effects) | set(gen.effects)), gen.result_integrity,
                                known=base.known)

    if tool_name == "delegate_task":
        payload = content
        if isinstance(payload, str):
            raw = payload.strip()
            try:
                payload = json.loads(raw) if raw.startswith("{") else {}
            except (TypeError, ValueError):
                payload = {}
        _act = str((payload or {}).get("action") or "").strip().lower() if isinstance(payload, Mapping) else ""
        _sync = isinstance(payload, Mapping) and (payload.get("wait") is True
                                                  or str(payload.get("wait") or "").lower() == "true")
        _integrity = ResultIntegrity.EXTERNAL_UNTRUSTED if _sync else ResultIntegrity.SYSTEM
        if _act in ("status", "wait", "stop", "result", "list", "check", "cancel", "get", "show", "steer", "answer",
                    "message", "continue", "resume"):
            return ToolCapabilities(frozenset({ToolEffect.USER_INTERACTION}), ResultIntegrity.SYSTEM,
                                    known=base.known)
        tools = (payload or {}).get("tools") if isinstance(payload, Mapping) else None
        if isinstance(tools, str):
            tools = [t for t in tools.replace(";", ",").split(",")]
        names = [str(t).strip() for t in tools or () if str(t or "").strip()] if isinstance(tools, (list, tuple)) else []
        if not names or "delegate_task" in names:
            return base
        effects = {ToolEffect.NETWORK_EGRESS}
        for name in names:
            effects |= set(capabilities_for_tool(name).effects)
        return ToolCapabilities(frozenset(effects), _integrity, known=base.known)

    if tool_name == "ask_lookout":
        payload = content
        if isinstance(payload, str):
            raw = payload.strip()
            try:
                payload = json.loads(raw) if raw.startswith("{") else {}
            except (TypeError, ValueError):
                payload = {}
        escalate = payload.get("escalate") if isinstance(payload, Mapping) else None
        if escalate is True or str(escalate or "").strip().lower() in {"true", "1", "yes"}:
            return ToolCapabilities(frozenset(set(base.effects) | {ToolEffect.NETWORK_EGRESS}),
                                    base.result_integrity, known=base.known)
        return base

    if tool_name == "text_to_speech":
        payload = content
        if isinstance(payload, str):
            raw = payload.strip()
            try:
                payload = json.loads(raw) if raw.startswith("{") else {}
            except (TypeError, ValueError):
                payload = {}
        deliver = str((payload or {}).get("deliver") or "chat").strip().lower() if isinstance(payload, Mapping) else "chat"
        if deliver == "chat":
            return ToolCapabilities(frozenset({ToolEffect.WRITE_PRIVATE}), base.result_integrity, known=base.known)
        if deliver == "file":
            return ToolCapabilities(frozenset({ToolEffect.WRITE_WORKSPACE}), base.result_integrity, known=base.known)
        return base

    if tool_name == "web_fetch":
        payload = content
        raw = content.strip() if isinstance(content, str) else ""
        if isinstance(payload, str):
            try:
                payload = json.loads(raw) if raw.startswith("{") else {}
            except (TypeError, ValueError):
                payload = {}
        if not isinstance(payload, Mapping):
            payload = {}
        if "urls" not in payload and str(payload.get("mode") or "").strip().lower() == "snapshot":
            saved = (ToolEffect.WRITE_PRIVATE if str(payload.get("save_to") or "").strip().lower() == "wiki"
                     else ToolEffect.WRITE_WORKSPACE)
            return ToolCapabilities(frozenset(set(base.effects) | {saved}), base.result_integrity, known=base.known)
        if "urls" not in payload and payload.get("save") and str(payload.get("mode") or "").strip().lower() == "images":
            saved = (ToolEffect.WRITE_WORKSPACE if str(payload.get("save_to") or "").strip().lower() == "workspace"
                     else ToolEffect.WRITE_PRIVATE)
            return ToolCapabilities(frozenset(set(base.effects) | {saved}), base.result_integrity, known=base.known)
        if tool_name == "web_fetch" and "urls" in payload:
            urls = payload["urls"]
            sources = []
            if isinstance(urls, list):
                for item in urls:
                    source = item.get("url") if isinstance(item, Mapping) else item
                    sources.append(str(source or "").strip())
        else:
            source = payload.get("url") or payload.get("path") or ""
            sources = [str(source or "").strip() or raw.split("\n", 1)[0].strip()]
        # Match readers' local selectors without opening files; mixed batch keeps network.  /workspace path =
        # local read; other paths fail closed.
        from src.trust.url_safety import local_workspace_path
        local = [local_workspace_path(source) is not None for source in sources]
        maybe_local = [not is_local and (source.startswith("/") or source.lower().startswith("file:"))
                       for source, is_local in zip(sources, local)]
        if any(local) or any(maybe_local):
            effects = {ToolEffect.READ_WORKSPACE}
            if not all(local):
                effects.update(base.effects)
            return ToolCapabilities(
                frozenset(effects),
                ResultIntegrity.WORKSPACE_UNTRUSTED if all(local) else base.result_integrity,
                known=base.known,
            )
        if sources and all(sources) and (
            payload.get("digest") is True
            or all(re.search(r"(?:\.pdf(?:[?#]|$)|arxiv\.org/pdf/)", s, re.IGNORECASE) for s in sources)
        ):
            return _BROKERED_READ_CAPABILITIES

    if tool_name == "extract_text":
        payload = content
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except (TypeError, ValueError):
                payload = None
        if isinstance(payload, Mapping) and re.fullmatch(
            URI_SCHEME_RE + r'attachment/[A-Za-z0-9_-]+(?:\.[A-Za-z0-9]+)?', str(payload.get('path') or '')
        ):
            return _capabilities(ToolEffect.READ_PRIVATE,
                                 result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED)

    if tool_name in ("inspect_media", "transcribe_media"):
        payload: Any = content
        if isinstance(payload, str):
            try:
                payload = json.loads(payload) if payload.strip() else {}
            except (TypeError, ValueError):
                payload = {}
        if isinstance(payload, Mapping) and any(
            payload.get(key) not in (None, "", [], {})
            for key in ("output_path", "export_path", "exports", "export")
        ):
            return ToolCapabilities(
                frozenset(set(base.effects) | {ToolEffect.WRITE_WORKSPACE}),
                base.result_integrity,
                known=base.known,
            )

    if tool_name.startswith("mcp__email__") and tool_name[len("mcp__email__"):] in BUILTIN_EMAIL_TOOLS:
        tool_name = tool_name[len("mcp__email__"):]
    action = _action_from_content(tool_name, content)
    destructive = action in _ACTION_DESTRUCTIVE.get(tool_name, ())
    if tool_name not in _PRIVATE_ACTION_READS:
        if not destructive:
            return base
        return ToolCapabilities(
            frozenset(set(base.effects) | {ToolEffect.DESTRUCTIVE}),
            base.result_integrity,
            known=base.known,
        )
    if action in _PRIVATE_ACTION_READS[tool_name]:
        return _capabilities(
            ToolEffect.READ_PRIVATE,
            result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
        )
    if tool_name == "manage_documents" and action == "comment_reply" and _reply_is_public(content):
        return ToolCapabilities(
            frozenset(set(base.effects) | {ToolEffect.WRITE_PRIVATE, ToolEffect.EXTERNAL_SIDE_EFFECT}),
            ResultIntegrity.EXTERNAL_UNTRUSTED,
            known=base.known,
        )
    if action in _PRIVATE_ACTION_WRITES.get(tool_name, ()):
        effects = set(base.effects)
        if destructive:
            effects.add(ToolEffect.DESTRUCTIVE)
        if action in _ACTION_EGRESS.get(tool_name, ()):
            effects.add(ToolEffect.NETWORK_EGRESS)
        return ToolCapabilities(
            frozenset(effects),
            ResultIntegrity.EXTERNAL_UNTRUSTED,
            known=base.known,
        )

    return _capabilities(
        ToolEffect.READ_PRIVATE,
        ToolEffect.WRITE_PRIVATE,
        result_integrity=ResultIntegrity.EXTERNAL_UNTRUSTED,
    )


def tool_result_is_successful(result: Any) -> bool:
    """Did result introduce successful tool output?  the one rule, ``src.tools.outcome.succeeded``."""
    return succeeded(result)


_WIKI_TRUSTABLE_READS = frozenset({"read", "search", "find", "graph", "daily", "list", "map", "overview",
                                   "canvas",
                                   "manual",
                                   "format"})


def _vault_read_is_trusted(tool_name: Any, result: Mapping[str, Any], content: Any) -> bool:
    if tool_name not in WIKI_TOOLS:
        return False
    own_error = (result.get("vault_own_error") is True and set(result) <= {"error", "exit_code", "vault_own_error"})
    if result.get("vault_trusted_result") is not True and not own_error:
        return False
    if (result.get("error") and not own_error) or result.get("untrusted_content"):
        return False
    try:
        action = _action_from_content(tool_name, content)
    except Exception:
        return False
    return action in _WIKI_TRUSTABLE_READS


def _memory_read_is_trusted(tool_name: Any, result: Mapping[str, Any], content: Any) -> bool:
    """Memory list/search of only user/approved/clean memories: no arm."""
    if tool_name != "manage_memory" or result.get("memory_trusted_result") is not True:
        return False
    if result.get("error") or result.get("untrusted_content"):
        return False
    try:
        action = _action_from_content(tool_name, content)
    except Exception:
        return False
    return action in {"list", "search"}


def _skill_read_is_trusted(tool_name: Any, result: Mapping[str, Any], content: Any) -> bool:
    """Skill read not from outside content (``skill_trusted_result``): no arm."""
    if tool_name != "manage_skills" or result.get("skill_trusted_result") is not True:
        return False
    if result.get("error") or result.get("untrusted_content"):
        return False
    try:
        action = _action_from_content(tool_name, content)
    except Exception:
        return False
    return action in {"list", "index", "view", "view_ref", "search"}


OWN_DATA_RESULT_TOOLS = frozenset({
    "find_automations", "save_automation", "automation_settings", "control_automation",
    *TASK_TOOLS, *ENTITY_TOOLS, "resolve_entity",
    "manage_documents", "get_weather", "ask_lookout",
    "manage_gallery",
    *VIDEO_TOOLS,
    "manage_storyboard",
    "create_document", "update_document", "edit_document",
    "read_file",
    "manage_research",
    *WIKI_TOOLS,
    "search_chats",
    # Timeline read; untrusted entries flag the result.
    "manage_timeline",
    "ui_control",
})


def tool_result_is_own_data(tool_name: Any, result: Any) -> bool:
    """owner's own data per producer, no error, no ``untrusted_content``."""
    return (isinstance(result, Mapping) and tool_name in OWN_DATA_RESULT_TOOLS
            and result.get("own_data_result") is True
            and not result.get("untrusted_content") and not result.get("error"))


# Fetch refused before reading = app text; marks nothing.
_NOTHING_READ_TOOLS = frozenset({"web_fetch"})


def tool_result_read_nothing(tool_name: Any, result: Any) -> bool:
    """Server refused fetch before reading outside content."""
    return (tool_name in _NOTHING_READ_TOOLS and isinstance(result, dict)
            and result.get("nothing_read") is True
            and result.get("untrusted_content") is not True
            and result.get("exit_code") not in (None, 0))


def tool_result_should_arm_gate(
    tool_name: Any,
    result: Any,
    content: Any = None,
) -> bool:
    """Did result introduce non-system content to model?
    Failure never makes payload trusted (error bodies = attacker input).
    """
    if not isinstance(result, dict):
        return False
    if result.get("blocked") or result.get("approval_required"):
        return False
    # trusted-source result never arms (src/trust/source_trust.py).
    from src.trust.source_trust import outside_item, result_trusted
    if result_trusted(tool_name, result, content):
        return False
    if outside_item(tool_name, result, content):
        return True
    if result.get("untrusted_content") is True:
        return True
    if tool_result_read_nothing(tool_name, result):
        return False
    if tool_result_is_own_data(tool_name, result):
        return False
    if _vault_read_is_trusted(tool_name, result, content):
        return False
    if _memory_read_is_trusted(tool_name, result, content):
        return False
    if _skill_read_is_trusted(tool_name, result, content):
        return False
    capabilities = capabilities_for_action(tool_name, content)
    if capabilities.result_integrity is ResultIntegrity.SYSTEM:
        return False
    if tool_result_is_successful(result):
        return True
    non_content_keys = frozenset(
        {
            "approval_required",
            "blocked",
            "exit_code",
            "policy",
            "success",
            "untrusted_content",
        }
    )
    return any(
        key not in non_content_keys and value not in (None, "", [], {}, ())
        for key, value in result.items()
    )


AGENT_NOTEBOOK_TOOLS = frozenset({"propose_plan"}) | PLAN_TOOLS | WIKI_TOOLS

POST_EXTERNAL_BLOCKED_EFFECTS = frozenset(
    {
        ToolEffect.EXECUTE_CODE,
        ToolEffect.NETWORK_EGRESS,
        ToolEffect.EXTERNAL_SIDE_EFFECT,
        ToolEffect.ADMIN_CHANGE,
        ToolEffect.DESTRUCTIVE,
    }
)

TRASH_BACKED_DELETES: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "change_entity": frozenset({"delete", "archive", "merge"}),
        "manage_documents": frozenset({"delete"}),
        "manage_memory": frozenset({"delete"}),
        "organise_wiki": frozenset({"delete"}),
        "change_task": frozenset({"delete"}),
        "organise_tasks": frozenset({"delete_list", "delete_folder", "delete_filter"}),
        "manage_research": frozenset({"delete"}),
        "manage_session": frozenset({"delete"}),
        "manage_skills": frozenset({"delete"}),
        "control_automation": frozenset({"delete"}),
        "manage_open_items": frozenset({"unschedule"}),
        "manage_timeline": frozenset({"unschedule"}),
        "manage_gallery": frozenset({"trash"}),
    }
)


def boundary_effects(tool_name: Any, content: Any = None,
                     capabilities: "ToolCapabilities | None" = None) -> frozenset:
    """Effects crossing the exfiltration boundary (reviewer after outside content)."""
    caps = capabilities if capabilities is not None else capabilities_for_action(tool_name, content)
    effects = set(caps.effects)
    if isinstance(tool_name, str) and tool_name in _PRIVATE_ACTION_READS:
        action = _action_from_content(tool_name, content)
        if action not in _PRIVATE_ACTION_READS[tool_name] and action not in _PRIVATE_ACTION_WRITES.get(tool_name, ()):
            effects |= capabilities_for_tool(tool_name).effects
    effects &= POST_EXTERNAL_BLOCKED_EFFECTS
    if ToolEffect.EXECUTE_CODE in effects:
        try:
            from src.trust.approvals.reviewer import sandbox_shell
            if sandbox_shell(tool_name, content):
                effects.discard(ToolEffect.EXECUTE_CODE)
        except Exception:
            pass
    if ToolEffect.DESTRUCTIVE in effects and isinstance(tool_name, str):
        if _action_from_content(tool_name, content) in TRASH_BACKED_DELETES.get(tool_name, ()):
            effects.discard(ToolEffect.DESTRUCTIVE)
    if tool_name == "install_packages" and _action_from_content(tool_name, content) == "install":
        effects |= {ToolEffect.EXECUTE_CODE, ToolEffect.NETWORK_EGRESS}
    return frozenset(effects)


TOOL_APPROVAL_GATE_ENABLED = (
    str(os.getenv("OUTIS_TOOL_APPROVAL_GATE", "1")).strip().lower()
    not in {"0", "false", "no", "off"}
)


@dataclass(frozen=True)
class ToolGateDecision:
    allowed: bool
    reason: str | None = None
    # Automation call outside its tools with "refuse": blocked, no review/card.
    refused: bool = False
    # Held for reviewer only despite chat grant; never a card.
    granted: bool = False
    family: bool = False
    cross_folder: bool = False
    vault_review: bool = False
    package_review: bool = False
    grant_clean: bool = False
    mcp_rule: str = ""


_EXTERNAL_MESSAGE_SOURCES = frozenset(
    {
        "injected research context",
        "prefetched search context",
        "research context",
        "web search results",
        "youtube transcript",
    }
)
_EXTERNAL_MESSAGE_SOURCE_PREFIXES = ("web page:",)
# Untrusted open editor document; arms its turn, read-only allowance.
OPEN_DOCUMENT_OUTSIDE_LABEL = "open document from outside content"
_CONTROL_PLANE_CONTEXT_SOURCES = frozenset(
    {
        "skills",
        "skills (from outside content)",
        "client runtime context",
        "backend runtime context",
        "integrations",
        "mcp tools",
        "agents.md",
        "active editor document",
        OPEN_DOCUMENT_OUTSIDE_LABEL,
        "email writing style",
        "current chat uploaded files",
        "saved memory: minimal context",
        "recent tool context",
    }
)
_SERVER_OWNED_CONTEXT_SOURCES = frozenset(
    {
        "skills",
        "client runtime context",
        "backend runtime context",
        "integrations",
        "email writing style",
    }
)

_URL_FETCH_TOOLS = frozenset({"web_fetch"})


def _fetch_urls(tool_name: str, content: Any) -> list[str]:
    """http(s) URLs a web_fetch call asks for (single, batch, digest)."""
    payload = content
    raw = content.strip() if isinstance(content, str) else ""
    if isinstance(payload, str):
        try:
            payload = json.loads(raw) if raw.startswith("{") else None
        except (TypeError, ValueError):
            payload = None
    found: list[Any] = []
    if isinstance(payload, Mapping):
        found.append(payload.get("url"))
        urls = payload.get("urls")
        if isinstance(urls, str):
            urls = [urls]
        if isinstance(urls, (list, tuple)):
            found.extend(item.get("url") if isinstance(item, Mapping) else item for item in urls)
        save = payload.get("save")
        found.extend(s for s in (save if isinstance(save, (list, tuple)) else [save])
                     if isinstance(s, str) and "://" in s)
        steps = payload.get("steps")
        if isinstance(steps, (list, tuple)):
            found.extend(step.get("follow") for step in steps
                         if isinstance(step, Mapping) and isinstance(step.get("follow"), str)
                         and "://" in step["follow"])
    elif raw:
        found.extend(raw.split())
    from src.trust.url_safety import normalize_fetch_url
    out = []
    for value in found:
        if not isinstance(value, str):
            continue
        if value.strip().startswith("/workspace/"):
            continue
        url = normalize_fetch_url(value)
        if url:
            out.append(url)
    return out


_SEEN_URL_RE = re.compile(r"https?://[^\s<>\"'`\\\]\[(){}|^]+", re.IGNORECASE)
_SEEN_URL_TRAILING = ".,;:!?*'\""


def _iter_strings(value: Any, depth: int = 0):
    if depth > 8:
        return
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _iter_strings(item, depth + 1)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _iter_strings(item, depth + 1)


def urls_in(value: Any) -> set[str]:
    """http(s) URLs verbatim in result/message, normalised like fetchers."""
    from src.constants import OUTSIDE_URL_SEEN_TEXT_CHARS
    from src.trust.url_safety import normalize_fetch_url
    found: set[str] = set()
    budget = OUTSIDE_URL_SEEN_TEXT_CHARS
    for text in _iter_strings(value):
        if budget <= 0:
            break
        text = text[:budget]
        budget -= len(text)
        for match in _SEEN_URL_RE.finditer(text):
            url = normalize_fetch_url(match.group(0).rstrip(_SEEN_URL_TRAILING))
            if url:
                found.add(url)
    return found


_URL_SOURCE_TOOLS = frozenset({"web_search", "web_fetch", "youtube_tool"})
_RECENT_TOOL_BLOCK_RE = re.compile(r"(?m)^\[([A-Za-z0-9_:.-]+)\]\s*$")


def _web_message_text(message: Mapping[str, Any]) -> str:
    """Web-result part of saved message; "" otherwise."""
    content = message.get("content")
    text = content if isinstance(content, str) else ""
    if not text:
        return ""
    if message.get("role") == "tool":
        return text if str(message.get("name") or "") in _URL_SOURCE_TOOLS else ""
    metadata = message.get("metadata")
    if not isinstance(metadata, Mapping) or metadata.get("trusted") is not False:
        return ""
    source = str(metadata.get("source") or "").strip().casefold()
    if source in _EXTERNAL_MESSAGE_SOURCES or source.startswith(_EXTERNAL_MESSAGE_SOURCE_PREFIXES):
        return text
    if "tool context" in source:
        parts = _RECENT_TOOL_BLOCK_RE.split(text)
        return "\n".join(parts[i + 1] for i in range(1, len(parts) - 1, 2)
                         if parts[i] in _URL_SOURCE_TOOLS)
    return ""


def outside_url_review_reason(tool_name: Any, content: Any) -> str | None:
    """Hold reason for long query/path segment (exfil), else None. Every fetch."""
    if tool_name not in _URL_FETCH_TOOLS:
        return None
    from urllib.parse import urlsplit
    from src.constants import (OUTSIDE_URL_REVIEW_LABEL_CHARS, OUTSIDE_URL_REVIEW_QUERY_CHARS,
                               OUTSIDE_URL_REVIEW_SEGMENT_CHARS, OUTSIDE_URL_REVIEW_TOTAL_CHARS)
    total = 0
    for url in _fetch_urls(tool_name, content):
        try:
            parts = urlsplit(url)
            host = parts.hostname or ""
        except ValueError:
            return "URL could not be parsed"
        sub_labels = host.split(".")[:-2] if not host.replace(".", "").isdigit() else []
        longest_label = max((len(label) for label in sub_labels), default=0)
        if longest_label > OUTSIDE_URL_REVIEW_LABEL_CHARS:
            return (f"URL host label is {longest_label} characters "
                    "(could carry data out)")
        userinfo = parts.netloc.rsplit("@", 1)[0] if "@" in parts.netloc else ""
        total += len(parts.path.lstrip("/")) + len(parts.query) + len(userinfo) + sum(len(label) for label in sub_labels)
        if len(parts.query) > OUTSIDE_URL_REVIEW_QUERY_CHARS:
            return (f"URL query is {len(parts.query)} characters "
                    "(could carry data out)")
        longest = max((len(seg) for seg in parts.path.split("/")), default=0)
        if longest > OUTSIDE_URL_REVIEW_SEGMENT_CHARS:
            return (f"URL path segment is {longest} characters "
                    "(could carry data out)")
    if total > OUTSIDE_URL_REVIEW_TOTAL_CHARS:
        return (f"URLs carry {total} characters of path, query and subdomains "
                "(could carry data out)")
    return None


_UNLABELLED_OUTSIDE_SOURCE = "outside content"
# Recurring own prompt context arms each turn, never marks chat.
_CHAT_TAINT_RECURRING_SOURCES = frozenset({
    "active editor document", "active email draft", "project", "mcp tools", "agents.md",
    "recent tool context",
    OPEN_DOCUMENT_OUTSIDE_LABEL,
    "earlier turn tool results",
    "chat transcript",
})
# App's own state despite untrusted static class.
_CHAT_TAINT_OWN_RESULT_TOOLS = frozenset({
    "create_session", "list_email_accounts", "draft_email", "edit_document", "update_document",
})
# Stores arming only on untrusted text; research holds web sources.
_CHAT_TAINT_TRUST_CHECKED_TOOLS = frozenset({"manage_memory", "manage_skills",
                                             "manage_research"}) | WIKI_TOOLS


def chat_taint_source_for_result(tool_name: Any, result: Any, content: Any = None) -> str | None:
    """Label an arming result marks chat with, or None (turn only). User's own stores: turn only."""
    if not isinstance(tool_name, str) or not tool_name:
        return None
    from src.trust.source_trust import outside_item, result_firsthand, result_trusted
    if result_trusted(tool_name, result, content):
        return None
    # One hop. Only first-hand untrusted reads mark chat.
    if not result_firsthand(tool_name, result, content):
        return None
    item = outside_item(tool_name, result, content)
    if item:
        return item
    if isinstance(result, dict) and result.get("untrusted_content") is True:
        return process_source_label(tool_name, result, content)
    if tool_result_is_own_data(tool_name, result) or tool_result_read_nothing(tool_name, result):
        return None
    if tool_name in _CHAT_TAINT_OWN_RESULT_TOOLS:
        return None
    if tool_name in _CHAT_TAINT_TRUST_CHECKED_TOOLS:
        try:
            action = _action_from_content(tool_name, content)
        except Exception:
            return tool_name
        return tool_name if action in _PRIVATE_ACTION_READS.get(tool_name, ()) else None
    base = capabilities_for_tool(tool_name)
    if not base.known or base.result_integrity is not ResultIntegrity.SYSTEM:
        return process_source_label(tool_name, result, content)
    return None


def process_source_label(tool_name: Any, result: Any = None, content: Any = None) -> Any:
    """outside-content label of tool result."""
    from src.trust.source_trust import FORGE, FORGE_LABEL_SUFFIX, outside_item, result_source
    try:
        forge = isinstance(tool_name, str) and result_source(tool_name, result, content) == FORGE
    except Exception:
        forge = False
    if forge:
        return f"{tool_name}{FORGE_LABEL_SUFFIX}"
    named = result.get("trust_source") if isinstance(result, dict) else None
    if named == "marked_outside":
        return "file marked from outside"
    if named == "stored_outside":
        from src.trust.source_trust import outside_label
        return outside_label("file")
    if tool_name not in ("bash", "python"):
        return outside_item(tool_name, result, content) or tool_name
    from src.trust.keyvault.store import NETWORK_PROCESS_SUFFIX, names_remote_host
    try:
        network = (isinstance(result, dict) and result.get("untrusted_content") is True) \
            or names_remote_host(content)
    except Exception:
        network = True
    return f"{tool_name}{NETWORK_PROCESS_SUFFIX}" if network else tool_name


def _message_labels(metadata: Mapping[str, Any]) -> list[str]:
    """Source labels of armed context message (``sources`` or one ``source``)."""
    source = str(metadata.get("source") or "").strip().casefold() or _UNLABELLED_OUTSIDE_SOURCE
    named = metadata.get("sources")
    return ([str(s).strip().casefold() for s in named if str(s).strip()]
            if isinstance(named, list) else []) or [source]


def _untrusted_labels(metadata: Mapping[str, Any]) -> list[str]:
    """Untrusted labels of armed message; [] = doesn't arm."""
    from src.trust.source_trust import label_trusted
    return [label for label in _message_labels(metadata) if not label_trusted(label)]


def _label_firsthand(label: Any) -> bool:
    from src.trust.source_trust import label_firsthand
    try:
        return label_firsthand(label)
    except Exception:
        return False


_TOOL_OUTPUT_WRAPPERS = frozenset({"tool execution results"})


def _message_is_firsthand(message: Mapping[str, Any], metadata: Mapping[str, Any]) -> bool:
    """Armed prompt message is first-hand read this turn."""
    if message.get("role") == "tool" or metadata.get("chat_taint") is False or metadata.get("secondhand") is True:
        return False
    primary = " ".join(str(metadata.get("source") or "").split()).casefold()
    if (not primary or primary.startswith("tool result: ") or primary in _TOOL_OUTPUT_WRAPPERS
            or primary in _CHAT_TAINT_RECURRING_SOURCES):
        return False
    return _label_firsthand(primary)


def messages_hold_firsthand_outside(messages: Iterable[Any]) -> bool:
    """Saved chat span holds first-hand untrusted read (span harvesters)."""
    for message in messages or ():
        metadata = message.get("metadata") if isinstance(message, Mapping) else getattr(message, "metadata", None)
        if not isinstance(metadata, Mapping) or metadata.get("trusted") is not False:
            continue
        if metadata.get("tool_gate_untrusted") is not True or metadata.get("secondhand") is True:
            continue
        primary = " ".join(str(metadata.get("source") or "").split()).casefold()
        from src.trust.source_trust import label_secondhand
        if not primary or label_secondhand(primary):
            continue
        if any(_label_firsthand(label) for label in _untrusted_labels(metadata)):
            return True
    return False


def messages_contain_external_untrusted_context(messages: Iterable[dict]) -> bool:
    """Labelled external context already in run?"""
    for message in messages or ():
        if not isinstance(message, dict):
            continue
        metadata = message.get("metadata")
        if not isinstance(metadata, dict) or metadata.get("trusted") is not False:
            continue
        gate_marker = metadata.get("tool_gate_untrusted")
        if gate_marker is True:
            if _untrusted_labels(metadata):
                return True
            continue
        if gate_marker is False:
            continue
        if metadata.get("provenance_origin") == "external":
            return True
        source = metadata.get("source")
        if not isinstance(source, str):
            continue
        normalized_source = source.strip().casefold()
        if normalized_source in _EXTERNAL_MESSAGE_SOURCES:
            return True
        if normalized_source.startswith(_EXTERNAL_MESSAGE_SOURCE_PREFIXES):
            return True
    return False


def _chat_review_tier() -> bool:
    """Authority review tier is chat turn's, not automation's."""
    try:
        from src.tools.runtime.authority import TURN_REVIEW_MARKER, active_request_authority
        review = getattr(active_request_authority(), "review_tools", None) or ()
    except Exception:
        return False
    return TURN_REVIEW_MARKER in review


def delegated_tool_is_blocked(tool_name: Any, content: Any = None) -> bool:
    """Filter tool names for discovery and workspace reads at dispatch."""
    if isinstance(tool_name, str):
        tool_name = tool_name.strip()
        tool_name = {"list_dir": "ls", "find_files": "glob"}.get(tool_name, tool_name)
    return is_public_blocked_tool(tool_name) or (
        content is not None
        and ToolEffect.READ_WORKSPACE in capabilities_for_action(tool_name, content).effects
    )


@dataclass
class ToolRunSecurityContext:
    """Server-owned integrity state for one agent run."""

    external_untrusted_context_seen: bool = False
    external_sources: list[str] = field(default_factory=list)
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    # Trusted-surface local tools (TUI --yolo); never personal/network.
    unattended_tools: frozenset[str] = field(default_factory=frozenset)
    reviewer_approved: set = field(default_factory=set)
    reviewer_flagged: set = field(default_factory=set)
    review_denials: ReviewDenials = field(default_factory=ReviewDenials)
    outside_approved: set = field(default_factory=set)
    vault_reviewed: set = field(default_factory=set)
    cross_folder_reads: set = field(default_factory=set)
    chat_approvals: dict = field(default_factory=dict)
    user_approved: set = field(default_factory=set)
    review_source: str = "chat"
    plan_mode: bool = False
    ask_only: bool = False  # Ask chat: shell only reads
    approval_gate_bypassed: bool = False
    # Bearer-token run: privileged tools refused, no approval lifts.
    delegated_credential: bool = False
    delegated_mcp_server: str = ""
    approval_rules: list = field(default_factory=list)
    session_id: str = ""
    owner: str = ""
    current_decision_id: str | None = None
    seen_urls: set = field(default_factory=set)
    chat_taint_inherited: bool = False
    chat_taint_saved: set = field(default_factory=set)
    chat_taint_marked: bool = False
    # Labels marking chat: first-hand untrusted reads only.
    chat_taint_sources: list = field(default_factory=list)
    turn_message_id: str | None = None

    firsthand_outside: bool = False

    def note_chat_outside(self, label: str, *, firsthand: bool = True) -> None:
        """Arm run for outside ``label``; mark chat if first-hand."""
        label = str(label or "").strip() or _UNLABELLED_OUTSIDE_SOURCE
        from src.trust.source_trust import label_firsthand, label_trusted
        if firsthand and label_trusted(label):
            return
        self.external_untrusted_context_seen = True
        if label not in self.external_sources:
            self.external_sources.append(label)
        if firsthand and label_firsthand(label) and label not in self.chat_taint_sources:
            self.chat_taint_sources.append(label)
        self.persist_chat_taint()

    @property
    def firsthand_outside_seen(self) -> bool:
        """Run itself read untrusted source first-hand (write provenance)."""
        if self.firsthand_outside:
            return True
        try:
            from src.trust.source_trust import label_trusted
            return any(s not in _SERVER_OWNED_CONTEXT_SOURCES and not label_trusted(s)
                       for s in self.chat_taint_sources)
        except Exception:
            return bool(self.chat_taint_sources)

    def adopt_chat_taint(self) -> None:
        """Arm run if chat marked; mark chat with outside content already held."""
        if not self.session_id:
            return
        from src.trust import taint as trust_taint
        from src.constants import CHAT_TAINT_SOURCE
        if self.turn_message_id is None:
            self.turn_message_id = trust_taint.turn_message_id(self.session_id)
        # DB error = marked (fail closed).
        st = trust_taint.state(self.session_id, strict=True)
        if st is not None and st.get("sources"):
            # now-trusted labels drop out; no labels = fail closed.
            from src.trust.source_trust import label_trusted
            left = [s for s in st["sources"] if not label_trusted(s)]
            st = {**st, "sources": left} if left else None
        if st is not None:
            self.external_untrusted_context_seen = True
            self.chat_taint_inherited = True
            self.chat_taint_marked = True
            for label in (st.get("sources") or [CHAT_TAINT_SOURCE]):
                self.chat_taint_saved.add(label)
                if label not in self.external_sources:
                    self.external_sources.append(label)
        self.persist_chat_taint()

    def persist_chat_taint(self) -> bool:
        """Mark chat once named outside content reached run. Returns whether mark changed."""
        if not self.session_id or not self.taint_seen:
            return False
        if str(self.review_source or "").startswith("lookout"):
            return False
        from src.trust.source_trust import label_trusted
        new = [s for s in self.chat_taint_sources
               if s not in _SERVER_OWNED_CONTEXT_SOURCES and s not in self.chat_taint_saved
               and not label_trusted(s)]
        if not new:
            return False
        from src.trust import taint as trust_taint
        changed = trust_taint.mark(self.session_id, new, msg=self.turn_message_id)
        self.chat_taint_marked = True
        self.chat_taint_saved.update(new)
        return changed

    def adopt_chat_grants(self) -> None:
        """Load user's tool approvals for chat. Chat runs only."""
        if (not self.session_id or self.delegated_credential or self.review_source == "automation"
                or str(self.review_source or "").startswith("lookout")):
            return
        try:
            from src.trust import chat_grants
            self.chat_approvals = dict(chat_grants.approvals(self.session_id))
        except Exception:
            self.chat_approvals = {}

    def chat_grant_covers(self, tool_name: Any, content: Any = None) -> bool:
        """Chat grant covers tool and call's change effects."""
        if self.delegated_credential or not isinstance(tool_name, str) or not self.chat_approvals:
            return False
        granted = self.chat_approvals.get(tool_name)
        if granted is None:
            return False
        from src.trust.chat_grants import change_effects
        try:
            effects = set(change_effects(capabilities_for_action(tool_name, content).effects))
        except Exception:
            return False
        return effects <= set(granted)

    def grant_clean(self, tool_name: Any, content: Any = None) -> bool:
        """Granted bash / python in the sandbox, no outside content this run, not Plan mode."""
        if self.taint_seen or self.plan_mode or self.delegated_credential:
            return False
        try:
            from src.trust.approvals.reviewer import sandbox_shell
            return sandbox_shell(tool_name, content)
        except Exception:
            return False

    def remember_urls(self, value: Any) -> None:
        from src.constants import OUTSIDE_URL_SEEN_MAX
        room = OUTSIDE_URL_SEEN_MAX - len(self.seen_urls)
        if room <= 0:
            return
        try:
            found = urls_in(value)
        except Exception:
            return
        for url in sorted(found)[:room]:
            self.seen_urls.add(url)

    def fetch_of_seen_urls(self, tool_name: Any, content: Any) -> bool:
        """web_fetch of only verbatim-seen URLs (after normalisation), no local reads."""
        if tool_name not in _URL_FETCH_TOOLS or not self.seen_urls:
            return False
        urls = _fetch_urls(tool_name, content)
        if not urls or not all(url in self.seen_urls for url in urls):
            return False
        effects = capabilities_for_action(tool_name, content).effects
        allowed = {ToolEffect.NETWORK_EGRESS, ToolEffect.BROKERED_NETWORK_READ, ToolEffect.READ_PUBLIC}
        return bool(effects) and effects <= allowed

    def observe_messages(self, messages: Iterable[dict]) -> None:
        """Apply chat scope, promote untrusted prompt context."""
        message_list = list(messages or ())
        if self.delegated_credential:
            # Token runs must not inherit owner's browser chat grant.
            self.approval_gate_bypassed = False
        elif any(
            isinstance(message, dict)
            and isinstance(message.get("metadata"), dict)
            and message["metadata"].get(
                CHAT_SESSION_APPROVAL_CONTEXT_MARKER
            ) is True
            for message in message_list
        ):
            self.approval_gate_bypassed = True
        for message in message_list:
            if not isinstance(message, dict):
                continue
            metadata = message.get("metadata")
            web_text = _web_message_text(message)
            if web_text:
                self.remember_urls(web_text)
            if not isinstance(metadata, dict) or metadata.get("trusted") is not False:
                continue
            if metadata.get("tool_gate_untrusted") is not True:
                continue
            labels = _untrusted_labels(metadata)
            if not labels:
                continue
            firsthand = _message_is_firsthand(message, metadata)
            for source in labels:
                if source not in self.external_sources:
                    self.external_sources.append(source)
                if firsthand and _label_firsthand(source) and source not in self.chat_taint_sources:
                    self.chat_taint_sources.append(source)
            self.external_untrusted_context_seen = True
        if messages_contain_external_untrusted_context(message_list):
            self.external_untrusted_context_seen = True
            legacy = [m for m in message_list if isinstance(m, dict) and isinstance(m.get("metadata"), dict)
                      and "tool_gate_untrusted" not in m["metadata"]]
            if messages_contain_external_untrusted_context(legacy):
                if _UNLABELLED_OUTSIDE_SOURCE not in self.external_sources:
                    self.external_sources.append(_UNLABELLED_OUTSIDE_SOURCE)
        self.persist_chat_taint()

    @property
    def taint_seen(self) -> bool:
        """Armed by non-server-written source, not just skills index etc."""
        if not self.external_untrusted_context_seen:
            return False
        return not (bool(self.external_sources)
                    and set(self.external_sources).issubset(_SERVER_OWNED_CONTEXT_SOURCES))

    @property
    def chat_allow_clears_sends(self) -> bool:
        """"Allow for this chat" before outside content = the user's OK for agent mail."""
        return bool(self.approval_gate_bypassed) and not self.taint_seen

    @property
    def outside_content_seen(self) -> bool:
        """Outside content reached run."""
        return self.taint_seen

    def delegated_blocks(self, tool_name: Any, content: Any = None) -> bool:
        """Token run refused this tool. A run API token run keeps its named trusted MCP server's tools
        (src/agent/run_api.py); every other token path unchanged."""
        if not self.delegated_credential or not delegated_tool_is_blocked(tool_name, content):
            return False
        if self.review_source != "run" or not self.delegated_mcp_server:
            return True
        try:
            from src.mcp_host.policy import is_trusted_server, split_qualified
            split = split_qualified(tool_name)
            return not (split is not None and split[0] == self.delegated_mcp_server
                        and is_trusted_server(split[0]))
        except Exception:
            return True

    def decision_for(self, tool_name: Any, content: Any = None) -> ToolGateDecision:
        # Before bypasses (none may lift); independent of untrusted-context gate.
        if self.delegated_blocks(tool_name, content):
            return ToolGateDecision(
                False,
                (
                    f"Tool '{tool_name}' is not available to API-token callers. "
                    "It requires an interactive session."
                ),
            )
        # outside-sandbox shell refused/held for user card before every bypass.
        from src.sandbox.outside_run import gate_decision as _outside_gate
        outside_decision = _outside_gate(self, tool_name, content)
        if outside_decision is not None:
            return outside_decision
        # Vault calls refused or held for user card before every bypass. All "always asks" checks:
        # src/trust/approvals/exceptions.always_ask.
        from src.trust.approvals.exceptions import always_ask
        vault_decision = always_ask(self, tool_name, content)
        if vault_decision is not None:
            return vault_decision
        from src.tools.utils import invalid_args_refusal
        if invalid_args_refusal(content):
            return ToolGateDecision(True)
        if not TOOL_APPROVAL_GATE_ENABLED:
            return ToolGateDecision(True)
        if (isinstance(tool_name, str)
                and (tool_name, str(content or "").strip()) in self.reviewer_approved):
            return ToolGateDecision(True)
        # MCP trust rule R1 for trusted servers (read / write / server-held run, off refused); None =
        # untrusted server or not MCP: the rest of this gate unchanged. "ask" holds come from always_ask.
        from src.mcp_host.policy import gate_decision as _mcp_gate
        mcp_decision = _mcp_gate(self, tool_name, content)
        if mcp_decision is not None:
            return mcp_decision
        from src.chat.folders import hold_decision as _cross_folder_hold
        cross_decision = _cross_folder_hold(self, tool_name, content)
        if cross_decision is not None:
            return cross_decision
        if self.chat_grant_covers(tool_name, content):
            from src.trust.approvals.exceptions import granted_review_reason
            review = granted_review_reason(tool_name, content, owner=self.owner, session_id=self.session_id)
            if review:
                if self.grant_clean(tool_name, content):
                    return ToolGateDecision(True, review, grant_clean=True)
                return ToolGateDecision(False, review, granted=True)
            return ToolGateDecision(True)
        # manage_skills edit sure to be refused runs; no review.
        if tool_name == "manage_skills":
            from src.tools.impl.system import skill_edit_refusal
            if skill_edit_refusal(content, self.owner or None):
                return ToolGateDecision(True)
        if tool_name == "save_automation":
            from src.tools.impl.system import automation_call_hold_reason
            automation_reason = automation_call_hold_reason(
                content, owner=self.owner, session_id=self.session_id or None)
            if automation_reason:
                return ToolGateDecision(False, automation_reason)
        taint = self.taint_seen
        # Automation rules: deny refuses, allow lifts family gate only.
        rule_allows = False
        if self.approval_rules and isinstance(tool_name, str):
            from src.automations.approval_rules import match_rule
            rule = match_rule(self.approval_rules, tool_name, content)
            if rule is not None:
                if rule.get("decision") == "deny":
                    return ToolGateDecision(False, "you denied this for this automation", refused=True)
                from src.trust.approvals.reviewer import blocked_pattern
                pattern = blocked_pattern(tool_name, content)
                if pattern:
                    return ToolGateDecision(False, f"matches blocked rule: {pattern}", refused=True)
                if not self.external_untrusted_context_seen:
                    return ToolGateDecision(True)
                rule_allows = True
        # out-of-family automation call -> approval gate ("refuse" refuses).
        if not rule_allows:
            from src.automations.tool_families import family_gate_decision
            family_reason, family_refused = family_gate_decision(tool_name, content)
            unattended = isinstance(tool_name, str) and tool_name in self.unattended_tools
            if (family_reason and not family_refused
                    and ((_chat_review_tier() and not taint
                          and (self.approval_gate_bypassed or unattended))
                         or (unattended and self.review_source == "automation"
                             and not _chat_review_tier()))):
                family_reason = None
            if family_reason:
                return ToolGateDecision(False, family_reason, refused=family_refused, family=True)
            if (isinstance(tool_name, str) and not self.delegated_credential
                    and tool_name not in self.unattended_tools):
                from src.trust.approvals.reviewer import script_review_reason
                script_reason = script_review_reason(tool_name, content)
                if script_reason:
                    return ToolGateDecision(False, script_reason)
        if (not self.delegated_credential and isinstance(tool_name, str)
                and tool_name not in self.unattended_tools and not self.chat_allow_clears_sends):
            from src.trust.own_addresses import hold_reason as _mail_hold
            mail_reason = _mail_hold(tool_name, content, self.owner)
            if mail_reason:
                return ToolGateDecision(False, mail_reason)
        if isinstance(tool_name, str) and tool_name not in self.unattended_tools:
            url_reason = outside_url_review_reason(tool_name, content)
            if url_reason:
                return ToolGateDecision(False, url_reason)
        egress_after_taint = taint and ToolEffect.NETWORK_EGRESS in capabilities_for_action(
            tool_name, content).effects
        if isinstance(tool_name, str) and self.fetch_of_seen_urls(tool_name, content):
            return ToolGateDecision(True)
        if self.approval_gate_bypassed and not egress_after_taint:
            return ToolGateDecision(True)
        if isinstance(tool_name, str) and tool_name in self.unattended_tools:
            return ToolGateDecision(True)
        if not self.external_untrusted_context_seen:
            return ToolGateDecision(True)
        if isinstance(tool_name, str) and tool_name in AGENT_NOTEBOOK_TOOLS:
            return ToolGateDecision(True)

        control_plane_only = bool(self.external_sources) and set(self.external_sources).issubset(
            _CONTROL_PLANE_CONTEXT_SOURCES
        )
        capabilities = capabilities_for_action(tool_name, content)
        read_only_effects = frozenset(
            {
                ToolEffect.READ_PUBLIC,
                ToolEffect.READ_WORKSPACE,
                ToolEffect.READ_PRIVATE,
                ToolEffect.BROKERED_NETWORK_READ,
                ToolEffect.USER_INTERACTION,
            }
        )
        if control_plane_only and capabilities.known and not (capabilities.effects - read_only_effects):
            return ToolGateDecision(True)
        if (self.review_source == "automation" and isinstance(tool_name, str) and capabilities.known
                and not (capabilities.effects - _PINNED_LOCAL_READ_EFFECTS)
                and _pinned_automation_tool(tool_name, self.owner)):
            return ToolGateDecision(True)
        if control_plane_only and tool_name == "manage_skills":
            try:
                action = str(json.loads(content or "{}").get("action") or "").strip().lower()
            except (TypeError, ValueError, json.JSONDecodeError, AttributeError):
                action = str(content or "").strip().splitlines()[0].lower()
            if action in {"list", "index", "search", "view", "view_ref"}:
                return ToolGateDecision(True)
        if not capabilities.known:
            return ToolGateDecision(
                False,
                "external untrusted context blocks unknown/high-impact tool",
            )
        blocked_effects = boundary_effects(tool_name, content, capabilities)
        if (self.review_source == "automation" and ToolEffect.READ_PRIVATE in capabilities.effects
                and _automation_delivers_to_others(self.owner)):
            blocked_effects = blocked_effects | {ToolEffect.READ_PRIVATE}
        if blocked_effects:
            effects = ", ".join(sorted(effect.value for effect in blocked_effects))
            return ToolGateDecision(
                False,
                f"external untrusted context blocks {effects}",
            )
        return ToolGateDecision(True)

    def observe_tool_result(
        self,
        tool_name: Any,
        result: Any,
        content: Any = None,
    ) -> None:
        if (tool_name in _URL_SOURCE_TOOLS and isinstance(result, dict)
                and not (result.get("blocked") or result.get("approval_required"))
                and not tool_result_read_nothing(tool_name, result)):
            self.remember_urls(result)
        if not tool_result_should_arm_gate(tool_name, result, content):
            return
        self.external_untrusted_context_seen = True
        source = process_source_label(tool_name, result, content)
        if isinstance(source, str) and source not in self.external_sources:
            self.external_sources.append(source)
        label = chat_taint_source_for_result(tool_name, result, content)
        if label and label not in self.chat_taint_sources:
            self.chat_taint_sources.append(label)
        self.persist_chat_taint()


_PINNED_LOCAL_READ_EFFECTS = frozenset({ToolEffect.READ_PRIVATE, ToolEffect.READ_WORKSPACE,
                                        ToolEffect.USER_INTERACTION})


def _automation_delivers_to_others(owner: Any = None) -> bool:
    """Running automation delivers its answer to someone other than the owner (fail closed)."""
    try:
        from src.automations.scheduler import current_automation_run
        run = current_automation_run() or {}
        if not owner:
            from src.tools.runtime.authority import active_request_authority
            owner = getattr(active_request_authority(), "owner", None)
        from src.automations.info import external_delivery
        return external_delivery(run.get("output_target") or "session", owner) is not None
    except Exception:
        return True


def _pinned_automation_tool(tool_name: str, owner: Any = None) -> bool:
    """Pinned automation tool results go only to owner's channels."""
    try:
        from src.automations.scheduler import current_automation_run
        run = current_automation_run() or {}
        exact = run.get("exact_tools")
        if exact is None or tool_name not in set(exact):
            return False
        if not owner:
            from src.tools.runtime.authority import active_request_authority
            owner = getattr(active_request_authority(), "owner", None)
        from src.automations.info import external_delivery
        return external_delivery(run.get("output_target") or "session", owner) is None
    except Exception:
        return False


def blocked_tool_result(tool_name: Any, reason: str) -> tuple[str, dict]:
    return (
        f"{tool_name}: BLOCKED",
        {
            "error": reason,
            "exit_code": 1,
            "blocked": True,
            "policy": "external_untrusted_context",
        },
    )
