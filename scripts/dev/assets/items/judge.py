#!/usr/bin/env python3
""""judge" in every style (rounded, simple, professional) on the shared person body.

The body, head, hair, face, proportions and the gender / hair_style / skin_tone / beard variants come from
``_person_base.py``; this role adds the outfit: a knee-length judicial robe with long sleeves (drawn a dark slate,
not near-black, so the outline still reads on the dark theme), a white shirt V at the throat with two white collar
bands (jabot tabs), a front opening fold down to the hem, dark grey trousers, dark shoes and a brown wooden gavel
hanging from the near hand (prop on hand_r, handle in the fist, the barrel head at the bottom). No headwear (the
headscarf variant takes the robe slate). Every gender / hair / skin_tone variant wears the same robe.

    python scripts/dev/assets/items/judge.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/judge.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/judge.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="judge", name="judge", emoji="1F9D1 200D 2696 FE0F", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=172, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["judge", "court", "law", "justice", "gavel", "robe", "magistrate", "job", "people", "role",
                  "character"],
            aliases=["magistrate", "justice"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#525b6a", "scarf": "#525b6a", "trousers": "#6b7380", "shoe": "#6b7380",
                "inner": "#ffffff", "wood": "#c98a4b", "line": "#1f242c"},
    "simple": {"shirt": "#56606f", "scarf": "#56606f", "trousers": "#737b88", "shoe": "#6a6e78",
               "inner": "#ffffff", "wood": "#c98a4b", "line": "#2c323c"},
    "professional": {"shirt": "#4d5562", "scarf": "#4d5562", "trousers": "#6a707a", "shoe": "#686c75",
                     "inner": "#f6f6f3", "collar": "#f6f6f3", "wood": "#975f3c", "line": "#262b33"},
}


def robe(c: PB.Ctx) -> None:
    """Robe front: a white shirt V at the throat, two white collar bands below it, the front fold to the hem."""
    r, st, v = c.r, c.style, c.view
    x0, x1, top, waist, hem = c.torso
    S = c.P["Sy"]
    pro, rnd = st == "professional", st == "rounded"
    smooth = st != "simple"
    if v == "side":  # a white sliver at the chest front, one band hanging from the throat, the front fold
        fx = x1 - (4.5 if rnd else 3.5 if st == "simple" else 4.0)
        depth = (waist - S) * 0.3
        y0 = S - 2 if not pro else S + 3
        w = 3.6 if rnd else (4.4 if st == "simple" else 2.4)
        r.poly([[fx - w, y0], [fx + 1.2, y0 - 0.5], [fx + 0.2, S + depth], [fx - w * 0.4, S + depth * 0.7]],
               "$inner", smooth=False, stroke="none")
        bw = 3.6 if rnd else (4.4 if st == "simple" else 2.4)
        by0 = S + depth * 0.55
        bl = (waist - S) * (0.3 if not pro else 0.24)
        r.poly([[fx - bw, by0], [fx + 0.6, by0], [fx + 0.4, by0 + bl], [fx - bw * 1.1, by0 + bl]], "$inner",
               smooth=False, stroke="none")
        return
    cx = c.head[0] + (2.0 if v == "three_quarter" else 0.0)
    half = (x1 - x0) / 2
    vw = half * (0.34 if rnd else 0.3)
    depth = (waist - S) * (0.3 if rnd else 0.34)
    ytop = S - (5 if rnd else 4)
    r.poly([[cx - vw, ytop], [cx + vw, ytop], [cx, S + depth]], "$inner", smooth=False, stroke="none")
    if c.gender == "woman":
        r.poly(PB.ell(cx, ytop, vw * 0.62, 5.5 if not pro else 4.0, 0, 180, 7), "$skin", smooth=smooth,
               stroke="none")
    fw = 2.0 if rnd else (2.2 if st == "simple" else 1.2)
    r.poly([[cx - fw, S + depth - 1], [cx + fw, S + depth - 1], [cx + fw, hem - 2.5], [cx - fw, hem - 2.5]],
           "$shirt.shade", smooth=False, stroke="none")
    bw = {"rounded": 3.2, "simple": 4.4, "professional": 2.4}[st] * max(0.8, c.k)
    bl = (waist - S) * (0.32 if not pro else 0.26)
    gap = 0.6 if not pro else 0.4
    by0 = S + depth * 0.55
    for s in (-1, 1):
        a = cx + s * gap
        b = cx + s * (gap + bw)
        b2 = cx + s * (gap + bw * 1.18)
        pts = [[a, by0], [b, by0], [b2, by0 + bl], [a, by0 + bl]]
        if rnd:
            r.poly(PB.even(PB.chamfer(pts, 1.4), 1.6), "$inner", smooth=True, stroke="none")
        else:
            r.poly(pts, "$inner", smooth=False, stroke="none")
    if pro:
        for s in (-1, 1):
            sx = cx + s * half * 0.62
            r.poly([[sx - 0.6, S + 2], [sx + 0.6, S + 2], [sx + 0.6 + s * 0.6, waist - 6], [sx - 0.6 + s * 0.6, waist - 6]],
                   "$shirt.shade", smooth=False, stroke="none")


GAVEL = {
    "rounded": (2.0, 2.6, 1.25, 0.62),
    "simple": (2.6, 3.2, 1.7, 0.6),
    "professional": (3.6, 4.2, 1.7, 0.5),
}


def gavel(c: PB.Ctx) -> None:
    """A wooden gavel hanging from the fist: the handle straight down, the barrel head across its end (lying
    forward-back in the side view, across in the facing views), two darker bands round the barrel."""
    r, st, v = c.r, c.style, c.view
    hx, hy, hr = c.hand
    rnd, pro = st == "rounded", st == "professional"
    kl, kw, kh, kt = GAVEL[st]
    ht = max(hr * kt * 2, 5.0 if not pro else 3.0)
    hl = hr * kl
    y0 = hy - hr * 0.4
    y1 = hy + hr + hl
    hw = hr * kw * (0.8 if v == "three_quarter" else 1.0) / 2
    hh = hr * kh / 2
    cx = hx
    if v == "front":  # hang a touch outward, clear of the robe
        cx += -1.5 if hx < 0 else 1.5
    handle = [[cx - ht / 2, y0], [cx + ht / 2, y0], [cx + ht / 2 * 0.85, y1], [cx - ht / 2 * 0.85, y1]]
    head = [[cx - hw, y1 - hh], [cx + hw, y1 - hh], [cx + hw, y1 + hh], [cx - hw, y1 + hh]]
    if rnd:
        r.poly(PB.even(PB.chamfer(handle, 2.0), 2.0), "$wood", smooth=True)
        r.poly(PB.even(PB.chamfer(head, hh * 0.7), 2.4), "$wood", smooth=True)
    elif st == "simple":
        r.poly(PB.chamfer(handle, 1.0), "$wood")
        r.poly(PB.chamfer(head, 1.6), "$wood")
    else:
        r.poly(PB.chamfer(handle, 0.6), "$wood", smooth=False)
        r.poly(PB.chamfer(head, hh * 0.45), "$wood", smooth=False)
    bw = max(hw * 0.14, 4.2 if not pro else 2.4)
    ins = 1.6 if rnd else (0.9 if pro else 0.6)
    for s in (-1, 1):
        bx = cx + s * hw * 0.55
        r.poly([[bx - bw / 2, y1 - hh + ins], [bx + bw / 2, y1 - hh + ins], [bx + bw / 2, y1 + hh - ins],
                [bx - bw / 2, y1 + hh - ins]], "$wood.shade", smooth=False, stroke="none")
    if st == "simple":
        r.poly([[cx - hw + 2, y1 + hh - 1.2], [cx + hw - 1.2, y1 - hh * 0.75], [cx + hw - 1.2, y1 + hh - 1.2]],
               "$wood.shade", stroke="none")
    if pro:
        r.poly([[cx - hw * 0.8, y1 - hh + 0.8], [cx + hw * 0.25, y1 - hh + 0.8], [cx + hw * 0.25, y1 - hh + 3.5],
                [cx - hw * 0.8, y1 - hh + 3.5]], "$wood.light", smooth=False, stroke="none")


def build(style: str):
    outfit = PB.Outfit(top="coat", sleeves="long", bottom="trousers", shoes="shoes", collar=False,
                       colours=dict(COLOURS[style]), details=robe, prop=gavel, prop_behind=True)
    r = PB.build(style, META, preset="adult", outfit=outfit)
    if style == "rounded":  # the robe hangs over the near leg (rounded's legs default over the top)
        for p in r.data["parts"]:
            if p["id"] in ("leg_upper_r", "leg_lower_r", "foot_r"):
                p["z"] = {"leg_upper_r": 1.0, "leg_lower_r": 1.1, "foot_r": 1.2}[p["id"]]
    r.data["description"] += " Black (slate) judicial robe with white collar bands; a wooden gavel in the near hand."
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "_scratch", "assets", "U23g",
                                                                "batch8", "judge"))


if __name__ == "__main__":
    sys.exit(main())
