"""Agent loop primitives: message and turn classification, tool-event names, automation-run context."""

import json
import re
import logging
from core.jsonutil import loads_or
from itertools import count
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional
from src.models.context import is_local_endpoint
from src.models.text_helpers import strip_closed_think_blocks
from src.models.think_tags import mask_code_tags, unmask
from src.models.ninfer_wire import TURN_CONTEXT_KEY
from src.tools.parsing import strip_tool_blocks

logger = logging.getLogger("src.agent.loop")


def _safe_runtime_value(value: Any, *, limit: int = 240) -> str:
    """Flatten and bound client runtime metadata for prompt."""
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


_INVISIBLE_RESPONSE_CHARS = "\u2063\u200b\u200c\u200d\ufeff"


def _visible_response_text(text: str, executed_spans=None) -> str:
    """Model-visible prose without invisible provider separators.
    ``executed_spans``: see ``strip_tool_blocks``.
    """
    value = strip_closed_think_blocks(strip_tool_blocks(str(text or ""), executed_spans=executed_spans))
    if "</think>" in value.lower():
        value = unmask(re.split(r"</think>", mask_code_tags(value), flags=re.IGNORECASE)[-1])
    for char in _INVISIBLE_RESPONSE_CHARS:
        value = value.replace(char, "")
    value = _strip_incomplete_tool_markup_tail(value)
    return value.strip()


def _is_pdf_web_fetch_event(event: Mapping[str, Any]) -> bool:
    """web_fetch call that read a PDF (online or local)."""
    if str(event.get("tool") or "").strip().lower() != "web_fetch":
        return False
    command = str(event.get("command") or "").strip()
    try:
        args = json.loads(command) if command.startswith("{") else {"url": command.split("\n", 1)[0]}
    except (TypeError, ValueError):
        return False
    source = str(args.get("url") or "") if isinstance(args, dict) else ""
    return bool(re.search(r"(?:\.pdf(?:[?#]|$)|arxiv\.org/pdf/)", source, re.IGNORECASE))


def _extract_last_user_message(messages: List[Dict]) -> str:
    """Latest real user message as plain text."""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            metadata = msg.get("metadata")
            if isinstance(metadata, dict) and metadata.get("trusted") is False:
                continue
            content = msg.get("content", "")
            if isinstance(content, list):
                content = " ".join(b.get("text", "") for b in content if isinstance(b, dict))
            return content
    return ""


def _completion_verifier_request(
    original_user_request: str,
    routed_messages: List[Dict],
) -> str:
    """Verifier scope = request that entered turn."""
    original = str(original_user_request or "").strip()
    if original:
        return original
    return _extract_last_user_message(routed_messages)


def _message_content_text(message: Dict) -> str:
    content = (message or {}).get("content", "")
    if isinstance(content, list):
        return " ".join(
            str(block.get("text") or "")
            for block in content
            if isinstance(block, dict)
        )
    return str(content or "")


def _user_turn_count(messages: List[Dict]) -> int:
    """Count real user turns."""
    count = 0
    for msg in messages or []:
        metadata = msg.get("metadata") or {}
        if (
            msg.get("role") == "user"
            and not (
                isinstance(metadata, dict)
                and metadata.get("trusted") is False
                and metadata.get("source")
            )
        ):
            count += 1
    return count


def _insert_before_latest_user(messages: List[Dict], context_msg: Dict) -> List[Dict]:
    """Insert context message right before latest user turn."""
    out = list(messages or [])
    for idx in range(len(out) - 1, -1, -1):
        if out[idx].get("role") == "user":
            out.insert(idx, context_msg)
            return out
    out.append(context_msg)
    return out
_STREAMED_TOOL_MARKUP_START_RE = re.compile(
    r"<\s*(?:｜｜DSML｜｜|tool_call\b|invoke\b|｜tool▁call▁begin｜)",
    re.IGNORECASE,
)


def _streamed_tool_markup_starts(text: str) -> bool:
    """Complete and chunk-split textual tool-call opening tags."""

    value = str(text or "")
    if _STREAMED_TOOL_MARKUP_START_RE.search(value):
        return True
    marker = value.rfind("<")
    if marker < 0:
        return False
    tail = re.sub(r"\s+", "", value[marker:]).casefold()
    return bool(tail) and any(
        prefix.startswith(tail)
        for prefix in ("<tool_call", "<invoke", "<｜tool▁call▁begin｜>")
    )


def _strip_incomplete_tool_markup_tail(text: str) -> str:
    """Drop trailing chunk-split tool-call tag from saved prose."""

    value = str(text or "")
    marker = value.rfind("<")
    if marker >= 0 and _streamed_tool_markup_starts(value[marker:]):
        return value[:marker].rstrip()
    return value


