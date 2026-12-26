#!/usr/bin/env python3
""""factory worker" in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headscarf variants come from
``_person_base.py``; this role adds the work gear: a blue boiler suit (coverall: top and trousers one blue, a zip
down the front, a chest pocket, a belt line), dark grey work boots, orange ear defenders (headwear: a band over the
head, a cup on each ear; variant headwear none = bare head) and a steel open-end wrench hanging from the near fist
(prop on hand_r, under the fist so the fingers wrap the handle).

    python scripts/dev/assets/items/factory_worker.py                         # check sheets for every style
    python scripts/dev/assets/items/factory_worker.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/factory_worker.py --style simple --save   # save when the self-check is clear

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
from outis_anim import thick  # noqa: E402

META = dict(id="factory_worker", name="factory worker", emoji="1F9D1 200D 1F3ED", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=172, plan="upright", drawn="side",
            main="shirt", tier=1,
            tags=["factory worker", "factory", "worker", "industrial", "assembly", "boiler suit", "coverall",
                  "ear defenders", "wrench", "people", "job", "role", "character"],
            aliases=["factory hand", "plant worker", "machinist", "assembly worker", "industrial worker"])
VIEWS = PB.VIEWS
OUT = os.path.join(PB.ROOT, "_scratch", "assets", "U23g", "batch8", "factory_worker")

COLOURS = {
    "rounded": {"shirt": "#3d8bff", "trousers": "#3d8bff", "shoe": "#6b717b", "muff": "#ff7a2e",
                "scarf": "#ff7a2e", "steel": "#b8c4d2", "line": "#143468"},
    "simple": {"shirt": "#3d8bff", "trousers": "#3d8bff", "shoe": "#6b717b", "muff": "#ff9a2e",
               "scarf": "#ff9a2e", "steel": "#b8c4d2", "line": "#1f4f99"},
    "professional": {"shirt": "#3a7cc4", "trousers": "#3a7cc4", "shoe": "#6b717b", "muff": "#d9843a",
                     "scarf": "#d9843a", "steel": "#c4cad1", "collar": "#3a7cc4", "line": "#203f63"},
}


def _bez(p0, p1, p2, n=9):
    return [[(1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]] for t in (i / (n - 1) for i in range(n))]


def _arc(cx, cy, rx, ry, a0, a1, n):
    return [[cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / (n - 1))),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / (n - 1)))] for i in range(n)]


def _shape(ctx, pts, fill, **kw):
    """The style's own way: rounded smooth blob, simple crisp facets, professional smooth contour."""
    if ctx.style == "simple":
        return ctx.r.poly(PB.chamfer(pts, 1.4), fill, **kw)
    if ctx.style == "rounded":
        return ctx.r.poly(PB.even(PB.chamfer(pts, 2.5), 2.2), fill, smooth=True, **kw)
    return ctx.r.poly(pts, fill, smooth=True, **kw)


def _band(ctx, line, w, fill):
    st = ctx.style
    pts = thick(line, w, join="mitre" if st == "simple" else "round")
    if st == "rounded":
        return ctx.r.poly(PB.even(pts, 2.2), fill, smooth=True)
    return ctx.r.poly(pts, fill, smooth=st == "professional")


# ── boiler suit front: zip, chest pocket, belt line (stroke none, inside the torso) ───

def suit(ctx):
    r, st, v = ctx.r, ctx.style, ctx.view
    x0, x1, top, waist, hem = ctx.torso
    rnd, pro = st == "rounded", st == "professional"
    S = top
    sh = "$shirt.shade"
    bh = {"rounded": 4.2, "simple": 4.6, "professional": 3.0}[st]
    ins = {"rounded": 3.4, "simple": 2.6, "professional": 1.4}[st]
    by = waist - bh - (1.5 if rnd else 2.0)
    if v == "side":
        r.poly([[x0 + ins, by], [x1 - ins, by], [x1 - ins, by + bh], [x0 + ins, by + bh]], sh, stroke="none")
        pw, ph = (9, 8) if rnd else ((8, 8) if st == "simple" else (6.5, 6.5))
        px = x1 - ins - pw - (2.5 if rnd else 2.0)
        py = S + (waist - S) * (0.24 if rnd else 0.2)
        r.poly([[px, py], [px + pw, py], [px + pw, py + ph], [px, py + ph]], sh, stroke="none")
        return
    c = ctx.head[0] + (2.0 if v == "three_quarter" else 0.0)
    w = (x1 - x0) / 2
    k = 0.84 if rnd else 0.9
    r.poly([[c - w * k + ins, by], [c + w * k - ins, by], [c + w * k - ins, by + bh], [c - w * k + ins, by + bh]],
           sh, stroke="none")
    zw = {"rounded": 1.6, "simple": 2.2, "professional": 0.9}[st]
    zt = S + (6 if rnd else 5 if st == "simple" else 4)
    r.poly([[c - zw, zt], [c + zw, zt], [c + zw, by], [c - zw, by]], sh, stroke="none")
    pw, ph = (8, 7.5) if rnd else ((8, 7.5) if st == "simple" else (6.5, 6))
    off = (w - zw) * (0.5 if v == "front" else 0.42)
    px = c - off - pw / 2
    py = S + (waist - S) * (0.24 if rnd else 0.2) + (2 if rnd else 0)
    r.poly([[px, py], [px + pw, py], [px + pw, py + ph], [px, py + ph]], sh, stroke="none")
    if pro:
        r.poly([[px, py + 2.0], [px + pw, py + 2.0], [px + pw, py + 2.8], [px, py + 2.8]], "$shirt.light",
               stroke="none")


