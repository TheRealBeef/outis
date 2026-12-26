"""Gallery "Create" API (templates, preview, save, fill, export)."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from core.deps import is_delegated_credential, require_privilege, owner_of
from core.request_body import json_object

logger = logging.getLogger(__name__)

_SVG_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; font-src data:; sandbox",
    "Cache-Control": "no-store",
}

GPT_IMAGE_SIZES = ("1024x1024", "1024x1536", "1536x1024", "auto")
DALLE3_SIZES = ("1024x1024", "1024x1792", "1792x1024")
DIFFUSION_SIZES = ("512x512", "768x768", "1024x1024", "1024x768", "768x1024", "1280x720", "720x1280")
IMAGE_QUALITIES = ("low", "medium", "high", "auto")
DALLE3_STYLES = ("vivid", "natural")
_RUNNING: set = set()


def _render_args(data: Dict[str, Any]):
    template = str(data.get("template") or "").strip()
    if not template:
        raise HTTPException(400, "template is required")
    fields = data.get("fields") or {}
    if not isinstance(fields, dict):
        raise HTTPException(400, "fields must be an object")
    fields = dict(fields)
    for key in ("theme", "style"):
        if data.get(key):
            fields[key] = data[key]
    return template, fields


def _render_prepared(owner, template: str, fields: Dict[str, Any], **kw):
    """Data refs / entity vCards resolved for the owner, then render."""
    from src.gallery.visuals import render
    from src.gallery.visual_sources import prepare
    render_fields, _stored, _note = prepare(template, fields, owner=owner)
    return render(template, render_fields, **kw)


def _sfx_notes(owner, fields: Dict[str, Any]) -> list:
    """A note per sounds[i].sfx that is neither bundled nor the owner's (edit_video would refuse it later; the
    preview plays no sound, so it would pass silently)."""
    from src.gallery import sfx as SFX
    rows = fields.get("sounds") if isinstance(fields, dict) else None
    if not isinstance(rows, list) or not rows:
        return []
    out = []
    for i, r in enumerate(rows[:50]):
        name = r.get("sfx") if isinstance(r, dict) else None
        if not isinstance(name, str) or not name.strip():
            continue
        try:
            SFX.resolve(owner, name.strip())
        except SFX.SfxError as exc:
            out.append(f"sounds[{i}]: {str(exc).split(' (find_cuts')[0]} (add it under Studio > Animation library sounds)")
        except Exception:  # noqa: BLE001
            continue
    return out


def _preview_notes(v) -> list:
    """Render notes + near-miss field names, deduped and capped, for the Studio preview."""
    from src.constants import VISUAL_PREVIEW_NOTE_CHARS, VISUAL_PREVIEW_NOTES_MAX
    raw = [str(n).strip() for n in (getattr(v, "notes", None) or []) if str(n).strip()]
    raw += [f"{k.split(';')[0]} is not a field{k[len(k.split(';')[0]):]}"
            for k in (getattr(v, "ignored", None) or []) if "did you mean" in str(k)]
    out = []
    for n in dict.fromkeys(raw):
        out.append(n if len(n) <= VISUAL_PREVIEW_NOTE_CHARS else n[:VISUAL_PREVIEW_NOTE_CHARS - 3].rstrip() + "...")
    return out[:VISUAL_PREVIEW_NOTES_MAX]


def _vector_export(owner, template: str, fields: Dict[str, Any], kind: str):
    """(Vector | None, reasons) of a saved visual's spec (vector.from_request)."""
    from src.gallery.visual_sources import prepare
    from src.gallery.visuals import vector as VEC
    render_fields, _stored, _note = prepare(template, fields, owner=owner)
    return VEC.from_request(template, render_fields, kind=kind)


def _own_visual_row(image_id: str, owner):
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == image_id, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        if row is not None:
            db.expunge(row)
    spec = vault_gallery.read_spec(row) if row is not None else None
    if row is None or spec is None:
        raise HTTPException(404, "Visual not found")
    return row, spec


