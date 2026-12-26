#!/usr/bin/env python3
""""astronaut" in every style (rounded, simple, professional) on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard variants come from
``_person_base.py``; this role adds the spacesuit (white suit, grey gloves and boots, chest control box, mission
patch, waist ring, life-support pack) and the helmet: a bubble shell with a face window (part ``headwear``; variant
headwear none = bare head) and a visor (part ``visor``) with states ``open`` (raised on the shell, face shows) and
``closed`` (down over the window).

    python scripts/dev/assets/items/astronaut.py --variants            # sheets + variant grids, no save
    python scripts/dev/assets/items/astronaut.py --style simple --save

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
from outis_anim import chord_split, ellipse_points  # noqa: E402

META = dict(id="astronaut", name="astronaut", emoji="1F9D1 200D 1F680", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=178, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["astronaut", "space", "spacesuit", "helmet", "people", "role", "job", "character"],
            aliases=["spaceman", "spacewoman", "cosmonaut"])

SUIT = {
    "rounded": {"shirt": "#f4f6fa", "trousers": "#f4f6fa", "shoe": "#9aa3ad", "glove": "#9aa3ad",
                "scarf": "#ff7a2e", "visor": "#34507e", "line": "#323a48"},
    "simple": {"shirt": "#f2f4f7", "trousers": "#f2f4f7", "shoe": "#9aa3ad", "glove": "#9aa3ad",
               "scarf": "#ff9a2e", "visor": "#34507e", "line": "#4a5466"},
    "professional": {"shirt": "#eef0f3", "trousers": "#eef0f3", "shoe": "#9b9ea3", "glove": "#9b9ea3",
                     "scarf": "#d9843a", "visor": "#2c4c7c", "line": "#3b4452"},
}

SHELL = {"side": (-0.06, 1.3, 1.24, 0.06), "front": (0.0, 1.3, 1.24, 0.06), "three_quarter": (-0.04, 1.3, 1.24, 0.06)}
WINDOW = {"side": (0.5, 0.6, 0.74, 0.12), "front": (0.0, 0.9, 0.78, 0.12), "three_quarter": (0.3, 0.82, 0.76, 0.12)}
VISOR_UP = {"side": (-118, -42), "front": (-148, -32), "three_quarter": (-136, -36)}


def _n(style, big=True):
    return 12 if style == "simple" else 48 if big else 32


def _ell(style, cx, cy, rx, ry, big=True):
    return [[round(x, 2), round(y, 2)] for x, y in ellipse_points(cx, cy, rx, ry, _n(style, big))]


def _shell(ctx):
    hcx, hcy, rx, ry = ctx.head
    dx, sx, sy, dy = SHELL[ctx.view]
    return hcx + dx * rx, hcy + dy * ry, sx * rx, sy * ry


def _window(ctx):
    hcx, hcy, rx, ry = ctx.head
    dx, wx, wy, dy = WINDOW[ctx.view]
    return hcx + dx * rx, hcy + dy * ry, wx * rx, wy * ry


def helmet(ctx):
    """Bubble shell with the face window cut out (a see-through hole, one outline round each edge), a grey neck
    ring at the bottom."""
    r, st = ctx.r, ctx.style
    cx, cy, sx, sy = _shell(ctx)
    wx, wy, wrx, wry = _window(ctx)
    r.poly(_ell(st, cx, cy, sx, sy), "$shirt", smooth=st != "simple",
           holes=[_ell(st, wx, wy, wrx, wry, False)])
    hcx, hcy, rx, ry = ctx.head
    by = cy + sy * 0.8
    bw = sx * (0.4 if st == "simple" else 0.46)
    bh = max(ry * 0.2, 4.5 if st != "professional" else 2.6)
    ring = [[cx - bw, by - bh * 0.5], [cx + bw, by - bh * 0.5], [cx + bw * 0.92, by + bh * 0.6],
            [cx - bw * 0.92, by + bh * 0.6]]
    ctx.pen.shape(ring, "$shoe", tight=True, stroke="none")
    if st == "professional":
        g = ellipse_points(cx - sx * 0.52, cy - sy * 0.55, sx * 0.09, sy * 0.2, 16, -35)
        r.poly(g, "$shirt.light", smooth=True, stroke="none")
    elif st == "simple":
        pts = _ell(st, cx, cy, sx, sy)
        _lit, dark = chord_split(pts, (cx + sx * 0.2, cy + sy * 1.2), (cx + sx * 1.2, cy + sy * 0.05), least=5)
        if dark:
            r.poly(dark, "$shirt.shade", stroke="none")


def visor_up(ctx):
    """The raised visor: a band on the shell's top front (outline in, stroke none)."""
    cx, cy, sx, sy = _shell(ctx)
    a0, a1 = VISOR_UP[ctx.view]
    ins = 2.2 if ctx.style != "professional" else 1.2
    th = 0.26
    n = 9 if ctx.style == "simple" else 18
    outer = [[cx + (sx - ins) * math.cos(math.radians(a0 + (a1 - a0) * i / (n - 1))),
              cy + (sy - ins) * math.sin(math.radians(a0 + (a1 - a0) * i / (n - 1)))] for i in range(n)]
    inner = [[cx + (sx * (1 - th)) * math.cos(math.radians(a1 - (a1 - a0) * i / (n - 1))),
              cy + (sy * (1 - th)) * math.sin(math.radians(a1 - (a1 - a0) * i / (n - 1)))] for i in range(n)]
    ctx.r.poly(outer + inner, "$visor", smooth=ctx.style != "simple", stroke="none")


