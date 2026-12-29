#!/usr/bin/env python3
"""luggage_rack (a folding rack with a suitcase lying on it) in every style. Drawn front-on: crossed wooden legs, webbing
straps, a closed leather case with corners, belts and a handle. Real size 74 x 50 cm, 72 cm high with the case.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/luggage_rack.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="luggage_rack", name="luggage rack", group="objects", subgroup="household",
            tags=["luggage rack", "suitcase stand", "suitcase", "luggage", "hotel room", "travel", "folding stand",
                  "furniture", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 72, "w": 74, "d": 50}, drawn="front", main="case",
            tier=2, aliases=["suitcase rack", "luggage stand", "baggage rack"])
# W case width, R rack top height, C case height, t leg thickness
PROPS = {"rounded": {"W": 132, "R": 70, "C": 48, "t": 11}, "simple": {"W": 132, "R": 70, "C": 48, "t": 9},
         "professional": {"W": 134, "R": 72, "C": 47, "t": 7}}
COLOURS = {
    "rounded": {"case": "#2fae9b", "belt": "#8a5530", "wood": "#c98a4b", "strap": "#5a4636", "metal": "#ffd23f",
                "tag": "#fff3dc", "line": "#3a2c22"},
    "simple": {"case": "#2a9f8e", "belt": "#80502f", "wood": "#c98a4b", "strap": "#6b5442", "metal": "#f2c43c",
               "tag": "#f6f1e7", "line": "#3f3a30"},
    "professional": {"case": "#39786f", "belt": "#6e452b", "wood": "#9a6440", "strap": "#4d3b2f", "metal": "#d6b05a",
                     "tag": "#f3efe6", "line": "#33291f"},
}


def _leg(r, style, a, b, t, fill):
    if style == "rounded":
        r.capsule([a[0], a[1] - t / 2], [b[0], b[1]], t / 2, fill=fill)
        return
    k = t * 0.7
    r.poly([[a[0] - k, a[1]], [a[0] + k, a[1]], [b[0] + k, b[1]], [b[0] - k, b[1]]], fill)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, R, C, t = (P[k] for k in ("W", "R", "C", "t"))
    r = Rig("Luggage rack", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    fx = W * 0.37
    _leg(r, style, (fx, 0), (-fx, -R + 6), t, "$wood.shade")
    _leg(r, style, (-fx, 0), (fx, -R + 6), t, "$wood")
    r.circle(0, -R / 2 + 1, t * 0.36, "$metal", stroke="none")
    slab(r, style, -W / 2 + 4, -R, W - 8, t, "$wood", shade=False)
    for s in (-1, 0, 1):
        r.rect(s * W * 0.3 - 6, -R, 12, t, "$strap", stroke="none")
    r.part("suitcase", [0.0, -R], parent="body", z=1)
    x, y = -W / 2, -R - C
    hy = y - 14                                       # the carrying handle on the case's upper long side
    if style == "simple":
        r.poly([[-19, y + 2], [-15, hy], [15, hy], [19, y + 2], [12, y + 2], [10, hy + 5], [-10, hy + 5], [-12, y + 2]], "$belt")
    else:
        k = 6.0 if style == "rounded" else 4.0
        r.path(f"M -20 {y + 2} C -20 {hy - 2} -14 {hy} -10 {hy} L 10 {hy} C 14 {hy} 20 {hy - 2} 20 {y + 2} L {20 - k} "
               f"{y + 2} C {20 - k} {hy + k} 12 {hy + k} 8 {hy + k} L -8 {hy + k} C -12 {hy + k} {k - 20} {hy + k} "
               f"{k - 20} {y + 2} Z", "$belt")
    slab(r, style, x, y, W, C, "$case", shade=style != "professional", gloss=style == "professional")
    r.rect(x + 3, y + C * 0.42, W - 6, 4, "$case.shade", stroke="none")
    for s in (-1, 1):
        bx = s * W * 0.27
        r.rect(bx - 6, y, 12, C, "$belt", r=2 if style == "rounded" else 0)
        r.rect(bx - 5, y + C * 0.34, 10, 9, "$metal", r=2 if style == "rounded" else 0, stroke="none")
    poly(r, style, [[-9, y + C * 0.56], [13, y + C * 0.56], [13, y + C * 0.84], [-9, y + C * 0.84]], "$tag", rad=2.0)
    r.rect(-5, y + C * 0.67, 14, 4, "$belt", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} hotel luggage rack seen front-on: crossed wooden legs and dark straps, "
                             "on it a closed green suitcase lying flat with two brown belts, brass buckles, a handle "
                             "and a paper label. Room furniture: middle row, near the bed or the door.")
    return r


if __name__ == "__main__":
    sys.exit(run("luggage_rack", build))
