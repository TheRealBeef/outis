import asyncio
import httpx
import json
import re
import threading
import time
from src.constants import (
    LLM_RETRY_AFTER_CAP_S, NINFER_THINKING_ANSWER_MIN, NINFER_THINKING_ANSWER_SHARE, NINFER_TOP_K_MAX,
)
from src.ui.branding import PROJECT_URL
from src.models.context import is_local_endpoint
from src.models.profiles import is_odysseus_merged_tools_model
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
from src.models.llm.hosts import LLMConfig, _host_key, _is_managed_stream_endpoint, logger
from src.models.llm.messages import _OUTIS_NOTE_KEY, _normalize_mistral_content
from src.models.llm.model_rules import (
    _supports_thinking, _uses_max_completion_tokens,
)
from src.models.llm.providers import (
    _host_match, _is_ollama_native_url, _is_self_hosted_openai_compatible,
)


import contextvars as _contextvars  # noqa: E402


_CACHE_AFFINITY: "_contextvars.ContextVar[Optional[str]]" = _contextvars.ContextVar(
    "outis_cache_affinity", default=None)


class cache_affinity:
    """llama.cpp slot key for LLM calls inside block (``with`` / ``async with``)."""

    def __init__(self, key: Optional[str]):
        self._key = str(key) if key else None
        self._token = None

    def __enter__(self):
        self._token = _CACHE_AFFINITY.set(self._key)
        return self

    def __exit__(self, *exc):
        try:
            _CACHE_AFFINITY.reset(self._token)
        except ValueError:
            old = self._token.old_value
            _CACHE_AFFINITY.set(None if old is _contextvars.Token.MISSING else old)
        return False

    async def __aenter__(self):
        return self.__enter__()

    async def __aexit__(self, *exc):
        return self.__exit__(*exc)


def current_cache_affinity() -> Optional[str]:
    return _CACHE_AFFINITY.get()


def side_call_affinity(kind: str, session_id: Optional[str] = None) -> cache_affinity:
    """Own slot key for side calls; keeps chat's llama.cpp slot warm."""
    key = current_cache_affinity() or (f"side:{kind}:{session_id}" if session_id else f"side:{kind}")
    return cache_affinity(key)


def _apply_local_cache_affinity(payload: Dict, url: str, session_id: Optional[str]) -> None:
    """Add llama.cpp slot-affinity hints in place; self-hosted only."""
    session_id = current_cache_affinity() or session_id
    if not session_id:
        return
    if not _is_self_hosted_openai_compatible(url):
        return
    if _is_ninfer(url, str(payload.get("model") or "")):
        return
    payload.setdefault("session_id", str(session_id))
    payload.setdefault("cache_prompt", True)


def _is_local_minimax_mlx_request(url: str, model: str) -> bool:
    """Conservative sampling for local MLX MiniMax (else reasoning loops)."""
    if not model:
        return False
    m = model.lower()
    if "minimax" not in m and "mini-max" not in m:
        return False
    try:
        from src.models.context import is_local_endpoint
        return is_local_endpoint(url)
    except Exception:
        return False


def _is_odysseus_qwen_native_model(model: str) -> bool:
    """Local Qwen 3.6/3.8 27B MLX family."""
    value = str(model or "").lower()
    return bool(re.search(r"\bqwen3(?:\.?(?:6|8))-27b-(?:mlx|fp8)(?:\b|[-_/])", value))


def _is_odysseus_qwen_tool_router_model(model: str) -> bool:
    """Local Qwen tool-router LoRAs (incl. odysseus-qwen)."""
    value = str(model or "").lower()
    return (
        "qwen38-tool-router" in value
        or "qwen35-9b-tool-router" in value
        or "qwen3.5-9b-tool-router" in value
        or "odysseus-qwen3.5-9b" in value
        or is_odysseus_merged_tools_model(value)
        or "qwen35-email" in value
        or "qwen3.5-email" in value
        or "qwen35-calendar" in value
        or "qwen3.5-calendar" in value
    )


def _openai_message_text(msg: Dict, reasoning_fallback: bool = True,
                         finish_reason: Optional[str] = None) -> str:
    """Reply text from ``choices[0].message``.

    ``reasoning_fallback=False`` returns ``""`` when content empty.
    """
    content = msg.get("content")
    reasoning = msg.get("reasoning_content") if reasoning_fallback else None
    # Reply cut by max_tokens mid-thinking is never an answer
    if str(finish_reason or "").lower() == "length" and not (
            isinstance(content, str) and content.strip()):
        reasoning = None
    if isinstance(content, list):
        text_part, thinking_part = _normalize_mistral_content(content)
        if not reasoning_fallback:
            return text_part or ""
        if thinking_part:
            return thinking_part + "\n\n" + (text_part or "")
        return text_part or reasoning or ""
    return content or reasoning or ""


