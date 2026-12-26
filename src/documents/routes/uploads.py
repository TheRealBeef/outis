import os
import time
import json
import asyncio
import hashlib
from pathlib import Path
from fastapi import APIRouter, Request, File, UploadFile, HTTPException, Form
from core.error_shape import server_error
from typing import List, Optional
import logging
from core.middleware import require_admin
from core.database import (
    SessionLocal,
    ChatMessage as DbChatMessage,
    CalendarCal,
    CalendarEvent,
    Document,
    DocumentVersion,
    GalleryImage,
    Session as DbSession,
)
from core.deps import effective_user, is_delegated_credential
from core.owner_identity import auth_disabled
from src.constants import FILE_SANDBOX_CSP
from core.attachment_refs import attachment_refs_from_metadata
from core.path_confinement import is_inside
from src.documents.uploads import UploadCleanupSafetyError, count_recent_uploads
from core.upload_refs import extract_upload_ids
from core.request_body import json_object

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/upload", tags=["upload"])
UPLOAD_RESPONSE_HEADERS = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": FILE_SANDBOX_CSP}

def _upload_ids_from_persisted_text(value: object) -> set[str]:
    """Canonical upload IDs in persisted text (attachment refs, PDF source markers).
    Over-matching on purpose: keeping extra bytes beats deleting referenced ones."""
    return extract_upload_ids(value)


def _upload_ids_from_message_metadata(raw_metadata: object) -> set[str]:
    """Attachment IDs from persisted chat metadata JSON.
    Malformed metadata raises; admin cleanup route then aborts."""
    if raw_metadata in (None, ""):
        return set()
    if isinstance(raw_metadata, str):
        metadata = json.loads(raw_metadata)
    else:
        metadata = raw_metadata
    if not isinstance(metadata, dict):
        raise ValueError("chat message metadata must be a JSON object")

    attachments = metadata.get("attachments")
    if attachments is not None:
        if not isinstance(attachments, list) or any(
            not isinstance(item, dict) for item in attachments
        ):
            raise ValueError("chat message attachments metadata is malformed")

    ids = {
        str(ref["attachment_id"])
        for ref in attachment_refs_from_metadata(metadata)
        if ref.get("attachment_id")
    }
    ids.update(_upload_ids_from_persisted_text(json.dumps(metadata)))
    return ids


def _collect_persisted_upload_references() -> tuple[set[str], set[str]]:
    """Upload IDs / hashes still referenced by durable data.
    Caller treats any exception as incomplete scan: fail closed."""
    referenced_ids: set[str] = set()
    referenced_hashes: set[str] = set()
    with SessionLocal() as db:
        for content, raw_metadata in db.query(
            DbChatMessage.content,
            DbChatMessage.meta_data,
        ).yield_per(500):
            referenced_ids.update(_upload_ids_from_persisted_text(content))
            referenced_ids.update(_upload_ids_from_message_metadata(raw_metadata))

        for (content,) in db.query(Document.current_content).yield_per(500):
            referenced_ids.update(_upload_ids_from_persisted_text(content))

        for (content,) in db.query(DocumentVersion.content).yield_per(500):
            referenced_ids.update(_upload_ids_from_persisted_text(content))

        for filename, file_hash in db.query(
            GalleryImage.filename,
            GalleryImage.file_hash,
        ).yield_per(500):
            referenced_ids.update(_upload_ids_from_persisted_text(filename))
            if file_hash:
                referenced_hashes.add(str(file_hash))

        from src.vault import notes as vault_notes
        for n in vault_notes.list_notes(vault_notes.ANY, archived=None):
            for value in (n.image_url, n.color, n.content, n.items):
                referenced_ids.update(_upload_ids_from_persisted_text(value))

        for (color,) in db.query(CalendarCal.color).yield_per(500):
            referenced_ids.update(_upload_ids_from_persisted_text(color))

        for color, description, location in db.query(
            CalendarEvent.color,
            CalendarEvent.description,
            CalendarEvent.location,
        ).yield_per(500):
            for value in (color, description, location):
                referenced_ids.update(_upload_ids_from_persisted_text(value))

        # Daily Housekeeping cleanup, so every other upload-id carrier counts: other tables' text columns,
        # wiki pages on disk, scheduled / staged emails, settings / persona files. Read error aborts (fail
        # closed).
        referenced_ids.update(_upload_ids_from_other_tables(db))
        referenced_ids.update(_upload_ids_from_vault_files())
        referenced_ids.update(_upload_ids_from_scheduled_emails())
        referenced_ids.update(_upload_ids_from_settings_files())
        return referenced_ids, referenced_hashes


