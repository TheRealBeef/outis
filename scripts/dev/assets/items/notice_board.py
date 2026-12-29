#!/usr/bin/env python3
"""Notice board (a cork pin board in a wooden frame with children's drawings and notes) in every style, from the
room fixture kit (_fixture.py). Drawn front-on, flat on the wall. Real size 90 x 130 x 4 cm; items row room {place
wall, mount_cm 110}.

    python scripts/dev/assets/items/notice_board.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="notice_board", name="notice board", group="objects", subgroup="household",
            tags=["notice board", "pin board", "cork board", "bulletin board", "classroom", "office", "drawings",
                  "fixture"], kind="object", template="object_rigid", size_cm={"h": 90, "w": 130, "d": 4},
            drawn="front", main="cork", tier=2, aliases=["pin board", "bulletin board", "cork board"], shadow="none")
PROPS = {"rounded": {"W": 182, "H": 126, "F": 9, "pin": 4.5}, "simple": {"W": 182, "H": 126, "F": 8, "pin": 4.2},
         "professional": {"W": 182, "H": 126, "F": 6, "pin": 3.4}}
COLOURS = {
    "rounded": {"cork": "#e8b878", "wood": "#a9683a", "page": "#fff8e8", "note": "#ffd23f", "red": "#e8443a",
                "blue": "#3d8bff", "green": "#5cc46a", "sun": "#ff9a2e", "line": "#3a2c22"},
    "simple": {"cork": "#dfae70", "wood": "#a0622f", "page": "#fbf6ea", "note": "#f5c93a", "red": "#d9483b",
               "blue": "#3f86e0", "green": "#5aa356", "sun": "#ee8a2c", "line": "#5a3f28"},
    "professional": {"cork": "#cfa574", "wood": "#8a5f3c", "page": "#f4f2ec", "note": "#e8c95e", "red": "#c94a3f",
                     "blue": "#3a7cc4", "green": "#4e9a58", "sun": "#d9843a", "line": "#3d2f24"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, F, pin = (P[k] for k in ("W", "H", "F", "pin"))
    r = Rig("Notice board", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    slab(r, style, x0, -H, W, H, "$wood", shade=False)
    slab(r, style, x0 + F, -H + F, W - 2 * F, H - 2 * F, "$cork", shade=False)
    # a house drawing
    x, y = x0 + F + 9, -H + F + 9
    slab(r, style, x, y, 60, 46, "$page", shade=False)
    r.rect(x + 5, y + 36, 50, 6, "$green", stroke="none")
    r.rect(x + 19, y + 21, 24, 16, "$blue", stroke="none")
    r.poly([[x + 14, y + 22], [x + 31, y + 8], [x + 48, y + 22]], "$red", stroke="none")
    # a sun drawing
    x2, y2 = x0 + F + 18, -F - 45
    slab(r, style, x2, y2, 48, 38, "$page", shade=False)
    r.circle(x2 + 24, y2 + 21, 9, "$sun", stroke="none")
    for dx, dy in ((0, -1), (0.8, -0.6), (1, 0.1), (-0.8, -0.6), (-1, 0.1), (0.7, 0.75), (-0.7, 0.75)):
        r.line([[x2 + 24 + dx * 11.5, y2 + 21 + dy * 11.5], [x2 + 24 + dx * 16, y2 + 21 + dy * 16]], "$sun", 3,
               smooth=False)
    # a yellow note
    x3, y3 = 2.0, -H + F + 12
    slab(r, style, x3, y3, 34, 34, "$note", shade=False)
    # a lined sheet (the timetable)
    x4, y4 = 12.0, -F - 55
    x5, y5 = W / 2 - F - 40, -H + F + 9
    slab(r, style, x5, y5, 32, 42, "$page", shade=False)
    r.circle(x5 + 16, y5 + 17, 7, "$red", stroke="none")
    r.line([[x5 + 16, y5 + 24], [x5 + 16, y5 + 36]], "$green", 3, smooth=False)
    slab(r, style, x4, y4 + 8, 60, 40, "$page", shade=False)
    for i, fill in enumerate(("$blue", "$line", "$line")):
        r.line([[x4 + 8, y4 + 20 + i * 9], [x4 + (52 if i < 2 else 36), y4 + 20 + i * 9]], fill, 3, smooth=False)
    for px, py, fill in ((x + 30, y + 3, "$blue"), (x2 + 24, y2 + 3, "$red"), (x3 + 17, y3 + 4, "$red"),
                         (x5 + 16, y5 + 4, "$blue"), (x4 + 30, y4 + 11, "$red")):
        r.circle(px, py, pin, fill)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} notice board seen front-on: a cork board in a wooden frame with a drawing "
                             "of a house, a drawing of a sun, a yellow note and a lined sheet, each on a pin. Room "
                             "fixture: hangs in a wall or side wall slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("notice_board", build))
