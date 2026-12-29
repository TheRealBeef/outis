#!/usr/bin/env python3
"""Cake display in every style (room-set fixture, kit: _fixture.py): a glass case on a wooden base, a layer cake and
cupcakes on the upper shelf, croissants and a pie below. Front view, 100 x 130 x 65 cm, floor item.

    python scripts/dev/assets/items/cake_display.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="cake_display", name="cake display", group="objects", subgroup="household",
            tags=["cake display", "pastry case", "display case", "glass case", "cakes", "croissant", "bakery", "cafe",
                  "shop", "fixture"], kind="object", template="object_rigid", size_cm={"h": 130, "w": 100, "d": 65},
            drawn="front", main="wood", tier=2, aliases=["pastry case", "cake cabinet", "bakery display"])
PROPS = {"rounded": {"W": 126, "H": 152, "base": 56, "T": 9, "B": 9, "D": 12, "f": 7},
         "simple": {"W": 126, "H": 152, "base": 56, "T": 7, "B": 8, "D": 12, "f": 6},
         "professional": {"W": 127, "H": 153, "base": 56, "T": 5, "B": 8, "D": 11, "f": 4}}
COLOURS = {
    "rounded": {"wood": "#b8743c", "frame": "#f3e3c8", "plinth": "#5a4636", "glass": "#d8f0f6", "pink": "#ff9fb2",
                "cream": "#fff3da", "choc": "#8a5230", "crust": "#eda544", "red": "#e2453a", "line": "#3a2c22"},
    "simple": {"wood": "#b06f3a", "frame": "#efe0c6", "plinth": "#5b4433", "glass": "#cfe8f0", "pink": "#f58fa6",
               "cream": "#fbf0da", "choc": "#7f4a2b", "crust": "#e09a3c", "red": "#d43f34", "line": "#4a3526"},
    "professional": {"wood": "#8f5f3b", "frame": "#d9d2c4", "plinth": "#5d4a3e", "glass": "#d3e2e6",
                     "pink": "#dc8f9d", "cream": "#f2e8d4", "choc": "#69422b", "crust": "#c98a3e", "red": "#b03b33",
                     "line": "#35302b"},
}


def _cake(r, style, cx, y):
    """A two-layer cake on a stand, a cherry on top."""
    slab(r, style, cx - 4, y - 7, 8, 7, "$frame", shade=False)
    slab(r, style, cx - 22, y - 11, 44, 5, "$frame", shade=False)
    slab(r, style, cx - 18, y - 28, 36, 18, "$choc", shade=False)
    r.rect(cx - 17, y - 20.5, 34, 4.6, "$cream", stroke="none")
    poly(r, style, [[cx - 19, y - 32], [cx + 19, y - 32], [cx + 19, y - 24], [cx + 10, y - 26], [cx + 2, y - 23],
                    [cx - 8, y - 26], [cx - 19, y - 24]], "$pink", rad=2.0)
    r.circle(cx, y - 34, 4, "$red")


def _cupcake(r, style, cx, y, top):
    poly(r, style, [[cx - 9, y - 11], [cx + 9, y - 11], [cx + 6, y], [cx - 6, y]], "$choc", rad=1.5)
    if style == "simple":
        r.poly([[cx - 11, y - 11], [cx - 7, y - 19], [cx, y - 23], [cx + 7, y - 19], [cx + 11, y - 11]], top)
    else:
        r.ellipse(cx, y - 14, 11, 6, top)
        r.ellipse(cx, y - 19, 7, 5, top)


def _croissant(r, style, cx, y):
    """A crescent lying on its tray: a humped roll, two seams."""
    pts = [[cx - 17, y], [cx - 14, y - 9], [cx - 6, y - 15], [cx + 6, y - 15], [cx + 14, y - 9], [cx + 17, y],
           [cx + 9, y - 3], [cx, y - 5], [cx - 9, y - 3]]
    poly(r, style, pts, "$crust", rad=3.0)
    for a, b in (((cx - 5, y - 14), (cx - 7, y - 5)), ((cx + 5, y - 14), (cx + 7, y - 5))):
        r.line([list(a), list(b)], "$crust.shade", 2.2, smooth=False)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, base, T, B, D, f = (P[k] for k in ("W", "H", "base", "T", "B", "D", "f"))
    r = Rig("Cake display", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    plinth(r, style, x0, W, B)
    slab(r, style, x0, -base, W, base - B, "$wood", shade=style != "rounded")
    for i in (1, 2, 3, 4):
        r.rect(x0 + i * W / 5 - 2.3, -base + 8, 4.6, base - B - 16, "$wood.shade", stroke="none")
    slab(r, style, x0, -H, W, H - base, "$frame", shade=False)
    gx, gw, gy, gh = x0 + f, W - 2 * f, -H + T, H - base - T - f
    r.rect(gx, gy, gw, gh, "$glass", r={"rounded": 6, "simple": 0, "professional": 0}[style])
    mid, low = gy + gh * 0.5, gy + gh - 1
    slab(r, style, gx, mid, gw, 5, "$frame", shade=False)
    _cake(r, style, x0 + W * 0.3, mid)
    _cupcake(r, style, x0 + W * 0.61, mid, "$pink")
    _cupcake(r, style, x0 + W * 0.81, mid, "$cream")
    for k in (0.24, 0.52):
        _croissant(r, style, x0 + W * k, low)
    px = x0 + W * 0.79
    poly(r, style, [[px - 17, low - 9], [px + 17, low - 9], [px + 13, low], [px - 13, low]], "$crust", rad=2.0)
    poly(r, style, [[px - 15, low - 9], [px - 9, low - 15], [px + 9, low - 15], [px + 15, low - 9]], "$red", rad=2.0)
    if style != "rounded":
        r.poly([[x0 + W * 0.8, gy + 3], [gx + gw - 3, gy + 3], [gx + gw - 3, gy + 24]], "$glass.light", stroke="none")
    top_band(r, style, x0, -H, W, D, "$frame")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} cake display seen front-on: a glass case on a slatted wooden base, "
                             "a pink-iced chocolate cake and two cupcakes on the upper shelf, two croissants and a "
                             "cherry pie below. Room fixture: floor_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("cake_display", build))
