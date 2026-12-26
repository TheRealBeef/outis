"""Document comments + share links.

Public /share/d/{token}: auth-exempt; path token is credential, invalid -> 404.
"""
import asyncio
import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from core.database import Document, SessionLocal
from src.documents.routes.helpers import _verify_doc_owner
from core.deps import get_current_user
from datetime import timedelta

from src.constants import (
    DOC_SHARE_GUEST_COMMENTS_PER_HOUR, DOC_SHARE_IP_REQUESTS_PER_MINUTE, DOC_SHARE_LAST_USED_WRITE_SECONDS,
    DOC_SHARE_PUBLIC_COMMENTS_MAX, DOC_SHARE_VIEWS_PER_MINUTE,
)
from src.documents import comments as dc

logger = logging.getLogger(__name__)


class CommentCreate(BaseModel):
    body: str
    quote: Optional[str] = ""
    offset: Optional[int] = None
    parent_id: Optional[str] = None


class CommentStatus(BaseModel):
    status: str


class ShareCreate(BaseModel):
    mode: str = "view"
    expires_days: Optional[int] = None


def _public_headers() -> Dict[str, str]:
    return {
        "Cache-Control": "no-store",
        "X-Robots-Tag": "noindex, nofollow",
        "Referrer-Policy": "no-referrer",
    }


