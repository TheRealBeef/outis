"""Chat turn preparation: request parsing, session/route/tool resolution, then relay and detach."""
import asyncio
import functools
import json
from core.database import Document as DBDocument, SessionLocal, set_session_mode
from core.deps import (
    effective_user, get_current_user, is_delegated_credential, require_api_token_scope,
)
from core.exceptions import SessionNotFoundError
from fastapi import HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import ValidationError
from src.agent import runs as agent_runs
from src.chat.helpers import coerce_message_and_session
from src.chat.request import (
    _allowed_models_for_request, _enforce_chat_privileges, build_chat_context,
    resolve_session_auth,
)
from src.chat.routes.sessions import verify_session_owner
from src.constants import ATTACHMENT_URI_PREFIX, ISSUE_TOOLS, SURFACE_NATIVE, SURFACE_TUI
from src.documents.routes.helpers import _owner_session_filter
from src.models.foreground_routing import resolve_foreground_model_policy
from src.tools.approvals import tool_approval_store
from src.tools.runtime.authority import is_internal_tool_request, request_authority_for_http
from src.tools.turn_contract import FAMILY_TOOLS
from src.trust.policy import (
    WEB_OFF_TOOLS, build_effective_tool_policy, is_web_search_explicitly_denied,
    web_search_enabled_for_turn,
)
from src.trust.security import delegated_credential_blocked_tools
from typing import AsyncGenerator
from src.chat.turn.relay import stream_with_save as _stream_with_save
from src.chat.turn.helpers import (
    _TUI_HOST_BACKEND_EXEC_TOOLS, _active_streams, _append_internal_chat_context,
    _card_resume_skipped_stream, _mark_tool_approval_resolved,
    _reject_delegated_tool_approval, _request_privileges, _review_chat,
    _should_detach_chat_stream, _tool_approval_resolution_stream, logger,
)
from src.chat.turn.runtime_context import (
    _client_runtime_context_system_message, _native_context_has_workspace_inputs,
    _parse_client_runtime_context,
)
from src.chat.turn.session_route import (
    _clear_orphaned_session_endpoint, _is_image_generation_session,
    _reconcile_selected_route_from_request, _recover_empty_session_model,
    _resolve_persisted_session_workspace, _resolve_request_workspace,
    _set_user_time_from_request,
)


