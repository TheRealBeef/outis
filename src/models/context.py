"""Model context window lookup/cache + token estimates."""

import logging
import sys
import time
from typing import Dict, List, Optional, Tuple

from urllib.parse import urlparse

import httpx

from src.constants import MULTIMODAL_IMAGE_TOKEN_RESERVE, TOKEN_ESTIMATE_CHAR_FACTOR, VISION_DIMS_CACHE_MAX

logger = logging.getLogger(__name__)


def server_root(url: str) -> str:
    """The model server's own address: ``/v1/...`` or the last path part cut, a bare host kept."""
    url = str(url or "").strip()
    if "/v1" in url:
        return url.split("/v1")[0]
    head, _, _last = url.rpartition("/")
    return url if head.endswith("/") or not head else head


def _normalize_base_for_compare(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    for suffix in ("/chat/completions", "/models", "/completions", "/v1/messages"):
        if url.endswith(suffix):
            url = url[: -len(suffix)].rstrip("/")
    return url


_KIND_CACHE: Dict[str, tuple] = {}
_KIND_GEN = [0]


def _endpoint_rows_changed(*_a) -> None:
    _KIND_GEN[0] += 1
    _KIND_CACHE.clear()


def _watch_endpoints() -> None:
    if getattr(_watch_endpoints, "done", False):
        return
    try:
        from sqlalchemy import event
        from core.database import ModelEndpoint
        for name in ("after_insert", "after_update", "after_delete"):
            event.listen(ModelEndpoint, name, _endpoint_rows_changed)
        _watch_endpoints.done = True
    except Exception:
        pass


def _configured_endpoint_kind(url: str) -> Optional[str]:
    """Configured endpoint kind for chat/base URL, if any."""
    target = _normalize_base_for_compare(url)
    if not target:
        return None
    if "core.database" not in sys.modules:
        return None
    from src.constants import MODEL_ENDPOINT_KIND_CACHE_SECONDS
    _watch_endpoints()
    hit = _KIND_CACHE.get(target)
    now = time.monotonic()
    if hit is not None and hit[1] == _KIND_GEN[0] and now - hit[2] < MODEL_ENDPOINT_KIND_CACHE_SECONDS:
        return hit[0]
    gen = _KIND_GEN[0]
    kind = _lookup_endpoint_kind(target)
    if gen == _KIND_GEN[0]:
        _KIND_CACHE[target] = (kind, gen, now)
    return kind


def _lookup_endpoint_kind(target: str) -> Optional[str]:
    try:
        from core.database import SessionLocal, ModelEndpoint
        with SessionLocal() as db:
            rows = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True).all()
            for ep in rows:
                base = _normalize_base_for_compare(getattr(ep, "base_url", "") or "")
                if not base:
                    continue
                if target != base and not target.startswith(base + "/"):
                    continue
                kind = (getattr(ep, "endpoint_kind", None) or "auto").strip().lower()
                if kind in ("local", "api", "proxy"):
                    return kind
                if getattr(ep, "api_key", None):
                    parsed = urlparse(base)
                    host = (parsed.hostname or "").lower()
                    path = (parsed.path or "").rstrip("/")
                    if parsed.port != 11434 and "ollama" not in host and (path.endswith("/v1") or "/openai" in path):
                        return "proxy"
                return "auto"
    except Exception:
        return None


def is_local_endpoint(url: str) -> bool:
    """URL is local / private / tailscale."""
    kind = _configured_endpoint_kind(url)
    if kind in ("api", "proxy"):
        return False
    if kind == "local":
        return True
    try:
        from src.trust.net_class import host_is_local
        return host_is_local(urlparse(url).hostname, lan_names=False)
    except Exception:
        return False

# ── Constants ─────────────────────────────────────────────────────────────
DEFAULT_CONTEXT = 128000
REQUEST_TIMEOUT = 5

