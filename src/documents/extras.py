"""Document revisions, templates, search, server-side PDF."""
from __future__ import annotations

import html as _html
import json
import math
import os
import re
import threading
import time
import uuid
import zlib
from typing import Dict, List, Optional

from core.document_text import visible_text
from src.constants import (
    DOC_PDF_MARGIN_MM_DEFAULT, DOC_PDF_MARGIN_MM_RANGE, DOC_PDF_MAX_IMAGE_CHARS, DOC_PDF_PAGE_SIZES,
    DOC_SEARCH_SNIPPET_CHARS,
    DOC_TEMPLATE_MAX_CHARS, DOC_TEMPLATES_DIR, DOC_TEMPLATES_PER_OWNER,
)

# ── revisions ─────────────────────────────────────────────────────────────

_FNV_OFFSET = 0x811C9DC5
_FNV_PRIME = 0x01000193


def content_revision(text: Optional[str]) -> str:
    """``"c"`` + CRC-32 hex; matches static/js/documents/index.js."""
    return f"c{zlib.crc32((text or '').encode('utf-8')) & 0xFFFFFFFF:08x}"


def legacy_fnv_revision(text: Optional[str]) -> str:
    """Legacy FNV-1a revision (no prefix). Slow; mismatch path only."""
    h = _FNV_OFFSET
    for byte in (text or "").encode("utf-8"):
        h ^= byte
        h = (h * _FNV_PRIME) & 0xFFFFFFFF
    return f"{h:08x}"


_CRC_REVISION_RE = re.compile(r"c[0-9a-f]{8}")
_FNV_REVISION_RE = re.compile(r"[0-9a-f]{8}")


def revision_matches(base_revision: str, text: Optional[str]) -> bool:
    base = base_revision or ""
    if _CRC_REVISION_RE.fullmatch(base):
        return base == content_revision(text)
    if _FNV_REVISION_RE.fullmatch(base):
        return base == legacy_fnv_revision(text)
    return False


# ── visible text ──────────────────────────────────────────────────────────


# ── search ────────────────────────────────────────────────────────────────

def search_terms(query: str) -> List[str]:
    return [t for t in (query or "").lower().split() if t][:12]


def tag_hit(term: str, tags: Optional[List[str]]) -> bool:
    """``term`` prefixes one of item's tags."""
    from src.documents import item_tags
    return bool(item_tags.matching(term, list(tags or [])))


def score_document(title: str, text: str, terms: List[str], phrase: str,
                   tags: Optional[List[str]] = None) -> float:
    """0 when any term missing from title + visible text + tags."""
    if not terms:
        return 0.0
    t_low = (title or "").lower()
    b_low = (text or "").lower()
    score = 0.0
    for term in terms:
        in_title = t_low.count(term)
        in_body = b_low.count(term)
        in_tags = tag_hit(term, tags)
        if not in_title and not in_body and not in_tags:
            return 0.0
        score += 6.0 * min(in_title, 3) + 1.0 + math.log1p(in_body) + (6.0 if in_tags else 0.0)
    if len(terms) > 1 and phrase:
        if phrase in t_low:
            score += 8.0
        if phrase in b_low:
            score += 4.0 + math.log1p(b_low.count(phrase))
    if t_low.strip() == phrase:
        score += 10.0
    return score


