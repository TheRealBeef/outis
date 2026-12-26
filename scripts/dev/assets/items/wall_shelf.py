#!/usr/bin/env python3
"""Wall shelf (one plank on two brackets, jars and a bowl on it) in every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Drawn front-on; above eye level,
so the plank shows its front edge only. Real size 40 x 80 x 22 cm; items row room {place wall, mount_cm
140}.

    python scripts/dev/assets/items/wall_shelf.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="wall_shelf", name="wall shelf", group="objects", subgroup="household",
            tags=["wall shelf", "shelf", "jars", "kitchen", "fixture"], kind="object", template="object_rigid",
            size_cm={"h": 40, "w": 95, "d": 22}, drawn="front", main="wood", tier=2, aliases=["shelf", "kitchen shelf"],
            shadow="none")
PROPS = {"rounded": {"W": 160, "T": 12, "K": 20, "J": 30}, "simple": {"W": 160, "T": 10, "K": 18, "J": 30},
         "professional": {"W": 160, "T": 7, "K": 16, "J": 30}}
COLOURS = {
    "rounded": {"wood": "#c98a4b", "jar": "#e8f4f8", "lid": "#d2483f", "jam": "#e8892f", "bowl": "#5aa356",
                "line": "#3a2c22"},
    "simple": {"wood": "#c98a4b", "jar": "#e6f0f4", "lid": "#d2483f", "jam": "#e8892f", "bowl": "#5aa356",
               "line": "#5a4a3c"},
    "professional": {"wood": "#a8784e", "jar": "#e3ecf0", "lid": "#b84a40", "jam": "#d98a3a", "bowl": "#4f8f4b",
                     "line": "#3d3a36"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, T, K, J = P["W"], P["T"], P["K"], P["J"]
    r = Rig("Wall shelf", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    top = -K - T
    for sx in (-W * 0.32, W * 0.32):
        poly(r, style, [[sx - 6, top + T], [sx + 6, top + T], [sx + 6, 0], [sx - 6, 0]], "$wood.shade", rad=2.0)
    slab(r, style, -W / 2, top, W, T, "$wood", shade=style != "rounded")
    for i, (jx, fill) in enumerate(((-W * 0.3, "$jam"), (-W * 0.08, "$jar"))):
        h = J * (1.15 if i == 0 else 0.95)
        slab(r, style, jx - J / 2, top - h, J, h, "$jar", shade=style == "simple")
        slab(r, style, jx - J / 2 + 4, top - h * 0.62, J - 8, h * 0.5, fill, shade=False)
        slab(r, style, jx - J / 2 - 2, top - h - 8, J + 4, 9, "$lid", shade=False)
    bx, bw, bh = W * 0.3, 46, 22
    poly(r, style, [[bx - bw / 2, top - bh], [bx + bw / 2, top - bh], [bx + bw * 0.32, top], [bx - bw * 0.32, top]],
         "$bowl", rad=6.0)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} wall shelf seen front-on: a wooden plank on two brackets with two "
                             "jars (jam, sugar) and a green bowl. Room fixture: hangs in a wall or side wall slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("wall_shelf", build))
