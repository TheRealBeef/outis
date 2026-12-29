#!/usr/bin/env python3
"""Long feast table laid for a banquet (trestles, a red runner, a roast, bread, fruit, goblets, a candelabrum) with its bench
in front, in every style, drawn front-on. Real size 400 x 135 x 170 cm, the candles included; items row room {place floor}.

    python scripts/dev/assets/items/feast_table.py [--save]
"""
from __future__ import annotations

import sys

from _castle_kit import by, finish, outline, start
from _fixture import run, slab, top_band

META = dict(id="feast_table", name="feast table", main="wood", size_cm={"h": 135, "w": 322, "d": 170},
            tags=["feast table", "banquet table", "long table", "trestle table", "castle", "great hall", "medieval",
                  "banquet", "bench", "dinner", "fixture"],
            aliases=["banquet table", "medieval table", "great hall table"])
COLOURS = {
    "rounded": {"wood": "#b97a45", "bench": "#d29a5e", "cloth": "#d8433f", "gold": "#ffd23f", "meat": "#c9702f",
                "bread": "#eab564", "grape": "#8a55c4", "wax": "#fff6e4",
                "flame": "#ff9a2e", "line": "#4a2c18"},
    "simple": {"wood": "#ad7140", "bench": "#c98f55", "cloth": "#cf3f3b", "gold": "#f5c93a", "meat": "#bf682b",
               "bread": "#e2aa58", "grape": "#7d4ab5", "wax": "#f8f1e2",
               "flame": "#ff922a", "line": "#5a3a22"},
    "professional": {"wood": "#7f5533", "bench": "#9a6b42", "cloth": "#9d3330", "gold": "#cfa443", "meat": "#97522a",
                     "bread": "#c4924c", "grape": "#5d3d80", "wax": "#f1ead9",
                     "flame": "#e0803a", "line": "#33241a"},
}
W, H, T, D = 310.0, 64.0, 9.0, 13.0


def goblet(r, style, x, y):
    if style == "rounded":
        r.poly([[x - 7, y - 22], [x + 7, y - 22], [x + 5.5, y - 13], [x + 2, y - 10], [x + 2, y - 4], [x + 6, y],
                [x - 6, y], [x - 2, y - 4], [x - 2, y - 10], [x - 5.5, y - 13]], "$gold", stroke_width=2.2)
    else:
        r.poly([[x - 7, y - 22], [x + 7, y - 22], [x + 5, y - 11], [x + 1.8, y - 9], [x + 1.8, y - 3], [x + 6, y],
                [x - 6, y], [x - 1.8, y - 3], [x - 1.8, y - 9], [x - 5, y - 11]], "$gold", stroke_width=1.6)


def candelabrum(r, style, x, y):
    t = by(style, 8.0, 8.0, 4.0)
    r.poly([[x - 12, y], [x + 12, y], [x + 5, y - 8], [x - 5, y - 8]], "$gold", stroke_width=1.8)
    r.rect(x - t / 2, y - 26, t, 19, "$gold", stroke_width=1.8)
    r.rrect(x - 20, y - 27, 40, t, by(style, 2.4, 0, 1.5), "$gold", stroke_width=1.8)
    for q, up in ((-17, 0), (0, 0), (17, 0)):
        r.rect(x + q - 4, y - 41 - up, 8, 14, "$wax", stroke_width=1.6)
        c = y - 41
        r.poly([[x + q - 4, c - 3], [x + q, c - 13], [x + q + 4, c - 3], [x + q + 2, c + 0.5], [x + q - 2, c + 0.5]],
               "$flame", smooth=style == "rounded", stroke="none")


def build(style):
    r = start(META, style, COLOURS, "long feast table seen front-on: a wooden trestle table with a red runner, laid with a roast, "
              "bread, grapes, apples, gold goblets and a lit candelabrum, a bench in front. Room fixture: a floor slot.")
    x0 = -W / 2
    for sx in (-1, 1):  # trestles
        a = sx * 118
        outline(r, style, [[a - 9, -H + 4], [a + 9, -H + 4], [a + 13, -8], [a - 13, -8]], "$wood.shade")
        slab(r, style, a - 22, -9, 44, 9, "$wood.shade", shade=False)
    if style == "rounded":
        r.rect(-114, -H + 4, 228, H - 12, "$wood.shade", stroke="none")  # in shade under the table
    r.rect(-112, -31, 224, 8, "$wood.shade")
    top_band(r, style, x0, -H, W, D, "$wood")
    y = -H - D * 0.45  # dishes stand here
    outline(r, style, [[-50, -H], [50, -H], [46, -H - D + 1], [-46, -H - D + 1]], "$cloth.light", rad=2, stroke="none")
    slab(r, style, x0, -H, W, T, "$wood", shade=style != "rounded")
    outline(r, style, [[-50, -H - 1], [50, -H - 1], [50, -H + 21], [-50, -H + 21]], "$cloth", rad=2)
    r.rect(-48, -H + 13, 96, 7.9, "$gold", stroke="none")
    r.part("food", [0.0, y], parent="body", z=2)
    # roast on a platter
    r.ellipse(-94, y - 2, 34, 5.5, "$gold")
    if style == "simple":
        r.poly([[-122, y - 4], [-120, y - 20], [-104, y - 31], [-84, y - 30], [-68, y - 17], [-66, y - 4]], "$meat")
        r.poly([[-84, y - 30], [-68, y - 17], [-66, y - 4], [-98, y - 4]], "$meat.shade", stroke="none")
    else:
        r.path(f"M -122 {y - 4} C -126 {y - 24} -108 {y - 33} -94 {y - 32} C -76 {y - 32} -62 {y - 20} -66 {y - 4} Z", "$meat")
        r.ellipse(-102, y - 23, 10, 4, "$meat.light", rotate=-14, stroke="none")
    r.capsule([-70, y - 13], [-52, y - 23], 6.5, 4, fill="$meat")
    r.circle(-48, y - 26, 4.6, "$wax", stroke_width=1.8)
    # bread
    if style == "simple":
        r.poly([[56, y], [54, y - 9], [62, y - 17], [88, y - 17], [96, y - 9], [94, y]], "$bread")
    else:
        r.rrect(54, y - 17, 42, 17, 8, "$bread")
    for q in (66, 76, 86):
        r.poly([[q - 3, y - 6], [q + 1, y - 14], [q + 5, y - 14], [q + 1, y - 6]], "$bread.shade", stroke="none")
    # fruit
    fr = by(style, 6.5, 6.0, 5.6)
    for gx, gy, slot in ((112, 14, "grape"), (121, 14, "grape"), (132, 14, "cloth"), (116, 22, "grape"), (126, 21, "cloth")):
        r.circle(gx, y - gy, fr, f"${slot}", stroke_width=1.8)
    r.poly([[104, y - 12], [140, y - 12], [131, y], [113, y]], "$gold", stroke_width=2)
    candelabrum(r, style, 0, y)
    for q in (-137, -33, 36, ):
        goblet(r, style, q, y + 2)
    # bench in front
    r.part("bench", [0.0, 0.0], parent="body", z=4)
    for sx in (-1, 1):
        a = sx * 92
        outline(r, style, [[a - 8, -28], [a + 8, -28], [a + 11, 6], [a - 11, 6]], "$bench.shade")
    top_band(r, style, -124, -27, 248, by(style, 8, 8, 13), "$bench")
    slab(r, style, -124, -27, 248, 8, "$bench", shade=False)
    r.ground()
    return finish(r, style)


if __name__ == "__main__":
    sys.exit(run("feast_table", build))
