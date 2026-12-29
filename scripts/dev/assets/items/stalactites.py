#!/usr/bin/env python3
"""Stalactites (a wide band of rock with dripstone cones hanging from it) in every style, from the cave kit
(_cave_kit.py). Real size 780 x 140 cm: right across a cave; items row room {place ceiling, mount_cm 0}.

    python scripts/dev/assets/items/stalactites.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _cave_kit import INK, REAR, ROCK, cone  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402

META = dict(id="stalactites", name="stalactites", group="objects", subgroup="household",
            tags=["stalactites", "dripstone", "cave ceiling", "cave roof", "rock", "cave", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 140, "w": 780, "d": 50}, drawn="front",
            main="rock", tier=2, aliases=["stalactite", "cave ceiling"])
COLOURS = {s: {"rock": ROCK[s], "rear": REAR[s], "line": INK[s]} for s in ROCK}
H = 140.0
BACK = ((-318, 70, 60), (-160, 82, 64), (-20, 58, 56), (136, 72, 60), (290, 62, 58))  # x, length, width: the rear row
FRONT = ((-352, 104, 72), (-250, 78, 64), (-198, 114, 78), (-88, 84, 68), (52, 108, 76), (94, 70, 60), (204, 114, 80),
         (346, 98, 74))
EDGE = [(-390, 34), (-340, 28), (-300, 38), (-240, 26), (-170, 36), (-120, 28), (-60, 34), (0, 24), (60, 36), (130, 28),
        (200, 34), (260, 28), (310, 36), (390, 32)]


def build(style: str) -> Rig:
    r = Rig("Stalactites", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    for x, n, w in BACK:
        cone(r, style, x, -H + 22, n, w, fill="$rear", shade=False)
    for x, n, w in FRONT:
        cone(r, style, x, -H + 26, n, w)
    band = [(-390, -H), *[(x, -H + y) for x, y in EDGE], (390, -H)]
    rads = [0] + [10] * len(EDGE) + [0]
    if style == "rounded":
        from outis_anim import soft
        r.poly([list(q) for q in soft(band, rads, count=120)], "$rock", smooth=True)
    else:
        r.poly(band, "$rock")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} stalactites seen front-on: a band of cave roof with a row of long and "
                             "short dripstone cones hanging down, right across an 8 m cave. Room fixture: the ceiling "
                             "slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("stalactites", build))
