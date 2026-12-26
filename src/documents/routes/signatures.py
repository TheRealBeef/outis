"""Saved signature CRUD. Base64 PNG stamps, embeddable inline."""

from core.off_loop import off_loop
import base64
import logging
import re
import secrets
import time
import uuid
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from core.error_shape import server_error
from pydantic import BaseModel

from core.database import SessionLocal, Signature
from core.deps import get_current_user
from core.request_body import json_object

logger = logging.getLogger(__name__)


_DATA_URL_RE = re.compile(r"^data:image/png;base64,(?P<data>.+)$", re.IGNORECASE | re.DOTALL)
_ANY_IMAGE_DATA_URL_RE = re.compile(r"^data:image/[^;]+;base64,", re.IGNORECASE)
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_MAX_SIGNATURE_BYTES = 2 * 1024 * 1024
_MAX_SIGNATURE_B64 = ((_MAX_SIGNATURE_BYTES + 2) // 3) * 4
_MAX_SIGNATURE_DIMENSION = 4096


def _normalize_signature_png(raw: str) -> str:
    raw = (raw or "").strip()
    m = _DATA_URL_RE.match(raw)
    if m:
        b64 = m.group("data")
    elif _ANY_IMAGE_DATA_URL_RE.match(raw):
        raise HTTPException(400, "Signature data must be a PNG image")
    else:
        b64 = raw
    if len(b64) > _MAX_SIGNATURE_B64:
        raise HTTPException(400, "Signature PNG is too large")
    try:
        payload = base64.b64decode(b64, validate=True)
    except Exception:
        raise HTTPException(400, "Signature data must be base64-encoded PNG bytes")
    if not payload:
        raise HTTPException(400, "Signature PNG is empty")
    if len(payload) > _MAX_SIGNATURE_BYTES:
        raise HTTPException(400, "Signature PNG is too large")
    if not payload.startswith(_PNG_MAGIC):
        raise HTTPException(400, "Signature data must be a PNG image")
    return base64.b64encode(payload).decode("ascii")


def _signature_dimension(value: Optional[int]) -> Optional[int]:
    if value is None:
        return None
    if not isinstance(value, int) or value < 1 or value > _MAX_SIGNATURE_DIMENSION:
        raise HTTPException(400, "Signature dimensions are invalid")
    return value


class SignatureCreate(BaseModel):
    name: Optional[str] = None
    data: str
    width: Optional[int] = None
    height: Optional[int] = None
    svg: Optional[str] = None


# Deleted signature held in memory (never disk: stored encrypted only) under random token for Undo, same id.
_UNDO_SECONDS = 600
_HELD_MAX = 50
_HELD: Dict[str, Any] = {}


def _hold(row: Dict[str, Any]) -> str:
    now = time.time()
    for k in [k for k, (exp, _r) in _HELD.items() if exp <= now]:
        _HELD.pop(k, None)
    while len(_HELD) >= _HELD_MAX:
        _HELD.pop(min(_HELD, key=lambda k: _HELD[k][0]), None)
    token = secrets.token_urlsafe(18)
    _HELD[token] = (now + _UNDO_SECONDS, row)
    return token


def _take(token: str, sig_id: str, user: Optional[str]) -> Optional[Dict[str, Any]]:
    item = _HELD.get(token) if token else None
    if not item or item[0] <= time.time():
        _HELD.pop(token, None)
        return None
    row = item[1]
    if row["id"] != sig_id or (user and row["owner"] != user):
        return None
    _HELD.pop(token, None)
    return row


def _to_dict(s: Signature) -> Dict[str, Any]:
    return {
        "id": s.id,
        "name": s.name,
        "data_url": f"data:image/png;base64,{s.data_png}",
        "width": s.width,
        "height": s.height,
        "created_at": (s.created_at.isoformat() + "Z") if s.created_at else None,
    }


def setup_signature_routes() -> APIRouter:
    router = APIRouter(tags=["signatures"])

    @router.get("/api/signatures")
    @off_loop
    async def list_signatures(request: Request) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            q = db.query(Signature)
            if user is not None:
                # SECURITY: strict owner match; null-owner rows not shared
                q = q.filter(Signature.owner == user)
            sigs = q.order_by(Signature.created_at.desc()).all()
            return {"signatures": [_to_dict(s) for s in sigs]}

    @router.post("/api/signatures")
    @off_loop
    async def create_signature(request: Request, req: SignatureCreate) -> Dict[str, Any]:
        user = get_current_user(request)
        b64 = _normalize_signature_png(req.data)
        width = _signature_dimension(req.width)
        height = _signature_dimension(req.height)

        sig = Signature(
            id=str(uuid.uuid4()),
            owner=user,
            name=(req.name or "Signature").strip() or "Signature",
            data_png=b64,
            width=width,
            height=height,
            svg=None,
        )
        with SessionLocal() as db:
            try:
                db.add(sig)
                db.commit()
                db.refresh(sig)
                return _to_dict(sig)
            except Exception as e:
                db.rollback()
                logger.error(f"Failed to save signature: {e}")
                raise server_error("Failed to save signature", e) from e

    @router.delete("/api/signatures/{sig_id}")
    @off_loop
    async def delete_signature(sig_id: str, request: Request) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            try:
                sig = db.query(Signature).filter(Signature.id == sig_id).first()
                if not sig:
                    raise HTTPException(404, "Signature not found")
                if user and sig.owner != user:
                    raise HTTPException(403, "Not your signature")
                held = {"id": sig.id, "owner": sig.owner, "name": sig.name, "data_png": sig.data_png,
                        "width": sig.width, "height": sig.height, "svg": sig.svg,
                        "created_at": sig.created_at, "updated_at": getattr(sig, "updated_at", None)}
                db.delete(sig)
                db.commit()
                return {"deleted": sig_id, "undo": _hold(held)}
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                raise server_error("Failed to delete signature", e) from e

    @router.post("/api/signatures/{sig_id}/restore")
    async def restore_signature(sig_id: str, request: Request) -> Dict[str, Any]:
        """Undo delete, same id. Body ``{"undo": token}``."""
        user = get_current_user(request)
        body = await json_object(request, required=False)
        token = str((body or {}).get("undo") or "")
        held = _take(token, sig_id, user)
        if held is None:
            raise HTTPException(410, "Too late to undo; the signature is gone.")
        with SessionLocal() as db:
            try:
                if db.query(Signature).filter(Signature.id == sig_id).first() is None:
                    db.add(Signature(**{k: v for k, v in held.items() if v is not None}))
                    db.commit()
                sig = db.query(Signature).filter(Signature.id == sig_id).first()
                return _to_dict(sig)
            except Exception as e:
                db.rollback()
                _HELD[token] = (time.time() + _UNDO_SECONDS, held)
                raise server_error("Failed to restore signature", e) from e

    return router
