"""Tool families for automations."""

from __future__ import annotations

import logging
import re
import threading
import time

from src.tools.categories import tools_in

logger = logging.getLogger(__name__)

_BUILTIN = (
    ("web", "Web search", "Search the web and read pages",
     ("web_search", "web_fetch"), ()),
    ("weather", "Weather", "Current weather and forecasts", ("get_weather",), ()),
    ("time", "Date & time math", "Exact time zones, durations, business days and schedule dates",
     ("time_calc",), ()),
    ("email_read", "Email (read)", "List, search and read mail",
     ("list_email_accounts", "list_emails", "search_emails", "read_email", "download_attachment",
      "resolve_entity"), ()),
    ("email_send", "Email (send)", "Send, reply to and draft mail",
     ("list_email_accounts", "resolve_entity", "send_email", "reply_to_email", "draft_email",
      "draft_email_reply"), ()),
    ("email_organize", "Email (organize)", "Archive, mark read, block, unsubscribe, delete mail",
     ("manage_email", "unsubscribe_email", "scan_email_unsubscribes", "scan_spam"), ()),
    ("wiki", "Wiki", "Search, read and write wiki pages and their open items",
     ("find_wiki", "write_wiki", "organise_wiki", "file_to_wiki", "wiki_canvas", "manage_open_items"), ()),
    ("wiki_read", "Wiki (read)", "Search and read wiki pages and their open items",
     ("find_wiki", "wiki_canvas", "manage_open_items"), ("wiki_canvas", "manage_open_items")),
    ("tasks", "Tasks and calendar", "Read and change tasks, dated tasks, lists and TickTick notes",
     ("find_tasks", "change_task", "organise_tasks"), ()),
    ("issues", "Forgejo issues", "Read, open, comment on, close and label issues in the forge",
     ("find_issues", "change_issue"), ()),
    ("issues_read", "Forgejo issues (read)", "Read issues and their comments in the forge", ("find_issues",), ()),
    ("tasks_read", "Tasks and calendar (read)",
     "Read tasks, the agenda (dated tasks, subscribed calendars), lists and TickTick notes",
     ("find_tasks",), ()),
    ("documents", "Documents", "Read and create documents",
     tuple(sorted(tools_in("documents"))), ()),
    ("memory_read", "Memory (read)", "Search saved memories and past chats",
     ("manage_memory", "search_chats", "read_chat"), ("manage_memory",)),
    ("research", "Research", "Start research reports", ("trigger_research", "manage_research"), ()),
    ("automations", "Automations", "Read, create and change other automations",
     ("find_automations", "save_automation", "automation_settings", "control_automation", "overnight_queue"), ()),
    ("skills", "Skills (read)", "Read saved skills", ("manage_skills",), ("manage_skills",)),
    ("shell", "Shell (sandbox)", "Run bash and python in the sandbox", ("bash", "python", "manage_bg_jobs",
                                                                     "install_packages"), ()),
    ("files", "Files", "Read and write workspace files",
     ("read_file", "write_file", "edit_file", "apply_patch", "grep", "glob", "ls", "get_workspace",
      "extract_text", "inspect_media", "transcribe_media",
      "extract_archive"), ()),
    ("images", "Images", "Generate and edit images", ("generate_image", "edit_image"), ()),
    ("gallery", "Gallery albums", "List Gallery albums and file images into them", ("manage_gallery",), ()),
    ("visuals", "Charts, diagrams and animations", "Render charts, diagrams, cards, drawings and animations into "
     "the Gallery", ("make_graphic", "draw_custom", "animate_puppets", "find_visual"), ()),
    ("speech", "Speech", "Speak text (voice message to chat or file)", ("text_to_speech",), ()),
    ("entities_read", "Entities (read)", "Look up people, organisations, places and the other entity kinds",
     ("find_entities", "resolve_entity"), ("find_entities",)),
    ("timeline", "Timeline", "Read and add dated events, goals and deadlines on entities, projects and pages",
     ("manage_timeline",), ()),
    ("timeline_read", "Timeline (read)", "Read timelines and goals and deadlines ahead",
     ("manage_timeline",), ("manage_timeline",)),
)
BUILTIN_FAMILY_IDS = tuple(f[0] for f in _BUILTIN)