def snippet(text: str, terms: List[str], width: int = DOC_SEARCH_SNIPPET_CHARS) -> str:
    """Window of ``text`` around first term hit."""
    low = (text or "").lower()
    hits = [low.find(t) for t in terms if low.find(t) >= 0]
    if not hits:
        return (text or "")[:width].strip()
    first = min(hits)
    start = max(0, first - width // 3)
    end = min(len(text), start + width)
    piece = text[start:end].replace("\n", " ").strip()
    return ("… " if start > 0 else "") + piece + (" …" if end < len(text) else "")


# ── templates ─────────────────────────────────────────────────────────────

BUILTIN_TEMPLATES: List[Dict[str, str]] = [
    {
        "id": "builtin:meeting-notes",
        "title": "Meeting notes",
        "language": "markdown",
        "content": (
            "# Meeting notes\n\n**Date:** \n**Attendees:** \n\n## Agenda\n\n1. \n\n"
            "## Notes\n\n- \n\n## Decisions\n\n- \n\n## Action items\n\n- [ ] Who — what — by when\n"
        ),
    },
    {
        "id": "builtin:project-brief",
        "title": "Project brief",
        "language": "markdown",
        "content": (
            "# Project brief\n\n## Goal\n\n\n## Background\n\n\n## Scope\n\n**In:** \n\n**Out:** \n\n"
            "## Milestones\n\n| Milestone | Date | Owner |\n| --- | --- | --- |\n|  |  |  |\n\n"
            "## Risks\n\n- \n\n## Open questions\n\n- \n"
        ),
    },
    {
        "id": "builtin:weekly-report",
        "title": "Weekly report",
        "language": "markdown",
        "content": (
            "# Weekly report — week of \n\n## Done\n\n- \n\n## In progress\n\n- \n\n"
            "## Blocked\n\n- \n\n## Next week\n\n- \n"
        ),
    },
    {
        "id": "builtin:letter",
        "title": "Letter",
        "language": "richtext",
        "content": (
            "<p>Your name<br>Street<br>City</p><p>Date</p><p>Recipient<br>Street<br>City</p>"
            "<p><strong>Subject:</strong> </p><p>Dear ,</p><p></p><p>Kind regards,</p><p>Your name</p>"
        ),
    },
]

_TEMPLATES_LOCK = threading.Lock()


def _owner_key(owner: Optional[str]) -> str:
    return owner or ""


def _owner_file(owner: Optional[str]) -> str:
    import hashlib
    digest = hashlib.sha256(_owner_key(owner).encode("utf-8")).hexdigest()[:32]
    return os.path.join(DOC_TEMPLATES_DIR, f"{digest}.json")


def _load_owner_locked(owner: Optional[str]) -> list:
    from core.json_store import read_json
    return [t for t in read_json(_owner_file(owner), list) if isinstance(t, dict) and t.get("id")]


def _save_owner_locked(owner: Optional[str], items: list) -> None:
    from core.json_store import write_json
    write_json(_owner_file(owner), items)


def list_templates(owner: Optional[str]) -> List[Dict[str, object]]:
    """Owner's templates + built-ins, ``preview`` not content."""
    with _TEMPLATES_LOCK:
        mine = _load_owner_locked(owner)
    rows = [{**t, "builtin": False} for t in mine] + [{**t, "builtin": True} for t in BUILTIN_TEMPLATES]
    return [{
        "id": t["id"], "title": t.get("title") or "Template", "language": t.get("language") or "markdown",
        "builtin": t["builtin"], "created_at": t.get("created_at"),
        "preview": visible_text(str(t.get("content") or ""))[:300],
    } for t in rows]


def get_template(owner: Optional[str], template_id: str) -> Optional[Dict[str, object]]:
    for t in BUILTIN_TEMPLATES:
        if t["id"] == template_id:
            return {**t, "builtin": True}
    with _TEMPLATES_LOCK:
        for t in _load_owner_locked(owner):
            if t.get("id") == template_id:
                return {**t, "builtin": False}
    return None


class TemplateError(ValueError):
    pass


def save_template(owner: Optional[str], title: str, language: str, content: str) -> Dict[str, object]:
    title = (title or "").strip()[:200] or "Template"
    content = content or ""
    if len(content) > DOC_TEMPLATE_MAX_CHARS:
        raise TemplateError("This document is too large to save as a template")
    item = {
        "id": f"tpl_{uuid.uuid4().hex[:16]}",
        "title": title,
        "language": (language or "markdown")[:40],
        "content": content,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with _TEMPLATES_LOCK:
        mine = _load_owner_locked(owner)
        if len(mine) >= DOC_TEMPLATES_PER_OWNER:
            raise TemplateError(f"You can keep at most {DOC_TEMPLATES_PER_OWNER} templates; delete one first")
        mine.insert(0, item)
        _save_owner_locked(owner, mine)
    return {**item, "builtin": False}


def delete_template(owner: Optional[str], template_id: str) -> bool:
    with _TEMPLATES_LOCK:
        mine = _load_owner_locked(owner)
        kept = [t for t in mine if t.get("id") != template_id]
        if len(kept) == len(mine):
            return False
        _save_owner_locked(owner, kept)
    return True


# ── server-side PDF ───────────────────────────────────────────────────────

_PDF_TAGS = {
    "a", "abbr", "b", "blockquote", "br", "caption", "code", "col", "colgroup", "dd", "del",
    "div", "dl", "dt", "em", "figcaption", "figure", "h1", "h2", "h3", "h4", "h5", "h6", "hr",
    "i", "img", "ins", "kbd", "li", "mark", "ol", "p", "pre", "s", "small", "span", "strong",
    "sub", "sup", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "u", "ul",
}
_PDF_ATTRS = {
    "*": {"class", "style", "colspan", "rowspan", "align"},
    "a": {"href", "title"},
    "img": {"src", "alt", "width", "height", "title"},
    "li": {"data-checked"},
}
_PDF_STYLE_PROPS = {
    "color", "background-color", "text-align", "font-weight", "font-style", "font-size",
    "text-decoration", "vertical-align", "width", "height", "margin-left", "padding-left",
}
_UNSAFE_STYLE_RE = re.compile(r"url\s*\(|@import|expression|image-set|\\|/\*|<|>", re.I)
_RASTER_DATA_RE = re.compile(r"^data:image/(?:png|jpe?g|gif|webp);base64,[A-Za-z0-9+/=\s]+$", re.I)

_BASE_PDF_CSS = (
    "body{font-family:'DejaVu Sans','Liberation Sans',Arial,sans-serif;font-size:11pt;"
    "line-height:1.5;color:#000;background:#fff;margin:0}"
    "img{max-width:100%;height:auto}"
    "img.richtext-image{display:block;max-width:100%;height:auto;margin:1em 0}"
    "figure.richtext-image{max-width:100%;margin:1em 0}"
    "figure.richtext-image .richtext-image-caption{margin-top:.45em;color:#6b7280;font-size:.84em;text-align:center}"
    "img.richtext-image-size-100{width:100%}img.richtext-image-size-60{width:60%}img.richtext-image-size-35{width:35%}"
    "img.richtext-image-align-left{margin-left:0;margin-right:auto}"
    "img.richtext-image-align-center{margin-left:auto;margin-right:auto}"
    "img.richtext-image-align-right{margin-left:auto;margin-right:0}"
    "table{width:100%;border-collapse:collapse;margin:1em 0}"
    "th,td{border:1px solid #c9ced6;padding:5px 7px;vertical-align:top}"
    "th{background:#f1f3f5;text-align:left}"
    "blockquote{margin:1em 0;padding-left:1em;border-left:3px solid #c9ced6;color:#4b5563}"
    "pre{white-space:pre-wrap;background:#f5f6f8;padding:8px;font-family:'DejaVu Sans Mono',monospace;font-size:9.5pt}"
    "code{font-family:'DejaVu Sans Mono',monospace;font-size:.92em}"
    "hr{border:0;border-top:1px solid #c9ced6;margin:1.25em 0}"
    "hr.richtext-page-break{page-break-after:always;border:0;margin:0}"
    "ul.rich-checklist{list-style:none;padding-left:1.8em}"
    "ul.rich-checklist>li[data-checked=\"true\"]{color:#6b7280;text-decoration:line-through}"
)


def _pdf_attr_filter(tag: str, attr: str, value: str) -> Optional[str]:
    """PDF HTML may name no resource converter would load."""
    value = value or ""
    if attr == "src":
        if len(value) <= DOC_PDF_MAX_IMAGE_CHARS and _RASTER_DATA_RE.match(value.strip()):
            return value.strip()
        return None
    if attr == "href":
        return value if re.match(r"^(https?:|mailto:|#)", value.strip(), re.I) else None
    if attr == "style":
        return None if _UNSAFE_STYLE_RE.search(value) else value
    return value


def sanitize_for_pdf(body_html: str) -> str:
    import nh3
    return nh3.clean(
        body_html or "",
        tags=_PDF_TAGS,
        clean_content_tags={"script", "style", "iframe", "object", "embed", "svg", "math",
                            "template", "noscript", "frame", "frameset", "link", "meta", "base"},
        attributes=_PDF_ATTRS,
        attribute_filter=_pdf_attr_filter,
        filter_style_properties=_PDF_STYLE_PROPS,
        url_schemes={"http", "https", "mailto", "data"},
        link_rel=None,
    )


def normalize_pdf_options(page_size: str, margin_mm, orientation: str) -> Dict[str, object]:
    size = page_size if page_size in DOC_PDF_PAGE_SIZES else "A4"
    lo, hi = DOC_PDF_MARGIN_MM_RANGE
    try:
        margin = int(float(margin_mm))
    except (TypeError, ValueError):
        margin = DOC_PDF_MARGIN_MM_DEFAULT
    margin = max(lo, min(hi, margin))
    orient = "landscape" if str(orientation).lower() == "landscape" else "portrait"
    return {"page_size": size, "margin_mm": margin, "orientation": orient}


def pdf_html_document(title: str, body_html: str, *, page_size: str, margin_mm: int,
                      orientation: str, research: Optional[Dict[str, str]] = None) -> str:
    """Converter HTML: server-built CSS + sanitized body."""
    if page_size not in DOC_PDF_PAGE_SIZES:
        page_size = "A4"
    w, h = DOC_PDF_PAGE_SIZES[page_size]
    if orientation == "landscape":
        w, h = h, w
    page = f"@page{{size:{w}mm {h}mm;margin:{int(margin_mm)}mm}}"
    css = page + _BASE_PDF_CSS
    body = sanitize_for_pdf(body_html)
    if research is not None:
        from src.research import doc_look as research_doc_look
        css += research_doc_look.research_css(research_doc_look.PAPER)
        body = sanitize_for_pdf(research_doc_look.for_print(body, research))
    return (
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
        f"<title>{_html.escape(title or 'document')}</title><style>{css}</style></head>"
        f"<body>{body}</body></html>"
    )


# ── export images ─────────────────────────────────────────────────────────
# Each <img> inlined via owner-checked reader. Local file paths never read. Explicit size: LibreOffice ignores
# max-width.

_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.I)
_ATTR_RE = re.compile(r"""\s([A-Za-z_:][-A-Za-z0-9_:.]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?""")
_UPLOAD_PATH_RE = re.compile(r"^/api/upload/([^/?#]+)$")
_RESEARCH_PATH_RE = re.compile(r"^/api/research/projects/([A-Za-z0-9-]{1,128})/images/([0-9a-f]{32}\.(?:jpg|png|webp))$")
_PROJECT_PATH_RE = re.compile(r"^/api/projects/([^/]+)/files/(.+)$")
_DATA_URI_RE = re.compile(r"^data:(image/[A-Za-z0-9.+-]+)?(;[^,]*)?,(.*)$", re.I | re.S)
_SIZE_CLASS_RE = re.compile(r"\brichtext-image-size-(\d{1,3})\b")
_STYLE_WIDTH_RE = re.compile(r"(?:^|;)\s*width\s*:\s*([\d.]+)\s*(px|%)", re.I)
_KEEP_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "GIF": "image/gif"}


