"""Which models an account may use (Settings > Users), for requests and background work."""
from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)


class ModelNotAllowedError(RuntimeError):
    """The owner's account may not use this model."""


def allowed_models_from_privileges(privs: dict) -> Optional[frozenset[str]]:
    """Allowlist; ``None`` = unrestricted."""
    if privs.get("block_all_models"):
        return frozenset()
    raw = privs.get("allowed_models")
    allowed = raw if isinstance(raw, list) else []
    if not (privs.get("allowed_models_restricted") or allowed):
        return None
    return frozenset(m for m in allowed if isinstance(m, str))


def owner_allowed_models(owner: Optional[str]) -> Optional[frozenset[str]]:
    """Request-free allowlist; privileges that cannot be read allow nothing."""
    from core.owner_identity import auth_disabled
    if not owner or auth_disabled():
        return None
    try:
        from core.auth import shared_auth
        auth = shared_auth()
        if not auth.is_configured:
            return None
        return allowed_models_from_privileges(auth.get_privileges(owner) or {})
    except Exception:
        logger.warning("model limits of an account not read; model refused")
        return frozenset()


def require_owner_model(owner: Optional[str], model: Optional[str]) -> None:
    allowed = owner_allowed_models(owner)
    if allowed is not None and model not in allowed:
        raise ModelNotAllowedError(f"This account is not allowed to use model '{model}'.")
