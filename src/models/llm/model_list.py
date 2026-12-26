import hashlib
import httpx
import json
import threading
import time
from typing import Dict, List, Optional, Tuple
from src.models.llm.hosts import LLMConfig, logger
from src.models.llm.providers import (
    ANTHROPIC_MODELS, _detect_provider, _ollama_api_root, httpx_get_kimi_aware,
)


def _normalize_anthropic_url(url: str) -> str:
    url = url.rstrip("/")
    if url.endswith("/v1/messages"):
        return url
    if url.endswith("/v1"):
        return url + "/messages"
    return url + "/v1/messages"


def _model_list_base(url: str) -> str:
    """Model/chat URLs -> endpoint base."""
    base = (url or "").strip().rstrip("/")
    for suffix in ("/models", "/chat/completions", "/completions", "/v1/messages", "/responses"):
        if base.endswith(suffix):
            base = base[: -len(suffix)].rstrip("/")
    for suffix in ("/chat", "/tags", "/generate"):
        if base.endswith("/api" + suffix):
            base = base[: -len(suffix)].rstrip("/")
    return base


def _parse_model_cache(raw) -> List[str]:
    if not raw:
        return []
    try:
        models = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return []
    if not isinstance(models, list):
        return []
    out = []
    seen = set()
    for item in models:
        mid = str(item or "").strip()
        if not mid or mid in seen:
            continue
        out.append(mid)
        seen.add(mid)
    return out


def _configured_cached_model_ids(
    endpoint_url: str,
    *,
    owner: Optional[str] = None,
    endpoint_id: Optional[str] = None,
) -> List[str]:
    """Cached models for endpoint matching ``endpoint_url``."""
    target = _model_list_base(endpoint_url)
    if not target:
        return []
    try:
        from core.database import SessionLocal, ModelEndpoint
    except Exception:
        return []
    db = SessionLocal()
    try:
        q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
        if endpoint_id:
            q = q.filter(ModelEndpoint.id == endpoint_id)
        if owner:
            from core.deps import owner_filter
            q = owner_filter(q, ModelEndpoint, owner)
        rows = q.all()
        for ep in rows:
            if _model_list_base(getattr(ep, "base_url", "")) != target:
                continue
            models = _parse_model_cache(getattr(ep, "cached_models", None) or getattr(ep, "models", None))
            if not models:
                continue
            hidden = set(_parse_model_cache(getattr(ep, "hidden_models", None)))
            return [m for m in models if m not in hidden]
    except Exception:
        return []
    finally:
        try:
            db.close()
        except Exception:
            pass
    return []


_model_ids_cache: Dict[str, Tuple[float, List[str]]] = {}


_model_ids_cache_lock = threading.Lock()


_model_reprobe_at: Dict[tuple, float] = {}


def _model_ids_cache_key(base_chat_url: str, headers: Optional[Dict]) -> str:
    digest = hashlib.sha256(
        json.dumps(sorted((str(k).lower(), str(v)) for k, v in (headers or {}).items())).encode()
    ).hexdigest()[:16]
    return f"{base_chat_url}\0{digest}"


def _model_ids_cache_get(key: str) -> Optional[List[str]]:
    from src.constants import MODEL_IDS_CACHE_SECONDS

    with _model_ids_cache_lock:
        row = _model_ids_cache.get(key)
        if row is None:
            return None
        if time.monotonic() - row[0] > MODEL_IDS_CACHE_SECONDS:
            _model_ids_cache.pop(key, None)
            return None
        return list(row[1])


def _model_ids_cache_put(key: str, model_ids: List[str]) -> None:
    from src.constants import MODEL_IDS_CACHE_MAX

    if not model_ids:
        return
    with _model_ids_cache_lock:
        _model_ids_cache.pop(key, None)
        _model_ids_cache[key] = (time.monotonic(), list(model_ids))
        while len(_model_ids_cache) > MODEL_IDS_CACHE_MAX:
            _model_ids_cache.pop(next(iter(_model_ids_cache)))


def list_model_ids(
    base_chat_url: str,
    timeout: int = LLMConfig.DEFAULT_TIMEOUT,
    headers: Optional[Dict] = None,
    *,
    owner: Optional[str] = None,
    endpoint_id: Optional[str] = None,
    fresh: bool = False,
) -> List[str]:
    """Model ids from endpoint; ``fresh`` skips and refills TTL cache."""
    cached = _configured_cached_model_ids(base_chat_url, owner=owner, endpoint_id=endpoint_id)
    if cached:
        return cached
    provider = _detect_provider(base_chat_url)
    if provider == "anthropic":
        return list(ANTHROPIC_MODELS)
    cache_key = _model_ids_cache_key(base_chat_url, headers)
    hit = None if fresh else _model_ids_cache_get(cache_key)
    if hit is not None:
        return hit
    try:
        h = {}
        if headers:
            h.update(headers)
        if provider == "ollama":
            models_url = _ollama_api_root(base_chat_url) + "/tags"
        else:
            from src.models.endpoints import build_models_url

            models_url = build_models_url(base_chat_url)
        r = httpx_get_kimi_aware(models_url, h, timeout=timeout)
        r.raise_for_status()
        data = r.json()
        items = data if isinstance(data, list) else (data.get("data") or [])
        model_ids = [m.get("id") for m in items if isinstance(m, dict) and m.get("id")]
        if not model_ids and isinstance(data, dict):
            model_ids = [
                m.get("name") or m.get("model")
                for m in (data.get("models") or [])
                if m.get("name") or m.get("model")
            ]
        _model_ids_cache_put(cache_key, model_ids)
        return model_ids
    except Exception:
        try:
            if ":11434" in base_chat_url or "ollama" in base_chat_url.lower():
                root = base_chat_url.replace("/v1/chat/completions", "").replace("/chat/completions", "").rstrip("/")
                r = httpx.get(root + "/api/tags", timeout=timeout)
                r.raise_for_status()
                model_ids = [m.get("name") or m.get("model") for m in (r.json().get("models") or []) if m.get("name") or m.get("model")]
                _model_ids_cache_put(cache_key, model_ids)
                return model_ids
        except Exception as e:
            logger.warning("Failed to fetch model list from configured endpoint", exc_info=e)
        return []


def normalize_model_id(
    endpoint_url: str,
    requested: str,
    timeout: int = LLMConfig.DEFAULT_TIMEOUT,
    *,
    owner: Optional[str] = None,
    endpoint_id: Optional[str] = None,
) -> Optional[str]:
    """Match model id to available models; miss re-probes once past cache."""
    import os as _os
    from src.constants import MODEL_IDS_CACHE_MAX, MODEL_IDS_CACHE_SECONDS
    req_base = _os.path.basename(requested.rstrip("/"))
    miss_key = (endpoint_url, owner or "", endpoint_id or "", requested)
    for fresh in (False, True):
        if fresh:
            now = time.monotonic()
            with _model_ids_cache_lock:
                last = _model_reprobe_at.get(miss_key)
                if last is not None and now - last < MODEL_IDS_CACHE_SECONDS:
                    return None
                _model_reprobe_at.pop(miss_key, None)
                _model_reprobe_at[miss_key] = now
                while len(_model_reprobe_at) > MODEL_IDS_CACHE_MAX:
                    _model_reprobe_at.pop(next(iter(_model_reprobe_at)))
        avail = list_model_ids(endpoint_url, timeout, owner=owner, endpoint_id=endpoint_id, fresh=fresh)
        if not avail:
            return None
        if requested in avail:
            return requested
        for a in avail:
            if _os.path.basename(a.rstrip("/")) == req_base:
                return a
    return None
