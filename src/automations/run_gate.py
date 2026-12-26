"""When due automation may start while Outis in use."""

from __future__ import annotations

import asyncio
import logging
import time
from src.settings.read import setting

logger = logging.getLogger(__name__)

FOREGROUND_POLICIES = ("smart", "delay", "alongside", "cancel")
DEFAULT_FOREGROUND_POLICY = "delay"
_POLICY_OF_SHARE = {"slot": "smart", "idle": "delay", "queue": "alongside", "cancel": "cancel"}

_NO_SLOT_API: dict = {}
_SLOT_PROBES: dict = {}
_LAST_SLOT_TOTAL: dict = {}


def note_model_call(started: bool) -> None:
    """Model call start / end = progress of the running automation (stall watchdog). Never raises."""
    import sys
    scheduler = sys.modules.get("src.automations.scheduler")
    if scheduler is None:
        return
    try:
        scheduler.note_run_progress({"type": "model_start" if started else "model_end"})
    except Exception:
        logger.debug("model call progress not noted", exc_info=True)


def foreground_policy() -> str:
    """Internal policy of Settings ``model_share_automations``."""
    try:
        from src.models.sharing import share_of
        return _POLICY_OF_SHARE.get(share_of("automations")[0], DEFAULT_FOREGROUND_POLICY)
    except Exception:
        return DEFAULT_FOREGROUND_POLICY


def slots_to_leave() -> int:
    """Slots a starting automation keeps free for user ("smart")."""
    try:
        from src.models.sharing import share_of
        return share_of("automations")[1]
    except Exception:
        return 1


def max_wait_seconds() -> float:
    """Seconds a due automation may wait before starting anyway (0 = unbounded)."""
    try:
        minutes = int(setting("automation_max_wait_minutes") or 0)
    except (TypeError, ValueError):
        minutes = 30
    except Exception:
        minutes = 30
    return float(max(0, min(1440, minutes)) * 60)


def configured_slots(endpoint_url: str, model: str | None = None) -> int:
    """the Models window per-model parallel slots for the host at ``endpoint_url``; 0 = ask the host."""
    try:
        from src.models.hosts import model_slots_for_url
        return model_slots_for_url(endpoint_url, model)
    except Exception:
        return 0


def _slots_base(endpoint_url: str) -> str:
    url = str(endpoint_url or "").rstrip("/")
    return url.split("/v1")[0] if "/v1" in url else url.rsplit("/", 1)[0]


