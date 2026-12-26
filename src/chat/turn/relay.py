"""Chat turn relay: runs the agent/chat stream for one prepared turn, relays SSE, saves the reply."""
import asyncio
import json
import time
from core.database import set_session_mode
from core.deps import effective_user
from core.log_safety import redact_url
from core.models import ChatMessage
from core.sse import format_sse
from src.agent import runs as agent_runs
from src.agent.context.compactor import apply_compaction_state, compacted_event
from src.agent.stopped_turn import PartialTurn, stopped_content, stopped_metadata
from src.chat.request import (
    accumulate_token_usage, run_post_response_tasks, save_assistant_response,
    save_stopped_response,
)
from src.chat.turn import steps as _turn_steps
from src.constants import NINFER_WIRE_KEY
from src.models.context import estimate_tokens
from src.models.foreground_routing import (
    build_foreground_model_candidates, build_foreground_route_descriptors,
)
from src.models.llm_core import (
    _normalize_http_status, explicit_temperature, provider_failure_message,
    stream_error_user_reason, stream_llm_with_fallback,
)
from src.research.routes import _resolve_research_endpoint
from src.settings.read import setting
from src.trust.policy import WEB_TOOL_NAMES
from typing import Any, AsyncGenerator, Dict
from src.chat.turn.helpers import (
    _AgentRenderState, _active_streams, _annotate_chat_cost,
    _chat_candidate_request_factory, _effective_agent_rounds,
    _effective_native_output_tokens, _ensure_current_request_is_latest_user,
    _post_response_extraction_allowed, _stream_failure_status, _stream_set,
    _visible_response_text_for_save, logger,
)
from src.chat.turn.runtime_context import (
    _agent_turn_cwd, _external_execution_bridge, _stream_agent_with_execution_bridge,
)
from src.chat.turn.session_route import _first_image_attachment


def _turn_user_message_id(sess):
    """Saved id of the message this turn answers; the page edits and regenerates by it."""
    for msg in reversed(getattr(sess, "history", None) or []):
        if getattr(msg, "role", "") == "user":
            return (getattr(msg, "metadata", None) or {}).get("_db_id")
    return None


