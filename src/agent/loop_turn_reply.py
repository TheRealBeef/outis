"""Round reply handling: malformed calls, special routes, forced answers, round text."""

import json
import logging
import re
from core.sse import format_sse
from src.agent.evidence import EvidenceLedger
from src.agent.loop_artifacts import (
    _artifact_body_from_synthesis, _artifact_body_matches_target, _artifact_calls_are_verification_only,
    _artifact_recovery_messages, _artifact_synthesis_messages, _artifact_unoffered_recovery_exhausted,
    _force_answer_keeps_artifact_tools, _post_correction_verification_available,
)
from src.agent.loop_answer_gates import reject_round
from src.agent.loop_calendar import _drop_rejected_round_response
from src.agent.loop_common import _binary_artifact_path, _resolved_tool_event_name, _visible_response_text
from src.agent.loop_email import _tool_block_matches_event_args
from src.agent.loop_evidence_requests import _LOCAL_MEDIA_EVIDENCE_TOOLS
from src.agent.loop_reply_text import (
    _is_tool_preamble, _looks_like_agent_reasoning_preamble, _looks_like_ody_qwen_leaked_tool_text,
    _normalize_ody_qwen_text_artifacts, _strip_trailing_answer_promise,
)
from src.agent.loop_requests import (
    _extract_oversized_svg, _host_bridge_failure_response, _tui_local_execution_allowlist,
)
from src.agent.loop_results import _usage_bucket
from src.agent.loop_tool_calls import (
    _normalize_required_artifact_write_paths, _recover_adjacent_fenced_write_file,
    _recover_fenced_media_shell_command, _recover_shell_wrapped_file_tool,
)
from src.agent.loop_tool_surface import _malformed_write_needs_body_handoff
from src.agent.loop_turn_state import BREAK, CONTINUE, UNREADABLE_TOOL_CALL_RETRY
from src.agent.loop_verifier import _answer_after_closed_reasoning
from src.agent.loop_web import (
    _looks_like_web_retry_preamble, _should_emit_buffered_qwen_round, _web_search_queries_overlap,
    _web_search_query_from_block,
)
from src.agent.text_scanning import first_tag_content
from src.models.context import estimate_tokens
from src.models.text_helpers import strip_closed_think_blocks
from src.tools.parsing import strip_angle_tags, strip_tool_blocks
from src.tools.types import ToolBlock

logger = logging.getLogger("src.agent.loop")


