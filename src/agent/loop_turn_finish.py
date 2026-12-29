"""Turn finish: unattended synthesis, web/email synthesis, terminal summaries, metrics."""

import asyncio
import json
import logging
import re
import time
from core.sse import format_sse
from src.agent.evidence import EvidenceLedger
from src.agent.loop_answer_gates import answer_shown
from src.agent.loop_calendar import _linkify_calendar_titles_from_tool_events
from src.agent.loop_common import (
    _is_calendar_read_event, _resolved_tool_event_name, _visible_response_text, CALENDAR_AGENDA_ACTIONS,
)
from src.agent.loop_email import (
    _email_attachment_list_requested, _email_attachment_summaries_from_tool_events,
    _email_attachment_summary_from_tool_output, _email_compact_summary_from_read_summaries,
    _email_list_summary_from_tool_output, _email_lookup_needs_post_synthesis,
    _email_lookup_request_from_messages, _email_read_evidence_from_tool_output,
    _email_read_summaries_from_tool_events, _email_read_summary_from_tool_output,
    _email_state_bulk_terminal_summary, _email_summary_requested, _email_urgent_summary_from_read_summaries,
    _linkify_email_titles_from_tool_events,
)
from src.agent.loop_reply_text import (
    _is_tool_preamble, _looks_like_agent_reasoning_preamble, _normalize_ody_qwen_text_artifacts,
    _strip_trailing_done,
)
from src.agent.loop_results import (
    _append_tool_results, _bubble_text, _compact_web_search_tool_text_for_model, _compute_final_metrics,
    _usage_bucket_summary,
)
from src.agent.loop_summaries import (
    _calendar_detail_requested, _calendar_list_summary_from_tool_output,
    _document_list_summary_from_tool_output, _document_read_summary_from_tool_output,
    _memory_list_summary_from_tool_output,
    _ody_qwen_terminal_tool_summary,
    _skills_list_summary_from_tool_output,
)
from src.agent.loop_tool_surface import _allow_visual_tool_evidence_for_model, _is_qwen38_tool_router
from src.agent.loop_verifier import _empty_response_fallback
from src.agent.loop_web import (
    _looks_like_web_preamble_only_response, _looks_like_web_retry_preamble, _looks_like_web_source_dump,
    _web_evidence_text, _web_search_answer_from_evidence, _web_search_queries_overlap,
    _web_search_query_from_block, _web_search_query_is_actionable, _web_search_requested_unit_postprocess,
    _web_search_safety_touch_hygiene_postprocess, _web_search_terminal_summary_should_replace,
)
from src.agent.teacher_escalation import request_teacher_takeover
from src.constants import NINFER_WIRE_KEY
from src.models.context import estimate_tokens
from src.models.text_helpers import strip_closed_think_blocks
from src.tools.execution import execute_tool_block, format_tool_result
from src.tools.parsing import parse_tool_blocks, strip_tool_blocks
from src.tools.runtime.authority import active_request_authority
from src.tools.types import ToolBlock
from src.trust.capabilities import tool_result_is_successful

logger = logging.getLogger("src.agent.loop")


