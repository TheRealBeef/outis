"""Trust rule R1 for trusted MCP servers.

One rule, read by the existing gates. Untrusted servers and non-MCP tools: every answer is None = today's
path.

Interface (builder RUN and others code against this; keep names stable):
- ``tool_policy(server_id, tool_name) -> "read" | "write" | "ask" | "off" | "server_held" | None``
  Trusted server only (``trusted_mcp_servers`` / ``OUTIS_TRUSTED_MCP_SERVERS``, id or name); None otherwise.
  Order: Settings > Integrations (server card) override (run / ask / off; "off" = the server's disabled-tools list) > annotations > fail
  closed. Annotations: readOnlyHint true = "read"; readOnlyHint not true + destructiveHint false = "write";
  destructiveHint true or no hints = "ask"; not read-only with ``_meta.approval == "server"`` = "server_held"
  (the server only files an approval request). Override "run" = "read" on a read-only tool, else "write".
  "read" and "server_held" run; "write" runs unattended (no card, no auto-review; decision log + Activity)
  only while every outside source the turn read is owner-controlled (``outside_owner_controlled``), else the
  call goes the usual way (auto-review); "ask" waits for the owner's Yes; "off" is refused.
- ``qualified_policy("mcp__<server>__<tool>")``: same from a qualified name (None when not MCP).
- ``held_entry(tool, args, result) -> dict | None``: an A.3 held result of a trusted server ->
  ``{"tool", "args", "where": "server", "approval_id", "reason", "summary", "url"?, "server", "server_name"}``.
- Holds the owner answers in Outis ("ask") in an unattended context (anything but an attended chat turn:
  automations, the run API, token runs, autonomy runs that cannot wait): the run does not pause. The call is not
  made; ``held.hold`` stores it (Needs you source ``mcp_held``; Yes runs exactly that call once) and the model gets
  ``{"status": "held", "where": "outis", "approval_id", "tool", "summary", "reason", "policy": "mcp_held"}``.
  Both kinds of held entry ride on the result as ``result["mcp_held"]`` and on the stream's ``tool_output``
  event as ``data["mcp_held"]``; ``held.entries_for_run(run_id)`` lists one run's entries afterwards (run id =
  src/mcp_host/server_meta ``current_run_id()``).
- Provenance (owner's (c)): owner-controlled outside content = labels whose source is in
  ``MCP_OWNER_CONTROLLED_SOURCES`` (own data, chat uploads, ``MCP_WATCHED_FOLDER_LABEL`` (folder-watch
  trigger), ``MCP_RUN_DOCUMENTS_LABEL``) and results of trusted MCP servers. Email, web, stored-outside
  items and anything unlabelled are not.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional, Tuple

from src.constants import (
    MCP_APPROVAL_META_KEY, MCP_APPROVAL_SERVER, MCP_HELD_POLICY, MCP_HELD_TEXT_CHARS, MCP_OVERRIDES,
    MCP_OWNER_CONTROLLED_SOURCES, MCP_RUN_DOCUMENTS_LABEL, MCP_WATCHED_FOLDER_LABEL,
)

logger = logging.getLogger(__name__)

READ, WRITE, ASK, OFF, SERVER_HELD = "read", "write", "ask", "off", "server_held"
RUNS = frozenset({READ, WRITE, SERVER_HELD})
OVERRIDES_SETTING = "mcp_tool_overrides"
RUN_DOCUMENTS_LABEL = MCP_RUN_DOCUMENTS_LABEL
WATCHED_FOLDER_LABEL = MCP_WATCHED_FOLDER_LABEL


def _manager():
    try:
        from src.tools.execution import get_mcp_manager
        return get_mcp_manager()
    except Exception:
        return None


def trusted_names() -> frozenset:
    """Casefolded trusted server ids / names (env + Settings)."""
    try:
        from src.tools.runtime.remote_resources import _env_and_setting_names
        return frozenset(_env_and_setting_names("OUTIS_TRUSTED_MCP_SERVERS", "trusted_mcp_servers"))
    except Exception:
        logger.debug("trusted MCP servers not read", exc_info=True)
        return frozenset()


def server_display_name(server_id: str, mgr: Any = None) -> str:
    mgr = mgr if mgr is not None else _manager()
    try:
        name = (mgr.get_server_status(server_id) or {}).get("name") if mgr is not None else None
    except Exception:
        name = None
    return str(name or server_id)


def can_be_trusted(server_id: Any) -> bool:
    """The one exclusion: built-in servers (email, builtin_*) are never trusted servers."""
    sid = str(server_id or "").strip().casefold()
    return bool(sid) and sid != "email" and not sid.startswith("builtin_")


def is_trusted_server(server_id: Any, mgr: Any = None, name: Any = "") -> bool:
    """Server id (or its connection name; ``name`` skips the lookup) in the trusted list. Built-ins never."""
    sid = str(server_id or "").strip()
    if not can_be_trusted(sid):
        return False
    names = trusted_names()
    if not names:
        return False
    if sid.casefold() in names:
        return True
    shown = str(name or "").strip() or server_display_name(sid, mgr)
    return shown.strip().casefold() in names


def split_qualified(name: Any) -> Optional[Tuple[str, str]]:
    if not isinstance(name, str) or not name.startswith("mcp__"):
        return None
    parts = name.split("__", 2)
    if len(parts) != 3 or not parts[1] or not parts[2]:
        return None
    return parts[1], parts[2]


def _tool_row(server_id: str, tool_name: str, mgr: Any = None) -> Optional[Dict[str, Any]]:
    mgr = mgr if mgr is not None else _manager()
    rows = (getattr(mgr, "_tools", None) or {}).get(server_id) if mgr is not None else None
    for row in rows or ():
        if isinstance(row, dict) and row.get("name") == tool_name:
            return row
    return None


def _hint(ann: Any, key: str) -> Any:
    if ann is None:
        return None
    return ann.get(key) if isinstance(ann, dict) else getattr(ann, key, None)


def _meta(row: Dict[str, Any]) -> Dict[str, Any]:
    meta = row.get("meta", row.get("_meta"))
    return meta if isinstance(meta, dict) else {}


def read_only(row: Optional[Dict[str, Any]]) -> bool:
    return isinstance(row, dict) and _hint(row.get("annotations"), "readOnlyHint") is True


def reads(server_id: Any, tool_name: Any, mgr: Any = None) -> bool:
    """A trusted server marks this tool read-only now. An untrusted server's own mark never counts."""
    mgr = mgr if mgr is not None else _manager()
    if not is_trusted_server(server_id, mgr):
        return False
    row = _tool_row(str(server_id), str(tool_name), mgr)
    return read_only(row) and _hint(row.get("annotations"), "destructiveHint") is not True


