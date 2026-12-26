"""Agent loop tool results: bubble text, spills, tool-result messages, final metrics and usage."""

import re
import logging
import hashlib
from itertools import count
from typing import Any, Dict, List, Mapping, Optional
from src.models.context import estimate_tokens
from src.trust.prompt_security import untrusted_context_message
from src.trust.capabilities import (
    ResultIntegrity, capabilities_for_action, chat_taint_source_for_result, tool_result_should_arm_gate,
)
from src.tools import budget as _tool_budget
from src.agent.loop_common import _is_plain_user_message

logger = logging.getLogger("src.agent.loop")


def _bubble_text(text: Any) -> str:
    """Tool bubble text, cut to TOOL_BUBBLE_MAX_CHARS."""
    from src.constants import TOOL_BUBBLE_MAX_CHARS
    value = "" if text is None else (text if isinstance(text, str) else str(text))
    if len(value) <= TOOL_BUBBLE_MAX_CHARS:
        return value
    try:
        from src.tools.output_spill import save_full
        path = save_full(value)
    except Exception:
        path = None
    tail = f"; the whole output is in {path}" if path else ""
    return value[:TOOL_BUBBLE_MAX_CHARS] + f"\n... (truncated, {len(value)} chars total{tail})"


def _record_spill_path(event: Any, model_text: str) -> None:
    """Keep spill file path on saved tool event (``spill_path``) for read_chat."""
    if not isinstance(event, dict):
        return
    try:
        from src.tools.output_spill import spilled_path
        path = spilled_path(model_text)
    except Exception:
        path = None
    if path:
        event["spill_path"] = path


def _apply_result_spills(indexes, tool_results: list, texts: list, records: list, events: list,
                         *, reason: str = "") -> None:
    """Copy spilled ``texts[i]`` to results/records/events; spill file keeps taint."""
    for i in indexes:
        if i < len(tool_results):
            tool_results[i] = texts[i]
        if i < len(records):
            records[i]["text"] = texts[i]
        if i < len(events):
            _record_spill_path(events[i], texts[i])
            if reason and isinstance(events[i], dict):
                events[i]["spill_reason"] = reason
        # untrusted result's spill file marked outside
        if i < len(records):
            try:
                from src.tools.output_spill import mark_text_spills, outside_label
                rec = records[i]
                mark_text_spills(texts[i], outside_label(rec.get("tool_name"), rec.get("result"), rec.get("content")))
            except Exception:
                logger.debug("spill trust mark failed", exc_info=True)


def _fit_round_results_to_room(messages: list, endpoint_url: str, model: str, round_response: str,
                               round_reasoning: str, calls: list, texts: list, records: list,
                               paged: list, route_tools: Optional[list]) -> list:
    """Spill round results that would push context past compaction threshold.

    Count as round-start ``maybe_compact``: messages + last request's tool schemas + call message.
    """
    from src.agent.context import compactor
    from src.agent.prompt.usage import compaction_extra_tokens
    pending = {
        "role": "assistant", "content": round_response or "",
        "reasoning_content": round_reasoning or "",
        "tool_calls": [{"function": {"name": str(c.get("name") or ""), "arguments": c.get("arguments") or ""}}
                       for c in (calls or []) if isinstance(c, dict)],
    }
    window = compactor.get_context_length(endpoint_url, model)
    room = _tool_budget.round_room_tokens(
        messages, context_length=window,
        threshold_percent=compactor.compaction_start_percent(window),
        extra_tokens=compaction_extra_tokens(messages, tools=route_tools or []), pending=[pending])
    names = [str((r or {}).get("tool_name") or "") for r in records]
    changed = _tool_budget.fit_round_to_room(texts, room, keep=paged, tools=names)
    if changed:
        logger.info("[agent] %d tool result(s) spilled for room (%s tokens left before compaction)",
                    len(changed), room)
    return changed


def _local_media_discovery_call_allowed(tool_name: str, command: str) -> bool:
    """Allow side-effect-free workspace discovery before media evidence."""
    name = str(tool_name or "").strip().lower()
    if name in {"ls", "glob", "get_workspace"}:
        return True
    if name != "bash":
        return False
    text = str(command or "").strip()
    text = re.sub(r"^#!\s*bg\s*\n?", "", text, count=1).strip()
    if not text or "\n" in text:
        return False
    if re.search(r"[;&|<>`$()]", text):
        return False
    return bool(re.fullmatch(r"(?:ls|stat|file)(?:\s+-[A-Za-z0-9./_-]+)*\s+[^\s]+", text))


