"""inspect_media paths outside the workspace: a Gallery image (``gallery:<id>`` or its bare id) and a wiki file
(``wiki:<path>``, the ``/api/vault/file?path=...`` link visual-tool returns, or a plain wiki path such as
``Attachments/Scene 2.webp`` when no workspace file has that name). Owner-checked; trust from how the file
got there: app-made and the user's own Gallery images are own, other wiki files follow their recorded copy
(src/vault/file_preview.py ``level``), unknown = outside."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlsplit

_ID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_LINK_PREFIX = "/api/vault/file?"


class MediaRefError(ValueError):
    pass


def _owner(ctx: Any) -> Optional[str]:
    return (ctx or {}).get("owner") if isinstance(ctx, dict) else None


def _gallery_row(owner: Optional[str], *, image_id: str = "", vault_path: str = ""):
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        q = q.filter(GalleryImage.id == image_id) if image_id else q.filter(GalleryImage.vault_path == vault_path)
        row = q.first()
        if row is not None:
            db.expunge(row)
        return row


def _wiki_file(owner: Optional[str], rel: str) -> Tuple[Path, str]:
    from src.vault import extras as vault_extras, store as vs
    path, _served = vault_extras.file_for(owner or None, rel)
    return path, vs.rel_path(vs.owner_root(owner or None), path)


def _outside(owner: Optional[str], rel: str, path: Path, row) -> bool:
    """A recorded outside copy or an outside-marked upload of the same bytes wins; then own Gallery origins; then
    the recorded level (none = outside)."""
    import hashlib
    from src import constants as C
    from src.trust import upload_trust
    from src.vault import file_preview, trust as vault_trust
    if row is None:
        row = _gallery_row(owner, vault_path=rel)
    level = file_preview.level(owner or None, rel)
    if level != vault_trust.UNKNOWN and not vault_trust.is_trusted(level):
        return True
    digest = (row.file_hash if row is not None else "") or hashlib.sha256(path.read_bytes()).hexdigest()
    if upload_trust.outside_by_hash(owner, digest):
        return True
    if row is not None and row.origin in C.GALLERY_OWN_ORIGINS:
        return False
    return not vault_trust.is_trusted(level)


def _link_rel(raw: str) -> str:
    return unquote((parse_qs(urlsplit(raw).query).get("path") or [""])[0])


def explicit(raw: str) -> bool:
    """``raw`` names a Gallery image or wiki file by form (not a workspace path)."""
    low = raw.strip().lower()
    return low.startswith(("gallery:", "wiki:", _LINK_PREFIX)) or bool(_ID_RE.fullmatch(raw.strip()))


def resolve(raw: str, ctx: Any, *, workspace_missing: bool = False) -> Optional[Tuple[Path, Dict[str, Any]]]:
    """(file, result flags) for a Gallery / wiki reference, None when ``raw`` is not one. A plain relative path
    counts only with ``workspace_missing`` (no such workspace file). Raises MediaRefError / FileNotFoundError."""
    from src.vault.store import VaultError
    raw = str(raw or "").strip()
    owner = _owner(ctx)
    low = raw.lower()
    row = None
    try:
        if low.startswith("gallery:") or _ID_RE.fullmatch(raw):
            image_id = raw.split(":", 1)[1].strip() if low.startswith("gallery:") else raw
            row = _gallery_row(owner, image_id=image_id)
            if row is None or not row.vault_path:
                if not low.startswith("gallery:"):
                    return None
                raise FileNotFoundError(f"No Gallery image {image_id}; manage_gallery list shows ids.")
            rel = row.vault_path
        elif low.startswith("wiki:"):
            rel = raw.split(":", 1)[1].strip()
        elif low.startswith(_LINK_PREFIX):
            rel = _link_rel(raw)
        elif workspace_missing and raw and not raw.startswith("/"):
            rel = raw
        else:
            return None
        if not rel:
            raise MediaRefError("inspect_media: give the wiki file path, e.g. wiki:Attachments/Scene.webp")
        try:
            path, rel = _wiki_file(owner, rel)
        except VaultError as exc:
            if workspace_missing and not explicit(raw):
                return None
            raise FileNotFoundError(f"wiki file {rel}: {exc}") from exc
    except VaultError as exc:
        raise MediaRefError(str(exc)) from exc
    if row is None:
        row = _gallery_row(owner, vault_path=rel)
    # The delivered file itself is looked at (an SVG is frozen at chosen times, never re-rendered from its
    # spec)
    flags: Dict[str, Any] = {"media_source": {"wiki_path": rel, **({"gallery_id": row.id} if row is not None else {})}}
    if _outside(owner, rel, path, row):
        flags["untrusted_content"] = True
    return path, flags


def visual_row(path: Path, ctx: Any, gallery_id: str = ""):
    """(Gallery row, how it was found) of a visual-tool file: by id (gallery: / a wiki path), else by the file's
    bytes (a workspace save_copy of the same render); (None, "") when none."""
    import hashlib
    owner = _owner(ctx)
    row = _gallery_row(owner, image_id=gallery_id) if gallery_id else None
    if row is not None:
        return row, "id"
    try:
        digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None, ""
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.is_active == True, GalleryImage.file_hash == digest)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.filter(GalleryImage.model.like("make_visual:%")).first()
        if row is not None:
            db.expunge(row)
    return (row, "same bytes") if row is not None else (None, "")
