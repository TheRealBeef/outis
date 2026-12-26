"""CI status, milestones, dependency watch (src/integrations/forge_watch.py) and New project from
(src/projects/from_source.py). Owner-scoped; switches, Check now and the picks that read the forge / mail /
workspace are human only (not agent tools or API tokens)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request

from core.deps import owner_of, require_human
from core.request_body import json_object

_HUMAN = "Forge watch and New project from are run by the owner (not agent tools or API tokens)."


async def _call(fn, *args, **kwargs):
    from src.integrations.forge_issues import ForgeIssuesError
    from src.projects.code import CodeError
    from src.projects.from_source import FromError
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except (CodeError, FromError) as exc:
        raise HTTPException(exc.status, str(exc))
    except ForgeIssuesError as exc:
        raise HTTPException(400, exc.message)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


def setup_forge_watch_routes() -> APIRouter:
    from src.integrations import forge_watch as watch
    router = APIRouter(tags=["projects"])

    @router.get("/api/projects/{pid}/forge")
    async def project_forge(request: Request, pid: str):
        return await _call(watch.overview, owner_of(request, empty=""), pid)

    @router.post("/api/projects/{pid}/forge/check")
    async def project_forge_check(request: Request, pid: str):
        require_human(request, message=_HUMAN)
        owner = owner_of(request, empty="")
        body = await json_object(request, required=False)
        result = await _call(watch.check_project, owner, pid, deps=bool(body.get("deps")))
        if isinstance(result, dict) and result.get("error"):
            raise HTTPException(400, result["error"])
        return await _call(watch.overview, owner, pid)

    @router.get("/api/forge/watch")
    async def watch_get(request: Request):
        return await _call(watch.watch_view, owner_of(request, empty=""))

    @router.put("/api/forge/watch")
    async def watch_put(request: Request):
        require_human(request, message=_HUMAN)
        owner = owner_of(request, empty="")
        body = await json_object(request, required=True)
        for key in ("ci", "deps"):
            if key in body and not isinstance(body[key], bool):
                raise HTTPException(400, f"{key} is true or false")
        await _call(watch.set_settings, owner, repos=body.get("repos"), ci=body.get("ci"), deps=body.get("deps"))
        return await _call(watch.watch_view, owner)

    @router.get("/api/projects/new-from/{kind}")
    async def new_from_picks(request: Request, kind: str, q: str = ""):
        require_human(request, message=_HUMAN)
        from src.projects import from_source
        return {"kind": kind, "picks": await _call(from_source.picks, owner_of(request, empty=""), kind, q)}

    return router
