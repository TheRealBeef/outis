import asyncio
import functools
import hashlib
import httpx
import inspect
import json
import time
from fastapi import HTTPException
from core.jsonutil import clean_text
from src.models import time_ledger as _time_ledger
from src.models.context import get_context_length
from src.models.vision_images import (
    fit_for_host as _fit_for_host, has_inline_images as _has_inline_images,
    is_image_size_error as _is_image_size_error, shrink_inline_images as _shrink_inline_images,
    resize_steps_for as _vision_resize_steps,
)
from typing import Any, Dict, List, Optional
from src.models import kv_admission as _kv_admission
from src.models.llm import sampling as _sampling
from src.models.llm.gate import _local_model_slot, _normalize_http_status, model_request_in_flight
from src.models.llm.hosts import (
    DEAD_HOST_COOLDOWN, LLMConfig, _FallbackIneligibleHTTPException, _call_timeout,
    _clear_host_dead, _get_http_client, _host_key, _is_host_dead, _mark_host_dead,
    _model_load_budget_seconds, _model_loading_retry_wait, _ninfer_error_code, _retry_after_seconds, _retry_delay, logger,
    note_model_activity,
)
from src.models.llm.messages import (
    _build_anthropic_headers, _build_anthropic_payload, _consolidate_system_messages,
    _parse_anthropic_response, _provider_role_order, _role_order_provider,
    _sanitize_llm_messages,
)
from src.models.llm.model_list import _normalize_anthropic_url
from src.models.llm.model_rules import (
    _apply_mistral_reasoning_default, _default_reasoning_effort, _omit_temperature,
    _supports_thinking, _uses_max_completion_tokens,
)
from src.models.llm.providers import (
    _build_ollama_payload, _detect_provider, _is_ollama_openai_compat_url,
    _normalize_ollama_url, _normalize_openai_chat_url, _parse_ollama_response,
    httpx_post_kimi_aware, httpx_post_kimi_aware_async,
)
from src.models.llm.request_shape import (
    _apply_deepseek_v4_reasoning_defaults, _apply_hosted_thinking_mode,
    _apply_local_cache_affinity, _apply_local_generation_stability,
    _apply_local_output_default, _apply_local_qwen_thinking_mode, _apply_ninfer_contract,
    _apply_reasoning_effort, _format_upstream_error, _is_odysseus_qwen_tool_router_model,
    _ninfer_fold_notes, _normalize_thinking_mode, _openai_message_text,
    _prime_lm_studio_probe, _prime_reasoning_probe, _provider_headers,
)
from src.models.llm.stream_errors import _cache_session_key, _note_prompt_cache, _provider_stream_error_status


