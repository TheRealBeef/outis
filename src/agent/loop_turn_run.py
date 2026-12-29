"""Agent turn skeleton: setup phases, the round loop, finish phases (state in ``TurnState``)."""

import contextlib
from itertools import count
from src.agent import helper_work
from src.agent.loop_turn_answer import answer_round
from src.agent.loop_turn_approval import approval_record_result, approval_run_call
from src.agent.loop_turn_checks import round_artifact_checks, round_artifact_followthrough, round_loop_guards
from src.agent.loop_turn_finish import (
    finish_metrics, finish_terminal_summary, finish_unattended, finish_web_email,
)
from src.agent.loop_turn_followup import (
    after_tools_followup, after_tools_nudges, after_tools_stall_guards, after_tools_terminal,
)
from src.agent.loop_turn_reply import (
    force_answer_round, recover_malformed_calls, route_special_calls, settle_round_text,
)
from src.agent.loop_turn_request import round_offer_tools, round_request_closures, round_start
from src.agent.loop_turn_setup import (
    setup_denials_and_intent, setup_tool_floor, setup_tool_routing, setup_trim_closure, setup_turn_intent,
)
from src.agent.loop_turn_setup_routes import (
    setup_history_and_counters, setup_request_state_closure, setup_round_flags,
)
from src.agent.loop_turn_state import BREAK, CONTINUE
from src.agent.loop_turn_stream import consume_model_stream, resolve_round_tool_blocks
from src.agent.loop_turn_tools import run_tool_blocks
from src.tools.impl import MAX_AGENT_ROUNDS


def _rounds(st):
    """Round numbers 1.. up to ``st._round_limit``, read each round (a failed plan check lifts it)."""
    for n in count(1):
        if st._round_limit is not None and n > st._round_limit:
            return
        yield n


def resume_saved_messages(st):
    """A helper goes on from its saved messages: the prompt just built is replaced by the one it sent before."""
    st.messages = list(st.resume_messages)
    task = next((m for m in st.messages if (m.get("metadata") or {}).get("delegated_task")), None)
    st._last_user_full = str(task.get("content") or "") if task else ""  # its request is already in there
    st._initial_route_source_messages = st.messages
    st._initial_route_request_messages = st._trim_route_request_messages(st.endpoint_url, st.model, st.messages)
    st._last_route_request_messages = st._initial_route_request_messages
    st._route_state["compaction_state"] = {}
    st.run_security.observe_messages(st.messages)


async def run_turn(st):
    """One agent turn: setup, model/tool rounds, finish. Yields SSE frames."""
    async with contextlib.aclosing(setup_denials_and_intent(st)) as _phase:
        async for _frame in _phase:
            yield _frame
    setup_turn_intent(st)

    setup_tool_routing(st)

    setup_tool_floor(st)

    setup_trim_closure(st)

    setup_request_state_closure(st)

    async with contextlib.aclosing(setup_history_and_counters(st)) as _phase:
        async for _frame in _phase:
            yield _frame
    setup_round_flags(st)
    st.keeper, st.helper_approval = helper_work.take(), None
    if st.resume_messages:
        resume_saved_messages(st)
    if st.exact_approval is not None:
        async with contextlib.aclosing(approval_run_call(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        async with contextlib.aclosing(approval_record_result(st)) as _phase:
            async for _frame in _phase:
                yield _frame

    try:
        st._round_limit = None if st.max_rounds is None else int(st.max_rounds)
    except (TypeError, ValueError):
        st._round_limit = MAX_AGENT_ROUNDS
    if st._round_limit is not None:
        st._round_limit = max(1, st._round_limit)
    st._last_round_num = 0
    st._lookout_live_taken = 0
    st._lk_mid_looks = []
    st._lk_closing_round = 0
    st._held_round = 0
    st._shown_before_synthesis = ""
    st._stand_in = ""
    st._answer_kept = False
    st._before_held = ""

    for st.round_num in _rounds(st):
        if st.keeper is not None:
            if st.round_num > 1:
                await st.keeper.settle(st)
            if st.keeper.checkpoint is not None:
                await st.keeper.checkpoint(st)
        async with contextlib.aclosing(round_start(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(BREAK):
            break

        async with contextlib.aclosing(round_offer_tools(st)) as _phase:
            async for _frame in _phase:
                yield _frame

        async with contextlib.aclosing(round_request_closures(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        async with contextlib.aclosing(consume_model_stream(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.flow:
            return

        async with contextlib.aclosing(resolve_round_tool_blocks(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(CONTINUE):
            continue
        async with contextlib.aclosing(recover_malformed_calls(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(CONTINUE):
            continue
        async with contextlib.aclosing(route_special_calls(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(CONTINUE):
            continue

        async with contextlib.aclosing(force_answer_round(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(CONTINUE):
            continue

        async with contextlib.aclosing(settle_round_text(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(BREAK):
            break
        if st.take_flow(CONTINUE):
            continue

        async with contextlib.aclosing(answer_round(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(BREAK):
            break
        if st.take_flow(CONTINUE):
            continue

        async with contextlib.aclosing(round_artifact_checks(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(CONTINUE):
            continue
        async with contextlib.aclosing(round_loop_guards(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(BREAK):
            break
        if st.take_flow(CONTINUE):
            continue

        async with contextlib.aclosing(round_artifact_followthrough(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(CONTINUE):
            continue
        async with contextlib.aclosing(run_tool_blocks(st)) as _phase:
            async for _frame in _phase:
                yield _frame

        async with contextlib.aclosing(after_tools_terminal(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(BREAK):
            break
        if st.take_flow(CONTINUE):
            continue
        async with contextlib.aclosing(after_tools_followup(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(BREAK):
            break
        if st.take_flow(CONTINUE):
            continue

        async with contextlib.aclosing(after_tools_nudges(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        async with contextlib.aclosing(after_tools_stall_guards(st)) as _phase:
            async for _frame in _phase:
                yield _frame
    else:
        st._exhausted_rounds = True

    async with contextlib.aclosing(finish_unattended(st)) as _phase:
        async for _frame in _phase:
            yield _frame
    async with contextlib.aclosing(finish_web_email(st)) as _phase:
        async for _frame in _phase:
            yield _frame
    finish_terminal_summary(st)

    async with contextlib.aclosing(finish_metrics(st)) as _phase:
        async for _frame in _phase:
            yield _frame
