"""After a round's tools: terminal answers, nudges, stall guards."""

import contextlib
import json
import logging
import re
from core.jsonutil import loads_or
from core.sse import format_sse
from src.agent import helper_guard
from src.agent.evidence import EvidenceLedger
from src.agent.loop_artifacts import (
    _artifact_acquisition_recovery_messages, _artifact_calls_are_verification_only,
    _artifact_has_current_inspection, _artifact_recovery_messages, _failed_workspace_mutation_attempts,
    _workspace_mutation_tool_block,
)
from src.agent.loop_common import _is_calendar_read, _resolved_tool_event_name
from src.agent.loop_reply_text import (
    _looks_like_agent_reasoning_preamble, _looks_like_ody_qwen_leaked_tool_text,
    _substantive_answer_after_failed_tools,
)
from src.agent.loop_requests import (
    _failed_tool_round_limit, _terminal_agent_turn, _TUI_LOCAL_INSPECTION_TOOL_CALL_CAP,
    _TUI_LOCAL_NETWORK_TOOL_CALL_CAP,
)
from src.agent.loop_results import _append_tool_results, _apply_result_spills, _fit_round_results_to_room
from src.agent.loop_results import _visual_image_count
from src.agent.loop_summaries import (
    _latest_email_action_needs_followup, _ody_qwen_terminal_tool_summary, _tui_verified_coding_summary,
)
from src.agent.loop_tool_calls import _resolved_value_locks_from_tool_events
from src.agent.loop_tool_surface import (
    _allow_visual_tool_evidence_for_model, _contract_allows_single_action_terminal,
    _post_finish_inspection_should_converge,
)
from src.agent.loop_turn_state import BREAK, CONTINUE
from src.agent.loop_web import (
    _tool_call_signature, _tool_result_signature, _web_fetch_pagination_signature,
    _web_search_output_has_answer_evidence,
)
from src.constants import AGENT_FAILED_ROUND_HARD_CAP, TOOL_QUIET_EXIT_KEY, TOOL_ROOM_SPILL_REASON
from core.tool_outcome import failure_kind
from src.models.reasoning_effort import (
    is_ninfer_route, ninfer_vision as _ninfer_vision, replay_thinking,
)
from src.models.text_helpers import strip_closed_think_blocks
from src.tools import budget as _tool_budget
from src.tools.types import ToolBlock
from src.trust.capabilities import tool_result_is_successful

logger = logging.getLogger("src.agent.loop")


def _failure_signature(record: dict) -> str:
    """Same call (tool + normalised arguments) failing the same way (failure kind / exit code)."""
    result = record.get("result") if isinstance(record.get("result"), dict) else {}
    kind = str(result.get("failure_kind") or "").strip().lower() or f"exit {result.get('exit_code')}"
    return f"{_tool_call_signature(record.get('tool_name') or '', record.get('content') or '')}|{kind}"


