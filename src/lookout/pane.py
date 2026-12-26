"""Lookout on the focused pane; read-only, action cards run on Confirm."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid
from types import SimpleNamespace
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from src.lookout import config as lookout_config, log as lookout_log
from core.json_store import OwnerFileStore, register_owner_store
from src.constants import WIKI_TOOLS
from src.constants import (
    LOOKOUT_ASK_QUESTION_MAX, LOOKOUT_PANE_ARGS_MAX, LOOKOUT_PANE_DATA_CHARS,
    LOOKOUT_PANE_DIR, LOOKOUT_PANE_KEYS, LOOKOUT_PANE_KEEP, LOOKOUT_PANE_KINDS, LOOKOUT_PANE_MANUAL_CHARS,
    LOOKOUT_PANE_MAX_SUGGESTIONS,
    LOOKOUT_PANE_PRIOR_SHOWN, LOOKOUT_SIMILAR_VECTOR,
    LOOKOUT_PANE_READ_CHARS, LOOKOUT_PANE_TIMEOUT_SECONDS, LOOKOUT_PANE_VIEW_MAX,
    LOOKOUT_PANE_VIEWS_KEEP, LOOKOUT_REASON_MAX, LOOKOUT_TEXT_MAX, LOOKOUT_CONVO_SUBDIR,
)

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_BUSY: set = set()

# ── panes, areas ──────────────────────────────────────────────────────────

AREA_BY_PANE: Dict[str, str] = {
    "calendar-modal": "calendar",
    "todos-modal": "tasks",
    "email-lib-modal": "email",
    "doclib-modal": "library",
    "doc-panel": "document",
    "automations-modal": "automations",
    "research-overlay": "research",
    "project-panel": "project",
    "entities-modal": "entities",
    "memory-modal": "memory",
    "notes-panel": "notes",
    "settings-modal": "settings",
    "chat": "chat",
}

AREA_LABELS: Dict[str, str] = {
    "calendar": "Calendar", "tasks": "Tasks", "email": "Email", "library": "Library", "wiki": "Wiki page",
    "document": "Document", "automations": "Automations", "research": "Research", "entities": "Entities",
    "memory": "Memory", "skills": "Skills", "notes": "Notes", "settings": "Settings", "chat": "Chat",
    "project": "Project",
    "review": "System review",
    "other": "This window",
}

CONTEXT_FIELDS: Dict[str, Dict[str, Any]] = {
    "calendar": {"start": "date", "end": "date", "view": ("day", "week", "month", "agenda", "year", "list"),
                 "event_uid": "id", "list": "name"},
    "tasks": {"filter": ("today", "tomorrow", "upcoming", "overdue", "inbox", "all", "completed", "notes"),
              "list": "name", "task_id": "id"},
    "email": {"account": "name", "folder": "name", "uid": "id"},
    "library": {"tab": "word", "document_id": "id", "query": "text"},
    "wiki": {"tab": "word", "path": "path"},
    "document": {"document_id": "id"},
    "automations": {"automation_id": "id", "tab": "word"},
    "research": {"id": "id"},
    "entities": {"id": "id", "query": "text", "kind": "word"},
    "memory": {"mode": "word", "query": "text", "kind": "word"},
    "skills": {"mode": "word", "name": "name", "query": "text"},
    "notes": {"note_id": "id"},
    "settings": {"section": "word"},
    "chat": {"session_id": "id"},
    "project": {"project_id": "id", "tab": "word"},
    "other": {},
}

# Pane action cards: tool -> allowed actions. Never deletes, never sends mail.
ACTION_TOOLS: Dict[str, Dict[str, Optional[frozenset]]] = {
    "calendar": {"change_task": frozenset({"add", "update", "complete", "reopen"})},
    "tasks": {"change_task": frozenset({"add", "update", "complete", "reopen", "check_item", "uncheck_item"})},
    # never delete or junk
    "email": {"manage_email": frozenset({"favorite", "read", "unread", "done", "archive"}),
              "change_task": frozenset({"add"}),
              "file_to_wiki": frozenset({"file_email"})},
    "library": {"manage_documents": frozenset({"tidy", "comment_resolve"})},
    "document": {"manage_documents": frozenset({"tidy", "comment_resolve"})},
    "wiki": {"write_wiki": frozenset({"append", "set_props", "link"})},
    "automations": {"control_automation": frozenset({"run_now", "pause", "resume"})},
    "research": {"manage_research": frozenset({"dig", "draft", "pin"}),
                 "file_to_wiki": frozenset({"file_research"})},
    "entities": {"change_entity": frozenset({"update"}),
                 "entity_facts": frozenset({"add_fact", "edit_fact", "add_alias"}),
                 "link_entities": frozenset({"relate"})},
    "memory": {"manage_memory": frozenset({"add"})},
    "skills": {},
    # tool refuses secrets, approval/trust keys
    "settings": {"manage_settings": frozenset({"set"})},
    "chat": {"change_task": frozenset({"add"}), "manage_memory": frozenset({"add"}),
             "file_to_wiki": frozenset({"file_chat"})},
    "project": {"manage_project": frozenset({"file_to_wiki"}), "change_task": frozenset({"add"})},
    "review": {"manage_settings": frozenset({"set"}), "save_automation": frozenset({"create"}),
               "manage_skills": frozenset({"add"})},
    "other": {},
}
UNTRUSTED_READ_TOOLS = frozenset({"read_email", "list_emails", "read_chat", "manage_research"})
UNTRUSTED_READ_AREAS = frozenset({"email", "chat", "research", "library", "document", "entities", "memory",
                                  "project"})
_VAULT_READ_TOOLS = frozenset({"find_wiki"})

_ID_RE = re.compile(r"^[A-Za-z0-9_.:@+=-]{1,160}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?)?$")
_WORD_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def area_for(pane_id: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Area of focused pane (``other`` when none)."""
    pane_id = str(pane_id or "")
    ctx = context if isinstance(context, dict) else {}
    if pane_id.startswith("email-reader-"):
        return "email"
    area = AREA_BY_PANE.get(pane_id, "other")
    if area == "library" and str(ctx.get("tab") or "") == "wiki":
        return "wiki"
    if area == "memory" and str(ctx.get("mode") or "") == "skills":
        return "skills"
    return area


_MANUAL_WORD_FIELDS = ("view", "filter", "tab", "mode", "section", "kind")
_MANUAL_PANE_WORDS = {"calendar": "calendar your tasks", "document": "editor writing", "library": "library documents",
                      "tasks": "tasks add edit", "skills": "browse run skills"}


def load_manual_text(area: str, ctx: Optional[Dict[str, str]] = None) -> List[Dict[str, str]]:
    """pane's area guide = its best shipped manual sections (Where in the UI, Agent tools, the topic in view),
    bounded; never the user's vault copy, so edits can't steer Lookout."""
    from src.vault.manual import map as manual_map
    areas = manual_map.PANEL_AREAS.get(area, ())
    if not areas:
        return []
    words = " ".join([_MANUAL_PANE_WORDS.get(area) or AREA_LABELS.get(area, "")]
                     + [str((ctx or {}).get(k) or "") for k in _MANUAL_WORD_FIELDS])
    try:
        return manual_map.sections_for(areas, words, chars=LOOKOUT_PANE_MANUAL_CHARS, agent_tools=True)
    except Exception as exc:  # broken manual never blocks
        logger.warning("Lookout pane manual sections failed: %s", exc)
        return []


