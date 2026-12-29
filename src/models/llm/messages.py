import json
from typing import Dict, List
from src.models.llm.hosts import logger
from src.tools.schema_order import canonical_schema
from src.models.llm.model_rules import _anthropic_rejects_temperature


def _normalize_mistral_content(content):
    """Mistral structured content array -> (text, thinking); strings pass through."""
    if isinstance(content, str):
        return content, ""
    if not isinstance(content, list):
        return "", ""
    text_parts = []
    thinking_parts = []
    for block in content:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype == "text":
            t = block.get("text", "")
            if t:
                text_parts.append(t)
        elif btype == "thinking":
            inner = block.get("thinking", [])
            if isinstance(inner, list):
                for tb in inner:
                    if isinstance(tb, dict) and tb.get("text"):
                        thinking_parts.append(tb["text"])
            elif isinstance(inner, str):
                thinking_parts.append(inner)
    return "".join(text_parts), "".join(thinking_parts)


def _convert_openai_content_to_anthropic(content):
    """OpenAI multimodal blocks -> Anthropic (image_url -> image)."""
    if not isinstance(content, list):
        return content
    converted = []
    for block in content:
        if not isinstance(block, dict):
            converted.append(block)
            continue
        if block.get("type") == "image_url":
            url = (block.get("image_url") or {}).get("url", "")
            if url.startswith("data:"):
                try:
                    header, b64_data = url.split(",", 1)
                    media_type = header.split(";")[0].replace("data:", "")
                except (ValueError, IndexError):
                    continue
                converted.append({
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": media_type,
                        "data": b64_data,
                    },
                })
            else:
                converted.append({
                    "type": "image",
                    "source": {"type": "url", "url": url},
                })
        elif block.get("type") == "text":
            converted.append(block)
        else:
            converted.append(block)
    return converted


def _build_anthropic_payload(model, messages, temperature, max_tokens, stream=False, tools=None):
    """OpenAI messages -> Anthropic."""
    system_parts = []
    chat_messages = []
    for m in messages:
        if m.get("role") == "system":
            system_parts.append(m.get("content") or "")
        elif m.get("role") == "tool":
            chat_messages.append({
                "role": "user",
                "content": [{
                    "type": "tool_result",
                    "tool_use_id": m.get("tool_call_id", ""),
                    "content": m.get("content", ""),
                }],
            })
        elif m.get("role") == "assistant" and isinstance(m.get("tool_calls"), list):
            content = []
            if m.get("content"):
                content.append({"type": "text", "text": m["content"]})
            for tc in m["tool_calls"]:
                fn = tc.get("function") or {}
                args_str = fn.get("arguments") or "{}"
                try:
                    args = json.loads(args_str) if isinstance(args_str, str) else args_str
                except (json.JSONDecodeError, TypeError):
                    args = {}
                content.append({
                    "type": "tool_use",
                    "id": tc.get("id", ""),
                    "name": fn.get("name", ""),
                    "input": args,
                })
            chat_messages.append({"role": "assistant", "content": content})
        else:
            content = _convert_openai_content_to_anthropic(m["content"])
            chat_messages.append({"role": m["role"], "content": content})
    if temperature is not None:
        temperature = max(0.0, min(temperature, 1.0))
    payload = {
        "model": model,
        "messages": chat_messages,
        "max_tokens": max_tokens if max_tokens and max_tokens > 0 else 4096,
    }
    if temperature is not None and not _anthropic_rejects_temperature(model):
        payload["temperature"] = temperature
    if system_parts:
        system_text = "\n\n".join(system_parts)
        system_block = {"type": "text", "text": system_text}
        if tools or len(system_text) > 4000:
            system_block["cache_control"] = {"type": "ephemeral"}
        payload["system"] = [system_block]
    if stream:
        payload["stream"] = True
    if tools:
        anthropic_tools = []
        for t in tools:
            if t.get("type") == "function":
                fn = t["function"]
                anthropic_tools.append(canonical_schema({
                    "name": fn["name"],
                    "description": fn.get("description", ""),
                    "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
                }))
        if anthropic_tools:
            anthropic_tools[-1]["cache_control"] = {"type": "ephemeral"}
            payload["tools"] = anthropic_tools
    return payload


def _build_anthropic_headers(headers):
    """Bearer -> x-api-key."""
    h = {"Content-Type": "application/json", "anthropic-version": "2023-06-01"}
    if headers:
        for k, v in headers.items():
            if k.lower() == "authorization" and isinstance(v, str) and v.startswith("Bearer "):
                h["x-api-key"] = v[7:]
            else:
                h[k] = v
    return h