def trusted_read(name: Any) -> bool:
    """``mcp__<server>__<tool>`` is a read of a trusted server now. Errors = no."""
    try:
        split = split_qualified(name)
        return split is not None and reads(*split)
    except Exception:
        logger.debug("MCP read-only mark of %s not read", name, exc_info=True)
        return False


def of_added_server(name: Any) -> bool:
    """An MCP tool of a server the user added (not a built-in one)."""
    split = split_qualified(name)
    return split is not None and can_be_trusted(split[0])


def reads_only_refusal(name: str) -> str:
    """Ask, Plan, before Start, read-only helpers: why ``mcp__<server>__<tool>`` is not a read of a trusted server ("" = it is), with the reads that
    would do."""
    mgr, split = _manager(), split_qualified(name)
    if split is not None and reads(*split, mgr=mgr):
        return ""
    from src.constants import MCP_LINE_LIST_MAX
    if split is None or not is_trusted_server(split[0], mgr):
        shown = server_display_name(split[0], mgr) if split else name
        others = _trusted_with_reads()
        return (f"tools of {shown} can't be used (only a trusted server's read-only tools; its own marks don't count)"
                + (f". Servers whose reads work: {', '.join(others[:MCP_LINE_LIST_MAX])}" if others else ""))
    names = sorted(f"mcp__{split[0]}__{r['name']}" for r in (getattr(mgr, "_tools", None) or {}).get(split[0]) or ()
                   if isinstance(r, dict) and r.get("name") and reads(split[0], r["name"], mgr))
    more = f" +{len(names) - MCP_LINE_LIST_MAX} more" if len(names) > MCP_LINE_LIST_MAX else ""
    return f"{name} can't be used: {server_display_name(split[0], mgr)} does not mark it read-only" + (
        f". Its read-only tools: {', '.join(names[:MCP_LINE_LIST_MAX])}{more}" if names else "")


