"""```query fence runs and draw pad saves (wiki editor, reading view, Android; src/vault/query_block.py,
src/vault/drawing.py)."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

from core.deps import owner_of
from core.request_body import json_object
from src.vault import history as vault_history


def setup_vault_query_routes() -> APIRouter:
    router = APIRouter(prefix="/api/vault", tags=["vault"], dependencies=[Depends(vault_history.as_user)])

    @router.post("/query")
    async def run_query(request: Request):
        from src.vault import query_block
        data = await json_object(request)
        source = data.get("source")
        if not isinstance(source, str):
            raise HTTPException(400, "source: the query block's text")
        owner = owner_of(request)
        try:
            return await asyncio.to_thread(query_block.run_source, owner, source)
        except query_block.QueryError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/drawing")
    async def post_drawing(request: Request, file: UploadFile = File(...), page: str = Form(""),
                           path: str = Form("")):
        from src.constants import DRAWING_MAX_BYTES
        from src.vault import drawing, store as vs
        owner = owner_of(request)
        if not vs.enabled():
            raise HTTPException(400, "The wiki is turned off.")
        data = await file.read(DRAWING_MAX_BYTES + 1)
        try:
            if page:
                vs.confine(vs.owner_root(owner), page)
            return await asyncio.to_thread(drawing.save, owner, page or None, data, path=path,
                                           name=file.filename or "Drawing.svg")
        except vs.VaultError as exc:
            raise HTTPException(404 if "not found" in str(exc).lower() else 400, str(exc))

    return router
