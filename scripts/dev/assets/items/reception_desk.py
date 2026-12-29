#!/usr/bin/env python3
"""Hotel reception desk in every style: a hotel lobby fixture for room sets (Manual/Agent/Guides/Making interiors; the kit:
scripts/dev/assets/items/_fixture.py). Real size 240 x 141 x 75 cm; a floor slot.

    python scripts/dev/assets/items/reception_desk.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="reception_desk", name="reception desk", group="objects", subgroup="household",
            tags=["reception desk", "reception", "front desk", "hotel", "lobby", "check in", "counter", "bell", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 141, "w": 240, "d": 75}, drawn="front", main="wood",
            tier=2, aliases=["front desk", "hotel reception", "check-in desk"])
SKELETON = {"body": (None, 0, "body"), "lamp": ("body", 2, None), "bell": ("body", 3, None), "book": ("body", 2, None)}
PROPS = {"rounded": {"W": 276, "H": 122, "T": 13, "o": 6, "B": 12, "D": 15},
         "simple": {"W": 276, "H": 122, "T": 11, "o": 6, "B": 12, "D": 15},
         "professional": {"W": 278, "H": 122, "T": 8, "o": 4, "B": 11, "D": 14}}
COLOURS = {
    "rounded": {"wood": "#b5653a", "top": "#fff3dc", "brass": "#ffd23f", "plinth": "#5a3626", "shade": "#5cc46a",
                "book": "#e8443a", "paper": "#fffaf0", "line": "#3f2013"},
    "simple": {"wood": "#ad6238", "top": "#f6efdf", "brass": "#f5c93a", "plinth": "#633d2b", "shade": "#4fa862",
               "book": "#d9483b", "paper": "#fffaf0", "line": "#54301f"},
    "professional": {"wood": "#8a5233", "top": "#eee8dc", "brass": "#d8b04a", "plinth": "#4f3324", "shade": "#3f8a57",
                     "book": "#b5443a", "paper": "#f8f4ea", "line": "#38241a"},
}


def _body(r, style, P):
    W, H, T, o, B, D = (P[k] for k in ("W", "H", "T", "o", "B", "D"))
    x0 = -W / 2
    plinth(r, style, x0, W, B, fill="$plinth")
    slab(r, style, x0, -H + T, W, H - T - B, "$wood", shade=False)
    n, g = 5, 10.0
    pw, py, ph = (W - (n + 1) * g) / n, -H + T + 21, H - T - B - 31
    for i in range(n):
        x = x0 + g + i * (pw + g)
        if style == "rounded":
            r.rrect(x, py, pw, ph, 8, "$wood.light", stroke="$wood.shade", stroke_width=2)
        elif style == "simple":
            r.rect(x, py, pw, ph, "$wood.light", stroke="none")
            r.poly([[x + pw, py + ph * 0.45], [x + pw, py + ph], [x + pw * 0.3, py + ph]], "$wood.shade", stroke="none")
        else:
            r.rect(x, py, pw, ph, "$wood", stroke="$wood.shade", stroke_width=1.6)
            r.rect(x + 3, py + 3, pw - 6, 4, "$wood.light", stroke="none")
            r.rect(x + pw - 6, py + 6, 4, ph - 9, "$wood.shade", stroke="none")
    r.rect(x0 + 1.5, -H + T + 6, W - 3, 8, "$brass", stroke="none")
    top_band(r, style, x0 - o, -H, W + 2 * o, D, "$top")
    slab(r, style, x0 - o, -H, W + 2 * o, T, "$top", shade=False)


def _lamp(r, style, P):
    """A banker's lamp: brass foot and stem, a long green shade."""
    y, cx = -P["H"] - P["D"] * 0.45, -92.0
    slab(r, style, cx - 13, y - 6, 26, 8, "$brass", shade=False)
    slab(r, style, cx - 4, y - 26, 8, 22, "$brass", shade=False)
    poly(r, style, [[cx - 27, y - 21], [cx - 20, y - 37], [cx + 20, y - 37], [cx + 27, y - 21]], "$shade", rad=5.0)
    if style != "rounded":
        r.poly([[cx + 8, y - 36], [cx + 19, y - 36], [cx + 25, y - 22], [cx + 14, y - 22]], "$shade.shade", stroke="none")


def _bell(r, style, P):
    """The brass call bell: a dome on a dark foot, its button on top."""
    y, cx = -P["H"] - P["D"] * 0.3, 12.0
    slab(r, style, cx - 4, y - 28, 8, 11, "$brass", shade=False)
    dome = [[cx - 17, y - 4], [cx - 14.5, y - 13], [cx - 8, y - 19.5], [cx, y - 21.5], [cx + 8, y - 19.5],
            [cx + 14.5, y - 13], [cx + 17, y - 4]]
    r.poly(dome, "$brass", smooth=style == "rounded")
    if style != "rounded":
        r.poly([[cx + 5, y - 19], [cx + 13, y - 13], [cx + 15.5, y - 5.5], [cx + 7, y - 5.5]], "$brass.shade", stroke="none")
    slab(r, style, cx - 20, y - 6, 40, 8, "$plinth", shade=False)


def _book(r, style, P):
    """The guest book: a closed red cover with its page edge towards the guest."""
    y, cx = -P["H"] - P["D"] * 0.2, 84.0
    poly(r, style, [[cx - 34, y - 8], [cx + 34, y - 8], [cx + 28, y - 18], [cx - 28, y - 18]], "$book", rad=2.0)
    slab(r, style, cx - 34, y - 9, 68, 10, "$book.shade", shade=False)
    r.rect(cx - 30, y - 7.6, 61, 7.4, "$paper", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Reception desk", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    y = -P["H"] - P["D"] * 0.3
    pins = {"body": [0.0, 0.0], "lamp": [-92.0, y], "bell": [12.0, y], "book": [84.0, y]}
    for pid, draw in (("body", _body), ("lamp", _lamp), ("bell", _bell), ("book", _book)):
        parent, z, std = SKELETON[pid]
        r.part(pid, pins[pid], parent=parent, std=std, z=z)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} hotel reception desk seen from the guest's side: a long panelled "
                             "wooden counter with a brass line and a cream stone top, a green banker's lamp, a brass "
                             "call bell and a red guest book on it. Room fixture: a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("reception_desk", build))
