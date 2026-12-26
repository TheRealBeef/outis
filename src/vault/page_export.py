"""One wiki page as Word / PDF through the Documents export pipeline (Markdown -> sanitised HTML ->
``docx_export.build_docx`` -> LibreOffice PDF)."""
from __future__ import annotations

import asyncio
import html
import os
import re
from typing import Tuple

from src.vault import store as vs
from src.vault.store import VaultError

FORMATS = ("docx", "pdf")
_EMBED = re.compile(r"!\[\[([^\[\]\n]+?)\]\]")
_LINK = re.compile(r"(?<!!)\[\[([^\[\]\n]+?)\]\]")
_BLOCK_ID = re.compile(r"[ \t]+\^[A-Za-z0-9][A-Za-z0-9-]*[ \t]*$", re.M)
_CALLOUT = re.compile(r"^(\s*>\s?)\[!([\w-]+)\][+-]?[ \t]*(.*)$", re.M)


class ExportError(Exception):
    """Export refused or failed; ``status`` for the route."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _link_text(raw: str) -> str:
    target, heading, alias = vs.split_link(raw)
    if alias:
        return alias
    if heading and not heading.startswith("^"):
        return f"{target} › {heading}" if target else heading
    return target or heading


def page_markdown(owner, body: str) -> str:
    """Wiki Markdown as plain Markdown: images embedded as files, links as their text, block ids dropped."""
    from src.vault import extras as vx

    def embed(m: "re.Match[str]") -> str:
        raw = m.group(1)
        target, _heading, alias = vs.split_link(raw)
        ext = os.path.splitext(target)[1].lower()
        rel = vx.find_file(owner, target) if ext in vx.IMAGE_TYPES else None
        if rel:
            return f'<img src="{html.escape(vx.file_url(rel))}" alt="{html.escape(alias or target)}">'
        return f"*{_link_text(raw)}*"

    text = _EMBED.sub(embed, body or "")
    text = _LINK.sub(lambda m: _link_text(m.group(1)), text)
    text = _BLOCK_ID.sub("", text)
    return _CALLOUT.sub(lambda m: f"{m.group(1)}**{m.group(3) or m.group(2).title()}**", text)


def page_html(owner, title: str, body: str) -> str:
    import markdown as _md
    from src.documents.extras import sanitize_for_pdf
    md = page_markdown(owner, body)
    rendered = _md.markdown(md, extensions=["extra", "sane_lists"])
    if not re.match(r"\s*#\s", md):
        rendered = f"<h1>{html.escape(title)}</h1>\n{rendered}"
    return sanitize_for_pdf(rendered)


async def export_page(owner, rel: str, fmt: str) -> Tuple[bytes, str, str]:
    """(bytes, file name, media type) of the page at ``rel`` as ``fmt``."""
    from src.constants import DOC_DOCX_MAX_HTML_BYTES
    from src.documents import docx_export, office_convert
    from src.documents.extras import embed_export_images, normalize_pdf_options
    from core.text_keys import safe_name
    if fmt not in FORMATS:
        raise ExportError(f"format is one of {', '.join(FORMATS)}")
    root = vs.owner_root(owner)
    try:
        path = vs.find_existing(root, rel)
        text = path.read_text(encoding="utf-8")
    except (OSError, VaultError) as exc:
        raise ExportError("Page not found", 404) from exc
    if len(text.encode("utf-8", errors="ignore")) > DOC_DOCX_MAX_HTML_BYTES:
        raise ExportError("The page is too large to export", 413)
    title = path.stem
    body = vs.split_frontmatter(text)[1]
    opts = normalize_pdf_options("A4", None, "portrait")
    body_html = await asyncio.to_thread(page_html, owner, title, body)
    body_html = await asyncio.to_thread(embed_export_images, owner, body_html, page_size=opts["page_size"],
                                        margin_mm=opts["margin_mm"], orientation=opts["orientation"],
                                        remote=False)
    data = await docx_export.html_to_docx(title, body_html, page_size=opts["page_size"],
                                          margin_mm=opts["margin_mm"], orientation=opts["orientation"])
    name = f"{safe_name(title, 'page')}.{fmt}"
    if fmt == "docx":
        return data, name, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    try:
        return await docx_export.docx_to_pdf(data), name, "application/pdf"
    except office_convert.OfficeConvertError as exc:
        raise ExportError(f"PDF conversion failed: {exc}", getattr(exc, "status", 503)) from exc
