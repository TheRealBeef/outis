#!/usr/bin/env python3
""""police officer" in every style (rounded, simple, professional) on the shared person body.

The body, head, hair, face, proportions and the gender / hair_style / skin_tone / beard variants come from
``_person_base.py``; this role adds the uniform: a blue shirt with a gold chest badge, a dark belt with a buckle
(and a dark tie in the facing views of the person / man cut), navy trousers, black shoes and a navy peaked cap
with a black visor and a gold cap badge (headwear; variant headwear none). The headscarf variant takes the uniform
navy. Hair defaults to cropped so it sits under the cap. No held prop (hands stay free for every motion).

    python scripts/dev/assets/items/police_officer.py                         # check sheets (no save)
    python scripts/dev/assets/items/police_officer.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/police_officer.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="police_officer", name="police officer", emoji="1F46E", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=172, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["police", "police officer", "officer", "cop", "law", "job", "people", "character"],
            aliases=["police", "cop", "officer"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#3d8bff", "trousers": "#3358b0", "scarf": "#3358b0", "shoe": "#6a6e78",
                "badge": "#ffd23f", "line": "#143468"},
    "simple": {"shirt": "#3d8bff", "trousers": "#3f5a96", "scarf": "#3f5a96", "shoe": "#6a6e78",
               "badge": "#ffd23f", "line": "#24467a"},
    "professional": {"shirt": "#4a86c8", "trousers": "#34466e", "scarf": "#34466e", "shoe": "#686c75",
                     "badge": "#e2b33c", "line": "#24395a", "collar": "#dfe9f5"},
}


def cap(c: PB.Ctx):
    """Peaked police cap: a crown wider at the top, a dark band, a black visor forward, a gold badge.
    Black pieces (band, visor face, belt) are stroke none in the eye ink (no new colour, no dark rim)."""
    cx, cy, rx, ry = c.head
    s, v = c.style, c.view
    side, front = v == "side", v == "front"
    b0 = cy - ry * {"rounded": 0.6, "simple": 0.5, "professional": 0.48}[s]
    b1 = b0 - ry * {"rounded": 0.2, "simple": 0.3, "professional": 0.22}[s]
    ct = cy - ry * {"rounded": 1.3, "simple": 1.3, "professional": 1.2}[s]
    if side:
        bx0, bx1 = cx - rx * 1.0, cx + rx * 0.98
        tx0, tx1 = cx - rx * 1.12, cx + rx * 1.22
    elif front:
        bx0, bx1 = cx - rx * 1.02, cx + rx * 1.02
        tx0, tx1 = cx - rx * 1.22, cx + rx * 1.22
    else:
        bx0, bx1 = cx - rx * 0.98, cx + rx * 1.02
        tx0, tx1 = cx - rx * 1.1, cx + rx * 1.28
    if side:
        vx0 = cx + rx * 0.45
        pts = [[vx0, b0 - ry * 0.12], [cx + rx * 1.0, b0 - ry * 0.12], [cx + rx * 1.5, b0 + ry * 0.06],
               [cx + rx * 1.42, b0 + ry * 0.16], [vx0, b0 + ry * 0.06]]
    elif front:
        pts = PB.ell(cx, b0 - ry * 0.06, rx * 0.95, ry * 0.26, 0, 180, 9)
        pts = [[cx + rx * 0.95, b0 - ry * 0.08]] + pts[1:-1] + [[cx - rx * 0.95, b0 - ry * 0.08]]
    else:
        pts = PB.ell(cx + rx * 0.35, b0 - ry * 0.06, rx * 0.95, ry * 0.24, 0, 180, 9)
        pts = [[cx + rx * 1.3, b0 - ry * 0.12]] + pts[1:-1] + [[cx - rx * 0.6, b0 - ry * 0.08]]
    visor = pts
    if s == "rounded":
        c.pen.shape([[bx0, b0], [tx0, ct + ry * 0.12], [tx0 + rx * 0.2, ct], [tx1 - rx * 0.2, ct],
                     [tx1, ct + ry * 0.12], [bx1, b0]], "$trousers")
    elif s == "simple":
        c.pen.shape([[bx0, b0], [tx0, ct + ry * 0.1], [tx0 + rx * 0.12, ct], [tx1 - rx * 0.12, ct],
                     [tx1, ct + ry * 0.1], [bx1, b0]], "$trousers")
        c.r.poly([[bx1 - rx * 0.55, b1], [tx1 - rx * 0.06, ct + ry * 0.2], [bx1 - rx * 0.02, b1]],
                 "$trousers.shade", stroke="none")
    else:
        c.pen.shape([[bx0, b0], [bx0 - rx * 0.03, b1], [tx0, ct + ry * 0.12], [tx0 + rx * 0.15, ct],
                     [tx1 - rx * 0.15, ct], [tx1, ct + ry * 0.12], [bx1 + rx * 0.03, b1], [bx1, b0]],
                    "$trousers", tight=True)
        c.r.poly([[tx0 + rx * 0.25, ct + ry * 0.07], [cx - rx * 0.05, ct + ry * 0.05], [cx - rx * 0.1, ct + ry * 0.2],
                  [tx0 + rx * 0.3, ct + ry * 0.22]], "$trousers.light", stroke="none")
    c.pen.shape(visor, "$trousers", tight=True)
    c.pen.shape(visor, "$eye", tight=True, stroke="none")
    inset = 1.2 if s == "professional" else 1.8
    c.r.poly([[bx0 + inset, b0 - inset * 0.6], [bx0 + inset * 0.6, b1], [bx1 - inset * 0.6, b1],
              [bx1 - inset, b0 - inset * 0.6]], "$eye", stroke="none", smooth=False)
    bh = ry * (0.34 if s != "professional" else 0.3)
    bw = bh * 0.8
    if side:
        bxc = cx + rx * 0.78
        bw *= 0.88
    elif front:
        bxc = cx
    else:
        bxc = cx + rx * 0.55
    by0 = b1 - bh * 0.85
    sh = [[bxc - bw / 2, by0], [bxc + bw / 2, by0], [bxc + bw / 2, by0 + bh * 0.55], [bxc, by0 + bh],
          [bxc - bw / 2, by0 + bh * 0.55]]
    c.r.poly(sh, "$badge", stroke="none", smooth=s == "rounded")


def uniform(c: PB.Ctx):
    """Chest badge (gold shield / star), belt with a buckle, a dark tie under the collar (facing views)."""
    x0, x1, top, waist, hem = c.torso
    w = x1 - x0
    s, v = c.style, c.view
    pro = s == "professional"
    by1 = min(hem, waist + 4) - (1.5 if not pro else 1.2)
    if s == "rounded":
        by1 = waist - 6 * max(0.8, c.k)
    bh = {"rounded": 6.0, "simple": 6.5, "professional": 4.0}[s] * max(0.8, c.k)
    ins = {"rounded": 3.0, "simple": 2.4, "professional": 1.6}[s]
    if s == "rounded":
        ins = w * 0.14
    c.r.poly([[x0 + ins, by1 - bh], [x1 - ins, by1 - bh], [x1 - ins, by1], [x0 + ins, by1]], "$eye",
             stroke="none", smooth=False)
    kx = {"side": x1 - w * 0.2, "front": (x0 + x1) / 2, "three_quarter": x0 + w * 0.58}[v]
    kw = bh * (0.6 if v == "side" else 0.85)
    c.r.poly([[kx - kw, by1 - bh + 0.8], [kx + kw, by1 - bh + 0.8], [kx + kw, by1 - 0.8], [kx - kw, by1 - 0.8]],
             "$badge", stroke="none", smooth=False)
    if v != "side" and c.gender != "woman" and s != "rounded":
        tx = {"front": (x0 + x1) / 2, "three_quarter": x0 + w * 0.58}[v]
        tw = {"simple": 3.6, "professional": 2.2}[s] * max(0.8, c.k)
        ty0, ty1 = top + (3 if pro else 3.5), top + (waist - top) * 0.62
        c.r.poly([[tx - tw * 0.6, ty0], [tx + tw * 0.6, ty0], [tx + tw, ty1 - tw], [tx, ty1], [tx - tw, ty1 - tw]],
                 "$trousers", stroke="none", smooth=False)
    bxc = {"side": x1 - w * 0.3, "front": x0 + w * 0.72, "three_quarter": x0 + w * 0.82}[v]
    if s == "rounded":
        bxc = {"side": x1 - w * 0.34, "front": x0 + w * 0.7, "three_quarter": x0 + w * 0.76}[v]
    by = top + (waist - top) * (0.3 if s != "rounded" else 0.36)
    sz = {"rounded": 5.0, "simple": 4.6, "professional": 3.2}[s] * max(0.8, c.k)
    bw = sz * (0.7 if v == "side" else 1.0)
    if s == "rounded":
        c.r.poly([[bxc - bw, by - sz], [bxc + bw, by - sz], [bxc + bw, by + sz * 0.2], [bxc, by + sz],
                  [bxc - bw, by + sz * 0.2]], "$badge", stroke="none", smooth=True)
    else:
        c.r.poly([[bxc - bw, by - sz], [bxc, by - sz * 1.25], [bxc + bw, by - sz], [bxc + bw, by + sz * 0.25],
                  [bxc, by + sz], [bxc - bw, by + sz * 0.25]], "$badge", stroke="none", smooth=False)
    if pro:
        if v != "side":
            px = {"front": x0 + w * 0.28, "three_quarter": x0 + w * 0.36}[v]
            pw = w * (0.12 if v == "front" else 0.1)
            py = top + (waist - top) * 0.26
            c.r.poly([[px - pw, py], [px + pw, py], [px + pw, py + 1.6], [px - pw, py + 1.6]], "$shirt.shade",
                     stroke="none", smooth=False)


OUTFIT = PB.Outfit(top="shirt", sleeves="", bottom="trousers", shoes="shoes", details=uniform, headwear=cap)


def build(style: str):
    return PB.build(style, META, preset="adult", outfit=OUTFIT, hair="cropped", colours=COLOURS[style])


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
