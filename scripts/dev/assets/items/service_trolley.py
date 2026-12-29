#!/usr/bin/env python3
"""Service trolley in every style: a room fixture (kit: _fixture.py, guide: Making interiors).

A cabin crew's drinks trolley seen from its long side: steel box with two panels, push handles, castors; a coffee
pot, a juice carton, cans and a stack of cups on top. Real size 86 x 128 x 32 cm.

    python scripts/dev/assets/items/service_trolley.py --save
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, slab, top_band, run  # noqa: E402


def box(r, style, x, y, w, h, fill, **kw):
    """A small plain block (rounded: soft corners)."""
    r.rrect(x, y, w, h, min(3.0, w / 2, h / 2) if style == "rounded" else 0, fill, **kw)


META = dict(id="service_trolley", name="service trolley", group="objects", subgroup="household",
            tags=["service trolley", "drinks trolley", "airline trolley", "catering cart", "drinks cart", "cabin crew",
                  "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 128, "w": 86, "d": 32}, drawn="front",
            main="panel", tier=2, aliases=["drinks trolley", "drinks cart", "airline cart"])

SKELETON = {"body": (None, 0, "body"), "drinks": ("body", 1, None)}

PROPS = {
    "rounded": {"W": 114, "H": 150, "T": 9, "D": 9, "wr": 9, "g": 6},
    "simple": {"W": 116, "H": 150, "T": 8, "D": 9, "wr": 8.5, "g": 5},
    "professional": {"W": 118, "H": 150, "T": 6, "D": 8, "wr": 8, "g": 4},
}

COLOURS = {
    "rounded": {"panel": "#5f86e0", "steel": "#c6cfd8", "wheel": "#626c78", "pot": "#dfe5ea", "juice": "#ffa63d",
                "can": "#e8574f", "cup": "#ffffff", "metal": "#8f9ba7", "line": "#2b3a55"},
    "simple": {"panel": "#4472d2", "steel": "#b9c3cd", "wheel": "#626c78", "pot": "#d5dce3", "juice": "#ff9a26",
               "can": "#e0483f", "cup": "#ffffff", "metal": "#8591a0", "line": "#31425f"},
    "professional": {"panel": "#3f5f9c", "steel": "#b3bbc3", "wheel": "#5a636d", "pot": "#c9d0d6", "juice": "#d98a35",
                     "can": "#b5443c", "cup": "#f2f3f1", "metal": "#7f8993", "line": "#2c3442"},
}


def joints(P):
    return {"body": (0.0, 0.0), "drinks": (0.0, -float(P["H"]))}


def _body(r, style, P):
    W, H, T, D, wr, g = (P[k] for k in ("W", "H", "T", "D", "wr", "g"))
    for x in (-W * 0.38, W * 0.38):
        box(r, style, x - 4, -wr * 2 - 5, 8, 9, "$metal")
        r.circle(x, -wr, wr, "$wheel")
        r.circle(x, -wr, wr * 0.35, "$metal", stroke="none")
    y0 = -H + T
    h = H - T - wr * 2 - 3
    slab(r, style, -W / 2, y0, W, h, "$steel", shade=False)
    pw = (W - 3 * g) / 2
    for i in (0, 1):
        x = -W / 2 + g + i * (pw + g)
        slab(r, style, x, y0 + g, pw, h - 2 * g, "$panel", gloss=style == "professional")
        box(r, style, x + pw * 0.25, y0 + g + 12, pw * 0.5, 6, "$steel")
    top_band(r, style, -W / 2 - 3, -H, W + 6, D, "$steel")
    slab(r, style, -W / 2 - 3, -H, W + 6, T, "$steel", shade=style != "rounded")


def _drinks(r, style, P):
    y = -P["H"] - P["D"] * 0.35
    rd = {"rounded": 5, "simple": 1, "professional": 2}[style]
    slab(r, style, -10, y - 34, 19, 34, "$juice", shade=style != "rounded")
    box(r, style, -10, y - 21, 19, 9, "$cup", stroke_width=LINE_W[style] * 0.6)
    poly(r, style, [[-10, y - 34], [9, y - 34], [5, y - 41], [-6, y - 41]], "$juice.shade")
    r.rrect(-52, y - 32, 26, 32, rd + 3, "$pot")
    poly(r, style, [[-49, y - 32], [-29, y - 32], [-33, y - 40], [-45, y - 40]], "$metal")
    r.line([[-26, y - 26], [-18, y - 24], [-18, y - 12], [-26, y - 8]], "$line", {"rounded": 4.4, "simple": 4,
                                                                            "professional": 3}[style])
    if style == "professional":
        box(r, style, -48, y - 28, 3, 22, "$pot.light", stroke="none")
    elif style == "simple":
        poly(r, style, [[-33, y - 30], [-28, y - 30], [-28, y - 3], [-40, y - 3]], "$pot.shade", stroke="none")
    for x in (15, 29):
        slab(r, style, x, y - 22, 11, 22, "$can", shade=False)
        box(r, style, x + 1.5, y - 14, 8, 5, "$cup", stroke="none")
    for i in range(3):
        yy = y - i * 6
        poly(r, style, [[44, yy - 14], [56, yy - 14], [54, yy], [46, yy]], "$cup", stroke_width=LINE_W[style] * 0.7)


DRAW = (("body", _body), ("drinks", _drinks))


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig('Service trolley', "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, draw in DRAW:
        part(r, J, pid)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} drinks trolley seen from its long side: a steel box with two pale panels, a push handle, four castors, and a coffee pot, a juice carton, cans and a stack of cups on its top. Room fixture: stands in the aisle."
    return r


if __name__ == "__main__":
    sys.exit(run('service_trolley', build))
