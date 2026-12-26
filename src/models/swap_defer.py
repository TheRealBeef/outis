"""Background work never swaps the model on a router host (NInfer catalogue).

A background request (``workload="background"``) naming a catalogue model that is not loaded, while
another model holds the host's room (``models_max``), waits until that model is loaded (the user's chat
loads it, or a preload) instead of making the router swap: a swap costs the user's next turn a wake or
a cold load. The wait shows as "Waiting for <model>" on the chat's status line, the automation run's
card and the host's card (Models window); after ``SWAP_DEFER_MAX_SECONDS`` the work is skipped with
``SwapDeferred`` (HTTP 503). A run the user started by hand (wait mode ``never``) and foreground work
go straight through. No evidence (no cached status, unknown model) = no wait.
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from src import constants as C

logger = logging.getLogger(__name__)

_SEQ = itertools.count(1)
_WAITING: Dict[int, Dict[str, Any]] = {}
_RESIDENT = ("loaded", "loading", "sleeping")


class SwapDeferred(HTTPException):
    """Background work skipped: its model never got loaded."""

    def __init__(self, detail: str):
        super().__init__(503, detail)


def _short(model: str) -> str:
    return str(model or "").split("/")[-1]


def _status_for(url: str) -> Tuple[Optional[Dict[str, Any]], str]:
    from src.models import hosts as mh
    key = mh.host_key(url or "")
    if not key:
        return None, ""
    for ep_id, (_exp, status) in list(mh._STATUS.items()):
        if status.get("key") == key:
            return status, str(ep_id)
    return None, ""


def _models_max(ep_id: str) -> int:
    from src.models import hosts as mh
    router = (mh._PROFILE_SEEN.get(ep_id) or {}).get("router") or {}
    n = router.get("models_max")
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 1


def would_swap(url: str, model: str) -> str:
    """The model a request for ``model`` on ``url``'s router host would push out; "" = no swap."""
    status, ep_id = _status_for(url)
    if not status or status.get("runtime") != "ninfer" or not model:
        return ""
    rows = [m for m in status.get("models") or [] if isinstance(m, dict) and m.get("id")]
    if len(rows) < 2:
        return ""
    states = status.get("model_states") or {}
    suspended = status.get("residency") == "suspended"

    def state(m: Dict[str, Any]) -> str:
        st = states.get(m["id"]) or m.get("state") or ("loaded" if m.get("loaded") else "")
        return "sleeping" if st == "loaded" and suspended else st

    tail = _short(model)
    mine = next((m for m in rows if m["id"] == model), None) or \
        next((m for m in rows if _short(m["id"]) == tail), None)
    if mine is None:
        return ""
    own = state(mine)
    if own in ("loaded", "loading"):
        return ""
    from src.models.role_resolve import _last_requested
    if _last_requested(str(status.get("key") or ""), float(status.get("checked_at") or 0)) == mine["id"]:
        return ""
    others = [m["id"] for m in rows if m is not mine and state(m) in _RESIDENT]
    if not others:
        return ""
    room = _models_max(ep_id)
    if len(others) + (1 if own == "sleeping" else 0) <= room - (0 if own == "sleeping" else 1):
        return ""
    loaded = [m["id"] for m in rows if m is not mine and state(m) in ("loaded", "loading")]
    return (loaded or others)[0]


def waiting_for_host(url: str) -> List[Dict[str, Any]]:
    """Background work waiting on ``url``'s host: [{model, purpose, since}], oldest first."""
    from src.models import hosts as mh
    key = mh.host_key(url or "")
    rows = [w for w in _WAITING.values() if key and w["key"] == key]
    rows.sort(key=lambda w: w["since"])
    return [{"model": w["model"], "purpose": w["purpose"], "since": w["since"]} for w in rows]


def _refresh(url: str) -> None:
    _status, ep_id = _status_for(url)
    if ep_id:
        from src.models.role_resolve import _refresh as refresh
        refresh(ep_id)


def _show(label: str, detail: str) -> None:
    from core import hooks
    hooks.run("turn_status.note", "queued", label, detail)
    try:
        from src.models.interactive_gate import note_automation_model_wait
        note_automation_model_wait(label[:1].lower() + label[1:])
    except Exception:
        pass


def _clear() -> None:
    from core import hooks
    hooks.run("turn_status.clear", "queued")
    try:
        from src.models.interactive_gate import note_automation_model_wait
        note_automation_model_wait(None)
    except Exception:
        pass


def _purpose() -> str:
    try:
        from src.models import output_cap
        return output_cap.current_purpose(stream=False) or "background work"
    except Exception:
        return "background work"


async def hold(url: str, model: str, workload: Optional[str]) -> None:
    """Wait until a background request for ``model`` needs no swap; raise ``SwapDeferred`` past the limit."""
    if str(workload or "").lower() != "background":
        return
    try:
        from src.models.interactive_gate import automation_model_wait_mode
        if automation_model_wait_mode() == "never":
            return
    except Exception:
        pass
    holder = would_swap(url, model)
    if not holder:
        return
    from src.models import hosts as mh
    seq = next(_SEQ)
    purpose = _purpose()
    started_wall, started = time.time(), time.monotonic()
    _WAITING[seq] = {"key": mh.host_key(url), "model": str(model), "purpose": purpose, "since": started_wall}
    label = f"Waiting for {_short(model)}"
    detail = (f"{_short(holder)} is loaded. Background work does not swap models; it runs once "
              f"{_short(model)} is loaded (for example when a chat uses it).")
    logger.info("[swap-defer] %s waits for %s (loaded: %s)", purpose, model, holder)
    _show(label, detail)
    outcome = "ok"
    try:
        while True:
            if time.monotonic() - started >= C.SWAP_DEFER_MAX_SECONDS:
                outcome = "max_wait"
                break
            await asyncio.sleep(C.SWAP_DEFER_POLL_SECONDS)
            _refresh(url)
            if not would_swap(url, model):
                break
    finally:
        _WAITING.pop(seq, None)
        _clear()
        waited = time.monotonic() - started
        try:
            from src.models import time_ledger
            time_ledger.record_wait(f"waiting for {_short(model)}", started_wall, waited, outcome=outcome)
        except Exception:
            pass
    if outcome == "max_wait":
        minutes = round(C.SWAP_DEFER_MAX_SECONDS / 60)
        raise SwapDeferred(f"Skipped {purpose}: {_short(model)} was not loaded within {minutes} min and "
                           f"background work does not swap models (loaded: {_short(holder)}).")


def reset() -> None:
    """Tests: forget waiters."""
    _WAITING.clear()
