import httpx
import asyncio
import copy
import functools
import inspect
import time
import json
from core.sse import format_sse
import logging
import hashlib
import threading
import re
import os
import math
import ipaddress
from contextlib import aclosing, asynccontextmanager, contextmanager, nullcontext
from fastapi import HTTPException
from typing import Any, Optional, Dict, List, Tuple
from src.models.context import get_context_length, DEFAULT_CONTEXT, is_local_endpoint
from src.models.profiles import is_odysseus_merged_tools_model
from urllib.parse import urlparse
from src.models import time_ledger as _time_ledger
import contextvars as _cv  # noqa: E402
import weakref as _weakref  # noqa: E402
from src.constants import (  # noqa: E402
    LLM_MAX_RETRIES as _LLM_MAX_RETRIES, LLM_RETRY_AFTER_CAP_S, LLM_RETRY_BACKOFF_CAP_S,
    LLM_RETRY_DELAY_S as _LLM_RETRY_DELAY_S,
)
import contextvars as _contextvars  # noqa: E402
from src.constants import LM_STUDIO_PROBE_CACHE_SECONDS  # noqa: E402
from src.models.vision_images import (  # noqa: E402
    fit_for_host as _fit_for_host, has_inline_images as _has_inline_images,
    is_image_size_error as _is_image_size_error, resize_steps_for as _vision_resize_steps,
    shrink_inline_images as _shrink_inline_images,
)
from src.models.llm.call import (
    _LLM_CALL_ASYNC_SIGNATURE, _LLM_CALL_SIGNATURE, _cache_header_identity,
    _candidate_is_configured, _dedupe_model_candidates_with_descriptors, _get_cache_key,
    _get_cached_response, _get_cached_response_model, _llm_call_async_once, _llm_call_once,
    _nonstream_error_status, _note_call_cached, _note_call_usage, _response_cache,
    _response_model_cache, _retry_sleep, _retry_sleep_sync, _safe_route_descriptor,
    _set_cached_response, dedupe_model_candidates, helper_call_kwargs,
    helper_llm_call_async, helper_max_tokens, llm_call, llm_call_async,
    llm_call_async_with_fallback, llm_call_async_with_route_fallback, llm_call_with_fallback,
)
from src.models.llm.fallback import (
    _stream_candidate_with_context_recovery, stream_llm_with_fallback,
)
from src.models.llm.gate import (
    _IDLE_ONLY, _LOCAL_MODEL_CURRENT, _LOCAL_MODEL_LOCKS, _LOCAL_MODEL_SIDE_RUNS,
    _LOCAL_MODEL_WAITING_FOREGROUND, _MODEL_IN_FLIGHT, _MODEL_IN_FLIGHT_LOCK, _PREEMPTED,
    _claim_slot, _count_side_run, _gate_workload, _local_model_gate,
    _local_model_gate_enabled, _local_model_gate_key, _local_model_slot,
    _model_has_spare_slot, _model_reports_slots, _normalize_http_status,
    _normalize_usage_counts, _one_slot_host, _purpose_task, _release_side_run,
    idle_slot_only, model_request_in_flight, model_requests_in_flight, take_preempted,
)
from src.models.llm.hosts import (
    DEAD_HOST_COOLDOWN, LLMConfig, _FallbackIneligibleHTTPException, _HOST_FAIL_THRESHOLD,
    _annotate_usage_model, _call_timeout, _clear_host_dead, _dead_hosts,
    _first_token_timeout, _get_http_client, _host_fails, _host_health_lock, _host_key,
    _host_wake_seconds, _http_limits, _is_host_dead, _is_managed_stream_endpoint,
    _mark_host_dead, _model_activity, _model_activity_key, _model_actual_event,
    _reported_model_name, _retry_after_seconds, _retry_delay, _same_model_identity,
    _stream_timeout, logger, note_model_activity, seconds_since_model_activity,
)
from src.models.llm.messages import (
    LATE_SYSTEM_NOTE_PREFIX, _NO_USER_AFTER_TOOL_PROVIDERS, _OUTIS_NOTE_KEY,
    _REFERENCE_CONTEXT_BOUNDARY, _as_content_blocks, _build_anthropic_headers,
    _build_anthropic_payload, _consolidate_system_messages,
    _convert_openai_content_to_anthropic, _is_untrusted_context_content,
    _merge_consecutive_user_messages, _normalize_mistral_content, _parse_anthropic_response,
    _provider_role_order, _role_order_provider, _sanitize_llm_messages, _strict_role_order,
    _untrusted_block_closed,
)
from src.models.llm.model_list import (
    _configured_cached_model_ids, _model_ids_cache, _model_ids_cache_get,
    _model_ids_cache_key, _model_ids_cache_lock, _model_ids_cache_put, _model_list_base,
    _model_reprobe_at, _normalize_anthropic_url, _parse_model_cache, list_model_ids,
    normalize_model_id,
)
from src.models.llm.model_rules import (
    _FIXED_TEMPERATURE_MODELS, _MAX_COMPLETION_TOKENS_MODELS, _THINKING_MODEL_PATTERNS,
    _anthropic_rejects_temperature, _apply_mistral_reasoning_default,
    _default_reasoning_effort,
    _moonshot_rejects_custom_temperature, _omit_temperature, _restricts_temperature,
    _supports_thinking, _uses_max_completion_tokens,
)
from src.models.llm.providers import (
    ANTHROPIC_MODELS, OUTIS_USER_AGENT, _build_ollama_payload,
    _detect_provider, _host_match, _is_kimi_code_url,
    _is_ollama_native_url, _is_ollama_openai_compat_url, _is_self_hosted_openai_compatible,
    _normalize_ollama_url, _normalize_openai_chat_url, _ollama_api_root,
    _ollama_normalize_messages, _ollama_normalize_tool_messages, _parse_ollama_response,
    apply_kimi_code_headers,
    httpx_get_kimi_aware, httpx_post_kimi_aware, httpx_post_kimi_aware_async,
)
from src.models.llm.request_shape import (
    ExplicitTemperature, _CACHE_AFFINITY, _COLD_PROBE_FAILED, _LM_STUDIO_PROBING,
    _LM_STUDIO_SERVERS, _NINFER_PRESET_FIELDS, _apply_deepseek_v4_reasoning_defaults,
    _apply_hosted_thinking_mode, _apply_local_cache_affinity,
    _apply_local_generation_stability, _apply_local_output_default,
    _apply_local_qwen_thinking_mode, _apply_ninfer_contract, _apply_reasoning_effort,
    _format_upstream_error, _format_upstream_error_text, _is_lm_studio_server,
    _is_local_minimax_mlx_request, _is_ninfer, _is_odysseus_qwen_native_model,
    _is_odysseus_qwen_tool_router_model, _is_openai_hosted_chat_url, _lm_studio_base,
    _lm_studio_cached, _model_disallows_reasoning_effort_with_chat_tools,
    _ninfer_fold_notes, _normalize_thinking_mode, _openai_message_text,
    _openrouter_requires_reasoning, _prime_lm_studio_probe, _prime_reasoning_probe,
    _probe_lm_studio, _provider_headers, _provider_label, _scrub_openai_chat_tool_reasoning,
    cache_affinity, current_cache_affinity, explicit_temperature, side_call_affinity,
)
from src.models.llm.stream import (
    _stream_llm_attempts, _stream_llm_inner, _stream_target_url, stream_llm,
)
from src.models.llm.stream_errors import (
    _NinferBusyRetry, _PrefillProgress, _SYMBOLIC_RATE_LIMIT_STATUSES, _busy_retry_wait,
    _chunk_is_output, _debug_llm_request_shape, _is_degenerate_stream_error,
    _native_tool_transport_rejected, _note_prompt_cache, _phase_for,
    _provider_stream_error_status, _public_host, _request_factory_error_chunk,
    _server_error_event, _stream_error_fallback_override, _stream_error_retry_after,
    _stream_error_status, _stream_error_text, _stream_error_text_for,
    _stream_failure_message, _summarize_stream_error, _usage_cached_tokens,
    provider_failure_message, stream_error_user_reason,
)
from src.models.llm.stream_text import (
    _DEGENERATE_WORD_RE, _DegenerateStreamGuard, _HARMONY_MARKERS, _HARMONY_MARKER_RE,
    _HARMONY_MAX_MARKER_LEN, _HARMONY_TOOL_ALIASES, _HARMONY_TOOL_ALIASES_REVERSE,
    _HarmonyStreamRouter, _VISIBLE_CHAT_TEMPLATE_ARTIFACT_RE, _alias_harmony_tools,
    _harmony_suffix_hold_len, _is_harmony_model, _stream_delta_event,
    _strip_visible_chat_template_artifacts, _unalias_harmony_tool_name,
)

from core.split_module import install_split_facade

install_split_facade(__name__, "src.models.llm.hosts", "src.models.llm.stream_text", "src.models.llm.gate", "src.models.llm.providers", "src.models.llm.model_rules", "src.models.llm.messages", "src.models.llm.request_shape", "src.models.llm.model_list", "src.models.llm.stream_errors", "src.models.llm.call", "src.models.llm.stream", "src.models.llm.fallback")