def _resolved_tool_event_name(event: dict[str, Any]) -> str:
    tool = str(event.get("tool") or "").strip()
    if tool != "mcp":
        return tool
    for key in ("desc", "command", "output"):
        value = str(event.get(key) or "")
        m = re.search(r"\bmcp__[\w_]+\b", value)
        if m:
            return m.group(0)
    return tool


CALENDAR_AGENDA_ACTIONS = frozenset({"agenda", "calendar", "schedule"})


def _tool_call_action(command: Any) -> str:
    """Tool call's JSON ``action`` ("" when none)."""
    if isinstance(command, dict):
        parsed = command
    else:
        try:
            parsed = json.loads(str(command or "{}"))
        except (TypeError, ValueError):
            m = re.search(r'"action"\s*:\s*"([^"]+)"', str(command or ""))
            parsed = {"action": m.group(1)} if m else {}
    if not isinstance(parsed, dict):
        return ""
    return str(parsed.get("action") or "").replace("-", "_").strip().lower()


def _is_calendar_read(tool: Any, command: Any, *, include_calendars: bool = False) -> bool:
    """True for find_tasks agenda read (optionally action=calendars)."""
    if str(tool or "") != "find_tasks":
        return False
    action = _tool_call_action(command)
    return action in CALENDAR_AGENDA_ACTIONS or (include_calendars and action == "calendars")


def _is_calendar_read_event(event: Any, *, include_calendars: bool = False) -> bool:
    """Saved / in-turn tool event that read calendar."""
    return isinstance(event, dict) and _is_calendar_read(
        _resolved_tool_event_name(event), event.get("command"), include_calendars=include_calendars)


def _recent_context_for_retrieval(messages: List[Dict], max_user: int = 3, max_chars: int = 600) -> str:
    """Tool-retrieval query from last few user turns, newest first."""
    collected = []
    for msg in reversed(messages):
        if msg.get("role") != "user":
            continue
        content = msg.get("content", "")
        if isinstance(content, list):
            content = " ".join(b.get("text", "") for b in content if isinstance(b, dict))
        content = (content or "").strip()
        # Skip injected envelopes (role=user, not human).
        meta = msg.get("metadata") or {}
        if not content or meta.get("trusted") is False or content.startswith("[Tool execution results]"):
            continue
        collected.append(content)
        if len(collected) >= max_user:
            break
    return "\n".join(collected)[:max_chars]


def _earlier_turn_part(message) -> bool:
    """earlier-turn message sent back exactly as saved."""
    return isinstance(message, dict) and bool((message.get("metadata") or {}).get("turn_trail"))


