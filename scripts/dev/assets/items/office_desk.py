#!/usr/bin/env python3
"""Office desk with a computer on it, front-on, in every style (room fixture kit: _fixture.py).

    python scripts/dev/assets/items/office_desk.py              # check sheets
    python scripts/dev/assets/items/office_desk.py --save       # write the packs whose self-check is clear

Real size 140 x 75 x 70 cm, 122 cm up to the top of the screen. Floor item: middle row, a chair in front of it.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, drawer, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="office_desk", name="office desk", group="objects", subgroup="household",
            tags=["office desk", "desk", "workstation", "computer desk", "office", "screen", "drawers", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 122, "w": 142, "d": 70}, drawn="front",
            main="wood", tier=2, aliases=["desk", "computer desk", "work desk"])
ABOUT = ("office desk seen front-on: a wooden top on a drawer unit and a side panel, with a computer screen, a "
         "keyboard, a mug and a stack of paper. Room fixture: stands on the floor, a chair in front of it.")

# W top width, H top height, T top thickness, D top band, U drawer unit width, L side panel width, S screen (w, h)
PROPS = {
    "rounded": {"W": 184, "H": 98, "T": 13, "D": 17, "U": 58, "L": 15, "S": (74, 48)},
    "simple": {"W": 184, "H": 98, "T": 10, "D": 16, "U": 56, "L": 11, "S": (76, 48)},
    "professional": {"W": 188, "H": 100, "T": 6, "D": 15, "U": 54, "L": 7, "S": (80, 49)},
}
KEYS_X = -40  # left end of the keyboard
COLOURS = {
    "rounded": {"wood": "#d9a066", "unit": "#f3ead9", "metal": "#8f9aa6", "case": "#566270",
                "screen": "#bfe4ff", "ink": "#3f7fd0", "accent": "#f2a03d", "mug": "#e0544a",
                "paper": "#ffffff", "line": "#3a2c22"},
    "simple": {"wood": "#d39a5c", "unit": "#eee9df", "metal": "#8f9aa6", "case": "#566270",
               "screen": "#b9dcf7", "ink": "#3b7ac6", "accent": "#e9973a", "mug": "#d64f45",
               "paper": "#fbfaf6", "line": "#5a4a3c"},
    "professional": {"wood": "#b58657", "unit": "#e4e5e4", "metal": "#aeb7c0", "case": "#555c66",
                     "screen": "#d4e6f3", "ink": "#3a6ea8", "accent": "#d58a3c", "mug": "#a8483f",
                     "paper": "#f7f6f2", "line": "#3d3a36"},
}


def _screen(r, style, P, cx, foot):
    sw, sh = P["S"]
    top = foot - 13 - sh
    r.rect(cx - 5, foot - 16, 10, 14, "$case", r=2 if style == "rounded" else 0)
    slab(r, style, cx - 17, foot - 5, 34, 5, "$case", shade=False)
    slab(r, style, cx - sw / 2, top, sw, sh, "$case", shade=False)
    b = {"rounded": 5.0, "simple": 4.0, "professional": 2.6}[style]
    x, y, w, h = cx - sw / 2 + b, top + b, sw - 2 * b, sh - 2 * b - (2 if style == "professional" else 0)
    r.rect(x, y, w, h, "$screen", r=4 if style == "rounded" else 0, stroke="none")
    if style == "professional":
        r.rect(x, y, w, 5, "$ink", stroke="none")
        for i in range(5):
            r.rect(x + 5, y + 10 + i * 6, (30, 24, 28, 18, 26)[i], 2.5, "$metal", stroke="none")
        for i, k in enumerate((9, 15, 12, 21)):
            r.rect(x + 42 + i * 7.5, y + h - 5 - k, 5, k, "$accent" if i == 3 else "$ink", stroke="none")
    else:
        for i, k in enumerate((10, 17, 24)):
            r.rect(x + w - 34 + i * 10, y + h - 6 - k, 7, k, "$accent" if i == 2 else "$ink",
                   r=2 if style == "rounded" else 0, stroke="none")
        for i in range(3):
            r.rect(x + 6, y + 8 + i * 8, (20, 15, 18)[i], 5, "$ink", r=2 if style == "rounded" else 0, stroke="none")


def _body(r, style, P):
    W, H, T, D, U, L = (P[k] for k in ("W", "H", "T", "D", "U", "L"))
    x0 = -W / 2
    ux = W / 2 - U - 5
    slab(r, style, x0 + 5 + L, -H + T, W - U - L - 10, 34, "$wood.shade", shade=False)  # modesty panel
    slab(r, style, x0 + 5, -H + T, L, H - T, "$wood", shade=False)
    plinth(r, style, ux, U, 6, "$case")
    slab(r, style, ux, -H + T, U, H - T - 6, "$unit.shade", shade=False)
    n = 3
    g = 3.0
    dh = (H - T - 6 - (n + 1) * g) / n
    for i in range(n):
        y = -H + T + g + i * (dh + g)
        if style == "professional":  # the kit's handle highlight is under this wide item's detail limit
            slab(r, style, ux + g, y, U - 2 * g, dh, "$unit")
            r.rrect(ux + U / 2 - 8, y + dh / 2 - 2, 16, 4, 2, "$metal")
        else:
            drawer(r, style, ux + g, y, U - 2 * g, dh, "$unit")
    top_band(r, style, x0, -H, W, D, "$wood", back_inset=5.0 if style == "rounded" else None)
    back = -H - D * 0.62
    _screen(r, style, P, -12, back)
    kx = KEYS_X
    poly(r, style, [[kx, -H - 2], [kx + 52, -H - 2], [kx + 49, -H - 8.5], [kx + 3, -H - 8.5]], "$unit", rad=1.5)
    if style == "professional":  # paper stack
        for i in range(4):
            r.rect(48 + (i % 2) * 1.5, -H - 7 - i * 3.2, 30, 3.6, "$paper", stroke_width=1.2)
    else:
        slab(r, style, 48, -H - 9, 32, 6, "$paper", shade=False, stroke="none")
        slab(r, style, 50, -H - 15, 30, 6, "$paper", shade=False)
    mx, my = -72, -H - 6
    r.ring(mx - 8, my - 8, 5.5, 2.8, "$mug", stroke_width=1.4)
    slab(r, style, mx - 7, my - 16, 14, 16, "$mug", shade=False)
    slab(r, style, x0, -H, W, T, "$wood", shade=style == "professional")


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig(META["name"].capitalize(), "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    _body(r, style, P)
    r.part("keys", [KEYS_X + 26, -P["H"] - 5], parent="body", z=1)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} " + ABOUT
    return r


if __name__ == "__main__":
    sys.exit(run(META["id"], build))
