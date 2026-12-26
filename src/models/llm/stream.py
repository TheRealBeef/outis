import asyncio
import httpx
import json
import os
import time
import uuid
from contextlib import aclosing
from core.sse import format_sse
from src.models import time_ledger as _time_ledger
from src.models.context import get_context_length
from src.tools.schema_order import canonical_schemas
from typing import Dict, List, Optional, Tuple
from src.models import kv_admission as _kv_admission
from src.models.llm import sampling as _sampling
from src.models.llm.gate import _local_model_slot, _normalize_usage_counts
from src.models.llm.hosts import (
    DEAD_HOST_COOLDOWN, LLMConfig, _annotate_usage_model, _clear_host_dead,
    _first_token_timeout, _get_http_client, _host_key, _host_wake_seconds, _is_host_dead, _model_load_seconds,
    _model_loading_retry_wait, _ninfer_error_code,
    _is_managed_stream_endpoint, _mark_host_dead, _model_actual_event, _reported_model_name,
    _retry_after_seconds, _same_model_identity, _stream_timeout, logger, note_model_activity,
)
from src.models.llm.messages import (
    _build_anthropic_headers, _build_anthropic_payload, _consolidate_system_messages,
    _normalize_mistral_content, _provider_role_order, _role_order_provider,
    _sanitize_llm_messages,
)
from src.models.llm.model_list import _normalize_anthropic_url
from src.models.llm.model_rules import (
    _apply_mistral_reasoning_default, _default_reasoning_effort, _omit_temperature,
    _supports_thinking, _uses_max_completion_tokens,
)
from src.models.llm.providers import (
    _build_ollama_payload, _detect_provider, _is_ollama_openai_compat_url,
    _normalize_ollama_url, _normalize_openai_chat_url, apply_kimi_code_headers,
)
from src.models.llm.request_shape import (
    _apply_deepseek_v4_reasoning_defaults, _apply_hosted_thinking_mode,
    _apply_local_cache_affinity, _apply_local_generation_stability,
    _apply_local_output_default, _apply_local_qwen_thinking_mode, _apply_ninfer_contract,
    _apply_reasoning_effort, _format_upstream_error, _is_odysseus_qwen_tool_router_model,
    _ninfer_fold_notes, _prime_lm_studio_probe, _prime_reasoning_probe, _provider_headers,
    _scrub_openai_chat_tool_reasoning,
)
from src.models.llm.stream_errors import (
    _NinferBusyRetry, _PrefillProgress, _busy_retry_wait, _chunk_is_output,
    _cache_session_key, _debug_llm_request_shape, _note_prompt_cache, _phase_for, _provider_stream_error_status,
    _public_host, _server_error_event, _stream_error_text, _stream_error_text_for,
    _stream_failure_message, _usage_cached_tokens,
)
from src.models.llm.stream_text import (
    _DegenerateStreamGuard, _HarmonyStreamRouter, _alias_harmony_tools, _stream_delta_event,
    _strip_visible_chat_template_artifacts, _unalias_harmony_tool_name,
)


def _stream_target_url(url: str) -> str:
    provider = _detect_provider(url)
    if provider == "anthropic":
        return _normalize_anthropic_url(url)
    if provider == "ollama":
        return _normalize_ollama_url(url)
    return _normalize_openai_chat_url(url)


from src.models.think_tags import ThinkTagSplitter
from src.models.vision_images import (  # noqa: E402
    fit_for_host as _fit_for_host, has_inline_images as _has_inline_images,
    is_image_size_error as _is_image_size_error, resize_steps_for as _vision_resize_steps,
    shrink_inline_images as _shrink_inline_images,
)


async def stream_llm(url: str, model: str, messages: List[Dict], temperature: Optional[float] = LLMConfig.DEFAULT_TEMPERATURE,
                     max_tokens: int = LLMConfig.DEFAULT_MAX_TOKENS, headers: Optional[Dict] = None,
                     timeout: int = LLMConfig.STREAM_TIMEOUT, prompt_type: Optional[str] = None,
                     tools: Optional[List[Dict]] = None, session_id: Optional[str] = None,
                     tool_choice_none: bool = False, workload: str = "foreground",
                     thinking_mode: Optional[str] = None, reasoning_effort: Optional[str] = None):
    target_url = _stream_target_url(url)
    request_messages = messages
    if _has_inline_images(messages):
        request_messages = await asyncio.to_thread(_fit_for_host, url, messages)
    resize_steps = _vision_resize_steps(request_messages)
    span_handle = _time_ledger.start_model_call(target_url, model, stream=True, session_id=session_id)
    span = span_handle[0] if span_handle else None
    if tools and session_id:
        from src.models import ninfer_wire, output_cap
        ninfer_wire.remember_request(url, model, messages, tools, session_id=session_id, workload=workload,
                                     purpose=output_cap.current_purpose(stream=True))
    outcome = "cancelled"
    attempts = _stream_llm_attempts(
        url, model, target_url, request_messages, resize_steps,
        temperature=temperature, max_tokens=max_tokens, headers=headers, timeout=timeout,
        prompt_type=prompt_type, tools=tools, session_id=session_id,
        tool_choice_none=tool_choice_none, thinking_mode=thinking_mode,
        reasoning_effort=reasoning_effort, workload=workload,
    )
    try:
        async with aclosing(attempts):
            async for chunk in attempts:
                if span is not None:
                    if chunk.startswith("event: error"):
                        span.outcome = "timeout" if '"status": 504' in chunk else "error"
                    elif chunk.startswith('data: {"type": "usage"'):
                        try:
                            span.usage(json.loads(chunk[6:]).get("data"))
                        except (TypeError, ValueError, AttributeError):
                            pass
                    elif span.ttft_s is None and _chunk_is_output(chunk):
                        span.first_output()
                yield chunk
        outcome = None
    except GeneratorExit:
        outcome = None if span is not None and span.ttft_s is not None else "cancelled"
        raise
    except BaseException as exc:
        outcome = _time_ledger.outcome_of(exc)
        raise
    finally:
        _time_ledger.end_model_call(span_handle, outcome)


