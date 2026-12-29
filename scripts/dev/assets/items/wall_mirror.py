#!/usr/bin/env python3
"""wall_mirror (a full-length mirror on the wall) in every style. Drawn front-on: a wooden frame, pale glass with two
light streaks. Real size 130 x 50 cm; wall item, its bottom 40 cm up.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/wall_mirror.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="wall_mirror", name="wall mirror", group="objects", subgroup="household",
            tags=["wall mirror", "mirror", "full-length mirror", "looking glass", "bedroom", "hall", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 130, "w": 50, "d": 4}, drawn="front",
            main="wood", tier=2, aliases=["full-length mirror", "long mirror"], shadow="none")
PROPS = {"rounded": {"W": 90, "H": 234, "f": 11}, "simple": {"W": 90, "H": 234, "f": 9},
         "professional": {"W": 90, "H": 234, "f": 8}}
COLOURS = {
    "rounded": {"wood": "#c98a4b", "glass": "#cfe9f7", "line": "#3a2c22"},
    "simple": {"wood": "#c98a4b", "glass": "#cbe6f5", "line": "#4a3a2c"},
    "professional": {"wood": "#9a6440", "glass": "#c9dde8", "line": "#3d2f24"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, f = P["W"], P["H"], P["f"]
    r = Rig("Wall mirror", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W / 2, -H, W, H, "$wood", shade=False)
    gx, gy, gw, gh = -W / 2 + f, -H + f, W - 2 * f, H - 2 * f
    slab(r, style, gx, gy, gw, gh, "$glass", shade=False)
    for y, t in ((0.34, 0.13), (0.54, 0.05)):
        a, b = gy + gh * y, gh * t
        poly(r, style, [[gx + 5, a], [gx + gw - 5, a - gw * 0.8], [gx + gw - 5, a - gw * 0.8 + b], [gx + 5, a + b]],
             "#ffffff", rad=3.0, stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} full-length wall mirror seen front-on: a wooden frame, pale blue "
                             "glass with two white light streaks. Room fixture: wall and side wall slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("wall_mirror", build))
