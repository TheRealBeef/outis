"""Research handler: DeepResearcher runs, task registry, reports."""
import asyncio
import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Optional, Dict

from src.research.utils import strip_thinking, is_low_quality
from core.atomic_io import atomic_write_json, store_transaction
from src.constants import (DEEP_RESEARCH_DIR, RESEARCH_LOCKS_SUBDIR, RESEARCH_PERSIST_ATTEMPTS,
                           RESEARCH_STALL_CHECK_SECONDS, RESEARCH_STALL_TIMEOUT_MIN,
                           RESEARCH_STALL_TIMEOUT_SECONDS, RESEARCH_STATUS_STOPPED,
                           RESEARCH_FINAL_STATUSES, RESEARCH_QUIET_PHASES, STATUS_RESEARCH_PHASE_LABELS,
                           STATUS_RESEARCH_PING_SECONDS, STATUS_RESEARCH_START_LABEL)
from src.settings.read import setting, setting_int

logger = logging.getLogger(__name__)

RESEARCH_DATA_DIR = Path(DEEP_RESEARCH_DIR)
_PAGE_FALLBACK_MODE = "rendered_page_fallback"
_RESEARCH_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9-]{1,128}$")
_SEARCH_CONTINUATIONS = {
    "search",
    "search this",
    "can you search",
    "can you search this",
    "please search",
    "look it up",
    "look this up",
    "web search",
    "use web",
    "search online",
}


def _bounded_int(value, *, default: int, minimum: int, maximum: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, n))


def stall_timeout_seconds() -> Optional[int]:
    """Stall limit seconds; None = never."""
    raw = setting_int("research_stall_timeout_seconds")
    if raw <= 0:
        return None
    return _bounded_int(raw, default=RESEARCH_STALL_TIMEOUT_SECONDS, minimum=RESEARCH_STALL_TIMEOUT_MIN,
                        maximum=86400)


def rounds_ceiling() -> int:
    """research_rounds_max."""
    from src.research.spec import rounds_ceiling as _ceiling
    return _ceiling()


async def run_until_stalled(coro, stall: Optional[float], last_progress) -> object:
    """Await coro; TimeoutError after stall seconds without progress."""
    task = asyncio.ensure_future(coro)
    if not stall:
        return await task
    check = max(0.05, min(float(stall), RESEARCH_STALL_CHECK_SECONDS))
    try:
        while True:
            done, _pending = await asyncio.wait({task}, timeout=check)
            if task in done:
                return task.result()
            if time.time() - float(last_progress()) > stall:
                task.cancel()
                try:
                    await task
                except BaseException:
                    pass
                raise asyncio.TimeoutError(f"no progress for {stall:.0f}s")
    except asyncio.CancelledError:
        task.cancel()
        raise


def _format_probe_failure(model: str, exc: Exception) -> str:
    """Failed model probe -> user-facing message."""
    detail = getattr(exc, "detail", None)
    status = getattr(exc, "status_code", None)
    err = str(detail if detail is not None else exc).strip()

    if status in {401, 403} or "401" in err or "API key" in err or "Unauthorized" in err:
        return f"Model '{model}' requires an API key. Check your endpoint configuration."

    if status and err:
        return f"Model '{model}' probe failed: {err}"

    if err:
        return f"Cannot reach model '{model}' — {err}"

    return f"Cannot reach model '{model}' — check that the endpoint is running and accessible."


def ping_started(owner, run_id) -> None:
    """Live "research" ping (what "started"): open pages adopt the run without polling."""
    try:
        from core import hooks
        hooks.run("live.publish", str(owner or ""), "research", [run_id], "started", phone=False)
    except Exception:
        logger.debug("research start ping not sent", exc_info=True)


def phase_label(progress, previous: str = "") -> str:
    """Server phase word of a progress event (one table for every client); quiet events keep the last."""
    phase = str((progress or {}).get("phase") or "") if isinstance(progress, dict) else ""
    if not phase or phase in RESEARCH_QUIET_PHASES:
        return previous or STATUS_RESEARCH_START_LABEL
    return STATUS_RESEARCH_PHASE_LABELS.get(phase) or previous or STATUS_RESEARCH_START_LABEL


def progress_facts(progress) -> str:
    """Counted facts of a progress event: "round 2 · 14 sources" (status record labels)."""
    prog = progress if isinstance(progress, dict) else {}
    out = []
    try:
        if prog.get("round"):
            out.append(f"round {int(prog['round'])}")
        if prog.get("total_sources"):
            n = int(prog["total_sources"])
            out.append(f"{n} source{'s' if n != 1 else ''}")
    except (TypeError, ValueError):
        pass
    return " · ".join(out)


def entry_brief(entry: dict) -> dict:
    """Clock, words and links every research status payload carries (server ``started_at`` / ``ended_at``)."""
    prog = entry.get("progress") if isinstance(entry.get("progress"), dict) else {}
    return {
        "started_at": entry.get("started_at") or 0,
        "ended_at": entry.get("ended_at") if entry.get("status") != "running" else None,
        "phase_label": entry.get("phase_label") or phase_label(prog),
        "facts": progress_facts(prog),
        "chat_id": entry.get("chat_id") or None,
        "project_id": entry.get("project_id") or None,
    }


def _publish(key: str, entry: dict, what: str) -> None:
    """``research`` ping (ids: run, chat, project) + the status record ping."""
    owner = str(entry.get("owner") or "")
    chat = entry.get("chat_id") or None
    pid = entry.get("project_id") or None
    try:
        from core import hooks
        hooks.run("live.publish", owner, "research", [i for i in (key, chat, pid) if i], what, phone=False)
        hooks.run("status.changed", owner, session_id=chat, project_id=pid, ids=[key], what="research")
    except Exception:
        logger.debug("research %s ping not sent", what, exc_info=True)