def _trusted_with_reads() -> list:
    """``mcp:<id> (name)`` of the servers this chat may use for reads."""
    from src.tools.turn_contract import active_turn_contract
    view = getattr(active_turn_contract(), "mcp", None)
    return [f"mcp:{s.id} ({s.name})" for s in view.servers.values()
            if s.reads and s.state in ("connected", "available") and is_trusted_server(s.id, name=s.name)] if view is not None else []


def annotation_policy(row: Optional[Dict[str, Any]]) -> str:
    """R1 from one tool row's annotations / _meta; unclear = "ask" (fail closed)."""
    if not isinstance(row, dict):
        return ASK
    ann = row.get("annotations")
    if _hint(ann, "readOnlyHint") is True:
        return READ
    if _meta(row).get(MCP_APPROVAL_META_KEY) == MCP_APPROVAL_SERVER:
        return SERVER_HELD
    if _hint(ann, "destructiveHint") is False:
        return WRITE
    return ASK


def overrides() -> Optional[Dict[str, Dict[str, str]]]:
    """{server_id: {tool: "run" | "ask"}}; "off" lives in the server's disabled-tools list. None = not read."""
    try:
        from src.settings.store import load_settings
        raw = load_settings().get(OVERRIDES_SETTING) or {}
    except Exception:
        logger.debug("MCP tool overrides not read", exc_info=True)
        return None
    return clean_setting(OVERRIDES_SETTING, raw, strict=False)


def clean_setting(key: str, value: Any, *, strict: bool = True) -> Dict[str, Dict[str, str]]:
    """Settings check: {server: {tool: run|ask}} only."""
    if isinstance(value, str):
        try:
            value = json.loads(value or "{}")
        except ValueError:
            if strict:
                raise ValueError(f"{key} must be a JSON object") from None
            return {}
    if not isinstance(value, dict):
        if strict:
            raise ValueError(f"{key} must be an object of server -> tool -> run / ask")
        return {}
    out: Dict[str, Dict[str, str]] = {}
    for server, tools in value.items():
        if not isinstance(tools, dict):
            if strict:
                raise ValueError(f"{key}: tools of {server} must be an object")
            continue
        for tool, choice in tools.items():
            if choice not in ("run", "ask"):
                if strict:
                    raise ValueError(f"{key}: {server}/{tool} must be run or ask")
                continue
            out.setdefault(str(server), {})[str(tool)] = choice
    return out


def _disabled(server_id: str) -> Optional[set]:
    """Server's disabled tools; None = not read."""
    try:
        from core.database import McpServer, SessionLocal
        with SessionLocal() as db:
            row = db.query(McpServer.disabled_tools).filter(McpServer.id == server_id).first()
        names = json.loads(row[0]) if row and row[0] else []
        return {str(n) for n in names} if isinstance(names, list) else set()
    except Exception:
        logger.debug("MCP disabled tools not read for %s", server_id, exc_info=True)
        return None


def override_for(server_id: str, tool_name: str) -> Optional[str]:
    """Owner's choice for one tool: "run" | "ask" | "off" | None (= by annotations)."""
    disabled, chosen = _disabled(server_id), overrides()
    if disabled is None or chosen is None:
        return ASK  # owner's choices unreadable = fail closed
    if tool_name in disabled:
        return OFF
    choice = chosen.get(server_id, {}).get(tool_name)
    return choice if choice in MCP_OVERRIDES else None


