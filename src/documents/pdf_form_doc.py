"""PDF form fields <-> document editor markdown bridge."""

import json
import logging
import os
import re
import uuid
from typing import Any, Optional

logger = logging.getLogger(__name__)


_FRONT_MATTER_RE = re.compile(
    r'<!--\s*pdf_form_source\s+upload_id="(?P<upload_id>[^"]+)"(?:\s+fields="(?P<fields>\d+)")?\s*-->'
)

_ANNOTATION_RE = re.compile(
    r'^[ \t]*-\s+(?P<value>.*?)\s*<!--\s*annotation\s+id=(?P<id>[\w-]+)\s+page=(?P<page>\d+)\s+x=(?P<x>[\d.]+)\s+y=(?P<y>[\d.]+)\s+w=(?P<w>[\d.]+)\s+h=(?P<h>[\d.]+)(?:\s+kind=(?P<kind>\w+))?(?:\s+lh=(?P<lh>[\d.]+))?(?:\s+fs=(?P<fs>[\d.]+))?\s*-->[ \t]*$',
    re.MULTILINE,
)


def _unescape_annotation_value(s: str) -> str:
    """Inverse of JS _escapeAnnotationValue."""
    out: list[str] = []
    i = 0
    n = len(s or "")
    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n:
            nxt = s[i + 1]
            if nxt == "n":
                out.append("\n")
            elif nxt == "\\":
                out.append("\\")
            else:
                out.append(nxt)
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def parse_markdown_annotations(content: str) -> list[dict]:
    """Freeform annotations in doc markdown.
    Each: {id, page, x, y, w, h, kind, line_height, value}; coords page % (0-100)."""
    out: list[dict] = []
    for m in _ANNOTATION_RE.finditer(content or ""):
        # one bad bullet must not drop the rest
        try:
            raw = m.group("value")
            value = "" if raw == "_(empty)_" else _unescape_annotation_value(raw)
            out.append({
                "id": m.group("id"),
                "page": int(m.group("page")),
                "x": float(m.group("x")),
                "y": float(m.group("y")),
                "w": float(m.group("w")),
                "h": float(m.group("h")),
                "kind": m.group("kind") or "text",
                "line_height": float(m.group("lh")) if m.group("lh") else 1.3,
                "font_size": float(m.group("fs")) if m.group("fs") else 11.0,
                "value": value,
            })
        except (ValueError, TypeError) as e:
            logger.warning(f"Skipping malformed annotation bullet near offset {m.start()}: {e}")
            continue
    return out

_PLAIN_FRONT_MATTER_RE = re.compile(
    r'<!--\s*pdf_source\s+upload_id="(?P<upload_id>[^"]+)"\s*-->'
)

_FIELD_BULLET_RE = re.compile(
    r'^\s*-\s+(?P<body>.*?)\s*<!--\s*field=(?P<name>[\w.%-]+)\s+type=(?P<type>\w+)\s*-->\s*$'
)


def _encode_name(name: str) -> str:
    """Percent-encode all but A-Z a-z 0-9 _ . - (older markers hold other letters as they are; decoding
    reads both, here and in static/js/documents/pdfPane.js)."""
    out = []
    for ch in name or "":
        if (ch.isascii() and ch.isalnum()) or ch in ("_", ".", "-"):
            out.append(ch)
        else:
            for b in ch.encode("utf-8"):
                out.append(f"%{b:02X}")
    return "".join(out)


def _decode_name(enc: str) -> str:
    import urllib.parse
    return urllib.parse.unquote(enc or "")
_TEXT_VALUE_RE = re.compile(r'\*\*.+?:\*\*\s*(?P<value>.*)$')
_CHOICE_VALUE_RE = re.compile(r'\*\*.+?\*\*\s*\[[^\]]*\]\s*:\s*(?P<value>.*)$')
_CHECKBOX_VALUE_RE = re.compile(r'^\s*\[(?P<state>[xX ])\]')

_PLACEHOLDERS = {"_(empty)_", "_(not selected)_", "_(empty)_.", "_(unsigned)_"}


