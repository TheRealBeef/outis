"""Turn contract: freeze offered tools. required <= offered <= executable.

Selection never grants; model asks via request_tools."""
from __future__ import annotations

import json
from contextlib import aclosing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
from inspect import signature
from types import MappingProxyType
from typing import Iterable, Mapping

from src.constants import VISUAL_TOOLS
from src.constants import WIKI_TOOLS
from src.constants import TASK_TOOLS
from src.tools.categories import tools_in
from src.trust.policy import ToolPolicy


FAMILY_TOOLS = {
    "calendar": frozenset({"find_tasks", "change_task"}),
    "notes": frozenset(WIKI_TOOLS),
    # to-dos never offer the automation tools.
    "tasks": TASK_TOOLS,
    "automations": frozenset({"find_automations", "save_automation", "automation_settings", "control_automation",
                              "overnight_queue"}),
    "reminders": frozenset({"find_tasks", "change_task"}),
    "skills": frozenset({"manage_skills"}),
    "memory": frozenset({"manage_memory", "search_chats", "read_chat"}),
    "documents": tools_in("documents"),
    "email": tools_in("email", "entities"),
    "search_browser": frozenset({"web_search", "web_fetch", "get_weather", "youtube_tool"}),
    "shell_files": tools_in("files", "code") | {"inspect_media", "transcribe_media"},
    "admin": (tools_in("models", "system", "integrations") - {"ui_control"})
                      | {"list_sessions", "manage_session", "create_session", "send_to_session", "chat_with_model"},
    "ui": frozenset({"ui_control"}),
    "research": frozenset({"trigger_research", "manage_research"}),
    "contacts": tools_in("entities"),
    "sessions": frozenset({"list_sessions", "manage_session", "create_session", "send_to_session", "chat_with_model"}),
    "image_generation": frozenset({"generate_image"}),
    "image_editing": frozenset({"edit_image"}),
    "transcription": frozenset({"transcribe_media"}),
    "speech": frozenset({"text_to_speech"}),
    "delegation": frozenset({"delegate_task", "schedule_wakeup"}),
    "visuals": VISUAL_TOOLS,
    "time": frozenset({"time_calc"}),
    "media_inspection": frozenset({"inspect_media"}),
    "ocr": frozenset({"extract_text"}),
}

CONTRACT_CORE_TOOLS = frozenset({
    "bash", "python", "read_file", "web_search", "web_fetch", "ask_user",
})

def _families_for_tool(tool: str) -> frozenset[str]:
    """Resolve overlapping helper tools to their product family."""
    bare = str(tool or "")
    if bare.startswith("mcp__email__"):
        bare = bare[len("mcp__email__"):]
    if bare in {"find_entities", "change_entity", "entity_facts", "link_entities", "resolve_entity"}:
        return frozenset({"contacts"})
    if bare in {"list_sessions", "manage_session", "create_session", "send_to_session",
                "chat_with_model"}:
        return frozenset({"sessions"})
    if bare in TASK_TOOLS:
        return frozenset({"tasks"})
    # composite request family, never a tool's own
    return frozenset(family for family, tools in FAMILY_TOOLS.items()
                     if bare in tools and family != "reminders")


def canonical_tool(name: str) -> str:
    name = str(name or "")
    return name.rsplit("__", 1)[-1] if name.startswith("mcp__email__") else name


