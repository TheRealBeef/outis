"""Chat images on chat delete; files kept."""

from __future__ import annotations


def preserve_session_images(session_id: str, db) -> None:
    """Detach gallery images before chat removal; keep files and albums."""
    from core.database import GalleryImage

    db.query(GalleryImage).filter(GalleryImage.session_id == session_id).update(
        {GalleryImage.session_id: None}, synchronize_session=False
    )
