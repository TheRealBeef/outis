"""Gallery albums. Built-in albums are derived from row fields and wiki links (no stored membership, hidden
when empty, never renamed or deleted); user albums are ``GalleryAlbum`` rows, one per image
(``GalleryImage.album_id``; adding to another album moves it), ordered by date, name or hand
(``album_pos``). An album is a folder under the wiki media folder; files follow membership
(``album_folders``). A wiki entry (image a page links or embeds) shows only in the Wiki album and its file
never moves.

One home for routes (``src/gallery/routes/gallery.py``) and the agent tool (``manage_gallery``)."""
from __future__ import annotations

import uuid
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import and_, false, func, or_

from core.database import GalleryAlbum, GalleryImage, utc_iso
from src import constants as c


class AlbumError(ValueError):
    """Refused album change; ``status`` for the route."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


BUILTIN_REFUSED = "Built-in albums follow the files; they can't be renamed, deleted or changed by hand."


def builtin_id(key: str) -> str:
    return c.GALLERY_BUILTIN_PREFIX + key


def builtin_key(album_id: Optional[str]) -> Optional[str]:
    """Key of a built-in album id (``builtin:wiki`` -> ``wiki``), else None."""
    s = str(album_id or "")
    if not s.startswith(c.GALLERY_BUILTIN_PREFIX):
        return None
    key = s[len(c.GALLERY_BUILTIN_PREFIX):]
    return key if key in dict(c.GALLERY_BUILTIN_ALBUMS) else None


def is_builtin(album_id: Optional[str]) -> bool:
    return str(album_id or "").startswith(c.GALLERY_BUILTIN_PREFIX)


def _owner_filter(q, user, model=GalleryImage):
    from src.gallery.routes.helpers import _owner_filter as f
    return f(q, user, model)


def base_query(db, user):
    """Owner's active images, identical wiki copies once."""
    from src.gallery.routes.gallery import _dedupe_wiki_copies
    q = _owner_filter(db.query(GalleryImage).filter(GalleryImage.is_active == True), user)  # noqa: E712
    return _dedupe_wiki_copies(q, GalleryImage)


def wiki_linked(user) -> set:
    from src.vault import gallery as vault_gallery
    return vault_gallery.linked_media(user)


def _in_wiki(linked: set):
    return GalleryImage.vault_path.in_(sorted(linked)) if linked else false()


def not_in_wiki(linked: set):
    return or_(GalleryImage.vault_path.is_(None), ~GalleryImage.vault_path.in_(sorted(linked))) if linked else None


_ORIGIN_OF = {"image_model": c.GALLERY_ORIGIN_IMAGE_MODEL, "uploads": c.GALLERY_ORIGIN_UPLOAD,
              "chat": c.GALLERY_ORIGIN_CHAT, "edited": c.GALLERY_ORIGIN_EDITED}


def builtin_clause(key: str, linked: Optional[set]):
    """SQL filter for built-in album ``key``; Wiki needs ``linked`` (``wiki_linked``)."""
    if key == "wiki":
        return _in_wiki(linked or set())
    if key == "animations":
        return GalleryImage.animated == True  # noqa: E712
    if key == "videos":
        return GalleryImage.origin == c.GALLERY_ORIGIN_VIDEO
    if key == "generated":
        return and_(GalleryImage.origin == c.GALLERY_ORIGIN_GENERATED,
                    or_(GalleryImage.animated.is_(None), GalleryImage.animated == False))  # noqa: E712
    return GalleryImage.origin == _ORIGIN_OF[key]


def get_album(db, album_id: str, user) -> GalleryAlbum:
    """Caller's user album, or AlbumError 404 (built-in ids: 400)."""
    if is_builtin(album_id):
        raise AlbumError(BUILTIN_REFUSED)
    q = db.query(GalleryAlbum).filter(GalleryAlbum.id == str(album_id or ""))
    album = _owner_filter(q, user, GalleryAlbum).first()
    if album is None:
        raise AlbumError("Album not found", 404)
    return album


def _hide_wiki(q, linked: set):
    clause = not_in_wiki(linked)
    return q.filter(clause) if clause is not None else q


def _place(db, user, rows, *, leaving=()) -> Dict[str, Any]:
    """Files follow the rows' albums (commits ``db``); a failed move -> AlbumError, nothing changed."""
    from src.vault import album_folders
    try:
        return album_folders.place(db, user, rows, leaving=leaving)
    except album_folders.MoveFailed as exc:
        db.rollback()
        raise AlbumError(str(exc), 500)


