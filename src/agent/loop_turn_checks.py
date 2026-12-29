"""Per-round guards before tools run: artifact checks, stuck/runaway guards, follow-through."""

import json
import logging
import re
from core.sse import format_sse
from src.agent import helper_guard
from src.agent.evidence import EvidenceLedger
from src.agent.loop_artifacts import (
    _artifact_acquisition_recovery_messages, _artifact_body_from_synthesis, _artifact_body_matches_target,
    _artifact_generator_execution_block, _artifact_recovery_messages, _artifact_source_evidence_ready,
    _artifact_synthesis_messages, _artifact_unoffered_recovery_exhausted, _blocked_status_tool_round,
    _bounded_local_media_inspection_blocks, _failed_artifact_generator_repair_reads,
    _read_only_inspection_tool_round, _request_scoped_allowed_tool_names, _svg_render_recovery_blocks,
    _workspace_inspection_tool_block, _workspace_mutation_signature, _workspace_mutation_tool_block,
    _workspace_pre_mutation_verification_block,
)
from src.agent.loop_common import _binary_artifact_path, _resolved_tool_event_name
from src.agent.loop_evidence_requests import _native_local_media_inputs
from src.agent.loop_results import _usage_bucket
from src.agent.loop_tool_surface import _contract_mutation_signature, _steps_on
from src.agent.loop_turn_state import BREAK, CONTINUE
from src.agent.loop_web import _detect_runaway_call, _tool_call_signature
from src.models import time_ledger
from src.models.context import estimate_tokens
from src.models.text_helpers import strip_closed_think_blocks
from src.tools.types import ToolBlock
from src.constants import (TOOL_DROP_ARTIFACT_FIRST, TOOL_DROP_DUPLICATE, TOOL_DROP_EDIT_FIRST, TOOL_DROP_REPEATED_MUTATION,
                           TOOL_DROP_REPLACED, TOOL_DROP_UNDECLARED)

logger = logging.getLogger("src.agent.loop")


def _note_dropped(st, items) -> None:
    """(name, why) per call not run; the round's results answer each."""
    dropped = getattr(st, "dropped_calls", None)
    if not isinstance(dropped, list):
        dropped = st.dropped_calls = []
    dropped.extend(items)


def _loop_key(st, block) -> str:
    """The call as the loop breaker counts it; a step (``_steps_on``) counts as repeated when its result stood still."""
    key = f"{block.tool_type}:{(block.content or '').strip()[:120]}"
    if not _steps_on(block):
        return key
    last = next((m.get("content") for m in reversed(st.messages) if m.get("role") == "tool"
                 or (m.get("metadata") or {}).get("source") == "tool execution results"), "")
    return f"{key}:{hash(str(last))}"


def _answer_dropped_round(st, calls, names, why) -> None:
    """Every call of the round was dropped: the calls and their "not run" results, as an ordinary round."""
    from src.agent.loop_results import _append_tool_results
    from src.models.reasoning_effort import replay_thinking
    from src.tools.outcome import not_run_text
    texts = [not_run_text([(name, why)]) for name in names]
    st.dropped_calls = []
    _append_tool_results(
        st.messages, st.round_response, calls, texts, texts, bool(st.used_native and calls), st.round_num,
        round_reasoning=st.round_reasoning, keep_thinking=replay_thinking(st.endpoint_url, st.model),
        tool_result_records=[{"tool_name": name, "content": "", "result": {"error": why, "exit_code": 1}}
                             for name in names])


