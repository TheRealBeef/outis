#!/usr/bin/env python3
"""Castle window (a pointed stone frame, two lights with diamond leading, a stained quatrefoil) in every style, drawn front-on.
Real size 170 x 320 cm; items row room {place wall, mount_cm 170}.

    python scripts/dev/assets/items/leaded_window.py [--save]
"""
from __future__ import annotations

import sys

from _castle_kit import by, chord, finish, lancet, start
from _fixture import run, slab
from outis_anim import clip

META = dict(id="leaded_window", name="leaded castle window", main="stone", size_cm={"h": 320, "w": 172, "d": 20},
            tags=["leaded window", "gothic window", "castle window", "stained glass", "church", "medieval", "window",
                  "fixture"],
            aliases=["gothic window", "castle window", "lancet window", "stained glass window"], shadow="none")
COLOURS = {
    "rounded": {"stone": "#cfc6b8", "glass": "#a9dff7", "lead": "#55606e", "red": "#e8524d", "blue": "#4a80e0",
                "gold": "#ffd23f", "line": "#4a3d34"},
    "simple": {"stone": "#c3b9a8", "glass": "#90d2f2", "lead": "#5c6775", "red": "#d8443f", "blue": "#3d72d2",
               "gold": "#f5c93a", "line": "#5c4e42"},
    "professional": {"stone": "#aca292", "glass": "#a3c6d8", "lead": "#434b54", "red": "#a93a36", "blue": "#345a92",
                     "gold": "#cfa443", "line": "#383029"},
}


def build(style):
    r = start(META, style, COLOURS, "castle window seen front-on: a pointed stone frame, two tall lights with diamond leading, "
              "red and blue stained borders and a gold and red rose at the top. Room fixture: hangs on a wall.")
    frame = lancet(0, 124, -10, -250, 92)
    r.poly(frame, "$stone")
    chord(r, style, frame, "$stone")
    t = by(style, 3.6, 3.2, 2.2)
    for cx, slot in ((-26, "red"), (26, "blue")):
        light = lancet(cx, 42, -20, -182, 36)
        r.poly(light, f"${slot}")
        pane = lancet(cx, 30, -26, -172, 28)
        r.poly(pane, "$glass", stroke="none")
        step = by(style, 34.0, 32.0, 23.0)
        for i in range(-3, int(170 / step) + 3):  # diamond leading, cut to the pane
            y = -20 - i * step
            for d in (1, -1):
                bar = [[cx - 18, y - t * 0.8], [cx + 18, y - 36 * d * 0.95 - t * 0.8], [cx + 18, y - 36 * d * 0.95 + t * 0.8],
                       [cx - 18, y + t * 0.8]]
                cut = clip(bar, pane)
                if cut and len(cut) > 2:
                    r.poly([list(q) for q in cut], "$lead", stroke="none")
        r.poly(pane, "none", stroke="$lead", stroke_width=by(style, 2.4, 2.2, 1.4))
    ry = -201.0
    for dx, dy in ((0, -11), (11, 0), (0, 11), (-11, 0)):  # the rose
        r.circle(dx, ry + dy, 9.5, "$red" if dx == 0 else "$blue", stroke_width=2)
    r.circle(0, ry, 7.5, "$gold", stroke_width=2)
    slab(r, style, -68, -12, 136, 12, "$stone", shade=False)
    return finish(r, style)


if __name__ == "__main__":
    sys.exit(run("leaded_window", build))
