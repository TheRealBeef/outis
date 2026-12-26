"""Image tool implementations: edit_image (gallery)."""
import asyncio
import io
import re
from typing import Dict, Optional

from src.tools.impl._common import tool_args
from src.tools.utils import invalid_args
from src.constants import URI_SCHEME_RE

_EDIT_SLOTS = asyncio.Semaphore(2)


async def do_edit_image(content: str, owner: Optional[str] = None) -> Dict:
    """Owner-scoped edited copy of gallery image."""
    try:
        args = tool_args(content)
    except ValueError as e:
        return {"error": str(e), "exit_code": 1}
    image_id = args.get("image_id", "")
    action = args.get("action", "")
    if not image_id or not action:
        return invalid_args("image_id and action are required")
    if action not in {"prompt", "upscale", "rembg"}:
        return invalid_args(f"Unsupported edit action: {action}. Use prompt, upscale or rembg.")

    if re.match(URI_SCHEME_RE + 'attachment/', str(image_id)):
        from src.tools.utils import get_upload_handler
        from src.settings.store import load_settings
        ref = re.fullmatch(URI_SCHEME_RE + r'attachment/([A-Za-z0-9_-]+(?:\.[A-Za-z0-9]+)?)', image_id)
        handler = get_upload_handler()
        info = handler.resolve_upload(ref[1], owner=owner, allow_admin=False) if ref and owner and handler else None
        if not info or not info.get('path') or not handler.is_image_file(info.get('name') or info.get('id') or ref[1], info.get('mime', '')):
            return {'error': 'Uploaded image not found or not accessible', 'exit_code': 1}
        if action != 'prompt':
            return invalid_args('Uploaded images support action=prompt here')
        if not load_settings().get('image_gen_enabled', False):
            return {'error': 'Image generation is disabled by the administrator.', 'exit_code': 1}
        from src.agent.ai_interaction import do_edit_image as edit_with_model
        return await edit_with_model(str(args.get('prompt') or '').strip(), info['path'], owner=owner, size='auto')

    from core.database import GalleryImage, SessionLocal
    from core.owner_identity import own_rows
    from src.vault import gallery as vault_gallery

    with SessionLocal() as db:
        try:
            q = db.query(GalleryImage).filter(
                GalleryImage.id == image_id,
                GalleryImage.is_active == True,  # noqa: E712
            )
            # No owner must never reach another user's row.
            q = q.filter(own_rows(GalleryImage.owner, owner))
            source = q.first()
            if not source:
                return {"error": "Image not found", "exit_code": 1}

            source_path = vault_gallery.row_file(source)
            if source_path is None:
                return {"error": "Image file not found", "exit_code": 1}

            if action == "prompt":
                from src.settings.store import load_settings
                if not load_settings().get('image_gen_enabled', False):
                    return {"error": "Image generation is disabled by the administrator.", "exit_code": 1}
                prompt = str(args.get('prompt') or '').strip()
                if not prompt:
                    return invalid_args("prompt is required for instruction-based editing")
                session_id = source.session_id
                db.close()
                from src.agent.ai_interaction import do_edit_image as edit_with_model
                return await edit_with_model(prompt, str(source_path), session_id=session_id, owner=owner, size='auto')

            from PIL import Image
            from src.gallery import image_worker

            if action == "upscale":
                try:
                    scale = int(args.get("scale") or 2)
                except (TypeError, ValueError):
                    scale = 2
                if scale not in {2, 4}:
                    return invalid_args("scale must be 2 or 4")
            else:
                scale = 1
            try:
                raw = await asyncio.to_thread(image_worker.read_capped, source_path)
                checked = await image_worker.acheck(raw)
                if action == "upscale":
                    image_worker.check_upscale(checked.get("width") or 0, checked.get("height") or 0, scale)
            except image_worker.ImageFailed as exc:
                return {"error": str(exc), "exit_code": 1}

            if action != "upscale":
                try:
                    from rembg import remove
                except ImportError:
                    return {
                        "error": "Background removal is not installed. Install the rembg optional dependency.",
                        "exit_code": 1,
                    }

            def _edit():
                with Image.open(io.BytesIO(raw)) as opened:
                    image = opened.convert("RGBA")
                    if action == "upscale":
                        image = image.resize(
                            (image.width * scale, image.height * scale),
                            Image.Resampling.LANCZOS,
                        )
                    else:
                        image = remove(image)
                    output = io.BytesIO()
                    image.save(output, format="PNG")
                    return output.getvalue(), image.size

            async with _EDIT_SLOTS:
                output_bytes, (width, height) = await asyncio.to_thread(_edit)

            meta = {"prompt": source.prompt or action, "caption": source.caption or "", "quality": source.quality or "",
                    "tags": source.tags or "", "session_id": source.session_id, "album_id": source.album_id,
                    # Copy keeps caption author (unknown = untrusted).
                    "caption_source": getattr(source, "caption_source", None) or "unknown"}
            db.close()
            stored = vault_gallery.store_chat_image(
                owner, output_bytes, "png", model=f"edit_image:{action}", size=f"{width}x{height}",
                meta={"width": width, "height": height}, **meta)
            return {
                "output": f"Image edited ({action}). New image ID: {stored['image_id']}",
                "exit_code": 0,
                "image_id": stored["image_id"],
                "image_url": stored["image_url"],
                "image_prompt": meta["prompt"],
                "image_model": f"edit_image:{action}",
                "image_size": f"{width}x{height}",
                "image_quality": meta["quality"],
            }
        except Exception as e:
            db.rollback()
            return {"error": str(e), "exit_code": 1}