async def _stream_llm_attempts(url, model, target_url, request_messages, resize_steps, *,
                               temperature, max_tokens, headers, timeout, prompt_type, tools,
                               session_id, tool_choice_none, thinking_mode, reasoning_effort, workload):
    """stream_llm body: gate, image-size retries."""
    from src.models import swap_defer as _swap_defer
    try:
        await _swap_defer.hold(target_url, model, workload)
    except _swap_defer.SwapDeferred as exc:
        yield _server_error_event({"error": exc.detail, "status": 503}, exc.detail)
        return
    while True:
        held: List[str] = []
        emitted = not resize_steps
        retry_messages = None
        async with _kv_admission.admit(target_url, model, request_messages, tools, max_tokens,
                                       session_id=session_id, workload=workload, cap_url=url), \
                _local_model_slot(target_url, model, workload):
            async for chunk in _stream_llm_inner(
                url,
                model,
                request_messages,
                temperature=temperature,
                max_tokens=max_tokens,
                headers=headers,
                timeout=timeout,
                prompt_type=prompt_type,
                tools=tools,
                session_id=session_id,
                tool_choice_none=tool_choice_none,
                thinking_mode=thinking_mode,
                reasoning_effort=reasoning_effort,
                workload=workload,
            ):
                if emitted:
                    yield chunk
                    continue
                if _is_image_size_error(_stream_error_text(chunk)):
                    while resize_steps and retry_messages is None:
                        step = resize_steps.pop(0)
                        smaller, changed, sizes = await asyncio.to_thread(
                            _shrink_inline_images, request_messages, step)
                        if changed:
                            logger.info("Vision request rejected for image size; retrying with images "
                                        "shrunk to %spx: %s", step, sizes)
                            retry_messages = smaller
                    if retry_messages is not None:
                        break
                if _chunk_is_output(chunk):
                    emitted = True
                    for earlier in held:
                        yield earlier
                    held.clear()
                    yield chunk
                else:
                    held.append(chunk)
        if retry_messages is not None:
            request_messages = retry_messages
            continue
        for earlier in held:
            yield earlier
        return


class _StreamCall:
    """One ``_stream_llm_inner`` call: arguments (retries resend them) and the prepared request."""

    def __init__(self, url, model, messages, temperature, max_tokens, headers, timeout, prompt_type,
                 tools, session_id, tool_choice_none, thinking_mode, reasoning_effort,
                 retry_silent_local, retry_effort, busy_attempt, workload, loading_since=None):
        self.url = url
        self.model = model
        self.messages = messages
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.headers = headers
        self.timeout = timeout
        self.prompt_type = prompt_type
        self.tools = tools
        self.session_id = session_id
        self.tool_choice_none = tool_choice_none
        self.thinking_mode = thinking_mode
        self.reasoning_effort = reasoning_effort
        self.retry_silent_local = retry_silent_local
        self.retry_effort = retry_effort
        self.busy_attempt = busy_attempt
        self.loading_since = loading_since
        self.workload = workload
        self.tl_span = None
        self.provider = ""
        self.target_url = ""
        self.h: Dict = {}
        self.payload: Dict = {}
        self.ninfer = False
        self.stream_timeout = None
        self.degenerate_guard = None


async def _stream_llm_inner(url: str, model: str, messages: List[Dict], temperature: Optional[float] = LLMConfig.DEFAULT_TEMPERATURE,
                            max_tokens: int = LLMConfig.DEFAULT_MAX_TOKENS, headers: Optional[Dict] = None,
                            timeout: int = LLMConfig.STREAM_TIMEOUT, prompt_type: Optional[str] = None,
                            tools: Optional[List[Dict]] = None, session_id: Optional[str] = None,
                            tool_choice_none: bool = False, thinking_mode: Optional[str] = None,
                            reasoning_effort: Optional[str] = None,
                            _retry_silent_local: bool = True,
                            _retry_effort: bool = True,
                            _busy_attempt: int = 1,
                            workload: str = "foreground",
                            _loading_since: Optional[float] = None):
    """Stream LLM responses as SSE chunks.

    data: {"delta": "text"} text; data: {"type": "tool_calls", ...} before
    DONE; event: error; data: [DONE].
    """
    call = _StreamCall(url, model, messages, temperature, max_tokens, headers, timeout, prompt_type,
                       tools, session_id, tool_choice_none, thinking_mode, reasoning_effort,
                       _retry_silent_local, _retry_effort, _busy_attempt, workload, _loading_since)
    call.tl_span = _time_ledger.current_call()
    wake_watch = _wake_watch(url, model)
    try:
        await _prepare_stream_request(call)

        _debug_llm_request_shape(call.payload, provider=call.provider, target_url=call.target_url)
        _wake = max(_host_wake_seconds(call.target_url), _model_load_seconds(call.target_url, call.model))
        if _wake and _wake > float(call.timeout or 0):
            call.timeout = int(_wake)
        call.stream_timeout = _stream_timeout(call.timeout)

        target_url = call.target_url
        if _is_host_dead(target_url):
            yield _server_error_event({"error": f"Upstream {_public_host(target_url)} unreachable (cooldown active)", "status": 503, "unreachable": True}, f"{_public_host(target_url)} failed to answer just now and is paused for a short cooldown; try again shortly")
            return
        note_model_activity(target_url, model)
        call.degenerate_guard = _DegenerateStreamGuard(model)

        if call.provider == "ollama":
            provider_stream = _stream_ollama(call)
        elif call.provider == "anthropic":
            provider_stream = _stream_anthropic(call)
        else:
            provider_stream = _stream_openai(call)
        async with aclosing(provider_stream):
            async for chunk in provider_stream:
                if wake_watch is not None:
                    wake_watch.stop()
                    wake_watch = None
                yield chunk
    finally:
        if wake_watch is not None:
            wake_watch.stop()


