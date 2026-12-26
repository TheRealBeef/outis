"""Wiki PDF reader (pages, text boxes, highlights, Make a card) and BibTeX import routes."""
import asyncio
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from core.deps import owner_of
from src.vault import history as vault_history
from src.vault import pdf_highlights
from src.vault import store as vault_store
from src.vault.routes.vault import _announce_writes, _vault_error


class HighlightAdd(BaseModel):
    path: str
    page: int
    rects: List[List[float]]
    text: str = ""
    colour: str = ""


class HighlightEdit(BaseModel):
    path: str
    id: str
    colour: Optional[str] = None
    note: Optional[str] = None


class HighlightCard(BaseModel):
    path: str
    page_path: str = ""
    heading: str = ""
    ids: Optional[List[str]] = None


def setup_pdf_routes():
    router = APIRouter(prefix="/api/vault", tags=["vault"],
                       dependencies=[Depends(vault_history.as_user), Depends(_announce_writes)])

    @router.get("/pdf")
    async def get_pdf(request: Request, path: str):
        try:
            return await asyncio.to_thread(pdf_highlights.info, owner_of(request), path)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.get("/pdf/page")
    async def get_pdf_page(request: Request, path: str, page: int, width: int = 0):
        try:
            data = await asyncio.to_thread(pdf_highlights.page_png, owner_of(request), path, page, width)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)
        return Response(data, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})

    @router.get("/pdf/text")
    async def get_pdf_text(request: Request, path: str, page: int):
        try:
            return await asyncio.to_thread(pdf_highlights.page_text, owner_of(request), path, page)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.post("/pdf/highlights")
    def post_highlight(request: Request, body: HighlightAdd):
        try:
            return pdf_highlights.add_highlight(owner_of(request), body.path, page=body.page, rects=body.rects,
                                                text=body.text, colour=body.colour)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.patch("/pdf/highlights")
    def patch_highlight(request: Request, body: HighlightEdit):
        try:
            return pdf_highlights.update_highlight(owner_of(request), body.path, body.id, colour=body.colour,
                                                   note=body.note)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.delete("/pdf/highlights")
    def delete_highlight(request: Request, path: str, id: str):
        try:
            return {"ok": pdf_highlights.remove_highlight(owner_of(request), path, id)}
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.post("/pdf/card")
    def post_card(request: Request, body: HighlightCard):
        try:
            return pdf_highlights.make_card(owner_of(request), body.path, page_path=body.page_path,
                                            heading=body.heading, ids=body.ids)
        except vault_store.VaultConflict as exc:
            raise HTTPException(409, str(exc))
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.post("/import/bibtex")
    async def post_bibtex(request: Request, file: Optional[UploadFile] = File(None), text: str = Form(""),
                          folder: str = Form("")):
        from src.constants import VAULT_BIBTEX_MAX_BYTES
        from src.vault import bibtex
        owner = owner_of(request)
        if not vault_store.enabled():
            raise HTTPException(400, "The wiki is turned off.")
        if file is not None:
            raw = await file.read(VAULT_BIBTEX_MAX_BYTES + 1)
            if len(raw) > VAULT_BIBTEX_MAX_BYTES:
                raise HTTPException(413, "The BibTeX file is too large.")
            text = raw.decode("utf-8", errors="replace")
        if not text.strip():
            raise HTTPException(400, "Choose a .bib file or paste BibTeX.")
        try:
            return await asyncio.to_thread(bibtex.import_text, owner, text, folder=folder or None)
        except vault_store.VaultError as exc:
            raise HTTPException(400, str(exc))

    return router
