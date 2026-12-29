"""Server-side tool safety policy."""

from __future__ import annotations

import logging
from typing import Optional, Set

from src.constants import VIDEO_TOOLS
from src.constants import WIKI_WRITE_TOOLS

logger = logging.getLogger(__name__)


BUILTIN_EMAIL_TOOLS = frozenset({
    "list_email_accounts",
    "list_emails",
    "read_email",
    "search_emails",
    "scan_email_unsubscribes",
    "scan_spam",
    "unsubscribe_email",
    "send_email",
    "reply_to_email",
    "draft_email",
    "draft_email_reply",
    "manage_email",
    "download_attachment",
})


# Blocked for regular/public users
NON_ADMIN_BLOCKED_TOOLS = BUILTIN_EMAIL_TOOLS | {
    "bash",
    "python",
    "manage_bg_jobs",
    "install_packages",
    "read_file",
    "write_file",
    "edit_file",
    "apply_patch",
    "grep",
    "glob",
    "ls",
    "get_workspace",
    "extract_archive",
    "host_shell",
    "search_chats",
    "read_chat",
    "ask_lookout",
    "manage_memory",
    "manage_skills",
    "find_automations", "save_automation", "automation_settings", "control_automation", "overnight_queue",
    "continue_later",
    "manage_mcp",
    "manage_webhooks",
    "manage_tokens",
    "manage_documents",
    "manage_settings",
    "api_call",
    "app_api",
    "resolve_entity",
    "find_entities", "change_entity", "entity_facts", "link_entities",
}


PLAN_MODE_READONLY_TOOLS = {
    "request_tools",
    "use_tool",
    "ask_main",
    "propose_plan",
    "update_goal",
    "ask_user",
    "get_weather",
    "time_calc",
    "youtube_tool",
    "read_file",
    "grep",
    "glob",
    "ls",
    "get_workspace",
    "web_search",
    "web_fetch",
    "search_chats",
    "read_chat",
    "ask_lookout",
    "find_automations",
    "find_tasks",
    "list_sessions",
    "list_email_accounts",
    "list_emails",
    "read_email",
    "search_emails",
    "scan_email_unsubscribes",
    "scan_spam",
    "resolve_entity",
    "find_entities",
    "find_wiki",
    "find_issues",
    "chat_with_model",
    "delegate_task",
}


# Mutator backstop: fail closed if schema import fails
_PLAN_MODE_KNOWN_MUTATORS = {
    "write_file", "edit_file", "apply_patch",
    "create_document", "edit_document", "update_document",
    "suggest_document", "manage_documents", "create_session", "manage_session",
    "send_to_session", "manage_memory", "manage_skills",
    "save_automation", "automation_settings", "control_automation", "overnight_queue",
    *WIKI_WRITE_TOOLS, "manage_models", "manage_mcp",
    "change_task", "organise_tasks",
    "change_issue",
    "manage_webhooks", "manage_tokens", "manage_settings",
    "change_entity", "entity_facts", "link_entities",
    "api_call", "app_api", "ui_control",
    "send_email", "reply_to_email", "manage_email", "unsubscribe_email",
    "draft_email", "draft_email_reply",
    "download_attachment",
    "generate_image", "edit_image", "trigger_research", "manage_research", "text_to_speech",
    "manage_project",
    "manage_review",
    "manage_open_items",
    "manage_timeline",
    "manage_gallery",
    *VIDEO_TOOLS,
    "manage_storyboard",
    "make_graphic", "draw_custom", "animate_puppets",
    "schedule_wakeup",
    "manage_bg_jobs",
    "install_packages",
}


# Read actions only in plan mode; unclassified refused
PLAN_MODE_READ_ACTION_TOOLS = frozenset({
    *WIKI_WRITE_TOOLS, "manage_models", "manage_project", "manage_review",
    "manage_open_items", "manage_timeline", "manage_gallery", *VIDEO_TOOLS,
    "manage_storyboard",
    "find_visual",
    "manage_memory", "manage_skills", "manage_documents", "manage_research",
    "save_automation", "automation_settings", "overnight_queue",
    "manage_session", "manage_mcp", "manage_settings",
    "manage_tokens", "manage_webhooks",
    "inspect_media", "extract_text", "transcribe_media",
    "install_packages",
})
PLAN_MODE_READ_ONLY_SUFFIX = ":plan_read_only"
# Rides with the plan markers: the turn answers only (Ask), no plan, no drafts, shell reads only
ASK_MARKER = "ask" + PLAN_MODE_READ_ONLY_SUFFIX
MCP_READS_MARKER = "mcp" + PLAN_MODE_READ_ONLY_SUFFIX


