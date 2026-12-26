"""Living documents CRUD with version history."""

from core.off_loop import off_loop
import uuid
import logging
import os
import json
import re
import asyncio
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request, UploadFile, File, Form
from core.error_shape import server_error
from fastapi.responses import HTMLResponse, Response

from sqlalchemy import case, false, func, or_
from core.database import SessionLocal, Document, DocumentVersion, contains
from core.database import Session as DbSession
from core.deps import get_current_user, _auth_disabled
from src.constants import LIST_KIT_MATCH_MAX, MAIL_ATTACHMENTS_DIR
from src import constants as C
from core.upload_refs import reserve_upload_references
from src.documents import item_tags as _item_tags
import src.documents.actions  # noqa: F401
from core.request_body import json_object
from src.settings.read import setting

logger = logging.getLogger(__name__)

_DOCS_HREF = "#open=library&tab=documents"


_PDF_HEAD_RE = re.compile(r'^(\s*<!--[^>]+-->\s*\n+#[^\n]*\n)', re.MULTILINE)
_PDF_ORIGINAL_TEXT_RE = re.compile(r'^##\s+Original (?:form )?text\s*$', re.MULTILINE | re.IGNORECASE)
_PDF_NO_TEXT_MARKER = "<!-- pdf_text none -->"


def _utc_iso(dt):
    """Stored naive UTC -> ISO with zone (browser reads naive as local)."""
    if dt is None:
        return None
    return dt.isoformat() + "Z" if dt.tzinfo is None else dt.isoformat()

def _pdf_doc_is_form(content: str) -> bool:
    return bool(re.match(r'\s*<!--\s*pdf_form_source\b', content or ""))


def _pdf_doc_body(content: str) -> tuple[str, str]:
    """Split a PDF wrapper doc into (head = marker + title, body)."""
    content = content or ""
    m = _PDF_HEAD_RE.match(content)
    if not m:
        return content, ""
    return m.group(1), content[m.end():]


def _pdf_doc_needs_text(content: str) -> bool:
    """True when PDF doc has no extracted text yet."""
    if _PDF_ORIGINAL_TEXT_RE.search(content or ""):
        return False
    if _PDF_NO_TEXT_MARKER in (content or ""):
        return False
    if _pdf_doc_is_form(content):
        return True
    _head, body = _pdf_doc_body(content)
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped or "<!--" in stripped:
            continue
        return False
    return True


def _merge_extracted_pdf_text(content: str, body_text: str, title: str) -> str:
    """Add extracted text; keep field, annotation, signature lines."""
    text = (body_text or "").strip()
    if not text:
        return content
    if _pdf_doc_is_form(content):
        return content.rstrip("\n") + "\n\n---\n\n## Original form text\n\n" + text + "\n"
    head, body = _pdf_doc_body(content)
    if not head.strip():
        head = (content.splitlines()[0] if content else "") + "\n\n# " + (title or "PDF") + "\n"
        body = "\n".join(content.splitlines()[1:])
    kept = body.strip("\n")
    merged = head.rstrip("\n") + "\n\n" + text + "\n"
    if kept:
        merged += "\n" + kept + "\n"
    return merged

def _refuse_binary_document(title: Optional[str], content: Optional[str]) -> None:
    """415 for binary payloads."""
    from src.constants import DOC_BINARY_IMPORT_EXTS
    name = (title or "").strip().lower()
    if name and any(name.endswith(ext) for ext in DOC_BINARY_IMPORT_EXTS):
        raise HTTPException(415, "This is a binary file format; it can't be imported as a text document")
    sample = (content or "")[:8192]
    if not sample:
        return
    if "\x00" in sample:
        raise HTTPException(415, "The content looks like a binary file, not text")
    control = sum(1 for ch in sample if ord(ch) < 32 and ch not in "\t\n\r\f\v")
    if control > len(sample) * 0.10:
        raise HTTPException(415, "The content looks like a binary file, not text")


def _get_session_or_404(db, session_id: str, user: Optional[str]):
    session = db.query(DbSession).filter(DbSession.id == session_id).first()
    if not session:
        raise HTTPException(404, "Session not found")
    if user and session.owner != user:
        raise HTTPException(404, "Session not found")
    return session


def _aggregate_language_facets(lang_rows):
    """Per-display-language doc counts; NULL and "text" share bucket."""
    out = {}
    for lang, cnt in lang_rows:
        key = lang or "text"
        out[key] = out.get(key, 0) + cnt
    return out


def _library_language_for_document(doc: Document) -> str:
    """Display language for library; PDF markdown wrappers show as PDF."""
    from src.documents.pdf_form_doc import find_source_upload_id

    if find_source_upload_id(doc.current_content or ""):
        return "pdf"
    return doc.language or "text"


def _email_source_key(content: str) -> tuple[str, str]:
    """Source email identity embedded in email draft doc."""
    import re

    text = content or ""
    uid_m = re.search(r"(?im)^X-Source-UID:\s*(.+?)\s*$", text)
    folder_m = re.search(r"(?im)^X-Source-Folder:\s*(.+?)\s*$", text)
    uid = (uid_m.group(1).strip() if uid_m else "")
    folder = (folder_m.group(1).strip() if folder_m else "INBOX")
    return uid, folder


from src.documents.routes.helpers import (
    DocumentCreate, DocumentUpdate, DocumentPatch, _doc_to_dict, _version_to_dict, _verify_doc_owner,
    _owner_session_filter, _refuse_read_only, _is_read_only, _slug, _resolve_user_upload_path,
    _assert_pdf_marker_upload_owned, _derive_title, _PDF_RENDER_SCALE,
)
from src.documents.extras import content_revision, revision_matches


def _version_changes(old_text, new_text, limit: int = 2, width: int = 60) -> Dict[str, Any]:
    """Line changes between two versions (positional diff)."""
    old_lines = (old_text or "").split("\n")
    new_lines = (new_text or "").split("\n")
    added, removed = [], []
    for i in range(max(len(old_lines), len(new_lines))):
        ol = old_lines[i] if i < len(old_lines) else None
        nl = new_lines[i] if i < len(new_lines) else None
        if ol == nl:
            continue
        if ol is not None:
            removed.append(ol.strip())
        if nl is not None:
            added.append(nl.strip())
    return {
        "removed": [l[:width] for l in removed if l][:limit],
        "added": [l[:width] for l in added if l][:limit],
        "total": len(added) + len(removed),
    }

