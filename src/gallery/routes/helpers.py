"""Gallery helpers: schemas, EXIF, owner filter."""

"""Gallery routes — browsable library for photos and AI-generated images."""

import logging
from datetime import datetime
from typing import Dict, Any, Optional

from pydantic import BaseModel

from core.database import GalleryImage, utc_iso
from core.deps import _auth_disabled

logger = logging.getLogger(__name__)


class GalleryPatch(BaseModel):
    tags: Optional[str] = None
    favorite: Optional[bool] = None
    album_id: Optional[str] = None


def _extract_exif(content: bytes) -> dict:
    """EXIF fields from image bytes.

    Decoded in image worker; raises ``ImageFailed`` on unopenable image (422)."""
    from src.gallery import image_worker
    meta = image_worker.info(content, decode=True, exif=True)
    result = {"width": meta.get("display_width"), "height": meta.get("display_height")}
    for key in ("camera_make", "camera_model", "gps_lat", "gps_lng"):
        if key in meta:
            result[key] = meta[key]
    if meta.get("taken_at"):
        try:
            result["taken_at"] = datetime.fromisoformat(meta["taken_at"])
        except ValueError:
            pass
    return result


def _source_label(img: GalleryImage) -> str:
    """Plain source label instead of raw ``model`` tag."""
    model = str(getattr(img, "model", "") or "")
    if model == "imported":
        return "Imported"
    from src.gallery.visuals.catalog import source_label
    if model.startswith("make_visual:"):
        return f"Created ({source_label(model, getattr(img, 'animated', None))})"
    if model:
        return source_label(model)
    return "Wiki" if (getattr(img, "source", None) or "wiki") == "wiki" else "Image"


def _image_to_dict(img: GalleryImage, session_name: str = None) -> Dict[str, Any]:
    from src.vault.gallery import image_url
    source = getattr(img, "source", None) or "wiki"
    vault_path = getattr(img, "vault_path", None)
    return {
        "id": img.id,
        "filename": vault_path.rsplit("/", 1)[-1] if vault_path else img.filename,
        "url": image_url(img),
        "source": source,
        "vault_path": vault_path,
        "prompt": img.prompt,
        "caption": img.caption or "",
        "ocr_text": getattr(img, "ocr_text", None) or "",
        "model": img.model,
        "source_label": _source_label(img),
        "size": img.size,
        "quality": img.quality,
        "tags": img.tags or "",
        "ai_tags": img.ai_tags or "",
        "user_tags": img.tags or "",
        "session_id": img.session_id,
        "session_name": session_name,
        "album_id": img.album_id,
        "origin": getattr(img, "origin", None),
        "animated": bool(getattr(img, "animated", False)),
        "is_active": img.is_active,
        "favorite": img.favorite or False,
        "taken_at": img.taken_at.isoformat() if img.taken_at else None,
        "camera": f"{img.camera_make or ''} {img.camera_model or ''}".strip() or None,
        "gps": {"lat": img.gps_lat, "lng": img.gps_lng} if img.gps_lat else None,
        "width": img.width,
        "height": img.height,
        "file_size": img.file_size,
        "created_at": utc_iso(img.created_at),
        "updated_at": utc_iso(img.updated_at),
    }


def _owner_filter(q, user, model_cls=GalleryImage):
    """Owner-filter gallery query.

    No user = auth-disabled single-user (no filter) or unresolved user with auth on (fail closed)."""
    from core.owner_identity import owner_clause
    return q.filter(owner_clause(model_cls.owner, user, empty="all" if _auth_disabled() else "none"))


def _human_size(nbytes):
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if abs(nbytes) < 1024:
            return f"{nbytes:.1f} {unit}"
        nbytes /= 1024
    return f"{nbytes:.1f} PB"
