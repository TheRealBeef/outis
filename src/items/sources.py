"""An item's source chat for the item-question read round (src/items/talk.py).

Pre-loaded, deterministic, owner-checked: the chat a memory was extracted from (memory ``session_id``) or a wiki
page names (frontmatter ``session``), read with ``src.chat.recall.read`` around the message nearest the item's
time. Always sent to the model as untrusted context. The loop never gets a free ``read_chat``, so it can't wander
into other chats. ``workspace_for`` = that chat's workspace (read-only file tools), None when unusable.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


def session_of(item_type: str, item: Dict[str, Any]) -> str:
    """Source chat id of a loaded item ("" = none)."""
    if not isinstance(item, dict):
        return ""
    if item_type in ("memory", "wiki"):
        return str(item.get("session") or "").strip()[:200]
    return ""


def _owner(owner: Any) -> Optional[str]:
    return str(owner) if owner else None


def _anchor(session_id: str, owner: Optional[str], at: Any) -> Optional[str]:
    """Id of the chat's last message at or before ``at`` (epoch s); None = none / not the owner's chat."""
    try:
        ts = float(at or 0)
    except (TypeError, ValueError):
        return None
    if ts <= 0:
        return None
    import core.database as _database
    from core.database import ChatMessage
    from src.chat.recall import owned_session
    when = datetime.fromtimestamp(ts, timezone.utc).replace(tzinfo=None)
    with _database.SessionLocal() as db:
        if owned_session(db, session_id, owner) is None:
            return None
        row = (db.query(ChatMessage.id).filter(ChatMessage.session_id == session_id,
                                               ChatMessage.timestamp <= when)
               .order_by(ChatMessage.timestamp.desc()).first())
        return str(row[0]) if row else None


def source_excerpt(owner: Any, item_type: str, item: Dict[str, Any], chars: Optional[int] = None) -> str:
    """The source chat stretch as plain text, clipped; "" when there is none or it is not the owner's."""
    from src.constants import ITEM_READ_SOURCE_CHARS
    chars = ITEM_READ_SOURCE_CHARS if chars is None else int(chars)
    sid = session_of(item_type, item)
    if not sid or chars <= 0:
        return ""
    from src.chat import recall
    who = _owner(owner)
    try:
        around = _anchor(sid, who, item.get("at"))
        out = recall.read(sid, owner=who, around=around) if around else recall.read(sid, owner=who, last=10)
    except Exception:
        logger.debug("item source chat not read", exc_info=True)
        return ""
    text = str((out or {}).get("results") or "") if not (out or {}).get("error") else ""
    if len(text) > chars:
        text = text[:chars].rstrip() + "\n…"
    return text


def workspace_for(owner: Any, session_id: str) -> Optional[str]:
    """Source chat's workspace folder for read-only file tools; None without an owned source chat."""
    if not session_id:
        return None
    try:
        import core.database as _database
        from src.chat.recall import owned_session
        with _database.SessionLocal() as db:
            if owned_session(db, session_id, _owner(owner)) is None:
                return None
        from src.lookout.claims import workspace_root
        return workspace_root(owner or "", session_id)
    except Exception:
        logger.debug("item source workspace not resolved", exc_info=True)
        return None
