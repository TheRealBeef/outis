"""Undo for chat Rewind."""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from src.chat import message_undo

KIND = "rewind"


class RewindUndoError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def copies(rows: List[Any]) -> List[Dict[str, Any]]:
    """Column copies of rows to cut; take before delete commits."""
    return message_undo.snapshot(rows) if rows else []


def snapshot(session_id: str, owner: Optional[str], kept_last_id: Optional[str],
             rows: List[Dict[str, Any]], sft_lines: Optional[List[str]] = None) -> Optional[str]:
    """Hold rows + removed trace lines; returns token."""
    from src.constants import CHAT_REWIND_UNDO_SECONDS
    return message_undo.hold(owner, session_id, rows, sft_lines, kind=KIND,
                             ttl=CHAT_REWIND_UNDO_SECONDS, extra={"kept_last": kept_last_id})


def restore(session_manager, session_id: str, owner: Optional[str], token: str,
            restore_sft: Optional[Callable[[Optional[str], List[str]], None]] = None) -> int:
    """Restore cut rows; returns count. 404 expired, 409 chat moved on."""
    from core.database import ChatMessage as DbChatMessage, Session as DbSession, SessionLocal
    from datetime import datetime, timezone
    token = str(token or "")
    held = message_undo.take(owner, session_id, token, kind=KIND)
    if held is None:
        raise RewindUndoError("Nothing to undo (it expired).", 404)
    with SessionLocal() as db:
        try:
            rows = db.query(DbChatMessage).filter(DbChatMessage.session_id == session_id) \
                .order_by(DbChatMessage.timestamp).all()
            last = rows[-1].id if rows else None
            if last != held["extra"].get("kept_last"):
                message_undo.give_back(token, held)
                raise RewindUndoError("The chat has new messages since the rewind; Undo would mix them up.", 409)
            back = [DbChatMessage(**r) for r in held["rows"]]
            db.add_all(back)
            message_undo.restoring(db, session_id, back)
            sess = db.query(DbSession).filter(DbSession.id == session_id).first()
            if sess is not None:
                sess.message_count = len(rows) + len(held["rows"])
                sess.updated_at = datetime.now(timezone.utc)
            db.commit()
        except RewindUndoError:
            raise
        except Exception:
            db.rollback()
            message_undo.give_back(token, held)
            raise
    if restore_sft is not None and held.get("sft_lines"):
        restore_sft(owner, held["sft_lines"])
    try:
        session_manager._load_session_from_db(session_id)
    except Exception:
        pass
    return len(held["rows"])
