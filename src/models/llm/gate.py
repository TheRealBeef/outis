import asyncio
import math
import os
import re
import threading
import time
from contextlib import asynccontextmanager, contextmanager, nullcontext
from src.models import time_ledger as _time_ledger
from src.models.context import is_local_endpoint
from typing import Dict, Optional
from urllib.parse import urlparse
from src.models.llm.hosts import logger, note_model_activity


_LOCAL_MODEL_LOCKS: Dict[str, asyncio.Lock] = {}


_LOCAL_MODEL_WAITING_FOREGROUND: Dict[str, int] = {}


_LOCAL_MODEL_CURRENT: Dict[str, Dict[str, object]] = {}


import contextvars as _cv  # noqa: E402


import weakref as _weakref  # noqa: E402


_IDLE_ONLY: "_cv.ContextVar[bool]" = _cv.ContextVar("outis_idle_slot_only", default=False)


_PREEMPTED: "_weakref.WeakSet" = _weakref.WeakSet()


@contextmanager
def idle_slot_only():
    """Model calls in this block run on a one-slot local host only while its slot is idle (else as before)."""
    token = _IDLE_ONLY.set(True)
    try:
        yield
    finally:
        _IDLE_ONLY.reset(token)


def take_preempted(task=None) -> bool:
    """True once when ``task`` (default: current) was cancelled by the gate for a foreground request."""
    task = task or asyncio.current_task()
    if task is not None and task in _PREEMPTED:
        _PREEMPTED.discard(task)
        return True
    return False


async def _one_slot_host(target_url: str, model: Optional[str] = None) -> bool:
    try:
        from src.automations import run_gate
        total = (await run_gate.probe_slots(target_url, model)).get("total")
        return total is not None and int(total) == 1
    except Exception:
        return False


def _normalize_usage_counts(input_value=0, output_value=0):
    """Safe int token counts, or ``None`` for malformed usage."""

    def _count(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if isinstance(value, int):
            count = value
        else:
            if not math.isfinite(value) or not value.is_integer():
                return None
            count = int(value)
        if count < 0 or count > (2**63 - 1):
            return None
        return count

    input_tokens = _count(input_value)
    output_tokens = _count(output_value)
    if input_tokens is None or output_tokens is None:
        return None
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }


def _normalize_http_status(value) -> Optional[int]:
    """Only genuine 3-digit integral HTTP status."""

    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        status = value
    elif isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            return None
        status = int(value)
    elif isinstance(value, str):
        text = value.strip()
        if not re.fullmatch(r"\d{3}", text):
            return None
        status = int(text)
    else:
        return None
    return status if 100 <= status <= 599 else None


def _local_model_gate_enabled() -> bool:
    return os.getenv("OUTIS_LOCAL_MODEL_GATE", "true").lower() not in {"0", "false", "no", "off"}


def _local_model_gate_key(target_url: str) -> str:
    """Key for one independently schedulable local inference endpoint."""
    parsed = urlparse(str(target_url or ""))
    host = (parsed.hostname or "").lower()
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return f"{parsed.scheme.lower()}://{host}:{port}"


def _gate_workload(workload: Optional[str]) -> str:
    return "background" if str(workload or "").lower() == "background" else "foreground"


async def _model_has_spare_slot(target_url: str, leave: int = 1, model: Optional[str] = None) -> bool:
    """Server keeps ``leave`` slots free (busy + 1 + leave <= slots)."""
    try:
        from src.automations import run_gate
        from src.models.sharing import slot_free
        slots = await run_gate.probe_slots(target_url, model)
        total = slots.get("total")
        if total is None:
            return True
        busy = max(int(slots.get("busy") or 0), run_gate.foreground_model_work())
        return slot_free(total, busy, leave)
    except Exception:
        return False


_LOCAL_MODEL_SIDE_RUNS: Dict[str, int] = {}


async def _claim_slot(gate_key: str, target_url: str, *, leave: int = 0, gate_lock=None,
                      count_foreground: bool = False, model: Optional[str] = None) -> bool:
    """Claim slot beside gate lock, keeping ``leave`` free.

    Probe awaits first; check + count with no await between.
    """
    try:
        from src.automations import run_gate
        from src.models.sharing import slot_free
        slots = await run_gate.probe_slots(target_url, model)
        total = slots.get("total")
        if total is None or int(total) < 2:
            return False
        side = _LOCAL_MODEL_SIDE_RUNS.get(gate_key, 0)
        held = 1 if gate_lock is not None and gate_lock.locked() else 0
        own = max(held, run_gate.foreground_model_work() if count_foreground else 0)
        busy = max(int(slots.get("busy") or 0), own + side)
        if not slot_free(int(total), busy, leave):
            return False
        _LOCAL_MODEL_SIDE_RUNS[gate_key] = side + 1
        return True
    except Exception:
        return False


