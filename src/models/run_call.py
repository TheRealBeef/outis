"""
Caller's sampling fields go to the provider where its API has them; fields the request shape drops come back
in ``ignored``. Native tool calls, finish reason and usage are returned, not only text.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import httpx

from src.models.llm.hosts import _get_http_client, logger
from src.models.llm.messages import (
    _build_anthropic_headers, _build_anthropic_payload, _consolidate_system_messages, _sanitize_llm_messages,
)
from src.models.llm.model_list import _normalize_anthropic_url
from src.models.llm.model_rules import _omit_temperature, _uses_max_completion_tokens
from src.models.llm.providers import (
    _build_ollama_payload, _detect_provider, _is_self_hosted_openai_compatible, _normalize_ollama_url,
    _normalize_openai_chat_url, httpx_post_kimi_aware_async,
)
from src.models.llm.request_shape import (
    _apply_ninfer_contract, _format_upstream_error, _provider_headers, explicit_temperature,
)
from src.models.llm.stream import new_call_id

SAMPLING_FIELDS = ("temperature", "top_p", "top_k", "min_p", "repeat_penalty", "stop", "max_tokens")
_OPENAI_KEYS = {"temperature": "temperature", "top_p": "top_p", "stop": "stop", "max_tokens": "max_tokens"}
_LOCAL_EXTRA_KEYS = {"top_k": "top_k", "min_p": "min_p", "repeat_penalty": "repeat_penalty"}
_ANTHROPIC_KEYS = {"temperature": "temperature", "top_p": "top_p", "top_k": "top_k", "stop": "stop_sequences",
                   "max_tokens": "max_tokens"}
_OLLAMA_KEYS = {"temperature": "temperature", "top_p": "top_p", "top_k": "top_k", "min_p": "min_p",
                "repeat_penalty": "repeat_penalty", "stop": "stop", "max_tokens": "num_predict"}


class RunBackendError(Exception):
    """Provider refused or failed the call."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class RunReply:
    text: str = ""
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    finish_reason: str = "stop"
    usage: Dict[str, int] = field(default_factory=lambda: {"prompt_tokens": 0, "completion_tokens": 0})
    model: str = ""


def provider_accepts_pdf(url: str, model: str) -> bool:
    """Route takes a PDF as is: Anthropic document blocks, OpenAI-hosted file parts."""
    provider = _detect_provider(url)
    if provider == "anthropic":
        return True
    from src.models.llm.request_shape import _is_openai_hosted_chat_url
    return _is_openai_hosted_chat_url(_normalize_openai_chat_url(url)) if provider == "openai" else False


def pdf_part(url: str, filename: str, b64: str) -> Dict[str, Any]:
    """Message content part carrying a PDF in the route's own shape."""
    if _detect_provider(url) == "anthropic":
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}}
    return {"type": "file", "file": {"filename": filename or "document.pdf",
                                     "file_data": f"data:application/pdf;base64,{b64}"}}


def _set(payload: Dict, keys: Dict[str, str], sampling: Dict[str, Any]) -> None:
    for name, key in keys.items():
        if sampling.get(name) is not None:
            payload[key] = sampling[name]


def shape_request(url: str, model: str, messages: List[Dict], tools: Optional[List[Dict]],
                  sampling: Dict[str, Any], headers: Optional[Dict] = None):
    """``(target_url, headers, payload, ignored)``; ``ignored`` = sampling fields the payload doesn't carry."""
    sampling = {k: v for k, v in (sampling or {}).items() if k in SAMPLING_FIELDS and v is not None}
    provider = _detect_provider(url)
    msgs = _consolidate_system_messages(_sanitize_llm_messages(messages))
    sent: set = set()
    if provider == "anthropic":
        target = _normalize_anthropic_url(url)
        h = _build_anthropic_headers(headers)
        payload = _build_anthropic_payload(model, msgs, sampling.get("temperature"),
                                           sampling.get("max_tokens") or 0, tools=tools)
        _set(payload, {k: v for k, v in _ANTHROPIC_KEYS.items() if k not in ("temperature", "max_tokens")}, sampling)
        sent = {k for k, v in _ANTHROPIC_KEYS.items() if v in payload}
    elif provider == "ollama":
        target = _normalize_ollama_url(url)
        h = {"Content-Type": "application/json", **(headers or {})}
        payload = _build_ollama_payload(model, msgs, sampling.get("temperature"), sampling.get("max_tokens") or 0,
                                        stream=False, tools=tools)
        options = payload.setdefault("options", {})
        _set(options, _OLLAMA_KEYS, sampling)
        sent = {k for k, v in _OLLAMA_KEYS.items() if v in options}
    else:
        target = _normalize_openai_chat_url(url)
        h = _provider_headers(provider, headers)
        payload = {"model": model, "messages": msgs}
        keys = dict(_OPENAI_KEYS)
        if _uses_max_completion_tokens(model):
            keys["max_tokens"] = "max_completion_tokens"
        if _is_self_hosted_openai_compatible(url):
            keys.update(_LOCAL_EXTRA_KEYS)
        _set(payload, keys, sampling)
        if "temperature" in payload:
            payload["temperature"] = explicit_temperature(payload["temperature"])
        if _omit_temperature(provider, model):
            payload.pop("temperature", None)
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        _apply_ninfer_contract(payload, url, model, stream=False)
        sent = {k for k, v in keys.items() if v in payload}
    ignored = [k for k in SAMPLING_FIELDS if k in sampling and k not in sent]
    return target, h, payload, ignored


