"""Editable built-in tool instructions (``TOOL_SECTIONS``). Edits live in ``builtin_tool_overrides``; applied
by ``agent_loop._section_text``.
"""
from __future__ import annotations

from typing import Optional

OVERRIDES_KEY = "builtin_tool_overrides"


def _sections() -> dict:
    from src.agent.loop import TOOL_SECTIONS
    out = {}
    for key, text in TOOL_SECTIONS.items():
        for name in (key if isinstance(key, tuple) else (key,)):
            if isinstance(name, str):
                out[name] = text
    return out


def _overrides(settings: dict) -> dict:
    ov = settings.get(OVERRIDES_KEY)
    return dict(ov) if isinstance(ov, dict) else {}


def default_text(name: str) -> Optional[str]:
    """Shipped instructions of ``name``; None when absent."""
    return _sections().get(name)


def instructions(name: str) -> Optional[dict]:
    """``{name, text, default, edited}``; None without block."""
    default = default_text(name)
    if default is None:
        return None
    from src.settings.store import load_settings
    ov = _overrides(load_settings())
    text = ov.get(name)
    edited = isinstance(text, str) and bool(text.strip())
    return {"name": name, "text": text if edited else default, "default": default, "edited": edited}


def save(name: str, text: str) -> dict:
    """Store edit; text equal to default clears it."""
    default = default_text(name)
    if default is None:
        raise KeyError(name)
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text is required")
    from src.settings.store import load_settings, save_settings, settings_lock
    with settings_lock():
        settings = load_settings()
        ov = _overrides(settings)
        if text.strip() == default.strip():
            ov.pop(name, None)
        else:
            ov[name] = text
        settings[OVERRIDES_KEY] = ov
        save_settings(settings)
    return instructions(name)


def reset(name: str) -> dict:
    """Reset to shipped instructions."""
    if default_text(name) is None:
        raise KeyError(name)
    from src.settings.store import load_settings, save_settings, settings_lock
    with settings_lock():
        settings = load_settings()
        ov = _overrides(settings)
        if name in ov:
            ov.pop(name)
            settings[OVERRIDES_KEY] = ov
            save_settings(settings)
    return instructions(name)


def flags(names, settings: dict) -> dict:
    """``{name: {"edited": bool}}`` per tool in ``names`` with instructions."""
    sections = _sections()
    ov = _overrides(settings)
    return {n: {"edited": isinstance(ov.get(n), str) and bool(ov[n].strip())}
            for n in names if n in sections}
