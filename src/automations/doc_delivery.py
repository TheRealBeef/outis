"""Automation delivery to Library documents.

Only owner's own docs written; research docs refused.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from src.constants import AUTOMATION_DOC_FOLDER_NAME, AUTOMATION_DOC_TITLE_MAX_CHARS

logger = logging.getLogger(__name__)

DOC_NEW = "doc:new"
_RICH_LANGS = {"richtext", "rich-text", "html"}


def is_doc_target(target) -> bool:
    return str(target or "").strip()[:4].lower() == "doc:"


def normalize_doc_target(value) -> str:
    """``doc:new`` or ``doc:<title or id>``; ValueError if empty / too long."""
    text = str(value or "").strip()
    if not is_doc_target(text):
        raise ValueError("A document target looks like doc:<title or id> or doc:new")
    ref = " ".join(text[4:].split())
    if not ref:
        raise ValueError("doc: needs a document title or id, e.g. doc:Weekly review, or doc:new "
                         "for a new dated document each run")
    if ref.lower() == "new":
        return DOC_NEW
    if len(ref) > AUTOMATION_DOC_TITLE_MAX_CHARS:
        raise ValueError(f"The document title is too long (at most {AUTOMATION_DOC_TITLE_MAX_CHARS} characters)")
    return "doc:" + ref


def doc_ref(target) -> str:
    """Title / id part of ``doc:`` target ("" for doc:new)."""
    target = str(target or "").strip()
    return "" if target.lower() == DOC_NEW else target[4:].strip()


def _owner_filter(q, owner):
    from core.database import Document
    from sqlalchemy import or_
    if owner:
        return q.filter(Document.owner == owner)
    return q.filter(or_(Document.owner.is_(None), Document.owner == ""))


def _match(db, owner, ref: str, *, area: str | None):
    """Owner's active doc with id or title ``ref``, newest first."""
    from core.database import Document
    from sqlalchemy import func
    q = _owner_filter(db.query(Document).filter(Document.is_active == True), owner)  # noqa: E712
    if area is not None:
        q = q.filter(Document.area == area, Document.research_kind.is_(None))
    hit = q.filter(Document.id == ref).first()
    if hit is not None:
        return hit
    return (q.filter(func.lower(Document.title) == ref.lower())
            .order_by(Document.updated_at.desc()).first())


def validate_doc_target(value, owner, db=None) -> str:
    """Canonical target; ValueError when it names a research doc."""
    target = normalize_doc_target(value)
    if target == DOC_NEW:
        return target
    own_db = db is None
    if own_db:
        from core.database import SessionLocal
        db = SessionLocal()
    try:
        ref = doc_ref(target)
        if _match(db, owner, ref, area="library") is None:
            hit = _match(db, owner, ref, area=None)
            if hit is not None and (hit.area == "research" or hit.research_kind):
                raise ValueError(f"\"{ref}\" is a research document; automations save only to "
                                 "Library documents. Pick another title (a new document is created on the "
                                 "first run) or use doc:new.")
    finally:
        if own_db:
            db.close()
    return target


def describe_doc_target(target) -> str:
    from src.automations.note_delivery import describe_note_target, is_note_target
    if is_note_target(target):
        return describe_note_target(target)
    if str(target or "").strip().lower() == DOC_NEW:
        return f"a new dated Library document per run (folder \"{AUTOMATION_DOC_FOLDER_NAME}\")"
    return f"a dated section appended to the Library document \"{doc_ref(target)}\" (created on the first run if missing)"


def _local_now(tz_name, now=None) -> datetime:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    if tz_name:
        try:
            from zoneinfo import ZoneInfo
            return now.astimezone(ZoneInfo(tz_name))
        except Exception:
            pass
    return now


def _automation_folder(db, owner):
    from core.database import DocumentFolder
    owner_key = owner or ""
    folder = (db.query(DocumentFolder)
              .filter(DocumentFolder.owner == owner_key, DocumentFolder.area == "library",
                      DocumentFolder.parent_id.is_(None), DocumentFolder.name == AUTOMATION_DOC_FOLDER_NAME)
              .order_by(DocumentFolder.created_at.asc()).first())
    if folder is None:
        folder = DocumentFolder(id=f"fld-{uuid.uuid4().hex[:16]}", owner=owner_key, parent_id=None,
                                name=AUTOMATION_DOC_FOLDER_NAME, area="library")
        db.add(folder)
        db.flush()
    return folder