def _clean_value(kind: Any, value: Any) -> Optional[str]:
    if value is None or isinstance(value, (dict, list)):
        return None
    if isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text:
        return None
    if isinstance(kind, tuple):
        return text if text in kind else None
    if kind == "id":
        return text if _ID_RE.match(text) else None
    if kind == "date":
        return text if _DATE_RE.match(text) else None
    if kind == "word":
        return text if _WORD_RE.match(text) else None
    if kind in ("name", "text"):
        limit = 120 if kind == "name" else 200
        if _CTRL_RE.search(text):
            return None
        return text[:limit]
    if kind == "path":
        if _CTRL_RE.search(text) or len(text) > 300 or text.startswith(("/", "\\")) or "\\" in text:
            return None
        if any(part in ("..", ".") for part in text.split("/")):
            return None
        return text
    return None


def clean_context(area: str, context: Any) -> Dict[str, str]:
    """Only area's known fields, each type-checked."""
    fields = CONTEXT_FIELDS.get(area, {})
    ctx = context if isinstance(context, dict) else {}
    out: Dict[str, str] = {}
    for key, kind in fields.items():
        value = _clean_value(kind, ctx.get(key))
        if value is not None:
            out[key] = value
    return out


def _day(value: str) -> str:
    return value[:10]


def reads_for(area: str, ctx: Dict[str, str], *, session_id: str = "") -> List[Tuple[str, Dict[str, Any]]]:
    """Read calls loading what pane shows (from cleaned ids)."""
    if area == "calendar":
        from datetime import date, timedelta
        from core.timefmt import user_today
        start = _day(ctx.get("start") or user_today().isoformat())
        end = _day(ctx.get("end") or "")
        if not end:
            try:
                end = (date.fromisoformat(start) + timedelta(days=7)).isoformat()
            except ValueError:
                end = start
        if ctx.get("list"):
            return [("find_tasks", {"action": "agenda", "start": f"{start}T00:00:00",
                                      "end": f"{end}T23:59:59", "list": ctx["list"]}),
                    ("find_tasks", {"action": "unscheduled", "list": ctx["list"]})]
        return [("find_tasks", {"action": "agenda", "start": f"{start}T00:00:00",
                                  "end": f"{end}T23:59:59"}),
                ("find_tasks", {"action": "unscheduled"})]
    if area == "tasks":
        if ctx.get("task_id"):
            return [("find_tasks", {"action": "view", "id": ctx["task_id"]})]
        if ctx.get("list"):
            return [("find_tasks", {"action": "list", "list": ctx["list"]})]
        return [("find_tasks", {"action": ctx.get("filter") or "today"})]
    if area == "email":
        where = {k: ctx[k] for k in ("folder", "account") if ctx.get(k)}
        if ctx.get("uid"):
            return [("read_email", {"uid": ctx["uid"], **where})]
        return [("list_emails", {**where, "max_results": 20})]
    if area in ("library", "document"):
        if ctx.get("document_id"):
            return [("manage_documents", {"action": "read", "document_id": ctx["document_id"], "limit": 6000})]
        args: Dict[str, Any] = {"action": "list", "limit": 20}
        if ctx.get("query"):
            args["search"] = ctx["query"]
        return [("manage_documents", args)]
    if area == "wiki":
        if ctx.get("path"):
            return [("find_wiki", {"action": "read", "path": ctx["path"]})]
        return [("find_wiki", {"action": "map"})]
    if area == "automations":
        if ctx.get("automation_id"):
            return [("find_automations", {"action": "get", "automation_id": ctx["automation_id"]})]
        return [("find_automations", {"action": "list"})]
    if area == "research":
        if ctx.get("id"):
            return [("manage_research", {"action": "status", "id": ctx["id"]})]
        return [("manage_research", {"action": "list"})]
    if area == "entities":
        if ctx.get("id"):
            return [("find_entities", {"action": "get", "id": ctx["id"]})]
        if ctx.get("query"):
            return [("find_entities", {"action": "search", "query": ctx["query"]})]
        return [("find_entities", {"action": "list"})]
    if area == "memory":
        if ctx.get("query"):
            return [("manage_memory", {"action": "search", "text": ctx["query"]})]
        args = {"action": "list"}
        if ctx.get("kind") in ("fact", "pref", "rule", "target"):
            args["kind"] = ctx["kind"]
        return [("manage_memory", args)]
    if area == "skills":
        if ctx.get("name"):
            return [("manage_skills", {"action": "view", "name": ctx["name"]})]
        if ctx.get("query"):
            return [("manage_skills", {"action": "search", "query": ctx["query"]})]
        return [("manage_skills", {"action": "list"})]
    if area == "settings":
        if ctx.get("section"):
            return [("manage_settings", {"action": "list", "tab": ctx["section"]})]
        return [("manage_settings", {"action": "list"})]
    if area == "chat":
        sid = ctx.get("session_id") or session_id
        return [("read_chat", {"session_id": sid, "last": 20})] if sid else []
    if area == "project":
        if ctx.get("project_id"):
            return [("manage_project", {"action": "status", "id": ctx["project_id"]})]
        if ctx.get("tab") == "archived":
            return [("manage_project", {"action": "list", "status": "archived"})]
        return [("manage_project", {"action": "list"})]
    return []


def is_read_call(tool: str, args: Dict[str, Any]) -> bool:
    """True only when tool's capability table calls it pure read (fails closed)."""
    try:
        from src.trust.capabilities import ToolEffect, capabilities_for_action
        caps = capabilities_for_action(tool, json.dumps(args))
    except Exception:
        return False
    reads = {ToolEffect.READ_PUBLIC, ToolEffect.READ_WORKSPACE, ToolEffect.READ_PRIVATE,
             ToolEffect.BROKERED_NETWORK_READ}
    return bool(caps.known and caps.effects and not (set(caps.effects) - reads))


# ── running one tool call as the user ─────────────────────────────────────


async def run_tool(owner: str, session_id: str, tool: str, args: Dict[str, Any], *,
                   review_source: str) -> Dict[str, Any]:
    """One exact call via ``execute_tool_block`` as ``owner``; grant covers this call only."""
    from src.tools.runtime.authority import bind_request_authority
    from src.tools.runtime.journal import ActionJournal, bind_journal
    from src.agent.draft_cards.cards import _save_authority
    from src.automations.script_check import _tool_policy_and_disabled
    from src.trust.capabilities import ToolRunSecurityContext
    from src.tools.execution import ToolBlock, execute_tool_block
    from src.tools.impl.delegate import child_contract
    from src.tools.turn_contract import bind_turn_contract

    content = json.dumps(args, ensure_ascii=False)
    row = SimpleNamespace(request_authority_json=None, owner=owner or None, session_id=session_id, tool=tool)
    bound = _save_authority(row, content, tool)
    contract, kept, _ = child_contract([tool])
    if contract is None or tool not in kept:
        return {"error": f"The {tool} tool is not available.", "exit_code": 1, "blocked": True}
    pair = (tool, content.strip())
    security = ToolRunSecurityContext(review_source=review_source, owner=owner or None, session_id=session_id,
                                      reviewer_approved={pair}, user_approved={pair})
    with bind_request_authority(bound), bind_turn_contract(contract), bind_journal(ActionJournal(workspace=bound.workspace)):
        _desc, result = await execute_tool_block(
            ToolBlock(tool, content), session_id=session_id, owner=owner or None,
            disabled_tools=_tool_policy_and_disabled(), workspace=bound.workspace or None,
            security_context=security, request_authority=bound)
    return result if isinstance(result, dict) else {"output": str(result)}


def _read_untrusted(area: str, tool: str, args: Dict[str, Any], result: Any) -> bool:
    """Pane read may hold outside content; trusted source isn't."""
    try:
        from src.trust.source_trust import result_trusted
        if result_trusted(tool, result if isinstance(result, dict) else None, json.dumps(args)):
            return False
    except Exception:
        pass
    if area == "memory" and tool == "manage_memory" and isinstance(result, dict):
        try:
            from src.trust.capabilities import _memory_read_is_trusted
            return not _memory_read_is_trusted(tool, result, json.dumps(args))
        except Exception:
            return True
    if tool in UNTRUSTED_READ_TOOLS or area in UNTRUSTED_READ_AREAS:
        return True
    if tool in _VAULT_READ_TOOLS or area == "wiki":
        if not isinstance(result, dict):
            return True
        try:
            from src.trust.capabilities import _vault_read_is_trusted
            return not _vault_read_is_trusted(tool, result, json.dumps(args))
        except Exception:
            return True
    return False


