#!/usr/bin/env python3
"""Sawhorse with a plank across it in every style, from the room fixture kit (_fixture.py). Drawn front-on.
Real size 130 x 82 x 55 cm; floor item.

    python scripts/dev/assets/items/sawhorse.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab, top_band  # noqa: E402

META = dict(id="sawhorse", name="sawhorse", group="objects", subgroup="tool",
            tags=["sawhorse", "trestle", "saw horse", "plank", "carpentry", "workshop", "woodwork", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 82, "w": 130, "d": 55}, drawn="front", main="wood", tier=2,
            aliases=["trestle", "work trestle"])
PROPS = {"rounded": {"W": 126, "H": 90, "leg": 12, "T": 13}, "simple": {"W": 126, "H": 90, "leg": 11, "T": 12},
         "professional": {"W": 126, "H": 90, "leg": 8, "T": 9}}
COLOURS = {
    "rounded": {"wood": "#d99a55", "plank": "#f2cd92", "clamp": "#4f86c6", "metal": "#b8c2cc", "line": "#3a2c22"},
    "simple": {"wood": "#c98645", "plank": "#ebc182", "clamp": "#3f78bb", "metal": "#b8c0c8", "line": "#4a3828"},
    "professional": {"wood": "#a0714a", "plank": "#cfa878", "clamp": "#3b648f", "metal": "#c3cad1", "line": "#33302d"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Sawhorse", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    W, H, leg, T = P["W"], P["H"], P["leg"], P["T"]
    for s in (-1, 1):  # far legs, then the stretcher, then the near legs
        x = s * W * 0.27
        poly(r, style, [[x - leg * 0.4, -H + T], [x + leg * 0.4, -H + T], [x + s * 5 + leg * 0.4, -9], [x + s * 5 - leg * 0.4, -9]],
             "$wood.shade", rad=2.0)
    slab(r, style, -W * 0.36, -H * 0.42, W * 0.72, leg * 0.9, "$wood" if style == "professional" else "$wood.shade", shade=False)
    for s in (-1, 1):
        x = s * W * 0.32
        poly(r, style, [[x - leg / 2, -H + T - 3], [x + leg / 2, -H + T - 3], [x + s * 14 + leg / 2, 0],
                        [x + s * 14 - leg / 2, 0]], "$wood", rad=3.0)
    slab(r, style, -W * 0.43, -H, W * 0.86, T, "$wood" if style == "professional" else "$wood.shade", shade=False)
    if style == "rounded":  # no inner lines: the seen top is a lighter soft slab behind the front edge
        slab(r, style, -77, -H - 16, 154, 16, "$plank.light", shade=False)
    else:
        top_band(r, style, -81, -H - 7, 162, 9, "$plank" if style == "professional" else "$plank.light")
    slab(r, style, -81, -H - 7, 162, 8, "$plank", shade=False)
    if style != "simple":
        r.line([[-66, -H - 11.5], [-20, -H - 12]], "$plank.shade", 2.2)
        r.line([[2, -H - 11.5], [30, -H - 11.5]], "$plank.shade", 2.2)
    cx = W * 0.25  # the clamp that holds the plank
    slab(r, style, cx - 7, -H - 14, 14, 6, "$clamp", shade=False)
    slab(r, style, cx + 4, -H - 14, 6, T + 24, "$clamp", shade=False)
    slab(r, style, cx - 7, -H + T + 4, 14, 6, "$clamp", shade=False)
    slab(r, style, cx - 6, -H + T + 9, 7, 12, "$metal", shade=False)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} sawhorse seen front-on: a wooden trestle with splayed legs and a stretcher, "
                             "a pale plank lying across it held by a blue clamp. Room fixture: stands in a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("sawhorse", build))
