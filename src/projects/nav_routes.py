"""Project navigation routes (tags, pin, links both sides). Owner-scoped; see src/projects/nav.py.

- ``PUT /api/projects/{pid}/nav`` ``{tags?: [str], pinned?: bool}`` -> ``{tags, pinned, pinned_at, links}``.
- ``GET /api/projects/{pid}/links`` -> ``{links: [{kind, id, name, dir, note, status}]}`` (both directions).
- ``POST /api/projects/{pid}/links`` ``{kind: project|entity, id, note?}``; ``DELETE`` same body (either side's).
- ``GET /api/entities/{eid}/projects`` -> ``{projects: [{id, name, status, note}]}``.
"""
import asyncio

from fastapi import APIRouter, HTTPException, Request

from core.deps import owner_of
from core.request_body import json_object
from src.projects import nav
from src.projects import store as projects


def _http(exc: Exception) -> HTTPException:
    return HTTPException(getattr(exc, "status", 400), str(exc))


async def _run(fn, *args, **kw):
    try:
        return await asyncio.to_thread(fn, *args, **kw)
    except (nav.NavError, projects.ProjectError) as exc:
        raise _http(exc)


def setup_project_nav_routes() -> APIRouter:
    router = APIRouter(tags=["projects"])

    @router.put("/api/projects/{pid}/nav")
    async def put_nav(request: Request, pid: str):
        owner = owner_of(request, empty="")
        data = await json_object(request)
        out = None
        if "tags" in data:
            out = await _run(nav.set_tags, owner, pid, data.get("tags") or [])
        if "pinned" in data:
            out = await _run(nav.set_pinned, owner, pid, bool(data.get("pinned")))
        if out is None:
            out = await _run(nav.get_nav, owner, pid)
        return out

    @router.get("/api/projects/{pid}/links")
    async def get_links(request: Request, pid: str):
        owner = owner_of(request, empty="")
        return {"links": await _run(nav.links_of, owner, pid)}

    @router.post("/api/projects/{pid}/links")
    async def add_link(request: Request, pid: str):
        owner = owner_of(request, empty="")
        data = await json_object(request)
        await _run(nav.link, owner, pid, str(data.get("kind") or ""), str(data.get("id") or ""),
                   data.get("note") or "", by="user")
        return {"links": await _run(nav.links_of, owner, pid)}

    @router.delete("/api/projects/{pid}/links")
    async def drop_link(request: Request, pid: str):
        owner = owner_of(request, empty="")
        data = await json_object(request)
        await _run(nav.unlink, owner, pid, str(data.get("kind") or ""), str(data.get("id") or ""))
        return {"links": await _run(nav.links_of, owner, pid)}

    @router.get("/api/entities/{entity_id}/projects")
    async def entity_projects(request: Request, entity_id: str):
        owner = owner_of(request, empty="")
        return {"projects": await _run(nav.projects_for_entity, owner, entity_id)}

    return router
