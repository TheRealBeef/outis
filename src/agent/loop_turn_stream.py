"""Model stream consumption and tool-block resolution for one round."""

import asyncio
import contextlib
import json
import logging
import time
from core.sse import format_sse
from dataclasses import replace
from pathlib import Path
from src.agent.evidence import EvidenceLedger
from src.agent.loop_artifacts import _artifact_has_current_inspection
from src.agent.loop_common import (
    _automation_outside_review_tools, _resolved_tool_event_name, _streamed_tool_markup_starts,
    _STREAMED_TOOL_MARKUP_START_RE,
)
from src.agent.loop_reply_text import _strip_doc_model_artifacts
from src.agent.loop_requests import _streamed_tool_markup_complete, _tui_local_execution_allowlist
from src.agent.loop_results import _usage_bucket_summary
from src.agent.loop_summaries import _tui_coding_failure_summary
from src.agent.loop_tool_calls import _resolve_tool_blocks
from src.agent.loop_tool_surface import (
    _callable_tool_names, _malformed_offered_call_usage, _native_tool_name_was_accepted,
    _unoffered_call_feedback, _unoffered_native_call_names,
)
from src.agent.loop_turn_state import BREAK, CONTINUE, RETURN
from src.agent.loop_web import (
    _incremental_qwen_visible_text, _unoffered_web_search_should_synthesize, _web_search_answer_from_evidence,
    _web_search_safety_touch_hygiene_postprocess,
)
from src.models.llm_core import (
    _normalize_http_status, _normalize_usage_counts, provider_failure_message, stream_error_user_reason,
    stream_llm_with_fallback,
)
from src.tools.parsing import executed_tool_spans, strip_tool_blocks, tool_call_spans, unpaired_tool_tags
from src.constants import EMPTY_ANSWER_RETRY_SECONDS, TOOL_MARKUP_REPAIRED_NOTE
from src.trust.capabilities import tool_result_is_successful
from src.trust.security import email_tool_policy_names

logger = logging.getLogger("src.agent.loop")


def _empty_answer(chunk: str) -> bool:
    """The model answered with nothing at all (the error frame of ``stream_llm_with_fallback``)."""
    if not chunk.startswith("event: error"):
        return False
    try:
        return bool(json.loads(chunk.partition("data: ")[2].splitlines()[0]).get("empty_answer"))
    except (ValueError, IndexError, AttributeError):
        return False


async def _model_frames(st):
    """The round's frames; in a chat's own turn an empty answer is asked for once more after a short wait (a helper
    has its own tries)."""
    tries = 2 if st.session_id and st.review_source is None and st._parent_run_id is None else 1
    for left in range(tries - 1, -1, -1):
        again = False
        async with contextlib.aclosing(stream_llm_with_fallback(
            st._candidates,
            st.messages,
            temperature=st.temperature,
            max_tokens=st.max_tokens,
            prompt_type=st.prompt_type if st.round_num == 1 else None,
            tools=st.all_tool_schemas if st.all_tool_schemas else None,
            timeout=st.agent_stream_timeout,
            session_id=st.session_id,
            workload=st.workload,
            thinking_mode="off" if st._empty_final_thinking_off else st.thinking_mode,
            reasoning_effort=st.reasoning_effort,
            fallback_statuses=st.fallback_statuses,
            fallback_on_empty=st.fallback_on_empty,
            candidate_request_factory=st._candidate_request,
            candidate_capability_recovery_factory=st._candidate_capability_recovery,
            candidate_route_descriptors=st._candidate_route_descriptors,
            retry_degenerate_stream_once=st._terminal_completion_contract,
        )) as frames:
            async for chunk in frames:
                if left and _empty_answer(chunk):
                    again = True
                    break
                yield chunk
        if not again:
            return
        logger.info("[agent] empty answer in round %s; asked once more in %s s", st.round_num, EMPTY_ANSWER_RETRY_SECONDS)
        await asyncio.sleep(EMPTY_ANSWER_RETRY_SECONDS)


