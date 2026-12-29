"""Turn setup phases: request-state closures, history, round counters, route schemas."""

import collections
import json
import logging
import re
import time
from core.sse import format_sse
from pathlib import Path
from src.agent.context.compactor import maybe_compact
from src.agent.evidence import requirements_from_runtime_context
from src.agent.loop_common import (
    _completion_verifier_request, _message_content_text, _restore_automation_run_context,
    _small_local_context,
)
from src.agent.loop_context import (
    _add_turn_note, _append_agent_directive, continued_turn, _strip_agent_injected_messages, _tui_local_network_directive,
    _tui_local_workspace_directive, _tui_read_only_inspection_directive, _tui_runtime_directive,
)
from src.agent.loop_evidence_requests import (
    _local_media_needs_web_lookup, _native_local_media_inputs,
    _request_authorizes_workspace_mutation_completion, _requested_artifact_readback,
    _requested_post_edit_verification, _visual_text_extraction_requested,
)
from src.agent.loop_plan import (
    build_active_plan_note, has_steps_to_do, LONG_OUTPUT_DIRECTIVE, long_output_to_page, PLAN_CARDS_DIRECTIVES,
    ASK_DIRECTIVE, PLAN_MODE_DIRECTIVE, plan_note_pieces,
)
from src.agent.loop_prompt import _build_system_prompt
from src.agent.loop_prompt_text import (
    _ADMIN_TOOLS, _blocked_network_recovery_tools, _compact_native_artifact_schemas,
    _compact_native_artifact_tools, _compact_native_media_analysis_tools, _compact_native_route_tools,
)
from src.agent.loop_requests import _tui_local_workspace_turn
from src.agent.loop_results import _turn_wire_bounds
from src.agent.loop_tool_surface import (
    _ADMIN_SCHEMA_NAMES, _agent_route_tool_mode, _apply_tool_surface_to_schemas,
    _configured_model_tool_surface, _drop_legacy_email_alias_schemas_when_mcp_available,
    _is_odysseus_qwen_model, _is_qwen38_tool_router, _MCP_KEYWORDS, _native_tools_temporarily_disabled,
    _normalize_model_tool_surface, _thinking_mode_for_route,
)
from src.agent.loop_web import _has_answer_before_request, _web_followup_context_directive
from src.agent.web_recovery import WebRecoveryBudget
from src.constants import SURFACE_TUI
from src.models.context import estimate_tokens, is_local_endpoint
from src.models.text_helpers import strip_closed_think_blocks
from src.tools import budget as _tool_budget
from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
from src.trust.policy import GUIDE_ONLY_DIRECTIVE, WEB_TOOL_NAMES
from typing import Optional

logger = logging.getLogger("src.agent.loop")


