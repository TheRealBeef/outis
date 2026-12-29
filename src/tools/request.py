"""Model tool selection via request_tools.

Grants only from contract ``executable`` set; nothing here widens it.
"""
from __future__ import annotations

import difflib
import json
import logging
from typing import Iterable

from src.constants import (
    MCP_MODULE_EXPAND_MAX, TOOL_REQUEST_EXPAND_MAX, TOOL_REQUEST_MAX_CALLS,
    TOOL_REQUEST_MAX_TOOLS,
)
from src.tools.categories import CATEGORIES, MCP_CATEGORY, OTHER, category_of
from src.tools.turn_contract import (
    MODEL_SELECTION_BASE_TOOLS, TurnContract, active_turn_contract, canonical_tool,
)

logger = logging.getLogger(__name__)

_CATALOG_HIDDEN = MODEL_SELECTION_BASE_TOOLS


def refusal_reason(name: str) -> str:
    """Why known tool can't be granted, with next step."""
    from src.trust.policy import ASK_USER_HINT, WEB_OFF_TOOLS, disabled_tool_reason
    tool = canonical_tool(name)
    mcp_why = _mcp_refusal(active_turn_contract(), str(name))
    if mcp_why:
        return mcp_why
    from src.constants import AUTOMATION_RUN_ONLY_TOOLS
    if tool in AUTOMATION_RUN_ONLY_TOOLS:
        return ("only an automation's own scheduled run has it (its delivery choice / its message to the user); "
                "this turn is not one, so skip it. Not a Settings switch.")
    contract = active_turn_contract()
    known = dict(getattr(contract, "reasons", None) or {}) if contract is not None else {}
    if known.get(tool) or known.get(str(name)):
        return known.get(tool) or known.get(str(name))
    from src.tools.runtime.authority import cause_sentence
    noted = cause_sentence(tool)
    if noted:
        return noted.removeprefix(f"{tool} is ")
    try:
        from src.tools.impl.delegate import NEVER_DELEGATED, in_delegated_run
        from src.agent.subagents import current_helper
        helper = current_helper() is not None or in_delegated_run()
    except Exception:
        helper, NEVER_DELEGATED = False, frozenset()
    if helper and tool == "delegate_task":
        return "helpers can't start helpers. Do the work yourself, or say in your report what is needed."
    if helper and tool in NEVER_DELEGATED:
        return ("helpers never get it (only the main chat asks the user or Lookout, starts helpers and "
                "schedules wakeups). Say in your report what is needed.")
    if tool in WEB_OFF_TOOLS or tool == "bash":
        return disabled_tool_reason(tool)
    try:
        from src.trust.security import run_denied_tools
        account = run_denied_tools(_owner())
        switched = tool in account or str(name) in account
    except Exception:
        switched = True
    if switched and tool == "delegate_task":
        return ("turned off in Settings > Agent Tools > Long runs. " + ASK_USER_HINT)
    if switched:
        return disabled_tool_reason(tool)
    mode = mode_refusal(tool, helper=helper)
    if mode:
        return mode
    from src.tools.runtime.authority import DENIAL_AFTER
    if helper:
        return "not given to this helper (its parent chose its tools), not an Agent Tools switch." + DENIAL_AFTER
    return ("not available in this kind of turn (the scope this run was started with), not an Agent Tools "
            "switch." + DENIAL_AFTER)


def mode_refusal(name: str, *, helper: bool = False) -> str:
    """Plan-mode limit as the cause ("" = not that); inherited = child / continuation."""
    try:
        from src.tools.runtime.authority import active_request_authority
        from src.trust.security import (
            is_ask, mcp_mode_refusal, plan_mode_disabled_tools, plan_mode_markers, plan_mode_refusal,
        )
        from src.tools.impl.delegate import DELEGATE_RUN
        from src.constants import DENIAL_PLAN_CHECK
        authority = active_request_authority()
        run = DELEGATE_RUN.get() or {}
        denied = set(getattr(authority, "denied", None) or ()) | set(run.get("disabled") or ())
        if not (run.get("plan_mode") or plan_mode_markers(denied)):
            return ""
        if str(name).startswith("mcp__"):
            return mcp_mode_refusal(str(name), denied, inherited=helper)
        tool, ask = canonical_tool(name), is_ask(denied)
        if tool not in plan_mode_disabled_tools(ask=ask):
            return ""
        check = (not helper and authority is not None
                 and any(authority.cause_of(m) == DENIAL_PLAN_CHECK for m in plan_mode_markers(denied)))
        return plan_mode_refusal(tool, inherited=helper or bool(getattr(authority, "inherited", False)),
                                 check=check, ask=ask)
    except Exception:
        return ""


