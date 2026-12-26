"""The app icon set (static/js/ui/widgets/icons.js) drawn by Pillow for scene ``icon`` elements. 24 grid,
stroke 2, round caps; brand marks left out."""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from functools import lru_cache
from typing import Dict, List, Tuple

from src.gallery.visuals import geom

_ENTRY = re.compile(r"^\s*'([a-z0-9-]+)':\s*'(<[^']*)',\s*$", re.M)
GRID = 24.0


@lru_cache(maxsize=1)
def _registry() -> Dict[str, str]:
    from src.constants import STATIC_DIR
    path = os.path.join(STATIC_DIR, "js", "ui", "widgets", "icons.js")
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return {}
    return {m.group(1): m.group(2) for m in _ENTRY.finditer(text) if not m.group(1).startswith("brand-")}


def names() -> List[str]:
    return sorted(_registry())


def has(name: str) -> bool:
    return str(name or "") in _registry()


def _f(el, key: str, default: float = 0.0) -> float:
    try:
        return float(el.get(key, default))
    except (TypeError, ValueError):
        return default


def _circle(cx, cy, rx, ry) -> List[geom.Point]:
    import math
    steps = 48
    return [(cx + rx * math.cos(2 * math.pi * i / steps), cy + ry * math.sin(2 * math.pi * i / steps))
            for i in range(steps)]


def _rect_path(el) -> str:
    x, y, w, h = _f(el, "x"), _f(el, "y"), _f(el, "width"), _f(el, "height")
    r = min(_f(el, "rx", _f(el, "ry")), w / 2, h / 2)
    if r <= 0:
        return f"M{x} {y}H{x + w}V{y + h}H{x}Z"
    return (f"M{x + r} {y}H{x + w - r}A{r} {r} 0 0 1 {x + w} {y + r}V{y + h - r}"
            f"A{r} {r} 0 0 1 {x + w - r} {y + h}H{x + r}A{r} {r} 0 0 1 {x} {y + h - r}"
            f"V{y + r}A{r} {r} 0 0 1 {x + r} {y}Z")


@lru_cache(maxsize=256)
def shapes(name: str) -> Tuple[Tuple[Tuple[Tuple[float, float], ...], bool, bool], ...]:
    """((points, closed, filled), ...) on the 24 grid."""
    inner = _registry().get(name)
    if inner is None:
        return ()
    root = ET.fromstring(f"<g>{inner}</g>")
    out = []
    for el in root.iter():
        tag = el.tag
        filled = el.get("fill") not in (None, "none")
        subs: List[geom.SubPath] = []
        if tag == "path":
            subs = geom.parse(el.get("d", ""))
        elif tag == "circle":
            subs = [(_circle(_f(el, "cx"), _f(el, "cy"), _f(el, "r"), _f(el, "r")), True)]
        elif tag == "ellipse":
            subs = [(_circle(_f(el, "cx"), _f(el, "cy"), _f(el, "rx"), _f(el, "ry")), True)]
        elif tag == "rect":
            subs = geom.parse(_rect_path(el))
        elif tag == "line":
            subs = [([(_f(el, "x1"), _f(el, "y1")), (_f(el, "x2"), _f(el, "y2"))], False)]
        elif tag in ("polyline", "polygon"):
            nums = [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", el.get("points", ""))]
            pts = list(zip(nums[0::2], nums[1::2]))
            if len(pts) >= 2:
                subs = [(pts, tag == "polygon")]
        for pts, closed in subs:
            out.append((tuple(pts), closed, filled))
    return tuple(out)
