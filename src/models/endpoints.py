"""Endpoint resolution for all backend services."""

import json
import ipaddress
import logging
import os
import socket
import subprocess
from typing import Optional, Tuple, Dict
from urllib.parse import urlparse, urlunparse

from core.database import SessionLocal, ModelEndpoint
from src.ui.branding import PROJECT_URL
from src.models.llm_core import (
    _detect_provider, _host_match, _is_kimi_code_url, OUTIS_USER_AGENT, _ollama_api_root,
)

logger = logging.getLogger(__name__)

_NON_CHAT_MODEL = (
    "text-embedding", "embedding", "tts-", "whisper", "dall-e",
    "moderation", "rerank", "reranker", "clip", "stable-diffusion",
)


def endpoint_cost_tracked(url: str, endpoint_kind: Optional[str] = None) -> bool:
    """Track token cost for this route? Non-secret classification."""

    from src.trust.net_class import LOOPBACK_NAMES, ip_literal, norm_host
    try:
        host = norm_host(urlparse(url or "").hostname)
    except Exception:
        return False
    if not host:
        return False
    kind = str(endpoint_kind or "auto").strip().lower()
    if kind == "local":
        return False
    if kind in {"api", "proxy"}:
        return True
    if host in LOOPBACK_NAMES or host.endswith(".local"):
        return False
    ip = ip_literal(host)
    if ip is not None:
        return ip.is_global
    return "." in host


def _running_in_container() -> bool:
    if _IN_CONTAINER:
        return _IN_CONTAINER[0]
    _IN_CONTAINER.append(_probe_container())
    return _IN_CONTAINER[0]


_IN_CONTAINER: list = []


def _probe_container() -> bool:
    if os.path.exists("/.dockerenv") or os.path.exists("/run/.containerenv"):
        return True
    try:
        with open("/proc/1/cgroup", encoding="utf-8") as fh:
            groups = fh.read()
    except OSError:
        return False
    return any(marker in groups for marker in ("docker", "containerd", "kubepods", "libpod"))


def _rewrite_docker_host_for_native_runtime(base: str) -> str:
    """Docker-saved host endpoints usable natively."""
    if _running_in_container():
        return base
    parsed = urlparse(base)
    if (parsed.hostname or "").lower() != "host.docker.internal":
        return base
    netloc = "127.0.0.1" + (f":{parsed.port}" if parsed.port else "")
    return urlunparse(parsed._replace(netloc=netloc))


def _first_chat_model(models) -> Optional[str]:
    """First non-embedding/tts model; else models[0]."""
    for m in (models or []):
        if not any(p in str(m).lower() for p in _NON_CHAT_MODEL):
            return m
    return (models[0] if models else None)


def _endpoint_cached_models(ep) -> list:
    """Cached model ids, current or legacy field."""
    raw = getattr(ep, "cached_models", None) or getattr(ep, "models", None)
    if not raw:
        return []
    try:
        models = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return []
    return models if isinstance(models, list) else []


def _endpoint_pinned_models(ep) -> list:
    raw = getattr(ep, "pinned_models", None)
    if not raw:
        return []
    try:
        models = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return []
    return models if isinstance(models, list) else []


def _is_mlx_deepseek_v4_repo_id(model_id: str) -> bool:
    return "mlx-community/deepseek-v4" in str(model_id or "").lower()


def _is_mlx_deepseek_v4_shim_id(model_id: str) -> bool:
    return "/.cache/odysseus/mlx-shims/deepseek-v4" in str(model_id or "").lower()


def _filter_mlx_deepseek_v4_repo_when_shimmed(model_ids) -> list:
    ids = list(model_ids or [])
    has_shim = any(_is_mlx_deepseek_v4_shim_id(m) for m in ids)
    if not has_shim:
        return ids
    return [m for m in ids if not _is_mlx_deepseek_v4_repo_id(m)]


