"""Tool dispatch for one round: per-call result handling and terminal shortcuts."""

import json
import logging
import re
from core.jsonutil import loads_or
from core.sse import format_sse
from dataclasses import replace
from pathlib import Path
from src.agent.draft_cards import cards as _draft_cards
from src.agent.evidence import (
    command_has_mutation_effect, command_is_test, command_is_validation, EvidenceLedger,
)
from src.agent.loop_answer_gates import link_line
from src.agent.loop_artifacts import (
    _artifact_source_evidence_ready, _completed_artifact_acquisition_tools_to_remove,
    _workspace_mutation_tool_block,
)
from src.agent.loop_calendar import (
    _calendar_open_panel_snapshot_command, _inherit_calendar_open_range_from_tool_events,
)
from src.agent.loop_common import (
    _is_calendar_read, _read_only_shell_command, _resolved_tool_event_name, _source_trust_mod,
    _tui_host_command_text,
)
from src.agent.loop_email import (
    _email_count_requested, _email_read_summary_from_tool_output, _email_reply_draft_requested,
    _email_reply_suggestion_requested, _email_summary_requested,
)
from src.agent.loop_evidence_requests import _read_file_targets_artifact
from src.agent.loop_reply_text import _looks_like_agent_reasoning_preamble, _normalize_ody_qwen_text_artifacts
from src.agent.loop_requests import _is_email_document_obj
from src.agent.loop_results import (
    _bubble_text, _compact_web_search_tool_text_for_model, _record_spill_path, _resolved_tool_call_id,
)
from src.agent.loop_summaries import (
    _calendar_detail_requested, _calendar_list_summary_from_tool_output,
    _ody_qwen_terminal_tool_summary, _skills_list_summary_from_tool_output,
)
from src.agent.loop_turn_state import BREAK
from src.agent.loop_verifier import _VERIFIER_EFFECTFUL_TOOLS
from src.agent.loop_web import _web_search_terminal_summary_should_replace
from src.tools import budget as _tool_budget
from src.tools.execution import execute_tool_block, format_tool_result
from src.tools.outcome import stamp as _outcome_stamp
from core.tool_outcome import failure_kind
from src.tools.parsing import strip_tool_blocks
from src.tools.runtime.journal import current_journal
from src.tools.types import ToolBlock
from src.trust.capabilities import (
    tool_result_is_own_data, tool_result_is_successful, tool_result_should_arm_gate,
)

logger = logging.getLogger("src.agent.loop")


