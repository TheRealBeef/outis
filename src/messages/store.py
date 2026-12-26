"""Messages store (``user_messages``).

One row per ``send_user`` call: an automation run (not its reply turns: those thread under the run's message)
or a chat turn. Markdown body, read / archived state; live area ``messages`` pings on every commit.
"""
from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Dict, List, Optional

from core.database import utcnow_naive

logger = logging.getLogger(__name__)


class MessageError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _iso(dt) -> Optional[str]:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def _items(raw) -> List[Dict[str, Any]]:
    try:
        value = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        return []
    return [i for i in value if isinstance(i, dict)] if isinstance(value, list) else []


def _dict(row) -> Dict[str, Any]:
    return {"id": row.id, "body": row.body or "", "source_kind": row.source_kind, "source_id": row.source_id,
            "source_name": row.source_name or "", "run_id": row.run_id, "created_at": _iso(row.created_at),
            "read": row.read_at is not None, "archived": row.archived_at is not None,
            "can_reply": row.source_kind == "automation" and bool(row.run_id),
            "attachments": _items(getattr(row, "attachments", None)),
            "questions": _items(getattr(row, "questions", None)), "answers": _items(getattr(row, "answers", None)),
            "answered_at": _iso(getattr(row, "answered_at", None))}


def _shown(owner: str, out: Dict[str, Any]) -> Dict[str, Any]:
    """Pictures as drawn now (src/messages/attachments.py ``refresh`` + ``card``)."""
    if out.get("attachments"):
        from src.messages import attachments as msg_attach
        out["attachments"] = msg_attach.card(msg_attach.refresh(owner, out["attachments"]))
    return out


def preview(body: str) -> str:
    from src.constants import MESSAGE_PREVIEW_CHARS
    from src.notify.notifications import summary_text
    text = summary_text(body or "") or " ".join(str(body or "").split())
    return text if len(text) <= MESSAGE_PREVIEW_CHARS else text[:MESSAGE_PREVIEW_CHARS].rstrip() + "…"


