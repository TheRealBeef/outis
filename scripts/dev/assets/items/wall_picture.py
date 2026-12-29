#!/usr/bin/env python3
"""wall_picture (a framed landscape) in every style. Drawn front-on: a wooden frame, a cream mat, hills under a sun.
Real size 45 x 60 cm; wall item, its bottom 140 cm up.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/wall_picture.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="wall_picture", name="wall picture", group="objects", subgroup="household",
            tags=["wall picture", "picture", "painting", "framed picture", "landscape", "decoration", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 45, "w": 60, "d": 3}, drawn="front",
            main="wood", tier=2, aliases=["painting on the wall", "framed landscape"], shadow="none")
PROPS = {"rounded": {"W": 160, "H": 120, "f": 11, "m": 10}, "simple": {"W": 160, "H": 120, "f": 9, "m": 10},
         "professional": {"W": 160, "H": 120, "f": 7, "m": 12}}
COLOURS = {
    "rounded": {"wood": "#c98a4b", "mat": "#fff3dc", "sky": "#a9dcf7", "hill": "#5aa356", "far": "#8cc77f",
                "sun": "#ffc93d", "line": "#3a2c22"},
    "simple": {"wood": "#c98a4b", "mat": "#f6f1e7", "sky": "#a5d8f3", "hill": "#5aa356", "far": "#8cc77f",
               "sun": "#ffc93d", "line": "#4a3a2c"},
    "professional": {"wood": "#9a6440", "mat": "#f3efe6", "sky": "#b5d3e2", "hill": "#4f8f4b", "far": "#86b07c",
                     "sun": "#e8b54a", "line": "#3d2f24"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, f, m = P["W"], P["H"], P["f"], P["m"]
    r = Rig("Wall picture", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W / 2, -H, W, H, "$wood", shade=False)
    slab(r, style, -W / 2 + f, -H + f, W - 2 * f, H - 2 * f, "$mat", shade=False)
    x, y, w, h = -W / 2 + f + m, -H + f + m, W - 2 * (f + m), H - 2 * (f + m)
    slab(r, style, x, y, w, h, "$sky", shade=False)
    r.circle(x + w * 0.74, y + h * 0.3, h * 0.15, "$sun", stroke="none")
    e = 1.5
    b = y + h - e
    if style == "simple":
        far = [[x + e, y + h * 0.62], [x + w * 0.3, y + h * 0.3], [x + w * 0.66, y + h * 0.7], [x + w * 0.66, b], [x + e, b]]
        near = [[x + w * 0.2, b], [x + w * 0.66, y + h * 0.52], [x + w - e, y + h * 0.72], [x + w - e, b]]
    else:
        far = [[x + e, y + h * 0.6], [x + w * 0.14, y + h * 0.42], [x + w * 0.3, y + h * 0.36],
               [x + w * 0.46, y + h * 0.44], [x + w * 0.7, y + h * 0.72], [x + w * 0.7, b], [x + e, b]]
        near = [[x + w * 0.12, b], [x + w * 0.36, y + h * 0.72], [x + w * 0.6, y + h * 0.58],
                [x + w * 0.82, y + h * 0.6], [x + w - e, y + h * 0.7], [x + w - e, b]]
    poly(r, style, far, "$far", rad=5.0, stroke="none")
    poly(r, style, near, "$hill", rad=5.0, stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} framed picture seen front-on: a wooden frame and cream mat round a "
                             "landscape of green hills under a yellow sun. Room fixture: wall and side wall slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("wall_picture", build))
