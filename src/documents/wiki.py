"""Send Library document to wiki. Untrusted doc never becomes trusted page."""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import logging
import re
import uuid
from dataclasses import dataclass, field
from html import escape as _html_escape
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from src.constants import URI_SCHEME_RE
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

_DOCX_MARK = re.compile(r'<!--\s*docx_source\s+upload_id="([^"]+)"\s*-->\n?')
_PDF_MARK = re.compile(r'<!--\s*pdf(?:_form)?_source\b[^>]*-->\n?')
_FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_IMG_MD = re.compile(r"!\[([^\]\n]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"\n]*\")?\s*\)")
_IMG_TAG = re.compile(r"<img\b[^>]*>", re.I)
_DATA_URI = re.compile(r"^data:image/([a-z0-9.+-]+);base64,(.*)$", re.I | re.S)
_GALLERY_URL = re.compile(r"^/api/vault/gallery/image/([^/?#]+)")
_UPLOAD_URL = re.compile(r"^(?:" + URI_SCHEME_RE + r"attachment/|/api/upload/)([0-9a-fA-F]{32})(\.[A-Za-z0-9]+)?")
_RASTER_EXT = {"png": "png", "jpeg": "jpg", "jpg": "jpg", "gif": "gif", "webp": "webp", "bmp": "bmp"}
_CODE_LANGS_AS_TEXT = {"", "markdown", "md", "text", "plain", "txt", "email"}
_HTML_LANGS = {"html", "richtext", "rich-text"}

NOTE_SVG = "SVG kept as a fenced svg block: no SVG rasteriser on this server, so the wiki shows its source."
NOTE_CANVAS = "Canvas elements dropped: they are drawn by scripts, which are not run."
NOTE_TABLE = "Tables with merged cells or block content were drawn as PNG (their text is in a comment beside the image)."
NOTE_BUDGET = "Image limit reached: further images were left as links."
NOTE_REMOTE = "Remote images became plain links: the document is untrusted, so the page does not load them."


class SendError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class Source:
    """Document snapshot for send (detached from DB session)."""
    id: str
    title: str
    language: str
    content: str
    trust: str


@dataclass
class _Run:
    owner: Optional[str]
    title: str
    session_id: Optional[str] = None
    trusted: bool = True
    notes: List[str] = field(default_factory=list)
    images: List[str] = field(default_factory=list)
    reuse: Dict[str, str] = field(default_factory=dict)

    def note(self, msg: str) -> None:
        if msg not in self.notes:
            self.notes.append(msg)

    def store(self, data: bytes, ext: str, kind: str) -> Optional[str]:
        """Copy image to wiki media folder; ``![[...]]`` embed or None."""
        from src.vault import gallery as vault_gallery
        from src.constants import DOC_WIKI_MAX_IMAGE_BYTES, DOC_WIKI_MAX_IMAGES, GALLERY_ORIGIN_DOCUMENT
        if len(self.images) >= DOC_WIKI_MAX_IMAGES:
            self.note(NOTE_BUDGET)
            return None
        if not data or len(data) > DOC_WIKI_MAX_IMAGE_BYTES:
            return None
        known = self.reuse.get(hashlib.sha256(data).hexdigest())
        if known:
            if known not in self.images:
                self.images.append(known)
            return "![[" + vault_gallery.embed_target(self.owner, known) + "]]"
        try:
            row = vault_gallery.store_image(self.owner, data, ext, name=f"{self.title[:40]} {kind} {len(self.images) + 1}",
                                            caption=f"From document {self.title}"[:300],
                                            session_id=self.session_id,
                                            caption_source="app",
                                            origin=GALLERY_ORIGIN_DOCUMENT)
        except Exception as exc:
            logger.warning("Send to wiki: storing %s failed: %s", kind, exc)
            return None
        self.images.append(row.vault_path)
        try:
            from src.vault import history as vault_history, trust as vault_trust
            vault_history.mark_media(self.owner, row.vault_path, row.file_hash or "",
                                     vault_trust.APP if self.trusted else vault_trust.AGENT_TAINTED)
        except Exception:
            logger.warning("Send to wiki: figure trust not recorded", exc_info=True)
        return "![[" + vault_gallery.embed_target(self.owner, row.vault_path) + "]]"


# ── trust ─────────────────────────────────────────────────────────────────

def doc_trust(db, doc, *, rows=None, mark=None) -> str:
    """Wiki trust level for document's current text. Untrusted only after untrusted-source content. ``rows``
    (newest first (source, number)) / ``mark`` (latest active TrustMark or False) preloaded by lists."""
    from core.database import DocumentVersion
    from src.vault import trust as vault_trust
    if rows is None:
        rows = (db.query(DocumentVersion.source, DocumentVersion.version_number)
                .filter(DocumentVersion.document_id == doc.id)
                .order_by(DocumentVersion.version_number.desc()).limit(AGENT_TRUST_LOOKBACK + 1).all())
    if not rows:
        from src.trust import review as trust_review
        return vault_trust.USER if trust_review.document_mark(db, doc, 0, mark=mark) else vault_trust.UNKNOWN
    level = _doc_trust_level(db, doc, rows)
    if not vault_trust.is_trusted(level):
        from src.trust import review as trust_review
        if trust_review.document_mark(db, doc, rows[0][1], mark=mark):
            return vault_trust.USER
    return level


