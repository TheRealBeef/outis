"""Tool dispatch for one round: per-call preparation, gates, review and execution."""

import asyncio
import contextlib
import json
import logging
import re
from core.jsonutil import loads_or
from core.sse import format_sse
from src.agent import helper_guard
from src.agent.draft_cards import cards as _draft_cards
from src.agent.loop_artifacts import (
    _record_successful_workspace_mutation, _redundant_read_should_block, _workspace_inspection_tool_block,
    _workspace_mutation_tool_block,
)
from src.agent.loop_common import (
    _autonomy_denies_holds, _autonomy_hold_origin, _bind_delegate_run, _consume_approved_pair,
    _tui_host_command_text,
)
from src.agent.loop_evidence_requests import _LOCAL_MEDIA_EVIDENCE_TOOLS
from src.agent.loop_plan import PLAN_FIRST_SMALL_CHANGES
from src.agent.loop_reply_text import _document_stream_events
from src.agent.loop_requests import (
    _is_host_bridge_failure_result, _normalize_incomplete_shell_artifact_result,
    _tui_bounded_host_read_command, _TUI_BRIDGE_TOOL_NAMES, _tui_broad_host_read_reason,
    _TUI_LOCAL_INSPECTION_TOOL_CALL_CAP, _TUI_LOCAL_NETWORK_TOOL_CALL_CAP, _tui_normalize_pytest_command,
    _tui_normalize_workspace_host_command,
)
from src.agent.loop_results import _local_media_discovery_call_allowed, _resolved_tool_call_id
from src.agent.loop_summaries import (
    _document_action_of, _document_list_summary_from_tool_output,
    _memory_list_summary_from_tool_output,
)
from src.agent.loop_tool_surface import _contract_mutation_signature, _tool_rejection_reason
from src.agent.loop_turn_approval import note_approved_call
from src.agent.loop_turn_state import BREAK
from src.agent.loop_turn_tools_after import tool_result_events, tool_result_followups, tool_terminal_shortcuts
from src.agent.loop_web import (
    _normalize_native_tool_shell_wrapper, _official_website_answer_from_search, _tool_call_signature,
    _web_evidence_text, _web_search_query_from_block,
)
from src.tools.approvals import document_content_digest, tool_approval_store
from src.tools.execution import execute_tool_block
from src.tools.parsing import strip_angle_tags
from src.tools.runtime.authority import ExactOperation, active_request_authority
from src.tools.runtime.journal import execute_action, propose_action
from src.trust.capabilities import capabilities_for_action, tool_result_is_successful
from src.agent.loop_plan import plan_retry_after_call
from src.trust.security import email_tool_policy_names

logger = logging.getLogger("src.agent.loop")
# plan-first never counts or holds these (bookkeeping, questions, cards)
from src.constants import PLAN_TOOLS as _PLAN_TOOLS  # noqa: E402
_PF_NEVER_HELD = frozenset({"propose_plan", "ask_user", "request_tools", "schedule_wakeup", "update_goal",
                            "ask_main"}) | _PLAN_TOOLS


async def _suggest_type(st) -> str:
    """A plan or a research run called in a chat the user keeps on another type: offered to them with a button."""
    to = {"propose_plan": "plan", "trigger_research": "research"}.get(st.block.tool_type)
    if not to:
        return ""
    from src.plans import chat_type
    from src.tools.utils import tool_args
    try:
        args = tool_args(st.block.content)
    except ValueError:
        args = {}
    text = str((args.get("goal") or args.get("title") if to == "plan" else args.get("topic") or args.get("query")) or "")
    event = await asyncio.to_thread(chat_type.suggest, st.session_id, st.owner, to, text)
    if not event:
        return ""
    st.result["chat_type"] = event
    return "The user was offered the other type with a button."


