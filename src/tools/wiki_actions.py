"""Which wiki tool owns an action, and the action a wiki tool call means (sent or told from its fields). Shared
by the tools (src/tools/impl/wiki.py), the approval gate (src/trust/capabilities.py), call wording and
resource pinning, so all read a call the same way. Field names only; free text never parsed."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from src.constants import WIKI_ACTION_ALIASES, WIKI_PARTIAL_EDITS, WIKI_TOOL_ACTIONS, WIKI_UNDO_ACTION

_CANVAS_READ_WORDS = frozenset({"canvas", "read", "list", "view", "show", "get", "open"})
_CANVAS_EDIT_WORDS = frozenset({"canvas_edit", "edit", "write", "update", "save"})
_BULK_RUN = re.compile(r"bulk-[0-9a-f]{12}")

EXAMPLES = {
    "search": '{"query": "heat pump"}',
    "read": '{"action": "read", "target": "Heat pumps"}',
    "list": '{"action": "list", "folder": "Home"}',
    "map": '{"action": "map"}',
    "overview": '{"action": "overview"}',
    "graph": '{"action": "graph", "target": "Heat pumps"}',
    "daily": '{"action": "daily", "date": "2026-12-01"}',
    "manual": '{"action": "manual", "query": "plan check"}',
    "history": '{"action": "history", "target": "Heat pumps", "version": 3}',
    "format": '{"action": "format", "target": "Weekly report"}',
    "write": '{"action": "write", "title": "Home/Heat pumps", "content": "..."}',
    "edit": '{"action": "edit", "target": "Heat pumps", "find": "old text", "replace": "new text"}',
    "replace_section": '{"action": "replace_section", "target": "Heat pumps", "heading": "Costs", "content": "..."}',
    "append": '{"action": "append", "target": "Heat pumps", "content": "- ..."}',
    "set_props": '{"action": "set_props", "target": "Heat pumps", "props": {"tags": ["home"]}}',
    "link": '{"action": "link", "target": "Heat pumps", "to": "Boiler"}',
    "consolidate": '{"action": "consolidate", "paths": ["A", "B"], "into": "Home/AB", "content": "..."}',
    "rewrite": '{"action": "rewrite", "target": "Heat pumps", "content": "..."}',
    "propose_rewrite": '{"action": "propose_rewrite", "target": "Heat pumps", "content": "...", "reason": "..."}',
    "compact": '{"action": "compact", "target": "Heat pumps", "heading": "Log", "content": "..."}',
    "merge": '{"action": "merge", "target": "Heat pump", "into": "Heat pumps"}',
    "move": '{"action": "move", "target": "Heat pumps", "new_title": "Home/Heat pumps"}',
    "delete": '{"action": "delete", "target": "Old draft"}',
    "restore": '{"action": "restore", "id": "a1b2c3d4"}',
    "bulk_tag": '{"action": "bulk_tag", "folder": "Home", "add_tags": ["house"], "dry_run": true}',
    "bulk_move": '{"action": "bulk_move", "tag": "garden", "to_folder": "Garden", "dry_run": true}',
    "retarget": '{"action": "retarget", "from": "Heatpump", "to": "Heat pumps"}',
    "lint": '{"action": "lint", "folder": "Home"}',
    "tidy": '{"action": "tidy", "folder": "Inbox"}',
    "rehome": '{"action": "rehome", "folder": "Home", "dry_run": true}',
    "attach": '{"action": "attach", "path": "out/plot.png", "to": "Heat pumps"}',
    "file_chat": '{"action": "file_chat"}',
    "file_email": '{"action": "file_email", "uid": "1234", "mailbox": "INBOX"}',
    "file_research": '{"action": "file_research", "project_id": "r1a2b3"}',
    "okf_import": '{"action": "okf_import", "path": "outis://attachment/ID"}',
    "okf_export": '{"action": "okf_export", "folder": "Home"}',
    "canvas": '{"path": "Plans/Map.canvas"}',
    "canvas_edit": '{"path": "Plans/Map.canvas", "ops": [{"op": "add_node", "type": "text", "text": "Idea"}]}',
}


def normalize(value: Any) -> str:
    """Action word -> canonical (aliases shared by every wiki tool)."""
    action = str(value or "").replace("-", "_").strip().lower()
    return WIKI_ACTION_ALIASES.get(action, action)


def owner_tool(action: str) -> str:
    """Wiki tool whose action this is ('' when none)."""
    for tool, actions in WIKI_TOOL_ACTIONS.items():
        if action in actions:
            return tool
    return ""


def payload(content: Any) -> dict:
    """Args dict from tool content (dict or JSON text); {} otherwise."""
    if isinstance(content, Mapping):
        data: Any = dict(content)
    elif isinstance(content, str):
        try:
            data = json.loads(content) if content.strip() else {}
        except (TypeError, ValueError):
            return {}
    else:
        return {}
    if isinstance(data, dict) and len(data) == 1 and isinstance(data.get("body"), dict):
        data = data["body"]
    return data if isinstance(data, dict) else {}


def _given(args: Mapping[str, Any], *keys: str) -> bool:
    return any(args.get(k) not in (None, "", [], {}) for k in keys)


def _undo_only(args: Mapping[str, Any]) -> bool:
    return bool(_BULK_RUN.fullmatch(str(args.get("undo") or "").strip()))


def _inferred(tool: str, args: Mapping[str, Any]) -> str:
    """Action word told from the fields given ('' = can't tell)."""
    if tool == "find_wiki":
        if _given(args, "query"):
            return "search"
        if _given(args, "version", "to_version"):
            return "history"
        if _given(args, "date"):
            return "daily"
        return "read" if _given(args, "path", "target", "id", "paths") else "map"
    if tool == "wiki_canvas":
        return "canvas_edit" if _given(args, "ops") else "canvas"
    if tool != "find_wiki" and _undo_only(args):
        return WIKI_UNDO_ACTION
    if tool == "write_wiki":
        if _given(args, "find", "edits"):
            return "edit"
        if args.get("content") is not None and _given(args, "heading"):
            return "replace_section"
        if args.get("content") is not None and args.get("daily"):
            return "append"
        if args.get("content") is not None:
            return "write"
        if _given(args, "props", "remove"):
            return "set_props"
        return "link" if _given(args, "to") else ""
    if tool == "organise_wiki":
        if _given(args, "add_tags", "remove_tags"):
            return "bulk_tag"
        if _given(args, "from", "pairs"):
            return "retarget"
        if _given(args, "new_title"):
            return "move"
        if args.get("to_folder") is not None:
            return "bulk_move" if _given(args, "paths", "query", "tag") else "move"
        return ""
    if tool == "file_to_wiki":
        for key, action in (("chats", "file_chat"), ("uid", "file_email"), ("project_id", "file_research")):
            if _given(args, key):
                return action
    return ""


def sent_action(tool: str, args: Mapping[str, Any]) -> str:
    """The action word as sent (or told from the fields), before aliases: edit / replace_section stay."""
    raw = str(args.get("action") or "").replace("-", "_").strip().lower()
    if tool == "wiki_canvas":
        if raw in _CANVAS_READ_WORDS:
            return "canvas"
        if raw in _CANVAS_EDIT_WORDS:
            return "canvas_edit"
    return raw or _inferred(tool, args)


def resolve(tool: str, args: Any) -> str:
    """Canonical action of one wiki tool call ('' = can't tell)."""
    args = payload(args)
    return normalize(sent_action(tool, args))


def partial_edit(tool: str, args: Mapping[str, Any]) -> bool:
    """write_wiki call changing part of a page (edit / update / replace_section)."""
    return tool == "write_wiki" and sent_action(tool, args) in WIKI_PARTIAL_EDITS