def setup_request_state_closure(st):
    """Define the per-route request state builder."""
    async def _build_route_request_state(
        candidate_url,
        candidate_model,
        candidate_headers,
        source_messages,
        route_descriptor: Optional[dict] = None,
        force_textual_tools: bool = False,
        measured_extra_tokens: Optional[int] = None,
    ):
        compaction_state: Dict = {}
        compacted_source = list(source_messages)
        _source_direct_user_texts = {
            _message_content_text(message).strip()
            for message in compacted_source
            if (
                isinstance(message, dict)
                and message.get("role") == "user"
                and not (
                    (message.get("metadata") or {}).get("trusted") is False
                    and (message.get("metadata") or {}).get("source")
                )
                and not message.get("_agent_injected")
            )
        }
        if st._last_user_full.strip() and st._last_user_full.strip() not in _source_direct_user_texts:
            logger.warning(
                "[agent-context] source missing direct user turn; reattaching before compaction: %r",
                st._last_user_full[:160],
            )
            compacted_source.append({
                "role": "user",
                "content": st._last_user_full,
                "_protected": True,
            })
        was_compacted = False
        if st.defer_context_shaping or st.fallbacks or measured_extra_tokens is not None:
            from src.agent.prompt.usage import compaction_extra_tokens
            compacted_source, _candidate_context, was_compacted = await maybe_compact(
                None,
                candidate_url,
                candidate_model,
                compacted_source,
                candidate_headers,
                owner=st.owner,
                persist=False,
                compaction_state=compaction_state,
                extra_tokens=(
                    measured_extra_tokens if measured_extra_tokens is not None
                    else compaction_extra_tokens(
                        compacted_source, owner=st.owner, session_id=st.session_id,
                    )
                ),
            )
            compacted_source = _restore_automation_run_context(source_messages, compacted_source)
        is_ody = (
            _is_odysseus_qwen_model(candidate_model)
            and not _is_qwen38_tool_router(candidate_model)
        )
        route_tools = st._route_relevant_tools(candidate_model)
        is_api, is_native_ollama, is_ollama_compat = _agent_route_tool_mode(
            candidate_url,
            candidate_model,
            st.owner,
            headers=candidate_headers,
        )
        tool_surface = _configured_model_tool_surface(
            candidate_url,
            candidate_model,
            st.owner,
            headers=candidate_headers,
            endpoint_id=(route_descriptor or {}).get("endpoint_id"),
        )
        textual_tools = (
            st.force_textual_tool_transport
            or force_textual_tools
            or _native_tools_temporarily_disabled(candidate_url, candidate_model)
        )
        if textual_tools:
            is_api = False
            is_native_ollama = False
            is_ollama_compat = False
            if tool_surface != "none":
                tool_surface = ""
        elif st.normalized_external_tool_schemas:
            is_api = True
        if tool_surface in {"compact", "full"}:
            is_api = True
        prompt_compact = (
            tool_surface != "full"
            and (is_api or is_native_ollama or is_ollama_compat)
        )
        if tool_surface == "compact":
            route_tools = _compact_native_route_tools(
                route_tools,
                st._last_user,
                st._intent_domains,
            )
            if route_tools is not None and st.workspace and _native_local_media_inputs(
                st._last_user, st.client_runtime_context
            ):
                local_pdf_input = any(
                    Path(path).suffix.casefold() == ".pdf"
                    for path in _native_local_media_inputs(
                        st._last_user, st.client_runtime_context
                    )
                )
                _ocr_requested = _visual_text_extraction_requested(st._last_user)
                _local_media_tools = (
                    {"extract_text"}
                    if _ocr_requested
                    else {"inspect_media", "transcribe_media", "bash", "read_file", "ls"}
                )
                if local_pdf_input and st._artifact_creation_requested:
                    _local_media_tools.discard("bash")
                if local_pdf_input:
                    _local_media_tools.add("web_fetch")
                route_tools.update(_local_media_tools - set(st.disabled_tools))
                if (
                    not re.search(r"https?://", st._last_user, re.IGNORECASE)
                    and not _local_media_needs_web_lookup(st._last_user)
                ):
                    _irrelevant_local_media_web_tools = set(WEB_TOOL_NAMES) | {
                        "youtube_tool"
                    }
                    if local_pdf_input:
                        _irrelevant_local_media_web_tools.discard("web_fetch")
                    route_tools.difference_update(_irrelevant_local_media_web_tools)
        if st.turn_contract is not None:
            route_tools = set(st.turn_contract.offered)
        if prompt_compact and route_tools is not None:
            route_tools.update(
                _blocked_network_recovery_tools(st.tool_events)
                - set(st.disabled_tools)
            )
        if prompt_compact and st._native_terminal_runtime and route_tools is not None:
            _prompt_media_inputs = _native_local_media_inputs(
                st._last_user, st.client_runtime_context
            )
            if st._native_artifact_runtime and st._artifact_creation_requested:
                route_tools = _compact_native_artifact_tools(
                    route_tools,
                    text=st._last_user,
                    artifacts=st._workspace_artifacts,
                    media_inputs=_prompt_media_inputs,
                )
            elif _prompt_media_inputs:
                route_tools = _compact_native_media_analysis_tools(
                    route_tools,
                    text=st._last_user,
                    media_inputs=_prompt_media_inputs,
                )
        prompt_route_tools = set() if tool_surface == "none" else route_tools
        clean_source = _strip_agent_injected_messages(compacted_source)
        if st.normalized_external_tool_schemas:
            _preserve_external_tool_reasoning = bool(
                is_local_endpoint(candidate_url)
                and (
                    _is_odysseus_qwen_model(candidate_model)
                    or re.search(r"(?:qwen3\.5|qwen35)", str(candidate_model or ""), re.I)
                )
            )
            external_source = [
                {
                    key: value
                    for key, value in message.items()
                    if (
                        key not in {"reasoning", "reasoning_content"}
                        or (
                            _preserve_external_tool_reasoning
                            and message.get("role") == "assistant"
                            and key == "reasoning_content"
                        )
                    )
                }
                for message in clean_source
            ]
            caller_instructions = [
                str(message.get("content") or "").strip()
                for message in external_source
                if message.get("role") == "system"
                and str(message.get("content") or "").strip()
            ]
            external_contract = (
                "You are operating inside a request-scoped environment. Use only the "
                "functions declared by this API request. Execute required actions, use "
                "tool observations as state, and do not claim success without evidence."
            )
            if caller_instructions:
                external_contract += "\n\n" + "\n\n".join(caller_instructions)
            route_messages = [
                {"role": "system", "content": external_contract},
                *[message for message in external_source if message.get("role") != "system"],
            ]
            route_mcp_schemas = []
        else:
            _session_skills_disabled = st.suppress_skills or (
                getattr(st.history_session, "skill_injection_enabled", True) is False
            )
            try:
                from src.models.context import cached_context_length as _prompt_window_for
                _prompt_window = int(_prompt_window_for(candidate_url or "", candidate_model or "")
                                     or st.context_length or 0)
            except Exception:
                _prompt_window = 0
            _prompt_window_token = _tool_budget.use_window(_prompt_window)
            try:
                route_messages, route_mcp_schemas = _build_system_prompt(
                    clean_source,
                    candidate_model,
                    st._prompt_active_document,
                    st.mcp_mgr,
                    st.disabled_tools,
                    # Admin intent never widens bound contract.
                    needs_admin=st._needs_admin and st.turn_contract is None,
                    relevant_tools=prompt_route_tools,
                    preserve_conversation=st.turn_contract is not None,
                    mcp_disabled_map=st._mcp_disabled_map,
                    compact=prompt_compact,
                    owner=st.owner,
                    suppress_local_context=st.guide_only or st.review_source == "lookout",
                    suppress_skills=(
                        _session_skills_disabled
                        or (st._low_signal_turn and not st._matched_skill_turn)
                    ),
                    active_email=st.active_email,
                    workspace=st.workspace,
                    client_runtime_context=st.client_runtime_context,
                    compact_manual=_small_local_context(candidate_url, candidate_model, st.context_length),
                )
            finally:
                _tool_budget.reset_window(_prompt_window_token)
        _direct_user_texts = {
            _message_content_text(message).strip()
            for message in route_messages
            if (
                isinstance(message, dict)
                and message.get("role") == "user"
                and not (
                    (message.get("metadata") or {}).get("trusted") is False
                    and (message.get("metadata") or {}).get("source")
                )
                and not message.get("_agent_injected")
            )
        }
        if st._last_user_full.strip() and st._last_user_full.strip() not in _direct_user_texts:
            logger.warning(
                "[agent-context] reattaching missing direct user turn before provider request: %r",
                st._last_user_full[:160],
            )
            route_messages.append({"role": "user", "content": st._last_user_full})
        if textual_tools and st.normalized_external_tool_schemas:
            contract_lines = [
                "Environment tools declared for this turn follow. A tool-call response MUST contain exactly",
                "one fenced block whose language tag is the declared function name and whose body is one JSON",
                "object. Format: ```function_name followed by the JSON object and a closing ```. Never emit",
                "bare JSON, never use `json` as the language tag, and never batch several calls in one response.",
                "Do not solve state-changing requests mentally; execute one tool, inspect its output, then continue.",
            ]
            for schema in st.normalized_external_tool_schemas:
                function = schema["function"]
                if (function["name"] in st._caller_hard_denials
                        or (st.delegated_credential and st.delegated_tool_is_blocked(function["name"]))):
                    continue
                contract_lines.append(
                    f"- {function['name']}: {function.get('description') or 'Environment operation'}; "
                    f"arguments={json.dumps(function.get('parameters') or {}, separators=(',', ':'))}"
                )
            _append_agent_directive(route_messages, "\n".join(contract_lines))
        qwen_tool_router_mode = _is_qwen38_tool_router(candidate_model)
        if st._contextual_weather_status_followup and not st.guide_only:
            _add_turn_note(
                route_messages,
                "A recent turn in this chat ran get_weather. If this message follows up on that forecast, call get_weather again for current data, including tomorrow; do not ask for a location already established in the conversation.",
            )
        if (
            st._contextual_web_tool_followup
            and not st.guide_only
            and _has_answer_before_request(source_messages)
        ):
            _add_turn_note(
                route_messages,
                _web_followup_context_directive(source_messages, st._last_user),
            )
        _qwen_tui_compact_workspace = bool(
            qwen_tool_router_mode
            and isinstance(st.client_runtime_context, dict)
            and str(st.client_runtime_context.get("surface") or "").strip().lower()
            in {SURFACE_TUI, "tui"}
            and (
                st.client_runtime_context.get("host_shell_bridge")
                or st.client_runtime_context.get("hostShellBridge")
            )
            and _tui_local_workspace_turn(
                st._retrieval_query or st._last_user,
                workspace=st.workspace,
                client_runtime_context=st.client_runtime_context,
            )
        )
        if not _qwen_tui_compact_workspace:
            _runtime_directive = _tui_runtime_directive(st.client_runtime_context)
            if _runtime_directive:
                _append_agent_directive(route_messages, _runtime_directive)
            if _tui_local_workspace_turn(
                st._retrieval_query or st._last_user,
                workspace=st.workspace,
                client_runtime_context=st.client_runtime_context,
            ):
                _append_agent_directive(route_messages, _tui_local_workspace_directive())
            if st._tui_local_inspection_turn:
                _append_agent_directive(route_messages, _tui_read_only_inspection_directive())
            if st._tui_local_network_turn:
                _append_agent_directive(route_messages, _tui_local_network_directive())
        if st.plan_mode and not st.guide_only:
            _add_turn_note(route_messages, ASK_DIRECTIVE if st.run_security.ask_only else PLAN_MODE_DIRECTIVE)
        elif st.approved_plan and st.approved_plan.strip() and not st.guide_only:
            _add_turn_note(route_messages, build_active_plan_note(st.approved_plan, st._pinned_plan),
                           once=plan_note_pieces() if continued_turn(route_messages) else ())
        if (not st.plan_mode and not st.guide_only and st._plan_cards_key and st._interactive_chat_turn
                and "propose_plan" not in st.disabled_tools and not has_steps_to_do(st)):
            _add_turn_note(route_messages, PLAN_CARDS_DIRECTIVES[st._plan_cards_key])
        if st._interactive_chat_turn and long_output_to_page():
            _append_agent_directive(route_messages, LONG_OUTPUT_DIRECTIVE)
        if st.guide_only:
            _append_agent_directive(route_messages, GUIDE_ONLY_DIRECTIVE)
        if measured_extra_tokens is None:
            try:
                from src.agent.context.compactor import compaction_start_percent
                from src.models.context import get_context_length as _ctx_len
                from src.agent.prompt.usage import compaction_extra_tokens
                _ctx = int(_ctx_len(candidate_url, candidate_model) or 0)
                _assembled = estimate_tokens(route_messages) + compaction_extra_tokens(
                    route_messages, owner=st.owner, session_id=st.session_id)
                if _ctx and _assembled * 100 / _ctx >= compaction_start_percent(_ctx):
                    _measured = max(0, _assembled - estimate_tokens(compacted_source))
                    logger.info(
                        "[agent-context] assembled prompt %s/%s tokens over the compaction "
                        "threshold; compacting with the measured overhead (%s)",
                        _assembled, _ctx, _measured,
                    )
                    return await st._build_route_request_state(
                        candidate_url, candidate_model, candidate_headers, source_messages,
                        route_descriptor, force_textual_tools, measured_extra_tokens=_measured,
                    )
            except Exception as _recheck_error:
                logger.warning("[agent-context] assembled-prompt compaction check skipped: %s",
                               _recheck_error)
        return {
            "messages": route_messages,
            "mcp_schemas": route_mcp_schemas,
            "relevant_tools": prompt_route_tools,
            "is_api_model": is_api,
            "is_ollama_native": is_native_ollama,
            "ollama_openai_compat": is_ollama_compat,
            "tool_surface": tool_surface,
            "ody_qwen_finetune_model": is_ody,
            "qwen38_tool_router": _is_qwen38_tool_router(candidate_model),
            "thinking_mode": st.thinking_mode or _thinking_mode_for_route(
                model=candidate_model,
                tool_surface=tool_surface,
                domains=st._intent_domains,
                url=candidate_url,
            ),
            "compaction_state": compaction_state,
            "was_compacted": was_compacted,
            "textual_tool_transport": textual_tools,
        }
    st._build_route_request_state = _build_route_request_state