def _doc_trust_level(db, doc, rows) -> str:
    from src.vault import trust as vault_trust
    source, number = rows[0]
    if source == OCR_VERSION_SOURCE:
        if len(rows) < 2:
            return vault_trust.GENERATED
        from src.trust import review as trust_review
        if trust_review.document_version_marked(db, doc, rows[1][1]):
            return vault_trust.USER
        return _doc_trust_level(db, doc, rows[1:])
    if source == AGENT_CLEAN_VERSION_SOURCE:
        if getattr(doc, "area", "library") == "research":
            return vault_trust.GENERATED
        from src.trust import review as trust_review
        for r in rows[1:]:
            if trust_review.document_version_marked(db, doc, r[1]):
                return vault_trust.AGENT
            if r[0] != AGENT_CLEAN_VERSION_SOURCE:
                break
        idx = next((i for i, r in enumerate(rows) if i and r[0] != AGENT_CLEAN_VERSION_SOURCE), None)
        if idx is None and len(rows) > AGENT_TRUST_LOOKBACK:
            return vault_trust.AGENT_TAINTED
        if idx is not None:
            base = _doc_trust_level(db, doc, rows[idx:])
            if not vault_trust.is_trusted(base):
                if trust_review.document_version_marked(db, doc, rows[idx][1]):
                    base = vault_trust.USER
            if not vault_trust.is_trusted(base):
                return base if base != vault_trust.UNKNOWN else vault_trust.AGENT_TAINTED
        return vault_trust.AGENT
    return _version_level(doc, source, number)


AGENT_CLEAN_VERSION_SOURCE = "agent"
AGENT_TRUST_LOOKBACK = 50
OCR_VERSION_SOURCE = "ocr"
OUTSIDE_VERSION_SOURCE = "outside"
VERSION_TRUST_SOURCES = {"upload": "uploads", "import": "uploads", "file": "own", "email": "email",
                         OUTSIDE_VERSION_SOURCE: "marked_outside"}
_KEEP_ON_RESTORE = frozenset({"user", *VERSION_TRUST_SOURCES})


def agent_version_source() -> str:
    """Agent version source; ``ai`` after outside content or no run (fail closed)."""
    try:
        from src.vault import trust as vault_trust
        return AGENT_CLEAN_VERSION_SOURCE if vault_trust.run_taint() is False else "ai"
    except Exception:
        return "ai"


_BLANK_COMPOSE_RE = re.compile(r"(?:[A-Za-z-]+:[ \t]*\n)*---\s*")


def _from_email(doc) -> bool:
    if getattr(doc, "source_email_uid", None) or getattr(doc, "source_email_message_id", None):
        return True
    if (getattr(doc, "language", "") or "").lower() != "email":
        return False
    text = (getattr(doc, "current_content", "") or "").strip()
    return bool(text) and not _BLANK_COMPOSE_RE.fullmatch(text + "\n")


def _source_trusted(name: str) -> bool:
    try:
        from src.trust import source_trust
        return source_trust.is_trusted(name)
    except Exception:
        return False


def _version_level(doc, source, number) -> str:
    from src.vault import trust as vault_trust
    if getattr(doc, "area", "library") == "research" and source != "ai":
        return vault_trust.GENERATED
    if source == "user":
        if _from_email(doc) and (number or 1) <= 1:
            return vault_trust.USER if _source_trusted("email") else vault_trust.GENERATED
        return vault_trust.USER
    if source in VERSION_TRUST_SOURCES:
        name = VERSION_TRUST_SOURCES[source]
        if name == "uploads" and _from_email(doc):
            name = "email"
        return vault_trust.USER if _source_trusted(name) else vault_trust.GENERATED
    if source == "ai":
        return vault_trust.AGENT_TAINTED
    if source == "restore":
        return vault_trust.RESTORED
    return vault_trust.GENERATED


def restore_version_source(doc, source: Any, number: Any) -> str:
    """Source for restore of version ``number``."""
    if source == "user" and _from_email(doc) and int(number or 1) <= 1:
        return "email"
    return source if source in _KEEP_ON_RESTORE else "restore"


def upload_version_source(owner: Any, ref: Any) -> str:
    """first-version source for chat upload ``ref``. Never raises."""
    try:
        from src.trust import upload_trust
        if upload_trust.ref_marked_outside(owner, ref):
            return OUTSIDE_VERSION_SOURCE
    except Exception:
        logger.debug("upload trust mark not read", exc_info=True)
    return "upload"


def snapshot(db, doc) -> Source:
    return Source(id=doc.id, title=(doc.title or "Document").strip() or "Document",
                  language=(doc.language or "").strip().lower(), content=doc.current_content or "",
                  trust=doc_trust(db, doc))


