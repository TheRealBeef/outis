import asyncio
import httpx
import ipaddress
import logging
import os
import threading
import time
import weakref
from core.sse import format_sse
from fastapi import HTTPException
from src.models.context import is_local_endpoint
from typing import Dict, Optional
from urllib.parse import urlparse


logger = logging.getLogger("src.models.llm_core")


def _is_managed_stream_endpoint(url: str) -> bool:
    """Host we control enough to watchdog (incl. ``api``-marked private GPU URLs)."""
    if is_local_endpoint(url):
        return True
    try:
        host = (urlparse(url).hostname or "").lower().rstrip(".")
        address = ipaddress.ip_address(host)
        return address.is_private or address in ipaddress.ip_network("100.64.0.0/10")
    except ValueError:
        return False


from src.constants import (  # noqa: E402
    LLM_MAX_RETRIES as _LLM_MAX_RETRIES, LLM_RETRY_AFTER_CAP_S, LLM_RETRY_BACKOFF_CAP_S,
    LLM_RETRY_DELAY_S as _LLM_RETRY_DELAY_S,
)


def _retry_after_seconds(response) -> Optional[float]:
    """Retry-After seconds (seconds or HTTP date) for 429/503, else None."""
    try:
        raw = str(response.headers.get("retry-after") or "").strip()
    except Exception:
        return None
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        return max(0.0, parsedate_to_datetime(raw).timestamp() - time.time())
    except Exception:
        return None


def _retry_delay(attempt: int, retry_after: Optional[float] = None, *, clamp: bool = False) -> Optional[float]:
    """Delay before retry ``attempt + 1``: Retry-After or jittered backoff.

    Retry-After past cap: None (give up), or the cap with ``clamp`` (NInfer: own hint, at most 60 s).
    """
    import random
    if retry_after is not None:
        if retry_after > LLM_RETRY_AFTER_CAP_S:
            return float(LLM_RETRY_AFTER_CAP_S) if clamp else None
        return float(retry_after)
    base = min(LLMConfig.RETRY_DELAY * (2 ** max(0, attempt - 1)), LLM_RETRY_BACKOFF_CAP_S)
    return base / 2 + random.uniform(0, base / 2)


class LLMConfig:
    DEFAULT_TIMEOUT = 30
    DEFAULT_TEMPERATURE = 1.0
    DEFAULT_MAX_TOKENS = 32768
    MAX_RETRIES = _LLM_MAX_RETRIES
    RETRY_DELAY = _LLM_RETRY_DELAY_S
    STREAM_TIMEOUT = 300
    CONNECT_TIMEOUT = float(os.getenv('LLM_CONNECT_TIMEOUT', '10') or '10')


class _FallbackIneligibleHTTPException(HTTPException):
    """HTTP-shaped failure that never advances route chain."""

    fallback_eligible = False


def _call_timeout(read_timeout) -> httpx.Timeout:
    """Non-streaming timeout."""
    return httpx.Timeout(connect=LLMConfig.CONNECT_TIMEOUT, read=float(read_timeout), write=10.0, pool=5.0)


def _stream_timeout(read_timeout) -> httpx.Timeout:
    """Streaming timeout."""
    return httpx.Timeout(connect=LLMConfig.CONNECT_TIMEOUT, read=float(read_timeout), write=30.0, pool=5.0)


def _first_token_timeout(url: str, stream_timeout: int) -> float:
    """first-event budget for local streams (``first_token_timeout_seconds``; 0 = off)."""
    if not _is_managed_stream_endpoint(url):
        return 0.0
    from src.settings.specs import read
    budget = float(read("first_token_timeout_seconds"))
    wake = _host_wake_seconds(url)
    if wake and budget > 0:
        budget = max(budget, wake)
    return max(0.0, min(budget, float(stream_timeout)))


def _ninfer_error_code(raw) -> str:
    """NInfer error body ``error.code`` ("" when none / not JSON)."""
    import json
    try:
        err = json.loads(raw).get("error")
    except (TypeError, ValueError, AttributeError):
        return ""
    code = err.get("code") if isinstance(err, dict) else None
    return code if isinstance(code, str) else ""


def _model_load_budget_seconds() -> float:
    """Longest wait for an NInfer model load (router load or server warm-up)."""
    from src.constants import NINFER_MODEL_LOAD_WAIT_SECONDS
    return float(NINFER_MODEL_LOAD_WAIT_SECONDS)