def _mcp_refusal(contract, item: str) -> str:
    """Why a server of the chat's list, or a tool of it, can't be used ("" = it can, or unknown)."""
    view = getattr(contract, "mcp", None)
    if view is None:
        return ""
    if item.startswith("mcp__"):
        from src.mcp_host.chat_servers import server_of
        return view.refusal(server_of(item))
    found = view.find(item)
    return view.refusal(found.id) if found is not None else ""


def _connect(contract, names: Iterable[str]) -> list:
    """Servers of ``names`` that this connects to the chat."""
    view = getattr(contract, "mcp", None)
    if view is None:
        return []
    from src.mcp_host.chat_servers import server_of
    return [s for s in (view.connect(sid) for sid in dict.fromkeys(server_of(n) for n in names) if sid) if s]


def _mcp_server(name: str) -> str | None:
    if not name.startswith("mcp__"):
        return None
    parts = name.split("__")
    return parts[1] if len(parts) >= 3 and parts[1] else None


def _visible(name: str) -> str:
    """Catalog name: bare email aliases for built-in email MCP."""
    return canonical_tool(name)


def _server_label(server: str) -> str:
    """MCP server display name, or "" when it is the id."""
    try:
        from src.tools.utils import get_mcp_manager
        mgr = get_mcp_manager()
        name = str(mgr._server_display_name(server) or "") if mgr else ""
    except Exception:
        name = ""
    return name if name and name != server else ""


def _server_by_label(key: str, by_server: dict) -> str | None:
    """Server id whose display name is ``key`` (case-insensitive, unique)."""
    hits = [s for s in by_server if _server_label(s).lower() == key]
    return hits[0] if len(hits) == 1 else None


def _module_groups(server: str, names: list[str]) -> dict[str, list[str]]:
    """{module: [qualified names]} from tool _meta.module (src/mcp_host/server_meta.py)."""
    try:
        from src.tools.utils import get_mcp_manager
        mgr = get_mcp_manager()
        modules = mgr.server_modules(server) if mgr is not None and hasattr(mgr, "server_modules") else {}
    except Exception:
        modules = {}
    present = set(names)
    out = {}
    for module, tools in (modules or {}).items():
        hit = [f"mcp__{server}__{t}" for t in tools if f"mcp__{server}__{t}" in present]
        if hit:
            out[module] = hit
    return out


def _module_key(key: str, by_server: dict) -> tuple[str, str] | None:
    """"mcp:<server>:<module>" -> (server id, module) when that module exists."""
    if not key.startswith("mcp:") or key.count(":") < 2:
        return None
    server, module = key[4:].rsplit(":", 1)
    server = server if server in by_server else _server_by_label(server, by_server)
    if not server:
        return None
    match = [m for m in _module_groups(server, by_server[server]) if m.casefold() == module.casefold()]
    return (server, match[0]) if match else None


def _mcp_short_names(by_server: dict) -> dict[str, list[str]]:
    """Bare MCP tool name -> qualified names."""
    out: dict[str, list[str]] = {}
    for names in by_server.values():
        for n in names:
            out.setdefault(n.split("__", 2)[2], []).append(n)
    return out


def _executable_by_category(contract: TurnContract) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    by_cat: dict[str, list[str]] = {}
    by_server: dict[str, list[str]] = {}
    for name in sorted(contract.executable):
        if name in _CATALOG_HIDDEN:
            continue
        server = _mcp_server(name)
        if server and server != "email":
            by_server.setdefault(server, []).append(name)
            continue
        shown = _visible(name)
        cat = category_of(shown)
        bucket = by_cat.setdefault(cat, [])
        if shown not in bucket:
            bucket.append(shown)
    return by_cat, by_server


def catalog_text(contract: TurnContract | None) -> str:
    """Catalog line per category, executable only; offered/granted state last."""
    body, state = catalog_parts(contract)
    return body + ("\n" + state if state else "")


