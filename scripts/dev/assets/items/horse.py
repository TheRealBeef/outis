#!/usr/bin/env python3
"""The horse in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/horse.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/horse.py --style simple --save  # check, and save when the self-check is clear

Bay riding horse: brown coat, dark mane and tail, a white blaze down the face, a lighter muzzle, dark hooves.
Level back with a small rise at the withers, round croup, deep chest; neck raised forward to a long head with
upright pointed ears; long legs (knee and hock well above the hoof); the mane is its own part along the crest,
the tail hangs from the croup to the hock. Front view: the long face over the chest, forelegs apart, hind legs
peeking out behind. Other hoofed animals (zebra, unicorn, deer, goat ...) can share SKELETON / FRONT_Z / MERGE.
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

META = dict(id="horse", name="horse", emoji="1F40E", group="animals_nature", subgroup="animal-mammal",
            tags=["horse", "animal", "mammal", "farm", "pony", "riding", "equine"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=1, aliases=["pony", "stallion", "mare"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "mane": ("neck", 3), "neck": ("chest", 4), "head": ("neck", 6),
    "eye_r": ("head", 9), "forelock": ("head", 5), "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", 1),
    "tail_2": ("tail_1", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
EXTRA = {"mane", "forelock"}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "ear_l": 5, "ear_r": 5, "neck": 1,
           "forelock": 5}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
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


def forelock(r, draw):
    """The front view's forelock tuft: its own part on the head (empty side drawing)."""
    head = next(p for p in r.data["parts"] if p["id"] == "head")
    part(r, "forelock", head["joint"])
    r.draw("front")
    draw()
    r.draw()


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


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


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


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-24, -82)).ellipse(-24, -82, 36, 24, "$fur").ellipse(0, -85, 28, 21, "$fur")
    r.draw("front").ellipse(0, -84, 33, 25, "$fur").draw()
    part(r, "chest", (20, -84)).ellipse(20, -84, 34, 25, "$fur")
    r.draw("front").ellipse(0, -78, 26, 22, "$fur").draw()
    part(r, "neck", (38, -100)).capsule([34, -92], [54, -128], 15, 12.5, "$fur")
    r.draw("front").capsule([0, -96], [0, -124], 14, 13, "$fur").draw()
    part(r, "mane", (40, -120))
    a, b = (19, -101), (50, -150)
    for i, rad in enumerate((8.5, 9, 9, 8.5, 8)):
        cx, cy = lerp(a, b, i / 4)
        r.circle(cx, cy, rad, "$mane")
    r.draw("front").draw()
    lock = [lambda: r.circle(0, -156, 8.5, "$mane")]
    part(r, "head", (56, -132))
    r.circle(62, -138, 21, "$fur")
    r.ellipse(80, -119, 17, 12.5, "$fur", rotate=35)
    r.ellipse(82, -117, 13, 9.5, "$muzzle", rotate=35, **NONE)
    r.capsule([66, -150], [77, -130], 3.6, 4.2, "$blaze", **NONE)
    r.ellipse(90, -122, 3.2, 2.4, "$nose", rotate=35, **NONE)
    r.line([[79, -111], [85, -109], [91, -112]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -136, 20, 22, "$fur")
    r.ellipse(0, -113, 15, 12, "$fur").ellipse(0, -113, 15, 12, "$muzzle", **NONE)
    r.capsule([0, -152], [0, -126], 3.8, 4.4, "$blaze", **NONE)
    for m in (1, -1):
        r.ellipse(m * 6, -115, 2.8, 2.4, "$nose", **NONE)
    r.line([[-5, -106], [0, -104.5], [5, -106]], "$line", 2.6)
    r.draw()
    eyes(r, 66, -143, (-10, 10), -140, lambda r_, x, y: RD.eye(r_, x, y, 3.8, 4.8),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))
    ear = [[53, -152], [52.5, -164], [56, -177], [61, -165], [63, -153]]
    inner = [[54.8, -156], [54.6, -164], [57, -172], [60.4, -164], [61, -156]]
    fear = [[8, -150], [9, -164], [15, -177], [19, -163], [18, -150]]
    finner = [[11, -153], [12, -163], [15, -170], [16.5, -162], [16, -153]]
    part(r, "ear_l", (52, -152)).poly(sh(ear, -8, 2), "$fur.shade", smooth=True)
    r.draw("front").poly(mirror(fear), "$fur", smooth=True).poly(mirror(finner), "$inner", smooth=True, **NONE)
    r.draw()
    part(r, "ear_r", (58, -152)).poly(ear, "$fur", smooth=True).poly(inner, "$inner", smooth=True, **NONE)
    r.draw("front").poly(fear, "$fur", smooth=True).poly(finner, "$inner", smooth=True, **NONE).draw()
    part(r, "tail_1", (-56, -98)).capsule([-56, -98], [-78, -88], 7.5, 7, "$mane")
    r.draw("front").draw()
    part(r, "tail_2", (-78, -88)).capsule([-78, -88], [-86, -48], 7, 3.8, "$mane")
    r.draw("front").draw()
    L = 7.0
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 32 + dx, -36 + dx
        ffx = 17 if far else -17
        part(r, f"arm_upper_{s}", (fx, -68)).capsule([fx, -68], [fx, -44], L + 1, L, fill)
        r.draw("front").capsule([ffx, -64], [ffx, -44], L, L, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -44)).capsule([fx, -44], [fx, -9], L, L - 0.6, fill)
        r.draw("front").capsule([ffx, -44], [ffx, -9], L, L - 0.6, "$fur").draw()
        part(r, f"hand_{s}", (fx, -8)).ellipse(fx + 2, -5, L + 2.5, 5.2, fill)
        r.ellipse(fx + 2, -5, L + 2.5, 5.2, hoof, **NONE)
        r.draw("front").ellipse(ffx, -5, L + 1, 5.2, "$fur").ellipse(ffx, -5, L + 1, 5.2, "$hoof", **NONE).draw()
        hfx = 27 if far else -27
        part(r, f"leg_upper_{s}", (hx, -74)).capsule([hx + 2, -74], [hx - 3, -44], L + 3, L, fill)
        r.draw("front").capsule([hfx, -58], [hfx, -44], L - 0.5, L - 1, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 3, -44)).capsule([hx - 3, -44], [hx, -9], L, L - 0.6, fill)
        r.draw("front").capsule([hfx, -44], [hfx, -9], L - 1, L - 1.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -8)).ellipse(hx + 2, -5, L + 2.5, 5.2, fill)
        r.ellipse(hx + 2, -5, L + 2.5, 5.2, hoof, **NONE)
        r.draw("front").ellipse(hfx, -5, L + 0.5, 4.8, "$fur.shade")
        r.ellipse(hfx, -5, L + 0.5, 4.8, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    forelock(r, lock[0])
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block hooves, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[14, -110], [-28, -111], [-48, -113], [-62, -108], [-70, -96], [-70, -80], [-62, -68], [-46, -61],
            [-22, -59], [14, -59]]
    chest = [[-20, -110], [26, -110], [38, -114], [52, -108], [60, -94], [60, -78], [52, -66], [36, -59],
             [-20, -59]]
    part(r, "hips", (-26, -84)).poly(hips, "$fur")
    r.poly([[-70, -82], [-62, -68], [-46, -61], [-22, -59], [-20, -64], [-58, -70]], "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-28, -110], [28, -110], [38, -98], [40, -82], [35, -66], [25, -60], [-25, -60], [-35, -66],
              [-40, -82], [-38, -98]]
    r.poly(barrel, "$fur").poly([[40, -82], [35, -66], [25, -60], [12, -60], [37, -84]], "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (20, -84)).poly(chest, "$fur")
    r.poly([[60, -82], [60, -78], [52, -66], [36, -59], [8, -59], [8, -64], [40, -68]], "$fur.shade", **NONE)
    r.draw("front")
    brisket = [[-27, -108], [27, -108], [31, -92], [28, -74], [20, -66], [-20, -66], [-28, -74], [-31, -92]]
    r.poly(brisket, "$fur").poly([[31, -92], [28, -74], [20, -66], [6, -66], [27, -92]], "$fur.shade", **NONE)
    r.draw()
    neck = [[24, -112], [42, -132], [56, -152], [72, -156], [76, -140], [66, -112], [60, -94], [40, -96]]
    part(r, "neck", (44, -108)).poly(neck, "$fur")
    r.draw("front").poly([[-15, -100], [-13, -138], [13, -138], [15, -100]], "$fur").draw()
    mane = [[64, -164], [56, -164], [52, -154], [44, -152], [40, -142], [32, -139], [28, -128], [20, -125],
            [16, -114], [26, -112], [44, -134], [60, -154], [70, -156]]
    part(r, "mane", (44, -136)).poly(mane, "$mane")
    r.draw("front").draw()
    lock = [lambda: r.poly([[-8, -164], [8, -164], [10, -152], [0, -146], [-10, -152]], "$mane")]
    head = [[60, -158], [72, -162], [82, -156], [92, -142], [100, -128], [104, -118], [100, -110], [90, -109],
            [82, -114], [72, -124], [62, -134], [58, -146]]
    muz = [[96, -132], [101, -126], [104, -118], [100, -110], [90, -109], [86, -114], [88, -126]]
    part(r, "head", (62, -144)).poly(head, "$fur").poly(muz, "$muzzle", **NONE)
    r.poly([[72, -158], [77, -158], [91, -137], [86, -133]], "$blaze", **NONE)
    r.poly([[100, -110], [90, -109], [82, -114], [72, -124], [74, -128], [84, -118], [96, -114]], "$fur.shade",
           **NONE)
    r.poly([[97, -125], [102.5, -124], [102.5, -119], [97, -119]], "$nose", **NONE)
    r.line([[89, -112.5], [95, -111.5], [101, -113]], "$line", 2.7)
    r.draw("front")
    fh = sym([[0, -162], [13, -162], [18, -154], [18, -140], [15, -126], [14, -112], [0, -108]])
    fm = sym([[0, -124], [14, -124], [16, -117], [14, -110], [0, -107]])
    r.poly(fh, "$fur").poly(fm, "$muzzle", **NONE)
    r.poly([[-3, -158], [3, -158], [4, -128], [-4, -128]], "$blaze", **NONE)
    r.poly([[18, -142], [15, -126], [14, -124], [6, -124], [16, -146]], "$fur.shade", **NONE)
    for m in (1, -1):
        r.poly(sh([[-3, -3], [3, -3], [3, 3], [-3, 3]], m * 7, -118), "$nose", **NONE)
    r.line([[-6, -111.5], [0, -110], [6, -111.5]], "$line", 2.7)
    r.draw()
    eyes(r, 74, -146, (-11, 11), -143, lambda r_, x, y: D._eye_plain(r_, x, y, 40),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 40))
    ear = [[62, -156], [62, -168], [66, -180], [72, -168], [72, -158]]
    inner = [[64.5, -160], [65, -168], [67, -174], [70, -168], [70.5, -160]]
    fear = [[7, -158], [9, -172], [15, -182], [19, -170], [18, -158]]
    finner = [[10, -160], [11.5, -170], [15, -176], [16.5, -169], [15.5, -160]]
    part(r, "ear_l", (62, -158)).poly(sh(ear, -8, 2), "$fur.shade")
    r.draw("front").poly(mirror(fear), "$fur").poly(mirror(finner), "$inner", **NONE).draw()
    part(r, "ear_r", (66, -158)).poly(ear, "$fur").poly(inner, "$inner", **NONE)
    r.draw("front").poly(fear, "$fur").poly(finner, "$inner", **NONE).draw()
    # tail: two tapered quads hanging from the croup to the hock, a pointed tip
    part(r, "tail_1", (-66, -104)).poly(seg((-66, -104), (-80, -86), 12, 10.5, ext=3), "$mane")
    r.draw("front").draw()
    part(r, "tail_2", (-80, -86)).poly([[-84.5, -88], [-75.5, -88], [-79, -62], [-82, -44], [-87, -60]], "$mane")
    r.draw("front").draw()
    for s, dx, far in (("l", -11, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 42 + dx, -48 + dx * 0.6
        fxf = 15 if far else -15
        part(r, f"arm_upper_{s}", (fx, -72)).poly(seg((fx, -74), (fx, -48), 18, 13, ext=8), fill)
        r.draw("front").poly(seg((fxf, -70), (fxf, -48), 13, 12, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -48)).poly(seg((fx, -48), (fx + 1, -11), 12, 10.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -48), (fxf, -11), 12, 10.5, ext=3), "$fur").draw()
        hf = [[fx - 6, 0], [fx - 5, -9], [fx + 7, -9], [fx + 9, 0]]
        part(r, f"hand_{s}", (fx + 1, -11)).poly([[fx - 6, 0], [fx - 4.5, -14], [fx + 6.5, -14], [fx + 9, 0]],
                                                  fill)
        r.poly(hf, hoof, **NONE)
        fhf = [[fxf - 7, 0], [fxf - 6.5, -9], [fxf + 6.5, -9], [fxf + 7, 0]]
        r.draw("front").poly([[fxf - 7, 0], [fxf - 5.5, -14], [fxf + 5.5, -14], [fxf + 7, 0]], "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 29 if far else -29
        thigh = [[hx + 20, -104], [hx + 12, -70], [hx + 4, -50], [hx - 10, -48], [hx - 16, -70], [hx - 20, -96]]
        part(r, f"leg_upper_{s}", (hx, -86)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -62), (hfx, -48), 11, 10, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 4, -50)).poly(seg((hx - 4, -50), (hx + 1, -11), 12, 10.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -48), (hfx, -11), 10, 9.5, ext=3), "$fur.shade").draw()
        hh = [[hx - 5, 0], [hx - 4, -9], [hx + 8, -9], [hx + 10, 0]]
        part(r, f"foot_{s}", (hx + 1, -11)).poly([[hx - 5, 0], [hx - 4.5, -14], [hx + 6.5, -14], [hx + 10, 0]],
                                                  fill)
        r.poly(hh, hoof, **NONE)
        fhh = [[hfx - 6, 0], [hfx - 5.5, -9], [hfx + 5.5, -9], [hfx + 6, 0]]
        r.draw("front").poly([[hfx - 6, 0], [hfx - 5, -13], [hfx + 5, -13], [hfx + 6, 0]], "$fur.shade")
        r.poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    forelock(r, lock[0])
    return front_view(r)


