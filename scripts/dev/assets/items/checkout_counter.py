#!/usr/bin/env python3
"""Checkout counter (a shop counter with a cash register, a card reader and a jar of sweets) in every style, from the
room fixture kit (_fixture.py). Drawn front-on, the customer's side. Real size 170 x 135 x 65 cm (the register
included, the counter itself 95 cm); floor item.

    python scripts/dev/assets/items/checkout_counter.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, poly, run, slab, top_band  # noqa: E402
from shop_shelves import goods  # noqa: E402

META = dict(id="checkout_counter", name="checkout counter", group="objects", subgroup="household",
            tags=["checkout counter", "checkout", "cash register", "till", "counter", "shop", "store", "cashier",
                  "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 135, "w": 170, "d": 65}, drawn="front", main="wood",
            tier=2, aliases=["shop counter", "cash desk", "till counter"])
SKELETON = {"body": (None, 0, "body"), "till": ("body", 2, None), "jar": ("body", 2, None)}
PROPS = {"rounded": {"W": 204, "H": 114, "T": 12, "o": 4, "B": 10, "D": 15},
         "simple": {"W": 204, "H": 114, "T": 10, "o": 4, "B": 10, "D": 15},
         "professional": {"W": 206, "H": 115, "T": 7, "o": 3, "B": 9, "D": 14}}
CASE = {"rounded": {"wood": "#d29a55", "till": "#5b6472", "key": "#dfe5ea", "glass": "#d6eef8", "plinth": "#5a4636"},
        "simple": {"wood": "#c98a4b", "till": "#57606c", "key": "#d9dfe4", "glass": "#cfe8f3", "plinth": "#6b5442"},
        "professional": {"wood": "#a8784e", "till": "#626b77", "key": "#ccd3d9",
                         "glass": "#cbdfe8", "plinth": "#5d4a3e"}}


def _body(r, style, P):
    W, H, T, o, B, D = (P[k] for k in ("W", "H", "T", "o", "B", "D"))
    x0 = -W / 2
    plinth(r, style, x0, W, B)
    slab(r, style, x0, -H + T, W, H - T - B, "$wood", shade=style == "simple")
    n, g = 4, 8.0
    pw, py, ph = (W - (n + 1) * g) / n, -H + T + 20, H - T - B - 28
    for i in range(n):
        x = x0 + g + i * (pw + g)
        if style == "rounded":
            r.rrect(x, py, pw, ph, 7, "$wood.light", stroke="$wood.shade", stroke_width=2)
        elif style == "simple":
            r.rect(x, py, pw, ph, "$wood.light", stroke="none")
        else:
            r.rect(x, py, pw, ph, "$wood", stroke="$wood.shade", stroke_width=1.4)
            r.rect(x + 3, py + 3, pw - 6, 3, "$wood.light", stroke="none")
    r.rect(x0 + 1.5, -H + T + 4, W - 3, 9, "$green", stroke="none")
    top_band(r, style, x0 - o, -H, W + 2 * o, D, "$label")
    slab(r, style, x0 - o, -H, W + 2 * o, T, "$label", shade=False)


def _till(r, style, P):
    """The cash register from the customer's side: drawer base, sloped body, its display on a post."""
    y, cx = -P["H"] - P["D"] * 0.35, 44.0
    slab(r, style, cx - 34, y - 13, 68, 13, "$till", shade=False)
    poly(r, style, [[cx - 30, y - 13], [cx - 24, y - 32], [cx + 24, y - 32], [cx + 30, y - 13]], "$till.light", rad=3.0)
    for i in range(4):
        r.rect(cx - 19 + i * 10.2, y - 26.5, 7.4, 8, "$key", stroke="none")
    slab(r, style, cx - 4, y - 38, 8, 8, "$till", shade=False)
    slab(r, style, cx - 23, y - 53, 46, 17, "$till", shade=False)
    r.rect(cx - 18, y - 49, 36, 9, "$green.light", stroke="none")


def _jar(r, style, P):
    """A glass jar of sweets with a red lid."""
    y, cx = -P["H"] - P["D"] * 0.35, -52.0
    poly(r, style, [[cx - 14, y], [cx - 15, y - 25], [cx - 10, y - 31], [cx + 10, y - 31], [cx + 15, y - 25], [cx + 14, y]],
         "$glass", rad=5.0)
    dots = [(-8, 5), (0, 5), (8, 5), (-4.5, 12), (4, 12), (-8.5, 18), (8.5, 18), (0, 19)]
    for k, (dx, dy) in enumerate(dots):
        fill = ("$red", "$yellow", "$green")[k % 3]
        if style == "simple":
            r.rect(cx + dx - 3.4, y - dy - 3.4, 6.8, 6.8, fill, stroke="none")
        else:
            r.circle(cx + dx, y - dy, 3.9, fill, stroke="none")
    slab(r, style, cx - 12, y - 37, 24, 7, "$red", shade=False)


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Checkout counter", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours={**CASE[style], **goods(style, "blue", "orange")})
    r.asset(style=style, **META)
    y = -P["H"] - P["D"] * 0.35
    pins = {"body": [0.0, 0.0], "till": [44.0, y], "jar": [-52.0, y]}
    for pid, draw in (("body", _body), ("till", _till), ("jar", _jar)):
        parent, z, std = SKELETON[pid]
        r.part(pid, pins[pid], parent=parent, std=std, z=z)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} shop checkout seen from the customer's side: a panelled wooden "
                             "counter with a green stripe and a cream top, a grey cash register with a green display "
                             "and a glass jar of sweets on it. Room fixture: a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("checkout_counter", build))
