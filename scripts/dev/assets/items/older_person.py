#!/usr/bin/env python3
""""older_person" in every style on the shared person body (``_person_base.py``).

Role = the "older" preset (slight stoop, grey hair) + a button cardigan over trousers, glasses (the headwear
part: variant headwear none = no glasses) and a walking cane held in the near hand. Gender person / man /
woman, hair_style, skin_tone, beard, headscarf and the hair colour param come from the base.

    python scripts/dev/assets/items/older_person.py --variants          # sheets + variant grids (no save)
    python scripts/dev/assets/items/older_person.py --style simple --save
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

META = dict(id="older_person", name="older person", emoji="1F9D3", group="people_body", subgroup="person",
            kind="character", template="biped", size_cm=166, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["older person", "elderly", "senior", "grandparent", "people", "character"],
            aliases=["elderly person", "senior", "grandparent"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#9b6bff", "line": "#45308a", "trousers": "#8a93a0", "btn": "#fff3dc",
                "scarf": "#ff9a8a"},
    "simple": {"shirt": "#9b6bff", "line": "#4a3290", "btn": "#fff3dc"},
    "professional": {"shirt": "#7b5ea8", "line": "#3a2c52"},
}
BTN = {"rounded": "$btn", "simple": "$btn", "professional": "$collar"}
LW = {"rounded": 2.0, "simple": 2.2, "professional": 1.1}
CANE_W = {"rounded": 5.5, "simple": 5.0, "professional": 3.4}


def _eyes(ctx):
    """The open eye dots ($eye ellipses) of this view: the glasses sit round them."""
    p = next(p for p in ctx.r.data["parts"] if p["id"] == "eye_r")
    shapes = p["shapes"] if ctx.view == "side" else p["swaps"][ctx.view]["shapes"]
    return [(s["cx"], s["cy"], s["rx"], s["ry"]) for s in shapes if s.get("shape") == "ellipse" and s["fill"] == "$eye"]


def _lens(ctx, cx, cy, ro, ri, sx=1.0):
    """One frame: a ring (rounded / professional ovals, simple a chamfered square frame)."""
    r = ctx.r
    if ctx.style == "simple":
        def box(h, w):
            return PB.chamfer([[cx - w, cy - h], [cx + w, cy - h], [cx + w, cy + h * 0.9], [cx - w, cy + h * 0.9]],
                              h * 0.35)
        r.poly(box(ro, ro * 1.1 * sx), "$line", holes=[box(ri, ri * 1.1 * sx - (ro - ri) * (1 - sx))], stroke="none")
    else:
        r.ring(cx, cy, ro * sx, ri * sx - (ro - ri) * (1 - sx) * 0.5, "$line", ry_out=ro, ry_in=ri, stroke="none")


def glasses(ctx):
    eyes = sorted(_eyes(ctx))
    ry = max(e[3] for e in eyes)
    ro = ry * {"rounded": 1.55, "simple": 1.75, "professional": 1.7}[ctx.style]
    t = {"rounded": 2.0, "simple": 1.9, "professional": 1.0}[ctx.style]
    ri = ro - t
    cy = eyes[0][1]
    r = ctx.r
    if ctx.view == "side":
        if ctx.style == "professional":
            ex, _, erx, _ = eyes[-1]
            cx, sx = ex + erx + ro * 0.3, 0.42
        else:
            cx, sx = eyes[-1][0] + 0.5, 0.6
        _lens(ctx, cx, cy, ro, ri, sx=sx)
        hx = ctx.head[0]
        r.line([[cx - ro * sx + 0.5, cy - ro * 0.3], [hx - ctx.head[2] * 0.15, cy - ro * 0.15]], "$line", LW[ctx.style],
               smooth=False)
        return
    sx = 1.0
    if ctx.view == "three_quarter":
        (fx, _, _, _), (nx, _, _, _) = eyes[0], eyes[-1]
        _lens(ctx, fx, cy, ro, ri, sx=0.75)
        _lens(ctx, nx, cy, ro, ri)
        a, b = fx + ro * 0.75 - 0.5, nx - ro + 0.5
    else:
        (fx, _, _, _), (nx, _, _, _) = eyes[0], eyes[-1]
        for x, _, _, _ in eyes:
            _lens(ctx, x, cy, ro, ri, sx)
        a, b = fx + ro - 0.5, nx - ro + 0.5
    if b > a:
        r.line([[a - 0.5, cy - ro * 0.25], [b + 0.5, cy - ro * 0.25]], "$line", LW[ctx.style], smooth=False)


def cardigan(ctx):
    """Buttons down the cardigan's front edge."""
    x0, x1, top, waist, hem = ctx.torso
    r = ctx.r
    rad = {"rounded": 2.2, "simple": 2.2, "professional": 1.3}[ctx.style]
    if ctx.view == "side":
        x = x1 - rad - {"rounded": 4.0, "simple": 3.0, "professional": 3.0}[ctx.style]
        ys = [top + (hem - top) * f for f in (0.42, 0.68)]
    else:
        x = (x0 + x1) / 2 + (1.5 if ctx.view == "three_quarter" else 0) + (3 if ctx.style == "rounded" and ctx.view == "three_quarter" else 0)
        ys = [top + (hem - top) * f for f in (0.36, 0.58, 0.8)]
    for y in ys:
        if ctx.style == "simple":
            r.poly(PB.chamfer([[x - rad, y - rad], [x + rad, y - rad], [x + rad, y + rad], [x - rad, y + rad]], 0.8),
                   BTN[ctx.style], stroke="none")
        else:
            r.circle(x, y, rad, BTN[ctx.style], stroke="none")


