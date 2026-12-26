"""Agent document export (UI export code) and text diff."""
from __future__ import annotations

import io
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

EXPORT_FORMATS = ("docx", "pdf", "md", "html", "latex")
EXPORT_DESTS = ("workspace", "attachment")


class ExportError(Exception):
    pass


def safe_name(title: str) -> str:
    from core.text_keys import safe_name as _safe
    return _safe(title, "document")


# ── trust ─────────────────────────────────────────────────────────────────

def version_level(db, doc, number: int) -> str:
    """Wiki trust level of ``doc`` as it read at version ``number``."""
    from core.database import DocumentVersion
    from src.documents import wiki as dw
    from src.trust import review as trust_review
    from src.vault import trust as vault_trust
    rows = (db.query(DocumentVersion.source, DocumentVersion.version_number)
            .filter(DocumentVersion.document_id == doc.id, DocumentVersion.version_number <= int(number))
            .order_by(DocumentVersion.version_number.desc()).limit(dw.AGENT_TRUST_LOOKBACK + 1).all())
    if not rows:
        return vault_trust.UNKNOWN
    level = dw._doc_trust_level(db, doc, rows)
    if not vault_trust.is_trusted(level) and trust_review.document_version_marked(db, doc, rows[0][1]):
        return vault_trust.USER
    return level


def provenance(levels: List[str]) -> Dict[str, Any]:
    """Result flags for text at ``levels`` (same rule as document reads)."""
    from src.vault import trust as vault_trust
    if levels and all(vault_trust.is_trusted(level) for level in levels):
        return {"own_data_result": True}
    if vault_trust.GENERATED in levels or vault_trust.AGENT_TAINTED in levels:
        return {"untrusted_content": True}
    return {}


# ── text views ────────────────────────────────────────────────────────────

def _no_store_run(owner, title, trusted):
    """wiki converter run that copies no images."""
    from src.documents.wiki import _Run

    class Run(_Run):
        def store(self, data, ext, kind):  # noqa: ARG002
            return None
    return Run(owner=owner, title=title, trusted=trusted)


def markdown_of(owner: Optional[str], title: str, language: str, content: str, *, trusted: bool) -> str:
    """Markdown view of document text (UI 'Export Markdown'); no side effects."""
    from src.documents import wiki as dw
    from src.tools.impl.document_tools import _strip_pdf_editor_markers
    fmt = dw.detect_format(language, content)
    if fmt == "pdf":
        return _strip_pdf_editor_markers(content) + "\n"
    run = _no_store_run(owner, title, trusted)
    if fmt == "docx":
        return dw.markdown_pass(run, dw._DOCX_MARK.sub("", content))
    if fmt == "html":
        return dw._tidy(dw._Html(run).convert(content))
    if fmt == "markdown":
        return content if content.endswith("\n") else content + "\n"
    _fmt, body = dw.convert(dw.Source(id="", title=title, language=language, content=content, trust=""), run)
    return body


def diff_view(owner: Optional[str], title: str, language: str, content: str) -> str:
    """Text a diff compares: Markdown for rich / HTML / PDF documents, else as stored."""
    from src.documents import wiki as dw
    if dw.detect_format(language, content) in ("html", "pdf", "docx"):
        return markdown_of(owner, title, language, content, trusted=False)
    return content


# ── export ────────────────────────────────────────────────────────────────

