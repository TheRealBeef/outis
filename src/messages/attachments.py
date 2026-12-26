"""Messages with pictures: ``send_user`` ``attach`` refs -> stored picture items.

A ref is what the agent already holds: a Gallery image id (visual-tool "Image ID"), a wiki file path
(visual-tool "wiki file", ``Attachments/...``) or a workspace image file (copied into uploads, owner-scoped).
Never read out of the message text. Item: {kind gallery|wiki|upload, ref, id, path, url, alt, model, animated,
format, size}; gallery / wiki items point at the owner's wiki file (Render final keeps them current), upload
items at ``/api/upload/<id>``.
"""
from __future__ import annotations

import io
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class AttachError(ValueError):
    pass


def _allowed() -> str:
    from src.constants import MESSAGE_ATTACH_TYPES
    return ", ".join(t.lstrip(".") for t in MESSAGE_ATTACH_TYPES)


def _help() -> str:
    from src.constants import MESSAGE_ATTACH_MAX, MESSAGE_ATTACH_MAX_BYTES
    return (f"attach takes up to {MESSAGE_ATTACH_MAX} refs: a Gallery Image ID from a visual tool, a wiki file path "
            f"(e.g. Attachments/weather.webp) or a workspace image path; types {_allowed()}, each up to "
            f"{MESSAGE_ATTACH_MAX_BYTES // 1_000_000} MB.")


def _ext_ok(name: str) -> bool:
    from src.constants import MESSAGE_ATTACH_TYPES
    return os.path.splitext(str(name or ""))[1].lower() in MESSAGE_ATTACH_TYPES


def _file_url(rel: str, file_hash: str = "") -> str:
    from src.vault.extras import file_url
    return file_url(rel) + (f"&v={file_hash[:10]}" if file_hash else "")


def _gallery_row(owner: str, image_id: str):
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == image_id, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        if row is not None:
            db.expunge(row)
        return row


def _gallery_by_path(owner: str, rel: str):
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.vault_path == rel, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        if row is not None:
            db.expunge(row)
        return row


def _from_row(row, ref: str) -> Dict[str, Any]:
    rel = str(row.vault_path or "")
    size = f"{row.width}x{row.height}" if row.width and row.height else str(row.size or "")
    return {"kind": "gallery", "ref": ref, "id": row.id, "path": rel, "url": _file_url(rel, row.file_hash or ""),
            "alt": str(row.caption or row.prompt or "").strip()[:500], "model": str(row.model or ""),
            "animated": bool(row.animated), "format": os.path.splitext(rel)[1].lstrip(".").lower(), "size": size}


def _gallery(owner: str, ref: str) -> Optional[Dict[str, Any]]:
    row = _gallery_row(owner, ref)
    if row is None:
        return None
    if not row.vault_path or not _ext_ok(row.vault_path):
        raise AttachError(f"{ref!r} is a Gallery item but not a picture ({_allowed()}).")
    _size_ok(ref, _vault_abs(owner, row.vault_path))
    return _from_row(row, ref)


def _vault_abs(owner: str, rel: str):
    from src.vault import extras as vault_extras
    from src.vault.store import VaultError
    try:
        return vault_extras.file_for(owner, rel)[0]
    except VaultError:
        return None


def _size_ok(ref: str, path) -> None:
    from src.constants import MESSAGE_ATTACH_MAX_BYTES
    if path is None:
        raise AttachError(f"{ref!r}: the picture's file is gone.")
    if os.path.getsize(path) > MESSAGE_ATTACH_MAX_BYTES:
        raise AttachError(f"{ref!r} is over {MESSAGE_ATTACH_MAX_BYTES // 1_000_000} MB; attach a smaller render.")


