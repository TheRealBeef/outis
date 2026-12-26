"""Project code API (repo, where it lives, agent work). Owner-scoped; writes human only."""
import asyncio
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from src import constants as C
from src.projects import code as project_code
from core.deps import owner_of, require_human
from core.request_body import json_object

_HUMAN = "Project code settings are the owner's own (not agent tools or API tokens)."


async def _run(fn, *args, **kwargs):
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except project_code.CodeError as exc:
        raise HTTPException(exc.status, str(exc))


def _view(owner: str, pid: str, code: Dict[str, Any]) -> Dict[str, Any]:
    from src.integrations import forge
    base = forge.forge_url()
    return {"code": code, "summary": project_code.summary_of(code, owner),
            "forge": {"configured": bool(base), "url": base},
            "machines": project_code.machine_names(),
            "roles": list(C.PROJECT_CODE_ROLES), "modes": list(C.PROJECT_CODE_AGENT_MODES),
            "sizes": list(C.PROJECT_CODE_SIZES)}


def setup_project_code_routes() -> APIRouter:
    router = APIRouter(prefix="/api/projects", tags=["projects"])

    @router.get("/{pid}/code")
    async def get_code(request: Request, pid: str):
        owner = owner_of(request, empty="")
        code = await _run(project_code.get_code, owner, pid)
        return await asyncio.to_thread(_view, owner, pid, code)

    @router.put("/{pid}/code")
    async def put_code(request: Request, pid: str):
        require_human(request, message=_HUMAN)
        owner = owner_of(request, empty="")
        patch = await json_object(request, required=True)
        warnings = []
        repo = patch.get("repo")
        if repo:
            # forge check: 404 refuses; unreachable saves with a warning
            try:
                full = project_code._repo(repo)["full_name"]
            except project_code.CodeError as exc:
                raise HTTPException(400, str(exc))
            old = (await _run(project_code.get_code, owner, pid)).get("repo") or {}
            if old.get("full_name") != full:
                info = await asyncio.to_thread(project_code.forge_repo, owner, full)
                if info["ok"] and not info["found"]:
                    raise HTTPException(400, info["error"])
                if not info["ok"]:
                    warnings.append(f"Repository not checked: {info['error']}.")
                elif info["default_branch"] and isinstance(repo, dict) and not repo.get("default_branch"):
                    patch = {**patch, "repo": {**repo, "default_branch": info["default_branch"]}}
                elif info["default_branch"] and isinstance(repo, str):
                    patch = {**patch, "repo": {"full_name": full, "default_branch": info["default_branch"]}}
        code = await _run(project_code.set_code, owner, pid, patch, by="user")
        return {**(await asyncio.to_thread(_view, owner, pid, code)), "warnings": warnings}

    @router.post("/{pid}/code/setup")
    async def setup_code(request: Request, pid: str):
        require_human(request, message=_HUMAN)
        owner = owner_of(request, empty="")
        try:
            return project_code.start_setup(owner, pid)
        except project_code.CodeError as exc:
            raise HTTPException(exc.status, str(exc))

    return router
