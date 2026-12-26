import os
import re
import json
import uuid
import time
import hashlib
import mimetypes
import shutil
import tempfile
import threading
from datetime import datetime, timedelta

from core.timefmt import iso_utc, now_iso
from typing import Dict, Any, Optional
from fastapi import HTTPException, UploadFile
from core.error_shape import server_error

from core.owner_identity import auth_disabled
from core.path_confinement import is_inside
from core.upload_refs import is_valid_upload_id, reserve_message_upload_references
from src.documents.upload_limits import format_byte_limit, get_chat_upload_max_bytes


def secure_filename(filename: str) -> str:
    """Sanitize filename (werkzeug secure_filename stand-in)."""
    import unicodedata
    filename = unicodedata.normalize("NFKD", filename)
    filename = filename.encode("ascii", "ignore").decode("ascii")
    for sep in (os.sep, os.altsep or "", "/", "\\"):
        if sep:
            filename = filename.replace(sep, "_")
    filename = re.sub(r"[^\w\s\-.]", "", filename).strip()
    filename = re.sub(r"[\s]+", "_", filename)
    filename = filename.lstrip(".")
    return filename or "unnamed"
import logging

logger = logging.getLogger(__name__)

UploadIndexFileSignature = tuple[
    str,
    Optional[int],
    Optional[int],
    Optional[int],
    Optional[int],
    Optional[int],
]
UploadIndexSignature = tuple[UploadIndexFileSignature, ...]


class UploadCleanupSafetyError(RuntimeError):
    """Cleanup can't prove destructive work safe."""


def _build_upload_id(safe_filename: str) -> str:
    """Unique upload id whose extension matches UPLOAD_ID_RE."""
    _, ext = os.path.splitext(safe_filename or "")
    ext = re.sub(r"[^A-Za-z0-9]", "", ext)
    return uuid.uuid4().hex + (("." + ext) if ext else "")


def count_recent_uploads(timestamps, now: float, window: float = 10.0) -> int:
    """Upload events in *timestamps* within last *window* seconds; prior events only."""
    if not timestamps:
        return 0
    cutoff = now - window
    return sum(1 for t in timestamps if t > cutoff)


