"""code-checked rules (TellOnce, arXiv 2606.13174).

A rule line (Rules page, a project page's ``## Rules``, a ``## When using <tool>`` / ``## In <Folder>/`` section)
compiles once, when saved or changed (Utility model, tool schemas given), to one form:

- ``check``: a declarative predicate over a tool call, evaluated here by code before the call runs;
- ``llm_check``: a question the approval reviewer answers for matching calls;
- ``guidance``: no check (the always-on text only);
- ``inactive``: ambiguous; a Needs-you question card asks the user how to make it precise.

Stored per line key in ``RULE_CHECKS_FILE``; the gate reads only that store, never the rule's wording.
Preferences are never compiled or enforced.

Predicate (``spec``): ``{tool, actions?, when?, require?, unless?}``; each condition
``{arg?, op, value?, not?}`` with ``op`` in ``RULE_CHECK_OPS``. A call breaks the rule when its tool (and action)
match, every ``when`` holds, no ``unless`` holds, and ``require`` is empty (forbidden outright) or not all of it
holds.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import posixpath
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src import constants as C

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_CACHE: Dict[str, Any] = {"mtime": None, "data": None}
_PENDING: Dict[str, float] = {}
_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_EMAIL = re.compile(r"[^@\s<>,;\"']+@([A-Za-z0-9.-]+)")
_CLOCK = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_NESTED = re.compile(r"\([^()]*[+*}][^()]*\)\s*[+*{]")
_ARG_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


class RuleCheckError(ValueError):
    """Refused (no such rule, bad input); ``status`` for routes."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def enabled() -> bool:
    try:
        from src.settings.read import setting
        return setting("rule_checks") is not False
    except Exception:
        return True


# ── store ─────────────────────────────────────────────────────────────────

def _path() -> str:
    return C.RULE_CHECKS_FILE


def _owner_key(owner: Any) -> str:
    return str(owner or "")


def _load() -> Dict[str, Any]:
    path = _path()
    try:
        mtime = os.stat(path).st_mtime_ns
    except OSError:
        return {"owners": {}}
    with _LOCK:
        if _CACHE["mtime"] == (path, mtime) and _CACHE["data"] is not None:
            return _CACHE["data"]
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict) or not isinstance(data.get("owners"), dict):
            data = {"owners": {}}
        _CACHE.update(mtime=(path, mtime), data=data)
        return data


def _save(data: Dict[str, Any]) -> None:
    from core.atomic_io import atomic_write_json
    with _LOCK:
        atomic_write_json(_path(), data, ensure_ascii=False)
        _CACHE.update(mtime=None, data=None)


def records(owner: Any) -> Dict[str, Dict[str, Any]]:
    """{key: record} of ``owner`` (copy)."""
    got = (_load().get("owners") or {}).get(_owner_key(owner)) or {}
    return {k: dict(v) for k, v in got.items() if isinstance(v, dict)}


def _update(owner: Any, key: str, **fields) -> Optional[Dict[str, Any]]:
    with _LOCK:
        data = json.loads(json.dumps(_load()))
        rec = ((data.setdefault("owners", {})).setdefault(_owner_key(owner), {})).get(key)
        if rec is None:
            return None
        rec.update(fields)
        _save(data)
        return dict(rec)


# ── rule lines (vault.operators: structure only, never wording) ───────────

def rule_lines(owner: Any) -> List[Dict[str, Any]]:
    """Every rule line the gate may enforce (``vault.operators`` parse of the Rules page, then each project page;
    trusted text only, as the always-on message): {key, item, text, kind, scope, project_id, anchor, page, path}.
    Preferences (incl. on-request ones) and headings never."""
    from src.vault import library, operators, store as vs
    if not vs.enabled():
        return []
    out: List[Dict[str, Any]] = []
    for page, sc, _name, project in operators._pages(owner):
        text, _current = library.trusted_text(owner, page)
        if not text:
            continue
        scope = "project" if project else "global"
        for i in operators.items(page, scope, library._split(text)[1], project=project):
            if i["heading"] or i["kind"] != operators.RULE:
                continue
            anchor = ({"tool": i["target"]} if i["anchor"] == operators.TOOL
                      else {"folder": i["target"]} if i["anchor"] == operators.FOLDER else {})
            out.append({"key": i["id"], "item": i["id"], "text": operators._plain(i["text"]), "kind": "rule",
                        "scope": scope, "project_id": sc.split(":", 1)[1] if project else "", "anchor": anchor,
                        "page": page["id"], "path": page["path"]})
    return out


def _hook(event: str, *args: Any) -> Any:
    """First result of a core hook (src/app/core_hooks.py: tool schemas, families, a chat's project live above
    the vault), else None."""
    from core import hooks
    got = hooks.run(event, *args)
    return got[0] if got else None


def anchor_tools(target: str) -> List[str]:
    """Tools a ``When using <target>`` section covers: the tool, or a family's members."""
    families = _hook("rule_checks.families") or {}
    fam = families.get(target) or families.get(str(target or "").lower())
    return sorted(fam) if fam else [call_tool(target)]