# ── format ────────────────────────────────────────────────────────────────

def detect_format(language: str, content: str) -> str:
    lang = (language or "").lower()
    if _PDF_MARK.search(content or "") or lang == "pdf":
        return "pdf"
    if lang == "docx" or _DOCX_MARK.search(content or ""):
        return "docx"
    if lang in _HTML_LANGS:
        return "html"
    if lang == "csv":
        return "csv"
    if lang == "svg":
        return "svg"
    if lang in _CODE_LANGS_AS_TEXT:
        return "markdown"
    return "code"


def _fence(lang: str, body: str) -> str:
    ticks = "```"
    while ticks in body:
        ticks += "`"
    return f"{ticks}{lang}\n{body.rstrip()}\n{ticks}"


# ── markdown pass (shared by every format) ────────────────────────────────

def _segments(text: str) -> List[Tuple[str, str, str]]:
    """[("text", body, "") | ("fence", raw, lang)]; fences never rewritten."""
    out: List[Tuple[str, str, str]] = []
    buf: List[str] = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        m = _FENCE_OPEN.match(lines[i])
        if not m:
            buf.append(lines[i])
            i += 1
            continue
        mark = m.group(1)
        close = re.compile(r"^ {0,3}" + re.escape(mark[0]) + "{" + str(len(mark)) + r",}\s*$")
        j = i + 1
        while j < len(lines) and not close.match(lines[j]):
            j += 1
        if buf:
            out.append(("text", "\n".join(buf), ""))
            buf = []
        out.append(("fence", "\n".join(lines[i:j + 1]), (m.group(2).strip().split() or [""])[0].lower()))
        i = j + 1
    if buf:
        out.append(("text", "\n".join(buf), ""))
    return out


def _image(run: _Run, alt: str, url: str) -> Optional[str]:
    """Markdown for one image ref, or None to keep as written."""
    url = (url or "").strip()
    m = _DATA_URI.match(url)
    if m:
        kind = m.group(1).lower()
        try:
            data = base64.b64decode(re.sub(r"\s+", "", m.group(2)), validate=False)
        except (ValueError, TypeError):
            return alt or ""
        if kind.startswith("svg"):
            run.note(NOTE_SVG)
            return "\n\n" + _fence("svg", data.decode("utf-8", errors="replace")) + "\n\n"
        ext = _RASTER_EXT.get(kind)
        if not ext:
            return alt or ""
        return run.store(data, ext, "image") or (f"*(image: {alt})*" if alt else "")
    m = _GALLERY_URL.match(url)
    if m:
        embed = _gallery_embed(run.owner, unquote(m.group(1)))
        return embed or None
    if url.startswith("/api/vault/file"):
        rel = (parse_qs(urlparse(url).query).get("path") or [""])[0]
        return f"![[{rel}]]" if rel else None
    m = _UPLOAD_URL.match(url)
    if m:
        data, ext = _upload_bytes(run.owner, m.group(1) + (m.group(2) or ""))
        if data and ext in _RASTER_EXT.values():
            return run.store(data, ext, "image") or None
    if not run.trusted and re.match(r"^(https?:)?//", url, re.I):
        run.note(NOTE_REMOTE)
        return f"[image: {alt.replace(']', '') or 'link'}]({url})"
    return None


def _gallery_embed(owner, image_id: str) -> Optional[str]:
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == image_id)
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        if row is None or not row.vault_path:
            return None
        return "![[" + vault_gallery.embed_target(owner, row.vault_path) + "]]"


def _upload_path(owner, upload_id: str) -> Optional[str]:
    from src.tools.utils import get_upload_handler
    handler = get_upload_handler()
    if handler is None:
        return None
    try:
        info = handler.resolve_upload(upload_id, owner=owner)
    except Exception as exc:
        logger.info("Send to wiki: upload %s not readable: %s", upload_id, exc)
        return None
    return (info or {}).get("path") if isinstance(info, dict) else None


def _upload_bytes(owner, upload_id: str) -> Tuple[Optional[bytes], str]:
    import os
    path = _upload_path(owner, upload_id)
    if not path:
        return None, ""
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    ext = {"jpeg": "jpg"}.get(ext, ext)
    try:
        with open(path, "rb") as fh:
            return fh.read(), ext
    except OSError:
        return None, ""


def _img_tag_to_md(tag: str) -> str:
    src = re.search(r"""\bsrc\s*=\s*(["'])(.*?)\1""", tag, re.I | re.S)
    alt = re.search(r"""\balt\s*=\s*(["'])(.*?)\1""", tag, re.I | re.S)
    if not src:
        return ""
    return f"![{(alt.group(2) if alt else '').replace(']', '')}]({src.group(2).strip()})"