_WEB_MCP = re.compile(
    r"\b(?:websift|searx(?:ng)?|web(?:[\s_-]?(?:search|fetch|browse|reader))?|search[\s_-]?engine|"
    r"brave(?:[\s_-]?search)?|tavily|exa|firecrawl|fetch)\b", re.I)

_CACHE: dict = {}
_CACHE_TTL = 3.0
_CACHE_LOCK = threading.Lock()


def _slug(text) -> str:
    from core.text_keys import kebab
    return kebab(text, "server", casefold=True)


def _disabled_tools() -> set:
    try:
        from src.settings.store import get_setting
        value = get_setting("disabled_tools", []) or []
        return {str(v) for v in value} if isinstance(value, list) else set()
    except Exception:
        return set()


def _mcp_manager():
    try:
        from src.tools.utils import get_mcp_manager
        return get_mcp_manager()
    except Exception:
        return None


def _mcp_servers() -> list[dict]:
    """Non-built-in MCP servers: [{server_id, name, connected, tools: [{qualified, read_only}]}]."""
    mgr = _mcp_manager()
    servers: dict = {}
    try:
        from core.database import McpServer, SessionLocal
        with SessionLocal() as db:
            for row in db.query(McpServer).filter(McpServer.is_enabled == True).all():  # noqa: E712
                servers[str(row.id)] = {"server_id": str(row.id), "name": str(row.name or row.id),
                                        "connected": False, "tools": []}
    except Exception:
        logger.debug("MCP server list unavailable", exc_info=True)
    if mgr is not None:
        try:
            from src.mcp_host.manager import mcp_tool_is_readonly
            from src.mcp_host.server_meta import tool_module
            is_builtin = getattr(mgr, "is_builtin", lambda sid: False)
            conns = getattr(mgr, "_connections", {}) or {}
            for sid, tools in (getattr(mgr, "_tools", {}) or {}).items():
                if is_builtin(sid):
                    continue
                conn = conns.get(sid) or {}
                entry = servers.setdefault(str(sid), {"server_id": str(sid), "name": str(conn.get("name") or sid),
                                                      "connected": False, "tools": []})
                entry["name"] = str(conn.get("name") or entry["name"])
                status = str(conn.get("status") or "connected")
                entry["connected"] = status not in ("disconnected", "error", "failed") and bool(tools)
                entry["tools"] = [{"qualified": f"mcp__{sid}__{t['name']}", "read_only": mcp_tool_is_readonly(t),
                                   "module": tool_module(t)}
                                  for t in tools if isinstance(t, dict) and t.get("name")]
        except Exception:
            logger.debug("MCP tool list unavailable", exc_info=True)
    return list(servers.values())


def _integrations() -> list[dict]:
    """Trusted integrations [{id, name}]; api_call reach."""
    try:
        from src.tools.runtime.remote_resources import trusted_integration_names
        names = trusted_integration_names()
        if not names:
            return []
        from src.integrations.store import load_integrations
        return [{"id": str(r.get("id")), "name": str(r.get("name") or r.get("id"))}
                for r in load_integrations()
                if r.get("id") and r.get("enabled", True)
                and (str(r.get("id")).casefold() in names or str(r.get("name", "")).casefold() in names)]
    except Exception:
        return []


def _static_read_only(tool) -> bool:
    """Every effect is a read."""
    try:
        from src.trust.capabilities import ToolEffect, capabilities_for_tool
        caps = capabilities_for_tool(tool)
        reads = {ToolEffect.READ_PUBLIC, ToolEffect.READ_WORKSPACE, ToolEffect.READ_PRIVATE,
                 ToolEffect.BROKERED_NETWORK_READ, ToolEffect.USER_INTERACTION}
        return bool(caps.known and caps.effects and not (caps.effects - reads))
    except Exception:
        return False


