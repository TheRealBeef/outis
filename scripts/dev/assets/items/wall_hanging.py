#!/usr/bin/env python3
"""Wall hanging (a long red textile on a wooden rod: golden borders, a lotus, tassels along the foot) in every style, from
the room fixture kit (_fixture.py). Drawn front-on. Real size 160 x 96 cm; items row room {place wall, mount_cm 100}.

    python scripts/dev/assets/items/wall_hanging.py [--save]
"""
from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="wall_hanging", name="wall hanging", group="objects", subgroup="household",
            tags=["wall hanging", "tapestry", "banner", "textile", "lotus", "tassels", "temple", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 160, "w": 98}, drawn="front",
            main="cloth", tier=2, aliases=["tapestry", "hanging banner"])
SKELETON = {"body": (None, 0, "body")}
PROPS = {"rounded": {"W": 96, "H": 184, "b": 9, "n": 5}, "simple": {"W": 96, "H": 184, "b": 8, "n": 5},
         "professional": {"W": 96, "H": 184, "b": 7, "n": 7}}
COLOURS = {
    "rounded": {"cloth": "#c8374f", "gold": "#ffd23f", "petal": "#ffb0c4", "wood": "#a85a2e", "line": "#4a1220"},
    "simple": {"cloth": "#c23650", "gold": "#ffd23f", "petal": "#ffb0c4", "wood": "#a85a2e", "line": "#7a1e30"},
    "professional": {"cloth": "#96394a", "gold": "#dcb24a", "petal": "#e3aab6", "wood": "#7d4a2c", "line": "#3f1720"},
}


def _petal(r, style, cx, cy, deg, long, wide, fill):
    t = math.radians(deg)
    ux, uy, vx, vy = math.sin(t), -math.cos(t), math.cos(t), math.sin(t)
    at = lambda u, v: [cx + ux * u + vx * v, cy + uy * u + vy * v]  # noqa: E731
    if style == "simple":
        r.poly([at(0, 0), at(long * .5, -wide / 2), at(long, 0), at(long * .5, wide / 2)], fill)
        return
    p = [at(0, 0), at(long * .3, -wide * .75), at(long * .75, -wide * .5), at(long, 0), at(long * .75, wide * .5),
         at(long * .3, wide * .75)]
    s = [f"{q[0]:.2f} {q[1]:.2f}" for q in p]
    r.path(f"M {s[0]} C {s[1]} {s[2]} {s[3]} C {s[4]} {s[5]} {s[0]} Z", fill)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, b, n = P["W"], P["H"], P["b"], P["n"]
    r = Rig("Wall hanging", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0, y0, y1 = -W / 2, -H + 5, -20.0
    slab(r, style, x0, y0, W, y1 - y0, "$cloth", shade=style != "rounded")
    for y in (y0 + 12, y1 - b - 7):
        r.rect(x0 + 1, y, W - 2, b, "$gold", stroke="none")
    for x in (x0 + 7, -x0 - 7 - b * .75):
        r.rect(x, y0 + 12, b * .75, y1 - y0 - 19, "$gold", stroke="none")
    cy = (y0 + y1) / 2 + 14
    r.circle(0, cy - 12, 29, "$gold") if style != "simple" else r.poly(
        [[29 * math.cos(math.radians(22.5 + 45 * i)), cy - 12 + 29 * math.sin(math.radians(22.5 + 45 * i))]
         for i in range(8)], "$gold")
    for deg, long, tone in ((-72, 27, ".shade"), (72, 27, ".shade"), (-38, 32, ""), (38, 32, ""), (0, 35, ".light")):
        _petal(r, style, 0, cy + 5, deg, long, 17, "$petal" + tone)
    for y in (y0 + 38, y1 - 32):
        k = 6.5
        for x in (-19, 0, 19):
            r.circle(x, y, k * .8, "$gold", stroke="none") if style == "rounded" else r.poly(
                [[x - k, y], [x, y - k], [x + k, y], [x, y + k]], "$gold", stroke="none")
    tw = {"rounded": 9.0, "simple": 9.0, "professional": 6.6}[style]
    for i in range(n):
        x = x0 + 8 + (W - 16) * i / (n - 1)
        poly(r, style, [[x - tw * .3, y1 - 2], [x + tw * .3, y1 - 2], [x + tw / 2, 0], [x - tw / 2, 0]], "$gold", rad=1.5)
    if style == "rounded":
        r.capsule([x0 - 5, -H + 5], [-x0 + 5, -H + 5], 5, fill="$wood")
    else:
        r.rect(x0 - 8, -H, W + 16, 9, "$wood")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} wall hanging seen front-on: a long deep red cloth on a wooden rod, "
                             "golden borders, a pink lotus on a golden disc, golden tassels along its foot. Room "
                             "fixture: a wall or side slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("wall_hanging", build))