def _sub_blocks(text: str, tag: str, repl, *, drop_open: bool = False) -> str:
    """Replace ``<tag>...</tag>`` / ``<tag/>`` via ``repl(raw)``. Linear scan: lazy regex quadratic."""
    lower = text.lower()
    opener, closer = "<" + tag, "</" + tag
    last_close = lower.rfind(closer)
    out: List[str] = []
    pos = start = 0
    while True:
        i = lower.find(opener, start)
        if i < 0:
            break
        nxt = lower[i + len(opener):i + len(opener) + 1]
        if nxt and (nxt.isalnum() or nxt in "_-:"):
            start = i + len(opener)
            continue
        gt = lower.find(">", i)
        if gt < 0:
            break
        if text[gt - 1] == "/":
            end = gt + 1
        else:
            k = lower.find(closer, gt) if gt < last_close else -1
            if k < 0:
                if not drop_open:
                    start = gt + 1
                    continue
                end = gt + 1
            else:
                e = lower.find(">", k)
                end = e + 1 if e >= 0 else len(text)
        out.append(text[pos:i])
        out.append(repl(text[i:end]))
        pos = start = end
    out.append(text[pos:])
    return "".join(out)


def _text_pass(run: _Run, text: str) -> str:
    def svg(raw):
        run.note(NOTE_SVG)
        return "\n\n" + _fence("svg", raw) + "\n\n"

    def canvas(_raw):
        run.note(NOTE_CANVAS)
        return ""

    text = _sub_blocks(text, "svg", svg)
    text = _sub_blocks(text, "canvas", canvas, drop_open=True)
    text = _sub_blocks(text, "table", lambda raw: "\n\n" + _Html(run).table_html(raw) + "\n\n")
    text = _IMG_TAG.sub(lambda m: _img_tag_to_md(m.group(0)), text)

    def img(m):
        out = _image(run, m.group(1), m.group(2))
        return m.group(0) if out is None else out

    return _IMG_MD.sub(img, text)


