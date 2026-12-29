"""Streaming agent loop: stream_llm() plus multi-round tool execution."""

import asyncio
import collections
import contextlib
import csv
import functools
import html
import json
from core.jsonutil import loads_or
from core.sse import format_sse
from src.documents import email_draft
import os
import re
import shlex
import shutil
import time
import logging
import hashlib
from src.agent.web_recovery import WebRecoveryBudget
from src.models import time_ledger as _time_ledger
from itertools import count
from datetime import datetime, timedelta
from dataclasses import replace
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, Iterable, List, Mapping, Optional, Sequence, Set
from urllib.parse import parse_qsl, quote, urlparse

from src.models.llm_core import (
    dedupe_model_candidates, stream_llm, stream_llm_with_fallback, _is_ollama_native_url,
    _normalize_http_status, _normalize_usage_counts, stream_error_user_reason, provider_failure_message,
)
from src.models.context import estimate_tokens, is_local_endpoint
from src.models.profiles import is_odysseus_merged_tools_model
from src.models.text_helpers import strip_closed_think_blocks
from src.agent.evidence import (
    EvidenceLedger, command_has_mutation_effect, command_is_test, command_is_validation,
    requirements_from_runtime_context,
)
from src.agent.context.compactor import (
    apply_compaction_state, apply_compaction_state_for_session, compacted_event, maybe_compact,
)
from src.settings.store import get_setting
from src.constants import MANAGE_EMAIL_MESSAGE_ACTIONS
from src.constants import SURFACE_NATIVE, SURFACE_TUI
from src.constants import NINFER_WIRE_KEY
from src.constants import VAULT_NEW_PAGE_HOME
from src.constants import KNOWLEDGE_FACT_HISTORY, KNOWLEDGE_FACT_RECALL, KNOWLEDGE_UNCONFIRMED
from src.constants import TOOL_ROOM_SPILL_REASON

from src.agent.loop_answer_gates import stand_in_below
from src.agent.loop_turn_state import UNREADABLE_TOOL_CALL_RETRY, TurnState  # noqa: F401
from src.trust.prompt_security import untrusted_context_message
from src.models.reasoning_effort import (
    is_ninfer_route, ninfer_vision as _ninfer_vision,
)
from src.trust.security import (
    blocked_tools_for_owner, delegated_credential_blocked_tools, email_tool_policy_names,
    plan_mode_disabled_tools,
)
from src.trust.policy import GUIDE_ONLY_DIRECTIVE, WEB_TOOL_NAMES, ToolPolicy, known_tool_names
from src.tools.categories import tools_in
from src.tools.client_contract import TUI_CLIENT_TOOL_NAMES
from src.trust.capabilities import (
    OPEN_DOCUMENT_OUTSIDE_LABEL, ResultIntegrity, ToolRunSecurityContext, capabilities_for_action,
    chat_taint_source_for_result, messages_contain_external_untrusted_context, tool_result_is_own_data,
    tool_result_is_successful, tool_result_should_arm_gate,
)
from src.tools.approvals import ExactToolApproval, document_content_digest, tool_approval_store
from src.tools.types import ToolBlock
from src.tools.parsing import iter_email_addresses, strip_angle_tags
from src.agent.text_scanning import (
    contains_detailed_sequence_request, has_prefixed_token_match, space_delimited_fields, terminal_dot_field,
    first_tag_content, iter_markdown_links,
)
from src.tools.turn_contract import with_turn_contract
from src.tools.runtime.journal import propose_action, execute_action
from src.agent.completion import with_completion_gate
from src.agent.draft_cards import cards as _draft_cards
from src.trust import source_trust as _source_trust
from src.agent.teacher_escalation import with_teacher_takeover, request_teacher_takeover
from src.tools.utils import _truncate, get_mcp_manager
from src.tools import budget as _tool_budget
from src.tools.parsing import executed_tool_spans, tool_call_spans
from src.tools.parsing import parse_tool_blocks, strip_tool_blocks
from src.tools.execution import execute_tool_block, format_tool_result
from src.tools.impl.document_tools import set_active_document, set_active_model
from src.tools.schemas import function_call_to_tool_block, FUNCTION_TOOL_SCHEMAS
from src.tools.impl import MAX_AGENT_ROUNDS
from src.settings.read import setting, setting_bool

