"""Vault side of shared Trash."""
from __future__ import annotations

import logging
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.vault import store as vs
from core.json_store import read_json, write_json

logger = logging.getLogger(__name__)


class VaultTrashError(Exception):
    """Folder can't be deleted / restored (message shown to user)."""


def _protected_top() -> set:
    """App-owned top folders; never deleted whole."""
    from src import constants as c
    from src.vault.store import media_folder
    return {media_folder().split("/", 1)[0],
            c.VAULT_ENTITIES_FOLDER, c.VAULT_DAILY_FOLDER, c.VAULT_TEMPLATES_FOLDER,
            c.VAULT_INBOX_FOLDER, c.VAULT_MEMORY_FOLDER,
            c.VAULT_RESEARCH_FOLDER, c.VAULT_AUTOMATION_FOLDER,
            c.VAULT_MANUAL_FOLDER, c.VAULT_SKILLS_FOLDER, c.VAULT_PROFILE_FOLDER}


def _generated_top() -> set:
    """App-generated top folders; no folder deletes inside."""
    from src import constants as c
    return {c.VAULT_ENTITIES_FOLDER, c.VAULT_MEMORY_FOLDER, c.VAULT_RESEARCH_FOLDER, c.VAULT_SKILLS_FOLDER,
            c.VAULT_PROFILE_FOLDER}


def folder_rules() -> Dict[str, List[str]]:
    """Folder delete rules for Wiki tree."""
    from src.vault.manual import installer as manual_installer
    return {"protected": sorted(_protected_top()), "generated": sorted(_generated_top()),
            "shipped": [manual_installer.folder()], "shipped_open": [manual_installer.notes_folder()]}


def _trash_dir(owner) -> Path:
    from src.constants import VAULT_TRASH_FOLDER
    return vs.owner_root(owner) / VAULT_TRASH_FOLDER


def _manifest_path(owner) -> Path:
    from src.constants import VAULT_TRASH_FOLDERS_FILE
    return _trash_dir(owner) / VAULT_TRASH_FOLDERS_FILE


def _trash_child(owner, name: Any) -> Optional[Path]:
    """``.trash/<name>`` of manifest record, or None. Security: manifest names untrusted; reject anything resolving
    outside trash.
    """
    if not isinstance(name, str):
        return None
    if (not name or name in (".", "..") or name.startswith(".") or "/" in name
            or "\\" in name or "\x00" in name or os.path.isabs(name)
            or (len(name) > 1 and name[1] == ":")):
        return None
    trash = _trash_dir(owner)
    path = trash / name
    try:
        if trash.is_symlink() or path.is_symlink():
            return None
        real_root = os.path.realpath(vs.owner_root(owner))
        real_trash = os.path.realpath(trash)
        real = os.path.realpath(path)
    except (OSError, ValueError):
        return None
    from core.path_confinement import is_under
    if not is_under(real_root, real_trash, allow_root=False):
        return None
    if os.path.dirname(real) != real_trash or os.path.basename(real) != name:
        return None
    return path


def _restore_target(owner, root: Path, rel: Any) -> Optional[Path]:
    """Restore target of trashed record, confined to vault; None if outside."""
    if not isinstance(rel, str):
        return None
    try:
        return vs.confine(root, rel)
    except vs.VaultError:
        return None


def _read_manifest(owner) -> Dict[str, Dict[str, Any]]:
    return read_json(_manifest_path(owner), dict)


def _write_manifest(owner, data: Dict[str, Dict[str, Any]]) -> None:
    write_json(_manifest_path(owner), data, indent=1, sort_keys=True)


# ── pages ─────────────────────────────────────────────────────────────────

def remove_page_copy(owner, page_id: str) -> int:
    """Delete one page's ``.trash/`` files by id. Returns count."""
    trash = _trash_dir(owner)
    if not trash.is_dir():
        return 0
    removed = 0
    for path in trash.iterdir():
        if not path.is_file() or path.name.startswith(".") or path.suffix.lower() != ".md":
            continue
        try:
            fm_text, _body = vs.split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
            fm = vs.parse_frontmatter(fm_text)
        except OSError:
            continue
        if str(fm.get("id") or "") == page_id:
            try:
                path.unlink()
                removed += 1
            except OSError as exc:
                logger.warning("Vault trash: could not remove %s: %s", path, exc)
    return removed