async def finish_unattended(st):
    """Finish: rounds exhausted, unattended synthesis."""
    if st._exhausted_rounds and st._round_limit is not None:
        logger.info(
            "[agent] round cap (%d) reached mid-task — emitting rounds_exhausted",
            st._round_limit,
        )
        yield format_sse({"type": "rounds_exhausted", "rounds": st._round_limit})

    _unattended_empty_final = not _visible_response_text(
        strip_closed_think_blocks(strip_tool_blocks(
            st.full_response or "", executed_spans=st._turn_executed_spans))
    ).strip()
    _unattended_final_recovery = (
        "unattended_round_exhaustion"
        if st._exhausted_rounds
        else (
            "unattended_empty_recovery"
            if _unattended_empty_final
            else "unattended_preamble_recovery"
        )
    )
    if (
        st._unattended_native_runtime
        and st.tool_events
        and (
            st._exhausted_rounds
            or _unattended_empty_final
            or _looks_like_agent_reasoning_preamble(st.full_response)
        )
    ):
        try:
            from src.models.llm_core import llm_call_async

            _exhaustion_media_evidence_note = ""
            _exhaustion_latest_screenshot = next(
                (
                    str(event.get("screenshot"))
                    for event in reversed(st.tool_events)
                    if isinstance(event, dict)
                    and str(event.get("screenshot") or "").startswith("data:image/")
                ),
                "",
            )
            if _exhaustion_latest_screenshot and not _is_qwen38_tool_router(st.model):
                _exhaustion_media_evidence_note = (
                    " The attached image is the latest bounded visual observation "
                    "from the media tool. Inspect its pixels directly "
                    "and do not claim that the loaded media or frames are unavailable."
                )
            _exhaustion_instruction = (
                    (
                        "The unattended run has reached its tool-round limit. "
                        if st._exhausted_rounds
                        else (
                            "Your last response was empty. "
                            if _unattended_empty_final
                            else "Your last response was internal analysis, not a user-facing answer. "
                        )
                    )
                    + "Do not call or describe more tools. Give the concise final answer to the "
                    "original user now, using only evidence already present above. If "
                    "the evidence is incomplete, state the best-supported answer and "
                    "briefly identify the uncertainty."
                    + _exhaustion_media_evidence_note
            )
            _exhaustion_content: Any = _exhaustion_instruction
            if _exhaustion_latest_screenshot and not _is_qwen38_tool_router(st.model):
                _exhaustion_content = [
                    {"type": "text", "text": _exhaustion_instruction},
                    {
                        "type": "image_url",
                        "image_url": {"url": _exhaustion_latest_screenshot},
                    },
                ]
            _exhaustion_synthesis_messages = list(st.messages) + [{
                "role": "user",
                "content": _exhaustion_content,
            }]
            _exhaustion_raw = await llm_call_async(
                url=st.endpoint_url,
                model=st.model,
                messages=_exhaustion_synthesis_messages,
                headers=st.headers,
                temperature=0.2,
                max_tokens=max(256, min(int(st.max_tokens or 2048), 2048)),
                timeout=60,
                max_retries=1,
                thinking_mode="off",
            )
            _exhaustion_final = _visible_response_text(
                strip_closed_think_blocks(strip_tool_blocks(_exhaustion_raw or "", executed_spans=()))
            ).strip()
        except Exception as _exhaustion_exc:
            logger.warning(
                "[agent] unattended exhaustion final synthesis failed: %s",
                _exhaustion_exc,
            )
            _exhaustion_final = ""
        if _exhaustion_final:
            st.full_response = _exhaustion_final
            st.round_texts.append(_exhaustion_final)
            yield (
                "data: "
                + json.dumps({
                    "type": "final_response",
                    "content": st.full_response,
                    "fallback": _unattended_final_recovery,
                })
                + "\n\n"
            )

    # Stray Lookout closing markers never reach the saved reply
    from src.trust.prompt_security import strip_lookout_marks
    _unmarked = strip_lookout_marks(st.full_response)
    if _unmarked != st.full_response:
        st.full_response = _unmarked
        _last_before = str(st.round_texts[-1] or "") if st.round_texts else ""
        st.round_texts[:] = [strip_lookout_marks(t) if isinstance(t, str) else t for t in st.round_texts]
        if st._interactive_chat_turn and _last_before.strip() and st.round_texts[-1] != _last_before:
            yield format_sse({"type": "round_text_masked", "text": st.round_texts[-1] if st.round_texts else "",
                              "round": st.round_num})
        elif not st._interactive_chat_turn and not st.tool_events and _unmarked.strip():
            yield format_sse({"type": "final_response", "content": st.full_response})
    if st._tui_test_summary_text and not st.full_response.strip():
        st.full_response = st._tui_test_summary_text
        yield format_sse({"type": "final_response", "content": st.full_response})
    if not st.full_response.strip():
        for _event in reversed(st.tool_events):
            if _resolved_tool_event_name(_event) != "host_shell":
                continue
            _event_command = str(_event.get("command") or "")
            if not re.search(
                r"(?:pytest|npm\s+(?:run\s+)?test|make\s+test|go\s+test|cargo\s+test)",
                _event_command,
                re.IGNORECASE,
            ):
                continue
            _event_output = str(_event.get("output") or "").strip()
            if _event_output:
                st.full_response = _event_output
                yield format_sse({"type": "final_response", "content": st.full_response})
            break
    st.full_response, _fallback_chunk = _empty_response_fallback(
        st.full_response, st.round_reasoning, st.tool_events, st._unoffered_asked
    )
    if _fallback_chunk:
        yield _fallback_chunk

    # Never persist raw tool-call JSON as prose. Only executed text calls go.
    st.full_response = _visible_response_text(st.full_response, executed_spans=st._turn_executed_spans)
    if re.match(r"^Done\b", st.full_response, re.IGNORECASE):
        without_trailing_done = _strip_trailing_done(st.full_response)
        if without_trailing_done:
            st.full_response = without_trailing_done
    if st._ody_qwen_finetune_model or st._qwen38_tool_router:
        _normalized_full_response = _normalize_ody_qwen_text_artifacts(st.full_response)
        if _normalized_full_response != st.full_response:
            st.full_response = _normalized_full_response
            if not st.tool_events:
                yield format_sse({"type": "final_response", "content": st.full_response})
        else:
            st.full_response = _normalized_full_response
    st._web_retry_preamble = _looks_like_web_retry_preamble(st.full_response)


