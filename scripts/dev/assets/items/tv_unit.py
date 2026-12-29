#!/usr/bin/env python3
"""TV unit (a flat television on a low cabinet with two drawers and an open bay) in every style, from the room fixture
kit (_fixture.py). States on (rest: a landscape picture) and off (dark glass). Drawn front-on. Real size
118 x 140 x 40 cm; items row room {place floor}.

    python scripts/dev/assets/items/tv_unit.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, drawer, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="tv_unit", name="TV unit", group="objects", subgroup="household",
            tags=["tv unit", "television", "tv stand", "flat screen", "screen", "living room", "furniture", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 118, "w": 140, "d": 40}, drawn="front", main="wood",
            tier=2, aliases=["tv stand", "flat screen tv", "tv cabinet", "media unit"])
SKELETON = {"body": (None, 0, "body"), "screen": ("body", 2, "screen")}
PROPS = {"rounded": {"W": 170, "H": 144, "C": 52, "T": 9, "D": 9, "B": 8, "TW": 136, "TH": 80, "b": 7},
         "simple": {"W": 170, "H": 144, "C": 52, "T": 8, "D": 9, "B": 8, "TW": 138, "TH": 80, "b": 6},
         "professional": {"W": 172, "H": 145, "C": 52, "T": 6, "D": 8, "B": 7, "TW": 140, "TH": 81, "b": 4}}
COLOURS = {
    "rounded": {"wood": "#c98a4b", "front": "#fff3dc", "plinth": "#5a4636",
                "case": "#565d69", "sky": "#8fd0ff", "hill": "#5cc468", "sun": "#ffd23f", "glass": "#2b313b", "line": "#3a2c22"},
    "simple": {"wood": "#c98a4b", "front": "#f6f1e7", "plinth": "#6b5442",
               "case": "#565d69", "sky": "#8cc4ff", "hill": "#58bf63", "sun": "#f9cf3a", "glass": "#2b313b", "line": "#5a3f28"},
    "professional": {"wood": "#a8784e", "front": "#f1ece1", "plinth": "#5a4537",
                     "case": "#50565f", "sky": "#8cbfe8", "hill": "#4e9a58", "sun": "#e6b93e", "glass": "#262b33", "line": "#33291f"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, C, T, D, B, TW, TH, b = (P[k] for k in ("W", "H", "C", "T", "D", "B", "TW", "TH", "b"))
    r = Rig("TV unit", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    plinth(r, style, x0, W, B + 2)
    slab(r, style, x0 + 2, -C + T, W - 4, C - T - B, "$wood", shade=False)
    g, dy, dh = 5.0, -C + T + 4, C - T - B - 8
    dw = (W - 4) * 0.31
    for x in (x0 + 2 + g, W / 2 - 2 - g - dw):
        if style == "professional":     # the kit's drawer handle has a light line too thin for this size
            slab(r, style, x, dy, dw, dh, "$front", shade=False)
            r.rrect(x + dw / 2 - 13, dy + dh / 2 - 2, 26, 4, 2, "$plinth")
        else:
            drawer(r, style, x, dy, dw, dh, "$front", knob="$plinth")
    bx, bw = x0 + 2 + 2 * g + dw, W - 4 - 4 * g - 2 * dw
    r.rect(bx, dy, bw, dh, "$plinth", r=4 if style == "rounded" else 0)
    slab(r, style, bx + 6, dy + dh - 12, bw - 12, 12, "$case", shade=False)
    r.circle(bx + bw - 13, dy + dh - 6, 2.6, "$hill", stroke="none")
    top_band(r, style, x0, -C, W, D, "$wood")
    slab(r, style, x0, -C, W, T, "$wood", shade=style != "rounded", gloss=False)
    y1 = -H + TH                                     # the television on its foot, standing on the top band
    foot = -C - D * 0.35
    poly(r, style, [[-24, foot], [24, foot], [15, foot - 5], [-15, foot - 5]], "$case", rad=2.0)
    r.rect(-7, y1 - 2, 14, foot - 4 - y1 + 2, "$case", r=2 if style == "rounded" else 0)
    rad = {"rounded": 9, "simple": 3, "professional": 2}[style]
    r.rrect(-TW / 2, -H, TW, TH, rad, "$case")
    sx, sy, sw, sh = -TW / 2 + b, -H + b, TW - 2 * b, TH - 2 * b

    r.part("screen", [0.0, sy + sh / 2], parent="body", std="screen", z=2)
    ir = max(0, rad - 3)

    def picture():
        r.rect(sx, sy, sw, sh, "$sky", r=ir)
        r.circle(sx + sw * .74, sy + sh * .3, sh * .14, "$sun", stroke="none")
        e = sy + sh - 1.5
        if style == "simple":
            r.poly([[sx + sw * .42, e], [sx + sw * .74, sy + sh * .5], [sx + sw - 1.5, sy + sh * .72],
                    [sx + sw - 1.5, e]], "$hill.shade", stroke="none")
            r.poly([[sx + 1.5, e], [sx + 1.5, sy + sh * .66], [sx + sw * .28, sy + sh * .52], [sx + sw * .72, e]],
                   "$hill", stroke="none")
        else:
            i = 2.5 if style == "rounded" else 1.5
            r.path(f"M {sx + sw * .4} {e} C {sx + sw * .55} {sy + sh * .45} {sx + sw * .8} {sy + sh * .45} "
                   f"{sx + sw - i} {sy + sh * .72} L {sx + sw - i} {e - i} L {sx + sw - 2 * i} {e} Z", "$hill.shade",
                   stroke="none")
            r.path(f"M {sx + 2 * i} {e} L {sx + i} {e - i} L {sx + i} {sy + sh * .66} C {sx + sw * .2} {sy + sh * .46} "
                   f"{sx + sw * .5} {sy + sh * .55} {sx + sw * .72} {e} Z", "$hill", stroke="none")

    def streak(op):
        if style != "rounded":
            r.poly([[sx + sw * .08, sy + 3], [sx + sw * .2, sy + 3], [sx + sw * .08, sy + sh * .42],
                    [sx + sw * .035, sy + sh * .42]], "#ffffff", opacity=op, stroke="none")
    picture()
    streak(.55)
    r.draw("off")
    r.rect(sx, sy, sw, sh, "$glass", r=ir, stroke="none")
    streak(.22)
    r.draw(None)
    r.view("front", {})
    r.state("on", {"screen": 0})
    r.state("off", {"screen": {"swap": "off"}})
    r.data["description"] = (f"{style.capitalize()} television on a low cabinet seen front-on: a dark-framed flat screen "
                             "(state on, as drawn: sky, sun and green hills; off: dark glass) on a wooden unit with two "
                             "cream drawers and an open bay with a player. Room furniture: a floor_back_* slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("tv_unit", build))
