#!/usr/bin/env python3
"""The rhinoceros in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names, states and metadata are shared; every style builds its own
bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/rhinoceros.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/rhinoceros.py --style simple --save  # check, and save when the self-check is clear

Rhinoceros (quadruped template, heavy plan): grey thick-skinned barrel body with a shoulder hump, a long low head
carried forward and down, two cream-grey horns on the snout (the front one long and curving up, the back one
short: their own part, another material out of the silhouette), small upright ears at the back of the skull,
small eyes low on the face, short thick pillar legs with pale toenails, a thin tail with a dark tuft. Front view:
the head over the chest with the horns standing up the middle, ears out at the top corners, forelegs apart, hind
legs peeking out wider. States: "rest" and "charge" (head lowered, horn forward).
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

from outis_anim import Rig, in_px, shade_split, soft  # noqa: E402

META = dict(id="rhinoceros", name="rhinoceros", emoji="1F98F", group="animals_nature", subgroup="animal-mammal",
            tags=["rhinoceros", "rhino", "animal", "mammal", "wild", "safari", "horn"], kind="creature",
            template="quadruped", plan="heavy", drawn="side", main="fur", tier=2, aliases=["rhino"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "horn": ("head", 7),
    "eye_r": ("head", 10), "ear_l": ("head", 3), "ear_r": ("head", 8),
    "tail_1": ("hips", 1), "tail_2": ("tail_1", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
EXTRA = {"horn"}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "ear_l": 5, "ear_r": 5, "neck": 1}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent,
                  std=None if pid in EXTRA else pid, z=z)


def front_view(r):
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_Z[p["id"]]} if p["id"] in FRONT_Z else {})}
    return r.view("front", pose)


def mirror(pts, cx=0.0):
    return [[2 * cx - x, y] for x, y in pts]


def sym(half, cx=0.0):
    """A symmetric outline from its right half (top to bottom, x >= cx)."""
    return [[x, y] for x, y in half] + [[2 * cx - x, y] for x, y in reversed(half)]


def sh(pts, dx=0.0, dy=0.0):
    return [[x + dx, y + dy] for x, y in pts]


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


def horn(r, pts, smooth, fill="$horn"):
    """One horn: a stroked base-colour copy (joins the silhouette) under the stroke-none horn fill."""
    r.poly(pts, "$fur", smooth=smooth).poly(pts, fill, smooth=smooth, **NONE)


def states(r, down, front_drop):
    """rest = head carried as drawn; charge = neck and head turned down so the front horn points ahead (side), the
    head dropped a little over the chest (front)."""
    r.state("rest", {"neck": {"rotate": 0}, "head": {"rotate": 0}})
    r.state("charge", {"neck": {"rotate": down[0]}, "head": {"rotate": down[1]}})
    r.state("rest@front", {"neck": {"rotate": 0}, "head": {"rotate": 0, "y": 0}})
    r.state("charge@front", {"neck": {"rotate": 0}, "head": {"rotate": 0, "y": in_px(front_drop)}})
    return r


# ── rounded: overlapping blobs and pills (rounded elephant / cow family) ───

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-30, -78)).ellipse(-32, -78, 42, 36, "$fur")
    r.draw("front").ellipse(0, -90, 27, 24, "$fur").draw()
    part(r, "chest", (14, -80)).ellipse(14, -81, 42, 38, "$fur")
    r.draw("front").ellipse(0, -80, 32, 27, "$fur").draw()
    part(r, "neck", (50, -84)).ellipse(52, -82, 18, 24, "$fur")
    r.draw("front").draw()
    part(r, "head", (62, -78)).ellipse(80, -70, 28, 21, "$fur", rotate=18)
    r.ellipse(104, -58, 14, 12.5, "$fur")
    r.line([[103, -47.5], [108, -46.5], [113, -49]], "$line", 2.6)
    r.draw("front").ellipse(0, -70, 21, 25, "$fur").ellipse(0, -50, 15, 11.5, "$fur")
    r.line([[-6, -41.5], [0, -40], [6, -41.5]], "$line", 2.6)
    r.draw()
    eyes(r, 86, -72, (-12, 12), -72, lambda r_, x, y: r_.ellipse(x, y, 3.6, 4.4, "$eye", **NONE).circle(
        x + 1.3, y - 1.8, 2.7, "#ffffff", **NONE), lambda r_, x, y: RD.closed_eye(r_, x, y, 3.6))
    part(r, "ear_l", (62, -88)).ellipse(58, -98, 6.5, 12, "$fur.shade", rotate=-22)
    r.draw("front").ellipse(19, -94, 6.5, 12, "$fur", rotate=28).draw()
    part(r, "ear_r", (66, -86)).ellipse(64, -96, 6.5, 12, "$fur", rotate=-14)
    r.draw("front").ellipse(-19, -94, 6.5, 12, "$fur", rotate=-28).draw()
    front = soft([[98, -66], [104, -78], [110, -94], [116, -108], [120, -100], [120, -84], [116, -66]], 4)
    back = soft([[84, -80], [88, -90], [92, -96], [97, -86], [96, -76]], 3)
    part(r, "horn", (104, -68))
    horn(r, back, True)
    horn(r, front, True)
    r.draw("front")
    horn(r, soft([[-7, -76], [-4, -88], [0, -96], [4, -88], [7, -76]], 3), True)
    horn(r, soft([[-9, -56], [-6, -78], [-2, -100], [2, -100], [6, -78], [9, -56]], 4), True)
    r.draw()
    part(r, "tail_1", (-70, -96)).capsule([-70, -96], [-77, -80], 5.2, 4.0, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-77, -80)).capsule([-77, -80], [-79, -68], 4.0, 3.4, "$fur")
    tuft = "M -79 -72 Q -75 -66 -75.4 -60 L -79 -51 L -82.6 -60 Q -83 -66 -79 -72 Z"
    r.path(tuft, "$fur").path(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 30 + dx, -44 + dx
        ffx = 27 if far else -27
        hfx = 29 if far else -29
        part(r, f"arm_upper_{s}", (fx, -66)).capsule([fx, -68], [fx, -34], 13.5, 12, fill)
        r.draw("front").capsule([ffx, -60], [ffx, -32], 11.5, 11, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -34)).capsule([fx, -34], [fx, -11], 12, 12, fill)
        r.draw("front").capsule([ffx, -32], [ffx, -11], 11, 11, "$fur").draw()
        part(r, f"hand_{s}", (fx, -9)).ellipse(fx + 2, -6.5, 14.5, 6.5, fill)
        for nx in (fx + 9, fx + 1):
            r.ellipse(nx, -5, 3.6, 2.8, "$nail", **NONE)
        r.draw("front").ellipse(ffx, -6.5, 13, 6.5, "$fur")
        for nx in (ffx - 5, ffx + 5):
            r.ellipse(nx, -5, 3.6, 2.8, "$nail", **NONE)
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -70)).capsule([hx, -72], [hx, -34], 14.5, 12, fill)
        r.draw("front").capsule([hfx, -44], [hfx, -30], 10, 9.5, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -34)).capsule([hx, -34], [hx, -11], 12, 12, fill)
        r.draw("front").capsule([hfx, -30], [hfx, -11], 9.5, 9.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -9)).ellipse(hx + 2, -6.5, 14.5, 6.5, fill)
        for nx in (hx + 9, hx + 1):
            r.ellipse(nx, -5, 3.6, 2.8, "$nail", **NONE)
        r.draw("front").ellipse(hfx, -6, 11, 6, "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    front_view(r)
    return states(r, (10, 14), 6)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block feet, one chord shade ───

def draw_simple(r):
    import dog as D

    def chorded(pts, a, b, fill="$fur"):
        lit, dark = shade_split(pts, a, b, least=6)
        r.poly(pts, fill)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)
    hips = [[10, -112], [-20, -115], [-46, -110], [-64, -98], [-72, -80], [-70, -62], [-60, -48], [-40, -41],
            [-10, -40], [10, -40]]
    chest = [[-20, -114], [6, -122], [28, -121], [46, -110], [55, -92], [54, -68], [44, -50], [24, -40], [-20, -40]]
    part(r, "hips", (-30, -78))
    chorded(hips, (-80, -48), (20, -56))
    barrel = [[-14, -113], [14, -113], [26, -104], [29, -86], [25, -70], [-25, -70], [-29, -86], [-26, -104]]
    r.draw("front")
    chorded(barrel, (-50, -62), (50, -82))
    r.draw()
    part(r, "chest", (14, -80))
    chorded(chest, (-30, -42), (70, -70))
    fchest = [[-24, -104], [24, -104], [31, -92], [31, -70], [26, -54], [-26, -54], [-31, -70], [-31, -92]]
    r.draw("front")
    chorded(fchest, (-50, -46), (50, -72))
    r.draw()
    part(r, "neck", (48, -86)).poly([[36, -112], [56, -106], [66, -80], [58, -58], [40, -62]], "$fur")
    r.draw("front").draw()
    head = [[54, -92], [66, -96], [82, -90], [98, -80], [112, -70], [117, -60], [114, -50], [104, -45], [86, -46],
            [68, -52], [56, -64], [51, -78]]
    part(r, "head", (60, -78))
    chorded(head, (60, -40), (124, -64))
    r.line([[103, -48.5], [108, -47.5], [113, -50]], "$line", 2.7)
    fhead = sym([[0, -96], [13, -96], [20, -86], [21, -70], [17, -56], [13, -44], [0, -41]])
    r.draw("front")
    chorded(fhead, (-30, -40), (40, -64))
    r.line([[-6, -44.5], [0, -43], [6, -44.5]], "$line", 2.7)
    r.draw()
    eyes(r, 86, -72, (-11, 11), -72, lambda r_, x, y: D._eye_plain(r_, x, y, 44),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 44))
    ear = [[60, -88], [56, -100], [58, -110], [64, -104], [68, -90]]
    part(r, "ear_l", (60, -90)).poly(sh(ear, -5, -3), "$fur.shade")
    fear = [[-15, -92], [-23, -104], [-26, -112], [-18, -108], [-9, -96]]
    r.draw("front").poly(mirror(fear), "$fur").draw()
    part(r, "ear_r", (64, -88)).poly(ear, "$fur")
    r.draw("front").poly(fear, "$fur").draw()
    front = [[98, -68], [106, -84], [113, -104], [118, -110], [120, -92], [118, -66]]
    back = [[84, -82], [90, -96], [94, -98], [97, -84], [96, -76]]
    part(r, "horn", (104, -68))
    horn(r, back, False)
    horn(r, front, False)
    r.draw("front")
    horn(r, [[-7, -80], [-2, -94], [2, -94], [7, -80]], False)
    horn(r, [[-9, -56], [-5, -80], [-1, -102], [1, -102], [5, -80], [9, -56]], False)
    r.draw()
    part(r, "tail_1", (-70, -98)).poly(seg((-70, -98), (-77, -80), 7.2, 5.4, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-77, -80)).poly(seg((-77, -80), (-79, -68), 5.4, 4.6, ext=2), "$fur")
    tuft = [[-81.6, -71], [-76.4, -71], [-76, -62], [-79, -52], [-82, -62]]
    r.poly(tuft, "$fur").poly(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 30 + dx, -44 + dx
        ffx = 27 if far else -27
        hfx = 30 if far else -30
        part(r, f"arm_upper_{s}", (fx, -66)).poly(seg((fx, -70), (fx, -34), 27, 22, ext=6), fill)
        r.draw("front").poly(seg((ffx, -60), (ffx, -32), 22, 21, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -34)).poly(seg((fx, -34), (fx, -11), 22, 21, ext=3), fill)
        r.draw("front").poly(seg((ffx, -32), (ffx, -11), 21, 20, ext=3), "$fur").draw()
        foot = [[fx - 12, 0], [fx - 11, -13], [fx + 12, -13], [fx + 14, 0]]
        part(r, f"hand_{s}", (fx, -11)).poly(foot, fill)
        r.poly([[fx + 5, -1.5], [fx + 5, -7.5], [fx + 11, -7.5], [fx + 12, -1.5]], "$nail", **NONE)
        ffoot = [[ffx - 12, 0], [ffx - 11, -13], [ffx + 11, -13], [ffx + 12, 0]]
        r.draw("front").poly(ffoot, "$fur")
        for nx in (ffx - 7, ffx + 2):
            r.poly([[nx, -1.5], [nx, -7.5], [nx + 5, -7.5], [nx + 5, -1.5]], "$nail", **NONE)
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -70)).poly(seg((hx, -74), (hx, -34), 29, 22, ext=6), fill)
        r.draw("front").poly(seg((hfx, -44), (hfx, -30), 18, 17, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -34)).poly(seg((hx, -34), (hx, -11), 22, 21, ext=3), fill)
        r.draw("front").poly(seg((hfx, -30), (hfx, -11), 17, 17, ext=3), "$fur.shade").draw()
        hfoot = [[hx - 12, 0], [hx - 11, -13], [hx + 12, -13], [hx + 14, 0]]
        part(r, f"foot_{s}", (hx, -11)).poly(hfoot, fill)
        r.poly([[hx + 5, -1.5], [hx + 5, -7.5], [hx + 11, -7.5], [hx + 12, -1.5]], "$nail", **NONE)
        r.draw("front").poly([[hfx - 10, 0], [hfx - 9, -12], [hfx + 9, -12], [hfx + 10, 0]], "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    front_view(r)
    return states(r, (10, 14), 6)


# ── professional: real rhino contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[10, -128], [-20, -128], [-48, -127], [-72, -120], [-90, -104], [-96, -86], [-92, -68], [-80, -56],
            [-56, -50], [-24, -48], [10, -48], [14, -88]]
    chest = [[-16, -128], [6, -133], [28, -140], [46, -134], [58, -118], [64, -96], [60, -74], [48, -56], [26, -48],
             [-16, -48], [-20, -88]]
    part(r, "hips", (-40, -88)).poly(hips, "$fur", smooth=True)
    r.poly([[-80, -56], [-56, -50], [-24, -48], [10, -48], [10, -56], [-24, -57], [-56, -59], [-76, -64]],
           "$fur.shade", smooth=True, **NONE)
    r.poly([[-62, -100], [-58, -80], [-60, -62], [-64, -78], [-66, -96]], "$fur.shade", smooth=True, **NONE)
    r.poly([[-50, -124], [-30, -126], [-32, -123], [-50, -121]], "$fur.light", smooth=True, **NONE)
    r.draw("front")
    barrel = [[-12, -129], [12, -129], [25, -120], [30, -96], [26, -76], [-26, -76], [-30, -96], [-25, -120]]
    r.poly(barrel, "$fur", smooth=True).draw()
    part(r, "chest", (22, -92)).poly(chest, "$fur", smooth=True)
    r.poly([[-16, -48], [26, -48], [48, -56], [60, -74], [54, -70], [26, -57], [-16, -57]], "$fur.shade",
           smooth=True, **NONE)
    r.poly([[2, -118], [6, -96], [2, -72], [-2, -90], [-2, -110]], "$fur.shade", smooth=True, **NONE)
    r.poly([[14, -134], [28, -138], [36, -135], [20, -132]], "$fur.light", smooth=True, **NONE)
    r.draw("front")
    fchest = sym([[0, -114], [21, -112], [28, -100], [29, -82], [23, -64], [15, -56], [0, -56]])
    r.poly(fchest, "$fur", smooth=True)
    r.poly([[-26, -60], [26, -60], [33, -68], [18, -64], [-18, -64], [-33, -68]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "neck", (54, -104)).poly([[38, -132], [58, -126], [74, -104], [76, -80], [62, -68], [46, -80]],
                                     "$fur", smooth=True)
    r.draw("front").draw()
    head = [[68, -98], [80, -102], [94, -96], [108, -86], [122, -76], [132, -68], [137, -60], [134, -52], [120, -48],
            [102, -50], [86, -56], [72, -66], [64, -82]]
    part(r, "head", (68, -86)).poly(head, "$fur", smooth=True)
    r.poly([[86, -56], [102, -50], [120, -48], [134, -52], [126, -54], [104, -55], [88, -60]], "$fur.shade",
           smooth=True, **NONE)
    r.poly([[80, -95], [89, -96], [94, -93], [85, -92]], "$fur.light", smooth=True, **NONE)
    r.line([[124, -50.5], [129, -50], [134, -52.5]], "$line", 1.6)
    r.draw("front")
    fhead = sym([[0, -102], [12, -100], [19, -90], [20, -74], [16, -60], [12, -48], [0, -44]])
    r.poly(fhead, "$fur", smooth=True)
    r.poly([[-12, -96], [-4, -99], [-8, -95], [-14, -92]], "$fur.light", smooth=True, **NONE)
    r.line([[-6, -46.5], [0, -45], [6, -46.5]], "$line", 1.6)
    r.draw()
    eyes(r, 98, -78, (-13, 13), -78, lambda r_, x, y: D._eye_oval(r_, x, y, 44),
         lambda r_, x, y: D._blink(2)(r_, x, y, 44))
    ear = [[66, -94], [62, -106], [62, -116], [66, -120], [71, -114], [74, -100], [72, -92]]
    ein = [[65, -104], [65, -114], [68, -116], [70, -110], [69, -102]]
    part(r, "ear_l", (64, -94)).poly(sh(ear, -6, -3), "$fur.shade", smooth=True)
    fear = [[-14, -96], [-20, -106], [-26, -114], [-22, -118], [-14, -112], [-8, -100]]
    fein = [[-15, -102], [-20, -110], [-21, -114], [-16, -110], [-12, -103]]
    r.draw("front").poly(mirror(fear), "$fur", smooth=True)
    r.poly(mirror(fein), "$inner", smooth=True, **NONE).draw()
    part(r, "ear_r", (68, -94)).poly(ear, "$fur", smooth=True).poly(ein, "$inner", smooth=True, **NONE)
    r.draw("front").poly(fear, "$fur", smooth=True).poly(fein, "$inner", smooth=True, **NONE).draw()
    front = [[116, -76], [120, -88], [124, -104], [128, -120], [132, -124], [135, -110], [137, -92], [137, -72],
             [133, -64]]
    back = [[100, -90], [104, -100], [108, -106], [112, -98], [114, -84]]
    part(r, "horn", (124, -72))
    horn(r, back, True)
    horn(r, front, True)
    r.poly([[126, -110], [129, -118], [130, -112], [128, -104]], "$horn.light", smooth=True, **NONE)
    r.draw("front")
    horn(r, [[-6, -84], [-3, -96], [0, -102], [3, -96], [6, -84]], True)
    horn(r, [[-8, -54], [-6, -78], [-3, -100], [0, -108], [3, -100], [6, -78], [8, -54]], True)
    r.draw()
    part(r, "tail_1", (-92, -104)).poly(seg((-92, -104), (-98, -84), 5, 3.8, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-98, -84)).poly(seg((-98, -84), (-99, -68), 3.8, 3.0, ext=2), "$fur", smooth=True)
    tuft = [[-100.5, -72], [-97.5, -72], [-97, -62], [-99, -54], [-101, -62]]
    r.poly(tuft, "$fur", smooth=True).poly(tuft, "$tuft", smooth=True, **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 36 + dx, -60 + dx * 0.8
        ffx = 27 if far else -27
        hfx = 29 if far else -29
        part(r, f"arm_upper_{s}", (fx, -84))
        r.poly([[fx - 15, -94], [fx + 15, -96], [fx + 13, -66], [fx + 11, -40], [fx - 11, -40], [fx - 13, -66]],
               fill, smooth=True)
        r.draw("front").poly(seg((ffx * 0.8, -78), (ffx, -42), 18, 17, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -42)).poly(seg((fx, -44), (fx, -10), 21, 20, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((ffx, -42), (ffx, -10), 17, 17, ext=3), "$fur", smooth=True).draw()
        pad = [[fx - 12, 0], [fx - 12, -12], [fx + 12, -12], [fx + 14, 0]]
        part(r, f"hand_{s}", (fx, -10)).poly(pad, fill, smooth=True)
        for nx in (fx + 9, fx + 3, fx - 3):
            r.ellipse(nx, -3, 2.5, 2.2, "$nail", **NONE)
        fpad = [[ffx - 10, 0], [ffx - 10, -12], [ffx + 10, -12], [ffx + 10, 0]]
        r.draw("front").poly(fpad, "$fur", smooth=True)
        for nx in (ffx - 5.5, ffx, ffx + 5.5):
            r.ellipse(nx, -3, 2.4, 2.2, "$nail", **NONE)
        r.draw()
        bk = 6 if far else 0
        thigh = [[hx + 20, -104], [hx + 14, -68], [hx + 11, -40], [hx - 11, -40], [hx - 16, -66],
                 [hx - 26 + bk, -88], [hx - 26 + bk, -102]]
        part(r, f"leg_upper_{s}", (hx, -90)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -50), (hfx, -40), 15, 14, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx, -42)).poly(seg((hx, -44), (hx + 1, -10), 21, 20, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((hfx, -40), (hfx, -10), 14, 14, ext=3), "$fur.shade", smooth=True).draw()
        hpad = [[hx - 11, 0], [hx - 11, -12], [hx + 13, -12], [hx + 15, 0]]
        part(r, f"foot_{s}", (hx + 1, -10)).poly(hpad, fill, smooth=True)
        for nx in (hx + 10, hx + 4, hx - 2):
            r.ellipse(nx, -3, 2.5, 2.2, "$nail", **NONE)
        r.draw("front").poly([[hfx - 8, 0], [hfx - 8, -11], [hfx + 8, -11], [hfx + 8, 0]], "$fur.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    front_view(r)
    return states(r, (8, 12), 6)


COLOURS = {
    "rounded": {"fur": "#a8a29c", "horn": "#e6dac2", "nail": "#fff3dc", "tuft": "#4a4f5a", "eye": "#2b2118",
                "line": "#37332f"},
    "simple": {"fur": "#a39d96", "horn": "#e3d6bc", "nail": "#fff3dc", "tuft": "#4a4f5a", "eye": "#2b2118",
               "line": "#4f4a45"},
    "professional": {"fur": "#9b968f", "horn": "#d6cbb2", "inner": "#c4b6ad", "nail": "#e8dcc0", "tuft": "#4a4f5a",
                     "eye": "#262b33", "line": "#3e3b38"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 175, "w": 300, "d": 120}, "simple": {"h": 175, "w": 300, "d": 120},
        "professional": {"h": 175, "w": 345, "d": 120}}


def _build_body(style: str) -> Rig:
    """One style of the rhinoceros: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Rhinoceros", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} grey rhinoceros with two horns on its snout, small upright "
                             "ears and short thick legs, side view facing right; front view; walks, blinks, talks, "
                             "lowers its head to charge (state charge).")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "rhinoceros"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"rhinoceros-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