KNOWN_CONTEXT_WINDOWS = {
    # ── Anthropic ─────────────────────────────────────────────────────────────
    'claude-sonnet-4-5': 200000,
    'claude-sonnet-4-6': 200000,
    'claude-sonnet-4': 200000,
    'claude-opus-4': 200000,
    'claude-haiku-4': 200000,
    'claude-haiku-3-5': 200000,
    'claude-3-5-sonnet': 200000,
    'claude-3-5-haiku': 200000,
    'claude-3-opus': 200000,
    'claude-3-sonnet': 200000,
    'claude-3-haiku': 200000,

    # ── OpenAI ────────────────────────────────────────────────────────────────
    'gpt-5': 400000,
    'gpt-4.1': 1047576,
    'gpt-4.1-mini': 1047576,
    'gpt-4.1-nano': 1047576,
    'gpt-4o': 128000,
    'gpt-4o-mini': 128000,
    'gpt-4-turbo': 128000,
    'gpt-4': 8192,
    'gpt-3.5-turbo': 16385,
    'o1': 200000,
    'o1-mini': 128000,
    'o1-pro': 200000,
    'o3': 200000,
    'o3-mini': 200000,
    'o4-mini': 200000,

    # ── DeepSeek ──────────────────────────────────────────────────────────────
    'deepseek-chat': 64000,
    'deepseek-coder': 64000,
    'deepseek-reasoner': 64000,
    'deepseek-r1': 64000,
    'deepseek-v3': 64000,
    'deepseek-v2': 64000,
    'deepseek-v4': 64000,
    'deepseek-flash': 64000,

    # ── Google ────────────────────────────────────────────────────────────────
    'gemini-2.5-pro': 1048576,
    'gemini-2.5-flash': 1048576,
    'gemini-2.0-flash': 1048576,
    'gemini-1.5-pro': 1048576,
    'gemini-1.5-flash': 1048576,
    'gemma-4': 262144,
    'gemma-3': 128000,
    'gemma-2': 8192,

    # ── Mistral ───────────────────────────────────────────────────────────────
    'mistral-large': 128000,
    'mistral-medium': 32000,
    'mistral-small': 32000,
    'mistral-nemo': 128000,
    'mistral-7b': 32000,
    'mixtral': 32000,
    'codestral': 32000,
    'pixtral': 128000,

    # ── xAI ───────────────────────────────────────────────────────────────────
    'grok-4': 131072,
    'grok-3': 131072,
    'grok-2': 131072,

    # ── Meta / Llama ──────────────────────────────────────────────────────────
    'llama-4': 1048576,
    'llama-3.3': 131072,
    'llama-3.2': 131072,
    'llama-3.1': 131072,
    'llama-3': 131072,

    # ── Qwen ──────────────────────────────────────────────────────────────────
    'qwen3': 131072,
    'qwen2.5': 131072,
    'qwen2': 32768,
    'qwq': 32768,

    # ── Cohere ────────────────────────────────────────────────────────────────
    'command-r-plus': 128000,
    'command-r': 128000,
    'command-a': 256000,

    # ── Perplexity ────────────────────────────────────────────────────────────
    'sonar-pro': 200000,
    'sonar': 128000,

    # ── MiniMax ───────────────────────────────────────────────────────────────
    'minimax': 1000000,

    # ── Moonshot / Kimi ───────────────────────────────────────────────────────
    'moonshot': 128000,
    'kimi': 128000,

    # ── Microsoft ─────────────────────────────────────────────────────────────
    'phi-4': 16000,
    'phi-3': 128000,

    # ── Nvidia ────────────────────────────────────────────────────────────────
    'nemotron': 131072,

    # ── Yi ────────────────────────────────────────────────────────────────────
    'yi-large': 32768,
    'yi-1.5': 16384,

    # ── 01.ai ─────────────────────────────────────────────────────────────────
    'yi-lightning': 16384,

    # ── Nous ──────────────────────────────────────────────────────────────────
    'hermes': 131072,
    'nous-hermes': 131072,

    # ── Xiaomi ────────────────────────────────────────────────────────────────
    'mimo-v2.5-pro': 1048576,
    'mimo-v2.5': 1048576,

    # ── Open community ────────────────────────────────────────────────────────
    'dolphin': 32768,
    'mythomax': 4096,
    'wizard': 32768,
    'openchat': 8192,
    'solar': 32768,
}

