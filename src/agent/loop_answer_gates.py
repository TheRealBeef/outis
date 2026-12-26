"""answer-round gates before the answer ships (one round each, once per turn).

Order: approval guard (src/agent/approval_guard.py), acceptance check (src/plans/acceptance.py: open points or
reopened ticks), claim check (the Server check heuristic of src/agent/completion.py, a hint: one round,
never more). The answer shown stays (`keep_answer`): the model gets it as its own message and adds only what is new
or different. The claim round is held like Lookout's closing round: it shows nothing unless a sentence needs a
correction, so a wrong guess of the heuristic costs no visible change.
"""
from __future__ import annotations

import json
import logging

from core.sse import format_sse
from src.trust.prompt_security import LOOKOUT_FOLLOWUP_MARK, LOOKOUT_NOOP_TOKEN

logger = logging.getLogger("src.agent.loop")

CLAIMS_CHECK = ("Server check (a wording heuristic over your answer; it can be wrong): no tool result in this "
                "turn backs these sentences: {items}. The user already sees your answer above. Back them with a tool "
                "call now, or, only if one of them is wrong or not verified, reply " + LOOKOUT_FOLLOWUP_MARK
                + " then 1-3 sentences that say so (shown under your answer). When they hold, or are no claim about "
                "this turn's work (a plan, a quote, an instruction), reply exactly " + LOOKOUT_NOOP_TOKEN
                + ". Any other reply is discarded.")


def answer_shown(st) -> bool:
    """A chat turn whose answer the user has read: nothing after it may reword, swap or drop it. Decided from the
    rounds (text without a call), never from the wording."""
    from src.agent.loop_common import _visible_response_text
    if not getattr(st, "_interactive_chat_turn", False):
        return False
    return bool(getattr(st, "_answer_kept", False)
                or (not getattr(st, "tool_blocks", None)
                    and _visible_response_text(str(getattr(st, "cleaned_round", "") or "")).strip()))


def link_line(st, line: str) -> str:
    """The delta frame of a link shown under a tool; saved with the round, so the reloaded chat has it too."""
    st.full_response = (st.full_response.rstrip() + line).strip()
    if st.round_texts:
        st.round_texts[-1] = (str(st.round_texts[-1] or "").rstrip() + line).strip()
    return format_sse({"delta": line})


def stand_in_below(st, frame: str):
    """Every frame of a turn passes here. A ``final_response`` takes the whole turn over; in a chat turn that has
    shown text, its reply goes below that text instead, as a part of its own. Yields frames."""
    if '"final_response"' not in frame or not getattr(st, "_interactive_chat_turn", False):
        yield frame
        return
    from src.agent.loop_common import _visible_response_text
    data = json.loads(frame[len("data: "):])
    text = str(data.get("content") or "").strip()
    if data.get("type") != "final_response" or str(
            data.get("fallback") or "").startswith("unattended") or not any(
            shown and shown not in text
            for shown in (_visible_response_text(str(t or "")).strip() for t in st.round_texts or [])):
        yield frame
        return
    if text and text != getattr(st, "_stand_in", ""):
        st._stand_in = text
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        yield format_sse({"delta": text, "round": st.round_num + 1})


def keep_answer(st) -> None:
    """The answer round just written stays shown, saved and in the next request; the turn goes on below it."""
    from src.agent.loop_common import _visible_response_text
    text = str(st.cleaned_round or "")
    if text.strip():
        st._answer_kept = True
        st.messages.append({"role": "assistant", "content": _visible_response_text(text) or text})
        st.full_response = str(st.full_response or "").rstrip() + "\n\n"


