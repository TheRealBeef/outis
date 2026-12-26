"""Sprite sheets for scene ``sprite`` elements: grid slicing, frame pick, scaled-cell cache."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

Box = Tuple[int, int, int, int]


def grid(sheet_size: Tuple[int, int], cols: Optional[int], rows: Optional[int], frame_w: Optional[float],
         frame_h: Optional[float]) -> Tuple[int, int, float, float]:
    """(cols, rows, cell w, cell h) from cols / rows or frame size (whichever is given; default one row)."""
    W, H = sheet_size
    if frame_w and not cols:
        cols = max(1, int(W // frame_w))
    if frame_h and not rows:
        rows = max(1, int(H // frame_h))
    cols = max(1, int(cols or 1))
    rows = max(1, int(rows or 1))
    cw = float(frame_w) if frame_w else W / cols
    ch = float(frame_h) if frame_h else H / rows
    return cols, rows, cw, ch


def cells(sheet_size: Tuple[int, int], cols, rows, frame_w=None, frame_h=None, count=None) -> List[Box]:
    """Cell boxes, row by row, left to right (first ``count`` only)."""
    cols, rows, cw, ch = grid(sheet_size, cols, rows, frame_w, frame_h)
    out = []
    for r in range(rows):
        for c in range(cols):
            out.append((int(round(c * cw)), int(round(r * ch)), int(round((c + 1) * cw)), int(round((r + 1) * ch))))
    return out[:count] if count else out


def pick(order: List[int], t: float, fps: float, loop, frame: Optional[float] = None) -> int:
    """Cell index at local time ``t`` (or explicit ``frame`` number into ``order``)."""
    n = len(order)
    if n == 0:
        return 0
    k = math.floor(frame) if frame is not None else math.floor(max(0.0, t) * fps + 1e-6)
    if loop is True:
        k %= n
    elif loop is False or loop is None:
        k = min(max(k, 0), n - 1)
    else:
        k = min(max(k, 0), n * max(1, int(loop)) - 1) % n
    return order[max(0, k)]


class Sheets:
    """Per render: sliced, scaled, flipped cells, cached by (ref, cell, size, flips, smooth)."""

    def __init__(self, images: Dict[str, Any]):
        self.images = images
        self.cache: Dict[tuple, Any] = {}
        self.pixels = 0

    def sheet(self, ref: str):
        return self.images.get(ref)

    def cell(self, ref: str, box: Box, size: Tuple[int, int], flip_x: bool, flip_y: bool, smooth: bool):
        from PIL import Image, ImageOps
        key = (ref, box, size, flip_x, flip_y, smooth)
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        src = self.images[ref]
        part = src.crop(box).convert("RGBA")
        resample = Image.Resampling.LANCZOS if smooth else Image.Resampling.NEAREST
        if part.size != size:
            part = part.resize(size, resample)
        if flip_x:
            part = ImageOps.mirror(part)
        if flip_y:
            part = ImageOps.flip(part)
        from src.constants import VISUAL_SCENE_SPRITE_CACHE, VISUAL_SCENE_SPRITE_CACHE_PIXELS
        if len(self.cache) > VISUAL_SCENE_SPRITE_CACHE or self.pixels > VISUAL_SCENE_SPRITE_CACHE_PIXELS:
            self.cache.clear()
            self.pixels = 0
        self.cache[key] = part
        self.pixels += part.width * part.height
        return part