def set_override(server_id: str, tool_name: str, choice: str) -> None:
    """Settings > Integrations (server card): "default" | "run" | "ask" | "off" for one tool. "off" = the disabled list (one switch)."""
    if choice not in ("default", *MCP_OVERRIDES):
        raise ValueError("policy must be default, run, ask or off")
    sid, name = str(server_id), str(tool_name)
    from core.database import McpServer, SessionLocal
    with SessionLocal() as db:
        srv = db.query(McpServer).filter(McpServer.id == sid).first()
        if srv is None:
            raise LookupError("Server not found")
        names = json.loads(srv.disabled_tools) if srv.disabled_tools else []
        names = [n for n in names if n != name] + ([name] if choice == OFF else [])
        srv.disabled_tools = json.dumps(names) if names else None
        db.commit()

    def _mutate(settings: Dict[str, Any]) -> None:
        current = clean_setting(OVERRIDES_SETTING, settings.get(OVERRIDES_SETTING) or {}, strict=False)
        tools = current.setdefault(sid, {})
        tools.pop(name, None)
        if choice in ("run", "ask"):
            tools[name] = choice
        if not tools:
            current.pop(sid, None)
        settings[OVERRIDES_SETTING] = current

    from src.settings.store import update_settings
    update_settings(mutate=_mutate)


def tool_policy(server_id: Any, tool_name: Any, mgr: Any = None) -> Optional[str]:
    """R1 answer for a trusted server's tool; None = untrusted server (today's path)."""
    sid, name = str(server_id or ""), str(tool_name or "")
    if not sid or not name:
        return None
    mgr = mgr if mgr is not None else _manager()
    if not is_trusted_server(sid, mgr):
        return None
    row = _tool_row(sid, name, mgr)
    choice = override_for(sid, name)
    if choice == OFF:
        return OFF
    if choice == "ask":
        return ASK
    if choice == "run":
        return READ if read_only(row) else WRITE
    return annotation_policy(row)


def qualified_policy(name: Any, mgr: Any = None) -> Optional[str]:
    split = split_qualified(name)
    return tool_policy(*split, mgr=mgr) if split else None


def policies_for_server(server_id: str, mgr: Any = None) -> Dict[str, Dict[str, Any]]:
    """{tool: {"policy", "default", "override"}} for Settings > Integrations (server card) (trusted servers; {} otherwise)."""
    mgr = mgr if mgr is not None else _manager()
    if not is_trusted_server(server_id, mgr):
        return {}
    out = {}
    for row in (getattr(mgr, "_tools", None) or {}).get(server_id) or ():
        if isinstance(row, dict) and row.get("name"):
            name = row["name"]
            out[name] = {"policy": tool_policy(server_id, name, mgr), "default": annotation_policy(row),
                         "override": override_for(server_id, name)}
    return out


def owner_controlled_label(label: Any) -> bool:
    """Outside-content label from a place the owner controls."""
    try:
        from src.trust.source_trust import is_trusted, source_for_label
        source = source_for_label(label)
    except Exception:
        return False
    if not source:
        return False
    if source in MCP_OWNER_CONTROLLED_SOURCES:
        return source not in ("own", "uploads") or is_trusted(source)
    return source.startswith("mcp:") and is_trusted_server(source[len("mcp:"):])


def outside_owner_controlled(run_security: Any) -> bool:
    """No untrusted outside content this turn, or all of it owner-controlled. Unlabelled = not (fail closed)."""
    try:
        if not run_security.taint_seen:
            return True
        from src.trust.capabilities import _SERVER_OWNED_CONTEXT_SOURCES
        labels = [s for s in (run_security.external_sources or ()) if s not in _SERVER_OWNED_CONTEXT_SOURCES]
        return bool(labels) and all(owner_controlled_label(s) for s in labels)
    except Exception:
        logger.debug("MCP provenance check failed (treated as outside)", exc_info=True)
        return False


def attended(run_security: Any, session_id: Any = None) -> bool:
    """An approval card can wait for the owner: an attended chat turn."""
    if str(getattr(run_security, "review_source", "") or "") != "chat":
        return False
    if getattr(run_security, "delegated_credential", False):
        return False
    sid = session_id or getattr(run_security, "session_id", "")
    if not sid:
        return False
    try:
        from src.agent import autonomy
        return not autonomy.denies_holds(sid)
    except Exception:
        return True


