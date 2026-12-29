#!/usr/bin/env python3
"""Framed picture (a landscape in a wooden frame with a cream mount) in every style, from the room fixture kit
(_fixture.py). Variant picture: hills (as drawn), sunset, mountains (blue). Drawn front-on; hangs on a wall. Real size
50 x 70 x 3 cm; items row room {place wall, mount_cm 145}.

    python scripts/dev/assets/items/framed_picture.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="framed_picture", name="framed picture", group="objects", subgroup="household",
            tags=["framed picture", "picture", "painting", "frame", "landscape", "wall art", "decoration", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 50, "w": 70, "d": 3}, drawn="front", main="frame",
            tier=2, aliases=["painting", "picture on the wall", "wall art"], shadow="none")
PROPS = {"rounded": {"W": 162, "H": 116, "F": 13, "M": 9}, "simple": {"W": 162, "H": 116, "F": 11, "M": 10},
         "professional": {"W": 162, "H": 116, "F": 8, "M": 13}}
COLOURS = {
    "rounded": {"frame": "#c98a4b", "mount": "#fff3dc", "sky": "#9fd8ff", "sun": "#ffd23f", "far": "#7cc9a0",
                "near": "#5cb85c", "line": "#4a2f1c"},
    "simple": {"frame": "#c98a4b", "mount": "#f6f1e7", "sky": "#9acbff", "sun": "#f9cf3a", "far": "#74bf98",
               "near": "#4fa857", "line": "#5a3f28"},
    "professional": {"frame": "#a8784e", "mount": "#f3eee2", "sky": "#a9cde8", "sun": "#e6b93e", "far": "#7fae96",
                     "near": "#4f8f5b", "line": "#3d2f24"},
}
PICTURES = {"hills": {}, "sunset": {"sky": "#f7b27a", "sun": "#f26b4a", "far": "#a878b0", "near": "#6b4f8f"},
            "mountains": {"sky": "#cfe9f7", "sun": "#ffe08a", "far": "#5aa9d6", "near": "#2f78b0"}}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, F, M = P["W"], P["H"], P["F"], P["M"]
    r = Rig("Framed picture", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    slab(r, style, x0, -H, W, H, "$frame", shade=style != "rounded", gloss=False)
    r.rect(x0 + F, -H + F, W - 2 * F, H - 2 * F, "$mount", r=5 if style == "rounded" else 0)
    e = F + M
    x, y, w, h = x0 + e, -H + e, W - 2 * e, H - 2 * e
    r.rect(x, y, w, h, "$sky", r=3 if style == "rounded" else 0)
    r.circle(x + w * .3, y + h * .34, h * .15, "$sun", stroke="none")
    i, b = 1.5, y + h - 1.5
    if style == "simple":
        r.poly([[x + i, b], [x + i, y + h * .72], [x + w * .34, y + h * .56], [x + w * .66, y + h * .3],
                [x + w - i, y + h * .6], [x + w - i, b]], "$far", stroke="none")
        r.poly([[x + i, b], [x + i, y + h * .78], [x + w * .4, y + h * .68], [x + w - i, y + h * .88], [x + w - i, b]],
               "$near", stroke="none")
    else:
        r.path(f"M {x + i} {b} L {x + i} {y + h * .74} C {x + w * .35} {y + h * .66} {x + w * .5} {y + h * .3} "
               f"{x + w * .68} {y + h * .34} C {x + w * .82} {y + h * .38} {x + w * .9} {y + h * .56} "
               f"{x + w - i} {y + h * .6} L {x + w - i} {b} Z", "$far", stroke="none")
        r.path(f"M {x + i} {b} L {x + i} {y + h * .76} C {x + w * .3} {y + h * .62} {x + w * .6} {y + h * .8} "
               f"{x + w - i} {y + h * .84} L {x + w - i} {b} Z", "$near", stroke="none")
    r.view("front", {})
    for name, cols in PICTURES.items():
        r.variant("picture", name, colours=cols or {k: COLOURS[style][k] for k in ("sky", "sun", "far", "near")})
    r.data["description"] = (f"{style.capitalize()} framed picture seen front-on: a landscape (sky, sun, two hills) with "
                             "a cream mount in a wooden frame; variant picture hills / sunset / mountains. Room fixture: "
                             "hangs in a wall or side wall slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("framed_picture", build))
