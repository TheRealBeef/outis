"""Gallery = index of wiki media folder."""
from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.vault import store as vs
from src.vault.extras import MEDIA_TYPES, VIDEO_TYPES, file_url
from src.vault.store import VaultError

logger = logging.getLogger(__name__)

WIKI_SOURCE = "wiki"
_LAST_SYNC: Dict[str, float] = {}
_SYNC_LOCK = threading.Lock()
_OWNER_SYNC_LOCKS: Dict[str, threading.Lock] = {}


def _owner_sync_lock(key: str) -> threading.Lock:
    with _SYNC_LOCK:
        lock = _OWNER_SYNC_LOCKS.get(key)
        if lock is None:
            lock = _OWNER_SYNC_LOCKS[key] = threading.Lock()
        return lock


def _owner_key(owner) -> str:
    return vs.owner_dir_name(owner or None)


def is_media_name(name: str) -> bool:
    return os.path.splitext(str(name or ""))[1].lower() in MEDIA_TYPES


def is_video_name(name: str) -> bool:
    return os.path.splitext(str(name or ""))[1].lower() in VIDEO_TYPES


def _max_bytes(name: str) -> int:
    from src.vault import file_types
    return file_types.max_bytes(name)


def _stored_max(name: str) -> int:
    """app-written media (visual-tool up to Max visual size) indexed and stored up to this."""
    from src.vault import file_types
    return file_types.stored_max_bytes(name)


def _video_index_max() -> int:
    from src.constants import VAULT_VIDEO_MAX_BYTES, VIDEO_MAX_OUTPUT_BYTES
    return max(VAULT_VIDEO_MAX_BYTES, VIDEO_MAX_OUTPUT_BYTES)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ── the vault's images ────────────────────────────────────────────────────

def list_media(owner) -> Dict[str, Tuple[int, float]]:
    """{vault path: (size, mtime)} of owner's media."""
    from src.constants import MANUAL_ATTACHMENTS_FOLDER
    root = vs.owner_root(owner or None)
    out: Dict[str, Tuple[int, float]] = {}
    if not root.is_dir():
        return out
    def walk(path: str, rel: str) -> None:
        try:
            with os.scandir(path) as it:
                entries = list(it)
        except OSError:
            return
        subdirs = []
        for entry in entries:
            name = entry.name
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                is_dir = False
            if is_dir:
                if not name.startswith(".") and rel + name != MANUAL_ATTACHMENTS_FOLDER:
                    subdirs.append(entry)
                continue
            if name.startswith(".") or not is_media_name(name):
                continue
            try:
                if entry.is_symlink():
                    continue
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if st.st_size > (_video_index_max() if is_video_name(name) else _max_bytes(name)):
                if is_video_name(name) or st.st_size > _stored_max(name) or \
                        not os.path.isfile(_spec_rel(entry.path)):
                    continue
            out[rel + name] = (st.st_size, st.st_mtime)
        for entry in subdirs:
            walk(entry.path, rel + entry.name + "/")
    walk(os.fspath(root), "")
    return out


def resolve_image(target: str, images) -> Optional[str]:
    """Which ``images`` link target names."""
    target = str(target or "").strip().replace("\\", "/")
    if not target:
        return None
    if target in images:
        return target
    want = os.path.basename(target).lower()
    hits = [p for p in images if os.path.basename(p).lower() == want]
    if "/" in target:
        tail = [p for p in hits if p.lower().endswith("/" + target.lower())]
        hits = tail or hits
    if not hits:
        return None
    hits.sort(key=lambda p: (p.count("/"), len(p), p))
    return hits[0]


def embed_target(owner, rel: str, images=None) -> str:
    """Embed text for ``rel``: file name if it resolves, else path."""
    images = list_media(owner) if images is None else images
    name = os.path.basename(rel)
    return name if resolve_image(name, images) == rel else rel


def embed_for(owner, img) -> Dict[str, Any]:
    """row's wiki path and embed text."""
    if row_file(img) is None:
        raise VaultError("The image is no longer in the wiki")
    return {"path": img.vault_path, "embed": embed_target(owner or None, img.vault_path)}