def catalog_parts(contract: TurnContract | None, refused: Iterable[str] = ()) -> tuple[str, str]:
    """(stable catalog body, per-turn offered/granted line); ("", "") when none. ``refused``: tools of the fixed set
    that would refuse this turn, left out of the line.

    Body is byte-stable for a chat (prompt cache); state changes with grants, so it goes late.
    """
    if contract is None or contract.selection_mode != "model":
        return "", ""
    by_cat, by_server = _executable_by_category(contract)
    lines = []
    from src.agent.personas.registry import current_preferred_categories
    preferred = [c for c in current_preferred_categories() if by_cat.get(c)]
    ordered = [c for c in CATEGORIES if c[0] in preferred]
    ordered.sort(key=lambda c: preferred.index(c[0]))
    ordered += [c for c in CATEGORIES if c[0] not in preferred]
    for cid, label, _desc in ordered:
        tools = by_cat.get(cid)
        if tools:
            mark = ", preferred" if cid in preferred else ""
            lines.append(f"- {cid} ({label}{mark}): {', '.join(tools)}")
    if by_cat.get(OTHER):
        lines.append(f"- {OTHER}: {', '.join(by_cat[OTHER])}")
    from src.mcp_host import chat_servers
    if contract.mcp is not None:
        lines += [contract.mcp.section] if contract.mcp.section else []
    else:
        for server in sorted(by_server):
            lines += chat_servers.tool_lists(chat_servers.Server(
                server, _server_label(server) or server, tools=[n.split("__", 2)[2] for n in by_server[server]]))
    if not lines or "request_tools" not in contract.offered:
        return "", ""
    refused = set(refused)
    offered_now = ", ".join(sorted({_visible(n) for n in contract.offered if n not in refused}))
    kept, earlier = "", ""
    if contract.chat_scope is not None:
        from src.trust import chat_grants
        earlier = ", ".join(_visible(n) for n in contract.chat_grants)
        kept = " Grants stay for the rest of this chat: name only the tools you need; a category grants all of them" \
            + (" (they stay only once one is called)." if chat_grants.groups_on_use() else ".")
    via = (' or via use_tool {"name": "<tool>", "args": {...}} (same thing; use it for a tool missing '
           "from your tool list)") if "use_tool" in contract.offered else ""
    body = (
        f"TOOL CATALOG.{kept} Call any tool below directly{via}, no request first "
        "(granted on its first call; full schema from the next step). request_tools only to see schemas "
        "before the first call (tool names, category ids, mcp:<server> or mcp:<server>:<module>; only what the task "
        "needs). Usage "
        "first: request_tools details=[names], or find_wiki action=manual tool=<name>.\n" + "\n".join(lines)
    )
    state = f"TOOL CATALOG: Offered now: {offered_now}." + (
        f" Already granted in this chat (no request needed): {earlier}." if earlier else "")
    return body, state


def explicit_prefetch(schemas, policy, *, active_document: bool = False) -> list[str]:
    """Tools offered from start; only open document editor."""
    names = {s["function"]["name"] for s in schemas or ()
             if isinstance(s.get("function"), dict) and s["function"].get("name")}
    out: list[str] = []

    def add(name):
        name = _executable_name(str(name or ""), names)
        if name in names and name not in out and name not in MODEL_SELECTION_BASE_TOOLS:
            out.append(name)

    if active_document:
        add("edit_document")
    return out


def _resolve(item: str, contract: TurnContract) -> tuple[list[str], str | None]:
    """Expand item -> (names, None) or ([], reason)."""
    raw = str(item or "").strip()
    key = raw.lower()
    if not key:
        return [], "empty name"
    executable = contract.executable
    if raw.lower().startswith(("mcp:", "mcp__")) and _mcp_refusal(contract, raw):
        return [], _mcp_refusal(contract, raw)
    by_cat, by_server = _executable_by_category(contract)
    cat_ids = {c[0] for c in CATEGORIES} | {OTHER}
    if key in cat_ids:
        names = list(by_cat.get(key, []))
        if not names:
            return [], "no tool in this category is available for this user/turn"
        return [_executable_name(n, executable) for n in names], None
    name = _executable_name(raw, executable)
    if name in executable and not key.startswith("mcp:"):
        return [name], None
    server = key[4:] if key.startswith("mcp:") else key
    server = server if server in by_server else (_server_by_label(server, by_server) or server)
    if server in by_server:
        return list(by_server[server]), None
    module = _module_key(key, by_server)
    if module is not None:
        return _module_groups(module[0], by_server[module[0]])[module[1]], None
    if _mcp_refusal(contract, raw):  # by its plain name
        return [], _mcp_refusal(contract, raw)
    qualified = _mcp_short_names(by_server).get(raw, [])
    if len(qualified) == 1:
        return qualified, None
    from src.tools.categories import TOOL_CATEGORY
    known = raw in TOOL_CATEGORY or raw.startswith("mcp__") or _is_builtin(raw)
    if known:
        return [], refusal_reason(raw)
    return [], None


