"""``manage_gallery`` tool: Gallery albums for the agent. Built-in albums are read-only (derived from how each
image was made and from wiki links); user albums take create / add / remove (the files move into the album's
folder; page-linked ones stay); ``trash`` moves the owner's images and their identical copies to the app's
Trash (one undo run restores them); never one a wiki page still links
(``src/gallery/trash.agent_may_trash``). Shared logic: ``src/gallery/albums.py``, ``src/gallery/trash.py``
(same as the Gallery routes)."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional

from src import constants as C
from src.tools.utils import invalid_args, tool_args, tool_err, tool_ok

logger = logging.getLogger(__name__)

TOOL = "manage_gallery"
READ_ACTIONS = frozenset({"albums", "list"})
WRITE_ACTIONS = frozenset({"create", "add", "remove", "trash"})
ACTIONS = READ_ACTIONS | WRITE_ACTIONS


class _Refused(ValueError):
    pass


class _Invalid(_Refused):
    """Argument error before anything ran (-> invalid_args)."""


def _flat(v: Any) -> str:
    return " ".join(str(v or "").split())


def _ids(args: Dict[str, Any]) -> List[str]:
    raw = args.get("image_ids")
    if raw is None and args.get("image_id"):
        raw = [args["image_id"]]
    if isinstance(raw, str):
        raw = [p for p in raw.replace(",", " ").split()]
    ids = [str(i).strip() for i in raw or [] if str(i).strip()]
    if not ids:
        raise _Invalid("image_ids: give one or more Gallery image ids (from list).")
    return ids


def _resolve(db, owner, ref: str, *, writable: bool = False):
    """Album id or name (case-insensitive) -> its list_albums row."""
    from src.gallery import albums as ga
    ref = _flat(ref)
    if not ref:
        raise _Invalid("album: give an album id or name (from albums).")
    rows = ga.list_albums(db, owner, include_empty=True)
    hit = [a for a in rows if a["id"] == ref] or [a for a in rows if a["name"].casefold() == ref.casefold()]
    if not hit:
        raise _Refused(f"No album {ref!r}; albums lists them.")
    if len(hit) > 1:
        raise _Refused(f"Several albums are named {ref!r}; use its id: " + ", ".join(a["id"] for a in hit))
    if writable and hit[0]["builtin"]:
        raise _Refused(ga.BUILTIN_REFUSED + " Use a user album.")
    return hit[0]


def _index(owner) -> None:
    try:
        from src.vault import gallery as vault_gallery
        vault_gallery.sync_owner(owner)
    except Exception:
        logger.warning("%s: indexing the wiki's images failed", TOOL, exc_info=True)


def _albums(owner) -> Dict[str, Any]:
    from core.database import SessionLocal
    from src.gallery import albums as ga
    _index(owner)
    with SessionLocal() as db:
        rows = ga.list_albums(db, owner)
    lines = [f"{a['id']} | {a['name']} | {a['count']} | " + ("built-in" if a["builtin"] else f"sort {a['sort']}")
             for a in rows]
    return tool_ok("albums (id | name | images | kind):\n" + ("\n".join(lines) or "none"), trust="own",
                   albums=[{k: a[k] for k in ("id", "name", "count", "builtin", "sort")} for a in rows])


def _list(owner, args) -> Dict[str, Any]:
    from core.database import SessionLocal
    from src.gallery import albums as ga
    try:
        offset = max(0, int(args.get("offset") or 0))
        limit = max(1, min(C.GALLERY_AGENT_LIST_MAX, int(args.get("limit") or C.GALLERY_AGENT_LIST_MAX)))
    except (TypeError, ValueError):
        raise _Invalid("offset / limit must be whole numbers.")
    _index(owner)
    with SessionLocal() as db:
        album = _resolve(db, owner, args.get("album"))
        q = ga.filter_album(ga.base_query(db, owner), album["id"], owner)
        total = q.count()
        rows = ga.sort_query(q, "date" if album["builtin"] else album["sort"]).offset(offset).limit(limit).all()
        items = [{"id": r.id, "title": r.prompt or "", "path": r.vault_path, "origin": r.origin,
                  "animated": bool(r.animated), "created_at": r.created_at.strftime("%Y-%m-%d") if r.created_at else None}
                 for r in rows]
    head = f"{album['name']} ({album['id']}): {total} image(s), {offset + 1}-{offset + len(items)} shown"
    if offset + len(items) < total:
        head += f"; next offset={offset + len(items)}"
    lines = [f"{i['id']} | {i['title']} | {i['path'] or ''}" + (" | animated" if i["animated"] else "")
             for i in items]
    return tool_ok(head + " (id | title | wiki path):\n" + "\n".join(lines), trust="own", items=items, total=total)


def _change(owner, action: str, args) -> Dict[str, Any]:
    from core.database import SessionLocal
    from src.gallery import albums as ga
    with SessionLocal() as db:
        if action == "create":
            name = _flat(args.get("name"))
            if not name:
                raise _Invalid("create: name is required.")
            ids = _ids(args) if (args.get("image_ids") or args.get("image_id")) else []
            a = ga.create_album(db, owner, name, str(args.get("description") or ""))
            out = f"Album {a.name!r} created: {a.id}."
            extra = {"album_id": a.id}
            if ids:
                report: Dict[str, Any] = {}
                n = ga.add_images(db, a, owner, ids, report=report)
                out += f" {n} image(s) moved in." + _files_note(report, a.folder)
            return tool_ok(out, trust="own", **extra)
        row = _resolve(db, owner, args.get("album"), writable=True)
        album = ga.get_album(db, row["id"], owner)
        ids = _ids(args)
        report: Dict[str, Any] = {}
        if action == "add":
            n = ga.add_images(db, album, owner, ids, report=report)
            note = "" if n == len(ids) else " (the rest: not found or already there)"
            return tool_ok(f"{n} of {len(ids)} image(s) moved into {album.name!r}{note} (out of any other user "
                           "album)." + _files_note(report, album.folder), trust="own", count=n,
                           moves=report.get("moves") or [])
        n = ga.remove_images(db, album, owner, ids, report=report)
        return tool_ok(f"{n} image(s) removed from {album.name!r} (still in the Gallery)."
                       + _files_note(report, None), trust="own", count=n, moves=report.get("moves") or [])


def _files_note(report: Dict[str, Any], folder: Optional[str]) -> str:
    """Where the files went (album = folder under the wiki media folder)."""
    out = ""
    if report.get("moved"):
        out += f" {report['moved']} file(s) moved" + (f" into its folder {folder}/" if folder else "") + "."
    if report.get("kept"):
        out += f" {len(report['kept'])} stay where they are (used on wiki pages: Wiki album)."
    if report.get("conflicts"):
        out += " Not moved: " + "; ".join(report["conflicts"]) + "."
    return out


def _trash(owner, args) -> Dict[str, Any]:
    """Owner's active images -> the Trash (source wiki_images), with their identical copies unless
    copies="this"; one undo run restores every file moved. Page-linked images: ``agent_may_trash``."""
    from core.database import GalleryImage, SessionLocal
    from src.gallery import albums as ga
    from src.gallery import trash as gallery_trash
    from src.tools import list_forms
    from src.vault.store import VaultError
    ids = list(dict.fromkeys(_ids(args)))
    mode = _flat(args.get("copies") or "all").lower()
    if mode not in C.GALLERY_DELETE_COPIES:
        raise _Invalid("copies: all (default: every identical copy no wiki page uses) or this (only this file).")
    moved, missing, failed, steps, refused, kept, paths = [], [], [], [], [], [], []
    with SessionLocal() as db:
        for iid in ids:
            img = ga._owner_filter(db.query(GalleryImage).filter(GalleryImage.id == iid,
                                                                 GalleryImage.is_active == True), owner).first()  # noqa: E712
            if img is None:
                missing.append(iid)
                continue
            found = gallery_trash.copies(db, img)
            pages = found[0]["pages"]
            if not gallery_trash.agent_may_trash(pages):
                refused.append(f"{iid}: " + gallery_trash.agent_refusal(found[0]["path"], pages))
                continue
            try:  # copies a page still links are skipped and listed (never from_wiki for the agent)
                out = gallery_trash.trash_with_copies(db, img, copies_mode=mode, from_wiki=False, found=found)
            except VaultError as exc:
                failed.append(f"{iid} ({exc})")
                continue
            moved.append(iid)
            for m in out["moved"]:
                paths.append(m["path"] or iid)
                if m["token"]:
                    steps.append({"op": "trash", "source": "wiki_images", "id": m["token"]})
            kept.extend(f"{k['path']} (used on {', '.join(p['path'] for p in k['pages'])})" for k in out["kept"])
            failed.extend(out["failed"])
        db.commit()
    if moved:
        try:
            from src.vault import gallery as vault_gallery
            vault_gallery.forget_sync(owner)
        except Exception:  # noqa: BLE001
            pass
    if not moved:
        raise _Refused("Nothing moved to the Trash: " + "; ".join(
            ([f"not found (or not yours): {', '.join(missing)}"] if missing else []) + refused + failed))
    lines = [f"{len(moved)} image(s) moved to the Trash (restorable there): {', '.join(moved)}.",
             "Files moved: " + "; ".join(paths) + "."]
    if kept:
        lines.append("Kept (still linked by wiki pages; edit those pages first to trash them): " + "; ".join(kept)
                     + ".")
    if missing:
        lines.append(f"Not found (or not yours): {', '.join(missing)}.")
    if refused:
        lines.append("Refused: " + " ".join(refused))
    if failed:
        lines.append("Failed: " + "; ".join(failed) + ".")
    extra: Dict[str, Any] = {"count": len(moved), "trashed": moved, "files": paths}
    undo = list_forms.single_undo(TOOL, "trash", f"{len(moved)} Gallery image(s)", steps, owner=owner)
    if undo:
        lines.append(undo.pop("undo_hint"))
        extra.update(undo)
    return tool_ok("\n".join(lines), trust="own", **extra)


async def do_manage_gallery(content: str, owner: Optional[str] = None) -> Dict[str, Any]:
    from src.gallery import albums as ga
    from src.tools import list_forms
    try:
        args = tool_args(content)
    except ValueError as exc:
        return tool_err(str(exc), trust="own")
    if isinstance(args, dict) and list_forms.undo_requested(args):
        return await asyncio.to_thread(list_forms.undo, owner, list_forms.undo_requested(args))
    action = _flat(args.get("action") or "albums").lower()
    if action not in ACTIONS:
        return invalid_args(f"Unknown action: {action}. {TOOL} actions: {', '.join(sorted(ACTIONS))}.")
    try:
        if action == "albums":
            return await asyncio.to_thread(_albums, owner)
        if action == "list":
            return await asyncio.to_thread(_list, owner, args)
        if action == "trash":
            return await asyncio.to_thread(_trash, owner, args)
        return await asyncio.to_thread(_change, owner, action, args)
    except _Invalid as exc:
        return invalid_args(str(exc))
    except (_Refused, ga.AlbumError) as exc:
        return tool_err(str(exc), trust="own")
    except Exception as exc:
        logger.error("%s error: %s", TOOL, exc, exc_info=True)
        return tool_err(str(exc) or type(exc).__name__, trust="own")
