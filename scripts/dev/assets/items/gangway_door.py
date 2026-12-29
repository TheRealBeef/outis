#!/usr/bin/env python3
"""gangway_door (the glazed sliding door at a train carriage's end) in every style: metal frame, a leaf with a tall pane,
handle and push button. States closed, open (the leaf slid aside, the next carriage's aisle seen). drawn front-on; 83 x 206 cm.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/gangway_door.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="gangway_door", name="gangway door", group="objects", subgroup="household",
            tags=["gangway door", "train door", "sliding door", "carriage door", "railway", "train", "door", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 206, "w": 83, "d": 10}, drawn="front", main="leaf",
            tier=2, aliases=["carriage end door", "connecting door", "train interior door"])
PROPS = {"rounded": {"W": 112, "H": 279, "f": 12, "head": 24, "m": 17},
         "simple": {"W": 112, "H": 279, "f": 10, "head": 22, "m": 15},
         "professional": {"W": 112, "H": 279, "f": 8, "head": 20, "m": 13}}
COLOURS = {
    "rounded": {"leaf": "#ffc93f", "frame": "#aab6c4", "glass": "#bfe6ff", "metal": "#dfe6ee", "go": "#4fd07a",
                "seat": "#3f8fe0", "wall": "#f3ecdd", "floor": "#8494a8", "line": "#33404f"},
    "simple": {"leaf": "#f2bd38", "frame": "#a5b0bd", "glass": "#b8dcf8", "metal": "#dbe1e8", "go": "#43bd6c",
               "seat": "#3a7fd0", "wall": "#efe8da", "floor": "#7d8ca0", "line": "#3a4756"},
    "professional": {"leaf": "#cfa648", "frame": "#98a2ad", "glass": "#bcd3e2", "metal": "#cfd5db", "go": "#5aa873",
                     "seat": "#33608f", "wall": "#e6e2d8", "floor": "#717d8b", "line": "#2d353e"},
}


def _beyond(r, style, x, y, w, h):
    """The next carriage through the opening: end wall, floor running back, a seat each side of the aisle."""
    rad = {"rounded": 8, "simple": 1, "professional": 3}[style]
    r.rect(x, y, w, h, "$wall", r=min(rad, 3), stroke="none")
    ex, ey, ew, eb = x + w * .32, y + h * .24, w * .36, y + h * .72
    poly(r, style, [[x, y], [x + w, y], [ex + ew, ey], [ex, ey]], "$metal", rad=1, stroke="none")
    poly(r, style, [[x, y + h], [ex, eb], [ex + ew, eb], [x + w, y + h]], "$floor", rad=1, stroke="none")
    poly(r, style, [[x, y], [ex, ey], [ex, eb], [x, y + h]], "$wall.shade", rad=1, stroke="none")
    poly(r, style, [[x + w, y], [ex + ew, ey], [ex + ew, eb], [x + w, y + h]], "$wall.shade", rad=1, stroke="none")
    r.rect(ex + ew * .2, ey + 12, ew * .6, eb - ey - 12, "$leaf", r=min(rad, 4))
    r.rect(ex + ew * .33, ey + 22, ew * .34, (eb - ey) * .45, "$glass", r=min(rad, 4))
    for s, k in ((1, .8), (-1, .8), (1, 1.15), (-1, 1.15)):
        sw, sh, yb = w * .27 * k, h * .33 * k, y + h * (.68 + .18 * k)
        sx = x + 1 if s < 0 else x + w - 1 - sw
        if k < 1:
            sx += w * .07 * (-s)
        r.rect(sx, yb - sh, sw, sh, "$seat", r=rad)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, f, head, m = (P[k] for k in ("W", "H", "f", "head", "m"))
    r = Rig("Gangway door", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W / 2, -H, W, H, "$frame", shade=False)
    x, y, w, h = -W / 2 + f, -H + head, W - 2 * f, H - head - 5
    r.rect(x, y, w, h, "$frame.shade", stroke="none")
    r.part("leaf", [0.0, 0.0], parent="body", z=1)
    slab(r, style, x, y, w, h, "$leaf", shade=style != "rounded")
    gy, gh = y + m, h * .6
    r.rect(x + m, gy, w - 2 * m, gh, "$glass", r={"rounded": 14, "simple": 4, "professional": 5}[style])
    if style == "rounded":
        r.rrect(x + m + 8, gy + 12, 8, gh * .3, 4, "#ffffff", opacity=0.6, stroke="none")
    else:
        gw = w - 2 * m
        r.poly([[x + m + gw * .5, gy + 3], [x + m + gw * .85, gy + 3], [x + m + gw * .4, gy + gh - 3],
                [x + m + gw * .05, gy + gh - 3]], "#ffffff", opacity=0.4, stroke="none")
    slab(r, style, x + m, y + h - 34, w - 2 * m, 22, "$metal", shade=False)
    slab(r, style, x + w - m / 2 - 4, y + h * .56 - 24, 8, 48, "$metal", shade=False)
    r.draw("open")
    _beyond(r, style, x, y, w, h)
    slab(r, style, x, y, 16, h, "$leaf", shade=False)
    slab(r, style, x + 4, y + h * .56 - 24, 8, 48, "$metal", shade=False)
    r.draw(None)
    r.part("button", [0.0, -H + head / 2], parent="body", z=2)
    slab(r, style, -24, -H + head / 2 - 6, 48, 12, "$line", shade=False, stroke="none")
    for i, c in ((-1, "$go"), (0, "$go"), (1, "$go")):
        r.circle(i * 13, -H + head / 2, 3.8, c, stroke="none")
    r.view("front", {})
    r.state("closed", {"leaf": 0})
    r.state("open", {"leaf": {"swap": "open"}})
    r.data["description"] = (f"{style.capitalize()} glazed sliding door at the end of a train carriage: a yellow leaf "
                             "with a tall window, a steel handle and kick plate in a grey frame with green lamps over "
                             "it; open, the next carriage's aisle and seats show. Room fixture: a wall item, walk-through.")
    return r


if __name__ == "__main__":
    sys.exit(run("gangway_door", build))