class UploadHandler:
    def __init__(self, base_dir: str, upload_dir: str):
        self.base_dir = base_dir
        self.upload_dir = upload_dir
        self.max_upload_size = get_chat_upload_max_bytes()
        self.max_concurrent_uploads = 3
        self.cleanup_days = 30
        # per-IP cap per file; must exceed composer batch of 10
        self.upload_rate_limit = 60
        self.upload_rate_window = 60
        
        self.upload_rate_log: Dict[str, list] = {}
        self._upload_rate_lock = threading.Lock()
        self._upload_rate_counter = 0
        self._upload_rate_max_entries = 1000
        self._index_lock = threading.Lock()
        
        os.makedirs(self.upload_dir, exist_ok=True)
        
        try:
            import magic
            self.file_detector = magic.Magic(mime=True)
        except Exception:
            self.file_detector = None
            logger.warning("python-magic not available, falling back to basic detection")

        self._index_cache: Optional[Dict[str, Any]] = None
        self._index_signature: Optional[UploadIndexSignature] = None
    

    def reserve_message_references(self, owner: Optional[str], content: Any, metadata: Any = None) -> Optional[str]:
        """Reserve uploads a chat message names; first missing id, else None."""
        return reserve_message_upload_references(self, owner, content, metadata)

    def inside_base_dir(self, path: str) -> bool:
        """Path inside base directory."""
        return is_inside(self.base_dir, path)
    
    def get_upload_dir(self):
        """Date-based upload directory."""
        now = datetime.now()
        upload_dir = os.path.join(self.upload_dir, now.strftime("%Y"), now.strftime("%m"), now.strftime("%d"))
        os.makedirs(upload_dir, exist_ok=True)
        return upload_dir
    
    def calculate_file_hash(self, file_obj) -> str:
        """SHA-256 of file content."""
        file_obj.seek(0)
        hash_sha256 = hashlib.sha256()
        for chunk in iter(lambda: file_obj.read(4096), b""):
            hash_sha256.update(chunk)
        file_obj.seek(0)
        return hash_sha256.hexdigest()
    
    def detect_content_type(self, file_obj, original_filename: str) -> str:
        """MIME type from content, extension fallback."""
        content_type = "application/octet-stream"
        if self.file_detector:
            try:
                file_obj.seek(0)
                content_type = self.file_detector.from_buffer(file_obj.read(1024))
                file_obj.seek(0)
            except Exception as e:
                logger.warning(f"Failed to detect content type: {e}")
        
        if not content_type or content_type == "application/octet-stream":
            _, ext = os.path.splitext(original_filename.lower())
            if ext:
                content_type = mimetypes.guess_type(original_filename)[0] or content_type
        
        return content_type
        
    def is_image_file(self, filename: str, content_type: str = None) -> bool:
        """Image by extension or content type."""
        image_extensions = {'.png', '.jpg', '.jpeg', '.webp', '.gif'}
        image_mime_types = {
            'image/png', 'image/jpeg', 'image/jpg', 'image/webp', 'image/gif'
        }
        
        _, ext = os.path.splitext(filename.lower())
        if ext in image_extensions:
            return True
            
        if content_type and content_type in image_mime_types:
            return True
            
        return False
        
    def is_document_file(self, filename: str, content_type: str = None) -> bool:
        """Document by extension or content type."""
        document_extensions = {
            '.pdf', '.doc', '.docx', '.xlsx', '.pptx', '.xls', '.epub',
            '.txt', '.py', '.js', '.html', '.htm',
            '.css', '.json', '.md', '.csv', '.log', '.xml', '.yml',
            '.yaml', '.nix', '.sql', '.sh', '.bash', '.c', '.cpp', '.h',
            '.java', '.go', '.rs', '.php', '.rb', '.ts', '.jsx', '.tsx',
            '.calendar', '.ics', '.ical'
        }
        document_mime_types = {
            'application/pdf',
            'application/msword',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            'application/vnd.openxmlformats-officedocument.presentationml.presentation',
            'application/vnd.ms-excel',
            'application/epub+zip',
            'text/plain'
        }
        
        _, ext = os.path.splitext(filename.lower())
        if ext in document_extensions:
            return True
            
        if content_type and content_type in document_mime_types:
            return True
            
        return False
            
    def is_audio_file(self, filename: str, content_type: str = None) -> bool:
        """Audio by extension or content type."""
        audio_extensions = {'.webm', '.wav', '.mp3', '.m4a', '.ogg'}
        audio_mime_types = {
            'audio/webm', 'audio/wav', 'audio/mpeg', 'audio/mp4', 'audio/ogg'
        }
        
        _, ext = os.path.splitext(filename.lower())
        if ext in audio_extensions:
            return True
            
        if content_type and content_type in audio_mime_types:
            return True
            
        return False
    
    def is_safe_file_type(self, content_type: str, filename: str) -> bool:
        """File type safe to store and serve."""
        dangerous_types = {
            'application/x-executable', 'application/x-sharedlib',
            'application/x-dll', 'application/x-msdownload',
            'application/x-sh', 'application/x-bat', 'application/x-vbs',
            'application/javascript', 'application/x-javascript'
        }
        
        dangerous_extensions = {
            '.exe', '.dll', '.bat', '.cmd', '.vbs', 
            '.ps1', '.jsp', '.asp', '.aspx'
        }
        
        if content_type in dangerous_types:
            return False
        
        _, ext = os.path.splitext(filename.lower())
        if ext in dangerous_extensions:
            return False
        
        return True
    
    @staticmethod
    def _parse_upload_timestamp(value: Any) -> Optional[datetime]:
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone().replace(tzinfo=None)
            return parsed
        except (TypeError, ValueError):
            return None

    @classmethod
    def _upload_metadata_is_recent(cls, info: Dict[str, Any], cutoff_date: datetime) -> bool:
        """Metadata records activity inside retention."""
        for field in ("last_accessed", "created_at", "uploaded_at"):
            parsed = cls._parse_upload_timestamp(info.get(field))
            if parsed is None:
                continue
            if parsed >= cutoff_date:
                return True
        return False

    @classmethod
    def _upload_index_keys_for_file(
        cls,
        upload_index: Dict[str, Any],
        upload_id: str,
        file_path: str,
    ) -> list[str]:
        """Coherent index rows for one physical upload; ambiguous state can't authorize cleanup."""
        target_path = os.path.normcase(os.path.realpath(file_path))
        matches: list[str] = []
        owners: set[str] = set()
        checksums: set[str] = set()
        for key, info in upload_index.items():
            if not isinstance(info, dict):
                continue
            stored_path = info.get("path")
            stored_real_path = (
                os.path.normcase(os.path.realpath(stored_path))
                if isinstance(stored_path, str) and stored_path
                else None
            )
            same_id = info.get("id") == upload_id
            same_path = stored_real_path == target_path
            if not same_id and not same_path:
                continue
            if not same_id or not same_path:
                logger.warning(
                    "Skipping ambiguous cleanup candidate %s: related row has id=%r path=%r",
                    file_path,
                    info.get("id"),
                    stored_path,
                )
                return []

            owner = info.get("owner")
            if not isinstance(owner, str) or not owner.strip():
                logger.warning(
                    "Skipping incomplete cleanup candidate %s: matching row has no owner",
                    file_path,
                )
                return []

            row_checksums = {
                str(info.get(field)).strip().lower()
                for field in ("hash", "checksum_sha256")
                if info.get(field) is not None and str(info.get(field)).strip()
            }
            if not row_checksums:
                logger.warning(
                    "Skipping incomplete cleanup candidate %s: matching row has no checksum",
                    file_path,
                )
                return []
            if len(row_checksums) != 1:
                logger.warning(
                    "Skipping ambiguous cleanup candidate %s: matching row has conflicting checksums",
                    file_path,
                )
                return []

            lifecycle_fields = ("uploaded_at", "created_at", "last_accessed")
            if any(
                cls._parse_upload_timestamp(info.get(field)) is None
                for field in lifecycle_fields
            ):
                logger.warning(
                    "Skipping incomplete cleanup candidate %s: matching row lacks lifecycle timestamps",
                    file_path,
                )
                return []

            matches.append(key)
            owners.add(owner)
            checksums.update(row_checksums)

        if len(owners) > 1 or len(checksums) > 1:
            logger.warning(
                "Skipping ambiguous cleanup candidate %s: matching rows disagree on owner or checksum",
                file_path,
            )
            return []
        return matches

    def cleanup_old_uploads(
        self,
        referenced_upload_ids: Optional[set[str]] = None,
        referenced_upload_hashes: Optional[set[str]] = None,
    ):
        """Remove expired uploads proven unreferenced. ``None`` = discovery incomplete: remove nothing."""
        if referenced_upload_ids is None or referenced_upload_hashes is None:
            logger.warning("Upload cleanup skipped: persisted reference snapshot unavailable")
            return 0

        try:
            cleanup_started_at = datetime.now()
            cutoff_date = cleanup_started_at - timedelta(days=self.cleanup_days)
            cleaned_count = 0

            referenced_ids = {str(value) for value in referenced_upload_ids}
            referenced_hashes = {str(value) for value in referenced_upload_hashes}
            uploads_db_path = os.path.join(self.upload_dir, "uploads.json")

            with self._index_lock:
                current_index = dict(self._load_upload_index(fail_on_error=True))

                for root, dirs, files in os.walk(self.upload_dir, followlinks=False):
                    is_junction = getattr(os.path, "isjunction", lambda _path: False)
                    dirs[:] = [
                        directory
                        for directory in dirs
                        if not os.path.islink(os.path.join(root, directory))
                        and not is_junction(os.path.join(root, directory))
                    ]
                    if root == self.upload_dir:
                        continue
                    if not self._inside_upload_dir(root):
                        dirs[:] = []
                        continue

                    path_parts = root.split(os.sep)
                    if len(path_parts) < 4:
                        continue
                    try:
                        dir_date = datetime(int(path_parts[-3]), int(path_parts[-2]), int(path_parts[-1]))
                    except (ValueError, IndexError):
                        continue
                    if dir_date >= cutoff_date:
                        continue

                    for file in files:
                        # Unknown (non-canonical) files fail closed, not swept.
                        if not self.validate_upload_id(file):
                            continue

                        file_path = os.path.join(root, file)
                        if not self._inside_upload_dir(file_path):
                            logger.warning(
                                "Skipping cleanup candidate outside upload directory: %s",
                                file_path,
                            )
                            continue
                        matching_keys = self._upload_index_keys_for_file(
                            current_index,
                            file,
                            file_path,
                        )
                        matching_rows = [
                            current_index[key]
                            for key in matching_keys
                            if isinstance(current_index.get(key), dict)
                        ]

                        if not matching_rows:
                            continue

                        is_referenced = file in referenced_ids or any(
                            str(info.get("id") or "") in referenced_ids
                            or str(info.get("hash") or "") in referenced_hashes
                            or str(info.get("checksum_sha256") or "") in referenced_hashes
                            for info in matching_rows
                        )
                        metadata_is_recent = any(
                            self._upload_metadata_is_recent(info, cutoff_date)
                            for info in matching_rows
                        )
                        if is_referenced or metadata_is_recent:
                            continue

                        reduced_index = {
                            key: value
                            for key, value in current_index.items()
                            if key not in matching_keys
                        }
                        if matching_keys:
                            try:
                                self._atomic_write_json(
                                    uploads_db_path,
                                    reduced_index,
                                    sync_backup=True,
                                )
                            except Exception as e:
                                try:
                                    self._atomic_write_json(
                                        uploads_db_path,
                                        current_index,
                                        sync_backup=True,
                                    )
                                except Exception:
                                    logger.exception(
                                        "Failed to restore upload indexes after reconciliation failed for %s",
                                        file_path,
                                    )
                                    raise UploadCleanupSafetyError(
                                        "upload index rollback failed before file removal"
                                    ) from e
                                logger.warning(
                                    "Failed to reconcile upload index before removing %s: %s",
                                    file_path,
                                    e,
                                )
                                continue

                        try:
                            os.remove(file_path)
                        except FileNotFoundError:
                            # Bytes already gone: keep reduced index, don't recreate stale row.
                            current_index = reduced_index
                            logger.info(
                                "Reconciled missing expired upload from index: %s",
                                file_path,
                            )
                            continue
                        except Exception as e:
                            if matching_keys:
                                try:
                                    self._atomic_write_json(
                                        uploads_db_path,
                                        current_index,
                                        sync_backup=True,
                                    )
                                except Exception:
                                    logger.exception(
                                        "Failed to restore upload index after removal failed for %s",
                                        file_path,
                                    )
                                    raise UploadCleanupSafetyError(
                                        "upload index rollback failed after file removal was refused"
                                    ) from e
                            logger.warning(f"Failed to remove {file_path}: {e}")
                            continue

                        current_index = reduced_index
                        cleaned_count += 1
                        logger.info(f"Cleaned up old unreferenced upload: {file_path}")

                    try:
                        if not os.listdir(root):
                            os.rmdir(root)
                            logger.info(f"Removed empty upload directory: {root}")
                    except Exception as e:
                        logger.warning(f"Failed to inspect/remove directory {root}: {e}")

            logger.info(f"Upload cleanup completed: {cleaned_count} files removed")
            return cleaned_count
        except Exception as e:
            logger.error(f"Upload cleanup failed: {e}")
            raise UploadCleanupSafetyError("upload cleanup safety checks failed") from e
    
    def validate_upload_id(self, upload_id: str) -> bool:
        """Upload ID matches expected pattern."""
        return is_valid_upload_id(upload_id)

    def _inside_upload_dir(self, path: str) -> bool:
        """Path inside upload directory."""
        return is_inside(self.upload_dir, path)

    def _path_allowed(self, path: str) -> bool:
        """Where upload bytes may live (UPLOAD_DIR or chat upload folder)."""
        if self._inside_upload_dir(path):
            return True
        try:
            from src.workspace.files import is_chat_upload_path
            return is_chat_upload_path(path)
        except Exception:
            return False

    def stored_path(self, upload_id: str) -> Optional[str]:
        """File holding upload's bytes, or None."""
        if not self.validate_upload_id(upload_id):
            return None
        info = self.get_upload_info(upload_id)
        if isinstance(info, dict) and info.get("workspace"):
            path = str(info.get("path") or "")
            if path and self._path_allowed(path) and os.path.isfile(path):
                return path
            again = self.reserve_upload(upload_id, owner=info.get("owner"))
            return str(again["path"]) if again and again.get("path") else None
        return self._find_upload_path(upload_id)

    def forget_chat_rows(self, session_id: str) -> int:
        """Chat deleted for good takes its attachments and rows. Returns rows dropped."""
        uploads_db_path = os.path.join(self.upload_dir, "uploads.json")
        with self._index_lock:
            try:
                current = dict(self._load_upload_index(fail_on_error=True))
            except Exception:
                return 0
            keep = {k: v for k, v in current.items()
                    if not (isinstance(v, dict) and isinstance(v.get("workspace"), dict)
                            and str(v["workspace"].get("session_id") or "") == str(session_id))}
            dropped = len(current) - len(keep)
            if dropped:
                self._atomic_write_json(uploads_db_path, keep, sync_backup=True)
        return dropped

    def index_stored_file(self, metadata: Dict[str, Any]) -> None:
        """Index a file already stored under upload_dir (owner:hash key). Raises on write failure."""
        owner, file_hash = metadata.get("owner"), metadata.get("hash")
        if not file_hash or not self._inside_upload_dir(str(metadata.get("path") or "")):
            raise ValueError("stored file must have a hash and live in the upload directory")
        uploads_db_path = os.path.join(self.upload_dir, "uploads.json")
        with self._index_lock:
            current = (dict(self._load_upload_index(fail_on_error=True))
                       if os.path.exists(uploads_db_path) else {})
            current[f"{owner}:{file_hash}" if owner else file_hash] = dict(metadata)
            self._atomic_write_json(uploads_db_path, current)

    def place_upload(self, upload_id: str, new_path: str, meta: Dict[str, Any]) -> bool:
        """Point ``upload_id`` rows at chat workspace copy, drop UPLOAD_DIR copy. False = no change."""
        if (not self.validate_upload_id(upload_id) or not self._path_allowed(new_path)
                or self._inside_upload_dir(new_path)):
            return False
        uploads_db_path = os.path.join(self.upload_dir, "uploads.json")
        with self._index_lock:
            try:
                current = dict(self._load_upload_index(fail_on_error=True))
            except Exception:
                return False
            keys = [k for k, v in current.items() if isinstance(v, dict) and v.get("id") == upload_id]
            if not keys or any(current[k].get("workspace") for k in keys):
                return False
            olds = {str(current[k].get("path") or "") for k in keys}
            if len(olds) != 1 or not self._inside_upload_dir(next(iter(olds))):
                return False
            old = next(iter(olds))
            updated = {k: v for k, v in current.items() if k not in keys}
            for k in keys:
                row = dict(current[k], path=new_path, workspace=dict(meta))
                new_key = (f"{row.get('owner')}:{row.get('hash')}:{upload_id}" if row.get("owner")
                           else f"{row.get('hash')}:{upload_id}")
                updated[new_key] = row
            try:
                self._atomic_write_json(uploads_db_path, updated, sync_backup=True)
            except Exception:
                logger.exception("Upload %s: index not rewritten; the workspace copy is dropped", upload_id)
                return False
            try:
                os.remove(old)
            except FileNotFoundError:
                pass
            except OSError:
                logger.warning("Upload %s: the waiting copy was not removed: %s", upload_id, old)
        return True

    def _atomic_write_json(
        self,
        path: str,
        data: dict,
        *,
        sync_backup: bool = False,
    ) -> None:
        """Atomic write: temp file + `os.replace`; ``sync_backup`` for destructive transitions."""
        directory = os.path.dirname(path) or "."

        def _replace_json(target: str) -> None:
            fd, tmp = tempfile.mkstemp(
                prefix=".uploads-",
                suffix=".tmp",
                dir=directory,
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, target)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise

        if sync_backup:
            _replace_json(path + ".bak")
        elif os.path.exists(path):
            try:
                shutil.copy2(path, path + ".bak")
            except OSError:
                pass

        _replace_json(path)
        if path.endswith("uploads.json"):
            self._index_cache = data
            self._index_signature = self._upload_index_signature(
                (path, path + ".bak")
            )

    @staticmethod
    def _upload_index_signature(
        paths: tuple[str, ...],
    ) -> Optional[UploadIndexSignature]:
        """File identity (size, inode, ns times) validating index cache."""
        signature: list[UploadIndexFileSignature] = []
        for candidate in paths:
            try:
                stat_result = os.stat(candidate)
            except FileNotFoundError:
                signature.append((candidate, None, None, None, None, None))
                continue
            except OSError:
                return None
            signature.append(
                (
                    candidate,
                    stat_result.st_dev,
                    stat_result.st_ino,
                    stat_result.st_size,
                    stat_result.st_mtime_ns,
                    stat_result.st_ctime_ns,
                )
            )
        return tuple(signature)

    def _load_upload_index(self, *, fail_on_error: bool = False) -> Dict[str, Any]:
        """Load upload index (identity-validated cache); ``fail_on_error`` raises on bad index."""
        uploads_db_path = os.path.join(self.upload_dir, "uploads.json")
        candidates = (uploads_db_path, uploads_db_path + ".bak")
        for _attempt in range(3):
            signature = self._upload_index_signature(candidates)
            if fail_on_error:
                # backup never authorizes deletion
                if not os.path.exists(uploads_db_path):
                    raise ValueError("live uploads database is missing")
                existing_candidates = [uploads_db_path]
            else:
                existing_candidates = [
                    path for path in candidates if os.path.exists(path)
                ]
            if not existing_candidates:
                self._index_cache = {}
                self._index_signature = signature
                return {}

            if (
                not fail_on_error
                and signature is not None
                and self._index_cache is not None
                and signature == self._index_signature
            ):
                return self._index_cache

            index_changed_during_read = False
            for candidate in existing_candidates:
                try:
                    with open(candidate, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    verified_signature = self._upload_index_signature(candidates)
                    if (
                        signature is not None
                        and verified_signature is not None
                        and verified_signature != signature
                    ):
                        index_changed_during_read = True
                        break
                    if isinstance(data, dict):
                        self._index_cache = data
                        self._index_signature = verified_signature
                        return data
                except Exception as e:
                    logger.warning(f"Failed to read uploads database ({candidate}): {e}")
                    verified_signature = self._upload_index_signature(candidates)
                    if (
                        signature is not None
                        and verified_signature is not None
                        and verified_signature != signature
                    ):
                        index_changed_during_read = True
                        break
                    continue
            if index_changed_during_read:
                continue
            break

        if fail_on_error:
            raise ValueError("live uploads database is unreadable")
        self._index_cache = {}
        self._index_signature = self._upload_index_signature(candidates)
        return {}

    def get_upload_info(self, upload_id: str) -> Optional[Dict[str, Any]]:
        """uploads.json row for upload ID, if any."""
        if not self.validate_upload_id(upload_id):
            return None
        for info in self._load_upload_index().values():
            if isinstance(info, dict) and info.get("id") == upload_id:
                return dict(info)
        return None

    def reserve_upload(
        self,
        upload_id: str,
        *,
        owner: Optional[str],
        auth_manager: Any = None,
        allow_admin: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Owner-check and reserve indexed upload under cleanup lock. ``None`` = don't commit reference."""
        if not self.validate_upload_id(upload_id):
            return None

        sign_in_off = auth_disabled()
        auth_configured = bool(auth_manager and getattr(auth_manager, "is_configured", False))
        if auth_configured and not owner and not sign_in_off:
            return None

        uploads_db_path = os.path.join(self.upload_dir, "uploads.json")
        with self._index_lock:
            try:
                current = dict(self._load_upload_index(fail_on_error=True))
            except Exception:
                logger.warning("Cannot reserve upload %s without a valid live index", upload_id)
                return None
            matching_keys = [
                key
                for key, info in current.items()
                if isinstance(info, dict) and info.get("id") == upload_id
            ]
            if not matching_keys:
                return None

            matching_rows = [dict(current[key]) for key in matching_keys]
            row_owners = {
                str(row.get("owner")) if row.get("owner") is not None else None
                for row in matching_rows
            }
            row_hashes = {
                str(row.get("hash") or row.get("checksum_sha256"))
                for row in matching_rows
                if row.get("hash") or row.get("checksum_sha256")
            }
            if len(row_owners) != 1 or len(row_hashes) > 1:
                logger.warning(
                    "Cannot reserve ambiguous upload index rows for %s",
                    upload_id,
                )
                return None

            is_admin = False
            if allow_admin and owner and auth_manager and hasattr(auth_manager, "is_admin"):
                try:
                    is_admin = bool(auth_manager.is_admin(owner))
                except Exception:
                    is_admin = False

            now = datetime.now()
            current_info = matching_rows[0]
            if owner and not is_admin and current_info.get("owner") != owner:
                return None
            if not owner and not sign_in_off and current_info.get("owner") not in (None, ""):
                return None

            existing_paths: set[str] = set()
            for row in matching_rows:
                stored_path = row.get("path")
                if not stored_path:
                    continue
                placed = bool(row.get("workspace"))
                if placed and not os.path.lexists(stored_path):
                    continue
                if not (self._path_allowed(stored_path) if placed else self._inside_upload_dir(stored_path)):
                    logger.warning(
                        "Cannot reserve upload %s with an out-of-root index path",
                        upload_id,
                    )
                    return None
                if os.path.isfile(stored_path):
                    if not placed and os.path.basename(stored_path) != upload_id:
                        return None
                    existing_paths.add(os.path.normcase(os.path.realpath(stored_path)))
            if len(existing_paths) > 1:
                logger.warning("Cannot reserve upload %s with multiple indexed paths", upload_id)
                return None
            path = next(iter(existing_paths), None) or self._find_upload_path(upload_id)
            if not path and current_info.get("workspace"):
                from src.workspace.files import refind_chat_upload
                path = refind_chat_upload(current_info)
            if not path or not os.path.isfile(path) or not self._path_allowed(path):
                return None

            last_accessed = self._parse_upload_timestamp(current_info.get("last_accessed"))
            path_changed = current_info.get("path") != path
            needs_write = (
                path_changed
                or last_accessed is None
                or last_accessed < now - timedelta(minutes=5)
            )
            if needs_write:
                accessed_at = iso_utc(now.astimezone())
                updated_index = dict(current)
                for key in matching_keys:
                    updated = dict(updated_index[key])
                    updated["path"] = path
                    updated["last_accessed"] = accessed_at
                    updated_index[key] = updated
                try:
                    self._atomic_write_json(
                        uploads_db_path,
                        updated_index,
                        sync_backup=True,
                    )
                except Exception:
                    try:
                        self._atomic_write_json(
                            uploads_db_path,
                            current,
                            sync_backup=True,
                        )
                    except Exception:
                        logger.exception(
                            "Failed to restore upload indexes after reservation failed for %s",
                            upload_id,
                        )
                    logger.exception("Failed to reserve upload %s against cleanup", upload_id)
                    return None
                current_info = dict(updated_index[matching_keys[0]])

            resolved = dict(current_info)
            resolved.setdefault("id", upload_id)
            resolved["path"] = path
            resolved.setdefault("name", os.path.basename(path))
            resolved.setdefault("original_name", resolved["name"])
            resolved.setdefault("mime", mimetypes.guess_type(path)[0] or "application/octet-stream")
            if resolved.get("hash") and not resolved.get("checksum_sha256"):
                resolved["checksum_sha256"] = resolved["hash"]
            if resolved.get("uploaded_at") and not resolved.get("created_at"):
                resolved["created_at"] = resolved["uploaded_at"]
            return resolved

    def _renamed_upload_index_key(self, key: str, info: Dict[str, Any], old_owner: str, new_owner: str) -> str:
        """Storage key after renaming owned row (from metadata; usernames may hold colons)."""
        file_hash = info.get("hash")
        if file_hash and info.get("workspace") and info.get("id"):
            return f"{new_owner}:{file_hash}:{info['id']}"
        if file_hash:
            return f"{new_owner}:{file_hash}"

        if isinstance(key, str) and ":" in key:
            parts = key.rsplit(":", 1)
            if len(parts) == 2:
                owner_part, rest = parts[0], parts[1]
                if owner_part.strip().lower() == old_owner.strip().lower():
                    return f"{new_owner}:{rest}"
        return key

    def _unique_upload_index_key(self, base_key: str, used_keys: set, reserved_keys: set, info: Dict[str, Any]) -> str:
        """Deterministic collision key; never overwrites existing row."""
        if base_key not in used_keys and base_key not in reserved_keys:
            return base_key

        upload_id = str(info.get("id") or "renamed").strip() or "renamed"
        candidate = f"{base_key}:{upload_id}"
        if candidate not in used_keys and candidate not in reserved_keys:
            return candidate

        index = 2
        while True:
            candidate = f"{base_key}:{upload_id}:{index}"
            if candidate not in used_keys and candidate not in reserved_keys:
                return candidate
            index += 1

    def rename_owner(self, old_owner: str, new_owner: str) -> int:
        """Rename upload ownership old_owner -> new_owner (key and ``owner`` together)."""
        old_owner_normalized = str(old_owner or "").strip().lower()
        new_owner = str(new_owner or "").strip()
        if not old_owner_normalized or not new_owner:
            return 0
        if old_owner_normalized == new_owner.lower():
            return 0

        uploads_db_path = os.path.join(self.upload_dir, "uploads.json")
        with self._index_lock:
            current = self._load_upload_index()
            if not current:
                return 0

            updated = {}
            renamed = 0
            original_keys = set(current.keys())

            for key, info in current.items():
                new_key = key
                new_info = info
                if isinstance(info, dict) and str(info.get("owner", "")).strip().lower() == old_owner_normalized:
                    new_info = dict(info)
                    new_info["owner"] = new_owner
                    base_key = self._renamed_upload_index_key(key, new_info, old_owner_normalized, new_owner)
                    new_key = self._unique_upload_index_key(
                        base_key,
                        set(updated.keys()),
                        original_keys - {key},
                        new_info,
                    )
                    if new_key != base_key:
                        logger.warning(
                            "Upload owner rename key collision for %s -> %s at %s; preserving row as %s",
                            old_owner_normalized,
                            new_owner,
                            base_key,
                            new_key,
                        )
                    renamed += 1
                updated[new_key] = new_info

            if renamed:
                self._atomic_write_json(uploads_db_path, updated)
            return renamed

    def purge_owner(self, owner: str) -> int:
        """Deleted user's uploads: index rows, then their files under upload_dir (thumbnail, OCR text and PDF field
        list with them). A file another row still names stays. Raises on an unreadable index. Returns rows dropped."""
        target = str(owner or "").strip().lower()
        uploads_db_path = os.path.join(self.upload_dir, "uploads.json")
        if not target:
            return 0
        with self._index_lock:
            if not os.path.exists(uploads_db_path):
                return 0
            current = dict(self._load_upload_index(fail_on_error=True))
            mine = {k: v for k, v in current.items()
                    if isinstance(v, dict) and str(v.get("owner") or "").strip().lower() == target}
            if not mine:
                return 0
            keep = {k: v for k, v in current.items() if k not in mine}
            kept_ids = {str(v.get("id")) for v in keep.values() if isinstance(v, dict)}
            self._atomic_write_json(uploads_db_path, keep, sync_backup=True)
            for upload_id in {str(v.get("id") or "") for v in mine.values()} - kept_ids:
                if self.validate_upload_id(upload_id):
                    self._remove_upload_files(upload_id, [str(v.get("path") or "") for v in mine.values()
                                                          if v.get("id") == upload_id])
        return len(mine)

    def _remove_upload_files(self, upload_id: str, paths: list[str]) -> None:
        """Delete one upload's bytes and derived files; only regular files named by its id inside upload_dir."""
        from src.documents.pdf_form_doc import field_schema_path
        files = [p for p in paths if os.path.basename(p) == upload_id and os.path.isfile(p)]
        files = files or [p for p in [self._find_upload_path(upload_id)] if p]
        files += [field_schema_path(p) for p in files]
        files += [os.path.join(self.upload_dir, ".thumbs", upload_id + ".jpg"),
                  os.path.join(self.upload_dir, ".vision", upload_id + ".txt")]
        for path in files:
            if os.path.islink(path) or not os.path.isfile(path) or not self._inside_upload_dir(path):
                continue
            try:
                os.remove(path)
            except OSError as e:
                logger.warning("Upload file of a deleted user not removed: %s (%s)", path, e)

    def _find_upload_path(self, upload_id: str) -> Optional[str]:
        """Find upload file by ID inside upload_dir."""
        if not self.validate_upload_id(upload_id):
            return None

        candidates: list[str] = []
        direct = os.path.join(self.upload_dir, upload_id)
        if os.path.isfile(direct) and self._inside_upload_dir(direct):
            candidates.append(os.path.realpath(direct))

        for root, dirs, files in os.walk(self.upload_dir, followlinks=False):
            is_junction = getattr(os.path, "isjunction", lambda _path: False)
            dirs[:] = [
                directory
                for directory in dirs
                if not os.path.islink(os.path.join(root, directory))
                and not is_junction(os.path.join(root, directory))
            ]
            if upload_id in files:
                path = os.path.join(root, upload_id)
                if os.path.isfile(path) and self._inside_upload_dir(path):
                    real_path = os.path.realpath(path)
                    if real_path not in candidates:
                        candidates.append(real_path)
                        if len(candidates) > 1:
                            logger.warning(
                                "Upload ID %s resolves to multiple physical files",
                                upload_id,
                            )
                            return None
        return candidates[0] if candidates else None

    def resolve_upload(
        self,
        upload_id: str,
        owner: Optional[str] = None,
        auth_manager: Any = None,
        allow_admin: bool = True,
    ) -> Optional[Dict[str, Any]]:
        """Resolve and reserve upload only if caller may read it."""
        return self.reserve_upload(
            upload_id,
            owner=owner,
            auth_manager=auth_manager,
            allow_admin=allow_admin,
        )
    
    def cleanup_rate_limits(self):
        """Drop stale upload_rate_log entries."""
        now = time.time()
        removed_ips = 0
        removed_timestamps = 0
        
        with self._upload_rate_lock:
            ips_to_delete = []
            for ip, timestamps in list(self.upload_rate_log.items()):
                new_ts = [t for t in timestamps if now - t < self.upload_rate_window]
                removed = len(timestamps) - len(new_ts)
                removed_timestamps += removed
                if new_ts:
                    self.upload_rate_log[ip] = new_ts
                else:
                    ips_to_delete.append(ip)
            
            for ip in ips_to_delete:
                del self.upload_rate_log[ip]
                removed_ips += 1
            
            if len(self.upload_rate_log) > self._upload_rate_max_entries:
                sorted_ips = sorted(
                    self.upload_rate_log.items(),
                    key=lambda item: max(item[1]) if item[1] else 0,
                    reverse=True
                )
                keep = dict(sorted_ips[:self._upload_rate_max_entries])
                dropped = len(self.upload_rate_log) - len(keep)
                self.upload_rate_log = keep
                logger.info(f"Rate-limit dict size exceeded. Dropped {dropped} oldest IP entries.")
        
        logger.info(f"Rate-limit cleanup: removed {removed_ips} IPs, {removed_timestamps} timestamps.")
    
    def get_upload_stats(self) -> Dict[str, Any]:
        """Upload stats."""
        try:
            total_files = 0
            total_size = 0
            file_types = {}
            
            files = self._load_upload_index()
            if files:
                total_files = len(files)
                for file_info in files.values():
                    total_size += file_info.get("size", 0)
                    mime = file_info.get("mime", "unknown")
                    file_types[mime] = file_types.get(mime, 0) + 1
            
            return {
                "total_files": total_files,
                "total_size": total_size,
                "total_size_mb": round(total_size / (1024 * 1024), 2),
                "file_types": file_types,
                "cleanup_days": self.cleanup_days
            }
        except Exception as e:
            logger.error(f"Failed to get upload stats: {e}")
            return {"error": str(e)}
    
    def save_upload(self, u: UploadFile, client_ip: str, owner: str = None,
                    trust: Optional[str] = None) -> dict:
        """Save upload: rate / size / type checks, dedupe, index row.

        ``trust="outside"`` written with row; failed write fails upload."""
        _trust_fail = ("Couldn't save the \"from outside sources\" mark for "
                       f"{u.filename or 'a file'}. Nothing was attached; try again.")
        now = time.time()
        with self._upload_rate_lock:
            if client_ip not in self.upload_rate_log:
                self.upload_rate_log[client_ip] = []
            
            self.upload_rate_log[client_ip] = [
                timestamp for timestamp in self.upload_rate_log[client_ip]
                if now - timestamp < self.upload_rate_window
            ]
            
            if len(self.upload_rate_log[client_ip]) >= self.upload_rate_limit:
                raise HTTPException(
                    status_code=429,
                    detail="Upload rate limit exceeded. Please try again later."
                )
            
            self.upload_rate_log[client_ip].append(now)
            self._upload_rate_counter += 1
        
        if self._upload_rate_counter % 100 == 0:
            self.cleanup_rate_limits()
        
        file_obj = u.file
        file_obj.seek(0, 2)
        file_size = file_obj.tell()
        file_obj.seek(0)
        
        if file_size == 0:
            raise HTTPException(400, "File is empty")
            
        if file_size > self.max_upload_size:
            raise HTTPException(
                status_code=400,
                detail=f"File size exceeds {format_byte_limit(self.max_upload_size)} limit"
            )
        
        original_filename = u.filename or f"upload_{int(time.time())}"
        safe_filename = secure_filename(original_filename)
        
        content_type = self.detect_content_type(file_obj, safe_filename)
        
        if not self.is_safe_file_type(content_type, safe_filename):
            raise HTTPException(
                status_code=400,
                detail=f"File type not allowed: {content_type}"
            )
        
        file_hash = self.calculate_file_hash(file_obj)
        
        uploads_db_path = os.path.join(self.upload_dir, "uploads.json")
        existing_file = None
        existing_key = None
        with self._index_lock:
            existing_files = self._load_upload_index()
            stale_keys = []
            for key, info in existing_files.items():
                if info.get("workspace"):
                    continue
                if info.get("hash") == file_hash and info.get("owner") == owner:
                    stored_path = info.get("path")
                    if stored_path and os.path.exists(stored_path) and self._inside_upload_dir(stored_path):
                        existing_key = key
                        existing_file = info
                        break
                    stale_keys.append(key)
            if stale_keys:
                for key in stale_keys:
                    existing_files.pop(key, None)
                try:
                    self._atomic_write_json(uploads_db_path, existing_files)
                    logger.info("Removed %d stale upload index entries for missing duplicates", len(stale_keys))
                except Exception as e:
                    logger.warning(f"Failed to remove stale upload index entries: {e}")
        if existing_file:
            logger.info(f"Duplicate file upload detected: {original_filename} -> {existing_file['id']}")

            existing_file["last_accessed"] = now_iso()
            with self._index_lock:
                try:
                    current = self._load_upload_index()
                    live_key = existing_key
                    if live_key not in current:
                        for k, v in current.items():
                            if (v.get("hash") == file_hash and v.get("owner") == owner
                                    and not v.get("workspace")):
                                live_key = k
                                existing_file = v
                                break
                    if live_key is None:
                        raise LookupError("upload entry vanished mid-dedupe")
                    existing_file["last_accessed"] = now_iso()
                    existing_file.setdefault("checksum_sha256", file_hash)
                    if existing_file.get("uploaded_at"):
                        existing_file.setdefault("created_at", existing_file["uploaded_at"])
                    if trust:
                        for k, v in current.items():
                            if isinstance(v, dict) and v.get("id") == existing_file.get("id") \
                                    and v.get("owner") == owner:
                                current[k] = {**v, "trust": trust}
                        existing_file = {**existing_file, "trust": trust}
                    current[live_key] = existing_file
                    self._atomic_write_json(uploads_db_path, current)
                except LookupError:
                    existing_file = None
                except Exception as e:
                    if trust:  # Fail closed
                        raise HTTPException(500, _trust_fail)
                    logger.warning(f"Failed to update uploads database: {e}")

            if existing_file:
                return {
                    "id": existing_file["id"],
                    "path": existing_file["path"],
                    "mime": existing_file["mime"],
                    "size": existing_file["size"],
                    "name": existing_file["original_name"],
                    "hash": file_hash,
                    "checksum_sha256": existing_file.get("checksum_sha256") or file_hash,
                    "uploaded_at": existing_file["uploaded_at"],
                    "created_at": existing_file.get("created_at") or existing_file["uploaded_at"],
                    "owner": existing_file.get("owner"),
                    "width": existing_file.get("width"),
                    "height": existing_file.get("height"),
                    "is_duplicate": True
                }
        
        file_id = _build_upload_id(safe_filename)
        
        upload_dir = self.get_upload_dir()
        file_path = os.path.join(upload_dir, file_id)
        
        try:
            with open(file_path, "wb") as f:
                while chunk := file_obj.read(8192):
                    f.write(chunk)
        except Exception as e:
            raise server_error("Failed to save file", e) from e
        
        created_at = now_iso()
        file_metadata = {
            "id": file_id,
            "path": file_path,
            "mime": content_type,
            "size": file_size,
            "name": safe_filename,
            "hash": file_hash,
            "checksum_sha256": file_hash,
            "original_name": original_filename,
            "uploaded_at": created_at,
            "created_at": created_at,
            "last_accessed": created_at,
            "client_ip": client_ip,
            "owner": owner,
        }
        if content_type.startswith("image/"):
            try:
                from src.gallery import image_worker
                _meta = image_worker.info(file_path)
                file_metadata["width"] = _meta["display_width"]
                file_metadata["height"] = _meta["display_height"]
            except Exception as e:
                logger.warning(f"Failed to read image dimensions for {file_id}: {e}")
        
        with self._index_lock:
            try:
                current = self._load_upload_index() if os.path.exists(uploads_db_path) else {}
                storage_key = f"{owner}:{file_hash}" if owner else file_hash
                if trust:
                    file_metadata["trust"] = trust
                current[storage_key] = file_metadata
                self._atomic_write_json(uploads_db_path, current)
            except Exception as e:
                if trust:  # Fail closed, no orphan bytes
                    try:
                        os.remove(file_path)
                    except OSError:
                        logger.warning("Orphan upload not removed: %s", file_path, exc_info=True)
                    raise HTTPException(500, _trust_fail)
                logger.warning(f"Failed to update uploads database: {e}")

        logger.info(f"File uploaded successfully: {original_filename} ({file_size} bytes)")
        return file_metadata
