#!/usr/bin/env python3
"""The woolly mammoth in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names, states and metadata are shared; every style builds its own
bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/mammoth.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/mammoth.py --style simple --save  # check, and save when the self-check is clear

Mammoth (quadruped template, heavy plan): shaggy reddish-brown, a high domed crown, a hump over the shoulders and
the back sloping down to a low rump, a long fringe of hair hanging under the belly (the body's lower edge), small
furry ears, the trunk hanging from the face in two tapering parts (nose -> trunk_2, the tip drawn on trunk_2), two
long cream tusks curving forward and up (own part "tusk" in front of the trunk: another material sticking out of
the silhouette; the far tusk drawn first, a little up and back), straight pillar legs with cream toenails, a short
tail with a dark tuft. Front view: the dome over the chest, small ears, the trunk down the middle, the tusks
sweeping out and up to both sides, forelegs apart under the fringe, hind legs peeking out.
States: "rest" (trunk hanging) and "trumpet" (trunk raised: the trunk joints turn up in the side view, a raised
trunk drawing in the front view).
Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, chord_split, even, ribbon, spline  # noqa: E402

META = dict(id="mammoth", name="mammoth", emoji="1F9A3", group="animals_nature", subgroup="animal-mammal",
            tags=["mammoth", "woolly mammoth", "animal", "mammal", "prehistoric", "ice age", "extinct", "tusks",
                  "trunk"], kind="creature", template="quadruped", plan="heavy", drawn="side", main="fur", tier=2)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 10),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "nose": ("head", 7), "trunk_2": ("nose", 7),
    "tusk": ("head", 9), "tusk_l": ("head", 5), "tail_1": ("hips", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
STD = {"trunk_2": None, "tusk": None, "tusk_l": None}
FOLD = {"trunk_3": "trunk_2", "tail_2": "tail_1"}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "ear_l": 1, "ear_r": 1, "neck": 1, "tusk_l": 9}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
TRUNK = ("nose", "trunk_2")
NONE = {"stroke": "none"}
REAL_H = 330


def part(r, pid, joint):
    if pid in FOLD:
        r._cur = next(p for p in r.data["parts"] if p["id"] == FOLD[pid])
        r._into = None
        return r
    parent, z = SKELETON[pid]
    std = STD.get(pid, pid)
    kw = {"std": std} if std else {}
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, z=z, **kw)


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


def tusk_shape(ctrl, w0, w1, smooth=True):
    """One tusk: a tapering ribbon along a curve through ``ctrl`` (root first)."""
    centre = spline(ctrl, per=6, closed=False) if smooth else [tuple(p) for p in ctrl]
    if smooth:
        centre = even(centre, 3, closed=False)
    return [[round(x, 2), round(y, 2)] for x, y in ribbon(centre, w0, w1)]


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


def states(r, up):
    """rest = trunk hanging; trumpet = trunk raised (side: the trunk joints turn up and forward; front: the
    trunk pieces swap to the raised drawing, drawn on the nose part)."""
    r.state("rest", {pid: {"rotate": 0, "swap": "plain"} for pid in TRUNK})
    r.state("trumpet", {pid: {"rotate": a, "swap": "plain"} for pid, a in zip(TRUNK, up)})
    r.state("rest@front", {pid: {"rotate": 0, "swap": "plain"} for pid in TRUNK})
    r.state("trumpet@front", {pid: {"rotate": 0, "swap": "up_front"} for pid in TRUNK})
    return r


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-26, -92)).ellipse(-28, -92, 38, 31, "$fur")
    for x in (-54, -38, -22, -6):
        r.ellipse(x, -66, 10, 11, "$fur")
    r.draw("front").ellipse(0, -100, 33, 30, "$fur").draw()
    part(r, "chest", (16, -100)).ellipse(14, -102, 38, 40, "$fur")
    r.ellipse(4, -130, 26, 17, "$fur")
    for x in (10, 26, 40):
        r.ellipse(x, -66, 10, 11, "$fur")
    r.draw("front").ellipse(0, -92, 34, 32, "$fur")
    for x in (-24, -8, 8, 24):
        r.ellipse(x, -64, 11, 11, "$fur")
    r.draw()
    part(r, "neck", (46, -114)).ellipse(48, -112, 14, 18, "$fur")
    r.draw("front").draw()
    part(r, "head", (58, -118)).ellipse(68, -120, 26, 26, "$fur")
    r.ellipse(64, -140, 17, 15, "$fur")
    r.line([[65, -99.5], [72.5, -96.5], [80, -99.5]], "$line", 2.9)
    r.draw("front").ellipse(0, -118, 26, 25, "$fur").ellipse(0, -138, 17, 14, "$fur")
    r.line([[-9, -97], [0, -95], [9, -97]], "$line", 2.9)
    r.draw()
    eyes(r, 79, -126, (-11, 11), -122, lambda r_, x, y: RD.eye(r_, x, y, 6.0, 6.8),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))
    part(r, "ear_l", (48, -128)).ellipse(44, -132, 9, 11, "$fur.shade")
    r.draw("front").ellipse(-30, -122, 10, 12, "$fur", rotate=-14).draw()
    part(r, "ear_r", (50, -124)).ellipse(49, -121, 10, 12, "$fur", rotate=8)
    r.draw("front").ellipse(30, -122, 10, 12, "$fur", rotate=14).draw()
    # trunk: tapering pills hanging from the face, the tip curling forward; "up" = raised over the head
    # (front)
    part(r, "nose", (86, -108)).capsule([86, -108], [92, -84], 9, 7.6, "$fur")
    r.draw("front").capsule([0, -106], [0, -82], 9, 8, "$fur")
    r.draw("up@front").capsule([0, -104], [0, -130], 9, 8, "$fur").capsule([0, -130], [4, -152], 8, 6.6, "$fur")
    r.capsule([4, -152], [13, -162], 6.6, 5.6, "$fur").draw()
    part(r, "trunk_2", (92, -84)).capsule([92, -84], [95, -62], 7.6, 6.4, "$fur")
    r.draw("front").capsule([0, -82], [0, -68], 8, 7, "$fur").draw("up@front").draw()
    part(r, "trunk_3", (95, -62)).capsule([95, -62], [98, -47], 6.4, 5.4, "$fur")
    r.capsule([98, -47], [104, -49], 5.4, 4.8, "$fur")
    r.draw("front").capsule([0, -68], [1, -63], 7, 6.5, "$fur").draw("up@front").draw()
    near = tusk_shape([(78, -102), (90, -86), (106, -78), (122, -82), (132, -96), (132, -110)], 11, 5)
    ft = tusk_shape([(8, -100), (18, -84), (32, -78), (44, -86), (48, -102)], 10, 5)
    part(r, "tusk_l", (77, -107)).poly(sh(near, -3, -7), "$tusk.shade", smooth=True)
    r.draw("front").poly(ft, "$tusk", smooth=True).draw()
    part(r, "tusk", (80, -100)).poly(near, "$tusk", smooth=True)
    r.draw("front").poly(mirror(ft), "$tusk", smooth=True).draw()
    part(r, "tail_1", (-62, -108)).capsule([-62, -108], [-70, -94], 4.6, 3.4, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-70, -94)).capsule([-70, -94], [-72, -86], 3.4, 2.8, "$fur")
    tuft = "M -72 -88 Q -68 -82 -69 -76 L -72 -70 L -75 -76 Q -76 -82 -72 -88 Z"
    r.path(tuft, "$fur").path(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far_ in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far_ else "$fur"
        fx, hx = 32 + dx, -40 + dx
        ffx = 24 if far_ else -24
        hfx = 37 if far_ else -37
        part(r, f"arm_upper_{s}", (fx, -78)).capsule([fx, -78], [fx, -40], 13, 12, fill)
        r.draw("front").capsule([ffx, -62], [ffx, -38], 11.5, 11, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -40)).capsule([fx, -40], [fx, -11], 12, 12, fill)
        r.draw("front").capsule([ffx, -38], [ffx, -11], 11, 11, "$fur").draw()
        part(r, f"hand_{s}", (fx, -9)).ellipse(fx + 1, -6.5, 14, 6.5, fill)
        for nx in () if far_ else (fx + 7, fx - 1):
            r.ellipse(nx, -5, 3.4, 2.9, "$nail", **NONE)
        r.draw("front").ellipse(ffx, -6.5, 13, 6.5, "$fur")
        for nx in (ffx - 5, ffx + 5):
            r.ellipse(nx, -5, 3.4, 2.9, "$nail", **NONE)
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -82)).capsule([hx, -82], [hx, -40], 14, 12, fill)
        r.draw("front").capsule([hfx, -58], [hfx, -36], 10, 9.5, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -40)).capsule([hx, -40], [hx, -11], 12, 12, fill)
        r.draw("front").capsule([hfx, -36], [hfx, -11], 9.5, 9.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -9)).ellipse(hx + 1, -6.5, 14, 6.5, fill)
        for nx in () if far_ else (hx + 7, hx - 1):
            r.ellipse(nx, -5, 3.4, 2.9, "$nail", **NONE)
        r.draw("front").ellipse(hfx, -6, 11, 6, "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    front_view(r)
    return states(r, (-84, -62))


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block feet, one chord shade ───

def draw_simple(r):
    import dog as D

    def chorded(pts, a, b, fill="$fur"):
        lit, dark = chord_split(pts, a, b, least=6)
        r.poly(pts, fill)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)
    def fringe(x0, x1):
        return [[x, -50 if ((14 - x) // 8) % 2 == 0 else -61] for x in range(x1, x0 - 1, -8)]
    hips = [[14, -126], [-16, -128], [-40, -122], [-58, -110], [-67, -94], [-67, -76], [-62, -63]] + \
        fringe(-54, 14)[::-1]
    part(r, "hips", (-26, -92))
    chorded(hips, (-80, -62), (20, -74))
    barrel = [[-26, -128], [26, -128], [35, -116], [37, -96], [32, -78], [-32, -78], [-37, -96], [-35, -116]]
    r.draw("front")
    chorded(barrel, (-50, -76), (50, -96))
    r.draw()
    chest = [[-22, -128], [-8, -144], [10, -152], [30, -148], [46, -134], [54, -112], [54, -90], [50, -72],
             [44, -62]] + fringe(-18, 38)
    part(r, "chest", (16, -100))
    chorded(chest, (-30, -60), (70, -96))
    fchest = [[-28, -112], [28, -112], [34, -98], [34, -76], [31, -62]] + \
        [[x, -48 if i % 2 == 0 else -60] for i, x in enumerate(range(24, -25, -8))] + [[-31, -62], [-34, -76],
                                                                                       [-34, -98]]
    r.draw("front")
    chorded(fchest, (-50, -56), (50, -84))
    r.draw()
    part(r, "neck", (46, -114)).poly([[36, -136], [54, -140], [64, -114], [58, -94], [42, -98]], "$fur")
    r.draw("front").draw()
    head = [[52, -132], [54, -148], [62, -160], [76, -163], [88, -156], [96, -140], [98, -122], [94, -106],
            [82, -98], [66, -100], [55, -114]]
    part(r, "head", (60, -118))
    chorded(head, (60, -90), (112, -126))
    r.line([[67, -102.5], [74.5, -100], [82, -102.5]], "$line", 2.9)
    fhead = sym([[0, -162], [12, -159], [20, -148], [26, -132], [26, -116], [20, -102], [10, -94], [0, -92]])
    r.draw("front")
    chorded(fhead, (-30, -86), (40, -118))
    r.line([[-9, -96], [0, -94], [9, -96]], "$line", 2.9)
    r.draw()
    eyes(r, 81, -128, (-11, 11), -122, lambda r_, x, y: D._eye_plain(r_, x, y, 50),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 50))
    ear = [[52, -134], [44, -134], [38, -126], [40, -114], [48, -110], [54, -118]]
    fear = [[24, -132], [34, -134], [40, -124], [38, -112], [30, -108], [24, -116]]
    part(r, "ear_l", (46, -128)).poly(sh(ear, -6, -6), "$fur.shade")
    r.draw("front").poly(mirror(fear), "$fur").draw()
    part(r, "ear_r", (48, -122))
    chorded(ear, (36, -112), (60, -124))
    r.draw("front").poly(fear, "$fur").draw()
    part(r, "nose", (88, -108)).poly(seg((88, -108), (94, -82), 18, 15, ext=3), "$fur")
    r.draw("front").poly(seg((0, -104), (0, -80), 18, 16, ext=2), "$fur")
    r.draw("up@front").poly(seg((0, -100), (0, -128), 18, 16, ext=2), "$fur")
    r.poly(seg((0, -128), (5, -150), 16, 13, ext=2), "$fur").poly(seg((5, -150), (15, -160), 13, 11, ext=2), "$fur")
    r.draw()
    part(r, "trunk_2", (94, -82)).poly(seg((94, -82), (97, -60), 15, 12.5, ext=3), "$fur")
    r.draw("front").poly(seg((0, -80), (0, -67), 16, 14, ext=2), "$fur").draw("up@front").draw()
    part(r, "trunk_3", (97, -60)).poly(seg((97, -60), (100, -45), 12.5, 10.5, ext=3), "$fur")
    r.poly([[94, -50], [106, -52], [109, -44], [98, -40]], "$fur")
    r.draw("front").poly(seg((0, -67), (0, -61), 14, 13, ext=2), "$fur").draw("up@front").draw()
    near = tusk_shape([(78, -102), (92, -86), (110, -79), (126, -85), (134, -100), (134, -114)], 12, 5,
                      smooth=False)
    ft = tusk_shape([(8, -98), (18, -84), (32, -78), (44, -86), (48, -102)], 11, 5, smooth=False)
    part(r, "tusk_l", (77, -107)).poly(sh(near, -3, -7), "$tusk.shade")
    r.draw("front").poly(ft, "$tusk").draw()
    part(r, "tusk", (80, -100)).poly(near, "$tusk")
    r.draw("front").poly(mirror(ft), "$tusk").draw()
    part(r, "tail_1", (-62, -108)).poly(seg((-62, -108), (-69, -94), 7.4, 5.6, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-69, -94)).poly(seg((-69, -94), (-70, -86), 5.6, 4.8, ext=2), "$fur")
    tuft = [[-73, -89], [-67, -89], [-67, -80], [-70, -70], [-73, -80]]
    r.poly(tuft, "$fur").poly(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far_ in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far_ else "$fur"
        fx, hx = 32 + dx, -40 + dx
        ffx = 23 if far_ else -23
        hfx = 34 if far_ else -34
        part(r, f"arm_upper_{s}", (fx, -80)).poly(seg((fx, -82), (fx, -38), 26, 22, ext=6), fill)
        r.draw("front").poly(seg((ffx, -62), (ffx, -38), 22, 21, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -38)).poly(seg((fx, -38), (fx, -11), 22, 21, ext=3), fill)
        r.draw("front").poly(seg((ffx, -38), (ffx, -11), 21, 20, ext=3), "$fur").draw()
        foot = [[fx - 12, 0], [fx - 11, -13], [fx + 11, -13], [fx + 13, 0]]
        part(r, f"hand_{s}", (fx, -11)).poly(foot, fill)
        r.poly([[fx + 4, -1.5], [fx + 4, -7.5], [fx + 10, -7.5], [fx + 11, -1.5]], "$nail", **NONE)
        ffoot = [[ffx - 12, 0], [ffx - 11, -13], [ffx + 11, -13], [ffx + 12, 0]]
        r.draw("front").poly(ffoot, "$fur")
        for nx in (ffx - 7, ffx + 2):
            r.poly([[nx, -1.5], [nx, -7.5], [nx + 5, -7.5], [nx + 5, -1.5]], "$nail", **NONE)
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -84)).poly(seg((hx, -86), (hx, -38), 28, 22, ext=6), fill)
        r.draw("front").poly(seg((hfx, -58), (hfx, -36), 15, 14, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -38)).poly(seg((hx, -38), (hx, -11), 22, 21, ext=3), fill)
        r.draw("front").poly(seg((hfx, -36), (hfx, -11), 14, 14, ext=3), "$fur.shade").draw()
        hfoot = [[hx - 12, 0], [hx - 11, -13], [hx + 11, -13], [hx + 13, 0]]
        part(r, f"foot_{s}", (hx, -11)).poly(hfoot, fill)
        r.poly([[hx + 4, -1.5], [hx + 4, -7.5], [hx + 10, -7.5], [hx + 11, -1.5]], "$nail", **NONE)
        r.draw("front").poly([[hfx - 9, 0], [hfx - 8, -12], [hfx + 8, -12], [hfx + 9, 0]], "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    front_view(r)
    return states(r, (-84, -62))


# ── professional: real mammoth contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D

    def hem(x0, x1, top=-62, low=-51):
        """Shaggy hair locks along the belly, right to left (pointed tips, one grid for both body parts)."""
        return [[x, low if ((14 - x) // 8) % 2 == 0 else top] for x in range(x1, x0 - 1, -8)]
    htop = spline([(12, -152), (-20, -146), (-48, -136), (-72, -122), (-86, -104), (-90, -86), (-84, -70),
                   (-76, -62)], per=5, closed=False)
    hips = [list(p) for p in htop] + hem(-70, 14)[::-1] + [[16, -110]]
    part(r, "hips", (-40, -96)).poly(hips, "$fur")
    r.poly([[14, -72], [-40, -74], [-74, -72], [-76, -62]] + hem(-70, 14)[::-1], "$fur.shade", **NONE)
    for x0, y0 in ((-60, -124), (-40, -132), (-74, -100)):
        r.poly([[x0, y0], [x0 + 3, y0 + 1], [x0 - 2, y0 + 16], [x0 - 4, y0 + 15]], "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-30, -150], [30, -150], [39, -132], [41, -106], [36, -86], [-36, -86], [-41, -106], [-39, -132]]
    r.poly(barrel, "$fur", smooth=True).draw()
    ctop = spline([(-18, -146), (0, -160), (22, -168), (42, -164), (56, -150), (64, -128), (64, -104),
                   (58, -82), (52, -66)], per=5, closed=False)
    chest = [list(p) for p in ctop] + hem(-18, 46) + [[-20, -100]]
    part(r, "chest", (24, -104)).poly(chest, "$fur")
    r.poly([[-18, -72], [30, -73], [50, -76], [58, -82], [52, -66]] + hem(-18, 46), "$fur.shade", **NONE)
    r.poly([[4, -160], [20, -166], [30, -165], [14, -158]], "$fur.light", smooth=True, **NONE)
    for x0, y0 in ((8, -136), (30, -140), (46, -120)):
        r.poly([[x0, y0], [x0 + 3, y0 + 1], [x0 - 1, y0 + 18], [x0 - 3, y0 + 17]], "$fur.shade", **NONE)
    r.draw("front")
    fchest = sym([[0, -132], [29, -130], [36, -112], [36, -90], [34, -70], [33, -52], [27, -63], [21, -52],
                  [15, -63], [9, -52], [4, -62], [0, -54]])
    r.poly(fchest, "$fur")
    r.poly([[-30, -76], [30, -76], [38, -84], [20, -80], [-20, -80], [-38, -84]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "neck", (56, -128)).poly([[44, -156], [64, -152], [74, -122], [70, -100], [52, -98]], "$fur",
                                     smooth=True)
    r.draw("front").draw()
    head = spline([(62, -142), (64, -160), (74, -174), (90, -178), (102, -170), (108, -152), (108, -134),
                   (102, -120), (88, -114), (74, -118), (64, -130)], per=4)
    part(r, "head", (66, -130)).poly([list(p) for p in head], "$fur")
    r.poly([[78, -118], [92, -115], [100, -120], [92, -121], [80, -122]], "$fur.shade", smooth=True, **NONE)
    r.poly([[80, -172], [92, -175], [98, -171], [86, -169]], "$fur.light", smooth=True, **NONE)
    r.line([[77, -121], [84.5, -119], [92, -121]], "$line", 1.6)
    r.draw("front")
    fhead = sym([[0, -178], [13, -176], [22, -166], [27, -148], [26, -132], [20, -120], [11, -114], [0, -112]])
    r.poly(fhead, "$fur", smooth=True)
    r.poly([[-10, -172], [2, -175], [-4, -171], [-12, -168]], "$fur.light", smooth=True, **NONE)
    r.line([[-8, -116], [0, -114.5], [8, -116]], "$line", 1.6)
    r.draw()
    eyes(r, 94, -146, (-12, 12), -140, lambda r_, x, y: D._eye_oval(r_, x, y, 56),
         lambda r_, x, y: D._blink(2)(r_, x, y, 50))
    ear = [[70, -152], [62, -154], [56, -146], [56, -134], [62, -128], [70, -134]]
    fear = [[24, -152], [34, -154], [40, -144], [38, -132], [30, -128], [24, -136]]
    part(r, "ear_l", (62, -146)).poly(sh(ear, -6, -6), "$ear.shade", smooth=True)
    r.draw("front").poly(mirror(fear), "$ear", smooth=True).draw()
    part(r, "ear_r", (64, -140)).poly(ear, "$ear", smooth=True)
    r.draw("front").poly(fear, "$ear", smooth=True).draw()
    part(r, "nose", (102, -124)).poly(seg((102, -126), (110, -90), 17, 13, ext=3), "$fur", smooth=True)
    r.draw("front").poly(seg((0, -124), (0, -92), 16, 13, ext=2), "$fur", smooth=True)
    r.poly([[4, -116], [7, -114], [6, -94], [3, -94]], "$fur.shade", smooth=True, **NONE)
    r.draw("up@front").poly(seg((0, -120), (0, -148), 16, 13, ext=2), "$fur", smooth=True)
    r.poly(seg((0, -148), (6, -170), 13, 10, ext=2), "$fur", smooth=True)
    r.poly(seg((6, -170), (16, -180), 10, 8, ext=2), "$fur", smooth=True).draw()
    part(r, "trunk_2", (110, -90)).poly(seg((110, -90), (112, -54), 13, 10, ext=3), "$fur", smooth=True)
    r.draw("front").poly(seg((0, -92), (0, -72), 13, 11, ext=2), "$fur", smooth=True).draw("up@front").draw()
    part(r, "trunk_3", (112, -54)).poly(seg((112, -54), (115, -28), 10, 8, ext=3), "$fur", smooth=True)
    r.poly(seg((115, -30), (121, -22), 8, 7, ext=2), "$fur", smooth=True)
    r.draw("front").poly(seg((0, -72), (1, -60), 11, 10, ext=2), "$fur", smooth=True).draw("up@front").draw()
    near = tusk_shape([(94, -118), (106, -100), (124, -90), (142, -94), (154, -110), (154, -130)], 10, 3.5)
    ft = tusk_shape([(8, -114), (16, -98), (30, -90), (44, -96), (50, -114)], 9, 3.5)
    part(r, "tusk_l", (92, -124)).poly(sh(near, -4, -8), "$tusk.shade")
    r.draw("front").poly(ft, "$tusk").draw()
    part(r, "tusk", (96, -116)).poly(near, "$tusk")
    r.draw("front").poly(mirror(ft), "$tusk").draw()
    part(r, "tail_1", (-88, -108)).poly(seg((-88, -108), (-93, -92), 5, 3.8, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-93, -92)).poly(seg((-93, -92), (-94, -82), 3.8, 3.0, ext=2), "$fur", smooth=True)
    tuft = [[-95.5, -86], [-92.5, -86], [-92, -76], [-94, -68], [-96, -76]]
    r.poly(tuft, "$fur", smooth=True).poly(tuft, "$tuft", smooth=True, **NONE)
    r.draw("front").draw()
    for s, dx, far_ in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far_ else "$fur"
        fx, hx = 38 + dx, -60 + dx * 0.8
        ffx = 26 if far_ else -26
        hfx = 37 if far_ else -37
        part(r, f"arm_upper_{s}", (fx, -96))
        r.poly([[fx - 14, -104], [fx + 14, -106], [fx + 12, -72], [fx + 10, -44], [fx - 10, -44], [fx - 12, -72]],
               fill, smooth=True)
        r.draw("front").poly(seg((ffx, -88), (ffx, -46), 20, 19, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -46)).poly(seg((fx, -48), (fx, -10), 20, 19, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((ffx, -46), (ffx, -10), 19, 18, ext=3), "$fur", smooth=True).draw()
        pad = [[fx - 11, 0], [fx - 11, -12], [fx + 11, -12], [fx + 13, 0]]
        part(r, f"hand_{s}", (fx, -10)).poly(pad, fill, smooth=True)
        r.ellipse(fx + 8, -3, 2.6, 2.2, "$nail", **NONE).ellipse(fx + 2, -3, 2.6, 2.2, "$nail", **NONE)
        fpad = [[ffx - 10, 0], [ffx - 10, -12], [ffx + 10, -12], [ffx + 10, 0]]
        r.draw("front").poly(fpad, "$fur", smooth=True)
        for nx in (ffx - 6, ffx, ffx + 6):
            r.ellipse(nx, -3, 2.4, 2.2, "$nail", **NONE)
        r.draw()
        bk = 6 if far_ else 0
        thigh = [[hx + 20, -112], [hx + 14, -74], [hx + 10, -44], [hx - 10, -44], [hx - 16, -72],
                 [hx - 24 + bk, -94], [hx - 24 + bk, -110]]
        part(r, f"leg_upper_{s}", (hx, -98)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -78), (hfx, -44), 15, 14, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx, -46)).poly(seg((hx, -48), (hx + 1, -10), 20, 19, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((hfx, -44), (hfx, -10), 14, 14, ext=3), "$fur.shade", smooth=True).draw()
        hpad = [[hx - 10, 0], [hx - 10, -12], [hx + 12, -12], [hx + 14, 0]]
        part(r, f"foot_{s}", (hx + 1, -10)).poly(hpad, fill, smooth=True)
        r.ellipse(hx + 9, -3, 2.6, 2.2, "$nail", **NONE).ellipse(hx + 3, -3, 2.6, 2.2, "$nail", **NONE)
        r.draw("front").poly([[hfx - 8, 0], [hfx - 8, -11], [hfx + 8, -11], [hfx + 8, 0]], "$fur.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    front_view(r)
    return states(r, (-82, -60))


COLOURS = {
    "rounded": {"fur": "#b86e3c", "tusk": "#fff3dc", "nail": "#fff3dc", "tuft": "#4a2f22", "eye": "#2b2118",
                "line": "#4e2a12"},
    "simple": {"fur": "#b86e3c", "tusk": "#fff3dc", "nail": "#fff3dc", "tuft": "#4a2f22", "eye": "#2b2118",
               "line": "#714424"},
    "professional": {"fur": "#8a5534", "ear": "#74462a", "tusk": "#f2e8d2", "nail": "#e8dcc0", "tuft": "#3a2418",
                     "eye": "#262b33", "line": "#45291a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _size(r) -> dict:
    """Real height REAL_H; w = the side view's drawn length (tusks, trunk, tail), d = the front view's width."""
    x0, y0, x1, y1 = bounds(r.shapes())
    front = [s for p in r.data["parts"] for s in ((p.get("swaps") or {}).get("front") or {}).get("shapes") or []]
    fx0, _, fx1, _ = bounds(front)
    k = REAL_H / (y1 - y0)
    return {"h": REAL_H, "w": round((x1 - x0) * k), "d": round((fx1 - fx0) * k)}


def _build_body(style: str) -> Rig:
    """One style of the mammoth: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Mammoth", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r = DRAW[style](r)
    r.asset(size_cm=_size(r))
    r.data["description"] = (f"{style.capitalize()} shaggy brown woolly mammoth with a domed head, a shoulder hump, "
                             "long curving cream tusks and a trunk, side view facing right; front view; walks, "
                             "blinks, talks, raises its trunk (state trumpet).")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "mammoth"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"mammoth-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