def _wake_watch(url: str, model: str):
    """``turn_status`` waking / loading phase for this request (None when unbound / failed)."""
    from src.agent import turn_status as _turn_status
    try:
        return _turn_status.wake_watch(url, model)
    except Exception:
        logger.debug("wake watch not started", exc_info=True)
        return None


async def _prepare_stream_request(call: _StreamCall) -> None:
    """Provider, target URL, headers and payload for ``call``."""
    call.provider = provider = _detect_provider(call.url)
    messages_copy = _sanitize_llm_messages(call.messages)

    messages_copy = _consolidate_system_messages(messages_copy)
    messages_copy = _ninfer_fold_notes(messages_copy, call.url, call.model)
    messages_copy = _provider_role_order(messages_copy, _role_order_provider(call.url, provider))

    call.reasoning_effort = _default_reasoning_effort(call.url, call.model, call.reasoning_effort, call.thinking_mode)
    await _prime_reasoning_probe(call.url, call.model, call.reasoning_effort, call.headers,
                                 thinking_mode=call.thinking_mode)
    if provider == "anthropic":
        _anthropic_request(call, messages_copy)
    elif provider == "ollama":
        _ollama_request(call, messages_copy)
    else:
        await _openai_request(call, messages_copy)


def _anthropic_request(call: _StreamCall, messages_copy: List[Dict]) -> None:
    temperature, sampling = _sampling.choose(call.url, call.model, call.temperature)
    call.target_url = _normalize_anthropic_url(call.url)
    call.h = _build_anthropic_headers(call.headers)
    call.payload = _build_anthropic_payload(call.model, messages_copy, temperature, call.max_tokens,
                                            stream=True, tools=call.tools)
    _apply_reasoning_effort(call.payload, call.url, call.model, call.reasoning_effort, call.thinking_mode)
    _sampling.apply(call.payload, call.url, sampling)


def _ollama_request(call: _StreamCall, messages_copy: List[Dict]) -> None:
    temperature, sampling = _sampling.choose(call.url, call.model, call.temperature)
    call.target_url = _normalize_ollama_url(call.url)
    h = {"Content-Type": "application/json"}
    if call.headers:
        h.update(call.headers)
    call.h = h
    call.payload = _build_ollama_payload(
        call.model, messages_copy, temperature, call.max_tokens,
        stream=True, tools=call.tools, num_ctx=get_context_length(call.url, call.model),
    )
    _sampling.apply(call.payload, call.url, sampling)
    _apply_reasoning_effort(call.payload, call.url, call.model, call.reasoning_effort, call.thinking_mode)


async def _openai_request(call: _StreamCall, messages_copy: List[Dict]) -> None:
    url, model, provider = call.url, call.model, call.provider
    thinking_mode, reasoning_effort = call.thinking_mode, call.reasoning_effort
    call.target_url = target_url = _normalize_openai_chat_url(url)
    temperature, sampling = _sampling.choose(url, model, call.temperature)
    payload = {
        "model": model,
        "messages": messages_copy,
        "temperature": temperature,
        "stream": True,
    }
    call.payload = payload
    if temperature is None or _omit_temperature(provider, model):
        payload.pop("temperature", None)
    _sampling.apply(payload, url, sampling)
    if provider not in {"openrouter", "groq"}:
        payload["stream_options"] = {"include_usage": True}
    _apply_local_output_default(payload, url, model, messages_copy, call.tools, call.max_tokens)
    if call.tools:
        payload["tools"] = _alias_harmony_tools(canonical_schemas(call.tools), model)
    elif call.tool_choice_none:
        payload["tool_choice"] = "none"
    _apply_mistral_reasoning_default(payload, provider, model, reasoning_effort)
    if (
        _is_ollama_openai_compat_url(url)
        and _supports_thinking(model)
        and not _is_odysseus_qwen_tool_router_model(model)
    ):
        payload["think"] = False
    _apply_local_cache_affinity(payload, url, call.session_id)
    _apply_local_generation_stability(payload, target_url, model)
    await _prime_lm_studio_probe(target_url, model, thinking_mode, call.headers)
    _apply_local_qwen_thinking_mode(payload, target_url, model, thinking_mode, call.headers)
    _apply_hosted_thinking_mode(payload, provider, model, thinking_mode, url)
    _apply_deepseek_v4_reasoning_defaults(
        payload, target_url, model, thinking_mode, reasoning_effort
    )
    _apply_reasoning_effort(payload, url, model, reasoning_effort, thinking_mode)
    _scrub_openai_chat_tool_reasoning(payload, target_url, model)
    call.ninfer = _apply_ninfer_contract(payload, url, model, stream=True, chosen=sampling)
    call.h = _provider_headers(provider, call.headers)


def _status_error_event(r, raw: str, target_url: str) -> str:
    """Non-200 answer -> error chunk."""
    friendly = _format_upstream_error(r.status_code, raw, target_url, _retry_after_seconds(r))
    return format_sse({"status": r.status_code, "text": friendly, "retry_after": _retry_after_seconds(r)}, event="error")


async def _upstream_status_error(r, target_url: str) -> str:
    raw = (await r.aread()).decode(errors="replace")
    return _status_error_event(r, raw, target_url)


def _transport_error_event(e: Exception, label: str, target_url: str) -> str:
    """Transport failure -> server-written error chunk (``label``: log prefix)."""
    if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
        _cooled = _mark_host_dead(target_url)
        _tail = f" — host cooled for {DEAD_HOST_COOLDOWN:.0f}s" if _cooled else " — transient, will retry"
        logger.warning(f"{label} connect to {target_url} failed: {e}{_tail}")
        return _server_error_event({"error": f"Cannot reach {_public_host(target_url)}", "status": 503, "unreachable": True},
                                  f"cannot reach {_public_host(target_url)}")
    if isinstance(e, httpx.ReadTimeout):
        return _server_error_event({"error": "Read timeout", "status": 504}, "the model server stopped sending (read timeout)")
    if isinstance(e, httpx.PoolTimeout):
        return _server_error_event({"error": "Connection pool timeout", "status": 504}, "too many requests waiting for the model server (connection pool timeout)")
    if isinstance(e, httpx.WriteTimeout):
        return _server_error_event({"error": "Upstream timeout", "status": 504, "fallback_eligible": False}, "the model server did not accept the request in time (write timeout)")
    if isinstance(e, httpx.ProtocolError):
        return _server_error_event({"error": "Upstream protocol error", "status": 502, "fallback_eligible": False}, "the model server broke the connection (protocol error)")
    if isinstance(e, httpx.NetworkError):
        return _server_error_event({"error": "Network error", "status": 502, "fallback_eligible": False}, "network error talking to the model server")
    logger.error(f"{label} error: {e}")
    return _server_error_event({"error": _stream_failure_message(e), "status": 502, "fallback_eligible": False}, _stream_failure_message(e))


