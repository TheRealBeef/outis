"""Agent loop completion verifier and empty/thin final reply fallbacks."""

import logging
from typing import Sequence

from core.sse import format_sse
from src.constants import UNKNOWN_TOOL_NO_ANSWER
from src.models import time_ledger as _time_ledger
from src.models.text_helpers import strip_closed_think_blocks
from src.settings.read import setting
from src.agent.loop_common import _visible_response_text
from src.agent.loop_summaries import _ody_qwen_terminal_tool_summary

logger = logging.getLogger("src.agent.loop")


_VERIFIER_EFFECTFUL_TOOLS = {
    "create_document", "update_document", "edit_document",
    "bash", "python", "write_file", "edit_file",
}
_VERIFIER_MAX_ROUNDS = 2


def _build_actions_snapshot(tool_events: list, limit: int = 8000) -> str:
    """Compact record of this turn's actions for verifier."""
    parts = []
    for ev in tool_events:
        tool = ev.get("tool", "?")
        cmd = (ev.get("command") or "").strip()
        out = (ev.get("output") or "").strip()
        rc = ev.get("exit_code")
        head = f"[{tool}] {cmd}" if cmd else f"[{tool}]"
        rc_s = f" (exit {rc})" if rc not in (None, 0) else ""
        body = (out[:1200] + " …") if len(out) > 1200 else (out or "(no output)")
        parts.append(f"{head}{rc_s}\n-> {body}")
    dropped = 0
    while len(parts) > 1 and len("\n\n".join(parts)) > limit:
        parts.pop(0)
        dropped += 1
    snap = "\n\n".join(parts)
    if dropped:
        snap = f"[{dropped} earlier action(s) not shown]\n\n" + snap
    return snap[-limit:] if len(snap) > limit else snap


class VerifierVerdict(list):
    """Failure reasons; ``checked`` False = the check could not run (not a pass)."""

    def __init__(self, reasons=(), *, checked: bool = True, why: str = ""):
        super().__init__(reasons)
        self.checked = checked
        self.why = why


async def _run_verifier_subagent(
    instruction: str, actions_snapshot: str,
    *, endpoint_url: str, model: str, headers: dict,
) -> list:
    """Fresh-context completion verifier. Returns failure reasons; empty = pass. Call failure / no verdict line ->
    empty with ``checked=False`` (never blocks, never reads as a pass).
    """
    from src.models.llm_core import llm_call_async
    prompt = (
        "You are an independent verifier. Another assistant just claimed the "
        "following task is complete. Using ONLY the request and the record of "
        "what it actually did, decide whether that claim is correct. Be strict: "
        "only say SUCCESS if the work genuinely satisfies the request.\n\n"
        f"<user_request>\n{(instruction or '')[:4000]}"
        f"{' [request cut here]' if len(instruction or '') > 4000 else ''}\n</user_request>\n\n"
        f"<actions_taken>\n{actions_snapshot[:8000]}\n</actions_taken>\n\n"
        "<checklist>\n"
        "1. Every concrete deliverable the request asked for was actually produced\n"
        "2. Outputs/edits match what was asked — nothing missing, no extra or unrequested changes\n"
        "3. Tool results show success, not errors or empty output that got ignored\n"
        "4. Anything the request said to leave alone was left unchanged\n"
        "</checklist>\n\n"
        "Reason briefly (2-3 sentences max). Then output EXACTLY one of:\n"
        "  VERIFICATION: SUCCESS\n"
        "  VERIFICATION: FAIL: <one short sentence per issue, semicolon-separated>\n"
        "Output nothing after the VERIFICATION line."
    )
    try:
        from src.constants import UI_HELPER_TIMEOUT_SECONDS
        from src.models.llm_core import helper_call_kwargs
        with _time_ledger.purpose("verifier"):
            raw = await llm_call_async(
                url=endpoint_url, model=model,
                messages=[{"role": "user", "content": prompt}],
                headers=headers, temperature=0.0, timeout=UI_HELPER_TIMEOUT_SECONDS,
                **helper_call_kwargs(600),
            )
    except Exception as e:
        logger.warning(f"[agent] verifier subagent failed: {e}")
        return VerifierVerdict(checked=False, why=f"verifier call failed ({type(e).__name__})")
    raw = strip_closed_think_blocks(raw or "")
    last_v = None
    for line in raw.splitlines():
        if "VERIFICATION:" in line:
            last_v = line.strip()
    if not last_v:
        return VerifierVerdict(checked=False, why="verifier gave no verdict")
    if "VERIFICATION: FAIL:" not in last_v:
        return VerifierVerdict()
    reasons = last_v.split("VERIFICATION: FAIL:", 1)[1].strip()
    return VerifierVerdict(r.strip() for r in reasons.split(";") if r.strip())


