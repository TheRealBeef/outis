"""Turn setup phases: denials, intent, tool selection, route closures."""

import json
import logging
import re
import time
from core.sse import format_sse
from dataclasses import replace
from pathlib import Path
from src.agent.draft_cards import cards as _draft_cards
from src.agent.loop_common import (
    _extract_last_user_message, _in_automation_run, _insert_before_latest_user, _last_user_is_direct_request,
    _latest_message_is_fresh_user_request, _message_content_text, _recent_context_for_retrieval,
    _trusted_user_turns, _user_turn_count,
)
from src.agent.loop_context import _uploaded_files_context_message
from src.agent.loop_email import _has_recent_email_tool_context
from src.agent.loop_evidence_requests import (
    _direct_source_media_extraction_requested, _local_media_needs_web_lookup, _native_local_media_inputs,
    _visible_media_caption_requested, _visual_text_extraction_requested,
)
from src.agent.loop_plan import has_steps_to_do, plan_cards_directive_key, plan_cards_mode, stored_plan
from src.agent.loop_prompt_text import (
    _BACKEND_LOCAL_COMPUTER_TOOLS, _DOMAIN_TOOL_MAP, _load_mcp_disabled_map, _mentions_workspace_script,
    _SFT_DISABLED_WORKSPACE_TOOLS, _strip_workspace_tools_for_sft, _workspace_tools_disabled_for_request,
)
from src.agent.loop_requests import (
    _active_document_mutation_requires_tool, _classify_agent_request,
    _domain_tools_from_previous_assistant_turn, _explicit_workspace_files, _has_matching_skill_for_turn,
    _LOCAL_NETWORK_REFERENCE_RE, _route_tui_local_workspace_tools, _TUI_BRIDGE_TOOL_NAMES,
    _tui_host_bridge_is_usable, _tui_local_tool_constrained_turn, _tui_local_workspace_turn,
    _tui_read_only_inspection_turn, _turn_targets_active_document,
)
from src.agent.loop_tool_surface import (
    _contract_allows_single_action_terminal, _contract_prompt_domains, _enforce_caller_disabled_tool_policy,
    _is_odysseus_qwen_model, _is_qwen38_tool_router, _ody_qwen_temperature_cap,
    _qwen_tool_router_output_budget, _request_has_compound_actions,
)
from src.agent.loop_web import _has_recent_web_tool_context
from src.constants import SURFACE_NATIVE, SURFACE_TUI
from src.constants import AUTOMATION_RUN_TOOLS, DELEGATED_TASK_HEAD, PLAN_TOOLS
from src.constants import VISUAL_MAKE_TOOLS
from src.models.context import estimate_tokens
from src.tools.runtime.authority import active_request_authority
from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
from src.tools.turn_contract import canonical_tool
from src.tools.utils import get_mcp_manager
from src.trust.capabilities import messages_contain_external_untrusted_context, ToolRunSecurityContext
from src.trust.policy import known_tool_names, WEB_OFF_TOOLS, WEB_TOOL_NAMES
from src.trust.security import (
    blocked_tools_for_owner, chat_mode_disabled_tools, delegated_credential_blocked_tools, email_tool_policy_names,
    is_ask, plan_mode_markers,
)

logger = logging.getLogger("src.agent.loop")


def _mode_denied(st) -> set:
    """What Ask / Plan refuse this turn."""
    return set(chat_mode_disabled_tools(ask=is_ask(st.disabled_tools))) if st.plan_mode else set()


def _mode_hidden(st) -> set:
    """The part left out of the offer. A chat turn whose authority already refuses these names keeps its tools[] and
    system prompt as in every other chat type (prompt cache); only the action markers count there."""
    markers = plan_mode_markers(st._mode_denied)
    names = st._mode_denied - markers
    authority = active_request_authority()
    refused = (st.turn_contract is not None and st.turn_contract.selection_mode == "model"
               and authority is not None and {canonical_tool(n) for n in names} <= set(authority.denied))
    return markers if refused else set(st._mode_denied)