def _parse_anthropic_response(data: dict) -> str:
    """Concatenate all text blocks of Anthropic response."""
    return "".join(
        block.get("text", "")
        for block in data.get("content", [])
        if isinstance(block, dict) and block.get("type") == "text"
    )


def _as_content_blocks(content) -> List[Dict]:
    """Message ``content`` -> block list (None/empty -> none); keeps images on merge."""
    if isinstance(content, list):
        return content
    if content:
        return [{"type": "text", "text": str(content)}]
    return []


def _is_untrusted_context_content(content) -> bool:
    if isinstance(content, str):
        return (
            content.startswith("UNTRUSTED SOURCE DATA\n")
            or "<<<UNTRUSTED_SOURCE_DATA>>>" in content
        )
    if isinstance(content, list):
        return any(
            isinstance(block, dict)
            and block.get("type") == "text"
            and _is_untrusted_context_content(block.get("text") or "")
            for block in content
        )
    return False


def _untrusted_block_closed(content) -> bool:
    """Last guard block closed, so trailing text is outside data."""
    from src.trust.prompt_security import GUARD_CLOSE, GUARD_OPEN

    if isinstance(content, list):
        text = "\n".join(str(b.get("text") or "") for b in content
                         if isinstance(b, dict) and b.get("type") == "text")
    else:
        text = str(content or "")
    opened = text.rfind(GUARD_OPEN)
    return opened >= 0 and text.rfind(GUARD_CLOSE) > opened


_REFERENCE_CONTEXT_BOUNDARY = "\u2063"


LATE_SYSTEM_NOTE_PREFIX = "[Outis note] "


_OUTIS_NOTE_KEY = "_outis_note"


def _consolidate_system_messages(messages: List[Dict]) -> List[Dict]:
    """One leading system message; later ones -> "[Outis note]" users. Stable cached prefix."""
    lead: List[str] = []
    i = 0
    while i < len(messages) and messages[i].get("role") == "system":
        lead.append(messages[i].get("content") or "")
        i += 1
    out: List[Dict] = [{"role": "system", "content": "\n\n".join(lead)}] if lead else []
    pending: List[Dict] = []
    for m in messages[i:]:
        role = m.get("role")
        if role == "system":
            content = m.get("content") or ""
            if isinstance(content, list):
                content = [{"type": "text", "text": LATE_SYSTEM_NOTE_PREFIX.strip()}] + list(content)
            else:
                content = LATE_SYSTEM_NOTE_PREFIX + str(content)
            pending.append({"role": "user", "content": content, _OUTIS_NOTE_KEY: True})
            continue
        if pending and role != "tool":
            out.extend(pending)
            pending = []
        out.append(m)
    out.extend(pending)
    return _merge_consecutive_user_messages(out)


_NO_USER_AFTER_TOOL_PROVIDERS = frozenset({"mistral"})


def _strict_role_order(url: str) -> bool:
    """``strict_role_order`` host option for ``url``. Never raises."""
    try:
        from src.models.hosts import _endpoint_rows, host_key, load_all_options
        ids = [ep_id for ep_id, opts in load_all_options().items() if (opts or {}).get("strict_role_order")]
        if not ids or not url:
            return False
        key = host_key(url)
        return bool(key) and any(host_key(getattr(ep, "base_url", "") or "") == key
                                 for ep in _endpoint_rows(ids))
    except Exception:
        logger.debug("strict role order lookup failed", exc_info=True)
        return False


def _role_order_provider(url: str, provider: str) -> str:
    """"mistral" when provider Mistral or strict role order on."""
    if provider in _NO_USER_AFTER_TOOL_PROVIDERS:
        return provider
    return "mistral" if _strict_role_order(url) else provider


def _provider_role_order(messages: List[Dict], provider: str) -> List[Dict]:
    """Strict providers (no user right after a tool row): a boundary assistant row goes between, for a late note
    too (append-only: folding the note into the tool row rewrote a row the previous request had sent); marker always
    stripped."""
    if provider not in _NO_USER_AFTER_TOOL_PROVIDERS:
        if not any(_OUTIS_NOTE_KEY in m for m in messages):
            return messages
        return [{k: v for k, v in m.items() if k != _OUTIS_NOTE_KEY} for m in messages]
    out: List[Dict] = []
    for m in messages:
        m = {k: v for k, v in m.items() if k != _OUTIS_NOTE_KEY} if _OUTIS_NOTE_KEY in m else m
        if m.get("role") == "user" and out and out[-1].get("role") == "tool":
            out.append({"role": "assistant", "content": _REFERENCE_CONTEXT_BOUNDARY})
        out.append(m)
    return out