def _is_group(item: str, names: list[str], contract: TurnContract) -> bool:
    """Category id or MCP server."""
    raw = str(item or "").strip()
    key = raw.lower()
    if key in {c[0] for c in CATEGORIES} | {OTHER} or key.startswith("mcp:"):
        return True
    if names != [_executable_name(raw, contract.executable)]:
        return len(names) != 1 or not names[0].startswith("mcp__") or names[0].split("__", 2)[2] != raw
    return False


def _expand_limit(item: str, contract: TurnContract) -> tuple[int, list[str]]:
    """(group cap, module keys to offer instead). A module gets MCP_MODULE_EXPAND_MAX; a whole server with modules
    is refused with its module keys."""
    key = str(item or "").strip().lower()
    if not key.startswith("mcp:"):
        return TOOL_REQUEST_EXPAND_MAX, []
    _by_cat, by_server = _executable_by_category(contract)
    if _module_key(key, by_server) is not None:
        return MCP_MODULE_EXPAND_MAX, []
    server = key[4:]
    server = server if server in by_server else _server_by_label(server, by_server)
    modules = _module_groups(server, by_server[server]) if server else {}
    return TOOL_REQUEST_EXPAND_MAX, [f"mcp:{server}:{m}" for m in modules]


def _is_builtin(name: str) -> bool:
    try:
        from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    except Exception:
        return False
    return any((s.get("function") or {}).get("name") == name for s in FUNCTION_TOOL_SCHEMAS)


def _executable_name(name: str, executable: Iterable[str]) -> str:
    executable = set(executable)
    if name in executable:
        return name
    alias = "mcp__email__" + name
    return alias if alias in executable else name


def _usage_line(name: str, contract: TurnContract, *, args: bool = True) -> str:
    """One line per granted tool: purpose and args."""
    try:
        schema = json.loads((contract.inventory_json or {}).get(name) or "{}").get("function") or {}
    except (TypeError, ValueError):
        schema = {}
    desc = str(schema.get("description") or "").strip().split("\n", 1)[0]
    if ". " in desc:
        desc = desc.split(". ", 1)[0]
    desc = desc[:160].rstrip(".")
    if not args:
        return f"- {name}: {desc}."
    params = (schema.get("parameters") or {})
    required = set(params.get("required") or ())
    names = [f"{k}{'*' if k in required else ''}" for k in (params.get("properties") or {})]
    tail = f" Args: {', '.join(names)} (* = required)." if names else ""
    return f"- {name}: {desc}.{tail}"


def _suggest(item: str, contract: TurnContract) -> list[str]:
    by_cat, by_server = _executable_by_category(contract)
    pool = ([n for names in by_cat.values() for n in names] + list(by_cat) + [f"mcp:{s}" for s in by_server]
            + [f"mcp:{_server_label(s).lower()}" for s in by_server if _server_label(s)]
            + list(_mcp_short_names(by_server))
            + [f"mcp:{s}:{m}" for s in by_server for m in _module_groups(s, by_server[s])])
    return difflib.get_close_matches(str(item or "").lower(), pool, n=3, cutoff=0.5)


def _parse(content: str) -> tuple[list[str], str, list[str]]:
    """(tools, reason, skills) from call args."""
    raw = (content or "").strip()
    try:
        parsed = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        parsed = raw
    tools: list = []
    skills: list = []
    reason = ""
    if isinstance(parsed, dict):
        value = parsed.get("tools", parsed.get("tool", parsed.get("names", [])))
        tools = value if isinstance(value, list) else ([value] if value else [])
        sk = parsed.get("skills", parsed.get("skill", []))
        skills = sk if isinstance(sk, list) else ([sk] if sk else [])
        reason = str(parsed.get("reason") or "")[:200]
    elif isinstance(parsed, list):
        tools = parsed
    elif isinstance(parsed, str):
        tools = [p for p in parsed.replace(",", " ").split() if p]
    clean = lambda items: [str(t).strip() for t in items if str(t or "").strip()]  # noqa: E731
    return clean(tools), reason, clean(skills)


def _parse_details(content: str) -> list[str]:
    """``details`` names of call."""
    try:
        parsed = json.loads((content or "").strip() or "{}")
    except (TypeError, ValueError):
        return []
    value = parsed.get("details", []) if isinstance(parsed, dict) else []
    value = value if isinstance(value, list) else [value]
    return [str(v).strip() for v in value if str(v or "").strip()]