def _count_side_run(gate_key: str) -> None:
    """Unchecked call beside lock still counts busy."""
    _LOCAL_MODEL_SIDE_RUNS[gate_key] = _LOCAL_MODEL_SIDE_RUNS.get(gate_key, 0) + 1


def _release_side_run(gate_key: str) -> None:
    _LOCAL_MODEL_SIDE_RUNS[gate_key] = max(0, _LOCAL_MODEL_SIDE_RUNS.get(gate_key, 0) - 1)


async def _model_reports_slots(target_url: str, model: Optional[str] = None) -> bool:
    """Host reports 2+ parallel slots."""
    try:
        from src.automations import run_gate
        total = (await run_gate.probe_slots(target_url, model)).get("total")
        return total is not None and int(total) >= 2
    except Exception:
        return False


_MODEL_IN_FLIGHT: Dict[str, int] = {}


_MODEL_IN_FLIGHT_LOCK = threading.Lock()


@contextmanager
def model_request_in_flight(url: str, model: str):
    """Count request in flight for ``url``; stamp activity at start and end."""
    key = (url or "").strip()
    note_model_activity(url, model)
    with _MODEL_IN_FLIGHT_LOCK:
        _MODEL_IN_FLIGHT[key] = _MODEL_IN_FLIGHT.get(key, 0) + 1
    try:
        yield
    finally:
        with _MODEL_IN_FLIGHT_LOCK:
            left = _MODEL_IN_FLIGHT.get(key, 0) - 1
            if left > 0:
                _MODEL_IN_FLIGHT[key] = left
            else:
                _MODEL_IN_FLIGHT.pop(key, None)
        note_model_activity(url, model)


def model_requests_in_flight() -> Dict[str, int]:
    """Snapshot ``{url: in flight}``."""
    with _MODEL_IN_FLIGHT_LOCK:
        return dict(_MODEL_IN_FLIGHT)


@asynccontextmanager
async def _local_model_slot(target_url: str, model: str, workload: Optional[str] = None):
    """Every model request: in-flight count + local-model gate."""
    span = _time_ledger.current_call()
    started = time.monotonic()
    with _purpose_task(span), model_request_in_flight(target_url, model):
        async with _local_model_gate(target_url, model, workload):
            if span is not None:
                span.gate_done(time.monotonic() - started)
            yield


def _purpose_task(span):
    """in-turn side job (review, compaction) named on the status line for its call."""
    from src.constants import MODEL_PURPOSE_STATUS_WORDS
    words = MODEL_PURPOSE_STATUS_WORDS.get(getattr(span, "purpose", "") or "") if span is not None else None
    if not words:
        return nullcontext()
    try:
        from src.agent import turn_status as _turn_status
        return _turn_status.task(words + "…")
    except Exception:
        return nullcontext()