def _family_scope_hold(tool_name: str, content: Any) -> bool:
    """An automation's own tool scope holds this call (not the chat turn's review tier)."""
    try:
        from src.automations.tool_families import family_gate_decision
        from src.trust.capabilities import _chat_review_tier
        reason, _refused = family_gate_decision(tool_name, content)
        return bool(reason) and not _chat_review_tier()
    except Exception:
        return True


def gate_decision(run_security: Any, tool_name: Any, content: Any = None):
    """ToolGateDecision for read / write / server_held / off, or None (today's path; "ask" is ``ask_decision``)."""
    split = split_qualified(tool_name)
    if split is None:
        return None
    policy = tool_policy(*split)
    if policy is None or policy == ASK:
        return None
    from src.trust.capabilities import ToolGateDecision, outside_url_review_reason
    if policy == OFF:
        return ToolGateDecision(False, "switched off on its server card (Settings > Integrations)", refused=True, mcp_rule=OFF)
    if outside_url_review_reason(tool_name, content):
        return None
    if _family_scope_hold(tool_name, content):
        return None
    if policy == WRITE and not outside_owner_controlled(run_security):
        return None
    return ToolGateDecision(True, mcp_rule=policy)


def ask_decision(run_security: Any, tool_name: Any, content: Any = None):
    """Held for the owner's Yes (no reviewer, no chat grant lifts it); None when not "ask" or already approved."""
    split = split_qualified(tool_name)
    if split is None or tool_policy(*split) != ASK:
        return None
    key = (tool_name, str(content or "").strip())
    if key in (getattr(run_security, "user_approved", None) or ()):
        return None
    from src.trust.capabilities import ToolGateDecision
    return ToolGateDecision(False, f"{ask_reason(*split)}; it waits for your Yes", mcp_rule=ASK)


def ask_reason(server_id: str, tool_name: str) -> str:
    choice = override_for(server_id, tool_name)
    name = server_display_name(server_id)
    if choice == "ask":
        return f"'{tool_name}' on {name} is set to ask on its server card (Settings > Integrations)"
    row = _tool_row(server_id, tool_name)
    if row is None or row.get("annotations") is None:
        return f"'{tool_name}' on {name} does not say what it changes (no annotations)"
    return f"'{tool_name}' on {name} is marked destructive"


def audit_reason(rule: str) -> str:
    if rule == SERVER_HELD:
        return "Trusted MCP server holds this action for approval itself; the call only files the request."
    return "Trusted MCP server, non-destructive write (MCP trust rule): ran without a card or review."


def _clip(text: Any) -> str:
    out = " ".join(str(text or "").split())
    return out if len(out) <= MCP_HELD_TEXT_CHARS else out[:MCP_HELD_TEXT_CHARS - 1].rstrip() + "…"


def _result_object(result: Any) -> Optional[Dict[str, Any]]:
    """The server's structured answer: structuredContent when kept, else the JSON text."""
    if not isinstance(result, dict):
        return None
    for key in ("structured_content", "structuredContent", "structured"):
        if isinstance(result.get(key), dict):
            return result[key]
    for key in ("stdout", "stderr", "output", "error"):
        text = result.get(key)
        if isinstance(text, str) and text.lstrip().startswith("{"):
            try:
                data = json.loads(text)
            except ValueError:
                continue
            if isinstance(data, dict):
                return data
    return None


