"""Model and provider routes."""
import asyncio
import os
import re
import uuid
import json
import hashlib
import socket
import time as _time
import logging
import threading
import httpx
from datetime import datetime
from typing import List, Dict, Any, Optional
from urllib.parse import urlparse, urlunparse
from fastapi import APIRouter, HTTPException, Form, Query, Request, Response
from pydantic import BaseModel
from fastapi.responses import StreamingResponse
from core.database import SessionLocal, ModelEndpoint, Session as DbSession

_featherless_search_cache: Dict[tuple, tuple[float, Dict[str, Any]]] = {}
_featherless_search_cache_lock = threading.Lock()
from core.log_safety import redact_url as _redact_url_for_log
from core.middleware import require_admin
from src.models.llm_core import _detect_provider, _host_match, ANTHROPIC_MODELS
from src.models.tls_overrides import llm_verify
from src.settings.store import load_settings as _load_settings, save_settings as _save_settings
from src.models.endpoints import (
    normalize_base as _normalize_base, build_chat_url, build_models_url, build_headers,
    session_uses_endpoint, _filter_mlx_deepseek_v4_repo_when_shimmed, _is_mlx_deepseek_v4_shim_id,
)
from core.deps import _auth_disabled, effective_user, owner_filter
from core.request_body import json_object
from core.sse import format_sse

logger = logging.getLogger(__name__)

_SPEECH_ENDPOINT_SETTINGS = (
    ("tts_provider", "tts_model", "tts-1", "Text to Speech"),
    ("stt_provider", "stt_model", "base", "Speech to Text"),
)

_ENDPOINT_SETTING_FIELDS = {
    "default_endpoint_id":  ("default_model",  "Default Model"),
    "utility_endpoint_id":  ("utility_model",   "Utility Model"),
    "research_endpoint_id": ("research_model",  "Research"),
    "task_endpoint_id":     ("task_model",       "Automations & jobs"),
    "lookout_endpoint_id":  ("lookout_model",    "Lookout"),
    "reviewer_endpoint_id": ("reviewer_model",   "Approval reviewer"),
    "vision_endpoint_id":   ("vision_model",     "Vision"),
    "image_endpoint_id":    ("image_model",      "Image"),
    "teacher_endpoint_id":  ("teacher_model",    "Teacher"),
}

_ENDPOINT_FALLBACK_FIELDS = {
    "main_model_fallbacks": "Main Model Fallbacks",
    "utility_model_fallbacks": "Utility Model Fallbacks",
    "vision_model_fallbacks":  "Vision Model Fallbacks",
    "reviewer_model_fallbacks": "Approval Reviewer Fallbacks",
}


def _speech_settings_using_endpoint(settings: dict, ep_id: str) -> list:
    """Speech settings referencing an endpoint."""
    endpoint_ref = f"endpoint:{ep_id}"
    return [
        label
        for provider_key, _, _, label in _SPEECH_ENDPOINT_SETTINGS
        if (settings.get(provider_key) or "") == endpoint_ref
    ]


def _clear_speech_settings_for_endpoint(settings: dict, ep_id: str) -> list:
    """Reset speech settings referencing an endpoint."""
    endpoint_ref = f"endpoint:{ep_id}"
    cleared = []
    for provider_key, model_key, default_model, label in _SPEECH_ENDPOINT_SETTINGS:
        if (settings.get(provider_key) or "") == endpoint_ref:
            settings[provider_key] = "none"
            settings[provider_key.replace("_provider", "_enabled")] = False
            settings[model_key] = default_model
            cleared.append(label)
    return cleared


def _endpoint_settings_using_endpoint(settings: dict, ep_id: str, *, include_speech: bool = False) -> list:
    """Labels of settings and fallback chains referencing an endpoint."""
    affected = []
    for ep_key, (_, label) in _ENDPOINT_SETTING_FIELDS.items():
        if (settings.get(ep_key) or "") == ep_id:
            affected.append(label)
    for fallback_key, label in _ENDPOINT_FALLBACK_FIELDS.items():
        chain = settings.get(fallback_key) or []
        if any(isinstance(entry, dict) and (entry.get("endpoint_id") or "") == ep_id for entry in chain):
            affected.append(label)
    if include_speech:
        affected.extend(_speech_settings_using_endpoint(settings, ep_id))
    return affected


def _clear_endpoint_settings_for_endpoint(settings: dict, ep_id: str, *, include_speech: bool = False) -> list:
    """Remove endpoint from settings and fallback chains."""
    cleared = []
    for ep_key, (model_key, label) in _ENDPOINT_SETTING_FIELDS.items():
        if (settings.get(ep_key) or "") == ep_id:
            settings[ep_key] = ""
            settings[model_key] = ""
            cleared.append(label)
    for fallback_key, label in _ENDPOINT_FALLBACK_FIELDS.items():
        chain = settings.get(fallback_key)
        if not isinstance(chain, list):
            continue
        kept = [
            entry for entry in chain
            if not (isinstance(entry, dict) and (entry.get("endpoint_id") or "") == ep_id)
        ]
        if len(kept) != len(chain):
            settings[fallback_key] = kept
            cleared.append(label)
    if include_speech:
        cleared.extend(_clear_speech_settings_for_endpoint(settings, ep_id))
    return cleared


def _clear_user_pref_endpoint_refs(all_prefs: dict, ep_id: str) -> int:
    """Remove endpoint refs from user prefs."""
    if not isinstance(all_prefs, dict):
        return 0
    users = all_prefs.get("_users")
    pref_sets = [all_prefs]
    if isinstance(users, dict):
        pref_sets.extend(users.values())
    cleared_users = 0
    for prefs in pref_sets:
        if isinstance(prefs, dict) and _clear_endpoint_settings_for_endpoint(prefs, ep_id):
            cleared_users += 1
    return cleared_users


def _endpoint_visible_model_ids(ep: Any) -> List[str]:
    """Visible model ids for endpoint, incl. pinned."""
    if ep is None:
        return []
    return _visible_models(
        getattr(ep, "cached_models", None),
        getattr(ep, "hidden_models", None),
        getattr(ep, "pinned_models", None),
    )


def _default_endpoint_needs_assignment(
    current_default_id: str,
    enabled_endpoint_ids,
    *,
    current_default_endpoint: Any = None,
    current_default_model: str = "",
) -> bool:
    """Default chat endpoint needs (re)assign? Readers fail when unset."""
    if not current_default_id:
        return True
    if current_default_id not in enabled_endpoint_ids:
        return True
    if current_default_endpoint is None:
        return False
    if not (current_default_model or "").strip():
        return True
    visible = _endpoint_visible_model_ids(current_default_endpoint)
    return bool(visible and current_default_model not in visible)


_ANY_BIND_HOSTS = {"0.0.0.0", "::"}
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1", *_ANY_BIND_HOSTS}


def _docker_host_gateway_reachable() -> bool:
    """Docker with host.docker.internal mapped?"""
    in_container = os.path.exists("/.dockerenv")
    if not in_container:
        try:
            with open("/proc/1/cgroup", encoding="utf-8") as fh:
                in_container = any(t in fh.read() for t in ("docker", "containerd", "kubepods"))
        except OSError:
            in_container = False
    if not in_container:
        return False
    try:
        socket.getaddrinfo("host.docker.internal", None)
        return True
    except OSError:
        return False

def _container_loopback_reachable(base_url: str, timeout: float = 0.2) -> bool:
    """Loopback host:port served inside this container?"""
    try:
        parsed = urlparse(base_url)
    except Exception:
        return False
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if host not in _LOOPBACK_HOSTS or not port:
        return False
    probe_host = "::1" if host == "::1" else "127.0.0.1"
    family = socket.AF_INET6 if probe_host == "::1" else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect((probe_host, port))
        return True
    except OSError:
        return False


def _rewrite_loopback_for_docker(base_url: str, *, container_local: bool = False) -> str:
    """Rewrite loopback URL to host.docker.internal in Docker."""
    try:
        parsed = urlparse(base_url)
    except Exception:
        return base_url
    host = (parsed.hostname or "").lower()
    if host not in _LOOPBACK_HOSTS:
        return base_url
    if container_local:
        if host in _ANY_BIND_HOSTS:
            netloc = "127.0.0.1" + (f":{parsed.port}" if parsed.port else "")
            return urlunparse(parsed._replace(netloc=netloc))
        return base_url
    if host in _ANY_BIND_HOSTS and not _docker_host_gateway_reachable():
        netloc = "127.0.0.1" + (f":{parsed.port}" if parsed.port else "")
        return urlunparse(parsed._replace(netloc=netloc))
    if _container_loopback_reachable(base_url):
        return base_url
    if not _docker_host_gateway_reachable():
        return base_url
    netloc = "host.docker.internal" + (f":{parsed.port}" if parsed.port else "")
    return urlunparse(parsed._replace(netloc=netloc))


_PROVIDER_CURATED = {
    "openai": [
        "gpt-5.2", "gpt-5.2-pro", "gpt-5", "gpt-5-pro", "gpt-5-mini", "gpt-5-nano",
        "gpt-4o", "gpt-4o-mini", "o3", "o4-mini", "gpt-4.1", "gpt-4.1-mini", "gpt-4.1-nano",
        "gpt-image-1.5", "gpt-image-1", "dall-e-3", "tts-1", "whisper-1",
    ],
    "anthropic": [
        "claude-sonnet-4", "claude-opus-4", "claude-haiku-4",
        "claude-sonnet-4-5", "claude-haiku-3-5",
    ],
    "zai": [
        "glm-5", "glm-5.1", "glm-5v-turbo", "glm-4.7", "glm-4.7-flash",
        "glm-4.6", "glm-4.6v",
        "glm-4.5", "glm-4.5v", "glm-4.5-air", "glm-4.5-flash",
    ],
    "zai-coding": [
        "glm-5.1", "glm-5v-turbo", "glm-5-turbo", "glm-4.7", "glm-4.5-air",
    ],
    "kimi-code": [
        "kimi-for-coding",
    ],
    "deepseek": [
        "deepseek-chat", "deepseek-reasoner",
    ],
    "groq": [
        "openai/gpt-oss-120b", "openai/gpt-oss-20b",
        "groq/compound", "groq/compound-mini",
        "llama-3.1-8b-instant",
        "llama-3.3-70b-versatile",
        "llama-4-scout-17b-16e-instruct",
        "llama-4-maverick-17b-128e-instruct",
    ],
    "mistral": [
        "mistral-large-latest", "mistral-medium-latest", "mistral-small-latest",
    ],
    "together": [
        "meta-llama/Llama-4-Scout-17B-16E-Instruct",
        "meta-llama/Llama-4-Maverick-17B-128E-Instruct",
        "deepseek-ai/DeepSeek-R1",
        "Qwen/Qwen2.5-72B-Instruct-Turbo",
    ],
    "fireworks": [
        "accounts/fireworks/models/llama4-scout-instruct-basic",
        "accounts/fireworks/models/llama4-maverick-instruct-basic",
        "accounts/fireworks/models/deepseek-r1",
    ],
    "google": [
        "gemini-3.5", "gemini-3.1", "gemini-3",
        "gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash",
    ],
    "xai": [
        "grok-4.3", "grok-4", "grok-4-fast", "grok-3", "grok-3-fast",
    ],
}

_HOST_TO_CURATED = (
    ("z.ai", "zai"),
    ("deepseek.com", "deepseek"),
    ("groq.com", "groq"),
    ("mistral.ai", "mistral"),
    ("together.xyz", "together"),
    ("together.ai", "together"),
    ("fireworks.ai", "fireworks"),
    ("googleapis.com", "google"),
    ("x.ai", "xai"),
    ("nvidia.com", "nvidia"),
    ("openrouter.ai", "openrouter"),
    ("ollama.com", "ollama"),
)


def _match_provider_curated(base_url: str, provider: str) -> str:
    """Curated key: path, then hostname, then provider."""
    parsed = urlparse(base_url)
    if _host_match(base_url, "z.ai") and "/api/coding" in (parsed.path or ""):
        return "zai-coding"
    if _host_match(base_url, "kimi.com") and "/coding" in (parsed.path or ""):
        return "kimi-code"
    for domain, key in _HOST_TO_CURATED:
        if _host_match(base_url, domain):
            return key
    return provider


def _curate_models(model_ids, provider):
    """Split ids into (curated, extra)."""
    if provider == "openrouter":
        return model_ids, []
    curated_list = _PROVIDER_CURATED.get(provider)
    if not curated_list:
        return model_ids, []
    curated = []
    extra = []
    def _best_match_idx(mid):
        """Index of longest matching curated entry, or -1."""
        best_i, best_len = -1, 0
        for i, entry in enumerate(curated_list):
            if (mid == entry or mid.startswith(entry)) and len(entry) > best_len:
                best_i, best_len = i, len(entry)
        return best_i

    for mid in model_ids:
        if _best_match_idx(mid) >= 0:
            curated.append(mid)
        else:
            extra.append(mid)
    curated.sort(key=lambda mid: (_best_match_idx(mid), mid))
    return curated, extra


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in ("true", "1", "yes", "on")