async def recover_malformed_calls(st):
    """Malformed write handoff, terminal completion contract, artifact recovery."""
    if _malformed_write_needs_body_handoff(
        st._malformed_native_tool_names,
        st._malformed_write_missing,
        attempts=st._malformed_write_body_handoff_attempts,
    ):
        st._malformed_write_body_handoff_attempts += 1
        _malformed_target = st._malformed_write_missing[0]
        _malformed_write_messages = _artifact_recovery_messages(
            st.messages,
            st.tool_events,
            st._malformed_write_missing,
        )
        _malformed_synthesis_messages = _artifact_synthesis_messages(
            _malformed_write_messages,
            _malformed_target,
        )
        _malformed_synthesis_messages.insert(1, {
            "role": "system",
            "content": (
                "The prior native write was truncated by its output budget. "
                "Keep this complete file under 3,500 tokens. Use CSS, loops, "
                "reusable functions, SVG symbols, or compact data arrays instead "
                "of repeated markup. Preserve the requested behavior."
            ),
        })
        _malformed_body = ""
        try:
            from src.models.generation_budget import fit_output_token_budget
            from src.models.llm_core import llm_call_async

            _malformed_raw_body = await llm_call_async(
                url=st.endpoint_url,
                model=st.model,
                messages=_malformed_synthesis_messages,
                headers=st.headers,
                temperature=0.0,
                max_tokens=fit_output_token_budget(
                    min(st.max_tokens, 4096),
                    st._last_route_context_length or st.context_length,
                    _malformed_synthesis_messages,
                    None,
                ),
                timeout=max(90, int(st.agent_stream_timeout or 90)),
                max_retries=1,
                thinking_mode="off",
                reasoning_fallback=False,  # reasoning is never the file body
            )
            _malformed_body = _artifact_body_from_synthesis(
                _malformed_raw_body or ""
            )
            st.usage_buckets.append(_usage_bucket(
                round_num=st.round_num,
                model=st.model,
                endpoint_id=st._round_actual_endpoint_id,
                endpoint_label=st._round_actual_endpoint_label,
                endpoint_cost_tracked=st.actual_endpoint_cost_tracked,
                input_tokens=estimate_tokens(_malformed_synthesis_messages),
                output_tokens=estimate_tokens(_malformed_raw_body or ""),
                usage_source="estimated",
            ))
        except Exception as _malformed_handoff_error:
            logger.warning(
                "[agent] malformed write body handoff failed: %s",
                _malformed_handoff_error,
            )
        if _malformed_body and _artifact_body_matches_target(
            _malformed_body,
            _malformed_target,
        ):
            st.tool_blocks = [ToolBlock(
                "write_file",
                f"{_malformed_target}\n{_malformed_body}",
            )]
            st.converted_calls = []
            st.native_tool_calls = []
            st.used_native = False
            st.round_response = ""
            logger.info(
                "[agent] recovered malformed write through bounded body handoff "
                "path=%s chars=%d",
                _malformed_target,
                len(_malformed_body),
            )
            yield (
                "data: "
                + json.dumps({
                    "type": "artifact_body_handoff",
                    "reason": "malformed_write",
                    "round": st.round_num,
                    "path": _malformed_target,
                })
                + "\n\n"
            )
    if st._terminal_completion_contract:
        _adjacent_write = _recover_adjacent_fenced_write_file(
            st.round_response,
            st._completion_requirements.required_artifacts,
        )
        _fenced_media_shell = (
            _recover_fenced_media_shell_command(
                st.round_response,
                st._completion_requirements.required_artifacts,
            )
            if st._artifact_mutation_only_mode and "bash" in set(st._tool_names_sent)
            else None
        )
        if (
            _adjacent_write is not None
            and not _binary_artifact_path(
                _adjacent_write.content.split("\n", 1)[0]
            )
        ):
            st.tool_blocks = [_adjacent_write]
            st.converted_calls = []
            st.native_tool_calls = []
            st.used_native = False
            logger.info(
                "[agent] recovered adjacent fenced artifact write: %s",
                _adjacent_write.content.split("\n", 1)[0],
            )
        elif not st.tool_blocks and _fenced_media_shell is not None:
            st.tool_blocks = [_fenced_media_shell]
            st.converted_calls = []
            st.native_tool_calls = []
            st.used_native = False
            st.round_response = ""
            logger.info(
                "[agent] recovered fenced media artifact command: %s",
                _fenced_media_shell.content[:200],
            )
        elif not st.tool_blocks and st._evidence_repair_rounds >= 2:
            _prose_evidence = EvidenceLedger.from_tool_events(
                st.tool_events,
                st._completion_requirements,
            ).evaluate()
            _prose_missing = tuple(_prose_evidence.missing_artifacts)
            _prose_candidate = strip_closed_think_blocks(st.round_response).strip()
            _prose_is_fenced_body = bool(re.fullmatch(
                r"```(?:[\w.+-]+)?\s*\n[\s\S]*?\n```",
                _prose_candidate,
            ))
            _prose_artifact_body = _artifact_body_from_synthesis(
                _prose_candidate
            )
            if (
                len(_prose_missing) == 1
                and not _binary_artifact_path(_prose_missing[0])
                and "write_file" in set(st._relevant_tools or ())
                and _prose_artifact_body
                and _artifact_body_matches_target(
                    _prose_artifact_body, _prose_missing[0]
                )
                and (_prose_is_fenced_body or len(_prose_artifact_body) >= 400)
            ):
                _prose_target = _prose_missing[0]
                st.tool_blocks = [ToolBlock(
                    "write_file",
                    f"{_prose_target}\n{_prose_artifact_body}",
                )]
                st.converted_calls = []
                st.native_tool_calls = []
                st.used_native = False
                st.full_response = _drop_rejected_round_response(
                    st.full_response,
                    st.round_response,
                )
                st.round_response = ""
                logger.info(
                    "[agent] recovered required artifact from completion body: %s",
                    _prose_target,
                )
    if (
        st._artifact_recovery_enabled
        and st._artifact_completion_nudges > 0
        and st.native_tool_calls
        and not st.tool_blocks
        and not st._force_answer
    ):
        _dropped_followthrough_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        _dropped_followthrough_missing = tuple(
            _dropped_followthrough_evidence.missing_artifacts
        )
        if _dropped_followthrough_missing:
            st._artifact_followthrough_deferrals += 1
            if not st._artifact_mutation_only_mode:
                st._artifact_recovery_relevant_tools = (
                    None if st._relevant_tools is None else set(st._relevant_tools)
                )
            st._artifact_mutation_only_mode = True
            st.messages = _artifact_recovery_messages(
                st.messages,
                st.tool_events,
                _dropped_followthrough_missing,
            )
            _missing = ", ".join(_dropped_followthrough_missing)
            if _artifact_unoffered_recovery_exhausted(
                st._artifact_followthrough_deferrals
            ):
                st._force_answer = True
                st.native_tool_calls = []
                st.converted_calls = []
                st.used_native = False
                st.messages.append({
                    "role": "system",
                    "content": (
                        "Artifact recovery repeatedly requested tools outside the "
                        "available contract. Do not call more tools. Finish briefly "
                        "and state plainly which required artifacts remain missing."
                    ),
                })
                logger.warning(
                    "[agent] unoffered artifact recovery exhausted after %d attempts; "
                    "forcing concise finish missing=%s",
                    st._artifact_followthrough_deferrals,
                    _missing,
                )
                yield (
                    "data: "
                    + json.dumps({
                        "type": "loop_breaker_triggered",
                        "reason": "artifact_recovery_unoffered_tool",
                        "round": st.round_num,
                        "attempt": st._artifact_followthrough_deferrals,
                    })
                    + "\n\n"
                )
                yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                st.flow = CONTINUE
                return
            logger.warning(
                "[agent] suppressed unoffered post-recovery native tool call; "
                "continuing artifact recovery attempt=%d missing=%s",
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
                    "decision": _dropped_followthrough_evidence.to_dict(),
                })
                + "\n\n"
            )
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return
    if st._terminal_completion_contract and st.tool_blocks:
        _recovered_terminal_blocks = [
            _recover_shell_wrapped_file_tool(block)
            for block in st.tool_blocks
        ]
        if _recovered_terminal_blocks != st.tool_blocks:
            logger.info(
                "[agent] recovered shell-wrapped terminal file tool(s): %s",
                [block.tool_type for block in _recovered_terminal_blocks],
            )
            st.tool_blocks = _recovered_terminal_blocks
            st.converted_calls = []
            st.native_tool_calls = []
            st.used_native = False
        _normalized_artifact_path_blocks = _normalize_required_artifact_write_paths(
            st.tool_blocks,
            st._completion_requirements.required_artifacts,
            st.tool_events,
        )
        if _normalized_artifact_path_blocks != st.tool_blocks:
            logger.info("[agent] normalized write_file path to declared artifact path")
            st.tool_blocks = _normalized_artifact_path_blocks
            st.converted_calls = []
            st.native_tool_calls = []
            st.used_native = False
    if st._declared_verifier_force_command:
        _forced_verifier_tool = (
            "host_shell" if st._tui_local_execution_turn else "bash"
        )
        _forced_verifier_content = (
            json.dumps({"command": st._declared_verifier_force_command})
            if _forced_verifier_tool == "host_shell"
            else st._declared_verifier_force_command
        )
        st.tool_blocks = [ToolBlock(
            _forced_verifier_tool,
            _forced_verifier_content,
        )]
        st.converted_calls = []
        st.native_tool_calls = []
        st.used_native = False
        st.round_response = ""
        logger.info(
            "[agent] executing adapter-declared verifier: %s",
            st._declared_verifier_force_command,
        )
        st._declared_verifier_force_command = ""
    if _looks_like_web_retry_preamble(st.round_response):
        st._last_web_retry_round_response = st.round_response
    if st._pending_host_shell_poll_job_id:
        st.tool_blocks = [ToolBlock(
            "host_shell",
            json.dumps({"job_id": st._pending_host_shell_poll_job_id}),
        )]
        st.converted_calls = []
        st.native_tool_calls = []
        st.used_native = False
        logger.info(
            "[agent] normalized detached host_shell continuation to poll job=%s",
            st._pending_host_shell_poll_job_id,
        )
    if st._failed_edit_recovery_path and st._edit_failure_recovery_sent:
        st.tool_blocks = [ToolBlock(
            "read_file",
            st._failed_edit_recovery_path,
        )]
        st.converted_calls = []
        st.native_tool_calls = []
        st.used_native = False
        st._failed_edit_recovery_path = ""
        logger.info("[agent] normalized repeated failed edit to read_file")