class _OllamaStreamState:
    def __init__(self):
        self.tool_calls: List[Dict] = []
        self.harmony_router = _HarmonyStreamRouter()
        self.actual_model = ""
        self.model_announced = False
        self.done = False


async def _stream_ollama(call: _StreamCall):
    st = _OllamaStreamState()
    target_url = call.target_url
    try:
        client = _get_http_client()
        async with client.stream('POST', target_url, json=call.payload, headers=call.h, timeout=call.stream_timeout) as r:
            _clear_host_dead(target_url)
            if r.status_code != 200:
                yield await _upstream_status_error(r, target_url)
                return
            async for line in r.aiter_lines():
                if not line:
                    continue
                try:
                    j = json.loads(line)
                except json.JSONDecodeError:
                    continue
                for event in _ollama_line_events(call, st, j):
                    yield event
                if st.done:
                    return
            for part, is_thinking in st.harmony_router.flush():
                yield _stream_delta_event(part, thinking=is_thinking)
            yield "data: [DONE]\n\n"
    except Exception as e:
        yield _transport_error_event(e, "Ollama stream", target_url)


def _ollama_line_events(call: _StreamCall, st: _OllamaStreamState, j: Dict):
    """One NDJSON line -> chunks; ``st.done`` ends the stream."""
    model = call.model
    if j.get("error"):
        err = j.get("error")
        status = _provider_stream_error_status(err, default=400)
        text = err.get("message") if isinstance(err, dict) else str(err)
        yield format_sse({"error": text or "Ollama request failed", "status": status}, event="error")
        st.done = True
        return
    reported_model = _reported_model_name(j.get("model"))
    if reported_model:
        st.actual_model = reported_model
        if not st.model_announced:
            model_event = _model_actual_event(model, reported_model)
            if model_event:
                st.model_announced = True
                yield model_event
    message = j.get("message") or {}
    thinking = message.get("thinking") or ""
    if thinking:
        yield _stream_delta_event(thinking, thinking=True)
    content = message.get("content") or ""
    if content:
        for part, is_thinking in st.harmony_router.feed(content):
            yield _stream_delta_event(part, thinking=is_thinking)
    for tc in message.get("tool_calls") or []:
        fn = tc.get("function") or {}
        if fn.get("name"):
            st.tool_calls.append({
                "id": tc.get("id") or new_call_id(),
                "name": _unalias_harmony_tool_name(fn.get("name") or "", model),
                "arguments": json.dumps(fn.get("arguments") or {}),
            })
    if j.get("done"):
        for part, is_thinking in st.harmony_router.flush():
            yield _stream_delta_event(part, thinking=is_thinking)
        if st.tool_calls:
            yield format_sse({"type": "tool_calls", "calls": st.tool_calls})
        if j.get("prompt_eval_count") is not None or j.get("eval_count") is not None:
            normalized_usage = _normalize_usage_counts(
                j.get("prompt_eval_count", 0),
                j.get("eval_count", 0),
            )
            if normalized_usage:
                _annotate_usage_model(
                    normalized_usage,
                    model,
                    st.actual_model,
                )
                yield format_sse({"type": "usage", "data": normalized_usage})
        yield "data: [DONE]\n\n"
        st.done = True


def new_call_id() -> str:
    """Id for a tool call the server sent without one; unique across the rounds of a chat."""
    return f"call_{uuid.uuid4().hex[:12]}"


class _AnthropicStreamState:
    def __init__(self):
        self.input_tokens = 0
        self.output_tokens = 0
        self.usage_seen = False
        self.actual_model = ""
        self.model_announced = False
        self.tool_blocks: Dict[int, Dict] = {}
        self.block_idx = -1
        self.block_type = ""
        self.done = False


async def _stream_anthropic(call: _StreamCall):
    st = _AnthropicStreamState()
    target_url = call.target_url
    try:
        client = _get_http_client()
        async with client.stream('POST', target_url, json=call.payload, headers=call.h, timeout=call.stream_timeout) as r:
            _clear_host_dead(target_url)
            if r.status_code != 200:
                yield await _upstream_status_error(r, target_url)
                return
            async for line in r.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if not data or not data.startswith("{"):
                    continue
                try:
                    j = json.loads(data)
                    for event in _anthropic_events(call, st, j):
                        yield event
                except json.JSONDecodeError:
                    continue
                if st.done:
                    return
            yield "data: [DONE]\n\n"
    except Exception as e:
        yield _transport_error_event(e, "Anthropic stream", target_url)


def _anthropic_events(call: _StreamCall, st: _AnthropicStreamState, j: Dict):
    """One Messages stream event -> chunks; ``st.done`` ends the stream."""
    evt = j.get("type", "")
    if evt == "content_block_start":
        st.block_idx = j.get("index", st.block_idx + 1)
        cb = j.get("content_block") or {}
        st.block_type = cb.get("type", "text")
        if st.block_type == "tool_use":
            st.tool_blocks[st.block_idx] = {
                "id": cb.get("id") or new_call_id(),
                "name": cb.get("name") or "",
                "arguments": "",
            }
    elif evt == "content_block_delta":
        yield from _anthropic_delta_events(st, j)
    elif evt == "message_start":
        yield from _anthropic_message_start(call, st, j)
    elif evt == "message_delta":
        _u = j.get("usage") or {}
        if not isinstance(_u, dict):
            _u = {}
        if "output_tokens" in _u:
            st.usage_seen = True
        st.output_tokens = _u.get("output_tokens", 0)
    elif evt == "message_stop":
        yield from _anthropic_stop_events(call, st)
        st.done = True
    elif evt == "error":
        err = j.get("error") or {}
        err_msg = err.get("message", "Unknown error") if isinstance(err, dict) else str(err)
        status = _provider_stream_error_status(err, default=400)
        yield format_sse({"error": err_msg, "status": status}, event="error")
        st.done = True


