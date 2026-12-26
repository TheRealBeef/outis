import json
import os
from core.sse import format_sse
from typing import Any, Dict, Optional
from src.models.llm.gate import _gate_workload, _normalize_http_status
from src.models.llm.hosts import LLMConfig, _host_key, _retry_delay, logger


def stream_error_user_reason(chunk: str) -> str:
    """server-written ``user_reason`` of error chunk; never provider body."""
    text = str(chunk or "")
    if not text.startswith("event: error"):
        return ""
    for line in text.splitlines():
        if line.startswith("data:"):
            try:
                data = json.loads(line[5:].strip())
            except (TypeError, ValueError):
                return ""
            value = data.get("user_reason") if isinstance(data, dict) else ""
            return value if isinstance(value, str) else ""
    return ""


def provider_failure_message(status, reason: str = "") -> str:
    """user-facing line for failed request; server reason beats HTTP status."""
    reason = " ".join(str(reason or "").split())
    if len(reason) > 240:
        reason = reason[:239].rstrip() + "…"
    if reason:
        return "Model request failed: " + reason
    return f"Model request failed (HTTP {status})" if status is not None else "Model request failed"


def _stream_error_text(chunk: Optional[str]) -> str:
    """Provider error text of ``event: error`` chunk, else ""."""
    text = str(chunk or "")
    if not text.startswith("event: error"):
        return ""
    parts = []
    for line in text.splitlines():
        if not line.startswith("data:"):
            continue
        body = line[5:].strip()
        try:
            payload = json.loads(body)
        except (TypeError, ValueError):
            if body:
                parts.append(body)
            continue
        if not isinstance(payload, dict):
            continue
        for key in ("text", "error", "raw", "message", "detail"):
            value = payload.get(key)
            if isinstance(value, dict):
                value = json.dumps(value, ensure_ascii=False)
            if isinstance(value, str) and value and value not in parts:
                parts.append(value)
    return "\n".join(parts) or text


def _chunk_is_output(chunk: str) -> bool:
    """Chunk the caller shows (text, reasoning, tool calls)."""
    if not str(chunk or "").startswith("data: {"):
        return False
    try:
        data = json.loads(chunk[6:])
    except (TypeError, ValueError):
        return False
    return isinstance(data, dict) and (
        bool(data.get("delta")) or data.get("type") in {"tool_calls", "tool_call_delta"}
    )


class _NinferBusyRetry(Exception):
    """NInfer 429 / 503 before output; wait ``wait`` s, resend (``loading``: 503 model_loading)."""

    def __init__(self, wait: float, status: int, loading: bool = False, first: bool = False):
        super().__init__(f"busy ({status})")
        self.wait = float(wait)
        self.status = int(status)
        self.loading = bool(loading)
        self.first = bool(first)


def _busy_retry_wait(attempt: int, retry_after: Optional[float]) -> Optional[float]:
    """Busy-host backoff before attempt ``attempt + 1``; None = stop. NInfer's own Retry-After
    (at most 60 s) is clamped to the cap, not a reason to stop."""
    if attempt >= LLMConfig.MAX_RETRIES:
        return None
    return _retry_delay(attempt, retry_after, clamp=True)


def _cache_session_key(payload: Any, session_id: Optional[str]) -> Optional[str]:
    """prompt-cache stats key: the affinity sent, else the call's own (NInfer gets none)."""
    sent = payload.get("session_id") if isinstance(payload, dict) else None
    if sent:
        return str(sent)
    from src.models.llm.request_shape import current_cache_affinity
    key = current_cache_affinity() or session_id
    return str(key) if key else None


def _note_prompt_cache(target_url: str, model: str, workload: Optional[str], session: Optional[str],
                       timings: Any) -> bool:
    """Llama.cpp-style ``timings`` (llama.cpp, NInfer) -> prompt-cache stats; True once recorded. Never raises."""
    try:
        from src.models import prompt_cache_stats
        return prompt_cache_stats.record(_host_key(target_url), model, _gate_workload(workload),
                                         session, timings) is not None
    except Exception:
        logger.debug("prompt-cache stat skipped", exc_info=True)
        return False


def _usage_cached_tokens(usage: Dict, timings: Any) -> Optional[int]:
    """prefix-cache prompt tokens (``cached_tokens`` or ``timings.cache_n``), else None."""
    details = usage.get("prompt_tokens_details") if isinstance(usage, dict) else None
    for value in ((details or {}).get("cached_tokens") if isinstance(details, dict) else None,
                  timings.get("cache_n") if isinstance(timings, dict) else None):
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
            return int(value)
    return None


def _stream_error_text_for(err: Any) -> str:
    """In-band stream error message; context overflow keeps code (src/models/generation_budget.py)."""
    if not isinstance(err, dict):
        return str(err)
    text = str(err.get("message") or "")
    if err.get("code") == "context_length_exceeded":
        return ((text + " " if text else "") + "(context_length_exceeded: the prompt is longer "
                "than the model's context window; compact the chat or give the host a larger window)")
    return text