async def consume_model_stream(st):
    """Read the model stream for this round."""
    async for st.chunk in _model_frames(st):
        if not st._round_first_event_logged:
            st._round_first_event_logged = True
            logger.info(
                "[agent-timing] first_event round=%s elapsed=%.3fs kind=%s",
                st.round_num,
                time.time() - st._round_start,
                "error" if st.chunk.startswith("event: error") else "data",
            )
        if time.time() > st._round_deadline:
            logger.warning(
                "[agent-timing] round_deadline round=%s elapsed=%.3fs deadline_s=%s",
                st.round_num,
                time.time() - st._round_start,
                max(st.agent_stream_timeout * 4, 1200),
            )
            break
        if st.chunk.startswith("event: error"):
            async with contextlib.aclosing(stream_error_frame(st)) as _phase:
                async for _frame in _phase:
                    yield _frame
            if st.take_flow(BREAK):
                break
            if st.flow:
                return
        if st.chunk.startswith("data: ") and not st.chunk.startswith("data: [DONE]"):
            try:
                st.data = json.loads(st.chunk[6:])
                if st._host_bridge_failed_turn and "delta" in st.data:
                    continue
                async with contextlib.aclosing(stream_tool_call_delta(st)) as _phase:
                    async for _frame in _phase:
                        yield _frame
                if st.take_flow(CONTINUE):
                    continue
            except json.JSONDecodeError:
                if st.round_num == 1:
                    yield st.chunk
        elif st.chunk.startswith("event: "):
            yield st.chunk


