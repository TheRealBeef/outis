"""Loop guards in a helper: it reports to the main agent, so a stall first points it to the work that is left; a second
one ends it, reported as not finished."""
from __future__ import annotations

from typing import Optional

from core.sse import format_sse

NUDGE = ("You are going in circles: {why}. Go on with what is left of your task in another way (another tool or source, a "
         "smaller part), or ask the main agent with ask_main. Nothing left: send your report.")
FINISH = ("Tools are closed now: {why}, also after the hint. Write your report for the main agent: what is done, with its "
          "evidence; what is not done and what stopped you. It gets marked as not finished.")
CLOSED = "Tools are closed for the rest of this run: tool calls will not run. Send your report now."
STOPPED = "it went in circles"


def in_helper() -> bool:
    from src.agent import subagents
    return subagents.current_helper() is not None


def stalled(st, why: str) -> Optional[str]:
    """None: no helper, the caller's own guard applies. Else the event to send; ``st.messages`` has the note and,
    the second time, tools are closed."""
    if not in_helper():
        return None
    final = bool(getattr(st, "_helper_nudged", False))
    st._helper_nudged = True
    if final:
        st._force_answer = True
        st._loop_breaker_force_answer_used = st._tools_closed_note_sent = True
    st._stuck_rounds = st._blocked_status_rounds = st._read_only_inspection_rounds = 0
    st._unchanged_tool_result_rounds = st._failed_tool_rounds = st._repeated_failed_rounds = 0
    st._failed_round_streak = st._failed_round_count = 0
    st._runaway = None
    st._call_freq.clear()
    st._web_fetch_pagination_counts.clear()
    st.messages.append({"role": "system", "content": (FINISH if final else NUDGE).format(why=why)})
    return format_sse({"type": "loop_breaker_triggered", "reason": "helper_stall", "final": final, "detail": why,
                       "message": STOPPED if final else "It repeats itself; pointed to the work that is left.",
                       "round": st.round_num})
