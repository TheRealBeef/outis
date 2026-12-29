#!/usr/bin/env python3
"""Bus seat pair (two seats side by side on one frame, a yellow grab rail on top). States front (facing us) and
back (their backs to us). Real size 104 x 90 x 60 cm; floor item. In every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Used by the room set bus_interior.

    python scripts/dev/assets/items/bus_seats.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="bus_seats", name="bus seats", group="objects", subgroup="transport-ground",
            tags=["bus seats", "seat pair", "passenger seats", "bus", "coach", "seat", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 104, "w": 90, "d": 60}, drawn="front",
            main="seat", tier=2, aliases=["bus seat", "coach seats", "double seat"])
# W, H outer size; Y seat height (its front edge's top); C cushion front; D the cushion's top band; g gap of the two
PROPS = {"rounded": {"W": 148, "H": 172, "Y": 74, "C": 19, "D": 17, "g": 5, "leg": 9},
         "simple": {"W": 148, "H": 172, "Y": 74, "C": 17, "D": 16, "g": 5, "leg": 8},
         "professional": {"W": 148, "H": 172, "Y": 74, "C": 15, "D": 16, "g": 4, "leg": 6}}
COLOURS = {
    "rounded": {"seat": "#4f86e0", "trim": "#ff9d4d", "shell": "#8c98ad", "rail": "#ffd23f", "metal": "#76829a",
                "line": "#1f2f57"},
    "simple": {"seat": "#3f78d2", "trim": "#f08c3c", "shell": "#8590a5", "rail": "#f2c43c", "metal": "#6e7a90",
               "line": "#29457c"},
    "professional": {"seat": "#4a6a9c", "trim": "#c9824a", "shell": "#848c99", "rail": "#d9ae3e", "metal": "#6b7380",
                     "line": "#262d3b"},
}


def _back(r, style, x, w, y0, y1, fill):
    """One backrest: slightly narrower at the top."""
    k = w * 0.07
    if style == "professional":
        c = 7
        pts = [[x + k + c, y0], [x + w - k - c, y0], [x + w - k, y0 + c], [x + w, y1], [x, y1], [x + k, y0 + c]]
    else:
        pts = [[x + k, y0], [x + w - k, y0], [x + w, y1], [x, y1]]
    poly(r, style, pts, fill, rad=15.0)


def _bar(r, style, cx, cy, length, vertical, fill, t):
    """A grab bar centred on (cx, cy), t thick (simple: squared ends)."""
    w, h = (t, length) if vertical else (length, t)
    r.rrect(cx - w / 2, cy - h / 2, w, h, t * 0.14 if style == "simple" else t / 2, fill)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, Y, C, D, g, leg = (P[k] for k in ("W", "H", "Y", "C", "D", "g", "leg"))
    r = Rig("Bus seats", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    sw, top = (W - g) / 2, -H + 10
    t = {"rounded": 6.5, "simple": 5.5, "professional": 4.0}[style]
    r.part("body", [0.0, 0.0], std="body", z=1)
    for sx in (-W * 0.3, W * 0.3):
        r.rrect(sx - leg / 2, -Y + C, leg, Y - C, 1, "$metal")
        slab(r, style, sx - 13, -6, 26, 6, "$metal", shade=False)
    slab(r, style, -W / 2 + 6, -Y + C - 2, W - 12, 9, "$metal", shade=False)
    r.part("seats", [0.0, -Y], parent="body", z=2)
    link = (-W * 0.1, top + 20, W * 0.2, -Y - top - 22)  # the shell joining the two backs
    r.rrect(*link, 3, "$metal")
    for i in (0, 1):
        x = -W / 2 + i * (sw + g)
        _back(r, style, x, sw, top, -Y - D * 0.4, "$seat")
        poly(r, style, [[x + sw * 0.16, top + 14], [x + sw * 0.84, top + 14], [x + sw * 0.86, top + 27],
                        [x + sw * 0.14, top + 27]], "$trim", rad=5.0, stroke="none")
        if style != "rounded":
            r.poly([[x + sw * 0.8, top + 34], [x + sw * 0.9, top + 34], [x + sw * 0.95, -Y - D - 2],
                    [x + sw * 0.82, -Y - D - 2]], "$seat.shade", stroke="none")
        poly(r, style, [[x + 7, -Y - D], [x + sw - 7, -Y - D], [x + sw, -Y], [x, -Y]], "$seat.light", rad=5.0)
        slab(r, style, x, -Y, sw, C, "$seat", shade=style == "simple")
    r.draw("back")
    r.rrect(*link, 3, "$metal")
    slab(r, style, -W / 2 + 8, -Y - 4, W - 16, C + 2, "$metal", shade=False)
    for i in (0, 1):
        x = -W / 2 + i * (sw + g)
        _back(r, style, x, sw, top, -Y + C * 0.6, "$shell")
        poly(r, style, [[x + sw * 0.16, top + 11], [x + sw * 0.84, top + 11], [x + sw * 0.9, -Y - 16],
                        [x + sw * 0.1, -Y - 16]], "$seat", rad=8.0)
        poly(r, style, [[x + sw * 0.18, top + 19], [x + sw * 0.82, top + 19], [x + sw * 0.84, top + 31],
                        [x + sw * 0.16, top + 31]], "$trim", rad=4.0, stroke="none")
    r.draw(None)
    r.part("rail", [0.0, top], parent="body", z=3)
    for i in (0, 1):
        cx = -W / 2 + i * (sw + g) + sw / 2
        for s in (-1, 1):
            _bar(r, style, cx + s * sw * 0.24, top - 1, 12, True, "$rail", t)
        _bar(r, style, cx, -H + t / 2, sw * 0.6, False, "$rail", t)
    r.view("front", {})
    r.state("front", {"seats": 0})
    r.state("back", {"seats": {"swap": "back"}})
    r.data["description"] = (f"{style.capitalize()} pair of blue bus seats with orange headrest bands and yellow grab "
                             "handles on top, on one steel frame; state front faces us, back shows their backs. Room "
                             "fixture: a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("bus_seats", build))
