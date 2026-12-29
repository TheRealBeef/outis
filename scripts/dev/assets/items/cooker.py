#!/usr/bin/env python3
"""cooker (oven + hob) in every style, from the room fixture kit (scripts/dev/assets/items/_fixture.py; worked
example kitchen_counter.py). Drawn front-on, the hob a thin top band with its rings. States off / on (the
oven window glows). Real size 90 x 60 x 60 cm; floor item.

    python scripts/dev/assets/items/cooker.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, handle, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="cooker", name="cooker", group="objects", subgroup="household",
            tags=["cooker", "stove", "oven", "hob", "range", "kitchen", "cook", "fixture"], kind="object",
            template="object_rigid", size_cm={"h": 90, "w": 60, "d": 60}, drawn="front", main="enamel", tier=2,
            aliases=["stove", "oven", "range"])
PROPS = {"rounded": {"W": 92, "H": 126, "B": 9, "D": 15, "C": 18},
         "simple": {"W": 90, "H": 128, "B": 8, "D": 14, "C": 16},
         "professional": {"W": 88, "H": 130, "B": 8, "D": 13, "C": 15}}
COLOURS = {
    "rounded": {"enamel": "#f4f6f8", "glass": "#3a3f48", "metal": "#9aa3ad", "knob": "#5a616c", "plinth": "#5a616c",
                "ring": "#3a3f48", "line": "#2f3a48"},
    "simple": {"enamel": "#eef1f4", "glass": "#3d434d", "metal": "#9aa3ad", "knob": "#5a616c", "plinth": "#5a616c",
               "ring": "#3d434d", "line": "#4e5763"},
    "professional": {"enamel": "#e9ecef", "glass": "#3a3f47", "metal": "#c9d0d7", "knob": "#5d636b",
                     "plinth": "#5d636b", "ring": "#454b53", "line": "#3d4248"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, B, D, Cb = P["W"], P["H"], P["B"], P["D"], P["C"]
    r = Rig("Cooker", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    plinth(r, style, x0, W, B)
    slab(r, style, x0, -H, W, H - B, "$enamel", gloss=True)
    top_band(r, style, x0, -H, W, D, "$enamel")
    for i, (u, v) in enumerate(((0.3, 0.35), (0.7, 0.35), (0.34, 0.75), (0.66, 0.75))):
        cy = -H - D * v
        k = D * v * 0.6 / W
        cx = x0 + W * (k + u * (1 - 2 * k))
        rx = W * (0.13 - 0.02 * (v > 0.5))
        r.ellipse(cx, cy, rx, D * 0.2, "$ring", stroke="none")
    r.rect(x0 + 4, -H + 4, W - 8, Cb - 6, "$enamel.shade", stroke="none")
    for j in range(4):
        r.circle(x0 + W * (0.2 + 0.2 * j), -H + 1 + Cb / 2, Cb * 0.24, "$knob")
    ow, oh = W * 0.72, (H - B - Cb) * 0.5
    ox, oy = -ow / 2, -H + Cb + 12
    handle(r, style, 0.0, oy - 5, W * 0.6, False, "$metal")
    poly(r, style, [[ox, oy], [ox + ow, oy], [ox + ow, oy + oh], [ox, oy + oh]], "$glass", rad=6.0, stroke="none")
    r.part("light", [0.0, oy + oh / 2], parent="body", z=1)
    r.draw("lit")
    poly(r, style, [[ox, oy], [ox + ow, oy], [ox + ow, oy + oh], [ox, oy + oh]], "#e8842c", rad=6.0, stroke="none")
    r.draw(None)
    r.glow([0.0, oy + oh / 2], min(ow, oh) * 0.26, "#ffe08a", states=("on",), parent="light", rays=0, z=2)
    r.view("front", {})
    r.state("off", {"light": {"swap": "plain"}})
    r.state("on", {"light": {"swap": "lit"}})
    r.data["description"] = (f"{style.capitalize()} white enamel cooker seen front-on: four dark hob rings on top "
                             "(a thin band), a control strip with knobs, the oven door with a dark window and a "
                             "bar handle; state on lights the oven window. Room fixture: floor_back_* slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("cooker", build))
