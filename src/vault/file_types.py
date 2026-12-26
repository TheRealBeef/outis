"""File types the wiki stores.

One allowlist (``constants.VAULT_FILE_TYPES``), grouped. Programs and scripts are refused; content is sniffed
against the extension's group (client MIME never used). Serving: image / video / audio / PDF inline, the rest
as a download with a safe type.
"""
from __future__ import annotations

import os
from typing import Dict, Optional, Tuple

from src.vault.store import VaultError


def _c():
    from src import constants
    return constants


def ext_of(name: str) -> str:
    return os.path.splitext(str(name or ""))[1].lower()


def all_types() -> Dict[str, str]:
    """{ext: served type} over every group."""
    return {e: t for group in _c().VAULT_FILE_TYPES.values() for e, t in group.items()}


def group_of(name: str) -> Optional[str]:
    ext = ext_of(name)
    for group, types in _c().VAULT_FILE_TYPES.items():
        if ext in types:
            return group
    return None


def is_wiki_file(name: str) -> bool:
    """Name has an allowed type (any group)."""
    return group_of(name) is not None


def inline(name: str) -> bool:
    """Shown in the browser (image, video, audio, PDF); everything else downloads."""
    return group_of(name) in _c().VAULT_FILE_INLINE_GROUPS or ext_of(name) == ".pdf"


def served_type(name: str) -> str:
    return all_types().get(ext_of(name)) or "application/octet-stream"


def max_bytes(name: str) -> int:
    c = _c()
    group = group_of(name)
    if group == "video":
        return c.VAULT_VIDEO_MAX_BYTES
    return c.VAULT_FILE_GROUP_MAX_BYTES.get(group or "", c.VAULT_FILE_MAX_BYTES)


def stored_max_bytes(name: str) -> int:
    """Cap for files the app writes itself and serves / indexes (visual-tool output up to the Max visual size
    range); uploads keep ``max_bytes``."""
    c = _c()
    if group_of(name) == "image":
        return max(max_bytes(name), c.VISUAL_OUTPUT_MAX_MB_RANGE[1] * c.BYTES_PER_MB)
    return max_bytes(name)


def allowed_line() -> str:
    """Short list of the allowed types, by group (error text, tool text)."""
    return "; ".join(f"{g}: {' '.join(e.lstrip('.') for e in types)}" for g, types in _c().VAULT_FILE_TYPES.items())


def refusal(name: str) -> Optional[str]:
    """Why ``name`` can't be stored by its type alone, or None."""
    ext = ext_of(name)
    base = os.path.basename(str(name or "")) or "this file"
    if ext in _c().VAULT_REFUSED_FILE_EXTS:
        return f"{base}: programs, scripts and web pages ({ext}) can't be stored in the wiki"
    if group_of(name) is None:
        return f"{base}: the wiki doesn't store {ext or 'files without an extension'} files ({allowed_line()})"
    return None


# ── content sniffing ──────────────────────────────────────────────────────