def _resolved_tool_call_id(
    native_call: Optional[Mapping[str, Any]],
    *,
    session_id: str,
    round_num: int,
    tool_index: int,
    tool_name: str,
) -> str:
    """Stable SSE correlation id per executed tool call."""

    native_id = str((native_call or {}).get("id") or "").strip()
    if native_id:
        return native_id
    seed = f"{session_id}\0{round_num}\0{tool_index}\0{tool_name}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]
    return f"outis-auto-{digest}"


def _turn_wire_bounds(messages: List[Dict]) -> Optional[tuple]:
    """(start, user_index) of this turn incl. late context, or None."""
    user_index = next((i for i in range(len(messages) - 1, -1, -1)
                       if _is_plain_user_message(messages[i])), None)
    from src.agent.loop_common import _turn_row_index
    user_index = _turn_row_index(messages, user_index)
    if user_index is None:
        return None
    lead = 0
    while lead < len(messages) and messages[lead].get("role") == "system":
        lead += 1
    start = user_index
    while start > lead:
        prev = messages[start - 1]
        if not isinstance(prev, dict) or prev.get("role") not in ("user", "system"):
            break
        if prev.get("_agent_injected") in ("prompt", "merged_prompt") or prev.get("_always_head"):
            break
        from src.agent.context.compactor import is_compaction_summary
        if is_compaction_summary(prev):
            break
        if not (prev.get("_agent_injected") == "context" or prev.get("_placement") == "late"
                or prev.get("role") == "system"):
            break
        start -= 1
    return start, user_index


def _visual_image_count(tool_result_records: Optional[list]) -> int:
    """Images this round's tool results returned (before cap)."""
    count = 0
    for record in tool_result_records or ():
        result = record.get("result") if isinstance(record, dict) else None
        images = result.get("images") if isinstance(result, dict) else None
        if isinstance(images, list):
            count += sum(1 for image in images if isinstance(image, dict) and image.get("data"))
    return count


def _ninfer_tool_visual_evidence(messages: List[Dict], image_blocks: list, returned: int) -> None:
    """round's images as image_url parts on last tool message."""
    tool = next((m for m in reversed(messages) if m.get("role") == "tool"), None)
    if tool is None:
        return
    text = tool.get("content")
    text = text if isinstance(text, str) else "\n".join(
        str(p.get("text") or "") for p in text or [] if isinstance(p, dict) and p.get("type") == "text")
    if image_blocks:
        from src.models.wire_media import canonical_url
        image_blocks = [{**b, "image_url": {**b["image_url"], "url": canonical_url(b["image_url"].get("url"))}}
                        if isinstance(b.get("image_url"), dict) else b for b in image_blocks]
        tool["content"] = [{"type": "text", "text": text},
                           {"type": "text", "text": "Visual evidence returned by tool execution."},
                           *image_blocks]
        metadata = tool.get("metadata") if isinstance(tool.get("metadata"), dict) else {}
        tool["metadata"] = {**metadata, "visual_evidence": True}
    elif returned:
        tool["content"] = (text + f"\n[The tool returned {returned} image(s); not shown: "
                           "the model server runs without vision.]").strip()