async def after_tools_terminal(st):
    """After tools: budgets, failed tools, terminal answers."""
    if (st._round_refused_flags and all(st._round_refused_flags)
            and str(st.cleaned_round or "").strip() and st.round_texts
            and st.round_texts[-1] == st.cleaned_round):
        # all-refused round text leaves the answer once a later round answers (stays shown)
        st._pending_refused_round_drops.append((len(st.round_texts) - 1, st.cleaned_round, st.round_num))
    _required_surface = set(getattr(st.turn_contract, "required", ()) or ())
    _read_only_email_terminal_eligible = bool(_required_surface) and _required_surface.issubset({
        "search_emails", "read_email",
        "mcp__email__search_emails", "mcp__email__read_email",
    })
    if st._qwen_terminal_summary_completed and (
        st._deterministic_terminal_eligible or _read_only_email_terminal_eligible
    ):
        logger.info("[agent] completed compact-router turn from deterministic terminal summary")
        st.flow = BREAK
        return

    if st.local_network_budget_hit or st.local_inspection_budget_hit:
        _local_cap = (
            _TUI_LOCAL_NETWORK_TOOL_CALL_CAP
            if st.local_network_budget_hit
            else _TUI_LOCAL_INSPECTION_TOOL_CALL_CAP
        )
        _local_reason = (
            "local_network_tool_budget"
            if st.local_network_budget_hit
            else "local_inspection_tool_budget"
        )
        _local_subject = (
            "local network inspection"
            if st.local_network_budget_hit
            else "read-only workspace inspection"
        )
        logger.info(
            "[agent] TUI %s tool cap reached (%d); forcing synthesis",
            _local_subject,
            _local_cap,
        )
        yield (
            "data: "
            + json.dumps({
                "type": "loop_breaker_triggered",
                "reason": _local_reason,
                "message": (
                    f"{_local_subject.capitalize()} reached its tool-call budget; "
                    "the agent is now synthesizing from the evidence collected."
                ),
                "round": st.round_num,
                "used": st.total_tool_calls,
                "limit": _local_cap,
            })
            + "\n\n"
        )
        st._force_answer = True
        st.messages.append({
            "role": "system",
            "content": (
                f"The {_local_subject} budget is reached. Do not call "
                "any more tools. Give the best precise answer from the host "
                "evidence already collected; state what remains uncertain."
            ),
        })
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return

    if st.budget_hit:
        st.flow = BREAK
        return

    if st._awaiting_user:
        st.flow = BREAK
        return

    st._failed_tool_completion_decision = None
    if _substantive_answer_after_failed_tools(st.cleaned_round, st.tool_result_records):
        if st._artifact_recovery_enabled and not st._force_answer:
            _failed_tail_evidence = EvidenceLedger.from_tool_events(
                st.tool_events,
                st._completion_requirements,
            ).evaluate()
            _failed_tail_missing = tuple(
                _failed_tail_evidence.missing_artifacts
            )
            if _failed_tail_missing and st._artifact_completion_nudges < 3:
                st._artifact_completion_nudges += 1
                if not st._artifact_mutation_only_mode:
                    st._artifact_recovery_relevant_tools = (
                        None if st._relevant_tools is None else set(st._relevant_tools)
                    )
                st._artifact_mutation_only_mode = True
                st.messages = _artifact_recovery_messages(
                    st.messages,
                    st.tool_events,
                    _failed_tail_missing,
                )
                _missing = ", ".join(_failed_tail_missing)
                logger.warning(
                    "[agent] failed trailing tool left required artifacts missing; "
                    "entering mutation recovery attempt=%d missing=%s",
                    st._artifact_completion_nudges,
                    _missing,
                )
                yield (
                    "data: "
                    + json.dumps({
                        "type": "completion_blocked",
                        "reason": "failed_trailing_tool_missing_artifacts",
                        "round": st.round_num,
                        "attempt": st._artifact_completion_nudges,
                        "decision": _failed_tail_evidence.to_dict(),
                    })
                    + "\n\n"
                )
                yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                st.flow = CONTINUE
                return
            if not _failed_tail_evidence.can_complete:
                st._failed_tool_completion_decision = _failed_tail_evidence
        if st._failed_tool_completion_decision is None:
            logger.info(
                "[agent] preserving substantive answer after failed trailing tool batch"
            )
            st.flow = BREAK
            return

    if (
        st._post_effectful_mutation_done
        and st._post_edit_verification_required
        and not st._post_edit_verification_completed
        and not st._post_edit_verification_nudge_sent
    ):
        st._post_edit_verification_nudge_sent = True
        # after the edit's own result, which the model must see
        st._after_results_note = {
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
        }

    if (
        st._post_effectful_mutation_done
        and st._post_edit_verification_completed
        and st._workspace_mutation_completion_authorized
        and (st._deterministic_terminal_eligible or st._tui_local_execution_turn)
    ):
        if st._tui_local_execution_turn or st._qwen38_tool_router:
            st.full_response = _tui_verified_coding_summary(st.tool_events)
            st._verified_coding_summary_emitted = True
            yield format_sse({"type": "final_response", "content": st.full_response})
        elif not st.full_response.strip() or st.full_response.strip().startswith("```"):
            _verification_output = ""
            for _event in reversed(st.tool_events):
                if _resolved_tool_event_name(_event) != "host_shell":
                    continue
                _verification_output = str(_event.get("output") or "").strip()
                if _verification_output:
                    break
            st.full_response = (
                "Done. Verification output:\n" + _verification_output[:2000]
                if _verification_output
                else "Done."
            )
            yield 'data: ' + json.dumps({"delta": st.full_response}) + '\n\n'
        logger.info("[agent] completed verified workspace mutation")
        st.flow = BREAK
        return

    if st._qwen_skills_tool_completed and not st._qwen_skills_unlocked_tools and st._deterministic_terminal_eligible:
        if not st.full_response.strip():
            st.full_response = st._qwen_skills_terminal_summary or "Done."
            yield 'data: ' + json.dumps({"delta": st.full_response}) + '\n\n'
        logger.info("[agent] completed explicit skills listing")
        st.flow = BREAK
        return

    if (
        st._qwen_explicit_effectful_completed
        and st._deterministic_terminal_eligible
        and _contract_allows_single_action_terminal(st.turn_contract)
    ):
        if st._calendar_effect_anchor and f"#event-" not in st.full_response:
            st.full_response = (st.full_response.rstrip() + st._calendar_effect_anchor).strip()
            if st.round_texts:
                st.round_texts[-1] = (str(st.round_texts[-1] or "").rstrip() + st._calendar_effect_anchor).strip()
        _replace_effectful_response = (
            not st.full_response.strip()
            or _looks_like_agent_reasoning_preamble(st.full_response)
            or _looks_like_ody_qwen_leaked_tool_text(st.full_response)
        )
        if _replace_effectful_response:
            _had_effectful_response = bool(st.full_response.strip())
            st.full_response = ("Done." + st._calendar_effect_anchor).strip()
            if st._calendar_effect_anchor and st.round_texts:
                st.round_texts[-1] = st.full_response
            if _had_effectful_response:
                yield 'data: ' + json.dumps({"type": "final_response", "content": st.full_response}) + '\n\n'
            else:
                yield 'data: ' + json.dumps({"delta": st.full_response}) + '\n\n'
        logger.info("[agent] completed explicit compact-router create/add")
        st.flow = BREAK
        return

    if st._compact_memory_list_turn and st._memory_listing_summary and st._deterministic_terminal_eligible:
        st.full_response = st._memory_listing_summary
        yield 'data: ' + json.dumps({"delta": st.full_response}) + '\n\n'
        logger.info("[agent] completed compact memory listing from deterministic tool output")
        st.flow = BREAK
        return

    if (
        st._native_document_tool_completed
        and st._deterministic_terminal_eligible
        and _contract_allows_single_action_terminal(st.turn_contract)
    ):
        if not st.full_response.strip() or st.full_response.strip().startswith("```"):
            st.full_response = "Done."
            yield 'data: ' + json.dumps({"delta": "Done."}) + '\n\n'
        logger.info("[agent] document tool completed after successful document mutation")
        st.flow = BREAK
        return

    if (
        st._ody_qwen_finetune_model
        or st._qwen38_tool_router
    ) and st._ody_notes_tool_completed and st._deterministic_terminal_eligible:
        if _latest_email_action_needs_followup(st._last_user, st.tool_result_records):
            logger.info("[agent] latest-email action locator completed; continuing for action")
            pass
        elif any(record.get("tool_name") == "web_search" for record in st.tool_result_records or []):
            logger.info("[agent] web_search completed; continuing for synthesis/recovery")
            pass
        elif any(
            _is_calendar_read(record.get("tool_name"), record.get("content"))
            for record in st.tool_result_records or []
        ):
            logger.info("[agent] find_tasks agenda completed; continuing for synthesis")
            pass
        else:
            _completed_summary = ""
            for _record in reversed(st.tool_result_records or []):
                if _record.get("tool_name") == "web_search":
                    continue
                _completed_summary = _ody_qwen_terminal_tool_summary({
                    "tool": _record.get("tool_name"),
                    "desc": _record.get("desc"),
                    "command": _record.get("content"),
                    "output": (
                        (_record.get("result") or {}).get("output")
                        or (_record.get("result") or {}).get("response")
                        or (_record.get("result") or {}).get("results")
                        or (_record.get("result") or {}).get("content")
                        or _record.get("text")
                        or ""
                    ),
                })
                if _completed_summary:
                    break
            if _completed_summary and st.full_response.strip() != _completed_summary:
                st.full_response = _completed_summary
                yield format_sse({"type": "final_response", "content": st.full_response})
            if _completed_summary:
                logger.info("[agent] completed from deterministic tool output")
                st.flow = BREAK
                return
            logger.info("[agent] tool succeeded without a terminal answer; continuing for synthesis")

    if st._artifact_finish_post_correction_tool_used and st.tool_results:
        st._force_answer = True
        st.messages.append({
            "role": "system",
            "content": (
                "The bounded post-correction verification is complete. Do not call "
                "more tools or make more edits; give the concise final response now."
            ),
        })

    _paged = [i for i, rec in enumerate(st.tool_result_records)
              if isinstance(rec.get("result"), dict) and rec["result"].get(_tool_budget.PAGED_RESULT_KEY)]
    _apply_result_spills(
        _tool_budget.enforce_step_budget(
            st.tool_result_texts, keep=_paged,
            budget=_tool_budget.for_window(st._initial_route_context_length or 0, st._tool_budget_prompt_tokens)),
        st.tool_results, st.tool_result_texts, st.tool_result_records, st._tool_result_events)
    try:
        _apply_result_spills(
            _fit_round_results_to_room(
                st.messages, st.endpoint_url, st.model, st.round_response, st.round_reasoning, st.converted_calls,
                st.tool_result_texts, st.tool_result_records, _paged, st._last_route_tools),
            st.tool_results, st.tool_result_texts, st.tool_result_records, st._tool_result_events,
            reason=TOOL_ROOM_SPILL_REASON)
    except Exception:
        logger.debug("room spill failed", exc_info=True)
    st._ninfer_round = is_ninfer_route(st.endpoint_url, st.model)