# ── Cache ─────────────────────────────────────────────────────────────────
_context_cache: Dict[Tuple[str, str], Tuple[int, bool]] = {}
_LOCAL_CONTEXT_TTL_S = 30.0
_context_expiry: Dict[Tuple[str, str], float] = {}


def _get_context_length_cached(endpoint_url: str, model: str) -> Tuple[int, bool]:
    """(context_length, known). ``known`` False only for bare DEFAULT_CONTEXT fallback."""
    configured_kind = _configured_endpoint_kind(endpoint_url)
    is_local = is_local_endpoint(endpoint_url)
    cache_key = (endpoint_url, model)
    override = host_context_override(endpoint_url)
    if override:
        return override, True
    if cache_key in _context_cache and (
        not is_local or _context_expiry.get(cache_key, 0.0) > time.monotonic()
    ):
        return _context_cache[cache_key]

    ctx, known = _query_context_length(endpoint_url, model)
    if is_local:
        if ctx != DEFAULT_CONTEXT or known:
            _context_cache[cache_key] = (ctx, known)
            _context_expiry[cache_key] = time.monotonic() + _LOCAL_CONTEXT_TTL_S
        else:
            _context_cache.pop(cache_key, None)
    elif ctx != DEFAULT_CONTEXT or configured_kind in ("api", "proxy"):
        _context_cache[cache_key] = (ctx, known)
    logger.info(f"Context length for {model}: {ctx}")
    return ctx, known


def host_context_override(endpoint_url: str) -> int:
    """hand-set host window for ``endpoint_url``, else 0."""
    if not endpoint_url or "core.database" not in sys.modules:
        return 0
    try:
        from src.models.hosts import host_option_for_url
        value = int(host_option_for_url(endpoint_url, "context_window") or 0)
    except Exception:
        return 0
    return value if value > 0 else 0


def cached_context_length(endpoint_url: str, model: str) -> int:
    """Window known without asking server, else 0. Event-loop safe."""
    override = host_context_override(endpoint_url)
    if override:
        return override
    hit = _context_cache.get((endpoint_url, model))
    if hit and hit[1]:
        return int(hit[0])
    return int(_last_proven_context.get((endpoint_url, model)) or 0)


def get_context_length(endpoint_url: str, model: str) -> int:
    """Model context window, cached per (endpoint, model); DEFAULT_CONTEXT fallback."""
    return _get_context_length_cached(endpoint_url, model)[0]


_REFRESHING: set = set()


def get_context_length_quick(endpoint_url: str, model: str) -> int:
    """``get_context_length`` for display reads: a local window past its TTL is served as last known while one
    background probe refreshes it (a busy local server let /slots time out: the context pill read took 5 s).
    No known value yet: probes now."""
    key = (endpoint_url, model)
    hit = _context_cache.get(key)
    if hit is None or key not in _context_expiry or _context_expiry[key] > time.monotonic() \
            or host_context_override(endpoint_url):
        return get_context_length(endpoint_url, model)
    if key not in _REFRESHING:
        _REFRESHING.add(key)

        def _refresh() -> None:
            try:
                _get_context_length_cached(endpoint_url, model)
            except Exception:  # noqa: BLE001
                logger.debug("context window refresh failed for %s", model, exc_info=True)
            finally:
                _REFRESHING.discard(key)
        import threading
        threading.Thread(target=_refresh, name="context-window-probe", daemon=True).start()
    return hit[0]


def get_context_length_known(endpoint_url: str, model: str) -> Tuple[int, bool]:
    """``get_context_length`` + whether window discovered, not bare default."""
    return _get_context_length_cached(endpoint_url, model)