# ── folders ───────────────────────────────────────────────────────────────

def _check_folder(root: Path, rel: str) -> Path:
    rel = str(rel or "").strip().strip("/")
    if not rel:
        raise VaultTrashError("The wiki root can't be deleted.")
    parts = rel.split("/")
    if any(p.startswith(".") for p in parts):
        raise VaultTrashError("Hidden folders can't be deleted here.")
    from src.vault import skill_pages
    if skill_pages.in_skills(rel):
        raise VaultTrashError(skill_pages.SKILLS_WINDOW)
    from src.constants import VAULT_PROFILE_FOLDER
    if parts[0].lower() == VAULT_PROFILE_FOLDER.lower():
        raise VaultTrashError(f'"{VAULT_PROFILE_FOLDER}" holds the user page and the Rules page; '
                              "they stay. Edit their text instead.")
    if len(parts) == 1 and parts[0] in _protected_top():
        raise VaultTrashError(f'"{parts[0]}" is one of Outis\'s own folders and can\'t be deleted.')
    if parts[0] in _generated_top():
        raise VaultTrashError(f'Pages under "{parts[0]}" are generated; delete them where they come from.')
    from src.vault.manual import installer as manual_installer
    if parts[0] == manual_installer.folder() and len(parts) > 1 and not manual_installer.in_notes(rel):
        raise VaultTrashError(f'"{rel}" is part of the shipped manual and can\'t be deleted.')
    try:
        path = vs.confine(root, rel)
    except vs.VaultError as exc:
        raise VaultTrashError(str(exc)) from exc
    if not path.is_dir() or path.is_symlink():
        raise VaultTrashError("Folder not found.")
    return path


def has_files(path: Path) -> bool:
    """Any file but hidden ones at or under ``path``."""
    return any(not f.startswith(".") for _d, _ds, fs in os.walk(path, followlinks=False) for f in fs)


def emptied_folder(owner, page_rel: Any) -> Optional[str]:
    """Highest deletable folder above ``page_rel`` left with no files; None when none."""
    root = vs.owner_root(owner)
    parts = str(page_rel or "").strip("/").split("/")[:-1]
    best = None
    while parts:
        rel = "/".join(parts)
        try:
            path = _check_folder(root, rel)
        except VaultTrashError:
            break
        if has_files(path):
            break
        best = rel
        parts.pop()
    return best


def delete_folder(owner, rel: str, *, project_ok: str = "") -> Dict[str, Any]:
    """Move folder ``rel`` to trash, pages leave index. Returns Trash item. A folder holding a live project's page
    is refused (delete the project instead), except project ``project_ok``'s own (its delete)."""
    from core.database import VaultLink, VaultPage
    root = vs.owner_root(owner)
    with vs._LOCK:
        path = _check_folder(root, rel)
        rel = vs.rel_path(root, path)
        from src.vault import library
        live = [p for pid, p in library.project_pages(owner).items()
                if pid != project_ok and p.lower().startswith(rel.lower() + "/") and library.special_kind(owner, p)]
        if live:
            raise VaultTrashError(f'"{rel}" holds the project page {live[0]}; delete the project (it asks '
                                  "what happens to its folder) or move the folder instead.")
        trash = _trash_dir(owner)
        trash.mkdir(parents=True, exist_ok=True)
        dest = vs._unique(trash / path.name)
        sess = vs._default_session()
        try:
            pages = [p for p in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()
                     if p.path == rel or p.path.startswith(rel + "/")]
            os.replace(path, dest)
            from src.vault import gallery as vault_gallery
            vault_gallery.forget_thumbs(path)
            for page in pages:
                try:
                    from src.entities import vault_entities
                    vault_entities.on_page_removed(sess, owner, page.id)
                except Exception as exc:
                    logger.warning("Entity index removal of %s failed: %s", page.id, exc)
                sess.query(VaultLink).filter(VaultLink.src_id == page.id).delete(synchronize_session=False)
                from core.database import VaultDocLink
                sess.query(VaultDocLink).filter(VaultDocLink.src_id == page.id).delete(synchronize_session=False)
                sess.delete(page)
            sess.flush()
            vs.relink_owner(sess, owner)
            sess.commit()
        except Exception:
            sess.rollback()
            if dest.exists() and not path.exists():
                os.replace(dest, path)
            raise
        finally:
            sess.close()
        token = uuid.uuid4().hex[:12]
        data = _read_manifest(owner)
        data[token] = {"name": dest.name, "path": rel, "deleted_at": time.time(),
                       "page_ids": [p.id for p in pages], "pages": len(pages)}
        _write_manifest(owner, data)
    return folder_item(token, data[token])