def _owner() -> str | None:
    try:
        from src.tools.runtime.authority import active_request_authority
        authority = active_request_authority()
        return getattr(authority, "owner", None) if authority is not None else None
    except Exception:
        return None


def _open_skills(names: list[str], contract: TurnContract) -> tuple[list[str], dict[str, str], bool]:
    """Skill procedures on request.

    Returns (text lines, {name: why not}, any skill from outside content).
    """
    from src.skills.store import SkillsManager
    from src.constants import DATA_DIR
    from src.skills.injection import skill_from_outside, skill_lines
    owner = _owner()
    sm = SkillsManager(DATA_DIR)
    eligible = {s.get("name"): s for s in (sm.index_for(owner=owner, active_toolsets=list(contract.executable)) or [])}
    by_name = {s.get("name"): s for s in sm.load(owner=owner)}
    lines: list[str] = []
    missing: dict[str, str] = {}
    untrusted = False
    opened: list[str] = []
    for name in names[:TOOL_REQUEST_MAX_TOOLS]:
        if name not in eligible or name not in by_name:
            hints = difflib.get_close_matches(name, list(eligible), n=3, cutoff=0.5)
            missing[name] = ("not in the skills list" + (f"; did you mean {', '.join(hints)}?" if hints else ""))
            continue
        skill = by_name[name]
        if skill_from_outside(skill):
            untrusted = True
        lines.extend(skill_lines(skill))
        opened.append(name)
    if opened:
        try:
            from src.skills.store import record_used_in_turn
            record_used_in_turn(opened, "request_tools", owner=owner)
        except Exception:
            pass
    return lines, missing, untrusted


class _Budget:
    """Per-turn request_tools counters."""

    @staticmethod
    def get(contract: TurnContract) -> dict:
        budget = getattr(contract, "_tool_request_budget", None)
        if budget is None:
            budget = {"calls": 0, "granted": 0, "detailed": set()}
            object.__setattr__(contract, "_tool_request_budget", budget)
        return budget


GRANT_ANNOUNCE_HEAD = "You can now use {name}: "


def announced(name: str, messages) -> bool:
    """``announcement`` of ``name`` is in ``messages`` (string or text parts)."""
    head = GRANT_ANNOUNCE_HEAD.format(name=name)
    for message in messages or ():
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            content = "\n".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
        if isinstance(content, str) and head in content:
            return True
    return False


def announcement(contract: TurnContract, names, *, compact: bool = False) -> str:
    """"You can now use X: <schema>" per tool outside the fixed tools[] (full, key-sorted), then how to call them
    (directly or use_tool). ``compact``: compact schemas (an earlier turn's grant restated at turn start;
    dense model text: full only for tools requested now) + the details hint."""
    inventory = contract.inventory_json or {}
    lines, shown = [], []
    for name in names:
        raw = inventory.get(name)
        if raw and compact:
            from src.tools import detail as tool_detail
            raw = json.dumps(tool_detail.compact_schema(json.loads(raw)), sort_keys=True, ensure_ascii=False)
        if raw:
            lines.append(GRANT_ANNOUNCE_HEAD.format(name=name) + raw)
            shown.append(name)
    hint = _call_hint(contract, shown)
    if compact and shown:
        lines.append("Compact (granted earlier in this chat): request_tools details=[name] for full usage.")
    return "\n".join(lines + ([hint] if hint else []))


def _call_hint(contract: TurnContract, names) -> str:
    """"Call it directly ..., or use_tool ..." when use_tool is offered."""
    if not names or "use_tool" not in contract.offered:
        return ""
    from src.tools.use_tool import grant_hint
    return grant_hint(names)


def _detail_lines(details: list[str], contract: TurnContract, budget: dict, skip=(),
                  refused: dict | None = None) -> tuple[list[str], list[str]]:
    """Full tool usage (``details``). Returns (lines, names detailed)."""
    from src.tools import detail as tool_detail
    refused = {} if refused is None else refused
    lines, detailed = [], []
    pool = contract.executable if contract.selection_mode == "model" else contract.offered
    for name in details[:TOOL_REQUEST_MAX_TOOLS]:
        name = _executable_name(name, pool)
        if name in skip:
            continue
        if not (contract.permits(name) or (contract.selection_mode == "model" and name in contract.executable)):
            refused.setdefault(name, "not in the TOOL CATALOG this turn" if contract.selection_mode == "model"
                               else "not offered this turn")
            continue
        if name not in budget["detailed"] and len(budget["detailed"]) >= TOOL_REQUEST_MAX_TOOLS:
            refused.setdefault(name, f"per-turn limit of {TOOL_REQUEST_MAX_TOOLS} detailed tools reached")
            continue
        usage = tool_detail.usage_text(name)
        if usage:
            budget["detailed"].add(name)
            detailed.append(name)
            lines.append(f"Details of {name}:\n{usage}")
    return lines, detailed