@dataclass(frozen=True)
class TurnContract:
    capabilities: frozenset[str]
    required: frozenset[str]
    offered: frozenset[str]
    executable: frozenset[str]
    unavailable: frozenset[str]
    schema_json: tuple[str, ...]
    active_capabilities: frozenset[str] = frozenset()
    selection_mode: str = "sealed"
    inventory_json: Mapping[str, str] | None = field(default=None, compare=False, repr=False)
    chat_grants: tuple[str, ...] = field(default=(), compare=False)
    chat_scope: Mapping[str, str] | None = field(default=None, compare=False, repr=False)
    array: tuple[str, ...] | None = field(default=None, compare=False)
    # Resumed run: tools[] stays as first sent; a tool switched off meanwhile is refused when called.
    pinned: bool = field(default=False, compare=False)
    # Known cause per withheld tool (request_tools refusal text)
    reasons: Mapping[str, str] = field(default_factory=dict, compare=False, repr=False)
    # The chat's MCP servers (src/mcp_host/chat_servers.View); None = no such view, every server counts as connected
    mcp: object = field(default=None, compare=False, repr=False)

    def seed_chat_grants(self, entries: Iterable, *, scope: Mapping[str, str] | None = None) -> list[str]:
        """Offer chat's earlier grants after base tools. Returns names offered."""
        names, folded = [], []
        for entry in entries or ():
            name = str((entry.get("name") if isinstance(entry, dict) else entry) or "")
            if not name or name in names:
                continue
            self.grant([name])
            if name in self.offered:
                names.append(name)
                if isinstance(entry, dict) and entry.get("folded") is True:
                    folded.append(name)
        self.fold(folded)
        object.__setattr__(self, "chat_grants", tuple(names))
        if scope is not None:
            object.__setattr__(self, "chat_scope", MappingProxyType(dict(scope)))
        return names

    def __post_init__(self):
        if not self.required <= self.offered <= self.executable:
            raise ValueError("Turn contract violates required <= offered <= executable")
        names = {json.loads(s)["function"]["name"] for s in self.schema_json}
        if names != set(self.offered):
            raise ValueError("Turn contract schema inventory differs from offered tools")

    def fix_array(self) -> None:
        """Freeze tools[] to the tools offered now; later grants stay out of it."""
        if self.array is None:
            object.__setattr__(self, "array", tuple(json.loads(s)["function"]["name"] for s in self.schema_json))

    def pin(self) -> None:
        """From now on tools[] stays as sent; denials only stop the call."""
        object.__setattr__(self, "pinned", True)

    def fold(self, names: Iterable[str]) -> list[str]:
        """Add offered grants to a fixed tools[] (compaction: cache restarts). Returns names added."""
        if self.array is None:
            return []
        added = [n for n in dict.fromkeys(str(x) for x in names or ()) if n in self.offered and n not in self.array]
        if added:
            object.__setattr__(self, "array", self.array + tuple(added))
        return added

    def unfolded(self) -> list[str]:
        """Offered tools outside the fixed tools[] (offer order)."""
        if self.array is None:
            return []
        names = [json.loads(s)["function"]["name"] for s in self.schema_json]
        return [n for n in names if n not in self.array]

    def grant(self, names: Iterable[str]) -> list[str]:
        """Add executable tools to offer (with their TOOL_GRANT_COMPANIONS). Returns names added."""
        from src.constants import TOOL_GRANT_COMPANIONS
        inventory = self.inventory_json or {}
        added = []
        offered = set(self.offered)
        schema_json = list(self.schema_json)
        names = list(names)
        names += [c for n in list(names) for c in TOOL_GRANT_COMPANIONS.get(n, ())]
        for name in names:
            if name in offered or name not in self.executable or name not in inventory:
                continue
            offered.add(name)
            schema_json.append(inventory[name])
            added.append(name)
        if added:
            object.__setattr__(self, "offered", frozenset(offered))
            object.__setattr__(self, "schema_json", tuple(schema_json))
        return added

    def withhold(self, names: Iterable[str]) -> list[str]:
        """Drop runtime-denied tools from contract. Returns names removed."""
        if self.selection_mode != "model":
            return []
        drop = {canonical_tool(str(n)) for n in names or () if n}
        if self.pinned:
            drop -= {canonical_tool(n) for n in self.array or ()}
        gone = sorted(n for n in self.executable if canonical_tool(n) in drop and n not in self.required)
        if not gone:
            return []
        object.__setattr__(self, "executable", frozenset(self.executable - set(gone)))
        object.__setattr__(self, "offered", frozenset(self.offered - set(gone)))
        object.__setattr__(self, "schema_json", tuple(
            s for s in self.schema_json if json.loads(s)["function"]["name"] not in gone))
        if self.inventory_json is not None:
            object.__setattr__(self, "inventory_json", MappingProxyType(
                {k: v for k, v in self.inventory_json.items() if k not in gone}))
        object.__setattr__(self, "chat_grants", tuple(n for n in self.chat_grants if n not in gone))
        if self.array is not None:
            object.__setattr__(self, "array", tuple(n for n in self.array if n not in gone))
        return gone

    def note_reasons(self, reasons: Mapping[str, str]) -> None:
        """Record why tools are withheld this turn (cause + next step)."""
        merged = {**dict(self.reasons or {}), **{str(k): str(v) for k, v in (reasons or {}).items() if v}}
        object.__setattr__(self, "reasons", MappingProxyType(merged))

    def __hash__(self):
        return hash((self.capabilities, self.required, self.selection_mode))

    def permits(self, name: str) -> bool:
        if self.selection_mode != "model" and canonical_tool(name) == "request_tools":
            return True
        return canonical_tool(name) in {canonical_tool(n) for n in self.offered}

    def set_mcp(self, view) -> None:
        object.__setattr__(self, "mcp", view)

    def mcp_refusal(self, name: str) -> str:
        """The chat's own switch for this MCP tool's server, read now ("" = on)."""
        if self.mcp is None or not str(name or "").startswith("mcp__"):
            return ""
        from src.mcp_host import chat_servers
        return chat_servers.refused(self.mcp.session_id, name)

    def admit(self, name: str) -> bool:
        """Permits, or model mode: executable tool granted on call (as request_tools)."""
        if self.mcp_refusal(name):
            return False
        if self.permits(name):
            return True
        if self.selection_mode != "model":
            return False
        from src.tools.request import grant_on_call
        return bool(grant_on_call(self, name))

    def schemas(self) -> list[dict]:
        """Every offered schema (copies: formatting must not mutate contract)."""
        return [json.loads(value) for value in self.schema_json]

    def array_schemas(self) -> list[dict]:
        """tools[] payload: the fixed array in its order, else every offered schema."""
        if self.array is None:
            return self.schemas()
        by_name = {json.loads(s)["function"]["name"]: s for s in self.schema_json}
        return [json.loads(by_name[n]) for n in self.array if n in by_name]

    def audit(self) -> dict:
        result = {"capabilities": sorted(self.capabilities), "required": sorted(self.required),
                "offered": sorted(self.offered), "executable": sorted(self.executable),
                "unavailable": sorted(self.unavailable),
                "active_capabilities": sorted(self.active_capabilities)}
        result["selection_mode"] = self.selection_mode
        return result