def folder_item(token: str, rec: Dict[str, Any]) -> Dict[str, Any]:
    n = int(rec.get("pages") or 0)
    return {"id": token, "title": str(rec.get("path") or rec.get("name") or "Folder"),
            "deleted_ts": float(rec.get("deleted_at") or 0),
            "detail": f"Folder, {n} page{'' if n == 1 else 's'}", "pages": n}


def _valid_record(owner, token, rec, want_dir: bool) -> Optional[Path]:
    """Trash path of sane, existing manifest record, else None (logged)."""
    if not isinstance(rec, dict):
        return None
    src = _trash_child(owner, rec.get("name"))
    root = vs.owner_root(owner)
    if src is None or _restore_target(owner, root, rec.get("path")) is None:
        logger.warning("Vault trash: skipping manifest record %r with an unsafe name or path", token)
        return None
    if not (src.is_dir() if want_dir else src.is_file()):
        return None
    return src


def list_folders(owner) -> List[Dict[str, Any]]:
    out = []
    for token, rec in _read_manifest(owner).items():
        if _valid_record(owner, token, rec, want_dir=True) is not None:
            out.append(folder_item(token, rec))
    out.sort(key=lambda i: -i["deleted_ts"])
    return out


def _entry(owner, token: str) -> Dict[str, Any]:
    rec = _read_manifest(owner).get(str(token or ""))
    if _valid_record(owner, token, rec, want_dir=True) is None:
        raise KeyError(token)
    return rec


def restore_folder(owner, token: str) -> Dict[str, Any]:
    """Move trashed folder back (free name if old path taken), re-index pages."""
    root = vs.owner_root(owner, create=True)
    with vs._LOCK:
        rec = _entry(owner, token)
        src = _trash_child(owner, rec["name"])
        target = _restore_target(owner, root, rec["path"])
        if src is None or target is None:
            raise KeyError(token)
        if vs.case_taken(target):
            target = vs._unique(target.with_name(f"{target.name} (restored)"))
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, target)
        data = _read_manifest(owner)
        data.pop(token, None)
        _write_manifest(owner, data)
    vs.scan_owner(owner)
    return {"path": vs.rel_path(root, target)}


def purge_folder(owner, token: str) -> None:
    """Purge trashed folder and its pages' history."""
    from src.vault import history as vault_history
    with vs._LOCK:
        rec = _entry(owner, token)
        src = _trash_child(owner, rec["name"])
        if src is None:
            raise KeyError(token)
        shutil.rmtree(src, ignore_errors=True)
        from src.vault import gallery as vault_gallery
        vault_gallery.forget_thumbs(src)
        data = _read_manifest(owner)
        data.pop(token, None)
        _write_manifest(owner, data)
    for page_id in rec.get("page_ids") or []:
        try:
            vault_history.purge_page(owner, page_id)
        except Exception as exc:
            logger.warning("Vault trash: history of %s not purged: %s", page_id, exc)
    from src.entities import vault_entities
    vault_entities.forget_trashed_links(rec.get("page_ids") or [])


def _files_path(owner) -> Path:
    from src.constants import VAULT_TRASH_FILES_FILE
    return _trash_dir(owner) / VAULT_TRASH_FILES_FILE


def _read_files(owner) -> Dict[str, Dict[str, Any]]:
    return read_json(_files_path(owner), dict)


def _write_files(owner, data: Dict[str, Dict[str, Any]]) -> None:
    write_json(_files_path(owner), data, indent=1, sort_keys=True)


def _spec_sidecar(owner, trash_name: Any) -> Optional[Path]:
    """``.trash/<name>.visual.json`` kept beside a trashed copy of a replaced visual."""
    from src.constants import VISUAL_SPEC_SUFFIX
    if not isinstance(trash_name, str):
        return None
    side = _trash_child(owner, trash_name + VISUAL_SPEC_SUFFIX)
    return side if side is not None and side.is_file() else None


