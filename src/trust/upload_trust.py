"""Chat attachment trust (upload provenance)."""
from __future__ import annotations

import hashlib
import logging
import os
import stat
from typing import Any, Dict, Iterable, List, Optional, Tuple
from core.jsonutil import loads_or
from core.lru import LRU

logger = logging.getLogger(__name__)

SETTING = "chat_uploads_trusted"
FIELD = "trust"
SHA_FIELD = "trust_sha"
OUTSIDE = "outside"
OWN = "own"
STORE = "upload"

_SHA_CACHE = LRU(512)
_HANDLERS: Dict[str, Any] = {}


def uploads_trusted_setting() -> bool:
    """"My uploads are trusted" setting; off on error."""
    try:
        from src.settings.store import get_setting
        return bool(get_setting(SETTING, True))
    except Exception:
        return False


def _handler():
    from src.tools.utils import get_upload_handler
    handler = get_upload_handler()
    if handler is not None:
        return handler
    from src.constants import UPLOAD_DIR
    key = os.path.realpath(UPLOAD_DIR)
    if key not in _HANDLERS:
        from src.documents.uploads import UploadHandler
        _HANDLERS[key] = UploadHandler(os.path.dirname(key), key)
    return _HANDLERS[key]


def _index() -> Dict[str, Any]:
    try:
        data = _handler()._load_upload_index()
    except Exception:
        logger.debug("upload index not read", exc_info=True)
        return {}
    return data if isinstance(data, dict) else {}


def _owner(value: Any) -> str:
    return str(value or "")


def state(row: Dict[str, Any]) -> Optional[str]:
    value = str((row or {}).get(FIELD) or "").strip().lower()
    return value if value in (OUTSIDE, OWN) else None


def _sha_file(path: str) -> Optional[str]:
    try:
        st = os.stat(path, follow_symlinks=False)
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    key = (path, st.st_size, st.st_mtime_ns)
    hit = _SHA_CACHE.get(key)
    if hit:
        return hit
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
    except OSError:
        return None
    digest = h.hexdigest()
    return _SHA_CACHE.put(key, digest)


def _path(row: Dict[str, Any]) -> Optional[str]:
    raw = str((row or {}).get("path") or "")
    if not raw or os.path.islink(raw):
        return None
    return os.path.realpath(raw)


def unchanged(row: Dict[str, Any]) -> bool:
    """Bytes the decision covers."""
    path = _path(row)
    want = str(row.get(SHA_FIELD) or row.get("checksum_sha256") or row.get("hash") or "")
    return bool(path and want) and _sha_file(path) == want


def row_trusted(row: Dict[str, Any], owner: Any) -> bool:
    """``row`` is ``owner``'s own, unchanged data."""
    if not isinstance(row, dict) or _owner(row.get("owner")) != _owner(owner):
        return False
    st = state(row)
    if st == OUTSIDE or (st != OWN and not uploads_trusted_setting()):
        return False
    return unchanged(row)


def _rows_for_path(path: str) -> List[Dict[str, Any]]:
    want = os.path.realpath(str(path or ""))
    return [r for r in _index().values()
            if isinstance(r, dict) and r.get("path") and os.path.realpath(str(r["path"])) == want]


def is_own_chat_upload(owner: Any, path: Any) -> bool:
    try:
        root = os.path.realpath(_handler().upload_dir)
        real = os.path.realpath(str(path or ""))
        from src.workspace.files import is_chat_upload_path
        from core.path_confinement import is_under
        if not is_under(root, real, allow_root=False) and not is_chat_upload_path(real):
            return False
        rows = _rows_for_path(real)
        return bool(rows) and all(row_trusted(r, owner) for r in rows)
    except Exception:
        logger.debug("own chat upload check failed", exc_info=True)
        return False


def ref_marked_outside(owner: Any, ref: Any) -> bool:
    """``owner``'s upload ``ref`` marked outside. Never raises."""
    text = str(ref or "").strip()
    if not text:
        return False
    try:
        real = os.path.realpath(text) if os.sep in text else None
        for row in _index().values():
            if not isinstance(row, dict) or _owner(row.get("owner")) != _owner(owner):
                continue
            path = str(row.get("path") or "")
            if (str(row.get("id") or "") == text or (path and os.path.basename(path) == text)
                    or (real and path and os.path.realpath(path) == real)):
                if state(row) == OUTSIDE:
                    return True
    except Exception:
        logger.debug("upload outside mark not read", exc_info=True)
    return False


def uploads_all_own(owner: Any, uploads: Iterable[Dict[str, Any]]) -> bool:
    """Every manifest upload is ``owner``'s own data."""
    items = [u for u in uploads or () if isinstance(u, dict)]
    if not items:
        return False
    try:
        index = _index()
        for item in items:
            uid = str(item.get("id") or "")
            rows = [r for r in index.values() if isinstance(r, dict) and r.get("id") == uid]
            if not rows or not all(row_trusted(r, owner) for r in rows):
                return False
        return True
    except Exception:
        logger.debug("upload manifest trust check failed", exc_info=True)
        return False


