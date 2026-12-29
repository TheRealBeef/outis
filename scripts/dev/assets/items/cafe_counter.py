#!/usr/bin/env python3
"""Cafe counter in every style (room-set fixture, kit: _fixture.py): a slatted wooden bar with an espresso machine
(two group heads, a cup under each, cups warming on top) and a till. Front view, 160 x 146 x 65 cm, floor item.

    python scripts/dev/assets/items/cafe_counter.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="cafe_counter", name="cafe counter", group="objects", subgroup="household",
            tags=["cafe counter", "coffee bar", "counter", "espresso machine", "coffee machine", "till", "cafe",
                  "coffee shop", "barista", "fixture"], kind="object", template="object_rigid",
            size_cm={"h": 146, "w": 160, "d": 65}, drawn="front", main="wood", tier=2,
            aliases=["coffee bar", "espresso bar", "coffee shop counter"])
SKELETON = {"body": (None, 0, "body"), "machine": ("body", 2, None), "till": ("body", 2, None)}
PROPS = {"rounded": {"W": 200, "H": 118, "T": 12, "o": 5, "B": 9, "D": 18, "n": 7},
         "simple": {"W": 200, "H": 118, "T": 10, "o": 4, "B": 8, "D": 17, "n": 8},
         "professional": {"W": 202, "H": 119, "T": 7, "o": 3, "B": 8, "D": 16, "n": 11}}
COLOURS = {
    "rounded": {"wood": "#b8743c", "worktop": "#f3e3c8", "plinth": "#5a4636", "steel": "#c3ccd4", "dark": "#626a74",
                "accent": "#d8483c", "cup": "#fffaf0", "screen": "#8fd3f0", "coffee": "#6b3f22", "line": "#3a2c22"},
    "simple": {"wood": "#b06f3a", "worktop": "#efe0c6", "plinth": "#5b4433", "steel": "#bfc8d0", "dark": "#606872",
               "accent": "#cf4236", "cup": "#fbf6ec", "screen": "#86c8e6", "coffee": "#6b3f22", "line": "#4a3526"},
    "professional": {"wood": "#8f5f3b", "worktop": "#e3dccf", "plinth": "#5d4a3e", "steel": "#c6ced5",
                     "dark": "#59616a", "accent": "#a83a32", "cup": "#f7f4ee", "screen": "#86b4cb",
                     "coffee": "#5a3823", "line": "#35302b"},
}


def joints(P):
    y = -P["H"] - P["D"] * 0.4
    return {"body": (0.0, 0.0), "machine": (-P["W"] * 0.17, y), "till": (P["W"] * 0.32, y)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def _body(r, style, P):
    W, H, T, o, B, D, n = (P[k] for k in ("W", "H", "T", "o", "B", "D", "n"))
    x0, h = -W / 2, H - T - B
    plinth(r, style, x0, W, B)
    slab(r, style, x0, -H + T, W, h, "$wood", shade=False)
    pw, s = (W - 12) / n, 3.0 if style == "professional" else 5.6
    for i in range(1, n):
        x = x0 + 6 + i * pw
        r.rect(x - s / 2, -H + T + 9, s, h - 18, "$wood.shade", stroke="none")
    if style == "simple":
        r.poly([[x0 + W * 0.7, -B - 1.5], [x0 + W - 1.5, -H + T + h * 0.45], [x0 + W - 1.5, -B - 1.5]],
               "$wood.shade", stroke="none")
    top_band(r, style, x0 - o, -H, W + 2 * o, D, "$worktop")
    slab(r, style, x0 - o, -H, W + 2 * o, T, "$worktop", shade=style == "professional")


def _cup(r, style, cx, y, w, h, fill="$cup"):
    """A cup standing on y: a tapered bowl."""
    poly(r, style, [[cx - w / 2, y - h], [cx + w / 2, y - h], [cx + w * 0.34, y], [cx - w * 0.34, y]], fill, rad=2.5)


def _machine(r, style, J):
    cx, y = J["machine"]
    w, h = 92.0, 50.0
    x0, top = cx - w / 2, y - h
    for sx in (x0 + 7, x0 + w - 17):
        slab(r, style, sx, y - 6, 10, 6, "$dark", shade=False)
    slab(r, style, x0 + 6, top + 16, w - 12, h - 21, "$dark", shade=False)
    slab(r, style, x0, y - 12, w, 8, "$steel", shade=False)
    slab(r, style, x0, top, w, 20, "$accent", shade=style != "rounded", gloss=False)
    r.circle(cx, top + 10, 6.5, "$cup")
    for gx in (cx - 23, cx + 23):
        slab(r, style, gx - 9, top + 18, 18, 7, "$steel", shade=False)
        slab(r, style, gx - 8, top + 25, 16, 6, "$coffee", shade=False)
        _cup(r, style, gx, y - 12, 13, 9)
    for i, gx in enumerate((cx - 28, cx - 10, cx + 8, cx + 26)):
        _cup(r, style, gx, top, 15, 11)


def _till(r, style, J):
    cx, y = J["till"]
    slab(r, style, cx - 19, y - 9, 38, 9, "$dark", shade=False)
    slab(r, style, cx - 4, y - 16, 8, 8, "$dark", shade=False)
    slab(r, style, cx - 22, y - 42, 44, 28, "$dark", shade=False)
    r.rect(cx - 17, y - 37, 34, 18, "$screen", stroke="none")
    if style != "rounded":
        r.poly([[cx - 17, y - 37], [cx + 3, y - 37], [cx - 11, y - 19], [cx - 17, y - 19]], "$screen.light",
               stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Cafe counter", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    part(r, J, "body")
    _body(r, style, P)
    part(r, J, "machine")
    _machine(r, style, J)
    part(r, J, "till")
    _till(r, style, J)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} cafe counter seen front-on: a slatted wooden bar with a pale "
                             "worktop, a red two-group espresso machine with cups on top, and a till. Room fixture: "
                             "stands in a floor_back_* slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("cafe_counter", build))