class _PrefillProgress:
    """Ninfer stream -> turn status phrase (queued, prompt N%, writing tok/s) + prefill log."""

    def __init__(self, url: str):
        self._url = url
        self._logged = -1
        self.phase = None

    def _call(self, name: str, *args) -> None:
        if self.phase is not None:
            try:
                getattr(self.phase, name)(*args)
            except Exception:
                logger.debug("stream phase %s skipped", name, exc_info=True)

    def line(self) -> None:
        self._call("line")

    def update(self, progress: Dict) -> None:
        try:
            total = int(progress.get("total") or 0)
            cache = int(progress.get("cache") or 0)
            processed = int(progress.get("processed") or 0)
        except (TypeError, ValueError):
            return
        if total <= 0:
            return
        self._call("progress", progress)
        todo = max(0, total - cache)
        pct = 100 if todo == 0 else max(0, min(100, int((processed - cache) * 100 / todo)))
        if pct // 25 != self._logged:
            self._logged = pct // 25
            logger.info("[llm] %s prefill %s%% (%s/%s tokens, %s cached)",
                        _host_key(self._url), pct, processed, total, cache)

    def prefill_done(self) -> None:
        """Output arrived: the prompt is read (writing phase follows from ``output``)."""
        self._call("read")

    def output(self, timings: Dict, choices: Any) -> None:
        if self.phase is None:
            return
        delta = choices[0].get("delta") if choices and isinstance(choices[0], dict) else None
        thinking = isinstance(delta, dict) and bool(delta.get("reasoning_content") or delta.get("reasoning")) \
            and not delta.get("content")
        self._call("output", timings, thinking)

    def done(self) -> None:
        self._call("done")


def _phase_for(url: str):
    """turn-status phase tracker for a NInfer stream; None off-turn. Never raises."""
    try:
        from src.agent import turn_status as _turn_status
        return _turn_status.stream_phase(url)
    except Exception:
        logger.debug("stream phase off", exc_info=True)
        return None


def _server_error_event(payload: dict, user_reason: str) -> str:
    """server-written error chunk with ``user_reason``."""
    return format_sse({**payload, "user_reason": user_reason}, event="error")


def _public_host(url: str) -> str:
    """Scheme://host[:port] without userinfo."""
    from urllib.parse import urlsplit
    try:
        s = urlsplit(url or "")
        host = s.hostname or ""
        port = s.port
    except ValueError:
        return "the model server"
    if not (s.scheme and host):
        return "the model server"
    if ":" in host:
        host = f"[{host}]"
    return f"{s.scheme}://{host}" + (f":{port}" if port else "")


def _stream_failure_message(error: BaseException) -> str:
    """Generic client text for unexpected stream failure; raw logged server-side."""
    return f"Model stream failed ({type(error).__name__})"


def _summarize_stream_error(err_chunk: Optional[str]) -> str:
    """Short reason from error chunk for fallback notice; generic on parse fail."""
    if not err_chunk:
        return "primary model failed"
    try:
        for line in err_chunk.split("\n"):
            if line.startswith("data: "):
                j = json.loads(line[6:])
                txt = j.get("text") or j.get("error") or ""
                status = j.get("status")
                msg = (f"HTTP {status}: " if status else "") + str(txt)
                return msg[:200].strip() or "primary model failed"
    except Exception:
        pass
    return "primary model failed"


def _stream_error_retry_after(err_chunk: Optional[str]) -> Optional[float]:
    """``retry_after`` of SSE error chunk, else None."""
    if not err_chunk:
        return None
    try:
        for line in err_chunk.split("\n"):
            if line.startswith("data: "):
                value = json.loads(line[6:]).get("retry_after")
                return None if value is None else max(0.0, float(value))
    except (TypeError, ValueError, AttributeError):
        return None
    return None


def _stream_error_status(err_chunk: Optional[str]) -> Optional[int]:
    """Integer status from SSE error chunk."""

    if not err_chunk:
        return None
    try:
        for line in err_chunk.split("\n"):
            if not line.startswith("data: "):
                continue
            status = json.loads(line[6:]).get("status")
            return _normalize_http_status(status)
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    return None


def _stream_error_fallback_override(err_chunk: Optional[str]) -> Optional[bool]:
    """Adapter's explicit eligibility decision."""

    if not err_chunk:
        return None
    try:
        for line in err_chunk.split("\n"):
            if not line.startswith("data: "):
                continue
            value = json.loads(line[6:]).get("fallback_eligible")
            return value if isinstance(value, bool) else None
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    return None


def _is_degenerate_stream_error(err_chunk: Optional[str]) -> bool:
    text = _stream_error_text(err_chunk).lower()
    return "stopped generation:" in text and "started repeating tokens" in text