async def tool_result_followups(st):
    """Tool result: document actions, notes, automations."""
    if st.is_doc_tool and "action" in st.result:
        action = st.result["action"]
        title = st.result.get("title", "")
        ver = st.result.get("version", "?")
        if action == "create":
            st.output_text = f'Document created: "{title}" (v{ver})'
        elif action == "edit":
            st.output_text = f'Document edited: "{title}" (v{ver}, {st.result.get("applied", 0)} edit(s))'
        elif action == "update":
            st.output_text = f'Document updated: "{title}" (v{ver})'
    elif "stdout" in st.result:
        raw = st.result["stdout"] or st.result["stderr"] or st.result.get("error", "")
        st.output_text = _bubble_text(raw)
    elif "output" in st.result:
        raw = st.result["output"] or ""
        st.output_text = _bubble_text(raw)
    elif "response" in st.result:
        label = st.result.get("model", st.result.get("session_name", "AI"))
        st.output_text = _bubble_text(f"{label}: {st.result['response']}")
    elif "content" in st.result:
        st.output_text = _bubble_text(st.result["content"])
    elif "results" in st.result:
        st.output_text = _bubble_text(st.result["results"])
    if st.block.tool_type == "manage_memory" and st.result.get("memory_id"):
        _memory_id_text = str(st.result.get("memory_id") or "").strip()
        if _memory_id_text and _memory_id_text not in st.output_text:
            st.output_text = (st.output_text.rstrip() + f"\nMemory id: {_memory_id_text}").strip()
    elif "session_id" in st.result and "name" in st.result:
        st.output_text = f"Session created: {st.result['name']} (id: {st.result['session_id']})"
    elif "success" in st.result:
        st.output_text = (
            f"Written: {st.result.get('path', '')}"
            if st.result["success"]
            else f"Error: {st.result.get('error', '')}"
        )
    elif "error" in st.result:
        st.output_text = _bubble_text(st.result["error"])

    if st.block.tool_type in {
        "draft_email",
        "mcp__email__draft_email",
        "draft_email_reply",
        "mcp__email__draft_email_reply",
    } and not st.result.get("doc_id"):
        _draft_doc_match = re.search(r"#document-([0-9a-fA-F-]{8,64})", st.output_text)
        if not _draft_doc_match:
            _draft_doc_match = re.search(r"document ID:\s*([0-9a-fA-F-]{8,64})", st.output_text, re.IGNORECASE)
        if _draft_doc_match:
            st.result["doc_id"] = _draft_doc_match.group(1)
            st.result.setdefault("title", "Email draft")
            st.result.setdefault("language", "email")

    if st.block.tool_type == "ui_control":
        _inherit_calendar_open_range_from_tool_events(st.result, st.tool_events)

    if st._notice_ctx is not None and st._draft_card_payload is None:
        try:
            st._draft_card_payload = _draft_cards.record_notice(
                st._notice_ctx, st.result, owner=st.owner, session_id=st.session_id,
                origin_run_id=st.run_security.run_id,
                untrusted_seen=st._notice_untrusted)
        except Exception:
            logger.warning("draft notice not recorded", exc_info=True)
        if st._draft_card_payload is not None:
            yield format_sse({"type": "draft_card", "data": st._draft_card_payload, **({"call_id": st.tool_call_id, "tool_call_id": st.tool_call_id} if st.tool_call_id else {})})

    try:
        from src.tools.describe import describe as _describe_tool
        st._tool_describe = _describe_tool(
            st.block.tool_type, st.full_command or st.block.content, st.output_text,
            ok=failure_kind(st.result) in ("ok", "partial", "held"), structured=st.result)
    except Exception:
        st._tool_describe = {}
    st._changed_paths = []
    tool_output_data = {"type": "tool_output", "tool": st.block.tool_type, "command": st.cmd_display, "output": st.output_text, "exit_code": st.result.get("exit_code"), "execution_attempted": st._execution_attempted, "blocked": bool(st.result.get("blocked", False))}
    _outcome_stamp(tool_output_data, st.result)
    tool_output_data["armed"] = bool(tool_result_should_arm_gate(st.block.tool_type, st.result, st.block.content))
    # first-hand untrusted read.
    tool_output_data["firsthand"] = bool(tool_output_data["armed"] and _source_trust_mod().result_firsthand(
        st.block.tool_type, st.result, st.block.content))
    tool_output_data["desc"] = st.desc
    if tool_result_is_own_data(st.block.tool_type, st.result):
        tool_output_data["own_data"] = True
    if st.result.get("policy") == "plan_first_hold":
        tool_output_data["held"] = True
    if isinstance(st.result.get("mcp_held"), dict):
        tool_output_data["mcp_held"] = st.result["mcp_held"]
    if st.result.get("policy") == "exact_tool_approval_unrunnable":
        tool_output_data["unrunnable"] = True
    if st.run_security.chat_taint_marked and st.run_security.taint_seen:
        tool_output_data["outside_content"] = True
    if st._tool_describe:
        tool_output_data["describe"] = st._tool_describe
    if st._runtime_action is not None:
        st._runtime_action.normalize(st.block, 'agent_loop compatibility adapters')
        st._runtime_action.finish(st.result)
        tool_output_data['action_receipt'] = st._runtime_action.to_dict()
        _journal = current_journal()
        st._changed_paths = _journal.changed_paths(st._runtime_action.action_id)[:20] if _journal is not None else []
        if st._changed_paths:
            tool_output_data["changed_paths"] = st._changed_paths
    if st.block.tool_type in {
        "manage_email",
        "mcp__email__manage_email",
        "unsubscribe_email",
        "mcp__email__unsubscribe_email",
    }:
        _email_tool_args = loads_or(st.full_command or "{}", None)
        if isinstance(_email_tool_args, dict):
            tool_output_data["tool_args"] = _email_tool_args
    if st.tool_call_id:
        tool_output_data.update({"call_id": st.tool_call_id, "tool_call_id": st.tool_call_id})
    if st.is_doc_tool and "action" in st.result:
        tool_output_data.update({
            "doc_id": st.result.get("doc_id"),
            "document_action": st.result.get("action"),
            "document_title": st.result.get("title", ""),
            "document_language": st.result.get("language", ""),
            "document_version": st.result.get("version"),
            "document_content": st.result.get("content", ""),
        })
    elif st.block.tool_type in {
        "draft_email",
        "mcp__email__draft_email",
        "draft_email_reply",
        "mcp__email__draft_email_reply",
    } and st.result.get("doc_id"):
        tool_output_data.update({
            "doc_id": st.result.get("doc_id"),
            "document_action": "create",
            "document_title": st.result.get("title", ""),
            "document_language": st.result.get("language", "email"),
            "document_version": st.result.get("version", 1),
            "document_content": st.result.get("content", ""),
        })
    if st._pending_ask_user_event:
        tool_output_data["ask_user"] = st._pending_ask_user_event
    elif getattr(st, "_open_question_event", None):
        tool_output_data["ask_user"] = st._open_question_event
    if st._plan_card_payload is not None:
        tool_output_data["plan_card"] = st._plan_card_payload
    if isinstance(st.result.get("settings_changed"), list) and st.result["settings_changed"]:
        tool_output_data["settings_changed"] = st.result["settings_changed"]
    # server-derived undo record for "Undo this run". Never from client.
    try:
        from src.automations.run_undo import undo_fields as _run_undo_fields
        tool_output_data.update(_run_undo_fields(st.block.tool_type, st.full_command or st.block.content, st.result,
                                                 st.output_text))
    except Exception:
        pass
    if isinstance(st.result.get("vault_reveal"), dict):
        tool_output_data["vault_reveal"] = st.result["vault_reveal"]
    if isinstance(st.result.get("vault_proposal"), dict):
        tool_output_data["vault_proposal"] = st.result["vault_proposal"]
    if isinstance(st.result.get("wiki_rewrite"), dict):
        tool_output_data["wiki_rewrite"] = st.result["wiki_rewrite"]
    if isinstance(st.result.get("storyboard_card"), dict):
        tool_output_data["storyboard_card"] = st.result["storyboard_card"]
    if isinstance(st.result.get("video_card"), dict):
        tool_output_data["video_card"] = st.result["video_card"]
    if isinstance(st.result.get("message_card"), dict):
        tool_output_data["message_card"] = st.result["message_card"]
    if "ui_event" in st.result:
        tool_output_data["ui_event"] = st.result["ui_event"]
        for k in (
            "toggle_name", "state", "mode", "model", "endpoint_url",
            "theme_name", "colors",
            "panel", "view", "target_date",
            "settings_tab", "setting_keys",
        ):
            if k in st.result:
                tool_output_data[k] = st.result[k]
    for k in ("image_url", "image_id", "image_prompt", "image_model", "image_size", "image_quality",
              "visual_draft"):
        if k in st.result:
            tool_output_data[k] = st.result[k]
    if st.result.get("images"):
        img = st.result["images"][0]
        tool_output_data["screenshot"] = f"data:{img['mimeType']};base64,{img['data']}"
    if st.result.get("media"):
        tool_output_data["media"] = st.result["media"]
    if _is_calendar_read(st.block.tool_type, st.block.content):
        if isinstance(st.result.get("events"), list):
            tool_output_data["events"] = st.result.get("events")
    for key in (
        "memory_id", "note_id", "note_title", "automation_id",
        "research_session_id", "skill_name", "session_id",
        "doc_id", "document_id", "uid",
    ):
        if st.result.get(key) is not None:
            tool_output_data[key] = st.result[key]
    if "diff" in st.result:
        tool_output_data["diff"] = st.result["diff"]
    if st._draft_card_payload is not None:
        tool_output_data["draft"] = st._draft_card_payload
    if st.result.get("policy") == "draft_card_turn_end":
        tool_output_data["card_turn_end"] = True
    if ((st._pending_ask_user_event or st._plan_card_payload is not None
            or st._plan_change_payload is not None) and st.i < len(st.tool_blocks) - 1):
        tool_output_data["held_after"] = len(st.tool_blocks) - 1 - st.i
    if st._review_info:
        tool_output_data["review"] = st._review_info
    if st._decision_id:
        tool_output_data["decision_id"] = st._decision_id
        try:
            from src.trust.approvals import decision_log as _adl
            _ask = st.result.get("ask_user") if isinstance(st.result, dict) else None
            _adl.record_result(
                st._decision_id, st.result, executed=st._execution_attempted,
                approval_id=(_ask or {}).get("approval_id") if isinstance(_ask, dict) else None,
            )
        except Exception:
            logger.debug("decision log: result not recorded", exc_info=True)
    yield format_sse(tool_output_data)
    if st.host_bridge_failed:
        st._force_answer = True
        st.messages.append({
            "role": "system",
            "content": (
                "The host shell bridge failed to connect. Do not retry host_shell "
                "or substitute backend/container tools. Explain that the bridge "
                "is unavailable and state what the user must restart or reconnect."
            ),
        })
        st.flow = BREAK
        return
    if st.result.get("image_url"):
        generated_image_data = {"type": "generated_image", "url": st.result.get("image_url")}
        for k in ("image_url", "image_id", "image_prompt", "image_model", "image_size", "image_quality",
                  "visual_draft"):
            if k in st.result:
                generated_image_data[k] = st.result[k]
        yield format_sse(generated_image_data)

    if not st.result.get("error") and st.block.tool_type in {"read_email", "mcp__email__read_email"}:
        _email_read_output = (
            st.result.get("output")
            or st.result.get("response")
            or st.result.get("results")
            or st.result.get("content")
            or st.output_text
            or ""
        )
        _email_read_summary = _email_read_summary_from_tool_output(_email_read_output)
        if _email_read_summary:
            st.full_response = _email_read_summary
            st.round_response = ""
            yield (
                "data: "
                + json.dumps({"type": "final_response", "content": _email_read_summary})
                + "\n\n"
            )
            st._qwen_terminal_summary_completed = True
            st._ody_notes_tool_completed = True
            logger.info("[agent] completed email read from deterministic terminal summary")


    if (
        st._qwen38_tool_router
        and st.block.tool_type in {"update_document", "edit_document"}
        and st._deterministic_terminal_eligible
        and not st.result.get("error")
        and (
            st.result.get("doc_id")
            or re.search(
                r"\b(?:document updated|edit applied|updated)\b",
                str(
                    st.result.get("output")
                    or st.result.get("response")
                    or st.result.get("results")
                    or "",
                ),
                re.IGNORECASE,
            )
        )
    ):
        _doc_done_summary = (
            "Updated the active email draft."
            if _is_email_document_obj(st.active_document)
            else "Updated the active document."
        )
        st.full_response = _doc_done_summary
        st.round_response = ""
        yield (
            "data: "
            + json.dumps({"type": "final_response", "content": _doc_done_summary})
            + "\n\n"
        )
        st._qwen_terminal_summary_completed = True
        st._ody_notes_tool_completed = True

    if st.block.tool_type in ("find_automations", "save_automation", "control_automation"):
        _automations_action = ""
        try:
            _automations_args = json.loads(st.block.content or "{}")
            if isinstance(_automations_args, dict):
                _automations_action = str(_automations_args.get("action") or "").lower()
        except Exception:
            _automations_action = ""
        if st.block.tool_type == "find_automations":
            _automations_action = "list"
        _automations_text = ""
        if not st.result.get("error") and not st.result.get("wizard_preview"):
            _automations_text = str(
                st.result.get("response")
                or st.result.get("output")
                or st.result.get("results")
                or ""
            ).strip()
            if _automations_text.startswith("AI: "):
                _automations_text = _automations_text[4:].strip()
            if _automations_action != "list" and _automations_text and not re.match(r"^(done|created|updated|deleted|automation|proposed)\b", _automations_text, re.IGNORECASE):
                _automations_text = f"Done — {_automations_text}"
        if (
            _automations_text
            and st._deterministic_terminal_eligible
            and _automations_action != "list"
        ):
            _clean_current = strip_tool_blocks(
                st.full_response, executed_spans=st._turn_executed_spans).strip()
            if _automations_text not in _clean_current:
                _prefix = "\n\n" if _clean_current else ""
                st.full_response = (_clean_current + _prefix + _automations_text).strip()
                yield format_sse({"delta": _prefix + _automations_text})
            st._ody_notes_tool_completed = True