def record_file(owner, trash_name: str, rel: str) -> str:
    """Remember file (wiki image) moved ``rel`` -> ``.trash/<trash_name>``. Returns token."""
    token = uuid.uuid4().hex[:12]
    with vs._LOCK:
        data = _read_files(owner)
        data[token] = {"name": trash_name, "path": rel, "deleted_at": time.time()}
        _write_files(owner, data)
    return token


def _file_kind(rel: str) -> str:
    """Trash row label: Sound (Studio), Wiki image / video, else Wiki file (csv, pdf, json, ...)."""
    from src.constants import SFX_EXTENSIONS
    from src.vault import file_types
    suffix = Path(rel).suffix.lower()
    if suffix in SFX_EXTENSIONS:
        return "Sound"
    group = file_types.group_of(rel)
    return {"image": "Wiki image", "video": "Wiki video"}.get(group or "", "Wiki file")


def list_files(owner) -> List[Dict[str, Any]]:
    out = []
    for token, rec in _read_files(owner).items():
        if _valid_record(owner, token, rec, want_dir=False) is not None:
            kind = _file_kind(str(rec.get("path") or rec.get("name") or ""))
            out.append({"id": token, "title": Path(str(rec.get("path") or rec.get("name"))).name,
                        "detail": f"{kind} in {Path(str(rec.get('path') or '')).parent}",
                        "deleted_ts": float(rec.get("deleted_at") or 0)})
    out.sort(key=lambda i: -i["deleted_ts"])
    return out


def _file_entry(owner, token: str) -> Dict[str, Any]:
    rec = _read_files(owner).get(str(token or ""))
    if _valid_record(owner, token, rec, want_dir=False) is None:
        raise KeyError(token)
    return rec


def restore_file(owner, token: str) -> Dict[str, Any]:
    root = vs.owner_root(owner, create=True)
    with vs._LOCK:
        rec = _file_entry(owner, token)
        src = _trash_child(owner, rec["name"])
        target = _restore_target(owner, root, rec["path"])
        if src is None or target is None:
            raise KeyError(token)
        if vs.case_taken(target):
            target = vs._unique(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, target)
        side = _spec_sidecar(owner, rec["name"])
        if side is not None:
            from src.constants import VISUAL_SPEC_SUFFIX
            spec_target = target.with_name(target.name + VISUAL_SPEC_SUFFIX)
            if not spec_target.exists():
                os.replace(side, spec_target)
        data = _read_files(owner)
        data.pop(token, None)
        _write_files(owner, data)
    try:
        from src.vault import gallery as vault_gallery
        vault_gallery.forget_sync(owner)
    except Exception:
        pass
    try:
        from core import hooks
        hooks.run("live.publish", str(owner or ""), "gallery", None, "restore")
    except Exception:
        pass
    vs.files_changed(owner)
    return {"path": vs.rel_path(root, target)}


def purge_file(owner, token: str) -> None:
    with vs._LOCK:
        rec = _file_entry(owner, token)
        src = _trash_child(owner, rec["name"])
        if src is None:
            raise KeyError(token)
        try:
            src.unlink()
        except OSError:
            pass
        side = _spec_sidecar(owner, rec["name"])
        if side is not None:
            try:
                side.unlink()
            except OSError:
                pass
        from src.vault import gallery as vault_gallery
        vault_gallery.forget_thumbs(src)
        data = _read_files(owner)
        data.pop(token, None)
        _write_files(owner, data)
    try:
        from src.vault import gallery as vault_gallery
        vault_gallery.drop_vanished(owner, rec.get("path") or "")
    except Exception:
        pass


def _check_file(owner, root: Path, rel: Any) -> Path:
    """A deletable wiki file: a regular file that is not a page, not hidden, not in the shipped Manual."""
    from src.constants import VISUAL_SPEC_SUFFIX
    from src.vault.manual import installer as manual_installer
    rel = str(rel or "").strip().strip("/")
    if not rel or any(p.startswith(".") for p in rel.split("/")):
        raise VaultTrashError("Not a wiki file")
    if rel.lower().endswith(".md"):
        raise VaultTrashError(f"{rel} is a page: delete it as a page")
    if rel.endswith(VISUAL_SPEC_SUFFIX):
        raise VaultTrashError(f"{rel} belongs to its image: delete the image")
    if manual_installer.in_manual(rel) and not manual_installer.in_notes(rel):
        raise VaultTrashError(manual_installer.READ_ONLY_MESSAGE)
    try:
        path = vs.confine(root, rel)
    except vs.VaultError as exc:
        raise VaultTrashError(str(exc))
    if path.is_symlink() or not path.is_file():
        raise VaultTrashError(f"{rel}: file not found")
    return path