_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP = (b"PK\x03\x04", b"PK\x05\x06")
_MP4_BOXES = (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip", b"pnot")


def _text_head(head: bytes) -> Optional[str]:
    """Head as text (UTF-8, else Latin-1), or None when it looks binary."""
    if b"\x00" in head:
        return None
    for bom in (b"\xef\xbb\xbf",):
        if head.startswith(bom):
            head = head[len(bom):]
    ctrl = sum(1 for b in head if b < 32 and b not in (9, 10, 12, 13, 27))
    if head and ctrl * 100 > len(head):
        return None
    try:
        return head.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.start >= len(head) - 3:
            return head[:exc.start].decode("utf-8")
        return head.decode("latin-1")


def _xml_like(text: str) -> bool:
    return text.lstrip().startswith("<")


def _magic_ok(ext: str, group: str, head: bytes) -> bool:
    if group == "image":
        if ext == ".png":
            return head.startswith(b"\x89PNG\r\n\x1a\n")
        if ext in (".jpg", ".jpeg"):
            return head.startswith(b"\xff\xd8")
        if ext == ".gif":
            return head.startswith((b"GIF87a", b"GIF89a"))
        if ext == ".webp":
            return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
        if ext == ".bmp":
            return head.startswith(b"BM")
        if ext == ".avif":
            return head[4:8] == b"ftyp"
        if ext == ".svg":
            text = _text_head(head)
            return text is not None and _xml_like(text)
    if group == "video":
        if ext in (".webm", ".mkv"):
            return head.startswith(b"\x1a\x45\xdf\xa3")
        return head[4:8] in _MP4_BOXES
    if group == "audio":
        if ext == ".mp3":
            return head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)
        if ext == ".m4a":
            return head[4:8] == b"ftyp"
        if ext in (".ogg", ".oga", ".opus"):
            return head.startswith(b"OggS")
        if ext == ".wav":
            return head[:4] == b"RIFF" and head[8:12] == b"WAVE"
        if ext == ".flac":
            return head.startswith(b"fLaC")
    if group == "document":
        if ext == ".pdf":
            return head.startswith(b"%PDF-")
        if ext in (".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp"):
            return head.startswith(_ZIP)
        if ext in (".doc", ".xls", ".ppt"):
            return head.startswith(_OLE)
        if ext == ".rtf":
            return head.startswith(b"{\\rtf")
    if group == "archive":
        if ext == ".zip":
            return head.startswith(_ZIP)
        if ext == ".7z":
            return head.startswith(b"7z\xbc\xaf\x27\x1c")
        if ext in (".gz", ".tgz"):
            return head.startswith(b"\x1f\x8b")
        if ext == ".tar":
            return head[257:262] == b"ustar"
    if group == "model":
        if ext in (".3mf", ".fcstd", ".f3d"):
            return head.startswith(_ZIP)
        if ext == ".glb":
            return head.startswith(b"glTF")
        if ext == ".ply":
            return head.startswith(b"ply")
        if ext == ".blend":
            return head.startswith(b"BLENDER")
        if ext == ".stl" and not head.startswith(b"solid"):
            return len(head) >= 84
        text = _text_head(head)
        if text is None:
            return False
        if ext in (".step", ".stp"):
            return text.lstrip().upper().startswith("ISO-10303-21")
        if ext == ".gltf":
            return text.lstrip()[:1] == "{"
        return True
    if group == "data":
        text = _text_head(head)
        if text is None:
            return False
        body = text.lstrip()
        if ext in (".json", ".geojson", ".canvas"):
            return not body or body[0] in "{["
        if ext in (".xml", ".gpx", ".kml"):
            return _xml_like(body)
        if ext == ".ics":
            return body[:15].upper() == "BEGIN:VCALENDAR"
        if ext == ".vcf":
            return body[:11].upper() == "BEGIN:VCARD"
        return True
    return False


def check(name: str, head: bytes) -> str:
    """Group of ``name`` when its type is allowed and ``head`` (first bytes) matches it; else VaultError."""
    why = refusal(name)
    if why:
        raise VaultError(why)
    group = group_of(name) or ""
    if not _magic_ok(ext_of(name), group, bytes(head[:_c().VAULT_FILE_SNIFF_BYTES])):
        base = os.path.basename(str(name or ""))
        raise VaultError(f"{base}: the content is not a {ext_of(name).lstrip('.')} file (refused)")
    return group


def check_file(path, name: Optional[str] = None) -> str:
    """``check`` on a file's head."""
    with open(path, "rb") as fh:
        head = fh.read(_c().VAULT_FILE_SNIFF_BYTES)
    return check(name or os.path.basename(str(path)), head)


def serving(name: str, *, download: bool = False) -> Tuple[str, Dict[str, str]]:
    """(content type, headers) for ``/api/vault/file``: inline types inline (PDF without ``sandbox`` so the
    browser viewer runs), everything else ``attachment``; always ``nosniff`` + the sandbox CSP."""
    from urllib.parse import quote
    c = _c()
    media = served_type(name)
    show = inline(name) and not download
    pdf = ext_of(name) == ".pdf" and show
    csp = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'" if pdf else c.FILE_SANDBOX_CSP
    headers = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": csp,
               "Cache-Control": "private, max-age=300"}
    if pdf:
        headers["Content-Disposition"] = "inline"
    elif not show:
        base = os.path.basename(str(name or "")) or "file"
        ascii_name = base.encode("ascii", "replace").decode().replace('"', "_").replace("?", "_")
        headers["Content-Disposition"] = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(base)}"
    return media, headers
