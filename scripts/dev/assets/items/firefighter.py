#!/usr/bin/env python3
""""firefighter" in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headscarf variants come from
``_person_base.py``; this role adds the turnout gear: a mustard jacket and trousers with light reflective bands,
knee boots, the red helmet (long back brim, front shield; variant headwear none = bare head) and a hose with a
silver nozzle held in the near hand.

    python scripts/dev/assets/items/firefighter.py                         # check sheets for every style
    python scripts/dev/assets/items/firefighter.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/firefighter.py --style simple --save   # save when the self-check is clear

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

META = dict(id="firefighter", name="firefighter", emoji="1F9D1 200D 1F692", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=172, plan="upright", drawn="side",
            main="shirt", tier=1, tags=["firefighter", "fire", "rescue", "people", "job", "helmet", "hose"],
            aliases=["fireman", "firewoman", "fire fighter"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#f0b040", "trousers": "#f0b040", "shoe": "#6b717b", "helmet": "#e8443a",
                "scarf": "#e8443a", "band": "#eef2f6", "line": "#5a3a10"},
    "simple": {"shirt": "#f2b33a", "trousers": "#f2b33a", "shoe": "#6b717b", "helmet": "#e8443a",
               "band": "#eef2f6", "line": "#8a5e12"},
    "professional": {"shirt": "#d4a640", "trousers": "#d4a640", "shoe": "#6b717b", "helmet": "#c94a3f",
                     "band": "#e4e9ee", "line": "#5a4416"},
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
        return ctx.r.poly(PB.chamfer(pts, 1.6), fill, **kw)
    if ctx.style == "rounded":
        return ctx.r.poly(PB.even(PB.chamfer(pts, 3.0), 2.5), fill, smooth=True, **kw)
    return ctx.r.poly(pts, fill, smooth=True, **kw)


def helmet(ctx):
    cx, cy, rx, ry = ctx.head
    v, st = ctx.view, ctx.style
    n = {"simple": 7, "rounded": 13, "professional": 15}[st]
    yb = cy - ry * 0.5
    th = {"simple": 4.4, "rounded": 4.6, "professional": 2.8}[st] * max(ctx.k, 0.8)
    dr, dry = rx * 1.04, ry * 1.1
    dcy = cy - ry * 0.02
    a = math.degrees(math.asin(max(-1, min(1, (yb - dcy) / dry))))
    if v == "front":
        dome = _arc(cx, dcy, dr, dry, 180 - a, 360 + a, n)
        bw = rx * 1.26
        pts = [[cx - bw, yb + th * 0.45], [cx - dr * 0.98, yb - th * 0.2]] + dome[1:-1] + \
              [[cx + dr * 0.98, yb - th * 0.2], [cx + bw, yb + th * 0.45], [cx + bw * 0.86, yb + th * 1.05],
               [cx, yb + th * 0.95], [cx - bw * 0.86, yb + th * 1.05]]
        _shape(ctx, pts, "$helmet")
        sx, sw = cx, rx * 0.36
    else:
        o = 0.1 * rx if v == "three_quarter" else 0.0
        hc = cx + o
        dome = _arc(hc, dcy, dr, dry, 180 - a, 360 + a, n)
        back, front = (rx * 1.55, rx * 1.16) if v == "side" else (rx * 1.42, rx * 1.2)
        drop = ry * 0.42
        pts = [[hc - back, yb + drop], [hc - dr * 0.97, yb - th * 0.1]] + dome[1:-1] + \
              [[hc + dr * 0.99, yb - th * 0.3], [hc + front, yb + th * 0.2], [hc + front * 0.92, yb + th * 1.0],
               [hc + dr * 0.4, yb + th * 0.9], [hc - dr * 0.7, yb + th * 1.1], [hc - back * 0.9, yb + drop + th]]
        _shape(ctx, pts, "$helmet")
        sx, sw = (hc + dr * (0.52 if st == "rounded" else 0.66), rx * 0.17) if v == "side" else (hc + dr * 0.42, rx * 0.27)
    top, bot = dcy - dry * 0.86, yb - th * 0.2
    m = top + (bot - top) * 0.62
    shield = [[sx - sw, top + 2], [sx, top], [sx + sw, top + 2], [sx + sw, m], [sx, bot], [sx - sw, m]]
    _shape(ctx, shield, "$shirt", stroke="none")
    if st == "professional":
        gx = cx + (0.1 * rx if v == "three_quarter" else 0) - dr * 0.5
        ctx.r.ellipse(gx, dcy - dry * 0.5, dr * 0.2, dry * 0.075, "$helmet.light", rotate=-35, stroke="none")


# ── reflective bands on the jacket: a chest band and a hem band (stroke none, inside the torso) ───

def bands(ctx):
    x0, x1, top, waist, hem = ctx.torso
    st = ctx.style
    h = {"rounded": 4.6, "simple": 4.4, "professional": 3.2}[st] * max(ctx.k, 0.8)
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


# ── held hose: a silver nozzle in the fist (prop part); the red hose hangs from it (own part, under the hand)
# ──

def _unit(ctx):
    return {"rounded": 7.0, "simple": 6.4, "professional": 5.0}[ctx.style] * max(ctx.k, 0.7)


def nozzle(ctx):
    hx, hy, _hr = ctx.hand
    st, v = ctx.style, ctx.view
    u = _unit(ctx)
    if v == "front":
        _shape(ctx, _arc(hx, hy + u * 0.2, u * 1.0, u * 1.0, 0, 360, 10 if st == "simple" else 16), "$band.shade")
        ctx.r.ellipse(hx, hy + u * 0.2, u * 0.45, u * 0.45, "$line", stroke="none")
        return
    ax, ay = hx - u * 0.6, hy + u * 0.35
    bx, by = hx + u * (3.6 if v == "side" else 3.0), hy - u * 0.2
    L = math.hypot(bx - ax, by - ay)
    ux, uy = (bx - ax) / L, (by - ay) / L
    nx, ny = -uy, ux
    w0, w1, tw, tl = u * 0.62, u * 0.46, u * 0.78, u * 1.1
    tx, ty = bx, by
    pts = [[ax + nx * w0, ay + ny * w0], [tx + nx * w1, ty + ny * w1], [tx + nx * tw, ty + ny * tw],
           [tx + ux * tl + nx * tw * 0.9, ty + uy * tl + ny * tw * 0.9],
           [tx + ux * tl - nx * tw * 0.9, ty + uy * tl - ny * tw * 0.9], [tx - nx * tw, ty - ny * tw],
           [tx - nx * w1, ty - ny * w1], [ax - nx * w0, ay - ny * w0]]
    _shape(ctx, pts, "$band.shade")
    if st != "simple":
        ctx.r.poly([[tx + ux * 0.8, ty + uy * 0.8], [tx + ux * (tl - 1.2), ty + uy * (tl - 1.2)],
                    [tx + ux * (tl - 1.2) - nx * tw * 0.7, ty + uy * (tl - 1.2) - ny * tw * 0.7],
                    [tx + ux * 0.8 - nx * tw * 0.75, ty + uy * 0.8 - ny * tw * 0.75]], "$band", stroke="none")


def hose_line(ctx):
    hx, hy, _hr = ctx.hand
    u = _unit(ctx)
    if ctx.view == "front":
        s = -1 if hx < 0 else 1
        return _bez((hx, hy), (hx + s * u * 1.4, hy + u * 3.2), (hx + s * u * 0.5, hy + u * 6.0), 9)
    return _bez((hx - u * 0.5, hy + u * 0.4), (hx - u * 2.6, hy + u * 2.6), (hx - u * 1.6, hy + u * 6.0), 9)


def draw_hose(r, ctx):
    u = _unit(ctx)
    line = hose_line(ctx)
    w = u * (1.0 if ctx.style != "professional" else 0.95)
    pts = thick(line, w, join="mitre" if ctx.style == "simple" else "round")
    if ctx.style == "rounded":
        r.poly(PB.even(pts, 2.5), "$helmet", smooth=True)
    else:
        r.poly(pts, "$helmet", smooth=ctx.style == "professional")
    a, b = line[-3], line[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1
    ux, uy, nx, ny = dx / L, dy / L, -dy / L, dx / L
    h, c0, c1 = w / 2 - {"rounded": 1.2, "simple": 1.0, "professional": 0.6}[ctx.style], u * 0.4, u * 1.6
    r.poly([[b[0] - ux * c0 + nx * h, b[1] - uy * c0 + ny * h], [b[0] - ux * c1 + nx * h, b[1] - uy * c1 + ny * h],
            [b[0] - ux * c1 - nx * h, b[1] - uy * c1 - ny * h], [b[0] - ux * c0 - nx * h, b[1] - uy * c0 - ny * h]],
           "$band", stroke="none")


def build(style: str, preset: str = "adult"):
    seen = {}

    def prop(ctx):
        seen[ctx.view] = ctx
        nozzle(ctx)
    outfit = PB.Outfit(top="jacket", sleeves="long", bottom="trousers", shoes="boots", colours=COLOURS[style],
                       details=bands, headwear=helmet, prop=prop)
    r = PB.build(style, META, preset=preset, outfit=outfit, hair="cropped")
    # the hose: own part under the fist (another material than the nozzle), hangs off the prop
    pj = next(p for p in r.data["parts"] if p["id"] == "prop")
    r.part("hose", pj["joint"], parent="prop", z=21.5)
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        draw_hose(r, seen[v])
    r.draw()
    for v in VIEWS:
        r.data["views"].setdefault(v, {})["hose"] = {"swap": v}
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