def _carry_spec(owner, root: Path, rel: str, token: Optional[str]) -> None:
    """A trashed image's visual spec (``<rel>.visual.json``) goes with it, kept as ``.trash/<name>.visual.json``
    so ``restore_file`` puts it back (``_spec_sidecar``)."""
    from src.constants import VISUAL_SPEC_SUFFIX
    if not token:
        return
    side = root / (rel + VISUAL_SPEC_SUFFIX)
    rec = _read_files(owner).get(token) or {}
    if not side.is_file() or side.is_symlink() or not isinstance(rec.get("name"), str):
        return
    dest = _trash_dir(owner) / (rec["name"] + VISUAL_SPEC_SUFFIX)
    if not dest.exists():
        try:
            os.replace(side, dest)
        except OSError as exc:
            logger.warning("Vault trash: visual spec of %s not moved: %s", rel, exc)


def _move_file(owner, root: Path, path: Path) -> str:
    """Any wiki file -> ``.trash/`` (recorded like a Gallery image; the shared Trash restores it). Token."""
    from src.constants import VAULT_TRASH_FOLDER
    from src.vault import gallery as vault_gallery
    with vs._LOCK:
        trash = root / VAULT_TRASH_FOLDER
        trash.mkdir(parents=True, exist_ok=True)
        dest = vs._unique(trash / path.name)
        os.replace(path, dest)
        vault_gallery.forget_thumbs(path)
        return record_file(owner, dest.name, vs.rel_path(root, path))


def _gallery_row(db, owner, rel: str):
    from core.database import GalleryImage
    from src.vault import gallery as vault_gallery
    return (vault_gallery._rows_query(db, owner).filter(
        GalleryImage.source == vault_gallery.WIKI_SOURCE, GalleryImage.vault_path == rel,
        GalleryImage.is_active == True).first())  # noqa: E712


def delete_files(owner, paths: List[str]) -> Dict[str, Any]:
    """The user's direct delete of wiki files (tree / attachments views): each to the vault ``.trash/`` (source
    ``wiki_images``; restore puts it back where it was). A media file with a Gallery row goes the Gallery's way
    (``vault.gallery.trash_row``: row inactive, restorable); its identical copies stay (this file only).
    Returns {moved: [{path, token}], failed: [{path, error}]}."""
    from core.database import SessionLocal
    from src.vault import gallery as vault_gallery
    owner = owner or None
    root = vs.owner_root(owner)
    moved: List[Dict[str, Any]] = []
    failed: List[Dict[str, str]] = []
    seen = set()
    for raw in paths or []:
        rel = str(raw or "").strip().strip("/")
        if not rel or rel in seen:
            continue
        seen.add(rel)
        try:
            path = _check_file(owner, root, rel)
            rel = vs.rel_path(root, path)
            token = None
            if vault_gallery.is_media_name(rel):
                with SessionLocal() as db:
                    row = _gallery_row(db, owner, rel)
                    if row is not None:
                        token = vault_gallery.trash_row(row)
                        db.commit()
            if token is None and path.is_file():
                token = _move_file(owner, root, path)
            _carry_spec(owner, root, rel, token)
            moved.append({"path": rel, "token": token})
        except (VaultTrashError, vs.VaultError, OSError) as exc:
            failed.append({"path": rel, "error": str(exc)})
    if moved:
        vs.files_changed(owner)
        if any(vault_gallery.is_media_name(m["path"]) for m in moved):
            vault_gallery.forget_sync(owner)
            try:
                from core import hooks
                hooks.run("live.publish", str(owner or ""), "gallery", None, "delete")
            except Exception:
                pass
    return {"moved": moved, "failed": failed}


def files_usage(owner, paths: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    """{path: pages that embed or link it} for the delete confirm (``vault.gallery.usage``: media and other files)."""
    from src.vault import gallery as vault_gallery
    out: Dict[str, List[Dict[str, Any]]] = {}
    for raw in paths or []:
        rel = str(raw or "").strip().strip("/")
        if not rel or rel in out:
            continue
        try:
            out[rel] = vault_gallery.usage(owner or None, rel)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Vault trash: usage of %s not read: %s", rel, exc)
            out[rel] = []
    return out
