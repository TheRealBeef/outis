#!/usr/bin/env python3
"""The moose in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/moose.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/moose.py --style simple --save  # check, and save when the self-check is clear

Bull moose: dark chocolate-brown body with a high shoulder hump, long pale greyish-tan lower legs, a long head
with an overhanging lighter muzzle and a dark nose, a hanging dewlap (bell) on the neck drawing, a stub tail,
broad flat palmate antlers (own part `antlers`; variant antlers none = a cow moose). Hoofed plan, the deer's
quadruped bone structure.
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

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="moose", name="moose", emoji="1FACE", group="animals_nature", subgroup="animal-mammal",
            tags=["moose", "elk", "animal", "mammal", "wild", "forest", "antlers", "bull"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=2, aliases=["elk"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "antlers": ("head", 5), "antlers_far": ("head", 2), "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
NO_STD = {"antlers", "antlers_far"}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "ear_l": 4, "ear_r": 4, "neck": 1}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    std = {} if pid in NO_STD else {"std": pid}
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, z=z, **std)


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


def antlers(r, joint, side, front, far=(-9, 1)):
    """Two parts: antlers_far (side view: the far antler set back, shaded, behind the far ear) and antlers (the
    near one; the front pair). side(fill, dx, dy) draws one antler, front(fill, m) one of the front pair (m = 1
    right, -1 left). Drawing "none" = a doe (variant antlers none)."""
    part(r, "antlers_far", (joint[0] + far[0], joint[1] + far[1]))
    side("$antler.shade", *far)
    r.draw("front").draw("none").draw("none@front").draw()
    part(r, "antlers", joint)
    side("$antler", 0, 0)
    r.draw("front")
    for m in (1, -1):
        front("$antler", m)
    r.draw("none").draw("none@front").draw()


def mpts(pts, m):
    """pts drawn for the viewer's right (m = 1); m = -1 mirrors them about x 0."""
    return [[m * x, y] for x, y in pts]