from src.constants import HELPER_ONLY_TOOLS, MODEL_SELECTION_BASE_TOOLS  # noqa: E402


def _inventory_and_executable(schemas: Iterable[dict], policy: ToolPolicy) -> tuple[dict, set]:
    """Schemas by name and the names this policy lets the turn execute."""
    inventory = {s["function"]["name"]: s for s in schemas
                 if isinstance(s.get("function"), dict) and s["function"].get("name")
                 and s["function"]["name"] not in HELPER_ONLY_TOOLS}
    denied = {canonical_tool(n) for n in policy.all_disabled_names()}
    executable = {n for n in inventory
                  if not policy.blocks(n) and canonical_tool(n) not in denied
                  and not (policy.disable_mcp and n.startswith("mcp__"))}
    return inventory, executable


def _selection_contract(mode: str, inventory: dict, offered: set, executable: set) -> TurnContract:
    offered = {n for n in offered if n in inventory and n in executable}
    offered = {n for n in offered if n.startswith("mcp__") or "mcp__email__" + n not in offered}
    return TurnContract(
        frozenset(), frozenset(), frozenset(offered), frozenset(executable), frozenset(),
        tuple(json.dumps(inventory[n], sort_keys=True) for n in sorted(offered)),
        selection_mode=mode,
        inventory_json=MappingProxyType(
            {n: json.dumps(inventory[n], sort_keys=True) for n in executable if n in inventory}),
    )


