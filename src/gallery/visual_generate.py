"""``{"generate": "prompt"}`` inside visual-tool args (a scene / recipe background, image, logo or texture):
made with the image model through generate_image's own path, then used by Gallery image id.

Gate: only inside a chat turn whose contract can run ``generate_image`` (same switches, privileges and admin
setting); the trust gate already sees such a visual-tool call with generate_image's effects
(``trust.capabilities.capabilities_for_action``). Cache: an earlier image of this owner with the same prompt and
size is reused (the Gallery is the cache; deleting the image drops it). The stored spec keeps the image id, so
re-renders never call the model.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from src.gallery.visuals.schema import VisualError

KEY = "generate"


def wants(value: Any) -> bool:
    """True when ``value`` (any args tree) holds a {"generate": ...} request."""
    return bool(_find(value))


def _is_request(d: Any) -> bool:
    return isinstance(d, dict) and isinstance(d.get(KEY), str) and bool(d[KEY].strip())


def _find(value: Any, path: str = "") -> List[Tuple[str, Dict[str, Any]]]:
    out: List[Tuple[str, Dict[str, Any]]] = []
    if _is_request(value):
        out.append((path, value))
    elif isinstance(value, dict):
        for k, v in value.items():
            out += _find(v, f"{path}.{k}" if path else str(k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            out += _find(v, f"{path}[{i}]")
    return out


def size_for(req: Dict[str, Any], width: Optional[float], height: Optional[float]) -> str:
    """Request size: given ``size`` "WxH", else landscape / portrait / square from the canvas."""
    from src.constants import VISUAL_GENERATE_SIZES
    given = str(req.get("size") or "").strip().lower()
    if given:
        return given
    if width and height:
        ratio = float(width) / float(height)
        if ratio >= 1.2:
            return VISUAL_GENERATE_SIZES["landscape"]
        if ratio <= 0.83:
            return VISUAL_GENERATE_SIZES["portrait"]
    return VISUAL_GENERATE_SIZES["square"]


def cached(owner: Optional[str], prompt: str, size: str) -> Optional[str]:
    """Id of this owner's live image-model picture made from ``prompt`` at ``size``, else None."""
    from core.database import GalleryImage, SessionLocal
    from src.constants import GALLERY_ORIGIN_IMAGE_MODEL
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.is_active == True,  # noqa: E712
                                          GalleryImage.prompt == prompt, GalleryImage.size == size,
                                          GalleryImage.origin == GALLERY_ORIGIN_IMAGE_MODEL)
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.order_by(GalleryImage.created_at.desc()).first()
        return row.id if row is not None else None


def _gate() -> None:
    from src.tools.turn_contract import active_turn_contract
    contract = active_turn_contract()
    if contract is None:
        raise VisualError('generate: pictures are generated only in a chat turn; give a Gallery image id instead '
                          'of {"generate": ...}.')
    if "generate_image" not in contract.executable:
        why = (contract.reasons or {}).get("generate_image") or "image generation is off for this chat"
        raise VisualError(f"generate: {why}. Use a Gallery image id or wiki path instead, or a gradient / colour "
                          "background.")


async def resolve(fields: Any, *, owner: Optional[str], session_id: Optional[str],
                  width: Optional[float] = None, height: Optional[float] = None) -> Tuple[Any, List[str]]:
    """(fields with every {"generate": prompt} replaced by a Gallery image id, notes). VisualError when the gate
    refuses or the image model fails."""
    import copy
    import json
    hits = _find(fields)
    if not hits:
        return fields, []
    from src.constants import VISUAL_GENERATE_MAX
    if len(hits) > VISUAL_GENERATE_MAX:
        raise VisualError(f"generate: {len(hits)} pictures asked for; at most {VISUAL_GENERATE_MAX} per call.")
    _gate()
    import asyncio
    out = copy.deepcopy(fields)
    notes: List[str] = []
    done: Dict[Tuple[str, str], str] = {}
    for path, req in _find(out):
        prompt = req[KEY].strip()[:1000]
        size = size_for(req, width, height)
        image_id = done.get((prompt, size)) or await asyncio.to_thread(cached, owner, prompt, size)
        if image_id:
            if (prompt, size) not in done:
                notes.append(f"{path}: reused the picture made earlier from that prompt (Gallery image {image_id}).")
        else:
            from src.agent.ai_interaction import do_generate_image
            args = {"prompt": prompt, "size": size}
            for k in ("model", "quality", "style", "seed"):
                if req.get(k) not in (None, ""):
                    args[k] = req[k]
            res = await do_generate_image(json.dumps(args), session_id=session_id, owner=owner)
            if not isinstance(res, dict) or res.get("error") or not res.get("image_id"):
                msg = (res or {}).get("error") if isinstance(res, dict) else ""
                raise VisualError(f"generate ({path}): the image model failed: {msg or 'no image returned'}. "
                                  "Use a gradient / colour background or a Gallery image id instead.")
            image_id = str(res["image_id"])
            notes.append(f"{path}: generated a picture for {prompt[:80]!r} (Gallery image {image_id}; the same "
                         "prompt reuses it).")
        done[(prompt, size)] = image_id
        _replace(out, path, req, image_id)
    return out, notes


def _replace(tree: Any, path: str, req: Dict[str, Any], image_id: str) -> None:
    """Put ``image_id`` where ``req`` sits: a whole {"generate"} value becomes the id string; extra keys
    (fit, dim, blur, ...) stay beside it as {"image": id, ...}."""
    extra = {k: v for k, v in req.items() if k not in (KEY, "size", "quality", "model", "style", "seed")}
    value: Any = {**extra, "image": image_id} if extra else image_id

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if v is req:
                    node[k] = value
                    return True
                if walk(v):
                    return True
        elif isinstance(node, list):
            for i, v in enumerate(node):
                if v is req:
                    node[i] = value
                    return True
                if walk(v):
                    return True
        return False
    walk(tree)