def _anthropic_delta_events(st: _AnthropicStreamState, j: Dict):
    delta = j.get("delta") or {}
    delta_type = delta.get("type", "")
    if delta_type == "text_delta":
        text = delta.get("text") or ""
        if text:
            yield format_sse({"delta": text})
    elif delta_type == "thinking_delta":
        thought = delta.get("thinking") or ""
        if thought:
            yield _stream_delta_event(thought, thinking=True)
    elif delta_type == "input_json_delta":
        idx = j.get("index", st.block_idx)
        if idx in st.tool_blocks:
            partial = delta.get("partial_json") or ""
            st.tool_blocks[idx]["arguments"] += partial
            if partial and st.tool_blocks[idx].get("name") in ("create_document", "update_document", "edit_document"):
                yield format_sse({"type": "tool_call_delta", "index": idx, "name": st.tool_blocks[idx]["name"], "arg_delta": partial})


def _anthropic_message_start(call: _StreamCall, st: _AnthropicStreamState, j: Dict):
    message_data = j.get("message") or {}
    reported_model = _reported_model_name(
        message_data.get("model")
        if isinstance(message_data, dict)
        else None
    )
    if reported_model:
        st.actual_model = reported_model
        if not st.model_announced:
            model_event = _model_actual_event(call.model, reported_model)
            if model_event:
                st.model_announced = True
                yield model_event
    _u = (
        message_data.get("usage")
        if isinstance(message_data, dict)
        else {}
    ) or {}
    if not isinstance(_u, dict):
        _u = {}
    if "input_tokens" in _u:
        st.usage_seen = True
    st.input_tokens = _u.get("input_tokens", 0)
    _c_read = _u.get("cache_read_input_tokens", 0)
    _c_write = _u.get("cache_creation_input_tokens", 0)
    if _c_read or _c_write:
        logger.info(
            "[anthropic-cache] read=%s write=%s fresh_input=%s",
            _c_read, _c_write, st.input_tokens,
        )


def _anthropic_stop_events(call: _StreamCall, st: _AnthropicStreamState):
    if st.tool_blocks:
        calls = []
        for idx in sorted(st.tool_blocks):
            tb = st.tool_blocks[idx]
            calls.append({
                "id": tb["id"],
                "name": tb["name"],
                "arguments": tb["arguments"],
            })
        yield format_sse({"type": "tool_calls", "calls": calls})
    normalized_usage = _normalize_usage_counts(
        st.input_tokens,
        st.output_tokens,
    )
    if normalized_usage and st.usage_seen:
        _annotate_usage_model(
            normalized_usage,
            call.model,
            st.actual_model,
        )
        yield format_sse({"type": "usage", "data": normalized_usage})
    yield "data: [DONE]\n\n"


class _OpenAIStreamState:
    def __init__(self, model: str):
        self.tool_calls: Dict[int, Dict] = {}
        self.last_tool_idx = -1
        self.thinking_model = _supports_thinking(model)
        self.first_content_sent = False
        self.think_tags = ThinkTagSplitter()
        self.harmony_router = _HarmonyStreamRouter()
        self.harmony_active = False
        self.actual_model = ""
        self.actual_model_announced = False
        self.response_id_announced = ""
        self.finish_reason = None
        self.cache_noted = False
        # read loop; defaults = response never opened (no silent retry)
        self.received_event = True
        self.first_token_budget = 0
        self.first_token_deadline = None
        self.any_line = False
        self.progress = None
        self.stop = False


async def _stream_openai(call: _StreamCall):
    st = _OpenAIStreamState(call.model)
    target_url = call.target_url
    try:
        client = _get_http_client()
        h = apply_kimi_code_headers(call.h, target_url)
        async with client.stream('POST', target_url, json=call.payload, headers=h, timeout=call.stream_timeout) as r:
            _clear_host_dead(target_url)
            if r.status_code != 200:
                raw = (await r.aread()).decode(errors="replace")
                retry = _rejected_effort_retry(call, r.status_code, raw)
                if retry is not None:
                    async for retry_chunk in retry:
                        yield retry_chunk
                    return
                if call.ninfer and r.status_code in (429, 503) and not _ninfer_final_error(raw):
                    if r.status_code == 503 and _ninfer_error_code(raw) == "model_loading":
                        first = call.loading_since is None
                        if first:
                            call.loading_since = time.monotonic()
                        _wait = _model_loading_retry_wait(_retry_after_seconds(r),
                                                          time.monotonic() - call.loading_since)
                        if _wait is not None:
                            raise _NinferBusyRetry(_wait, r.status_code, loading=True, first=first)
                    else:
                        _wait = _busy_retry_wait(call.busy_attempt, _retry_after_seconds(r))
                        if _wait is not None:
                            raise _NinferBusyRetry(_wait, r.status_code)
                yield _status_error_event(r, raw, target_url)
                return

            _start_openai_read(call, st)
            line_iterator = r.aiter_lines().__aiter__()
            try:
                while True:
                    line = await _next_stream_line(st, line_iterator)
                    if line is None:
                        break
                    if not line:
                        continue
                    if call.ninfer:
                        _note_ninfer_line(st)
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        for event in _openai_tail_events(st):
                            yield event
                        return
                    try:
                        for event in _openai_data_events(call, st, data):
                            yield event
                    except _NinferBusyRetry:
                        raise
                    except Exception:
                        logger.exception("Error parsing stream data")
                        continue
                    if st.stop:
                        return
            finally:
                if st.progress is not None:
                    st.progress.done()
            for event in _openai_tail_events(st):
                yield event

    except httpx.ReadTimeout as exc:
        if _silent_first_event_retry(call, st):
            logger.warning(
                "Local stream emitted no first event; retrying once without cache affinity: %s",
                _host_key(target_url),
            )
            async for retry_chunk in _retry_without_affinity(call):
                yield retry_chunk
            return
        logger.warning("LLM stream read timeout: %s", exc)
        yield _server_error_event({"error": "Read timeout", "status": 504}, "the model server stopped sending (read timeout)")
    except _NinferBusyRetry as busy:
        await _busy_backoff(call, busy)
        async for retry_chunk in _retry_after_busy(call, busy):
            yield retry_chunk
    except Exception as e:
        yield _transport_error_event(e, "Stream", target_url)