def _model_loading_retry_wait(retry_after: Optional[float], waited: float) -> Optional[float]:
    """NInfer 503 ``model_loading``: poll at its Retry-After (capped) within the model-load budget; None = budget
    spent."""
    left = _model_load_budget_seconds() - max(0.0, float(waited or 0.0))
    if left <= 0:
        return None
    return min(_retry_delay(1, retry_after, clamp=True), left)


def _model_load_seconds(url: str, model: str) -> float:
    """NInfer router wait for a model not loaded (nothing is sent while it loads); 0 = none."""
    if not model:
        return 0.0
    try:
        from src.models.hosts import cached_model_state_for_url
        state = cached_model_state_for_url(url, model)
    except Exception:
        return 0.0
    if state in (None, "loaded", "sleeping"):
        return 0.0
    return _model_load_budget_seconds()


def _host_wake_seconds(url: str) -> float:
    """Host wake timeout seconds (0 = none)."""
    try:
        from src.models.hosts import host_option_for_url
        return float(host_option_for_url(url, "wake_timeout_seconds") or 0)
    except Exception:
        return 0.0


DEAD_HOST_COOLDOWN = 20.0


_HOST_FAIL_THRESHOLD = 2


_dead_hosts: Dict[str, float] = {}


_host_fails: Dict[str, int] = {}


_host_health_lock = threading.Lock()


_model_activity: Dict[str, float] = {}


def _model_activity_key(url: str, model: str) -> str:
    return f"{(url or '').strip()}|{(model or '').strip()}"


def _same_model_identity(left: str, right: str) -> bool:
    return (left or "").strip().lower() == (right or "").strip().lower()


def _reported_model_name(value) -> str:
    """Provider model id only when usable."""
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _model_actual_event(requested_model: str, reported_model) -> Optional[str]:
    """Provenance event when provider resolves different model."""
    actual_model = _reported_model_name(reported_model)
    if not actual_model or _same_model_identity(actual_model, requested_model):
        return None
    return format_sse({"type": "model_actual", "requested_model": requested_model, "model": actual_model})


def _annotate_usage_model(usage: dict, requested_model: str, actual_model: str) -> dict:
    """Attach provider model provenance to usage."""
    actual_model = _reported_model_name(actual_model)
    if actual_model:
        usage["model"] = actual_model
        if not _same_model_identity(actual_model, requested_model):
            usage["requested_model"] = requested_model
    return usage


def note_model_activity(url: str, model: str):
    """Record real upstream use of endpoint/model."""
    if not url or not model:
        return
    _model_activity[_model_activity_key(url, model)] = time.time()


def seconds_since_model_activity(url: str, model: str) -> Optional[float]:
    """Seconds since endpoint/model last used."""
    ts = _model_activity.get(_model_activity_key(url, model))
    if not ts:
        return None
    return max(0.0, time.time() - ts)


def _host_key(url: str) -> str:
    from urllib.parse import urlsplit
    s = urlsplit(url)
    return f"{s.scheme}://{s.netloc}" if s.scheme and s.netloc else url


def _is_host_dead(url: str) -> bool:
    key = _host_key(url)
    with _host_health_lock:
        exp = _dead_hosts.get(key)
        if exp is None:
            return False
        if time.time() >= exp:
            _dead_hosts.pop(key, None)
            return False
        return True


def _mark_host_dead(url: str) -> bool:
    """Record connect failure; True when host now cooled."""
    key = _host_key(url)
    with _host_health_lock:
        n = _host_fails.get(key, 0) + 1
        _host_fails[key] = n
        if n >= _HOST_FAIL_THRESHOLD:
            _dead_hosts[key] = time.time() + DEAD_HOST_COOLDOWN
            return True
        return False


def _clear_host_dead(url: str) -> None:
    key = _host_key(url)
    with _host_health_lock:
        _dead_hosts.pop(key, None)
        _host_fails.pop(key, None)


_http_clients: "weakref.WeakKeyDictionary[object, httpx.AsyncClient]" = weakref.WeakKeyDictionary()
_http_clients_lock = threading.Lock()


class _NoLoop:
    """Key for calls made outside a running loop."""


_NO_LOOP = _NoLoop()

_http_limits = httpx.Limits(max_connections=100, max_keepalive_connections=30, keepalive_expiry=30.0)


def _get_http_client() -> httpx.AsyncClient:
    """AsyncClient of the running loop; timeout per call."""
    try:
        key = asyncio.get_running_loop()
    except RuntimeError:
        key = _NO_LOOP
    with _http_clients_lock:
        client = _http_clients.get(key)
        if client is None or client.is_closed:
            from src.models.tls_overrides import llm_verify
            client = httpx.AsyncClient(limits=_http_limits, http2=False, verify=llm_verify())
            _http_clients[key] = client
    return client
