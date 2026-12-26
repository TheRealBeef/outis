#!/usr/bin/env python3
""""student" in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this role adds a red sweater, blue jeans, shoes, a graduation mortarboard (headwear: a slate
board seen a little from above over a skull cap, a gold tassel hanging off the edge; variant headwear none) and a
rolled diploma tied with a ribbon in the near hand (prop on hand_r, the fist round its middle). Hair defaults to
cropped so it sits under the cap. No role tied to one gender: every presentation wears the same outfit.

    python scripts/dev/assets/items/student.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/student.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/student.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="student", name="student", emoji="1F9D1 200D 1F393", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=172, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["student", "graduate", "graduation", "school", "university", "education", "people", "job"],
            aliases=["graduate", "pupil", "scholar"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#e8443a", "line": "#5a1410", "trousers": "#3d6fd8", "scarf": "#6b7380",
                "shoe": "#6b7380", "badge": "#ffd23f"},
    "simple": {"shirt": "#e8443a", "line": "#8a2820", "trousers": "#5677b8", "scarf": "#545c6a",
               "badge": "#ffd23f"},
    "professional": {"shirt": "#c94a3f", "line": "#55201b", "trousers": "#4a6a9a", "scarf": "#4e5664",
                     "badge": "#e2b843"},
}
PAPER = "#ffffff"
MIN = {"rounded": 4.6, "simple": 4.8, "professional": 2.6}


def mortarboard(c: PB.Ctx) -> None:
    """Skull cap over the crown, a flat square board seen a little from above (a rhombus with a thin edge
    under it), a gold button and a tassel hanging past the board's back / side edge."""
    cx, cy, rx, ry = c.head
    s, v = c.style, c.view
    m = MIN[s]
    rnd, pro = s == "rounded", s == "professional"
    bc = cy - ry * (0.98 if not pro else 0.95)
    W = rx * {"rounded": 1.38, "simple": 1.42, "professional": 1.5}[s]
    D = ry * {"rounded": 0.3, "simple": 0.3, "professional": 0.26}[s]
    t = max(ry * 0.12, m * 0.9)
    if v == "side":
        sk = 0.0
        ox = -rx * 0.05
    elif v == "front":
        sk, ox = 0.0, 0.0
    else:
        sk, ox = 0.32, rx * 0.1
    bx = cx + ox
    L = [bx - W, bc]
    T = [bx + W * sk, bc - D]
    R = [bx + W, bc]
    B = [bx - W * sk, bc + D]
    cb = cy - ry * (0.42 if not pro else 0.5)
    if v == "side":
        cx0, cx1 = cx - rx * 1.0, cx + rx * 0.92
    elif v == "front":
        cx0, cx1 = cx - rx * 1.0, cx + rx * 1.0
    else:
        cx0, cx1 = cx - rx * 0.95, cx + rx * 1.02
    cap = [[cx0, cb], [cx0 + rx * 0.04, bc + D * 0.3], [cx1 - rx * 0.04, bc + D * 0.3], [cx1, cb]]
    c.pen.shape(cap, "$scarf", tight=True)
    hull = [L, T, R, [R[0], R[1] + t], [B[0], B[1] + t], [L[0], L[1] + t]]
    if s == "simple":
        c.r.poly(PB.chamfer(hull, 1.4), "$scarf", smooth=False)
    elif rnd:
        c.r.poly(PB.even(PB.chamfer(hull, 2.2), 2.5), "$scarf", smooth=True)
    else:
        c.r.poly(PB.chamfer(hull, 0.8), "$scarf", smooth=False)
    edge_in = 0.6 if not rnd else 1.6
    c.r.poly([[L[0] + edge_in * 1.5, L[1] + 0.6], [B[0], B[1] + 0.6], [R[0] - edge_in * 1.5, R[1] + 0.6],
              [R[0] - edge_in * 1.5, R[1] + t - edge_in], [B[0], B[1] + t - edge_in],
              [L[0] + edge_in * 1.5, L[1] + t - edge_in]], "$scarf.shade", stroke="none", smooth=False)
    if s == "simple":
        c.r.poly([[bx + W * 0.1, bc + D * 0.9], [R[0] - 2.5, R[1]], [B[0] + W * 0.15, B[1] - 0.5]],
                 "$scarf.shade", stroke="none", smooth=False)
    if pro:
        c.r.poly([[L[0] + W * 0.25, L[1] - D * 0.08], [T[0] - W * 0.2, T[1] + D * 0.32],
                  [T[0] - W * 0.12, T[1] + D * 0.5], [L[0] + W * 0.32, L[1] + D * 0.08]], "$scarf.light",
                 stroke="none", smooth=False)
    br = max(m * 0.62, D * 0.26)
    c.r.ellipse(bx, bc, br * 1.2, br * 0.75, "$badge", stroke="none")
    if v == "side":
        tx = bx - W * 0.78  # hangs at the back of the head
    elif v == "front":
        tx = bx + W * 0.84
    else:
        tx = bx - W * 0.8
    cw = max(m * 0.95, rx * 0.12)
    y0 = bc + (D * 0.15 if v == "side" else D * 0.05)
    y1 = bc + ry * 0.62
    tl = ry * 0.34
    tuft = [[tx - cw / 2, y0], [tx + cw / 2, y0], [tx + cw / 2, y1], [tx + cw * 1.15, y1 + tl],
            [tx - cw * 1.15, y1 + tl], [tx - cw / 2, y1]]
    if rnd:
        tuft = PB.even(PB.chamfer(tuft, 1.6), 2.2)
    else:
        tuft = PB.chamfer(tuft, 1.0 if s == "simple" else 0.6)
    c.r.poly(tuft, "$scarf", smooth=rnd)
    c.r.poly(tuft, "$badge", smooth=rnd, stroke="none")


def diploma(c: PB.Ctx) -> None:
    """A rolled diploma held upright through the fist: a paper tube, rolled end at the top, a ribbon below the
    hand. Side view shows the tube side-on; the facing views the same tube (it is round)."""
    r, s = c.r, c.style
    x, y, hr = c.hand
    m = MIN[s]
    k = {"rounded": 1.0, "simple": 1.3, "professional": 1.5}[s]
    tw = max(hr * 1.25 * k, m * 2.2)
    L = hr * 5.2 * k
    top, bot = y - L * 0.5, y + L * 0.5
    x0, x1 = x - tw / 2, x + tw / 2
    if s == "rounded":
        r.capsule([x, top + tw * 0.5], [x, bot - tw * 0.5], tw / 2, tw / 2, PAPER)
    else:
        rad = 1.4 if s == "simple" else 0.9
        r.poly(PB.chamfer([[x0, top], [x1, top], [x1, bot], [x0, bot]], rad), PAPER, smooth=False)
    rb = max(m, L * 0.09)
    ry0 = y + hr * 1.25
    ins = 0.0 if s != "rounded" else tw * 0.04
    r.poly([[x0 + ins, ry0], [x1 - ins, ry0], [x1 - ins, ry0 + rb], [x0 + ins, ry0 + rb]], "$shirt",
           stroke="none", smooth=False)


OUTFIT = PB.Outfit(top="shirt", sleeves="long", bottom="trousers", shoes="shoes", headwear=mortarboard,
                   prop=diploma, prop_behind=True)


def build(style: str):
    return PB.build(style, META, preset="adult", outfit=OUTFIT, hair="cropped", colours=COLOURS[style])


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "_scratch", "assets",
                                                                "U23g", "batch8", "student"))


if __name__ == "__main__":
    sys.exit(main())
