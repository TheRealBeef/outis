#!/usr/bin/env python3
""""singer" in every style (rounded, simple, professional) on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this role adds a purple stage jacket (to the hip, long sleeves) with a lapel V and gold
sequin dots, dark trousers, shoes and a handheld microphone (prop on hand_r: charcoal handle in the fist, silver
ball grille up and forward). States: ``rest`` (mic held low at the side) and ``sing`` (forearm raised, the mic's
ball at the mouth; the lip-sync / expressions still drive the rig's own mouth). Hair colour = the catalogue hair
param.

    python scripts/dev/assets/items/singer.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/singer.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/singer.py --style simple --save   # save when the self-check is clear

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

META = dict(id="singer", name="singer", emoji="1F9D1 200D 1F3A4", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=172, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["singer", "sing", "singing", "microphone", "mic", "music", "concert", "stage", "karaoke", "pop star",
                  "rock star", "people", "job"],
            aliases=["vocalist", "pop star", "rock star", "crooner"])
VIEWS = PB.VIEWS

# purple stage jacket (main), each style's ink from it; dark trousers; mic handle = the trouser charcoal,
# grille = silver; sparkles white (the catchlight's white: a gold slot would be the 11th colour); bow tie =
# eye ink
COLOURS = {
    "rounded": {"shirt": "#9b6bff", "line": "#2e1a66", "trousers": "#6b7380", "mic": "#b8c4d2"},
    "simple": {"shirt": "#9b6bff", "line": "#55389a", "trousers": "#6b7380", "mic": "#b8c4d2"},
    "professional": {"shirt": "#7b5ea8", "line": "#3a2a58", "trousers": "#646b78", "mic": "#c4cad1"},
}
SPARKLE = "#ffffff"
REST_DIR = {"side": -30.0, "three_quarter": -45.0, "front": -70.0}


def _sparkle(c: PB.Ctx, x, y, rad, crisp) -> None:
    """A four-point sparkle (white: the catchlight's colour, no extra slot)."""
    t = rad * (0.3 if crisp else 0.34)
    pts = [[x, y - rad], [x + t, y - t], [x + rad, y], [x + t, y + t], [x, y + rad], [x - t, y + t], [x - rad, y],
           [x - t, y - t]]
    c.r.poly(pts, SPARKLE, stroke="none", smooth=False)


def jacket(c: PB.Ctx) -> None:
    """Lapel V at the throat (shirt shade), a dark bow tie at the collar and a few white sparkles on the jacket."""
    x0, x1, top, waist, hem = c.torso
    w = x1 - x0
    s, v = c.style, c.view
    k = max(0.8, c.k)
    if v == "side":
        lx, lw = x1 - w * 0.22, w * 0.14
    elif v == "front":
        lx, lw = (x0 + x1) / 2, w * 0.16
    else:
        lx, lw = x0 + w * 0.6, w * 0.15
    ld = (waist - top) * (0.42 if s != "rounded" else 0.36)
    ty = top + (2.0 if s == "professional" else 3.0)
    c.r.poly([[lx - lw, ty], [lx + lw, ty], [lx, ty + ld]], "$shirt.shade", stroke="none", smooth=False)
    bw = {"rounded": 6.5, "simple": 6.0, "professional": 3.6}[s] * k
    bh = bw * 0.62
    by = ty + bh * (2.4 if s == "rounded" else 0.9)
    sm = s == "rounded"
    if v == "side":
        bx = x1 - w * 0.12
        c.r.poly([[bx - bw * 0.7, by - bh * 0.25], [bx, by - bh], [bx, by + bh], [bx - bw * 0.7, by + bh * 0.25]],
                 "$eye", stroke="none", smooth=False)
    else:
        sq = 1.0 if v == "front" else 0.8
        for d in (-1, 1):
            c.r.poly([[lx, by - bh * 0.25], [lx + d * bw * sq, by - bh], [lx + d * bw * sq, by + bh],
                      [lx, by + bh * 0.25]], "$eye", stroke="none", smooth=False)
        c.r.ellipse(lx, by, bh * 0.45 * sq, bh * 0.45, "$eye", stroke="none") if sm or s == "professional" else \
            c.r.poly([[lx - bh * 0.4, by - bh * 0.45], [lx + bh * 0.4, by - bh * 0.45], [lx + bh * 0.4, by + bh * 0.45],
                      [lx - bh * 0.4, by + bh * 0.45]], "$eye", stroke="none", smooth=False)
    rad = {"rounded": 5.0, "simple": 4.8, "professional": 3.2}[s] * k
    if v == "side":
        spots = ((0.38, 0.45), (0.62, 0.7), (0.3, 0.88))
    elif v == "front":
        spots = ((0.24, 0.45), (0.76, 0.6), (0.3, 0.82), (0.7, 0.92))
    else:
        spots = ((0.36, 0.5), (0.82, 0.62), (0.44, 0.86))
    if s == "rounded":
        spots = spots[:3] if v == "front" else spots[:2]
    for fx, fy in spots:
        _sparkle(c, x0 + w * fx, top + (waist - top) * fy, rad, s == "simple")


def _mic_pts(x, y, ang, L, hw0, hw1):
    """A tapered handle from (x, y) along ang: returns (handle polygon, tip point, unit dir, normal)."""
    ux, uy = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    nx, ny = -uy, ux
    a = (x - ux * L * 0.22, y - uy * L * 0.22)
    b = (x + ux * L, y + uy * L)
    pts = [[a[0] + nx * hw0, a[1] + ny * hw0], [b[0] + nx * hw1, b[1] + ny * hw1],
           [b[0] - nx * hw1, b[1] - ny * hw1], [a[0] - nx * hw0, a[1] - ny * hw0]]
    return pts, b, (ux, uy), (nx, ny)


def mic(c: PB.Ctx) -> None:
    """Handheld microphone: charcoal handle through the fist, silver collar, silver ball grille."""
    x, y, hr = c.hand
    s, v = c.style, c.view
    ang = REST_DIR[v]
    if v == "front" and x < c.head[0]:
        ang = -180 - ang
    k = {"rounded": 1.25, "simple": 1.3, "professional": 1.45}[s]
    L = hr * 2.4 * k
    hw0 = max(hr * 0.34 * k, 2.4 if s != "professional" else 1.6)
    hw1 = hw0 * 1.45
    br = hr * 0.95 * k
    pts, tip, (ux, uy), (nx, ny) = _mic_pts(x, y, ang, L, hw0, hw1)
    bx, by = tip[0] + ux * br * 0.75, tip[1] + uy * br * 0.75
    if s == "rounded":
        c.pen.shape(pts, "$trousers")
        c.r.circle(bx, by, br, "$trousers")
        c.r.circle(bx, by, br, "$mic", stroke="none")
        return
    if s == "simple":
        c.r.poly(PB.chamfer(pts, 1.2), "$trousers")
        ball = [[bx + br * math.cos(math.radians(22.5 + 45 * i)), by + br * math.sin(math.radians(22.5 + 45 * i))]
                for i in range(8)]
        c.r.poly(PB.chamfer(ball, 1.0), "$trousers")
        c.r.poly(PB.chamfer(ball, 1.0), "$mic", stroke="none")
        c.r.poly([[bx + br * 0.92, by - br * 0.38], [bx + br * 0.92, by + br * 0.38], [bx + br * 0.38, by + br * 0.92],
                  [bx - br * 0.38, by + br * 0.92]], "$mic.shade", stroke="none", smooth=False)
        return
    c.r.poly(PB.chamfer(pts, 0.8), "$trousers")
    c.r.circle(bx, by, br, "$trousers")
    c.r.circle(bx, by, br, "$mic", stroke="none")
    cw = hw1 * 0.98
    c.r.poly([[tip[0] + nx * cw - ux * br * 0.05, tip[1] + ny * cw - uy * br * 0.05],
              [tip[0] + nx * cw + ux * br * 0.3, tip[1] + ny * cw + uy * br * 0.3],
              [tip[0] - nx * cw + ux * br * 0.3, tip[1] - ny * cw + uy * br * 0.3],
              [tip[0] - nx * cw - ux * br * 0.05, tip[1] - ny * cw - uy * br * 0.05]], "$mic", stroke="none")
    c.r.poly(PB.ell(bx, by, br * 0.86, br * 0.86, 0, 120, 8) + [[bx + br * 0.2, by + br * 0.2]], "$mic.shade",
             stroke="none", smooth=False)
    c.r.poly([[bx - br * 0.62, by - br * 0.18], [bx - br * 0.32, by - br * 0.62], [bx - br * 0.16, by - br * 0.5],
              [bx - br * 0.46, by - br * 0.06]], "$mic.light", stroke="none", smooth=False)


OUTFIT = PB.Outfit(top="jacket", sleeves="long", bottom="trousers", shoes="shoes", details=jacket, prop=mic)

# sing (side view): upper arm forward, forearm folded up, mic turned so its ball sits at the mouth
# (arm_upper_r, arm_lower_r, mic) degrees; tried facing-view poses too, but the view checks refuse them (see
# build)
SING = (-30, -115, 40)
SING_PARTS = ("arm_upper_r", "arm_lower_r", "mic")


def _pose(angles):
    return {p: {"rotate": a} for p, a in zip(SING_PARTS, angles)}


def _rename(node, old, new):
    """Part id ``old`` -> ``new`` everywhere it is a key (views, states, variant swaps) or a part / parent id."""
    if isinstance(node, dict):
        for k in list(node):
            v = node.pop(k)
            node[new if k == old else k] = _rename(v, old, new)
        if node.get("id") == old and "joint" in node:
            node["id"] = new
        if node.get("parent") == old:
            node["parent"] = new
    elif isinstance(node, list):
        for i, v in enumerate(node):
            node[i] = _rename(v, old, new)
    return node


def build(style: str):
    r = PB.build(style, META, preset="adult", outfit=OUTFIT, colours=COLOURS[style])
    # the held mic is part "mic" (std prop), not "prop": the engine's held-prop keep-level would hold it at
    # its idle angle in the sing blend, so the blend would not end where sing drawn alone does
    for key in ("parts", "views", "variants"):
        _rename(r.data.get(key), "prop", "mic")
    r.state("rest", _pose((0, 0, 0)))
    r.state("sing", _pose(SING))
    for v in VIEWS:
        r.state(f"rest@{v}", {})
        r.state(f"sing@{v}", {})
    r.data["description"] = r.data["description"].replace(
        "variants gender", "states rest (mic held low) / sing (side view: mic up at the mouth); variants gender")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "_scratch", "assets", "U23g",
                                                                "batch8", "singer"))


if __name__ == "__main__":
    sys.exit(main())
