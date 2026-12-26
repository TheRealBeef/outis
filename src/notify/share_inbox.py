"""PWA share-target inbox; acts only on user's pick."""
from __future__ import annotations

import hashlib
import json
import logging
import mimetypes
import re
import secrets
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.constants import (
    SHARE_ACCEPT_TYPES, SHARE_INBOX_DIR, SHARE_INBOX_FOLDER, SHARE_MAX_FILE_BYTES, SHARE_MAX_FILES,
    SHARE_MAX_TEXT_CHARS, SHARE_MAX_TOTAL_BYTES, SHARE_TTL_SECONDS,
)

from core.json_store import OwnerDirStore, register_owner_store, write_json

logger = logging.getLogger(__name__)

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_EXT_TYPES = {
    ".md": "text/markdown", ".markdown": "text/markdown", ".txt": "text/plain", ".csv": "text/csv",
    ".json": "application/json", ".epub": "application/epub+zip",
}


class ShareError(Exception):
    """Refused share (message safe to show)."""


class ShareTooLarge(ShareError):
    pass


class ShareEmpty(ShareError):
    pass


def _root() -> Path:
    return Path(SHARE_INBOX_DIR)


def _owner_key(owner: Optional[str]) -> str:
    return hashlib.sha256(("owner:" + (owner or "")).encode()).hexdigest()[:32]


_OWNER_DIRS = OwnerDirStore(_root, _owner_key)
register_owner_store("share_inbox", _OWNER_DIRS)


def _owner_dir(owner) -> Path:
    return Path(_OWNER_DIRS.path(owner))


def type_allowed(ctype: str, name: str = "") -> bool:
    ctype = (ctype or "").split(";")[0].strip().lower()
    if not ctype or ctype == "application/octet-stream":
        ctype = _guess_type(name)
    for allowed in SHARE_ACCEPT_TYPES:
        if allowed.endswith("/*"):
            if ctype.startswith(allowed[:-1]):
                return True
        elif ctype == allowed:
            return True
    return False


def _guess_type(name: str) -> str:
    ext = Path(name or "").suffix.lower()
    return _EXT_TYPES.get(ext) or (mimetypes.guess_type(name or "")[0] or "")


def _safe_name(name: str, idx: int, ctype: str) -> str:
    base = Path(str(name or "")).name
    from core.text_keys import safe_name
    base = safe_name(base, "", allowed=r"\w.\- ()", max_len=120)
    if not base:
        ext = mimetypes.guess_extension((ctype or "").split(";")[0].strip()) or ""
        base = f"shared-{idx + 1}{ext}"
    return base


def _clean_text(value: Any, limit: int) -> str:
    text = str(value or "").replace("\x00", "")
    return text[:limit]


def _clean_url(value: str) -> str:
    url = (value or "").strip()
    if not url:
        return ""
    if not re.match(r"^https?://\S+$", url, re.I) or len(url) > 4000:
        return ""
    return url


def _expired(meta: Dict[str, Any]) -> bool:
    return time.time() - float(meta.get("created") or 0) > SHARE_TTL_SECONDS


