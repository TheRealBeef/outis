"""Block edit proposals, Gallery visual source, diagram PNG zip."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from core.deps import owner_of
from core.request_body import json_object

logger = logging.getLogger(__name__)


def _visual_at(owner, path: str):
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.vault_path == path, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        if row is not None:
            db.expunge(row)
    spec = vault_gallery.read_spec(row) if row is not None else None
    return row, spec


def setup_block_edit_routes() -> APIRouter:
    router = APIRouter(tags=["block-edit"])

    @router.post("/api/block-edit")
    async def block_edit(request: Request):
        from src.vault import block_edit
        from src.constants import (BLOCK_EDIT_CONTEXT_CHARS, BLOCK_EDIT_INSTRUCTION_CHARS,
                                   BLOCK_EDIT_SOURCE_CHARS)
        user = owner_of(request)
        data = await json_object(request)
        kind = str(data.get("kind") or "").strip().lower()
        if kind not in block_edit.KINDS:
            raise HTTPException(400, "kind must be one of " + ", ".join(block_edit.KINDS))
        source = str(data.get("source") or "")
        instruction = str(data.get("instruction") or "").strip()
        if not source.strip():
            raise HTTPException(400, "source is required")
        if not instruction:
            raise HTTPException(400, "Say what to change")
        if len(source) > BLOCK_EDIT_SOURCE_CHARS:
            raise HTTPException(413, "The block is too large to edit this way")
        history = data.get("history") if isinstance(data.get("history"), list) else []
        return await block_edit.propose(
            user, kind=kind, source=source, instruction=instruction[:BLOCK_EDIT_INSTRUCTION_CHARS],
            current=str(data.get("current") or "")[:BLOCK_EDIT_SOURCE_CHARS],
            context=str(data.get("context") or "")[:BLOCK_EDIT_CONTEXT_CHARS * 2],
            title=str(data.get("title") or "")[:200], history=history)

    @router.get("/api/block-edit/visual")
    async def block_edit_visual(request: Request, path: str = ""):
        user = owner_of(request)
        path = str(path or "").strip().lstrip("/")
        if not path:
            raise HTTPException(400, "path is required")
        row, spec = await asyncio.to_thread(_visual_at, user, path)
        if row is None or spec is None:
            raise HTTPException(404, "Not a generated visual")
        return {"id": row.id, "vault_path": row.vault_path, "spec": spec}

    @router.post("/api/diagrams/markdown-zip")
    async def diagrams_markdown_zip(request: Request):
        from src.documents import diagram_png
        owner_of(request)
        data = await json_object(request)
        markdown = str(data.get("markdown") or "")
        if not markdown.strip():
            raise HTTPException(400, "markdown is required")
        rendered: Dict[int, str] = {}
        for key, svg in (data.get("rendered") or {}).items() if isinstance(data.get("rendered"), dict) else []:
            try:
                rendered[int(key)] = str(svg or "")
            except (TypeError, ValueError):
                continue
        if not diagram_png.available():
            raise HTTPException(503, "PNG export needs rsvg-convert (librsvg2-bin) on the server.")
        try:
            blob = await asyncio.to_thread(diagram_png.markdown_zip, markdown, str(data.get("title") or ""),
                                           rendered)
        except diagram_png.DiagramError as exc:
            raise HTTPException(400, str(exc))
        from urllib.parse import quote
        stem = "".join(ch if ch.isalnum() or ch in " ._-" else "_" for ch in str(data.get("title") or ""))[:80]
        stem = stem.strip() or "document"
        ascii_stem = "".join(ch if ch.isascii() else "_" for ch in stem)
        return Response(blob, media_type="application/zip", headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_stem}.zip\"; filename*=UTF-8''{quote(stem + '.zip')}",
            "Cache-Control": "no-store"})

    return router
