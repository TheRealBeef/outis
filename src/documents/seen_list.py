"""Documents "New" = seen list ``documents`` (core/seen.py).

Library documents (area ``library``, active, not archived, not email drafts). ``at`` = ``updated_at``; snap =
title, folder and a content line (size + hash), so a rewrite is "Changed". Listed: documents updated after
``since`` plus every document you have seen (marked). Who wrote is the latest version's ``source``: yours
(``SEEN_DOC_OWN_SOURCES``, or no new version, as a coalesced edit or a rename) is marked seen as it is; someone
else's version on a document that existed when you looked stores the version you last saw as the mark (diff).
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core import seen
from src import constants as C

SEEN_LIST = "documents"
SEEN_AREA = "documents"


def _epoch(dt: Optional[datetime]) -> float:
    if dt is None:
        return 0.0
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()


def content_line(content: str) -> str:
    text = content or ""
    return f"{len(text)} chars · {hashlib.sha1(text.encode('utf-8')).hexdigest()[:8]}"


def snap_of(title: str, folder: str, content: str) -> Dict[str, str]:
    return {"title": title or "Untitled", "folder": folder or "", "content": content_line(content)}


def _provider(owner: str, since: float) -> List[Dict[str, Any]]:
    from sqlalchemy import or_
    from core.database import Document, DocumentFolder, DocumentVersion, SessionLocal
    owner = str(owner or "")
    marks = seen.marks_of(owner, SEEN_LIST)
    since_dt = datetime.fromtimestamp(float(since), timezone.utc).replace(tzinfo=None)
    own_sources = set(C.SEEN_DOC_OWN_SOURCES)
    items: List[Dict[str, Any]] = []
    quiet: List[Dict[str, Any]] = []
    with SessionLocal() as db:
        def docs(cond):
            q = db.query(Document).filter(
                Document.is_active == True,  # noqa: E712
                or_(Document.archived == False, Document.archived.is_(None)),  # noqa: E712
                Document.area == "library",
                or_(Document.language.is_(None), Document.language != "email"), cond)
            return (q.filter(Document.owner == owner) if owner else q).all()
        rows = {d.id: d for d in docs(Document.updated_at > since_dt)}
        marked = [i for i in marks if i not in rows]
        for start in range(0, len(marked), 500):
            rows.update({d.id: d for d in docs(Document.id.in_(marked[start:start + 500]))})
        if not rows:
            return []
        folder_ids = {d.folder_id for d in rows.values() if d.folder_id}
        folders = dict(db.query(DocumentFolder.id, DocumentFolder.name).filter(
            DocumentFolder.id.in_(folder_ids)).all()) if folder_ids else {}
        versions: Dict[str, List[Any]] = {}
        ids = list(rows)
        for start in range(0, len(ids), 500):
            for v in (db.query(DocumentVersion.id, DocumentVersion.document_id, DocumentVersion.version_number,
                               DocumentVersion.source, DocumentVersion.created_at)
                      .filter(DocumentVersion.document_id.in_(ids[start:start + 500])).all()):
                versions.setdefault(v.document_id, []).append(v)
        bases: Dict[str, Any] = {}
        for doc_id, doc in rows.items():
            folder = folders.get(doc.folder_id, "") if doc.folder_id else ""
            item = {"id": doc_id, "at": _epoch(doc.updated_at), "snap": snap_of(doc.title, folder, doc.current_content)}
            items.append(item)
            vs = sorted(versions.get(doc_id, []), key=lambda v: v.version_number)
            last = vs[-1] if vs else None
            if last is None or _epoch(last.created_at) <= since or (last.source or "ai") in own_sources:
                quiet.append(item)
                continue
            base = next((v for v in reversed(vs[:-1])
                         if _epoch(v.created_at) <= since or (v.source or "ai") in own_sources), None)
            if base is None:
                continue
            mark = marks.get(doc_id)
            if mark is not None and mark["seen_at"] >= _epoch(base.created_at):
                continue
            bases[doc_id] = (base.id, doc.title, folder)
        if bases:
            content = dict(db.query(DocumentVersion.id, DocumentVersion.content).filter(
                DocumentVersion.id.in_([b[0] for b in bases.values()])).all())
            for doc_id, (vid, title, folder) in bases.items():
                quiet.append({"id": doc_id, "snap": snap_of(title, folder, content.get(vid) or "")})
    if quiet:
        seen.put_marks(owner, SEEN_LIST, quiet, since=since)
    return items


def register() -> None:
    seen.register_list(SEEN_LIST, _provider, area=SEEN_AREA)


register()