def _set(upload_id: str, owner: Any, value: Optional[str], *, sha: Optional[str] = None,
         keep_sha: bool = False, handler: Any = None) -> Tuple[Optional[str], Dict[str, Any]]:
    """Set trust on ``owner``'s rows; returns (old value, row). KeyError when none."""
    handler = handler or _handler()
    db_path = os.path.join(handler.upload_dir, "uploads.json")
    with handler._index_lock:
        current = dict(handler._load_upload_index(fail_on_error=True))
        keys = [k for k, r in current.items() if isinstance(r, dict) and r.get("id") == upload_id
                and _owner(r.get("owner")) == _owner(owner)]
        if not keys:
            raise KeyError(upload_id)
        old = state(current[keys[0]])
        for k in keys:
            row = dict(current[k])
            if value is None:
                row.pop(FIELD, None)
            else:
                row[FIELD] = value
            if not keep_sha:
                if sha:
                    row[SHA_FIELD] = sha
                else:
                    row.pop(SHA_FIELD, None)
            current[k] = row
        handler._atomic_write_json(db_path, current)
        return old, dict(current[keys[0]])


def upload_state(upload_id: str, owner: Any, handler: Any = None) -> Optional[str]:
    """Stored mark of ``owner``'s upload, or None. Never raises."""
    try:
        index = (handler or _handler())._load_upload_index()
        states = [state(r) for r in (index if isinstance(index, dict) else {}).values() if isinstance(r, dict)
                  and str(r.get("id") or "") == str(upload_id) and _owner(r.get("owner")) == _owner(owner)]
    except Exception:
        return None
    return OUTSIDE if OUTSIDE in states else next((s for s in states if s), None)


def outside_by_hash(owner: Any, digest: Any) -> bool:
    """An upload of ``owner`` with these bytes (sha256) is marked outside (copies keep the mark)."""
    want = str(digest or "").strip().lower()
    if not want:
        return False
    return any(isinstance(r, dict) and _owner(r.get("owner")) == _owner(owner) and state(r) == OUTSIDE
               and want in {str(r.get(k) or "").lower() for k in (SHA_FIELD, "checksum_sha256", "hash")}
               for r in _index().values())


def mark_outside_at_upload(upload_id: str, owner: Any, handler: Any = None) -> bool:
    """Mark existing upload outside (stricter wins). False if unsaved."""
    for attempt in (1, 2):
        try:
            _set(upload_id, owner, OUTSIDE, keep_sha=True, handler=handler)
            return True
        except Exception:
            logger.warning("upload %s: outside mark not saved (try %d)", upload_id, attempt, exc_info=True)
    return False


CAPTION_SOURCE = "caption_source"
CAPTION_FP = "caption_fp"


def _caption_fp(text: Any) -> str:
    from src.gallery.trust import fingerprint
    return fingerprint(str(text or "").strip())


def set_caption_source(upload_id: str, text: Any, source: str, handler: Any = None) -> bool:
    """Record caption writer. False if unsaved."""
    handler = handler or _handler()
    try:
        with handler._index_lock:
            current = dict(handler._load_upload_index(fail_on_error=True))
            keys = [k for k, r in current.items() if isinstance(r, dict) and r.get("id") == upload_id]
            if not keys:
                return False
            for k in keys:
                current[k] = {**current[k], CAPTION_SOURCE: source, CAPTION_FP: _caption_fp(text)}
            handler._atomic_write_json(os.path.join(handler.upload_dir, "uploads.json"), current)
        return True
    except Exception:
        logger.warning("upload %s: caption source not saved", upload_id, exc_info=True)
        return False


def caption_source(row: Optional[Dict[str, Any]], text: Any) -> Optional[str]:
    """Who wrote ``text``, or None if unrecorded."""
    row = row or {}
    if row.get(CAPTION_SOURCE) and row.get(CAPTION_FP) == _caption_fp(text):
        return str(row[CAPTION_SOURCE])
    return None


def _fp(row: Dict[str, Any]) -> str:
    path = _path(row)
    try:
        st = os.stat(path, follow_symlinks=False) if path else None
    except OSError:
        st = None
    return f"{st.st_size}:{st.st_mtime_ns}:{state(row) or '-'}" if st else ""


def _title(row: Dict[str, Any]) -> str:
    return str(row.get("original_name") or row.get("name") or row.get("id") or "upload")


def _why(row: Dict[str, Any]) -> Tuple[str, str]:
    if state(row) == OUTSIDE:
        return "upload from outside sources", "Attached in chat, marked as from outside sources."
    if not unchanged(row):
        return "upload changed", "Attached in chat; the file changed since it was uploaded or marked."
    return "chat upload", "Attached in chat while \"My uploads are trusted\" is off."


