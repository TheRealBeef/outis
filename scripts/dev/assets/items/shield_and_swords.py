#!/usr/bin/env python3
"""Wall trophy: a heraldic shield over two crossed swords, in every style, drawn front-on. Real size 180 x 180 cm; items row
room {place wall, mount_cm 330}.

    python scripts/dev/assets/items/shield_and_swords.py [--save]
"""
from __future__ import annotations

import math
import sys

from _castle_kit import by, chord, finish, heater, start
from _fixture import run
from outis_anim import clip

META = dict(id="shield_and_swords", name="shield and crossed swords", main="field", size_cm={"h": 175, "w": 180, "d": 15},
            tags=["shield", "crossed swords", "coat of arms", "wall trophy", "castle", "knight", "medieval", "heraldry",
                  "fixture"],
            aliases=["wall shield", "coat of arms", "crossed swords on a shield"], shadow="none")
COLOURS = {
    "rounded": {"field": "#3f74d8", "white": "#fff6e4", "gold": "#ffd23f", "steel": "#dfe7f0", "grip": "#8a5a36",
                "line": "#26344f"},
    "simple": {"field": "#356bcf", "white": "#f8f1e2", "gold": "#f5c93a", "steel": "#d3dce6", "grip": "#7f5130",
               "line": "#2f4470"},
    "professional": {"field": "#2f4f86", "white": "#ece5d6", "gold": "#cfa443", "steel": "#bcc5ce", "grip": "#5d402a",
                     "line": "#222b3a"},
}


def build(style):
    r = start(META, style, COLOURS, "wall trophy seen front-on: a blue and cream quartered shield with a gold rim over two crossed "
              "swords, points up. Room fixture: hangs on a wall.")
    cy = -96.0
    for sx in (1, -1):  # swords: hilt low, point high on the other side
        u = math.radians(46)
        d, n = (sx * math.sin(u), -math.cos(u)), (math.cos(u), sx * math.sin(u))

        def at(a, b):
            return [a * d[0] + b * n[0], cy + a * d[1] + b * n[1]]
        w = by(style, 7.5, 7.0, 6.0)
        r.poly([at(-78, -w), at(104, -w), at(122, 0), at(104, w), at(-78, w)], "$steel")
        r.poly([at(-78, 0), at(118, 0), at(103, w - 1.5), at(-78, w - 1.5)], "$steel.shade", stroke="none")
        r.poly([at(-108, -4.5), at(-80, -4.5), at(-80, 4.5), at(-108, 4.5)], "$grip")
        g = by(style, 5.5, 5.0, 4.0)
        r.capsule(at(-79, -21), at(-79, 21), g, fill="$gold")
        r.circle(*at(-112, 0), by(style, 9, 8.5, 7.5), "$gold")
    rim = heater(0, cy - 66, 112, 136)
    r.poly(rim, "$gold")
    b = by(style, 9.0, 8.5, 7.0)
    inner = heater(0, cy - 66 + b, 112 - 2 * b, 136 - 2.5 * b)
    r.poly(inner, "$field", stroke="none")
    for box in ([[0, cy - 80], [70, cy - 80], [70, cy - 6], [0, cy - 6]], [[-70, cy - 6], [0, cy - 6], [0, cy + 90], [-70, cy + 90]]):
        r.poly([list(q) for q in clip(inner, box)], "$white", stroke="none")
    chord(r, style, [q for q in clip(inner, [[0, cy - 6], [70, cy - 6], [70, cy + 90], [0, cy + 90]])], "$field")
    r.poly(inner, "none", stroke="$line", stroke_width=by(style, 2.6, 2.2, 1.5))

    def cross(x, y, slot):
        a, c = 14.0, by(style, 5.0, 4.6, 3.8)
        r.poly([[x - c, y - a], [x + c, y - a], [x + c, y - c], [x + a, y - c], [x + a, y + c], [x + c, y + c], [x + c, y + a],
                [x - c, y + a], [x - c, y + c], [x - a, y + c], [x - a, y - c], [x - c, y - c]], slot, stroke="none")
    cross(-23, cy - 31, "$gold")
    cross(23, cy - 31, "$field")
    cross(-19, cy + 16, "$field")
    cross(19, cy + 16, "$gold")
    r.ground()
    return finish(r, style)


if __name__ == "__main__":
    sys.exit(run("shield_and_swords", build))