async def setup_history_and_counters(st):
    """History reconcile, run security, metrics and round counters."""
    st.tool_events = []
    st._initial_route_source_messages = st.messages
    if st.history_session is not None:
        try:
            _authoritative_history = list(st.history_session.get_context_messages() or [])

            def _is_direct_conversation_message(_message):
                if not isinstance(_message, dict) or _message.get("role") not in {"user", "assistant"}:
                    return False
                if _message.get("_agent_injected"):
                    return False
                _metadata = _message.get("metadata") or {}
                return not (
                    _metadata.get("trusted") is False
                    and _metadata.get("source")
                )

            _source_direct = [
                item for item in st.messages if _is_direct_conversation_message(item)
            ]
            _history_direct = [
                item for item in _authoritative_history
                if _is_direct_conversation_message(item)
            ]
            if len(_history_direct) > len(_source_direct) and _source_direct:
                _latest_source = _source_direct[-1]
                _nonconversation_prefix = [
                    item for item in st.messages
                    if not _is_direct_conversation_message(item)
                ]
                st._initial_route_source_messages = [
                    *_nonconversation_prefix,
                    *_history_direct[:-1],
                    _latest_source,
                ]
                logger.warning(
                    "[agent-context] restored %d missing session antecedent(s) before route shaping",
                    len(_history_direct) - len(_source_direct),
                )
        except Exception as _history_reconcile_error:
            logger.warning(
                "[agent-context] authoritative session reconciliation skipped: %s",
                _history_reconcile_error,
            )
    st._route_state = await st._build_route_request_state(
        st.endpoint_url,
        st.model,
        st.headers,
        st._initial_route_source_messages,
        st.requested_route,
    )
    st.messages = st._route_state["messages"]
    st.mcp_schemas = st._route_state["mcp_schemas"]
    st._relevant_tools = st._route_state["relevant_tools"]
    st._is_api_model = st._route_state["is_api_model"]
    st._is_ollama_native = st._route_state["is_ollama_native"]
    st._ollama_openai_compat = st._route_state["ollama_openai_compat"]
    if st.approved_plan and st.approved_plan.strip() and not st.guide_only:
        logger.info("[plan] pinned approved plan (%d chars) for execution turn", len(st.approved_plan))
    st.prep_timings["prompt_build"] = time.time() - st._t2
    st._wire_bounds = _turn_wire_bounds(st.messages)
    st._wire_user = st.messages[st._wire_bounds[1]] if st._wire_bounds else None

    _t3 = time.time()
    st._initial_route_request_messages = st._trim_route_request_messages(
        st.endpoint_url,
        st.model,
        st.messages,
    )
    st._initial_route_context_length = st._route_context_lengths.get(
        (st.endpoint_url, st.model),
        st.context_length,
    )
    st.prep_timings["context_trim"] = time.time() - _t3
    try:
        st._tool_budget_prompt_tokens = estimate_tokens(
            [m for m in st._initial_route_request_messages if isinstance(m, dict) and m.get("role") == "system"])
    except Exception:
        st._tool_budget_prompt_tokens = 0
    _tool_budget.use_window(st._initial_route_context_length or 0, st._tool_budget_prompt_tokens)

    st.run_security.observe_messages(st._initial_route_request_messages)
    agent_prompt_tokens = estimate_tokens(st._initial_route_request_messages)
    logger.info(
        "[agent-timing] prep_done model=%s prompt_tokens=%s context_length=%s prep=%s",
        st.model,
        agent_prompt_tokens,
        st.context_length,
        {k: round(v, 3) for k, v in st.prep_timings.items()},
    )
    yield format_sse({'type': 'agent_prep', 'data': {k: round(v, 3) for k, v in st.prep_timings.items()}})

    st.full_response = ""
    st.total_start = time.time()
    st.time_to_first_token = None
    st.first_token_received = False
    st.round_texts = []
    st._turn_executed_spans = []
    st.round_models = []
    st.round_endpoint_ids = []
    st.round_endpoint_labels = []
    st._effectful_used = False
    st._verifier_rounds = 0
    st._verifier_instruction = _completion_verifier_request(st._last_user_full, st.messages)
    st._completion_requirements = requirements_from_runtime_context(
        st.client_runtime_context,
        instruction=st._verifier_instruction,
    )
    st._terminal_completion_contract = bool(
        isinstance(st.client_runtime_context, dict)
        and st.client_runtime_context.get("terminal_agent") is True
    )
    st._artifact_recovery_enabled = bool(
        st._terminal_completion_contract
        and st.client_runtime_context.get("artifact_recovery_enabled", True) is not False
    )
    st._evidence_repair_rounds = 0
    st._artifact_completion_nudges = 0
    st._artifact_finish_nudge_sent = False
    st._artifact_finish_correction_seen = False
    st._artifact_finish_post_correction_tool_used = False
    st._artifact_finish_post_correction_mutation_seen = False
    st._artifact_finish_convergence_sent = False
    st._local_media_source_nudge_sent = False
    st._unreadable_call_retry_sent = False
    st._local_media_evidence_block_count = 0
    st._artifact_failed_batch_repairs = 0
    st._artifact_failed_mutation_batches = 0
    st._artifact_failed_mutation_attempts = 0
    st._artifact_observation_only_rounds = 0
    st._artifact_final_response_recoveries = 0
    st._artifact_followthrough_deferrals = 0
    st._artifact_followthrough_media_inspections = 0
    st._artifact_body_handoff_attempts = 0
    st._malformed_write_body_handoff_attempts = 0
    st._unoffered_call_feedback_count = 0
    st._unoffered_asked = []
    st._artifact_observation_rounds = 0
    st._artifact_source_recovery_cycles = 0
    st._artifact_no_action_rounds = 0
    st._web_evidence_recovery_rounds = 0
    st._web_execution_budget = WebRecoveryBudget()
    st._artifact_mutation_only_mode = False
    st._artifact_acquisition_recovery_active = False
    st._artifact_recovery_relevant_tools = None
    st._declared_verifier_force_command = ""
    st.real_input_tokens = 0
    st.real_output_tokens = 0
    st.last_round_input_tokens = 0
    st.has_real_usage = False
    st.backend_gen_tps = 0
    st.backend_prefill_tps = 0
    st.real_cached_input_tokens = 0
    st.cache_reported = False
    st.real_cost_usd = 0.0
    st.requested_model = st.model
    st.actual_model = st.model
    st.actual_endpoint_id = st.requested_endpoint_id
    st.actual_endpoint_label = st.requested_endpoint_label
    st.actual_endpoint_cost_tracked = st.requested_endpoint_cost_tracked
    st.usage_buckets = []
    st.total_tool_calls = 0
    st._ody_notes_tool_completed = False
    st._qwen_terminal_summary_completed = False
    st._tui_test_request = bool(
        st._tui_local_execution_turn
        and re.search(
            r"\btest\s+now\b|\b(?:run|execute|rerun|re-run)\b.{0,40}\b(?:tests?|test suite|pytest)\b",
            st._last_user,
            re.IGNORECASE,
        )
    )
    _tui_test_completed = False
    st._tui_test_summary_text = ""
    _tui_local_read_request = bool(
        st._tui_local_execution_turn
        and not st._tui_test_request
        and not st._tui_local_network_turn
        and re.search(
            r"\b(?:local\s+project|local\s+repo|local\s+codebase|workspace|"
            r"top[- ]level\s+files|project\s+files|current\s+directory|"
            r"my\s+computer)\b",
            st._last_user,
            re.IGNORECASE,
        )
    )
    st._calendar_effect_anchor = ""
    st._pinned_fallback_candidate = None
    st._pinned_fallback_route = None
    st._last_route_request_messages = st._initial_route_request_messages
    st._last_route_context_length = st._initial_route_context_length
    st._last_route_tools = None

    st._recent_call_sigs = collections.deque(maxlen=6)
    st._stuck_rounds = 0
    st._blocked_status_rounds = 0
    st._read_only_inspection_rounds = 0
    st._call_freq = collections.Counter()
    st._last_tool_result_sig = ""
    st._unchanged_tool_result_rounds = 0
    st._failed_tool_rounds = 0
    st._repeated_failed_rounds = 0
    st._failed_round_sigs = set()
    st._failed_round_streak = 0
    st._workspace_mutation_epoch = 0
    st._failed_call_history = {}
    st._successful_read_call_history = {}
    st._tui_local_network_completed = False
    st._web_search_queries = []
    st._web_search_completed = False
    st._last_web_search_output = ""
    st._last_web_retry_round_response = ""
    st._web_fetch_pagination_counts = collections.Counter()
    st._compact_memory_list_turn = False
    st._memory_listing_summary = ""
    st._compact_document_list_turn = False
    st._force_answer = False
    st._pending_refused_round_drops = []
    st._draft_turn_end = False
    st._loop_breaker_force_answer_used = False
    _calendar_completion_nudge_sent = False
    st._host_bridge_failed_turn = False
    st._pending_host_shell_poll_job_id = ""
    st._intent_nudge_count = 0
    st._MAX_INTENT_NUDGES = 2
    st._clarification_nudge_count = 0
    st._MAX_CLARIFICATION_NUDGES = 1
    if st.review_source == "lookout":
        st._intent_nudge_count = st._MAX_INTENT_NUDGES
        st._clarification_nudge_count = st._MAX_CLARIFICATION_NUDGES
    st._unattended_final_nudge_sent = False


