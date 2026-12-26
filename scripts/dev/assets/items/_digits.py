"""Shared day / dial numbers for asset builders (calendars, clocks, signs).

    from _digits import number_strokes, block_digits
    for s in number_strokes(cx, cy, h, "14"):          # rounded / professional: centre-line strokes
        r.line(s, "$num", 10, smooth=False)
    for q in block_digits(cx, cy, h, 9, "17"):          # simple: straight-sided quads, t = bar thickness
        r.poly(q, "$num", stroke="none")

Strokes are point lists in rig px; blocks are closed quads / polys. ``glyphs`` overrides single stroke glyphs
(0..1 box, y down) where an item wants its own cut.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

Pt = Tuple[float, float]

STROKES: Dict[str, List[List[Pt]]] = {
    "0": [[(0.5, 0.0), (0.92, 0.18), (0.92, 0.82), (0.5, 1.0), (0.08, 0.82), (0.08, 0.18), (0.5, 0.0)]],
    "1": [[(0.25, 0.22), (0.6, 0.0), (0.6, 1.0)]],
    "2": [[(0.06, 0.2), (0.5, 0.0), (0.92, 0.22), (0.9, 0.42), (0.06, 1.0), (1.0, 1.0)]],
    "3": [[(0.06, 0.06), (0.92, 0.06), (0.45, 0.44), (0.92, 0.62), (0.88, 0.9), (0.45, 1.0), (0.04, 0.88)]],
    "4": [[(0.75, 1.0), (0.75, 0.0), (0.0, 0.68), (1.0, 0.68)]],
    "5": [[(0.92, 0.0), (0.12, 0.0), (0.08, 0.44), (0.6, 0.4), (0.94, 0.66), (0.6, 1.0), (0.04, 0.9)]],
    "6": [[(0.84, 0.04), (0.3, 0.2), (0.08, 0.68), (0.4, 1.0), (0.88, 0.84), (0.84, 0.5), (0.4, 0.44), (0.1, 0.62)]],
    "7": [[(0.0, 0.0), (1.0, 0.0), (0.38, 1.0)]],
    "8": [[(0.5, 0.48), (0.12, 0.26), (0.5, 0.0), (0.88, 0.26), (0.5, 0.48), (0.06, 0.74), (0.5, 1.0),
           (0.94, 0.74), (0.5, 0.48)]],
    "9": [[(0.9, 0.38), (0.6, 0.56), (0.12, 0.4), (0.2, 0.08), (0.6, 0.0), (0.92, 0.3), (0.7, 0.8), (0.16, 0.98)]],
}


def number_strokes(cx: float, cy: float, h: float, text: str = "14", gap: float = 0.18, aspect: float = 0.62,
                   glyphs: Optional[Dict[str, List[List[Pt]]]] = None) -> List[List[Pt]]:
    """``text`` as stroke point lists centred on cx, cy, ``h`` tall (each digit ``aspect`` x h wide)."""
    table = {**STROKES, **(glyphs or {})}
    w = h * aspect
    total = len(text) * w + (len(text) - 1) * gap * h
    out = []
    for i, ch in enumerate(text):
        x0 = cx - total / 2 + i * (w + gap * h)
        for s in table[ch]:
            out.append([(x0 + u * w, cy - h / 2 + v * h) for u, v in s])
    return out


def _block(ch: str, x: float, top: float, bot: float, w: float, h: float, t: float) -> List[Sequence[Pt]]:
    if ch == "1":
        return [[(x + w * 0.6 - t / 2, top), (x + w * 0.6 + t / 2, top), (x + w * 0.6 + t / 2, bot),
                 (x + w * 0.6 - t / 2, bot), (x + w * 0.6 - t / 2, top + t * 1.6), (x + w * 0.12, top + t * 2.2),
                 (x + w * 0.12, top + t * 1.1)]]
    if ch == "4":
        bar_y = top + h * 0.6
        return [[(x + w - t * 1.4, top), (x + w - t * 0.4, top), (x + w - t * 0.4, bot), (x + w - t * 1.4, bot)],
                [(x, top), (x + t, top), (x + t, bar_y), (x, bar_y)],
                [(x, bar_y), (x + w, bar_y), (x + w, bar_y + t), (x, bar_y + t)]]
    if ch == "7":
        return [[(x, top), (x + w, top), (x + w, top + t), (x, top + t)],
                [(x + w - t * 1.05, top + t * 0.5), (x + w, top + t * 0.5), (x + w * 0.38 + t * 0.5, bot),
                 (x + w * 0.38 - t * 0.55, bot)]]
    if ch == "0":
        return [[(x, top), (x + w, top), (x + w, top + t), (x, top + t)], [(x, bot - t), (x + w, bot - t), (x + w, bot), (x, bot)],
                [(x, top), (x + t, top), (x + t, bot), (x, bot)], [(x + w - t, top), (x + w, top), (x + w, bot), (x + w - t, bot)]]
    if ch in _SEGS:
        mid = (top + bot) / 2
        bars = {"a": (x, top, x + w, top + t), "d": (x, bot - t, x + w, bot), "g": (x, mid - t / 2, x + w, mid + t / 2),
                "f": (x, top, x + t, mid + t / 2), "b": (x + w - t, top, x + w, mid + t / 2),
                "e": (x, mid - t / 2, x + t, bot), "c": (x + w - t, mid - t / 2, x + w, bot)}
        return [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)] for x0, y0, x1, y1 in (bars[k] for k in _SEGS[ch])]
    raise ValueError(f"block digit {ch!r}: 0-9 only")


_SEGS = {"2": "abged", "3": "abgcd", "5": "afgcd", "6": "afgedc", "8": "abcdefg", "9": "abfgcd"}


def block_digits(cx: float, cy: float, h: float, t: float, text: str = "14", gap: float = 0.2,
                 aspect: float = 0.6) -> List[Sequence[Pt]]:
    """``text`` as straight-sided block quads (simple style), centred on cx, cy, ``h`` tall, bars ``t`` thick."""
    w = h * aspect
    g = h * gap
    x = cx - (len(text) * w + (len(text) - 1) * g) / 2
    top, bot = cy - h / 2, cy + h / 2
    out: List[Sequence[Pt]] = []
    for ch in text:
        out += _block(ch, x, top, bot, w, h, t)
        x = x + w + g
    return out
