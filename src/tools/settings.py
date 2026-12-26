"""Settings cards per agent tool."""
from __future__ import annotations

from typing import Optional

_RESEARCH = ("research.defaults",)
_FILES = ("files.access",)
_SHELL = ("approvals.review",)
_DOCUMENTS = ("documents.writing",)
_EMAIL_WRITE = ("approvals.review",)
_IMAGES = ("role.image",)
_TRUST = ("integrations.offered",)

TOOL_CARDS: dict[str, tuple[str, ...]] = {
    "ask_lookout": ("lookout.core", "lookout.limits",
                    "role.teacher"),
    "suggest_persona": ("personas.switch",),
    "propose_plan": ("agent.loop", "approvals.review"),
    "update_steps": ("agent.loop", "approvals.review"),
    "log_plan_item": ("agent.loop",),
    "update_acceptance": ("agent.loop",),
    "report_plan_check": ("agent.loop",),
    "request_tools": ("agent.loop",),
    "use_tool": ("agent.loop",),
    "delegate_task": ("agent.continuations",),
    "schedule_wakeup": ("agent.continuations",),
    "update_goal": ("agent.continuations",),
    "lead_workers": ("agent.continuations",),
    "web_search": ("web.search",),
    "web_fetch": ("web.reader",),
    "trigger_research": _RESEARCH,
    "manage_research": _RESEARCH,
    "read_file": _FILES, "glob": _FILES, "grep": _FILES, "ls": _FILES,
    "write_file": _FILES, "edit_file": _FILES, "apply_patch": _FILES, "extract_archive": _FILES,
    "bash": _SHELL, "host_shell": _SHELL,
    "python": _SHELL + ("python.packages",),
    "create_document": _DOCUMENTS, "edit_document": _DOCUMENTS, "update_document": _DOCUMENTS,
    "suggest_document": _DOCUMENTS, "manage_documents": _DOCUMENTS,
    "draft_email": _EMAIL_WRITE, "draft_email_reply": _EMAIL_WRITE,
    "send_email": _EMAIL_WRITE, "reply_to_email": _EMAIL_WRITE,
    "resolve_entity": ("entities.chat",),
    "find_entities": ("entities.chat",), "change_entity": ("entities.chat",),
    "entity_facts": ("entities.chat",), "link_entities": ("entities.chat",),
    "find_tasks": ("approvals.review",), "change_task": ("approvals.review",),
    "organise_tasks": ("approvals.review",),
    "manage_project": ("projects.lifecycle",),
    "find_issues": ("integrations.forge",), "change_issue": ("integrations.forge",),
    "find_automations": ("automations.run",), "save_automation": ("automations.run", "role.task"),
    "automation_settings": ("automations.run", "role.task"),
    "control_automation": ("automations.run", "role.task"), "overnight_queue": ("automations.run",),
    "continue_later": ("automations.run",),
    "generate_image": _IMAGES, "edit_image": _IMAGES,
    "inspect_media": ("role.vision",),
    "transcribe_media": ("voice.stt",),
    "text_to_speech": ("voice.tts",),
    "manage_memory": ("memory.retrieval", "memory.library"),
    "manage_skills": ("skills.injection",),
    "manage_mcp": _TRUST,
    "manage_vault": ("trust.vault",),
    "api_call": _TRUST,
}

CARD_ANCHORS: dict[str, tuple[str, str]] = {}


def card_keys(card_id: str) -> tuple[str, ...]:
    """Setting keys card edits."""
    from src.settings.schema import card_keys as _keys
    return tuple(_keys(card_id))


def cards_for(tool: str) -> tuple[str, ...]:
    """Cards of ``tool``. MCP tools share trust card."""
    name = str(tool or "")
    if name in TOOL_CARDS:
        return TOOL_CARDS[name]
    if name.startswith("mcp__"):
        return _TRUST
    return ()


def settings_for(tool: str) -> tuple[str, ...]:
    """Card keys in order (``#id`` for keyless)."""
    out: list[str] = []
    for card in cards_for(tool):
        keys = card_keys(card) or ((CARD_ANCHORS[card][0],) if card in CARD_ANCHORS else ())
        out.extend(k for k in keys if k not in out)
    return tuple(out)


TOOL_SETTINGS: dict[str, tuple[str, ...]] = {tool: settings_for(tool) for tool in TOOL_CARDS}


def settings_link(key: str) -> Optional[dict]:
    """Setting location dict, or None."""
    from src.settings import sections as ss
    section = ss.section_of(key)
    if not section:
        return None
    tab = next((t for sid, _label, t, _p in ss.SECTIONS if sid == section), "")
    from src.models.hosts import ROLE_FALLBACK_KEYS, ROLE_SETTING_KEYS
    if key in {k for pair in ROLE_SETTING_KEYS.values() for k in pair} | set(ROLE_FALLBACK_KEYS.values()):
        tab = "roles"
    return {"key": key, "label": ss.label_of(key), "section": section, "tab": tab}


def tool_settings_payload(tool: str) -> Optional[dict]:
    """``/api/tools`` settings field."""
    cards = cards_for(tool)
    if not cards:
        return None
    tab = ""
    for card in cards:
        if card in CARD_ANCHORS:
            tab = CARD_ANCHORS[card][1]
            break
        link = next((settings_link(k) for k in card_keys(card) if settings_link(k)), None)
        if link and link["tab"]:
            tab = link["tab"]
            break
    return {"cards": list(cards), "keys": list(settings_for(tool)), "tab": tab}
