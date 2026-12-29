#!/usr/bin/env python3
"""Stack of three wine casks (two on a cradle, one on top, taps in the lower heads) in every style, drawn front-on (the round
heads face the viewer). Real size 190 x 175 x 100 cm; items row room {place floor}.

    python scripts/dev/assets/items/cask_stack.py [--save]
"""
from __future__ import annotations

import math
import sys

from _castle_kit import by, finish, outline, start
from _fixture import run

META = dict(id="cask_stack", name="stack of casks", main="wood", size_cm={"h": 178, "w": 192, "d": 100},
            tags=["casks", "barrels", "wine barrels", "ale", "cellar", "castle", "tavern", "pub", "medieval", "fixture"],
            aliases=["stacked barrels", "wine casks", "beer barrels", "barrel stack"])
COLOURS = {
    "rounded": {"wood": "#c98a4b", "iron": "#5b6675", "tap": "#ffd23f", "beam": "#8a5a36", "line": "#4a2c18"},
    "simple": {"wood": "#bd7f45", "iron": "#5a6472", "tap": "#f5c93a", "beam": "#7f5130", "line": "#5a3a22"},
    "professional": {"wood": "#936238", "iron": "#555a63", "tap": "#cfa443", "beam": "#5d402a", "line": "#33241a"},
}


def ngon(cx, cy, rad, n):
    return [[cx + rad * math.cos(2 * math.pi * (i + .5) / n), cy + rad * math.sin(2 * math.pi * (i + .5) / n)]
            for i in range(n)]


def head(r, style, cx, cy, R, tap):
    n = by(style, 0, 12, 0)

    def disc(rad, fill, **kw):
        if n:
            r.poly(ngon(cx, cy, rad, n), fill, **kw)
        else:
            r.circle(cx, cy, rad, fill, **kw)
    disc(R, "$iron")
    disc(R - by(style, 8, 7.5, 5), "$wood.shade")
    q = R - by(style, 14, 13, 10)
    disc(q, "$wood", stroke_width=1.8)
    t = by(style, 5.5, 5.5, 2.6)
    for k in by(style, (-.34, .34), (-.34, .34), (-.6, -.2, .2, .6)):  # stave joints
        x = k * q
        y = math.sqrt(q * q - x * x) - 5
        r.rect(cx + x - t / 2, cy - y, t, 2 * y, "$wood.shade", stroke="none")
    b = by(style, 11.0, 10.0, 9.0)  # cross batten
    e = math.sqrt(q * q - 100) - 3
    r.rect(cx - e, cy - 10 - b / 2, 2 * e, b, "$wood.light", stroke_width=1.8)
    if tap:
        y = cy + q * 0.42
        r.rrect(cx - 5, y - 7, 10, 18, by(style, 4, 0, 2), "$tap", stroke_width=2)
        r.rrect(cx - 11, y - 12, 22, 7, by(style, 3, 0, 2), "$tap", stroke_width=2)


def build(style):
    r = start(META, style, COLOURS, "stack of three wine casks seen front-on: round oak heads with iron hoops, two on a wooden "
              "cradle with brass taps, one on top. Room fixture: a floor slot.")
    R = 48.0
    y1 = -11 - R
    y2 = y1 - math.sqrt((2 * R) ** 2 - (R + 1) ** 2) + 1
    r.poly([[-R - 1, y1], [R + 1, y1], [0, y2]], "$beam.shade", stroke="none")  # the dark between the casks
    r.rect(-60, y1, 120, -10 - y1, "$beam.shade", stroke="none")
    head(r, style, 0, y2, R, False)
    for sx in (-1, 1):
        head(r, style, sx * (R + 1), y1, R, True)
    r.rect(-94, -11, 188, 11, "$beam")
    for x in (-86, 0, 86):  # chocks
        w = 15 if x else 17
        outline(r, style, [[x - w, -9], [x + w, -9], [x + (4 if x <= 0 else 10), -25], [x - (4 if x >= 0 else 10), -25]],
                "$beam.light", rad=3)
    return finish(r, style)


if __name__ == "__main__":
    sys.exit(run("cask_stack", build))