PLAN_MODE_REVIEWED_TOOLS = frozenset({"bash", "python"})


READ_ACTION_GATED_TOOLS = PLAN_MODE_READ_ACTION_TOOLS
# read-only tools with a saving mode (web_fetch snapshot); that mode refused
PLAN_MODE_WRITE_MODE_TOOLS = frozenset({"web_fetch"})


def plan_drafts_folder(session_id) -> str:
    """The wiki folder a Plan-mode turn of this chat may write drafts in."""
    from src.constants import PLAN_DRAFTS_FOLDER
    sid = "".join(ch for ch in str(session_id or "") if ch.isalnum())[:8] or "chat"
    return f"{PLAN_DRAFTS_FOLDER}/{sid}"


_PLAN_DRAFT_ACTIONS = frozenset({"write", "append", "set_props"})


def plan_draft_write(tool_name, content, *, owner=None, session_id=None) -> bool:
    """A write_wiki create / edit whose page lies in this chat's drafts folder."""
    if tool_name != "write_wiki" or not session_id:
        return False
    try:
        from src.tools import wiki_actions
        from src.tools.utils import tool_args
        from src.vault import knowledge
        args = tool_args(content)
        action = wiki_actions.resolve(tool_name, args)
        if action not in _PLAN_DRAFT_ACTIONS or any(isinstance(v, list) for v in args.values()
                                                    if v is not args.get("props")):
            return False
        target = knowledge.target_path(owner, action, args)
    except Exception:
        return False
    folder = plan_drafts_folder(session_id).casefold() + "/"
    rel = str(target or "").replace("\\", "/").strip("/")
    return bool(rel) and ".." not in rel.split("/") and rel.casefold().startswith(folder)


def plan_mode_refuses_action(tool_name, content, disabled_tools, *, owner=None, session_id=None) -> bool:
    """True when plan mode limits ``tool_name`` to reads and call isn't one. With ``session_id``, wiki drafts in
    the chat's drafts folder pass. Ask: shell runs plain lookups only."""
    if tool_name in PLAN_MODE_REVIEWED_TOOLS and is_ask(disabled_tools):
        from src.trust.approvals.reviewer import read_only_shell
        return not read_only_shell(tool_name, content)
    if not isinstance(tool_name, str) or tool_name not in (READ_ACTION_GATED_TOOLS | PLAN_MODE_WRITE_MODE_TOOLS):
        return False
    if f"{tool_name}{PLAN_MODE_READ_ONLY_SUFFIX}" not in set(disabled_tools or ()):
        return False
    from src.tools.utils import invalid_args_refusal
    if invalid_args_refusal(content):
        return False
    if session_id and not is_ask(disabled_tools) and plan_draft_write(tool_name, content, owner=owner, session_id=session_id):
        return False
    try:
        from src.trust.capabilities import ToolEffect, capabilities_for_action
        caps = capabilities_for_action(tool_name, content)
    except Exception:
        return True
    reads = {ToolEffect.READ_PUBLIC, ToolEffect.READ_WORKSPACE, ToolEffect.READ_PRIVATE,
             ToolEffect.BROKERED_NETWORK_READ}
    if tool_name in PLAN_MODE_WRITE_MODE_TOOLS:
        return bool(set(caps.effects) - reads - {ToolEffect.NETWORK_EGRESS})
    return not (caps.known and caps.effects and not (set(caps.effects) - reads))


def is_ask(denied) -> bool:
    """The denial set belongs to an Ask turn (or a helper / continuation of one)."""
    return ASK_MARKER in (denied or ())


def plan_mode_disabled_tools(*, ask: bool = False) -> Set[str]:
    """Plan-mode denylist: known tools minus read-only set. Fails closed. ``ask``: no plan either."""
    try:
        import src.tools.impl  # noqa: F401
        from src.tools.schemas import FUNCTION_TOOL_SCHEMAS

        all_names = {
            (t.get("function") or {}).get("name")
            for t in FUNCTION_TOOL_SCHEMAS
        }
        all_names.discard(None)
    except Exception as exc:
        logger.warning("Unable to load tool schemas for plan-mode gating: %s", exc)
        all_names = set()
    # Fail closed  read-action tools stay
    return (((all_names | _PLAN_MODE_KNOWN_MUTATORS) - PLAN_MODE_READONLY_TOOLS - PLAN_MODE_READ_ACTION_TOOLS
             - PLAN_MODE_REVIEWED_TOOLS)
            | {f"{name}{PLAN_MODE_READ_ONLY_SUFFIX}"
               for name in PLAN_MODE_READ_ACTION_TOOLS | PLAN_MODE_WRITE_MODE_TOOLS}
            | ({ASK_MARKER, "propose_plan"} if ask else set()))


