"""Result outcome, one place.

A tool result carries ``ok`` / ``partial`` / ``failed`` / ``changed`` (done, not as asked). Explicit
``tool_outcome`` wins; else derived from structured keys (exit_code, error, partial, stopped, skipped,
truncated, degraded_mode), never from prose. ``format_tool_result`` shows it on the heading line.
The reading (``derive``, ``succeeded``, ``failure_kind``) lives in ``core/tool_outcome.py``, the one success rule.
Notes: ``tool_notes`` [{kind, text}], kinds ``changed`` > ``lost`` > ``info``; first two lead the body.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.tool_outcome import derive, failure_kind, succeeded
from src.constants import (
    TOOL_NOT_RUN_HEADING, TOOL_NOTE_KINDS, TOOL_NOTE_LABELS, TOOL_NOTE_LEAD_KINDS, TOOL_NOTES_KEY, TOOL_OUTCOME_KEY,
    TOOL_OUTCOME_REASON_KEY, TOOL_OUTCOMES, TOOL_RETIRED,
)

OK, PARTIAL, FAILED, CHANGED = TOOL_OUTCOMES

KEYS = frozenset({TOOL_OUTCOME_KEY, TOOL_OUTCOME_REASON_KEY, TOOL_NOTES_KEY})

_SEVERITY = {OK: 0, CHANGED: 1, PARTIAL: 2, FAILED: 3}


def set_outcome(result: Dict[str, Any], outcome: str, reason: str = "") -> Dict[str, Any]:
    """Set (never lower) the result's outcome; returns ``result``."""
    if outcome not in TOOL_OUTCOMES:
        raise ValueError(f"unknown outcome {outcome!r}")
    have = result.get(TOOL_OUTCOME_KEY)
    if have in _SEVERITY and _SEVERITY[have] > _SEVERITY[outcome]:
        return result
    result[TOOL_OUTCOME_KEY] = outcome
    if reason:
        result[TOOL_OUTCOME_REASON_KEY] = str(reason)
    else:
        result.pop(TOOL_OUTCOME_REASON_KEY, None)
    return result


def add_note(result: Dict[str, Any], kind: str, text: str) -> Dict[str, Any]:
    """Append a note of ``kind`` (changed / lost / info); returns ``result``."""
    if kind not in TOOL_NOTE_KINDS:
        raise ValueError(f"unknown note kind {kind!r}")
    text = str(text or "").strip()
    if text:
        result.setdefault(TOOL_NOTES_KEY, []).append({"kind": kind, "text": text})
    return result


def stamp(event: Dict[str, Any], result: Any) -> Dict[str, Any]:
    """Carry ``result``'s outcome onto a stored / streamed tool event (``tool_outcome`` when not ok,
    ``blocked``; nothing for a held call), so readers decide as ``succeeded(result)`` did; returns ``event``."""
    if failure_kind(result) == "held":
        return event
    outcome, reason = derive(result)
    if not succeeded(result) and outcome != FAILED:
        outcome, reason = FAILED, ""
    if outcome != OK:
        event[TOOL_OUTCOME_KEY] = outcome
        if reason:
            event[TOOL_OUTCOME_REASON_KEY] = reason
    if isinstance(result, dict) and result.get("blocked"):
        event["blocked"] = True
    return event


def heading_suffix(result: Any) -> str:
    """`` [partial: why]`` for the heading line; "" when ok."""
    outcome, reason = derive(result)
    if outcome == OK:
        return ""
    return f" [{outcome}: {reason}]" if reason else f" [{outcome}]"


def notes(result: Any) -> Tuple[List[str], List[str]]:
    """(lead lines, info lines), ordered changed > lost > info."""
    raw = result.get(TOOL_NOTES_KEY) if isinstance(result, dict) else None
    if not isinstance(raw, list):
        return [], []
    rows = [n for n in raw if isinstance(n, dict) and n.get("kind") in TOOL_NOTE_KINDS and n.get("text")]
    rows.sort(key=lambda n: TOOL_NOTE_KINDS.index(n["kind"]))
    lead = [f"{TOOL_NOTE_LABELS[n['kind']]}: {n['text']}" for n in rows if n["kind"] in TOOL_NOTE_LEAD_KINDS]
    info = [f"{TOOL_NOTE_LABELS[n['kind']]}: {n['text']}" for n in rows if n["kind"] not in TOOL_NOTE_LEAD_KINDS]
    return lead, info


def outcome_of(result: Any) -> Optional[str]:
    """Outcome word, or None for ok (UI / logs)."""
    outcome, _ = derive(result)
    return None if outcome == OK else outcome


def not_run_text(dropped: Any) -> str:
    """One heading line per dropped call: ``### name [failed: not run: why]`` (repeats counted)."""
    seen: Dict[Tuple[str, str], int] = {}
    for item in dropped or ():
        try:
            name, why = item
        except (TypeError, ValueError):
            continue
        key = (str(name or "?"), " ".join(str(why or "").split()))
        seen[key] = seen.get(key, 0) + 1
    lines = []
    for (name, why), n in seen.items():
        why = TOOL_RETIRED.get(name, why)
        times = f" (x{n})" if n > 1 else ""
        lines.append(f"### {name}{times} [{FAILED}: {TOOL_NOT_RUN_HEADING}: {why}]" if why
                     else f"### {name}{times} [{FAILED}: {TOOL_NOT_RUN_HEADING}]")
    return "\n".join(lines)
