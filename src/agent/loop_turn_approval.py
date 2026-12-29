"""Exact approval replay: run the one approved call before round 1."""

import asyncio
import json
import logging
from dataclasses import replace
from core.sse import format_sse
from src.agent.loop_common import _bind_delegate_run, _source_trust_mod
from src.agent.loop_reply_text import _document_stream_events
from src.agent.loop_requests import _host_bridge_failure_response, _is_host_bridge_failure_result
from src.agent.loop_results import _append_tool_results, _bubble_text
from src.agent.loop_summaries import (
    _approved_result_line, _memory_list_summary_from_tool_output, _ody_qwen_terminal_tool_summary,
)
from src.agent.loop_tool_surface import _allow_visual_tool_evidence_for_model
from src.agent.loop_verifier import _VERIFIER_EFFECTFUL_TOOLS
from src.tools.execution import execute_tool_block, format_tool_result
from src.tools.types import ToolBlock
from src.tools.outcome import stamp as _outcome_stamp
from src.tools.runtime.authority import active_request_authority, replace_active_authority
from src.tools.turn_contract import canonical_tool
from src.trust.capabilities import (
    tool_result_is_own_data, tool_result_is_successful, tool_result_should_arm_gate,
)

logger = logging.getLogger("src.agent.loop")


async def note_approved_call(st, approved):
    """The user approved ``approved``: its later calls in this chat are not held again."""
    try:
        from src.trust import chat_grants as _chat_grants
        if _chat_grants.enabled():
            await asyncio.to_thread(_chat_grants.release, st.session_id, approved.tool_name)
    except Exception:
        logger.debug("held chat grants not released", exc_info=True)
    # Approved tool's later chat calls not held again. Never API token, outside-sandbox, Vault or
    # always-ask holds.
    from src.trust.approvals.exceptions import approval_persists as _approval_persists
    if (st.session_id and not st.delegated_credential and str(st.review_source or "chat") != "automation"
            and not str(st.review_source or "").startswith("lookout")
            and _approval_persists(st.run_security, approved.tool_name, approved.content)):
        try:
            from src.trust import chat_grants as _chat_grants
            if await asyncio.to_thread(_chat_grants.record_approval, st.session_id,
                                       approved.tool_name, approved.effects):
                _effects = set(st.run_security.chat_approvals.get(approved.tool_name, ()))
                _effects.update(_chat_grants.change_effects(approved.effects))
                st.run_security.chat_approvals[approved.tool_name] = frozenset(_effects)
            from src.chat import folders as _chat_folders
            for _cross in await asyncio.to_thread(
                    _chat_folders.grant_keys, approved.tool_name, approved.content):
                if await asyncio.to_thread(_chat_grants.record_approval, st.session_id,
                                           _cross, approved.effects):
                    _effects = set(st.run_security.chat_approvals.get(_cross, ()))
                    _effects.update(_chat_grants.change_effects(approved.effects))
                    st.run_security.chat_approvals[_cross] = frozenset(_effects)
        except Exception:
            logger.debug("chat approval not recorded", exc_info=True)


def _call_rights(st):
    """(disabled tools, policy) of the approved call alone: Ask / Plan picked after it was held does not stop it.
    Call it in the call's own task; the rest of the turn keeps the chat's type."""
    disabled, policy = set(st.disabled_tools) | st._caller_hard_denials, st.tool_policy
    only = st.exact_approval.mode_only
    if not only or not st.approval_matches:
        return disabled, policy
    authority = active_request_authority()
    if authority is not None:
        replace_active_authority(replace(authority, denied=authority.denied - only))
    if policy is not None:
        policy = replace(policy, disabled_tools=frozenset(policy.disabled_tools) - only)
    return {n for n in disabled if canonical_tool(n) not in only}, policy


