"""/api/studio/library* for Studio > Animation library (list, organise, item JSON, duplicate, Trash / restore).
Storage and rules: src/studio/library.py. Owner-scoped: every item is the caller's (chats / projects checked
by owner)."""
from __future__ import annotations

import asyncio
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from core.deps import is_delegated_credential, owner_of
from core.request_body import json_object


def setup_studio_routes() -> APIRouter:
    from src.studio import library as SL
    from src.gallery.visual_library import LibraryError
    from src.gallery.visuals import VisualError
    router = APIRouter(prefix="/api/studio", tags=["studio"])

    async def _call(fn, *a, **kw):
        try:
            return await asyncio.to_thread(fn, *a, **kw)
        except (SL.StudioError, LibraryError) as exc:
            raise HTTPException(getattr(exc, "status", 400), str(exc))
        except (VisualError, ValueError) as exc:
            raise HTTPException(getattr(exc, "status", 400), str(exc))

    def _author(request: Request) -> str:
        return "agent" if is_delegated_credential(request) else "user"

    @router.get("/library")
    async def library(request: Request, q: str = "", kind: str = "", folder: str = "", unfiled: bool = False,
                      tag: str = "", collection: str = "", builtins: bool = True):
        owner = owner_of(request)
        return await _call(SL.items, owner, query=q, kind=kind, folder="" if unfiled else (folder or None),
                           tag=tag, collection=collection, builtins=builtins)

    @router.get("/library/trash")
    async def trash(request: Request):
        return {"items": await _call(SL.deleted, owner_of(request))}

    @router.get("/library/preview")
    async def preview(request: Request, ref: str, style: str = "", bones: bool = False, anim: bool = True,
                      theme: str = "dark"):
        """An item's preview picture (poster, still, clip loop, face, waveform), cached."""
        from fastapi.responses import Response
        from src.studio import previews as SP
        owner = owner_of(request)
        try:
            data, media = await _call(SP.preview, owner, ref, style=style, bones=bones, anim=anim, theme=theme)
        except LookupError as exc:
            raise HTTPException(404, str(exc))
        return Response(data, media_type=media, headers={"Cache-Control": "private, max-age=300"})

    @router.get("/packs")
    async def packs(request: Request):
        from src.gallery import asset_packs as AP
        return await _call(AP.overview, owner_of(request))

    @router.post("/packs")
    async def packs_set(request: Request):
        from src.gallery import asset_packs as AP
        body = await json_object(request)
        styles = body.get("styles") or []
        items = body.get("items") or []
        if not isinstance(styles, list) or not isinstance(items, list):
            raise HTTPException(400, "styles / items: lists")
        try:
            return await asyncio.to_thread(AP.set_enabled, owner_of(request), styles=styles, items=items,
                                           enabled=body.get("enabled") is not False)
        except AP.PacksError as exc:
            raise HTTPException(exc.status, str(exc))

    def _ov():
        from src.studio import overview as OV
        return OV

    async def _ov_call(fn, *a, **kw):
        try:
            return await _call(fn, *a, **kw)
        except _ov().OverviewError as exc:
            raise HTTPException(exc.status, str(exc))

    @router.get("/library/overview")
    async def overview(request: Request, ref: str):
        return await _ov_call(_ov().overview, owner_of(request), ref)

    @router.get("/library/render")
    async def render(request: Request, ref: str, settings: str = "", theme: str = "dark", anim: bool = True):
        from fastapi.responses import Response
        OV = _ov()
        try:
            s = OV.clean_settings(settings)
            data, media = await _ov_call(OV.render, owner_of(request), ref, s, theme=theme, anim=anim)
        except LookupError as exc:
            raise HTTPException(404, str(exc))
        except OV.OverviewError as exc:
            raise HTTPException(exc.status, str(exc))
        return Response(data, media_type=media, headers={"Cache-Control": "private, max-age=300"})

    @router.get("/library/checks")
    async def checks(request: Request, ref: str):
        return await _ov_call(_ov().checks, owner_of(request), ref)

    @router.post("/library/apply")
    async def apply(request: Request):
        body = await json_object(request)
        row = await _ov_call(_ov().apply, owner_of(request), str(body.get("ref") or ""), body.get("settings"),
                             copy_as=body.get("copy") is True, name=str(body.get("name") or ""),
                             author=_author(request))
        return {"ok": True, "item": row}

    @router.post("/library/chip")
    async def chip(request: Request):
        body = await json_object(request)
        return {"ok": True, "chip": await _ov_call(_ov().chip, owner_of(request), str(body.get("ref") or ""),
                                                   body.get("settings"))}

    @router.get("/library/item")
    async def item(request: Request, ref: str):
        return await _call(SL.get_data, owner_of(request), ref)

    @router.post("/library/item")
    async def save_item(request: Request):
        body = await json_object(request)
        row = await _call(SL.save_data, owner_of(request), str(body.get("kind") or ""), body.get("data"),
                          rename_from=str(body.get("rename_from") or ""), author=_author(request))
        return {"ok": True, "item": row}

    @router.post("/library/organise")
    async def organise(request: Request):
        body: Dict[str, Any] = await json_object(request)
        refs = body.get("refs") if isinstance(body.get("refs"), list) else [body.get("ref")]
        rows = await _call(SL.organise, owner_of(request), refs, folder=body.get("folder"), tags=body.get("tags"),
                           add_tags=body.get("add_tags"), remove_tags=body.get("remove_tags"),
                           collection=body.get("collection"), remove_collection=body.get("remove_collection"))
        return {"ok": True, "items": rows}

    @router.post("/library/folders")
    async def folders(request: Request):
        body = await json_object(request)
        return {"ok": True, "folders": await _call(SL.add_folder, owner_of(request), body.get("name"))}

    @router.post("/library/collections")
    async def collections(request: Request):
        body = await json_object(request)
        return {"ok": True, "collections": await _call(SL.add_collection, owner_of(request), body.get("name"))}

    @router.post("/library/duplicate")
    async def duplicate(request: Request):
        body = await json_object(request)
        row = await _call(SL.duplicate, owner_of(request), str(body.get("ref") or ""),
                          name=str(body.get("name") or ""), author=_author(request))
        return {"ok": True, "item": row}

    @router.post("/library/delete")
    async def delete(request: Request):
        body = await json_object(request)
        return {"ok": True, **await _call(SL.delete, owner_of(request), str(body.get("ref") or ""))}

    @router.post("/library/restore")
    async def restore(request: Request):
        body = await json_object(request)
        return {"ok": True, **await _call(SL.restore, owner_of(request), str(body.get("ref") or ""),
                                          token=str(body.get("token") or ""),
                                          page_id=str(body.get("page_id") or ""))}

    return router