def setup_round_flags(st):
    """Nudge/verification flags, intent regex, route schema closures."""
    st._empty_action_nudge_count = 0
    st._thin_final_retry_sent = False
    st._reasoning_only_round = st._reasoning_only_streak = st._reasoning_only_lengths = 0
    st._unreadable_dropped_round = 0
    st._echo_retry_sent = False
    st._echo_seen = False
    st._echo_delivered = False
    st._empty_final_thinking_off = False
    st._local_media_detail_nudge_sent = False
    st._MAX_EMPTY_ACTION_NUDGES = 1
    st._declared_contract_nudge_count = 0
    st._MAX_DECLARED_CONTRACT_NUDGES = 1
    st._workspace_model_error_retries = 0
    st._workspace_mutation_completion_authorized = (
        _request_authorizes_workspace_mutation_completion(
            st._last_user,
            artifact_creation_requested=st._artifact_creation_requested,
            explicit_file_creation=None,
            inspection_file_edit=None,
        )
    )
    st._post_effectful_mutation_done = False
    st._verified_coding_summary_emitted = False
    st._successful_mutation_signatures = set()
    st._execution_tool_attempts = {}
    st._post_edit_verification_required = _requested_post_edit_verification(st._last_user)
    st._artifact_readback_requested = _requested_artifact_readback(st._last_user)
    st._post_edit_verification_nudge_sent = False
    st._plan_check_sent = False
    st._accept_gate_sent = False
    st._claims_check_sent = False
    from src.agent import approval_guard as _approval_guard
    _approval_guard.init(st)
    _post_edit_verification_force_attempted = False
    st._post_edit_verification_completed = False
    st._edit_failure_recovery_sent = False
    st._web_nudge_sent = False
    st._failed_edit_recovery_path = ""
    st._workspace_read_before_mutation_paths = []
    st._workspace_read_requires_mutation = False
    st._workspace_mutation_defer_count = 0
    st._workspace_pre_mutation_verification_attempted = False
    _workspace_file_root = st.workspace
    if not _workspace_file_root and isinstance(st.client_runtime_context, dict):
        if str(st.client_runtime_context.get("surface") or "").strip().lower() in {
            SURFACE_TUI, "tui"
        }:
            _workspace_file_root = str(
                st.client_runtime_context.get("session_cwd")
                or st.client_runtime_context.get("sessionCwd")
                or ""
            ).strip() or None
    st._qwen_skills_tool_completed = False
    st._qwen_skills_unlocked_tools = set()
    st._qwen_skills_terminal_summary = ""
    st._qwen_explicit_effectful_completed = False

    st._INTENT_RE = re.compile(
        r"(?:^|\n|[.!?]\s+)\s*(?:but\s+)?(?:now\s+)?"
        r"(?:let me|i'?ll(?:\s+need\s+to)?|i will|i need to|we need to|need to|"
        r"i['’]?m\s+(?:preparing|planning)\s+to|i am\s+(?:preparing|planning)\s+to|i can(?:\s+now)?|"
        r"i['’]?m|i am|i should|we should|i must|we must|going to|let's)\s+"
        r"(?:(?:carefully|methodically|systematically|closely|further)\s+){0,2}"
        r"(?:(?:try|attempt)(?:\s+to|\s+(?:a|another)(?:\s+different)?)\s+)?"
        r"(?:continue|continuing|tail|check|investigate|look at|look up|look for|open|see|tail|read|fetch|refine|request|review|track|trace|inspect|"
        r"verify|diagnose|analy[sz]e|(?:re-?)?examine|watch|debug|capture|grab|pull|view|run|call|"
        r"trigger|launch|start|kick off|stop|kill|restart|adopt|serve|submit|press|type|"
        r"register|adopt|list|search|scan|find|query|hit|ping|test|use|perform|do|"
        r"create|generate|write|edit|fix|correct|revise|rebuild|update|complete|finish|calculate|compute|plot|chart|save|export|render|"
        r"provide|give|state|report|answer|respond|summarize|conclude|explain|compare|cite|synthesize)"
        r"\b[^.\n]{0,140}",
        re.IGNORECASE,
    )

    def _looks_like_unfinished_action_promise(text: str) -> bool:
        """Trailing action/answer promise in final window."""

        visible = strip_closed_think_blocks(str(text or "")).strip()
        if not visible:
            return False
        if len(visible) < 400:
            return "```" not in visible and bool(st._INTENT_RE.search(visible))
        trailing = visible[-600:].strip()
        if "```" in trailing:
            return False
        if trailing.endswith(":"):
            return True
        if re.search(
            r"(?:^|[。！？\n]\s*)(?:我需要|需要先|让我|先|接下来(?:我)?(?:会|要)?).{0,12}"
            r"(?:查看|检查|读取|分析|继续|使用|调用)",
            trailing[-240:],
        ):
            return True
        match = st._INTENT_RE.search(trailing)
        return bool(match and match.end() >= len(trailing) - 40)
    st._looks_like_unfinished_action_promise = _looks_like_unfinished_action_promise

    st._awaiting_user = False
    st._plan_retry_due = False
    st._plan_retry_count = 0

    st._native_document_tool_completed = False
    st._tui_invalid_tool_nudges = 0

    st._exhausted_rounds = False

    def _filter_route_tool_schemas(schemas):
        _model_contract = bool(st.turn_contract is not None and st.turn_contract.selection_mode == "model")
        if st.turn_contract is not None and st.turn_contract.pinned:
            return list(schemas or ())
        _external = {s.get("function", {}).get("name") for s in st.normalized_external_tool_schemas or ()}
        return [schema for schema in schemas or ()
                if schema.get("function", {}).get("name", schema.get("name")) not in st._caller_hard_denials
                and not (st.tool_policy and st.tool_policy.block_all_tool_calls)
                and not (st.delegated_credential and st.delegated_tool_is_blocked(
                    schema.get("function", {}).get("name", schema.get("name"))))
                and (_model_contract or schema.get("function", {}).get("name", schema.get("name"))
                     not in ("request_tools", "use_tool"))
                and (st.turn_contract is None
                     or schema.get("function", {}).get("name", schema.get("name")) in _external
                     or st.turn_contract.permits(schema.get("function", {}).get("name", schema.get("name")) or ""))]
    st._filter_route_tool_schemas = _filter_route_tool_schemas

    def _route_tool_payload(route_state):
        from src.tools import detail as _tool_detail
        schemas = st._tool_schemas_for_route(route_state)
        _tool_detail.note_transport(text=not schemas)
        routed = _tool_detail.route_schemas(schemas, keep={
            s.get("function", {}).get("name") for s in st.normalized_external_tool_schemas or ()})
        if (routed and st.turn_contract is not None and st.turn_contract.selection_mode != "model"
                and "request_tools" not in st._caller_hard_denials
                and not (st.tool_policy and st.tool_policy.blocks("request_tools"))
                and not (st.delegated_credential and st.delegated_tool_is_blocked("request_tools"))
                and not _tool_detail.full_descriptions_on()
                and all(_tool_detail.schema_name(s) != "request_tools" for s in routed)):
            routed.append(_tool_detail.details_request_schema())
        from src.tools.schema_order import canonical_schemas
        return canonical_schemas(routed)
    st._route_tool_payload = _route_tool_payload

    def _tool_schemas_for_route(route_state):
        route_mcp_schemas = route_state["mcp_schemas"]
        route_relevant_tools = route_state["relevant_tools"]
        qwen38_router = bool(route_state.get("qwen38_tool_router"))
        tool_surface = _normalize_model_tool_surface(route_state.get("tool_surface"))
        tui_local_turn = _tui_local_workspace_turn(
            st._retrieval_query or st._last_user,
            workspace=st.workspace,
            client_runtime_context=st.client_runtime_context,
        )
        if tool_surface == "none":
            return []
        if qwen38_router and not tool_surface:
            return []
        if st.turn_contract is not None:
            if st.guide_only or not route_state["is_api_model"]:
                return []
            # Router snapshot would hide request_tools grants.
            _schema_denials = (
                st._model_runtime_denials if st._model_runtime_denials is not None else st.disabled_tools
            )
            contract_schemas = [
                schema for schema in st.turn_contract.array_schemas()
                if (schema.get("function", {}).get("name") or schema.get("name"))
                not in _schema_denials or st.turn_contract.pinned
            ]
            return st._filter_route_tool_schemas(_apply_tool_surface_to_schemas(contract_schemas, tool_surface))
        if route_state["is_api_model"]:
            if tool_surface == "full":
                schemas = list(FUNCTION_TOOL_SCHEMAS) + list(route_mcp_schemas)
            elif route_relevant_tools:
                schema_names = set(route_relevant_tools)
                # Privilege never widens host-local TUI turn. Approval replay keeps menu + approved tool.
                if (
                    st._needs_admin
                    and tool_surface != "compact"
                    and not tui_local_turn
                    and st.exact_approval is None
                ):
                    schema_names |= _ADMIN_TOOLS
                base_schemas = [
                    schema for schema in FUNCTION_TOOL_SCHEMAS
                    if schema.get("function", {}).get("name") in schema_names
                ]
                mcp_filtered = [
                    schema for schema in route_mcp_schemas
                    if schema.get("function", {}).get("name") in route_relevant_tools
                ]
                schemas = base_schemas + mcp_filtered
            else:
                if qwen38_router:
                    return []
                base_schemas = FUNCTION_TOOL_SCHEMAS if st._needs_admin else [
                    schema for schema in FUNCTION_TOOL_SCHEMAS
                    if schema.get("function", {}).get("name") not in _ADMIN_SCHEMA_NAMES
                ]
                schemas = base_schemas + route_mcp_schemas
            if route_state["ody_qwen_finetune_model"]:
                schemas = []
            # Environment tools never erased.
            external_schemas = list(st.normalized_external_tool_schemas)
            external_names = {
                schema["function"]["name"] for schema in external_schemas
            }
            if external_schemas:
                schemas = [
                    schema for schema in schemas
                    if schema.get("function", {}).get("name") not in external_names
                ] + external_schemas
            if st.disabled_tools:
                schemas = [
                    schema for schema in schemas
                    if schema.get("function", {}).get("name") not in st.disabled_tools
                    and schema.get("name") not in st.disabled_tools
                ]
            schemas = _drop_legacy_email_alias_schemas_when_mcp_available(schemas)
            schemas = _apply_tool_surface_to_schemas(schemas, tool_surface)
            if (
                st._native_artifact_runtime
                and st._artifact_creation_requested
                and tool_surface != "full"
            ):
                schemas = _compact_native_artifact_schemas(
                    schemas,
                    text=st._last_user,
                    artifacts=st._workspace_artifacts,
                    media_inputs=st._local_media_files,
                    preserved_names=external_names,
                )
            if (
                route_relevant_tools
                and "search_chats" in route_relevant_tools
                and "search_chats" not in st.disabled_tools
                and not any(
                    schema.get("function", {}).get("name") == "search_chats"
                    for schema in schemas
                )
            ):
                schemas.extend(
                    schema
                    for schema in FUNCTION_TOOL_SCHEMAS
                    if schema.get("function", {}).get("name") == "search_chats"
                )
            return st._filter_route_tool_schemas(schemas)

        wants_mcp = any(keyword in st._last_user.lower() for keyword in _MCP_KEYWORDS)
        schemas = route_mcp_schemas if wants_mcp and route_mcp_schemas else []
        schemas = _drop_legacy_email_alias_schemas_when_mcp_available(schemas)
        schemas = _apply_tool_surface_to_schemas(schemas, tool_surface)
        return st._filter_route_tool_schemas(schemas)
    st._tool_schemas_for_route = _tool_schemas_for_route

    st._approved_result_injected = False
    st._approved_effectful_completed = False
    st._approved_read_completed = False
    st.round_reasoning = ""
