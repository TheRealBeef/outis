"""Tool result success, one rule (no src feature imports: trust, tools, agent, lookout use it).

``derive`` reads the outcome (ok / partial / failed / changed) from structured keys, never prose; explicit
``tool_outcome`` wins. ``succeeded`` (the call ran and did its work) and ``failure_kind`` (why not) decide
everywhere: trust gates, effects journal, stopped-turn trail, failed-round guard, System Review.
"""
from __future__ import annotations

from typing import Any, Tuple

from src.constants import (
    TOOL_INVALID_INPUT_KEY, TOOL_OUTCOME_KEY, TOOL_OUTCOME_REASON_KEY, TOOL_OUTCOMES, TOOL_TRANSIENT_FAILURE_KINDS,
    TOOL_TRANSIENT_KEY, MCP_HELD_POLICY,
)

OK, PARTIAL, FAILED, CHANGED = TOOL_OUTCOMES


def _count(value: Any) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return max(0, value)
    if isinstance(value, (list, tuple, set, dict)):
        return len(value)
    return 1 if str(value or "").strip() else 0


def _words(value: Any) -> str:
    return value.replace("_", " ").strip() if isinstance(value, str) else ""


def derive(result: Any) -> Tuple[str, str]:
    """(outcome, reason) from the result's structured keys."""
    if not isinstance(result, dict):
        return OK, ""
    explicit = result.get(TOOL_OUTCOME_KEY)
    if explicit in TOOL_OUTCOMES:
        return explicit, str(result.get(TOOL_OUTCOME_REASON_KEY) or "")
    code = result.get("exit_code")
    bad_code = isinstance(code, int) and not isinstance(code, bool) and code != 0
    error = result.get("error")
    if bad_code:
        return FAILED, f"exit {code}"
    if result.get("success") is False or result.get("ok") is False:
        return FAILED, ""
    if error and code is None:
        return FAILED, ""
    if error:
        return PARTIAL, ""
    if result.get("stopped"):
        return PARTIAL, f"stopped: {_words(result['stopped'])}" if _words(result["stopped"]) else "stopped"
    if result.get("degraded_mode"):
        return PARTIAL, _words(result["degraded_mode"])
    if result.get("partial"):
        return PARTIAL, _words(result["partial"])
    skipped = _count(result.get("skipped"))
    if skipped and not isinstance(result.get("skipped"), bool):
        return PARTIAL, f"{skipped} skipped"
    if result.get("truncated") is True:
        return PARTIAL, "truncated"
    return OK, ""


# policy holds: call waited (plan first, tool request refused, plan proposal asked again), never ran
_HELD_POLICIES = frozenset({"plan_first_hold", "request_tools_refused",
                            MCP_HELD_POLICY})


def succeeded(result: Any) -> bool:
    """Call ran and did its work (ok / changed / partial); held, blocked or failed = False."""
    if not isinstance(result, dict) or result.get("blocked") or result.get("approval_required"):
        return False
    return derive(result)[0] != FAILED


def transient(result: Any) -> bool:
    """Failure a later retry may cure: timeout, unreachable host, dropped link, ``retryable``."""
    if not isinstance(result, dict):
        return False
    return (result.get(TOOL_TRANSIENT_KEY) is True or result.get("timed_out") is True
            or result.get("retryable") is True
            or str(result.get("failure_kind") or "").strip().lower() in TOOL_TRANSIENT_FAILURE_KINDS)


def failure_kind(result: Any) -> str:
    """One of ``TOOL_FAILURE_KINDS``: ok / partial (ran), held (waited, not run), input (bad arguments,
    nothing ran), transient (retry may cure), hard."""
    if isinstance(result, dict) and (result.get("approval_required") or result.get("plan_retry")
                                     or result.get("policy") in _HELD_POLICIES):
        return "held"
    if succeeded(result):
        return "partial" if derive(result)[0] == PARTIAL else "ok"
    if not isinstance(result, dict):
        return "hard"
    if result.get(TOOL_INVALID_INPUT_KEY) is True:
        return "input"
    return "transient" if transient(result) else "hard"