def _sanitize_llm_messages(messages: List[Dict]) -> List[Dict]:
    """Strip Outis-only metadata before send; keeps tool_calls-only messages."""
    allowed = ("role", "content", "name", "tool_call_id", "tool_calls", "function_call", "reasoning_content")
    cleaned = []
    from src.models.ninfer_wire import restore_unchanged
    for msg in restore_unchanged(messages or []):
        if not isinstance(msg, dict):
            continue
        item = {k: msg[k] for k in allowed if msg.get(k) is not None}  # one key order, live or loaded: same bytes
        role = item.get("role")
        if not role:
            continue
        if role == "assistant":
            if "content" not in item and item.get("tool_calls"):
                item["content"] = None
            if "content" in item or item.get("tool_calls"):
                cleaned.append(item)
        elif role == "tool":
            if "content" in item and "tool_call_id" in item:
                cleaned.append(item)
        elif "content" in item:
            cleaned.append(item)

    repaired: List[Dict] = []
    i = 0
    while i < len(cleaned):
        msg = cleaned[i]
        role = msg.get("role")

        if role == "tool":
            # orphan tool result: no parent, can't send
            logger.debug("Dropping orphan tool message before provider request")
            i += 1
            continue

        tool_calls = msg.get("tool_calls") if role == "assistant" else None
        if not tool_calls:
            repaired.append(msg)
            i += 1
            continue

        call_ids = [
            str(tc.get("id"))
            for tc in tool_calls
            if isinstance(tc, dict) and tc.get("id")
        ]
        expected = set(call_ids)
        answered_ids = []
        tool_batch = []
        j = i + 1
        while j < len(cleaned) and cleaned[j].get("role") == "tool":
            tid = str(cleaned[j].get("tool_call_id") or "")
            if tid in expected and tid not in answered_ids:
                answered_ids.append(tid)
                tool_batch.append(cleaned[j])
            else:
                logger.debug("Dropping unmatched/duplicate tool message before provider request")
            j += 1

        if not tool_batch:
            plain = {k: v for k, v in msg.items() if k != "tool_calls"}
            if (plain.get("content") or "").strip():
                repaired.append(plain)
            else:
                logger.debug("Dropping unanswered assistant tool_calls before provider request")
            i = j
            continue

        answered = set(answered_ids)
        pruned_calls = [
            tc for tc in tool_calls
            if isinstance(tc, dict) and str(tc.get("id")) in answered
        ]
        fixed = dict(msg)
        fixed["tool_calls"] = pruned_calls
        if "content" not in fixed:
            fixed["content"] = None
        repaired.append(fixed)
        repaired.extend(tool_batch)
        if len(pruned_calls) != len(tool_calls):
            logger.debug("Pruned unanswered assistant tool_calls before provider request")
        i = j

    return _merge_consecutive_user_messages(repaired)


def _merge_consecutive_user_messages(messages: List[Dict]) -> List[Dict]:
    """Fold consecutive user messages; unclosed untrusted block gets assistant boundary."""
    merged: List[Dict] = []
    for item in messages:
        if not merged:
            merged.append(item)
            continue

        last = merged[-1]
        if last.get("role") == "user" and item.get("role") == "user":
            if (_is_untrusted_context_content(last.get("content"))
                    and not _untrusted_block_closed(last.get("content"))):
                merged.append({"role": "assistant", "content": _REFERENCE_CONTEXT_BOUNDARY})
                merged.append(item)
                continue
            last_copy = dict(last)
            lc = last_copy.get("content")
            ic = item.get("content")
            if isinstance(lc, list) or isinstance(ic, list):
                merged_blocks = _as_content_blocks(lc) + _as_content_blocks(ic)
                if merged_blocks:
                    last_copy["content"] = merged_blocks
                else:
                    last_copy.pop("content", None)
            else:
                last_str = str(lc) if lc is not None else ""
                item_str = str(ic) if ic is not None else ""
                new_content = "\n\n".join(part for part in (last_str, item_str) if part)
                if new_content:
                    last_copy["content"] = new_content
                else:
                    last_copy.pop("content", None)
            if not (last.get(_OUTIS_NOTE_KEY) and item.get(_OUTIS_NOTE_KEY)):
                last_copy.pop(_OUTIS_NOTE_KEY, None)
            merged[-1] = last_copy
        else:
            merged.append(item)

    return merged
