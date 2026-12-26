"""Background-task AI endpoint resolver."""

from src.models.endpoints import (
    resolve_endpoint, resolve_utility_fallback_candidates, same_endpoint_base as _same_endpoint_base,
)
from src.models.llm_core import llm_call_async_with_fallback
from src.models.interactive_gate import wait_for_interactive_quiet


def resolve_task_endpoint(fallback_url=None, fallback_model=None, fallback_headers=None, owner=None):
    """(endpoint_url, model, headers) for background tasks."""
    return resolve_endpoint("task", fallback_url, fallback_model, fallback_headers, owner=owner)


def resolve_task_candidates(
    fallback_url=None,
    fallback_model=None,
    fallback_headers=None,
    override_url=None,
    override_model=None,
    override_headers=None,
    owner=None,
):
    """Ordered background-task LLM candidates."""
    candidates = []

    def _append(url, model, headers):
        if not url or not model:
            return
        key = (url, model)
        if any((u, m) == key for u, m, _ in candidates):
            return
        candidates.append((url, model, headers or {}))

    if override_url and override_model:
        headers = override_headers or {}
        try:
            from core.database import ModelEndpoint, SessionLocal
            from src.models.endpoints import normalize_base, resolve_endpoint_runtime, build_headers
            with SessionLocal() as db:
                from core.deps import owner_filter
                query = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
                for ep in owner_filter(query, ModelEndpoint, owner).all():
                    base = normalize_base(getattr(ep, "base_url", "") or "")
                    if _same_endpoint_base(override_url, base):
                        runtime_base, api_key = resolve_endpoint_runtime(ep, owner=owner)
                        headers = build_headers(api_key, runtime_base or base)
                        break
        except Exception:
            pass
        _append(override_url, override_model, headers)
    _append(*resolve_task_endpoint(fallback_url, fallback_model, fallback_headers, owner=owner))
    _append(*resolve_endpoint("utility", owner=owner))
    _append(*resolve_endpoint("default", owner=owner))
    for url, model, headers in resolve_utility_fallback_candidates(owner=owner):
        _append(url, model, headers)
    return candidates


def task_fallback_candidates(endpoint_url, model, headers=None, owner=None):
    """Task chain fallbacks minus the primary itself."""
    from src.models.endpoints import same_endpoint_base
    return [
        c for c in resolve_task_candidates(
            fallback_url=endpoint_url, fallback_model=model, fallback_headers=headers, owner=owner)
        if not (c[1] == model and (c[0] == endpoint_url or same_endpoint_base(c[0], endpoint_url)))
    ]


def standby_fallback_model(endpoint_url, model, owner=None, host_problem=None):
    """First fallback whose host is up; None if none."""
    if not endpoint_url or not model:
        endpoint_url, model, _h = resolve_task_endpoint(endpoint_url, model, None, owner=owner)
    if not endpoint_url or not model:
        return None
    for url, name, _headers in task_fallback_candidates(endpoint_url, model, owner=owner):
        problem = host_problem(url) if host_problem else None
        if not (problem and problem.get("state") == "down"):
            return name
    return None


async def task_llm_call_async(
    messages,
    *,
    fallback_url=None,
    fallback_model=None,
    fallback_headers=None,
    override_url=None,
    override_model=None,
    override_headers=None,
    owner=None,
    foreground=False,
    **kwargs,
):
    """Call shared background-task LLM candidate chain.

    ``foreground=True`` skips interactive-quiet wait.
    """
    resolver_kwargs = {
        "fallback_url": fallback_url,
        "fallback_model": fallback_model,
        "fallback_headers": fallback_headers,
        "owner": owner,
    }
    if override_url is not None:
        resolver_kwargs["override_url"] = override_url
    if override_model is not None:
        resolver_kwargs["override_model"] = override_model
    if override_headers is not None:
        resolver_kwargs["override_headers"] = override_headers
    candidates = resolve_task_candidates(
        **resolver_kwargs,
    )
    if not candidates:
        raise RuntimeError("No LLM endpoint available for background task")
    if not foreground:
        await wait_for_interactive_quiet("background task LLM")
    kwargs.setdefault("workload", "foreground" if foreground else "background")
    return await llm_call_async_with_fallback(candidates, messages=messages, **kwargs)