def field_schema_path(pdf_path: str) -> str:
    """Field-schema JSON path beside PDF upload."""
    return pdf_path + ".fields.json"


def save_field_schema(pdf_path: str, fields: list[dict[str, Any]]) -> str:
    """Save field schema beside PDF; returns schema path."""
    path = field_schema_path(pdf_path)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(fields, f, indent=2)
    except Exception as e:
        logger.warning(f"Failed to write field schema {path}: {e}")
    return path


def load_field_schema(pdf_path: str) -> Optional[list[dict[str, Any]]]:
    """Field schema for PDF, or None."""
    path = field_schema_path(pdf_path)
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.warning(f"Failed to read field schema {path}: {e}")
        return None


def find_source_upload_id(content: str) -> Optional[str]:
    """upload_id from ``pdf_form_source`` / ``pdf_source`` pointer, or None.
    Rejects malformed ids (traversal) before lookup."""
    from core.upload_refs import is_valid_upload_id

    m = _FRONT_MATTER_RE.search(content or "") or _PLAIN_FRONT_MATTER_RE.search(content or "")
    if not m:
        return None
    upload_id = m.group("upload_id")
    if not is_valid_upload_id(upload_id):
        logger.warning("Ignoring invalid pdf_source upload_id in document content: %r", upload_id)
        return None
    return upload_id


def render_plain_pdf_markdown(upload_id: str, title: str, body_text: Optional[str] = None) -> str:
    """Markdown wrapper for non-form PDF: pointer + title + extracted text."""
    lines: list[str] = [
        f'<!-- pdf_source upload_id="{upload_id}" -->',
        "",
        f"# {title}",
        "",
    ]
    if body_text and body_text.strip():
        lines.append(body_text.strip())
        lines.append("")
    return "\n".join(lines) + "\n"


def create_plain_pdf_document(
    session_id: str,
    upload_id: str,
    title: str,
    body_text: Optional[str] = None,
) -> Optional[str]:
    """Create + activate markdown doc for non-form PDF; doc_id or None."""
    from core.database import SessionLocal, Document, DocumentVersion, Session as DbSession
    from src.tools.impl.document_tools import set_active_document
    from src.documents.wiki import upload_version_source

    content = render_plain_pdf_markdown(upload_id, title, body_text)
    with SessionLocal() as db:
        try:
            doc_id = str(uuid.uuid4())
            ver_id = str(uuid.uuid4())
            _sess = db.query(DbSession).filter(DbSession.id == session_id).first()
            doc = Document(
                id=doc_id,
                session_id=session_id,
                title=title,
                language="markdown",
                current_content=content,
                version_count=1,
                is_active=True,
                owner=_sess.owner if _sess else None,
            )
            ver = DocumentVersion(
                id=ver_id,
                document_id=doc_id,
                version_number=1,
                content=content,
                summary="Imported from PDF",
                source=upload_version_source(doc.owner, upload_id),
            )
            db.add(doc)
            db.add(ver)
            db.commit()
            set_active_document(doc_id)
            return doc_id
        except Exception as e:
            db.rollback()
            logger.error(f"Failed to create plain PDF document: {e}")
            return None


def parse_markdown_to_values(content: str) -> dict[str, Any]:
    """{field_name: value} from rendered markdown via hidden field markers.
    Marker-less lines skipped; placeholders map to ""; checkbox from ``[ ]`` / ``[x]``."""
    values: dict[str, Any] = {}
    for line in (content or "").splitlines():
        m = _FIELD_BULLET_RE.match(line)
        if not m:
            continue
        name = _decode_name(m.group("name"))
        ftype = m.group("type")
        body = m.group("body")

        if ftype == "checkbox":
            cb = _CHECKBOX_VALUE_RE.match(body)
            values[name] = bool(cb and cb.group("state").lower() == "x")
            continue

        raw = ""
        if ftype == "choice":
            cm = _CHOICE_VALUE_RE.search(body)
            if cm:
                raw = cm.group("value").strip()
        else:
            tm = _TEXT_VALUE_RE.search(body)
            if tm:
                raw = tm.group("value").strip()

        if raw in _PLACEHOLDERS:
            raw = ""
        values[name] = raw
    return values


