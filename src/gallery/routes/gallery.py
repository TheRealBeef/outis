"""Gallery routes: photo and AI image library, image editing proxies."""

from core.off_loop import off_loop
import asyncio
import os
import base64
import hashlib
import io
import logging
import re
import uuid
from pathlib import Path
from typing import Dict, Any, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from core.error_shape import server_error

from core.database import SessionLocal, GalleryImage, GalleryAlbum, ModelEndpoint, utc_iso
from core.database import Session as DbSession
from core.deps import get_current_user, owner_filter, require_privilege
from src.documents.upload_limits import (
    read_upload_limited, GALLERY_UPLOAD_MAX_BYTES, GALLERY_TRANSFORM_UPLOAD_MAX_BYTES,
)
from core.optional_deps import patch_realesrgan_torchvision_compat
from src.vault.gallery import image_url as _row_url
from src.gallery import image_worker
from src.constants import GALLERY_STYLE_TRANSFER_TIMEOUT_S, GALLERY_UPSCALE_TIMEOUT_S, GALLERY_VISION_TIMEOUT_S
from src.constants import GALLERY_DELETE_COPIES, GALLERY_ORIGIN_UPLOAD, GALLERY_UPLOAD_ORIGINS
from src.gallery import albums as gallery_albums

from src.gallery.routes.helpers import GalleryPatch, _extract_exif, _image_to_dict, _owner_filter, _human_size
from src.models.cache import image_model_cache
from core.request_body import json_object

logger = logging.getLogger(__name__)


def _failure_reason(exc: Exception, timeout_s: Optional[int] = None) -> str:
    """Short safe failure reason (no bodies): timeout / unreachable / type + first line."""
    import httpx
    if isinstance(exc, (httpx.TimeoutException, asyncio.TimeoutError, TimeoutError)):
        return f"timed out after {timeout_s}s" if timeout_s else "timed out"
    if isinstance(exc, (httpx.ConnectError, ConnectionError)):
        return "image server unreachable"
    first = (str(exc).strip().splitlines() or [""])[0][:160]
    return f"{type(exc).__name__}: {first}" if first else type(exc).__name__

_TAG_RUNS: Dict[str, Dict[str, Any]] = {}
_SAM_STATE = image_model_cache("sam")
_GROUNDING_STATE = image_model_cache("grounding")


def _b64_to_pil_image(image_b64: str, *, mode: str = "RGBA"):
    if not image_b64:
        raise HTTPException(400, "Missing image")
    if "," in image_b64 and image_b64.split(",", 1)[0].startswith("data:"):
        image_b64 = image_b64.split(",", 1)[1]
    try:
        from PIL import Image

        raw = base64.b64decode(image_b64)
        image_worker.check(raw)
        return Image.open(io.BytesIO(raw)).convert(mode)
    except HTTPException:
        raise
    except image_worker.ImageFailed as exc:
        raise image_worker.http_error(exc)
    except Exception as exc:
        raise HTTPException(400, "Invalid image") from exc


def _open_checked(raw: bytes, mode: str):
    """Decode editor upload only after image worker passed it (else 422 + X-Image-Failed)."""
    from PIL import Image
    try:
        image_worker.check(raw)
    except image_worker.ImageFailed as exc:
        raise image_worker.http_error(exc)
    return Image.open(io.BytesIO(raw)).convert(mode)


async def _aopen_checked(raw: bytes, mode: str):
    """``_open_checked`` off event loop (worker may wait IMAGE_WORKER_TIMEOUT_SECONDS)."""
    return await asyncio.to_thread(_open_checked, raw, mode)


def _pil_image_to_b64(img, *, fmt: str = "PNG") -> str:
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _load_sam_backend():
    from src.settings.specs import read
    model_id = read("image_mask_model")
    return _SAM_STATE.get_or_load(model_id, lambda: _build_sam(model_id))


def _build_sam(model_id):
    try:
        import torch
        from transformers import SamModel, SamProcessor
    except Exception as exc:
        raise HTTPException(
            501,
            "SAM mask tools are not installed. Install torch and transformers on the server.",
        ) from exc

    device = "cpu"
    try:
        if torch.cuda.is_available():
            device = "cuda"
        elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            device = "mps"
    except Exception:
        device = "cpu"

    try:
        processor = SamProcessor.from_pretrained(model_id)
        model = SamModel.from_pretrained(model_id)
        model.to(device)
        model.eval()
    except Exception as exc:
        raise server_error(f"Failed to load SAM model {model_id}", exc) from exc

    return {"torch": torch, "processor": processor, "model": model, "device": device, "model_id": model_id}


def sam_mask(image, *, box=None, points=None):
    """HTTPException 501 when the mask tools are not installed. Used by /api/image/mask and auto-rig part
    refinement."""
    pts = [[float(p["x"]), float(p["y"])] for p in (points or [])]
    labels = [int(p.get("label", 1)) for p in (points or [])]
    return _sam_predict(image, pts, labels, [float(v) for v in box] if box else None)[0]


def _sam_predict(image, input_points, input_labels, box):
    """(mask PIL L, backend, device): SAM for points / box (best mask: contains the click, not the whole image)."""
    from PIL import Image
    backend = _load_sam_backend()
    torch = backend["torch"]
    processor = backend["processor"]
    model = backend["model"]
    device = backend["device"]
    kwargs: Dict[str, Any] = {"return_tensors": "pt"}
    if input_points:
        kwargs["input_points"] = [input_points]
        kwargs["input_labels"] = [input_labels]
    if box:
        kwargs["input_boxes"] = [[box]]
    try:
        inputs = processor(image, **kwargs)
        model_inputs = _model_inputs_to_device(inputs, device, torch)
        with torch.no_grad():
            outputs = model(**model_inputs)
        masks = processor.image_processor.post_process_masks(
            outputs.pred_masks.detach().cpu(),
            inputs["original_sizes"].detach().cpu(),
            inputs["reshaped_input_sizes"].detach().cpu(),
        )
        mask_tensor = masks[0]
        while getattr(mask_tensor, "ndim", 0) > 3:
            mask_tensor = mask_tensor[0]
        if getattr(mask_tensor, "ndim", 0) == 3:
            scores = outputs.iou_scores.detach().cpu()[0]
            while getattr(scores, "ndim", 0) > 1:
                scores = scores[0]
            point_xy = None
            if input_points:
                try:
                    point_xy = (int(round(float(input_points[0][0]))), int(round(float(input_points[0][1]))))
                except Exception:
                    point_xy = None
            best_idx = 0
            best_rank = None
            total_px = max(1, int(mask_tensor.shape[-1]) * int(mask_tensor.shape[-2]))
            for i in range(int(mask_tensor.shape[0])):
                candidate = mask_tensor[i]
                area_ratio = float(candidate.sum().item()) / float(total_px)
                if area_ratio >= 0.985:
                    continue
                contains_click = True
                if point_xy:
                    px = max(0, min(int(candidate.shape[-1]) - 1, point_xy[0]))
                    py = max(0, min(int(candidate.shape[-2]) - 1, point_xy[1]))
                    contains_click = bool(candidate[py, px].item())
                if not contains_click:
                    continue
                score = float(scores[min(i, len(scores) - 1)].item()) if len(scores) else 0.0
                rank = score - (area_ratio * 0.35)
                if best_rank is None or rank > best_rank:
                    best_rank = rank
                    best_idx = i
            if best_rank is None and len(scores):
                best_idx = int(torch.argmax(scores).item())
            mask_tensor = mask_tensor[min(best_idx, mask_tensor.shape[0] - 1)]
        mask_array = (mask_tensor.numpy() > 0).astype("uint8") * 255
        mask_img = Image.fromarray(mask_array, mode="L")
        if mask_img.size != image.size:
            mask_img = mask_img.resize(image.size, Image.NEAREST)
        return mask_img, backend, device
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("smart_mask failed")
        raise server_error("SAM mask failed", exc) from exc


def _load_grounding_backend():
    from src.settings.specs import read
    model_id = read("image_grounding_model")
    return _GROUNDING_STATE.get_or_load(model_id, lambda: _build_grounding(model_id))


def _build_grounding(model_id):
    try:
        import torch
        from transformers import OwlViTForObjectDetection, OwlViTProcessor
    except Exception as exc:
        raise HTTPException(
            501,
            "Object mask tools are not installed. Install torch and transformers on the server.",
        ) from exc

    device = "cpu"
    try:
        if torch.cuda.is_available():
            device = "cuda"
        elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            device = "mps"
    except Exception:
        device = "cpu"

    try:
        processor = OwlViTProcessor.from_pretrained(model_id)
        model = OwlViTForObjectDetection.from_pretrained(model_id)
        model.to(device)
        model.eval()
    except Exception as exc:
        raise server_error(f"Failed to load object mask model {model_id}", exc) from exc

    return {"torch": torch, "processor": processor, "model": model, "device": device, "model_id": model_id}


def _model_input_to_device(value, device: str, torch):
    if not hasattr(value, "to"):
        return value
    if (
        device == "mps"
        and hasattr(torch, "float64")
        and getattr(value, "dtype", None) == torch.float64
    ):
        return value.to(device=device, dtype=torch.float32)
    return value.to(device)


def _model_inputs_to_device(inputs, device: str, torch) -> Dict[str, Any]:
    return {
        key: _model_input_to_device(value, device, torch)
        for key, value in inputs.items()
    }