async def tool_terminal_shortcuts(st):
    """Tool result: deterministic terminal summaries."""
    if (
        (st._ody_qwen_finetune_model or st._qwen38_tool_router)
        and st._deterministic_terminal_eligible
        and tool_result_is_successful(st.result)
        and not (
            st.block.tool_type == "host_shell"
            and st._has_tui_host_bridge
            and st._post_effectful_mutation_done
        )
    ):
        _terminal_summary = _ody_qwen_terminal_tool_summary({
            "tool": st.block.tool_type,
            "desc": st.desc,
            "command": st.block.content,
            "output": st.result.get("output")
            or st.result.get("response")
            or st.result.get("results")
            or st.result.get("content")
            or st.output_text
            or "",
        }, user_text=st._last_user)
        if _is_calendar_read(st.block.tool_type, st.block.content) and _calendar_detail_requested(st._last_user):
            _terminal_summary = _calendar_list_summary_from_tool_output(
                st.result.get("output")
                or st.result.get("response")
                or st.result.get("results")
                or st.result.get("content")
                or st.output_text
                or "",
                include_details=True,
            )
        elif st.block.tool_type == "web_search" or (
            st.block.tool_type == "web_fetch" and st._web_search_completed
        ):
            _terminal_summary = ""
        elif (
            st.block.tool_type in {"read_email", "mcp__email__read_email"}
            and (_email_reply_draft_requested(st._last_user) or _email_reply_suggestion_requested(st._last_user))
        ):
            _terminal_summary = ""
        elif (
            st.block.tool_type in {"download_attachment", "mcp__email__download_attachment"}
            and _email_reply_suggestion_requested(st._last_user)
        ):
            _terminal_summary = ""
        if _terminal_summary:
            _terminal_summary = _normalize_ody_qwen_text_artifacts(_terminal_summary).strip()
            _clean_current = strip_tool_blocks(
                st.full_response, executed_spans=st._turn_executed_spans).strip()
            _terminal_tool_name = _resolved_tool_event_name({
                "tool": st.block.tool_type,
                "desc": st.desc,
            })
            if (
                st.block.tool_type == "web_search"
                and not _web_search_terminal_summary_should_replace(_clean_current, _terminal_summary)
            ):
                logger.info("[agent] preserving substantive model answer over web_search terminal summary")
                st._qwen_terminal_summary_completed = True
                st._ody_notes_tool_completed = True
                st.flow = BREAK
                return
            if _terminal_tool_name in {
                "download_attachment",
                "mcp__email__download_attachment",
            } or _is_calendar_read(_terminal_tool_name, st.block.content):
                logger.info("[agent] suppressed evidence terminal stream for %s", _terminal_tool_name)
                _terminal_summary = ""
            if not _terminal_summary:
                pass
            else:
                st.full_response = _terminal_summary
                st.round_response = ""
                if (
                    _terminal_tool_name in {
                        "read_email",
                        "mcp__email__read_email",
                    }
                    and (_email_summary_requested(st._last_user) or _email_count_requested(st._last_user))
                ):
                    logger.info("[agent] suppressed intermediate email terminal stream for summary/count request")
                elif _terminal_tool_name in {
                    "send_email",
                    "mcp__email__send_email",
                    "reply_to_email",
                    "mcp__email__reply_to_email",
                    "manage_email",
                    "mcp__email__manage_email",
                    "read_email",
                    "mcp__email__read_email",
                    "ui_control",
                    "list_email_accounts",
                    "mcp__email__list_email_accounts",
                    "list_emails",
                    "mcp__email__list_emails",
                    "search_emails",
                    "mcp__email__search_emails",
                    "web_fetch",
                    "web_search",
                    "create_document",
                    "update_document",
                    "edit_document",
                    "manage_documents",
                    "manage_memory",
                    "find_automations", "save_automation", "automation_settings", "control_automation",
                    "ls",
                    "list_files",
                    "bash",
                    "host_shell",
                }:
                    yield (
                        "data: "
                        + json.dumps({"type": "final_response", "content": _terminal_summary})
                        + "\n\n"
                    )
                    st._qwen_terminal_summary_completed = True
                elif _terminal_summary not in _clean_current:
                    yield format_sse({"delta": _terminal_summary})
                st._ody_notes_tool_completed = True

    if st._plan_card_payload is not None:
        if not str(st.full_response or "").strip():
            _plan_note = (f"Proposed plan: {st._plan_card_payload.get('title') or 'Plan'}. "
                          "Approve and run it, edit it, or drop it below.")
            if (st._plan_card_payload.get("brief") or {}).get("waiting"):
                _plan_note = (f"Proposed plan: {st._plan_card_payload.get('title') or 'Plan'}. It waits for your Start; "
                              "nothing changes before that.")
            elif st._plan_card_payload.get("status") == "approved":
                _plan_note = (f"Plan: {st._plan_card_payload.get('title') or 'Plan'}. Approved by "
                              "auto-review; it continues by itself (Stop or Drop below).")
            st.full_response = _plan_note
            if st.round_texts:
                st.round_texts[-1] = _plan_note
            yield 'data: ' + json.dumps({"type": "final_response", "content": _plan_note}) + '\n\n'
        yield format_sse({"type": "plan_card", "data": st._plan_card_payload})
    if st._plan_change_payload is not None:
        if not str(st.full_response or "").strip():
            _change_note = "The plan step change waits for your approval on the card below."
            st.full_response = _change_note
            if st.round_texts:
                st.round_texts[-1] = _change_note
            yield 'data: ' + json.dumps({"type": "final_response", "content": _change_note}) + '\n\n'
        yield format_sse({"type": "plan_change", "data": st._plan_change_payload})

    if st._pending_ask_user_event:
        _ask_question = str(st._pending_ask_user_event.get("question") or "").strip()
        if _ask_question:
            st.full_response = _ask_question
            if st.round_texts:
                st.round_texts[-1] = _ask_question
            yield (
                "data: "
                + json.dumps({"type": "final_response", "content": _ask_question})
                + "\n\n"
            )
        yield (
            format_sse({"type": "ask_user", "data": st._pending_ask_user_event})
        )
    elif getattr(st, "_open_question_event", None):
        yield format_sse({"type": "ask_user", "data": st._open_question_event})

    if st.block.tool_type in ("create_document", "update_document", "edit_document") and st.result.get("doc_id"):
        yield (
            'data: ' + json.dumps({
                "type": "doc_update",
                "doc_id": st.result["doc_id"],
                "title": st.result.get("title", ""),
                "language": st.result.get("language", ""),
                "content": st.result.get("content", ""),
                "version": st.result.get("version", 1),
            }) + '\n\n'
        )

    _rsid = st.result.get("research_session_id")
    if _rsid:
        _anchor = f"\n\n[Open in Research](#research-{_rsid})\n"
        yield link_line(st, _anchor)

    _audio_id = st.result.get("audio_id")
    if _audio_id and st.block.tool_type == "text_to_speech" and tool_result_is_successful(st.result):
        _anchor = f"\n\n[Play audio](#audio-{_audio_id})\n"
        yield link_line(st, _anchor)

    st.tool_event = {
        "round": st.round_num,
        "model": st._round_actual_model,
        "endpoint_id": st._round_actual_endpoint_id,
        "endpoint_label": st._round_actual_endpoint_label,
        "tool": _resolved_tool_event_name({
            "tool": st.block.tool_type,
            "desc": st.desc,
            "command": st.cmd_display,
            "output": st.output_text,
        }),
        "desc": st.desc,
        "command": st.cmd_display,
        "output": st.output_text,
        "exit_code": st.result.get("exit_code"),
    }
    _outcome_stamp(st.tool_event, st.result)
    if tool_result_is_own_data(st.block.tool_type, st.result):
        st.tool_event["own_data"] = True
    st.tool_event["armed"] = bool(tool_result_should_arm_gate(st.block.tool_type, st.result, st.block.content))
    st.tool_event["firsthand"] = bool(st.tool_event["armed"] and _source_trust_mod().result_firsthand(
        st.block.tool_type, st.result, st.block.content))
    if st.tool_event["armed"]:
        from src.trust.capabilities import process_source_label
        st.tool_event["armed_source"] = str(process_source_label(st.block.tool_type, st.result, st.block.content)
                                            or st.block.tool_type)
    if st._requested_host_command_text:
        st.tool_event["requested_command"] = st._requested_host_command_text
    if st.result.get("image_url"):
        for ik in ("image_url", "image_prompt", "image_model", "image_size", "image_quality", "visual_draft",
                   "visual_draft_vector", "image_id"):
            if st.result.get(ik):
                st.tool_event[ik] = st.result[ik]
        if "replaced" in st.result:
            st.tool_event["replaced"] = bool(st.result["replaced"])
    if st.result.get("images"):
        img = st.result["images"][0]
        if isinstance(img, dict) and img.get("data") and img.get("mimeType"):
            st.tool_event["screenshot"] = f"data:{img['mimeType']};base64,{img['data']}"
    if st.result.get("media"):
        st.tool_event["media"] = st.result["media"]
    if st.result.get("evidence_id"):
        st.tool_event["evidence_id"] = st.result["evidence_id"]
        _src = st.result.get("evidence_source")
        if isinstance(_src, dict) and _src.get("image_id"):
            st.tool_event["looked_image_id"] = str(_src["image_id"])
    if st.result.get("doc_id"):
        st.tool_event["doc_id"] = st.result["doc_id"]
        st.tool_event["doc_title"] = st.result.get("title", "")
    if _is_calendar_read(st.block.tool_type, st.block.content):
        if isinstance(st.result.get("events"), list):
            st.tool_event["events"] = st.result.get("events")
    if st.result.get("diff"):
        st.tool_event["diff"] = st.result["diff"]
    if st._pending_ask_user_event:
        st.tool_event["ask_user"] = st._pending_ask_user_event
    elif getattr(st, "_open_question_event", None):
        st.tool_event["ask_user"] = st._open_question_event
    if st._plan_card_payload is not None:
        st.tool_event["plan_card"] = st._plan_card_payload
    if st._plan_change_payload is not None:
        st.tool_event["plan_change"] = st._plan_change_payload
    if st._review_info:
        st.tool_event["review"] = st._review_info
    if st._tool_describe:
        st.tool_event["describe"] = st._tool_describe
    if isinstance(st.result.get("vault_proposal"), dict):
        st.tool_event["vault_proposal"] = st.result["vault_proposal"]
    if isinstance(st.result.get("wiki_rewrite"), dict):
        st.tool_event["wiki_rewrite"] = st.result["wiki_rewrite"]
    if isinstance(st.result.get("storyboard_card"), dict):
        st.tool_event["storyboard_card"] = st.result["storyboard_card"]
    if isinstance(st.result.get("video_card"), dict):
        st.tool_event["video_card"] = st.result["video_card"]
    if isinstance(st.result.get("message_card"), dict):
        st.tool_event["message_card"] = st.result["message_card"]
    if isinstance(st.result.get("vault_reveal"), dict):
        st.tool_event["vault_reveal"] = st.result["vault_reveal"]
    if st.result.get("policy") == "plan_first_hold":
        st.tool_event["held"] = True
    if st.result.get("policy") == "exact_tool_approval_unrunnable":
        st.tool_event["unrunnable"] = True
    if st.result.get("policy") == "draft_card_turn_end":
        st.tool_event["card_turn_end"] = True
    if st._draft_card_payload is not None:
        st.tool_event["draft"] = st._draft_card_payload
    if st._runtime_action is not None and getattr(st, "_changed_paths", None):
        st.tool_event["changed_paths"] = st._changed_paths
    if st.tool_call_id:
        st.tool_event["call_id"] = st.tool_call_id
    st.tool_events.append(st.tool_event)
    from src.agent.refused_calls import is_refusal as _is_refusal
    st._round_refused_flags.append(_is_refusal(st.result))