def _checkbox_marker(value: Any) -> str:
    return "[x]" if value else "[ ]"


def _flatten(value: Any) -> str:
    """Collapse newline runs to fit one bullet line."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _format_field_bullet(f: dict[str, Any]) -> str:
    """One form field as markdown bullet; hidden comment holds encoded field name.
    Signature fields carry ``signature:<id>`` inline."""
    label = _flatten(f.get("label")) or f["name"]
    label = label.rstrip().rstrip(":：").rstrip() or label
    name = _encode_name(f["name"])
    ftype = f["type"]
    value = _flatten(f.get("value"))

    if ftype == "checkbox":
        body = f'{_checkbox_marker(value)} **{label}**'
    elif ftype == "choice":
        opts = f.get("options") or []
        opts_str = " / ".join(opts) if opts else ""
        shown = value if value else "_(not selected)_"
        body = f'**{label}** [{opts_str}]: {shown}'
    elif ftype == "signature":
        shown = value if (value and value.startswith("signature:")) else "_(unsigned)_"
        body = f'**{label}:** {shown}'
    else:
        shown = value if value else "_(empty)_"
        body = f'**{label}:** {shown}'

    return f'- {body} <!-- field={name} type={ftype} -->'


def render_form_as_markdown(
    fields: list[dict[str, Any]],
    upload_id: str,
    title: str,
    intro_text: Optional[str] = None,
) -> str:
    """Editable form markdown: pointer, title, intro, one section per page."""
    lines: list[str] = [
        f'<!-- pdf_form_source upload_id="{upload_id}" fields="{len(fields)}" -->',
        "",
        f"# {title}",
        "",
        "Edit values in place — change the text after each label, tick/untick "
        "checkboxes, and pick one of the listed options for choice fields. "
        "When done, click **Export PDF** to download the filled form.",
        "",
    ]
    last_page: Optional[int] = None
    for f in fields:
        if f["page"] != last_page:
            lines.append("")
            lines.append(f"## Page {f['page']}")
            lines.append("")
            last_page = f["page"]
        lines.append(_format_field_bullet(f))

    if intro_text:
        lines.append("")
        lines.append("---")
        lines.append("")
        lines.append("## Original form text")
        lines.append("")
        lines.append(intro_text.strip())

    return "\n".join(lines) + "\n"


def create_form_markdown_document(
    session_id: str,
    fields: list[dict[str, Any]],
    upload_id: str,
    title: str,
    intro_text: Optional[str] = None,
) -> Optional[str]:
    """Create + activate markdown doc for form; doc_id or None.
    Form-ness only via front-matter pointer."""
    from core.database import SessionLocal, Document, DocumentVersion, Session as DbSession
    from src.tools.impl.document_tools import set_active_document
    from src.documents.wiki import upload_version_source

    content = render_form_as_markdown(fields, upload_id, title, intro_text=intro_text)
    with SessionLocal() as db:
        try:
            doc_id = str(uuid.uuid4())
            ver_id = str(uuid.uuid4())
            _sess = db.query(DbSession).filter(DbSession.id == session_id).first()
            doc = Document(
                id=doc_id,
                session_id=session_id,
                title=title,
                language="markdown",
                current_content=content,
                version_count=1,
                is_active=True,
                owner=_sess.owner if _sess else None,
            )
            ver = DocumentVersion(
                id=ver_id,
                document_id=doc_id,
                version_number=1,
                content=content,
                summary="Imported from PDF form",
                source=upload_version_source(doc.owner, upload_id),
            )
            db.add(doc)
            db.add(ver)
            db.commit()
            set_active_document(doc_id)
            return doc_id
        except Exception as e:
            db.rollback()
            logger.error(f"Failed to create form markdown document: {e}")
            return None