async def setup_denials_and_intent(st):
    """Caller/credential denials, tool policy, routes, uploads, plan cards, persona switch."""
    st.disabled_tools = set(st.disabled_tools or ())
    st._mode_denied = _mode_denied(st)
    if st.delegated_credential:
        st.disabled_tools.update(delegated_credential_blocked_tools())
        if st.tool_policy is not None:
            st.tool_policy = replace(st.tool_policy, disabled_tools=frozenset(
                set(st.tool_policy.disabled_tools) | st.disabled_tools))

    st.disabled_tools |= _mode_hidden(st)

    from src.trust.capabilities import delegated_tool_is_blocked
    st.delegated_tool_is_blocked = delegated_tool_is_blocked
    st._caller_hard_denials = frozenset(st.disabled_tools | (
        set(st.tool_policy.all_disabled_names()) if st.tool_policy else set()
    ))

    if st.turn_contract is not None:
        yield 'data: ' + json.dumps({"type": "turn_contract", **st.turn_contract.audit()}) + '\n\n'

    st.normalized_external_tool_schemas = []
    st._deterministic_terminal_eligible = (
        _contract_allows_single_action_terminal(st.turn_contract)
        and not _request_has_compound_actions(_extract_last_user_message(st.messages))
        # approved-plan run is multi-step; one result never ends it.
        and not (st.approved_plan and st.approved_plan.strip())
    )
    st._caller_relevant_tools = (
        None if st.relevant_tools is None else set(st.relevant_tools)
    )
    for raw_schema in st.external_tool_schemas or []:
        if not isinstance(raw_schema, dict) or raw_schema.get("type") != "function":
            continue
        function = raw_schema.get("function")
        if not isinstance(function, dict):
            continue
        name = function.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        st.normalized_external_tool_schemas.append({
            "type": "function",
            "function": {
                "name": name.strip(),
                "description": str(function.get("description") or ""),
                "parameters": (
                    function.get("parameters")
                    if isinstance(function.get("parameters"), dict)
                    else {"type": "object", "properties": {}}
                ),
                **({"strict": function["strict"]} if isinstance(function.get("strict"), bool) else {}),
            },
        })
    _sft_personal_fixture_mode = _workspace_tools_disabled_for_request(
        st.owner, st.client_runtime_context
    )
    if _sft_personal_fixture_mode:
        st.workspace = None
        st.cwd = None
        if isinstance(st.client_runtime_context, dict):
            st.client_runtime_context = dict(st.client_runtime_context)
            for _key in (
                "host_shell_bridge",
                "hostShellBridge",
                "runtime_execution_contract",
                "runtimeExecutionContract",
                "local_capability_contract",
                "localCapabilityContract",
                "terminal_agent",
                "terminalAgent",
                "session_cwd",
                "sessionCwd",
                "workspace",
            ):
                st.client_runtime_context.pop(_key, None)
        logger.info("[agent-intent] SFT fixture owner=%s disabled workspace/TUI tool routing", st.owner)

    st.run_security = ToolRunSecurityContext(
        external_untrusted_context_seen=(
            bool(st.external_untrusted_context_seen)
            or bool(
                st.exact_approval
                and st.exact_approval.pending.external_untrusted_context_seen
            )
            or messages_contain_external_untrusted_context(st.messages)
        ),
        approval_gate_bypassed=bool(
            st.exact_approval and st.exact_approval.allow_remaining_actions
        ),
        delegated_credential=bool(st.delegated_credential),
    )
    from src.trust.security import plan_mode_markers as _pm_markers
    st.run_security.plan_mode = bool(st.plan_mode or _pm_markers(st.disabled_tools))
    st.run_security.ask_only = is_ask(st.disabled_tools)
    st._has_tui_host_bridge = _tui_host_bridge_is_usable(st.client_runtime_context)
    if (
        st._has_tui_host_bridge
        and isinstance(st.client_runtime_context, dict)
        and st.client_runtime_context.get("surface") == SURFACE_TUI
        and st.client_runtime_context.get("unattended_mode") is True
    ):
        st.run_security.unattended_tools = _TUI_BRIDGE_TOOL_NAMES
    if st.unattended_tools and not st.delegated_credential:
        st.run_security.unattended_tools = (
            frozenset(st.run_security.unattended_tools) | frozenset(st.unattended_tools)
        )
    if st.review_source:
        st.run_security.review_source = str(st.review_source)
    st.run_security.session_id = str(st.session_id or "")
    st.run_security.owner = str(st.owner or "")
    st.run_security.adopt_chat_taint()
    st.run_security.adopt_chat_grants()
    if st.approval_rules and not st.delegated_credential and str(st.review_source or "") == "automation":
        st.run_security.approval_rules = list(st.approval_rules)
    from src.trust.approvals import denials as _review_denials
    if _review_denials.RESUMED_STOPPED.get():
        _review_denials.start_stopped(st.run_security)
    if st.preapproved_calls and not st.delegated_credential:
        for _tool, _content in st.preapproved_calls:
            _pair = (str(_tool), str(_content or "").strip())
            st.run_security.user_approved.add(_pair)
            st.run_security.reviewer_approved.add(_pair)
    if st._has_tui_host_bridge:
        st.messages = list(st.messages or [])
        st.messages.append(
            {
                "role": "system",
                "content": (
                    "Outis TUI runtime: a host_shell bridge is available for "
                    "host-local filesystem, LAN, DNS, SSH, and process checks. "
                    "Treat the Outis backend like a remote API server, not "
                    "the user's CLI machine. The backend shell may run in Docker; "
                    "/app and server home directories are infrastructure paths, "
                    "not necessarily the user's active project. For TUI-local "
                    "workspace/project/file commands, use host_shell against "
                    "the advertised session_cwd. Do not use backend bash/grep/ls "
                    "to inspect the user's TUI workspace unless the user explicitly "
                    "asks about the backend server itself."
                ),
            }
        )
    st.mcp_mgr = get_mcp_manager()
    st.prep_timings = {}
    st._unattended_native_runtime = bool(
        isinstance(st.client_runtime_context, dict)
        and st.client_runtime_context.get("surface") == SURFACE_NATIVE
        and (
            st.client_runtime_context.get("unattended_mode") is True
            or str(st.client_runtime_context.get("interaction_mode") or "").strip().lower()
            == "cook"
        )
    )
    st._caller_disabled_tools = set(st.disabled_tools or [])
    if st.tool_policy:
        st._caller_disabled_tools.update(st.tool_policy.all_disabled_names())
    st.disabled_tools = set(st.disabled_tools or [])
    if st._unattended_native_runtime or _in_automation_run():
        st._caller_disabled_tools.add("ask_user")
        st.disabled_tools.add("ask_user")
    if not _in_automation_run():
        from src.constants import AUTOMATION_RUN_ONLY_TOOLS
        st._caller_disabled_tools.update(AUTOMATION_RUN_ONLY_TOOLS)
        st.disabled_tools.update(AUTOMATION_RUN_ONLY_TOOLS)
    if st.normalized_external_tool_schemas:
        _declared_external_names = {
            schema["function"]["name"]
            for schema in st.normalized_external_tool_schemas
        }
        _request_scoped_disabled = known_tool_names() - _declared_external_names
        st._caller_disabled_tools.update(_request_scoped_disabled)
        st.disabled_tools.update(_request_scoped_disabled)
    st.route_descriptors = list(st.route_descriptors or [])
    while len(st.route_descriptors) < 1 + len(st.fallbacks or []):
        st.route_descriptors.append({})
    st.requested_route = st.route_descriptors[0] if st.route_descriptors else {}
    st.requested_endpoint_id = st.requested_route.get("endpoint_id")
    st.requested_endpoint_label = st.requested_route.get("endpoint_label") or "Selected route"
    st.requested_endpoint_cost_tracked = st.requested_route.get("endpoint_cost_tracked")
    if not isinstance(st.requested_endpoint_cost_tracked, bool):
        st.requested_endpoint_cost_tracked = None
    if st.tool_policy:
        st.disabled_tools.update(st.tool_policy.all_disabled_names())
        if st.tool_policy.disable_mcp:
            st.mcp_mgr = None
    st.guide_only = bool(st.tool_policy and st.tool_policy.mode == "guide_only")
    st.public_blocked_tools = blocked_tools_for_owner(st.owner)
    if st.normalized_external_tool_schemas:
        st.public_blocked_tools = set(st.public_blocked_tools) - {
            schema["function"]["name"]
            for schema in st.normalized_external_tool_schemas
        }
    if st.delegated_credential:
        st.public_blocked_tools.update(delegated_credential_blocked_tools())
    if st.public_blocked_tools:
        st.disabled_tools.update(st.public_blocked_tools)
        st.mcp_mgr = None

    st.disabled_tools |= _mode_hidden(st)
    if _sft_personal_fixture_mode:
        st.disabled_tools.update(_SFT_DISABLED_WORKSPACE_TOOLS)

    # Bound execution bridge: declared tools run in caller's environment. Explicit denials, plan and
    # guide-only still win.
    if not st.plan_mode and not st.guide_only:
        from src.tools.execution import get_active_execution_bridge

        _external_execution_bridge = get_active_execution_bridge()
        if _external_execution_bridge is not None:
            _bridge_declared_tools = known_tool_names() | {
                schema["function"]["name"]
                for schema in st.normalized_external_tool_schemas
            }
            _bridge_authorized_tools = (
                _external_execution_bridge.supported_tools
                & _bridge_declared_tools
                - st._caller_disabled_tools
            )
            if _bridge_authorized_tools:
                st.disabled_tools.difference_update(_bridge_authorized_tools)
                st.public_blocked_tools.difference_update(_bridge_authorized_tools)
                logger.info(
                    "[agent-policy] authorized task-scoped bridge tools=%s bridge=%s",
                    sorted(_bridge_authorized_tools),
                    _external_execution_bridge.name,
                )

    st.uploaded_files = st.uploaded_files or []
    _upload_msg = _uploaded_files_context_message(st.uploaded_files, owner=str(st.owner or ""))
    if _upload_msg:
        _upload_msg["_placement"] = "late"
        st.messages = _insert_before_latest_user(st.messages, _upload_msg)

    st._t0 = time.time()
    st._inventory_menu = bool(st.turn_contract is None and st.relevant_tools is None and not st.guide_only)
    # Admin schemas only with whole inventory; caller list wins.
    st._needs_admin = st._inventory_menu
    from src.chat.request_payload import PAYLOAD_NOTE, split_request
    st._last_user_full = _extract_last_user_message(st.messages)
    _last_user_split = split_request(st._last_user_full)
    st._last_user = _last_user_split.request
    if any((m.get("metadata") or {}).get("delegated_task") for m in st.messages if isinstance(m, dict)):
        # a sub-agent's request is its task; the working rules before it are ours
        st._last_user = st._last_user.partition(DELEGATED_TASK_HEAD)[2] or st._last_user
    if _last_user_split.has_payload:
        st.messages = _insert_before_latest_user(st.messages, {"role": "system", "content": PAYLOAD_NOTE,
                                                              "_placement": "late"})
    st._draft_attended = bool(
        not st.exact_approval
        and not st._is_teacher_run and not st._parent_run_id
        and _draft_cards.attended_chat(
            review_source=st.review_source, session_id=st.session_id,
            delegated_credential=bool(st.delegated_credential))
        and _latest_message_is_fresh_user_request(st.messages)
        and _last_user_is_direct_request(st.messages, st._last_user_full)
    )
    st._draft_user_turn = _trusted_user_turns(st.messages) if st._draft_attended else None
    if st._draft_attended:
        _typed_draft_saves = []
        try:
            _typed_draft_saves = await _draft_cards.handle_user_message(
                st._last_user, owner=st.owner, session_id=st.session_id, user_turn=st._draft_user_turn,
                allow_save=not (st.plan_mode or st.guide_only))
        except Exception:
            logger.warning("typed draft confirmation failed", exc_info=True)
        for _draft_payload in _typed_draft_saves:
            yield format_sse({"type": "draft_resolved", "data": _draft_payload})
        try:
            _draft_note = _draft_cards.context_note(st.owner, st.session_id)
        except Exception:
            _draft_note = None
            logger.debug("draft context note unavailable", exc_info=True)
        if _typed_draft_saves:
            _draft_note = (_draft_note + "\n" if _draft_note else "") + _draft_cards.typed_save_note(_typed_draft_saves)
        if _draft_note:
            st.messages = _insert_before_latest_user(st.messages, {"role": "system", "content": _draft_note, "_placement": "late"})
    # Plan tools never withheld; propose_plan per plan_cards_mode. Only interactive chat turns stop for plan.
    st._interactive_chat_turn = not (st.guide_only or st._is_teacher_run or st.review_source == "automation"
                                  or st.external_tool_schemas or st.delegated_credential
                                  or st.workload == "background")
    _plan_cards_mode = plan_cards_mode()
    st._plan_cards_key = plan_cards_directive_key(_plan_cards_mode, st.messages)
    st._pinned_plan = stored_plan(st.session_id, st.owner) if (st.approved_plan or "").strip() else None
    if _in_guided_run(st):  # the run's own how-to says when to plan
        st._plan_cards_key = ""
    if st._plan_cards_key == "first" and st.session_id:
        try:
            from src.settings import wizards as _pf_wizards
            if _pf_wizards.state(st.owner, st.session_id) is not None:
                st._plan_cards_key = "big"
        except Exception:
            logger.debug("wizard state check failed", exc_info=True)
    if not st.plan_mode and (not st._interactive_chat_turn or _plan_cards_mode == "off"):
        st.disabled_tools.add("propose_plan")
    _native_terminal_turn = bool(
        isinstance(st.client_runtime_context, dict)
        and st.client_runtime_context.get("surface") == SURFACE_NATIVE
        and st.client_runtime_context.get("terminal_agent") is True)
    st._plan_first_writes_held = bool(
        st._interactive_chat_turn and not _native_terminal_turn
        and st._plan_cards_key == "first" and not st.plan_mode
        and not has_steps_to_do(st) and "propose_plan" not in st.disabled_tools
        and not _plan_checking(st) and not _start_gate_closed(st))
    st._plan_first_small_left = None
    st._plan_first_grew = False
    st._pf_counted = False
    st._plan_first_held_names = set()
    if st._plan_first_writes_held:
        try:
            from src.trust.security import PLAN_MODE_REVIEWED_TOOLS as _pm_shell, plan_mode_disabled_tools as _pm_disabled
            st._plan_first_held_names = set(_pm_disabled()) | set(_pm_shell)
        except Exception:
            st._plan_first_held_names = set()
    try:
        from src.agent.personas.handoff import auto_switch_mode as _persona_auto_switch_mode
        _persona_switch_on = _persona_auto_switch_mode() != "off"
    except Exception:
        _persona_switch_on = False
    if not st._interactive_chat_turn or not _persona_switch_on:
        st.disabled_tools.add("suggest_persona")
    if not st._interactive_chat_turn:
        st.disabled_tools.add("ask_lookout")
        st.disabled_tools.add("update_goal")