from src.agent.loop_common import (
    _visible_response_text, _extract_last_user_message, _completion_verifier_request, _message_content_text,
    _user_turn_count, _insert_before_latest_user, _streamed_tool_markup_starts,
    _strip_incomplete_tool_markup_tail, _resolved_tool_event_name, CALENDAR_AGENDA_ACTIONS,
    _is_calendar_read, _is_calendar_read_event, _recent_context_for_retrieval, _tui_host_command_text,
    _USER_REQUEST_FOLLOWS, _mark_user_request_start, _pin_automation_run_context,
    _restore_automation_run_context, _small_local_context, _TURN_RULES_PREFIX, _last_user_is_direct_request,
    _is_plain_user_message, _latest_message_is_fresh_user_request, _trusted_user_turns,
    _consume_approved_pair, _automation_exact_tools, _automation_outside_review_tools,
    _autonomy_denies_holds, _autonomy_hold_origin, _source_trust_mod, _bind_delegate_run, _in_automation_run,
    _is_automation_run_instructions_message, _read_only_shell_command, _binary_artifact_path,
)  # noqa: E402,F401
from src.agent.loop_tool_surface import (
    _normalize_model_tool_surface, _route_thinking_policy, _thinking_mode_for_route,
    _qwen_tool_router_output_budget, _allow_visual_tool_evidence_for_model,
    _malformed_native_tool_recovery_instruction, _malformed_write_needs_body_handoff,
    _post_finish_inspection_should_converge, _parse_model_tool_modes, _apply_tool_surface_to_schemas,
    _contract_prompt_domains, _contract_allows_single_action_terminal, _request_has_compound_actions,
    _contract_mutation_signature, _tool_rejection_reason, _NATIVE_EMAIL_ALIAS_TO_MCP,
    _unoffered_native_call_names, _malformed_offered_call_usage, _callable_tool_names,
    _unoffered_call_feedback, _native_tool_name_was_accepted,
    _drop_legacy_email_alias_schemas_when_mcp_available, _QWEN38_TOOL_ROUTER_PROMPT, _is_qwen38_tool_router,
    _compact_openai_tool_schema, _with_raw_browser_mcp_hidden, _filter_raw_browser_mcp_schemas, _API_HOSTS,
    _MCP_KEYWORDS, _ADMIN_SCHEMA_NAMES, _native_tools_temporarily_disabled,
    _disable_native_tools_temporarily, _is_ollama_openai_compat_url, _endpoint_lookup_keys,
    _agent_route_tool_mode, _configured_model_tool_surface, _is_odysseus_qwen_model,
    _is_odysseus_qwen_native, _is_deepseek_flash_vision_model, _deepseek_flash_visual_continuation,
    _ody_qwen_temperature_cap, _enforce_caller_disabled_tool_policy,
)  # noqa: E402,F401
from src.agent.loop_reply_text import (
    _looks_like_agent_reasoning_preamble, _strip_trailing_done, _strip_trailing_answer_promise,
    _payload_fields, _has_successful_tool_evidence, _strip_doc_model_artifacts,
    _normalize_ody_qwen_text_artifacts, _looks_like_ody_qwen_leaked_tool_text, _contains_email_draft_headers,
    _document_stream_events, _substantive_answer_after_failed_tools, _is_tool_preamble,
)  # noqa: E402,F401
from src.agent.loop_results import (
    _bubble_text, _record_spill_path, _apply_result_spills, _fit_round_results_to_room,
    _local_media_discovery_call_allowed, _resolved_tool_call_id, _turn_wire_bounds, _append_tool_results,
    _compact_web_search_tool_text_for_model, _compute_final_metrics, _usage_bucket, _usage_bucket_summary,
)  # noqa: E402,F401
from src.agent.loop_calendar import (
    _calendar_open_panel_snapshot_command, _inherit_calendar_open_range_from_tool_events,
    _fabricated_calendar_event_anchor_without_tool, _calendar_anchor_was_already_persisted,
    _calendar_anchors_found_in_list_output, _drop_rejected_round_response,
    _calendar_lookup_requires_fresh_tool, _linkify_calendar_titles_from_tool_events,
    _has_successful_calendar_list_evidence, _recent_outis_anchor_refs,
)  # noqa: E402,F401
from src.agent.loop_email import (
    _collapse_repeated_email_singletons, _email_list_summary_from_tool_output,
    _linkify_email_titles_from_tool_events, _email_sender_name, _email_account_label,
    _email_attachment_list_requested, _email_read_summary_from_tool_output,
    _email_attachment_summary_from_tool_output, _email_read_summaries_from_tool_events,
    _strip_horizontal_space_before_lf, _email_read_evidence_from_tool_output,
    _email_lookup_request_from_messages, _email_fact_lookup_requested, _email_lookup_needs_post_synthesis,
    _email_attachment_summaries_from_tool_events, _email_compact_summary_from_read_summaries,
    _email_summary_requested, _email_count_requested, _email_urgent_summary_from_read_summaries,
    _has_recent_email_tool_context, _tool_block_matches_event_args, _email_state_bulk_terminal_summary,
    _email_reply_draft_requested, _email_reply_suggestion_requested, _build_active_email_draft_reply_content,
    _compact_email_draft_context,
)  # noqa: E402,F401
from src.agent.loop_summaries import (
    _memory_list_summary_from_tool_output,
    _document_action_of, _document_list_summary_from_tool_output, _document_read_summary_from_tool_output,
    _session_link_from_row, _session_list_summary_from_tool_output, _registry_list_summary_from_tool_output,
    _research_listing_row, _research_list_summary_from_tool_output, _skill_listing_row,
    _skills_list_summary_from_tool_output, _calendar_detail_requested, _calendar_listing_row,
    _calendar_list_summary_from_tool_output, _calendar_bounds_for_prompt, _approved_result_line,
    _ody_qwen_terminal_tool_summary, _tui_verified_coding_summary, _tui_coding_failure_summary,
    _latest_email_action_needs_followup,
)  # noqa: E402,F401
from src.agent.loop_requests import (
    _looks_like_explicit_browser_interaction, _looks_like_youtube_tool_turn, _LOCAL_NETWORK_REFERENCE_RE,
    _TUI_BRIDGE_TOOL_NAMES, _TUI_LOCAL_NETWORK_TOOL_CALL_CAP, _TUI_LOCAL_INSPECTION_TOOL_CALL_CAP,
    _CLARIFICATION_ONLY_RESPONSE_RE, _looks_like_workspace_coding_request,
    _looks_like_actionable_user_request, _looks_like_unattended_clarification,
    _tui_read_only_inspection_turn, _looks_like_local_computer_request, _is_explicit_local_network_request,
    _is_host_bridge_failure_result, _normalize_incomplete_shell_artifact_result,
    _host_bridge_failure_response, _streamed_tool_markup_complete, _tui_runtime_prefers_host_workspace,
    _tui_host_bridge_is_usable, _tui_local_workspace_turn, _tui_local_tool_constrained_turn,
    _should_use_workspace_toolset, _route_tui_local_workspace_tools, _TUI_LOCAL_EXECUTION_TOOLS,
    _tui_local_execution_allowlist, _failed_tool_round_limit, _tui_python_runner_setup,
    _tui_normalize_pytest_command, _native_unattended_workspace_read_floor,
    _looks_like_malformed_tui_tool_call, _tui_normalize_workspace_host_command,
    _explicitly_references_missing_workspace, _workspace_coding_rules, _native_artifact_workspace_rules,
    _native_media_workspace_rules, _is_native_artifact_workspace_turn, _has_matching_skill_for_turn,
    _extract_oversized_svg, _domain_tools_from_previous_assistant_turn, _classify_agent_request,
    _minimal_native_tool_prompt, _turn_targets_active_document, _active_document_mutation_requires_tool,
    _has_successful_active_document_mutation, _is_email_document_obj, _tui_broad_host_read_reason,
    _tui_bounded_host_read_command, _explicit_workspace_files,
)  # noqa: E402,F401
from src.agent.loop_evidence_requests import (
    _request_authorizes_workspace_mutation_completion, _requested_post_edit_verification,
    _requested_artifact_readback, _read_file_block_path, _read_file_targets_artifact,
    _LOCAL_MEDIA_EVIDENCE_TOOLS, _explicit_local_media_files, _explicit_local_media_inputs,
    _runtime_local_media_inputs, _native_local_media_inputs, _direct_source_media_extraction_requested,
    _visible_media_caption_requested, _visual_text_extraction_requested, _local_media_needs_web_lookup,
    _requested_verification_command,
)  # noqa: E402,F401
from src.agent.loop_context import (
    _model_request_capture_enabled, _model_request_snapshot, _client_runtime_context_message,
    _backend_runtime_context_message, _project_context_messages, _uploaded_files_context_message,
    _minimal_recent_notes_tool_context_message, _strip_agent_injected_messages, _append_agent_directive,
    _add_turn_note, _tui_runtime_directive, _tui_read_only_inspection_directive,
    _tui_local_network_directive, _tui_local_workspace_directive,
)  # noqa: E402,F401
from src.agent.loop_prompt_text import (
    _load_mcp_disabled_map, _DOMAIN_RULES, _DOMAIN_TOOL_MAP, _mentions_workspace_script,
    _blocked_network_recovery_tools, _compact_native_route_tools, _compact_native_artifact_tools,
    _compact_native_media_analysis_tools, _compact_native_artifact_schemas, _specialize_inspect_media_schema,
    _BACKEND_LOCAL_COMPUTER_TOOLS, _SFT_DISABLED_WORKSPACE_TOOLS, _workspace_tools_disabled_for_owner,
    _workspace_tools_disabled_for_request, _strip_workspace_tools_for_sft, _domain_rules_for_tools,
    TOOL_SECTIONS, _ADMIN_TOOLS, REASONING_ONLY_CONTINUE_INSTRUCTION, REASONING_LENGTH_CONTINUE_INSTRUCTION,
)  # noqa: E402,F401
from src.agent.loop_prompt import (
    get_builtin_overrides, _section_text, _routed_tool_names, _textual_core_tools, _turn_tools_block,
    _assemble_prompt, AGENT_SYSTEM_PROMPT, _build_system_prompt, _render_operating_prompt,
    _build_base_prompt, _SkillIndexText, _relevant_skill_index, _build_skill_index_block,
)  # noqa: E402,F401
from src.agent.loop_tool_calls import (
    _resolve_tool_blocks, _recover_shell_wrapped_file_tool, _recover_adjacent_fenced_write_file,
    _recover_fenced_media_shell_command, _normalize_required_artifact_write_paths,
    _resolved_value_locks_from_tool_events,
)  # noqa: E402,F401
from src.agent.loop_verifier import (
    _VERIFIER_EFFECTFUL_TOOLS, _VERIFIER_MAX_ROUNDS, _build_actions_snapshot, _run_verifier_subagent,
    _empty_response_fallback, _answer_after_closed_reasoning,
    _thin_final_reply, THIN_FINAL_REPORT_INSTRUCTION, _empty_final_retry_off,
)  # noqa: E402,F401
from src.agent.loop_plan import (
    PLAN_MODE_DIRECTIVE, PLAN_CARDS_DIRECTIVES, LONG_OUTPUT_DIRECTIVE, PLAN_FIRST_SMALL_CHANGES,
    plan_cards_mode, is_first_user_turn, plan_cards_directive_key, long_output_to_page,
    build_active_plan_note, plan_check_note, plan_check_for,
)  # noqa: E402,F401
from src.agent.loop_web import (
    _detect_runaway_call, _tool_result_signature, _tool_call_signature, _web_fetch_pagination_signature,
    _web_search_query_from_user_text, _web_search_query_is_actionable, _has_recent_web_tool_context,
    _has_answer_before_request, _prior_web_search_queries, _web_evidence_text,
    _web_followup_context_directive, _should_emit_buffered_qwen_round, _incremental_qwen_visible_text,
    _web_search_query_from_block, _normalize_native_tool_shell_wrapper, _web_search_queries_overlap,
    _web_search_output_has_answer_evidence, _web_search_answer_from_evidence,
    _official_website_answer_from_search, _tool_routing_audit_payload,
    _unoffered_web_search_should_synthesize, _web_search_safety_touch_hygiene_postprocess,
    _web_search_requested_unit_postprocess, _looks_like_web_source_dump, _looks_like_web_retry_preamble,
    _web_model_reports_insufficient_evidence, _looks_like_web_preamble_only_response,
    _web_search_terminal_summary_should_replace,
)  # noqa: E402,F401
from src.agent.loop_artifacts import (
    _status_only_shell_command, _blocked_status_tool_round, _false_unavailable_tool_claim,
    _read_only_inspection_tool_round, _workspace_mutation_tool_block, _failed_workspace_mutation_attempts,
    _workspace_pre_mutation_verification_block, _workspace_mutation_signature,
    _record_successful_workspace_mutation, _workspace_file_mutation_paths,
    _evidenced_workspace_mutation_paths, _workspace_inspection_tool_block, _redundant_read_should_block,
    _artifact_recovery_messages, _artifact_unoffered_recovery_exhausted, _artifact_source_evidence_ready,
    _artifact_has_current_inspection, _artifact_acquisition_recovery_messages, _artifact_body_from_synthesis,
    _artifact_body_matches_target, _artifact_mutation_surface_for_missing,
    _artifact_recovery_capability_floor, _force_answer_keeps_artifact_tools,
    _artifact_calls_are_verification_only, _post_correction_verification_available,
    _completed_artifact_acquisition_tools_to_remove, _artifact_mutation_route_surface,
    _request_scoped_allowed_tool_names, _empty_action_tool_hint, _source_media_text_companion_recovery_tools,
    _bounded_local_media_inspection_blocks, _bounded_local_pdf_inspection_blocks,
    _svg_render_recovery_blocks, _artifact_synthesis_messages, _artifact_generator_execution_block,
    _failed_artifact_generator_repair_reads,
)  # noqa: E402,F401