def _ground_text_to_box(image, text: str, *, threshold: float = 0.05):
    query = (text or "").strip()
    if not query:
        raise HTTPException(400, "Missing object text")
    backend = _load_grounding_backend()
    torch = backend["torch"]
    processor = backend["processor"]
    model = backend["model"]
    device = backend["device"]

    labels = [query]
    if not query.lower().startswith(("a ", "an ", "the ")):
        labels.append(f"a photo of {query}")
    try:
        inputs = processor(text=[labels], images=image, return_tensors="pt")
        model_inputs = _model_inputs_to_device(inputs, device, torch)
        with torch.no_grad():
            outputs = model(**model_inputs)
        target_sizes = torch.tensor([[image.height, image.width]])
        if hasattr(processor, "post_process_object_detection"):
            results = processor.post_process_object_detection(
                outputs=outputs,
                target_sizes=target_sizes,
                threshold=float(threshold),
            )
        elif hasattr(processor, "post_process_grounded_object_detection"):
            results = processor.post_process_grounded_object_detection(
                outputs=outputs,
                target_sizes=target_sizes,
                threshold=float(threshold),
                text_labels=[labels],
            )
        else:
            raise HTTPException(500, "Installed Transformers does not expose OWL-ViT object detection post-processing")
        boxes = results[0].get("boxes")
        scores = results[0].get("scores")
        labels_idx = results[0].get("labels")
        text_labels = results[0].get("text_labels") or results[0].get("labels_text")
        if boxes is None or scores is None or len(boxes) == 0:
            raise HTTPException(404, f"No visible object matched '{query}'")
        idx = int(torch.argmax(scores).item())
        box = [float(v) for v in boxes[idx].detach().cpu().tolist()]
        label_idx = int(labels_idx[idx].detach().cpu().item()) if labels_idx is not None and len(labels_idx) else 0
        label = labels[min(label_idx, len(labels) - 1)]
        if text_labels and len(text_labels) > idx:
            label = str(text_labels[idx])
        return {
            "box": box,
            "score": float(scores[idx].detach().cpu().item()),
            "label": label,
            "model": backend["model_id"],
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("ground_text_to_box failed")
        raise server_error("Object mask failed", exc) from exc


def _current_user_is_admin(request: Request, user: str | None) -> bool:
    if not user:
        return False
    auth_mgr = getattr(request.app.state, "auth_manager", None)
    is_admin = getattr(auth_mgr, "is_admin", None)
    if not callable(is_admin):
        return False
    try:
        return bool(is_admin(user))
    except Exception:
        return False


def _normalize_image_endpoint_base(url: str) -> str:
    base = (url or "").strip().rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3].rstrip("/")
    return base


def _is_openai_api_base(url: str) -> bool:
    """True only for hostname exactly api.openai.com."""
    from urllib.parse import urlsplit
    try:
        candidate = url if "://" in url else f"https://{url}"
        return urlsplit(candidate).hostname == "api.openai.com"
    except Exception:
        return False


_GALLERY_ENDPOINT_PATHS = frozenset({
    "/images",
    "/images/edits",
    "/images/generations",
    "/images/harmonize",
    "/images/img2img",
    "/images/inpaint",
    "/images/upscale",
    "/images/variations",
    "/sdapi/v1/img2img",
})


def _join_checked_gallery_endpoint(base: str, path: str) -> str:
    """Append allow-listed gallery path suffix to validated base URL (no arbitrary splicing)."""
    if path not in _GALLERY_ENDPOINT_PATHS:
        raise ValueError(f"Unexpected gallery path: {path!r}")
    return base + path


def _visible_image_endpoint_query(db, owner: str | None):
    from core.deps import owner_filter
    q = db.query(ModelEndpoint).filter(
        ModelEndpoint.model_type == "image",
        ModelEndpoint.is_enabled == True,  # noqa: E712
    )
    return owner_filter(q, ModelEndpoint, owner)


def _first_visible_image_endpoint(db, owner: str | None):
    endpoints = _visible_image_endpoint_query(db, owner).all()
    if owner:
        for ep in endpoints:
            if getattr(ep, "owner", None) == owner:
                return ep
    return endpoints[0] if endpoints else None


def _visible_image_endpoint_for_base(db, base: str, owner: str | None, model: str = ""):
    import json
    target = _normalize_image_endpoint_base(base)
    if not target:
        return None
    fallback = None
    from core.deps import owner_filter
    from src.models.image_model_ids import looks_like_image_generation_model
    query = owner_filter(db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True), ModelEndpoint, owner)
    for ep in query.all():
        if getattr(ep, "model_type", None) != "image":
            configured = set()
            for field in ("cached_models", "pinned_models"):
                try:
                    values = getattr(ep, field, None) or []
                    values = json.loads(values) if isinstance(values, str) else values
                    configured.update(v for v in values if isinstance(v, str))
                except (TypeError, ValueError):
                    pass
            if model not in configured or not looks_like_image_generation_model(model):
                continue
        if _normalize_image_endpoint_base(getattr(ep, "base_url", "")) == target:
            if owner and getattr(ep, "owner", None) == owner:
                return ep
            if fallback is None:
                fallback = ep
    return fallback


async def _fetch_result_image_b64(url: str, endpoint_url: str) -> Optional[str]:
    """Fetch image URL from upstream response, base64 (None on non-200).  reply-picked URL: internet only unless on
    the endpoint's own host."""
    import base64
    import httpx
    from src.trust.url_safety import result_url_ok

    ok, reason = result_url_ok(
        url, endpoint_url=endpoint_url,
        block_private=os.getenv("IMAGE_BLOCK_PRIVATE_IPS", "false").lower() == "true",
    )
    if not ok:
        raise HTTPException(502, f"Upstream returned an unsafe image URL: {reason}")
    from src.constants import IMAGE_REMOTE_RESULT_MAX_BYTES
    async with httpx.AsyncClient(timeout=60) as c2:
        async with c2.stream("GET", url) as ir:
            if ir.status_code != 200:
                return None
            data = bytearray()
            async for chunk in ir.aiter_bytes():
                data.extend(chunk)
                if len(data) > IMAGE_REMOTE_RESULT_MAX_BYTES:
                    raise HTTPException(502, "Upstream image is too large")
            return base64.b64encode(bytes(data)).decode()


def _dedupe_wiki_copies(q, model):
    """Identical wiki copies (a note's own copy of a Gallery image) shown once: the row in a user album, else one
    with a built-in origin, else the shortest path (album folders make paths longer)."""
    from sqlalchemy import and_, exists, func, or_
    from sqlalchemy.orm import aliased
    from src.vault.gallery import WIKI_SOURCE
    other = aliased(model)

    def better(o_null, m_null):
        return and_(~o_null, m_null)

    def same(o_null, m_null):
        return or_(and_(o_null, m_null), and_(~o_null, ~m_null))
    oa, ma = other.album_id.is_(None), model.album_id.is_(None)
    oo, mo = other.origin.is_(None), model.origin.is_(None)
    shorter = or_(func.length(other.vault_path) < func.length(model.vault_path),
                  and_(func.length(other.vault_path) == func.length(model.vault_path), other.id < model.id))
    earlier = exists().where(and_(
        other.source == WIKI_SOURCE, other.is_active == True, other.file_hash == model.file_hash,  # noqa: E712
        other.id != model.id, or_(other.owner == model.owner, and_(other.owner.is_(None), model.owner.is_(None))),
        or_(better(oa, ma), and_(same(oa, ma), or_(better(oo, mo), and_(same(oo, mo), shorter))))))
    return q.filter(or_(model.source != WIKI_SOURCE, model.source.is_(None), model.file_hash.is_(None), ~earlier))


