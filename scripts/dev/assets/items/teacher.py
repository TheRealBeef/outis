#!/usr/bin/env python3
""""teacher" in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this role adds a green cardigan (jacket cut to the hip, long sleeves, a breast pocket with
a pen), trousers, shoes and a held book (prop on hand_r, under the fist). Hair colour = the catalogue hair param.

    python scripts/dev/assets/items/teacher.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/teacher.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/teacher.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="teacher", name="teacher", emoji="1F9D1 200D 1F3EB", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=172, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["teacher", "school", "classroom", "education", "book", "people", "job"],
            aliases=["tutor", "lecturer", "professor"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#5cc46a", "line": "#1f4a24", "trousers": "#3d6fd8"},
    "simple": {"shirt": "#5cc46a", "line": "#2e6b37"},
    "professional": {"shirt": "#4e9a58", "line": "#2c5a33"},
}
PAGES = "#ffffff"
MIN = {"rounded": 4.6, "simple": 4.8, "professional": 2.6}


def pocket(c: PB.Ctx) -> None:
    """Breast pocket (cardigan shade) with a pen clipped in it, on the near chest."""
    x0, x1, top, waist, _hem = c.torso
    w = x1 - x0
    if c.view == "side":
        px = x1 - w * 0.3
        pw = w * 0.26
    elif c.view == "front":
        px = x1 - w * 0.3
        pw = w * 0.2
    else:
        px = x1 - w * 0.28
        pw = w * 0.2
    py = top + (waist - top) * 0.3
    m = MIN[c.style]
    pw = max(pw, m * 2.2)
    ph = max((waist - top) * 0.2, pw * 0.8)
    pen_w = max(pw * 0.34, m * 1.2)
    c.r.poly([[px + pw * 0.05, py - ph * 0.75], [px + pw * 0.05 + pen_w, py - ph * 0.75],
              [px + pw * 0.05 + pen_w, py + ph * 0.3], [px + pw * 0.05, py + ph * 0.3]], "$scarf", stroke="none")
    c.r.poly([[px - pw / 2, py], [px + pw / 2, py], [px + pw / 2, py + ph], [px - pw / 2, py + ph]],
             "$shirt.shade", stroke="none")


def book(c: PB.Ctx) -> None:
    """A closed book carried at the side: cover face in the side view, spine + page edge turned in the others."""
    x, y, hr = c.hand
    k = {"rounded": 1.0, "simple": 1.05, "professional": 1.25}[c.style]
    bh = hr * 4.0 * k
    bw = hr * 3.0 * k
    y0 = y - bh * 0.32
    if c.view == "side":
        x0 = x - bw * 0.42
        pts = [[x0, y0], [x0 + bw, y0], [x0 + bw, y0 + bh], [x0, y0 + bh]]
        c.pen.shape(pts, "$scarf", tight=True)
        m = MIN[c.style]
        pe = max(bw * 0.12, m)
        c.r.poly([[x0 + bw - pe - 1, y0 + 1.5], [x0 + bw - 1, y0 + 1.5], [x0 + bw - 1, y0 + bh - 1.5],
                  [x0 + bw - pe - 1, y0 + bh - 1.5]], PAGES, stroke="none")
        lw = max(bh * 0.1, m)
        c.r.poly([[x0 + bw * 0.18, y0 + bh * 0.22], [x0 + bw * 0.68, y0 + bh * 0.22],
                  [x0 + bw * 0.68, y0 + bh * 0.22 + lw], [x0 + bw * 0.18, y0 + bh * 0.22 + lw]],
                 "$scarf.light", stroke="none")
    else:
        th = bw * (0.6 if c.view == "front" else 0.75)
        x0 = x - th / 2
        m = MIN[c.style]
        c.pen.shape([[x0, y0], [x0 + th, y0], [x0 + th, y0 + bh], [x0, y0 + bh]], "$scarf", tight=True)
        inset = min(max(th * 0.22, 1.6), (th - m) / 2)
        c.r.poly([[x0 + inset, y0 + inset], [x0 + th - inset, y0 + inset], [x0 + th - inset, y0 + bh - inset],
                  [x0 + inset, y0 + bh - inset]], PAGES, stroke="none")


OUTFIT = PB.Outfit(top="jacket", sleeves="long", bottom="trousers", shoes="shoes", details=pocket, prop=book,
                   prop_behind=True)


def build(style: str):
    return PB.build(style, META, preset="adult", outfit=OUTFIT, colours=COLOURS[style])


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