def _cache_header_identity(headers) -> str:
    """Non-secret identity for credential-distinct routes."""

    if isinstance(headers, str):
        try:
            headers = json.loads(headers)
        except (TypeError, ValueError, json.JSONDecodeError):
            headers = {"_raw": headers}
    if not isinstance(headers, dict):
        headers = {}
    canonical = [
        (str(key).strip().lower(), str(value))
        for key, value in headers.items()
    ]
    canonical.sort()
    encoded = json.dumps(canonical, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _get_cache_key(url: str, model: str, messages: List[Dict],
                   temperature: Optional[float], max_tokens: int, headers=None,
                   thinking_mode: Optional[str] = None,
                   reasoning_effort: Optional[str] = None,
                   reasoning_fallback: bool = True,
                   sampling: Optional[Dict[str, Any]] = None) -> str:
    """Cache key partitioned by endpoint + credential identity."""
    hashable_messages = []
    for msg in messages:
        sorted_items = tuple(sorted(msg.items()))
        hashable_messages.append(sorted_items)
    
    key_fields = {
        'url': url,
        'model': model, 
        'messages': hashable_messages,
        'temp': temperature,
        'max_tokens': max_tokens,
        'thinking_mode': _normalize_thinking_mode(thinking_mode),
        'reasoning_effort': str(reasoning_effort or "").strip().lower(),
        # never credentials in key; digest splits routes sharing URL+model
        'header_identity': _cache_header_identity(headers),
    }
    if not reasoning_fallback:
        key_fields['content_only'] = True
    if sampling:
        key_fields['sampling'] = sampling
    content = json.dumps(key_fields, sort_keys=True)
    return hashlib.sha256(content.encode()).hexdigest()


_response_cache = {}


_response_model_cache = {}


def _get_cached_response(cache_key: str) -> Optional[str]:
    return _response_cache.get(cache_key)


def _get_cached_response_model(cache_key: str) -> Optional[str]:
    """Provider model metadata for cached reply."""
    model = _response_model_cache.get(cache_key)
    return model if isinstance(model, str) and model.strip() else None


def _set_cached_response(
    cache_key: str,
    response: str,
    *,
    actual_model: Optional[str] = None,
) -> None:
    if len(_response_cache) > 128:
        keys_to_remove = list(_response_cache.keys())[:64]
        for key in keys_to_remove:
            _response_cache.pop(key, None)
            _response_model_cache.pop(key, None)
    _response_cache[cache_key] = response
    if isinstance(actual_model, str) and actual_model.strip():
        _response_model_cache[cache_key] = actual_model.strip()
    else:
        _response_model_cache.pop(cache_key, None)


def _note_call_usage(data: Any) -> None:
    """Response usage / llama.cpp timings onto the time-ledger span."""
    span = _time_ledger.current_call()
    if span is None or not isinstance(data, dict):
        return
    try:
        span.usage(data.get("usage"))
        span.timings(data.get("timings"))
    except Exception:
        logger.debug("time ledger usage skipped", exc_info=True)


def _note_call_cached() -> None:
    span = _time_ledger.current_call()
    if span is not None:
        span.outcome = "cached"


def _ninfer_loading_wait(r, loading_since: Optional[float], target_url: str) -> tuple:
    """NInfer 503 ``model_loading`` -> (loading_since, wait); wait None = not loading or model-load budget spent.
    Warm-up polls do not use up the retry tries."""
    if r.status_code != 503 or _ninfer_error_code(r.text) != "model_loading":
        return loading_since, None
    now = time.monotonic()
    if loading_since is None:
        loading_since = now
        logger.warning("NInfer %s is loading its model; polling up to %.0fs",
                       _host_key(target_url), _model_load_budget_seconds())
    return loading_since, _model_loading_retry_wait(_retry_after_seconds(r), now - loading_since)


async def _retry_sleep(seconds: float) -> None:
    """Retry backoff, counted on the time ledger."""
    seconds = max(0.0, float(seconds or 0))
    span = _time_ledger.current_call()
    if span is not None:
        span.retried(seconds)
    else:
        _time_ledger.record_wait("retry_backoff", time.time(), seconds)
    await asyncio.sleep(seconds)


def _retry_sleep_sync(seconds: float) -> None:
    seconds = max(0.0, float(seconds or 0))
    span = _time_ledger.current_call()
    if span is not None:
        span.retried(seconds)
    time.sleep(seconds)


def _llm_call_once(url: str, model: str, messages: List[Dict], temperature: Optional[float] = LLMConfig.DEFAULT_TEMPERATURE,
             max_tokens: int = LLMConfig.DEFAULT_MAX_TOKENS, headers: Optional[Dict] = None,
             timeout: int = LLMConfig.DEFAULT_TIMEOUT, prompt_type: Optional[str] = None,
             thinking_mode: Optional[str] = None,
             reasoning_fallback: bool = True,
             reasoning_effort: Optional[str] = None) -> str:
    """Sync LLM call; ``reasoning_fallback=False`` returns ``""`` over reasoning."""
    h = _provider_headers(_detect_provider(url))
    if isinstance(headers, str):
        try:
            headers = json.loads(headers)
        except Exception:
            headers = None
    if isinstance(headers, dict):
        h.update(headers)

    messages_copy = _sanitize_llm_messages(messages)

    messages_copy = _consolidate_system_messages(messages_copy)

    provider = _detect_provider(url)
    messages_copy = _ninfer_fold_notes(messages_copy, url, model)
    messages_copy = _provider_role_order(messages_copy, _role_order_provider(url, provider))
    reasoning_effort = _default_reasoning_effort(url, model, reasoning_effort, thinking_mode)
    temperature, sampling = _sampling.choose(url, model, temperature)
    cache_key = _get_cache_key(
        url, model, messages_copy, temperature, max_tokens, headers=headers,
        thinking_mode=thinking_mode, reasoning_effort=reasoning_effort,
        reasoning_fallback=reasoning_fallback, sampling=sampling,
    )
    cached_response = _get_cached_response(cache_key)
    if cached_response:
        logger.debug(f"Returning cached response for key: {cache_key}")
        _note_call_cached()
        return cached_response

    ninfer = False
    if provider == "anthropic":
        target_url = _normalize_anthropic_url(url)
        h = _build_anthropic_headers(headers)
        payload = _build_anthropic_payload(model, messages_copy, temperature, max_tokens)
        _apply_reasoning_effort(payload, url, model, reasoning_effort, thinking_mode)
        _sampling.apply(payload, url, sampling)
    elif provider == "ollama":
        target_url = _normalize_ollama_url(url)
        payload = _build_ollama_payload(
            model, messages_copy, temperature, max_tokens,
            stream=False, num_ctx=get_context_length(url, model),
        )
        _sampling.apply(payload, url, sampling)
        _apply_reasoning_effort(payload, url, model, reasoning_effort, thinking_mode)
    else:
        target_url = _normalize_openai_chat_url(url)
        payload = {
            "model": model,
            "messages": messages_copy,
            "temperature": temperature,
        }
        if temperature is None or _omit_temperature(provider, model):
            payload.pop("temperature", None)
        _sampling.apply(payload, url, sampling)
        _apply_local_output_default(payload, url, model, messages_copy, None, max_tokens, stream=False)
        _apply_local_generation_stability(payload, target_url, model)
        _apply_local_qwen_thinking_mode(payload, target_url, model, thinking_mode, headers)
        _apply_hosted_thinking_mode(payload, provider, model, thinking_mode, url)
        _apply_deepseek_v4_reasoning_defaults(
            payload, target_url, model, thinking_mode, reasoning_effort
        )
        _apply_mistral_reasoning_default(payload, provider, model, reasoning_effort)
        _apply_reasoning_effort(payload, url, model, reasoning_effort, thinking_mode)
        ninfer = _apply_ninfer_contract(payload, url, model, stream=False, chosen=sampling)
    attempt = 0
    _effort_retried = False
    loading_since = None
    while True:
        attempt += 1
        try:
            with model_request_in_flight(target_url, model):
                _span = _time_ledger.current_call()
                if _span is not None:
                    _span.gate_done(0.0)
                r = httpx_post_kimi_aware(target_url, h, json=payload, timeout=timeout)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.RemoteProtocolError) as e:
            if attempt < LLMConfig.MAX_RETRIES:
                _retry_sleep_sync(_retry_delay(attempt))
                continue
            raise HTTPException(503, f"Cannot reach {_host_key(target_url)}: {e}")
        except httpx.TimeoutException:
            raise HTTPException(504, f"POST {target_url} timed out after {timeout}s")
        except Exception as e:
            raise HTTPException(502, f"POST {target_url} failed: {e}")
        if ninfer:
            loading_since, wait = _ninfer_loading_wait(r, loading_since, target_url)
            if wait is not None:
                attempt -= 1
                _retry_sleep_sync(wait)
                continue
        if r.status_code in (429, 502, 503, 504) and attempt < LLMConfig.MAX_RETRIES:
            wait = _retry_delay(attempt, _retry_after_seconds(r), clamp=ninfer)
            if wait is not None:
                logger.warning("LLM call to %s got HTTP %s (attempt %s); retrying in %.1fs",
                               target_url, r.status_code, attempt, wait)
                _retry_sleep_sync(wait)
                continue
        if r.status_code == 400 and not _effort_retried:
            from src.models.reasoning_effort import retry_payload_for_rejected_effort
            retry_payload = retry_payload_for_rejected_effort(payload, url, r.status_code, r.text)
            if retry_payload is not None:
                payload, _effort_retried = retry_payload, True
                attempt -= 1
                continue
        break
    if not r.is_success:
        raise HTTPException(502, _format_upstream_error(r.status_code, r.text, target_url,
                                                        _retry_after_seconds(r)))
    data = r.json()
    _note_call_usage(data)
    try:
        if provider == "anthropic":
            response = _parse_anthropic_response(data)
        elif provider == "ollama":
            response = _parse_ollama_response(data)
        else:
            choice = data["choices"][0]
            response = _openai_message_text(choice["message"], reasoning_fallback,
                                            choice.get("finish_reason"))
        _set_cached_response(cache_key, response)
        return response
    except Exception:
        raise HTTPException(502, f"Unexpected schema from {target_url}: {str(data)[:400]}")


