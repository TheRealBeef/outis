#!/usr/bin/env python3
"""Tool board (a wall panel with saw, hammer, spanners, screwdrivers, pliers and square on hooks) in every style, from
the room fixture kit (_fixture.py). Drawn front-on. Real size 170 x 90 x 8 cm; wall item, its bottom 125 cm above the floor.

    python scripts/dev/assets/items/tool_board.py [--save]
"""
from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, fillet  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="tool_board", name="tool board", group="objects", subgroup="tool",
            tags=["tool board", "tool wall", "tools", "pegboard", "saw", "hammer", "spanner", "workshop", "garage", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 90, "w": 170, "d": 8}, drawn="front", main="board", tier=2,
            aliases=["tool rack", "tool pegboard", "wall of tools"])
PROPS = {"rounded": {"W": 230, "H": 122, "t": 7, "hole": 2.0}, "simple": {"W": 230, "H": 122, "t": 6, "hole": 1.8},
         "professional": {"W": 230, "H": 122, "t": 4, "hole": 1.4}}
COLOURS = {
    "rounded": {"board": "#6fcf97", "wood": "#c98a4b", "grip": "#f0a33c", "red": "#e8694f", "metal": "#d5dde4",
                "steel": "#8f9aa5", "line": "#3a2c22"},
    "simple": {"board": "#4fbf86", "wood": "#b97b3f", "grip": "#eb9a2d", "red": "#d95a43", "metal": "#d5dce2",
               "steel": "#87929d", "line": "#3f3a36"},
    "professional": {"board": "#6fa58a", "wood": "#8a6040", "grip": "#b9803f", "red": "#a9483a", "metal": "#d3d9de",
                     "steel": "#7e8891", "line": "#33302d"},
}


def _dots(pts, q):
    """Round dots (peg holes, hooks) as one path."""
    ring = [(q * math.cos(k * math.pi / 5), q * math.sin(k * math.pi / 5)) for k in range(10)]
    return " ".join("M " + " L ".join(f"{x + a:.1f} {y + b:.1f}" for a, b in ring) + " Z" for x, y in pts)


def _saw(r, style, x, y):
    """A hand saw hanging level, the handle left, teeth down."""
    n = 6 if style == "rounded" else 11
    teeth = []
    for i in range(n + 1):
        u = i / n
        teeth.append([x + 92 - 64 * u, y + 17 + 7 * u])
        if i < n:
            u += 0.5 / n
            teeth.append([x + 92 - 64 * u, y + (25 if style == "rounded" else 21) + 7 * u])
    pts = [[x + 24, y + 2], [x + 92, y + 6]] + teeth
    r.poly(fillet(pts, 1.6, 6) if style == "rounded" else pts, "$metal")
    poly(r, style, [[x, y - 1], [x + 22, y - 1], [x + 33, y + 6], [x + 31, y + 24], [x + 20, y + 30], [x + 4, y + 30],
                    [x - 1, y + 22], [x + 4, y + 13]], "$wood", rad=5.0)
    r.ellipse(x + 15, y + 14, 6.5, 7.5, "$board")


def _hammer(r, style, x, y):
    slab(r, style, x - 4, y + 5, 8, 47, "$grip", shade=style == "professional")
    poly(r, style, [[x - 17, y], [x - 8, y - 5], [x + 12, y - 5], [x + 12, y - 7], [x + 18, y - 7], [x + 18, y + 9],
                    [x + 12, y + 9], [x + 12, y + 7], [x - 6, y + 7], [x - 17, y + 4]], "$steel", rad=2.0)


def _spanner(r, style, x, y, n):
    """A combination spanner hanging by its ring, the open jaw down: one outline with the ring's hole."""
    w, q, k = n * 0.085, n * 0.17, n * 0.2
    ring = [[x + q * math.sin(math.radians(a)), y - q * math.cos(math.radians(a))] for a in range(-150, 151, 15)]
    hole = [[x + q * 0.5 * math.sin(math.radians(a)), y - q * 0.5 * math.cos(math.radians(a))] for a in range(0, 360, 30)]
    pts = ring + [[x + w, y + n * 0.68], [x + k, y + n * 0.82], [x + k, y + n], [x + k * 0.45, y + n * 1.03],
                  [x + k * 0.42, y + n * 0.88], [x - k * 0.42, y + n * 0.88], [x - k * 0.45, y + n * 1.03], [x - k, y + n],
                  [x - k, y + n * 0.82], [x - w, y + n * 0.68]]
    poly(r, style, pts, "$metal", rad=1.0, holes=[hole])


def _driver(r, style, x, y, fill, n):
    slab(r, style, x - 3, y + 18, 6, n - 18, "$steel", shade=False)
    slab(r, style, x - 5.5, y, 11, 21, fill, shade=style == "professional")


def _pliers(r, style, x, y):
    for s in (-1, 1):
        poly(r, style, [[x + s * 1, y + 15], [x + s * 7, y + 19], [x + s * 11, y + 44], [x + s * 6, y + 45],
                        [x + s * 3, y + 24], [x - s * 2, y + 19]], "$red", rad=2.0)
        poly(r, style, [[x + s * 0.6, y - 3], [x + s * 4, y - 2], [x + s * 8, y + 12], [x + s * 4, y + 19], [x, y + 17]], "$steel",
             rad=1.5)
    r.circle(x, y + 13, 3.2, "$metal")


def _square(r, style, x, y):
    slab(r, style, x, y + 5, 9, 34, "$metal", shade=False)
    slab(r, style, x - 1, y - 5, 38, 11, "$wood", shade=False)


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Tool board", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    W, H, t = P["W"], P["H"], P["t"]
    x0 = -W / 2
    slab(r, style, x0, -H, W, H, "$wood", shade=False)
    slab(r, style, x0 + t, -H + t, W - 2 * t, H - 2 * t, "$board", shade=False)
    nx, ny = 15, 7
    for j in range(ny):
        y = -H + t + 8 + j * (H - 2 * t - 16) / (ny - 1)
        r.path(_dots([(x0 + t + 9 + i * (W - 2 * t - 18) / (nx - 1), y) for i in range(nx)], P["hole"]), "$board.shade",
               stroke="none")
    top, low = -H + t + 13, -H / 2 + 6
    _saw(r, style, x0 + 17, top)
    for i, n in enumerate((39, 34, 29, 25)):
        _spanner(r, style, 13 + i * 16, top + 3, n)
    _hammer(r, style, W / 2 - 25, top + 2)
    for i, (fill, n) in enumerate((("$red", 48), ("$grip", 42), ("$red", 36), ("$grip", 31))):
        _driver(r, style, x0 + 24 + i * 17, low, fill, n)
    _pliers(r, style, -14, low)
    _square(r, style, 16, low + 8)
    r.ring(86, low + 27, 16, 7.5, "$grip")
    r.path(_dots([(x0 + 28, top + 4)] + [(13 + i * 16, top - 1) for i in range(4)] + [(86, low + 16)], 2.6), "$steel",
           stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} tool board seen front-on: a green pegboard in a wooden frame with a hand "
                             "saw, spanners, a hammer, screwdrivers, pliers, a try square and a coiled cable on hooks. Room "
                             "fixture: hangs on a wall over a workbench.")
    return r


if __name__ == "__main__":
    sys.exit(run("tool_board", build))
