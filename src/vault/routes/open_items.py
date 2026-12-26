"""Open items routes (Library > Wiki Open items, project Overview; knowledge.md "Open items")."""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Dict, Iterable, Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from core.deps import owner_of
from core.request_body import json_object
from src.vault import history as vault_history

_BODY_KEYS = ("handle", "answer", "to", "heading", "when", "duration", "list", "title")


def setup_open_items_routes(run_change: Callable[..., Awaitable[Dict[str, Any]]],
                            write_actions: Iterable[str]) -> APIRouter:
    """``run_change(owner, action, args)``: the tool's one change + undo run (src/tools/impl/open_items.py)."""
    write_actions = frozenset(write_actions)
    router = APIRouter(prefix="/api/vault/open-items", tags=["vault"], dependencies=[Depends(vault_history.as_user)])

    @router.get("")
    async def list_items(request: Request, type: Optional[str] = None, status: str = "open",
                         folder: Optional[str] = None, project: Optional[str] = None, tag: Optional[str] = None,
                         who: Optional[str] = None, before: Optional[str] = None, after: Optional[str] = None,
                         dated: bool = False, text: Optional[str] = None, limit: int = 0):
        from src.vault import open_items as oi, open_items_store as ois
        owner = owner_of(request)
        try:
            res = await asyncio.to_thread(ois.query, owner, type=type or None, status=status or "open",
                                          folder=folder or None, project=project or None, tag=tag or None,
                                          who=who or None, before=before or None, after=after or None,
                                          dated=dated, text=text or None, limit=limit)
        except oi.ItemError as exc:
            raise HTTPException(400, str(exc))
        return {**res, "today": ois._today()}

    @router.post("/{action}")
    async def change(request: Request, action: str):
        from src.vault import open_items as oi, store as vs
        if action not in write_actions:
            raise HTTPException(404, "No such action")
        data = await json_object(request)
        args = {k: data.get(k) for k in _BODY_KEYS if data.get(k) not in (None, "")}
        if not args.get("handle"):
            raise HTTPException(400, "handle is required")
        owner = owner_of(request, empty="")
        try:
            out = await run_change(owner, action, args)
        except (oi.ItemError, vs.VaultError) as exc:
            raise HTTPException(400, str(exc))
        return {"ok": True, "text": out.get("text") or "", "undo": out.get("undo") or None}

    return router
