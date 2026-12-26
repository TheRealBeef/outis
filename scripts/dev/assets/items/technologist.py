#!/usr/bin/env python3
""""technologist" in every style (rounded, simple, professional).

The body, head, hair, face, proportions and variants come from ``_person_base.py`` (gender person / man / woman,
hair_style, skin_tone, beard, headwear headscarf; hair colour = the catalogue hair param). This role adds a purple
hoodie (long sleeves, drawstrings, a front pocket), jeans, a headset with a mic boom (headwear: none = bare head)
and a closed silver laptop held at the side in hand_r.

    python scripts/dev/assets/items/technologist.py                     # check sheets for every style (no save)
    python scripts/dev/assets/items/technologist.py --variants          # + variant grids (light + dark)
    python scripts/dev/assets/items/technologist.py --style simple --save

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402
from outis_anim import chord_split  # noqa: E402

META = dict(id="technologist", name="technologist", emoji="1F9D1 200D 1F4BB", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=172, plan="upright", drawn="side",
            main="shirt", tier=1,
            tags=["technologist", "developer", "programmer", "coder", "engineer", "it", "laptop", "people", "role"],
            aliases=["developer", "programmer", "coder"])

COLOURS = {
    "rounded": {"shirt": "#9b6bff", "trousers": "#3d6fd8", "laptop": "#b8c4d2", "line": "#45308a",
                "scarf": "#3d6fd8"},
    "simple": {"shirt": "#9b6bff", "trousers": "#6b7280", "laptop": "#b8c4d2", "line": "#4a2f8f"},
    "professional": {"shirt": "#7b5ea8", "trousers": "#4f6f99", "laptop": "#c4cad1", "line": "#33284a"},
}
LAPTOP_W = {"rounded": 0.7, "simple": 0.56, "professional": 0.42}


def hoodie(ctx: PB.Ctx) -> None:
    """Drawstrings at the neck, a kangaroo pocket low on the front (stroke none, inside the torso)."""
    r, st, v = ctx.r, ctx.style, ctx.view
    x0, x1, top, waist, hem = ctx.torso
    P = ctx.P
    hgt = waist - top
    if st == "rounded":
        cx = (x0 + x1) / 2 + (2 if v == "three_quarter" else 0)
        if v == "side":
            cx = x1 - 8 * ctx.k
            xs = (cx,)
        else:
            xs = (cx - 4.5 * ctx.k, cx + 4.5 * ctx.k)
        for x in xs:
            r.capsule([x, top + 4], [x, top + 4 + hgt * 0.42], 2.3, 2.3, "$laptop", stroke="none")
        return
    w = P["fw"] if v == "front" else P["tw"]
    cx = 0.0 if v == "front" else (1.5 if v == "three_quarter" else w * 0.25)
    if v == "side":
        sx = (x1 - (x1 - x0) * 0.2,)
    else:
        sx = (cx - w * 0.08, cx + w * 0.08)
    sw = 1.6 if st == "professional" else 2.3
    for x in sx:
        r.capsule([x, top + 3], [x - (0 if v == "front" else 0.5), top + 3 + hgt * 0.3], sw, sw * 0.9,
                  "$laptop", stroke="none")
    py0, py1 = waist - hgt * 0.36, waist - hgt * 0.06
    if v == "side":
        return
    else:
        half = w * (0.26 if v == "front" else 0.22)
        pts = [[cx - half * 0.72, py0], [cx + half * 0.72, py0], [cx + half, py1], [cx - half, py1]]
    if st == "simple":
        r.poly(PB.chamfer(pts, 1.6), "$shirt.shade", stroke="none")
    else:
        r.poly(PB.chamfer(pts, 1.4), "$shirt.shade", smooth=True, stroke="none")


def laptop(ctx: PB.Ctx) -> None:
    """A closed laptop gripped at its top edge, hanging at the side: the lid face on (front views too), a hinge
    edge along the top, the base edge as a band along the bottom, a small mark in the lid's middle."""
    r, st = ctx.r, ctx.style
    hx, hy, hr = ctx.hand
    P = ctx.P
    leg = P["Ay"] - P["Hy"]
    w = leg * LAPTOP_W[st]
    h = w * 0.68
    x, y = hx - w * 0.5, hy - hr * 0.55
    if ctx.view == "side":
        x = hx - w * 0.42
    elif ctx.view == "front" and st == "rounded":  # hangs outside the hand, clear of the thigh (gap check)
        x = hx - w + hr * 0.9
    if st == "rounded":
        r.rect(x, y, w, h, "$laptop", r=5)
        r.rect(x + 2.5, y + h - 6, w - 5, 3.6, "$laptop.shade", r=1.8, stroke="none")
        r.circle(x + w / 2, y + h * 0.42, 3.0, "$laptop.shade", stroke="none")
        return
    if st == "simple":
        pts = PB.chamfer([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], 2.0)
        r.poly(pts, "$laptop")
        lit, dark = chord_split(pts, (x + w * 0.35, y + h + 2), (x + w + 2, y + h * 0.3), least=4)
        if dark:
            r.poly(dark, "$laptop.shade", stroke="none")
        r.poly(PB.chamfer([[x + w / 2 - 3, y + h * 0.3], [x + w / 2 + 3, y + h * 0.3],
                           [x + w / 2 + 3, y + h * 0.3 + 6], [x + w / 2 - 3, y + h * 0.3 + 6]], 1.2),
               "$laptop.shade", stroke="none")
        return
    r.rect(x, y, w, h, "$laptop", r=2)
    r.rect(x + 1.2, y + h - 3.6, w - 2.4, 2.6, "$laptop.shade", r=1.0, stroke="none")
    r.poly([[x + 2.5, y + 2.4], [x + w * 0.45, y + 2.4], [x + w * 0.42, y + 5.0], [x + 2.5, y + 5.0]],
           "$laptop.light", stroke="none")
    r.circle(x + w / 2, y + h * 0.42, 2.2, "$laptop.shade", stroke="none")


