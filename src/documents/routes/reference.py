"""Reference shelf routes (src/documents/reference.py).

POST /api/documents/reference: a PDF (``file``) or an owned upload (``upload_id``) kept as a reference
document + card in the background; GET .../jobs/{job} reads one (the web follows status pings); POST .../rebuild redoes a card's page map;
GET /api/document/{id}/wiki-links lists the wiki pages linking a document (backlinks, delete warning).
"""
from __future__ import annotations

from core.off_loop import off_loop
from typing import Any, Dict, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from src import constants as C
from core.request_body import json_object


def _bool(value: Any, default: bool = True) -> bool:
    if value in (None, ""):
        return default
    return str(value).strip().lower() not in ("0", "false", "no", "off")


def setup_reference_routes(upload_handler=None) -> APIRouter:
    router = APIRouter(tags=["documents"])

    def _user(request: Request) -> Optional[str]:
        from core.deps import require_privilege
        return require_privilege(request, "can_use_documents") or None

    def _job_args(user, upload_id: str, *, title: str, kind: str, folder: str, card: bool,
                  version_source: Optional[str] = None, session_id: Optional[str] = None) -> Dict[str, Any]:
        from src.documents import reference
        if kind and kind not in C.REFERENCE_KINDS:
            raise HTTPException(400, f"kind is one of {', '.join(C.REFERENCE_KINDS)}")
        if card:
            try:
                reference._card_folder(folder)
            except reference.ReferenceError as exc:
                raise HTTPException(exc.status, str(exc))

        async def work(job, progress):
            return await reference.add(user, upload_id, title=title, kind=kind, folder=folder, card=card,
                                       session_id=session_id, version_source=version_source, job=job,
                                       progress=progress)
        return {"job": reference.start(user, work, title=title or "Reference")}

    @router.get("/api/documents/reference/options")
    async def reference_options(request: Request) -> Dict[str, Any]:
        _user(request)
        return {"kinds": list(C.REFERENCE_KINDS), "card_folder": C.REFERENCE_CARD_FOLDER,
                "folder": C.REFERENCE_FOLDER, "max_bytes": C.REFERENCE_MAX_BYTES}

    @router.post("/api/documents/reference")
    async def add_reference(request: Request, file: Optional[UploadFile] = File(None),
                            upload_id: str = Form(""), title: str = Form(""), kind: str = Form(""),
                            folder: str = Form(""), card: str = Form("true")) -> Dict[str, Any]:
        """Keep a PDF as reference: ``file`` (new upload) or ``upload_id`` (chat attachment)."""
        user = _user(request)
        if upload_handler is None:
            raise HTTPException(500, "Upload handler not configured")
        if file is not None and file.filename:
            client_ip = request.client.host if request.client else "unknown"
            meta = upload_handler.save_upload(file, client_ip, owner=user)
            upload_id = meta["id"]
        elif not upload_id:
            raise HTTPException(400, "Send a PDF file or an upload_id.")
        elif not upload_handler.resolve_upload(upload_id, owner=user, allow_admin=False):
            raise HTTPException(404, "That upload is not yours or is gone.")
        return _job_args(user, upload_id, title=title, kind=kind.strip().lower(), folder=folder,
                         card=_bool(card))

    @router.post("/api/workspace/files/to-reference")
    async def workspace_to_reference(request: Request) -> Dict[str, Any]:
        """Workspace window: keep one workspace PDF as reference (same rules as the other file routes)."""
        from src.documents import reference
        from src.workspace import routes as wr
        owner = wr._files_owner(request)
        _user(request)
        data = await json_object(request, required=False)
        r = await wr._root(request, owner, data.get("session_id"), data.get("root"))
        try:
            out = await wr._call(reference.workspace_upload, owner, r, data.get("path"))
        except reference.ReferenceError as exc:
            raise HTTPException(exc.status, str(exc))
        return _job_args(out["owner"], out["upload_id"], title=str(data.get("title") or ""),
                         kind=str(data.get("kind") or "").strip().lower(), folder=str(data.get("folder") or ""),
                         card=data.get("card") is not False, version_source=out["source"])

    @router.get("/api/documents/reference/jobs/{job}")
    async def reference_job(request: Request, job: str) -> Dict[str, Any]:
        from src.documents import reference
        user = _user(request)
        got = reference.job_status(user, job)
        if got is None:
            raise HTTPException(404, "No such reference job (finished jobs are kept for an hour).")
        return got

    @router.post("/api/documents/reference/rebuild")
    async def reference_rebuild(request: Request) -> Dict[str, Any]:
        from src.documents import reference
        user = _user(request)
        data = await json_object(request, required=False)
        path = str((data or {}).get("path") or "").strip()
        if not path:
            raise HTTPException(400, "path = the reference card")

        async def work(job, progress):
            return {"job": job, "card": await reference.rebuild_map(user, path, job=job, progress=progress)}
        return {"job": reference.start(user, work, title=path.rsplit("/", 1)[-1], base=C.REFERENCE_STATUS_LABELS["rebuild"])}

    @router.get("/api/document/{doc_id}/wiki-links")
    @off_loop
    async def document_wiki_links(request: Request, doc_id: str) -> Dict[str, Any]:
        from core.database import Document, SessionLocal
        from src.documents import reference
        from src.documents.routes.helpers import _verify_doc_owner
        from src.vault import doc_links
        user = _user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            pages = reference.page_count(doc.current_content or "")
        return {"items": doc_links.linked_from(user, doc_id), "card": reference.find_card(user, doc_id),
                "pages": pages}

    return router
