#!/usr/bin/env python3
"""The polar bear in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/polar_bear.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/polar_bear.py --style simple --save  # check, and save when the self-check is clear

Polar bear (quadruped template, heavy plan: the bear / panda skeleton, so heavy-plan motions retarget): creamy
white all over, the rump higher than the shoulders, a long neck carrying a long narrow head with a Roman-nosed
snout, small round ears, a black nose and eyes, a short stub tail, thick straight legs on big flat paws. The nose
part is a drawing-less pivot at the snout tip (sniff / look clips; the nose is drawn in the head outline).
Front view: the head low over a broad chest, forelegs apart, hind paws peeking out behind.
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

META = dict(id="polar_bear", name="polar bear", emoji="1F43B 200D 2744 FE0F", group="animals_nature",
            subgroup="animal-mammal", tags=["polar bear", "bear", "animal", "mammal", "arctic", "ice", "wild"],
            kind="creature", template="quadruped", plan="heavy", drawn="side", main="fur", tier=1,
            aliases=["ice bear", "white bear"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 10),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "nose": ("head", 9),
    "tail_1": ("hips", -1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "ear_l": 5, "ear_r": 5, "neck": 1}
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


def nose_pivot(r, side, front):
    """nose: a drawing-less pivot at the snout tip (the nose is drawn in the head's outline)."""
    part(r, "nose", side)
    r.draw("front").draw()


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-24, -66)).ellipse(-26, -68, 38, 32, "$fur")
    r.draw("front").ellipse(0, -70, 30, 22, "$fur").draw()
    part(r, "chest", (14, -64)).ellipse(14, -64, 32, 29, "$fur")
    r.draw("front").ellipse(0, -56, 27, 19, "$fur").draw()
    part(r, "neck", (40, -78)).ellipse(40, -78, 16, 18, "$fur", rotate=-30)
    r.draw("front").draw()
    part(r, "head", (52, -84)).circle(58, -88, 21, "$fur")
    r.ellipse(80, -82, 16, 11, "$fur", rotate=8)
    r.ellipse(88.5, -85, 5, 4.2, "$nose", **NONE)
    r.line([[78, -73.5], [84, -72], [89, -74]], "$line", 2.6)
    r.draw("front").circle(0, -90, 22, "$fur")
    r.ellipse(0, -79, 13, 10, "$fur")
    r.ellipse(0, -83, 6, 4.4, "$nose", **NONE)
    r.line([[-6, -73.5], [0, -72], [6, -73.5]], "$line", 2.6)
    r.draw()
    nose_pivot(r, (91, -85), (0, -83))
    eyes(r, 67, -95, (-9, 9), -95, lambda r_, x, y: RD.eye(r_, x, y, 3.4, 4.4),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.4))
    part(r, "ear_l", (46, -104)).circle(44, -106, 7, "$fur.shade")
    r.draw("front").circle(-17, -106, 7.5, "$fur").circle(-17, -105.5, 3.6, "$inner", **NONE).draw()
    part(r, "ear_r", (50, -104)).circle(50, -105, 7.5, "$fur").circle(50, -104.5, 3.6, "$inner", **NONE)
    r.draw("front").circle(17, -106, 7.5, "$fur").circle(17, -105.5, 3.6, "$inner", **NONE).draw()
    part(r, "tail_1", (-60, -80)).capsule([-60, -80], [-67, -73], 6, 4.6, "$fur.shade")
    r.draw("front").draw()
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 26 + dx, -40 + dx
        ffx = 13.5 if far else -13.5
        hfx = 17 if far else -17
        part(r, f"arm_upper_{s}", (fx, -54)).capsule([fx, -54], [fx, -30], 12, 11, fill)
        r.draw("front").capsule([ffx * 1.65, -46], [ffx * 1.65, -28], 9, 9, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -30)).capsule([fx, -30], [fx, -9], 11, 10.5, fill)
        r.draw("front").capsule([ffx * 1.65, -28], [ffx * 1.65, -9], 9, 8.5, "$fur").draw()
        part(r, f"hand_{s}", (fx, -8)).ellipse(fx + 4, -6, 14, 6, fill)
        r.draw("front").ellipse(ffx * 1.65, -6, 11, 6, "$fur").draw()
        part(r, f"leg_upper_{s}", (hx, -58)).ellipse(hx - 2, -50, 16, 20, fill, rotate=-10)
        r.draw("front").capsule([hfx * 1.3, -44], [hfx * 1.3, -28], 8, 8, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -30)).capsule([hx, -30], [hx, -9], 11, 10.5, fill)
        r.draw("front").capsule([hfx * 1.3, -28], [hfx * 1.3, -9], 8, 8, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -8)).ellipse(hx + 4, -6, 14, 6, fill)
        r.draw("front").ellipse(hfx * 1.3, -5.5, 9, 5.5, "$fur.shade").draw()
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
    hips = [[12, -100], [-18, -104], [-42, -102], [-58, -94], [-66, -78], [-64, -60], [-52, -46], [-30, -40],
            [12, -40]]
    chest = [[-20, -102], [10, -101], [28, -96], [40, -82], [44, -64], [38, -48], [22, -40], [-20, -40]]
    part(r, "hips", (-26, -70))
    chorded(hips, (-80, -48), (20, -52))
    barrel = [[-26, -94], [26, -94], [36, -84], [38, -68], [30, -52], [-30, -52], [-38, -68], [-36, -84]]
    r.draw("front")
    chorded(barrel, (-50, -50), (50, -72))
    r.draw()
    part(r, "chest", (14, -70))
    chorded(chest, (-30, -42), (60, -66))
    fchest = [[-28, -84], [28, -84], [35, -72], [34, -56], [26, -44], [-26, -44], [-34, -56], [-35, -72]]
    r.draw("front")
    chorded(fchest, (-50, -40), (50, -60))
    r.draw()
    part(r, "neck", (42, -82)).poly([[24, -98], [44, -98], [60, -90], [62, -72], [44, -66], [34, -74]], "$fur")
    r.draw("front").draw()
    head = [[50, -100], [58, -108], [72, -110], [84, -104], [96, -96], [104, -91], [104, -83], [92, -77],
            [72, -72], [56, -75], [48, -86]]
    part(r, "head", (54, -86))
    chorded(head, (62, -70), (108, -80))
    r.poly([[95, -94], [102, -92], [102, -86], [97, -86]], "$nose", **NONE)
    r.line([[86, -79.5], [92, -78], [98, -80]], "$line", 2.4)
    fhead = sym([[0, -114], [12, -113], [21, -105], [24, -92], [19, -80], [10, -72], [0, -70]])
    r.draw("front")
    chorded(fhead, (4, -66), (30, -92))
    r.poly([[-6, -86], [6, -86], [4, -80], [-4, -80]], "$nose", **NONE)
    r.line([[-6, -74.5], [0, -73], [6, -74.5]], "$line", 2.4)
    r.draw()
    nose_pivot(r, (104, -88), (0, -82))
    eyes(r, 78, -98, (-9, 9), -96, lambda r_, x, y: D._eye_plain(r_, x, y, 40),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 44))
    ear = [[52, -102], [53, -111], [58, -115], [64, -113], [66, -105]]
    part(r, "ear_l", (56, -104)).poly([[x - 5, y - 2] for x, y in ear], "$fur.shade")
    fear = [[12, -108], [13, -117], [18, -121], [24, -119], [26, -110]]
    r.draw("front").poly(mirror(fear), "$fur")
    r.poly(mirror([[16, -110], [17, -116], [21, -117], [23, -111]]), "$inner", **NONE).draw()
    part(r, "ear_r", (59, -104)).poly(ear, "$fur").poly([[56, -106], [57, -111], [61, -112], [63, -106]], "$inner",
                                                        **NONE)
    r.draw("front").poly(fear, "$fur").poly([[16, -110], [17, -116], [21, -117], [23, -111]], "$inner", **NONE)
    r.draw()
    part(r, "tail_1", (-62, -84)).poly(seg((-62, -84), (-70, -76), 11, 8, ext=3), "$fur.shade")
    r.draw("front").draw()
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 24 + dx, -40 + dx
        ffx = 17 if far else -17
        hfx = 18 if far else -18
        part(r, f"arm_upper_{s}", (fx, -56)).poly(seg((fx, -58), (fx, -26), 24, 20, ext=6), fill)
        r.draw("front").poly(seg((ffx, -50), (ffx, -26), 18, 17, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -26)).poly(seg((fx, -26), (fx, -11), 20, 19, ext=3), fill)
        r.draw("front").poly(seg((ffx, -26), (ffx, -11), 17, 17, ext=3), "$fur").draw()
        paw = [[fx - 11, 0], [fx - 10, -13], [fx + 12, -13], [fx + 17, -6], [fx + 17, 0]]
        part(r, f"hand_{s}", (fx, -11)).poly(paw, fill)
        r.draw("front").poly([[ffx - 11, 0], [ffx - 10, -13], [ffx + 10, -13], [ffx + 11, 0]], "$fur").draw()
        thigh = [[hx - 18, -84], [hx + 14, -88], [hx + 16, -60], [hx + 11, -26], [hx - 11, -26], [hx - 20, -60]]
        part(r, f"leg_upper_{s}", (hx, -64)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -44), (hfx, -26), 14, 13, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -26)).poly(seg((hx, -26), (hx, -11), 21, 19, ext=3), fill)
        r.draw("front").poly(seg((hfx, -26), (hfx, -11), 13, 13, ext=3), "$fur.shade").draw()
        hpaw = [[hx - 11, 0], [hx - 10, -13], [hx + 12, -13], [hx + 17, -6], [hx + 17, 0]]
        part(r, f"foot_{s}", (hx, -11)).poly(hpaw, fill)
        r.draw("front").poly([[hfx - 8, 0], [hfx - 7, -11], [hfx + 7, -11], [hfx + 8, 0]], "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real polar bear contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[12, -112], [-20, -118], [-50, -120], [-72, -114], [-86, -100], [-90, -82], [-84, -64], [-66, -52],
            [-40, -48], [-10, -48], [12, -50], [16, -84]]
    chest = [[-14, -116], [10, -112], [30, -108], [46, -100], [56, -86], [58, -70], [50, -56], [34, -48],
             [-14, -48], [-18, -84]]
    part(r, "hips", (-40, -84)).poly(hips, "$fur", smooth=True)
    r.poly([[-84, -64], [-66, -52], [-40, -48], [-10, -48], [12, -50], [12, -57], [-10, -56], [-40, -56],
            [-64, -60], [-80, -68]], "$fur.shade", smooth=True, **NONE)
    r.poly([[-56, -117], [-36, -119], [-36, -116], [-54, -114]], "$fur.light", smooth=True, **NONE)
    r.draw("front")
    barrel = [[-26, -100], [26, -100], [36, -90], [38, -76], [32, -62], [-32, -62], [-38, -76], [-36, -90]]
    r.poly(barrel, "$fur", smooth=True).draw()
    part(r, "chest", (22, -82)).poly(chest, "$fur", smooth=True)
    r.poly([[-14, -48], [34, -48], [50, -56], [56, -68], [48, -62], [34, -56], [-14, -56]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    fchest = sym([[0, -90], [26, -88], [34, -78], [34, -62], [28, -50], [16, -44], [0, -44]])
    r.poly(fchest, "$fur", smooth=True)
    r.poly([[-20, -47], [20, -47], [27, -53], [14, -50], [-14, -50], [-27, -53]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "neck", (52, -92)).poly([[34, -112], [58, -106], [80, -100], [94, -98], [96, -78], [80, -72], [60, -66],
                                     [44, -70]], "$fur", smooth=True)
    r.draw("front").draw()
    head = [[84, -102], [94, -110], [108, -112], [120, -107], [132, -101], [142, -97], [146, -92], [144, -86],
            [134, -82], [120, -79], [104, -78], [90, -80], [82, -90]]
    part(r, "head", (90, -90)).poly(head, "$fur", smooth=True)
    r.poly([[104, -79], [120, -80], [132, -83], [122, -84], [106, -83]], "$fur.shade", smooth=True, **NONE)
    r.poly([[98, -108], [112, -110], [116, -108], [102, -106]], "$fur.light", smooth=True, **NONE)
    r.poly([[139, -97], [143.5, -94.5], [144, -90], [139.5, -88.5], [136, -92]], "$nose", smooth=True, **NONE)
    r.line([[129, -84], [135, -83.5], [140, -86]], "$line", 1.6)
    r.draw("front")
    fhead = sym([[0, -114], [12, -112], [20, -104], [22, -92], [16, -80], [8, -70], [0, -68]])
    r.poly(fhead, "$fur", smooth=True)
    r.poly([[-12, -108], [0, -111], [-4, -107], [-14, -104]], "$fur.light", smooth=True, **NONE)
    r.poly([[-6, -82], [6, -82], [5, -77], [0, -75], [-5, -77]], "$nose", smooth=True, **NONE)
    r.line([[-5, -71.5], [0, -70.5], [5, -71.5]], "$line", 1.6)
    r.draw()
    nose_pivot(r, (145, -93), (0, -78))
    eyes(r, 118, -98, (-8, 8), -94, lambda r_, x, y: D._eye_oval(r_, x, y, 44),
         lambda r_, x, y: D._blink(2)(r_, x, y, 34))
    ear = [[88, -102], [88, -109], [92, -113], [97, -112], [100, -106]]
    part(r, "ear_l", (92, -104)).poly([[x - 4, y - 2] for x, y in ear], "$fur.shade", smooth=True)
    fear = [[12, -108], [13, -116], [17, -120], [22, -118], [23, -110]]
    r.draw("front").poly(mirror(fear), "$fur", smooth=True)
    r.poly(mirror([[15, -111], [16, -116], [19, -117], [21, -112]]), "$inner", smooth=True, **NONE).draw()
    part(r, "ear_r", (94, -104)).poly(ear, "$fur", smooth=True)
    r.poly([[91, -105], [91, -109], [94, -111], [97, -107]], "$inner", smooth=True, **NONE)
    r.draw("front").poly(fear, "$fur", smooth=True)
    r.poly([[15, -111], [16, -116], [19, -117], [21, -112]], "$inner", smooth=True, **NONE).draw()
    part(r, "tail_1", (-86, -102)).poly(seg((-86, -102), (-94, -94), 9, 6, ext=3), "$fur", smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 32 + dx, -58 + dx * 0.8
        ffx = 17 if far else -17
        hfx = 18 if far else -18
        part(r, f"arm_upper_{s}", (fx, -78))
        r.poly([[fx - 14, -90], [fx + 14, -92], [fx + 12, -62], [fx + 10, -38], [fx - 10, -38], [fx - 12, -62]],
               fill, smooth=True)
        r.draw("front").poly(seg((ffx, -70), (ffx, -38), 17, 16, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -38)).poly(seg((fx, -40), (fx + 2, -10), 19, 17, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((ffx, -38), (ffx, -10), 16, 15, ext=3), "$fur", smooth=True).draw()
        paw = [[fx - 9, 0], [fx - 9, -12], [fx + 10, -13], [fx + 17, -7], [fx + 19, 0]]
        part(r, f"hand_{s}", (fx + 1, -10)).poly(paw, fill, smooth=True)
        r.poly([[fx + 4, -1], [fx + 11, -5.5], [fx + 18.5, -1]], "$pad", smooth=True, **NONE)
        r.draw("front").poly([[ffx - 10, 0], [ffx - 9, -12], [ffx + 9, -12], [ffx + 10, 0]], "$fur", smooth=True)
        r.draw()
        bk = 6 if far else 0
        thigh = [[hx + 22, -102], [hx + 14, -66], [hx + 10, -38], [hx - 10, -38], [hx - 18, -62],
                 [hx - 26 + bk, -86], [hx - 24 + bk, -104]]
        part(r, f"leg_upper_{s}", (hx, -84)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -60), (hfx, -38), 13, 12, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx, -40)).poly(seg((hx, -42), (hx + 1, -10), 19, 17, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((hfx, -38), (hfx, -10), 12, 12, ext=3), "$fur.shade", smooth=True).draw()
        hpaw = [[hx - 9, 0], [hx - 9, -12], [hx + 10, -13], [hx + 17, -7], [hx + 19, 0]]
        part(r, f"foot_{s}", (hx + 1, -10)).poly(hpaw, fill, smooth=True)
        r.poly([[hx + 4, -1], [hx + 11, -5.5], [hx + 18.5, -1]], "$pad", smooth=True, **NONE)
        r.draw("front").poly([[hfx - 8, 0], [hfx - 7, -11], [hfx + 7, -11], [hfx + 8, 0]], "$fur.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#fbf6ea", "inner": "#c9c0ad", "nose": "#2b2118", "eye": "#2b2118", "line": "#3a352e"},
    "simple": {"fur": "#f7f1e3", "inner": "#cfc5b0", "nose": "#2b2118", "eye": "#2b2118", "line": "#5c564c"},
    "professional": {"fur": "#f4efe2", "inner": "#cbbfa8", "nose": "#262b33", "pad": "#4a4f5a", "eye": "#262b33",
                     "line": "#4e4a42"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 140, "w": 205, "d": 90}, "simple": {"h": 140, "w": 210, "d": 90},
        "professional": {"h": 140, "w": 280, "d": 100}}


def _build_body(style: str) -> Rig:
    """One style of the polar bear: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Polar bear", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} creamy white polar bear with a long neck, a long snout and "
                             "small round ears, side view facing right; front view; lumbers, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "polar_bear"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"polar_bear-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
