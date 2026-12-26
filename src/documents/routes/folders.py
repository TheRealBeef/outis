"""Library folder routes.

Owner-scoped (foreign = 404). Register before document router.
"""
from __future__ import annotations

from core.off_loop import off_loop
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func

from core.database import Document, DocumentFolder, ResearchProject, SessionLocal, utcnow_naive
from src.documents.routes.helpers import _owner_session_filter
from src.documents import folder_contract as fc
from src.constants import DOCUMENT_FOLDER_MAX_DEPTH, DOCUMENT_FOLDER_NAME_MAX_CHARS, LIBRARY_AREAS
from core.request_body import json_object


def _iso(dt) -> Optional[str]:
    from core.database import utc_iso
    return utc_iso(dt, z=True)


def _folder_out(f: DocumentFolder, doc_count: int) -> Dict[str, Any]:
    return {"id": f.id, "parent_id": f.parent_id, "name": f.name, "area": f.area,
            "sort_order": int(f.sort_order or 0), "pinned": bool(f.pinned), "archived": bool(f.archived),
            "doc_count": int(doc_count or 0), "created_at": _iso(f.created_at), "updated_at": _iso(f.updated_at)}


def _clean_name(raw: Any) -> str:
    name = " ".join(str(raw or "").split())[:DOCUMENT_FOLDER_NAME_MAX_CHARS]
    if not name:
        raise HTTPException(400, "Folder name is required")
    return name


def _owned(db, user: str, folder_id: str) -> DocumentFolder:
    row = (db.query(DocumentFolder)
           .filter(DocumentFolder.id == folder_id, DocumentFolder.owner == (user or "")).first())
    if row is None:
        raise HTTPException(404, "Folder not found")
    return row


def _is_project_folder(db, folder_id: str) -> bool:
    return db.query(ResearchProject.id).filter(ResearchProject.folder_id == folder_id).first() is not None


def _depth(db, folder: Optional[DocumentFolder]) -> int:
    depth = 0
    seen = set()
    while folder is not None and folder.id not in seen:
        seen.add(folder.id)
        depth += 1
        folder = db.query(DocumentFolder).filter(DocumentFolder.id == folder.parent_id).first() if folder.parent_id else None
    return depth


def _subtree(db, user: str, root_id: str) -> List[str]:
    rows = db.query(DocumentFolder.id, DocumentFolder.parent_id).filter(DocumentFolder.owner == (user or "")).all()
    children: Dict[str, List[str]] = {}
    for fid, parent in rows:
        children.setdefault(parent, []).append(fid)
    out, stack = [], [root_id]
    while stack:
        fid = stack.pop()
        if fid in out:
            continue
        out.append(fid)
        stack.extend(children.get(fid, []))
    return out


