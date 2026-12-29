#!/usr/bin/env python3
"""Produce stand (two tiers of wooden crates with apples, oranges, greens and lemons under a striped canopy) in every
style, from the room fixture kit (_fixture.py). Drawn front-on. Real size 150 x 165 x 80 cm; floor item.

    python scripts/dev/assets/items/produce_stand.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402
from shop_shelves import goods  # noqa: E402

META = dict(id="produce_stand", name="produce stand", group="objects", subgroup="household",
            tags=["produce stand", "fruit stand", "vegetables", "fruit", "crates", "greengrocer", "market stall", "shop",
                  "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 165, "w": 150, "d": 80}, drawn="front", main="wood",
            tier=2, aliases=["fruit stand", "fruit stall", "vegetable stand"])
PROPS = {"rounded": {"W": 182, "H": 200, "post": 8, "can": 34, "R": 8.6},
         "simple": {"W": 182, "H": 200, "post": 7, "can": 34, "R": 8.6},
         "professional": {"W": 182, "H": 200, "post": 6, "can": 32, "R": 8.2}}
CASE = {"rounded": {"wood": "#d29a55"}, "simple": {"wood": "#c98a4b"}, "professional": {"wood": "#a8784e"}}


def _fruit(r, style, kind, cx, cy, R, fill):
    if kind == "greens":
        pts = [[cx - R, cy + R], [cx - R * 1.3, cy - R * 0.2], [cx - R * 0.6, cy - R * 0.5], [cx, cy - R * 1.4],
               [cx + R * 0.6, cy - R * 0.5], [cx + R * 1.3, cy - R * 0.2], [cx + R, cy + R]]
        poly(r, style, pts, fill, rad=3.0, stroke_width=1.8)
        poly(r, style, [[cx - 3, cy + R * 0.8], [cx, cy - R * 0.8], [cx + 3, cy + R * 0.8]], f"{fill}.light", rad=1.0, stroke="none")
    elif style == "simple":
        a = R * 0.42
        r.poly([[cx - a, cy - R], [cx + a, cy - R], [cx + R, cy - a], [cx + R, cy + a], [cx + a, cy + R],
                [cx - a, cy + R], [cx - R, cy + a], [cx - R, cy - a]], fill, stroke_width=1.8)
    else:
        r.circle(cx, cy, R, fill, stroke_width=1.8)
        if style == "professional":
            r.circle(cx - R * 0.3, cy - R * 0.35, R * 0.28, f"{fill}.light", stroke="none")


def _crate(r, style, x, y, w, h, kind, fill, R):
    """A crate with its bottom on y: two heaped rows of fruit behind a slatted front."""
    n = int((w - 6) / (2 * R + 0.6))
    step = (w - 6) / n
    for i in range(n - 1):
        _fruit(r, style, kind, x + 3 + step * (i + 1), y - h - R * 1.25, R, fill)
    for i in range(n):
        _fruit(r, style, kind, x + 3 + step * (i + 0.5), y - h - R * 0.1, R, fill)
    slab(r, style, x, y - h, w, h, "$wood", shade=False)
    r.rect(x + 3, y - 9, w - 6, 6, "$wood.shade", stroke="none")
    r.rrect(x + w / 2 - 10, y - h * 0.86, 20, h * 0.42, {"rounded": 3, "simple": 1, "professional": 1}[style], "$label", stroke="$line", stroke_width=1.4)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, post, can, R = (P[k] for k in ("W", "H", "post", "can", "R"))
    r = Rig("Produce stand", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours={**CASE[style], **goods(style, "blue")})
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    for x in (x0 + 8, -x0 - 8 - post):
        slab(r, style, x, -H + can - 6, post, H - can + 6, "$wood.shade", shade=False)
    slab(r, style, x0 + 8, -30, W - 16, 20, "$wood.shade", shade=False)
    half = (W - 6) / 2
    for i, (kind, fill) in enumerate((("greens", "$green"), ("round", "$yellow"))):  # the back tier
        _crate(r, style, x0 + 8 + i * (half - 5), -84, half - 5, 26, kind, fill, R)
    slab(r, style, x0 + 4, -84, W - 8, 30, "$wood.shade", shade=False)
    for i, (kind, fill) in enumerate((("round", "$red"), ("round", "$orange"))):  # the front tier
        _crate(r, style, x0 + i * (half + 6), -28, half, 28, kind, fill, R)
    # the striped canopy
    n, e = 7, W / 2 + 4
    sw, m = 2 * e / n, -H + can - 9
    edge = [[e - i * sw - f * sw, m + d] for i in range(n) for f, d in ((0, 0), (0.12, 6), (0.5, 9), (0.88, 6))]
    if style == "simple":
        edge = [[e - i * sw - f * sw, m + d] for i in range(n) for f, d in ((0, 0), (0.5, 9))]
    poly(r, style, [[-e * 0.88, -H], [e * 0.88, -H]] + edge + [[-e, m]], "$green", rad=2.0)
    for i in range(1, n, 2):
        a, b = -e + i * sw, -e + (i + 1) * sw
        drop = [[b, m], [(a + b) / 2, m + 9], [a, m]] if style == "simple" else \
            [[b, m], [b - sw * 0.12, m + 6], [(a + b) / 2, m + 9], [a + sw * 0.12, m + 6], [a, m]]
        poly(r, style, [[a * 0.88, -H + 1.5], [b * 0.88, -H + 1.5]] + drop, "$label", rad=2.0, stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} produce stand seen front-on: two tiers of wooden crates heaped with "
                             "greens, lemons, red apples and oranges, white price cards, a green and white striped "
                             "canopy on two posts. Room fixture: a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("produce_stand", build))