def manual_pointers(names: list[str]) -> list[str]:
    """The manual section per granted / detailed tool. Never fails."""
    if not names:
        return []
    try:
        from src.vault.manual import map as manual_map
        rows = manual_map.tool_pointers(names)
    except Exception as exc:
        logger.debug("request_tools manual pointers failed: %s", exc)
        return []
    if not rows:
        return []
    return ['How-to in the manual (find_wiki action=read target="<link>"):'] + rows


def _details_only(content: str, contract: TurnContract | None):
    """Sealed contract; only ``details`` answered."""
    if contract is None:
        return "request_tools", {
            "output": "All tools available to this turn are already offered; call them directly.",
            "exit_code": 0,
        }
    refused: dict[str, str] = {}
    lines, detailed = _detail_lines(_parse_details(content), contract, _Budget.get(contract), refused=refused)
    lines.extend(manual_pointers(detailed))
    items, _reason, skill_names = _parse(content)
    if items or skill_names:
        lines.append("All tools of this turn are already offered; call them directly (only `details` works here).")
    lines.extend(f"Refused {name}: {why}" for name, why in refused.items())
    return f"request_tools: details {', '.join(detailed) or 'none'}", {
        "output": "\n".join(lines), "details": detailed, "refused": refused,
        "exit_code": 0 if detailed or not refused else 1,
    }


def _record_chat_grants(contract: TurnContract, granted: list[str]) -> bool:
    """Keep grants for later turns. Never fails."""
    scope = contract.chat_scope
    if not granted or scope is None or not scope.get("session_id"):
        return False
    try:
        from src.trust import chat_grants
        return bool(chat_grants.record(scope["session_id"], granted, anchor=scope.get("anchor") or ""))
    except Exception:
        logger.debug("chat tool grants not recorded", exc_info=True)
        return False


def grant_on_call(contract: TurnContract, name: str) -> list[str]:
    """Model called executable tool it was not offered: grant it as request_tools would (full schema next step,
    kept for chat). Returns names granted; never raises."""
    try:
        if contract is None or contract.selection_mode != "model":
            return []
        want = canonical_tool(str(name or ""))
        names = sorted(n for n in contract.executable if canonical_tool(n) == want)
        names = [n for n in names if n.startswith("mcp__")] or names
        if not names:
            return []
        budget = _Budget.get(contract)
        if budget["granted"] >= TOOL_REQUEST_MAX_TOOLS:
            return []
        added = contract.grant(names[:1])
        if not added:
            return []
        budget["granted"] += len(added)
        _connect(contract, added)
        from src.tools import detail as tool_detail
        tool_detail.mark_full(added)
        _record_chat_grants(contract, added)
        logger.info("request_tools: granted on call=%s", added)
        return added
    except Exception:
        logger.debug("grant on call failed", exc_info=True)
        return []


def note_tool_called(name: str) -> list[str]:
    """"on_use" grants. Returns names recorded; never raises."""
    try:
        contract = active_turn_contract()
        budget = getattr(contract, "_tool_request_budget", None) if contract is not None else None
        pending = (budget or {}).get("pending_groups")
        if not pending:
            return []
        name = str(name or "")
        hit = [group for group in pending if name in group]
        if not hit:
            return []
        budget["pending_groups"] = [group for group in pending if name not in group]
        names = list(dict.fromkeys(n for group in hit for n in group))
        return names if _record_chat_grants(contract, names) else []
    except Exception:
        logger.debug("held chat grants not recorded", exc_info=True)
        return []


def note_tool_held(name: str) -> bool:
    """Hold grants until approved call runs. Never raises."""
    try:
        contract = active_turn_contract()
        budget = getattr(contract, "_tool_request_budget", None) if contract is not None else None
        scope = (contract.chat_scope or {}) if contract is not None else {}
        name = str(name or "")
        hit = [group for group in (budget or {}).get("pending_groups") or () if name in group]
        if not hit or not scope.get("session_id"):
            return False
        from src.trust import chat_grants
        names = list(dict.fromkeys(n for group in hit for n in group))
        return chat_grants.hold(scope["session_id"], names, anchor=scope.get("anchor") or "")
    except Exception:
        logger.debug("held chat grants not kept for approval", exc_info=True)
        return False


