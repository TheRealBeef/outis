#!/usr/bin/env python3
"""nightstand (a bedside table with its lamp and books) in every style. Drawn front-on: two drawers on short legs,
the top a thin band, a table lamp (state on glows) and two books. Real size 45 x 40 cm, 95 cm with the lamp.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/nightstand.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab, top_band  # noqa: E402

META = dict(id="nightstand", name="nightstand", group="objects", subgroup="household",
            tags=["nightstand", "bedside table", "bedside lamp", "table lamp", "bedroom", "furniture", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 95, "w": 45, "d": 40}, drawn="front",
            main="wood", tier=2, aliases=["bedside table", "bedside cabinet", "night table"])
PROPS = {"rounded": {"W": 88, "H": 100, "T": 10, "D": 13, "L": 14, "g": 5, "S": 48, "s": 7},
         "simple": {"W": 88, "H": 100, "T": 8, "D": 12, "L": 14, "g": 4, "S": 48, "s": 5},
         "professional": {"W": 88, "H": 100, "T": 6, "D": 12, "L": 15, "g": 4, "S": 46, "s": 4}}
COLOURS = {
    "rounded": {"wood": "#c98a4b", "metal": "#b8c2cc", "shade": "#ffd98a", "book": "#d2483f", "book2": "#5aa356",
                "line": "#3a2c22"},
    "simple": {"wood": "#c98a4b", "metal": "#b8c0c8", "shade": "#ffd98a", "book": "#d2483f", "book2": "#5aa356",
               "line": "#4a3a2c"},
    "professional": {"wood": "#9a6440", "metal": "#c9d0d7", "shade": "#efd9a6", "book": "#b84a40",
                     "book2": "#4f8f4b", "line": "#3d2f24"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, T, D, L, g, S, s = (P[n] for n in ("W", "H", "T", "D", "L", "g", "S", "s"))
    r = Rig("Nightstand", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    for lx in (x0 + 5, W / 2 - 5 - 9):
        slab(r, style, lx, -L - 4, 9, L + 4, "$wood.shade", shade=False)
    slab(r, style, x0 + 2, -H + T, W - 4, H - T - L, "$wood.shade", shade=False)
    dh = (H - T - L - 3 * g) / 2
    for i in range(2):
        y = -H + T + g + i * (dh + g)
        slab(r, style, x0 + 2 + g, y, W - 4 - 2 * g, dh, "$wood", shade=style == "simple")
        slab(r, style, -12, y + dh / 2 - 3, 24, 6, "$metal", shade=False)
    top_band(r, style, x0 - 3, -H, W + 6, D, "$wood")
    slab(r, style, x0 - 3, -H, W + 6, T, "$wood", shade=False)
    base = -H - D * 0.4
    for i, (bw, fill) in enumerate(((36, "$book"), (30, "$book2"))):
        slab(r, style, W * 0.23 - bw / 2, base - 8 * (i + 1), bw, 8, fill, shade=False)
    r.part("lamp", [-W * 0.2, base], parent="body", z=1)
    lx, top = -W * 0.2, base - 78
    r.rect(lx - s / 2, top + S - 6, s, base - top - S + 4, "$metal", r=s / 2 if style == "rounded" else 0)
    r.ellipse(lx, base - 2, 14, 5, "$metal")
    cone = [[lx - 27, top + S], [lx + 27, top + S], [lx + 16, top], [lx - 16, top]]
    poly(r, style, cone, "$shade", rad=5.0)
    if style != "rounded":
        r.poly([[lx + 8, top + S - 2], [lx + 25, top + S - 2], [lx + 15, top + 2], [lx + 5, top + 2]],
               "$shade.shade", stroke="none")
    r.part("light", [lx, top + S * 0.6], parent="lamp", z=-1)
    r.view("front", {})
    r.state("off", {})
    r.state("on", {})
    r.glow([lx, top + S * 0.6], 40, "#ffe27a", states=("on",), parent="light", rays=0)
    r.data["description"] = (f"{style.capitalize()} bedside table seen front-on: two wooden drawers on short legs, a "
                             "table lamp with a cream yellow shade (state on glows) and two books on top. Room "
                             "furniture: floor_back_* slots beside a bed.")
    return r


if __name__ == "__main__":
    sys.exit(run("nightstand", build))
