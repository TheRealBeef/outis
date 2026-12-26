#!/usr/bin/env python3
"""The goat in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours). Same bone structure as
the cow (hoofed plan), so hoofed motions retarget.

    python scripts/dev/assets/items/goat.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/goat.py --style simple --save  # check, and save when the self-check is clear

Domestic goat: tan coat, cream muzzle, a dark chin beard, lean body with a level back, slender legs with dark
hooves, neck carried up so the head sits high, horns sweeping up and back, ears out to the side and drooping a
little, a short tail flicked up. Front view: the head over the chest, horns in a V, ears out, beard under the
muzzle, forelegs apart, hind legs peeking out wider behind.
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

from outis_anim import Rig  # noqa: E402

META = dict(id="goat", name="goat", emoji="1F410", group="animals_nature", subgroup="animal-mammal",
            tags=["goat", "animal", "mammal", "farm", "livestock", "billy goat"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=1, aliases=["billy goat", "nanny goat"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "beard": ("head", 5), "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", 1), "tail_2": ("tail_1", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "ear_l": 5, "ear_r": 5, "neck": 1}
EXTRA = {"beard"}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    std = None if pid in EXTRA else pid
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=std, z=z)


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
    keeps the part's first fill), the ear, its pink inside, then the horn colour laid on unstroked.
    horn / ear / inner: callables (fill, kw) drawing one shape."""
    horn(base, {})
    ear(base, {})
    if inner:
        inner("$inner", NONE)
    horn(horn_fill, NONE)


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-20, -68)).ellipse(-20, -70, 28, 19, "$fur").ellipse(0, -73, 24, 17, "$fur")
    r.draw("front").ellipse(0, -70, 26, 21, "$fur").draw()
    part(r, "chest", (16, -70)).ellipse(16, -72, 26, 20, "$fur")
    r.draw("front").ellipse(0, -64, 20, 17, "$fur").draw()
    part(r, "neck", (34, -86)).ellipse(40, -95, 10, 17, "$fur", rotate=25)
    r.draw("front").draw()
    part(r, "head", (50, -106))
    r.ellipse(54, -112, 21, 20, "$fur")
    r.ellipse(71, -99, 12, 9.5, "$fur").ellipse(71, -99, 12, 9.5, "$muzzle", **NONE)
    r.ellipse(79.5, -102, 2.6, 2.2, "$nose", **NONE)
    r.line([[68.5, -94], [74, -92.8], [79.5, -95]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -108, 18, 18, "$fur")
    r.ellipse(0, -93, 10.5, 8.5, "$fur").ellipse(0, -93, 10.5, 8.5, "$muzzle", **NONE)
    for m in (1, -1):
        r.ellipse(m * 4, -95, 2.4, 2.1, "$nose", **NONE)
    r.line([[-5, -88.8], [0, -87.5], [5, -88.8]], "$line", 2.6)
    r.draw()
    part(r, "beard", (66, -92)).poly([[61, -95], [70, -94], [69, -86], [65, -76], [62, -86]], "$beard",
                                     smooth=True)
    r.draw("front").poly(sym([[0, -91], [5.5, -91], [4.5, -79], [0, -71]]), "$beard", smooth=True).draw()
    eyes(r, 61, -117, (-8, 8), -111, lambda r_, x, y: RD.eye(r_, x, y, 3.6, 4.6),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.6))
    NH = [[50, -128], [51, -135], [47, -141], [40, -145], [33, -144], [39, -139], [43, -134], [43, -127]]
    FH = [[4, -122], [9, -131], [14, -139], [19, -143], [18, -133], [13, -119]]

    def poly(pts, **kw):
        return lambda f, k: r.poly(pts, f, smooth=True, **{**kw, **k})

    def ell(*a, **kw):
        return lambda f, k: r.ellipse(*a, f, **{**kw, **k})
    part(r, "ear_l", (46, -120))
    horn_ear(r, "$fur.shade", poly(sh(NH, -7, 1)), ell(28, -116, 10, 4.6, rotate=-26), horn_fill="$horn.shade")
    r.draw("front")
    horn_ear(r, "$fur", poly(mirror(FH)), ell(-26, -106, 10, 4.8, rotate=-20), ell(-27, -106, 6, 2.6, rotate=-20))
    r.draw()
    part(r, "ear_r", (46, -116))
    horn_ear(r, "$fur", poly(NH), ell(30, -112, 10.5, 5, rotate=-22))
    r.draw("front")
    horn_ear(r, "$fur", poly(FH), ell(26, -106, 10, 4.8, rotate=20), ell(27, -106, 6, 2.6, rotate=20))
    r.draw()
    part(r, "tail_1", (-43, -80)).capsule([-43, -80], [-49, -90], 4.4, 3.4, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-49, -90)).capsule([-49, -90], [-48, -98], 3.4, 2.4, "$fur")
    r.draw("front").draw()
    L = 6.5
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 26 + dx, -32 + dx
        ffx = 17 if far else -17
        part(r, f"arm_upper_{s}", (fx, -62)).capsule([fx, -64], [fx, -38], L + 0.5, L, fill)
        r.draw("front").capsule([ffx, -58], [ffx, -38], L, L, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -38)).capsule([fx, -38], [fx, -8], L, L - 0.5, fill)
        r.draw("front").capsule([ffx, -38], [ffx, -8], L, L - 0.5, "$fur").draw()
        part(r, f"hand_{s}", (fx, -6)).ellipse(fx + 1.5, -5, L + 2, 5, fill)
        r.ellipse(fx + 1.5, -5, L + 2, 5, hoof, **NONE)
        r.draw("front").ellipse(ffx, -5, L + 1, 5, "$fur").ellipse(ffx, -5, L + 1, 5, "$hoof", **NONE).draw()
        hfx = 25 if far else -25
        part(r, f"leg_upper_{s}", (hx, -66)).capsule([hx + 2, -68], [hx - 1, -38], L + 2, L, fill)
        r.draw("front").capsule([hfx, -54], [hfx, -38], L - 0.5, L - 1, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 1, -38)).capsule([hx - 1, -38], [hx, -8], L, L - 0.5, fill)
        r.draw("front").capsule([hfx, -38], [hfx, -8], L - 1, L - 1.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -6)).ellipse(hx + 1.5, -5, L + 2, 5, fill)
        r.ellipse(hx + 1.5, -5, L + 2, 5, hoof, **NONE)
        r.draw("front").ellipse(hfx, -5, L + 0.5, 4.5, "$fur.shade").ellipse(hfx, -5, L + 0.5, 4.5, "$hoof.shade",
                                                                           **NONE)
        r.draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block hooves, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[10, -92], [-24, -93], [-40, -95], [-52, -92], [-58, -84], [-59, -70], [-52, -60], [-36, -56],
            [-12, -55], [10, -56]]
    chest = [[-16, -92], [24, -92], [34, -94], [42, -88], [46, -76], [44, -64], [36, -56], [20, -54], [-16, -55]]
    part(r, "hips", (-22, -74)).poly(hips, "$fur")
    r.poly([[-59, -72], [-52, -60], [-36, -56], [-12, -55], [-12, -60], [-46, -63]], "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-24, -94], [24, -94], [32, -84], [34, -72], [30, -60], [20, -56], [-20, -56], [-30, -60],
              [-34, -72], [-32, -84]]
    r.poly(barrel, "$fur").poly([[34, -72], [30, -60], [20, -56], [8, -56], [32, -73]], "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (18, -74)).poly(chest, "$fur")
    r.poly([[46, -72], [44, -64], [36, -56], [20, -54], [0, -55], [0, -60], [30, -62]], "$fur.shade", **NONE)
    r.draw("front").draw()
    part(r, "neck", (40, -90)).poly([[22, -93], [40, -112], [56, -120], [64, -106], [50, -88], [44, -70],
                                     [32, -76]], "$fur")
    r.draw("front").draw()
    head = [[50, -130], [58, -136], [66, -132], [74, -122], [82, -112], [84, -104], [78, -99], [68, -100],
            [58, -106], [50, -118]]
    muz = [[74, -119], [80, -113], [83, -106], [80, -100], [76, -100], [72, -106]]
    part(r, "head", (56, -118)).poly(head, "$fur")
    r.poly([[84, -104], [78, -99], [68, -100], [58, -106], [55, -112], [66, -105], [80, -103]], "$fur.shade", **NONE)
    r.poly(muz, "$muzzle", **NONE)
    r.poly([[77, -113], [82, -111], [81.5, -106.5], [76.5, -107.5]], "$nose", **NONE)
    r.line([[71, -102], [76, -101], [81, -102.5]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -138], [10, -138], [15, -130], [15, -118], [11, -108], [9, -98], [0, -96]])
    fm = sym([[0, -110], [9, -110], [9.2, -102], [7.6, -97.5], [0, -96.8]])
    r.poly(fh, "$fur")
    r.poly(fm, "$muzzle", **NONE)
    for m in (1, -1):
        r.poly(sh([[-2.4, -2.2], [2.4, -2.2], [2.4, 2.2], [-2.4, 2.2]], m * 4.2, -105), "$nose", **NONE)
    r.line([[-4.5, -100], [0, -99], [4.5, -100]], "$line", 2.4)
    r.draw()
    part(r, "beard", (70, -100)).poly([[65, -104], [75, -103], [73, -92], [67, -83], [64, -94]], "$beard")
    r.draw("front").poly(sym([[0, -101], [5, -101], [4, -88], [0, -79]]), "$beard").draw()
    eyes(r, 65, -122, (-8, 8), -124, lambda r_, x, y: D._eye_plain(r_, x, y, 34),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 34))
    hn = [[56, -134], [61, -140], [59, -148], [51, -154], [41, -157], [48, -150], [53, -143], [52, -133]]
    fhorn = [[4, -136], [10, -137], [16, -146], [21, -157], [15, -153], [8, -144]]
    ear = [[54, -125], [36, -123], [31, -116], [52, -116]]
    fear = [[14, -125], [32, -121], [34, -113], [14, -116]]
    fin = [[17, -122], [29, -119.5], [30.5, -115.5], [17, -118]]

    def poly(pts):
        return lambda f, k: r.poly(pts, f, **k)
    part(r, "ear_l", (54, -124))
    horn_ear(r, "$fur.shade", poly(sh(hn, -8, 1)), poly(sh(ear, -3, -5)), horn_fill="$horn.shade")
    r.draw("front")
    horn_ear(r, "$fur", poly(mirror(fhorn)), poly(mirror(fear)), poly(mirror(fin)))
    r.draw()
    part(r, "ear_r", (54, -120))
    horn_ear(r, "$fur", poly(hn), poly(ear), poly([[50, -123], [38, -121.5], [35, -118], [50, -118]]))
    r.draw("front")
    horn_ear(r, "$fur", poly(fhorn), poly(fear), poly(fin))
    r.draw()
    part(r, "tail_1", (-54, -88)).poly(seg((-54, -88), (-61, -99), 8.5, 5.4, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-61, -99)).poly(seg((-61, -99), (-60, -108), 5.4, 2.2, ext=2), "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 34 + dx, -38 + dx * 0.6
        fxf = 12 if far else -12
        part(r, f"arm_upper_{s}", (fx, -64)).poly(seg((fx, -68), (fx, -40), 14, 10.5, ext=6), fill)
        r.draw("front").poly(seg((fxf, -60), (fxf, -40), 11.5, 10, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -40)).poly(seg((fx, -40), (fx + 1, -10), 10.5, 8.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -40), (fxf, -10), 10, 9, ext=3), "$fur").draw()
        hf = [[fx - 5, 0], [fx - 4.6, -7], [fx + 6, -7], [fx + 7.5, 0]]
        part(r, f"hand_{s}", (fx + 1, -10)).poly([[fx - 5, 0], [fx - 3.6, -12], [fx + 5.6, -12], [fx + 7.5, 0]],
                                                 fill)
        r.poly(hf, hoof, **NONE)
        fhf = [[fxf - 6, 0], [fxf - 5.5, -8], [fxf + 5.5, -8], [fxf + 6, 0]]
        r.draw("front").poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 23 if far else -23
        thigh = [[hx + 14, -90], [hx + 11, -60], [hx + 5, -40], [hx - 5, -40], [hx - 12, -60], [hx - 16, -82]]
        part(r, f"leg_upper_{s}", (hx, -74)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -56), (hfx, -40), 10, 9, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -40)).poly(seg((hx, -42), (hx + 1, -10), 10, 8.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -40), (hfx, -10), 9, 8.5, ext=3), "$fur.shade").draw()
        hh = [[hx - 4, 0], [hx - 3.6, -7], [hx + 7, -7], [hx + 8.5, 0]]
        part(r, f"foot_{s}", (hx + 1, -10)).poly([[hx - 4, 0], [hx - 2.6, -12], [hx + 6.6, -12], [hx + 8.5, 0]], fill)
        r.poly(hh, hoof, **NONE)
        fhh = [[hfx - 5, 0], [hfx - 4.5, -8], [hfx + 4.5, -8], [hfx + 5, 0]]
        r.draw("front").poly(fhh, "$fur.shade")
        r.poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real goat contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[6, -104], [-20, -104], [-44, -105], [-60, -102], [-70, -94], [-74, -82], [-70, -70], [-58, -62],
            [-36, -60], [-10, -60], [8, -62], [12, -84]]
    chest = [[-14, -94], [0, -104], [20, -104], [34, -104.5], [44, -98], [50, -86], [50, -72], [42, -64],
             [22, -61], [-14, -61], [-18, -80]]
    part(r, "hips", (-34, -82)).poly(hips, "$fur", smooth=True)
    r.poly([[-70, -70], [-58, -62], [-36, -60], [-10, -60], [8, -62], [8, -67], [-36, -66], [-60, -69]],
           "$fur.shade", smooth=True, **NONE)
    r.draw("front")
    barrel = [[-26, -106], [26, -106], [35, -94], [38, -80], [34, -68], [24, -62], [-24, -62], [-34, -68],
              [-38, -80], [-35, -94]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[38, -80], [34, -68], [24, -62], [12, -63], [30, -70], [36, -80]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "chest", (20, -84)).poly(chest, "$fur", smooth=True)
    r.poly([[-18, -61], [22, -61], [42, -64], [50, -72], [44, -69], [22, -66], [-18, -66]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    brisket = [[-20, -104], [20, -104], [24, -88], [22, -74], [14, -66], [-14, -66], [-22, -74], [-24, -88]]
    r.poly(brisket, "$fur", smooth=True)
    r.poly([[-14, -82], [14, -82], [16, -77], [8, -72], [-8, -72], [-16, -77]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    neck = [[28, -104.5], [42, -112], [54, -128], [66, -140], [78, -126], [72, -112], [60, -94], [52, -76],
            [44, -72], [36, -92]]
    part(r, "neck", (50, -100)).poly(neck, "$fur", smooth=True)
    r.poly([[70, -110], [60, -94], [52, -76], [47, -74], [56, -92], [66, -108]], "$fur.shade", smooth=True, **NONE)
    r.draw("front").draw()
    head = [[64, -142], [72, -148], [80, -146], [88, -136], [98, -124], [104, -116], [103, -108], [96, -104],
            [86, -106], [76, -112], [66, -122], [62, -132]]
    muz = [[92, -128], [100, -120], [103, -113], [102, -108], [96, -104.5], [88, -108], [90, -118]]
    part(r, "head", (72, -128)).poly(head, "$fur", smooth=True)
    r.poly(muz, "$muzzle", smooth=True)
    r.ellipse(100.5, -116, 2.2, 1.4, "$nose", rotate=-35, **NONE)
    r.ellipse(76, -140, 4.6, 1.6, "$fur.light", rotate=-40, **NONE)
    r.line([[102, -108.6], [97, -107.4], [92, -108.4]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -148], [11, -148], [15, -138], [15, -124], [11, -112], [9, -102], [0, -100]])
    fm = sym([[0, -114], [9, -114], [9.4, -106], [8, -101.5], [0, -100.6]])
    r.poly(fh, "$fur", smooth=True)
    r.poly(fm, "$muzzle", smooth=True)
    for m in (1, -1):
        r.ellipse(m * 4, -108, 2, 1.5, "$nose", rotate=m * 20, **NONE)
    r.ellipse(-5, -143, 4, 1.4, "$fur.light", rotate=-15, **NONE)
    r.line([[-4.5, -103.5], [0, -102.6], [4.5, -103.5]], "$line", 1.6)
    r.draw()
    part(r, "beard", (90, -106)).poly([[84, -109], [94, -107], [93, -95], [88, -84], [84, -95]], "$beard",
                                      smooth=True)
    r.draw("front").poly(sym([[0, -105], [5, -105], [4, -90], [0, -81]]), "$beard", smooth=True).draw()
    eyes(r, 82, -132, (-8, 8), -130, lambda r_, x, y: D._eye_oval(r_, x, y, 40),
         lambda r_, x, y: D._blink(2)(r_, x, y, 36))
    horn = [[66, -144], [72, -150], [70, -160], [62, -168], [52, -171], [58, -165], [64, -158], [62, -146]]
    fhorn = [[4, -146], [10, -146], [16, -158], [21, -170], [15, -166], [8, -156]]
    ear = [[66, -137], [52, -137], [43, -130], [52, -126], [66, -131]]
    fear = [[13, -134], [26, -134], [33, -129], [26, -124.5], [13, -126]]
    fin = [[16, -132], [25, -131.5], [29.5, -129], [25, -127], [16, -128]]

    def poly(pts):
        return lambda f, k: r.poly(pts, f, smooth=True, **k)
    part(r, "ear_l", (66, -136))
    horn_ear(r, "$fur.shade", poly(sh(horn, -8, 1)), poly(sh(ear, -4, -4)), horn_fill="$horn.shade")
    r.draw("front")
    horn_ear(r, "$fur", poly(mirror(fhorn)), poly(mirror(fear)), poly(mirror(fin)))
    r.draw()
    part(r, "ear_r", (66, -132))
    horn_ear(r, "$fur", poly(horn), poly(ear), poly([[62, -135], [52, -134.5], [47, -130], [53, -128], [62, -132]]))
    r.ellipse(67, -156, 1.4, 4, "$horn.light", rotate=30, **NONE)
    r.draw("front")
    horn_ear(r, "$fur", poly(fhorn), poly(fear), poly(fin))
    r.draw()
    part(r, "tail_1", (-68, -98)).poly(seg((-68, -98), (-75, -108), 6.4, 4.4, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-75, -108)).poly(seg((-75, -108), (-74, -117), 4.4, 2.2, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 38 + dx, -50 + dx * 0.8
        fxf = 12 if far else -12
        part(r, f"arm_upper_{s}", (fx, -86))
        r.poly([[fx - 10, -90], [fx + 10, -92], [fx + 6, -64], [fx + 4, -44], [fx - 4, -44], [fx - 7, -64]], fill,
               smooth=True)
        r.draw("front").poly(seg((fxf, -70), (fxf, -42), 11, 8.5, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -44)).poly(seg((fx, -46), (fx + 1, -10), 7.5, 6, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -42), (fxf, -10), 8.5, 7, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -10)).poly(seg((fx + 1, -12), (fx + 2, -6), 6, 7, ext=2), fill, smooth=True)
        hf = [[fx - 3, 0], [fx - 2.5, -7], [fx + 5, -7], [fx + 7, 0]]
        r.poly(hf, fill).poly(hf, hoof, **NONE)
        fhf = [[fxf - 4.5, 0], [fxf - 4, -7], [fxf + 4, -7], [fxf + 4.5, 0]]
        r.draw("front").poly(seg((fxf, -12), (fxf, -6), 7, 7.5, ext=2), "$fur", smooth=True).poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 21 if far else -21
        bk = 6 if far else 0
        thigh = [[hx + 18, -100], [hx + 12, -68], [hx + 5, -50], [hx + 3, -42], [hx - 7, -42], [hx - 10, -54],
                 [hx - 20 + bk * 0.6, -76], [hx - 22 + bk, -94]]
        part(r, f"leg_upper_{s}", (hx, -84)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -62), (hfx, -42), 9, 7.5, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 2, -44)).poly(seg((hx - 2, -46), (hx + 1, -10), 7.5, 6, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -42), (hfx, -10), 7.5, 6.5, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -10)).poly(seg((hx + 1, -12), (hx + 2, -6), 6, 7, ext=2), fill, smooth=True)
        hh = [[hx - 2.5, 0], [hx - 2, -7], [hx + 5.5, -7], [hx + 7.5, 0]]
        r.poly(hh, fill).poly(hh, hoof, **NONE)
        fhh = [[hfx - 4, 0], [hfx - 3.5, -7], [hfx + 3.5, -7], [hfx + 4, 0]]
        r.draw("front").poly(seg((hfx, -12), (hfx, -6), 6.5, 7, ext=2), "$fur.shade", smooth=True)
        r.poly(fhh, "$fur.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#d9934a", "muzzle": "#fff3dc", "beard": "#8a5226", "horn": "#b8aa98", "inner": "#ff8fa3",
                "hoof": "#4a4f5a", "nose": "#5d4037", "eye": "#2b2118", "line": "#4a2a12"},
    "simple": {"fur": "#c98a4b", "muzzle": "#fff3dc", "beard": "#7a4e2a", "horn": "#b8aa98", "inner": "#ff9fb0",
               "hoof": "#4a4f5a", "nose": "#5d4037", "eye": "#2b2118", "line": "#7a5230"},
    "professional": {"fur": "#c49364", "muzzle": "#f8efdc", "beard": "#6e4a2e", "horn": "#a89d8e",
                     "inner": "#e9a3a8", "hoof": "#4a4f5a", "nose": "#4a3428", "eye": "#262b33", "line": "#4e3a28"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 105, "w": 95, "d": 52}, "simple": {"h": 105, "w": 100, "d": 40},
        "professional": {"h": 105, "w": 112, "d": 40}}


def _build_body(style: str) -> Rig:
    """One style of the goat: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Goat", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} tan goat with horns sweeping back, a dark beard and a cream "
                             "muzzle, side view facing right; front view; walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "goat"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"goat-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