def reject_round(st, text: str = "") -> None:
    """A nudge found the round's answer wanting. In a chat it stays shown (the better one follows); an unattended
    run delivers the text of the whole turn, so there it is dropped."""
    from src.agent.loop_calendar import _drop_rejected_round_response
    if getattr(st, "_interactive_chat_turn", False):
        st._answer_kept = st._answer_kept or bool(str(st.cleaned_round or "").strip())
        st.full_response = str(st.full_response or "").rstrip() + "\n\n"
        return
    for rows in (st.round_texts, st.round_models, st.round_endpoint_ids, st.round_endpoint_labels):
        if rows:
            rows.pop()
    st.full_response = _drop_rejected_round_response(st.full_response, text or st.cleaned_round)


def _continue(st, note: str, stage: str):
    keep_answer(st)
    # Its own user-side note row, never folded into the last tool row the request before already ended with
    # (strict role order hosts): the next request extends that one byte for byte
    from src.models.llm.messages import LATE_SYSTEM_NOTE_PREFIX
    st.messages.append({"role": "user", "content": LATE_SYSTEM_NOTE_PREFIX + note, "_harness_control": True})
    yield format_sse({"type": "agent_step", "stage": stage, "round": st.round_num + 1})


def _skip(st) -> bool:
    return bool(getattr(st, "_force_answer", False) or getattr(st, "_awaiting_user", False)
                or getattr(st, "guide_only", False) or getattr(st, "_round_finish_reason", "") == "length"
                or getattr(st, "review_source", None) == "lookout" or not getattr(st, "_interactive_chat_turn", False)
                or not getattr(st, "session_id", None))


def _check_turn() -> bool:
    try:
        from src.agent import autonomy
        return (autonomy.CONTINUATION.get() or {}).get("origin") == "verify"
    except Exception:
        return False


def acceptance_note(st) -> str:
    """Open / reopened acceptance points after a working turn ("" = none). Marks reopened points told."""
    if getattr(st, "_accept_gate_sent", False) or _skip(st) or getattr(st, "plan_mode", False) or _check_turn():
        return ""
    from src.agent.loop_plan import _did_work
    from src.plans import acceptance
    try:
        note, plan = acceptance.gate_note(st.owner, st.session_id)
    except Exception:
        logger.debug("acceptance gate not read", exc_info=True)
        return ""
    told = acceptance.untold(plan)
    if not note or not (_did_work(st.tool_events) or told):
        return ""
    if not told:
        from src.agent.loop_plan import _continues
        if _continues(st.session_id, st.owner):
            return ""
    st._accept_gate_sent = True
    if told:
        acceptance.mark_told(st.owner, plan["id"])
    return note


def claims_note(st) -> str:
    """The Server check's unbacked statements as one held check round ("" = none)."""
    if getattr(st, "_claims_check_sent", False) or _skip(st) or not str(st.cleaned_round or "").strip():
        return ""
    try:
        from src.agent.completion import _ledger, _supported_prose_detail
        from src.tools.runtime.journal import current_journal
        from src.tools.runtime.server_check import SENTENCE_CHARS, clip
        journal = current_journal()
        if journal is None:
            return ""
        ledger = _ledger(journal, st._completion_requirements)
        _prose, _why, rows = _supported_prose_detail(st.cleaned_round, ledger, ledger.evaluate())
    except Exception:
        logger.debug("claim check not run", exc_info=True)
        return ""
    if not rows:
        return ""
    st._claims_check_sent = True
    items = "; ".join("“" + clip(r.get("statement", ""), SENTENCE_CHARS) + "”" for r in rows[:6])
    return CLAIMS_CHECK.format(items=items)


def run(st):
    """Yields frames; sets ``st.flow`` CONTINUE when a gate sent the model another round."""
    from src.agent import approval_guard
    from src.agent.loop_turn_state import CONTINUE
    for stage, note_fn in (("approval_guard", approval_guard.answer_note), ("acceptance_check", acceptance_note),
                           ("claims_check", claims_note)):
        note = note_fn(st)
        if note:
            logger.info("[agent] %s round %s", stage, st.round_num + 1)
            yield from _continue(st, note, stage)
            if stage == "claims_check":
                st._held_round = st.round_num + 1
                st._before_held = st.full_response
            st.flow = CONTINUE
            return