def image_backend(owner) -> Dict[str, Any]:
    """Image role's model and its options."""
    from src.models.image_model_ids import model_id_leaf
    from src.settings.store import load_settings
    settings = load_settings()
    out: Dict[str, Any] = {"enabled": bool(settings.get("image_gen_enabled", False)), "available": False,
                           "model": "", "kind": "", "sizes": [], "free_size": False, "qualities": [],
                           "quality": str(settings.get("image_quality") or "medium"),
                           "styles": [], "seed": False, "settings_tab": "roles"}
    model = ""
    try:
        from src.models.endpoints import resolve_role_route
        route = resolve_role_route("image", owner=owner)
        if route:
            model = route[1]
    except Exception:
        route = None
    model = model or str(settings.get("image_model") or "").strip()
    if not model:
        try:
            from core.database import ModelEndpoint, SessionLocal
            from core.deps import owner_filter
            with SessionLocal() as db:
                q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True,  # noqa: E712
                                                   ModelEndpoint.model_type == "image")
                if owner:
                    q = owner_filter(q, ModelEndpoint, owner)
                ep = q.first()
                if ep is not None:
                    model = "auto"
                    out["endpoint"] = ep.name if hasattr(ep, "name") else ""
        except Exception:
            pass
    if not model:
        return out
    out["available"] = True
    out["model"] = model
    leaf = model_id_leaf(model).lower() if model != "auto" else ""
    if leaf.startswith("gpt-image") or (leaf.startswith("gpt-") and "-image" in leaf):
        out.update(kind="gpt-image", sizes=list(GPT_IMAGE_SIZES), qualities=list(IMAGE_QUALITIES))
    elif leaf.startswith("dall-e"):
        out.update(kind="dall-e", sizes=list(DALLE3_SIZES))
        if leaf.startswith("dall-e-3"):
            out["styles"] = list(DALLE3_STYLES)
    else:
        out.update(kind="diffusion", sizes=list(DIFFUSION_SIZES), free_size=True, qualities=list(IMAGE_QUALITIES),
                   seed=True)
    return out


_FILL_SYSTEM = (
    "You fill in the fields of a chart, diagram or card template from the user's description. "
    "Answer with ONE JSON object of the template's fields and nothing else (no prose, no code fence). "
    "Use only facts and numbers the description gives; keep labels short. Leave out fields you have nothing for. "
    "Do not set theme or style (templates: nor width or font). A scene or svg: answer with the whole updated "
    "object (every element or frame, changed or not)."
)


async def _fill_fields(owner, template: str, description: str, current: Optional[Dict[str, Any]]):
    from src.constants import (VISUAL_FILL_FREE_CURRENT_CHARS, VISUAL_FILL_FREE_MAX_TOKENS, VISUAL_FILL_MAX_TOKENS,
                               VISUAL_FILL_TIMEOUT_SECONDS)
    from src.models.endpoints import resolve_endpoint
    from src.models.llm_core import helper_call_kwargs, llm_call_async
    from src.research.synth import parse_json
    from src.models.text_helpers import strip_helper_reply
    from src.gallery.visuals import VisualError, describe, free_kind, validate_any
    from src.gallery.visuals.catalog import EXAMPLES
    from src.gallery.visuals.schema import resolve_template

    free = free_kind(template)
    name = free or resolve_template(template).name
    url, model, headers = resolve_endpoint("utility", owner=owner)
    if not url:
        url, model, headers = resolve_endpoint("default", owner=owner)
    if not url or not model:
        return {"ok": False, "error": "No utility model is set. Pick one in Settings > Roles.",
                "settings_tab": "roles"}
    ref = describe(name)
    example = json.dumps(EXAMPLES.get(name, {}), ensure_ascii=False) if not free else "(see the reference)"
    cap = VISUAL_FILL_FREE_CURRENT_CHARS if free else 3000
    user = (f"Template:\n{ref}\n\nExample of the JSON shape (not the content):\n{example}\n\n"
            + (f"Current fields (keep what the description does not change):\n"
               f"{json.dumps(current, ensure_ascii=False)[:cap]}\n\n" if current else "")
            + f"Description:\n{description}")
    messages = [{"role": "system", "content": _FILL_SYSTEM}, {"role": "user", "content": user}]
    last_error = ""
    for _attempt in range(2):
        try:
            raw = strip_helper_reply(await llm_call_async(
                url=url, model=model, messages=messages, headers=headers, temperature=0.2,
                timeout=VISUAL_FILL_TIMEOUT_SECONDS,
                **helper_call_kwargs(VISUAL_FILL_FREE_MAX_TOKENS if free else VISUAL_FILL_MAX_TOKENS)))
        except Exception as exc:
            return {"ok": False, "error": f"The model call failed: {exc}"}
        fields = parse_json(raw or "")
        if isinstance(fields, dict) and isinstance(fields.get("fields"), dict):
            fields = fields["fields"]
        if not isinstance(fields, dict):
            last_error = "The reply was not a JSON object."
        else:
            drop = ("theme", "style", "type", "template") + (() if free else ("width", "font"))
            fields = {k: v for k, v in fields.items() if k not in drop}
            try:
                validate_any(name, fields)
                return {"ok": True, "fields": fields, "model": model}
            except VisualError as exc:
                last_error = str(exc)
        messages = messages + [{"role": "assistant", "content": str(raw or "")[:4000]},
                               {"role": "user", "content": f"That did not validate:\n{last_error[:2000]}\n"
                                                           "Answer with the corrected JSON object only."}]
    return {"ok": False, "error": f"The model's fields did not validate: {last_error[:600]}"}