_REFERENCE_SCAN_DONE = frozenset({"chat_messages", "documents", "document_versions", "gallery_images",
                                  "calendars", "calendar_events", "vault_chunks"})
_REFERENCE_SCAN_SKIP_COLUMNS = frozenset({("editor_drafts", "payload"), ("editor_drafts", "thumbnail")})


def _upload_ids_from_other_tables(db) -> set[str]:
    """Upload ids in every other app.db table's text columns."""
    from sqlalchemy import JSON, String, Text, inspect as sa_inspect
    from core.database import Base, EncryptedText
    present = set(sa_inspect(db.get_bind()).get_table_names())
    found: set[str] = set()
    for table in Base.metadata.sorted_tables:
        if table.name in _REFERENCE_SCAN_DONE or table.name not in present:
            continue
        cols = [c for c in table.columns
                if isinstance(c.type, (String, Text, JSON)) and not isinstance(c.type, EncryptedText)
                and (table.name, c.name) not in _REFERENCE_SCAN_SKIP_COLUMNS]
        if not cols:
            continue
        for row in db.execute(table.select().with_only_columns(*cols)).yield_per(500):
            for value in row:
                if value is None:
                    continue
                found.update(_upload_ids_from_persisted_text(
                    value if isinstance(value, str) else json.dumps(value, default=str)))
    return found


def _upload_ids_from_vault_files() -> set[str]:
    """Upload ids in every owner's wiki pages (frontmatter included)."""
    from src.vault import store as vs
    found: set[str] = set()
    base = vs.vault_root()
    if not base.is_dir():
        return found
    for path in base.rglob("*.md"):
        if path.is_symlink() or not path.is_file():
            continue
        found.update(_upload_ids_from_persisted_text(path.read_text(encoding="utf-8", errors="replace")))
    return found


