#!/usr/bin/env python3
"""The bison in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/bison.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/bison.py --style simple --save  # check, and save when the self-check is clear

American bison: a tall shoulder hump with a dark shaggy cape over the hump, neck, head and upper forelegs, a lighter
short tan-brown coat on the low, narrow hindquarters (the back slopes down from the hump to the rump), a massive
head carried low and forward with a woolly crown, a beard under the chin, short black horns curving up out of the
crown, small ears under them, a thin tail with a dark tuft, short legs with dark hooves. Front view: the hump over
the big head, horns out to the sides, beard below, forelegs apart, hind legs peeking out wider behind.
Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, shade_split  # noqa: E402

META = dict(id="bison", name="bison", emoji="1F9AC", group="animals_nature", subgroup="animal-mammal",
            tags=["bison", "buffalo", "animal", "mammal", "prairie", "wild", "cattle"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=2, aliases=["buffalo"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "beard": ("head", 5),
    "eye_r": ("head", 9), "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", 1),
    "tail_2": ("tail_1", 1), "tail_3": ("tail_2", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
EXTRA = {"beard"}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "tail_3": -14, "ear_l": 5, "ear_r": 5, "neck": 1,
           "beard": 5}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l", "beard"]
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent,
                  std=None if pid in EXTRA else pid, z=z)


def front_view(r, z=None):
    z = FRONT_Z if z is None else z
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": z[p["id"]]} if p["id"] in z else {})}
    return r.view("front", pose)


def mirror(pts, cx=0.0):
    return [[2 * cx - x, y] for x, y in pts]


def sym(half, cx=0.0):
    """A symmetric outline from its right half (top to bottom, x >= cx)."""
    return [[x, y] for x, y in half] + [[2 * cx - x, y] for x, y in reversed(half)]


def seg(a, b, w0, w1, ext=2.0):
    """A tapered quad from joint a to b, reaching ext past a into the parent."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    nx, ny = -uy, ux
    a2 = (a[0] - ux * ext, a[1] - uy * ext)
    b2 = (b[0] + ux * ext * 0.3, b[1] + uy * ext * 0.3)
    return [[a2[0] + nx * w0 / 2, a2[1] + ny * w0 / 2], [b2[0] + nx * w1 / 2, b2[1] + ny * w1 / 2],
            [b2[0] - nx * w1 / 2, b2[1] - ny * w1 / 2], [a2[0] - nx * w0 / 2, a2[1] - ny * w0 / 2]]


def sh(pts, dx=0.0, dy=0.0):
    return [[x + dx, y + dy] for x, y in pts]


def eyes(r, ex, ey, fxs, fy, eye, blink):
    """eye_r: the near eye (side) / both eyes (front), open + closed."""
    part(r, "eye_r", (ex, ey))
    eye(r, ex, ey)
    r.draw("front")
    for x in fxs:
        eye(r, x, fy)
    r.draw("closed")
    blink(r, ex, ey)
    r.draw("closed@front")
    for x in fxs:
        blink(r, x, fy)
    r.draw()


