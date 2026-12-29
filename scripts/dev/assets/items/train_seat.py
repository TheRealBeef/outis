#!/usr/bin/env python3
"""train_seat (a double passenger seat facing the viewer) in every style: two padded backs with headrest covers, the
cushions, armrests, a metal pedestal. Drawn front-on. Real size 104 x 62 cm, 118 cm high.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/train_seat.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="train_seat", name="train seat", group="objects", subgroup="household",
            tags=["train seat", "passenger seat", "double seat", "carriage seat", "railway", "train", "seat", "travel",
                  "furniture", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 118, "w": 104, "d": 62}, drawn="front", main="fabric",
            tier=2, aliases=["carriage seat", "coach seat", "railway seat"])
# W width over the armrests, H height, a armrest width, S cushion front top, D cushion top depth, hr headrest height
PROPS = {"rounded": {"W": 142, "H": 160, "a": 13, "S": 56, "D": 18, "hr": 34},
         "simple": {"W": 141, "H": 160, "a": 10, "S": 56, "D": 18, "hr": 32},
         "professional": {"W": 141, "H": 160, "a": 8, "S": 57, "D": 17, "hr": 30}}
COLOURS = {
    "rounded": {"fabric": "#3f8fe0", "cover": "#fff3dc", "arm": "#5f6b7a", "metal": "#b8c2cc", "piping": "#ffd23f",
                "line": "#26364a"},
    "simple": {"fabric": "#3a7fd0", "cover": "#fdfaf2", "arm": "#5a6675", "metal": "#b8c0c8", "piping": "#f2c43c",
               "line": "#2c405c"},
    "professional": {"fabric": "#33608f", "cover": "#eceae3", "arm": "#59626d", "metal": "#b4bcc4",
                     "piping": "#cfa648", "line": "#25303c"},
}


def _back(r, style, x, w, P):
    """One seat's back: padded shell with wings at the head, a white cover, a stitched centre panel."""
    H, S, D, hr = P["H"], P["S"], P["D"], P["hr"]
    foot = -S - D + 5
    if style == "rounded":
        r.rrect(x, -H, w, H + foot, 15, "$fabric")
        r.rrect(x + 9, -H + hr + 12, w - 18, H + foot - hr - 22, 9, "$fabric.shade", stroke="none")
        r.rrect(x + 7, -H + 5, w - 14, hr, 10, "$cover")
        return
    k = 7
    pts = [[x + 3, -H + 5], [x + 8, -H], [x + w - 8, -H], [x + w - 3, -H + 5], [x + w, -H + hr + 6],
           [x + w - 4, -H + hr + 16], [x + w - 1, foot], [x + 1, foot], [x + 4, -H + hr + 16], [x, -H + hr + 6]]
    r.poly(pts, "$fabric")
    if style == "simple":
        r.poly([[x + w * .66, -H + hr + 9], [x + w - 6, -H + hr + 9], [x + w - 6, -H + hr + 18], [x + w - 3, foot - 2],
                [x + w * .34, foot - 2]], "$fabric.shade", stroke="none")
        r.rect(x + k, -H + 4, w - 2 * k, hr, "$cover", r=2)
        return
    px, py, pw, ph = x + 12, -H + hr + 14, w - 24, H + foot - hr - 22
    r.rect(px, py, pw, ph, "$fabric", r=3, stroke="$fabric.shade", stroke_width=1.4)
    for i in (1, 2):
        r.rect(px + 2, py + ph * i / 3, pw - 4, 2.2, "$fabric.shade", stroke="none")
    r.poly([[x + w - 8, -H + 8], [x + w - 4.5, -H + 8], [x + w - 2, -H + hr + 6], [x + w - 5.5, -H + hr + 16],
            [x + w - 3, foot - 1], [x + w - 9, foot - 1]], "$fabric.shade", stroke="none")
    r.rect(x + k + 1, -H + 3.5, w - 2 * k - 2, hr, "$cover", r=2)
    r.rect(x + k + 3, -H + hr - 2, w - 2 * k - 6, 2.2, "$cover.shade", stroke="none")


def _arm(r, style, x, P):
    """An armrest seen end-on: a post down to the seat frame with a pad on top."""
    a, S = P["a"], P["S"]
    top = -S - 34
    if style == "rounded":
        r.rrect(x + 2, top + 5, a - 4, S + 34 - 30, 3, "$metal")
        r.rrect(x - 1, top, a + 2, 15, 6, "$arm")
        return
    r.rect(x + 1.5, top + 5, a - 3, S + 34 - 31, "$metal")
    r.rect(x, top, a, 13, "$arm", r=1.4)
    if style == "professional":
        r.rect(x + 1.5, top + 1.5, a - 3, 2.2, "$arm.light", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, a, S, D = P["W"], P["a"], P["S"], P["D"]
    r = Rig("Train seat", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W * .36, -7, W * .72, 7, "$metal", shade=False)
    slab(r, style, -W * .27, -26, W * .54, 20, "$metal.shade", shade=False)
    sw = (W - 3 * a) / 2
    xs = (-W / 2 + a, a / 2)
    slab(r, style, -a / 2 - 8, -P["H"] + 13, a + 16, P["H"] - 50, "$arm", shade=False)
    for x in xs:
        _back(r, style, x, sw, P)
    slab(r, style, -W / 2 + 3, -32, W - 6, 9, "$arm", shade=False)
    for x in xs:
        poly(r, style, [[x, -S], [x + sw, -S], [x + sw - 5, -S - D], [x + 5, -S - D]], "$fabric.light", rad=5)
        slab(r, style, x, -S, sw, S - 30, "$fabric", shade=True)
        r.rect(x + 5, -S + 4, sw - 10, 4.5 if style != "professional" else 2.2, "$piping", stroke="none")
    for x in (-W / 2, -a / 2, W / 2 - a):
        _arm(r, style, x, P)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} double train seat facing the viewer: two blue padded backs with "
                             "white headrest covers, blue cushions with yellow piping, three grey armrests, a metal "
                             "pedestal. Room fixture: a floor item.")
    return r


if __name__ == "__main__":
    sys.exit(run("train_seat", build))