def _tui_host_command_text(command: str) -> str:
    """Shell command from native or text host-shell args."""
    text = str(command or "").strip()
    if not text.startswith("{"):
        return text
    try:
        payload = json.loads(text)
    except (TypeError, ValueError):
        return text
    if not isinstance(payload, dict):
        return text
    for key in ("command", "cmd", "shell"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return text


_USER_REQUEST_FOLLOWS = "[End of Outis context. The user's message follows.]"


def _mark_user_request_start(messages: List[Dict], idx: int) -> None:
    """Insert _USER_REQUEST_FOLLOWS before ``messages[idx]`` when it's the person's message and a user-role message precedes it."""
    if not (0 < idx < len(messages)) or not _is_plain_user_message(messages[idx]):
        return
    prev = messages[idx - 1]
    if not isinstance(prev, dict) or prev.get("role") != "user" or _is_plain_user_message(prev):
        return
    if prev.get("content") == _USER_REQUEST_FOLLOWS:
        return
    messages.insert(idx, {"role": "user", "content": _USER_REQUEST_FOLLOWS,
                          "_agent_injected": "context", "_protected": True})


def _pin_automation_run_context(messages: List[Dict]) -> List[Dict]:
    """Pin "This scheduled run" after date/time message; both protected."""
    run_idx = next((i for i, m in enumerate(messages) if _is_automation_run_instructions_message(m)), None)
    if run_idx is None:
        return messages
    out = list(messages)
    run_msg = out.pop(run_idx)
    dt_idx = next((i for i, m in enumerate(out)
                   if isinstance(m, dict) and m.get("role") == "user"
                   and not _earlier_turn_part(m)
                   and isinstance(m.get("content"), str)
                   and m["content"].lstrip().startswith(_DATETIME_CONTEXT_PREFIX)), None)
    if dt_idx is None:
        out.insert(run_idx, {**run_msg, "_protected": True})
        return out
    out[dt_idx] = {**out[dt_idx], "_protected": True}
    out.insert(dt_idx + 1, {**run_msg, "_protected": True})
    return out


def _restore_automation_run_context(source: List[Dict], compacted: List[Dict]) -> List[Dict]:
    """Restore scheduled run's date/time and run messages after compaction."""
    run_msg = next((m for m in source or () if _is_automation_run_instructions_message(m)), None)
    if run_msg is None or any(_is_automation_run_instructions_message(m) for m in compacted):
        return compacted
    out = list(compacted)
    dt_idx = next((i for i, m in enumerate(out)
                   if isinstance(m, dict) and m.get("role") == "user"
                   and isinstance(m.get("content"), str)
                   and m["content"].lstrip().startswith(_DATETIME_CONTEXT_PREFIX)), None)
    if dt_idx is not None:
        out.insert(dt_idx + 1, run_msg)
        return out
    insert_at = 0
    while insert_at < len(out) and isinstance(out[insert_at], dict) and out[insert_at].get("role") == "system":
        insert_at += 1
    dt_msg = next((m for m in source if isinstance(m, dict) and m.get("role") == "user"
                   and isinstance(m.get("content"), str)
                   and m["content"].lstrip().startswith(_DATETIME_CONTEXT_PREFIX)), None)
    out[insert_at:insert_at] = [m for m in (dt_msg, run_msg) if m is not None]
    return out

_DATETIME_CONTEXT_PREFIX = "[Context — current date/time"


def _small_local_context(endpoint_url: str, model: str, fallback: int = 0) -> bool:
    """Local endpoint with known window under COMPACT_MANUAL_CONTEXT_LIMIT."""
    from src.constants import COMPACT_MANUAL_CONTEXT_LIMIT
    try:
        from src.models.context import budget_context_for_model, is_local_endpoint
        if not is_local_endpoint(endpoint_url):
            return False
        window = int(budget_context_for_model(endpoint_url, model, fallback=fallback) or 0)
    except Exception:
        return False
    return 0 < window < COMPACT_MANUAL_CONTEXT_LIMIT


_TURN_RULES_PREFIX = "[Outis rules for this turn; not written by the user]"


def _last_user_is_direct_request(messages, last_user: str) -> bool:
    """Latest user-role message is user's own request ``last_user``."""
    for msg in reversed(list(messages or ())):
        if not isinstance(msg, dict) or msg.get("role") != "user":
            continue
        if (msg.get("metadata") or {}).get("trusted") is False:
            continue
        if msg.get("_harness_control") or msg.get("_agent_injected") or _is_harness_context_message(msg):
            return False
        content = msg.get("content", "")
        if isinstance(content, list):
            content = " ".join(b.get("text", "") for b in content if isinstance(b, dict))
        return str(content).strip() == str(last_user or "").strip()
    return False


def _is_plain_user_message(msg) -> bool:
    """user-role message the person typed."""
    if not isinstance(msg, dict) or msg.get("role") != "user":
        return False
    meta = msg.get("metadata") or {}
    if meta.get("trusted") is False or meta.get(TURN_CONTEXT_KEY):
        return False
    return not (msg.get("_harness_control") or msg.get("_agent_injected") or _is_harness_context_message(msg))


def _is_continuation_row(msg) -> bool:
    """Server continuation frame (wakeup / goal), the turn's own row; system role, never stored."""
    if not isinstance(msg, dict) or msg.get("role") != "system":
        return False
    meta = msg.get("metadata") if isinstance(msg.get("metadata"), dict) else {}
    return bool(meta.get("wakeup")) and meta.get("trusted") is not False


def _turn_row_index(messages, plain: Optional[int] = None) -> Optional[int]:
    """Index of this turn's own row: continuation frame after the last plain user message, else ``plain`` (caller's
    latest user index)."""
    rows = list(messages or ())
    frame = next((i for i in range(len(rows) - 1, -1, -1) if _is_continuation_row(rows[i])), None)
    if frame is None:
        return plain
    last_plain = next((i for i in range(len(rows) - 1, -1, -1) if _is_plain_user_message(rows[i])), None)
    return frame if last_plain is None or frame > last_plain else plain


def _latest_message_is_fresh_user_request(messages) -> bool:
    """Latest non-system message is person's own user message."""
    for msg in reversed(list(messages or ())):
        if isinstance(msg, dict) and msg.get("role") == "system":
            continue
        return _is_plain_user_message(msg)
    return False


def _trusted_user_turns(messages) -> int:
    """Plain user message count incl. current."""
    return sum(1 for msg in (messages or ()) if _is_plain_user_message(msg))


def _consume_approved_pair(run_security, tool_name, content) -> None:
    """user-approved exact (tool, input) pair good for one dispatch."""
    try:
        pair = (str(tool_name), str(content or "").strip())
        if pair in run_security.user_approved:
            run_security.user_approved.discard(pair)
            run_security.reviewer_approved.discard(pair)
    except Exception:
        logger.debug("approved pair not consumed", exc_info=True)


def _automation_exact_tools():
    """Running automation's exact tool set, else None."""
    try:
        from src.automations.scheduler import current_automation_run
        info = current_automation_run()
    except Exception:
        return None
    exact = (info or {}).get("exact_tools")
    return frozenset(exact) if exact is not None else None


def _automation_outside_review_tools(disabled_tools=None):
    """outside_tools=review run: unoffered tools via review tier, else None."""
    try:
        from src.automations.scheduler import _all_tool_names, current_automation_run
        info = current_automation_run()
    except Exception:
        return None
    if not info or not info.get("outside_review") or info.get("exact_tools") is None:
        return None
    return (_all_tool_names() - set(info["exact_tools"]) - set(disabled_tools or ())
            - {"ask_user"})


def _autonomy_denies_holds(session_id) -> bool:
    """Held call denied instead of waiting. Never raises."""
    try:
        from src.agent import autonomy
        return autonomy.denies_holds(session_id)
    except Exception:
        return False


def _autonomy_hold_origin() -> str:
    """Held card's resume origin ('' = attended). Never raises."""
    try:
        from src.agent import autonomy
        return autonomy.hold_origin()
    except Exception:
        return ""


def _source_trust_mod():
    from src.trust import source_trust
    return source_trust


def _bind_delegate_run(**run) -> None:
    """Bind what delegate_task sub-agent inherits."""
    try:
        from src.tools.impl.delegate import DELEGATE_RUN
        DELEGATE_RUN.set(run)
    except Exception:
        logger.debug("delegate run context not bound", exc_info=True)


def _in_automation_run() -> bool:
    """True inside automation run (scheduler contextvar)."""
    try:
        from src.automations.scheduler import current_automation_run
        return current_automation_run() is not None
    except Exception:
        return False


def _has_datetime_context_message(messages) -> bool:
    """True when date/time message already in current exchange."""
    tail = []
    for msg in reversed(list(messages or ())):
        if isinstance(msg, dict) and msg.get("role") == "assistant":
            break
        tail.append(msg)
    for msg in tail:
        if not isinstance(msg, dict) or msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, str) and content.lstrip().startswith(_DATETIME_CONTEXT_PREFIX):
            return True
    return False