def _tidy(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def markdown_pass(run: _Run, text: str) -> str:
    """For Markdown-source text; ``_Html`` only tidied."""
    parts = []
    for kind, body, lang in _segments(text):
        if kind == "fence":
            if lang == "svg":
                run.note(NOTE_SVG)
            parts.append(body)
        else:
            parts.append(_text_pass(run, body))
    return _tidy("\n".join(parts))


# ── HTML -> Markdown ──────────────────────────────────────────────────────

_BLOCK = {"p", "div", "section", "article", "main", "header", "footer", "aside", "nav", "figure", "body", "html",
          "h1", "h2", "h3", "h4", "h5", "h6", "pre", "blockquote", "ul", "ol", "table", "hr", "svg", "canvas",
          "dl", "details", "figcaption", "address", "center"}
_DROP = {"script", "style", "noscript", "template", "head", "iframe", "object", "embed", "button",
         "input", "select", "textarea", "link", "meta"}
_ESC = re.compile(r"([\\`*_\[\]])")


def _esc(text: str) -> str:
    return _ESC.sub(r"\\\1", text)


def _esc_text(text: str) -> str:
    """Plain text for Markdown: HTML-escaped (never live tag), then Markdown-escaped."""
    return _esc(_html_escape(text, quote=False))


def _code_lang(node) -> str:
    for el in (node, node.find("code")):
        if el is None or not hasattr(el, "get"):
            continue
        for cls in el.get("class") or []:
            cls = str(cls).lower()
            if cls == "mermaid":
                return "mermaid"
            for pre in ("language-", "lang-"):
                if cls.startswith(pre):
                    return cls[len(pre):]
        if el.get("data-lang"):
            return str(el.get("data-lang")).lower()
    return ""


class _Html:
    def __init__(self, run: _Run):
        self.run = run

    def convert(self, html: str) -> str:
        from bs4 import BeautifulSoup
        self.svgs: List[str] = []

        def keep_svg(raw):
            self.svgs.append(raw)
            return f'<pre data-doc-wiki-svg="{len(self.svgs) - 1}"></pre>'

        soup = BeautifulSoup(_sub_blocks(html or "", "svg", keep_svg), "html.parser")
        for tag in soup.find_all(list(_DROP)):
            tag.decompose()
        return "\n\n".join(b for b in self.blocks(soup) if b.strip())

    def inline(self, node) -> str:
        return "".join(self.inline_child(c) for c in node.children)

    def inline_child(self, child) -> str:
        from bs4 import Comment, NavigableString
        if isinstance(child, Comment):
            return ""
        if isinstance(child, NavigableString):
            return _esc_text(re.sub(r"\s+", " ", str(child)))
        name = child.name
        if name in _DROP:
            return ""
        if name == "br":
            return "  \n"
        if name in ("strong", "b", "em", "i", "s", "del", "strike"):
            inner = self.inline(child).strip()
            mark = "**" if name in ("strong", "b") else ("~~" if name in ("s", "del", "strike") else "*")
            return f"{mark}{inner}{mark}" if inner else ""
        if name == "code":
            code = child.get_text()
            tick = "``" if "`" in code else "`"
            return f"{tick}{code}{tick}"
        if name == "a":
            text = self.inline(child).strip()
            href = str(child.get("href") or "").strip()
            ok = re.match(r"^(https?:|mailto:|#|/)", href, re.I)
            return f"[{text or href}]({href})" if ok and href else text
        if name == "img":
            src = str(child.get("src") or "").strip()
            alt = str(child.get("alt") or "").replace("]", "").replace("\n", " ")
            out = _image(self.run, alt, src) if src else ""
            if out is not None:
                return out
            return "" if re.search(r"[\s()<>]", src) else f"![{alt}]({src})"
        if name in _BLOCK:
            return "\n\n" + "\n\n".join(self.block_of(child)) + "\n\n"
        return self.inline(child)

    def blocks(self, node) -> List[str]:
        out: List[str] = []
        buf: List[str] = []

        def flush():
            text = "".join(buf).strip()
            buf.clear()
            if text:
                out.append(text)

        for child in node.children:
            if getattr(child, "name", None) in _BLOCK:
                flush()
                out.extend(b for b in self.block_of(child) if b.strip())
            else:
                buf.append(self.inline_child(child))
        flush()
        return out

    def block_of(self, el) -> List[str]:
        name = el.name
        classes = [str(c).lower() for c in (el.get("class") or [])]
        if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            text = self.inline(el).strip().replace("\n", " ")
            return [("#" * int(name[1])) + " " + text] if text else []
        if name == "p" or name == "address":
            text = self.inline(el).strip()
            return [text] if text else []
        if name == "pre" and el.get("data-doc-wiki-svg", "").isdigit():
            idx = int(el.get("data-doc-wiki-svg"))
            if idx < len(getattr(self, "svgs", [])):
                self.run.note(NOTE_SVG)
                return [_fence("svg", self.svgs[idx])]
        if name == "pre" or (name == "div" and "mermaid" in classes):
            lang = "mermaid" if "mermaid" in classes else _code_lang(el)
            return [_fence(lang, el.get_text())]
        if name == "blockquote":
            inner = "\n\n".join(self.blocks(el))
            return ["\n".join(("> " + ln) if ln.strip() else ">" for ln in inner.split("\n"))] if inner.strip() else []
        if name in ("ul", "ol"):
            return [self.list_md(el, name == "ol")]
        if name == "table":
            return [self.table(el)]
        if name == "hr":
            return ["---"]
        if name == "svg":
            self.run.note(NOTE_SVG)
            return [_fence("svg", str(el))]
        if name == "canvas":
            self.run.note(NOTE_CANVAS)
            return []
        if name == "figcaption":
            text = self.inline(el).strip()
            return [f"*{text}*"] if text else []
        if name == "dl":
            lines = []
            for item in el.find_all(["dt", "dd"], recursive=False):
                text = self.inline(item).strip()
                if text:
                    lines.append(f"**{text}**" if item.name == "dt" else f": {text}")
            return ["\n".join(lines)] if lines else []
        if name == "details":
            summary = el.find("summary")
            head = self.inline(summary).strip() if summary else ""
            if summary:
                summary.extract()
            return ([f"**{head}**"] if head else []) + self.blocks(el)
        return self.blocks(el)

    def list_md(self, el, ordered: bool) -> str:
        lines: List[str] = []
        n = 1
        for li in el.find_all("li", recursive=False):
            marker = f"{n}. " if ordered else "- "
            n += 1
            body = "\n".join(self.blocks(li)).strip() or ""
            parts = body.split("\n")
            lines.append(marker + parts[0])
            lines.extend((" " * len(marker) + p) if p.strip() else "" for p in parts[1:])
        return "\n".join(lines)

    def _rows(self, table) -> List[Any]:
        rows = []
        for child in table.children:
            name = getattr(child, "name", None)
            if name == "tr":
                rows.append(child)
            elif name in ("thead", "tbody", "tfoot"):
                rows.extend(r for r in child.children if getattr(r, "name", None) == "tr")
        return rows

    def table_html(self, html: str) -> str:
        from bs4 import BeautifulSoup
        table = BeautifulSoup(html, "html.parser").find("table")
        return self.table(table) if table is not None else ""

    def table(self, table) -> str:
        rows = self._rows(table)
        cells = [[c for c in r.children if getattr(c, "name", None) in ("td", "th")] for r in rows]
        cells = [r for r in cells if r]
        if not cells:
            return ""
        complex_ = any(int(str(c.get("colspan") or 1).strip() or 1) > 1 or int(str(c.get("rowspan") or 1).strip() or 1) > 1
                       for r in cells for c in r if str(c.get("colspan") or 1).strip().isdigit()
                       and str(c.get("rowspan") or 1).strip().isdigit())
        complex_ = complex_ or any(
            c.find(["table", "ul", "ol", "pre", "blockquote", "hr"]) is not None or len(c.find_all("p")) > 1
            or c.find("br") is not None for r in cells for c in r)
        caption = table.find("caption")
        title = caption.get_text(" ", strip=True) if caption else ""
        if complex_:
            img = self._table_png(cells, title)
            if img:
                return img
        width = max(len(r) for r in cells)

        def cell_md(c):
            return self.inline(c).strip().replace("\n", " ").replace("|", "\\|") or " "

        md_rows = [[cell_md(c) for c in r] + [" "] * (width - len(r)) for r in cells]
        lines = ["| " + " | ".join(md_rows[0]) + " |", "|" + "|".join([" --- "] * width) + "|"]
        lines += ["| " + " | ".join(r) + " |" for r in md_rows[1:]]
        return ((f"*{_esc_text(title)}*\n\n") if title else "") + "\n".join(lines)

    def _table_png(self, cells, title: str) -> Optional[str]:
        from src.constants import DOC_WIKI_MAX_IMAGES
        from src.gallery.visuals.table import render_table
        if len(self.run.images) >= DOC_WIKI_MAX_IMAGES:
            self.run.note(NOTE_BUDGET)
            return None

        def span(c, key):
            v = str(c.get(key) or 1).strip()
            return int(v) if v.isdigit() and int(v) > 0 else 1

        head_rows = {id(r) for r in cells if all(c.name == "th" for c in r)}
        spec = [[{"text": c.get_text("\n", strip=True), "colspan": span(c, "colspan"), "rowspan": span(c, "rowspan"),
                  "header": c.name == "th" or id(r) in head_rows} for c in r] for r in cells]
        try:
            png = render_table(spec, title=title)
        except Exception as exc:
            logger.warning("Send to wiki: table render failed: %s", exc)
            return None
        if not png:
            return None
        embed = self.run.store(png, "png", "table")
        if not embed:
            return None
        self.run.note(NOTE_TABLE)
        text = "; ".join(" | ".join(c["text"].replace("\n", " ") for c in r) for r in spec)
        # no "--" or ">" left: can't close comment
        text = re.sub(r"-(?=-)", "- ", text[:4000]).replace(">", "&gt;")
        return embed + f"\n\n<!-- table text: {text} -->"


# ── per format ────────────────────────────────────────────────────────────

def _csv_md(text: str) -> Optional[str]:
    from src.constants import DOC_WIKI_CSV_MAX_ROWS
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error:
        return None
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows or len(rows) > DOC_WIKI_CSV_MAX_ROWS or max(len(r) for r in rows) > 30:
        return None
    width = max(len(r) for r in rows)

    def cell(c):
        return _esc_text(c.strip()).replace("|", "\\|").replace("\n", " ") or " "

    md = [[cell(c) for c in r] + [" "] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(md[0]) + " |", "|" + "|".join([" --- "] * width) + "|"]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in md[1:]])