def _read_capped_file(path) -> Optional[bytes]:
    from src.constants import DOC_EXPORT_IMAGE_MAX_BYTES
    try:
        with open(path, "rb") as fh:
            data = fh.read(DOC_EXPORT_IMAGE_MAX_BYTES + 1)
    except OSError:
        return None
    return data if 0 < len(data) <= DOC_EXPORT_IMAGE_MAX_BYTES else None


def _upload_image_bytes(owner: Optional[str], upload_id: str) -> Optional[bytes]:
    from src.tools.utils import get_upload_handler
    handler = get_upload_handler()
    if handler is None or not handler.validate_upload_id(upload_id):
        return None
    try:
        info = handler.resolve_upload(upload_id, owner=owner or None, allow_admin=False)
    except Exception:
        return None
    path = (info or {}).get("path") if isinstance(info, dict) else None
    return _read_capped_file(path) if path else None


def _vault_image_bytes(owner: Optional[str], rel: str) -> Optional[bytes]:
    from src.vault import extras as vault_extras
    try:
        path, media = vault_extras.file_for(owner or None, rel)
    except Exception:
        return None
    return _read_capped_file(path) if str(media).startswith("image/") else None


def _research_image_bytes(owner: Optional[str], pid: str, name: str) -> Optional[bytes]:
    from core.database import ResearchProject, SessionLocal
    from src.research import images as research_images
    from src.research.store import _owner as research_owner
    with SessionLocal() as db:
        row = db.query(ResearchProject.owner).filter(ResearchProject.id == pid).first()
    if row is not None and row[0] != research_owner(owner):
        return None
    path = research_images.image_file(owner, pid, name)
    return _read_capped_file(path) if path else None