def _upload_ids_from_scheduled_emails() -> set[str]:
    """Upload ids in scheduled sends and agent-staged emails (own SQLite)."""
    import sqlite3
    from src.constants import SCHEDULED_EMAILS_DB
    found: set[str] = set()
    if not os.path.isfile(SCHEDULED_EMAILS_DB):
        return found
    conn = sqlite3.connect(f"file:{SCHEDULED_EMAILS_DB}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        if "scheduled_emails" not in tables:
            return found
        for row in conn.execute("SELECT * FROM scheduled_emails"):
            for value in row:
                if isinstance(value, str):
                    found.update(_upload_ids_from_persisted_text(value))
    finally:
        conn.close()
    return found


def _upload_ids_from_settings_files() -> set[str]:
    """Upload ids in settings, preferences, persona files (avatars, icons, backgrounds)."""
    from src import constants as C
    found: set[str] = set()
    for name in ("SETTINGS_FILE", "USER_PREFS_FILE", "PRESETS_FILE", "PERSONA_HISTORY_FILE"):
        path = getattr(C, name, None)
        if path and os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as fh:
                found.update(_upload_ids_from_persisted_text(fh.read()))
    return found


def _run_reference_safe_cleanup(upload_handler) -> int:
    referenced_ids, referenced_hashes = _collect_persisted_upload_references()
    return upload_handler.cleanup_old_uploads(
        referenced_upload_ids=referenced_ids,
        referenced_upload_hashes=referenced_hashes,
    )

def setup_upload_routes(upload_handler):

    def _upload_root() -> str:
        from src.constants import UPLOAD_DIR
        return os.path.realpath(getattr(upload_handler, "upload_dir", UPLOAD_DIR))

    def _path_inside_upload_dir(path: str) -> bool:
        return is_inside(_upload_root(), path)

    def _checked_user(request: Request, file_owner: str | None) -> str | None:
        """The caller, refused unless owner or admin (an API token never counts as admin). Sign-in off: no check."""
        current_user = effective_user(request)
        auth_mgr = getattr(request.app.state, "auth_manager", None)
        if auth_disabled() or not (auth_mgr and auth_mgr.is_configured):
            return current_user
        if not current_user:
            raise HTTPException(403, "Access denied")
        if file_owner != current_user and (is_delegated_credential(request) or not auth_mgr.is_admin(current_user)):
            raise HTTPException(404, "File not found")
        return current_user

    def _resolve_upload_path(file_id: str) -> str:
        from src.constants import UPLOAD_DIR
        get_info = getattr(upload_handler, "get_upload_info", None)
        info = get_info(file_id) if callable(get_info) else None
        if isinstance(info, dict) and info.get("workspace"):
            placed = upload_handler.stored_path(file_id)
            if not placed:
                raise HTTPException(404, "File not found")
            return placed
        upload_root = getattr(upload_handler, "upload_dir", UPLOAD_DIR)
        direct = os.path.join(upload_root, file_id)
        if os.path.lexists(direct):
            if not _path_inside_upload_dir(direct):
                raise HTTPException(403, "Access denied")
            if os.path.isfile(direct):
                return direct
            raise HTTPException(404, "File not found")

        for root, _dirs, files in os.walk(upload_root, followlinks=False):
            if file_id not in files:
                continue
            path = os.path.join(root, file_id)
            if not _path_inside_upload_dir(path):
                raise HTTPException(403, "Access denied")
            if os.path.isfile(path):
                return path
            raise HTTPException(404, "File not found")

        raise HTTPException(404, "File not found")

    def _valid_session_id_for_owner(db, session_id: str | None, owner: str | None) -> str | None:
        if not session_id:
            return None
        sess = db.query(DbSession).filter(DbSession.id == session_id).first()
        if not sess:
            return None
        if owner and sess.owner and sess.owner != owner:
            return None
        return session_id

    def _promote_chat_image_to_gallery(meta: dict, owner: str | None, session_id: str | None = None,
                                       gallery_id: str | None = None) -> str | None:
        """Show chat images in Gallery; chat storage unchanged."""
        is_image_file = getattr(upload_handler, "is_image_file", None)
        if not callable(is_image_file):
            return None
        if not is_image_file(meta.get("name", ""), meta.get("mime", "")):
            return None

        source_path = meta.get("path")
        if not source_path or not os.path.isfile(source_path):
            return None

        from src.vault import gallery as vault_gallery
        with SessionLocal() as db:
            try:
                file_hash = meta.get("hash")
                if gallery_id:
                    existing = db.query(GalleryImage).filter(
                        GalleryImage.id == gallery_id,
                        GalleryImage.is_active == True,  # noqa: E712
                    ).first()
                    if existing and (existing.owner or None) == (owner or None):
                        content = Path(source_path).read_bytes()
                        vault_gallery.replace_file(existing, content)
                        existing.file_hash = file_hash or hashlib.sha256(content).hexdigest()
                        existing.file_size = len(content)
                        existing.width = meta.get("width")
                        existing.height = meta.get("height")
                        db.commit()
                        return existing.id
                if file_hash:
                    q = db.query(GalleryImage).filter(
                        GalleryImage.file_hash == file_hash,
                        GalleryImage.is_active == True,  # noqa: E712
                    )
                    if owner:
                        q = q.filter(GalleryImage.owner == owner)
                    existing = q.first()
                    if existing:
                        return existing.id

                ext = Path(meta.get("name") or source_path).suffix.lower()
                if ext not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
                    mime_ext = {
                        "image/png": ".png",
                        "image/jpeg": ".jpg",
                        "image/jpg": ".jpg",
                        "image/webp": ".webp",
                        "image/gif": ".gif",
                    }.get(meta.get("mime", ""))
                    ext = mime_ext or ".png"
                stored = vault_gallery.store_chat_image(
                    owner, Path(source_path).read_bytes(), ext,
                    name=Path(meta.get("name") or "").stem or "Chat upload",
                    prompt=meta.get("name") or "Chat upload", model="chat-upload",
                    session_id=_valid_session_id_for_owner(db, session_id, owner),
                    meta={"width": meta.get("width"), "height": meta.get("height")})
                return stored["image_id"]
            except Exception as e:
                db.rollback()
                logger.warning("Failed to add chat image upload to gallery: %s", e)
                return None
    
    @router.post("")
    async def api_upload(
        request: Request,
        files: List[UploadFile] = File(...),
        session_id: Optional[str] = Form(None),
        gallery_id: Optional[str] = Form(None),
        outside: List[str] = Form(default=[]),
    ):
        if not isinstance(session_id, str):
            session_id = None
        outside_flags = [str(v).strip().lower() in ("1", "true", "on", "yes")
                         for v in (outside if isinstance(outside, list) else []) if isinstance(v, str)]
        if not files:
            raise HTTPException(400, "No files uploaded")
            
        client_ip = request.client.host if request.client else "unknown"
        out = []

        # Per-IP limit counts recent upload events, not files in batch (multi-file request must not trip it).
        # save_upload rate-limits per file.
        recent_uploads = count_recent_uploads(
            upload_handler.upload_rate_log.get(client_ip, []), time.time()
        )

        if recent_uploads >= upload_handler.max_concurrent_uploads:
            raise HTTPException(
                status_code=429,
                detail=f"Maximum concurrent uploads ({upload_handler.max_concurrent_uploads}) exceeded"
            )
        
        if gallery_id and is_delegated_credential(request):
            gallery_id = None
        token_upload = is_delegated_credential(request)
        for idx, u in enumerate(files):
            try:
                owner = effective_user(request)
                flag = token_upload or (outside_flags[idx] if idx < len(outside_flags) else (
                    len(outside_flags) == 1 and outside_flags[0]))
                from src.trust import upload_trust
                meta = upload_handler.save_upload(u, client_ip, owner=owner,
                                                  **({"trust": upload_trust.OUTSIDE} if flag else {}))
                if flag:
                    if upload_trust.upload_state(meta["id"], meta.get("owner", owner),
                                                 upload_handler) != upload_trust.OUTSIDE:
                        # Fail closed: mark not saved = request fails, nothing attaches.
                        raise HTTPException(500, f"Couldn't save the \"from outside sources\" mark for "
                                                 f"{meta.get('name') or 'a file'}. Nothing was attached; "
                                                 "try again.")
                promoted_gallery_id = _promote_chat_image_to_gallery(meta, owner, session_id, gallery_id)
                if promoted_gallery_id and upload_trust.upload_state(
                        meta["id"], meta.get("owner", owner), upload_handler) == upload_trust.OUTSIDE:
                    from src.vault import gallery as _vg, trust as _vt
                    _vg.mark_copy_level(owner, promoted_gallery_id, _vt.AGENT_TAINTED)
                item = {
                    "id": meta["id"],
                    "name": meta["name"],
                    "mime": meta["mime"],
                    "size": meta["size"],
                    "hash": meta["hash"],
                    "checksum_sha256": meta.get("checksum_sha256") or meta["hash"],
                    "uploaded_at": meta["uploaded_at"],
                    "created_at": meta.get("created_at") or meta["uploaded_at"],
                    "width": meta.get("width"),
                    "height": meta.get("height"),
                    "is_duplicate": meta.get("is_duplicate", False)
                }
                if flag or upload_trust.upload_state(meta["id"], meta.get("owner", owner),
                                                                 upload_handler) == upload_trust.OUTSIDE:
                    item["outside"] = True
                if promoted_gallery_id:
                    item["gallery_id"] = promoted_gallery_id
                out.append(item)
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Failed to process upload {u.filename}: {str(e)}")
                continue
        
        if not out:
            raise HTTPException(500, "All file uploads failed")
            
        return {"files": out}
    
    @router.post("/cleanup")
    async def manual_cleanup(request: Request):
        require_admin(request)
        try:
            cleaned_count = await asyncio.to_thread(
                _run_reference_safe_cleanup,
                upload_handler,
            )
        except UploadCleanupSafetyError:
            logger.exception("Upload cleanup aborted because index safety checks failed")
            raise HTTPException(
                503,
                "Upload cleanup aborted because upload index integrity could not be verified",
            )
        except Exception:
            logger.exception("Upload cleanup skipped because reference discovery failed")
            raise HTTPException(
                503,
                "Upload cleanup skipped because persisted references could not be verified",
            )
        return {"status": "success", "files_cleaned": cleaned_count}

    @router.get("/stats")
    async def upload_stats(request: Request):
        require_admin(request)
        try:
            return upload_handler.get_upload_stats()
        except Exception as e:
            logger.error(f"Failed to get upload stats: {e}")
            raise HTTPException(500, "Failed to get upload statistics")

    @router.get("/{file_id}")
    async def download_file(request: Request, file_id: str, thumb: int = 0):
        """Serve upload by ID. `?thumb=1`: small cached JPEG for image previews."""
        if not upload_handler.validate_upload_id(file_id):
            raise HTTPException(400, "Invalid file ID")
        import mimetypes as _mt
        original_name = file_id
        db = upload_handler._load_upload_index()
        info = next((fi for fi in db.values() if fi.get("id") == file_id), None)
        if info:
            original_name = info.get("name", file_id)
        file_owner = info.get("owner") if info else None
        current_user = _checked_user(request, file_owner)
        path = _resolve_upload_path(file_id)
        mime = (info or {}).get("mime") or _mt.guess_type(path)[0] or "application/octet-stream"
        from core.file_response import conditional_file_response
        if thumb and mime.startswith("image/"):
            try:
                thumb_dir = os.path.join(_upload_root(), ".thumbs")
                os.makedirs(thumb_dir, exist_ok=True)
                thumb_path = os.path.join(thumb_dir, file_id + ".jpg")
                if (not os.path.exists(thumb_path)
                        or os.path.getmtime(thumb_path) < os.path.getmtime(path)):
                    from src.gallery import image_worker
                    await asyncio.to_thread(image_worker.thumbnail, path, thumb_path, size=320, quality=80)
                return conditional_file_response(request, thumb_path, "image/jpeg", UPLOAD_RESPONSE_HEADERS)
            except Exception as e:
                logger.warning(f"Thumbnail generation failed for {file_id}: {e}")
        return conditional_file_response(request, path, mime, UPLOAD_RESPONSE_HEADERS, filename=original_name)

    def _load_upload_info(file_id: str):
        """uploads.json record for file_id."""
        db = upload_handler._load_upload_index()
        return next((fi for fi in db.values() if fi.get("id") == file_id), None)

    def _vision_cache_path(file_id: str) -> str:
        cache_dir = os.path.join(_upload_root(), ".vision")
        os.makedirs(cache_dir, exist_ok=True)
        return os.path.join(cache_dir, file_id + ".txt")

    def _sync_gallery_caption_for_upload(info: dict | None, owner: str | None, text: str,
                                         source: str | None = None) -> None:
        """Copy upload OCR / vision text onto promoted gallery row. With its source (``user`` edit, else vision by
        upload trust)."""
        if not info:
            return
        file_hash = info.get("hash")
        if not file_hash:
            return
        with SessionLocal() as db:
            try:
                q = db.query(GalleryImage).filter(
                    GalleryImage.file_hash == file_hash,
                    GalleryImage.is_active == True,  # noqa: E712
                )
                if owner:
                    q = q.filter(GalleryImage.owner == owner)
                img = q.first()
                if not img:
                    return
                from src.gallery import trust as gallery_trust
                gallery_trust.set_caption(img, text, source or gallery_trust.vision_source(info, owner))
                db.commit()
            except Exception as e:
                db.rollback()
                logger.warning("Failed to sync OCR caption to gallery image: %s", e)

    @router.get("/{file_id}/vision")
    async def get_vision_text(request: Request, file_id: str, force: int = 0):
        """Vision-model OCR / description for an image.
        Cached at UPLOAD_DIR/.vision/{file_id}.txt; force=1 recomputes."""
        if not upload_handler.validate_upload_id(file_id):
            raise HTTPException(400, "Invalid file ID")
        info = _load_upload_info(file_id)
        file_owner = info.get("owner") if info else None
        current_user = _checked_user(request, file_owner)
        path = _resolve_upload_path(file_id)
        import mimetypes as _mt
        mime = (info or {}).get("mime") or _mt.guess_type(path)[0] or ""
        if not mime.startswith("image/"):
            raise HTTPException(400, "Not an image")
        cache_path = _vision_cache_path(file_id)
        # Status / error line goes to client only: never cached, never a Gallery caption.
        from src.gallery.trust import is_status_line
        if not force and os.path.exists(cache_path):
            try:
                with open(cache_path, encoding="utf-8") as f:
                    cached_text = f.read()
                if not is_status_line(cached_text):
                    from src.gallery import trust as gallery_trust
                    from src.trust import upload_trust
                    _src = upload_trust.caption_source(info, cached_text)
                    _sync_gallery_caption_for_upload(
                        info, file_owner or current_user, cached_text,
                        source=_src if _src in (gallery_trust.USER, gallery_trust.OTHER) else None)
                    return {"text": cached_text, "cached": True}
            except Exception as e:
                logger.warning(f"Vision cache read failed for {file_id}: {e}")
        from src.documents.processor import analyze_image_with_vl
        try:
            text = await asyncio.to_thread(analyze_image_with_vl, path, owner=current_user) or ""
        except Exception as e:
            logger.error(f"Vision analysis failed for {file_id}: {e}")
            raise server_error("Vision analysis failed", e) from e
        if is_status_line(text):
            return {"text": text, "cached": False}
        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                f.write(text)
            from src.gallery import trust as gallery_trust
            from src.trust import upload_trust
            upload_trust.set_caption_source(file_id, text, gallery_trust.VISION, upload_handler)
        except Exception as e:
            logger.warning(f"Vision cache write failed for {file_id}: {e}")
        _sync_gallery_caption_for_upload(info, file_owner or current_user, text)
        return {"text": text, "cached": False}

    @router.put("/{file_id}/vision")
    async def put_vision_text(request: Request, file_id: str):
        """Save user-edited vision / OCR text; same cache file, so chat send uses it."""
        if not upload_handler.validate_upload_id(file_id):
            raise HTTPException(400, "Invalid file ID")
        info = _load_upload_info(file_id)
        if not info:
            raise HTTPException(404, "File not found")
        file_owner = info.get("owner")
        current_user = _checked_user(request, file_owner)
        _resolve_upload_path(file_id)
        body = await json_object(request)
        text = (body or {}).get("text", "")
        if not isinstance(text, str):
            raise HTTPException(400, "text must be a string")
        with open(_vision_cache_path(file_id), "w", encoding="utf-8") as f:
            f.write(text)
        from src.gallery import trust as gallery_trust
        own_edit = (file_owner or None) == (current_user or None) and not is_delegated_credential(request)
        edit_source = gallery_trust.USER if own_edit else gallery_trust.OTHER
        from src.trust import upload_trust
        upload_trust.set_caption_source(file_id, text, edit_source, upload_handler)
        _sync_gallery_caption_for_upload(info, file_owner or current_user, text, source=edit_source)
        return {"ok": True}

    async def periodic_rate_limit_cleanup():
        """Hourly rate-limit cleanup."""
        while True:
            await asyncio.sleep(3600)
            upload_handler.cleanup_rate_limits()
    
    return router, periodic_rate_limit_cleanup