# ── rounded: overlapping blobs and pills (the rounded deer / cow family) ───

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-22, -86)).ellipse(-24, -86, 27, 22, "$fur").ellipse(-4, -90, 22, 19, "$fur")
    r.draw("front").ellipse(0, -90, 28, 22, "$fur").draw()
    part(r, "chest", (16, -90)).ellipse(18, -91, 29, 25, "$fur").ellipse(10, -106, 19, 12, "$fur")
    r.draw("front").ellipse(0, -84, 22, 18, "$fur").draw()
    # neck: one thick pill forward to the head (carried low, level with the hump), the bell hanging under it
    part(r, "neck", (36, -102)).capsule([34, -100], [50, -112], 13, 12, "$fur")
    r.capsule([52, -102], [54, -84], 5.5, 4.2, "$fur")
    r.draw("front").capsule([0, -96], [0, -112], 13, 12, "$fur").capsule([0, -84], [0, -74], 5.5, 4.2, "$fur")
    r.draw()
    part(r, "head", (52, -118))
    r.ellipse(54, -125, 21, 20, "$fur")
    r.ellipse(76, -112, 17, 12, "$fur", rotate=24).ellipse(76, -112, 17, 12, "$muzzle", rotate=24, **NONE)
    r.ellipse(86, -110, 4, 3, "$nose", **NONE)
    r.line([[73, -101], [78, -99.5], [83, -101.5]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -126, 21, 20, "$fur")
    r.ellipse(0, -104, 14, 14, "$fur").ellipse(0, -104, 14, 14, "$muzzle", **NONE)
    r.ellipse(-5, -103, 3, 2.4, "$nose", **NONE).ellipse(5, -103, 3, 2.4, "$nose", **NONE)
    r.line([[-5, -96], [0, -94.5], [5, -96]], "$line", 2.6)
    r.draw()
    eyes(r, 60, -130, (-9, 9), -130, lambda r_, x, y: RD.eye(r_, x, y, 3.8, 4.8),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))

    def side(fill, dx, dy):
        r.ellipse(52 + dx, -158 + dy, 21, 8, fill, rotate=-10)
        for a, b in (((36, -160), (30, -173)), ((53, -164), (53, -179)), ((69, -164), (76, -176))):
            r.capsule([a[0] + dx, a[1] + dy], [b[0] + dx, b[1] + dy], 4.2, 3.4, fill)
        r.capsule([50 + dx, -142 + dy], [52 + dx, -154 + dy], 4.6, 4.6, fill)

    def front(fill, m):
        r.capsule([m * 10, -142], [m * 20, -150], 4.6, 4.4, fill)
        r.ellipse(m * 34, -152, 19, 8, fill, rotate=m * -18)
        for a, b in (((20, -156), (17, -170)), ((36, -160), (40, -174)), ((50, -154), (60, -164))):
            r.capsule([m * a[0], a[1]], [m * b[0], b[1]], 4.2, 3.4, fill)
    antlers(r, (50, -142), side, front)
    part(r, "ear_l", (42, -138)).ellipse(38, -146, 11, 5.5, "$fur.shade", rotate=-40).draw("front")
    r.ellipse(-25, -136, 12, 6, "$fur", rotate=15).ellipse(-26, -136, 7, 3, "$inner", rotate=15, **NONE)
    r.draw()
    part(r, "ear_r", (40, -134)).ellipse(32, -140, 12, 6, "$fur", rotate=-25)
    r.ellipse(31, -140, 7, 3, "$inner", rotate=-25, **NONE)
    r.draw("front").ellipse(25, -136, 12, 6, "$fur", rotate=-15)
    r.ellipse(26, -136, 7, 3, "$inner", rotate=-15, **NONE).draw()
    part(r, "tail_1", (-46, -96)).capsule([-46, -96], [-54, -102], 5, 4, "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        leg = "$leg.shade" if far else "$leg"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 26 + dx, -34 + dx
        ffx = 16 if far else -16
        part(r, f"arm_upper_{s}", (fx, -74)).capsule([fx, -76], [fx, -46], 8, 7, fill)
        r.draw("front").capsule([ffx, -70], [ffx, -46], 7, 6.6, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -46)).capsule([fx, -48], [fx, -8], 6.4, 6, leg)
        r.draw("front").capsule([ffx, -48], [ffx, -8], 6.2, 6, "$leg").draw()
        part(r, f"hand_{s}", (fx, -7)).ellipse(fx + 2, -5, 8, 5, leg)
        r.ellipse(fx + 2, -5, 8, 5, hoof, **NONE)
        r.draw("front").ellipse(ffx, -5, 7.5, 5, "$leg").ellipse(ffx, -5, 7.5, 5, "$hoof", **NONE).draw()
        hfx = 25 if far else -25
        part(r, f"leg_upper_{s}", (hx, -78)).capsule([hx + 2, -80], [hx - 2, -46], 10, 7, fill)
        r.draw("front").capsule([hfx, -62], [hfx, -46], 6.4, 6, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 2, -46)).capsule([hx - 2, -48], [hx, -8], 6.4, 6, leg)
        r.draw("front").capsule([hfx, -48], [hfx, -8], 6, 5.8, "$leg.shade").draw()
        part(r, f"foot_{s}", (hx, -7)).ellipse(hx + 2, -5, 8, 5, leg)
        r.ellipse(hx + 2, -5, 8, 5, hoof, **NONE)
        r.draw("front").ellipse(hfx, -5, 7, 4.5, "$leg.shade").ellipse(hfx, -5, 7, 4.5, "$hoof.shade", **NONE)
        r.draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block hooves, one chord shade ───

