#!/usr/bin/env python3
""""farmer" in every style (rounded, simple, professional) on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headscarf variants come from
``_person_base.py``; this role adds the work clothes: a red shirt under blue denim overalls (the trousers slot plus a
bib with two straps and buttons on the torso), brown work boots, a golden straw hat with a wide brim and a red band
(headwear; variant headwear none = bare head) and a pitchfork held in the near hand (prop on hand_r, under the fist:
brown wooden handle, silver tines). Hair defaults to cropped so it sits under the hat.

    python scripts/dev/assets/items/farmer.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/farmer.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/farmer.py --style simple --save   # save when the self-check is clear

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

META = dict(id="farmer", name="farmer", emoji="1F9D1 200D 1F33E", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=172, plan="upright", drawn="side", main="trousers", tier=1,
            tags=["farmer", "farm", "agriculture", "harvest", "pitchfork", "straw hat", "overalls", "job", "people",
                  "character"],
            aliases=["farm worker", "rancher", "grower"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#e8443a", "trousers": "#3d7bdf", "shoe": "#7a4a26", "hair": "#7a4a26", "scarf": "#f0b040",
                "metal": "#b8c4d2", "line": "#14306a"},
    "simple": {"shirt": "#e8443a", "trousers": "#3d7bdf", "shoe": "#8a5a32", "scarf": "#ffc94a",
               "metal": "#b8c4d2", "line": "#25508f"},
    "professional": {"shirt": "#c94a3f", "trousers": "#3a6fae", "shoe": "#7a4a2a", "scarf": "#e2b843",
                     "metal": "#c4cad1", "line": "#22426a", "collar": "#f8efdc"},
}


def _shape(c, pts, fill, **kw):
    """The style's own way: rounded smooth blob, simple crisp facets, professional smooth contour."""
    if c.style == "simple":
        return c.r.poly(PB.chamfer(pts, 1.4), fill, **kw)
    if c.style == "rounded":
        return c.r.poly(PB.even(PB.chamfer(pts, 2.5), 2.2), fill, smooth=True, **kw)
    return c.r.poly(pts, fill, smooth=True, **kw)


# ── straw hat: a low round crown with a red band over a wide brim (seen edge-on in the side view) ───

