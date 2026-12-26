"""Settings with env-var fallback. Saved setting wins."""
from __future__ import annotations

import logging
import os
from typing import Mapping, Optional
from src.settings.read import setting

logger = logging.getLogger(__name__)

SETTING_ENV_FALLBACKS: dict[str, str] = {
    "search_url": "SEARXNG_INSTANCE",
    "brave_api_key": "BRAVE_API_KEY",
    "google_pse_key": "GOOGLE_API_KEY",
    "google_pse_cx": "GOOGLE_PSE_CX",
    "tavily_api_key": "TAVILY_API_KEY",
    "serper_api_key": "SERPER_API_KEY",
    "ydc_api_key": "YDC_API_KEY",
    "app_public_url": "OAUTH_REDIRECT_BASE_URL",
    "forge_url": "OUTIS_FORGE_URL",
}


def _env_values() -> dict[str, str]:
    """Values by literal name (scripts/dev/generate_env_reference.py greps them)."""
    return {
        "search_url": os.environ.get("SEARXNG_INSTANCE", ""),
        "brave_api_key": os.environ.get("BRAVE_API_KEY", ""),
        "google_pse_key": os.environ.get("GOOGLE_API_KEY", ""),
        "google_pse_cx": os.environ.get("GOOGLE_PSE_CX", ""),
        "tavily_api_key": os.environ.get("TAVILY_API_KEY", ""),
        "serper_api_key": os.environ.get("SERPER_API_KEY", ""),
        "ydc_api_key": os.environ.get("YDC_API_KEY", ""),
        "app_public_url": os.environ.get("OAUTH_REDIRECT_BASE_URL", ""),
        "forge_url": os.environ.get("OUTIS_FORGE_URL", ""),
    }


def env_fallback(key: str) -> str:
    """Env value behind setting ``key`` ("" when unset)."""
    return (_env_values().get(key) or "").strip()


def env_sources(settings: dict) -> dict[str, str]:
    """{setting key: env var name} for empty settings an env var fills."""
    values = _env_values()
    out = {}
    for key, name in SETTING_ENV_FALLBACKS.items():
        if str(settings.get(key) or "").strip():
            continue
        if (values.get(key) or "").strip():
            out[key] = name
    return out


def public_base_url() -> str:
    """External origin, no trailing slash ("" if unset)."""
    try:
        public = str(setting("app_public_url") or "").strip()
    except Exception:
        public = ""
    return (public or env_fallback("app_public_url")).rstrip("/")


def warn_legacy_env(environ: Optional[Mapping[str, str]] = None) -> list[str]:
    """Sorted ignored ``ODYSSEUS_*`` names; logs names, never values."""
    from src.constants import LEGACY_ENV_PREFIX
    env = os.environ if environ is None else environ
    names = sorted(k for k in env if str(k).startswith(LEGACY_ENV_PREFIX))
    if names:
        logger.warning("Ignored Odysseus-era environment variables (rename to OUTIS_*, same values): %s",
                       ", ".join(names))
    return names