def setup_document_routes(session_manager, upload_handler=None) -> APIRouter:
    from src.documents import seen_list as _documents_seen  # noqa: F401
    router = APIRouter(tags=["documents"])

    def _reserve_document_uploads(user: Optional[str], content: str) -> None:
        missing_id = reserve_upload_references(upload_handler, user, content)
        if missing_id:
            raise HTTPException(
                409,
                f"Referenced upload is no longer available: {missing_id}",
            )

    def _locate_current_user_upload(request: Request, upload_id: str, user: Optional[str]):
        if upload_handler is None:
            return None
        auth_manager = getattr(getattr(request.app, "state", None), "auth_manager", None)
        return _resolve_user_upload_path(upload_handler, upload_id, user, auth_manager)

    def _load_pdf_viewer_fitz():
        from src.documents.pdf_runtime import load_pymupdf_for_pdf_viewer

        try:
            return load_pymupdf_for_pdf_viewer()
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc

    # ── POST /api/document ────────────────────────────────────────────────────
    @router.post("/api/document")
    @off_loop
    async def create_document(request: Request, req: DocumentCreate) -> Dict[str, Any]:
        from core.deps import require_privilege
        user = require_privilege(request, "can_use_documents")
        # Refuse binary files imported as text.
        _refuse_binary_document(req.title, req.content)
        with SessionLocal() as db:
            try:
                session = None
                if req.session_id:
                    session = _get_session_or_404(db, req.session_id, user)

                language = req.language
                if not language:
                    from src.tools.impl.document_tools import (
                        _looks_like_email_document, _sniff_doc_language, _coerce_email_document_content,
                    )
                    language = _sniff_doc_language(req.content)
                else:
                    from src.tools.impl.document_tools import (
                        _looks_like_email_document, _coerce_email_document_content,
                    )
                if _looks_like_email_document(req.content, req.title):
                    language = "email"

                _reserve_document_uploads(user, req.content)
                _assert_pdf_marker_upload_owned(request, req.content, user, upload_handler)

                if language == "email" and req.session_id:
                    source_uid, source_folder = _email_source_key(req.content)
                    if source_uid:
                        candidates = (
                            db.query(Document)
                            .filter(Document.session_id == req.session_id)
                            .filter(Document.is_active == True)
                            .filter(Document.language == "email")
                            .order_by(Document.updated_at.desc())
                            .limit(25)
                            .all()
                        )
                        for existing in candidates:
                            old_uid, old_folder = _email_source_key(existing.current_content or "")
                            if old_uid != source_uid or old_folder != source_folder:
                                continue
                            merged = _coerce_email_document_content(existing.current_content or "", req.content)
                            if existing.current_content != merged:
                                new_ver = (existing.version_count or 1) + 1
                                existing.current_content = merged
                                existing.title = req.title or existing.title
                                existing.version_count = new_ver
                                db.add(DocumentVersion(
                                    id=str(uuid.uuid4()),
                                    document_id=existing.id,
                                    version_number=new_ver,
                                    content=merged,
                                    summary="Updated existing email draft",
                                    source="email",
                                ))
                                db.commit()
                                db.refresh(existing)
                            return _doc_to_dict(existing)

                source = "upload" if req.imported else "user"
                if req.imported and req.upload_id:
                    from src.documents.wiki import upload_version_source
                    source = upload_version_source(user or (session.owner if session else None), req.upload_id)
                if req.copy_of:
                    from src.documents import wiki as document_wiki
                    original = db.query(Document).filter(Document.id == req.copy_of).first()
                    if not original:
                        raise HTTPException(404, "Document to copy not found")
                    _verify_doc_owner(db, original, user)
                    copied = document_wiki.copy_version_source(document_wiki.doc_trust(db, original))
                    if source == "user":
                        source = copied

                doc_id = str(uuid.uuid4())
                ver_id = str(uuid.uuid4())

                doc = Document(
                    id=doc_id,
                    session_id=req.session_id,
                    title=req.title,
                    language=language,
                    current_content=req.content,
                    version_count=1,
                    is_active=True,
                    owner=user or (session.owner if session else None),
                )
                ver = DocumentVersion(
                    id=ver_id,
                    document_id=doc_id,
                    version_number=1,
                    content=req.content,
                    summary="Imported" if req.imported else "Initial version",
                    source=source,
                )
                db.add(doc)
                db.add(ver)
                db.commit()
                db.refresh(doc)
                try:
                    from src.automations.event_bus import fire_event
                    fire_event("document_created", doc.owner,
                               data={"document_id": doc_id, "title": str(doc.title or "")[:200]})
                except Exception:
                    logger.debug("document_created event dispatch failed", exc_info=True)
                return _doc_to_dict(doc)
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                logger.error(f"Failed to create document: {e}")
                raise server_error("Failed to create document", e) from e

    # ── POST /api/documents/import-pdf ────────────────────────────────────────
    @router.post("/api/documents/import-pdf")
    async def import_pdf(
        request: Request,
        file: UploadFile = File(...),
        session_id: Optional[str] = Form(None),
    ) -> Dict[str, Any]:
        """Upload PDF; form-backed doc if AcroForm, else plain PDF doc."""
        from src.documents.pdf_forms import has_form_fields, extract_fields
        from src.documents.pdf_form_doc import (
            save_field_schema, create_form_markdown_document, create_plain_pdf_document,
        )
        from src.documents.processor import _process_pdf, strip_pdf_content_marker
        import os

        from core.deps import require_privilege
        user = require_privilege(request, "can_use_documents")

        if session_id:
            with SessionLocal() as db:
                _get_session_or_404(db, session_id, user)

        if upload_handler is None:
            raise HTTPException(500, "Upload handler not configured")

        client_ip = request.client.host if request.client else "unknown"
        try:
            meta = upload_handler.save_upload(file, client_ip, owner=user)
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"PDF import save_upload failed: {e}")
            raise server_error("Upload failed", e) from e

        upload_id = meta["id"]
        pdf_path = _locate_current_user_upload(request, upload_id, user)
        if not pdf_path:
            raise HTTPException(500, "Saved PDF could not be located")

        title = os.path.splitext(meta.get("original_name") or meta.get("name") or upload_id)[0]
        try:
            body_text = strip_pdf_content_marker(
                await asyncio.to_thread(_process_pdf, pdf_path, owner=user))
        except Exception:
            body_text = None

        is_form = False
        try:
            is_form = has_form_fields(pdf_path)
        except Exception as e:
            logger.warning(f"has_form_fields failed for {pdf_path}: {e}")

        if is_form:
            fields = extract_fields(pdf_path)
            save_field_schema(pdf_path, fields)
            doc_id = create_form_markdown_document(
                session_id=session_id,
                fields=fields,
                upload_id=upload_id,
                title=title,
                intro_text=body_text,
            )
        else:
            doc_id = create_plain_pdf_document(
                session_id=session_id,
                upload_id=upload_id,
                title=title,
                body_text=body_text,
            )

        if not doc_id:
            raise HTTPException(500, "Failed to create document for PDF")

        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(500, "Created document not found")
            if not doc.owner and user:
                doc.owner = user
                db.commit()
                db.refresh(doc)
            return _doc_to_dict(doc)

    # ── POST /api/documents/import-docx ───────────────────────────────────────
    @router.post("/api/documents/import-docx")
    async def import_docx(
        request: Request,
        file: UploadFile = File(...),
        session_id: Optional[str] = Form(None),
        mode: Optional[str] = Form(None),
    ) -> Dict[str, Any]:
        """Import Word doc, keeping original DOCX upload."""
        from core.deps import require_privilege
        from src.documents.office_convert import status_job

        user = require_privilege(request, "can_use_documents")
        with status_job(user, os.path.basename(file.filename or "document"), href=_DOCS_HREF):
            return await _import_docx(request, file, session_id, mode)

    async def _import_docx(request: Request, file: UploadFile, session_id: Optional[str],
                           mode: Optional[str]) -> Dict[str, Any]:
        from core.deps import require_privilege
        from src.documents.markitdown_runtime import convert_to_markdown
        from src.documents.office_doc import create_office_document

        user = require_privilege(request, "can_use_documents")
        if session_id:
            with SessionLocal() as db:
                _get_session_or_404(db, session_id, user)
        if upload_handler is None:
            raise HTTPException(500, "Upload handler not configured")

        if isinstance(mode, str) and mode.lower() == "rich":
            max_size = getattr(upload_handler, "max_upload_size", 0)
            max_size = max_size if isinstance(max_size, int) and max_size > 0 else 0
            raw = await file.read((max_size + 1) if max_size else -1)
            await file.seek(0)
            if max_size and len(raw) > max_size:
                raise HTTPException(413, "File is too large")
            rich_html = ""
            try:
                import io
                import mammoth
                from src.documents.extras import sanitize_for_pdf
                result = await asyncio.to_thread(mammoth.convert_to_html, io.BytesIO(raw))
                rich_html = (await asyncio.to_thread(sanitize_for_pdf, result.value or "")).strip()
            except ImportError:
                logger.info("Mammoth not installed; importing DOCX with its original preview")
            except Exception as exc:
                logger.warning("DOCX rich-text import failed: %s", exc)
            if rich_html:
                title = os.path.splitext(os.path.basename(file.filename or "") or "document")[0][:200] or "document"
                created = await create_document(request, DocumentCreate(
                    session_id=session_id, title=title, language="richtext", content=rich_html, imported=True,
                ))
                return {**created, "imported_as": "richtext"}

        client_ip = request.client.host if request.client else "unknown"
        try:
            meta = upload_handler.save_upload(file, client_ip, owner=user)
        except HTTPException:
            raise
        except Exception as exc:
            logger.error("DOCX import save_upload failed: %s", exc)
            raise server_error("Upload failed", exc) from exc

        upload_id = meta["id"]
        path = _locate_current_user_upload(request, upload_id, user)
        if not path:
            raise HTTPException(500, "Saved DOCX could not be located")

        try:
            extracted = await asyncio.to_thread(convert_to_markdown, path) or ""
        except Exception as exc:
            logger.warning("DOCX text extraction failed for %s: %s", path, exc)
            extracted = ""
        if not extracted.strip():
            raise HTTPException(422, "Could not extract readable text from this DOCX")

        title = os.path.splitext(meta.get("original_name") or meta.get("name") or upload_id)[0]
        content = f'<!-- docx_source upload_id="{upload_id}" -->\n{extracted}'
        doc_id = create_office_document(
            session_id=session_id,
            upload_id=upload_id,
            title=title,
            body_text=content,
            language="docx",
            owner=user,
        )
        if not doc_id:
            raise HTTPException(500, "Failed to create DOCX document")

        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(500, "Created DOCX document not found")
            if not doc.owner and user:
                doc.owner = user
                db.commit()
                db.refresh(doc)
            return _doc_to_dict(doc)

    # ── POST /api/documents/import-office ─────────────────────────────────────
    @router.post("/api/documents/import-office")
    async def import_office(
        request: Request,
        file: UploadFile = File(...),
        session_id: Optional[str] = Form(None),
        mode: Optional[str] = Form(None),
    ) -> Dict[str, Any]:
        import io
        from starlette.datastructures import Headers
        from core.deps import require_privilege
        from src.constants import DOC_OFFICE_IMPORT_EXTS
        from src.documents import office_convert

        user = require_privilege(request, "can_use_documents")
        name = os.path.basename(file.filename or "document")
        stem, ext = os.path.splitext(name)
        ext = ext.lower()
        if ext not in DOC_OFFICE_IMPORT_EXTS:
            raise HTTPException(415, f"{ext or 'This file type'} is not an office document this route converts")
        if not office_convert.find_soffice():
            raise HTTPException(503, f"Importing {ext} files needs LibreOffice (soffice) on the app host; save it as .docx first")
        limit = getattr(upload_handler, "max_upload_size", None) or 50 * 1024 * 1024
        data = await file.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, "File is too large to import")

        with office_convert.status_job(user, name, href=_DOCS_HREF):
            try:
                docx_bytes = await office_convert.convert_bytes(data, ext, "docx", stem=stem)
            except office_convert.OfficeConvertError as exc:
                raise HTTPException(exc.status, str(exc)) from exc
            converted = UploadFile(
                file=io.BytesIO(docx_bytes),
                filename=f"{stem or 'document'}.docx",
                size=len(docx_bytes),
                headers=Headers({"content-type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),
            )
            return await _import_docx(request, converted, session_id, mode if isinstance(mode, str) else None)

    # ── POST /api/documents/import-convert ────────────────────────────────────
    @router.post("/api/documents/import-convert")
    async def import_convert(
        request: Request,
        file: UploadFile = File(...),
        session_id: Optional[str] = Form(None),
    ) -> Dict[str, Any]:
        import tempfile
        from src.constants import (
            DOC_CONVERT_IMPORT_EXTS, DOC_CONVERT_IMPORT_MAX_BYTES, DOC_CONVERT_IMPORT_MAX_CHARS,
        )
        from src.documents.extras import sanitize_for_pdf
        from core.deps import require_privilege
        from src.documents.markitdown_runtime import MARKITDOWN_MISSING, convert_to_markdown, load_markitdown

        user = require_privilege(request, "can_use_documents")
        name = os.path.basename(file.filename or "document")
        stem, ext = os.path.splitext(name)
        ext = ext.lower()
        if ext not in DOC_CONVERT_IMPORT_EXTS:
            raise HTTPException(415, f"{ext or 'This file type'} is not imported by this route")
        limit = getattr(upload_handler, "max_upload_size", None) or DOC_CONVERT_IMPORT_MAX_BYTES
        limit = min(int(limit), DOC_CONVERT_IMPORT_MAX_BYTES)
        data = await file.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, "File is too large to import")
        title = (stem or "document")[:200]

        from src.documents.office_convert import status_job
        with status_job(user, name, href=_DOCS_HREF):
            if ext in (".html", ".htm"):
                html = data.decode("utf-8", errors="replace")
                from src.trust.scan import mark_css_hidden
                html, hidden_count = mark_css_hidden(html)
                clean = (await asyncio.to_thread(sanitize_for_pdf, html)).strip()
                if not clean:
                    raise HTTPException(422, "This page has no readable content to import")
                if len(clean) > DOC_CONVERT_IMPORT_MAX_CHARS:
                    raise HTTPException(413, "The page is too large to import")
                created = await create_document(request, DocumentCreate(
                    session_id=session_id, title=title, language="richtext", content=clean, imported=True,
                ))
                return {**created, "imported_as": "richtext", "source_hidden": hidden_count}

            try:
                load_markitdown()
            except RuntimeError as exc:
                raise HTTPException(503, f"Importing {ext} files needs markitdown. {MARKITDOWN_MISSING}") from exc

            def _convert() -> Optional[str]:
                with tempfile.TemporaryDirectory(prefix="outis-import-") as tmp:
                    path = os.path.join(tmp, f"import{ext}")
                    with open(path, "wb") as fh:
                        fh.write(data)
                    return convert_to_markdown(path)

            text = (await asyncio.to_thread(_convert) or "").strip()
            if not text:
                raise HTTPException(422, f"Could not extract readable text from this {ext} file")
            if len(text) > DOC_CONVERT_IMPORT_MAX_CHARS:
                raise HTTPException(413, "The converted text is too large to import")
            created = await create_document(request, DocumentCreate(
                session_id=session_id, title=title, language="markdown", content=text, imported=True,
            ))
            return {**created, "imported_as": "markdown"}

    @router.post("/api/document/{doc_id}/to-wiki")
    async def document_to_wiki(doc_id: str, request: Request, mode: str = "update") -> Dict[str, Any]:
        from src.documents import wiki as document_wiki
        from core.deps import require_privilege

        user = require_privilege(request, "can_use_documents")
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            src = document_wiki.snapshot(db, doc)
            owner = user or doc.owner
        try:
            return await asyncio.to_thread(document_wiki.send, src, owner, mode=mode)
        except document_wiki.SendError as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    @router.get("/api/document/{doc_id}/wiki-page")
    async def document_wiki_page(doc_id: str, request: Request) -> Dict[str, Any]:
        from src.documents import wiki as document_wiki
        from core.deps import require_privilege

        user = require_privilege(request, "can_use_documents")
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            owner = user or doc.owner
        return {"page": await asyncio.to_thread(document_wiki.find_page, owner, doc_id)}

    @router.get("/api/document/{doc_id}/render-docx")
    async def render_docx(doc_id: str, request: Request) -> Dict[str, Any]:
        """Sanitized-by-client DOCX-to-HTML preview fragment."""
        from core.deps import require_privilege

        user = require_privilege(request, "can_use_documents")
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            match = re.search(r'<!--\s*docx_source\s+upload_id="([^"]+)"\s*-->', doc.current_content or "")
            if not match:
                raise HTTPException(400, "Document has no DOCX source")
            path = _locate_current_user_upload(request, match.group(1), user)
            if not path:
                raise HTTPException(404, "Original DOCX upload is no longer available")
            try:
                import mammoth
                result = await asyncio.to_thread(mammoth.convert_to_html, str(path))
            except ImportError as exc:
                raise HTTPException(503, "DOCX preview needs the Mammoth document dependency") from exc
            except Exception as exc:
                logger.warning("DOCX preview failed for %s: %s", doc_id, exc)
                raise HTTPException(422, "Could not render this DOCX preview") from exc
            return {"html": result.value or "", "messages": [str(m) for m in (result.messages or [])]}

    @router.get("/api/document/{doc_id}/convert-original/{target}")
    async def convert_original_document(doc_id: str, target: str, request: Request):
        """Convert preserved DOCX/PDF upload with LibreOffice."""
        from pathlib import Path
        from fastapi.responses import Response
        from core.deps import require_privilege
        from src.documents.pdf_form_doc import find_source_upload_id

        if target not in {"pdf", "docx"}:
            raise HTTPException(400, "Unsupported conversion target")

        user = require_privilege(request, "can_use_documents")
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            content = doc.current_content or ""
            match = re.search(
                r'<!--\s*(?:docx|pdf(?:_form)?)_source\s+upload_id="([^"\s]+)"\s*-->',
                content,
                re.IGNORECASE,
            )
            upload_id = find_source_upload_id(content) or (match.group(1) if match else None)
            if not upload_id:
                raise HTTPException(400, "This document has no preserved original file")

        source = _locate_current_user_upload(request, upload_id, user)
        if not source:
            raise HTTPException(404, "Original upload not found")
        source = Path(source)
        source_ext = source.suffix.lower()
        media_for = {
            "pdf": "application/pdf",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        }
        if source_ext == f".{target}":
            payload = await asyncio.to_thread(source.read_bytes)
            return Response(
                content=payload,
                media_type=media_for[target],
                headers={"Content-Disposition": f'attachment; filename="{source.stem}.{target}"'},
            )
        if target == "pdf" and source_ext != ".docx":
            raise HTTPException(400, "Only DOCX documents can be converted to PDF")
        if target == "docx" and source_ext != ".pdf":
            raise HTTPException(400, "Only PDF documents can be converted to DOCX")

        from src.documents import office_convert
        if not office_convert.find_soffice():
            raise HTTPException(503, "Direct conversion requires LibreOffice/soffice on the app host")
        # Force Writer import (Draw can't write DOCX)
        infilter = "writer_pdf_import" if source_ext == ".pdf" else None
        data = await asyncio.to_thread(source.read_bytes)
        with office_convert.status_job(user, f"{source.stem}.{target}", rid=f"convert-{doc_id}",
                                       href=f"#document-{doc_id}"):
            try:
                payload = await office_convert.convert_bytes(
                    data, source_ext, target, stem=source.stem, infilter=infilter)
            except office_convert.OfficeConvertError as exc:
                status = 502 if exc.status == 422 else exc.status
                msg = "LibreOffice could not convert the original file" if exc.status == 422 else str(exc)
                raise HTTPException(status, msg) from exc

        return Response(
            content=payload,
            media_type=media_for[target],
            headers={"Content-Disposition": f'attachment; filename="{source.stem}.{target}"'},
        )

    # ── GET /api/documents/library ────────────────────────────────────────────
    @router.get("/api/documents/library")
    @off_loop
    async def documents_library(
        request: Request,
        search: Optional[str] = Query(None),
        language: Optional[str] = Query(None),
        sort: str = Query("recent"),
        offset: int = Query(0, ge=0),
        limit: int = Query(20, ge=1, le=LIST_KIT_MATCH_MAX),
        folder_id: Optional[str] = Query(None),
        area: Optional[str] = Query(None),
    ) -> Dict[str, Any]:
        user = get_current_user(request)
        from src.constants import LIBRARY_AREAS
        area = area if isinstance(area, str) else None
        folder_id = folder_id if isinstance(folder_id, str) else None
        if area is not None and area not in LIBRARY_AREAS:
            raise HTTPException(400, "Unknown area")
        with SessionLocal() as db:
            try:
                from sqlalchemy import and_, or_, true
                pdf_marker_cond = or_(
                    Document.current_content.like('%<!-- pdf_source upload_id="%'),
                    Document.current_content.like('%<!-- pdf_form_source upload_id="%'),
                )
                library_language_expr = case(
                    (pdf_marker_cond, "pdf"),
                    (Document.language.is_(None), "text"),
                    else_=Document.language,
                )
                _arch_cond = or_(Document.archived == False, Document.archived.is_(None))
                _scope = []
                if folder_id == "unfiled":
                    _scope.append(Document.folder_id.is_(None))
                elif folder_id:
                    _scope.append(Document.folder_id == folder_id)
                if area:
                    _scope.append(Document.area == area)
                elif not folder_id or folder_id == "unfiled":
                    if not setting("research_in_search"):
                        _scope.append(Document.area == "library")
                _arch_cond = and_(_arch_cond, *_scope) if _scope else and_(_arch_cond, true())
                lang_q = (
                    db.query(library_language_expr, func.count(Document.id))
                    .outerjoin(DbSession, Document.session_id == DbSession.id)
                    .filter(Document.is_active == True).filter(_arch_cond)
                )
                lang_q = _owner_session_filter(lang_q, user)
                lang_rows = lang_q.group_by(library_language_expr).all()
                languages = _aggregate_language_facets(lang_rows)

                sc_q = (
                    db.query(func.count(func.distinct(Document.session_id)))
                    .outerjoin(DbSession, Document.session_id == DbSession.id)
                    .filter(Document.is_active == True).filter(_arch_cond)
                )
                sc_q = _owner_session_filter(sc_q, user)
                session_count = sc_q.scalar()

                q = (
                    db.query(Document, DbSession.name)
                    .outerjoin(DbSession, Document.session_id == DbSession.id)
                    .filter(Document.is_active == True).filter(_arch_cond)
                )
                q = _owner_session_filter(q, user)

                if search:
                    import html as _html_mod
                    for tok in search.split():
                        tag_like = _item_tags.like_pattern(tok)
                        tag_cond = Document.tags.ilike(tag_like, escape="\\") if tag_like else false()
                        q = q.filter(
                            contains(Document.title, tok)
                            | contains(Document.search_text, tok)
                            | tag_cond
                            | (Document.search_text.is_(None)
                               & (contains(Document.current_content, tok)
                                  | contains(Document.current_content, _html_mod.escape(tok, quote=False))))
                        )

                if language:
                    if language == "text":
                        q = q.filter((Document.language == None) | (Document.language == "text"))
                    elif language == "pdf":
                        q = q.filter(pdf_marker_cond)
                    else:
                        q = q.filter(Document.language == language)
                        if language == "markdown":
                            q = q.filter(~pdf_marker_cond)

                if sort == "oldest":
                    q = q.order_by(Document.created_at.asc())
                elif sort == "edits":
                    q = q.order_by(Document.version_count.desc())
                elif sort == "alpha":
                    q = q.order_by(Document.title.asc())
                else:
                    q = q.order_by(Document.updated_at.desc())

                snippets: Dict[str, str] = {}
                truncated = False
                if search and search.strip():
                    from src.constants import DOC_SEARCH_SCAN_LIMIT
                    from src.documents.extras import score_document, search_terms, snippet
                    from core.document_text import visible_text
                    terms = search_terms(search)
                    phrase = " ".join(terms)
                    candidates = q.limit(DOC_SEARCH_SCAN_LIMIT + 1).all()
                    truncated = len(candidates) > DOC_SEARCH_SCAN_LIMIT
                    candidates = candidates[:DOC_SEARCH_SCAN_LIMIT]
                    pairs = [(doc.title or "", doc.search_text, doc.current_content, _item_tags.load(doc.tags))
                             for doc, _ in candidates]

                    def _score_all():
                        out = []
                        for pos, (title, stored, content, tags) in enumerate(pairs):
                            text = stored if stored is not None else visible_text(content)
                            score = score_document(title, text, terms, phrase, tags=tags)
                            if score > 0:
                                out.append((score, pos, text))
                        return out

                    scored = [(score, pos, candidates[pos][0], candidates[pos][1], text)
                              for score, pos, text in _score_all()]
                    if sort in ("recent", "relevance"):
                        scored.sort(key=lambda r: (-r[0], r[1]))
                    total = len(scored)
                    rows = []
                    for _score, _pos, doc, session_name, text in scored[offset:offset + limit]:
                        snippets[doc.id] = snippet(text, terms)
                        rows.append((doc, session_name))
                else:
                    total = q.count()
                    rows = q.offset(offset).limit(limit).all()

                documents = []
                for doc, session_name in rows:
                    documents.append({
                        "snippet": snippets.get(doc.id),
                        "id": doc.id,
                        "session_id": doc.session_id,
                        "session_name": session_name,
                        "title": doc.title,
                        "language": _library_language_for_document(doc),
                        "preview": (doc.current_content or "")[:500],
                        "version_count": doc.version_count,
                        "created_at": (doc.created_at.isoformat() + "Z") if doc.created_at else None,
                        "updated_at": (doc.updated_at.isoformat() + "Z") if doc.updated_at else None,
                        "folder_id": doc.folder_id,
                        "area": doc.area or "library",
                        "research_kind": doc.research_kind,
                        "tags": _item_tags.load(doc.tags),
                    })

                return {
                    "documents": documents,
                    "total": total,
                    "truncated": bool(search and search.strip() and truncated),
                    "languages": languages,
                    "session_count": session_count,
                }
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Failed to fetch document library: {e}")
                raise server_error("Failed to fetch document library", e) from e

    # ── GET /api/documents/resolve ────────────────────────────────────────────
    @router.get("/api/documents/resolve")
    @off_loop
    async def resolve_document_titles(request: Request, titles: List[str] = Query(default=[])) -> Dict[str, Any]:
        from core.deps import require_privilege
        from src.constants import DOC_LINK_RESOLVE_MAX
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        wanted: Dict[str, str] = {}
        for raw in (titles if isinstance(titles, list) else [])[:DOC_LINK_RESOLVE_MAX]:
            t = " ".join(str(raw or "").split())[:300]
            if t:
                wanted.setdefault(t, t.lower())
        if not wanted:
            return {"items": {}}
        with SessionLocal() as db:
            q = (db.query(Document.id, Document.title)
                 .filter(Document.is_active == True)  # noqa: E712
                 .filter(or_(Document.archived == False, Document.archived.is_(None)))  # noqa: E712
                 .filter(func.lower(Document.title).in_(sorted(set(wanted.values())))))
            rows = _owner_session_filter(q, user).order_by(Document.updated_at.desc()).all()
            found: Dict[str, Dict[str, str]] = {}
            for did, title in rows:
                found.setdefault((title or "").lower(), {"id": did, "title": title or ""})
            return {"items": {t: found.get(low) for t, low in wanted.items()}}

    # ── Trash ─────────────────────────────────────────────────────────────────
    @router.get("/api/documents/trash")
    @off_loop
    async def list_trash(request: Request) -> Dict[str, Any]:
        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            q = db.query(Document).filter(Document.is_active == False)  # noqa: E712
            rows = _owner_session_filter(q, user).order_by(Document.updated_at.desc()).limit(500).all()
            return {"documents": [{
                "id": d.id,
                "title": d.title or "Untitled",
                "language": d.language,
                "version_count": d.version_count or 1,
                "chars": len(d.current_content or ""),
                "deleted_at": _utc_iso(d.updated_at),
            } for d in rows]}

    @router.post("/api/documents/trash/empty")
    @off_loop
    async def empty_trash(request: Request) -> Dict[str, Any]:
        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            q = db.query(Document).filter(Document.is_active == False)  # noqa: E712
            rows = _owner_session_filter(q, user).all()
            for d in rows:
                db.delete(d)
            db.commit()
            return {"purged": len(rows)}

    @router.post("/api/document/{doc_id}/untrash")
    @off_loop
    async def restore_from_trash(request: Request, doc_id: str) -> Dict[str, Any]:
        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            doc.is_active = True
            doc.tidy_verdict = "keep" if doc.tidy_verdict == "junk" else doc.tidy_verdict
            db.commit()
            db.refresh(doc)
            return _doc_to_dict(doc)

    @router.delete("/api/document/{doc_id}/purge")
    async def purge_document(request: Request, doc_id: str) -> Dict[str, Any]:
        """Delete doc for good; Trash only."""
        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            if doc.is_active:
                raise HTTPException(409, "Move the document to the Trash first")
            doc_owner, content = doc.owner, doc.current_content
            db.delete(doc)
            db.commit()
        from src.research import images as research_images
        await asyncio.to_thread(research_images.release_documents, doc_owner, [content])
        return {"status": "purged", "id": doc_id}

    # ── Templates ─────────────────────────────────────────────────────────────
    @router.get("/api/documents/templates")
    async def list_document_templates(request: Request) -> Dict[str, Any]:
        from core.deps import require_privilege
        from src.documents.extras import list_templates
        user = require_privilege(request, "can_use_documents")
        items = await asyncio.to_thread(list_templates, user)
        return {"templates": items}

    @router.post("/api/documents/templates")
    async def save_document_template(request: Request) -> Dict[str, Any]:
        from core.deps import require_privilege
        from src.documents.extras import TemplateError, save_template
        user = require_privilege(request, "can_use_documents")
        body = await json_object(request, required=False)
        doc_id = str((body or {}).get("doc_id") or "")
        if not doc_id:
            raise HTTPException(400, "doc_id is required")
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc or not doc.is_active:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            title = str((body or {}).get("title") or doc.title or "Template")
            content, language = doc.current_content or "", doc.language or "markdown"
        if re.search(r"<!--\s*(pdf_source|pdf_form_source|docx_source)\b", content):
            raise HTTPException(400, "Documents backed by an uploaded PDF or Word file can't be saved as templates")
        try:
            return await asyncio.to_thread(save_template, user, title, language, content)
        except TemplateError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.delete("/api/documents/templates/{template_id}")
    async def delete_document_template(request: Request, template_id: str) -> Dict[str, Any]:
        from core.deps import require_privilege
        from src.documents.extras import delete_template
        user = require_privilege(request, "can_use_documents")
        if template_id.startswith("builtin:"):
            raise HTTPException(400, "Built-in templates can't be deleted")
        if not await asyncio.to_thread(delete_template, user, template_id):
            raise HTTPException(404, "Template not found")
        return {"status": "deleted", "id": template_id}

    @router.post("/api/documents/from-template")
    async def create_from_template(request: Request) -> Dict[str, Any]:
        from core.deps import require_privilege
        from src.documents.extras import get_template
        user = require_privilege(request, "can_use_documents")
        body = await json_object(request, required=False)
        template = await asyncio.to_thread(get_template, user, str((body or {}).get("template_id") or ""))
        if not template:
            raise HTTPException(404, "Template not found")
        req = DocumentCreate(
            session_id=(body or {}).get("session_id") or None,
            title=str((body or {}).get("title") or template["title"])[:200],
            language=str(template.get("language") or "markdown"),
            content=str(template.get("content") or ""),
        )
        return await create_document(request, req)

    # ── POST /api/document/{doc_id}/print-pdf ─────────────────────────────────
    @router.post("/api/document/{doc_id}/print-pdf")
    async def print_pdf(request: Request, doc_id: str):
        from core.deps import require_privilege
        from src.constants import DOC_PDF_MAX_HTML_BYTES
        from src.documents.extras import normalize_pdf_options
        from src.documents import docx_export, office_convert

        user = require_privilege(request, "can_use_documents")
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > DOC_PDF_MAX_HTML_BYTES:
            raise HTTPException(413, "The document is too large to render as PDF")
        raw = await request.body()
        if len(raw) > DOC_PDF_MAX_HTML_BYTES:
            raise HTTPException(413, "The document is too large to render as PDF")
        try:
            body = json.loads(raw or b"{}")
        except ValueError as exc:
            raise HTTPException(400, "Invalid JSON") from exc
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc or not doc.is_active:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            title = doc.title or "document"
            doc_owner = doc.owner
        opts = normalize_pdf_options(body.get("page_size"), body.get("margin_mm"), body.get("orientation"))
        from src.constants import DOC_EXPORT_RESEARCH_FIGURE_MAX_MM
        cover = await asyncio.to_thread(docx_export.research_cover, doc_owner, doc)
        from src.documents.extras import embed_export_images
        body_html = await asyncio.to_thread(
            embed_export_images, doc_owner, str(body.get("html") or ""),
            page_size=opts["page_size"], margin_mm=opts["margin_mm"], orientation=opts["orientation"],
            max_height_mm=DOC_EXPORT_RESEARCH_FIGURE_MAX_MM if cover is not None else None,
        )
        with office_convert.status_job(user, f"{title}.pdf", base=C.DOC_JOB_LABELS["export"], rid=f"pdf-{doc_id}",
                                       href=f"#document-{doc_id}"):
            from src.documents.latex.typeset import typeset_html
            body_html, _math = await typeset_html(body_html)
            try:
                docx = await docx_export.html_to_docx(
                    title, body_html, page_size=opts["page_size"], margin_mm=opts["margin_mm"],
                    orientation=opts["orientation"], cover=cover)
                pdf = await docx_export.docx_to_pdf(docx)
            except office_convert.OfficeConvertError as exc:
                raise HTTPException(exc.status, str(exc)) from exc
        safe = re.sub(r"[^\w\-. ]+", "_", title).strip() or "document"
        return Response(
            content=pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{safe}.pdf"'},
        )

    # ── POST /api/document/{doc_id}/export-docx ───────────────────────────────
    @router.post("/api/document/{doc_id}/export-docx")
    async def export_docx(request: Request, doc_id: str):
        from core.deps import require_privilege
        from src.constants import DOC_DOCX_MAX_HTML_BYTES
        from src.documents.comments import _render_body
        from src.documents.extras import embed_export_images, normalize_pdf_options
        from src.documents import docx_export

        user = require_privilege(request, "can_use_documents")
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > DOC_DOCX_MAX_HTML_BYTES:
            raise HTTPException(413, "The document is too large to export")
        raw = await request.body()
        if len(raw) > DOC_DOCX_MAX_HTML_BYTES:
            raise HTTPException(413, "The document is too large to export")
        try:
            body = json.loads(raw or b"{}")
        except ValueError as exc:
            raise HTTPException(400, "Invalid JSON") from exc
        if not isinstance(body, dict):
            raise HTTPException(400, "Invalid JSON")
        opts = normalize_pdf_options(body.get("page_size") or "A4", body.get("margin_mm"),
                                     body.get("orientation") or "portrait")
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc or not doc.is_active:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            title = doc.title or "document"
            body_html = str(body.get("html") or "")
            doc_owner = doc.owner
        from src.constants import DOC_EXPORT_RESEARCH_FIGURE_MAX_MM
        cover = await asyncio.to_thread(docx_export.research_cover, doc_owner, doc)

        def _images(html_text: str) -> str:
            return embed_export_images(
                doc_owner, html_text, page_size=opts["page_size"], margin_mm=opts["margin_mm"],
                orientation=opts["orientation"],
                max_height_mm=DOC_EXPORT_RESEARCH_FIGURE_MAX_MM if cover is not None else None)
        from src.documents.office_convert import status_job
        with status_job(user, f"{title}.docx", base=C.DOC_JOB_LABELS["export"], rid=f"export-{doc_id}",
                        href=f"#document-{doc_id}"):
            if body_html:
                body_html = await asyncio.to_thread(_images, body_html)
            else:
                body_html = await asyncio.to_thread(_render_body, doc, images=_images)
            from src.documents.latex.typeset import typeset_html
            body_html, _math = await typeset_html(body_html)
            data = await docx_export.html_to_docx(
                title, body_html, page_size=opts["page_size"], margin_mm=opts["margin_mm"],
                orientation=opts["orientation"], cover=cover)
        safe = re.sub(r"[^\w\-. ]+", "_", title).strip() or "document"
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="{safe}.docx"'},
        )

    @router.get("/api/documents/{session_id}")
    @off_loop
    async def list_documents(request: Request, session_id: str) -> List[Dict[str, Any]]:
        user = get_current_user(request)
        with SessionLocal() as db:
            if not user:
                if not _auth_disabled():
                    raise HTTPException(403, "Authentication required")
            # 403, not []: don't mask auth failure
            _get_session_or_404(db, session_id, user)
            q = db.query(Document).filter(
                Document.session_id == session_id
            )
            if user:
                q = q.filter(or_(Document.owner == user, Document.owner.is_(None)))
            docs = q.order_by(Document.created_at.desc()).all()
            return [_doc_to_dict(d) for d in docs]

    # ── GET /api/document/{doc_id} ────────────────────────────────────────────
    @router.get("/api/document/{doc_id}")
    @off_loop
    async def get_document(request: Request, doc_id: str) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            return _doc_to_dict(doc)

    # ── GET /api/document/{doc_id}/visual-report ──────────────────────────────
    @router.get("/api/document/{doc_id}/visual-report", response_class=HTMLResponse)
    async def document_visual_report(request: Request, doc_id: str) -> HTMLResponse:
        """Render Markdown doc with Deep Research standalone report UI."""
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            lang = (doc.language or "").lower()
            research = None
            if lang in ("richtext", "rich-text") and getattr(doc, "research_kind", None) == "draft":
                from src.research.store import visual_report_source
                research = await asyncio.to_thread(visual_report_source, doc.owner, doc.id)
            if lang != "markdown" and research is None:
                raise HTTPException(400, "Visual reports are available for Markdown documents")
            title, content = doc.title or "Document", doc.current_content or ""

        if research is not None:
            from src.research import report_page as research_report_page
            from src.research.contract import PROJECT_DRAFTS
            params = getattr(request, "query_params", None) or {}
            rewrite_url = "" if params.get("app") == "1" else PROJECT_DRAFTS.format(project_id=research["project_id"])
            return HTMLResponse(content=research_report_page.render(content, info=research, doc_title=title,
                                                                    rewrite_url=rewrite_url))

        from src.research.visual_report import generate_visual_report
        html_content = generate_visual_report(
            question=title,
            report_markdown=content,
            sources=[],
            stats={},
        )
        return HTMLResponse(content=html_content)

    # ── POST /api/document/{doc_id}/extract-pdf-text ──────────────────────────
    @router.post("/api/document/{doc_id}/extract-pdf-text")
    async def extract_pdf_text(request: Request, doc_id: str) -> Dict[str, Any]:
        """Add extracted text to PDF doc lacking it."""
        from src.documents.processor import _process_pdf, strip_pdf_content_marker
        from src.documents.pdf_form_doc import find_source_upload_id

        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            content = doc.current_content or ""
            upload_id = find_source_upload_id(content)
            if not upload_id:
                raise HTTPException(400, "Document is not a PDF — no pdf_source marker found")
            if not _pdf_doc_needs_text(content):
                return {"ok": True, "id": doc_id, "extracted": False, "reason": "Already has text"}

        pdf_path = _locate_current_user_upload(request, upload_id, user)
        if not pdf_path:
            raise HTTPException(404, "Source PDF could not be located")

        try:
            body_text = strip_pdf_content_marker(
                await asyncio.to_thread(_process_pdf, pdf_path, owner=user))
        except Exception as e:
            logger.error(f"extract_pdf_text failed for {pdf_path}: {e}")
            raise server_error("Extraction failed", e) from e

        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            content = doc.current_content or ""
            if not _pdf_doc_needs_text(content):
                return {"ok": True, "id": doc_id, "extracted": False, "reason": "Already has text"}

            if not body_text or not body_text.strip():
                doc.current_content = content.rstrip("\n") + "\n\n" + _PDF_NO_TEXT_MARKER + "\n"
                db.commit()
                return {"ok": True, "id": doc_id, "extracted": False, "reason": "No readable content"}

            merged = _merge_extracted_pdf_text(content, body_text, doc.title or "PDF")
            if merged == content:
                return {"ok": True, "id": doc_id, "extracted": False, "reason": "Unchanged"}
            doc.current_content = merged
            doc.version_count = (doc.version_count or 1) + 1
            db.add(DocumentVersion(
                id=str(uuid.uuid4()),
                document_id=doc_id,
                version_number=doc.version_count,
                content=doc.current_content,
                summary="PDF text added",
                source="ocr",
            ))
            db.commit()
            return {"ok": True, "id": doc_id, "extracted": True, "chars": len(body_text)}

    # ── POST /api/documents/export-zip ────────────────────────────────────────
    @router.post("/api/documents/export-zip")
    async def documents_export_zip(request: Request):
        """Zip selected docs as text files (one download, not a flood)."""
        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        data = await json_object(request, required=False)
        ids = data.get("ids") or []
        if not ids:
            raise HTTPException(400, "No documents specified")
        _ext = {
            "javascript": ".js", "python": ".py", "html": ".html", "css": ".css",
            "markdown": ".md", "json": ".json", "yaml": ".yml", "bash": ".sh",
            "sql": ".sql", "rust": ".rs", "go": ".go", "java": ".java", "c": ".c",
            "cpp": ".cpp", "typescript": ".ts", "ruby": ".rb", "php": ".php",
            "text": ".txt", "email": ".eml", "xml": ".xml", "toml": ".toml", "ini": ".ini",
            "richtext": ".html", "rich-text": ".html", "csv": ".csv",
        }
        _kept_ext = {*_ext.values(), ".yaml"}
        with SessionLocal() as db:
            import io
            import re
            import zipfile
            from fastapi import Response
            docs = db.query(Document).filter(Document.id.in_(ids)).all()
            buf = io.BytesIO()
            used = set()
            wrote = 0
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for doc in docs:
                    try:
                        _verify_doc_owner(db, doc, user)
                    except HTTPException:
                        continue
                    ext = _ext.get(doc.language or "text", ".txt")
                    base = (doc.title or "document").strip() or "document"
                    base = re.sub(r"[^\w\-. ]+", "", base)[:60].strip() or doc.id
                    stem, own_ext = os.path.splitext(base)
                    if own_ext.lower() not in _kept_ext:
                        stem, own_ext = base, ext
                    name = stem + own_ext
                    i = 1
                    while name in used:
                        name = f"{stem}-{i}{own_ext}"
                        i += 1
                    used.add(name)
                    content = doc.current_content or ""
                    if (doc.language or "").lower() == "email":
                        content = re.sub(r"\r?\n---\r?\n", "\r\n\r\n", content, count=1)
                    else:
                        from src.documents.pdf_form_doc import find_source_upload_id
                        if find_source_upload_id(content):
                            from src.tools.impl.document_tools import _strip_pdf_editor_markers
                            content = _strip_pdf_editor_markers(content)
                            if ext == ".txt":
                                name = name[:-4] + ".md" if name.endswith(".txt") else name
                    zf.writestr(name, content)
                    wrote += 1
            if not wrote:
                raise HTTPException(404, "No documents found")
            return Response(
                content=buf.getvalue(),
                media_type="application/zip",
                headers={"Content-Disposition": 'attachment; filename="documents.zip"'},
            )

    # ── PUT /api/document/{doc_id} ────────────────────────────────────────────

    @router.put("/api/document/{doc_id}")
    @off_loop
    async def update_document(request: Request, doc_id: str, req: DocumentUpdate) -> Dict[str, Any]:
        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            try:
                doc = db.query(Document).filter(Document.id == doc_id).first()
                if not doc:
                    raise HTTPException(404, "Document not found")
                _verify_doc_owner(db, doc, user)
                if _is_read_only(doc) and doc.current_content == req.content and not req.force_version:
                    return _doc_to_dict(doc)
                _refuse_read_only(doc)

                incoming_content = req.content
                from src.tools.impl.document_tools import (
                    _coerce_email_document_content, _looks_like_email_document,
                )
                is_email_doc = (
                    (doc.language or "").lower() == "email"
                    or _looks_like_email_document(doc.current_content or "", doc.title or "")
                    or _looks_like_email_document(req.content or "", doc.title or "")
                )
                if is_email_doc:
                    incoming_content = _coerce_email_document_content(doc.current_content or "", req.content)
                    doc.language = "email"

                if doc.current_content == incoming_content and not req.force_version:
                    return _doc_to_dict(doc)

                if req.base_revision and not revision_matches(req.base_revision, doc.current_content):
                    raise HTTPException(409, {
                        "code": "edit_conflict",
                        "message": "This document changed since you opened it",
                        "current": _doc_to_dict(doc),
                    })

                _reserve_document_uploads(user, incoming_content)
                _assert_pdf_marker_upload_owned(request, incoming_content, user, upload_handler)

                latest_ver = db.query(DocumentVersion).filter(
                    DocumentVersion.document_id == doc_id,
                ).order_by(DocumentVersion.version_number.desc()).first()

                now = datetime.now(timezone.utc)
                coalesced = False
                if (
                    latest_ver
                    and latest_ver.source == "user"
                    and (latest_ver.summary or "Manual edit") == "Manual edit"
                    and (req.summary or "Manual edit") == "Manual edit"
                    and not req.force_version
                ):
                    from src.constants import DOC_VERSION_COALESCE_SECONDS
                    ver_time = latest_ver.created_at
                    if ver_time.tzinfo is None:
                        ver_time = ver_time.replace(tzinfo=timezone.utc)
                    age = (now - ver_time).total_seconds()
                    if age < DOC_VERSION_COALESCE_SECONDS:
                        latest_ver.content = incoming_content
                        coalesced = True

                if not coalesced:
                    new_ver = doc.version_count + 1
                    ver = DocumentVersion(
                        id=str(uuid.uuid4()),
                        document_id=doc_id,
                        version_number=new_ver,
                        content=incoming_content,
                        summary=req.summary or "Manual edit",
                        source="user",
                    )
                    doc.version_count = new_ver
                    db.add(ver)

                doc.current_content = incoming_content
                db.commit()
                db.refresh(doc)
                return _doc_to_dict(doc)
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                raise server_error("Failed to update document", e) from e

    # ── GET /api/document/{doc_id}/revision ───────────────────────────────────
    @router.get("/api/document/{doc_id}/revision")
    async def document_revision(request: Request, doc_id: str) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc or not doc.is_active:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            content = doc.current_content
            revision = (await asyncio.to_thread(content_revision, content)
                        if len(content or "") > 1_000_000 else content_revision(content))
            return {
                "id": doc.id,
                "revision": revision,
                "version_count": doc.version_count,
                "updated_at": (doc.updated_at.isoformat() + "Z") if doc.updated_at else None,
            }

    # ── PATCH /api/document/{doc_id} ──────────────────────────────────────────
    @router.patch("/api/document/{doc_id}")
    @off_loop
    async def patch_document(request: Request, doc_id: str, req: DocumentPatch) -> Dict[str, Any]:
        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            try:
                doc = db.query(Document).filter(Document.id == doc_id).first()
                if not doc:
                    raise HTTPException(404, "Document not found")
                _verify_doc_owner(db, doc, user)
                if req.title is not None or req.language is not None:
                    _refuse_read_only(doc)
                if req.title is not None:
                    doc.title = req.title
                if req.language is not None:
                    doc.language = req.language
                if req.tags is not None:  # Tags aren't content (no read-only refusal)
                    from src.documents import item_tags
                    doc.tags = item_tags.dump(req.tags)
                if req.session_id is not None:
                    if req.session_id:
                        _get_session_or_404(db, req.session_id, user)
                    doc.session_id = req.session_id if req.session_id else None
                    if not req.session_id:
                        try:
                            from src.tools.impl.document_tools import clear_active_document
                            clear_active_document(doc_id)
                        except Exception as e:
                            logger.warning("Failed to clear active document %r on detach", doc_id, exc_info=e)
                db.commit()
                db.refresh(doc)
                return _doc_to_dict(doc)
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                raise server_error("Updating the document failed", e) from e

    # ── DELETE /api/document/{doc_id} ─────────────────────────────────────────
    @router.delete("/api/document/{doc_id}")
    @off_loop
    async def delete_document(
        request: Request,
        doc_id: str,
        if_blank: bool = False,
    ) -> Dict[str, str]:
        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            try:
                doc = db.query(Document).filter(Document.id == doc_id).first()
                if not doc:
                    raise HTTPException(404, "Document not found")
                _verify_doc_owner(db, doc, user)
                if if_blank:
                    title = (doc.title or "").strip().lower()
                    if (
                        (title and title != "untitled")
                        or (doc.current_content or "").strip()
                        or (doc.version_count or 1) > 1
                    ):
                        raise HTTPException(409, "Document is no longer a blank draft")
                    try:
                        from src.tools.impl.document_tools import clear_active_document
                        clear_active_document(doc_id)
                    except Exception:
                        pass
                    db.delete(doc)
                    db.commit()
                    return {"status": "discarded", "id": doc_id}
                doc.is_active = False
                try:
                    from src.tools.impl.document_tools import clear_active_document
                    clear_active_document(doc_id)
                except Exception:
                    pass
                db.commit()
                return {"status": "deleted", "id": doc_id}
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                raise server_error("Deleting the document failed", e) from e

    # ── GET /api/document/{doc_id}/versions ───────────────────────────────────
    @router.get("/api/document/{doc_id}/versions")
    @off_loop
    async def list_versions(request: Request, doc_id: str) -> List[Dict[str, Any]]:
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            versions = db.query(DocumentVersion).filter(
                DocumentVersion.document_id == doc_id
            ).order_by(DocumentVersion.version_number.desc()).all()
            with_content = str((getattr(request, "query_params", None) or {}).get("content") or "").lower() in {"1", "true", "yes"}
            out = []
            for i, v in enumerate(versions):
                prev = versions[i + 1].content if i + 1 < len(versions) else None
                row = {
                    "id": v.id,
                    "version_number": v.version_number,
                    "summary": v.summary,
                    "source": v.source,
                    "created_at": _utc_iso(v.created_at),
                    "size": len(v.content or ""),
                    "changes": _version_changes(prev, v.content) if prev is not None else None,
                }
                if with_content:
                    row["content"] = v.content
                out.append(row)
            return out

    # ── GET /api/document/{doc_id}/version/{num} ──────────────────────────────
    @router.get("/api/document/{doc_id}/version/{num}")
    @off_loop
    async def get_version(request: Request, doc_id: str, num: int) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            ver = db.query(DocumentVersion).filter(
                DocumentVersion.document_id == doc_id,
                DocumentVersion.version_number == num,
            ).first()
            if not ver:
                raise HTTPException(404, "Version not found")
            return _version_to_dict(ver)

    # ── PATCH /api/document/{doc_id}/version/{num} ────────────────────────────
    @router.patch("/api/document/{doc_id}/version/{num}")
    async def name_version(request: Request, doc_id: str, num: int) -> Dict[str, Any]:
        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        body = await json_object(request, required=False)
        name = str((body or {}).get("name") or "").strip()[:120]
        if not name:
            raise HTTPException(400, "A version name is required")
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            ver = db.query(DocumentVersion).filter(
                DocumentVersion.document_id == doc_id,
                DocumentVersion.version_number == num,
            ).first()
            if not ver:
                raise HTTPException(404, "Version not found")
            ver.summary = name
            db.commit()
            db.refresh(ver)
            return _version_to_dict(ver)

    # ── POST /api/document/{doc_id}/restore/{num} ─────────────────────────────
    @router.post("/api/document/{doc_id}/restore/{num}")
    @off_loop
    async def restore_version(request: Request, doc_id: str, num: int) -> Dict[str, Any]:
        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            try:
                doc = db.query(Document).filter(Document.id == doc_id).first()
                if not doc:
                    raise HTTPException(404, "Document not found")
                _verify_doc_owner(db, doc, user)
                _refuse_read_only(doc)

                old_ver = db.query(DocumentVersion).filter(
                    DocumentVersion.document_id == doc_id,
                    DocumentVersion.version_number == num,
                ).first()
                if not old_ver:
                    raise HTTPException(404, "Version not found")

                from src.documents.actions import restore_version as _restore_version
                _restore_version(db, doc, old_ver)
                db.commit()
                db.refresh(doc)
                return _doc_to_dict(doc)
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                raise server_error("Restoring the version failed", e) from e

    # ── POST /api/documents/tidy ──────────────────────────────────────────────
    def _tidy_candidates(db, user):
        from src.documents.actions import tidy_candidates
        return tidy_candidates(db, lambda q: _owner_session_filter(q, user))

    @router.post("/api/documents/tidy")
    async def tidy_documents(request: Request) -> Dict[str, Any]:
        """Tidy. No ids = dry-run list; ids = trash those."""
        from src.documents.actions import plan_document_tidy, trash_documents

        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        data = await json_object(request, required=False)
        confirm_ids = data.get("ids")
        with SessionLocal() as db:
            try:
                plan = plan_document_tidy(_tidy_candidates(db, user), derive_title=_derive_title)
                junk, title_fixes = plan["junk"], plan["titles"]

                if not isinstance(confirm_ids, list):
                    return {
                        "dry_run": True,
                        "to_trash": [{"id": d.id, "title": d.title or "Untitled", "reason": r} for d, r in junk],
                        "fix_titles": [{"id": d.id, "title": d.title or "", "new_title": t} for d, t in title_fixes],
                    }

                wanted = {str(i) for i in confirm_ids}
                moved = trash_documents(d for d, _reason in junk if d.id in wanted)
                for doc, new_title in title_fixes:
                    doc.title = new_title
                db.commit()
                fixed = len(title_fixes)
                return {
                    "fixed_titles": fixed,
                    "deleted": moved,
                    "message": (
                        f"Fixed {fixed} title{'s' if fixed != 1 else ''}, moved {moved} "
                        f"document{'s' if moved != 1 else ''} to the Trash"
                    ),
                }
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                logger.error(f"Document tidy failed: {e}")
                raise server_error("Tidy failed", e) from e

    # ── POST /api/documents/ai-tidy ───────────────────────────────────────────
    @router.post("/api/documents/ai-tidy")
    async def ai_tidy_documents(request: Request) -> Dict[str, Any]:
        """AI Tidy (opt-in). No ids = list junk; ids = trash."""
        if not setting("documents_ai_tidy"):
            raise HTTPException(403, "AI tidy is turned off (Settings › Library & Wiki › Documents › Documents Tidy button: AI junk suggestions)")
        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        data = await json_object(request, required=False)
        confirm_ids = data.get("ids")

        with SessionLocal() as db:
            try:
                docs = _tidy_candidates(db, user)
                if isinstance(confirm_ids, list):
                    from src.documents.actions import trash_documents
                    wanted = {str(i) for i in confirm_ids}
                    moved = trash_documents(d for d in docs if d.id in wanted and d.tidy_verdict == "junk")
                    db.commit()
                    return {"deleted": moved, "message": f"Moved {moved} document{'s' if moved != 1 else ''} to the Trash"}

                from src.models.task_endpoint import resolve_task_endpoint
                from src.models.endpoints import resolve_endpoint
                from src.models.llm_core import llm_call_async
                url, model, headers = resolve_task_endpoint(owner=user or None)
                if not url or not model:
                    url, model, headers = resolve_endpoint("default", owner=user or None)
                if not url or not model:
                    raise HTTPException(500, "No endpoint configured for AI tidy")

                from src.documents.actions import is_fresh
                to_review = [d for d in docs if not d.tidy_verdict and not is_fresh(d)]
                pending = [d for d in docs if d.tidy_verdict == "junk"]
                batch = to_review[:30]
                if batch:
                    doc_list = []
                    for i, doc in enumerate(batch):
                        preview = (doc.current_content or "")[:300].strip()
                        doc_list.append(f"[{i}] title=\"{doc.title}\" lang={doc.language or 'text'} content_preview=\"{preview}\"")
                    prompt = (
                        "You are a document library cleaner. For each document below, decide if it is JUNK "
                        "(test, accidental, placeholder, empty-ish, tool-test, throwaway) or KEEP (real content worth saving).\n\n"
                        "Respond with ONLY a JSON array of verdicts, one per document, like: [\"junk\",\"keep\",\"junk\",...]\n"
                        "No explanation, no markdown, just the JSON array.\n\n"
                        + "\n".join(doc_list)
                    )
                    from src.constants import UI_HELPER_TIMEOUT_SECONDS
                    from src.models.llm_core import helper_call_kwargs
                    from src.models.text_helpers import strip_helper_reply
                    response = strip_helper_reply(await llm_call_async(
                        url, model,
                        [{"role": "system", "content": "You classify documents as junk or keep. Respond only with a JSON array."},
                         {"role": "user", "content": prompt}],
                        temperature=0.1, headers=headers, timeout=UI_HELPER_TIMEOUT_SECONDS,
                        **helper_call_kwargs(400),
                    ))
                    from src.models.reply_json import reply_json
                    verdicts = reply_json(response, kind=list)
                    if verdicts is None:
                        raise HTTPException(500, "AI returned invalid response")
                    for i, doc in enumerate(batch):
                        if i >= len(verdicts):
                            break
                        verdict = str(verdicts[i] or "").lower().strip()
                        doc.tidy_verdict = "junk" if verdict == "junk" else "keep"
                        if doc.tidy_verdict == "junk":
                            pending.append(doc)
                    db.commit()
                return {
                    "dry_run": True,
                    "reviewed": len(batch),
                    "remaining": max(0, len(to_review) - len(batch)),
                    "to_trash": [{"id": d.id, "title": d.title or "Untitled", "reason": "AI: junk"} for d in pending],
                }
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                logger.error(f"AI tidy failed: {e}")
                raise server_error("AI tidy failed", e) from e

    # ── POST /api/document/{doc_id}/export-pdf/preview ────────────────────────
    @router.post("/api/document/{doc_id}/export-pdf/preview")
    @off_loop
    async def export_pdf_preview(doc_id: str, request: Request) -> Dict[str, Any]:
        """Field-value mapping that would be written to PDF (confirm modal)."""
        from src.documents.pdf_form_doc import (
            find_source_upload_id, parse_markdown_to_values, load_field_schema,
        )

        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)

            upload_id = find_source_upload_id(doc.current_content or "")
            if not upload_id:
                raise HTTPException(400, "Document is not linked to a source PDF")

            pdf_path = _locate_current_user_upload(request, upload_id, user)
            if not pdf_path:
                raise HTTPException(404, f"Source PDF {upload_id} not found in uploads")

            fields = load_field_schema(pdf_path)
            if not fields:
                raise HTTPException(404, "Field schema file missing for source PDF")

            values = parse_markdown_to_values(doc.current_content or "")
            field_meta = {f["name"]: f for f in fields}

            preview = []
            for name, current in values.items():
                meta = field_meta.get(name)
                if not meta:
                    continue
                preview.append({
                    "name": name,
                    "label": meta.get("label") or name,
                    "type": meta.get("type"),
                    "options": meta.get("options") or [],
                    "page": meta.get("page"),
                    "value": current,
                })

            unknown = [
                name for name in values
                if name not in field_meta
            ]
            return {
                "doc_id": doc_id,
                "upload_id": upload_id,
                "fields": preview,
                "unknown_fields": unknown,
                "total": len(fields),
                "filled": sum(1 for p in preview if p["value"] not in ("", False, None)),
            }

    # ── GET /api/document/{doc_id}/render-pages ───────────────────────────────
    @router.get("/api/document/{doc_id}/render-pages")
    @off_loop
    async def render_pages(doc_id: str, request: Request) -> Dict[str, Any]:
        """Per-page image size + field rects (image px) for PDF view."""
        from src.documents.pdf_form_doc import (
            find_source_upload_id, parse_markdown_to_values, load_field_schema,
        )

        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            upload_id = find_source_upload_id(doc.current_content or "")
            if not upload_id:
                raise HTTPException(400, "Document is not linked to a source PDF")
            pdf_path = _locate_current_user_upload(request, upload_id, user)
            if not pdf_path:
                raise HTTPException(404, f"Source PDF {upload_id} not found")

            fitz = _load_pdf_viewer_fitz()
            schema = load_field_schema(pdf_path) or []
            values = parse_markdown_to_values(doc.current_content or "")

            by_page: Dict[int, list] = {}
            for f in schema:
                by_page.setdefault(f["page"], []).append(f)

            scale = _PDF_RENDER_SCALE
            pdf_doc = fitz.open(pdf_path)
            try:
                pages_out = []
                for page_index in range(pdf_doc.page_count):
                    page = pdf_doc[page_index]
                    page_no = page_index + 1
                    pw, ph = page.rect.width, page.rect.height
                    img_w = int(pw * scale)
                    img_h = int(ph * scale)
                    fields_out = []
                    for f in by_page.get(page_no, []):
                        x0, y0, x1, y1 = f["rect"]
                        fields_out.append({
                            "name": f["name"],
                            "type": f["type"],
                            "label": f.get("label") or "",
                            "options": f.get("options") or [],
                            "value": values.get(f["name"], f.get("value", "")),
                            "rect_px": [
                                int(x0 * scale), int(y0 * scale),
                                int(x1 * scale), int(y1 * scale),
                            ],
                        })
                    pages_out.append({
                        "page": page_no,
                        "width": img_w,
                        "height": img_h,
                        "fields": fields_out,
                    })
                return {"doc_id": doc_id, "scale": scale, "pages": pages_out}
            finally:
                pdf_doc.close()

    # ── GET /api/document/{doc_id}/page/{n}.png ───────────────────────────────
    @router.get("/api/document/{doc_id}/page/{page_no}.png")
    @off_loop
    async def render_page_png(doc_id: str, page_no: int, request: Request):
        """Render one source PDF page as PNG; no values stamped (frontend overlays)."""
        from fastapi.responses import Response
        from src.documents.pdf_form_doc import find_source_upload_id

        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            upload_id = find_source_upload_id(doc.current_content or "")
            if not upload_id:
                raise HTTPException(400, "Document is not linked to a source PDF")
            pdf_path = _locate_current_user_upload(request, upload_id, user)
            if not pdf_path:
                raise HTTPException(404, "Source PDF not found")

        fitz = _load_pdf_viewer_fitz()
        pdf_doc = fitz.open(pdf_path)
        try:
            if page_no < 1 or page_no > pdf_doc.page_count:
                raise HTTPException(404, "Page out of range")
            page = pdf_doc[page_no - 1]
            mat = fitz.Matrix(_PDF_RENDER_SCALE, _PDF_RENDER_SCALE)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            png_bytes = pix.tobytes("png")
            return Response(
                content=png_bytes,
                media_type="image/png",
                headers={"Cache-Control": "public, max-age=3600"},
            )
        finally:
            pdf_doc.close()

    # ── POST /api/document/{doc_id}/ai-fill-annotations ───────────────────────
    @router.post("/api/document/{doc_id}/ai-fill-annotations")
    async def ai_fill_annotations(doc_id: str, request: Request) -> Dict[str, Any]:
        """Vision LLM proposes fill values. Returns [{page, x, y, w, h, value}], page-percent."""
        import base64
        import json
        import fitz
        from src.documents.pdf_form_doc import find_source_upload_id
        from src.documents.processor import _resolve_vl_model, _load_vl_settings
        from src.models.llm_core import helper_call_kwargs, llm_call_async
        from src.models.text_helpers import strip_helper_reply

        body = await json_object(request, required=False)
        instruction = (body or {}).get("instruction", "").strip()
        if not instruction:
            raise HTTPException(400, "instruction is required")

        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            upload_id = find_source_upload_id(doc.current_content or "")
            if not upload_id:
                raise HTTPException(400, "Document is not linked to a source PDF")
            pdf_path = _locate_current_user_upload(request, upload_id, user)
            if not pdf_path:
                raise HTTPException(404, "Source PDF not found")

        settings = _load_vl_settings()
        vl_model = settings.get("vision_model", "")
        try:
            url, model_id, headers = _resolve_vl_model(vl_model, owner=user)
        except Exception as e:
            raise server_error("No vision model available", e, status=503) from e

        system_prompt = (
            "You analyze rendered PDF page images and propose values to fill in. "
            "For each blank line, box, underscore, or labeled space on the page that "
            "should be filled given the user's instruction, output one annotation. "
            "Coordinates are percentages (0-100) of the page width/height with the "
            "origin at top-left. Width/height should match the visible blank box. "
            "Return ONLY a JSON array, no prose, no markdown fences. Each entry: "
            '{"x": number, "y": number, "w": number, "h": number, "value": string}. '
            "If a region should not be filled, omit it. If nothing should be filled, "
            "return []."
        )

        all_annotations = []
        pdf_doc = fitz.open(pdf_path)
        try:
            for page_index in range(pdf_doc.page_count):
                page = pdf_doc[page_index]
                mat = fitz.Matrix(_PDF_RENDER_SCALE, _PDF_RENDER_SCALE)
                pix = page.get_pixmap(matrix=mat, alpha=False)
                png_bytes = pix.tobytes("png")
                b64 = base64.b64encode(png_bytes).decode("ascii")

                messages = [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": (
                                    f"User instruction:\n{instruction}\n\n"
                                    f"This is page {page_index + 1} of {pdf_doc.page_count}. "
                                    "Return JSON array of annotations to add to this page."
                                ),
                            },
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:image/png;base64,{b64}"},
                            },
                        ],
                    },
                ]
                try:
                    raw = await llm_call_async(
                        url, model_id, messages,
                        temperature=0.1, headers=headers,
                        **helper_call_kwargs(2000),
                    )
                except Exception as e:
                    logger.error(f"VL call failed on page {page_index + 1}: {e}")
                    continue

                raw = strip_helper_reply(raw)
                if raw.startswith("```"):
                    raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
                try:
                    parsed = json.loads(raw)
                except Exception:
                    logger.warning(f"AI fill: page {page_index + 1} returned non-JSON: {raw[:200]}")
                    continue
                if not isinstance(parsed, list):
                    continue
                for item in parsed:
                    if not isinstance(item, dict):
                        continue
                    try:
                        x = float(item.get("x", 0))
                        y = float(item.get("y", 0))
                        w = float(item.get("w", 0))
                        h = float(item.get("h", 0))
                        value = str(item.get("value", "") or "")
                    except Exception:
                        continue
                    if w <= 0.5 or h <= 0.3:
                        continue
                    x = max(0.0, min(99.0, x))
                    y = max(0.0, min(99.0, y))
                    w = max(0.5, min(100.0 - x, w))
                    h = max(0.3, min(100.0 - y, h))
                    if not value.strip():
                        continue
                    all_annotations.append({
                        "page": page_index + 1,
                        "x": round(x, 2),
                        "y": round(y, 2),
                        "w": round(w, 2),
                        "h": round(h, 2),
                        "value": value,
                    })
        finally:
            pdf_doc.close()

        return {"annotations": all_annotations}

    # ── GET /api/document/{doc_id}/render-pdf ─────────────────────────────────
    @router.get("/api/document/{doc_id}/render-pdf")
    @off_loop
    async def render_pdf(doc_id: str, request: Request):
        """Inline PDF preview filled with current values."""
        import base64
        import os
        import tempfile
        from fastapi.responses import FileResponse
        from starlette.background import BackgroundTask
        from src.documents.pdf_form_doc import (
            find_source_upload_id, parse_markdown_to_values, parse_markdown_annotations,
        )
        from src.documents.pdf_forms import fill_fields, stamp_annotations
        from core.database import Signature

        _to_unlink: list[str] = []
        def _cleanup_temps():
            for _p in _to_unlink:
                try:
                    os.unlink(_p)
                except FileNotFoundError:
                    pass
                except Exception as _e:
                    logger.warning(f"Could not unlink temp PDF {_p}: {_e}")

        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            upload_id = find_source_upload_id(doc.current_content or "")
            if not upload_id:
                raise HTTPException(400, "Document is not linked to a source PDF")
            pdf_path = _locate_current_user_upload(request, upload_id, user)
            if not pdf_path:
                raise HTTPException(404, f"Source PDF {upload_id} not found")

            _load_pdf_viewer_fitz()

            values = parse_markdown_to_values(doc.current_content or "")
            out_path = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False).name
            _to_unlink.append(out_path)
            try:
                fill_fields(pdf_path, out_path, values)
            except Exception as e:
                logger.error(f"render_pdf fill_fields failed for {doc_id}: {e}")
                _cleanup_temps()
                raise server_error("PDF render failed", e) from e

            annotations = parse_markdown_annotations(doc.current_content or "")
            if annotations:
                ann_sig_ids = [
                    a["value"][len("signature:"):].strip()
                    for a in annotations
                    if a.get("kind") == "signature"
                    and isinstance(a.get("value"), str)
                    and a["value"].startswith("signature:")
                ]
                ann_signature_pngs: dict[str, bytes] = {}
                if ann_sig_ids:
                    # SECURITY: owner filter; no stamping another user's signature ID.
                    _sig_q = db.query(Signature).filter(Signature.id.in_(ann_sig_ids))
                    if user:
                        _sig_q = _sig_q.filter(Signature.owner == user)
                    sig_rows = _sig_q.all()
                    for s in sig_rows:
                        try:
                            ann_signature_pngs[s.id] = base64.b64decode(s.data_png)
                        except Exception as e:
                            logger.warning(f"Bad annotation signature data for {s.id}: {e}")
                annotated_path = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False).name
                _to_unlink.append(annotated_path)
                try:
                    stamp_annotations(out_path, annotated_path, annotations, ann_signature_pngs)
                    out_path = annotated_path
                except Exception as e:
                    logger.error(f"stamp_annotations (render) failed for {doc_id}: {e}")

            return FileResponse(
                out_path,
                media_type="application/pdf",
                headers={"Content-Disposition": "inline"},
                background=BackgroundTask(_cleanup_temps),
            )

    # ── GET /api/document/{doc_id}/export-pdf ─────────────────────────────────
    @router.get("/api/document/{doc_id}/export-pdf")
    @off_loop
    async def export_pdf(doc_id: str, request: Request):
        """Stream filled PDF; signature fields hold `signature:<id>`."""
        import base64
        import os
        import tempfile
        from fastapi.responses import FileResponse
        from starlette.background import BackgroundTask
        from src.documents.pdf_form_doc import (
            find_source_upload_id, parse_markdown_to_values, load_field_schema, parse_markdown_annotations,
        )
        from src.documents.pdf_forms import fill_fields, stamp_signatures, stamp_annotations
        from core.database import Signature

        _to_unlink: list[str] = []
        def _cleanup_temps():
            for _p in _to_unlink:
                try:
                    os.unlink(_p)
                except FileNotFoundError:
                    pass
                except Exception as _e:
                    logger.warning(f"Could not unlink temp PDF {_p}: {_e}")

        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)

            upload_id = find_source_upload_id(doc.current_content or "")
            if not upload_id:
                raise HTTPException(400, "Document is not linked to a source PDF")

            pdf_path = _locate_current_user_upload(request, upload_id, user)
            if not pdf_path:
                raise HTTPException(404, f"Source PDF {upload_id} not found in uploads")

            schema = load_field_schema(pdf_path) or []
            sig_field_names = {f["name"] for f in schema if f.get("type") == "signature"}

            all_values = parse_markdown_to_values(doc.current_content or "")
            text_values: dict = {}
            sig_ids: dict[str, str] = {}
            for name, raw in all_values.items():
                if name in sig_field_names and isinstance(raw, str) and raw.startswith("signature:"):
                    sig_ids[name] = raw[len("signature:"):].strip()
                elif name not in sig_field_names:
                    text_values[name] = raw

            stamps: dict = {}
            if sig_ids:
                # SECURITY: owner filter, as render_pdf.
                _sig_q2 = db.query(Signature).filter(Signature.id.in_(list(sig_ids.values())))
                if user:
                    _sig_q2 = _sig_q2.filter(Signature.owner == user)
                rows = _sig_q2.all()
                by_id = {s.id: s for s in rows}
                for field_name, sid in sig_ids.items():
                    s = by_id.get(sid)
                    if not s:
                        continue
                    try:
                        stamps[field_name] = base64.b64decode(s.data_png)
                    except Exception as e:
                        logger.warning(f"Bad signature data for {sid}: {e}")

            filled_path = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False).name
            _to_unlink.append(filled_path)
            try:
                fill_fields(pdf_path, filled_path, text_values)
            except Exception as e:
                logger.error(f"fill_fields failed for doc {doc_id}: {e}")
                _cleanup_temps()
                raise server_error("PDF fill failed", e) from e

            out_path = filled_path
            if stamps:
                stamped_path = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False).name
                _to_unlink.append(stamped_path)
                try:
                    stamp_signatures(filled_path, stamped_path, stamps)
                    out_path = stamped_path
                except Exception as e:
                    logger.error(f"stamp_signatures failed for doc {doc_id}: {e}")

            annotations = parse_markdown_annotations(doc.current_content or "")
            if annotations:
                ann_sig_ids = [
                    a["value"][len("signature:"):].strip()
                    for a in annotations
                    if a.get("kind") == "signature"
                    and isinstance(a.get("value"), str)
                    and a["value"].startswith("signature:")
                ]
                ann_signature_pngs: dict[str, bytes] = {}
                if ann_sig_ids:
                    # SECURITY: owner filter; no stamping another user's signature ID.
                    _sig_q = db.query(Signature).filter(Signature.id.in_(ann_sig_ids))
                    if user:
                        _sig_q = _sig_q.filter(Signature.owner == user)
                    sig_rows = _sig_q.all()
                    for s in sig_rows:
                        try:
                            ann_signature_pngs[s.id] = base64.b64decode(s.data_png)
                        except Exception as e:
                            logger.warning(f"Bad annotation signature data for {s.id}: {e}")
                annotated_path = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False).name
                _to_unlink.append(annotated_path)
                try:
                    stamp_annotations(out_path, annotated_path, annotations, ann_signature_pngs)
                    out_path = annotated_path
                except Exception as e:
                    logger.error(f"stamp_annotations failed for doc {doc_id}: {e}")

            download_name = _slug(doc.title or "form") + "_annotated.pdf"
            return FileResponse(
                out_path,
                media_type="application/pdf",
                filename=download_name,
                background=BackgroundTask(_cleanup_temps),
            )

    # ── POST /api/document/{doc_id}/prepare-signed-reply ──────────────────────
    @router.post("/api/document/{doc_id}/prepare-signed-reply")
    @off_loop
    async def prepare_signed_reply(doc_id: str, request: Request):
        """Flatten PDF into COMPOSE_UPLOADS_DIR, return reply context; 400 without source_email_*."""
        import base64
        import tempfile
        import shutil
        import uuid as _uuid
        import email as _email_mod
        from src.documents.pdf_form_doc import (
            find_source_upload_id, parse_markdown_to_values, load_field_schema, parse_markdown_annotations,
        )
        from src.documents.pdf_forms import fill_fields, stamp_signatures, stamp_annotations
        from core.database import Signature
        from pathlib import Path as _Path
        _COMPOSE_DIR = _Path(MAIL_ATTACHMENTS_DIR) / "_compose"
        _COMPOSE_DIR.mkdir(parents=True, exist_ok=True)

        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)

            if not (doc.source_email_uid and doc.source_email_folder):
                raise HTTPException(400, "Document has no source email — cannot reply")

            upload_id = find_source_upload_id(doc.current_content or "")
            if not upload_id:
                raise HTTPException(400, "Document is not linked to a source PDF")
            pdf_path = _locate_current_user_upload(request, upload_id, user)
            if not pdf_path:
                raise HTTPException(404, f"Source PDF {upload_id} not found")

            schema = load_field_schema(pdf_path) or []
            sig_field_names = {f["name"] for f in schema if f.get("type") == "signature"}
            all_values = parse_markdown_to_values(doc.current_content or "")
            text_values: dict = {}
            sig_ids: dict[str, str] = {}
            for name, raw in all_values.items():
                if name in sig_field_names and isinstance(raw, str) and raw.startswith("signature:"):
                    sig_ids[name] = raw[len("signature:"):].strip()
                elif name not in sig_field_names:
                    text_values[name] = raw

            stamps: dict = {}
            if sig_ids:
                # SECURITY: owner filter, as render_pdf.
                _sig_q2 = db.query(Signature).filter(Signature.id.in_(list(sig_ids.values())))
                if user:
                    _sig_q2 = _sig_q2.filter(Signature.owner == user)
                rows = _sig_q2.all()
                by_id = {s.id: s for s in rows}
                for fname, sid in sig_ids.items():
                    s = by_id.get(sid)
                    if not s:
                        continue
                    try:
                        stamps[fname] = base64.b64decode(s.data_png)
                    except Exception:
                        pass

            import os
            _to_unlink: list[str] = []
            filled_path = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False).name
            _to_unlink.append(filled_path)
            fill_fields(pdf_path, filled_path, text_values)
            out_path = filled_path
            if stamps:
                stamped_path = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False).name
                _to_unlink.append(stamped_path)
                try:
                    stamp_signatures(filled_path, stamped_path, stamps)
                    out_path = stamped_path
                except Exception as e:
                    logger.warning(f"stamp_signatures failed for {doc_id}: {e}")

            annotations = parse_markdown_annotations(doc.current_content or "")
            if annotations:
                ann_sig_ids = [
                    a["value"][len("signature:"):].strip()
                    for a in annotations
                    if a.get("kind") == "signature"
                    and isinstance(a.get("value"), str)
                    and a["value"].startswith("signature:")
                ]
                ann_signature_pngs: dict[str, bytes] = {}
                if ann_sig_ids:
                    # SECURITY: owner filter; no stamping another user's signature ID.
                    _sig_q = db.query(Signature).filter(Signature.id.in_(ann_sig_ids))
                    if user:
                        _sig_q = _sig_q.filter(Signature.owner == user)
                    sig_rows = _sig_q.all()
                    for s in sig_rows:
                        try:
                            ann_signature_pngs[s.id] = base64.b64decode(s.data_png)
                        except Exception:
                            pass
                annotated_path = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False).name
                _to_unlink.append(annotated_path)
                try:
                    stamp_annotations(out_path, annotated_path, annotations, ann_signature_pngs)
                    out_path = annotated_path
                except Exception as e:
                    logger.warning(f"stamp_annotations failed for {doc_id}: {e}")

            filename = _slug(doc.title or "signed") + "_signed.pdf"
            token = f"{_uuid.uuid4().hex}_{filename}"
            dest = _COMPOSE_DIR / token
            shutil.copyfile(out_path, str(dest))
            for _p in _to_unlink:
                try:
                    os.unlink(_p)
                except FileNotFoundError:
                    pass
                except Exception as _e:
                    logger.warning(f"Could not unlink temp PDF {_p}: {_e}")

            try:
                from src.mail.routes import _imap, _decode_header
                from src.mail.route_helpers import _q
            except Exception:
                _imap = None
                _decode_header = lambda x: x or ""
                _q = lambda x: x or ""

            to_addr = ""
            from_name = ""
            subject = ""
            in_reply_to = doc.source_email_message_id or ""
            references = in_reply_to
            if _imap:
                try:
                    with _imap(doc.source_email_account_id or None) as conn:
                        conn.select(_q(doc.source_email_folder), readonly=True)
                        status, data = conn.fetch(doc.source_email_uid.encode(), "(RFC822.HEADER)")
                    if status == "OK" and data and data[0]:
                        raw_hdr = data[0][1]
                        m = _email_mod.message_from_bytes(raw_hdr)
                        sender = _decode_header(m.get("From", ""))
                        from_name, to_addr = _email_mod.utils.parseaddr(sender)
                        if not to_addr:
                            to_addr = sender
                        subject = _decode_header(m.get("Subject", "") or "")
                        if subject and not subject.lower().startswith("re:"):
                            subject = "Re: " + subject
                        msg_refs = (m.get("References") or "").strip()
                        msg_in_reply = (m.get("Message-ID") or "").strip() or in_reply_to
                        in_reply_to = msg_in_reply
                        references = (msg_refs + " " + msg_in_reply).strip() if msg_refs else msg_in_reply
                except Exception as e:
                    logger.warning(f"prepare-signed-reply header fetch failed: {e}")

            return {
                "ok": True,
                "attachment": {
                    "token": token,
                    "filename": filename,
                    "size": dest.stat().st_size,
                },
                "reply": {
                    "to": to_addr,
                    "to_name": from_name,
                    "subject": subject,
                    "in_reply_to": in_reply_to,
                    "references": references,
                    "account_id": doc.source_email_account_id or None,
                    "source_uid": doc.source_email_uid,
                    "source_folder": doc.source_email_folder,
                    "source_message_id": doc.source_email_message_id,
                },
            }

    return router
