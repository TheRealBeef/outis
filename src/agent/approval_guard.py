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
        from src.mcp_host.policy import trusted_read
        if trusted_read(tool):
            return True
        from src.trust.capabilities import ToolEffect, capabilities_for_action
        caps = capabilities_for_action(tool, content)
        reads = {ToolEffect.READ_PUBLIC, ToolEffect.READ_WORKSPACE, ToolEffect.READ_PRIVATE,
                 ToolEffect.BROKERED_NETWORK_READ}
        return bool(caps.known and caps.effects and not (set(caps.effects) - reads))
    except Exception:
        return False


def _ticked_work(st, result: dict) -> bool:
    """The tick is this turn's work: it judges a helper's report, follows this turn's reading, or closes the plan."""
    from src.agent import subagents
    card = (result.get("plan_update") or {}).get("plan_card") or {}
    done = [bool(s.get("done")) for s in card.get("steps") or []]
    if any(done) and (all(done) or int(getattr(st, "_approval_reads", 0) or 0) > 0):
        return True
    sid = str(getattr(st, "session_id", "") or "")
    if not sid or not card.get("id"):
        return False
    ended = subagents.step_helpers(sid, card["id"], statuses=subagents.TERMINAL)
    return any(s.get("done") and n in ended for n, s in enumerate(card.get("steps") or [], 1))


def note_call(st, tool: str, content: Any, result: dict, *, read_only: bool) -> None:
    """Count the call for the guards: a successful non-read call = acted."""
    from src.agent.chat_evidence import NOT_EVIDENCE
    if not getattr(st, "_approval", None):
        return
    ok = isinstance(result, dict) and result.get("exit_code") in (None, 0) and not result.get("error")
    if not ok:
        return
    if tool == "update_steps" and _ticked_work(st, result):
        st._approval_acted = True
    if tool in NOT_EVIDENCE:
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


def _helpers_work(st) -> bool:
    """The chat's helpers are doing the approved work."""
    from src.agent import subagents
    sid = str(getattr(st, "session_id", "") or "")
    return bool(sid) and any(h["status"] in subagents.WORKING for h in subagents.list_for_chat(sid, live_only=True))


def _reported_step(st) -> Optional[tuple]:
    """(step, helper number, helper id) of an open plan step whose helper ended: its report waits to be judged. One not
    nudged about yet comes first."""
    from src.agent import subagents
    from src.plans import store
    sid = str(getattr(st, "session_id", "") or "")
    plan = store.active_plan(getattr(st, "owner", None), sid) if sid else None
    if not plan:
        return None
    ended = subagents.step_helpers(sid, plan.get("id"), statuses=subagents.TERMINAL)
    waits = [(n, ended[n]["number"], ended[n]["id"]) for n, s in enumerate(plan.get("steps") or [], 1)
             if not s.get("done") and n in ended]
    return min(waits, key=lambda w: w[2] in _JUDGED, default=None)


_JUDGED: dict = {}  # helpers whose report was nudged about once


def _first_nudge(step: tuple) -> bool:
    """The report was not nudged about yet (noted now)."""
    if step[2] in _JUDGED:
        return False
    if len(_JUDGED) > 1000:
        _JUDGED.clear()
    _JUDGED[step[2]] = True
    return True


def _judge_text(step: tuple) -> str:
    return (f"Helper #{step[1]} reported on step {step[0]}, still open: check the report, then tick the step with its "
            "result (update_steps), or say what is missing (delegate_task action=continue, or do it yourself).")


def answer_note(st) -> str:
    """One nudge when the turn would end without a change after an approval ("" = none)."""
    ap = getattr(st, "_approval", None)
    if (not ap or getattr(st, "_approval_acted", False) or getattr(st, "_approval_nudged", False)
            or getattr(st, "_force_answer", False) or getattr(st, "_awaiting_user", False)
            or getattr(st, "guide_only", False) or getattr(st, "_round_finish_reason", "") == "length"
            or _helpers_work(st)):
        return ""
    st._approval_nudged = True
    reported = _reported_step(st)
    if reported:
        return _judge_text(reported) + " " + ANSWER_STAYS if _first_nudge(reported) else ""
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
    reported = _reported_step(st)
    if reported and _first_nudge(reported):
        return f"{st._approval_reads} read-only calls so far. " + _judge_text(reported)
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
