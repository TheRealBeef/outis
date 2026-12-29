"""Per-run state of an automation run: current run, prompt framing, answer checks, delivery choice, output rows."""

import contextlib
import contextvars
import json
import logging
import re
from src.constants import AUTOMATION_DEFAULT_OUTPUT_TARGET, AUTOMATIONS_CHAT_FOLDER, UNKNOWN_TOOL_NO_ANSWER
from datetime import datetime, timezone
from src.automations import scheduler as _sched

logger = logging.getLogger(__name__)


def _is_sft_fixture_owner(owner: str | None) -> bool:
    """SFT fixture accounts never auto-fire."""
    return str(owner or "").strip().lower().startswith("sft_")


def _background_owner_filter(column):
    """SQL predicate: real/ownerless accounts, no SFT fixtures."""
    from sqlalchemy import or_
    return or_(column.is_(None), ~column.like("sft\\_%", escape="\\"))


def _utcnow() -> datetime:
    """Naive UTC for automation DB fields."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _keep_in_automations_folder(db, session_id: str) -> bool:
    """Keep automation chat in Automations folder. False if chat gone."""
    from core.database import Session as DbSession
    try:
        row = db.query(DbSession).filter(DbSession.id == session_id).first()
        if row is None or getattr(row, "trashed_at", None) is not None:
            logger.info("automation chat %s is gone; the run makes a new one", session_id)
            return False
        if row.folder != AUTOMATIONS_CHAT_FOLDER:
            row.folder = AUTOMATIONS_CHAT_FOLDER
            db.commit()
    except Exception:
        logger.debug("automation chat %s: folder not restored", session_id, exc_info=True)
        with contextlib.suppress(Exception):
            db.rollback()
    return True


RUN_OUTCOMES = ("success", "partial", "needs_approval", "error")
_RETRYABLE_PARTIAL = frozenset({"no_output", "stream_error", "service_failed"})
_GATE_FREE_SOURCES = frozenset({"manual", "approval", "webhook"})

HOUSEKEEPING_STALL_ACTIONS = frozenset({"organise_tidy", "organise_cards", "organise_harvest",
                                        "photo_read",
                                        "memory_tidy", "wiki_tidy", "documents_tidy",
                                        "entities_tidy", "chats_tidy"})
# per-run facts; contextvar so runs never share
_RUN_INFO: contextvars.ContextVar[dict | None] = contextvars.ContextVar("outis_automation_run_info", default=None)
_ACTIVE_RUN_IDS: dict = {}


def current_automation_run() -> dict | None:
    """{"automation_id", "output_target"} inside automation run, else None."""
    info = _RUN_INFO.get()
    if not info or not info.get("automation_id"):
        return None
    if info.get("run_id") and _ACTIVE_RUN_IDS.get(info["automation_id"]) != info["run_id"]:
        return None
    if "output_target" not in info:
        target = AUTOMATION_DEFAULT_OUTPUT_TARGET
        try:
            from core.database import SessionLocal, Automation
            with SessionLocal() as db:
                row = db.query(Automation.output_target).filter(Automation.id == info["automation_id"]).first()
                target = (row[0] if row else None) or AUTOMATION_DEFAULT_OUTPUT_TARGET
        except Exception:
            logger.debug("automation output target lookup failed", exc_info=True)
        info["output_target"] = target
    out = {"automation_id": info["automation_id"], "output_target": info["output_target"]}
    if info.get("automation_name"):
        out["automation_name"] = info["automation_name"]
    if info.get("hop"):
        out["hop"] = int(info["hop"])
    if "exact_tools" in info:
        out["exact_tools"] = info["exact_tools"]
        out["outside_review"] = bool(info.get("outside_review"))
    return out


def _chain_max_hops() -> int:
    from src.constants import AUTOMATION_CHAIN_MAX_HOPS
    return int(AUTOMATION_CHAIN_MAX_HOPS)


def note_run_action(kind: str) -> int:
    """Count agent action ``kind`` in current run; 0 outside run."""
    if _sched.current_automation_run() is None:
        return 0
    info = _RUN_INFO.get()
    if not isinstance(info, dict):
        return 0
    counts = info.setdefault("action_counts", {})
    counts[kind] = int(counts.get(kind, 0)) + 1
    return counts[kind]


_DEFAULT_AUTOMATION_PREAMBLE = ("You are a helpful assistant executing an automation. "
                          "Use available tools to complete the automation thoroughly. "
                          "The user reads only what you pass to send_user: put everything they should see inside it.")
_DATETIME_CONTEXT_PREFIX = ("[Context — current date/time, refreshed each turn; not part of "
                            "your instructions]\n")


def _operating_prompt_enabled() -> bool:
    """Operating prompt on: run text in user context."""
    try:
        from src.agent.prompt.system_prompt import is_enabled
        return bool(is_enabled())
    except Exception:
        return False


_AUTOMATION_RUN_HEADER = "This scheduled run (instructions from the user's saved automation — follow them)"


def _automation_format_lines(automation) -> list:
    """The automation's writing guide (src/vault/formats.py); sent with or without the addendum."""
    if not getattr(automation, "format_guide", None):
        return []
    try:
        from src.vault.formats import automation_lines
        return list(automation_lines(automation))
    except Exception:
        logger.debug("automation format guide not added", exc_info=True)
        return []


