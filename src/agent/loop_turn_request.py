"""Round start: steering, lookout, compaction, tool offer, model request closures."""

import json
import logging
import time
from src.constants import VISUAL_MAKE_TOOLS
from core.sse import format_sse
from src.agent.context.compactor import (
    apply_compaction_state, apply_compaction_state_for_session, compacted_event, maybe_compact,
)
from src.agent import helper_guard
from src.agent.evidence import EvidenceLedger
from src.agent.loop_artifacts import (
    _artifact_mutation_route_surface, _artifact_mutation_surface_for_missing,
    _artifact_recovery_capability_floor, _source_media_text_companion_recovery_tools,
)
from src.agent.loop_common import _automation_exact_tools
from src.agent.loop_context import _model_request_capture_enabled, _model_request_snapshot
from src.agent.loop_evidence_requests import _native_local_media_inputs
from src.agent.loop_prompt_text import _blocked_network_recovery_tools, _compact_native_artifact_tools
from src.agent.loop_requests import _host_bridge_failure_response, _native_unattended_workspace_read_floor
from src.agent.loop_results import _usage_bucket
from src.agent.loop_tool_surface import (
    _deepseek_flash_visual_continuation, _disable_native_tools_temporarily, _is_deepseek_flash_vision_model,
    _is_odysseus_qwen_model, _normalize_model_tool_surface, _ody_qwen_temperature_cap,
)
from src.agent.loop_turn_state import BREAK
from src.agent.loop_web import _tool_routing_audit_payload
from src.models import conversation as _conversation, time_ledger as _time_ledger
from src.models.context import estimate_tokens
from src.models.llm_core import dedupe_model_candidates

logger = logging.getLogger("src.agent.loop")


