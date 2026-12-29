"""Chat routes: /api/chat, /api/chat_stream, resume/stop/finish/status, inject_context, rewrite.

Turn code lives in src/chat/turn/ (prepare.py builds the turn, relay.py streams it); this module
re-exports those names and forwards patches to them (core/split_module.py).
"""
from core import private_chats
from core.off_loop import off_loop
import asyncio
import json
from core.sse import format_sse
from src.constants import NINFER_WIRE_KEY
import os
import re
import time
import logging
import re as _re
from urllib.parse import urlparse
from datetime import datetime
from typing import Dict, Any, AsyncGenerator, List, Optional
from fastapi import APIRouter, Request, HTTPException, Form, Depends
from src.data.maintenance import refuse_writes_during
from fastapi.responses import Response, StreamingResponse
from pydantic import ValidationError
from core.models import ChatMessage
from src.chat.request_models import ChatRequest
from src.models.llm_core import (
    explicit_temperature, _normalize_http_status, stream_error_user_reason, provider_failure_message,
    llm_call_async_with_route_fallback, stream_llm, stream_llm_with_fallback,
)
from src.agent.loop import stream_agent_loop
from src.agent import runs as agent_runs
from src.chat import received
from src.models.context import estimate_tokens
from src.agent.context.compactor import (
    apply_compaction_state, compacted_event, maybe_compact, trim_for_context,
)
from src.chat.helpers import coerce_message_and_session
from src.models.endpoints import build_chat_url, session_uses_endpoint
from src.models.foreground_routing import (
    build_foreground_model_candidates, build_foreground_route_descriptors, resolve_foreground_model_policy,
)
from src.trust.prompt_security import untrusted_context_message
from core.exceptions import SessionNotFoundError
from core.deps import (
    effective_user, get_current_user, is_delegated_credential, require_api_token_scope,
    require_chat_api_token_scope,
)
from src.chat.routes.sessions import verify_session_owner
from src.documents.routes.helpers import _owner_session_filter
from core.database import SessionLocal, get_session_mode, set_session_mode
from core.database import Session as DBSession, ChatMessage as DBChatMessage
from core.database import Document as DBDocument, ModelEndpoint
from core.log_safety import redact_url
from core.request_body import json_object
from src.research.routes import _resolve_research_endpoint
from src.models.routes.models import _visible_models
from src.chat.request import (
    resolve_session_auth, build_chat_context, save_assistant_response, run_post_response_tasks,
    accumulate_token_usage, clean_thinking_for_save, clean_repeated_assistant_content, save_stopped_response,
    _allowed_models_for_request, _enforce_chat_privileges,
)
from src.models.image_model_ids import looks_like_image_generation_model
from src.trust.policy import (
    WEB_TOOL_NAMES, build_effective_tool_policy, is_web_search_explicitly_denied, web_search_enabled_for_turn,
)
from src.tools.approvals import tool_approval_store
from src.trust.approvals.scopes import stamp_chat_session_grant
from src.trust.security import delegated_credential_blocked_tools
from src.workspace.paths import backend_workspace_path
from src.tools.client_contract import TUI_CLIENT_TOOL_NAMES
from src.tools.execution import AgentExecutionBridge, bind_execution_bridge
from src.tools.runtime.authority import is_internal_tool_request, request_authority_for_http
from src.tools.turn_contract import FAMILY_TOOLS, bind_turn_contract
from src.agent.stopped_turn import PartialTurn, stopped_content, stopped_metadata
from src.settings.read import setting
from src.constants import (  # noqa: E402
    ATTACHMENT_URI_PREFIX,
    EXECUTION_TOKEN_HEADER,
    LEGACY_EXECUTION_TOKEN_HEADER,
    SURFACE_ANDROID,
    SURFACE_NATIVE,
    SURFACE_TUI,
)
from src.chat.turn.helpers import (
    _AgentRenderState, _INVISIBLE_RESPONSE_CHARS, _TUI_AGENT_ROUND_CAP,
    _TUI_HOST_BACKEND_EXEC_TOOLS, _active_streams, _annotate_chat_cost,
    _append_internal_chat_context, _candidate_index, _card_resume_skipped_stream,
    _chat_candidate_request_factory, _effective_agent_rounds,
    _effective_native_output_tokens, _ensure_current_request_is_latest_user,
    _last_user_plain_text, _mark_tool_approval_resolved, _message_plain_text,
    _post_response_extraction_allowed, _reject_delegated_tool_approval, _request_privileges,
    _resume_after_param, _review_chat, _should_detach_chat_stream, _stream_failure_status,
    _stream_set, _tool_approval_resolution_stream, _visible_response_text_for_save, logger,
)
from src.chat.turn.runtime_context import (
    _agent_turn_cwd, _client_runtime_context_cwd, _client_runtime_context_system_message,
    _external_execution_bridge, _native_context_has_workspace_inputs,
    _parse_client_runtime_context, _parse_client_tools,
    _parse_legacy_client_runtime_context, _stream_agent_with_execution_bridge,
)
from src.chat.turn.session_route import (
    _clear_orphaned_session_endpoint, _endpoint_cache_contains_model,
    _first_image_attachment, _is_image_generation_session,
    _reconcile_selected_route_from_request, _recover_empty_session_model,
    _resolve_persisted_session_workspace, _resolve_prompt_thinking_mode,
    _resolve_request_workspace, _set_user_time_from_request, _ts_or_zero,
)
from core.split_module import install_split_facade
from src.chat.turn.prepare import build_chat_stream


