"""LaTeX export routes. ``GET /api/latex/themes`` (catalogue with thumbnails and the settings defaults) and
``POST /api/document/{doc_id}/export-latex`` (zip: .tex tree + theme files + typeset PDF when the sandbox
can run TeX). The editor sends its rendered HTML (diagrams as PNG); without it the stored content is used."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from src import constants as C
from core.database import Document, SessionLocal

logger = logging.getLogger(__name__)


def setup_latex_routes() -> APIRouter:
    router = APIRouter()

    @router.get("/api/latex/themes")
    async def latex_themes(request: Request) -> Dict[str, Any]:
        from core.deps import require_privilege
        from src.documents.latex import job, themes
        require_privilege(request, "can_use_documents")
        out = await asyncio.to_thread(themes.catalogue)
        out["sandbox"] = job.sandbox_ready()
        return out

    @router.post("/api/document/{doc_id}/export-latex")
    async def export_latex(request: Request, doc_id: str):
        from core.deps import require_privilege
        from src.documents import docx_export
        from src.documents.extras import embed_export_images, normalize_pdf_options
        from src.documents.latex import export as latex_export
        from src.documents.latex.themes import ThemeError
        from src.documents.office_convert import status_job
        from src.documents.routes.helpers import _verify_doc_owner
        from core.text_keys import safe_name

        user = require_privilege(request, "can_use_documents")
        raw = await request.body()
        if len(raw) > C.DOC_DOCX_MAX_HTML_BYTES:
            raise HTTPException(413, "The document is too large to export")
        try:
            body = json.loads(raw or b"{}")
        except ValueError as exc:
            raise HTTPException(400, "Invalid JSON") from exc
        if not isinstance(body, dict):
            raise HTTPException(400, "Invalid JSON")
        with SessionLocal() as db:
            doc = db.query(Document).filter(Document.id == doc_id).first()
            if not doc or not doc.is_active:
                raise HTTPException(404, "Document not found")
            _verify_doc_owner(db, doc, user)
            title = (doc.title or "document").strip() or "document"
            doc_owner = doc.owner
            db.expunge(doc)
        opts = normalize_pdf_options(body.get("page_size") or "A4", None, "portrait")
        cover = await asyncio.to_thread(docx_export.research_cover, doc_owner, doc)

        def _images(html_text: str) -> str:
            return embed_export_images(doc_owner, html_text, page_size=opts["page_size"], margin_mm=20,
                                       orientation="portrait",
                                       max_height_mm=C.DOC_EXPORT_RESEARCH_FIGURE_MAX_MM if cover else None)
        html_in = str(body.get("html") or "")
        stem = safe_name(title, "document")
        with status_job(user, f"{stem}-latex.zip", base=C.DOC_JOB_LABELS["export"], rid=f"latex-{doc_id}",
                        href=f"#document-{doc_id}"):
            if html_in:
                src_html = await asyncio.to_thread(_images, html_in)
            else:
                src_html = await asyncio.to_thread(latex_export.source_html, doc, _images)
            try:
                exp = await asyncio.to_thread(
                    latex_export.build_tree, title, src_html, cover=cover, theme=body.get("theme"),
                    variation=body.get("variation"), accent=body.get("accent"), ink=body.get("ink"),
                    paper="letter" if opts["page_size"] == "Letter" else "a4")
            except ThemeError as exc:
                raise HTTPException(400, str(exc)) from exc
            got = await latex_export.export_zip(exp, stem)
        return Response(content=got["data"], media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="{stem}-latex.zip"',
            "X-Outis-Latex-Pdf": str(got["pdf"]), "X-Outis-Latex-Theme": f"{exp.theme}/{exp.variation}"})

    return router
