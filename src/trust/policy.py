"""Per-turn tool policy for agent execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Iterable, Mapping, Optional, Set


GUIDE_ONLY_DIRECTIVE = (
    "## GUIDE-ONLY MODE - TOOL POLICY\n"
    "Tool use is switched off for this turn. Do not call tools, do not "
    "run shell commands, and do not inspect local files or the environment. "
    "Respond in normal text by guiding the user or asking them to paste the "
    "output they will produce locally."
)

WEB_TOOL_NAMES = frozenset({"web_search", "web_fetch", "get_weather"})
from src.constants import WEB_OFF_RESEARCH_ACTIONS, WEB_OFF_TOOLS  # noqa: E402


# No tool toggles from message wording. Turning a switch on is the user's call, so asking is offered only for
# switches, never as the default next step.
from src.constants import TOOL_OFF_NEXT as ASK_USER_HINT  # noqa: E402


def disabled_tool_reason(tool_name: object) -> str:
    """Model-facing reason tool is off, plus next step."""
    name = str(tool_name or "")
    if name in WEB_OFF_TOOLS:
        return ("Web is off for this chat (the Web button in the composer, or Settings > Agent Tools). "
                + ASK_USER_HINT)
    if name == "bash":
        return ("Shell is off for this chat (the Shell button in the composer; also Settings > Agent Tools "
                "or account permissions). " + ASK_USER_HINT)
    return ("Switched off for this request (Settings > Agent Tools, tool policy or account permissions). "
            + ASK_USER_HINT)


def tool_toggle_enabled(value: object) -> bool:
    """True only for explicit true-like toggle values."""

    return str(value).lower() == "true"


def tool_toggle_explicitly_denied(value: object) -> bool:
    """True when caller explicitly sent non-true toggle."""

    return value is not None and not tool_toggle_enabled(value)


def is_web_search_explicitly_denied(allow_web_search: object) -> bool:
    """Web-search toggle explicitly false."""

    return tool_toggle_explicitly_denied(allow_web_search)


def web_search_enabled_for_turn(allow_web_search: object, use_web: object = None) -> bool:
    """True only on explicit enable. Explicit ``allow_web_search=false`` wins."""

    if is_web_search_explicitly_denied(allow_web_search):
        return False
    return tool_toggle_enabled(allow_web_search) or tool_toggle_enabled(use_web)


def web_toggle_setting(owner: Optional[str], mode: object = "agent") -> bool:
    """user's Web toggle pref per mode; unset = composer default."""

    from src.constants import WEB_TOGGLE_DEFAULTS, WEB_TOGGLE_PREF_KEY

    key = "agent" if str(mode or "").strip().lower() == "agent" else "chat"
    try:
        from src.settings.routes.prefs import _load_for_user

        value = (_load_for_user(owner or None) or {}).get(WEB_TOGGLE_PREF_KEY)
    except Exception:
        value = None
    if isinstance(value, dict) and isinstance(value.get(key), bool):
        return value[key]
    return bool(WEB_TOGGLE_DEFAULTS[key])


@dataclass(frozen=True)
class ToolPolicy:
    """Effective tool behavior for one agent turn."""

    disabled_tools: frozenset[str] = frozenset()
    hidden_tools: frozenset[str] = frozenset()
    reasons: Mapping[str, str] = field(default_factory=dict)
    mode: str = "normal"
    block_all_tool_calls: bool = False
    disable_mcp: bool = False

    def all_disabled_names(self) -> Set[str]:
        return set(self.disabled_tools) | set(self.hidden_tools)

    def blocks(self, tool_name: Optional[str]) -> bool:
        if not tool_name:
            return False
        return self.block_all_tool_calls or tool_name in self.disabled_tools or tool_name in self.hidden_tools

    def reason_for(self, tool_name: Optional[str]) -> str:
        if tool_name and tool_name in self.reasons:
            return self.reasons[tool_name]
        if self.block_all_tool_calls and self.mode == "guide_only":
            return "Tool use is disabled for this guide-only turn."
        return disabled_tool_reason(tool_name)


def known_tool_names() -> Set[str]:
    """Native tool names for prompt hiding and denylisting."""

    from src.tools.categories import BUILTIN_TOOLS

    names = set(BUILTIN_TOOLS)
    try:
        from src.tools.schemas import FUNCTION_TOOL_SCHEMAS

        for schema in FUNCTION_TOOL_SCHEMAS:
            name = (schema.get("function") or {}).get("name") or schema.get("name")
            if name:
                names.add(name)
    except Exception:
        pass
    try:
        from src.agent.loop import TOOL_SECTIONS

        names.update(TOOL_SECTIONS.keys())
    except Exception:
        pass
    try:
        from src.trust.security import PLAN_MODE_READONLY_TOOLS, _PLAN_MODE_KNOWN_MUTATORS

        names.update(PLAN_MODE_READONLY_TOOLS)
        names.update(_PLAN_MODE_KNOWN_MUTATORS)
    except Exception:
        pass
    return names


def build_effective_tool_policy(
    *,
    disabled_tools: Optional[Iterable[str]] = None,
) -> ToolPolicy:
    """Compose turn policy from disabled-tool denylist. Never reads message text."""

    disabled = {str(t) for t in (disabled_tools or []) if t}
    reasons = {tool: disabled_tool_reason(tool) for tool in disabled}
    return ToolPolicy(
        disabled_tools=frozenset(disabled),
        hidden_tools=frozenset(),
        reasons=MappingProxyType(dict(reasons)),
    )


def guide_only_tool_policy(
    reason: str = "guide-only mode requested",
    *,
    disabled_tools: Optional[Iterable[str]] = None,
) -> ToolPolicy:
    """Explicit no-tools policy; every tool hidden and blocked."""

    disabled = {str(t) for t in (disabled_tools or []) if t}
    all_tools = known_tool_names()
    disabled.update(all_tools)
    reasons = {tool: "Tool is disabled for this request." for tool in disabled}
    reasons.update({tool: f"{reason}." for tool in all_tools})
    return ToolPolicy(
        disabled_tools=frozenset(disabled),
        hidden_tools=frozenset(all_tools),
        reasons=MappingProxyType(dict(reasons)),
        mode="guide_only",
        block_all_tool_calls=True,
        disable_mcp=True,
    )