async def stream_error_frame(st):
    """Model stream error frame: fallback, retry or failed answer."""
    logger.warning(
        "[agent-timing] stream_error round=%s elapsed=%.3fs chunk=%r",
        st.round_num,
        time.time() - st._round_start,
        st.chunk[:500],
    )
    if (
        st._workspace_read_requires_mutation
        and st._workspace_model_error_retries < 1
    ):
        st._workspace_model_error_retries += 1
        st.max_tokens = 1024
        logger.info(
            "[agent] retrying empty provider response after workspace read "
            "with max_tokens=%s",
            st.max_tokens,
        )
        st.flow = BREAK
        return
    yield st.chunk
    terminal_status = None
    try:
        error_line = next(
            line[6:]
            for line in st.chunk.splitlines()
            if line.startswith("data: ")
        )
        error_data = json.loads(error_line)
        terminal_status = _normalize_http_status(
            error_data.get("status")
        )
    except Exception:
        pass
    terminal_reason = stream_error_user_reason(st.chunk)
    terminal_error = {
        "message": provider_failure_message(terminal_status, terminal_reason),
        "status": terminal_status,
    }
    if terminal_reason:
        terminal_error["reason"] = " ".join(terminal_reason.split())[:240]
    _verified_artifact_on_provider_error = bool(
        st._terminal_completion_contract
        and st._artifact_creation_requested
        and st._workspace_mutation_completion_authorized
        and st._completion_requirements.required_artifacts
        and _artifact_has_current_inspection(
            st.tool_events,
            st._completion_requirements.required_artifacts,
        )
        and EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate().can_complete
    )
    if _verified_artifact_on_provider_error:
        st._finalize_round_usage(include_empty=False)
        _artifact_labels = ", ".join(
            f"`{Path(path).name or path}`"
            for path in st._completion_requirements.required_artifacts
        )
        st.full_response = (
            f"Done. Created and verified {_artifact_labels}."
        )
        logger.info(
            "[agent] recovered verified artifact completion after "
            "provider error: %s",
            _artifact_labels,
        )
        yield format_sse({"type": "final_response", "content": st.full_response})
        st.flow = RETURN
        return
    if st._web_search_completed and st._last_web_search_output:
        st._finalize_round_usage(include_empty=False)
        st.full_response = _web_search_safety_touch_hygiene_postprocess(
            st._web_search_user_text,
            _web_search_answer_from_evidence(
                st._web_search_user_text,
                st._last_web_search_output,
            ),
        )
        yield format_sse({"type": "final_response", "content": st.full_response})
        st.flow = RETURN
        return
    if st.full_response.strip() or st.round_reasoning.strip() or st.tool_events or st.round_texts:
        st._finalize_round_usage(include_empty=False)
        partial_round = strip_tool_blocks(
            st.round_response, executed_spans=(),
        ).strip()
        if st._ody_qwen_finetune_model:
            partial_round = _strip_doc_model_artifacts(partial_round).strip()
        failure_note = f"[Agent stopped: {terminal_error['message']}]"
        terminal_round = (
            f"{partial_round}\n\n{failure_note}"
            if partial_round
            else failure_note
        )
        terminal_metadata = {
            "failed": True,
            "failure": terminal_error,
            "model": st.actual_model,
            "requested_model": st.requested_model,
            "endpoint_id": st.actual_endpoint_id,
            "endpoint_label": st.actual_endpoint_label,
            "requested_endpoint_id": st.requested_endpoint_id,
            "requested_endpoint_label": st.requested_endpoint_label,
            "tool_events": st.tool_events,
            "round_texts": [*("" if i == getattr(st, "_cut_part", None) else t
                              for i, t in enumerate(st.round_texts)), terminal_round],
            "round_models": [*st.round_models, st._round_actual_model],
            "round_endpoint_ids": [*st.round_endpoint_ids, st._round_actual_endpoint_id],
            "round_endpoint_labels": [*st.round_endpoint_labels, st._round_actual_endpoint_label],
            **_usage_bucket_summary(st.usage_buckets),
        }
        if st._interactive_chat_turn:
            terminal_metadata["shown_stays"] = True
        if st.round_reasoning.strip() and not st._interactive_chat_turn:
            terminal_metadata["thinking"] = st.round_reasoning.strip()
        if isinstance(st.actual_endpoint_cost_tracked, bool):
            terminal_metadata["endpoint_cost_tracked"] = (
                st.actual_endpoint_cost_tracked
            )
        yield format_sse({"type": "agent_terminal", "data": terminal_metadata})
    if not st.full_response.strip():
        _mutation_events = [
            event for event in st.tool_events
            if _resolved_tool_event_name(event)
            in {"write_file", "edit_file", "apply_patch"}
            and tool_result_is_successful(event)
        ]
        if _mutation_events:
            st._failure_text = _tui_coding_failure_summary(st.tool_events)
        elif st._web_search_completed and st._last_web_search_output:
            st._failure_text = _web_search_safety_touch_hygiene_postprocess(
                st._web_search_user_text,
                _web_search_answer_from_evidence(
                    st._web_search_user_text,
                    st._last_web_search_output,
                ),
            )
        else:
            st._failure_text = (
                "The model provider returned no usable output after inspecting "
                "the workspace. No file was changed. Retry the request; the "
                "workspace bridge is still connected."
                if st._workspace_read_requires_mutation
                else "The model provider returned no usable output. No workspace change was made."
            )
        _failure_event = {"type": "final_response", "content": st._failure_text}
        if not (st._web_search_completed and st._last_web_search_output) or _mutation_events:
            _failure_event["failed"] = True
            if terminal_error.get("reason"):
                _failure_event["reason"] = terminal_error["reason"]
        yield format_sse(_failure_event)
    st.flow = RETURN
    return