def create(owner: str, body: str, *, source_kind: str, source_id: Optional[str] = None, source_name: str = "",
           run_id: Optional[str] = None, notify: bool = True,
           attachments: Optional[List[Dict[str, Any]]] = None,
           questions: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Store one message; ``notify`` sends a short preview (source ``messages``) that opens it.
    ``attachments``: picture items from src/messages/attachments.py ``resolve``."""
    from core.database import SessionLocal, UserMessage
    from src.constants import MESSAGE_SOURCE_KINDS
    if source_kind not in MESSAGE_SOURCE_KINDS:
        raise MessageError(f"unknown message source {source_kind!r}")
    body = str(body or "").strip()
    if not body:
        raise MessageError("empty message")
    row = UserMessage(id=uuid.uuid4().hex, owner=str(owner or ""), source_kind=source_kind,
                      source_id=source_id or None, source_name=str(source_name or "")[:200], run_id=run_id or None,
                      body=body, created_at=utcnow_naive(),
                      attachments=json.dumps(attachments, ensure_ascii=False) if attachments else None,
                      questions=json.dumps(questions, ensure_ascii=False) if questions else None)
    with SessionLocal() as db:
        db.add(row)
        db.commit()
        out = _dict(row)
    if notify:
        try:
            from src.notify import notifications
            notifications.spawn("messages", out["source_name"] or "Message from Outis",
                                questions_prefix(questions) + preview(body),
                                owner=owner or None, open=f"#open=messages&id={out['id']}",
                                kind="message", **({"attachments": attachments} if attachments else {}))
        except Exception:
            logger.debug("message notification not sent", exc_info=True)
    return out


def questions_prefix(questions) -> str:
    """"2 questions · " before a notification text when the message asks something."""
    n = len([q for q in questions or [] if isinstance(q, dict)])
    return f"{n} question{'s' if n != 1 else ''} · " if n else ""


def answer(owner: str, message_id: str, rows) -> Dict[str, Any]:
    """Store the user's answers to a message's questions, once. Returns {"message", "fresh", "text"}: ``fresh``
    False = answered before (nothing new is sent; a reply corrects). Raises MessageError."""
    from core.database import SessionLocal, UserMessage
    from src.messages import questions as msg_questions
    with SessionLocal() as db:
        row = _owned(db, owner).filter(UserMessage.id == message_id).first()
        if row is None:
            raise MessageError("Message not found", 404)
        qs = _items(row.questions)
        if not qs:
            raise MessageError("This message asks no questions.")
        if row.answered_at is not None:
            return {"message": _dict(row), "fresh": False, "text": ""}
        try:
            clean = msg_questions.clean_answers(qs, rows)
        except msg_questions.QuestionError as exc:
            raise MessageError(str(exc))
        now = utcnow_naive()
        n = (db.query(UserMessage).filter(UserMessage.id == message_id, UserMessage.answered_at.is_(None))
             .update({"answers": json.dumps(clean, ensure_ascii=False), "answered_at": now,
                      "read_at": row.read_at or now}, synchronize_session=False))
        db.commit()
        db.refresh(row)
        return {"message": _dict(row), "fresh": bool(n), "text": msg_questions.answers_text(qs, clean) if n else ""}


def unanswer(owner: str, message_id: str) -> None:
    """The answers could not be delivered: back to unanswered, so the user can submit again."""
    from core.database import SessionLocal, UserMessage
    with SessionLocal() as db:
        _owned(db, owner).filter(UserMessage.id == message_id).update(
            {"answers": None, "answered_at": None}, synchronize_session=False)
        db.commit()


def _owned(db, owner: str):
    from core.database import UserMessage
    return db.query(UserMessage).filter(UserMessage.owner == str(owner or ""))


def list_messages(owner: str, *, archived: bool = False, limit: Optional[int] = None,
                  before: Optional[str] = None) -> Dict[str, Any]:
    """Newest first; ``before`` = a message id (older ones after it)."""
    from core.database import SessionLocal, UserMessage
    from src.constants import MESSAGES_PAGE_MAX, MESSAGES_PAGE_SIZE
    n = max(1, min(int(limit or MESSAGES_PAGE_SIZE), MESSAGES_PAGE_MAX))
    with SessionLocal() as db:
        q = _owned(db, owner).filter(UserMessage.archived_at.isnot(None) if archived
                                     else UserMessage.archived_at.is_(None))
        if before:
            ref = _owned(db, owner).filter(UserMessage.id == before).first()
            if ref is not None:
                q = q.filter(UserMessage.created_at < ref.created_at)
        rows = q.order_by(UserMessage.created_at.desc(), UserMessage.id).limit(n + 1).all()
        unread = _owned(db, owner).filter(UserMessage.read_at.is_(None), UserMessage.archived_at.is_(None)).count()
        page = [_dict(r) for r in rows[:n]]
    return {"messages": [_shown(owner, m) for m in page], "more": len(rows) > n, "unread": unread}


def unread_count(owner: str) -> int:
    from core.database import SessionLocal, UserMessage
    with SessionLocal() as db:
        return _owned(db, owner).filter(UserMessage.read_at.is_(None), UserMessage.archived_at.is_(None)).count()


def get(owner: str, message_id: str) -> Dict[str, Any]:
    """One message; an automation one carries its run's reply thread."""
    from core.database import SessionLocal, UserMessage
    with SessionLocal() as db:
        row = _owned(db, owner).filter(UserMessage.id == message_id).first()
        if row is None:
            raise MessageError("Message not found", 404)
        out = _dict(row)
    _shown(owner, out)
    if out["can_reply"]:
        out["thread"] = _thread(owner, out["run_id"])
    return out


def _thread(owner: str, run_id: str) -> List[Dict[str, Any]]:
    try:
        from core.database import SessionLocal
        from src.automations import messages as automsg
        with SessionLocal() as db:
            row = automsg._owned_run(db, owner, run_id)
            return automsg.thread_of(row[0].details) if row else []
    except Exception:
        logger.debug("message thread not read", exc_info=True)
        return []


def mark_read(owner: str, ids: Optional[List[str]] = None, *, read: bool = True) -> int:
    """``ids`` None = every unread one."""
    from core.database import SessionLocal, UserMessage
    with SessionLocal() as db:
        q = _owned(db, owner)
        if ids is not None:
            q = q.filter(UserMessage.id.in_([str(i) for i in ids]))
        q = q.filter(UserMessage.read_at.is_(None)) if read else q.filter(UserMessage.read_at.isnot(None))
        rows = q.all()
        for r in rows:
            r.read_at = utcnow_naive() if read else None
        db.commit()
        return len(rows)


def set_archived(owner: str, message_id: str, archived: bool) -> Dict[str, Any]:
    from core.database import SessionLocal, UserMessage
    with SessionLocal() as db:
        row = _owned(db, owner).filter(UserMessage.id == message_id).first()
        if row is None:
            raise MessageError("Message not found", 404)
        row.archived_at = utcnow_naive() if archived else None
        if archived and row.read_at is None:
            row.read_at = utcnow_naive()
        db.commit()
        return _dict(row)


def delete(owner: str, message_id: str) -> None:
    """For good (the user's explicit Delete; Archive is the soft way)."""
    from core.database import SessionLocal, UserMessage
    with SessionLocal() as db:
        row = _owned(db, owner).filter(UserMessage.id == message_id).first()
        if row is None:
            raise MessageError("Message not found", 404)
        db.delete(row)
        db.commit()