def _normalize_thinking_mode(value: Optional[str]) -> str:
    mode = str(value or "").strip().lower()
    return mode if mode in {"on", "off"} else ""


def _apply_local_qwen_thinking_mode(
    payload: Dict,
    url: str,
    model: str,
    thinking_mode: Optional[str],
    headers: Optional[Dict] = None,
) -> None:
    """Qwen template reasoning switch; local Qwen only."""

    mode = _normalize_thinking_mode(thinking_mode)
    if not mode:
        return
    if not is_local_endpoint(url):
        return
    from src.models.reasoning_effort import is_ninfer_route
    if not (_supports_thinking(model) or _is_odysseus_qwen_tool_router_model(model)
            or is_ninfer_route(url, model)):
        return
    kwargs = payload.setdefault("chat_template_kwargs", {})
    if not isinstance(kwargs, dict):
        kwargs = {}
        payload["chat_template_kwargs"] = kwargs
    kwargs["enable_thinking"] = mode == "on"
    if mode == "off" and _is_lm_studio_server(url, headers):
        payload["reasoning_effort"] = "none"
    from src.models.reasoning_effort import harmonize_ninfer_payload
    harmonize_ninfer_payload(payload, url, model)


from src.constants import LM_STUDIO_PROBE_CACHE_SECONDS  # noqa: E402


_LM_STUDIO_SERVERS: Dict[str, tuple] = {}


_LM_STUDIO_PROBING: set = set()


def _lm_studio_base(url: str) -> str:
    return url.split("/v1")[0] if "/v1" in url else url.rsplit("/", 1)[0]


def _probe_lm_studio(base: str, headers: Optional[Dict] = None) -> bool:
    is_lms = False
    try:
        r = httpx.get(f"{base}/api/v0/models", timeout=3.0, headers=dict(headers or {}))
        data = r.json().get("data") if r.is_success else None
        is_lms = isinstance(data, list) and any(
            isinstance(m, dict) and ("state" in m or "loaded_context_length" in m) for m in data)
    except Exception:
        is_lms = False
    _LM_STUDIO_SERVERS[base] = (is_lms, time.monotonic())
    return is_lms


def _lm_studio_cached(base: str):
    hit = _LM_STUDIO_SERVERS.get(base)
    fresh = hit is not None and time.monotonic() - hit[1] < LM_STUDIO_PROBE_CACHE_SECONDS
    return hit, fresh


def _is_lm_studio_server(url: str, headers: Optional[Dict] = None) -> bool:
    """``url`` served by LM Studio; cached probe, never blocks loop."""
    base = _lm_studio_base(url)
    hit, fresh = _lm_studio_cached(base)
    if fresh:
        return hit[0]
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _probe_lm_studio(base, headers)
    if base not in _LM_STUDIO_PROBING:
        _LM_STUDIO_PROBING.add(base)

        def _run():
            try:
                _probe_lm_studio(base, headers)
            finally:
                _LM_STUDIO_PROBING.discard(base)
        threading.Thread(target=_run, name="lm-studio-probe", daemon=True).start()
    return bool(hit and hit[0])


async def _prime_lm_studio_probe(url: str, model: str, thinking_mode: Optional[str],
                                 headers: Optional[Dict] = None) -> None:
    """LM Studio probe off loop, only when needed."""
    if _normalize_thinking_mode(thinking_mode) != "off" or not is_local_endpoint(url):
        return
    if not (_supports_thinking(model) or _is_odysseus_qwen_tool_router_model(model)):
        return
    base = _lm_studio_base(url)
    if not _lm_studio_cached(base)[1]:
        await asyncio.to_thread(_probe_lm_studio, base, headers)


def _apply_hosted_thinking_mode(
    payload: Dict,
    provider: str,
    model: str,
    thinking_mode: Optional[str],
    url: str = "",
) -> None:
    """Shared thinking switch for hosted APIs."""
    mode = _normalize_thinking_mode(thinking_mode)
    model_id = str(model or "").lower()
    if not mode:
        return
    if provider == "openrouter":
        from src.models.reasoning_effort import thinking_off_ok
        if mode == "off" and (_openrouter_requires_reasoning(model_id) or not thinking_off_ok(url, model)):
            payload.pop("reasoning", None)
            return
        payload["reasoning"] = {"enabled": True} if mode == "on" else {"effort": "none"}
    elif provider in {"moonshot", "kimi-code"} and "kimi" in model_id:
        payload["thinking"] = {"type": "enabled" if mode == "on" else "disabled"}