def model_selection_contract(*, schemas: Iterable[dict], policy: ToolPolicy,
                             prefetch: Iterable[str] = (),
                             always: Iterable[str] = ()) -> TurnContract:
    """Model-mode contract: base + prefetch + always, executable only."""
    from src.constants import MODEL_SELECTION_CORE_EXEC_TOOLS, MODEL_SELECTION_PREFETCH_MAX
    inventory, executable = _inventory_and_executable(schemas, policy)
    if "request_tools" in executable and not (
            executable - MODEL_SELECTION_BASE_TOOLS - MODEL_SELECTION_CORE_EXEC_TOOLS):
        executable.discard("request_tools")
    if "request_tools" not in executable:
        executable.discard("use_tool")
    picked: list[str] = []
    for name in prefetch:
        name = str(name or "")
        if name in executable and name not in picked:
            picked.append(name)
        if len(picked) >= MODEL_SELECTION_PREFETCH_MAX:
            break
    offered = set(picked) | {str(n) for n in always} | (MODEL_SELECTION_BASE_TOOLS & executable)
    offered |= MODEL_SELECTION_CORE_EXEC_TOOLS & executable
    return _selection_contract("model", inventory, offered, executable)


def replay_selection_contract(*, schemas: Iterable[dict], policy: ToolPolicy,
                              sealed: Iterable[str], chat_grants: Iterable = (),
                              chat_scope: Mapping[str, str] | None = None,
                              fixed_array: bool = False) -> TurnContract:
    """Contract for exact approval replay; tools[] keeps base prefix bytes."""
    unordered = isinstance(sealed, (set, frozenset))
    sealed = sorted(sealed, key=str) if unordered else sealed
    sealed_order = list(dict.fromkeys(str(n) for n in sealed or () if n))
    sealed_set = set(sealed_order)
    base: list[str] = []
    for name in () if unordered else sealed_order:
        if base and name <= base[-1]:
            break
        base.append(name)
    contract = model_selection_contract(schemas=schemas, policy=policy, always=base)
    if fixed_array:
        contract.fix_array()
    contract.seed_chat_grants(
        [e for e in chat_grants or ()
         if str((e.get("name") if isinstance(e, dict) else e) or "") in sealed_set],
        scope=chat_scope)
    contract.grant([n for n in sealed_order if n not in contract.offered])
    return contract


_ACTIVE_CONTRACT: ContextVar[TurnContract | None] = ContextVar("turn_contract", default=None)


_TURN_COUNTERS: ContextVar[dict | None] = ContextVar("turn_counters", default=None)


def active_turn_contract() -> TurnContract | None:
    return _ACTIVE_CONTRACT.get()


def turn_counters(name: str) -> dict | None:
    """Mutable ``{"n": int}`` of the bound turn (shared by its tool calls); None outside a turn."""
    store = _TURN_COUNTERS.get()
    return None if store is None else store.setdefault(name, {"n": 0})


@contextmanager
def bind_turn_contract(contract: TurnContract | None):
    from src.agent.refused_calls import bind_refused_calls
    from src.tools.detail import bind_run as bind_tool_detail
    token = _ACTIVE_CONTRACT.set(contract)
    counters = _TURN_COUNTERS.set({})
    try:
        # One refused-call registry, tool-description state and send_user count per turn.
        with bind_refused_calls(), bind_tool_detail():
            yield
    finally:
        _TURN_COUNTERS.reset(counters)
        _ACTIVE_CONTRACT.reset(token)


def with_turn_contract(func):
    """Bind generator's turn_contract argument until closed. Iteration and close share one task."""
    call_signature = signature(func)

    @wraps(func)
    async def wrapped(*args, **kwargs):
        arguments = call_signature.bind(*args, **kwargs)
        arguments.apply_defaults()
        with bind_turn_contract(arguments.arguments.get("turn_contract")):
            async with aclosing(func(*args, **kwargs)) as stream:
                async for chunk in stream:
                    yield chunk

    return wrapped
