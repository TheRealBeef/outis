#!/usr/bin/env python3
"""Suit of armour on a wooden stand (plate armour, a red plume, both gauntlets on a sword set point down) in every style,
drawn front-on. Real size 95 x 215 x 60 cm; items row room {place floor}.

    python scripts/dev/assets/items/suit_of_armour.py [--save]
"""
from __future__ import annotations

import sys

from _castle_kit import by, chord, finish, outline, start
from _fixture import run, slab, top_band

META = dict(id="suit_of_armour", name="suit of armour", main="steel", size_cm={"h": 218, "w": 98, "d": 60},
            tags=["suit of armour", "armour", "armor", "knight", "castle", "medieval", "plate armour", "helmet", "fixture"],
            aliases=["suit of armor", "knight's armour", "plate armour", "empty armour"])
COLOURS = {
    "rounded": {"steel": "#c0c9d4", "dark": "#5b6675", "gold": "#ffd23f", "plume": "#d8433f", "blade": "#eef4fa",
                "wood": "#a8703f", "line": "#33404f"},
    "simple": {"steel": "#aebccb", "dark": "#566170", "gold": "#f5c93a", "plume": "#cf3f3b", "blade": "#e6edf4",
               "wood": "#9a6538", "line": "#46566a"},
    "professional": {"steel": "#98a4b0", "dark": "#3d454e", "gold": "#cfa443", "plume": "#9d3330", "blade": "#d5dbe1",
                     "wood": "#75502f", "line": "#282f37"},
}


def plate(r, style, pts, rad=6.0, fill="$steel", shade=True):
    outline(r, style, pts, fill, rad=rad)
    if style == "simple" and shade:
        chord(r, style, pts, fill)


def mirror(pts, sx):
    return [[p[0] * sx, p[1]] for p in pts]


def build(style):
    r = start(META, style, COLOURS, "suit of armour seen front-on: steel plate armour with gold trim, a closed helmet with a red "
              "plume, both gauntlets resting on a sword set point down, on a wooden stand. Room fixture: a floor slot.")
    top_band(r, style, -52, -13, 104, by(style, 7, 7, 11), "$wood")
    slab(r, style, -52, -13, 104, 13, "$wood", shade=style == "professional")
    f = -16.0
    for sx in (-1, 1):
        plate(r, style, mirror([[6, f], [8, f - 11], [25, f - 11], [34, f]], sx), rad=5)               # sabaton
        plate(r, style, mirror([[7, f - 9], [6, f - 50], [27, f - 50], [24, f - 9]], sx), rad=4)        # greave
        plate(r, style, mirror([[4, f - 60], [3, f - 98], [31, f - 98], [28, f - 60]], sx), rad=4)      # cuisse
        plate(r, style, mirror([[2, f - 55], [7, f - 67], [27, f - 67], [31, f - 55], [27, f - 45], [7, f - 45]], sx), rad=5)
    # tassets
    for sx in (-1, 1):
        plate(r, style, mirror([[0, f - 113], [31, f - 113], [36, f - 84], [18, f - 78], [0, f - 88]], sx), rad=5)
    # upper arms
    for sx in (-1, 1):
        plate(r, style, mirror([[33, f - 166], [50, f - 166], [51, f - 128], [37, f - 128]], sx), rad=5)
    # breastplate
    chest = [[-20, f - 176], [20, f - 176], [37, f - 162], [36, f - 134], [27, f - 110], [-27, f - 110], [-36, f - 134],
             [-37, f - 162]]
    plate(r, style, chest, rad=9)
    if style == "professional":
        r.poly([[-1.6, f - 170], [1.6, f - 170], [1.6, f - 118], [-1.6, f - 118]], "$steel.shade", stroke="none")
    if style == "professional":
        r.poly([[20, f - 172], [34, f - 160], [33, f - 134], [25, f - 114], [16, f - 114], [22, f - 140]], "$steel.shade",
               stroke="none")
        r.poly([[-28, f - 160], [-20, f - 166], [-20, f - 134], [-28, f - 140]], "$steel.light", stroke="none")
    elif style == "rounded":
        r.rrect(-27, f - 160, 8, 24, 4, "$steel.light", stroke="none")
    r.rect(-29, f - 117, 58, 8, "$gold")
    # pauldrons
    for sx in (-1, 1):
        plate(r, style, mirror([[24, f - 174], [40, f - 180], [54, f - 170], [57, f - 152], [30, f - 153]], sx), rad=8)
        r.poly(mirror([[31, f - 157], [56.5, f - 156], [57, f - 149], [31, f - 150]], sx), "$gold", stroke_width=1.4)
    # sword in front, both gauntlets on the hilt
    r.part("sword", [0.0, f - 104], parent="body", z=2)
    r.poly([[-7, f - 94], [7, f - 94], [7, f - 13], [0, f - 1], [-7, f - 13]], "$blade")
    r.poly([[0, f - 92], [6.6, f - 92], [6.6, f - 13], [0, f - 4]], "$blade.shade", stroke="none")
    r.rrect(-21, f - 99, 42, 7.5, by(style, 3.5, 0, 2), "$gold")
    r.rect(-3.5, f - 126, 7, 27, "$wood")
    r.circle(0, f - 129, by(style, 6.5, 6, 5.4), "$gold")
    r.part("arms", [0.0, f - 128], parent="body", z=3)
    for sx in (-1, 1):
        plate(r, style, mirror([[38, f - 133], [52, f - 127], [14, f - 99], [8, f - 112]], sx), rad=5)   # vambrace
        plate(r, style, mirror([[36, f - 136], [48, f - 140], [55, f - 130], [49, f - 120], [38, f - 122]], sx), rad=5)
        y = f - 113 if sx < 0 else f - 104
        plate(r, style, mirror([[-6, y - 7], [12, y - 8], [18, y], [12, y + 7], [-6, y + 6]], sx), rad=5, shade=False)
    # helmet
    r.part("helmet", [0.0, f - 174], parent="body", z=4)
    if style == "simple":
        r.poly([[2, f - 212], [-6, f - 226], [4, f - 239], [22, f - 238], [35, f - 224], [36, f - 202], [28, f - 210],
                [16, f - 216]], "$plume")
    else:
        r.path(f"M 0 {f - 210} C -14 {f - 230} 4 {f - 244} 20 {f - 238} C 36 {f - 232} 40 {f - 212} 34 {f - 196} "
               f"C 30 {f - 208} 20 {f - 214} 6 {f - 212} Z", "$plume")
    plate(r, style, [[-17, f - 173], [17, f - 173], [21, f - 183], [-21, f - 183]], rad=4)              # gorget
    plate(r, style, [[-20, f - 181], [-21, f - 203], [-11, f - 217], [11, f - 217], [21, f - 203], [20, f - 181],
                     [0, f - 174]], rad=9)
    r.rrect(-16, f - 204, 32, 6.5, by(style, 3, 0, 1), "$dark", stroke="none")
    bw = by(style, 6.6, 6.6, 3.6)
    for q in by(style, (-7.5, 7.5), (-7.5, 7.5), (-9, 0, 9)):
        r.rect(q - bw / 2, f - 192, bw, 9, "$dark", stroke="none")
    r.rect(-3.4, f - 217, 6.8, 13, "$gold", stroke_width=1.4)
    return finish(r, style)


if __name__ == "__main__":
    sys.exit(run("suit_of_armour", build))
