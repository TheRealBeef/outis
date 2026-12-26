#!/usr/bin/env python3
"""table (a dining / kitchen table) in every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Drawn front-on: the top a band
seen from above, an apron, four legs (the back two set in and a tone darker). Real size 75 x 120 x 80 cm;
floor item.

    python scripts/dev/assets/items/table.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab, top_band  # noqa: E402

META = dict(id="table", name="table", group="objects", subgroup="household",
            tags=["table", "dining table", "kitchen table", "furniture", "desk"], kind="object",
            template="object_rigid", size_cm={"h": 75, "w": 120, "d": 80}, drawn="front", main="wood", tier=2,
            aliases=["dining table", "kitchen table"])
PROPS = {"rounded": {"W": 176, "H": 100, "T": 12, "D": 22, "L": 13, "A": 10},
         "simple": {"W": 176, "H": 100, "T": 9, "D": 21, "L": 10, "A": 9},
         "professional": {"W": 178, "H": 101, "T": 8, "D": 20, "L": 10, "A": 8}}
COLOURS = {
    "rounded": {"wood": "#c98a4b", "line": "#3a2c22"},
    "simple": {"wood": "#c98a4b", "line": "#5a3f28"},
    "professional": {"wood": "#a8784e", "line": "#3d2f24"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, T, D, L, A = (P[k] for k in ("W", "H", "T", "D", "L", "A"))
    r = Rig("Table", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    k = D * 0.6
    for sx in (x0 + k + 6, W / 2 - k - 6 - L):
        slab(r, style, sx, -H + T, L, H - T - D * 0.55, "$wood.shade", shade=False)
    for sx in (x0 + 6, W / 2 - 6 - L):
        slab(r, style, sx, -H + T, L, H - T, "$wood", shade=style == "simple")
    slab(r, style, x0 + 6, -H + T, W - 12, A, "$wood.shade", shade=False)
    top_band(r, style, x0, -H, W, D, "$wood")
    slab(r, style, x0, -H, W, T, "$wood", shade=style != "rounded", gloss=style == "professional")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} wooden table seen front-on: the top a band seen from above, an "
                             "apron, four legs (the back two set in). Room furniture: floor_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("table", build))