def budget_context_for_model(endpoint_url: str, model: str, *, fallback: int = 0) -> int:
    """Window to scale agent input budget against.

    Discovered window, else 0. Probe error -> ``fallback``.
    """
    try:
        ctx, known = get_context_length_known(endpoint_url, model)
        return ctx if known else 0
    except Exception:
        return fallback


def _lookup_known(model: str) -> Optional[int]:
    """Known windows by substring; longest key wins."""
    name = model.lower()
    basename = name.split("/")[-1] if "/" in name else name
    basename = basename.split(":")[0]
    best_key: Optional[str] = None
    best_ctx: Optional[int] = None
    for key, ctx in KNOWN_CONTEXT_WINDOWS.items():
        if key in basename or key in name:
            if best_key is None or len(key) > len(best_key):
                best_key, best_ctx = key, ctx
    return best_ctx


def _model_ctx_from_entry(m: dict) -> Optional[int]:
    """Positive window from one /models entry (top-level fields, then meta/model_extra), else None."""
    if not isinstance(m, dict):
        return None
    for field in (
        "context_length",
        "context_window",
        "max_model_len",
        "max_context_length",
        "max_seq_len",
    ):
        val = m.get(field)
        if val and isinstance(val, (int, float)) and val > 0:
            return int(val)
    meta = m.get("meta") or m.get("model_extra") or {}
    if isinstance(meta, dict):
        for field in ("n_ctx", "context_length", "context_window", "max_model_len"):
            val = meta.get(field)
            if val and isinstance(val, (int, float)) and val > 0:
                return int(val)
    return None


_catalog_ctx_cache: Dict[str, Dict[str, int]] = {}


def _probe_headers(endpoint_url: str) -> Dict[str, str]:
    """Host auth header for probe."""
    try:
        from src.models.hosts import probe_headers
        return probe_headers(endpoint_url)
    except Exception:
        return {}


def _is_ninfer_host(endpoint_url: str, model: str) -> bool:
    try:
        from src.models.reasoning_effort import is_ninfer_route
        return bool(is_ninfer_route(endpoint_url, model))
    except Exception:
        return False


def _auth_kw(headers: Dict[str, str]) -> Dict[str, Dict[str, str]]:
    """``headers=`` only when token present."""
    return {"headers": headers} if headers else {}


def _proxy_catalog_context(endpoint_url: str, model: str) -> Optional[int]:
    """Window from endpoint's /models catalog (cached per endpoint), else None."""
    cat = _catalog_ctx_cache.get(endpoint_url)
    if cat is None:
        from src.models.endpoints import build_models_url
        try:
            r = httpx.get(build_models_url(endpoint_url), timeout=REQUEST_TIMEOUT,
                          **_auth_kw(_probe_headers(endpoint_url)))
        except Exception as e:
            logger.debug(f"Failed to fetch proxy catalog for context length: {e}")
            return None
        if not r.is_success:
            return None
        cat = {}
        try:
            for m in (r.json().get("data") or []):
                mid = m.get("id") if isinstance(m, dict) else None
                ctx = _model_ctx_from_entry(m) if mid else None
                if mid and ctx:
                    cat[mid] = ctx
        except Exception as e:
            logger.debug(f"Failed to parse proxy catalog for context length: {e}")
            return None
        _catalog_ctx_cache[endpoint_url] = cat

    if model in cat:
        return cat[model]
    base = model.split("/")[-1]
    for mid, ctx in cat.items():
        if mid.split("/")[-1] == base:
            return ctx
    return None


_last_loaded_context: Dict[Tuple[str, str], int] = {}
_last_proven_context: Dict[Tuple[str, str], int] = {}


def _remember_proven(endpoint_url: str, model: str, value: int) -> int:
    _last_proven_context[(endpoint_url, model)] = int(value)
    return int(value)