async def route_special_calls(st):
    """Special call shapes: spam scans, TUI local execution, compact lists, host shell polls."""
    if (
        st.tool_blocks
        and all(block.tool_type in {"scan_spam", "mcp__email__scan_spam"} for block in st.tool_blocks)
        and any(
            _resolved_tool_event_name(event) in {"scan_spam", "mcp__email__scan_spam"}
            and not re.search(
                r"\b(?:failed|error|connection refused)\b",
                str(event.get("output") or ""),
                re.IGNORECASE,
            )
            and any(
                _tool_block_matches_event_args(block, event)
                for block in st.tool_blocks
            )
            for event in st.tool_events or []
        )
    ):
        st.tool_blocks = []
        st.converted_calls = []
        st.native_tool_calls = []
        st.used_native = False
        logger.info("[agent-intent] suppressed repeated successful spam scan in the same turn")

    if st._tui_local_execution_turn and st.tool_blocks:
        _tui_allowed_tools = _tui_local_execution_allowlist()
        _invalid_tui_blocks = [
            block for block in st.tool_blocks
            if block.tool_type not in _tui_allowed_tools
        ]
        if _invalid_tui_blocks:
            logger.warning(
                "[agent-intent] dropped tools outside TUI local allowlist: %s",
                sorted({block.tool_type for block in _invalid_tui_blocks}),
            )
            st.tool_blocks = []
            st.converted_calls = []
            st.native_tool_calls = []
            st.used_native = False
            st._tui_invalid_tool_nudges += 1
            st.messages.append({
                "role": "system",
                "content": (
                    "That tool is not available for this TUI-local request. "
                    "Use `host_shell` for the user's workspace, LAN, DNS, SSH, "
                    "and process facts. Do not use web, app, memory, research, "
                    "or backend tools for this request."
                ),
            })
            if st._tui_invalid_tool_nudges <= 2:
                yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                st.flow = CONTINUE
                return
            st._force_answer = True
    # unknown/malformed calls get bounded nudge, never message-built host_shell.
    if (
        st._tui_local_execution_turn
        and not st.tool_blocks
        and not st.round_response.strip()
        and not st._force_answer
    ):
        st._tui_invalid_tool_nudges += 1
        st.messages.append({
            "role": "system",
            "content": (
                "The last round was empty. Perform the user's local request "
                "now with exactly one `host_shell` call; do not answer with "
                "plain text before calling it."
            ),
        })
        if st._tui_invalid_tool_nudges <= 2:
            yield format_sse({"type": "agent_step", "round": st.round_num + 1})
            st.flow = CONTINUE
            return
        st._force_answer = True

    if st._qwen38_tool_router and "memory" in st._intent_domains and st.tool_blocks:
        _memory_only_blocks = [b for b in st.tool_blocks if b.tool_type == "manage_memory"]
        if _memory_only_blocks:
            _unique_memory_blocks = []
            _seen_memory_calls = set()
            for _memory_block in _memory_only_blocks:
                _memory_key = (_memory_block.tool_type, _memory_block.content)
                if _memory_key in _seen_memory_calls:
                    continue
                _seen_memory_calls.add(_memory_key)
                _unique_memory_blocks.append(_memory_block)
            st.tool_blocks = _unique_memory_blocks
            st.converted_calls = st.converted_calls[: len(st.tool_blocks)]
            if st.used_native:
                st.native_tool_calls = st.native_tool_calls[: len(st.tool_blocks)]

    if st._compact_memory_list_turn and st.tool_blocks:
        _compact_filtered_blocks = []
        _compact_filtered_calls = []
        _compact_dropped = False
        for _idx, _block in enumerate(st.tool_blocks):
            if _block.tool_type != "manage_memory":
                _compact_filtered_blocks.append(_block)
                if _idx < len(st.converted_calls):
                    _compact_filtered_calls.append(st.converted_calls[_idx])
                continue
            _compact_action = ""
            try:
                _compact_args = json.loads(_block.content or "{}")
                if isinstance(_compact_args, dict):
                    _compact_action = str(_compact_args.get("action") or "").lower()
            except Exception:
                _compact_action = str(_block.content or "").strip().splitlines()[0].lower()
            if _compact_action in {"list", "index"}:
                _compact_dropped = True
                continue
            _compact_filtered_blocks.append(_block)
            if _idx < len(st.converted_calls):
                _compact_filtered_calls.append(st.converted_calls[_idx])
        if _compact_dropped:
            st.tool_blocks = _compact_filtered_blocks
            st.converted_calls = _compact_filtered_calls
            if st.used_native:
                st.native_tool_calls = _compact_filtered_calls
            st._force_answer = True
            st.messages.append({
                "role": "system",
                "content": (
                    "The saved-memory listing is already summarized above. "
                    "Do not call manage_memory again; answer with the count/kind summary."
                ),
            })
            logger.info("[agent-intent] compact memory listing blocked repeat list call")

    if st._compact_document_list_turn and st.tool_blocks:
        _document_filtered_blocks = []
        _document_filtered_calls = []
        _document_dropped = False
        for _idx, _block in enumerate(st.tool_blocks):
            if _block.tool_type != "manage_documents":
                _document_filtered_blocks.append(_block)
                if _idx < len(st.converted_calls):
                    _document_filtered_calls.append(st.converted_calls[_idx])
                continue
            _document_action = ""
            try:
                _document_args = json.loads(_block.content or "{}")
                if isinstance(_document_args, dict):
                    _document_action = str(_document_args.get("action") or "").lower()
            except Exception:
                _document_action = str(_block.content or "").strip().splitlines()[0].lower()
            if _document_action in {"list", "search", "find"}:
                _document_dropped = True
                continue
            _document_filtered_blocks.append(_block)
            if _idx < len(st.converted_calls):
                _document_filtered_calls.append(st.converted_calls[_idx])
        if _document_dropped:
            st.tool_blocks = _document_filtered_blocks
            st.converted_calls = _document_filtered_calls
            if st.used_native:
                st.native_tool_calls = _document_filtered_calls
            st._force_answer = True
            st.messages.append({
                "role": "system",
                "content": (
                    "The document listing is already complete. Do not call "
                    "manage_documents again; answer from the listed documents."
                ),
            })
            logger.info("[agent-intent] compact document listing blocked repeat list call")

    if st.tool_blocks:
        _seen_web_queries = list(st._web_search_queries)
        _filtered_web_blocks = []
        _filtered_web_calls = []
        _dropped_duplicate_web_search = False
        for _idx, _block in enumerate(st.tool_blocks):
            if _block.tool_type != "web_search":
                _filtered_web_blocks.append(_block)
                if _idx < len(st.converted_calls):
                    _filtered_web_calls.append(st.converted_calls[_idx])
                continue
            _query = _web_search_query_from_block(_block)
            if any(_web_search_queries_overlap(_query, _old) for _old in _seen_web_queries):
                _dropped_duplicate_web_search = True
                logger.info(
                    "[agent-intent] dropped near-duplicate web_search query=%r",
                    _query[:160],
                )
                continue
            _seen_web_queries.append(_query)
            _filtered_web_blocks.append(_block)
            if _idx < len(st.converted_calls):
                _filtered_web_calls.append(st.converted_calls[_idx])
        if _dropped_duplicate_web_search:
            st.tool_blocks = _filtered_web_blocks
            st.converted_calls = _filtered_web_calls
            if st.used_native:
                st.native_tool_calls = _filtered_web_calls
            if not st.tool_blocks:
                if st._force_answer:
                    logger.info(
                        "[agent-intent] force-answer already active; "
                        "discarding duplicate web_search and finishing"
                    )
                elif st._artifact_acquisition_recovery_active:
                    st.messages.append({
                        "role": "system",
                        "content": (
                            "That web search query was already attempted and was not useful. "
                            "Do not repeat it. Use `web_fetch` (with query) on the direct paper PDF URL "
                            "or use `web_fetch` on a different direct source URL now; do not "
                            "answer or write artifacts until the requested source detail is loaded."
                        ),
                    })
                    yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                    st.flow = CONTINUE
                    return
                else:
                    st._force_answer = True
                    st.messages.append({
                        "role": "system",
                        "content": (
                            "A sufficiently similar web search already ran this turn. "
                            "Answer from the returned search results and do not search again."
                        ),
                    })
                    yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                    st.flow = CONTINUE
                    return

    # Detached job poll is hard invariant; after every normalizer.
    if st._pending_host_shell_poll_job_id:
        st.tool_blocks = [ToolBlock(
            "host_shell",
            json.dumps({"job_id": st._pending_host_shell_poll_job_id}),
        )]
        st.converted_calls = []
        st.native_tool_calls = []
        st.used_native = False
        st._force_answer = False
        logger.info(
            "[agent] enforced host_shell poll job=%s",
            st._pending_host_shell_poll_job_id,
        )
    elif st._workspace_read_before_mutation_paths:
        _read_before_mutation_path = st._workspace_read_before_mutation_paths[0]
        st.tool_blocks = [ToolBlock("read_file", _read_before_mutation_path)]
        if st._qwen38_tool_router:
            _forced_read_call = {
                "id": f"outis-forced-read-{st.round_num}",
                "name": "read_file",
                "arguments": json.dumps({"path": _read_before_mutation_path}),
            }
            st.converted_calls = [_forced_read_call]
            st.native_tool_calls = [_forced_read_call]
            st.used_native = True
        else:
            st.converted_calls = []
            st.native_tool_calls = []
            st.used_native = False
        st._force_answer = False
        logger.info(
            "[agent] enforced read-before-mutation path=%s",
            _read_before_mutation_path,
        )