_ENDPOINT_KINDS = {"auto", "local", "api", "proxy"}
_REFRESH_MODES = {"auto", "manual", "disabled"}
_MODEL_TOOL_MODES = {"none", "compact", "full"}
_MODEL_TOOL_MODE_ALIASES = {
    "regular": "full",
}


def _normalize_endpoint_kind(value: Any) -> str:
    kind = str(value or "auto").strip().lower()
    return kind if kind in _ENDPOINT_KINDS else "auto"


def _normalize_model_tool_mode(value: Any) -> str:
    mode = str(value or "").strip().lower()
    mode = _MODEL_TOOL_MODE_ALIASES.get(mode, mode)
    return mode if mode in _MODEL_TOOL_MODES else ""


def _model_tool_modes(ep: Any) -> Dict[str, str]:
    raw = getattr(ep, "model_tool_modes", None)
    if not raw:
        return {}
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    modes: Dict[str, str] = {}
    for key, value in data.items():
        model_id = str(key or "").strip()
        mode = _normalize_model_tool_mode(value)
        if model_id and mode:
            modes[model_id] = mode
    return modes


def _normalize_refresh_mode(value: Any, endpoint_kind: str = "auto") -> str:
    mode = str(value or "").strip().lower()
    kind = _normalize_endpoint_kind(endpoint_kind)
    if mode in ("manual", "disabled"):
        return mode
    if mode == "auto" and kind != "proxy":
        return "auto"
    return "manual" if kind == "proxy" else "auto"


def _endpoint_kind(ep: Any) -> str:
    return _normalize_endpoint_kind(getattr(ep, "endpoint_kind", None))


def _endpoint_refresh_mode(ep: Any, endpoint_kind: str | None = None) -> str:
    return _normalize_endpoint_refresh_mode(
        getattr(ep, "model_refresh_mode", None),
        endpoint_kind or _endpoint_kind(ep),
        getattr(ep, "base_url", ""),
    )


def _endpoint_refresh_interval(ep: Any, category: str) -> float:
    raw = getattr(ep, "model_refresh_interval", None)
    try:
        val = int(raw) if raw is not None else 0
    except Exception:
        val = 0
    if val > 0:
        return float(max(30, val))
    return 60.0 if category == "local" else 3600.0


def _endpoint_refresh_timeout(ep: Any, category: str) -> float:
    raw = getattr(ep, "model_refresh_timeout", None)
    try:
        val = int(raw) if raw is not None else 0
    except Exception:
        val = 0
    if val > 0:
        return float(max(1, min(60, val)))
    return 10.0 if category == "local" else 2.0


def _manual_refresh_timeout(ep: Any, category: str, requested: Any = None) -> float:
    """Timeout for user-triggered refresh."""
    requested_val = _parse_positive_int(requested, minimum=1, maximum=60)
    if requested_val is not None:
        return float(requested_val)
    stored = _parse_positive_int(getattr(ep, "model_refresh_timeout", None), minimum=1, maximum=60)
    if category == "local":
        return float(stored) if stored is not None else _endpoint_refresh_timeout(ep, category)
    return float(max(stored or 30, 30))


def _parse_model_list(raw: Any) -> List[str]:
    """Sanitized model ids from JSON/list/comma text."""
    if raw is None:
        return []
    value = raw
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                value = parsed
            else:
                value = re.split(r"[\n,]+", text)
        except Exception:
            value = re.split(r"[\n,]+", text)
    if not isinstance(value, list):
        return []
    out = []
    seen = set()
    for item in value:
        mid = str(item or "").strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        out.append(mid)
    return out


def _parse_positive_int(raw: Any, *, minimum: int = 1, maximum: int = 86400) -> Optional[int]:
    try:
        val = int(str(raw).strip())
    except Exception:
        return None
    if val < minimum:
        return None
    return min(val, maximum)


def _explicit_model_list_timeout(base_url: str, endpoint_kind: str = "auto", requested: Any = None) -> float:
    """Timeout for user-triggered setup fetch."""
    requested_val = _parse_positive_int(requested, minimum=1, maximum=60)
    if requested_val is not None:
        return float(requested_val)
    kind = _normalize_endpoint_kind(endpoint_kind)
    category = _classify_endpoint(base_url, kind)
    if kind in ("api", "proxy") or category == "api":
        return 30.0
    return 15.0 if category == "local" else (3.0 if _is_ollama_base(base_url) else 2.0)


def _cached_model_ids(ep: Any) -> List[str]:
    return _parse_model_list(getattr(ep, "cached_models", None))


def _hidden_model_ids(ep: Any) -> set:
    return set(_parse_model_list(getattr(ep, "hidden_models", None)))


def _is_ollama_base(base_url: str) -> bool:
    try:
        parsed = urlparse(base_url)
        host = (parsed.hostname or "").lower()
        return parsed.port == 11434 or "ollama" in host
    except Exception:
        return "ollama" in (base_url or "").lower()


_NON_CHAT_PREFIXES = (
    "dall-e", "tts-", "whisper", "text-embedding", "embedding",
    "davinci", "babbage", "moderation", "omni-moderation",
    "sora", "gpt-image", "chatgpt-image",
    "snowflake/arctic-embed", "nvidia/nv-embed", "embed",
)
_NON_CHAT_CONTAINS = (
    "-realtime", "-transcribe", "-tts", "-codex",
    "codex-", "content-safety", "-safety", "-reward", "nvclip",
    "kosmos", "fuyu", "deplot", "vila", "neva",
    "gliner", "riva", "-parse", "-embedqa", "-nemoretriever",
    "topic-control", "calibration",
    "ai-synthetic-video", "cosmos-reason2",
    "bge", "llama-guard",
)
_NON_CHAT_EXACT_PREFIXES = (
    "gpt-audio",
    "gpt-3.5-turbo-instruct",
)


def _refuse_bad_address(base_url: str) -> None:
    """400 for an address no model host can have. A host that is asleep or without DNS passes."""
    from src.trust.net_class import configured_endpoint_ok
    ok, reason = configured_endpoint_ok(base_url, allow_unresolved=True)
    if not ok:
        raise HTTPException(400, f"Rejected address: {reason}")


def _is_chat_model(model_id: str) -> bool:
    """Model id looks chat-capable?"""
    if not isinstance(model_id, str):
        return True
    mid = model_id.lower()
    for prefix in _NON_CHAT_PREFIXES:
        if mid.startswith(prefix):
            return False
    for prefix in _NON_CHAT_EXACT_PREFIXES:
        if mid.startswith(prefix):
            return False
    for substr in _NON_CHAT_CONTAINS:
        if substr in mid:
            return False
    return True


def _safe_detect_provider(base_url: str) -> str:
    """Provider detection; never raises."""
    try:
        return _detect_provider(base_url)
    except Exception as exc:
        logger.debug("Provider detection failed for %s: %s", base_url, exc)
        return ""


def _safe_build_models_url(base_url: str) -> str:
    """/models URL; never raises."""
    try:
        return build_models_url(base_url)
    except ValueError:
        raise
    except Exception as exc:
        logger.debug("Model URL detection failed for %s: %s", base_url, exc)
        return f"{(base_url or '').rstrip('/')}/models"


def _safe_build_headers(api_key: Optional[str], base_url: str) -> dict:
    """Auth headers; never raises."""
    try:
        return build_headers(api_key, base_url)
    except Exception as exc:
        logger.debug("Header detection failed for %s: %s", base_url, exc)
        return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def _resolve_probe_key(ep) -> Optional[str]:
    try:
        from src.models.endpoints import resolve_endpoint_runtime
        _base, key = resolve_endpoint_runtime(ep, owner=getattr(ep, "owner", None))
        return key
    except Exception as exc:
        logger.warning("Probe key resolution failed for %s: %s", getattr(ep, "id", "?"), type(exc).__name__)
        return None


def _probe_single_model(base: str, api_key: str, model_id: str, timeout: int = 10, with_tools: bool = False) -> dict:
    """Tiny completion to one model. Returns {status, latency_ms, error?}."""
    provider = _safe_detect_provider(base)
    messages = [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Say OK"},
    ]
    _test_tools = [{"type": "function", "function": {"name": "test", "description": "Test tool", "parameters": {"type": "object", "properties": {}}}}] if with_tools else None

    if provider == "anthropic":
        from src.models.llm_core import (
            _normalize_anthropic_url, _build_anthropic_headers, _build_anthropic_payload,
        )
        target_url = _normalize_anthropic_url(base)
        auth_headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        h = _build_anthropic_headers(auth_headers)
        payload = _build_anthropic_payload(model_id, messages, 0.0, 5)
        if _test_tools:
            payload["tools"] = [{"name": "test", "description": "Test tool", "input_schema": {"type": "object", "properties": {}}}]
    elif provider == "ollama":
        from src.models.llm_core import _build_ollama_payload
        target_url = build_chat_url(base)
        h = _safe_build_headers(api_key, base)
        h["Content-Type"] = "application/json"
        payload = _build_ollama_payload(model_id, messages, 0.0, 5, stream=False, tools=_test_tools)
    else:
        target_url = build_chat_url(base)
        h = _safe_build_headers(api_key, base)
        h["Content-Type"] = "application/json"
        from src.models.llm_core import _uses_max_completion_tokens, _restricts_temperature
        _max_key = "max_completion_tokens" if _uses_max_completion_tokens(model_id) else "max_tokens"
        payload = {"model": model_id, "messages": messages, _max_key: 5}
        if not _restricts_temperature(model_id):
            payload["temperature"] = 0.0
        if _test_tools:
            payload["tools"] = _test_tools

    try:
        t0 = _time.time()
        r = httpx.post(target_url, headers=h, json=payload, timeout=timeout, verify=llm_verify())
        latency = round((_time.time() - t0) * 1000)
        if r.is_success:
            return {"status": "ok", "latency_ms": latency}
        else:
            error_msg = f"HTTP {r.status_code}"
            try:
                body = r.json()
                if "error" in body:
                    err = body["error"]
                    if isinstance(err, dict):
                        error_msg = err.get("message", error_msg)[:120]
                    elif isinstance(err, str):
                        error_msg = err[:120]
            except Exception:
                pass
            return {"status": "fail", "latency_ms": latency, "error": error_msg}
    except httpx.TimeoutException:
        return {"status": "timeout", "latency_ms": timeout * 1000, "error": f"Timed out ({timeout}s)"}
    except Exception as e:
        return {"status": "fail", "error": str(e)[:80]}


def _classify_endpoint(base_url: str, endpoint_kind: str = "auto") -> str:
    """'local' for private/Tailscale URL, else 'api'."""
    kind = _normalize_endpoint_kind(endpoint_kind)
    if kind == "local":
        return "local"
    if kind in ("api", "proxy"):
        return "api"
    try:
        from src.trust.net_class import host_is_local
        if host_is_local(urlparse(base_url).hostname, lan_names=False):
            return "local"
    except Exception:
        pass
    return "api"


def _effective_endpoint_kind(ep: Any, base_url: str) -> str:
    kind = _endpoint_kind(ep)
    if kind != "auto":
        return kind
    if _host_match(base_url, "featherless.ai"):
        return "api"
    if getattr(ep, "api_key", None) and not _is_ollama_base(base_url):
        try:
            path = (urlparse(base_url).path or "").rstrip("/")
            if path.endswith("/v1") or "/openai" in path:
                return "proxy"
        except Exception:
            pass
    return "auto"


def _is_loading_model_response(resp: Any) -> bool:
    if getattr(resp, "status_code", None) != 503:
        return False
    try:
        body = resp.text or ""
    except Exception:
        body = ""
    return "loading model" in body.lower()


def _openai_model_ids(data: Any) -> List[str]:
    """OpenAI-style model ids; non-empty strings only."""
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = data.get("data")
    else:
        items = None
    return [m["id"] for m in (items or [])
            if isinstance(m, dict) and isinstance(m.get("id"), str) and m["id"]]


def _ollama_model_names(data: Any) -> List[str]:
    """Native Ollama model names."""
    items = data.get("models") if isinstance(data, dict) else None
    out: List[str] = []
    for m in (items or []):
        if not isinstance(m, dict):
            continue
        v = m.get("name") or m.get("model")
        if isinstance(v, str) and v:
            out.append(v)
    return out


def _is_google_api_base(base_url: str) -> bool:
    try:
        return (urlparse(base_url).hostname or "").lower() == "generativelanguage.googleapis.com"
    except Exception:
        return False


def _normalize_endpoint_refresh_mode(value: Any, endpoint_kind: str = "auto", base_url: str = "") -> str:
    if not str(value or "").strip() and _is_google_api_base(base_url):
        return "manual"
    return _normalize_refresh_mode(value, endpoint_kind)


