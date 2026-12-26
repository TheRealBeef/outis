"""Shared verdict call + parser for reviewer-style judges.

Used by the approval reviewer, the goal checker and plan review. Only
``<result>`` blocks of the answer count; reasoning never does. Quoted call text
can carry forged blocks, so blocks that disagree give no verdict (= ask).
"""
from __future__ import annotations

import re
import time
from typing import Any, Callable, Iterable, Optional

_CLOSE_RE = re.compile(r"</(?:think(?:ing)?|thought)\s*>", re.I)
_OPEN_RE = re.compile(r"<(?:think(?:ing)?|thought)\b[^>]*>", re.I)


def answer_text(text: Any) -> str:
    """Answer part of a reply: reasoning blocks dropped, closed or not, any case.

    Only the first closer, with no opener and no ``<result>`` before it, ends template
    reasoning: a quoted call can carry its own ``</think>``, so a later closer never
    hides an earlier verdict (both stay and must agree).
    """
    from src.models.text_helpers import strip_think
    raw = str(text or "")
    close = _CLOSE_RE.search(raw)
    if close:
        head = raw[:close.start()]
        if not _OPEN_RE.search(head) and "<result" not in head.lower():
            raw = raw[close.end():]
    return strip_think(raw, prose=False, prompt_echo=False)


def _default_key(data: dict) -> Any:
    return data.get("verdict")


def parse_verdict(text: Any, *, allowed: Optional[Iterable[str]] = None,
                  check: Optional[Callable[[dict], Optional[dict]]] = None,
                  key: Callable[[dict], Any] = _default_key,
                  allow_bare: bool = False) -> Optional[dict]:
    """JSON verdict from the answer's ``<result>`` blocks, or None.

    Every valid block must agree on ``key(data)``; any disagreement gives None, so a
    forged block can never override the judge's own. allowed: valid ``verdict``
    values. check: extra validation; returns the dict to keep or None. allow_bare:
    verdict-retry replies only; bare ``{...}`` objects count.
    """
    from src.models.reply_json import reply_json
    allowed_set = set(allowed) if allowed is not None else None

    def _accept(data: dict) -> Optional[dict]:
        if allowed_set is not None and data.get("verdict") not in allowed_set:
            return None
        return check(data) if check is not None else data
    found = reply_json(answer_text(text), accept=_accept, pick="all", result_tag="result",
                       tag_required=not allow_bare) or []
    if not found or any(key(d) != key(found[0]) for d in found[1:]):
        return None
    return found[0]


def verdict_reason(data: dict) -> dict:
    """``{"verdict", "reason"}`` with the reason on one line, <= 400 chars."""
    return {"verdict": data["verdict"], "reason": " ".join(str(data.get("reason") or "").split())[:400]}


def _tail(text: str, limit: int) -> str:
    return text if len(text) <= limit else "[...]" + text[-limit:]


def verdict_schema(verdicts: Iterable[str]) -> dict:
    """JSON schema of a ``{"verdict", "reason"}`` answer (goal check, plan review)."""
    return {"type": "object", "properties": {"verdict": {"type": "string", "enum": list(verdicts)},
                                             "reason": {"type": "string"}},
            "required": ["verdict", "reason"]}


async def verdict_call(url, model, headers, system: str, user: str, *,
                       parse: Callable[..., Optional[dict]], nudge: str, timeout=120,
                       schema: Optional[dict] = None, max_tokens: Optional[int] = None,
                       thinking_mode: Optional[str] = None) -> tuple[Optional[dict], str]:
    """Ask the reviewer model for a verdict; one "stop reasoning" retry when the first reply has none.

    parse(text, allow_bare=bool) -> verdict or None. Returns (verdict, raw reply text).
    ``schema``: the retry (thinking off) is constrained to it where the route takes ``response_format``;
    the first call keeps its reasoning and ``<result>`` block unless ``thinking_mode`` turns it off.
    ``max_tokens``: first call's output budget (default JUDGE_MAX_TOKENS). Model errors propagate.
    """
    from src.constants import JUDGE_MAX_TOKENS, REVIEW_RETRY_MAX_TOKENS
    from src.models.llm_core import llm_call_async, side_call_affinity
    from src.models.sharing import model_consumer
    started = time.monotonic()
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    with side_call_affinity("reviewer"), model_consumer("reviewer"):
        first = {"thinking_mode": thinking_mode} if thinking_mode else {}
        reply = await llm_call_async(url, model, msgs, temperature=0.0, max_tokens=max_tokens or JUDGE_MAX_TOKENS,
                                     headers=headers, timeout=timeout, max_retries=1, workload="foreground",
                                     **first)
        reply = reply[0] if isinstance(reply, tuple) else reply
        verdict = parse(reply)
        if verdict is not None:
            return verdict, str(reply or "")
        remaining = max(5.0, float(timeout or 120) - (time.monotonic() - started))
        extra = {}
        if schema is not None:
            from src.models.llm.request_shape import json_schema_format
            extra["response_format"] = json_schema_format("verdict", schema)
        before = [{"role": "assistant", "content": _tail(str(reply), 6000)}] if str(reply or "").strip() else []
        retry = await llm_call_async(
            url, model, msgs + before + [{"role": "user", "content": nudge}],
            temperature=0.0, max_tokens=REVIEW_RETRY_MAX_TOKENS, headers=headers, timeout=remaining,
            max_retries=1, workload="foreground", thinking_mode="off", **extra)
        retry = retry[0] if isinstance(retry, tuple) else retry
        return parse(retry, allow_bare=True), f"{reply}\n\n[verdict retry]\n{retry}"
