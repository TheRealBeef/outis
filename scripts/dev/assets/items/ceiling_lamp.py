#!/usr/bin/env python3
"""Ceiling lamp (a pendant: cord, dome shade, bulb) in every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py). Drawn front-on; the cord's top is the drawing's top (the ceiling
slot hangs it there). States off / on (glow under the shade). Real size 60 x 40 cm; items row room {place
ceiling}.

    python scripts/dev/assets/items/ceiling_lamp.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run  # noqa: E402

META = dict(id="ceiling_lamp", name="ceiling lamp", group="objects", subgroup="household",
            tags=["ceiling lamp", "pendant", "lamp", "light", "ceiling light", "fixture"], kind="object",
            template="object_rigid", size_cm={"h": 60, "w": 40}, drawn="front", main="shade", tier=2,
            aliases=["pendant lamp", "ceiling light", "hanging lamp"], shadow="none")
PROPS = {"rounded": {"W": 96, "H": 144, "S": 48, "c": 5}, "simple": {"W": 96, "H": 144, "S": 44, "c": 4},
         "professional": {"W": 96, "H": 144, "S": 42, "c": 3}}
COLOURS = {
    "rounded": {"shade": "#3d8bff", "cord": "#555a63", "bulb": "#fff3dc", "line": "#1f3a66"},
    "simple": {"shade": "#3d8bff", "cord": "#555a63", "bulb": "#fff3dc", "line": "#24508f"},
    "professional": {"shade": "#3a6fb0", "cord": "#5a5f66", "bulb": "#f8efdc", "line": "#24405f"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, S, c = P["W"], P["H"], P["S"], P["c"]
    r = Rig("Ceiling lamp", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    r.rect(-c / 2, -H, c, H - S + 4, "$cord", r=c / 2 if style == "rounded" else 0)
    r.ellipse(0.0, -8, W * 0.17, 9, "$bulb")
    dome = [[-W / 2, -4], [W / 2, -4], [W * 0.3, -S * 0.75], [W * 0.12, -S], [-W * 0.12, -S], [-W * 0.3, -S * 0.75]]
    poly(r, style, dome, "$shade", rad=8.0)
    if style != "rounded":
        r.poly([[W * 0.08, -S + 2], [W * 0.26, -S * 0.75], [W * 0.46, -6], [W * 0.2, -6]], "$shade.shade",
               stroke="none")
    if style == "professional":
        r.poly([[-W * 0.1, -S + 3], [-W * 0.02, -S + 3], [-W * 0.26, -10], [-W * 0.36, -10]], "$shade.light",
               stroke="none")
    r.part("light", [0.0, -4], parent="body", z=-1)
    r.glow([0.0, 6], W * 0.4, "#ffe27a", states=("on",), parent="light", rays=0)
    r.view("front", {})
    r.state("off", {})
    r.state("on", {})
    r.data["description"] = (f"{style.capitalize()} pendant ceiling lamp seen front-on: a dark cord from the top, a "
                             "blue dome shade, a cream bulb under it; state on glows. Room fixture: the ceiling slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("ceiling_lamp", build))