def setup_folder_routes() -> APIRouter:
    from core.deps import require_privilege

    router = APIRouter()

    @router.get(fc.FOLDERS)
    @off_loop
    async def list_folders(request: Request, area: Optional[str] = None) -> Dict[str, Any]:
        user = require_privilege(request, "can_use_documents")
        with SessionLocal() as db:
            q = db.query(DocumentFolder).filter(DocumentFolder.owner == (user or ""))
            if area:
                if area not in LIBRARY_AREAS:
                    raise HTTPException(400, "Unknown area")
                q = q.filter(DocumentFolder.area == area)
            rows = q.order_by(DocumentFolder.sort_order.asc(), DocumentFolder.name.asc()).all()
            counts: Dict[str, int] = {}
            if rows:
                cq = (db.query(Document.folder_id, func.count(Document.id))
                      .filter(Document.folder_id.in_([f.id for f in rows]),
                              Document.is_active == True))  # noqa: E712
                counts = dict(_owner_session_filter(cq, user).group_by(Document.folder_id).all())
            return {"folders": [_folder_out(f, counts.get(f.id, 0)) for f in rows]}

    @router.post(fc.FOLDERS)
    async def create_folder(request: Request) -> Dict[str, Any]:
        user = require_privilege(request, "can_use_documents")
        body = await json_object(request)
        name = _clean_name(body.get("name"))
        area = body.get("area") or "library"
        if area not in LIBRARY_AREAS:
            raise HTTPException(400, "Unknown area")
        with SessionLocal() as db:
            parent = None
            if body.get("parent_id"):
                parent = _owned(db, user, str(body["parent_id"]))
                if parent.area != area:
                    raise HTTPException(400, "Parent folder is in another area")
                if _is_project_folder(db, parent.id):
                    raise HTTPException(400, "A research folder can't hold folders")
                if _depth(db, parent) >= DOCUMENT_FOLDER_MAX_DEPTH:
                    raise HTTPException(400, "Folders are nested too deep")
            folder = DocumentFolder(id=f"fld-{uuid.uuid4().hex[:16]}", owner=user or "",
                                    parent_id=parent.id if parent else None, name=name, area=area)
            db.add(folder)
            db.commit()
            return _folder_out(folder, 0)

    @router.patch(fc.FOLDER)
    async def patch_folder(request: Request, folder_id: str) -> Dict[str, Any]:
        user = require_privilege(request, "can_use_documents")
        body = await json_object(request)
        with SessionLocal() as db:
            folder = _owned(db, user, folder_id)
            project_folder = _is_project_folder(db, folder.id)
            if project_folder and ("name" in body or "parent_id" in body):
                raise HTTPException(400, "Rename or move research from its page in Research")
            if "name" in body:
                folder.name = _clean_name(body.get("name"))
            if "parent_id" in body:
                new_parent = body.get("parent_id")
                if new_parent:
                    parent = _owned(db, user, str(new_parent))
                    if parent.area != folder.area:
                        raise HTTPException(400, "Parent folder is in another area")
                    if parent.id in _subtree(db, user, folder.id):
                        raise HTTPException(400, "A folder can't move into itself")
                    if _is_project_folder(db, parent.id):
                        raise HTTPException(400, "A research folder can't hold folders")
                    if _depth(db, parent) >= DOCUMENT_FOLDER_MAX_DEPTH:
                        raise HTTPException(400, "Folders are nested too deep")
                    folder.parent_id = parent.id
                else:
                    folder.parent_id = None
            if "sort_order" in body:
                try:
                    folder.sort_order = int(body["sort_order"])
                except (TypeError, ValueError) as exc:
                    raise HTTPException(400, "sort_order must be a number") from exc
            if "pinned" in body:
                folder.pinned = bool(body["pinned"])
            folder.updated_at = utcnow_naive()
            db.commit()
            n = (_owner_session_filter(db.query(func.count(Document.id))
                                       .filter(Document.folder_id == folder.id,
                                               Document.is_active == True), user)  # noqa: E712
                 .scalar())
            return _folder_out(folder, n)

    @router.delete(fc.FOLDER)
    @off_loop
    async def delete_folder(request: Request, folder_id: str) -> Dict[str, Any]:
        user = require_privilege(request, "can_use_documents")
        with SessionLocal() as db:
            folder = _owned(db, user, folder_id)
            ids = _subtree(db, user, folder.id)
            if db.query(ResearchProject.id).filter(ResearchProject.folder_id.in_(ids)).first():
                raise HTTPException(400, "Delete research from its page in Research")
            docs = _owner_session_filter(
                db.query(Document).filter(Document.folder_id.in_(ids), Document.is_active == True),  # noqa: E712
                user).all()
            for doc in docs:
                doc.is_active = False
                doc.folder_id = None
            db.flush()
            # children first: parent FK never dangles
            for fid in reversed(ids):
                db.query(DocumentFolder).filter(DocumentFolder.id == fid).delete(synchronize_session=False)
            db.commit()
            return {"ok": True, "trashed_docs": len(docs)}

    @router.post(fc.FOLDER_MOVE_DOCS)
    async def move_docs(request: Request) -> Dict[str, Any]:
        user = require_privilege(request, "can_use_documents")
        body = await json_object(request)
        doc_ids = body.get("doc_ids")
        if not isinstance(doc_ids, list) or not doc_ids or len(doc_ids) > 500:
            raise HTTPException(400, "doc_ids must be a list of 1-500 ids")
        doc_ids = [str(d) for d in doc_ids]
        with SessionLocal() as db:
            target = None
            if body.get("folder_id"):
                target = _owned(db, user, str(body["folder_id"]))
                if target.area != "library":
                    raise HTTPException(400, "Research folders hold only their research's documents")
            docs = _owner_session_filter(
                db.query(Document).filter(Document.id.in_(doc_ids), Document.is_active == True),  # noqa: E712
                user).all()
            if len(docs) != len(set(doc_ids)):
                raise HTTPException(404, "Document not found")
            if any(d.area == "research" for d in docs):
                raise HTTPException(400, "Research documents stay in their research; edit the report in the wiki "
                                         "instead (Research/<Title>/Report.md)")
            for doc in docs:
                doc.folder_id = target.id if target else None
            db.commit()
            return {"ok": True, "moved": len(docs), "folder_id": target.id if target else None}

    return router