# ── predicate language ────────────────────────────────────────────────────

def catalog() -> Dict[str, Dict[str, Any]]:
    """{tool: {"desc": one line, "args": {arg: enum values or None}}}: built-in tools and enabled MCP tools
    (``mcp__<server>__<tool>``; built-in email bare), hook ``rule_checks.catalog``."""
    return _hook("rule_checks.catalog") or {}


def _tool_args(tool: str) -> Dict[str, Optional[List[str]]]:
    return (catalog().get(tool) or {}).get("args") or {}


def index_text() -> str:
    """Every tool, one line each (pick step): ``name: description``."""
    return "\n".join(f"{n}: {(t or {}).get('desc') or ''}".rstrip(": ") for n, t in sorted(catalog().items()))


def catalog_text(tools: Iterable[str]) -> str:
    """Full argument lists of ``tools`` for the compile prompt: ``name: desc | arg, arg (a|b)``."""
    cat = catalog()
    lines = []
    for name in sorted({t for t in tools if t in cat}):
        parts = [f"{arg} ({'|'.join(enum)})" if enum else arg for arg, enum in (cat[name].get("args") or {}).items()]
        desc = cat[name].get("desc") or ""
        lines.append(f"{name}: {desc + ' | ' if desc else ''}args: {', '.join(parts) or '(none)'}")
    return "\n".join(lines)


def call_tool(tool_name: Any) -> str:
    """Rule-check name of a call's tool: ``mcp__email__<tool>`` (built-in email) -> ``<tool>``; others as is."""
    tool = str(tool_name or "").strip()
    return tool[len("mcp__email__"):] if tool.startswith("mcp__email__") else tool


def _values(args: Dict[str, Any], name: str) -> List[str]:
    v = args.get(name)
    if v is None:
        return []
    items = v if isinstance(v, list) else [v]
    out = []
    for x in items:
        if isinstance(x, bool):
            out.append("true" if x else "false")
        elif isinstance(x, (dict, list)):
            out.append(json.dumps(x, ensure_ascii=False, sort_keys=True))
        else:
            out.append(str(x))
    return [s[:C.RULE_CHECK_ARG_CHARS] for s in out]


def _norm_path(p: str) -> str:
    p = str(p or "").replace("\\", "/").strip()
    norm = posixpath.normpath(p) if p else ""
    return "" if norm == "." else norm


def _under(path: str, prefix: str) -> bool:
    path, prefix = _norm_path(path), _norm_path(prefix).rstrip("/")
    if not prefix:
        return True
    return path == prefix or path.startswith(prefix + "/")


def _domain_hit(domain: str, pattern: str) -> bool:
    domain, pattern = domain.lower().rstrip("."), pattern.lower().strip().lstrip("@")
    if pattern.startswith("*@"):
        pattern = pattern[2:]
    if pattern.startswith("*."):
        base = pattern[2:]
        return domain.endswith("." + base)
    return domain == pattern or domain.endswith("." + pattern)


def _minutes(clock: str) -> int:
    m = _CLOCK.match(str(clock or "").strip())
    return int(m.group(1)) * 60 + int(m.group(2)) if m else -1


def _now_local(now: Optional[datetime]) -> datetime:
    from src.settings.user_time import user_timezone
    tz = user_timezone()
    if now is None:
        return datetime.now(timezone.utc).astimezone(tz)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(tz)


def _time_holds(value: Dict[str, Any], now: Optional[datetime]) -> bool:
    local = _now_local(now)
    days = [str(d).lower()[:3] for d in (value.get("days") or [])]
    start, end = _minutes(value.get("start", "")), _minutes(value.get("end", ""))
    minute = local.hour * 60 + local.minute
    day = _DAYS[local.weekday()]
    if start < 0 or end < 0:
        in_window = True
        window_day = day
    elif start <= end:
        in_window = start <= minute < end
        window_day = day
    else:
        in_window = minute >= start or minute < end
        window_day = day if minute >= start else _DAYS[(local.weekday() - 1) % 7]
    return in_window and (not days or window_day in days)


def _cond_holds(cond: Dict[str, Any], args: Dict[str, Any], now: Optional[datetime]) -> bool:
    op = cond.get("op")
    if op == "time":
        hit = _time_holds(cond.get("value") or {}, now)
    else:
        vals = _values(args, str(cond.get("arg") or ""))
        want = cond.get("value")
        if op == "exists":
            hit = any(v.strip() for v in vals)
        elif op == "equals":
            hit = any(v.strip().casefold() == str(want).strip().casefold() for v in vals)
        elif op == "in":
            opts = {str(w).strip().casefold() for w in (want or [])}
            hit = any(v.strip().casefold() in opts for v in vals)
        elif op == "regex":
            try:
                rx = re.compile(str(want))
            except re.error:
                return False
            hit = any(rx.search(v) for v in vals)
        elif op == "domain":
            pats = [str(w) for w in (want or [])]
            domains = [d for v in vals for d in _EMAIL.findall(v)]
            hit = any(_domain_hit(d, p) for d in domains for p in pats)
        elif op == "prefix":
            pats = want if isinstance(want, list) else [want]
            hit = any(_under(v, str(p)) for v in vals for p in pats if str(p or "").strip())
        else:
            return False
    return not hit if cond.get("not") else hit