def _copies(owner, rel: str) -> set:
    """``rel`` and the wiki files with its bytes (notes' own copies)."""
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        row = _rows_query(db, owner).filter(GalleryImage.source == WIKI_SOURCE, GalleryImage.vault_path == rel,
                                            GalleryImage.is_active == True).first()  # noqa: E712
        digest = row.file_hash if row is not None and row.file_hash else None
        out = {rel} | ({p for (p,) in _rows_query(db, owner).with_entities(GalleryImage.vault_path).filter(
            GalleryImage.source == WIKI_SOURCE, GalleryImage.file_hash == digest,
            GalleryImage.is_active == True).all() if p} if digest else set())  # noqa: E712
    root = vs.owner_root(owner)
    try:
        digest = digest or _sha256_file(vs.confine(root, rel))
    except (OSError, VaultError):
        return out
    name = os.path.basename(rel).lower()
    for p in list_media(owner):
        if p not in out and os.path.basename(p).lower() == name:
            try:
                if _sha256_file(root / p) == digest:
                    out.add(p)
            except OSError:
                continue
    return out


def usage(owner, rel: str, *, copies: bool = False) -> List[Dict[str, Any]]:
    """Pages that embed or link image ``rel`` (``copies``: or a file with its bytes)."""
    from core.database import VaultLink, VaultPage
    if not is_media_name(rel):
        from src.vault import file_preview
        return file_preview.used_in(owner, rel)
    images = list_media(owner)
    wanted = _copies(owner or None, rel) if copies else {rel}
    sess = vs._default_session()
    try:
        links = vs._owner_filter(sess.query(VaultLink), VaultLink.owner, owner or None).all()
        want = {}
        for ln in links:
            if not is_media_name(ln.target):
                continue
            want.setdefault(ln.target, []).append(ln.src_id)
        src_ids = set()
        for target, ids in want.items():
            if resolve_image(target, images) in wanted:
                src_ids.update(ids)
        if not src_ids:
            return []
        pages = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner or None).filter(
            VaultPage.id.in_(list(src_ids))).all()
        out = [{"id": p.id, "path": p.path, "title": Path(p.path).stem} for p in pages]
    finally:
        sess.close()
    out.sort(key=lambda p: p["title"].lower())
    return out


def linked_media(owner, *, copies: bool = True) -> set:
    """Vault paths of indexed media a wiki page links or embeds (``VaultLink`` rows resolved like ``usage``), plus
    same-bytes copies (``copies``). Derived each call: follows moves (by name) and unlinks."""
    from core.database import GalleryImage, SessionLocal, VaultLink
    sess = vs._default_session()
    try:
        targets = {str(t or "").strip().replace("\\", "/") for (t,) in vs._owner_filter(
            sess.query(VaultLink.target), VaultLink.owner, owner or None).distinct().all()}
    finally:
        sess.close()
    targets = {t for t in targets if t and is_media_name(t)}
    if not targets:
        return set()
    with SessionLocal() as db:
        rows = (_rows_query(db, owner or None).with_entities(GalleryImage.vault_path, GalleryImage.file_hash)
                .filter(GalleryImage.source == WIKI_SOURCE, GalleryImage.is_active == True,  # noqa: E712
                        GalleryImage.vault_path.isnot(None)).all())
    paths = {p for p, _h in rows}
    by_name: Dict[str, List[str]] = {}
    for p in paths:
        by_name.setdefault(os.path.basename(p).lower(), []).append(p)
    out = set()
    for t in targets:
        if t in paths:
            out.add(t)
            continue
        hits = by_name.get(os.path.basename(t).lower()) or []
        if "/" in t:
            hits = [p for p in hits if p.lower().endswith("/" + t.lower())] or hits
        if hits:
            out.add(min(hits, key=lambda p: (p.count("/"), len(p), p)))
    if not copies:
        return out
    hashes = {h for p, h in rows if p in out and h}
    return out | {p for p, h in rows if h and h in hashes}


# ── the Gallery's index of them ───────────────────────────────────────────

def _rows_query(db, owner):
    from core.database import GalleryImage
    q = db.query(GalleryImage)
    if owner:
        return q.filter(GalleryImage.owner == owner)
    return q.filter(GalleryImage.owner.is_(None))


def _image_meta(path: Path) -> Tuple[Optional[int], Optional[int], Optional[bool]]:
    """(width, height, animated) read in the image worker; video: no size, not animated; SVG: no size, animated
    when it carries CSS keyframes or SMIL animation (the worker cannot open SVG)."""
    if is_video_name(path.name):
        return None, None, False
    if path.suffix.lower() == ".svg":
        return None, None, _svg_animated(path)
    from src.gallery import image_worker
    try:
        meta = image_worker.info(path)
        return meta["width"], meta["height"], bool(meta.get("animated"))
    except image_worker.ImageFailed:
        return None, None, None