def _append_tool_results(
    messages: List[Dict],
    round_response: str,
    native_tool_calls: list,
    tool_results: list,
    tool_result_texts: list,
    used_native: bool,
    round_num: int,
    round_reasoning: str = "",
    tool_result_records: Optional[list] = None,
    preserve_all_reasoning_content: bool = False,
    allow_visual_evidence: bool = True,
    ninfer_route: bool = False,
    ninfer_vision: bool = False,
    keep_thinking: bool = True,
    dropped_calls: Optional[list] = None,
    round_notes: Optional[list] = None,
):
    """Append tool results to history for next LLM round (append-only: earlier rows are never rewritten; an image
    keeps its first-sent form until compaction drops it). ``keep_thinking``
    (``reasoning_effort.replay_thinking``): every round keeps its ``reasoning_content``; off: thinking is
    never sent back, not even within the turn. ``dropped_calls`` (name, why): calls not run, answered after
    the round's results
    ``round_notes``: lines after them (e.g. repaired call markup).
    """
    from src.tools.outcome import not_run_text
    not_run = "\n".join(x for x in (not_run_text(dropped_calls), *(round_notes or ())) if x)
    tool_result_records = tool_result_records or []
    image_blocks = []
    # Small recent image window; never split one result.  vision_evidence_images setting.
    from src.settings.specs import read as _read_moved_setting
    max_visual_images = _read_moved_setting("vision_evidence_images")
    visual_records = 0
    for record in tool_result_records if allow_visual_evidence else ():
        result = record.get("result") if isinstance(record, dict) else None
        images = result.get("images") if isinstance(result, dict) else None
        if not isinstance(images, list):
            continue
        for image in images:
            if not isinstance(image, dict):
                continue
            mime_type = str(image.get("mimeType") or image.get("mime_type") or "").strip()
            data = image.get("data")
            if mime_type.startswith("image/") and isinstance(data, str) and data:
                image_blocks.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{data}"},
                })
        visual_records += 1
        if visual_records >= max_visual_images:
            break
    max_visual_frames = _read_moved_setting("vision_evidence_frames")
    if len(image_blocks) > max_visual_frames:
        last = len(image_blocks) - 1
        selected = {
            round(index * last / (max_visual_frames - 1))
            for index in range(max_visual_frames)
        } if max_visual_frames > 1 else {last}
        image_blocks = [
            block for index, block in enumerate(image_blocks)
            if index in selected
        ]
    include_reasoning_content = bool(keep_thinking or preserve_all_reasoning_content)
    if not include_reasoning_content:
        for _m in messages:
            if _m.get("role") == "assistant":
                _m.pop("reasoning_content", None)
    if used_native and native_tool_calls:
        assistant_msg = {"role": "assistant"}
        assistant_msg["content"] = round_response if round_response.strip() else None
        if round_reasoning and include_reasoning_content:
            assistant_msg["reasoning_content"] = round_reasoning
        assistant_msg["tool_calls"] = [
            {
                "id": tc.get("id", f"call_{round_num}_{j}"),
                "type": "function",
                "function": {
                    "name": tc.get("name", ""),
                    "arguments": tc.get("arguments", "{}"),
                },
                **({"extra_content": tc["extra_content"]} if tc.get("extra_content") else {}),
            }
            for j, tc in enumerate(native_tool_calls)
        ]
        messages.append(assistant_msg)
        for j, tc in enumerate(native_tool_calls):
            result_text = tool_result_texts[j] if j < len(tool_result_texts) else ""
            record = tool_result_records[j] if j < len(tool_result_records) else {}
            tool_name = record.get("tool_name", tc.get("name", ""))
            tool_content = record.get("content", tc.get("arguments", ""))
            result = record.get(
                "result",
                tool_results[j] if j < len(tool_results) else None,
            )
            result_message = {
                "role": "tool",
                "tool_call_id": tc.get("id", f"call_{round_num}_{j}"),
                "content": result_text,
            }
            capabilities = capabilities_for_action(tool_name, tool_content)
            should_arm_gate = tool_result_should_arm_gate(
                tool_name,
                result,
                tool_content,
            )
            if (
                capabilities.result_integrity is not ResultIntegrity.SYSTEM
                or should_arm_gate
            ):
                result_message["metadata"] = {
                    "trusted": False,
                    "source": f"tool result: {tool_name}",
                    "tool_gate_untrusted": should_arm_gate,
                    "chat_taint": bool(should_arm_gate and chat_taint_source_for_result(
                        tool_name, result, tool_content)),
                }
                from src.trust.source_trust import outside_item as _outside_item
                _item = _outside_item(tool_name, result, tool_content) if should_arm_gate else None
                if _item:
                    result_message["metadata"]["sources"] = [_item]
                elif should_arm_gate:
                    from src.trust.capabilities import process_source_label as _psl
                    _label = str(_psl(tool_name, result, tool_content))
                    if _label != tool_name:
                        result_message["metadata"]["sources"] = [_label]
            if not_run and j == len(native_tool_calls) - 1 and isinstance(result_message["content"], str):
                result_message["content"] = f"{result_message['content']}\n\n{not_run}".strip()
            messages.append(result_message)
        if ninfer_route and (image_blocks or _visual_image_count(tool_result_records)):
            _ninfer_tool_visual_evidence(
                messages, image_blocks if ninfer_vision else [],
                0 if ninfer_vision else _visual_image_count(tool_result_records))
        elif image_blocks:
            # Images carry source of returning tools; never mark chat.
            from src.trust.capabilities import process_source_label as _vis_psl
            _vis_records = [r for r in tool_result_records if isinstance(r, dict) and r.get("tool_name")
                            and isinstance(r.get("result"), dict) and r["result"].get("images")]
            _vis_sources = [str(_vis_psl(r.get("tool_name"), r.get("result"), r.get("content")))
                            for r in _vis_records
                            if tool_result_should_arm_gate(r.get("tool_name"), r.get("result"), r.get("content"))]
            visual_evidence = untrusted_context_message(
                "tool visual evidence",
                "Visual evidence returned by tool execution.",
                arm_tool_gate=bool(_vis_sources) or not _vis_records,
            )
            visual_evidence["metadata"]["secondhand"] = True
            if _vis_sources:
                visual_evidence["metadata"]["sources"] = _vis_sources
            elif not _vis_records:
                visual_evidence["metadata"]["sources"] = ["unknown"]
            visual_evidence["content"] = [
                {"type": "text", "text": visual_evidence["content"]},
                *image_blocks,
            ]
            messages.append(visual_evidence)
    else:
        tool_output_text = "\n\n".join([*tool_results, *([not_run] if not_run else [])])
        if round_response.strip() or round_reasoning:
            msg = {"role": "assistant", "content": round_response}
            if round_reasoning and include_reasoning_content:
                msg["reasoning_content"] = round_reasoning
            messages.append(msg)
        # Tool output wrapped untrusted.
        arm_tool_gate = any(
            tool_result_should_arm_gate(
                record.get("tool_name"),
                record.get("result"),
                record.get("content"),
            )
            for record in tool_result_records
        )
        result_message = untrusted_context_message(
            "tool execution results",
            tool_output_text,
            arm_tool_gate=arm_tool_gate,
        )
        result_message["metadata"]["chat_taint"] = any(
            tool_result_should_arm_gate(record.get("tool_name"), record.get("result"), record.get("content"))
            and chat_taint_source_for_result(record.get("tool_name"), record.get("result"), record.get("content"))
            for record in tool_result_records
        )
        from src.trust.capabilities import process_source_label as _psl
        _sources = [str(_psl(r.get("tool_name"), r.get("result"), r.get("content")))
                    for r in tool_result_records if isinstance(r, dict) and r.get("tool_name")
                    and tool_result_should_arm_gate(r.get("tool_name"), r.get("result"), r.get("content"))]
        if _sources:
            result_message["metadata"]["sources"] = _sources
        if image_blocks:
            result_message["content"] = [
                {"type": "text", "text": result_message["content"]},
                *image_blocks,
            ]
        messages.append(result_message)