def _folder_rel(album) -> Optional[str]:
    from src.vault import store as vs
    return f"{vs.media_folder().rstrip('/')}/{album.folder}" if album.folder else None


def _row_url(img) -> Optional[str]:
    from src.vault.gallery import image_url
    return image_url(img)


def _album_dict(**kw) -> Dict[str, Any]:
    return {"description": "", "sort": "date", "cover_id": None, "cover_url": None, "cover_animated": False,
            "builtin": False, **kw}


def list_albums(db, user, *, linked: Optional[set] = None, include_empty: bool = False) -> List[Dict[str, Any]]:
    """Built-in albums (non-empty, fixed order) then the user's albums (newest first), with count and cover."""
    out: List[Dict[str, Any]] = []
    base = base_query(db, user)
    if linked is None:
        linked = wiki_linked(user)
    for key, label in c.GALLERY_BUILTIN_ALBUMS:
        q = base.filter(builtin_clause(key, linked))
        if key != "wiki":
            q = _hide_wiki(q, linked)
        count = q.count()
        if not count and not include_empty:
            continue
        cover = q.order_by(GalleryImage.created_at.desc()).first() if count else None
        out.append(_album_dict(id=builtin_id(key), key=key, name=label, builtin=True, count=count,
                               cover_id=cover.id if cover else None, cover_url=_row_url(cover) if cover else None,
                               cover_animated=bool(cover and cover.animated)))
    albums = _owner_filter(db.query(GalleryAlbum), user, GalleryAlbum).order_by(GalleryAlbum.created_at.desc()).all()
    for a in albums:
        q = _hide_wiki(_owner_filter(db.query(GalleryImage).filter(GalleryImage.album_id == a.id,
                                                                   GalleryImage.is_active == True), user),  # noqa: E712
                       linked)
        count = q.count()
        cover = None
        if a.cover_id:
            cover = q.filter(GalleryImage.id == a.cover_id).first()
        if cover is None and count:
            cover = sort_query(q, a.sort or "date").first()
        out.append(_album_dict(id=a.id, name=a.name, description=a.description or "", count=count,
                               sort=a.sort or "date", cover_id=cover.id if cover else None,
                               cover_url=_row_url(cover) if cover else None,
                               cover_animated=bool(cover and cover.animated),
                               created_at=utc_iso(a.created_at)))
    return out


def all_images(db, user, *, linked: Optional[set] = None) -> Dict[str, Any]:
    """The All images card: one-offs (not wiki-linked), count and newest as cover."""
    q = base_query(db, user)
    clause = not_in_wiki(wiki_linked(user) if linked is None else linked)
    if clause is not None:
        q = q.filter(clause)
    count = q.count()
    cover = q.order_by(GalleryImage.created_at.desc()).first() if count else None
    return {"count": count, "cover_id": cover.id if cover else None,
            "cover_url": _row_url(cover) if cover else None, "cover_animated": bool(cover and cover.animated)}


def sort_query(q, sort: str):
    """Order: recent / date (newest first), oldest, name, manual (hand order, then newest)."""
    if sort == "oldest":
        return q.order_by(GalleryImage.created_at.asc())
    if sort == "name":
        return q.order_by(func.lower(GalleryImage.prompt).asc(), GalleryImage.created_at.desc())
    if sort == "manual":
        return q.order_by(GalleryImage.album_pos.is_(None), GalleryImage.album_pos.asc(),
                          GalleryImage.created_at.desc())
    return q.order_by(GalleryImage.created_at.desc())


def filter_album(q, album_id: str, user, *, linked: Optional[set] = None):
    """``q`` narrowed to album ``album_id`` (built-in or the caller's)."""
    if is_builtin(album_id) and not builtin_key(album_id):
        return q.filter(false())
    key = builtin_key(album_id)
    linked = wiki_linked(user) if linked is None else linked
    if key == "wiki":
        return q.filter(builtin_clause(key, linked))
    q = _hide_wiki(q, linked)
    return q.filter(builtin_clause(key, linked)) if key else q.filter(GalleryImage.album_id == str(album_id))


def create_album(db, user, name: str, description: str = "") -> GalleryAlbum:
    name = str(name or "").strip()
    if not name:
        raise AlbumError("Album name required")
    a = GalleryAlbum(id=str(uuid.uuid4()), name=name[:120], description=description or "", owner=user, sort="date")
    from src.vault import album_folders
    album_folders.assign_folder(db, a)
    db.add(a)
    db.commit()
    return a


