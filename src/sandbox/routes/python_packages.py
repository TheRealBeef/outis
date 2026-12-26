"""/api/shell/python-packages; admin only, background runs."""
from __future__ import annotations

import asyncio
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from src.sandbox.routes.shell import _reject_cross_site, _require_admin
from src.settings.read import setting_bool


class RunBody(BaseModel):
    action: str
    scope: str = "shared"
    packages: List[str] = []
    keep_list: bool = True


class ScopeBody(BaseModel):
    scope: str
    own: Optional[bool] = None
    inherit_shared: Optional[bool] = None


def _guard(request: Request) -> str:
    _reject_cross_site(request)
    _require_admin(request)
    return str(getattr(request.state, "current_user", "") or "")


def _project_of(session_id: str, user: str) -> str:
    if not session_id:
        return ""
    try:
        from src.projects.store import TRASHED, project_of_session
        info = project_of_session(session_id, user or None)
        return "" if not info or info.get("status") == TRASHED else str(info["id"])
    except Exception:
        return ""


def setup_python_packages_routes() -> APIRouter:
    router = APIRouter(prefix="/api/shell/python-packages", tags=["python-packages"])
    from src.sandbox import python_packages as pp

    def _overview(session_id: str, user: str):
        pid = _project_of(session_id, user)
        data = pp.overview(session_id or None, pid or None)
        data["chat_id"] = session_id or ""
        data["project_id"] = pid
        data["custom_index"] = setting_bool("python_packages_allow_custom_index")
        data["preinstalled"] = pp.preinstalled_note()
        return data

    @router.get("")
    async def overview(request: Request, session_id: str = ""):
        user = _guard(request)
        if session_id:
            try:
                pp.scope_key("chat", session_id)
            except pp.PackageSpecError as exc:
                raise HTTPException(400, str(exc))
        return await asyncio.to_thread(_overview, session_id, user)

    @router.post("/run")
    async def run(request: Request, body: RunBody, session_id: str = ""):
        user = _guard(request)
        try:
            pp.check_key(body.scope)
            res = pp.start(body.action, body.scope, specs=body.packages, by=user or "admin",
                           origin="settings", keep_list=body.keep_list)
        except pp.PackageSpecError as exc:
            raise HTTPException(400, str(exc))
        except pp.PackagesUnavailable as exc:
            raise HTTPException(409, str(exc))
        return {**(await asyncio.to_thread(_overview, session_id, user)), **res}

    @router.post("/scope")
    async def scope(request: Request, body: ScopeBody, session_id: str = ""):
        """Own venv or inherit shared; own venv used once ready."""
        user = _guard(request)
        try:
            key = pp.check_key(body.scope)
        except pp.PackageSpecError as exc:
            raise HTTPException(400, str(exc))
        st = await asyncio.to_thread(pp.set_options, key, own=body.own, inherit_shared=body.inherit_shared)
        res = {"started": False, "message": ""}
        if key != "shared" and st.get("own") and (body.own is not None or body.inherit_shared is not None) \
                and pp.sandbox_available():
            try:
                res = pp.start("create", key, by=user or "admin", origin="settings")
            except (pp.PackageSpecError, pp.PackagesUnavailable) as exc:
                res = {"started": False, "message": str(exc)}
        return {**(await asyncio.to_thread(_overview, session_id, user)), **res}

    @router.get("/pypi/search")
    async def pypi_search(request: Request, q: str = ""):
        _guard(request)
        from src.sandbox import pypi_client
        try:
            return await asyncio.to_thread(pypi_client.search, q)
        except pypi_client.PyPIError as exc:
            raise HTTPException(exc.status, str(exc))

    @router.get("/pypi/info")
    async def pypi_info(request: Request, name: str = "", version: str = ""):
        _guard(request)
        from src.sandbox import pypi_client
        try:
            return await asyncio.to_thread(pypi_client.info_for_page, name, version or None)
        except pypi_client.PyPIError as exc:
            raise HTTPException(exc.status, str(exc))

    return router