_LLM_CALL_SIGNATURE = inspect.signature(_llm_call_once)


@functools.wraps(_llm_call_once)
def llm_call(*args, **kwargs):
    from src.models.vision_images import (
        fit_for_host, is_image_size_error, resize_steps_for, shrink_inline_images,
    )
    try:
        asyncio.get_running_loop()
        logger.warning("sync llm_call on the event-loop thread; use asyncio.to_thread or llm_call_async")
    except RuntimeError:
        pass
    bound = _LLM_CALL_SIGNATURE.bind(*args, **kwargs)
    request = bound.arguments.get("messages")
    fitted = fit_for_host(bound.arguments.get("url"), request)
    if fitted is not request:
        request = bound.arguments["messages"] = fitted
    steps = resize_steps_for(request)
    from src.automations import run_gate
    run_gate.note_model_call(True)
    span_handle = _time_ledger.start_model_call(bound.arguments.get("url"), bound.arguments.get("model"),
                                                stream=False)
    outcome = "error"
    try:
        while True:
            try:
                out = clean_text(_llm_call_once(*bound.args, **bound.kwargs))
                outcome = None
                return out
            except HTTPException as exc:
                if not steps or not is_image_size_error(getattr(exc, "detail", "")):
                    raise
                retry = None
                while steps and retry is None:
                    step = steps.pop(0)
                    smaller, changed, sizes = shrink_inline_images(request, step)
                    if changed:
                        logger.info("Vision request rejected for image size; retrying with images "
                                    "shrunk to %spx: %s", step, sizes)
                        retry = smaller
                if retry is None:
                    raise
                request = bound.arguments["messages"] = retry
    except BaseException as exc:
        outcome = _time_ledger.outcome_of(exc)
        raise
    finally:
        _time_ledger.end_model_call(span_handle, outcome)
        run_gate.note_model_call(False)


