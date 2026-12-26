"""JSON value out of a model reply (think blocks, fences, prose, small slips).

One parser for every "the model should answer with JSON" call site.
"""
from __future__ import annotations

import ast
import json
import re
from typing import Any, Callable, List, Optional, Sequence, Union

_MAX_TRIES = 200
_PY_LITERAL_MAX = 20_000
_TRAILING_COMMA_RE = re.compile(r",(\s*[}\]])")
_TOKEN_RE = re.compile(r'["\\{}\[\]]')
_CLOSER = {"{": "}", "[": "]"}
_MISS = object()

Repair = Union[bool, Callable[[str], str]]


def _loads(span: str, repair: Repair, py_literal: bool) -> Any:
    cands = [span]
    if repair:
        cands.append(_TRAILING_COMMA_RE.sub(r"\1", span))
        if callable(repair):
            cands.append(repair(span))
    for cand in cands:
        try:
            return json.loads(cand)
        except (ValueError, TypeError, RecursionError):
            continue
    if py_literal and len(span) <= _PY_LITERAL_MAX:
        try:
            return json.loads(json.dumps(ast.literal_eval(span)))
        except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
            pass
    return _MISS


def _pairs(text: str) -> dict:
    """Opener index -> index after its closer, string-aware. Quotes outside brackets are prose;
    a mismatched closer voids the open brackets (inner closed ones still count). An opener
    left open at the end is retried past it (few rounds: a stray quote or brace in prose)."""
    pairs: dict = {}
    begin = 0
    for _round in range(8):
        stack: List[tuple] = []
        in_str = False
        esc_at = -1  # index a backslash escapes
        for m in _TOKEN_RE.finditer(text, begin):
            ch, i = m.group(), m.start()
            if in_str:
                if i == esc_at:
                    continue
                if ch == "\\":
                    esc_at = i + 1
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                if stack:
                    in_str = True
            elif ch in "{[":
                stack.append((_CLOSER[ch], i))
            elif ch in "}]" and stack:
                want, at = stack.pop()
                if want == ch:
                    pairs.setdefault(at, i + 1)
                else:
                    stack.clear()
        if not stack:
            break
        begin = stack[0][1] + 1
    return pairs


def _close_truncated(span: str) -> List[str]:
    """Closed-off versions of a cut reply, longest first. A cut string is dropped, never closed."""
    stack: List[str] = []
    in_str = esc = False
    cuts: List[tuple] = []
    for i, ch in enumerate(span):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(_CLOSER[ch])
        elif ch in "}]":
            if stack:
                stack.pop()
        elif ch == ",":
            cuts.append((i, tuple(stack)))
            cuts = cuts[-20:]
    out = []
    if not in_str and stack:
        out.append(span.rstrip().rstrip(",") + "".join(reversed(stack)))
    for i, st in reversed(cuts):
        if st:
            out.append(span[:i] + "".join(reversed(st)))
    return out


def _scan(text: str, openers: str, repair: Repair, close_truncated: bool, py_literal: bool) -> List[Any]:
    """Top-level JSON values in ``text`` in order. A broken outer value lets its inner ones count."""
    out: List[Any] = []
    pairs = _pairs(text)
    pos = 0
    tries = 0
    mended = False
    while tries < _MAX_TRIES:
        idx = [i for i in (text.find(o, pos) for o in openers) if i >= 0]
        if not idx:
            break
        start = min(idx)
        tries += 1
        end = pairs.get(start, -1)
        if end > 0:
            v = _loads(text[start:end], repair, py_literal)
            if v is not _MISS:
                out.append(v)
                pos = end
                continue
        elif (callable(repair) or close_truncated) and not mended:
            mended = True
            span = text[start:]
            close = span.rfind(_CLOSER[text[start]])
            cands = [span[:close + 1]] if close > 0 else []
            if close_truncated:
                cands += _close_truncated(span)
            for cand in cands:
                v = _loads(cand, repair, py_literal)
                if v is not _MISS:
                    out.append(v)
                    return out
        pos = start + 1
    return out


def _answer(text: str, prose: bool) -> str:
    from src.models.text_helpers import strip_think
    return strip_think(text, prose=prose, prompt_echo=False).lstrip("\ufeff")


_KINDS = {object: "{", dict: "{", list: "[", "object": "{", "list": "[", "any": "{[", None: "{["}


def reply_json(raw: Any, *, kind: Any = object, keys: Optional[Sequence[str]] = None,
               accept: Optional[Callable[[Any], Any]] = None, pick: str = "first",
               result_tag: Optional[str] = None, tag_required: bool = True,
               repair: Repair = True, close_truncated: bool = False,
               prose: bool = False, py_literal: bool = False) -> Any:
    """JSON value from a model reply, or None.

    kind: object (dict), list, or "any" (a flat list loses to a dict / nested list). keys: a dict needs one of them.
    accept(value) -> value to keep or None (extra validation).
    pick: "first" / "last" match, "only" (None when several top-level values match),
    or "all" (every match in order).
    result_tag: only ``<tag>...</tag>`` blocks count; with none, the whole reply counts
    unless tag_required. repair: trailing commas (a callable adds its own fix-up).
    close_truncated: close a reply cut mid-JSON (cut strings dropped).
    prose: also drop leading untagged reasoning. py_literal: accept Python dict syntax.
    """
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", "replace")
    text = _answer(str(raw or ""), prose)
    if not text:
        return None
    openers = _KINDS.get(kind, "{[")
    want = dict if openers == "{" else list if openers == "[" else (dict, list)
    regions = [text]
    if result_tag:
        tag = re.escape(result_tag)
        found = re.findall(rf"<{tag}>([\s\S]*?)</{tag}>", text, re.I)
        if found:
            regions = found
        elif tag_required:
            return None
    values: List[Any] = []
    for region in regions:
        values += _scan(region, openers, repair, close_truncated, py_literal)
    kept = []
    for v in values:
        if not isinstance(v, want):
            continue
        if keys and not (isinstance(v, dict) and any(k in v for k in keys)):
            continue
        if accept is not None:
            v = accept(v)
            if v is None:
                continue
        kept.append(v)
    if not kept:
        return None
    if pick == "all":
        return kept
    if openers == "{[" and pick != "only":
        # "any": a flat list (a "[1]" citation in prose) loses to a structured value
        rich = [v for v in kept if isinstance(v, dict) or any(isinstance(x, (dict, list)) for x in v)]
        kept = rich or kept
    if pick == "only":
        return kept[0] if len(kept) == 1 else None
    return kept[-1] if pick == "last" else kept[0]