def _lm_studio_loaded_context(endpoint_url: str, model: str) -> Optional[int]:
    """LM Studio-style loaded window, else last loaded window."""
    base = server_root(endpoint_url)
    try:
        r = httpx.get(f"{base}/api/v0/models", timeout=REQUEST_TIMEOUT, **_auth_kw(_probe_headers(endpoint_url)))
        if not r.is_success:
            return None
        payload = r.json()
    except Exception:
        return None
    entries = payload.get("data") if isinstance(payload, dict) else None
    for m in entries or []:
        mid = str(m.get("id") or "") if isinstance(m, dict) else ""
        if mid == model or mid.split("/")[-1] == model.split("/")[-1]:
            n_ctx = m.get("loaded_context_length")
            if n_ctx and isinstance(n_ctx, (int, float)) and n_ctx > 0:
                _last_loaded_context[(base, model)] = int(n_ctx)
                logger.info(f"/api/v0/models reports loaded_context_length={int(n_ctx)} for {model}")
                return int(n_ctx)
            remembered = _last_loaded_context.get((base, model))
            if remembered:
                logger.info(f"{model} not loaded; using its last loaded context {remembered}")
            return remembered
    return None


def _query_context_length(endpoint_url: str, model: str) -> Tuple[int, bool]:
    """Query model API: (context_length, known); ``known`` False only for bare DEFAULT_CONTEXT."""
    known = _lookup_known(model)
    if not str(endpoint_url or "").strip():
        return (known, True) if known else (DEFAULT_CONTEXT, False)
    api_ctx = None
    configured_kind = _configured_endpoint_kind(endpoint_url)
    ninfer = configured_kind in ("api", "proxy") and _is_ninfer_host(endpoint_url, model)

    if configured_kind in ("api", "proxy") and not ninfer:
        if known:
            logger.info(f"Using known context window for {model}: {known}")
            return known, True
        api_ctx = _proxy_catalog_context(endpoint_url, model)
        if api_ctx:
            logger.info(f"Proxy catalog reports context window for {model}: {api_ctx}")
            return api_ctx, True
        return DEFAULT_CONTEXT, False

    is_local = ninfer or is_local_endpoint(endpoint_url)
    asleep = False
    auth = _probe_headers(endpoint_url)
    if is_local:
        base = server_root(endpoint_url)
        try:
            r = httpx.get(f"{base}/slots", timeout=REQUEST_TIMEOUT, **_auth_kw(auth))
            if r.is_success:
                slots = r.json()
                if isinstance(slots, list) and slots:
                    n_ctx = slots[0].get("n_ctx")
                    if n_ctx and isinstance(n_ctx, int) and n_ctx > 0:
                        logger.info(f"llama.cpp /slots reports n_ctx={n_ctx} for {model}")
                        return _remember_proven(endpoint_url, model, n_ctx), True
        except (httpx.TimeoutException, httpx.ConnectError):
            asleep = True
        except Exception:
            pass
        if not asleep:
            try:
                r = httpx.get(f"{base}/props", timeout=REQUEST_TIMEOUT, **_auth_kw(auth))
                if r.is_success:
                    props = r.json()
                    generation = props.get("default_generation_settings") if isinstance(props, dict) else None
                    n_ctx = generation.get("n_ctx") if isinstance(generation, dict) else None
                    if n_ctx and isinstance(n_ctx, (int, float)) and n_ctx > 0:
                        logger.info(f"llama.cpp /props reports n_ctx={int(n_ctx)} for {model}")
                        return _remember_proven(endpoint_url, model, int(n_ctx)), True
            except Exception:
                pass
    from src.models.endpoints import build_models_url

    models_url = build_models_url(endpoint_url)
    if not asleep:
        try:
            r = httpx.get(models_url, timeout=REQUEST_TIMEOUT, **_auth_kw(auth))
            if r.is_success:
                data = r.json()
                models_list = data.get("data") or []

                for m in models_list:
                    mid = m.get("id", "")
                    if mid == model or mid.split("/")[-1] == model.split("/")[-1]:
                        api_ctx = _model_ctx_from_entry(m)
                        break
        except Exception as e:
            logger.debug(f"Failed to query context length for {model}: {e}")

    if api_ctx is None and is_local and not asleep:
        loaded = _lm_studio_loaded_context(endpoint_url, model)
        if loaded:
            return _remember_proven(endpoint_url, model, loaded), True

    if api_ctx is None and is_local:
        remembered = _last_proven_context.get((endpoint_url, model))
        if remembered:
            logger.info(f"No context report for {model}; using its last reported window {remembered}")
            return remembered, True

    if api_ctx and is_local:
        _remember_proven(endpoint_url, model, api_ctx)
    if api_ctx and known:
        _is_local = is_local
        if _is_local and api_ctx < known:
            logger.info(f"Local endpoint reports {api_ctx} for {model} (known max: {known}) — using API value")
            return api_ctx, True
        result = max(api_ctx, known)
        if api_ctx < known:
            logger.info(f"API reported {api_ctx} for {model}, using known {known} instead")
        return result, True
    if api_ctx:
        return api_ctx, True
    if known:
        logger.info(f"Using known context window for {model}: {known}")
        return known, True

    return DEFAULT_CONTEXT, False


