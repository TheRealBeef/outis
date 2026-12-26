#!/usr/bin/env python3
""""cook" in every style (rounded, simple, professional) on the shared person body.

The body, head, hair, face, proportions and the gender / hair_style / skin_tone / beard variants come from
``_person_base.py``; this role adds the outfit: a white double-breasted chef's jacket (two button rows), a red
neckerchief, light grey trousers, dark clogs, a white toque (headwear; variant headwear none) and a frying pan held in
the near hand (prop on hand_r). Hair defaults to cropped so it sits under the toque.

    python scripts/dev/assets/items/cook.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/cook.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/cook.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="cook", name="cook", emoji="1F9D1 200D 1F373", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=172, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["cook", "chef", "kitchen", "food", "job", "people", "character"], aliases=["chef"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#ffffff", "trousers": "#9aa1ab", "shoe": "#6a6f7a", "scarf": "#e8443a", "line": "#2f3440"},
    "simple": {"shirt": "#ffffff", "trousers": "#9aa1ab", "shoe": "#6a6f7a", "scarf": "#e8443a", "line": "#4a505c"},
    "professional": {"shirt": "#f6f6f3", "trousers": "#979ca5", "shoe": "#6b7079", "scarf": "#c94a3f",
                     "line": "#3a3f48"},
}


def toque(c: PB.Ctx):
    """Chef's toque: a band round the head top plus a puffed crown, all in the jacket white. Kept short (the
    head-share check counts headwear in the height)."""
    cx, cy, rx, ry = c.head
    side = c.view == "side"
    hw = rx * (1.02 if c.view == "front" else 0.98)
    bx = cx - (rx * 0.12 if side else rx * 0.05 if c.view == "three_quarter" else 0)
    b0, b1 = cy - ry * 0.42, cy - ry * 1.0
    if c.style == "rounded":
        for dx, dy, rr in ((-0.55, 0.22, 0.5), (0.55, 0.22, 0.5), (0.0, 0.47, 0.58)):
            c.r.ellipse(bx + dx * hw, b1 - dy * ry, rr * ry * 1.05, rr * ry, "$shirt")
        c.pen.shape([[bx - hw, b0], [bx - hw * 0.98, b1 + 1], [bx + hw * 0.98, b1 + 1], [bx + hw, b0]], "$shirt")
        c.r.ellipse(bx, b1 + 1, hw * 0.8, ry * 0.2, "$shirt", stroke="none")
        return
    if c.style == "simple":
        ch = ry * 0.85
        top = b1 - ch
        crown = [[bx - hw * 0.92, b1 + 3], [bx - hw * 1.2, b1 - ch * 0.55], [bx - hw * 0.95, top + ch * 0.12],
                 [bx - hw * 0.4, top], [bx + hw * 0.4, top], [bx + hw * 0.95, top + ch * 0.12],
                 [bx + hw * 1.2, b1 - ch * 0.55], [bx + hw * 0.92, b1 + 3]]
        c.pen.shape(crown, "$shirt")
        c.pen.shape([[bx - hw, b0], [bx - hw, b1], [bx + hw, b1], [bx + hw, b0]], "$shirt", tight=True)
        c.r.poly([[bx + hw * 0.35, b0 - 1], [bx + hw * 0.92, b1 + 1.5], [bx + hw * 0.92, b0 - 1]], "$shirt.shade",
                 stroke="none")
        return
    ch = ry * 1.15
    top = b1 - ch
    c.pen.shape([[bx - hw * 0.9, b1 + 1]] + PB.ell(bx - hw * 0.55, b1 - ch * 0.55, hw * 0.55, ch * 0.5, 180, 250, 5)
                + PB.ell(bx, top + ch * 0.32, hw * 0.75, ch * 0.32, 200, 340, 7)
                + PB.ell(bx + hw * 0.55, b1 - ch * 0.55, hw * 0.55, ch * 0.5, 290, 360, 5)
                + [[bx + hw * 0.9, b1 + 1]], "$shirt")
    for f in (-0.4, 0.0, 0.4):
        x = bx + f * hw
        c.r.poly([[x - 1.6, b1], [x - 1.3, top + ch * 0.38], [x + 1.3, top + ch * 0.38], [x + 1.6, b1]],
                 "$shirt.shade", stroke="none")
    c.pen.shape([[bx - hw, b0], [bx - hw, b1], [bx + hw, b1], [bx + hw, b0]], "$shirt", tight=True)
    c.r.poly([[bx + hw * 0.45, b0 - 0.5], [bx + hw * 0.92, b1 + 0.5], [bx + hw * 0.92, b0 - 0.5]], "$shirt.shade",
             stroke="none")
    c.r.poly([[bx - hw * 0.66, top + ch * 0.3], [bx - hw * 0.3, top + ch * 0.1], [bx - hw * 0.24, top + ch * 0.22],
              [bx - hw * 0.58, top + ch * 0.42]], "$shirt.light", stroke="none")


def jacket(c: PB.Ctx):
    """Double-breasted front: two rows of buttons + the red neckerchief knot at the throat."""
    x0, x1, top, waist, hem = c.torso
    w = x1 - x0
    s = c.style
    br = {"rounded": 2.6, "simple": 2.4, "professional": 1.5}[s] * max(0.8, c.k)
    if c.view == "side":
        cols = (x1 - w * 0.22,)
        kx, kw = x0 + w * 0.62, w * 0.15
    elif c.view == "three_quarter":
        cols = (x0 + w * 0.52, x0 + w * 0.78)
        kx, kw = x0 + w * 0.62, w * (0.2 if s == "rounded" else 0.15)
    else:
        cols = (x0 + w * 0.36, x0 + w * 0.64)
        kx, kw = (x0 + x1) / 2, w * (0.2 if s == "rounded" else 0.15)
    n = 3 if s != "rounded" else 2
    for i in range(n):
        y = top + (waist - top) * (0.34 + 0.27 * i) if s != "rounded" else top + (waist - top) * (0.4 + 0.34 * i)
        for x in cols:
            if s == "simple":
                c.r.poly([[x - br, y - br], [x + br, y - br], [x + br, y + br], [x - br, y + br]], "$shoe",
                         stroke="none")
            else:
                c.r.circle(x, y, br, "$shoe", stroke="none")
    ky = top + 2.5
    c.r.poly([[kx - kw, ky], [kx + kw, ky], [kx + kw * 0.5, ky + kw * 1.0], [kx, ky + kw * 1.5],
              [kx - kw * 0.5, ky + kw * 1.0]], "$scarf", smooth=s != "simple", stroke="none")


def pan(c: PB.Ctx):
    """Frying pan, one shape (pan + handle): handle in the fist, the pan seen a little from above, reaching
    forward (side / three-quarter) or out to the viewer's left (front: the near hand)."""
    x, y, hr = c.hand
    s = c.style
    d = 1 if c.view != "front" or x >= c.head[0] else -1
    k = {"rounded": (1.85, 1.9, 0.8), "simple": (2.6, 3.4, 0.8), "professional": (3.2, 3.4, 0.55)}[s]
    prx = hr * k[0] * (0.85 if c.view == "three_quarter" else 1)
    pry = prx * 0.42
    hl = hr * k[1]
    ht = max(hr * k[2] * 2, 5.2 if s != "professional" else 3.2)
    yy = y
    xa = x - d * hr * 0.7
    pcx = x + d * (hl + prx * 0.92)
    dl = math.degrees(math.asin(min(0.95, ht / 2 / pry)))
    n = 10 if s == "simple" else 22
    arc = PB.ell(0, 0, prx, pry, 180 + dl, 540 - dl, n)
    pts = [[xa, yy - ht / 2]] + [[pcx + d * px, yy + py] for px, py in arc] + [[xa, yy + ht / 2]]
    if s == "simple":
        c.r.poly(PB.chamfer(pts, 1.6), "$shoe")
    else:
        c.pen.shape(pts, "$shoe")
    ix, iy = prx * 0.8, pry * 0.68
    inner = [[pcx + px, yy + py - pry * 0.08] for px, py in PB.ell(0, 0, ix, iy, 0, 360, n)][:-1]
    if s == "simple":
        c.r.poly([[pcx - d * ix * 0.1, yy - pry * 0.9], [pcx + d * prx * 0.98, yy + pry * 0.2],
                  [pcx + d * prx * 0.6, yy + pry * 0.85], [pcx - d * ix * 0.1, yy + pry * 0.9]], "$shoe.shade",
                 stroke="none")
        return
    c.r.poly(inner, "$shoe.shade", smooth=True, stroke="none")
    if s == "professional":
        c.r.poly([[pcx - d * ix * 0.7, yy - iy * 0.35], [pcx - d * ix * 0.15, yy - iy * 0.95],
                  [pcx + d * ix * 0.1, yy - iy * 0.6], [pcx - d * ix * 0.55, yy - iy * 0.05]], "$shoe.light",
                 stroke="none")


OUTFIT = PB.Outfit(top="jacket", sleeves="long", bottom="trousers", shoes="shoes", details=jacket, headwear=toque,
                   prop=pan)


def build(style: str):
    r = PB.build(style, META, preset="adult", outfit=OUTFIT, hair="cropped", colours=COLOURS[style])
    if style == "professional":
        for p in r.data["parts"]:
            if p["id"] == "mouth":
                for d in [p.get("shapes") or []] + [(v or {}).get("shapes") or [] for v in (p.get("swaps") or {}).values()]:
                    for sh in d:
                        if sh.get("shape") == "line" and sh.get("width", 9) < 1.3:
                            sh["width"] = 1.3
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