def _owner_rows(owner: Any) -> List[Dict[str, Any]]:
    seen: Dict[str, Dict[str, Any]] = {}
    for r in _index().values():
        if isinstance(r, dict) and r.get("id") and _owner(r.get("owner")) == _owner(owner) and _path(r) \
                and os.path.isfile(_path(r)):
            seen.setdefault(str(r["id"]), r)
    return list(seen.values())


def trust_items(owner: Any) -> List[Dict[str, Any]]:
    from src.trust import review as trust_review
    out = []
    for row in _owner_rows(owner):
        if row_trusted(row, owner):
            continue
        source, prov = _why(row)
        out.append(trust_review._item(STORE, row["id"], _title(row), source, prov,
                                      row.get("uploaded_at") or row.get("created_at"), _fp(row),
                                      mime=row.get("mime") or ""))
    return out


def own_uploads(owner: Any) -> List[Dict[str, Any]]:
    """Owner's newest trusted chat uploads."""
    from src.constants import TRUST_OWN_UPLOADS_SHOWN
    rows = sorted(_owner_rows(owner), key=lambda r: str(r.get("uploaded_at") or ""), reverse=True)
    out = []
    for row in rows:
        if len(out) >= TRUST_OWN_UPLOADS_SHOWN:
            break
        if row_trusted(row, owner):
            out.append({"store": STORE, "id": str(row["id"]), "title": _title(row), "mime": row.get("mime") or "",
                        "size": row.get("size"), "at": row.get("uploaded_at"), "fp": _fp(row),
                        "marked": state(row) == OWN})
    return out


def _find(owner: Any, upload_id: str) -> Dict[str, Any]:
    from src.trust.review import TrustError
    for row in _owner_rows(owner):
        if str(row.get("id")) == upload_id:
            return row
    raise TrustError(404, "No such chat upload")


def _text(row: Dict[str, Any], owner: Any) -> str:
    path = _path(row)
    if not path:
        return ""
    try:
        from pathlib import Path
        from src.workspace import files as workspace_files
        return (workspace_files._file_text(Path(path), owner) or "")[:200_000]
    except Exception:
        logger.debug("upload text not read", exc_info=True)
        return ""


def trust_detail(owner: Any, upload_id: str) -> Tuple[Dict[str, Any], str]:
    from src.trust import review as trust_review
    row = _find(owner, upload_id)
    trusted = row_trusted(row, owner)
    source, prov = ("own upload", "Attached in chat; your own data.") if trusted else _why(row)
    item = trust_review._item(STORE, upload_id, _title(row), source, prov,
                              row.get("uploaded_at") or row.get("created_at"), _fp(row),
                              trusted=trusted, mime=row.get("mime") or "")
    return item, _text(row, owner)


def _check_fp(owner: Any, upload_id: str, fp: str) -> Dict[str, Any]:
    from src.trust.review import TrustError
    row = _find(owner, upload_id)
    if fp and fp != _fp(row):
        raise TrustError(409, "The file changed since you looked. Look at it again first.")
    return row


def trust_mark(owner: Any, upload_id: str, fp: str) -> Dict[str, Any]:
    from src.trust import review as trust_review
    from src.trust.review import TrustError
    row = _check_fp(owner, upload_id, fp)
    if row_trusted(row, owner):
        raise TrustError(400, "This upload is already trusted.")
    sha = _sha_file(_path(row) or "")
    if not sha:
        raise TrustError(409, "The file can't be checked (missing or unreadable).")
    old, row = _set(upload_id, owner, OWN, sha=sha)
    return trust_review._record_mark(owner, STORE, upload_id, _title(row), fp,
                                     prev={FIELD: old, SHA_FIELD: None})


def mark_untrusted(owner: Any, upload_id: str, fp: str = "") -> Dict[str, Any]:
    """Mark untrusted; Undo restores."""
    from src.trust import review as trust_review
    from src.trust.review import TrustError
    row = _check_fp(owner, upload_id, fp)
    if not row_trusted(row, owner):
        raise TrustError(400, "This upload is already untrusted.")
    old_sha = row.get(SHA_FIELD)
    old, row = _set(upload_id, owner, OUTSIDE, keep_sha=True)
    return trust_review._record_mark(owner, STORE, upload_id, _title(row), fp, action="untrusted",
                                     prev={FIELD: old, SHA_FIELD: old_sha})


def trust_undo(owner: Any, mark: Any) -> None:
    import json
    from src.trust.review import TrustError
    prev = loads_or(mark.prev, {}) or {}
    value = prev.get(FIELD)
    try:
        _set(str(mark.item_id), owner, value if value in (OUTSIDE, OWN) else None,
             sha=prev.get(SHA_FIELD) or None)
    except KeyError:
        raise TrustError(404, "The upload is gone.")
