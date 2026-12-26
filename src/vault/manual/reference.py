"""Manual reference pages generated from their sources."""
from __future__ import annotations

import fnmatch
import importlib.util
import json
import logging
import os
import re
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

KINDS = ("tools", "settings", "slash", "actions", "wizards", "shortcuts")
_OLD_NAMES = re.compile(r"\b(Odysseus|Eurylochus)\b")


def outis_text(text: str) -> str:
    """Prose names app "Outis"; word-bounded, case-sensitive."""
    return _OLD_NAMES.sub("Outis", str(text or ""))


# ── JS object-literal scanner (slash commands, shortcuts) ─────────────────

def _skip_string(src: str, i: int) -> int:
    """Index past string literal starting at ``src[i]``."""
    quote = src[i]
    i += 1
    while i < len(src):
        c = src[i]
        if c == "\\":
            i += 2
            continue
        if c == quote:
            return i + 1
        i += 1
    return i


def _skip_comment(src: str, i: int) -> int:
    if src.startswith("//", i):
        end = src.find("\n", i)
        return len(src) if end < 0 else end
    if src.startswith("/*", i):
        end = src.find("*/", i + 2)
        return len(src) if end < 0 else end + 2
    return i


def _match_brace(src: str, i: int) -> int:
    """Index of bracket closing ``src[i]``."""
    depth = 0
    while i < len(src):
        c = src[i]
        if c in "'\"`":
            i = _skip_string(src, i)
            continue
        j = _skip_comment(src, i)
        if j != i:
            i = j
            continue
        if c in "{[(":
            depth += 1
        elif c in "}])":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError("unbalanced brackets")


def _split_entries(body: str) -> List[str]:
    """Top-level comma-separated entries of an object body."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(body):
        c = body[i]
        if c in "'\"`":
            i = _skip_string(body, i)
            continue
        j = _skip_comment(body, i)
        if j != i:
            i = j
            continue
        if c in "{[(":
            depth += 1
        elif c in "}])":
            depth -= 1
        elif c == "," and depth == 0:
            parts.append(body[start:i])
            start = i + 1
        i += 1
    parts.append(body[start:])
    return [p for p in parts if p.strip()]


_KEY_RE = re.compile(r"""^\s*(?:(?://[^\n]*\n|/\*.*?\*/)\s*)*(?:(['"])([^'"]+)\1|([A-Za-z_$][\w$]*))\s*:\s*""",
                     re.S)


def _js_string(value: str) -> Optional[str]:
    value = value.strip()
    if not value or value[0] not in "'\"`":
        return None
    end = _skip_string(value, 0)
    raw = value[1:end - 1]
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), raw)


def _js_value(value: str) -> Any:
    v = value.strip()
    if v.startswith("{"):
        return parse_js_object(v)
    if v.startswith("["):
        inner = v[1:_match_brace(v, 0)]
        return [_js_value(p) for p in _split_entries(inner)]
    s = _js_string(v)
    if s is not None:
        return s
    if v in ("true", "false"):
        return v == "true"
    return None


def parse_js_object(text: str) -> Dict[str, Any]:
    """Data in JS object literal; anything else -> None."""
    text = text.strip()
    end = _match_brace(text, 0)
    out: Dict[str, Any] = {}
    for entry in _split_entries(text[1:end]):
        m = _KEY_RE.match(entry)
        if not m:
            continue
        out[m.group(2) or m.group(3)] = _js_value(entry[m.end():])
    return out


def js_const_object(path: str, name: str) -> Dict[str, Any]:
    """``const <name> = {...}`` of a JS file, parsed."""
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    m = re.search(r"(?:^|\n)\s*(?:export\s+)?const\s+" + re.escape(name) + r"\s*=\s*\{", src)
    if not m:
        raise ValueError(f"{name} not found in {path}")
    start = m.end() - 1
    return parse_js_object(src[start:_match_brace(src, start) + 1])


