#!/usr/bin/env python3
"""The giant panda in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/panda.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/panda.py --style simple --save  # check, and save when the self-check is clear

Panda (quadruped template, heavy plan, the same bone structure as the bear): white head, body and rump; black
round ears, black eye patches (the eye drawn as a light ring + dark pupil so it reads on the patch), black legs
and a black band over the shoulders (a stroke-none marking on the chest, joined to the black forelegs), a short
white muzzle with a black nose, a short white tail. Front view: the round head over a black chest, forelegs apart,
hind legs peeking out beside. No states: the built-in heavy gaits and faces carry it.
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

from outis_anim import Rig, chord_split, clip, even  # noqa: E402

META = dict(id="panda", name="panda", emoji="1F43C", group="animals_nature", subgroup="animal-mammal",
            tags=["panda", "giant panda", "bear", "animal", "mammal", "bamboo", "china", "wild"], kind="creature",
            template="quadruped", plan="heavy", drawn="side", main="fur", tier=1)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 10),
    "ear_l": ("head", 3), "ear_r": ("head", 5), "tail_1": ("hips", -1),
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


def ell(cx, cy, rx, ry, n=36, rot=0.0, a0=-90.0):
    """Ellipse outline points (n corners, first at angle a0; rot degrees clockwise)."""
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    out = []
    for i in range(n):
        a = math.radians(a0 + 360.0 * i / n)
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append([round(cx + x * c - y * s, 2), round(cy + x * s + y * c, 2)])
    return out


def shrink(pts, k):
    """Points pulled towards their centroid by factor k (a marking kept inside its body shape)."""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return [[cx + (x - cx) * k, cy + (y - cy) * k] for x, y in pts]


def seg(a, b, w0, w1, ext=2.0):
    import cow
    return cow.seg(a, b, w0, w1, ext)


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

def r_eye(r, x, y):
    """Rounded dot eye on the black patch: a pale ring round the dark dot, one white catchlight."""
    r.ellipse(x, y, 5.6, 6.6, "$ring", **NONE).ellipse(x + 0.9, y + 0.4, 4.0, 5.0, "$eye", **NONE)
    r.circle(x + 2.2, y - 1.8, 2.3, "$ring", **NONE)


def r_blink(r, x, y):
    r.line([[x - 5.6, y - 0.5], [x, y + 3.6], [x + 5.6, y - 0.5]], "$ring", 2.8)


def draw_rounded(r):
    part(r, "hips", (-24, -64)).ellipse(-26, -66, 38, 32, "$fur")
    r.draw("front").ellipse(0, -68, 24, 25, "$fur").draw()
    part(r, "chest", (14, -66)).ellipse(14, -68, 34, 33, "$fur")
    r.poly(clip(ell(14, -68, 33, 32, 48), [[-6, -112], [20, -112], [34, -20], [6, -20]]), "$patch", **NONE)
    r.draw("front").ellipse(0, -54, 23, 22, "$patch").draw()
    part(r, "neck", (40, -86)).ellipse(42, -88, 12, 14, "$fur")
    r.draw("front").draw()
    part(r, "head", (48, -94)).ellipse(58, -104, 30, 29, "$fur")
    r.ellipse(83, -93, 15, 11.5, "$fur")
    r.ellipse(70, -104, 12.5, 9.5, "$patch", rotate=35, **NONE)
    r.ellipse(92.5, -98, 5, 4, "$nose", **NONE)
    r.line([[83, -86], [88.5, -84.5], [94, -87]], "$line", 2.6)
    r.draw("front").ellipse(0, -104, 36, 29, "$fur")
    r.ellipse(0, -88, 14, 10, "$muzzle", **NONE)
    for x, a in ((-12, 28), (12, -28)):
        r.ellipse(x, -103, 9.5, 12, "$patch", rotate=a, **NONE)
    r.ellipse(0, -93, 6, 4.5, "$nose", **NONE)
    r.line([[-6, -84.5], [0, -82.5], [6, -84.5]], "$line", 2.6)
    r.draw()
    eyes(r, 71, -105, (-12, 12), -105, r_eye, r_blink)
    part(r, "ear_l", (36, -122)).ellipse(36, -128, 10.5, 10, "$far")
    r.draw("front").ellipse(-28, -126, 11.5, 10.5, "$patch").draw()
    part(r, "ear_r", (44, -122)).ellipse(46, -128, 11.5, 10.5, "$patch")
    r.draw("front").ellipse(28, -126, 11.5, 10.5, "$patch").draw()
    part(r, "tail_1", (-58, -78)).capsule([-58, -78], [-68, -72], 7, 5.5, "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$far" if far else "$patch"
        fx, hx = 26 + dx, -38 + dx
        ffx = 20 if far else -20
        hfx = 23 if far else -23
        part(r, f"arm_upper_{s}", (fx, -60)).capsule([fx, -60], [fx, -37], 13, 12, fill)
        r.draw("front").capsule([ffx, -50], [ffx, -35], 8.5, 8.5, "$patch").draw()
        part(r, f"arm_lower_{s}", (fx, -37)).capsule([fx, -37], [fx, -11], 12, 11.5, fill)
        r.draw("front").capsule([ffx, -35], [ffx, -11], 8.5, 8.5, "$patch").draw()
        part(r, f"hand_{s}", (fx, -9)).ellipse(fx + 2, -6.5, 13.5, 6.5, fill)
        r.draw("front").ellipse(ffx, -6.5, 10, 6.5, "$patch").draw()
        part(r, f"leg_upper_{s}", (hx, -62)).capsule([hx, -62], [hx, -37], 14, 12.5, fill)
        r.draw("front").capsule([hfx, -46], [hfx, -33], 6.5, 6.5, "$far").draw()
        part(r, f"leg_lower_{s}", (hx, -37)).capsule([hx, -37], [hx, -11], 12.5, 11.5, fill)
        r.draw("front").capsule([hfx, -33], [hfx, -11], 6.5, 6.5, "$far").draw()
        part(r, f"foot_{s}", (hx, -9)).ellipse(hx + 2, -6.5, 13.5, 6.5, fill)
        r.draw("front").ellipse(hfx, -6, 7.5, 6, "$far").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block feet, one chord shade ───

def s_eye(r, x, y):
    """Simple plain dot eye on the black patch: a pale ring round the dot, no catchlight."""
    r.ellipse(x, y, 5.4, 6.4, "$ring", **NONE).ellipse(x + 0.8, y + 0.4, 3.8, 4.8, "$eye", **NONE)


def s_blink(r, x, y):
    r.line([[x - 5.4, y], [x, y + 3], [x + 5.4, y]], "$ring", 2.6)


def draw_simple(r):
    def chorded(pts, a, b, fill="$fur"):
        lit, dark = chord_split(pts, a, b, least=6)
        r.poly(pts, fill)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)
    hips = [[10, -100], [-12, -105], [-34, -104], [-52, -96], [-63, -80], [-65, -62], [-58, -45], [-40, -35],
            [10, -34]]
    chest = [[-14, -100], [12, -103], [32, -97], [45, -83], [48, -63], [42, -45], [27, -35], [-14, -34]]
    part(r, "hips", (-24, -64))
    chorded(hips, (-72, -38), (20, -50))
    barrel = [[-22, -92], [22, -92], [27, -80], [28, -62], [24, -46], [-24, -46], [-28, -62], [-27, -80]]
    r.draw("front")
    chorded(barrel, (-50, -40), (50, -60))
    r.draw()
    part(r, "chest", (14, -66))
    chorded(chest, (-20, -36), (60, -56))
    r.poly(clip(shrink(chest, 0.985), [[-6, -112], [20, -112], [32, -20], [6, -20]]), "$patch", **NONE)
    fchest = [[-19, -80], [19, -80], [24, -68], [24, -46], [18, -34], [-18, -34], [-24, -46], [-24, -68]]
    r.draw("front").poly(fchest, "$patch").draw()
    part(r, "neck", (40, -86)).poly([[30, -100], [48, -104], [56, -86], [46, -72], [32, -76]], "$fur")
    r.draw("front").draw()
    head = ell(58, -104, 30, 29, 10, a0=-108)
    part(r, "head", (48, -94))
    chorded(head, (40, -70), (96, -96))
    r.poly([[76, -103], [91, -102], [100, -97], [100, -88], [92, -83], [77, -85]], "$fur")
    r.poly(ell(70, -104, 12.5, 9.5, 6, rot=35), "$patch", **NONE)
    r.poly([[91, -102], [99, -100], [100, -94], [93, -94]], "$nose", **NONE)
    r.line([[83, -86.5], [89, -85], [95, -87.5]], "$line", 2.4)
    fhead = ell(0, -104, 36, 29, 10, a0=-90)
    r.draw("front")
    chorded(fhead, (-24, -74), (36, -98))
    r.poly([[-13, -95], [13, -95], [15, -87], [9, -80], [-9, -80], [-15, -87]], "$muzzle", **NONE)
    for x, a in ((-12, 28), (12, -28)):
        r.poly(ell(x, -103, 9.5, 12, 6, rot=a), "$patch", **NONE)
    r.poly([[-6, -96], [6, -96], [4, -90], [-4, -90]], "$nose", **NONE)
    r.line([[-6, -85], [0, -83], [6, -85]], "$line", 2.4)
    r.draw()
    eyes(r, 71, -105, (-12, 12), -105, s_eye, s_blink)
    part(r, "ear_l", (36, -122)).poly(ell(36, -128, 10.5, 10, 7), "$far")
    r.draw("front").poly(ell(-28, -126, 11.5, 10.5, 7), "$patch").draw()
    part(r, "ear_r", (44, -122)).poly(ell(46, -128, 11.5, 10.5, 7), "$patch")
    r.draw("front").poly(ell(28, -126, 11.5, 10.5, 7), "$patch").draw()
    part(r, "tail_1", (-58, -80)).poly(seg((-58, -80), (-70, -72), 12, 9, ext=3), "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$far" if far else "$patch"
        fx, hx = 26 + dx, -38 + dx
        ffx = 17 if far else -17
        hfx = 22 if far else -22
        part(r, f"arm_upper_{s}", (fx, -60)).poly(seg((fx, -62), (fx, -36), 25, 22, ext=5), fill)
        r.draw("front").poly(seg((ffx, -52), (ffx, -36), 16, 16, ext=2), "$patch").draw()
        part(r, f"arm_lower_{s}", (fx, -36)).poly(seg((fx, -36), (fx, -11), 22, 20, ext=3), fill)
        r.draw("front").poly(seg((ffx, -36), (ffx, -11), 16, 15, ext=3), "$patch").draw()
        part(r, f"hand_{s}", (fx, -11)).poly([[fx - 11, 0], [fx - 10, -13], [fx + 11, -13], [fx + 14, 0]], fill)
        r.draw("front").poly([[ffx - 9, 0], [ffx - 8, -13], [ffx + 8, -13], [ffx + 9, 0]], "$patch").draw()
        part(r, f"leg_upper_{s}", (hx, -62)).poly(seg((hx, -64), (hx, -36), 28, 23, ext=5), fill)
        r.draw("front").poly(seg((hfx, -48), (hfx, -34), 12, 12, ext=2), "$far").draw()
        part(r, f"leg_lower_{s}", (hx, -36)).poly(seg((hx, -36), (hx, -11), 23, 20, ext=3), fill)
        r.draw("front").poly(seg((hfx, -34), (hfx, -11), 12, 12, ext=3), "$far").draw()
        part(r, f"foot_{s}", (hx, -11)).poly([[hx - 11, 0], [hx - 10, -13], [hx + 11, -13], [hx + 14, 0]], fill)
        r.draw("front").poly([[hfx - 7, 0], [hfx - 6, -12], [hfx + 6, -12], [hfx + 7, 0]],
                             "$far").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real panda contour, thin ink, colour edges, one shade + gloss ───

def p_eye(r, x, y):
    """Professional small oval eye on the patch: a thin pale rim, a dark oval, one catchlight."""
    r.ellipse(x, y, 3.4, 4.0, "$ring", **NONE).ellipse(x + 0.6, y + 0.2, 2.5, 3.1, "$eye", **NONE)
    r.circle(x + 1.2, y - 1.2, 1.35, "#ffffff", **NONE)


def p_blink(r, x, y):
    r.line([[x - 3.6, y], [x, y + 2.2], [x + 3.6, y]], "$ring", 1.8)


def draw_professional(r):
    hips = [[14, -98], [-14, -103], [-44, -102], [-68, -95], [-84, -82], [-91, -64], [-88, -47], [-76, -36],
            [-50, -31], [-14, -30], [14, -32], [18, -64]]
    chest = [[-14, -101], [10, -105], [32, -101], [47, -90], [55, -74], [56, -56], [49, -41], [30, -32],
             [-14, -30], [-18, -66]]
    part(r, "hips", (-40, -64)).poly(hips, "$fur", smooth=True)
    r.poly([[-76, -36], [-50, -31], [-14, -30], [14, -32], [14, -39], [-14, -38], [-50, -39], [-72, -44]],
           "$fur.shade", smooth=True, **NONE)
    r.draw("front")
    barrel = [[-16, -94], [16, -94], [20, -80], [21, -62], [18, -46], [-18, -46], [-21, -62], [-20, -80]]
    r.poly(barrel, "$fur", smooth=True).draw()
    part(r, "chest", (20, -66)).poly(chest, "$fur", smooth=True)
    band = clip(shrink(even(chest, 3), 0.985), [[8, -114], [34, -114], [60, -20], [24, -20]])
    r.poly(band, "$patch", smooth=True, **NONE)
    r.poly([[12, -98], [22, -101], [26, -99], [16, -96]], "$patch.light", smooth=True, **NONE)
    r.draw("front")
    fchest = sym([[0, -84], [15, -82], [21, -68], [21, -50], [18, -38], [12, -33], [0, -33]])
    r.poly(fchest, "$patch", smooth=True)
    r.poly([[-16, -79], [-6, -81], [-8, -78], [-18, -76]], "$patch.light", smooth=True, **NONE)
    r.draw()
    part(r, "neck", (48, -88)).poly([[38, -102], [56, -102], [66, -84], [60, -70], [44, -72]], "$fur",
                                    smooth=True)
    r.draw("front").draw()
    head = [[52, -102], [56, -113], [66, -119], [80, -119], [90, -112], [96, -102], [105, -97], [110, -90],
            [107, -82], [96, -77], [82, -74], [66, -75], [54, -82]]
    part(r, "head", (54, -90)).poly(head, "$fur", smooth=True)
    r.poly([[66, -76], [82, -74.5], [96, -77.5], [90, -80], [78, -79], [68, -80]], "$fur.shade", smooth=True,
           **NONE)
    r.ellipse(82, -98, 9.5, 6.8, "$patch", rotate=28, **NONE)
    r.ellipse(105, -91, 4.6, 3.4, "$nose", **NONE)
    r.line([[94, -81], [99, -80], [104, -83]], "$line", 1.6)
    r.draw("front")
    fhead = sym([[0, -119], [17, -117], [30, -108], [33, -95], [29, -83], [17, -75], [0, -72]])
    r.poly(fhead, "$fur", smooth=True)
    r.ellipse(0, -83, 11, 7.5, "$muzzle", **NONE)
    for x, a in ((-10, 24), (10, -24)):
        r.ellipse(x, -98, 6.5, 8.5, "$patch", rotate=a, **NONE)
    r.ellipse(0, -87, 4.6, 3.4, "$nose", **NONE)
    r.line([[-4.5, -79.5], [0, -78.2], [4.5, -79.5]], "$line", 1.6)
    r.draw()
    eyes(r, 84, -99, (-10, 10), -99, p_eye, p_blink)
    part(r, "ear_l", (58, -112)).ellipse(58, -117, 8.5, 8, "$far")
    r.draw("front").ellipse(-26, -113, 8.5, 8, "$patch").draw()
    part(r, "ear_r", (66, -114)).ellipse(67, -119, 9, 8.5, "$patch")
    r.poly([[61, -122], [65, -125], [68, -124.5], [63, -121]], "$patch.light", smooth=True, **NONE)
    r.draw("front").ellipse(26, -113, 8.5, 8, "$patch").draw()
    part(r, "tail_1", (-86, -70)).poly([[-86, -76], [-96, -72], [-98, -64], [-90, -62], [-84, -66]], "$fur",
                                       smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$far" if far else "$patch"
        fx, hx = 30 + dx, -56 + dx * 0.8
        ffx = 17 if far else -17
        hfx = 19 if far else -19
        part(r, f"arm_upper_{s}", (fx, -66))
        r.poly([[fx - 11, -70], [fx + 14, -74], [fx + 13, -54], [fx + 10, -34], [fx - 10, -34], [fx - 12, -54]],
               fill, smooth=True)
        r.draw("front").poly(seg((ffx, -56), (ffx, -34), 14, 13, ext=2), "$patch", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -36)).poly(seg((fx, -38), (fx + 1, -9), 19, 17, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((ffx, -34), (ffx, -9), 13, 12, ext=3), "$patch", smooth=True).draw()
        paw = [[fx - 9, 0], [fx - 10, -9], [fx + 6, -11], [fx + 14, -6], [fx + 15, 0]]
        part(r, f"hand_{s}", (fx + 1, -9)).poly(paw, fill, smooth=True)
        r.draw("front").poly([[ffx - 8, 0], [ffx - 8, -10], [ffx + 8, -10], [ffx + 8, 0]], "$patch",
                             smooth=True).draw()
        bk = 6 if far else 0
        thigh = [[hx + 20, -84], [hx + 14, -56], [hx + 10, -34], [hx - 10, -34], [hx - 16, -54],
                 [hx - 24 + bk, -70], [hx - 22 + bk, -86]]
        part(r, f"leg_upper_{s}", (hx, -68)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -50), (hfx, -32), 10, 10, ext=2), "$far", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx, -36)).poly(seg((hx, -38), (hx + 1, -9), 19, 17, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((hfx, -32), (hfx, -9), 10, 10, ext=3), "$far", smooth=True).draw()
        hpaw = [[hx - 10, 0], [hx - 10, -9], [hx + 6, -11], [hx + 14, -6], [hx + 15, 0]]
        part(r, f"foot_{s}", (hx + 1, -9)).poly(hpaw, fill, smooth=True)
        r.draw("front").poly([[hfx - 6, 0], [hfx - 6, -9], [hfx + 6, -9], [hfx + 6, 0]], "$far",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#fbf9f4", "patch": "#62676f", "far": "#555a63", "muzzle": "#fff3dc", "nose": "#2f333a", "ring": "#f2efe8",
                "eye": "#2b2118", "line": "#262a31"},
    "simple": {"fur": "#f8f6f1", "patch": "#62676f", "far": "#555a63", "muzzle": "#fff3dc", "nose": "#2f333a", "ring": "#f2efe8",
               "eye": "#2b2118", "line": "#3a3f47"},
    "professional": {"fur": "#f3f1eb", "patch": "#5f636b", "far": "#555a63", "muzzle": "#f8efdc", "nose": "#2c3036",
                     "ring": "#e6e2da", "eye": "#262b33", "line": "#2e3238"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 85, "w": 118, "d": 62}, "simple": {"h": 85, "w": 116, "d": 62},
        "professional": {"h": 85, "w": 146, "d": 48}}


def _build_body(style: str) -> Rig:
    """One style of the panda: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Panda", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} giant panda: white with black ears, eye patches, legs and "
                             "shoulder band, side view facing right; front view; walks (heavy gait), blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "panda"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"panda-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