def visor_down(ctx):
    """The closed visor: fills the face window (a little past its rim)."""
    r, st = ctx.r, ctx.style
    wx, wy, wrx, wry = _window(ctx)
    pts = _ell(st, wx, wy, wrx + 1.2, wry + 1.2, False)
    r.poly(pts, "$visor", smooth=st != "simple", stroke="none")
    if st == "professional":
        g = ellipse_points(wx - wrx * 0.35, wy - wry * 0.4, wrx * 0.12, wry * 0.32, 16, -30)
        r.poly(g, "$visor.light", smooth=True, stroke="none")
    elif st == "simple":
        _lit, dark = chord_split(pts, (wx - wrx * 0.2, wy + wry * 1.2), (wx + wrx * 1.2, wy - wry * 0.1), least=5)
        if dark:
            r.poly(dark, "$visor.shade", stroke="none")


def suit_details(ctx):
    """Torso: life-support pack on the back (side / three-quarter), chest control box, mission patch, waist ring."""
    r, pen, st, v = ctx.r, ctx.pen, ctx.style, ctx.view
    x0, x1, top, waist, hem = ctx.torso
    w = x1 - x0
    h = waist - top
    pro = st == "professional"
    if ctx.gender == "person":
        _CTX[(st, "torso", v)] = ctx.torso
    if v == "side":
        bx1 = x1 - w * 0.06
        box = [[bx1 - w * 0.34, top + h * 0.38], [bx1, top + h * 0.38], [bx1, top + h * 0.68],
               [bx1 - w * 0.34, top + h * 0.68]]
        pen.shape(box, "$shoe", tight=True)
    else:
        c = (x0 + x1) / 2 + (w * 0.08 if v == "three_quarter" else 0)
        bw = w * 0.3
        box = [[c - bw / 2, top + h * 0.42], [c + bw / 2, top + h * 0.42], [c + bw / 2, top + h * 0.7],
               [c - bw / 2, top + h * 0.7]]
        pen.shape(box, "$shoe", tight=True, stroke="none")
        pr = max(w * 0.085, 3.4 if pro else 4.6)
        pcx = c - bw / 2 - pr * 1.6 if v == "front" else c - bw / 2 - pr * 1.4
        r.poly(ellipse_points(pcx, top + h * 0.3, pr, pr, 10 if st == "simple" else 20), "$scarf",
               smooth=st != "simple", stroke="none")
    if v == "side":
        pr = max(w * 0.11, 3.4 if pro else 4.6)
        r.poly(ellipse_points(x1 - w * 0.2, top + h * 0.2, pr, pr, 10 if st == "simple" else 20), "$scarf",
               smooth=st != "simple", stroke="none")
    bh = 3.0 if pro else 5.0
    yb = hem - bh - (0.5 if pro else 1.0)
    inset = 1.2 if pro else 2.0
    xa, xb = x0 + inset, x1 - inset
    pen.shape([[xa, yb], [xb, yb], [xb, yb + bh], [xa, yb + bh]], "$shoe", tight=True, stroke="none")