_AUTOMATION_RUN_MESSAGE_RE = re.compile(
    r"^\s*\[?\s*(?:Context\s*[—-]\s*)?This scheduled run\b", re.IGNORECASE)


def _is_automation_run_instructions_message(message) -> bool:
    """True for scheduler's "This scheduled run" message."""
    if not isinstance(message, dict) or message.get("role") != "user" or _earlier_turn_part(message):
        return False
    if (message.get("metadata") or {}).get("trusted") is False:
        return False
    content = message.get("content")
    return isinstance(content, str) and bool(_AUTOMATION_RUN_MESSAGE_RE.match(content))


def _is_harness_context_message(message) -> bool:
    """user-role message from harness or scheduler."""
    if not isinstance(message, dict) or message.get("role") != "user":
        return False
    content = message.get("content")
    if not isinstance(content, str):
        return False
    text = content.lstrip()
    return (text.startswith(_DATETIME_CONTEXT_PREFIX) or text.startswith(_TURN_RULES_PREFIX)
            or text == _USER_REQUEST_FOLLOWS
            or _is_automation_run_instructions_message(message))


def _read_only_shell_command(content: str) -> bool:
    """Bounded shell inspection; arbitrary shell not safe."""
    text = str(content or "").strip()
    if text.startswith("{"):
        payload = loads_or(text, {}, type=object)
        if isinstance(payload, dict):
            text = str(payload.get("command") or payload.get("cmd") or "").strip()
    if not text or any(marker in text for marker in (">", "`", "$(", "<(")):
        return False
    segments = re.split(r"&&|\|\||;|\|", text)
    if not segments or any(not segment.strip() for segment in segments):
        return False
    allowed = re.compile(
        r"^(?:pwd|ls|find|rg|grep|git\s+(?:status|diff|log|show|branch)|"
        r"sed(?!\s+-i\b)|head|tail|cat|stat|file|wc|sort|uniq|cut|"
        r"ip|ipconfig|getent|nslookup|dig|arp|hostname|uname|whoami|"
        r"echo|printf|test|true|false|:)\b",
        re.IGNORECASE,
    )
    return all(allowed.match(segment.strip()) for segment in segments)


_BINARY_ARTIFACT_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp",
    ".mp4", ".webm", ".mov", ".mkv", ".avi",
    ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus",
    ".pdf", ".zip", ".gz", ".tar",
}

_SHELL_MEDIA_ARTIFACT_SUFFIXES = {
    ".mp4", ".webm", ".mov", ".mkv", ".avi",
    ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus",
}


def _binary_artifact_path(path: str) -> bool:
    """True when artifact can't be safely synthesized as text."""
    return Path(str(path or "")).suffix.lower() in _BINARY_ARTIFACT_SUFFIXES