async def after_tools_followup(st):
    """After tools: append results, evidence repair, artifact finish nudges."""
    _unmasked = getattr(st, "_round_unmasked", None)
    _append_tool_results(st.messages,
                         _unmasked[1] if _unmasked and _unmasked[0] == st.round_num else st.round_response,
                         st.converted_calls,
                         st.tool_results, st.tool_result_texts, st.used_native, st.round_num,
                         round_reasoning=st.round_reasoning,
                         tool_result_records=st.tool_result_records,
                         preserve_all_reasoning_content=(
                             "deepseek" in str(st._round_actual_model or "").lower()
                             or "deepseek" in str(st.requested_model or "").lower()
                             or str(st._round_actual_endpoint_id or "").lower() == "flashteach"
                         ),
                         allow_visual_evidence=_allow_visual_tool_evidence_for_model(st._round_actual_model),
                         ninfer_route=st._ninfer_round,
                         ninfer_vision=st._ninfer_round and _ninfer_vision(st.endpoint_url, st.model),
                         keep_thinking=replay_thinking(st.endpoint_url, st.model),
                         dropped_calls=getattr(st, "dropped_calls", None),
                         round_notes=getattr(st, "round_notes", None))
    if getattr(st, "_after_results_note", None):
        st.messages.append(st._after_results_note)
        st._after_results_note = None
    if (st._ninfer_round and st._interactive_chat_turn and st.session_id and not st._awaiting_user
            and _visual_image_count(st.tool_result_records) and not _ninfer_vision(st.endpoint_url, st.model)
            and _image_guard_on()):
        async with contextlib.aclosing(_image_guard_card(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        st.flow = BREAK
        return
    if (
        st._failed_tool_completion_decision is not None
        and st._evidence_repair_rounds < 2
    ):
        st._evidence_repair_rounds += 1
        _missing = ", ".join(
            st._failed_tool_completion_decision.missing_artifacts
        )
        yield (
            "data: "
            + json.dumps({
                "type": "completion_blocked",
                "round": st.round_num,
                "attempt": st._evidence_repair_rounds,
                "decision": st._failed_tool_completion_decision.to_dict(),
            })
            + "\n\n"
        )
        st.messages.append({
            "role": "system",
            "content": (
                "The trailing tool failed and the task is not complete. "
                + (
                    f"Required artifact evidence is still missing for: {_missing}. "
                    if _missing
                    else "The completion contract is still unsatisfied. "
                )
                + "Repair the failed command or use a different concrete tool "
                "approach, create the required artifact, and verify it. Do not "
                "stop at planning prose."
            ),
        })

    _post_finish_evidence = EvidenceLedger.from_tool_events(
        st.tool_events,
        st._completion_requirements,
    ).evaluate()
    if _post_finish_inspection_should_converge(
        finish_nudge_sent=st._artifact_finish_nudge_sent,
        correction_seen=st._artifact_finish_correction_seen,
        force_answer=st._force_answer,
        verification_only=_artifact_calls_are_verification_only(st.tool_blocks),
        current_inspection=_artifact_has_current_inspection(
            st.tool_events,
            st._completion_requirements.required_artifacts,
        ),
        can_complete=_post_finish_evidence.can_complete,
    ):
        st._artifact_finish_convergence_sent = True
        st._force_answer = True
        st.messages.append({
            "role": "system",
            "content": (
                "The requested artifact exists and has now been inspected again "
                "after the finish check, but no correction was made. Do not call "
                "more tools or retry alternate preview URLs. Give the concise "
                "final response now."
            ),
        })
        logger.info(
            "[agent] post-finish inspection made no correction; forcing final synthesis"
        )
        yield (
            "data: "
            + json.dumps({
                "type": "artifact_finish_after_reinspection",
                "round": st.round_num,
            })
            + "\n\n"
        )
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return

    if (
        st._artifact_finish_nudge_sent
        and st._artifact_finish_correction_seen
        and not st._artifact_finish_convergence_sent
        and _artifact_has_current_inspection(
            st.tool_events,
            st._completion_requirements.required_artifacts,
        )
        and EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate().can_complete
    ):
        st._artifact_finish_convergence_sent = True
        st._force_answer = True
        st.messages.append({
            "role": "system",
            "content": (
                "Your one evidence-based artifact correction succeeded and the "
                "corrected artifact has now been inspected. Do not call more tools "
                "or continue polishing. Give the concise final response now."
            ),
        })
        logger.info(
            "[agent] corrected artifact re-previewed; forcing final synthesis"
        )
        yield (
            "data: "
            + json.dumps({
                "type": "artifact_finish_after_verified_correction",
                "round": st.round_num,
            })
            + "\n\n"
        )
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return

    if (
        st._artifact_recovery_enabled
        and not st._force_answer
        and not st._artifact_finish_nudge_sent
        and _artifact_has_current_inspection(
            st.tool_events,
            st._completion_requirements.required_artifacts,
        )
        and EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate().can_complete
    ):
        st._artifact_finish_nudge_sent = True
        st.messages.append({
            "role": "system",
            "content": (
                "The requested artifact now exists and has been inspected after "
                "its latest edit. If it meets the request, finish now with a concise "
                "summary. If the inspection revealed a concrete defect, make only "
                "one evidence-based correction, verify that correction, and finish. "
                "Do not keep polishing or recreate the artifact without new evidence."
            ),
        })
        logger.info(
            "[agent] current artifact inspection triggered one-shot finish nudge"
        )
        yield (
            "data: "
            + json.dumps({
                "type": "artifact_finish_nudge",
                "round": st.round_num,
                "reason": "artifact_complete_and_currently_inspected",
            })
            + "\n\n"
        )
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return

    if (
        st._artifact_recovery_enabled
        and not st._force_answer
        and st.tool_result_records
        and any(
            isinstance(record, dict)
            and str(record.get("tool_name") or "") in {"bash", "python"}
            and isinstance(record.get("result"), dict)
            and "ad-hoc HTTP" in str(record["result"].get("error") or record["result"].get("output") or "")
            for record in st.tool_result_records
        )
    ):
        _wrong_tool_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        _wrong_tool_missing = tuple(_wrong_tool_evidence.missing_artifacts)
        if _wrong_tool_missing and st._artifact_completion_nudges < 3:
            st._artifact_completion_nudges += 1
            if not st._artifact_mutation_only_mode:
                st._artifact_recovery_relevant_tools = (
                    None if st._relevant_tools is None else set(st._relevant_tools)
                )
            _source_locks = _resolved_value_locks_from_tool_events(st.tool_events)
            _available_tools = set(st._artifact_recovery_relevant_tools or st._relevant_tools or ())
            _native_source_tools = (
                {"web_fetch", "web_search"}
                & _available_tools
            )
            _needs_native_acquisition = bool(
                not _source_locks
                and _native_source_tools
                and re.search(
                    r"https?://|\b(?:pdf|paper|report|source|web|online)\b",
                    st._last_user,
                    re.IGNORECASE,
                )
            )
            if _needs_native_acquisition:
                st._artifact_acquisition_recovery_active = True
                st._artifact_mutation_only_mode = False
                st._relevant_tools = set(_native_source_tools)
                st.messages = _artifact_acquisition_recovery_messages(
                    st.messages,
                    st.tool_events,
                    _wrong_tool_missing,
                    user_text=st._last_user,
                )
                st._reason = "artifact_native_acquisition_required"
            else:
                st._artifact_acquisition_recovery_active = False
                st._artifact_mutation_only_mode = True
                st.messages = _artifact_recovery_messages(
                    st.messages,
                    st.tool_events,
                    _wrong_tool_missing,
                )
                st._reason = "artifact_wrong_tool_http"
            _missing = ", ".join(_wrong_tool_missing)
            logger.warning(
                "[agent] artifact task used blocked ad-hoc HTTP; "
                "redirecting to %s attempt=%d missing=%s",
                st._reason,
                st._artifact_completion_nudges,
                _missing,
            )
            yield (
                "data: "
                + json.dumps({
                    "type": "completion_blocked",
                    "reason": st._reason,
                    "round": st.round_num,
                    "attempt": st._artifact_completion_nudges,
                    "decision": _wrong_tool_evidence.to_dict(),
                })
                + "\n\n"
            )
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return

    if (
        st._artifact_recovery_enabled
        and not st._force_answer
        and st.tool_result_records
        and any(
            tool_result_is_successful(record.get("result"))
            and _workspace_mutation_tool_block(ToolBlock(
                str(record.get("tool_name") or ""),
                str(record.get("content") or ""),
            ))
            for record in st.tool_result_records
            if isinstance(record, dict)
        )
    ):
        _post_mutation_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        _post_mutation_missing = tuple(
            _post_mutation_evidence.missing_artifacts
        )
        if _post_mutation_missing and st._artifact_completion_nudges < 3:
            st._artifact_completion_nudges += 1
            if not st._artifact_mutation_only_mode:
                st._artifact_recovery_relevant_tools = (
                    None if st._relevant_tools is None else set(st._relevant_tools)
                )
            st._artifact_mutation_only_mode = True
            st.messages = _artifact_recovery_messages(
                st.messages,
                st.tool_events,
                _post_mutation_missing,
            )
            _missing = ", ".join(_post_mutation_missing)
            logger.warning(
                "[agent] partial artifact mutation left required artifacts missing; "
                "entering mutation recovery attempt=%d missing=%s",
                st._artifact_completion_nudges,
                _missing,
            )
            yield (
                "data: "
                + json.dumps({
                    "type": "completion_blocked",
                    "reason": "partial_artifact_mutation",
                    "round": st.round_num,
                    "attempt": st._artifact_completion_nudges,
                    "decision": _post_mutation_evidence.to_dict(),
                })
                + "\n\n"
            )
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return

    if (
        st._artifact_recovery_enabled
        and not st._force_answer
        and st._round_limit is not None
        and st.round_num >= st._round_limit - 1
        and not st._artifact_mutation_only_mode
        and any(
            event.get("exit_code") == 0
            for event in st.tool_events
            if isinstance(event, dict)
        )
    ):
        _round_budget_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        _round_budget_missing = tuple(
            _round_budget_evidence.missing_artifacts
        )
        if _round_budget_missing:
            st._artifact_completion_nudges += 1
            st._artifact_recovery_relevant_tools = (
                None if st._relevant_tools is None else set(st._relevant_tools)
            )
            st._artifact_acquisition_recovery_active = False
            st._artifact_mutation_only_mode = True
            st.messages = _artifact_recovery_messages(
                st.messages,
                st.tool_events,
                _round_budget_missing,
            )
            _missing = ", ".join(_round_budget_missing)
            logger.warning(
                "[agent] reserving final artifact round for workspace mutation "
                "missing=%s",
                _missing,
            )
            yield (
                "data: "
                + json.dumps({
                    "type": "completion_blocked",
                    "reason": "artifact_round_budget_reserved",
                    "round": st.round_num,
                    "attempt": st._artifact_completion_nudges,
                    "decision": _round_budget_evidence.to_dict(),
                })
                + "\n\n"
            )
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return


async def after_tools_nudges(st):
    """After tools: web / edit recovery nudges, failed mutation guards."""
    from src.agent import approval_guard as _approval_guard
    _breaker = _approval_guard.breaker_note(st)
    if _breaker:
        st.messages.append({"role": "system", "content": _breaker})
    if not st._web_nudge_sent and any(
        record.get("tool_name") == "web_search"
        or (record.get("tool_name") == "web_fetch" and st._web_search_completed)
        for record in st.tool_result_records
    ):
        st._web_nudge_sent = True
        _context_note = ""
        if st._web_search_queries:
            _context_note = (
                " Your web_search queries this turn: "
                + "; ".join(dict.fromkeys(q for q in st._web_search_queries if q)) + "."
            )
        _missing_evidence_note = ""
        if (
            st._last_web_search_output
            and not _web_search_output_has_answer_evidence(
                st._web_search_user_text,
                st._last_web_search_output,
            )
        ):
            _missing_evidence_note = (
                " The returned results do not yet contain the exact value/unit "
                "the user asked for. Do not summarize a partial local-currency "
                "or off-unit value as the answer; either call web_search once "
                "with better terms for the missing value/conversion, or say "
                "what evidence is missing."
            )
        st.messages.append({
            "role": "system",
            "content": (
                "You just received web_search results as untrusted evidence. "
                "Answer the user's question now in concise prose using the "
                "useful snippets or fetched page content. If the results are "
                "off-topic or do not contain the answer, either call web_search "
                "once with better terms or say that the search did not provide "
                "enough clear evidence. For product, hardware, software, launch, "
                "or release questions, explicitly distinguish announced/revealed "
                "dates from release/ship/availability dates; a future release is "
                "not current or available yet."
                f"{_context_note}{_missing_evidence_note} Do not output the raw source list or "
                "the web_search wrapper."
            ),
        })

    if (
        not st._edit_failure_recovery_sent
        and any(
            record.get("tool_name") == "edit_file"
            and not tool_result_is_successful(record.get("result") or {})
            and any(marker in str(
                (record.get("result") or {}).get("output")
                or (record.get("result") or {}).get("error")
                or ""
            ).lower() for marker in ("old_string not found", "old_string required", "new_string required"))
            for record in st.tool_result_records
        )
    ):
        st._edit_failure_recovery_sent = True
        for record in st.tool_result_records:
            if record.get("tool_name") != "edit_file":
                continue
            _edit_args = loads_or(str(record.get("content") or ""), {})
            st._failed_edit_recovery_path = str(_edit_args.get("path") or "").strip()
            if st._failed_edit_recovery_path:
                break
        st.messages.append({
            "role": "system",
            "content": (
                "The edit failed because its arguments did not match the edit_file "
                "contract. Recover once: call read_file for the same path if needed, "
                "then call edit_file with JSON containing path, exact old_string, "
                "and new_string. Never use content as an edit_file argument and do "
                "not repeat the failed arguments."
            ),
        })

    _result_batch_successful = bool(st.tool_result_records) and all(
        tool_result_is_successful(record.get("result") or {})
        for record in st.tool_result_records
    )
    _result_sig = (
        _tool_result_signature(st.tool_result_records)
        if _result_batch_successful
        else ""
    )
    _real_text_after_tools = strip_closed_think_blocks(st.cleaned_round).strip()
    if _result_sig and _result_sig == st._last_tool_result_sig and not _real_text_after_tools:
        st._unchanged_tool_result_rounds += 1
    else:
        st._unchanged_tool_result_rounds = 0
    st._last_tool_result_sig = _result_sig
    _round_pagination_sigs = {
        _sig
        for _sig in (
            _web_fetch_pagination_signature(record)
            for record in st.tool_result_records
        )
        if _sig
    }
    for st._sig in _round_pagination_sigs:
        st._web_fetch_pagination_counts[st._sig] += 1
    st._runaway_pagination_sig = next(
        (
            _sig
            for _sig in _round_pagination_sigs
            if st._web_fetch_pagination_counts[_sig] >= 3
        ),
        "",
    )
    # failed-round count, one rule (core.tool_outcome.failure_kind). Held calls (plan first, approval, refused
    # tool request, plan asked again) never count; bad arguments and transient failures (timeout, unreachable
    # host) leave the count as it was. A quiet bash exit 1 is an answer.
    _round = [(r, failure_kind(r.get("result") or {}), (r.get("result") or {}).get(TOOL_QUIET_EXIT_KEY) is True)
              for r in (st.tool_result_records if isinstance(st.tool_result_records, list) else [])]
    _ran = [(r, k, q) for r, k, q in _round if k != "held"]
    _counted = [(r, k, q) for r, k, q in _ran if k not in ("input", "transient")]
    _neutral_only = bool(_ran) and not _counted
    _all_tool_results_failed = bool(_counted) and all(k == "hard" and not q for _r, k, q in _counted)
    _round_all_failed = bool(_ran) and all(k not in ("ok", "partial") and not q for _r, k, q in _ran)
    st._failed_round_streak = (getattr(st, "_failed_round_streak", 0) or 0) + 1 if _round_all_failed else 0
    _failed_mutation_attempts = _failed_workspace_mutation_attempts(
        st.tool_blocks,
        st.tool_result_records,
    )
    if (
        st._artifact_recovery_enabled
        and _failed_mutation_attempts
        and not _all_tool_results_failed
    ):
        st._artifact_failed_mutation_attempts += _failed_mutation_attempts
    elif st._artifact_recovery_enabled and any(
        _workspace_mutation_tool_block(block)
        and tool_result_is_successful(record.get("result") or {})
        for block, record in zip(st.tool_blocks, st.tool_result_records)
    ):
        st._artifact_failed_mutation_attempts = 0
    if _all_tool_results_failed:
        st._failed_tool_rounds += 1
        _sigs = {_failure_signature(r) for r, _k, _q in _counted}
        _seen = getattr(st, "_failed_round_sigs", None)
        if _seen is None:
            _seen = st._failed_round_sigs = set()
        if _sigs & _seen:
            st._repeated_failed_rounds = (getattr(st, "_repeated_failed_rounds", 0) or 0) + 1
        _seen |= _sigs
        if (
            st._artifact_recovery_enabled
            and any(
                _workspace_mutation_tool_block(block)
                for block in st.tool_blocks
            )
        ):
            st._artifact_failed_mutation_batches += 1
    elif not _neutral_only:
        st._failed_tool_rounds = 0
        st._repeated_failed_rounds = 0
    if (
        st._artifact_failed_mutation_attempts >= 3
        and not st._force_answer
    ):
        st._force_answer = True
        logger.warning(
            "[agent] mixed artifact mutation failures reached %d; forcing final answer",
            st._artifact_failed_mutation_attempts,
        )
        yield (
            "data: "
            + json.dumps({
                "type": "loop_breaker_triggered",
                "reason": "mixed_artifact_mutation_failures",
                "message": (
                    "Several artifact mutations failed despite other tool calls "
                    "returning results, so the agent is being asked to finish "
                    "instead of continuing a mixed recovery loop."
                ),
                "round": st.round_num,
                "failed_attempts": st._artifact_failed_mutation_attempts,
            })
            + "\n\n"
        )
        st.messages.append({
            "role": "system",
            "content": (
                "Several attempts to create or convert the required artifact "
                "failed. Stop probing and do not retry package installation or "
                "the same conversion. Give a concise truthful result based on "
                "the evidence already gathered."
            ),
        })
    st._failed_round_limit = _failed_tool_round_limit(st.client_runtime_context)
    st._failed_round_count = (st._failed_tool_rounds if _terminal_agent_turn(st.client_runtime_context)
                              else getattr(st, "_repeated_failed_rounds", 0) or 0)
    if (
        st._artifact_failed_mutation_batches >= 6
        and not st._force_answer
    ):
        st._force_answer = True
        logger.warning(
            "[agent] cumulative artifact mutation failures reached %d; forcing final answer",
            st._artifact_failed_mutation_batches,
        )
        yield (
            "data: "
            + json.dumps({
                "type": "loop_breaker_triggered",
                "reason": "cumulative_artifact_mutation_failures",
                "message": (
                    "Repeated materially different artifact mutations failed, "
                    "so the agent is being asked to finish instead of consuming "
                    "more retries."
                ),
                "round": st.round_num,
                "failed_batches": st._artifact_failed_mutation_batches,
            })
            + "\n\n"
        )
        st.messages.append({
            "role": "system",
            "content": (
                "Six artifact mutation attempts have failed in this request. "
                "Stop using tools and give a concise, truthful final answer "
                "with the last concrete failure. Do not claim the artifact exists."
            ),
        })


async def after_tools_stall_guards(st):
    """After tools: failed rounds, pagination, unchanged results; next round."""
    _limit = st._failed_round_limit
    _count = getattr(st, "_failed_round_count", st._failed_tool_rounds)
    _streak = getattr(st, "_failed_round_streak", 0) or 0
    if (_count >= _limit or _streak >= max(AGENT_FAILED_ROUND_HARD_CAP, _limit)) and not st._force_answer:
        _failed_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        _failed_missing_artifacts = tuple(_failed_evidence.missing_artifacts)
        if (
            st._artifact_recovery_enabled
            and _failed_missing_artifacts
            and st._artifact_failed_batch_repairs < 3
        ):
            st._artifact_failed_batch_repairs += 1
            st._failed_tool_rounds = st._repeated_failed_rounds = st._failed_round_streak = 0
            _last_failed_result = (
                (st.tool_result_records[-1].get("result") or {})
                if st.tool_result_records
                else {}
            )
            _last_failure_detail = str(
                _last_failed_result.get("error")
                or _last_failed_result.get("stderr")
                or _last_failed_result.get("output")
                or "the previous tool call failed"
            ).strip()[:1200]
            _missing = ", ".join(_failed_missing_artifacts)
            logger.warning(
                "[agent] failed tool batches with required artifacts missing; "
                "continuing bounded repair attempt=%d missing=%s",
                st._artifact_failed_batch_repairs,
                _missing,
            )
            yield (
                "data: "
                + json.dumps({
                    "type": "artifact_repair_required",
                    "reason": "artifact_recovery_after_tool_failures",
                    "round": st.round_num,
                    "attempt": st._artifact_failed_batch_repairs,
                    "decision": _failed_evidence.to_dict(),
                    "last_failure": _last_failure_detail,
                })
                + "\n\n"
            )
            yield (
                "data: "
                + json.dumps({
                    "type": "completion_blocked",
                    "reason": "artifact_recovery_after_tool_failures",
                    "round": st.round_num,
                    "attempt": st._artifact_failed_batch_repairs,
                    "decision": _failed_evidence.to_dict(),
                })
                + "\n\n"
            )
            st._artifact_recovery_relevant_tools = (
                None if st._relevant_tools is None else set(st._relevant_tools)
            )
            st.messages = _artifact_recovery_messages(
                st.messages,
                st.tool_events,
                _failed_missing_artifacts,
            )
            st.messages.append({
                "role": "system",
                "content": (
                    f"Do not finish: required artifact evidence is still missing for {_missing}. "
                    f"The recent repair attempts failed; the latest failure was: "
                    f"{_last_failure_detail}. Fix that exact error with a materially changed, "
                    "minimal command, then verify the artifact. Do not rebuild unrelated code "
                    "or repeat a failed call."
                ),
            })
        else:
            logger.warning(
                "[agent] failed tool rounds: %d counted (limit %d), %d in a row; forcing final answer",
                _count, _limit, _streak,
            )
            _helper_event = helper_guard.stalled(st, "the last tool calls all failed")
            if _helper_event:
                yield _helper_event
            else:
                yield (
                    "data: "
                    + json.dumps({
                        "type": "loop_breaker_triggered",
                        "reason": "consecutive_tool_failures",
                        "message": (
                            "The last tool calls failed repeatedly, so the agent is "
                            "being asked to finish instead of retrying blindly."
                        ),
                        "round": st.round_num,
                    })
                    + "\n\n"
                )
                st._force_answer = True
                st.messages.append({
                    "role": "system",
                    "content": (
                        "The last tool calls failed repeatedly. Stop using tools and "
                        "give a concise final answer explaining the failure and the "
                        "next safe step. Do not retry the same operation."
                    ),
                })
    if st._runaway_pagination_sig and not st._force_answer:
        logger.warning(
            "[agent] repeated paginated web_fetch source on %d rounds; forcing final answer sig=%s",
            st._web_fetch_pagination_counts[st._runaway_pagination_sig],
            st._runaway_pagination_sig,
        )
        _helper_event = helper_guard.stalled(st, "you keep paging through the same web source")
        if _helper_event:
            yield _helper_event
        else:
            yield (
                "data: "
                + json.dumps({
                    "type": "loop_breaker_triggered",
                    "reason": "repeated_web_pagination",
                    "message": (
                        "The agent kept paging through the same web source, "
                        "so it is being asked to answer from the evidence "
                        "already collected instead of continuing indefinitely."
                    ),
                    "round": st.round_num,
                })
                + "\n\n"
            )
            st._force_answer = True
            st.messages.append({
                "role": "system",
                "content": (
                    "You have fetched multiple pages from the same web/API "
                    "source. Stop using tools and answer from the evidence "
                    "already collected. If the evidence is still incomplete, "
                    "state the partial result and exactly what would be needed "
                    "to verify the rest. Do not fetch another page."
                ),
            })
    if st._unchanged_tool_result_rounds >= 2 and not st._force_answer:
        _loop_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        _loop_missing_artifacts = tuple(_loop_evidence.missing_artifacts)
        if (
            st._artifact_recovery_enabled
            and _loop_missing_artifacts
            and st._artifact_completion_nudges < 2
        ):
            st._artifact_completion_nudges += 1
            st._unchanged_tool_result_rounds = 0
            _missing = ", ".join(_loop_missing_artifacts)
            logger.warning(
                "[agent] unchanged inspection results with required artifacts missing; "
                "redirecting to artifact creation attempt=%d missing=%s",
                st._artifact_completion_nudges,
                _missing,
            )
            yield (
                "data: "
                + json.dumps({
                    "type": "completion_blocked",
                    "round": st.round_num,
                    "attempt": st._artifact_completion_nudges,
                    "decision": _loop_evidence.to_dict(),
                })
                + "\n\n"
            )
            st.messages.append({
                "role": "system",
                "content": (
                    f"Stop repeating inspections. Required artifact evidence is still "
                    f"missing for: {_missing}. Use a workspace mutation tool now to "
                    "create the requested artifact from the evidence already gathered, "
                    "then read or verify it. Do not answer with prose before the file exists."
                ),
            })
        else:
            logger.warning(
                "[agent] unchanged tool results on %d consecutive rounds; forcing final answer",
                st._unchanged_tool_result_rounds + 1,
            )
            _helper_event = helper_guard.stalled(st, "the last tool calls brought nothing new")
            if _helper_event:
                yield _helper_event
            else:
                yield (
                    "data: "
                    + json.dumps({
                        "type": "loop_breaker_triggered",
                        "reason": "unchanged_tool_results",
                        "message": (
                            "The agent received the same tool result repeatedly, "
                            "so it is being asked to finish instead of probing again."
                        ),
                        "round": st.round_num,
                    })
                    + "\n\n"
                )
                st._force_answer = True
                st.messages.append({
                    "role": "system",
                    "content": (
                        "The last tool calls produced no new information. Stop using "
                        "tools and give the best final answer from the evidence already "
                        "collected. If the evidence is insufficient, state exactly what "
                        "is missing in one or two sentences."
                    ),
                })

    yield (
        format_sse({"type": "agent_step", "round": st.round_num + 1})
    )

    st.full_response += "\n\n"


IMAGE_GUARD_TOOL_NOTE = ("This needs a model that can see images: the tool returned images that {model} cannot "
                         "see. Pick an image-capable model below and continue, or go on without the images.")


def _image_guard_on() -> bool:
    from src.models import image_guard
    return image_guard.guard_on()


async def _image_guard_card(st):
    """The turn ends on the image card (switch model / preset, or go on without images)."""
    from src.constants import IMAGE_GUARD_EVENT
    from src.models import image_guard
    from src.trust.security import owner_is_admin_or_single_user
    try:
        from src.agent.autonomy import chat_title
        title = chat_title(str(st.session_id))
    except Exception:
        title = ""
    card = image_guard.tool_card(str(st.session_id), st.owner, model=st.model, url=st.endpoint_url,
                                 admin=owner_is_admin_or_single_user(st.owner), title=title)
    note = IMAGE_GUARD_TOOL_NOTE.format(model=st.model or "this model")
    delta = ("\n\n" if str(st.full_response or "").strip() else "") + note
    st.full_response = (st.full_response or "") + delta
    if st.round_texts:
        st.round_texts[-1] = (st.round_texts[-1] or "") + delta
    yield format_sse({"delta": delta})
    yield format_sse({"type": IMAGE_GUARD_EVENT, "data": card})
    if st.tool_events:
        st.tool_events[-1]["image_guard"] = card
    st._awaiting_user = True
