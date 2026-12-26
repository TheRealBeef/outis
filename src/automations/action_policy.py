"""Privilege policy for automation actions."""

from __future__ import annotations

ADMIN_ONLY_AUTOMATION_ACTIONS = frozenset({
    "run_local",
    "run_script",
    "ssh_command",
    "data_backup",
    "system_status",
    "file_inbox", "voice_memo_inbox",
})


def is_admin_only_automation_action(automation_type: str | None, action: str | None) -> bool:
    return (automation_type or "llm") == "action" and (action or "") in ADMIN_ONLY_AUTOMATION_ACTIONS


def owner_has_admin_automation_privileges(owner: str | None) -> bool:
    try:
        from core.deps import _auth_disabled
        if _auth_disabled():
            return True
    except Exception:
        pass

    if owner:
        try:
            from core.middleware import INTERNAL_TOOL_USER
            if owner == INTERNAL_TOOL_USER:
                return True
        except Exception:
            pass

    try:
        try:
            from core.auth import shared_auth
        except ImportError:
            from core.auth import AuthManager as shared_auth
        auth = shared_auth()
        if not auth.is_configured:
            return True
        if not owner:
            return False
        return bool(auth.is_admin(owner))
    except Exception:
        pass

    if not owner:
        return False

    return False


def owner_privilege(owner: str | None, key: str) -> bool:
    """request-free require_privilege for background work.

    Unreadable auth = False: fail closed.
    """
    try:
        from core.deps import _auth_disabled
        if _auth_disabled():
            return True
    except Exception:
        pass
    try:
        from core.middleware import INTERNAL_TOOL_USER
        if owner and owner == INTERNAL_TOOL_USER:
            return True
    except Exception:
        pass
    try:
        try:
            from core.auth import shared_auth
        except ImportError:
            from core.auth import AuthManager as shared_auth
        auth = shared_auth()
        if not auth.is_configured or not owner:
            return True
        privs = auth.get_privileges(owner) or {}
    except Exception:
        import logging
        logging.getLogger(__name__).warning("privileges of %s not read; %s refused", owner, key)
        return False
    return bool(privs.get(key, True)) if isinstance(privs, dict) else False
