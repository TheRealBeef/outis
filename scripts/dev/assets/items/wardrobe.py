#!/usr/bin/env python3
"""wardrobe (two doors over a long drawer) in every style. Drawn front-on: a cornice, two tall doors with handles by the
middle, a drawer, a plinth. Real size 200 x 110 x 60 cm; floor item, 60 cm clear in front of its doors.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/wardrobe.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, run, slab  # noqa: E402

META = dict(id="wardrobe", name="wardrobe", group="objects", subgroup="household",
            tags=["wardrobe", "closet", "clothes cupboard", "armoire", "bedroom", "furniture", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 200, "w": 110, "d": 60}, drawn="front",
            main="wood", tier=2, aliases=["closet", "armoire", "clothes cupboard"])
PROPS = {"rounded": {"W": 154, "H": 290, "C": 15, "B": 11, "g": 6, "R": 46},
         "simple": {"W": 156, "H": 290, "C": 12, "B": 10, "g": 5, "R": 46},
         "professional": {"W": 156, "H": 290, "C": 11, "B": 10, "g": 3, "R": 44}}
COLOURS = {
    "rounded": {"wood": "#d9a066", "metal": "#b8c2cc", "plinth": "#5a4636", "line": "#3a2c22"},
    "simple": {"wood": "#d9a066", "metal": "#b8c0c8", "plinth": "#6b5442", "line": "#4a3a2c"},
    "professional": {"wood": "#a8714a", "metal": "#c9d0d7", "plinth": "#5d4a3e", "line": "#3d2f24"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, C, B, g, R = (P[n] for n in ("W", "H", "C", "B", "g", "R"))
    r = Rig("Wardrobe", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    plinth(r, style, x0, W, B)
    slab(r, style, x0, -H + C, W, H - C - B, "$wood.shade", shade=False)
    dw = (W - 3 * g) / 2
    dh = H - C - B - R - 3 * g
    for i, hinge in enumerate(("left", "right")):
        x = x0 + g + i * (dw + g)
        slab(r, style, x, -H + C + g, dw, dh, "$wood", shade=style != "rounded", gloss=style == "professional")
        if style == "professional":
            r.rect(x + 9, -H + C + g + 9, dw - 26, dh - 18, "$wood", stroke="$wood.shade", stroke_width=1.2)
        hx = x + dw - 10 if hinge == "left" else x + 10
        slab(r, style, hx - 4, -H + C + g + dh * 0.45, 8, 36, "$metal", shade=False)
    slab(r, style, x0 + g, -B - g - R, W - 2 * g, R, "$wood", shade=style != "rounded")
    slab(r, style, -18, -B - g - R / 2 - 4, 36, 8, "$metal", shade=False)
    slab(r, style, x0 - 5, -H, W + 10, C, "$wood", shade=False)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} wooden wardrobe seen front-on: two tall doors with steel handles by "
                             "the middle, a long drawer under them, a cornice and a dark plinth. Room fixture: "
                             "floor_back_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("wardrobe", build))