def straw_hat(c: PB.Ctx):
    cx, cy, rx, ry = c.head
    s, v = c.style, c.view
    k = {"rounded": 1.0, "simple": 1.0, "professional": 1.0}[s]
    yb = cy - ry * {"rounded": 0.55, "simple": 0.5, "professional": 0.5}[s]
    th = {"rounded": 5.0, "simple": 4.4, "professional": 2.8}[s] * max(c.k, 0.8)
    ct = cy - ry * {"rounded": 1.28, "simple": 1.3, "professional": 1.32}[s]
    hx = cx - (rx * 0.06 if v == "side" else rx * 0.03 if v == "three_quarter" else 0)
    cw = rx * {"rounded": 0.92, "simple": 0.9, "professional": 0.88}[s] * k
    bw = rx * {"rounded": 1.6, "simple": 1.62, "professional": 1.68}[s]
    if v == "side":
        bx0, bx1 = hx - bw * 0.95, hx + bw * 1.05
        brim = [[bx0, yb + th * 0.2], [bx0 + 2, yb - th * 0.45], [hx, yb - th * 0.6], [bx1 - 2, yb - th * 0.45],
                [bx1, yb + th * 0.3], [bx1 - 3, yb + th * 0.75], [hx, yb + th * 0.6], [bx0 + 3, yb + th * 0.7]]
    else:
        oy = th * 0.9 if v == "front" else th * 1.0
        ox = 0 if v == "front" else rx * 0.12
        brim = PB.ell(hx + ox, yb + oy * 0.3, bw, oy + th * 0.5, 0, 360, 13 if s == "simple" else 24)[:-1]
    tw = cw * 0.86
    crown = [[hx - cw, yb]] + [[hx - tw, ct + ry * 0.16], [hx - tw * 0.7, ct], [hx + tw * 0.7, ct],
                                [hx + tw, ct + ry * 0.16]] + [[hx + cw, yb]]
    if s == "rounded":
        crown = [[hx - cw, yb]] + PB.ell(hx, ct + ry * 0.38, tw, ry * 0.38, 190, 350, 9) + [[hx + cw, yb]]
    _shape(c, crown, "$scarf")
    _shape(c, brim, "$scarf")
    bh = {"rounded": 5.0, "simple": 4.6, "professional": 3.2}[s] * max(c.k, 0.8)
    ins = {"rounded": 2.6, "simple": 2.0, "professional": 1.0}[s]
    y0 = yb - th * (0.65 if v == "side" else 0.3)
    c.r.poly([[hx - cw + ins, y0], [hx - cw + ins + 0.6, y0 - bh], [hx + cw - ins - 0.6, y0 - bh],
              [hx + cw - ins, y0]], "$shirt", stroke="none")
    if s == "simple":
        c.r.poly([[hx + cw * 0.25, y0 - bh - 0.5], [hx + tw * 0.8, ct + ry * 0.12], [hx + tw * 0.92, y0 - bh - 0.5]],
                 "$scarf.shade", stroke="none")
    elif s == "professional":
        c.r.poly([[hx + tw * 0.35, y0 - bh - 0.3], [hx + tw * 0.8, ct + ry * 0.2], [hx + tw * 0.92, y0 - bh - 0.3]],
                 "$scarf.shade", stroke="none")
        c.r.ellipse(hx - tw * 0.45, ct + ry * 0.16, tw * 0.3, ry * 0.09, "$scarf.light", rotate=-18, stroke="none")


# ── overalls bib + straps on the torso (stroke none; the overall legs are the trousers slot) ───

def overalls(c: PB.Ctx):
    x0, x1, top, waist, hem = c.torso
    s, v = c.style, c.view
    w = x1 - x0
    ins = {"rounded": 3.0, "simple": 2.4, "professional": 1.2}[s]
    sw = {"rounded": 4.4, "simple": 4.0, "professional": 2.6}[s] * max(c.k, 0.8)
    btop = top + (waist - top) * {"rounded": 0.42, "simple": 0.4, "professional": 0.38}[s]
    bot = hem - ins
    if v == "side":
        bxa, bxb = x0 + w * 0.42, x1 - ins
        bib = [[bxa, bot], [bxa + 1, btop], [bxb - 1.5, btop], [bxb, bot]]
        straps = [((bxa + 2, btop + 1), (x0 + w * 0.3, top + ins + 1))]
    else:
        cxm = (x0 + x1) / 2 + (w * 0.06 if v == "three_quarter" else 0)
        hb = w * (0.25 if v == "front" else 0.23)
        hbot = hb * (1.08 if c.gender != "woman" else 0.95)
        bib = [[cxm - hbot, bot], [cxm - hb, btop], [cxm + hb, btop], [cxm + hbot, bot]]
        straps = [((cxm - hb + sw * 0.5, btop + 1), (cxm - hb * 1.08, top + ins + 1)),
                  ((cxm + hb - sw * 0.5, btop + 1), (cxm + hb * 1.08, top + ins + 1))]
    if s == "simple":
        c.r.poly(bib, "$trousers", stroke="none")
    else:
        c.r.poly(PB.chamfer(bib, 1.2), "$trousers", stroke="none")
    for a, b in straps:
        c.r.poly(thick([list(a), list(b)], sw, join="mitre" if s == "simple" else "round",
                       cap="butt" if s == "simple" else "round"), "$trousers", stroke="none")
    br = {"rounded": 2.4, "simple": 2.4, "professional": 1.4}[s] * max(c.k, 0.8)
    for a, _b in straps:
        if s == "simple":
            c.r.poly([[a[0] - br, a[1] + 1 - br], [a[0] + br, a[1] + 1 - br], [a[0] + br, a[1] + 1 + br],
                      [a[0] - br, a[1] + 1 + br]], "$scarf", stroke="none")
        else:
            c.r.circle(a[0], a[1] + 1.2, br, "$scarf", stroke="none")
    if s != "rounded":
        pw = (bib[3][0] - bib[0][0]) * 0.3
        pc = (bib[0][0] + bib[3][0]) / 2 + (pw * 0.3 if v == "side" else 0)
        py0 = btop + (bot - btop) * 0.22
        py1 = btop + (bot - btop) * 0.55
        c.r.poly([[pc - pw, py0], [pc + pw, py0], [pc + pw * 0.9, py1], [pc - pw * 0.9, py1]], "$trousers.shade",
                 stroke="none")