async def approval_run_call(st):
    """Exact approval: check the grant and run the approved call."""
    st.approved = st.exact_approval.pending
    st.approved_block = ToolBlock(st.approved.tool_name, st.approved.content)
    st.approved_display = st.approved.content.strip()
    st.approval_matches = st.exact_approval.matches(
        owner=st.owner,
        session_id=st.session_id,
        tool_name=st.approved.tool_name,
        content=st.approved.content,
        workspace=st.workspace,
    )
    if st.approval_matches:
        yield (
            "data: "
            + json.dumps(
                {
                    "type": "tool_start",
                    "tool": st.approved.tool_name,
                    "command": st.approved_display[:240],
                    "full_command": st.approved_display,
                    "round": 0,
                    "approved": True,
                    "approval_digest": st.approved.digest[:16],
                }
            )
            + "\n\n"
        )
    st.approved_progress_q = asyncio.Queue()

    async def _push_approved_progress(payload):
        await st.approved_progress_q.put(payload)
    st._push_approved_progress = _push_approved_progress

    async def _run_approved_tool():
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
            disabled, policy = _call_rights(st)
            return await execute_tool_block(
                st.approved_block,
                session_id=st.session_id,
                disabled_tools=disabled,
                tool_policy=policy,
                owner=st.owner,
                progress_cb=st._push_approved_progress,
                workspace=st.workspace,
                security_context=st.run_security,
                exact_approval=st.exact_approval,
                client_runtime_context=st.client_runtime_context,
            )
        finally:
            await st.approved_progress_q.put(None)

    _teacher_skill_token = None
    if (st.approved.tool_name == "manage_skills"
            and str(st.approved.origin_run_id or "").startswith("teacher-skill-")):
        from src.tools.impl.system import TRUSTED_TEACHER_SKILL
        _teacher_skill_token = TRUSTED_TEACHER_SKILL.set(True)
    try:
        approved_tool_task = asyncio.create_task(_run_approved_tool())
    finally:
        if _teacher_skill_token is not None:
            TRUSTED_TEACHER_SKILL.reset(_teacher_skill_token)
    if st.approval_matches:
        await note_approved_call(st, st.approved)
    try:
        while True:
            progress_event = await st.approved_progress_q.get()
            if progress_event is None:
                break
            yield (
                "data: "
                + json.dumps(
                    {
                        "type": "tool_progress",
                        "tool": st.approved.tool_name,
                        "round": 0,
                        "approved": True,
                        **progress_event,
                    }
                )
                + "\n\n"
            )
        st.desc, st.approved_result = await approved_tool_task
    finally:
        if not approved_tool_task.done():
            approved_tool_task.cancel()
            try:
                await approved_tool_task
            except (asyncio.CancelledError, Exception):
                pass
    st.total_tool_calls += 1

    _approved_payload = {}
    try:
        _decoded_approved = json.loads(st.approved.content or "{}")
        if isinstance(_decoded_approved, dict):
            _approved_payload = _decoded_approved
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    st._approved_action = str(_approved_payload.get("action") or "").strip().lower()
    if not st._approved_action:
        _approved_lines = str(st.approved.content or "").strip().splitlines()
        st._approved_action = _approved_lines[0].lower() if _approved_lines else ""
    if tool_result_is_successful(st.approved_result):
        for doc_event in _document_stream_events(st.approved_block):
            yield format_sse(doc_event)
    if st.approved_result.get("action") == "suggest":
        yield (
            "data: "
            + json.dumps(
                {
                    "type": "doc_suggestions",
                    "doc_id": st.approved_result.get("doc_id"),
                    "suggestions": st.approved_result.get("suggestions", []),
                }
            )
            + "\n\n"
        )
    elif st.approved_result.get("doc_id") and st.approved_result.get("content") is not None:
        yield (
            "data: "
            + json.dumps(
                {
                    "type": "doc_update",
                    "doc_id": st.approved_result["doc_id"],
                    "title": st.approved_result.get("title", ""),
                    "language": st.approved_result.get("language", ""),
                    "content": st.approved_result.get("content", ""),
                    "version": st.approved_result.get("version", 1),
                }
            )
            + "\n\n"
        )