# ── inventories ───────────────────────────────────────────────────────────

def _static(*parts: str) -> str:
    from src.constants import STATIC_DIR
    return os.path.join(STATIC_DIR, *parts)


@lru_cache(maxsize=1)
def window_registry() -> List[Dict[str, Any]]:
    """``WINDOWS`` of ``static/js/ui/window/registry.js``."""
    with open(_static("js", "ui", "window", "registry.js"), encoding="utf-8") as fh:
        src = re.sub(r"(?m)^\s*//.*$", "", fh.read())
    m = re.search(r"(?:^|\n)\s*export\s+const\s+WINDOWS\s*=\s*\[", src)
    if not m:
        raise ValueError("WINDOWS not found in ui/window/registry.js")
    start = m.end() - 1
    rows = _js_value(src[start:_match_brace(src, start) + 1]) or []
    return [r for r in rows if isinstance(r, dict) and r.get("key")]


def _open_subs() -> Dict[str, Dict[str, Any]]:
    """``/open <window>`` targets (built from registry)."""
    rows = window_registry()
    labels = {r["key"]: r.get("label") or r["key"] for r in rows}
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        if r.get("slash") is False:
            continue
        of = r.get("of")
        kind = "tab" if of == "library" else "view"
        help_text = f"Open {labels[of]} on its {r.get('label')} {kind}" if of else f"Open {r.get('label')}"
        out[r["key"]] = {"usage": f"/open {r['key']}", "help": help_text, "alias": []}
    return out


@lru_cache(maxsize=1)
def slash_commands() -> Dict[str, Dict[str, Any]]:
    cmds = js_const_object(_static("js", "chat", "slashCommands.js"), "COMMANDS")
    if isinstance(cmds.get("open"), dict) and not cmds["open"].get("subs"):
        cmds["open"]["subs"] = _open_subs()
    return cmds


def is_easter_egg(defn: Dict[str, Any]) -> bool:
    """Hidden fun commands, no help text (/flip, /cowsay ...)."""
    return bool(defn.get("hidden")) and not defn.get("help")


@lru_cache(maxsize=1)
def default_keybinds() -> Dict[str, str]:
    out = {k: str(v or "") for k, v in js_const_object(_static("js", "ui", "boot", "keyboardShortcuts.js"),
                                                        "_defaultKeybinds").items()}
    for r in window_registry():
        if not r.get("of") and r.get("slash") is not False:
            out[f"open_{r['key']}"] = str(r.get("combo") or "")
    return out


def _schemas() -> Dict[str, Dict[str, Any]]:
    from src.tools.categories import _schemas_by_name
    return _schemas_by_name()


def tool_names() -> List[str]:
    from src.tools.types import TOOL_TAGS
    return sorted(set(TOOL_TAGS) | set(_schemas()))


def settings_keys() -> List[str]:
    from src.settings import sections as ss
    from src.settings.store import DEFAULT_SETTINGS
    return [k for k in DEFAULT_SETTINGS if ss.section_of(k)]


def builtin_actions() -> List[str]:
    from src.automations.builtin_actions import BUILTIN_ACTION_INFO
    return list(BUILTIN_ACTION_INFO)


def wizard_ids() -> List[str]:
    from src.settings import wizards
    return [w["id"] for w in wizards.definitions()]