logger = logging.getLogger(__name__)


from src.tools.runtime.authority import MISSING_AUTHORITY, active_request_authority, with_request_authority
from src.agent.loop_turn_run import run_turn  # noqa: E402


@with_request_authority
@with_turn_contract
@with_teacher_takeover
@with_completion_gate


async def _stream_agent_loop_body(
    endpoint_url: str,
    model: str,
    messages: List[Dict],
    headers: Optional[Dict] = None,
    temperature: Optional[float] = None,
    max_tokens: int = 4096,
    prompt_type: Optional[str] = None,
    max_rounds: Optional[int] = MAX_AGENT_ROUNDS,
    max_tool_calls: int = 0,
    context_length: int = 0,
    active_document=None,
    active_email: Optional[Dict[str, str]] = None,
    session_id: Optional[str] = None,
    disabled_tools: Optional[Set[str]] = None,
    owner: Optional[str] = None,
    relevant_tools: Optional[Set[str]] = None,
    fallbacks: Optional[List[tuple]] = None,
    route_descriptors: Optional[List[dict]] = None,
    fallback_statuses: Optional[Set[int]] = None,
    fallback_on_empty: bool = True,
    plan_mode: bool = False,
    plan_review: Optional[bool] = None,
    approved_plan: Optional[str] = None,
    tool_policy: Optional[ToolPolicy] = None,
    workspace: Optional[str] = None,
    cwd: Optional[str] = None,
    forced_tools: Optional[Set[str]] = None,
    turn_contract=None,
    uploaded_files: Optional[List[Dict]] = None,
    workload: str = "foreground",
    external_untrusted_context_seen: bool = False,
    delegated_credential: bool = False,
    exact_approval: Optional[ExactToolApproval] = None,
    client_runtime_context: Optional[Dict[str, Any]] = None,
    _is_teacher_run: bool = False,
    history_session=None,
    defer_context_shaping: bool = False,
    external_tool_schemas: Optional[List[Dict[str, Any]]] = None,
    force_textual_tool_transport: bool = False,
    thinking_mode: Optional[str] = None,
    suppress_skills: bool = False,
    reasoning_effort: Optional[str] = None,
    _parent_run_id: Optional[str] = None,
    request_authority=MISSING_AUTHORITY,
    unattended_tools: Optional[Set[str]] = None,
    preapproved_calls: Optional[Set[tuple]] = None,
    review_source: Optional[str] = None,
    approval_rules: Optional[list] = None,
    steer_turn: Optional[str] = None,
    plan_check_turn: Optional[dict] = None,
    resume_messages: Optional[List[Dict]] = None,
) -> AsyncGenerator[str, None]:
    """Streaming agent loop generator.
    Yields SSE events:
    - data: {"delta": "text"}                             (text chunks)
    - data: {"type": "tool_start", "tool": "...", ...}    (before execution)
    - data: {"type": "tool_output", "tool": "...", ...}   (after execution)
    - data: {"type": "agent_step", "round": N}            (next round)
    - data: {"type": "metrics", "data": {...}}            (final metrics)
    - data: [DONE]                                        (end)
    """
    state = TurnState(endpoint_url=endpoint_url, model=model, messages=messages, headers=headers,
        temperature=temperature, max_tokens=max_tokens, prompt_type=prompt_type, max_rounds=max_rounds,
        max_tool_calls=max_tool_calls, context_length=context_length, active_document=active_document,
        active_email=active_email, session_id=session_id, disabled_tools=disabled_tools, owner=owner,
        relevant_tools=relevant_tools, fallbacks=fallbacks, route_descriptors=route_descriptors,
        fallback_statuses=fallback_statuses, fallback_on_empty=fallback_on_empty, plan_mode=plan_mode,
        plan_review=plan_review, approved_plan=approved_plan, tool_policy=tool_policy, workspace=workspace,
        cwd=cwd, forced_tools=forced_tools, turn_contract=turn_contract, uploaded_files=uploaded_files,
        workload=workload, external_untrusted_context_seen=external_untrusted_context_seen,
        delegated_credential=delegated_credential, exact_approval=exact_approval,
        client_runtime_context=client_runtime_context, _is_teacher_run=_is_teacher_run,
        history_session=history_session, defer_context_shaping=defer_context_shaping,
        external_tool_schemas=external_tool_schemas,
        force_textual_tool_transport=force_textual_tool_transport, thinking_mode=thinking_mode,
        suppress_skills=suppress_skills, reasoning_effort=reasoning_effort, _parent_run_id=_parent_run_id,
        request_authority=request_authority, unattended_tools=unattended_tools,
        preapproved_calls=preapproved_calls, review_source=review_source, approval_rules=approval_rules,
        steer_turn=steer_turn, plan_check_turn=plan_check_turn, resume_messages=resume_messages)
    async with contextlib.aclosing(run_turn(state)) as frames:
        async for frame in frames:
            for out in stand_in_below(state, frame):
                yield out


