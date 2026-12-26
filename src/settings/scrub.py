"""Secret scrubbing for settings shown to non-admins. Stdlib only."""

import functools
import re

_SECRET_KEY_PATTERNS = (
    "_api_key", "_apikey", "_password", "_passwd", "_pass", "_pwd",
    "_secret", "_client_secret", "_token", "_access_token", "_refresh_token",
    "_credential", "_credentials", "_key",
    "_pat", "_auth", "_bearer", "_passphrase",
)
_SECRET_KEY_ALLOW = ("google_pse_cx",)
_SENSITIVE_KEY_EXACT = (
    "notify_webhook_integration_id",
)


def _canonical_key_name(name: str) -> str:
    """JS-style names -> snake_case for matching."""
    n = (name or "").replace("-", "_")
    n = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", n)
    n = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", n)
    return n.lower()


def is_secret_key(name: str) -> bool:
    return _secret_name(name) if isinstance(name, str) else _secret_name_uncached(name)


@functools.lru_cache(maxsize=4096)
def _secret_name(name: str) -> bool:
    return _secret_name_uncached(name)


def _secret_name_uncached(name) -> bool:
    n = _canonical_key_name(name)
    if n in _SECRET_KEY_ALLOW:
        return False
    if n in _SENSITIVE_KEY_EXACT:
        return True
    return any(n.endswith(p) or n == p.lstrip("_") for p in _SECRET_KEY_PATTERNS)


def _scrub_value(key, value):
    """Mask non-empty secret-shaped string leaves, deep; keys kept."""
    if isinstance(value, dict):
        return {
            k: ("" if (is_secret_key(k) and isinstance(v, str) and v)
                else _scrub_value(k, v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_scrub_value(key, item) for item in value]
    if is_secret_key(key) and isinstance(value, str) and value:
        return ""
    return value


def scrub_settings(settings: dict) -> dict:
    """Copy of ``settings`` with secrets masked (deep)."""
    if not isinstance(settings, dict):
        return {}
    return {k: _scrub_value(k, v) for k, v in (settings or {}).items()}