def _svg_animated(path: Path) -> Optional[bool]:
    """An SVG animates when it has ``@keyframes`` or a SMIL ``<animate*>`` element."""
    from src.constants import GALLERY_SVG_SNIFF_BYTES
    try:
        with open(path, "rb") as fh:
            head = fh.read(GALLERY_SVG_SNIFF_BYTES)
    except OSError:
        return None
    return b"@keyframes" in head or b"<animate" in head


def _says_animation(row) -> bool:
    """A visual-tool row tagged ``animation`` (its renderer drew frames)."""
    return str(row.model or "").startswith("make_visual:") and "animation" in str(row.tags or "").split(",")


def _image_size(path: Path) -> Tuple[Optional[int], Optional[int]]:
    return _image_meta(path)[:2]


def origin_for(model: str) -> Optional[str]:
    """built-in album origin from the ``model`` tag a writer sets (make_visual:*, imported, chat-upload,
    edit_image:*, else an image model's name). None = a file put in the wiki by hand."""
    from src import constants as c
    model = str(model or "")
    if not model:
        return None
    if model.startswith("make_visual:"):
        return c.GALLERY_ORIGIN_GENERATED
    if model.startswith("edit_image:"):
        return c.GALLERY_ORIGIN_EDITED
    if model.startswith("make_video:"):
        return c.GALLERY_ORIGIN_VIDEO
    return {"imported": c.GALLERY_ORIGIN_UPLOAD, "chat-upload": c.GALLERY_ORIGIN_CHAT}.get(
        model, c.GALLERY_ORIGIN_IMAGE_MODEL)


def sync_owner(owner, *, force: bool = False) -> Dict[str, int]:
    """Sync owner's wiki rows to vault media; throttled unless ``force``."""
    from src.constants import GALLERY_WIKI_INDEX_SECONDS
    owner = owner or None
    stats = {"added": 0, "removed": 0, "updated": 0, "moved": 0}
    if not vs.enabled():
        return stats
    key = _owner_key(owner)
    now = time.monotonic()
    with _SYNC_LOCK:
        if not force and now - _LAST_SYNC.get(key, -1e9) < GALLERY_WIKI_INDEX_SECONDS:
            return stats
        _LAST_SYNC[key] = now
    with _owner_sync_lock(key):
        return _sync_owner_locked(owner, stats)


def _sync_owner_locked(owner, stats: Dict[str, int]) -> Dict[str, int]:
    from core.database import GalleryImage, SessionLocal
    from src.constants import GALLERY_WIKI_INDEX_MAX_NEW
    root = vs.owner_root(owner)
    images = list_media(owner)
    with SessionLocal() as db:
        try:
            rows = _rows_query(db, owner).filter(GalleryImage.vault_path.isnot(None)).all()
            wiki_rows: Dict[str, Any] = {}
            vanished: List[Any] = []
            for r in rows:
                if r.source == WIKI_SOURCE and not r.is_active:
                    vanished.append(r)
                elif r.source == WIKI_SOURCE:
                    wiki_rows.setdefault(r.vault_path, r)
            gone = [r for r in rows if r.source == WIKI_SOURCE and r.is_active
                    and (r.vault_path not in images or wiki_rows.get(r.vault_path) is not r)]
            new = [rel for rel in sorted(images) if rel not in wiki_rows]
            forget_thumbs(*(root / r.vault_path for r in gone if r.vault_path not in images))
            gone_by_hash: Dict[str, List[Any]] = {}
            for r in gone:
                if r.file_hash:
                    gone_by_hash.setdefault(r.file_hash, []).append(r)
            for r in vanished:
                if r.file_hash:
                    gone_by_hash.setdefault(r.file_hash, []).append(r)
            truncated = len(new) > GALLERY_WIKI_INDEX_MAX_NEW
            for rel in new[:GALLERY_WIKI_INDEX_MAX_NEW]:
                path = root / rel
                try:
                    digest = _sha256_file(path)
                except OSError:
                    continue
                size, mtime = images[rel]
                cands = gone_by_hash.get(digest)
                mover = cands.pop(next((i for i, m in enumerate(cands) if m.vault_path == rel), 0)) \
                    if cands else None
                if mover is not None:
                    _move_spec(root, mover.vault_path, rel)
                    mover.vault_path = rel
                    mover.file_size = size
                    if mover in gone:
                        gone.remove(mover)
                    mover.is_active = True
                    stats["moved"] += 1
                    continue
                width, height, animated = _image_meta(path)
                row_id = str(uuid.uuid4())
                created = datetime.fromtimestamp(mtime, timezone.utc).replace(tzinfo=None)
                db.add(GalleryImage(
                    id=row_id, filename=f"wiki-{row_id}{path.suffix.lower()}", prompt=path.stem, caption="",
                    owner=owner, is_active=True, favorite=False, tags="", ai_tags="",
                    file_hash=digest, file_size=size, width=width, height=height, animated=animated,
                    vault_path=rel, source=WIKI_SOURCE, created_at=created, updated_at=created,
                ))
                stats["added"] += 1
            for r in gone:
                if wiki_rows.get(r.vault_path) not in (None, r):
                    db.delete(r)
                elif truncated:
                    continue
                else:
                    r.is_active = False
                stats["removed"] += 1
            for rel, r in wiki_rows.items():
                if r in gone or rel not in images:
                    continue
                size = images[rel][0]
                if r.file_size != size:
                    try:
                        r.file_hash = _sha256_file(root / rel)
                    except OSError:
                        continue
                    r.file_size = size
                    width, height, verdict = _image_meta(root / rel)
                    r.width, r.height = width, height
                    if verdict is not None:
                        r.animated = verdict
                    stats["updated"] += 1
            # Rows never probed for animation (Animations album), a few per pass; then visual-tool animations
            # a row calls still (repair). A failed read leaves the row as it is.
            from src.constants import GALLERY_ANIM_PROBE_MAX
            live = [r for rel, r in wiki_rows.items() if r not in gone and rel in images]
            unprobed = [r for r in live if r.animated is None]
            doubtful = [r for r in live if r.animated is False and _says_animation(r)]
            for r in (unprobed + doubtful)[:GALLERY_ANIM_PROBE_MAX]:
                verdict = _image_meta(root / r.vault_path)[2]
                if verdict is not None and (r.animated is None or verdict):
                    r.animated = bool(verdict)
            db.commit()
        except Exception:
            db.rollback()
            raise
    return stats


