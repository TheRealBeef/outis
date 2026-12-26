"""Shared Trash routes (src/data/trash.py)."""
import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from src.data import trash
from src.vault.history import as_user
from core.deps import owner_of


def _http(exc: trash.TrashError) -> HTTPException:
    return HTTPException(exc.status, str(exc))


def setup_trash_routes(session_manager=None, auth_manager=None) -> APIRouter:
    trash.configure(session_manager=session_manager, auth_manager=auth_manager)
    router = APIRouter(prefix="/api/trash", tags=["trash"], dependencies=[Depends(as_user)])

    @router.get("")
    async def list_trash(request: Request, source: Optional[str] = None):
        owner = owner_of(request, empty="")
        items = await asyncio.to_thread(trash.list_items, owner, source or None)
        return {"items": items, "keep_days": trash.keep_days(),
                "sources": [{"key": s.key, "label": s.label} for s in trash.sources()]}

    @router.post("/empty")
    async def empty_trash(request: Request, source: Optional[str] = None):
        owner = owner_of(request, empty="")
        gone: list = []
        kept: list = []
        counts = await asyncio.to_thread(trash.empty, owner, source or None, gone, kept)
        out = {"purged": sum(counts.values()), "by_source": counts, "kept": kept,
               "message": trash.empty_message(sum(counts.values()), kept)}
        if gone:
            from src.data import housekeeping_runs
            n = len(gone)
            try:
                out["run"] = await asyncio.to_thread(
                    housekeeping_runs.record_run, owner, "purge_trash", trash.gone_record(gone),
                    result=f"Emptied the Trash: {n} item{'' if n == 1 else 's'} deleted for good.")
            except Exception:
                logging.getLogger(__name__).warning("Trash empty: run not recorded", exc_info=True)
        return out

    @router.post("/{source}/{item_id}")
    async def move_to_trash(request: Request, source: str, item_id: str):
        owner = owner_of(request, empty="")
        try:
            return await asyncio.to_thread(trash.trash, owner, source, item_id)
        except trash.TrashError as exc:
            raise _http(exc)

    @router.post("/{source}/{item_id}/restore")
    async def restore_item(request: Request, source: str, item_id: str):
        owner = owner_of(request, empty="")
        try:
            return await asyncio.to_thread(trash.restore, owner, source, item_id)
        except trash.TrashError as exc:
            raise _http(exc)

    @router.get("/chats/{item_id}/knowledge")
    async def chat_knowledge(request: Request, item_id: str):
        """What a trashed chat left in knowledge (purge dialog: "also remove ..."): ``{memories, skills}``."""
        from src.data import lifecycle
        owner = owner_of(request, empty="")
        try:
            await asyncio.to_thread(trash.chat_in_trash, owner, item_id)
        except trash.TrashError as exc:
            raise _http(exc)
        return await asyncio.to_thread(lifecycle.chat_knowledge, owner, item_id)

    @router.delete("/{source}/{item_id}")
    async def purge_item(request: Request, source: str, item_id: str, with_knowledge: bool = False):
        owner = owner_of(request, empty="")
        try:
            await asyncio.to_thread(trash.purge, owner, source, item_id, with_knowledge=with_knowledge)
        except trash.TrashError as exc:
            if exc.data:
                from fastapi.responses import JSONResponse
                return JSONResponse(status_code=exc.status, content={"detail": str(exc), **exc.data})
            raise _http(exc)
        return {"purged": True, "source": source, "id": item_id}

    return router
