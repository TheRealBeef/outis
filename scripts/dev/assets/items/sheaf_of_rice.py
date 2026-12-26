#!/usr/bin/env python3
"""Sheaf of rice in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making
assets prompt): SKELETON, PROPS per style, one shared ear layout (EARS), draw_<style>(r, J, P),
build(style). A hand-tied bundle of straw standing on its cut ends, a twine band round the waist, ripe grain
ears arching over and drooping on both sides at the top.

    python scripts/dev/assets/items/sheaf_of_rice.py                        # every style: check sheets
    python scripts/dev/assets/items/sheaf_of_rice.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the bundle. Light from the top left: shade on the lower right.
roots (the tied butt end) stays planted; stem_1 (the bundle above the band) sways from the band; each ear is a
stalk (stem_2) and a drooping grain head (stem_3) that trail it with a little lag per ear.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet  # noqa: E402

META = dict(id="sheaf_of_rice", name="sheaf of rice", emoji="1F33E", group="animals_nature", subgroup="plant-other",
            tier=1, tags=["rice", "sheaf", "grain", "harvest", "wheat", "crop", "farm", "autumn", "plant", "nature"],
            kind="plant", template="plant", size_cm={"h": 90, "w": 64}, drawn="side", main="straw",
            aliases=["rice sheaf", "sheaf", "ear of rice", "harvest", "grain"])

EARS = [
    (((-9, -96), (-14, -140), (-40, -152), (-62, -118)), True, 0.12),
    (((8, -96), (14, -142), (40, -156), (62, -122)), True, 0.18),
    (((-4, -96), (-6, -150), (-28, -166), (-46, -136)), False, 0.08),
    (((1, -96), (2, -158), (18, -178), (40, -150)), False, 0.04),
    (((5, -96), (10, -136), (36, -148), (54, -110)), False, 0.14),
]
HEAD_T = 0.40
WAIST_Y = -58
TOP_Y = -100

PROPS = {
    "rounded": {"bw": 31, "ww": 13, "tw": 28, "bh": 13, "sw": 3.4, "gl": 9.0, "gw": 6.0, "n": 2,
                "off": 3.0, "ang": 28},
    "simple": {"bw": 30, "ww": 12, "tw": 27, "bh": 12, "sw": 3.0, "gl": 9.0, "gw": 5.4, "n": 2,
               "off": 3.0, "ang": 30},
    "professional": {"bw": 27, "ww": 11, "tw": 25, "bh": 10, "sw": 1.8, "gl": 6.2, "gw": 3.2, "n": 3,
                     "off": 2.6, "ang": 32},
}


def bez(e, t):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = e[0]
    u = 1 - t
    return (u ** 3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3,
            u ** 3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3)


def tangent(e, t):
    a, b = bez(e, max(0.0, t - 0.01)), bez(e, min(1.0, t + 0.01))
    L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
    return (b[0] - a[0]) / L, (b[1] - a[1]) / L


def rnd(p):
    return [round(p[0], 1), round(p[1], 1)]


def joints(P):
    J = {"roots": (0, 0), "stem_1": (0, WAIST_Y), "band": (0, WAIST_Y)}
    for i, e in enumerate(EARS):
        J[f"ear{i}"] = e[0][0]
        J[f"head{i}"] = bez(e, HEAD_T)
    return J


def skeleton():
    sk = {"roots": (None, None, 1, None), "stem_1": ("roots", "stem_1", 6, 0.0), "band": ("roots", None, 20, None)}
    for i, (_, far, lag) in enumerate(EARS):
        base = 2 + i if far else 8 + 2 * i
        sk[f"ear{i}"] = ("stem_1", "stem_2", base, lag)
        sk[f"head{i}"] = (f"ear{i}", "stem_3", base + 1, lag + 0.06)
    return sk


SKELETON = skeleton()


def part(r, J, pid):
    parent, std, z, lag = SKELETON[pid]
    return r.part(pid, rnd(J[pid]), parent=parent, std=std, z=z, lag=lag)


def ribbon_pts(e, t0, t1, w0, w1, steps=6, cap=True):
    left, right = [], []
    for j in range(steps + 1):
        t = t0 + (t1 - t0) * j / steps
        x, y = bez(e, t)
        tx, ty = tangent(e, t)
        w = w0 + (w1 - w0) * j / steps
        left.append((x - ty * w, y + tx * w))
        right.append((x + ty * w, y - tx * w))
    tip = []
    if cap:
        x, y = bez(e, t1)
        tx, ty = tangent(e, t1)
        tip = [(x + tx * w1, y + ty * w1)]
    return [rnd(p) for p in left + tip + right[::-1]]


def grains(e, P, lo=HEAD_T + 0.04):
    """Grain spots along the head: (centre, angle in degrees, scale), alternating sides, smaller to the tip, plus
    one tip grain on the axis."""
    n = P["n"]
    out = []
    k = 2 * n
    for j in range(k):
        t = lo + (1.0 - lo) * (j + 0.5) / (k + 0.4)
        side = 1 if j % 2 == 0 else -1
        x, y = bez(e, t)
        tx, ty = tangent(e, t)
        nx, ny = -ty * side, tx * side
        sc = 1.0 - 0.22 * (t - lo) / (1 - lo)
        a = math.degrees(math.atan2(ty, tx)) - side * P["ang"]
        cx = x + nx * P["off"] * sc + tx * P["gl"] * 0.3
        cy = y + ny * P["off"] * sc + ty * P["gl"] * 0.3
        out.append(((cx, cy), a, sc))
    x, y = bez(e, 1.0)
    tx, ty = tangent(e, 1.0)
    out.append(((x + tx * P["gl"] * 0.25, y + ty * P["gl"] * 0.25), math.degrees(math.atan2(ty, tx)), 0.8))
    return out


def tones(far):
    return ("$straw.shade", "$grain.shade") if far else ("$straw", "$grain")


def draw_rounded(r, J, P):
    bw, ww, tw, bh = P["bw"], P["ww"], P["tw"], P["bh"]
    low = [(-bw, 0), (-bw + 4, -14), (-ww - 2, WAIST_Y + 14), (-ww, WAIST_Y - 4), (ww, WAIST_Y - 4),
           (ww + 2, WAIST_Y + 14), (bw - 4, -14), (bw, 0)]
    part(r, J, "roots").poly(even(fillet(low, [4, 10, 8, 2, 2, 8, 10, 4]), 3), "$straw", smooth=True)
    r.poly(even([(ww * 0.5, WAIST_Y + 8), (ww + 1, WAIST_Y + 12), (bw - 6, -12), (bw - 5, -4),
                 (bw * 0.45, -4), (ww * 0.35, -30)], 3), "$straw.shade", smooth=True, stroke="none")
    for i, e in enumerate(EARS):
        if e[1]:
            ear_rounded(r, J, P, i, e)
    top = [(-ww, WAIST_Y + 6), (-ww - 1, WAIST_Y - 10), (-tw, TOP_Y + 6), (-tw + 3, TOP_Y - 6), (-8, TOP_Y - 12),
           (8, TOP_Y - 12), (tw - 3, TOP_Y - 6), (tw, TOP_Y + 6), (ww + 1, WAIST_Y - 10), (ww, WAIST_Y + 6)]
    s1 = part(r, J, "stem_1")
    # back straw fan in the shade tone: fills the pockets between the stalks under the heads (thick ink would
    # shut them as holes)
    s1.poly(even(fillet([(-18, TOP_Y), (-20, TOP_Y - 20), (-9, TOP_Y - 38), (5, TOP_Y - 42), (19, TOP_Y - 30),
                         (19, TOP_Y)], [2, 8, 10, 10, 8, 2]), 3), "$straw.shade", smooth=True)
    r.poly(even(fillet(top, [2, 4, 8, 8, 6, 6, 8, 8, 4, 2]), 3), "$straw", smooth=True)
    r.poly(even([(tw * 0.25, WAIST_Y - 8), (ww + 0.5, WAIST_Y - 9), (tw - 4, TOP_Y + 6), (tw - 6, TOP_Y - 1),
                 (tw * 0.55, TOP_Y + 6)], 3), "$straw.shade", smooth=True, stroke="none")
    for i, e in enumerate(EARS):
        if not e[1]:
            ear_rounded(r, J, P, i, e)
    part(r, J, "band").rrect(-ww - 4, WAIST_Y - bh / 2, 2 * ww + 8, bh, bh / 2, "$band")


def ear_rounded(r, J, P, i, e):
    straw, grain = tones(e[1])
    a, b = bez(e, 0.0), bez(e, HEAD_T + 0.05)
    part(r, J, f"ear{i}").capsule(rnd(a), rnd(b), P["sw"], P["sw"] * 0.85, straw)
    h = part(r, J, f"head{i}")
    h.poly(ribbon_pts(e, HEAD_T - 0.02, 1.0, P["sw"] * 0.85, P["sw"] * 0.7), grain, stroke="none")
    for (cx, cy), ang, sc in grains(e, P):
        r.ellipse(round(cx, 1), round(cy, 1), round(P["gl"] * sc, 1), round(P["gw"] * sc, 1), grain,
                  rotate=round(ang, 1))


def chip(c, ang, L, W):
    a = math.radians(ang)
    ux, uy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    prof = [(-1.0, 0.0), (-0.45, 1.0), (0.45, 1.0), (1.0, 0.0), (0.45, -1.0), (-0.45, -1.0)]
    return [rnd((c[0] + ux * L * s + nx * W * w, c[1] + uy * L * s + ny * W * w)) for s, w in prof]


def draw_simple(r, J, P):
    bw, ww, tw, bh = P["bw"], P["ww"], P["tw"], P["bh"]
    low = [(-bw, 0), (-ww - 1, WAIST_Y - 4), (ww + 1, WAIST_Y - 4), (bw, 0)]
    part(r, J, "roots").poly(fillet(low, [2, 1, 1, 2]), "$straw")
    dark = max(chord_split(low, (ww * 0.2, WAIST_Y - 6), (bw * 0.45, 2), least=6),
               key=lambda q: sum(x for x, _ in q) / len(q) if q else -1e9)
    if dark:
        r.poly(dark, "$straw.shade", stroke="none")
    for i, e in enumerate(EARS):
        if e[1]:
            ear_simple(r, J, P, i, e)
    top = [(-ww, WAIST_Y + 6), (-tw, TOP_Y + 4), (-tw + 4, TOP_Y - 6), (-9, TOP_Y - 11), (9, TOP_Y - 11),
           (tw - 4, TOP_Y - 6), (tw, TOP_Y + 4), (ww, WAIST_Y + 6)]
    part(r, J, "stem_1").poly(fillet(top, [1, 2, 2, 2, 2, 2, 2, 1]), "$straw")
    dark = max(chord_split(top, (ww * 0.1, WAIST_Y + 8), (tw * 0.75, TOP_Y - 10), least=6),
               key=lambda q: sum(x for x, _ in q) / len(q) if q else -1e9)
    if dark:
        r.poly(dark, "$straw.shade", stroke="none")
    for i, e in enumerate(EARS):
        if not e[1]:
            ear_simple(r, J, P, i, e)
    part(r, J, "band").rect(-ww - 4, WAIST_Y - bh / 2, 2 * ww + 8, bh, "$band", r=1.5)


def ear_simple(r, J, P, i, e):
    straw, grain = tones(e[1])
    part(r, J, f"ear{i}").poly(ribbon_pts(e, 0.0, HEAD_T + 0.05, P["sw"], P["sw"] * 0.8, steps=3, cap=False), straw)
    h = part(r, J, f"head{i}")
    h.poly(ribbon_pts(e, HEAD_T - 0.02, 1.0, P["sw"] * 0.8, P["sw"] * 0.6, steps=4), grain, stroke="none")
    for c, ang, sc in grains(e, P):
        r.poly(chip(c, ang, P["gl"] * sc, P["gw"] * sc), grain)


def draw_professional(r, J, P):
    bw, ww, tw, bh = P["bw"], P["ww"], P["tw"], P["bh"]
    base = [(-bw + 1, 0)]
    for j in range(1, 9):
        x = -bw + 1 + (2 * bw - 2) * j / 9
        base.append((x - 3, -2.4 if j % 2 else -0.6))
    low = base + [(bw - 1, 0), (bw - 4, -10), (ww + 1, WAIST_Y + 10), (ww, WAIST_Y - 4), (-ww, WAIST_Y - 4),
                  (-ww - 1, WAIST_Y + 10), (-bw + 4, -10)]
    part(r, J, "roots").poly([rnd(p) for p in low], "$straw")
    r.poly([rnd(p) for p in [(ww * 0.3, WAIST_Y + 6), (ww + 0.6, WAIST_Y + 8), (bw - 4.6, -10), (bw - 2, -1),
                             (bw * 0.42, -2.2), (ww * 0.45, -28)]], "$straw.shade", stroke="none")
    for xs in (-0.55, -0.15, 0.5):
        x0, x1 = ww * xs, bw * xs * 0.95
        r.poly([rnd(p) for p in [(x0 - 0.5, WAIST_Y + 8), (x0 + 0.5, WAIST_Y + 8), (x1 + 0.9, -4), (x1 - 0.9, -4)]],
               "$straw.shade", stroke="none")
    for i, e in enumerate(EARS):
        if e[1]:
            ear_professional(r, J, P, i, e)
    top = (f"M{-ww},{WAIST_Y + 6} L{-ww - 0.5},{WAIST_Y - 6} C{-tw + 6},{WAIST_Y - 26} {-tw - 1},{TOP_Y + 14} "
           f"{-tw + 1},{TOP_Y - 2} C{-tw + 4},{TOP_Y - 10} {-10},{TOP_Y - 12} 0,{TOP_Y - 12} "
           f"C{10},{TOP_Y - 12} {tw - 4},{TOP_Y - 10} {tw - 1},{TOP_Y - 2} C{tw + 1},{TOP_Y + 14} "
           f"{tw - 6},{WAIST_Y - 26} {ww + 0.5},{WAIST_Y - 6} L{ww},{WAIST_Y + 6} Z")
    part(r, J, "stem_1").path(top, "$straw")
    r.path(f"M{ww * 0.2},{WAIST_Y - 6} L{ww},{WAIST_Y - 6} C{tw - 6},{WAIST_Y - 26} {tw + 1},{TOP_Y + 14} "
           f"{tw - 1},{TOP_Y - 2} C{tw - 4},{TOP_Y - 7} {tw * 0.5},{TOP_Y - 4} {tw * 0.45},{TOP_Y + 4} "
           f"C{tw * 0.5},{TOP_Y + 22} {ww * 0.6},{WAIST_Y - 22} {ww * 0.2},{WAIST_Y - 6} Z",
           "$straw.shade", stroke="none")
    r.ellipse(-tw * 0.5, TOP_Y + 4, 2.4, 9, "$straw.light", rotate=12, stroke="none")
    for i, e in enumerate(EARS):
        if not e[1]:
            ear_professional(r, J, P, i, e)
    b = part(r, J, "band")
    b.rect(-ww - 3, WAIST_Y - bh / 2, 2 * ww + 6, bh, "$band", r=2)
    for k in range(4):
        x = -ww + 1 + k * (2 * ww - 2) / 3.2
        r.poly([rnd(p) for p in [(x, WAIST_Y - bh / 2 + 1.2), (x + 2.2, WAIST_Y - bh / 2 + 1.2),
                                 (x + 5.0, WAIST_Y + bh / 2 - 1.2), (x + 2.8, WAIST_Y + bh / 2 - 1.2)]],
               "$band.shade", stroke="none")


def ear_professional(r, J, P, i, e):
    straw, grain = tones(e[1])
    part(r, J, f"ear{i}").poly(ribbon_pts(e, 0.0, HEAD_T + 0.05, P["sw"], P["sw"] * 0.85, steps=6, cap=False),
                               straw, smooth=True)
    h = part(r, J, f"head{i}")
    h.poly(ribbon_pts(e, HEAD_T - 0.02, 1.0, P["sw"] * 0.85, P["sw"] * 0.5, steps=6), straw, smooth=True)
    for (cx, cy), ang, sc in grains(e, P):
        r.ellipse(round(cx, 1), round(cy, 1), round(P["gl"] * sc, 1), round(P["gw"] * sc, 1), grain,
                  rotate=round(ang, 1))


COLOURS = {
    "rounded": {"straw": "#f0b040", "grain": "#ffd23f", "band": "#b8702e", "line": "#5a3a10"},
    "simple": {"straw": "#f0b040", "grain": "#ffd23f", "band": "#b8743a", "line": "#7a5414"},
    "professional": {"straw": "#d9a845", "grain": "#e2b843", "band": "#975f3c", "line": "#584018"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft toy bundle with a fat band, pill stalks carrying chubby grain beans",
        "simple": "straight-sided bundle with chord shades, a flat band, six-cornered grain chips",
        "professional": "real bundle with a ragged cut base and twisted twine band, plump pointed grains"}


def droop_dir(e):
    return 1 if e[0][3][0] > e[0][0][0] else -1


def states(r):
    # upright: as drawn; bowed: the ripe heads hang lower (heavy grain / after rain)
    up, bowed = {}, {}
    for i, e in enumerate(EARS):
        d = droop_dir(e)
        up[f"ear{i}"], up[f"head{i}"] = {"rotate": 0}, {"rotate": 0}
        bowed[f"ear{i}"], bowed[f"head{i}"] = {"rotate": d * 8}, {"rotate": d * 22}
    r.state("upright", up)
    r.state("bowed", bowed)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Sheaf of rice", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    states(r)
    r.data["merge_outline"] = ["stem_1"] + [f"ear{i}" for i in range(len(EARS))]
    r.data["description"] = (f"{style.capitalize()} sheaf of rice, side view: {LOOK[style]}; the tied butt (roots) "
                             "and the band stay planted, stem_1 (the bundle above the band) sways, five ears "
                             "(stalk stem_2, drooping grain head stem_3) trail it; states upright / bowed.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "sheaf_of_rice"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"sheaf_of_rice-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
