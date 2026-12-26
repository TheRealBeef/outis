"""Shared helpers for tool domain modules."""
from typing import Dict, Optional

from src.constants import internal_api_base
from src.tools.utils import tool_args  # noqa: F401


_INTERNAL_BASE = internal_api_base()


def _internal_headers(owner: Optional[str] = None) -> Dict[str, str]:
    from core.middleware import INTERNAL_TOOL_HEADER, INTERNAL_TOOL_TOKEN
    headers = {INTERNAL_TOOL_HEADER: INTERNAL_TOOL_TOKEN}
    if owner:
        headers["X-Outis-Owner"] = owner
    return headers
