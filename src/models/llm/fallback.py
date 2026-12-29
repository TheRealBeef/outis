import contextlib
import functools
import json
from core.jsonutil import clean_text, loads_or
from src.models.context import get_context_length
from typing import Dict, List, Optional
from src.models.llm.call import (
    _candidate_is_configured, _dedupe_model_candidates_with_descriptors,
    _nonstream_error_status, _retry_sleep,
)
from src.models.llm.hosts import LLMConfig, _retry_delay, logger
from src.models.llm.stream import stream_llm
from src.models.llm.stream_errors import (
    _is_degenerate_stream_error, _native_tool_transport_rejected,
    _request_factory_error_chunk, _server_error_event, _stream_error_fallback_override,
    _stream_error_retry_after, _stream_error_status, _stream_error_text,
    _summarize_stream_error,
)


async def _stream_candidate_with_context_recovery(
    url: str,
    model: str,
    messages: List[Dict],
    headers: Optional[Dict],
    kwargs: Dict,
    capability_recovery_factory=None,
    retry_degenerate_stream_once: bool = False,
    retry_transient_precontent: bool = False,
):
    """Retry pre-content shape rejections once per kind."""

    from src.models.generation_budget import (
        context_safety_margin, estimate_tool_schema_tokens,
        plan_context_recovery,
    )

    candidate_messages = messages
    candidate_kwargs = dict(kwargs)
    context_recovery_attempts = 0
    recovery_context_limit: Optional[int] = None
    capability_recovery_attempted = False
    degenerate_recovery_attempted = False
    availability_recovery_attempts = 0

    while True:
        emitted = False
        pending = []
        retry = False
        hold_attempt = retry_degenerate_stream_once and not degenerate_recovery_attempted
        held_output = []
        candidate_stream = stream_llm(
            url,
            model,
            candidate_messages,
            headers=headers,
            **candidate_kwargs,
        )
        try:
            async for chunk in candidate_stream:
                if (
                    hold_attempt
                    and chunk.startswith("event: error")
                    and _is_degenerate_stream_error(chunk)
                ):
                    degenerate_recovery_attempted = True
                    retry = True
                    held_output.clear()
                    pending.clear()
                    candidate_messages = [
                        *candidate_messages,
                        {
                            "role": "system",
                            "content": (
                                "The previous generation entered a repetition loop. "
                                "Retry the requested action concisely, avoid repeated "
                                "phrases, and emit a tool call as soon as one is needed."
                            ),
                        },
                    ]
                    logger.warning(
                        "[degenerate-recovery] retrying model=%s after repeated output",
                        model,
                    )
                    break
                event_data = {}
                is_done = chunk.startswith("data: [DONE]")
                if chunk.startswith("data: ") and not is_done:
                    try:
                        event_data = json.loads(chunk[6:])
                    except (TypeError, ValueError, json.JSONDecodeError):
                        pass
                substantive = (
                    isinstance(event_data.get("delta"), str)
                    and bool(event_data["delta"].strip())
                ) or (
                    event_data.get("type") == "tool_calls"
                    and bool(event_data.get("calls"))
                )

                if (
                    chunk.startswith("event: error")
                    and not emitted
                    and recovery_context_limit is not None
                    and context_recovery_attempts < 2
                    and _stream_error_status(chunk) in {502, 503, 504}
                ):
                    from src.agent.context.compactor import prune_multimodal_images, trim_for_context

                    context_recovery_attempts += 1
                    candidate_messages = prune_multimodal_images(
                        candidate_messages,
                        max_images=0,
                    )
                    tool_tokens = estimate_tool_schema_tokens(candidate_kwargs.get("tools"))
                    message_context = max(1, recovery_context_limit - tool_tokens)
                    candidate_messages = trim_for_context(
                        candidate_messages,
                        max(1, int(message_context * 0.5)),
                        reserve_tokens=(
                            int(candidate_kwargs.get("max_tokens") or 1)
                            + context_safety_margin(recovery_context_limit)
                        ),
                    )
                    logger.warning(
                        "[context-recovery] retrying model=%s after post-overflow transport "
                        "error with no inline images attempt=%s",
                        model,
                        context_recovery_attempts,
                    )
                    retry = True
                    break

                if (
                    chunk.startswith("event: error")
                    and not emitted
                    and retry_transient_precontent
                    and availability_recovery_attempts < LLMConfig.MAX_RETRIES - 1
                    and _stream_error_status(chunk) in {429, 502, 503, 504, 529}
                    and _stream_error_fallback_override(chunk) is not False
                    and _retry_delay(1, _stream_error_retry_after(chunk)) is not None
                ):
                    availability_recovery_attempts += 1
                    logger.warning(
                        "[availability-recovery] retrying model=%s after pre-content HTTP %s (retry %s)",
                        model,
                        _stream_error_status(chunk),
                        availability_recovery_attempts,
                    )
                    await _retry_sleep(_retry_delay(availability_recovery_attempts,
                                                    _stream_error_retry_after(chunk)))
                    retry = True
                    break

                if (
                    chunk.startswith("event: error")
                    and not emitted
                    and context_recovery_attempts < 2
                ):
                    failed_max = candidate_kwargs.get("max_tokens", LLMConfig.DEFAULT_MAX_TOKENS)
                    plan = plan_context_recovery(
                        _stream_error_text(chunk),
                        failed_max,
                        candidate_messages,
                        candidate_kwargs.get("tools"),
                    )
                    if plan is not None:
                        context_recovery_attempts += 1
                        recovery_context_limit = plan.context_limit
                        candidate_kwargs["max_tokens"] = plan.max_tokens
                        if plan.context_limit:
                            from src.agent.context.compactor import prune_multimodal_images, trim_for_context

                            tool_tokens = estimate_tool_schema_tokens(candidate_kwargs.get("tools"))
                            if context_recovery_attempts > 1:
                                candidate_messages = prune_multimodal_images(
                                    candidate_messages,
                                    max_images=4,
                                )
                            message_context = max(1, plan.context_limit - tool_tokens)
                            if context_recovery_attempts > 1:
                                message_context = max(1, int(message_context * 0.7))
                            candidate_messages = trim_for_context(
                                candidate_messages,
                                message_context,
                                reserve_tokens=(
                                    plan.max_tokens
                                    + context_safety_margin(plan.context_limit)
                                ),
                            )
                        logger.warning(
                            "[context-recovery] retrying model=%s max_tokens=%s -> %s "
                            "context=%s observed_input=%s attempt=%s",
                            model,
                            failed_max,
                            plan.max_tokens,
                            plan.context_limit,
                            plan.observed_input_tokens,
                            context_recovery_attempts,
                        )
                        retry = True
                        break

                if (
                    chunk.startswith("event: error")
                    and not emitted
                    and not capability_recovery_attempted
                    and candidate_kwargs.get("tools")
                    and capability_recovery_factory is not None
                    and _native_tool_transport_rejected(chunk)
                ):
                    capability_recovery_attempted = True
                    recovered = capability_recovery_factory(chunk)
                    if hasattr(recovered, "__await__"):
                        recovered = await recovered
                    if recovered:
                        candidate_messages = recovered.get("messages", candidate_messages)
                        candidate_kwargs = {
                            **candidate_kwargs,
                            **(recovered.get("kwargs") or {}),
                        }
                        logger.warning(
                            "[tool-capability] provider rejected native tools for model=%s; "
                            "retrying with textual tool transport",
                            model,
                        )
                        retry = True
                        break

                if substantive and not emitted:
                    if hold_attempt:
                        held_output.extend(pending)
                    else:
                        for buffered in pending:
                            yield buffered
                    pending.clear()
                    emitted = True

                if substantive or emitted or chunk.startswith("event: error"):
                    if hold_attempt:
                        held_output.append(chunk)
                    else:
                        yield chunk
                else:
                    pending.append(chunk)
        finally:
            close_candidate = getattr(candidate_stream, "aclose", None)
            if callable(close_candidate):
                try:
                    await close_candidate()
                except Exception as close_error:
                    logger.warning(
                        "[context-recovery] failed to close model=%s stream: %s",
                        model,
                        type(close_error).__name__,
                    )

        if retry:
            continue
        if hold_attempt:
            held_output.extend(pending)
            for buffered in held_output:
                yield buffered
        else:
            for buffered in pending:
                yield buffered
        return


