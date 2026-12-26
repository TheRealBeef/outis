"""Web UI view settings per account."""
from __future__ import annotations

import json
import os
import re
from typing import Optional

from src.constants import (
    APP_PREF_VALUE_MAX_BYTES, WEB_VIEW_PART_MAX_CHARS, WEB_VIEW_PREF_KEY, WEB_VIEW_PREF_PARTS,
)

_INT = re.compile(r"-?\d{1,9}(\.\d{1,6})?")


def enabled() -> bool:
    raw = os.environ.get("OUTIS_WEB_VIEW_SYNC", "1").strip().lower()
    return raw not in ("0", "off", "false", "no")


def _part_ok(kind, text: str) -> bool:
    if len(text) > WEB_VIEW_PART_MAX_CHARS:
        return False
    if isinstance(kind, tuple):
        return text in kind
    if kind == "flag":
        return text in ("0", "1")
    if kind == "int":
        return bool(_INT.fullmatch(text))
    if kind == "json":
        try:
            return isinstance(json.loads(text), (dict, list))
        except ValueError:
            return False
    return kind == "str"


def validate_patch(value) -> Optional[dict]:
    """Checked patch, or None (clear all). ValueError names first bad part."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"{WEB_VIEW_PREF_KEY} must be an object")
    out = {}
    for key, text in value.items():
        kind = WEB_VIEW_PREF_PARTS.get(key)
        if kind is None:
            raise ValueError(f"{WEB_VIEW_PREF_KEY}: unknown view setting {key!r}")
        if text is not None and not (isinstance(text, str) and _part_ok(kind, text)):
            raise ValueError(f"{WEB_VIEW_PREF_KEY}: bad value for {key!r}")
        out[key] = text
    return out


def stored(value) -> dict:
    """Stored object, known valid parts only."""
    if not isinstance(value, dict):
        return {}
    return {k: v for k, v in value.items()
            if k in WEB_VIEW_PREF_PARTS and isinstance(v, str) and _part_ok(WEB_VIEW_PREF_PARTS[k], v)}


def merge(current, patch: Optional[dict]) -> Optional[dict]:
    """``patch`` applied to stored object; None if empty. ValueError over size cap."""
    if patch is None:
        return None
    out = stored(current)
    for key, text in patch.items():
        if text is None:
            out.pop(key, None)
        else:
            out[key] = text
    if len(json.dumps(out)) > APP_PREF_VALUE_MAX_BYTES:
        raise ValueError(f"{WEB_VIEW_PREF_KEY} is too large")
    return out or None


def page_blob(user: Optional[str]) -> str:
    """Page copy ``{"on": true, "keys": [...], "value": {...}}``; safe in JSON script tag."""
    if not enabled() or not user:
        data = {"on": False}
    else:
        from src.settings.routes.prefs import _load_for_user
        try:
            value = stored(_load_for_user(user).get(WEB_VIEW_PREF_KEY))
        except Exception:
            value = {}
        data = {"on": True, "keys": list(WEB_VIEW_PREF_PARTS), "value": value}
    text = json.dumps(data, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