async def stream_tool_call_delta(st):
    """Model stream data frame: tool-call deltas, usage, text and thinking deltas."""
    if st.data.get("type") == "tool_call_delta":
        st.flow = CONTINUE
        return
    elif st.data.get("type") == "tool_calls":
        if st._apply_candidate_compaction(st.candidate_index):
            yield st._compacted_sse()
        st.native_tool_calls = st.data.get("calls", [])
        from src.trust.keyvault.proposals import mask_native_calls as _vault_mask_calls
        _vault_mask_calls(st.native_tool_calls)
        logger.info(f"Agent round {st.round_num}: received {len(st.native_tool_calls)} native tool call(s)")
    elif st.data.get("type") == "usage":
        u = st.data.get("data", {})
        st.actual_model = u.get("model") or st.actual_model
        st._round_actual_model = u.get("model") or st._round_actual_model
        normalized_usage = _normalize_usage_counts(
            u.get("input_tokens", 0),
            u.get("output_tokens", 0),
        )
        if normalized_usage is None:
            logger.warning(
                "[agent] ignoring malformed usage event in round %s",
                st.round_num,
            )
            st.flow = CONTINUE
            return
        round_input = normalized_usage["input_tokens"]
        round_output = normalized_usage["output_tokens"]
        st.real_input_tokens += round_input
        st.real_output_tokens += round_output
        st._round_real_input_tokens += round_input
        st._round_real_output_tokens += round_output
        st.last_round_input_tokens = round_input
        st.has_real_usage = True
        st._round_has_real_usage = True
        if u.get("gen_tps"):
            st.backend_gen_tps = u["gen_tps"]
        if u.get("prefill_tps"):
            st.backend_prefill_tps = u["prefill_tps"]
        try:
            st.real_cached_input_tokens += max(0, int(u.get("cached_tokens") or 0))
            if "cached_tokens" in u:
                st.cache_reported = True
        except (TypeError, ValueError):
            pass
        try:
            st.real_cost_usd += float(u.get("cost_usd") or 0.0)
        except (TypeError, ValueError):
            pass
    elif st.data.get("type") == "fallback":
        st.actual_model = st.data.get("answered_by") or st.actual_model
        st.actual_endpoint_id = st.data.get("answered_by_endpoint_id")
        st.actual_endpoint_label = (
            st.data.get("answered_by_endpoint_label") or st.actual_endpoint_label
        )
        if isinstance(st.data.get("answered_by_endpoint_cost_tracked"), bool):
            st.actual_endpoint_cost_tracked = st.data.get(
                "answered_by_endpoint_cost_tracked"
            )
        st.candidate_index = st.data.get("candidate_index")
        if (
            st._pinned_fallback_candidate is None
            and isinstance(st.candidate_index, int)
            and 0 < st.candidate_index < len(st._candidates)
        ):
            st._pinned_fallback_candidate = st._candidates[st.candidate_index]
            st._pinned_fallback_route = (
                st._candidate_route_descriptors[st.candidate_index]
                if st.candidate_index < len(st._candidate_route_descriptors)
                else {}
            )
            st.endpoint_url, st.model, st.headers = st._pinned_fallback_candidate
            answering_state = st._candidate_request_states.get(st.candidate_index)
            if answering_state is None:
                answering_state = await st._build_route_request_state(
                    st.endpoint_url,
                    st.model,
                    st.headers,
                    st.messages,
                    st._pinned_fallback_route or {},
                )
                answering_state["request_messages"] = st._trim_route_request_messages(
                    st.endpoint_url,
                    st.model,
                    answering_state["messages"],
                )
                answering_state["context_length"] = st._route_context_lengths.get(
                    (st.endpoint_url, st.model),
                    st.context_length,
                )
            st.messages = answering_state["messages"]
            st.mcp_schemas = answering_state["mcp_schemas"]
            st._relevant_tools = answering_state["relevant_tools"]
            st._is_api_model = answering_state["is_api_model"]
            st._is_ollama_native = answering_state["is_ollama_native"]
            st._ollama_openai_compat = answering_state["ollama_openai_compat"]
            st._ody_qwen_finetune_model = answering_state["ody_qwen_finetune_model"]
            st._qwen38_tool_router = answering_state["qwen38_tool_router"]
            if st._qwen38_tool_router and st._relevant_tools is not None:
                _router_allowed_policy_names = set()
                for _tool in st._relevant_tools:
                    _router_allowed_policy_names.update(email_tool_policy_names(_tool))
                _router_allowed_policy_names -= st._caller_hard_denials
                st.disabled_tools.difference_update(_router_allowed_policy_names)
                if st.tool_policy and not st.tool_policy.block_all_tool_calls:
                    st.tool_policy = replace(
                        st.tool_policy,
                        disabled_tools=frozenset(
                            set(st.tool_policy.disabled_tools)
                            - _router_allowed_policy_names
                        ),
                        hidden_tools=frozenset(
                            set(st.tool_policy.hidden_tools)
                            - _router_allowed_policy_names
                        ),
                    )
            st.data["pinned_for_run"] = True
        if st._apply_candidate_compaction(st.candidate_index):
            yield st._compacted_sse()
        st._round_actual_model = st.data.get("answered_by") or st.model
        st._round_actual_endpoint_id = st.actual_endpoint_id
        st._round_actual_endpoint_label = st.actual_endpoint_label
        st.data["round"] = st.round_num
        logger.warning(f"[agent] round {st.round_num} fell back: "
                       f"{st.data.get('selected_model')} -> {st.data.get('answered_by')}")
        yield format_sse(st.data)
    elif st.data.get("type") == "model_actual":
        if st._apply_candidate_compaction(
            st.candidate_index if isinstance(st.candidate_index, int) else 0
        ):
            yield st._compacted_sse()
        st.actual_model = st.data.get("model") or st.actual_model
        st._round_actual_model = st.data.get("model") or st._round_actual_model
        st.data["requested_model"] = st.requested_model
        st.data["requested_endpoint_id"] = st.requested_endpoint_id
        st.data["requested_endpoint_label"] = st.requested_endpoint_label
        st.data["endpoint_id"] = st._round_actual_endpoint_id
        st.data["endpoint_label"] = st._round_actual_endpoint_label
        st.data["round"] = st.round_num
        yield format_sse(st.data)
    elif st.data.get("type") == "model_response_ref":
        st.data["round"] = st.round_num
        yield format_sse(st.data)
    elif st.data.get("type") == "finish":
        st._round_finish_reason = str(st.data.get("reason") or "")
    elif "delta" in st.data:
        if st._apply_candidate_compaction(
            st.candidate_index if isinstance(st.candidate_index, int) else 0
        ):
            yield st._compacted_sse()
        _suppress_unavailable_web_delta = False
        if st._compact_memory_list_turn and not st.data.get("thinking"):
            st.flow = CONTINUE
            return
        if st._compact_document_list_turn and not st.data.get("thinking"):
            st.flow = CONTINUE
            return
        if not _suppress_unavailable_web_delta and not st.first_token_received:
            st.time_to_first_token = time.time() - st.total_start
            st.first_token_received = True
        if not st._round_first_token_logged:
            st._round_first_token_logged = True
            logger.info(
                "[agent-timing] first_visible_token round=%s elapsed=%.3fs total_elapsed=%.3fs thinking=%s",
                st.round_num,
                time.time() - st._round_start,
                time.time() - st.total_start,
                bool(st.data.get("thinking")),
            )
        if st.data.get("thinking"):
            st.round_reasoning += st.data["delta"]
            if st._qwen38_tool_router:
                st.flow = CONTINUE
                return
        else:
            _qwen_text_cleanup = (
                st._ody_qwen_finetune_model or st._qwen38_tool_router
            )
            _delta_text = (
                _strip_doc_model_artifacts(st.data["delta"])
                if _qwen_text_cleanup
                else st.data["delta"]
            )
            st.round_response += _delta_text
            st.data["delta"] = _delta_text
            if st._is_api_model:
                if st._streamed_tool_markup or _streamed_tool_markup_starts(_delta_text):
                    st._streamed_tool_markup += _delta_text
                    if _streamed_tool_markup_starts(st._streamed_tool_markup):
                        if not _streamed_tool_markup_complete(st._streamed_tool_markup):
                            st.flow = CONTINUE
                            return
                        _delta_text = strip_tool_blocks(
                            st._streamed_tool_markup,
                            skip_fenced=True,
                        ).strip()
                    else:  # a plain "<", no tag after all
                        _delta_text = st._streamed_tool_markup
                    st._streamed_tool_markup = ""
                    if not _delta_text:
                        st.flow = CONTINUE
                        return
                    st.data["delta"] = _delta_text
            st.full_response += _delta_text
        if not _suppress_unavailable_web_delta and not (
                st.round_num == st._held_round and not st.data.get("thinking")):
            _qwen_buffered_route = bool(
                st._ody_qwen_finetune_model or st._qwen38_tool_router
            )
            if st.data.get("thinking") or not _qwen_buffered_route:
                st.data["round"] = st.round_num
                yield format_sse(st.data)
            else:
                _next_qwen_visible = _incremental_qwen_visible_text(
                    st.round_response
                )
                if (
                    _next_qwen_visible
                    and _next_qwen_visible.startswith(
                        st._qwen_live_visible_text
                    )
                ):
                    _live_delta = _next_qwen_visible[
                        len(st._qwen_live_visible_text):
                    ]
                    if _live_delta:
                        st._qwen_live_visible_text = _next_qwen_visible
                        st._qwen_round_streamed_live = True
                        _live_data = dict(st.data)
                        _live_data["delta"] = _live_delta
                        _live_data["round"] = st.round_num
                        yield format_sse(_live_data)
    elif st.data.get("error"):
        err_msg = st.data.get("error", "unknown")
        logger.error(f"Agent round {st.round_num}: stream error: {err_msg}")
        yield format_sse({"delta": chr(10) + chr(10) + "*[Stream error: " + str(err_msg) + "]*"})