async def force_answer_round(st):
    """Forced answer: drop calls, synthesize when the round has no text."""
    if st._force_answer:
        _force_answer_missing = (
            EvidenceLedger.from_tool_events(
                st.tool_events,
                st._completion_requirements,
            ).evaluate().missing_artifacts
            if st._artifact_recovery_enabled
            else ()
        )
        if _force_answer_keeps_artifact_tools(
            force_answer=st._force_answer,
            artifact_recovery_enabled=st._artifact_recovery_enabled,
            artifact_creation_requested=st._artifact_creation_requested,
            missing_artifacts=_force_answer_missing,
            correction_available=(
                st._artifact_finish_nudge_sent
                and not st._artifact_finish_correction_seen
            ),
            post_correction_verification_available=(
                _post_correction_verification_available(
                    correction_seen=st._artifact_finish_correction_seen,
                    tool_used=st._artifact_finish_post_correction_tool_used,
                    mutation_seen=st._artifact_finish_post_correction_mutation_seen,
                )
            ),
            convergence_sent=st._artifact_finish_convergence_sent,
        ):
            _correction_needed = bool(_force_answer_missing)
            _correction_allowed = bool(
                st._artifact_finish_nudge_sent
                and not st._artifact_finish_correction_seen
            )
            _post_correction_verification_allowed = bool(
                st._artifact_finish_correction_seen
                and not st._artifact_finish_post_correction_tool_used
            )
            if st.native_tool_calls or (
                _correction_needed
                and st._looks_like_unfinished_action_promise(
                    strip_closed_think_blocks(strip_tool_blocks(st.round_response)).strip()
                )
            ):
                st._force_answer = False
                st.messages.append({
                    "role": "system",
                    "content": (
                        "The required artifact still needs a bounded correction. "
                        "For files on disk use the available workspace mutation "
                        "tool (write_file or edit_file), not editor-panel "
                        "edit_document; use a verification tool when needed, "
                        "then confirm the artifact before answering."
                        if _correction_needed
                        else "The inspection revealed a concrete artifact defect. "
                        "Make at most one evidence-based correction, verify it, "
                        "then finish."
                    ),
                })
            if not st.native_tool_calls and _correction_needed:
                st.round_response = ""
                yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                st.flow = CONTINUE
                return
            if st.native_tool_calls:
                _native_calls_are_verification_only = (
                    _artifact_calls_are_verification_only(st.tool_blocks)
                )
                if (
                    _post_correction_verification_allowed
                    and _native_calls_are_verification_only
                ):
                    st._artifact_finish_post_correction_tool_used = True
                    logger.info(
                        "[agent] allowed one bounded post-correction verification call"
                    )
                logger.info(
                    "[agent] kept artifact tools available after forced-finish trigger; "
                    "missing=%s correction_available=%s",
                    list(_force_answer_missing),
                    _correction_allowed,
                )

    if st._force_answer and st._workspace_read_requires_mutation and not st._post_effectful_mutation_done:
        # Read guard replaced unsafe write: one mutation round.
        st._force_answer = False
        st.messages.append({
            "role": "system",
            "content": (
                "The named workspace file has been read successfully. "
                "Now make the requested change using edit_file or apply_patch; "
                "do not write a partial replacement and do not answer yet."
            ),
        })
        logger.info("[agent] resumed mutation after enforced workspace read")

    if (st._force_answer and st.used_native and st.native_tool_calls
            and not getattr(st, "_force_answer_blocked", False)
            and (st._round_limit is None or st.round_num < st._round_limit)):
        from src.agent.loop_turn_state import TOOLS_CLOSED_RESULT
        st._force_answer_blocked = True
        logger.info("[agent] force-answer round %s: %d tool call(s) not run (tools closed)",
                    st.round_num, len(st.native_tool_calls))
        _calls = [{"id": tc.get("id") or f"call_{st.round_num}_{j}", "type": "function",
                   "function": {"name": tc.get("name", ""), "arguments": tc.get("arguments", "{}")}}
                  for j, tc in enumerate(st.native_tool_calls)]
        _closed = {"role": "assistant", "content": st.round_response if st.round_response.strip() else None,
                   "tool_calls": _calls}
        if st.round_reasoning:
            _closed["reasoning_content"] = st.round_reasoning
        st.messages.append(_closed)
        st.messages.extend({"role": "tool", "tool_call_id": c["id"], "content": TOOLS_CLOSED_RESULT}
                           for c in _calls)
        st.full_response = _drop_rejected_round_response(st.full_response, st.round_response)
        st.round_texts.append(strip_tool_blocks(st.round_response, executed_spans=()).strip())
        st.round_models.append(st._round_actual_model)
        st.round_endpoint_ids.append(st._round_actual_endpoint_id)
        st.round_endpoint_labels.append(st._round_actual_endpoint_label)
        st.round_response = ""
        st.native_tool_calls = []
        st.converted_calls = []
        st.tool_blocks = []
        st.used_native = False
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    if st._force_answer:
        if st.tool_blocks:
            logger.info(f"[agent] force-answer round {st.round_num}: discarding {len(st.tool_blocks)} ignored tool call(s)")
        if st.native_tool_calls:
            logger.info(
                "[agent] force-answer round %s emitted %d native call(s); "
                "discarding unfinished tool-plan text before synthesis",
                st.round_num,
                len(st.native_tool_calls),
            )
            st.full_response = _drop_rejected_round_response(
                st.full_response,
                st.round_response,
            )
            st._shown_before_synthesis = st.round_response.strip()
            st.round_response = ""
            st.native_tool_calls = []
            st.converted_calls = []
            st.used_native = False
        st.tool_blocks = []
        if st._host_bridge_failed_turn:
            st.round_response = ""
        _force_visible = strip_closed_think_blocks(
            strip_tool_blocks(st.round_response, executed_spans=())).strip()
        if (
            _force_visible
            and st._looks_like_unfinished_action_promise(_force_visible)
        ):
            logger.info(
                "[agent] force-answer round produced another action promise; synthesizing final instead"
            )
            st.round_response = ""
        if not strip_closed_think_blocks(strip_tool_blocks(st.round_response, executed_spans=())).strip():
            _synth = ""
            if st._host_bridge_failed_turn:
                _synth = _host_bridge_failure_response()
            if not _synth:
                try:
                    from src.models.generation_budget import fit_output_token_budget
                    from src.models.llm_core import llm_call_async
                    _synth_messages = list(st.messages) + [{
                        "role": "user",
                        "content": (
                            "Using ONLY the information already gathered above, write "
                            "the final answer for the user now. Do NOT call any tools, "
                            "do NOT explain your reasoning — output the finished response "
                            "directly. If some data couldn't be fetched, just work with "
                            "what you have and note what's missing in one short line."
                        ),
                    }]
                    _raw = await llm_call_async(
                        url=st.endpoint_url, model=st.model, messages=_synth_messages,
                        headers=st.headers,
                        temperature=0.3,
                        max_tokens=fit_output_token_budget(
                            min(st.max_tokens, 4096),
                            st._last_route_context_length or st.context_length,
                            _synth_messages,
                            None,
                        ),
                        timeout=60,
                        reasoning_fallback=False,  # reasoning is never the answer
                    )
                    _raw_text = _raw or ""
                    _synth = _visible_response_text(_raw_text, executed_spans=())
                    if (
                        _synth
                        and (
                            st._looks_like_unfinished_action_promise(_synth)
                            or _looks_like_agent_reasoning_preamble(_synth)
                            or _looks_like_ody_qwen_leaked_tool_text(_synth)
                        )
                    ):
                        _synth = ""
                    st.usage_buckets.append(_usage_bucket(
                        round_num=st.round_num,
                        model=st.model,
                        endpoint_id=st._round_actual_endpoint_id,
                        endpoint_label=st._round_actual_endpoint_label,
                        endpoint_cost_tracked=st.actual_endpoint_cost_tracked,
                        input_tokens=estimate_tokens(_synth_messages),
                        output_tokens=estimate_tokens(_raw_text),
                        usage_source="estimated",
                    ))
                except Exception as _e:
                    logger.warning(f"[agent] grace synthesis failed: {_e}")
            if _synth:
                yield format_sse({"delta": _synth})
                st.round_response += _synth
                st.full_response += _synth
            else:
                _fb = ("I gathered some search results but couldn't pull a clean "
                       "answer together. Want me to try a more specific question, "
                       "or summarize what I did find?")
                yield format_sse({"delta": _fb})
                st.round_response += _fb
                st.full_response += _fb


