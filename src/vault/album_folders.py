"""album = folder. A Gallery image in a user album lives in ``<media folder>/<album folder>/``; built-in albums
with a home (Generated, Animations, Videos, ...: ``GALLERY_BUILTIN_FOLDERS``) likewise. Wiki entries (images
a page links or embeds, or a same-bytes copy of one) never move.

A move keeps the row (id, chat URLs, album, tags), carries the visual spec sidecar, records the move in vault
history (trust follows it), drops old thumbnails and repoints chat messages that name the old path. One batch
runs under the owner's sync lock and moves all of its files or none.

One home for ``src/gallery/albums.py`` (add / remove / rename / delete), ``store_image`` and the tidy action."""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src import constants as c
from src.vault import store as vs
from src.vault.store import VaultError

logger = logging.getLogger(__name__)

_ORIGIN_KEY = {c.GALLERY_ORIGIN_VIDEO: "videos", c.GALLERY_ORIGIN_IMAGE_MODEL: "image_model",
               c.GALLERY_ORIGIN_UPLOAD: "uploads", c.GALLERY_ORIGIN_CHAT: "chat",
               c.GALLERY_ORIGIN_EDITED: "edited"}


class MoveFailed(VaultError):
    """A file could not move; the batch was put back."""


def builtin_folder(origin: Optional[str], animated: Optional[bool]) -> Optional[str]:
    """Folder name of the built-in album an image of ``origin`` belongs to, or None (no home)."""
    if origin == c.GALLERY_ORIGIN_GENERATED:
        return c.GALLERY_BUILTIN_FOLDERS["animations" if animated else "generated"]
    key = _ORIGIN_KEY.get(origin or "")
    return c.GALLERY_BUILTIN_FOLDERS[key] if key else None


def clean_name(name: Any) -> str:
    out = vs.safe_filename(str(name or "").strip()).strip().strip(".").strip()
    return out or c.GALLERY_ALBUM_FOLDER_FALLBACK


def _media_dir(root: Path) -> Path:
    return vs.confine(root, vs.media_folder())


def _join(*parts: str) -> str:
    return "/".join(p.strip("/") for p in parts if p and p.strip("/"))


def assign_folder(db, album, *, name: Optional[str] = None) -> str:
    """Give ``album`` a free folder name from ``name`` (default its name): not a built-in folder, not another
    album's, not a folder already holding other files. Sets ``album.folder`` (caller commits)."""
    from core.database import GalleryAlbum
    want = clean_name(name if name is not None else album.name)
    q = db.query(GalleryAlbum.folder).filter(GalleryAlbum.id != album.id, GalleryAlbum.folder.isnot(None))
    q = q.filter(GalleryAlbum.owner == album.owner) if album.owner else q.filter(GalleryAlbum.owner.is_(None))
    taken = {str(f).casefold() for (f,) in q.all()} | {f.casefold() for f in c.GALLERY_BUILTIN_FOLDERS.values()}
    mine = str(album.folder or "").casefold()
    try:
        media = _media_dir(vs.owner_root(album.owner or None))
    except VaultError:
        media = None

    def busy(cand: str) -> bool:
        if cand.casefold() in taken:
            return True
        if cand.casefold() == mine or media is None:
            return False
        try:
            hit = next((media / n for n in os.listdir(media) if n.casefold() == cand.casefold()), None)
            return hit is not None and (not hit.is_dir() or any(hit.iterdir()))
        except OSError:
            return False

    cand, n = want, 2
    while busy(cand):
        cand = f"{want} {n}"
        n += 1
    album.folder = cand
    return cand


def album_folder(db, album) -> str:
    return album.folder or assign_folder(db, album)