def _result_text(result: Dict[str, Any]) -> Tuple[bool, str]:
    err = result.get("error")
    ok = not err and result.get("exit_code") in (None, 0) and not result.get("blocked")
    text = str(err or result.get("output") or result.get("result") or "")
    if not text:
        try:
            text = json.dumps({k: v for k, v in result.items() if k not in ("exit_code",)}, ensure_ascii=False,
                              default=str)
        except Exception:
            text = str(result)
    return ok, text


Reader = Callable[[str, str, str, Dict[str, Any]], Awaitable[Dict[str, Any]]]


async def _default_reader(owner: str, session_id: str, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
    return await run_tool(owner, session_id, tool, args, review_source="lookout window read")


async def load_pane_data(area: str, ctx: Dict[str, str], *, owner: str, session_id: str,
                         reader: Optional[Reader] = None) -> List[Dict[str, Any]]:
    """Run pane reads as ``owner``; non-pure reads never run."""
    reader = reader or _default_reader
    out: List[Dict[str, Any]] = []
    budget = LOOKOUT_PANE_DATA_CHARS
    for tool, args in reads_for(area, ctx, session_id=session_id):
        if not is_read_call(tool, args):
            out.append({"tool": tool, "args": args, "ok": False, "text": "Not a read; skipped.", "untrusted": False})
            continue
        read_sid = "lookout-pane" if area == "project" else session_id
        try:
            result = await reader(owner, read_sid, tool, args)
            ok, text = _result_text(result if isinstance(result, dict) else {"output": str(result)})
        except Exception as exc:
            logger.debug("Lookout pane read %s failed: %s", tool, exc)
            ok, text = False, f"Could not read: {str(exc)[:200]}"
        limit = max(0, min(LOOKOUT_PANE_READ_CHARS, budget))
        if len(text) > limit:
            text = text[:limit].rstrip() + "\n[...cut...]"
        budget -= len(text)
        out.append({"tool": tool, "args": args, "ok": ok, "text": text,
                    "untrusted": _read_untrusted(area, tool, args, result if ok else None)})
    return out


# ── prompt ────────────────────────────────────────────────────────────────

WIKI_TIDY_POINTER_LINE = ('- Wiki page whose wording, structure, links or folder could be better: a pointer may set '
                          '"tidy": true (adds a Tidy around this page button: an Organise run, each change undoable).')

REVIEW_TASK = "Put your view of the window in \"view\"."
ASK_TASK = "Put your answer to the user's QUESTION about this window in \"view\"."


def _actions_text(area: str) -> str:
    parts = []
    for tool, actions in sorted(lookout_config.allowed_actions(area).items()):
        parts.append(tool if actions is None else f"{tool} ({', '.join(sorted(actions))})")
    return "; ".join(parts) or "none (use tips and pointers)"


def request_text(area: str = "other", label: str = "", question: str = "") -> str:
    """What this pane check asks for (the system prompt is Lookout's one prompt)."""
    kinds = lookout_config.enabled_kinds("pane")
    if "action" in kinds and not lookout_config.allowed_actions(area):
        kinds = [k for k in kinds if k != "action"]
    label = label or AREA_LABELS.get(area, "this")
    lines = [(f"REQUEST: the user asks about the {label} window. " + ASK_TASK) if question
             else (f"REQUEST: window look at the {label} window. " + REVIEW_TASK),
             "Allowed kinds this time: " + (", ".join(kinds) or "none (empty suggestions list)") + "."]
    if "action" in kinds:
        lines.append("Allowed actions here: " + _actions_text(area) + ".")
    if area == "wiki" and "pointer" in kinds:
        lines.append(WIKI_TIDY_POINTER_LINE)
    if question:
        lines.append(f"QUESTION (the user): {question}")
    return "\n".join(lines)


def pane_subject(area: str, ctx: Dict[str, str], session_id: str = "") -> str:
    """One Lookout log per area and item (ids / paths); views and filters are pane state."""
    fields = CONTEXT_FIELDS.get(area, {})
    ids = [f"{k}={ctx[k]}" for k in sorted(ctx) if fields.get(k) in ("id", "path")]
    if area == "chat" and not ids and session_id:
        ids = [f"session_id={session_id}"]
    return "pane:" + area + (":" + "|".join(ids) if ids else "")


def _data_key(d: Dict[str, Any]) -> str:
    return f"[{d['tool']} {json.dumps(d['args'], ensure_ascii=False, sort_keys=True)}]"


def build_request(area: str, ctx: Dict[str, str], data: List[Dict[str, Any]], *,
                  label: str = "", question: str = "", tools: Optional[List[str]] = None,
                  manual: Optional[List[Dict[str, str]]] = None, builtin: bool = False,
                  knowledge: Optional[Dict[str, Any]] = None,
                  prior: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Messages of a first look (no log yet); ``pane_plan`` builds every look."""
    return pane_plan({}, {}, area, ctx, data, label=label, question=question, manual=manual,
                     builtin=builtin, knowledge=knowledge, prior=prior)["messages"]


def pane_plan(state: Dict[str, Any], convos: Dict[str, Any], area: str, ctx: Dict[str, str], data: List[Dict[str, Any]],
              *, label: str = "", question: str = "",
              manual: Optional[List[Dict[str, str]]] = None, builtin: bool = False,
              knowledge: Optional[Dict[str, Any]] = None, prior: Optional[List[Dict[str, Any]]] = None,
              session_id: str = "") -> Dict[str, Any]:
    """One look over this pane subject's Lookout log (src/lookout/convo.py): MANUAL (the area guide) once per log,
    then each look adds WINDOW STATE, card events, changed WINDOW DATA, new context and the request.
    ``state`` = owner's pane cards; ``convos`` = ``load_convos``. ``builtin``: ignore user instructions
    (parse-failure fallback); ``knowledge`` = context.load; ``prior`` = earlier cards of this area
    (``prior_cards``)."""
    from src.lookout import convo as lc
    from src.trust.prompt_security import HEADER_DEFAULT, untrusted_context_message
    subject = pane_subject(area, ctx, session_id)
    cur = convos.get(subject)
    why = lc.reset_reason(cur, subject=subject)
    fresh = bool(why)
    sent = [] if fresh else list(cur.get("sent") or [])
    prior = list(prior or [])
    lc.ensure_refs(state, prior)
    parts: List[str] = []
    if fresh:
        parts.append("\n\n".join(f"MANUAL ({m['id']}):\n{m['text']}" for m in manual or ())
                     or "MANUAL: none for this window.")
        if why != "first check":
            parts.append(lc.FRESH_LINE.format(why=why[:1].upper() + why[1:]))
        parts += prior_lines(prior)
    else:
        parts += lc.events(prior, dict(cur.get("cards") or {}))
    parts.append("WINDOW STATE: " + (json.dumps(ctx, ensure_ascii=False, sort_keys=True) if ctx else "{}"))
    delta: List[Dict[str, Any]] = [{"role": "user", "content": "\n\n".join(parts)}]
    seen_data = {} if fresh else dict(cur.get("data") or {})
    now_data: Dict[str, str] = {}
    blocks = []
    for d in data or []:
        key, body = _data_key(d), ("" if d.get("ok") else " (failed)") + f"\n{d.get('text') or ''}"
        now_data[key] = lc.line_key(body)
        blocks.append(key + (" unchanged since your last look" if seen_data.get(key) == now_data[key] else body))
    if blocks:
        delta.append({"role": "user", "content": untrusted_context_message(
            "window data", "\n\n".join(blocks), arm_tool_gate=False, header=HEADER_DEFAULT)["content"]})
    if knowledge:
        from src.lookout import context as lookout_context
        from src.lookout.core import _memories_message
        knowledge, new_keys = lc.unsent(knowledge, sent)
        sent += new_keys
        if knowledge.get("memories"):
            delta.append(_memories_message(knowledge["memories"],
                                           untrusted=knowledge.get("memories_untrusted", True)))
        delta += lookout_context.messages(knowledge)
    if (dt := lc.datetime_message()) is not None:
        delta.append(dt)
    delta += [{"role": "user", "content": request_text(area, label, question)}, lc.request_follows(), lc.json_now()]
    import copy
    return {"messages": [{"role": "system", "content": lc.system_prompt(builtin=builtin)}]
            + lc.history(None if fresh else cur) + copy.deepcopy(delta),
            "delta": delta, "base": lc.base_of(cur), "fresh_convo": lc.blank(subject) if fresh else None,
            "subject": subject, "cards": lc.snapshot(prior), "sent": sent, "data": now_data, "fresh": fresh}


def commit_look(owner: str, plan: Dict[str, Any], reply: str) -> bool:
    """The look joins its subject's log; oldest subjects past the cap dropped."""
    from src.constants import LOOKOUT_PANE_CONVOS_KEPT
    from src.lookout import convo as lc
    with _LOCK:
        convos = load_convos(owner)
        if not lc.commit(convos, plan["subject"], plan, reply):
            return False
        convos[plan["subject"]]["used"] = time.time()
        for old in sorted(convos, key=lambda k: convos[k].get("used") or 0)[:-LOOKOUT_PANE_CONVOS_KEPT]:
            convos.pop(old, None)
        _CONVOS.write(owner or "", {"owner": owner or "", "convos": convos})
        return True


# ── earlier cards ─────────────────────────────────────────────────────────

_PRIOR_STATUSES = frozenset({"new", "running", "done", "dismissed", "undone"})
_UNWANTED = frozenset({"dismissed", "undone"})
PRIOR_HEADS = (
    ("open", "STILL OPEN FROM AN EARLIER LOOK (update or withdraw by id; never add a copy):"),
    ("done", "DONE EARLIER HERE (don't suggest again):"),
    ("unwanted", "DISMISSED OR UNDONE BY THE USER HERE (not wanted: no rewording, not as another kind):"),
)


def _prior_group(card: Dict[str, Any]) -> str:
    status = card.get("status")
    return "open" if status == "new" else "unwanted" if status in _UNWANTED else "done"


def prior_cards(state: Dict[str, Any], area: str, session_id: str = "") -> List[Dict[str, Any]]:
    """Earlier cards of ``area`` (chat area: same chat); hidden link cards and failed runs left out."""
    return [c for c in state.get("suggestions", [])
            if c.get("area") == area and c.get("text") and not c.get("link")
            and c.get("status") in _PRIOR_STATUSES
            and (area != "chat" or str(c.get("session_id") or "") == str(session_id or ""))]


def prior_lines(prior: List[Dict[str, Any]]) -> List[str]:
    out = []
    for group, head in PRIOR_HEADS:
        rows = [c for c in prior if _prior_group(c) == group][-LOOKOUT_PANE_PRIOR_SHOWN:]
        if rows:
            out.append(head + "\n" + "\n".join(
                "- " + (f"{c['ref']}: " if group == "open" and c.get("ref") else "") + str(c["text"])[:120]
                for c in rows))
    return out


def _action_key(card: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    act = card.get("action")
    if not isinstance(act, dict) or not act.get("tool"):
        return None
    return str(act["tool"]), json.dumps(act.get("args") or {}, sort_keys=True, ensure_ascii=False)


def repeat_of(card: Dict[str, Any], prior: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Earlier card ``card`` repeats: same call, or same words (two actions: same call only)."""
    from src.lookout import core as lookout
    key = _action_key(card)
    if key is not None:
        hit = next((c for c in prior if _action_key(c) == key), None)
        if hit is not None:
            return hit
    others = [c for c in prior if not (key is not None and _action_key(c) is not None)]
    text = str(card.get("text") or "")
    if not text or not others:
        return None
    for c in others:
        if lookout.similar_text(text, str(c["text"])) or lookout.entity_repeat(text, str(c["text"])):
            return c
    vecs = lookout._vectors([text] + [str(c["text"]) for c in others])
    if not vecs:
        return None
    neg = lookout._sig(text).negative
    return next((c for c, v in zip(others, vecs[1:])
                 if lookout._cosine(vecs[0], v) >= LOOKOUT_SIMILAR_VECTOR
                 and lookout._sig(str(c["text"])).negative == neg), None)


def drop_repeats(cards: List[Dict[str, Any]], prior: List[Dict[str, Any]]):
    """-> (new cards, earlier open cards to show again, dropped cards)."""
    fresh: List[Dict[str, Any]] = []
    again: List[Dict[str, Any]] = []
    dropped: List[Dict[str, Any]] = []
    for card in cards:
        hit = repeat_of(card, prior + fresh)
        if hit is None:
            fresh.append(card)
        elif hit.get("status") == "new" and hit not in fresh:
            if all(a.get("id") != hit.get("id") for a in again):
                again.append(hit)
        elif hit not in fresh:
            dropped.append(card)
    return fresh, again, dropped


# ── output ────────────────────────────────────────────────────────────────


def _clip(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit].rstrip()


def _clip_view(value: Any) -> str:
    from src.models.text_helpers import strip_closed_think_blocks
    text = strip_closed_think_blocks(str(value or "")).strip()
    return text[:LOOKOUT_PANE_VIEW_MAX].rstrip()


def check_action(area: str, action: Any) -> Optional[Tuple[str, Dict[str, Any]]]:
    """``(tool, args)`` when call is on area allowlist, else None."""
    if not isinstance(action, dict):
        return None
    tool = str(action.get("tool") or "").strip()
    args = action.get("args")
    if not isinstance(args, dict):
        return None
    allowed = lookout_config.allowed_actions(area)
    if tool not in allowed:
        return None
    acts = allowed[tool]
    if acts is not None and str(args.get("action") or "") not in acts:
        return None
    if acts is None and "action" in args:
        return None
    try:
        text = json.dumps(args, ensure_ascii=False)
    except (TypeError, ValueError):
        return None
    if len(text) > LOOKOUT_PANE_ARGS_MAX:
        return None
    if is_read_call(tool, args):
        return None
    return tool, json.loads(text)


def _secret_key(key: str) -> bool:
    from src.settings import sections as settings_sections
    return (settings_sections.is_secret(key) or key.endswith("token")
            or key in ("app_public_url", "google_pse_cx")
            or any(t in key for t in ("api_key", "_key", "secret", "password")))


def _shown_value(value: Any) -> str:
    if value is True:
        return "on"
    if value is False:
        return "off"
    if value in ("", None):
        return "(empty)"
    text = str(value)
    return text if len(text) <= 80 else text[:77] + "..."


def setting_change(args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """``manage_settings`` set as confirm card shows it; None if not settable."""
    from src.settings.store import (
        AGENT_PROTECTED_SETTING_KEYS, DEFAULT_SETTINGS, RETIRED_SETTING_KEYS, load_settings,
    )
    from src.tools.settings import settings_link
    key = str(args.get("key") or "").strip()
    if (args.get("action") != "set" or "value" not in args or key not in DEFAULT_SETTINGS
            or key in AGENT_PROTECTED_SETTING_KEYS or key in RETIRED_SETTING_KEYS or _secret_key(key)):
        return None
    default = DEFAULT_SETTINGS[key]
    if isinstance(default, (dict, list)):
        return None
    value = args.get("value")
    # Settings page validation; refused -> no card.
    from src.settings import schema
    if schema.kind_of(key) == "bool" and not isinstance(value, bool):
        word = str(value).strip().lower()
        if word not in ("true", "on", "yes", "1", "enable", "enabled", "false", "off", "no", "0", "disable", "disabled"):
            return None
        value = word in ("true", "on", "yes", "1", "enable", "enabled")
    elif isinstance(value, str) and schema.kind_of(key) == "choice":
        choices = [c[0] for c in schema.CHOICES.get(key, ())]
        if choices and all(isinstance(c, int) and not isinstance(c, bool) for c in choices):
            try:
                value = int(value.strip())
            except ValueError:
                return None
    try:
        new = schema.validate(key, value)
    except (ValueError, TypeError, KeyError):
        return None
    try:
        old = load_settings().get(key, default)
    except Exception:
        old = default
    if new == old:
        return None
    link = settings_link(key) or {}
    labels = {v: label for v, label in schema.CHOICES.get(key, ())}
    return {"key": key, "label": link.get("label") or key, "tab": link.get("tab") or "", "old": old, "new": new,
            "old_text": labels.get(old) or _shown_value(old), "new_text": labels.get(new) or _shown_value(new)}


def parse_output(raw: Any, area: str) -> Tuple[str, List[Dict[str, Any]]]:
    """``(view, suggestions)``. Text without JSON object is the view."""
    from src.lookout.core import _extract_json, clean_reply
    raw = clean_reply(raw if isinstance(raw, str) else "")
    data = _extract_json(raw, keys=LOOKOUT_PANE_KEYS)
    if data is None:
        return _clip_view(raw), []
    view = _clip_view(data.get("view") or data.get("answer") or "")
    items = data.get("suggestions") if isinstance(data.get("suggestions"), list) else []
    out: List[Dict[str, Any]] = []
    for item in items:
        if len(out) >= LOOKOUT_PANE_MAX_SUGGESTIONS:
            break
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "").strip().lower()
        if kind not in LOOKOUT_PANE_KINDS or not lookout_config.kind_on(kind):
            continue
        text = _clip(item.get("text"), LOOKOUT_TEXT_MAX)
        reason = _clip(item.get("reason"), LOOKOUT_REASON_MAX)
        card: Dict[str, Any] = {"id": uuid.uuid4().hex[:12], "kind": kind, "text": text, "reason": reason,
                                "status": "new", "created": time.time()}
        if item.get("open"):
            card["_open"] = item.get("open")
        if kind == "action":
            # "run"/"with": "tool" key would parse as text tool call.
            proposed = ({"tool": item.get("run"), "args": item.get("with")} if item.get("run")
                        else item.get("action"))
            checked = check_action(area, proposed)
            if not checked:
                continue
            tool, args = checked
            if tool == "manage_settings":
                change = setting_change(args)
                if not change:
                    continue
                card["setting"] = change
                text = f"Change {change['label']}: {change['old_text']} -> {change['new_text']}"
            from src.tools.describe import describe_call
            card["action"] = {"tool": tool, "args": args}
            card["describe"] = describe_call(tool, json.dumps(args, ensure_ascii=False))
            card["text"] = text or card["describe"].get("asked") or tool
        elif not text:
            continue
        elif kind == "pointer" and item.get("setting"):
            from src.settings.store import DEFAULT_SETTINGS
            from src.tools.settings import settings_link
            key = str(item.get("setting") or "").strip()
            link = settings_link(key) if key in DEFAULT_SETTINGS else None
            if link:
                card["open_settings"] = {"tab": link["tab"], "keys": [key], "auto": False}
        elif kind == "pointer" and area == "wiki" and item.get("tidy") is True:
            card["open_tidy"] = True
        out.append(card)
    return view, out


# ── state ─────────────────────────────────────────────────────────────────


def _file_name(okey: str) -> str:
    return hashlib.sha1(("owner:" + okey).encode("utf-8")).hexdigest()[:20] + ".json"


_STATE = OwnerFileStore(lambda: LOOKOUT_PANE_DIR, _file_name, owner_field="owner", ensure_ascii=False)
register_owner_store("lookout_pane", _STATE)
_CONVOS = OwnerFileStore(lambda: os.path.join(LOOKOUT_PANE_DIR, LOOKOUT_CONVO_SUBDIR), _file_name,
                         owner_field="owner", ensure_ascii=False, backup=False)
register_owner_store("lookout_pane_convos", _CONVOS)


def load_convos(owner: str) -> Dict[str, Any]:
    data = _CONVOS.read(owner or "")
    if not isinstance(data, dict) or data.get("owner", "") != (owner or ""):
        return {}
    return dict(data.get("convos") or {})


def _path(owner: str) -> str:
    return _STATE.path(owner or "")


def _load(owner: str) -> Dict[str, Any]:
    data = _STATE.read(owner or "")
    if data and data.get("owner", "") == (owner or ""):
        data.setdefault("suggestions", [])
        data.setdefault("views", [])
        return data
    return {"owner": owner or "", "suggestions": [], "views": []}


def _save(owner: str, state: Dict[str, Any]) -> None:
    state["suggestions"] = list(state.get("suggestions") or [])[-LOOKOUT_PANE_KEEP:]
    state["views"] = list(state.get("views") or [])[-LOOKOUT_PANE_VIEWS_KEEP:]
    _STATE.write(owner or "", state)


def _update(owner: str, fn: Callable[[Dict[str, Any]], Any]):
    with _LOCK:
        state = _load(owner)
        out = fn(state)
        _save(owner, state)
        return out


def public_card(card: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in card.items() if k not in ("owner", "_undo")}


def find(owner: str, sug_id: str) -> Optional[Dict[str, Any]]:
    for card in _load(owner).get("suggestions", []):
        if card.get("id") == sug_id:
            return card
    return None


def add_link_action(owner: str, area: str, action: Dict[str, Any], *, text: str,
                    session_id: str = "") -> Optional[Dict[str, Any]]:
    """Card link's one-tap action, stored as a hidden action card -> {"id", "label"}. Same allowlist and Confirm as
    action cards; None when the area does not allow it."""
    from src.tools.describe import describe_call
    checked = check_action(area, action)
    if not checked:
        return None
    tool, args = checked
    card = {"id": uuid.uuid4().hex[:12], "kind": "action", "text": _clip(text, LOOKOUT_TEXT_MAX), "reason": "",
            "status": "new", "created": time.time(), "area": area, "pane": "", "link": True,
            "session_id": session_id, "untrusted": False, "action": {"tool": tool, "args": args},
            "describe": describe_call(tool, json.dumps(args, ensure_ascii=False))}
    _update(str(owner or ""), lambda st: st.setdefault("suggestions", []).append(card))
    return {"id": card["id"], "label": text.split(":", 1)[0], "text": card["text"], "describe": card["describe"]}


def find_view(owner: str, view_id: str) -> Optional[Dict[str, Any]]:
    """Stored view/answer for Send to chat."""
    for view in _load(owner).get("views", []):
        if view.get("id") == view_id:
            return view
    return None


# ── a pane run ────────────────────────────────────────────────────────────


def _model_session(sess) -> Any:
    """Chat whose model Lookout falls back to; stand-in when none open."""
    if sess is not None:
        return sess
    return SimpleNamespace(id="lookout-pane", endpoint_url="", model="", headers=None, history=[])


def _answered(raw: Any) -> bool:
    """Pane reply usable: JSON or prose left after tool calls."""
    from src.lookout.core import clean_reply
    return bool(clean_reply(raw))


async def look(owner: str, pane: Dict[str, Any], context: Any, *, question: str = "", sess=None,
               incognito: bool = False, reader: Optional[Reader] = None, call=None,
               timeout: Optional[float] = None, auto: bool = False) -> Dict[str, Any]:
    """One look at focused pane: view or answer (``question``). Returns {"ok", "area", ..., "suggestions",
    "untrusted"} or {"ok": False, "error"}. ``auto`` skipped unless area in "Review on open"."""
    from src.lookout import core as lookout
    from src.tools.describe import tool_title
    if lookout.in_lookout():
        return {"ok": False, "error": "Lookout can't ask itself."}
    if not lookout.enabled():
        return {"ok": False, "error": "Lookout is off (Settings > Lookout)."}
    pane = pane if isinstance(pane, dict) else {}
    pane_id = str(pane.get("id") or "chat")
    raw_ctx = context if isinstance(context, dict) else {}
    area = area_for(pane_id, raw_ctx)
    ctx = clean_context(area, raw_ctx)
    if area == "chat" and incognito:
        return {"ok": False, "error": "Lookout does not look at incognito chats."}
    if auto and (question or area not in lookout_config.pane_auto()):
        return {"ok": False, "skipped": True, "area": area, "error": ""}
    if timeout is None:
        timeout = min(LOOKOUT_PANE_TIMEOUT_SECONDS, lookout_config.budget("lookout_timeout_seconds"))
    question = _clip(question, LOOKOUT_ASK_QUESTION_MAX)
    label = AREA_LABELS.get(area, "This window")
    model_sess = _model_session(sess)
    session_id = str(getattr(sess, "id", "") or "")
    key = str(owner or "")
    with _LOCK:
        if key in _BUSY:
            return {"ok": False, "error": "Lookout is already looking; try again when it is done."}
        _BUSY.add(key)
    try:
        manual_secs = load_manual_text(area, ctx)
        data = await load_pane_data(area, ctx, owner=owner, session_id=session_id or "lookout-pane", reader=reader)
        untrusted = any(d.get("untrusted") for d in data)
        knowledge = await _knowledge(owner, area, label, ctx, question, sess, manual_secs)
        if knowledge:
            untrusted = untrusted or bool(knowledge.get("untrusted") or knowledge.get("memories_untrusted"))
        mode = "ask" if question else "pane"
        custom = lookout_config.instructions(mode)[1]
        from src.lookout import convo as lookout_convo
        import copy
        st0 = _update(key, lambda st: (lookout_convo.ensure_refs(st), copy.deepcopy(st))[1])
        prior = prior_cards(st0, area, session_id)
        raw = ""
        plan: Dict[str, Any] = {}
        for builtin in ((False, True) if custom else (False,)):
            plan = pane_plan(st0, load_convos(key), area, ctx, data, label=label, question=question, manual=manual_secs,
                             builtin=builtin, knowledge=knowledge, prior=prior, session_id=session_id)
            messages = plan["messages"]
            try:
                async with asyncio.timeout(timeout):
                    raw = await (call(model_sess, owner, messages) if call
                                 else lookout._call_model(model_sess, owner, messages, model_wait="never",
                                                          timeout=timeout, check=_answered))
            except TimeoutError:
                return {"ok": False, "error": lookout.failure_text(TimeoutError(), timeout)}
            except Exception as exc:
                logger.warning("Lookout pane look failed: %s", exc)
                lookout_log.record(owner, "error", where=area, text=f"Window look failed: {lookout.failure_text(exc)}")
                return {"ok": False, "error": f"Lookout could not answer: {lookout.failure_text(exc)}"}
            if isinstance(raw, dict):
                untrusted = untrusted or lookout.result_untrusted(raw)
                raw = raw.get("text") or ""
            if builtin or lookout._extract_json(raw if isinstance(raw, str) else "", keys=LOOKOUT_PANE_KEYS) is not None:
                break
            lookout_log.record(owner, "fallback", where=area,
                               text=f"{lookout_config.MODE_LABELS[mode]}: no JSON with your instructions; "
                                    "used the built-in ones.")
        view, cards = parse_output(raw, area)
        updates, withdraws = lookout_convo.parse_ops(
            lookout._extract_json(lookout.clean_reply(raw if isinstance(raw, str) else ""), keys=LOOKOUT_PANE_KEYS))
        if not view and not cards and not updates and not withdraws:
            return {"ok": False, "error": "Lookout returned no answer."}
        cards, again, dropped = await asyncio.to_thread(drop_repeats, cards, prior)
        for card in dropped:
            lookout_log.record(owner, "repeat", kind=card["kind"], where=area, text=card["text"])
        again_ids = {c["id"] for c in again}
        run_id = uuid.uuid4().hex[:12]
        for card in cards:
            card.update({"area": area, "pane": pane_id, "untrusted": untrusted,
                         "session_id": session_id, "question": question, "run": run_id})
            if card.pop("open_tidy", None) and ctx.get("path"):
                card["open_tidy"] = {"path": ctx["path"]}
            raw_open = card.pop("_open", None)
            if raw_open:
                from src.lookout import links as lookout_links
                await asyncio.to_thread(lookout_links.attach, owner, card, raw_open, where=area,
                                        session_id=session_id)
        # Keep view/answer for untrusted flag.
        view_rec = ({"id": uuid.uuid4().hex[:12], "view": view, "question": question, "area": area,
                     "label": label, "pane": pane_id, "untrusted": untrusted, "created": time.time(),
                     "run": run_id}
                    if view else None)

        revised: List[tuple] = []
        prior_ids = {c.get("id") for c in prior}

        def _store(st):
            shown = []
            mine = [c for c in st.setdefault("suggestions", []) if c.get("id") in prior_ids]
            for card, op, detail in lookout_convo.apply_ops(mine, updates, withdraws):
                card.update({"run": run_id, "pane": pane_id})
                revised.append((card, op, detail))
            for c in st["suggestions"]:
                if c.get("id") in again_ids and c.get("status") == "new":
                    c.update({"run": run_id, "pane": pane_id})
            st["suggestions"].extend(cards)
            lookout_convo.ensure_refs(st)
            if view_rec:
                st.setdefault("views", []).append(view_rec)
            shown = [public_card(c) for c in st["suggestions"]
                     if c.get("run") == run_id and c.get("id") not in {x["id"] for x in cards}]
            return shown
        shown_again = _update(key, _store)
        commit_look(key, plan, lookout_convo.reply_text(raw))
        for card, op, detail in revised:
            lookout_log.record(owner, op, card=card["id"], kind=card["kind"], where=area,
                               text=f"{card['text']} ({detail})")
        if view_rec:
            lookout_log.record(owner, "said", card=view_rec["id"], kind="answer" if question else "view",
                               where=area, text=view)
        for card in cards:
            lookout_log.record(owner, "offered", card=card["id"], kind=card["kind"], where=area, text=card["text"])
        return {"ok": True, "area": area, "label": label, "pane": pane_id, "context": ctx,
                "labels": lookout_config.labels(),
                "view_id": view_rec["id"] if view_rec else "",
                "manual": [m["id"] for m in manual_secs],
                "question": question, "view": view,
                "reads": [{"tool": d["tool"], "title": tool_title(d["tool"]), "ok": d["ok"]} for d in data],
                "suggestions": shown_again + [public_card(c) for c in cards], "untrusted": untrusted}
    finally:
        with _LOCK:
            _BUSY.discard(key)


_QUERY_FIELDS = ("path", "search", "query", "folder", "tag", "section", "view", "filter", "tab", "mode", "list")


async def _knowledge(owner: str, area: str, label: str, ctx: Dict[str, str], question: str, sess,
                     manual_secs: List[Dict[str, str]]) -> Optional[Dict[str, Any]]:
    """Memories / wiki / manual relevant to question, pane and open chat."""
    from src.lookout import context as lookout_context
    from src.lookout import core as lookout
    rows: List[Dict[str, Any]] = []
    manager = lookout._MANAGERS.get("memory")
    if manager is not None:
        try:
            rows = [m for m in manager.load(owner=owner) or [] if isinstance(m, dict)]
        except Exception as exc:
            logger.debug("Lookout pane: memories not listed: %s", exc)
    words = " ".join([question, label] + [str(ctx.get(k) or "").replace("/", " ").replace(".md", "")
                                           for k in _QUERY_FIELDS])
    history = list(getattr(sess, "history", None) or [])[-6:] if area == "chat" else []
    query = lookout_context.query_text(history, extra=words)
    try:
        return await lookout_context.gather(owner, query, rows=rows, skip_manual=[m["id"] for m in manual_secs],
                                            session_id=lookout._sid_of(sess) if area == "chat" else None)
    except Exception as exc:
        logger.warning("Lookout pane context not loaded: %s", exc)
        return None


def dismiss(owner: str, sug_id: str) -> bool:
    def _do(st):
        for card in st.get("suggestions", []):
            if card.get("id") == sug_id:
                was = card.get("status")
                if was != "dismissed":
                    card["status"] = "dismissed"
                    card["was"] = was
                return {"kind": card.get("kind"), "area": card.get("area"), "was": was}
        return None
    done = _update(str(owner or ""), _do)
    if done and done["was"] == "new":
        lookout_log.record(owner, "dismissed", card=sug_id, kind=done["kind"], where=done["area"] or "")
    return bool(done)


def restore(owner: str, sug_id: str) -> Optional[Dict[str, Any]]:
    """Undo dismissed pane card; done action never runs twice."""
    def _do(st):
        for card in st.get("suggestions", []):
            if card.get("id") == sug_id and card.get("status") == "dismissed":
                was = card.pop("was", None) or "new"
                card["status"] = was if was in ("new", "done", "failed", "undone") else "failed"
                return public_card(card)
        return None
    card = _update(str(owner or ""), _do)
    if card:
        lookout_log.record(owner, "restored", card=sug_id, kind=card.get("kind") or "", where=card.get("area") or "")
    return card


def last_result(owner: str, pane_id: str) -> Optional[Dict[str, Any]]:
    """Latest look at ``pane_id`` as shown."""
    st = _load(str(owner or ""))
    runs = [(v.get("created") or 0, v.get("run"), v) for v in st.get("views", [])
            if v.get("pane") == pane_id and v.get("run")]
    runs += [(c.get("created") or 0, c.get("run"), None) for c in st.get("suggestions", [])
             if c.get("pane") == pane_id and c.get("run")]
    if not runs:
        return None
    _created, run, _ = max(runs, key=lambda r: r[0])
    view = next((v for v in st.get("views", []) if v.get("run") == run), None) or {}
    cards = [public_card(c) for c in st.get("suggestions", [])
             if c.get("run") == run and c.get("status") != "dismissed"]
    if not view and not cards:
        return None
    return {"ok": True, "pane": pane_id, "label": view.get("label") or "", "view": view.get("view") or "",
            "view_id": view.get("id") or "", "view_sent_to": view.get("sent_to") or "",
            "question": view.get("question") or "", "suggestions": cards,
            "untrusted": bool(view.get("untrusted")), "restored": True}


def mark_sent(owner: str, item_id: str, target_name: str, *, view: bool = False) -> None:
    """card/view sent to chat shows ``sent_to``, no second Send."""
    key = "views" if view else "suggestions"

    def _do(st):
        for item in st.get(key, []):
            if item.get("id") == item_id:
                item["sent_to"] = str(target_name or "")[:80]
    _update(str(owner or ""), _do)


async def run_action(owner: str, sug_id: str, *, confirmed: bool, session_id: str = "",
                     runner=None) -> Dict[str, Any]:
    """Run action card's call once after Confirm.
    KeyError: no card; ValueError: unconfirmed, not action, used."""
    if not confirmed:
        raise ValueError("Confirm first: an action runs only after you confirm it.")
    key = str(owner or "")

    def _claim(st):
        for card in st.get("suggestions", []):
            if card.get("id") != sug_id:
                continue
            if card.get("kind") != "action" or not isinstance(card.get("action"), dict):
                raise ValueError("Only an action card can run.")
            if card.get("status") != "new":
                raise ValueError("This action was already used.")
            card["status"] = "running"
            return dict(card)
        raise KeyError(sug_id)
    card = _update(key, _claim)
    checked = check_action(str(card.get("area") or ""), card.get("action"))
    sid = session_id or str(card.get("session_id") or "") or "lookout-pane"
    try:
        if not checked:
            raise ValueError("That action is not allowed here.")
        tool, args = checked
        if tool == "manage_settings" and isinstance(card.get("setting"), dict):
            fresh = setting_change(args)
            if fresh:
                card["setting"] = {**card["setting"], "old": fresh["old"], "old_text": fresh["old_text"]}
        result = await (runner(owner, sid, tool, args) if runner
                        else run_tool(owner, sid, tool, args, review_source="lookout action"))
        ok, text = _result_text(result if isinstance(result, dict) else {"output": str(result)})
    except ValueError:
        _update(key, lambda st: [c.update({"status": "new"}) for c in st["suggestions"] if c.get("id") == sug_id])
        raise
    except Exception as exc:
        ok, text = False, str(exc)[:300]
    except BaseException:
        try:
            _update(key, lambda st: [c.update({"status": "failed", "result": "Stopped before it finished."})
                                     for c in st["suggestions"] if c.get("id") == sug_id])
        except Exception:
            logger.warning("Lookout pane: could not reset card %s after a cancel", sug_id)
        raise
    status = "done" if ok else "failed"
    outcome = action_outcome(tool, args, result, text) if ok and checked else {"summary": plain_result(text)}
    if ok and checked and tool == "manage_settings" and isinstance(card.get("setting"), dict) \
            and not outcome.get("undo"):
        outcome["undo"] = {"tool": tool, "args": {"action": "set", "key": card["setting"]["key"],
                                                  "value": card["setting"].get("old")}}
    fields = {"status": status, "result": text[:600], "summary": outcome["summary"]}
    if outcome.get("open"):
        fields["open"] = outcome["open"]
    if outcome.get("undo"):
        fields["_undo"] = outcome["undo"]
        fields["can_undo"] = True
    _update(key, lambda st: [c.update(fields) for c in st["suggestions"] if c.get("id") == sug_id])
    out = {"ok": ok, "status": status, "result": text[:1200], "summary": outcome["summary"],
           "open": outcome.get("open"), "can_undo": bool(outcome.get("undo"))}
    link = _settings_target(result) if ok else None
    if link:
        out["open_settings"] = link
    if ok and card.get("setting"):
        out["setting"] = card["setting"]
    if ok and isinstance(result, dict) and isinstance(result.get("settings_changed"), list):
        out["settings_changed"] = result["settings_changed"]
    lookout_log.record(owner, "ran" if ok else "failed", card=sug_id, kind="action",
                       where=str(card.get("area") or ""), text="" if ok else text)
    return out


_INVERSE: Dict[str, Dict[str, str]] = {
    "change_task": {"complete": "reopen", "reopen": "complete", "check_item": "uncheck_item",
                     "uncheck_item": "check_item", "add": "delete"},
    "manage_email": {"read": "unread", "unread": "read"},
    "control_automation": {"pause": "resume", "resume": "pause"},
    "manage_documents": {"comment_resolve": "comment_reopen"},
}
_TASK_VERB = {"add": "Added task", "update": "Updated task", "complete": "Completed task",
              "reopen": "Reopened task", "check_item": "Checked an item in", "uncheck_item": "Unchecked an item in"}
_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_ID_NOTE_RE = re.compile(r"\s*\((?:list |task )?id: [^)]*\)")


def plain_result(text: str) -> str:
    """Tool output as one human line."""
    text = str(text or "")
    if text.lstrip().startswith("{"):
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            msg = next((data[k] for k in ("response", "result", "message", "results")
                        if isinstance(data.get(k), str) and data[k].strip()), "")
            text = msg or text
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    line = _MD_LINK_RE.sub(r"\1", line)
    line = _ID_NOTE_RE.sub("", line)
    return line[:300]


_OPEN_BY_TOOL: Dict[str, Tuple[str, Tuple[str, ...], Tuple[str, ...]]] = {
    "change_task": ("task", ("id",), ("id", "task_id")),
    "manage_memory": ("memory", ("memory_id",), ("memory_id", "id")),
    "manage_documents": ("document", ("doc_id", "document_id"), ("document_id", "doc_id", "id")),
    **{t: ("entity", ("entity_id",), ("id", "entity_id")) for t in ("change_entity", "entity_facts", "link_entities")},
    "manage_research": ("research", ("project_id",), ("project_id", "id")),
    "save_automation": ("automation", ("automation_id",), ("automation_id",)),
    "automation_settings": ("automation", (), ("automation_id",)),
    "control_automation": ("automation", (), ("automation_id",)),
}
_OPEN_LINK_RE = re.compile(r"\]\(#(todo|note|memory|document|entity|automation|email)-([A-Za-z0-9_.:@+=%-]{1,200})\)")
_OPEN_LINK_KIND = {"todo": "task"}
_GONE_ACTIONS = frozenset({"delete", "remove", "trash", "purge"})
_EMAIL_OPEN_ACTIONS = frozenset({"read", "unread", "favorite"})


def _open_target(tool: str, action: str, args: Dict[str, Any], res: Dict[str, Any], text: str) -> Optional[Dict[str, str]]:
    if action in _GONE_ACTIONS:
        return None
    if tool in WIKI_TOOLS:
        page = res.get("page") if isinstance(res.get("page"), dict) else {}
        path = str(page.get("path") or args.get("path") or args.get("page") or "").strip()
        return {"kind": "wiki", "id": path} if path else None
    if tool == "manage_email":
        uids = args.get("uids") if isinstance(args.get("uids"), list) else [args.get("uids") or args.get("uid")]
        uids = [str(u).strip() for u in uids if str(u or "").strip()]
        if action in _EMAIL_OPEN_ACTIONS and len(uids) == 1:
            ref = f"{args.get('folder') or 'INBOX'}:{uids[0]}"
            return {"kind": "email", "id": ref + (f":{args['account']}" if args.get("account") else "")}
        return None
    spec = _OPEN_BY_TOOL.get(tool)
    if spec:
        kind, res_keys, arg_keys = spec
        for key in res_keys:
            if res.get(key):
                return {"kind": kind, "id": str(res[key])}
        for key in arg_keys:
            if args.get(key):
                return {"kind": kind, "id": str(args[key])}
    m = _OPEN_LINK_RE.search(str(text or ""))
    if m:
        return {"kind": _OPEN_LINK_KIND.get(m.group(1), m.group(1)), "id": m.group(2)}
    return None


def action_outcome(tool: str, args: Dict[str, Any], result: Any, text: str) -> Dict[str, Any]:
    """``{"summary", "open"?, "undo"?}`` for a ran call; ``undo`` stays server-side."""
    res = result if isinstance(result, dict) else {}
    action = str(args.get("action") or "")
    out: Dict[str, Any] = {"summary": plain_result(text)}
    target = {k: args[k] for k in ("id", "task_id", "automation_id", "uid", "uids", "folder", "account", "title", "item", "list",
                                   "memory_id", "document_id", "comment_id")
              if k in args}
    opened = _open_target(tool, action, args, res, text)
    if opened:
        out["open"] = opened
    if tool == "change_task":
        task_id = str(res.get("id") or args.get("id") or args.get("task_id") or "")
        title = str(args.get("title") or args.get("new_title") or "").strip()
        if action in _TASK_VERB and title:
            out["summary"] = f'{_TASK_VERB[action]} "{title[:120]}"'
        if action == "add":
            if task_id:
                out["undo"] = {"tool": tool, "args": {"action": "delete", "id": task_id}}
            return out
        if action == "update":
            previous = res.get("previous")
            if task_id and isinstance(previous, dict) and previous:
                out["undo"] = {"tool": tool, "args": {**previous, "action": "update", "id": task_id}}
            return out
        if task_id:
            target = {**{k: v for k, v in target.items() if k != "title"}, "id": task_id}
    if tool == "save_automation" and action == "create" and res.get("automation_id"):
        out["undo"] = {"tool": "control_automation",
                       "args": {"action": "delete", "automation_id": str(res["automation_id"])}}
        return out
    if tool == "manage_skills" and action == "add":
        made = re.search(r"Created skill `([^`]{1,120})`", str(res.get("results") or text or ""))
        if made:
            out["undo"] = {"tool": tool, "args": {"action": "delete", "name": made.group(1)}}
        return out
    inverse = _INVERSE.get(tool, {}).get(action)
    if inverse and target:
        out["undo"] = {"tool": tool, "args": {**target, "action": inverse}}
    return out


async def undo_action(owner: str, sug_id: str, *, session_id: str = "", runner=None) -> Dict[str, Any]:
    """Run done card's inverse once. KeyError: no card; ValueError: nothing to undo."""
    key = str(owner or "")

    def _claim(st):
        for card in st.get("suggestions", []):
            if card.get("id") != sug_id:
                continue
            undo = card.get("_undo")
            if card.get("status") != "done" or not isinstance(undo, dict):
                raise ValueError("Nothing to undo here.")
            card["status"] = "undoing"
            return dict(card)
        raise KeyError(sug_id)
    card = _update(key, _claim)
    undo = card["_undo"]
    sid = session_id or str(card.get("session_id") or "") or "lookout-pane"
    try:
        result = await (runner(owner, sid, undo["tool"], undo["args"]) if runner
                        else run_tool(owner, sid, undo["tool"], undo["args"], review_source="lookout action"))
        ok, text = _result_text(result if isinstance(result, dict) else {"output": str(result)})
    except Exception as exc:
        ok, text = False, str(exc)[:300]
    except BaseException:
        try:
            _update(key, lambda st: [c.update({"status": "done"}) for c in st["suggestions"] if c.get("id") == sug_id])
        except Exception:
            logger.warning("Lookout pane: could not reset card %s after a cancelled undo", sug_id)
        raise
    if ok:
        fields = {"status": "undone", "summary": "Undone: " + str(card.get("summary") or ""), "can_undo": False}
        _update(key, lambda st: [(c.update(fields), c.pop("_undo", None), c.pop("open", None))
                                 for c in st["suggestions"] if c.get("id") == sug_id])
    else:
        _update(key, lambda st: [c.update({"status": "done"}) for c in st["suggestions"] if c.get("id") == sug_id])
    lookout_log.record(owner, "undone" if ok else "failed", card=sug_id, kind="action",
                       where=str(card.get("area") or ""), text="" if ok else text)
    out = {"ok": ok, "status": "undone" if ok else "done", "summary": fields["summary"] if ok else "",
           "error": "" if ok else plain_result(text)}
    if ok and isinstance(result, dict) and isinstance(result.get("settings_changed"), list):
        out["settings_changed"] = result["settings_changed"]
    return out


def _settings_target(result: Any) -> Optional[Dict[str, Any]]:
    """manage_settings result target -> {"tab", "keys", "auto"}."""
    if not isinstance(result, dict):
        return None
    if result.get("ui_event") == "open_panel" and result.get("panel") == "settings":
        keys = [str(k) for k in (result.get("setting_keys") or [])][:12]
        return {"tab": str(result.get("settings_tab") or ""), "keys": keys, "auto": True}
    link = result.get("settings_link")
    if isinstance(link, dict) and link.get("key"):
        return {"tab": str(link.get("tab") or ""), "keys": [str(link["key"])], "auto": False}
    return None
