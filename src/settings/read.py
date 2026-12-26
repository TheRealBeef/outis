"""Typed setting reads; the only default is DEFAULT_SETTINGS (no call-site literals)."""
from __future__ import annotations

import logging
from typing import Any, Iterable, Optional

logger = logging.getLogger(__name__)

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off", ""}


def setting(key: str) -> Any:
    """Saved value, else DEFAULT_SETTINGS[key]; None / unreadable = default. Unknown key: KeyError."""
    from src.settings import store
    default = store.DEFAULT_SETTINGS[key]
    try:
        value = store.get_setting(key, default)
    except Exception:
        logger.debug("setting %s unreadable; default used", key, exc_info=True)
        return default
    return default if value is None else value


def setting_bool(key: str) -> bool:
    from src.settings.store import DEFAULT_SETTINGS
    value = setting(key)
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    return bool(DEFAULT_SETTINGS[key])


def setting_int(key: str, lo: Optional[int] = None, hi: Optional[int] = None) -> int:
    from src.settings.store import DEFAULT_SETTINGS
    try:
        value = int(setting(key))
    except (TypeError, ValueError):
        value = int(DEFAULT_SETTINGS[key])
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def setting_choice(key: str, choices: Iterable[str]) -> str:
    """Lower-cased value when one of ``choices``, else the default."""
    from src.settings.store import DEFAULT_SETTINGS
    allowed = tuple(choices)
    value = str(setting(key) or "").strip().lower()
    return value if value in allowed else str(DEFAULT_SETTINGS[key])
