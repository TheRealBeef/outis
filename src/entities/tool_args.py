"""Which action an entity tool call means (find_entities, change_entity, entity_facts, link_entities). One
reader for the handler (src/tools/impl/entities.py) and the trust layer (src/trust/capabilities.py), so an
action inferred from the fields is the one checked.

Inferred only from structured fields, and never a removal: delete / archive / merge / remove_* / unlink /
unrelate need ``action``."""
from __future__ import annotations

from typing import Any, Mapping, Optional

from src.constants import ENTITY_ACTION_ALIASES, ENTITY_TOOL_ACTIONS

_CARD_FIELDS = ("name", "kind", "summary", "aliases", "context_words", "email", "emails", "phone", "phones",
                "address", "org", "title", "notes", "birthday", "fields", "status")
_REF_FIELDS = ("id", "uid", "path", "page")


def _given(args: Mapping[str, Any], *keys: str) -> bool:
    return any(args.get(k) not in (None, "", [], {}) for k in keys)


def tool_of(action: str) -> Optional[str]:
    """Entity tool that runs ``action`` (canonical or alias), else None."""
    action = ENTITY_ACTION_ALIASES.get(action, action)
    return next((t for t, acts in ENTITY_TOOL_ACTIONS.items() if action in acts), None)


def given_action(args: Mapping[str, Any]) -> str:
    """The ``action`` field, canonical ("" when absent)."""
    raw = args.get("action") if isinstance(args, Mapping) else None
    action = str(raw or "").strip().replace("-", "_").casefold()
    return ENTITY_ACTION_ALIASES.get(action, action)


def inferred_action(tool: str, args: Mapping[str, Any]) -> str:
    """Action the fields of a call without ``action`` mean, "" when not clear."""
    if tool == "find_entities":
        if _given(args, "query", "email"):
            return "search"
        return "get" if _given(args, *_REF_FIELDS, "name") else "list"
    if tool == "change_entity":
        if _given(args, "paths") and not _given(args, *_REF_FIELDS):
            return "extract"
        if _given(args, *_REF_FIELDS):
            return "update" if _given(args, *_CARD_FIELDS) else ""
        return "add" if _given(args, "name", "email", "emails") else ""
    if tool == "entity_facts":
        if _given(args, "meter"):
            return "meter"
        if _given(args, "fact", "fact_id", "facts", "text"):
            if _given(args, "new"):
                return "edit_fact"
            if _given(args, "to", "to_name"):
                return "move_fact"
            return "" if _given(args, "reason") else "add_fact"
        return "add_alias" if _given(args, "alias") else ""
    if tool == "link_entities":
        if _given(args, "target_type", "target_id"):
            return "link"
        return "relate" if _given(args, "to_id", "to_name", "relation") else ""
    return ""


def entity_action(tool: str, args: Mapping[str, Any]) -> str:
    """Canonical action of the call: the given one, else inferred ("" = not clear)."""
    if not isinstance(args, Mapping):
        return ""
    return given_action(args) or inferred_action(tool, args)