def folder_for_new(owner, album_id: Optional[str], origin: Optional[str], animated: Optional[bool]) -> str:
    """Vault folder a new image is stored in: its user album's folder, else its built-in album's, else the
    media folder. Assigns (and commits) a missing album folder."""
    media = vs.media_folder()
    if album_id:
        from core.database import GalleryAlbum, SessionLocal
        with SessionLocal() as db:
            album = db.get(GalleryAlbum, str(album_id))
            if album is not None and (album.owner or None) == (owner or None):
                folder = album.folder
                if not folder:
                    folder = assign_folder(db, album)
                    db.commit()
                return _join(media, folder)
    home = builtin_folder(origin, animated)
    return _join(media, home) if home else media


def _targets(db, owner, rows, leaving: Iterable[str]) -> Dict[str, Optional[str]]:
    """{row id: vault folder it belongs in, or None = stays}."""
    from core.database import GalleryAlbum
    media = vs.media_folder()
    ids = {r.album_id for r in rows if r.album_id}
    albums = {a.id: a for a in db.query(GalleryAlbum).filter(GalleryAlbum.id.in_(ids)).all()} if ids else {}
    leaving = {str(f).casefold() for f in leaving if f}
    out: Dict[str, Optional[str]] = {}
    for r in rows:
        album = albums.get(r.album_id) if r.album_id else None
        if album is not None and (album.owner or None) == (owner or None):
            out[r.id] = _join(media, album_folder(db, album))
            continue
        home = builtin_folder(r.origin, r.animated)
        if home:
            out[r.id] = _join(media, home)
        elif r.vault_path and os.path.dirname(r.vault_path).casefold() in leaving:
            out[r.id] = media
        else:
            out[r.id] = None
    return out


def _plan(root: Path, rows, targets, linked: set) -> Tuple[List[Tuple[Any, str, str]], List[str], List[str]]:
    """([(row, old, new)], kept (page-linked), conflicts)."""
    from src.vault.gallery import _spec_rel
    linked_names = {os.path.basename(p).casefold(): p for p in linked}
    plan, kept, conflicts, taken = [], [], [], []
    for r in rows:
        folder = targets.get(r.id)
        old = r.vault_path
        if folder is None or not old or os.path.dirname(old) == folder:
            continue
        if old in linked:
            kept.append(old)
            continue
        try:
            src = vs.confine(root, old)
            dest_dir = vs.confine(root, folder)
        except VaultError as exc:
            conflicts.append(f"{old}: {exc}")
            continue
        if not src.is_file() or src.is_symlink():
            conflicts.append(f"{old}: file not found")
            continue
        dest = vs._unique(dest_dir / src.name, taken=taken, ignore=src)
        n = 1
        # a trashed image's spec left behind, or a page's link by name it would take over: another name
        while (root / _spec_rel(vs.rel_path(root, dest))).exists() or \
                linked_names.get(dest.name.casefold(), old) != old:
            n += 1
            dest = vs._unique(dest_dir / f"{src.stem} {n}{src.suffix}", taken=taken, ignore=src)
        taken.append(dest)
        plan.append((r, old, vs.rel_path(root, dest)))
    return plan, kept, conflicts


def _move_all(root: Path, plan) -> List[Tuple[Path, Path]]:
    """Move files and specs; on any failure put back what moved and raise MoveFailed."""
    from src.vault.gallery import _spec_rel
    done: List[Tuple[Path, Path]] = []
    try:
        for _row, old, new in plan:
            src, dest = vs.confine(root, old), vs.confine(root, new)
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src, dest)
            done.append((src, dest))
            side, side_dest = root / _spec_rel(old), root / _spec_rel(new)
            if side.is_file() and not side.is_symlink() and not side_dest.exists():
                os.replace(side, side_dest)
                done.append((side, side_dest))
    except (OSError, VaultError) as exc:
        _put_back(done)
        raise MoveFailed(f"Could not move the image files ({getattr(exc, 'strerror', None) or exc}); "
                         "nothing was moved") from exc
    return done


def _put_back(done: List[Tuple[Path, Path]]) -> None:
    for src, dest in reversed(done):
        try:
            os.replace(dest, src)
        except OSError:
            logger.error("Album folders: could not put %s back to %s", dest, src)


