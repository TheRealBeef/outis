#!/usr/bin/env python3
""""construction worker" in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this role adds a safety-orange hi-vis work jacket with light reflective bands (a chest and a
hem band; facing views also the two braces up over the shoulders), blue work trousers, brown work shoes, a yellow
hard hat (dome with a centre ridge, a peak at the front and a short lip round the back; variant headwear none =
bare head) and a claw hammer held upright in the near fist (prop on hand_r: wooden handle through the fist, steel
head on top, striking face forward, claw back). Hair defaults to cropped so it sits under the hat. No role tied to
one gender: every presentation wears the same outfit.

    python scripts/dev/assets/items/construction_worker.py                         # check sheets, every style
    python scripts/dev/assets/items/construction_worker.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/construction_worker.py --style simple --save   # save when the check is clear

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

META = dict(id="construction_worker", name="construction worker", emoji="1F477", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=172, plan="upright", drawn="side",
            main="shirt", tier=1,
            tags=["construction worker", "builder", "construction", "hard hat", "hammer", "hi-vis", "people", "job"],
            aliases=["builder", "construction", "worker", "labourer", "laborer"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#ff7a2e", "line": "#5a2410", "trousers": "#3d6fd8", "shoe": "#6b3a1e",
                "helmet": "#ffd23f", "scarf": "#ffd23f", "band": "#eef2f6"},
    "simple": {"shirt": "#ff8a2e", "line": "#96501a", "trousers": "#5677b8", "shoe": "#8a5a32",
               "helmet": "#ffd23f", "scarf": "#ffd23f", "band": "#eef2f6"},
    "professional": {"shirt": "#dc7d36", "line": "#583216", "trousers": "#4a6a9a", "shoe": "#7a5234",
                     "helmet": "#e2b843", "scarf": "#e2b843", "band": "#e4e9ee"},
}


def _arc(cx, cy, rx, ry, a0, a1, n):
    return [[cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / (n - 1))),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / (n - 1)))] for i in range(n)]


def _shape(ctx, pts, fill, **kw):
    """The style's own way: rounded smooth blob, simple crisp facets, professional smooth contour."""
    if ctx.style == "simple":
        return ctx.r.poly(PB.chamfer(pts, 1.6), fill, **kw)
    if ctx.style == "rounded":
        return ctx.r.poly(PB.even(PB.chamfer(pts, 3.0), 2.5), fill, smooth=True, **kw)
    return ctx.r.poly(pts, fill, smooth=True, **kw)


# ── hard hat: dome + brim in one outline (peak at the front, a short lip at the back), a centre ridge ───

def hard_hat(ctx):
    cx, cy, rx, ry = ctx.head
    v, st = ctx.view, ctx.style
    n = {"simple": 7, "rounded": 13, "professional": 15}[st]
    yb = cy - ry * 0.46
    th = {"simple": 4.2, "rounded": 4.6, "professional": 2.6}[st] * max(ctx.k, 0.8)
    dr, dry = rx * 1.05, ry * 1.08
    dcy = cy - ry * 0.04
    a = math.degrees(math.asin(max(-1, min(1, (yb - dcy) / dry))))
    if v == "front":
        dome = _arc(cx, dcy, dr, dry, 180 - a, 360 + a, n)
        bw = rx * 1.2
        pts = [[cx - bw, yb + th * 0.5], [cx - dr * 0.98, yb - th * 0.15]] + dome[1:-1] + \
              [[cx + dr * 0.98, yb - th * 0.15], [cx + bw, yb + th * 0.5], [cx + bw * 0.9, yb + th * 1.05],
               [cx, yb + th * 1.25], [cx - bw * 0.9, yb + th * 1.05]]
        _shape(ctx, pts, "$helmet")
        rw = rx * (0.16 if st != "professional" else 0.12)
        top = dcy - dry * 0.9
        ctx.r.poly([[cx - rw * 0.8, top + 3.0], [cx + rw * 0.8, top + 3.0], [cx + rw * 1.1, yb - th * 0.3],
                    [cx - rw * 1.1, yb - th * 0.3]], "$helmet.shade", stroke="none")
        gx = cx - dr * 0.5
    else:
        o = 0.1 * rx if v == "three_quarter" else 0.0
        hc = cx + o
        dome = _arc(hc, dcy, dr, dry, 180 - a, 360 + a, n)
        back, front = (rx * 1.14, rx * 1.62) if v == "side" else (rx * 1.12, rx * 1.48)
        pts = [[hc - back, yb + th * 0.55], [hc - dr * 0.98, yb - th * 0.1]] + dome[1:-1] + \
              [[hc + dr * 0.99, yb - th * 0.25], [hc + front, yb + th * 0.45], [hc + front * 0.95, yb + th * 1.15],
               [hc + dr * 0.5, yb + th * 1.0], [hc - dr * 0.6, yb + th * 1.05], [hc - back * 0.96, yb + th * 1.1]]
        _shape(ctx, pts, "$helmet")
        ins = {"rounded": 3.4, "simple": 2.6, "professional": 1.6}[st]
        w = {"rounded": 3.6, "simple": 3.4, "professional": 2.2}[st] * max(ctx.k, 0.8)
        a0, a1 = (205, 292) if st == "simple" else (205, 335)
        outer = _arc(hc, dcy, dr - ins, dry - ins, a0, a1, 9)
        inner = _arc(hc, dcy, dr - ins - w, dry - ins - w, a1, a0, 9)
        poly = outer + inner
        if st == "simple":
            ctx.r.poly(poly, "$helmet.shade", stroke="none")
        else:
            ctx.r.poly(poly, "$helmet.shade", stroke="none", smooth=True)
        gx = hc - dr * 0.55
    if st == "simple":
        hc = cx + (0.1 * rx if v == "three_quarter" else 0.0)
        ctx.r.poly([[hc + dr * 0.45, yb - th * 0.2], [hc + dr * 0.93, yb - th * 0.2],
                    [hc + dr * 0.86, yb - dry * 0.36]], "$helmet.shade", stroke="none")
    if st == "professional":
        ctx.r.ellipse(gx, dcy - dry * 0.52, dr * 0.2, dry * 0.075, "$helmet.light", rotate=-35, stroke="none")