# ── ear defenders: a band over the head, a cup on each ear ────────────────

def muffs(ctx):
    cx, cy, rx, ry = ctx.head
    st, v = ctx.style, ctx.view
    rnd, pro = st == "rounded", st == "professional"
    bw = rx * {"rounded": 0.2, "simple": 0.2, "professional": 0.19}[st]
    lift = ry * (1.1 if not pro else 1.08)
    crx, cry = rx * (0.3 if not pro else 0.26), ry * (0.36 if not pro else 0.32)
    cups = []
    if v == "side":
        ex, ey = cx - rx * 0.08, cy + ry * 0.08
        line = _bez((ex, ey - cry * 0.6), (ex + rx * 0.06, cy - ry * 0.7), (ex + rx * 0.1, cy - lift), 7)
        _band(ctx, line, bw, "$muff.shade" if not pro else "$muff")
        cups = [(ex, ey, crx, cry)]
    elif v == "front":
        line = _arc(cx, cy, rx * 1.04, lift, 200, 340, 13)
        _band(ctx, line, bw, "$muff")
        for s in (-1, 1):
            cups.append((cx + s * rx * 1.02, cy + ry * 0.08, crx * 0.78, cry))
    else:
        ex, ey = cx - rx * 0.62, cy + ry * 0.08
        line = _bez((ex + rx * 0.02, ey - cry * 0.6), (cx - rx * 0.2, cy - lift * 1.22), (cx + rx * 0.72, cy - ry * 0.82), 9)
        _band(ctx, line, bw, "$muff")
        cups = [(ex, ey, crx * 0.9, cry)]
    for x, y, a, b in cups:
        if st == "simple":
            pts = [[x - a, y - b * 0.7], [x - a * 0.6, y - b], [x + a * 0.6, y - b], [x + a, y - b * 0.7],
                   [x + a, y + b * 0.7], [x + a * 0.6, y + b], [x - a * 0.6, y + b], [x - a, y + b * 0.7]]
            ctx.r.poly(pts, "$muff")
            lit, dark = _chord(pts, x, y, a, b)
            if dark:
                ctx.r.poly(dark, "$muff.shade", stroke="none")
        else:
            ctx.r.ellipse(x, y, a, b, "$muff")
            if pro:
                ctx.r.ellipse(x + a * 0.3, y + b * 0.25, a * 0.55, b * 0.6, "$muff.shade", stroke="none")
                ctx.r.ellipse(x - a * 0.35, y - b * 0.45, a * 0.34, b * 0.24, "$muff.light", rotate=-30,
                              stroke="none")


def _chord(pts, x, y, a, b):
    from outis_anim import shade_split
    return shade_split(pts, (x + a * 1.2, y - b * 0.2), (x - a * 0.2, y + b * 1.2), least=3)


# ── wrench: an open-end spanner hanging from the fist, jaw down ───────────

WRENCH = {"rounded": (25, 4.2, 6.6), "simple": (29, 4.4, 6.8), "professional": (31, 3.4, 5.4)}


def wrench(ctx):
    r, st, v = ctx.r, ctx.style, ctx.view
    hx, hy, hr = ctx.hand
    L, sw, jr = WRENCH[st]
    k = max(ctx.k, 0.7)
    L, sw, jr = L * k, sw * k, jr * k
    out = 0.0
    if v == "front":
        out = (-1 if hx < 0 else 1) * 1.5
    tx, ty = hx, hy - hr * 0.8
    bx, by = hx + out + (1.5 if v != "front" else 0), hy + L
    pts = thick([[tx, ty], [bx, by - jr * 0.6]], sw, join="mitre")
    # jaw: a disc with a notch opening down (rounded: notch as a stroke-none ink slot, the outline would fill
    # it)
    n = 10 if st == "simple" else 18
    notch = {"rounded": 0.0, "simple": 34, "professional": 30}[st]
    if notch:
        a0, a1 = 90 + notch, 90 + 360 - notch
        ring = _arc(bx, by, jr, jr, a0, a1, n)
        d = jr * 0.38
        hw = jr * math.sin(math.radians(notch))
        jaw = ring + [[bx + hw * 0.75, by + d], [bx - hw * 0.75, by + d]]
    else:
        jaw = _arc(bx, by, jr, jr, 0, 360, 18)
    if st == "rounded":
        r.poly(PB.even(pts, 2.2), "$steel", smooth=True)
        r.poly(PB.even(jaw, 2.2), "$steel", smooth=True)
        r.poly([[bx - jr * 0.34, by + jr * 0.15], [bx + jr * 0.34, by + jr * 0.15], [bx + jr * 0.34, by + jr],
                [bx - jr * 0.34, by + jr]], "$line", stroke="none")
    elif st == "simple":
        r.poly(pts, "$steel")
        r.poly(jaw, "$steel")
    else:
        r.poly(pts, "$steel", smooth=False)
        r.poly(jaw, "$steel", smooth=False)
        r.poly(thick([[tx - sw * 0.2, ty + 2], [bx - sw * 0.2, by - jr * 1.2]], sw * 0.28, join="round"),
               "$steel.light", stroke="none")


def build(style: str, preset: str = "adult"):
    outfit = PB.Outfit(top="shirt", sleeves="long", bottom="trousers", shoes="boots", colours=dict(COLOURS[style]),
                       details=suit, headwear=muffs, prop=wrench, prop_behind=True,
                       collar=style == "professional")
    return PB.build(style, META, preset=preset, outfit=outfit, hair="cropped")


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=OUT)


if __name__ == "__main__":
    sys.exit(main())