async def finish_web_email(st):
    """Finish: web search and email lookup synthesis."""
    if answer_shown(st):
        st._email_lookup_synthesized = False
        st._response_before_tool_summary = st.full_response
        st._action_summary_selected = False
        return
    if (
        st._web_search_completed
        and not st._artifact_mutation_only_mode
        and st._last_web_search_output
        and st._web_retry_preamble
        and not (st._qwen38_tool_router and st._contextual_public_web_followup)
        and not st._explicit_no_web_lookup
        and "web_search" not in st.disabled_tools
    ):
        _retry_source_block = None
        try:
            for _candidate_block in parse_tool_blocks(st._last_web_retry_round_response or st.full_response):
                if _candidate_block.tool_type == "web_search":
                    _candidate_query = _web_search_query_from_block(_candidate_block)
                    if _candidate_query and _web_search_query_is_actionable(_candidate_query):
                        _retry_source_block = _candidate_block
                        break
        except Exception:
            _retry_source_block = None
        _retry_block = _retry_source_block
        _retry_query = _web_search_query_from_block(_retry_block) if _retry_block is not None else ""
        if _retry_query and any(_web_search_queries_overlap(_retry_query, q) for q in st._web_search_queries):
            _retry_query = re.sub(r"\s+", " ", f"{_retry_query} official source").strip()
            _retry_block = ToolBlock("web_search", json.dumps({"query": _retry_query}, ensure_ascii=False))
        if _retry_query:
            logger.info("[agent] running one-shot web retry after retry preamble: %r", _retry_query[:180])
            yield (
                "data: "
                + json.dumps({
                    "type": "tool_start",
                    "tool": "web_search",
                    "command": _retry_query,
                    "full_command": _retry_query,
                    "round": st._last_round_num + 1,
                    "fallback": "web_retry_preamble",
                })
                + "\n\n"
            )
            try:
                _retry_desc, _retry_result = await execute_tool_block(
                    _retry_block,
                    session_id=st.session_id,
                    disabled_tools=set(st.disabled_tools) | st._caller_hard_denials,
                    tool_policy=st.tool_policy,
                    owner=st.owner,
                    workspace=st.workspace,
                    security_context=st.run_security,
                    active_document_id=(
                        getattr(st.active_document, "id", None)
                        if st.active_document is not None
                        else None
                    ),
                    client_runtime_context=st.client_runtime_context,
                )
            except Exception as _retry_exc:
                logger.warning("[agent] web retry-preamble fallback failed: %s", _retry_exc)
                _retry_desc = "web_search"
                _retry_result = {
                    "error": str(_retry_exc),
                    "exit_code": 1,
                    "output": "",
                }
            _retry_output = str(
                _retry_result.get("output")
                or _retry_result.get("results")
                or _retry_result.get("stdout")
                or _retry_result.get("error")
                or ""
            )
            yield (
                "data: "
                + json.dumps({
                    "type": "tool_output",
                    "tool": "web_search",
                    "command": _retry_query,
                    "output": _bubble_text(_retry_output),
                    "exit_code": _retry_result.get("exit_code"),
                    "fallback": "web_retry_preamble",
                })
                + "\n\n"
            )
            if not _retry_result.get("error") and _retry_output:
                st._web_search_queries.append(_retry_query)
                st._web_search_user_text = _web_evidence_text(st._last_user, st._web_search_queries)
                st._last_web_search_output = _retry_output
                st.full_response = ""
                _retry_formatted = format_tool_result(_retry_desc, _retry_result, "web_search")
                _retry_model_formatted = _compact_web_search_tool_text_for_model(_retry_formatted)
                _retry_record = {
                    "tool_name": "web_search",
                    "desc": _retry_desc,
                    "content": _retry_block.content,
                    "result": _retry_result,
                    "text": _retry_model_formatted,
                }
                st.tool_events.append({
                    "round": st._last_round_num + 1,
                    "model": st.model,
                    "endpoint_id": st.requested_endpoint_id,
                    "endpoint_label": st.requested_endpoint_label,
                    "tool": "web_search",
                    "desc": _retry_desc,
                    "command": _retry_query,
                    "output": _bubble_text(_retry_output),
                    "exit_code": _retry_result.get("exit_code"),
                    "fallback": "web_retry_preamble",
                })
                _append_tool_results(
                    st.messages,
                    "",
                    [],
                    [_retry_formatted],
                    [_retry_model_formatted],
                    False,
                    st._last_round_num + 1,
                    tool_result_records=[_retry_record],
                    allow_visual_evidence=_allow_visual_tool_evidence_for_model(st.model),
                )
    if (
        st._web_search_completed
        and not st._artifact_mutation_only_mode
        and st._last_web_search_output
        and (
            not st.full_response.strip()
            or _looks_like_web_source_dump(st.full_response)
            or st._web_retry_preamble
            or _is_tool_preamble(st.full_response)
            or _looks_like_web_preamble_only_response(st.full_response)
            or re.search(r"(?m)^\s*Source:\s*https?://", st.full_response)
            or re.search(
                r"\bmodel provider returned no usable output\b|\bno usable output\b|"
                r"\bmodel provider stopped before writing a final answer\b|"
                r"\bcouldn'?t pull a clean answer together\b",
                st.full_response,
                re.IGNORECASE,
            )
        )
    ):
        try:
            from src.models.llm_core import llm_call_async

            _synth_messages = list(st.messages) + [{
                "role": "user",
                "content": (
                    "Using ONLY the web search results already returned above, write "
                    "the final answer to the user's latest question now. Do not list "
                    "sources as a search-results block. Do not call tools. If the "
                    "results are insufficient, say that briefly and name what evidence "
                    "is missing. For product, hardware, software, launch, or release "
                    "questions, explicitly distinguish announced/revealed dates from "
                    "release/ship/availability dates; a future release is not current "
                    "or available yet."
                    + (
                        " Your web_search queries this turn: "
                        + "; ".join(dict.fromkeys(q for q in st._web_search_queries if q)) + "."
                        if st._web_search_queries else ""
                    )
                ),
            }]
            _raw = await llm_call_async(
                url=st.endpoint_url,
                model=st.model,
                messages=_synth_messages,
                headers=st.headers,
                temperature=0.3,
                max_tokens=st.max_tokens,
                timeout=60,
            )
            _web_model_summary = _visible_response_text(
                strip_tool_blocks(_raw or "", executed_spans=())
            ).strip()
        except Exception as _e:
            logger.warning(f"[agent] web final synthesis retry failed: {_e}")
            _web_model_summary = ""
        if _web_model_summary and re.search(
            r"\bcouldn'?t pull a clean answer together\b|\bplease retry the request\b|"
            r"\bnot enough clear evidence\b",
            _web_model_summary,
            re.IGNORECASE,
        ):
            _web_model_summary = ""
        if not _web_model_summary:
            _web_model_summary = _web_search_answer_from_evidence(
                st._web_search_user_text,
                st._last_web_search_output,
            )
        if _web_model_summary:
            st.full_response = _web_model_summary
            yield format_sse({'type': 'final_response', 'content': st.full_response})
    st._email_lookup_synthesized = False
    _email_lookup_request = _email_lookup_request_from_messages(st.messages, st._last_user)
    _email_lookup_events = [
        event
        for event in (st.tool_events or [])
        if _resolved_tool_event_name(event) in {"read_email", "mcp__email__read_email"}
        and tool_result_is_successful(event)
    ]
    if _email_lookup_events and _email_lookup_needs_post_synthesis(
        st._last_user,
        st.tool_events,
    ):
        _email_evidence_parts: list[str] = []
        _email_evidence_chars = 0
        for _event in _email_lookup_events[-8:]:
            _part = _email_read_evidence_from_tool_output(_event.get("output") or "")
            if not _part:
                continue
            _remaining = 24000 - _email_evidence_chars
            if _remaining <= 0:
                break
            _part = _part[:_remaining]
            _email_evidence_parts.append(_part)
            _email_evidence_chars += len(_part)
        if _email_evidence_parts:
            try:
                from src.constants import EMAIL_SYNTH_ANSWER_TOKENS, UI_HELPER_TIMEOUT_SECONDS
                from src.models.llm_core import helper_call_kwargs, llm_call_async
                from src.models.text_helpers import strip_helper_reply

                _email_synth_raw = await llm_call_async(
                    url=st.endpoint_url,
                    model=st.model,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "Answer the user's email fact-finding request using only the "
                                "email evidence below. Give the answer first and be concise. "
                                "Do not dump or reproduce whole emails. If the evidence does not "
                                "contain the requested fact, say exactly that and identify the "
                                "best next email or attachment to inspect. Do not call tools."
                            ),
                        },
                        {
                            "role": "user",
                            "content": (
                                f"Request: {_email_lookup_request}\n\n"
                                "EMAIL EVIDENCE:\n\n"
                                + "\n\n---\n\n".join(_email_evidence_parts)
                            ),
                        },
                    ],
                    headers=st.headers,
                    temperature=0.1,
                    timeout=UI_HELPER_TIMEOUT_SECONDS,
                    **helper_call_kwargs(EMAIL_SYNTH_ANSWER_TOKENS),
                )
                _email_synth = strip_closed_think_blocks(
                    strip_tool_blocks(strip_helper_reply(_email_synth_raw or ""), executed_spans=())
                ).strip()
            except Exception as _email_synth_error:
                logger.warning("[agent] email lookup synthesis failed: %s", _email_synth_error)
                _email_synth = ""
            if _email_synth:
                st.full_response = _email_synth
                st._email_lookup_synthesized = True
                yield format_sse({'type': 'final_response', 'content': st.full_response})

    st._response_before_tool_summary = st.full_response
    st._action_summary_selected = False


