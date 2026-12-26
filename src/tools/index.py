"""RAG tool selection: top-K tools per message from ChromaDB."""

import logging
import hashlib
import os
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

from src.constants import TASK_TOOLS
from src.constants import WIKI_TOOLS
from src.constants import ENTITY_TOOLS

from src.models.embedding_lanes import (
    LANE_CUSTOM, LANE_FASTEMBED, build_embedding_lanes, dedupe_results, encode_query, similarity,
)

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

logger = logging.getLogger(__name__)

ALWAYS_AVAILABLE = frozenset({
    "bash",
    "python",
    "read_file",
    "grep",
    "glob",
    "ls",
    "web_search",
    "web_fetch",
    "inspect_media",
    "extract_text",
    "transcribe_media",
    "youtube_tool",
    "manage_memory",
    "ask_user",
    "update_steps",
    "log_plan_item",
    "update_acceptance",
    "report_plan_check",
    "propose_plan",
    "suggest_persona",
    "ask_lookout",
    "update_goal",
    "lead_workers",
    "time_calc",
})

_SCHEDULED_TASK_HINTS = (
    "定时任务", "计划任务", "排程任务", "定時任務", "計劃任務", "排程任務",
    "スケジュール済みタスク", "定期タスク", "予約タスク",
    "예약 작업", "예약된 작업", "정기 작업",
)
NON_LATIN_LITERAL_TOOL_HINTS = {
    "find_automations": _SCHEDULED_TASK_HINTS,
    "save_automation": _SCHEDULED_TASK_HINTS,
    "control_automation": _SCHEDULED_TASK_HINTS,
    **{tool: (
        "待办清单", "待辦清單", "チェックリスト", "할 일 목록",
        "日历事件", "日曆事件", "行事曆", "カレンダー予定", "캘린더 일정",
    ) for tool in ("find_tasks", "change_task")},
}

ASSISTANT_ALWAYS_AVAILABLE = frozenset({
    "list_email_accounts", "list_emails", "search_emails", "read_email", "scan_email_unsubscribes", "scan_spam", "unsubscribe_email", "send_email", "reply_to_email", "draft_email", "draft_email_reply",
    "manage_email", "download_attachment",
    *TASK_TOOLS,
    "find_automations", "save_automation", "control_automation", "overnight_queue",
    *WIKI_TOOLS,
    "manage_memory", "web_search", "read_file",
    "create_document", "update_document",
    "resolve_entity", "search_chats", "read_chat",
    "api_call",
    # Vague follow-ups must still act.
    "ui_control",
    "make_graphic",
    "time_calc",
})

COLLECTION_NAME = "odysseus_tool_index"

_RETRIEVAL_ENUM_PARAMS = ("action", "mode")


def _retrieval_text(fn: Dict[str, Any]) -> str:
    text = str(fn.get("description") or "").strip()
    props = (fn.get("parameters") or {}).get("properties") or {}
    for param in _RETRIEVAL_ENUM_PARAMS:
        values = [v for v in ((props.get(param) or {}).get("enum") or ()) if isinstance(v, str)]
        if values:
            text += f" {param.capitalize()}s: {', '.join(values)}."
    return text


def _builtin_tool_descriptions() -> Dict[str, str]:
    from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    out: Dict[str, str] = {}
    for schema in FUNCTION_TOOL_SCHEMAS:
        fn = schema.get("function", schema)
        if fn.get("name"):
            out[fn["name"]] = _retrieval_text(fn)
    return out


BUILTIN_TOOL_DESCRIPTIONS: Dict[str, str] = _builtin_tool_descriptions()


