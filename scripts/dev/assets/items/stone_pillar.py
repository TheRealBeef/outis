#!/usr/bin/env python3
"""Stone pillar (a carved hall column from floor to ceiling: a square base, an eight-sided shaft with golden bands and a
lotus belt, a bracket capital) in every style, from the room fixture kit (_fixture.py). Drawn front-on. Real size
420 x 100 x 60 cm; a floor item (size_cm = the room's height reaches the ceiling).

    python scripts/dev/assets/items/stone_pillar.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="stone_pillar", name="stone pillar", group="objects", subgroup="household",
            tags=["stone pillar", "column", "pillar", "temple", "carved", "hall", "palace", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 420, "w": 101, "d": 60}, drawn="front",
            main="stone", tier=2, aliases=["column", "carved column"])
SKELETON = {"body": (None, 0, "body")}
PROPS = {"rounded": {"S": 28, "B": 46, "C": 50}, "simple": {"S": 27, "B": 46, "C": 50},
         "professional": {"S": 25, "B": 42, "C": 50}}
COLOURS = {
    "rounded": {"stone": "#ffb26b", "band": "#ffd23f", "petal": "#fff3dc", "line": "#5a2a0c"},
    "simple": {"stone": "#ffae62", "band": "#ffd23f", "petal": "#fff3dc", "line": "#964a12"},
    "professional": {"stone": "#dca06c", "band": "#dcb24a", "petal": "#f1e7d3", "line": "#5a3216"},
}
H = 210.0


def build(style: str) -> Rig:
    P = PROPS[style]
    S, B, K = P["S"], P["B"], P["C"]
    r = Rig("Stone pillar", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    q = 3 if style == "rounded" else 0
    r.rrect(-S / 2, -H + 22, S, H - 40, q, "$stone")
    e = S * {"rounded": .26, "simple": .4, "professional": .3}[style]
    r.rrect(S / 2 - e - 1, -H + 24, e, H - 46, q, "$stone.shade", stroke="none")
    if style == "professional":
        r.rect(-S / 2 + 4, -H + 30, 3.4, H - 62, "$stone.light", stroke="none")
    slab(r, style, -B / 2, -14, B, 14, "$stone", shade=style == "professional")
    slab(r, style, -B / 2 + 4, -26, B - 8, 12, "$stone", shade=style == "professional")
    bh = {"rounded": 8.0, "simple": 7.0, "professional": 6.0}[style]
    for y in (-34, -H * .47, -H * .7, -H + 34):
        slab(r, style, -S / 2 - 3, y, S + 6, bh, "$band", shade=False)
    y = -H * .47
    for i in (-1, 0, 1):
        x, w = i * S * .33, S * .2
        poly(r, style, [[x - w, y], [x - w, y - 8], [x, y - 17], [x + w, y - 8], [x + w, y]], "$petal", rad=2.0)
    a = K / 2
    if style == "simple":
        cap = [[-S / 2, -H + 34], [-a, -H + 16], [-a, -H + 9], [a, -H + 9], [a, -H + 16], [S / 2, -H + 34]]
        r.poly(cap, "$stone")
        r.poly([[S * .1, -H + 34], [a * .5, -H + 9], [a, -H + 9], [a, -H + 16], [S / 2, -H + 34]], "$stone.shade",
               stroke="none")
    else:
        r.path(f"M {-S / 2} {-H + 34} C {-S / 2} {-H + 22} {-a} {-H + 26} {-a} {-H + 9} L {a} {-H + 9} C {a} {-H + 26} "
               f"{S / 2} {-H + 22} {S / 2} {-H + 34} Z", "$stone")
    slab(r, style, -a, -H, K, 11, "$stone", shade=style == "professional")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} carved sandstone pillar seen front-on: a square stepped base, a "
                             "shaft with golden bands and a belt of cream lotus petals, a bracket capital. Room "
                             "fixture: a floor slot; size_cm = the ceiling height makes it carry the ceiling.")
    return r


if __name__ == "__main__":
    sys.exit(run("stone_pillar", build))
