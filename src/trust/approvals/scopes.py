"""Wire values and scope markers for tool approval continuations."""

from __future__ import annotations

import hmac
import logging
from enum import Enum
from hashlib import sha256

from src.constants import NINFER_WIRE_KEY

logger = logging.getLogger(__name__)


TASK_APPROVAL_DECISION = "approve_task"
CHAT_SESSION_APPROVAL_DECISION = "approve"
DENY_APPROVAL_DECISION = "deny"

CHAT_SESSION_APPROVAL_CONTEXT_MARKER = "_tool_approval_chat_session_granted"

CHAT_SESSION_APPROVAL_SIGNATURE_FIELD = "_server_grant"


def _grant_key() -> bytes | None:
    """Grant signature key, or None. Persistent: grants survive restart."""
    try:
        from core.secret_storage import _load_or_create_key

        return _load_or_create_key()
    except Exception as exc:
        logger.warning("Tool approval grant key unavailable: %s", exc)
        return None


def sign_chat_session_grant(
    session_id: object,
    approval_id: object,
    decision: object,
) -> str | None:
    """Server signature for one resolved chat-session grant."""

    key = _grant_key()
    if key is None:
        return None
    payload = "\x00".join(
        (
            str(session_id or ""),
            str(approval_id or ""),
            str(decision or "").strip().lower(),
        )
    )
    return hmac.new(key, payload.encode("utf-8"), sha256).hexdigest()


_SERVER_OWNED_METADATA_KEYS = (
    "tool_events",
    CHAT_SESSION_APPROVAL_CONTEXT_MARKER,
    "prompt_manifest",
    NINFER_WIRE_KEY,
    "step_context",
    "helpers_taken",
)


def sanitize_client_message_metadata(metadata):
    """Drop server-owned keys from caller metadata (signature is the grant control)."""
    if not isinstance(metadata, dict):
        return metadata
    if not any(key in metadata for key in _SERVER_OWNED_METADATA_KEYS):
        return metadata
    return {
        key: value
        for key, value in metadata.items()
        if key not in _SERVER_OWNED_METADATA_KEYS
    }


def stamp_chat_session_grant(
    ask_user: dict,
    session_id: object,
    decision: object,
) -> None:
    """Record server grant on card it just resolved. Server resolve path only."""
    if not isinstance(ask_user, dict):
        return
    if str(decision or "").strip().lower() != CHAT_SESSION_APPROVAL_DECISION:
        ask_user.pop(CHAT_SESSION_APPROVAL_SIGNATURE_FIELD, None)
        return
    signature = sign_chat_session_grant(
        session_id,
        ask_user.get("approval_id"),
        CHAT_SESSION_APPROVAL_DECISION,
    )
    if signature:
        ask_user[CHAT_SESSION_APPROVAL_SIGNATURE_FIELD] = signature


def verify_chat_session_grant(
    signature: object,
    session_id: object,
    approval_id: object,
    decision: object,
) -> bool:
    """Whether *signature* is this server's grant for that approval. Fails closed.
    Session + approval ids signed: no cross-chat replay.
    """
    if (
        not isinstance(signature, str)
        or len(signature) != sha256().digest_size * 2
        or any(character not in "0123456789abcdef" for character in signature)
    ):
        return False
    expected = sign_chat_session_grant(session_id, approval_id, decision)
    if expected is None:
        return False
    return hmac.compare_digest(signature, expected)


class ToolApprovalScope(str, Enum):
    SINGLE_ACTION = "single_action"
    TASK = "task"
    CHAT_SESSION = "chat_session"


def scope_for_decision(decision: object) -> ToolApprovalScope | None:
    normalized = str(decision or "").strip().lower()
    if normalized == TASK_APPROVAL_DECISION:
        return ToolApprovalScope.TASK
    if normalized == CHAT_SESSION_APPROVAL_DECISION:
        return ToolApprovalScope.CHAT_SESSION
    return None
