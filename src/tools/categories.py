"""tool-category map, one category per built-in tool. MCP -> ``integrations``; unknown -> ``other``. Ids stable
(Settings page ids).
"""
from __future__ import annotations

from typing import Optional

CATEGORIES: tuple[tuple[str, str, str], ...] = (
    ("core", "Conversation", "Ask the user or the Lookout, plans, checklists, personas, date math, more tools"),
    ("web", "Web & research", "Web search, page reading, research, YouTube, weather"),
    ("files", "Files", "Read, search and edit files in the workspace"),
    ("code", "Shell & code", "Shell commands, Python, background jobs"),
    ("documents", "Documents", "Create, edit and organise documents"),
    ("email", "Email", "Read, search, draft, send and tidy email"),
    ("entities", "Entities", "Who's who: people (contacts) and organisations"),
    ("organizer", "Wiki, tasks & calendar", "Wiki pages, tasks (the calendar's items) and projects"),
    ("automations", "Automations", "Scheduled and recurring agent runs"),
    ("media", "Media, charts, diagrams & animations (SVG files too)", "Image generation and editing, charts, "
     "diagrams, cards (make_graphic), own drawings and animations incl. animated SVG files (draw_custom), "
     "characters acting (animate_puppets), saved visual items (find_visual), image/audio/video inspection, "
     "transcription"),
    ("memory", "Memory & skills", "Saved memories and skills"),
    ("agents", "Agents & chats", "Other models, sub-agents and chats"),
    ("models", "Models & serving", "Models, model hosts and roles"),
    ("system", "System", "App settings, UI, MCP servers, webhooks, API tokens"),
    ("integrations", "Integrations & MCP", "HTTP API calls and tools from MCP servers"),
)
CATEGORY_IDS = tuple(c[0] for c in CATEGORIES)
OTHER = "other"
MCP_CATEGORY = "integrations"

_BY_CATEGORY: dict[str, tuple[str, ...]] = {
    "core": ("ask_user", "update_steps", "log_plan_item", "update_acceptance", "report_plan_check",
             "propose_plan", "suggest_persona", "request_tools",
             "use_tool",
             "ask_lookout",
             "set_delivery",
             "continue_later",
             "send_user",
             "update_goal",
             "time_calc"),
    "web": ("web_search", "web_fetch", "trigger_research", "manage_research",
            "youtube_tool", "get_weather"),
    "files": ("read_file", "write_file", "edit_file", "apply_patch", "glob", "grep", "ls",
              "get_workspace", "extract_text",
              "extract_archive"),
    "code": ("bash", "host_shell", "python", "manage_bg_jobs",
             "install_packages",
             "find_issues", "change_issue"),
    "documents": ("create_document", "edit_document", "update_document", "suggest_document",
                  "manage_documents"),
    "email": ("list_email_accounts", "list_emails", "read_email", "search_emails", "draft_email",
              "draft_email_reply", "send_email", "reply_to_email",
              "manage_email", "unsubscribe_email", "scan_email_unsubscribes", "scan_spam",
              "download_attachment"),
    "entities": ("resolve_entity", "find_entities", "change_entity", "entity_facts", "link_entities"),
    "organizer": ("find_wiki", "write_wiki", "organise_wiki", "file_to_wiki", "wiki_canvas",
                  "find_tasks", "change_task", "organise_tasks",
                  "manage_project", "manage_review",
                  "manage_open_items",
                  "manage_timeline"),
    "automations": ("find_automations", "save_automation", "automation_settings", "control_automation",
                    "overnight_queue"),
    "media": ("generate_image", "edit_image", "make_graphic", "draw_custom", "animate_puppets", "find_visual",
              "manage_gallery", "inspect_media", "transcribe_media",
              "text_to_speech", "edit_video", "render_video", "find_cuts",
              "manage_storyboard"),
    "memory": ("manage_memory", "manage_skills"),
    "agents": ("chat_with_model", "create_session", "list_sessions",
               "manage_session", "send_to_session", "search_chats", "read_chat", "delegate_task",
               "schedule_wakeup",
               "lead_workers"),
    "models": ("manage_models",),
    "system": ("manage_settings", "ui_control", "manage_mcp", "manage_webhooks", "manage_tokens",
               "app_api",
               "manage_vault"),
    "integrations": ("api_call",),
}

TOOL_CATEGORY: dict[str, str] = {
    tool: category for category, tools in _BY_CATEGORY.items() for tool in tools
}
BUILTIN_TOOLS: frozenset[str] = frozenset(TOOL_CATEGORY)


def tools_in(*categories: str) -> frozenset[str]:
    """Every built-in tool of the given category ids."""
    unknown = [c for c in categories if c not in _BY_CATEGORY]
    if unknown:
        raise KeyError(f"unknown tool categories: {unknown}")
    return frozenset(t for c in categories for t in _BY_CATEGORY[c])