def _finish(value: Any) -> str:
    value = str(value or "").lower()
    if value in ("length", "max_tokens"):
        return "length"
    if value in ("tool_calls", "tool_use", "function_call"):
        return "tool_calls"
    return "stop"


def parse_reply(provider: str, data: Dict[str, Any], model: str) -> RunReply:
    reply = RunReply(model=str(data.get("model") or model))
    if provider == "anthropic":
        for block in data.get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                reply.text += block.get("text") or ""
            elif block.get("type") == "tool_use":
                reply.tool_calls.append({"id": block.get("id") or new_call_id(), "name": block.get("name") or "",
                                         "arguments": json.dumps(block.get("input") or {})})
        reply.finish_reason = _finish(data.get("stop_reason"))
        usage = data.get("usage") or {}
        reply.usage = {"prompt_tokens": int(usage.get("input_tokens") or 0),
                       "completion_tokens": int(usage.get("output_tokens") or 0)}
    elif provider == "ollama":
        message = data.get("message") or {}
        reply.text = message.get("content") or data.get("response") or ""
        for call in message.get("tool_calls") or []:
            fn = call.get("function") or {}
            args = fn.get("arguments")
            reply.tool_calls.append({"id": call.get("id") or new_call_id(), "name": fn.get("name") or "",
                                     "arguments": args if isinstance(args, str) else json.dumps(args or {})})
        reply.finish_reason = _finish(data.get("done_reason"))
        reply.usage = {"prompt_tokens": int(data.get("prompt_eval_count") or 0),
                       "completion_tokens": int(data.get("eval_count") or 0)}
    else:
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(p.get("text") or "" for p in content if isinstance(p, dict))
        reply.text = content or ""
        for call in message.get("tool_calls") or []:
            fn = call.get("function") or {}
            args = fn.get("arguments")
            reply.tool_calls.append({"id": call.get("id") or new_call_id(), "name": fn.get("name") or "",
                                     "arguments": args if isinstance(args, str) else json.dumps(args or {})})
        reply.finish_reason = _finish(choice.get("finish_reason"))
        usage = data.get("usage") or {}
        reply.usage = {"prompt_tokens": int(usage.get("prompt_tokens") or 0),
                       "completion_tokens": int(usage.get("completion_tokens") or 0)}
    if reply.tool_calls:
        reply.finish_reason = "tool_calls"
    return reply


async def run_completion(url: str, model: str, messages: List[Dict], *, headers: Optional[Dict] = None,
                         tools: Optional[List[Dict]] = None, sampling: Optional[Dict[str, Any]] = None,
                         timeout: float = 300) -> tuple[RunReply, List[str]]:
    """One call -> ``(reply, ignored sampling fields)``. Timeouts propagate (caller maps them)."""
    target, h, payload, ignored = shape_request(url, model, messages, tools, sampling or {}, headers)
    provider = _detect_provider(url)
    started = time.monotonic()
    try:
        r = await httpx_post_kimi_aware_async(_get_http_client(), target, h, json=payload,
                                              timeout=httpx.Timeout(timeout, connect=min(timeout, 20)))
    except httpx.TimeoutException:
        raise
    except httpx.HTTPError as exc:
        raise RunBackendError(502, f"Cannot reach the model host: {type(exc).__name__}") from exc
    logger.info("Run call to %s: HTTP %s in %.2fs", target, r.status_code, time.monotonic() - started)
    if not r.is_success:
        raise RunBackendError(r.status_code, _format_upstream_error(r.status_code, r.text, target, None))
    try:
        data = r.json()
    except ValueError as exc:
        raise RunBackendError(502, "Model host sent no JSON") from exc
    if isinstance(data, dict) and data.get("error"):
        err = data["error"]
        raise RunBackendError(502, str(err.get("message") if isinstance(err, dict) else err)[:500])
    if not isinstance(data, dict):
        raise RunBackendError(502, "Model host sent an unexpected reply")
    return parse_reply(provider, data, model), ignored
