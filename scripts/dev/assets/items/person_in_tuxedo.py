#!/usr/bin/env python3
""""person in tuxedo" in every style (rounded, simple, professional) on the shared person body.

Body, head, hair, face, variants and joints come from ``_person_base.py`` (preset "adult"); this item adds the
outfit: a dinner jacket to the hip (slate, so the outline reads on the dark theme) with darker satin lapels, a white
dress shirt with studs, a black bow tie, one jacket button, a white pocket square (facing views; rounded's arms cover it, so it has none), matching trousers
and black shoes. Every gender wears the same tuxedo. No headwear, no prop: the hands stay free.

    python scripts/dev/assets/items/person_in_tuxedo.py --variants              # sheets + variant grids, no save
    python scripts/dev/assets/items/person_in_tuxedo.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402
from outis_anim import clip, split_pieces  # noqa: E402

META = dict(id="person_in_tuxedo", name="person in tuxedo", emoji="1F935", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=172, plan="upright", drawn="side",
            main="shirt", tier=2,
            tags=["tuxedo", "groom", "wedding", "formal", "black tie", "dinner jacket", "bow tie", "suit", "gala",
                  "people", "role", "character"],
            aliases=["tuxedo", "groom", "man_in_tuxedo", "woman_in_tuxedo"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#606877", "trousers": "#606877", "shoe": "#606877", "satin": "#272b33",
                "linen": "#ffffff", "scarf": "#606877", "line": "#1f242c"},
    "simple": {"shirt": "#5e6777", "trousers": "#5e6777", "shoe": "#5e6777", "satin": "#2b303a",
               "linen": "#ffffff", "scarf": "#939ba8", "line": "#2c323c"},
    "professional": {"shirt": "#5e6675", "trousers": "#5e6675", "shoe": "#5e6675", "satin": "#23272f",
                     "linen": "#f6f6f3", "collar": "#f6f6f3", "scarf": "#8b929d", "line": "#262b33"},
}
# half width and half height of the bow tie, the knot's half width, stud radius
BOW = {"rounded": (9.5, 5.4, 2.5, 2.4), "simple": (8.6, 5.0, 2.4, 2.4), "professional": (7.0, 3.7, 1.6, 1.15)}


def flat(c: PB.Ctx, pts, fill: str) -> None:
    """A stroke-none marking; rounded's turned view cuts it at the jacket's round shoulder line."""
    if c.style == "rounded" and c.view == "three_quarter":
        x0, x1, _top, waist, _hem = c.torso
        rad = ((x1 - x0) / 2 - 2) * {"man": 1.2, "woman": 0.86}.get(c.gender, 1.0) - 1
        cx = (x0 + x1) / 2 + 1
        window = PB.ell(cx, c.P["Sy"], rad, rad, 180, 360, 13) + [[cx + rad, waist], [cx - rad, waist]]
        for piece in split_pieces(clip(pts, window)):
            c.r.poly(piece, fill, smooth=False, stroke="none")
        return
    c.r.poly(pts, fill, smooth=False, stroke="none")


def bow(c: PB.Ctx, x: float, y: float, near: float = 1.0, far: float = 1.0) -> None:
    """Bow tie: two wings pinched into a knot; ``far`` / ``near`` = the left / right wing's share of the width."""
    w, h, kw, _ = BOW[c.style]
    lf, rt = w * far, w * near
    flat(c, [[x, y - h * 0.4], [x + rt * 0.85, y - h], [x + rt, y - h * 0.6], [x + rt, y + h * 0.6],
             [x + rt * 0.85, y + h], [x, y + h * 0.4], [x - lf * 0.85, y + h], [x - lf, y + h * 0.6],
             [x - lf, y - h * 0.6], [x - lf * 0.85, y - h]], "$satin")
    flat(c, PB.chamfer([[x - kw, y - h * 0.55], [x + kw, y - h * 0.55], [x + kw, y + h * 0.55],
                        [x - kw, y + h * 0.55]], 0.8), "$shirt")