def setup_turn_intent(st):
    """Web scope, intent domains, relevant tools, skills and terminal runtime tool sets."""
    st._contextual_web_tool_followup = st._interactive_chat_turn and _has_recent_web_tool_context(st.messages)
    st._contextual_weather_status_followup = (st._interactive_chat_turn and
                                           _has_recent_web_tool_context(st.messages, names={"get_weather"}))
    st._web_search_user_text = st._last_user
    # Web off only when turn can't execute web tool.
    st._explicit_no_web_lookup = False
    _model_selection_turn = bool(st.turn_contract is not None and st.turn_contract.selection_mode == "model")
    _web_scope = (
        (lambda name: name in st.turn_contract.executable)
        if _model_selection_turn else (lambda name: st.turn_contract.permits(name))
    )
    if (
        st.turn_contract is not None
        and not _web_scope("web_search")
        and not _web_scope("web_fetch")
    ):
        st._explicit_no_web_lookup = True
    st._contextual_public_web_followup = st._contextual_web_tool_followup
    if st._explicit_no_web_lookup:
        st.disabled_tools.update(WEB_OFF_TOOLS)
    st._ody_qwen_finetune_model = _is_odysseus_qwen_model(st.model)
    st._qwen38_tool_router = _is_qwen38_tool_router(st.model)
    st._requested_temperature = st.temperature
    if st._ody_qwen_finetune_model:
        st.temperature = _ody_qwen_temperature_cap(st.temperature)
    if st._qwen38_tool_router:
        st.temperature = 0.0
        st.max_tokens = _qwen_tool_router_output_budget(st.max_tokens)
    _intent = _classify_agent_request(st.messages, st._last_user)
    _carried_tool_domains = _domain_tools_from_previous_assistant_turn(
        st.messages,
        st._last_user,
        history_session=st.history_session,
        allow_second_assistant=bool(_intent.get("continuation")),
    )
    if _carried_tool_domains:
        if "web" not in _carried_tool_domains:
            st._contextual_public_web_followup = False
            st._contextual_web_tool_followup = False
        _domains = set(_intent.get("domains") or set())
        _domains.update(_carried_tool_domains)
        _intent["domains"] = _domains
        _intent["low_signal"] = False
        _intent["continuation"] = True
        _intent["retrieval_query"] = (
            _recent_context_for_retrieval(st.messages, max_user=5, max_chars=1200)
            + "\n"
            + st._last_user
        ).strip()
        logger.info(
            "[agent-intent] carried previous tool domain(s) into next turn: %s",
            sorted(_carried_tool_domains),
        )
    if not _carried_tool_domains and st._contextual_web_tool_followup:
        _domains = set(_intent.get("domains") or set())
        _domains.discard("notes_calendar_tasks")
        _domains.add("web")
        _intent["domains"] = _domains
        _intent["low_signal"] = False
        _intent["continuation"] = True
        _intent["retrieval_query"] = (
            _recent_context_for_retrieval(st.messages, max_user=5, max_chars=1200)
            + "\n"
            + st._last_user
        ).strip()
        logger.info("[agent-intent] contextual web follow-up inherited web tool surface")
    if ("email" not in (_intent.get("domains") or set())
            and _has_recent_email_tool_context(st.messages, max_messages=2)):
        _domains = set(_intent.get("domains") or set())
        _domains.add("email")
        _intent["domains"] = _domains
        _intent["low_signal"] = False
        _intent["continuation"] = True
        _intent["retrieval_query"] = (
            _recent_context_for_retrieval(st.messages, max_user=5, max_chars=1200)
            + "\n"
            + st._last_user
        ).strip()
        logger.info("[agent-intent] recent email tool turn kept email tool surface")
    st._low_signal_turn = bool(_intent.get("low_signal"))
    _client_active_skills = bool(
        isinstance(st.client_runtime_context, dict)
        and isinstance(st.client_runtime_context.get("active_skills"), (list, tuple, set))
        and st.client_runtime_context.get("active_skills")
    )
    st._matched_skill_turn = bool(
        st._low_signal_turn
        and _has_matching_skill_for_turn(
            st._last_user,
            owner=st.owner,
            history_session=st.history_session,
            available_toolsets=set(known_tool_names()) - set(st.disabled_tools or []),
        )
    )
    st._terminal_agent_mode = bool(
        isinstance(st.client_runtime_context, dict)
        and st.client_runtime_context.get("terminal_agent", st.client_runtime_context.get("terminalAgent"))
    )
    _existing_conversation = _user_turn_count(st.messages) > 1
    st._active_document_relevant = _turn_targets_active_document(_intent, st._last_user, st.active_document)
    _active_document_present = st.active_document is not None
    st._active_document_mutation_turn = _active_document_mutation_requires_tool(
        st._last_user,
        st.active_document,
        st.relevant_tools,
    )
    st._prompt_active_document = st.active_document if _active_document_present else None
    st._retrieval_query = str(_intent.get("retrieval_query") or st._last_user)
    from src.agent.helper_work import incognito
    _private = incognito({"client_runtime_context": st.client_runtime_context})
    logger.info(
        "[agent-intent] latest=%r continuation=%s low_signal=%s domains=%s active_doc_relevant=%s retrieval_query=%r",
        "" if _private else st._last_user[:120],
        bool(_intent.get("continuation")),
        st._low_signal_turn,
        sorted(_intent.get("domains") or []),
        st._active_document_relevant,
        "" if _private else st._retrieval_query[:200],
    )
    if st._low_signal_turn and _existing_conversation:
        logger.info(
            "[agent] keeping contextual path for low-signal turn in existing conversation latest=%r",
            "" if _private else st._last_user[:80],
        )
    st._mcp_disabled_map = _load_mcp_disabled_map() if st.mcp_mgr else {}

    st._mcp_block_q = ()
    if st.plan_mode and st.mcp_mgr and _mode_hidden(st) == st._mode_denied:
        _mcp_block_map, st._mcp_block_q = st.mcp_mgr.plan_mode_blocked_mcp()
        for _sid, _names in _mcp_block_map.items():
            st._mcp_disabled_map.setdefault(_sid, set()).update(_names)
        st.disabled_tools.update(st._mcp_block_q)
    st.prep_timings["request_setup"] = time.time() - st._t0

    # RAG selection; caller's set wins.
    st._relevant_tools = st.relevant_tools
    st._t1 = time.time()
    if st._relevant_tools:
        logger.info(f"[tool-rag] Using caller-provided relevant_tools ({len(st._relevant_tools)} tools)")

    if st._relevant_tools is not None and _active_document_present:
        st._relevant_tools.update({"edit_document", "update_document", "suggest_document"})

    if not st.guide_only and st.uploaded_files and not (st._inventory_menu and st._relevant_tools is None):
        if st._relevant_tools is None:
            from src.tools.index import ALWAYS_AVAILABLE
            st._relevant_tools = set(ALWAYS_AVAILABLE)
        st._relevant_tools.update({"read_file", "grep", "ls", "manage_documents"})

    st._exact_forced_native_chain = False
    if not st.guide_only and st.forced_tools:
        st.forced_set = {t for t in st.forced_tools if t not in st.disabled_tools}
        st._exact_forced_native_chain = bool(
            {"write_file", "read_file"}.issubset(st.forced_set)
            and st.forced_set.intersection({"inspect_media", "extract_text"})
            and st.forced_set.issubset(
                {"inspect_media", "extract_text", "write_file", "read_file"}
            )
        )
        if st._exact_forced_native_chain:
            st._relevant_tools = set(st.forced_set)
            st._base_relevant_tools = set(st.forced_set)
            logger.info(
                "[agent-intent] clamped explicit native evidence/artifact chain=%s",
                sorted(st.forced_set),
            )
        elif st._relevant_tools is None and not st._inventory_menu:
            from src.tools.index import ALWAYS_AVAILABLE
            st._relevant_tools = set(ALWAYS_AVAILABLE)
        if not st._exact_forced_native_chain and st._relevant_tools is not None:
            st._relevant_tools.update(st.forced_set)

    if (
        not st.guide_only
        and st._relevant_tools is not None
        and (not st._low_signal_turn or st._matched_skill_turn)
    ):
        try:
            from src.skills.store import SkillsManager
            from src.constants import DATA_DIR
            _skills_on = not st.suppress_skills
            try:
                from src.settings.routes.prefs import _load_for_user as _load_prefs
                _skills_on = (not st.suppress_skills and
                    (_load_prefs(st.owner) or {}).get("skills_enabled", True)
                    and getattr(st.history_session, "skill_injection_enabled", True) is not False
                )
            except Exception:
                pass
            _sm = SkillsManager(DATA_DIR)
            _owner_skills = _sm.load(owner=st.owner) if _skills_on else []
            if _owner_skills:
                st._relevant_tools.add("manage_skills")
                if st._last_user:
                    _known = known_tool_names()
                    try:
                        _widen_prefs = _load_prefs(st.owner) or {}
                    except Exception:
                        _widen_prefs = {"auto_approve_skills": False}
                    from src.skills.injection import select as _howto_select
                    for _sk in _howto_select(
                        _sm, st._last_user, _owner_skills, _widen_prefs,
                        available_toolsets=(set(_known) - set(st.disabled_tools or [])),
                    ):
                        st._relevant_tools.update(
                            t for t in (_sk.get("requires_toolsets") or [])
                            if t in _known
                        )
        except Exception as _e:
            logger.debug(f"[tool-rag] skill-aware tool include skipped: {_e}")

    st._intent_domains = (
        _contract_prompt_domains(st.turn_contract)
        if st.turn_contract is not None else set(_intent.get("domains") or set())
    )
    if st.turn_contract is not None:
        _intent["domains"] = set(st._intent_domains)
    st._base_relevant_tools = None if st._relevant_tools is None else set(st._relevant_tools)
    st._native_terminal_runtime = bool(
        isinstance(st.client_runtime_context, dict)
        and str(st.client_runtime_context.get("surface") or "") == SURFACE_NATIVE
        and st.client_runtime_context.get("terminal_agent") is True
    )
    if st._native_terminal_runtime and not st.plan_mode and not st.guide_only:
        _native_workspace_tools = set(_BACKEND_LOCAL_COMPUTER_TOOLS)
        _native_workspace_tools.add("manage_bg_jobs")
        _native_reenabled_tools = set(_native_workspace_tools) - st._caller_hard_denials
        st.public_blocked_tools.difference_update(_native_reenabled_tools)
        st.disabled_tools.difference_update(_native_reenabled_tools)
        st._caller_disabled_tools.difference_update(_native_reenabled_tools)
        if st.tool_policy and not st.tool_policy.block_all_tool_calls:
            st.tool_policy = replace(
                st.tool_policy,
                disabled_tools=frozenset(
                    set(st.tool_policy.disabled_tools) - _native_reenabled_tools
                ),
                hidden_tools=frozenset(
                    set(st.tool_policy.hidden_tools) - _native_reenabled_tools
                ),
            )
        logger.info(
            "[agent-intent] native terminal sandbox re-enabled workspace tools=%s",
            sorted(_native_reenabled_tools),
        )
    if (
        st._native_terminal_runtime
        and st._base_relevant_tools is not None
    ):
        # Native runtimes use own workspace, never TUI host bridge.
        st._base_relevant_tools.discard("host_shell")
    if st._inventory_menu and not st._has_tui_host_bridge and not any(
            s["function"]["name"] == "host_shell" for s in st.normalized_external_tool_schemas):
        st.disabled_tools.add("host_shell")
    if st._has_tui_host_bridge and not (st._inventory_menu and st._base_relevant_tools is None):
        if st._base_relevant_tools is None:
            from src.tools.index import ALWAYS_AVAILABLE
            st._base_relevant_tools = set(ALWAYS_AVAILABLE)
        st._base_relevant_tools.add("host_shell")
    elif (
        isinstance(st.client_runtime_context, dict)
        and str(st.client_runtime_context.get("surface") or "") == SURFACE_TUI
        and st._base_relevant_tools is not None
    ):
        st._base_relevant_tools.discard("host_shell")
    st._base_relevant_tools = _route_tui_local_workspace_tools(
        st._base_relevant_tools,
        client_runtime_context=st.client_runtime_context,
        text=st._retrieval_query or st._last_user,
        workspace=st.workspace,
    )
    st._base_relevant_tools = _strip_workspace_tools_for_sft(
        st._base_relevant_tools, st.owner, st.client_runtime_context
    )
    st._runtime_skill_tools = set()


    st._artifact_creation_requested = False
    st._source_media_extraction_requested = False
    st._native_artifact_runtime = False
    st._workspace_artifacts = []
    st._local_media_files = []
    st._artifact_readback_target = None