def drop_vanished(owner, rel: str) -> int:
    """``rel`` purged from Trash; drop its inactive row."""
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        try:
            rows = (_rows_query(db, owner or None)
                    .filter(GalleryImage.source == WIKI_SOURCE, GalleryImage.is_active == False,  # noqa: E712
                            GalleryImage.vault_path == rel).all())
            ids = [r.id for r in rows]
            for r in rows:
                db.delete(r)
            db.commit()
        except Exception:
            db.rollback()
            raise
    try:
        purge_chat_refs(ids, [rel] if rel else [])
    except Exception as exc:
        logger.warning("Gallery: chat clean-up after deleting %s failed: %s", rel, exc)
    return len(ids)


def _event_matches(ev: Dict[str, Any], ids: set, urls: set) -> bool:
    if ev.get("image_id") in ids:
        return True
    url = str(ev.get("image_url") or "").split("&v=", 1)[0]
    return bool(url) and url in urls


def purge_chat_refs(image_ids: List[str], rels: List[str] = ()) -> int:
    """Drop chat bubbles of purged Gallery file. Returns count."""
    import json
    from sqlalchemy import or_
    from core.database import ChatMessage, SessionLocal
    ids = {str(i) for i in image_ids if i}
    urls = {stable_url(i) for i in ids} | {file_url(r) for r in rels if r}
    if not ids and not urls:
        return 0
    needles = list(ids) + [r for r in rels if r]
    touched_sessions: set = set()
    changed = 0
    with SessionLocal() as db:
        try:
            msgs = (db.query(ChatMessage)
                    .filter(ChatMessage.meta_data.isnot(None),
                            or_(*[ChatMessage.meta_data.like(f"%{n}%") for n in needles]))
                    .all())
            doomed = []
            for m in msgs:
                try:
                    meta = json.loads(m.meta_data or "")
                except ValueError:
                    continue
                if not isinstance(meta, dict):
                    continue
                events = meta.get("tool_events") or []
                keep = [ev for ev in events if not (isinstance(ev, dict) and _event_matches(ev, ids, urls))]
                if len(keep) == len(events):
                    continue
                changed += 1
                touched_sessions.add(m.session_id)
                if keep:
                    meta["tool_events"] = keep
                    m.meta_data = json.dumps(meta)
                    continue
                doomed.append(m)
                prev = (db.query(ChatMessage)
                        .filter(ChatMessage.session_id == m.session_id, ChatMessage.timestamp < m.timestamp)
                        .order_by(ChatMessage.timestamp.desc()).first())
                if prev is not None and prev.role == "user":
                    try:
                        prev_meta = json.loads(prev.meta_data) if prev.meta_data else {}
                    except ValueError:
                        prev_meta = {}
                    if not (isinstance(prev_meta, dict) and prev_meta.get("tool_events")):
                        doomed.append(prev)
            for m in {id(x): x for x in doomed}.values():
                db.delete(m)
            if changed:
                db.commit()
        except Exception:
            db.rollback()
            raise
    if touched_sessions:
        try:
            from core.models import get_session_manager_instance
            mgr = get_session_manager_instance()
            for sid in touched_sessions:
                if mgr is not None and sid in mgr.sessions:
                    try:
                        mgr._load_session_from_db(sid)
                    except Exception:
                        mgr.sessions.pop(sid, None)
        except Exception:
            pass
    return changed