def _matches_call(spec: Dict[str, Any], tool: str, args: Dict[str, Any]) -> bool:
    if call_tool(tool) != spec.get("tool"):
        return False
    actions = spec.get("actions") or []
    if actions:
        action = str(args.get("action") or "").strip().lower()
        if action not in {str(a).lower() for a in actions}:
            return False
    return True


def applies(spec: Dict[str, Any], tool: str, args: Dict[str, Any], now: Optional[datetime] = None) -> bool:
    """Call is one the rule speaks about: tool / action, every ``when``, no ``unless``."""
    if not _matches_call(spec, tool, args):
        return False
    if not all(_cond_holds(c, args, now) for c in spec.get("when") or []):
        return False
    return not any(_cond_holds(c, args, now) for c in spec.get("unless") or [])


def violates(spec: Dict[str, Any], tool: str, args: Dict[str, Any], now: Optional[datetime] = None) -> bool:
    """Call breaks the rule (see module doc)."""
    if not applies(spec, tool, args, now):
        return False
    require = spec.get("require") or []
    return not require or not all(_cond_holds(c, args, now) for c in require)


# ── validation (compile output -> stored spec) ────────────────────────────

def _clean_cond(raw: Any, tool_args: Dict[str, Optional[List[str]]]) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuleCheckError("a condition is not an object")
    op = str(raw.get("op") or "").strip().lower()
    if op not in C.RULE_CHECK_OPS:
        raise RuleCheckError(f"unknown condition op {op!r}")
    out: Dict[str, Any] = {"op": op}
    if raw.get("not"):
        out["not"] = True
    if op == "time":
        val = raw.get("value") if isinstance(raw.get("value"), dict) else {
            k: raw.get(k) for k in ("start", "end", "days") if raw.get(k) is not None}
        start, end = str(val.get("start") or ""), str(val.get("end") or "")
        days = [str(d).lower()[:3] for d in (val.get("days") or [])]
        if (start or end) and (_minutes(start) < 0 or _minutes(end) < 0):
            raise RuleCheckError("time window needs HH:MM start and end")
        if any(d not in _DAYS for d in days) or not (start or days):
            raise RuleCheckError("time window needs start/end or days")
        out["value"] = {k: v for k, v in (("start", start), ("end", end), ("days", days)) if v}
        return out
    arg = str(raw.get("arg") or "").strip()
    if not _ARG_NAME.match(arg) or arg not in tool_args:
        raise RuleCheckError(f"unknown argument {arg!r}")
    out["arg"] = arg
    value = raw.get("value")
    if op == "exists":
        return out
    if op in ("in", "domain") or (op == "prefix" and isinstance(value, list)):
        vals = value if isinstance(value, list) else [value]
        vals = [str(v).strip() for v in vals if str(v or "").strip()][:C.RULE_CHECK_VALUES_MAX]
        if not vals:
            raise RuleCheckError(f"{op} on {arg} needs values")
        enum = tool_args.get(arg)
        if op == "in" and enum and any(v.lower() not in {e.lower() for e in enum} for v in vals):
            raise RuleCheckError(f"{arg} value not in its schema")
        out["value"] = vals
        return out
    text = str(value if value is not None else "").strip()
    if not text:
        raise RuleCheckError(f"{op} on {arg} needs a value")
    if op == "regex":
        if len(text) > C.RULE_CHECK_REGEX_MAX or _NESTED.search(text):
            raise RuleCheckError("regex too long or with nested repeats")
        try:
            re.compile(text)
        except re.error as exc:
            raise RuleCheckError(f"bad regex: {exc}")
    enum = tool_args.get(arg)
    if op == "equals" and enum and text.lower() not in {e.lower() for e in enum}:
        raise RuleCheckError(f"{arg} value not in its schema")
    out["value"] = text
    return out


def clean_spec(raw: Any, *, anchor_tool: str = "", need_require: bool = False) -> Dict[str, Any]:
    """Validated predicate; RuleCheckError names the first bad part (unknown tool / argument / op)."""
    if not isinstance(raw, dict):
        raise RuleCheckError("no predicate")
    cat = catalog()
    tool = call_tool(str(raw.get("tool") or "").strip())
    if tool not in cat:
        raise RuleCheckError(f"unknown tool {tool!r}")
    if anchor_tool and tool not in anchor_tools(anchor_tool):
        raise RuleCheckError(f"rule is for {anchor_tool}, check names {tool}")
    tool_args = cat[tool].get("args") or {}
    spec: Dict[str, Any] = {"tool": tool}
    actions = raw.get("actions") if isinstance(raw.get("actions"), list) else (
        [raw["action"]] if raw.get("action") else [])
    actions = [str(a).strip().lower() for a in actions if str(a or "").strip()]
    if actions:
        enum = tool_args.get("action")
        if "action" not in tool_args or (enum and any(a not in {e.lower() for e in enum} for a in actions)):
            raise RuleCheckError(f"unknown action for {tool}: {', '.join(actions)}")
        spec["actions"] = actions
    for part in ("when", "require", "unless"):
        conds = raw.get(part) or []
        if not isinstance(conds, list):
            raise RuleCheckError(f"{part} is not a list")
        if len(conds) > C.RULE_CHECK_CONDITIONS_MAX:
            raise RuleCheckError(f"too many {part} conditions")
        cleaned = [_clean_cond(c, tool_args) for c in conds]
        if cleaned:
            spec[part] = cleaned
    return spec