def _new_doc(db, owner, title, content, folder_id, summary):
    from core.database import Document, DocumentVersion
    doc = Document(id=str(uuid.uuid4()), session_id=None, title=title, language="markdown",
                   current_content=content, version_count=1, is_active=True, owner=owner or None,
                   folder_id=folder_id, area="library", research_kind=None)
    db.add(doc)
    db.add(DocumentVersion(id=str(uuid.uuid4()), document_id=doc.id, version_number=1, content=content,
                           summary=summary, source="ai"))
    return doc


def _fire_created(doc, origin_automation_id=None, hop: int = 0) -> None:
    """Event names saving automation, so it can't re-trigger itself."""
    try:
        from src.automations.event_bus import fire_event
        fire_event("document_created", doc.owner, data={"document_id": doc.id, "title": str(doc.title or "")[:200]},
                   **({"origin_automation_id": str(origin_automation_id), "hop": int(hop)} if origin_automation_id else {}))
    except Exception:
        logger.debug("document_created event dispatch failed", exc_info=True)


def save_answer(db, automation, target, text, *, tz_name=None, now=None, hop: int = 1, job=None) -> dict | None:
    """Write run's answer to ``target``; None when nothing to save.

    Returns {"id", "title", "created", "version", "kind"}. Raises on DB error.
    """
    from src.automations.note_delivery import is_note_target
    if is_note_target(target):
        from src.automations import note_delivery
        out = note_delivery.save_answer(automation, target, text, tz_name=tz_name, now=now, job=job)
        return ({"id": out["path"], "title": out["path"], "created": out["created"], "kind": "note"}
                if out else None)
    body = str(text or "").strip()
    if not body:
        return None
    target = normalize_doc_target(target)
    owner = getattr(automation, "owner", None)
    name = " ".join(str(getattr(automation, "name", "") or "Automation").split())[:120] or "Automation"
    local = _local_now(tz_name, now)
    stamp = local.strftime("%Y-%m-%d %H:%M")
    summary = f"Automation \"{name}\" run {stamp}"[:200]
    if target == DOC_NEW:
        folder = _automation_folder(db, owner)
        title = f"{name} {local.strftime('%Y-%m-%d')}"
        if _match(db, owner, title, area="library") is not None:
            title = f"{name} {stamp}"
        doc = _new_doc(db, owner, title[:AUTOMATION_DOC_TITLE_MAX_CHARS], body, folder.id, summary)
        db.commit()
        _fire_created(doc, getattr(automation, "id", None), hop)
        return {"id": doc.id, "title": doc.title, "created": True, "version": 1, "kind": "document"}
    ref = doc_ref(target)
    doc = _match(db, owner, ref, area="library")
    section = f"## {stamp}\n\n{body}\n"
    if doc is None:
        doc = _new_doc(db, owner, ref, f"# {ref}\n\n{section}", None, summary)
        db.commit()
        _fire_created(doc, getattr(automation, "id", None), hop)
        return {"id": doc.id, "title": doc.title, "created": True, "version": 1, "kind": "document"}
    from core.database import DocumentVersion
    if str(doc.language or "").lower() in _RICH_LANGS:
        from src.research.store import _md_to_richtext
        addition = _md_to_richtext(section)
        content = (doc.current_content or "") + addition
    else:
        current = (doc.current_content or "").rstrip("\n")
        content = (current + "\n\n" if current else "") + section
    new_ver = (doc.version_count or 1) + 1
    doc.current_content = content
    doc.version_count = new_ver
    doc.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.add(DocumentVersion(id=str(uuid.uuid4()), document_id=doc.id, version_number=new_ver,
                           content=content, summary=summary, source="ai"))
    db.commit()
    return {"id": doc.id, "title": doc.title, "created": False, "version": new_ver, "kind": "document"}


def validate_save_to(value, owner, primary=None, db=None) -> str | None:
    """"Also save to" target (None = off); ValueError unless distinct doc target."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("save_to must be text: doc:<title or id>, doc:new, note:daily, note:<page> or note:new:<folder>")
    text = value.strip()
    if not text or text.lower() in ("none", "off"):
        return None
    from src.automations.note_delivery import is_note_target, normalize_note_target
    if is_note_target(text):
        target = normalize_note_target(text)
        if primary and is_note_target(primary) and normalize_note_target(primary).lower() == target.lower():
            raise ValueError("save_to is the same wiki page as the delivery target; leave save_to empty")
        return target
    if not is_doc_target(text):
        raise ValueError("save_to takes a Library document (doc:<title or id>, doc:new) or a wiki page "
                         "(note:daily, note:<page>, note:new:<folder>)")
    target = validate_doc_target(text, owner, db=db)
    if primary and is_doc_target(primary) and normalize_doc_target(primary).lower() == target.lower():
        raise ValueError("save_to is the same document as the delivery target; leave save_to empty")
    return target