def _project_image_bytes(owner: Optional[str], pid: str, rel: str) -> Optional[bytes]:
    from src.projects import store as projects
    try:
        path, _rel = projects.file_path(owner or None, pid, rel)
    except Exception:
        return None
    if projects.file_kind(path.name) != "image" or path.is_symlink():
        return None
    return _read_capped_file(path)


def _workspace_image_bytes(owner: Optional[str], rel: str, session_id: Optional[str]) -> Optional[bytes]:
    from src.workspace import files as wf
    from src.constants import DOC_EXPORT_IMAGE_MAX_BYTES
    from src.projects.store import file_kind
    try:
        root = wf.resolve_root(owner or "", session_id=session_id or None)
        fh, size, file, _rel = wf.open_file(root, rel)
    except Exception:
        return None
    try:
        if file_kind(file.name) != "image" or not 0 < size <= DOC_EXPORT_IMAGE_MAX_BYTES:
            return None
        return fh.read(DOC_EXPORT_IMAGE_MAX_BYTES + 1)
    except OSError:
        return None
    finally:
        fh.close()


def _remote_image_bytes(url: str) -> Optional[bytes]:
    from src.constants import (DOC_EXPORT_IMAGE_FETCH_DEADLINE, DOC_EXPORT_IMAGE_FETCH_TIMEOUT,
                               DOC_EXPORT_IMAGE_MAX_BYTES)
    from src.trust.outbound_fetch import _get_public_url
    try:
        resp = _get_public_url(
            url, {"User-Agent": "Outis-export/1.0",
                  "Accept": "image/png,image/jpeg,image/webp,image/gif;q=0.9,*/*;q=0.1"},
            DOC_EXPORT_IMAGE_FETCH_TIMEOUT, max_redirects=3, max_bytes=DOC_EXPORT_IMAGE_MAX_BYTES,
            deadline_seconds=DOC_EXPORT_IMAGE_FETCH_DEADLINE)
    except Exception:
        return None
    if resp.status_code != 200 or resp.truncated or not resp.content:
        return None
    return resp.content