_BODY_SIGNATURE = None


def _run_identity(args, kwargs):
    """(session id, incognito) from stream_agent_loop arguments."""
    global _BODY_SIGNATURE
    if "session_id" in kwargs and "client_runtime_context" in kwargs:
        session_id, ctx = kwargs.get("session_id"), kwargs.get("client_runtime_context")
    else:
        import inspect
        if _BODY_SIGNATURE is None:
            _BODY_SIGNATURE = inspect.signature(_stream_agent_loop_body)
        try:
            bound = _BODY_SIGNATURE.bind_partial(*args, **kwargs).arguments
        except TypeError:
            bound = kwargs
        session_id, ctx = bound.get("session_id"), bound.get("client_runtime_context")
    ui = ctx.get("web_ui_state") if isinstance(ctx, dict) else None
    return session_id, bool(isinstance(ui, dict) and ui.get("incognito"))


@functools.wraps(_stream_agent_loop_body)
async def stream_agent_loop(*args, **kwargs):
    body = _stream_agent_loop_body(*args, **kwargs)
    run, restore = (None, None)
    session_id, incognito = _run_identity(args, kwargs)
    if _time_ledger.enabled():
        kind = _time_ledger.run_kind(_time_ledger.caller_module(2))
        run, restore = _time_ledger.open_run(session_id, kind, incognito=incognito)
    from src.models import conversation as _conversation, kv_admission as _kv_admission
    # an agent inside a chat ranks behind every chat turn
    hot = _kv_admission.open_turn(_conversation.resolve(session_id),
                                  "background" if _conversation.current() else _run_workload(args, kwargs))
    outcome = "cancelled"
    from src.settings.user_time import owner_zone_scope
    try:
        with owner_zone_scope(owner=kwargs.get("owner")):
            async with contextlib.aclosing(body):
                async for chunk in body:
                    yield chunk
        outcome = "ok"
    except BaseException as exc:
        outcome = _time_ledger.outcome_of(exc)
        raise
    finally:
        _kv_admission.close_turn(hot)
        _time_ledger.close_run(run, restore, outcome)


def _run_workload(args, kwargs) -> str:
    if "workload" in kwargs:
        return str(kwargs.get("workload") or "foreground")
    try:
        import inspect
        bound = inspect.signature(_stream_agent_loop_body).bind_partial(*args, **kwargs).arguments
    except TypeError:
        return "foreground"
    return str(bound.get("workload") or "foreground")


from core.split_module import install_split_facade  # noqa: E402

install_split_facade(__name__, *("src.agent." + m for m in (
    "loop_common", "loop_tool_surface", "loop_reply_text", "loop_results", "loop_calendar", "loop_email",
    "loop_summaries", "loop_requests", "loop_evidence_requests", "loop_context", "loop_prompt_text",
    "loop_prompt", "loop_tool_calls", "loop_verifier", "loop_plan", "loop_web", "loop_artifacts",
    "loop_turn_state",
    "loop_turn_setup",
    "loop_turn_setup_routes",
    "loop_turn_approval",
    "loop_turn_request",
    "loop_turn_stream",
    "loop_turn_reply",
    "loop_turn_answer",
    "loop_turn_checks",
    "loop_turn_tools",
    "loop_turn_tools_after",
    "loop_turn_followup",
    "loop_turn_finish",
    "loop_turn_run",
)))
