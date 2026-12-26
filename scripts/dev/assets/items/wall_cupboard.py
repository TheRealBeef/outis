#!/usr/bin/env python3
"""Wall cupboard (two doors, hung on a wall) in every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Drawn front-on; above eye level,
so no top band. Real size 70 x 80 x 35 cm; items row room {place wall, mount_cm 145}.

    python scripts/dev/assets/items/wall_cupboard.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, door, run, slab  # noqa: E402

META = dict(id="wall_cupboard", name="wall cupboard", group="objects", subgroup="household",
            tags=["wall cupboard", "cupboard", "cabinet", "kitchen", "wall unit", "fixture"], kind="object",
            template="object_rigid", size_cm={"h": 70, "w": 80, "d": 35}, drawn="front", main="cupboard", tier=2,
            aliases=["wall cabinet", "kitchen cupboard"], shadow="none")
PROPS = {"rounded": {"W": 128, "H": 112, "g": 6}, "simple": {"W": 128, "H": 112, "g": 4},
         "professional": {"W": 128, "H": 112, "g": 3}}
COLOURS = {
    "rounded": {"cupboard": "#fff3dc", "metal": "#b8c2cc", "line": "#3a2c22"},
    "simple": {"cupboard": "#f6f1e7", "metal": "#b8c0c8", "line": "#5a4a3c"},
    "professional": {"cupboard": "#f3f1ec", "metal": "#c9d0d7", "line": "#3d3a36"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, g = P["W"], P["H"], P["g"]
    r = Rig("Wall cupboard", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W / 2, -H, W, H, "$cupboard.shade", shade=False)
    dw = (W - 3 * g) / 2
    for i, hinge in enumerate(("left", "right")):  # handles low (it hangs above eye level)
        door(r, style, -W / 2 + g + i * (dw + g), -H + g, dw, H - 2 * g, "$cupboard", hinge=hinge)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} wall cupboard seen front-on: two cream doors meeting in the "
                             "middle with their handles. Room fixture: hangs in a wall_* slot (mount_cm 145).")
    return r


if __name__ == "__main__":
    sys.exit(run("wall_cupboard", build))