GREY = {"light": "#9a958f", "medium_light": "#86817b", "medium": "#e8e4df", "medium_dark": "#cfcbc5",
        "dark": "#cfcbc5"}

TILT = {"side": 19.0, "three_quarter": 9.0, "front": 3.0}


def cane(ctx):
    """A walking cane: crook over the fist, shaft down to just above the ground."""
    hx, hy, hr = ctx.hand
    w = CANE_W[ctx.style]
    out = 1.0 if ctx.view != "front" else (-1.0 if hx < 0 else 1.0)
    top = hy - hr * 1.25
    R = hr * 0.95 + w * 0.35
    if ctx.view == "front":
        R *= 0.7
    sx = hx - out * R * 0.1
    arc = [[sx + out * R - out * R * math.cos(math.radians(a)), top - R * math.sin(math.radians(a))]
           for a in range(0, 181, 20)]
    L = -hy - 1.5 - w * 0.5
    pts = [[sx, hy + L]] + arc + [[arc[-1][0], top + R * 0.6]]
    t = math.radians(TILT[ctx.view] * (1 if ctx.view == "front" and hx >= 0 else 1))
    c, s_ = math.cos(t), math.sin(t)
    pts = [[hx + (x - hx) * c - (y - hy) * s_, hy + (x - hx) * s_ + (y - hy) * c] for x, y in pts]
    if ctx.style == "simple":
        ctx.r.poly(thick(pts, w, join="mitre", cap="butt"), "$shoe")
    elif ctx.style == "rounded":
        ctx.r.poly(PB.even(thick(pts, w), 2.5), "$shoe", smooth=True)
    else:
        ctx.r.poly(thick(pts, w), "$shoe")


def build(style: str):
    outfit = PB.Outfit(top="jacket", sleeves="long", colours=COLOURS[style], details=cardigan, headwear=glasses,
                       prop=cane, prop_behind=True)
    r = PB.build(style, META, preset="older", outfit=outfit)
    # grey hair is the role: the renderer turns hair that melts into the skin tone black, so each tone carries
    # a grey with enough contrast (a hair colour param still wins when it comes after skin_tone)
    for tone, grey in GREY.items():
        r.data["variants"]["skin_tone"][tone].setdefault("colours", {})["hair"] = grey
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