def _empty_response_fallback(
    full_response: str,
    round_reasoning: str,
    tool_events: list,
    unoffered: Sequence[str] = (),
) -> tuple:
    """End-of-loop empty-response guard; ``unoffered`` = names called that the turn has no tool for.
    Returns (final_response, chunk): chunk = SSE string or None.
    """
    if _visible_response_text(full_response):
        return full_response, None
    if tool_events:
        from src.tools.failures import no_answer_text, short_reason
        _failures = []
        for event in tool_events:
            if not isinstance(event, dict):
                continue
            approval = event.get("ask_user")
            if isinstance(approval, dict) and approval.get("kind") == "tool_approval":
                continue
            output = str(event.get("output") or event.get("error") or "").strip()
            exit_code = event.get("exit_code")
            failed = (
                event.get("error")
                or exit_code not in (None, 0)
                or output.lower().startswith(("error", "failed", "blocked"))
            )
            if failed and output:
                tool_name = str(event.get("tool") or "Tool").strip()
                _failures.append(f"{tool_name} failed: {short_reason(event.get('error') or output)}")
        if _failures:
            message = no_answer_text(_failures)
            return message, format_sse({"delta": message})
        for event in reversed(tool_events):
            if str(event.get("tool") or "").strip() != "host_shell":
                continue
            output = str(event.get("output") or "").strip()
            if output:
                return output, format_sse({"delta": output})
        # Successful structured tools never leave blank turn.
        for event in reversed(tool_events):
            if not isinstance(event, dict) or event.get("context_only"):
                continue
            summary = _ody_qwen_terminal_tool_summary(event)
            if summary:
                return summary, format_sse({"type": "final_response", "content": summary})
        for event in reversed(tool_events):
            if not isinstance(event, dict):
                continue
            summary = _ody_qwen_terminal_tool_summary(event)
            if summary:
                return summary, format_sse({"type": "final_response", "content": summary})
        return full_response, None
    if _visible_response_text(round_reasoning):
        return round_reasoning, None
    _error_msg = "The model returned an empty response. Please try again or switch to a different model."
    if unoffered:
        _error_msg = f"{UNKNOWN_TOOL_NO_ANSWER} ({', '.join(str(n)[:80] for n in list(unoffered)[:5])})."
    return _error_msg, format_sse({"delta": _error_msg})


def _answer_after_closed_reasoning(round_reasoning: str) -> str:
    """Answer text left after ``</think>`` inside reasoning."""
    text = str(round_reasoning or "")
    if "</think>" not in text.lower():
        return ""
    return _visible_response_text(text)


_THIN_FINAL_MAX_CHARS = 12


def _thin_final_reply(text: str) -> bool:
    visible = _visible_response_text(text or "", executed_spans=()).strip()
    return not visible or len(visible) <= _THIN_FINAL_MAX_CHARS


THIN_FINAL_REPORT_INSTRUCTION = (
    "Your reply did not say what was done. Using the tool results above, write a "
    "short final report for the user now, as plain text: what changed (with the "
    "page or item names) and anything left open. No further tool calls unless the "
    "request still needs one."
)


def _empty_final_retry_off() -> bool:
    """``agent_empty_final_retry`` setting ``off`` stops reasoning-only continuations and thin-answer retry."""
    try:
        return str(setting("agent_empty_final_retry") or "on").strip().lower() == "off"
    except Exception:
        return False