class ToolIndex:
    """ChromaDB-backed tool index for RAG-based tool selection."""

    def __init__(self):
        self._lanes = build_embedding_lanes(COLLECTION_NAME)
        if not self._lanes:
            raise RuntimeError("No embedding lanes available")
        self._embedder = self._lanes[0].client
        self._collection = next(
            (lane.collection for lane in self._lanes if lane.name == LANE_FASTEMBED),
            self._lanes[0].collection,
        )
        self._fingerprint = ""
        self._mcp_generation = -1
        self._healthy = True
        logger.info("ToolIndex initialized (lanes=%s)", [lane.name for lane in self._lanes])

    @property
    def healthy(self):
        return self._healthy

    @property
    def embedding_lanes(self):
        """Read-only lane view for native semantic indexes."""
        return tuple(self._lanes)

    def _embed(self, texts: List[str]) -> List[List[float]]:
        if not self._lanes:
            return []
        vecs = self._lanes[0].encode(texts)
        if np is not None:
            return np.array(vecs, dtype=np.float32).tolist()
        return [list(v) for v in vecs]

    def index_builtin_tools(self):
        docs = []
        ids = []
        metadatas = []
        for name, desc in BUILTIN_TOOL_DESCRIPTIONS.items():
            doc_text = f"Tool: {name}\n{desc}"
            docs.append(doc_text)
            ids.append(f"builtin_{name}")
            metadatas.append({"tool_name": name, "tool_type": "builtin"})

        if not docs:
            return

        indexed = False
        for lane in self._lanes:
            try:
                existing = lane.collection.get(where={"tool_type": "builtin"})
                existing_ids = (existing or {}).get("ids") or []
                stale = [i for i in existing_ids if i not in set(ids)]
                if stale:
                    lane.collection.delete(ids=stale)
                    logger.info(f"Pruned {len(stale)} stale builtin tool entries from {lane.name} index")
            except Exception as e:
                logger.debug(f"Stale-pruning skipped for {lane.name}: {e}")

            try:
                lane.collection.upsert(
                    ids=ids,
                    documents=docs,
                    embeddings=lane.encode(docs),
                    metadatas=metadatas,
                )
                indexed = True
            except Exception as e:
                logger.warning("Builtin tool indexing failed in %s lane: %s", lane.name, e)
        if not indexed:
            self._healthy = False
            raise RuntimeError("Builtin tool indexing failed in all embedding lanes")
        self._fingerprint = hashlib.sha256(
            ",".join(sorted(BUILTIN_TOOL_DESCRIPTIONS.keys())).encode()
        ).hexdigest()
        logger.info(f"Indexed {len(docs)} built-in tools")

    def index_mcp_tools(self, mcp_mgr, disabled_map: Optional[Dict] = None):
        """Index MCP tools. Call after servers connect/disconnect."""
        if not mcp_mgr:
            return

        gen = getattr(mcp_mgr, '_generation', 0)
        if gen == self._mcp_generation:
            return

        for lane in self._lanes:
            try:
                existing = lane.collection.get(where={"tool_type": "mcp"})
                if existing and existing["ids"]:
                    lane.collection.delete(ids=existing["ids"])
            except Exception:
                pass

        try:
            all_tools = mcp_mgr.get_tool_descriptions_for_prompt(disabled_map or {})
        except Exception:
            all_tools = ""

        if not all_tools:
            self._mcp_generation = gen
            return

        docs = []
        ids = []
        metadatas = []
        current_server = ""
        seen_ids = set()
        for raw_line in all_tools.strip().split("\n"):
            line = raw_line.strip()
            if line.startswith("**") and line.endswith(":**"):
                current_server = line.strip("*: ")
                continue
            name_desc = line[2:].split(":", 1) if line.startswith("- ") else []
            is_entry = (
                raw_line.startswith("  - ")
                and not raw_line.startswith("   ")
                and len(name_desc) == 2
                and name_desc[0].strip().startswith("mcp__")
            )
            if is_entry:
                name = name_desc[0].strip()
                desc = name_desc[1].strip()
                tool_id = f"mcp_{name}"
                if tool_id in seen_ids:
                    continue
                seen_ids.add(tool_id)
                server_ctx = f" (server: {current_server})" if current_server else ""
                doc_text = f"Tool: {name}{server_ctx}\n{desc}"
                docs.append(doc_text)
                ids.append(tool_id)
                metadatas.append({"tool_name": name, "tool_type": "mcp"})
            elif line and docs:
                docs[-1] = f"{docs[-1]}\n{line}"

        if not docs:
            self._mcp_generation = gen
            return

        indexed = False
        for lane in self._lanes:
            try:
                lane.collection.upsert(
                    ids=ids,
                    documents=docs,
                    embeddings=lane.encode(docs),
                    metadatas=metadatas,
                )
                indexed = True
            except Exception as e:
                logger.warning("MCP tool indexing failed in %s lane: %s", lane.name, e)
        if not indexed:
            logger.warning("MCP tool indexing failed in all embedding lanes")
            return
        self._mcp_generation = gen
        logger.info(f"Indexed {len(docs)} MCP tools")

    def retrieve(self, query: str, k: int = 8) -> List[str]:
        """Top-K relevant tool names for query."""
        rows = []
        lane_priority = {LANE_CUSTOM: 0, LANE_FASTEMBED: 1}
        for lane in self._lanes:
            try:
                count = lane.count()
                if count == 0:
                    continue
                results = lane.collection.query(
                    query_embeddings=encode_query(lane, [query]),
                    n_results=min(k, count),
                    include=["metadatas", "distances"],
                )
                if not results or not results.get("metadatas"):
                    continue
                distances = results.get("distances") or []
                for list_idx, meta_list in enumerate(results["metadatas"]):
                    distance_list = distances[list_idx] if list_idx < len(distances) else []
                    for idx, meta in enumerate(meta_list):
                        name = meta.get("tool_name", "")
                        if name:
                            distance = distance_list[idx] if idx < len(distance_list) else 1.0
                            rows.append({
                                "tool_name": name,
                                "score": round(similarity(lane, distance), 4),
                                "embedding_lane": lane.name,
                            })
            except Exception as e:
                logger.warning("Tool retrieval failed in %s lane: %s", lane.name, e)
        rows.sort(key=lambda row: (-row["score"], lane_priority.get(row["embedding_lane"], 99)))
        return [row["tool_name"] for row in dedupe_results(rows, id_key="tool_name", limit=k)]

    _SCHEDULE_RE = re.compile(
        r"\bevery\s+\w+"
        r"|\b(?:daily|nightly|hourly|weekly|monthly)\b"
        r"|\beach\s+(?:day|morning|night|week|hour|evening)\b"
        r"|\bat\s+\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)\b",
        re.I,
    )
    _CALENDAR_EVENT_RE = re.compile(
        r"\b(?:calendar|event|meeting|appointment|reservation|dinner|lunch|breakfast|pickup|pick\s+up)\b",
        re.I,
    )
    _WEB_RE = re.compile(
        r"https?://|www\.|\b(?:visit|open|fetch|check|read)\s+(?:this\s+)?(?:url|link|site|website|page)\b",
        re.I,
    )

    _KEYWORD_HINTS = {
        frozenset({"email", "emails", "mail", "mails", "gmail", "googlemail", "message", "messages", "send", "reply", "replies", "inbox", "unread"}):
            {"list_email_accounts", "list_emails", "search_emails", "read_email", "download_attachment", "scan_email_unsubscribes", "scan_spam", "unsubscribe_email", "send_email", "reply_to_email", "manage_email", "resolve_entity", "ui_control"},
        frozenset({"calendar", "event", "meeting", "schedule", "appointment"}):
            set(TASK_TOOLS),
        frozenset({"chart", "charts", "graph", "diagram", "flowchart", "mind map", "mindmap", "org chart",
                   "timeline", "infographic", "visualize", "visualise", "plot", "kpi"}):
            {"make_graphic"},
        frozenset({"background job", "background jobs", "bg job", "bg jobs",
                   "background task", "is the job done", "check the job",
                   "check on that job", "job output", "kill the job",
                   "kill the background", "stop the background", "running job"}):
            {"manage_bg_jobs"},
        frozenset({"lan", "local network", "local ip", "subnet", "router",
                   "tailscale", "ssh", "arp", "nmap", "mdns", "avahi"}):
            {"host_shell"},
        frozenset({"youtube", "youtu.be", "yt", "video comments", "youtube comments", "transcript"}):
            {"youtube_tool", "web_search", "web_fetch"},
        frozenset({"local video", "video file", "watch this video", "movie clip", "video.mp4", "video.webm", "inspect image"}):
            {"inspect_media"},
        frozenset({"note", "notes", "wiki", "wiki page", "wiki pages", "knowledge base", "my notebook", "backlinks",
                   "backlink", "linked pages", "notes about", "what do my notes say", "in my notes"}):
            {"find_wiki", "write_wiki"},
        frozenset({"task", "tasks", "todo", "todos", "to-do", "to-dos", "checklist", "ticktick",
                   "reminder", "reminders", "remind me", "remember to", "due today", "overdue",
                   "shopping list", "grocery list", "todo list", "to-do list"}):
            set(TASK_TOOLS),
        frozenset({"remember this", "remember that", "save this as memory", "store this in memory"}):
            {"manage_memory"},
        frozenset({"skill", "skills", "tdd", "skill library", "skill index"}):
            {"manage_skills"},
        frozenset({"sessions", "my chats", "these chats", "those chats",
                   "chat history", "rename chat", "rename session",
                   "rename the chat", "rename my chat", "rename the session",
                   "archive chat", "archive session", "delete chat",
                   "delete session", "fork chat", "fork session",
                   "name the chats", "name my chats", "rename them"}):
            {"list_sessions", "manage_session"},
        frozenset({"every hour", "every morning",
                   "every evening", "every night", "every week", "each morning",
                   "scheduled task", "scheduled tasks", "scheduled job", "schedule a",
                   "automation", "automations", "automatically", "auto-summarize", "auto summarize",
                   "cron", "cron job", "periodically", "on a schedule",
                   "summarize my inbox every", "remind me every", "when it changes",
                   "when this page changes", "let me know when", "watch for changes"}):
            {"find_automations", "save_automation", "control_automation"},
        frozenset({"sub-agent", "subagent", "sub agent", "sub-agents", "subagents",
                   "delegate this", "delegate the", "delegate it", "hand this off",
                   "in parallel", "parallel agents", "separate agent", "helper agent"}):
            {"delegate_task"},
        frozenset({"read this aloud", "read it aloud", "read that aloud", "read aloud", "out loud",
                   "say it aloud", "say this aloud", "speak it", "speak this", "speak that",
                   "voice message", "voice note", "voice memo", "text to speech", "text-to-speech"}):
            {"text_to_speech"},
        frozenset({"contact", "address", "phone", "who is", "who's who", "entity", "entities",
                   "works at", "work at", "what do i know about", "add a fact", "alias for",
                   "merge duplicate", "merge these", "related to"}):
            {"resolve_entity", *ENTITY_TOOLS},
        frozenset({"save contact", "add contact", "new contact", "update contact",
                   "edit contact", "delete contact", "remove contact",
                   "save this person", "add to contacts", "save to contacts",
                   "to my contacts", "to contacts", "to address book",
                   "save this for", "save it for", "save for",
                   "save this one for", "save that for",
                   "postal code", "zip code", "street address",
                   "mailing address", "their address"}):
            set(ENTITY_TOOLS),
        frozenset({"ask gpt", "ask claude", "ask gemini", "ask deepseek",
                   "ask minimax", "ask qwen", "ask the", "ask another model",
                   "what does", "what would", "second opinion", "other model",
                   "different model", "compare answers", "compare models",
                   "delegate to", "have model"}):
            {"chat_with_model", "manage_models"},
        frozenset({"web search", "search the web", "search online", "look up",
                   "find info online", "find information online",
                   "find info", "find information", "online about",
                   "on the internet", "google", "latest", "current", "news",
                   "weather", "forecast", "stock price", "price of"}):
            {"web_search", "web_fetch", "get_weather"},
        frozenset({"research", "reserach", "reasearch", "look into", "investigate",
                   "deep dive", "deep research", "find out about", "study up on",
                   "report on", "do research", "look up everything"}):
            {"trigger_research"},
        frozenset({"change my", "set my", "use the voice", "change the voice",
                   "my voice", "tts voice", "search engine", "default model",
                   "teacher model", "task model", "background model", "image quality",
                   "reminder channel", "send reminders to", "remind me by",
                   "speak faster", "speak slower", "agent timeout", "token budget",
                   "max tool calls", "use this model for", "use that model for",
                   "my settings", "change setting", "change a setting", "set setting",
                   "writing style", "reply style", "email writing style",
                   "preference", "preferences", "configure"}):
            {"manage_settings", "ui_control"},
        frozenset({"api_call", "api call", "integration", "integrations",
                   "home assistant", "homeassistant", "miniflux", "gitea",
                   "linkding", "jellyfin"}):
            {"api_call"},
        frozenset({"my research", "the research", "research on", "open research",
                   "read research", "find research", "delete research",
                   "remove research", "list research", "my reports", "the report",
                   "saved research", "research library", "past research",
                   "research i did", "research about"}):
            {"manage_research", "trigger_research"},
        frozenset({"edit", "change", "fix", "rewrite", "update",
                   "replace", "add a", "tweak", "modify", "rename", "paragraph",
                   "section", "line", "the doc", "the docs", "the document", "the documents", "in the doc", "in the docs", "in document"}):
            {"edit_document", "update_document", "create_document", "suggest_document"},
        frozenset({"delete this doc", "delete the doc", "delete document",
                   "remove document", "remove the doc", "trash", "list document", "list documents",
                   "list doc", "list docs", "all my docs", "my document", "my documents", "my doc", "my docs", "my files",
                   "open the", "open my", "open document", "open doc", "find the",
                   "find my", "find document", "read the", "read my", "show me the",
                   "show my", "the file", "my file", "the report", "the write-up",
                   "the writeup", "saved document", "in my library", "in the library"}):
            {"manage_documents", "edit_document"},
        frozenset({"theme", "color scheme", "colors of the ui", "make it dark",
                   "make it light", "make the ui", "switch theme", "change theme",
                   "dark mode", "light mode", "toggle"}):
            {"ui_control"},
        frozenset({"turn off", "turn on", "disable", "enable",
                   "shell off", "shell on", "search off", "search on",
                   "research off", "research on", "incognito",
                   "switch model", "change model", "set mode", "agent mode", "chat mode",
                   "open library", "open documents", "open gallery", "open calendar",
                   "open schedule", "open email",
                   "open inbox", "open settings", "open memories", "open memory",
                   "open skills", "open notes", "open chats", "open sessions",
                   "show library", "show gallery", "show calendar", "show schedule",
                   "show inbox", "show settings",
                   "show memory", "show memories", "show skills", "show notes",
                   "show chats", "show sessions", "show documents"}):
            {"ui_control"},
        frozenset({"write a", "create a doc", "draft", "compose", "poem", "story",
                   "essay", "outline", "letter"}):
            {"create_document", "edit_document", "update_document"},
    }

    def get_tools_for_query(
        self, query: str, k: int = 8, always_include: Optional[Set[str]] = None
    ) -> Set[str]:
        """Tool names to include for query."""
        base = set(always_include or ALWAYS_AVAILABLE)
        retrieved = self.retrieve(query, k=k)
        base.update(retrieved)
        ql = query.lower()
        for keywords, tools in self._KEYWORD_HINTS.items():
            if any(re.search(rf"\b{re.escape(kw)}\b", ql) for kw in keywords):
                base.update(tools)
        for tool, phrases in NON_LATIN_LITERAL_TOOL_HINTS.items():
            if any(phrase in query for phrase in phrases):
                base.add(tool)
        if self._SCHEDULE_RE.search(ql) and not self._CALENDAR_EVENT_RE.search(ql):
            base.update({"save_automation", "find_automations"})
        if self._WEB_RE.search(query):
            base.update({"web_search", "web_fetch"})
        if re.search(r"https?://\S+(?:\.pdf\b|/pdf/)|\bPDFs?\b", query, re.I):
            base.add("web_fetch")
        _CONTACT_STOPWORDS_AFTER_FOR = {
            "later", "tomorrow", "yesterday", "now", "then", "today",
            "tonight", "me", "us", "you", "him", "her", "them", "myself",
            "yourself", "next", "this", "that", "the", "a", "an", "future",
            "real", "use", "uses", "another", "future", "reference",
        }
        save_for_match = re.search(
            r"\bsave\b(?:\s+\w+){0,3}\s+(?:for|to)\s+([A-Za-z]+)",
            ql,
        )
        to_contacts = re.search(r"\b(?:to|in|into)\s+(?:my\s+)?(?:contacts|address\s+book)\b", ql)
        possessive_contact = re.search(
            r"\bsave\b(?:\s+\w+){0,2}\s+(?:his|her|their)\s+(?:address|phone|number|email|contact|details)",
            ql,
        )
        word_after = (
            save_for_match.group(1).lower() if save_for_match else None
        )
        contact_only_signal = (
            (save_for_match is not None
             and word_after is not None
             and word_after not in _CONTACT_STOPWORDS_AFTER_FOR)
            or to_contacts is not None
            or possessive_contact is not None
        )
        if possessive_contact is not None:
            base.update(ENTITY_TOOLS)
        if contact_only_signal and "change_entity" in base:
            base.discard("manage_memory")
        return base