@asynccontextmanager
async def _local_model_gate(target_url: str, model: str, workload: Optional[str] = None):
    """Serialize local model traffic; foreground chat first. Cloud untouched."""
    if not _local_model_gate_enabled() or not is_local_endpoint(target_url):
        yield
        return

    gate_key = _local_model_gate_key(target_url)
    gate_lock = _LOCAL_MODEL_LOCKS.setdefault(gate_key, asyncio.Lock())
    kind = _gate_workload(workload)
    current_task = asyncio.current_task()
    protected = False
    try:
        from src.models.sharing import current_share
        share = current_share()
    except Exception:
        share = None
    beside_leave: Optional[int] = 0
    fg_waiting = False

    def _unwait() -> None:
        nonlocal fg_waiting
        if fg_waiting:
            fg_waiting = False
            _LOCAL_MODEL_WAITING_FOREGROUND[gate_key] = max(
                0, _LOCAL_MODEL_WAITING_FOREGROUND.get(gate_key, 0) - 1)

    if kind == "foreground":
        if share and share[1] == "queue":
            _count_side_run(gate_key)
            try:
                yield
            finally:
                _release_side_run(gate_key)
            return
        if share:
            beside_leave = share[2] if share[1] == "slot" else None
        _LOCAL_MODEL_WAITING_FOREGROUND[gate_key] = (
            _LOCAL_MODEL_WAITING_FOREGROUND.get(gate_key, 0) + 1
        )
        fg_waiting = True
        current = dict(_LOCAL_MODEL_CURRENT.get(gate_key, {}))
        # Started automation run never interrupted
        if current.get("workload") == "background" and not current.get("protected"):
            task = current.get("task")
            if isinstance(task, asyncio.Task) and not task.done():
                logger.info(
                    "[model-gate] cancelling background local model call for foreground request model=%s",
                    model,
                )
                _PREEMPTED.add(task)
                task.cancel()
    else:
        try:
            from src.models.interactive_gate import has_foreground_activity
        except Exception:
            has_foreground_activity = lambda: False  # type: ignore
        try:
            from src.models.interactive_gate import note_automation_model_wait, automation_model_wait_mode
            wait_mode = automation_model_wait_mode()
        except Exception:
            wait_mode, note_automation_model_wait = None, (lambda reason: None)
        if wait_mode == "queue":
            _count_side_run(gate_key)
            try:
                yield
            finally:
                _release_side_run(gate_key)
            return
        protected = wait_mode in ("never", "slots", "wait")
        must_wait = wait_mode != "never"
        leave = share[2] if share else 1
        if wait_mode == "slots" and must_wait:
            must_wait = not await _model_has_spare_slot(target_url, leave, model)
            if not must_wait and await _model_reports_slots(target_url, model):
                if await _claim_slot(gate_key, target_url, leave=leave, gate_lock=gate_lock,
                                     count_foreground=True, model=model):
                    try:
                        yield
                    finally:
                        _release_side_run(gate_key)
                    return
        beside_leave = ({"slots": leave, "never": 0, "wait": None if share else 0}.get(wait_mode)
                        if protected else None)
        # idle-slot-only on a one-slot host: wait for the gate itself to be free (no foreground holding or
        # waiting, nothing beside it), then take it at once; never queue ahead of a chat.
        if must_wait and not protected and _IDLE_ONLY.get() and await _one_slot_host(target_url, model):
            from src.constants import IDLE_SLOT_SETTLE_SECONDS
            free_since = None
            note_automation_model_wait("waiting for the model: it is busy")
            try:
                while True:
                    busy = (gate_lock.locked() or _LOCAL_MODEL_WAITING_FOREGROUND.get(gate_key, 0) > 0
                            or _LOCAL_MODEL_SIDE_RUNS.get(gate_key, 0) > 0)
                    now_m = time.monotonic()
                    if busy:
                        free_since = None
                    elif free_since is None:
                        free_since = now_m
                    elif now_m - free_since >= IDLE_SLOT_SETTLE_SECONDS:
                        break
                    await asyncio.sleep(0.25)
            finally:
                note_automation_model_wait(None)
            must_wait = False
        waited = False
        try:
            while must_wait and (
                _LOCAL_MODEL_WAITING_FOREGROUND.get(gate_key, 0) > 0
                or has_foreground_activity()
            ):
                if not waited:
                    waited = True
                    note_automation_model_wait("foreground")
                await asyncio.sleep(0.25)
        finally:
            if waited:
                note_automation_model_wait(None)

    try:
        if gate_lock.locked() and beside_leave is not None and (kind == "foreground" or protected) \
                and await _claim_slot(gate_key, target_url, leave=beside_leave, gate_lock=gate_lock, model=model):
            _unwait()
            try:
                yield
            finally:
                _release_side_run(gate_key)
            return

        acquired = False
        _queued = kind == "foreground" and gate_lock.locked()
        if _queued:
            from src.agent import turn_status as _turn_status
            _holder = _LOCAL_MODEL_CURRENT.get(gate_key, {}).get("workload")
            try:
                _turn_status.gate_wait(target_url, "background work" if _holder == "background" else "another chat")
            except Exception:
                _turn_status.note("queued", "Waiting for the model")
        _bg_wait = kind != "foreground" and gate_lock.locked()
        if _bg_wait:
            from src.models.interactive_gate import note_automation_model_wait as _note_bg_wait
            _note_bg_wait("waiting for the model: it is busy")
        try:
            try:
                await gate_lock.acquire()
            finally:
                if _queued:
                    _turn_status.clear("queued")
                if _bg_wait:
                    _note_bg_wait(None)
            acquired = True
            _unwait()
            _LOCAL_MODEL_CURRENT[gate_key] = {
                "task": current_task,
                "workload": kind,
                "protected": kind == "background" and protected,
                "url": target_url,
                "model": model,
                "started": time.time(),
            }
            yield
        finally:
            _unwait()
            if acquired and gate_lock.locked():
                owner = _LOCAL_MODEL_CURRENT.get(gate_key, {}).get("task")
                if owner is current_task:
                    _LOCAL_MODEL_CURRENT.pop(gate_key, None)
                gate_lock.release()
    finally:
        _unwait()
