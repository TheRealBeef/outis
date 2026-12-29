#!/usr/bin/env python3
"""Hanging straps (a yellow ceiling rail with four strap handles for standing passengers). Drawn front-on.
Real size 36 x 110 x 8 cm; ceiling item. In every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Used by the room set bus_interior.

    python scripts/dev/assets/items/hanging_straps.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402

META = dict(id="hanging_straps", name="hanging straps", group="objects", subgroup="transport-ground",
            tags=["hanging straps", "strap handles", "grab handles", "ceiling rail", "bus", "train", "metro", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 36, "w": 110, "d": 8}, drawn="front",
            main="rail", tier=2, aliases=["strap hangers", "grab straps", "ceiling handles"], shadow="none")
# W, H outer size; t the rail's thickness; y the rail's drop; sw strap width; R grip size; k grip thickness
PROPS = {"rounded": {"W": 306, "H": 100, "t": 13, "y": 21, "sw": 12, "R": 20, "k": 8},
         "simple": {"W": 306, "H": 100, "t": 11, "y": 21, "sw": 11, "R": 20, "k": 7},
         "professional": {"W": 306, "H": 100, "t": 8, "y": 20, "sw": 9, "R": 19, "k": 5.5}}
COLOURS = {
    "rounded": {"rail": "#ffd23f", "strap": "#48577a", "grip": "#f4f7fb", "line": "#26304a"},
    "simple": {"rail": "#f2c43c", "strap": "#445070", "grip": "#eef2f7", "line": "#39445c"},
    "professional": {"rail": "#d9ae3e", "strap": "#525d75", "grip": "#e4e8ec", "line": "#282d37"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, t, y, sw, R, k = (P[q] for q in ("W", "H", "t", "y", "sw", "R", "k"))
    r = Rig("Hanging straps", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=1)
    ry = -H + y
    for sx in (-W * 0.42, W * 0.42):
        r.rrect(sx - t * 0.4, -H, t * 0.8, y, 1, "$rail")
        r.rrect(sx - t, -H, 2 * t, 8, 3 if style == "rounded" else 0, "$rail")
    if style == "rounded":
        r.capsule([-W / 2 + t / 2, ry], [W / 2 - t / 2, ry], t / 2, fill="$rail")
    else:
        r.rect(-W / 2, ry - t / 2, W, t, "$rail")
        if style == "professional":
            r.rect(-W / 2 + 2, ry - 0.6, W - 4, t / 2 + 0.2, "$rail.shade", stroke="none")
    for i, sx in enumerate((-W * 0.3, -W * 0.1, W * 0.1, W * 0.3)):
        r.part(f"strap_{i + 1}", [sx, ry], parent="body", z=2)
        cy = -R - 1
        if style == "rounded":
            r.circle(sx, cy, R, "$grip")
            r.circle(sx, cy, R - k, "$strap.light", stroke="none")
        else:
            a, b = R, R - k * 1.35
            r.poly([[sx - a, -1], [sx + a, -1], [sx + a * 0.45, -2 * R + 2], [sx - a * 0.45, -2 * R + 2]], "$grip")
            r.poly([[sx - b, -1 - k], [sx + b, -1 - k], [sx + b * 0.36, -2 * R + 2 + k], [sx - b * 0.36, -2 * R + 2 + k]],
                   "$strap.light")
        r.rect(sx - sw / 2, ry - t / 2 - 2, sw, -2 * R + k - ry + t / 2 + 2, "$strap", r=3 if style == "rounded" else 0)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} yellow ceiling rail with four dark straps and pale grips for standing "
                             "passengers. Room fixture: the ceiling slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("hanging_straps", build))