async def round_start(st):
    """Round start: steering, lookout, artifact mode, compaction, host bridge failures."""
    st._last_round_num = st.round_num
    _time_ledger.set_round(st.round_num)
    if st._approved_effectful_completed or st._approved_read_completed:
        st.flow = BREAK
        return
    if not st._force_answer:
        # Same refused call resent; stop tools and answer (src/agent/refused_calls.py).
        from src.agent.refused_calls import stop_requested as _refused_stop_requested
        if _refused_stop_requested():
            st._force_answer = True
            logger.info("[agent] repeated refused call: forcing a final answer")
    st.round_response = ""
    st._round_full_start = len(st.full_response)
    st._round_call_spans = []
    st.round_reasoning = ""
    st._round_finish_reason = ""
    st.native_tool_calls = []
    st._qwen_live_visible_text = ""
    st._qwen_round_streamed_live = False
    if st.session_id and st.review_source is None and st._parent_run_id is None and not st._is_teacher_run:
        try:
            from src.chat import steer as _chat_steer
            st._chat_steer = _chat_steer
            st._steer_taken = st._chat_steer.take(st.session_id, st.round_num,
                                            continuation=st.exact_approval is not None,
                                            turn=st.steer_turn)
        except Exception as _steer_exc:
            logger.debug("[agent] queued messages not taken: %s", _steer_exc)
            st._steer_taken = []
        if st._steer_taken:
            _steer_msg = st._chat_steer.message(st._steer_taken)
            st.messages.append(_steer_msg)
            if st.round_num == 1 and st._initial_route_request_messages is not st.messages:
                st._initial_route_request_messages = list(st._initial_route_request_messages) + [_steer_msg]
            yield "data: " + json.dumps({
                "type": "steer_taken", "round": st.round_num,
                "ids": [t["id"] for t in st._steer_taken],
                "items": [{"id": t["id"], "text": t["text"], **({"meta": t["meta"]} if t.get("meta") else {})}
                          for t in st._steer_taken],
            }) + "\n\n"
    # Background status and helper results (untrusted, once).
    try:
        from src.agent import autonomy as _autonomy
        st._bg_msgs = _autonomy.step_messages(
            session_id=st.session_id, round_num=st.round_num, run_id=st.run_security.run_id,
            parent_run_id=st._parent_run_id, review_source=st.review_source, is_teacher=st._is_teacher_run)
    except Exception as _bg_exc:
        logger.debug("[agent] background status not added: %s", _bg_exc)
        st._bg_msgs = []
    from src.agent.context.said_once import shorten as _shorten
    for _bg_msg in st._bg_msgs:
        _bg_msg = _shorten(_bg_msg, st.messages)
        st.messages.append(_bg_msg)
        if st.round_num == 1 and st._initial_route_request_messages is not st.messages:
            st._initial_route_request_messages = list(st._initial_route_request_messages) + [_bg_msg]
        if (_bg_msg.get("metadata") or {}).get("tool_gate_untrusted"):
            st.run_security.note_chat_outside("helper result", firsthand=False)
    st._lk_chat_turn = bool(st.session_id and st.review_source is None and st._parent_run_id is None
                         and not st._is_teacher_run)
    _lk_take = st._lk_chat_turn and st.round_num > 1
    if st._lk_chat_turn and st.round_num == 1:
        try:
            from src.lookout import core as _lookout
            if _lookout.first_started(st.session_id):
                await _lookout.first_ready(st.session_id)
                if _lookout.first_pending(st.session_id):
                    yield "data: " + json.dumps({"type": "lookout_wait", "label": "Lookout checking…"}) + "\n\n"
                _lk_take = await _lookout.wait_first(st.session_id)
        except Exception as _lk_exc:
            logger.debug("[agent] Lookout quick check not awaited: %s", _lk_exc)
    if st._lk_chat_turn and st.tool_events:
        try:
            from src.lookout import core as _lookout
            _lk_looks = getattr(st, "_lk_mid_looks", None) or []
            if _lookout.mid_turn_due(st.round_num, st.tool_events, _lk_looks):
                _lk_mid = _lookout.start_mid_turn(st.session_id, st.owner,
                                                  trail={"text": st.full_response,
                                                         "tool_events": list(st.tool_events)})
                if _lk_mid.get("started"):
                    st._lk_mid_looks = _lk_looks + [(st.round_num, len(st.tool_events))]
                    yield "data: " + json.dumps({"type": "lookout_review", "state": "started"}) + "\n\n"
        except Exception as _lk_exc:
            logger.debug("[agent] Lookout mid-turn review not started: %s", _lk_exc)
    if _lk_take and st.round_num > 1:
        try:
            # A note older than the steps since gets a "Checked at delivery" line (never removed)
            from src.lookout import config as _lk_config, holds as _lk_holds
            await _lk_holds.check_pending(st.session_id, owner=st.owner, tool_events=list(st.tool_events),
                                          limit=max(0, _lk_config.interrupts_per_turn() - st._lookout_live_taken))
        except Exception as _lk_exc:
            logger.debug("[agent] Lookout still-holds check skipped: %s", _lk_exc)
    if _lk_take:
        try:
            from src.lookout import core as _lookout
            st._lk_msgs, st._lk_recs = _lookout.take_interrupts(st.session_id, delivered=st._lookout_live_taken,
                                                          round_num=st.round_num, owner=st.owner,
                                                          closing=st.round_num == st._lk_closing_round,
                                                          run_id=st.run_security.run_id)
        except Exception as _lk_exc:
            logger.debug("[agent] Lookout notes not taken: %s", _lk_exc)
            st._lk_msgs, st._lk_recs = [], []
        if not st._lk_recs and st.round_num == st._lk_closing_round:
            if st.full_response.endswith("\n\n"):
                st.full_response = st.full_response[:-2]
            st.flow = BREAK
            return
        if st._lk_recs:
            st.messages.extend(st._lk_msgs)
            if st.round_num == 1 and st._initial_route_request_messages is not st.messages:
                st._initial_route_request_messages = list(st._initial_route_request_messages) + list(st._lk_msgs)
            st._lookout_live_taken += len(st._lk_recs)
            if any(_r.get("untrusted") for _r in st._lk_recs):
                st.run_security.note_chat_outside("lookout note", firsthand=False)
            yield "data: " + json.dumps({"type": "lookout_note", "data": st._lk_recs}) + "\n\n"

    if st._artifact_mutation_only_mode:
        _current_missing = EvidenceLedger.from_tool_events(
            st.tool_events, st._completion_requirements
        ).evaluate().missing_artifacts
        _local_media_derivation = bool(
            st.workspace
            and _native_local_media_inputs(st._last_user, st.client_runtime_context)
        )
        _mutation_surface = _artifact_mutation_surface_for_missing(
            _current_missing,
            local_media_derivation=_local_media_derivation,
            source_media_extraction=st._source_media_extraction_requested,
        )
        _available_surface = set(st._artifact_recovery_relevant_tools or ())
        _recovery_capability_floor = _artifact_recovery_capability_floor(
            local_media_derivation=_local_media_derivation,
        )
        _selected_mutation_surface = _artifact_mutation_route_surface(
            mutation_surface=_mutation_surface,
            capability_floor=_recovery_capability_floor,
            available_surface=_available_surface,
            disabled_tools=set(st.disabled_tools or ()),
            hard_blocked_tools=set(st._hard_blocked_tools),
            native_terminal_runtime=st._native_terminal_runtime,
        )
        if (
            _local_media_derivation
            and not st._source_media_extraction_requested
            and st._artifact_followthrough_media_inspections >= 2
        ):
            _selected_mutation_surface.difference_update({
                "inspect_media", "transcribe_media",
            })
        if not _selected_mutation_surface:
            _selected_mutation_surface = {
                "bash", "host_shell", "python",
            } & _available_surface
        if _selected_mutation_surface:
            st._relevant_tools = _selected_mutation_surface
    elif st._artifact_acquisition_recovery_active:
        _available_surface = set(st._artifact_recovery_relevant_tools or st._relevant_tools or ())
        _selected_acquisition_surface = (
            {"web_fetch", "web_search"}
            & _available_surface
        )
        _acquisition_mutation_floor = (
            {
                "python", "write_file", "read_file", "ls", "grep",
                "glob", "edit_file", "apply_patch", "bash",
            }
            & _available_surface
        )
        if _selected_acquisition_surface or _acquisition_mutation_floor:
            st._relevant_tools = (
                _selected_acquisition_surface
                | _acquisition_mutation_floor
            )

    st._round_compaction_state = {}
    if st.round_num > 1 or st.resume_messages:
        from src.agent.prompt.usage import compaction_extra_tokens
        _compacted_messages, _round_context_length, _round_was_compacted = await maybe_compact(
            None,
            st.endpoint_url,
            st.model,
            st.messages,
            st.headers,
            owner=st.owner,
            persist=False,
            compaction_state=st._round_compaction_state,
            in_turn=True,
            extra_tokens=compaction_extra_tokens(
                st.messages, tools=st._last_route_tools or [],
            ),
        )
        if _round_was_compacted:
            st.messages = _compacted_messages
            if st.turn_contract is not None:
                st.turn_contract.fold(_fold_that_fits(st, _round_context_length))
            logger.info(
                "[agent] deferred compaction prepared for round %s",
                st.round_num,
            )
        elif _compacted_messages is not st.messages:
            st.messages = _compacted_messages
        if st.round_num == 1:
            st._route_state["compaction_state"] = st._round_compaction_state
            st._initial_route_request_messages = st._trim_route_request_messages(
                st.endpoint_url, st.model, st.messages)

    if st._host_bridge_failed_turn:
        _bridge_response = _host_bridge_failure_response()
        st.round_response = _bridge_response
        st.full_response += _bridge_response
        st.round_texts.append(_bridge_response)
        st.round_models.append(st.actual_model)
        st.round_endpoint_ids.append(st.actual_endpoint_id)
        st.round_endpoint_labels.append(st.actual_endpoint_label)
        yield format_sse({"delta": _bridge_response})
        st.flow = BREAK
        return


