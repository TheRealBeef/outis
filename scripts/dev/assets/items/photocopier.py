#!/usr/bin/env python3
"""Office photocopier, front-on, in every style (room fixture kit: _fixture.py).

    python scripts/dev/assets/items/photocopier.py              # check sheets
    python scripts/dev/assets/items/photocopier.py --save       # write the packs whose self-check is clear

Real size 62 x 112 x 60 cm. Floor item with a working face (items row room.clear_cm 80).
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, drawer, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="photocopier", name="photocopier", group="objects", subgroup="office",
            tags=["photocopier", "copier", "copy machine", "printer", "office", "paper", "scanner", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 112, "w": 78, "d": 60}, drawn="front",
            main="case", tier=2, aliases=["copier", "copy machine", "office printer"])
ABOUT = ("office photocopier seen front-on: a pale cabinet with paper drawers, a dark output slot with a printed "
         "sheet, a control panel and a lid on top. Room fixture: stands on the floor against the back wall.")

PROPS = {"rounded": {"W": 92, "H": 126, "g": 4, "B": 9}, "simple": {"W": 92, "H": 126, "g": 3, "B": 8},
         "professional": {"W": 94, "H": 128, "g": 2.5, "B": 7}}
COLOURS = {
    "rounded": {"case": "#eef2f5", "dark": "#586573", "metal": "#8f9aa6", "plinth": "#5a6572", "paper": "#ffffff",
                "screen": "#7cc8f5", "go": "#4fbf6a", "ink": "#7f8b97", "line": "#36404a"},
    "simple": {"case": "#e8edf0", "dark": "#525d69", "metal": "#8f9aa6", "plinth": "#59646f", "paper": "#fbfcfc",
               "screen": "#6fbbea", "go": "#48b062", "ink": "#7f8b97", "line": "#4a5561"},
    "professional": {"case": "#dfe3e6", "dark": "#58616b", "metal": "#a3acb5", "plinth": "#565d66", "paper": "#f7f8f8",
                     "screen": "#79b2d8", "go": "#4a9a5e", "ink": "#8b949d", "line": "#343a41"},
}


def _body(r, style, P):
    W, H, g, B = P["W"], P["H"], P["g"], P["B"]
    x0 = -W / 2
    plinth(r, style, x0, W, B)
    slab(r, style, x0, -H, W, H - B, "$case.shade", shade=False)
    dh = 21.0
    y = -B - g
    for i in range(3):
        drawer(r, style, x0 + g, y - dh, W - 2 * g, dh, "$case", knob="$dark")
        y -= dh + g
    slot = 22.0  # the output slot with a sheet lying out of it
    slab(r, style, x0 + g, y - slot, W - 2 * g, slot, "$dark", shade=False)
    poly(r, style, [[-24, y - 12], [22, y - 12], [27, y + 2], [-29, y + 2]], "$paper", rad=2.0, stroke_width=1.4)
    for i in range(2):
        r.line([[-18 - i * 2, y - 8 + i * 4.5], [12 - i * 6, y - 8 + i * 4.5]], "$ink", 2.0)
    y -= slot + g
    slab(r, style, x0, -H, W, H + y, "$case", shade=style == "simple")
    top_band(r, style, x0, -H, W, 10, "$case")
    slab(r, style, x0 + 5, -H - 15, W - 18, 13, "$dark", shade=False)  # the lid, closed
    if style == "professional":
        r.rect(x0 + 8, -H - 13.5, W - 40, 2, "$dark.light", stroke="none")
    px, pw = W / 2 - 30, 46  # control panel, standing out to the right
    slab(r, style, px, -H - 1, pw, 17, "$dark", shade=False)
    r.rect(px + 5, -H + 3, 20, 9, "$screen", r=2 if style == "rounded" else 0, stroke="none")
    r.circle(px + 35, -H + 7.5, 4.2 if style != "professional" else 3.4, "$go", stroke="none")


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
