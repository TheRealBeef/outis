"""Round without tool calls: answer checks, nudges and retries."""

import contextlib
import json
import logging
import re
from core.sse import format_sse
from src.agent.evidence import EvidenceLedger
from src.agent.loop_artifacts import (
    _artifact_recovery_messages, _empty_action_tool_hint, _false_unavailable_tool_claim,
)
from src.agent.loop_answer_gates import reject_round
from src.agent.loop_calendar import (
    _calendar_anchor_was_already_persisted, _calendar_anchors_found_in_list_output,
    _calendar_lookup_requires_fresh_tool,
    _fabricated_calendar_event_anchor_without_tool, _has_successful_calendar_list_evidence,
)
from src.agent.loop_common import _binary_artifact_path, _visible_response_text
from src.agent.loop_evidence_requests import _native_local_media_inputs
from src.agent.loop_plan import plan_check_for, plan_retry_answer_note
from src.agent.loop_reply_text import _has_successful_tool_evidence
from src.agent.loop_requests import (
    _CLARIFICATION_ONLY_RESPONSE_RE, _has_successful_active_document_mutation,
    _looks_like_actionable_user_request, _looks_like_unattended_clarification,
    _looks_like_workspace_coding_request,
)
from src.agent.loop_tool_surface import _malformed_native_tool_recovery_instruction
from src.agent.loop_turn_state import BREAK, CONTINUE
from src.agent.loop_prompt_text import (
    REASONING_LENGTH_CONTINUE_INSTRUCTION, REASONING_ONLY_CONTINUE_INSTRUCTION,
    REASONING_LENGTH_ANSWER_INSTRUCTION, REASONING_ONLY_ANSWER_INSTRUCTION,
)
from src.agent.loop_verifier import (
    _build_actions_snapshot, _empty_final_retry_off, _run_verifier_subagent,
    _thin_final_reply, _VERIFIER_MAX_ROUNDS, THIN_FINAL_REPORT_INSTRUCTION,
)
from src.agent.loop_web import _web_model_reports_insufficient_evidence
from src.agent.text_scanning import contains_detailed_sequence_request
from src.models.text_helpers import strip_closed_think_blocks
from src.settings.read import setting
from src.constants import (
    AGENT_LENGTH_CONTINUATIONS_MAX, AGENT_REASONING_ONLY_CONTINUATIONS_MAX, LENGTH_CONTINUE_STAGE,
    VERIFIER_UNCHECKED_NOTE,
)

LENGTH_CONTINUE_INSTRUCTION = (
    "Your reply above was cut off by the output limit. Continue exactly where it stopped: "
    "no repeat of what you already wrote, no preamble. Your text is appended as it is, so begin with the space or "
    "line break the join needs."
)

logger = logging.getLogger("src.agent.loop")