def _prune(root: Path, folders: Iterable[str]) -> None:
    """Remove album folders a move emptied (never the media folder itself)."""
    media = vs.media_folder().casefold()
    for rel in sorted(set(folders), key=len, reverse=True):
        if not rel or rel.casefold() == media:
            continue
        try:
            path = vs.confine(root, rel)
            if path.is_dir() and not path.is_symlink() and not any(path.iterdir()):
                path.rmdir()
        except (OSError, VaultError):
            pass


def _after(owner, root: Path, plan) -> None:
    """History (trust follows), thumbnails, chat messages naming the old path. Best effort."""
    from src.vault import gallery as vault_gallery
    from src.vault import history as vault_history
    who = vault_history.current()
    try:  # no job: a turn's wiki Undo must not drag a file out of its album folder
        with vault_history.actor(who.get("author") or "system", session=who.get("session"), reason="album folder"):
            for row, old, new in plan:
                vault_history.record_file_op(owner, "move", old, new, digest=row.file_hash or None)
    except Exception:
        logger.warning("Album folders: history of the moves not recorded", exc_info=True)
    vault_gallery.forget_thumbs(*(root / old for _r, old, _n in plan))
    vault_gallery.forget_sync(owner)
    try:
        from src.vault.media_folder_move import rewrite_chat_refs
        rewrite_chat_refs(owner, {old: new for _r, old, new in plan})
    except Exception:
        logger.warning("Album folders: chat references not repointed", exc_info=True)


def place(db, owner, rows, *, leaving: Iterable[str] = ()) -> Dict[str, Any]:
    """Move each of ``rows`` (the owner's GalleryImage rows, changes pending in ``db``) into its album's
    folder and commit ``db``. Page-linked images stay (``kept``); files missing or unsafe are skipped
    (``conflicts``). ``leaving``: vault folders being left (remove / rename / delete): an image without a
    home there goes to the media folder. All or nothing: a failed file move puts every file back, rolls ``db``
    back and raises MoveFailed."""
    from src.vault import gallery as vault_gallery
    from src.vault.gallery import WIKI_SOURCE
    owner = owner or None
    rows = [r for r in rows if r is not None and r.is_active and r.source == WIKI_SOURCE and r.vault_path
            and (r.owner or None) == owner]
    out: Dict[str, Any] = {"moved": 0, "moves": [], "kept": [], "conflicts": []}
    if not rows or not vs.enabled():
        db.commit()
        return out
    root = vs.owner_root(owner)
    targets = _targets(db, owner, rows, leaving)
    linked = vault_gallery.linked_media(owner)
    with vault_gallery._owner_sync_lock(vault_gallery._owner_key(owner)), vs._LOCK:
        plan, out["kept"], out["conflicts"] = _plan(root, rows, targets, linked)
        done = _move_all(root, plan)
        for row, _old, new in plan:
            row.vault_path = new
        try:
            db.commit()
        except Exception:
            db.rollback()
            _put_back(done)
            raise
        _prune(root, [os.path.dirname(old) for _r, old, _n in plan] + list(leaving or ()))
    if plan:
        _after(owner, root, plan)
    out["moved"] = len(plan)
    out["moves"] = [[old, new] for _r, old, new in plan]
    return out


def tidy(db, owner) -> Dict[str, Any]:
    """Every active Gallery image of ``owner`` into its album's folder (page-linked ones stay). Idempotent."""
    from core.database import GalleryImage
    from src.vault import gallery as vault_gallery
    from src.vault.gallery import WIKI_SOURCE, _rows_query
    vault_gallery.sync_owner(owner, force=True)
    rows = (_rows_query(db, owner or None).filter(GalleryImage.source == WIKI_SOURCE,
                                                   GalleryImage.is_active == True,  # noqa: E712
                                                   GalleryImage.vault_path.isnot(None)).all())
    return place(db, owner, rows)
