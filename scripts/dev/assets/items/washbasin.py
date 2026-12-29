#!/usr/bin/env python3
"""Washbasin (a white basin on a two-door vanity unit, mixer tap, soap pump and toothbrush cup) in every style, from
the room fixture kit (_fixture.py; worked example kitchen_counter.py). Drawn front-on; below eye level, so the basin's
top shows. Real size 108 x 72 x 48 cm with the tap; items row room {place floor, clear_cm 60}.

    python scripts/dev/assets/items/washbasin.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, door, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="washbasin", name="washbasin", group="objects", subgroup="household",
            tags=["washbasin", "bathroom sink", "sink", "vanity", "basin", "bathroom", "tap", "fixture"], kind="object",
            template="object_rigid", size_cm={"h": 108, "w": 74, "d": 48}, drawn="front", main="cupboard", tier=2,
            aliases=["bathroom sink", "wash basin", "vanity unit"])

SKELETON = {"body": (None, 0, "body"), "basin": ("body", 1, None), "tap": ("basin", 2, None),
            "things": ("basin", 3, None)}

PROPS = {
    "rounded": {"W": 112, "H": 124, "T": 22, "o": 7, "B": 9, "D": 17, "g": 5, "tap": 30, "t": 9},
    "simple": {"W": 114, "H": 126, "T": 19, "o": 6, "B": 8, "D": 15, "g": 4, "tap": 30, "t": 8},
    "professional": {"W": 106, "H": 117, "T": 14, "o": 4.5, "B": 7, "D": 13, "g": 3, "tap": 28, "t": 5.5},
}

COLOURS = {
    "rounded": {"cupboard": "#4fadc6", "ceramic": "#ffffff", "water": "#bfe3ef", "metal": "#b8c2cc",
                "plinth": "#3f5f6a", "soap": "#f0a24a", "cup": "#f7d774", "brush": "#e0605a", "line": "#2c3a42"},
    "simple": {"cupboard": "#3f9dba", "ceramic": "#ffffff", "water": "#b5dceb", "metal": "#b0b9c2",
               "plinth": "#3d6470", "soap": "#f0983c", "cup": "#f5cf5e", "brush": "#d9534f", "line": "#3a4d57"},
    "professional": {"cupboard": "#6d929d", "ceramic": "#f7f8f8", "water": "#c4dbe3", "metal": "#c3cad1",
                     "plinth": "#45606a", "soap": "#d08f4a", "cup": "#dcc37a", "brush": "#b8544e",
                     "line": "#35424a"},
}


def joints(P):
    top = -P["H"]
    return {"body": (0.0, 0.0), "basin": (0.0, float(top)), "tap": (0.0, top - P["D"] * 0.85),
            "things": (P["W"] * 0.36, top - P["D"] * 0.5)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def _body(r, style, P):
    W, H, T, B, g = (P[k] for k in ("W", "H", "T", "B", "g"))
    x0 = -W / 2
    plinth(r, style, x0, W, B)
    slab(r, style, x0, -H + T, W, H - T - B, "$cupboard.shade", shade=False)
    dw = (W - 3 * g) / 2
    for i, hinge in enumerate(("left", "right")):
        door(r, style, x0 + g + i * (dw + g), -H + T + g, dw, H - T - B - 2 * g, "$cupboard", hinge=hinge)


def _basin(r, style, P):
    """The ceramic top: its receding surface with the bowl's opening, then the thick front apron."""
    W, H, T, o, D = (P[k] for k in ("W", "H", "T", "o", "D"))
    x0, w = -W / 2 - o, W + 2 * o
    top_band(r, style, x0, -H, w, D, "$ceramic")
    cy, rx, ry = -H - D * 0.46, W * 0.31, D * 0.32
    if style == "simple":
        poly(r, style, [[-rx, cy + ry], [rx, cy + ry], [rx * 0.86, cy - ry], [-rx * 0.86, cy - ry]], "$water")
    else:
        r.ellipse(0, cy, rx, ry, "$water")
        if style == "professional":
            r.ellipse(0, cy + ry * 0.3, rx * 0.7, ry * 0.45, "$water.light", stroke="none")
    if style == "rounded":
        r.rrect(x0, -H, w, T, T * 0.45, "$ceramic")
    else:
        slab(r, style, x0, -H, w, T, "$ceramic", shade=True)


def _tap(r, style, P):
    x, y = 0.0, -P["H"] - P["D"] * 0.85
    h, t = P["tap"], P["t"]
    if style == "rounded":
        r.capsule([x, y], [x, y - h + t / 2], t / 2, fill="$metal")
        r.capsule([x, y - h * 0.55], [x, y - h * 0.3], t * 0.72, fill="$metal")
        r.capsule([x - 9, y - h + t / 2], [x + 9, y - h + t / 2], t / 2, fill="$metal")
        return
    r.rect(x - t / 2, y - h, t, h, "$metal")
    r.rect(x - t * 0.85, y - h * 0.62, t * 1.7, h * 0.34, "$metal")
    r.rect(x - 11, y - h, 22, t * 0.8, "$metal")
    if style == "professional":
        r.rect(x - t / 2 + 1, y - h * 0.26, 2.6, h * 0.22, "$metal.light", stroke="none")


def _things(r, style, P):
    """Soap pump on the right, a cup with two toothbrushes on the left."""
    y = -P["H"] - P["D"] * 0.42
    x = P["W"] * 0.4
    slab(r, style, x - 6, y - 19, 12, 19, "$soap", shade=style == "simple")
    r.rrect(x - 8, y - 26, 13, 7.5, 2.5 if style == "rounded" else 0, "$metal")
    c = -x
    for dx, lean, fill in ((-2.5, -5, "$brush"), (2.5, 5, "$cupboard")):
        r.line([[c + dx, y - 8], [c + dx + lean, y - 29]], fill, 4.6, smooth=False)
    poly(r, style, [[c - 7, y - 15], [c + 7, y - 15], [c + 5.5, y], [c - 5.5, y]], "$cup", rad=2.0)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Washbasin", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, draw in (("body", _body), ("basin", _basin), ("tap", _tap), ("things", _things)):
        part(r, J, pid)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} washbasin seen front-on: a thick white ceramic basin on a blue-green "
                             "two-door unit, a steel mixer tap, a soap pump and a cup with two toothbrushes. Room "
                             "fixture: stands in a floor_back_* slot under a mirror.")
    return r


if __name__ == "__main__":
    sys.exit(run("washbasin", build))