def _fold_that_fits(st, context_length) -> list:
    """Unfolded grants that fit under the compaction start once folded into tools[] (offer order). A big schema
    (visual-tool) folded past it compacts again next round, and the next (a cascade)."""
    from src.agent.context.compactor import compaction_start_percent
    from src.models.context import estimate_tokens
    from src.models.generation_budget import estimate_tool_schema_tokens
    names = st.turn_contract.unfolded()
    if not names or not context_length:
        return names
    by_name = {s["function"]["name"]: s for s in st.turn_contract.schemas()}
    room = (int(context_length) * compaction_start_percent(context_length) / 100
            - estimate_tokens(st.messages) - estimate_tool_schema_tokens(st._last_route_tools or []))
    out = []
    for name in names:
        cost = estimate_tool_schema_tokens([by_name[name]]) if name in by_name else 0
        if cost <= room:
            out.append(name)
            room -= cost
    if len(out) < len(names):
        logger.info("[agent] compaction kept %d grant(s) behind use_tool (no room in tools[]): %s",
                    len(names) - len(out), ", ".join(n for n in names if n not in out))
    return out


async def round_offer_tools(st):
    if st.normalized_external_tool_schemas and not st.guide_only:
        if st._relevant_tools is None:
            st._relevant_tools = set()
        st._relevant_tools.update(
            schema["function"]["name"]
            for schema in st.normalized_external_tool_schemas
            if schema["function"]["name"] not in st.disabled_tools
        )

    _workspace_read_floor = _native_unattended_workspace_read_floor(
        st.client_runtime_context,
        st.workspace,
        st.normalized_external_tool_schemas,
        set(st.disabled_tools or ()),
        set(st._hard_blocked_tools),
    )
    if _workspace_read_floor and not (st._inventory_menu and st._relevant_tools is None):
        if st._relevant_tools is None:
            st._relevant_tools = set()
        st._relevant_tools.update(_workspace_read_floor)

    if st._source_media_extraction_requested and st._relevant_tools is not None:
        _source_recovery_missing = (
            EvidenceLedger.from_tool_events(
                st.tool_events,
                st._completion_requirements,
            ).evaluate().missing_artifacts
            if st._artifact_mutation_only_mode
            else ()
        )
        _source_companion_tools = _source_media_text_companion_recovery_tools(
            st._workspace_artifacts,
            recovery_active=True,
        )
        if st._artifact_mutation_only_mode:
            _source_companion_tools.update(
                _source_media_text_companion_recovery_tools(
                    _source_recovery_missing,
                    recovery_active=True,
                )
            )
        _source_companion_tools -= st._hard_blocked_tools | set(st.disabled_tools)
        st._relevant_tools.difference_update({
            "python", "bash", "host_shell", "write_file", "edit_file",
            "apply_patch", "generate_image", "edit_image", *VISUAL_MAKE_TOOLS,
        } - _source_companion_tools)
        st._relevant_tools.update(_source_companion_tools)

    _network_recovery_floor = (
        _blocked_network_recovery_tools(st.tool_events)
        - set(st.disabled_tools)
        - set(st._hard_blocked_tools)
    )
    if _network_recovery_floor and not (st._inventory_menu and st._relevant_tools is None):
        if st._relevant_tools is None:
            st._relevant_tools = set()
        st._relevant_tools.update(_network_recovery_floor)

    if getattr(st, "_plan_rework_note", None):
        st.messages.append({"role": "system", "content": st._plan_rework_note})
        st._plan_rework_note = None
    if st._force_answer and not getattr(st, "_tools_closed_note_sent", False):
        from src.agent.loop_turn_state import TOOLS_CLOSED_NOTE
        st._tools_closed_note_sent = True
        st.messages.append({"role": "system", "content": helper_guard.CLOSED if helper_guard.in_helper()
                            else TOOLS_CLOSED_NOTE})
    st._active_route_state = {
        "messages": st.messages,
        "mcp_schemas": st.mcp_schemas,
        "relevant_tools": st._relevant_tools,
        "is_api_model": st._is_api_model,
        "is_ollama_native": st._is_ollama_native,
        "ollama_openai_compat": st._ollama_openai_compat,
        "tool_surface": st._route_state.get("tool_surface", ""),
        "ody_qwen_finetune_model": st._ody_qwen_finetune_model,
        "qwen38_tool_router": st._qwen38_tool_router,
        "compaction_state": (
            st._route_state.get("compaction_state", {})
            if st.round_num == 1
            else st._round_compaction_state
        ),
    }
    if st.round_num == 1 and not st._approved_result_injected:
        st._active_route_state["request_messages"] = st._initial_route_request_messages
    st.all_tool_schemas = st._route_tool_payload(st._active_route_state)
    _exact_automation_tools = _automation_exact_tools()
    if _exact_automation_tools is not None and st.all_tool_schemas:
        st.all_tool_schemas = [
            schema for schema in st.all_tool_schemas
            if (schema.get("function", {}).get("name") or schema.get("name")) in _exact_automation_tools
        ]
    if st.turn_contract is not None:
        st._relevant_tools = set(st.turn_contract.offered)
    from src.settings.schema import read as _read_setting
    st.agent_stream_timeout = int(_read_setting("agent_stream_timeout_seconds"))

    st._tool_names_sent = [t.get("function", {}).get("name") for t in (st.all_tool_schemas or []) if t.get("function")]
    logger.info(f"[agent-debug] round={st.round_num} model={st.model} _is_api_model={st._is_api_model} tools_sent={len(st._tool_names_sent)} tool_names={st._tool_names_sent} relevant_tools={sorted(st._relevant_tools)[:50] if st._relevant_tools else 'ALL'}")
    _routing_intentional_exclusions = set(st.disabled_tools)
    if (
        st._native_artifact_runtime
        and st._artifact_creation_requested
        and _normalize_model_tool_surface(
            st._active_route_state.get("tool_surface")
        ) != "full"
    ):
        _selected_for_audit = set(st._relevant_tools or set())
        _artifact_allowed_for_audit = _compact_native_artifact_tools(
            _selected_for_audit,
            text=st._last_user,
            artifacts=st._workspace_artifacts,
            media_inputs=st._local_media_files,
        )
        _routing_intentional_exclusions.update(
            _selected_for_audit - _artifact_allowed_for_audit
        )
    _routing_audit = _tool_routing_audit_payload(
        round_num=st.round_num,
        retrieved_tools=st._base_relevant_tools,
        selected_tools=st._relevant_tools,
        offered_tools=st._tool_names_sent,
        declared_tools={
            schema["function"]["name"]
            for schema in st.normalized_external_tool_schemas
        },
        excluded_tools=_routing_intentional_exclusions,
        offering_suppressed_reason=(
            "forced_final_answer"
            if st._force_answer
            else (
                "tool_surface_none"
                if _normalize_model_tool_surface(
                    st._active_route_state.get("tool_surface")
                ) == "none"
                else (
                    "textual_tool_transport"
                    if not st.all_tool_schemas and not st._is_api_model
                    else None
                )
            )
        ),
        prompt_tokens=estimate_tokens(
            st._active_route_state.get("request_messages")
            or st._active_route_state.get("messages")
            or []
        ),
        transport=(
            "native_schema"
            if st.all_tool_schemas
            else ("textual" if not st._is_api_model else "none")
        ),
        system_prompt_chars=sum(
            len(str(message.get("content") or ""))
            for message in (
                st._active_route_state.get("request_messages")
                or st._active_route_state.get("messages")
                or []
            )
            if message.get("role") == "system"
        ),
        tool_schema_chars=len(json.dumps(st.all_tool_schemas or [], sort_keys=True)),
    )
    logger.info("[agent-routing-audit] %s", json.dumps(_routing_audit, sort_keys=True))
    yield format_sse(_routing_audit)
    from src.models.generation_budget import estimate_tool_schema_tokens
    _live = context_live_event(
        st,
        estimate_tokens(st._active_route_state.get("request_messages") or st._active_route_state.get("messages") or [])
        + estimate_tool_schema_tokens(st.all_tool_schemas),
        "estimated",
    )
    if _live:
        yield _live