def tuxedo(c: PB.Ctx) -> None:
    """White shirt front between satin lapels, bow tie, studs, a jacket button and a pocket square."""
    st, v = c.style, c.view
    x0, x1, top, waist, hem = c.torso
    rnd, pro = st == "rounded", st == "professional"
    S = c.P["Sy"]
    _w, bh, _k, stud = BOW[st]
    chin = c.head[1] + c.head[3]
    vtop = chin - 1.5 if rnd else S - 4.2
    by = chin + bh + 0.6 if rnd else S + bh * 0.35
    end = vtop + (waist - vtop) * (0.78 if rnd else 0.72)
    if v == "side" and pro:  # the opening starts at the throat and follows the chest down to the button
        h = x1 - 2
        flat(c, [[4.5, S - 3.6], [h - 3, S], [h + 0.4, S + 14], [h - 1.2, end + 2], [h - 4.5, end - 5],
                 [6.5, S + 15]], "$satin")
        flat(c, [[7.5, S - 3.2], [h * 0.55, S - 1.6], [h - 0.8, S + 6], [h + 0.6, S + 14], [h - 0.8, end - 1],
                 [12.5, S + 13]], "$linen")
        bow(c, 11.5, S + 1.6, near=0.45, far=0.75)
        return
    if v == "side" and rnd:  # a broad shirt front up to the chest's edge, the bow standing out under the chin
        e = x1 - 0.6
        flat(c, [[e - 15, vtop + 2], [e - 9, vtop], [e, end + 3], [e - 3, end + 4], [e - 13, vtop + (end - vtop) * 0.5]],
             "$satin")
        flat(c, [[e - 10.5, vtop], [e - 5, vtop], [e - 2, vtop + 4], [e, vtop + (end - vtop) * 0.45], [e, end - 1],
                 [e - 3, end - 2]], "$linen")
        bow(c, e - 5, by + 1.5, near=0.5, far=0.8)
        return
    if v == "side":
        fx = x1 - 4.0
        w = 5.6
        y0 = vtop
        lw = 4.6
        flat(c, [[fx - w - lw * 0.6, y0 + 1], [fx - w + 1, y0], [fx + 1.4, end], [fx - 1.6, end],
                 [fx - w - lw, y0 + (end - y0) * 0.4]], "$satin")
        flat(c, [[fx - w, y0], [fx - 0.5, y0], [fx + 1.6, y0 + (end - y0) * 0.35], [fx + 1.4, end - 2]], "$linen")
        bow(c, fx - 0.5, by, near=0.32, far=0.75)
        return
    cx = c.head[0] + (1.0 if v == "three_quarter" else 0.0)
    if rnd and v == "three_quarter":  # turned: the opening sits past the near arm
        cx += 6.0
    half = (x1 - x0) / 2
    tq = (0.7 if rnd else 0.88) if v == "three_quarter" else 1.0
    nw = half * (0.46 if rnd else 0.36) * tq
    lw = half * (0.24 if rnd else 0.2)
    mid = vtop + (end - vtop) * 0.42
    for s in (-1, 1):
        flat(c, [[cx + s * nw * 0.7, vtop], [cx + s * (nw + lw * 0.5), vtop + 0.6], [cx + s * (nw + lw), mid],
                 [cx + s * 1.2, end + 2.5], [cx, end + 2.5], [cx, end - 6]], "$satin")
    flat(c, [[cx - nw, vtop], [cx + nw, vtop], [cx + nw * 0.62, mid], [cx, end - 1], [cx - nw * 0.62, mid]], "$linen")
    bow(c, cx, by)
    for t in ((0.5,) if rnd else (0.38, 0.62)):
        c.r.circle(cx, by + bh + (end - by - bh) * t, stud, "$satin", stroke="none")
    c.r.circle(cx, end + (hem - end) * 0.3, stud * 1.2, "$satin", stroke="none")
    if rnd:  # the round arms cover the chest pocket: no square
        return
    px = cx + half * 0.62 * tq
    pw = {"simple": 4.4, "professional": 3.4}[st]
    py = mid + 2.0
    flat(c, [[px - pw, py], [px - pw * 0.4, py - pw * 1.1], [px + pw * 0.2, py - pw * 0.4], [px + pw, py - pw],
             [px + pw, py + pw * 0.4], [px - pw, py + pw * 0.4]], "$linen")


def build(style: str):
    outfit = PB.Outfit(top="jacket", sleeves="long", bottom="trousers", shoes="shoes", collar=False,
                       colours=dict(COLOURS[style]), details=tuxedo)
    r = PB.build(style, META, preset="adult", outfit=outfit,
                 props={"arm_x": -5} if style == "rounded" else None)  # the arm hangs behind the shirt front
    r.data["description"] += (" Black (slate) dinner jacket with satin lapels, white dress shirt, black bow tie, "
                              + ("" if style == "rounded" else "white pocket square, ") + "hands free.")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots",
                                                                "night", "I2", "person_in_tuxedo"))


if __name__ == "__main__":
    sys.exit(main())