def _google_native_root(base_url: str) -> str:
    """Gemini native API root."""
    try:
        parsed = urlparse(base_url)
    except Exception:
        return "https://generativelanguage.googleapis.com/v1beta"
    path = (parsed.path or "").rstrip("/")
    if path.endswith("/openai"):
        path = path[: -len("/openai")].rstrip("/")
    if not path:
        path = "/v1beta"
    return urlunparse(parsed._replace(path=path, query="", fragment="")).rstrip("/")


def _google_native_models_url(base_url: str) -> str:
    return _google_native_root(base_url) + "/models"


def _google_model_id_from_item(item: Any) -> str:
    if not isinstance(item, dict):
        return ""
    value = item.get("baseModelId") or item.get("name") or item.get("model") or ""
    return str(value or "").strip().removeprefix("models/")


def _google_model_supports_chat(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    methods = item.get("supportedGenerationMethods")
    if not isinstance(methods, list):
        return False
    chat_methods = {"generateContent", "generateMessage", "generateText", "generateAnswer"}
    return any(method in chat_methods for method in methods)


def _probe_google_models(base_url: str, api_key: str = None, timeout: int = 5, page_size: int = 1000) -> List[str]:
    """Google paginated Models API ids."""
    url = _google_native_models_url(base_url)
    try:
        page_size = min(max(int(page_size or 1000), 1), 1000)
    except Exception:
        page_size = 1000
    headers = {"Accept": "application/json"}
    if api_key:
        headers["x-goog-api-key"] = api_key
    params: Dict[str, Any] = {"pageSize": page_size}
    models: List[str] = []
    seen = set()
    page_token = ""
    for _ in range(20):
        request_params = dict(params)
        if page_token:
            request_params["pageToken"] = page_token
        r = httpx.get(url, headers=headers, params=request_params, timeout=timeout, verify=llm_verify())
        r.raise_for_status()
        data = r.json()
        for item in data.get("models") or []:
            if not _google_model_supports_chat(item):
                continue
            model_id = _google_model_id_from_item(item)
            if model_id and model_id not in seen:
                seen.add(model_id)
                models.append(model_id)
        page_token = str(data.get("nextPageToken") or "").strip()
        if not page_token:
            break
    return models


def _probe_endpoint(base_url: str, api_key: str = None, timeout: int = 5) -> List[str]:
    """Probe base URL /models -> model ids."""
    from src.models.endpoints import resolve_url
    from src.models.llm_core import httpx_get_kimi_aware
    base = resolve_url(_normalize_base(base_url))
    provider = _safe_detect_provider(base)
    if provider == "featherless" or _host_match(base, "featherless.ai"):
        return []
    if _is_google_api_base(base):
        try:
            models = _probe_google_models(base, api_key, timeout=timeout)
            if models:
                return models
        except httpx.HTTPStatusError as e:
            status = e.response.status_code if e.response is not None else "unknown"
            logger.warning(f"Google native models probe failed: HTTP {status}")
        except Exception as e:
            logger.warning(f"Google native models probe failed: {e}")
        return []
    if provider == "anthropic":
        url = _safe_build_models_url(base)
        headers = {"anthropic-version": "2023-06-01"}
        if api_key:
            headers["x-api-key"] = api_key
        try:
            r = httpx.get(url, headers=headers, timeout=timeout, verify=llm_verify())
            r.raise_for_status()
            data = r.json()
            models = _openai_model_ids(data)
            if models:
                return models
        except httpx.HTTPStatusError as e:
            if api_key:
                status = e.response.status_code if e.response is not None else "unknown"
                logger.warning(f"Anthropic /v1/models failed with API key: HTTP {status}")
                return []
            logger.warning(f"Anthropic /v1/models failed, using hardcoded list: {e}")
        except Exception as e:
            if api_key:
                logger.warning(f"Anthropic /v1/models failed with API key: {e}")
                return []
            logger.warning(f"Anthropic /v1/models failed, using hardcoded list: {e}")
        return list(ANTHROPIC_MODELS)
    url = _safe_build_models_url(base)
    headers = _safe_build_headers(api_key, base)
    try:
        r = httpx_get_kimi_aware(url, headers, timeout=timeout, verify=llm_verify())
        r.raise_for_status()
        data = r.json()
        models = _openai_model_ids(data)
        if not models:
            models = _ollama_model_names(data)
        if models:
            if _host_match(base, "z.ai") and "/api/coding" in (urlparse(base).path or ""):
                _ck = _match_provider_curated(base, None)
                for _e in _PROVIDER_CURATED.get(_ck, []):
                    if _e not in set(models) and not any(m.startswith(_e) for m in models):
                        models.append(_e)
            if _host_match(base, "kimi.com") and "/coding" in (urlparse(base).path or ""):
                _ck = _match_provider_curated(base, None)
                for _e in _PROVIDER_CURATED.get(_ck, []):
                    if _e not in set(models) and not any(m.startswith(_e) for m in models):
                        models.append(_e)
            return [m for m in models if _is_chat_model(m)]
    except httpx.HTTPStatusError as e:
        if e.response is not None and _is_loading_model_response(e.response):
            logger.info("Endpoint still loading model at %s", _redact_url_for_log(url))
            return []
        if api_key:
            status = e.response.status_code if e.response is not None else "unknown"
            logger.warning("Failed to probe %s with API key: HTTP %s", _redact_url_for_log(url), status)
            return []
        logger.warning("Failed to probe %s: %s", _redact_url_for_log(url), e)
    except Exception as e:
        if api_key:
            logger.warning("Failed to probe %s with API key: %s", _redact_url_for_log(url), e)
            return []
        logger.warning("Failed to probe %s: %s", _redact_url_for_log(url), e)

    try:
        parsed = urlparse(base)
        if parsed.port == 11434 or "ollama" in (parsed.hostname or "").lower():
            root = base[:-3].rstrip("/") if base.endswith("/v1") else base
            r = httpx.get(root + "/api/tags", timeout=timeout, verify=llm_verify())
            r.raise_for_status()
            data = r.json()
            models = _ollama_model_names(data)
            if models:
                return [m for m in models if _is_chat_model(m)]
    except Exception as e:
        logger.debug(f"Ollama /api/tags probe failed for {base}: {e}")
    curated_key = _match_provider_curated(base, None)
    fallback = _PROVIDER_CURATED.get(curated_key) if curated_key else None
    if fallback:
        logger.info(f"Using curated fallback for {curated_key}: {fallback}")
        return list(fallback)
    return []


def _ping_endpoint(base_url: str, api_key: str = None, timeout: float = 1.5) -> Dict[str, Any]:
    """Reachability probe."""
    from src.models.endpoints import resolve_url
    base = resolve_url(_normalize_base(base_url))
    headers = _safe_build_headers(api_key, base)

    parsed_base = urlparse(base)
    looks_like_ollama = (
        parsed_base.port == 11434
        or "ollama" in (parsed_base.hostname or "").lower()
    )

    def _is_loading_model_response(r) -> bool:
        if getattr(r, "status_code", None) != 503:
            return False
        try:
            body = r.text or ""
        except Exception:
            body = ""
        return "loading model" in body.lower()

    def _result_from_response(r) -> Dict[str, Any]:
        if 300 <= r.status_code < 400:
            loc = r.headers.get("location", "")
            if loc.startswith("/login") or "/login" in loc:
                return {
                    "reachable": False,
                    "status_code": r.status_code,
                    "error": "That is Outis, not a model server. Use the Ollama URL, usually http://host.docker.internal:11434/v1 in Docker.",
                }
            return {"reachable": False, "status_code": r.status_code, "error": f"HTTP {r.status_code} redirect"}
        if 200 <= r.status_code < 300:
            return {
                "reachable": True,
                "status_code": r.status_code,
                "error": None,
            }
        if _is_loading_model_response(r):
            return {
                "reachable": True,
                "loading": True,
                "status_code": r.status_code,
                "error": "Loading model",
            }
        return {"reachable": False, "status_code": r.status_code, "error": f"HTTP {r.status_code}"}

    last_error: Optional[str] = None

    if _host_match(base, "featherless.ai") or _safe_detect_provider(base) == "featherless":
        plan_base = base if base.endswith("/v1") else f"{base}/v1"
        plan_url = f"{plan_base}/plan"
        try:
            r = httpx.get(plan_url, headers=headers, timeout=timeout, verify=llm_verify())
            result = _result_from_response(r)
            if result["reachable"]:
                return result
            if r.status_code in (401, 403):
                return {"reachable": False, "status_code": r.status_code, "error": "Featherless API key invalid or unauthorized"}
        except Exception as e:
            last_error = str(e)[:120]

        try:
            models_url = f"{plan_base}/models?available_on_current_plan=true&status=active&conversational=true&page=1&per_page=1"
            r = httpx.get(models_url, headers=headers, timeout=timeout, verify=llm_verify())
            result = _result_from_response(r)
            if result["reachable"]:
                return result
            if r.status_code in (401, 403):
                return {"reachable": False, "status_code": r.status_code, "error": "Featherless API key invalid or unauthorized"}
            return result
        except Exception as e:
            return {"reachable": False, "status_code": None, "error": str(e)[:120]}

    try:
        if looks_like_ollama:
            root = base
            for suffix in ("/v1", "/api"):
                if root.endswith(suffix):
                    root = root[: -len(suffix)].rstrip("/")
                    break
            for path in ("/api/version", "/api/tags"):
                try:
                    r = httpx.get(root + path, timeout=timeout, verify=llm_verify())
                    result = _result_from_response(r)
                    if result["reachable"]:
                        return result
                    last_error = result.get("error")
                except Exception as e:
                    last_error = str(e)[:120]
    except Exception:
        pass

    try:
        r = httpx.get(base, headers=headers, timeout=timeout, verify=llm_verify())
        result = _result_from_response(r)
        if result["reachable"]:
            return result
        sc = result.get("status_code") or 0
        if 400 <= sc < 500 and sc not in (401, 403):
            models_url = _safe_build_models_url(base)
            try:
                r2 = httpx.get(models_url, headers=headers,timeout=timeout, verify=llm_verify())
                result2 = _result_from_response(r2)
                if result2["reachable"]:
                    return result2
            except Exception:
                pass
        if sc:
            return result
        last_error = result.get("error") or last_error
    except Exception as e:
        last_error = str(e)[:120]

    return {"reachable": False, "status_code": None, "error": last_error}


def _model_endpoint_error_message(base_url: str, ping: Dict[str, Any] = None) -> str:
    """Probe error with URL and LM Studio hint."""
    ping = ping or {}
    error = ping.get("error")
    from src.models.endpoints import build_models_url
    try:
        probed = build_models_url(base_url) or base_url
    except Exception:
        probed = base_url
    parsed = urlparse(base_url)
    host = (parsed.hostname or "").lower()
    is_ollama = parsed.port == 11434 or "ollama" in host or "ollama" in base_url.lower()
    is_lmstudio = (
        parsed.port == 1234
        or "lmstudio" in host
        or "lm-studio" in host
        or "lm_studio" in host
    )

    if is_lmstudio:
        parts = [
            "LM Studio is reachable, but no models were reported.",
            f"Probed {probed}.",
        ]
        if error:
            parts.append(f"Last probe error: {error}.")
        parts.append(
            "Open LM Studio, load at least one model, and confirm the "
            "Developer Server is running on port 1234."
        )
        parts.append(
            "Base URL should be http://localhost:1234/v1 (native) or "
            "http://host.docker.internal:1234/v1 (Docker)."
        )
        return " ".join(parts)

    if is_ollama:
        parts = ["No Ollama models found for that endpoint."]
        parts.append(f"Probed {probed}.")
        if error:
            parts.append(f"Last probe error: {error}.")
        parts.append("Check that Ollama is running and that the base URL is correct.")
        parts.append("For native/local installs, use http://localhost:11434/v1.")
        parts.append("For Docker, use http://host.docker.internal:11434/v1 when Ollama runs on the host.")
        parts.append("Run `ollama list` to confirm at least one model is installed.")
        return " ".join(parts)

    if error:
        return f"No models found for that provider/key. Probed {probed}. Last probe error: {error}."

    return f"No models found for that provider/key. Probed {probed}."


def _normalize_model_ids(value):
    """Model-id input -> clean deduped list."""
    if value is None:
        return []
    items = value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except Exception:
            parsed = None
        items = parsed if isinstance(parsed, list) else re.split(r"[,\n]", text)
    if not isinstance(items, list):
        return []
    out, seen = [], set()
    for item in items:
        if not isinstance(item, str):
            continue
        s = item.strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out


def _merge_model_ids(*lists):
    """Concat id lists, deduped."""
    out, seen = [], set()
    for ids in lists:
        for m in (ids or []):
            if not isinstance(m, str) or m in seen:
                continue
            seen.add(m)
            out.append(m)
    return out


def _is_host_endpoint(ep: Any) -> bool:
    from src.models.hosts import is_host_endpoint
    return is_host_endpoint(ep)


def _model_aliases(ep_id: str) -> dict:
    from src.models.hosts import model_aliases
    return model_aliases(ep_id)


def _model_display_name(model_id: str) -> str:
    if _is_mlx_deepseek_v4_shim_id(model_id):
        return str(model_id or "").rstrip("/").split("/")[-1] or "DeepSeek-V4-Flash-4bit"
    return str(model_id or "").split("/")[-1]


def _visible_models(cached_models, hidden_models, pinned_models=None):
    """Cached + pinned minus hidden; deduped."""
    merged = _merge_model_ids(
        _normalize_model_ids(cached_models),
        _normalize_model_ids(pinned_models),
    )
    merged = _filter_mlx_deepseek_v4_repo_when_shimmed(merged)
    if not hidden_models:
        return merged
    hidden = set(_normalize_model_ids(hidden_models))
    return [m for m in merged if m not in hidden]


def _picker_requires_pinning(base_url: str, kind: str) -> bool:
    return _classify_endpoint(base_url, kind) == "api"


def _has_explicit_pinned_models(ep) -> bool:
    """pinned_models set? [] = show none."""
    raw = getattr(ep, "pinned_models", None)
    return raw is not None and str(raw).strip() != ""


def _legacy_visible_api_models(ep) -> List[str]:
    """Old hidden-list selection as initial pins."""
    return _visible_models(
        _cached_model_ids(ep),
        getattr(ep, "hidden_models", None),
        None,
    )


def _reasoning_probe_headers(ep, base_url: str) -> dict:
    """reasoning-probe auth headers."""
    try:
        from src.models.endpoints import build_headers
        key = _resolve_probe_key(ep)
        return build_headers(key, base_url) if key else {}
    except Exception:
        return {}


def _picker_models_for_endpoint(ep, base_url: str, kind: str):
    """Picker model ids: API pins, local hide-list."""
    pinned = _normalize_model_ids(getattr(ep, "pinned_models", None))
    if _picker_requires_pinning(base_url, kind):
        if not _has_explicit_pinned_models(ep):
            pinned = _legacy_visible_api_models(ep)
        return pinned, pinned
    return _visible_models(
        _cached_model_ids(ep),
        getattr(ep, "hidden_models", None),
        pinned,
    ), pinned


def _api_key_fingerprint(api_key: Optional[str]) -> str:
    """Non-secret label for same-URL credentials."""
    key = (api_key or "").strip()
    if not key:
        return ""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]