def horn_ear(r, base, horn, ear, inner=None, horn_fill="$horn"):
    """An ear part carrying its side's horn: the horn's base-fill copy first (stroked: it joins the silhouette and
    keeps the part's first fill), the ear, its inside, then the horn colour laid on unstroked.
    horn / ear / inner: callables (fill, kw) drawing one shape."""
    if horn:
        horn(base, {})
    ear(base, {})
    if inner:
        inner("$inner", NONE)
    if horn:
        horn(horn_fill, NONE)


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-34, -62)).ellipse(-38, -63, 28, 24, "$coat").ellipse(-16, -64, 22, 22, "$coat")
    r.draw("front").ellipse(0, -68, 19, 20, "$coat").draw()
    part(r, "chest", (12, -72)).ellipse(10, -80, 38, 41, "$fur")
    r.draw("front").ellipse(0, -90, 23, 30, "$fur").draw()
    part(r, "neck", (40, -70)).ellipse(44, -62, 16, 22, "$fur", rotate=25)
    r.draw("front").draw()
    part(r, "head", (52, -70))
    r.circle(64, -62, 20, "$fur")
    r.ellipse(80, -51, 11, 10, "$fur").ellipse(80, -51, 11, 10, "$muzzle", **NONE)
    r.ellipse(87, -54, 2.6, 2.2, "$nose", **NONE)
    r.line([[79, -44.5], [84, -43.5], [89, -45.5]], "$line", 2.6)
    r.draw("front")
    r.circle(0, -60, 20, "$fur")
    r.ellipse(0, -46, 13, 9, "$fur").ellipse(0, -46, 13, 9, "$muzzle", **NONE)
    for m in (1, -1):
        r.ellipse(m * 5, -48, 2.6, 2.2, "$nose", **NONE)
    r.line([[-5, -41], [0, -40], [5, -41]], "$line", 2.6)
    r.draw()
    eyes(r, 71, -66, (-9, 9), -64, lambda r_, x, y: RD.eye(r_, x, y, 3.4, 4.3),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.4))
    # beard: a round tuft hanging under the chin
    part(r, "beard", (64, -44)).ellipse(64, -38, 8, 11, "$fur")
    r.draw("front").ellipse(0, -38, 8, 7, "$fur").draw()
    NH = [[60, -78], [63, -88], [68, -94], [72, -93], [69, -86], [67, -77]]
    FH = [[15, -68], [26, -72], [34, -80], [37, -90], [32, -89], [29, -79], [20, -62]]

    def poly(pts, **kw):
        return lambda f, k: r.poly(pts, f, smooth=True, **{**kw, **k})

    def ell(*a, **kw):
        return lambda f, k: r.ellipse(*a, f, **{**kw, **k})
    part(r, "ear_l", (54, -72))
    horn_ear(r, "$fur.shade", poly(sh(NH, -9, 1)), ell(44, -72, 8, 4.4, rotate=-12), horn_fill="$horn.shade")
    r.draw("front")
    horn_ear(r, "$fur", poly(mirror(FH)), ell(-24, -58, 8, 4.6, rotate=-15))
    r.draw()
    part(r, "ear_r", (54, -68))
    horn_ear(r, "$fur", poly(NH), ell(46, -66, 8.5, 4.6, rotate=-10))
    r.draw("front")
    horn_ear(r, "$fur", poly(FH), ell(24, -58, 8, 4.6, rotate=15))
    r.draw()
    # tail: thin, hangs from the top of the rump, three tapering pills and a dark tuft
    part(r, "tail_1", (-62, -76)).capsule([-62, -76], [-67, -62], 4.4, 3.0, "$coat")
    r.draw("front").draw()
    part(r, "tail_2", (-67, -62)).capsule([-67, -62], [-69, -50], 3.0, 2.2, "$coat")
    r.draw("front").draw()
    part(r, "tail_3", (-69, -50))
    tuft = "M -69 -53 Q -66 -46 -66.5 -40 L -69 -28 L -71.5 -40 Q -72 -46 -69 -53 Z"
    r.path(tuft, "$coat").path(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        ff = "$fur.shade" if far else "$fur"
        hf = "$coat.shade" if far else "$coat"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 26 + dx, -42 + dx
        Lf, Lh = 8.0, 6.8
        ffx = 20 if far else -20
        part(r, f"arm_upper_{s}", (fx, -54)).capsule([fx, -56], [fx, -26], Lf + 1.5, Lf, ff)
        r.draw("front").capsule([ffx, -50], [ffx, -26], Lf, Lf, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -26)).capsule([fx, -26], [fx, -7], Lf - 1, Lf - 1.5, ff)
        r.draw("front").capsule([ffx, -26], [ffx, -7], Lf - 1, Lf - 1.5, "$fur").draw()
        part(r, f"hand_{s}", (fx, -6)).ellipse(fx + 2, -5, Lf + 1.5, 5, ff)
        r.ellipse(fx + 2, -5, Lf + 1.5, 5, hoof, **NONE)
        r.draw("front").ellipse(ffx, -5, Lf, 5, "$fur").ellipse(ffx, -5, Lf, 5, "$hoof", **NONE).draw()
        hfx = 22 if far else -22
        part(r, f"leg_upper_{s}", (hx, -58)).capsule([hx + 2, -60], [hx - 1, -28], Lh + 3, Lh, hf)
        r.draw("front").capsule([hfx, -46], [hfx, -26], Lh - 0.5, Lh - 1, "$coat.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 1, -28)).capsule([hx - 1, -28], [hx, -7], Lh, Lh - 0.5, hf)
        r.draw("front").capsule([hfx, -26], [hfx, -7], Lh - 1, Lh - 1.5, "$coat.shade").draw()
        part(r, f"foot_{s}", (hx, -6)).ellipse(hx + 2, -5, Lh + 2.5, 5, hf)
        r.ellipse(hx + 2, -5, Lh + 2.5, 5, hoof, **NONE)
        r.draw("front").ellipse(hfx, -5, Lh + 0.5, 4.5, "$coat.shade")
        r.ellipse(hfx, -5, Lh + 0.5, 4.5, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block hooves, one chord shade ───

def _shade(r, pts, a, b, fill, least=6):
    """The lit shape, then its straight-chord shade (lower right) laid on unstroked."""
    _lit, dark = shade_split(pts, a, b, least=least)
    if dark:
        r.poly(dark, fill, **NONE)


def draw_simple(r):
    import dog as D
    hips = [[10, -94], [-20, -92], [-44, -90], [-62, -84], [-72, -72], [-72, -56], [-64, -46], [-46, -40],
            [-20, -40], [10, -42]]
    part(r, "hips", (-36, -66)).poly(hips, "$coat")
    _shade(r, hips, (-76, -54), (10, -46), "$coat.shade")
    r.draw("front")
    rb = [[-16, -86], [16, -86], [22, -74], [22, -58], [16, -50], [-16, -50], [-22, -58], [-22, -74]]
    r.poly(rb, "$coat").draw()
    chest = [[-32, -60], [-30, -90], [-18, -114], [2, -128], [24, -128], [42, -116], [54, -96], [58, -74],
             [54, -52], [40, -40], [10, -36], [-24, -40]]
    part(r, "chest", (14, -78)).poly(chest, "$fur")
    _shade(r, chest, (58, -88), (-6, -36), "$fur.shade")
    r.draw("front")
    fc = sym([[0, -130], [14, -128], [26, -116], [30, -96], [28, -74], [20, -58], [0, -54]])
    r.poly(fc, "$fur")
    _shade(r, fc, (30, -86), (4, -54), "$fur.shade")
    r.draw()
    part(r, "neck", (46, -72)).poly([[38, -96], [58, -94], [70, -70], [64, -42], [42, -44]], "$fur")
    r.draw("front").draw()
    head = [[54, -92], [74, -96], [90, -88], [100, -72], [104, -56], [100, -42], [86, -38], [70, -42], [56, -54],
            [50, -72]]
    muz = [[92, -64], [102, -62], [104, -52], [100, -42], [88, -40], [86, -52]]
    part(r, "head", (56, -76)).poly(head, "$fur")
    _shade(r, head, (104, -58), (64, -40), "$fur.shade")
    r.poly(muz, "$muzzle", **NONE)
    r.poly([[97, -59], [102, -58], [102, -54], [97, -54]], "$nose", **NONE)
    r.line([[88, -45], [94, -43.5], [100, -45.5]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -96], [14, -96], [22, -86], [24, -64], [20, -48], [14, -38], [0, -36]])
    fm = sym([[0, -56], [12, -56], [14, -46], [10, -38], [0, -36.5]])
    r.poly(fh, "$fur")
    _shade(r, fh, (24, -60), (2, -36), "$fur.shade")
    r.poly(fm, "$muzzle", **NONE)
    for m in (1, -1):
        r.poly(sh([[-2.5, -2.5], [2.5, -2.5], [2.5, 2.5], [-2.5, 2.5]], m * 6, -49), "$nose", **NONE)
    r.line([[-5, -41], [0, -40], [5, -41]], "$line", 2.4)
    r.draw()
    eyes(r, 80, -72, (-11, 11), -70, lambda r_, x, y: D._eye_plain(r_, x, y, 50),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 50))
    # beard: a pointed block hanging under the chin
    part(r, "beard", (78, -42)).poly([[68, -46], [88, -44], [84, -30], [76, -20], [70, -30]], "$fur")
    r.draw("front").poly([[-10, -40], [10, -40], [8, -26], [0, -16], [-8, -26]], "$fur").draw()
    hn = [[66, -92], [74, -94], [78, -106], [76, -114], [72, -106]]
    fhorn = [[18, -84], [28, -90], [32, -102], [30, -108], [24, -96], [16, -90]]
    ear = [[60, -80], [44, -86], [42, -78], [58, -72]]
    fear = [[20, -72], [36, -76], [36, -66], [20, -64]]

    def poly(pts):
        return lambda f, k: r.poly(pts, f, **k)
    part(r, "ear_l", (60, -84))
    horn_ear(r, "$fur.shade", poly(sh(hn, -9, 1)), poly(sh(ear, -2, -6)), horn_fill="$horn.shade")
    r.draw("front")
    horn_ear(r, "$fur", poly(mirror(fhorn)), poly(mirror(fear)))
    r.draw()
    part(r, "ear_r", (62, -80))
    horn_ear(r, "$fur", poly(hn), poly(ear))
    r.draw("front")
    horn_ear(r, "$fur", poly(fhorn), poly(fear))
    r.draw()
    # tail: three thin tapered quads hanging from the rump, a dark pointed tuft
    part(r, "tail_1", (-68, -78)).poly(seg((-68, -78), (-75, -64), 7.6, 5.6, ext=3), "$coat")
    r.draw("front").draw()
    part(r, "tail_2", (-75, -64)).poly(seg((-75, -64), (-77, -50), 5.6, 4.6, ext=2), "$coat")
    r.draw("front").draw()
    part(r, "tail_3", (-77, -50)).poly(seg((-77, -50), (-77, -42), 4.6, 4.2, ext=2), "$coat")
    tuft = [[-79.2, -45], [-74.8, -45], [-74.4, -36], [-77, -24], [-79.6, -36]]
    r.poly(tuft, "$coat").poly(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -11, True), ("r", 0, False)):
        ff = "$fur.shade" if far else "$fur"
        hf = "$coat.shade" if far else "$coat"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 32 + dx, -48 + dx * 0.6
        fxf = 16 if far else -16
        part(r, f"arm_upper_{s}", (fx, -54)).poly(seg((fx, -58), (fx, -26), 19, 13, ext=8), ff)
        r.draw("front").poly(seg((fxf, -52), (fxf, -26), 15, 12, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -26)).poly(seg((fx, -26), (fx + 1, -8), 12, 10.5, ext=3), ff)
        r.draw("front").poly(seg((fxf, -26), (fxf, -8), 12, 10.5, ext=3), "$fur").draw()
        hfo = [[fx - 6, 0], [fx - 6, -9], [fx + 7, -9], [fx + 8, 0]]
        part(r, f"hand_{s}", (fx + 1, -8)).poly([[fx - 6, 0], [fx - 4.2, -12], [fx + 6.2, -12], [fx + 8, 0]], ff)
        r.poly(hfo, hoof, **NONE)
        fhf = [[fxf - 7, 0], [fxf - 6.5, -9], [fxf + 6.5, -9], [fxf + 7, 0]]
        r.draw("front").poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 19 if far else -19
        thigh = [[hx + 14, -84], [hx + 10, -56], [hx + 5, -30], [hx - 6, -30], [hx - 13, -56], [hx - 16, -78]]
        part(r, f"leg_upper_{s}", (hx, -66)).poly(thigh, hf)
        r.draw("front").poly(seg((hfx, -48), (hfx, -28), 10, 9.5, ext=2), "$coat.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -30)).poly(seg((hx, -32), (hx + 1, -8), 11, 9.5, ext=3), hf)
        r.draw("front").poly(seg((hfx, -28), (hfx, -8), 9.5, 9, ext=3), "$coat.shade").draw()
        hh = [[hx - 5, 0], [hx - 5, -9], [hx + 7, -9], [hx + 8, 0]]
        part(r, f"foot_{s}", (hx + 1, -8)).poly([[hx - 5, 0], [hx - 4.2, -12], [hx + 5.2, -12], [hx + 8, 0]], hf)
        r.poly(hh, hoof, **NONE)
        fhh = [[hfx - 6, 0], [hfx - 5.5, -9], [hfx + 5.5, -9], [hfx + 6, 0]]
        r.draw("front").poly(fhh, "$coat.shade")
        r.poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real bison contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[10, -134], [-16, -130], [-44, -125], [-68, -121], [-84, -114], [-92, -100], [-92, -84], [-84, -70],
            [-64, -62], [-36, -60], [10, -62], [16, -96]]
    part(r, "hips", (-44, -92)).poly(hips, "$coat", smooth=True)
    r.poly([[-84, -70], [-64, -62], [-36, -60], [10, -62], [10, -69], [-36, -68], [-64, -70], [-80, -76]],
           "$coat.shade", smooth=True, **NONE)
    r.draw("front")
    rb = [[-20, -124], [20, -124], [28, -108], [30, -88], [26, -72], [-26, -72], [-30, -88], [-28, -108]]
    r.poly(rb, "$coat", smooth=True).draw()
    chest = [[-28, -132], [-12, -148], [8, -162], [28, -168], [48, -162], [64, -148], [76, -126], [82, -102],
             [78, -78], [66, -60], [42, -54], [14, -56], [-10, -60], [-22, -66], [-30, -74], [-24, -82],
             [-34, -92], [-26, -102], [-36, -112], [-28, -122]]
    part(r, "chest", (22, -100)).poly(chest, "$fur", smooth=True)
    r.poly([[-10, -60], [14, -56], [42, -54], [66, -60], [74, -70], [56, -66], [30, -64], [0, -66]],
           "$fur.shade", smooth=True, **NONE)
    r.poly([[2, -156], [16, -163], [30, -165], [20, -160], [6, -152]], "$fur.light", smooth=True, **NONE)
    r.draw("front")
    fc = sym([[0, -170], [14, -167], [28, -154], [36, -130], [36, -104], [30, -86], [20, -76], [0, -74]])
    r.poly(fc, "$fur", smooth=True)
    r.poly(sym([[0, -80], [22, -80], [30, -86], [20, -76], [0, -74]]), "$fur.shade", smooth=True, **NONE)
    r.draw()
    neck = [[56, -152], [76, -134], [92, -118], [96, -96], [90, -72], [80, -58], [66, -60], [60, -96]]
    part(r, "neck", (78, -100)).poly(neck, "$fur", smooth=True)
    r.draw("front").draw()
    head = [[84, -120], [98, -128], [112, -124], [122, -110], [128, -94], [134, -80], [134, -70], [126, -64],
            [112, -66], [98, -74], [88, -88], [82, -104]]
    muz = [[122, -88], [131, -82], [134, -72], [128, -64], [116, -66], [115, -78]]
    part(r, "head", (90, -100)).poly(head, "$fur", smooth=True).poly(muz, "$muzzle", smooth=True)
    r.poly([[112, -122], [120, -114], [116, -110], [108, -116]], "$fur.light", smooth=True, **NONE)
    r.ellipse(129, -77, 2.4, 1.7, "$nose", rotate=-30, **NONE)
    r.line([[133, -67], [127, -65.6], [120, -66.6]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -128], [14, -128], [24, -118], [26, -98], [20, -80], [14, -66], [0, -62]])
    fm = sym([[0, -80], [12, -80], [15, -72], [12, -64], [0, -61]])
    r.poly(fh, "$fur", smooth=True).poly(fm, "$muzzle", smooth=True)
    r.poly([[-12, -124], [-4, -127], [-8, -120]], "$fur.light", smooth=True, **NONE)
    for m in (1, -1):
        r.ellipse(m * 5.5, -71, 2.4, 1.8, "$nose", rotate=m * 20, **NONE)
    r.line([[-5, -65], [0, -64], [5, -65]], "$line", 1.6)
    r.draw()
    eyes(r, 112, -98, (-12, 12), -98, lambda r_, x, y: D._eye_oval(r_, x, y, 44),
         lambda r_, x, y: D._blink(2)(r_, x, y, 40))
    # beard: a long woolly tuft hanging under the chin and throat
    part(r, "beard", (104, -68)).poly([[92, -78], [114, -68], [110, -54], [104, -40], [96, -48], [90, -62]],
                                      "$fur", smooth=True)
    r.draw("front").poly([[-12, -66], [12, -66], [10, -50], [0, -36], [-10, -50]], "$fur", smooth=True).draw()
    horn = [[92, -118], [99, -121], [102, -130], [101, -140], [97, -134], [94, -126]]
    fhorn = [[20, -112], [28, -118], [34, -128], [34, -138], [30, -130], [22, -122], [16, -118]]
    ear = [[90, -110], [78, -116], [72, -110], [80, -104], [90, -102]]
    fear = [[22, -104], [34, -108], [38, -100], [30, -94], [22, -94]]
    fin = [[25, -102], [33, -104], [35, -100], [30, -97], [25, -97]]

    def poly(pts):
        return lambda f, k: r.poly(pts, f, smooth=True, **k)
    part(r, "ear_l", (90, -112))
    horn_ear(r, "$fur.shade", poly(sh(horn, -8, 1)), poly(sh(ear, -4, -4)), horn_fill="$horn.shade")
    r.draw("front")
    horn_ear(r, "$fur", poly(mirror(fhorn)), poly(mirror(fear)), poly(mirror(fin)))
    r.draw()
    part(r, "ear_r", (92, -108))
    horn_ear(r, "$fur", poly(horn), poly(ear))
    r.ellipse(98, -130, 1.9, 4, "$horn.light", rotate=-15, **NONE)
    r.draw("front")
    horn_ear(r, "$fur", poly(fhorn), poly(fear), poly(fin))
    r.draw()
    # tail: thin, hangs down the rump, three tapering pieces, a dark tuft
    part(r, "tail_1", (-89, -106)).poly(seg((-89, -106), (-96, -86), 5.4, 3.6, ext=2), "$coat", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-96, -86)).poly(seg((-96, -86), (-98, -66), 3.6, 2.9, ext=2), "$coat", smooth=True)
    r.draw("front").draw()
    part(r, "tail_3", (-98, -66)).poly(seg((-98, -66), (-98, -54), 2.9, 2.6, ext=2), "$coat", smooth=True)
    tuft = [[-99.4, -58], [-96.6, -58], [-95.8, -48], [-98, -36], [-100.2, -48]]
    r.poly(tuft, "$coat", smooth=True).poly(tuft, "$tuft", smooth=True, **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        ff = "$fur.shade" if far else "$fur"
        hf = "$coat.shade" if far else "$coat"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 44 + dx, -62 + dx * 0.8
        fxf = 18 if far else -18
        part(r, f"arm_upper_{s}", (fx, -84))
        r.poly([[fx - 13, -90], [fx + 13, -92], [fx + 11, -64], [fx + 6, -36], [fx - 6, -36], [fx - 12, -60]], ff,
               smooth=True)
        r.draw("front").poly(seg((fxf, -70), (fxf, -34), 16, 12, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -36)).poly(seg((fx, -38), (fx + 1, -10), 9.5, 8, ext=3), ff, smooth=True)
        r.draw("front").poly(seg((fxf, -34), (fxf, -10), 10, 9, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -10)).poly(seg((fx + 1, -12), (fx + 2, -7), 8, 8.5, ext=2), ff, smooth=True)
        hfo = [[fx - 4, 0], [fx - 4, -8], [fx + 6, -8], [fx + 9, 0]]
        r.poly(hfo, ff).poly(hfo, hoof, **NONE)
        fhf = [[fxf - 6, 0], [fxf - 5, -8], [fxf + 5, -8], [fxf + 6, 0]]
        r.draw("front").poly(seg((fxf, -12), (fxf, -7), 9, 9.5, ext=2), "$fur", smooth=True).poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 21 if far else -21
        bk = 7 if far else 0
        thigh = [[hx + 20, -110], [hx + 12, -70], [hx + 5, -50], [hx + 4, -36], [hx - 7, -36], [hx - 11, -50],
                 [hx - 22 + bk * 0.6, -78], [hx - 26 + bk, -100]]
        part(r, f"leg_upper_{s}", (hx, -90)).poly(thigh, hf, smooth=True)
        r.draw("front").poly(seg((hfx, -62), (hfx, -32), 11, 9, ext=2), "$coat.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 2, -38)).poly(seg((hx - 2, -40), (hx + 1, -10), 9.5, 8, ext=3), hf,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -32), (hfx, -10), 9, 8, ext=3), "$coat.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -10)).poly(seg((hx + 1, -12), (hx + 2, -7), 8, 8.5, ext=2), hf, smooth=True)
        hh = [[hx - 3, 0], [hx - 3, -8], [hx + 7, -8], [hx + 10, 0]]
        r.poly(hh, hf).poly(hh, hoof, **NONE)
        fhh = [[hfx - 5, 0], [hfx - 4, -8], [hfx + 4, -8], [hfx + 5, 0]]
        r.draw("front").poly(seg((hfx, -12), (hfx, -7), 8, 8, ext=2), "$coat.shade", smooth=True)
        r.poly(fhh, "$coat.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#a65a2a", "coat": "#d99a58", "muzzle": "#6b4a3a", "inner": "#c98a6b", "horn": "#4a4f5a",
                "hoof": "#5d4037", "tuft": "#5d4037", "nose": "#2b2118", "eye": "#2b2118", "line": "#4a2410"},
    "simple": {"fur": "#9e5a2c", "coat": "#d6a066", "muzzle": "#6b4a3a", "inner": "#c98a6b", "horn": "#4a4f5a",
               "hoof": "#5d4037", "tuft": "#5d4037", "nose": "#2b2118", "eye": "#2b2118", "line": "#5e3518"},
    "professional": {"fur": "#7d4e2e", "coat": "#b98a5c", "muzzle": "#5a4438", "inner": "#5a3a28",
                     "horn": "#3e3a38", "hoof": "#4a3f38", "tuft": "#4a3a30", "nose": "#262b33", "eye": "#262b33",
                     "line": "#3a2414"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 190, "w": 262, "d": 110}, "simple": {"h": 190, "w": 270, "d": 110},
        "professional": {"h": 190, "w": 280, "d": 105}}


def _build_body(style: str) -> Rig:
    """One style of the bison: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Bison", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} American bison with a shaggy dark hump, short black horns and "
                             "a beard, side view facing right; front view; walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "bison"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bison-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