_DISPLAY_NAMES = {
    "bash": "Shell", "host_shell": "Host shell", "python": "Python", "ls": "List folder",
    "glob": "Find files", "grep": "Search in files", "api_call": "API call", "app_api": "App API",
    "ui_control": "UI control", "update_steps": "Plan steps", "log_plan_item": "Plan items", "update_acceptance": "Acceptance points", "report_plan_check": "Plan check verdict", "propose_plan": "Propose a plan", "suggest_persona": "Suggest a persona", "ask_lookout": "Ask the Lookout",
    "set_delivery": "Run delivery (automations)",
    "continue_later": "Continue later (automation runs)",
    "find_automations": "Automations (read)", "save_automation": "Automations (save)",
    "automation_settings": "Automations (settings)",
    "control_automation": "Automations (run, pause, delete)", "overnight_queue": "Overnight queue",
    "send_user": "Message to you (Messages)",
    "update_goal": "Goal progress (goal chats)",
    "lead_workers": "Project lead workers (lead chats)",
    "manage_mcp": "MCP servers", "manage_tokens": "API tokens",
    "youtube_tool": "YouTube", "trigger_research": "Start research", "manage_research": "Research runs",
    "manage_bg_jobs": "Background jobs",
    "find_tasks": "Tasks (read)", "change_task": "Tasks (change)", "organise_tasks": "Task lists & templates",
    "find_wiki": "Wiki (read)", "write_wiki": "Wiki (write)", "organise_wiki": "Wiki (organise)",
    "file_to_wiki": "File to wiki", "wiki_canvas": "Wiki canvases",
    "text_to_speech": "Text to speech",
    "delegate_task": "Helpers (sub-agents)",
    "schedule_wakeup": "Wakeups (continue later)",
    "request_tools": "Request tools (turn)",
    "use_tool": "Use a granted tool (turn)",
    "manage_project": "Projects",
    "manage_review": "Wiki review",
    "manage_open_items": "Wiki open items",
    "manage_timeline": "Timeline",
    "manage_gallery": "Gallery albums",
    "edit_video": "Video edit list", "render_video": "Video render", "find_cuts": "Video cuts and sounds",
    "manage_storyboard": "Storyboards",
    "manage_vault": "Keys",
    "time_calc": "Date & time math",
    "install_packages": "Python packages",
    "find_issues": "Forgejo issues (read)", "change_issue": "Forgejo issues (change)",
}


def category_of(tool: str) -> str:
    name = str(tool or "")
    if name in TOOL_CATEGORY:
        return TOOL_CATEGORY[name]
    if name.startswith("mcp__"):
        return MCP_CATEGORY
    return OTHER


def display_name(tool: str) -> str:
    name = str(tool or "")
    if name in _DISPLAY_NAMES:
        return _DISPLAY_NAMES[name]
    if name.startswith("manage_"):
        name = name[len("manage_"):]
    text = name.replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def short_description(tool: str, schemas: Optional[dict] = None, limit: int = 90) -> str:
    """First sentence of schema description, cut to ``limit``."""
    if schemas is None:
        schemas = _schemas_by_name()
    desc = str((schemas.get(tool) or {}).get("description") or "").strip()
    if not desc:
        return ""
    first = desc.split("\n", 1)[0]
    for stop in (". ", "; "):
        if stop in first:
            first = first.split(stop, 1)[0]
            break
    first = first.rstrip(".")
    from core.text_clip import clip
    return clip(first, limit)


def _schemas_by_name() -> dict:
    try:
        from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    except Exception:
        return {}
    out = {}
    for schema in FUNCTION_TOOL_SCHEMAS:
        fn = schema.get("function", schema) if isinstance(schema, dict) else {}
        if fn.get("name"):
            out[fn["name"]] = fn
    return out


def categories_payload() -> list[dict]:
    """Categories in display order, ``other`` last."""
    return [{"id": cid, "label": label, "description": desc} for cid, label, desc in CATEGORIES] + [
        {"id": OTHER, "label": "Other", "description": "Tools without a category"}
    ]


RISK_LEVELS = ("destructive", "external", "code", "admin", "write", "read")
_RISK_EFFECTS = {
    "destructive": {"destructive"},
    "external": {"external_side_effect", "network_egress"},
    "code": {"execute_code"},
    "admin": {"admin_change"},
    "write": {"write_workspace", "write_private", "ui_side_effect"},
}


_SYNCED_EXTERNALLY = frozenset({"change_task", "organise_tasks"})


def _synced_externally(tool: str) -> bool:
    return tool in _SYNCED_EXTERNALLY


def _action_values(tool: str) -> list[str]:
    params = (_schemas_by_name().get(tool) or {}).get("parameters") or {}
    action = (params.get("properties") or {}).get("action") or {}
    return [a for a in action.get("enum") or () if isinstance(a, str)]


def risk_of(tool: str) -> str:
    """Strongest RISK_LEVELS over base effects and schema actions; unknown -> "external"."""
    from src.trust.capabilities import capabilities_for_action, capabilities_for_tool
    caps = capabilities_for_tool(tool)
    if not caps.known:
        return "external"
    effects = {e.value for e in caps.effects}
    for action in _action_values(tool):
        effects |= {e.value for e in capabilities_for_action(tool, {"action": action}).effects}
    if _synced_externally(tool) and effects & _RISK_EFFECTS["write"]:
        effects.add("external_side_effect")
    for level in RISK_LEVELS[:-1]:
        if effects & _RISK_EFFECTS[level]:
            return level
    return "read"


def tools_payload(names, disabled) -> list[dict]:
    """``/api/tools`` row: id, enabled, category, name, desc, ``tokens`` (schema/4)."""
    import json
    from src.trust.safety_labels import always_on, bulk_protected, tool_safety
    from src.tools.settings import tool_settings_payload
    schemas = _schemas_by_name()
    disabled = set(disabled or ())
    locked = {name: always_on(name) for name in names}
    return [
        {"id": name, "enabled": name not in disabled or locked[name], "category": category_of(name),
         "name": display_name(name), "desc": short_description(name, schemas),
         "tokens": len(json.dumps(schemas[name])) // 4 if name in schemas else 0,
         "risk": risk_of(name),
         "safety": tool_safety(name), "protected": bulk_protected(name), "locked": locked[name],
         "settings": tool_settings_payload(name)}
        for name in names
    ]