def setup_visuals_routes() -> APIRouter:
    router = APIRouter(tags=["visuals"])

    @router.get("/api/visuals/templates")
    async def visual_templates(request: Request, template: str = ""):
        from src.gallery.visuals import VisualError, catalog
        try:
            out = catalog(template or None)
        except VisualError as exc:
            raise HTTPException(404, str(exc))
        from src.gallery.visuals.catalog import with_saved_rigs
        from src.gallery.visuals.cards import with_saved_cards
        out = await asyncio.to_thread(with_saved_rigs, out, owner_of(request))
        return await asyncio.to_thread(with_saved_cards, out, owner_of(request))

    @router.get("/api/visuals/image-backend")
    async def visual_image_backend(request: Request):
        return await asyncio.to_thread(image_backend, owner_of(request))

    @router.post("/api/visuals/preview")
    async def visual_preview(request: Request):
        from src.constants import VISUAL_PREVIEW_SCALE
        from src.gallery.visuals import VisualError, free_kind
        owner_of(request)
        data = await json_object(request)
        template, fields = _render_args(data)
        fmt = str(data.get("fmt") or "").lower()
        fmt = "webp" if free_kind(template) else (fmt if fmt in ("png", "webp") else "svg")
        try:
            v = await asyncio.to_thread(_render_prepared, owner_of(request), template, fields, fmt=fmt,
                                        scale=VISUAL_PREVIEW_SCALE, embed_fonts=False)
        except VisualError as exc:
            raise HTTPException(400, str(exc))
        headers = {"X-Visual-Width": str(v.width), "X-Visual-Height": str(v.height),
                   "X-Visual-Alt": json.dumps(v.alt)[1:-1][:400]}
        notes = _sfx_notes(owner_of(request), fields) + _preview_notes(v)
        if notes:
            headers["X-Visual-Notes"] = json.dumps(notes)  # ASCII-escaped JSON list
        if fmt != "svg":
            from src.gallery.visuals.encode import MEDIA
            return Response(v.raster, media_type=MEDIA[v.fmt], headers={**headers, "X-Visual-Frames": str(v.frames),
                                                                         "Cache-Control": "no-store"})
        return Response(v.svg, media_type="image/svg+xml", headers={**headers, **_SVG_HEADERS})

    @router.post("/api/visuals")
    async def visual_save(request: Request):
        from src.tools.impl.visuals import render_and_save
        from src.vault.store import VaultError
        from src.gallery.visuals import VisualError
        user = owner_of(request)
        data = await json_object(request)
        template, fields = _render_args(data)
        album_id = data.get("album_id") or None
        if album_id:
            from core.database import GalleryAlbum, SessionLocal
            with SessionLocal() as db:
                q = db.query(GalleryAlbum).filter(GalleryAlbum.id == str(album_id))
                q = q.filter(GalleryAlbum.owner == user) if user else q.filter(GalleryAlbum.owner.is_(None))
                if q.first() is None:
                    raise HTTPException(404, "Album not found")
        try:
            out = await asyncio.to_thread(
                render_and_save, template, fields, owner=user, wiki_page=str(data.get("wiki_page") or "").strip(),
                replace_id=str(data.get("replace_id") or "").strip(), name=str(data.get("name") or "").strip()[:80],
                album_id=album_id, fmt=data.get("format") or None,
                quality="draft" if data.get("quality") == "draft" else "final",
                # API token writes stay untrusted.
                caption_source=None if is_delegated_credential(request) else "app")
        except VisualError as exc:
            raise HTTPException(400, str(exc))
        except LookupError:
            raise HTTPException(404, "Visual not found")
        except VaultError as exc:
            raise HTTPException(400, str(exc))
        out.pop("output", None)
        return {"ok": True, **out}

    @router.post("/api/visuals/fill")
    async def visual_fill(request: Request):
        from src.constants import VISUAL_FILL_DESCRIPTION_CHARS
        from src.gallery.visuals import VisualError
        user = owner_of(request)
        data = await json_object(request)
        description = str(data.get("description") or "").strip()
        if not description:
            raise HTTPException(400, "Describe what the visual should show")
        current = data.get("fields") if isinstance(data.get("fields"), dict) else None
        try:
            return await _fill_fields(user, str(data.get("template") or ""), description[:VISUAL_FILL_DESCRIPTION_CHARS],
                                      current)
        except VisualError as exc:
            raise HTTPException(400, str(exc))

    @router.get("/api/visuals/{image_id}")
    async def visual_spec(request: Request, image_id: str):
        user = owner_of(request)
        row, spec = await asyncio.to_thread(_own_visual_row, image_id, user)
        return {"id": row.id, "vault_path": row.vault_path, "spec": spec}

    @router.get("/api/visuals/{image_id}/export")
    async def visual_export(request: Request, image_id: str, fmt: str = "svg", theme: str = "", style: str = ""):
        from src.constants import VISUAL_PNG_SCALE
        from src.gallery.visuals import VisualError, free_kind
        from src.gallery.visuals.encode import MEDIA
        user = owner_of(request)
        row, spec = await asyncio.to_thread(_own_visual_row, image_id, user)
        fields = dict(spec.get("fields") or {})
        fields["theme"] = theme or spec.get("theme") or "dark"
        fields["style"] = style or spec.get("style") or "classic"
        stem = (row.vault_path or "visual").rsplit("/", 1)[-1].rsplit(".", 1)[0]
        safe = "".join(ch if ch.isalnum() or ch in " ._-" else "_" for ch in stem)[:80] or "visual"
        want = fmt.lower()
        if want in ("svg", "lottie", "json"):
            vkind = "svg" if want == "svg" else "lottie"
            try:
                vec, why = await asyncio.to_thread(_vector_export, user, spec["template"], fields, vkind)
            except VisualError as exc:
                raise HTTPException(400, str(exc))
            if vec is not None:
                ext, media = ("svg", "image/svg+xml") if vkind == "svg" else ("json", "application/json")
                left = [n for n in vec.notes if n.startswith("Lottie players do not draw")] if vkind == "lottie" else []
                return Response(vec.data, media_type=media, headers={
                    "Content-Disposition": f'attachment; filename="{safe}.{ext}"',
                    **({"X-Outis-Export-Note": left[0].encode("ascii", "replace").decode()[:900]} if left else {}),
                    **(_SVG_HEADERS if vkind == "svg" else {"X-Content-Type-Options": "nosniff",
                                                           "Cache-Control": "no-store"})})
            if vkind == "lottie":
                raise HTTPException(400, "Lottie export needs an animation drawn only from shapes and text: "
                                    + "; ".join(why))
        kind = fmt.lower() if fmt.lower() in ("png", "webp") else "svg"
        if (kind == "webp" and not theme and not style
                and str(row.vault_path or "").lower().endswith(".svg")):
            from core.file_response import conditional_file_response
            from src.gallery import visual_raster
            try:
                out = await asyncio.to_thread(visual_raster.webp, user, spec, row.file_hash or row.id)
            except (ValueError, VisualError) as exc:
                raise HTTPException(400, str(exc))
            return conditional_file_response(request, out, "image/webp", {
                "Content-Disposition": f'attachment; filename="{safe}.webp"',
                "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache"})
        if kind == "svg" and free_kind(spec["template"]):
            kind = "webp"
        try:
            v = await asyncio.to_thread(_render_prepared, user, spec["template"], fields, fmt=kind,
                                        scale=VISUAL_PNG_SCALE, embed_fonts=True)
        except VisualError as exc:
            raise HTTPException(400, str(exc))
        disp = {"Content-Disposition": f'attachment; filename="{safe}.{kind}"'}
        if kind != "svg":
            return Response(v.raster, media_type=MEDIA[v.fmt], headers={**disp, "Cache-Control": "no-store"})
        return Response(v.svg, media_type="image/svg+xml", headers={**disp, **_SVG_HEADERS})

    @router.post("/api/visuals/{image_id}/final")
    async def visual_render_final(request: Request, image_id: str):
        """Render final of a draft (chat card / Gallery tile): full size and fps, in place; the draft to the Trash,
        ``undo`` puts it back (/api/visuals/adjust/undo)."""
        from src.gallery.visuals import VisualError
        from src.tools.impl.visuals import render_and_save
        from src.vault.store import VaultError
        user = owner_of(request)
        row, spec = await asyncio.to_thread(_own_visual_row, image_id, user)
        fields = dict(spec.get("fields") or {})
        fields.setdefault("theme", spec.get("theme") or "dark")
        fields.setdefault("style", spec.get("style") or "classic")
        made = spec.get("made_by") if isinstance(spec.get("made_by"), dict) else {}
        made_by = {**{k: v for k, v in made.items() if k != "at"}, "route": made.get("route") or "render_final"}
        try:
            out = await asyncio.to_thread(
                render_and_save, spec["template"], fields, owner=user, replace_id=image_id, keep_previous=True,
                quality="final", made_by=made_by,
                caption_source=None if is_delegated_credential(request) else "app")
        except VisualError as exc:
            raise HTTPException(400, str(exc))
        except LookupError:
            raise HTTPException(404, "Visual not found")
        except VaultError as exc:
            raise HTTPException(400, str(exc))
        out.pop("output", None)
        out.pop("images", None)
        return {"ok": True, **out}

    @router.post("/api/gallery/generate")
    async def gallery_generate(request: Request):
        from src.agent.ai_interaction import do_generate_image
        require_privilege(request, "can_generate_images")
        user = owner_of(request)
        data = await json_object(request)
        prompt = str(data.get("prompt") or "").strip()
        if not prompt:
            raise HTTPException(400, "Describe the image")
        backend = await asyncio.to_thread(image_backend, user)
        if not backend["enabled"]:
            raise HTTPException(403, "Image generation is turned off.")
        if not backend["available"]:
            return {"ok": False, "error": "No image model is set. Pick one for the Image role in Settings > Roles.", "settings_tab": "roles"}
        args: Dict[str, Any] = {"prompt": prompt[:4000]}
        size = str(data.get("size") or "").strip()
        if size and (size in backend["sizes"] or (backend["free_size"] and _wxh(size))):
            args["size"] = size
        quality = str(data.get("quality") or "").strip().lower()
        if quality and quality in backend["qualities"]:
            args["quality"] = quality
        style = str(data.get("style") or "").strip().lower()
        if style and style in backend["styles"]:
            args["style"] = style
        if backend["seed"] and data.get("seed") not in (None, ""):
            try:
                args["seed"] = int(data["seed"])
            except (TypeError, ValueError):
                raise HTTPException(400, "seed must be a whole number")
        result = await _generate_job(user, prompt, args, str(data.get("job_id") or ""), do_generate_image)
        if result.get("error") or not result.get("image_id"):
            return {"ok": False, "error": result.get("error") or "The image model returned no image."}
        return {"ok": True, "image_id": result["image_id"], "model": result.get("image_model"),
                "size": result.get("image_size"), "prompt": prompt, "vault_path": result.get("vault_path"),
                "image_url": result.get("image_url")}

    return router


