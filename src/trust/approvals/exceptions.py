"""What still asks after chat tool grant."""
from __future__ import annotations

from typing import Any, Optional


def always_ask(run_security: Any, tool_name: Any, content: Any):
    """ToolGateDecision no bypass lifts, or None."""
    from src.trust.keyvault.store import gate_decision as vault_gate
    decision = vault_gate(run_security, tool_name, content)
    if decision is not None:
        return decision
    if tool_name == "install_packages":
        from src.sandbox.python_packages import approval_reason
        held = approval_reason(content, getattr(run_security, "owner", None))
        if held is not None:
            from src.trust.capabilities import ToolGateDecision
            refused, reason, reviewable = held
            if not refused and (tool_name, str(content or "").strip()) in (
                    getattr(run_security, "reviewer_approved", None) or ()):
                return None
            return ToolGateDecision(False, reason, refused=refused, package_review=reviewable and not refused)
    from src.mcp_host.policy import ask_decision as _mcp_ask
    mcp_decision = _mcp_ask(run_security, tool_name, content)
    if mcp_decision is not None:
        return mcp_decision
    if tool_name == "entity_facts":
        try:
            from src.entities.facts import user_move_reason
            reason = user_move_reason(getattr(run_security, "owner", None), content)
        except Exception:
            reason = ""
        if reason:
            if (tool_name, str(content or "").strip()) in (getattr(run_security, "user_approved", None) or ()):
                return None
            from src.trust.capabilities import ToolGateDecision
            return ToolGateDecision(False, reason)
    return None


async def prefetch_hold_details(tool_name: Any, content: Any, owner: Any = None) -> None:
    """Facts an ``always_ask`` card shows, fetched before the gate (install_packages: PyPI)."""
    if tool_name == "install_packages":
        from src.sandbox.python_packages import prefetch_details
        await prefetch_details(tool_name, content, owner)


def approval_persists(run_security: Any, tool_name: Any, content: Any) -> bool:
    """May approval persist for chat? Never outside-sandbox, Vault, a broken rule, always_ask."""
    try:
        from src.sandbox.outside_run import split_run_scope
        if split_run_scope(tool_name, content)[0] is not None:
            return False
        from src.trust.keyvault.store import secrets_of
        if secrets_of(tool_name, content) is not None or tool_name == "manage_vault":
            return False
        from src.trust.approvals.reviewer import broken_user_rule
        if broken_user_rule(run_security, tool_name, content) is not None:
            return False  # Allowing a call that breaks a rule allows that call only
        return always_ask(run_security, tool_name, content) is None
    except Exception:
        return False


def granted_review_reason(tool_name: Any, content: Any, *, owner: Any = None,
                          session_id: Any = None) -> Optional[str]:
    """Why granted call still goes to reviewer (None = runs)."""
    from src.trust.capabilities import ToolEffect, capabilities_for_action, outside_url_review_reason
    effects = capabilities_for_action(tool_name, content).effects
    if ToolEffect.DESTRUCTIVE in effects:
        return "destructive action (the reviewer checks it although you allowed the tool)"
    from src.trust.approvals.reviewer import read_only_shell, sandbox_archive_command, script_review_reason
    read_only = read_only_shell(tool_name, content)
    if ToolEffect.EXECUTE_CODE in effects and not (read_only or sandbox_archive_command(tool_name, content)):
        return "runs code (the reviewer checks it although you allowed the tool)"
    reason = None if read_only else script_review_reason(tool_name, content)
    if reason:
        return reason
    if tool_name == "save_automation":
        from src.tools.impl.system import automation_call_hold_reason
        reason = automation_call_hold_reason(content, owner=owner, session_id=session_id or None)
        if reason:
            return reason
    return outside_url_review_reason(tool_name, content)