def _compact_web_search_tool_text_for_model(text: str, max_chars: int = 3200) -> str:
    """Compact evidence view for post-search round."""
    raw = re.sub(r"\r\n?", "\n", str(text or "")).strip()
    if not raw or len(raw) <= max_chars:
        return raw

    parts: list[str] = []
    if raw.startswith("```sources"):
        end = raw.find("```", 3)
        if end != -1:
            parts.append(raw[: end + 3].strip())

    query_match = re.search(r"^Query:\s*(.+)$", raw, re.MULTILINE)
    if query_match:
        parts.append(f"Query: {query_match.group(1).strip()}")

    summary_match = re.search(
        r"SEARCH RESULTS SUMMARY:\n[-]+\n(?P<body>.*?)(?:\n={10,}\nFETCHED PAGE CONTENT:|\n={10,}\nEND OF WEB SEARCH|\Z)",
        raw,
        re.DOTALL,
    )
    if summary_match:
        summary = re.sub(r"\n{3,}", "\n\n", summary_match.group("body").strip())
        parts.append("SEARCH RESULTS SUMMARY:\n" + summary)
    else:
        fetched_idx = raw.find("FETCHED PAGE CONTENT:")
        parts.append(raw[:fetched_idx if fetched_idx >= 0 else max_chars].strip())

    compact = "\n\n".join(part for part in parts if part).strip()
    compact = re.sub(r"\n{3,}", "\n\n", compact)
    return compact[:max_chars].rstrip()