async def round_artifact_checks(st):
    """Artifact completion, observation rounds, creation checks."""
    _completed_media_inspections = sum(
        1
        for event in st.tool_events
        if _resolved_tool_event_name(event) == "inspect_media"
        and event.get("exit_code") == 0
    )
    _current_media_inspections = bool(st.tool_blocks) and all(
        str(getattr(block, "tool_type", "") or "") == "inspect_media"
        and not _workspace_mutation_tool_block(block)
        for block in st.tool_blocks
    )
    _media_artifacts_complete = bool(
        st._completion_requirements.required_artifacts
        and EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate().can_complete
    )
    _media_inspection_budget_exhausted = (
        _completed_media_inspections >= 8
        or (
            st._round_limit is not None
            and st.round_num >= st._round_limit - 1
            and _completed_media_inspections >= 6
        )
    )
    if (
        (
            not st._completion_requirements.required_artifacts
            or _media_artifacts_complete
        )
        and st.workspace
        and _native_local_media_inputs(st._last_user, st.client_runtime_context)
        and _current_media_inspections
        and _media_inspection_budget_exhausted
    ):
        logger.warning(
            "[agent] local-media inspection budget exhausted after %d calls; "
            "forcing evidence synthesis",
            _completed_media_inspections,
        )
        st._force_answer = True
        st.messages.append({
            "role": "system",
            "content": (
                f"Media inspection limit reached ({_completed_media_inspections} inspections this turn): "
                "answer now from the evidence already gathered; say briefly what stays uncertain."
            ),
        })
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return

    if st._artifact_recovery_enabled and st.tool_blocks:
        _observation_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        _observation_missing = tuple(
            _observation_evidence.missing_artifacts
        )
        if not _observation_missing or any(
            _workspace_mutation_tool_block(block)
            for block in st.tool_blocks
        ):
            st._artifact_observation_rounds = 0
        else:
            st._artifact_observation_rounds += 1
            if st._artifact_observation_rounds >= 6:
                _available_acquisition_tools = set(
                    st._artifact_recovery_relevant_tools or st._relevant_tools or ()
                )
                _native_acquisition_tools = (
                    {"web_fetch", "web_search"}
                    & _available_acquisition_tools
                )
                _source_lookup_requested = bool(
                    _native_acquisition_tools
                    and re.search(
                        r"https?://|\b(?:pdf|paper|report|study|source|online)\b",
                        st._last_user,
                        re.IGNORECASE,
                    )
                )
                _source_evidence_ready = _artifact_source_evidence_ready(
                    st.tool_events,
                    st._last_user,
                )
                if _source_lookup_requested and not _source_evidence_ready:
                    if st._relevant_tools is not None:
                        st._artifact_recovery_relevant_tools = set(st._relevant_tools)
                    st._artifact_acquisition_recovery_active = True
                    st._artifact_mutation_only_mode = False
                    st._artifact_source_recovery_cycles += 1
                    if st._artifact_source_recovery_cycles >= 2:
                        st._artifact_acquisition_recovery_active = False
                        st._artifact_mutation_only_mode = True
                        st._artifact_completion_nudges += 1
                        st.messages = _artifact_recovery_messages(
                            st.messages,
                            st.tool_events,
                            _observation_missing,
                        )
                        st._artifact_observation_rounds = 0
                        logger.warning(
                            "[agent] source acquisition recovery budget exhausted; "
                            "handing off to mutation recovery missing=%s",
                            list(_observation_missing),
                        )
                        yield (
                            "data: "
                            + json.dumps({
                                "type": "completion_blocked",
                                "reason": "artifact_source_recovery_budget",
                                "round": st.round_num,
                                "attempt": st._artifact_completion_nudges,
                                "decision": _observation_evidence.to_dict(),
                            })
                            + "\n\n"
                        )
                        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                        st.flow = CONTINUE
                        return
                    _artifact_mutation_tools = (
                        {
                            "python", "write_file", "read_file", "ls",
                            "grep", "glob", "edit_file", "apply_patch",
                            "bash",
                        }
                        & _available_acquisition_tools
                    )
                    st._relevant_tools = (
                        set(_native_acquisition_tools)
                        | _artifact_mutation_tools
                    )
                    st.messages = _artifact_acquisition_recovery_messages(
                        st.messages,
                        st.tool_events,
                        _observation_missing,
                        user_text=st._last_user,
                    )
                    st._artifact_observation_rounds = 0
                    logger.warning(
                        "[agent] source evidence still missing after observation budget; "
                        "preserving native acquisition tools=%s",
                        sorted(_native_acquisition_tools),
                    )
                    yield (
                        "data: "
                        + json.dumps({
                            "type": "completion_blocked",
                            "reason": "artifact_source_evidence_missing",
                            "round": st.round_num,
                            "decision": _observation_evidence.to_dict(),
                        })
                        + "\n\n"
                    )
                    yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                    st.flow = CONTINUE
                    return
                st._artifact_completion_nudges += 1
                if not st._artifact_mutation_only_mode:
                    st._artifact_recovery_relevant_tools = (
                        None if st._relevant_tools is None else set(st._relevant_tools)
                    )
                st._artifact_mutation_only_mode = True
                st.messages = _artifact_recovery_messages(
                    st.messages,
                    st.tool_events,
                    _observation_missing,
                )
                st._artifact_observation_rounds = 0
                _missing = ", ".join(_observation_missing)
                logger.warning(
                    "[agent] observation budget exhausted with required artifacts "
                    "missing; entering mutation recovery missing=%s",
                    _missing,
                )
                yield (
                    "data: "
                    + json.dumps({
                        "type": "completion_blocked",
                        "reason": "artifact_observation_budget",
                        "round": st.round_num,
                        "attempt": st._artifact_completion_nudges,
                        "decision": _observation_evidence.to_dict(),
                    })
                    + "\n\n"
                )
                yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                st.flow = CONTINUE
                return

    if (
        st._artifact_recovery_enabled
        and st._artifact_creation_requested
        and st._completion_requirements.required_artifacts
        and st.tool_blocks
        and not st._artifact_mutation_only_mode
        and all(_workspace_inspection_tool_block(block) for block in st.tool_blocks)
        and not any(_workspace_mutation_tool_block(block) for block in st.tool_blocks)
    ):
        _observation_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        if _observation_evidence.missing_artifacts:
            st._artifact_observation_only_rounds += 1
            if st._artifact_observation_only_rounds >= 4:
                st._artifact_completion_nudges += 1
                st._artifact_mutation_only_mode = True
                st._artifact_recovery_relevant_tools = (
                    None if st._relevant_tools is None else set(st._relevant_tools)
                )
                _missing = ", ".join(_observation_evidence.missing_artifacts)
                st.messages = _artifact_recovery_messages(
                    st.messages,
                    st.tool_events,
                    _observation_evidence.missing_artifacts,
                )
                logger.warning(
                    "[agent] artifact observation budget exhausted after %d rounds; "
                    "entering mutation recovery missing=%s",
                    st._artifact_observation_only_rounds,
                    _missing,
                )
                yield (
                    "data: "
                    + json.dumps({
                        "type": "completion_blocked",
                        "reason": "artifact_observation_budget",
                        "round": st.round_num,
                        "attempt": st._artifact_completion_nudges,
                        "decision": _observation_evidence.to_dict(),
                    })
                    + "\n\n"
                )
                yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                st.flow = CONTINUE
                return
        else:
            st._artifact_observation_only_rounds = 0
    elif any(_workspace_mutation_tool_block(block) for block in st.tool_blocks):
        st._artifact_observation_only_rounds = 0


    _keys = [_loop_key(st, b) for b in st.tool_blocks]
    st._sig = "|".join(sorted(_keys))
    _is_repeat = st._sig in st._recent_call_sigs
    st._recent_call_sigs.append(st._sig)
    for _key in _keys:
        st._call_freq[_key] += 1
    _real_text = strip_closed_think_blocks(st.cleaned_round).strip()
    if _blocked_status_tool_round(st.tool_blocks, _real_text):
        st._blocked_status_rounds += 1
    else:
        st._blocked_status_rounds = 0
    if _read_only_inspection_tool_round(st.tool_blocks) and not _real_text:
        st._read_only_inspection_rounds += 1
    else:
        st._read_only_inspection_rounds = 0
    if _is_repeat and not _real_text:
        st._stuck_rounds += 1
    else:
        st._stuck_rounds = 0
    st._runaway = _detect_runaway_call(st._call_freq)