async def tool_result_events(st):
    """Tool result: UI control, verifier commands, output events."""
    if (
        st.block.tool_type == "ui_control"
        and tool_result_is_successful(st.result)
        and st.result.get("ui_event") == "open_panel"
        and st.result.get("panel") == "calendar"
    ):
        _calendar_snapshot_command = _calendar_open_panel_snapshot_command(st.result)
        if _calendar_snapshot_command:
            _calendar_snapshot_block = ToolBlock("find_tasks", _calendar_snapshot_command)
            _calendar_snapshot_disabled = set(st.disabled_tools)
            _calendar_snapshot_disabled.discard("find_tasks")
            _calendar_snapshot_policy = None
            if st.tool_policy is not None:
                _calendar_snapshot_policy = replace(
                    st.tool_policy,
                    disabled_tools=frozenset(
                        set(st.tool_policy.disabled_tools) - {"find_tasks"}
                    ),
                    hidden_tools=frozenset(
                        set(st.tool_policy.hidden_tools) - {"find_tasks"}
                    ),
                )
            try:
                yield (
                    format_sse({"type": "tool_start", "tool": "find_tasks", "command": _calendar_snapshot_command, "full_command": _calendar_snapshot_command, "round": st.round_num, "context_only": True, "triggered_by": "ui_control open_panel calendar"})
                )
                st._calendar_snapshot_desc, st._calendar_snapshot_result = await execute_tool_block(
                    _calendar_snapshot_block,
                    session_id=st.session_id,
                    disabled_tools=_calendar_snapshot_disabled,
                    tool_policy=_calendar_snapshot_policy,
                    owner=st.owner,
                    workspace=st.workspace,
                    security_context=st.run_security,
                    client_runtime_context=st.client_runtime_context,
                )
            except Exception as _calendar_snapshot_exc:
                logger.warning("Calendar open-panel context snapshot failed: %s", _calendar_snapshot_exc)
            else:
                _calendar_snapshot_output = ""
                _calendar_snapshot_exit_code = None
                if isinstance(st._calendar_snapshot_result, dict):
                    _calendar_snapshot_output = str(
                        st._calendar_snapshot_result.get("output")
                        or st._calendar_snapshot_result.get("results")
                        or st._calendar_snapshot_result.get("response")
                        or ""
                    )
                    _calendar_snapshot_exit_code = st._calendar_snapshot_result.get("exit_code")
                _calendar_snapshot_stream_event = {
                    "type": "tool_output",
                    "tool": "find_tasks",
                    "command": _calendar_snapshot_command,
                    "output": _bubble_text(_calendar_snapshot_output),
                    "exit_code": _calendar_snapshot_exit_code,
                    "context_only": True,
                    "triggered_by": "ui_control open_panel calendar",
                }
                if isinstance(st._calendar_snapshot_result, dict) and isinstance(st._calendar_snapshot_result.get("events"), list):
                    _calendar_snapshot_stream_event["events"] = st._calendar_snapshot_result.get("events")
                yield format_sse(_calendar_snapshot_stream_event)
                _calendar_snapshot_event = {
                    "round": st.round_num,
                    "model": st._round_actual_model,
                    "endpoint_id": st._round_actual_endpoint_id,
                    "endpoint_label": st._round_actual_endpoint_label,
                    "tool": "find_tasks",
                    "desc": st._calendar_snapshot_desc,
                    "command": _calendar_snapshot_command,
                    "output": _bubble_text(_calendar_snapshot_output),
                    "exit_code": _calendar_snapshot_exit_code,
                    "context_only": True,
                    "triggered_by": "ui_control open_panel calendar",
                }
                if isinstance(st._calendar_snapshot_result, dict) and isinstance(st._calendar_snapshot_result.get("events"), list):
                    _calendar_snapshot_event["events"] = st._calendar_snapshot_result.get("events")
                st.tool_events.append(_calendar_snapshot_event)
    if (
        st.block.tool_type in _VERIFIER_EFFECTFUL_TOOLS
        and not (
            st.block.tool_type == "bash"
            and _read_only_shell_command(st.block.content)
        )
    ):
        st._effectful_used = True
    if (
        st.block.tool_type in {"write_file", "edit_file", "apply_patch"}
        and tool_result_is_successful(st.result)
    ):
        st._post_effectful_mutation_done = True
        if (
            st._artifact_finish_correction_seen
            and (
                st._artifact_finish_convergence_sent
                or st._artifact_finish_post_correction_tool_used
            )
        ):
            st._artifact_finish_post_correction_mutation_seen = True
        if not st._workspace_read_before_mutation_paths:
            st._workspace_read_requires_mutation = False
    if (
        st._artifact_mutation_only_mode
        and tool_result_is_successful(st.result)
        and _workspace_mutation_tool_block(st.block)
    ):
        st._artifact_mutation_only_mode = False
        if st._artifact_recovery_relevant_tools is not None:
            st._relevant_tools = set(st._artifact_recovery_relevant_tools)
        _post_mutation_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        if not _post_mutation_evidence.missing_artifacts:
            if st._relevant_tools is not None:
                st._relevant_tools.difference_update(
                    _completed_artifact_acquisition_tools_to_remove()
                )
            logger.info(
                "[agent] artifact recovery mutation satisfied contract; "
                "restored verification surface without acquisition tools",
            )
        else:
            logger.info("[agent] artifact recovery mutation succeeded; restored tool surface")
    if (
        st._artifact_acquisition_recovery_active
        and tool_result_is_successful(st.result)
        and st.block.tool_type == "web_fetch"
        and _artifact_source_evidence_ready(st.tool_events, st._last_user)
    ):
        _acquisition_evidence = EvidenceLedger.from_tool_events(
            st.tool_events,
            st._completion_requirements,
        ).evaluate()
        if _acquisition_evidence.missing_artifacts:
            logger.info(
                "[agent] source evidence ready but artifact still missing; "
                "preserving acquisition+mutation recovery surface missing=%s",
                list(_acquisition_evidence.missing_artifacts),
            )
        else:
            st._artifact_acquisition_recovery_active = False
            if st._artifact_recovery_relevant_tools is not None:
                st._relevant_tools = set(st._artifact_recovery_relevant_tools)
            logger.info("[agent] native acquisition recovery succeeded; restored tool surface")
    if (
        st._terminal_completion_contract
        and st._completion_requirements.verifier_commands
        and st.block.tool_type in {
            "write_file", "edit_file", "apply_patch", "bash", "python", "host_shell",
        }
        and tool_result_is_successful(st.result)
        and (
            st.block.tool_type in {"write_file", "edit_file", "apply_patch"}
            or command_has_mutation_effect(st.block.content)
        )
    ):
        _declared_verifier = st._completion_requirements.verifier_commands[0]
        _verifier_already_pending = any(
            _declared_verifier in _tui_host_command_text(pending.content)
            for pending in st.tool_blocks[st.i + 1:]
        )
        if not _verifier_already_pending:
            _verifier_tool = (
                "host_shell" if st._tui_local_execution_turn else "bash"
            )
            _verifier_content = (
                json.dumps({"command": _declared_verifier})
                if _verifier_tool == "host_shell"
                else _declared_verifier
            )
            st.tool_blocks.append(ToolBlock(_verifier_tool, _verifier_content))
            logger.info(
                "[agent] queued adapter-declared verifier after mutation: %s",
                _declared_verifier,
            )
    if st.block.tool_type == "host_shell" and isinstance(st.result, dict):
        _job_id = str(st.result.get("job_id") or "").strip()
        _status = str(st.result.get("status") or "").lower()
        if _job_id and (
            st.result.get("detached")
            or _status in {"running", "unknown"}
        ):
            st._pending_host_shell_poll_job_id = _job_id
        elif (
            st._pending_host_shell_poll_job_id
            and (
                not _job_id
                or _job_id == st._pending_host_shell_poll_job_id
            )
            and _status not in {"running", "unknown"}
        ):
            st._pending_host_shell_poll_job_id = ""
    if (
        st.block.tool_type == "read_file"
        and tool_result_is_successful(st.result)
        and st._workspace_read_before_mutation_paths
    ):
        _read_content_path = str(st.block.content or "").strip().splitlines()[0]
        try:
            _read_args = json.loads(st.block.content or "")
            if isinstance(_read_args, dict):
                _read_content_path = str(
                    _read_args.get("path") or _read_content_path
                ).strip()
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
        st._workspace_read_before_mutation_paths = [
            path
            for path in st._workspace_read_before_mutation_paths
            if path != _read_content_path
            and Path(path).name != Path(_read_content_path).name
        ]
        st._workspace_read_requires_mutation = True
    if (
        st.block.tool_type in {"host_shell", "bash", "python", "read_file"}
        and tool_result_is_successful(st.result)
        and (
            st._post_edit_verification_nudge_sent
            or st._post_effectful_mutation_done
        )
        and (
            not st._post_edit_verification_required
            or (
                st.block.tool_type == "read_file"
                and st._artifact_readback_requested
                and st._post_effectful_mutation_done
                and (
                    not st._artifact_readback_target
                    or _read_file_targets_artifact(
                        st.block.content, st._artifact_readback_target
                    )
                )
            )
            or (
                st._tui_test_request
                and command_is_test(st.block.content)
            )
            or (
                not st._tui_test_request
                and command_is_validation(st.block.content)
            )
        )
    ):
        st._post_edit_verification_completed = True

    _tool_budget.use_window(st._initial_route_context_length or 0, st._tool_budget_prompt_tokens)
    formatted = format_tool_result(st.desc, st.result, st.block.tool_type)
    model_formatted = (
        _compact_web_search_tool_text_for_model(formatted)
        if st.block.tool_type == "web_search"
        else formatted
    )
    st.tool_results.append(formatted)
    st.tool_result_texts.append(model_formatted)
    st._tool_result_events.append(st.tool_event)
    _record_spill_path(st.tool_event, model_formatted)
    st.tool_result_records.append(
        {
            "tool_name": st.block.tool_type,
            "desc": st.desc,
            "content": st.block.content,
            "result": st.result,
            "text": model_formatted,
        }
    )
    if st.block.tool_type == "manage_skills" and tool_result_is_successful(st.result):
        _skills_args = loads_or(st.block.content, {}, type=object)
        if isinstance(_skills_args, dict) and str(_skills_args.get("action") or "").lower() in {
            "list", "index", "add", "edit", "patch", "publish", "delete"
        }:
            _skills_output = str(
                st.result.get("output")
                or st.result.get("response")
                or st.result.get("results")
                or st.result.get("content")
                or ""
            ).strip()
            _skills_action = str(_skills_args.get("action") or "").lower()
            if _skills_action in {"list", "index"}:
                st._qwen_skills_terminal_summary = _skills_list_summary_from_tool_output(
                    _skills_output
                )
            else:
                st._qwen_skills_terminal_summary = _skills_output
                if st._qwen_skills_terminal_summary.startswith("AI: "):
                    st._qwen_skills_terminal_summary = st._qwen_skills_terminal_summary[4:].strip()
            st._qwen_skills_tool_completed = True
    if (st.block.tool_type in ("save_automation", "control_automation") and tool_result_is_successful(st.result)
            and not st.result.get("wizard_preview")):
        try:
            _completed_automation_args = json.loads(st.block.content or "{}")
            st._completed_automation_action = (
                str(_completed_automation_args.get("action") or "").strip().lower()
                if isinstance(_completed_automation_args, dict)
                else ""
            )
        except (TypeError, json.JSONDecodeError):
            st._completed_automation_action = ""
        if st._completed_automation_action in {
            "create", "add", "edit", "update", "delete", "remove",
            "pause", "resume", "enable", "disable",
        }:
            st._qwen_explicit_effectful_completed = True
    if (
        st._qwen38_tool_router
        and st.block.tool_type == "manage_memory"
        and tool_result_is_successful(st.result)
        and str(st.block.content or "").splitlines()[0].strip().lower()
        in {"add", "delete", "edit"}
        and re.search(r"\b(?:memory|memories)\b", st._last_user, re.IGNORECASE)
    ):
        st._qwen_explicit_effectful_completed = True
    if (
        st.block.tool_type == "ui_control"
        and tool_result_is_successful(st.result)
        and str(st.block.content or "").strip().lower().startswith("open_panel ")
    ):
        st._qwen_terminal_summary_completed = True
        st._ody_notes_tool_completed = True
        if not st.full_response.strip() or _looks_like_agent_reasoning_preamble(st.full_response):
            _panel = str(st.result.get("panel") or "").strip()
            st.full_response = (
                f"The {_panel} panel is open."
                if _panel
                else str(st.result.get("results") or "Done.").strip()
            )
            if st.round_texts:
                st.round_texts[-1] = st.full_response
            yield (
                "data: "
                + json.dumps({"type": "final_response", "content": st.full_response})
                + "\n\n"
            )
    if (
        st.block.tool_type in ("create_document", "update_document", "edit_document")
        and not st.result.get("error")
    ):
        st._native_document_tool_completed = True
    if (st._pending_ask_user_event or st._plan_card_payload is not None
            or st._plan_change_payload is not None):
        _held_after = len(st.tool_blocks) - 1 - next(
            (k for k, b in enumerate(st.tool_blocks) if b is st.block), len(st.tool_blocks) - 1)
        if _held_after > 0 and st.tool_events and st.tool_events[-1].get("round") == st.round_num:
            st.tool_events[-1]["held_after"] = _held_after
            if st.result.get("approval_required"):
                from src.tools.approvals import held_back_events as _held_back
                for _left in _held_back([
                        (b, _resolved_tool_call_id(
                            st.converted_calls[j] if j < len(st.converted_calls) else None,
                            session_id=str(st.session_id or ""), round_num=st.round_num,
                            tool_index=j, tool_name=b.tool_type))
                        for j, b in enumerate(st.tool_blocks) if j > st.i], st.round_num):
                    st.tool_events.append(_left)
                    # Own row; bare tool_output would rewrite held row.
                    yield format_sse({"type": "tool_pending", "tool": _left["tool"], "command": _left["command"], "round": st.round_num, **({"call_id": _left["call_id"], "tool_call_id": _left["call_id"]} if _left.get("call_id") else {})})
                    yield format_sse({"type": "tool_output", **_left, **({"tool_call_id": _left["call_id"]} if _left.get("call_id") else {})})
        st.flow = BREAK
        return
