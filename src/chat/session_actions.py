"""Session actions shared by REST routes and scheduler."""

import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

_FRESH_EMPTY_SESSION_GRACE = timedelta(minutes=10)
_FRESH_SESSION_GRACE = _FRESH_EMPTY_SESSION_GRACE


def _utcnow_naive() -> datetime:
    """Naive UTC for session DateTime columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _as_naive_utc(value):
    if value is None:
        return None
    if getattr(value, "tzinfo", None) is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def is_session_recently_active(row, now=None, grace=_FRESH_SESSION_GRACE) -> bool:
    """True while session too fresh to auto-delete."""
    now = _as_naive_utc(now) or _utcnow_naive()
    for attr in ("last_message_at", "last_accessed", "updated_at", "created_at"):
        value = _as_naive_utc(getattr(row, attr, None))
        if not value:
            continue
        if value >= now:
            return True
        if now - value <= grace:
            return True
    return False


async def run_auto_sort(owner: str, skip_llm: bool = False,
                        record: dict | None = None, progress=None, lead_persona: str | None = None) -> str:
    """Chat tidy (Housekeeping run); empty and leftover Incognito chats to Trash. Returns human-readable summary."""
    from core.database import SessionLocal, Session as DbSession, ChatMessage as DbMsg
    from src.data import trash
    from src.data.housekeeping_runs import item as _item

    items = record.setdefault("items", []) if record is not None else []
    undo = record.setdefault("undo", []) if record is not None else []

    db = SessionLocal()
    to_trash = []
    try:
        rows = db.query(DbSession).filter(
            DbSession.archived == False,  # noqa: E712
            *([DbSession.owner == owner] if owner else []),
        ).all()

        cleanup_now = _utcnow_naive()
        for row in rows:
            if getattr(row, 'is_important', False):
                continue
            created_at = _as_naive_utc(row.created_at or row.updated_at) or _utcnow_naive()
            is_fresh = (_utcnow_naive() - created_at) < _FRESH_EMPTY_SESSION_GRACE
            if (row.name or "").strip() == "Incognito":
                to_trash.append((row.id, row.name, "incognito"))
                continue
            if is_session_recently_active(row, now=cleanup_now):
                continue

            if is_fresh or db.query(DbMsg.id).filter(DbMsg.session_id == row.id).first():
                continue
            to_trash.append((row.id, row.name, "empty"))
    finally:
        db.close()

    cleaned = 0
    for sid, name, reason in to_trash:
        try:
            trash.trash(owner or None, "chats", sid)
        except Exception as exc:
            logger.debug("Auto-sort: chat %s not moved to the Trash: %s", sid[:8], exc)
            continue
        cleaned += 1
        items.append(_item("removed", name or "Untitled chat", before=reason, after="Trash", kind="chat"))
        undo.append({"op": "trash_restore", "source": "chats", "id": sid})
    if cleaned:
        logger.info("Auto-sort: moved %d empty or Incognito chats to the Trash", cleaned)
    cleaned_text = f"Moved {cleaned} chat{'' if cleaned == 1 else 's'} to the Trash"

    if skip_llm:
        return f"{cleaned_text} (folder sort skipped)."
    from src.organise import entry as organise_entry
    try:
        out = await organise_entry.run_area(owner, "chats", record if record is not None else {},
                                            params={"persona": lead_persona} if lead_persona else None,
                                            progress=progress)
    except organise_entry.EntryError as exc:
        return f"{cleaned_text}. Organise skipped: {exc}"
    return f"{cleaned_text}. {organise_entry.render(out)}"

