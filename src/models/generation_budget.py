"""Provider-neutral output budget and context-error recovery."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Dict, List, Optional

from src.constants import MULTIMODAL_IMAGE_TOKEN_RESERVE  # noqa: F401
from src.models.context import estimate_tokens


_CONTEXT_ERROR_MARKERS = (
    "context length",
    "context window",
    "context size",
    "context_length_exceeded",
    "maximum context",
    "max model len",
    "max_model_len",
    "too many tokens",
    "max_tokens is too large",
    "maximum number of tokens",
    "max_context",
)

_CONTEXT_LIMIT_PATTERNS = (
    r"maximum context(?: length| window| size)?(?: is(?: only)?| of|:)?\s*([\d,]+)",
    r"maximum context(?: length| window| size)?\s*\(([\d,]+)\)",
    r"context(?: length| window| size)(?: is(?: only)?| of|:|=)\s*([\d,]+)",
    r"max(?:imum)?[_ ]model[_ ]len(?: is| of|:|=)?\s*([\d,]+)",
    r"max_context\s*([\d,]+)",
)

_INPUT_TOKEN_PATTERNS = (
    r"input length\s*\(([\d,]+)\)",
    r"(?:request has|resulted in|contains?)\s*([\d,]+)\s*(?:input|prompt)?\s*tokens",
    r"([\d,]+)\s*(?:input|prompt)\s*tokens",
    r"([\d,]+)\s*in (?:the )?messages",
    r"\bhas\s*([\d,]+)\s*tokens",
)


@dataclass(frozen=True)
class ContextErrorDetails:
    context_limit: Optional[int] = None
    input_tokens: Optional[int] = None
    input_tokens_is_lower_bound: bool = False


@dataclass(frozen=True)
class ContextRecoveryPlan:
    max_tokens: int
    context_limit: Optional[int]
    observed_input_tokens: Optional[int]


def context_safety_margin(context_length: int) -> int:
    """Room for chat templates and estimate error."""

    if context_length <= 0:
        return 256
    return max(256, min(2048, max(1024, int(context_length * 0.02))))


def estimate_tool_schema_tokens(tools: Optional[List[Dict]]) -> int:
    """Request tokens for native tool definitions."""

    if not tools:
        return 0
    try:
        encoded = json.dumps(tools, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        encoded = str(tools)
    from src.constants import TOKEN_ESTIMATE_CHAR_FACTOR, TOOL_SCHEMA_TOKENS_PER_TOOL
    return int(len(encoded) * TOKEN_ESTIMATE_CHAR_FACTOR) + (TOOL_SCHEMA_TOKENS_PER_TOOL * len(tools))


def estimate_multimodal_image_tokens(messages: List[Dict]) -> int:
    """Vision tokens of the image parts (already inside ``estimate_tokens``;  per image size)."""
    from src.models.context import _IMAGE_PART_TYPES, estimate_image_tokens
    return sum(estimate_image_tokens(item)
               for message in messages or [] if isinstance(message, dict)
               and isinstance(message.get("content"), list)
               for item in message["content"]
               if isinstance(item, dict) and str(item.get("type") or "").lower() in _IMAGE_PART_TYPES)


def estimate_request_tokens(messages: List[Dict], tools: Optional[List[Dict]] = None) -> int:
    return estimate_tokens(messages) + estimate_tool_schema_tokens(tools)


def fit_output_token_budget(
    requested_max_tokens: int,
    context_length: int,
    messages: List[Dict],
    tools: Optional[List[Dict]] = None,
    *,
    observed_input_tokens: Optional[int] = None,
) -> int:
    """Clamp positive output allowance to remaining window. Non-positive kept as is."""

    try:
        requested = int(requested_max_tokens or 0)
        context = int(context_length or 0)
    except (TypeError, ValueError):
        return requested_max_tokens
    if requested <= 0 or context <= 0:
        return requested

    if observed_input_tokens is not None and int(observed_input_tokens) >= 0:
        estimated_input = int(observed_input_tokens) + estimate_tool_schema_tokens(tools)
    else:
        estimated_input = estimate_request_tokens(messages, tools)
    available = context - estimated_input - context_safety_margin(context)
    return max(1, min(requested, available))


def fit_local_output_default(
    wanted: int,
    context_length: int,
    messages: List[Dict],
    tools: Optional[List[Dict]] = None,
    *,
    window_reported: bool = False,
    floor: Optional[int] = None,
) -> int:
    """Output budget for local host that got none; 0 = send none."""
    try:
        wanted = int(wanted or 0)
        context = int(context_length or 0)
    except (TypeError, ValueError):
        return 0
    if wanted <= 0:
        return 0
    if context <= 0:
        return wanted if window_reported else 0
    if floor is None:
        from src.constants import LOCAL_MAX_TOKENS_FLOOR as floor
    fitted = fit_output_token_budget(wanted, context, messages, tools)
    if fitted < min(wanted, int(floor)):
        return 0
    return fitted


def parse_context_error(text: str) -> Optional[ContextErrorDetails]:
    """Provider-reported context and input counts from error."""

    value = str(text or "")
    lower = value.lower()
    if not any(marker in lower for marker in _CONTEXT_ERROR_MARKERS):
        return None

    def _first(patterns) -> Optional[int]:
        for pattern in patterns:
            match = re.search(pattern, value, flags=re.IGNORECASE)
            if not match:
                continue
            try:
                parsed = int(match.group(1).replace(",", ""))
            except (TypeError, ValueError):
                continue
            if parsed > 0:
                return parsed
        return None

    lower_bound_input = bool(re.search(
        r"prompt\s+contains?\s+at\s+least\s+[\d,]+\s+(?:input\s+)?tokens",
        value,
        flags=re.IGNORECASE,
    ))
    return ContextErrorDetails(
        context_limit=_first(_CONTEXT_LIMIT_PATTERNS),
        input_tokens=_first(_INPUT_TOKEN_PATTERNS),
        input_tokens_is_lower_bound=lower_bound_input,
    )


def plan_context_recovery(
    error_text: str,
    failed_max_tokens: int,
    messages: List[Dict],
    tools: Optional[List[Dict]] = None,
) -> Optional[ContextRecoveryPlan]:
    """Retry plan: cut output or trim proven input overflow."""

    details = parse_context_error(error_text)
    try:
        failed = int(failed_max_tokens or 0)
    except (TypeError, ValueError):
        return None
    if details is None:
        return None

    if failed <= 0:
        if (
            details.context_limit is None
            or details.input_tokens is None
            or details.input_tokens < details.context_limit
        ):
            return None
        return ContextRecoveryPlan(
            max_tokens=1024,
            context_limit=details.context_limit,
            observed_input_tokens=details.input_tokens,
        )

    if failed == 1:
        if (
            details.context_limit is None
            or details.input_tokens is None
            or details.input_tokens < details.context_limit
        ):
            return None
        return ContextRecoveryPlan(
            max_tokens=1,
            context_limit=details.context_limit,
            observed_input_tokens=details.input_tokens,
        )

    reduced = min(failed - 1, max(1, failed // 2))
    if details.input_tokens_is_lower_bound:
        reduced = min(reduced, 1024)
    if details.context_limit:
        reduced = min(
            reduced,
            fit_output_token_budget(
                failed,
                details.context_limit,
                messages,
                tools,
                observed_input_tokens=(
                    None
                    if details.input_tokens_is_lower_bound
                    else details.input_tokens
                ),
            ),
        )
    if reduced >= failed:
        return None
    return ContextRecoveryPlan(
        max_tokens=max(1, reduced),
        context_limit=details.context_limit,
        observed_input_tokens=details.input_tokens,
    )