def _candidate_is_configured(candidate) -> bool:
    return bool(
        isinstance(candidate, (tuple, list))
        and len(candidate) == 3
        and isinstance(candidate[0], str)
        and candidate[0].strip()
        and isinstance(candidate[1], str)
        and candidate[1].strip()
    )


def _safe_route_descriptor(value) -> dict:
    value = value if isinstance(value, dict) else {}
    endpoint_id = value.get("endpoint_id")
    endpoint_label = value.get("endpoint_label")
    endpoint_cost_tracked = value.get("endpoint_cost_tracked")
    return {
        "endpoint_id": endpoint_id if isinstance(endpoint_id, str) and endpoint_id else None,
        "endpoint_label": (
            endpoint_label
            if isinstance(endpoint_label, str) and endpoint_label.strip()
            else "Selected route"
        ),
        "endpoint_cost_tracked": (
            endpoint_cost_tracked
            if isinstance(endpoint_cost_tracked, bool)
            else None
        ),
    }


def _dedupe_model_candidates_with_descriptors(candidates, descriptors=None):
    """Dedupe routes with parallel descriptors."""

    seen = []
    out = []
    out_descriptors = []
    descriptors = list(descriptors or [])
    for index, candidate in enumerate(candidates or []):
        if not _candidate_is_configured(candidate):
            continue
        route = (candidate[0], candidate[1], candidate[2] or {})
        if any(route == prior for prior in seen):
            continue
        seen.append(route)
        out.append(candidate)
        raw_descriptor = descriptors[index] if index < len(descriptors) else {}
        out_descriptors.append(_safe_route_descriptor(raw_descriptor))
    return out, out_descriptors


def dedupe_model_candidates(candidates):
    """Drop malformed and repeated ``(url, model, headers)`` routes; first wins."""
    out, _descriptors = _dedupe_model_candidates_with_descriptors(candidates)
    return out


def llm_call_with_fallback(candidates, messages, **kwargs) -> str:
    """Sync ``llm_call`` over ordered route chain; connect / 5xx falls through."""
    cands = dedupe_model_candidates(candidates)
    if not cands:
        raise HTTPException(503, "No model endpoint configured")
    last_err = None
    for i, (url, model, headers) in enumerate(cands):
        try:
            return llm_call(url, model, messages, headers=headers, **kwargs)
        except Exception as e:
            last_err = e
            tag = "primary" if i == 0 else "candidate"
            logger.warning(f"[fallback] {tag} {model} failed ({type(e).__name__}); trying next")
            continue
    raise last_err if last_err else HTTPException(503, "All fallback candidates failed")