def _tool_detail(name, read_only, label=None) -> dict:
    """exact-tool picker entry."""
    if label is None:
        bare = name.split("__", 2)[2] if name.startswith("mcp__") and name.count("__") >= 2 else name
        label = bare.replace("_", " ").strip().capitalize() or name
    return {"name": name, "label": label, "read_only": bool(read_only)}


def _build_catalog() -> list[dict]:
    disabled = _disabled_tools()
    servers = _mcp_servers()
    web_mcp = [t["qualified"] for s in servers if s["connected"] and _WEB_MCP.search(s["name"])
               for t in s["tools"] if t["read_only"]]
    mcp_read_only = {t["qualified"]: bool(t["read_only"]) for s in servers for t in s["tools"]}
    out = []
    email_live = True
    mgr = _mcp_manager()
    if mgr is not None:
        try:
            email_live = bool((getattr(mgr, "_tools", {}) or {}).get("email"))
        except Exception:
            email_live = True
    for fid, label, desc, tools, read_only in _BUILTIN:
        names = list(tools) + (web_mcp if fid == "web" else [])
        usable = [t for t in names if t not in disabled]
        entry = {"id": fid, "label": label, "description": desc, "group": "builtin", "tools": names,
                 "web_source": fid == "web",
                 "read_only_tools": list(read_only), "available": bool(usable), "reason": "",
                 "tool_details": [_tool_detail(t, t in read_only or mcp_read_only.get(t, _static_read_only(t)))
                                  for t in names]}
        if not usable:
            entry["reason"] = "All of its tools are disabled in Settings"
        elif fid.startswith("email_") and not email_live:
            entry["available"] = False
            entry["reason"] = "The email server is not connected"
            entry["offline"] = True
        out.append(entry)
    used_ids = set()
    for s in sorted(servers, key=lambda s: s["name"].casefold()):
        slug = _slug(s["name"])
        if f"mcp:{slug}" in used_ids:
            slug = f"{slug}-{_slug(s['server_id'])[:8]}"
        used_ids.add(f"mcp:{slug}")
        modules: dict = {}
        for t in s["tools"]:
            if t.get("module") and t["module"].casefold() != "write":
                modules.setdefault(t["module"], []).append(t)
        loose = [t for t in s["tools"] if not (t.get("module") and t["module"] in modules)]
        reads = [t["qualified"] for t in loose if t["read_only"]]
        writes = [t["qualified"] for t in loose if not t["read_only"]]
        reason = "" if s["connected"] else "Server is not connected"
        base = {"group": "mcp", "server_id": s["server_id"], "read_only_tools": [],
                "available": s["connected"], "reason": reason}
        for module in sorted(modules, key=str.casefold):
            m_reads = [t["qualified"] for t in modules[module] if t["read_only"]]
            m_writes = [t["qualified"] for t in modules[module] if not t["read_only"]]
            mid = f"mcp:{slug}:{_slug(module)}"
            if m_reads:
                out.append({**base, "id": mid, "label": f"{s['name']}: {module}" + (" (read)" if m_writes else ""),
                            "description": f"Read-only tools of the {module} module of the {s['name']} MCP server",
                            "tools": m_reads, "tool_details": [_tool_detail(t, True) for t in m_reads]})
            if m_writes:
                out.append({**base, "id": f"{mid}:write", "label": f"{s['name']}: {module} (change)",
                            "description": f"Tools of the {module} module of the {s['name']} MCP server that "
                                           "change things",
                            "tools": m_writes, "tool_details": [_tool_detail(t, False) for t in m_writes]})
        if reads or not (s["connected"] or modules):
            out.append({**base, "id": f"mcp:{slug}", "label": f"{s['name']} (read)" if writes else s["name"],
                        "web_source": bool(reads and _WEB_MCP.search(s["name"])),
                        "description": f"Read-only tools of the {s['name']} MCP server", "tools": reads,
                        "tool_details": [_tool_detail(t, True) for t in reads]})
        if writes or not (s["connected"] or modules):
            out.append({**base, "id": f"mcp:{slug}:write", "label": f"{s['name']} (change)",
                        "description": f"Tools of the {s['name']} MCP server that change things", "tools": writes,
                        "tool_details": [_tool_detail(t, False) for t in writes]})
    for intg in sorted(_integrations(), key=lambda i: i["name"].casefold()):
        out.append({"id": f"integration:{_slug(intg['name'])}", "label": f"{intg['name']} (API)",
                    "description": f"API calls to the {intg['name']} integration", "group": "integration",
                    "integration_id": intg["id"], "tools": ["api_call"], "read_only_tools": [],
                    "tool_details": [_tool_detail("api_call", False, f"API call to {intg['name']}")],
                    "available": "api_call" not in disabled,
                    "reason": "" if "api_call" not in disabled else "api_call is disabled in Settings"})
    return out