def _env_notes_module():
    from src.constants import BASE_DIR
    path = os.path.join(BASE_DIR, "scripts", "dev", "generate_env_reference.py")
    spec = importlib.util.spec_from_file_location("_outis_env_reference", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@lru_cache(maxsize=1)
def env_notes() -> Tuple[Tuple[str, str, str], ...]:
    """(name, area, note) per user-facing env var, area order."""
    try:
        mod = _env_notes_module()
    except Exception as exc:
        logger.warning("Env var notes unavailable: %s", exc)
        return ()
    order = {a: i for i, a in enumerate(mod.AREA_ORDER)}
    rows = [(name, area, note) for name, (area, audience, note) in mod.VARIABLE_NOTES.items()
            if audience == mod.USER]
    return tuple(sorted(rows, key=lambda r: (order.get(r[1], 99), r[0])))


def inventory() -> Dict[str, List[str]]:
    """Every item manual must cover, per kind."""
    slash = [name for name, d in slash_commands().items() if not is_easter_egg(d or {})]
    return {"tools": tool_names(), "settings": settings_keys(), "slash": slash,
            "actions": builtin_actions(), "wizards": wizard_ids(),
            "shortcuts": list(default_keybinds())}


# ── coverage map (resources/manual/coverage.json) ─────────────────────────

@lru_cache(maxsize=1)
def coverage() -> Dict[str, Any]:
    from src.constants import MANUAL_COVERAGE_FILE
    try:
        with open(MANUAL_COVERAGE_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        logger.warning("Manual coverage map unreadable: %s", exc)
        return {"areas": []}


def areas() -> List[Dict[str, Any]]:
    return list(coverage().get("areas") or [])


def matches(item: str, pattern: str) -> bool:
    return item == pattern or ("*" in pattern and fnmatch.fnmatchcase(item, pattern))


def area_of(kind: str, item: str) -> Optional[Dict[str, Any]]:
    """First area claiming ``item``."""
    for area in areas():
        if any(matches(item, p) for p in area.get(kind) or ()):
            return area
    return None


def uncovered() -> Dict[str, List[str]]:
    """Unclaimed items per kind."""
    inv = inventory()
    return {kind: [i for i in inv[kind] if area_of(kind, i) is None] for kind in KINDS}


def stale_claims() -> List[str]:
    """Coverage entries matching nothing (renamed/removed)."""
    inv = inventory()
    out = []
    for area in areas():
        for kind in KINDS:
            for pattern in area.get(kind) or ():
                if not any(matches(i, pattern) for i in inv[kind]):
                    out.append(f"{area.get('id')}: {kind} '{pattern}'")
    return out


def page_link(page: str, heading: str = "") -> str:
    from src.constants import VAULT_MANUAL_FOLDER
    return f"[[{VAULT_MANUAL_FOLDER}/{page}{'#' + heading if heading else ''}]]"


def _area_link(kind: str, item: str) -> str:
    area = area_of(kind, item)
    return f" Area: {page_link(area['page'])}." if area else ""


# ── page renderers: (title, summary, body) ────────────────────────────────

_BARE_WIKI = re.compile(r"(`[^`]*`)|(!?\[\[[^\[\]\n]+\]\])")


def _code_wiki_syntax(s: str) -> str:
    return _BARE_WIKI.sub(lambda m: m.group(1) or f"`{m.group(2)}`", s)


def _one_line(text: Any, limit: int = 0) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if limit and len(s) > limit:
        from core.text_clip import clip
        s = clip(s, limit)
    return _code_wiki_syntax(outis_text(s))


def _label_names() -> Dict[str, str]:
    from src.trust.safety_labels import SAFETY_LABELS
    return {i: label for i, label, _d in SAFETY_LABELS}


def render_tools() -> Tuple[str, str]:
    from src.tools.categories import CATEGORIES, category_of, display_name
    from src.trust.safety_labels import SAFETY_LABELS, tool_safety
    schemas = _schemas()
    names = _label_names()
    by_cat: Dict[str, List[str]] = {}
    for tool in tool_names():
        by_cat.setdefault(category_of(tool), []).append(tool)
    lines = ["# Tools", "",
             "Every agent tool: what it does, its actions, safety labels (what it can do), danger level. "
             "Generated from the tool schemas. Settings > Agent Tools turns tools on/off, also by label. "
             "Labels describe; approvals decide (see " + page_link("Safety and approvals") + ").", "",
             "Labels: " + "; ".join(f"{label} = {desc}" for _i, label, desc in SAFETY_LABELS) + ".", ""]
    cats = [(cid, label) for cid, label, _d in CATEGORIES] + [("other", "Other")]
    for cid, label in cats:
        tools = by_cat.get(cid)
        if not tools:
            continue
        lines += [f"## {label}", ""]
        for tool in tools:
            fn = schemas.get(tool) or {}
            safety = tool_safety(tool)
            lines += [f"### {tool}", ""]
            lines.append(f"{display_name(tool)}. {_one_line(fn.get('description')) or 'No schema (internal).'}")
            lines.append(f"Labels: {', '.join(names.get(i, i) for i in safety['labels'])}. "
                         f"Danger: {safety['danger']} ({_one_line(safety['reason'])}).{_area_link('tools', tool)}")
            props = ((fn.get("parameters") or {}).get("properties") or {})
            params = [p for p in props if p != "action"]
            if params:
                lines.append("Params: " + ", ".join(f"`{p}`" for p in params) + ".")
            for a in safety.get("actions") or []:
                lines.append(f"- `{a['action']}`: {', '.join(names.get(i, i) for i in a['labels'])}; {a['danger']}")
            lines.append("")
    return "Every agent tool with actions and safety labels.", "\n".join(lines)


def _default_text(key: str, value: Any) -> str:
    from src.settings import sections as ss
    if ss.is_secret(key):
        return "secret (empty)"
    if isinstance(value, str) and (len(value) > 80 or "\n" in value):
        return "long text"
    try:
        shown = json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        shown = str(value)
    return _one_line(shown, 80)


def render_settings() -> Tuple[str, str]:
    from src.settings import sections as ss
    from src.settings.store import DEFAULT_SETTINGS
    lines = ["# Settings", "",
             "Every setting with a default, by Settings section: key, label, default. "
             "Generated from the settings sections. Each section has Reset (secrets and the operating "
             "prompt are never reset). The agent changes settings with `manage_settings` (admin).", ""]
    pages = ss.panel_labels()
    for section_id, label, tab, _patterns in ss.SECTIONS:
        keys = ss.section_keys(section_id)
        if not keys:
            continue
        page = pages.get(tab) or tab
        lines += [f"## {label}", "", f"Settings page: Settings > {page} (manage_settings tab `{tab}`).", ""]
        for key in keys:
            lines.append(f"- `{key}`: {_one_line(ss.label_of(key))}. Default: {_default_text(key, DEFAULT_SETTINGS[key])}."
                         + _area_link("settings", key))
        lines.append("")
    if ss.INLINE_DEFAULT_KEYS:
        lines += ["## Without a default", ""]
        for key, why in ss.INLINE_DEFAULT_KEYS.items():
            lines.append(f"- `{key}`: {_one_line(why)}.")
        lines.append("")
    return "Every setting: key, label, default, section.", "\n".join(lines)


def _usage(name: str, defn: Dict[str, Any]) -> str:
    return _one_line(defn.get("usage") or f"/{name}")


def render_slash() -> Tuple[str, str]:
    cmds = slash_commands()
    by_cat: Dict[str, List[str]] = {}
    for name, d in cmds.items():
        d = d or {}
        cat = "Extras" if is_easter_egg(d) else (d.get("category") or "Other")
        by_cat.setdefault(cat, []).append(name)
    order = ["Getting started", "Chats", "Agent", "Tools", "Productivity", "Memory", "Skills", "Settings",
             "Tours", "Utility", "Quick toggles", "RAG"]
    cats = [c for c in order if c in by_cat] + sorted(c for c in by_cat if c not in order and c != "Extras")
    if "Extras" in by_cat:
        cats.append("Extras")
    lines = ["# Slash commands", "",
             "Type `/` in the message box. `/help` lists the visible ones; `/<command> --help` shows usage. "
             "Generated from the command table. Hidden = works but not in /help.", ""]
    for cat in cats:
        lines += [f"## {cat}", ""]
        for name in by_cat[cat]:
            d = cmds[name] or {}
            alias = [a for a in (d.get("alias") or []) if isinstance(a, str)]
            bits = [f"### /{name}", "", f"`{_usage(name, d)}`" + (f": {_one_line(d.get('help'))}" if d.get("help") else "")]
            extra = []
            if alias:
                extra.append("Aliases: " + ", ".join(f"/{a}" for a in alias) + ".")
            if d.get("hidden"):
                extra.append("Hidden.")
            if not is_easter_egg(d):
                link = _area_link("slash", name).strip()
                if link:
                    extra.append(link)
            if extra:
                bits.append(" ".join(extra))
            for sub, sd in (d.get("subs") or {}).items():
                if sub.startswith("_") or not isinstance(sd, dict):
                    continue
                sub_alias = [a for a in (sd.get("alias") or []) if isinstance(a, str)]
                bits.append(f"- `{_one_line(sd.get('usage') or f'/{name} {sub}')}`: {_one_line(sd.get('help'))}"
                            + (f" (also {', '.join(sub_alias)})" if sub_alias else ""))
            lines += bits + [""]
    return "Every slash command with usage and aliases.", "\n".join(lines)


def _schedule_text(d: Dict[str, Any]) -> str:
    if d.get("trigger_type") == "event":
        return f"after every {d.get('trigger_count') or 1} × {d.get('trigger_event')}"
    if d.get("schedule") == "cron":
        return f"cron `{d.get('cron_expression')}`"
    if d.get("schedule") == "daily":
        return f"daily {d.get('scheduled_time')}"
    return "on demand"


def render_actions() -> Tuple[str, str]:
    from src.automations.builtin_actions import BUILTIN_ACTION_INFO, MODEL_ACTIONS
    from src.automations.scheduler import HOUSEKEEPING_DEFAULTS
    lines = ["# Automations built-ins", "",
             "Built-in actions an automation can run (automation type Action). Agent = calls a model; Script = no model. "
             "Seeded = a built-in automation every owner gets (name, schedule; paused ones ship off). "
             "Generated from the action table.", ""]
    lines += ["## Actions", ""]
    for action, info in BUILTIN_ACTION_INFO.items():
        kind = "Agent" if action in MODEL_ACTIONS else "Script"
        lines += [f"### {action}", "", f"{kind}. {_one_line(info)}.{_area_link('actions', action)}"]
        seed = HOUSEKEEPING_DEFAULTS.get(action)
        if seed:
            when = _schedule_text(seed)
            flags = []
            if seed.get("ship_paused"):
                flags.append("ships paused")
            if seed.get("seed_if"):
                flags.append(f"only when {seed['seed_if']} applies")
            lines.append(f"Seeded: \"{_one_line(seed.get('name'))}\", {when}" + (f" ({', '.join(flags)})" if flags else "") + ".")
        from src.automations.builtin_actions import merged_options
        from src.automations.category import default_category
        lines.append(f"Category: {default_category('action', action)}.")
        for opt in merged_options(action):
            lines.append(f"- Option `{opt['key']}` {opt['label']}: {_one_line(opt['help'])}.")
        lines.append("")
    return "Every built-in automation action and the seeded built-in automations.", "\n".join(lines)


def render_wizards() -> Tuple[str, str]:
    from src.automations import starters as automation_starters
    from src.settings import wizards
    lines = ["# Wizards", "",
             "Step-by-step flows. Start: `/wizard <id>` (or `/wizard` for the picker), or the Set up... / New "
             "buttons of each area. Set up = connect something once; Create = make something new. Dialog = a "
             "step-by-step dialog; chat = a guided chat with the assistant. Hide or preset them in Settings > "
             "Set up (Wizards card). Generated from the wizard definitions and the automation starter catalogue.", "",
             "## Wizards", ""]
    kinds = {"setup": "Set up", "create": "Create"}
    _RUNS_IN = {"modal": "dialog"}
    for w in wizards.definitions():
        steps = " > ".join(_one_line(s.get("label") or s.get("id")) for s in w.get("steps") or [])
        lines += [f"### {w['id']}", "",
                  f"{_one_line(w.get('title'))}: {_one_line(w.get('description'))} Kind: "
                  f"{kinds.get(w.get('kind'), w.get('kind'))}. Runs in: {_RUNS_IN.get(w.get('runs_in'), w.get('runs_in'))}. "
                  f"Steps: {steps}.{_area_link('wizards', w['id'])}", ""]
    cat = automation_starters.catalogue()
    titles = {c.get("id"): c.get("title") for c in cat.get("categories") or []}
    lines += ["## Automation starters", "",
              "Starting points in Automations > New and the automation wizard's first step; each asks only "
              "what is missing.", ""]
    by_cat: Dict[str, List[Dict[str, Any]]] = {}
    for s in cat.get("starters") or []:
        by_cat.setdefault(s.get("category") or "other", []).append(s)
    for cid, items in by_cat.items():
        lines += [f"### {_one_line(titles.get(cid) or cid)} starters", ""]
        for s in items:
            lines.append(f"- `{s.get('id')}` {_one_line(s.get('title'))}: {_one_line(s.get('description'))}")
        lines.append("")
    return "Every wizard and automation starter.", "\n".join(lines)


def _combo(combo: str) -> str:
    if not combo:
        return "unbound"
    return "+".join(p.capitalize() if len(p) > 1 else p.upper() for p in combo.split("+"))


def render_shortcuts() -> Tuple[str, str]:
    lines = ["# Shortcuts", "",
             "Keyboard shortcuts and their defaults. Change them in Settings > Shortcuts (per user: preference `keybinds`); "
             "Ctrl = Cmd on a Mac. Generated from the shortcut defaults.", "", "## Defaults", ""]
    for action, combo in default_keybinds().items():
        lines.append(f"- `{action}`: {_combo(combo)}.{_area_link('shortcuts', action)}")
    lines.append("")
    return "Every keyboard shortcut and its default.", "\n".join(lines)


def render_env() -> Tuple[str, str]:
    lines = ["# Env vars", "",
             "Environment switches for the server (set in the container / service environment, then restart). "
             "User-facing ones only. Generated from the configuration notes.", ""]
    area = None
    for name, a, note in env_notes():
        if a != area:
            area = a
            lines += ["", f"## {a}", ""]
        lines.append(f"- `{name}`: {_one_line(note)}")
    lines.append("")
    return "Every user-facing environment switch.", "\n".join(lines)


REFERENCE_PAGES: Tuple[Tuple[str, Callable[[], Tuple[str, str]], Optional[str]], ...] = (
    ("Tools", render_tools, "tools"),
    ("Settings", render_settings, "settings"),
    ("Slash commands", render_slash, "slash"),
    ("Automations built-ins", render_actions, "actions"),
    ("Wizards", render_wizards, "wizards"),
    ("Shortcuts", render_shortcuts, "shortcuts"),
    ("Env vars", render_env, None),
)


def build_reference() -> Dict[str, Dict[str, Any]]:
    """{"Reference/<Title>.md": {...}}; failing page logged and skipped."""
    from src.constants import MANUAL_REFERENCE_FOLDER
    out: Dict[str, Dict[str, Any]] = {}
    for title, render, kind in REFERENCE_PAGES:
        try:
            summary, body = render()
        except Exception as exc:
            logger.warning("Manual reference page %s failed: %s", title, exc)
            continue
        out[f"{MANUAL_REFERENCE_FOLDER}/{title}.md"] = {"title": title, "summary": summary,
                                                         "body": outis_text(body), "kind": kind}
    return out
