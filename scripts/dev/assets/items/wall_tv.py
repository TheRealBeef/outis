#!/usr/bin/env python3
"""wall_tv (a flat television on the wall) in every style. Drawn front-on; states on (a picture) and off (dark glass).
Real size 112 x 66 cm; wall item.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/wall_tv.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402

META = dict(id="wall_tv", name="wall television", group="objects", subgroup="household",
            tags=["wall tv", "television", "flat screen", "tv", "screen", "hotel room", "waiting room", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 66, "w": 112, "d": 8}, drawn="front", main="case",
            tier=2, aliases=["wall mounted tv", "flat screen on the wall", "wall screen"])
PROPS = {"rounded": {"W": 204, "H": 120, "b": 9, "rad": 12}, "simple": {"W": 204, "H": 120, "b": 7, "rad": 3},
         "professional": {"W": 204, "H": 120, "b": 5, "rad": 2}}
COLOURS = {
    "rounded": {"case": "#565d69", "sky": "#8fd0ff", "sea": "#3d8bff", "sand": "#ffdf8e", "sail": "#ffffff",
                "sun": "#ffb020", "glass": "#2b313b", "line": "#2e3440"},
    "simple": {"case": "#565d69", "sky": "#8cc4ff", "sea": "#3a7fe0", "sand": "#f6d57e", "sail": "#ffffff",
               "sun": "#f6a623", "glass": "#2b313b", "line": "#3b424e"},
    "professional": {"case": "#50565f", "sky": "#a4cbe8", "sea": "#3f74a8", "sand": "#dcc48c", "sail": "#f6f4ee",
                     "sun": "#e0a040", "glass": "#262b33", "line": "#2b2f36"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, b, rad = (P[k] for k in ("W", "H", "b", "rad"))
    r = Rig("Wall television", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    r.rrect(-W / 2, -H, W, H, rad, "$case")
    x, y, w, h = -W / 2 + b, -H + b, W - 2 * b, H - 2 * b - 4
    r.part("screen", [0.0, y + h / 2], parent="body", std="screen", z=2)
    ir = max(0, rad - 5)

    def streak(op):
        if style != "rounded":
            r.poly([[x + w * .07, y + 4], [x + w * .17, y + 4], [x + w * .08, y + h * .45], [x + w * .03, y + h * .45]],
                   "#ffffff", opacity=op, stroke="none")
    # a sea film: sky, sun, a sailing boat, the beach
    r.rect(x, y, w, h, "$sky", r=ir)
    r.circle(x + w * .78, y + h * .28, h * .13, "$sun", stroke="none")
    i = 1.5
    r.rect(x + i, y + h * .56, w - 2 * i, h * .3, "$sea", stroke="none")
    e = y + h - i
    if style == "simple":
        r.poly([[x + i, y + h * .78], [x + w * .5, y + h * .86], [x + w - i, y + h * .74], [x + w - i, e], [x + i, e]],
               "$sand", stroke="none")
    else:
        r.path(f"M {x + i} {y + h * .76} C {x + w * .3} {y + h * .94} {x + w * .7} {y + h * .84} {x + w - i} "
               f"{y + h * .74} L {x + w - i} {e - ir / 2} L {x + w - i - ir / 2} {e} L {x + i + ir / 2} {e} "
               f"L {x + i} {e - ir / 2} Z", "$sand", stroke="none")
    bx, by = x + w * .4, y + h * .64
    r.poly([[bx - 2, by - 4], [bx - 2, by - 42], [bx - 24, by - 4]], "$sail", stroke="none")
    r.poly([[bx + 2, by - 4], [bx + 2, by - 34], [bx + 18, by - 4]], "$sail.shade", stroke="none")
    r.poly([[bx - 27, by - 1], [bx + 23, by - 1], [bx + 14, by + 9], [bx - 18, by + 9]], "$case", stroke="none")
    streak(.5)
    r.draw("off")
    r.rect(x, y, w, h, "$glass", r=ir, stroke="none")
    streak(.22)
    r.draw(None)
    r.view("front", {})
    r.state("on", {"screen": 0})
    r.state("off", {"screen": {"swap": "off"}})
    r.data["description"] = (f"{style.capitalize()} flat television seen front-on, hung on the wall: a dark frame, on the "
                             "screen a sailing boat on a blue sea with sun and beach (state on), or dark glass (off). "
                             "Room fixture: a wall item, back or side wall.")
    return r


if __name__ == "__main__":
    sys.exit(run("wall_tv", build))