async def llm_call_async_with_fallback(candidates, messages, **kwargs) -> str:
    """Async ``llm_call_with_fallback``."""
    cands = dedupe_model_candidates(candidates)
    if not cands:
        raise HTTPException(503, "No model endpoint configured")
    last_err = None
    for i, (url, model, headers) in enumerate(cands):
        try:
            return await llm_call_async(url, model, messages, headers=headers, **kwargs)
        except Exception as e:
            last_err = e
            tag = "primary" if i == 0 else "candidate"
            logger.warning(f"[fallback] {tag} {model} failed ({type(e).__name__}); trying next")
            continue
    raise last_err if last_err else HTTPException(503, "All fallback candidates failed")


def helper_max_tokens(answer_tokens: int) -> int:
    """Helper budget = answer + ``UI_HELPER_THINKING_TOKENS``."""
    from src.constants import UI_HELPER_THINKING_TOKENS
    return max(1, int(answer_tokens or 0)) + UI_HELPER_THINKING_TOKENS


def helper_call_kwargs(answer_tokens: int) -> Dict[str, Any]:
    """Call options for one-shot UI helper; strip reply via ``text_helpers.strip_helper_reply``."""
    return {"max_tokens": helper_max_tokens(answer_tokens), "reasoning_fallback": False}


async def helper_llm_call_async(url: str, model: str, messages: List[Dict], *,
                                answer_tokens: int, **kwargs) -> str:
    """one-shot UI helper call; answer only."""
    from src.models.text_helpers import strip_helper_reply
    kwargs.update(helper_call_kwargs(answer_tokens))
    raw = await llm_call_async(url, model, messages, **kwargs)
    return strip_helper_reply(raw)


def _nonstream_error_status(error: Exception) -> Optional[int]:
    """Normalize non-stream failure for fallback policy."""

    status = getattr(error, "status_code", None)
    if not isinstance(status, bool) and status is not None:
        return _normalize_http_status(status)
    if isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout)):
        return 503
    if isinstance(error, httpx.ReadTimeout):
        return 504
    return None


async def llm_call_async_with_route_fallback(
    candidates,
    messages,
    *,
    fallback_statuses,
    **kwargs,
):
    """Ordered non-stream route chain; advances only on eligible status.

    Third value: provider-reported model, else candidate model.
    """

    raw_candidates = list(candidates or [])
    if not raw_candidates or not _candidate_is_configured(raw_candidates[0]):
        raise _FallbackIneligibleHTTPException(400, "Selected model endpoint is not configured")
    candidate_request_factory = kwargs.pop("candidate_request_factory", None)
    cands = dedupe_model_candidates(raw_candidates)
    if not cands:
        raise HTTPException(503, "No model endpoint configured")
    eligible_statuses = frozenset(fallback_statuses or ())
    for index, candidate in enumerate(cands):
        url, model, headers = candidate
        try:
            candidate_messages = messages
            candidate_kwargs = kwargs
            if candidate_request_factory is not None:
                request = candidate_request_factory(index, url, model, headers) or {}
                if hasattr(request, "__await__"):
                    request = await request
                candidate_messages = request.get("messages", messages)
                candidate_kwargs = {**kwargs, **(request.get("kwargs") or {})}
            candidate_kwargs = {
                **candidate_kwargs,
                "availability_only_transport": True,
            }
            response = await llm_call_async(
                url,
                model,
                candidate_messages,
                headers=headers,
                return_model_metadata=True,
                **candidate_kwargs,
            )
            actual_model = model
            if (
                isinstance(response, tuple)
                and len(response) == 2
                and isinstance(response[0], str)
            ):
                response, reported_model = response
                if isinstance(reported_model, str) and reported_model.strip():
                    actual_model = reported_model.strip()
            return response, candidate, actual_model
        except Exception as error:
            if getattr(error, "fallback_eligible", None) is False:
                raise
            status = _nonstream_error_status(error)
            if index >= len(cands) - 1 or status not in eligible_statuses:
                raise
            tag = "primary" if index == 0 else "candidate"
            logger.warning(
                "[fallback] %s %s failed with eligible status %s; trying next",
                tag,
                model,
                status,
            )

    raise HTTPException(503, "All fallback candidates failed")