def _catalog() -> list[dict]:
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _CACHE.get("catalog")
        if hit and now - hit[0] < _CACHE_TTL:
            return hit[1]
    catalog = _build_catalog()
    with _CACHE_LOCK:
        _CACHE["catalog"] = (now, catalog)
    return catalog


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def family_catalog(owner=None) -> list[dict]:
    """Family copies for picker.

    tool_details = [{name, label, read_only}].
    """
    return [{k: ([dict(x) if isinstance(x, dict) else x for x in v] if isinstance(v, list) else v)
             for k, v in f.items() if k != "read_only_tools"}
            for f in _catalog()]


def _by_id() -> dict:
    return {f["id"]: f for f in _catalog()}


def resolve_family_ids(values, owner=None) -> tuple[list[str], list[str]]:
    """(known ids, unknown values). Accepts ids, labels, server names."""
    if values is None:
        return [], []
    if isinstance(values, str):
        values = [v for v in re.split(r"[,\s]+", values) if v]
    by_id = _by_id()
    by_label = {f["label"].casefold(): f["id"] for f in by_id.values()}
    known, unknown = [], []
    for raw in values:
        v = str(raw or "").strip()
        if not v:
            continue
        low = v.casefold()
        fid = (v if v in by_id else low if low in by_id else by_label.get(low)
               or next((i for i in (f"mcp:{_slug(v)}", f"integration:{_slug(v)}") if i in by_id), None))
        if fid is None and low.startswith(("mcp:", "integration:")):
            fid = low
        if fid is None:
            unknown.append(v)
        elif fid not in known:
            known.append(fid)
    return known, unknown


def describe_families(ids) -> str:
    by_id = _by_id()
    return ", ".join(by_id[i]["label"] if i in by_id else i for i in (ids or ())) or "none"


def family_labels(ids) -> list[str]:
    by_id = _by_id()
    return [by_id[i]["label"] if i in by_id else i for i in (ids or ())]


def _all_tools() -> set:
    return {t for f in _catalog() for t in f["tools"]}


def seal_plan(ids, owner=None, tool_names=None) -> tuple[set, set]:
    """(granted tools, review markers) for families ids.

    tool_names narrows grant; rest -> review.
    """
    by_id = _by_id()
    granted, read_only, write_ok = set(), set(), set()
    picked_integrations = set()
    exact = None if tool_names is None else {str(t) for t in tool_names}
    for fid in ids or ():
        fam = by_id.get(fid)
        if not fam:
            continue
        granted.update(t for t in fam["tools"] if exact is None or t in exact)
        read_only.update(fam.get("read_only_tools") or ())
        write_ok.update(t for t in fam["tools"] if t not in (fam.get("read_only_tools") or ()))
        if fam.get("group") == "integration":
            picked_integrations.add(fam["integration_id"])
    granted.discard("ask_user")
    review = (_all_tools() - granted) - {"ask_user"}
    review.update(f"{t}:write" for t in read_only - write_ok)
    if "api_call" in granted:
        review.update(f"api_call@{f['integration_id']}" for f in by_id.values()
                      if f.get("group") == "integration" and f["integration_id"] not in picked_integrations)
    return granted, review


