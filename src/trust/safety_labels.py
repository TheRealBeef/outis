"""Safety labels for Settings tool list.

Display only; approval gate uses capability table.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

SAFETY_LABELS: tuple[tuple[str, str, str], ...] = (
    ("read_only", "Read-only", "Only reads or asks you; changes nothing"),
    ("writes_app", "Writes in app", "Changes workspace files or app data (notes, documents, tasks, chats)"),
    ("sends_outside", "Sends outside", "Sends data out of the app: email, other services or models, the network"),
    ("reads_outside", "Reads outside data", "Brings in web pages, email or other outside text; treated as untrusted"),
    ("runs_code", "Runs code", "Runs shell commands or Python"),
    ("deletes", "Deletes", "Can delete or remove data"),
    ("admin_change", "Admin change", "Changes app settings, servers, models or tokens"),
    ("costs_money", "May cost money", "Calls a model or image API that can be a paid provider"),
)
LABEL_IDS = tuple(label[0] for label in SAFETY_LABELS)
DANGER_LEVELS = ("low", "medium", "high")

METERED_TOOLS = frozenset({"generate_image", "edit_image", "ask_lookout", "chat_with_model"})

_WRITE = {"write_workspace", "write_private", "ui_side_effect"}
_SENDS = {"external_side_effect", "network_egress"}

_REASONS = (
    ("deletes", "high", "Can delete data"),
    ("runs_code", "high", "Runs commands on this machine"),
    ("external_side_effect", "high", "Acts outside the app (sends, replies, changes remote state)"),
    ("admin_change", "high", "Changes app settings, servers or models"),
    ("sends_outside", "medium", "Sends data to another service"),
    ("writes_app", "medium", "Changes app data or workspace files"),
    ("costs_money", "medium", "Calls an API that may be paid"),
    ("reads_outside", "low", "Only reads; outside text is treated as untrusted"),
    ("read_only", "low", "Only reads; changes nothing"),
)


def labels_payload() -> list[dict]:
    """Label vocabulary for browser, display order."""
    return [{"id": i, "label": label, "description": desc} for i, label, desc in SAFETY_LABELS]


def _labels(effects: set[str], integrity: str, *, tool_reads_outside: bool,
            synced_externally: bool, metered: bool) -> set[str]:
    labels: set[str] = set()
    if effects & _WRITE:
        labels.add("writes_app")
    if effects & _SENDS or (synced_externally and effects & _WRITE):
        labels.add("sends_outside")
    if "execute_code" in effects:
        labels.add("runs_code")
    if "destructive" in effects:
        labels.add("deletes")
    if "admin_change" in effects:
        labels.add("admin_change")
    if ("brokered_network_read" in effects or tool_reads_outside
            or (integrity == "external_untrusted" and "network_egress" in effects)):
        labels.add("reads_outside")
    if metered:
        labels.add("costs_money")
    if not labels & {"writes_app", "sends_outside", "runs_code", "deletes", "admin_change"}:
        labels.add("read_only")
    return labels


def _danger(labels: set[str], effects: set[str]) -> tuple[str, str, str]:
    """(level, reason, key) from strongest row."""
    for key, level, reason in _REASONS:
        if key in labels or key in effects:
            return level, reason, key
    return "low", "Only reads; changes nothing", "read_only"


def _ordered(labels: Iterable[str]) -> list[str]:
    present = set(labels)
    return [i for i in LABEL_IDS if i in present]


def _tool_reads_outside(caps) -> bool:
    """Tool reads outside content."""
    effects = {e.value for e in caps.effects}
    return caps.result_integrity.value == "external_untrusted" and "read_private" in effects


def tool_safety(tool: str) -> dict:
    """Labels, danger, reason for built-in tool. Unknown tools fail high."""
    from src.trust.capabilities import capabilities_for_action, capabilities_for_tool
    from src.tools.categories import _action_values, _synced_externally

    caps = capabilities_for_tool(tool)
    if not caps.known:
        labels = set(LABEL_IDS) - {"read_only", "costs_money"}
        return {"labels": _ordered(labels), "danger": "high",
                "reason": "Unknown tool; treated as able to do anything", "verified": False, "actions": []}

    synced = _synced_externally(tool)
    metered = tool in METERED_TOOLS
    reads_outside = _tool_reads_outside(caps)
    base_effects = {e.value for e in caps.effects}
    integrity = caps.result_integrity.value

    actions = []
    for action in _action_values(tool):
        a_caps = capabilities_for_action(tool, {"action": action})
        a_effects = {e.value for e in a_caps.effects}
        a_labels = _labels(a_effects, a_caps.result_integrity.value, tool_reads_outside=reads_outside,
                           synced_externally=synced, metered=metered)
        level, _reason, _key = _danger(a_labels, a_effects)
        actions.append({"action": action, "labels": _ordered(a_labels), "danger": level,
                        "_effects": a_effects})

    if actions:
        effects = set().union(*(a["_effects"] for a in actions))
        labels = set().union(*(set(a["labels"]) for a in actions))
        if labels - {"read_only", "reads_outside", "costs_money"}:
            labels.discard("read_only")
    else:
        effects = base_effects
        labels = _labels(effects, integrity, tool_reads_outside=reads_outside,
                         synced_externally=synced, metered=metered)

    level, reason, key = _danger(labels, effects)
    if actions and key != "read_only":
        has = [a["action"] for a in actions if key in a["labels"] or key in a["_effects"]]
        if has and len(has) < len(actions):
            shown = ", ".join(has[:4]) + (", ..." if len(has) > 4 else "")
            reason = f"{reason} (action{'s' if len(has) > 1 else ''}: {shown})"
    for a in actions:
        a.pop("_effects", None)
    return {"labels": _ordered(labels), "danger": level, "reason": reason, "verified": True,
            "actions": actions}


def bulk_protected(tool: str) -> bool:
    """Tools by-label bulk change never turns off."""
    from src.trust.capabilities import ToolEffect, capabilities_for_tool
    caps = capabilities_for_tool(tool)
    return caps.known and set(caps.effects) == {ToolEffect.USER_INTERACTION}


def always_on(tool: str) -> bool:
    """Tools no switch turns off (``ALWAYS_ON_TOOLS``)."""
    from src.constants import ALWAYS_ON_TOOLS
    return str(tool) in ALWAYS_ON_TOOLS


def without_locked(tools: Iterable[Any]) -> list[str]:
    """Drop always-on ids from a disabled-tools list."""
    return [str(t) for t in tools or () if not always_on(str(t))]


def bulk_disabled(rows: Iterable[Mapping[str, Any]], disabled: Iterable[str], label: str,
                  enable: bool) -> tuple[list[str], list[str], list[str]]:
    """Bulk turn off/on by label.

    Returns (new disabled, changed ids, skipped protected ids).
    """
    if label not in LABEL_IDS:
        raise ValueError(f"unknown safety label: {label}")
    current = list(dict.fromkeys(str(t) for t in disabled or ()))
    matching = [str(r["id"]) for r in rows if label in ((r.get("safety") or {}).get("labels") or ())]
    changed: list[str] = []
    skipped: list[str] = []
    if enable:
        for tool in matching:
            if tool in current:
                current.remove(tool)
                changed.append(tool)
    else:
        for tool in matching:
            if bulk_protected(tool):
                skipped.append(tool)
            elif tool not in current:
                current.append(tool)
                changed.append(tool)
    return current, changed, skipped


_DELETE_TOKENS = frozenset({"delete", "remove", "destroy", "drop", "purge", "erase", "trash", "wipe"})
_EXEC_TOKENS = frozenset({"exec", "execute", "run", "shell", "eval", "command"})


def _hint(ann: Any, key: str):
    if ann is None:
        return None
    if isinstance(ann, Mapping):
        return ann.get(key)
    return getattr(ann, key, None)


def mcp_tool_safety(tool: Mapping[str, Any]) -> dict:
    """MCP tool labels from annotations, else name. Always unverified."""
    ann = tool.get("annotations")
    read_hint = _hint(ann, "readOnlyHint")
    destructive = _hint(ann, "destructiveHint")
    open_world = _hint(ann, "openWorldHint")
    tokens = {t for t in re.split(r"[^a-z0-9]+", str(tool.get("name") or "").lower()) if t}
    has_hints = any(v is not None for v in (read_hint, destructive, open_world))

    if read_hint is True:
        reads_only = True
    elif read_hint is False or destructive is True:
        reads_only = False
    else:
        from src.mcp_host.manager import _effect_name_reads_only
        reads_only = _effect_name_reads_only(dict(tool))

    labels = {"reads_outside"}
    if reads_only:
        labels.add("read_only")
    else:
        labels.add("writes_app" if open_world is False else "sends_outside")
        if destructive is True or (destructive is None and tokens & _DELETE_TOKENS):
            labels.add("deletes")
        if tokens & _EXEC_TOKENS:
            labels.add("runs_code")
    if "deletes" in labels or "runs_code" in labels:
        level, reason = "high", "Can delete data" if "deletes" in labels else "May run commands"
    elif reads_only:
        level, reason = "low", "Only reads; outside text is treated as untrusted"
    else:
        level, reason = "medium", "Changes data on the server's side"
    source = "annotations" if has_hints else "name"
    ordered = _ordered(labels)
    names = {i: label for i, label, _d in SAFETY_LABELS}
    return {"labels": ordered, "label_names": [names[i] for i in ordered], "danger": level,
            "reason": f"{reason} (from the server's {'hints' if has_hints else 'tool name'}; unverified)",
            "verified": False, "source": source, "actions": []}