def _ninfer_final_error(raw: str) -> bool:
    """NInfer router error a resend cannot fix (failed load, unknown model)."""
    from src.constants import NINFER_NO_RETRY_CODES
    return _ninfer_error_code(raw) in NINFER_NO_RETRY_CODES


def _rejected_effort_retry(call: _StreamCall, status: int, raw: str):
    """Unsupported reasoning_effort mapped, resent once, remembered."""
    if call.retry_effort and status == 400:
        from src.models.reasoning_effort import retry_payload_for_rejected_effort
        if retry_payload_for_rejected_effort(call.payload, call.url, status, raw) is not None:
            return _stream_llm_inner(
                call.url, call.model, call.messages, temperature=call.temperature, max_tokens=call.max_tokens,
                headers=call.headers, timeout=call.timeout, prompt_type=call.prompt_type, tools=call.tools,
                session_id=call.session_id, tool_choice_none=call.tool_choice_none,
                thinking_mode=call.thinking_mode, reasoning_effort=call.reasoning_effort,
                _retry_silent_local=call.retry_silent_local, _retry_effort=False,
                workload=call.workload,
            )
    return None


def _silent_first_event_retry(call: _StreamCall, st: _OpenAIStreamState) -> bool:
    return bool(
        call.retry_silent_local
        and not st.received_event
        and st.first_token_budget > 0
        and _is_managed_stream_endpoint(call.target_url)
        # Any arrival = ninfer has it; resend would queue twice
        and not (call.ninfer and st.any_line)
    )


def _retry_without_affinity(call: _StreamCall):
    return _stream_llm_inner(
        call.url,
        call.model,
        call.messages,
        temperature=call.temperature,
        max_tokens=call.max_tokens,
        headers=call.headers,
        timeout=call.timeout,
        prompt_type=call.prompt_type,
        tools=call.tools,
        session_id=None,
        tool_choice_none=call.tool_choice_none,
        thinking_mode=call.thinking_mode,
        reasoning_effort=call.reasoning_effort,
        _retry_silent_local=False,
        workload=call.workload,
    )


async def _busy_backoff(call: _StreamCall, busy: _NinferBusyRetry) -> None:
    log = logger.debug if busy.loading and not busy.first else logger.warning
    log("NInfer %s answered %s%s before any output (attempt %s); retrying in %.1fs",
        _host_key(call.target_url), busy.status, " model_loading" if busy.loading else "",
        call.busy_attempt, busy.wait)
    from src.agent import turn_status as _turn_status
    try:
        _turn_status.retry_wait(busy.wait, busy.status, call.busy_attempt)
    except Exception:
        logger.debug("retry status skipped", exc_info=True)
    if call.tl_span is not None:
        call.tl_span.retried(busy.wait)
    try:
        await asyncio.sleep(busy.wait)
    finally:
        _turn_status.clear("retry")


def _retry_after_busy(call: _StreamCall, busy: Optional[_NinferBusyRetry] = None):
    loading = busy is not None and busy.loading
    return _stream_llm_inner(
        call.url, call.model, call.messages, temperature=call.temperature, max_tokens=call.max_tokens,
        headers=call.headers, timeout=call.timeout, prompt_type=call.prompt_type, tools=call.tools,
        session_id=call.session_id, tool_choice_none=call.tool_choice_none,
        thinking_mode=call.thinking_mode, reasoning_effort=call.reasoning_effort,
        _retry_silent_local=call.retry_silent_local, _retry_effort=call.retry_effort,
        _busy_attempt=call.busy_attempt if loading else call.busy_attempt + 1,
        workload=call.workload, _loading_since=call.loading_since if loading else None,
    )


def _start_openai_read(call: _StreamCall, st: _OpenAIStreamState) -> None:
    """Response open: arm the first-token watchdog and the NInfer prefill tracker."""
    st.first_token_budget = _first_token_timeout(call.target_url, call.timeout)
    # A model the NInfer router must load sends nothing until it is loaded
    if st.first_token_budget > 0:
        st.first_token_budget = max(st.first_token_budget,
                                    min(_model_load_seconds(call.target_url, call.model), float(call.timeout or 0)))
    st.received_event = False
    st.first_token_deadline = (
        time.monotonic() + st.first_token_budget
        if st.first_token_budget > 0
        else None
    )
    # Any ninfer line = liveness; answered request never resent
    st.any_line = False
    st.progress = _PrefillProgress(call.target_url) if call.ninfer else None
    if st.progress is not None:
        st.progress.phase = _phase_for(call.target_url)


async def _next_stream_line(st: _OpenAIStreamState, line_iterator) -> Optional[str]:
    """Next line (None at end); no first event within budget -> ReadTimeout."""
    try:
        if not st.received_event and st.first_token_budget > 0:
            remaining = (st.first_token_deadline or time.monotonic()) - time.monotonic()
            if remaining <= 0:
                raise asyncio.TimeoutError
            return await asyncio.wait_for(
                line_iterator.__anext__(),
                timeout=remaining,
            )
        return await line_iterator.__anext__()
    except StopAsyncIteration:
        return None
    except asyncio.TimeoutError as exc:
        raise httpx.ReadTimeout("upstream emitted no first stream event") from exc


