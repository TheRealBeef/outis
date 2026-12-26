#!/usr/bin/env python3
"""The llama in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours). Same bone structure as
the camel / cow (hoofed plan): hips -> chest -> neck -> head, forelegs on the chest, hind legs on the hips,
tail_1..3.

    python scripts/dev/assets/items/llama.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/llama.py --style simple --save  # check, and save when the self-check is clear

Llama: a compact woolly barrel with a level back (no hump), a long upright neck rising from the front of the
chest, a small head held high with a cream muzzle, long curved banana ears (the signature), a short woolly tail
held out from the rump, slim legs on two-toed padded feet. Front view: the head on the neck column, the ears
up and curving in, forelegs apart, hind legs wider behind.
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

from outis_anim import Rig, chord_split, even  # noqa: E402

META = dict(id="llama", name="llama", emoji="1F999", group="animals_nature", subgroup="animal-mammal",
            tags=["llama", "alpaca", "animal", "mammal", "farm", "wool", "andes"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=2)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", 1), "tail_2": ("tail_1", 1),
    "tail_3": ("tail_2", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "tail_3": -14, "ear_l": 5, "ear_r": 5}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z)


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


def banana(base, tip, w, bend):
    """A banana ear: from a base centre to a tip, w wide at the base, bowed `bend` px (+ = forward / right)
    in the middle and curling back at the tip; returns outline points (base right, up, tip, down)."""
    (bx, by), (tx, ty) = base, tip
    pts_c = []
    for i in range(9):
        t = i / 8
        x = bx + (tx - bx) * t - bend * math.sin(math.pi * t) * 0.6 + bend * t * t * 0.9
        y = by + (ty - by) * t
        pts_c.append((x, y, w / 2 * (1 - 0.75 * t ** 1.6)))
    right = [[x + hw, y] for x, y, hw in pts_c]
    left = [[x - hw, y] for x, y, hw in reversed(pts_c)]
    return right + left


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


def dark_cut(r, pts, a, b, fill="$fur.shade", least=5, **kw):
    """simple: the lower-right piece of a shape cut by the chord a -> b, laid on unstroked."""
    _lit, dark = chord_split(pts, a, b, least=least)
    if dark:
        r.poly(dark, fill, **NONE, **kw)


def _eye_plain(r, x, y, hd):
    r.ellipse(x, y, hd * 0.085, hd * 0.1, "$eye", stroke="none")


def _eye_oval(r, x, y, hd):
    r.ellipse(x, y, hd * 0.065, hd * 0.09, "$eye", stroke="none").circle(x + hd * 0.02, y - hd * 0.035, hd * 0.034,
                                                                         "#ffffff", stroke="none")


def _blink(width):
    def blink(r, x, y, hd):
        r.line([[x - hd * 0.08, y], [x, y + hd * 0.05], [x + hd * 0.08, y]], "$eye", width)
    return blink


# ── rounded: overlapping blobs and pills, woolly balls on the back, big banana ears ───

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-18, -80)).ellipse(-18, -80, 32, 24, "$fur")
    for x, y, rad in ((-40, -94, 12), (-20, -100, 12), (0, -100, 11)):
        r.circle(x, y, rad, "$fur")
    r.draw("front").ellipse(0, -80, 30, 24, "$fur")
    for x in (-18, 0, 18):
        r.circle(x, -98, 11, "$fur")
    r.draw()
    part(r, "chest", (16, -80)).ellipse(16, -80, 28, 24, "$fur").circle(20, -98, 11, "$fur")
    r.circle(36, -86, 12, "$fur")
    r.draw("front").ellipse(0, -74, 24, 20, "$fur").draw()
    part(r, "neck", (34, -96)).capsule([32, -94], [40, -130], 14, 13, "$fur")
    r.draw("front").capsule([0, -92], [0, -126], 14, 14, "$fur").draw()
    part(r, "head", (40, -126))
    r.ellipse(42, -146, 23, 26, "$fur").circle(35, -168, 8, "$fur").circle(45, -171, 8, "$fur")
    r.ellipse(62, -130, 15, 12, "$fur").ellipse(62, -130, 15, 12, "$muzzle", **NONE)
    r.ellipse(71, -136, 4.4, 3, "$nose", rotate=-35, **NONE)
    r.line([[56, -124], [64, -123], [72, -125]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -148, 23, 26, "$fur")
    for x, y in ((-9, -170), (0, -173), (9, -170)):
        r.circle(x, y, 8, "$fur")
    r.ellipse(0, -128, 15, 12, "$fur").ellipse(0, -128, 15, 12, "$muzzle", **NONE)
    for m in (1, -1):
        r.ellipse(m * 6, -132, 3.4, 2.7, "$nose", rotate=m * 30, **NONE)
    r.line([[-6, -122], [0, -120.5], [6, -122]], "$line", 2.6)
    r.draw()
    eyes(r, 50, -150, (-9, 9), -152, lambda r_, x, y: RD.eye(r_, x, y, 3.8, 4.8),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))
    ear = banana((38, -164), (44, -196), 12, 5)
    inner = banana((38.5, -166), (43, -190), 5.5, 4)
    part(r, "ear_l", (32, -166)).poly(even(sh(ear, -7, 2), 2.5), "$fur.shade", smooth=True)
    fear = banana((-18, -164), (-17, -196), 12, 5)
    finner = banana((-17.5, -166), (-17.5, -190), 5.5, 4)
    r.draw("front").poly(even(mirror(fear), 2.5), "$fur", smooth=True)
    r.poly(even(mirror(finner), 2), "$inner", smooth=True, **NONE).draw()
    part(r, "ear_r", (38, -166)).poly(even(ear, 2.5), "$fur", smooth=True)
    r.poly(even(inner, 2), "$inner", smooth=True, **NONE)
    r.draw("front").poly(even(fear, 2.5), "$fur", smooth=True)
    r.poly(even(finner, 2), "$inner", smooth=True, **NONE).draw()
    part(r, "tail_1", (-48, -92)).capsule([-48, -92], [-58, -91], 8, 7, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-58, -91)).capsule([-58, -91], [-64, -84], 7, 6, "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-64, -84)).capsule([-64, -84], [-66, -76], 6, 5, "$fur")
    r.draw("front").draw()
    L = 7.0
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        pad = "$hoof.shade" if far else "$hoof"
        fx, hx = 30 + dx, -34 + dx
        ffx = 20 if far else -20
        part(r, f"arm_upper_{s}", (fx, -68)).capsule([fx, -70], [fx, -50], L + 2, L, fill)
        r.draw("front").capsule([ffx, -62], [ffx, -50], L, L, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -50)).capsule([fx, -50], [fx, -8], L, L - 1, fill)
        r.draw("front").capsule([ffx, -50], [ffx, -8], L, L - 1, "$fur").draw()
        part(r, f"hand_{s}", (fx, -7)).ellipse(fx + 2, -5, L + 3, 5, fill)
        r.ellipse(fx + 2, -3, L + 1.5, 2.6, pad, **NONE)
        r.draw("front").ellipse(ffx, -5, L + 2, 5, "$fur").ellipse(ffx, -3, L + 0.5, 2.6, "$hoof", **NONE).draw()
        hfx = 30 if far else -30
        part(r, f"leg_upper_{s}", (hx, -72)).capsule([hx + 2, -74], [hx - 1, -50], L + 4, L, fill)
        r.draw("front").capsule([hfx, -60], [hfx, -50], L - 0.5, L - 1, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 1, -50)).capsule([hx - 1, -50], [hx, -8], L, L - 1, fill)
        r.draw("front").capsule([hfx, -50], [hfx, -8], L - 1, L - 1.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -7)).ellipse(hx + 2, -5, L + 3, 5, fill)
        r.ellipse(hx + 2, -3, L + 1.5, 2.6, pad, **NONE)
        r.draw("front").ellipse(hfx, -5, L + 1.5, 4.5, "$fur.shade")
        r.ellipse(hfx, -3, L, 2.4, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, a notched woolly back, tapered quad legs, one chord shade ───

def draw_simple(r):
    hips = [[20, -100], [8, -106], [-4, -102], [-16, -108], [-28, -103], [-40, -106], [-50, -98], [-56, -86],
            [-56, -72], [-48, -60], [-28, -55], [0, -55], [20, -57]]
    chest = [[-14, -102], [-2, -107], [12, -103], [24, -107], [36, -100], [44, -88], [45, -72], [38, -60],
             [18, -54], [-14, -55]]
    part(r, "hips", (-18, -80)).poly(hips, "$fur")
    dark_cut(r, hips, (-70, -60), (30, -72))
    r.draw("front")
    barrel = [[-12, -104], [0, -108], [12, -104], [24, -106], [32, -96], [35, -80], [32, -66], [22, -58],
              [-22, -58], [-32, -66], [-35, -80], [-32, -96], [-24, -106]]
    r.poly(barrel, "$fur")
    dark_cut(r, barrel, (-10, -54), (44, -92))
    r.draw()
    part(r, "chest", (16, -80)).poly(chest, "$fur")
    dark_cut(r, chest, (0, -50), (60, -80))
    r.draw("front")
    brisket = [[-22, -98], [0, -102], [22, -98], [28, -84], [26, -68], [18, -60], [-18, -60], [-26, -68],
               [-28, -84]]
    r.poly(brisket, "$fur")
    dark_cut(r, brisket, (-4, -56), (34, -92))
    r.draw()
    neck = [[24, -100], [26, -116], [28, -132], [52, -132], [50, -114], [48, -96], [42, -82], [30, -88]]
    part(r, "neck", (36, -98)).poly(neck, "$fur")
    dark_cut(r, neck, (34, -76), (60, -110))
    r.draw("front")
    fneck = sym([[0, -136], [12, -136], [12, -112], [14, -94], [0, -92]])
    r.poly(fneck, "$fur")
    r.draw()
    head = [[26, -150], [30, -164], [35, -171], [40, -168], [45, -176], [51, -170], [56, -172], [64, -164], [74, -152], [80, -140], [79, -128],
            [70, -119], [56, -119], [42, -122], [30, -134]]
    muz = [[66, -158], [74, -152], [80, -140], [79, -128], [70, -119], [60, -121], [62, -142]]
    part(r, "head", (40, -126)).poly(head, "$fur")
    dark_cut(r, head, (36, -114), (82, -146), least=6)
    r.poly(muz, "$muzzle", **NONE)
    r.poly([[73, -146], [78, -144], [77, -141], [72, -143]], "$nose", **NONE)
    r.line([[77, -127], [70, -125.5], [63, -127]], "$line", 2.6)
    r.draw("front")
    fh = sym([[0, -178], [5, -174], [10, -177], [14, -172], [20, -164], [22, -150], [18, -138], [15, -124], [0, -118]])
    fm = sym([[0, -142], [13, -142], [15, -132], [12, -122], [0, -118]])
    r.poly(fh, "$fur")
    dark_cut(r, fh, (4, -116), (28, -150))
    r.poly(fm, "$muzzle", **NONE)
    for m in (1, -1):
        r.poly(sh([[-2.4, -2.4], [2.4, -2.4], [2.4, 2.4], [-2.4, 2.4]], m * 6, -136), "$nose", **NONE)
    r.line([[-6, -126], [0, -124.5], [6, -126]], "$line", 2.6)
    r.draw()
    eyes(r, 52, -152, (-10, 10), -154, lambda r_, x, y: _eye_plain(r_, x, y, 50), lambda r_, x, y: _blink(2.6)(
        r_, x, y, 46))
    ear = [[33, -166], [31, -180], [34, -192], [40, -199], [44, -197], [41, -188], [41, -176], [44, -166]]
    inn = [[35.5, -170], [34.5, -181], [37, -190], [40, -193], [38.5, -184], [38.5, -172]]
    fear = [[-18, -166], [-20, -180], [-17, -192], [-11, -199], [-7, -197], [-10, -188], [-10, -176], [-7, -164]]
    finn = [[-15.5, -170], [-16.5, -181], [-14, -190], [-11, -193], [-12.5, -184], [-12.5, -172]]
    part(r, "ear_l", (32, -166)).poly(sh(ear, -6, 2), "$fur.shade")
    r.draw("front").poly(mirror(fear), "$fur").poly(mirror(finn), "$inner", **NONE).draw()
    part(r, "ear_r", (38, -166)).poly(ear, "$fur").poly(inn, "$inner", **NONE)
    r.draw("front").poly(fear, "$fur").poly(finn, "$inner", **NONE).draw()
    part(r, "tail_1", (-54, -94)).poly(seg((-54, -94), (-64, -93), 10, 8.5, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-64, -93)).poly(seg((-64, -93), (-70, -85), 8.5, 7, ext=2), "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-70, -85)).poly(seg((-70, -85), (-72, -76), 7, 4.5, ext=2), "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        pad = "$hoof.shade" if far else "$hoof"
        fx, hx = 32 + dx, -38 + dx * 0.6
        fxf = 15 if far else -15
        part(r, f"arm_upper_{s}", (fx, -66)).poly(seg((fx, -70), (fx, -50), 15, 11.5, ext=6), fill)
        r.draw("front").poly(seg((fxf, -64), (fxf, -50), 12.5, 11, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -50)).poly(seg((fx, -50), (fx + 1, -9), 11.5, 9.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -50), (fxf, -9), 11, 9.5, ext=3), "$fur").draw()
        hf = [[fx - 7, 0], [fx - 6.4, -5], [fx + 8.6, -5], [fx + 10, 0]]
        part(r, f"hand_{s}", (fx + 1, -9)).poly([[fx - 7, 0], [fx - 5, -12], [fx + 6, -12], [fx + 10, 0]], fill)
        r.poly(hf, pad, **NONE)
        fhf = [[fxf - 8, 0], [fxf - 6.5, -10], [fxf + 6.5, -10], [fxf + 8, 0]]
        r.draw("front").poly(fhf, "$fur")
        r.poly([[fxf - 8, 0], [fxf - 7.4, -5], [fxf + 7.4, -5], [fxf + 8, 0]], "$hoof", **NONE).draw()
        hfx = 27 if far else -27
        thigh = [[hx + 16, -96], [hx + 10, -72], [hx + 6, -50], [hx - 6, -50], [hx - 14, -70], [hx - 16, -90]]
        part(r, f"leg_upper_{s}", (hx, -76)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -60), (hfx, -48), 11, 10, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -50)).poly(seg((hx, -52), (hx + 1, -9), 11.5, 9.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -48), (hfx, -9), 10, 9, ext=3), "$fur.shade").draw()
        hh = [[hx - 7, 0], [hx - 6.4, -5], [hx + 8.6, -5], [hx + 10, 0]]
        part(r, f"foot_{s}", (hx + 1, -9)).poly([[hx - 7, 0], [hx - 5, -12], [hx + 6, -12], [hx + 10, 0]], fill)
        r.poly(hh, pad, **NONE)
        fhh = [[hfx - 7, 0], [hfx - 6, -10], [hfx + 6, -10], [hfx + 7, 0]]
        r.draw("front").poly(fhh, "$fur.shade")
        r.poly([[hfx - 7, 0], [hfx - 6.4, -5], [hfx + 6.4, -5], [hfx + 7, 0]], "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real llama contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    hips = [[12, -120], [0, -123], [-12, -121], [-24, -124], [-36, -121], [-48, -123], [-60, -117], [-70, -108],
            [-74, -96], [-72, -84], [-64, -76], [-46, -71], [-20, -69], [10, -69], [20, -80]]
    part(r, "hips", (-28, -96)).poly(hips, "$fur", smooth=True)
    r.poly([[-64, -76], [-46, -71], [-20, -69], [10, -69], [10, -76], [-20, -77], [-46, -79], [-62, -82]],
           "$fur.shade", smooth=True, **NONE)
    r.ellipse(-30, -117, 9, 2.2, "$fur.light", rotate=-4, **NONE)
    r.draw("front")
    barrel = sym([[0, -124], [12, -123], [24, -118], [30, -106], [32, -90], [29, -78], [20, -70], [0, -69]])
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[32, -90], [29, -78], [20, -70], [8, -70], [22, -78], [28, -92]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    chest = [[-14, -116], [0, -124], [14, -122], [26, -125], [38, -120], [46, -110], [48, -96], [45, -82],
             [34, -72], [10, -68], [-14, -72]]
    part(r, "chest", (20, -96)).poly(chest, "$fur", smooth=True)
    r.poly([[45, -82], [34, -72], [10, -68], [-12, -72], [-12, -78], [10, -76], [34, -79]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    brisket = sym([[0, -120], [16, -120], [24, -108], [26, -90], [22, -76], [14, -70], [0, -69]])
    r.poly(brisket, "$fur", smooth=True)
    r.poly([[25, -98], [22, -78], [14, -71], [4, -70], [16, -78], [21, -96]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    neck = [[24, -118], [30, -134], [34, -150], [37, -164], [58, -166], [58, -152], [57, -138], [55, -122],
            [51, -106], [44, -94], [32, -104]]
    part(r, "neck", (36, -118)).poly(neck, "$fur", smooth=True)
    r.poly([[57, -138], [55, -122], [51, -106], [44, -96], [46, -108], [50, -122], [52, -138]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    fneck = sym([[0, -166], [10, -166], [11, -148], [12, -130], [15, -116], [0, -114]])
    r.poly(fneck, "$fur", smooth=True)
    r.draw()
    head = [[34, -172], [38, -182], [46, -188], [56, -189], [64, -185], [72, -179], [80, -171], [86, -163],
            [87, -155], [82, -149], [72, -147], [60, -148], [48, -152], [38, -160]]
    muz = [[80, -171], [85, -165], [87, -157], [84, -150], [78, -147], [73, -148], [74, -160]]
    part(r, "head", (44, -162)).poly(head, "$fur", smooth=True).poly(muz, "$muzzle", smooth=True)
    r.ellipse(83, -164, 2.6, 1.4, "$nose", rotate=-45, **NONE)
    r.ellipse(50, -185, 6, 1.7, "$fur.light", rotate=-12, **NONE)
    r.line([[86, -153], [80, -152], [74, -153]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -190], [10, -189], [16, -182], [17, -172], [14, -162], [12, -152], [10, -146], [0, -144]])
    fm = sym([[0, -160], [7, -159], [10, -154], [9, -147], [5, -144], [0, -143]])
    r.poly(fh, "$fur", smooth=True).poly(fm, "$muzzle", smooth=True)
    r.ellipse(-6, -185, 5, 1.6, "$fur.light", rotate=-10, **NONE)
    for m in (1, -1):
        r.ellipse(m * 4.5, -156, 2.4, 1.4, "$nose", rotate=m * 50, **NONE)
    r.line([[-5, -148], [0, -147], [5, -148]], "$line", 1.6)
    r.draw()
    eyes(r, 58, -174, (-9, 9), -176, lambda r_, x, y: _eye_oval(r_, x, y, 42),
         lambda r_, x, y: _blink(2)(r_, x, y, 38))
    ear = banana((41, -183), (47, -214), 9, 4)
    inn = banana((41.5, -185), (46, -208), 4, 3)
    fear = banana((-11, -186), (-9, -214), 9, 4)
    finn = banana((-10.5, -188), (-9.5, -208), 4, 3)
    part(r, "ear_l", (36, -184)).poly(even(sh(ear, -6, 2), 2), "$fur.shade", smooth=True)
    r.draw("front").poly(even(mirror(fear), 2), "$fur", smooth=True)
    r.poly(even(mirror(finn), 1.5), "$inner", smooth=True).draw()
    part(r, "ear_r", (42, -184)).poly(even(ear, 2), "$fur", smooth=True)
    r.poly(even(inn, 1.5), "$inner", smooth=True)
    r.draw("front").poly(even(fear, 2), "$fur", smooth=True)
    r.poly(even(finn, 1.5), "$inner", smooth=True).draw()
    part(r, "tail_1", (-68, -110)).poly(seg((-68, -110), (-78, -110), 9, 8, ext=3), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-78, -110)).poly(seg((-78, -110), (-84, -103), 8, 6.5, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_3", (-84, -103)).poly(seg((-84, -103), (-86, -95), 6.5, 3.5, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        pad = "$hoof.shade" if far else "$hoof"
        fx, hx = 34 + dx, -48 + dx * 0.8
        fxf = 14 if far else -14
        part(r, f"arm_upper_{s}", (fx, -86))
        r.poly([[fx - 8, -96], [fx + 9, -98], [fx + 6, -74], [fx + 4.5, -50], [fx - 4.5, -50], [fx - 7, -74]],
               fill, smooth=True)
        r.draw("front").poly(seg((fxf, -90), (fxf, -50), 11, 8.5, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -52)).poly(seg((fx, -54), (fx + 1, -12), 8, 6, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -50), (fxf, -12), 8.5, 7, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -12)).poly(seg((fx + 1, -14), (fx + 2, -7), 6, 7, ext=2), fill, smooth=True)
        hf = [[fx - 5, 0], [fx - 3.5, -7], [fx + 6, -7], [fx + 10, 0]]
        r.poly(hf, fill).poly([[fx - 5, 0], [fx - 4.4, -2.6], [fx + 9, -2.6], [fx + 10, 0]], pad, **NONE)
        fhf = [[fxf - 6.5, 0], [fxf - 5, -7], [fxf + 5, -7], [fxf + 6.5, 0]]
        r.draw("front").poly(seg((fxf, -14), (fxf, -7), 7, 7.5, ext=2), "$fur", smooth=True).poly(fhf, "$fur")
        r.poly([[fxf - 6.5, 0], [fxf - 6, -2.6], [fxf + 6, -2.6], [fxf + 6.5, 0]], "$hoof", **NONE).draw()
        hfx = 25 if far else -25
        bk = 5 if far else 0
        thigh = [[hx + 18, -116], [hx + 13, -92], [hx + 7, -70], [hx + 3, -50], [hx - 6, -50], [hx - 12, -70],
                 [hx - 20 + bk * 0.6, -92], [hx - 22 + bk, -110]]
        part(r, f"leg_upper_{s}", (hx, -96)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -84), (hfx, -50), 9.5, 7.5, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 1, -52)).poly(seg((hx - 1, -54), (hx + 1, -12), 8, 6, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -50), (hfx, -12), 7.5, 6.5, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -12)).poly(seg((hx + 1, -14), (hx + 2, -7), 6, 7, ext=2), fill, smooth=True)
        hh = [[hx - 4.5, 0], [hx - 3, -7], [hx + 7, -7], [hx + 11, 0]]
        r.poly(hh, fill).poly([[hx - 4.5, 0], [hx - 4, -2.6], [hx + 10, -2.6], [hx + 11, 0]], pad, **NONE)
        fhh = [[hfx - 5.5, 0], [hfx - 4.5, -7], [hfx + 4.5, -7], [hfx + 5.5, 0]]
        r.draw("front").poly(seg((hfx, -14), (hfx, -7), 6.5, 7, ext=2), "$fur.shade", smooth=True)
        r.poly(fhh, "$fur.shade").poly([[hfx - 5.5, 0], [hfx - 5.2, -2.6], [hfx + 5.2, -2.6], [hfx + 5.5, 0]],
                                       "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#d08a48", "muzzle": "#fff3dc", "inner": "#8a5226", "hoof": "#5d4037",
                "nose": "#5d4037", "eye": "#2b2118", "line": "#4e2a10"},
    "simple": {"fur": "#c98a4b", "muzzle": "#fff3dc", "inner": "#7a4e2a", "hoof": "#5d4037",
               "nose": "#5d4037", "eye": "#2b2118", "line": "#7a5230"},
    "professional": {"fur": "#b98556", "muzzle": "#f8efdc", "inner": "#7a5236", "hoof": "#5a4636",
                     "nose": "#4a3428", "eye": "#262b33", "line": "#4e3622"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 185, "w": 130, "d": 60}, "simple": {"h": 185, "w": 140, "d": 60},
        "professional": {"h": 185, "w": 150, "d": 55}}


def _build_body(style: str) -> Rig:
    """One style of the llama: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Llama", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} caramel-brown woolly llama with a long upright neck and tall "
                             "banana ears, side view facing right; front view; walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "llama"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"llama-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