async def _llm_call_async_once(
    url: str,
    model: str,
    messages: List[Dict],
    temperature: Optional[float] = LLMConfig.DEFAULT_TEMPERATURE,
    max_tokens: int = LLMConfig.DEFAULT_MAX_TOKENS,
    headers: Optional[Dict] = None,
    timeout: int = LLMConfig.STREAM_TIMEOUT,
    max_retries: int = LLMConfig.MAX_RETRIES,
    prompt_type: Optional[str] = None,
    session_id: Optional[str] = None,
    workload: str = "foreground",
    availability_only_transport: bool = False,
    return_model_metadata: bool = False,
    thinking_mode: Optional[str] = None,
    reasoning_effort: Optional[str] = None,
    reasoning_fallback: bool = True,
    retry_read_timeout: bool = False,
    response_format: Optional[Dict[str, Any]] = None,
) -> str | tuple[str, str]:
    """Async LLM call: pooled httpx, timeout, retry.

    opt-in ``retry_read_timeout``; ``reasoning_fallback`` as ``llm_call``; ``response_format`` (e.g.
    ``json_schema_format``) sent only where the route takes it (``structured_output_supported``), else
    dropped: callers keep their free-text parse.
    """
    provider = _detect_provider(url)
    messages_copy = _sanitize_llm_messages(messages)

    messages_copy = _consolidate_system_messages(messages_copy)
    messages_copy = _ninfer_fold_notes(messages_copy, url, model)
    messages_copy = _provider_role_order(messages_copy, _role_order_provider(url, provider))

    if max_tokens and max_tokens > 0:
        try:
            from src.models.generation_budget import fit_output_token_budget

            max_tokens = fit_output_token_budget(
                max_tokens,
                get_context_length(url, model),
                messages_copy,
            )
        except Exception:
            pass

    reasoning_effort = _default_reasoning_effort(url, model, reasoning_effort, thinking_mode)
    temperature, sampling = _sampling.choose(url, model, temperature)
    cache_key = _get_cache_key(
        url, model, messages_copy, temperature, max_tokens, headers=headers,
        thinking_mode=thinking_mode, reasoning_effort=reasoning_effort,
        reasoning_fallback=reasoning_fallback, sampling=sampling,
    )
    if response_format:
        cache_key += "#" + hashlib.sha256(json.dumps(response_format, sort_keys=True).encode()).hexdigest()[:16]
    cached_response = _get_cached_response(cache_key)
    if cached_response:
        logger.debug(f"Returning cached response for key: {cache_key}")
        _note_call_cached()
        if return_model_metadata:
            return cached_response, (_get_cached_response_model(cache_key) or model)
        return cached_response

    await _prime_reasoning_probe(url, model, reasoning_effort, headers, thinking_mode=thinking_mode)
    ninfer = False
    if provider == "anthropic":
        target_url = _normalize_anthropic_url(url)
        h = _build_anthropic_headers(headers)
        payload = _build_anthropic_payload(model, messages_copy, temperature, max_tokens)
        _apply_reasoning_effort(payload, url, model, reasoning_effort, thinking_mode)
        _sampling.apply(payload, url, sampling)
    elif provider == "ollama":
        target_url = _normalize_ollama_url(url)
        h = {"Content-Type": "application/json"}
        if headers:
            h.update(headers)
        payload = _build_ollama_payload(
            model, messages_copy, temperature, max_tokens,
            stream=False, num_ctx=get_context_length(url, model),
        )
        _sampling.apply(payload, url, sampling)
        _apply_reasoning_effort(payload, url, model, reasoning_effort, thinking_mode)
    else:
        target_url = _normalize_openai_chat_url(url)
        h = _provider_headers(provider, headers)
        payload = {
            "model": model,
            "messages": messages_copy,
            "temperature": temperature,
        }
        if temperature is None or _omit_temperature(provider, model):
            payload.pop("temperature", None)
        _sampling.apply(payload, url, sampling)
        _apply_local_output_default(payload, url, model, messages_copy, None, max_tokens, stream=False)
        if (
            _is_ollama_openai_compat_url(url)
            and _supports_thinking(model)
            and not _is_odysseus_qwen_tool_router_model(model)
        ):
            payload["think"] = False
        _apply_mistral_reasoning_default(payload, provider, model, reasoning_effort)
        _apply_local_cache_affinity(payload, url, session_id)
        _apply_local_generation_stability(payload, target_url, model)
        await _prime_lm_studio_probe(target_url, model, thinking_mode, headers)
        _apply_local_qwen_thinking_mode(payload, target_url, model, thinking_mode, headers)
        _apply_hosted_thinking_mode(payload, provider, model, thinking_mode, url)
        _apply_deepseek_v4_reasoning_defaults(
            payload, target_url, model, thinking_mode, reasoning_effort
        )
        _apply_reasoning_effort(payload, url, model, reasoning_effort, thinking_mode)
        ninfer = _apply_ninfer_contract(payload, url, model, stream=False, chosen=sampling)
        if response_format:
            from src.models.reasoning_effort import structured_output_supported
            if structured_output_supported(url, model):
                payload["response_format"] = response_format

    if _is_host_dead(target_url):
        raise HTTPException(503, f"Upstream {_host_key(target_url)} marked unreachable (cooldown active)")

    from src.models import swap_defer as _swap_defer
    await _swap_defer.hold(target_url, model, workload)

    call_timeout = _call_timeout(timeout)
    max_retries = max(1, int(max_retries or 0))
    attempt = 0
    _effort_retried = False
    loading_since = None
    while attempt < max_retries:
        attempt += 1
        start = time.time()
        try:
            async with _kv_admission.admit(target_url, model, messages_copy, None, max_tokens,
                                           session_id=session_id, workload=workload, cap_url=url), \
                    _local_model_slot(target_url, model, workload):
                note_model_activity(target_url, model)
                client = _get_http_client()
                r = await httpx_post_kimi_aware_async(client, target_url, h, json=payload, timeout=call_timeout)
            duration = time.time() - start
            if not r.is_success and not _effort_retried and r.status_code == 400:
                from src.models.reasoning_effort import retry_payload_for_rejected_effort
                retry_payload = retry_payload_for_rejected_effort(payload, url, r.status_code, r.text)
                if retry_payload is not None:
                    payload, _effort_retried = retry_payload, True
                    attempt -= 1
                    continue
            if not r.is_success and ninfer:
                loading_since, wait = _ninfer_loading_wait(r, loading_since, target_url)
                if wait is not None:
                    attempt -= 1
                    await _retry_sleep(wait)
                    continue
            if not r.is_success:
                friendly = _format_upstream_error(r.status_code, r.text, target_url, _retry_after_seconds(r))
                logger.warning(
                    f"LLM async call to {target_url} failed in {duration:.2f}s "
                    f"(attempt {attempt}): HTTP {r.status_code} {friendly}"
                )
                if r.status_code in (429, 502, 503, 504) and attempt < max_retries:
                    wait = _retry_delay(attempt, _retry_after_seconds(r), clamp=ninfer)
                    if wait is not None:
                        await _retry_sleep(wait)
                        continue
                raise HTTPException(r.status_code, friendly)
            logger.info(f"LLM async call to {target_url} succeeded in {duration:.2f}s (attempt {attempt})")
            _clear_host_dead(target_url)
            data = r.json()
            if isinstance(data, dict) and data.get("error"):
                provider_error = data["error"]
                status = _provider_stream_error_status(provider_error, default=400)
                if isinstance(provider_error, dict):
                    detail = provider_error.get("message") or provider_error.get("type") or str(provider_error)
                else:
                    detail = str(provider_error)
                raise HTTPException(status, detail or "Upstream request failed")
            if isinstance(data, dict) and isinstance(data.get("timings"), dict):
                _note_prompt_cache(target_url, model, workload, _cache_session_key(payload, session_id),
                                   data["timings"])
            _note_call_usage(data)
            try:
                reported_model = data.get("model") if isinstance(data, dict) else None
                actual_model = (
                    reported_model.strip()
                    if isinstance(reported_model, str) and reported_model.strip()
                    else model
                )
                if provider == "anthropic":
                    response = _parse_anthropic_response(data)
                elif provider == "ollama":
                    response = _parse_ollama_response(data)
                else:
                    choice = data["choices"][0]
                    response = _openai_message_text(choice["message"], reasoning_fallback,
                                                    choice.get("finish_reason"))
                _set_cached_response(
                    cache_key,
                    response,
                    actual_model=actual_model,
                )
                return (
                    (response, actual_model)
                    if return_model_metadata
                    else response
                )
            except HTTPException:
                raise
            except Exception:
                raise _FallbackIneligibleHTTPException(
                    502,
                    f"Unexpected schema from {target_url}: {str(data)[:400]}",
                )
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            _cooled = _mark_host_dead(target_url)
            duration = time.time() - start
            _tail = f" — host cooled for {DEAD_HOST_COOLDOWN:.0f}s" if _cooled else " — transient, will retry"
            logger.warning(f"LLM async connect to {target_url} failed after {duration:.2f}s: {e}{_tail}")
            if _cooled or attempt >= max_retries:
                raise HTTPException(503, f"Cannot reach {_host_key(target_url)}: {e}")
            await _retry_sleep(_retry_delay(attempt))
        except httpx.ReadTimeout as e:
            duration = time.time() - start
            logger.warning(f"LLM async read timed out after {duration:.2f}s: {e}")
            if attempt >= max_retries or not retry_read_timeout:
                raise HTTPException(504, f"POST {target_url} timed out after {attempt} attempt"
                                         f"{'s' if attempt != 1 else ''} ({duration:.0f}s)")
            await _retry_sleep(_retry_delay(attempt))
        except httpx.PoolTimeout as e:
            duration = time.time() - start
            logger.warning(f"LLM async connection pool timed out after {duration:.2f}s: {e}")
            if availability_only_transport:
                raise HTTPException(
                    504,
                    f"POST {target_url} could not acquire an upstream connection",
                )
            if attempt >= max_retries:
                raise HTTPException(504, f"POST {target_url} timed out after {max_retries} attempts")
            await _retry_sleep(_retry_delay(attempt))
        except httpx.WriteTimeout as e:
            duration = time.time() - start
            logger.warning(f"LLM async upstream timeout after {duration:.2f}s: {e}")
            if availability_only_transport:
                raise _FallbackIneligibleHTTPException(
                    504,
                    f"POST {target_url} failed during request delivery",
                )
            if attempt >= max_retries:
                raise HTTPException(504, f"POST {target_url} timed out after {max_retries} attempts")
            await _retry_sleep(_retry_delay(attempt))
        except httpx.ProtocolError as e:
            duration = time.time() - start
            logger.warning(f"LLM async protocol failure after {duration:.2f}s: {e}")
            if availability_only_transport:
                raise _FallbackIneligibleHTTPException(
                    502,
                    f"POST {target_url} failed with a protocol error",
                )
            if attempt >= max_retries:
                raise HTTPException(502, f"POST {target_url} failed after {max_retries} attempts: {e}")
            await _retry_sleep(_retry_delay(attempt))
        except httpx.NetworkError as e:
            duration = time.time() - start
            logger.warning(f"LLM async network failure after {duration:.2f}s: {e}")
            if availability_only_transport:
                raise _FallbackIneligibleHTTPException(
                    502,
                    f"POST {target_url} failed with a network error",
                )
            if attempt >= max_retries:
                raise HTTPException(502, f"POST {target_url} failed after {max_retries} attempts: {e}")
            await _retry_sleep(_retry_delay(attempt))
        except httpx.HTTPStatusError as e:
            status = e.response.status_code if e.response is not None else 502
            raise HTTPException(status, str(e))
        except httpx.RequestError as e:
            duration = time.time() - start
            logger.warning(f"LLM async request configuration failed after {duration:.2f}s: {e}")
            raise _FallbackIneligibleHTTPException(
                502,
                f"POST {target_url} could not be configured: {e}",
            )


