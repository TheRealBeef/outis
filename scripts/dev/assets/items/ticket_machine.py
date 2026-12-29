#!/usr/bin/env python3
"""Ticket machine (a tall cabinet with a lit header, a touch screen, keys, a coin slot and a ticket tray), drawn front-on,
in every style. Real size 95 x 185 x 60 cm; floor item, people stand in front of it.

    python scripts/dev/assets/items/ticket_machine.py [--save]
"""
from __future__ import annotations

import sys

from _station_kit import start, ticket_icon
from _fixture import plinth, run, slab

META = dict(id="ticket_machine", name="ticket machine", subgroup="household", main="case",
            tags=["ticket machine", "ticket vending machine", "fare machine", "station", "metro", "parking", "fixture"],
            size_cm={"h": 185, "w": 95, "d": 60}, aliases=["ticket vending machine", "fare machine"])
COLOURS = {
    "rounded": {"case": "#ef5f56", "head": "#ffd35a", "screen": "#8fd6f5", "metal": "#c3ccd5", "dark": "#5f6b79", "white": "#ffffff",
                "green": "#4fbf7b", "line": "#4a2020"},
    "simple": {"case": "#e04a40", "head": "#ffc83d", "screen": "#7ccbef", "metal": "#b8c0c8", "dark": "#586472", "white": "#f8fafb",
               "green": "#3fae6a", "line": "#4a1f1c"},
    "professional": {"case": "#b8443b", "head": "#e2b34a", "screen": "#8dbdd6", "metal": "#b4bcc3", "dark": "#535d68",
                     "white": "#f1f3f4", "green": "#4a9368", "line": "#301a18"},
}


def build(style):
    r = start(META, style, COLOURS, "ticket machine seen front-on: a tall red cabinet with a yellow header showing a ticket, a "
              "light blue screen, a keypad, a coin slot and a ticket tray. Room fixture: stands in a floor_back_* slot.")
    W, H, soft = 124.0, 240.0, style == "rounded"
    x0 = -W / 2
    plinth(r, style, x0, W, 12, "$dark")
    slab(r, style, x0, -H + 40, W, H - 50, "$case", shade=False, gloss=False)
    slab(r, style, x0 - 3, -H, W + 6, 46, "$head", shade=False)
    ticket_icon(r, style, 0, -H + 23, 56, "$case", "$white", 4.0 if style == "professional" else 6.4)
    m = 13.0
    sw, sh, sy = W - 2 * m, 62.0, -H + 57
    r.rrect(x0 + m, sy, sw, sh, 9 if soft else 2, "$dark")
    q = 5.0
    r.rrect(x0 + m + q, sy + q, sw - 2 * q, sh - 2 * q, 6 if soft else 1, "$screen", stroke="none")
    for i in range(2 if soft else 3):
        r.rrect(x0 + m + q + 7, sy + q + 8 + i * (18 if soft else 14), 38 - 7 * i, 9 if soft else 7, 3 if soft else 1, "$white",
                stroke="none")
    r.rrect(x0 + W - m - q - 29, sy + sh - q - 21, 22, 14, 4 if soft else 1, "$green", stroke="none")
    ky, kw = sy + sh + 12, 46.0  # keypad
    r.rrect(x0 + m, ky, kw, 46, 7 if soft else 2, "$metal")
    c = 2 if soft else 3
    s = {"rounded": 13.0, "simple": 9.0, "professional": 8.0}[style]
    g = (kw - c * s) / (c + 1)
    for i in range(c):
        for j in range(c):
            r.rrect(x0 + m + g + i * (s + g), ky + g + j * (s + g), s, s, 4 if soft else 1, "$dark", stroke="none")
    cx = x0 + W - m - 18
    r.rrect(cx - 18, ky, 36, 20, 6 if soft else 2, "$metal")  # card / coin slot
    r.rrect(cx - 11, ky + 8, 22, 5, 2 if soft else 0.7, "$dark", stroke="none")
    r.circle(cx, ky + 35, 8, "$green")
    ty = ky + 58
    r.rrect(x0 + m, ty, sw, 30, 8 if soft else 2, "$dark")  # tray
    r.poly([[-20, ty + 9], [14, ty + 6], [16, ty + 21], [-18, ty + 24]], "$head", stroke="none")
    if style == "professional":
        r.rect(x0 + 4, -H + 50, 3, H - 68, "$case.light", stroke="none")
    if style == "simple":
        r.poly([[x0 + W, -44], [x0 + W, -11], [x0 + W - 50, -11]], "$case.shade", stroke="none")
    return r


if __name__ == "__main__":
    sys.exit(run("ticket_machine", build))
