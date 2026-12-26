"""Persisted gallery-editor drafts."""

from core.off_loop import off_loop
import json
import logging
import uuid
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request, Response
from core.error_shape import server_error
from fastapi.routing import APIRoute
from pydantic import BaseModel

from core.database import EditorDraft, SessionLocal, utc_iso
from core.deps import get_current_user
from src.documents.upload_limits import EDITOR_DRAFT_MAX_BYTES

logger = logging.getLogger(__name__)


class DraftCreate(BaseModel):
    name: Optional[str] = None
    source_image_id: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    payload: Dict[str, Any]
    thumbnail: Optional[str] = None


class DraftUpdate(BaseModel):
    name: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    payload: Optional[Dict[str, Any]] = None
    thumbnail: Optional[str] = None


def _owns(d: EditorDraft, user: Optional[str]) -> bool:
    if user is None:
        return True
    return (d.owner or None) == user


def _summary(d: EditorDraft) -> Dict[str, Any]:
    """List view; omits payload."""
    return {
        "id": d.id,
        "name": d.name or "Untitled",
        "source_image_id": d.source_image_id,
        "width": d.width,
        "height": d.height,
        "thumbnail": d.thumbnail,
        "created_at": utc_iso(d.created_at),
        "updated_at": utc_iso(d.updated_at),
    }


def _load_payload(raw: Optional[str]) -> Dict[str, Any]:
    try:
        payload = json.loads(raw) if raw else {}
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _draft_too_large() -> HTTPException:
    return HTTPException(
        413,
        f"Editor draft exceeds the {EDITOR_DRAFT_MAX_BYTES // (1024 * 1024)} MB safety limit",
    )


def reject_oversized_draft_body(request: Request) -> None:
    """Reject oversized declared Content-Length before parse."""
    raw_length = request.headers.get("content-length")
    if not raw_length:
        return
    try:
        declared = int(raw_length)
    except (TypeError, ValueError):
        return
    if declared > EDITOR_DRAFT_MAX_BYTES:
        raise _draft_too_large()


class EditorDraftRoute(APIRoute):
    """Checks declared Content-Length before body parse."""

    def get_route_handler(self) -> Callable:
        original_route_handler = super().get_route_handler()

        async def custom_route_handler(request: Request) -> Response:
            if request.method in ("POST", "PUT", "PATCH"):
                reject_oversized_draft_body(request)
            return await original_route_handler(request)

        return custom_route_handler


def _dump_payload(payload: Dict[str, Any]) -> str:
    raw = json.dumps(payload or {}, separators=(",", ":"))
    if len(raw.encode("utf-8")) > EDITOR_DRAFT_MAX_BYTES:
        raise _draft_too_large()
    return raw


def setup_editor_draft_routes() -> APIRouter:
    router = APIRouter(tags=["editor-drafts"], route_class=EditorDraftRoute)

    @router.get("/api/editor-drafts")
    @off_loop
    async def list_drafts(request: Request) -> Dict[str, List[Dict[str, Any]]]:
        user = get_current_user(request)
        with SessionLocal() as db:
            q = db.query(EditorDraft).filter(EditorDraft.is_active == True)
            if user is not None:
                q = q.filter(EditorDraft.owner == user)
            rows = q.order_by(EditorDraft.updated_at.desc()).limit(200).all()
            return {"drafts": [_summary(d) for d in rows]}

    @router.get("/api/editor-drafts/{draft_id}")
    @off_loop
    async def get_draft(request: Request, draft_id: str) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            d = db.query(EditorDraft).filter(
                EditorDraft.id == draft_id, EditorDraft.is_active == True
            ).first()
            if not d or not _owns(d, user):
                raise HTTPException(404, "Draft not found")
            return {
                **_summary(d),
                "payload": _load_payload(d.payload),
            }

    @router.post("/api/editor-drafts")
    @off_loop
    async def create_draft(
        request: Request,
        body: DraftCreate,
    ) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            try:
                d = EditorDraft(
                    id=str(uuid.uuid4()),
                    owner=user,
                    name=(body.name or "Untitled")[:200],
                    source_image_id=body.source_image_id,
                    width=body.width,
                    height=body.height,
                    payload=_dump_payload(body.payload),
                    thumbnail=body.thumbnail,
                )
                db.add(d)
                db.commit()
                db.refresh(d)
                return _summary(d)
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                logger.warning(f"editor-draft create failed: {e}")
                raise HTTPException(500, "Could not save draft")

    @router.put("/api/editor-drafts/{draft_id}")
    @off_loop
    async def update_draft(
        request: Request,
        draft_id: str,
        body: DraftUpdate,
    ) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            try:
                d = db.query(EditorDraft).filter(
                    EditorDraft.id == draft_id, EditorDraft.is_active == True
                ).first()
                if not d or not _owns(d, user):
                    raise HTTPException(404, "Draft not found")
                if body.name is not None:
                    d.name = body.name[:200]
                if body.width is not None:
                    d.width = body.width
                if body.height is not None:
                    d.height = body.height
                if body.payload is not None:
                    d.payload = _dump_payload(body.payload)
                if body.thumbnail is not None:
                    d.thumbnail = body.thumbnail
                db.commit()
                db.refresh(d)
                return _summary(d)
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                logger.warning(f"editor-draft update failed: {e}")
                raise HTTPException(500, "Could not update draft")

    @router.delete("/api/editor-drafts/{draft_id}")
    @off_loop
    async def delete_draft(request: Request, draft_id: str) -> Dict[str, str]:
        user = get_current_user(request)
        with SessionLocal() as db:
            try:
                d = db.query(EditorDraft).filter(EditorDraft.id == draft_id).first()
                if not d or not _owns(d, user):
                    raise HTTPException(404, "Draft not found")
                d.is_active = False
                db.commit()
                return {"status": "deleted", "id": draft_id}
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                raise server_error("Deleting the draft failed", e) from e

    return router
