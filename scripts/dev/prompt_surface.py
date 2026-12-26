#!/usr/bin/env python3
"""Prompt surface snapshot (system prompt + tools[] sizes).

    python3 scripts/dev/prompt_surface.py snapshot -o surface.json
    python3 scripts/dev/prompt_surface.py diff old.json new.json
    python3 scripts/dev/prompt_surface.py prefix [--config admin_full] [--check]
    python3 scripts/dev/prompt_surface.py organise [--json]

``prefix --check`` exits 1 when turn 1/2 diverge inside system prompt.
Fresh temp data dir unless ``--data-dir``. Tokens = chars / 4.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Callable, Iterable, Optional

ROOT = Path(__file__).resolve().parents[2]

TYPICAL_TOOLS = frozenset({
    "web_search", "web_fetch", "find_wiki", "find_tasks", "change_task",
    "manage_memory", "read_file", "ask_user",
})
PERSONA = {"name": "Ada", "intro": "You are Ada, a calm and precise assistant.", "instructions": "Answer briefly."}

CONFIGS: dict[str, dict] = {
    "admin_native": {
        "description": "Admin, API model, native tools: full manual, every built-in schema.",
        "admin": True, "compact": True, "compact_manual": False, "surface": ""},
    "admin_native_typical": {
        "description": "Admin, API model, native tools, retrieved subset for a notes/tasks/web turn "
                       "(no admin intent, so no admin tool block).",
        "admin": True, "compact": True, "compact_manual": False, "surface": "", "relevant": TYPICAL_TOOLS},
    "admin_intent_typical": {
        "description": "Same as admin_native_typical with the admin tool block (needs_admin: the "
                       "agent loop sets it only on whole-inventory routes).",
        "admin": True, "compact": True, "compact_manual": False, "surface": "", "relevant": TYPICAL_TOOLS,
        "admin_intent": True},
    "admin_compact_manual": {
        "description": "Admin, small-context endpoint: compact manual, native schemas.",
        "admin": True, "compact": True, "compact_manual": True, "surface": ""},
    "admin_compact_tools": {
        "description": "Admin, compact tool surface: compact manual, schemas without descriptions.",
        "admin": True, "compact": True, "compact_manual": True, "surface": "compact"},
    "admin_full_surface": {
        "description": "Admin, full tool surface: text-mode tool guide in the prompt plus every schema.",
        "admin": True, "compact": False, "compact_manual": False, "surface": "full"},
    "admin_text_tools": {
        "description": "Admin, no native tool calling (local text-mode model): text-mode tool guide only.",
        "admin": True, "compact": False, "compact_manual": False, "surface": "none"},
    "user_native": {
        "description": "Non-admin user, API model, native tools minus admin-only ones.",
        "admin": False, "compact": True, "compact_manual": False, "surface": ""},
    "persona_native": {
        "description": "Admin with an active persona (persona system message first, manual identity swapped).",
        "admin": True, "compact": True, "compact_manual": False, "surface": "", "persona": PERSONA},
}

TURN_1 = [{"role": "user", "content": "What's on my list for today?"}]
TURN_2 = TURN_1 + [
    {"role": "assistant", "content": "You have two tasks due today: pay rent and call the dentist."},
    {"role": "user", "content": "Move the dentist call to tomorrow."},
]


def _tokens(text: str) -> int:
    from src.agent.prompt.system_prompt import approx_tokens
    return approx_tokens(text)


def _content(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False, sort_keys=True)


def _label(message: dict) -> str:
    text = _content(message).strip()
    first = text.splitlines()[0] if text else ""
    return first[:80]


def _tool_name(schema: dict) -> str:
    return str((schema.get("function") or {}).get("name") or schema.get("name") or "")


@contextlib.contextmanager
def _as_admin(admin: bool):
    """Pin manual owner check; fresh data dir has no admin account."""
    from src.agent.prompt import system_prompt as sp
    original = sp.owner_is_admin_or_single_user
    sp.owner_is_admin_or_single_user = lambda owner: bool(admin)
    try:
        yield
    finally:
        sp.owner_is_admin_or_single_user = original


@contextlib.contextmanager
def _persona(persona: Optional[dict]):
    from src.agent.prompt import system_prompt as sp
    previous = sp.persona_active()
    sp.set_persona_active(bool(persona))
    try:
        yield
    finally:
        sp.set_persona_active(previous)


def tool_schemas(*, admin: bool, surface: str, relevant: Optional[Iterable[str]] = None,
                 admin_intent: bool = False) -> list:
    """Built-in native tools[] the agent loop offers (no MCP)."""
    from src.agent import loop as al
    schemas = list(al.FUNCTION_TOOL_SCHEMAS)
    if relevant is not None:
        names = set(relevant)
        if admin and admin_intent and surface != "compact":
            names |= set(al._ADMIN_TOOLS)
        schemas = [s for s in schemas if _tool_name(s) in names]
    elif not admin:
        schemas = [s for s in schemas if _tool_name(s) not in al._ADMIN_SCHEMA_NAMES]
    schemas = al._drop_legacy_email_alias_schemas_when_mcp_available(schemas)
    from src.tools import detail as tool_detail
    return tool_detail.route_schemas(al._apply_tool_surface_to_schemas(schemas, surface))


def build_request(config: dict, conversation: list) -> dict:
    """{"messages": [...], "tools": [...]} for one turn of ``conversation``."""
    from src.agent import loop as al
    from src.agent.personas import registry as personas
    persona = config.get("persona")
    messages = [dict(m) for m in conversation]
    if persona:
        text = personas.persona_prompt({**persona, "prompt": personas.join_prompt(
            persona.get("intro"), persona.get("instructions"))})
        messages = [{"role": "system", "content": text}] + messages
    admin = bool(config.get("admin", True))
    owner = "admin" if admin else "member"
    relevant = config.get("relevant")
    with _as_admin(admin), _persona(persona):
        built, _mcp = al._build_system_prompt(
            messages, "gpt-4o", None, None,
            disabled_tools=set(), needs_admin=admin,
            relevant_tools=set(relevant) if relevant is not None else None,
            compact=bool(config.get("compact")), owner=owner, suppress_skills=True,
            compact_manual=bool(config.get("compact_manual")),
        )
        tools = tool_schemas(admin=admin, surface=config.get("surface", "full"), relevant=relevant,
                             admin_intent=bool(config.get("admin_intent")))
        manual = manual_sections(config, owner)
    return {"messages": built, "tools": tools, "manual": manual}


def manual_sections(config: dict, owner: str) -> list:
    """Operating manual per rendered section."""
    from src.agent.prompt import system_prompt as sp
    if not sp.is_enabled() or sp.preset_mode() == "off":
        return []
    variant = sp.resolve_variant(None, bool(config.get("compact_manual")))
    return sp._manual_parts(variant, owner, native_tools=bool(config.get("compact")))


_SECTION_START = re.compile(r"(?m)^(## .+|# .+|You are an AI assistant with tool access\..*)$")


def system_sections(text: str) -> list:
    """System message split at headings; leading text = "(preamble)"."""
    starts = [(m.start(), m.group(1)) for m in _SECTION_START.finditer(text)]
    if not starts or starts[0][0] > 0:
        starts.insert(0, (0, "(preamble)"))
    out = []
    for i, (start, title) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(text)
        chunk = text[start:end]
        if not chunk.strip():
            continue
        if title.startswith("You are an AI assistant") or title == "## Tool syntax":
            title = "Text-mode tool guide"
        title = title.lstrip("#").strip()
        out.append({"title": title, "chars": len(chunk), "tokens": _tokens(chunk)})
    return out


def _per_turn(message: dict) -> bool:
    return _content(message).startswith("[Context — current date/time")


def describe(config: dict, request: dict) -> dict:
    messages = []
    for index, message in enumerate(request["messages"]):
        text = _content(message)
        messages.append({"index": index, "role": message.get("role"), "label": _label(message),
                         "chars": len(text), "tokens": _tokens(text), "per_turn": _per_turn(message)})
    sections = [{"id": p["id"], "title": p["title"], "chars": len(p["text"]), "tokens": _tokens(p["text"])}
                for p in request["manual"]]
    main_system = next((m for m in request["messages"] if m.get("role") == "system"
                        and "Operating manual" in _content(m)[:200]), None)
    if main_system is None:
        main_system = next((m for m in request["messages"] if m.get("role") == "system"), None)
    blocks = []
    if main_system is not None:
        seen: dict = {}
        for block in system_sections(_content(main_system)):
            n = seen[block["title"]] = seen.get(block["title"], 0) + 1
            block["id"] = block["title"] if n == 1 else f"{block['title']} ({n})"
            blocks.append(block)
    tools = []
    for schema in request["tools"]:
        text = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
        tools.append({"name": _tool_name(schema), "chars": len(text), "tokens": _tokens(text)})
    tools.sort(key=lambda t: (-t["tokens"], t["name"]))
    system = [m for m in messages if m["role"] == "system"]
    totals = {
        "system_chars": sum(m["chars"] for m in system),
        "system_tokens": sum(m["tokens"] for m in system),
        "manual_tokens": sum(s["tokens"] for s in sections),
        "messages_tokens": sum(m["tokens"] for m in messages),
        "tools_count": len(tools),
        "tools_chars": sum(t["chars"] for t in tools),
        "tools_tokens": sum(t["tokens"] for t in tools),
    }
    totals["total_tokens"] = totals["messages_tokens"] + totals["tools_tokens"]
    return {"description": config.get("description", ""), "messages": messages,
            "manual_sections": sections, "system_sections": blocks, "tools": tools, "totals": totals}


def snapshot(configs: Optional[dict] = None) -> dict:
    from src.agent.prompt.system_prompt import DEFAULT_PROMPT_VERSION
    configs = configs or CONFIGS
    out = {"generated_by": "scripts/dev/prompt_surface.py", "prompt_version": DEFAULT_PROMPT_VERSION,
           "conversation": "turn 1 of a short tasks chat", "configs": {}}
    for name, config in configs.items():
        out["configs"][name] = describe(config, build_request(config, TURN_1))
    return out


def _deltas(old: list, new: list, key: str) -> list:
    before = {item[key]: item for item in old}
    after = {item[key]: item for item in new}
    rows = []
    for name in sorted(set(before) | set(after)):
        a, b = before.get(name), after.get(name)
        delta = (b["tokens"] if b else 0) - (a["tokens"] if a else 0)
        if delta or (a is None) != (b is None):
            state = "added" if a is None else "removed" if b is None else "changed"
            rows.append({"name": name, "state": state, "before": a["tokens"] if a else 0,
                         "after": b["tokens"] if b else 0, "delta": delta})
    rows.sort(key=lambda r: (-abs(r["delta"]), r["name"]))
    return rows


def diff(old: dict, new: dict) -> dict:
    out = {}
    for name in sorted(set(old.get("configs", {})) | set(new.get("configs", {}))):
        a = old.get("configs", {}).get(name)
        b = new.get("configs", {}).get(name)
        if a is None or b is None:
            out[name] = {"state": "added" if a is None else "removed"}
            continue
        totals = {k: b["totals"].get(k, 0) - a["totals"].get(k, 0) for k in b["totals"]}
        out[name] = {"totals": totals,
                     "sections": _deltas(a.get("system_sections", []), b.get("system_sections", []), "id"),
                     "tools": _deltas(a["tools"], b["tools"], "name")}
    return out


def format_diff(result: dict) -> str:
    lines = []
    for name, entry in result.items():
        if "state" in entry:
            lines.append(f"{name}: config {entry['state']}")
            continue
        t = entry["totals"]
        lines.append(f"{name}: total {t['total_tokens']:+d} tokens (system {t['system_tokens']:+d}, "
                     f"tools {t['tools_tokens']:+d}, {t['tools_count']:+d} tools)")
        for label, rows in (("section", entry["sections"]), ("tool", entry["tools"])):
            for r in rows:
                lines.append(f"  {label} {r['name']}: {r['before']} -> {r['after']} ({r['delta']:+d}, {r['state']})")
    return "\n".join(lines) or "no differences"


def serialize(request: dict) -> tuple:
    """(text, [(start, end, message index, role)]); tools first, like chat templates."""
    parts = ["<|tools|>\n" + json.dumps(request["tools"], ensure_ascii=False, separators=(",", ":")) + "\n"]
    spans = [(0, len(parts[0]), -1, "tools")]
    pos = len(parts[0])
    for index, message in enumerate(request["messages"]):
        chunk = f"<|{message.get('role')}|>\n{_content(message)}\n"
        spans.append((pos, pos + len(chunk), index, str(message.get("role"))))
        parts.append(chunk)
        pos += len(chunk)
    return "".join(parts), spans


def prefix_check(config_name: str = "admin_native", configs: Optional[dict] = None,
                 build: Optional[Callable[[dict, list], dict]] = None) -> dict:
    """Shared prefix of turn 1 and turn 2 of the same chat."""
    config = (configs or CONFIGS)[config_name]
    build = build or build_request
    first, spans = serialize(build(config, TURN_1))
    second, _ = serialize(build(config, TURN_2))
    common = 0
    limit = min(len(first), len(second))
    while common < limit and first[common] == second[common]:
        common += 1
    where = next((s for s in spans if s[0] <= common < s[1]), None)
    system_end = 0
    for start, end, index, role in spans:
        if role in ("tools", "system"):
            system_end = end
        else:
            break
    identical = common == len(first) == len(second)
    return {
        "config": config_name,
        "turn1_chars": len(first),
        "turn2_chars": len(second),
        "prefix_chars": common,
        "system_chars": system_end,
        "first_diff_message": where[2] if where else None,
        "first_diff_role": where[3] if where else None,
        "inside_system": (not identical) and common < system_end,
        "context_turn1": first[max(0, common - 60):common + 60],
        "context_turn2": second[max(0, common - 60):common + 60],
    }


def _use_data_dir(path: Optional[str]) -> Optional[str]:
    """Set data dir (or temp dir) before ``src.constants`` loads.

    Returns temp dir to remove, or None. Exits if constants already loaded elsewhere.
    """
    if "src.constants" in sys.modules:
        loaded = os.path.realpath(str(getattr(sys.modules["src.constants"], "DATA_DIR", "")))
        if path and os.path.realpath(path) != loaded:
            raise SystemExit(f"--data-dir {path} can't apply: the app constants are already loaded "
                             f"with data dir {loaded}; run the script in a fresh process")
        return None
    temp = None if path else tempfile.mkdtemp(prefix="prompt-surface-")
    os.environ["OUTIS_DATA_DIR"] = path or temp
    os.environ.setdefault("CHROMADB_PORT", "1")
    return temp


def organise_surface() -> list:
    """[{name, step, task_chars, task_tokens, system_chars, system_tokens}] per Organise step."""
    from src import constants as C
    from src.organise import (
        core as organise, harvest as organise_harvest, memory_review as organise_memory_review,
    )
    from src.agent.personas import registry as personas
    from src.organise import perspectives as op
    from src.organise.cards import CARD_LEGEND
    from src.organise.cluster import LINES_LEGEND
    areas = list(organise.AREAS)
    texts = [
        ("LOCAL_TASK", "local", ["move", "subfolder", "rename", "tag", "merge", "split", "rewrite", "link", "create",
                                 "entity_link", "entity_create", "archive", "trash", "report"],
         organise.LOCAL_TASK.format(cid="c1", n=40, areas=",".join(areas), legend=CARD_LEGEND,
                                    area_ops=organise._area_ops_text(areas))),
        ("GLOBAL_TASK", "global", list(organise.GLOBAL_OPS), organise.GLOBAL_TASK.format(legend=LINES_LEGEND)),
        ("BOUNDARY_TASK", "local", list(organise.BOUNDARY_OPS),
         organise.BOUNDARY_TASK.format(legend=CARD_LEGEND, area_ops=organise._area_ops_text(areas))),
        ("harvest _TASK_TRUSTED", "harvest", ["harvest", "archive", "keep"], organise_harvest._TASK_TRUSTED),
        ("harvest _TASK_UNTRUSTED", "harvest", ["create"], organise_harvest._TASK_UNTRUSTED),
        ("harvest _TASK_EMAIL", "harvest", ["harvest", "keep"], organise_harvest._TASK_EMAIL),
        ("memory re-check TASK", "harvest", list(organise_memory_review.OPS), organise_memory_review.TASK),
    ]
    out = []
    for name, step, ops, task in texts:
        lens_id = C.ORGANISE_STEP_PERSONAS_DEFAULT[step][0]
        lens = personas.resolve(lens_id)
        system = op._step_system(step, task, [o for o in ops if o in C.ORGANISE_OPS], personas.tidy_lens(lens),
                                 str(lens.get("name") or lens_id))
        out.append({"name": name, "step": step, "task_chars": len(task), "task_tokens": _tokens(task),
                    "system_chars": len(system), "system_tokens": _tokens(system)})
    return out


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--data-dir", help="app data dir to read settings from (default: a fresh temp dir)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    snap = sub.add_parser("snapshot", help="write a JSON snapshot")
    snap.add_argument("-o", "--output", help="file to write (default: stdout)")
    dif = sub.add_parser("diff", help="compare two snapshots")
    dif.add_argument("old")
    dif.add_argument("new")
    dif.add_argument("--json", action="store_true")
    pre = sub.add_parser("prefix", help="turn-1 vs turn-2 shared prefix")
    pre.add_argument("--config", default="admin_native", choices=sorted(CONFIGS))
    pre.add_argument("--check", action="store_true", help="exit 1 if the prefix breaks inside the system prompt")
    org = sub.add_parser("organise", help="Organise step task texts")
    org.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.cmd == "diff":
        result = diff(json.loads(Path(args.old).read_text()), json.loads(Path(args.new).read_text()))
        print(json.dumps(result, indent=2) if args.json else format_diff(result))
        return 0

    temp = _use_data_dir(args.data_dir)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    try:
        if args.cmd == "snapshot":
            text = json.dumps(snapshot(), indent=2, ensure_ascii=False) + "\n"
            if args.output:
                Path(args.output).write_text(text)
            else:
                sys.stdout.write(text)
            return 0
        if args.cmd == "organise":
            rows = organise_surface()
            if args.json:
                print(json.dumps(rows, indent=2))
            else:
                for r in rows:
                    print(f"{r['name']:<26} task {r['task_tokens']:>5} tok ({r['task_chars']} chars)   "
                          f"lens system {r['system_tokens']:>5} tok")
                print(f"{'total':<26} task {sum(r['task_tokens'] for r in rows):>5} tok")
            return 0
        result = prefix_check(args.config)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 1 if args.check and result["inside_system"] else 0
    finally:
        if temp:
            import shutil
            shutil.rmtree(temp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
