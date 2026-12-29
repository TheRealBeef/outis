#!/usr/bin/env python3
"""Throne on a two-step dais (tall pointed back, gilt frame, red upholstery) in every style, drawn front-on. Real size
200 x 290 x 160 cm, the dais included; items row room {place floor}.

    python scripts/dev/assets/items/throne.py [--save]
"""
from __future__ import annotations

import sys

from _castle_kit import by, chord, finish, lancet, outline, start
from _fixture import run, slab, top_band

META = dict(id="throne", name="throne", main="velvet", size_cm={"h": 290, "w": 230, "d": 160},
            tags=["throne", "royal seat", "king", "queen", "castle", "palace", "great hall", "chair", "fixture"],
            aliases=["king's chair", "royal throne", "royal chair"])
COLOURS = {
    "rounded": {"velvet": "#d8433f", "gold": "#ffd23f", "gem": "#4aa3f0", "stone": "#cfd3da", "carpet": "#7d4bb5",
                "line": "#5a2f16"},
    "simple": {"velvet": "#cf3f3b", "gold": "#f5c93a", "gem": "#3d92dd", "stone": "#c2c7cf", "carpet": "#7446a8",
               "line": "#6b4c1a"},
    "professional": {"velvet": "#9d3330", "gold": "#cfa443", "gem": "#3b6f9e", "stone": "#a9adb3", "carpet": "#5a3d7c",
                     "line": "#3f2f1a"},
}


def build(style):
    r = start(META, style, COLOURS, "throne seen front-on: a tall pointed back and arms in gilt wood, red upholstery, a blue "
              "gem at the top, standing on a two-step stone dais with a purple carpet. Room fixture: a floor_back_* slot.")
    # dais
    for w, y, h in ((176.0, 0.0, 15.0), (138.0, -20.0, 15.0)):
        top_band(r, style, -w / 2, y - h, w, 6, "$stone")
        slab(r, style, -w / 2, y - h, w, h, "$stone", shade=False)
    r.rect(-29, -15, 58, 15, "$carpet", stroke_width=1.6)
    r.rect(-27, -20.8, 54, 5.8, "$carpet.light", stroke="none")
    r.rect(-26, -35, 52, 14.5, "$carpet", stroke_width=1.6)
    f = -37.0  # the throne's floor
    k = by(style, 10.0, 9.0, 7.5)
    for sx in (-1, 1):  # posts with ball tops
        r.rrect(sx * 37 - k / 2, -178, k, 178 + f, by(style, 4, 0, 1.5), "$gold")
        r.circle(sx * 37, -183, by(style, 8, 7, 6), "$gold")
    back = lancet(0, 74, f - 40, -214, 58)
    r.poly(back, "$gold", smooth=False)
    chord(r, style, back, "$gold")
    inner = lancet(0, 74 - 2 * k, f - 40, -214 + k * 1.5, 50)
    r.poly(inner, "$velvet")
    chord(r, style, inner, "$velvet")
    r.circle(0, -219, by(style, 9, 8, 7), "$gem")
    if style != "simple":  # buttons
        for bx, y in ((0, -168), (-14, -146), (14, -146), (0, -124), (-14, -102), (14, -102)):
            r.circle(bx, y, by(style, 3.4, 3, 2.2), "$velvet.shade", stroke="none")
    # seat, apron, legs
    r.rect(-38, f - 24, 76, 23, "$gold.shade", stroke="none")  # the closed base under the seat
    for sx in (-1, 1):
        r.rrect(sx * 42 - 6.5, f - 44, 13, 44, by(style, 4, 0, 1.5), "$gold")
    slab(r, style, -38, f - 36, 76, 17, "$gold", shade=style != "rounded")
    if style == "simple":
        outline(r, style, [[-37, f - 36], [37, f - 36], [33, f - 50], [-33, f - 50]], "$velvet")
    else:
        r.rrect(-37, f - 52, 74, 17, by(style, 8, 0, 5), "$velvet")
        r.rrect(-29, f - 50, 40, 4, 2, "$velvet.light", stroke="none")
    for sx in (-1, 1):  # arms, seen from the front: scroll ends
        r.rrect(sx * 42 - 5, f - 78, 10, 36, by(style, 4, 0, 1.5), "$gold")
        r.rrect(sx * 42 - 10, f - 84, 20, 14, by(style, 7, 2, 5), "$gold")
        r.rrect(sx * 42 - 8, f - 90, 16, 7, by(style, 3.5, 1, 3), "$velvet")
        r.rrect(sx * 42 - 9, f - 7, 18, 7, by(style, 3, 0, 1.5), "$gold")
    return finish(r, style)


if __name__ == "__main__":
    sys.exit(run("throne", build))