def setup_gallery_routes() -> APIRouter:
    router = APIRouter(tags=["gallery"])

    @router.post("/api/gallery/upload")
    async def gallery_upload(request: Request):
        """Upload image / video to wiki media folder; EXIF, dedup."""
        form = await request.form()
        file = form.get("file")
        if not file or not hasattr(file, 'filename'):
            raise HTTPException(400, "No file provided")

        user = get_current_user(request)
        album_id = form.get("album_id") or None
        origin = form.get("origin") if form.get("origin") in GALLERY_UPLOAD_ORIGINS else GALLERY_ORIGIN_UPLOAD
        content = await read_upload_limited(file, GALLERY_UPLOAD_MAX_BYTES, "Gallery upload")

        file_hash = hashlib.sha256(content).hexdigest()
        with SessionLocal() as db:
            if album_id:
                _album_or_http(db, album_id, user)

            # SECURITY: per-user dedup, else probe of others' uploads (leaks id+filename)
            _dup_q = db.query(GalleryImage).filter(
                GalleryImage.file_hash == file_hash,
                GalleryImage.is_active == True,
            )
            if user:
                _dup_q = _dup_q.filter(GalleryImage.owner == user)
            existing = _dup_q.first()
            if existing:
                return {"ok": False, "duplicate": True, "filename": existing.filename,
                        "id": existing.id, "message": "Duplicate photo skipped"}

            ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else "png"
            from src.vault.extras import VIDEO_TYPES
            VIDEO_EXTS = {e.lstrip(".") for e in VIDEO_TYPES}
            IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "gif"}
            if ext not in VIDEO_EXTS and ext not in IMAGE_EXTS:
                raise HTTPException(400, f"Unsupported file type: .{ext}")
            is_video = ext in VIDEO_EXTS

            # EXIF images only (PIL can't parse video). Decoded in image worker; bomb / broken file -> 422 +
            # X-Image-Failed.
            exif = {}
            if not is_video:
                try:
                    exif = await asyncio.to_thread(_extract_exif, content)
                except image_worker.ImageFailed as exc:
                    raise image_worker.http_error(exc)
            original_name = file.filename.rsplit(".", 1)[0] if "." in file.filename else file.filename

            from src.vault import gallery as vault_gallery
            from src.vault.store import VaultError
            try:
                row = await asyncio.to_thread(
                    vault_gallery.store_image, user, content, ext, name=original_name,
                    prompt=original_name, model="imported", meta=exif, origin=origin, album_id=album_id)
                if album_id:
                    gallery_albums.add_images(db, _album_or_http(db, album_id, user), user, [row.id])
            except VaultError as exc:
                raise HTTPException(400, str(exc))
            return {"ok": True, "filename": row.vault_path.rsplit("/", 1)[-1], "id": row.id,
                    "vault_path": row.vault_path}

    @router.post("/api/gallery/{image_id}/replace")
    async def gallery_replace(request: Request, image_id: str):
        """Replace gallery image file."""
        user = get_current_user(request)
        with SessionLocal() as db:
            img = db.query(GalleryImage).filter(GalleryImage.id == image_id).first()
            if not img:
                raise HTTPException(404, "Image not found")
            if not user or img.owner != user:
                raise HTTPException(403, "Not your image")

            form = await request.form()
            file = form.get("image")
            if not file or not hasattr(file, 'read'):
                raise HTTPException(400, "No image provided")

            content = await read_upload_limited(file, GALLERY_UPLOAD_MAX_BYTES, "Gallery replacement")
            try:
                meta = await asyncio.to_thread(image_worker.info, content, decode=True)
            except image_worker.ImageFailed as exc:
                raise image_worker.http_error(exc)
            from src.vault import gallery as vault_gallery
            from src.vault.store import VaultError
            try:
                vault_gallery.replace_file(img, content)
            except VaultError as exc:
                raise HTTPException(404, str(exc))
            img.file_hash = hashlib.sha256(content).hexdigest()
            img.file_size = len(content)

            img.width, img.height = meta["width"], meta["height"]
            img.animated = bool(meta.get("animated"))
            try:
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("gallery_replace: DB commit failed")
                raise HTTPException(500, "Image update failed")
            return {"ok": True, "width": img.width, "height": img.height}

    @router.post("/api/gallery/{image_id}/rename")
    async def gallery_rename(request: Request, image_id: str):
        """Rename photo; name stored in `prompt` (label for uploads without AI prompt)."""
        user = get_current_user(request)
        data = await json_object(request)
        new_name = (data.get("name") or "").strip()
        if not new_name:
            raise HTTPException(400, "Name cannot be empty")
        if len(new_name) > 500:
            raise HTTPException(400, "Name too long")
        with SessionLocal() as db:
            img = db.query(GalleryImage).filter(GalleryImage.id == image_id).first()
            if not img:
                raise HTTPException(404, "Image not found")
            if not user or img.owner != user:
                raise HTTPException(403, "Not your image")
            img.prompt = new_name
            db.commit()
            return {"ok": True, "name": new_name}

    @router.post("/api/gallery/{image_id}/rotate")
    async def gallery_rotate(request: Request, image_id: str):
        """Rotate ±90° / 180°: file and DB dims. Body: {angle: 90 | -90 | 180}."""
        data = await json_object(request)
        try:
            angle = int(data.get("angle", 90))
        except (TypeError, ValueError):
            raise HTTPException(400, "Invalid angle")
        if angle not in (90, -90, 180, 270):
            raise HTTPException(400, "Angle must be 90, -90, 180, or 270")

        user = get_current_user(request)
        with SessionLocal() as db:
            img = db.query(GalleryImage).filter(GalleryImage.id == image_id).first()
            if not img:
                raise HTTPException(404, "Image not found")
            if not user or img.owner != user:
                raise HTTPException(403, "Not your image")

            from src.vault import gallery as vault_gallery
            img_path = vault_gallery.row_file(img)
            if img_path is None or not img_path.exists():
                raise HTTPException(404, "Image file not found")
            if img_path.suffix.lower() == ".svg":
                raise HTTPException(400, "SVG images can't be rotated here")

            ext = img_path.name.rsplit(".", 1)[-1].lower()
            fmt, quality = {"jpg": ("JPEG", 95), "jpeg": ("JPEG", 95), "webp": ("WEBP", 95)}.get(ext, ("PNG", None))
            try:
                content, width, height = await asyncio.to_thread(
                    image_worker.rotate, img_path, angle, fmt=fmt, quality=quality)
            except image_worker.ImageFailed as exc:
                raise image_worker.http_error(exc)
            img_path.write_bytes(content)
            img.file_hash = hashlib.sha256(content).hexdigest()
            img.file_size = len(content)
            img.width, img.height = width, height
            db.commit()
            return {"ok": True, "width": img.width, "height": img.height}

    @router.post("/api/gallery/ai-upscale")
    async def gallery_ai_upscale(request: Request):
        """AI upscale via diffusion img2img."""
        import base64, httpx

        user = require_privilege(request, "can_generate_images")
        form = await request.form()
        file = form.get("image")
        if not file: raise HTTPException(400, "No image")
        scale = int(form.get("scale", "2"))

        image_bytes = await read_upload_limited(file, GALLERY_TRANSFORM_UPLOAD_MAX_BYTES, "Image upload")
        b64 = base64.b64encode(image_bytes).decode()

        with SessionLocal() as db:
            ep = _first_visible_image_endpoint(db, user)

        if not ep:
            raise HTTPException(400, "No image generation endpoint configured. Add one in Settings > Hosts and pick it in Settings > Roles > Image.")

        base_url = ep.base_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url += "/v1"

        try:
            async with httpx.AsyncClient(timeout=GALLERY_UPSCALE_TIMEOUT_S) as client:
                resp = await client.post(f"{base_url}/images/upscale", json={
                    "image": b64, "scale": scale,
                })
                if resp.status_code == 200:
                    data = resp.json()
                    return {"image": data.get("data", [{}])[0].get("b64_json", "")}
                return {"error": f"Upscale endpoint not available ({resp.status_code})"}
        except Exception as exc:
            logger.exception("ai_upscale: request failed")
            return {"error": f"Upscale request failed: {_failure_reason(exc, GALLERY_UPSCALE_TIMEOUT_S)}"}

    @router.post("/api/gallery/style-transfer")
    async def gallery_style_transfer(request: Request):
        """Style transfer via diffusion img2img."""
        import base64, httpx

        user = require_privilege(request, "can_generate_images")
        form = await request.form()
        file = form.get("image")
        prompt = form.get("prompt", "")
        strength = float(form.get("strength", "0.55"))
        if not file: raise HTTPException(400, "No image")

        image_bytes = await read_upload_limited(file, GALLERY_TRANSFORM_UPLOAD_MAX_BYTES, "Image upload")
        b64 = base64.b64encode(image_bytes).decode()

        with SessionLocal() as db:
            ep = _first_visible_image_endpoint(db, user)

        if not ep:
            raise HTTPException(400, "No image generation endpoint configured.")

        base_url = ep.base_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url += "/v1"

        try:
            async with httpx.AsyncClient(timeout=GALLERY_STYLE_TRANSFER_TIMEOUT_S) as client:
                resp = await client.post(f"{base_url}/images/generations", json={
                    "prompt": prompt,
                    "image": b64,
                    "strength": strength,
                    "response_format": "b64_json",
                })
                if resp.status_code == 200:
                    data = resp.json()
                    img_data = data.get("data", [{}])[0].get("b64_json", "")
                    if img_data:
                        return {"image": img_data}
                return {"error": (f"Style transfer failed: server returned HTTP {resp.status_code}"
                                  if resp.status_code != 200 else "Style transfer failed: server returned no image")}
        except Exception as exc:
            logger.exception("style_transfer: request failed")
            return {"error": f"Style transfer failed: {_failure_reason(exc, GALLERY_STYLE_TRANSFER_TIMEOUT_S)}"}

    @router.get("/api/gallery/tags")
    @off_loop
    async def gallery_tags(request: Request) -> Dict[str, Any]:
        """Distinct tags across active images."""
        user = get_current_user(request)
        with SessionLocal() as db:
            q = db.query(GalleryImage.tags).filter(
                GalleryImage.is_active == True, GalleryImage.tags != None, GalleryImage.tags != ""
            )
            q = _owner_filter(q, user)
            rows = q.all()
            tag_set = set()
            for (raw,) in rows:
                for t in raw.split(","):
                    t = t.strip()
                    if t:
                        tag_set.add(t)
            return {"tags": sorted(tag_set)}

    @router.get("/api/gallery/library")
    @off_loop
    async def gallery_library(
        request: Request,
        search: Optional[str] = Query(None),
        tag: Optional[str] = Query(None),
        model: Optional[str] = Query(None),
        album: Optional[str] = Query(None),
        favorites: bool = Query(False),
        wiki: bool = Query(False),
        sort: str = Query("recent"),
        seed: Optional[int] = Query(None),
        offset: int = Query(0, ge=0),
        limit: int = Query(24, ge=1, le=100),
    ) -> Dict[str, Any]:
        user = get_current_user(request)
        if offset == 0:
            try:
                from src.vault import gallery as vault_gallery
                vault_gallery.sync_owner(user)
            except Exception:
                logger.warning("Gallery: indexing the wiki's images failed", exc_info=True)
        with SessionLocal() as db:
            try:
                tag_q = db.query(GalleryImage.tags).filter(
                    GalleryImage.is_active == True, GalleryImage.tags != None, GalleryImage.tags != ""
                )
                tag_q = _owner_filter(tag_q, user)
                tag_rows = tag_q.all()
                all_tags = set()
                for (raw,) in tag_rows:
                    for t in raw.split(","):
                        t = t.strip()
                        if t:
                            all_tags.add(t)

                model_q = db.query(GalleryImage.model).filter(
                    GalleryImage.is_active == True, GalleryImage.model != None
                )
                model_q = _owner_filter(model_q, user)
                model_rows = model_q.distinct().all()
                all_models = sorted([m for (m,) in model_rows if m])
                from src.gallery.visuals.catalog import source_label

                q = (
                    db.query(GalleryImage, DbSession.name)
                    .outerjoin(DbSession, GalleryImage.session_id == DbSession.id)
                    .filter(GalleryImage.is_active == True)
                )
                q = _owner_filter(q, user)
                q = _dedupe_wiki_copies(q, GalleryImage)
                wiki_hidden = 0
                linked = None
                if album and gallery_albums.builtin_key(album) == "wiki":
                    linked = gallery_albums.wiki_linked(user)
                elif not album and not wiki:
                    linked = gallery_albums.wiki_linked(user)
                    one_offs = gallery_albums.not_in_wiki(linked)
                    if one_offs is not None:
                        everything = q.count()
                        q = q.filter(one_offs)
                        wiki_hidden = everything - q.count()
                filtered = bool(search or tag or model or album or favorites)
                total_all = q.count() if filtered else None

                if search:
                    from core.database import contains_words
                    q = q.filter(contains_words(search, GalleryImage.prompt, GalleryImage.tags, GalleryImage.ai_tags,
                                                GalleryImage.caption, GalleryImage.ocr_text))

                if tag:
                    from sqlalchemy import or_ as _or
                    from core.database import contains as _contains
                    for one in (t.strip() for t in tag.split(",")):
                        if not one:
                            continue
                        q = q.filter(_or(
                            _contains(GalleryImage.tags, one),
                            _contains(GalleryImage.ai_tags, one),
                        ))

                if model:
                    q = q.filter(GalleryImage.model == model)

                if album:
                    q = gallery_albums.filter_album(q, album, user, linked=linked)

                if favorites:
                    q = q.filter(GalleryImage.favorite == True)

                total = q.count()
                total_tagged = q.filter(
                    GalleryImage.ai_tags.isnot(None), GalleryImage.ai_tags != ""
                ).count()

                if sort == "shuffle":
                    import random as _random
                    id_rows = q.with_entities(GalleryImage.id).all()
                    all_ids = [r[0] for r in id_rows]
                    rng = _random.Random(seed if seed is not None else 0)
                    rng.shuffle(all_ids)
                    page_ids = all_ids[offset:offset + limit]
                    if page_ids:
                        page_rows = (
                            db.query(GalleryImage, DbSession.name)
                            .outerjoin(DbSession, GalleryImage.session_id == DbSession.id)
                            .filter(GalleryImage.id.in_(page_ids))
                            .all()
                        )
                        by_id = {img.id: (img, session_name) for img, session_name in page_rows}
                        rows = [by_id[i] for i in page_ids if i in by_id]
                    else:
                        rows = []
                else:
                    rows = gallery_albums.sort_query(q, sort).offset(offset).limit(limit).all()

                items = []
                for img, session_name in rows:
                    items.append(_image_to_dict(img, session_name))

                return {
                    "items": items,
                    "total": total,
                    "total_all": total if total_all is None else total_all,
                    "total_tagged": total_tagged,
                    "tags": sorted(all_tags),
                    "models": all_models,
                    "model_labels": {m: source_label(m) for m in all_models},
                    "wiki_hidden": wiki_hidden,
                }
            except Exception:
                logger.exception("Failed to fetch gallery library")
                raise HTTPException(500, "Failed to fetch gallery library")

    # ── Album CRUD (before {image_id} catch-all) ──────────────────────────────

    @router.get("/api/gallery/albums")
    @off_loop
    async def list_albums(request: Request):
        """built-in albums (non-empty) then the user's, each with count and cover."""
        user = get_current_user(request)
        linked = gallery_albums.wiki_linked(user)
        with SessionLocal() as db:
            return {"albums": gallery_albums.list_albums(db, user, linked=linked),
                    "all_images": gallery_albums.all_images(db, user, linked=linked)}

    @router.post("/api/gallery/albums")
    async def create_album(request: Request):
        user = get_current_user(request)
        data = await json_object(request)
        with SessionLocal() as db:
            try:
                a = gallery_albums.create_album(db, user, data.get("name") or "", data.get("description", ""))
            except gallery_albums.AlbumError as exc:
                raise HTTPException(exc.status, str(exc))
            return {"ok": True, "id": a.id, "name": a.name}

    @router.post("/api/gallery/albums/tidy")
    @off_loop
    async def tidy_album_folders(request: Request):
        """Every Gallery image into its album's folder (page-linked ones stay). Safe to repeat."""
        user = get_current_user(request)
        from src.vault import album_folders
        with SessionLocal() as db:
            try:
                out = album_folders.tidy(db, user)
            except album_folders.MoveFailed as exc:
                raise HTTPException(500, str(exc))
        return {"ok": True, "moved": out["moved"], "kept": len(out["kept"]), "conflicts": out["conflicts"]}

    @router.get("/api/gallery/stats")
    @off_loop
    async def gallery_stats(request: Request):
        user = get_current_user(request)
        with SessionLocal() as db:
            from sqlalchemy import func
            base = db.query(GalleryImage).filter(GalleryImage.is_active == True)
            size_q = db.query(func.sum(GalleryImage.file_size)).filter(GalleryImage.is_active == True)
            album_q = db.query(GalleryAlbum)
            base = _owner_filter(base, user)
            size_q = _owner_filter(size_q, user)
            album_q = _owner_filter(album_q, user, GalleryAlbum)
            total = base.count()
            total_size = size_q.scalar() or 0
            fav_count = base.filter(GalleryImage.favorite == True).count()
            album_count = album_q.count()
            return {
                "total_photos": total,
                "total_size": total_size,
                "total_size_human": _human_size(total_size),
                "favorites": fav_count,
                "albums": album_count,
            }

    @router.post("/api/gallery/ai-tag-batch")
    @off_loop
    async def ai_tag_batch(
        request: Request,
        album_id: Optional[str] = Query(None),
        limit: int = Query(200),
    ):
        user = get_current_user(request)
        with SessionLocal() as db:
            q = db.query(GalleryImage).filter(
                GalleryImage.is_active == True,
                (GalleryImage.ai_tags == None) | (GalleryImage.ai_tags == ""),
            )
            q = _owner_filter(q, user)
            if album_id:
                q = q.filter(GalleryImage.album_id == album_id)
            untagged = q.count()
            ids = [img.id for img in q.limit(max(1, min(limit, 500))).all()]
            return {"ok": True, "queued": len(ids), "total_untagged": untagged, "image_ids": ids}

    def _untagged_ids(user, album_id: Optional[str]):
        """(ids to tag, capped at GALLERY_TAG_ALL_MAX; untagged count)."""
        from src.constants import GALLERY_TAG_ALL_MAX
        with SessionLocal() as db:
            q = db.query(GalleryImage.id).filter(
                GalleryImage.is_active == True,  # noqa: E712
                (GalleryImage.ai_tags == None) | (GalleryImage.ai_tags == ""),  # noqa: E711
            )
            q = _owner_filter(q, user)
            if album_id:
                q = q.filter(GalleryImage.album_id == album_id)
            return [r[0] for r in q.limit(GALLERY_TAG_ALL_MAX).all()], q.count()

    def _tag_run_of(user) -> Optional[Dict[str, Any]]:
        from core.owner_identity import row_owner
        return _TAG_RUNS.get(row_owner(user))

    def _tag_view(run: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        if not run:
            return {"job": None}
        return {k: run[k] for k in ("job", "key", "state", "total", "done", "failed", "album_id")}

    async def _tag_all(run: Dict[str, Any], user, ids: List[str]) -> None:
        from src.app import status as status_records
        state = "done"
        try:
            for i, image_id in enumerate(ids, 1):
                if run["cancel"]:
                    state = "stopped"
                    break
                try:
                    out = await _tag_one(image_id, user)
                    ok = bool(out.get("ok"))
                except Exception:  # noqa: BLE001
                    logger.debug("Tag All: %s not tagged", image_id, exc_info=True)
                    ok = False
                run["done"] = i
                run["failed"] += 0 if ok else 1
                status_records.job_step(run["key"], f"{i}/{run['total']}", count=False)
        except asyncio.CancelledError:
            state = "stopped"
            raise
        finally:
            run["state"] = state
            tagged = run["done"] - run["failed"]
            detail = f"Tagged {tagged} of {run['total']}" + (f", {run['failed']} failed" if run["failed"] else "")
            status_records.job_end(run["key"], state, detail)

    @router.post("/api/gallery/tag-all")
    async def tag_all_start(request: Request, album_id: Optional[str] = Query(None), preview: int = Query(0)):
        """Start tagging every untagged photo (in ``album_id``) in the background: {job, key, total, ...}.
        ``preview=1``: only {total (this run would tag), untagged}."""
        from core.owner_identity import row_owner
        from src.app import status as status_records
        from src.constants import GALLERY_TAG_STATUS_LABEL
        user = get_current_user(request)
        live = _tag_run_of(user)
        if live and live["state"] == "running":
            return {"ok": True, "already": True, **_tag_view(live)}
        ids, untagged = await asyncio.to_thread(_untagged_ids, user, album_id)
        if preview or not ids:
            return {"ok": True, "total": len(ids), "untagged": untagged, "job": None}
        job = uuid.uuid4().hex[:12]
        key = status_records.job_start("gallery_tag", job, user, title="Tag untagged photos",
                                       base=GALLERY_TAG_STATUS_LABEL, href="#open=gallery")
        run = {"job": job, "key": key, "state": "running", "total": len(ids), "done": 0, "failed": 0,
               "album_id": album_id, "cancel": False}
        _TAG_RUNS[row_owner(user)] = run
        run["task"] = asyncio.get_running_loop().create_task(_tag_all(run, user, ids))
        return {"ok": True, **_tag_view(run)}

    @router.get("/api/gallery/tag-all")
    async def tag_all_state(request: Request):
        """The owner's last Tag All run ({job: null} when none)."""
        return _tag_view(_tag_run_of(get_current_user(request)))

    @router.delete("/api/gallery/tag-all")
    async def tag_all_cancel(request: Request):
        """Stop the running Tag All after the photo in hand."""
        run = _tag_run_of(get_current_user(request))
        if run and run["state"] == "running":
            run["cancel"] = True
        return {"ok": True, **_tag_view(run)}

    @router.get("/api/gallery/{image_id}")
    @off_loop
    async def get_gallery_image(request: Request, image_id: str) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            row = (
                db.query(GalleryImage, DbSession.name)
                .outerjoin(DbSession, GalleryImage.session_id == DbSession.id)
                .filter(GalleryImage.id == image_id)
                .first()
            )
            if not row:
                raise HTTPException(404, "Image not found")
            img, session_name = row
            if not user or img.owner != user:
                raise HTTPException(404, "Image not found")
            return _image_to_dict(img, session_name)

    @router.patch("/api/gallery/{image_id}")
    @off_loop
    async def patch_gallery_image(request: Request, image_id: str, req: GalleryPatch) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            try:
                img = db.query(GalleryImage).filter(GalleryImage.id == image_id).first()
                if not img:
                    raise HTTPException(404, "Image not found")
                if not user or img.owner != user:
                    raise HTTPException(404, "Image not found")
                if req.tags is not None:
                    ai_set = {t.strip().lower() for t in (img.ai_tags or '').split(',') if t.strip()}
                    cleaned = []
                    seen = set()
                    for raw in (req.tags or '').split(','):
                        t = raw.strip()
                        k = t.lower()
                        if not t or k in seen or k in ai_set:
                            continue
                        seen.add(k)
                        cleaned.append(t)
                    img.tags = ', '.join(cleaned)
                if req.favorite is not None:
                    img.favorite = req.favorite
                if req.album_id is not None:
                    try:
                        if req.album_id:
                            # album must be caller's (as add_to_album); joins at the end of its order
                            album = _album_or_http(db, req.album_id, user)
                            gallery_albums.add_images(db, album, user, [img.id])
                        elif img.album_id:
                            album = _album_or_http(db, img.album_id, user)
                            gallery_albums.remove_images(db, album, user, [img.id])
                    except gallery_albums.AlbumError as exc:
                        raise HTTPException(exc.status, str(exc))
                db.commit()
                db.refresh(img)
                return _image_to_dict(img)
            except HTTPException:
                raise
            except Exception:
                db.rollback()
                logger.exception("patch_gallery_image: update failed")
                raise HTTPException(500, "Image update failed")

    @router.post("/api/gallery/download-zip")
    async def gallery_download_zip(request: Request):
        user = get_current_user(request)
        if not user:
            raise HTTPException(401, "Not authenticated")
        data = await json_object(request, required=False)
        ids = data.get("ids") or []
        if not ids:
            raise HTTPException(400, "No images specified")
        with SessionLocal() as db:
            imgs = db.query(GalleryImage).filter(
                GalleryImage.id.in_(ids),
                GalleryImage.owner == user,
            ).all()
            if not imgs:
                raise HTTPException(404, "No images found")
            import io
            import re
            import zipfile
            buf = io.BytesIO()
            used = set()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for img in imgs:
                    from src.vault import gallery as vault_gallery
                    src = vault_gallery.row_file(img)
                    if src is None:
                        continue
                    ext = src.suffix or ".png"
                    base = (img.prompt or "").strip() or src.stem
                    base = re.sub(r"[^\w\-. ]+", "", base)[:60].strip() or img.id
                    name = f"{base}{ext}"
                    i = 1
                    while name in used:
                        name = f"{base}-{i}{ext}"
                        i += 1
                    used.add(name)
                    zf.write(src, arcname=name)
            if not used:
                raise HTTPException(404, "No image files found on disk")
            from fastapi import Response
            return Response(
                content=buf.getvalue(),
                media_type="application/zip",
                headers={"Content-Disposition": 'attachment; filename="gallery-photos.zip"'},
            )

    @router.post("/api/gallery/clear-user-tags")
    @off_loop
    async def clear_gallery_user_tags(request: Request) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            try:
                q = db.query(GalleryImage).filter(GalleryImage.is_active == True)
                q = _owner_filter(q, user)
                cleared = 0
                for img in q.all():
                    if img.tags:
                        img.tags = ''
                        cleared += 1
                db.commit()
                return {"ok": True, "cleared": cleared}
            except Exception:
                db.rollback()
                logger.exception("clear_gallery_user_tags: failed")
                raise HTTPException(500, "Tag update failed")

    @router.post("/api/gallery/clear-ai-tags")
    @off_loop
    async def clear_gallery_ai_tags(request: Request, image_id: Optional[str] = Query(None)) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            try:
                q = db.query(GalleryImage).filter(GalleryImage.is_active == True)
                q = _owner_filter(q, user)
                if image_id:
                    q = q.filter(GalleryImage.id == image_id)
                cleared = 0
                changed = []
                for img in q.all():
                    if img.ai_tags:
                        changed.append((img.id, img.caption or img.filename, img.ai_tags))
                        img.ai_tags = ''
                        cleared += 1
                db.commit()
                out = {"ok": True, "cleared": cleared}
                if changed:
                    try:
                        from src.data import housekeeping_runs as hr
                        rec = hr.new_record("gallery",
                                            [hr.item("updated", label, before=old, after="(no AI tags)", kind="photo")
                                             for _id, label, old in changed],
                                            [{"op": "gallery_ai_tags", "id": i, "value": old, "now": ""}
                                             for i, _label, old in changed])
                        out["run"] = hr.record_run(user, "bulk_tidy", rec,
                                                   result=f"Cleared AI tags on {cleared} photo{'' if cleared == 1 else 's'}.")
                    except Exception:
                        logger.warning("clear_gallery_ai_tags: run not recorded", exc_info=True)
                return out
            except Exception:
                db.rollback()
                logger.exception("clear_gallery_ai_tags: failed")
                raise HTTPException(500, "Tag update failed")

    @router.post("/api/gallery/dedupe-tags")
    @off_loop
    async def dedupe_gallery_tags(request: Request) -> Dict[str, Any]:
        user = get_current_user(request)
        with SessionLocal() as db:
            try:
                q = db.query(GalleryImage).filter(GalleryImage.is_active == True)
                q = _owner_filter(q, user)
                rows_touched = 0
                tags_removed = 0
                for img in q.all():
                    ai_set = {t.strip().lower() for t in (img.ai_tags or '').split(',') if t.strip()}
                    if not ai_set:
                        continue
                    original = [t.strip() for t in (img.tags or '').split(',') if t.strip()]
                    cleaned = []
                    seen = set()
                    for t in original:
                        k = t.lower()
                        if k in ai_set or k in seen:
                            continue
                        seen.add(k)
                        cleaned.append(t)
                    if len(cleaned) != len(original):
                        rows_touched += 1
                        tags_removed += len(original) - len(cleaned)
                        img.tags = ', '.join(cleaned)
                db.commit()
                return {"ok": True, "rows_touched": rows_touched, "tags_removed": tags_removed}
            except Exception:
                db.rollback()
                logger.exception("dedupe_gallery_tags: failed")
                raise HTTPException(500, "Tag deduplication failed")

    @router.get("/api/gallery/{image_id}/copies")
    @off_loop
    async def gallery_image_copies(request: Request, image_id: str) -> Dict[str, Any]:
        """This image's file and its identical copies, each with the wiki pages using it (the delete confirm).
        ``wiki_entry``: this file is page-linked (deleted only from the Wiki album)."""
        user = get_current_user(request)
        from src.gallery import trash as gallery_trash
        with SessionLocal() as db:
            img = _get_or_404_image(db, image_id, user)
            found = gallery_trash.copies(db, img)
            return {"id": img.id, "copies": found, "wiki_entry": bool(found[0]["linked"])}

    @router.delete("/api/gallery/{image_id}")
    @off_loop
    async def delete_gallery_image(request: Request, image_id: str,
                                   copies: str = Query("all"), wiki: bool = Query(False)) -> Dict[str, Any]:
        """To the Trash with its identical copies (``copies=all``, default) or alone (``this``). A page-linked image
        only from the Wiki album (``wiki=true``); elsewhere page-linked copies are kept."""
        user = get_current_user(request)
        from src.gallery import trash as gallery_trash
        from src.vault.store import VaultError
        copies = copies if isinstance(copies, str) else "all"
        wiki = wiki is True
        if copies not in GALLERY_DELETE_COPIES:
            raise HTTPException(400, "copies must be one of " + ", ".join(GALLERY_DELETE_COPIES))
        with SessionLocal() as db:
            try:
                img = _get_or_404_image(db, image_id, user)
                try:
                    out = gallery_trash.trash_with_copies(db, img, copies_mode=copies, from_wiki=wiki)
                except gallery_trash.WikiEntry as exc:
                    raise HTTPException(409, str(exc))
                except VaultError as exc:
                    raise HTTPException(400, str(exc))
                db.commit()
            except HTTPException:
                raise
            except Exception:
                db.rollback()
                logger.exception("delete_gallery_image: failed")
                raise HTTPException(500, "Image deletion failed")
        try:
            from src.vault import gallery as vault_gallery
            vault_gallery.forget_sync(user)
        except Exception:  # noqa: BLE001
            pass
        return {"status": "deleted", "id": image_id, "trashed": "vault",
                "trash_token": out["tokens"][0] if out["tokens"] else None, "trash_tokens": out["tokens"],
                "moved": [{"id": m["id"], "path": m["path"]} for m in out["moved"]],
                "kept": out["kept"], "failed": out["failed"]}

    @router.post("/api/image/inpaint")
    async def inpaint_proxy(request: Request):
        """Inpaint proxy."""
        import httpx
        user = require_privilege(request, "can_generate_images")
        body = await json_object(request)
        requested_base = (body.pop("_endpoint", "") or "").rstrip("/")
        if requested_base:
            from src.trust.url_safety import check_outbound_url
            ok, reason = check_outbound_url(
                requested_base,
                block_private=os.getenv("IMAGE_BLOCK_PRIVATE_IPS", "false").lower() == "true",
            )
            if not ok:
                raise HTTPException(400, f"Rejected endpoint URL: {reason}")
        chosen_model = (body.pop("_model", "") or "").strip()
        api_key = None
        if not requested_base:
            with SessionLocal() as db:
                ep = _first_visible_image_endpoint(db, user)
                if not ep:
                    raise HTTPException(400, "No image generation endpoint configured. Add an image server under Settings > Hosts and pick it in Settings > Roles > Image first.")
                base = ep.base_url.rstrip("/")
                api_key = ep.api_key
        else:
            with SessionLocal() as db:
                ep = _visible_image_endpoint_for_base(db, requested_base, user, chosen_model)
                if not ep:
                    raise HTTPException(403, "Choose a registered image endpoint")
                base = ep.base_url.rstrip("/")
                api_key = ep.api_key

        if not base.endswith("/v1"):
            base += "/v1"

        is_openai = _is_openai_api_base(base)
        from src.models.capability_readers.base import detect_vendor
        is_openrouter = detect_vendor(base) == "openrouter"

        if is_openai or is_openrouter:
            if not api_key:
                raise HTTPException(400, "OpenAI endpoint has no api_key stored — edit it in Endpoints settings.")
            import base64, io
            try:
                from PIL import Image
            except ImportError:
                raise HTTPException(500, "Pillow not installed on server")

            try:
                img_bytes = base64.b64decode(body["image"])
                mask_bytes = base64.b64decode(body["mask"])
                source_png = await _aopen_checked(img_bytes, "RGBA")
                mask_png = await _aopen_checked(mask_bytes, "L")
                alpha = mask_png.point(lambda p: 255 - p)
                oa_mask = Image.new("RGBA", source_png.size, (255, 255, 255, 255))
                oa_mask.putalpha(alpha)

                src_buf = io.BytesIO()
                source_png.save(src_buf, format="PNG")
                src_buf.seek(0)
                mask_buf = io.BytesIO()
                oa_mask.save(mask_buf, format="PNG")
                mask_buf.seek(0)
            except HTTPException:
                raise
            except Exception:
                logger.exception("inpaint_proxy: failed to prepare OpenAI request")
                raise HTTPException(400, "Failed to prepare inpaint request")

            width = int(body.get("width") or 1024)
            height = int(body.get("height") or 1024)
            if width > height * 1.15:
                size = "1536x1024"
            elif height > width * 1.15:
                size = "1024x1536"
            else:
                size = "1024x1024"

            files = {
                "image": ("source.png", src_buf.getvalue(), "image/png"),
                "mask": ("mask.png", mask_buf.getvalue(), "image/png"),
            }
            oa_model = chosen_model or "gpt-image-1"
            if "dall-e-3" in oa_model:
                raise HTTPException(400, "dall-e-3 doesn't support image edits — pick gpt-image-1 or dall-e-2")
            data = {
                "model": oa_model,
                "prompt": body.get("prompt", ""),
                "size": size,
                "n": "1",
            }
            headers = {"Authorization": f"Bearer {api_key}"}
            try:
                async with httpx.AsyncClient(timeout=120) as client:
                    if is_openrouter:
                        reference_mask = io.BytesIO()
                        mask_png.save(reference_mask, format="PNG")
                        references = [src_buf.getvalue(), reference_mask.getvalue()]
                        payload = {
                            "model": oa_model, "size": size, "n": 1,
                            "output_format": "png",
                            "prompt": "Edit the first image. The second image is a mask: white marks the region to edit, black marks the region to preserve. Keep composition and framing unchanged. Requested edit: " + str(body.get("prompt", "")),
                            "input_references": [{"type": "image_url", "image_url": {
                                "url": "data:image/png;base64," + base64.b64encode(value).decode(),
                            }} for value in references],
                        }
                        r = await client.post(_join_checked_gallery_endpoint(base, "/images"), headers=headers, json=payload)
                    else:
                        r = await client.post(_join_checked_gallery_endpoint(base, "/images/edits"), headers=headers, data=data, files=files)
                    if r.status_code != 200:
                        logger.error("inpaint_proxy OpenAI edit: status %s", r.status_code)
                        raise HTTPException(r.status_code, "OpenAI edit failed")
                    result = r.json()
                    raw_b64 = None
                    if result.get("data"):
                        item = result["data"][0]
                        if item.get("b64_json"):
                            raw_b64 = item["b64_json"]
                        elif item.get("url"):
                            raw_b64 = await _fetch_result_image_b64(item["url"], base)
                    if not raw_b64:
                        raise HTTPException(502, "OpenAI returned no image")

                    try:
                        generated = await _aopen_checked(base64.b64decode(raw_b64), "RGBA")
                        if generated.size != source_png.size:
                            generated = generated.resize(source_png.size, Image.LANCZOS)
                        blended = Image.composite(generated, source_png, mask_png)
                        out_buf = io.BytesIO()
                        blended.save(out_buf, format="PNG")
                        return {"image": base64.b64encode(out_buf.getvalue()).decode()}
                    except Exception as comp_err:
                        # never full-image edit on mask failure
                        logger.warning(f"Inpaint compose failed: {comp_err}")
                        raise HTTPException(502, "Could not apply the edit within the selected region")
            except httpx.TimeoutException:
                raise HTTPException(504, "OpenAI inpaint timed out (120s)")

        try:
            if chosen_model:
                body["model"] = chosen_model
            async with httpx.AsyncClient(timeout=240) as client:
                try:
                    import base64, io
                    from PIL import Image

                    img_bytes = base64.b64decode(body["image"])
                    mask_bytes = base64.b64decode(body["mask"])
                    source_png = await _aopen_checked(img_bytes, "RGBA")
                    mask_png = await _aopen_checked(mask_bytes, "L")
                    src_buf = io.BytesIO()
                    source_png.save(src_buf, format="PNG")
                    mask_buf = io.BytesIO()
                    mask_png.save(mask_buf, format="PNG")
                    files = {
                        "image": ("source.png", src_buf.getvalue(), "image/png"),
                        "mask": ("mask.png", mask_buf.getvalue(), "image/png"),
                    }
                    data = {
                        "model": chosen_model or body.get("model") or "",
                        "prompt": body.get("prompt", ""),
                        "size": f"{int(body.get('width') or source_png.width)}x{int(body.get('height') or source_png.height)}",
                        "n": "1",
                    }
                    r = await client.post(_join_checked_gallery_endpoint(base, "/images/edits"), data=data, files=files)
                    if r.status_code == 200:
                        result = r.json()
                        if isinstance(result, dict) and result.get("data"):
                            item = result["data"][0]
                            if item.get("b64_json"):
                                return {"image": item["b64_json"]}
                            if item.get("url"):
                                raw_b64 = await _fetch_result_image_b64(item["url"], base)
                                if raw_b64:
                                    return {"image": raw_b64}
                        if isinstance(result, dict) and result.get("image"):
                            return {"image": result["image"]}
                        raise HTTPException(502, "Image edit endpoint returned no image")
                    if r.status_code not in (404, 405):
                        logger.warning("inpaint_proxy self-hosted edits: status %s", r.status_code)
                        detail = "Image edit request failed"
                        try:
                            err = r.json()
                            detail = err.get("detail") or err.get("error") or detail
                        except Exception:
                            pass
                        if r.status_code == 400 and "does not support image edits" in str(detail).lower():
                            logger.info("inpaint_proxy self-hosted edits unsupported; falling back to /images/inpaint")
                        else:
                            raise HTTPException(r.status_code, detail)
                except HTTPException:
                    raise
                except Exception:
                    logger.exception("inpaint_proxy: failed to prepare self-hosted edit request")
                    raise HTTPException(400, "Failed to prepare inpaint request")

                r = await client.post(_join_checked_gallery_endpoint(base, "/images/inpaint"), json=body)
                if r.status_code != 200:
                    logger.error("inpaint_proxy diffusion: status %s", r.status_code)
                    raise HTTPException(r.status_code, "Inpaint request failed")
                return r.json()
        except httpx.TimeoutException:
            raise HTTPException(504, "Inpaint request timed out (240s)")
        except HTTPException:
            raise
        except Exception:
            logger.exception("inpaint_proxy: request failed")
            raise HTTPException(502, "Inpaint request failed")

    @router.post("/api/image/harmonize")
    async def harmonize_image(request: Request):
        """Harmonize = img2img: keeps (1 - strength) of original. ~0.4 blends edges, lighting."""
        import httpx
        user = require_privilege(request, "can_generate_images")
        body = await json_object(request)

        image_b64 = body.get("image")
        if not image_b64:
            raise HTTPException(400, "No image provided")

        requested_base = (body.get("_endpoint") or "").rstrip("/")
        if requested_base:
            from src.trust.url_safety import check_outbound_url
            ok, reason = check_outbound_url(
                requested_base,
                block_private=os.getenv("IMAGE_BLOCK_PRIVATE_IPS", "false").lower() == "true",
            )
            if not ok:
                raise HTTPException(400, f"Rejected endpoint URL: {reason}")
        model = (body.get("_model") or "").strip()

        api_key = None
        if not requested_base:
            with SessionLocal() as db:
                ep = _first_visible_image_endpoint(db, user)
                if not ep:
                    raise HTTPException(400, "No image generation endpoint configured.")
                base = ep.base_url.rstrip("/")
                api_key = ep.api_key
        else:
            with SessionLocal() as db:
                ep = _visible_image_endpoint_for_base(db, requested_base, user)
                if not ep:
                    raise HTTPException(403, "Choose a registered image endpoint")
                base = ep.base_url.rstrip("/")
                api_key = ep.api_key

        if not base.endswith("/v1"):
            base += "/v1"

        prompt = body.get("prompt") or "natural lighting, harmonious color, seamless blend"
        strength = body.get("strength", 0.45)
        try:
            strength = float(strength)
        except Exception:
            strength = 0.45
        strength = max(0.05, min(0.95, strength))
        try:
            color_match = float(body.get("color_match", strength))
        except Exception:
            color_match = strength
        try:
            seam_fix = float(body.get("seam_fix", 0.0))
        except Exception:
            seam_fix = 0.0
        color_match = max(0.0, min(1.0, color_match))
        seam_fix = max(0.0, min(1.0, seam_fix))
        body_mask_b64 = body.get("body_mask") or body.get("mask")
        seam_mask_b64 = body.get("seam_mask")

        # OpenAI has no img2img (edits regenerate); refuse
        if _is_openai_api_base(base):
            raise HTTPException(400,
                "Harmonize needs a diffusion server that supports img2img "
                "(SD WebUI / Forge / Comfy). OpenAI's API doesn't expose "
                "one. Serve an SD-compatible model on a model host and add it "
                "under Settings > Hosts.")

        # img2img routes in order, first 200 wins; /images/harmonize native
        harmonize_payload = {
            "image": image_b64,
            "prompt": prompt,
            "color_match": color_match,
            "seam_fix": seam_fix,
            "strength": color_match,
        }
        if body_mask_b64:
            harmonize_payload["body_mask"] = body_mask_b64
            harmonize_payload["mask"] = body_mask_b64
        if seam_mask_b64:
            harmonize_payload["seam_mask"] = seam_mask_b64

        candidates = [
            ("/images/harmonize", "json", harmonize_payload),
            ("/images/img2img", "json", {
                "image": image_b64,
                "prompt": prompt,
                "strength": strength,
                **({"model": model} if model else {}),
            }),
            ("/images/variations", "json", {
                "image": image_b64,
                "prompt": prompt,
                "strength": strength,
                **({"model": model} if model else {}),
            }),
            ("/sdapi/v1/img2img", "json_a1111", {
                "init_images": [f"data:image/png;base64,{image_b64}"],
                "prompt": prompt,
                "denoising_strength": strength,
                "steps": 30,
                **({"override_settings": {"sd_model_checkpoint": model}} if model else {}),
            }),
        ]

        base_root = base[:-3] if base.endswith("/v1") else base

        headers = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        last_err = None
        async with httpx.AsyncClient(timeout=240) as client:
            for path, kind, payload in candidates:
                _effective_base = base_root if path.startswith("/sdapi") else base
                target = _join_checked_gallery_endpoint(_effective_base, path)
                try:
                    r = await client.post(target, json=payload, headers=headers)
                    if r.status_code == 404:
                        last_err = f"{path}: 404"
                        continue
                    if r.status_code != 200:
                        logger.warning("harmonize: %s returned %s", path, r.status_code)
                        last_err = f"{path}: {r.status_code}"
                        continue
                    data = r.json()
                    if isinstance(data, dict):
                        if data.get("error") and not data.get("image"):
                            logger.warning("harmonize: server error at %s: %s", path, data.get("error"))
                            raise HTTPException(502, f"Diffusion server error at {path}")
                        if data.get("image"):
                            return {"image": data["image"]}
                        if data.get("images") and isinstance(data["images"], list):
                            img0 = data["images"][0]
                            if isinstance(img0, str):
                                if img0.startswith("data:"):
                                    img0 = img0.split(",", 1)[1]
                                return {"image": img0}
                        if data.get("data"):
                            item = data["data"][0]
                            if item.get("b64_json"):
                                return {"image": item["b64_json"]}
                            if item.get("url"):
                                img_b64 = await _fetch_result_image_b64(item["url"], base)
                                if img_b64:
                                    return {"image": img_b64}
                    last_err = f"{path}: server returned no image"
                except httpx.ConnectError:
                    logger.warning("harmonize: can't reach diffusion server at %s", base)
                    raise HTTPException(502, "Can't reach diffusion server")
                except httpx.TimeoutException:
                    raise HTTPException(504, "Harmonize timed out (240s) — restart the diffusion server or lower Color match / disable Seam fix")
        raise HTTPException(502,
            "No supported img2img route responded. "
            "Your diffusion server needs to expose one of: "
            "/v1/images/harmonize, /v1/images/img2img, /v1/images/variations, /sdapi/v1/img2img.")

    @router.post("/api/image/sharpen")
    async def sharpen_image(request: Request):
        """Unsharp-mask sharpen."""
        require_privilege(request, "can_generate_images")
        body = await json_object(request)
        image_b64 = body.get("image")
        amount = body.get("amount", 50) / 100.0

        from PIL import Image, ImageFilter
        import base64, io

        img_bytes = base64.b64decode(image_b64)
        img = await _aopen_checked(img_bytes, "RGB")

        sharpened = img.filter(ImageFilter.UnsharpMask(radius=2, percent=int(amount * 200), threshold=3))

        buf = io.BytesIO()
        sharpened.save(buf, format="PNG")
        return {"image": base64.b64encode(buf.getvalue()).decode()}

    @router.post("/api/image/denoise")
    async def denoise_image(request: Request):
        require_privilege(request, "can_generate_images")
        body = await json_object(request)
        image_b64 = body.get("image")
        if not image_b64:
            raise HTTPException(400, "No image provided")
        try:
            strength = float(body.get("strength", 0.5))
        except Exception:
            strength = 0.5
        strength = max(0.0, min(1.0, strength))
        try:
            import base64, io
            from PIL import Image
            import numpy as np
        except ImportError:
            raise HTTPException(500, "Server missing a required dependency")
        img_bytes = base64.b64decode(image_b64)
        src = await _aopen_checked(img_bytes, "RGB")
        try:
            image_worker.check_upscale(src.width, src.height, 1)
        except image_worker.ImageFailed as exc:
            raise image_worker.http_error(exc)
        try:
            patch_realesrgan_torchvision_compat()
            from realesrgan import RealESRGANer
        except ImportError:
            return {"error": "realesrgan not installed. Install the realesrgan package on the server."}
        try:
            from realesrgan.archs.srvgg_arch import SRVGGNetCompact
            model = SRVGGNetCompact(num_in_ch=3, num_out_ch=3, num_feat=64,
                                    num_conv=32, upscale=4, act_type='prelu')
            upsampler = RealESRGANer(
                scale=4,
                model_path='https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesr-general-x4v3.pth',
                dni_weight=[strength, 1.0 - strength],
                model=model,
                tile=400, tile_pad=10, pre_pad=0, half=False,
            )
            arr = np.array(src)
            output, _ = upsampler.enhance(arr, outscale=1)
            out_img = Image.fromarray(output)
            buf = io.BytesIO()
            out_img.save(buf, format="PNG")
            return {"image": base64.b64encode(buf.getvalue()).decode()}
        except Exception as exc:
            logger.warning("Denoise failed", exc_info=True)
            return {"error": f"Denoise failed: {_failure_reason(exc)}"}

    @router.post("/api/image/upscale-local")
    async def upscale_image_local(request: Request):
        require_privilege(request, "can_generate_images")
        body = await json_object(request)
        image_b64 = body.get("image")
        if not image_b64:
            raise HTTPException(400, "No image provided")
        try:
            scale = int(body.get("scale", 2))
        except Exception:
            scale = 2
        scale = 2 if scale not in (2, 4) else scale
        try:
            import base64, io
            from PIL import Image
            import numpy as np
        except ImportError:
            raise HTTPException(500, "Server missing a required dependency")
        img_bytes = base64.b64decode(image_b64)
        src = await _aopen_checked(img_bytes, "RGB")
        try:
            image_worker.check_upscale(src.width, src.height, scale)
        except image_worker.ImageFailed as exc:
            raise image_worker.http_error(exc)
        try:
            patch_realesrgan_torchvision_compat()
            from basicsr.archs.rrdbnet_arch import RRDBNet
            from realesrgan import RealESRGANer
        except ImportError:
            return {"error": "realesrgan not installed. Install the realesrgan package on the server."}
        try:
            model = RRDBNet(num_in_ch=3, num_out_ch=3, num_feat=64,
                            num_block=23, num_grow_ch=32, scale=4)
            upsampler = RealESRGANer(
                scale=4,
                model_path='https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth',
                model=model,
                tile=400, tile_pad=10, pre_pad=0, half=False,
            )
            arr = np.array(src)
            output, _ = upsampler.enhance(arr, outscale=scale)
            out_img = Image.fromarray(output)
            buf = io.BytesIO()
            out_img.save(buf, format="PNG")
            return {"image": base64.b64encode(buf.getvalue()).decode()}
        except Exception as exc:
            logger.warning("AI upscale failed", exc_info=True)
            return {"error": f"AI upscale failed: {_failure_reason(exc)}"}

    @router.post("/api/image/mask")
    async def smart_mask(request: Request):
        """Neutral segmentation mask from explicit points / box.
        Never reads edit prompts."""
        require_privilege(request, "can_generate_images")
        body = await json_object(request)
        image = await asyncio.to_thread(_b64_to_pil_image, body.get("image") or "", mode="RGB")
        points = body.get("points") or []
        box = body.get("box")
        text = (body.get("text") or body.get("query") or "").strip()
        grounded = None

        if not points and not box and text:
            grounded = _ground_text_to_box(image, text)
            box = grounded["box"]

        if not points and not box:
            raise HTTPException(400, "Provide at least one point, box, or object text")

        input_points, input_labels = [], []
        for p in points:
            try:
                input_points.append([float(p["x"]), float(p["y"])])
                input_labels.append(int(p.get("label", 1)))
            except Exception as exc:
                raise HTTPException(400, "Invalid point format") from exc
        if box:
            if not isinstance(box, list) or len(box) != 4:
                raise HTTPException(400, "Box must be [x1, y1, x2, y2]")
            try:
                box = [float(v) for v in box]
            except Exception as exc:
                raise HTTPException(400, "Invalid box format") from exc
        mask_img, backend, device = await asyncio.to_thread(
            _sam_predict, image, input_points, input_labels, box or None)
        try:
            bbox = mask_img.getbbox()
            result = {
                "mask": _pil_image_to_b64(mask_img),
                "bbox": list(bbox) if bbox else None,
                "model": backend["model_id"],
                "device": device,
            }
            if grounded:
                result["grounding"] = grounded
            return result
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("smart_mask failed")
            raise server_error("SAM mask failed", exc) from exc

    @router.post("/api/image/remove-bg")
    async def remove_background(request: Request):
        """Remove background. Optional `hint_mask` (white = subject, same dims):
        crop to mask bbox, rembg, paste back, multiply alpha by mask."""
        require_privilege(request, "can_generate_images")
        body = await json_object(request)
        image_b64 = body.get("image")
        hint_b64 = body.get("hint_mask")

        from PIL import Image
        import base64, io

        img_bytes = base64.b64decode(image_b64)
        img = await _aopen_checked(img_bytes, "RGBA")
        W, H = img.size

        hint = None
        bbox = None
        if hint_b64:
            try:
                hint_bytes = base64.b64decode(hint_b64)
                hint = await _aopen_checked(hint_bytes, "L")
                if hint.size != img.size:
                    hint = hint.resize(img.size, Image.NEAREST)
                bbox = hint.getbbox()
                if bbox:
                    pad = 8
                    bbox = (
                        max(0, bbox[0] - pad), max(0, bbox[1] - pad),
                        min(W, bbox[2] + pad), min(H, bbox[3] + pad),
                    )
            except Exception:
                hint = None
                bbox = None

        if bbox:
            crop = img.crop(bbox)
        else:
            crop = img

        try:
            from rembg import remove
            from starlette.concurrency import run_in_threadpool
            cut = await run_in_threadpool(remove, crop)
        except ImportError:
            return {"error": "Background removal needs the rembg package. Install it: pip install rembg"}

        if bbox:
            result = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            result.paste(cut, (bbox[0], bbox[1]), cut)
        else:
            result = cut.convert("RGBA")

        if hint is not None:
            r, g, b, a = result.split()
            from PIL import ImageChops
            a = ImageChops.multiply(a, hint)
            result = Image.merge("RGBA", (r, g, b, a))


        buf = io.BytesIO()
        result.save(buf, format="PNG")
        return {"image": base64.b64encode(buf.getvalue()).decode()}

    @router.post("/api/image/enhance-face")
    async def enhance_face(request: Request):
        """Face enhancement: GFPGAN, else PIL."""
        require_privilege(request, "can_generate_images")
        body = await json_object(request)
        image_b64 = body.get("image")
        if not image_b64:
            raise HTTPException(400, "No image provided")

        import base64, io, tempfile, os
        from PIL import Image, ImageFilter, ImageEnhance
        import numpy as np

        img_bytes = base64.b64decode(image_b64)
        img = await _aopen_checked(img_bytes, "RGB")

        try:
            from gfpgan import GFPGANer
            import cv2

            model_path = os.path.join(tempfile.gettempdir(), "gfpgan_models")
            os.makedirs(model_path, exist_ok=True)

            restorer = GFPGANer(
                model_path="https://github.com/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth",
                upscale=1,
                arch="clean",
                channel_multiplier=2,
                bg_upsampler=None,
                model_rootpath=model_path,
            )

            img_bgr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
            _, _, output = restorer.enhance(
                img_bgr,
                has_aligned=False,
                only_center_face=False,
                paste_back=True,
            )

            result_rgb = cv2.cvtColor(output, cv2.COLOR_BGR2RGB)
            result_img = Image.fromarray(result_rgb)

            buf = io.BytesIO()
            result_img.save(buf, format="PNG")
            return {"image": base64.b64encode(buf.getvalue()).decode()}

        except ImportError:
            logger.info("GFPGAN not available — using PIL enhancement fallback")
            enhanced = img.filter(ImageFilter.MedianFilter(size=3))
            enhanced = enhanced.filter(ImageFilter.UnsharpMask(radius=2, percent=150, threshold=3))
            enhanced = ImageEnhance.Contrast(enhanced).enhance(1.15)
            enhanced = ImageEnhance.Color(enhanced).enhance(1.1)
            enhanced = ImageEnhance.Brightness(enhanced).enhance(1.05)

            buf = io.BytesIO()
            enhanced.save(buf, format="PNG")
            return {"image": base64.b64encode(buf.getvalue()).decode(), "method": "pil"}
        except Exception:
            logger.exception("enhance_face: failed")
            raise HTTPException(500, "Face enhancement failed")

    # ── Album management (path-param routes) ──────────────────────────────────


    def _get_or_404_image(db, image_id: str, user):
        img = db.query(GalleryImage).filter(GalleryImage.id == image_id).first()
        if not img:
            raise HTTPException(404, "Image not found")
        if not user or img.owner != user:
            raise HTTPException(404, "Image not found")
        return img

    def _album_or_http(db, album_id: str, user):
        try:
            return gallery_albums.get_album(db, album_id, user)
        except gallery_albums.AlbumError as exc:
            raise HTTPException(exc.status, str(exc))

    def _album_change(album_id: str, user, fn) -> Dict[str, Any]:
        """Album change (files follow: album folders) in a worker thread; AlbumError -> HTTP."""
        with SessionLocal() as db:
            album = _album_or_http(db, album_id, user)
            try:
                return fn(db, album)
            except gallery_albums.AlbumError as exc:
                raise HTTPException(exc.status, str(exc))

    @router.put("/api/gallery/albums/{album_id}")
    async def update_album(request: Request, album_id: str):
        """Name, description, cover_id, sort (date / name / manual). Built-ins: 400. A rename moves its folder."""
        user = get_current_user(request)
        data = await json_object(request)

        def run(db, album):
            gallery_albums.update_album(db, album, user, data)
            return {"ok": True}
        return await asyncio.to_thread(_album_change, album_id, user, run)

    @router.delete("/api/gallery/albums/{album_id}")
    @off_loop
    async def delete_album(request: Request, album_id: str):
        user = get_current_user(request)

        def run(db, album):
            gallery_albums.delete_album(db, album, user)
            return {"ok": True}
        return _album_change(album_id, user, run)

    @router.post("/api/gallery/albums/{album_id}/add")
    async def add_to_album(request: Request, album_id: str):
        """Move the caller's images into the album (out of any other user album), appended to its order; their
        files move into its folder (``files``: moved / kept page-linked / conflicts)."""
        user = get_current_user(request)
        data = await json_object(request)

        def run(db, album):
            report: Dict[str, Any] = {}
            n = gallery_albums.add_images(db, album, user, data.get("image_ids") or [], report=report)
            return {"ok": True, "count": n, "files": report}
        return await asyncio.to_thread(_album_change, album_id, user, run)

    @router.post("/api/gallery/albums/{album_id}/remove")
    async def remove_from_album(request: Request, album_id: str):
        user = get_current_user(request)
        data = await json_object(request)

        def run(db, album):
            report: Dict[str, Any] = {}
            n = gallery_albums.remove_images(db, album, user, data.get("image_ids") or [], report=report)
            return {"ok": True, "count": n, "files": report}
        return await asyncio.to_thread(_album_change, album_id, user, run)

    @router.post("/api/gallery/albums/{album_id}/order")
    async def order_album(request: Request, album_id: str):
        """Hand order (``image_ids`` first, in order); the album's sort becomes manual."""
        user = get_current_user(request)
        data = await json_object(request)
        with SessionLocal() as db:
            album = _album_or_http(db, album_id, user)
            return {"ok": True, "count": gallery_albums.set_order(db, album, user, data.get("image_ids") or [])}

    # ── Favorite toggle ───────────────────────────────────────────────────────

    @router.post("/api/gallery/{image_id}/favorite")
    @off_loop
    async def toggle_favorite(request: Request, image_id: str):
        user = get_current_user(request)
        with SessionLocal() as db:
            img = _get_or_404_image(db, image_id, user)
            img.favorite = not img.favorite
            db.commit()
            return {"ok": True, "favorite": img.favorite}

    # ── AI auto-tag ───────────────────────────────────────────────────────────

    @router.post("/api/gallery/{image_id}/ai-tag")
    async def ai_tag_image(request: Request, image_id: str):
        """Vision-model auto-tag."""
        return await _tag_one(image_id, get_current_user(request))

    async def _tag_one(image_id: str, user) -> Dict[str, Any]:
        """Tag one owned photo: {ok, ai_tags} or {error}; 404 HTTPException when not found."""
        import base64, httpx

        with SessionLocal() as db:
            try:
                img = _get_or_404_image(db, image_id, user)

                from src.vault import gallery as vault_gallery
                img_path = vault_gallery.row_file(img)
                if img_path is None or not img_path.exists():
                    raise HTTPException(404, "Image file not found")

                img_bytes = img_path.read_bytes()
                b64 = base64.b64encode(img_bytes).decode()
                ext = img.filename.rsplit(".", 1)[-1].lower()
                mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
                        "webp": "image/webp", "gif": "image/gif"}.get(ext, "image/jpeg")

                from src.documents.processor import _load_vl_settings, _resolve_vl_model
                vl_settings = _load_vl_settings()
                if not vl_settings.get("vision_enabled", True):
                    from src.constants import VISION_SETTINGS_HINT
                    return {"error": f"Vision is disabled — enable it in {VISION_SETTINGS_HINT}"}
                configured = vl_settings.get("vision_model", "")
                try:
                    chat_url, model_name, headers = _resolve_vl_model(configured, owner=user)
                except ValueError:
                    from src.constants import VISION_SETTINGS_HINT
                    return {"error": f"No vision model configured — set one in {VISION_SETTINGS_HINT}"}
                if not chat_url:
                    return {"error": "No vision-capable endpoint configured"}

                from src.models.llm_core import (
                    _detect_provider, _restricts_temperature, _uses_max_completion_tokens,
                )
                provider = _detect_provider(chat_url)
                tag_prompt = (
                    "Analyze this photo. Return ONLY a comma-separated list of tags. "
                    "Include: objects, people (describe by appearance — age range, gender), "
                    "scene/setting, activities, mood/atmosphere, colors, location type, "
                    "time of day, weather if visible, any text/signs visible. "
                    "Be specific but concise. 10-25 tags. No explanation, just tags."
                )

                if provider == "anthropic":
                    payload = {
                        "model": model_name,
                        "max_tokens": 200,
                        "messages": [{
                            "role": "user",
                            "content": [
                                {"type": "image", "source": {
                                    "type": "base64", "media_type": mime, "data": b64,
                                }},
                                {"type": "text", "text": tag_prompt},
                            ],
                        }],
                    }
                else:
                    _tok_key = "max_completion_tokens" if _uses_max_completion_tokens(model_name) else "max_tokens"
                    payload = {
                        "model": model_name,
                        "messages": [{
                            "role": "user",
                            "content": [
                                {"type": "text", "text": tag_prompt},
                                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                            ],
                        }],
                        _tok_key: 200,
                        "temperature": 0.3,
                    }
                    from src.models.vision_images import fit_for_host
                    payload["messages"] = await asyncio.to_thread(fit_for_host, chat_url, payload["messages"])
                    if _restricts_temperature(model_name):
                        payload.pop("temperature", None)

                h = {"Content-Type": "application/json"}
                if headers:
                    h.update(headers)

                async with httpx.AsyncClient(timeout=GALLERY_VISION_TIMEOUT_S) as client:
                    resp = await client.post(chat_url, json=payload, headers=h)
                    if resp.status_code != 200:
                        logger.error("ai_tag vision model: status %s: %s", resp.status_code, resp.text[:500])
                        return {"error": f"Vision model request failed: HTTP {resp.status_code}"}
                    data = resp.json()
                    if provider == "anthropic":
                        content = (data.get("content") or [{}])[0].get("text", "")
                    else:
                        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")

                tags = [t.strip().lower() for t in content.split(",") if t.strip()]
                tag_str = ", ".join(tags[:30])
                img.ai_tags = tag_str
                db.commit()
                return {"ok": True, "ai_tags": tag_str}
            except HTTPException:
                raise
            except Exception as exc:
                logger.exception("AI tagging failed")
                return {"error": f"Auto-tagging failed: {_failure_reason(exc, GALLERY_VISION_TIMEOUT_S)}"}

    return router