def build_chat_stream(
    *,
    session_manager,
    chat_handler,
    chat_processor,
    memory_manager,
    research_handler,
    memory_vector,
    webhook_manager,
    skills_manager,
):
    """POST /api/chat_stream handler bound to setup_chat_routes' managers."""
    async def _chat_stream(request: Request, _prep: list) -> StreamingResponse:
        require_api_token_scope(request, "chat")
        body = None
        try:
            if request.headers.get("content-type", "").startswith("application/json"):
                try:
                    body = await request.json()
                except json.JSONDecodeError as e:
                    raise HTTPException(400, f"Invalid JSON: {e}")
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(400, f"Request parsing error: {e}")

        _set_user_time_from_request(request)

        form_data = await request.form()
        message = form_data.get("message")
        if isinstance(message, str):
            message = message.replace("\r\n", "\n")
        session = form_data.get("session")
        attachments = form_data.get("attachments")
        use_web = form_data.get("use_web")
        use_research = form_data.get("use_research")
        time_filter = form_data.get("time_filter")
        preset_id = form_data.get("preset_id")
        selected_endpoint_id = str(
            form_data.get("selected_endpoint_id")
            or (body or {}).get("selected_endpoint_id")
            or ""
        ).strip()
        allow_bash = form_data.get("allow_bash") or (body or {}).get("allow_bash")
        allow_web_search = form_data.get("allow_web_search") or (body or {}).get("allow_web_search")
        search_context = form_data.get("search_context")
        thinking_mode = str(form_data.get("thinking_mode") or "").strip().lower()
        thinking_mode = thinking_mode if thinking_mode in {"on", "off"} else None
        raw_effort = str(form_data.get("reasoning_effort") or (body or {}).get("reasoning_effort") or "").strip().lower()
        reasoning_effort = raw_effort if raw_effort else None
        temperature_override = None
        raw_temperature = form_data.get("temperature")
        if raw_temperature not in (None, ""):
            try:
                temperature_override = min(2.0, max(0.0, float(raw_temperature)))
            except (TypeError, ValueError):
                raise HTTPException(400, "temperature must be a number between 0 and 2")
        incognito = str(form_data.get("incognito", "")).lower() == "true"
        from src.plans import state as _plan_state_store
        _form_plan_state, _form_approval = _plan_state_store.parse(
            form_data.get("plan_state") or (body or {}).get("plan_state"))
        plan_state = _form_plan_state or "auto"
        plan_mode = plan_state == "plan"
        chat_mode = str(form_data.get("mode", "")).lower()
        client_runtime_context = None
        raw_client_runtime_context = (
            form_data.get("client_runtime_context")
            or (body or {}).get("client_runtime_context")
        )
        if raw_client_runtime_context:
            try:
                parsed_client_runtime_context = (
                    json.loads(raw_client_runtime_context)
                    if isinstance(raw_client_runtime_context, str)
                    else raw_client_runtime_context
                )
                if isinstance(parsed_client_runtime_context, dict):
                    client_runtime_context = _parse_client_runtime_context(parsed_client_runtime_context)
            except Exception:
                client_runtime_context = {}
        tool_approval_id = (
            form_data.get("tool_approval_id")
            or (body or {}).get("tool_approval_id")
        )
        tool_approval_decision = (
            form_data.get("tool_approval_decision")
            or (body or {}).get("tool_approval_decision")
        )
        resume_kind = str(form_data.get("resume_kind") or (body or {}).get("resume_kind") or "").strip()
        resume_id = str(form_data.get("resume_id") or (body or {}).get("resume_id") or "").strip()
        _plan_owner = effective_user(request)
        # Before anything is written: a repeat changes nothing
        from src.chat import received as _received
        _client_message_id = "" if tool_approval_id or is_internal_tool_request(request) else _received.clean_id(
            form_data.get(_received.META_KEY) or (body or {}).get(_received.META_KEY))
        _message_chat = str(session or (body or {}).get("session") or "")
        if _client_message_id and _message_chat:
            verify_session_owner(request, _message_chat)
            try:
                _known = session_manager.get_session(_message_chat)
            except (KeyError, SessionNotFoundError):
                _known = None
            _taken = _received.take(_message_chat, _client_message_id, _known)
            if _taken == _received.STORED:
                raise HTTPException(409, {"code": "already_received", "message": "This message is already in the chat."})
            if _taken == _received.PREPARING:
                raise HTTPException(409, {"code": "being_prepared", "message": "This message is already on its way."})
            request.state.outis_client_message = (_message_chat, _client_message_id)
        if (resume_kind and resume_kind != "queue") or tool_approval_id:
            plan_state = await asyncio.to_thread(_plan_state_store.for_resume, session, _plan_owner)
        elif _form_plan_state is None:
            plan_state = await asyncio.to_thread(_plan_state_store.get, session, _plan_owner)
        elif resume_kind == "queue" and (_held_type := await asyncio.to_thread(
                _plan_state_store.reads_only, session, _plan_owner)):
            plan_state = _held_type  # Ask / Plan picked after the message was queued
        elif not is_internal_tool_request(request) and not is_delegated_credential(request):
            plan_state = await asyncio.to_thread(_plan_state_store.set, session, _form_plan_state, _plan_owner,
                                                 approval=_form_approval) or plan_state
        elif (await asyncio.to_thread(_plan_state_store.view, session, _plan_owner))["running"]:
            plan_state = "goal"
        if str(use_research).lower() == "true" and plan_state in ("auto", "research"):
            plan_state = "research"
        if plan_state == "plan" and str(form_data.get("plan_cards") or "").lower() == "off":
            plan_state = "auto"
        _plan_user_turn = not ((resume_kind and resume_kind != "queue") or tool_approval_id)
        plan_mode = await asyncio.to_thread(functools.partial(
            _plan_state_store.plan_mode, plan_state, session_id=session, owner=_plan_owner))
        card_resume_state = None
        card_sibling_state = None
        continuation_state = None
        queued_state = None
        tool_approval_reason = str(form_data.get("tool_approval_reason")
                                   or (body or {}).get("tool_approval_reason") or "")
        exact_tool_approval = None
        pending_tool_approval = None
        retired_tool_approval_taint = False
        external_untrusted_context_seen = False
        tool_approval_continuation = False
        _sealed_toggles = None
        workspace, workspace_rejected = _resolve_request_workspace(
            request, form_data.get("workspace") or form_data.get("cwd")
        )
        _project_ws = None
        from src.agent.personas import registry as _personas
        _turn_persona = None
        if _personas.is_persona_id(preset_id):
            from src.agent.personas.handoff import turn_persona as _resolve_turn_persona
            preset_id, _persona_overrode = await asyncio.to_thread(
                _resolve_turn_persona, getattr(chat_handler, "preset_manager", None),
                effective_user(request), session, preset_id)
            _turn_persona = _personas.resolve(preset_id, getattr(chat_handler, "preset_manager", None))
            if _persona_overrode or chat_mode not in ("chat", "agent"):
                chat_mode = _turn_persona.get("mode") or "agent"
            if _turn_persona.get("plan_locked") and plan_state not in ("ask", "goal"):
                plan_mode, plan_state = True, "plan"
        if plan_mode:
            chat_mode = "agent"
        from src.settings import wizards as _wizards
        _wizard_tools = _wizards.tools_for(effective_user(request), session)
        _wizard_active = bool(_wizard_tools)
        _wizard_read_tools = _wizards.read_tools_for(effective_user(request), session)
        if _wizard_active:
            chat_mode = "agent"
        _adjust_automation = None
        if not plan_mode and not is_internal_tool_request(request):
            from src.automations import adjust as _adjust
            _adjust_automation = await asyncio.to_thread(
                _adjust.automation_for_chat, effective_user(request), session)
            if _adjust_automation is not None:
                chat_mode = "agent"
        _question_meta = None
        _question_id = str(form_data.get("question_id") or (body or {}).get("question_id") or "").strip()
        if _question_id and message and not is_internal_tool_request(request):
            from src.questions import store as _questions
            try:
                _qc = await asyncio.to_thread(_questions.answer_in_chat, effective_user(request), _question_id,
                                              session, str(message))
                _question_meta = {"question_id": _question_id, "question_title": _qc["title"]}
                if _questions.chose_act(_qc):
                    _question_meta["question_act"] = True
            except _questions.QuestionError as _qe:
                logger.info("question %s not answered from the chat: %s", _question_id, _qe)
        approved_plan = ""
        plan_outside_notes_msg = None
        if not plan_mode:
            try:
                from src.plans import store as _chat_plans
                _active_plan = _chat_plans.active_plan(effective_user(request), session)
                if _active_plan:
                    approved_plan = _chat_plans.plan_text(_active_plan)
                    plan_outside_notes_msg = _chat_plans.outside_notes_message(_active_plan)
                    _chat_plans.mark_seen(effective_user(request), _active_plan["id"])
                    if _active_plan.get("untrusted"):
                        external_untrusted_context_seen = True
            except Exception as _plan_exc:
                logger.warning("Active plan not read: %s", _plan_exc)
        user_requested_agent = (chat_mode == "agent")
        _web_not_said = allow_web_search is None and use_web is None
        if _web_not_said and not is_internal_tool_request(request):
            from src.trust.policy import web_toggle_setting
            allow_web_search = "true" if await asyncio.to_thread(
                web_toggle_setting, effective_user(request), chat_mode) else "false"
        from src.settings.store import get_setting as _get_setting
        if "web_search" in (_get_setting("disabled_tools", []) or []):
            allow_web_search, use_web = "false", None
        _search_enabled = web_search_enabled_for_turn(allow_web_search, use_web)
        # Web family follows Web toggle only, never wording
        auto_escalated = False
        # Native terminal callers: isolated execution contract  declared by runtime context, never wording
        _workspace_agent_intent = _native_context_has_workspace_inputs(client_runtime_context)
        if chat_mode == "chat" and _search_enabled and plan_state != "research":
            chat_mode = "agent"
            auto_escalated = True
            logger.info("chat→agent: search toggle on")
        active_doc_id = form_data.get("active_doc_id", "").strip()
        active_doc_state = form_data.get("active_doc_state", "").strip().casefold()
        logger.info(
            "[doc-inject] chat_mode=%s, active_doc_id=%r, active_doc_state=%r",
            chat_mode, active_doc_id, active_doc_state,
        )

        active_email_uid = form_data.get("active_email_uid", "").strip()
        active_email_folder = form_data.get("active_email_folder", "INBOX").strip() or "INBOX"
        active_email_account = form_data.get("active_email_account", "").strip()
        active_email_ctx: Optional[Dict[str, str]] = None
        if active_email_uid:
            active_email_ctx = {
                "uid": active_email_uid,
                "folder": active_email_folder,
                "account": active_email_account,
            }
            try:
                from src.mail.routes import cached_email_read
                _cached_email = cached_email_read(
                    active_email_account or None, active_email_folder, active_email_uid,
                    owner=get_current_user(request),
                )
                if _cached_email:
                    active_email_ctx["subject"] = str(_cached_email.get("subject") or "")
                    active_email_ctx["from"] = str(
                        _cached_email.get("from_address")
                        or _cached_email.get("from")
                        or _cached_email.get("from_name")
                        or ""
                    )
                    _body_preview = (_cached_email.get("body") or "")[:2000]
                    if _body_preview:
                        active_email_ctx["body_preview"] = _body_preview
            except Exception as _e:
                logger.debug(f"[email-inject] cache enrich skipped: {_e}")
            logger.info(
                "[email-inject] active_email uid=%s folder=%s account=%s subject=%r",
                active_email_uid, active_email_folder, active_email_account or "(default)",
                active_email_ctx.get("subject", ""),
            )

        try:
            _has_atts = (
                bool(body and isinstance(body.get("attachments"), list) and body["attachments"])
                or bool(form_data.get("attachments"))
            )
            message, session = coerce_message_and_session(
                body, message, session, session_manager,
                allow_empty=(_has_atts or bool(tool_approval_id) or bool(resume_kind)),
            )
            verify_session_owner(request, session)
            from core import private_chats
            incognito = await asyncio.to_thread(private_chats.of_turn, session, incognito)
            if incognito:
                private_chats.hide_log_text()
                _no_type = _plan_state_store.private_refusal(plan_state) if _plan_user_turn else ""
                if _no_type:
                    await asyncio.to_thread(_plan_state_store.set, session, "auto", _plan_owner)
                    raise HTTPException(400, _no_type)
            if not tool_approval_id and not is_internal_tool_request(request):
                from core import app_pause as _app_pause
                _paused = _app_pause.blocks(str(session))
                if _paused:
                    raise HTTPException(409, _paused)
            agent_runs.begin_preparing(session)
            _prep.append(session)
            from src.chat import steer as _chat_steer
            _steer_turn = _chat_steer.begin_turn(session)
            sess = session_manager.get_session(session)
            if getattr(sess, "temperature_override", None) is not None:
                temperature_override = float(sess.temperature_override)
            # restore persisted workspace; request value wins
            workspace, workspace_rejected = _resolve_persisted_session_workspace(
                request,
                sess,
                current_workspace=workspace,
                current_rejected=workspace_rejected,
            )
            from src.projects import store as _projects
            _project_ws, _project_status = await asyncio.to_thread(
                _projects.workspace_for_session, session, effective_user(request) or "")
            if _project_status and _project_status != _projects.ACTIVE:
                raise HTTPException(409, _projects.closed_text(_project_status))
            if getattr(sess, "archived", False):
                from src.data import lifecycle as _lifecycle
                await asyncio.to_thread(_lifecycle.restore_for_turn, effective_user(request) or None, session)
            if _project_ws:
                workspace, workspace_rejected = _projects.workspace_root() or _project_ws, ""
            owner = effective_user(request)
            if tool_approval_id:
                _reject_delegated_tool_approval(request)
                from src.tools.runtime.authority import require_user_approval_request
                require_user_approval_request(request)
                from src.agent import subagents as _chat_helpers
                _helper_card = _chat_helpers.helper_for_approval(tool_approval_id)
                if _helper_card is not None and str(_helper_card.get("session_id")) == str(session):
                    _helper_answer = _chat_helpers.answer_approval(
                        _helper_card["id"], str(tool_approval_decision or ""), owner=owner)
                    if _helper_answer.get("error"):
                        raise HTTPException(int(_helper_answer.get("status") or 409), _helper_answer["error"])
                    return StreamingResponse(_tool_approval_resolution_stream(
                        _helper_answer["decision"],
                        {"id": _helper_card["id"], "number": _helper_card.get("number"),
                         "label": _helper_card.get("label")}),
                        media_type="text/event-stream")
                # Never replaces user-started turn; checked before consume.
                from src.agent import wakeups as _wakeups_busy
                if (str(tool_approval_decision or "").strip().lower() != "deny"
                        and agent_runs.is_busy(session, own_preparing=1)
                        and not _wakeups_busy.is_background_run(str(session))):
                    raise HTTPException(409, "A turn is running in this chat; answer the card when it ends.")
                pending_tool_approval = tool_approval_store.peek(tool_approval_id)
                normalized_owner = str(owner or "").strip().casefold()
                if pending_tool_approval is None:
                    from core.exceptions import StaleDecision
                    raise StaleDecision(ref=f"tool_approvals:{tool_approval_id}")
                if (
                    pending_tool_approval is None
                    or pending_tool_approval.owner != normalized_owner
                    or pending_tool_approval.session_id != str(session)
                ):
                    raise HTTPException(
                        409,
                        "This tool approval is invalid, expired, or belongs to another thread.",
                    )
                pending_taint = bool(
                    pending_tool_approval.external_untrusted_context_seen
                )
                external_untrusted_context_seen = (
                    external_untrusted_context_seen or pending_taint
                )
                decision = str(tool_approval_decision or "").strip().lower()
                if decision not in {"approve", "approve_task", "deny"}:
                    raise HTTPException(400, "Invalid tool approval decision.")
                from src.sandbox import outside_run as _outside_run_mod
                _outside_scope = _outside_run_mod.split_run_scope(
                    pending_tool_approval.tool_name, pending_tool_approval.content)[0]
                _outside_chat_scope = None
                if decision in {"approve", "approve_task"} and _outside_scope is not None:
                    decision = "approve_task"
                    if (_outside_run_mod.effective_approval_mode() == _outside_run_mod.APPROVAL_CHAT
                            and _outside_scope in _outside_run_mod.OUTSIDE_SCOPES):
                        _outside_chat_scope = _outside_scope
                exact_tool_approval = tool_approval_store.consume(
                    tool_approval_id,
                    decision=decision,
                    owner=owner,
                    session_id=session,
                )
                tool_approval_continuation = True
                if (
                    decision in {"approve", "approve_task"}
                    and exact_tool_approval is None
                ):
                    raise HTTPException(
                        409,
                        # Explain refused post-restart approval
                        tool_approval_store.refusal_for(
                            tool_approval_id, owner=owner, session_id=session,
                        ) or "This tool approval could not be consumed.",
                    )
                if _outside_chat_scope and exact_tool_approval is not None:
                    try:
                        from src.trust import chat_grants as _chat_grants_outside
                        await asyncio.to_thread(
                            _chat_grants_outside.record_approval, session,
                            _outside_run_mod.chat_key(_outside_chat_scope), ["execute_code"])
                    except Exception:
                        logger.debug("outside chat approval not recorded", exc_info=True)
                try:
                    from src.agent import wakeups as _wakeups_appr
                    _wakeups_appr.trigger(str(session), "approval")
                except Exception:
                    logger.debug("approval wakeup trigger failed", exc_info=True)
                if not _mark_tool_approval_resolved(
                    sess,
                    tool_approval_id,
                    decision,
                ):
                    logger.warning(
                        "Tool approval %s was consumed but its persisted card could not be marked resolved",
                        tool_approval_id,
                    )
                from src.agent.draft_cards import resume as _card_resume
                if decision == "deny" and not incognito:
                    from src.chat.request import queue_skill_review_signal
                    queue_skill_review_signal(
                        sess, session, owner, "deny", skills_manager=skills_manager,
                        turn_id=getattr(pending_tool_approval.request_authority, "request_id", None))
                if decision == "deny":
                    card_resume_state = _card_resume.claim_denial(
                        sess, owner=owner or "", approval_id=str(tool_approval_id),
                        tool=pending_tool_approval.tool_name, tainted=pending_taint,
                        query=pending_tool_approval.continuation_query, session_id=session,
                        reason=tool_approval_reason)
                    if card_resume_state is None:
                        return StreamingResponse(_tool_approval_resolution_stream(decision),
                                                 media_type="text/event-stream")
                else:
                    card_sibling_state = _card_resume.mark_tool_approval_resumed(
                        sess, tool_approval_id, owner=owner or "", session_id=session)
                    if card_sibling_state is not None:
                        external_untrusted_context_seen = (external_untrusted_context_seen
                                                           or card_sibling_state.tainted)
                # approval = sealed continuation, never persisted or shown
                message = pending_tool_approval.continuation_query
                workspace = pending_tool_approval.workspace or None
                workspace_rejected = None
                if pending_tool_approval.document_id:
                    active_doc_id = pending_tool_approval.document_id
                _sealed_toggles = {"allow_bash": allow_bash, "allow_web_search": allow_web_search}
                if pending_tool_approval.tool_name == "bash" and exact_tool_approval is not None:
                    allow_bash = "true"
                if pending_tool_approval.tool_name in WEB_OFF_TOOLS and exact_tool_approval is not None:
                    allow_web_search = "true"
                    _search_enabled = True
                chat_mode = "agent"
            elif resume_kind == "wakeup":
                from src.agent import wakeups as _wakeups
                continuation_state = _wakeups.claim_for_request(
                    request, session_id=str(session), owner=owner, wakeup_id=resume_id)
                if continuation_state is None:
                    raise HTTPException(403, "This continuation is not valid.")
                tool_approval_continuation = True
                external_untrusted_context_seen = external_untrusted_context_seen or continuation_state.tainted
                message = continuation_state.query
                if continuation_state.card:
                    from src.agent.draft_cards import resume as _card_resume
                    card_resume_state = _card_resume.claim_timeout(
                        sess, owner=owner or "", card=continuation_state.card, session_id=session)
                    if card_resume_state is None:
                        return StreamingResponse(_card_resume_skipped_stream(
                            "tool_approval", continuation_state.card.get("approval_id", "")),
                            media_type="text/event-stream")
                    external_untrusted_context_seen = external_untrusted_context_seen or card_resume_state.tainted
                    message = card_resume_state.query or message
                chat_mode = "agent"
                if continuation_state.origin == "verify" and plan_state != "ask":
                    plan_mode = False  # the plan check has its own read-only limits
            elif resume_kind and resume_kind != "queue":
                _reject_delegated_tool_approval(request)
                from src.tools.runtime.authority import require_user_approval_request
                require_user_approval_request(request)
                from src.agent.draft_cards import resume as _card_resume
                card_resume_state = _card_resume.claim(sess, owner=owner or "", kind=resume_kind, ref_id=resume_id,
                                                       session_id=session)
                if card_resume_state is None:
                    return StreamingResponse(_card_resume_skipped_stream(resume_kind, resume_id),
                                             media_type="text/event-stream")
                tool_approval_continuation = True
                external_untrusted_context_seen = external_untrusted_context_seen or card_resume_state.tainted
                message = card_resume_state.query
                chat_mode = "agent"
            else:
                if resume_kind == "queue":
                    # Queued message, one-time ticket only; never replaces a running turn
                    from src.agent import chat_queue as _chat_queue
                    queued_state = _chat_queue.claim_for_request(
                        request, session_id=str(session), owner=owner, item_id=resume_id)
                    if queued_state is None:
                        raise HTTPException(403, "This queued turn is not valid.")
                    if agent_runs.is_busy(session, own_preparing=1):
                        raise HTTPException(409, "The chat is busy; the queued message waits.")
                retired_tool_approval_taint = tool_approval_store.retire_for_session(
                    owner=owner,
                    session_id=session,
                )
                if not is_internal_tool_request(request):
                    try:
                        from src.agent import autonomy as _autonomy_mod, wakeups as _wakeups_mod
                        _autonomy_mod.resume(str(session), owner)
                        _wakeups_mod.on_user_turn(str(session))
                    except Exception:
                        logger.debug("background state not updated for the user turn", exc_info=True)
                if plan_state == "goal" and not incognito:
                    from src.agent import goals as _goals
                    await asyncio.to_thread(_goals.ensure_started, str(session), owner,
                                            message if isinstance(message, str) else "")
                external_untrusted_context_seen = (
                    external_untrusted_context_seen or retired_tool_approval_taint
                )
            _reconcile_selected_route_from_request(request, sess, session, form_data, owner=owner)
            if _clear_orphaned_session_endpoint(sess, owner=owner):
                raise HTTPException(400, "Selected model endpoint was removed. Pick another model in Settings.")
            # never send model="" upstream; use first cached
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
                request_mode=thinking_mode, request_effort=reasoning_effort)
            # Typed path never sets workspace/bash
        except SessionNotFoundError as e:
            raise HTTPException(404, str(e))
        except (ValueError, ValidationError):
            raise HTTPException(400, "Invalid request parameters")

        _enforce_chat_privileges(request, sess)

        resolve_session_auth(sess, session, owner=effective_user(request))

        do_research = plan_state == "research" and not tool_approval_continuation and not incognito \
            and _plan_user_turn

        att_ids = []
        if tool_approval_continuation:
            att_ids = []
        elif body and isinstance(body.get("attachments"), list):
            att_ids = [str(x) for x in body["attachments"]]
        elif attachments:
            try:
                att_ids = [str(x) for x in json.loads(attachments)]
            except Exception as e:
                logger.warning("Failed to parse attachments JSON, ignoring attachments", exc_info=e)
        from src.agent.context.refs import parse_refs
        ctx_refs = [] if tool_approval_continuation else parse_refs(
            (body or {}).get("refs") if body else form_data.get("refs"))
        _original_raw = (body or {}).get("attachments_original") if body else form_data.get("attachments_original")
        try:
            _original_ids = json.loads(_original_raw) if isinstance(_original_raw, str) else (_original_raw or [])
        except ValueError:
            _original_ids = []
        from src.models.vision_images import set_original_size_ids
        set_original_size_ids(str(x) for x in _original_ids if str(x) in set(att_ids))
        # Image work for a model that cannot see images: card, or the image fallback for this turn
        from src.models import image_guard as _image_guard
        _image_switch = None
        _uploads = getattr(chat_handler, "upload_handler", None)
        if not tool_approval_continuation and not is_internal_tool_request(request):
            _image_guard.clear(str(session))
        if att_ids and _uploads is not None and not tool_approval_continuation and not is_internal_tool_request(request):
            from core.middleware import is_admin_request
            from src.chat.helpers import is_vision_model as _vision_by_name, model_supports_vision as _vision_by_endpoint
            _ig = await _image_guard.before_turn(
                sess, str(session), owner=owner, att_ids=att_ids, upload_handler=_uploads,
                message=message if isinstance(message, str) else "",
                choice=str(form_data.get("image_guard") or (body or {}).get("image_guard") or ""),
                admin=is_admin_request(request), title=getattr(sess, "name", "") or "",
                model_sees=_vision_by_endpoint, name_sees=_vision_by_name)
            if _ig.card is not None:
                return StreamingResponse(iter(_image_guard.card_frames(_ig.card)), media_type="text/event-stream")
            _image_switch = _ig.switch
            if _image_switch is not None:
                request.state.outis_image_switch = (_image_switch, sess)

        if incognito:
            # Only the Web button gives tools there, whatever the client, persona or wizard asks for
            plan_mode, plan_state, _wizard_active, _adjust_automation = False, "auto", False, None
            allow_bash = "false"
            if _web_not_said and _search_enabled and not is_internal_tool_request(request):
                from src.trust.policy import web_toggle_setting
                _search_enabled = await asyncio.to_thread(web_toggle_setting, effective_user(request), "chat")
                allow_web_search = "true" if _search_enabled else "false"
            if not tool_approval_continuation:
                chat_mode = "agent" if _search_enabled else "chat"
        image_generation_session = _is_image_generation_session(sess, owner=effective_user(request))
        no_memory = str(form_data.get("no_memory", "")).lower() == "true"
        if continuation_state is not None and continuation_state.origin == "verify":
            no_memory = True
        if image_generation_session:
            no_memory = True
            search_context = None
        pre_context_tool_policy = build_effective_tool_policy()
        allow_tool_preprocessing = not pre_context_tool_policy.block_all_tool_calls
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
            incognito=incognito,
            no_memory=no_memory,
            search_context=search_context,
            webhook_manager=webhook_manager,
            use_enhanced_message=True,
            agent_mode=(chat_mode == "agent"),
            allow_tool_preprocessing=allow_tool_preprocessing,
            defer_context_shaping=foreground_policy.enabled,
            continuation_context_message=(
                pending_tool_approval.continuation_query
                if exact_tool_approval
                and pending_tool_approval
                and pending_tool_approval.continuation_query
                else ((card_resume_state.query or "(resumed turn)") if card_resume_state is not None
                      else (continuation_state.query if continuation_state is not None else None))
            ),
            persist_user_message=not tool_approval_continuation and not is_internal_tool_request(request),
            interaction_mode=chat_mode,
            auto_escalated=auto_escalated,
            refs=ctx_refs,
            ref_workspace=workspace,
            user_meta_extra=({**(_question_meta or {}), **(
                {_received.META_KEY: _client_message_id} if _client_message_id else {})} or None),
        )
        if is_internal_tool_request(request):
            _append_internal_chat_context(ctx, message)
        if _adjust_automation:
            # Adjust note after the leading system messages, recent runs late (untrusted)
            from src.chat.request import insert_late as _insert_late
            _adjust_msgs = await asyncio.to_thread(
                _adjust.context_messages, effective_user(request), _adjust_automation["id"], session)
            for _msgs in ((ctx.messages,) + (
                    (ctx.route_messages,)
                    if getattr(ctx, "route_messages", None) is not None
                    and ctx.route_messages is not ctx.messages else ())):
                _at = 0
                while _at < len(_msgs) and _msgs[_at].get("role") == "system":
                    _at += 1
                for _m in _adjust_msgs[:1]:
                    _msgs.insert(_at, dict(_m))
                _insert_late(_msgs, [dict(_m) for _m in _adjust_msgs[1:]])

        # visible editor tab authoritative; closed editor never resurrected
        active_doc = None
        legacy_active_doc_fallback = not active_doc_state
        with SessionLocal() as _doc_db:
            try:
                if active_doc_id:
                    logger.info(f"[doc-inject] active_doc_id from frontend: {active_doc_id}")
                    _doc_q = _doc_db.query(DBDocument).filter(DBDocument.id == active_doc_id)
                    active_doc = _owner_session_filter(_doc_q, ctx.user).first()
                    if active_doc:
                        doc_session = active_doc.session_id
                        doc_owner = getattr(active_doc, "owner", None)
                        if doc_owner and ctx.user and doc_owner != ctx.user:
                            logger.warning(
                                "[doc-inject] ignoring active_doc_id %s owned by another user",
                                active_doc_id,
                            )
                            active_doc = None
                        else:
                            if doc_session and doc_session != session:
                                logger.info(
                                    "[doc-inject] cross-session active_doc_id %s (was session %s, now %s) — accepting and rebinding",
                                    active_doc_id, doc_session, session,
                                )
                                try:
                                    active_doc.session_id = session
                                    _doc_db.commit()
                                except Exception as _e:
                                    _doc_db.rollback()
                                    logger.warning(f"[doc-inject] session rebind failed: {_e}")
                            logger.info(f"[doc-inject] found by ID: title={active_doc.title!r}, lang={active_doc.language!r}, is_active={active_doc.is_active}, content_len={len(active_doc.current_content or '')}")
                    else:
                        logger.warning(f"[doc-inject] NOT FOUND by ID {active_doc_id}")
                if not active_doc and legacy_active_doc_fallback:
                    _email_doc_q = _doc_db.query(DBDocument).filter(
                        DBDocument.session_id == session,
                        DBDocument.is_active == True,
                        DBDocument.language == "email",
                    )
                    active_doc = _owner_session_filter(_email_doc_q, ctx.user).order_by(DBDocument.updated_at.desc()).first()
                    if active_doc:
                        logger.info(f"[doc-inject] found email draft by session fallback: title={active_doc.title!r}")
                if not active_doc and legacy_active_doc_fallback:
                    _session_doc_q = _doc_db.query(DBDocument).filter(
                        DBDocument.session_id == session,
                        DBDocument.is_active == True
                    )
                    active_doc = _owner_session_filter(_session_doc_q, ctx.user).order_by(DBDocument.updated_at.desc()).first()
                    if active_doc:
                        logger.info(f"[doc-inject] found by session fallback: title={active_doc.title!r}")
                # last resort: doc agent just touched; never other session's
                if not active_doc and legacy_active_doc_fallback:
                    try:
                        from src.tools.impl.document_tools import get_active_document
                        _mem_id = get_active_document()
                        if _mem_id:
                            _mem_q = _doc_db.query(DBDocument).filter(DBDocument.id == _mem_id)
                            cand = _owner_session_filter(_mem_q, ctx.user).first()
                            is_sft_fixture_user = str(ctx.user or "").startswith("sft_")
                            if (
                                cand
                                and cand.session_id == session
                                or (
                                    cand
                                    and not cand.session_id
                                    and not is_sft_fixture_user
                                )
                            ):
                                active_doc = cand
                                logger.info(f"[doc-inject] found by in-memory active id: title={active_doc.title!r} (session_id={cand.session_id!r})")
                    except Exception as _e:
                        logger.debug(f"[doc-inject] in-memory fallback failed: {_e}")
                if not active_doc:
                    logger.info(f"[doc-inject] no active doc for session {session}")
                if active_doc:
                    _doc_db.expunge(active_doc)
            except Exception as e:
                logger.warning(f"Failed to query active document: {e}")


        _runtime_surface = str((client_runtime_context or {}).get("surface") or "")
        _native_workspace_contract = bool(
            _runtime_surface == SURFACE_NATIVE
            and (client_runtime_context or {}).get("terminal_agent") is True
            and (
                _workspace_agent_intent
                or (
                    (client_runtime_context or {}).get("unattended_mode") is True
                    and workspace
                )
            )
        )
        _use_turn_contract = exact_tool_approval is None
        from src.agent.loop import _tui_runtime_prefers_host_workspace
        _tui_host_contract = bool(
            exact_tool_approval is None
            and _runtime_surface == SURFACE_TUI
            and _tui_runtime_prefers_host_workspace(client_runtime_context)
        )
        if _use_turn_contract and ctx.preprocessed.attachment_meta:
            image_refs = [ATTACHMENT_URI_PREFIX + str(a['id']) for a in ctx.preprocessed.attachment_meta
                          if a.get('id') and str(a.get('mime') or '').startswith('image/')]
            if image_refs:
                image_edit_context = {'role': 'system', 'content':
                    'If the user asks to edit an uploaded image, use edit_image with action=prompt and image_id set to the uploaded image reference: '
                    + ', '.join(image_refs) + '. Pass the requested changes as prompt. The backend sends the actual source pixels; a description or stock-image URL is not an edited image.',
                    '_turn_rule': True}
                ctx.messages.insert(0, image_edit_context)
                if foreground_policy.enabled:
                    getattr(ctx, 'route_messages', ctx.messages).insert(0, dict(image_edit_context))
        disabled_tools = set()
        _verify_denied: set = set()
        _mode_denied: set = set()  # what Ask / Plan refuse
        _denial_causes: dict = {}  # Name -> DENIAL_CAUSES key (first cause wins)

        def _deny(names, cause):
            names = set(names)
            disabled_tools.update(names)
            for _n in names:
                _denial_causes.setdefault(_n, cause)
        _delegated_credential = is_delegated_credential(request)
        if _delegated_credential:
            _deny(delegated_credential_blocked_tools(), "delegated")
        if allow_bash is not None and str(allow_bash).lower() != "true":
            _deny({"bash"}, "shell_off")
        if is_web_search_explicitly_denied(allow_web_search) or not _search_enabled:
            _deny(WEB_OFF_TOOLS, "web_off")

        if incognito:
            from src.constants import PRIVATE_CHAT_TOOLS
            from src.tools.runtime.authority import turn_tool_inventory as _all_tools
            _deny(_all_tools() - PRIVATE_CHAT_TOOLS, "incognito")

        if active_email_ctx and active_email_ctx.get("uid"):
            _deny({
                "create_document",
                "send_email",
                "reply_to_email",
                "mcp__email__send_email",
                "mcp__email__reply_to_email",
            }, "email_reader")

        _user = effective_user(request)
        _privs = _request_privileges(request, _user)
        if _privs:
            if not _privs.get("can_use_bash", True):
                _deny(FAMILY_TOOLS["shell_files"], "privileges")
            if not _privs.get("can_use_documents", True):
                _deny({"manage_documents", "create_document", "edit_document", "update_document", "suggest_document"},
                      "privileges")
            if not _privs.get("can_generate_images", True):
                _deny({"generate_image", "edit_image"}, "privileges")
            if not _privs.get("can_manage_memory", True):
                _deny({"manage_memory", "manage_skills"}, "privileges")
            if not _privs.get("can_use_research", True):
                _deny({"trigger_research", "manage_research"}, "privileges")
            if not _privs.get("can_use_agent", True):
                _effective_mode = 'chat'
                chat_mode = 'chat'
        from src.settings.store import get_setting
        _global_disabled = get_setting("disabled_tools", [])
        if _global_disabled and isinstance(_global_disabled, list):
            from src.trust.safety_labels import without_locked
            _deny(without_locked(_global_disabled), "tool_switch")


        if plan_mode:
            # Refused by the turn's authority, not left out: tools[] and the catalog stay as in every other type
            from src.trust.security import chat_mode_disabled_tools, plan_mode_markers
            _mode_names = chat_mode_disabled_tools(ask=plan_state == "ask")
            _mode_denied = _mode_names - plan_mode_markers(_mode_names)
            disabled_tools.update(plan_mode_markers(_mode_names))
        elif continuation_state is not None and continuation_state.origin == "verify":
            from src.plans import verify as _plan_verify
            from src.trust.security import plan_mode_markers as _verify_markers
            _verify_all = _plan_verify.disabled_tools()
            disabled_tools.update(_verify_markers(_verify_all))
            _verify_denied = _verify_all - _verify_markers(_verify_all)
        else:
            from src.agent.loop import plan_cards_mode as _plan_cards_mode
            _client_plan_cards = str(form_data.get("plan_cards") or (body or {}).get("plan_cards") or "")
            if _plan_cards_mode() == "off" or chat_mode != "agent" or _client_plan_cards.lower() == "off":
                disabled_tools.add("propose_plan")
        from src.agent.personas.handoff import auto_switch_mode as _persona_auto_switch_mode
        _client_persona_switch = str(form_data.get("persona_switch") or (body or {}).get("persona_switch") or "")
        if (_persona_auto_switch_mode() == "off" or _turn_persona is None
                or _client_persona_switch.lower() == "off"):
            disabled_tools.add("suggest_persona")
        from src.lookout import core as _lookout_mod
        if not _lookout_mod.enabled() or incognito:
            disabled_tools.add("ask_lookout")
        disabled_tools.update(("set_delivery", "continue_later"))
        if incognito:
            disabled_tools.add("update_goal")
        _withheld_reasons = {}  # Tool -> cause + next step (request_tools refusal)
        from src.integrations import forge as _forge_gate
        if not _forge_gate.forge_url():
            disabled_tools.update(ISSUE_TOOLS)
            for _issue_tool in ISSUE_TOOLS:
                _withheld_reasons[_issue_tool] = ("no forge set. The user sets the forge URL in "
                                                  "Settings > Integrations first.")

        tool_policy = build_effective_tool_policy(disabled_tools=disabled_tools)
        if str(_user or "").startswith("sft_"):
            logger.info(
                "[sft-policy-audit] owner=%s personal_disabled=%s "
                "web=%s privileges=%s global_disabled=%s",
                _user,
                sorted(set(disabled_tools) & {"change_task", "save_automation"}),
                bool(_search_enabled),
                _privs,
                _global_disabled,
            )
        disabled_tools = tool_policy.all_disabled_names()
        client_runtime_context = dict(client_runtime_context or {})
        client_runtime_context["web_ui_state"] = {
            "web": "web_search" not in disabled_tools,
            "bash": "bash" not in disabled_tools,
            "research": str(form_data.get("use_research") or "").lower() == "true",
            "incognito": bool(incognito),
            "document_editor": not {
                "manage_documents", "create_document", "edit_document", "update_document",
            }.issubset(disabled_tools),
        }
        _turn_contract = None
        _contract_policy = None
        from src.trust.security import blocked_tools_for_owner
        _owner_blocked = blocked_tools_for_owner(_user)
        if _delegated_credential:
            _owner_blocked.update(delegated_credential_blocked_tools())
        if (_use_turn_contract or exact_tool_approval is not None) \
                and chat_mode == "agent" and not image_generation_session:
            from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
            from src.tools.utils import get_mcp_manager
            from src.agent.loop import (
                _load_mcp_disabled_map, _workspace_tools_disabled_for_owner, _SFT_DISABLED_WORKSPACE_TOOLS,
            )
            from src.agent.loop import _tui_host_bridge_is_usable
            _host_shell_ok = _tui_host_contract or (
                _runtime_surface == SURFACE_TUI and _tui_host_bridge_is_usable(client_runtime_context))
            _contract_schemas = [s for s in FUNCTION_TOOL_SCHEMAS
                                 if s["function"]["name"] != "host_shell" or _host_shell_ok]
            if _tui_host_contract:
                _contract_schemas = [s for s in _contract_schemas
                                     if s["function"]["name"] not in _TUI_HOST_BACKEND_EXEC_TOOLS]
                disabled_tools.update(_TUI_HOST_BACKEND_EXEC_TOOLS)
            _contract_mgr = get_mcp_manager()
            if (
                _workspace_tools_disabled_for_owner(_user)
                and not _native_workspace_contract
            ):
                disabled_tools.update(_SFT_DISABLED_WORKSPACE_TOOLS)
            _mcp_view = None
            if _contract_mgr and not tool_policy.disable_mcp and not _owner_blocked and not incognito:
                from src.mcp_host import chat_servers as _mcp_chat
                from src.trust.chat_grants import turn_anchor as _turn_anchor
                _mcp_hist = list(getattr(sess, "history", None) or [])
                _mcp_view = await asyncio.to_thread(
                    _mcp_chat.view, "" if is_internal_tool_request(request) else session, _mcp_hist,
                    anchor=_turn_anchor(_mcp_hist), mode=plan_state.capitalize() if plan_mode else "", mgr=_contract_mgr)
                _mcp_schemas = _contract_mgr.get_all_openai_schemas(_load_mcp_disabled_map())
                _mcp_schemas += _contract_mgr.last_schemas(await asyncio.to_thread(_mcp_chat.fixed_tools, session))
                _mcp_out = _mcp_chat.withheld(_mcp_view, [s["function"]["name"] for s in _mcp_schemas]) \
                    - await asyncio.to_thread(_mcp_chat.fixed_tools, session)
                _contract_schemas.extend(s for s in _mcp_schemas if s["function"]["name"] not in _mcp_out)
            _contract_policy = build_effective_tool_policy(
                disabled_tools=disabled_tools | set(_owner_blocked),
            )
            from src.tools.request import catalog_parts, explicit_prefetch
            from src.tools.turn_contract import model_selection_contract
            _chat_grant_scope, _chat_grant_entries = None, []
            if not is_internal_tool_request(request):
                from src.trust import chat_grants as _chat_grants
                if _chat_grants.enabled() and session:
                    _chat_hist = list(getattr(sess, "history", None) or [])
                    _chat_grant_scope = {"session_id": str(session),
                                         "anchor": _chat_grants.turn_anchor(_chat_hist)}
                    _chat_grant_entries = _chat_grants.effective(session, _chat_hist)
            from src.settings.read import setting_bool as _setting_bool
            _fixed_tool_array = _setting_bool("tool_grants_as_messages")
            if exact_tool_approval is not None:
                from src.tools.turn_contract import replay_selection_contract
                _turn_contract = replay_selection_contract(
                    schemas=_contract_schemas, policy=_contract_policy,
                    sealed=exact_tool_approval.pending.selected_tools,
                    chat_grants=_chat_grant_entries, chat_scope=_chat_grant_scope,
                    fixed_array=_fixed_tool_array)
            elif _tui_host_contract:
                from src.agent.loop import _TUI_LOCAL_EXECUTION_TOOLS
                _turn_contract = model_selection_contract(
                    schemas=_contract_schemas, policy=_contract_policy,
                    always=tuple(sorted(_TUI_LOCAL_EXECUTION_TOOLS)))
            else:
                _turn_contract = model_selection_contract(
                    schemas=_contract_schemas, policy=_contract_policy,
                    prefetch=explicit_prefetch(
                        _contract_schemas, _contract_policy, active_document=bool(active_doc),
                    ),
                    always=(tuple(_wizard_tools) + tuple(_wizard_read_tools) if _wizard_active else ())
                    + (("manage_project",) if _project_ws and "manage_project" not in disabled_tools else ())
                    + (tuple(t for t in await asyncio.to_thread(_review_chat, session, owner)
                             if t not in disabled_tools) if _project_ws else ())
                    + (tuple(t for t in ("find_automations", "save_automation", "automation_settings",
                                         "control_automation")
                             if t not in disabled_tools) if _adjust_automation else ())
                    + (tuple(sorted(PRIVATE_CHAT_TOOLS - disabled_tools)) if incognito else ()),
                )
            _turn_contract.set_mcp(_mcp_view)
            if exact_tool_approval is None and _fixed_tool_array:
                _turn_contract.fix_array()
            if exact_tool_approval is None and _chat_grant_scope is not None:
                _turn_contract.seed_chat_grants(_chat_grant_entries, scope=_chat_grant_scope)
            if exact_tool_approval is None and not incognito and not is_internal_tool_request(request):
                try:
                    _recall_grant = [t for t in (getattr(ctx, "recall_tools", None) or [])
                                     if t not in _turn_contract.offered]
                    if "find_wiki" not in _turn_contract.offered and "find_wiki" not in _recall_grant:
                        from src.vault import recall as _wiki_recall
                        if await asyncio.to_thread(_wiki_recall.offer, _user,
                                                   getattr(ctx, "recall_latest", "") or message,
                                                   getattr(ctx, "recall_previous", "") or ""):
                            _recall_grant.append("find_wiki")
                    _granted = _turn_contract.grant(_recall_grant) if _recall_grant else []
                    if _granted and _chat_grant_scope is not None:
                        _chat_grants.record(_chat_grant_scope["session_id"], list(_granted),
                                            anchor=_chat_grant_scope.get("anchor") or "")
                except Exception as _wiki_exc:
                    logger.debug("wiki recall offer skipped: %s", _wiki_exc)
            if exact_tool_approval is None and is_internal_tool_request(request):
                _turn_contract.withhold(set(_turn_contract.executable))
            if getattr(ctx, "always_on", None):
                try:
                    from src.chat import turn_recall as _turn_recall
                    from src.models import ninfer_wire as _nf_wire
                    _offered = frozenset(getattr(_turn_contract, "offered", None) or ())
                    _array = getattr(_turn_contract, "array", None)
                    _wire_mode = sess is not None
                    _frozen = None
                    if _wire_mode:
                        _hist_rows = [m.to_dict() if hasattr(m, "to_dict") else dict(m)
                                      for m in (getattr(sess, "history", None) or [])]
                        _frozen = await asyncio.to_thread(_nf_wire.frozen_rules, _hist_rows)
                    _lists = [ctx.messages] + ([ctx.route_messages]
                                               if getattr(ctx, "route_messages", None) is not None
                                               and ctx.route_messages is not ctx.messages else [])
                    _added = _turn_recall.place_always_on(
                        _lists, ctx.always_on,
                        head_tools=frozenset(n for n in _array if n in _offered) if _array is not None else _offered,
                        offered=_offered, frozen=_frozen, freeze=_wire_mode,
                        limit=_turn_recall.session_limit(sess), owner=_user, session_id=session or None)
                    if _added and not incognito:
                        _seen = {(r.get("kind"), r.get("item")) for r in (ctx.knowledge_shown or [])}
                        ctx.knowledge_shown = list(ctx.knowledge_shown or []) + [
                            r for r in _added if (r.get("kind"), r.get("item")) not in _seen]
                except Exception:
                    logger.warning("always-on rules skipped", exc_info=True)
            if _withheld_reasons:
                _turn_contract.note_reasons(_withheld_reasons)
            _sealed_turn = continuation_state if continuation_state is not None else queued_state
            if exact_tool_approval is None and _sealed_turn is not None:
                _ceiling = _sealed_turn.tool_ceiling(_user)
                if _ceiling is not None:
                    from src.tools.turn_contract import canonical_tool as _canon_tool
                    _ceiling_names, _ceiling_no_mcp = _ceiling
                    _turn_contract.withhold({
                        n for n in _turn_contract.executable
                        if _canon_tool(n) not in _ceiling_names
                        or (_ceiling_no_mcp and n.startswith("mcp__"))})
            _catalog, _catalog_state = catalog_parts(
                _turn_contract, _verify_denied or (_mode_denied | {"report_plan_check"}))
            if _catalog:
                _catalog_msgs = [{"role": "system", "content": _catalog}]
                _late = [_catalog_state, *([_mcp_view.note(), *_mcp_view.news] if _mcp_view is not None else ())]
                _catalog_msgs += [{"role": "system", "content": t, "_turn_rule": True} for t in _late if t]
                for _msgs in ((ctx.messages,) + (
                        (ctx.route_messages,)
                        if getattr(ctx, "route_messages", None) is not None
                        and ctx.route_messages is not ctx.messages else ())):
                    from src.agent.context.compactor import is_compaction_summary as _is_summary_row
                    _at = 0
                    while (_at < len(_msgs) and _msgs[_at].get("role") == "system"
                           and not _is_summary_row(_msgs[_at])):
                        _at += 1
                    _msgs[_at:_at] = [dict(m) for m in _catalog_msgs]
            logger.info("[turn-contract] %s tool selection offered=%s executable=%d",
                        _turn_contract.selection_mode, sorted(_turn_contract.offered),
                        len(_turn_contract.executable))
            disabled_tools.difference_update(_turn_contract.executable)
            tool_policy = build_effective_tool_policy(disabled_tools=disabled_tools)
        if exact_tool_approval is not None:
            from src.tools.runtime.authority import RequestAuthority
            _request_authority = (
                exact_tool_approval.pending.request_authority
                or RequestAuthority.empty(owner=_user, session_id=session, workspace=workspace)
            ).restrict(tool_policy)
        else:
            if _turn_contract is not None:
                _authority_tools = _turn_contract.executable
                _authority_policy = _contract_policy
            else:
                from src.agent.loop import _tui_host_bridge_is_usable
                from src.tools.runtime.authority import turn_tool_inventory
                _authority_tools = turn_tool_inventory()
                if not _tui_host_bridge_is_usable(client_runtime_context):
                    _authority_tools.discard("host_shell")
                _authority_denied = set(tool_policy.all_disabled_names()) | set(_owner_blocked)
                if plan_mode:
                    try:
                        from src.tools.utils import get_mcp_manager as _plan_mcp_mgr
                        _plan_mgr = _plan_mcp_mgr()
                        if _plan_mgr:
                            _authority_denied |= set(_plan_mgr.plan_mode_blocked_mcp()[1])
                    except Exception:
                        logger.debug("plan-mode MCP blocks not read", exc_info=True)
                _authority_policy = build_effective_tool_policy(disabled_tools=_authority_denied)
                if _owner_blocked or tool_policy.disable_mcp:
                    from dataclasses import replace as _dc_replace
                    _authority_policy = _dc_replace(_authority_policy, disable_mcp=True)
            _request_authority = request_authority_for_http(
                request, owner=_user, session_id=session, workspace=workspace,
                tools=_authority_tools, policy=_authority_policy,
                client_runtime_context=client_runtime_context,
            )
            if continuation_state is not None:
                # Never more than sealed or now
                _request_authority = continuation_state.seal(_request_authority)
            elif queued_state is not None:
                _request_authority = queued_state.seal(_request_authority)
        if _request_authority is not None and _denial_causes:
            _request_authority = _request_authority.with_causes(_denial_causes)  # Refusals say why
        if _mode_denied and _request_authority is not None:
            from src.trust.security import plan_mode_markers as _mode_markers
            if exact_tool_approval is not None:
                from src.tools.turn_contract import canonical_tool as _canon_mode
                exact_tool_approval.mode_only = frozenset(
                    ({_canon_mode(n) for n in _mode_denied} - _request_authority.denied)
                    | (_mode_markers(disabled_tools) - _mode_markers(getattr(
                        exact_tool_approval.pending.request_authority, "denied", None))))
            _request_authority = _request_authority.restrict(
                disabled_tools=_mode_denied | _mode_markers(disabled_tools),
                cause="ask" if plan_state == "ask" else "plan_mode")
        _followup_authority = _request_authority
        if _verify_denied and _request_authority is not None:
            # Only the check's own limits carry its cause, so a failed verdict lifts exactly them (back to
            # what the next plan hop gets), never a denial something else put there
            from src.constants import DENIAL_PLAN_CHECK
            from src.trust.security import plan_mode_markers as _verify_markers
            _sealed = continuation_state.sealed_authority()
            _check_only = ((_verify_denied - set(_request_authority.denied))
                           | (_verify_markers(_plan_verify.disabled_tools())
                              - _verify_markers(getattr(_sealed, "denied", None))))
            _request_authority = _request_authority.restrict(disabled_tools=_verify_denied).restrict(
                disabled_tools=_check_only, cause=DENIAL_PLAN_CHECK)
            _followup_authority = _sealed or _request_authority
        if continuation_state is not None or queued_state is not None:
            from src.trust.security import plan_mode_markers as _plan_markers
            disabled_tools |= _plan_markers(getattr(_request_authority, "denied", None))
        from src.agent import autonomy as _autonomy_req
        _autonomy_turn_request = (dict(continuation_state.request) if continuation_state is not None else {
            "preset_id": preset_id, "mode": chat_mode, "use_web": use_web,
            "allow_web_search": (_sealed_toggles or {}).get("allow_web_search", allow_web_search),
            "allow_bash": (_sealed_toggles or {}).get("allow_bash", allow_bash), "workspace": workspace,
            "thinking_mode": thinking_mode, "reasoning_effort": reasoning_effort,
            "selected_endpoint_id": selected_endpoint_id})
        _autonomy_req.TURN_REQUEST.set(_autonomy_turn_request)
        from src.vault import uses as _knowledge_uses
        if incognito:
            _knowledge_uses.mute(getattr(_request_authority, "request_id", ""))
        elif getattr(ctx, "knowledge_shown", None):
            await asyncio.to_thread(_knowledge_uses.record_shown, _user, session,
                                    getattr(_request_authority, "request_id", ""), ctx.knowledge_shown)

        if chat_mode == "agent":
            runtime_msg = _client_runtime_context_system_message(
                client_runtime_context,
                disabled_tools=disabled_tools,
                include_directives=(chat_mode != "agent"),
            )
            if runtime_msg:
                ctx.messages.insert(0, runtime_msg)
                if foreground_policy.enabled:
                    getattr(ctx, "route_messages", ctx.messages).insert(0, dict(runtime_msg))
        if plan_outside_notes_msg and approved_plan:
            ctx.messages.insert(len(ctx.preface), plan_outside_notes_msg)
            if foreground_policy.enabled:
                getattr(ctx, "route_messages", ctx.messages).insert(len(ctx.preface), dict(plan_outside_notes_msg))

        _effective_mode = 'research' if do_research else (chat_mode or 'chat')
        if _effective_mode in ('agent', 'chat'):
            set_session_mode(session, _effective_mode)

        stream_with_save = functools.partial(
            _stream_with_save,
            _delegated_credential=_delegated_credential,
            _effective_mode=_effective_mode,
            _plan_state_store=_plan_state_store,
            _request_authority=_request_authority,
            _search_enabled=_search_enabled,
            _steer_turn=_steer_turn,
            _turn_contract=_turn_contract,
            _user=_user,
            _workspace_agent_intent=_workspace_agent_intent,
            active_doc=active_doc,
            active_email_ctx=active_email_ctx,
            approved_plan=approved_plan,
            att_ids=att_ids,
            auto_escalated=auto_escalated,
            card_resume_state=card_resume_state,
            card_sibling_state=card_sibling_state,
            chat_handler=chat_handler,
            chat_mode=chat_mode,
            client_runtime_context=client_runtime_context,
            continuation_state=continuation_state,
            ctx=ctx,
            disabled_tools=disabled_tools,
            effective_do_research=do_research,
            exact_tool_approval=exact_tool_approval,
            external_untrusted_context_seen=external_untrusted_context_seen,
            foreground_policy=foreground_policy,
            image_generation_session=image_generation_session,
            incognito=incognito,
            memory_manager=memory_manager,
            memory_vector=memory_vector,
            message=message,
            pending_tool_approval=pending_tool_approval,
            plan_mode=plan_mode,
            plan_state=plan_state,
            preset_id=preset_id,
            reasoning_effort=reasoning_effort,
            request=request,
            research_handler=research_handler,
            selected_endpoint_id=selected_endpoint_id,
            sess=sess,
            session=session,
            session_manager=session_manager,
            skills_manager=skills_manager,
            temperature_override=temperature_override,
            thinking_mode=thinking_mode,
            tool_approval_continuation=tool_approval_continuation,
            tool_policy=tool_policy,
            user_requested_agent=user_requested_agent,
            webhook_manager=webhook_manager,
            workspace=workspace,
            workspace_rejected=workspace_rejected,
        )

        from src.agent import autonomy as _autonomy_obs

        def _new_turn_obs():
            if chat_mode == "agent" and not incognito and not is_internal_tool_request(request):
                return _autonomy_obs.TurnObserver(
                    str(session), _user,
                    continuation=continuation_state.meta() if continuation_state is not None else None,
                    turn_id=getattr(_request_authority, "request_id", None),
                    request=_autonomy_turn_request, authority=_followup_authority)
            return None

        _turn_box: list = []

        def _finish_turn(_turn_obs, *, stopped: bool, errored: bool = False, error_reason: str = "") -> None:
            """Turn-end cleanup; also for a detached run replaced before it started."""
            from src.agent import turn_status as _turn_status_mod
            _image_guard.leave(_image_switch, sess)
            _released = _autonomy_obs.end_turn(_turn_box.pop()) if _turn_box else 0
            if _turn_obs is not None:
                _turn_obs.released = _released
                _turn_obs.errored = _turn_obs.errored or errored
                _autonomy_obs.on_turn_end(_turn_obs, stopped=stopped)
            elif incognito and chat_mode == "agent" and not stopped:
                _autonomy_obs.on_incognito_turn_end(str(session), _user)
            if errored and not incognito:
                try:
                    _turn_status_mod.mark_error_end(sess, session, reason=error_reason)
                except Exception:
                    logger.debug("turn end not stored for %s", session, exc_info=True)
            if card_resume_state is not None or card_sibling_state is not None:
                try:
                    from src.agent.draft_cards import resume as _card_resume
                    _card_resume.release(sess, card_resume_state or card_sibling_state, owner or "")
                except Exception:
                    logger.debug("card resume not released for %s", session, exc_info=True)
            try:
                _chat_steer.end_turn(session, _steer_turn)
            except Exception:
                logger.debug("steer turn not ended for %s", session, exc_info=True)

        def _abandon_turn() -> None:
            _finish_turn(_new_turn_obs(), stopped=True)

        async def _safe_stream() -> AsyncGenerator[str, None]:
            """Guarantee _active_streams cleanup."""
            from src.agent import turn_status as _turn_status_mod
            from src.agent import stream_events as _stream_events
            _turn_errored = False
            _turn_error_reason = ""
            _turn_obs = _new_turn_obs()
            _turn_box.append(_autonomy_obs.begin_turn())
            _turn_stopped = False
            from src.chat.turn import steps as _turn_steps
            _steps_rec, _steps_bind = _turn_steps.begin(session, _user)
            from src.chat import open_turns as _open_turns
            _open_turn = "" if incognito or is_internal_tool_request(request) else _open_turns.begin(
                session, sess, continuation=continuation_state is not None)
            try:
                try:
                    _chat_steer.bind_turn(session, _steer_turn)
                except Exception:
                    logger.debug("steer turn not bound for %s", session, exc_info=True)
                for chunk in (_image_switch.frames() if _image_switch is not None else ()):
                    yield chunk
                async for chunk in stream_with_save():
                    if _turn_status_mod.is_error_chunk(chunk):
                        _turn_errored = True
                        _turn_error_reason = _turn_status_mod.error_reason(chunk) or _turn_error_reason
                    if _turn_obs is not None:
                        _turn_obs.see(chunk)
                    _turn_steps.see(session, chunk)
                    yield _stream_events.prepare(chunk)
            except (asyncio.CancelledError, GeneratorExit):
                _turn_stopped = True
                raise
            finally:
                _open_turns.end(session, _open_turn, going_down=agent_runs.going_down())
                _active_streams.pop(session, None)
                _turn_steps.end(session, _steps_rec, _steps_bind)
                _finish_turn(_turn_obs, stopped=_turn_stopped, errored=_turn_errored,
                             error_reason=_turn_error_reason)

        # Unattended native: stream directly, cancel on disconnect. interactive: detached; reconnect via
        # /api/chat/resume. Last check before start; never replaces user's turn.
        if tool_approval_continuation:
            from src.agent import wakeups as _wakeups_gate
            if continuation_state is not None:
                if not _wakeups_gate.may_start(continuation_state, str(session)):
                    raise HTTPException(409, "The chat is busy or the user wrote; the wakeup waits.")
            elif (agent_runs.is_busy(session, own_preparing=1)
                  and not _wakeups_gate.is_background_run(str(session))):
                if card_resume_state is not None or card_sibling_state is not None:
                    try:
                        from src.agent.draft_cards import resume as _card_resume_gate
                        _card_resume_gate.release(sess, card_resume_state or card_sibling_state, owner or "")
                    except Exception:
                        logger.debug("card resume not released for %s", session, exc_info=True)
                raise HTTPException(409, "A turn is running in this chat; it continues when that turn ends.")
        if queued_state is not None and agent_runs.is_busy(session, own_preparing=1):
            raise HTTPException(423, "A turn started in this chat as the queued message was sent.")
        if _image_switch is not None:
            _image_switch.handed = True
        if not _should_detach_chat_stream(
            client_runtime_context=client_runtime_context,
        ):
            return StreamingResponse(_safe_stream(), media_type="text/event-stream", headers={
                    "Cache-Control": "no-cache, no-transform",
                    "X-Accel-Buffering": "no",
                })

        from src.agent import autonomy as _autonomy_ctx
        _autonomy_ctx.CONTINUATION.set(
            {k: v for k, v in continuation_state.meta().items() if k != "request"}
            if continuation_state is not None else None)
        _autonomy_ctx.QUEUED.set(queued_state.meta() if queued_state is not None else None)
        _detached_run = agent_runs.start(session, _safe_stream(), on_abandon=_abandon_turn)
        if continuation_state is not None:
            from src.agent import wakeups as _wakeups_run
            _wakeups_run.note_background_run(str(session), _detached_run.run_id)
        if getattr(request.state, "outis_app_action", False):
            return Response(status_code=200, media_type="text/event-stream",
                            headers={"X-Outis-Run-Id": _detached_run.run_id, "Cache-Control": "no-cache"})
        return StreamingResponse(
            agent_runs.subscribe(session, _detached_run, ids=True),
            media_type="text/event-stream",
            headers={
                "X-Outis-Run-Id": _detached_run.run_id,
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    return _chat_stream