def _clear_settings_for_endpoint(ep_id: str) -> list:
    """Clear settings referencing endpoint. Returns cleared labels."""
    from src.settings.store import settings_lock
    with settings_lock():
        settings = _load_settings()
        cleared = _clear_endpoint_settings_for_endpoint(settings, ep_id, include_speech=True)
        if cleared:
            _save_settings(settings)
    return cleared


def _clear_user_prefs_for_endpoint(ep_id: str) -> int:
    """Clear per-user endpoint picks and fallback chains."""
    try:
        from src.settings.routes.prefs import _load as _load_prefs, _save as _save_prefs
        all_prefs = _load_prefs()
        cleared_users = _clear_user_pref_endpoint_refs(all_prefs, ep_id)
        if cleared_users:
            _save_prefs(all_prefs)
        return cleared_users
    except Exception as e:
        logger.warning("Failed to clear user prefs for endpoint %s: %s", ep_id, e)
        return 0


def _clear_sessions_for_endpoint(db, base_url: str, endpoint_id: str, owner) -> int:
    """Drop stored auth on sessions using deleted endpoint; URL/model kept."""
    cleared = 0
    rows = db.query(DbSession).filter(DbSession.endpoint_url.isnot(None), DbSession.owner == owner).all()
    for row in rows:
        if getattr(row, "endpoint_id", None) not in (None, endpoint_id):
            continue
        if session_uses_endpoint(row.endpoint_url or "", base_url):
            row.headers = {}
            row.updated_at = datetime.utcnow()
            cleared += 1
    return cleared


def _clear_loaded_sessions_for_endpoint(base_url: str, endpoint_id: str, owner) -> int:
    try:
        from src.agent.ai_interaction import get_session_manager
        manager = get_session_manager()
    except Exception:
        manager = None
    if not manager:
        return 0
    cleared = 0
    try:
        for sess in list(getattr(manager, "sessions", {}).values()):
            if getattr(sess, "owner", None) != owner or getattr(sess, "endpoint_id", None) not in (None, endpoint_id):
                continue
            if session_uses_endpoint(getattr(sess, "endpoint_url", "") or "", base_url):
                sess.headers = {}
                cleared += 1
    except Exception:
        return cleared
    return cleared


_ENDPOINT_DELETE_HOOKS: list = []


def delete_endpoint_with_cleanup(db, ep) -> dict:
    """Delete endpoint with full cleanup. Commits ``db``."""
    ep_id = ep.id
    cleared = _clear_settings_for_endpoint(ep_id)
    cleared_user_preferences = _clear_user_prefs_for_endpoint(ep_id)
    cleared_sessions = _clear_sessions_for_endpoint(db, ep.base_url, ep.id, ep.owner)
    cleared_loaded_sessions = _clear_loaded_sessions_for_endpoint(ep.base_url, ep.id, ep.owner)
    db.delete(ep)
    db.commit()
    try:
        from src.models.hosts import forget_host
        forget_host(ep_id)
    except Exception as exc:
        logger.debug("Host options not removed: %s", type(exc).__name__)
    for hook in list(_ENDPOINT_DELETE_HOOKS):
        try:
            hook()
        except Exception as exc:
            logger.debug("Endpoint delete hook failed: %s", type(exc).__name__)
    return {
        "deleted": True,
        "cleared_settings": cleared,
        "cleared_user_preferences": cleared_user_preferences,
        "cleared_sessions": cleared_sessions,
        "cleared_loaded_sessions": cleared_loaded_sessions,
    }


