"""/api/visuals/autorig/* for the Gallery's Auto-rig editor: suggest joints for one of the owner's pictures,
play a test motion on the rig the joints make (not saved), save the rig (part pictures + check picture to
the Gallery, rig to the library). Joints are in the source picture's px."""
from __future__ import annotations

import asyncio
import base64
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from core.deps import owner_of
from core.request_body import json_object


def _picture(owner, body: Dict[str, Any]):
    from src.gallery import image_worker
    from src.gallery.visual_sources import _image_file, load_picture
    ref = str(body.get("image_id") or "").strip()
    path = _image_file(ref, owner) if ref else None
    if path is None:
        raise HTTPException(404, "No such picture of yours")
    try:
        return load_picture(path)[0]
    except image_worker.ImageFailed as exc:
        raise HTTPException(400, f"That picture could not be read ({exc})")


def _run(owner, body: Dict[str, Any], *, vision: bool):
    from src.gallery.visuals import autorig as A
    from src.gallery.visuals.schema import VisualError
    img = _picture(owner, body)
    reply = None
    if vision and body.get("joints") in (None, "", []):
        call = A.vision_caller(owner)
        if call is not None:
            from src.gallery.visual_import import _run_coro
            small = img.copy()
            small.thumbnail((768, 768))
            try:
                reply = _run_coro(call(A.png(small.convert("RGB")), str(body.get("kind") or "")))
            except Exception:  # noqa: BLE001
                reply = None
    try:
        res = A.auto_rig(img, name=str(body.get("name") or "Auto rig").strip()[:60] or "Auto rig",
                         kind=body.get("kind") or None, joints=body.get("joints") or None, vision_reply=reply,
                         facing=body.get("facing") or None)
    except VisualError as exc:
        raise HTTPException(400, str(exc))
    return img, res


def _public(img, res) -> Dict[str, Any]:
    from src.gallery.visuals import autorig as A
    from src.gallery.visuals.rigs import STD
    return {"kind": res["kind"], "facing": "left" if res["mirrored"] else "right", "joints": A.source_joints(res),
            "size": list(img.size), "notes": res["notes"], "parts": len(res["rig"]["parts"]),
            "names": list(A.PARENTS.get(res["kind"]) or STD), "all_names": list(STD)}


def setup_autorig_routes() -> APIRouter:
    router = APIRouter(prefix="/api/visuals/autorig", tags=["gallery"])

    @router.post("/suggest")
    async def suggest(request: Request):
        body = await json_object(request)
        owner = owner_of(request)
        img, res = await asyncio.to_thread(_run, owner, body, vision=body.get("vision", True) is not False)
        return _public(img, res)

    @router.post("/preview")
    async def preview(request: Request):
        """A test motion on the rig these joints make: {image: data URL (animated WebP), notes}."""
        body = await json_object(request)
        owner = owner_of(request)

        def work():
            from src.gallery.visuals import recipes as R
            from src.gallery.visuals import scene as S
            img, res = _run(owner, body, vision=False)
            clip = str(body.get("motion") or ("gallop" if res["kind"] == "quadruped" else "walk"))
            fields = {"recipe": "cutout", "width": 640, "height": 360, "fps": 12, "scenery": "plain",
                      "characters": [{"id": "a", "rig": res["rig"], "at": "left"}],
                      "beats": [{"who": "a", "do": clip, "to": "right", "length": 3}],
                      "_images": {"atlas": res["atlas"]}}
            spec, notes = R.to_scene("cutout", fields)
            out = S.render_scene(spec, images=spec.get("_images"), fmt="webp", quality="draft", lossy=True)
            return out.data, notes + res["notes"]
        try:
            data, notes = await asyncio.to_thread(work)
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"image": "data:image/webp;base64," + base64.b64encode(data).decode("ascii"), "notes": notes}

    @router.post("/save")
    async def save(request: Request):
        body = await json_object(request)
        owner = owner_of(request)
        name = str(body.get("name") or "").strip()
        if not name:
            raise HTTPException(400, "Give the rig a name")

        def work():
            from src.gallery.visuals import autorig as A
            from src.tools.impl.cutout_extras import _save_rig
            img, res = _run(owner, {**body, "name": name}, vision=False)
            row = _save_rig(owner, None, res, name, A.png(A.overlay(img, res)))
            return {**_public(img, res), **row}
        try:
            return await asyncio.to_thread(work)
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    return router