def _read_meta(share_dir: Path) -> Optional[Dict[str, Any]]:
    try:
        return json.loads((share_dir / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def sweep() -> int:
    """Returns count."""
    root = _root()
    if not root.is_dir():
        return 0
    dropped = 0
    for owner_dir in root.iterdir():
        if not owner_dir.is_dir():
            continue
        for share_dir in owner_dir.iterdir():
            if not share_dir.is_dir():
                continue
            meta = _read_meta(share_dir)
            if meta is None or _expired(meta):
                shutil.rmtree(share_dir, ignore_errors=True)
                dropped += 1
    return dropped


def accept(owner, *, title: str = "", text: str = "", url: str = "",
           files: Optional[List[Tuple[str, str, bytes]]] = None) -> str:
    """Store share; returns id. ``files`` = [(name, type, data)]; raises ShareTooLarge."""
    sweep()
    files = list(files or [])
    title = _clean_text(title, 300).strip()
    text = _clean_text(text, SHARE_MAX_TEXT_CHARS).strip()
    url = _clean_url(url)
    if not url and re.match(r"^https?://\S+$", text, re.I):
        url, text = _clean_url(text), ""
    kept, skipped, total = [], [], len(text.encode()) + len(title.encode())
    for idx, (name, ctype, data) in enumerate(files):
        if not data:
            continue
        ctype = (ctype or "").split(";")[0].strip().lower()
        if not ctype or ctype == "application/octet-stream":
            ctype = _guess_type(name) or ctype
        if not type_allowed(ctype, name):
            skipped.append(_safe_name(name, idx, ctype))
            continue
        if len(data) > SHARE_MAX_FILE_BYTES:
            raise ShareTooLarge(f"A shared file is over {SHARE_MAX_FILE_BYTES // 1_000_000} MB")
        total += len(data)
        kept.append((name, ctype, data))
    if len(kept) > SHARE_MAX_FILES:
        raise ShareTooLarge(f"At most {SHARE_MAX_FILES} files can be shared at once")
    if total > SHARE_MAX_TOTAL_BYTES:
        raise ShareTooLarge("The shared files are too large")
    if not (title or text or url or kept):
        raise ShareEmpty("Nothing was shared")

    share_id = secrets.token_urlsafe(18)
    share_dir = _owner_dir(owner) / share_id
    share_dir.mkdir(parents=True, exist_ok=True)
    stored, used = [], set()
    for idx, (name, ctype, data) in enumerate(kept):
        safe = _safe_name(name, idx, ctype)
        stem, ext = Path(safe).stem, Path(safe).suffix
        n = 2
        while safe.lower() in used:
            safe = f"{stem} {n}{ext}"
            n += 1
        used.add(safe.lower())
        blob = f"f{idx}.bin"
        (share_dir / blob).write_bytes(data)
        stored.append({"name": safe, "type": ctype, "size": len(data), "blob": blob})
    meta = {"id": share_id, "title": title, "text": text, "url": url, "files": stored,
            "skipped": skipped, "created": time.time()}
    write_json(share_dir / "meta.json", meta, backup=False)
    return share_id


def _share_dir(owner, share_id: str) -> Optional[Path]:
    if not share_id or not _ID_RE.match(share_id):
        return None
    share_dir = _owner_dir(owner) / share_id
    meta = _read_meta(share_dir)
    if meta is None:
        return None
    if _expired(meta):
        shutil.rmtree(share_dir, ignore_errors=True)
        return None
    return share_dir


def get(owner, share_id: str) -> Optional[Dict[str, Any]]:
    """Share as app sees it (no blob names), or None."""
    share_dir = _share_dir(owner, share_id)
    if share_dir is None:
        return None
    meta = _read_meta(share_dir) or {}
    return {
        "id": share_id, "title": meta.get("title", ""), "text": meta.get("text", ""),
        "url": meta.get("url", ""), "skipped": meta.get("skipped", []),
        "files": [{"index": i, "name": f["name"], "type": f["type"], "size": f["size"]}
                  for i, f in enumerate(meta.get("files", []))],
        "expires_at": float(meta.get("created") or 0) + SHARE_TTL_SECONDS,
    }


def file_for(owner, share_id: str, index: int) -> Optional[Tuple[Path, str, str]]:
    share_dir = _share_dir(owner, share_id)
    if share_dir is None:
        return None
    files = (_read_meta(share_dir) or {}).get("files", [])
    if not (0 <= index < len(files)):
        return None
    f = files[index]
    return share_dir / f["blob"], f["name"], f["type"]


def discard(owner, share_id: str) -> bool:
    share_dir = _share_dir(owner, share_id)
    if share_dir is None:
        return False
    shutil.rmtree(share_dir, ignore_errors=True)
    return True


def _page_title(meta: Dict[str, Any], owner: Any = None) -> str:
    if meta.get("title"):
        return meta["title"]
    first = next((ln.strip() for ln in (meta.get("text") or "").splitlines() if ln.strip()), "")
    if first:
        return first[:80]
    if meta.get("url"):
        host = re.sub(r"^https?://", "", meta["url"], flags=re.I).split("/")[0]
        return host or "Shared link"
    from src.vault.store import name_date
    return "Shared " + name_date(owner)


def save_to_notebook(owner, share_id: str) -> Dict[str, Any]:
    """Write share as vault Inbox page, drop share."""
    from src.vault import editor as vault_editor
    from src.vault import store as vs

    share_dir = _share_dir(owner, share_id)
    if share_dir is None:
        raise ShareError("This share has expired")
    meta = _read_meta(share_dir) or {}
    root = vs.owner_root(owner, create=True)
    att_dir = vs.confine(root, vs.media_folder())
    att_dir.mkdir(parents=True, exist_ok=True)
    lines: List[str] = []
    if meta.get("text"):
        lines += [meta["text"], ""]
    if meta.get("url"):
        lines += [f"Source: <{meta['url']}>", ""]
    for f in meta.get("files", []):
        orig = Path(f["name"])
        stem = vs.safe_filename(orig.stem) or "shared"
        dest = vs._unique(att_dir / f"{stem}{orig.suffix.lower()}")
        shutil.copyfile(share_dir / f["blob"], dest)
        name = dest.name
        lines.append(f"![[{name}]]" if f["type"].startswith("image/") else f"[[{name}]]")
    from core.timefmt import now_iso
    props = {"source": "share", "created": now_iso()}
    if meta.get("url"):
        props["source_url"] = meta["url"]
    # Shared text untrusted (system write).
    from src.vault import history as vault_history
    with vault_history.actor("system", reason="share"):
        page = vault_editor.create_page(owner, SHARE_INBOX_FOLDER, _page_title(meta, owner),
                                        "\n".join(lines).strip() + "\n", props)
    shutil.rmtree(share_dir, ignore_errors=True)
    return page