def chat_mode_disabled_tools(*, ask: bool = False) -> Set[str]:
    """What an Ask / Plan turn of a chat refuses; MCP tools: only a trusted server's reads run."""
    return plan_mode_disabled_tools(ask=ask) | {MCP_READS_MARKER}


def mcp_mode_refusal(tool_name, denied, *, inherited: bool = False) -> str:
    """Why this MCP tool must not run in Ask / Plan ("" = it may). Read from the server's data at each call."""
    if not isinstance(tool_name, str) or not tool_name.startswith("mcp__") or MCP_READS_MARKER not in (denied or ()):
        return ""
    if tool_name.startswith("mcp__email__") and tool_name[len("mcp__email__"):] in PLAN_MODE_READONLY_TOOLS:
        return ""
    from src.mcp_host import policy
    try:
        why = policy.reads_only_refusal(tool_name)
    except Exception:
        logger.warning("MCP read-only mark of %s not read", tool_name, exc_info=True)
        why = f"{tool_name} could not be checked"
    if not why:
        return ""
    if is_ask(denied):
        return ASK_REFUSAL.format(what=why)
    return (f"{'Started from a Plan mode turn' if inherited else 'Plan mode'}: {why}. Put the change in "
            f"{'your report' if inherited else 'the plan'} instead.")


def plan_mode_markers(denied) -> Set[str]:
    """Plan-mode action markers in a denial set (sealed or inherited)."""
    return {d for d in (denied or ()) if isinstance(d, str) and d.endswith(PLAN_MODE_READ_ONLY_SUFFIX)}


def inherited_mode(denied) -> str:
    """Name of the restricted mode a denial set carries ("" = none known)."""
    from src.constants import INHERITED_MODE_ASK, INHERITED_MODE_PLAN
    return INHERITED_MODE_ASK if is_ask(denied) else INHERITED_MODE_PLAN if plan_mode_markers(denied) else ""


ASK_SHELL = "{tool} runs only plain lookups (ls, cat, head, tail, find, rg, grep, wc, stat, git status / log / diff)"
ASK_REFUSAL = ("This chat is set to Ask: it only looks and answers, so {what}. Nothing was changed. Answer with what "
               "you can read; if a change is needed, say what it would be and that the user can pick another type "
               "(Auto, Plan, Goal) beside the persona.")


def plan_mode_refusal(tool_name, *, inherited: bool, read_actions: bool = False, drafts: str = "",
                      check: bool = False, ask: bool = False) -> str:
    """model-facing Plan-mode refusal; ``inherited`` = child / continuation of a Plan-mode turn
    ``drafts`` = the chat's drafts folder (a wiki write outside it); ``check`` = the plan check turn."""
    if check:
        return (f"Plan check: {tool_name} can only be read until your verdict. If something is not done, report "
                "report_plan_check {\"passed\": false, \"note\": \"...\", \"redo_steps\": [N]}; the tools open for them in this "
                "same turn.")
    if ask:
        if tool_name in PLAN_MODE_REVIEWED_TOOLS:
            return ASK_REFUSAL.format(what=ASK_SHELL.format(tool=tool_name))
        return ASK_REFUSAL.format(what=f"{tool_name} can only read (list, search, view)" if read_actions or drafts
                                  else f"{tool_name} can't be used")
    head = ("Started from a Plan mode turn: " if inherited else "Plan mode: ")
    if drafts:
        return (head + f"drafts only under {drafts}/ (write_wiki write / append / set_props there); "
                "other pages and data are read-only here. Put the change in the plan instead.")
    if read_actions:
        body = f"{tool_name} can only be read now (list, search, view/read)."
    else:
        body = f"{tool_name} isn't allowed in Plan mode."
    tail = (" Put the change in your report." if inherited else " Put the change in the plan instead.")
    return head + body + tail