def build(style: str):
    outfit = PB.Outfit(top="shirt", sleeves="long", bottom="trousers", shoes="shoes", colours=dict(SUIT[style]),
                       details=suit_details, headwear=helmet, collar=False)
    r = PB.build(style, META, preset="adult", outfit=outfit, hair="cropped")
    parts = {p["id"]: p for p in r.data["parts"]}
    # gloves: the hands keep the skeleton's drawing, in the glove slot (skin_tone never recolours them)
    for hid in ("hand_l", "hand_r"):
        p = parts[hid]
        for d in [{"shapes": p["shapes"]}] + list((p.get("swaps") or {}).values()):
            for sh in d["shapes"]:
                if isinstance(sh.get("fill"), str) and sh["fill"].startswith("$skin"):
                    sh["fill"] = sh["fill"].replace("$skin", "$glove")
    for d in [{"shapes": parts["neck"]["shapes"]}] + list((parts["neck"].get("swaps") or {}).values()):
        for sh in d["shapes"]:
            if isinstance(sh.get("fill"), str) and sh["fill"].startswith("$skin"):
                sh["fill"] = "$shoe"
    head, hw = parts["head"], parts["headwear"]
    cur_ctx = _ctx_factory(style, r, head)
    r.part("visor", list(hw["joint"]), parent="headwear", z=14)
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        visor_up(cur_ctx(v))
        PB.into(r, "closed", v)
        visor_down(cur_ctx(v))
        PB.into(r, "none", v)
    r.draw()
    for v in PB.VIEWS:
        pose = r.data["views"][v]
        hw_pose = pose.get("headwear") or {}
        vp = {"swap": v}
        if isinstance(hw_pose, dict) and "joint_x" in hw_pose:
            vp["joint_x"] = hw_pose["joint_x"]
        pose["visor"] = vp
    sp = parts["spine"]
    r.part("pack", list(sp["joint"]), parent="spine", z=4.8)
    pen = cur_ctx("side").pen
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        if v == "front":
            continue
        x0, x1, top, waist, hem = _CTX[(style, "torso", v)]
        w, h = x1 - x0, waist - top
        pw = w * {"rounded": 0.42, "simple": 0.36, "professional": 0.3}[style] * (1 if v == "side" else 0.6)
        pack = [[x0 - pw, top + h * 0.04], [x0 + w * 0.25, top + h * 0.04], [x0 + w * 0.25, waist - h * 0.08],
                [x0 - pw, waist - h * 0.08]]
        pen.shape(pack, "$shoe" if v == "side" else "$shoe.shade", tight=True)
    r.draw()
    for v in PB.VIEWS:
        pose = r.data["views"][v]
        pp = {"swap": v}
        spp = pose.get("spine")
        if isinstance(spp, dict) and "joint_x" in spp:
            pp["joint_x"] = spp["joint_x"]
        pose["pack"] = pp
    r.state("open", {"visor": {"swap": "plain"}})
    r.state("closed", {"visor": {"swap": "closed"}})
    # woman: hair stays tucked in the helmet (long hair would hang out below the shell); body cut + lashes
    # remain
    wv = r.data["variants"]["gender"]["woman"]
    wv.get("swaps", {}).pop("hair", None)
    r.variant("headwear", "none", swaps={"headwear": "none", "visor": "none"})
    r.data["description"] = r.data["description"].replace("variants gender", "helmet visor states open / closed; "
                                                         "variants gender")
    return r


_CTX = {}


def _ctx_factory(style, r, head):
    """Ctx per view for the visor (the helmet callable's own ctx, captured while the base drew it)."""
    def get(v):
        c = _CTX[(style, v)]
        c.r = r
        return c
    return get


def _capture(fn):
    def wrapped(ctx):
        _CTX[(ctx.style, ctx.view)] = PB.Ctx(ctx.r, ctx.pen, ctx.style, ctx.view, ctx.gender, ctx.P, ctx.head,
                                             ctx.torso, ctx.hand, ctx.k, ctx.lw)
        return fn(ctx)
    return wrapped


helmet = _capture(helmet)


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