def _cleaned_chunk(chunk: str, half: Dict[bool, str]) -> str:
    """``chunk`` without half surrogate pairs; the first half of one split over two chunks waits in ``half``."""
    try:
        data = json.loads(chunk[6:])
    except ValueError:
        return chunk
    if not isinstance(data, dict):
        return chunk
    if isinstance(data.get("delta"), str):
        kind = bool(data.get("thinking"))
        text = half.pop(kind, "") + data["delta"]
        if text and "\ud800" <= text[-1] <= "\udbff":
            half[kind], text = text[-1], text[:-1]
        data["delta"] = text
    for call in data.get("calls") or [] if data.get("type") == "tool_calls" else []:
        if isinstance(call, dict) and isinstance(call.get("arguments"), str):
            args = loads_or(call["arguments"], None)
            if args is not None and clean_text(args) is not args:
                call["arguments"] = json.dumps(clean_text(args))
    return f"data: {json.dumps(clean_text(data))}\n\n"


def _whole_text(stream):
    """Model text enters here."""
    @functools.wraps(stream)
    async def cleaned(*args, **kwargs):
        half: Dict[bool, str] = {}
        async with contextlib.aclosing(stream(*args, **kwargs)) as chunks:
            async for chunk in chunks:
                if (half or "\\ud" in chunk) and chunk.startswith("data: {"):
                    chunk = _cleaned_chunk(chunk, half)
                yield chunk
    return cleaned


