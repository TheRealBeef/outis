"""Archive & Trash window, Archive routes (src/data/archived.py)."""
import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

from core.deps import owner_of
from src.data import archived


def _http(exc: archived.ArchiveError) -> HTTPException:
    return HTTPException(exc.status, str(exc))


def setup_archive_routes() -> APIRouter:
    router = APIRouter(prefix="/api/archive", tags=["archive"])

    async def _run(fn, *args):
        try:
            return await asyncio.to_thread(fn, *args)
        except archived.ArchiveError as exc:
            raise _http(exc)

    @router.get("")
    async def list_archive(request: Request, kind: Optional[str] = None, q: str = ""):
        owner = owner_of(request, empty="")
        return await _run(archived.list_items, owner, kind or None, q or "")

    @router.post("/{kind}/{item_id}/restore")
    async def restore_item(request: Request, kind: str, item_id: str):
        return await _run(archived.restore, owner_of(request, empty=""), kind, item_id)

    @router.post("/{kind}/{item_id}/archive")
    async def archive_item(request: Request, kind: str, item_id: str):
        """Undo of Restore."""
        return await _run(archived.archive, owner_of(request, empty=""), kind, item_id)

    @router.post("/{kind}/{item_id}/trash")
    async def trash_item(request: Request, kind: str, item_id: str):
        return await _run(archived.trash, owner_of(request, empty=""), kind, item_id)

    return router