def estimate_text_tokens(value: object) -> int:
    """Token estimate for one text; no Unicode undercount."""

    text = value if isinstance(value, str) else str(value or "")
    dense = len(text) - len(text.encode("ascii", "ignore")) if not text.isascii() else 0
    return dense + int((len(text) - dense) * TOKEN_ESTIMATE_CHAR_FACTOR)


_estimate_text_tokens = estimate_text_tokens


_IMAGE_PART_TYPES = ("image_url", "input_image", "image")
_IMAGE_TOKENS: Dict[Tuple[int, int], int] = {}


def _image_url_of(part: dict):
    value = part.get("image_url") or part.get("url")
    if isinstance(value, dict):
        value = value.get("url")
    return value if isinstance(value, str) else None


def estimate_image_tokens(part) -> int:
    """Vision tokens of one image part: Qwen cells of its pixel size (header only), else the fixed reserve. Images
    are most of an animation turn's prompt; uncounted, compaction and the input trim start after the
    engine's window is already full (overflow, then a cut each round)."""
    url = _image_url_of(part) if isinstance(part, dict) else None
    if not url or not url.startswith("data:image/"):
        return MULTIMODAL_IMAGE_TOKEN_RESERVE
    key = (len(url), hash(url))
    hit = _IMAGE_TOKENS.get(key)
    if hit is not None:
        return hit
    tokens = MULTIMODAL_IMAGE_TOKEN_RESERVE
    try:
        import base64
        import io
        from PIL import Image
        from src.models.vision_images import image_tokens
        with Image.open(io.BytesIO(base64.b64decode(url.partition(",")[2]))) as im:
            tokens = image_tokens(*im.size)
    except Exception:
        pass
    if len(_IMAGE_TOKENS) >= VISION_DIMS_CACHE_MAX:
        _IMAGE_TOKENS.clear()
    _IMAGE_TOKENS[key] = tokens
    return tokens


def estimate_tokens(messages) -> int:
    """Rough token estimate for messages (or one text), incl. CJK, tool_calls and images. The one estimator."""
    if isinstance(messages, str) or messages is None:
        return estimate_text_tokens(messages)
    total = 0
    for msg in messages:
        total += 4
        content = msg.get("content", "")
        if isinstance(content, str):
            total += estimate_text_tokens(content)
        elif isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    total += estimate_text_tokens(item.get("text", ""))
                elif isinstance(item, dict) and str(item.get("type") or "").lower() in _IMAGE_PART_TYPES:
                    total += estimate_image_tokens(item)
        reasoning = msg.get("reasoning_content")
        if isinstance(reasoning, str) and reasoning:
            total += estimate_text_tokens(reasoning)
        tool_calls = msg.get("tool_calls")
        if isinstance(tool_calls, list):
            for tc in tool_calls:
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function") if isinstance(tc.get("function"), dict) else tc
                name = fn.get("name", "") or ""
                args = fn.get("arguments", "") or ""
                if not isinstance(args, str):
                    args = str(args)
                total += 4
                total += estimate_text_tokens(str(name) + args)
    return total
