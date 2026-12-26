"""Local model server awake / model loaded probe."""

from __future__ import annotations

import logging
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

PROBE_TIMEOUT = 2.5


def _base(endpoint_url: str) -> str:
    url = str(endpoint_url or "")
    return url.split("/v1")[0] if "/v1" in url else url.rsplit("/", 1)[0]


def _same(a: str, b: str) -> bool:
    return a == b or a.split("/")[-1] == str(b).split("/")[-1]


def _ninfer_loading(resp) -> bool:
    """NInfer-all warmup: 503 ``model_loading`` on every route."""
    if resp.status_code != 503:
        return False
    try:
        err = resp.json().get("error")
    except Exception:
        return False
    return isinstance(err, dict) and err.get("code") == "model_loading"


async def model_phase(endpoint_url: str, model: str, *, timeout: float = PROBE_TIMEOUT) -> Tuple[str, str]:
    """(state, cause): state ``ready`` | ``loading`` | ``waking`` | ``unknown``; cause says why:
    ``server`` (no answer: machine / server waking), ``sleeping`` (NInfer model suspended, wakes on the
    request), ``loading`` (model loading or not loaded), ``warmup`` (NInfer 503 model_loading)."""
    from src.models.context import is_local_endpoint
    from src.models.hosts import is_host_url
    if not endpoint_url or not model or not (is_local_endpoint(endpoint_url) or is_host_url(endpoint_url)):
        return "unknown", ""
    import asyncio
    import httpx
    from src.models.hosts import control_model_state, probe_headers
    routed = await control_model_state(endpoint_url, model)
    if routed is not None:
        return _ROUTER_PHASES.get(routed, ("unknown", ""))
    headers = await asyncio.to_thread(probe_headers, endpoint_url)
    kw = {"headers": headers} if headers else {}
    base = _base(endpoint_url)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(f"{base}/api/v0/models", **kw)
            if resp.is_success:
                return _lmstudio(resp, model)
            resp = await client.get(f"{base}/v1/models", **kw)
            if _ninfer_loading(resp):
                return "loading", "warmup"
            found = _ninfer(resp, model) if resp.is_success else None
            if found is not None:
                return found
            resp = await client.get(f"{base}/health", **kw)
    except httpx.TimeoutException:
        return "waking", "server"
    except Exception:
        return "unknown", ""
    if resp.status_code == 200:
        return "ready", ""
    if resp.status_code == 503:
        return "loading", "warmup" if _ninfer_loading(resp) else "loading"
    return "unknown", ""


_ROUTER_PHASES = {"loaded": ("ready", ""), "sleeping": ("waking", "sleeping"), "loading": ("loading", "loading"),
                  "unloaded": ("loading", "loading"), "unloading": ("loading", "loading"),
                  "starting": ("waking", "server"), "stopped": ("waking", "server")}


def _lmstudio(resp, model: str) -> Tuple[str, str]:
    try:
        entries = resp.json().get("data") or []
    except Exception:
        return "unknown", ""
    for entry in entries:
        mid = str(entry.get("id") or "") if isinstance(entry, dict) else ""
        if _same(mid, model):
            return ("ready", "") if entry.get("state") == "loaded" else ("loading", "loading")
    return "unknown", ""


def _ninfer(resp, model: str) -> Optional[Tuple[str, str]]:
    """None when the answer has no NInfer status for ``model``."""
    try:
        entries = resp.json().get("data") or []
    except Exception:
        return None
    for entry in entries:
        if not isinstance(entry, dict) or not _same(str(entry.get("id") or ""), model):
            continue
        status = entry.get("status")
        value = status.get("value") if isinstance(status, dict) else None
        if value == "loaded":
            return "ready", ""
        if value == "sleeping":
            return "waking", "sleeping"
        if value in ("loading", "unloaded", "unloading"):
            return "loading", "loading"
        return None
    return None


async def model_state(endpoint_url: str, model: str, *, timeout: float = PROBE_TIMEOUT) -> str:
    """"ready", "loading" (model not loaded), "waking" (no answer in time / model asleep), or "unknown"."""
    return (await model_phase(endpoint_url, model, timeout=timeout))[0]
