"""Saved looks + saved visual templates API (Gallery Create "Looks" / "My templates", Gallery item "Save as
template", Visuals default look). Storage: src/gallery/visual_library.py. Registered before
setup_visuals_routes (its ``/api/visuals/{image_id}`` would catch these paths)."""
from __future__ import annotations

import asyncio
import json
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from core.deps import is_delegated_credential, owner_of
from core.request_body import json_object


def _http(exc: Exception) -> HTTPException:
    return HTTPException(getattr(exc, "status", 400), str(exc))


def _kind(path_kind: str) -> str:
    return "look" if path_kind == "looks" else "template"


def setup_visual_library_routes() -> APIRouter:
    from src.gallery import visual_library as VL
    from src.gallery.visuals import VisualError
    router = APIRouter(tags=["visuals"])

    async def _call(fn, *a, **kw):
        try:
            return await asyncio.to_thread(fn, *a, **kw)
        except VL.LibraryError as exc:
            raise _http(exc)
        except VisualError as exc:
            raise HTTPException(400, str(exc))

    @router.get("/api/visuals/looks")
    async def list_looks(request: Request):
        from src.gallery.visuals import saved_looks as LK
        owner = owner_of(request)
        looks = await _call(VL.list_items, owner, "look")
        default = await _call(VL.default_look_name, owner)
        gone = await _call(VL.deleted, owner, "look")
        return {"looks": looks, "default": default, "schema": LK.schema(),
                "deleted": [{"name": g["name"], "page_id": g["page_id"]} for g in gone[:20]]}

    @router.post("/api/visuals/looks")
    async def save_look(request: Request):
        owner = owner_of(request)
        data = await json_object(request)
        look = data.get("look")
        if not isinstance(look, dict):
            raise HTTPException(400, "look must be an object")
        if data.get("default") is True:
            look = {**look, "default": True}
        author = "agent" if is_delegated_credential(request) else "user"
        saved = await _call(VL.save, owner, "look", look, author=author,
                            rename_from=str(data.get("rename_from") or "") or None)
        return {"ok": True, "look": saved}

    @router.post("/api/visuals/looks/surprise")
    async def surprise_look(request: Request):
        from src.gallery.visuals import look_parts as LP
        owner_of(request)
        data = await json_object(request, required=False) or {}
        seed = data.get("seed")
        base = str(data.get("base") or "") or None
        checks = data.get("checks") if data.get("checks") in ("off", False) or isinstance(data.get("checks"), dict) \
            else None
        return {"parts": await _call(LP.surprise, int(seed) if isinstance(seed, (int, float)) else None, base,
                                     checks)}

    @router.post("/api/visuals/looks/variations")
    async def look_variations(request: Request):
        from src.constants import VISUAL_LOOK_VARIATIONS
        from src.gallery.visuals import look_parts as LP
        owner_of(request)
        data = await json_object(request)
        parts = data.get("parts") if isinstance(data.get("parts"), dict) else {}
        n = max(1, min(VISUAL_LOOK_VARIATIONS, int(data.get("count") or VISUAL_LOOK_VARIATIONS)))
        return {"variations": await _call(LP.variations, parts, n, int(data.get("seed") or 0))}

    @router.post("/api/visuals/looks/swatches")
    async def look_swatches(request: Request):
        from src.gallery.visuals import saved_looks as LK
        owner_of(request)
        data = await json_object(request, required=False) or {}
        return {"swatches": await _call(LK.swatches, data.get("parts"), str(data.get("theme") or "dark"))}

    @router.post("/api/visuals/looks/default")
    async def default_look(request: Request):
        owner = owner_of(request)
        data = await json_object(request)
        name = await _call(VL.set_default_look, owner, str(data.get("name") or "") or None)
        return {"ok": True, "default": name}

    @router.get("/api/visuals/saved")
    async def list_saved(request: Request):
        owner = owner_of(request)
        items = await _call(VL.list_items, owner, "template")
        gone = await _call(VL.deleted, owner, "template")
        return {"templates": items, "deleted": [{"name": g["name"], "page_id": g["page_id"]} for g in gone[:20]]}

    @router.get("/api/visuals/saved/{name}")
    async def get_saved(request: Request, name: str):
        item = await _call(VL.get, owner_of(request), "template", name)
        if item is None:
            raise HTTPException(404, "Template not found")
        return item

    @router.post("/api/visuals/saved")
    async def save_saved(request: Request):
        owner = owner_of(request)
        data = await json_object(request)
        name = str(data.get("name") or "").strip()
        if data.get("image_id"):
            spec = await _call(VL.spec_of_image, owner, str(data["image_id"]))
        elif isinstance(data.get("spec"), dict):
            spec = data["spec"]
        else:
            raise HTTPException(400, "image_id or spec is required")
        tpl = await _call(VL.make_template, name, spec, data.get("slots"), str(data.get("description") or ""))
        author = "agent" if is_delegated_credential(request) else "user"
        saved = await _call(VL.save, owner, "template", tpl, author=author,
                            rename_from=str(data.get("rename_from") or "") or None)
        return {"ok": True, "template": saved}

    @router.delete("/api/visuals/{path_kind}/{name}")
    async def delete_item(request: Request, path_kind: str, name: str):
        if path_kind not in ("looks", "saved"):
            raise HTTPException(404, "Not found")
        gone = await _call(VL.delete, owner_of(request), _kind(path_kind), name)
        return {"ok": True, **gone}

    @router.post("/api/visuals/{path_kind}/{name}/restore")
    async def restore_item(request: Request, path_kind: str, name: str):
        if path_kind not in ("looks", "saved"):
            raise HTTPException(404, "Not found")
        data = await json_object(request, required=False)
        back = await _call(VL.restore, owner_of(request), _kind(path_kind), name,
                           page_id=str((data or {}).get("page_id") or "") or None)
        return {"ok": True, "item": back}

    def _filled(owner, name: str, data: Dict[str, Any]):
        tpl = VL.get(owner, "template", name)
        if tpl is None:
            raise VL.LibraryError("Template not found", 404)
        kind, fields = VL.fill(tpl, data.get("fields") or {})
        for key in ("theme", "style", "look"):
            if data.get(key):
                fields[key] = data[key]
        return tpl, kind, fields

    @router.post("/api/visuals/saved/{name}/preview")
    async def preview_saved(request: Request, name: str):
        from src.constants import VISUAL_PREVIEW_SCALE
        from src.gallery.routes.visuals import _render_prepared
        from src.gallery.visuals.encode import MEDIA
        owner = owner_of(request)
        data = await json_object(request, required=False) or {}
        _tpl, kind, fields = await _call(_filled, owner, name, data)
        fmt = "webp" if str(data.get("fmt") or "").lower() == "webp" or data.get("still") else "png"
        v = await _call(_render_prepared, owner, kind, fields, fmt=fmt, scale=VISUAL_PREVIEW_SCALE,
                        embed_fonts=False)
        if data.get("still") and v.frames > 1:
            png = await _call(VL.still_png, v.raster, int(getattr(v, "poster_ms", 0) or 0))
            return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})
        return Response(v.raster, media_type=MEDIA[v.fmt],
                        headers={"X-Visual-Frames": str(v.frames), "X-Visual-Alt": json.dumps(v.alt)[1:-1][:400],
                                 "Cache-Control": "no-store"})

    @router.post("/api/visuals/saved/{name}/render")
    async def render_saved(request: Request, name: str):
        from src.tools.impl.visuals import render_and_save
        owner = owner_of(request)
        data = await json_object(request, required=False) or {}
        tpl, kind, fields = await _call(_filled, owner, name, data)
        out = await _call(render_and_save, kind, fields, owner=owner,
                          wiki_page=str(data.get("wiki_page") or "").strip(), fmt=tpl.get("format") or None,
                          caption_source=None if is_delegated_credential(request) else "app")
        out.pop("output", None)
        return {"ok": True, **out}

    @router.post("/api/visuals/still")
    async def visual_still(request: Request):
        """Poster frame (PNG) of a preview render; ``backdrop`` = over the sample photo (name straps)."""
        from src.constants import VISUAL_PREVIEW_SCALE
        from src.gallery.routes.visuals import _render_args, _render_prepared
        owner = owner_of(request)
        data = await json_object(request)
        template, fields = _render_args(data)
        v = await _call(_render_prepared, owner, template, fields, fmt="webp", scale=VISUAL_PREVIEW_SCALE,
                        embed_fonts=False)
        png = await _call(VL.still_png, v.raster, int(getattr(v, "poster_ms", 0) or 0), bool(data.get("backdrop")))
        return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})

    @router.get("/api/visuals/looks/backdrop")
    async def look_backdrop(request: Request, w: int = 640, h: int = 360):
        owner_of(request)
        png = await _call(VL.sample_backdrop, w, h)
        return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})

    @router.post("/api/visuals/adjust/undo")
    async def adjust_undo(request: Request):
        from src.tools import list_forms
        data = await json_object(request)
        run = str(data.get("undo") or "")
        if not list_forms.undo_requested({"undo": run}):
            raise HTTPException(400, "undo: the run id from Apply")
        out = await asyncio.to_thread(list_forms.undo, owner_of(request), run)
        if out.get("error"):
            raise HTTPException(409, out["error"])
        return {"ok": True}

    @router.get("/api/visuals/{image_id}/adjust")
    async def adjust_get(request: Request, image_id: str):
        return await _call(VL.adjust_info, owner_of(request), image_id)


    @router.get("/api/visuals/{image_id}/slots")
    async def slot_candidates(request: Request, image_id: str):
        spec = await _call(VL.spec_of_image, owner_of(request), image_id)
        cands = VL.slot_candidates(spec.get("fields") or {})
        title = str((spec.get("fields") or {}).get("title") or spec.get("template") or "Template")
        return {"template": spec.get("template"), "name": title[:60], "candidates": cands}

    return router