def _data_uri_bytes(src: str) -> Optional[bytes]:
    import base64
    from src.constants import DOC_EXPORT_IMAGE_MAX_BYTES
    m = _DATA_URI_RE.match(src)
    if not m or not m.group(1) or "base64" not in (m.group(2) or "").lower():
        return None
    payload = re.sub(r"\s+", "", m.group(3))
    if len(payload) > DOC_EXPORT_IMAGE_MAX_BYTES * 4 // 3 + 4:
        return None
    try:
        return base64.b64decode(payload, validate=True)
    except ValueError:
        return None


def _normalise_image(data: bytes) -> Optional[tuple]:
    """``(mime, bytes, width, height)`` fit for converter, else None."""
    import io
    from src.gallery import image_worker
    from src.constants import DOC_EXPORT_IMAGE_MAX_SIDE, DOC_PDF_MAX_IMAGE_CHARS
    try:
        image_worker.check(data)
    except Exception:
        return None
    try:
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(data)) as im:
            fmt = str(im.format or "").upper()
            animated = bool(getattr(im, "is_animated", False))
            orientation = 1
            try:
                orientation = int(im.getexif().get(0x0112, 1) or 1)
            except Exception:
                orientation = 1
            w, h = im.size
            keep = (fmt in _KEEP_FORMATS and orientation == 1
                    and (max(w, h) <= DOC_EXPORT_IMAGE_MAX_SIDE or animated))
            if keep and len(data) * 4 // 3 + 64 <= DOC_PDF_MAX_IMAGE_CHARS:
                return _KEEP_FORMATS[fmt], data, w, h
            out = ImageOps.exif_transpose(im) if orientation != 1 else im.copy()
            out.thumbnail((DOC_EXPORT_IMAGE_MAX_SIDE, DOC_EXPORT_IMAGE_MAX_SIDE))
            alpha = out.mode in ("RGBA", "LA", "PA") or (out.mode == "P" and "transparency" in out.info)
            buf = io.BytesIO()
            if alpha:
                out.convert("RGBA").save(buf, "PNG", optimize=True)
                mime = "image/png"
            else:
                out.convert("RGB").save(buf, "JPEG", quality=88, optimize=True)
                mime = "image/jpeg"
            blob = buf.getvalue()
            if len(blob) * 4 // 3 + 64 > DOC_PDF_MAX_IMAGE_CHARS:
                return None
            return mime, blob, out.size[0], out.size[1]
    except Exception:
        return None