def setup_chat_routes(
    session_manager,
    chat_handler,
    chat_processor,
    memory_manager,
    research_handler,
    upload_handler,
    memory_vector=None,
    webhook_manager=None,
    skills_manager=None,
) -> APIRouter:
    router = APIRouter(
        tags=["chat"],
        dependencies=[Depends(require_chat_api_token_scope)],
    )

    async def _require_open_project_chat(request: Request, session_id: str) -> None:
        from src.projects import store as _projects
        try:
            await asyncio.to_thread(_projects.require_open_chat, session_id, effective_user(request) or "")
        except _projects.ProjectError as exc:
            raise HTTPException(exc.status, str(exc))

    @router.post("/api/chat", response_model=Dict[str, Any], dependencies=[Depends(refuse_writes_during)])
    async def chat_endpoint(request: Request, chat_request: ChatRequest) -> Dict[str, Any]:
        require_api_token_scope(request, "chat")
        _set_user_time_from_request(request)

        message = chat_request.message
        session = chat_request.session
        att_ids = chat_request.attachments or []
        use_web = chat_request.use_web
        use_research = chat_request.use_research
        time_filter = chat_request.time_filter
        preset_id = chat_request.preset_id
        thinking_mode = None

        verify_session_owner(request, session)
        await _require_open_project_chat(request, session)
        private = private_chats.has(session)
        if private:
            private_chats.hide_log_text()
        if use_web is None:
            if is_internal_tool_request(request):
                use_web = False
            else:
                from src.trust.policy import web_toggle_setting
                use_web = await asyncio.to_thread(web_toggle_setting, effective_user(request), "chat")

        try:
            sess = session_manager.get_session(session)
        except KeyError:
            raise HTTPException(404, f"Session '{session}' not found")
        owner = effective_user(request)
        _reconcile_selected_route_from_request(request, sess, session, {
            "selected_model": sess.model,
            "selected_endpoint_id": chat_request.selected_endpoint_id,
        }, owner=owner)
        if _clear_orphaned_session_endpoint(sess, owner=owner):
            raise HTTPException(400, "Selected model endpoint was removed. Pick another model in Settings.")

        _recover_empty_session_model(sess, session, owner=owner)
        if not getattr(sess, "model", "").strip():
            raise HTTPException(
                400,
                "No model selected for this chat. Open the model picker and choose one before sending.",
            )
        if not (getattr(sess, "endpoint_url", "") or "").strip():
            raise HTTPException(400, "Selected model endpoint is not configured")
        from src.models.reasoning_effort import resolve_chat_thinking
        thinking_mode, reasoning_effort = resolve_chat_thinking(
            sess.model, getattr(sess, "thinking_mode", ""), getattr(sess, "endpoint_url", None),
            getattr(sess, "endpoint_id", None),
            request_effort=getattr(chat_request, "reasoning_effort", None))

        resolve_session_auth(sess, session, owner=owner)

        _enforce_chat_privileges(request, sess)

        tool_policy = build_effective_tool_policy()
        allow_tool_preprocessing = not tool_policy.block_all_tool_calls

        foreground_policy = resolve_foreground_model_policy(
            owner=owner,
            allowed_models=_allowed_models_for_request(request),
        )

        ctx = await build_chat_context(
            sess, request, chat_handler, chat_processor,
            message=message,
            session_id=session,
            preset_id=preset_id,
            att_ids=att_ids,
            use_web=use_web,
            time_filter=time_filter,
            webhook_manager=webhook_manager,
            allow_tool_preprocessing=allow_tool_preprocessing,
            defer_context_shaping=foreground_policy.enabled,
            persist_user_message=not is_internal_tool_request(request),
            incognito=private,
        )
        if is_internal_tool_request(request):
            _append_internal_chat_context(ctx, message)

        research_blocked_by_policy = (
            tool_policy.blocks("trigger_research")
            or tool_policy.blocks("manage_research")
            or not web_search_enabled_for_turn(None, use_web)
        )
        if use_research and not private and not research_blocked_by_policy:
            try:
                _r_ep, _r_model, _r_headers = _resolve_research_endpoint(sess)
                research_ctx = await research_handler.call_research_service(
                    message, _r_ep, _r_model, llm_headers=_r_headers
                )
                research_message = untrusted_context_message("research context", research_ctx)
                ctx.messages.insert(len(ctx.preface), research_message)
                if foreground_policy.enabled:
                    getattr(ctx, "route_messages", ctx.messages).insert(
                        len(ctx.preface),
                        research_message,
                    )
            except Exception as e:
                logger.error(f"Research failed: {e}")

        foreground_candidates = build_foreground_model_candidates(
            sess.endpoint_url,
            sess.model,
            sess.headers,
            owner=owner,
            policy=foreground_policy,
        )
        route_descriptors = build_foreground_route_descriptors(
            sess.endpoint_url,
            sess.model,
            sess.headers,
            owner=owner,
            policy=foreground_policy,
            selected_endpoint_id=chat_request.selected_endpoint_id or getattr(sess, "endpoint_id", None),
        )
        candidate_request_factory = None
        selected_context_length = getattr(ctx, "context_length", 0)
        candidate_request_state = {
            "context_lengths": {0: selected_context_length},
            "requests": {0: ctx.messages},
            "trim_stats": {},
        }
        request_messages = ctx.messages
        if foreground_policy.enabled:
            request_messages = getattr(ctx, "route_messages", ctx.messages)
            candidate_request_factory, candidate_request_state = _chat_candidate_request_factory(
                request_messages,
                selected_context_length,
                session=sess,
                owner=owner,
            )
        requested_model = sess.model
        reply, actual_candidate, actual_model = await llm_call_async_with_route_fallback(
            foreground_candidates,
            request_messages,
            fallback_statuses=foreground_policy.eligible_statuses,
            candidate_request_factory=candidate_request_factory,
            temperature=explicit_temperature(getattr(sess, "temperature_override", None)),
            max_tokens=0,
            prompt_type=preset_id,
            session_id=session,
            thinking_mode=thinking_mode,
            reasoning_effort=reasoning_effort,
        )
        actual_index = _candidate_index(foreground_candidates, actual_candidate)
        apply_compaction_state(
            sess,
            candidate_request_state.get("compactions", {}).get(actual_index),
        )
        requested_route = route_descriptors[0]
        actual_route = route_descriptors[actual_index]
        actual_trim = candidate_request_state.get("trim_stats", {}).get(actual_index, {})
        _clean_reply, _clean_md = clean_thinking_for_save(
            reply,
            {
                "model": actual_model,
                "requested_model": requested_model,
                "endpoint_id": actual_route.get("endpoint_id"),
                "endpoint_label": actual_route.get("endpoint_label"),
                "requested_endpoint_id": requested_route.get("endpoint_id"),
                "requested_endpoint_label": requested_route.get("endpoint_label"),
                "context_length": candidate_request_state["context_lengths"].get(
                    actual_index,
                    selected_context_length,
                ),
                "context_trimmed": bool(
                    actual_trim
                    and (
                        actual_trim.get("messages_after") < actual_trim.get("messages_before")
                        or actual_trim.get("tokens_after") < actual_trim.get("tokens_before")
                    )
                ),
            },
        )
        sess.add_message(ChatMessage("assistant", _clean_reply, metadata=_clean_md))

        from core.database import update_session_last_accessed
        update_session_last_accessed(session)
        session_manager.save_sessions()

        run_post_response_tasks(
            sess, session_manager, session, message, reply, None,
            ctx.uprefs, memory_manager, memory_vector, webhook_manager,
            owner=ctx.user,
            allow_background_extraction=not tool_policy.block_all_tool_calls,
            incognito=private,
        )

        return {
            "response": reply,
            "requested_model": requested_model,
            "model": actual_model,
            "requested_endpoint_id": requested_route.get("endpoint_id"),
            "requested_endpoint_label": requested_route.get("endpoint_label"),
            "endpoint_id": actual_route.get("endpoint_id"),
            "endpoint_label": actual_route.get("endpoint_label"),
        }

    def _session_or_none(session_id: str) -> Any:
        try:
            return session_manager.get_session(session_id)
        except (KeyError, SessionNotFoundError):
            return None

    @router.post("/api/chat_stream", dependencies=[Depends(refuse_writes_during)])
    async def chat_stream(request: Request) -> StreamingResponse:
        prep: list = []
        resp = None
        try:
            resp = await _chat_stream(request, prep)
            return resp
        finally:
            _taken = getattr(request.state, "outis_client_message", None)
            if _taken:
                _state = received.settle(*_taken, _session_or_none(_taken[0]))
                if resp is not None:
                    resp.headers[received.HEADER] = _state or "none"
            for sid in prep:
                agent_runs.end_preparing(sid)
            _switch = getattr(request.state, "outis_image_switch", None)
            if _switch is not None and not getattr(_switch[0], "handed", False):
                from src.models import image_guard as _image_guard
                _image_guard.leave(*_switch)

    _chat_stream = build_chat_stream(
        session_manager=session_manager,
        chat_handler=chat_handler,
        chat_processor=chat_processor,
        memory_manager=memory_manager,
        research_handler=research_handler,
        memory_vector=memory_vector,
        webhook_manager=webhook_manager,
        skills_manager=skills_manager,
    )

    @router.get("/api/chat/received/{session_id}")
    async def chat_received(request: Request, session_id: str, id: str = "") -> Dict[str, Any]:
        """Did the message with this client id reach the chat?"""
        verify_session_owner(request, session_id)
        state = received.state(session_id, received.clean_id(id), _session_or_none(session_id))
        return {"received": state == received.STORED, "preparing": state == received.PREPARING}

    @router.get("/api/chat/resume/{session_id}")
    async def chat_resume(request: Request, session_id: str) -> Response:
        verify_session_owner(request, session_id)
        _after = _resume_after_param(request)
        if _after is None:
            _active_run = agent_runs.get_active_run(session_id)
        else:
            _active_run = agent_runs.get_run(session_id)
            _wanted_run = str(request.query_params.get("run_id") or "").strip()
            if _active_run is not None and _wanted_run and _wanted_run != _active_run.run_id:
                _after = 0
        if _active_run is None:
            if request.query_params.get("idle") == "204":  # the web asks on every chat it opens
                return Response(status_code=204)
            raise HTTPException(404, "No active run for this session")
        return StreamingResponse(
            agent_runs.subscribe(session_id, _active_run, after=_after, ids=True),
            media_type="text/event-stream",
            headers={
                "X-Outis-Run-Id": _active_run.run_id,
                "X-Outis-Run-Elapsed": f"{agent_runs.elapsed(_active_run) or 0:.1f}",
                "X-Outis-Run-Status": _active_run.status,
                "X-Outis-Run-Last-Seq": str(agent_runs.last_seq(_active_run)),
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    @router.post("/api/chat/stop/{session_id}")
    async def chat_stop(request: Request, session_id: str) -> Dict[str, Any]:
        verify_session_owner(request, session_id)
        _expected_run_id = request.headers.get("X-Outis-Run-Id")
        stopped = agent_runs.stop(session_id, _expected_run_id)
        saved = False
        if stopped:
            from src.constants import CHAT_STOP_SAVE_WAIT_SECONDS
            saved = await agent_runs.wait_settled(session_id, _expected_run_id, CHAT_STOP_SAVE_WAIT_SECONDS)
        return {"stopped": stopped, "saved": saved}

    @router.post("/api/chat/finish/{session_id}")
    async def chat_finish(request: Request, session_id: str) -> Dict[str, Any]:
        """End editor run, keeping completed tools and review cards."""
        verify_session_owner(request, session_id)
        expected_run_id = request.headers.get("X-Outis-Run-Id")
        accepted = agent_runs.request_finish(session_id, expected_run_id)
        return {"accepted": accepted}

    @router.post("/api/chat/run_anyway/{session_id}")
    async def chat_run_anyway(request: Request, session_id: str) -> Dict[str, Any]:
        """Send a request waiting for another chat's model cache now (src/models/kv_admission.py)."""
        verify_session_owner(request, session_id)
        from src.models import kv_admission
        return {"released": kv_admission.run_anyway(session_id)}

    @router.get("/api/chat/stream_status/{session_id}")
    @off_loop
    async def chat_stream_status(request: Request, session_id: str) -> Dict[str, Any]:
        verify_session_owner(request, session_id)
        _history = None
        rec = _active_streams.get(session_id)
        if rec is None:
            if agent_runs.is_active(session_id):
                out = {"status": "streaming", "detached": True, "run_id": agent_runs.get_run_id(session_id),
                       "elapsed": round(agent_runs.elapsed(session_id) or 0.0, 1)}
            elif agent_runs.is_preparing(session_id):
                out = {"status": "streaming", "preparing": True}
            else:
                try:
                    _history = session_manager.get_session(session_id).history
                except Exception:
                    _history = None
                from src.agent import turn_status as _turn_status
                out = _turn_status.idle_status(session_id, _history)
        else:
            out = dict(rec)
        try:
            from core import hooks as _hooks
            from core.deps import effective_user as _effective_user
            try:
                _owner = _effective_user(request) or ""
            except AttributeError:
                _owner = ""
            for _rec in _hooks.run("status.chat_turn", session_id, _owner, history=_history):
                out["record"] = _rec
        except Exception:
            logger.debug("turn record not built for %s", session_id, exc_info=True)
        return out

    # POST /api/inject_context
    @router.post("/api/inject_context/{session_id}")
    async def inject_context(request: Request, session_id: str, context: str = Form(...)) -> Dict[str, str]:
        verify_session_owner(request, session_id)
        await _require_open_project_chat(request, session_id)
        try:
            sess = session_manager.get_session(session_id)
            msg = untrusted_context_message("injected research context", f"Research Context: {context}")
            sess.add_message(ChatMessage(msg["role"], msg["content"], metadata=msg.get("metadata")))
            session_manager.save_sessions()
            return {"status": "context_injected"}
        except KeyError:
            raise HTTPException(404, "Session not found")

    @router.post("/api/rewrite")
    async def rewrite_message(request: Request) -> StreamingResponse:
        """Rewrite last AI message per instruction; no agent loop or tools."""
        body = await json_object(request)

        session_id = body.get("session_id")
        original_text = body.get("original_text", "")
        instruction = body.get("instruction", "")

        if not session_id or not original_text or not instruction:
            raise HTTPException(400, "session_id, original_text, and instruction are required")

        verify_session_owner(request, session_id)

        try:
            sess = session_manager.get_session(session_id)
        except (KeyError, SessionNotFoundError):
            raise HTTPException(404, "Session not found")

        messages = [
            {"role": "system", "content": (
                "You are rewriting a previous response. Follow the instruction exactly. "
                "Output ONLY the rewritten text — no preamble, no explanation, no meta-commentary. "
                "Preserve any formatting (markdown, code blocks, lists) from the original."
            )},
            {"role": "user", "content": (
                f"Here is the original response:\n\n{original_text}\n\n"
                f"Instruction: {instruction}"
            )},
        ]

        async def stream_rewrite() -> AsyncGenerator[str, None]:
            full_response = ""
            try:
                async for chunk in stream_llm(
                    sess.endpoint_url,
                    sess.model,
                    messages,
                    headers=sess.headers,
                    temperature=0.7,
                    max_tokens=0,
                    tools=None,
                ):
                    if chunk.startswith("data: ") and not chunk.startswith("data: [DONE]"):
                        try:
                            data = json.loads(chunk[6:])
                            if "delta" in data:
                                if not data.get("thinking"):
                                    full_response += data["delta"]
                                yield chunk
                        except json.JSONDecodeError:
                            yield chunk
                    elif chunk.startswith("event: "):
                        yield chunk
                    elif chunk == "data: [DONE]\n\n":
                        from src.research.utils import strip_thinking
                        full_response = strip_thinking(full_response).strip() or full_response
                        if full_response:
                            for msg in reversed(sess.history):
                                if (isinstance(msg, ChatMessage) and msg.role == 'assistant') or \
                                   (isinstance(msg, dict) and msg.get('role') == 'assistant'):
                                    if isinstance(msg, ChatMessage):
                                        msg.content = full_response
                                    else:
                                        msg['content'] = full_response
                                    break
                            with SessionLocal() as db:
                                try:
                                    db_msg = (
                                        db.query(DBChatMessage)
                                        .filter(DBChatMessage.session_id == session_id, DBChatMessage.role == 'assistant')
                                        .order_by(DBChatMessage.timestamp.desc())
                                        .first()
                                    )
                                    if db_msg:
                                        db_msg.content = full_response
                                        db.commit()
                                except Exception as e:
                                    logger.warning("Failed to update rewritten message in DB: %s", e)
                                    db.rollback()
                            session_manager.save_sessions()
                        yield chunk
            except Exception as e:
                logger.error("Rewrite stream error: %s", e)
                yield format_sse({"error": str(e), "status": 500}, event="error")

        return StreamingResponse(stream_rewrite(), media_type="text/event-stream")

    return router


install_split_facade(__name__, "src.chat.turn.helpers", "src.chat.turn.runtime_context", "src.chat.turn.session_route", "src.chat.turn.prepare", "src.chat.turn.relay")