def _docx_html(run: _Run, content: str) -> Optional[str]:
    m = _DOCX_MARK.search(content)
    if not m:
        return None
    path = _upload_path(run.owner, m.group(1))
    if not path:
        return None
    try:
        import mammoth
    except ImportError:
        return None
    try:
        with open(path, "rb") as fh:
            return mammoth.convert_to_html(fh).value or None
    except Exception as exc:
        logger.warning("Send to wiki: Mammoth failed: %s", exc)
        return None


def _pdf_figures_child(conn, path: str, max_pages: int, min_share: float, min_paths: int) -> None:
    """Child process: [(page number, png bytes)] for pages with figures."""
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw as R
        pdf = pdfium.PdfDocument(path)
        out = []
        for index in range(min(len(pdf), max_pages)):
            page = pdf[index]
            w, h = page.get_size()
            boxes, paths = [], []
            for obj in page.get_objects(max_depth=6):
                try:
                    if obj.type == R.FPDF_PAGEOBJ_IMAGE:
                        boxes.append(obj.get_bounds())
                    elif obj.type == R.FPDF_PAGEOBJ_PATH:
                        paths.append(obj.get_bounds())
                except Exception:  # noqa: BLE001
                    continue
            if len(paths) >= min_paths:
                boxes.extend(paths)
            if not boxes:
                continue
            left = max(0.0, min(b[0] for b in boxes))
            bottom = max(0.0, min(b[1] for b in boxes))
            right = min(w, max(b[2] for b in boxes))
            top = min(h, max(b[3] for b in boxes))
            if right <= left or top <= bottom or (right - left) * (top - bottom) < min_share * w * h:
                continue
            pad = 6
            crop = (max(0, left - pad), max(0, bottom - pad), max(0, w - right - pad), max(0, h - top - pad))
            scale = max(0.5, min(2.0, 2000 / max(right - left, top - bottom, 1)))
            img = page.render(scale=scale, crop=crop, draw_annots=False, may_draw_forms=False).to_pil()
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="PNG", optimize=True)
            out.append((index + 1, buf.getvalue()))
        conn.send(("ok", out))
    except Exception as exc:  # noqa: BLE001
        conn.send(("err", f"{type(exc).__name__}: {str(exc)[:200]}"))
    finally:
        conn.close()


