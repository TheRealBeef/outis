#!/usr/bin/env python3
"""double_bed (a made double bed seen from its foot end) in every style. Drawn front-on: the headboard, two pillows, the
duvet's top as a band seen from above and its front drop, the foot rail on two legs. Real size 160 x 200 cm,
headboard 115 cm; floor item, its head against the back wall.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/double_bed.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="double_bed", name="double bed", group="objects", subgroup="household",
            tags=["double bed", "bed", "bedroom", "duvet", "pillows", "headboard", "furniture", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 115, "w": 160, "d": 200}, drawn="front",
            main="duvet", tier=2, aliases=["bed from the foot", "queen bed", "king bed"])
# W width at the foot, H headboard height, F foot rail top, M duvet front edge, D duvet band, k its back inset
PROPS = {"rounded": {"W": 240, "H": 174, "F": 38, "M": 74, "D": 34, "k": 15, "L": 20, "P": 40},
         "simple": {"W": 240, "H": 174, "F": 36, "M": 74, "D": 34, "k": 15, "L": 14, "P": 38},
         "professional": {"W": 240, "H": 174, "F": 33, "M": 72, "D": 34, "k": 15, "L": 11, "P": 36}}
COLOURS = {
    "rounded": {"duvet": "#3d8bff", "wood": "#c98a4b", "linen": "#fff3dc", "line": "#3a2c22"},
    "simple": {"duvet": "#3d8bff", "wood": "#c98a4b", "linen": "#f6f1e7", "line": "#4a3a2c"},
    "professional": {"duvet": "#3a7bc0", "wood": "#9a6440", "linen": "#f3efe6", "line": "#3d2f24"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, F, M, D, k, L, Q = (P[n] for n in ("W", "H", "F", "M", "D", "k", "L", "P"))
    r = Rig("Double bed", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    hx, hw = x0 + k - 4, W - 2 * k + 8
    slab(r, style, hx, -H, hw, H - M + 6, "$wood", shade=False, gloss=False)
    if style == "professional":
        for i in range(2):
            pw = (hw - 30) / 2
            r.rect(hx + 10 + i * (pw + 10), -H + 10, pw, H - M - D, "$wood", stroke="$wood.shade", stroke_width=1.2)
        slab(r, style, hx - 3, -H, hw + 6, 7, "$wood", shade=False)
    elif style == "simple":
        r.poly([[hx + hw * 0.7, -H + 3], [hx + hw - 3, -H + 3], [hx + hw - 3, -M - D], [hx + hw * 0.55, -M - D]],
               "$wood.shade", stroke="none")
    # the sheet's strip, then the pillows leaning on the headboard
    poly(r, style, [[x0 + k - 2, -M - D + 8], [W / 2 - k + 2, -M - D + 8], [W / 2 - k, -M - D - 10],
                    [x0 + k, -M - D - 10]], "$linen.shade", rad=3.0)
    pw = W * 0.37
    for sx in (-1, 1):
        cx, top, bot = sx * W * 0.205, -M - D - Q + 8, -M - D + 8
        if style == "rounded":
            r.rrect(cx - pw / 2, top, pw, bot - top, 15, "$linen")
        else:
            c = 7
            poly(r, style, [[cx - pw / 2 + 4, top + c], [cx - pw / 2 + 4 + c, top], [cx + pw / 2 - 4 - c, top],
                            [cx + pw / 2 - 4, top + c], [cx + pw / 2, bot], [cx - pw / 2, bot]], "$linen")
            r.poly([[cx + pw * 0.12, bot - 2], [cx + pw / 2 - 5, top + 13], [cx + pw / 2 - 2, bot - 2]],
                   "$linen.shade", stroke="none")
    # the duvet: its top seen from above with the sheet turned back, then the drop at the foot
    back = [[x0, -M], [W / 2, -M], [W / 2 - k, -M - D], [x0 + k, -M - D]]
    poly(r, style, back, "$duvet.light", rad=6.0)
    q = 0.68
    fold = [[x0 + k * q, -M - D * q], [W / 2 - k * q, -M - D * q], [W / 2 - k, -M - D], [x0 + k, -M - D]]
    if style == "rounded":
        r.rrect(x0 + k * 0.75, -M - D - 2, W - 1.5 * k, 14, 6, "$linen")
    else:
        poly(r, style, fold, "$linen", rad=3.0)
    slab(r, style, x0, -M - 2, W, M - F + 12, "$duvet", shade=style != "professional")
    if style == "professional":
        for fx in (-0.3, -0.08, 0.17, 0.36):
            r.poly([[W * fx, -M + 8], [W * fx + 5, -F], [W * fx - 5, -F]], "$duvet.shade", stroke="none")
    # the foot rail and its legs
    for lx in (x0 + 4, W / 2 - 4 - L):
        slab(r, style, lx, -F + 6, L, F - 6, "$wood", shade=False)
    slab(r, style, x0 - 2, -F, W + 4, F * 0.58, "$wood", shade=style != "rounded")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} double bed seen from its foot end: a wooden headboard, two cream "
                             "pillows, a blue duvet with the sheet turned back, a wooden foot rail on two legs. Room "
                             "furniture: floor_back_* slots, its head against the back wall.")
    return r


if __name__ == "__main__":
    sys.exit(run("double_bed", build))