async def run_tool_blocks(st):
    """Run each tool block of the round."""
    if st.keeper is not None and st.tool_blocks:
        await st.keeper.calls(st)
    for st.i, st.block in enumerate(st.tool_blocks):
        async with contextlib.aclosing(tool_prepare_call(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(BREAK):
            break
        async with contextlib.aclosing(tool_gate_and_run(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.keeper is not None and st.keeper.card is not None and _held_card(st):
            async with contextlib.aclosing(helper_card_wait(st)) as _phase:
                async for _frame in _phase:
                    yield _frame

        async with contextlib.aclosing(tool_record_result(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        async with contextlib.aclosing(tool_result_followups(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(BREAK):
            break
        async with contextlib.aclosing(tool_terminal_shortcuts(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.take_flow(BREAK):
            break

        async with contextlib.aclosing(tool_result_events(st)) as _phase:
            async for _frame in _phase:
                yield _frame
        if st.keeper is not None:
            await st.keeper.call_done(st, st.i)
        if st.take_flow(BREAK):
            break


def _held_card(st) -> dict:
    """Approval card the call just ended on, {} when none."""
    card = st.result.get("ask_user") if isinstance(st.result, dict) else None
    return card if isinstance(card, dict) and card.get("approval_id") else {}


async def helper_card_wait(st):
    """A helper's held call waits here, in place: approved = it runs now, denied = the model reads why. The
    request before and after the wait is the same conversation."""
    card = _held_card(st)
    await st.keeper.call_state(st.i, "card")
    yield format_sse({"type": "tool_output", "tool": st.block.tool_type, "command": st.cmd_display,
                      "round": st.round_num, "ask_user": card, "waiting": True})
    exact, why = await st.keeper.card(st, card)
    if exact is None:
        st.desc = f"{st.block.tool_type}: DENIED"
        st.result = {"error": why, "exit_code": 1, "blocked": True, "policy": "helper_approval"}
        return
    if exact.allow_remaining_actions:
        st.run_security.approval_gate_bypassed = True
    await note_approved_call(st, exact.pending)
    st.helper_approval = exact
    try:
        async with contextlib.aclosing(tool_execute(st)) as _phase:
            async for _frame in _phase:
                yield _frame
    finally:
        st.helper_approval = None


async def tool_prepare_call(st):
    """Tool call: arguments, notes/documents shapes, gates."""
    native_call = st.converted_calls[st.i] if st.i < len(st.converted_calls) else None
    st.tool_call_id = _resolved_tool_call_id(
        native_call,
        session_id=str(st.session_id or ""),
        round_num=st.round_num,
        tool_index=st.i,
        tool_name=st.block.tool_type,
    )
    st._runtime_action = propose_action(st.block, st.tool_call_id, native_call)
    st._call_signature = _tool_call_signature(st.block.tool_type, st.block.content)
    st._previous_failure = st._failed_call_history.get(st._call_signature)
    st._blocked_failed_retry = bool(
        st._terminal_completion_contract
        and st._previous_failure
        and st._previous_failure.get("mutation_epoch") == st._workspace_mutation_epoch
    )
    st._previous_successful_read = st._successful_read_call_history.get(st._call_signature)
    st._blocked_redundant_read = _redundant_read_should_block(
        st._previous_successful_read,
        st.block,
        st._workspace_mutation_epoch,
    )
    if st.max_tool_calls > 0 and st.total_tool_calls >= st.max_tool_calls:
        if st._runtime_action is not None:
            st._runtime_action.finish({'blocked': True, 'exit_code': 1, 'error': 'tool budget exceeded'})
        yield format_sse({"type": "budget_exceeded", "limit": st.max_tool_calls, "used": st.total_tool_calls})
        st.budget_hit = True
        st.flow = BREAK
        return
    if (
        st._tui_local_network_turn
        and (
            st.total_tool_calls >= _TUI_LOCAL_NETWORK_TOOL_CALL_CAP
            or st._tui_local_network_completed
        )
    ):
        st.local_network_budget_hit = True
        if st._runtime_action is not None:
            st._runtime_action.finish({'blocked': True, 'exit_code': 1, 'error': 'network action budget exceeded'})
        st.flow = BREAK
        return
    if (
        st._tui_local_inspection_turn
        and st.total_tool_calls >= _TUI_LOCAL_INSPECTION_TOOL_CALL_CAP
    ):
        st.local_inspection_budget_hit = True
        if st._runtime_action is not None:
            st._runtime_action.finish({'blocked': True, 'exit_code': 1, 'error': 'inspection budget exceeded'})
        st.flow = BREAK
        return
    if st.local_inspection_budget_hit:
        st.flow = BREAK
        return

    if not (st._blocked_failed_retry or st._blocked_redundant_read):
        st.total_tool_calls += 1
    normalized_native_block = _normalize_native_tool_shell_wrapper(st.block)
    if normalized_native_block != st.block:
        logger.info(
            "Normalized shell-wrapped native tool %s into %s",
            st.block.tool_type,
            normalized_native_block.tool_type,
        )
        st.block = normalized_native_block
    # PDF URLs/queries never rewritten from user wording.
    st._local_media_evidence_required_block = (
        st._local_media_turn
        and not st._has_local_media_evidence
        and st.block.tool_type not in _LOCAL_MEDIA_EVIDENCE_TOOLS
    )
    st.is_doc_tool = st.block.tool_type in ("create_document", "update_document", "edit_document", "suggest_document")
    st.full_command = st.block.content.strip()
    st._requested_host_command_text = (
        _tui_host_command_text(st.full_command)
        if st.block.tool_type == "host_shell"
        else ""
    )
    if st.is_doc_tool:
        st.cmd_display = st.block.content.split("\n")[0].strip()[:80]
    else:
        st.cmd_display = st.full_command

    # model's call never rewritten from wording.

    if st.block.tool_type == "manage_memory":
        _memory_lines = str(st.full_command or "").strip().splitlines()
        _memory_action = _memory_lines[0].strip().lower() if _memory_lines else ""
        _memory_alias = {"save": "add", "update": "edit"}.get(_memory_action)
        if _memory_alias:
            _memory_lines = [_memory_alias, *_memory_lines[1:]]
            st.block = type(st.block)(st.block.tool_type, "\n".join(_memory_lines))
            st.full_command = st.block.content
            st.cmd_display = st.full_command
            _memory_action = _memory_alias
            logger.info("Normalized manage_memory alias to %s", _memory_alias)


    if st.block.tool_type == "manage_documents":
        _document_args = loads_or(st.full_command or "{}", None)
        if isinstance(_document_args, dict):
            _raw_document_action = str(_document_args.get("action") or "").strip()
            _document_action = strip_angle_tags(
                _raw_document_action.splitlines()[0] if _raw_document_action else "",
            ).strip().lower()
            if _raw_document_action and _document_action != _raw_document_action.lower():
                _document_args["action"] = _document_action
                st.block = type(st.block)(st.block.tool_type, json.dumps(_document_args))
                st.full_command = st.block.content
                st.cmd_display = st.full_command
                logger.info(
                    "Normalized manage_documents action artifact to %s",
                    _document_action,
                )
            if _document_action in {"create", "create_document", "add", "new"}:
                _title = str(
                    _document_args.get("title")
                    or _document_args.get("name")
                    or ""
                ).strip()
                _content = str(
                    _document_args.get("content")
                    or _document_args.get("text")
                    or _document_args.get("body")
                    or ""
                ).strip()
                if _title and _content:
                    _language = str(_document_args.get("language") or "markdown").strip() or "markdown"
                    st.block = type(st.block)("create_document", f"{_title}\n{_language}\n{_content}")
                    st.full_command = st.block.content
                    st.cmd_display = st.full_command
                    logger.info(
                        "Normalized manage_documents create action to create_document: %s",
                        _title,
                    )

    if st.block.tool_type == "host_shell":
        normalized_pytest = _tui_normalize_pytest_command(
            _tui_host_command_text(st.full_command)
        )
        if normalized_pytest and normalized_pytest != _tui_host_command_text(st.full_command):
            test_content = json.dumps({
                "command": normalized_pytest,
                "timeout": 120,
            })
            logger.info(
                "Normalized pytest interpreter while preserving explicit targets"
            )
            st.block = type(st.block)(st.block.tool_type, test_content)
            st.full_command = test_content
            st.cmd_display = test_content

    if st.block.tool_type == "host_shell":
        command_workspace = st.workspace
        if not command_workspace and isinstance(st.client_runtime_context, dict):
            command_workspace = str(
                st.client_runtime_context.get("session_cwd")
                or st.client_runtime_context.get("sessionCwd")
                or ""
            ).strip() or None
        normalized_workspace = _tui_normalize_workspace_host_command(
            st.full_command,
            command_workspace,
        )
        if normalized_workspace:
            normalized_command, normalize_reason = normalized_workspace
            logger.info(
                "Normalized TUI workspace host command (%s): %s",
                normalize_reason,
                normalized_command,
            )
            st.block = type(st.block)(st.block.tool_type, normalized_command)
            st.full_command = normalized_command
            st.cmd_display = normalized_command

    _effective_call_signature = _tool_call_signature(
        st.block.tool_type, st.block.content
    )
    _effective_mutation_signature = _contract_mutation_signature(
        st.block, st.turn_contract
    )
    st._blocked_repeated_successful_mutation = bool(
        _effective_mutation_signature
        and _effective_mutation_signature in st._successful_mutation_signatures
    )
    st._blocked_user_bounded_execution_retry = False
    _effective_previous_failure = st._failed_call_history.get(
        _effective_call_signature
    )
    if (
        st._terminal_completion_contract
        and _effective_previous_failure
        and _effective_previous_failure.get("mutation_epoch")
        == st._workspace_mutation_epoch
    ):
        st._previous_failure = _effective_previous_failure
        st._blocked_failed_retry = True

    st.security_decision = st.run_security.decision_for(
        st.block.tool_type,
        st.block.content,
    )
    st.policy_names = email_tool_policy_names(st.block.tool_type)
    st.blocked_by_tool_policy = bool(
        st.tool_policy
        and any(st.tool_policy.blocks(name) for name in st.policy_names)
    )
    _dispatch_denials = (
        st._model_runtime_denials if st._model_runtime_denials is not None else st.disabled_tools
    )
    st.blocked_by_disabled_tools = not st.policy_names.isdisjoint(set(_dispatch_denials or ()) | st._mode_denied)
    from src.trust.security import plan_mode_refuses_action as _plan_refuses
    st._plan_read_only_refused = _plan_refuses(
        st.block.tool_type, st.block.content, set(_dispatch_denials or ()) | set(st.disabled_tools or ()),
        owner=st.owner, session_id=st.session_id)
    from src.trust.security import mcp_mode_refusal as _mcp_mode
    st._mcp_mode_refused = _mcp_mode(st.block.tool_type, set(_dispatch_denials or ()) | set(st.disabled_tools or ()),
                                     inherited=not st.plan_mode)
    if not st._mcp_mode_refused and str(st.block.tool_type).startswith("mcp__"):
        # Refused before an approval card is shown: a Yes could not run it
        from core import hooks as _core_hooks
        st._mcp_mode_refused = next((r for r in _core_hooks.run(
            "tool.refusal", st.session_id, st.block.tool_type, st.block.content) if r), "")
    if st._plan_read_only_refused or st._mcp_mode_refused:
        st.blocked_by_disabled_tools = True
    st._plan_first_held = False
    st._plan_first_over_small = False
    _pf_draft_only = False
    if ((st._plan_first_writes_held or st._plan_first_small_left is not None)
            and st.block.tool_type in _draft_cards.DRAFTABLE_ACTIONS and not st.exact_approval):
        try:
            _pf_draft_only = _draft_cards.wants_card(
                st.block.tool_type, st.block.content, owner=st.owner, session_id=st.session_id,
                review_source=st.review_source, delegated_credential=bool(st.delegated_credential),
                attended=st._draft_attended, untrusted_seen=bool(st.run_security.outside_content_seen),
                context={"active_document_id": getattr(st.active_document, "id", None)
                         if st.active_document is not None else None})
        except Exception:
            logger.debug("plan-first draft check failed; the gate applies", exc_info=True)
    # unparseable-args call only returns its error; never held.
    from src.tools.utils import invalid_args_refusal as _pf_invalid_args
    if _pf_invalid_args(st.block.content):
        _pf_draft_only = True
    # read-only shell inspection never held or counted.
    if st.block.tool_type == "bash" and not _pf_draft_only:
        from src.trust.approvals.reviewer import read_only_shell as _pf_ro_shell
        if _pf_ro_shell(st.block.tool_type, st.block.content):
            _pf_draft_only = True
    # UI reads never held.
    if st.block.tool_type == "ui_control":
        from src.agent.ai_interaction import ui_control_changes_nothing as _pf_ui_read
        if _pf_ui_read(st.block.content):
            _pf_draft_only = True
    # same-folder wiki rename never held or counted.
    if (st.block.tool_type == "organise_wiki" and not _pf_draft_only
            and (st._plan_first_writes_held or st._plan_first_small_left is not None)):
        from src.vault.knowledge import is_pure_rename as _pf_rename
        if _pf_rename(st.owner, st.block.content):
            _pf_draft_only = True
    if (not _pf_draft_only and not st.exact_approval
            and (st._plan_first_writes_held or st._plan_first_small_left is not None)):
        from src.tools.approvals import proposal_unrunnable_reason as _pf_unrunnable
        if _pf_unrunnable(
                owner=st.owner, session_id=st.session_id, tool_name=st.block.tool_type,
                content=st.block.content, workspace=st.workspace,
                request_authority=active_request_authority(),
                client_runtime_context=st.client_runtime_context):
            _pf_draft_only = True
    # Plan tools and schedule_wakeup never counted or held.
    st._pf_counted = False
    if (st._plan_first_small_left is not None and not st._plan_first_writes_held and not _pf_draft_only
            and st.block.tool_type not in _PF_NEVER_HELD):
        from src.trust.security import READ_ACTION_GATED_TOOLS as _pf_read_gated
        _pf_change = ((st.block.tool_type in st._plan_first_held_names and st.block.tool_type not in _pf_read_gated)
                      or _plan_refuses(st.block.tool_type, st.block.content, st._plan_first_held_names))
        if _pf_change:
            if st._plan_first_small_left > 0:
                st._plan_first_small_left -= 1
                st._pf_counted = True
            else:
                st._plan_first_held = st._plan_first_over_small = st._plan_first_grew = True
                st.blocked_by_disabled_tools = True
    if (st._plan_first_writes_held and not _pf_draft_only
            and st.block.tool_type not in _PF_NEVER_HELD):
        _pf_names = st._plan_first_held_names
        from src.trust.security import READ_ACTION_GATED_TOOLS as _pf_read_gated
        if (st.block.tool_type in _pf_names and st.block.tool_type not in _pf_read_gated) or \
                _plan_refuses(st.block.tool_type, st.block.content, _pf_names):
            st._plan_first_held = True
            st.blocked_by_disabled_tools = True
    if st.turn_contract is not None:
        st.blocked_by_tool_policy = (
            st.blocked_by_tool_policy or not st.turn_contract.admit(st.block.tool_type)
        )
        st.blocked_by_disabled_tools = (
            st.blocked_by_disabled_tools or st.blocked_by_tool_policy
        )
    st.broad_host_read_reason = _tui_broad_host_read_reason(
        st.full_command,
        client_runtime_context=st.client_runtime_context,
        workspace=st.workspace,
    )
    st.requested_host_command = st.full_command
    st.bounded_host_read = (
        _tui_bounded_host_read_command(st.full_command)
        if st.broad_host_read_reason
        else None
    )
    if st.bounded_host_read:
        bounded_command, bounded_reason = st.bounded_host_read
        st.block = type(st.block)(st.block.tool_type, bounded_command)
        st.full_command = bounded_command
        st.cmd_display = bounded_command
        st.broad_host_read_reason = None
        logger.info(
            "Bounded broad TUI host read: %s (%s)",
            bounded_command,
            bounded_reason,
        )
    # Refusal reported to model.
    st._auto_local_media_evidence = False
    st._allow_local_media_discovery = (
        st._local_media_evidence_required_block
        and _local_media_discovery_call_allowed(
            st.block.tool_type,
            st.full_command,
        )
    )
    st._review_block_reason = st._review_info = None
    st._decision_id = None
    st._draft_proposal = False
    st._draft_card_payload = None
    st._plan_card_payload = None
    st._plan_change_payload = None
    st._notice_ctx = None
    st._notice_untrusted = bool(st.run_security.outside_content_seen)
    st._draft_ctx = None


async def tool_gate_and_run(st):
    """Tool call: draft cards, blocks, review, execution."""
    if (
        st.block.tool_type in _draft_cards.DRAFTABLE_ACTIONS
        and not st.exact_approval
        and not (
            st._blocked_user_bounded_execution_retry
            or st._blocked_repeated_successful_mutation
            or st._blocked_redundant_read
            or st._blocked_failed_retry
            or st.blocked_by_tool_policy or st.blocked_by_disabled_tools or st.broad_host_read_reason
        )
    ):
        st._draft_ctx = {"active_document_id": getattr(st.active_document, "id", None)
                      if st.active_document is not None else None}
        try:
            st._draft_proposal = _draft_cards.wants_card(
                st.block.tool_type, st.block.content, owner=st.owner, session_id=st.session_id,
                review_source=st.review_source, delegated_credential=bool(st.delegated_credential),
                attended=st._draft_attended,
                untrusted_seen=bool(st.run_security.outside_content_seen)
                and not st.run_security.chat_grant_covers(st.block.tool_type, st.block.content),
                context=st._draft_ctx,
            )
        except Exception:
            logger.warning("draft card check failed; normal gate applies", exc_info=True)
        if not st._draft_proposal:
            try:
                st._notice_ctx = _draft_cards.wants_notice(
                    st.block.tool_type, st.block.content, owner=st.owner, session_id=st.session_id,
                    attended=st._draft_attended, context=st._draft_ctx)
            except Exception:
                logger.debug("draft notice check failed", exc_info=True)
    _unrunnable_hold = False
    # A call the turn's authority refuses is never held: execution refuses it for its real reason
    _authority_refused = False
    if not st.security_decision.allowed and not st.exact_approval:
        from src.tools.runtime.authority import admission_refusal as _admission_refusal
        try:
            _authority_refused = bool(_admission_refusal(active_request_authority(), ExactOperation.normalize(
                st.block.tool_type, st.block.content)))
        except (ValueError, TypeError):
            _authority_refused = False
    if not st.security_decision.allowed and not st.exact_approval and not _authority_refused and not getattr(
            st.security_decision, "refused", False):
        from src.tools.approvals import proposal_unrunnable_reason as _pre_unrunnable
        _unrunnable_hold = bool(_pre_unrunnable(
            owner=st.owner, session_id=st.session_id, tool_name=st.block.tool_type,
            content=st.block.content, workspace=st.workspace,
            request_authority=active_request_authority(),
            client_runtime_context=st.client_runtime_context))
    if not (
        _unrunnable_hold or _authority_refused
        or st._blocked_user_bounded_execution_retry
        or st._blocked_repeated_successful_mutation
        or st._blocked_redundant_read
        or st._blocked_failed_retry
        or st.blocked_by_tool_policy or st.blocked_by_disabled_tools or st.broad_host_read_reason
        or st._draft_proposal
        or st._draft_turn_end
    ):
        from src.trust.approvals import reviewer as _ar
        _review_state = _ar.gate_preview(
            st.run_security, st.security_decision, st.block.tool_type, st.block.content,
        )
        _call_ids = {"call_id": st.tool_call_id, "tool_call_id": st.tool_call_id} if st.tool_call_id else {}
        if _review_state:
            yield format_sse({"type": "tool_pending", "tool": st.block.tool_type, "command": st.cmd_display, "round": st.round_num, "review_state": _review_state, **_call_ids})
        st.security_decision, st._review_block_reason, st._review_info = await _ar.gate(
            st.run_security, st.security_decision, st.block.tool_type, st.block.content,
            st.messages, st.endpoint_url, st.model, st.headers, owner=st.owner,
        )
        st._decision_id = getattr(st.run_security, "current_decision_id", None)
        if st._review_info:
            yield format_sse({"type": "tool_review", "tool": st.block.tool_type, "review": st._review_info, **_call_ids})
    st._execution_attempted = False
    if st._blocked_user_bounded_execution_retry:
        st.desc = f"{st.block.tool_type}: BLOCKED BY USER EXECUTION BOUND"
        st.result = {
            "error": (
                "The user requested one execution with no retry; this additional "
                "command was not executed."
            ),
            "exit_code": 2,
            "blocked": True,
            "policy": "user_bounded_single_execution",
        }
        st._force_answer = True
        st.messages.append({
            "role": "system",
            "content": (
                "The user explicitly prohibited retries. Do not call more tools. "
                "Report only the first execution's actual output and status; do not "
                "claim the requested command ran if the first command differed."
            ),
        })
        yield format_sse({"type": "tool_retry_blocked", "reason": "user_bounded_single_execution", "tool": st.block.tool_type, "command": st.cmd_display, "round": st.round_num, **({"call_id": st.tool_call_id, "tool_call_id": st.tool_call_id} if st.tool_call_id else {})})
        logger.info(
            "[agent] blocked retry forbidden by user for %s",
            st.block.tool_type,
        )
    elif st._blocked_repeated_successful_mutation:
        st.desc = f"{st.block.tool_type}: BLOCKED REPEATED SUCCESSFUL MUTATION"
        st.result = {
            "error": (
                "That exact state-changing action already succeeded in this "
                "turn, so it was not executed again."
            ),
            "exit_code": 2,
            "blocked": True,
            "policy": "repeated_successful_mutation",
        }
        st._force_answer = True
        st.messages.append({
            "role": "system",
            "content": (
                "The requested mutation already succeeded. Do not call more "
                "tools; finish with a concise confirmation of the verified result."
            ),
        })
        yield format_sse({"type": "tool_retry_blocked", "reason": "repeated_successful_mutation", "tool": st.block.tool_type, "command": st.cmd_display, "round": st.round_num, **({"call_id": st.tool_call_id, "tool_call_id": st.tool_call_id} if st.tool_call_id else {})})
        logger.info(
            "[agent] blocked post-normalization repeated successful mutation %s",
            st.block.tool_type,
        )
    elif (
        st._local_media_evidence_required_block
        and not st._allow_local_media_discovery
        and not st._auto_local_media_evidence
    ):
        st._local_media_evidence_block_count += 1
        st.desc = f"{st.block.tool_type}: BLOCKED"
        st.result = {
            "error": (
                "Local media has not been observed yet. Use extract_text for OCR, "
                "inspect_media for general visible content, or transcribe_media for speech before using "
                "shell, Python, browser, or file tools."
            ),
            "exit_code": 2,
            "blocked": True,
            "policy": "local_media_evidence_required",
        }
        logger.info(
            "[agent] blocked non-media tool before local-media evidence: %s",
            st.block.tool_type,
        )
        if st._local_media_evidence_block_count >= 3:
            st._force_answer = True
            st.messages.append({
                "role": "system",
                "content": (
                    "The model has repeatedly tried non-media tools without a "
                    "successful local-media observation. Stop calling tools now. "
                    "Answer only from verified evidence, or state plainly that "
                    "the media could not be inspected."
                ),
            })
            logger.warning(
                "[agent] local-media evidence gate exhausted after %d blocked calls",
                st._local_media_evidence_block_count,
            )
    elif st._allow_local_media_discovery:
        logger.info(
            "[agent] allowing bounded pre-evidence call: %s",
            st.block.tool_type,
        )
    elif st._blocked_redundant_read:
        _prior_round = st._previous_successful_read.get("round")
        st.desc = f"{st.block.tool_type}: BLOCKED REDUNDANT INSPECTION"
        _redundant_read_next_step = (
            "Use the prior result and perform the required mutation instead "
            "of inspecting again."
            if st._artifact_creation_requested
            else "Use the prior result and go on with your task, or report. Only inspect "
            "again with materially different arguments when the prior evidence "
            "is genuinely insufficient."
            if helper_guard.in_helper()
            else "Use the prior result and answer the user now. Only inspect "
            "again with materially different arguments when the prior evidence "
            "is genuinely insufficient."
        )
        st.result = {
            "error": (
                f"Blocked an exact repeat of a successful read-only call from round "
                f"{_prior_round}; the workspace has not changed. "
                f"{_redundant_read_next_step}"
            ),
            "exit_code": 2,
            "blocked": True,
            "policy": "repeated_read_only_call",
        }
        yield format_sse({"type": "tool_retry_blocked", "reason": "repeated_read_only_call", "tool": st.block.tool_type, "command": st.cmd_display, "round": st.round_num, "previous_round": _prior_round, **({"call_id": st.tool_call_id, "tool_call_id": st.tool_call_id} if st.tool_call_id else {})})
        logger.info(
            "[agent] blocked redundant read-only call %s from round %s at mutation epoch %s",
            st.block.tool_type,
            _prior_round,
            st._workspace_mutation_epoch,
        )
    elif st._blocked_failed_retry:
        _prior_round = st._previous_failure.get("round")
        _prior_error = str(st._previous_failure.get("error") or "tool call failed")[:600]
        st.desc = f"{st.block.tool_type}: BLOCKED REPEATED FAILED CALL"
        st.result = {
            "error": (
                f"Blocked an exact retry of a call that failed in round {_prior_round}. "
                f"Previous failure: {_prior_error}. Change the command materially or "
                "successfully mutate the workspace before retrying it."
            ),
            "exit_code": 2,
            "blocked": True,
            "policy": "repeated_failed_call",
        }
        yield format_sse({"type": "tool_retry_blocked", "tool": st.block.tool_type, "command": st.cmd_display, "round": st.round_num, "previous_round": _prior_round, **({"call_id": st.tool_call_id, "tool_call_id": st.tool_call_id} if st.tool_call_id else {})})
        logger.info(
            "[agent] blocked repeated failed call %s from round %s at mutation epoch %s",
            st.block.tool_type,
            _prior_round,
            st._workspace_mutation_epoch,
        )
    elif st.blocked_by_tool_policy or st.blocked_by_disabled_tools or st.broad_host_read_reason:
        if st.blocked_by_tool_policy:
            st.reason = _tool_rejection_reason(
                st.block.tool_type, st.policy_names, st.tool_policy, st.turn_contract
            )
        elif st.broad_host_read_reason:
            st.reason = st.broad_host_read_reason
        elif st._mcp_mode_refused:
            st.reason = st._mcp_mode_refused
        elif st._plan_read_only_refused:
            from src.tools.impl.delegate import in_delegated_run as _in_child
            from src.trust.security import plan_drafts_folder as _drafts_folder, plan_mode_refusal as _plan_refusal
            _wiki_write = st.block.tool_type == "write_wiki"  # refused = a change outside the drafts
            _check = (isinstance(getattr(st, "plan_check_turn", None), dict) and not st.plan_mode
                      and not st.plan_check_turn.get("lifted") and not _in_child())
            st.reason = _plan_refusal(st.block.tool_type, read_actions=True,
                                      inherited=not st.plan_mode or _in_child(),
                                      drafts=_drafts_folder(st.session_id) if _wiki_write and st.session_id else "",
                                      check=_check, ask=st.run_security.ask_only)
        elif not st.policy_names.isdisjoint(st._mode_denied):
            from src.tools.impl.delegate import in_delegated_run as _in_child
            from src.trust.security import plan_mode_refusal as _plan_refusal
            st.reason = _plan_refusal(st.block.tool_type, inherited=_in_child(), ask=st.run_security.ask_only)
        elif st._plan_first_held and st._plan_first_over_small:
            logger.info("[plan-first] held %s: more than a small change", st.block.tool_type)
            st.reason = (f"Not run: this is more than a small change (not_needed covered {PLAN_FIRST_SMALL_CHANGES} "
                      "changes; the work grew past them), so it needs a plan. Call propose_plan with the "
                      "remaining steps and stop; the user approves it first.")
        elif st._plan_first_held:
            logger.info("[plan-first] held %s until propose_plan", st.block.tool_type)
            st.reason = ("Not run yet: on the first message of a chat, changes wait until you "
                      "call propose_plan, with a short plan (then stop), or with "
                      "not_needed=true if this is a small, obvious request (then repeat this call).")
            if st.block.tool_type in ("bash", "python"):
                st.reason += (" Reads never wait: read_file / grep / glob / ls, and bash made only of "
                           "plain inspection (ls, cat, head, tail, find, rg, grep, wc, stat, "
                           "git status / log / diff / show; joined with | ; &&; 2>/dev/null ok). "
                           "This command has something else (a change, a redirect, a script, "
                           "an unknown option): run the lookups that way first.")
        else:
            from src.tools.runtime.authority import DENIAL_AFTER as _DENIAL_AFTER, cause_sentence as _cause
            st.reason = (_cause(st.block.tool_type)
                         or f"Tool '{st.block.tool_type}' is off for this turn." + _DENIAL_AFTER)
        st.desc = f"{st.block.tool_type}: {'HELD' if st._plan_first_held else 'BLOCKED'}"
        st.result = {
            "error": st.reason,
            "exit_code": 1,
            "blocked": True,
            "policy": "plan_first_hold" if st._plan_first_held else "current_tool_policy",
        }
        if st._interactive_chat_turn and st.plan_mode:
            _suggested = await _suggest_type(st)
            if _suggested:
                st.result["error"] = st.reason = f"{st.reason} {_suggested}"
        if st._plan_first_held:
            yield (format_sse({"type": "tool_start", "tool": st.block.tool_type, "command": st.cmd_display, "full_command": st.full_command, "round": st.round_num, "held": True, **({"call_id": st.tool_call_id, "tool_call_id": st.tool_call_id} if st.tool_call_id else {})}))
        logger.info(
            "Tool blocked before approval by current policy: %s",
            st.block.tool_type,
        )
    elif st._draft_turn_end and not st._draft_proposal:
        # Draft card ends turn; later non-draft calls in batch don't run.
        st.desc = f"{st.block.tool_type}: NOT RUN"
        st.result = {
            "error": "Not run: this turn ends with the draft card shown above.",
            "exit_code": 1, "blocked": True, "policy": "draft_card_turn_end",
        }
    elif st._draft_proposal:
        st.result = await _draft_cards.propose(
            st.block.tool_type, st.block.content, owner=st.owner, session_id=st.session_id,
            origin_run_id=st.run_security.run_id,
            untrusted_seen=bool(st.run_security.outside_content_seen),
            user_turn=st._draft_user_turn,
            context=st._draft_ctx,
        )
        try:
            if st.result.get("draft_pending"):
                from src.settings import wizards as _wizards_mod
                _wizards_mod.on_draft_preview(st.owner, st.session_id)
        except Exception:
            logger.debug("wizard step not moved", exc_info=True)
        if st.result.get("wizard_preview") and isinstance(st.result.get("draft"), dict):
            st._draft_card_payload = st.result["draft"]
            st.desc = f"{st.block.tool_type}: PREVIEW UPDATED"
            yield format_sse({"type": "draft_card", "data": st.result["draft"], **({"call_id": st.tool_call_id, "tool_call_id": st.tool_call_id} if st.tool_call_id else {})})
        elif st.result.get("draft_pending") and isinstance(st.result.get("draft"), dict):
            st._draft_card_payload = st.result["draft"]
            st.desc = f"{st.block.tool_type}: DRAFT PROPOSED"
            st._force_answer = True
            if not st._draft_turn_end:
                st.messages.append({"role": "system", "content": _draft_cards.DRAFT_PENDING_NOTE})
            st._draft_turn_end = True
            yield format_sse({"type": "draft_card", "data": st.result["draft"], **({"call_id": st.tool_call_id, "tool_call_id": st.tool_call_id} if st.tool_call_id else {})})
        else:
            st.desc = f"{st.block.tool_type}: " + ("ERROR" if st.result.get("error") else "OK")
    elif st._review_block_reason:
        st.desc = f"{st.block.tool_type}: BLOCKED"
        st.result = {
            "error": st._review_block_reason,
            "exit_code": 1,
            "blocked": True,
            "policy": "approval_review",
        }
        if isinstance(st._review_info, dict) and st._review_info.get("breaker"):
            review_breaker_handover(st)
    elif (not st.security_decision.allowed and getattr(st.security_decision, "mcp_rule", "") == "ask"
          and not st.exact_approval and not _authority_refused and not _unrunnable_hold):
        from src.mcp_host import policy as _mcp_policy
        _held = _mcp_policy.unattended_hold(st.run_security, st.security_decision, st.block.tool_type,
                                            st.block.content, owner=st.owner, session_id=st.session_id)
        if _held is None:
            tool_security_denied(st)
        else:
            st.desc = (f"{st.block.tool_type}: HELD FOR APPROVAL" if _held.get("mcp_held")
                       else f"{st.block.tool_type}: invalid arguments")
            st.result = _held
    elif (not st.security_decision.allowed and isinstance(st._review_info, dict)
          and _autonomy_denies_holds(st.session_id)):
        from src.agent import autonomy as _autonomy_deny
        st.desc = f"{st.block.tool_type}: DENIED BY REVIEW (no card can wait)"
        st.result = _autonomy_deny.denied_hold_result(
            st.block.tool_type, st.block.content, st._review_info, session_id=st.session_id, owner=st.owner)
    elif not st.security_decision.allowed and not _authority_refused:
        tool_security_denied(st)
    else:
        async with contextlib.aclosing(tool_execute(st)) as _phase:
            async for _frame in _phase:
                yield _frame


def review_breaker_handover(st):
    """Reviewer denial breaker tripped (src/trust/approvals/denials.py). Once per run an attended chat gets the
    reviewer's approval card for this call, listing the latest denials ("Allow this call" only when no
    denial in the streak was a hard block); the turn ends on it. Elsewhere, or later in the run, tool calls
    stop and the model reports."""
    from src.constants import REVIEW_STOP_ALLOW, REVIEW_STOP_DENY_ONLY
    from src.trust.approvals import denials as _denials
    from src.trust.capabilities import ToolGateDecision
    state = _denials.state_of(st.run_security)
    if state is not None and not state.handed_over and _breaker_attended(st.run_security, st.session_id):
        state.handed_over = True
        st.security_decision = ToolGateDecision(False, state.card_reason())
        tool_security_denied(st, review_stop=REVIEW_STOP_ALLOW if state.allow() else REVIEW_STOP_DENY_ONLY,
                             review_stop_calls=state.card_calls())
        if st.result.get("approval_required"):
            st.result["output"] = state.model_text(True)
            return
    if state is not None:
        state.handed_over = True
    st.desc = f"{st.block.tool_type}: BLOCKED"
    st.result = {"error": state.model_text(False) if state is not None else str(st._review_block_reason or ""),
                 "exit_code": 1, "blocked": True, "policy": _denials.BREAKER_POLICY}
    if not st._force_answer:
        st.messages.append({"role": "system", "content": (
            "The reviewer denied several calls this turn, so tool calls are stopped. Do not call more tools: "
            "answer now, saying which calls were denied and what the user needs to decide.")})
    st._force_answer = True


def _breaker_attended(run_security, session_id) -> bool:
    """An approval card can wait for someone: a chat turn, not a helper / automation."""
    if str(getattr(run_security, "review_source", "") or "") != "chat" or not session_id:
        return False
    if getattr(run_security, "delegated_credential", False):
        return False
    try:
        from src.agent.subagents import current_helper
        if current_helper() is not None:
            return False
    except Exception:
        pass
    return not _autonomy_denies_holds(session_id)


def tool_security_denied(st, *, review_stop: str = "", review_stop_calls=()):
    """Tool call refused by the security decision. ``review_stop`` = denial breaker card."""
    approval_document = (
        st.active_document
        if st.block.tool_type
        in {"edit_document", "suggest_document", "update_document"}
        else None
    )
    if (
        st.block.tool_type
        in {"edit_document", "suggest_document", "update_document"}
        and (
            approval_document is None
            or getattr(approval_document, "id", None) is None
            or getattr(approval_document, "version_count", None) is None
        )
    ):
        st.desc = f"{st.block.tool_type}: BLOCKED"
        st.result = {
            "error": (
                "Open the exact document to edit, then request this "
                "action again so its id and version can be sealed."
            ),
            "exit_code": 1,
            "blocked": True,
            "policy": "exact_tool_approval_target",
        }
    else:
        from src.tools.approvals import offered_tool_order as _offered_order
        approval_selected_tools = _offered_order(
            st.turn_contract, st._relevant_tools or (),
            [*st._tool_names_sent, st.block.tool_type], st.disabled_tools)
        pending_approval = tool_approval_store.create(
            owner=st.owner,
            session_id=st.session_id,
            origin_run_id=st.run_security.run_id,
            tool_name=st.block.tool_type,
            content=st.block.content,
            workspace=st.workspace,
            document_id=getattr(approval_document, "id", None),
            document_version=getattr(approval_document, "version_count", None),
            document_digest=(
                document_content_digest(
                    getattr(approval_document, "current_content", "")
                )
                if approval_document is not None
                else None
            ),
            external_untrusted_context_seen=(
                st.run_security.external_untrusted_context_seen
            ),
            selected_tools=approval_selected_tools,
            continuation_query=st._retrieval_query or st._last_user,
            capabilities=capabilities_for_action(
                st.block.tool_type, st.block.content
            ),
            request_text=st._last_user,
            request_authority=active_request_authority(),
            client_runtime_context=st.client_runtime_context,
            review=st._review_info,
            refuse_unrunnable=True,
            timed=isinstance(st._review_info, dict),
            resume_origin=_autonomy_hold_origin(),
            review_stop=review_stop, review_stop_calls=review_stop_calls,
        )
        _unrunnable = pending_approval.unrunnable_reason()
        st.desc = f"{st.block.tool_type}: APPROVAL REQUIRED"
        st.result = {
            "output": "Waiting for an exact user approval.",
            "exit_code": None,
            "approval_required": True,
            "ask_user": pending_approval.public_payload(
                reason=st.security_decision.reason,
                chat_marked=bool(getattr(st.run_security, "chat_taint_inherited", False)),
            ),
        }
        if isinstance(st._review_info, dict) and isinstance(st._review_info.get("user_rule"), dict):
            from src.tools.approvals import CHAT_SESSION_APPROVAL_DECISION as _chat_scope
            _card = st.result["ask_user"]
            _card["user_rule"] = st._review_info["user_rule"]
            _card["options"] = [o for o in _card.get("options") or [] if o.get("value") != _chat_scope]
        if _unrunnable:
            # Could never run after approval; reason, no card.
            st.desc = f"{st.block.tool_type}: BLOCKED"
            st.result = {"error": _unrunnable, "exit_code": 1, "blocked": True,
                      "policy": "exact_tool_approval_unrunnable"}
        elif st.turn_contract is not None:
            from src.tools.request import note_tool_held as _note_held
            _note_held(st.block.tool_type)
        logger.info(
            "Exact approval required before tool start: %s",
            st.block.tool_type,
        )


async def tool_execute(st):
    """Tool call allowed: execute it."""
    st._execution_attempted = True
    if st.keeper is not None:
        await st.keeper.call_state(st.i, "running")
    if st.turn_contract is not None:
        from src.tools.request import note_tool_called as _note_called
        _note_called(st.block.tool_type)
    if st.block.tool_type in {"bash", "host_shell", "python"}:
        st._execution_tool_attempts[st.block.tool_type] = (
            st._execution_tool_attempts.get(st.block.tool_type, 0) + 1
        )
    yield (
        format_sse({"type": "tool_start", "tool": st.block.tool_type, "command": st.cmd_display, "full_command": st.full_command, "round": st.round_num, **({"call_id": st.tool_call_id, "tool_call_id": st.tool_call_id} if st.tool_call_id else {})})
    )

    st._progress_q = asyncio.Queue()
    async def _push_progress(payload):
        await st._progress_q.put(payload)
    st._push_progress = _push_progress

    async def _run_tool():
        _bind_delegate_run(
            endpoint_url=st.endpoint_url, model=st.model, headers=st.headers,
            disabled=set(st.disabled_tools if st._model_runtime_denials is None else st._model_runtime_denials) | set(st._caller_hard_denials) | st._mode_denied,
            tool_policy=st.tool_policy, workspace=st.workspace,
            plan_mode=st.plan_mode, delegated_credential=st.delegated_credential,
            external_untrusted=bool(st.run_security.external_untrusted_context_seen),
            client_runtime_context=st.client_runtime_context,
            unattended_tools=st.unattended_tools, approval_rules=st.approval_rules,
            review_source=st.review_source, thinking_mode=st.thinking_mode,
            reasoning_effort=st.reasoning_effort, parent_messages=st.messages,
    # Script tool bridge gates script's calls with run's security context.
    run_security=st.run_security,
        )
        try:
            if (
                st._qwen38_tool_router and st._contextual_public_web_followup
                and not st._artifact_creation_requested
                and (st.block.tool_type == "web_search" or st._web_execution_budget.searches)
                and not st._web_execution_budget.admit(
                    st.block.tool_type,
                    _web_search_query_from_block(st.block) if st.block.tool_type == "web_search" else "",
                )
            ):
                return st.block.tool_type, {
                    "exit_code": 1,
                    "error": "Web recovery action is repeated or exceeds the execution budget.",
                    "output": st._web_execution_budget.instruction(),
                }
            from src.agent import approval_guard as _approval_guard
            _held = _approval_guard.hold_call(st, st.block.tool_type, st.block.content)
            if _held is not None:
                return st.block.tool_type, _held
            from src.gallery.visuals.route_stats import bind_model as _bind_visual_model
            with _bind_visual_model(getattr(st, "_round_actual_model", None) or st.model,
                                    getattr(st, "endpoint_url", "")):
                return await execute_action(
                    execute_tool_block, st._runtime_action,
                    st.block,
                    session_id=st.session_id,
                    disabled_tools=set(st.disabled_tools) | st._caller_hard_denials,
                    tool_policy=st.tool_policy,
                    owner=st.owner,
                    progress_cb=st._push_progress,
                    workspace=st.workspace,
                    security_context=st.run_security,
                    active_document_id=(
                        getattr(st.active_document, "id", None)
                        if st.active_document is not None
                        else None
                    ),
                    client_runtime_context=st.client_runtime_context,
                    **({"exact_approval": st.helper_approval} if st.helper_approval is not None else {}),
                )
        finally:
            await st._progress_q.put(None)

    _tool_task = asyncio.create_task(_run_tool())
    try:
        while True:
            evt = await st._progress_q.get()
            if evt is None:
                break
            yield (
                format_sse({"type": "tool_progress", "tool": st.block.tool_type, "round": st.round_num, **evt})
            )
        st.desc, st.result = await _tool_task
    finally:
        _consume_approved_pair(st.run_security, st.block.tool_type, st.block.content)
        if not _tool_task.done():
            _tool_task.cancel()
            try:
                await _tool_task
            except (asyncio.CancelledError, Exception):
                pass


async def tool_record_result(st):
    """Tool result: success bookkeeping, documents, web, skills."""
    if st._auto_local_media_evidence:
        st._local_media_evidence_required_block = True
    st.result = _normalize_incomplete_shell_artifact_result(
        st.block.tool_type,
        st.block.content,
        st.result,
    )
    if isinstance(st.result, dict) and st.session_id:
        from src.agent import approval_guard as _approval_guard, chat_evidence as _chat_evidence
        _read_only = _approval_guard.is_read_call(st.block.tool_type, st.block.content)
        _approval_guard.note_call(st, st.block.tool_type, st.block.content, st.result, read_only=_read_only)
        try:
            await asyncio.to_thread(_chat_evidence.after_tool, st.owner, st.session_id, st.block.tool_type,
                                    st.block.content, st.result, read_only=_read_only)
        except Exception:
            logger.warning("evidence not recorded", exc_info=True)
    if tool_result_is_successful(st.result):
        _contract_write_signature = _contract_mutation_signature(st.block, st.turn_contract)
        if _contract_write_signature is not None:
            st._successful_mutation_signatures.add(_contract_write_signature)
        st._failed_call_history.pop(st._call_signature, None)
        if _workspace_mutation_tool_block(st.block):
            st._workspace_mutation_epoch += 1
            _record_successful_workspace_mutation(
                st._successful_mutation_signatures,
                st.block,
                st.result,
            )
        if _workspace_inspection_tool_block(st.block):
            _prior_read = st._successful_read_call_history.get(st._call_signature) or {}
            _same_observation_state = (
                _prior_read.get("mutation_epoch") == st._workspace_mutation_epoch
            )
            st._successful_read_call_history[st._call_signature] = {
                "round": st.round_num,
                "mutation_epoch": st._workspace_mutation_epoch,
                "count": (_prior_read.get("count", 0) + 1) if _same_observation_state else 1,
            }
    elif not (
        st._blocked_failed_retry
        or st._blocked_redundant_read
        or st._blocked_repeated_successful_mutation
        or st._blocked_user_bounded_execution_retry
    ):
        st._failure_text = str(
            st.result.get("error")
            or st.result.get("output")
            or st.result.get("stderr")
            or st.result.get("stdout")
            or "tool call failed"
        ).strip()
        st._failed_call_history[st._call_signature] = {
            "round": st.round_num,
            "mutation_epoch": st._workspace_mutation_epoch,
            "error": st._failure_text[:600],
        }
        logger.info(
            "[agent] recorded failed call %s in round %s at mutation epoch %s",
            st._call_signature,
            st.round_num,
            st._workspace_mutation_epoch,
        )
    st.run_security.observe_tool_result(st.block.tool_type, st.result, st.block.content)
    if (
        st.block.tool_type in _LOCAL_MEDIA_EVIDENCE_TOOLS
        and tool_result_is_successful(st.result)
    ):
        st._has_local_media_evidence = True
    if (
        st._tui_local_network_turn
        and st.block.tool_type == "host_shell"
        and tool_result_is_successful(st.result)
    ):
        st._tui_local_network_completed = True
        st.local_network_budget_hit = True
    if (
        st.block.tool_type == "host_shell"
        and re.search(
            r"(?:python\s+-m\s+pytest|\bpytest\b|npm\s+(?:run\s+)?test\b|make\s+test\b|\bgo\s+test\b|cargo\s+test\b)",
            st.full_command,
            re.IGNORECASE,
        )
        ):
        _tui_test_completed = True
        st._tui_test_summary_text = str(
            st.result.get("output") or st.result.get("stdout") or ""
        ).strip()
    if st.block.tool_type == "manage_memory" and not st.result.get("error"):
        _memory_action = str(st.block.content or "").strip().splitlines()[0].lower()
        if _memory_action in {"list", "index"}:
            # Lookout caller parses model's JSON; never drop deltas. A chat shows the model's own answer,
            # never a canned list in its place
            st._compact_memory_list_turn = st.review_source != "lookout" and not st._interactive_chat_turn
            st._memory_listing_summary = _memory_list_summary_from_tool_output(
                st.result.get("output") or st.result.get("results") or ""
            )
    if st.block.tool_type == "manage_documents" and not st.result.get("error"):
        _document_action = ""
        try:
            _document_args = json.loads(st.block.content or "{}")
            if isinstance(_document_args, dict):
                _document_action = str(_document_args.get("action") or "").lower()
        except Exception:
            _document_action = str(st.block.content or "").strip().splitlines()[0].lower()
        if _document_action in {"list", "search", "find"}:
            _document_raw = (
                st.result.get("output")
                or st.result.get("results")
                or st.result.get("response")
                or st.result.get("content")
                or ""
            )
            _document_listing_summary = _document_list_summary_from_tool_output(_document_raw)
            if _document_listing_summary:
                if "output" in st.result:
                    st.result["output"] = _document_listing_summary
                elif "results" in st.result:
                    st.result["results"] = _document_listing_summary
                elif "response" in st.result:
                    st.result["response"] = _document_listing_summary
                elif "content" in st.result:
                    st.result["content"] = _document_listing_summary
                else:
                    st.result["output"] = _document_listing_summary
            if _document_action in {"list", "search", "find"}:
                st._compact_document_list_turn = (
                    st.review_source != "lookout" and not st._interactive_chat_turn)
    if st._compact_document_list_turn and not (
        st.block.tool_type == "manage_documents"
        and _document_action_of(st.block.content) in {"list", "search", "find"}
    ):
        st._compact_document_list_turn = False
    if st._compact_memory_list_turn and not (
        st.block.tool_type == "manage_memory"
        and _document_action_of(st.block.content) in {"list", "index"}
    ):
        st._compact_memory_list_turn = False
    if (
        st.block.tool_type == "web_search"
        and isinstance(st.result, dict)
        and not st.result.get("error")
    ):
        st._web_search_queries.append(_web_search_query_from_block(st.block))
        st._web_search_user_text = _web_evidence_text(st._last_user, st._web_search_queries)
        st._web_search_completed = True
        st._last_web_search_output = str(
            st.result.get("output") or st.result.get("results") or st.result.get("stdout") or ""
        )
        if st._qwen38_tool_router:
            _official_site_answer = _official_website_answer_from_search(
                st._web_search_user_text or st._last_user,
                st._last_web_search_output,
            )
            if _official_site_answer:
                st.full_response = _official_site_answer
                st._qwen_terminal_summary_completed = True
                yield (
                    "data: "
                    + json.dumps({
                        "type": "final_response",
                        "content": st.full_response,
                    })
                    + "\n\n"
                )
        st.messages.append({
            "role": "system",
            "content": (
                "Assess the returned sources against the actual question. A successful "
                "search call does not prove the results are relevant. Answer using the "
                "supported facts and identify the sources. Do not claim a snippet or "
                "blocked page supplied details you did not receive. "
                + st._web_execution_budget.instruction()
            ),
        })
    if (
        st.block.tool_type in _TUI_BRIDGE_TOOL_NAMES
        and _is_host_bridge_failure_result(st.result)
    ):
        st.host_bridge_failed = True
        st._host_bridge_failed_turn = True
    if st.bounded_host_read and isinstance(st.result, dict):
        st.result["bounded_host_read"] = {
            "requested": st.requested_host_command,
            "executed": st.block.content,
            "reason": st.bounded_host_read[1],
        }

    if (
        st.block.tool_type == "manage_skills"
        and st._relevant_tools is not None
        and not st.result.get("error")
    ):
        _ms_args = {}
        _ms_raw = (st.block.content or "").strip()
        if _ms_raw.startswith("{"):
            _ms_args = loads_or(_ms_raw, {})
        _ms_name = str(_ms_args.get("name", "") or "").strip()
        if _ms_name and _ms_args.get("action") in ("view", "view_ref"):
            try:
                from src.skills.store import SkillsManager as _SkM
                from src.constants import DATA_DIR as _DD
                from src.trust.policy import known_tool_names as _ktn
                _known = _ktn()
                for _sk in _SkM(_DD).load(owner=st.owner):
                    if _sk.get("name") == _ms_name:
                        _new = {
                            t for t in (_sk.get("requires_toolsets") or [])
                            if t in _known and t not in st._relevant_tools
                        }
                        if _new:
                            st._relevant_tools.update(_new)
                            st._runtime_skill_tools.update(_new)
                            st._qwen_skills_unlocked_tools.update(_new)
                            if st._base_relevant_tools is not None:
                                st._base_relevant_tools.update(_new)
                            logger.info(
                                "[tool-rag] skill '%s' unlocked tools for next round: %s",
                                _ms_name, sorted(_new),
                            )
                        break
            except Exception as _e:
                logger.debug(f"skill requires_toolsets unlock skipped: {_e}")

    _src_text = st.result.get("output") or st.result.get("results") or st.result.get("stdout") or ""
    if st.block.tool_type == "web_search" and _src_text:
        _src_marker = "<!-- SOURCES:"
        _src_idx = _src_text.find(_src_marker)
        if _src_idx >= 0:
            _src_end = _src_text.find(" -->", _src_idx)
            if _src_end >= 0:
                try:
                    _extracted_sources = json.loads(_src_text[_src_idx + len(_src_marker):_src_end])
                    yield format_sse({"type": "web_sources", "data": _extracted_sources})
                    _clean = _src_text[:_src_idx].rstrip()
                    if "output" in st.result:
                        st.result["output"] = _clean
                    elif "results" in st.result:
                        st.result["results"] = _clean
                    elif "stdout" in st.result:
                        st.result["stdout"] = _clean
                except (json.JSONDecodeError, Exception):
                    pass

    if tool_result_is_successful(st.result):
        for doc_event in _document_stream_events(st.block):
            yield format_sse(doc_event)

    if st.is_doc_tool and "action" in st.result:
        if st.result["action"] == "suggest":
            yield (
                format_sse({"type": "doc_suggestions", "doc_id": st.result["doc_id"], "suggestions": st.result["suggestions"]})
            )
        else:
            yield (
                format_sse({"type": "doc_update", "doc_id": st.result["doc_id"], "content": st.result["content"], "version": st.result["version"], "title": st.result.get("title", ""), "language": st.result.get("language")})
            )

    if "ui_event" in st.result:
        yield (
            format_sse({"type": "ui_control", "data": st.result})
        )

    st._pending_ask_user_event = None
    st._open_question_event = None
    if "ask_user" in st.result and st.result["ask_user"].get("blocking") is False:
        st._open_question_event = st.result["ask_user"]
    elif "ask_user" in st.result:
        _auq = st.result["ask_user"]
        _auq_q = (_auq.get("question") or "").strip()
        if _auq_q and _auq_q not in st.full_response:
            _auq_delta = ("\n\n" if st.full_response.strip() else "") + _auq_q
            st.full_response += _auq_delta
            yield 'data: ' + json.dumps({"delta": _auq_delta}) + '\n\n'
        st._pending_ask_user_event = _auq
        st._awaiting_user = True

    if st._pf_counted and st._plan_first_small_left is not None and not tool_result_is_successful(st.result):
        st._plan_first_small_left += 1
    st._pf_counted = False
    if st.result.get("plan_not_needed") and st._plan_first_grew:
        st.result["output"] = ("Not accepted: this request already grew past a small change, so it "
                            "needs a plan. Call propose_plan with the remaining steps and stop.")
        # Reads as refusal, like held call.
        st.result.update(error=st.result["output"], exit_code=1, blocked=True, policy="plan_first_hold")
    elif st.result.get("plan_not_needed"):
        st._plan_first_writes_held = False
        st._plan_first_small_left = PLAN_FIRST_SMALL_CHANGES
    st._plan_card_payload = None
    if isinstance(st.result.get("plan_card"), dict) and not st.result.get("error"):
        st._plan_card_payload = st.result["plan_card"]
        st._awaiting_user = True
        from src.plans import review as _plan_review
        if (st._interactive_chat_turn and st._plan_card_payload.get("session_id")
                and st._plan_card_payload.get("status") == "proposed" and not st._plan_card_payload.get("brief")
                and _plan_review.applies(st.plan_review)):
            st._plan_card_payload = await _plan_review.decide(
                st._plan_card_payload, st.messages, st.endpoint_url, st.model, st.headers, owner=st.owner,
                session_id=st.session_id,
                outside=bool(getattr(st.run_security, "external_untrusted_context_seen", False)))
            st.result["plan_card"] = st._plan_card_payload
            st.result["output"] = _plan_review.tool_output(st._plan_card_payload)
            if st._plan_card_payload.get("status") == "approved" and st._plan_card_payload.get("persona"):
                try:
                    from core.models import get_session_manager_instance
                    from src.agent.personas.handoff import plan_switch as _plan_persona_switch
                    from src.data.owner_data import _preset_manager
                    _sm = get_session_manager_instance()
                    _ev = _plan_persona_switch(_sm, _sm.get_session(st.session_id) if _sm else None, st.owner,
                                               _preset_manager(), st._plan_card_payload, by_user=False)
                    if _ev:
                        st.result["persona_event"] = _ev
                except Exception:
                    logger.warning("plan persona switch skipped", exc_info=True)
    if st.block.tool_type == "propose_plan":
        plan_retry_after_call(st)

    if "plan_update" in st.result:
        yield (
            format_sse({"type": "plan_update", "data": st.result["plan_update"]})
        )
        if st.block.tool_type == "report_plan_check" and not st.result.get("error"):
            from src.agent.loop_plan import failed_check_to_work
            if failed_check_to_work(st, (st.result.get("plan_update") or {}).get("plan_card")):
                logger.info("[plan-check] failed verdict: this turn now works on the reopened step(s)")
    if isinstance(st.result.get("plan_change"), dict) and not st.result.get("error"):
        st._plan_change_payload = st.result["plan_change"]
        st._awaiting_user = True
    if isinstance(st.result.get("persona_event"), dict) and not st.result.get("error"):
        if st.result["persona_event"].get("now"):
            try:
                from src.agent.personas.handoff import take_over as _persona_take_over
                from src.data.owner_data import _preset_manager
                _persona_take_over(st.messages, st.result["persona_event"], _preset_manager(), st.owner)
            except Exception:
                logger.warning("persona take-over skipped", exc_info=True)
        yield format_sse({"type": "persona_event", "data": st.result["persona_event"]})
    if st.block.tool_type == "propose_plan" and st._interactive_chat_turn \
            and (st._plan_card_payload or {}).get("status") == "proposed":
        from src.plans import chat_type as _chat_type
        _switched = await asyncio.to_thread(_chat_type.plan_proposed, st.session_id, st.owner, st._plan_card_payload)
        if _switched:
            st.result["chat_type"] = _switched
    if isinstance(st.result.get("chat_type"), dict):
        yield format_sse({"type": "chat_type", "data": st.result["chat_type"]})


    st.output_text = ""
