#!/usr/bin/env python3
"""Great stone hearth (castle fireplace: stone jambs, a heavy lintel, a tapering hood with a shield, logs and a big fire) in
every style. States lit (rest) and out. Drawn front-on. Real size 350 x 480 x 90 cm; items row room {place floor, clear_cm 80}.

    python scripts/dev/assets/items/stone_hearth.py [--save]
"""
from __future__ import annotations

import sys

from _castle_kit import by, chord, courses, finish, heater, outline, start
from _fixture import run, slab
from fireplace import _flame

META = dict(id="stone_hearth", name="great stone hearth", main="stone", size_cm={"h": 480, "w": 355, "d": 90},
            tags=["hearth", "stone fireplace", "great hall", "castle", "medieval", "fire", "chimney", "fixture"],
            aliases=["castle fireplace", "hooded fireplace", "medieval fireplace"])
COLOURS = {
    "rounded": {"stone": "#cfc6b8", "trim": "#e9e1d2", "firebox": "#3a2c2c", "log": "#8a5a36", "flame": "#ff7a2e",
                "core": "#ffd23f", "shield": "#d8433f", "gold": "#ffd23f", "line": "#4a3d34"},
    "simple": {"stone": "#c3b9a8", "trim": "#e2d9c7", "firebox": "#3a2d2d", "log": "#8a5a36", "flame": "#ff7a2e",
               "core": "#ffd23f", "shield": "#cf3f3b", "gold": "#f5c93a", "line": "#5c4e42"},
    "professional": {"stone": "#aca292", "trim": "#cdc4b3", "firebox": "#2c2424", "log": "#75502f", "flame": "#d6603a",
                     "core": "#e9c24e", "shield": "#9d3330", "gold": "#c9a24a", "line": "#383029"},
}
W, OW, OH, S, L, HOOD, TOP = 226.0, 146.0, 126.0, 14.0, 26.0, 174.0, 330.0


def build(style):
    r = start(META, style, COLOURS, "great stone hearth seen front-on: stone jambs, a heavy lintel, a tapering stone hood "
              "with a red shield, logs and a big fire on a raised hearth; state lit (as drawn, glows) / out (logs only). "
              "Room fixture: a floor_back_* slot against the back wall.")
    x0 = -W / 2
    spring = -S - OH
    hood = [[-W / 2 + 4, -HOOD], [W / 2 - 4, -HOOD], [64, -TOP], [-64, -TOP]]
    outline(r, style, hood, "$stone")
    chord(r, style, hood, "$stone")

    def hood_at(y):
        k = min(1.0, max(0.0, (y + TOP) / (TOP - HOOD)))
        a = 64 + (W / 2 - 4 - 64) * k
        if -300 < y < -196:
            return [(-a, -40), (40, a)]
        return [(-a, a)]
    courses(r, style, -TOP, -HOOD, by(style, 5, 5, 7), "$stone", hood_at)
    wall = [[x0, 0], [x0, spring - L + 4], [-x0, spring - L + 4], [-x0, 0]]
    outline(r, style, wall, "$stone")
    r.rect(-OW / 2, spring - 2, OW, OH + 2, "$firebox", stroke="none")
    courses(r, style, spring, -S, by(style, 4, 4, 6), "$stone", lambda y: [(x0, -OW / 2), (OW / 2, -x0)],
            block=1.4)
    if style == "professional":
        r.poly([[-OW / 2, spring], [OW / 2, spring], [OW / 2, spring + 9], [-OW / 2, spring + 9]], "$firebox.shade",
               stroke="none")
    for sx in (-1, 1):  # corbels under the lintel
        a = sx * OW / 2
        outline(r, style, [[a, spring], [a - sx * 20, spring], [a - sx * 14, spring + 11], [a, spring + 26]], "$trim", rad=3)
    slab(r, style, x0 - 6, spring - L, W + 12, L, "$trim", shade=style != "rounded")
    slab(r, style, x0 - 9, -HOOD, W + 18, 9, "$trim", shade=False)
    slab(r, style, -72, -TOP - 1, 144, 12, "$trim", shade=False)
    sh = heater(0, -290, 58, 70)
    r.poly(sh, "$shield")
    chord(r, style, sh, "$shield")
    r.poly([[-29, -254], [0, -272], [29, -254], [29, -241], [0, -259], [-29, -241]], "$gold", stroke_width=1.6)
    slab(r, style, x0 - 9, -S, W + 18, S, "$trim", shade=False)
    base = -S - 12
    r.part("fire", [0.0, base], parent="body", z=2)
    _flame(r, style, 0.0, base + 2, OW * 0.62, OH * 0.7, "$flame")
    _flame(r, style, 0.0, base + 2, OW * 0.34, OH * 0.42, "$core", stroke="none")
    r.draw("out")
    r.draw(None)
    r.part("logs", [0.0, -S], parent="body", z=3)
    t = by(style, 9.0, 8.5, 7.5)
    for (ax, ay), (bx, b_y) in (((-52, -t), (50, -t - 3)), ((-44, -t - 11), (46, -t - 2))):
        if style == "simple":
            r.poly([[ax, ay - t - S], [bx, b_y - t - S], [bx, b_y + t - S], [ax, ay + t - S]], "$log")
        else:
            r.capsule([ax, ay - S], [bx, b_y - S], t, fill="$log")
        r.ellipse(bx, b_y - S, t * .55, t * .75, "$log.light", stroke="none")
    r.state("lit", {"fire": 0})
    r.state("out", {"fire": {"swap": "out"}})
    r.glow([0.0, -S - 42], 32, "#ffb347", states=("lit",), parent="body", rays=0, rest=True, z=1)
    return finish(r, style)


if __name__ == "__main__":
    sys.exit(run("stone_hearth", build))
