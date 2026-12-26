"""default-deny route gate for API tokens. ``OUTIS_TOKEN_ROUTE_GATE=0`` turns off the route list and the chat
scope; exclusive scopes (agent:run, log:write) always hold."""
from __future__ import annotations

import os
from typing import Iterable, Optional

from core.middleware import path_is_route_or_child


def gate_enabled() -> bool:
    return str(os.environ.get("OUTIS_TOKEN_ROUTE_GATE", "")).strip().lower() not in {"0", "false", "no", "off"}


def _under(path: str, roots: Iterable[str]) -> bool:
    return any(path_is_route_or_child(path, root) for root in roots)


def refusal(path: str, scopes: Iterable[str]) -> Optional[str]:
    """Why token may not call ``path``, or None."""
    from src.constants import API_TOKEN_CHAT_SCOPE_PATHS, API_TOKEN_EXCLUSIVE_SCOPES, API_TOKEN_ROUTE_PATHS
    gate = gate_enabled()
    if gate and not _under(path, API_TOKEN_ROUTE_PATHS):
        return "API tokens can't use this route; sign in to use it."
    have = set(scopes or ())
    for scope, (own, _extra) in API_TOKEN_EXCLUSIVE_SCOPES.items():
        if _under(path, own):
            return None if scope in have else f"API token is not scoped for {scope}"
    for scope, (_own, extra) in API_TOKEN_EXCLUSIVE_SCOPES.items():
        if scope in have:
            return None if _under(path, extra) else f"API token is scoped for {scope} only"
    if gate and _under(path, API_TOKEN_CHAT_SCOPE_PATHS) and "chat" not in have:
        return "API token is not scoped for chat"
    return None