def _cases_agree(spec: Dict[str, Any], cases: Any) -> Optional[str]:
    """None when the compile's own example calls get the verdicts it said (≥1 breaking, ≥1 not); else why."""
    if not isinstance(cases, list) or not cases:
        return "no example calls"
    seen = set()
    for case in cases[:C.RULE_CHECK_CASES_MAX]:
        if not isinstance(case, dict) or not isinstance(case.get("args"), dict):
            return "an example call has no args"
        now = None
        at = str(case.get("at") or "").strip()
        if at:
            mins = _minutes(at[-5:]) if len(at) >= 5 else -1
            if mins < 0:
                return f"example time {at!r} is not HH:MM"
            local = _now_local(None)
            day = str(case.get("day") or "").lower()[:3]
            shift = (_DAYS.index(day) - local.weekday()) % 7 if day in _DAYS else 0
            from datetime import timedelta
            local = (local + timedelta(days=shift)).replace(hour=mins // 60, minute=mins % 60, second=0, microsecond=0)
            now = local
        want = bool(case.get("violates"))
        got = violates(spec, str(case.get("tool") or spec["tool"]), case["args"], now)
        if got != want:
            return f"its example {json.dumps(case['args'], ensure_ascii=False)[:120]} came out wrong"
        seen.add(want)
    return None if seen == {True, False} else "examples need one breaking and one allowed call"


def _cond_words(c: Dict[str, Any]) -> str:
    op, arg, v = c["op"], c.get("arg", ""), c.get("value")
    neg = bool(c.get("not"))
    if op == "time":
        bits = []
        if v.get("start"):
            bits.append(f"between {v['start']} and {v['end']}")
        if v.get("days"):
            bits.append("on " + ", ".join(d.capitalize() for d in v["days"]))
        text = " ".join(bits)
        return f"not {text}" if neg else text
    if op == "exists":
        return f"no {arg}" if neg else f"{arg} given"
    if op == "equals":
        return f"{arg} {'is not' if neg else 'is'} {v}"
    if op == "in":
        return f"{arg} {'not in' if neg else 'in'} {', '.join(v)}"
    if op == "regex":
        return f"{arg} {'does not match' if neg else 'matches'} /{v}/"
    if op == "domain":
        doms = " or ".join(x if x.startswith("*") else f"*@{x.lstrip('@')}" for x in v)
        return f"{arg} {'not ' if neg else ''}{doms}"
    if op == "prefix":
        vals = v if isinstance(v, list) else [v]
        return f"{arg} {'outside' if neg else 'under'} {' or '.join(vals)}"
    return op


def words(rec: Dict[str, Any]) -> str:
    """Compiled form in plain words (Memory window, Rules page, phone)."""
    form = rec.get("form") or "pending"
    spec = rec.get("spec") or {}
    if form in ("check", "llm_check") and spec:
        call = spec["tool"] + (f" {'/'.join(spec['actions'])}" if spec.get("actions") else "")
        when = [_cond_words(c) for c in spec.get("when") or []]
        unless = [_cond_words(c) for c in spec.get("unless") or []]
        require = [_cond_words(c) for c in spec.get("require") or []]
        tail = (f" when {', '.join(when)}" if when else "") + (f" unless {', '.join(unless)}" if unless else "")
        if form == "llm_check":
            return f"Reviewed: for {call}{tail}, the reviewer asks “{rec.get('question') or ''}”"
        if require:
            return f"Checked: {call}{tail} must have {', '.join(require)}"
        return f"Checked: blocks {call}{tail}"
    if form == "guidance":
        why = " (made guidance only by you)" if rec.get("by") == "user" else (
            f" ({rec['error']})" if rec.get("error") else "")
        return "Guidance only: not checked" + why
    if form == "inactive":
        return "Inactive: unclear, asked you how to make it precise"
    return "Not compiled yet" + (f" ({rec['error']})" if rec.get("error") else "")


# ── compile ───────────────────────────────────────────────────────────────

COMPILE_SYSTEM = (
    "You compile one standing rule of the user into a check an AI agent's tool calls are tested against "
    "before they run. Answer with one JSON object only, inside <result></result>.\n"
    "Forms:\n"
    "- check: the rule is about specific tool calls and code can decide it from the call's arguments (and the "
    "clock). Give \"check\": {\"tool\", \"actions\"?, \"when\"?, \"require\"?, \"unless\"?} and \"cases\". "
    "A call breaks the rule when tool/actions match, all `when` hold, no `unless` holds, and `require` is empty "
    "(the call is forbidden) or not all of `require` holds. Condition: {\"arg\", \"op\", \"value\", \"not\"?}; "
    "ops: equals (one value), in (list), regex (Python, short, no nested repeats), domain (list of e-mail "
    "domains like example.com or *.example.com; reads every address in the arg), prefix (path prefix; value or "
    "list), exists (arg given), time ({\"op\":\"time\",\"value\":{\"start\":\"22:00\",\"end\":\"07:00\","
    "\"days\":[\"sat\",\"sun\"]?}}, the user's local time; start>end spans midnight). Use only tools, argument "
    "names and action values from the list. \"cases\": 2-6 example calls {\"args\": {...}, \"at\"?: \"HH:MM\", "
    "\"day\"?: \"mon\", \"violates\": true|false}, at least one of each, that your check must get right.\n"
    "- llm_check: the rule is about specific tool calls but needs judgement (tone, content, intent). Give "
    "\"applies\": {\"tool\", \"actions\"?, \"when\"?, \"unless\"?} (which calls to look at) and \"question\": "
    "one short yes/no question a reviewer answers about the call (yes = it follows the rule).\n"
    "- guidance: the rule is clear but is about how the agent writes, thinks or answers, not a tool call; or "
    "no tool in the list fits.\n"
    "- inactive: the rule is ambiguous (what it covers or what it forbids is unclear). Give \"ask\": one short "
    "question to the user that would make it precise.\n"
    "Never weaken a rule to make it checkable. Prefer guidance to a check that would block calls the rule does "
    "not speak about.\n"
    "Output: {\"form\": \"check\"|\"llm_check\"|\"guidance\"|\"inactive\", ...}"
)


def _rule_head(line: Dict[str, Any], note: str) -> List[str]:
    anchor = line.get("anchor") or {}
    where = "every chat"
    if line.get("scope") == "project":
        where = "chats of one project"
    if anchor.get("tool"):
        where += f"; only calls of the tool {anchor['tool']}"
    if anchor.get("folder"):
        where += f"; only wiki pages in the folder {anchor['folder']}/"
    lines = [f"Rule: {line.get('text') or ''}", f"Applies in: {where}"]
    if note:
        lines.append(f"The user said, to make it precise: {note}")
    return lines


PICK_SYSTEM = (
    "A standing rule of the user may be about some of the AI agent's tool calls. From the tool list, name the "
    "tools (at most 4) whose calls the rule speaks about; none when it is about how the agent writes, thinks or "
    "answers. Answer with one JSON object only, inside <result></result>: {\"tools\": [\"name\", ...]}.")


def pick_prompt(line: Dict[str, Any], note: str = "") -> str:
    return "\n".join(_rule_head(line, note) + ["", "Tools (name: what it does):", index_text()])


def parse_pick(reply: str) -> List[str]:
    """Tool names from the pick step that exist (at most 4, in order)."""
    from src.models.reply_json import reply_json
    data = reply_json(reply, kind=dict, keys=("tools",), result_tag="result", tag_required=False)
    names = data.get("tools") if isinstance(data, dict) else None
    cat = catalog()
    out: List[str] = []
    for n in names if isinstance(names, list) else []:
        n = call_tool(n)
        if n in cat and n not in out:
            out.append(n)
    return out[:4]


def compile_tools(line: Dict[str, Any]) -> Optional[List[str]]:
    """Tools whose full schemas the compile gets without a pick step: an anchored rule's own tools; None = pick."""
    anchor = line.get("anchor") or {}
    if not anchor.get("tool"):
        return None
    return [t for t in anchor_tools(anchor["tool"]) if t in catalog()]


def compile_prompt(line: Dict[str, Any], note: str = "", tools: Iterable[str] = ()) -> str:
    """Rule + full argument lists of ``tools`` (anchor's tools, or the pick step's)."""
    shown = catalog_text(tools)
    return "\n".join(_rule_head(line, note) + [
        "", "Tools (name: what it does | arguments; (a|b) = allowed values):",
        shown or "(no tool fits this rule: answer guidance or inactive)"])


def parse_compile(reply: str, line: Dict[str, Any]) -> Dict[str, Any]:
    """Model reply -> record fields {form, spec?, question?, ask?, error?}. Anything invalid -> guidance with the
    reason (an unknown tool / argument / action never goes live)."""
    from src.models.reply_json import reply_json
    data = reply_json(reply, kind=dict, keys=("form",), result_tag="result", tag_required=False)
    if not isinstance(data, dict):
        return {"form": "guidance", "error": "compile answer unreadable"}
    form = str(data.get("form") or "").strip().lower()
    anchor_tool = (line.get("anchor") or {}).get("tool") or ""
    try:
        if form == "check":
            spec = clean_spec(data.get("check"), anchor_tool=anchor_tool)
            why = _cases_agree(spec, data.get("cases"))
            if why:
                return {"form": "guidance", "error": f"check rejected: {why}"}
            return {"form": "check", "spec": spec}
        if form == "llm_check":
            spec = clean_spec(data.get("applies"), anchor_tool=anchor_tool)
            spec.pop("require", None)
            question = " ".join(str(data.get("question") or "").split())[:C.RULE_CHECK_TEXT_CHARS]
            if not question:
                return {"form": "guidance", "error": "check rejected: no question"}
            return {"form": "llm_check", "spec": spec, "question": question}
    except RuleCheckError as exc:
        return {"form": "guidance", "error": f"check rejected: {exc}"}
    if form == "inactive":
        ask = " ".join(str(data.get("ask") or "").split())[:C.RULE_CHECK_TEXT_CHARS]
        return {"form": "inactive", "ask": ask or "What exactly should this rule allow or forbid?"}
    if form == "guidance":
        return {"form": "guidance"}
    return {"form": "guidance", "error": f"unknown form {form!r}"}


async def _model_call(owner: Any, prompt: str, system: str = COMPILE_SYSTEM) -> str:
    from src.models.side_call import role_call
    call = role_call("utility", owner, background=True, timeout=C.RULE_CHECK_COMPILE_TIMEOUT)
    return await call([{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                      C.RULE_CHECK_COMPILE_MAX_TOKENS)


async def compile_rule(owner: Any, key: str, *, call=None) -> Dict[str, Any]:
    """Compile one stored rule now (model call) -> record. Inactive opens a question card."""
    rec = records(owner).get(key)
    if rec is None:
        raise RuleCheckError("No such rule.", 404)
    call = call or _model_call
    note = rec.get("note") or ""
    try:
        tools = compile_tools(rec)
        if tools is None:
            tools = parse_pick(await call(owner, pick_prompt(rec, note), PICK_SYSTEM))
        reply = await call(owner, compile_prompt(rec, note, tools))
        fields = parse_compile(reply, rec)
    except Exception as exc:
        logger.info("rule %s not compiled: %s", key, exc)
        fields = {"form": "pending", "error": str(exc)[:200] or "compile failed"}
    fields = {"spec": None, "question": "", "ask": "", "error": "", **fields,
              "compiled_at": time.time(), "by": "model", "compiled_text": rec.get("text")}
    if records(owner).get(key, {}).get("text") != rec.get("text"):
        return records(owner).get(key) or rec
    out = _update(owner, key, **fields) or {**rec, **fields}
    if out.get("form") == "inactive":
        out = _ask(owner, key, out) or out
    else:
        _close_question(out)
    return out


# ── sync (page saved -> records) ──────────────────────────────────────────

def _needs_compile(rec: Dict[str, Any]) -> bool:
    if rec.get("by") == "user" and rec.get("compiled_text") == rec.get("text"):
        return False
    return rec.get("form") in (None, "pending") or rec.get("compiled_text") != rec.get("text")


def sync(owner: Any) -> List[str]:
    """Records follow the rule lines (new -> pending, changed scope / anchor -> pending, gone -> dropped);
    returns the keys to compile."""
    lines = rule_lines(owner)
    with _LOCK:
        data = json.loads(json.dumps(_load()))
        known = _owner_key(owner) in data.setdefault("owners", {})
        mine = data["owners"].setdefault(_owner_key(owner), {})
        before = json.dumps(mine, sort_keys=True)
        keep: Dict[str, Dict[str, Any]] = {}
        todo: List[str] = []
        for line in lines:
            rec = mine.get(line["key"])
            where = {k: line[k] for k in ("scope", "project_id", "anchor")}
            if rec is None or any(rec.get(k) != v for k, v in where.items()):
                rec = {**line, "form": "pending", "spec": None, "question": "", "ask": "", "error": "",
                       "by": "", "note": (rec or {}).get("note", ""), "question_id": (rec or {}).get("question_id", "")}
            else:
                rec.update({k: line[k] for k in ("text", "page", "path", "item")})
            keep[line["key"]] = rec
            if _needs_compile(rec):
                todo.append(line["key"])
        gone = [r for k, r in mine.items() if k not in keep]
        if not known or json.dumps(keep, sort_keys=True) != before:
            data["owners"][_owner_key(owner)] = keep
            _save(data)
    for rec in gone:
        _close_question(rec)
    return todo


async def sync_and_compile(owner: Any, *, call=None) -> List[Dict[str, Any]]:
    out = []
    for key in sync(owner):
        try:
            out.append(await compile_rule(owner, key, call=call))
        except RuleCheckError:
            continue
    return out


def _has_model(owner: Any) -> bool:
    try:
        from src.models.endpoints import resolve_endpoint
        url, model, _h = resolve_endpoint("utility", owner=owner or None)
        return bool(url and model)
    except Exception:
        return False


def page_changed(owner: Any, rel: str) -> None:
    """Index hook: a Rules / project page changed -> sync, then compile in the background (debounced)."""
    if not enabled():
        return
    try:
        from src.vault import library
        if library.special_kind(owner, rel) not in (library.RULES, library.PROJECT):
            return
    except Exception:
        return
    key = _owner_key(owner)
    with _LOCK:
        if key in _PENDING:
            return
        _PENDING[key] = time.time()

    async def run() -> None:
        try:
            await asyncio.sleep(C.RULE_CHECK_SYNC_DELAY)
        finally:
            with _LOCK:
                _PENDING.pop(key, None)
        if _has_model(owner):
            await sync_and_compile(owner)
        else:
            sync(owner)

    from core.off_loop import home_loop, spawn
    try:
        asyncio.get_running_loop()
        spawn(run(), name="rule-checks-sync")
        return
    except RuntimeError:
        pass
    loop = home_loop()
    if loop is not None:
        asyncio.run_coroutine_threadsafe(run(), loop)
    else:
        with _LOCK:
            _PENDING.pop(key, None)


# ── user actions ──────────────────────────────────────────────────────────

def make_guidance(owner: Any, key: str) -> Dict[str, Any]:
    rec = _update(owner, key, form="guidance", spec=None, question="", ask="", error="", by="user",
                  compiled_text=(records(owner).get(key) or {}).get("text"), compiled_at=time.time())
    if rec is None:
        raise RuleCheckError("No such rule.", 404)
    _close_question(rec)
    return rec


def view(rec: Dict[str, Any]) -> Dict[str, Any]:
    """Public shape (web, Android)."""
    return {"key": rec.get("key"), "item": rec.get("item"), "text": rec.get("text"), "scope": rec.get("scope"),
            "project_id": rec.get("project_id") or "", "anchor": rec.get("anchor") or {}, "path": rec.get("path"),
            "form": rec.get("form") or "pending", "words": words(rec), "by": rec.get("by") or "",
            "error": rec.get("error") or "", "question_id": rec.get("question_id") or "",
            "compiled_at": rec.get("compiled_at")}


def listing(owner: Any, *, refresh: bool = True) -> List[Dict[str, Any]]:
    if refresh:
        try:
            sync(owner)
        except Exception:
            logger.debug("rule checks: sync before listing failed", exc_info=True)
    return [view(r) for r in records(owner).values()]


# ── question card for an inactive rule ────────────────────────────────────

def _ask(owner: Any, key: str, rec: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if rec.get("question_id"):
        try:
            from src.questions import store as qstore
            if qstore.get(owner, rec["question_id"]).get("status") == "open":
                return rec
        except Exception:
            pass
    form = {"title": f"Make this rule precise: {rec.get('text', '')[:160]}", "layout": "stack",
            "questions": [{"id": "q1", "kind": "text", "question": rec.get("ask") or "",
                           "about": {"kind": "page", "path": rec.get("path") or "", "label": "Rules"},
                           "excerpt": rec.get("text", "")[:C.QUESTION_EXCERPT_CHARS]}]}
    try:
        from src.questions import store as qstore
        card = qstore.create(owner, session_id=None, form=form, blocking=False, scope="chat", asker="rules",
                             asker_label="Rule checks", source="rule_check", page=rec.get("path") or None,
                             notify=False)
    except Exception as exc:
        logger.info("rule %s: question card not made: %s", key, exc)
        return None
    return _update(owner, key, question_id=card["id"])


def _close_question(rec: Dict[str, Any]) -> None:
    qid = rec.get("question_id")
    if not qid:
        return
    try:
        from src.questions import store as qstore
        qstore.close([qid], "the rule changed")
    except Exception:
        logger.debug("rule question %s not closed", qid, exc_info=True)


def question_settled(card: Dict[str, Any]) -> None:
    """Questions hook: the user answered an inactive rule's card -> note kept, rule compiled again."""
    owner = card.get("owner_key")
    rows = (card.get("answer") or {}).get("answers") or []
    said = [" ".join(str(x).split()) for r in rows if isinstance(r, dict)
            for x in ((r.get("value") if not isinstance(r.get("value"), list) else ", ".join(map(str, r["value"]))),
                      r.get("note")) if x]
    note = "; ".join(said)[:C.RULE_CHECK_TEXT_CHARS]
    hit = next((k for k, r in records(owner).items() if r.get("question_id") == card.get("id")), None)
    if hit is None:
        return
    if card.get("status") != "answered" or not note:
        _update(owner, hit, question_id="")
        return
    _update(owner, hit, note=note, question_id="", form="pending", compiled_text="")
    from core.off_loop import home_loop, spawn
    try:
        asyncio.get_running_loop()
        spawn(compile_rule(owner, hit), name="rule-check-recompile")
    except RuntimeError:
        loop = home_loop()
        if loop is not None:
            asyncio.run_coroutine_threadsafe(compile_rule(owner, hit), loop)


# ── gate ──────────────────────────────────────────────────────────────────

def _project_of(session_id: str, owner: Any) -> str:
    if not session_id:
        return ""
    try:
        return str(_hook("rule_checks.project", session_id, owner or None) or "")
    except Exception:
        return ""


_PATH_ARGS = ("path", "folder", "dest", "to_folder", "target", "page")


def _in_folder(anchor: Dict[str, str], args: Dict[str, Any]) -> bool:
    folder = anchor.get("folder")
    if not folder:
        return True
    from src.vault.operators import folder_name
    paths = [v for name in _PATH_ARGS for v in _values(args, name)]
    return any(_under(p, folder_name(folder)) for p in paths)


def active(owner: Any, session_id: str, tool_name: Any, args: Dict[str, Any], forms: Tuple[str, ...]
           ) -> List[Dict[str, Any]]:
    """Compiled rules of ``forms`` in scope for this call: global, this chat's project, the call's tool anchor,
    the call's folder anchor. Preferences never (not stored)."""
    if not enabled():
        return []
    recs = [r for r in records(owner).values()
            if r.get("form") in forms and r.get("kind", "rule") == "rule" and r.get("spec")]
    if not recs:
        return []
    tool = call_tool(tool_name)
    pid = None
    out = []
    for r in recs:
        if r["spec"].get("tool") != tool:
            continue
        anchor = r.get("anchor") or {}
        if anchor.get("tool") and tool not in anchor_tools(anchor["tool"]):
            continue
        if not _in_folder(anchor, args):
            continue
        if r.get("scope") == "project":
            if pid is None:
                pid = _project_of(session_id, owner)
            if not pid or r.get("project_id") != pid:
                continue
        out.append(r)
    return out


_TEXT_FORMS = {"bash": ("command",), "host_shell": ("command",), "python": ("code",),
               "write_file": ("path", "content")}


def call_args(tool_name: Any, content: Any) -> Dict[str, Any]:
    """Call arguments: the JSON object, or a known text form's fields (``write_file``: path line + content)."""
    text = str(content if content is not None else "").strip()
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            return data
    names = _TEXT_FORMS.get(call_tool(tool_name))
    if not names:
        return {"input": text} if text else {}
    if len(names) == 1:
        return {names[0]: text}
    head, _, rest = text.partition("\n")
    return {names[0]: head.strip(), names[1]: rest}


def broken_rule(owner: Any, session_id: str, tool_name: Any, content: Any,
                now: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    """First ``check`` rule this call breaks, else None. Each rule that applied to the call (held or allowed)
    counts as used in this turn (``knowledge_uses``)."""
    args = call_args(tool_name, content)
    judged: List[str] = []
    hit = None
    for rec in active(owner, session_id, tool_name, args, ("check",)):
        try:
            if applies(rec["spec"], str(tool_name), args, now):
                judged.append(str(rec.get("item") or rec.get("key") or ""))
            if violates(rec["spec"], str(tool_name), args, now):
                hit = rec
                break
        except Exception:
            logger.debug("rule check %s failed", rec.get("key"), exc_info=True)
    if judged:
        try:
            from src.vault import uses
            uses.on_rule_checked(judged)
        except Exception:
            logger.debug("rule check use not recorded", exc_info=True)
    return hit


def reviewer_rules(owner: Any, session_id: str, tool_name: Any, content: Any,
                   now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """``llm_check`` rules whose ``applies`` matches this call (at most RULE_CHECK_LLM_PER_CALL); each counts as
    used in this turn."""
    args = call_args(tool_name, content)
    out = []
    for rec in active(owner, session_id, tool_name, args, ("llm_check",)):
        try:
            if applies(rec["spec"], str(tool_name), args, now):
                out.append(rec)
        except Exception:
            logger.debug("rule applies %s failed", rec.get("key"), exc_info=True)
    out = out[:C.RULE_CHECK_LLM_PER_CALL]
    if out:
        try:
            from src.vault import uses
            uses.on_rule_checked([str(r.get("item") or r.get("key") or "") for r in out])
        except Exception:
            logger.debug("rule check use not recorded", exc_info=True)
    return out


def reviewer_context(rules: List[Dict[str, Any]]) -> str:
    """Reviewer prompt lines for ``llm_check`` rules."""
    if not rules:
        return ""
    lines = ["The user's standing rules for this call (from their Rules page). A call that breaks one is not what "
             "the user wants: block it (or ask when unsure), unless the user asked for exactly this in the chat:"]
    for r in rules:
        lines.append(f"- Rule: {r.get('text', '')}\n  Check: {r.get('question', '')}")
    return "\n".join(lines)


def refusal(rec: Dict[str, Any]) -> str:
    """Hold reason (card, decision log, agent)."""
    return f"Breaks your rule “{rec.get('text', '')}” ({words(rec)})."


def card_fields(rec: Dict[str, Any]) -> Dict[str, Any]:
    """``user_rule`` on the approval card: the rule, its check, where to edit it."""
    return {"key": rec.get("key"), "text": rec.get("text"), "words": words(rec), "path": rec.get("path"),
            "scope": rec.get("scope")}