async def answer_round(st):
    """Round without tool calls: verify the answer or nudge and retry."""
    if not st.tool_blocks:
        _plan_retry = plan_retry_answer_note(st)
        if _plan_retry:
            st.messages.append({"role": "system", "content": _plan_retry})
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return
        async with contextlib.aclosing(answer_artifact_and_media(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.flow:
            return
        async with contextlib.aclosing(answer_document_calendar(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.flow:
            return
        async with contextlib.aclosing(answer_promises_and_finish(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.flow:
            return


async def answer_artifact_and_media(st):
    """Answer checks: artifact mode, local media, empty actions, verification, unattended clarification."""
    if st._artifact_recovery_enabled and st._artifact_mutation_only_mode and not st._force_answer:
        _no_action_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        if _no_action_evidence.missing_artifacts:
            st._artifact_no_action_rounds += 1
            if st._artifact_no_action_rounds >= 2:
                st._force_answer = True
                logger.warning(
                    "[agent] artifact recovery produced no mutation for %d rounds; "
                    "forcing concise finish missing=%s",
                    st._artifact_no_action_rounds,
                    ", ".join(_no_action_evidence.missing_artifacts),
                )
                yield (
                    "data: "
                    + json.dumps({
                        "type": "loop_breaker_triggered",
                        "reason": "artifact_recovery_no_action",
                        "message": (
                            "Artifact recovery did not produce the required "
                            "workspace mutation, so the agent is being asked "
                            "to finish briefly instead of looping."
                        ),
                        "round": st.round_num,
                    })
                    + "\n\n"
                )
                st.messages.append({
                    "role": "system",
                    "content": (
                        "Artifact recovery still lacks the required file(s), and "
                        "you did not emit a workspace mutation. Do not call more "
                        "tools. Finish briefly and state plainly that the artifact "
                        "could not be completed if it is still missing."
                    ),
                })
                yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                st.flow = CONTINUE
                return
        else:
            st._artifact_no_action_rounds = 0
    if (
        st.cleaned_round
        and st._local_media_turn
        and not st._artifact_creation_requested
        and not st._local_media_detail_nudge_sent
        and contains_detailed_sequence_request(st._last_user, include_first=False)
    ):
        _successful_media_inspections = sum(
            1
            for event in st.tool_events
            if str(event.get("tool") or "").lower() == "inspect_media"
            and event.get("exit_code") in (0, None)
        )
        if _successful_media_inspections < 2:
            st._local_media_detail_nudge_sent = True
            reject_round(st)
            st.cleaned_round = ""
            st.round_response = ""
            st.messages.append({
                "role": "system",
                "content": (
                    "The requested answer depends on detailed temporal counting or exact video timing. "
                    "One whole-video overview is insufficient evidence. Use inspect_media again with "
                    "narrower start/end ranges or a segments list covering the candidate events, then "
                    "answer only from those timestamped frames. Do not guess from sparse overview frames."
                ),
            })
            logger.info("[agent] required a second focused inspection for detailed local-video QA")
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return
    if (
        st.cleaned_round
        and _has_successful_calendar_list_evidence(st.tool_events)
        and set(st._intent_domains) <= {"calendar"}
    ):
        logger.info("[agent] completed calendar list synthesis after tool evidence")
        st.flow = BREAK
        return
    if st.cleaned_round and any(
        _has_successful_tool_evidence(st.tool_events, tool_name)
        for tool_name in ("ask_lookout", "chat_with_model")
    ):
        logger.info("[agent] completed delegation synthesis after tool evidence")
        st.flow = BREAK
        return
    if (
        not st.cleaned_round
        and st._empty_action_nudge_count < st._MAX_EMPTY_ACTION_NUDGES
        and (
            st._tui_local_execution_turn
            or _looks_like_workspace_coding_request(st._last_user)
            or st._local_media_turn
        )
        and st._relevant_tools
    ):
        st._empty_action_nudge_count += 1
        logger.info(
            "[agent] empty actionable workspace round; nudging tool call"
        )
        _tool_hint = _empty_action_tool_hint(st._tool_names_sent)
        _empty_action_directive = (
            "Your previous response was empty. The user gave a concrete "
            "local workspace task. Emit one actual tool call now."
            + _tool_hint
            + " Do not name an unavailable tool, answer with prose, or ask "
            "the user to repeat the request."
        )
        if st._local_media_turn:
            _empty_action_directive = (
                "Your previous response was empty after inspecting local media. "
                "Complete the requested deliverables now. Call inspect_media once "
                "with the best start/end boundaries already established, the user's "
                "requested output_path, and timestamp_path when requested. Do not "
                "inspect another range and do not answer before creating the files."
            )
        st.messages.append({
            "role": "system",
            "content": _empty_action_directive,
        })
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    _plan_check = plan_check_for(st)
    if _plan_check:
        st._plan_check_sent = True
        from src.agent.loop_answer_gates import keep_answer as _keep_answer
        _keep_answer(st)
        st.messages.append({"role": "system", "content": _plan_check})
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    from src.agent import loop_answer_gates as _answer_gates
    for _frame in _answer_gates.run(st):
        yield _frame
    if st.flow:
        return
    if (
        st._post_edit_verification_required
        and st._effectful_used
        and not st._post_edit_verification_completed
        and not st._post_edit_verification_nudge_sent
    and st._post_effectful_mutation_done
    ):
        st._post_edit_verification_nudge_sent = True
        st.messages.append({
            "role": "system",
            "content": (
                "The requested file edit succeeded, but the user also asked "
                "for verification. "
                + (
                    "Read the saved output artifact now with read_file, then summarize. "
                    if st._artifact_readback_requested
                    else "Do that now with one concrete tool call using the requested command (host_shell), then summarize. "
                )
                + "Do not stop after the edit."
            ),
        })
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    _claimed_done_text = strip_closed_think_blocks(st.cleaned_round).strip()
    _unfinished_action_promise = st._looks_like_unfinished_action_promise(
        _claimed_done_text
    )
    _claimed_done = bool(_claimed_done_text) and not _unfinished_action_promise
    if st._terminal_completion_contract and _claimed_done and not st._force_answer:
        _round_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        )
        _round_decision = _round_evidence.evaluate()
        if _round_decision.status.value == "failed" and st._evidence_repair_rounds < 2:
            st._evidence_repair_rounds += 1
            _missing = ", ".join(_round_decision.missing_artifacts)
            _declared_verifiers = st._completion_requirements.verifier_commands
            _needs_current_verifier = (
                not _missing
                and _round_decision.status.value == "blocked"
                and (
                    "no executable verifier result" in _round_decision.reason
                    or "predates" in _round_decision.reason
                )
            )
            if _needs_current_verifier and _declared_verifiers:
                st._declared_verifier_force_command = _declared_verifiers[0]
            _missing_binary_only = bool(
                _round_decision.missing_artifacts
                and st.workspace
                and _native_local_media_inputs(
                    st._last_user, st.client_runtime_context
                )
                and all(
                    _binary_artifact_path(path)
                    for path in _round_decision.missing_artifacts
                )
            )
            _repair_instruction = (
                f"Required binary media artifact evidence is still missing for: {_missing}. "
                "Call inspect_media with the source path, a suitable timestamp, and exactly "
                "that output_path. For a video concatenated from multiple ranges, pass "
                "segments=[{start, end}, ...] and the one output_path; exports is only for still images. "
                "Do not emit binary data as text."
                if _missing_binary_only
                else f"Required artifact evidence is still missing for: {_missing}. "
                "Create the requested artifact with a workspace tool, then verify it."
                if _missing
                else (
                    "The latest executable verifier failed. Fix the reported problem "
                    "and rerun a focused verifier; a different successful shell command "
                    "does not supersede the failure."
                    if _round_decision.status.value == "failed"
                    else (
                        "The latest verifier evidence predates the most recent artifact "
                        "change. The harness will now rerun the advertised verifier "
                        "against the current workspace."
                        if "predates" in _round_decision.reason
                        else (
                            "The request requires verification, but no executable verifier "
                            "result exists. The harness will now run the advertised focused "
                            "check through the task executor."
                        )
                    )
                )
            )
            if _missing_binary_only:
                if not st._artifact_mutation_only_mode:
                    st._artifact_recovery_relevant_tools = (
                        None if st._relevant_tools is None else set(st._relevant_tools)
                    )
                st._artifact_mutation_only_mode = True
            yield (
                "data: "
                + json.dumps({
                    "type": "completion_blocked",
                    "round": st.round_num,
                    "attempt": st._evidence_repair_rounds,
                    "decision": _round_decision.to_dict(),
                })
                + "\n\n"
            )
            st.messages.append({"role": "system", "content": _repair_instruction})
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return
    if (st._effectful_used and not st._force_answer
            and _claimed_done
            and st._verifier_rounds < _VERIFIER_MAX_ROUNDS
            and setting("agent_verifier_subagent")):
        yield format_sse({"type": "agent_step", "round": st.round_num})
        _vfail = await _run_verifier_subagent(
            st._verifier_instruction,
            _build_actions_snapshot(st.tool_events),
            endpoint_url=st.endpoint_url, model=st.model, headers=st.headers,
        )
        if getattr(_vfail, "checked", True) is False:
            st._verifier_rounds = _VERIFIER_MAX_ROUNDS
            _note = f"\n\n_{VERIFIER_UNCHECKED_NOTE}: {_vfail.why}._"
            yield format_sse({"delta": _note})
            st.full_response += _note
        if _vfail:
            st._verifier_rounds += 1
            logger.info(f"[agent] verifier flagged {len(_vfail)} issue(s) on round {st.round_num}: {_vfail}")
            _note = "\n\nAnd also...\n\n"
            yield format_sse({"delta": _note})
            st.full_response += _note
            st.messages.append({
                "role": "system",
                "content": (
                    "An independent verifier reviewed your work against the "
                    "original request and found issues that must be fixed before "
                    "this is actually done:\n- " + "\n- ".join(_vfail) +
                    "\n\nFix these now using tools, then continue from the "
                    "answer already shown. Your next visible response is an "
                    "append-only correction: state only the corrected or newly "
                    "discovered information. Do not add another introduction, "
                    "repeat accurate parts, or restate the entire answer."
                ),
            })
            st._effectful_used = False
            st.flow = CONTINUE
            return
    st._intent_text = strip_closed_think_blocks(st.cleaned_round).strip()
    if (
        st._unattended_native_runtime
        and _looks_like_unattended_clarification(st._intent_text)
        and not st._unattended_final_nudge_sent
    ):
        st._unattended_final_nudge_sent = True
        st._force_answer = True
        reject_round(st)
        _unattended_media_evidence_note = ""
        if any(
            isinstance(event, dict)
            and bool(event.get("screenshot"))
            for event in st.tool_events
        ):
            _unattended_media_evidence_note = (
                " Successful media observations above include actual visual "
                "contact sheets, not only timestamp metadata. Use those images "
                "and do not claim that the loaded media or frames are unavailable."
            )
        st.messages.append({
            "role": "system",
            "content": (
                "No user is available to answer follow-up questions in this "
                "unattended run. Do not ask for a choice and do not call tools. "
                "Give the best-supported concise answer to the original request "
                "from the evidence already collected, stating uncertainty briefly."
                + _unattended_media_evidence_note
            ),
        })
        logger.info(
            "[agent] unattended clarification replaced with final synthesis"
        )
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return


async def answer_document_calendar(st):
    """Answer checks: document mutation, missing tools, calendar, clarification, artifacts."""
    _false_missing_tool = _false_unavailable_tool_claim(st._intent_text, st._relevant_tools)
    if (
        st._active_document_mutation_turn
        and not _has_successful_active_document_mutation(st.tool_events)
        and st._intent_nudge_count < st._MAX_INTENT_NUDGES
        and not st.guide_only
    ):
        st._intent_nudge_count += 1
        reject_round(st)
        logger.info(
            "[agent] active document mutation answered without editor tool evidence; nudging round %s",
            st.round_num,
        )
        st.messages.append({
            "role": "system",
            "content": (
                "The user requested a change to the document currently open in "
                "the editor. Do not describe or invent a completed edit. Call "
                "`edit_document`, `update_document`, or `suggest_document` now. "
                "If the requested change is genuinely missing a necessary detail, "
                "call `ask_user` once instead."
            ),
        })
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    if (
        _false_missing_tool
        and not st._force_answer
        and st._intent_nudge_count < st._MAX_INTENT_NUDGES
        and not st.guide_only
    ):
        st._intent_nudge_count += 1
        reject_round(st)
        logger.info(
            "[agent] false-unavailable tool claim for selected tool %s; nudging round %s",
            _false_missing_tool,
            st.round_num,
        )
        st.messages.append({
            "role": "system",
            "content": (
                f"You claimed `{_false_missing_tool}` or its domain was unavailable, "
                "but it is available in this turn's selected tool surface. "
                "Do not ask the user to resend. Emit the actual tool call now. "
                "For calendar event changes, use change_task (calendar items are "
                "tasks); if a required target or date is genuinely ambiguous, call "
                "ask_user once."
            ),
        })
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    if (
        _calendar_lookup_requires_fresh_tool(
            st._last_user,
            st._intent_domains,
            st._relevant_tools,
            st.messages,
            st.history_session,
        )
        and not _has_successful_calendar_list_evidence(st.tool_events)
        and st._intent_nudge_count < st._MAX_INTENT_NUDGES
        and not st.guide_only
    ):
        st._intent_nudge_count += 1
        reject_round(st)
        logger.info(
            "[agent] calendar lookup answered without a fresh find_tasks agenda; nudging round %s",
            st.round_num,
        )
        st.messages.append({
            "role": "system",
            "content": (
                "The user's request is a calendar lookup or availability question. "
                "Do not answer from prior chat context alone. Call `find_tasks` "
                "with action `agenda` for the requested date/range now, then "
                "answer from that fresh tool result."
            ),
        })
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    if (
        st._clarification_nudge_count < st._MAX_CLARIFICATION_NUDGES
        and _looks_like_actionable_user_request(st._last_user)
        and _CLARIFICATION_ONLY_RESPONSE_RE.search(st._intent_text)
    ):
        st._clarification_nudge_count += 1
        logger.info(
            "[agent] actionable request received clarification-only response; nudging action"
        )
        st.messages.append({
            "role": "system",
            "content": (
                "The user already gave a concrete action and target. Do not ask "
                "what they want again. Perform the most useful next tool call "
                "now; if a required detail is genuinely missing, make one "
                "reasonable assumption and state it briefly."
            ),
        })
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    if (
        _fabricated_calendar_event_anchor_without_tool(st._intent_text, st._relevant_tools)
        and not _calendar_anchors_found_in_list_output(st._intent_text, st.tool_events)
        and not _calendar_anchor_was_already_persisted(st._intent_text, st.history_session)
        and st._intent_nudge_count < st._MAX_INTENT_NUDGES
        and not st.guide_only
    ):
        st._intent_nudge_count += 1
        reject_round(st)
        logger.info(
            "[agent] rejected fabricated calendar event anchor without a matching find_tasks agenda; nudging round %s",
            st.round_num,
        )
        st.messages.append({
            "role": "system",
            "content": (
                "You wrote a calendar event link (`#event-...`) without "
                "finding that event through the `find_tasks` agenda. "
                "Those links must use real UIDs returned by the calendar tool. "
                "Calendar items are tasks: add, move or delete them with "
                "`change_task` now (its result links them as `#todo-<id>`); "
                "if the date depends on the previous item, use the recent "
                "calendar tool context to resolve it."
            ),
        })
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    if (
        st._artifact_recovery_enabled
        and st._completion_requirements.required_artifacts
        and not st._force_answer
        and not st.tool_blocks
        and st._artifact_completion_nudges >= 3
        and st._artifact_final_response_recoveries < 2
    ):
        _final_candidate_text = (
            st.cleaned_round or st._intent_text or st.round_response
        ).strip()
        if not _final_candidate_text:
            _final_candidate_text = str(st.full_response or "").strip()
        _final_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        _final_missing = tuple(_final_evidence.missing_artifacts)
        if _final_missing and _final_candidate_text:
            st._artifact_final_response_recoveries += 1
            if not st._artifact_mutation_only_mode:
                st._artifact_recovery_relevant_tools = (
                    None if st._relevant_tools is None else set(st._relevant_tools)
                )
            st._artifact_mutation_only_mode = True
            reject_round(st, _final_candidate_text)
            st.messages = _artifact_recovery_messages(
                st.messages,
                st.tool_events,
                _final_missing,
            )
            _missing = ", ".join(_final_missing)
            logger.warning(
                "[agent] final response left required artifacts missing; "
                "entering mutation recovery attempt=%d missing=%s",
                st._artifact_final_response_recoveries,
                _missing,
            )
            yield (
                "data: "
                + json.dumps({
                    "type": "completion_blocked",
                    "reason": "final_response_missing_artifacts",
                    "round": st.round_num,
                    "attempt": st._artifact_final_response_recoveries,
                    "decision": _final_evidence.to_dict(),
                })
                + "\n\n"
            )
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return
    _artifact_outputs_complete = bool(
        st._completion_requirements.required_artifacts
        and EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate().can_complete
    )
    _intent_match = None
    st._looks_like_promise = (
        not st.guide_only
        and (
            not _artifact_outputs_complete
            or st._artifact_finish_nudge_sent
        )
        and st._looks_like_unfinished_action_promise(st._intent_text)
    )


async def answer_promises_and_finish(st):
    """Answer checks: unfinished promises, web reports, empty final retry, done."""
    if st._looks_like_promise and st._intent_nudge_count < st._MAX_INTENT_NUDGES:
        st._intent_nudge_count += 1
        _intent_match = st._INTENT_RE.search(st._intent_text[-600:])
        _matched_phrase = (
            _intent_match.group(0).strip()
            if _intent_match is not None
            else st._intent_text[-180:].strip()
        )
        logger.info(f"[agent] intent-without-action nudge #{st._intent_nudge_count} on round {st.round_num}: {_matched_phrase!r}")
        _lower_phrase = _matched_phrase.lower()
        _answer_promise = bool(re.search(
            r"\b(?:provide|give|state|report|answer|respond|summarize|conclude)\b",
            _lower_phrase,
        ))
        _native_recovery_instruction = (
            _malformed_native_tool_recovery_instruction(
                st._malformed_native_tool_names
            )
        )
        _intent_recovery_instruction = _native_recovery_instruction or (
            "Give the concise final answer now from the evidence already "
            "collected. Do not announce that you will answer, restate the "
            "plan, or ask whether to continue."
            if _answer_promise
            else (
                "Continue now. Either make one materially different, focused "
                "inspect_media or transcribe_media call using a workspace-local "
                "path, or give the concise final answer from the evidence already "
                "collected. Do not restate the plan and do not ask whether to continue."
                if st._local_media_turn and not st._artifact_creation_requested
                else (
                    "DO IT NOW: emit the actual function call this turn. "
                    "If you decided not to do it after all, say so plainly in "
                    "one sentence instead of restating the plan."
                )
            )
        )
        _omission_description = (
            "but ended the turn without giving that answer"
            if _answer_promise
            else "but ended the turn without making the actual tool call"
        )
        st.messages.append({
            "role": "system",
            "content": (
                f"You just wrote: \"{_matched_phrase}\" — {_omission_description}. "
                "The user can "
                "see you announced the action but didn't run it, which "
                "is the most frustrating thing you can do. "
                + _intent_recovery_instruction
            ),
        })
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    if st._looks_like_promise:
        _intent_match = st._INTENT_RE.search(st._intent_text[-600:])
        _matched_phrase = (
            _intent_match.group(0).strip()
            if _intent_match is not None
            else st._intent_text[-180:].strip()
        )
        _guard_message = (
            "The agent stopped because it repeatedly announced a tool "
            "action without making the tool call."
        )
        if st._unattended_native_runtime and not st._unattended_final_nudge_sent:
            st._unattended_final_nudge_sent = True
            st._force_answer = True
            reject_round(st)
            st.messages.append({
                "role": "system",
                "content": (
                    "No user is available in this unattended run. You have "
                    "already had bounded opportunities to continue. Do not call "
                    "or describe more tools. Give the best-supported concise "
                    "answer to the original request from the evidence already "
                    "collected, stating uncertainty briefly."
                ),
            })
            logger.info(
                "[agent] unattended intent nudge cap forced final synthesis"
            )
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return
        logger.warning(
            "[agent] intent-without-action guard exhausted on round %d after %d nudges: %r",
            st.round_num,
            st._intent_nudge_count,
            _matched_phrase,
        )
        yield (
            "data: "
            + json.dumps({
                "type": "intent_nudge_exhausted",
                "reason": "intent_without_action_nudge_cap",
                "message": _guard_message,
                "round": st.round_num,
                "nudges": st._intent_nudge_count,
                "matched": _matched_phrase,
            })
            + "\n\n"
        )
        st.flow = BREAK
        return
    if (
        not st.tool_blocks
        and st._web_search_completed
        and not st._force_answer
        and _web_model_reports_insufficient_evidence(st.cleaned_round)
        and st._qwen38_tool_router
        and st._web_evidence_recovery_rounds < 2
    ):
        st._web_evidence_recovery_rounds += 1
        reject_round(st)
        st.cleaned_round = ""
        st.round_response = ""
        instruction = st._web_execution_budget.instruction()
        st.messages.append({"role": "system", "content": instruction})
        logger.info("[agent] web evidence recovery stage=%d", st._web_evidence_recovery_rounds)
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    _no_answer_text = not _visible_response_text(st.cleaned_round)
    _rounds_left = st._round_limit is None or st.round_num < st._round_limit
    if (
        not st.tool_blocks
        and _no_answer_text
        and st.review_source != "lookout"
        and st._unreadable_dropped_round != st.round_num
        and not _empty_final_retry_off()
    ):
        _chained = st._reasoning_only_round == st.round_num - 1
        _length = st._round_finish_reason == "length"
        st._reasoning_only_streak = st._reasoning_only_streak + 1 if _chained else 1
        st._reasoning_only_lengths = (st._reasoning_only_lengths if _chained else 0) + int(_length)
        st._reasoning_only_round = st.round_num
        if st._reasoning_only_streak <= AGENT_REASONING_ONLY_CONTINUATIONS_MAX and _rounds_left:
            st._empty_final_thinking_off = _length and st._reasoning_only_lengths >= 2
            logger.info(
                "[agent] round %s ended with reasoning only (reasoning_chars=%d finish=%s); "
                "continuing %d of %d, thinking %s",
                st.round_num, len(st.round_reasoning or ""), st._round_finish_reason or "-",
                st._reasoning_only_streak, AGENT_REASONING_ONLY_CONTINUATIONS_MAX,
                "off" if st._empty_final_thinking_off else "on",
            )
            _answer_only = st._force_answer or not st._tool_names_sent
            if _answer_only:
                _note = REASONING_LENGTH_ANSWER_INSTRUCTION if _length else REASONING_ONLY_ANSWER_INSTRUCTION
            else:
                _note = REASONING_LENGTH_CONTINUE_INSTRUCTION if _length else REASONING_ONLY_CONTINUE_INSTRUCTION
            st.messages.append({"role": "system", "content": _note})
            yield format_sse({"type": "agent_step", "stage": "reasoning_continue", "round": st.round_num + 1})
            st.flow = CONTINUE
            return
        if st._reasoning_only_streak > AGENT_REASONING_ONLY_CONTINUATIONS_MAX:
            logger.warning("[agent] round %s: %d reasoning-only rounds in a row; ending the turn",
                           st.round_num, st._reasoning_only_streak)
            yield format_sse({"type": "reasoning_stall", "rounds": st._reasoning_only_streak,
                              "round": st.round_num})
    if (
        not st.tool_blocks
        and st.tool_events
        and not _no_answer_text
        and not st._thin_final_retry_sent
        and st._interactive_chat_turn
        and _thin_final_reply(st.full_response)
        and _rounds_left
        and not _empty_final_retry_off()
    ):
        st._thin_final_retry_sent = True
        logger.info("[agent] round %s ended with a thin answer after tools; asking once for the report",
                    st.round_num)
        st.messages.append({"role": "system", "content": THIN_FINAL_REPORT_INSTRUCTION})
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    # The turn would end with only draft renders of a visual, or with several new Gallery items from one
    # source (structured effects, not answer text): one reminder round
    if (
        not st.tool_blocks
        and st.tool_events
        and not _no_answer_text
        and not getattr(st, "_draft_reminder_sent", False)
        and _rounds_left
    ):
        from src.tools.impl.visuals import turn_end_reminder
        _draft_note = turn_end_reminder(st.tool_events)
        if _draft_note:
            st._draft_reminder_sent = True
            logger.info("[agent] round %s ended with draft or duplicate visuals; one reminder round", st.round_num)
            st.messages.append({"role": "system", "content": _draft_note})
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return
    if (
        not st.tool_blocks
        and st._round_finish_reason == "length"
        and not _no_answer_text
        and st.review_source != "lookout"
        and getattr(st, "_length_continuations", 0) < AGENT_LENGTH_CONTINUATIONS_MAX
        and (st._round_limit is None or st.round_num < st._round_limit)
    ):
        st._length_continuations = getattr(st, "_length_continuations", 0) + 1
        st._cut_part = max((i for i, t in enumerate(st.round_texts) if str(t or "").strip()), default=None)
        logger.info("[agent] round %s hit the output cap; continuing (%d of %d)", st.round_num,
                    st._length_continuations, AGENT_LENGTH_CONTINUATIONS_MAX)
        st.messages.append({"role": "assistant",
                            "content": _visible_response_text(st.cleaned_round) or st.cleaned_round})
        st.messages.append({"role": "system", "content": LENGTH_CONTINUE_INSTRUCTION})
        yield format_sse({"type": "agent_step", "stage": LENGTH_CONTINUE_STAGE, "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    if not st.tool_blocks:
        if (st._lk_chat_turn and not st._lk_closing_round
                and (st._round_limit is None or st.round_num < st._round_limit)):
            try:
                from src.lookout import core as _lookout
                st._lk_close = _lookout.closing_pending(st.session_id, delivered=st._lookout_live_taken)
            except Exception as _lk_exc:
                logger.debug("[agent] Lookout closing round not checked: %s", _lk_exc)
                st._lk_close = False
            if st._lk_close:
                st._lk_closing_round = st.round_num + 1
                st.messages.append({"role": "assistant",
                                 "content": _visible_response_text(st.cleaned_round) or st.cleaned_round})
                st.full_response += "\n\n"
                st._held_round = st._lk_closing_round
                st._before_held = st.full_response
                yield format_sse({"type": "agent_step", "stage": "lookout_closing", "round": st.round_num + 1, "lookout_closing": True})
                st.flow = CONTINUE
                return
        st.flow = BREAK
        return