def _openrouter_requires_reasoning(model: str) -> bool:
    """OpenRouter marks model reasoning-mandatory."""
    model_id = str(model or "").strip().lower().split(":", 1)[0]
    return model_id == "x-ai/grok-4.5" or model_id == "grok-4.5"


def _apply_local_generation_stability(payload: Dict, url: str, model: str) -> None:
    if _is_odysseus_qwen_tool_router_model(model) and is_local_endpoint(url):
        payload["temperature"] = 0.0
        payload["top_p"] = 1.0
        payload.setdefault("stop", ["|end", "|end|", "<|end|>", "<|im_end|>", "<|endoftext|>", "</s>"])
        if not payload.get("max_tokens") and not payload.get("max_completion_tokens"):
            payload["max_tokens"] = 1024
        return
    if _is_odysseus_qwen_native_model(model) and is_local_endpoint(url):
        payload["temperature"] = 0.0
        payload["top_p"] = 1.0
        payload["top_k"] = 0
        payload["max_tokens"] = min(int(payload.get("max_tokens") or 1024), 1024)
        return
    if not _is_local_minimax_mlx_request(url, model):
        return
    if "temperature" in payload:
        try:
            payload["temperature"] = min(float(payload.get("temperature") or 0.2), 0.2)
        except (TypeError, ValueError):
            payload["temperature"] = 0.2
    payload.setdefault("top_p", 0.9)
    payload.setdefault("top_k", 20)
    payload.setdefault("repetition_penalty", 1.12)
    payload.setdefault("repetition_context_size", 256)
    payload.setdefault("frequency_penalty", 0.08)
    payload.setdefault("frequency_context_size", 256)
    payload.setdefault("presence_penalty", 0.02)
    payload.setdefault("presence_context_size", 256)
    payload.setdefault("stop", ["<|im_end|>", "<|endoftext|>", "</s>"])
    if not payload.get("max_tokens") and not payload.get("max_completion_tokens"):
        payload["max_tokens"] = 2048


def _apply_local_output_default(payload: Dict, url: str, model: str,
                                messages: List[Dict], tools: Optional[List[Dict]] = None,
                                requested=None, *, stream: bool = True) -> None:
    """Output budget: caller's, model's fixed cap, or Auto by purpose (src/models/output_cap.py)."""
    from src.models.output_cap import apply as _apply_output_cap
    _apply_output_cap(payload, url, model, messages, tools, requested, stream=stream)


def _provider_headers(provider: str, headers: Optional[Dict] = None) -> Dict[str, str]:
    h = {"Content-Type": "application/json"}
    if isinstance(headers, dict):
        h.update(headers)
    if provider == "openrouter":
        h.setdefault("HTTP-Referer", PROJECT_URL)
        h.setdefault("X-OpenRouter-Title", "Outis")
    return h


def _provider_label(url: str) -> str:
    """Provider name for errors."""
    if not url:
        return "provider"
    if _host_match(url, "anthropic.com"): return "Anthropic"
    if _host_match(url, "ollama.com"): return "Ollama Cloud"
    if _host_match(url, "x.ai"): return "xAI"
    if _host_match(url, "openai.com"): return "OpenAI"
    if _host_match(url, "openrouter.ai"): return "OpenRouter"
    if _host_match(url, "opencode.ai/zen/go"): return "OpenCode Go"
    if _host_match(url, "opencode.ai/zen"): return "OpenCode Zen"
    if _host_match(url, "groq.com"): return "Groq"
    if _host_match(url, "featherless.ai"): return "Featherless.ai"
    if _host_match(url, "cerebras.ai"):
        return "cerebras"
    if _host_match(url, "mistral.ai"): return "Mistral"
    if _host_match(url, "deepseek.com"): return "DeepSeek"
    if _host_match(url, "nvidia.com"): return "NVIDIA"
    if _host_match(url, "googleapis.com"): return "Google"
    if _host_match(url, "together.xyz", "together.ai"): return "Together"
    if _host_match(url, "fireworks.ai"): return "Fireworks"
    if _host_match(url, "kimi.com"):
        try:
            if "/coding" in (urlparse(url).path or ""):
                return "Kimi Code"
        except Exception:
            pass
    if _is_ollama_native_url(url): return "Ollama"
    try:
        _parsed_local = urlparse(url)
        host = (_parsed_local.hostname or "").lower()
        port = _parsed_local.port
    except Exception:
        return "provider"
    if host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}:
        return "local endpoint"
    return host or "provider"