def setup_tool_routing(st):
    """Route relevant tools, TUI local execution, router and document tool narrowing."""
    def _route_relevant_tools(candidate_model: str):
        if st.turn_contract is not None:
            return set(st.turn_contract.offered)
        route_tools = None if st._base_relevant_tools is None else set(st._base_relevant_tools)
        if st._explicit_no_web_lookup:
            if route_tools is None:
                route_tools = set()
            route_tools.difference_update(WEB_OFF_TOOLS)
            route_tools = _route_tui_local_workspace_tools(
                route_tools,
                client_runtime_context=st.client_runtime_context,
                text=st._retrieval_query or st._last_user,
                workspace=st.workspace,
            )
            return _strip_workspace_tools_for_sft(
                route_tools, st.owner, st.client_runtime_context
            )
        route_tools = _route_tui_local_workspace_tools(
            route_tools,
            client_runtime_context=st.client_runtime_context,
            text=st._retrieval_query or st._last_user,
            workspace=st.workspace,
        )
        if st._inventory_menu and route_tools is None:
            return None
        if st.workspace and _native_local_media_inputs(st._last_user, st.client_runtime_context):
            if route_tools is None:
                route_tools = set()
            _local_pdf_input = any(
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
            if _local_pdf_input and st._artifact_creation_requested:
                _local_media_tools.discard("bash")
            if _local_pdf_input:
                _local_media_tools.add("web_fetch")
            route_tools.update(_local_media_tools - set(st.disabled_tools))
            if (
                not re.search(r"https?://", st._last_user, re.IGNORECASE)
                and not _local_media_needs_web_lookup(st._last_user)
            ):
                _irrelevant_local_media_web_tools = set(WEB_TOOL_NAMES) | {
                    "youtube_tool"
                }
                if _local_pdf_input:
                    _irrelevant_local_media_web_tools.discard("web_fetch")
                route_tools.difference_update(_irrelevant_local_media_web_tools)
            if st._source_media_extraction_requested:
                route_tools.difference_update({
                    "python", "bash", "host_shell", "write_file", "edit_file",
                    "apply_patch", "generate_image", "edit_image", *VISUAL_MAKE_TOOLS,
                })
        return _strip_workspace_tools_for_sft(
            route_tools, st.owner, st.client_runtime_context
        )
    st._route_relevant_tools = _route_relevant_tools

    st._ody_qwen_finetune_model = st._ody_qwen_finetune_model and not st._qwen38_tool_router
    st._relevant_tools = st._route_relevant_tools(st.model)
    st._relevant_tools = _strip_workspace_tools_for_sft(
        st._relevant_tools, st.owner, st.client_runtime_context
    )
    st._local_media_turn = bool(
        st.workspace and _native_local_media_inputs(st._last_user, st.client_runtime_context)
    )
    _tui_turn_text = str(st._last_user or "").strip() or str(st._retrieval_query or "")
    st._tui_local_execution_turn = st.turn_contract is None and _tui_local_tool_constrained_turn(
        _tui_turn_text,
        workspace=st.workspace,
        client_runtime_context=st.client_runtime_context,
    )
    if st._tui_local_execution_turn:
        st._relevant_tools = _route_tui_local_workspace_tools(
            st._relevant_tools,
            client_runtime_context=st.client_runtime_context,
            text=_tui_turn_text,
            workspace=st.workspace,
        )
    st._tui_local_network_turn = _tui_local_workspace_turn(
        _tui_turn_text,
        workspace=st.workspace,
        client_runtime_context=st.client_runtime_context,
    ) and bool(_LOCAL_NETWORK_REFERENCE_RE.search(_tui_turn_text))
    st._tui_local_inspection_turn = (
        not st._tui_local_network_turn
        and _tui_local_workspace_turn(
            _tui_turn_text,
            workspace=st.workspace,
            client_runtime_context=st.client_runtime_context,
        )
        and _tui_read_only_inspection_turn(_tui_turn_text)
    )
    st._local_allowed_tools = set()
    if st._tui_local_execution_turn:
        st._local_allowed_tools = set(st._relevant_tools or ())
        st._local_allowed_tools.update({"host_shell", "ask_user", *PLAN_TOOLS})
        try:
            st.disabled_tools.update(
                set(known_tool_names()) - st._local_allowed_tools
            )
            st.disabled_tools.difference_update(st._local_allowed_tools)
            if st.tool_policy and not st.tool_policy.block_all_tool_calls:
                st.tool_policy = replace(
                    st.tool_policy,
                    disabled_tools=frozenset(
                        set(st.tool_policy.disabled_tools) - st._local_allowed_tools
                    ),
                    hidden_tools=frozenset(
                        set(st.tool_policy.hidden_tools) - st._local_allowed_tools
                    ),
                )
        except Exception:
            st.disabled_tools.update(
                schema.get("function", {}).get("name")
                for schema in FUNCTION_TOOL_SCHEMAS
                if schema.get("function", {}).get("name") not in st._local_allowed_tools
            )
            st.disabled_tools.difference_update(st._local_allowed_tools)
            if st.tool_policy and not st.tool_policy.block_all_tool_calls:
                st.tool_policy = replace(
                    st.tool_policy,
                    disabled_tools=frozenset(
                        set(st.tool_policy.disabled_tools) - st._local_allowed_tools
                    ),
                    hidden_tools=frozenset(
                        set(st.tool_policy.hidden_tools) - st._local_allowed_tools
                    ),
                )
        logger.info(
            "[agent-intent] TUI local execution allowlist=%s",
            sorted(st._local_allowed_tools),
        )
        st._caller_disabled_tools.difference_update(st._local_allowed_tools)
    if st._qwen38_tool_router and st._relevant_tools is not None and not st.guide_only:
        _router_allowed_policy_names = set()
        for _tool in st._relevant_tools:
            _router_allowed_policy_names.update(email_tool_policy_names(_tool))
        # Never re-enable caller's denials (Web toggle, disabled tools).
        _router_allowed_policy_names -= st._caller_hard_denials
        st.disabled_tools.difference_update(_router_allowed_policy_names)
        if st.tool_policy and not st.tool_policy.block_all_tool_calls:
            st.tool_policy = replace(
                st.tool_policy,
                disabled_tools=frozenset(
                    set(st.tool_policy.disabled_tools) - _router_allowed_policy_names
                ),
                hidden_tools=frozenset(
                    set(st.tool_policy.hidden_tools) - _router_allowed_policy_names
                ),
            )
        logger.info("[agent-intent] qwen tool-router tool surface=%s", sorted(st._relevant_tools))

    if (
        st._relevant_tools is not None
        and st._active_document_relevant
        and "files" not in st._intent_domains
        and not st.uploaded_files
        and not st.workspace
    ):
        _doc_irrelevant_file_tools = {
            "append_file",
            "bash",
            "edit_file",
            "glob",
            "grep",
            "ls",
            "read_file",
            "replace_file",
            "run_shell",
            "write_file",
        }
        if st._base_relevant_tools is not None:
            st._base_relevant_tools.difference_update(_doc_irrelevant_file_tools)
        _removed_doc_file_tools = sorted(st._relevant_tools & _doc_irrelevant_file_tools)
        if _removed_doc_file_tools:
            st._relevant_tools.difference_update(_doc_irrelevant_file_tools)
            logger.info(
                "[agent-intent] active document turn removed file tools=%s",
                _removed_doc_file_tools,
            )

    st._relevant_tools, st._base_relevant_tools, st.tool_policy = (
        _enforce_caller_disabled_tool_policy(
            set(st._caller_disabled_tools) | st._caller_hard_denials,
            st.disabled_tools,
            st._relevant_tools,
            st._base_relevant_tools,
            st.tool_policy,
        )
    )


    # Environment-declared tools never erased.
    if st.normalized_external_tool_schemas and not st.guide_only:
        declared_names = {
            schema["function"]["name"]
            for schema in st.normalized_external_tool_schemas
            if schema["function"]["name"] not in st.disabled_tools
        }
        if st._relevant_tools is None:
            st._relevant_tools = set()
        st._relevant_tools.update(declared_names)
        if st._base_relevant_tools is None:
            st._base_relevant_tools = set()
        st._base_relevant_tools.update(declared_names)

    if st._exact_forced_native_chain:
        st._relevant_tools = set(st.forced_set)
        st._base_relevant_tools = set(st.forced_set)

    st._hard_blocked_tools = set(st.public_blocked_tools) | st._caller_disabled_tools | st._caller_hard_denials


def _start_gate_closed(st) -> bool:
    """A plan of this chat waits for Start: its gate refuses changes, plan-first holds none."""
    from src.plans import start_gate
    try:
        return bool(start_gate.closed(st.session_id))
    except Exception:
        return False


def _in_guided_run(st) -> bool:
    from src.projects import guided
    try:
        return guided.live(st.session_id) is not None
    except Exception:
        return False


def _plan_checking(st) -> bool:
    """The chat's plan waits on its check turn (read-only by authority; no plan-first hold)."""
    if not st.session_id:
        return False
    try:
        from src.plans import store as plans_store
        return plans_store.verifying_plan(st.owner, st.session_id) is not None
    except Exception:  # noqa: BLE001
        return False


def setup_tool_floor(st):
    """Contract and artifact tool floors, local media, low-signal turns."""
    st._model_runtime_denials = None
    if st.turn_contract is not None and st.turn_contract.selection_mode == "model":
        st._model_runtime_denials = set(st._hard_blocked_tools) | set(st._mcp_block_q)
        if st._local_allowed_tools:
            st._model_runtime_denials |= set(st.disabled_tools) - st._local_allowed_tools
        st.turn_contract.withhold(st._model_runtime_denials)
        if st.uploaded_files and not st.guide_only:
            st.turn_contract.grant(["read_file"])

    # Stable general surface; RAG may add, never drop. Hard policy wins.
    if (
        not st.guide_only
        and st._relevant_tools is not None
        and not st._exact_forced_native_chain
    ):
        from src.tools.turn_contract import CONTRACT_CORE_TOOLS
        _core_agent_tools = set(CONTRACT_CORE_TOOLS)
        _known_schema_names = {
            schema.get("function", {}).get("name") or schema.get("name")
            for schema in FUNCTION_TOOL_SCHEMAS
        }
        _core_agent_tools.difference_update(st._hard_blocked_tools)
        st._relevant_tools.update(_core_agent_tools)
        if st._base_relevant_tools is None:
            st._base_relevant_tools = set(_core_agent_tools)
        else:
            st._base_relevant_tools.update(_core_agent_tools)

        st._native_artifact_runtime = bool(
            isinstance(st.client_runtime_context, dict)
            and str(st.client_runtime_context.get("surface") or "") == SURFACE_NATIVE
            and st.client_runtime_context.get("terminal_agent") is True
        )
        _declared_native_artifacts = []
        if st._native_artifact_runtime and isinstance(st.client_runtime_context, dict):
            _native_completion = st.client_runtime_context.get("completion_requirements")
            if isinstance(_native_completion, dict):
                _declared_native_artifacts = [
                    str(path).strip()
                    for path in (_native_completion.get("required_artifacts") or [])
                    if isinstance(path, str)
                    and path.startswith("/workspace/")
                    and not path.startswith("/workspace/fixtures/")
                ]
        st._workspace_artifacts = list(dict.fromkeys(
            [
                path for path in _explicit_workspace_files(st._last_user)
                if path.startswith("/workspace/")
                and not path.startswith("/workspace/fixtures/")
            ]
            + _declared_native_artifacts
        ))
        st._artifact_readback_target = (
            _declared_native_artifacts[0] if _declared_native_artifacts
            else (st._workspace_artifacts[-1] if st._workspace_artifacts else None)
        )
        st._artifact_creation_requested = bool(
            (st.workspace or st._native_artifact_runtime)
            and st._workspace_artifacts
            and (
                bool(_declared_native_artifacts)
                or re.search(
                r"(?:\b(?:create|generate|save|write|render|export|produce|build|make)\b|"
                r"创建|生成|保存|写入|写在|输出|放进|制作|截取|剪辑|拼接|导出)",
                st._last_user,
                re.IGNORECASE,
                )
            )
        )
        if st._artifact_creation_requested:
            _artifact_tools = {
                "python", "write_file", "read_file", "ls", "grep", "glob"
            } - st._hard_blocked_tools - set(st.disabled_tools)
            if (
                _mentions_workspace_script(st._last_user)
                or (
                    len(st._workspace_artifacts) >= 2
                    and any(Path(path).suffix.casefold() in {".csv", ".json", ".xlsx"} for path in st._workspace_artifacts)
                    and any(Path(path).suffix.casefold() in {".png", ".jpg", ".jpeg", ".svg", ".pdf"} for path in st._workspace_artifacts)
                )
            ):
                _artifact_tools.add("bash")
            _named_online_document = bool(re.search(
                r"https?://|\bPDFs?\b|\b(?:paper|report|study)\b[\s\S]{0,240}"
                r"\b(?:table|benchmark|extract|scores?|metrics?)\b",
                st._last_user,
                re.IGNORECASE,
            ))
            if _named_online_document:
                _artifact_tools.update(
                    {"web_search", "web_fetch"}
                    - st._hard_blocked_tools
                    - set(st.disabled_tools)
                )
            st._relevant_tools.update(_artifact_tools)
            st._base_relevant_tools.update(_artifact_tools)
            logger.info(
                "[agent-intent] explicit workspace artifacts=%s enforced tools=%s",
                st._workspace_artifacts,
                sorted(_artifact_tools),
            )
            if _named_online_document:
                if (
                    re.search(r"https?://", st._last_user, re.IGNORECASE)
                    and "bash" not in _artifact_tools
                ):
                    st._relevant_tools.discard("bash")
                    st._base_relevant_tools.discard("bash")
                    logger.info(
                        "[agent-intent] URL-backed document artifact task prefers structured tools (combined web artifact task prefers structured tools); bash hidden"
                    )
                elif re.search(r"https?://", st._last_user, re.IGNORECASE):
                    logger.info(
                        "[agent-intent] URL-backed multi-artifact workflow retains bash for local execution"
                    )

        st._local_media_files = _native_local_media_inputs(
            st._last_user, st.client_runtime_context
        )
        st._source_media_extraction_requested = bool(
            st._local_media_files
            and _direct_source_media_extraction_requested(
                st._last_user,
                st._workspace_artifacts,
            )
        )
        if st._source_media_extraction_requested:
            st.client_runtime_context = dict(st.client_runtime_context or {})
            st.client_runtime_context["media_caption_allowed"] = (
                _visible_media_caption_requested(st._last_user)
            )
        if st.workspace and st._local_media_files:
            _local_pdf_input = any(
                Path(path).suffix.casefold() == ".pdf"
                for path in st._local_media_files
            )
            _ocr_requested = _visual_text_extraction_requested(st._last_user)
            _local_media_tools = (
                {"extract_text"}
                if _ocr_requested
                else {"inspect_media", "transcribe_media", "bash", "read_file", "ls"}
            ) - st._hard_blocked_tools - set(st.disabled_tools)
            if _local_pdf_input and st._artifact_creation_requested:
                _local_media_tools.discard("bash")
            if _local_pdf_input and "web_fetch" not in st._hard_blocked_tools and "web_fetch" not in st.disabled_tools:
                _local_media_tools.add("web_fetch")
            st._relevant_tools.update(_local_media_tools)
            st._base_relevant_tools.update(_local_media_tools)
            if st._source_media_extraction_requested:
                _non_provenance_tools = {
                    "python", "bash", "host_shell", "write_file", "edit_file",
                    "apply_patch", "generate_image", "edit_image", *VISUAL_MAKE_TOOLS,
                }
                st._relevant_tools.difference_update(_non_provenance_tools)
                st._base_relevant_tools.difference_update(_non_provenance_tools)
                _local_media_tools.difference_update(_non_provenance_tools)
            if (
                not re.search(r"https?://", st._last_user, re.IGNORECASE)
                and not _local_media_needs_web_lookup(st._last_user)
            ):
                _irrelevant_web_tools = set(WEB_TOOL_NAMES) | {
                    "youtube_tool"
                }
                if _local_pdf_input:
                    _irrelevant_web_tools.discard("web_fetch")
                st._relevant_tools.difference_update(_irrelevant_web_tools)
                st._base_relevant_tools.difference_update(_irrelevant_web_tools)
            logger.info(
                "[agent-intent] explicit local media=%s enforced tools=%s",
                st._local_media_files,
                sorted(_local_media_tools),
            )
        logger.info("[agent-intent] enforced core agent tool floor=%s", sorted(_core_agent_tools))

    if st._low_signal_turn and not st.workspace and not st._terminal_agent_mode and st._relevant_tools is not None:
        st._relevant_tools.difference_update(_DOMAIN_TOOL_MAP["files"])
        if st._base_relevant_tools is not None:
            st._base_relevant_tools.difference_update(_DOMAIN_TOOL_MAP["files"])

    if st._caller_relevant_tools is not None and _in_automation_run():
        _automation_exact = (set(st._caller_relevant_tools) | AUTOMATION_RUN_TOOLS) - {"ask_user"} - set(st.disabled_tools)
        st._relevant_tools = set(_automation_exact)
        st._base_relevant_tools = set(_automation_exact)

    if st._relevant_tools is not None:
        logger.info("[agent-intent] selected_tools=%s", sorted(st._relevant_tools)[:50])

    st.prep_timings["tool_selection"] = time.time() - st._t1

    st._t2 = time.time()
    st._route_context_lengths = {}


def setup_trim_closure(st):
    """Define the route request trimmer."""
    def _trim_route_request_messages(candidate_url, candidate_model, route_messages):
        """Candidate route's own context budget for its request."""

        def _without_protection(items):
            return [{k: v for k, v in message.items() if k != "_protected"} for message in items]

        try:
            from src.agent.context.compactor import trim_for_context
            from src.models.context import budget_context_for_model

            candidate_context = budget_context_for_model(
                candidate_url,
                candidate_model,
                fallback=st.context_length,
            )
            # Never budget above endpoint-reported limit.
            try:
                runtime_context_window = int(
                    (st.client_runtime_context or {}).get("model_context_window") or 0
                )
            except (AttributeError, TypeError, ValueError):
                runtime_context_window = 0
            if runtime_context_window > 0:
                candidate_context = (
                    min(candidate_context, runtime_context_window)
                    if candidate_context > 0
                    else runtime_context_window
                )
            st._route_context_lengths[(candidate_url, candidate_model)] = candidate_context
            from src.agent.context import settings as _ctx_settings
            _budget = _ctx_settings.input_budget(
                candidate_context, min(max(st.max_tokens or 1024, 512), 2048))
            if _budget["mode"] == "off":
                return _without_protection(route_messages)
            before_trim_tokens = estimate_tokens(route_messages)
            trim_window, reserve_tokens = _budget["trim_window"], _budget["reserve"]
            # Window unknown -> budget is history room; fixed parts on top, never cut.
            keep_fixed = bool(_budget.get("keep_fixed"))
            from src.agent.context.compactor import fixed_tokens
            if keep_fixed:
                trim_window += fixed_tokens(route_messages)
            from src.agent.context.compactor import deep_trim_window, held_cut, remember_cut
            _hold_key = (str(candidate_model or ""), candidate_context)
            _extended = held_cut(st._trim_holds, _hold_key, route_messages, trim_window - reserve_tokens)
            if _extended is not None:
                return _without_protection(_extended)
            _deep_window = deep_trim_window(before_trim_tokens, trim_window, reserve_tokens, candidate_context)
            trimmed_messages = trim_for_context(
                route_messages,
                _deep_window,
                reserve_tokens=reserve_tokens,
                keep_fixed=keep_fixed,
            )
            if (
                not keep_fixed
                and _ctx_settings.flag("context_skills_pointer")
                and any(isinstance(m, dict) and m.get("_skills_pointer") for m in route_messages)
                and not any(isinstance(m, dict) and m.get("_skills_pointer") for m in trimmed_messages)
            ):
                trimmed_messages = trim_for_context(
                    [
                        {**m["_skills_pointer"], "_protected": True}
                        if isinstance(m, dict) and m.get("_skills_pointer") else m
                        for m in route_messages
                    ],
                    _deep_window,
                    reserve_tokens=reserve_tokens,
                )
            # Invariant: trimming never drops the direct request.
            _trimmed_direct_user_texts = {
                _message_content_text(message).strip()
                for message in trimmed_messages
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
            if st._last_user_full.strip() and st._last_user_full.strip() not in _trimmed_direct_user_texts:
                logger.warning(
                    "[agent-context] final trimmed request lost direct user turn; restoring it before provider call: %r",
                    st._last_user_full[:160],
                )
                _trimmed_visual_evidence = [
                    message
                    for message in trimmed_messages
                    if (
                        isinstance(message, dict)
                        and message.get("role") == "user"
                        and (message.get("metadata") or {}).get("source")
                        == "tool visual evidence"
                    )
                ]
                trimmed_messages = [
                    message for message in trimmed_messages
                    if not (
                        isinstance(message, dict)
                        and message.get("role") == "user"
                        and (message.get("metadata") or {}).get("trusted") is False
                        and (message.get("metadata") or {}).get("source")
                    )
                ] + [
                    {"role": "user", "content": st._last_user_full},
                    *_trimmed_visual_evidence,
                ]
            after_trim_tokens = estimate_tokens(trimmed_messages)
            remember_cut(st._trim_holds, _hold_key, route_messages, trimmed_messages)
            if after_trim_tokens < before_trim_tokens:
                logger.info(
                    "[agent] soft-trimmed route model=%s context: %s -> %s tokens "
                    "(budget=%s, reserve=%s)",
                    candidate_model,
                    before_trim_tokens,
                    after_trim_tokens,
                    trim_window,
                    reserve_tokens,
                )
            return _without_protection(trimmed_messages)
        except Exception as e:
            logger.warning(
                "[agent] Soft context trim skipped for route model=%s: %s",
                candidate_model,
                e,
            )
            return _without_protection(route_messages)
    st._trim_holds = {}
    st._trim_route_request_messages = _trim_route_request_messages