def forget_sync(owner=None) -> None:
    """Force next ``sync_owner`` run."""
    with _SYNC_LOCK:
        if owner is None:
            _LAST_SYNC.clear()
            _LAST_FORCED.clear()
        else:
            _LAST_SYNC.pop(_owner_key(owner), None)
            _LAST_FORCED.pop(_owner_key(owner), None)


_LAST_FORCED: Dict[str, float] = {}


def may_force_sync(owner) -> bool:
    """True at most once per VAULT_GALLERY_FORCE_SYNC_SECONDS per owner."""
    from src.constants import VAULT_GALLERY_FORCE_SYNC_SECONDS
    key = _owner_key(owner or None)
    now = time.monotonic()
    with _SYNC_LOCK:
        if now - _LAST_FORCED.get(key, -1e9) < VAULT_GALLERY_FORCE_SYNC_SECONDS:
            return False
        _LAST_FORCED[key] = now
        return True


def row_file(img) -> Optional[Path]:
    """Vault file behind a Gallery row, or None."""
    if not img.vault_path:
        return None
    try:
        path = vs.confine(vs.owner_root(img.owner or None), img.vault_path)
    except VaultError:
        return None
    return path if path.is_file() and not path.is_symlink() else None


def image_url(img) -> Optional[str]:
    """Vault URL of row's file; ``&v=`` busts cache."""
    if not img.vault_path:
        return None
    url = file_url(img.vault_path)
    return url + "&v=" + img.file_hash[:10] if img.file_hash else url


# ── embedding, deleting ───────────────────────────────────────────────────

def insert_into_page(owner, page_rel: str, target: str) -> Dict[str, Any]:
    """Append ``![[target]]`` to page ``page_rel``."""
    from src.vault import editor as vault_editor
    owner = owner or None
    page = vs.read_page(owner, page_rel)
    body = page["body"].rstrip("\n")
    line = f"![[{target}]]"
    body = (body + "\n\n" if body else "") + line + "\n"
    return vault_editor.save_page(owner, page["path"], body=body, base_hash=page["hash"])


def _spec_rel(rel: str) -> str:
    from src.constants import VISUAL_SPEC_SUFFIX
    return rel + VISUAL_SPEC_SUFFIX


def _move_spec(root: Path, old_rel: Optional[str], new_rel: str) -> None:
    if not old_rel:
        return
    try:
        old = vs.confine(root, _spec_rel(old_rel))
        new = vs.confine(root, _spec_rel(new_rel))
        if old.is_file() and not new.exists():
            os.replace(old, new)
    except (VaultError, OSError):
        pass


def _write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_bytes(content)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def store_outside(owner, content: bytes, ext: str, *, name: str = "", session_id: Optional[str] = None):
    """A picture from outside (web page, workspace file), marked as such; the same bytes once."""
    from core import database
    from core.owner_identity import owner_clause
    from src.constants import GALLERY_ORIGIN_DOCUMENT
    from src.vault import history, trust
    img = database.GalleryImage
    with database.SessionLocal() as db:
        known = db.query(img).filter(img.file_hash == hashlib.sha256(content).hexdigest(), img.is_active == True,  # noqa: E712
                                     img.vault_path.isnot(None), owner_clause(img.owner, owner, empty="ownerless")).first()
        if known is not None:
            db.expunge(known)
            return known
    row = store_image(owner, content, ext, name=name, session_id=session_id, origin=GALLERY_ORIGIN_DOCUMENT)
    history.mark_media(owner, row.vault_path, row.file_hash or "", trust.AGENT_TAINTED)
    return row