def _image_source(owner: Optional[str], src: str, budget: Dict[str, int]) -> Optional[bytes]:
    """Bytes behind one ``src`` (entities decoded) via its owning reader; else None."""
    from urllib.parse import parse_qs, unquote, urlsplit
    from src.constants import DOC_EXPORT_REMOTE_IMAGES_MAX
    src = src.strip()
    if src[:5].lower() == "data:":
        return _data_uri_bytes(src)
    try:
        parts = urlsplit(src)
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in ("", "http", "https"):
        return None
    if not scheme and (parts.netloc or not parts.path.startswith("/api/")):
        return None
    path = parts.path
    query = parse_qs(parts.query)
    m = _UPLOAD_PATH_RE.match(path)
    if m:
        return _upload_image_bytes(owner, unquote(m.group(1)))
    if path == "/api/vault/file":
        rel = (query.get("path") or [""])[0]
        return _vault_image_bytes(owner, rel) if rel else None
    m = _RESEARCH_PATH_RE.match(path)
    if m:
        return _research_image_bytes(owner, m.group(1), m.group(2))
    m = _PROJECT_PATH_RE.match(path)
    if m:
        return _project_image_bytes(owner, unquote(m.group(1)), unquote(m.group(2)))
    if path == "/api/workspace/files/file":
        rel = (query.get("path") or [""])[0]
        if not rel or query.get("root"):
            return None
        return _workspace_image_bytes(owner, rel, (query.get("session_id") or [None])[0])
    if not scheme:
        return None
    if budget["remote"] >= DOC_EXPORT_REMOTE_IMAGES_MAX:
        return None
    budget["remote"] += 1
    return _remote_image_bytes(src)


def _tag_attrs(tag: str) -> List[tuple]:
    inner = tag[4:-1].rstrip("/")
    out = []
    for m in _ATTR_RE.finditer(inner):
        value = next((g for g in m.groups()[1:] if g is not None), None)
        out.append((m.group(1).lower(), _html.unescape(value) if value is not None else None))
    return out


