"""Gallery image to the app's Trash (wiki file to vault ``.trash/``, row inactive so a Trash restore keeps its
id and chat URLs). One home for the Gallery route (``DELETE /api/gallery/{id}``) and ``manage_gallery
trash``.

Identical copies (same bytes elsewhere in the wiki, e.g. a note's own copy) go with it by default
(``copies="all"``), one Trash entry each (each restores on its own, back to its own row). A copy a wiki page links
or embeds is a wiki entry: the user deletes it only from the Wiki album (``from_wiki``); elsewhere, and always for
the agent (``agent_may_trash``), it is kept and listed."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class WikiEntry(ValueError):
    """The image is used on wiki pages: delete it from the Wiki album."""

    def __init__(self, path: str, pages: List[Dict[str, Any]]):
        self.path, self.pages = path, pages
        names = ", ".join(p["title"] for p in pages[:5]) + (f" and {len(pages) - 5} more" if len(pages) > 5 else "")
        super().__init__(f"{path} is used on wiki page(s) {names}; it is a wiki entry: delete it from the "
                         "Wiki album.")


def trash_row(img) -> Optional[str]:
    """One active GalleryImage row to the Trash (caller commits): ``src.vault.gallery.trash_row`` (lives in the
    vault so its own Trash can use it; the visual route memory runs through the ``gallery.row_trashed`` hook)."""
    from src.vault import gallery as vault_gallery
    return vault_gallery.trash_row(img)


def copies(db, img) -> List[Dict[str, Any]]:
    """This image's file and its identical copies: [{id (row or None), path, this, pages, linked}], this first.
    ``pages``: wiki pages that link or embed that copy."""
    from core.database import GalleryImage
    from src.vault import gallery as vault_gallery
    owner = img.owner or None
    if not img.vault_path:
        return [{"id": img.id, "path": None, "this": True, "pages": [], "linked": False}]
    paths = vault_gallery._copies(owner, img.vault_path) if img.source == vault_gallery.WIKI_SOURCE \
        else {img.vault_path}
    rows = {r.vault_path: r for r in vault_gallery._rows_query(db, owner).filter(
        GalleryImage.source == vault_gallery.WIKI_SOURCE, GalleryImage.is_active == True,  # noqa: E712
        GalleryImage.vault_path.in_(sorted(paths))).all()}
    out = []
    for path in sorted(paths, key=lambda p: (p != img.vault_path, p.count("/"), len(p), p)):
        pages = vault_gallery.usage(owner, path)
        row = img if path == img.vault_path else rows.get(path)
        out.append({"id": row.id if row is not None else None, "path": path, "this": path == img.vault_path,
                    "pages": pages, "linked": bool(pages)})
    return out


def wiki_entry_pages(db, img) -> List[Dict[str, Any]]:
    """Pages that link or embed this image's own file (empty: not a wiki entry)."""
    from src.vault import gallery as vault_gallery
    return vault_gallery.usage(img.owner or None, img.vault_path) if img.vault_path else []


def agent_may_trash(pages: List[Dict[str, Any]]) -> bool:
    """Policy for ``manage_gallery trash``: never an image a wiki page still links or embeds; once no page does, it
    is an ordinary image."""
    return not pages


def agent_refusal(path: str, pages: List[Dict[str, Any]]) -> str:
    names = ", ".join(p["path"] for p in pages)
    return (f"{path} is still linked or embedded by wiki page(s) {names}. Edit those pages to remove or replace "
            "the embed first; then it can go to the Trash.")


def trash_with_copies(db, img, *, copies_mode: str = "all", from_wiki: bool = False,
                      found: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Trash ``img`` and (``copies_mode="all"``) its identical copies. Outside the Wiki album a page-linked
    image is refused (WikiEntry) and page-linked copies are kept. Caller commits.
    Returns {tokens, moved: [{id, path, token}], kept: [{path, pages}], failed: [str], pages (this one's)}."""
    from src.vault import gallery as vault_gallery
    from src.vault.store import VaultError
    from src import constants as c
    if copies_mode not in c.GALLERY_DELETE_COPIES:
        raise ValueError("copies must be one of " + ", ".join(c.GALLERY_DELETE_COPIES))
    found = found if found is not None else copies(db, img)
    this = found[0]
    if this["linked"] and not from_wiki:
        raise WikiEntry(this["path"], this["pages"])
    out: Dict[str, Any] = {"tokens": [], "moved": [], "kept": [], "failed": [], "pages": this["pages"]}
    token = trash_row(img)
    out["moved"].append({"id": img.id, "path": img.vault_path, "token": token})
    if token:
        out["tokens"].append(token)
    if copies_mode != "all":
        return out
    from core.database import GalleryImage
    for cp in found[1:]:
        if cp["linked"] and not from_wiki:
            out["kept"].append({"path": cp["path"], "pages": cp["pages"]})
            continue
        try:
            row = db.get(GalleryImage, cp["id"]) if cp["id"] else None
            if row is not None and row.is_active:
                tok = trash_row(row)
            else:
                _moved, tok = vault_gallery.trash_image(img.owner or None, cp["path"], with_token=True)
        except VaultError as exc:
            out["failed"].append(f"{cp['path']}: {exc}")
            continue
        out["moved"].append({"id": cp["id"], "path": cp["path"], "token": tok})
        if tok:
            out["tokens"].append(tok)
    return out