def tools_for_families(ids, owner=None, tool_names=None) -> set:
    return seal_plan(ids, owner, tool_names)[0]


def review_family_tools(ids, review, owner=None, tool_names=None) -> dict:
    """{family id: [picked review-tier tools]}."""
    from src.tools.turn_contract import canonical_tool
    review = {canonical_tool(r) for r in review or () if ":" not in r and "@" not in r}
    out = {}
    for fid in ids or ():
        picked = tools_for_families([fid], owner, tool_names)
        hit = sorted({t for t in picked if canonical_tool(t) in review})
        if hit:
            out[fid] = hit
    return out


def _family_contributes(fam, exact) -> bool:
    """Family adds a tool after ``tool_names`` narrowing."""
    return exact is None or bool(set(fam.get("tools") or ()) & exact)


def family_warnings(ids, prompt, owner=None, tool_names=None) -> list[str]:
    """Warnings: unknown / unavailable / empty families."""
    del prompt, owner
    by_id = _by_id()
    exact = None if tool_names is None else {str(t) for t in tool_names}
    out = []
    for fid in ids or ():
        fam = by_id.get(fid)
        if fam is None:
            out.append(f"'{fid}' is not configured now; its tools are missing until it is back.")
        elif not fam.get("available"):
            out.append(f"{fam['label']}: {fam.get('reason') or 'unavailable'}.")
        elif not _family_contributes(fam, exact):
            out.append(f"{fam['label']}: none of its tools are selected, so it adds nothing.")
    return out


_EFFECT_NOTES = {
    "email_send": "can send email",
    "email_organize": "can archive, block or delete mail",
    "email_read": "can save attachments to files",
    "tasks": "can change tasks and the calendar",
    "wiki": "can change wiki pages",
    "documents": "can change documents",
    "automations": "can create or change automations",
    "research": "can start research runs",
    "shell": "can run code",
    "files": "can change files",
    "images": "can create images",
    "visuals": "can add charts and diagrams",
    "speech": "can send voice messages",
}
_WRITE_EFFECTS = ("write_workspace", "write_private")
_SEND_EFFECTS = ("network_egress", "external_side_effect")
_CHANGE_EFFECTS = ("admin_change", "destructive")


def _family_effects(fam) -> set:
    """Family's effect classes; read-only tools skipped, unknown = all."""
    from src.trust.capabilities import capabilities_for_tool
    ro = set(fam.get("read_only_tools") or ())
    out = set()
    for tool in fam.get("tools") or ():
        if tool in ro:
            continue
        caps = capabilities_for_tool(tool)
        if not caps.known:
            out.update(("execute_code",) + _WRITE_EFFECTS + _SEND_EFFECTS + _CHANGE_EFFECTS)
        out.update(e.value for e in caps.effects)
    if fam.get("web_source"):
        out.discard("network_egress")
    return out


def family_effect_notes(ids) -> list[dict]:
    """[{id, label, note}] for families that write, send or run code."""
    by_id = _by_id()
    out = []
    for fid in ids or ():
        fam = by_id.get(fid)
        if fam is None:
            continue
        try:
            effects = _family_effects(fam)
        except Exception:
            logger.debug("family effects lookup failed", exc_info=True)
            continue
        if not effects & set(("execute_code",) + _WRITE_EFFECTS + _SEND_EFFECTS + _CHANGE_EFFECTS):
            continue
        note = _EFFECT_NOTES.get(fid)
        if note is None:
            if "execute_code" in effects:
                note = "can run code"
            elif effects & set(_SEND_EFFECTS):
                note = "can send or post outside"
            else:
                note = "can change things"
            if fam.get("group") in ("mcp", "integration"):
                note += " through " + str(fam.get("label") or fid)
        out.append({"id": fid, "label": fam.get("label") or fid, "note": note})
    return out