def _note_ninfer_line(st: _OpenAIStreamState) -> None:
    st.any_line = True
    if st.progress is not None:
        st.progress.line()
    if not st.received_event and st.first_token_budget > 0:
        st.first_token_deadline = time.monotonic() + st.first_token_budget


def _openai_tail_events(st: _OpenAIStreamState):
    """[DONE] or end of stream: held text, tool calls, finish, [DONE]."""
    if st.progress is not None:
        st.progress.done()
    for event in _routed_content_events(st, st.harmony_router.flush()):
        yield event
    yield from _tag_split_events(st.think_tags.flush())
    if st.tool_calls:
        calls = [st.tool_calls[i] for i in sorted(st.tool_calls)]
        yield format_sse({"type": "tool_calls", "calls": calls})
    if st.finish_reason:
        yield format_sse({"type": "finish", "reason": st.finish_reason})
    yield "data: [DONE]\n\n"


def _routed_content_events(st: _OpenAIStreamState, parts: List[Tuple[str, bool]]) -> List[str]:
    events = []
    for part, is_thinking in parts:
        if is_thinking:
            events.append(_stream_delta_event(part, thinking=True))
            continue
        if st.thinking_model and not st.first_content_sent and part.lstrip().lower().startswith("</think"):
            part = "<think>" + part
        st.first_content_sent = True
        events.append(_stream_delta_event(part))
    return events


def _meaningful(value) -> bool:
    # usable content only; whitespace heartbeats would disarm watchdog
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    return value is not None


def _choice_has_meaningful_output(choice) -> bool:
    if not isinstance(choice, dict):
        return False
    if choice.get("finish_reason") is not None:
        return True
    for field in ("delta", "message"):
        value = choice.get(field) or {}
        if not isinstance(value, dict):
            continue
        if any(_meaningful(value.get(key)) for key in (
            "content",
            "tool_calls",
            "reasoning_content",
            "reasoning",
            "thinking",
        )):
            return True
    return False


def _log_first_token_frame(j: Dict, choices: List, has_meaningful_choice: bool) -> None:
    first_choice = choices[0] if choices and isinstance(choices[0], dict) else {}
    first_delta = first_choice.get("delta") or {}
    first_message = first_choice.get("message") or {}
    logger.info(
        "[llm-first-token-frame] choices=%s meaningful=%s usage=%s error=%s choice_keys=%s delta_keys=%s message_keys=%s content_chars=%s tool_calls=%s finish=%s",
        len(choices), has_meaningful_choice, bool(j.get("usage")), bool(j.get("error")),
        sorted(first_choice), sorted(first_delta) if isinstance(first_delta, dict) else [],
        sorted(first_message) if isinstance(first_message, dict) else [],
        len(str(first_delta.get("content") or "")) if isinstance(first_delta, dict) else 0,
        len(first_delta.get("tool_calls") or []) if isinstance(first_delta, dict) else 0,
        first_choice.get("finish_reason"),
    )


def _openai_data_events(call: _StreamCall, st: _OpenAIStreamState, data: str):
    """One ``data:`` payload -> chunks; ``st.stop`` ends the stream."""
    if not data.strip():
        return
    if not data.startswith("{"):
        st.received_event = True
        for event in _routed_content_events(st, st.harmony_router.feed(data)):
            yield event
        return
    j = json.loads(data)
    choices = j.get("choices") or []
    has_meaningful_choice = any(
        _choice_has_meaningful_output(choice)
        for choice in choices
    )
    if os.getenv("OUTIS_DEBUG_LLM_SHAPE", "").strip().lower() in {"1", "true", "yes", "on"}:
        _log_first_token_frame(j, choices, has_meaningful_choice)
    progress = st.progress
    if progress is not None and isinstance(j.get("prompt_progress"), dict):
        progress.update(j["prompt_progress"])
    if has_meaningful_choice and progress is not None:
        progress.prefill_done()
    if progress is not None and has_meaningful_choice and isinstance(j.get("timings"), dict):
        progress.output(j["timings"], choices)
    if j.get("error"):
        yield _openai_error_event(call, st, j.get("error"))
        st.stop = True
        return
    if call.tl_span is not None and isinstance(j.get("timings"), dict):
        call.tl_span.timings(j["timings"])
    if not st.cache_noted and isinstance(j.get("timings"), dict):
        st.cache_noted = _note_prompt_cache(
            call.target_url, call.model, call.workload, _cache_session_key(call.payload, call.session_id),
            j["timings"])
    if has_meaningful_choice:
        st.received_event = True
    yield from _model_identity_events(call, st, j)
    _delta0 = choices[0].get("delta") if (choices and choices[0] is not None) else None
    if choices and isinstance(choices[0], dict):
        _fr = choices[0].get("finish_reason")
        if isinstance(_fr, str) and _fr.strip():
            st.finish_reason = _fr.strip().lower()
    _delta_has_output = isinstance(_delta0, dict) and (
        _delta0.get("content")
        or _delta0.get("reasoning_content")
        or _delta0.get("reasoning")
        or _delta0.get("thinking")
        or _delta0.get("tool_calls")
    )
    u = j.get("usage")
    _has_genuine_usage = (
        isinstance(u, dict)
        and (
            "prompt_tokens" in u
            or "completion_tokens" in u
        )
    )
    # Some providers repeat running usage on every text chunk: beside text only the finishing chunk counts
    if _has_genuine_usage and (not _delta_has_output or choices[0].get("finish_reason")):
        _usage_data = _openai_usage_data(call, st, j, u)
        if _usage_data is not None:
            yield format_sse({"type": "usage", "data": _usage_data})
        if not _delta_has_output:
            return
    if "choices" in j:
        _c0 = (j["choices"] or [None])[0]
        if _c0 is None:
            return
        delta = _c0.get("delta") or {}
        if isinstance(delta, dict):
            yield from _openai_delta_events(call, st, delta)
    elif "text" in j:
        if j["text"]:
            for event in _routed_content_events(st, st.harmony_router.feed(j["text"])):
                yield event


