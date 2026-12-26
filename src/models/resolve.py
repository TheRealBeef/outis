"""Model spec -> (endpoint url, model id, headers): by name, by role route."""

from typing import Dict, Optional, Tuple

from src.models.image_model_ids import looks_like_image_generation_model
from src.models.endpoints import build_chat_url, build_headers, build_models_url, resolve_endpoint_runtime
from core.jsonutil import loads_or

AI_CHAT_TIMEOUT = 120


def resolve_role_model(role_prefix: str, spec: str, owner: Optional[str] = None) -> Tuple[str, str, Dict]:
    """Route for role model (teacher, vision). Raises ValueError."""
    from src.models.endpoints import resolve_role_route
    routed = resolve_role_route(role_prefix, owner=owner)
    if routed and (not spec or routed[1] == spec):
        return routed
    if not spec:
        raise ValueError(f"No {role_prefix} model configured")
    return resolve_model(spec, owner=owner)


def resolve_model(spec: str, owner: Optional[str] = None, model_type: Optional[str] = None) -> Tuple[str, str, Dict]:
    """Spec ``model[@endpoint]`` -> (endpoint_url, model_id, headers). Raises ValueError."""
    import httpx
    from core.database import SessionLocal, ModelEndpoint
    from src.models.llm_core import _detect_provider, ANTHROPIC_MODELS
    from core.deps import owner_filter

    spec = spec.strip()
    target_endpoint_name = None

    if "@" in spec:
        model_name, target_endpoint_name = spec.rsplit("@", 1)
        model_name = model_name.strip()
        target_endpoint_name = target_endpoint_name.strip()
    else:
        model_name = spec

    def _json_list(value) -> list[str]:
        try:
            data = loads_or(value, [])
        except Exception:
            return []
        if not isinstance(data, list):
            return []
        return [str(x) for x in data if isinstance(x, (str, int, float)) and str(x)]

    def _image_like(name: str) -> bool:
        n = (name or "").lower()
        if looks_like_image_generation_model(n):
            return True
        return any(k in n for k in (
            "qwen-image", "qwen/image", "z-image", "flux", "stable-diffusion",
            "sdxl", "hidream", "boogu", "krea-2", "image-edit",
        ))

    with SessionLocal() as db:
        query = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
        if model_type:
            query = query.filter(ModelEndpoint.model_type == model_type)
        if target_endpoint_name:
            from core.database import contains
            query = query.filter(contains(ModelEndpoint.name, target_endpoint_name))
        if owner:
            query = owner_filter(query, ModelEndpoint, owner)
        endpoints = query.all()

        if not endpoints:
            raise ValueError("No enabled endpoints found" +
                             (f" matching '{target_endpoint_name}'" if target_endpoint_name else ""))

        for ep in endpoints:
            try:
                base, api_key = resolve_endpoint_runtime(ep, owner=owner)
            except Exception:
                continue
            provider = _detect_provider(base)
            headers = build_headers(api_key, base)

            if provider == "anthropic":
                matched = None
                for am in ANTHROPIC_MODELS:
                    if model_name.lower() in am.lower() or am.lower() in model_name.lower():
                        matched = am
                        break
                if matched:
                    return build_chat_url(base), matched, headers
            else:
                endpoint_reachable = False
                try:
                    models_url = build_models_url(base)
                    if models_url:
                        r = httpx.get(models_url, headers=headers, timeout=5)
                        r.raise_for_status()
                        endpoint_reachable = True
                        data = r.json()
                        items = data if isinstance(data, list) else (data.get("data") or [])
                        model_ids = [m.get("id") for m in items if isinstance(m, dict) and m.get("id")]
                        if not model_ids:
                            model_ids = [
                                m.get("name") or m.get("model")
                                for m in (data.get("models") or [])
                                if m.get("name") or m.get("model")
                            ]
                    else:
                        endpoint_reachable = True
                        model_ids = loads_or(ep.cached_models, [])
                except Exception:
                    model_ids = []

                if model_type == "image" and endpoint_reachable:
                    for extra in _json_list(getattr(ep, "pinned_models", None)) + _json_list(getattr(ep, "cached_models", None)):
                        if extra not in model_ids:
                            model_ids.append(extra)

                for mid in model_ids:
                    if mid.lower() == model_name.lower():
                        return build_chat_url(base), mid, headers

                for mid in model_ids:
                    if model_name.lower() in mid.lower() or mid.lower() in model_name.lower():
                        return build_chat_url(base), mid, headers

                if model_type == "image" and _image_like(model_name) and model_ids:
                    return build_chat_url(base), model_ids[0], headers

        raise ValueError(f"Model '{spec}' not found on any configured endpoint")
