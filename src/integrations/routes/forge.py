"""Git forge card status. Admin, browser only (no agent, no API tokens). Probes forge via sandbox egress proxy;
never sends a token."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request

from core.middleware import require_admin


def setup_forge_routes() -> APIRouter:
    router = APIRouter(prefix="/api/settings/forge", tags=["settings"])

    @router.get("/status")
    async def forge_status(request: Request, fresh: bool = False):
        from core.deps import require_human, require_user
        from src.integrations import forge
        require_human(request)
        require_admin(request)
        owner = require_user(request)
        return await asyncio.to_thread(forge.status, owner, fresh=fresh)

    return router