async def round_loop_guards(st):
    """Stuck / runaway guards and read-before-mutation guard."""
    if (
        st._stuck_rounds >= 4
        or st._runaway
        or st._blocked_status_rounds >= 2
        or st._read_only_inspection_rounds >= 6
    ):
        _stall_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        _stall_missing_artifacts = tuple(_stall_evidence.missing_artifacts)
        if st._artifact_recovery_enabled and _stall_missing_artifacts:
            st._artifact_completion_nudges += 1
            if not st._artifact_mutation_only_mode:
                st._artifact_recovery_relevant_tools = (
                    None if st._relevant_tools is None else set(st._relevant_tools)
                )
            st._artifact_mutation_only_mode = True
            st.messages = _artifact_recovery_messages(
                st.messages,
                st.tool_events,
                _stall_missing_artifacts,
            )
            st._stuck_rounds = 0
            st._blocked_status_rounds = 0
            st._read_only_inspection_rounds = 0
            st._unchanged_tool_result_rounds = 0
            _missing = ", ".join(_stall_missing_artifacts)
            logger.warning(
                "[agent] stalled with required artifacts missing; entering mutation recovery missing=%s",
                _missing,
            )
            yield (
                "data: "
                + json.dumps({
                    "type": "completion_blocked",
                    "reason": "artifact_mutation_required",
                    "round": st.round_num,
                    "attempt": st._artifact_completion_nudges,
                    "decision": _stall_evidence.to_dict(),
                })
                + "\n\n"
            )
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return
        st.reason = (
            "repeating blocked-task status commands without new progress"
            if st._blocked_status_rounds >= 2
            else "repeated read-only inspections without a mutation or new answer"
            if st._read_only_inspection_rounds >= 6
            else f"calling {st._runaway} with identical arguments over and over"
            if st._runaway
            else "repeating the same tool calls without new progress"
        )
        logger.warning(f"[agent] loop-breaker tripped on round {st.round_num} ({st.reason}); sig={time_ledger.logged(st._sig, 80)!r}")
        _helper_event = None if st._loop_breaker_force_answer_used else helper_guard.stalled(st, st.reason)
        if _helper_event:
            yield _helper_event
            st.full_response += "\n\n"
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return
        yield (
            "data: "
                + json.dumps({
                "type": "loop_breaker_triggered",
                "reason": "loop_breaker_stall",
                "message": (
                    "The loop-breaker detected repeated tool calls without "
                    "new progress, so the agent is being forced to stop "
                    "using tools and give its best final answer."
                ),
                "round": st.round_num,
                "detail": st.reason,
            })
            + "\n\n"
        )
        if st._loop_breaker_force_answer_used:
            st._exhausted_rounds = True
            logger.warning(
                "[agent] loop-breaker force-answer attempt did not converge; "
                "ending the loop for bounded exhaustion synthesis"
            )
            st.flow = BREAK
            return
        st._loop_breaker_force_answer_used = True
        _off = [t for t in ("web_search", "bash")
                if st.disabled_tools and t in st.disabled_tools]
        _off_note = (f" ({', '.join(_off)} is currently disabled — say so if "
                     f"you needed it.)" if _off else "")
        st._force_answer = True
        st.messages.append({
            "role": "system",
            "content": (
                "You're repeating tool calls without converging. STOP calling "
                "tools and end the turn one of two ways: (a) write your best "
                "final answer NOW from the information already gathered, or "
                "(b) if you're genuinely blocked, say plainly what's blocking "
                "you in a sentence or two." + _off_note
            ),
        })
        st.full_response += "\n\n"
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return

    if (
        st._workspace_read_requires_mutation
        and not st._post_effectful_mutation_done
        and not st._workspace_read_before_mutation_paths
    ):
        _baseline_verification = (
            not st._workspace_pre_mutation_verification_attempted
            and bool(st.tool_blocks)
            and all(
                _workspace_pre_mutation_verification_block(block)
                for block in st.tool_blocks
            )
        )
        _mutation_blocks = [
            block for block in st.tool_blocks
            if block.tool_type in {"edit_file", "apply_patch", "write_file"}
        ]
        if _baseline_verification:
            st._workspace_pre_mutation_verification_attempted = True
            logger.info(
                "[agent] allowing one baseline workspace verification before mutation"
            )
        elif _mutation_blocks:
            # The calls held back are answered, never silently dropped
            _note_dropped(st, [(b.tool_type, TOOL_DROP_EDIT_FIRST) for b in st.tool_blocks
                               if b not in _mutation_blocks])
            st.tool_blocks = _mutation_blocks
            st.converted_calls = []
            st.native_tool_calls = []
        elif st.tool_blocks:
            st._workspace_mutation_defer_count += 1
            if st._workspace_mutation_defer_count >= 3:
                _blocked = (
                    "I could not safely apply the requested workspace change: "
                    "the model kept trying to run verification before producing "
                    "an edit or patch. No file was changed."
                )
                logger.warning("[agent] stopped repeated pre-mutation verification")
                yield format_sse({"type": "final_response", "content": _blocked})
                st.flow = BREAK
                return
            st.messages.append({
                "role": "system",
                "content": (
                    "Do not run tests or another read-only command yet. The user asked "
                    "for a file change and the existing file is already in context. "
                    "Make the change now with edit_file or apply_patch; verify it only "
                    "after the mutation succeeds."
                ),
            })
            logger.info("[agent] deferred verification until workspace mutation")
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return


