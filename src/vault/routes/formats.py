"""Formats routes (Library > Formats; src/vault/formats.py, knowledge.md "Formats")."""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from core.deps import owner_of
from core.request_body import json_object
from src.vault import history as vault_history


def setup_formats_routes() -> APIRouter:
    router = APIRouter(prefix="/api/vault/formats", tags=["vault"], dependencies=[Depends(vault_history.as_user)])

    def _pid(request: Request, project: Optional[str]) -> str:
        """Owner's project id or ''; another owner's is refused."""
        pid = str(project or "").strip()
        if not pid:
            return ""
        from src.projects import store as projects
        try:
            projects.get(owner_of(request), pid, detail=False)
        except Exception:
            raise HTTPException(404, "Project not found")
        return pid

    @router.get("")
    async def list_all(request: Request, project: Optional[str] = None):
        from src.vault import formats
        owner = owner_of(request)
        pid = _pid(request, project)
        rows = await asyncio.to_thread(formats.list_formats, owner, pid or None)
        return {"formats": rows, "project": pid, "project_folder": formats.project_folder(owner, pid) if pid else ""}

    @router.get("/view")
    async def view(request: Request, name: str, project: Optional[str] = None):
        from src.vault import formats
        got = await asyncio.to_thread(formats.view, owner_of(request), name, _pid(request, project) or None)
        if got is None:
            raise HTTPException(404, "No such format")
        return got

    @router.post("/project-version")
    async def project_version(request: Request):
        from src.vault import formats, store as vs
        data = await json_object(request)
        pid = _pid(request, data.get("project"))
        if not pid:
            raise HTTPException(400, "project is required")
        try:
            return await asyncio.to_thread(formats.make_project_version, owner_of(request), data.get("name"), pid,
                                           str(data.get("mode") or "extends"))
        except vs.VaultError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/new")
    async def new(request: Request):
        from src.vault import formats, store as vs
        data = await json_object(request)
        try:
            return await asyncio.to_thread(formats.new_generic, owner_of(request), data.get("name"),
                                           str(data.get("summary") or ""))
        except vs.VaultError as exc:
            raise HTTPException(400, str(exc))

    return router