async def _generate_job(user, prompt: str, args: Dict[str, Any], job_id: str, generate) -> Dict[str, Any]:
    """One ``image_gen`` status record (Running window) around the model call; the call runs on when the
    caller goes away, so a closed dialog still lands the picture in the Gallery."""
    import re
    import uuid
    from src.app import status as status_records
    from src.constants import IMAGE_GEN_STATUS_LABEL
    rid = job_id if re.fullmatch(r"[A-Za-z0-9_-]{6,64}", job_id or "") else uuid.uuid4().hex[:12]
    key = status_records.job_start("image_gen", rid, user, title=" ".join(prompt.split())[:80],
                                   base=IMAGE_GEN_STATUS_LABEL, href="#open=gallery")

    async def run() -> Dict[str, Any]:
        try:
            out = await generate(json.dumps(args), owner=user)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Image generation failed: %s", exc, exc_info=True)
            status_records.job_end(key, "failed", str(exc) or type(exc).__name__)
            return {"error": "Image generation failed. Try again, or check the Image role in Settings > Roles."}
        failed = bool(out.get("error") or not out.get("image_id"))
        status_records.job_end(key, "failed" if failed else "done",
                               str(out.get("error") or "The image model returned no image.") if failed else "")
        return out

    task = asyncio.ensure_future(run())
    _RUNNING.add(task)
    task.add_done_callback(_RUNNING.discard)
    return await asyncio.shield(task)


def _wxh(size: str) -> bool:
    parts = size.lower().split("x")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return False
    w, h = int(parts[0]), int(parts[1])
    return 64 <= w <= 4096 and 64 <= h <= 4096
