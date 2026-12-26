"""non-chat calls sharing local model host slots."""
from __future__ import annotations

import contextvars
from contextlib import contextmanager
from typing import Optional, Tuple

from src.constants import MODEL_SHARE_CONSUMERS, MODEL_SHARE_LEAVE_MAX, MODEL_SHARE_POLICIES

_CONSUMER: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "outis_model_consumer", default=None)

_WAIT_MODE = {"idle": "wait", "slot": "slots", "queue": "queue", "cancel": "cancel"}


def policies_of(consumer: str) -> Tuple[str, ...]:
    return MODEL_SHARE_POLICIES + (("cancel",) if consumer == "automations" else ())


@contextmanager
def model_consumer(name: Optional[str]):
    """Tag model calls in block as ``name``'s (None = chat rules)."""
    token = _CONSUMER.set(name if name in MODEL_SHARE_CONSUMERS else None)
    try:
        yield
    finally:
        _CONSUMER.reset(token)


def current_consumer() -> Optional[str]:
    return _CONSUMER.get()


def share_of(consumer: str) -> Tuple[str, int]:
    """(policy, slots to leave free) from Settings; unknown -> default."""
    from src.settings.store import DEFAULT_SETTINGS, get_setting
    key = f"model_share_{consumer}"
    default = DEFAULT_SETTINGS.get(key, "idle")
    try:
        policy = str(get_setting(key, default) or "")
    except Exception:
        policy = default
    if policy not in policies_of(consumer):
        policy = default
    default_leave = DEFAULT_SETTINGS.get(key + "_leave", 1)
    try:
        leave = int(get_setting(key + "_leave", default_leave))
    except Exception:
        leave = default_leave
    return policy, max(0, min(MODEL_SHARE_LEAVE_MAX, leave))


def current_share() -> Optional[Tuple[str, str, int]]:
    """(consumer, policy, leave) of tagged block, None when untagged."""
    consumer = _CONSUMER.get()
    if not consumer:
        return None
    return (consumer, *share_of(consumer))


def wait_mode(consumer: str) -> str:
    """Started-automation-run wait mode for ``consumer``'s background calls."""
    return _WAIT_MODE[share_of(consumer)[0]]


def slot_free(total, busy, leave: int) -> bool:
    """One more call fits: ``busy + 1 + leave <= total``. Unknown total = free."""
    if total is None:
        return True
    return int(busy or 0) + 1 + max(0, int(leave or 0)) <= int(total)
