#!/usr/bin/env python3
"""Issue desk (a librarian's counter: panelled front with an open-book emblem and a returns slot, a computer screen
from behind, a pile of returned books and a desk bell on top) in every style, from the room fixture kit (_fixture.py).
Drawn front-on, from the visitors' side. Real size 180 x 142 x 75 cm (screen included, the counter 100 cm); floor item.

    python scripts/dev/assets/items/issue_desk.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="issue_desk", name="issue desk", group="objects", subgroup="household",
            tags=["issue desk", "library desk", "librarian's desk", "circulation desk", "counter", "library", "books",
                  "returns", "fixture"], kind="object", template="object_rigid",
            size_cm={"h": 142, "w": 180, "d": 75}, drawn="front", main="wood", tier=2,
            aliases=["librarian's desk", "circulation desk", "library counter"])
PROPS = {"rounded": {"W": 226, "H": 128, "T": 14, "D": 18, "B": 11, "o": 6, "scr": 42},
         "simple": {"W": 228, "H": 128, "T": 11, "D": 17, "B": 10, "o": 5, "scr": 42},
         "professional": {"W": 230, "H": 129, "T": 8, "D": 16, "B": 10, "o": 4, "scr": 42}}
COLOURS = {
    "rounded": {"wood": "#d29a55", "top": "#8a5530", "panel": "#2fa58a", "page": "#fff8e8", "screen": "#7d8894", "metal": "#e0b040", "red": "#e8443a", "blue": "#3d8bff", "plinth": "#5a4636", "line": "#3a2c22"},
    "simple": {"wood": "#c98a4b", "top": "#84512e", "panel": "#2e937c", "page": "#fbf6ea", "screen": "#7f8a96", "metal": "#d9aa3c", "red": "#d9483b", "blue": "#3f86e0", "plinth": "#6b5442", "line": "#5a3f28"},
    "professional": {"wood": "#a8784e", "top": "#6a452b", "panel": "#3a766a", "page": "#f1ecdf", "screen": "#77808a", "metal": "#b8954a", "red": "#a8433a", "blue": "#3c6a9e",
                     "plinth": "#5d4a3e", "line": "#33251a"},
}


def _emblem(r, style, cx, cy, s):
    """An open book: two pages meeting at the fold."""
    for sg, fill in ((-1, "$page"), (1, "$page.shade")):
        poly(r, style, [[cx, cy - s * 0.42], [cx + sg * s * 0.45, cy - s * 0.62], [cx + sg * s, cy - s * 0.5],
                        [cx + sg * s, cy + s * 0.45], [cx + sg * s * 0.45, cy + s * 0.36], [cx, cy + s * 0.58]],
             fill, rad=3.0)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, T, D, B, o, scr = (P[k] for k in ("W", "H", "T", "D", "B", "o", "scr"))
    r = Rig("Issue desk", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    plinth(r, style, x0, W, B)
    slab(r, style, x0, -H + T, W, H - T - B, "$wood", shade=style == "simple")
    y, h = -H + T + 13, H - T - B - 26
    side = W * 0.24
    mid = W - 2 * side - 40
    slab(r, style, -mid / 2, y, mid, h, "$panel", shade=style != "rounded", gloss=style == "professional")
    _emblem(r, style, 0, y + h / 2, h * 0.32)
    for sx in (x0 + 10, W / 2 - 10 - side):
        slab(r, style, sx, y, side, h, "$wood.shade" if style != "professional" else "$wood", shade=False)
    slab(r, style, W / 2 - 10 - side + 8, y + 12, side - 16, 13, "$plinth", shade=False)
    top_band(r, style, x0 - o, -H, W + 2 * o, D, "$top")
    ty = -H - D * 0.35
    sx = -W * 0.2
    slab(r, style, sx - 17, ty - 6, 34, 6, "$screen.shade", shade=False)
    slab(r, style, sx - 5, ty - 17, 10, 13, "$screen.shade", shade=False)
    slab(r, style, sx - 35, ty - 13 - scr, 70, scr, "$screen", shade=True, gloss=style == "professional")
    for i, (dx, bw, fill) in enumerate(((0, 44, "$red"), (3, 38, "$metal"), (-2, 41, "$blue"))):
        slab(r, style, W * 0.3 - bw / 2 + dx, ty - (i + 1) * 10, bw, 10, fill, shade=False)
    bx = W * 0.06
    poly(r, style, [[bx - 11, ty - 3], [bx - 9, ty - 11], [bx - 4, ty - 15], [bx + 4, ty - 15], [bx + 9, ty - 11],
                    [bx + 11, ty - 3]], "$metal", rad=4.0)
    slab(r, style, bx - 13, ty - 4, 26, 5, "$plinth", shade=False)
    slab(r, style, x0 - o, -H, W + 2 * o, T, "$top", shade=False)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} library issue desk seen from the visitors' side: a wooden counter "
                             "with a green panel carrying an open-book emblem and a returns slot, on top a computer "
                             "screen from behind, a brass bell and a pile of returned books. Room fixture: floor_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("issue_desk", build))
