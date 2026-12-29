"""Compact tool descriptions by default.

Full text on grant, ``details`` request, first arg error or setting. Deterministic bytes (prompt cache).
"""
from __future__ import annotations

import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Iterable, Optional

from src.constants import (
    TOOL_COMPACT_DESC_CHARS, TOOL_COMPACT_OPTIONAL_PARAM_CHARS, TOOL_COMPACT_PARAM_CHARS,
    TOOL_COMPACT_TRIVIAL_CHARS, TOOL_USAGE_MAX_CHARS,
)

SETTING_KEY = "full_tool_descriptions"

_DROP_KEYS = frozenset({"title", "examples", "example", "$comment"})
_LITERAL_KEYS = frozenset({"default", "enum", "const", "required"})
_SCHEMA_MAPS = frozenset({"properties", "patternProperties", "$defs", "definitions"})
_ABBREVIATIONS = ("e.g.", "i.e.", "etc.", "vs.", "incl.", "approx.", "cf.", "no.", "eg.", "ie.")
_SENTENCE_END = re.compile(r"[.!?](?=\s+\S)")
_ARGS_JSON = re.compile(r"Args \(JSON\):\s*")
_SYNTAX_SENTENCE = re.compile(r"Line 1\b|^Content =|^Commands:|`\{")
_SYNTAX_SENTENCE_CHARS = 240
ALWAYS_FULL = frozenset({"request_tools", "use_tool"})
_LIST_FACTOR = 2
_PARAM_LIST_CHARS = 600
_LIST_SEPARATORS = (", ", "; ", " / ")


def is_value_list(text: str) -> bool:
    """Sentence enumerating values ("a | b", "x, y, z, w")."""
    return " | " in text or sum(text.count(sep) for sep in _LIST_SEPARATORS) >= 3


# ── text ──────────────────────────────────────────────────────────────────

def sentences(text: str) -> list[str]:
    """Sentence split, abbreviation-aware."""
    line = " ".join(str(text or "").split())
    out, start = [], 0
    for match in _SENTENCE_END.finditer(line):
        head = line[start:match.end()]
        if head.lower().endswith(_ABBREVIATIONS):
            continue
        out.append(head.strip())
        start = match.end()
    if line[start:].strip():
        out.append(line[start:].strip())
    return out


def first_sentence(text: str) -> str:
    """First sentence of first non-empty line."""
    line = next((ln.strip() for ln in str(text or "").splitlines() if ln.strip()), "")
    for match in _SENTENCE_END.finditer(line):
        end = match.end()
        head = line[:end]
        if head.lower().endswith(_ABBREVIATIONS):
            continue
        return head
    return line


def short_line(text: str, limit: int, *, soft: int = 0, list_cap: int = 0) -> str:
    """First sentence, cut at word to ``limit``.
    Whole up to ``soft``, or ``list_cap`` for value lists.
    """
    out = first_sentence(text)
    if len(out) <= max(limit, soft) or (list_cap and len(out) <= list_cap and is_value_list(out)):
        return out
    cut = out[: max(1, limit - 3)]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    if cut.count("(") > cut.count(")"):
        cut = cut[: cut.rfind("(")]
    return cut.rstrip(" ,;:-(") + "..."


# ── schemas ───────────────────────────────────────────────────────────────

_WORD = re.compile(r"[a-z0-9]+")
_FILLER_WORDS = frozenset({"the", "a", "an", "of", "to", "for", "optional", "id"})


def _trivial(text: str, name: str) -> bool:
    """Optional param line adding nothing beyond its name."""
    if len(text) < TOOL_COMPACT_TRIVIAL_CHARS:
        return True
    words = set(_WORD.findall(text.lower())) - _FILLER_WORDS
    return bool(name) and words <= set(_WORD.findall(name.lower().replace("_", " "))) - _FILLER_WORDS


