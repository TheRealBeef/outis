#!/usr/bin/env python3
"""Station ticket office front (two serving windows over a counter, a sign with a ticket above), drawn front-on, in every
style. Real size 400 x 270 x 60 cm; floor item for a floor_back_* slot, people stand in front of it.

    python scripts/dev/assets/items/ticket_window.py [--save]
"""
from __future__ import annotations

import sys

from _station_kit import glare, start, ticket_icon
from _fixture import plinth, run, slab, top_band

META = dict(id="ticket_window", name="ticket window", subgroup="household", main="wood",
            tags=["ticket window", "ticket office", "ticket counter", "booking office", "station", "box office", "fixture"],
            size_cm={"h": 270, "w": 400, "d": 60}, aliases=["ticket office", "booking office", "box office"])
COLOURS = {
    "rounded": {"wood": "#3fb677", "panel": "#74c79a", "top": "#c98a4b", "glass": "#ffe9b0", "sign": "#fff6e0", "red": "#ef6a4c",
                "metal": "#b8c2cc", "dark": "#3f5a50", "blind": "#f3c25b", "line": "#223a31"},
    "simple": {"wood": "#3c9a6a", "panel": "#5cb487", "top": "#b97a40", "glass": "#ffe19a", "sign": "#fbf3df", "red": "#e2553d",
               "metal": "#b8c0c8", "dark": "#2f4f43", "blind": "#e9b448", "line": "#1f3a2f"},
    "professional": {"wood": "#39755a", "panel": "#4a8a6d", "top": "#94673f", "glass": "#f0dcaa", "sign": "#f1ead8",
                     "red": "#b9503c", "metal": "#b4bcc3", "dark": "#4a6156", "blind": "#c99f4c", "line": "#1c2b25"},
}


def build(style):
    r = start(META, style, COLOURS, "station ticket office seen front-on: a green wooden front with two warmly lit serving "
              "windows over a counter, a cream sign with a red ticket above. Room fixture: stands in a floor_back_* slot.")
    W, H, soft = 400.0, 270.0, style == "rounded"
    x0 = -W / 2
    post = {"rounded": 24, "simple": 20, "professional": 16}[style]
    plinth(r, style, x0 + 4, W - 8, 12, "$dark")
    slab(r, style, x0 + 6, -H + 12, W - 12, H - 22, "$wood", shade=False)
    n = 2 if soft else 4  # lower panels
    iw = W - 2 * post - 12
    pw = (iw - 10 * (n + 1)) / n
    for i in range(n):
        r.rrect(x0 + 6 + post + 10 + i * (pw + 10), -88, pw, 66, 8 if soft else 2, "$panel", stroke="$wood.shade",
                stroke_width=2.4 if style != "professional" else 1.6)
    ww, wh, wy = 146.0, 92.0, -204.0
    for cx in (-90.0, 90.0):
        x = cx - ww / 2
        slab(r, style, x - 8, wy - 8, ww + 16, wh + 16, "$top", shade=False)
        r.rect(x, wy, ww, wh, "$glass", r=8 if soft else 0)
        glare(r, x + ww * 0.42, wy + 26, ww * 0.55, wh - 30)
        b = 24.0  # blind
        r.rect(x + 2, wy + 2, ww - 4, b, "$blind", r=5 if soft else 0, stroke="none")
        if not soft:
            for k in ((1,) if style == "simple" else (1, 2)):
                m = 2 if style == "simple" else 3
                r.line([[x + 3, wy + 2 + b * k / m], [x + ww - 3, wy + 2 + b * k / m]], "$blind.shade", 5.4 if style == "simple" else 2.6)
        r.circle(cx - ww * 0.18, wy + 50, 11, "$metal")  # speaking grille
        r.rrect(cx - 27, wy + wh - 18, 54, 18, 6 if soft else 1, "$dark", stroke="none")  # money slot
    top_band(r, style, x0, -100, W, 17 if style == "professional" else 12, "$top")
    slab(r, style, x0, -100, W, 13, "$top", shade=False)
    for x in (x0 + 2, -x0 - post - 2):
        slab(r, style, x, -H + 8, post, 160, "$wood", shade=False)
        slab(r, style, x, -87, post, 77, "$wood", shade=False)
    slab(r, style, x0, -H, W, 16, "$top", shade=False)
    sw = 250.0
    slab(r, style, -sw / 2, -H + 9, sw, 42, "$sign", shade=False)
    ticket_icon(r, style, -78, -H + 30, 60, "$red", "$sign", 5.4 if style == "professional" else 10.4)
    t = {"rounded": 11, "simple": 9, "professional": 7}[style]
    r.rrect(-34, -H + 30 - t / 2, 80, t, t / 2 if soft else 1, "$dark", stroke="none")
    r.rrect(54, -H + 30 - t / 2, 44, t, t / 2 if soft else 1, "$dark", stroke="none")
    return r


if __name__ == "__main__":
    sys.exit(run("ticket_window", build))