def headset(ctx: PB.Ctx) -> None:
    """An over-ear headset with a mic boom (the role's head cue; was a hoodie + closed laptop only, read as
    generic): a band over the crown, the near ear cup, a thin boom to the mouth. Silver-shade grey (no new
    colour); the cup is the part's first shape."""
    cx, cy, rx, ry = ctx.head
    v, st, pen, r = ctx.view, ctx.style, ctx.pen, ctx.r
    bw = ry * {"rounded": 0.16, "simple": 0.15, "professional": 0.12}[st]
    cw, ch = rx * {"rounded": 0.3, "simple": 0.28, "professional": 0.24}[st], ry * 0.36
    boom = max(ry * 0.07, {"rounded": 2.2, "simple": 2.4, "professional": 1.4}[st])
    fill = "$laptop.shade"
    if v == "side":
        ex, ey = cx - rx * 0.12, cy + ry * 0.08
        cups = [(ex, ey)]
        top = cy - ry * {"rounded": 0.97, "simple": 1.02, "professional": 1.04}[st]
        band = [[ex - bw * 0.6, ey - ch * 0.6], [cx - rx * 0.3 - bw * 0.5, cy - ry * 0.5],
                [cx - rx * 0.24 - bw * 0.5, top], [cx - rx * 0.24 + bw * 0.5, top],
                [cx - rx * 0.3 + bw * 0.5, cy - ry * 0.5], [ex + bw * 0.6, ey - ch * 0.6]]
        mic = (cx + rx * 0.62, cy + ry * 0.5)
    elif v == "front":
        cups = [(cx - rx * 1.0, cy + ry * 0.1), (cx + rx * 1.0, cy + ry * 0.1)]
        outer = PB.ell(cx, cy - ry * 0.02, rx * 1.06 + bw, ry * 1.06 + bw, 180, 360, 15)
        inner = PB.ell(cx, cy - ry * 0.02, rx * 1.06, ry * 1.06, 360, 180, 15)
        band = outer + inner
        mic = (cx - rx * 0.28, cy + ry * 0.62)
    else:
        ex, ey = cx - rx * 0.42, cy + ry * 0.08
        cups = [(ex, ey)]
        band = [[ex - bw * 0.5, ey - ch * 0.5]] + PB.ell(cx + rx * 0.05, cy - ry * 0.02, rx * 0.98 + bw, ry * 1.06 + bw,
                                                           200, 300, 8) \
            + PB.ell(cx + rx * 0.05, cy - ry * 0.02, rx * 0.98, ry * 1.06, 300, 200, 8) + [[ex + bw * 0.5, ey - ch * 0.5]]
        mic = (cx + rx * 0.5, cy + ry * 0.6)
    pen.shape(band, fill)
    for x, y in cups:
        r.ellipse(x, y, cw, ch, fill)
    x0, y0 = cups[0]
    r.capsule([x0 + cw * 0.3, y0 + ch * 0.55], [mic[0], mic[1]], boom, boom, fill)
    r.circle(mic[0], mic[1], boom * 1.7, fill)


def build(style: str):
    outfit = PB.Outfit(top="jacket", sleeves="long", bottom="trousers", shoes="shoes",
                       colours=dict(COLOURS[style]), details=hoodie, prop=laptop, prop_behind=True,
                       collar=False, headwear=headset)
    return PB.build(style, META, preset="adult", outfit=outfit)


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
