#!/usr/bin/env python3
"""Hospital bedside cabinet in every style (room fixture, kit: _fixture.py): a white locker on castors with a blue-green
drawer and door, a water jug and a glass and a vase of flowers on top.

- ``SKELETON``: body (castors, carcass, drawer, door, top) + jug (jug and glass) + flowers.

Real size 48 x 118 x 45 cm (flowers included); stands beside a hospital bed.

    python scripts/dev/assets/items/bedside_cabinet.py              # check sheets
    python scripts/dev/assets/items/bedside_cabinet.py --save       # write the packs whose self-check is clear
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, door, drawer, poly, run, slab, top_band  # noqa: E402

META = dict(id="bedside_cabinet", name="bedside cabinet", group="objects", subgroup="medical",
            tags=["bedside cabinet", "bedside locker", "hospital", "ward", "flowers", "water jug", "cabinet", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 118, "w": 50, "d": 45}, drawn="front",
            main="front", tier=2, aliases=["bedside locker", "hospital locker", "ward locker"])

SKELETON = {"body": (None, 0, "body"), "jug": ("body", 1, None), "flowers": ("body", 2, None)}

PROPS = {
    "rounded": {"W": 82, "H": 134, "T": 11, "o": 4, "D": 13, "g": 6, "R": 7, "dr": 32},
    "simple": {"W": 80, "H": 126, "T": 9, "o": 3, "D": 12, "g": 5, "R": 6.5, "dr": 31},
    "professional": {"W": 84, "H": 137, "T": 7, "o": 2.5, "D": 11, "g": 4, "R": 6, "dr": 30},
}

COLOURS = {
    "rounded": {"front": "#5cc4c0", "body": "#f7fafc", "metal": "#b8c2cc", "wheel": "#5a6470", "water": "#a9dcf7",
                "glass": "#e6f5fd", "vase": "#ffc24a", "bloom": "#ff7f9f", "leaf": "#5cc46a",
                "line": "#2c3a42"},
    "simple": {"front": "#45b3b0", "body": "#f3f6f8", "metal": "#a9b3bd", "wheel": "#5f6a76", "water": "#9ccff2",
               "glass": "#e3f1fa", "vase": "#f7bb45", "bloom": "#f26d8d", "leaf": "#5cc46a",
               "line": "#3a4d57"},
    "professional": {"front": "#6fa3a6", "body": "#eef1f2", "metal": "#bcc4cc", "wheel": "#565e68", "water": "#a9cbe0",
                     "glass": "#dfeaf0", "vase": "#d9ac5c", "bloom": "#cf7088", "leaf": "#4e9a58",
                     "line": "#35424a"},
}


def joints(P):
    y = -P["H"] - P["D"] * 0.4
    return {"body": (0.0, 0.0), "jug": (-P["W"] * 0.24, y), "flowers": (P["W"] * 0.24, y)}


def _body(r, style, P):
    W, H, T, o, D, g, R, dr = (P[k] for k in ("W", "H", "T", "o", "D", "g", "R", "dr"))
    x0, b = -W / 2, 2 * R + 1
    for s in (-1, 1):
        r.circle(s * (W / 2 - R - 4), -R, R, "$wheel")
    slab(r, style, x0, -H + T, W, H - T - b, "$body", shade=False)
    y = -H + T + g
    dy, dh = y + dr + g, -b - g - (y + dr + g)
    if style == "professional":  # plain pulls: the kit's handle highlight is too thin at this size
        slab(r, style, x0 + g, y, W - 2 * g, dr, "$front", shade=False)
        slab(r, style, x0 + g, dy, W - 2 * g, dh, "$front")
        r.rrect(-13, y + dr / 2 - 2, 26, 4, 2, "$metal")
        r.rrect(W / 2 - g - 13, dy + 12, 4, 24, 2, "$metal")
    else:
        drawer(r, style, x0 + g, y, W - 2 * g, dr, "$front")
        door(r, style, x0 + g, dy, W - 2 * g, dh, "$front")
    top_band(r, style, x0 - o, -H, W + 2 * o, D, "$body")
    slab(r, style, x0 - o, -H, W + 2 * o, T, "$body", shade=style != "rounded")


def _jug(r, style, P):
    x, y = -P["W"] * 0.27, -P["H"] - P["D"] * 0.35
    t = {"rounded": 5, "simple": 4.5, "professional": 3.4}[style]
    r.line([[x - 9, y - 27], [x - 17, y - 25], [x - 17, y - 11], [x - 8, y - 8]], "$metal", t, smooth=style != "simple")
    poly(r, style, [[x - 10, y - 33], [x + 13, y - 34], [x + 9, y - 27], [x + 11, y], [x - 11, y]], "$glass", rad=3.0)
    poly(r, style, [[x - 8.5, y - 19], [x + 7.5, y - 19], [x + 8.5, y - 2.5], [x - 8.5, y - 2.5]], "$water", rad=2.0, stroke="none")
    g = x + 21
    poly(r, style, [[g - 6, y - 15], [g + 6, y - 15], [g + 5, y + 2], [g - 5, y + 2]], "$water", rad=2.0)


def _flowers(r, style, P):
    x, y = P["W"] * 0.27, -P["H"] - P["D"] * 0.35
    heads = ((-14, -44, "$bloom"), (13, -46, "$bloom"), (0, -56, "$bloom"))
    poly(r, style, [[x - 7, y - 16], [x - 18, y - 28], [x - 14, y - 44], [x, y - 54], [x + 13, y - 46], [x + 18, y - 28], [x + 7, y - 16]],
         "$leaf", rad=4.0)
    for dx, dy, c in heads:
        cx, cy = x + dx, y + dy
        if style == "simple":
            r.poly([[cx - 9, cy - 4], [cx - 4, cy - 9], [cx + 4, cy - 9], [cx + 9, cy - 4], [cx + 9, cy + 4], [cx + 4, cy + 9],
                    [cx - 4, cy + 9], [cx - 9, cy + 4]], c)
        else:
            r.circle(cx, cy, 9.5 if style == "rounded" else 8.5, c)
        r.circle(cx, cy, 3.6, "$vase", stroke="none")
    poly(r, style, [[x - 8, y - 23], [x + 8, y - 23], [x + 10, y - 9], [x + 7, y + 1], [x - 7, y + 1], [x - 10, y - 9]], "$vase",
         rad=3.0)


DRAW = (("body", _body), ("jug", _jug), ("flowers", _flowers))


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bedside cabinet", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, draw in DRAW:
        part(r, J, pid)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} hospital bedside cabinet seen front-on: a white locker on castors with a blue-green drawer and door, on its top a water jug, a glass and a vase of flowers. Room fixture: stands in a floor slot beside a bed."
    return r


if __name__ == "__main__":
    sys.exit(run("bedside_cabinet", build))