def setup_model_routes(model_discovery):
    router = APIRouter(prefix="/api")

    # ── Model list cache ──────────────────────────────────────────────────────
    import time as _time
    # Per-user {owner_key: {data, time}}; shared leaked endpoints.
    _models_cache: dict = {}
    _MODELS_CACHE_TTL = 30

    def _invalidate_models_cache() -> None:
        """Clear per-user /api/models cache after visible-endpoint changes."""
        _models_cache.clear()

    _refresh_state: Dict[str, Dict[str, Any]] = {}
    _refresh_inflight = {"v": False, "done": None}
    _REFRESH_FAILURE_BASE = 300.0
    _REFRESH_FAILURE_MAX = 3600.0

    def _refresh_key(base: str, api_key: Optional[str]) -> str:
        return f"{base.rstrip('/')}\x00{api_key or ''}"

    def _ts(value: Any) -> float:
        try:
            return float(value.timestamp()) if value else 0.0
        except Exception:
            return 0.0

    def _failure_delay(fails: int, *, empty_local: bool = False) -> float:
        if fails <= 0:
            return 0.0
        if empty_local:
            return min(5.0 * (2 ** max(0, fails - 1)), 30.0)
        return min(_REFRESH_FAILURE_BASE * (2 ** max(0, fails - 1)), _REFRESH_FAILURE_MAX)

    def _should_refresh_endpoint(ep: Any, now: float, force: bool = False) -> tuple[bool, Dict[str, Any]]:
        base = _normalize_base(getattr(ep, "base_url", "") or "")
        kind = _effective_endpoint_kind(ep, base)
        category = _classify_endpoint(base, kind)
        mode = _endpoint_refresh_mode(ep, kind)
        cached = _cached_model_ids(ep)
        key = _refresh_key(base, getattr(ep, "api_key", None))
        state = _refresh_state.get(key, {})

        info = {
            "id": getattr(ep, "id", ""),
            "base": base,
            "api_key": getattr(ep, "api_key", None),
            "kind": kind,
            "category": category,
            "mode": mode,
            "key": key,
            "timeout": _endpoint_refresh_timeout(ep, category),
        }
        if not base:
            return False, info
        if _host_match(base, "featherless.ai") or _safe_detect_provider(base) == "featherless":
            return False, info
        if state.get("inflight"):
            return False, info
        if mode in ("manual", "disabled") and not force:
            return False, info
        fails = int(state.get("fail_count") or 0)
        if fails and not force:
            last_failure = float(state.get("last_failure") or 0.0)
            empty_local = (
                not cached
                and category == "local"
                and str(getattr(ep, "id", "") or "").startswith("local-")
            )
            if now - last_failure < _failure_delay(fails, empty_local=empty_local):
                return False, info
        if cached and not force:
            interval = _endpoint_refresh_interval(ep, category)
            last_good = float(state.get("last_success") or 0.0) or _ts(getattr(ep, "updated_at", None)) or _ts(getattr(ep, "created_at", None))
            if last_good and now - last_good < interval:
                return False, info
        return True, info

    def _refresh_caches_bg(force: bool = False):
        """Background cache refresh, single-flight per base; never clears on failure."""
        import threading
        if _refresh_inflight["v"]:
            return _refresh_inflight["done"]
        done = threading.Event()
        _refresh_inflight["done"] = done
        _refresh_inflight["v"] = True

        def _do():
            try:
                from concurrent.futures import ThreadPoolExecutor, as_completed
                db = SessionLocal()
                changed = False
                try:
                    endpoints = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True).all()
                    now = _time.time()
                    groups: Dict[str, Dict[str, Any]] = {}
                    for ep in endpoints:
                        ok, info = _should_refresh_endpoint(ep, now, force=force)
                        if not ok:
                            continue
                        credential = _resolve_probe_key(ep)
                        groups.setdefault(info["key"], {
                            "base": info["base"],
                            "api_key": credential,
                            "timeout": info["timeout"],
                            "endpoint_ids": [],
                        })["endpoint_ids"].append(info["id"])

                    for key in groups:
                        st = _refresh_state.setdefault(key, {})
                        st["inflight"] = True
                        st["last_attempt"] = now

                    def _probe_one(key: str, data: Dict[str, Any]):
                        try:
                            ids = _probe_endpoint(data["base"], data.get("api_key"), timeout=data.get("timeout") or 2)
                            return key, data["endpoint_ids"], ids, None
                        except Exception as e:
                            return key, data["endpoint_ids"], None, e

                    if groups:
                        with ThreadPoolExecutor(max_workers=min(4, len(groups))) as pool:
                            futures = [pool.submit(_probe_one, key, data) for key, data in groups.items()]
                            for fut in as_completed(futures):
                                key, endpoint_ids, ids, err = fut.result()
                                st = _refresh_state.setdefault(key, {})
                                if ids:
                                    for ep_id in endpoint_ids:
                                        ep_obj = db.query(ModelEndpoint).filter(ModelEndpoint.id == ep_id).first()
                                        if ep_obj:
                                            ep_obj.cached_models = json.dumps(ids)
                                            changed = True
                                    st["last_success"] = _time.time()
                                    st["fail_count"] = 0
                                    st.pop("last_failure", None)
                                else:
                                    st["last_failure"] = _time.time()
                                    st["fail_count"] = int(st.get("fail_count") or 0) + 1
                                st["inflight"] = False
                        db.commit()
                finally:
                    db.close()
                if changed:
                    _invalidate_models_cache()
            except Exception as e:
                logger.warning('Background endpoint refresh failed: %s', e)
            finally:
                for st in _refresh_state.values():
                    st["inflight"] = False
                _refresh_inflight["v"] = False
                done.set()
        threading.Thread(target=_do, daemon=True).start()
        return done

    def _fetch_models(owner: str = "", is_admin: bool = False):
        """Cached model list, filtered by owner.

        SECURITY: owner filter stops cross-user endpoint leak; admins see all.
        """
        items = []

        with SessionLocal() as db:
            q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
            if owner and not is_admin:
                q = owner_filter(q, ModelEndpoint, owner)
            endpoints = q.all()

        for ep in endpoints:
            base = _normalize_base(ep.base_url)
            provider = _safe_detect_provider(base)
            ep_model_type = getattr(ep, "model_type", None) or "llm"
            chat_url = build_chat_url(base)
            kind = _effective_endpoint_kind(ep, base)
            category = _classify_endpoint(base, kind)
            model_ids, pinned = _picker_models_for_endpoint(ep, base, kind)

            if model_ids:
                from src.models.hosts import model_aliases
                aliases = model_aliases(ep.id)
                curated_key = _match_provider_curated(base, None)
                curated, extra = _curate_models(model_ids, curated_key)
                for m in pinned:
                    if m not in curated:
                        curated.append(m)
                models_metadata = {}
                from src.models.reasoning_effort import schedule_probe, thinking_metadata
                probe_headers = None
                for mid in list(curated) + list(extra):
                    meta = thinking_metadata(mid, chat_url, ep.id)
                    if meta:
                        models_metadata[mid] = meta
                    if mid in curated:
                        if probe_headers is None:
                            probe_headers = _reasoning_probe_headers(ep, base)
                        schedule_probe(chat_url, mid, probe_headers)
                items.append({
                    "host": "custom",
                    "port": 0,
                    "url": chat_url,
                    "models": curated,
                    "models_display": [aliases.get(mid) or _model_display_name(mid) for mid in curated],
                    "models_extra": extra,
                    "models_extra_display": [aliases.get(mid) or _model_display_name(mid) for mid in extra],
                    "endpoint_id": ep.id,
                    "endpoint_name": ep.name,
                    "category": category,
                    "endpoint_kind": kind,
                    "model_type": ep_model_type,
                    "models_metadata": models_metadata,
                })
            else:
                items.append({
                    "host": "custom",
                    "port": 0,
                    "url": chat_url,
                    "models": [],
                    "models_display": [],
                    "models_extra": [],
                    "models_extra_display": [],
                    "endpoint_id": ep.id,
                    "endpoint_name": ep.name,
                    "category": category,
                    "endpoint_kind": kind,
                    "model_type": ep_model_type,
                    "offline": True,
                })

        return {"hosts": [], "items": items}

    @router.get("/models")
    def api_models(request: Request, refresh: bool = False, background: bool = False,
                   wait_refresh: bool = False):
        """Available models per user, cached 30s."""
        try:
            if getattr(request.state, "api_token", False):
                scopes = set(getattr(request.state, "api_token_scopes", []) or [])
                from src.constants import API_TOKEN_RUN_SCOPE
                if "chat" not in scopes and API_TOKEN_RUN_SCOPE not in scopes:
                    raise HTTPException(403, "API token is not scoped for chat")
                if not getattr(request.state, "api_token_owner", None):
                    raise HTTPException(403, "API token has no owner")
            owner = effective_user(request) or ""

            auth_mgr = getattr(request.app.state, "auth_manager", None)
            if not owner and not _auth_disabled() and auth_mgr is not None and getattr(auth_mgr, "is_configured", False):
                raise HTTPException(401, "Not authenticated")
        except HTTPException:
            raise
        except Exception as e:
            logger.error("Auth gate error in GET /api/models, failing closed: %s", e)
            raise HTTPException(status_code=500, detail="Internal error")
        _is_admin = False
        try:
            auth_mgr = getattr(request.app.state, "auth_manager", None)
            if owner and auth_mgr is not None and getattr(auth_mgr, "is_admin", None):
                _is_admin = bool(auth_mgr.is_admin(owner))
        except Exception:
            _is_admin = False
        now = _time.time()
        _cache_key = (owner, _is_admin)
        cache_entry = _models_cache.get(_cache_key)
        if not refresh and cache_entry is not None and (now - cache_entry["time"]) < _MODELS_CACHE_TTL:
            return cache_entry["data"]
        result = _fetch_models(owner=owner, is_admin=_is_admin)
        _models_cache[_cache_key] = {"data": result, "time": now}
        if background or refresh:
            done = _refresh_caches_bg(force=refresh)
            if refresh and wait_refresh and done is not None:
                done.wait(timeout=15)
                refreshed = _models_cache.get(_cache_key)
                if refreshed is not None:
                    result = refreshed["data"]
                else:
                    result = _fetch_models(owner=owner, is_admin=_is_admin)
                    _models_cache[_cache_key] = {"data": result, "time": _time.time()}
        return result

    _LOCAL_PROBE_TTL = 8.0
    _local_probe_cache: Dict[str, Any] = {"data": None, "time": 0.0}

    def _drop_caches_after_endpoint_delete() -> None:
        _invalidate_models_cache()
        _local_probe_cache["data"] = None
    _ENDPOINT_DELETE_HOOKS[:] = [_drop_caches_after_endpoint_delete]
    _local_probe_inflight: Dict[str, Any] = {"task": None}

    def _with_host_states(results):
        """Add cached host state to probe answer."""
        try:
            from src.models import hosts as _mh
            _mh.schedule_refresh()
            out = {}
            for eid, r in (results or {}).items():
                st = _mh.cached_status(eid)
                out[eid] = {**r, "host_state": (st or {}).get("state"),
                            "host_problem": (st or {}).get("problem")} if st else dict(r)
            for eid in list(_mh._STATUS.keys()):
                if eid in out:
                    continue
                st = _mh.cached_status(eid) or {}
                out[eid] = {"alive": st.get("state") not in ("down", "error"),
                            "latency_ms": st.get("latency_ms"), "error": st.get("error"),
                            "host_state": st.get("state"), "host_problem": st.get("problem")}
            return out
        except Exception:
            return results

    @router.get("/model-endpoints/probe-local")
    async def probe_local_endpoints(request: Request):
        """Parallel 1.5s reachability for local endpoints. Returns {ep_id: {alive, latency_ms, error}}."""
        require_admin(request)
        now = _time.time()
        if (_local_probe_cache["data"] is not None and
                (now - _local_probe_cache["time"]) < _LOCAL_PROBE_TTL):
            return _with_host_states(_local_probe_cache["data"])

        import asyncio as _asyncio
        task = _local_probe_inflight.get("task")
        if task is not None and not task.done():
            return _with_host_states(await task)

        async def _compute_local_probe() -> Dict[str, Any]:
            with SessionLocal() as db:
                endpoints = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True).all()
                local_eps = []
                for ep in endpoints:
                    base = _normalize_base(ep.base_url)
                    kind = _effective_endpoint_kind(ep, base)
                    if _classify_endpoint(base, kind) == "local":
                        local_eps.append((ep.id, base, _resolve_probe_key(ep)))

            grouped: Dict[str, Dict[str, Any]] = {}
            for ep_id, base, api_key in local_eps:
                key = _refresh_key(base, api_key)
                grouped.setdefault(key, {"base": base, "api_key": api_key, "endpoint_ids": []})["endpoint_ids"].append(ep_id)

            async def _probe_one(data: Dict[str, Any]) -> Dict[str, Any]:
                t0 = _time.time()
                try:
                    ping = await _asyncio.to_thread(_ping_endpoint, data["base"], data.get("api_key"), 3.5)
                    lat = round((_time.time() - t0) * 1000)
                    return {
                        "alive": bool(ping.get("reachable")),
                        "latency_ms": lat,
                        "status_code": ping.get("status_code"),
                        "error": ping.get("error"),
                    }
                except Exception as e:
                    return {"alive": False, "latency_ms": None, "status_code": None, "error": str(e)[:120]}

            results_list = await _asyncio.gather(
                *[_probe_one(data) for data in grouped.values()],
                return_exceptions=False,
            )
            results: Dict[str, Any] = {}
            for data, r in zip(grouped.values(), results_list):
                for eid in data["endpoint_ids"]:
                    results[eid] = r

            _local_probe_cache["data"] = results
            _local_probe_cache["time"] = _time.time()
            return results

        task = _asyncio.create_task(_compute_local_probe())
        _local_probe_inflight["task"] = task
        try:
            return _with_host_states(await task)
        finally:
            if _local_probe_inflight.get("task") is task:
                _local_probe_inflight["task"] = None

    @router.get("/ping")
    def ping_endpoints(request: Request):
        """Probe enabled endpoints: status + latency."""
        require_admin(request)
        with SessionLocal() as db:
            endpoints = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True).all()

        results = []
        for ep in endpoints:
            base = _normalize_base(ep.base_url)
            provider = _safe_detect_provider(base)
            kind = _effective_endpoint_kind(ep, base)
            cached_count = len(_cached_model_ids(ep))
            entry = {
                "id": ep.id,
                "name": ep.name,
                "base_url": base,
                "provider": provider,
                "category": _classify_endpoint(base, kind),
                "endpoint_kind": kind,
            }
            try:
                t0 = _time.time()
                ping = _ping_endpoint(base, ep.api_key, timeout=1.5)
                entry["latency_ms"] = round((_time.time() - t0) * 1000)
                entry["status"] = "loading" if ping.get("loading") else ("online" if ping.get("reachable") or cached_count else "offline")
                entry["error"] = ping.get("error")
                entry["model_count"] = cached_count or (len(ANTHROPIC_MODELS) if provider == "anthropic" else 0)
            except Exception as e:
                entry["latency_ms"] = None
                entry["status"] = "online" if cached_count else "offline"
                entry["error"] = str(e)
                entry["model_count"] = cached_count
            results.append(entry)

        return {"endpoints": results}

    @router.get("/probe")
    def probe_models(request: Request, endpoint_id: Optional[str] = Query(None)):
        """Probe models with tiny completion; SSE."""
        require_admin(request)
        with SessionLocal() as db:
            q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
            if endpoint_id:
                q = q.filter(ModelEndpoint.id == endpoint_id)
            endpoints = q.all()
            ep_data = []
            for ep in endpoints:
                ep_data.append({
                    "id": ep.id,
                    "name": ep.name,
                    "base_url": ep.base_url,
                    "api_key": _resolve_probe_key(ep),
                })

        if not ep_data:
            def _empty():
                yield format_sse({'type': 'probe_done', 'total': 0, 'ok': 0})
            return StreamingResponse(_empty(), media_type="text/event-stream")

        def _stream():
            total = 0
            ok_count = 0
            for ep in ep_data:
                base = _normalize_base(ep["base_url"])
                all_models = _probe_endpoint(base, ep.get("api_key"))
                if all_models:
                    with SessionLocal() as db2:
                        ep_obj = db2.query(ModelEndpoint).filter(ModelEndpoint.id == ep["id"]).first()
                        if ep_obj:
                            ep_obj.cached_models = json.dumps(all_models)
                            db2.commit()
                if not all_models:
                    yield format_sse({'type': 'probe_start', 'endpoint': ep['name'], 'model_count': 0, 'error': 'No models found or endpoint offline'})
                    continue

                models = [m for m in all_models if _is_chat_model(m)]
                skipped = len(all_models) - len(models)
                yield format_sse({'type': 'probe_start', 'endpoint': ep['name'], 'model_count': len(models), 'skipped': skipped})

                for model_id in models:
                    total += 1
                    result = _probe_single_model(base, ep.get("api_key"), model_id, timeout=8)
                    result["type"] = "probe_result"
                    result["endpoint"] = ep["name"]
                    result["model"] = model_id
                    if result["status"] == "ok":
                        ok_count += 1
                    yield format_sse(result)

            yield format_sse({'type': 'probe_done', 'total': total, 'ok': ok_count})

        return StreamingResponse(_stream(), media_type="text/event-stream")

    _providers_cache = {"data": None, "time": 0}
    _PROVIDERS_CACHE_TTL = 30

    @router.get("/providers")
    def providers(request: Request, refresh: bool = False):
        """Available providers, cached 30s."""
        require_admin(request)
        now = _time.time()
        if not refresh and _providers_cache["data"] is not None and (now - _providers_cache["time"]) < _PROVIDERS_CACHE_TTL:
            return _providers_cache["data"]
        result = model_discovery.get_providers()
        _providers_cache["data"] = result
        _providers_cache["time"] = now
        return result

    @router.get("/discover")
    def discover_local(request: Request):
        """Scan LAN for model servers on common ports."""
        require_admin(request)
        return model_discovery.discover_models()

    # ── Admin: model endpoints CRUD ───────────────────────────────────────────

    @router.get("/model-endpoints")
    def list_model_endpoints(request: Request) -> List[Dict[str, Any]]:
        require_admin(request)
        with SessionLocal() as db:
            rows = db.query(ModelEndpoint).order_by(ModelEndpoint.created_at).all()
            results = []
            upgraded_legacy_pins = False
            for r in rows:
                all_models = _cached_model_ids(r)
                hidden = _hidden_model_ids(r)
                pinned = _normalize_model_ids(getattr(r, "pinned_models", None))
                ping = None
                base = _normalize_base(r.base_url)
                kind = _effective_endpoint_kind(r, base)
                visible, pinned = _picker_models_for_endpoint(r, base, kind)
                if _picker_requires_pinning(base, kind) and pinned and not _has_explicit_pinned_models(r):
                    r.pinned_models = json.dumps(pinned)
                    upgraded_legacy_pins = True
                is_featherless = _host_match(base, "featherless.ai") or _safe_detect_provider(base) == "featherless"
                model_inventory_count = len(pinned) if is_featherless else len(_merge_model_ids(all_models, pinned))
                picker_requires_pinning = _picker_requires_pinning(base, kind)
                status = "online" if (all_models or visible or pinned or (is_featherless and r.is_enabled)) else ("empty" if r.is_enabled else "offline")
                results.append({
                    "id": r.id,
                    "name": r.name,
                    "base_url": r.base_url,
                    "has_key": bool(r.api_key),
                    "api_key_fingerprint": _api_key_fingerprint(r.api_key),
                    "is_enabled": r.is_enabled,
                    "models": visible,
                    "model_count": model_inventory_count,
                    "picker_requires_pinning": picker_requires_pinning,
                    "pinned_models": pinned,
                    "hidden_count": len(hidden),
                    "online": status != "offline",
                    "status": status,
                    "ping_error": (ping or {}).get("error") if ping else None,
                    "model_type": getattr(r, "model_type", None) or "llm",
                    "supports_tools": getattr(r, "supports_tools", None),
                    "model_tool_modes": _model_tool_modes(r),
                    "endpoint_kind": kind,
                    "category": _classify_endpoint(base, kind),
                    "host": _is_host_endpoint(r),
                    "aliases": _model_aliases(r.id),
                    "model_refresh_mode": _endpoint_refresh_mode(r, kind),
                    "model_refresh_interval": getattr(r, "model_refresh_interval", None),
                    "model_refresh_timeout": getattr(r, "model_refresh_timeout", None),
                })
            if upgraded_legacy_pins:
                db.commit()
                _invalidate_models_cache()
            return results

    @router.post("/model-endpoints")
    def create_model_endpoint(
        request: Request,
        name: str = Form(""),
        base_url: str = Form(...),
        api_key: str = Form(""),
        skip_probe: str = Form("false"),
        require_models: str = Form("false"),
        model_type: str = Form("llm"),
        endpoint_kind: str = Form("auto"),
        model_refresh_mode: str = Form(""),
        model_refresh_interval: str = Form(""),
        model_refresh_timeout: str = Form(""),
        supports_tools: str = Form(""),
        pinned_models: str = Form(""),
        container_local: str = Form("false"),
        shared: str = Form("true"),
    ):
        require_admin(request)
        base_url = _normalize_base(base_url)
        if not base_url:
            raise HTTPException(400, "Base URL is required")
        from src.models.endpoints import resolve_url
        base_url = resolve_url(base_url)
        base_url = _rewrite_loopback_for_docker(base_url, container_local=_truthy(container_local))
        _refuse_bad_address(base_url)

        is_featherless = _host_match(base_url, "featherless.ai") or _safe_detect_provider(base_url) == "featherless"
        if not name.strip():
            if is_featherless:
                name = "Featherless.ai"
            else:
                name = base_url.replace("http://", "").replace("https://", "").split("/")[0]

        requested_kind = _normalize_endpoint_kind(endpoint_kind)
        if is_featherless and requested_kind == "auto":
            requested_kind = "api"
        if is_featherless and not pinned_models.strip():
            pinned_models = "[]"
        refresh_mode = _normalize_endpoint_refresh_mode(model_refresh_mode, requested_kind, base_url)
        refresh_interval = _parse_positive_int(model_refresh_interval, minimum=30, maximum=86400)
        refresh_timeout = _parse_positive_int(model_refresh_timeout, minimum=1, maximum=60)
        require_model_list = _truthy(require_models)
        should_probe = (
            require_model_list or requested_kind in ("api", "proxy") or not _truthy(skip_probe)
        )
        explicit_timeout = _explicit_model_list_timeout(base_url, requested_kind, refresh_timeout)

        from core.deps import get_current_user as _gcu_dedup
        _caller = _gcu_dedup(request) or None
        _incoming_api_key = api_key.strip()
        with SessionLocal() as _db_dedup:
            _same_url_rows = (
                _db_dedup.query(ModelEndpoint)
                .filter(ModelEndpoint.base_url == base_url)
                .filter((ModelEndpoint.owner.is_(None)) | (ModelEndpoint.owner == _caller))
                .order_by(ModelEndpoint.owner.desc())
                .all()
            )
            existing = None
            _empty_key_existing = None
            for _candidate in _same_url_rows:
                _candidate_key = (getattr(_candidate, "api_key", None) or "").strip()
                if _candidate_key == _incoming_api_key:
                    existing = _candidate
                    break
                if _incoming_api_key and not _candidate_key and _empty_key_existing is None:
                    _empty_key_existing = _candidate
            if existing is None and _incoming_api_key and _empty_key_existing is not None:
                existing = _empty_key_existing
            if existing:
                changed = False
                _incoming_pinned = _normalize_model_ids(pinned_models)
                if _incoming_pinned:
                    _merged_pinned = _merge_model_ids(
                        _normalize_model_ids(getattr(existing, "pinned_models", None)),
                        _incoming_pinned,
                    )
                    existing.pinned_models = json.dumps(_merged_pinned) if _merged_pinned else None
                    changed = True
                existing_kind_for_probe = requested_kind if requested_kind != "auto" else _effective_endpoint_kind(existing, base_url)
                if requested_kind != "auto" and _endpoint_kind(existing) == "auto":
                    existing.endpoint_kind = requested_kind
                    changed = True
                if model_refresh_mode or (requested_kind == "proxy" and _endpoint_refresh_mode(existing, requested_kind) != refresh_mode):
                    existing.model_refresh_mode = refresh_mode
                    changed = True
                if refresh_interval is not None:
                    existing.model_refresh_interval = refresh_interval
                    changed = True
                if refresh_timeout is not None:
                    existing.model_refresh_timeout = refresh_timeout
                    changed = True
                incoming_model_type = (model_type or "").strip() or "llm"
                if incoming_model_type and (getattr(existing, "model_type", None) or "llm") != incoming_model_type:
                    existing.model_type = incoming_model_type
                    changed = True
                if api_key.strip() and not existing.api_key:
                    existing.api_key = api_key.strip()
                    changed = True
                if require_model_list:
                    probed_models = _probe_endpoint(
                        base_url,
                        (api_key.strip() or existing.api_key or None),
                        timeout=_explicit_model_list_timeout(base_url, existing_kind_for_probe, refresh_timeout),
                    )
                    if probed_models:
                        existing.cached_models = json.dumps(probed_models)
                        changed = True
                if changed:
                    _db_dedup.commit()
                    _invalidate_models_cache()
                    _local_probe_cache["data"] = None
                existing_models = _cached_model_ids(existing)
                _existing_pinned = _normalize_model_ids(getattr(existing, "pinned_models", None))
                existing_kind = _effective_endpoint_kind(existing, existing.base_url)
                is_existing_featherless = _host_match(existing.base_url, "featherless.ai") or _safe_detect_provider(existing.base_url) == "featherless"
                existing_status = "online" if (existing.is_enabled and is_existing_featherless) else ("online" if (existing_models or _existing_pinned) else ("empty" if existing.is_enabled else "offline"))
                return {
                    "id": existing.id,
                    "name": existing.name,
                    "base_url": existing.base_url,
                    "has_key": bool(existing.api_key),
                    "api_key_fingerprint": _api_key_fingerprint(existing.api_key),
                    "models": _visible_models(
                        existing_models,
                        getattr(existing, "hidden_models", None),
                        existing.pinned_models,
                    ),
                    "pinned_models": _existing_pinned,
                    "online": existing_status != "offline",
                    "status": existing_status,
                    "existing": True,
                    "endpoint_kind": existing_kind,
                    "category": _classify_endpoint(existing.base_url, existing_kind),
                }

        model_ids = _probe_endpoint(base_url, api_key.strip() or None, timeout=explicit_timeout) if should_probe else []
        ping = {"reachable": False, "error": None}
        if (should_probe or requested_kind in ("api", "proxy")) and not model_ids:
            ping = _ping_endpoint(base_url, api_key.strip() or None, timeout=min(explicit_timeout, 10.0))
        if require_model_list and not model_ids and not is_featherless:
            raise HTTPException(400, _model_endpoint_error_message(base_url, ping))

        ep_id = str(uuid.uuid4())[:8]
        with SessionLocal() as db:
            _st_raw = (supports_tools or "").strip().lower()
            _st = True if _st_raw in ("true", "1", "yes") else (False if _st_raw in ("false", "0", "no") else None)
            _pinned = _normalize_model_ids(pinned_models)
            from core.deps import get_current_user as _gcu
            _shared_flag = (shared or "").strip().lower() in ("true", "1", "yes")
            _owner_val = None if _shared_flag else (_gcu(request) or None)
            ep = ModelEndpoint(
                id=ep_id,
                name=name.strip(),
                base_url=base_url,
                api_key=api_key.strip() or None,
                is_enabled=True,
                model_type=model_type.strip() if model_type else "llm",
                endpoint_kind=requested_kind,
                model_refresh_mode=refresh_mode,
                model_refresh_interval=refresh_interval,
                model_refresh_timeout=refresh_timeout,
                cached_models=None if is_featherless else (json.dumps(model_ids) if model_ids else None),
                pinned_models=json.dumps(_pinned) if (is_featherless or _pinned) else None,
                supports_tools=_st,
                owner=_owner_val,
            )
            db.add(ep)
            db.commit()
            from src.models.endpoints import _first_chat_model
            from src.settings.store import settings_lock
            with settings_lock():
                fresh = dict(_load_settings())
                enabled_ids = {
                    e.id
                    for e in db.query(ModelEndpoint).filter(
                        ModelEndpoint.is_enabled == True  # noqa: E712
                    ).all()
                }
                current_default_id = fresh.get("default_endpoint_id") or ""
                current_default_ep = None
                if current_default_id:
                    current_default_ep = db.query(ModelEndpoint).filter(
                        ModelEndpoint.id == current_default_id
                    ).first()
                if _default_endpoint_needs_assignment(
                    current_default_id,
                    enabled_ids,
                    current_default_endpoint=current_default_ep,
                    current_default_model=fresh.get("default_model") or "",
                ):
                    fresh["default_endpoint_id"] = ep.id
                    fresh["default_model"] = _first_chat_model(model_ids) or ""
                    _save_settings(fresh)
            _invalidate_models_cache()
            _local_probe_cache["data"] = None

        is_online = bool(model_ids) or bool(_pinned) or bool(ping.get("reachable")) or (is_featherless and ping.get("reachable"))
        is_status = "online" if (model_ids or _pinned or (is_featherless and ping.get("reachable"))) else ("loading" if ping.get("loading") else ("empty" if ping.get("reachable") else "offline"))
        return {
            "id": ep_id,
            "name": name.strip(),
            "base_url": base_url,
            "has_key": bool(api_key.strip()),
            "api_key_fingerprint": _api_key_fingerprint(api_key),
            "models": _merge_model_ids(model_ids, _pinned),
            "pinned_models": _pinned,
            "online": is_online,
            "status": is_status,
            "ping_error": ping.get("error") if ping else None,
            "endpoint_kind": requested_kind,
            "category": _classify_endpoint(base_url, requested_kind),
        }

    @router.post("/model-endpoints/test")
    def test_model_endpoint(
        request: Request,
        base_url: str = Form(...),
        api_key: str = Form(""),
        endpoint_kind: str = Form("auto"),
        model_refresh_timeout: str = Form(""),
    ):
        require_admin(request)
        base_url = _normalize_base(base_url)
        if not base_url:
            raise HTTPException(400, "Base URL is required")
        from src.models.endpoints import resolve_url
        base_url = resolve_url(base_url)
        base_url = _rewrite_loopback_for_docker(base_url)
        _refuse_bad_address(base_url)
        requested_kind = _normalize_endpoint_kind(endpoint_kind)
        is_featherless = _host_match(base_url, "featherless.ai") or _safe_detect_provider(base_url) == "featherless"
        if is_featherless and requested_kind == "auto":
            requested_kind = "api"
        configured_timeout = _parse_positive_int(model_refresh_timeout, minimum=1, maximum=60)
        probe_timeout = _explicit_model_list_timeout(base_url, requested_kind, configured_timeout)
        models = _probe_endpoint(base_url, api_key.strip() or None, timeout=probe_timeout)
        ping = {"reachable": True, "error": None} if models else _ping_endpoint(base_url, api_key.strip() or None, timeout=min(probe_timeout, 10.0))
        is_online = bool(models) or bool(ping.get("reachable")) or (is_featherless and ping.get("reachable"))
        is_status = "online" if (models or (is_featherless and ping.get("reachable"))) else ("loading" if ping.get("loading") else ("empty" if ping.get("reachable") else "offline"))
        return {
            "base_url": base_url,
            "online": is_online,
            "status": is_status,
            "ping_error": ping.get("error") if ping else None,
            "models": models,
            "count": len(models),
            "endpoint_kind": requested_kind,
            "category": _classify_endpoint(base_url, requested_kind),
        }

    @router.get("/model-endpoints/{ep_id}/probe")
    def probe_endpoint_models(ep_id: str, request: Request):
        """Re-probe endpoint models; SSE."""
        require_admin(request)
        with SessionLocal() as db:
            ep = db.query(ModelEndpoint).filter(ModelEndpoint.id == ep_id).first()
            if not ep:
                raise HTTPException(404, "Endpoint not found")
            ep_data = {"id": ep.id, "name": ep.name, "base_url": ep.base_url, "api_key": _resolve_probe_key(ep)}

        base = _normalize_base(ep_data["base_url"])
        all_models = _probe_endpoint(base, ep_data["api_key"])
        chat_models = [m for m in all_models if _is_chat_model(m)]
        skipped = len(all_models) - len(chat_models)

        def _stream():
            yield format_sse({'type': 'probe_start', 'endpoint': ep_data['name'], 'model_count': len(chat_models), 'skipped': skipped})
            failed = []
            ok_count = 0
            for mid in chat_models:
                result = _probe_single_model(base, ep_data["api_key"], mid, timeout=8)
                result["model"] = mid
                result["type"] = "probe_result"
                result["endpoint"] = ep_data["name"]
                if result["status"] == "ok":
                    ok_count += 1
                else:
                    failed.append(mid)
                yield format_sse(result)

            with SessionLocal() as db2:
                ep_obj = db2.query(ModelEndpoint).filter(ModelEndpoint.id == ep_id).first()
                if ep_obj:
                    ep_obj.hidden_models = json.dumps(failed) if failed else None
                    if all_models:
                        ep_obj.cached_models = json.dumps(all_models)
                    db2.commit()
            _invalidate_models_cache()

            yield format_sse({'type': 'probe_done', 'total': len(all_models), 'ok': ok_count, 'hidden': len(failed)})

        return StreamingResponse(_stream(), media_type="text/event-stream")

    @router.get("/model-endpoints/{ep_id}/models")
    def list_endpoint_models(
        ep_id: str,
        request: Request,
        response: Response,
        refresh: bool = False,
        refresh_timeout: Optional[int] = Query(None, ge=1, le=60),
    ):
        """Endpoint models with hidden state."""
        require_admin(request)
        with SessionLocal() as db:
            ep = db.query(ModelEndpoint).filter(ModelEndpoint.id == ep_id).first()
            if not ep:
                raise HTTPException(404, "Endpoint not found")
            hidden = _hidden_model_ids(ep)
            all_models = _cached_model_ids(ep)
            base = _normalize_base(ep.base_url)
            kind = _effective_endpoint_kind(ep, base)
            picker_requires_pinning = _picker_requires_pinning(base, kind)
            if refresh:
                category = _classify_endpoint(base, kind)
                timeout = _manual_refresh_timeout(ep, category, refresh_timeout)
                try:
                    probed = _probe_endpoint(base, _resolve_probe_key(ep), timeout=timeout)
                except Exception as exc:
                    logger.warning("Manual model refresh failed for endpoint %s at %s: %s", ep_id, base, exc)
                    probed = []
                if probed:
                    all_models = probed
                    ep.cached_models = json.dumps(all_models)
                    db.commit()
                    _invalidate_models_cache()
                    response.headers["X-Model-Refresh-Status"] = "refreshed"
                    response.headers["X-Model-Refresh-Count"] = str(len(probed))
                else:
                    response.headers["X-Model-Refresh-Status"] = "failed"
                    response.headers["X-Model-Refresh-Warning"] = "Model refresh failed or returned no models; kept cached models."
            _, pinned = _picker_models_for_endpoint(ep, base, kind)
            pinned_set = set(pinned)
            tool_modes = _model_tool_modes(ep)
            from src.models.hosts import model_aliases
            aliases = model_aliases(ep.id)
            from src.models.hosts import model_output_caps
            from src.constants import MODEL_OUTPUT_CAP_NONE
            caps = model_output_caps(ep.id)
            from src.models.hosts import model_slot_overrides
            slot_overrides = model_slot_overrides(ep.id)
            from src.models.hosts import load_all_options
            _opts = load_all_options().get(str(ep.id)) or {}
            keep_thinking = _opts.get("model_preserve_thinking") or {}
            think_budgets = _opts.get("thinking_budgets") or {}
            sampling = _opts.get("sampling") or {}
            from src.models.llm.sampling import describe as describe_sampling
            from src.models.reasoning_effort import keep_thinking_default, thinking_metadata
            chat_url = build_chat_url(base)
            rows = []
            for m in _merge_model_ids(all_models, pinned):
                meta = thinking_metadata(m, chat_url, ep.id)
                rows.append({
                    "id": m,
                    "display": aliases.get(m) or m.split("/")[-1],
                    "alias": aliases.get(m, ""),
                    "is_hidden": m in hidden,
                    "is_pinned": m in pinned_set,
                    "picker_requires_pinning": picker_requires_pinning,
                    "tool_mode": tool_modes.get(m, ""),
                    "reasoning_supported": bool(meta and meta["supported_reasoning_levels"]),
                    "thinking_toggle": bool(meta and meta["thinking_toggle"]),
                    "can_turn_off": bool(meta and meta["can_turn_off"]),
                    "reasoning_default": (meta or {}).get("thinking_default") or "",
                    "output_cap": caps[m] if isinstance(caps.get(m), int) else 0,
                    "output_cap_none": caps.get(m) == MODEL_OUTPUT_CAP_NONE,
                    "parallel_slots": int(slot_overrides.get(m) or 0),
                    "preserve_thinking": keep_thinking.get(m) or "auto",
                    "keep_thinking_auto": keep_thinking_default(chat_url, m),
                    "thinking_budget": int(think_budgets.get(m) or 0),
                    **describe_sampling(chat_url, m, sampling.get(m)),
                })
            return rows

    @router.patch("/model-endpoints/{ep_id}/models")
    async def update_hidden_models(ep_id: str, request: Request):
        """Bulk update hidden/pinned lists; only present keys."""
        require_admin(request)
        with SessionLocal() as db:
            ep = db.query(ModelEndpoint).filter(ModelEndpoint.id == ep_id).first()
            if not ep:
                raise HTTPException(404, "Endpoint not found")
            body = await json_object(request)
            if "hidden" in body:
                hidden = body.get("hidden")
                if not isinstance(hidden, list):
                    raise HTTPException(400, "hidden must be a list of model IDs")
                base = _normalize_base(ep.base_url)
                kind = _effective_endpoint_kind(ep, base)
                if _picker_requires_pinning(base, kind):
                    selected = _visible_models(_cached_model_ids(ep), hidden, None)
                    ep.pinned_models = json.dumps(selected)
                    ep.hidden_models = None
                else:
                    ep.hidden_models = json.dumps(hidden) if hidden else None
            if "pinned_models" in body or "pinned" in body:
                pinned = _normalize_model_ids(body.get("pinned_models", body.get("pinned")))
                base = _normalize_base(ep.base_url)
                kind = _effective_endpoint_kind(ep, base)
                if _picker_requires_pinning(base, kind):
                    ep.pinned_models = json.dumps(pinned)
                    ep.hidden_models = None
                else:
                    ep.pinned_models = json.dumps(pinned) if pinned else None
            if "model_tool_modes" in body:
                raw_modes = body.get("model_tool_modes")
                if not isinstance(raw_modes, dict):
                    raise HTTPException(400, "model_tool_modes must be an object")
                modes = _model_tool_modes(ep)
                for model_id, mode in raw_modes.items():
                    model_id = str(model_id or "").strip()
                    if not model_id:
                        continue
                    normalized = _normalize_model_tool_mode(mode)
                    if normalized:
                        modes[model_id] = normalized
                    else:
                        modes.pop(model_id, None)
                ep.model_tool_modes = json.dumps(modes) if modes else None
            if "aliases" in body:
                raw_aliases = body.get("aliases")
                if not isinstance(raw_aliases, dict):
                    raise HTTPException(400, "aliases must be an object")
                from src.models.hosts import set_model_alias
                for model_id, alias in raw_aliases.items():
                    try:
                        set_model_alias(ep.id, str(model_id), str(alias or ""))
                    except ValueError as exc:
                        raise HTTPException(400, str(exc))
            if "reasoning_defaults" in body:
                raw_defaults = body.get("reasoning_defaults")
                if not isinstance(raw_defaults, dict):
                    raise HTTPException(400, "reasoning_defaults must be an object")
                from src.models.hosts import set_model_reasoning_default
                for model_id, level in raw_defaults.items():
                    try:
                        set_model_reasoning_default(ep.id, str(model_id), str(level or ""))
                    except ValueError as exc:
                        raise HTTPException(400, str(exc))
            if "output_caps" in body:
                raw_caps = body.get("output_caps")
                if not isinstance(raw_caps, dict):
                    raise HTTPException(400, "output_caps must be an object")
                from src.models.hosts import set_model_output_cap
                for model_id, cap in raw_caps.items():
                    try:
                        set_model_output_cap(ep.id, str(model_id), cap)
                    except ValueError as exc:
                        raise HTTPException(400, str(exc))
            saved_sampling = {}
            if "sampling" in body:
                raw_sampling = body.get("sampling")
                if not isinstance(raw_sampling, dict):
                    raise HTTPException(400, "sampling must be an object")
                from src.models.hosts import set_model_sampling
                from src.models.llm.sampling import describe as describe_sampling
                for model_id, values in raw_sampling.items():
                    try:
                        saved = set_model_sampling(ep.id, str(model_id), values)
                    except ValueError as exc:
                        raise HTTPException(400, str(exc))
                    saved_sampling[model_id] = describe_sampling(
                        build_chat_url(_normalize_base(ep.base_url)), str(model_id), saved.get(str(model_id).strip()))
            for field, setter_name in (("preserve_thinking", "set_model_preserve_thinking"),
                                       ("thinking_budgets", "set_model_thinking_budget")):
                if field not in body:
                    continue
                raw = body.get(field)
                if not isinstance(raw, dict):
                    raise HTTPException(400, f"{field} must be an object")
                from src.models import hosts as _mh
                if raw and not _mh.is_host_endpoint(ep):
                    raise HTTPException(400, "Thinking settings apply to local hosts only")
                for model_id, value in raw.items():
                    try:
                        getattr(_mh, setter_name)(ep.id, str(model_id), value)
                    except ValueError as exc:
                        raise HTTPException(400, str(exc))
            if "model_slots" in body:
                raw_slots = body.get("model_slots")
                if not isinstance(raw_slots, dict):
                    raise HTTPException(400, "model_slots must be an object")
                from src.models.hosts import is_host_endpoint, set_model_slots
                if raw_slots and not is_host_endpoint(ep):
                    raise HTTPException(400, "Parallel slots apply to local hosts only")
                for model_id, value in raw_slots.items():
                    try:
                        set_model_slots(ep.id, str(model_id), value)
                    except ValueError as exc:
                        raise HTTPException(400, str(exc))
            db.commit()
            _invalidate_models_cache()
            hidden_count = len(json.loads(ep.hidden_models)) if ep.hidden_models else 0
            pinned_count = len(json.loads(ep.pinned_models)) if ep.pinned_models else 0
            return {
                "id": ep_id,
                "hidden_count": hidden_count,
                "pinned_count": pinned_count,
                "model_tool_modes": _model_tool_modes(ep),
                **({"sampling": saved_sampling} if saved_sampling else {}),
            }

    @router.get("/model-endpoints/{ep_id}/catalog-search")
    async def search_endpoint_catalog(
        ep_id: str,
        request: Request,
        q: str = Query(..., min_length=2, max_length=100),
        page: int = Query(1, ge=1),
        per_page: int = Query(50, ge=1, le=100),
    ):
        """Catalog search (Featherless)."""
        require_admin(request)
        q_clean = q.strip()
        if len(q_clean) < 2:
            raise HTTPException(400, "Search query must be at least 2 characters")

        with SessionLocal() as db:
            ep = db.query(ModelEndpoint).filter(ModelEndpoint.id == ep_id).first()
            if not ep:
                raise HTTPException(404, "Endpoint not found")
            base = _normalize_base(ep.base_url)
            is_featherless = _host_match(base, "featherless.ai") or _safe_detect_provider(base) == "featherless"
            if not is_featherless:
                raise HTTPException(400, "Catalog search is only supported for Featherless endpoints")
            api_key = _resolve_probe_key(ep) or (ep.api_key.strip() if getattr(ep, "api_key", None) else None)
            if not api_key:
                raise HTTPException(400, "Featherless endpoint has no API key configured")

        try:
            page = max(int(page or 1), 1)
        except Exception:
            page = 1
        try:
            per_page = min(max(int(per_page or 50), 1), 100)
        except Exception:
            per_page = 50

        cache_key = (ep_id, q_clean.lower(), page, per_page)
        now = _time.time()
        with _featherless_search_cache_lock:
            cached_entry = _featherless_search_cache.get(cache_key)
            if cached_entry:
                ts, cached_data = cached_entry
                if now - ts < 45.0:
                    return cached_data
                else:
                    _featherless_search_cache.pop(cache_key, None)

        models_url = f"{base}/models" if base.endswith("/v1") else f"{base.rstrip('/')}/v1/models"
        params = {
            "q": q_clean,
            "available_on_current_plan": "true",
            "status": "active",
            "conversational": "true",
            "page": page,
            "per_page": per_page,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=10.0, verify=llm_verify()) as client:
                r = await client.get(models_url, params=params, headers=headers)
                if r.status_code in (401, 403):
                    raise HTTPException(r.status_code, "Featherless API key invalid or unauthorized")
                if r.status_code == 429:
                    raise HTTPException(429, "Featherless rate limit exceeded; please try again shortly")
                if r.status_code >= 500:
                    raise HTTPException(502, f"Featherless upstream error: HTTP {r.status_code}")
                if r.status_code >= 400:
                    raise HTTPException(r.status_code, f"Featherless API error: HTTP {r.status_code}")
                data = r.json()
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code if exc.response is not None else 502
            if code in (401, 403):
                raise HTTPException(code, "Featherless API key invalid or unauthorized")
            if code == 429:
                raise HTTPException(429, "Featherless rate limit exceeded; please try again shortly")
            raise HTTPException(502 if code >= 500 else code, f"Featherless API error: HTTP {code}")
        except httpx.TimeoutException:
            raise HTTPException(504, "Featherless search request timed out")
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning("Featherless catalog search failed: %s", exc)
            raise HTTPException(502, f"Failed to connect to Featherless: {str(exc)[:120]}")

        raw_items = data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        normalized_items = []
        for m in (raw_items or []):
            if not isinstance(m, dict):
                continue
            m_id = m.get("id")
            if not m_id or not isinstance(m_id, str):
                continue
            normalized_items.append({
                "id": m_id,
                "name": m.get("name") or m_id,
                "context_length": m.get("context_length"),
                "max_completion_tokens": m.get("max_completion_tokens"),
                "is_gated": bool(m.get("is_gated", False)),
                "available_on_current_plan": bool(m.get("available_on_current_plan", True)),
            })

        total_val = None
        if isinstance(data, dict):
            for k in ("total", "count", "total_count"):
                v = data.get(k)
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0:
                    total_val = int(v)
                    break

        if total_val is not None:
            has_more = (page * per_page) < total_val and len(normalized_items) > 0
        else:
            has_more = len(normalized_items) == per_page

        result = {
            "items": normalized_items,
            "page": page,
            "per_page": per_page,
            "has_more": has_more,
        }
        if total_val is not None:
            result["total"] = total_val

        with _featherless_search_cache_lock:
            if len(_featherless_search_cache) >= 200:
                expired_keys = [k for k, (t, _) in _featherless_search_cache.items() if now - t >= 45.0]
                for k in expired_keys:
                    _featherless_search_cache.pop(k, None)
                if len(_featherless_search_cache) >= 200:
                    oldest_key = min(_featherless_search_cache.keys(), key=lambda k: _featherless_search_cache[k][0])
                    _featherless_search_cache.pop(oldest_key, None)
            _featherless_search_cache[cache_key] = (now, result)

        return result

    @router.get("/default-chat")
    def get_default_chat(request: Request):
        # Global main role; endpoint must be caller-visible.
        from core.deps import get_current_user as _gcu
        try:
            _user = _gcu(request) or ""
        except Exception:
            _user = ""
        settings = _load_settings()
        _is_admin = False
        try:
            auth_mgr = getattr(request.app.state, "auth_manager", None)
            if _user and auth_mgr is not None and getattr(auth_mgr, "is_admin", None):
                _is_admin = bool(auth_mgr.is_admin(_user))
        except Exception:
            _is_admin = False
        ep_id = settings.get("default_endpoint_id", "")
        model = settings.get("default_model", "")
        if not ep_id:
            from src.models.role_resolve import loaded_target
            try:
                loaded = loaded_target("main", settings)
            except Exception:
                loaded = None
            if loaded and loaded.get("usable"):
                ep_id, model = loaded["endpoint_id"], loaded["model"]
        with SessionLocal() as db:
            ep = None
            if ep_id:
                ep_q = db.query(ModelEndpoint).filter(
                    ModelEndpoint.id == ep_id, ModelEndpoint.is_enabled == True
                )
                if _user and not _is_admin:
                    ep_q = owner_filter(ep_q, ModelEndpoint, _user)
                ep = ep_q.first()
            if not ep:
                _last_q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
                if _user and not _is_admin:
                    _last_q = owner_filter(_last_q, ModelEndpoint, _user, include_shared=False)
                ep = _last_q.first()
            if not ep:
                return {"endpoint_id": "", "endpoint_url": "", "model": ""}
            base = _normalize_base(ep.base_url)
            chat_url = build_chat_url(base)
            if not model and (getattr(ep, "cached_models", None) or getattr(ep, "pinned_models", None)):
                try:
                    visible = _visible_models(ep.cached_models, getattr(ep, "hidden_models", None), getattr(ep, "pinned_models", None))
                    model = next((m for m in visible if _is_chat_model(m)), "")
                except Exception:
                    pass
            return {"endpoint_id": ep.id, "endpoint_url": chat_url, "model": model,
                    "endpoint_name": getattr(ep, "name", "") or ""}

    @router.patch("/model-endpoints/{ep_id}")
    async def toggle_model_endpoint(ep_id: str, request: Request):
        require_admin(request)
        body = await json_object(request, required=False)
        with SessionLocal() as db:
            ep = db.query(ModelEndpoint).filter(ModelEndpoint.id == ep_id).first()
            if not ep:
                raise HTTPException(404, "Endpoint not found")
            if body:
                if "supports_tools" in body:
                    v = body["supports_tools"]
                    ep.supports_tools = {True: True, False: False, 'true': True, 'false': False, 1: True, 0: False}.get(v)
                if "is_enabled" in body:
                    v_ie = body['is_enabled']
                    ep.is_enabled = v_ie.lower() in ('true', '1', 'yes') if isinstance(v_ie, str) else bool(v_ie)
                if "name" in body and isinstance(body["name"], str):
                    ep.name = body["name"].strip() or ep.name
                if "model_type" in body and isinstance(body["model_type"], str):
                    ep.model_type = body["model_type"].strip() or ep.model_type
                if "pinned_models" in body:
                    _pinned = _normalize_model_ids(body["pinned_models"])
                    _base_for_pins = _normalize_base(ep.base_url)
                    _kind_for_pins = _effective_endpoint_kind(ep, _base_for_pins)
                    if _picker_requires_pinning(_base_for_pins, _kind_for_pins):
                        ep.pinned_models = json.dumps(_pinned)
                        ep.hidden_models = None
                    else:
                        ep.pinned_models = json.dumps(_pinned) if _pinned else None
                if "endpoint_kind" in body:
                    ep.endpoint_kind = _normalize_endpoint_kind(body.get("endpoint_kind"))
                if "model_refresh_mode" in body:
                    ep.model_refresh_mode = _normalize_endpoint_refresh_mode(
                        body.get("model_refresh_mode"),
                        _endpoint_kind(ep),
                        ep.base_url,
                    )
                if "model_refresh_interval" in body:
                    interval = _parse_positive_int(body.get("model_refresh_interval"), minimum=30, maximum=86400)
                    ep.model_refresh_interval = interval
                if "model_refresh_timeout" in body:
                    timeout = _parse_positive_int(body.get("model_refresh_timeout"), minimum=1, maximum=60)
                    ep.model_refresh_timeout = timeout
                if "api_key" in body and isinstance(body["api_key"], str):
                    _new_key = body["api_key"].strip()
                    ep.api_key = _new_key or None
                if "base_url" in body and isinstance(body["base_url"], str):
                    _new_base = body["base_url"].strip().rstrip("/")
                    for _suffix in ("/models", "/chat/completions", "/completions", "/v1/messages"):
                        if _new_base.endswith(_suffix):
                            _new_base = _new_base[: -len(_suffix)].rstrip("/")
                    _new_base = _normalize_base(_new_base)
                    if _new_base and _new_base != ep.base_url:
                        await asyncio.to_thread(_refuse_bad_address, _new_base)
                        ep.base_url = _new_base
            else:
                ep.is_enabled = not ep.is_enabled
            db.commit()
            _invalidate_models_cache()
            _local_probe_cache["data"] = None
            return {
                "id": ep.id,
                "is_enabled": ep.is_enabled,
                "supports_tools": ep.supports_tools,
                "name": ep.name,
                "model_type": ep.model_type,
                "base_url": ep.base_url,
                "pinned_models": _normalize_model_ids(getattr(ep, "pinned_models", None)),
                "model_tool_modes": _model_tool_modes(ep),
                "endpoint_kind": getattr(ep, "endpoint_kind", None) or "auto",
                "model_refresh_mode": getattr(ep, "model_refresh_mode", None) or "auto",
                "model_refresh_interval": getattr(ep, "model_refresh_interval", None),
                "model_refresh_timeout": getattr(ep, "model_refresh_timeout", None),
            }

    def _settings_using_endpoint(ep_id: str) -> list:
        return _endpoint_settings_using_endpoint(_load_settings(), ep_id, include_speech=True)

    @router.get("/model-endpoints/{ep_id}/dependents")
    def get_endpoint_dependents(ep_id: str, request: Request):
        require_admin(request)
        return {"dependents": _settings_using_endpoint(ep_id)}

    @router.delete("/model-endpoints/{ep_id}")
    def delete_model_endpoint(ep_id: str, request: Request):
        require_admin(request)
        with SessionLocal() as db:
            ep = db.query(ModelEndpoint).filter(ModelEndpoint.id == ep_id).first()
            if not ep:
                raise HTTPException(404, "Endpoint not found")
            return delete_endpoint_with_cleanup(db, ep)


    @router.get("/tools")
    def list_tools():
        """Tools with enabled/disabled status."""
        from src.tools.types import TOOL_TAGS
        from src.tools.categories import categories_payload, tools_payload
        settings = _load_settings()
        disabled = set(settings.get("disabled_tools", []))
        from src.trust.safety_labels import labels_payload
        rows = tools_payload(sorted(TOOL_TAGS), disabled)
        from src.tools.instructions import flags as instruction_flags
        marks = instruction_flags([r["id"] for r in rows], settings)
        for row in rows:
            if row["id"] in marks:
                row["instructions"] = marks[row["id"]]
        return {"tools": rows, "categories": categories_payload(),
                "safety_labels": labels_payload()}

    class ToolsUpdate(BaseModel):
        disabled: list = []

    @router.post("/tools")
    def update_tools(body: ToolsUpdate, request: Request):
        """Update disabled tools."""
        require_admin(request)
        from src.settings.store import settings_lock
        from src.trust.safety_labels import without_locked
        disabled = without_locked(body.disabled)  # always-on never off
        with settings_lock():
            settings = _load_settings()
            settings["disabled_tools"] = disabled
            _save_settings(settings)
        return {"ok": True, "disabled": disabled}

    class ToolsByLabel(BaseModel):
        label: str
        enabled: bool = False

    @router.post("/tools/by-label")
    def update_tools_by_label(body: ToolsByLabel, request: Request):
        require_admin(request)
        from src.tools.types import TOOL_TAGS
        from src.tools.categories import tools_payload
        from src.trust.safety_labels import bulk_disabled
        from src.settings.store import settings_lock
        with settings_lock():
            settings = _load_settings()
            current = list(settings.get("disabled_tools") or [])
            rows = tools_payload(sorted(TOOL_TAGS), current)
            try:
                disabled, changed, skipped = bulk_disabled(rows, current, body.label, body.enabled)
            except ValueError as exc:
                raise HTTPException(400, str(exc))
            if changed:
                settings["disabled_tools"] = disabled
                _save_settings(settings)
        return {"ok": True, "disabled": disabled, "changed": changed, "skipped": skipped}

    class ToolInstructions(BaseModel):
        text: str

    @router.get("/tools/{name}/instructions")
    def get_tool_instructions(name: str, request: Request):
        require_admin(request)
        from src.tools import instructions as tool_instructions
        out = tool_instructions.instructions(name)
        if out is None:
            raise HTTPException(404, f"No built-in instructions for {name!r}")
        return out

    @router.put("/tools/{name}/instructions")
    def put_tool_instructions(name: str, body: ToolInstructions, request: Request):
        require_admin(request)
        from src.tools import instructions as tool_instructions
        try:
            return tool_instructions.save(name, body.text)
        except KeyError:
            raise HTTPException(404, f"No built-in instructions for {name!r}")
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @router.delete("/tools/{name}/instructions")
    def reset_tool_instructions(name: str, request: Request):
        require_admin(request)
        from src.tools import instructions as tool_instructions
        try:
            return tool_instructions.reset(name)
        except KeyError:
            raise HTTPException(404, f"No built-in instructions for {name!r}")

    def _own_chat(session_id: str, request: Request) -> None:
        user = effective_user(request)
        with SessionLocal() as db:
            row = db.query(DbSession.owner).filter(DbSession.id == session_id).first()
        if row is None or (user and row.owner != user):
            raise HTTPException(404, "Chat not found")

    @router.get("/image-guard/{session_id}")
    def image_guard_state(session_id: str, request: Request):
        from src.models import image_guard
        _own_chat(session_id, request)
        return {"waiting": image_guard.waiting(session_id)}

    @router.post("/image-guard/{session_id}/dismiss")
    def dismiss_image_guard(session_id: str, request: Request):
        from src.models import image_guard
        _own_chat(session_id, request)
        image_guard.clear(session_id)
        return {"ok": True}

    router._should_refresh_endpoint = _should_refresh_endpoint
    router._search_endpoint_catalog = search_endpoint_catalog
    return router