def read_only_disabled_tools(read_action_tools=()) -> Set[str]:
    """Lookout read-only denylist. Fails closed."""
    keep = frozenset(read_action_tools or ()) & READ_ACTION_GATED_TOOLS
    denied = set(plan_mode_disabled_tools()) | (READ_ACTION_GATED_TOOLS - keep)
    denied |= {f"{name}{PLAN_MODE_READ_ONLY_SUFFIX}" for name in keep}
    denied.add("ask_user")
    denied.add("propose_plan")
    denied.add("update_goal")
    denied.add("delegate_task")
    denied.update(PLAN_MODE_REVIEWED_TOOLS)
    return denied


def email_tool_policy_names(tool_name: str) -> frozenset:
    """All alias spellings of tool name.

    Every gate must match full alias set (bare email + mcp__email__).
    """
    if not isinstance(tool_name, str):
        return frozenset((tool_name,))
    if tool_name in BUILTIN_EMAIL_TOOLS:
        return frozenset((tool_name, f"mcp__email__{tool_name}"))
    if tool_name.startswith("mcp__email__"):
        bare = tool_name[len("mcp__email__"):]
        if bare in BUILTIN_EMAIL_TOOLS:
            return frozenset((tool_name, bare))
    return frozenset((tool_name,))


def is_public_blocked_tool(tool_name: Optional[str]) -> bool:
    """True when non-admin/public user must not run tool.

    Fails closed: non-string name blocked; ``None`` / "" = nothing to gate.
    """
    if tool_name is None or tool_name == "":
        return False
    if not isinstance(tool_name, str):
        return True
    return tool_name in NON_ADMIN_BLOCKED_TOOLS or tool_name.startswith("mcp__")


def owner_is_admin_or_single_user(owner: Optional[str]) -> bool:
    """True for admins or single-user mode (``AUTH_ENABLED=false``).

    Pre-setup (no admin yet) is non-admin, else shell open to any caller.
    """
    try:
        from core.deps import _auth_disabled

        if _auth_disabled():
            return True

        try:
            from core.auth import shared_auth
        except ImportError:
            from core.auth import AuthManager as shared_auth

        auth = shared_auth()
        if not auth.is_configured:
            return False
        return bool(owner and auth.is_admin(owner))
    except Exception as exc:
        logger.warning("Unable to evaluate owner admin status: %s", exc)
        return False


def blocked_tools_for_owner(owner: Optional[str]) -> Set[str]:
    """Tools disabled for owner under public-user policy."""
    if owner_is_admin_or_single_user(owner):
        return set()
    return set(NON_ADMIN_BLOCKED_TOOLS)


def run_denied_tools(owner: Optional[str]) -> Set[str]:
    """Denials for runs outside chat turn."""
    denied: Set[str] = set()
    try:
        from src.settings.store import get_setting
        global_disabled = get_setting("disabled_tools", [])
        if isinstance(global_disabled, list):
            denied.update(str(t) for t in global_disabled if t)
    except Exception as exc:
        logger.warning("disabled_tools setting not read: %s", exc)
    privileges: dict = {}
    try:
        from core.deps import _auth_disabled
        if owner and not _auth_disabled():
            try:
                from core.auth import shared_auth
            except ImportError:
                from core.auth import AuthManager as shared_auth
            auth = shared_auth()
            if auth.is_configured:
                privileges = auth.get_privileges(owner) or {}
    except Exception as exc:
        logger.warning("privileges not read for %s: %s", owner, exc)
    if privileges:
        if not privileges.get("can_use_bash", True):
            from src.tools.turn_contract import FAMILY_TOOLS
            denied.update(FAMILY_TOOLS["shell_files"])
        if not privileges.get("can_use_documents", True):
            denied.update({"manage_documents", "create_document", "edit_document",
                           "update_document", "suggest_document"})
        if not privileges.get("can_generate_images", True):
            denied.update({"generate_image", "edit_image"})
        if not privileges.get("can_manage_memory", True):
            denied.update({"manage_memory", "manage_skills"})
        if not privileges.get("can_use_research", True):
            denied.update({"trigger_research", "manage_research"})
    denied |= blocked_tools_for_owner(owner)
    try:
        from src.agent.loop import _load_mcp_disabled_map
        for server_id, names in (_load_mcp_disabled_map() or {}).items():
            denied.update(f"mcp__{server_id}__{name}" for name in names)
    except Exception as exc:
        logger.warning("MCP tool switches not read: %s", exc)
    return denied


def delegated_credential_blocked_tools() -> Set[str]:
    """Tools API-token runs must not reach: non-admin policy."""
    return set(NON_ADMIN_BLOCKED_TOOLS)
