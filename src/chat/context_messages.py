"""Context-message transforms ChatSession.get_context_messages runs (registered as hook ``context_messages``)."""
from __future__ import annotations

from typing import Any, Dict, List

from src.agent import stopped_turn
from src.agent.context import settings as context_settings
from src.chat import steer
from src.models import ninfer_wire, reasoning_effort
from src.sandbox import background_tool_jobs
from src.trust.approvals.scopes import (
    CHAT_SESSION_APPROVAL_CONTEXT_MARKER, CHAT_SESSION_APPROVAL_DECISION,
    CHAT_SESSION_APPROVAL_SIGNATURE_FIELD, verify_chat_session_grant,
)


def _history_grants_chat_session_approval(
    history: List[Any],
    session_id: str,
) -> bool:
    """Exact chat has a resolved session-scope grant."""

    expected_session = str(session_id or "")
    if not expected_session:
        return False
    for message in reversed(history or []):
        metadata = getattr(message, "metadata", None)
        if not isinstance(metadata, dict):
            continue
        tool_events = metadata.get("tool_events")
        if not isinstance(tool_events, list):
            continue
        for event in reversed(tool_events):
            ask_user = event.get("ask_user") if isinstance(event, dict) else None
            if not isinstance(ask_user, dict):
                continue
            if (
                ask_user.get("kind") == "tool_approval"
                and ask_user.get("resolved") == CHAT_SESSION_APPROVAL_DECISION
                and str(ask_user.get("session_id") or "") == expected_session
                and verify_chat_session_grant(
                    ask_user.get(CHAT_SESSION_APPROVAL_SIGNATURE_FIELD),
                    expected_session,
                    ask_user.get("approval_id"),
                    CHAT_SESSION_APPROVAL_DECISION,
                )
            ):
                return True
    return False


def _with_thinking(message: Dict[str, Any], keep: bool) -> Dict[str, Any]:
    """An assistant row with its thinking exactly as generated (``keep``), else without any. A stopped answer's
    saved thinking (resume) and a tool-free answer saved without a wire get it the same way."""
    if message.get("role") != "assistant":
        return message
    if not keep:
        return {k: v for k, v in message.items() if k != "reasoning_content"} if "reasoning_content" in message \
            else message
    if message.get("reasoning_content"):
        return message
    md = message.get("metadata") or {}
    thinking = str(md.get("thinking") or "")
    if not thinking.strip() or (md.get("tool_events") and not md.get("stopped")):
        return message
    return {**message, "reasoning_content": thinking}


NOTICE_HEAD = "[Outis note] Shown to the user by the app, not your words: "


def _as_notice(message: Dict[str, Any]) -> Dict[str, Any]:
    """A server line of the chat (``autonomy.chat_notice``), marked as such for the model."""
    if message.get("role") != "assistant" or not (message.get("metadata") or {}).get("autonomy_notice"):
        return message
    return {**message, "content": NOTICE_HEAD + str(message.get("content") or "")}


def context_messages(session: Any, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Background results, stop lines, saved turns as sent, steer, earlier trails, thinking, chat grant marker.

    append-only history on every host: a turn with a saved wire (``ninfer_wire``) comes back exactly as it
    was sent; an older or unsaveable one as its trail (deterministic, no thinking). Thinking follows the
    route (``reasoning_effort.replay_thinking``): every replayed round, answer and stopped answer keeps it,
    else none does. ``context_earlier_work`` off: answers only."""
    messages = [_as_notice(message) for message in messages if not (message.get("metadata") or {}).get("chat_type")]
    messages = [part for message in messages for part in (
        *background_tool_jobs.background_result_context(message.get('metadata')), message,
    )]
    earlier_work = context_settings.flag("context_earlier_work")
    messages = ninfer_wire.mark(messages) if earlier_work else ninfer_wire.strip(messages)
    messages = [part for message in messages for part in stopped_turn.expand_stopped(message)]
    messages = [part for message in messages for part in steer.expand_steer(message)]
    if earlier_work:
        messages = stopped_turn.expand_trails(messages)
        messages = ninfer_wire.expand(messages, stopped_turn.TRAIL_MARK, stopped_turn.TRAIL_ORIGINAL,
                                       card_trail=stopped_turn.card_round_trail)
    keep = reasoning_effort.replay_thinking(getattr(session, "endpoint_url", "") or "",
                                            getattr(session, "model", "") or "")
    messages = [_with_thinking(m, keep) for m in messages]
    if not _history_grants_chat_session_approval(getattr(session, "history", None) or [], getattr(session, "id", "")):
        return messages

    for index in range(len(messages) - 1, -1, -1):
        if messages[index].get("role") != "user":
            continue
        message = dict(messages[index])
        metadata = dict(message.get("metadata") or {})
        metadata[CHAT_SESSION_APPROVAL_CONTEXT_MARKER] = True
        message["metadata"] = metadata
        messages[index] = message
        break
    return messages
