"""Diagram canvas size (``canvas`` field / setting ``visual_canvas``): fit the drawing, keep the template
width, or a fixed width x height."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from src.gallery.visuals.schema import VisualError


def mode(d: Dict[str, Any]) -> str:
    """Per-call ``canvas`` field, else the setting, else the default."""
    from src.constants import VISUAL_CANVAS_DEFAULT, VISUAL_CANVAS_MODES
    raw = str(d.get("canvas") or "").strip().lower()
    if raw:
        return raw
    try:
        from src.settings.read import setting_choice
        return setting_choice("visual_canvas", ("fit", "template")) or VISUAL_CANVAS_DEFAULT
    except Exception:
        return VISUAL_CANVAS_DEFAULT if VISUAL_CANVAS_DEFAULT in VISUAL_CANVAS_MODES else "template"


def _full(s, width: float) -> bool:
    """Page-wide rect (accent bar, header band)."""
    return s.kind == "rect" and s.data["x"] <= 0.5 and s.data["w"] >= width - 1


def move(shape, dx: float, dy: float = 0.0) -> None:
    d, k = shape.data, shape.kind
    if k in ("rect", "text"):
        d["x"] += dx
        d["y"] += dy
    elif k in ("polyline", "polygon"):
        d["points"] = [(x + dx, y + dy) for x, y in d["points"]]
    elif k == "bezier":
        d["segs"] = [tuple((p[0] + dx, p[1] + dy) for p in seg) for seg in d["segs"]]
    elif k in ("circle", "wedge"):
        d["cx"] += dx
        d["cy"] += dy


def apply(canvas, how: str, body: List[Any], pad: float, height: Optional[float] = None) -> None:
    """Resize ``canvas`` in place. ``body`` = the template body's shapes (header / footer excluded)."""
    from src.constants import VISUAL_CANVAS_FIT_MIN_WIDTH, VISUAL_CANVAS_MAX_HEIGHT
    from src.gallery.visuals.animate import _union, shape_bbox
    if how == "fixed":
        if height:
            h = min(float(height), float(VISUAL_CANVAS_MAX_HEIGHT))
            if h > canvas.height:
                dy = (h - canvas.height) / 2
                for s in body:
                    move(s, 0, dy)
                canvas.height = math.ceil(h)
        return
    if how != "fit":
        return
    width = canvas.width
    core = [s for s in body if "_part" in s.data and not _full(s, width)] or \
        [s for s in body if not _full(s, width)]
    box = _union([shape_bbox(s) for s in core])
    if not box:
        return
    dx = pad - box[0]
    if dx < -0.5:
        for s in core:
            move(s, dx)
    right = max((b[2] for b in (shape_bbox(s) for s in canvas.shapes if not _full(s, width)) if b), default=width)
    new_w = max(float(VISUAL_CANVAS_FIT_MIN_WIDTH), math.ceil(right + pad))
    if new_w < width:
        canvas.width = new_w
        for s in canvas.shapes:
            if _full(s, width):
                s.data["w"] = new_w


def check(d: Dict[str, Any]) -> str:
    """Validated canvas mode for a template's fields."""
    how = mode(d)
    if how not in ("fit", "template", "fixed"):
        raise VisualError(f"canvas must be fit, template or fixed (got {how!r}).")
    return how
