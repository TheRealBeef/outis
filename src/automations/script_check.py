"""Script change-check for automations.

Review bound to sha256(lang + script); any edit needs new review.
Run narrows authority to one exact-input grant, never widens.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, Optional

from src.constants import AUTOMATION_MONITOR_SCRIPT_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)

PASSED = ("pass", "user")
SHELL_FAMILY_HINT = ("Pick the Shell (sandbox) tool family for this automation so it may run "
                     "a python / bash check script.")


class ScriptCheckRefused(ValueError):
    """Script unsavable: blocked pattern, reviewer block, no grant."""


def script_hash(lang: str, script: str) -> str:
    return hashlib.sha256(f"{lang}\x00{script}".encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")


def review_of(automation) -> dict:
    try:
        data = json.loads(getattr(automation, "monitor_review", None) or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def current_review(automation, cfg: dict | None) -> dict:
    """Stored review if for this exact script, else {}."""
    review = review_of(automation)
    if not cfg or cfg.get("kind") != "script":
        return {}
    if review.get("hash") != script_hash(cfg["lang"], cfg["script"]):
        return {}
    return review


def public_review(automation, cfg: dict | None) -> Optional[dict]:
    """Panel view: no script text, no reviewer raw."""
    if not cfg or cfg.get("kind") != "script":
        return None
    review = current_review(automation, cfg)
    if not review:
        return {"verdict": "pending", "reason": "Not reviewed yet; save the automation to review it."}
    return {"verdict": review.get("verdict"), "reason": review.get("reason") or "",
            "by": review.get("by") or "", "at": review.get("at") or "",
            "hash": review.get("hash")}


def prompt_by_agent(automation) -> bool:
    """Assistant-written prompt."""
    return str(getattr(automation, "created_via", None) or "").lower() == "agent"


def review_passes(review: dict) -> bool:
    """Reviewer pass counts only in auto-review."""
    verdict = (review or {}).get("verdict")
    if verdict == "user":
        return True
    if verdict != "pass":
        return False
    from src.trust.approvals.reviewer import approval_mode
    return approval_mode() == "auto_review"


def _tool_policy_and_disabled():
    try:
        from src.settings.store import get_setting
        disabled = set(get_setting("disabled_tools", []) or [])
    except Exception:
        disabled = set()
    return disabled


def _sealed_authority(automation, *, session_id: str):
    from src.tools.runtime.authority import restore_automation_authority
    return restore_automation_authority(getattr(automation, "request_authority_json", None), automation.prompt,
                                  getattr(automation, "automation_type", "llm") or "llm", getattr(automation, "action", None),
                                  owner=automation.owner, session_id=session_id, quiet=True)


def _language_grant(authority, lang: str):
    """Sealed grant for ``lang`` outside review tier and not disabled, else None."""
    from src.tools.runtime.authority import ExactOperation
    from src.tools.turn_contract import canonical_tool
    tool = canonical_tool(lang)
    if tool in {canonical_tool(r) for r in authority.review_tools if ":" not in r and "@" not in r}:
        return None
    restricted = authority.restrict(None, _tool_policy_and_disabled())
    probe = ExactOperation.normalize(lang, "true" if lang == "bash" else "pass")
    if restricted.restricted(probe):
        return None
    return next((g for g in authority.grants if g.tool == tool), None)


def check_grant(automation, lang: str) -> None:
    authority = _sealed_authority(automation, session_id="automation-check-save")
    if _language_grant(authority, lang) is None:
        raise ScriptCheckRefused(SHELL_FAMILY_HINT)


async def _reviewer_verdict(automation, cfg: dict, *, agent_authored: bool) -> tuple[str, str]:
    """Reviewer verdict: ("run" | "ask" | "block" | "fix", reason)."""
    from src.trust.approvals import reviewer as ar
    try:
        from src.models.task_endpoint import resolve_task_candidates
        candidates = resolve_task_candidates(owner=automation.owner or None)
    except Exception:
        candidates = []
    if not candidates:
        return "ask", "No model is configured for the reviewer; approve the script yourself."
    url, model, headers = candidates[0]
    try:
        url, model, headers, timeout = ar.reviewer_target(url, model, headers, owner=automation.owner or None)
    except Exception as exc:
        logger.warning("check script reviewer target failed: %s", exc)
        return "ask", "The reviewer could not be reached; approve the script yourself."
    by_agent = agent_authored or prompt_by_agent(automation)
    who = "the assistant (an agent tool call)" if agent_authored else "the user in the Automations form"
    messages = [{"role": "user", "metadata": {"automation_prompt": True, "by_agent": by_agent},
                 "content": (
        f"Automation \"{getattr(automation, 'name', '') or ''}\". Its prompt:\n{automation.prompt or ''}\n\n"
        "The automation uses the script below as its change check: it runs unattended before every run "
        "of the automation, and its output is compared with the previous run's output; the model runs "
        "only when the output changed.")}]
    trace: dict = {}
    result = await ar.review(cfg["lang"], cfg["script"], messages, url, model, headers,
                             held_reason=f"Change-check script saved by {who}; it will run unattended.",
                             timeout=timeout, context=f"Saved by: {who}.", trace=trace)
    action, why = ar.decide(result, agent_automation=by_agent)
    try:
        ar.record({"tool": cfg["lang"], "content": cfg["script"][:2000], "action": action, "reason": why,
                   "automation_id": getattr(automation, "id", None), "trace": trace}, source="automation check")
    except Exception:
        logger.debug("check script review not logged", exc_info=True)
    return action, why


async def review_for_save(automation, cfg: dict | None, *, agent_authored: bool) -> Optional[str]:
    """Review JSON to store; None if not script check. Raises ScriptCheckRefused."""
    if not cfg or cfg.get("kind") != "script":
        return None
    kept = current_review(automation, cfg)
    from src.trust.approvals.reviewer import approval_mode, blocked_pattern
    pattern = blocked_pattern(cfg["lang"], cfg["script"])
    if pattern:
        raise ScriptCheckRefused(f"The check script matches a blocked rule ({pattern}).")
    check_grant(automation, cfg["lang"])
    if kept.get("verdict") == "pending" or review_passes(kept):
        return json.dumps(kept)
    if kept.get("verdict") == "pass" and approval_mode() != "auto_review":
        kept = dict(kept, verdict="pending", by="",
                    reason="Approval mode is manual: approve the script to use it.")
        return json.dumps(kept)
    review = {"hash": script_hash(cfg["lang"], cfg["script"]), "lang": cfg["lang"], "at": _now()}
    if approval_mode() != "auto_review":
        review.update(verdict="pending", by="", reason="Approval mode is manual: approve the script to use it.")
        return json.dumps(review)
    action, why = await _reviewer_verdict(automation, cfg, agent_authored=agent_authored)
    if action == "block":
        raise ScriptCheckRefused(f"The approval reviewer blocked the check script: {why}")
    if action == "run":
        review.update(verdict="pass", by="reviewer", reason="")
    else:
        review.update(verdict="pending", by="reviewer", reason=why or "The reviewer asked for your approval.")
    return json.dumps(review)


def approve(automation, script_digest: str) -> str:
    """Owner approval; digest must match shown one."""
    from src.automations.monitor import config_of
    from src.trust.approvals.reviewer import blocked_pattern
    cfg = config_of(automation)
    if not cfg or cfg.get("kind") != "script":
        raise ScriptCheckRefused("This automation has no check script.")
    digest = script_hash(cfg["lang"], cfg["script"])
    if not script_digest or script_digest != digest:
        raise ScriptCheckRefused("The script changed since it was shown; reload and review it again.")
    pattern = blocked_pattern(cfg["lang"], cfg["script"])
    if pattern:
        raise ScriptCheckRefused(f"The check script matches a blocked rule ({pattern}).")
    check_grant(automation, cfg["lang"])
    return json.dumps({"hash": digest, "lang": cfg["lang"], "verdict": "user", "by": "user",
                       "reason": "", "at": _now()})


async def run(automation, cfg: dict, *, allow_empty: bool = False):
    """Run reviewed script once -> CheckResult. Raises ChangeCheckFailed.

    allow_empty = empty output valid.
    """
    from src.automations.monitor import ChangeCheckFailed, result_of
    from src.tools.runtime.authority import ExactOperation, OperationGrant, bind_request_authority
    from src.tools.runtime.journal import ActionJournal, bind_journal
    from src.trust.approvals.reviewer import blocked_pattern
    from src.trust.capabilities import ToolRunSecurityContext
    from src.tools.execution import ToolBlock, execute_tool_block
    from src.tools.impl.delegate import child_contract
    from src.tools.turn_contract import bind_turn_contract

    lang, script = cfg["lang"], cfg["script"]
    review = current_review(automation, cfg)
    if not review:
        raise ChangeCheckFailed("The check script changed since it was reviewed; save the automation "
                                "again to review it.")
    if not review_passes(review):
        raise ChangeCheckFailed("The check script waits for your approval (Automations panel).")
    if blocked_pattern(lang, script):
        raise ChangeCheckFailed("The check script matches a blocked rule.")
    session_id = f"automation-check-{getattr(automation, 'id', '')}"
    sealed = _sealed_authority(automation, session_id=session_id)
    grant = _language_grant(sealed, lang)
    if grant is None:
        raise ChangeCheckFailed(SHELL_FAMILY_HINT)
    operation = ExactOperation.normalize(lang, script)
    exact = grant.intersect(OperationGrant(grant.tool, inputs=frozenset({operation.input})))
    authority = replace(sealed, grants=(exact,), review_tools=frozenset())
    contract, kept, _dropped = child_contract([lang])
    if contract is None or lang not in kept:
        raise ChangeCheckFailed(f"The {lang} tool is not available.")
    security = ToolRunSecurityContext(
        review_source="automation check", owner=automation.owner or "", session_id=session_id,
        reviewer_approved={(lang, script.strip())},
        user_approved={(lang, script.strip())} if review.get("verdict") == "user" else set())
    journal = ActionJournal(workspace=authority.workspace)

    async def call():
        with bind_request_authority(authority), bind_turn_contract(contract), bind_journal(journal):
            return await execute_tool_block(
                ToolBlock(lang, script), session_id=session_id, owner=automation.owner or "",
                disabled_tools=_tool_policy_and_disabled(), workspace=authority.workspace or None,
                security_context=security, request_authority=authority)

    try:
        description, result = await asyncio.wait_for(call(), AUTOMATION_MONITOR_SCRIPT_TIMEOUT_SECONDS)
    except asyncio.TimeoutError as exc:
        raise ChangeCheckFailed(f"The check script ran longer than {AUTOMATION_MONITOR_SCRIPT_TIMEOUT_SECONDS}s.") from exc
    result = result if isinstance(result, dict) else {}
    if result.get("blocked") or "BLOCKED" in str(description or ""):
        logger.info("check script refused for automation %s: %s", getattr(automation, "id", ""),
                    str(result.get("error") or "")[:300])
        raise ChangeCheckFailed("The check script was refused by the tool gate.")
    if result.get("exit_code") not in (0, None):
        logger.info("check script failed for automation %s (exit %s)", getattr(automation, "id", ""), result.get("exit_code"))
        raise ChangeCheckFailed(f"The check script failed (exit {result.get('exit_code')}); "
                                "open the automation and use Check now to see its output.")
    output = str(result.get("output") or result.get("response") or "")
    if not output.strip() and not allow_empty:
        raise ChangeCheckFailed("The check script printed nothing.")
    return result_of(output), journal.to_list()
