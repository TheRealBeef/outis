#!/usr/bin/env python3
"""Blackboard (a long wall board in a wooden frame, chalk writing, a tray with chalk and a sponge) in every
style, from the room fixture kit (_fixture.py). Drawn front-on, flat on the wall. Real size 130 x 300 x 8 cm; items
row room {place wall, mount_cm 85}.

    python scripts/dev/assets/items/blackboard.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="blackboard", name="blackboard", group="objects", subgroup="household",
            tags=["blackboard", "chalkboard", "board", "classroom", "school", "chalk", "lesson", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 130, "w": 300, "d": 8}, drawn="front", main="board",
            tier=2, aliases=["chalkboard", "school board"], shadow="none")
PROPS = {"rounded": {"W": 300, "H": 130, "F": 10, "T": 9, "chalk": 3.9},
         "simple": {"W": 300, "H": 130, "F": 8, "T": 8, "chalk": 3.9},
         "professional": {"W": 300, "H": 130, "F": 6, "T": 6, "chalk": 2.4}}
COLOURS = {
    "rounded": {"board": "#38a070", "wood": "#d29a55", "chalk": "#fff8e8", "sponge": "#ffd23f", "pink": "#ff9fb0",
                "line": "#24382e"},
    "simple": {"board": "#369469", "wood": "#c98a4b", "chalk": "#fbf6ea", "sponge": "#f5c93a", "pink": "#f59aa8",
               "line": "#2c4a3a"},
    "professional": {"board": "#3f7d61", "wood": "#a8784e", "chalk": "#eef0ea", "sponge": "#e2b843",
                     "pink": "#dba0a6", "line": "#26332c"},
}
# chalk strokes on a 10 x 14 cell (y down): the lesson on the board
GLYPHS = {"A": [[(0, 14), (5, 0), (10, 14)], [(2, 9), (8, 9)]],
          "B": [[(0, 14), (0, 0), (6, 0), (9, 3.5), (6, 7), (0, 7)], [(6, 7), (10, 10.5), (6, 14), (0, 14)]],
          "C": [[(10, 2), (6, 0), (2, 1.5), (0, 7), (2, 12.5), (6, 14), (10, 12)]],
          "1": [[(2, 3), (6, 0), (6, 14)]], "2": [[(0, 3), (3, 0), (8, 0), (10, 4), (0, 14), (10, 14)]],
          "3": [[(0, 1), (6, 0), (9, 3.5), (5, 7), (10, 10.5), (6, 14), (0, 13)]],
          "+": [[(5, 3), (5, 12)], [(0.5, 7.5), (9.5, 7.5)]], "=": [[(0, 5), (10, 5)], [(0, 10), (10, 10)]]}


def _write(r, text, x, y, k, width, fill="$chalk"):
    for i, ch in enumerate(text):
        for stroke in GLYPHS.get(ch, ()):
            r.line([[x + (i * 15 + a) * k, y + b * k] for a, b in stroke], fill, width, smooth=False)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, F, T, c = (P[k] for k in ("W", "H", "F", "T", "chalk"))
    r = Rig("Blackboard", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0, w = -W / 2 + 4, W - 8
    slab(r, style, x0, -H, w, H - T, "$wood", shade=False)
    bx, by, bw, bh = x0 + F, -H + F, w - 2 * F, H - T - 2 * F
    slab(r, style, bx, by, bw, bh, "$board", shade=style == "simple", gloss=False)
    _write(r, "ABC", bx + 18, by + 18, 2.0, c)
    r.line([[bx + 18, by + 62], [bx + 98, by + 62]], "$chalk", c, smooth=False)
    _write(r, "1+2=3", bx + bw - 124, by + 34, 1.55, c)
    sx, sy = bx + bw * 0.455, by + 40  # a chalk flower between the letters and the sum
    r.line([[sx, sy + 8], [sx, sy + 42]], "$chalk", c, smooth=False)
    r.line([[sx, sy + 34], [sx + 11, sy + 22]], "$chalk", c, smooth=False)
    for dx, dy in ((0, -10), (9.5, -3), (6, 8), (-6, 8), (-9.5, -3)):
        r.circle(sx + dx, sy + dy, 5.6, "$pink", stroke="none")
    r.circle(sx, sy, 5, "$sponge", stroke="none")
    for cx, cl, fill in ((-52, 18, "$chalk"), (-26, 14, "$pink")):
        slab(r, style, cx, -T - 8, cl, 8, fill, shade=False)
    slab(r, style, 60, -T - 11, 30, 11, "$sponge", shade=False)
    slab(r, style, -W / 2, -T, W, T, "$wood.shade", shade=False)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} blackboard seen front-on: a long dark green board in a wooden "
                             "frame with chalk letters, a sum and a sun, a chalk tray with chalks and a sponge. Room "
                             "fixture: hangs in a wall slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("blackboard", build))
