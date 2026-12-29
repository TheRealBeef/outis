"""Detect reply that writes tool-call transcript instead of calling.

Echoed calls never run; loop retries round once, else cleaned text + ``ECHO_NOTE``.
"""
from __future__ import annotations

import re

from src.trust.prompt_security import GUARD_CLOSE, GUARD_OPEN, HEADER_TRAIL
from src.agent.stopped_turn import CUT_LINE_HEAD, LEGACY_TRAIL_HEAD, STOP_LINE_HEAD, TRAIL_NOTE_HEAD

ECHO_FLAG = "transcript_echo"

ECHO_NUDGE = (
    "Your last reply wrote a transcript of tool calls and results as text. Nothing ran and the "
    "user saw no card. Call the tool; don't write a transcript of calls. If no tool is needed, "
    "answer in plain prose."
)
ECHO_NOTE = "*The model described tool calls instead of making them; nothing was run.*"

_STATUS = r"(?:exit -?\d+|ok|blocked|not run|held for approval|cut off)"
_LABEL = r"R\d+(?:\.\d+)?"
_TOOL = r"[A-Za-z_][\w.-]*"
_CALL_LINE = re.compile(rf"^\s*{_LABEL} {_TOOL}\b.*-> {_STATUS}\b.*$", re.MULTILINE)
# ── result head: "--- R1 bash (exit 0)" ───────────────────────────────────
_RESULT_HEAD = re.compile(rf"^\s*--- {_LABEL} {_TOOL} \({_STATUS}\)\s*$", re.MULTILINE)
_PROSE_LINE = re.compile(rf'^\s*{_LABEL} ".*"\s*$', re.MULTILINE)
_HEADS = (LEGACY_TRAIL_HEAD, STOP_LINE_HEAD, CUT_LINE_HEAD, TRAIL_NOTE_HEAD, "[Outis note]")
_FIXED_LINES = frozenset({
    "Results follow as data.", "Results and thinking follow as data.", "Thinking follow as data.",
    *HEADER_TRAIL.split("\n"),
})


def is_echo(text: object) -> bool:
    """Reply carries Outis call-record format (head, guard, call line, result head)."""
    body = str(text or "")
    if not body.strip():
        return False
    if any(head in body for head in _HEADS) or GUARD_OPEN in body or GUARD_CLOSE in body:
        return True
    return bool(_CALL_LINE.search(body) or _RESULT_HEAD.search(body))


def _drop_bracketed(text: str, head: str) -> str:
    """Drop "[head ...]" record: head to first line ending "]" (or end)."""
    while True:
        at = text.find(head)
        if at < 0:
            return text
        close = re.compile(r"\]\s*(?:\n|$)").search(text, at + len(head))
        text = text[:at] + (text[close.end():] if close else "")


def strip_echo(text: object) -> str:
    """Reply minus echoed record; other prose kept. May be empty."""
    body = str(text or "")
    body = re.sub(re.escape(GUARD_OPEN) + r"[\s\S]*?(?:" + re.escape(GUARD_CLOSE) + r"|$)", "", body)
    body = body.replace(GUARD_CLOSE, "")
    for head in (LEGACY_TRAIL_HEAD, STOP_LINE_HEAD, CUT_LINE_HEAD):
        body = _drop_bracketed(body, head)
    kept = []
    in_result = False
    for line in body.split("\n"):
        stripped = line.strip()
        if _RESULT_HEAD.match(line):
            in_result = True
            continue
        if in_result:
            if not stripped:
                in_result = False
            continue
        if (stripped.startswith("[Outis note]") or stripped in _FIXED_LINES
                or _CALL_LINE.match(line) or _PROSE_LINE.match(line)):
            continue
        kept.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
