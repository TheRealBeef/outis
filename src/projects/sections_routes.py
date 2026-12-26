"""Project sections API (sections on, Build / Place and time / Media and specs data). Owner-scoped; writes from
the signed-in page or app (the agent uses manage_project)."""
import asyncio
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from src import constants as C
from src.projects import sections as project_sections
from core.deps import owner_of, require_human
from core.request_body import json_object

_HUMAN = "Project sections are changed in the app (the agent uses manage_project)."


async def _run(fn, *args, **kwargs):
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except project_sections.SectionError as exc:
        raise HTTPException(exc.status, str(exc))


def _out(view: Dict[str, Any]) -> Dict[str, Any]:
    return {**view, "keys": list(C.PROJECT_SECTION_KEYS), "words": dict(C.PROJECT_SECTION_WORDS),
            "templates": {k: list(v) for k, v in C.PROJECT_SECTION_TEMPLATES.items()},
            "part_states": list(C.PROJECT_SECTION_PART_STATES), "link_kinds": list(C.PROJECT_SECTION_LINK_KINDS)}


def setup_project_sections_routes() -> APIRouter:
    router = APIRouter(prefix="/api/projects", tags=["projects"])

    @router.get("/{pid}/sections")
    async def get_sections(request: Request, pid: str):
        return _out(await _run(project_sections.get_data, owner_of(request, empty=""), pid))

    @router.put("/{pid}/sections")
    async def put_sections(request: Request, pid: str):
        """``{"on": [...]}`` or ``{"template": name}``."""
        require_human(request, message=_HUMAN)
        owner = owner_of(request, empty="")
        body = await json_object(request, required=True)
        if body.get("template"):
            return _out(await _run(project_sections.apply_template, owner, pid, body["template"]))
        if "on" not in body:
            raise HTTPException(400, "Send on (a list of sections) or template.")
        return _out(await _run(project_sections.set_sections, owner, pid, body["on"]))

    @router.patch("/{pid}/sections/{section}")
    async def patch_section(request: Request, pid: str, section: str):
        """``{fields?, table?, rows?, remove?}`` (see src/projects/sections.py)."""
        require_human(request, message=_HUMAN)
        owner = owner_of(request, empty="")
        body = await json_object(request, required=True)
        return _out(await _run(project_sections.update_section, owner, pid, section, fields=body.get("fields"),
                               table=body.get("table"), rows=body.get("rows"), remove=body.get("remove")))

    @router.post("/{pid}/sections/media/album")
    async def media_album(request: Request, pid: str):
        """The project's Gallery album: made (named after the project) when none is linked."""
        require_human(request, message=_HUMAN)
        return _out(await _run(project_sections.link_album, owner_of(request, empty=""), pid))

    return router