def _openai_error_event(call: _StreamCall, st: _OpenAIStreamState, err) -> str:
    """In-band error frame -> error chunk (NInfer busy before output: retry instead)."""
    status = _provider_stream_error_status(err, default=400)
    if call.ninfer and not st.received_event and status in (429, 503):
        _wait = _busy_retry_wait(call.busy_attempt, None)
        if _wait is not None:
            if st.progress is not None:
                st.progress.done()
            raise _NinferBusyRetry(_wait, status)
    if st.progress is not None:
        st.progress.done()
    text = _stream_error_text_for(err)
    return format_sse({"error": text or "Upstream request failed", "status": status}, event="error")


def _model_identity_events(call: _StreamCall, st: _OpenAIStreamState, j: Dict):
    model = call.model
    response_id = j.get("id")
    if (
        isinstance(response_id, str)
        and response_id.strip()
        and response_id.strip() != st.response_id_announced
    ):
        st.response_id_announced = response_id.strip()
        yield format_sse({"type": "model_response_ref", "response_id": st.response_id_announced, "model": str(j.get("model") or model)})
    chunk_model = j.get("model")
    if isinstance(chunk_model, str) and chunk_model.strip():
        st.actual_model = chunk_model.strip()
        if (
            not st.actual_model_announced
            and not _same_model_identity(st.actual_model, model)
        ):
            st.actual_model_announced = True
            yield format_sse({"type": "model_actual", "requested_model": model, "model": st.actual_model})


def _openai_usage_data(call: _StreamCall, st: _OpenAIStreamState, j: Dict, u: Dict) -> Optional[Dict]:
    _usage_data = _normalize_usage_counts(
        u.get("prompt_tokens", 0),
        u.get("completion_tokens", 0),
    )
    if _usage_data is None:
        return None
    try:
        _cost = float(u.get("cost") or 0.0)
    except (TypeError, ValueError):
        _cost = 0.0
    if _cost > 0:
        _usage_data["cost_usd"] = _cost
    _tm = j.get("timings")
    if isinstance(_tm, dict):
        if _tm.get("predicted_per_second"):
            _usage_data["gen_tps"] = round(_tm["predicted_per_second"], 2)
        if _tm.get("prompt_per_second"):
            _usage_data["prefill_tps"] = round(_tm["prompt_per_second"], 2)
    _cached = _usage_cached_tokens(u, _tm)
    if _cached is not None:
        _usage_data["cached_tokens"] = _cached
        logger.info("[llm] cached=%s/%s %s", _cached,
                    _usage_data.get("input_tokens", 0), _host_key(call.target_url))
    if st.actual_model:
        _usage_data["model"] = st.actual_model
        if not _same_model_identity(st.actual_model, call.model):
            _usage_data["requested_model"] = call.model
    return _usage_data


def _openai_delta_events(call: _StreamCall, st: _OpenAIStreamState, delta: Dict):
    """Choice delta -> reasoning / content chunks, then tool-call assembly."""
    reasoning = delta.get("reasoning_content") or delta.get("reasoning") or delta.get("thinking") or ""
    content = delta.get("content") or ""
    if isinstance(content, list):
        text_part, thinking_part = _normalize_mistral_content(content)
        if thinking_part:
            reasoning = (reasoning + thinking_part) if reasoning else thinking_part
        content = text_part
    if reasoning:
        _degenerate = call.degenerate_guard.check(reasoning)
        if _degenerate:
            yield _degenerate
            st.stop = True
            return
        st.think_tags.reasoning_seen = True
        yield _stream_delta_event(reasoning, thinking=True)
    if content:
        content = _strip_visible_chat_template_artifacts(content)
    if content:
        _degenerate = call.degenerate_guard.check(content)
        if _degenerate:
            yield _degenerate
            st.stop = True
            return
        yield from _openai_content_events(st, content)
    yield from _tool_call_delta_events(call, st, delta)


def _openai_content_events(st: _OpenAIStreamState, content: str):
    """Answer text: Harmony routing, or think tags split out (anywhere in the answer, not in code)."""
    if st.harmony_active or "<|" in content:
        st.harmony_active = True
        yield from _routed_content_events(st, st.harmony_router.feed(st.think_tags.take_carry() + content))
        return
    yield from _tag_split_events(st.think_tags.feed(content))


def _tag_split_events(parts: List[Tuple[str, bool]]):
    for part, is_thinking in parts:
        yield format_sse({"delta": part, "thinking": True} if is_thinking else {"delta": part})


def _tool_call_delta_events(call: _StreamCall, st: _OpenAIStreamState, delta: Dict):
    """Native tool calls across chunks -> ``st.tool_calls``; doc tools stream arg deltas."""
    acc = st.tool_calls
    for tc in delta.get("tool_calls") or []:
        if tc is None:
            continue
        func = tc.get("function") or {}
        raw_idx = tc.get("index")
        if raw_idx is None:
            if func.get("name") or st.last_tool_idx < 0:
                idx = max(acc, default=-1) + 1
            else:
                idx = st.last_tool_idx
        else:
            idx = raw_idx
        st.last_tool_idx = idx
        if idx not in acc:
            acc[idx] = {"id": "", "name": "", "arguments": ""}
        if tc.get("id"):
            acc[idx]["id"] = tc["id"]
        # Gemini 3 thought_signature must echo back next round (else 400)
        if tc.get("extra_content"):
            acc[idx]["extra_content"] = tc["extra_content"]
        if func.get("name"):
            acc[idx]["name"] = _unalias_harmony_tool_name(func["name"], call.model)
        if "arguments" in func:
            # null arguments delta: `+= None` would drop chunk
            acc[idx]["arguments"] += func["arguments"] or ""
            if func["arguments"] and acc[idx].get("name") in ("create_document", "update_document", "edit_document"):
                yield format_sse({"type": "tool_call_delta", "index": idx, "name": acc[idx]["name"], "arg_delta": func["arguments"]})