# ── professional: real horse contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[10, -123], [-20, -124.5], [-44, -125.5], [-64, -123], [-80, -117], [-89, -106], [-91, -94],
            [-87, -83], [-76, -77], [-52, -74], [-22, -72], [12, -72], [16, -96]]
    chest = [[-14, -108], [0, -123], [16, -124], [28, -127], [38, -130], [50, -124], [60, -110], [64, -96],
             [60, -84], [50, -76], [30, -71], [-14, -72], [-18, -90]]
    part(r, "hips", (-40, -98)).poly(hips, "$fur", smooth=True)
    r.poly([[-87, -83], [-76, -77], [-52, -74], [-22, -72], [12, -72], [12, -79], [-22, -80], [-52, -82],
            [-74, -86]], "$fur.shade", smooth=True, **NONE)
    r.ellipse(-56, -116, 12, 3, "$fur.light", rotate=-6, **NONE)
    r.draw("front")
    barrel = [[-22, -125], [22, -125], [34, -116], [40, -98], [36, -80], [26, -74], [-26, -74], [-36, -80],
              [-40, -98], [-34, -116]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[40, -94], [36, -80], [26, -74], [14, -75], [32, -82], [38, -94]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "chest", (24, -98)).poly(chest, "$fur", smooth=True)
    r.poly([[-14, -72], [30, -71], [50, -76], [60, -84], [52, -82], [30, -79], [-14, -80]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    brisket = [[-16, -125], [16, -125], [26, -116], [28, -104], [26, -88], [18, -78], [-18, -78], [-26, -88], [-28, -104], [-26, -116]]
    r.poly(brisket, "$fur", smooth=True)
    r.poly([[27, -100], [26, -88], [18, -78], [4, -78], [20, -86], [24, -100]], "$fur.shade", smooth=True,
           **NONE)
    r.draw()
    neck = [[30, -128], [44, -140], [58, -154], [72, -165], [84, -168], [94, -156], [96, -142], [86, -128],
            [74, -114], [66, -100], [56, -96], [40, -110]]
    part(r, "neck", (52, -120)).poly(neck, "$fur", smooth=True)
    r.poly([[86, -128], [74, -114], [66, -100], [62, -104], [70, -118], [82, -132]], "$fur.shade", smooth=True,
           **NONE)
    r.draw("front").poly([[-20, -112], [-11, -150], [11, -150], [20, -112]], "$fur", smooth=True)
    r.poly([[9, -146], [11, -150], [20, -112], [13, -112]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    mane = [[88, -174], [80, -180], [68, -177], [57, -170], [46, -162], [36, -152], [26, -142], [16, -132],
            [24, -126], [34, -130], [46, -142], [58, -154], [72, -165], [86, -168]]
    part(r, "mane", (58, -156)).poly(mane, "$mane", smooth=True)
    r.draw("front").draw()
    lock = [lambda: r.poly([[-7, -176], [7, -176], [8, -164], [2, -158], [-2, -158], [-8, -164]], "$mane",
                           smooth=True)]
    head = [[78, -168], [87, -175], [97, -167], [106, -153], [115, -139], [122, -129], [124, -121], [119, -115],
            [110, -116], [102, -121], [95, -130], [86, -137], [79, -147], [76, -158]]
    muz = [[115, -139], [122, -129], [124, -121], [119, -115], [110, -116], [106, -121], [109, -132]]
    part(r, "head", (84, -160)).poly(head, "$fur", smooth=True).poly(muz, "$muzzle", smooth=True)
    r.poly([[88, -172], [93, -170], [114, -140], [110, -137]], "$blaze", smooth=True, **NONE)
    r.ellipse(119, -126, 2.6, 1.6, "$nose", rotate=-40, **NONE)
    r.ellipse(84, -164, 5, 1.5, "$fur.light", rotate=-40, **NONE)
    r.line([[121, -117.5], [116, -116.6], [110, -117.8]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -176], [11, -176], [15, -166], [15, -152], [12, -136], [10, -122], [11, -114], [0, -110]])
    fm = sym([[0, -126], [10, -126], [12, -118], [10, -112], [0, -109]])
    r.poly(fh, "$fur", smooth=True).poly(fm, "$muzzle", smooth=True)
    r.poly([[-3, -170], [3, -170], [3, -132], [-3, -132]], "$blaze", smooth=True, **NONE)
    r.poly([[15, -154], [12, -136], [10.5, -127], [8, -127], [11, -140], [12.5, -154]], "$fur.shade", smooth=True,
           **NONE)
    for m in (1, -1):
        r.ellipse(m * 5.5, -117, 2.2, 1.8, "$nose", rotate=m * 25, **NONE)
    r.ellipse(-9, -164, 1.4, 4, "$fur.light", rotate=15, **NONE)
    r.line([[-5, -111.6], [0, -110.8], [5, -111.6]], "$line", 1.6)
    r.draw()
    eyes(r, 92, -156, (-11, 11), -152, lambda r_, x, y: D._eye_oval(r_, x, y, 48),
         lambda r_, x, y: D._blink(2)(r_, x, y, 44))
    ear = [[80, -170], [81, -180], [85, -190], [89, -180], [90, -171]]
    inner = [[83, -172], [83.6, -180], [85, -185], [86.6, -180], [87, -172]]
    fear = [[6, -172], [8, -184], [13, -192], [16, -182], [15, -172]]
    finner = [[9, -174], [10.5, -182], [13, -187], [14, -181], [13, -174]]
    part(r, "ear_l", (80, -170)).poly(sh(ear, -7, 2), "$fur.shade", smooth=True)
    r.draw("front").poly(mirror(fear), "$fur", smooth=True).poly(mirror(finner), "$inner", smooth=True, **NONE)
    r.draw()
    part(r, "ear_r", (84, -170)).poly(ear, "$fur", smooth=True).poly(inner, "$inner", smooth=True, **NONE)
    r.draw("front").poly(fear, "$fur", smooth=True).poly(finner, "$inner", smooth=True, **NONE).draw()
    part(r, "tail_1", (-84, -114)).poly([[-82, -120], [-92, -114], [-100, -100], [-93, -96], [-82, -108]], "$mane",
                                        smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-96, -99)).poly([[-92, -104], [-101, -102], [-105, -84], [-105, -64], [-101, -44],
                                        [-97, -54], [-94, -70], [-93, -86]], "$mane", smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 44 + dx, -62 + dx * 0.8
        fxf = 13 if far else -13
        part(r, f"arm_upper_{s}", (fx, -96))
        r.poly([[fx - 12, -100], [fx + 12, -102], [fx + 8, -72], [fx + 5, -52], [fx - 5, -52], [fx - 9, -72]], fill,
               smooth=True)
        r.draw("front").poly(seg((fxf, -84), (fxf, -52), 13, 10, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -52)).poly(seg((fx, -54), (fx + 1, -14), 8.5, 7.5, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -52), (fxf, -14), 9.5, 8.5, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -14))
        r.poly([[fx - 3.5, -18], [fx + 5.5, -18], [fx + 7, -10], [fx + 9, -7], [fx - 3, -7], [fx - 4, -12]], fill,
               smooth=True)
        hf = [[fx - 4, 0], [fx - 3, -8], [fx + 7, -8], [fx + 10, 0]]
        r.poly(hf, fill).poly(hf, hoof, **NONE)
        fhf = [[fxf - 6, 0], [fxf - 5, -8], [fxf + 5, -8], [fxf + 6, 0]]
        r.draw("front").poly(seg((fxf, -16), (fxf, -7), 8.5, 9.5, ext=2), "$fur", smooth=True).poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 24 if far else -24
        bk = 7 if far else 0
        thigh = [[hx + 22, -116], [hx + 14, -82], [hx + 6, -62], [hx + 2, -50], [hx - 9, -50], [hx - 13, -62],
                 [hx - 24 + bk * 0.6, -84], [hx - 27 + bk, -106]]
        part(r, f"leg_upper_{s}", (hx, -96)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -72), (hfx, -50), 11, 9, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 3, -52)).poly(seg((hx - 3, -54), (hx + 1, -14), 9, 7.5, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -50), (hfx, -14), 8.5, 7.5, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -14))
        r.poly([[hx - 3.5, -18], [hx + 5.5, -18], [hx + 7, -10], [hx + 9, -7], [hx - 3, -7], [hx - 4, -12]], fill,
               smooth=True)
        hh = [[hx - 4, 0], [hx - 3, -8], [hx + 7, -8], [hx + 10, 0]]
        r.poly(hh, fill).poly(hh, hoof, **NONE)
        fhh = [[hfx - 5, 0], [hfx - 4, -8], [hfx + 4, -8], [hfx + 5, 0]]
        r.draw("front").poly(seg((hfx, -16), (hfx, -7), 7.5, 8.5, ext=2), "$fur.shade", smooth=True)
        r.poly(fhh, "$fur.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    forelock(r, lock[0])
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#c98a4b", "mane": "#6b3f1f", "muzzle": "#fff3dc", "blaze": "#ffffff", "inner": "#ff8fa3",
                "hoof": "#5d606a", "nose": "#5d4037", "eye": "#2b2118", "line": "#4a2a10"},
    "simple": {"fur": "#c98a4b", "mane": "#70452a", "muzzle": "#fff3dc", "blaze": "#fff3dc", "inner": "#ff9fb0",
               "hoof": "#4a4f5a", "nose": "#5d4037", "eye": "#2b2118", "line": "#7a4a22"},
    "professional": {"fur": "#975f3c", "mane": "#5a3a28", "muzzle": "#7a5a48", "blaze": "#f8efdc",
                     "inner": "#c98d7a", "hoof": "#4a4f5a", "nose": "#3a2a22", "eye": "#262b33", "line": "#3e2616"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 215, "w": 220, "d": 85}, "simple": {"h": 215, "w": 235, "d": 80},
        "professional": {"h": 215, "w": 255, "d": 75}}


def _build_body(style: str) -> Rig:
    """One style of the horse: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Horse", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} bay horse with a dark mane and tail and a white blaze, side "
                             "view facing right; front view; walks with the hoofed four-beat gait, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "horse"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"horse-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