async def render_export(doc, fmt: str, *, trusted: bool, remote_images: bool, theme: Optional[str] = None,
                        variation: Optional[str] = None, info: Optional[Dict[str, Any]] = None) -> Tuple[bytes, str]:
    """(bytes, file name) for ``doc`` as ``fmt``; same builders as the editor export. ``latex``: zip of the LaTeX
    tree + typeset PDF (``theme`` / ``variation``, blank = settings default); ``info`` gets pdf state + choice."""
    import asyncio
    from src.constants import DOC_DOCX_MAX_HTML_BYTES, DOC_EXPORT_RESEARCH_FIGURE_MAX_MM
    from src.documents import docx_export, office_convert
    from src.documents.comments import _render_body
    from src.documents.extras import embed_export_images, normalize_pdf_options, pdf_html_document
    if fmt not in EXPORT_FORMATS:
        raise ExportError(f"format is one of {', '.join(EXPORT_FORMATS)}")
    title = (doc.title or "document").strip() or "document"
    name = f"{safe_name(title)}.{fmt}"
    owner = doc.owner
    content = doc.current_content or ""
    if len(content.encode("utf-8", errors="ignore")) > DOC_DOCX_MAX_HTML_BYTES:
        raise ExportError("The document is too large to export")
    if fmt == "md":
        text = await asyncio.to_thread(markdown_of, owner, title, doc.language or "", content, trusted=trusted)
        return text.encode("utf-8"), name
    opts = normalize_pdf_options("A4", None, "portrait")
    cover = await asyncio.to_thread(docx_export.research_cover, owner, doc)

    def _images(html_text: str) -> str:
        return embed_export_images(
            owner, html_text, page_size=opts["page_size"], margin_mm=opts["margin_mm"],
            orientation=opts["orientation"], remote=remote_images,
            max_height_mm=DOC_EXPORT_RESEARCH_FIGURE_MAX_MM if cover is not None else None)
    body_html = await asyncio.to_thread(_render_body, doc, images=_images)
    if fmt == "latex":
        from src.documents.latex import export as latex_export
        from src.documents.latex.themes import ThemeError
        src_html = await asyncio.to_thread(latex_export.source_html, doc, _images)
        try:
            exp = await asyncio.to_thread(latex_export.build_tree, title, src_html, cover=cover, theme=theme,
                                          variation=variation)
        except ThemeError as exc:
            raise ExportError(str(exc)) from exc
        stem = safe_name(title)
        got = await latex_export.export_zip(exp, stem)
        if info is not None:
            info.update(pdf=got["pdf"], theme=exp.theme, variation=exp.variation, note=latex_export.pdf_note(got["pdf"]))
        return got["data"], f"{stem}-latex.zip"
    if fmt == "html":
        page = pdf_html_document(title, body_html, page_size=opts["page_size"], margin_mm=opts["margin_mm"],
                                 orientation=opts["orientation"], research=cover)
        return page.encode("utf-8"), name
    from src.documents.latex.typeset import typeset_html
    body_html, _math = await typeset_html(body_html)
    data = await docx_export.html_to_docx(title, body_html, page_size=opts["page_size"],
                                          margin_mm=opts["margin_mm"], orientation=opts["orientation"],
                                          cover=cover)
    if fmt == "docx":
        return data, name
    try:
        return await docx_export.docx_to_pdf(data), name
    except office_convert.OfficeConvertError as exc:
        raise ExportError(f"PDF conversion failed: {exc}") from exc


def _free_path(path: str) -> str:
    stem, ext = os.path.splitext(path)
    for n in range(1, 1000):
        if not os.path.lexists(path):
            return path
        path = f"{stem}-{n}{ext}"
    raise ExportError("no free file name; pass another path")


def _same_file(path: str, sha256: str) -> bool:
    """A regular file (no link) whose bytes hash to ``sha256``."""
    import hashlib
    if not sha256 or os.path.islink(path) or not os.path.isfile(path):
        return False
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest() == sha256


def save_to_workspace(raw_path: str, default_rel: str, data: bytes, *, owner: Optional[str],
                      outside: bool, label: str, replace_sha256: str = "") -> str:
    """Write new file (never overwrites, except a file whose bytes hash to ``replace_sha256``: the earlier copy
    of the same item, replaced in place); returns /workspace display path."""
    from src.constants import AGENT_WORKSPACE_DIR
    from src.tools.execution import _display_tool_path, _resolve_tool_path, get_active_workspace
    from src.workspace import files as ws_files
    if raw_path:
        path = _resolve_tool_path(raw_path)
    else:
        path = _resolve_tool_path(default_rel if get_active_workspace()
                                  else os.path.join(AGENT_WORKSPACE_DIR, default_rel))
    folder = os.path.dirname(path)
    made = [] if os.path.isdir(folder) else [folder]
    os.makedirs(folder, exist_ok=True)
    if _same_file(path, replace_sha256):
        tmp = f"{path}.{os.getpid()}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    else:
        path = _free_path(path)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
    ws_files.share_agent_written([path], made_dirs=made)
    if outside:
        ws_files.mark_tool_output_outside(owner, path, label)
    else:
        ws_files.mark_agent_written(owner, [path])
    return _display_tool_path(path)


def save_as_attachment(data: bytes, name: str, *, owner: Optional[str], session_id: Optional[str],
                       outside: bool) -> Dict[str, Any]:
    """Store as chat upload (download link); outside text keeps the outside mark."""
    from starlette.datastructures import UploadFile
    from src.tools.utils import get_upload_handler
    handler = get_upload_handler()
    if handler is None:
        raise ExportError("uploads are not available")
    extra = {}
    if outside:
        from src.trust import upload_trust
        extra["trust"] = upload_trust.OUTSIDE
    try:
        meta = handler.save_upload(UploadFile(io.BytesIO(data), filename=name), "agent", owner=owner, **extra)
    except Exception as exc:
        raise ExportError(str(getattr(exc, "detail", "") or exc)) from exc
    if session_id:
        from src.workspace.files import place_chat_upload
        place_chat_upload(owner, session_id, meta["id"], handler)
    return {"id": meta["id"], "name": meta.get("original_name") or meta.get("name") or name,
            "url": f"/api/upload/{meta['id']}", "size": meta.get("size")}


# ── diff ──────────────────────────────────────────────────────────────────
