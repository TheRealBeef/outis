#!/usr/bin/env python3
"""Heraldic wall banner (a long swallow-tailed cloth on a pole: red and blue halves, gold border, crown and chevron) in every
style, drawn front-on. Real size 135 x 320 cm; items row room {place wall, mount_cm 230}.

    python scripts/dev/assets/items/heraldic_banner.py [--save]
"""
from __future__ import annotations

import sys

from _castle_kit import by, finish, start
from _fixture import run

META = dict(id="heraldic_banner", name="heraldic banner", main="cloth", size_cm={"h": 320, "w": 180, "d": 8},
            tags=["banner", "wall banner", "heraldry", "coat of arms", "castle", "medieval", "royal", "flag", "fixture"],
            aliases=["castle banner", "wall hanging banner", "gonfalon"], shadow="none")
COLOURS = {
    "rounded": {"cloth": "#d8433f", "field": "#3f74d8", "gold": "#ffd23f", "wood": "#a8703f", "line": "#4a231a"},
    "simple": {"cloth": "#cf3f3b", "field": "#356bcf", "gold": "#f5c93a", "wood": "#9a6538", "line": "#5a2a20"},
    "professional": {"cloth": "#9d3330", "field": "#2f4f86", "gold": "#cfa443", "wood": "#75502f", "line": "#33211b"},
}
W, H, TOP, NOTCH = 104.0, 246.0, -240.0, 34.0


def tail(a, top, foot, notch):
    return [[-a, top], [a, top], [a, foot], [0, foot - notch], [-a, foot]]


def build(style):
    r = start(META, style, COLOURS, "heraldic banner seen front-on: a long swallow-tailed cloth, red and blue halves with a gold "
              "border, a gold crown and chevron, hanging from a wooden pole. Room fixture: hangs on a wall.")
    a, b = W / 2, by(style, 8.0, 7.5, 6.0)
    r.poly(tail(a, TOP, 0, NOTCH), "$gold")
    x = a - b
    left = [[-x, TOP + 2], [0, TOP + 2], [0, -NOTCH - b * 1.2], [-x, -b * 2.1]]
    r.poly(left, "$cloth", stroke="none")
    r.poly([[0, TOP + 2], [x, TOP + 2], [x, -b * 2.1], [0, -NOTCH - b * 1.2]], "$field", stroke="none")
    if style == "simple":
        r.poly([[x, -150], [x, -b * 2.1], [0, -NOTCH - b * 1.2], [0, -56]], "$field.shade", stroke="none")
    elif style == "professional":
        for q in (-34, -8, 24):  # hanging folds
            fill = "$cloth.shade" if q < 0 else "$field.shade"
            r.poly([[q, TOP + 2], [q + 7, TOP + 2], [q + 5, -62], [q + 2, -62]], fill, stroke="none")
    else:
        r.rrect(-x + 4, TOP + 14, 7, 150, 3.5, "$cloth.light", stroke="none")
    # chevron
    r.poly([[-x, -76], [0, -112], [x, -76], [x, -56], [0, -92], [-x, -56]], "$gold", stroke_width=by(style, 2.4, 2, 1.4))
    # crown
    c = -146.0
    crown = [[-29, c], [-33, c - 38], [-15, c - 20], [0, c - 46], [15, c - 20], [33, c - 38], [29, c]]
    r.poly(crown, "$gold")
    r.rrect(-30, c - 3, 60, 11, by(style, 4, 0, 1.5), "$gold")
    for sx, dy in ((-33, -38), (0, -46), (33, -38)):
        r.circle(sx, c + dy, by(style, 5.5, 5, 4), "$gold")
    # pole
    t = by(style, 11.0, 10.0, 8.0)
    r.rrect(-60, TOP - 6, 120, t, by(style, 5, 0, 3), "$wood")
    for sx in (-1, 1):
        r.circle(sx * 62, TOP - 6 + t / 2, t * 0.78, "$gold")
    for q in (-36, 0, 36):  # loops
        r.rect(q - 7, TOP - 9, 14, t + 9, "$cloth" if q < 0 else "$field" if q else "$gold", stroke_width=1.8)
    return finish(r, style)


if __name__ == "__main__":
    sys.exit(run("heraldic_banner", build))
