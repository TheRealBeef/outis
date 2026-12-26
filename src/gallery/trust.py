"""Gallery caption provenance, Trust window store.

Untrusted: ``*:outside``, ``other``, unknown (fail closed).
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

STORE = "gallery"
USER, AGENT, AGENT_OUTSIDE, VISION, VISION_OUTSIDE, APP, OTHER = (
    "user", "agent", "agent:outside", "vision", "vision:outside", "app", "other")
TRUSTED_SOURCES = frozenset({USER, AGENT, VISION, APP})
_WORDS = {USER: "you", AGENT: "the agent", VISION: "the vision model", APP: "the app",
          AGENT_OUTSIDE: "the agent after outside content", VISION_OUTSIDE: "the vision model on an outside upload",
          OTHER: "another account or an API token", None: "an unknown author"}


def is_status_line(text: Any) -> bool:
    """Vision status/error line, not caption."""
    s = str(text or "").strip()
    return len(s) >= 2 and s[0] == "[" and s[-1] == "]" and "\n" not in s and s.count("[") == 1


def fingerprint(caption: Any) -> str:
    return hashlib.sha256(str(caption or "").encode("utf-8", "replace")).hexdigest()


def default_source() -> str:
    """Caption source now, by run taint. No run = app."""
    try:
        from src.vault import trust as vault_trust
        taint = vault_trust.run_taint()
    except Exception:
        return AGENT_OUTSIDE
    return AGENT if taint is False else AGENT_OUTSIDE


def vision_source(upload_row: Optional[Dict[str, Any]], owner: Any) -> str:
    """Vision description: trusted when upload is."""
    try:
        from src.trust import upload_trust
        return VISION if upload_trust.row_trusted(dict(upload_row or {}), owner) else VISION_OUTSIDE
    except Exception:
        return VISION_OUTSIDE


def set_caption(img: Any, text: Any, source: str) -> None:
    """Write ``img.caption`` with source."""
    text = str(text or "").strip()
    if (img.caption or "") == text and source != USER and getattr(img, "caption_source", None):
        return
    img.caption = text
    img.caption_source = source if text else None


def source_trusted(source: Any) -> bool:
    return str(source or "") in TRUSTED_SOURCES


def _uploads_by_hash(owner: Any) -> Dict[str, bool]:
    """file hash -> owner's upload of those bytes trusted now."""
    try:
        from src.trust import upload_trust
        out: Dict[str, bool] = {}
        for row in upload_trust._index().values():
            if not isinstance(row, dict) or not row.get("hash") \
                    or str(row.get("owner") or "") != str(owner or ""):
                continue
            h = str(row["hash"])
            out[h] = out.get(h, True) and upload_trust.row_trusted(row, owner)
        return out
    except Exception:
        logger.debug("upload trust by hash not read", exc_info=True)
        return {}


def _trusted_now(img: Any, uploads: Dict[str, bool]) -> bool:
    """Source trust now; vision caption follows its upload."""
    src = getattr(img, "caption_source", None)
    if src in (VISION, VISION_OUTSIDE):
        now = uploads.get(str(getattr(img, "file_hash", "") or ""))
        if now is not None:
            return now
    return source_trusted(src)


# ── Trust window store ────────────────────────────────────────────────────

def _rows(sess, owner: Any, image_id: Optional[str] = None):
    from core.database import GalleryImage
    q = sess.query(GalleryImage).filter(GalleryImage.is_active == True)  # noqa: E712
    o = str(owner or "") or None
    q = q.filter(GalleryImage.owner == o) if o else q.filter(GalleryImage.owner.is_(None))
    if image_id is not None:
        q = q.filter(GalleryImage.id == image_id)
    return q


def _marked(owner: Any, ids: List[str]) -> Dict[str, set]:
    from core.database import TrustMark
    from src.trust import review as trust_review
    if not ids:
        return {}
    out: Dict[str, set] = {}
    sess = trust_review._db()
    try:
        from core.database import in_chunks
        for part in in_chunks(ids):
            for item_id, fp in sess.query(TrustMark.item_id, TrustMark.fp).filter(
                    TrustMark.owner == str(owner or ""), TrustMark.store == STORE,
                    TrustMark.item_id.in_(part), TrustMark.action == "trusted",
                    TrustMark.undone_at.is_(None)).all():
                out.setdefault(item_id, set()).add(fp)
    finally:
        sess.close()
    return out


def caption_trusted(owner: Any, img: Any) -> bool:
    """Caption is owner's own text, or none."""
    caption = str(getattr(img, "caption", "") or "").strip()
    if not caption or _trusted_now(img, _uploads_by_hash(owner)):
        return True
    return fingerprint(caption) in _marked(owner, [img.id]).get(img.id, set())


def _title(img: Any) -> str:
    return str(img.prompt or img.filename or img.id)[:200]


def _item(img: Any, **extra) -> Dict[str, Any]:
    from src.trust import review as trust_review
    src = getattr(img, "caption_source", None)
    if src == VISION and extra.pop("vision_untrusted", False):
        src = VISION_OUTSIDE
    extra.pop("vision_untrusted", None)
    words = _WORDS.get(src, src or _WORDS[None])
    prov = f"Gallery caption written by {words}." if src else "Gallery caption of unknown origin."
    return trust_review._item(STORE, img.id, _title(img), f"caption by {words}", prov,
                              img.updated_at or img.created_at, fingerprint(img.caption), **extra)


def trust_items(owner: Any) -> List[Dict[str, Any]]:
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as sess:
        uploads = _uploads_by_hash(owner)
        rows = [r for r in _rows(sess, owner).filter(GalleryImage.caption.isnot(None), GalleryImage.caption != "").all()
                if not _trusted_now(r, uploads)
                and not (r.caption_source in (VISION, VISION_OUTSIDE) and is_status_line(r.caption))]
        marked = _marked(owner, [r.id for r in rows])
        return [_item(r, vision_untrusted=True) for r in rows if fingerprint(r.caption) not in marked.get(r.id, set())]


def _get(owner: Any, image_id: str):
    from core.database import SessionLocal
    from src.trust.review import TrustError
    with SessionLocal() as sess:
        img = _rows(sess, owner, image_id).first()
        if img is None:
            raise TrustError(404, "Image not found")
        sess.expunge(img)
        return img


def trust_detail(owner: Any, image_id: str) -> Tuple[Dict[str, Any], str]:
    img = _get(owner, image_id)
    trusted = caption_trusted(owner, img)
    return _item(img, trusted=trusted, vision_untrusted=not trusted), str(img.caption or "")


def trust_mark(owner: Any, image_id: str, fp: str) -> Dict[str, Any]:
    from src.trust import review as trust_review
    from src.trust.review import TrustError
    img = _get(owner, image_id)
    if fingerprint(img.caption) != fp:
        raise TrustError(409, "The caption changed since you looked at it. Look at it again first.")
    if caption_trusted(owner, img):
        raise TrustError(400, "This caption is already trusted.")
    return trust_review._record_mark(owner, STORE, img.id, _title(img), fp,
                                     prev={"caption_source": img.caption_source})