# ── pitchfork: wooden handle under the fist (prop part), steel tines its own part (another material) ───

HANDLE = "$shoe"
LEAN = {"side": 14.0, "three_quarter": 10.0, "front": 4.0}
DRAW_LEAN = {"rounded": {"side": 35.6, "three_quarter": 31.6, "front": 1.6},
             "simple": {"side": 35.5, "three_quarter": 19.5, "front": 9.6},
             "professional": {"side": 35.5, "three_quarter": 15.9, "front": 2.4}}
SEEN = {}


def _fork(c: PB.Ctx):
    hx, hy, hr = c.hand
    s, v = c.style, c.view
    k = max(c.k, 0.8)
    top_y = c.torso[2] + {"rounded": 16, "simple": 6, "professional": 4}[s] * k
    bot_y = -hr * 1.1
    d = 1 if v != "front" else (-1 if hx < c.head[0] else 1)
    lean = DRAW_LEAN[s][v]
    ux, uy = math.sin(math.radians(lean)), -math.cos(math.radians(lean))
    nx, ny = -uy, ux
    cosl = max(0.5, math.cos(math.radians(d * LEAN[v])))
    g = dict(
        tl={"rounded": 18.0, "simple": 22.0, "professional": 25.0}[s] * k,
        sl={"rounded": 5.0, "simple": 5.0, "professional": 5.0}[s] * k,
        hw={"rounded": 8.5, "simple": 7.5, "professional": 6.4}[s] * k,
        tw={"rounded": 5.4, "simple": 4.4, "professional": 2.6}[s] * k,
        w={"rounded": 6.0, "simple": 5.0, "professional": 3.6}[s] * k,
        cb={"rounded": 5.0, "simple": 4.6, "professional": 3.0}[s] * k)
    L_top = (hy - top_y) / cosl
    L_bot = (bot_y - hy) / cosl

    def at(t, x=0.0):
        return [hx + x * nx + t * ux, hy + x * ny + t * uy]
    g.update(at=at, neck=L_top - g["tl"] - g["sl"], bot=-L_bot)
    return g


def pitchfork(c: PB.Ctx):
    """The handle (prop part, under the fist so the hand wraps it)."""
    g = _fork(c)
    SEEN[(c.style, c.view)] = (c, g)
    handle = thick([g["at"](g["bot"]), g["at"](g["neck"] + 1.5)], g["w"], join="round",
                   cap="butt" if c.style == "simple" else "round")
    if c.style == "rounded":
        c.r.poly(PB.even(handle, 2.2), HANDLE, smooth=True)
    else:
        c.r.poly(handle, HANDLE, smooth=c.style == "professional")
    if c.style == "professional":
        a, b = g["at"](g["bot"] + 8), g["at"](g["neck"] - 4)
        c.r.poly(thick([[a[0] - g["w"] * 0.18, a[1]], [b[0] - g["w"] * 0.18, b[1]]], 1.3), HANDLE + ".light",
                 stroke="none")