def store_image(owner, content: bytes, ext: str, *, name: str = "", prompt: str = "", caption: str = "",
                model: str = "", size: str = "", quality: str = "", tags: str = "",
                session_id: Optional[str] = None, album_id: Optional[str] = None,
                meta: Optional[Dict[str, Any]] = None, spec: Optional[Dict[str, Any]] = None,
                caption_source: Optional[str] = None, origin: Optional[str] = None):
    """Store new image/video in its album's folder under the media folder, index it. Returns detached row.
    ``origin`` (GALLERY_ORIGINS) defaults from ``model`` (``origin_for``)."""
    import json
    from core.database import GalleryImage, SessionLocal
    owner = owner or None
    ext = "." + str(ext or "png").lower().lstrip(".")
    if ext not in MEDIA_TYPES:
        raise VaultError(f"Unsupported image or video type {ext}")
    is_video = ext in VIDEO_TYPES
    big = not is_video and str(model or "").startswith("make_visual:")
    if len(content) > (_stored_max("x" + ext) if big else _max_bytes("x" + ext)):
        raise VaultError("The file is too large for the wiki")
    root = vs.owner_root(owner, create=True)
    stem = vs.safe_filename((name or prompt or ("Video" if is_video else "Image")).strip().splitlines()[0][:60])
    from src.vault import album_folders
    origin = origin or origin_for(model)
    hint = False if is_video else bool((meta or {}).get("animated") or "animation" in str(tags or "").split(","))
    with vs._LOCK:
        folder = vs.confine(root, album_folders.folder_for_new(owner, album_id, origin, hint))
        folder.mkdir(parents=True, exist_ok=True)
        dest = vs._unique(folder / f"{stem}{ext}")
        n = 2
        while (root / _spec_rel(vs.rel_path(root, dest))).exists():
            dest = vs._unique(folder / f"{stem} {n}{ext}")
            n += 1
        _write_bytes(dest, content)
        rel = vs.rel_path(root, dest)
        if spec is not None:
            _write_bytes(root / _spec_rel(rel), json.dumps(spec, ensure_ascii=False, indent=1).encode("utf-8"))
    meta = dict(meta or {})
    animated = False if is_video else None
    if not is_video:
        width, height, animated = _image_meta(dest)
        if animated is None and meta.get("animated") is not None:
            animated = bool(meta["animated"])
        if not meta.get("width"):
            meta["width"], meta["height"] = width, height
        if not album_id and album_folders.builtin_folder(origin, animated) != album_folders.builtin_folder(origin, hint):
            dest, rel = _rehome_new(root, dest, rel, album_folders.folder_for_new(owner, None, origin, animated))
    if spec is not None and ext == ".svg":
        from core import hooks
        hooks.run("visual.svg_poster_made", dest)
    row_id = str(uuid.uuid4())
    with SessionLocal() as db:
        try:
            row = GalleryImage(
                id=row_id, filename=f"wiki-{row_id}{ext}", prompt=prompt or stem, caption=caption or "",
                model=model or None, size=size or None, quality=quality or None, tags=tags or "", ai_tags="",
                session_id=session_id, album_id=album_id, owner=owner, is_active=True, favorite=False,
                file_hash=hashlib.sha256(content).hexdigest(), file_size=len(content),
                width=meta.get("width"), height=meta.get("height"), taken_at=meta.get("taken_at"),
                camera_make=meta.get("camera_make"), camera_model=meta.get("camera_model"),
                gps_lat=meta.get("gps_lat"), gps_lng=meta.get("gps_lng"),
                vault_path=rel, source=WIKI_SOURCE, origin=origin, animated=animated,
            )
            if caption:
                from src.gallery import trust as gallery_trust
                row.caption_source = caption_source or gallery_trust.default_source()
            db.add(row)
            db.commit()
            db.refresh(row)
            db.expunge(row)
            return row
        except Exception:
            db.rollback()
            for path in (dest, root / _spec_rel(rel)):
                try:
                    path.unlink()
                except OSError:
                    pass
            raise


def _rehome_new(root: Path, dest: Path, rel: str, folder: str) -> Tuple[Path, str]:
    """A new file whose decoder verdict changed its album (a visual-tool animation -> Animations): file and spec
    into that folder. Unchanged on failure."""
    with vs._LOCK:
        try:
            target_dir = vs.confine(root, folder)
            target_dir.mkdir(parents=True, exist_ok=True)
            new = vs._unique(target_dir / dest.name)
            while (root / _spec_rel(vs.rel_path(root, new))).exists():
                new = vs._unique(target_dir / f"{new.stem} 2{new.suffix}")
            os.replace(dest, new)
        except (OSError, VaultError):
            return dest, rel
        new_rel = vs.rel_path(root, new)
        _move_spec(root, rel, new_rel)
        return new, new_rel


def stable_url(image_id: str) -> str:
    """Chat URL names row, survives moves."""
    from urllib.parse import quote
    return "/api/vault/gallery/image/" + quote(str(image_id), safe="")