# ── reflective bands: a chest band and a hem band (+ braces over the shoulders in the facing views) ───

def bands(ctx):
    x0, x1, top, waist, hem = ctx.torso
    st, v = ctx.style, ctx.view
    h = {"rounded": 4.6, "simple": 4.4, "professional": 3.0}[st] * max(ctx.k, 0.8)
    inset = {"rounded": 3.2, "simple": 2.6, "professional": 1.4}[st]
    if st == "rounded":
        ys = (top + (waist - top) * 0.55, waist + 2.5)
    else:
        ys = (top + (hem - top) * 0.42, hem - h - 2.5)
    c, w = (x0 + x1) / 2, (x1 - x0) / 2
    for i, y in enumerate(ys):
        k = 0.86 if (st == "rounded" or i == 1) else 0.92
        ctx.r.poly([[c - w * k + inset, y], [c + w * k - inset, y], [c + w * k - inset, y + h],
                    [c - w * k + inset, y + h]], "$band", stroke="none")
    if v != "side":
        bw = h * 0.85
        y1 = top + {"rounded": 4.0, "simple": 3.0, "professional": 2.0}[st] + (2 if v == "front" else 1)
        y0 = ys[0] + 0.5
        for s in ((-1, 1) if v == "front" else (1,)):
            bx = c + s * w * (0.42 if v == "front" else 0.3)
            ctx.r.poly([[bx - bw / 2, y1], [bx + bw / 2, y1], [bx + bw / 2, y0], [bx - bw / 2, y0]], "$band",
                       stroke="none")


# ── claw hammer held upright through the fist: wooden handle (shoe brown), steel head (silver shade) ───

def _unit(ctx):
    return {"rounded": 6.4, "simple": 6.2, "professional": 5.0}[ctx.style] * max(ctx.k, 0.7)


def _hand(ctx):
    hx, hy, _hr = ctx.hand
    u = _unit(ctx)
    s = (-1 if hx < 0 else 1) if ctx.view == "front" else 1
    return hx, hy, u, s


def hammer(ctx):
    """The wooden handle upright through the fist (the prop part's body)."""
    hx, hy, u, _s = _hand(ctx)
    st = ctx.style
    hw = max(u * 0.95, {"rounded": 5.4, "simple": 5.0, "professional": 3.0}[st])
    ytop, ybot = hy - u * 4.0, hy + u * 2.2
    if st == "rounded":
        ctx.r.capsule([hx, ytop + hw * 0.5], [hx, ybot - hw * 0.5], hw / 2, hw / 2, "$shoe")
    else:
        rad = 1.4 if st == "simple" else 0.8
        ctx.r.poly(PB.chamfer([[hx - hw / 2, ytop], [hx + hw / 2, ytop], [hx + hw / 2, ybot],
                               [hx - hw / 2, ybot]], rad), "$shoe", smooth=False)


def hammer_head(r, ctx):
    """Steel head on the handle top (another material: its own part): striking face forward, claw curving back
    and down."""
    hx, hy, u, s = _hand(ctx)
    st = ctx.style
    ytop = hy - u * 4.0
    hh = u * 1.3
    t, b = ytop - hh * 0.6, ytop + hh * 0.4
    X = lambda d: hx + s * d * u  # noqa: E731
    pts = [[X(2.05), t - u * 0.1], [X(2.05), b + u * 0.1], [X(0.55), b + u * 0.04], [X(-0.3), b - u * 0.12],
           [X(-1.0), b + u * 0.22], [X(-1.6), b + u * 0.85], [X(-1.95), b + u * 0.5], [X(-1.35), t + u * 0.42],
           [X(-0.3), t + u * 0.06], [X(0.55), t - u * 0.04]]
    _shape(ctx, pts, "$band.shade")
    if st == "professional":
        r.poly([[X(-0.2), t + 0.9], [X(1.8), t + 0.5], [X(1.8), t + hh * 0.5], [X(-0.2), t + hh * 0.46]],
               "$band", stroke="none")


OUTFIT = PB.Outfit(top="jacket", sleeves="long", bottom="trousers", shoes="shoes", details=bands, headwear=hard_hat,
                   prop=hammer, prop_behind=True)


def build(style: str):
    seen = {}

    def prop(ctx):
        seen[ctx.view] = ctx
        hammer(ctx)
    outfit = PB.Outfit(**{**OUTFIT.__dict__, "prop": prop})
    r = PB.build(style, META, preset="adult", outfit=outfit, hair="cropped", colours=COLOURS[style])
    pj = next(p for p in r.data["parts"] if p["id"] == "prop")
    r.part("hammer_head", pj["joint"], parent="prop", z=21.5)
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        hammer_head(r, seen[v])
    r.draw()
    for v in VIEWS:
        r.data["views"].setdefault(v, {})["hammer_head"] = {"swap": v}
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "_scratch", "assets",
                                                                "U23g", "batch8", "construction_worker"))


if __name__ == "__main__":
    sys.exit(main())