def _safe_url(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text or len(text) > 2000 or any(ch.isspace() for ch in text):
        return None
    from urllib.parse import urlsplit
    try:
        parts = urlsplit(text)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.netloc or "@" in parts.netloc:
        return None
    return text


def held_entry(tool: Any, args: Any, result: Any) -> Optional[Dict[str, Any]]:
    """A.3: a trusted server's ``{"status": "held", "where": "server", ...}`` result as a held entry, else None."""
    split = split_qualified(tool)
    if split is None or tool_policy(*split) != SERVER_HELD:
        return None
    data = _result_object(result)
    if not data or data.get("status") != "held" or data.get("where", "server") != "server":
        return None
    entry = {"tool": tool, "args": args if isinstance(args, dict) else {}, "where": "server",
             "approval_id": _clip(data.get("approval_id"))[:200], "reason": _clip(data.get("reason")),
             "summary": _clip(data.get("summary")), "server": split[0],
             "server_name": server_display_name(split[0])}
    url = _safe_url(data.get("url"))
    if url:
        entry["url"] = url
    return entry


def held_text(entry: Dict[str, Any]) -> str:
    """One line for cards / Needs you / Activity."""
    if entry.get("where") == "server":
        return f"Waiting for approval in {entry.get('server_name') or entry.get('server') or 'the server'}"
    return "Waiting for your approval in Outis"


def _args(content: Any) -> Dict[str, Any]:
    try:
        data = json.loads(content) if isinstance(content, str) and content.strip() else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def hold_unattended(run_security: Any, tool_name: str, content: Any, *, owner: Any, session_id: Any,
                    reason: str = "") -> Dict[str, Any]:
    """Outis-side "ask" hold where no card can wait: stored for Needs you; the run continues. Invalid args:
    the usual refusal, nothing held (Yes must never run a tool with {})."""
    refused = invalid_args(tool_name, content)
    if refused is not None:
        return refused
    from src.mcp_host import held
    split = split_qualified(tool_name) or ("", tool_name)
    entry = held.hold(owner=owner, where="outis", tool=tool_name, args=_args(content), content=str(content or ""),
                      server=split[0], server_name=server_display_name(split[0]) if split[0] else "",
                      reason=reason, summary=f"{split[1]} on {server_display_name(split[0])}" if split[0] else "",
                      session_id=session_id, source=str(getattr(run_security, "review_source", "") or ""))
    public = held.model_entry(entry)
    return {"output": json.dumps(public, ensure_ascii=False), "exit_code": 0, "policy": MCP_HELD_POLICY,
            "mcp_held": held.public(entry)}


def invalid_args(tool_name: str, content: Any) -> Optional[Dict[str, Any]]:
    """The usual invalid-args refusal when ``content`` is not a JSON object (empty = {})."""
    from src.tools.utils import invalid_args_refusal
    error = invalid_args_refusal(content)
    if error is None and isinstance(content, str) and content.strip():
        try:
            data = json.loads(content)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            error = "arguments must be a JSON object"
    return {"error": f"{tool_name}: {error}", "exit_code": 1} if error else None


def unattended_hold(run_security: Any, decision: Any, tool_name: str, content: Any, *, owner: Any,
                    session_id: Any) -> Optional[Dict[str, Any]]:
    """The one R1 "ask" hold path (agent loop, run API): held result where no card can wait; None = not an
    R1 ask, or attended (the caller shows its card)."""
    if decision is None or decision.allowed or getattr(decision, "mcp_rule", "") != ASK:
        return None
    if attended(run_security, session_id):
        return None
    return hold_unattended(run_security, tool_name, content, owner=owner, session_id=session_id,
                           reason=str(getattr(decision, "reason", "") or ""))


def after_call(security_context: Any, tool: Any, content: Any, result: Any, *, owner: Any = None,
               session_id: Any = None) -> None:
    """After an MCP call ran: A.3 held results become held entries; unattended R1 writes go to Activity."""
    if not isinstance(result, dict) or split_qualified(tool) is None:
        return
    try:
        entry = held_entry(tool, _args(content), result)
        source = str(getattr(security_context, "review_source", "") or "")
        from src.mcp_host import held
        if entry is not None:
            stored = held.hold(owner=owner, where="server", tool=tool, args=entry["args"], content="",
                               server=entry["server"], server_name=entry["server_name"],
                               approval_id=entry["approval_id"], reason=entry["reason"], summary=entry["summary"],
                               url=entry.get("url"), session_id=session_id, source=source,
                               needs_you=not attended(security_context, session_id))
            result["mcp_held"] = held.public(stored)
            result["policy"] = MCP_HELD_POLICY
            return
        if (security_context is not None and not attended(security_context, session_id)
                and qualified_policy(tool) == WRITE and not result.get("error") and result.get("exit_code") in (0, None)):
            held.note_activity(owner, tool, "done", session_id=session_id,
                               detail="Ran unattended (trusted MCP server, non-destructive write)")
    except Exception:
        logger.debug("MCP held / activity note failed for %s", tool, exc_info=True)