def _own_images(db, user, ids: Iterable[str]):
    ids = [str(i) for i in ids or [] if i]
    if not ids:
        return []
    rows = _owner_filter(db.query(GalleryImage).filter(GalleryImage.id.in_(ids)), user).all()
    by_id = {r.id: r for r in rows}
    return [by_id[i] for i in dict.fromkeys(ids) if i in by_id]


def add_images(db, album: GalleryAlbum, user, ids: Iterable[str], *, report: Optional[Dict[str, Any]] = None) -> int:
    """Move the caller's images ``ids`` into ``album`` (an image is in one user album), at its end; their files
    move into the album's folder (page-linked ones stay). ``report``: filled with the file moves."""
    rows = _own_images(db, user, ids)
    top = db.query(func.max(GalleryImage.album_pos)).filter(GalleryImage.album_id == album.id).scalar() or 0
    n, changed = 0, []
    for r in rows:
        if r.album_id != album.id:
            n += 1
        if r.album_id != album.id or r.album_pos is None:
            top += 1
            r.album_id, r.album_pos = album.id, top
        changed.append(r)
    out = _place(db, user, changed)
    if report is not None:
        report.update(out)
    return n


def remove_images(db, album: GalleryAlbum, user, ids: Iterable[str], *,
                  report: Optional[Dict[str, Any]] = None) -> int:
    """Out of ``album``; files leave its folder (to their built-in album's folder, else the media folder)."""
    n, changed = 0, []
    for r in _own_images(db, user, ids):
        if r.album_id == album.id:
            r.album_id, r.album_pos = None, None
            changed.append(r)
            n += 1
    if album.cover_id and album.cover_id in {str(i) for i in ids or []}:
        album.cover_id = None
    leaving = [f for f in (_folder_rel(album),) if f]
    out = _place(db, user, changed, leaving=leaving)
    if report is not None:
        report.update(out)
    return n


def set_order(db, album: GalleryAlbum, user, ids: Iterable[str]) -> int:
    """Hand order: ``ids`` first in that order, the rest after; album sort becomes manual."""
    first = [r for r in _own_images(db, user, ids) if r.album_id == album.id]
    seen = {r.id for r in first}
    rest = sort_query(_owner_filter(db.query(GalleryImage).filter(GalleryImage.album_id == album.id), user),
                      "manual").all()
    for pos, r in enumerate(first + [r for r in rest if r.id not in seen], start=1):
        r.album_pos = pos
    album.sort = "manual"
    db.commit()
    return len(first)


def update_album(db, album: GalleryAlbum, user, data: Dict[str, Any]) -> None:
    renamed_from = None
    if data.get("name") is not None:
        name = str(data["name"]).strip()
        if not name:
            raise AlbumError("Album name required")
        if name[:120] != album.name:
            from src.vault import album_folders
            renamed_from = _folder_rel(album)
            album.name = name[:120]
            album_folders.assign_folder(db, album)
    if data.get("description") is not None:
        album.description = str(data["description"])
    if data.get("sort") is not None:
        if data["sort"] not in c.GALLERY_ALBUM_SORTS:
            raise AlbumError("sort must be one of " + ", ".join(c.GALLERY_ALBUM_SORTS))
        album.sort = data["sort"]
    if data.get("cover_id") is not None:
        cover_id = data["cover_id"] or None
        if cover_id and not _own_images(db, user, [cover_id]):
            raise AlbumError("Image not found", 404)
        album.cover_id = cover_id
    if renamed_from is not None and renamed_from != _folder_rel(album):
        rows = _owner_filter(db.query(GalleryImage).filter(GalleryImage.album_id == album.id), user).all()
        _place(db, user, rows, leaving=[renamed_from])
    else:
        db.commit()


def delete_album(db, album: GalleryAlbum, user) -> None:
    """Album gone, images stay in the Gallery; their files leave its folder (built-in folder or media folder)."""
    rows = _owner_filter(db.query(GalleryImage).filter(GalleryImage.album_id == album.id), user).all()
    for r in rows:
        r.album_id, r.album_pos = None, None
    leaving = [f for f in (_folder_rel(album),) if f]
    db.delete(album)
    _place(db, user, rows, leaving=leaving)
