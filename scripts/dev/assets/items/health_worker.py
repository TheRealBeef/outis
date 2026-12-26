#!/usr/bin/env python3
""""health worker" in every style (rounded, simple, professional).

The shared person body (``_person_base.py``: body, head, hair, face, proportions, gender / hair_style /
skin_tone / beard / headscarf variants, standard joints) wearing teal scrubs: a short-sleeved V-neck top,
scrub trousers a deeper tone of the same teal, light shoes, a stethoscope round the neck (dark tubing, silver
chest piece hanging on the chest, the ear tubes' knob on the other side) and a light ID badge.

    python scripts/dev/assets/items/health_worker.py                         # check sheets, every style
    python scripts/dev/assets/items/health_worker.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/health_worker.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402
from outis_anim import thick  # noqa: E402

META = dict(id="health_worker", name="health worker", emoji="1F9D1 200D 2695 FE0F", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=172, plan="upright",
            drawn="side", main="shirt", tier=1,
            tags=["health worker", "doctor", "nurse", "medic", "healthcare", "stethoscope", "scrubs", "people",
                  "character"],
            aliases=["doctor", "nurse", "medic"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#20c4c0", "trousers": "#1a8f9e", "shoe": "#b8c4d2", "line": "#0c4a4a",
                "steth": "#2b2118"},
    "simple": {"shirt": "#2bb8c0", "trousers": "#1f8a99", "shoe": "#b8c4d2", "line": "#1d6e74",
               "steth": "#2b2118"},
    "professional": {"shirt": "#3f9ea8", "trousers": "#2f7d8a", "shoe": "#c4cad1", "line": "#1c4a50",
                     "steth": "#262b33"},
}
TUBE = {"rounded": 3.6, "simple": 4.2, "professional": 2.3}
DISC = {"rounded": 4.6, "simple": 4.4, "professional": 3.2}


def _quad(a, c, b, n=7):
    """Points on a quadratic curve a -> b pulled toward c."""
    out = []
    for i in range(n):
        t = i / (n - 1)
        out.append([(1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0],
                    (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]])
    return out


def _tube(ctx, pts):
    w = TUBE[ctx.style] * max(ctx.k, 0.8)
    ctx.r.poly(thick(pts, w), "$steth", stroke="none")


def _disc(ctx, x, y, f=1.0):
    rr = DISC[ctx.style] * max(ctx.k, 0.8) * f
    ctx.r.circle(x, y, rr + TUBE[ctx.style] * 0.35, "$steth", stroke="none")
    ctx.r.circle(x, y, rr, "$shoe", stroke="none")


def _badge(ctx, x, y):
    s = {"rounded": 5.0, "simple": 5.5, "professional": 3.6}[ctx.style] * max(ctx.k, 0.8)
    if ctx.style == "simple":
        ctx.r.rect(x - s * 0.6, y - s * 0.75, s * 1.2, s * 1.5, "$shoe", stroke="none")
    else:
        ctx.r.rect(x - s * 0.6, y - s * 0.75, s * 1.2, s * 1.5, "$shoe", r=s * 0.25, stroke="none")


def scrubs(ctx):
    """Stethoscope round the neck + ID badge, on the torso (every presentation x view)."""
    x0, x1, top, waist, hem = ctx.torso
    hcx, hcy, hrx, hry = ctx.head
    chin = hcy + hry
    y0 = max(chin + 2, top - 3)
    drop = waist - y0
    wd = x1 - x0
    nw = hrx * (0.3 if ctx.style == "rounded" else 0.32)
    rnd = ctx.style == "rounded"
    if ctx.view == "side":
        c = hcx - 1.5
        front = x1 - TUBE[ctx.style] * (1.2 if rnd else 1.6)
        dy = drop * (0.12 if rnd else 0.42)
        _tube(ctx, _quad([c - nw * 0.5, y0 - 1], [front + 2, y0], [front - 0.5, y0 + dy]))
        _disc(ctx, front - 1, y0 + dy + 2, 0.8 if rnd else 1.0)
        return
    tq = ctx.view == "three_quarter"
    c = hcx + (1.5 if tq else 0) if ctx.style != "rounded" else hcx + (1 if tq else 0)
    if tq and rnd:  # the near sleeve hangs over the chest middle: chest piece in front of it, knob behind it
        sx = ctx.hand[0]
        lx, ly = sx + 9.5 * ctx.k, y0 + drop * 0.42
        _tube(ctx, _quad([c + nw, y0], [lx + 2, y0 + drop * 0.2], [lx, ly - 2], 9))
        _disc(ctx, lx, ly, 0.85)
        kx, ky = sx - 13 * ctx.k, y0 + drop * 0.34
        _tube(ctx, _quad([c - nw * 0.7, y0], [kx - 1, y0 + drop * 0.15], [kx, ky], 9))
        ctx.r.circle(kx, ky + 0.5, TUBE[ctx.style] * 0.85 * max(ctx.k, 0.8), "$steth", stroke="none")
        _badge(ctx, sx - 12 * ctx.k, y0 + drop * 0.66)
        return
    near, far = (1.15, 0.62) if tq else (1.0, 1.0)
    dl, dr = (0.52, 0.36) if rnd else (0.44, 0.3)
    lx, ly = c - wd * 0.2 * far, y0 + drop * dl
    _tube(ctx, _quad([c - nw * far, y0], [c - nw * far - wd * 0.12 * far, y0 + drop * dl * 0.6], [lx, ly - 2], 9))
    _disc(ctx, lx, ly)
    rx_, ry_ = c + wd * 0.17 * near, y0 + drop * dr
    _tube(ctx, _quad([c + nw * near, y0], [c + nw * near + wd * 0.1 * near, y0 + drop * dr * 0.6], [rx_, ry_], 9))
    ctx.r.circle(rx_, ry_ + 0.5, TUBE[ctx.style] * 0.85 * max(ctx.k, 0.8), "$steth", stroke="none")
    _badge(ctx, c + wd * 0.24 * near, y0 + drop * 0.6)


OUTFIT = PB.Outfit(top="tee", sleeves="short", bottom="trousers", shoes="shoes", details=scrubs)


def build(style: str):
    out = PB.Outfit(**{**OUTFIT.__dict__, "colours": dict(COLOURS[style])})
    return PB.build(style, META, preset="adult", outfit=out)


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