def _is_openai_hosted_chat_url(url: str) -> bool:
    try:
        parsed = urlparse(url or "")
    except Exception:
        return False
    path = (parsed.path or "").rstrip("/")
    return _host_match(url, "openai.com") and path.endswith("/chat/completions")


def _model_disallows_reasoning_effort_with_chat_tools(model: str) -> bool:
    """GPT 5.x rejects reasoning_effort + tools on chat completions."""
    m = (model or "").strip().lower()
    return bool(re.match(r"^(?:openai/)?gpt-5(?:[.\-]\d+)?(?:[-_:].*)?$", m))


def _scrub_openai_chat_tool_reasoning(payload: Dict, target_url: str, model: str) -> None:
    if not payload.get("tools"):
        return
    if not _is_openai_hosted_chat_url(target_url):
        return
    if not _model_disallows_reasoning_effort_with_chat_tools(model):
        return
    payload["reasoning_effort"] = "none"


def _apply_deepseek_v4_reasoning_defaults(
    payload: Dict,
    target_url: str,
    model: str,
    thinking_mode: Optional[str] = None,
    reasoning_effort: Optional[str] = None,
) -> None:
    """Picker effort or the model's Thinking default wins; Auto sends AUTO_REASONING_EFFORT."""
    if not _host_match(target_url, "deepseek.com"):
        return
    if not re.search(
        r"(?:^|[/_-])deepseek-v4(?:[-_/]|$)",
        str(model or ""),
        re.IGNORECASE,
    ):
        return
    if _normalize_thinking_mode(thinking_mode) == "off":
        payload["thinking"] = {"type": "disabled"}
        payload["reasoning_effort"] = "none"
        return
    if reasoning_effort:
        return
    payload.setdefault("thinking", {"type": "enabled"})
    from src.constants import AUTO_REASONING_EFFORT
    payload.setdefault("reasoning_effort", AUTO_REASONING_EFFORT)


def _apply_reasoning_effort(payload: Dict, url: str, model: str,
                            reasoning_effort: Optional[str],
                            thinking_mode: Optional[str] = None) -> None:
    """Picker effort in route's format; thinking off runs without level."""
    if not reasoning_effort and _normalize_thinking_mode(thinking_mode) != "off":
        return
    from src.models.reasoning_effort import apply_reasoning_effort
    apply_reasoning_effort(payload, url, model, reasoning_effort, thinking_mode=thinking_mode)


class ExplicitTemperature(float):
    """user-chosen temperature (float); only kind sent to NInfer."""


def explicit_temperature(value: Any) -> Optional[float]:
    """Mark ``value`` user's choice (None stays None)."""
    if value is None:
        return None
    return ExplicitTemperature(float(value))


_NINFER_PRESET_FIELDS = ("temperature", "top_p", "top_k", "min_p", "presence_penalty",
                         "frequency_penalty")


def _is_ninfer(url: str, model: str) -> bool:
    try:
        from src.models.reasoning_effort import is_ninfer_route
        return bool(is_ninfer_route(url, model))
    except Exception:
        return False


def ninfer_thinking_budget(max_tokens: Any) -> Optional[int]:
    """Thinking cap leaving the answer its share of ``max_tokens``; None = no budget."""
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int):
        return None
    room = max(NINFER_THINKING_ANSWER_MIN, int(max_tokens * NINFER_THINKING_ANSWER_SHARE))
    budget = max_tokens - room
    return budget if budget >= NINFER_THINKING_ANSWER_MIN else None


def _apply_ninfer_thinking_budget(payload: Dict) -> None:
    """NInfer-all ``thinking_budget``: a thinking request whose reasoning would eat its output cap
    closes the reasoning in time (no cut answer). Not sent with thinking off or a caller's own budget."""
    kwargs = payload.get("chat_template_kwargs") if isinstance(payload.get("chat_template_kwargs"), dict) else {}
    if payload.get("enable_thinking") is False or kwargs.get("enable_thinking") is False \
            or payload.get("thinking_budget") is not None:
        return
    budget = ninfer_thinking_budget(payload.get("max_tokens"))
    if budget:
        payload["thinking_budget"] = budget


