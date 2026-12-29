#!/usr/bin/env python3
"""Whiteboard with a plan on it, front-on, in every style (room fixture kit: _fixture.py).

    python scripts/dev/assets/items/whiteboard.py              # check sheets
    python scripts/dev/assets/items/whiteboard.py --save       # write the packs whose self-check is clear

Real size 160 x 98 cm with its pen tray; items row room.place wall.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="whiteboard", name="whiteboard", group="objects", subgroup="office",
            tags=["whiteboard", "meeting board", "board", "office", "plan", "chart", "sticky notes", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 98, "w": 160, "d": 6}, drawn="front",
            main="board", tier=2, aliases=["meeting board", "dry erase board"], shadow="none")
ABOUT = ("whiteboard seen front-on: a white board in a metal frame with a rising bar chart, a list, three sticky "
         "notes and a tray with pens and an eraser. Room fixture: hangs on a wall.")

PROPS = {"rounded": {"W": 208, "H": 120, "F": 8}, "simple": {"W": 208, "H": 120, "F": 6},
         "professional": {"W": 210, "H": 122, "F": 4}}
COLOURS = {
    "rounded": {"frame": "#9aa6b2", "board": "#fdfefe", "ink": "#3f7fd0", "red": "#e0544a", "green": "#4fa866",
                "note": "#ffd95a", "note2": "#ff9fb0", "line": "#36404a"},
    "simple": {"frame": "#97a2ad", "board": "#f8fafb", "ink": "#3b7ac6", "red": "#d64f45", "green": "#4a9c5f",
               "note": "#f7cf4d", "note2": "#f293a5", "line": "#4a5561"},
    "professional": {"frame": "#b4bcc4", "board": "#f6f8f9", "ink": "#33639a", "red": "#b84a40", "green": "#3f8152",
                     "note": "#ecc95a", "note2": "#dd8d9b", "line": "#3a4048"},
}


def _body(r, style, P):
    W, H, F = P["W"], P["H"], P["F"]
    x0, y0 = -W / 2, -H - 6
    slab(r, style, x0, y0, W, H, "$frame", shade=False)
    x, y, w, h = x0 + F, y0 + F, W - 2 * F, H - 2 * F
    r.rect(x, y, w, h, "$board", r=5 if style == "rounded" else 0,
           **({"stroke": "none"} if style == "simple" else {"stroke_width": 1.4}))
    if style == "simple":
        r.poly([[x + w * 0.7, y + h], [x + w, y + h * 0.5], [x + w, y + h]], "$board.shade", stroke="none")
    if style == "professional":
        r.poly([[x + 3, y + 3], [x + 40, y + 3], [x + 14, y + h * 0.6], [x + 3, y + h * 0.6]], "$board.light",
               stroke="none")
    t = {"rounded": 5.0, "simple": 4.0, "professional": 2.4}[style]
    bx, by = x + 14, y + h - 14  # chart: axes and bars
    r.line([[bx, y + 18], [bx, by], [bx + 68, by]], "$line", t * 0.8, smooth=False)
    for i, k in enumerate((20, 32, 28, 52)):
        r.rect(bx + 8 + i * 15, by - k, 10, k, ("$ink", "$ink", "$red", "$green")[i],
               r=2 if style == "rounded" else 0, stroke="none")
    lx = x + 96  # list: a tick box and a line each
    for i, k in enumerate((40, 30, 36) if style != "professional" else (42, 32, 38, 26)):
        ly = y + 22 + i * (22 if style != "professional" else 17)
        r.rect(lx, ly - 4, 8, 8, ("$green", "$green", "$red", "$red")[i], r=2 if style == "rounded" else 0,
               stroke="none")
        r.line([[lx + 14, ly], [lx + 14 + k, ly]], "$ink", t)
    for nx, ny, c in ((w - 34, 12, "$note"), (w - 38, 41, "$note2"), (w - 33, 69, "$note")):
        s = 22
        d = 0 if style != "simple" else 2
        poly(r, style, [[x + nx, y + ny], [x + nx + s, y + ny + d], [x + nx + s - d, y + ny + s], [x + nx - d, y + ny + s - d]],
             c, rad=2.0, stroke_width=1.4)
    slab(r, style, -W * 0.28, -10, W * 0.56, 10, "$frame", shade=False)
    for i, c in enumerate(("$ink", "$red", "$green")):
        r.rrect(-44 + i * 24, -15, 19, 5, 0.8 if style == "simple" else 2, c, stroke_width=1.2)
    r.rrect(32, -18, 20, 8, 1.2 if style == "simple" else 2, "$frame.shade", stroke_width=1.2)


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