def draw_simple(r):
    import dog as D

    def chord(pts, a, b, fill):
        _lit, dark = chord_split(pts, a, b, least=6)
        if dark:
            r.poly(dark, fill, **NONE)
    hips = [[8, -110], [-18, -110], [-36, -106], [-47, -97], [-50, -86], [-46, -75], [-34, -68], [-14, -66],
            [8, -67]]
    chest = [[-12, -110], [2, -117], [16, -123], [28, -120], [38, -110], [44, -96], [41, -80], [30, -69],
             [-12, -66]]
    part(r, "hips", (-20, -88)).poly(hips, "$fur")
    chord(hips, (-52, -74), (8, -78), "$fur.shade")
    r.draw("front")
    barrel = [[-24, -110], [24, -110], [32, -100], [34, -86], [30, -74], [20, -68], [-20, -68], [-30, -74],
              [-34, -86], [-32, -100]]
    r.poly(barrel, "$fur")
    chord(barrel, (6, -64), (36, -100), "$fur.shade")
    r.draw()
    part(r, "chest", (16, -90)).poly(chest, "$fur")
    chord(chest, (-12, -72), (46, -92), "$fur.shade")
    r.draw("front").draw()
    # neck: short thick block forward, the bell a tapered block hanging under the throat
    part(r, "neck", (38, -106)).poly([[24, -116], [40, -122], [54, -122], [58, -108], [52, -96], [40, -92],
                                       [30, -96]], "$fur")
    r.poly([[46, -100], [55, -103], [56, -92], [53, -82], [49, -83], [47, -92]], "$fur")
    r.draw("front").poly([[-12, -118], [12, -118], [14, -94], [-14, -94]], "$fur")
    r.poly([[-4, -84], [4, -84], [3, -72], [-3, -72]], "$fur")
    r.draw()
    head = [[46, -136], [56, -143], [68, -141], [78, -133], [88, -124], [95, -117], [95, -109], [90, -103],
            [82, -105], [74, -101], [64, -107], [54, -115], [47, -125]]
    part(r, "head", (54, -122)).poly(head, "$fur")
    chord(head, (50, -108), (78, -116), "$fur.shade")
    r.poly([[76, -132], [88, -124], [95, -117], [95, -109], [90, -103], [82, -105], [76, -104], [72, -118]],
           "$muzzle", **NONE)
    r.poly([[88, -120], [93, -117], [93, -112], [88, -113]], "$nose", **NONE)
    r.line([[76, -106], [81, -105], [85, -107]], "$line", 2.4)
    r.draw("front")
    fh = [[0, -145], [12, -145], [18, -138], [19, -126], [15, -116], [14, -100], [10, -92], [0, -90]]
    r.poly(sym(fh), "$fur").poly(sym([[0, -114], [13, -114], [14, -100], [10, -92], [0, -90]]), "$muzzle", **NONE)
    r.poly([[-8, -101], [-3, -101], [-3, -97], [-8, -97]], "$nose", **NONE)
    r.poly([[3, -101], [8, -101], [8, -97], [3, -97]], "$nose", **NONE)
    r.line([[-5, -93.5], [0, -92.5], [5, -93.5]], "$line", 2.4)
    r.draw()
    eyes(r, 62, -130, (-9, 9), -130, lambda r_, x, y: D._eye_plain(r_, x, y, 34),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 34))

    palm = [[56, -140], [62, -142], [72, -150], [86, -152], [90, -164], [82, -159], [76, -172], [70, -160],
            [62, -174], [56, -160], [46, -170], [44, -158], [38, -164], [40, -152], [50, -148]]

    def side(fill, dx, dy):
        r.poly(sh(palm, dx, dy), fill)

    fpalm = [[8, -144], [14, -150], [24, -152], [40, -152], [52, -150], [60, -158], [54, -160], [52, -170],
             [46, -160], [40, -172], [34, -160], [26, -170], [22, -158], [16, -158], [10, -152]]

    def front(fill, m):
        r.poly(mpts(fpalm, m), fill)
    antlers(r, (56, -142), side, front)
    ear = [[52, -134], [40, -142], [30, -145], [34, -136], [48, -128]]
    fear = [[14, -136], [26, -142], [38, -142], [32, -133], [16, -131]]
    fin = [[18, -135], [27, -139], [34, -139], [30, -135], [19, -133]]
    part(r, "ear_l", (50, -134)).poly(sh(ear, 6, -3), "$fur.shade").draw("front")
    r.poly(mirror(fear), "$fur").poly(mirror(fin), "$inner", **NONE).draw()
    part(r, "ear_r", (50, -130)).poly(ear, "$fur")
    r.poly([[48, -133], [40, -139], [35, -141], [37, -137], [46, -131]], "$inner", **NONE)
    r.draw("front").poly(fear, "$fur").poly(fin, "$inner", **NONE).draw()
    part(r, "tail_1", (-46, -98)).poly(seg((-46, -98), (-55, -104), 9, 5, ext=3), "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        leg = "$leg.shade" if far else "$leg"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 28 + dx, -32 + dx
        fxf = 14 if far else -14
        part(r, f"arm_upper_{s}", (fx, -78)).poly(seg((fx, -80), (fx, -44), 14, 11, ext=8), fill)
        r.draw("front").poly(seg((fxf, -72), (fxf, -44), 12, 11, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -44)).poly(seg((fx, -46), (fx + 1, -9), 10, 9, ext=3), leg)
        r.draw("front").poly(seg((fxf, -46), (fxf, -9), 10, 9, ext=3), "$leg").draw()
        hf = [[fx - 4.5, 0], [fx - 4, -7], [fx + 6, -7], [fx + 7, 0]]
        part(r, f"hand_{s}", (fx + 1, -9)).poly([[fx - 4.5, 0], [fx - 3.5, -11], [fx + 5.5, -11], [fx + 7, 0]], leg)
        r.poly(hf, hoof, **NONE)
        fhf = [[fxf - 5.5, 0], [fxf - 5, -8], [fxf + 5, -8], [fxf + 5.5, 0]]
        r.draw("front").poly(fhf, "$leg").poly(fhf, "$hoof", **NONE).draw()
        hfx = 24 if far else -24
        thigh = [[hx + 14, -102], [hx + 10, -72], [hx + 4, -44], [hx - 6, -44], [hx - 14, -72], [hx - 15, -96]]
        part(r, f"leg_upper_{s}", (hx, -84)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -62), (hfx, -44), 10, 9, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 1, -44)).poly(seg((hx - 1, -46), (hx + 1, -9), 10, 9, ext=3), leg)
        r.draw("front").poly(seg((hfx, -46), (hfx, -9), 9, 8.5, ext=3), "$leg.shade").draw()
        hh = [[hx - 4.5, 0], [hx - 4, -7], [hx + 6, -7], [hx + 7, 0]]
        part(r, f"foot_{s}", (hx + 1, -9)).poly([[hx - 4.5, 0], [hx - 3.5, -11], [hx + 5.5, -11], [hx + 7, 0]], leg)
        r.poly(hh, hoof, **NONE)
        fhh = [[hfx - 5, 0], [hfx - 4.5, -8], [hfx + 4.5, -8], [hfx + 5, 0]]
        r.draw("front").poly(fhh, "$leg.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real bull-moose contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    S = dict(smooth=True)
    hips = [[10, -148], [-20, -146], [-46, -142], [-62, -134], [-70, -120], [-70, -104], [-62, -94], [-44, -90],
            [-20, -90], [10, -90], [14, -118]]
    chest = [[-10, -146], [6, -156], [22, -162], [38, -160], [52, -152], [62, -138], [66, -120], [62, -104],
             [52, -94], [30, -90], [-10, -90], [-14, -118]]
    part(r, "hips", (-36, -118)).poly(hips, "$fur", **S)
    r.poly([[-66, -98], [-60, -93], [-44, -90.5], [-20, -90.5], [10, -91], [10, -96], [-20, -96], [-44, -97],
            [-60, -101]], "$fur.shade", **S, **NONE)
    r.ellipse(-32, -141, 15, 2, "$fur.light", rotate=-3, **NONE)
    r.draw("front")
    barrel = [[-26, -150], [26, -150], [32, -136], [34, -120], [30, -104], [20, -94], [-20, -94], [-30, -104],
              [-34, -120], [-32, -136]]
    r.poly(barrel, "$fur", **S)
    r.poly([[34, -120], [30, -104], [20, -94], [8, -94], [24, -106], [31, -124]], "$fur.shade", **S, **NONE)
    r.draw()
    part(r, "chest", (26, -120)).poly(chest, "$fur", **S)
    r.poly([[66, -120], [62, -104], [52, -94], [30, -90], [6, -90], [6, -94], [32, -97], [56, -108]],
           "$fur.shade", **S, **NONE)
    r.ellipse(16, -156, 10, 1.8, "$fur.light", rotate=-18, **NONE)
    r.draw("front").draw()
    # neck: short and thick, carried forward at hump height; the bell (dewlap) hangs under the throat
    neck = [[40, -158], [56, -158], [72, -156], [86, -150], [84, -130], [78, -118], [68, -112], [58, -110],
            [50, -118]]
    part(r, "neck", (54, -136)).poly(neck, "$fur", **S)
    r.poly([[66, -118], [77, -120], [77, -106], [74, -94], [70, -91], [67, -98], [66, -110]], "$fur", **S)
    r.draw("front").poly([[-15, -152], [15, -152], [18, -124], [-18, -124]], "$fur", **S)
    r.poly(sym([[0, -112], [5, -112], [6, -100], [3, -91], [0, -90]]), "$fur", **S)
    r.draw()
    head = [[74, -158], [84, -163], [96, -161], [108, -152], [119, -141], [128, -132], [133, -124], [132, -115],
            [126, -110], [119, -112], [113, -108], [104, -110], [94, -118], [84, -126], [76, -136], [72, -148]]
    part(r, "head", (82, -146)).poly(head, "$fur", **S)
    r.poly([[110, -147], [119, -141], [128, -132], [133, -124], [132, -115], [126, -110], [119, -112],
            [113, -110], [106, -120], [105, -136]], "$muzzle", **S)
    r.ellipse(127, -123, 3.6, 2.4, "$nose", rotate=-25, **NONE)
    r.ellipse(86, -158, 7, 1.6, "$fur.light", rotate=-10, **NONE)
    r.poly([[78, -132], [92, -120], [104, -111], [92, -122.5]], "$fur.shade", **S, **NONE)
    r.line([[124, -112], [118, -113.5], [112, -112.5]], "$line", 1.6)
    r.draw("front")
    r.poly(sym([[0, -168], [12, -167], [17, -158], [16, -146], [13, -134], [15, -122], [14, -112], [8, -106],
                [0, -105]]), "$fur", **S)
    r.poly(sym([[0, -134], [12, -134], [15, -122], [14, -112], [8, -106], [0, -105]]), "$muzzle", **S)
    r.ellipse(-6, -116, 2.8, 2.2, "$nose", **NONE).ellipse(6, -116, 2.8, 2.2, "$nose", **NONE)
    r.ellipse(-6, -160, 4.5, 1.4, "$fur.light", rotate=-8, **NONE)
    r.line([[-4, -108.5], [0, -108], [4, -108.5]], "$line", 1.6)
    r.draw()
    eyes(r, 97, -148, (-10, 10), -150, lambda r_, x, y: D._eye_oval(r_, x, y, 40),
         lambda r_, x, y: D._blink(2)(r_, x, y, 40))

    palm = [[84, -156], [90, -158], [96, -168], [104, -176], [112, -180], [116, -190], [109, -186], [106, -198],
            [100, -188], [94, -201], [88, -190], [80, -200], [76, -188], [68, -195], [66, -184], [74, -176],
            [80, -166]]

    def side(fill, dx, dy):
        r.poly(sh(palm, dx, dy), fill)

    fpalm = [[8, -162], [14, -168], [26, -172], [40, -174], [52, -180], [58, -192], [51, -188], [48, -198],
             [42, -188], [36, -198], [31, -186], [24, -192], [21, -180], [12, -176], [8, -168]]

    def front(fill, m):
        r.poly(mpts(fpalm, m), fill)
    antlers(r, (86, -158), side, front, far=(-11, 2))
    ear = [[86, -154], [78, -162], [66, -168], [61, -167], [67, -158], [80, -150]]
    fear = [[14, -156], [26, -163], [38, -164], [33, -156], [16, -151]]
    fin = [[19, -156], [27, -160], [34, -161], [30, -157], [20, -153.5]]
    part(r, "ear_l", (84, -154)).poly(sh(ear, 6, -3), "$fur.shade", **S).draw("front")
    r.poly(mirror(fear), "$fur", **S).poly(mirror(fin), "$inner", **S).draw()
    part(r, "ear_r", (84, -152)).poly(ear, "$fur", **S)
    r.poly([[81, -157], [74, -162], [67, -165], [70, -160], [78, -155]], "$inner", **S)
    r.draw("front").poly(fear, "$fur", **S).poly(fin, "$inner", **S).draw()
    part(r, "tail_1", (-68, -132)).poly(seg((-68, -132), (-76, -124), 8, 5, ext=2), "$fur", **S)
    r.draw("front").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        leg = "$leg.shade" if far else "$leg"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 42 + dx, -46 + dx * 0.8
        fxf = 12 if far else -12
        part(r, f"arm_upper_{s}", (fx, -112))
        r.poly([[fx - 12, -118], [fx + 12, -120], [fx + 7, -82], [fx + 4, -50], [fx - 4, -50], [fx - 7, -78]],
               fill, **S)
        r.draw("front").poly(seg((fxf, -100), (fxf, -50), 10, 8, ext=2), "$fur", **S).draw()
        part(r, f"arm_lower_{s}", (fx, -50)).poly(seg((fx, -53), (fx + 1, -9), 7, 5.5, ext=3), leg, **S)
        r.draw("front").poly(seg((fxf, -53), (fxf, -9), 8, 6.5, ext=3), "$leg", **S).draw()
        part(r, f"hand_{s}", (fx + 1, -9)).poly(seg((fx + 1, -11), (fx + 2, -6), 5.5, 6, ext=2), leg, **S)
        hf = [[fx - 3, 0], [fx - 2.5, -7], [fx + 5, -7], [fx + 7.5, 0]]
        r.poly(hf, leg).poly(hf, hoof, **NONE)
        fhf = [[fxf - 4.5, 0], [fxf - 4, -7], [fxf + 4, -7], [fxf + 4.5, 0]]
        r.draw("front").poly(seg((fxf, -11), (fxf, -6), 6, 6.5, ext=2), "$leg", **S).poly(fhf, "$leg")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 22 if far else -22
        thigh = [[hx + 18, -126], [hx + 14, -94], [hx + 3, -68], [hx - 4, -50], [hx - 12, -50], [hx - 12, -68],
                 [hx - 22, -90], [hx - 23, -114]]
        part(r, f"leg_upper_{s}", (hx, -112)).poly(thigh, fill, **S)
        r.draw("front").poly(seg((hfx, -70), (hfx, -48), 8, 7, ext=2), "$fur.shade", **S).draw()
        part(r, f"leg_lower_{s}", (hx - 8, -51)).poly(seg((hx - 8, -54), (hx - 2, -9), 7, 5.5, ext=3), leg, **S)
        r.draw("front").poly(seg((hfx, -50), (hfx, -9), 7, 6, ext=3), "$leg.shade", **S).draw()
        part(r, f"foot_{s}", (hx - 2, -9)).poly(seg((hx - 2, -11), (hx - 1, -6), 5.5, 6, ext=2), leg, **S)
        hh = [[hx - 6, 0], [hx - 5.5, -7], [hx + 2, -7], [hx + 4.5, 0]]
        r.poly(hh, leg).poly(hh, hoof, **NONE)
        fhh = [[hfx - 4, 0], [hfx - 3.5, -7], [hfx + 3.5, -7], [hfx + 4, 0]]
        r.draw("front").poly(seg((hfx, -11), (hfx, -6), 5.5, 6, ext=2), "$leg.shade", **S)
        r.poly(fhh, "$leg.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#9a5a32", "muzzle": "#c98a4b", "inner": "#c98a4b", "leg": "#d9bc8e", "antler": "#f0d9a8",
                "hoof": "#5d4037", "nose": "#3b2416", "eye": "#2b2118", "line": "#3d2210"},
    "simple": {"fur": "#9c5f34", "muzzle": "#c98a4b", "inner": "#c98a4b", "leg": "#d8bc92", "antler": "#f2dcae",
               "hoof": "#5d4037", "nose": "#3b2416", "eye": "#2b2118", "line": "#5e3920"},
    "professional": {"fur": "#7a5038", "muzzle": "#9b7152", "inner": "#a88466", "leg": "#bba68c",
                     "antler": "#d9c49a", "hoof": "#4a3428", "nose": "#2e2420", "eye": "#262b33",
                     "line": "#382418"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 230, "w": 190, "d": 160}, "simple": {"h": 230, "w": 200, "d": 160},
        "professional": {"h": 230, "w": 240, "d": 135}}


def _build_body(style: str) -> Rig:
    """One style of the moose: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Moose", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.variant("antlers", "none", swaps={"antlers": "none", "antlers_far": "none"})
    r.data["description"] = (f"{style.capitalize()} dark-brown moose (a bull with broad palmate antlers; antlers "
                             "none = a cow moose), side view facing right; front view; walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "moose"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"moose-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
