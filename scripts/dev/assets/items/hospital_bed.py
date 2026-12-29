#!/usr/bin/env python3
"""Hospital bed in every style, its long side to the viewer (room fixture, kit: _fixture.py): head end left with the
backrest raised, castors, a lift frame, mattress, pillow, blanket, head and foot boards, a fold-up side rail.

- ``SKELETON``: body (chassis, castors, boards) + bedding (mattress, pillow, blanket) + rail;
- ``PROPS``: length, deck height, mattress thickness, board heights, backrest rise per style.

Real size 212 x 112 x 95 cm; stands in a floor_middle_* slot, head towards a side wall.

    python scripts/dev/assets/items/hospital_bed.py              # check sheets
    python scripts/dev/assets/items/hospital_bed.py --save       # write the packs whose self-check is clear
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="hospital_bed", name="hospital bed", group="objects", subgroup="medical",
            tags=["hospital bed", "bed", "patient bed", "ward", "hospital", "medical", "patient", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 112, "w": 212, "d": 95}, drawn="front",
            main="blanket", tier=2, aliases=["patient bed", "ward bed", "adjustable bed"])

SKELETON = {"body": (None, 0, "body"), "bedding": ("body", 1, None), "rail": ("body", 2, None)}

PROPS = {
    "rounded": {"L": 262, "deck": 56, "M": 24, "head": 138, "foot": 112, "bw": 15, "rise": 40, "wheel": 11, "t": 7},
    "simple": {"L": 264, "deck": 56, "M": 22, "head": 138, "foot": 110, "bw": 12, "rise": 42, "wheel": 10, "t": 6},
    "professional": {"L": 268, "deck": 58, "M": 20, "head": 140, "foot": 110, "bw": 9, "rise": 42, "wheel": 9, "t": 4.5},
}

COLOURS = {
    "rounded": {"blanket": "#5cc4c0", "sheet": "#ffffff", "board": "#f3f6fa", "pillow": "#d3ebfb", "metal": "#b8c2cc",
                "wheel": "#5a6470", "line": "#2c3a42"},
    "simple": {"blanket": "#45b3b0", "sheet": "#ffffff", "board": "#eef2f5", "pillow": "#cfe5f7", "metal": "#a9b3bd",
               "wheel": "#5f6a76", "line": "#3a4d57"},
    "professional": {"blanket": "#5f9fa3", "sheet": "#f7f8f8", "board": "#e9edf0", "pillow": "#dbe5ec",
                     "metal": "#bcc4cc", "wheel": "#565e68", "line": "#35424a"},
}


def joints(P):
    return {"body": (0.0, 0.0), "bedding": (0.0, -float(P["deck"])), "rail": (P["L"] * 0.06, -float(P["deck"]))}


def _body(r, style, P):
    """Castors, the lower frame, two lift legs, the deck, the head and foot boards."""
    L, deck, bw, R = P["L"], P["deck"], P["bw"], P["wheel"]
    x0 = -L / 2
    low = R * 2 + 4
    for s in (-1, 1):
        x = s * L * 0.36
        r.rrect(x - 5, -low - 2, 10, R + 2, 2 if style == "rounded" else 0, "$metal")
        r.circle(x, -R, R, "$wheel")
        r.circle(x, -R, R * 0.42, "$metal", stroke="none")
    for a, b in ((-0.2, -0.12), (0.24, 0.16)):
        poly(r, style, [[L * a - 6, -low - 5], [L * a + 6, -low - 5], [L * b + 6, -deck + 4], [L * b - 6, -deck + 4]],
             "$metal.shade", rad=2.0)
    if style == "rounded":  # thick ink closes small gaps: one lift housing between frame and deck
        r.rrect(-L * 0.27, -deck + 2, L * 0.54, deck - low, 5, "$metal.shade")
    slab(r, style, -L * 0.4, -low - 9, L * 0.8, 10, "$metal", shade=False)
    slab(r, style, x0 + bw * 0.5, -deck - 2, L - bw, 12, "$metal", shade=False)
    for x, top in ((x0, P["head"]), (-x0 - bw, P["foot"])):
        slab(r, style, x, -top, bw, top - deck + 16, "$board", shade=style == "professional")


def _bedding(r, style, P):
    """The mattress bent up to the backrest, the pillow on it, the blanket over the flat part with its fold."""
    L, deck, M, bw, rise = P["L"], P["deck"], P["M"], P["bw"], P["rise"]
    y = -deck - 2
    a, b, hinge = -L / 2 + bw + 3, L / 2 - bw - 1, -L * 0.15
    if style == "rounded":  # the backrest's side cover closes the wedge under it
        poly(r, style, [[a - 1, y - rise + 2], [hinge, y + 2], [a - 1, y + 2]], "$metal.shade", rad=1.0)
    # the deck plate under the raised back
    poly(r, style, [[a + 4, y - rise + 1], [hinge, y - 1], [hinge - 16, y - 1], [a + 4, y - rise + 9]], "$metal", rad=1.5)
    poly(r, style, [[a, y - rise], [hinge, y], [b, y], [b, y - M], [hinge + 7, y - M], [a + 9, y - rise - M]],
         "$sheet", rad=5.0)
    # pillow along the raised back
    ux, uy = hinge - a, rise
    n = (ux * ux + uy * uy) ** 0.5
    ux, uy = ux / n, uy / n
    nx, ny = uy, -ux
    px, py = a + 9 + ux * 5, y - rise - M + uy * 5 + 2
    ln, th = 50.0, 17.0
    pts = [[px, py], [px + ux * ln, py + uy * ln], [px + ux * (ln - 3) + nx * th * 0.75, py + uy * (ln - 3) + ny * th * 0.75],
           [px + ux * ln * 0.5 + nx * th, py + uy * ln * 0.5 + ny * th], [px + ux * 4 + nx * th * 0.8, py + uy * 4 + ny * th * 0.8]]
    r.poly(pts, "$pillow", smooth=style != "simple")
    # blanket
    k = hinge + 16
    drop = y + 14
    poly(r, style, [[k, y - M - 5], [b - 1, y - M - 4], [b - 1, drop], [k + 3, drop]], "$blanket", rad=6.0)
    if style == "simple":
        r.poly([[k + 70, drop - 1], [b - 2, y - M + 6], [b - 2, drop - 1]], "$blanket.shade", stroke="none")
    elif style == "rounded":
        r.rrect(k + 7, drop - 11, b - k - 12, 8, 3, "$blanket.shade", stroke="none")
    else:
        for q in (0.3, 0.52, 0.74, 0.9):
            x = k + (b - k) * q
            r.poly([[x - 1.5, y - M + 6], [x + 1.5, y - M + 6], [x + 4, drop - 1.5], [x - 4, drop - 1.5]], "$blanket.shade", stroke="none")
        r.rect(k + 4, y - M - 3, b - k - 9, 4, "$blanket.light", stroke="none")
    poly(r, style, [[k - 6, y - M - 6], [k + 13, y - M - 6], [k + 15, drop + 1], [k - 3, drop + 1]], "$sheet", rad=4.0)


def _rail(r, style, P):
    """The fold-up side rail: a loop with uprights, over the blanket."""
    L, deck, M, t = P["L"], P["deck"], P["M"], P["t"]
    x, w = -L * 0.03, L * 0.3
    top, bot = -deck - M - 22, -deck + 4
    rad = {"rounded": 10, "simple": 0, "professional": 7}[style]
    hole = [[x + t, top + t], [x + w - t, top + t], [x + w - t, bot - t], [x + t, bot - t]]
    bars = 3
    gap = (w - 2 * t - (bars - 1) * t) / bars
    holes = []
    for i in range(bars):
        hx = x + t + i * (gap + t)
        holes.append([[hx, hole[0][1]], [hx + gap, hole[0][1]], [hx + gap, hole[2][1]], [hx, hole[2][1]]])
    r.rrect(x, top, w, bot - top, rad, "$metal", holes=holes)


DRAW = (("body", _body), ("bedding", _bedding), ("rail", _rail))


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Hospital bed", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, draw in DRAW:
        part(r, J, pid)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} hospital bed seen from its long side, head end left: white head and foot boards, the backrest raised with a white pillow, a blue-green blanket over the mattress, a steel side rail, a lift frame on castors. Room fixture: stands in a floor_middle_* slot."
    return r


if __name__ == "__main__":
    sys.exit(run("hospital_bed", build))