def pdf_figures(path: str) -> List[Tuple[int, bytes]]:
    """PDF page figures, via time-limited child process."""
    import multiprocessing as mp
    from src import constants as C
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=_pdf_figures_child, daemon=True,
                       args=(child, path, C.DOC_WIKI_PDF_MAX_PAGES, C.DOC_WIKI_PDF_MIN_FIGURE_SHARE,
                             C.DOC_WIKI_PDF_MIN_PATHS))
    proc.start()
    child.close()
    try:
        if not parent.poll(C.DOC_WIKI_PDF_TIMEOUT_S):
            raise SendError("Reading the PDF's figures took too long.", 504)
        status, payload = parent.recv()
    except EOFError as exc:
        raise SendError("The PDF reader stopped.", 422) from exc
    finally:
        if proc.is_alive():
            proc.kill()
        proc.join(2)
    if status != "ok":
        raise SendError(f"Could not read the PDF's figures ({payload}).", 422)
    return payload


def convert(src: Source, run: _Run) -> Tuple[str, str]:
    """(format, markdown body) for document."""
    fmt = detect_format(src.language, src.content)
    content = src.content
    if fmt == "pdf":
        from src.documents.pdf_form_doc import find_source_upload_id
        upload_id = find_source_upload_id(content)
        body = markdown_pass(run, _PDF_MARK.sub("", content))
        path = _upload_path(run.owner, upload_id) if upload_id else None
        figures: List[str] = []
        if path:
            try:
                for page_no, png in pdf_figures(path):
                    embed = run.store(png, "png", f"page {page_no}")
                    if embed:
                        figures.append(f"Page {page_no}:\n\n{embed}")
            except SendError as exc:
                run.note(f"Figures not copied: {exc}")
        else:
            run.note("The original PDF is no longer available: figures not copied.")
        if figures:
            body = body.rstrip() + "\n\n## Figures\n\n" + "\n\n".join(figures) + "\n"
        return fmt, body
    if fmt == "docx":
        html = _docx_html(run, content)
        if html:
            return fmt, _tidy(_Html(run).convert(html))
        run.note("Converted from the text extracted at import (the original Word file or Mammoth is not "
                 "available, so its images and table layout are not kept).")
        return fmt, markdown_pass(run, _DOCX_MARK.sub("", content))
    if fmt == "html":
        return fmt, _tidy(_Html(run).convert(content))
    if fmt == "csv":
        table = _csv_md(content)
        return fmt, (table + "\n") if table else _fence("csv", content) + "\n"
    if fmt == "svg":
        run.note(NOTE_SVG)
        return fmt, _fence("svg", content) + "\n"
    if fmt == "code":
        return fmt, _fence(src.language, content) + "\n"
    return fmt, markdown_pass(run, content)


# ── send ──────────────────────────────────────────────────────────────────

def find_page(owner, doc_id: str) -> Optional[Dict[str, Any]]:
    """Newest live wiki page from earlier send of ``doc_id``; else None."""
    import json
    from core.database import VaultPage
    from src.vault import store as vs
    from src.constants import REFERENCE_CARD_KIND, VAULT_TRASH_FOLDER
    if not doc_id:
        return None
    sess = vs._default_session()
    try:
        rows = (vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner or None)
                .filter(VaultPage.frontmatter.like(f"%{doc_id}%"))
                .order_by(VaultPage.mtime_ns.desc()).all())
        for row in rows:
            path = str(row.path or "")
            if path.startswith(".") or path.startswith(VAULT_TRASH_FOLDER + "/"):
                continue
            try:
                fm = loads_or(row.frontmatter, {})
            except ValueError:
                continue
            if str(fm.get("document") or "") == doc_id and str(fm.get("kind") or "") != REFERENCE_CARD_KIND:
                return {"id": row.id, "path": path, "title": row.title or ""}
    finally:
        sess.close()
    return None


def _old_images(owner, page_path: str) -> Tuple[str, str, List[str], Dict[str, str]]:
    """(disk hash, frontmatter, images property, sha256 -> image path) of page being overwritten."""
    from src.vault import store as vs
    root = vs.owner_root(owner)
    path = vs.confine(root, page_path)
    data = path.read_bytes()
    fm_text, _body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
    images = vs.parse_frontmatter(fm_text).get("images")
    images = [str(x) for x in images] if isinstance(images, list) else []
    reuse: Dict[str, str] = {}
    for rel in images:
        try:
            reuse[hashlib.sha256(vs.confine(root, rel).read_bytes()).hexdigest()] = rel
        except Exception:  # noqa: BLE001
            continue
    return vs._hash(data), fm_text or "", images, reuse