def _live_output_shown() -> bool:
    from core import hooks
    return any(hooks.run("live.output_shown"))


def _apply_model_thinking(payload: Dict, url: str, model: str) -> None:
    """The model tab's Keep earlier thinking and thinking budget (A/B per model) win over the host's choice and the
    Auto budget; unset = as before."""
    try:
        from src.models.hosts import model_preserve_thinking_for_url, model_thinking_budget_for_url
        keep = model_preserve_thinking_for_url(url, model)
        cap = model_thinking_budget_for_url(url, model)
    except Exception:
        return
    if keep is not None:
        payload["preserve_thinking"] = keep
    kwargs = payload.get("chat_template_kwargs") if isinstance(payload.get("chat_template_kwargs"), dict) else {}
    if cap and payload.get("enable_thinking") is not False and kwargs.get("enable_thinking") is not False:
        current = payload.get("thinking_budget")
        if isinstance(current, int) and not isinstance(current, bool) and current > 0:
            payload["thinking_budget"] = min(current, cap)
        elif not isinstance(payload.get("max_tokens"), int):
            payload["thinking_budget"] = cap


def json_schema_format(name: str, schema: Dict[str, Any]) -> Dict[str, Any]:
    """``response_format`` for ``llm_call_async``: answer constrained to ``schema``."""
    return {"type": "json_schema", "json_schema": {"name": name, "schema": schema}}


def _apply_ninfer_contract(payload: Dict, url: str, model: str, *, stream: bool, chosen=()) -> bool:
    """Make payload NInfer-safe (sampling, 400-prone fields); True on NInfer routes. ``chosen``: the model's own
    generation settings, sent even without a temperature."""
    if not _is_ninfer(url, model):
        return False
    temperature = payload.get("temperature")
    explicit = isinstance(temperature, ExplicitTemperature) or (
        isinstance(temperature, (int, float)) and not isinstance(temperature, bool)
        and float(temperature) != float(LLMConfig.DEFAULT_TEMPERATURE))
    if not explicit:
        for key in _NINFER_PRESET_FIELDS:
            if key not in chosen:
                payload.pop(key, None)
    if isinstance(payload.get("top_k"), (int, float)) and payload["top_k"] > NINFER_TOP_K_MAX:
        payload["top_k"] = NINFER_TOP_K_MAX
    if stream:
        payload["return_progress"] = True
        if _live_output_shown():
            payload["timings_per_token"] = True
    _apply_ninfer_thinking_budget(payload)
    from src.models.reasoning_effort import ninfer_preserve_thinking
    payload["preserve_thinking"] = bool(ninfer_preserve_thinking(url, model))
    _apply_model_thinking(payload, url, model)
    dropped = []
    choice = payload.get("tool_choice")
    if choice == "required" and len(payload.get("tools") or []) != 1:
        payload["tool_choice"] = "auto"
        dropped.append("tool_choice=required->auto")
    from src.models.reasoning_effort import structured_output_ok
    fmt = payload.get("response_format")
    if fmt is not None and not (isinstance(fmt, dict) and fmt.get("type") == "text") \
            and not structured_output_ok(url, model):
        payload.pop("response_format")
        dropped.append("response_format")
    if payload.get("n") not in (None, 1):
        payload.pop("n")
        dropped.append("n")
    if payload.get("logprobs"):
        payload.pop("logprobs")
        dropped.append("logprobs")
    if payload.get("top_logprobs"):
        payload.pop("top_logprobs")
        dropped.append("top_logprobs")
    if payload.get("repetition_penalty") not in (None, 1, 1.0):
        payload.pop("repetition_penalty")
        dropped.append("repetition_penalty")
    messages = payload.get("messages")
    if isinstance(messages, list) and any(
            isinstance(m, dict) and m.get("name") and m.get("role") != "tool" for m in messages):
        payload["messages"] = [
            {k: v for k, v in m.items() if k != "name"}
            if isinstance(m, dict) and m.get("role") != "tool" and "name" in m else m
            for m in messages]
        dropped.append("message name")
    if dropped:
        logger.info("[ninfer] %s: not sent (the server answers 400 for them): %s",
                    _host_key(url), ", ".join(dropped))
    return True