@_whole_text
async def stream_llm_with_fallback(candidates, messages, **kwargs):
    """stream_llm over ordered route chain; same SSE protocol.

    Fallback only before output; no switch after.
    """
    fallback_statuses = kwargs.pop("fallback_statuses", None)
    fallback_on_empty = bool(kwargs.pop("fallback_on_empty", True))
    candidate_request_factory = kwargs.pop("candidate_request_factory", None)
    candidate_capability_recovery_factory = kwargs.pop(
        "candidate_capability_recovery_factory",
        None,
    )
    candidate_route_descriptors = kwargs.pop("candidate_route_descriptors", None)
    retry_degenerate_stream_once = bool(
        kwargs.pop("retry_degenerate_stream_once", False)
    )
    eligible_statuses = None if fallback_statuses is None else frozenset(fallback_statuses)

    raw_candidates = list(candidates or [])
    if not raw_candidates or not _candidate_is_configured(raw_candidates[0]):
        yield _server_error_event({"error": "Selected model endpoint is not configured", "status": 400, "fallback_eligible": False}, "the selected model endpoint is not configured")
        return
    cands, route_descriptors = _dedupe_model_candidates_with_descriptors(
        raw_candidates,
        candidate_route_descriptors,
    )

    primary_model = cands[0][1]
    primary_route = route_descriptors[0]
    last_error = None
    failures = []
    for i, (url, model, headers) in enumerate(cands):
        is_last = (i == len(cands) - 1)
        emitted = False
        retried = False
        pending_metadata = []
        candidate_messages = messages
        candidate_kwargs = kwargs
        if candidate_request_factory is not None:
            try:
                request = candidate_request_factory(i, url, model, headers) or {}
                if hasattr(request, "__await__"):
                    request = await request
                candidate_messages = request.get("messages", messages)
                candidate_kwargs = {**kwargs, **(request.get("kwargs") or {})}
            except Exception as error:
                status = _nonstream_error_status(error)
                eligibility_override = getattr(error, "fallback_eligible", None)
                eligible = (
                    True
                    if eligible_statuses is None
                    else (
                        eligibility_override
                        if isinstance(eligibility_override, bool)
                        else status in eligible_statuses
                    )
                )
                error_chunk = _request_factory_error_chunk(error, status)
                if not is_last and eligible:
                    last_error = error_chunk
                    failures.append({
                        "candidate_index": i,
                        "model": model,
                        "status": status,
                        "reason": _summarize_stream_error(error_chunk),
                    })
                    tag = "primary" if i == 0 else "candidate"
                    logger.warning(
                        "[fallback] %s %s request preparation failed with "
                        "eligible status %s; trying next",
                        tag,
                        model,
                        status,
                    )
                    continue
                yield error_chunk
                return
        try:
            requested_max_tokens = int(
                candidate_kwargs.get("max_tokens", LLMConfig.DEFAULT_MAX_TOKENS) or 0
            )
        except (TypeError, ValueError):
            requested_max_tokens = 0
        if requested_max_tokens > 0:
            try:
                from src.models.generation_budget import fit_output_token_budget

                bounded_max_tokens = fit_output_token_budget(
                    requested_max_tokens,
                    get_context_length(url, model),
                    candidate_messages,
                    candidate_kwargs.get("tools"),
                )
            except Exception:
                bounded_max_tokens = requested_max_tokens
            if 0 < bounded_max_tokens < requested_max_tokens:
                candidate_kwargs = {
                    **candidate_kwargs,
                    "max_tokens": bounded_max_tokens,
                }

        candidate_stream = _stream_candidate_with_context_recovery(
            url,
            model,
            candidate_messages,
            headers=headers,
            kwargs=candidate_kwargs,
            capability_recovery_factory=(
                (
                    lambda error_chunk, _i=i, _url=url, _model=model, _headers=headers:
                    candidate_capability_recovery_factory(
                        _i,
                        _url,
                        _model,
                        _headers,
                        error_chunk,
                    )
                )
                if candidate_capability_recovery_factory is not None
                else None
            ),
            retry_degenerate_stream_once=retry_degenerate_stream_once,
            retry_transient_precontent=len(cands) == 1,
        )
        try:
            async for chunk in candidate_stream:
                if chunk.startswith("event: error"):
                    status = _stream_error_status(chunk)
                    eligibility_override = _stream_error_fallback_override(chunk)
                    eligible = (
                        True
                        if eligible_statuses is None
                        else (
                            eligibility_override
                            if eligibility_override is not None
                            else status in eligible_statuses
                        )
                    )
                    if not emitted and not is_last and eligible:
                        last_error = chunk
                        failures.append({
                            "candidate_index": i,
                            "model": model,
                            "status": status,
                            "reason": _summarize_stream_error(chunk),
                        })
                        retried = True
                        if i == 0:
                            logger.warning(f"[fallback] primary {model} failed before output; trying fallback")
                        else:
                            logger.warning(f"[fallback] candidate {model} failed; trying next")
                        break
                    if not emitted:
                        yield chunk
                        return
                    yield chunk
                    continue

                event_data = {}
                is_done = chunk.startswith("data: [DONE]")
                if chunk.startswith("data: ") and not is_done:
                    try:
                        event_data = json.loads(chunk[6:])
                    except Exception:
                        pass

                delta = event_data.get("delta")
                event_type = event_data.get("type")
                substantive = (
                    isinstance(delta, str) and bool(delta.strip())
                ) or (
                    event_type == "tool_calls"
                    and bool(event_data.get("calls"))
                )

                if substantive and not emitted:
                    if i > 0:
                        primary_reason = (
                            failures[0]["reason"]
                            if failures
                            else _summarize_stream_error(last_error)
                        )
                        yield ('data: ' + json.dumps({
                            "type": "fallback",
                            "selected_model": primary_model,
                            "answered_by": model,
                            "selected_endpoint_id": primary_route.get("endpoint_id"),
                            "selected_endpoint_label": primary_route.get("endpoint_label"),
                            "selected_endpoint_cost_tracked": primary_route.get("endpoint_cost_tracked"),
                            "answered_by_endpoint_id": route_descriptors[i].get("endpoint_id"),
                            "answered_by_endpoint_label": route_descriptors[i].get("endpoint_label"),
                            "answered_by_endpoint_cost_tracked": route_descriptors[i].get("endpoint_cost_tracked"),
                            "candidate_index": i,
                            "reason": primary_reason,
                            "failures": [
                                {
                                    "candidate_index": failure["candidate_index"],
                                    "model": failure["model"],
                                    "status": failure["status"],
                                }
                                for failure in failures
                            ],
                        }) + '\n\n')
                    # metadata never commits; flush after notice, before output
                    for metadata_chunk in pending_metadata:
                        yield metadata_chunk
                    pending_metadata.clear()
                    emitted = True

                if substantive or emitted:
                    yield chunk
                elif not is_done:
                    pending_metadata.append(chunk)
        finally:
            close_candidate = getattr(candidate_stream, "aclose", None)
            if callable(close_candidate):
                try:
                    await close_candidate()
                except Exception as close_error:
                    logger.warning(
                        "[fallback] failed to close candidate %s stream: %s",
                        model,
                        type(close_error).__name__,
                    )

        if emitted:
            return
        if retried:
            continue
        if not is_last and fallback_on_empty:
            last_error = _server_error_event({"error": f"Model {model} returned no substantive output", "status": 502, "empty_answer": True}, f"Model {model} returned no substantive output")
            failures.append({
                "candidate_index": i,
                "model": model,
                "status": 502,
                "reason": _summarize_stream_error(last_error),
            })
            tag = "primary" if i == 0 else "candidate"
            logger.warning(f"[fallback] {tag} {model} returned no substantive output; trying next")
            continue
        if not is_last:
            yield _server_error_event({"error": f"Model {model} returned no substantive output", "status": 502, "empty_answer": True}, f"Model {model} returned no substantive output")
            return
        yield _server_error_event({"error": "All model candidates returned no substantive output", "status": 502, "empty_answer": True}, "All model candidates returned no substantive output")
        return