def finish_terminal_summary(st):
    """Finish: deterministic terminal summaries."""
    if st._awaiting_user or answer_shown(st):
        return
    if st.tool_events and st._deterministic_terminal_eligible and not st._verified_coding_summary_emitted:
        _multi_read_email_summaries = _email_read_summaries_from_tool_events(st.tool_events)
        _multi_attachment_summaries = _email_attachment_summaries_from_tool_events(st.tool_events)
        _bulk_email_state_summary = _email_state_bulk_terminal_summary(st.tool_events, user_text=st._last_user)
        if _bulk_email_state_summary:
            st.full_response = _bulk_email_state_summary
            st._action_summary_selected = True
        _work_events = [_e for _e in st.tool_events if isinstance(_e, dict) and not _e.get("context_only")]
        _shell_echo_ok = (
            len(_work_events) == 1
            and _resolved_tool_event_name(_work_events[0]) in {"bash", "host_shell"}
            and not any(isinstance(_m, dict) and (_m.get("metadata") or {}).get("steer")
                        for _m in st.messages)
        )
        for _ev in reversed(st.tool_events):
            if st._action_summary_selected:
                break
            _tool_name = _resolved_tool_event_name(_ev)
            # A refused / failed call never becomes the answer ("Created document X" after exit 1)
            if _tool_name not in {"bash", "host_shell"} and (
                    _ev.get("blocked") or _ev.get("exit_code") not in (None, 0)):
                continue
            if (
                len(_multi_read_email_summaries) > 1
                and _tool_name in {"read_email", "mcp__email__read_email"}
            ):
                continue
            if (
                len(_multi_attachment_summaries) > 1
                and _tool_name in {"download_attachment", "mcp__email__download_attachment"}
            ):
                continue
            if (
                _tool_name in {"download_attachment", "mcp__email__download_attachment"}
                and _visible_response_text(st._response_before_tool_summary)
            ):
                continue
            if _tool_name not in {
                "send_email",
                "mcp__email__send_email",
                "reply_to_email",
                "mcp__email__reply_to_email",
                "manage_email",
                "mcp__email__manage_email",
                "list_emails",
                "mcp__email__list_emails",
                "search_emails",
                "mcp__email__search_emails",
                "read_email",
                "mcp__email__read_email",
                "download_attachment",
                "mcp__email__download_attachment",
                "scan_email_unsubscribes",
                "mcp__email__scan_email_unsubscribes",
                "unsubscribe_email",
                "mcp__email__unsubscribe_email",
                "ui_control",
                "create_document",
                "update_document",
                "edit_document",
                "manage_documents",
                "manage_memory",
                "find_automations", "save_automation", "automation_settings", "control_automation",
                "web_search",
                "bash",
                "host_shell",
            } and not _is_calendar_read_event(_ev):
                continue
            if _tool_name == "web_fetch" and st._web_search_completed:
                continue
            # failed/blocked shell error never replaces model's visible answer.
            if (
                _tool_name in {"bash", "host_shell"}
                and (not _shell_echo_ok or _ev.get("blocked") or _ev.get("exit_code") not in (None, 0))
                and _visible_response_text(st.full_response)
                and not _looks_like_agent_reasoning_preamble(st.full_response)
            ):
                continue
            if (
                _visible_response_text(st.full_response)
                and not _looks_like_agent_reasoning_preamble(st.full_response)
                and (_tool_name in {
                "send_email",
                "mcp__email__send_email",
                "reply_to_email",
                "mcp__email__reply_to_email",
                "manage_email",
                "mcp__email__manage_email",
                "unsubscribe_email",
                "mcp__email__unsubscribe_email",
                "list_emails",
                "mcp__email__list_emails",
                "search_emails",
                "mcp__email__search_emails",
                "read_email",
                "mcp__email__read_email",
                "download_attachment",
                "mcp__email__download_attachment",
                "manage_documents",
                "manage_memory",
                "find_automations", "save_automation", "automation_settings", "control_automation",
                "web_search",
                } or _is_calendar_read_event(_ev))
            ):
                continue
            _action_summary = _ody_qwen_terminal_tool_summary(_ev, user_text=st._last_user)
            if _action_summary:
                if (
                    _tool_name == "web_search"
                    and not _web_search_terminal_summary_should_replace(st.full_response, _action_summary)
                ):
                    continue
                st.full_response = _action_summary
                st._action_summary_selected = True
                break
        if len(_multi_read_email_summaries) > 1 and not st._email_lookup_synthesized:
            if re.search(r"\b(?:urgent|important|priority|pressing|action\s+needed)\b", st._last_user, re.IGNORECASE):
                st.full_response = _email_urgent_summary_from_read_summaries(
                    _multi_read_email_summaries
                )
            elif _email_summary_requested(st._last_user):
                st.full_response = _email_compact_summary_from_read_summaries(
                    _multi_read_email_summaries,
                    user_text=st._last_user,
                )
            else:
                st.full_response = "\n\n---\n\n".join(_multi_read_email_summaries)
        elif len(_multi_attachment_summaries) > 1 and not _visible_response_text(st._response_before_tool_summary):
            st.full_response = "\n\n---\n\n".join(_multi_attachment_summaries)

        for _ev in ([] if st._action_summary_selected or len(_multi_read_email_summaries) > 1 or len(_multi_attachment_summaries) > 1 else reversed(st.tool_events)):
            if isinstance(_ev, dict) and _ev.get("context_only"):
                continue
            _tool_name = _resolved_tool_event_name(_ev)
            if _tool_name in {
                "send_email",
                "mcp__email__send_email",
                "reply_to_email",
                "mcp__email__reply_to_email",
                "manage_email",
                "mcp__email__manage_email",
                "ui_control",
            } and st.full_response.strip() != (st._response_before_tool_summary or "").strip():
                break
            _tool_action = ""
            try:
                _cmd_args = json.loads(_ev.get("command") or "{}")
                if isinstance(_cmd_args, dict):
                    _tool_action = str(_cmd_args.get("action") or "").lower()
            except Exception:
                _tool_action = str(_ev.get("command") or "").strip().splitlines()[0].lower()
            if _tool_name == "find_tasks" and _tool_action in CALENDAR_AGENDA_ACTIONS:
                if _visible_response_text(st.full_response) and not _looks_like_agent_reasoning_preamble(st.full_response):
                    break
                _calendar_summary = _calendar_list_summary_from_tool_output(
                    _ev.get("output") or "",
                    include_details=_calendar_detail_requested(st._last_user),
                    user_text=st._last_user,
                )
                if _calendar_summary:
                    st.full_response = _calendar_summary
                break
            if _tool_name == "manage_memory" and _tool_action in {"list", "index"}:
                if _visible_response_text(st.full_response):
                    break
                _memory_summary = _memory_list_summary_from_tool_output(_ev.get("output") or "")
                if _memory_summary:
                    st.full_response = _memory_summary
                break
            if _tool_name == "manage_skills" and _tool_action in {"list", "index"}:
                if _visible_response_text(st.full_response):
                    break
                _skills_summary = _skills_list_summary_from_tool_output(_ev.get("output") or "")
                if _skills_summary:
                    st.full_response = _skills_summary
                break
            if _tool_name == "find_automations" and _tool_action in ("list", ""):
                if _visible_response_text(st.full_response):
                    break
                _automations_summary = str(_ev.get("output") or "").strip()
                if _automations_summary.startswith("AI: "):
                    _automations_summary = _automations_summary[4:].strip()
                if _automations_summary:
                    st.full_response = _automations_summary
                break
            if _tool_name == "manage_documents" and _tool_action in {"list", "search", "find"}:
                if _visible_response_text(st.full_response):
                    break
                _documents_summary = _document_list_summary_from_tool_output(_ev.get("output") or "")
                if _documents_summary:
                    st.full_response = _documents_summary
                break
            if _tool_name == "manage_documents" and _tool_action in {"read", "view", "open", "get"}:
                if _visible_response_text(st.full_response):
                    break
                _documents_summary = _document_read_summary_from_tool_output(_ev.get("output") or "")
                if _documents_summary:
                    st.full_response = _documents_summary
                break
            if _tool_name in {"list_emails", "mcp__email__list_emails"}:
                _email_summary = _email_list_summary_from_tool_output(
                    _ev.get("output") or "",
                    attachments_only=_email_attachment_list_requested(st._last_user),
                )
                if _email_summary and (
                    not _visible_response_text(st.full_response)
                    or "No reliable empty-inbox result" in _email_summary
                ):
                    st.full_response = _email_summary
                break
            if _tool_name in {"read_email", "mcp__email__read_email"}:
                if _visible_response_text(st.full_response):
                    break
                _email_summary = _email_read_summary_from_tool_output(_ev.get("output") or "")
                if _email_summary:
                    st.full_response = _email_summary
                break
            if _tool_name in {"download_attachment", "mcp__email__download_attachment"}:
                _attachment_summary = _email_attachment_summary_from_tool_output(_ev.get("output") or "")
                if _attachment_summary and not _visible_response_text(st.full_response):
                    st.full_response = _attachment_summary
                break