def automation_families(automation) -> list[str] | None:
    """Stored family ids; None = unpinned."""
    raw = getattr(automation, "tool_families", None) if not isinstance(automation, dict) else automation.get("tool_families")
    if raw is None or raw == "":
        return None
    if isinstance(raw, list):
        return [str(x) for x in raw]
    try:
        import json
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return [str(x) for x in value] if isinstance(value, list) else None


def _automation_field(automation, name):
    return automation.get(name) if isinstance(automation, dict) else getattr(automation, name, None)


def automation_tool_names(automation) -> list[str] | None:
    """Exact tools (tool_names); None = whole families."""
    raw = _automation_field(automation, "tool_names")
    if raw is None or raw == "":
        return None
    if isinstance(raw, (list, tuple, set)):
        return [str(x) for x in raw]
    try:
        import json
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return [str(x) for x in value] if isinstance(value, list) else None


OUTSIDE_TOOLS_MODES = ("review", "refuse")


def automation_outside_tools(automation) -> str:
    """outside_tools "review" (default) or "refuse"."""
    value = str(_automation_field(automation, "outside_tools") or "").strip().lower()
    return value if value in OUTSIDE_TOOLS_MODES else "review"


def offered_tools_for_automation(automation) -> set | None:
    """Family tools to offer; None if unpinned.

    ``tool_names`` narrows."""
    ids = automation_families(automation)
    if ids is None:
        return None
    return tools_for_families(ids, _automation_field(automation, "owner"), automation_tool_names(automation))


def run_offer(automation, authority, disabled=()) -> set | None:
    """Exact tools pinned run is offered; None if unpinned.

    Shared by scheduler and automation_info, so create matches run.
    Catalog failure never widens.
    """
    if automation_families(automation) is None:
        return None
    from src.tools.runtime.authority import runnable_tools
    from src.constants import AUTOMATION_RUN_TOOLS
    from src.tools.turn_contract import canonical_tool
    runnable = runnable_tools(authority)
    try:
        family = set(offered_tools_for_automation(automation) or ())
    except Exception:
        logger.warning("Automation %r: its tool families could not be listed; this run gets only %s",
                       _automation_field(automation, "name"), ", ".join(sorted(AUTOMATION_RUN_TOOLS)), exc_info=True)
        family = set()
    off = {canonical_tool(str(t)) for t in disabled or ()} | {"ask_user"}
    return {t for t in family | set(AUTOMATION_RUN_TOOLS)
            if canonical_tool(t) in runnable and canonical_tool(t) not in off}


def dry_run_disabled_tools() -> set:
    """"Test (no changes)": Plan mode's read-only deny set plus shell, helpers and MCP tools that change things.
    send_user / set_delivery stay: the run shows them, nothing is delivered."""
    from src.trust.security import PLAN_MODE_REVIEWED_TOOLS, plan_mode_disabled_tools
    out = set(plan_mode_disabled_tools()) | set(PLAN_MODE_REVIEWED_TOOLS) | {"delegate_task", "lead_workers",
                                                                            "propose_plan"}
    try:
        out |= {t["qualified"] for s in _mcp_servers() for t in s["tools"] if not t["read_only"]}
    except Exception:
        logger.debug("MCP tools not listed for a dry run", exc_info=True)
    return out - {"send_user", "set_delivery"}


def automation_mcp_server_ids(automation) -> set:
    """MCP server ids automation tools use. Empty if unpinned."""
    exact = automation_tool_names(automation)
    names = set(exact or ())
    ids = automation_families(automation)
    if exact is None and ids:
        by_id = _by_id()
        for fid in ids:
            fam = by_id.get(fid) or {}
            if fam.get("group") == "mcp" and fam.get("server_id"):
                names.add(f"mcp__{fam['server_id']}__")
            names.update(str(t) for t in fam.get("tools") or ())
    out = set()
    for name in names:
        m = re.match(r"mcp__((?:(?!__)[A-Za-z0-9_.-])+)__", name)
        if m:
            out.add(m.group(1))
    return out