_tool_index: Optional[ToolIndex] = None
_last_attempt = 0.0
_RETRY_INTERVAL = 30.0
_init_lock = threading.Lock()
_status_lock = threading.Lock()
_status: Dict[str, Any] = {
    "state": "idle",
    "ready": False,
    "attempts": 0,
    "started_at": None,
    "completed_at": None,
    "duration_ms": None,
    "builtin_tools": 0,
    "fingerprint": "",
    "lanes": [],
    "error_type": None,
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _set_status(**updates: Any) -> None:
    with _status_lock:
        _status.update(updates)


def _lane_readiness(index: ToolIndex) -> List[Dict[str, Any]]:
    """Bounded, non-secret lane facts for readiness."""
    rows: List[Dict[str, Any]] = []
    for lane in getattr(index, "_lanes", []) or []:
        try:
            stats = lane.stats()
        except Exception:
            stats = {
                "name": getattr(lane, "name", "unknown"),
                "healthy": False,
                "count": 0,
            }
        rows.append({
            key: stats.get(key)
            for key in ("name", "model", "dimension", "fingerprint", "count", "healthy")
            if stats.get(key) is not None
        })
    return rows


def get_tool_index_status() -> Dict[str, Any]:
    """Process-local ToolIndex state, no init."""
    with _status_lock:
        status = dict(_status)
        status["lanes"] = [dict(row) for row in _status.get("lanes", [])]
    if status["state"] == "degraded":
        retry_after = max(0.0, _RETRY_INTERVAL - (time.monotonic() - _last_attempt))
        status["retry_after_seconds"] = round(retry_after, 3)
    return status


def get_ready_tool_index() -> Optional[ToolIndex]:
    """Initialized index; never waits or cold-starts."""
    with _status_lock:
        ready = bool(_status.get("ready"))
    index = _tool_index
    if ready and index is not None and index.healthy:
        return index
    return None


def tool_index_prewarm_enabled(environ: Optional[Dict[str, str]] = None) -> bool:
    """Startup background init of tool retrieval?"""
    source = os.environ if environ is None else environ
    value = str(source.get("OUTIS_TOOL_INDEX_PREWARM", "1")).strip().lower()
    return value not in {"0", "false", "no", "off"}


def get_tool_index() -> Optional[ToolIndex]:
    """Singleton ToolIndex, or None if unavailable."""
    global _tool_index, _last_attempt

    if _tool_index is not None and _tool_index.healthy:
        return _tool_index
    from src.models.vector_switches import tool_vectors_enabled
    if not tool_vectors_enabled():
        return None

    # Prewarm and first request may race; share one init.
    with _init_lock:
        if _tool_index is not None and _tool_index.healthy:
            return _tool_index

        now = time.monotonic()
        if now - _last_attempt < _RETRY_INTERVAL:
            return None
        _last_attempt = now
        previous = get_tool_index_status()
        started = time.monotonic()
        _set_status(
            state="warming",
            ready=False,
            attempts=int(previous.get("attempts") or 0) + 1,
            started_at=_utc_now(),
            completed_at=None,
            duration_ms=None,
            error_type=None,
        )

        try:
            candidate = ToolIndex()
            candidate.index_builtin_tools()
            _tool_index = candidate
            _set_status(
                state="ready",
                ready=True,
                completed_at=_utc_now(),
                duration_ms=round((time.monotonic() - started) * 1000, 3),
                builtin_tools=len(BUILTIN_TOOL_DESCRIPTIONS),
                fingerprint=getattr(candidate, "_fingerprint", ""),
                lanes=_lane_readiness(candidate),
                error_type=None,
            )
            return _tool_index
        except Exception as e:
            logger.warning(f"ToolIndex init failed (will retry in {_RETRY_INTERVAL}s): {e}")
            _tool_index = None
            _set_status(
                state="degraded",
                ready=False,
                completed_at=_utc_now(),
                duration_ms=round((time.monotonic() - started) * 1000, 3),
                builtin_tools=0,
                fingerprint="",
                lanes=[],
                error_type=type(e).__name__,
            )
            return None


def prewarm_tool_index(query: str = "run a shell command and inspect files") -> Dict[str, Any]:
    """Init and exercise tool retrieval at startup."""
    index = get_tool_index()
    if index is None:
        return get_tool_index_status()

    selected = index.retrieve(query, k=3)
    if not selected:
        _set_status(state="degraded", ready=False, error_type="RetrievalProbeEmpty")
        logger.warning("ToolIndex prewarm retrieval returned no tools")
    else:
        _set_status(
            state="ready",
            ready=True,
            completed_at=_utc_now(),
            lanes=_lane_readiness(index),
            error_type=None,
        )
    status = get_tool_index_status()
    status["probe_tools"] = selected
    return status


def reset_tool_index() -> None:
    """Clear singleton so embedding changes rebuild lanes."""
    global _tool_index, _last_attempt
    with _init_lock:
        _tool_index = None
        _last_attempt = 0.0
        with _status_lock:
            _status.clear()
            _status.update({
                "state": "idle",
                "ready": False,
                "attempts": 0,
                "started_at": None,
                "completed_at": None,
                "duration_ms": None,
                "builtin_tools": 0,
                "fingerprint": "",
                "lanes": [],
                "error_type": None,
            })
    try:
        from src.skills.index import reset_skill_index_cache

        reset_skill_index_cache()
    except Exception:
        pass