async def settle_round_text(st):
    """Round text: oversized SVG, executed spans, buffered rounds, local media nudges."""
    _has_document_tool = any(
        block.tool_type in {"create_document", "update_document"}
        for block in st.tool_blocks
    ) or any(
        call.get("name") in {"create_document", "update_document"}
        for call in st.native_tool_calls
    )
    _oversized_svg = None
    if (
        not _has_document_tool
        and st.session_id
        and "create_document" not in (st.disabled_tools or set())
    ):
        _oversized_svg = _extract_oversized_svg(st.round_response)
    if _oversized_svg:
        _svg_title_content = first_tag_content(
            _oversized_svg, "title", allow_attributes=True
        )
        _svg_title = strip_angle_tags(
            _svg_title_content if _svg_title_content is not None else "Visual explanation",
            allow_empty=True,
        ).strip()[:100] or "Visual explanation"
        _svg_round = st.round_response
        st.full_response = _drop_rejected_round_response(st.full_response, st.round_response)
        st.round_response = ""
        st.tool_blocks.append(ToolBlock(
            "create_document",
            f"{_svg_title}\nsvg\n{_oversized_svg}",
        ))
        yield format_sse({"type": "retract_round_text", "text": _svg_round, "current": True, "round": st.round_num})
        logger.info(
            "[agent] promoted oversized SVG to document title=%r chars=%d lines=%d",
            _svg_title,
            len(_oversized_svg),
            _oversized_svg.count("\n") + 1,
        )

    if not st.tool_blocks and not _visible_response_text(st.round_response) and st.round_reasoning:
        _reasoning_answer = _answer_after_closed_reasoning(st.round_reasoning)
        if _reasoning_answer:
            logger.info(
                "[agent] round %s answer recovered from reasoning after </think> (%d chars)",
                st.round_num, len(_reasoning_answer),
            )
            st.round_response = _reasoning_answer
            st.full_response += _reasoning_answer
            if st.round_num != st._held_round:
                yield format_sse({"delta": _reasoning_answer, "round": st.round_num})

    _round_executed_spans = list(st._round_call_spans) if st.tool_blocks else []
    if _round_executed_spans:
        st._turn_executed_spans.extend(_round_executed_spans)
        # Chat route consumes (saved-answer strip); never forwarded.
        yield format_sse({"type": "tool_text_spans", "round": st.round_num, "spans": _round_executed_spans})
    st.cleaned_round = strip_tool_blocks(
        st.round_response,
        executed_spans=_round_executed_spans,
        additional_tool_names={
            schema["function"]["name"]
            for schema in st.normalized_external_tool_schemas
        },
    ).strip()
    if st._ody_qwen_finetune_model or st._qwen38_tool_router:
        st.cleaned_round = _visible_response_text(st.cleaned_round, executed_spans=())
        st.cleaned_round = _normalize_ody_qwen_text_artifacts(st.cleaned_round)
        if not st.tool_blocks and st.round_response and st.full_response.endswith(st.round_response):
            st.full_response = st.full_response[:-len(st.round_response)] + st.cleaned_round
    if (not st.tool_blocks and st.tool_events and st.cleaned_round
            and not st._interactive_chat_turn):
        _answer_without_private_promise = _strip_trailing_answer_promise(
            st.cleaned_round
        )
        if _answer_without_private_promise != st.cleaned_round:
            st.full_response = _drop_rejected_round_response(
                st.full_response,
                st.cleaned_round,
            )
            st.cleaned_round = _answer_without_private_promise
            st.round_response = st.cleaned_round
            st.full_response = (
                st.full_response.rstrip()
                + ("\n\n" if st.full_response.strip() else "")
                + st.cleaned_round
            )
            logger.info(
                "[agent] removed trailing private answer promise after successful tool result"
            )
    if st.tool_blocks and (
        _is_tool_preamble(st.cleaned_round)
        or _looks_like_agent_reasoning_preamble(st.cleaned_round)
    ):
        st.full_response = _drop_rejected_round_response(st.full_response, st.cleaned_round)
    if (st.tool_blocks and not st.used_native and not str(st.cleaned_round or "").strip()
            and re.search(r"\[assistant called|<function=", st.round_response or "")):
        yield format_sse({"type": "retract_round_text", "text": st.round_response, "current": True, "round": st.round_num})
    if str(st.cleaned_round or "").strip() and st._pending_refused_round_drops:
        for _drop_idx, _drop_text, _drop_round in st._pending_refused_round_drops:
            # Drop earlier round text repeat, never new answer.
            _drop_at = st.full_response.find(_drop_text)
            if _drop_at >= 0:
                st.full_response = (st.full_response[:_drop_at] + st.full_response[_drop_at + len(_drop_text):]).strip()
        st._pending_refused_round_drops.clear()
    _shown_before, st._shown_before_synthesis = st._shown_before_synthesis, ""
    st.round_texts.append("\n\n".join(t for t in (_shown_before, st.cleaned_round) if t))
    _cut_part, st._cut_part = getattr(st, "_cut_part", None), None
    if _cut_part is not None and _cut_part < len(st.round_texts) - 1 and st.cleaned_round:
        _lead = st.round_response[:len(st.round_response) - len(st.round_response.lstrip())]
        st.round_texts[_cut_part] += (getattr(st, "_cut_tail", "") or _lead) + st.cleaned_round
        st.round_texts[-1] = ""
    st._cut_tail = st.round_response[len(st.round_response.rstrip()):]
    st.round_models.append(st._round_actual_model)
    st.round_endpoint_ids.append(st._round_actual_endpoint_id)
    st.round_endpoint_labels.append(st._round_actual_endpoint_label)
    if st.round_num != st._held_round and _should_emit_buffered_qwen_round(
        odysseus_finetune=st._ody_qwen_finetune_model,
        tool_router=st._qwen38_tool_router,
        has_tools=bool(st.tool_blocks),
        text=st.cleaned_round,
        streamed_live=st._qwen_round_streamed_live,
    ):
        yield format_sse({"delta": st.cleaned_round})

    if st.tool_blocks:
        st._artifact_no_action_rounds = 0
    if st.round_num == st._held_round:
        from src.trust.prompt_security import lookout_closing_followup as _lk_followup_of
        if st.tool_blocks:
            from src.trust.prompt_security import strip_lookout_marks as _lk_unmark
            _lk_held = _lk_unmark(_visible_response_text(st.cleaned_round, executed_spans=()).strip())
            if _lk_held:
                yield format_sse({"delta": _lk_held, "round": st.round_num})
        else:
            _lk_follow = _lk_followup_of(_visible_response_text(st.cleaned_round, executed_spans=()))
            st.full_response = st._before_held + _lk_follow if _lk_follow else st._before_held.rstrip("\n")
            if st.round_texts:
                st.round_texts[-1] = _lk_follow
            if _lk_follow:
                yield format_sse({"delta": _lk_follow, "round": st.round_num})
            else:
                logger.info("[agent] held round: no follow-up (%d chars dropped)",
                            len(_visible_response_text(st.cleaned_round).strip()))
            st.flow = BREAK
            return

    st._has_local_media_evidence = any(
        str(event.get("tool") or "").lower()
        in _LOCAL_MEDIA_EVIDENCE_TOOLS
        and event.get("exit_code") in (0, None)
        and not event.get("error")
        for event in st.tool_events
        if isinstance(event, dict)
    )
    _media_tool_block_present = any(
        str(getattr(block, "tool_type", "") or "").lower()
        in _LOCAL_MEDIA_EVIDENCE_TOOLS
        for block in (st.tool_blocks or [])
    )
    if (
        st._local_media_turn
        and not st._force_answer
        and not st._local_media_source_nudge_sent
        and not st._has_local_media_evidence
        and not _media_tool_block_present
        and set(st._relevant_tools or ())
        & _LOCAL_MEDIA_EVIDENCE_TOOLS
    ):
        st._local_media_source_nudge_sent = True
        reject_round(st)
        st.cleaned_round = ""
        st.round_response = ""
        st.messages.append({
            "role": "system",
            "content": (
                "No successful local-media observation exists yet. Call "
                "extract_text for OCR, inspect_media for general visible content, "
                "or transcribe_media for speech before answering. Do not infer source contents from "
                "the filename or directory listing."
            ),
        })
        logger.info(
            "[agent] blocked local-media answer without source evidence"
        )
        yield (
            "data: "
            + json.dumps({
                "type": "source_evidence_required",
                "reason": "local_media_not_observed",
                "round": st.round_num,
            })
            + "\n\n"
        )
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return

    if (not st.tool_blocks and not st.used_native and not st._is_api_model and not st._force_answer
            and st.round_response.strip()):
        from src.tools.parsing import unreadable_tool_markup
        if unreadable_tool_markup(st.round_response, {
                s["function"]["name"] for s in st.normalized_external_tool_schemas}):
            for _rows in (st.round_texts, st.round_models, st.round_endpoint_ids, st.round_endpoint_labels):
                if _rows:
                    _rows.pop()
            st.full_response = _drop_rejected_round_response(st.full_response, st.round_response)
            yield format_sse({"type": "retract_round_text", "text": st.round_response, "current": True, "round": st.round_num})
            st.round_response = ""
            st.cleaned_round = ""
            if not st._unreadable_call_retry_sent:
                st._unreadable_call_retry_sent = True
                st.messages.append({"role": "system", "content": UNREADABLE_TOOL_CALL_RETRY})
                logger.info("[agent] round %s: unreadable tool-call markup, asked once to resend", st.round_num)
                yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                st.flow = CONTINUE
                return
            logger.info("[agent] round %s: unreadable tool-call markup again, dropped", st.round_num)
            st._unreadable_dropped_round = st.round_num
