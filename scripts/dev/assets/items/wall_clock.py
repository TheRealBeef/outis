#!/usr/bin/env python3
"""Round wall clock, front-on, in every style (room fixture kit: _fixture.py).

    python scripts/dev/assets/items/wall_clock.py              # check sheets
    python scripts/dev/assets/items/wall_clock.py --save       # write the packs whose self-check is clear

Real size 36 cm across; items row room.place wall.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402

META = dict(id="wall_clock", name="wall clock", group="objects", subgroup="household",
            tags=["wall clock", "clock", "time", "office", "classroom", "station", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 36, "w": 36, "d": 5}, drawn="front",
            main="rim", tier=2, aliases=["office clock", "round clock"], shadow="none")
ABOUT = ("round wall clock seen front-on: a dark rim, a white face with hour marks, black hands at ten past ten and "
         "a red second hand. Room fixture: hangs on a wall.")

PROPS = {"rounded": {"R": 60, "F": 47, "hand": 7.0, "marks": 4}, "simple": {"R": 60, "F": 49, "hand": 6.0, "marks": 12},
         "professional": {"R": 60, "F": 53, "hand": 4.4, "marks": 12}}
COLOURS = {
    "rounded": {"rim": "#3f8fd2", "face": "#ffffff", "ink": "#2f3943", "red": "#e0544a", "line": "#2b333c"},
    "simple": {"rim": "#4a5561", "face": "#f8fafb", "ink": "#36404a", "red": "#d64f45", "line": "#36404a"},
    "professional": {"rim": "#3b434c", "face": "#f5f6f4", "ink": "#262b31", "red": "#b84a40", "line": "#22272c"},
}


def _body(r, style, P):
    import math
    R, F, t, n = P["R"], P["F"], P["hand"], P["marks"]
    cy = -R

    def at(deg, k):
        a = math.radians(deg)
        return [round(k * math.sin(a), 2), round(cy - k * math.cos(a), 2)]

    r.circle(0, cy, R, "$rim")
    if style == "professional":
        r.ring(0, cy, R - 2.0, R - 4.0, "$rim.light", stroke="none")
    r.circle(0, cy, F, "$face", stroke_width=1.6)
    if style == "simple":
        arc = [at(60 + i * 10, F - 1) for i in range(13)]
        r.poly(arc, "$face.shade", stroke="none")
    for i in range(n):
        a = i * 360 / n
        big = i % (n // 4) == 0
        w = {"rounded": 6.0, "simple": 4.0 if big else 2.6, "professional": 3.2 if big else 1.6}[style]
        r.line([at(a, F - 6), at(a, F - (14 if big else 11))], "$ink", w)
    for deg, k, wd in ((305, F * 0.5, t), (60, F * 0.66, t * 0.75)):
        if style == "rounded":
            r.line([[0, cy], at(deg, k)], "$ink", wd)
        else:  # tapered hands
            a = math.radians(deg)
            nx, ny = math.cos(a) * wd / 2, math.sin(a) * wd / 2
            x, y = at(deg, k)
            r.poly([[-nx, cy - ny], [nx, cy + ny], [x + nx * 0.6, y + ny * 0.6], [x - nx * 0.6, y - ny * 0.6]], "$ink",
                   stroke="none")
    r.line([at(0, -F * 0.18), at(180, F * 0.7)], "$red", max(1.4, t * 0.3))
    r.circle(0, cy, t * 0.8, "$ink", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig(META["name"].capitalize(), "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    _body(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} " + ABOUT
    return r


if __name__ == "__main__":
    sys.exit(run(META["id"], build))
