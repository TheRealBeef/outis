"""Remembered approvals for automations.

Same-shape calls reuse stored decision; hard-block patterns still win.
``call_shape()`` is the one shape source.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from src.constants import SHELL_TOOLS  # noqa: E402

EMAIL_RECIPIENT_TOOLS = frozenset({"send_email", "draft_email", "forward_email"})
EMAIL_REPLY_TOOLS = frozenset({"reply_to_email", "draft_email_reply"})

EXACT_TOOLS = frozenset({"save_automation", "automation_settings", "control_automation", "overnight_queue", "manage_webhooks", "manage_memory", "manage_settings",
                         "manage_skills", "manage_mcp", "manage_models", "manage_tokens",
                         "send_to_session",
                         "change_entity", "entity_facts", "link_entities", "manage_timeline"})

EXACT_ACTIONS = frozenset({("manage_documents", "comment_reply")})

# Never dropped as volatile
PROTECTED_KEYS = frozenset({"url", "path", "command", "args", "env", "to", "recipients", "host"})

VOLATILE_KEYS = frozenset({
    "body", "text", "content", "message", "messages", "msg", "html", "markdown", "md",
    "date", "time", "datetime", "timestamp", "ts", "due", "due_date", "due_at", "start", "end",
    "start_time", "end_time", "starts_at", "ends_at", "when", "until", "since",
    "notes", "note", "description", "details", "summary", "title", "subject", "caption",
    "comment", "reason", "query", "q", "search", "prompt", "question", "input",
})
LONG_VALUE = 200
MAX_RULES = 100


def _base_tool(tool: str) -> str:
    """``mcp__server__send_email`` -> ``send_email``."""
    tool = str(tool or "")
    if tool.startswith("mcp__"):
        parts = tool.split("__", 2)
        if len(parts) == 3:
            return parts[2]
    return tool


def _args(content: Any) -> Any:
    if isinstance(content, dict):
        return content
    text = str(content or "").strip()
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except ValueError:
            return None
        return data if isinstance(data, dict) else None
    return None


def _norm_command(text: str) -> str:
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


_ADDR = re.compile(r"[A-Za-z0-9._%+'\-]+@[A-Za-z0-9.\-]+")


def _recipients(*values) -> list[str]:
    out = set()
    for value in values:
        if isinstance(value, (list, tuple)):
            value = ",".join(str(v) for v in value)
        for addr in _ADDR.findall(str(value or "")):
            out.add(addr.strip(".").lower())
    return sorted(out)


def _canon(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


HASH_PREFIX = "sha256:"


def _digest(text: str) -> str:
    """Long value as kept in a shape: ``sha256:<16 hex>``."""
    return HASH_PREFIX + hashlib.sha256(str(text).encode("utf-8")).hexdigest()[:16]


def _stable_args(args: dict) -> tuple[dict, list[str]]:
    """(kept, dropped key names): arguments minus volatile ones.

    Long values kept as hash, so rule can't match any long value.
    """
    kept, dropped = {}, []
    for key, value in sorted(args.items()):
        k = str(key)
        if k.lower() in VOLATILE_KEYS and k.lower() not in PROTECTED_KEYS:
            dropped.append(k)
            continue
        if isinstance(value, str) and (len(value) > LONG_VALUE or value.startswith(HASH_PREFIX)):
            kept[k] = _digest(value)
            continue
        if isinstance(value, (dict, list)) and len(_canon(value)) > LONG_VALUE:
            kept[k] = _digest(_canon(value))
            continue
        kept[k] = value
    return kept, dropped


def _exact_app_api(base: str, args) -> bool:
    """Non-GET app_api calls match exactly."""
    if base != "app_api" or not isinstance(args, dict):
        return False
    if str(args.get("action") or "call").strip().lower() != "call":
        return False
    return str(args.get("method") or "GET").strip().upper() != "GET"


def call_shape(tool: Any, content: Any) -> dict:
    """Remembered-approval key: {"tool", "kind", "match", "ignored"}."""
    tool = str(tool or "")
    base = _base_tool(tool)
    args = _args(content)
    if tool in SHELL_TOOLS:
        cmd = content
        if isinstance(args, dict):
            cmd = args.get("command") or args.get("code") or args.get("cmd") or content
        return {"tool": tool, "kind": "shell", "match": {"command": _norm_command(cmd)}, "ignored": []}
    if tool == "api_call":
        a = args or {}
        path = str(a.get("path") or "")
        parts = urlsplit(path)
        query_keys = sorted({k for k, _ in parse_qsl(parts.query, keep_blank_values=True)})
        match = {
            "integration": str(a.get("integration") or "").strip().lower(),
            "method": str(a.get("method") or "GET").strip().upper(),
            "path": parts.path or "/",
        }
        if query_keys:
            match["query_keys"] = query_keys
        ignored = ["body"] + (["query values"] if query_keys else [])
        return {"tool": tool, "kind": "api", "match": match, "ignored": ignored}
    if base in EMAIL_RECIPIENT_TOOLS and isinstance(args, dict):
        match = {"recipients": _recipients(args.get("to"), args.get("cc"), args.get("bcc"),
                                           args.get("recipients"))}
        if args.get("account"):
            match["account"] = str(args.get("account")).strip().lower()
        return {"tool": tool, "kind": "email", "match": match, "ignored": ["subject", "body"]}
    if base in EMAIL_REPLY_TOOLS and isinstance(args, dict):
        match = {"reply_all": bool(args.get("reply_all"))}
        if base == "reply_to_email":
            match["uid"] = str(args.get("uid") or "")
            match["folder"] = str(args.get("folder") or "INBOX")
        if args.get("account"):
            match["account"] = str(args.get("account")).strip().lower()
        return {"tool": tool, "kind": "email", "match": match, "ignored": ["body"]}
    _exact_action = isinstance(args, dict) and (
        base, str(args.get("action") or "").strip().lower()) in EXACT_ACTIONS
    if base in EXACT_TOOLS or _exact_action or _exact_app_api(base, args):
        if isinstance(args, dict):
            return {"tool": tool, "kind": "exact", "match": {"args": _canon(args)}, "ignored": []}
        return {"tool": tool, "kind": "exact", "match": {"text": _norm_command(content)}, "ignored": []}
    if isinstance(args, dict):
        kept, dropped = _stable_args(args)
        return {"tool": tool, "kind": "args", "match": {"args": _canon(kept)}, "ignored": dropped}
    text = _norm_command(content)
    first = text.split("\n", 1)[0].strip()
    ignored = ["text after the first line"] if "\n" in text else []
    if len(first) > LONG_VALUE or first.startswith(HASH_PREFIX):
        first = _digest(first)
    return {"tool": tool, "kind": "text", "match": {"first_line": first}, "ignored": ignored}


def shape_key(shape: dict) -> str:
    """Short stable shape id (links log records)."""
    raw = _canon({"tool": shape.get("tool"), "match": shape.get("match")})
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _short(text: str, n: int = 120) -> str:
    from core.text_clip import clip
    return clip(text, n, flat=True)


def _value_text(value) -> str:
    if isinstance(value, str) and value.startswith(HASH_PREFIX):
        return f"<long value {value[len(HASH_PREFIX):len(HASH_PREFIX) + 8]}>"
    return _short(json.dumps(value, ensure_ascii=False), 40)


def describe(shape: dict) -> str:
    """Shape in human words, e.g. "api_call to homeassistant: POST /"."""
    tool = str(shape.get("tool") or "")
    m = shape.get("match") or {}
    kind = shape.get("kind")
    ignored = [i for i in (shape.get("ignored") or []) if i]
    tail = f" (any {', '.join(ignored)})" if ignored else ""
    if kind == "shell":
        return f"{tool}: {_short(m.get('command'))}"
    if kind == "api":
        q = f"?{'&'.join(k + '=…' for k in m.get('query_keys') or [])}" if m.get("query_keys") else ""
        return f"api_call to {m.get('integration') or '?'}: {m.get('method')} {m.get('path')}{q}" + \
            (" (any body)" if "body" in ignored else "")
    if kind == "email":
        bits = []
        if "recipients" in m:
            bits.append("to " + (", ".join(m["recipients"]) or "nobody"))
        if m.get("uid"):
            bits.append(f"replying to message {m['uid']}")
        if m.get("reply_all"):
            bits.append("reply all")
        if m.get("account"):
            bits.append(f"from {m['account']}")
        return f"{tool} {' '.join(bits)}".strip() + tail
    if kind == "exact":
        return f"{tool} with exactly these arguments: {_short(m.get('args') or m.get('text'))}"
    if kind == "args":
        try:
            kept = json.loads(m.get("args") or "{}")
        except ValueError:
            kept = {}
        if not kept:
            return f"{tool} with any arguments" if not ignored else f"{tool}{tail}"
        pairs = ", ".join(f"{k}={_value_text(v)}" for k, v in kept.items())
        return f"{tool} ({pairs}){tail}"
    first = m.get("first_line") or ""
    if first.startswith(HASH_PREFIX):
        first = _value_text(first)
    return f"{tool}: {_short(first)}{tail}" if first else f"{tool}{tail}"


def make_rule(decision: str, tool: Any, content: Any, *, from_run_id: str | None = None,
              note: str = "", decision_id: str | None = None) -> dict:
    if decision not in ("allow", "deny"):
        raise ValueError("decision must be allow or deny")
    shape = call_shape(tool, content)
    return {
        "id": secrets.token_hex(6),
        "decision": decision,
        "tool": shape["tool"],
        "kind": shape["kind"],
        "match": shape["match"],
        "ignored": shape.get("ignored") or [],
        "created_at": time.time(),
        "from_run_id": from_run_id or None,
        "from_decision_id": decision_id or None,
        "note": " ".join(str(note or "").split())[:300],
    }


def rules_from_json(raw: Any) -> list[dict]:
    if isinstance(raw, list):
        data = raw
    else:
        try:
            data = json.loads(raw) if raw else []
        except (TypeError, ValueError):
            data = []
    return [r for r in data if isinstance(r, dict) and r.get("decision") in ("allow", "deny")
            and isinstance(r.get("match"), dict) and r.get("tool")] if isinstance(data, list) else []


def add_rule(rules: list[dict], rule: dict) -> list[dict]:
    """Rules with ``rule`` added; same shape replaced, capped at MAX_RULES."""
    key = shape_key(rule)
    kept = [r for r in rules if shape_key(r) != key]
    kept.append(rule)
    return kept[-MAX_RULES:]


def match_rule(rules, tool: Any, content: Any) -> dict | None:
    """Rule whose shape equals this call's; deny before allow."""
    if not rules:
        return None
    shape = call_shape(tool, content)
    key = shape_key(shape)
    hits = [r for r in rules if r.get("tool") == shape["tool"] and shape_key(r) == key]
    for r in hits:
        if r.get("decision") == "deny":
            return r
    return hits[0] if hits else None


def public(rule: dict) -> dict:
    """Automations UI view."""
    return {
        "id": rule.get("id"),
        "decision": rule.get("decision"),
        "tool": rule.get("tool"),
        "description": describe(rule),
        "created_at": rule.get("created_at"),
        "from_run_id": rule.get("from_run_id"),
        "note": rule.get("note") or "",
    }
