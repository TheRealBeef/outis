#!/usr/bin/env python3
"""Shop shelves (a tall gondola unit, three shelves of tins, boxes, bottles and bags under a green header) in every
style, from the room fixture kit (_fixture.py). Drawn front-on. Real size 200 x 190 x 45 cm; floor item, against a
wall. ``good`` / ``row`` draw the packed goods the other shop fixtures use too.

    python scripts/dev/assets/items/shop_shelves.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, poly, run, slab  # noqa: E402

META = dict(id="shop_shelves", name="shop shelves", group="objects", subgroup="household",
            tags=["shop shelves", "shelves", "gondola", "groceries", "shop", "store", "supermarket", "goods", "tins",
                  "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 190, "w": 200, "d": 45}, drawn="front", main="case",
            tier=2, aliases=["store shelves", "supermarket shelf", "grocery shelves"])
PROPS = {"rounded": {"W": 246, "H": 234, "t": 9, "B": 12, "head": 22, "s": 8},
         "simple": {"W": 246, "H": 234, "t": 8, "B": 12, "head": 22, "s": 8},
         "professional": {"W": 246, "H": 234, "t": 6, "B": 11, "head": 20, "s": 8}}
GOODS = {
    "rounded": {"red": "#e8443a", "blue": "#3d8bff", "green": "#5cc46a", "yellow": "#ffd23f", "orange": "#ff9a3d",
                "label": "#fffaf0", "line": "#3a2c22"},
    "simple": {"red": "#d9483b", "blue": "#3f86e0", "green": "#5aa356", "yellow": "#f5c93a", "orange": "#ee8a35",
               "label": "#faf6ec", "line": "#4f4238"},
    "professional": {"red": "#c94a3f", "blue": "#3a7cc4", "green": "#4e9a58", "yellow": "#e2b843",
                     "orange": "#d98243", "label": "#f5f2ea", "line": "#3d3a36"},
}
CASE = {"rounded": {"case": "#f4ead8", "sign": "#3fae62", "plinth": "#5a4636"},
        "simple": {"case": "#efe9dc", "sign": "#3f9a55", "plinth": "#6b5442"},
        "professional": {"case": "#e9e6df", "sign": "#3c8a50", "plinth": "#625b54"}}
# per shelf, left to right: (kind, facings, width, share of the shelf's clear height, colour)
STOCK = [
    [("box", 3, 33, 0.88, "$yellow"), ("box", 3, 31, 0.8, "$blue")],
    [("bottle", 4, 21, 0.9, "$green"), ("bottle", 5, 21, 0.82, "$orange")],
    [("tin", 3, 29, 0.62, "$red"), ("bag", 3, 37, 0.88, "$blue")],
]


def goods(style, *leave):
    """The goods' colours without the ones a fixture does not use (a style allows 10 colours)."""
    return {k: v for k, v in GOODS[style].items() if k not in leave}


def good(r, style, kind, x, y, w, h, fill):
    """One pack standing on y (its bottom), left edge x: tin | box | bag (each with a label), bottle (plain)."""
    flat = {"stroke": "none"}
    cx = x + w / 2
    if kind in ("tin", "box"):
        slab(r, style, x, y - h, w, h, fill, shade=False)
        if kind == "tin" or style == "professional":
            a, b = (0.7, 0.4) if kind == "tin" else (0.84, 0.34)
            r.rect(x + 1.5, y - h * a, w - 3, h * b, "$label", **flat)
        elif style == "rounded":
            r.circle(cx, y - h * 0.56, w * 0.29, "$label", **flat)
        else:
            r.poly([[x + 1.5, y - h * 0.3], [x + w - 1.5, y - h * 0.5], [x + w - 1.5, y - h * 0.82],
                    [x + 1.5, y - h * 0.62]], "$label", **flat)
    elif kind == "bottle":
        n = w * 0.2
        poly(r, style, [[x, y], [x, y - h * 0.58], [cx - n, y - h * 0.8], [cx - n, y - h], [cx + n, y - h],
                        [cx + n, y - h * 0.8], [x + w, y - h * 0.58], [x + w, y]], fill, rad=3.0)
    else:
        k = w * 0.1
        poly(r, style, [[x + k, y], [x, y - h * 0.45], [x + k, y - h * 0.86], [x, y - h], [x + w, y - h],
                        [x + w - k, y - h * 0.86], [x + w, y - h * 0.45], [x + w - k, y]], fill, rad=3.0)
        if style == "simple":
            r.poly([[cx, y - h * 0.72], [cx + w * 0.3, y - h * 0.45], [cx, y - h * 0.18],
                    [cx - w * 0.3, y - h * 0.45]], "$label", **flat)
        else:
            r.ellipse(cx, y - h * 0.44, w * 0.29, h * 0.2, "$label", **flat)


def row(r, style, x0, x1, y, clear, stock, gap=1.5):
    """A shelf's goods standing on y between x0 and x1: blocks of the same pack, the spare width between blocks."""
    used = sum(n * (w + gap) for _k, n, w, _s, _f in stock)
    spare = (x1 - x0 - used) / (len(stock) + 1)
    if spare < 0:
        raise ValueError(f"goods {used:.0f} px on a shelf of {x1 - x0:.0f}")
    x = x0 + spare
    for kind, n, w, share, fill in stock:
        for _ in range(n):
            good(r, style, kind, x, y, w, clear * share, fill)
            x += w + gap
        x += spare


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, t, B, head, s = (P[k] for k in ("W", "H", "t", "B", "head", "s"))
    r = Rig("Shop shelves", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours={**CASE[style], **GOODS[style]})
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    plinth(r, style, x0, W, B)
    slab(r, style, x0, -H + head - 4, W, H - head + 4 - B, "$case", shade=False)
    top = -H + head
    ih = (H - head - B) / len(STOCK)
    for i, stock in enumerate(STOCK):
        y0 = top + i * ih
        r.rrect(x0 + t, y0, W - 2 * t, ih - s, {"rounded": 6, "simple": 1, "professional": 1}[style], "$case.shade")
        row(r, style, x0 + t + 1, -x0 - t - 1, y0 + ih - s, ih - s, stock)
        slab(r, style, x0 + 2, y0 + ih - s, W - 4, s, "$case", shade=False)
    slab(r, style, x0 - 3, -H, W + 6, head, "$sign", shade=False, gloss=style == "professional")
    r.rect(x0 + 12, -H + head * 0.34, W - 24, head * 0.32, "$label", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} shop shelves seen front-on: a tall cream unit with a green header and "
                             "three shelves packed with cereal boxes, bottles, tins and bags."
                             " Room fixture: stands in a floor_back_* slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("shop_shelves", build))
