"""Shared route auth helpers."""

import os
from typing import Optional
from fastapi import Request, HTTPException

from core.owner_identity import auth_disabled, effective_storage_owner


def is_direct_loopback_request(request: Request) -> bool:
    """Local operator transport. Grants no model/tool authority."""
    client = getattr(request, "client", None)
    if not client or client.host not in {"127.0.0.1", "::1"}:
        return False
    forwarding = ("cf-connecting-ip", "cf-ray", "cf-visitor", "x-forwarded-for",
                  "x-forwarded-host", "x-forwarded-proto", "x-real-ip", "forwarded")
    if any(request.headers.get(name) for name in forwarding):
        return False
    if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
        return False
    origin = request.headers.get("origin")
    if origin and origin != str(request.base_url).rstrip("/"):
        return False
    return True


def get_current_user(request: Request) -> Optional[str]:
    """Username from request state (auth middleware)."""
    return getattr(request.state, 'current_user', None)


def effective_user(request: Request) -> Optional[str]:
    """Real human behind request, for ownership. API token -> owner; never escalates."""
    if getattr(request.state, "api_token", False):
        owner = getattr(request.state, "api_token_owner", None)
        if owner:
            return owner
    return get_current_user(request)


def _is_api_token_request(request: Request) -> bool:
    """True when middleware authenticated bearer API token."""
    return bool(getattr(request.state, "api_token", False))


def is_delegated_credential(request: Request) -> bool:
    """Credential acting FOR a human (API token)? Token never inherits owner's shell."""
    return _is_api_token_request(request)


def require_api_token_scope(request: Request, scope: str) -> Optional[str]:
    """Require ``scope`` for API-token requests. Owner resolution never grants authority."""
    if not _is_api_token_request(request):
        return get_current_user(request)
    scopes = set(getattr(request.state, "api_token_scopes", []) or [])
    if scope not in scopes:
        raise HTTPException(403, f"API token missing required scope: {scope}")
    owner = getattr(request.state, "api_token_owner", None)
    if not owner:
        raise HTTPException(403, "API token has no owner")
    return owner


def require_chat_api_token_scope(request: Request) -> Optional[str]:
    """FastAPI dependency for chat/session/history bearer surfaces."""
    return require_api_token_scope(request, "chat")


def require_authenticated_request(request: Request) -> str:
    """Browser session or valid API token. Only for routes touching no owner-scoped data."""
    if _is_api_token_request(request):
        return effective_user(request) or ""
    return require_user(request)


def _auth_disabled() -> bool:
    """True when auth disabled via .env (mirrors app.py parse)."""
    return auth_disabled()


def storage_owner_for_request(request: Request) -> Optional[str]:
    """Storage owner bucket; not route auth."""
    return effective_storage_owner(effective_user(request))


def require_user(request: Request) -> str:
    """Reject unauthenticated callers if middleware bypassed. Returns username or "".

    "" = auth off, unconfigured first run on loopback, or LOCALHOST_BYPASS on loopback.
    """
    if _is_api_token_request(request):
        raise HTTPException(403, "API tokens must use a scope-aware API route")

    u = get_current_user(request)
    if u:
        return u
    if _auth_disabled():
        return ""
    auth_mgr = getattr(request.app.state, "auth_manager", None)
    client = getattr(request, "client", None)
    host = (client.host if client else "") or ""
    is_loopback = host in ("127.0.0.1", "::1", "localhost")
    if is_loopback and os.getenv("LOCALHOST_BYPASS", "false").lower() == "true":
        return ""
    if auth_mgr is not None and getattr(auth_mgr, "is_configured", False):
        raise HTTPException(401, "Not authenticated")
    if is_loopback:
        return ""
    raise HTTPException(401, "Not authenticated")


def owner_of(request: Request, *, empty: Optional[str] = None) -> Optional[str]:
    """Route data owner: the signed-in user (``require_user`` rules: 401 when auth on and nobody
    signed in, 403 for API tokens). No owner (auth off, loopback first run, LOCALHOST_BYPASS)
    returns ``empty``: None by default, ``""`` for stores keyed by string owner."""
    return require_user(request) or empty


def require_privilege(request: Request, key: str) -> str:
    """Reject callers lacking privilege `key`; returns username. Admins get all."""
    user = require_user(request)
    if not user:
        return user
    auth_mgr = getattr(request.app.state, "auth_manager", None)
    if auth_mgr is None:
        return user
    try:
        privs = auth_mgr.get_privileges(user) or {}
    except Exception:
        return user
    if not isinstance(privs, dict):
        privs = {}
    # Missing key = permitted (fail open; UI gates display).
    if not privs.get(key, True):
        raise HTTPException(403, f"Your account is not allowed to {key.removeprefix('can_').replace('_', ' ')}.")
    return user


def owner_filter(query, model_cls, user: str, *, include_shared: bool = True):
    """Only rows owned by `user` (optionally NULL-owner = shared; '' is not). No-op when `user` empty."""
    from core.owner_identity import owner_clause
    return query.filter(owner_clause(model_cls.owner, user, empty="all", with_ownerless=include_shared,
                                     blank_ownerless=False))


def is_internal_tool_request(request) -> bool:
    """HTTP auth/owner attribution doesn't make tool payload user intent."""
    from core.middleware import INTERNAL_TOOL_HEADER, INTERNAL_TOOL_TOKEN
    return (request.headers.get(INTERNAL_TOOL_HEADER) == INTERNAL_TOOL_TOKEN
            or getattr(request.state, "current_user", None) == "internal-tool")


def is_agent_request(request) -> bool:
    """Agent tool loopback (any internal-token header, valid or not). True when the check errors (fail closed)."""
    try:
        from core.middleware import INTERNAL_TOOL_HEADER
        headers = getattr(request, "headers", None) or {}
        return bool(headers.get(INTERNAL_TOOL_HEADER)) or (
            getattr(getattr(request, "state", None), "current_user", None) == "internal-tool")
    except Exception:
        return True


def require_human(request, *, allow_api_token: bool = False,
                  message: str = "Not available to agent tools") -> None:
    """One guard for human-only routes. Refuses agent loopback and, unless ``allow_api_token``, bearer API tokens.
    Fails closed."""
    if is_agent_request(request):
        raise HTTPException(403, message)
    if not allow_api_token and hasattr(request, "state") and _is_api_token_request(request):
        raise HTTPException(403, message)