def tines(r, c: PB.Ctx, g):
    """The fork head: socket + crossbar + three tines in one outline (no inner joins)."""
    s = c.style
    tl, sl, hw, tw, cb, w = g["tl"], g["sl"], g["hw"], g["tw"], g["cb"], g["w"]
    n0 = g["neck"]

    def P(x, t):
        return g["at"](n0 + t, x)
    hs = w * 0.55
    t1 = sl + tl
    if s == "rounded":  # one soft hull; the tine gaps as stroke-none grooves (narrow gaps would fill with ink)
        out = [[-hs, 0], [-hw - tw / 2, sl + cb], [-hw - tw * 0.4, t1 - 3], [-hw, t1], [-hw + tw * 0.5, t1 - 3],
               [-tw * 0.35, sl + tl * 0.55], [-tw * 0.35, t1 - 2], [0, t1 + 1], [tw * 0.35, t1 - 2],
               [tw * 0.35, sl + tl * 0.55], [hw - tw * 0.5, t1 - 3], [hw, t1], [hw + tw * 0.4, t1 - 3],
               [hw + tw / 2, sl + cb], [hs, 0]]
        r.poly(PB.even(PB.chamfer([P(x, t) for x, t in out], 1.5), 2.0), "$metal", smooth=True)
        for gx in (-hw * 0.5, hw * 0.5):
            r.poly(thick([P(gx, sl + cb + 2.5), P(gx, sl + tl * 0.62)], 4.2), "$metal.shade", stroke="none")
        return
    out = [[-hs, 0], [-hw - tw / 2, sl], [-hw - tw / 2, t1 - tw], [-hw, t1], [-hw + tw / 2, t1 - tw],
           [-hw + tw / 2, sl + cb], [-tw / 2, sl + cb], [-tw / 2, t1 - tw], [0, t1 + 0.5], [tw / 2, t1 - tw],
           [tw / 2, sl + cb], [hw - tw / 2, sl + cb], [hw - tw / 2, t1 - tw], [hw, t1], [hw + tw / 2, t1 - tw],
           [hw + tw / 2, sl], [hs, 0]]
    r.poly([P(x, t) for x, t in out], "$metal", smooth=False)
    if s == "simple":
        r.poly([P(0, 0.5), P(hw + tw / 2 - 1.2, sl + 0.6), P(hw + tw / 2 - 1.2, sl + cb - 0.8), P(0, sl + cb - 0.8)],
               "$metal.shade", stroke="none")
    else:
        r.poly([P(-hw * 0.85, sl + cb * 0.3), P(hw * 0.2, sl + cb * 0.3), P(hw * 0.2, sl + cb * 0.8),
                P(-hw * 0.85, sl + cb * 0.8)], "$metal.light", stroke="none")


OUTFIT = PB.Outfit(top="shirt", sleeves="long", bottom="trousers", shoes="shoes", details=overalls,
                   headwear=straw_hat, prop=pitchfork, prop_behind=True)


def build(style: str):
    r = PB.build(style, META, preset="adult", outfit=OUTFIT, hair="cropped", colours=COLOURS[style])
    pj = next(p for p in r.data["parts"] if p["id"] == "prop")
    r.part("tines", pj["joint"], parent="prop", z=23)
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        c, g = SEEN[(style, v)]
        tines(r, c, g)
    r.draw()
    for v in VIEWS:
        r.data["views"].setdefault(v, {})["tines"] = {"swap": v}
    if style == "professional":
        for p in r.data["parts"]:
            if p["id"] == "mouth":
                for d in [p.get("shapes") or []] + [(x or {}).get("shapes") or [] for x in (p.get("swaps") or {}).values()]:
                    for sh in d:
                        if sh.get("shape") == "line" and sh.get("width", 9) < 1.3:
                            sh["width"] = 1.3
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "_scratch", "assets", "U23g",
                                                               "batch8", "farmer"))


if __name__ == "__main__":
    sys.exit(main())
