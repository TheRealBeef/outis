#!/usr/bin/env python3
"""Serving hatch to a restaurant kitchen in every style: a framed opening, order tickets on a rail, heat lamps, plates on the ledge.
Room fixture for interior sets (Manual/Agent/Guides/Making interiors; the kit: _fixture.py).

    python scripts/dev/assets/items/serving_hatch.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="serving_hatch", name="serving hatch", group="objects", subgroup="household",
            tags=["serving hatch", "kitchen pass", "pass", "restaurant kitchen", "order tickets", "heat lamp",
                  "restaurant", "canteen", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 102, "w": 190, "d": 20}, drawn="front",
            main="frame", tier=2, aliases=["kitchen pass", "kitchen hatch", "pass-through window"])
PROPS = {"rounded": {"W": 224, "H": 122, "F": 12, "ledge": 14, "lamp": 17},
         "simple": {"W": 224, "H": 121, "F": 10, "ledge": 12, "lamp": 17},
         "professional": {"W": 224, "H": 120, "F": 8, "ledge": 9, "lamp": 16}}
COLOURS = {
    "rounded": {"frame": "#c98a4b", "inside": "#ffe2a0", "steel": "#b8c4d2", "lamp": "#e8443a", "glow": "#fff3c4",
                "ticket": "#ffffff", "china": "#ffffff", "food": "#5cc46a", "food2": "#ff7a2e", "pan": "#5d636e",
                "line": "#3a2c22"},
    "simple": {"frame": "#b97c46", "inside": "#f7d890", "steel": "#b4bec8", "lamp": "#d9483b", "glow": "#fdf0c0",
               "ticket": "#ffffff", "china": "#ffffff", "food": "#5aa356", "food2": "#e8863a", "pan": "#505761",
               "line": "#5a4028"},
    "professional": {"frame": "#8a6040", "inside": "#e6cd98", "steel": "#aeb6bd", "lamp": "#a83e34",
                     "glow": "#f6e9c0", "ticket": "#fbfaf7", "china": "#fbfaf7", "food": "#5d9355",
                     "food2": "#cf7a3a", "pan": "#5a5f67", "line": "#33291f"},
}


def _dish(r, style, x, y, fill):
    """A full plate on the ledge: food mounded on a white plate."""
    pts = [[x - 13, y - 5], [x - 9, y - 13], [x, y - 17], [x + 9, y - 13], [x + 13, y - 5]]
    poly(r, style, pts, fill, rad=5.0)
    r.ellipse(x, y - 4, 23, 4.6, "$china")


def _cloche(r, style, x, y):
    """A steel dome over a plate."""
    pts = [[x - 21, y - 5], [x - 19, y - 16], [x - 11, y - 25], [x, y - 28], [x + 11, y - 25], [x + 19, y - 16],
           [x + 21, y - 5]]
    r.circle(x, y - 31, 4, "$steel")
    poly(r, style, pts, "$steel", rad=5.0)
    if style != "rounded":
        r.poly([[x + 8, y - 25], [x + 11, y - 25], [x + 19, y - 16], [x + 21, y - 6], [x + 12, y - 6]], "$steel.shade",
               stroke="none")
    r.ellipse(x, y - 4, 25, 4.2, "$china")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, F, L, lw = (P[k] for k in ("W", "H", "F", "ledge", "lamp"))
    r = Rig("Serving hatch", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2 + 6
    w = W - 12
    slab(r, style, x0, -H, w, H - L + 2, "$frame", shade=False)
    ix, iw, iy = x0 + F, w - 2 * F, -H + F
    ih = H - F - L
    r.rect(ix, iy, iw, ih, "$inside", stroke="none")
    bar = 3.6 if style == "professional" else 5.8
    # the kitchen behind: a hanging rail with two pans, left and right of the lamps
    r.rect(ix + 1.5, iy + 1.5, iw - 3, 14, "$inside.shade", stroke="none")
    for x, big in ((-71, 13), (71, 11)):
        r.rect(x - bar / 2, iy + 14, bar, 20, "$pan", stroke="none")
        r.circle(x, iy + 34 + big, big, "$pan")
    # order tickets on a steel rail
    rail = iy + 9
    slab(r, style, ix + 5, rail - 3.2, iw - 10, 6.4, "$steel", shade=False)
    for x, h in ((-84, 26), (-9, 24), (11, 30), (84, 28)):
        r.rect(x - 8, rail, 16, h, "$ticket", stroke="none")
        for k in (0.36, 0.64) if style == "professional" else (0.5,):
            r.rect(x - 4.5, rail + h * k, 9, bar, "$steel.shade", stroke="none")
    # heat lamps over the ledge
    for x in (-36, 36):
        ly = iy + 40
        r.poly([[x - lw, ly], [x + lw, ly], [x + lw + 7, -L - 1], [x - lw - 7, -L - 1]], "$glow", stroke="none")
        r.rect(x - bar / 2, iy + 12, bar, 16, "$pan", stroke="none")
        poly(r, style, [[x - 6, ly - 15], [x + 6, ly - 15], [x + lw, ly], [x - lw, ly]], "$lamp", rad=4.0)
    y = -L - 2
    _dish(r, style, -78, y, "$food")
    _cloche(r, style, -20, y)
    _dish(r, style, 32, y, "$food2")
    _dish(r, style, 80, y, "$food")
    slab(r, style, -W / 2, -L, W, L, "$steel", shade=False)
    if style == "professional":
        r.rect(-W / 2 + 4, -L + 2, W * 0.6, 3.0, "$steel.light", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} serving hatch into a restaurant kitchen seen front-on: a wooden "
                             "frame round a warm lit opening, order tickets on a rail, two pans, two red heat lamps, "
                             "three full plates and a steel cloche on the ledge. Room fixture: wall slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("serving_hatch", build))