def setup_document_comment_routes() -> APIRouter:
    router = APIRouter(tags=["documents"])

    def _owned_doc(db, request: Request, doc_id: str):
        from core.deps import require_privilege
        require_privilege(request, "can_use_documents")
        user = get_current_user(request)
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if doc is None:
            raise HTTPException(404, "Document not found")
        _verify_doc_owner(db, doc, user)
        return doc, user

    def _run(fn):
        with SessionLocal() as db:
            try:
                return fn(db)
            except dc.CommentError as exc:
                raise HTTPException(400, str(exc))

    # ── comments (owner) ──────────────────────────────────────────────────────
    @router.get("/api/document/{doc_id}/comments")
    async def list_comments(request: Request, doc_id: str) -> Dict[str, Any]:
        def work(db):
            doc, _ = _owned_doc(db, request, doc_id)
            return {"threads": dc.list_threads(db, doc), "open": dc.count_open(db, doc)}
        return await asyncio.to_thread(_run, work)

    @router.post("/api/document/{doc_id}/comments")
    async def create_comment(request: Request, doc_id: str, req: CommentCreate) -> Dict[str, Any]:
        def work(db):
            doc, user = _owned_doc(db, request, doc_id)
            return dc.add_comment(db, doc, author=user or "", author_kind="user", body=req.body,
                                  quote=req.quote or "", offset=req.offset, parent_id=req.parent_id)
        return await asyncio.to_thread(_run, work)

    @router.patch("/api/document/{doc_id}/comments/{comment_id}")
    async def update_comment(request: Request, doc_id: str, comment_id: str, req: CommentStatus) -> Dict[str, Any]:
        def work(db):
            doc, _ = _owned_doc(db, request, doc_id)
            return dc.set_status(db, doc, comment_id, req.status)
        return await asyncio.to_thread(_run, work)

    @router.delete("/api/document/{doc_id}/comments/{comment_id}")
    async def remove_comment(request: Request, doc_id: str, comment_id: str) -> Dict[str, Any]:
        def work(db):
            doc, user = _owned_doc(db, request, doc_id)
            dc.delete_comment(db, doc, comment_id, user=user, is_owner=True)
            return {"ok": True}
        return await asyncio.to_thread(_run, work)

    # ── share links (owner) ───────────────────────────────────────────────────
    @router.get("/api/document/{doc_id}/share-links")
    async def list_share_links(request: Request, doc_id: str) -> Dict[str, Any]:
        def work(db):
            doc, _ = _owned_doc(db, request, doc_id)
            return {"links": dc.list_links(db, doc)}
        return await asyncio.to_thread(_run, work)

    @router.post("/api/document/{doc_id}/share-links")
    async def create_share_link(request: Request, doc_id: str, req: ShareCreate) -> Dict[str, Any]:
        def work(db):
            doc, user = _owned_doc(db, request, doc_id)
            link, token = dc.create_link(db, doc, mode=req.mode, expires_days=req.expires_days, created_by=user)
            return {**link, "path": f"{dc.SHARE_PATH_PREFIX}{token}"}
        return await asyncio.to_thread(_run, work)

    @router.delete("/api/document/{doc_id}/share-links/{link_id}")
    async def revoke_share_link(request: Request, doc_id: str, link_id: str) -> Dict[str, Any]:
        def work(db):
            doc, _ = _owned_doc(db, request, doc_id)
            dc.revoke_link(db, doc, link_id)
            return {"ok": True}
        return await asyncio.to_thread(_run, work)

    # ── public page (path token is credential) ────────────────────────────────
    def _client_host(request: Request) -> str:
        return request.client.host if request.client else "?"

    def _client_key(request: Request, token: str) -> str:
        return f"{dc.hash_token(token)[:16]}:{_client_host(request)}"

    def _slow_down() -> HTMLResponse:
        # refused request never renders doc
        return HTMLResponse("<!doctype html><title>Slow down</title><p>Too many requests. Try again later.</p>",
                            status_code=429, headers=_public_headers())

    def _ip_allowed(request: Request) -> bool:
        """Per-address limit over all tokens; throttles random-token probing."""
        return dc.SHARE_RATE.allow("ip:" + _client_host(request), DOC_SHARE_IP_REQUESTS_PER_MINUTE, 60)

    def _not_found() -> HTMLResponse:
        return HTMLResponse("<!doctype html><title>Not found</title><p>This link is not valid.</p>",
                            status_code=404, headers=_public_headers())

    def _page(token: str, notice: str = "", status: int = 200) -> HTMLResponse:
        with SessionLocal() as db:
            found = dc.resolve_token(db, token)
            if not found:
                return _not_found()
            link, doc = found
            now = dc._now()
            if link.last_used_at is None or now - link.last_used_at >= timedelta(seconds=DOC_SHARE_LAST_USED_WRITE_SECONDS):
                link.last_used_at = now
                db.commit()
            threads = (dc.list_threads(db, doc, include_resolved=False, limit=DOC_SHARE_PUBLIC_COMMENTS_MAX + 1)
                       if link.mode == "comment" else [])
            body = dc.render_public_page(doc, link, threads, form_action=f"{dc.SHARE_PATH_PREFIX}{token}/comments",
                                         notice=notice)
            return HTMLResponse(body, status_code=status, headers=_public_headers())

    @router.get("/share/d/{token}", response_class=HTMLResponse)
    async def public_document(request: Request, token: str, posted: Optional[str] = None) -> HTMLResponse:
        if not _ip_allowed(request) or not dc.SHARE_RATE.allow("view:" + _client_key(request, token),
                                                               DOC_SHARE_VIEWS_PER_MINUTE, 60):
            return _slow_down()
        notice = "Thanks, your comment was added." if posted == "1" else ""
        return await asyncio.to_thread(_page, token, notice)

    @router.post("/share/d/{token}/comments")
    async def public_comment(request: Request, token: str, name: str = Form(""), body: str = Form(""),
                             quote: str = Form("")):
        if not _ip_allowed(request) or not dc.SHARE_RATE.allow("comment:" + _client_key(request, token),
                                                               DOC_SHARE_GUEST_COMMENTS_PER_HOUR, 3600):
            return _slow_down()

        def work():
            with SessionLocal() as db:
                try:
                    found = dc.resolve_token(db, token)
                    if not found:
                        return "missing"
                    link, doc = found
                    if link.mode != "comment":
                        return "missing"
                    guest = dc.check_guest_name(name, doc.owner)
                    dc.add_comment(db, doc, author=guest, author_kind="guest", body=body, quote=quote,
                                   share_link_id=link.id)
                    return "ok"
                except dc.CommentError as exc:
                    return "error:" + str(exc)

        outcome = await asyncio.to_thread(work)
        if outcome == "missing":
            return _not_found()
        if outcome.startswith("error:"):
            return await asyncio.to_thread(_page, token, outcome[6:], 400)
        return RedirectResponse(f"{dc.SHARE_PATH_PREFIX}{token}?posted=1#comments", status_code=303,
                                headers=_public_headers())

    return router
