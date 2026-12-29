#!/usr/bin/env python3
"""Airline seats in every style: a room fixture (kit: _fixture.py, guide: Making interiors).

Two rows of cabin seats seen from the aisle, facing right: reclined back with a white head cover, cushion, armrest,
folded tray on the back, the window seat's back showing behind. Real size 142 x 112 x 90 cm.

    python scripts/dev/assets/items/airline_seats.py --save
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, slab, run  # noqa: E402


def box(r, style, x, y, w, h, fill, **kw):
    """A small plain block (rounded: soft corners)."""
    r.rrect(x, y, w, h, min(3.0, w / 2, h / 2) if style == "rounded" else 0, fill, **kw)


META = dict(id="airline_seats", name="airline seats", group="objects", subgroup="household",
            tags=["airline seats", "plane seat", "aircraft seat", "cabin seats", "passenger seat", "row of seats", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 112, "w": 142, "d": 90}, drawn="front",
            main="seat", tier=2, aliases=["plane seats", "airplane seats", "aeroplane seats"])

SKELETON = {"body": (None, 0, "body"), "front_row": ("body", 1, None)}

PROPS = {
    "rounded": {"pitch": 122, "t": 24, "cush": 24, "arm": 11, "leg": 9, "rad": 10},
    "simple": {"pitch": 123, "t": 21, "cush": 20, "arm": 8, "leg": 7, "rad": 0},
    "professional": {"pitch": 124, "t": 18, "cush": 17, "arm": 6, "leg": 5, "rad": 0},
}

COLOURS = {
    "rounded": {"seat": "#3fb8a8", "cover": "#fdf8ec", "arm": "#7b8794", "metal": "#b8c2cc", "tray": "#dfe5ea",
                "line": "#1f4a48"},
    "simple": {"seat": "#22a594", "cover": "#fbf7ec", "arm": "#6f7b88", "metal": "#a9b3bd", "tray": "#d5dce2",
               "line": "#1f5a55"},
    "professional": {"seat": "#2f7f7a", "cover": "#efece2", "arm": "#59636d", "metal": "#aab3bb", "tray": "#c9d0d6",
                     "line": "#23403f"},
}


def joints(P):
    return {"body": (0.0, 0.0), "front_row": (P["pitch"] / 2, -60.0)}


def _back(r, style, P, x, y, tone):
    """A reclined back (top further left) and its head cover."""
    t, rad = P["t"], P["rad"]
    poly(r, style, [[x + 22, y - 58], [x + 22 + t, y - 60], [x + 4 + t, y - 156], [x + t - 2, y - 162], [x + 3, y - 162],
                    [x, y - 156]], tone, rad=rad)
    if style == "simple" and tone == "$seat":
        poly(r, style, [[x + 24, y - 60], [x + 30, y - 60], [x + 10, y - 126], [x + 8, y - 126]], "$seat.shade", stroke="none")
    if style == "professional" and tone == "$seat":
        poly(r, style, [[x + 24, y - 60], [x + 28, y - 60], [x + 11, y - 126], [x + 7, y - 126]], "$seat.shade", stroke="none")
        poly(r, style, [[x + t + 14, y - 74], [x + t + 17, y - 74], [x + t + 8, y - 122], [x + t + 5, y - 122]], "$seat.light",
               stroke="none")
    poly(r, style, [[x + 6, y - 130], [x + 9 + t, y - 130], [x + 5 + t, y - 157], [x + t - 1, y - 164], [x + 2, y - 164],
                    [x - 2, y - 157]], "$cover" if tone == "$seat" else "$cover.shade", rad=rad * 0.7)


def _seat(r, style, P, x):
    """One row at x (its rear edge): window seat's back behind, legs, back, tray, cushion, armrest."""
    _back(r, style, P, x + 12, -5, "$seat.shade")
    g = P["leg"]
    for a, b in ((34, 28), (74, 80)):
        poly(r, style, [[x + a - g / 2, -54], [x + a + g / 2, -54], [x + b + g / 2, 0], [x + b - g / 2, 0]], "$metal")
    slab(r, style, x + 24, -10, 60, 5 if style != "rounded" else 7, "$metal", shade=False)
    _back(r, style, P, x, 0, "$seat")
    tw = {"rounded": 8, "simple": 7, "professional": 5}[style]
    poly(r, style, [[x + 14, -84], [x + 14 - tw, -83], [x + 5 - tw, -120], [x + 6, -122]], "$tray", rad=2.0)
    c = P["cush"]
    slab(r, style, x + 26, -54 - c, 66, c, "$seat", shade=style != "rounded", gloss=False)
    a = P["arm"]
    slab(r, style, x + 34, -96, 7 if style != "rounded" else 9, 96 - 54 - c + 4, "$arm", shade=False)
    if style == "rounded":
        r.rrect(x + 26, -101, 54, a, a / 2, "$arm")
    else:
        slab(r, style, x + 26, -100, 54, a, "$arm", shade=style == "professional")


def _rear(r, style, P):
    _seat(r, style, P, -(P["pitch"] + 92) / 2)


def _front(r, style, P):
    _seat(r, style, P, -(P["pitch"] + 92) / 2 + P["pitch"])


DRAW = (("body", _rear), ("front_row", _front))


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig('Airline seats', "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, draw in DRAW:
        part(r, J, pid)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} pair of airliner seat rows seen from the aisle, facing right: teal reclined backs with white head covers, cushions, grey armrests, folded trays on the backs and steel legs. Room fixture: stands along the cabin wall."
    return r


if __name__ == "__main__":
    sys.exit(run('airline_seats', build))