def _debug_llm_request_shape(payload: Dict, *, provider: str, target_url: str) -> None:
    """Structural request fingerprint when enabled; never prompts, images, headers."""
    if os.getenv("OUTIS_DEBUG_LLM_SHAPE", "").strip().lower() not in {"1", "true", "yes", "on"}:
        return
    messages = payload.get("messages") or []
    shapes = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        blocks = content if isinstance(content, list) else []
        images = [b for b in blocks if isinstance(b, dict) and b.get("type") == "image_url"]
        image_chars = 0
        for block in images:
            url = ((block.get("image_url") or {}).get("url") or "")
            if isinstance(url, str) and "," in url:
                image_chars += len(url.split(",", 1)[1])
        shapes.append({
            "role": message.get("role"),
            "content_type": type(content).__name__,
            "text_chars": len(content) if isinstance(content, str) else sum(
                len(str(b.get("text") or "")) for b in blocks if isinstance(b, dict)
            ),
            "blocks": [b.get("type") for b in blocks if isinstance(b, dict)],
            "image_count": len(images),
            "image_base64_chars": image_chars,
            "tool_calls": len(message.get("tool_calls") or []),
        })
    logger.info(
        "[llm-shape] provider=%s target=%s messages=%s tools=%s top_keys=%s shapes=%s",
        provider, _host_key(target_url), len(messages), len(payload.get("tools") or []),
        sorted(str(key) for key in payload if key not in {"messages", "tools"}), shapes,
    )


def _native_tool_transport_rejected(err_chunk: Optional[str]) -> bool:
    """Provider rejects tool-call transport."""

    text = _stream_error_text(err_chunk).lower()
    if not text:
        return False
    explicit_markers = (
        "enable-auto-tool-choice",
        "tool-call-parser",
        "tool_call_parser",
        "tool choice is not supported",
        "tool_choice is not supported",
        "tools are not supported",
        "function calling is not supported",
        "function_calling is not supported",
    )
    return any(marker in text for marker in explicit_markers)


def _request_factory_error_chunk(error: Exception, status: Optional[int]) -> str:
    """Route prep failure -> safe SSE error."""

    wire_status = status if status is not None else 500
    payload = {
        "error": f"Model request preparation failed (HTTP {wire_status})",
        "status": wire_status,
    }
    override = getattr(error, "fallback_eligible", None)
    if isinstance(override, bool):
        payload["fallback_eligible"] = override
    elif status is None:
        # internal failure never availability fallback despite 500
        payload["fallback_eligible"] = False
    return format_sse(payload, event="error")


# symbolic rate-limit statuses; other symbols fail closed
_SYMBOLIC_RATE_LIMIT_STATUSES = frozenset({
    "RATE_LIMITED",
    "RATE_LIMIT_EXCEEDED",
    "RESOURCE_EXHAUSTED",
})


def _provider_stream_error_status(error, *, default: int = 400) -> int:
    """Classify structured stream errors; only explicit transient markers eligible."""

    if isinstance(error, dict):
        saw_explicit_status = False
        symbolic_rate_limited = False
        for key in ("status", "status_code", "http_status", "code"):
            if key not in error:
                continue
            value = error.get(key)
            if value is None:
                continue
            if key != "code":
                saw_explicit_status = True
            if (
                key == "status"
                and isinstance(value, str)
                and value.strip().upper() in _SYMBOLIC_RATE_LIMIT_STATUSES
            ):
                # only when no numeric status follows (e.g. code=401 wins)
                symbolic_rate_limited = True
                continue
            status = _normalize_http_status(value)
            if status is not None:
                return status
        if symbolic_rate_limited:
            return 429
        if saw_explicit_status:
            return default
        from src.constants import NINFER_ERROR_CODE_STATUS
        for key in ("code", "type"):
            mapped = NINFER_ERROR_CODE_STATUS.get(str(error.get(key) or "").strip().lower())
            if mapped:
                return mapped
        marker = " ".join(str(error.get(key) or "") for key in ("type", "code", "message")).lower()
    else:
        marker = str(error or "").lower()

    if "insufficient_quota" in marker or "billing" in marker:
        return 402
    if any(token in marker for token in ("authentication", "unauthorized", "invalid api key", "invalid_api_key")):
        return 401
    if any(token in marker for token in ("permission", "forbidden")):
        return 403
    if any(token in marker for token in ("not_found", "not found", "unknown model")):
        return 404
    if any(token in marker for token in ("invalid_request", "invalid request", "unsupported", "malformed", "bad request")):
        return 400
    if any(token in marker for token in ("rate_limit", "rate limit", "too many requests")):
        return 429
    if any(token in marker for token in ("overloaded", "over capacity")):
        return 529
    if any(token in marker for token in ("timeout", "timed out")):
        return 504
    if any(token in marker for token in ("api_error", "server_error", "server error", "internal error", "temporarily unavailable")):
        return 500

    return default