def store_chat_image(owner, content: bytes, ext: str = "png", **kw) -> Dict[str, Any]:
    """Chat image into wiki media folder. Returns {image_id, image_url, vault_path, file_hash}."""
    if kw.get("session_id"):
        from core.database import Session, SessionLocal
        with SessionLocal() as db:
            if db.get(Session, kw["session_id"]) is None:
                kw["session_id"] = None
    row = store_image(owner, content, ext, **kw)
    return {"image_id": row.id, "image_url": stable_url(row.id), "vault_path": row.vault_path,
            "file_hash": row.file_hash}


def mark_copy_level(owner, image_id: str, level: str) -> None:
    """Trust of a Gallery row's file copied from elsewhere (read by inspect_media and wiki reads)."""
    from core.database import GalleryImage, SessionLocal
    from src.vault import history as vault_history
    with SessionLocal() as db:
        row = db.get(GalleryImage, image_id)
        if row is None or (row.owner or None) != (owner or None) or not row.vault_path:
            return
        rel, digest = row.vault_path, row.file_hash or ""
    vault_history.mark_media(owner or None, rel, digest, level)


def replace_file(img, content: bytes) -> Path:
    """Overwrite row file in place. Returns path."""
    if not img.vault_path:
        raise VaultError("Image file not found")
    path = vs.confine(vs.owner_root(img.owner or None), img.vault_path)
    if path.is_symlink():
        raise VaultError("Image file not found")
    with vs._LOCK:
        _write_bytes(path, content)
    return path


