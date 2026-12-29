"""Image parts of saved NInfer turns (``ninfer_wire``).

The engine reuses a multimodal prefix only when each image's bytes (SHA-256), part order and ``detail``
match (scheduling.md "Compatible prefixes", media.md: cache keyed by SHA-256 of the bytes). A saved turn keeps
each ``image_url`` data URL as a small ref part (digest, mime, other ``image_url`` keys); the bytes are
written once to ``NINFER_WIRE_MEDIA_DIR/<2>/<sha256>`` and the data URL is rebuilt on replay. Only canonical
base64 data URLs are stored, so the rebuilt URL is byte-identical to the one first sent."""
from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import os
import re
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from core import private_chats
from src.constants import NINFER_WIRE_IMAGE_REF, NINFER_WIRE_MEDIA_DIR

logger = logging.getLogger(__name__)

_DATA_URL = re.compile(r"^data:(image/[A-Za-z0-9.+-]+);base64,([A-Za-z0-9+/]*={0,2})$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_PLAIN_PARTS = ("text", "refusal")


def _split(url: Any) -> Optional[Tuple[str, bytes]]:
    """(mime, bytes) of a canonical base64 image data URL, else None."""
    match = _DATA_URL.match(url) if isinstance(url, str) else None
    if not match:
        return None
    try:
        raw = base64.b64decode(match.group(2), validate=True)
    except (binascii.Error, ValueError):
        return None
    if base64.b64encode(raw).decode("ascii") != match.group(2):
        return None
    return match.group(1), raw


def _url(mime: str, raw: bytes) -> str:
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def canonical_url(url: Any) -> Any:
    """Image data URL with standard base64 (no line breaks, padded); anything else unchanged."""
    if not isinstance(url, str) or not url.startswith("data:image/") or _split(url) is not None:
        return url
    head, sep, body = url.partition(",")
    if not sep or not head.endswith(";base64"):
        return url
    try:
        raw = base64.b64decode(re.sub(r"\s+", "", body), validate=False)
    except (binascii.Error, ValueError):
        return url
    return _url(head[len("data:"):-len(";base64")], raw)


def _path(digest: str) -> str:
    return os.path.join(NINFER_WIRE_MEDIA_DIR, digest[:2], digest)


def _save(digest: str, raw: bytes) -> bool:
    path = _path(digest)
    if os.path.exists(path):
        return True
    if private_chats.private_work():
        return False
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".part-")
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
        os.replace(tmp, path)
        return True
    except OSError:
        logger.warning("[ninfer-wire] image %s not stored", digest[:12], exc_info=True)
        return False


def _load(digest: str) -> Optional[bytes]:
    """Stored bytes when present and still matching their digest."""
    if not _DIGEST.match(str(digest or "")):
        return None
    try:
        with open(_path(digest), "rb") as fh:
            raw = fh.read()
    except OSError:
        return None
    return raw if hashlib.sha256(raw).hexdigest() == digest else None


def _pack_part(part: Any, store: bool) -> Optional[Dict[str, Any]]:
    if not isinstance(part, dict):
        return None
    kind = part.get("type")
    if kind in _PLAIN_PARTS:
        return dict(part)
    if kind != "image_url":
        return None
    image = part.get("image_url")
    split = _split(image.get("url")) if isinstance(image, dict) else None
    if split is None:
        return None
    mime, raw = split
    digest = hashlib.sha256(raw).hexdigest()
    if store and not _save(digest, raw):
        return None
    ref: Dict[str, Any] = {k: v for k, v in part.items() if k not in ("type", "image_url")}
    ref.update({"type": NINFER_WIRE_IMAGE_REF, "sha256": digest, "mime": mime})
    extra = {k: v for k, v in image.items() if k != "url"}
    if extra:
        ref["image_url"] = extra
    return ref


def pack(content: Any, *, store: bool = True) -> Any:
    """Wire form of message content: str as is; parts with images as refs (bytes stored when ``store``);
    None when a part can't be kept exactly."""
    if content is None or isinstance(content, str):
        return content
    if not isinstance(content, list):
        return None
    out: List[Dict[str, Any]] = []
    for part in content:
        packed = _pack_part(part, store)
        if packed is None:
            return None
        out.append(packed)
    return out


