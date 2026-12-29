#!/usr/bin/env python3
"""writing_desk (a hotel room's desk with telephone, folder and tea tray) in every style. Drawn front-on: a wooden top
on a drawer unit and a side panel, open knee space. Real size 130 x 76 x 55 cm, 98 cm with the kettle.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/writing_desk.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, drawer, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="writing_desk", name="writing desk", group="objects", subgroup="household",
            tags=["writing desk", "desk", "hotel desk", "telephone", "kettle", "tea tray", "hotel room", "study",
                  "furniture", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 98, "w": 132, "d": 55}, drawn="front", main="wood",
            tier=2, aliases=["hotel desk", "hotel room desk", "desk with a telephone"])
# W top width, H top height, T thickness, D top band, U drawer unit width, L side panel width, B plinth
PROPS = {"rounded": {"W": 200, "H": 116, "T": 13, "D": 17, "U": 64, "L": 14, "B": 9},
         "simple": {"W": 200, "H": 116, "T": 10, "D": 16, "U": 62, "L": 11, "B": 8},
         "professional": {"W": 202, "H": 117, "T": 7, "D": 15, "U": 60, "L": 8, "B": 8}}
COLOURS = {
    "rounded": {"wood": "#a9683a", "plinth": "#5a3a26", "metal": "#ffd23f", "steel": "#c3ccd6", "phone": "#fff3dc",
                "folder": "#3d8bff", "cup": "#ffffff", "tray": "#d2483f", "dark": "#565d69",
                "line": "#3a2c22"},
    "simple": {"wood": "#a5663a", "plinth": "#5f3f2b", "metal": "#f2c43c", "steel": "#bcc5cf", "phone": "#f6f1e7",
               "folder": "#3a7fe0", "cup": "#ffffff", "tray": "#c9463e", "dark": "#565d69",
               "line": "#4a3225"},
    "professional": {"wood": "#80502f", "plinth": "#4a3122", "metal": "#d6b05a", "steel": "#c6cdd4",
                     "phone": "#ebe5d8", "folder": "#345f94", "cup": "#f7f6f2",
                     "tray": "#8f3d37", "dark": "#50565f", "line": "#33251c"},
}


def _phone(r, style, cx, y):
    poly(r, style, [[cx - 20, y], [cx + 20, y], [cx + 13, y - 15], [cx - 13, y - 15]], "$phone", rad=3.0)
    r.rect(cx - 7, y - 11, 14, 8, "$dark", r=2 if style == "rounded" else 0, stroke="none")
    slab(r, style, cx - 22, y - 23, 44, 8, "$phone", shade=False)
    for s in (-1, 1):
        slab(r, style, cx + s * 17 - 6, y - 23, 12, 12, "$phone", shade=False)


def _tray(r, style, cx, y):
    slab(r, style, cx - 34, y - 5, 68, 6, "$tray", shade=False)
    kx, ky = cx - 12, y - 5
    if style == "simple":
        r.poly([[kx + 13, ky - 21], [kx + 25, ky - 21], [kx + 25, ky - 5], [kx + 13, ky - 5], [kx + 13, ky - 9],
                [kx + 20, ky - 9], [kx + 20, ky - 17], [kx + 13, ky - 17]], "$dark")
    else:
        r.path(f"M {kx + 10} {ky - 23} C {kx + 28} {ky - 25} {kx + 28} {ky - 4} {kx + 12} {ky - 5} L {kx + 12} {ky - 10} "
               f"C {kx + 21} {ky - 10} {kx + 21} {ky - 18} {kx + 10} {ky - 17} Z", "$dark")
    poly(r, style, [[kx - 13, ky - 21], [kx - 22, ky - 25], [kx - 14, ky - 12]], "$steel", rad=1.5)
    poly(r, style, [[kx - 15, ky], [kx + 15, ky], [kx + 11, ky - 27], [kx - 11, ky - 27]], "$steel", rad=4.0)
    if style != "rounded":
        r.poly([[kx + 5, ky - 2], [kx + 13, ky - 2], [kx + 9.5, ky - 25], [kx + 5, ky - 25]], "$steel.shade", stroke="none")
    slab(r, style, kx - 5, ky - 32, 10, 5, "$dark", shade=False)
    poly(r, style, [[cx + 15, ky], [cx + 27, ky], [cx + 30, ky - 13], [cx + 12, ky - 13]], "$cup", rad=2.5)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, T, D, U, L, B = (P[k] for k in ("W", "H", "T", "D", "U", "L", "B"))
    r = Rig("Writing desk", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0, x1 = -W / 2, W / 2
    slab(r, style, x0 + 5, -H + T, W - 10, 20, "$wood.shade", shade=False)          # the apron over the knee space
    slab(r, style, x0 + 6, -H + T, L, H - T, "$wood", shade=False)
    ux = x1 - 6 - U
    plinth(r, style, ux, U, B + 2, inset=2.0)
    slab(r, style, ux, -H + T, U, H - T - B, "$wood.shade", shade=False)
    g = 4.0
    dh = (H - T - B - 4 * g) / 3
    for i in range(3):
        y = -H + T + g + i * (dh + g)
        if style == "professional":     # the kit's drawer handle has a light line too thin for this size
            slab(r, style, ux + g, y, U - 2 * g, dh, "$wood", shade=False)
            r.rrect(ux + U / 2 - 9, y + dh / 2 - 2, 18, 4, 2, "$metal")
        else:
            drawer(r, style, ux + g, y, U - 2 * g, dh, "$wood", knob="$metal")
    top_band(r, style, x0, -H, W, D, "$wood")
    slab(r, style, x0, -H, W, T, "$wood", shade=style == "professional")
    r.part("things", [0.0, -H - D * 0.4], parent="body", z=1)
    y = -H - D * 0.35
    _phone(r, style, x0 + 34, y)
    fx = -8                                           # the folder with the letter paper and a pen, lying flat
    poly(r, style, [[fx - 27, y + 2], [fx + 27, y + 2], [fx + 22, y - 8], [fx - 22, y - 8]], "$folder", rad=1.5)
    r.poly([[fx - 18, y - 0.5], [fx + 8, y - 0.5], [fx + 7, y - 6], [fx - 15, y - 6]], "$cup", stroke="none")
    _tray(r, style, x1 - 46, y)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} hotel writing desk seen front-on: a dark wooden top on three drawers "
                             "and a side panel, on it a cream telephone, a blue folder with letter paper and a red "
                             "tray with a kettle and a cup. Room furniture: floor_back_* slots, a chair in front.")
    return r


if __name__ == "__main__":
    sys.exit(run("writing_desk", build))
