"""Inline unconfirmed claims ``{?claim?}`` (knowledge.md "Wiki review").

A claim the agent inferred (not stated by the user or a source) sits wrapped in the page text, so the mark
travels with the claim. Confirm = unwrap; correct = replace the whole marker. Fenced code is left alone.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

MARK_RE = re.compile(r"\{\?(?!\s)([^\n{}]*?\S)\?\}")
_FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})")


class ClaimError(ValueError):
    """No such claim / ambiguous claim (message for the model / user)."""


def _code_spans(body: str) -> List[Tuple[int, int]]:
    """Offsets of fenced code blocks and inline code."""
    spans, pos, fence, start = [], 0, None, 0
    for line in body.splitlines(keepends=True):
        m = _FENCE_RE.match(line)
        if fence is None and m:
            fence, start = m.group(2)[0] * 3, pos
        elif fence is not None and m and m.group(2).startswith(fence):
            spans.append((start, pos + len(line)))
            fence = None
        pos += len(line)
    if fence is not None:
        spans.append((start, len(body)))
    for m in re.finditer(r"`[^`\n]+`", body):
        spans.append((m.start(), m.end()))
    return spans


def find(body: Any) -> List[Dict[str, Any]]:
    """``[{n, claim, start, end, line}]`` (1-based n and line) of the markers outside code."""
    body = str(body or "")
    code = _code_spans(body)
    out = []
    for m in MARK_RE.finditer(body):
        if any(a <= m.start() < b for a, b in code):
            continue
        out.append({"n": len(out) + 1, "claim": m.group(1), "start": m.start(), "end": m.end(),
                    "line": body.count("\n", 0, m.start()) + 1})
    return out


def count(body: Any) -> int:
    return len(find(body))


def claims(body: Any) -> List[str]:
    return [c["claim"] for c in find(body)]


def wrap(text: Any) -> str:
    """``{?text?}`` (one line)."""
    t = " ".join(str(text or "").split()).replace("{", "(").replace("}", ")")
    return "{?" + t + "?}" if t else ""


def strip(body: Any) -> str:
    """Body with every marker unwrapped (plain claims kept)."""
    body = str(body or "")
    for c in reversed(find(body)):
        body = body[:c["start"]] + c["claim"] + body[c["end"]:]
    return body


def pick(body: Any, which: Any) -> Dict[str, Any]:
    """One marker by number (1-based) or by its claim text (exact, else the one containing it)."""
    marks = find(body)
    if not marks:
        raise ClaimError("This page has no unconfirmed claims ({?...?}).")
    if isinstance(which, int) or (isinstance(which, str) and which.strip().isdigit()):
        n = int(which)
        if 1 <= n <= len(marks):
            return marks[n - 1]
        raise ClaimError(f"Claim number {n}: the page has {len(marks)}.")
    want = " ".join(str(which or "").split()).strip("{}?").strip()
    if not want:
        raise ClaimError("Name the claim: its number (1 = first) or its text.")
    exact = [c for c in marks if " ".join(c["claim"].split()).casefold() == want.casefold()]
    if len(exact) == 1:
        return exact[0]
    near = exact or [c for c in marks if want.casefold() in c["claim"].casefold()]
    if len(near) == 1:
        return near[0]
    listed = "; ".join(f'{c["n"]} "{c["claim"][:80]}"' for c in marks[:12])
    raise ClaimError(("Several claims match" if near else "No claim matches") + f"; the page's claims: {listed}.")


def confirm(body: Any, which: Any, text: Optional[str] = None) -> Tuple[str, Dict[str, Any]]:
    """Unwrap one marker (``text`` = optional reworded claim). -> (new body, the marker)."""
    body = str(body or "")
    c = pick(body, which)
    keep = c["claim"] if text is None or not str(text).strip() else " ".join(str(text).split())
    return body[:c["start"]] + keep + body[c["end"]:], c


def correct(body: Any, which: Any, text: Any) -> Tuple[str, Dict[str, Any]]:
    """Replace one marker (or, with no marker matching, one exact plain occurrence) by ``text``."""
    body = str(body or "")
    new = str(text or "").strip()
    if not new:
        raise ClaimError("correct needs `to`: the right statement (it replaces the claim).")
    try:
        c = pick(body, which)
    except ClaimError:
        want = str(which or "").strip()
        if not want or isinstance(which, int) or want.isdigit():
            raise
        hits = [m.start() for m in re.finditer(re.escape(want), body)]
        if len(hits) != 1:
            raise ClaimError(f'"{want[:80]}" is found {len(hits)} times on the page; quote one exact passage.')
        c = {"n": 0, "claim": want, "start": hits[0], "end": hits[0] + len(want),
             "line": body.count("\n", 0, hits[0]) + 1}
    return body[:c["start"]] + new + body[c["end"]:], c
