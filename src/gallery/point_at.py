"""What a stored animation was playing at a time, from the render report visual-tool kept with the Gallery item
(beats, camera keys). Owner-checked; read only."""
from __future__ import annotations

from typing import Any, List, Optional, Tuple


def report_of(owner: Any, image_id: str) -> Optional[dict]:
    """The owner's Gallery item's render report, or None (not theirs, gone, or none kept)."""
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == image_id, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        if row is not None:
            db.expunge(row)
    if row is None:
        return None
    spec = vault_gallery.read_spec(row) or {}
    rep = spec.get("render_report")
    return rep if isinstance(rep, dict) else None


def playing_at(rep: dict, t: float, cap: int) -> Tuple[List[dict], Optional[Tuple[int, dict]]]:
    """(beats running at ``t`` (t0 <= t < t1, at most ``cap``), (index, camera key in force) or None)."""
    beats = []
    for b in rep.get("beats") or []:
        if not isinstance(b, dict) or b.get("status") in ("replaced", "ignored"):
            continue
        t0, t1 = b.get("t0"), b.get("t1")
        if isinstance(t0, (int, float)) and isinstance(t1, (int, float)) and t0 - 1e-6 <= t < t1 + 1e-6:
            beats.append(b)
    keys = [k for k in ((rep.get("camera") or {}).get("keys") or []) if isinstance(k, dict)]
    live = [(i, k) for i, k in enumerate(keys) if isinstance(k.get("t"), (int, float)) and k["t"] <= t + 1e-6]
    return beats[:cap], (live[-1] if live else None)