async def approval_record_result(st):
    """Exact approval: record the approved call's result for round 1."""
    if st.approved_result.get("ui_event"):
        yield (
            "data: "
            + json.dumps({"type": "ui_control", "data": st.approved_result})
            + "\n\n"
        )

    approved_output = str(
        st.approved_result.get("output")
        or st.approved_result.get("stdout")
        or st.approved_result.get("response")
        or st.approved_result.get("results")
        or st.approved_result.get("content")
        or st.approved_result.get("error")
        or "(no output)"
    )
    if (
        st.approved.tool_name == "manage_memory"
        and st._approved_action in {"list", "index"}
        and tool_result_is_successful(st.approved_result)
    ):
        st._memory_listing_summary = _memory_list_summary_from_tool_output(approved_output)
        if st._memory_listing_summary:
            st._compact_memory_list_turn = (
                st.review_source != "lookout" and not st._interactive_chat_turn)
    try:
        from src.tools.describe import describe as _describe_approved
        _approved_describe = _describe_approved(
            st.approved.tool_name, st.approved.content, approved_output,
            ok=st.approved_result.get("exit_code") in (0, None), structured=st.approved_result)
    except Exception:
        _approved_describe = {}
    approved_event = {
        "type": "tool_output",
        "tool": st.approved.tool_name,
        "command": st.approved_display[:240] if st.approval_matches else "",
        "output": _bubble_text(approved_output),
        "exit_code": st.approved_result.get("exit_code"),
        "approved": True,
        "approval_digest": st.approved.digest[:16],
        "armed": bool(tool_result_should_arm_gate(st.approved.tool_name, st.approved_result, st.approved.content)),
    }
    _outcome_stamp(approved_event, st.approved_result)
    # first-hand read of untrusted source.
    approved_event["firsthand"] = bool(approved_event["armed"] and _source_trust_mod().result_firsthand(
        st.approved.tool_name, st.approved_result, st.approved.content))
    if approved_event["armed"]:
        from src.trust.capabilities import process_source_label
        approved_event["armed_source"] = str(process_source_label(
            st.approved.tool_name, st.approved_result, st.approved.content) or st.approved.tool_name)
    if tool_result_is_own_data(st.approved.tool_name, st.approved_result):
        approved_event["own_data"] = True
    if _approved_describe:
        approved_event["describe"] = _approved_describe
    for key in (
        "image_url",
        "image_id",
        "image_prompt",
        "image_model",
        "image_size",
        "image_quality",
        "doc_id",
        "title",
        "language",
        "content",
        "version",
        "action",
        "ui_event",
        "diff",
        "media",
    ):
        if key in st.approved_result:
            approved_event[key] = st.approved_result[key]
    if isinstance(st.approved_result.get("vault_reveal"), dict):
        approved_event["vault_reveal"] = st.approved_result["vault_reveal"]
    if isinstance(st.approved_result.get("vault_proposal"), dict):
        approved_event["vault_proposal"] = st.approved_result["vault_proposal"]
    if isinstance(st.approved_result.get("wiki_rewrite"), dict):
        approved_event["wiki_rewrite"] = st.approved_result["wiki_rewrite"]
    if st.approved_result.get("images"):
        approved_image = st.approved_result["images"][0]
        approved_event["screenshot"] = (
            f"data:{approved_image['mimeType']};base64,{approved_image['data']}"
        )
    yield "data: " + json.dumps(approved_event) + "\n\n"
    if st.approved.tool_name == "host_shell" and _is_host_bridge_failure_result(st.approved_result):
        _bridge_response = _host_bridge_failure_response()
        st.full_response = _bridge_response
        yield (
            "data: "
            + json.dumps({"type": "final_response", "content": _bridge_response})
            + "\n\n"
        )
        st._approved_read_completed = True
        st._approved_result_injected = True
    elif not tool_result_is_successful(st.approved_result) and (
        st.approved_result.get("error")
        or st.approved_result.get("blocked")
        or st.approved_result.get("approval_required")
        or st.approved_result.get("exit_code") not in (None, 0)
    ):
        _approval_error = str(
            st.approved_result.get("error")
            or st.approved_result.get("output")
            or f"exit code {st.approved_result.get('exit_code')}"
        ).strip()
        _approval_response = (
            f"The approved {st.approved.tool_name} action could not run: "
            f"{_approval_error}"
        )
        st.full_response = _approval_response
        yield (
            "data: "
            + json.dumps({"type": "final_response", "content": _approval_response})
            + "\n\n"
        )
        st._approved_read_completed = True
        st._approved_result_injected = True
    if st.approved_result.get("image_url"):
        yield (
            "data: "
            + json.dumps(
                {
                    "type": "generated_image",
                    "url": st.approved_result["image_url"],
                    **{
                        key: st.approved_result[key]
                        for key in (
                            "image_url",
                            "image_id",
                            "image_prompt",
                            "image_model",
                            "image_size",
                            "image_quality",
                        )
                        if key in st.approved_result
                    },
                }
            )
            + "\n\n"
        )

    approved_audio_id = st.approved_result.get("audio_id")
    if approved_audio_id and st.approved.tool_name == "text_to_speech":
        approved_anchor = f"\n\n[Play audio](#audio-{approved_audio_id})\n"
        st.full_response += approved_anchor
        yield "data: " + json.dumps({"delta": approved_anchor}) + "\n\n"
    approved_research_id = st.approved_result.get("research_session_id")
    if approved_research_id:
        approved_anchor = (
            f"\n\n[Open in Research](#research-{approved_research_id})\n"
        )
        st.full_response += approved_anchor
        yield "data: " + json.dumps({"delta": approved_anchor}) + "\n\n"
    approved_tool_event = {
        "round": 0,
        "tool": st.approved.tool_name,
        "desc": st.desc,
        "command": st.approved_display[:240] if st.approval_matches else "",
        "output": _bubble_text(approved_output),
        "exit_code": st.approved_result.get("exit_code"),
        "approved": True,
        "approval_digest": st.approved.digest[:16],
        "armed": approved_event["armed"],
        "firsthand": approved_event["firsthand"],
        **({"armed_source": approved_event["armed_source"]} if approved_event.get("armed_source") else {}),
    }
    _outcome_stamp(approved_tool_event, st.approved_result)
    if approved_event.get("own_data"):
        approved_tool_event["own_data"] = True
    if _approved_describe:
        approved_tool_event["describe"] = _approved_describe
    for key in (
        "image_url",
        "image_prompt",
        "image_model",
        "image_size",
        "image_quality",
        "diff",
    ):
        if st.approved_result.get(key):
            approved_tool_event[key] = st.approved_result[key]
    if isinstance(st.approved_result.get("vault_proposal"), dict):
        approved_tool_event["vault_proposal"] = st.approved_result["vault_proposal"]
    if isinstance(st.approved_result.get("wiki_rewrite"), dict):
        approved_tool_event["wiki_rewrite"] = st.approved_result["wiki_rewrite"]
    if isinstance(st.approved_result.get("vault_reveal"), dict):
        approved_tool_event["vault_reveal"] = st.approved_result["vault_reveal"]
    if st.approved_result.get("doc_id"):
        approved_tool_event["doc_id"] = st.approved_result["doc_id"]
        approved_tool_event["doc_title"] = st.approved_result.get("title", "")
    st.tool_events.append(approved_tool_event)
    if st.approved.tool_name in _VERIFIER_EFFECTFUL_TOOLS:
        st._effectful_used = True
    formatted_approved_result = format_tool_result(st.desc, st.approved_result, st.approved.tool_name)
    _append_tool_results(
        st.messages,
        "",
        [],
        [formatted_approved_result],
        [formatted_approved_result],
        False,
        0,
        tool_result_records=[
            {
                "tool_name": st.approved.tool_name,
                "content": st.approved.content,
                "result": st.approved_result,
                "text": formatted_approved_result,
            }
        ],
        allow_visual_evidence=_allow_visual_tool_evidence_for_model(st.model),
    )
    _approved_effectful = (
        tool_result_is_successful(st.approved_result)
        and (
            (st.approved.tool_name == "change_task" and st._approved_action in {"add", "create", "update", "edit", "delete", "remove", "complete", "reopen"})
            or st.approved.tool_name in {"change_entity", "entity_facts", "link_entities"}
            or (st.approved.tool_name == "manage_skills" and st._approved_action in {"add", "edit", "patch", "publish", "delete", "remove"})
            or (st.approved.tool_name == "manage_memory" and st._approved_action in {"add", "edit", "update", "delete", "delete_all"})
            or (st.approved.tool_name in {"create_document", "edit_document", "update_document"})
        )
    )
    if _approved_effectful:
        st.full_response = _approved_result_line(approved_output)
        # Replace approval draft, don't append.
        yield 'data: ' + json.dumps({"type": "final_response", "content": st.full_response}) + "\n\n"
        st._approved_effectful_completed = True
        st._approved_result_injected = True
    _approved_terminal_summary = ""
    if (
        tool_result_is_successful(st.approved_result)
        and st._qwen38_tool_router
        and not _approved_effectful
    ):
        _approved_terminal_summary = _ody_qwen_terminal_tool_summary({
            "tool": st.approved.tool_name,
            "command": st.approved.content,
            "output": approved_output,
        }).strip()
        if not _approved_terminal_summary and st.approved.tool_name in {
            "manage_memory",
            "save_automation", "automation_settings", "control_automation",
            "find_entities", "change_entity", "entity_facts", "link_entities",
            "manage_research",
            "find_tasks", "change_task", "organise_tasks",
            "manage_documents",
            "manage_skills",
            "list_sessions",
            "search_chats",
            "read_chat",
            "host_shell",
        }:
            _approved_terminal_summary = approved_output.strip()
    if _approved_terminal_summary:
        st.full_response = _approved_terminal_summary
        yield (
            'data: '
            + json.dumps({"type": "final_response", "content": _approved_terminal_summary})
            + "\n\n"
        )
        st._approved_read_completed = True
    st._approved_result_injected = True