def _compute_final_metrics(
    messages: List[Dict],
    full_response: str,
    total_duration: float,
    time_to_first_token,
    context_length: int,
    real_input_tokens: int,
    real_output_tokens: int,
    has_real_usage: bool,
    tool_events: list,
    round_texts: list,
    model: str = "",
    round_models: Optional[list] = None,
    round_endpoint_ids: Optional[list] = None,
    round_endpoint_labels: Optional[list] = None,
    last_round_input_tokens: int = 0,
    request_context_tokens: int = 0,
    prep_timings: Optional[Dict[str, float]] = None,
    backend_gen_tps: float = 0,
    backend_prefill_tps: float = 0,
    real_cost_usd: float = 0.0,
    endpoint_url: Optional[str] = None,
) -> dict:
    """Token counts, TPS, final metrics dict."""
    if has_real_usage:
        input_tokens = real_input_tokens
        output_tokens = real_output_tokens
    else:
        input_content = ""
        for msg in messages:
            if isinstance(msg.get("content"), str):
                input_content += msg["content"] + "\n"
        input_tokens = estimate_tokens(input_content)
        output_tokens = estimate_tokens(full_response)
    if backend_gen_tps and backend_gen_tps > 0:
        tps = backend_gen_tps
    else:
        tps = output_tokens / total_duration if total_duration > 0 else 0
    if request_context_tokens:
        ctx_tokens = request_context_tokens
    elif last_round_input_tokens:
        ctx_tokens = last_round_input_tokens
    elif has_real_usage:
        ctx_tokens = real_input_tokens
    else:
        ctx_tokens = estimate_tokens(messages)
    ctx_pct = min(round((ctx_tokens / context_length) * 100, 1), 100.0) if context_length else 0

    metrics = {
        "response_time": round(total_duration, 2),
        "time_to_first_token": round(time_to_first_token, 2) if time_to_first_token else 0,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "tokens_per_second": round(tps, 2),
        "tps_source": "backend" if (backend_gen_tps and backend_gen_tps > 0) else "computed",
        "total_tokens": input_tokens + output_tokens,
        "request_context_tokens": ctx_tokens,
        "context_length": context_length,
        "context_percent": ctx_pct,
        "usage_source": "real" if has_real_usage else "estimated",
        "model": model,
    }
    if backend_prefill_tps and backend_prefill_tps > 0:
        metrics["prefill_tps"] = round(backend_prefill_tps, 2)
    if prep_timings:
        prep_total = round(sum(prep_timings.values()), 3)
        metrics["agent_prep_time"] = prep_total
        metrics["agent_model_wait_time"] = round(max((time_to_first_token or 0) - prep_total, 0), 3)
        metrics["agent_prep_breakdown"] = {
            key: round(value, 3) for key, value in prep_timings.items()
        }
    if tool_events:
        metrics["tool_events"] = tool_events
    # USD cost: provider-reported, else pricing table; never guessed.
    if real_cost_usd and real_cost_usd > 0:
        metrics["cost_usd"] = round(real_cost_usd, 6)
        metrics["cost_source"] = "reported"
    else:
        try:
            from src.models.pricing import estimate_cost_usd

            _est = estimate_cost_usd(
                model, input_tokens, output_tokens, endpoint_url
            )
        except Exception:
            _est = None
        if _est is not None:
            metrics["cost_usd"] = round(_est, 6)
            metrics["cost_source"] = "estimated"
    if round_texts:
        metrics["round_texts"] = round_texts
        metrics["round_models"] = list(round_models or [])
        metrics["round_endpoint_ids"] = list(round_endpoint_ids or [])
        metrics["round_endpoint_labels"] = list(round_endpoint_labels or [])
    return metrics


def _usage_bucket(
    *,
    round_num: int,
    model: str,
    endpoint_id,
    endpoint_label,
    endpoint_cost_tracked,
    input_tokens: int,
    output_tokens: int,
    usage_source: str,
) -> dict:
    """Non-secret usage attribution for one Agent round."""

    bucket = {
        "round": round_num,
        "model": model,
        "endpoint_id": endpoint_id,
        "endpoint_label": endpoint_label,
        "input_tokens": max(int(input_tokens or 0), 0),
        "output_tokens": max(int(output_tokens or 0), 0),
        "usage_source": "real" if usage_source == "real" else "estimated",
    }
    if isinstance(endpoint_cost_tracked, bool):
        bucket["endpoint_cost_tracked"] = endpoint_cost_tracked
    return bucket


def _usage_bucket_summary(usage_buckets: list) -> dict:
    """Aggregate token fields, per-route attribution kept."""

    if not usage_buckets:
        return {}
    input_tokens = sum(bucket.get("input_tokens", 0) or 0 for bucket in usage_buckets)
    output_tokens = sum(bucket.get("output_tokens", 0) or 0 for bucket in usage_buckets)
    sources = {bucket.get("usage_source") for bucket in usage_buckets}
    usage_source = next(iter(sources)) if len(sources) == 1 else "mixed"
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "usage_source": usage_source,
        "usage_buckets": [dict(bucket) for bucket in usage_buckets],
    }