async def stream_with_save(
    *,
    _delegated_credential,
    _effective_mode,
    _plan_state_store,
    _request_authority,
    _search_enabled,
    _steer_turn,
    _turn_contract,
    _user,
    _workspace_agent_intent,
    active_doc,
    active_email_ctx,
    approved_plan,
    att_ids,
    auto_escalated,
    card_resume_state,
    card_sibling_state,
    chat_handler,
    chat_mode,
    client_runtime_context,
    continuation_state,
    ctx,
    disabled_tools,
    effective_do_research,
    exact_tool_approval,
    external_untrusted_context_seen,
    foreground_policy,
    image_generation_session,
    incognito,
    memory_manager,
    memory_vector,
    message,
    pending_tool_approval,
    plan_mode,
    plan_state,
    preset_id,
    reasoning_effort,
    request,
    research_handler,
    selected_endpoint_id,
    sess,
    session,
    session_manager,
    skills_manager,
    temperature_override,
    thinking_mode,
    tool_approval_continuation,
    tool_policy,
    user_requested_agent,
    webhook_manager,
    workspace,
    workspace_rejected,
) -> AsyncGenerator[str, None]:
    """One chat/agent turn as SSE text; saves the reply. Args: the turn state prepare.py built."""
    research_sources = None
    web_sources = ctx.web_sources

    _active_streams[session] = {"status": "streaming", "partial": "", "query": message, "is_research": effective_do_research, "mode": _effective_mode,
                                "started_monotonic": time.monotonic()}
    try:
        from src.lookout import core as _lookout_reg
        _lookout_reg.turn_started(session)
    except Exception:
        pass
    if not tool_approval_continuation:
        _turn_mode_ev = {'type': 'turn_mode', 'mode': _effective_mode, 'auto_escalated': auto_escalated}
        try:
            from src.agent.personas import registry as _personas_reg
            if _personas_reg.is_persona_id(preset_id):
                _turn_mode_ev['persona'] = _personas_reg.label(
                    _personas_reg.resolve(preset_id, getattr(chat_handler, "preset_manager", None)))
        except Exception:
            pass
        yield format_sse(_turn_mode_ev)
    if card_resume_state is not None:
        yield format_sse({'type': 'card_resumed', 'kind': card_resume_state.kind, 'id': card_resume_state.ref_id})
    if continuation_state is not None:
        yield format_sse({'type': 'continuation_started', 'continuation': {k: v for k, v in continuation_state.meta().items() if k != 'request'}})

    # workspace refused: tell UI
    if workspace_rejected:
        yield format_sse({'type': 'workspace_rejected', 'data': {'path': workspace_rejected}})

    if ctx.preprocessed.attachment_meta:
        yield format_sse({'type': 'attachments', 'data': ctx.preprocessed.attachment_meta})

    for _opened in ctx.auto_opened_docs:
        yield (
            format_sse({"type": "doc_update", **_opened})
        )

    if web_sources:
        yield format_sse({'type': 'web_sources', 'data': web_sources})

    if ctx.used_memories:
        yield format_sse({'type': 'memories_used', 'data': ctx.used_memories})

    _injected_context = getattr(ctx, "injected_context", None)
    if _injected_context:
        yield format_sse({'type': 'injected_context', 'data': _injected_context})

    if effective_do_research:
        _r_ep, _r_model, _r_headers = _resolve_research_endpoint(sess)
        _auth_keys = list(_r_headers.keys()) if _r_headers else []
        logger.info(f"Research endpoint resolved: model={_r_model}, endpoint={redact_url(_r_ep)}, auth_keys={_auth_keys}, sess_headers_keys={list(sess.headers.keys()) if isinstance(sess.headers, dict) else type(sess.headers)}")

        _prior_json = research_handler._get_session_json(session)
        _history_len = len(sess.history) if hasattr(sess, 'history') else 0
        _is_first_research = not _prior_json and _history_len <= 2

        if _is_first_research:
            logger.info(f"First research message — asking clarifying questions for: {message[:60]}")
            yield format_sse({"type": "model_info", "model": sess.model, "suffix": "Research",
                              "user_message_id": _turn_user_message_id(sess)})
            set_session_mode(session, "research_pending")
            ctx.messages.insert(0, {"role": "system", "content":
                "The user wants to start deep web research. Before searching, ask 2-3 brief "
                "clarifying questions to understand exactly what they want to know. For example: "
                "what aspects matter most, are they comparing to something, what's their context "
                "(moving, traveling, curiosity). Be conversational. Keep it short."
            })
            if foreground_policy.enabled:
                getattr(ctx, "route_messages", ctx.messages).insert(0, dict(ctx.messages[0]))
            _skip_research = True
        else:
            _skip_research = False

        if not _skip_research:
            def _on_research_done(_sid, _result, _sources, _findings):
                """Persist research on finish. Failed save raises for one retry."""
                if incognito:
                    return
                from src.research.handler import persist_chat_research
                if persist_chat_research(session_manager, _sid, _result, _sources, _findings):
                    from src.trust import taint as _chat_taint
                    _chat_taint.mark(_sid, ["research"])

            _prior_report = ""
            _prior_findings = None
            _prior_urls = None
            _prior_json = research_handler._get_session_json(session)
            if _prior_json:
                _prior_report = _prior_json.get("raw_report", "")
                _prior_findings = _prior_json.get("raw_findings")
                _src_urls = {s.get("url", "") for s in (_prior_json.get("sources") or []) if s.get("url")}
                _prior_urls = _src_urls if _src_urls else None
                if _prior_report:
                    logger.info(f"Continuing research for session {session} with {len(_src_urls)} prior URLs")

            _research_query = await research_handler.synthesize_query(
                sess, message, _r_ep, _r_model, _r_headers,
            )
            logger.info(f"Research query: {_research_query[:120]}")

            research_handler.start_research(
                session, _research_query, _r_ep, _r_model,
                llm_headers=_r_headers,
                prior_report=_prior_report,
                prior_findings=_prior_findings,
                prior_urls=_prior_urls,
                on_complete=_on_research_done,
                owner=_user,
                chat_id=session,
            )

            _heartbeat_counter = 0
            _last_progress = {}
            _sent_avg = False
            while True:
                status = research_handler.get_status(session)
                if not status or status["status"] != "running":
                    break
                progress = status.get("progress", {})
                if progress and progress != _last_progress:
                    _last_progress = progress
                    if not _sent_avg:
                        _sent_avg = True
                        progress = dict(progress)
                        progress["started_at"] = status.get("started_at")
                        avg = status.get("avg_duration")
                        if avg:
                            progress["avg_duration"] = avg
                    yield format_sse({'type': 'research_progress', 'data': progress})
                    _heartbeat_counter = 0
                else:
                    _heartbeat_counter += 1
                    yield f": heartbeat {_heartbeat_counter}\n\n"
                await asyncio.sleep(1.0)

            research_sources = research_handler.get_sources(session)
            if research_sources:
                yield format_sse({'type': 'research_sources', 'data': research_sources})

            research_findings = research_handler.get_raw_findings(session)
            if research_findings:
                yield format_sse({'type': 'research_findings', 'data': research_findings})

            from src.constants import RESEARCH_STATUS_STOPPED as _R_STOPPED
            _done = {'session_id': session}
            if status and status.get("status") == _R_STOPPED:
                _done.update(status=_R_STOPPED, stopped_reason=status.get("stopped_reason") or "")
            yield format_sse({'type': 'research_done', 'data': _done})
            yield "data: [DONE]\n\n"
            research_handler.clear_result(session)
            _stream_set(session, status="done")
            _active_streams.pop(session, None)
            return

    context_source = (
        getattr(ctx, "route_messages", ctx.messages)
        if foreground_policy.enabled
        else ctx.messages
    )
    messages = (
        list(context_source)
        if tool_approval_continuation
        else _ensure_current_request_is_latest_user(context_source, message)
    )
    if card_resume_state is not None:
        messages.extend(card_resume_state.messages())
        if getattr(card_resume_state, "stop_tools", False):
            from src.trust.approvals.denials import RESUMED_STOPPED
            RESUMED_STOPPED.set(True)
    elif card_sibling_state is not None:
        messages.extend(card_sibling_state.messages())
    elif continuation_state is not None:
        messages.extend(continuation_state.messages())
        if continuation_state.origin == "verify":
            from src.plans import verify as _plan_verify
            messages.extend(await asyncio.to_thread(_plan_verify.messages, effective_user(request), session))
    from src.trust import taint as _chat_taint
    await asyncio.to_thread(_chat_taint.note_messages, session, messages)

    if ctx.was_compacted:
        yield compacted_event(ctx.context_length, ctx.compaction_state)
    if ctx.context_trimmed and not ctx.was_compacted:
        yield format_sse({'type': 'context_trimmed', 'data': {'context_length': ctx.context_length, 'messages_before': ctx.context_messages_before_trim, 'messages_after': ctx.context_messages_after_trim, 'tokens_before': ctx.context_tokens_before_trim, 'tokens_after': ctx.context_tokens_after_trim}})

    full_response = ""
    _render_state = _AgentRenderState()
    _partial_turn = PartialTurn()
    thinking_response = ""
    last_metrics = None

    _foreground_policy = foreground_policy
    _foreground_candidates = build_foreground_model_candidates(
        sess.endpoint_url,
        sess.model,
        sess.headers,
        owner=_user,
        policy=_foreground_policy,
    )
    _foreground_route_descriptors = build_foreground_route_descriptors(
        sess.endpoint_url,
        sess.model,
        sess.headers,
        owner=_user,
        policy=_foreground_policy,
        selected_endpoint_id=selected_endpoint_id or getattr(sess, "endpoint_id", None),
    )
    _chat_request_factory = None
    _selected_context_length = getattr(ctx, "context_length", 0)
    _chat_request_state = {
        "context_lengths": {0: _selected_context_length},
        "requests": {0: messages},
        "trim_stats": {},
    }
    if _foreground_policy.enabled:
        _chat_request_factory, _chat_request_state = _chat_candidate_request_factory(
            messages,
            _selected_context_length,
            session=sess,
            owner=_user,
        )

    _model_suffix = "Research" if effective_do_research else None
    _selected_route = _foreground_route_descriptors[0]
    _model_info = {
        "type": "model_info",
        "model": sess.model,
        "endpoint_id": _selected_route.get("endpoint_id"),
        "endpoint_label": _selected_route.get("endpoint_label"),
    }
    if _model_suffix:
        _model_info["suffix"] = _model_suffix
    if not incognito:
        _model_info["user_message_id"] = _turn_user_message_id(sess)
    yield format_sse(_model_info)

    _terminal_saved = False
    if image_generation_session:
        _image_upload = _first_image_attachment(chat_handler, att_ids, owner=_user)
        _image_tool_name = "edit_image" if _image_upload else "generate_image"
        _blocked_image_tool = next((
            name for name in dict.fromkeys(("generate_image", _image_tool_name))
            if tool_policy.blocks(name)
        ), None)
        if _blocked_image_tool:
            _blocked_msg = tool_policy.reason_for(_blocked_image_tool)
            yield format_sse({"delta": _blocked_msg})
            yield "data: [DONE]\n\n"
            _active_streams.pop(session, None)
            return
        if not setting("image_gen_enabled"):
            yield format_sse({"delta": "Image generation is disabled by the administrator."})
            yield "data: [DONE]\n\n"
            _active_streams.pop(session, None)
            return
        from src.agent.ai_interaction import do_edit_image, do_generate_image
        _user_msg = message or ""
        yield format_sse({"type": "tool_start", "tool": _image_tool_name, "command": _user_msg[:100]})
        yield ": heartbeat\n\n"
        _progress_queue: asyncio.Queue = asyncio.Queue()

        async def _image_progress_callback(progress: Dict[str, Any]):
            try:
                _progress_queue.put_nowait(progress)
            except Exception:
                pass

        if _image_upload:
            _img_task = asyncio.create_task(do_edit_image(
                _user_msg,
                _image_upload.get("path", ""),
                model_spec=sess.model,
                session_id=session,
                owner=_user,
                size="auto",
                progress_callback=_image_progress_callback,
            ))
        else:
            _img_task = asyncio.create_task(do_generate_image(f"{_user_msg}\n{sess.model}\n512x512", session, owner=_user))
        _img_started = time.time()
        _img_tick = 0
        while not _img_task.done():
            try:
                _progress = await asyncio.wait_for(_progress_queue.get(), timeout=2.0)
            except asyncio.TimeoutError:
                _progress = None
            _img_tick += 1
            _elapsed = int(time.time() - _img_started)
            _label = "Editing image" if _image_upload else "Generating image"
            yield ": image generation still running\n\n"
            _progress_data = {"type": "tool_progress", "tool": _image_tool_name, "message": f"{_label}… {_elapsed}s", "elapsed": _elapsed, "tick": _img_tick}
            if isinstance(_progress, dict) and _progress.get("total"):
                _step = int(_progress.get("step") or 0)
                _total = int(_progress.get("total") or 0)
                _percent = _progress.get("percent")
                _progress_data.update({
                    "step": _step,
                    "total": _total,
                    "percent": _percent,
                    "message": f"{_label}… {_step}/{_total}",
                })
            yield format_sse(_progress_data)
        _img_result = await _img_task
        _img_output = _img_result.get("results", _img_result.get("error", ""))
        _img_tool_data = {"type": "tool_output", "tool": _image_tool_name, "command": _user_msg[:100], "output": _img_output, "exit_code": 0 if "error" not in _img_result else 1}
        for _k in ("image_url", "image_id", "image_prompt", "image_model", "image_size", "image_quality"):
            if _k in _img_result:
                _img_tool_data[_k] = _img_result[_k]
        if _image_upload:
            _img_tool_data["source_image"] = {
                "id": _image_upload.get("id"),
                "name": _image_upload.get("name") or _image_upload.get("original_name"),
            }
        yield format_sse(_img_tool_data)
        if _img_result.get("image_url"):
            _img_event = {"type": "generated_image", "url": _img_result.get("image_url")}
            for _k in ("image_url", "image_id", "image_prompt", "image_model", "image_size", "image_quality"):
                if _img_result.get(_k):
                    _img_event[_k] = _img_result[_k]
            yield format_sse(_img_event)
        _desc = _img_result.get("results", _img_result.get("error", "Image generation complete"))
        full_response = _desc
        yield format_sse({"delta": _desc})
        if not incognito:
            _ev = {"round": 1, "tool": _image_tool_name, "command": _user_msg[:100], "output": _img_output, "exit_code": 0 if "error" not in _img_result else 1}
            for _ek in ("image_url", "image_id", "image_prompt", "image_model", "image_size", "image_quality"):
                if _img_result.get(_ek):
                    _ev[_ek] = _img_result[_ek]
            if _image_upload:
                _ev["source_image_id"] = _image_upload.get("id")
                _ev["source_image_name"] = _image_upload.get("name") or _image_upload.get("original_name")
            sess.add_message(ChatMessage("assistant", full_response, metadata={"tool_events": [_ev], "model": sess.model}))
            session_manager.save_sessions()
        yield format_sse({"type": "metrics", "data": {"total_time": 0}})
        yield "data: [DONE]\n\n"
        _active_streams.pop(session, None)
        return
    elif chat_mode == "chat":
        _chat_start = time.time()
        _answered_by = None
        _requested_model = sess.model
        _actual_model = None
        _requested_route = _foreground_route_descriptors[0]
        _actual_route = _requested_route
        _actual_candidate_index = 0
        _chat_terminal_saved = False
        def _commit_chat_compaction(candidate_index: int) -> bool:
            return apply_compaction_state(
                sess,
                _chat_request_state.get("compactions", {}).get(candidate_index),
            )

        try:
            async for chunk in stream_llm_with_fallback(
                _foreground_candidates,
                messages,
                temperature=explicit_temperature(temperature_override),
                max_tokens=0,
                prompt_type=preset_id,
                tools=None,
                session_id=session,
                fallback_statuses=_foreground_policy.eligible_statuses,
                fallback_on_empty=_foreground_policy.fallback_on_empty,
                candidate_request_factory=_chat_request_factory,
                candidate_route_descriptors=_foreground_route_descriptors,
                thinking_mode=thinking_mode,
                reasoning_effort=reasoning_effort,
            ):
                if chunk.startswith("data: ") and not chunk.startswith("data: [DONE]"):
                    try:
                        data = json.loads(chunk[6:])
                        if "delta" in data:
                            if _commit_chat_compaction(_actual_candidate_index):
                                _compacted_length = _chat_request_state["context_lengths"].get(
                                    _actual_candidate_index,
                                    _selected_context_length,
                                )
                                yield compacted_event(_compacted_length, _chat_request_state.get("compactions", {}).get(_actual_candidate_index))
                            if data.get("thinking"):
                                thinking_response += data["delta"]
                            else:
                                full_response += data["delta"]
                                _stream_set(session, partial=full_response)
                            yield chunk
                        elif data.get("type") == "fallback":
                            _answered_by = data.get("answered_by") or _answered_by
                            _actual_model = _actual_model or _answered_by
                            _actual_candidate_index = data.get("candidate_index", 0)
                            if not isinstance(_actual_candidate_index, int):
                                _actual_candidate_index = 0
                            if 0 <= _actual_candidate_index < len(_foreground_route_descriptors):
                                _actual_route = _foreground_route_descriptors[_actual_candidate_index]
                            if _commit_chat_compaction(_actual_candidate_index):
                                _compacted_length = _chat_request_state["context_lengths"].get(
                                    _actual_candidate_index,
                                    _selected_context_length,
                                )
                                yield compacted_event(_compacted_length, _chat_request_state.get("compactions", {}).get(_actual_candidate_index))
                            data["selected_model"] = data.get("selected_model") or _requested_model
                            yield format_sse(data)
                        elif data.get("type") == "model_actual":
                            if _commit_chat_compaction(_actual_candidate_index):
                                _compacted_length = _chat_request_state["context_lengths"].get(
                                    _actual_candidate_index,
                                    _selected_context_length,
                                )
                                yield compacted_event(_compacted_length, _chat_request_state.get("compactions", {}).get(_actual_candidate_index))
                            _actual_model = data.get("model") or _actual_model
                            data["requested_model"] = _requested_model
                            data["requested_endpoint_id"] = _requested_route.get("endpoint_id")
                            data["requested_endpoint_label"] = _requested_route.get("endpoint_label")
                            data["endpoint_id"] = _actual_route.get("endpoint_id")
                            data["endpoint_label"] = _actual_route.get("endpoint_label")
                            yield format_sse(data)
                        elif data.get("type") == "usage":
                            if _commit_chat_compaction(_actual_candidate_index):
                                _compacted_length = _chat_request_state["context_lengths"].get(
                                    _actual_candidate_index,
                                    _selected_context_length,
                                )
                                yield compacted_event(_compacted_length, _chat_request_state.get("compactions", {}).get(_actual_candidate_index))
                            last_metrics = data.get("data", {})
                            _reported_model = last_metrics.get("model")
                            last_metrics["requested_model"] = _requested_model
                            last_metrics["model"] = _reported_model or _actual_model or _answered_by or _requested_model
                            last_metrics["requested_endpoint_id"] = _requested_route.get("endpoint_id")
                            last_metrics["requested_endpoint_label"] = _requested_route.get("endpoint_label")
                            last_metrics["endpoint_id"] = _actual_route.get("endpoint_id")
                            last_metrics["endpoint_label"] = _actual_route.get("endpoint_label")
                            if isinstance(
                                _actual_route.get("endpoint_cost_tracked"),
                                bool,
                            ):
                                last_metrics["endpoint_cost_tracked"] = _actual_route.get(
                                    "endpoint_cost_tracked"
                                )
                            _actual_context_length = _chat_request_state["context_lengths"].get(
                            _actual_candidate_index,
                                _selected_context_length,
                            )
                            _route_trim = _chat_request_state.get("trim_stats", {}).get(
                                _actual_candidate_index,
                                {},
                            )
                            if _route_trim and (
                                _route_trim.get("messages_after") < _route_trim.get("messages_before")
                                or _route_trim.get("tokens_after") < _route_trim.get("tokens_before")
                            ):
                                last_metrics["context_trimmed"] = True
                                last_metrics["context_messages_before_trim"] = _route_trim.get("messages_before")
                                last_metrics["context_messages_after_trim"] = _route_trim.get("messages_after")
                                last_metrics["context_tokens_before_trim"] = _route_trim.get("tokens_before")
                                last_metrics["context_tokens_after_trim"] = _route_trim.get("tokens_after")
                            elif ctx.context_trimmed:
                                last_metrics["context_trimmed"] = True
                                last_metrics["context_messages_before_trim"] = ctx.context_messages_before_trim
                                last_metrics["context_messages_after_trim"] = ctx.context_messages_after_trim
                                last_metrics["context_tokens_before_trim"] = ctx.context_tokens_before_trim
                                last_metrics["context_tokens_after_trim"] = ctx.context_tokens_after_trim
                            if _actual_context_length and last_metrics.get("input_tokens"):
                                pct = min(round((last_metrics["input_tokens"] / _actual_context_length) * 100, 1), 100.0)
                                last_metrics["context_percent"] = pct
                                last_metrics["context_length"] = _actual_context_length
                            try:
                                from src.agent.prompt.usage import (
                                    apply_to_metrics as _apply_prompt_usage,
                                )
                                await asyncio.to_thread(
                                    _apply_prompt_usage,
                                    last_metrics,
                                    _chat_request_state["requests"].get(_actual_candidate_index, messages),
                                    None,
                                    provider_tokens=last_metrics.get("input_tokens") or 0,
                                    context_length=_actual_context_length,
                                )
                            except Exception:
                                logger.debug("prompt usage metrics skipped", exc_info=True)
                            if last_metrics.get("gen_tps") and not last_metrics.get("tokens_per_second"):
                                last_metrics["tokens_per_second"] = last_metrics["gen_tps"]
                                last_metrics["tps_source"] = "backend"
                            last_metrics.setdefault("response_time", round(time.time() - _chat_start, 2))
                            _annotate_chat_cost(last_metrics, sess)
                            yield format_sse({"type": "metrics", "data": last_metrics})
                    except json.JSONDecodeError:
                        yield chunk
                elif chunk.startswith("event: error"):
                    logger.warning(f"Stream error for {sess.model} on {sess.endpoint_url}: {chunk!r}")
                    if (
                        not _chat_terminal_saved
                        and (full_response.strip() or thinking_response.strip())
                    ):
                        _failure_status = _stream_failure_status(chunk)
                        _failure_message = provider_failure_message(
                            _failure_status, stream_error_user_reason(chunk))
                        _terminal_content = full_response.strip()
                        _failure_note = f"[Response stopped: {_failure_message}]"
                        _terminal_content = (
                            f"{_terminal_content}\n\n{_failure_note}"
                            if _terminal_content
                            else _failure_note
                        )
                        _had_terminal_usage = bool(last_metrics)
                        _terminal_metrics = dict(last_metrics or {})
                        if not _had_terminal_usage:
                            _actual_request_messages = _chat_request_state["requests"].get(
                                _actual_candidate_index,
                                messages,
                            )
                            _actual_context_length = _chat_request_state["context_lengths"].get(
                                _actual_candidate_index,
                                _selected_context_length,
                            )
                            _estimated_input = estimate_tokens(_actual_request_messages)
                            _estimated_output = max(
                                len(full_response + thinking_response) // 4,
                                0,
                            )
                            _terminal_metrics.update({
                                "input_tokens": _estimated_input,
                                "output_tokens": _estimated_output,
                                "total_tokens": _estimated_input + _estimated_output,
                                "usage_source": "estimated",
                                "response_time": round(time.time() - _chat_start, 2),
                                "context_length": _actual_context_length,
                                "context_percent": (
                                    min(
                                        round(
                                            (_estimated_input / _actual_context_length) * 100,
                                            1,
                                        ),
                                        100.0,
                                    )
                                    if _actual_context_length
                                    else 0
                                ),
                            })
                        _terminal_metrics.update({
                            "failed": True,
                            "failure": {
                                "status": _failure_status,
                                "message": _failure_message,
                            },
                            "model": _actual_model or _answered_by or _requested_model,
                            "requested_model": _requested_model,
                            "endpoint_id": _actual_route.get("endpoint_id"),
                            "endpoint_label": _actual_route.get("endpoint_label"),
                            "requested_endpoint_id": _requested_route.get("endpoint_id"),
                            "requested_endpoint_label": _requested_route.get("endpoint_label"),
                        })
                        if isinstance(
                            _actual_route.get("endpoint_cost_tracked"),
                            bool,
                        ):
                            _terminal_metrics["endpoint_cost_tracked"] = _actual_route.get(
                                "endpoint_cost_tracked"
                            )
                        if thinking_response.strip():
                            _terminal_metrics["thinking"] = thinking_response.strip()
                        from src.tools.runtime.server_check import (
                            SERVER_CHECK_METADATA as _SC_KEY, model_error_note as _model_error_note,
                        )
                        _terminal_metrics[_SC_KEY] = [_model_error_note(_failure_message)]
                        _commit_chat_compaction(_actual_candidate_index)
                        _saved_id = save_assistant_response(
                            sess,
                            session_manager,
                            session,
                            _terminal_content,
                            _turn_steps.with_steps(session, _terminal_metrics),
                            incognito=incognito,
                        )
                        accumulate_token_usage(session, _terminal_metrics)
                        _chat_terminal_saved = True
                        _stream_set(session, status="error")
                        if _saved_id:
                            yield format_sse({"type": "message_saved", "id": _saved_id, **_turn_steps.saved_event(session)})
                        yield format_sse({"type": "chat_terminal", "data": _terminal_metrics})
                    yield chunk
                elif chunk.startswith("event: "):
                    if chunk.startswith("event: error"):
                        _stream_set(session, status="error")
                    yield chunk
                elif chunk == "data: [DONE]\n\n":
                    if _chat_terminal_saved:
                        # after terminal error: never re-save
                        continue
                    if not last_metrics and full_response:
                        _elapsed = time.time() - _chat_start
                        _est_out = estimate_tokens(full_response)
                        _tps = round(_est_out / _elapsed, 2) if _elapsed > 0 else 0
                        _actual_context_length = _chat_request_state["context_lengths"].get(
                            _actual_candidate_index,
                            _selected_context_length,
                        )
                        _actual_request_messages = _chat_request_state["requests"].get(
                            _actual_candidate_index,
                            messages,
                        )
                        _est_in = estimate_tokens(_actual_request_messages)
                        _ctx_pct = min(round((_est_in / _actual_context_length) * 100, 1), 100.0) if _actual_context_length else 0
                        last_metrics = {
                            "response_time": round(_elapsed, 2),
                            "input_tokens": _est_in,
                            "output_tokens": _est_out,
                            "tokens_per_second": _tps,
                            "request_context_tokens": _est_in,
                            "context_percent": _ctx_pct,
                            "context_length": _actual_context_length,
                            "model": _actual_model or _answered_by or _requested_model,
                            "requested_model": _requested_model,
                            "requested_endpoint_id": _requested_route.get("endpoint_id"),
                            "requested_endpoint_label": _requested_route.get("endpoint_label"),
                            "endpoint_id": _actual_route.get("endpoint_id"),
                            "endpoint_label": _actual_route.get("endpoint_label"),
                            "usage_source": "estimated",
                        }
                        if isinstance(
                            _actual_route.get("endpoint_cost_tracked"),
                            bool,
                        ):
                            last_metrics["endpoint_cost_tracked"] = _actual_route.get(
                                "endpoint_cost_tracked"
                            )
                        try:
                            from src.agent.prompt.usage import apply_to_metrics as _apply_prompt_usage
                            await asyncio.to_thread(
                                _apply_prompt_usage,
                                last_metrics, _actual_request_messages, None,
                                context_length=_actual_context_length,
                            )
                        except Exception:
                            logger.debug("prompt usage metrics skipped", exc_info=True)
                        _annotate_chat_cost(last_metrics, sess)
                        yield format_sse({"type": "metrics", "data": last_metrics})
                    if full_response:
                        _commit_chat_compaction(_actual_candidate_index)
                        _metrics_to_save = dict(last_metrics or {})
                        _round_texts = _metrics_to_save.get("round_texts") or []
                        _final_round_text = next(
                            (
                                _visible_response_text_for_save(_item)
                                for _item in reversed(_round_texts)
                                if _visible_response_text_for_save(_item)
                            ),
                            "",
                        )
                        _response_to_save = (
                            _final_round_text
                            if _metrics_to_save.get("tool_events") and _final_round_text
                            else _visible_response_text_for_save(full_response)
                        )
                        if thinking_response.strip() and not _metrics_to_save.get("thinking"):
                            _metrics_to_save["thinking"] = thinking_response.strip()
                        _saved_id = save_assistant_response(
                            sess, session_manager, session, _response_to_save,
                            _turn_steps.with_steps(session, _metrics_to_save),
                            web_sources=web_sources,
                            research_sources=research_sources,
                            used_memories=ctx.used_memories,
                            do_research=effective_do_research,
                            incognito=incognito,
                        )
                        _chat_terminal_saved = True
                        if _saved_id:
                            yield format_sse({"type": "message_saved", "id": _saved_id, **_turn_steps.saved_event(session)})
                        run_post_response_tasks(
                            sess, session_manager, session, message, _response_to_save,
                            _metrics_to_save, ctx.uprefs, memory_manager, memory_vector, webhook_manager,
                            incognito=incognito,
                            owner=_user,
                            turn_id=getattr(_request_authority, "request_id", None),
                            allow_background_extraction=_post_response_extraction_allowed(
                                tools_blocked=tool_policy.block_all_tool_calls,
                                tool_approval_continuation=tool_approval_continuation,
                                client_runtime_context=client_runtime_context,
                            ),
                        )
                    _stream_set(session, status="done")
                    yield chunk
        except (asyncio.CancelledError, GeneratorExit):
            try:
                if not incognito and not _chat_terminal_saved:
                    logger.info("Client disconnected mid-stream (chat mode) for session %s, saving partial (%d chars)", session, len(full_response))
                    save_stopped_response(
                        sess, session_manager, session, full_response,
                        _turn_steps.with_steps(session, stopped_metadata(
                            PartialTurn(),
                            {
                                "model": _actual_model or _answered_by or _requested_model,
                                "requested_model": _requested_model,
                                "endpoint_id": _actual_route.get("endpoint_id"),
                                "endpoint_label": _actual_route.get("endpoint_label"),
                                "requested_endpoint_id": _requested_route.get("endpoint_id"),
                                "requested_endpoint_label": _requested_route.get("endpoint_label"),
                            },
                            thinking=thinking_response,
                        )),
                    )
            except Exception:
                logger.exception("Failed to save partial response on disconnect (session %s)", session)
            raise
        finally:
            _active_streams.pop(session, None)
    else:
        _agent_rounds = 0
        _agent_tool_calls = 0
        _answered_by = None
        _requested_model = sess.model
        _actual_model = None
        _agent_requested_route = _foreground_route_descriptors[0]
        _agent_actual_endpoint_id = _agent_requested_route.get("endpoint_id")
        _agent_actual_endpoint_label = _agent_requested_route.get("endpoint_label")
        _agent_round_models = {1: _requested_model}
        _agent_round_endpoint_ids = {1: _agent_actual_endpoint_id}
        _agent_round_endpoint_labels = {1: _agent_actual_endpoint_label}
        _terminal_saved = False
        _no_tool_post = None
        try:
            from src.settings.store import DEFAULT_SETTINGS as _DEFAULT_SETTINGS
            _DEFAULT_ROUNDS = int(_DEFAULT_SETTINGS["agent_max_rounds"])
            try:
                _tool_budget = int(setting("agent_max_tool_calls"))
            except (TypeError, ValueError):
                _tool_budget = 0
            _max_rounds = _effective_agent_rounds(
                setting("agent_max_rounds"),
                client_runtime_context,
                _DEFAULT_ROUNDS,
                message=message,
                workspace_agent_intent=_workspace_agent_intent,
            )
            _plan_check_turn = None
            if continuation_state is not None and continuation_state.origin == "verify":
                from src.constants import PLAN_VERIFY_MAX_ROUNDS
                _plan_check_turn = {"rounds": _max_rounds}
                _max_rounds = min(_max_rounds or PLAN_VERIFY_MAX_ROUNDS, PLAN_VERIFY_MAX_ROUNDS)
            _max_tokens = _effective_native_output_tokens(0, client_runtime_context)

            _forced_tools = None
            if _search_enabled:
                _forced_tools = set(WEB_TOOL_NAMES)
            if _turn_contract is not None:
                _forced_tools = set(_turn_contract.offered)

            async for chunk in _stream_agent_with_execution_bridge(
                _external_execution_bridge(client_runtime_context),
                sess.endpoint_url,
                sess.model,
                messages,
                headers=sess.headers,
                temperature=explicit_temperature(temperature_override),
                max_tokens=_max_tokens,
                prompt_type=preset_id,
                max_tool_calls=_tool_budget,
                max_rounds=_max_rounds,
                context_length=_selected_context_length,
                active_document=active_doc,
                active_email=active_email_ctx,
                session_id=session,
                history_session=sess,
                disabled_tools=disabled_tools if disabled_tools else None,
                tool_policy=tool_policy,
                owner=_user,
                fallbacks=_foreground_candidates[1:],
                route_descriptors=_foreground_route_descriptors,
                fallback_statuses=_foreground_policy.eligible_statuses,
                fallback_on_empty=_foreground_policy.fallback_on_empty,
                plan_mode=plan_mode,
                plan_review=_plan_state_store.plan_review(plan_state),
                approved_plan=approved_plan or None,
                workspace=workspace or None,
                relevant_tools=(
                    set(pending_tool_approval.selected_tools)
                    if exact_tool_approval
                    and pending_tool_approval
                    and pending_tool_approval.selected_tools
                    else None
                ),
                cwd=_agent_turn_cwd(sess, client_runtime_context),
                forced_tools=_forced_tools,
                turn_contract=_turn_contract,
                request_authority=_request_authority,
                uploaded_files=ctx.uploaded_files,
                defer_context_shaping=_foreground_policy.enabled,
                external_untrusted_context_seen=external_untrusted_context_seen,
                delegated_credential=_delegated_credential,
                exact_approval=exact_tool_approval,
                client_runtime_context=client_runtime_context,
                thinking_mode=thinking_mode,
                reasoning_effort=reasoning_effort,
                steer_turn=_steer_turn,
                plan_check_turn=_plan_check_turn,
            ):
                if chunk.startswith("data: ") and not chunk.startswith("data: [DONE]"):
                    try:
                        data = _render_state.consume(json.loads(chunk[6:]))
                        _partial_turn.consume(data)
                        if data.get("type") == "tool_text_spans":
                            continue
                        chunk = "data: " + json.dumps(data) + "\n\n"
                        if "delta" in data and data.get("type") != "final_response":
                            if not data.get("thinking"):
                                full_response = _render_state.content
                                _stream_set(session, partial=full_response)
                            yield chunk
                        elif data.get("type") == "final_response":
                            full_response = _render_state.content
                            _stream_set(session, partial=full_response)
                            yield chunk
                        elif data.get("type") == "web_sources":
                            web_sources = data.get("data", [])
                            yield chunk
                        elif data.get("type") in (
                            "tool_start", "tool_output", "agent_step",
                            "tool_pending", "tool_review",
                            "server_check",
                            "retract_round_text",
                            "round_text_masked",
                            "draft_card", "draft_resolved",
                            "plan_card",
                            "plan_change",
                            "persona_event",
                            "lookout_note",
                            "lookout_wait", "lookout_review",
                            "steer_taken",
                            "doc_stream_open", "doc_stream_delta",
                            "doc_update", "doc_suggestions", "editor_progress", "ui_control", "email_open",
                            "rounds_exhausted", "budget_exceeded",
                            "loop_breaker_triggered",
                            "intent_nudge_exhausted",
                            "ask_user",
                            "plan_update",
                            "model_request_snapshot",
                            "model_tool_proposal",
                            "tool_routing_audit",
                            "tool_resolution_audit",
                            "turn_contract",
                            "context_live",
                        ):
                            if data.get("type") == "round_text_masked" or (
                                    data.get("type") == "retract_round_text" and data.get("echo")):
                                full_response = _render_state.content
                                _stream_set(session, partial=full_response)
                            if data.get("type") == "agent_step":
                                _event_round = data.get("round", 1)
                                _agent_rounds = max(_agent_rounds, _event_round)
                                _agent_round_models.setdefault(
                                    _event_round,
                                    _actual_model or _answered_by or _requested_model,
                                )
                                _agent_round_endpoint_ids.setdefault(
                                    _event_round,
                                    _agent_actual_endpoint_id,
                                )
                                _agent_round_endpoint_labels.setdefault(
                                    _event_round,
                                    _agent_actual_endpoint_label,
                                )
                            elif data.get("type") == "tool_start":
                                _agent_tool_calls += 1
                            yield chunk
                        elif data.get("type") == "fallback":
                            _answered_by = data.get("answered_by") or _answered_by
                            _actual_model = _answered_by or _actual_model
                            if "answered_by_endpoint_id" in data:
                                _agent_actual_endpoint_id = data.get("answered_by_endpoint_id")
                            if data.get("answered_by_endpoint_label"):
                                _agent_actual_endpoint_label = data.get("answered_by_endpoint_label")
                            _event_round = data.get("round") or max(_agent_rounds, 1)
                            _agent_round_models[_event_round] = _answered_by or _requested_model
                            _agent_round_endpoint_ids[_event_round] = _agent_actual_endpoint_id
                            _agent_round_endpoint_labels[_event_round] = _agent_actual_endpoint_label
                            data["selected_model"] = data.get("selected_model") or _requested_model
                            yield chunk
                        elif data.get("type") == "model_actual":
                            _actual_model = data.get("model") or _actual_model
                            if "endpoint_id" in data:
                                _agent_actual_endpoint_id = data.get("endpoint_id")
                            if data.get("endpoint_label"):
                                _agent_actual_endpoint_label = data.get("endpoint_label")
                            _event_round = data.get("round") or max(_agent_rounds, 1)
                            _agent_round_models[_event_round] = _actual_model or _requested_model
                            _agent_round_endpoint_ids[_event_round] = _agent_actual_endpoint_id
                            _agent_round_endpoint_labels[_event_round] = _agent_actual_endpoint_label
                            data["requested_model"] = _requested_model
                            yield format_sse(data)
                        elif data.get("type") == "agent_terminal":
                            terminal_metadata = _render_state.metadata(data.get("data"))
                            last_metrics = terminal_metadata
                            failure = terminal_metadata.get("failure") or {}
                            failure_status = _normalize_http_status(
                                failure.get("status")
                            )
                            failure_reason = str(failure.get("reason") or "")
                            failure_message = provider_failure_message(failure_status, failure_reason)
                            terminal_metadata["failure"] = {
                                "status": failure_status,
                                "message": failure_message,
                            }
                            if failure_reason:
                                terminal_metadata["failure"]["reason"] = failure_reason
                            terminal_content = _render_state.open_round_text().strip()
                            failure_note = f"[Agent stopped: {failure_message}]"
                            if terminal_content:
                                terminal_content = f"{terminal_content}\n\n{failure_note}"
                            else:
                                terminal_content = failure_note
                            _render_state.thinking_metadata(terminal_metadata)
                            if not _terminal_saved:
                                _saved_id = save_assistant_response(
                                    sess,
                                    session_manager,
                                    session,
                                    terminal_content,
                                    _turn_steps.with_steps(session, terminal_metadata),
                                    web_sources=web_sources,
                                    used_memories=ctx.used_memories,
                                    incognito=incognito,
                                    executed_spans=_partial_turn.spans_for(terminal_content),
                                )
                                _terminal_saved = True
                                accumulate_token_usage(session, terminal_metadata)
                                _stream_set(session, status="error")
                                if _saved_id:
                                    yield format_sse(_render_state.message_saved(_saved_id, _turn_steps.saved_event(session)))
                            yield chunk
                        elif data.get("type") == "metrics":
                            last_metrics = _render_state.metadata(data.get("data"))
                            _reported_model = last_metrics.get("model")
                            last_metrics["requested_model"] = last_metrics.get("requested_model") or _requested_model
                            last_metrics["model"] = _reported_model or _actual_model or _answered_by or _requested_model
                            if ctx.context_trimmed:
                                last_metrics["context_trimmed"] = True
                                last_metrics["context_messages_before_trim"] = ctx.context_messages_before_trim
                                last_metrics["context_messages_after_trim"] = ctx.context_messages_after_trim
                                last_metrics["context_tokens_before_trim"] = ctx.context_tokens_before_trim
                                last_metrics["context_tokens_after_trim"] = ctx.context_tokens_after_trim
                            _metrics_event = {"type": "metrics", "data": {
                                k: v for k, v in last_metrics.items() if k != NINFER_WIRE_KEY}}
                            if data.get("teacher") is True:
                                _metrics_event["teacher"] = True
                            _metrics_round_texts = last_metrics.get("round_texts") or []
                            _metrics_fallback_response = next(
                                (
                                    _visible_response_text_for_save(_item)
                                    for _item in reversed(_metrics_round_texts)
                                    if _visible_response_text_for_save(_item)
                                ),
                                "",
                            )
                            _saveable_no_tool_response = (
                                _visible_response_text_for_save(full_response) or _metrics_fallback_response
                            )
                            if sum(1 for _item in _metrics_round_texts if _visible_response_text_for_save(_item)) > 1:
                                _saveable_no_tool_response = _metrics_fallback_response
                            if (
                                (
                                    last_metrics.get("direct_low_signal")
                                    or not last_metrics.get("tool_events")
                                )
                                and _saveable_no_tool_response
                                and not _terminal_saved
                            ):
                                _metrics_to_save = dict(last_metrics)
                                _render_state.thinking_metadata(_metrics_to_save)
                                _saved_id = save_assistant_response(
                                    sess,
                                    session_manager,
                                    session,
                                    _saveable_no_tool_response,
                                    _turn_steps.with_steps(session, _metrics_to_save),
                                    web_sources=web_sources,
                                    used_memories=ctx.used_memories,
                                    incognito=incognito,
                                    executed_spans=_partial_turn.spans_for(_saveable_no_tool_response),
                                )
                                _terminal_saved = True
                                _no_tool_post = (_saveable_no_tool_response, _metrics_to_save)
                                if _saved_id:
                                    yield format_sse(_render_state.message_saved(_saved_id, _turn_steps.saved_event(session)))
                            yield format_sse(_metrics_event)
                    except json.JSONDecodeError:
                        yield chunk
                elif chunk.startswith("event: "):
                    yield chunk
                elif chunk == "data: [DONE]\n\n":
                    _has_tool_events = bool((last_metrics or {}).get("tool_events"))
                    _has_server_check = bool((last_metrics or {}).get("server_check"))
                    _post_args = None
                    if _no_tool_post is not None:
                        _post_args = _no_tool_post
                        _no_tool_post = None
                    elif not _terminal_saved and (full_response or _has_tool_events or _has_server_check):
                        _metrics_to_save = _render_state.metadata(last_metrics)
                        _round_texts = _metrics_to_save.get("round_texts") or []
                        _final_round_text = next(
                            (
                                _visible_response_text_for_save(_item)
                                for _item in reversed(_round_texts)
                                if _visible_response_text_for_save(_item)
                            ),
                            "",
                        )
                        _visible_full_response = _visible_response_text_for_save(full_response)
                        _parts = sum(1 for _item in _round_texts if _visible_response_text_for_save(_item))
                        if (_has_tool_events or _parts > 1) and full_response == _render_state.content:
                            _visible_full_response = (
                                _visible_response_text_for_save(_render_state.round_text())
                                or _visible_full_response
                            )
                        _response_to_save = (
                            _visible_full_response
                            or _final_round_text
                            or ("" if _has_server_check else "Done.")
                        )
                        if _response_to_save and _round_texts:
                            for _idx in range(len(_round_texts) - 1, -1, -1):
                                if _visible_response_text_for_save(_round_texts[_idx]):
                                    _round_texts[_idx] = _response_to_save
                                    _metrics_to_save["round_texts"] = _round_texts
                                    break
                        _render_state.thinking_metadata(_metrics_to_save)
                        _saved_id = save_assistant_response(
                            sess, session_manager, session, _response_to_save,
                            _turn_steps.with_steps(session, _metrics_to_save),
                            web_sources=web_sources,
                            used_memories=ctx.used_memories,
                            incognito=incognito,
                            executed_spans=_partial_turn.spans_for(_response_to_save),
                        )
                        _terminal_saved = True
                        if _saved_id:
                            yield format_sse(_render_state.message_saved(_saved_id, _turn_steps.saved_event(session)))
                        _post_args = (_response_to_save, _metrics_to_save)
                    if _post_args is not None:
                        run_post_response_tasks(
                            sess, session_manager, session, message, _post_args[0],
                            _post_args[1], ctx.uprefs, memory_manager, memory_vector, webhook_manager,
                            incognito=incognito,
                            agent_rounds=_agent_rounds,
                            agent_tool_calls=_agent_tool_calls,
                            skills_manager=skills_manager,
                            owner=_user,
                            turn_id=getattr(_request_authority, "request_id", None),
                            extract_skills=(
                                user_requested_agent
                                and not tool_approval_continuation
                            ),
                            allow_background_extraction=_post_response_extraction_allowed(
                                tools_blocked=tool_policy.block_all_tool_calls,
                                tool_approval_continuation=tool_approval_continuation,
                                client_runtime_context=client_runtime_context,
                            ),
                        )
                    _stream_set(session, status="done")
                    yield chunk
        except (asyncio.CancelledError, GeneratorExit):
            # disconnect: own try so save error can't mask CancelledError
            try:
                if not incognito and not _terminal_saved:
                    logger.info("Client disconnected mid-stream for session %s, saving partial response (%d chars, %d tools)", session, len(full_response), len(_partial_turn.tool_events))
                    save_stopped_response(
                        sess, session_manager, session,
                        stopped_content(_partial_turn, full_response),
                        _turn_steps.with_steps(session, _render_state.thinking_metadata(stopped_metadata(_partial_turn, {
                            "model": _actual_model or _answered_by or _requested_model,
                            "requested_model": _requested_model,
                            "endpoint_id": _agent_actual_endpoint_id,
                            "endpoint_label": _agent_actual_endpoint_label,
                            "requested_endpoint_id": _agent_requested_route.get("endpoint_id"),
                            "requested_endpoint_label": _agent_requested_route.get("endpoint_label"),
                            "round_models": [
                                _agent_round_models.get(i, _actual_model or _requested_model)
                                for i in range(1, max(_agent_round_models, default=1) + 1)
                            ],
                            "round_endpoint_ids": [
                                _agent_round_endpoint_ids.get(i)
                                for i in range(1, max(_agent_round_models, default=1) + 1)
                            ],
                            "round_endpoint_labels": [
                                _agent_round_endpoint_labels.get(i)
                                for i in range(1, max(_agent_round_models, default=1) + 1)
                            ],
                        }, thinking=_render_state.thinking()))),
                        executed_spans=_partial_turn.spans_for(
                            stopped_content(_partial_turn, full_response)),
                    )
                    if user_requested_agent and agent_runs.is_active(session):
                        from src.chat.request import queue_skill_review_signal
                        queue_skill_review_signal(sess, session, _user, "stop",
                                                  turn_id=_request_authority.request_id,
                                                  skills_manager=skills_manager, uprefs=ctx.uprefs)
            except Exception:
                logger.exception("Failed to save partial response on disconnect (session %s)", session)
            raise
        finally:
            _active_streams.pop(session, None)