def owner_may_use_shared_channels(owner) -> bool:
    """deployment-wide push channels allowed? Admins / single-user only."""
    try:
        from src.automations.action_policy import owner_has_admin_automation_privileges
        return bool(owner_has_admin_automation_privileges(owner))
    except Exception:
        return False


REVIEW_REASON = "outside this automation's tool families"
TURN_REVIEW_REASON = "can change things or run code"
# outside_tools "refuse" -> blocked
REFUSE_MARKER = "@outside:refuse"
REFUSE_REASON = "outside this automation's tools (refused by the automation's setting)"


def _running_automation_refuses() -> bool:
    try:
        from src.automations.scheduler import current_automation_run
        run = current_automation_run()
    except Exception:
        run = None
    if not run or not run.get("automation_id"):
        return False
    if run.get("dry_run"):
        return True  # A dry run refuses outside tools
    try:
        from core.database import SessionLocal, Automation
        with SessionLocal() as db:
            row = db.query(Automation).filter(Automation.id == run["automation_id"]).first()
            return row is not None and automation_outside_tools(row) == "refuse"
    except Exception:
        logger.debug("outside_tools lookup failed", exc_info=True)
        return False


def family_gate_decision(tool_name, content=None):
    """(reason, refused) for review-tier call, else (None, False)."""
    reason = family_review_reason(tool_name, content)
    if not reason:
        return None, False
    try:
        from src.tools.runtime.authority import active_request_authority
        review = getattr(active_request_authority(), "review_tools", None) or ()
    except Exception:
        review = ()
    if REFUSE_MARKER in review or _running_automation_refuses():
        return REFUSE_REASON, True
    return reason, False


def _read_only_call(tool, content) -> bool:
    try:
        from src.trust.capabilities import ToolEffect, capabilities_for_action
        caps = capabilities_for_action(tool, content)
        reads = {ToolEffect.READ_PUBLIC, ToolEffect.READ_WORKSPACE, ToolEffect.READ_PRIVATE,
                 ToolEffect.BROKERED_NETWORK_READ, ToolEffect.USER_INTERACTION}
        return bool(caps.known and not (caps.effects - reads))
    except Exception:
        return False


def family_review_reason(tool_name, content=None) -> str | None:
    """Hold reason if ``tool_name`` only in review tier, else None."""
    try:
        from src.tools.runtime.authority import active_request_authority
        from src.tools.turn_contract import canonical_tool
        authority = active_request_authority()
    except Exception:
        return None
    review = getattr(authority, "review_tools", None)
    if not review or not isinstance(tool_name, str):
        return None
    tool = canonical_tool(tool_name)
    try:
        from src.tools.runtime.authority import TURN_REVIEW_MARKER
        chat = TURN_REVIEW_MARKER in review
    except Exception:
        chat = False
    if chat and tool not in review and f"{tool}:write" in review:
        from src.trust.approvals.reviewer import reviewer_exempt_call
        if reviewer_exempt_call(tool, content):
            return None
    if chat and (tool in review or (f"{tool}:write" in review and not _read_only_call(tool, content))):
        return (f"this '{tool}' call {TURN_REVIEW_REASON}; "
                "judge it against what the user's own request asks for")
    if tool in review:
        return f"{REVIEW_REASON} ('{tool}' was not selected for this automation)"
    if f"{tool}:write" in review and not _read_only_call(tool, content):
        return f"{REVIEW_REASON} (this automation may only read with '{tool}')"
    if tool == "api_call" and any(r.startswith("api_call@") for r in review):
        try:
            from src.tools.runtime.remote_resources import api_arguments
            selector = api_arguments(str(content or ""))["integration"]
            ids = {i["id"] for i in _integrations()
                   if i["id"] == selector or i["name"].casefold() == str(selector).casefold()}
        except Exception:
            ids = set()
        if not ids or any(f"api_call@{i}" in review for i in ids):
            return f"{REVIEW_REASON} (this integration was not selected for this automation)"
    return None