def _wiki(owner: str, ref: str) -> Optional[Dict[str, Any]]:
    from src.vault import extras as vault_extras, store as vs
    from src.vault.store import VaultError
    try:
        path, _media = vault_extras.file_for(owner, ref)
    except VaultError:
        return None
    rel = vs.rel_path(vs.owner_root(owner), path)
    if not _ext_ok(rel):
        raise AttachError(f"{ref!r} is a wiki file but not a picture ({_allowed()}).")
    _size_ok(ref, path)
    row = _gallery_by_path(owner, rel)
    if row is not None:
        return _from_row(row, ref)
    return {"kind": "wiki", "ref": ref, "id": "", "path": rel, "url": _file_url(rel), "alt": "", "model": "",
            "animated": False, "format": os.path.splitext(rel)[1].lstrip(".").lower(), "size": ""}


def _workspace(owner: str, ref: str, session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    from src.gallery import visual_import as VI
    from src.gallery.visuals import VisualError
    try:
        path = VI.resolve(ref, owner, session_id)
    except VisualError:
        return None
    if not os.path.isfile(path):
        return None
    if not _ext_ok(path):
        raise AttachError(f"{ref!r} is a workspace file but not a picture ({_allowed()}).")
    _size_ok(ref, path)
    return {"kind": "upload", "ref": ref, "id": "", "path": "", "url": "", "_copy": path, "alt": "", "model": "",
            "animated": False, "format": os.path.splitext(path)[1].lstrip(".").lower(), "size": ""}


def _copy_workspace(item: Dict[str, Any], owner: str, session_id: Optional[str]) -> None:
    path = item.pop("_copy")
    with open(path, "rb") as fh:
        data = fh.read()
    meta = _save_upload(data, os.path.basename(path), owner, session_id)
    item.update(id=meta["id"], url=f"/api/upload/{meta['id']}")


def _save_upload(data: bytes, name: str, owner: str, session_id: Optional[str]) -> Dict[str, Any]:
    from starlette.datastructures import UploadFile
    from src.tools.utils import get_upload_handler
    handler = get_upload_handler()
    if handler is None:
        raise AttachError("uploads are not available here; attach a Gallery image or wiki file instead.")
    try:
        meta = handler.save_upload(UploadFile(io.BytesIO(data), filename=name), "agent", owner=owner or None)
    except Exception as exc:
        raise AttachError(f"{name}: could not store it ({getattr(exc, 'detail', '') or exc}).") from exc
    if session_id:
        try:
            from src.workspace.files import place_chat_upload
            place_chat_upload(owner, session_id, meta["id"], handler)
        except Exception:
            logger.debug("message picture not placed in the chat's Uploads", exc_info=True)
    return meta


def resolve(refs: Any, *, owner: str, session_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """``attach`` -> picture items (in order, duplicates dropped). Raises AttachError naming the bad ref."""
    from src.constants import MESSAGE_ATTACH_MAX, MESSAGE_ATTACH_REF_CHARS
    if refs in (None, "", []):
        return []
    if isinstance(refs, str):
        refs = [refs]
    if not isinstance(refs, list) or not all(isinstance(r, str) for r in refs):
        raise AttachError("attach must be a list of strings. " + _help())
    clean = list(dict.fromkeys(r.strip() for r in refs if r.strip()))
    if len(clean) > MESSAGE_ATTACH_MAX:
        raise AttachError(f"attach has {len(clean)} refs; one message holds at most {MESSAGE_ATTACH_MAX}. "
                          "Split them over two messages.")
    out: List[Dict[str, Any]] = []
    for ref in clean:
        if len(ref) > MESSAGE_ATTACH_REF_CHARS:
            raise AttachError(f"attach ref is {len(ref)} characters; " + _help())
        item = _gallery(owner, ref) or _wiki(owner, ref) or _workspace(owner, ref, session_id)
        if item is None:
            raise AttachError(f"{ref!r} is not one of your Gallery images, wiki files or workspace files. " + _help())
        out.append(item)
    for item in out:
        if item.get("_copy"):
            _copy_workspace(item, owner, session_id)
    return out


def refresh(owner: str, items: Any) -> List[Dict[str, Any]]:
    """Stored items as shown now: Gallery ones take the image's current file (Render final, rename); a gone
    Gallery image is marked ``missing``."""
    items = [dict(i) for i in (items or []) if isinstance(i, dict) and i.get("url")]
    ids = [i["id"] for i in items if i.get("kind") == "gallery" and i.get("id")]
    if not ids:
        return items
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id.in_(ids), GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        rows = {r.id: r for r in q.all()}
        for i in items:
            if i.get("kind") != "gallery":
                continue
            row = rows.get(i.get("id"))
            if row is None:
                i["missing"] = True
            elif row.vault_path:
                fresh = _from_row(row, i.get("ref") or row.id)
                i.update({k: fresh[k] for k in ("path", "url", "alt", "model", "animated", "format", "size")})
    return items


def card(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What a client draws (chat card, app notification): no refs back to the agent's workspace."""
    return [{k: i.get(k) for k in ("kind", "id", "url", "alt", "model", "animated", "format", "size")}
            for i in items or [] if isinstance(i, dict) and i.get("url") and not i.get("missing")]


def model_note(items: List[Dict[str, Any]]) -> str:
    if not items:
        return ""
    n = len(items)
    return f" With {n} picture{'s' if n != 1 else ''}."


def still_bytes(owner: str, item: Dict[str, Any]) -> Optional[Tuple[bytes, str, str]]:
    """(bytes, mime, filename) of a picture as a still an email client shows (animation / SVG -> its poster,
    WebP -> PNG), within NOTIFY_EMAIL_IMAGE_MAX_BYTES; None = send the link line instead."""
    from src.constants import NOTIFY_EMAIL_IMAGE_MAX_BYTES
    try:
        path = _item_path(owner, item)
        if path is None:
            return None
        from pathlib import Path
        path = Path(path)
        mime = _mime(path.name)
        if item.get("kind") in ("gallery", "wiki") or path.suffix.lower() == ".svg" or item.get("animated"):
            from src.vault import gallery as vault_gallery
            hit = vault_gallery.thumb_for(path)
            if hit is not None:
                path, mime = hit
        if path.suffix.lower() == ".svg":
            return None
        data = path.read_bytes()
        if mime not in ("image/png", "image/jpeg", "image/gif"):
            data, mime = _to_png(data), "image/png"
        if not data or len(data) > NOTIFY_EMAIL_IMAGE_MAX_BYTES:
            return None
        stem = os.path.splitext(os.path.basename(item.get("path") or item.get("ref") or "picture"))[0] or "picture"
        return data, mime, f"{stem}.{mime.split('/')[1].replace('jpeg', 'jpg')}"
    except Exception:
        logger.debug("message picture still not read", exc_info=True)
        return None


def _mime(name: str) -> str:
    from src.constants import VAULT_FILE_TYPES
    return VAULT_FILE_TYPES["image"].get(os.path.splitext(name)[1].lower(), "application/octet-stream")


def _to_png(data: bytes) -> bytes:
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        im.seek(0)
        buf = io.BytesIO()
        im.convert("RGBA").save(buf, format="PNG")
        return buf.getvalue()


def _item_path(owner: str, item: Dict[str, Any]):
    if item.get("kind") in ("gallery", "wiki") and item.get("path"):
        return _vault_abs(owner, item["path"])
    if item.get("kind") == "upload" and item.get("id"):
        from src.tools.utils import get_upload_handler
        handler = get_upload_handler()
        if handler is None:
            return None
        try:
            meta = handler.resolve_upload(item["id"], owner=owner or None, allow_admin=False)
        except Exception:
            return None
        p = str((meta or {}).get("path") or "") if isinstance(meta, dict) else ""
        return p if p and os.path.isfile(p) else None
    return None


def link_lines(items: List[Dict[str, Any]], open_link: str = "") -> str:
    """Text for a channel without pictures: one line per picture, where to see it."""
    if not items:
        return ""
    from src.settings.env import public_base_url
    base = public_base_url()
    where = f"{base}/{open_link}" if base and open_link else "the message in Outis"
    return "\n".join(f"Picture: {i.get('alt') or 'attached picture'} (see {where})" for i in items)