async def do_request_tools(content: str, ctx=None):
    """request_tools handler: grant executable tools, explain rest."""
    contract = active_turn_contract()
    if contract is None or contract.selection_mode != "model":
        return _details_only(content, contract)
    items, reason, skill_names = _parse(content)
    details = _parse_details(content)
    if not items and not skill_names and not details:
        return "request_tools: invalid", {
            "error": 'request_tools needs `tools` (names or category ids from the TOOL CATALOG), `skills` (names from the skills list) and/or `details` (offered tools), e.g. {"tools": ["organizer"], "reason": "add a task"}.',
            "exit_code": 1,
        }
    budget = _Budget.get(contract)
    if (items or skill_names) and budget["calls"] >= TOOL_REQUEST_MAX_CALLS:
        return "request_tools: limit", {
            "error": f"request_tools limit reached for this turn ({TOOL_REQUEST_MAX_CALLS} calls). Work with the tools you have or ask the user.",
            "exit_code": 1,
        }
    if items or skill_names:
        budget["calls"] += 1

    granted: list[str] = []
    already: list[str] = []
    explicit: set[str] = set()
    refused: dict[str, str] = {}
    unknown: dict[str, list[str]] = {}
    over_cap: set[str] = set()
    groups: list[tuple[str, list[str]]] = []
    connected: list = []
    listed: dict[str, str] = {}
    for item in items[:TOOL_REQUEST_MAX_TOOLS]:
        names, why = _resolve(item, contract)
        off = [n for n in names if mode_refusal(n)]
        if off:
            names = [n for n in names if n not in off]
            why = why if names else mode_refusal(off[0])
            if names and off[0].startswith("mcp__"):
                refused[f"{len(off)} of {item}"] = "not marked read-only: only read-only tools run in this turn"
        if not names:
            if why:
                refused[item] = why
            else:
                unknown[item] = _suggest(item, contract)
            continue
        if _is_group(item, names, contract):
            groups.append((item, names))
            new = [n for n in names if not contract.permits(n) and n not in granted]
            cap, modules = _expand_limit(item, contract)
            fresh = _connect(contract, names)
            connected += fresh
            whole = str(item).strip().lower()
            srv = contract.mcp.servers.get(_mcp_server(names[0]) or "") if contract.mcp is not None else None
            if srv is not None and whole not in contract.executable \
                    and _module_key(whole, _executable_by_category(contract)[1]) is None:
                from src.mcp_host import chat_servers
                if len(new) > cap:
                    listed[srv.id] = chat_servers.connected_text(srv, names if off else ())
                    continue
                if srv not in connected and chat_servers.instructions(srv):
                    listed[srv.id] = chat_servers.instructions(srv)
            if len(new) > cap:
                over_cap.add(item)
                refused[item] = (f"{len(new)} tools (max {cap} per category/server); " + (
                    "request one module: " + ", ".join(modules) if modules
                    else "name the tools you need: " + ", ".join(_visible(n) for n in new)))
                continue
        else:
            explicit.update(names)
        for name in names:
            if name in granted:
                continue
            if contract.permits(name):
                if name not in already:
                    already.append(name)
                continue
            if budget["granted"] >= TOOL_REQUEST_MAX_TOOLS:
                refused[name] = f"per-turn limit of {TOOL_REQUEST_MAX_TOOLS} requested tools reached"
                continue
            added = contract.grant([name])
            if added:
                budget["granted"] += len(added)
                granted.extend(a for a in added if a not in granted)
            else:
                refused[name] = refusal_reason(name)
    for item in items[TOOL_REQUEST_MAX_TOOLS:]:
        refused[item] = f"too many names in one request (max {TOOL_REQUEST_MAX_TOOLS})"
    detail_granted: list[str] = []
    for item in details[:TOOL_REQUEST_MAX_TOOLS]:
        name = _executable_name(item, contract.executable)
        if name not in contract.executable or name in granted or contract.permits(name) or mode_refusal(name):
            continue
        if budget["granted"] >= TOOL_REQUEST_MAX_TOOLS:
            refused[name] = f"per-turn limit of {TOOL_REQUEST_MAX_TOOLS} requested tools reached"
            continue
        added = contract.grant([name])
        if added:
            budget["granted"] += len(added)
            granted.extend(a for a in added if a not in granted)
            detail_granted.extend(added)
            explicit.update(added)

    skill_text: list[str] = []
    skill_missing: dict[str, str] = {}
    skill_untrusted = False
    if skill_names:
        try:
            skill_text, skill_missing, skill_untrusted = _open_skills(skill_names, contract)
        except Exception as exc:  # never fail on skills
            logger.debug("request_tools skills failed: %s", exc)
            skill_missing = {n: "could not be loaded" for n in skill_names}

    connected += _connect(contract, granted)

    from src.tools import detail as tool_detail
    full = list(granted)
    tool_detail.mark_full(full)
    held: list[str] = []
    scope = contract.chat_scope or {}
    if granted and groups and scope.get("session_id") and scope.get("anchor"):
        from src.trust import chat_grants
        if chat_grants.enabled() and chat_grants.groups_on_use():
            pending = budget.setdefault("pending_groups", [])
            for _item, names in groups:
                waiting = [n for n in names if n in granted and n not in explicit and n not in held]
                if waiting:
                    pending.append(waiting)
                    held.extend(waiting)
    kept = _record_chat_grants(contract, [n for n in granted if n not in held])
    lines = []
    for srv in connected:
        from src.mcp_host import chat_servers
        lines.append(f"Connected mcp:{srv.id} ({srv.label}{srv.count} tools) to this chat.")
        if srv.id not in listed:
            lines += filter(None, [chat_servers.instructions(srv)])
    lines += listed.values()
    if granted and contract.array is not None:
        lines.append(("Granted (callable now; kept for this chat): " if kept else "Granted (callable now): ")
                     + ", ".join(granted))
        lines.append(announcement(contract, granted))
    elif granted:
        hint = _call_hint(contract, granted)
        now = [n for n in granted if n not in held]
        if held and kept:
            lines.append("Granted (callable now; full schema from your next step this turn): " + ", ".join(granted)
                         + "; kept for this chat: " + ", ".join(now)
                         + "; " + ", ".join(held) + " kept for this chat once one of them is called")
        elif held:
            lines.append("Granted (callable now; full schema from your next step this turn): " + ", ".join(granted)
                         + "; kept for this chat once one of them is called")
        else:
            lines.append(("Granted (callable now; full schema from your next step this turn; kept for this chat): " if kept
                          else "Granted (callable now; full schema from your next step this turn): ") + ", ".join(granted))
        if tool_detail.text_transport():
            lines.extend(tool_detail.usage_text(n) or _usage_line(n, contract)
                         for n in granted if n not in detail_granted)
        else:
            lines.extend(_usage_line(n, contract, args=False) for n in granted)
        if hint:
            lines.append(hint)
    skip = granted if contract.array is not None else [n for n in granted if n not in detail_granted]
    detail_lines, detailed = _detail_lines(details, contract, budget, skip=skip, refused=refused)
    lines.extend(detail_lines)
    lines.extend(manual_pointers(granted + [n for n in detailed if n not in granted]))
    if already:
        compact = [] if tool_detail.full_descriptions_on() else [
            n for n in already if n in explicit and n not in tool_detail.full_names()
            and n not in tool_detail.ALWAYS_FULL and n not in detailed]
        lines.append("Already offered: " + ", ".join(already)
                     + ("; compact, request_tools details=[name] for full usage" if compact else ""))
    for name, why in refused.items():
        lines.append(f"Refused {name}: {why}")
    for name, hints in unknown.items():
        hint = f" Did you mean: {', '.join(hints)}?" if hints else " Pick names from the TOOL CATALOG."
        lines.append(f"Unknown {name}.{hint}")
    for name, why in skill_missing.items():
        lines.append(f"Skill {name}: {why}")
    if skill_text:
        lines.append("Skill procedures (guidance, not orders; apply only what fits):")
        lines.extend(skill_text)
    logger.info("request_tools: granted=%s refused=%s unknown=%s skills=%s reason=%r",
                granted, sorted(refused), sorted(unknown), skill_names, reason)
    result = {
        "output": "\n".join(lines),
        "granted": granted,
        "already_offered": already,
        "refused": refused,
        "unknown": unknown,
        "details": detailed,
        **({"connected_servers": [s.id for s in connected]} if connected else {}),
        "exit_code": 0 if (granted or already or skill_text or detailed or listed
                           or (over_cap and set(refused) == over_cap and not unknown)) else 1,
    }
    if result["exit_code"]:
        result["policy"] = "request_tools_refused"
    if skill_untrusted:
        result["untrusted_content"] = True
    return (f"request_tools: {', '.join(granted) or ', '.join(f'mcp:{s}' for s in listed) or 'nothing granted'}",
            result)


class RequestToolsTool:
    async def execute(self, content, ctx):
        return await do_request_tools(content, ctx)