def _automation_context_text(automation, *, approved_calls=None, warnings=None) -> str:
    """run-specific user message; only the format guide (or "") if operating prompt off.

    User role keeps system prefix cacheable.
    """
    guide = _automation_format_lines(automation)
    addendum = ""
    name = getattr(automation, "name", "") or ""
    try:
        from src.agent.prompt.system_prompt import automation_run_addendum
        from src.automations.schedule import describe_output_target
        target = describe_output_target(getattr(automation, "output_target", None), name)
        outside = None
        try:
            from src.automations.tool_families import offered_tools_for_automation, automation_outside_tools
            offered = offered_tools_for_automation(automation)
            if offered is not None:
                outside = automation_outside_tools(automation)
        except Exception:
            logger.debug("automation tool families unavailable", exc_info=True)
        raw_target = getattr(automation, "output_target", None)
        save_to = getattr(automation, "save_to", None)
        if save_to:
            from src.automations.doc_delivery import describe_doc_target
            target = f"{target}, and also to {describe_doc_target(save_to)}"
            if (raw_target or AUTOMATION_DEFAULT_OUTPUT_TARGET) in ("session", "inbox"):
                raw_target = save_to
        addendum = automation_run_addendum(target, target=raw_target, outside=outside)
    except Exception:
        logger.debug("automation run addendum unavailable", exc_info=True)
    if not addendum:
        return "\n".join(guide).strip()
    lines = [f"Automation: \"{name or 'Untitled automation'}\"."]
    if str(getattr(automation, "state_json", None) or "").strip():
        lines.append("This run continues earlier work of this automation: go on from the previous run's notes "
                     "(below); do not redo finished steps.")
    for tool, content in approved_calls or ():
        call = f"{tool} {str(content or '')}".strip()
        if len(call) > 2000:
            call = call[:2000] + " [...]"
        lines.append(f"The user approved this call held in the previous run; at that step make exactly this call: {call}")
    for warning in warnings or ():
        lines.append(str(warning))
    lines.extend(guide)
    return "\n".join(lines) + "\n\n" + addendum


def _automation_run_message(automation, *, approved_calls=None, warnings=None) -> dict | None:
    """Run instructions as own user message, after date/time context."""
    text = _automation_context_text(automation, approved_calls=approved_calls, warnings=warnings)
    if not text:
        return None
    return {"role": "user", "content": f"{_AUTOMATION_RUN_HEADER}\n{text}"}


_PARTIAL_REASONS = {
    "steps_exhausted": "the step limit ran out before a final answer",
    "no_final_answer": "the run ended without a final answer",
    "no_output": "the model returned no answer",
    "stream_error": "the model stream failed part-way",
    "answer_cut_off": "the answer stopped at the model's output limit (marked where it was cut)",
    "plain_fallback": "the agent loop failed, so this answer was written without tools",
    "service_failed": "a service the automation needs failed (none of its tool calls worked)",
    "stuck": "the run kept repeating steps that did not help, so it was stopped early",
    "checks_failed": "the result failed its output checks, so it was not sent",
}

_PLACEHOLDER_ANSWERS = (
    "The model returned an empty response. Please try again or switch to a different model.",
    "Model returned an empty response",
    "Model request failed",
    "(no output)",
)


def _is_placeholder_answer(text) -> bool:
    stripped = str(text or "").strip()
    if stripped.startswith(UNKNOWN_TOOL_NO_ANSWER):
        return True
    return not stripped or any(stripped == p or stripped.startswith(p) and len(stripped) < len(p) + 40
                               for p in _PLACEHOLDER_ANSWERS)


_ANNOUNCEMENT_RE = re.compile(
    r"\b(?:let\s+me(?!\s+know\b)|i[’']?ll\s+now|i\s+will\s+now|now\s+i[’']?ll|next,?\s+i[’']?ll|"
    r"i[’']?m\s+going\s+to|i\s+am\s+going\s+to|"
    r"i[’']?ll\s+(?:call|try|use|run|check|search|fetch|look|start|continue|retry|proceed))\b",
    re.IGNORECASE)
_ANNOUNCEMENT_MAX_CHARS = 300


def _is_announcement_only(text) -> bool:
    """Short answer announcing next step instead of result."""
    stripped = str(text or "").strip()
    return 0 < len(stripped) <= _ANNOUNCEMENT_MAX_CHARS and bool(_ANNOUNCEMENT_RE.search(stripped))


# Delivery choice from set_delivery tool (last call wins). "quiet": skip outbound + save_to; "push": phone
# heading/priority.
RUN_DELIVERY_MODES = ("normal", "quiet", "push")
PUSH_TITLE_MAX_CHARS = 120


