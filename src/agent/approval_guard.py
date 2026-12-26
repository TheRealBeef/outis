"""Approval -> action. A turn that follows an approval must do the step or name a blocker.

Approval is read from structured state only (never the user's words): the approved plan continuing (a plan
loop hop, or an approved plan with nothing done yet) or an ask_user answer whose chosen option the agent marked
``act``. Guards, each once per turn: a blocking ask_user / a propose_plan before any change is answered with a
nudge instead of a card; a final answer with no change gets one nudge round; ``APPROVAL_IDLE_READS_MAX``
read-only calls with no change get one nudge to act or report the blocker.

"""
from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

QUESTION_TOOLS = frozenset({"ask_user", "propose_plan"})
from src.constants import ANSWER_STAYS, SHELL_TOOLS  # noqa: E402


def _last_user_meta(messages) -> dict:
    for m in reversed(messages or []):
        get = m.get if isinstance(m, dict) else (lambda k, d=None, _m=m: getattr(_m, k, d))
        if get("role") == "user":
            meta = get("metadata") or {}
            return meta if isinstance(meta, dict) else {}
    return {}


def detect(*, session_id: Optional[str], owner: Any, messages, interactive: bool,
           review_source: Any = None, plan_mode: bool = False) -> Optional[dict]:
    """``{kind, what}`` when this turn follows an approval, else None (never a Plan-mode turn: it cannot act)."""
    if not session_id or not interactive or review_source == "lookout" or plan_mode:
        return None
    try:
        from src.agent import autonomy
        cont = autonomy.CONTINUATION.get() or {}
    except Exception:
        cont = {}
    origin = str(cont.get("origin") or "")
    if origin == "verify":
        return None
    plan = None
    try:
        from src.plans import store
        plan = store.active_plan(owner, session_id)
    except Exception:
        logger.debug("approval guard: plan not read", exc_info=True)
    plan = plan if plan and plan.get("kind") == "plan" and plan.get("status") == "approved" else None
    if origin == "plan" and plan:
        return {"kind": "plan", "what": f'the approved plan "{plan["title"][:80]}" continues'}
    if plan and not any(s.get("done") or s.get("result") for s in plan.get("steps") or []):
        return {"kind": "plan", "what": f'the user approved the plan "{plan["title"][:80]}" (nothing done yet)'}
    if _last_user_meta(messages).get("question_act"):
        return {"kind": "answer", "what": "the user chose an option of your question that means go ahead"}
    return None


def is_read_call(tool: str, content: Any) -> bool:
    """A call that only reads (no change anywhere)."""
    from src.agent.chat_evidence import NOT_EVIDENCE
    if not tool or tool in NOT_EVIDENCE:
        return False
    if tool == "inspect_media":
        return True
    if tool in SHELL_TOOLS:
        try:
            from src.trust.approvals.reviewer import read_only_shell
            return bool(read_only_shell(tool, content))
        except Exception:
            return False
    try:
        from src.trust.capabilities import ToolEffect, capabilities_for_action
        caps = capabilities_for_action(tool, content)
        reads = {ToolEffect.READ_PUBLIC, ToolEffect.READ_WORKSPACE, ToolEffect.READ_PRIVATE,
                 ToolEffect.BROKERED_NETWORK_READ}
        return bool(caps.known and caps.effects and not (set(caps.effects) - reads))
    except Exception:
        return False


def note_call(st, tool: str, content: Any, result: dict, *, read_only: bool) -> None:
    """Count the call for the guards: a successful non-read call = acted."""
    from src.agent.chat_evidence import NOT_EVIDENCE
    if not getattr(st, "_approval", None) or tool in NOT_EVIDENCE:
        return
    ok = isinstance(result, dict) and result.get("exit_code") in (None, 0) and not result.get("error")
    if not ok:
        return
    if read_only:
        st._approval_reads = int(getattr(st, "_approval_reads", 0) or 0) + 1
    else:
        st._approval_acted = True


def hold_call(st, tool: str, content: Any) -> Optional[dict]:
    """Result replacing a blocking ask_user / propose_plan right after an approval with nothing done (once)."""
    ap = getattr(st, "_approval", None)
    if (not ap or tool not in QUESTION_TOOLS or getattr(st, "_approval_acted", False)
            or getattr(st, "_approval_nudged", False)):
        return None
    if tool == "ask_user":
        try:
            from src.tools.utils import tool_args
            args = tool_args(content, text_key="question")
        except Exception:
            args = {}
        if isinstance(args, dict) and str(args.get("blocking")).strip().lower() in ("false", "0", "no"):
            return None
    st._approval_nudged = True
    what = "ask the user" if tool == "ask_user" else "propose another plan"
    text = (f"Not sent: {ap['what']}, and nothing has been done since. Do the step now. Only if a concrete blocker "
            f"stops you (a missing input, a failed tool, a choice only the user can make), {what} again, naming "
            "that blocker in it.")
    return {"error": text, "exit_code": 1, "policy": "approval_act_first"}


def answer_note(st) -> str:
    """One nudge when the turn would end without a change after an approval ("" = none)."""
    ap = getattr(st, "_approval", None)
    if (not ap or getattr(st, "_approval_acted", False) or getattr(st, "_approval_nudged", False)
            or getattr(st, "_force_answer", False) or getattr(st, "_awaiting_user", False)
            or getattr(st, "guide_only", False) or getattr(st, "_round_finish_reason", "") == "length"):
        return ""
    st._approval_nudged = True
    return (f"{ap['what'][:1].upper() + ap['what'][1:]}, and this turn changed nothing yet. Do the step now "
            "(the call that makes the approved change). If you cannot, your answer names the concrete "
            "blocker (what failed or what is missing) in one or two sentences; no new questions or re-proposals "
            "unless the blocker needs the user. " + ANSWER_STAYS)


def breaker_note(st) -> str:
    """After ``APPROVAL_IDLE_READS_MAX`` read-only calls with no change since an approval: one nudge."""
    from src.constants import APPROVAL_IDLE_READS_MAX
    ap = getattr(st, "_approval", None)
    if (not ap or getattr(st, "_approval_acted", False) or getattr(st, "_approval_breaker_sent", False)
            or int(getattr(st, "_approval_reads", 0) or 0) < APPROVAL_IDLE_READS_MAX):
        return ""
    st._approval_breaker_sent = True
    return (f"{st._approval_reads} read-only calls since the approval ({ap['what']}) and no change yet. "
            "Stop investigating: make the change now, or end the turn naming the concrete blocker.")


def init(st) -> None:
    """Turn setup."""
    st._approval_acted = False
    st._approval_nudged = False
    st._approval_reads = 0
    st._approval_breaker_sent = False
    try:
        st._approval = detect(session_id=st.session_id, owner=st.owner, messages=st.messages,
                              interactive=bool(getattr(st, "_interactive_chat_turn", False)),
                              review_source=getattr(st, "review_source", None),
                              plan_mode=bool(getattr(st, "plan_mode", False)))
    except Exception:
        logger.debug("approval guard not set up", exc_info=True)
        st._approval = None