def _timed_ping(key: str, entry: dict) -> None:
    entry["_ping_timer"] = None
    if entry.get("status") == "running":
        entry["_ping_at"] = time.monotonic()
        _publish(key, entry, "progress")


def progress_ping(key: str, entry: dict) -> None:
    """Ping on a phase / round / source-count change, at most every STATUS_RESEARCH_PING_SECONDS
    per run; the last change of a burst goes out when the window ends."""
    if entry.get("status") != "running":
        return
    prog = entry.get("progress") if isinstance(entry.get("progress"), dict) else {}
    sig = (entry.get("phase_label") or "", prog.get("round"), prog.get("total_sources"))
    if sig == entry.get("_ping_sig"):
        return
    entry["_ping_sig"] = sig
    wait = STATUS_RESEARCH_PING_SECONDS - (time.monotonic() - float(entry.get("_ping_at") or 0))
    if wait <= 0:
        entry["_ping_at"] = time.monotonic()
        _publish(key, entry, "progress")
        return
    if entry.get("_ping_timer") is None:
        t = threading.Timer(wait, _timed_ping, args=(key, entry))
        t.daemon = True
        entry["_ping_timer"] = t
        t.start()


def ended_ping(key: str, entry: dict) -> None:
    """Run ended (done / stopped / failed / cancelled): clock frozen, one ping."""
    t = entry.pop("_ping_timer", None)
    if t is not None:
        t.cancel()
    entry["_ping_timer"] = None
    entry.setdefault("ended_at", time.time())
    if entry.get("_ended_pinged"):
        return
    entry["_ended_pinged"] = True
    _record_ending(key, entry)
    _publish(key, entry, "ended")


_ENDING_STATES = {"done": "done", "stopped": "stopped", "cancelled": "stopped", "error": "failed"}


def _record_ending(key: str, entry: dict) -> None:
    """Running > Activity ending (chat-mode and Research-window runs); an automation's research run is logged as
    that automation run."""
    from core import activity_log
    if entry.get("automation_run_id"):
        return
    chat = entry.get("chat_id") or None
    prog = entry.get("progress") if isinstance(entry.get("progress"), dict) else {}
    activity_log.record(str(entry.get("owner") or ""), "research",
                        _ENDING_STATES.get(str(entry.get("status") or ""), "done"), ref=key, session_id=chat,
                        project_id=entry.get("project_id") or None, title=entry.get("query") or "Research",
                        detail=entry.get("stopped_reason") or (prog.get("message") if prog.get("phase") == "error"
                                                               else ""),
                        href=None if chat else f"#research-{key}")


def _research_json_path(session_id: str) -> Optional[Path]:
    if not isinstance(session_id, str) or not _RESEARCH_SESSION_ID_RE.fullmatch(session_id):
        return None
    root = RESEARCH_DATA_DIR.resolve()
    path = (RESEARCH_DATA_DIR / f"{session_id}.json").resolve()
    try:
        path.relative_to(root)
    except ValueError:
        return None
    return path


def update_research_json(session_id: str, mutate, *, create: bool = True) -> Optional[dict]:
    """Locked read-merge-write of one report JSON (atomic replace).

    mutate(data) edits in place; returning False skips the write. None when
    missing and not create. Bad id raises ValueError.
    """
    path = _research_json_path(session_id)
    if path is None:
        raise ValueError("invalid research id")
    lock_base = path.parent / RESEARCH_LOCKS_SUBDIR / path.stem

    def _txn():
        data: dict = {}
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                loaded = {}
            data = loaded if isinstance(loaded, dict) else {}
        elif not create:
            return None
        if mutate(data) is False:
            return data
        atomic_write_json(str(path), data)
        return data

    return store_transaction(lambda: lock_base)(_txn)()


def persist_chat_research(session_manager, session_id: str, result: str, sources=None, findings=None) -> bool:
    """Append finished report to chat. False if chat gone; save error raises."""
    from core.models import ChatMessage
    from src.chat.request import clean_thinking_for_save
    sess = session_manager.get_session(session_id)
    if not sess:
        logger.warning("Session %s expired before research completed", session_id)
        return False
    md = {"research": True, "model": sess.model}
    if sources:
        md["research_sources"] = sources
    if findings:
        md["research_findings"] = findings
    clean, md = clean_thinking_for_save(result, md)
    already = any(
        getattr(m, "role", None) == "assistant" and getattr(m, "content", None) == clean
        and (getattr(m, "metadata", None) or {}).get("research")
        for m in (sess.history or [])
    )
    if not already:
        sess.add_message(ChatMessage("assistant", clean, metadata=md))
    session_manager.save_sessions()
    logger.info("Research result persisted to DB for session %s", session_id)
    return True