async def round_artifact_followthrough(st):
    """Artifact follow-through, external tool schemas, tool batch prep."""
    if (
        st._artifact_recovery_enabled
        and st._artifact_completion_nudges > 0
        and not st._artifact_acquisition_recovery_active
        and st.tool_blocks
    ):
        _followthrough_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        _followthrough_missing = tuple(_followthrough_evidence.missing_artifacts)
        if _followthrough_missing:
            _mutation_blocks = [
                block for block in st.tool_blocks
                if _workspace_mutation_tool_block(block)
            ]
            _inspection_only = all(
                _workspace_inspection_tool_block(block)
                for block in st.tool_blocks
            )
            if not _mutation_blocks and _inspection_only:
                _generator_repair_reads = _failed_artifact_generator_repair_reads(
                    st.tool_blocks,
                    st.tool_events,
                )
                if _generator_repair_reads:
                    st.tool_blocks = _generator_repair_reads
                    st.converted_calls = []
                    st.native_tool_calls = []
                    st.used_native = False
                    _inspection_only = False
                    logger.info(
                        "[agent] allowed one generated-script repair read after execution failure"
                    )
            if not _mutation_blocks and _inspection_only:
                _svg_recovery_blocks = _svg_render_recovery_blocks(
                    _followthrough_missing,
                    set(st._artifact_recovery_relevant_tools or st._relevant_tools or ()),
                    set(st.disabled_tools or ()),
                    st.tool_events,
                )
                if _svg_recovery_blocks:
                    _call = f"{_svg_recovery_blocks[0].tool_type} {' '.join(str(_svg_recovery_blocks[0].content or '').split())[:200]}"
                    _note_dropped(st, [(b.tool_type, TOOL_DROP_REPLACED.format(
                        missing=", ".join(_followthrough_missing), call=_call)) for b in st.tool_blocks])
                    st.tool_blocks = _svg_recovery_blocks
                    st.converted_calls = []
                    st.native_tool_calls = []
                    st.used_native = False
                    _mutation_blocks = list(_svg_recovery_blocks)
                    _inspection_only = False
                    logger.info(
                        "[agent] completed SVG-to-raster artifact recovery source=%s target=%s",
                        _svg_recovery_blocks[0].content,
                        _followthrough_missing[0],
                    )
            if _mutation_blocks:
                _inspection_only = False
                if len(_mutation_blocks) != len(st.tool_blocks):
                    logger.info(
                        "[agent] retained %d artifact mutation calls and deferred %d inspections",
                        len(_mutation_blocks),
                        len(st.tool_blocks) - len(_mutation_blocks),
                    )
                    _note_dropped(st, [(b.tool_type, TOOL_DROP_ARTIFACT_FIRST.format(
                        missing=", ".join(_followthrough_missing))) for b in st.tool_blocks
                        if b not in _mutation_blocks])
                    st.tool_blocks = _mutation_blocks
                    st.converted_calls = []
                    st.native_tool_calls = []
            elif _inspection_only:
                _inspection_budget_used = st._artifact_followthrough_media_inspections
                _local_media_inspection_blocks, _local_media_inspection_count = (
                    _bounded_local_media_inspection_blocks(
                        st.tool_blocks,
                        local_media_turn=bool(
                            st.workspace
                            and _native_local_media_inputs(
                                st._last_user, st.client_runtime_context
                            )
                        ),
                        already_used=_inspection_budget_used,
                    )
                )
                if _local_media_inspection_blocks:
                    st._artifact_followthrough_media_inspections += (
                        _local_media_inspection_count
                    )
                    st.tool_blocks = _local_media_inspection_blocks
                    st.converted_calls = []
                    st.native_tool_calls = []
                    st.used_native = False
                    _inspection_only = False
                    logger.info(
                        "[agent] allowed bounded native media inspection "
                        "during artifact recovery used=%d/%d",
                        st._artifact_followthrough_media_inspections,
                        2,
                    )
            if _inspection_only and any(
                (
                    _prior_failure := st._failed_call_history.get(
                        _tool_call_signature(block.tool_type, block.content)
                    )
                )
                and _prior_failure.get("mutation_epoch", -1)
                < st._workspace_mutation_epoch
                for block in st.tool_blocks
            ):
                _inspection_only = False
            if _inspection_only:
                st._artifact_followthrough_deferrals += 1
                _missing = ", ".join(_followthrough_missing)
                if _artifact_unoffered_recovery_exhausted(
                    st._artifact_followthrough_deferrals
                ):
                    st._force_answer = True
                    st.tool_blocks = []
                    st.converted_calls = []
                    st.native_tool_calls = []
                    st.used_native = False
                    st.messages = _artifact_recovery_messages(
                        st.messages,
                        st.tool_events,
                        _followthrough_missing,
                    )
                    st.messages.append({
                        "role": "system",
                        "content": (
                            "Artifact recovery reached its bounded inspection limit. "
                            "Do not inspect again. Finish briefly and state plainly "
                            f"which required artifacts remain missing: {_missing}."
                        ),
                    })
                    logger.warning(
                        "[agent] exhausted post-redirect inspection recovery after %d attempts missing=%s",
                        st._artifact_followthrough_deferrals,
                        _missing,
                    )
                    yield (
                        "data: "
                        + json.dumps({
                            "type": "loop_breaker_triggered",
                            "reason": "artifact_recovery_inspection_limit",
                            "round": st.round_num,
                            "attempt": st._artifact_followthrough_deferrals,
                        })
                        + "\n\n"
                    )
                    yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                    st.flow = CONTINUE
                    return
                logger.warning(
                    "[agent] suppressed post-redirect inspection batch attempt=%d missing=%s",
                    st._artifact_followthrough_deferrals,
                    _missing,
                )
                yield (
                    "data: "
                    + json.dumps({
                        "type": "completion_blocked",
                        "reason": "artifact_mutation_required",
                        "round": st.round_num,
                        "attempt": st._artifact_followthrough_deferrals,
                        "decision": _followthrough_evidence.to_dict(),
                    })
                    + "\n\n"
                )
                _artifact_recovery_message_list = _artifact_recovery_messages(
                    st.messages,
                    st.tool_events,
                    _followthrough_missing,
                )
                _artifact_body = ""
                _artifact_action_ready = False
                _generator_block = _artifact_generator_execution_block(
                    st.tool_events,
                    _followthrough_missing,
                    set(st._artifact_recovery_relevant_tools or st._relevant_tools or ()),
                )
                if (
                    st._artifact_followthrough_deferrals >= 2
                    and _generator_block is not None
                ):
                    st.tool_blocks = [_generator_block]
                    st.converted_calls = []
                    st.native_tool_calls = []
                    st.used_native = False
                    st.round_response = ""
                    _artifact_action_ready = True
                    logger.info(
                        "[agent] executing existing artifact generator before body handoff: %s",
                        _generator_block.content.splitlines()[-1],
                    )
                elif (
                    st._artifact_followthrough_deferrals >= 2
                    and st._artifact_body_handoff_attempts < 2
                    and not _binary_artifact_path(_followthrough_missing[0])
                    and "write_file" in set(
                        st._artifact_recovery_relevant_tools or st._relevant_tools or ()
                    )
                ):
                    st._artifact_body_handoff_attempts += 1
                    _target = _followthrough_missing[0]
                    _synthesis_messages = _artifact_synthesis_messages(
                        _artifact_recovery_message_list,
                        _target,
                    )
                    try:
                        from src.models.generation_budget import fit_output_token_budget
                        from src.models.llm_core import llm_call_async

                        _raw_artifact_body = await llm_call_async(
                            url=st.endpoint_url,
                            model=st.model,
                            messages=_synthesis_messages,
                            headers=st.headers,
                            temperature=0.0,
                            max_tokens=fit_output_token_budget(
                                min(st.max_tokens, 2048),
                                st._last_route_context_length or st.context_length,
                                _synthesis_messages,
                                None,
                            ),
                            timeout=max(90, int(st.agent_stream_timeout or 90)),
                            max_retries=1,
                            thinking_mode="off",
                        )
                        _artifact_body = _artifact_body_from_synthesis(
                            _raw_artifact_body or ""
                        )
                        st.usage_buckets.append(_usage_bucket(
                            round_num=st.round_num,
                            model=st.model,
                            endpoint_id=st._round_actual_endpoint_id,
                            endpoint_label=st._round_actual_endpoint_label,
                            endpoint_cost_tracked=st.actual_endpoint_cost_tracked,
                            input_tokens=estimate_tokens(_synthesis_messages),
                            output_tokens=estimate_tokens(_raw_artifact_body or ""),
                            usage_source="estimated",
                        ))
                    except Exception as _artifact_error:
                        logger.warning(
                            "[agent] artifact body handoff failed attempt=%d: %s",
                            st._artifact_body_handoff_attempts,
                            _artifact_error,
                        )
                    if _artifact_body and _artifact_body_matches_target(
                        _artifact_body, _target
                    ):
                        st.tool_blocks = [ToolBlock(
                            "write_file",
                            f"{_target}\n{_artifact_body}",
                        )]
                        st.converted_calls = []
                        st.native_tool_calls = []
                        st.used_native = False
                        st.round_response = ""
                        _artifact_action_ready = True
                        logger.info(
                            "[agent] synthesized required artifact body attempt=%d path=%s chars=%d",
                            st._artifact_body_handoff_attempts,
                            _target,
                            len(_artifact_body),
                        )
                        yield (
                            "data: "
                            + json.dumps({
                                "type": "artifact_body_handoff",
                                "round": st.round_num,
                                "attempt": st._artifact_body_handoff_attempts,
                                "path": _target,
                            })
                            + "\n\n"
                        )
                    else:
                        st.messages = _artifact_recovery_message_list
                else:
                    if not st._artifact_mutation_only_mode:
                        st._artifact_recovery_relevant_tools = (
                            None if st._relevant_tools is None else set(st._relevant_tools)
                        )
                    st._artifact_mutation_only_mode = True
                    st.messages = _artifact_recovery_message_list
                # Suppressed calls didn't run; don't advance stall counters.
                st._read_only_inspection_rounds = 0
                st._stuck_rounds = 0
                st._blocked_status_rounds = 0
                if not _artifact_action_ready:
                    yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                    st.flow = CONTINUE
                    return

    # Environment owns tool contract; final fail-closed boundary.
    if st.normalized_external_tool_schemas and st.tool_blocks:
        _declared_names = _request_scoped_allowed_tool_names(
            st.normalized_external_tool_schemas,
            st.all_tool_schemas,
            native_terminal_runtime=st._native_terminal_runtime,
        )
        _scoped_blocks = []
        _scoped_calls = []
        _dropped_scoped_names = []
        for _idx, _block in enumerate(st.tool_blocks):
            if _block.tool_type not in _declared_names:
                _dropped_scoped_names.append(_block.tool_type)
                continue
            _scoped_blocks.append(_block)
            if _idx < len(st.converted_calls):
                _scoped_calls.append(st.converted_calls[_idx])
        if _dropped_scoped_names:
            logger.warning(
                "[agent] dropped post-routing undeclared tool call(s): %s",
                sorted(set(_dropped_scoped_names)),
            )
            _note_dropped(st, ((_n, TOOL_DROP_UNDECLARED) for _n in _dropped_scoped_names))
            st.tool_blocks = _scoped_blocks
            st.converted_calls = _scoped_calls
            st.native_tool_calls = _scoped_calls if st.used_native else []
            if (
                not st.tool_blocks
                and st._declared_contract_nudge_count < st._MAX_DECLARED_CONTRACT_NUDGES
            ):
                st._declared_contract_nudge_count += 1
                st.messages.append({
                    "role": "system",
                    "content": (
                        "Not run: " + ", ".join(sorted(set(_dropped_scoped_names)))
                        + " is not a function of this request. Call one of: "
                        + ", ".join(sorted(_declared_names)) + "."
                    ),
                })
                yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                st.flow = CONTINUE
                return


    st.tool_results = []
    st.tool_result_texts = []
    st.tool_result_records = []
    st._tool_result_events = []
    st.host_bridge_failed = False
    if st.tool_blocks:
        _deduped_tool_blocks = []
        _deduped_converted_calls = []
        _seen_tool_blocks: set[tuple[str, str]] = set()
        _repeated_successful_mutations = []
        _round_calls = list(st.converted_calls)
        for _idx, _block in enumerate(st.tool_blocks):
            st._sig = (_block.tool_type, re.sub(r"\s+", " ", (_block.content or "").strip()))
            if st._sig in _seen_tool_blocks:
                logger.info("[agent] dropped duplicate tool call %s", _block.tool_type)
                _note_dropped(st, [(_block.tool_type, TOOL_DROP_DUPLICATE)])
                continue
            _mutation_sig = (_workspace_mutation_signature(_block)
                             or _contract_mutation_signature(_block, st.turn_contract))
            if _mutation_sig in st._successful_mutation_signatures:
                _repeated_successful_mutations.append(_block.tool_type)
                _note_dropped(st, [(_block.tool_type, TOOL_DROP_REPEATED_MUTATION)])
                logger.info(
                    "[agent] skipped already-successful repeated mutation %s",
                    _block.tool_type,
                )
                continue
            _seen_tool_blocks.add(st._sig)
            _deduped_tool_blocks.append(_block)
            if _idx < len(st.converted_calls):
                _deduped_converted_calls.append(st.converted_calls[_idx])
        if len(_deduped_tool_blocks) != len(st.tool_blocks):
            st.tool_blocks = _deduped_tool_blocks
            st.converted_calls = _deduped_converted_calls
        if _repeated_successful_mutations and not st.tool_blocks:
            _answer_dropped_round(st, _round_calls, _repeated_successful_mutations,
                                  TOOL_DROP_REPEATED_MUTATION + "; go on with what remains, or answer")
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return

    st.budget_hit = False
    st.local_network_budget_hit = False
    st.local_inspection_budget_hit = False
    st._round_refused_flags = []
