"""Project issue sync (Forgejo issues <-> project task list): status, on / off, Sync now. Owner-scoped; on /
off and Sync now human only (not agent tools or API tokens)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request

from core.deps import owner_of, require_human
from core.request_body import json_object

_HUMAN = "The issue sync is switched and run by the owner (not agent tools or API tokens)."


async def _call(fn, *args, **kwargs):
    from src.integrations.forge_issues import ForgeIssuesError
    from src.projects.code import CodeError
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except CodeError as exc:
        raise HTTPException(exc.status, str(exc))
    except ForgeIssuesError as exc:
        raise HTTPException(400, exc.message)


def setup_forge_issues_routes() -> APIRouter:
    from src.integrations import forge_issues_sync as sync
    router = APIRouter(prefix="/api/projects", tags=["projects"])

    @router.get("/{pid}/code/issues")
    async def issues_status(request: Request, pid: str):
        return await _call(sync.status, owner_of(request, empty=""), pid)

    @router.put("/{pid}/code/issues")
    async def issues_switch(request: Request, pid: str):
        require_human(request, message=_HUMAN)
        owner = owner_of(request, empty="")
        body = await json_object(request, required=True)
        if not isinstance(body.get("enabled"), bool):
            raise HTTPException(400, "Send {\"enabled\": true | false}.")
        await _call(sync.enable if body["enabled"] else sync.disable, owner, pid)
        if body["enabled"]:
            await _call(sync.sync_project, owner, pid)
        return await _call(sync.status, owner, pid)

    @router.post("/{pid}/code/issues/sync")
    async def issues_sync_now(request: Request, pid: str):
        require_human(request, message=_HUMAN)
        owner = owner_of(request, empty="")
        result = await _call(sync.sync_project, owner, pid)
        return {"result": result, **(await _call(sync.status, owner, pid))}

    return router