def read_spec(img) -> Optional[Dict[str, Any]]:
    """Visual spec beside image, or None."""
    import json
    if not (img.source == WIKI_SOURCE and img.vault_path):
        return None
    try:
        path = vs.confine(vs.owner_root(img.owner or None), _spec_rel(img.vault_path))
        if not path.is_file() or path.is_symlink():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except (VaultError, OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("template") else None


def write_spec(img, spec: Dict[str, Any]) -> None:
    import json
    if not (img.source == WIKI_SOURCE and img.vault_path):
        raise VaultError("Only wiki images keep a visual spec")
    path = vs.confine(vs.owner_root(img.owner or None), _spec_rel(img.vault_path))
    with vs._LOCK:
        _write_bytes(path, json.dumps(spec, ensure_ascii=False, indent=1).encode("utf-8"))
    if img.vault_path.lower().endswith(".svg"):
        from core import hooks
        hooks.run("visual.svg_poster_made", vs.confine(vs.owner_root(img.owner or None), img.vault_path))


def trash_image(owner, rel: str, *, with_token: bool = False):
    """Move media ``rel`` to ``.trash/``. ``with_token`` adds Undo token."""
    from src.constants import VAULT_TRASH_FOLDER
    owner = owner or None
    root = vs.owner_root(owner)
    path = vs.confine(root, rel)
    from src.vault import file_types
    if not file_types.is_wiki_file(path.name):
        raise VaultError("Only wiki files are deleted here")
    with vs._LOCK:
        if not path.is_file() or path.is_symlink():
            raise VaultError("File not found")
        trash = root / VAULT_TRASH_FOLDER
        trash.mkdir(parents=True, exist_ok=True)
        dest = vs._unique(trash / path.name)
        os.replace(path, dest)
        forget_thumbs(path)
        token = None
        try:
            from src.vault import trash as vault_trash
            token = vault_trash.record_file(owner, dest.name, vs.rel_path(root, path))
        except Exception:
            pass
    return (vs.rel_path(root, dest), token) if with_token else vs.rel_path(root, dest)


def trash_row(img) -> Optional[str]:
    """Move one active GalleryImage row to the Trash (caller commits). Trash token (source ``wiki_images``), or
    None when its wiki file was already gone. VaultError for any other file problem. Feature callbacks
    ``gallery.row_trashed(img)`` run first (visual-tool route memory "undone")."""
    if str(img.model or "").startswith("make_visual:"):
        from core import hooks
        hooks.run("gallery.row_trashed", img)
    token = None
    if img.vault_path:
        try:
            _moved, token = trash_image(img.owner, img.vault_path, with_token=True)
        except VaultError as exc:
            if "not found" not in str(exc).lower():
                raise
    img.is_active = False
    return token


def trash_copy(owner, rel: str) -> Tuple[str, str]:
    """Copy media ``rel`` and its visual spec (sidecar ``<trash name>.visual.json``) into ``.trash/`` before it is
    overwritten in place; listed in the shared Trash (restorable). (trash name, token)."""
    import shutil
    from src.constants import VAULT_TRASH_FOLDER
    owner = owner or None
    root = vs.owner_root(owner)
    path = vs.confine(root, rel)
    with vs._LOCK:
        if not path.is_file() or path.is_symlink():
            raise VaultError("File not found")
        trash = root / VAULT_TRASH_FOLDER
        trash.mkdir(parents=True, exist_ok=True)
        dest = vs._unique(trash / path.name)
        shutil.copyfile(path, dest)
        spec = root / _spec_rel(rel)
        if spec.is_file() and not spec.is_symlink():
            shutil.copyfile(spec, trash / _spec_rel(dest.name))
        from src.vault import trash as vault_trash
        token = vault_trash.record_file(owner, dest.name, rel)
    return dest.name, token


def _thumb_home(path) -> Optional[Path]:
    """Thumbnail folder of a vault file (or of everything under a vault folder): the path under VAULT_DIR mirrored
    below VAULT_THUMB_DIR, so a deleted / moved file or folder drops its thumbnails with one rmtree. None
    outside the vault."""
    from src import constants as c
    rel = os.path.relpath(os.path.abspath(os.fspath(path)), os.path.abspath(c.VAULT_DIR))
    if rel in (".", "..") or rel.startswith(".." + os.sep) or os.path.isabs(rel):
        return None
    return Path(c.VAULT_THUMB_DIR) / rel


def forget_thumbs(*paths) -> None:
    """Drop the cached thumbnails of vault files / folders deleted, moved or renamed (old paths). Never raises."""
    import shutil
    for path in paths:
        try:
            home = _thumb_home(path)
            if home is not None and home.is_dir():
                shutil.rmtree(home, ignore_errors=True)
        except Exception:
            pass


def _poster_ms(path: Path) -> int:
    """``poster_ms`` of the visual spec beside ``path`` (visual-tool animations), else 0."""
    import json
    from src.constants import VISUAL_SPEC_SUFFIX
    spec = path.with_name(path.name + VISUAL_SPEC_SUFFIX)
    try:
        if spec.is_symlink() or not spec.is_file():
            return 0
        val = json.loads(spec.read_text(encoding="utf-8")).get("poster_ms")
        return max(0, int(val)) if isinstance(val, (int, float)) else 0
    except (OSError, ValueError, AttributeError):
        return 0


def thumb_for(path: Path) -> Optional[Tuple[Path, str]]:
    """(cached thumbnail, media type) of a wiki image for grids, or None = serve the original (not a still type,
    small already, unreadable, or the thumbnail would not be smaller). An animation (animated WebP / GIF /
    APNG, read from the file) of any size gets its first frame as a still. Kept per file version (mtime +
    size); a new version drops the old one, ``forget_thumbs`` the rest."""
    from src import constants as c
    suffix = path.suffix.lower()
    if suffix == ".svg":  # SVG visual -> its made poster, never drawn here
        from core import hooks
        return next((r for r in hooks.run("visual.svg_poster", path) if r), None)
    may_animate = suffix in c.VAULT_THUMB_ANIM_TYPES
    if suffix not in c.VAULT_THUMB_TYPES and not may_animate:
        return None
    try:
        st = path.stat()
    except OSError:
        return None
    small = st.st_size < c.VAULT_THUMB_MIN_BYTES
    if small and not may_animate:
        return None
    folder = _thumb_home(path)
    if folder is None:
        return None
    poster = _poster_ms(path) if may_animate else 0
    stem = f"{st.st_mtime_ns}-{st.st_size}-{c.VAULT_THUMB_SIDE}" + (f"-p{poster}" if poster else "")
    for ext, media in ((".jpg", "image/jpeg"), (".webp", "image/webp")):
        hit = folder / (stem + ext)
        if hit.is_file():
            return hit, media
    keep = folder / (stem + ".orig")
    if keep.exists():
        return None
    from src.gallery import image_worker
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.iterdir():
            if old.is_file() and not old.name.startswith(stem):
                old.unlink(missing_ok=True)
        out = folder / (stem + ".new")
        res = image_worker.thumbnail(path, out, size=c.VAULT_THUMB_SIDE, quality=c.VAULT_THUMB_QUALITY,
                                     short=True, keep_alpha=True, first_frame=may_animate,
                                     only_animated=small, still=not may_animate, poster_ms=poster)
        webp = res.get("format") == "WEBP"
        final = folder / (stem + (".webp" if webp else ".jpg"))
        os.replace(out, final)
        if not res.get("animated") and final.stat().st_size >= st.st_size:
            final.unlink(missing_ok=True)
            keep.touch()
            return None
        return final, ("image/webp" if webp else "image/jpeg")
    except image_worker.ImageFailed:
        try:
            keep.touch()
        except OSError:
            pass
        return None
    except OSError:
        return None