_LLM_CALL_ASYNC_SIGNATURE = inspect.signature(_llm_call_async_once)


@functools.wraps(_llm_call_async_once)
async def llm_call_async(*args, **kwargs):
    bound = _LLM_CALL_ASYNC_SIGNATURE.bind(*args, **kwargs)
    request = bound.arguments.get("messages")
    if _has_inline_images(request):
        fitted = await asyncio.to_thread(_fit_for_host, bound.arguments.get("url"), request)
        if fitted is not request:
            request = bound.arguments["messages"] = fitted
    steps = _vision_resize_steps(request)
    from src.automations import run_gate
    run_gate.note_model_call(True)
    span_handle = _time_ledger.start_model_call(bound.arguments.get("url"), bound.arguments.get("model"),
                                                stream=False, session_id=bound.arguments.get("session_id"))
    outcome = "error"
    try:
        while True:
            try:
                out = clean_text(await _llm_call_async_once(*bound.args, **bound.kwargs))
                outcome = None
                return out
            except HTTPException as exc:
                if not steps or not _is_image_size_error(getattr(exc, "detail", "")):
                    raise
                retry = None
                while steps and retry is None:
                    step = steps.pop(0)
                    smaller, changed, sizes = await asyncio.to_thread(_shrink_inline_images, request, step)
                    if changed:
                        logger.info("Vision request rejected for image size; retrying with images "
                                    "shrunk to %spx: %s", step, sizes)
                        retry = smaller
                if retry is None:
                    raise
                request = bound.arguments["messages"] = retry
    except BaseException as exc:
        outcome = _time_ledger.outcome_of(exc)
        raise
    finally:
        _time_ledger.end_model_call(span_handle, outcome)
        run_gate.note_model_call(False)
