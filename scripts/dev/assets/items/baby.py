#!/usr/bin/env python3
""""baby" in every style (rounded, simple, professional) on the shared person body.

Body, head, face, proportions and variants come from ``_person_base.py`` (preset "baby"); this builder adds the
role: a one-piece romper (tee + shorts in one soft hue), a cream bib, cream booties, sparse cropped hair and a
toy rattle held in hand_r. Variants: gender person / man / woman, hair_style, skin_tone default + the 5 emoji
tones, headwear headscarf (all from the base; no beard on the young presets, gender also boy / girl); hair
colour = the catalogue hair param.

    python scripts/dev/assets/items/baby.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/baby.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/baby.py --style simple --save   # save when the self-check is clear
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="baby", name="baby", emoji="1F476", group="people_body", subgroup="person", kind="character",
            template="biped", size_cm=76, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["baby", "infant", "toddler", "people", "child", "character", "rattle"],
            aliases=["infant", "toddler"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#5ab4ff", "trousers": "#5ab4ff", "shoe": "#fff3dc", "bib": "#fff3dc",
                "line": "#163a66"},
    "simple": {"shirt": "#5ab4ff", "trousers": "#5ab4ff", "shoe": "#fff3dc", "bib": "#fff3dc",
               "line": "#2f6292"},
    "professional": {"shirt": "#6aa6d8", "trousers": "#6aa6d8", "shoe": "#f8efdc", "bib": "#f8efdc",
                     "line": "#2a4a6c"},
}


def bib(ctx):
    """A round cream bib under the chin (stroke none, inside the torso)."""
    x0, x1, top, waist, hem = ctx.torso
    w = x1 - x0
    h = (waist - top)
    if ctx.view == "side":
        cx, rx, top = x1 - w * 0.27, w * 0.15, top + h * 0.1
    elif ctx.view == "three_quarter":
        cx, rx = x0 + w * 0.6, w * 0.27
    else:
        cx, rx = (x0 + x1) / 2, w * 0.3
    ry = h * 0.36
    cy = top + ry * 0.55
    pts = PB.ell(cx, cy, rx, ry, 0, 180, 18)
    pts = [[cx + rx, top + 1.5]] + [list(p) for p in pts] + [[cx - rx, top + 1.5]]
    ctx.r.poly(pts, "$bib", smooth=ctx.style != "simple", stroke="none")


def rattle(ctx):
    """A toy rattle held in the fist: one hull (handle + ball) in the scarf hue, a cream handle laid on, tilted
    away from the body in the front views so it never closes a gap against the arm."""
    x, y, hr = ctx.hand
    hr = max(hr, 4.0)
    hw = hr * 0.42
    rb = hr * 1.25
    ln = hr * 1.9
    # drawn on the hanging bind-pose hand: the handle sticks out forward from the fist (the idle's elbow bend
    # lifts it to forward-up); front view: out to the side, away from the body
    tilt = {"side": 72, "three_quarter": 62, "front": 0}[ctx.view]
    if ctx.view == "front":
        x0, x1 = ctx.torso[0], ctx.torso[1]
        tilt = (-12 if ctx.style == "rounded" else -55) * (1 if x < (x0 + x1) / 2 else -1)
    a = math.radians(tilt)
    ux, uy = math.sin(a), -math.cos(a)
    nx, ny = -uy, ux

    def at(u, v):
        return [x + ux * u + nx * v, y + uy * u + ny * v]

    bc = ln + rb * 0.75
    d = math.degrees(math.asin(min(0.95, hw / rb)))
    n = 22 if ctx.style != "simple" else 9
    hull = [at(-hr * 0.5, hw)]
    for i in range(n + 1):
        t = math.radians(d + (360 - 2 * d) * i / n)
        hull.append(at(bc - rb * math.cos(t), rb * math.sin(t)))
    hull.append(at(-hr * 0.5, -hw))
    if ctx.style == "simple":
        ctx.r.poly(PB.chamfer(hull, 1.5), "$scarf")
    elif ctx.style == "rounded":
        ctx.r.poly(PB.even(hull, 2.5), "$scarf", smooth=True)
    else:
        ctx.r.poly(hull, "$scarf", smooth=True)
    ih = hw * 0.45
    ctx.r.poly([at(-hr * 0.3, ih), at(ln + rb * 0.05, ih), at(ln + rb * 0.05, -ih), at(-hr * 0.3, -ih)], "$shoe",
               stroke="none")
    if ctx.style == "professional":
        gx, gy = at(bc + rb * 0.35, rb * 0.35)
        ctx.r.ellipse(gx, gy, rb * 0.34, rb * 0.15, "#ffffff", rotate=-40 + tilt, stroke="none")


def build(style: str):
    outfit = PB.Outfit(top="tee", sleeves="short", bottom="shorts", shoes="shoes", colours=COLOURS[style],
                       details=bib, prop=rattle, prop_behind=True)
    return PB.build(style, META, preset="baby", outfit=outfit, hair="cropped")


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