def _display_size(attrs: Dict[str, Optional[str]], w: int, h: int, max_w: float, max_h: float) -> tuple:
    """CSS px size on page; capped to text width and ``max_h``."""
    width: Optional[float] = None
    m = _SIZE_CLASS_RE.search(attrs.get("class") or "")
    if m:
        width = max_w * min(100, int(m.group(1))) / 100
    if width is None:
        m = _STYLE_WIDTH_RE.search(attrs.get("style") or "")
        if m:
            width = max_w * float(m.group(1)) / 100 if m.group(2) == "%" else float(m.group(1))
    if width is None:
        raw = str(attrs.get("width") or "").strip()
        if raw.endswith("%") and raw[:-1].replace(".", "", 1).isdigit():
            width = max_w * float(raw[:-1]) / 100
        elif raw.replace(".", "", 1).isdigit():
            width = float(raw)
    if not width or width <= 0:
        width = float(w)
    width = min(width, max_w)
    height = width * h / max(1, w)
    if height > max_h:
        width, height = width * max_h / height, max_h
    return max(1, round(width)), max(1, round(height))


def embed_export_images(owner: Optional[str], body_html: str, *, page_size: str = "A4",
                        margin_mm: int = 20, orientation: str = "portrait",
                        max_height_mm: Optional[float] = None, remote: bool = True) -> str:
    """Inline every readable ``<img>`` as sized data: URI; rest "[Image: alt]". ``remote=False``: no web fetches."""
    import base64
    from src.constants import (DOC_EXPORT_IMAGE_DPI, DOC_EXPORT_IMAGES_MAX, DOC_EXPORT_IMAGES_TOTAL_BYTES,
                               DOC_EXPORT_REMOTE_IMAGES_MAX)
    text = str(body_html or "")
    if "<img" not in text.lower():
        return text
    pw, ph = DOC_PDF_PAGE_SIZES.get(page_size) or DOC_PDF_PAGE_SIZES["A4"]
    if orientation == "landscape":
        pw, ph = ph, pw
    px = DOC_EXPORT_IMAGE_DPI / 25.4
    max_w = max(50.0, (pw - 2 * int(margin_mm)) * px)
    max_h = max(50.0, (ph - 2 * int(margin_mm)) * px * 0.85)
    if max_height_mm:
        max_h = max(50.0, min(max_h, float(max_height_mm) * px))
    cache: Dict[str, Optional[tuple]] = {}
    budget = {"remote": 0 if remote else DOC_EXPORT_REMOTE_IMAGES_MAX, "count": 0, "bytes": 0}

    def repl(m: "re.Match[str]") -> str:
        attrs_list = _tag_attrs(m.group(0))
        attrs = {k: v for k, v in attrs_list}
        src = attrs.get("src") or ""
        alt = (attrs.get("alt") or "").strip()
        if src not in cache:
            got = None
            if src and budget["count"] < DOC_EXPORT_IMAGES_MAX:
                data = _image_source(owner, src, budget)
                got = _normalise_image(data) if data else None
                if got and budget["bytes"] + len(got[1]) > DOC_EXPORT_IMAGES_TOTAL_BYTES:
                    got = None
                if got:
                    budget["count"] += 1
                    budget["bytes"] += len(got[1])
                    got = (f"data:{got[0]};base64," + base64.b64encode(got[1]).decode("ascii"),
                           got[2], got[3])
            cache[src] = got
        got = cache[src]
        if not got:
            label = f"[Image: {alt}]" if alt else "[Image]"
            return f'<span class="export-image-missing">{_html.escape(label)}</span>'
        uri, w, h = got
        dw, dh = _display_size(attrs, w, h, max_w, max_h)
        keep = [(k, v) for k, v in attrs_list if k in ("class", "alt", "title")]
        out = "".join(f' {k}="{_html.escape(v or "", quote=True)}"' for k, v in keep)
        return f'<img src="{uri}" width="{dw}" height="{dh}"{out}>'

    return _IMG_TAG_RE.sub(repl, text)