def _refs(content: Any):
    for part in content if isinstance(content, list) else ():
        if isinstance(part, dict) and part.get("type") == NINFER_WIRE_IMAGE_REF:
            yield part


def available(content: Any) -> bool:
    """Every image the content names is on disk."""
    return all(os.path.isfile(_path(str(r.get("sha256") or "x"))) for r in _refs(content))


def unpack(content: Any) -> Any:
    """Content as first sent (refs back to data URLs); None when an image is missing or altered."""
    if not isinstance(content, list):
        return content
    out: List[Dict[str, Any]] = []
    for part in content:
        if not isinstance(part, dict) or part.get("type") != NINFER_WIRE_IMAGE_REF:
            out.append(part)
            continue
        raw = _load(part.get("sha256"))
        mime = part.get("mime")
        if raw is None or not isinstance(mime, str):
            return None
        image = {"url": _url(mime, raw), **(part.get("image_url") or {})}
        rest = {k: v for k, v in part.items() if k not in ("type", "sha256", "mime", "image_url")}
        out.append({"type": "image_url", "image_url": image, **rest})
    return out


def same(content: Any, packed: Any) -> bool:
    """``content`` (as sent) is what ``packed`` stands for."""
    if isinstance(packed, str) or packed is None:
        return content == packed
    return isinstance(content, list) and pack(content, store=False) == packed


_REF_DIGEST = re.compile(r'"sha256"\s*:\s*"([0-9a-f]{64})"')


def _columns():
    from core.database import ChatHelperMessage, ChatMessage, ChatMessageArchive
    return (ChatMessage.meta_data, ChatMessageArchive.meta_data, ChatHelperMessage.data)


def helper_digests(db, helper_ids) -> set:
    """Image digests the saved messages of these helpers name."""
    from core.database import ChatHelperMessage
    out: set = set()
    for hid in helper_ids or ():
        rows = (db.query(ChatHelperMessage.data).filter(ChatHelperMessage.helper_id == hid)
                .filter(ChatHelperMessage.data.like(f"%{NINFER_WIRE_IMAGE_REF}%")))
        for (raw,) in rows.yield_per(200):
            out.update(_REF_DIGEST.findall(raw or ""))
    return out


def session_digests(db, session_id: str) -> set:
    """Image digests the chat's saved turns name (live and archived rows; read before delete)."""
    from core.database import ChatHelper, ChatMessage, ChatMessageArchive
    out = helper_digests(db, [r[0] for r in db.query(ChatHelper.id).filter(ChatHelper.session_id == session_id)])
    for table in (ChatMessage, ChatMessageArchive):
        rows = (db.query(table.meta_data).filter(table.session_id == session_id)
                .filter(table.meta_data.like(f"%{NINFER_WIRE_IMAGE_REF}%")))
        for (raw,) in rows.yield_per(200):
            out.update(_REF_DIGEST.findall(raw if isinstance(raw, str) else str(raw or "")))
    return out


def purge_unreferenced(candidates) -> int:
    """Delete the stored bytes of ``candidates`` no remaining saved turn names. Never raises."""
    left = {d for d in candidates or () if _DIGEST.match(str(d or ""))}
    if not left:
        return 0
    from core.database import SessionLocal
    try:
        with SessionLocal() as db:
            for column in _columns():
                rows = db.query(column).filter(column.like(f"%{NINFER_WIRE_IMAGE_REF}%"))
                for (raw,) in rows.yield_per(500):
                    text = raw if isinstance(raw, str) else str(raw or "")
                    left.difference_update([d for d in left if d in text])
                    if not left:
                        return 0
    except Exception:
        logger.debug("[ninfer-wire] image purge skipped", exc_info=True)
        return 0
    removed = 0
    for digest in left:
        try:
            os.unlink(_path(digest))
            removed += 1
        except FileNotFoundError:
            pass
        except OSError:
            logger.debug("[ninfer-wire] image %s not removed", digest[:12], exc_info=True)
    return removed