class ResearchHandler:

    def __init__(self):
        self._active_tasks: Dict[str, dict] = {}
        RESEARCH_DATA_DIR.mkdir(parents=True, exist_ok=True)


    async def synthesize_query(
        self, sess, latest_message: str,
        llm_endpoint: str, llm_model: str, llm_headers: dict = None,
    ) -> str:
        """Conversation -> one research query; latest message on failure."""
        history = getattr(sess, 'history', [])

        _AFFIRMATIONS = {
            "yes", "y", "yeah", "yep", "yup", "sure", "sure thing", "ok", "okay",
            "k", "kk", "go", "go ahead", "go for it", "do it", "please",
            "yes please", "sounds good", "continue", "proceed", "lets go",
            "let's go", "yes go ahead",
        }

        def _normalize(text: str) -> str:
            return (text or "").strip().lower().strip("!.? ")

        def _is_continuation(text: str) -> bool:
            normalized = re.sub(r"\s+", " ", _normalize(text))
            return normalized in _AFFIRMATIONS or normalized in _SEARCH_CONTINUATIONS

        def _fallback() -> str:
            normalized = _normalize(latest_message)
            if normalized and not _is_continuation(latest_message):
                return latest_message
            for m in history:
                c = (m.content or "").strip()
                if m.role == "user" and c and not _is_continuation(c):
                    return c
            return latest_message

        if len(history) <= 1:
            return _fallback()

        recent = history[-6:]
        convo = "\n".join(
            f"{'User' if m.role == 'user' else 'Assistant'}: {m.content[:500]}"
            for m in recent if m.content
        )
        convo += f"\nUser: {latest_message}"

        try:
            from src.constants import UI_HELPER_TIMEOUT_SECONDS
            from src.models.llm_core import helper_call_kwargs, llm_call_async

            response = await llm_call_async(
                url=llm_endpoint,
                model=llm_model,
                messages=[{"role": "user", "content":
                    "Read this conversation and write a single, specific research query that captures "
                    "what the user wants to know. Include all relevant context, constraints, and preferences "
                    "they mentioned. Output ONLY the research query — nothing else.\n\n"
                    f"Conversation:\n{convo}"
                }],
                temperature=0.1,
                headers=llm_headers,
                timeout=UI_HELPER_TIMEOUT_SECONDS,
                max_retries=1,
                **helper_call_kwargs(200),
            )
            query = strip_thinking(response).strip().strip('"\'')
            if query and len(query) > 5:
                return query
        except Exception as e:
            logger.warning(f"Query synthesis failed: {e}")

        return _fallback()

    async def generate_plan(
        self, query: str, llm_endpoint: str, llm_model: str, llm_headers: dict = None,
    ) -> Optional[dict]:
        """Research plan for user review."""
        try:
            from src.constants import UI_HELPER_TIMEOUT_SECONDS
            from src.research.legacy.deep_research import RESEARCH_PLAN_PROMPT, current_date_context
            from src.models.llm_core import helper_call_kwargs, llm_call_async

            prompt = current_date_context() + RESEARCH_PLAN_PROMPT.format(question=query)
            response = await llm_call_async(
                url=llm_endpoint,
                model=llm_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
                headers=llm_headers,
                timeout=UI_HELPER_TIMEOUT_SECONDS,
                max_retries=1,
                **helper_call_kwargs(1024),
            )
            response = strip_thinking(response)

            from src.models.reply_json import reply_json
            parsed = reply_json(response)

            return {
                "sub_questions": parsed.get("sub_questions", []) if parsed else [],
                "key_topics": parsed.get("key_topics", []) if parsed else [],
                "success_criteria": parsed.get("success_criteria", "") if parsed else "",
                "raw": response,
            }
        except Exception as e:
            logger.warning(f"Research plan generation failed: {e}")
            return None


    def rename_owner(self, old_owner: str, new_owner: str) -> int:
        """Move in-flight tasks to another owner key."""
        old_key = str(old_owner or "").strip().lower()
        new_key = str(new_owner or "").strip().lower()
        if not old_key or not new_key:
            return 0

        changed = 0
        for entry in list(self._active_tasks.values()):
            if not isinstance(entry, dict):
                continue
            if str(entry.get("owner", "")).strip().lower() == old_key:
                entry["owner"] = new_key
                changed += 1
        return changed

    def start_research(
        self,
        session_id: str,
        query: str,
        llm_endpoint: str,
        llm_model: str,
        max_time: int = 0,
        stall_timeout: int = None,
        llm_headers: dict = None,
        on_complete: callable = None,
        prior_report: str = "",
        prior_findings: list = None,
        prior_urls: set = None,
        max_rounds: int = 0,
        search_provider: str = None,
        category: str = None,
        extraction_timeout: int = None,
        extraction_concurrency: int = None,
        owner: str = "",
        chat_id: str = "",
    ) -> dict:
        """Start research as background task; returns task info.

        max_rounds 0 = model stops; max_time 0 = no limit.
        """
        if _research_json_path(session_id) is None:
            raise ValueError("Invalid research session_id")
        max_rounds = max(0, int(max_rounds or 0))
        if stall_timeout is None:
            stall_timeout = stall_timeout_seconds()

        if session_id in self._active_tasks:
            existing = self._active_tasks[session_id]
            if existing.get("status") == "running":
                self.cancel_research(session_id)

        entry = {
            "task": None,
            "researcher": None,
            "query": query,
            "status": "running",
            "progress": {},
            "result": None,
            "started_at": time.time(),
            "category": category,
            "mode": "research",
            # SECURITY: owner lets reads / saves filter by user.
            "owner": owner or "",
            "chat_id": chat_id or "",
        }
        self._active_tasks[session_id] = entry
        _publish(session_id, entry, "started")

        entry["last_progress_at"] = time.time()

        def on_progress(event):
            entry["progress"] = event
            entry["phase_label"] = phase_label(event, entry.get("phase_label") or "")
            entry["last_progress_at"] = time.time()
            progress_ping(session_id, entry)

        _completed = False

        def _guarded_complete(*args, **kwargs):
            nonlocal _completed
            if _completed:
                return
            if on_complete:
                on_complete(*args, **kwargs)
            _completed = True

        async def _run():
            try:
                result = await run_until_stalled(
                    self.call_research_service(
                        query, llm_endpoint, llm_model,
                        max_time=max_time,
                        progress_callback=on_progress,
                        _task_entry=entry,
                        llm_headers=llm_headers,
                        prior_report=prior_report,
                        prior_findings=prior_findings,
                        prior_urls=prior_urls,
                        max_rounds=max_rounds,
                        search_provider=search_provider,
                        category=category,
                        session_id=session_id,
                        extraction_timeout=extraction_timeout,
                        extraction_concurrency=extraction_concurrency,
                    ),
                    stall_timeout, lambda: entry.get("last_progress_at") or entry["started_at"],
                )
                entry["result"] = result

                def _complete_main():
                    sources = entry.get("sources", [])
                    researcher = entry.get("researcher")
                    findings = self._extract_raw_findings(researcher.findings) if researcher and researcher.findings else []
                    _guarded_complete(session_id, result, sources, findings)
                self._persist_done(session_id, entry, _complete_main)
            except asyncio.TimeoutError:
                logger.error(f"Research stalled ({stall_timeout}s without progress) for session {session_id}")
                reason = f"no progress for {stall_timeout}s"
                if self._persist_partial(session_id, entry, query, reason, _guarded_complete):
                    on_progress({"phase": "warning", "message": f"Research stopped early ({reason}) — partial results saved"})
                else:
                    self._persist_failed(session_id, entry, f"Research stopped: {reason}. "
                                                         "The model may be too slow for research.")
                    on_progress({"phase": "error", "message": f"Research stopped: {reason}"})
            except asyncio.CancelledError:
                entry["status"] = "cancelled"
                ended_ping(session_id, entry)
                raise
            except Exception as e:
                logger.error(f"Background research failed: {e}", exc_info=True)
                reason = f"{type(e).__name__}: {str(e)[:300]}"
                if self._persist_partial(session_id, entry, query, reason, _guarded_complete):
                    _elapsed = time.time() - entry["started_at"]
                    on_progress({"phase": "warning", "message": f"Research stopped early ({reason}) — partial results saved ({_elapsed:.0f}s elapsed)"})
                else:
                    self._persist_failed(session_id, entry, str(e) or type(e).__name__)

        task = asyncio.create_task(_run())
        entry["task"] = task
        return {"session_id": session_id, "status": "running", "query": query}

    def get_status(self, session_id: str) -> Optional[dict]:
        if session_id in self._active_tasks:
            entry = self._active_tasks[session_id]
            result = {
                "status": entry["status"],
                "progress": entry["progress"],
                "query": entry["query"],
                "started_at": entry["started_at"],
                "category": (
                    getattr(entry.get("researcher"), "category", None)
                    or entry.get("category")
                    or ""
                ),
                "mode": entry.get("mode") or "research",
                **entry_brief(entry),
            }
            if entry.get("stopped_reason"):
                result["stopped_reason"] = entry["stopped_reason"]
            if "_avg_duration" not in entry:
                entry["_avg_duration"] = self.get_avg_duration()
            avg = entry["_avg_duration"]
            if avg is not None:
                result["avg_duration"] = round(avg, 1)
            return result
        path = _research_json_path(session_id)
        if path is None:
            return None
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("consumed"):
                    return None
                out = {
                    "status": data.get("status", "done"),
                    "progress": {},
                    "query": data.get("query", ""),
                    "started_at": data.get("started_at", 0),
                    "category": data.get("category") or "",
                    "mode": data.get("mode") or "research",
                    "ended_at": data.get("completed_at") or None,
                    "phase_label": "",
                    "facts": "",
                    "chat_id": data.get("chat_id") or None,
                    "project_id": None,
                }
                if data.get("stopped_reason"):
                    out["stopped_reason"] = data["stopped_reason"]
                return out
            except Exception:
                pass
        return None

    def get_category(self, session_id: str) -> str:
        """Requested or auto-resolved report format."""
        if session_id in self._active_tasks:
            entry = self._active_tasks[session_id]
            researcher = entry.get("researcher")
            return str(
                getattr(researcher, "category", None)
                or entry.get("category")
                or ""
            )
        data = self._get_session_json(session_id)
        return str(data.get("category") or "") if isinstance(data, dict) else ""

    def get_mode(self, session_id: str) -> str:
        """Whether task researches or only explains."""
        if session_id in self._active_tasks:
            return str(self._active_tasks[session_id].get("mode") or "research")
        data = self._get_session_json(session_id)
        return str(data.get("mode") or "research") if isinstance(data, dict) else "research"

    def cancel_research(self, session_id: str) -> bool:
        if session_id not in self._active_tasks:
            return False
        entry = self._active_tasks[session_id]
        if entry["status"] != "running":
            return False
        researcher = entry.get("researcher")
        if researcher:
            researcher.cancel()
        task = entry.get("task")
        if task and not task.done():
            task.cancel()
        entry["status"] = "cancelled"
        ended_ping(session_id, entry)
        return True

    def get_result(self, session_id: str) -> Optional[str]:
        if session_id in self._active_tasks:
            entry = self._active_tasks[session_id]
            if entry["status"] in RESEARCH_FINAL_STATUSES:
                return entry.get("result")
        path = _research_json_path(session_id)
        if path is None:
            return None
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("consumed"):
                    return None
                return data.get("result")
            except Exception:
                pass
        return None

    def get_sources(self, session_id: str) -> Optional[list]:
        """Deduplicated source list from findings."""
        if session_id in self._active_tasks:
            entry = self._active_tasks[session_id]
            if entry.get("sources"):
                return entry["sources"]
            researcher = entry.get("researcher")
            if researcher and researcher.findings:
                return self._extract_sources(researcher.findings)
        path = _research_json_path(session_id)
        if path is None:
            return None
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                return data.get("sources")
            except Exception:
                pass
        return None

    def get_raw_findings(self, session_id: str) -> Optional[list]:
        """Raw per-source findings for display."""
        if session_id in self._active_tasks:
            entry = self._active_tasks[session_id]
            researcher = entry.get("researcher")
            if researcher and researcher.findings:
                return self._extract_raw_findings(researcher.findings)
        path = _research_json_path(session_id)
        if path is None:
            return None
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                return data.get("raw_findings")
            except Exception as e:
                logger.warning(f"Failed to read raw findings for {session_id}: {e}")
        return None

    def get_analyzed_urls(self, session_id: str) -> Optional[list]:
        """All analyzed URLs, incl. pages without findings."""
        if session_id in self._active_tasks:
            researcher = self._active_tasks[session_id].get("researcher")
            if researcher:
                return list(getattr(researcher, "analyzed_urls", []) or [])
        data = self._get_session_json(session_id)
        if isinstance(data, dict):
            return data.get("analyzed_urls")
        return None

    def get_source_state(self, session_id: str) -> str:
        """Compact source-quality / gap state for UI / debug."""
        if session_id in self._active_tasks:
            researcher = self._active_tasks[session_id].get("researcher")
            if researcher:
                try:
                    return researcher._source_state_summary()
                except Exception:
                    return ""
        data = self._get_session_json(session_id)
        if isinstance(data, dict):
            return str(data.get("source_state") or "")
        return ""

    def get_source_coverage(self, session_id: str) -> dict:
        """Machine-readable source coverage stats for UI / debug."""
        if session_id in self._active_tasks:
            researcher = self._active_tasks[session_id].get("researcher")
            if researcher:
                try:
                    coverage = researcher._source_coverage()
                    return coverage if isinstance(coverage, dict) else {}
                except Exception:
                    return {}
        data = self._get_session_json(session_id)
        if isinstance(data, dict):
            coverage = data.get("source_coverage")
            return coverage if isinstance(coverage, dict) else {}
        return {}

    def get_navigation_trace(self, session_id: str) -> list:
        """Bounded navigation / tool trace for debugging."""
        if session_id in self._active_tasks:
            researcher = self._active_tasks[session_id].get("researcher")
            if researcher:
                trace = getattr(researcher, "navigation_trace", []) or []
                return list(trace) if isinstance(trace, list) else []
        data = self._get_session_json(session_id)
        if isinstance(data, dict):
            trace = data.get("navigation_trace")
            return trace if isinstance(trace, list) else []
        return []

    def get_action_trace(self, session_id: str) -> list:
        """Bounded planner action trace for debugging."""
        if session_id in self._active_tasks:
            researcher = self._active_tasks[session_id].get("researcher")
            if researcher:
                trace = getattr(researcher, "action_trace", []) or []
                return list(trace) if isinstance(trace, list) else []
        data = self._get_session_json(session_id)
        if isinstance(data, dict):
            trace = data.get("action_trace")
            return trace if isinstance(trace, list) else []
        return []

    @staticmethod
    def _source_metadata(f: dict) -> dict:
        meta = {}
        for key in ("retrieval", "source_kind", "source_reason"):
            value = f.get(key)
            if value:
                meta[key] = value
        try:
            score = int(f.get("source_score"))
            meta["source_score"] = score
        except (TypeError, ValueError):
            pass
        return meta

    @staticmethod
    def _page_fallback_is_junk(f: dict) -> bool:
        """page-excerpt finding from challenge / consent page."""
        from src.research.legacy.deep_research import page_excerpt_is_junk
        text = f.get("evidence") or f.get("summary") or ""
        return page_excerpt_is_junk(str(f.get("title") or ""), str(text))

    @staticmethod
    def _extract_sources(findings: list) -> list:
        """Deduplicated [{url, title}] from findings, low quality dropped."""
        seen = set()
        sources = []
        for f in findings:
            if not isinstance(f, dict):
                continue
            url = f.get("url", "")
            title = f.get("title", "") or url
            summary = f.get("summary", "") or f.get("evidence", "")
            page_fallback = f.get("extraction_mode") == _PAGE_FALLBACK_MODE and bool(summary)
            if page_fallback and ResearchHandler._page_fallback_is_junk(f):
                continue
            if url and url not in seen and (page_fallback or not is_low_quality(summary)):
                seen.add(url)
                entry = {"url": url, "title": title}
                og_img = f.get("og_image", "")
                if og_img:
                    entry["image"] = og_img
                entry.update(ResearchHandler._source_metadata(f))
                sources.append(entry)
        return sources

    @staticmethod
    def _extract_raw_findings(findings: list) -> list:
        """[{url, title, summary}] per-source findings, junk dropped."""
        try:
            items = []
            for f in findings:
                if not isinstance(f, dict):
                    continue
                url = f.get("url", "")
                title = f.get("title", "") or "Untitled"
                summary = f.get("summary", "")
                evidence = f.get("evidence", "")
                content = summary if summary else (evidence[:2000] if evidence else "")
                page_fallback = f.get("extraction_mode") == _PAGE_FALLBACK_MODE
                if page_fallback and ResearchHandler._page_fallback_is_junk(f):
                    continue
                if url and content and (page_fallback or not is_low_quality(content)):
                    item = {"url": url, "title": title, "summary": content}
                    if page_fallback:
                        item["extraction_mode"] = _PAGE_FALLBACK_MODE
                    item.update(ResearchHandler._source_metadata(f))
                    items.append(item)
            return items
        except Exception as e:
            logger.warning(f"Failed to extract raw findings: {e}")
            return []

    def get_avg_duration(self) -> Optional[float]:
        """Average research duration from completed results on disk."""
        durations = []
        try:
            for p in RESEARCH_DATA_DIR.glob("*.json"):
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    if data.get("status") == "done":
                        started = data.get("started_at", 0)
                        completed = data.get("completed_at", 0)
                        if started and completed and completed > started:
                            durations.append(completed - started)
                except Exception:
                    continue
        except Exception:
            pass
        if durations:
            return sum(durations) / len(durations)
        return None

    def clear_result(self, session_id: str):
        """Mark result consumed so refresh skips it."""
        self._active_tasks.pop(session_id, None)
        path = _research_json_path(session_id)
        if path is None:
            return
        if path.exists():
            try:
                update_research_json(session_id, lambda d: d.update(consumed=True), create=False)
            except Exception:
                pass

    def _persist_partial(self, session_id: str, entry: dict, query: str, reason: str, complete) -> bool:
        """Save the partial report labelled stopped early. False = nothing to save."""
        researcher = entry.get("researcher")
        if not (researcher and researcher.evolving_report):
            return False
        entry["stopped_reason"] = reason
        report = self._format_research_report(
            query, researcher.evolving_report, researcher.get_stats(), time.time() - entry["started_at"],
        )
        entry["result"] = f"> **Stopped early: {reason}.** Partial report below.\n\n{report}"

        def _complete_partial():
            sources = self._extract_sources(researcher.findings) if researcher.findings else []
            findings = self._extract_raw_findings(researcher.findings) if researcher.findings else []
            complete(session_id, entry["result"], sources, findings)
        self._persist_done(session_id, entry, _complete_partial, status=RESEARCH_STATUS_STOPPED)
        return True

    def _persist_failed(self, session_id: str, entry: dict, message: str) -> None:
        """No partial: save the error result and notify."""
        entry["status"] = "error"
        entry["result"] = message
        entry.setdefault("ended_at", time.time())
        self._save_result(session_id, entry)
        ended_ping(session_id, entry)
        self._announce(entry, "Research failed", message, session_id)

    def _persist_done(self, session_id: str, entry: dict, complete, status: str = "done") -> bool:
        """Done / stopped only after save and DB persist succeed; else error."""
        entry.setdefault("ended_at", time.time())
        steps = (("save", lambda: self._save_result(session_id, entry, status=status, strict=True)),
                 ("persist", complete))
        for label, step in steps:
            last = None
            for _attempt in range(RESEARCH_PERSIST_ATTEMPTS):
                try:
                    step()
                    last = None
                    break
                except Exception as e:
                    last = e
                    logger.warning("Research %s %s failed: %s", session_id, label, e)
            if last is not None:
                entry["status"] = "error"
                entry.pop("stopped_reason", None)
                entry["result"] = (f"Research finished but its result could not be saved "
                                   f"({label}): {type(last).__name__}: {str(last)[:300]}")
                self._save_result(session_id, entry)
                ended_ping(session_id, entry)
                self._announce(entry, "Research failed", entry["result"], session_id)
                return False
        entry["status"] = status
        ended_ping(session_id, entry)
        self._announce_done(session_id, entry)
        return True

    def _save_result(self, session_id: str, entry: dict, status: Optional[str] = None, strict: bool = False):
        """Persist result to disk. Strict re-raises."""
        try:
            path = _research_json_path(session_id)
            if path is None:
                logger.error("Refusing to save research result for invalid session_id: %r", session_id)
                if strict:
                    raise ValueError("invalid research id")
                return
            sources = []
            raw_findings = []
            researcher = entry.get("researcher")
            if researcher and researcher.findings:
                sources = self._extract_sources(researcher.findings)
                raw_findings = self._extract_raw_findings(researcher.findings)
            entry["sources"] = sources
            source_state = ""
            source_coverage = {}
            analyzed_urls = []
            navigation_trace = []
            action_trace = []
            if researcher:
                analyzed_urls = list(getattr(researcher, "analyzed_urls", []) or [])
                trace = getattr(researcher, "navigation_trace", []) or []
                navigation_trace = list(trace) if isinstance(trace, list) else []
                planned = getattr(researcher, "action_trace", []) or []
                action_trace = list(planned) if isinstance(planned, list) else []
                try:
                    source_state = researcher._source_state_summary()
                    coverage = researcher._source_coverage()
                    source_coverage = coverage if isinstance(coverage, dict) else {}
                except Exception:
                    source_state = ""
                    source_coverage = {}

            data = {
                "query": entry["query"],
                "status": status or entry["status"],
                "stopped_reason": entry.get("stopped_reason") or None,
                "result": entry["result"],
                "raw_report": entry.get("raw_report", ""),
                "sources": sources,
                "raw_findings": raw_findings,
                "analyzed_urls": analyzed_urls,
                "source_state": source_state,
                "source_coverage": source_coverage,
                "navigation_trace": navigation_trace,
                "action_trace": action_trace,
                "stats": entry.get("stats"),
                "category": entry.get("category"),
                "mode": entry.get("mode") or "research",
                "started_at": entry["started_at"],
                "completed_at": entry.get("ended_at") or time.time(),
                "chat_id": entry.get("chat_id") or None,
                # SECURITY: owner stamp for per-user route filtering.
                "owner": entry.get("owner", ""),
            }
            def _merge(d):
                d.pop("consumed", None)
                d.update(data)
            update_research_json(session_id, _merge)
            logger.info(f"Research result saved to {path}")
        except Exception as e:
            logger.error(f"Failed to save research result: {e}")
            if strict:
                raise

    @staticmethod
    def _announce_done(session_id: str, entry: dict):
        """research_completed event + notice."""
        try:
            from src.automations.event_bus import fire_event
            fire_event("research_completed", entry.get("owner") or None,
                       data={"research_id": session_id, "query": str(entry.get("query") or "")[:300]})
        except Exception:
            logger.debug("research_completed event dispatch failed", exc_info=True)
        query = str(entry.get("query") or "")[:300]
        reason = entry.get("stopped_reason")
        if reason:
            ResearchHandler._announce(entry, "Research stopped early", f"{query}\nStopped early: {reason}", session_id)
        else:
            ResearchHandler._announce(entry, "Research finished", query, session_id)

    @staticmethod
    def _announce(entry: dict, title: str, body: str, session_id: str):
        try:
            from src.notify import notifications
            notifications.spawn("research_done", title, str(body or "")[:600],
                                owner=entry.get("owner") or None,
                                open=f"#research-{session_id}")
        except Exception:
            logger.debug("research_done notification failed", exc_info=True)

    def _get_session_json(self, session_id: str) -> Optional[dict]:
        """Saved research JSON for session, if any."""
        path = _research_json_path(session_id)
        if path is None:
            return None
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return None

    @staticmethod
    def _format_trace_value(value) -> str:
        text = re.sub(r"\s+", " ", str(value or "")).strip()
        return text.replace("`", "'")

    @staticmethod
    def _research_diagnostics_markdown(data: dict) -> str:
        """Collapsed debug section for visual research reports."""
        if not isinstance(data, dict):
            return ""
        action_trace = data.get("action_trace") if isinstance(data.get("action_trace"), list) else []
        navigation_trace = data.get("navigation_trace") if isinstance(data.get("navigation_trace"), list) else []
        source_state = str(data.get("source_state") or "").strip()
        if not action_trace and not navigation_trace and not source_state:
            return ""

        lines = [
            "",
            "---",
            "",
            '<details markdown="1">',
            "<summary>Research trace</summary>",
            "",
        ]
        if action_trace:
            lines.extend(["### Planned Actions", ""])
            for item in action_trace[-20:]:
                if not isinstance(item, dict):
                    continue
                round_label = f"Round {item.get('round')}" if item.get("round") else "Round"
                source = ResearchHandler._format_trace_value(item.get("source") or "planner")
                tool = ResearchHandler._format_trace_value(item.get("tool") or "tool")
                requested_by = ResearchHandler._format_trace_value(item.get("requested_by") or "")
                target = ResearchHandler._format_trace_value(item.get("query") or item.get("url") or "")
                if item.get("status") == "skipped":
                    reason = ResearchHandler._format_trace_value(item.get("reason") or "skipped")
                    lines.append(f"- **{round_label}** `{source}` skipped `{tool}` {target} — {reason}")
                else:
                    alias = f" via `{requested_by}`" if requested_by and requested_by != tool else ""
                    lines.append(f"- **{round_label}** `{source}` -> `{tool}`{alias} {target}")
            lines.append("")
        if navigation_trace:
            lines.extend(["### Navigation", ""])
            for item in navigation_trace[-20:]:
                if not isinstance(item, dict):
                    continue
                tool = ResearchHandler._format_trace_value(item.get("tool") or "tool")
                status = ResearchHandler._format_trace_value(item.get("status") or "unknown")
                target = ResearchHandler._format_trace_value(item.get("query") or item.get("title") or item.get("url") or "")
                meta = []
                if item.get("results") is not None:
                    meta.append(f"{item.get('results')} results")
                if item.get("source_kind"):
                    meta.append(ResearchHandler._format_trace_value(item.get("source_kind")))
                if item.get("source_score") is not None:
                    meta.append(f"{item.get('source_score')}/100")
                suffix = f" ({'; '.join(meta)})" if meta else ""
                lines.append(f"- `{tool}` {target} -> **{status}**{suffix}")
            lines.append("")
        if source_state:
            lines.extend(["### Source State", "", "```text", source_state[:2000], "```", ""])
        lines.append("</details>")
        return "\n".join(lines)

    def get_report_html(self, session_id: str) -> Optional[str]:
        """Visual HTML report, always fresh from JSON."""
        json_path = _research_json_path(session_id)
        if json_path is None:
            return None
        if not json_path.exists():
            logger.warning(f"No JSON found for visual report: {json_path}")
            return None

        try:
            from src.research.visual_report import generate_visual_report

            data = json.loads(json_path.read_text(encoding="utf-8"))
            report_md = data.get("raw_report") or data.get("result", "")
            diagnostics = self._research_diagnostics_markdown(data)
            if diagnostics:
                report_md = f"{report_md.rstrip()}\n{diagnostics}"
            html_content = generate_visual_report(
                question=data.get("query", ""),
                report_markdown=report_md,
                sources=data.get("sources"),
                stats=data.get("stats"),
                category=data.get("category"),
                session_id=session_id,
                hidden_images=data.get("hidden_images") or [],
            )
            logger.info(f"Visual report generated for {session_id}")
            return html_content
        except Exception as e:
            logger.error(f"Failed to generate visual report: {e}")
            return None

    def hide_image(self, session_id: str, image_url: str) -> bool:
        """Add image_url to persisted hidden_images."""
        path = _research_json_path(session_id)
        if path is None:
            return False
        if not path.exists():
            return False
        try:
            def _hide(data):
                hidden = data.get("hidden_images") or []
                if image_url in hidden:
                    return False
                data["hidden_images"] = hidden + [image_url]
            update_research_json(session_id, _hide, create=False)
            logger.info(f"Hid image {image_url[:80]} for research {session_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to hide image: {e}")
            return False

    def unhide_all_images(self, session_id: str) -> bool:
        """Clear hidden_images."""
        path = _research_json_path(session_id)
        if path is None:
            return False
        if not path.exists():
            return False
        try:
            update_research_json(session_id, lambda d: d.update(hidden_images=[]), create=False)
            logger.info(f"Cleared hidden_images for research {session_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to unhide images: {e}")
            return False

    @staticmethod
    async def _probe_endpoint(endpoint: str, model: str, headers: dict = None):
        """Probe LLM endpoint/model before research."""
        from src.models.llm_core import llm_call_async
        try:
            logger.info(f"Probing {model} at {endpoint} (has_auth={bool(headers and 'Authorization' in (headers or {}))})")
            await llm_call_async(
                url=endpoint,
                model=model,
                messages=[{"role": "user", "content": "hi"}],
                temperature=0,
                max_tokens=5,
                headers=headers,
                timeout=15,
                max_retries=1,
            )
            logger.info(f"Endpoint probe OK: {model}")
        except Exception as e:
            logger.error(f"Probe failed for {model}: {e}")
            raise RuntimeError(_format_probe_failure(model, e)) from e

    async def call_research_service(
        self,
        query: str,
        llm_endpoint: str,
        llm_model: str,
        max_time: int = 0,
        progress_callback=None,
        _task_entry: dict = None,
        llm_headers: dict = None,
        prior_report: str = "",
        prior_findings: list = None,
        prior_urls: set = None,
        max_rounds: int = 0,
        search_provider: str = None,
        category: str = None,
        extraction_timeout: int = None,
        extraction_concurrency: int = None,
        session_id: str = "",
    ) -> str:
        """Run DeepResearcher; returns formatted report. max_time in seconds."""
        if max_rounds < 0:
            raise ValueError("max_rounds must be 0 or greater")
        allowed_categories = {None, "product", "comparison", "howto", "factcheck"}
        if category not in allowed_categories:
            raise ValueError(f"Unsupported research category: {category}")

        is_continuation = bool(prior_report)
        logger.info(f"{'Continuing' if is_continuation else 'Starting'} IterResearch Deep Research")
        logger.info(f"Query: {query}")
        logger.info(f"LLM: {llm_endpoint} / {llm_model}")
        logger.info(f"Max time: {max_time}s")
        if is_continuation:
            logger.info(f"Prior: {len(prior_findings or [])} findings, {len(prior_urls or set())} URLs")

        if progress_callback:
            progress_callback({"phase": "probing", "model": llm_model})
        await self._probe_endpoint(llm_endpoint, llm_model, llm_headers)

        try:
            from src.research.legacy.deep_research import DeepResearcher

            from src.settings.schema import read as _read_setting
            _max_report_tokens = int(_read_setting("research_max_tokens"))
            _extraction_timeout = _bounded_int(
                extraction_timeout if extraction_timeout is not None else setting("research_extraction_timeout_seconds"),
                default=90,
                minimum=15,
                maximum=3600,
            )
            _extraction_concurrency = _bounded_int(
                extraction_concurrency if extraction_concurrency is not None else setting("research_extraction_concurrency"),
                default=3,
                minimum=1,
                maximum=12,
            )
            _planning_timeout = _bounded_int(
                setting("research_planning_timeout_seconds"),
                default=_extraction_timeout,
                minimum=15,
                maximum=3600,
            )
            _query_timeout = _bounded_int(
                setting("research_query_timeout_seconds"),
                default=_extraction_timeout,
                minimum=15,
                maximum=3600,
            )

            _rounds = rounds_ceiling() if not max_rounds else min(int(max_rounds), rounds_ceiling())
            researcher = DeepResearcher(
                llm_endpoint=llm_endpoint,
                llm_model=llm_model,
                llm_headers=llm_headers,
                max_rounds=_rounds,
                min_rounds=2 if not max_rounds else max(2, _rounds - 2),
                max_time=max_time,
                max_report_tokens=_max_report_tokens,
                extraction_timeout=_extraction_timeout,
                planning_timeout=_planning_timeout,
                query_timeout=_query_timeout,
                extraction_concurrency=_extraction_concurrency,
                progress_callback=progress_callback,
                search_provider=search_provider,
                category=category,
                session_id=session_id,
            )
            if _task_entry is not None:
                _task_entry["researcher"] = researcher

            start_time = time.time()
            report = await researcher.research(
                query,
                prior_report=prior_report,
                prior_findings=prior_findings,
                prior_urls=prior_urls,
            )
            elapsed = time.time() - start_time

            stats = researcher.get_stats()
            logger.info("IterResearch completed successfully")
            for key, value in stats.items():
                logger.info(f"  {key}: {value}")

            if _task_entry is not None:
                _task_entry["raw_report"] = strip_thinking(report)
                _task_entry["stats"] = stats
                _task_entry["category"] = researcher.category or category

            return self._format_research_report(query, report, stats, elapsed)

        except Exception as e:
            logger.error(f"DeepResearcher failed: {e}", exc_info=True)
            if _task_entry is not None:
                # A run's crash is stopped (partial kept) or failed, never a "done" fallback page
                raise
            return await self._fallback_research(query, llm_endpoint, llm_model, max_time, str(e))

    async def _fallback_research(
        self, query: str, llm_endpoint: str, llm_model: str,
        max_time: int, primary_error: str,
    ) -> str:
        return self._handle_research_failure(query, primary_error)

    def _format_research_report(
        self, query: str, full_report: str, stats: dict, elapsed: float,
    ) -> str:
        """Markdown report only; frontend renders sources / findings."""
        full_report = strip_thinking(full_report)
        summary_lines = [
            f"**Duration:** {elapsed:.1f}s",
            f"**Rounds:** {stats.get('Rounds', stats.get('Findings', '?'))}",
            f"**Queries:** {stats.get('Queries', stats.get('Searches', '?'))}",
            f"**URLs Analyzed:** {stats.get('URLs', '?')}",
        ]
        summary_text = " | ".join(summary_lines)

        formatted = f"""---

## Research Summary

{summary_text}

---

{full_report}
"""
        return formatted

    def _format_error_response(self, error_msg: str, query: str) -> str:
        """User-friendly error response."""
        return f"""## Research Engine Unavailable

**Query:** {query}

**Error:** {error_msg}

**Please check:**
1. LLM endpoint is reachable
2. SearXNG is running at the configured instance
3. Application logs for detailed error information

**Troubleshooting:**
- Test basic search: Try the web search toggle first
- Check search config: `/api/search/config`
- Review logs for initialization errors
"""

    def _handle_research_failure(self, query: str, error: str) -> str:
        """Research failure -> basic search fallback."""
        try:
            logger.info("Attempting fallback to basic web search...")
            from src.search.core import comprehensive_web_search

            search_result = comprehensive_web_search(query)

            return f"""## Research Failed - Basic Search Fallback

**Query:** {query}

**Error:** {error}

**Note:** The research engine encountered an error. Here are basic search results instead:

---

### Basic Web Search Results

{search_result}

---

**To fix research:**
1. Check that your LLM endpoint and search provider are properly configured
2. Verify network connectivity
3. Review application logs for detailed error information

Try the web search toggle for simpler queries, or fix the research engine for comprehensive analysis.
"""

        except Exception as e2:
            logger.error(f"Fallback search also failed: {e2}", exc_info=True)
            return f"""## Complete Research Failure

**Primary Error:** {error}
**Fallback Error:** {str(e2)}

**Please check:**
1. Search provider configuration in Settings > Research & Web > Web Search
2. Network connectivity to search APIs
3. Application logs for detailed error information
4. That SearXNG is running (if using SearXNG)

**Debug Info:**
- Search config endpoint: `/api/search/config`
- Test basic search toggle with a simple query first
"""