def send(src: Source, owner: Optional[str], *, by_agent: bool = False, session_id: Optional[str] = None,
         folder: Optional[str] = None, mode: str = "update") -> Dict[str, Any]:
    """Create or update wiki page for ``src``. Returns {page, job, format, images, notes, trust, updated}."""
    from src.vault import editor as vault_editor, history as vault_history, trust as vault_trust
    from src.vault import store as vs
    from src.constants import (DOC_WIKI_MAX_CHARS, DOC_WIKI_MAX_INPUT_CHARS, VAULT_DOCUMENTS_FOLDER,
                               VAULT_INTERNAL_FOLDERS)
    owner = owner or None
    folder = str(folder or "").strip().strip("/") or VAULT_DOCUMENTS_FOLDER
    top = folder.split("/", 1)[0]
    if top.startswith(".") or top.lower() in {f.split("/", 1)[0].lower() for f in VAULT_INTERNAL_FOLDERS}:
        raise SendError(f"{top}/ is kept by the app; pick another wiki folder.", 400)
    if len(src.content) > DOC_WIKI_MAX_INPUT_CHARS:
        raise SendError("The document is too large to send to the wiki.", 413)
    if mode not in ("update", "new"):
        raise SendError("mode is update or new.", 400)
    existing = find_page(owner, src.id) if mode == "update" else None
    old_hash, old_images, reuse = "", [], {}
    if existing:
        try:
            old_hash, _fm, old_images, reuse = _old_images(owner, existing["path"])
        except (OSError, vs.VaultError):
            existing = None
    trusted = vault_trust.is_trusted(src.trust)
    run = _Run(owner=owner, title=src.title, session_id=session_id, trusted=trusted, reuse=reuse)
    fmt, body = convert(src, run)
    if len(body) > DOC_WIKI_MAX_CHARS:
        body = body[:DOC_WIKI_MAX_CHARS].rstrip() + "\n\n*(cut: the document is longer than a wiki page may be)*\n"
        run.note("The page was cut at the wiki page size limit.")
    safe_title = not re.search(r"[\[\]|#^\n]", src.title)
    link = f"[[doc:{src.title}]]" if safe_title else f"*{_esc(src.title)}*"
    body = f"From document {link} ({fmt}).\n\n" + body.lstrip()
    from core.timefmt import now_iso
    now = now_iso()
    props: Dict[str, Any] = {"source": "document", "document": src.id, "document_format": fmt}
    props["updated" if existing else "created"] = now
    images = list(dict.fromkeys(old_images + run.images))
    if images:
        props["images"] = images
    remove: List[str] = []
    if not trusted:
        props["trust"] = "untrusted"
    elif existing:
        remove.append("trust")
    if session_id:
        props["session"] = session_id
    job = "doc-wiki:" + uuid.uuid4().hex[:12]
    pin = None if src.trust == vault_trust.USER else src.trust
    who = vault_history.actor("agent" if by_agent else "user", session=session_id, job=job,
                              reason="document to wiki", trust=pin)
    new_media = [rel for rel in run.images if rel not in old_images]
    try:
        with who:
            if existing:
                page = vault_editor.save_page(owner, existing["path"], body=body, base_hash=old_hash,
                                              set_props=props, remove_props=remove)
            else:
                page = vault_editor.create_page(owner, folder, src.title, body, props)
    except Exception as exc:
        trash_media(owner, new_media)
        if isinstance(exc, (vs.VaultError, vs.VaultConflict)):
            raise SendError(str(exc), 409) from exc
        raise
    return {"page": {"id": page.get("id"), "path": page.get("path")}, "job": job, "format": fmt,
            "images": run.images, "notes": run.notes, "trust": vault_trust.label(src.trust),
            "updated": bool(existing)}


def copy_version_source(trust: str) -> str:
    """first-version source keeping copy's ``doc_trust``."""
    from src.vault import trust as vault_trust
    # Other untrusted levels copy as ``outside``
    return {vault_trust.USER: "user", vault_trust.AGENT: AGENT_CLEAN_VERSION_SOURCE,
            vault_trust.AGENT_TAINTED: "ai", vault_trust.RESTORED: "restore"}.get(trust, OUTSIDE_VERSION_SOURCE)


def trash_media(owner, rels: List[str]) -> int:
    """Trash send-copied images unless another page embeds them."""
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery
    gone = []
    for rel in rels or []:
        rel = str(rel or "").strip()
        if not rel:
            continue
        try:
            if vault_gallery.usage(owner, rel):
                continue
            vault_gallery.trash_image(owner, rel)
            gone.append(rel)
        except Exception as exc:  # noqa: BLE001  # one missing file must not stop rest
            logger.info("Send to wiki: trashing %s skipped: %s", rel, exc)
    if gone:
        with SessionLocal() as db:
            q = db.query(GalleryImage).filter(GalleryImage.vault_path.in_(gone))
            q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
            q.update({GalleryImage.is_active: False}, synchronize_session=False)
            db.commit()
    return len(gone)


def result_text(out: Dict[str, Any]) -> str:
    """Dense one-paragraph summary for model."""
    if out.get("updated"):
        parts = [f"Wiki page {out['page']['path']} updated from the document ({out['format']}, "
                 f"trust {out['trust']}; old text in the page history)."]
    else:
        parts = [f"Wiki page {out['page']['path']} made from the document ({out['format']}, "
                 f"trust {out['trust']}; to take it back: organise_wiki delete that page)."]
    if out.get("images"):
        parts.append(f"{len(out['images'])} image(s) in the wiki media folder.")
    parts.extend(out.get("notes") or [])
    return " ".join(parts)