def _ninfer_fold_notes(messages: List[Dict], url: str, model: str) -> List[Dict]:
    """NInfer late note after tool result joins tool message, only with preserve_thinking off: there a new user row
    would make the template drop the turn's earlier reasoning. With it on (append-only replay) the note
    stays its own row: folding it rewrote the tool row the previous request ended with."""
    if not any(m.get(_OUTIS_NOTE_KEY) for m in messages if isinstance(m, dict)):
        return messages
    if not _is_ninfer(url, model):
        return messages
    from src.models.reasoning_effort import ninfer_preserve_thinking
    if ninfer_preserve_thinking(url, model):
        return messages
    out: List[Dict] = []
    for m in messages:
        content = m.get("content")
        if (m.get(_OUTIS_NOTE_KEY) and m.get("role") == "user" and isinstance(content, str)
                and out and out[-1].get("role") == "tool"):
            tool = dict(out[-1])
            prev = tool.get("content")
            if isinstance(prev, list):
                tool["content"] = list(prev) + [{"type": "text", "text": content}]
            else:
                tool["content"] = "\n\n".join(p for p in (str(prev or ""), content) if p)
            out[-1] = tool
            continue
        out.append(m)
    return out


async def _prime_reasoning_probe(url: str, model: str, reasoning_effort: Optional[str],
                                 headers: Optional[Dict] = None, *,
                                 thinking_mode: Optional[str] = None) -> None:
    """Probe effort support before payload build (cached, cold URLs too)."""
    from src.models.reasoning_effort import probe_reasoning_support
    if reasoning_effort or _normalize_thinking_mode(thinking_mode) == "off":
        try:
            await probe_reasoning_support(url, model, headers)
        except Exception:
            pass
        return
    try:
        from src.models.reasoning_effort import _is_host_url, _is_local, cached_evidence
        if not url or cached_evidence(url, model) is not None or not (_is_local(url) or _is_host_url(url)):
            return
    except Exception:
        return
    from src.constants import REASONING_COLD_PROBE_RETRY_SECONDS, REASONING_COLD_PROBE_TIMEOUT_SECONDS
    key = (str(url), str(model or ""))
    failed_at = _COLD_PROBE_FAILED.get(key)
    if failed_at is not None and time.monotonic() - failed_at < REASONING_COLD_PROBE_RETRY_SECONDS:
        return
    try:
        found = await asyncio.wait_for(probe_reasoning_support(url, model, headers),
                                       REASONING_COLD_PROBE_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        found = None
    except Exception:
        found = None
    if found is None:
        _COLD_PROBE_FAILED[key] = time.monotonic()
    else:
        _COLD_PROBE_FAILED.pop(key, None)


_COLD_PROBE_FAILED: Dict[tuple, float] = {}


def _format_upstream_error(status: int, body: bytes | str, url: str,
                           retry_after: Optional[float] = None) -> str:
    """Upstream HTTP error -> readable sentence; non-JSON body one short line only."""
    msg = _format_upstream_error_text(status, body, url)
    if retry_after is not None and retry_after > LLM_RETRY_AFTER_CAP_S:
        msg = msg.rstrip() + f" Retry after about {int(round(retry_after))} s."
    return msg


def _format_upstream_error_text(status: int, body: bytes | str, url: str) -> str:
    if isinstance(body, bytes):
        try:
            body = body.decode("utf-8", errors="replace")
        except Exception:
            body = str(body)
    provider = _provider_label(url)
    detail = ""
    try:
        j = json.loads(body) if body else {}
        if isinstance(j, dict):
            err = j.get("error") or j
            if isinstance(err, dict):
                detail = (err.get("message") or err.get("detail") or "").strip()
            elif isinstance(err, str):
                detail = err.strip()
    except Exception:
        lines = (body or "").strip().splitlines()
        first = lines[0].strip() if lines else ""
        detail = first if (len(lines) == 1 and len(first) <= 120 and "<" not in first
                           and ">" not in first) else ""
    detail = detail[:240]

    if status in (401, 403):
        msg = f"{provider} rejected the API key"
        if status == 403:
            msg = f"{provider} denied access (403)"
        if detail:
            msg += f" — {detail}"
        msg += ". Check Model Endpoints → {} and re-paste the key.".format(provider)
        return msg
    if status == 404:
        return f"{provider} returned 404 — check the base URL and model name." + (f" ({detail})" if detail else "")
    if status == 429:
        return f"{provider} rate-limited the request (429)." + (f" {detail}" if detail else "")
    if status >= 500:
        return f"{provider} is having an outage (HTTP {status})." + (f" {detail}" if detail else "")
    return f"{provider} returned HTTP {status}" + (f": {detail}" if detail else "")