def _compact_node(node, limit: int, *, optional_name: str = ""):
    """``limit``: required-param description cap (0 = none).
    ``optional_name``: optional param; shorter cap, trivial lines dropped.
    """
    if isinstance(node, list):
        return [_compact_node(item, limit) for item in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for key, value in node.items():
        if key in _DROP_KEYS:
            continue
        if key == "description" and isinstance(value, str):
            cap = min(limit, TOOL_COMPACT_OPTIONAL_PARAM_CHARS) if optional_name else limit
            text = short_line(value, cap, list_cap=_PARAM_LIST_CHARS) if limit > 0 else ""
            if text and optional_name and not is_value_list(text) and _trivial(text, optional_name):
                text = ""
            if text:
                out[key] = text
        elif key in _LITERAL_KEYS:
            out[key] = value
        elif key == "properties" and isinstance(value, dict):
            required = set(node.get("required") or ()) if isinstance(node.get("required"), list) else set()
            out[key] = {name: _compact_node(sub, limit, optional_name="" if name in required else str(name))
                        for name, sub in value.items()}
        elif key in _SCHEMA_MAPS and isinstance(value, dict):
            out[key] = {name: _compact_node(sub, limit) for name, sub in value.items()}
        else:
            out[key] = _compact_node(value, limit)
    return out


def compact_schema(schema: dict, *, bare: bool = False) -> dict:
    """Compact copy of one OpenAI function schema. ``bare``: no descriptions."""
    if not isinstance(schema, dict):
        return schema
    out = dict(schema)
    fn = schema.get("function")
    if isinstance(fn, dict):
        fn_out = {}
        for key, value in fn.items():
            if key == "description" and isinstance(value, str):
                text = "" if bare else short_line(value, TOOL_COMPACT_DESC_CHARS,
                                                  list_cap=_LIST_FACTOR * TOOL_COMPACT_DESC_CHARS)
                if text:
                    fn_out[key] = text
            elif key == "parameters":
                fn_out[key] = _compact_node(value, 0 if bare else TOOL_COMPACT_PARAM_CHARS)
            else:
                fn_out[key] = value
        out["function"] = fn_out
    return out


def schema_name(schema: dict) -> str:
    fn = schema.get("function") if isinstance(schema, dict) else None
    return str((fn or {}).get("name") or (schema or {}).get("name") or "")


def full_descriptions_on() -> bool:
    """Full tool text on (default); off = one-line descriptions (Settings > Agent Tools > Agent)."""
    from src.settings.read import setting
    return setting(SETTING_KEY) is True


def route_schemas(schemas: Iterable[dict], *, keep: Iterable[str] = ()) -> list:
    """tools[] payload: compact except ``keep``, ``ALWAYS_FULL``, run grants, or setting on."""
    schemas = list(schemas or ())
    if full_descriptions_on():
        return schemas
    full = set(keep) | array_full_names() | ALWAYS_FULL
    return [schema if schema_name(schema) in full else compact_schema(schema) for schema in schemas]


def details_request_schema() -> dict:
    """request_tools on sealed contract: ``details`` only, fixed bytes (prompt cache)."""
    return {"type": "function", "function": {
        "name": "request_tools",
        "description": "Full description and arguments of offered tools (descriptions here are one line; "
                       "every tool of this turn is already offered).",
        "parameters": {"type": "object", "properties": {"details": {
            "type": "array", "items": {"type": "string"},
            "description": "Offered tools whose full description and arguments you want."}},
            "required": ["details"]}}}


# ── text transport ────────────────────────────────────────────────────────

def _balanced_json(text: str, start: int) -> str:
    """Brace-balanced {...} at ``start``, string-aware."""
    if start >= len(text) or text[start] != "{":
        return ""
    depth, quoted, escaped = 0, False, False
    for index in range(start, len(text)):
        ch = text[index]
        if quoted:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quoted = False
            continue
        if ch == '"':
            quoted = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return ""


def args_line(name: str) -> str:
    """``Args: a(x|y), b, c; required: a`` from built-in schema (never turn inventory)."""
    from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    schema = next((s for s in FUNCTION_TOOL_SCHEMAS if schema_name(s) == name), None)
    params = ((schema or {}).get("function") or {}).get("parameters") or {}
    props = params.get("properties") if isinstance(params, dict) else None
    if not isinstance(props, dict) or not props:
        return ""
    names = [f"{key}({'|'.join(str(v) for v in spec['enum'])})"
             if isinstance(spec, dict) and spec.get("enum") else key for key, spec in props.items()]
    required = [str(r) for r in params.get("required") or ()]
    return "Args: " + ", ".join(names) + ("; required: " + ", ".join(required) if required else "")


def _section_line(text: str) -> str:
    return short_line(text, TOOL_COMPACT_DESC_CHARS, list_cap=_LIST_FACTOR * TOOL_COMPACT_DESC_CHARS)


def compact_section(text: str) -> str:
    """Text-mode TOOL_SECTIONS block cut to syntax + one sentence."""
    text = str(text or "")
    if text.startswith("- "):
        head, sep, rest = text.partition(" — ")
        if not sep:
            return short_line(text, TOOL_COMPACT_DESC_CHARS + 40)
        out = head + sep + _section_line(rest)
        for sentence in sentences(rest)[1:]:
            if _SYNTAX_SENTENCE.search(sentence) and not sentence.startswith("Args (JSON)"):
                out += " " + (sentence if len(sentence) <= _SYNTAX_SENTENCE_CHARS
                              else short_line(sentence, _SYNTAX_SENTENCE_CHARS))
        match = _ARGS_JSON.search(rest)
        if match:
            args = _balanced_json(rest, match.end())
            if args and args not in out:
                out = out.rstrip() + " Args (JSON): " + args
        return out
    if text.startswith("```"):
        close = text.find("\n```", 3)
        if close < 0:
            return text
        end = close + 4
        fence = text[:end]
        prose = text[end:].lstrip("\n")
        prose = re.sub(r"(?s)\A(?:[^\n]*:\n)?```.*?\n```\n*", "", prose)
        sentence = _section_line(prose)
        out = fence + ("\n" + sentence if sentence else "")
        head, _, body = fence.partition("\n")
        if body.lstrip().startswith("{"):
            args = args_line(head[3:].strip())
            if args:
                out += "\n" + args
        return out
    return _section_line(text)


# ── text-mode instructions from the schemas ───────────────────────────────

def _shape(spec: dict) -> str:
    """JSON sketch of one parameter: "a|b", string, [integer], {"text": string}."""
    if spec.get("enum"):
        return json.dumps("|".join(str(v) for v in spec["enum"]), ensure_ascii=False)
    if isinstance(spec.get("properties"), dict):
        return "{" + ", ".join(f'"{k}": {_shape(v)}' for k, v in spec["properties"].items()) + "}"
    if spec.get("type") == "array":
        return f"[{_shape(spec.get('items') or {})}]"
    return str(spec.get("type") or "value")


def section_from_schema(schema: dict) -> str:
    """Text-mode instructions with everything the tool's schema says."""
    fn = schema["function"]
    params = fn.get("parameters") or {}
    notes = [" ".join(line.split()) for line in _param_lines(params, notes_only=True)]
    return (f"- ```{fn['name']}``` — {' '.join(fn['description'].split())} Args (JSON): {_shape(params)}."
            + (f" Required: {', '.join(params['required'])}." if params.get("required") else "")
            + (" Arguments: " + " ".join(notes) if notes else ""))


def _unnamed(name: str, section: str) -> tuple:
    from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    schema = next((s for s in FUNCTION_TOOL_SCHEMAS if schema_name(s) == name), None)
    params = ((schema or {}).get("function") or {}).get("parameters") or {}
    return params, {k: v for k, v in (params.get("properties") or {}).items()
                    if not re.search(rf"\b{re.escape(k)}\b", section)}


def missing_names(name: str, section: str) -> list[str]:
    return list(_unnamed(name, section)[1])


def missing_args(name: str, section: str) -> str:
    """Line with the schema's arguments a hand-written section doesn't name; '' = none."""
    params, left = _unnamed(name, section)
    lines = [line.strip().removeprefix("- ") for line in _param_lines({**params, "properties": left})] if left else []
    return ("Also: " + "; ".join(line.rstrip(".") for line in lines) + ".") if lines else ""


# ── usage ─────────────────────────────────────────────────────────────────

def _param_lines(params: dict, indent: str = "", notes_only: bool = False) -> list[str]:
    """One line per parameter, nested ones below; ``notes_only``: "name: description" of those that have one."""
    props = params.get("properties") if isinstance(params, dict) else None
    if not isinstance(props, dict):
        return []
    required = set(params.get("required") or ())
    lines = []
    for name, spec in props.items():
        spec = spec if isinstance(spec, dict) else {}
        kind = spec.get("type") or ("oneOf" if spec.get("oneOf") else "")
        if kind == "array" and isinstance(spec.get("items"), dict) and spec["items"].get("type"):
            kind = f"array of {spec['items']['type']}"
        bits = [str(kind)] if kind else []
        if name in required:
            bits.append("required")
        if spec.get("enum"):
            bits.append("one of " + "|".join(str(v) for v in spec["enum"]))
        if "default" in spec:
            bits.append(f"default {json.dumps(spec['default'], ensure_ascii=False)}")
        desc = " ".join(str(spec.get("description") or "").split())
        if notes_only:
            lines += [f"{name}: {desc.rstrip('.')}."] if desc else []
        else:
            lines.append(f"{indent}- {name} ({', '.join(bits)})" + (f": {desc}" if desc else ""))
        items = spec.get("items")
        nested = (items if isinstance(items, dict) and isinstance(items.get("properties"), dict)
                  else spec if isinstance(spec.get("properties"), dict) else None)
        if nested is not None:
            lines.extend(_param_lines(nested, indent + "  ", notes_only))
    return lines


def schema_usage(schema: dict) -> str:
    """Full description + every parameter of one schema."""
    fn = schema.get("function") if isinstance(schema, dict) else None
    if not isinstance(fn, dict):
        return ""
    lines = [f"{fn.get('name')}: {str(fn.get('description') or '').strip()}"]
    params = _param_lines(fn.get("parameters") or {})
    if params:
        lines.append("Arguments:")
        lines.extend(params)
    text = "\n".join(lines)
    return text if len(text) <= TOOL_USAGE_MAX_CHARS else text[:TOOL_USAGE_MAX_CHARS - 3] + "..."


def full_schema(name: str) -> Optional[dict]:
    """Full schema: turn inventory (MCP incl.), else built-in list."""
    try:
        from src.tools.turn_contract import active_turn_contract, canonical_tool
        contract = active_turn_contract()
        inventory = (contract.inventory_json or {}) if contract is not None else {}
        for key in (name, "mcp__email__" + canonical_tool(name), canonical_tool(name)):
            if key in inventory:
                return json.loads(inventory[key])
    except Exception:
        pass
    from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    bare = name.rsplit("__", 1)[-1] if name.startswith("mcp__email__") else name
    for schema in FUNCTION_TOOL_SCHEMAS:
        if schema_name(schema) in (name, bare):
            return schema
    return None


def text_section(name: str) -> Optional[str]:
    """Effective text-mode instructions (user edit or shipped)."""
    try:
        from src.agent.loop import TOOL_SECTIONS, _section_text
    except Exception:
        return None
    for key, default in TOOL_SECTIONS.items():
        if name == key or (isinstance(key, tuple) and name in key):
            text = _section_text(name, default)
            tail = missing_args(name, text) if text == default else ""
            return f"{text}\n{tail}" if tail else text
    return None


def usage_text(name: str) -> str:
    """Full usage of ``name`` for this run's transport."""
    if text_transport():
        section = text_section(name)
        if section:
            return section[:TOOL_USAGE_MAX_CHARS]
    schema = full_schema(name)
    return schema_usage(schema) if schema else ""


# ── per-run state ─────────────────────────────────────────────────────────

@dataclass
class _Run:
    full: set = field(default_factory=set)
    shown: set = field(default_factory=set)
    text: bool = False


_ACTIVE: ContextVar[Optional[_Run]] = ContextVar("tool_detail_run", default=None)


@contextmanager
def bind_run():
    token = _ACTIVE.set(_Run())
    try:
        yield
    finally:
        _ACTIVE.reset(token)


def mark_full(names: Iterable[str]) -> None:
    run = _ACTIVE.get()
    if run is not None:
        run.full.update(str(n) for n in names or () if n)


def full_names() -> set:
    """Tools whose full schema was sent this run (requested by name or granted on call)."""
    run = _ACTIVE.get()
    return set(run.full) if run is not None else set()


def array_full_names() -> set:
    """tools[] entries sent in full this run: :func:`full_names`, but none under a fixed tools[] (NInfer prompt
    cache): there the full text comes once by message (grant announcement, request_tools details) and
    tools[] stays compact, byte-stable from turn to turn. Earlier turns' grants are never kept full (dense
    model text: full only for the tools requested now)."""
    try:
        from src.tools.turn_contract import active_turn_contract
        contract = active_turn_contract()
        if contract is not None and getattr(contract, "array", None) is not None:
            return set()
    except Exception:
        pass
    return full_names()


def note_transport(*, text: bool) -> None:
    run = _ACTIVE.get()
    if run is not None:
        run.text = bool(text)


def text_transport() -> bool:
    run = _ACTIVE.get()
    return bool(run.text) if run is not None else False


def usage_once(name: str) -> str:
    """Full usage first time per run, else "". No run: always full."""
    name = str(name or "")
    run = _ACTIVE.get()
    if not name or run is None or name in run.shown:
        return ""
    run.shown.add(name)
    return usage_text(name)


_ARG_ERROR_RE = re.compile(
    r"\b(?:invalid arguments?|missing required (?:argument|field|parameter)s?|"
    r"required (?:argument|field|parameter)s? (?:is |are )?missing|unknown (?:argument|parameter)s?|"
    r"unexpected keyword argument|invalid params|validation error)\b"
    r"|`?\b(?P<field>[a-z_][a-z0-9_]*)`? (?:is |are )?required\b"
    r"|\bmust be (?:a|an|one of|non-empty|provided|given|set)\b"
    r"|\bneeds? (?:an? )?(?:non-empty )?`\w+`", re.IGNORECASE)
_NOT_ARG_FIELDS = frozenset({"approval", "confirmation", "authentication", "auth", "login", "permission",
                             "admin", "consent", "payment", "subscription", "review", "action", "sudo"})


from src.constants import SHELL_TOOLS as _CODE_TOOLS  # noqa: E402


def is_argument_error(tool: str, description: str, result) -> bool:
    if not isinstance(result, dict) or result.get("blocked"):
        return False
    if result.get("exit_code") in (None, 0) and not result.get("error"):
        return False
    if result.get("invalid_args") is True or str(description or "").endswith("invalid arguments"):
        return True
    if tool in _CODE_TOOLS:
        return False
    for match in _ARG_ERROR_RE.finditer(str(result.get("error") or "")[:2000]):
        if (match.group("field") or "").lower() not in _NOT_ARG_FIELDS:
            return True
    return False


def with_usage_on_argument_error(tool: str, description: str, result):
    """Add full usage to first argument error in run."""
    if not is_argument_error(tool, description, result):
        return result
    usage = usage_once(tool)
    if not usage:
        return result
    out = dict(result)
    out["error"] = f"{out.get('error') or ''}\n[Usage of {tool}]\n{usage}".lstrip()
    return out
