"""Tolerant JSON decode for stored columns / fields."""
from __future__ import annotations

import builtins
import json
from typing import Any, Optional

_UNSET = object()


def loads_or(raw: Any, default: Any, *, type: Any = _UNSET) -> Any:  # noqa: A002
    """Decoded ``raw``, else ``default``.

    None / '' / blank / malformed -> default. bytes decoded as UTF-8; non-text values (already
    decoded) pass through. ``type``: required instance type(s) (default: type of ``default``
    when not None; ``object`` / None = any)."""
    if raw is None:
        return default
    if isinstance(raw, (bytes, bytearray)):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            return default
    if isinstance(raw, str):
        if not raw.strip():
            return default
        try:
            value = json.loads(raw)
        except (TypeError, ValueError):
            return default
    else:
        value = raw
    want: Optional[Any] = builtins.type(default) if type is _UNSET and default is not None else (
        None if type is _UNSET else type)
    if want is not None and want is not object and not isinstance(value, want):
        return default
    return value


def clean_text(value: Any) -> Any:
    """``value`` with half surrogate pairs in its texts replaced (halves that meet are joined): they have no UTF-8
    form, so the database, a file or a request would refuse the whole text. The same object when nothing changed."""
    if isinstance(value, str):
        if value.isascii():
            return value
        try:
            value.encode("utf-8")
            return value
        except UnicodeEncodeError:
            return value.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    if isinstance(value, dict):
        out = {clean_text(k): clean_text(v) for k, v in value.items()}
        return value if all(a is b and out[a] is value[a] for a, b in zip(value, out)) else out
    if type(value) in (list, tuple):
        items = [clean_text(v) for v in value]
        return value if all(a is b for a, b in zip(value, items)) else type(value)(items)
    return value