def push_fields(note=None, priority=None) -> dict:
    """{"title", "priority"}, valid fields only."""
    push: dict = {}
    title = " ".join(str(note or "").split())
    if title and len(title) <= PUSH_TITLE_MAX_CHARS:
        push["title"] = title
    try:
        level = int(str(priority).strip()) if priority not in (None, "") else 0
    except ValueError:
        level = 0
    if 1 <= level <= 5:
        push["priority"] = level
    return push


def set_run_delivery(args) -> dict:
    """set_delivery tool. Error outside run or bad mode."""
    info = _RUN_INFO.get() if _sched.current_automation_run() is not None else None
    if not isinstance(info, dict):
        return {"error": "set_delivery works only inside an automation run.", "exit_code": 1}
    args = args if isinstance(args, dict) else {}
    mode = str(args.get("mode") or "").strip().lower()
    if mode not in RUN_DELIVERY_MODES:
        return {"error": "mode must be normal, quiet or push.", "exit_code": 1}
    record = {"mode": mode}
    if mode == "push":
        record.update(push_fields(args.get("note"), args.get("priority")))
    info["delivery"] = record
    return {"output": "Delivery: " + json.dumps(record, ensure_ascii=False), "delivery": record, "exit_code": 0}


def run_delivery(run_info) -> dict:
    """Recorded delivery; {"mode": "normal"} if none."""
    record = run_info.get("delivery") if isinstance(run_info, dict) else None
    if isinstance(record, dict) and record.get("mode") in RUN_DELIVERY_MODES:
        return dict(record)
    return {"mode": "normal"}


def is_quiet_run(run) -> bool:
    """Finished run with quiet delivery."""
    return _json_obj_or_empty(getattr(run, "details", None)).get("delivery") == "quiet"


def note_unreachable(dependency: str, detail: str = "") -> None:
    """Inside a run, a dependency's client could not reach it (connection refused, DNS, timeout). A run that then
    fails without having changed anything ends ``skipped`` (scheduler ``_finish_skipped``)."""
    info = _RUN_INFO.get()
    if isinstance(info, dict) and not info.get("unreachable"):
        info["unreachable"] = {"dependency": str(dependency or "a service")[:120], "detail": str(detail or "")[:300]}


def run_open_link(automation_id, run_id=None) -> str:
    """in-app link #automation-<id>&run=<run id>."""
    from urllib.parse import quote
    if not automation_id:
        return ""
    link = "#automation-" + quote(str(automation_id), safe="")
    return link + ("&run=" + quote(str(run_id), safe="") if run_id else "")


def _delivery_error_text(exc) -> str:
    """user-facing delivery error; no exception class, no URLs."""
    text = str(exc or "").strip() or "delivery failed"
    text = re.sub(r"^(?:[A-Za-z_][\w.]*(?:Error|Exception|Timeout|Refused)\b:?\s*)+", "", text) or text
    return _alert_text(text, 300)


def _partial_reason_text(reason: str) -> str:
    return _PARTIAL_REASONS.get(reason or "", reason or "incomplete run")


class AutomationRunTimeout(Exception):
    """Run exceeded automation_run_timeout_seconds."""


class UnregisteredEndpointError(RuntimeError):
    """run's endpoint not registered for its owner; never called, no plain fallback."""


class AutomationOutput(str):
    """Run text plus how it ended.

    Attrs: outcome ("success" | "partial" | "needs_approval" | "error"), reason,
    tool_failures, steps, tokens, server_check.
    """

    outcome = "success"
    reason = ""
    tool_failures: tuple = ()
    steps = None
    tokens = None
    server_check: tuple = ()

    def __new__(cls, text="", *, outcome="success", reason="", tool_failures=None, steps=None, tokens=None,
                server_check=None):
        obj = super().__new__(cls, text or "")
        obj.outcome = outcome if outcome in RUN_OUTCOMES else "success"
        obj.reason = reason or ""
        obj.tool_failures = list(tool_failures or [])
        obj.steps = steps
        obj.tokens = tokens
        obj.server_check = list(server_check or [])
        return obj

    def with_text(self, text):
        return AutomationOutput(text, outcome=self.outcome, reason=self.reason, tool_failures=self.tool_failures,
                          steps=self.steps, tokens=self.tokens, server_check=self.server_check)


def _set_cols(obj, **values) -> None:
    """Set only columns that exist (older tables may lack some)."""
    cls = type(obj)
    for name, value in values.items():
        if hasattr(cls, name):
            setattr(obj, name, value)


def _json_obj_or_empty(raw) -> dict:
    """JSON object column as dict ({} if empty/bad)."""
    try:
        value = json.loads(raw) if isinstance(raw, str) and raw else None
    except ValueError:
        value = None
    return value if isinstance(value, dict) else {}


def _new_row(model, **values):
    return model(**{k: v for k, v in values.items() if hasattr(model, k)})


_URL_RE = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.IGNORECASE)


def _alert_text(error_text, limit: int = 300) -> str:
    """alert-safe error text: no URLs, one paragraph."""
    text = _URL_RE.sub("<url>", str(error_text or "unknown error"))
    from core.text_clip import clip
    return clip(text, limit, flat=True)
