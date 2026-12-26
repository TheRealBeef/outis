#!/usr/bin/env python3
"""The bear in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/bear.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/bear.py --style simple --save  # check, and save when the self-check is clear

Brown bear (quadruped template, heavy plan: the elephant's skeleton without the trunk pieces, so heavy-plan
motions retarget; polar_bear / panda reuse it): a big shoulder hump on the chest, a round head carried low, small
round ears, the snout its own part (nose: tan muzzle, dark nose tip), a stub tail, thick straight legs on broad
paws with pale claws. Front view: the head over a barrel chest, snout foreshortened, forelegs apart, hind paws
peeking out. No states (a bear has nothing that opens; faces from _faces.add).
Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="bear", name="bear", emoji="1F43B", group="animals_nature", subgroup="animal-mammal",
            tags=["bear", "brown bear", "animal", "mammal", "wild", "forest", "grizzly"], kind="creature",
            template="quadruped", plan="heavy", drawn="side", main="fur", tier=1)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 10),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "nose": ("head", 7),
    "tail_1": ("hips", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "ear_l": 1, "ear_r": 1, "neck": 1}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, z=z, std=pid)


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
    import cow
    return cow.seg(a, b, w0, w1, ext)


def facets(cx, cy, rx, ry, n, a0=0.0):
    """A faceted round (simple's ears / heads): n straight-sided corners on an ellipse."""
    import math
    return [[round(cx + rx * math.cos(a0 + 2 * math.pi * i / n), 2), round(cy + ry * math.sin(a0 + 2 * math.pi * i / n), 2)]
            for i in range(n)]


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
    part(r, "hips", (-26, -80)).ellipse(-30, -80, 38, 33, "$fur")
    r.draw("front").ellipse(0, -66, 35, 21, "$fur").draw()
    part(r, "chest", (14, -84)).ellipse(12, -86, 38, 38, "$fur")
    r.draw("front").ellipse(0, -72, 28, 28, "$fur").draw()
    part(r, "neck", (44, -98)).ellipse(46, -98, 14, 18, "$fur")
    r.draw("front").draw()
    part(r, "head", (56, -104)).ellipse(64, -108, 27, 26, "$fur")
    r.line([[84, -86], [89, -84.5], [94, -86]], "$line", 2.6)
    r.draw("front").ellipse(0, -104, 28, 26, "$fur")
    r.line([[-6, -84], [0, -82.5], [6, -84]], "$line", 2.6)
    r.draw()
    eyes(r, 73, -115, (-11, 11), -110, lambda r_, x, y: RD.eye(r_, x, y, 3.8, 4.8),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))
    part(r, "ear_l", (46, -128)).circle(46, -131, 10, "$fur.shade")
    r.draw("front").circle(-20, -125, 11, "$fur").circle(-20, -125, 6, "$belly", **NONE).draw()
    part(r, "ear_r", (54, -126)).circle(55, -129, 11, "$fur").circle(55, -129, 6, "$belly", **NONE)
    r.draw("front").circle(20, -125, 11, "$fur").circle(20, -125, 6, "$belly", **NONE).draw()
    part(r, "nose", (80, -100)).ellipse(87, -97, 15, 11.5, "$fur")
    r.ellipse(88, -96.5, 12, 8.5, "$belly", **NONE).ellipse(96, -101, 5.5, 4.2, "$nose", **NONE)
    r.draw("front").ellipse(0, -91, 14, 10.5, "$fur").ellipse(0, -90.5, 11.5, 8.5, "$belly", **NONE)
    r.ellipse(0, -96, 6, 4.2, "$nose", **NONE).draw()
    part(r, "tail_1", (-64, -96)).ellipse(-68, -97, 8, 7, "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 30 + dx, -40 + dx
        ffx = 20 if far else -20
        hfx = 37 if far else -37
        part(r, f"arm_upper_{s}", (fx, -62)).capsule([fx, -68], [fx, -36], 13, 12.5, fill)
        r.draw("front").capsule([ffx, -60], [ffx, -36], 9.5, 9.5, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -36)).capsule([fx, -36], [fx, -12], 12.5, 12, fill)
        r.draw("front").capsule([ffx, -36], [ffx, -12], 9.5, 9.5, "$fur").draw()
        part(r, f"hand_{s}", (fx, -9)).ellipse(fx + 3, -6.5, 15, 6.5, fill)
        r.draw("front").ellipse(ffx, -6.5, 11.5, 6.5, "$fur").draw()
        part(r, f"leg_upper_{s}", (hx, -66)).capsule([hx, -72], [hx, -36], 14, 12.5, fill)
        r.draw("front").capsule([hfx - 2, -54], [hfx, -36], 8.5, 8, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -36)).capsule([hx, -36], [hx, -12], 12.5, 12, fill)
        r.draw("front").capsule([hfx, -36], [hfx, -12], 8, 8, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -9)).ellipse(hx + 3, -6.5, 15, 6.5, fill)
        r.draw("front").ellipse(hfx, -6, 10, 6, "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block feet, one chord shade ───

def draw_simple(r):
    import dog as D

    def chorded(pts, a, b, fill="$fur"):
        lit, dark = chord_split(pts, a, b, least=6)
        r.poly(pts, fill)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)
    hips = [[14, -118], [-16, -121], [-42, -117], [-60, -106], [-68, -90], [-67, -70], [-57, -56], [-36, -48],
            [-10, -46], [14, -48]]
    chest = [[-16, -120], [6, -130], [28, -129], [44, -118], [52, -100], [51, -78], [42, -60], [24, -49], [-10, -46]]
    part(r, "hips", (-26, -80))
    chorded(hips, (-80, -54), (20, -62))
    barrel = [[-26, -86], [26, -86], [34, -78], [36, -62], [32, -48], [-32, -48], [-36, -62], [-34, -78]]
    r.draw("front")
    chorded(barrel, (-50, -50), (50, -66))
    r.draw()
    part(r, "chest", (14, -84))
    chorded(chest, (-30, -50), (70, -78))
    fchest = [[-22, -100], [22, -100], [28, -90], [28, -64], [22, -48], [-22, -48], [-28, -64], [-28, -90]]
    r.draw("front")
    chorded(fchest, (-50, -46), (50, -72))
    r.draw()
    part(r, "neck", (44, -98)).poly([[36, -120], [52, -122], [60, -100], [54, -82], [40, -86]], "$fur")
    r.draw("front").draw()
    head = [[46, -124], [57, -134], [71, -136], [84, -129], [92, -115], [92, -99], [85, -87], [71, -82], [55, -85],
            [45, -98], [42, -112]]
    part(r, "head", (56, -104))
    chorded(head, (50, -78), (100, -108))
    r.line([[84, -85], [89, -83.5], [94, -85]], "$line", 2.4)
    fhead = sym([[0, -132], [15, -131], [25, -122], [28, -106], [24, -91], [14, -80], [0, -78]])
    r.draw("front")
    chorded(fhead, (-30, -76), (40, -98))
    r.line([[-6, -82], [0, -80.5], [6, -82]], "$line", 2.4)
    r.draw()
    eyes(r, 74, -115, (-11, 11), -110, lambda r_, x, y: D._eye_plain(r_, x, y, 50),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 50))
    part(r, "ear_l", (46, -128)).poly(facets(46, -132, 10, 10, 6, 0.5), "$fur.shade")
    r.draw("front").poly(facets(-21, -126, 11, 11, 6, 0.5), "$fur")
    r.poly(facets(-21, -126, 6, 6, 6, 0.5), "$belly", **NONE).draw()
    part(r, "ear_r", (54, -126)).poly(facets(55, -130, 11, 11, 6, 0.5), "$fur")
    r.poly(facets(55, -130, 6, 6, 6, 0.5), "$belly", **NONE)
    r.draw("front").poly(facets(21, -126, 11, 11, 6, 0.5), "$fur")
    r.poly(facets(21, -126, 6, 6, 6, 0.5), "$belly", **NONE).draw()
    snout = [[80, -108], [96, -110], [106, -104], [107, -94], [100, -87], [82, -86]]
    part(r, "nose", (80, -100)).poly(snout, "$fur")
    r.poly([[86, -105], [96, -106.5], [103.5, -101], [104, -95], [99, -90], [86, -89]], "$belly", **NONE)
    r.poly([[98, -107.5], [104.5, -105], [105, -99.5], [99, -99]], "$nose", **NONE)
    fsnout = sym([[0, -101], [12, -100], [14, -92], [10, -84], [0, -83]])
    r.draw("front").poly(fsnout, "$fur")
    r.poly(sym([[0, -98.5], [9.5, -98], [11.5, -92], [8, -86], [0, -85.5]]), "$belly", **NONE)
    r.poly(sym([[0, -99], [5.5, -99], [5.5, -94], [0, -93]]), "$nose", **NONE).draw()
    part(r, "tail_1", (-64, -96)).poly([[-62, -103], [-73, -102], [-77, -93], [-67, -89]], "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 30 + dx, -40 + dx
        ffx = 20 if far else -20
        hfx = 37 if far else -37
        part(r, f"arm_upper_{s}", (fx, -62)).poly(seg((fx, -64), (fx, -36), 26, 23, ext=6), fill)
        r.draw("front").poly(seg((ffx, -60), (ffx, -36), 19, 18, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -36)).poly(seg((fx, -36), (fx, -11), 23, 21, ext=3), fill)
        r.draw("front").poly(seg((ffx, -36), (ffx, -11), 18, 17, ext=3), "$fur").draw()
        paw = [[fx - 12, 0], [fx - 11, -13], [fx + 12, -13], [fx + 16, -3], [fx + 16, 0]]
        part(r, f"hand_{s}", (fx, -11)).poly(paw, fill)
        r.poly([[fx + 8, -1], [fx + 8, -7.5], [fx + 14.5, -4.5], [fx + 14.5, -1]], "$claw", **NONE)
        r.draw("front").poly([[ffx - 11, 0], [ffx - 10, -13], [ffx + 10, -13], [ffx + 11, 0]], "$fur")
        for nx in (ffx - 7.5, ffx + 1.5):
            r.poly([[nx, -1], [nx, -7], [nx + 6, -7], [nx + 6, -1]], "$claw", **NONE)
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -66)).poly(seg((hx, -70), (hx, -36), 28, 23, ext=6), fill)
        r.draw("front").poly(seg((hfx, -56), (hfx, -36), 15, 14, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -36)).poly(seg((hx, -36), (hx, -11), 23, 21, ext=3), fill)
        r.draw("front").poly(seg((hfx, -36), (hfx, -11), 14, 14, ext=3), "$fur.shade").draw()
        hpaw = [[hx - 12, 0], [hx - 11, -13], [hx + 12, -13], [hx + 16, -3], [hx + 16, 0]]
        part(r, f"foot_{s}", (hx, -11)).poly(hpaw, fill)
        r.poly([[hx + 8, -1], [hx + 8, -7.5], [hx + 14.5, -4.5], [hx + 14.5, -1]], "$claw", **NONE)
        r.draw("front").poly([[hfx - 9, 0], [hfx - 8, -12], [hfx + 8, -12], [hfx + 9, 0]], "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real brown-bear contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[10, -118], [-20, -117], [-50, -114], [-76, -106], [-92, -92], [-98, -76], [-94, -60], [-80, -50],
            [-56, -46], [-24, -46], [10, -48], [14, -84]]
    chest = [[-24, -117], [0, -129], [22, -136], [40, -132], [56, -120], [64, -102], [62, -80], [52, -60],
             [30, -49], [-24, -46], [-28, -84]]
    part(r, "hips", (-40, -82)).poly(hips, "$fur", smooth=True)
    r.poly([[-80, -50], [-56, -46], [-24, -46], [10, -48], [10, -55], [-24, -54], [-56, -55], [-76, -58]],
           "$fur.shade", smooth=True, **NONE)
    r.draw("front")
    barrel = [[-26, -80], [26, -80], [35, -72], [38, -60], [34, -50], [-34, -50], [-38, -60], [-35, -72]]
    r.poly(barrel, "$fur", smooth=True).draw()
    part(r, "chest", (20, -88)).poly(chest, "$fur", smooth=True)
    r.poly([[-24, -46], [30, -49], [52, -60], [60, -76], [52, -70], [30, -57], [-24, -54]], "$fur.shade",
           smooth=True, **NONE)
    r.poly([[4, -127], [20, -133], [30, -132], [14, -127]], "$fur.light", smooth=True, **NONE)
    r.draw("front")
    fchest = sym([[0, -100], [20, -98], [25, -84], [25, -64], [22, -52], [15, -46], [0, -46]])
    r.poly(fchest, "$fur", smooth=True)
    r.draw()
    part(r, "neck", (56, -108)).poly([[44, -128], [64, -122], [78, -104], [74, -84], [52, -82]], "$fur",
                                     smooth=True)
    r.draw("front").draw()
    head = [[66, -118], [74, -128], [86, -131], [98, -127], [106, -118], [108, -104], [104, -92], [92, -85],
            [78, -85], [68, -94], [64, -106]]
    part(r, "head", (68, -104)).poly(head, "$fur", smooth=True)
    r.poly([[80, -128], [90, -130], [95, -127], [86, -126]], "$fur.light", smooth=True, **NONE)
    r.line([[106, -89], [112, -88], [118, -89.5]], "$line", 1.6)
    r.draw("front")
    fhead = sym([[0, -132], [14, -130], [24, -122], [27, -108], [23, -96], [14, -88], [0, -86]])
    r.poly(fhead, "$fur", smooth=True)
    r.poly([[-12, -127], [0, -130], [-4, -127], [-14, -124]], "$fur.light", smooth=True, **NONE)
    r.line([[-6, -87], [0, -85.5], [6, -87]], "$line", 1.6)
    r.draw()
    eyes(r, 97, -110, (-10, 10), -110, lambda r_, x, y: D._eye_oval(r_, x, y, 46),
         lambda r_, x, y: D._blink(2)(r_, x, y, 46))
    part(r, "ear_l", (74, -126)).ellipse(73, -131, 7.5, 8.5, "$fur.shade")
    r.draw("front").ellipse(-21, -127, 8.5, 8.5, "$fur").ellipse(-21, -126, 4.5, 4.8, "$muzzle", **NONE).draw()
    part(r, "ear_r", (80, -124)).ellipse(81, -129, 8, 9, "$fur").ellipse(81, -128, 4.2, 5.2, "$muzzle", **NONE)
    r.draw("front").ellipse(21, -127, 8.5, 8.5, "$fur").ellipse(21, -126, 4.5, 4.8, "$muzzle", **NONE).draw()
    snout = [[98, -116], [110, -112], [122, -108], [131, -104], [132, -97], [126, -91], [112, -88], [98, -88],
             [94, -100]]
    part(r, "nose", (100, -102)).poly(snout, "$fur", smooth=True)
    r.poly([[106, -110], [120, -107], [131, -103], [132, -97], [126, -91], [112, -88], [104, -90]], "$muzzle",
           smooth=True, **NONE)
    r.ellipse(126.5, -102, 4.4, 3.5, "$nose", **NONE)
    fsnout = sym([[0, -104], [10, -103], [13, -96], [10, -89], [0, -87]])
    r.draw("front").poly(fsnout, "$muzzle", smooth=True).ellipse(0, -99, 5.5, 3.8, "$nose", **NONE).draw()
    part(r, "tail_1", (-94, -96)).poly([[-92, -101], [-101, -100], [-105, -92], [-97, -88]], "$fur", smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 38 + dx, -64 + dx * 0.8
        ffx = 20 if far else -20
        hfx = 37 if far else -37
        part(r, f"arm_upper_{s}", (fx, -84))
        r.poly([[fx - 15, -94], [fx + 15, -96], [fx + 12, -66], [fx + 10, -42], [fx - 10, -42], [fx - 13, -66]],
               fill, smooth=True)
        r.draw("front").poly(seg((ffx, -80), (ffx, -42), 15, 14.5, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -42)).poly(seg((fx, -44), (fx + 1, -10), 20, 18, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((ffx, -42), (ffx, -10), 14.5, 14, ext=3), "$fur", smooth=True).draw()
        pad = [[fx - 10, 0], [fx - 10, -12], [fx + 10, -12], [fx + 18, -4], [fx + 18, 0]]
        part(r, f"hand_{s}", (fx, -10)).poly(pad, fill, smooth=True)
        for cx in (fx + 10, fx + 15):
            r.poly([[cx - 2, -4], [cx + 3, -2], [cx - 2, -1]], "$claw", **NONE)
        r.draw("front").poly([[ffx - 8.5, 0], [ffx - 8.5, -12], [ffx + 8.5, -12], [ffx + 8.5, 0]], "$fur", smooth=True)
        for nx in (ffx - 5, ffx, ffx + 5):
            r.ellipse(nx, -2.6, 2, 2.2, "$claw", **NONE)
        r.draw()
        bk = 6 if far else 0
        thigh = [[hx + 22, -104], [hx + 14, -66], [hx + 10, -42], [hx - 10, -42], [hx - 16, -64],
                 [hx - 26 + bk, -86], [hx - 24 + bk, -102]]
        part(r, f"leg_upper_{s}", (hx, -86)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -58), (hfx, -42), 13, 12, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx, -42)).poly(seg((hx, -44), (hx + 1, -10), 20, 18, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((hfx, -42), (hfx, -10), 12, 12, ext=3), "$fur.shade", smooth=True).draw()
        hpad = [[hx - 10, 0], [hx - 10, -12], [hx + 12, -12], [hx + 20, -4], [hx + 20, 0]]
        part(r, f"foot_{s}", (hx + 1, -10)).poly(hpad, fill, smooth=True)
        for cx in (hx + 12, hx + 17):
            r.poly([[cx - 2, -4], [cx + 3, -2], [cx - 2, -1]], "$claw", **NONE)
        r.draw("front").poly([[hfx - 7, 0], [hfx - 7, -11], [hfx + 7, -11], [hfx + 7, 0]], "$fur.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#c98a4b", "belly": "#fff3dc", "nose": "#4a2f22", "eye": "#2b2118", "line": "#5a3414"},
    "simple": {"fur": "#c98a4b", "belly": "#f6dcb4", "nose": "#4a2f22", "claw": "#f6dcb4", "eye": "#2b2118",
               "line": "#7d5226"},
    "professional": {"fur": "#975f3c", "muzzle": "#cf9f6e", "nose": "#2e1f18", "claw": "#e8dcc0", "eye": "#262b33",
                     "line": "#4a2e1c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 120, "w": 152, "d": 84}, "simple": {"h": 120, "w": 160, "d": 86},
        "professional": {"h": 120, "w": 205, "d": 88}}


def _build_body(style: str) -> Rig:
    """One style of the bear: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Bear", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} brown bear with a shoulder hump, round ears and a tan muzzle, "
                             "side view facing right; front view; walks heavily, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "bear"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bear-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