def _endpoint_hidden_models(ep) -> set:
    """Admin-disabled model ids (UI hidden list)."""
    raw = getattr(ep, "hidden_models", None)
    if not raw:
        return set()
    try:
        hidden = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return set()
    return set(hidden) if isinstance(hidden, list) else set()


def _endpoint_enabled_models(ep) -> list:
    """Cached models minus disabled, order kept; auto-pick never disabled."""
    hidden = _endpoint_hidden_models(ep)
    merged = []
    seen = set()
    for m in [*_endpoint_cached_models(ep), *_endpoint_pinned_models(ep)]:
        if not isinstance(m, str) or not m or m in seen:
            continue
        seen.add(m)
        merged.append(m)
    merged = _filter_mlx_deepseek_v4_repo_when_shimmed(merged)
    return [m for m in merged if m not in hidden]


def resolve_endpoint_runtime(ep, owner: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """ModelEndpoint row -> runtime base URL + API key."""
    base = _rewrite_docker_host_for_native_runtime(
        normalize_base(getattr(ep, "base_url", "") or "")
    )
    api_key = getattr(ep, "api_key", None)
    if not (api_key or "").strip():
        # Token from env var named in Settings > Hosts (never stored).
        try:
            from src.models.hosts import env_api_key
            api_key = env_api_key(getattr(ep, "id", "")) or api_key
        except Exception:
            pass
    return base, api_key


_tailscale_cache: Dict[str, Optional[str]] = {}


def _resolve_tailscale_host(hostname: str) -> Optional[str]:
    """DNS fails -> try 'tailscale status'."""
    if hostname in _tailscale_cache:
        return _tailscale_cache[hostname]

    try:
        socket.getaddrinfo(hostname, None, socket.AF_INET)
        _tailscale_cache[hostname] = None
        return None
    except socket.gaierror:
        pass

    try:
        result = subprocess.run(
            ["tailscale", "status", "--json"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            import json as _json
            data = _json.loads(result.stdout)
            peers = data.get("Peer", {})
            for _id, peer in peers.items():
                peer_name = (peer.get("HostName") or "").lower()
                dns_name = (peer.get("DNSName") or "").split(".")[0].lower()
                if peer_name == hostname.lower() or dns_name == hostname.lower():
                    addrs = peer.get("TailscaleIPs", [])
                    if addrs:
                        ip = addrs[0]
                        logger.info(f"Resolved '{hostname}' via Tailscale → {ip}")
                        _tailscale_cache[hostname] = ip
                        return ip
    except Exception as e:
        logger.debug(f"Tailscale resolution failed for '{hostname}': {e}")

    _tailscale_cache[hostname] = None
    return None


def resolve_url(url: str) -> str:
    """Unresolvable hostname -> Tailscale IP."""
    parsed = urlparse(url)
    hostname = parsed.hostname
    if not hostname:
        return url
    ip = _resolve_tailscale_host(hostname)
    if ip:
        netloc = ip
        if parsed.port:
            netloc = f"{ip}:{parsed.port}"
        return urlunparse(parsed._replace(netloc=netloc))
    return url


def normalize_base(url: str) -> str:
    """Strip known API path suffixes."""
    url = (url or "").strip().rstrip("/")
    for suffix in ["/models", "/chat/completions", "/completions", "/v1/messages", "/responses"]:
        if url.endswith(suffix):
            url = url[: -len(suffix)].rstrip("/")
    for suffix in ["/chat", "/tags", "/generate"]:
        if url.endswith("/api" + suffix):
            url = url[: -len(suffix)].rstrip("/")
    return url


def same_endpoint_base(left, right) -> bool:
    """Credential reuse only for exact API origin + base path."""
    def identity(value):
        parsed = urlparse(normalize_base(value))
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment or parsed.params):
            return None
        return (parsed.scheme, parsed.hostname.lower(),
                parsed.port or (443 if parsed.scheme == "https" else 80),
                parsed.path.rstrip("/"))
    try:
        expected = identity(right)
        return expected is not None and identity(left) == expected
    except ValueError:
        return False


def _registered_endpoint_url_identity(value):
    """Compare full URL paths; keep caller suffixes."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    try:
        parsed = urlparse(value)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or "?" in value or "#" in value or parsed.params):
            return None
        port = parsed.port
        return (parsed.scheme, parsed.hostname.lower(),
                port if port is not None else (443 if parsed.scheme == "https" else 80),
                parsed.path.rstrip("/"))
    except ValueError:
        return None


def resolve_owner_registered_endpoint(db, endpoint_url: str, owner: Optional[str] = None):
    """Authorize caller URL against enabled, owner-visible endpoint rows.

    Only registered base or its chat URL match; returns row so creds come from registration.
    """
    from core.deps import owner_filter

    identity = _registered_endpoint_url_identity(endpoint_url)
    if identity is None:
        raise ValueError("Invalid model endpoint URL")
    query = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled.is_(True))
    for endpoint in owner_filter(query, ModelEndpoint, owner).all():
        base = normalize_base(endpoint.base_url)
        base_identity = _registered_endpoint_url_identity(base)
        if base_identity is None:
            continue
        if identity == base_identity:
            return endpoint
        if identity == _registered_endpoint_url_identity(build_chat_url(base)):
            return endpoint
    raise ValueError("Model endpoint must be enabled and registered for the current owner")


def resolve_owner_registered_endpoint_url(db, endpoint_url: str, owner: Optional[str] = None) -> str:
    """Registered canonical base only, never caller URL."""
    endpoint = resolve_owner_registered_endpoint(db, endpoint_url, owner)
    return normalize_base(endpoint.base_url)


def _validated_endpoint_base(url: str) -> str:
    """Base URL safe for path appends."""
    base = (url or "").strip().rstrip("/")
    if "?" in base or "#" in base:
        raise ValueError("Endpoint base URL must not include query or fragment")
    return urlunparse(urlparse(base)._replace(query="", fragment="")).rstrip("/")


def _prepare_endpoint_base(base: str) -> str:
    base = _validated_endpoint_base(normalize_base(base))
    return _validated_endpoint_base(normalize_base(resolve_url(base)))


def _append_endpoint_path(base: str, suffix: str) -> str:
    parsed = urlparse(base)
    current = (parsed.path or "").rstrip("/")
    extra = "/" + suffix.lstrip("/")
    path = f"{current}{extra}" if current else extra
    return urlunparse(parsed._replace(path=path, query="", fragment=""))


def _pathless_host(base: str, host: str) -> bool:
    parsed = urlparse(base)
    return (parsed.hostname or "").lower() == host and not (parsed.path or "").strip("/")


def _anthropic_api_root(base: str) -> str:
    base = (base or "").strip().rstrip("/")
    if _host_match(base, "anthropic.com") and base.endswith("/v1"):
        return base[:-3].rstrip("/")
    return base


def build_chat_url(base: str) -> str:
    """Chat endpoint URL for base."""
    base = _prepare_endpoint_base(base)
    provider = _detect_provider(base)
    if provider == "anthropic":
        return _append_endpoint_path(_anthropic_api_root(base), "/v1/messages")
    if provider == "ollama":
        return _append_endpoint_path(_ollama_api_root(base), "/chat")
    if _pathless_host(base, "api.openai.com"):
        base = _append_endpoint_path(base, "/v1")
    return _append_endpoint_path(base, "/chat/completions")


def session_uses_endpoint(session_url: str, base_url: str) -> bool:
    """Chat's stored endpoint URL points at this endpoint (its base, chat URL or a path under it)."""
    if not session_url or not base_url:
        return False
    sess = session_url.rstrip("/")
    base = normalize_base(base_url).rstrip("/")
    variants = {base, base + "/chat/completions", build_chat_url(base).rstrip("/")}
    return sess in variants or sess.startswith(base + "/")


def build_models_url(base: str) -> Optional[str]:
    """Provider-specific model-list URL for base; explicit paths untouched."""
    base = _prepare_endpoint_base(base)
    provider = _detect_provider(base)
    if provider == "anthropic":
        return _append_endpoint_path(_anthropic_api_root(base), "/v1/models")
    if provider == "ollama":
        return _append_endpoint_path(_ollama_api_root(base), "/tags")
    parsed = urlparse(base)
    host = (parsed.hostname or "").lower()
    is_local = host in {"localhost", "127.0.0.1", "::1", "host.docker.internal"}
    uses_v1_models_by_default = is_local or host in {"api.deepseek.com", "api.openai.com"}
    if not parsed.path and uses_v1_models_by_default:
        base = _append_endpoint_path(base, "/v1")
    return _append_endpoint_path(base, "/models")


def build_headers(api_key: Optional[str], base: str) -> Dict[str, str]:
    """Auth headers for endpoint."""
    provider = _detect_provider(base)
    headers: Dict[str, str] = {}
    if provider == "anthropic":
        if api_key:
            headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
        return headers
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if provider == "openrouter":
        headers.setdefault("HTTP-Referer", PROJECT_URL)
        headers.setdefault("X-OpenRouter-Title", "Outis")
    if _is_kimi_code_url(base):
        headers.setdefault("User-Agent", OUTIS_USER_AGENT)
    return headers


def resolve_endpoint(
    setting_prefix: str,
    fallback_url: Optional[str] = None,
    fallback_model: Optional[str] = None,
    fallback_headers: Optional[Dict] = None,
    owner: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str], Optional[Dict]]:
    """Resolve ``{prefix}_endpoint_id`` / ``{prefix}_model``, with fallback.

    Returns (endpoint_url, model, headers).
    """
    try:
        from src.settings.store import load_settings
        settings = load_settings()
    except Exception:
        return fallback_url, fallback_model, fallback_headers

    def _stg(key: str) -> str:
        return str(settings.get(key, "") or "").strip()

    ep_id = _stg(f"{setting_prefix}_endpoint_id")
    model = _stg(f"{setting_prefix}_model")

    if not ep_id:
        from src.models.role_resolve import PREFIX_ROLE, loaded_route
        role = PREFIX_ROLE.get(setting_prefix)
        routed = loaded_route(role, owner=owner, settings=settings) if role else None
        if routed:
            return routed

    if not ep_id and setting_prefix not in ("utility", "default"):
        ep_id = _stg("utility_endpoint_id")
        model = _stg("utility_model")

    if not ep_id and fallback_url and fallback_model:
        return fallback_url, fallback_model, fallback_headers

    if not ep_id:
        ep_id = _stg("default_endpoint_id")
        model = _stg("default_model")

    if not ep_id:
        return fallback_url, fallback_model, fallback_headers

    with SessionLocal() as db:
        try:
            ep = db.query(ModelEndpoint).filter(
                ModelEndpoint.id == ep_id,
                ModelEndpoint.is_enabled == True,
            )
            if owner:
                from core.deps import owner_filter
                ep = owner_filter(ep, ModelEndpoint, owner).first()
            else:
                ep = ep.first()
            if not ep:
                return fallback_url, fallback_model, fallback_headers

            try:
                base, api_key = resolve_endpoint_runtime(ep, owner=owner)
            except Exception as e:
                logger.warning("Could not resolve endpoint runtime credentials: %s", e)
                return fallback_url, fallback_model, fallback_headers
            chat_url = build_chat_url(base)
            headers = build_headers(api_key, base)

            if model and model in _endpoint_hidden_models(ep):
                model = ""
            if not model:
                model = _first_chat_model(_endpoint_enabled_models(ep)) or ""
            if not model and not fallback_model:
                logger.warning('[resolve_endpoint] no usable model (all models hidden or list empty)')

            return chat_url, model or fallback_model, headers
        except Exception as e:
            logger.debug(f"Could not resolve {setting_prefix} endpoint: {e}")
            return fallback_url, fallback_model, fallback_headers


def _resolve_endpoint_by_id_with_descriptor(
    ep_id: str,
    model: Optional[str] = None,
    owner: Optional[str] = None,
    *,
    require_exact_model: bool = False,
) -> Optional[Tuple[Tuple[str, str, Dict], dict]]:
    """Fallback entry -> endpoint/model + non-secret descriptor; None if missing/disabled."""
    if not ep_id:
        return None
    with SessionLocal() as db:
        try:
            q = db.query(ModelEndpoint).filter(
                ModelEndpoint.id == ep_id,
                ModelEndpoint.is_enabled == True,
            )
            if owner:
                from core.deps import owner_filter
                q = owner_filter(q, ModelEndpoint, owner)
            ep = q.first()
            if not ep:
                return None
            try:
                base, api_key = resolve_endpoint_runtime(ep, owner=owner)
            except Exception as e:
                logger.warning("Could not resolve endpoint runtime credentials: %s", e)
                return None
            chat_url = build_chat_url(base)
            headers = build_headers(api_key, base)
            m = (model or "").strip()
            enabled_models = _endpoint_enabled_models(ep)
            if require_exact_model:
                if not m or m in _endpoint_hidden_models(ep):
                    return None
                if enabled_models and m not in enabled_models:
                    return None
            else:
                if m and m in _endpoint_hidden_models(ep):
                    m = ""
                if not m:
                    m = _first_chat_model(enabled_models) or ""
            if not m:
                return None
            return (
                (chat_url, m, headers),
                {
                    "endpoint_id": ep.id,
                    "endpoint_label": getattr(ep, "name", None) or ep.id,
                    "endpoint_cost_tracked": endpoint_cost_tracked(
                        chat_url,
                        getattr(ep, "endpoint_kind", None),
                    ),
                },
            )
        except Exception as e:
            logger.debug(f"Could not resolve endpoint {ep_id}: {e}")
            return None


def resolve_endpoint_by_id(
    ep_id: str,
    model: Optional[str] = None,
    owner: Optional[str] = None,
    *,
    require_exact_model: bool = False,
) -> Optional[Tuple[str, str, Dict]]:
    """Endpoint id (+ optional model) -> runtime route."""

    resolved = _resolve_endpoint_by_id_with_descriptor(
        ep_id,
        model,
        owner=owner,
        require_exact_model=require_exact_model,
    )
    return resolved[0] if resolved else None


def resolve_role_route(
    role_prefix: str,
    owner: Optional[str] = None,
) -> Optional[Tuple[str, str, Dict]]:
    """Explicit target of model-naming role.

    Returns (chat_url, model, headers); None when no endpoint or disabled.
    """
    try:
        from src.settings.store import load_settings
        settings = load_settings()
    except Exception:
        return None
    ep_id = str(settings.get(f"{role_prefix}_endpoint_id") or "").strip()
    model = str(settings.get(f"{role_prefix}_model") or "").strip()
    if not ep_id:
        from src.models.role_resolve import PREFIX_ROLE, loaded_route
        role = PREFIX_ROLE.get(role_prefix)
        return loaded_route(role, owner=owner, settings=settings) if role else None
    if not model:
        return None
    if role_prefix == "vision":
        # A set Vision model on the primary router host would swap it in; a loaded model that sees images
        # answers first
        from src.models.role_resolve import loaded_route, primary_host
        primary, _picked = primary_host(settings)
        if primary is not None and str(primary.id) == ep_id:
            routed = loaded_route("vision", owner=owner, settings=settings)
            if routed:
                return routed
    with SessionLocal() as db:
        try:
            q = db.query(ModelEndpoint).filter(ModelEndpoint.id == ep_id, ModelEndpoint.is_enabled == True)
            if owner:
                from core.deps import owner_filter
                q = owner_filter(q, ModelEndpoint, owner)
            ep = q.first()
            if not ep:
                return None
            base, api_key = resolve_endpoint_runtime(ep, owner=owner)
            return build_chat_url(base), model, build_headers(api_key, base)
        except Exception as e:
            logger.debug("Could not resolve the %s role: %s", role_prefix, e)
            return None


def resolve_route_descriptor(
    endpoint_url: str,
    model: str,
    headers: Optional[Dict] = None,
    owner: Optional[str] = None,
) -> dict:
    """Visible endpoint identity for resolved route; creds never returned or logged."""

    if not endpoint_url or not model:
        return {
            "endpoint_id": None,
            "endpoint_label": "Selected route",
            "endpoint_cost_tracked": endpoint_cost_tracked(endpoint_url),
        }
    with SessionLocal() as db:
        try:
            q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
            if owner:
                from core.deps import owner_filter
                q = owner_filter(q, ModelEndpoint, owner)
            expected = (endpoint_url.rstrip("/"), model, headers or {})
            for ep in q.all():
                resolved = _resolve_endpoint_by_id_with_descriptor(
                    ep.id,
                    model,
                    owner=owner,
                    require_exact_model=True,
                )
                if not resolved:
                    continue
                candidate, descriptor = resolved
                actual = (candidate[0].rstrip("/"), candidate[1], candidate[2] or {})
                if actual == expected:
                    return descriptor
        except Exception as e:
            logger.debug("Could not identify selected endpoint route: %s", e)
    return {
        "endpoint_id": None,
        "endpoint_label": "Selected route",
        "endpoint_cost_tracked": endpoint_cost_tracked(endpoint_url),
    }


def resolve_route_descriptor_by_id(
    endpoint_id: str,
    endpoint_url: str,
    model: str,
    headers: Optional[Dict] = None,
    owner: Optional[str] = None,
) -> Optional[dict]:
    """Route identity by explicit id, verified against resolved route."""

    resolved = _resolve_endpoint_by_id_with_descriptor(
        endpoint_id,
        model,
        owner=owner,
        require_exact_model=True,
    )
    if not resolved:
        return None
    candidate, descriptor = resolved
    expected = ((endpoint_url or "").rstrip("/"), model, headers or {})
    actual = (candidate[0].rstrip("/"), candidate[1], candidate[2] or {})
    return descriptor if actual == expected else None


def resolve_utility_fallback_candidates(owner: Optional[str] = None) -> list:
    """Utility fallback chain (`utility_model_fallbacks`)."""
    return _resolve_fallback_candidates("utility_model_fallbacks", owner=owner)


def resolve_vision_fallback_candidates(owner: Optional[str] = None) -> list:
    """Vision fallback chain (`vision_model_fallbacks`)."""
    return _resolve_fallback_candidates("vision_model_fallbacks", owner=owner)


def _resolve_fallback_candidates(setting_key: str, owner: Optional[str] = None) -> list:
    try:
        from src.settings.store import load_settings
        chain = load_settings().get(setting_key) or []
    except Exception:
        return []
    return resolve_fallback_entries(chain, owner=owner)


def resolve_fallback_entries(
    entries,
    owner: Optional[str] = None,
    *,
    require_exact_model: bool = False,
) -> list:
    """Ordered endpoint/model entries, caller owner scope."""

    out = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        resolved = resolve_endpoint_by_id(
            entry.get("endpoint_id", ""),
            entry.get("model", ""),
            owner=owner,
            require_exact_model=require_exact_model,
        )
        if resolved and resolved not in out:
            out.append(resolved)
    return out


def resolve_fallback_entries_with_descriptors(
    entries,
    owner: Optional[str] = None,
    *,
    require_exact_model: bool = False,
) -> list:
    """Ordered entries with safe endpoint provenance."""

    out = []
    seen = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        resolved = _resolve_endpoint_by_id_with_descriptor(
            entry.get("endpoint_id", ""),
            entry.get("model", ""),
            owner=owner,
            require_exact_model=require_exact_model,
        )
        if not resolved:
            continue
        candidate, descriptor = resolved
        if any(candidate == prior for prior in seen):
            continue
        seen.append(candidate)
        out.append((candidate, descriptor))
    return out