async def finish_metrics(st):
    """Finish: final answer, metrics, completion decision, teacher hook, done."""
    if st._web_search_completed and st.full_response.strip():
        st.full_response = _web_search_safety_touch_hygiene_postprocess(
            st._web_search_user_text,
            st.full_response,
        )
        st.full_response = _web_search_requested_unit_postprocess(
            st._web_search_user_text,
            st.full_response,
        )

    if st.tool_events and st.full_response.strip():
        def _linked(text):
            for linkify in (_linkify_email_titles_from_tool_events,
                            _linkify_calendar_titles_from_tool_events):
                text = linkify(text, st.tool_events)
            return text
        st.full_response = _linked(st.full_response)
        _shown = [i for i, t in enumerate(st.round_texts) if _visible_response_text(str(t or ""))]
        if answer_shown(st):
            _last = str(st.round_texts[_shown[-1]]) if _shown else ""
            for _idx in _shown:
                st.round_texts[_idx] = _linked(st.round_texts[_idx])
            if _shown and st.round_texts[_shown[-1]] != _last and not st._answer_kept:
                yield format_sse({"type": "round_text_masked", "text": st.round_texts[_shown[-1]], "round": st.round_num})
        elif st.round_texts and st._interactive_chat_turn and (
                not _shown or str(st.round_texts[_shown[-1]]).strip() not in st.full_response):
            st.round_texts.append(st.full_response.strip())
            for _rows in (st.round_models, st.round_endpoint_ids, st.round_endpoint_labels):
                if _rows:
                    _rows.append(_rows[-1])
        elif _shown:
            st.round_texts[_shown[-1]] = st.full_response.strip()

    if (
        st.tool_events
        and st.full_response.strip()
        and not answer_shown(st)
        and st.full_response.strip() != (st._response_before_tool_summary or "").strip()
        and st.full_response.strip() not in (st._response_before_tool_summary or "")
    ):
        _final_delta = st.full_response.strip()
        yield format_sse({'type': 'final_response', 'content': _final_delta})
    elif (
        (st._ody_qwen_finetune_model or st._qwen38_tool_router)
        and st._web_search_completed
        and st.full_response.strip()
        and not answer_shown(st)
    ):
        yield format_sse({'type': 'final_response', 'content': st.full_response.strip()})

    if ((st._compact_memory_list_turn or st._compact_document_list_turn) and st.full_response.strip()
            and not answer_shown(st)):
        yield format_sse({'type': 'final_response', 'content': st.full_response})

    total_duration = time.time() - st.total_start
    final_context_tokens = estimate_tokens(st.messages)
    metrics = _compute_final_metrics(
        st._last_route_request_messages, st.full_response, total_duration, st.time_to_first_token,
        st._last_route_context_length, st.real_input_tokens, st.real_output_tokens,
        st.has_real_usage, st.tool_events, st.round_texts, model=st.actual_model,
        round_models=st.round_models,
        round_endpoint_ids=st.round_endpoint_ids,
        round_endpoint_labels=st.round_endpoint_labels,
        last_round_input_tokens=st.last_round_input_tokens,
        request_context_tokens=final_context_tokens,
        prep_timings=st.prep_timings,
        backend_gen_tps=st.backend_gen_tps,
        backend_prefill_tps=st.backend_prefill_tps,
        real_cost_usd=st.real_cost_usd,
        endpoint_url=st.endpoint_url,
    )
    if st.real_cached_input_tokens or getattr(st, "cache_reported", False):
        metrics["cached_input_tokens"] = st.real_cached_input_tokens
    if st._echo_delivered:
        from src.agent.transcript_echo import ECHO_FLAG
        metrics[ECHO_FLAG] = True
    if (not st._wire_bounds and ((not getattr(st, "tool_blocks", None)
                                  and not getattr(st, "native_tool_calls", None))
                                 or getattr(st, "_awaiting_user", False))):
        try:
            from src.agent.loop_results import _turn_wire_bounds
            st._wire_bounds = _turn_wire_bounds(st.messages)
            st._wire_user = st.messages[st._wire_bounds[1]] if st._wire_bounds else None
        except Exception:
            logger.debug("late ninfer wire bounds skipped", exc_info=True)
    if st._wire_bounds and st._echo_seen:
        logger.info("[ninfer-wire] turn not saved exactly: transcript echo nudged it (the trail replays it)")
    if st._wire_bounds and not st._echo_seen:
        try:
            from src.models.ninfer_wire import snapshot as _wire_snapshot
            from src.models.reasoning_effort import replay_thinking as _replay_thinking
            _card_end = bool(st._awaiting_user and (st.tool_blocks or st.native_tool_calls))
            if (not st.tool_blocks and not st.native_tool_calls) or _card_end:
                _bounds = st._wire_bounds
                if not (0 <= _bounds[1] < len(st.messages)) or st.messages[_bounds[1]] is not st._wire_user:
                    from src.agent.loop_results import _turn_wire_bounds
                    _bounds = _turn_wire_bounds(st.messages) or _bounds
                _wire = _wire_snapshot(st.messages, _bounds[0], _bounds[1], st._wire_user,
                                       st.full_response if _card_end else st.round_response,
                                       "" if _card_end or not _replay_thinking(st.endpoint_url, st.model)
                                       else st.round_reasoning,
                                       card_calls=_card_calls(st) if _card_end else None)
                if _wire:
                    metrics[NINFER_WIRE_KEY] = _wire
        except Exception:
            logger.debug("ninfer wire snapshot skipped", exc_info=True)
    metrics["requested_model"] = st.requested_model
    metrics["endpoint_id"] = st.actual_endpoint_id
    metrics["endpoint_label"] = st.actual_endpoint_label
    try:
        _skill_turn_auth = active_request_authority()
        if _skill_turn_auth is not None and getattr(_skill_turn_auth, "request_id", None):
            metrics["skill_turn"] = _skill_turn_auth.request_id
    except Exception:
        pass
    if isinstance(st.actual_endpoint_cost_tracked, bool):
        metrics["endpoint_cost_tracked"] = st.actual_endpoint_cost_tracked
    usage_summary = _usage_bucket_summary(st.usage_buckets)
    if usage_summary:
        metrics.update(usage_summary)
        if not st.backend_gen_tps and total_duration > 0:
            metrics["tokens_per_second"] = round(
                usage_summary["output_tokens"] / total_duration,
                2,
            )
    try:
        from src.agent.prompt.usage import apply_to_metrics as _apply_prompt_usage
        _last_bucket = st.usage_buckets[-1] if st.usage_buckets else {}
        await asyncio.to_thread(
            _apply_prompt_usage,
            metrics,
            st._last_route_request_messages,
            st._last_route_tools,
            provider_tokens=(
                _last_bucket.get("input_tokens", 0)
                if _last_bucket.get("usage_source") == "real"
                else 0
            ),
            context_length=st._last_route_context_length,
        )
    except Exception:
        logger.debug("prompt usage metrics skipped", exc_info=True)
    metrics["requested_endpoint_id"] = st.requested_endpoint_id
    metrics["requested_endpoint_label"] = st.requested_endpoint_label
    _evidence_ledger = EvidenceLedger.from_tool_events(
        st.tool_events,
        st._completion_requirements,
    )
    _completion_decision = _evidence_ledger.evaluate(
        exhausted=st._exhausted_rounds,
        awaiting_user=st._awaiting_user,
    )
    metrics["evidence_events"] = _evidence_ledger.to_list()
    metrics["completion_requirements"] = st._completion_requirements.to_dict()
    metrics["completion_decision"] = _completion_decision.to_dict()
    yield (
        "data: "
        + json.dumps({
            "type": "completion_decision",
            "data": _completion_decision.to_dict(),
        })
        + "\n\n"
    )
    yield format_sse({'type': 'metrics', 'data': metrics})

    if not st._is_teacher_run and not st.guide_only and not st._awaiting_user:
        request_teacher_takeover(
            student_endpoint_url=st.endpoint_url,
            student_messages=st.messages,
            student_tool_events=st.tool_events,
            student_reply=st.full_response,
            owner=st.owner,
            session_id=st.session_id,
            workspace=st.workspace,
            disabled_tools=set(st.disabled_tools) | st._caller_hard_denials,
            tool_policy=st.tool_policy,
            active_document=st.active_document,
            active_email=st.active_email,
            turn_contract=st.turn_contract,
            request_authority=active_request_authority(),
            external_untrusted_context_seen=st.run_security.external_untrusted_context_seen,
            client_runtime_context=st.client_runtime_context,
            plan_mode=st.plan_mode,
            delegated_credential=st.delegated_credential,
        )

    yield "data: [DONE]\n\n"


def _card_calls(st) -> list:
    """Call ids of the round that ended the turn on a card (its tool_events' last round)."""
    events = [e for e in (st.tool_events or []) if isinstance(e, dict)]
    if not events:
        return []
    def rnd(e):
        try:
            return int(e.get("round") or 1)
        except (TypeError, ValueError):
            return 1
    last = max(rnd(e) for e in events)
    return [str(e.get("call_id")) for e in events if rnd(e) == last and e.get("call_id")]

