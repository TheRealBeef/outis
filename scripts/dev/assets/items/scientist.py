#!/usr/bin/env python3
""""scientist" in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this role adds the outfit and props: a knee-length white lab coat open at the front over a blue
shirt (breast pocket with a pen), safety goggles pushed up on the forehead (headwear: variant "none" = bare head),
and a glass flask of green liquid held in the near hand (prop on hand_r, the fist round its neck).

    python scripts/dev/assets/items/scientist.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/scientist.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/scientist.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="scientist", name="scientist", emoji="1F9D1 200D 1F52C", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=172, plan="upright", drawn="side",
            main="shirt", tier=1,
            tags=["scientist", "lab", "laboratory", "chemist", "researcher", "science", "flask", "lab coat",
                  "people", "role", "character"],
            aliases=["chemist", "researcher", "lab technician"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#ffffff", "inner": "#3d6fd8", "liquid": "#5cc46a", "scarf": "#5cc46a",
                "glass": "#bfe3ff", "line": "#2b2118"},
    "simple": {"shirt": "#f7f8fa", "trousers": "#3d8bff", "inner": "#3d8bff", "liquid": "#5cc46a",
               "scarf": "#5cc46a", "glass": "#cfe8f7", "line": "#4a5260"},
    "professional": {"shirt": "#f4f6f8", "inner": "#3a7cc4", "collar": "#3a7cc4", "liquid": "#4e9a58",
                     "scarf": "#4e9a58", "glass": "#d6e9f2", "line": "#3a4250"},
}
FLASK_H = {"rounded": 31, "simple": 28, "professional": 26}


def coat_details(c: PB.Ctx) -> None:
    """Lab coat front: the open V over the shirt with lapels, a breast pocket with a pen (stroke none)."""
    r, st, v = c.r, c.style, c.view
    x0, x1, top, waist, hem = c.torso
    S = c.P["Sy"]
    pro, rnd = st == "professional", st == "rounded"
    smooth = st != "simple"
    if v == "side":
        fx = x1 - (4.5 if rnd else 3.5 if st == "simple" else 4.5)
        depth = (waist - S) * 0.42
        y0 = S - 2 if not pro else S + 4
        w = 3.6 if rnd else (3.0 if st == "simple" else 2.2)
        r.poly([[fx - w, y0], [fx + 1.2, y0 - 0.5], [fx + 0.2, S + depth], [fx - w * 0.4, S + depth * 0.7]],
               "$inner", smooth=False, stroke="none")
        px = x1 - (12 if rnd else 10 if st == "simple" else 11)
        py = S + (waist - S) * 0.3
        pw, ph = (8, 7) if rnd else ((7, 7) if st == "simple" else (5.5, 5.5))
        r.poly([[px, py - ph * 0.6], [px + 1.6 if pro else px + 2.2, py - ph * 0.6 - (3 if pro else 4.5)],
                [px + (3.4 if pro else 4.6), py - ph * 0.6 - (3 if pro else 4.5)], [px + (3.4 if pro else 4.6), py]],
               "$liquid", smooth=False, stroke="none")
        r.poly([[px - pw / 2, py - ph * 0.6], [px + pw / 2 + 1.5, py - ph * 0.6], [px + pw / 2 + 1.5, py + ph * 0.5],
                [px - pw / 2, py + ph * 0.5]], "$shirt.shade", smooth=False, stroke="none")
        return
    o = 1.5 if v == "three_quarter" else 0.0
    cx = c.head[0] + (2.0 if v == "three_quarter" else 0.0)
    half = (x1 - x0) / 2
    vw = half * (0.42 if rnd else 0.36)
    depth = (waist - S) * (0.5 if rnd else 0.58)
    ytop = S - (5 if rnd else 4)
    r.poly([[cx - vw, ytop], [cx + vw, ytop], [cx, S + depth]], "$inner", smooth=False, stroke="none")
    if c.gender == "woman":
        r.poly(PB.ell(cx, ytop, vw * 0.62, 5.5 if not pro else 4.0, 0, 180, 7), "$skin", smooth=smooth,
               stroke="none")
    lw = 3.6 if rnd else (3.2 if st == "simple" else 2.4)
    for s in (-1, 1):
        r.poly([[cx + s * vw, ytop], [cx + s * (vw + lw), ytop + 1], [cx + s * lw * 0.3, S + depth + lw * 0.8],
                [cx, S + depth]], "$shirt.shade", smooth=False, stroke="none")
    if not rnd:
        r.poly([[cx - 0.8, S + depth], [cx + 0.8 + (0.6 if st == "simple" else 0), S + depth],
                [cx + 0.8 + (0.6 if st == "simple" else 0), hem - 2], [cx - 0.8, hem - 2]],
               "$shirt.shade", smooth=False, stroke="none")
        for i in range(2):
            by = S + depth + (hem - S - depth) * (0.22 + 0.3 * i)
            br = 1.9 if st == "simple" else 1.25
            r.ellipse(cx + 3.2 + (0.4 if st == "simple" else 0), by, br, br, "$shirt.shade", stroke="none")
    side = 1
    px = cx + side * (vw + (half - vw) * (0.35 if rnd or v == "three_quarter" else 0.5))
    py = S + (waist - S) * 0.32
    pw, ph = (7, 6.5) if rnd else ((8, 7) if st == "simple" else (6.5, 6))
    r.poly([[px - pw * 0.15, py - ph * 0.6], [px - pw * 0.15, py - ph * 0.6 - (4.5 if not pro else 3.5)],
            [px + pw * 0.15, py - ph * 0.6 - (4.5 if not pro else 3.5)], [px + pw * 0.15, py - ph * 0.6]],
           "$liquid", smooth=False, stroke="none")
    r.poly([[px - pw / 2, py - ph * 0.6], [px + pw / 2, py - ph * 0.6], [px + pw / 2, py + ph * 0.45],
            [px - pw / 2, py + ph * 0.45]], "$shirt.shade", smooth=False, stroke="none")


def goggles(c: PB.Ctx) -> None:
    """Safety goggles pushed up on the forehead: a strap round the head and the two lenses over the hairline."""
    r, st, v, pen = c.r, c.style, c.view, c.pen
    cx, cy, rx, ry = c.head
    pro = st == "professional"
    gy = cy - ry * 0.8
    sh = ry * (0.13 if pro else 0.15)
    lrx, lry = rx * (0.3 if pro else 0.32), ry * (0.25 if pro else 0.27)
    if v == "side":
        pen.shape([[cx - rx * 1.06, gy - sh * 0.9], [cx + rx * 0.55, gy - sh * 1.2], [cx + rx * 0.62, gy + sh * 0.9],
                   [cx - rx * 1.04, gy + sh * 1.1]], "$trousers", tight=True)
        lx = cx + rx * 0.62
        _lens(r, st, lx, gy, lrx * 0.62, lry, pen)
        return
    fc = cx + (rx * 0.22 if v == "three_quarter" else 0)
    w0, w1 = (rx * 1.06, rx * 1.06) if v == "front" else (rx * 0.92, rx * 1.02)
    pen.shape([[cx - w0, gy - sh], [cx + w1, gy - sh], [cx + w1, gy + sh], [cx - w0, gy + sh]], "$trousers",
              tight=True)
    gap = rx * 0.4 if v == "front" else rx * 0.36
    for s in (-1, 1):
        k = 1.0 if v == "front" else (1.0 if s > 0 else 0.78)
        _lens(r, st, fc + s * gap, gy, lrx * k, lry, pen)


def _lens(r, st, x, y, rx, ry, pen):
    """A goggle eyepiece: a strap-coloured frame round a pale lens (stroke none inside it)."""
    fr = 2.4 if st == "rounded" else (2.2 if st == "simple" else 1.3)
    if st == "simple":
        def octa(a, b):
            return [[x + a * dx, y + b * dy] for dx, dy in ((-0.6, -1), (0.6, -1), (1, -0.5), (1, 0.5), (0.6, 1),
                                                           (-0.6, 1), (-1, 0.5), (-1, -0.5))]
        r.poly(octa(rx + fr, ry + fr), "$trousers")
        r.poly(octa(rx, ry), "$glass", stroke="none")
        return
    r.ellipse(x, y, rx + fr, ry + fr, "$trousers")
    r.ellipse(x, y, rx, ry, "$glass", stroke="none")


def flask(c: PB.Ctx) -> None:
    """An Erlenmeyer flask held by its neck in the fist: rim above the hand, cone below, green liquid."""
    r, st, v = c.r, c.style, c.view
    hx, hy, hr = c.hand
    H = FLASK_H[st]
    rnd, pro = st == "rounded", st == "professional"
    nw = H * (0.2 if not pro else 0.18)
    top = hy - hr - (2.5 if not pro else 1.8)
    nb = hy + hr + 1.0
    bot = top + H
    bw = H * (0.42 if not pro else 0.4)
    cx = hx
    if rnd and v == "front":  # rounded front: a slimmer flask hanging a little outward, clear of the coat
        cx += -3 if hx < 0 else 3
        bw *= 0.72
    if rnd:
        pts = [[cx - nw / 2 - 1.2, top], [cx + nw / 2 + 1.2, top], [cx + nw / 2, top + 2.5], [cx + nw / 2, nb],
               [cx + bw, bot - 4], [cx + bw - 1, bot], [cx - bw + 1, bot], [cx - bw, bot - 4], [cx - nw / 2, nb],
               [cx - nw / 2, top + 2.5]]
        r.poly(PB.even(PB.chamfer(pts, 2.5), 2.5), "$glass", smooth=True)
    elif st == "simple":
        pts = [[cx - nw / 2 - 1.2, top], [cx + nw / 2 + 1.2, top], [cx + nw / 2, top + 2.5], [cx + nw / 2, nb],
               [cx + bw, bot], [cx - bw, bot], [cx - nw / 2, nb], [cx - nw / 2, top + 2.5]]
        r.poly(PB.chamfer(pts, 1.4), "$glass")
    else:
        pts = [[cx - nw / 2 - 1.0, top], [cx + nw / 2 + 1.0, top], [cx + nw / 2, top + 1.8], [cx + nw / 2, nb],
               [cx + bw, bot - 2], [cx + bw - 0.8, bot], [cx - bw + 0.8, bot], [cx - bw, bot - 2], [cx - nw / 2, nb],
               [cx - nw / 2, top + 1.8]]
        r.poly(PB.chamfer(pts, 0.8), "$glass", smooth=False)
    ly = nb + (bot - nb) * 0.38
    t = (ly - nb) / (bot - nb)
    lw_ = nw / 2 + (bw - nw / 2) * t
    ins = 2.2 if rnd else (1.8 if st == "simple" else 1.1)
    liq = [[cx - lw_ + ins, ly], [cx + lw_ - ins, ly], [cx + bw - ins * 1.3, bot - ins], [cx - bw + ins * 1.3, bot - ins]]
    r.poly(liq, "$liquid", stroke="none")
    if pro:
        r.poly([[cx - bw * 0.55, bot - 3], [cx - nw / 2 + 0.2, nb + 2], [cx - nw / 2 + 1.4, nb + 2.5],
                [cx - bw * 0.3, bot - 3]], "#ffffff", smooth=False, stroke="none")


def build(style: str):
    outfit = PB.Outfit(top="coat", sleeves="long", bottom="trousers", shoes="shoes", collar=False,
                       colours=dict(COLOURS[style]), details=coat_details, headwear=goggles, prop=flask,
                       prop_behind=True)
    r = PB.build(style, META, preset="adult", outfit=outfit)
    if style == "rounded":  # the coat hangs over the near leg (rounded's legs default over the top)
        rounded_coat_z(r)
    return r


def rounded_coat_z(r) -> None:
    """Rounded draws the near leg over the torso (z 15+); a knee-length coat must cover the thigh: legs under
    the spine part (z 2) in the side / three-quarter and front views (far leg stays behind)."""
    zs = {"leg_upper_r": 1.0, "leg_lower_r": 1.1, "foot_r": 1.2}
    for p in r.data["parts"]:
        if p["id"] in zs:
            p["z"] = zs[p["id"]]
    front = (r.data.get("views") or {}).get("front") or {}
    for pid, z in (("leg_upper_l", 1.0), ("leg_lower_l", 1.1), ("foot_l", 1.2)):
        if isinstance(front.get(pid), dict):
            front[pid]["z"] = z


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