async def resolve_round_tool_blocks(st):
    """Round end: resolve tool blocks, audits, unoffered and malformed calls."""
    logger.info(
        "[agent-timing] round_stream_done round=%s elapsed=%.3fs text_chars=%s tool_calls=%s first_event=%s first_token=%s finish=%s",
        st.round_num,
        time.time() - st._round_start,
        len(st.round_response),
        len(st.native_tool_calls),
        st._round_first_event_logged,
        st._round_first_token_logged,
        st._round_finish_reason or "-",
    )
    if st._streamed_tool_markup and not _STREAMED_TOOL_MARKUP_START_RE.search(st._streamed_tool_markup):
        # Answer ended on a "<": text, not a cut tag
        st.full_response += st._streamed_tool_markup
        yield format_sse({"delta": st._streamed_tool_markup, "round": st.round_num})
        st._streamed_tool_markup = ""
    yield format_sse({"type": "finish", "reason": st._round_finish_reason, "round": st.round_num})
    st._empty_final_thinking_off = False
    st._finalize_round_usage()
    _bucket = st.usage_buckets[-1] if st.usage_buckets else None
    if _bucket and _bucket.get("round") == st.round_num:
        from src.agent.loop_turn_request import context_live_event
        _live = context_live_event(st, _bucket["input_tokens"] + _bucket["output_tokens"], _bucket["usage_source"])
        if _live:
            yield _live
    from src.agent import malformed_calls
    st.dropped_calls = []
    st.round_notes = []
    if st.native_tool_calls and malformed_calls.handle(st, _callable_tool_names(st.turn_contract, st._tool_names_sent)):
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    _recover_unoffered_local_tools = None
    if st._tui_local_execution_turn:
        _recover_unoffered_local_tools = _tui_local_execution_allowlist()
        _recover_unoffered_local_tools.update({
            "get_workspace", "ls", "read_file", "grep", "glob", "find",
        })
    _automation_outside = _automation_outside_review_tools(st.disabled_tools)
    if _automation_outside:
        _recover_unoffered_local_tools = set(_recover_unoffered_local_tools or ()) | _automation_outside
    _allow_fenced_for_api = (
        st._terminal_completion_contract
        or bool(st.normalized_external_tool_schemas and st.force_textual_tool_transport)
    )
    st.tool_blocks, st.used_native, st.converted_calls = _resolve_tool_blocks(
        st.round_response,
        st.native_tool_calls,
        st.round_num,
        is_api_model=(st._is_api_model and not st.guide_only),
        allow_fenced_for_api=_allow_fenced_for_api,
        active_document=st.active_document,
        last_user=st._last_user,
        offered_tool_names=_callable_tool_names(st.turn_contract, st._tool_names_sent),
        recover_unoffered_tool_names=_recover_unoffered_local_tools,
        passthrough_tool_names={
            schema["function"]["name"]
            for schema in st.normalized_external_tool_schemas
        },
        declared_tool_names={
            schema["function"]["name"]
            for schema in st.normalized_external_tool_schemas
        },
        declared_tool_schemas=st.normalized_external_tool_schemas,
        dropped=st.dropped_calls,
    )
    # Unpaired tool tags (doubled / lost when batching): calls read anyway; model + log told
    _unpaired = unpaired_tool_tags(st.round_response) if (st.tool_blocks or st.dropped_calls) else []
    if _unpaired:
        logger.warning("[agent] round %s: tool markup repaired, unpaired tags: %s", st.round_num,
                       ", ".join(_unpaired))
        st.round_notes.append(TOOL_MARKUP_REPAIRED_NOTE.format(tags=", ".join(_unpaired)))
    if not st.used_native and st.tool_blocks:
        from src.tools import use_tool as _use_tool
        st._round_call_spans = executed_tool_spans([(_span, _use_tool.unwrap_blocks(_blocks)) for _span, _blocks in tool_call_spans(
            st.round_response,
            skip_fenced=(st._is_api_model and not st.guide_only and not _allow_fenced_for_api),
            additional_tool_names={
                schema["function"]["name"]
                for schema in st.normalized_external_tool_schemas
            },
            additional_tool_schemas=st.normalized_external_tool_schemas,
        )], st.tool_blocks)
    if not st.used_native and st.tool_blocks:
        from src.trust.keyvault import proposals as _vault_props
        st._vault_props = _vault_props
        st.tool_blocks, st._vault_taken = st._vault_props.mask_text_calls(st.tool_blocks)
        if st._vault_taken:
            # The model's context keeps what it wrote, byte for byte (it must be able to check it); only what
            # is shown or logged is masked. Deleting the chat removes it.
            st._round_unmasked = (st.round_num, st.round_response)
            st.round_response = st._vault_props.mask_text(st.round_response, st._vault_taken)
            st.full_response = st._vault_props.mask_text(st.full_response, st._vault_taken)
            st._round_call_spans = [st._vault_props.mask_text(s, st._vault_taken) for s in st._round_call_spans]
            if st.session_id:
                from src.agent.runs import scrub_buffer as _scrub_run_buffer
                _scrub_run_buffer(st.session_id, lambda ev: st._vault_props.mask_text(ev, st._vault_taken))
            yield format_sse({"type": "round_text_masked", "text": st.round_response, "round": st.round_num})
    _requested_tool_names = sorted({
        str(call.get("name") or "")
        for call in st.native_tool_calls
        if str(call.get("name") or "").strip()
    })
    _accepted_tool_names = sorted({
        str(block.tool_type)
        for block in st.tool_blocks
        if str(getattr(block, "tool_type", "") or "").strip()
    })
    _accepted_tool_name_set = set(_accepted_tool_names)
    _resolution_audit = {
        "type": "tool_resolution_audit",
        "round": st.round_num,
        "requested_tools": _requested_tool_names,
        "accepted_tools": _accepted_tool_names,
        "requested_not_accepted": sorted(
            name
            for name in _requested_tool_names
            if not _native_tool_name_was_accepted(
                name, _accepted_tool_name_set
            )
        ),
        "used_native": bool(st.used_native),
    }
    logger.info("[agent-routing-audit] %s", json.dumps(_resolution_audit, sort_keys=True))
    st._malformed_native_tool_names = set(
        _resolution_audit["requested_not_accepted"]
    )
    if st._round_finish_reason == "length" and st.tool_blocks:
        from src.tools.utils import cut_off_args
        st.tool_blocks = [cut_off_args(block) for block in st.tool_blocks]
    yield format_sse(_resolution_audit)
    if not st.used_native and st.round_response:
        from src.agent.transcript_echo import ECHO_NOTE, ECHO_NUDGE, is_echo, strip_echo
        if is_echo(st.round_response):
            st._echo_seen = True
            _echo_buffered = bool(st._ody_qwen_finetune_model or st._qwen38_tool_router)
            _echo_streamed = (st._qwen_live_visible_text if _echo_buffered
                              else st.full_response[min(st._round_full_start, len(st.full_response)):])
            if st.tool_blocks:
                logger.warning("[agent] dropped %d text call(s) parsed out of an echoed call transcript",
                               len(st.tool_blocks))
            st.tool_blocks, st.converted_calls, st._round_call_spans = [], [], []
            st.full_response = st.full_response[:min(st._round_full_start, len(st.full_response))].rstrip()
            if str(_echo_streamed or "").strip():
                yield format_sse({"type": "retract_round_text", "text": _echo_streamed, "current": True, "echo": True, "round": st.round_num})
            st._qwen_live_visible_text = ""
            st._qwen_round_streamed_live = False
            if not st._echo_retry_sent and not st._force_answer and not st.guide_only and (st._tool_names_sent or st._relevant_tools):
                st._echo_retry_sent = True
                logger.warning(
                    "[agent] round %s wrote a transcript of tool calls instead of calling (%d chars); "
                    "retrying the round once", st.round_num, len(st.round_response))
                st.messages.append({"role": "system", "content": ECHO_NUDGE})
                yield format_sse({"type": "agent_step", "round": st.round_num + 1})
                st.flow = CONTINUE
                return
            st._echo_delivered = True
            _echo_clean = strip_echo(st.round_response)
            logger.warning(
                "[agent] round %s wrote a transcript of tool calls again (%d chars, %d kept); "
                "delivered with a note, nothing run", st.round_num, len(st.round_response), len(_echo_clean))
            st.round_response = (_echo_clean + "\n\n" if _echo_clean else "") + ECHO_NOTE
            st.full_response = st.full_response + ("\n\n" if st.full_response else "") + st.round_response
            if not _echo_buffered and st.round_num != st._held_round:
                yield format_sse({"delta": st.round_response, "round": st.round_num})
    if _unoffered_web_search_should_synthesize(
        _resolution_audit["requested_not_accepted"],
        accepted_tools=_accepted_tool_names,
        tool_events=st.tool_events,
    ):
        st._force_answer = True
        st.messages.append({
            "role": "system",
            "content": (
                "Web search is not available in this round, but authoritative "
                "source evidence has already been retrieved. Stop using tools and "
                "answer the user's complete request from that evidence now. Cover "
                "every requested fact, comparison, and caveat, and cite the source "
                "URLs present in the retrieved evidence."
            ),
        })
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    _unoffered_names = (
        _unoffered_native_call_names(
            st.native_tool_calls,
            _callable_tool_names(st.turn_contract, st._tool_names_sent),
            _accepted_tool_name_set,
            recoverable=_recover_unoffered_local_tools,
        )
        if (st._is_api_model and not st.guide_only and not st.tool_blocks
            and not str(st.round_response or "").strip()
            and st._unoffered_call_feedback_count < 2)
        else []
    )
    if _unoffered_names:
        st._unoffered_call_feedback_count += 1
        st._unoffered_asked = _unoffered_names
        st.messages.append({
            "role": "system",
            "content": _unoffered_call_feedback(
                _unoffered_names, st._tool_names_sent, _callable_tool_names(st.turn_contract, st._tool_names_sent)),
        })
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    _malformed_usage = (
        _malformed_offered_call_usage(
            st.native_tool_calls,
            _callable_tool_names(st.turn_contract, st._tool_names_sent),
            _accepted_tool_name_set,
        )
        if (st._is_api_model and not st.guide_only and not st.tool_blocks
            and not str(st.round_response or "").strip())
        else ""
    )
    if _malformed_usage:
        st.messages.append({"role": "system", "content": _malformed_usage})
        yield format_sse({"type": "agent_step", "round": st.round_num + 1})
        st.flow = CONTINUE
        return
    st._malformed_write_missing = (
        tuple(
            EvidenceLedger.from_tool_events(
                st.tool_events,
                st._completion_requirements,
            ).evaluate().missing_artifacts
        )
        if st._artifact_recovery_enabled
        else ()
    )