def context_live_event(st, used: int, source: str) -> str:
    """SSE ``context_live``: the context as it stands mid-turn (round prompt, then prompt + output once the round's
    usage is known), for the chat's context ring; the saved turn's figure replaces it at the end. Empty when
    the model's window is unknown (no share to show)."""
    ctx_len = int(getattr(st, "_last_route_context_length", 0) or getattr(st, "_initial_route_context_length", 0)
                  or st.context_length or 0)
    if ctx_len <= 0:
        return ""
    used = max(0, int(used or 0))
    pct = round(min(100.0, used * 100.0 / ctx_len), 1) if ctx_len else 0.0
    return format_sse({"type": "context_live", "data": {
        "used_tokens": used, "context_length": ctx_len, "context_percent": pct,
        "source": source, "round": st.round_num}})


async def round_request_closures(st):
    """Round model request: candidates, request factory, capability recovery, usage."""
    def _runtime_candidate(candidate):
        candidate_url, candidate_model, candidate_headers = candidate
        try:
            from src.models.endpoints import _rewrite_docker_host_for_native_runtime

            candidate_url = _rewrite_docker_host_for_native_runtime(candidate_url)
        except Exception:
            pass
        return candidate_url, candidate_model, candidate_headers

    if st._pinned_fallback_candidate:
        st._raw_candidates = [_runtime_candidate(st._pinned_fallback_candidate)]
        st._raw_route_descriptors = [st._pinned_fallback_route or {}]
    else:
        st._raw_candidates = [
            _runtime_candidate((st.endpoint_url, st.model, st.headers))
        ] + [_runtime_candidate(candidate) for candidate in (st.fallbacks or [])]
        st._raw_route_descriptors = st.route_descriptors
    st._candidates = dedupe_model_candidates(st._raw_candidates)
    st._candidate_route_descriptors = []
    for candidate in st._candidates:
        source_index = next(
            (
                index
                for index, source in enumerate(st._raw_candidates)
                if source == candidate
            ),
            0,
        )
        st._candidate_route_descriptors.append(
            st._raw_route_descriptors[source_index]
            if source_index < len(st._raw_route_descriptors)
            else {}
        )
    st._candidate_request_states = {0: st._active_route_state}

    async def _candidate_request(index, candidate_url, candidate_model, candidate_headers):
        if index == 0:
            state = st._active_route_state
        else:
            candidate_source_messages = (
                st._initial_route_source_messages if st.round_num == 1 else st.messages
            )
            state = await st._build_route_request_state(
                candidate_url,
                candidate_model,
                candidate_headers,
                candidate_source_messages,
                st._candidate_route_descriptors[index]
                if index < len(st._candidate_route_descriptors)
                else {},
            )
        request_messages = state.get("request_messages")
        if request_messages is None:
            request_messages = st._trim_route_request_messages(
                candidate_url,
                candidate_model,
                state["messages"],
            )
        deepseek_visual_messages = None
        if _is_deepseek_flash_vision_model(candidate_model):
            deepseek_visual_messages = _deepseek_flash_visual_continuation(
                request_messages,
                st._last_user,
            )
            if deepseek_visual_messages is not None:
                request_messages = deepseek_visual_messages
                logger.info(
                    "[agent] flattened DeepSeek Flash post-tool visual "
                    "continuation and suppressed redundant inspect_media"
                )
        state["request_messages"] = request_messages
        st._last_route_request_messages = request_messages
        if st.keeper is not None:
            await st.keeper.request(st, request_messages)
        state["context_length"] = st._route_context_lengths.get(
            (candidate_url, candidate_model),
            st.context_length,
        )
        st._last_route_context_length = state["context_length"]
        st.run_security.observe_messages(request_messages)
        candidate_tools = st._route_tool_payload(state)
        if deepseek_visual_messages is not None:
            candidate_tools = [
                schema
                for schema in candidate_tools or ()
                if schema.get("function", {}).get("name") != "inspect_media"
            ]
        state["tools"] = candidate_tools
        st._last_route_tools = candidate_tools
        from src.models.generation_budget import fit_output_token_budget

        candidate_max_tokens = fit_output_token_budget(
            st.max_tokens,
            state["context_length"],
            request_messages,
            candidate_tools,
        )
        if st._artifact_finish_nudge_sent and st._artifact_finish_correction_seen:
            candidate_max_tokens = min(candidate_max_tokens, 2048)
        state["max_tokens"] = candidate_max_tokens
        if candidate_max_tokens != st.max_tokens:
            logger.info(
                "[agent] bounded route output model=%s max_tokens=%s -> %s "
                "(context=%s)",
                candidate_model,
                st.max_tokens,
                candidate_max_tokens,
                state["context_length"],
            )
        st._candidate_request_states[index] = state
        return {
            "messages": request_messages,
            "kwargs": {
                "max_tokens": candidate_max_tokens,
                "tools": candidate_tools or None,
                "temperature": (
                    _ody_qwen_temperature_cap(st._requested_temperature)
                    if _is_odysseus_qwen_model(candidate_model)
                    else st._requested_temperature
                ),
                "thinking_mode": "off" if st._empty_final_thinking_off else state.get("thinking_mode"),
                "reasoning_effort": st.reasoning_effort,
            },
        }
    st._candidate_request = _candidate_request

    async def _candidate_capability_recovery(
        index,
        candidate_url,
        candidate_model,
        candidate_headers,
        error_chunk,
    ):

        _disable_native_tools_temporarily(candidate_url, candidate_model)
        candidate_source_messages = (
            st._initial_route_source_messages if st.round_num == 1 else st.messages
        )
        state = await st._build_route_request_state(
            candidate_url,
            candidate_model,
            candidate_headers,
            candidate_source_messages,
            st._candidate_route_descriptors[index]
            if index < len(st._candidate_route_descriptors)
            else {},
            force_textual_tools=True,
        )
        request_messages = st._trim_route_request_messages(
            candidate_url,
            candidate_model,
            state["messages"],
        )
        state["request_messages"] = request_messages
        state["tools"] = []
        st._last_route_tools = []
        state["context_length"] = st._route_context_lengths.get(
            (candidate_url, candidate_model),
            st.context_length,
        )
        st._candidate_request_states[index] = state
        st._last_route_request_messages = request_messages
        st._last_route_context_length = state["context_length"]

        if index == 0:
            st._active_route_state = state
            st._route_state = state
            st.messages = state["messages"]
            st.mcp_schemas = state["mcp_schemas"]
            st._relevant_tools = state["relevant_tools"]
            st._is_api_model = False
            st._is_ollama_native = False
            st._ollama_openai_compat = False

        from src.models.generation_budget import fit_output_token_budget

        recovered_max_tokens = fit_output_token_budget(
            st.max_tokens,
            state["context_length"],
            request_messages,
            [],
        )
        return {
            "messages": request_messages,
            "kwargs": {
                "max_tokens": recovered_max_tokens,
                "tools": None,
                "thinking_mode": state.get("thinking_mode"),
            },
        }
    st._candidate_capability_recovery = _candidate_capability_recovery

    st._applied_compaction = {}

    def _compacted_sse() -> str:
        return compacted_event(st._last_route_context_length, st._applied_compaction.get("state"))
    st._compacted_sse = _compacted_sse

    def _apply_candidate_compaction(index: int) -> bool:
        state = st._candidate_request_states.get(index) or {}
        st._applied_compaction["state"] = state.get("compaction_state")
        if _conversation.current():
            # an agent inside the chat: its own prompt was compacted, the chat's history stays
            _own = state.get("compaction_state") or {}
            if not _own.get("summary") or _own.get("applied"):
                return False
            _own["applied"] = True
            return True
        if st.history_session is not None:
            return apply_compaction_state(
                st.history_session,
                state.get("compaction_state"),
            )
        return apply_compaction_state_for_session(
            st.session_id,
            state.get("compaction_state"),
        )
    st._apply_candidate_compaction = _apply_candidate_compaction
    st._round_deadline = time.time() + max(st.agent_stream_timeout * 4, 1200)
    st._round_start = time.time()
    st._round_first_event_logged = False
    st._round_first_token_logged = False
    st._round_actual_model = st.model
    st._round_actual_endpoint_id = st.actual_endpoint_id
    st._round_actual_endpoint_label = st.actual_endpoint_label
    st._round_real_input_tokens = 0
    st._round_real_output_tokens = 0
    st._round_has_real_usage = False
    st._round_usage_finalized = False
    st._streamed_tool_markup = ""
    st.candidate_index = 0

    def _finalize_round_usage(*, include_empty: bool = True):
        if st._round_usage_finalized:
            return
        st._round_usage_finalized = True
        if (
            not include_empty
            and not st._round_has_real_usage
            and not st.round_response
            and not st.round_reasoning
            and not st.native_tool_calls
        ):
            return
        if st._round_has_real_usage:
            round_input_tokens = st._round_real_input_tokens
            round_output_tokens = st._round_real_output_tokens
            usage_source = "real"
        else:
            from src.models.generation_budget import estimate_tool_schema_tokens
            round_input_tokens = estimate_tokens(
                st._last_route_request_messages
            ) + estimate_tool_schema_tokens(st._last_route_tools)
            round_output_tokens = max(
                len(st.round_response + st.round_reasoning) // 4,
                0,
            )
            usage_source = "estimated"
        st.usage_buckets.append(_usage_bucket(
            round_num=st.round_num,
            model=st._round_actual_model,
            endpoint_id=st._round_actual_endpoint_id,
            endpoint_label=st._round_actual_endpoint_label,
            endpoint_cost_tracked=st.actual_endpoint_cost_tracked,
            input_tokens=round_input_tokens,
            output_tokens=round_output_tokens,
            usage_source=usage_source,
        ))
    st._finalize_round_usage = _finalize_round_usage
    logger.info(
        "[agent-timing] round_start round=%s model=%s endpoint=%s prompt_tokens=%s output_tokens=%s tools=%s native_tools=%s timeout=%s",
        st.round_num,
        st.model,
        st.endpoint_url,
        estimate_tokens(st.messages),
        st.max_tokens,
        len(st._tool_names_sent),
        bool(st.all_tool_schemas),
        st.agent_stream_timeout,
    )
    if _model_request_capture_enabled():
        _snapshot_messages = st._active_route_state.get("request_messages")
        if _snapshot_messages is None:
            _snapshot_messages = st._trim_route_request_messages(
                st.endpoint_url,
                st.model,
                st._active_route_state["messages"],
            )
            st._active_route_state["request_messages"] = _snapshot_messages
            st._last_route_request_messages = _snapshot_messages
        yield "data: " + json.dumps({
            "type": "model_request_snapshot",
            **_model_request_snapshot(
                round_num=st.round_num,
                model=st.model,
                messages=_snapshot_messages,
                tools=st.all_tool_schemas or [],
                temperature=st.temperature,
                max_tokens=st.max_tokens,
                prompt_type=st.prompt_type if st.round_num == 1 else None,
                agent_prompt_mode="agent",
            ),
        }) + "\n\n"