async def probe_slots(endpoint_url, model: str | None = None) -> dict:
    """{"total": int | None, "busy": int | None, "source": str}; total None = remote.

    ``endpoint_url`` may be lazy callable (url, or (url, model)). A per-model override (the Models window,
    ``model``'s tab; no model = the host's smallest) beats what the host reports.
    """
    if callable(endpoint_url):
        try:
            endpoint_url = await asyncio.to_thread(endpoint_url)
        except Exception:
            endpoint_url = None
    if isinstance(endpoint_url, (tuple, list)):
        endpoint_url, model = (list(endpoint_url) + [None, None])[:2]
        model = model or None
    if not endpoint_url:
        return {"total": 1, "busy": None, "source": "unknown endpoint"}
    configured = await asyncio.to_thread(configured_slots, endpoint_url, model)
    if configured:
        return {"total": configured, "busy": None, "source": "model setting"}
    try:
        from src.models.hosts import cached_slots_for_url
        host_slots = cached_slots_for_url(endpoint_url, model)
    except Exception:
        host_slots = None
    if host_slots:
        return {"total": host_slots.get("total"), "busy": host_slots.get("busy"),
                "source": host_slots.get("source") or "host status"}
    try:
        from src.models.context import is_local_endpoint
        from src.models.hosts import is_host_url
        local = await asyncio.to_thread(
            lambda: is_local_endpoint(endpoint_url) or bool(is_host_url(endpoint_url)))
    except Exception:
        local = True
    if not local:
        return {"total": None, "busy": None, "source": "remote endpoint"}
    base = _slots_base(endpoint_url)
    now = time.monotonic()
    ckey = f"{base}#{model}" if model else base
    for store in (_NO_SLOT_API, _SLOT_PROBES):
        cached = store.get(ckey)
        if cached and cached[0] > now:
            return dict(cached[1])
    import httpx
    unreachable = False
    try:
        from src.models.hosts import probe_headers
        headers = await asyncio.to_thread(probe_headers, endpoint_url)
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{base}/slots", **({"headers": headers} if headers else {}))
        slots = resp.json() if resp.is_success else None
    except Exception as exc:
        slots = None
        unreachable = isinstance(exc, (httpx.TimeoutException, httpx.ConnectError))
    if isinstance(slots, list) and slots:
        busy = sum(1 for s in slots if isinstance(s, dict) and s.get("is_processing"))
        total, source = len(slots), "llama.cpp /slots"
        if _is_ninfer_slots(endpoint_url, slots):
            lanes = await _ninfer_lanes(base, headers, model)
            if lanes is None:
                result = {"total": None, "busy": None, "source": "NInfer (no /v1/load answer)"}
                from src.constants import MODEL_SLOTS_RETRY_SECONDS as _retry
                _NO_SLOT_API[ckey] = (now + _retry, result)
                return dict(result)
            total, busy, source = lanes[0], (min(lanes[1], lanes[0]) if lanes[1] is not None
                                             else min(busy, lanes[0])), lanes[2]
        result = {"total": total, "busy": busy, "source": source}
        from src.constants import MODEL_SLOTS_PROBE_CACHE_SECONDS
        _SLOT_PROBES[ckey] = (time.monotonic() + MODEL_SLOTS_PROBE_CACHE_SECONDS, result)
        _LAST_SLOT_TOTAL[ckey] = total
        return dict(result)
    from src.constants import MODEL_SLOTS_CACHE_SECONDS, MODEL_SLOTS_RETRY_SECONDS
    if unreachable:
        last = _LAST_SLOT_TOTAL.get(ckey)
        result = ({"total": last, "busy": None, "source": "last /slots answer (no answer now)"}
                  if last else {"total": 1, "busy": None, "source": "no answer (1 slot)"})
        _NO_SLOT_API[ckey] = (now + MODEL_SLOTS_RETRY_SECONDS, result)
        return dict(result)
    result = {"total": 1, "busy": None, "source": "no slot API (1 slot)"}
    _NO_SLOT_API[ckey] = (now + MODEL_SLOTS_CACHE_SECONDS, result)
    return dict(result)


async def _ninfer_lanes(base: str, headers, model: str | None = None) -> tuple | None:
    """None unread."""
    import httpx
    from src.models import hosts as mh
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            got = await mh._ninfer_lanes(client, base, dict(headers or {}), str(model or "").split("/")[-1])
    except Exception:
        return None
    if not got.get("total"):
        return None
    return got["total"], got.get("busy"), got["source"]


def _is_ninfer_slots(endpoint_url: str, slots: list) -> bool:
    """NInfer /slots answer or NInfer-runtime host."""
    if any(isinstance(s, dict) and ("retained" in s or "session_digest" in s) for s in slots):
        return True
    try:
        from src.models.reasoning_effort import _host_runtime
        return _host_runtime(endpoint_url) == "ninfer"
    except Exception:
        return False


def foreground_model_work() -> int:
    """Foreground chat streams / agent runs using a model now."""
    try:
        from src.models.interactive_gate import _live_foreground_work
        return len(_live_foreground_work())
    except Exception:
        return 0


async def start_decision(endpoint_url, *, needs_model: bool = True,
                         running_automations: int = 0, policy: str | None = None) -> dict:
    """May due automation start now?

    Returns {"start", "policy", "reasons", "slots_total", "slots_busy", "slots_source"}.
    """
    policy = policy or foreground_policy()
    out = {"start": True, "policy": policy, "reasons": [],
           "slots_total": None, "slots_busy": None, "slots_source": ""}
    if policy == "alongside":
        return out
    try:
        from src.models.interactive_gate import foreground_activity_reasons
        reasons = list(foreground_activity_reasons())
    except Exception:
        reasons = []
    if not reasons:
        return out
    if policy == "smart" and not needs_model:
        return out
    if policy == "smart":
        slots = await probe_slots(endpoint_url)
        out["slots_source"] = slots["source"]
        if slots["total"] is None:
            return out
        busy = max(int(slots["busy"] or 0), foreground_model_work() + int(running_automations or 0))
        out["slots_total"], out["slots_busy"] = slots["total"], busy
        from src.models.sharing import slot_free
        if slot_free(slots["total"], busy, slots_to_leave()):
            return out
        reasons = reasons + [f"model slots busy {busy}/{slots['total']} ({slots['source']})"]
    out["start"] = False
    out["reasons"] = reasons
    return out
