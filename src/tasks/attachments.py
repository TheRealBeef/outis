"""Task attachments = links to a workspace file, a wiki page or an email (Outis only).

Rows in ``task_attachments``; never pushed to TickTick (not even in the ```outis block: refs are paths and
Message-IDs, private). ``file`` = path relative to the default workspace root, ``page`` = wiki page path,
``email`` = Message-ID (opened through /api/email/locate).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from src.constants import (TASK_ATTACHMENT_KINDS, TASK_ATTACHMENT_REF_CHARS, TASK_ATTACHMENT_TITLE_CHARS,
                           TASK_ATTACHMENTS_MAX)


class AttachmentError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def public(row) -> dict:
    return {"id": row.id, "kind": row.kind, "ref": row.ref, "title": row.title or _default_title(row.kind, row.ref)}


def _default_title(kind: str, ref: str) -> str:
    if kind in ("file", "page"):
        name = ref.rstrip("/").rsplit("/", 1)[-1]
        return name[:-3] if kind == "page" and name.lower().endswith(".md") else name
    return "Email"


def clean_ref(kind: Any, ref: Any) -> tuple[str, str]:
    kind = str(kind or "").strip().lower()
    if kind not in TASK_ATTACHMENT_KINDS:
        raise AttachmentError(f"kind must be one of {', '.join(TASK_ATTACHMENT_KINDS)}")
    ref = str(ref or "").strip()
    if not ref or len(ref) > TASK_ATTACHMENT_REF_CHARS or any(c in ref for c in "\r\n\x00"):
        raise AttachmentError(f"ref must be 1-{TASK_ATTACHMENT_REF_CHARS} characters on one line")
    if kind in ("file", "page"):
        ref = ref.replace("\\", "/").lstrip("/")
        if any(part == ".." for part in ref.split("/")):
            raise AttachmentError("ref must stay inside the workspace / wiki")
    if kind == "email":
        ref = ref[len("email:"):] if ref.startswith("email:") else ref
    return kind, ref


def for_items(db, owner: str, item_ids) -> dict[str, list[dict]]:
    """{task id: [attachment, ...]} (oldest first)."""
    from core.database import TaskAttachment
    ids = [i for i in dict.fromkeys(item_ids or []) if i]
    if not ids:
        return {}
    out: dict[str, list[dict]] = {}
    rows = (db.query(TaskAttachment).filter(TaskAttachment.owner == (owner or ""), TaskAttachment.item_id.in_(ids))
            .order_by(TaskAttachment.created_at, TaskAttachment.id).all())
    for r in rows:
        out.setdefault(r.item_id, []).append(public(r))
    return out


def _task(db, owner: str, item_id: str):
    from core.database import TaskItem
    row = db.get(TaskItem, str(item_id or ""))
    if row is None or (row.owner or "") != (owner or "") or row.deleted_at is not None:
        raise AttachmentError("task not found")
    return row


def add(db, owner: str, item_id: str, kind: Any, ref: Any, title: Any = None) -> dict:
    """Link once per (kind, ref); an existing link comes back unchanged. Caller commits."""
    from core.database import TaskAttachment
    task = _task(db, owner, item_id)
    kind, ref = clean_ref(kind, ref)
    rows = db.query(TaskAttachment).filter(TaskAttachment.owner == (owner or ""), TaskAttachment.item_id == task.id).all()
    for r in rows:
        if r.kind == kind and r.ref == ref:
            return public(r)
    if len(rows) >= TASK_ATTACHMENTS_MAX:
        raise AttachmentError(f"at most {TASK_ATTACHMENTS_MAX} attachments per task")
    name = " ".join(str(title or "").split())[:TASK_ATTACHMENT_TITLE_CHARS] or None
    row = TaskAttachment(id="ta_" + uuid.uuid4().hex[:16], owner=owner or "", item_id=task.id, kind=kind, ref=ref,
                         title=name, created_at=_now())
    db.add(row)
    db.flush()
    return public(row)


def remove(db, owner: str, item_id: str, attachment: str) -> dict:
    """Unlink by attachment id or by ref; returns the link (Undo adds it back). Caller commits."""
    from core.database import TaskAttachment
    task = _task(db, owner, item_id)
    key = str(attachment or "").strip()
    rows = db.query(TaskAttachment).filter(TaskAttachment.owner == (owner or ""), TaskAttachment.item_id == task.id).all()
    hit = next((r for r in rows if r.id == key), None) or next((r for r in rows if r.ref == key), None)
    if hit is None:
        raise AttachmentError("attachment not found")
    out = public(hit)
    db.delete(hit)
    db.flush()
    return out


def copy(db, owner: str, src_id: str, dst_id: str) -> int:
    """Copy ``src_id``'s links onto ``dst_id`` (duplicate / template). Caller commits."""
    from core.database import TaskAttachment
    n = 0
    for a in for_items(db, owner, [src_id]).get(src_id, []):
        db.add(TaskAttachment(id="ta_" + uuid.uuid4().hex[:16], owner=owner or "", item_id=dst_id, kind=a["kind"],
                              ref=a["ref"], title=a["title"], created_at=_now()))
        n += 1
    if n:
        db.flush()
    return n
