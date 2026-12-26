#!/usr/bin/env python3
"""The elephant in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names, states and metadata are shared; every style builds its own
bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/elephant.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/elephant.py --style simple --save  # check, and save when the self-check is clear

Elephant (quadruped template, heavy plan): grey, a big domed head, a big ear flap lying back over the shoulder,
the trunk hanging from the face in two tapering parts (nose -> trunk_2, the tip drawn on trunk_2; nose is the
template's), one cream tusk per side (own part: another material sticking out of the silhouette), straight pillar
legs with cream toenails, a thin tail with a dark tuft. Front view: the head over the chest with both ears spread
out to the sides (pink inside), the trunk down the middle (foreshortened), forelegs apart, hind legs peeking out.
States: "rest" (trunk hanging) and "trumpet" (trunk raised: the three trunk joints turn up in the side view, a
raised trunk drawing in the front view).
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

META = dict(id="elephant", name="elephant", emoji="1F418", group="animals_nature", subgroup="animal-mammal",
            tags=["elephant", "animal", "mammal", "wild", "safari", "trunk", "tusks"], kind="creature",
            template="quadruped", plan="heavy", drawn="side", main="fur", tier=1)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 10),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "nose": ("head", 7), "trunk_2": ("nose", 7),
    "tail_1": ("hips", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
STD = {"trunk_2": None}
FOLD = {"trunk_3": "trunk_2", "tusk": "head", "tail_2": "tail_1"}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "ear_l": 1, "ear_r": 1, "neck": 1}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
TRUNK = ("nose", "trunk_2")
NONE = {"stroke": "none"}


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


def states(r, up, front_up):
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
    part(r, "hips", (-26, -94)).ellipse(-28, -96, 40, 36, "$fur")
    r.draw("front").ellipse(0, -100, 38, 30, "$fur").draw()
    part(r, "chest", (16, -98)).ellipse(14, -98, 38, 38, "$fur")
    r.draw("front").ellipse(0, -88, 36, 30, "$fur").draw()
    part(r, "neck", (46, -112)).ellipse(48, -110, 14, 18, "$fur")
    r.draw("front").draw()
    part(r, "head", (58, -114)).ellipse(68, -118, 28, 27, "$fur")
    r.line([[69, -96], [74, -94], [79, -96]], "$line", 2.6)
    r.draw("front").ellipse(0, -116, 28, 27, "$fur")
    r.line([[-8, -94], [0, -92], [8, -94]], "$line", 2.6)
    r.draw()
    eyes(r, 79, -124, (-11, 11), -121, lambda r_, x, y: RD.eye(r_, x, y, 3.8, 4.8),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))
    part(r, "ear_l", (50, -122)).ellipse(38, -124, 21, 26, "$fur.shade", rotate=8)
    r.draw("front").ellipse(-42, -112, 24, 29, "$fur", rotate=-12)
    r.ellipse(-42, -111, 15, 20, "$ear", rotate=-12, **NONE)
    r.draw()
    part(r, "ear_r", (52, -116)).ellipse(42, -112, 22, 28, "$fur", rotate=10)
    r.draw("front").ellipse(42, -112, 24, 29, "$fur", rotate=12)
    r.ellipse(42, -111, 15, 20, "$ear", rotate=12, **NONE)
    r.draw()
    # trunk: three tapering pills hanging from the face, the tip curling forward; front: foreshortened, down
    # the middle to the chest's lower edge; "up" = raised over the head (front)
    part(r, "nose", (88, -106)).capsule([88, -106], [94, -82], 9, 7.6, "$fur")
    r.draw("front").capsule([0, -104], [0, -80], 9, 8, "$fur")
    r.draw("up@front").capsule([0, -104], [0, -128], 9, 8, "$fur").capsule([0, -128], [4, -150], 8, 6.6, "$fur")
    r.capsule([4, -150], [13, -160], 6.6, 5.6, "$fur").draw()
    part(r, "trunk_2", (94, -82)).capsule([94, -82], [97, -60], 7.6, 6.4, "$fur")
    r.draw("front").capsule([0, -80], [0, -66], 8, 7, "$fur").draw("up@front").draw()
    part(r, "trunk_3", (97, -60)).capsule([97, -60], [100, -45], 6.4, 5.4, "$fur")
    r.capsule([100, -45], [106, -47], 5.4, 4.8, "$fur")
    r.draw("front").capsule([0, -66], [1, -61], 7, 6.5, "$fur").draw("up@front").draw()
    tusk = [[76, -100], [84, -97], [94, -93], [103, -92], [109, -96], [105, -88], [95, -86], [84, -90], [77, -94]]
    ftusk = [[6, -96], [11, -93], [16, -86], [19, -77], [15, -80], [10, -87], [5, -91]]
    part(r, "tusk", (80, -96)).poly(tusk, "$fur", smooth=True).poly(tusk, "$tusk", smooth=True, **NONE)
    r.draw("front")
    for t in (ftusk, mirror(ftusk)):
        r.poly(t, "$fur", smooth=True).poly(t, "$tusk", smooth=True, **NONE)
    r.draw()
    part(r, "tail_1", (-64, -112)).capsule([-64, -112], [-72, -95], 4.6, 3.0, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-72, -95)).capsule([-72, -95], [-75, -82], 3.2, 2.4, "$fur")
    tuft = "M -75 -84 Q -72 -78 -72.6 -72 L -75 -65 L -77.4 -72 Q -78 -78 -75 -84 Z"
    r.path(tuft, "$fur").path(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 34 + dx, -42 + dx
        ffx = 22 if far else -22
        hfx = 37 if far else -37
        part(r, f"arm_upper_{s}", (fx, -80)).capsule([fx, -80], [fx, -40], 13, 12, fill)
        r.draw("front").capsule([ffx, -64], [ffx, -38], 11.5, 11, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -40)).capsule([fx, -40], [fx, -11], 12, 12, fill)
        r.draw("front").capsule([ffx, -38], [ffx, -11], 11, 11, "$fur").draw()
        part(r, f"hand_{s}", (fx, -9)).ellipse(fx + 1, -6.5, 14, 6.5, fill)
        for nx in (fx + 7, fx - 1):
            r.ellipse(nx, -5, 3, 2.4, "$nail", **NONE)
        r.draw("front").ellipse(ffx, -6.5, 13, 6.5, "$fur")
        for nx in (ffx - 5, ffx + 5):
            r.ellipse(nx, -5, 3, 2.4, "$nail", **NONE)
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -84)).capsule([hx, -84], [hx, -40], 14, 12, fill)
        r.draw("front").capsule([hfx, -60], [hfx, -36], 10, 9.5, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -40)).capsule([hx, -40], [hx, -11], 12, 12, fill)
        r.draw("front").capsule([hfx, -36], [hfx, -11], 9.5, 9.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -9)).ellipse(hx + 1, -6.5, 14, 6.5, fill)
        for nx in (hx + 7, hx - 1):
            r.ellipse(nx, -5, 3, 2.4, "$nail", **NONE)
        r.draw("front").ellipse(hfx, -6, 11, 6, "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    front_view(r)
    return states(r, (-84, -62), None)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block feet, one chord shade ───

def draw_simple(r):
    import dog as D

    def chorded(pts, a, b, fill="$fur"):
        lit, dark = chord_split(pts, a, b, least=6)
        r.poly(pts, fill)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)
    hips = [[14, -134], [-20, -137], [-44, -133], [-60, -124], [-69, -108], [-70, -88], [-63, -72], [-46, -61],
            [-20, -59], [14, -59]]
    chest = [[-20, -136], [10, -141], [32, -139], [48, -128], [56, -108], [55, -86], [46, -68], [26, -59],
             [-20, -59]]
    part(r, "hips", (-26, -94))
    chorded(hips, (-80, -64), (20, -72))
    barrel = [[-30, -128], [30, -128], [40, -116], [42, -96], [36, -78], [-36, -78], [-42, -96], [-40, -116]]
    r.draw("front")
    chorded(barrel, (-50, -76), (50, -96))
    r.draw()
    part(r, "chest", (16, -98))
    chorded(chest, (-30, -62), (70, -90))
    fchest = [[-30, -112], [30, -112], [38, -98], [38, -76], [30, -60], [-30, -60], [-38, -76], [-38, -98]]
    r.draw("front")
    chorded(fchest, (-50, -58), (50, -84))
    r.draw()
    part(r, "neck", (46, -112)).poly([[36, -136], [56, -140], [66, -112], [58, -92], [42, -96]], "$fur")
    r.draw("front").draw()
    head = [[52, -138], [62, -149], [78, -152], [92, -144], [100, -128], [100, -110], [93, -98], [80, -92],
            [64, -96], [54, -112]]
    part(r, "head", (60, -116))
    chorded(head, (60, -88), (110, -120))
    r.line([[70, -97.5], [75.5, -95.5], [81, -97.5]], "$line", 2.4)
    fhead = sym([[0, -146], [15, -146], [25, -136], [28, -120], [24, -104], [14, -92], [0, -90]])
    r.draw("front")
    chorded(fhead, (-30, -86), (40, -110))
    r.line([[-8, -93], [0, -91], [8, -93]], "$line", 2.4)
    r.draw()
    eyes(r, 81, -127, (-11, 11), -122, lambda r_, x, y: D._eye_plain(r_, x, y, 50),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 50))
    ear = [[64, -138], [46, -144], [30, -136], [24, -116], [28, -98], [42, -86], [56, -90], [64, -108]]
    fear = [[22, -136], [44, -144], [62, -132], [66, -110], [58, -90], [42, -84], [30, -92], [22, -110]]
    fin = [[30, -128], [44, -134], [56, -125], [58, -108], [52, -95], [42, -92], [34, -100], [29, -114]]
    part(r, "ear_l", (52, -124)).poly(sh(ear, -8, -6), "$fur.shade")
    r.draw("front").poly(mirror(fear), "$fur").poly(mirror(fin), "$ear", **NONE).draw()
    part(r, "ear_r", (54, -118))
    chorded(ear, (20, -92), (70, -100))
    r.draw("front").poly(fear, "$fur").poly(fin, "$ear", **NONE).draw()
    part(r, "nose", (90, -108)).poly(seg((90, -108), (96, -82), 18, 15, ext=3), "$fur")
    r.draw("front").poly(seg((0, -104), (0, -80), 18, 16, ext=2), "$fur")
    r.draw("up@front").poly(seg((0, -100), (0, -128), 18, 16, ext=2), "$fur")
    r.poly(seg((0, -128), (5, -150), 16, 13, ext=2), "$fur").poly(seg((5, -150), (15, -160), 13, 11, ext=2), "$fur")
    r.draw()
    part(r, "trunk_2", (96, -82)).poly(seg((96, -82), (99, -60), 15, 12.5, ext=3), "$fur")
    r.draw("front").poly(seg((0, -80), (0, -67), 16, 14, ext=2), "$fur").draw("up@front").draw()
    part(r, "trunk_3", (99, -60)).poly(seg((99, -60), (102, -45), 12.5, 10.5, ext=3), "$fur")
    r.poly([[96, -50], [108, -52], [111, -44], [100, -40]], "$fur")
    r.draw("front").poly(seg((0, -67), (0, -61), 14, 13, ext=2), "$fur").draw("up@front").draw()
    tusk = [[78, -101], [96, -95], [111, -98], [104, -88], [86, -90], [78, -94]]
    ftusk = [[7, -98], [17, -88], [20, -76], [14, -82], [6, -92]]
    part(r, "tusk", (80, -96)).poly(tusk, "$fur").poly(tusk, "$tusk", **NONE)
    r.draw("front")
    for t in (ftusk, mirror(ftusk)):
        r.poly(t, "$fur").poly(t, "$tusk", **NONE)
    r.draw()
    part(r, "tail_1", (-64, -114)).poly(seg((-64, -114), (-72, -96), 7.4, 5.6, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-72, -96)).poly(seg((-72, -96), (-74, -82), 5.6, 4.8, ext=2), "$fur")
    tuft = [[-76.6, -85], [-71.4, -85], [-71, -76], [-74, -65], [-77, -76]]
    r.poly(tuft, "$fur").poly(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 34 + dx, -42 + dx
        ffx = 22 if far else -22
        hfx = 38 if far else -38
        part(r, f"arm_upper_{s}", (fx, -82)).poly(seg((fx, -84), (fx, -38), 26, 22, ext=6), fill)
        r.draw("front").poly(seg((ffx, -64), (ffx, -38), 22, 21, ext=2), "$fur").draw()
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
        part(r, f"leg_upper_{s}", (hx, -86)).poly(seg((hx, -88), (hx, -38), 28, 22, ext=6), fill)
        r.draw("front").poly(seg((hfx, -60), (hfx, -36), 18, 17, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -38)).poly(seg((hx, -38), (hx, -11), 22, 21, ext=3), fill)
        r.draw("front").poly(seg((hfx, -36), (hfx, -11), 17, 17, ext=3), "$fur.shade").draw()
        hfoot = [[hx - 12, 0], [hx - 11, -13], [hx + 11, -13], [hx + 13, 0]]
        part(r, f"foot_{s}", (hx, -11)).poly(hfoot, fill)
        r.poly([[hx + 4, -1.5], [hx + 4, -7.5], [hx + 10, -7.5], [hx + 11, -1.5]], "$nail", **NONE)
        r.draw("front").poly([[hfx - 10, 0], [hfx - 9, -12], [hfx + 9, -12], [hfx + 10, 0]], "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    front_view(r)
    return states(r, (-84, -62), None)


# ── professional: real elephant contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[12, -150], [-20, -152], [-50, -148], [-74, -138], [-90, -122], [-96, -102], [-94, -82], [-84, -68],
            [-60, -62], [-30, -60], [12, -60], [16, -100]]
    chest = [[-14, -149], [10, -156], [34, -158], [52, -150], [62, -132], [66, -108], [62, -84], [52, -68],
             [30, -60], [-14, -60], [-18, -100]]
    part(r, "hips", (-40, -100)).poly(hips, "$fur", smooth=True)
    r.poly([[-84, -68], [-60, -62], [-30, -60], [12, -60], [12, -68], [-30, -69], [-60, -71], [-80, -76]],
           "$fur.shade", smooth=True, **NONE)
    r.poly([[-40, -147], [-24, -149], [-26, -146], [-40, -144]], "$fur.light", smooth=True, **NONE)
    r.draw("front")
    barrel = [[-34, -148], [34, -148], [44, -130], [46, -104], [40, -84], [-40, -84], [-46, -104], [-44, -130]]
    r.poly(barrel, "$fur", smooth=True).draw()
    part(r, "chest", (24, -104)).poly(chest, "$fur", smooth=True)
    r.poly([[-14, -60], [30, -60], [52, -68], [62, -84], [56, -80], [30, -69], [-14, -69]], "$fur.shade",
           smooth=True, **NONE)
    r.poly([[2, -151], [22, -155], [30, -153], [12, -150]], "$fur.light", smooth=True, **NONE)
    r.draw("front")
    fchest = sym([[0, -130], [32, -128], [40, -110], [40, -86], [33, -68], [20, -62], [0, -62]])
    r.poly(fchest, "$fur", smooth=True)
    r.poly([[-30, -66], [30, -66], [40, -74], [20, -70], [-20, -70], [-40, -74]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "neck", (56, -128)).poly([[44, -154], [66, -152], [76, -122], [72, -98], [52, -96]], "$fur",
                                     smooth=True)
    r.draw("front").draw()
    head = [[62, -146], [70, -160], [84, -167], [98, -164], [106, -152], [110, -136], [108, -122], [100, -112],
            [86, -107], [74, -112], [64, -128]]
    part(r, "head", (66, -130)).poly(head, "$fur", smooth=True)
    r.poly([[78, -112], [92, -108], [100, -112], [92, -114], [80, -116]], "$fur.shade", smooth=True, **NONE)
    r.poly([[80, -162], [92, -164], [97, -161], [86, -159]], "$fur.light", smooth=True, **NONE)
    r.line([[78, -112], [84, -110.5], [90, -112]], "$line", 1.6)
    r.draw("front")
    fhead = sym([[0, -168], [15, -166], [25, -156], [28, -138], [23, -122], [14, -112], [0, -110]])
    r.poly(fhead, "$fur", smooth=True)
    r.poly([[-10, -162], [2, -165], [-4, -161], [-12, -158]], "$fur.light", smooth=True, **NONE)
    r.line([[-8, -112], [0, -110.5], [8, -112]], "$line", 1.6)
    r.draw()
    eyes(r, 94, -140, (-12, 12), -138, lambda r_, x, y: D._eye_oval(r_, x, y, 56),
         lambda r_, x, y: D._blink(2)(r_, x, y, 50))
    ear = sh([[72, -156], [58, -162], [42, -158], [32, -142], [30, -118], [36, -98], [48, -86], [60, -90],
              [68, -106], [74, -128]], 6, 0)
    fear = [[22, -160], [46, -166], [64, -152], [68, -126], [62, -104], [50, -92], [36, -98], [26, -116],
            [22, -138]]
    fin = [[30, -154], [46, -158], [58, -148], [62, -126], [56, -108], [48, -100], [38, -104], [31, -120]]
    part(r, "ear_l", (64, -140)).poly(sh(ear, -6, -6), "$ear.shade", smooth=True)
    r.draw("front").poly(mirror(fear), "$ear", smooth=True).poly(mirror(fin), "$inner", smooth=True, **NONE).draw()
    part(r, "ear_r", (66, -136)).poly(ear, "$ear", smooth=True)
    r.poly([[72, -150], [76, -128], [72, -108], [68, -96], [70, -108], [72, -128]], "$ear.shade", smooth=True,
           **NONE)
    r.draw("front").poly(fear, "$ear", smooth=True).poly(fin, "$inner", smooth=True, **NONE).draw()
    part(r, "nose", (102, -120)).poly(seg((102, -122), (110, -86), 17, 13, ext=3), "$fur", smooth=True)
    r.draw("front").poly(seg((0, -122), (0, -90), 16, 13, ext=2), "$fur", smooth=True)
    r.poly([[4, -114], [7, -112], [6, -92], [3, -92]], "$fur.shade", smooth=True, **NONE)
    r.draw("up@front").poly(seg((0, -118), (0, -146), 16, 13, ext=2), "$fur", smooth=True)
    r.poly(seg((0, -146), (6, -168), 13, 10, ext=2), "$fur", smooth=True)
    r.poly(seg((6, -168), (16, -178), 10, 8, ext=2), "$fur", smooth=True).draw()
    part(r, "trunk_2", (110, -86)).poly(seg((110, -86), (112, -50), 13, 10, ext=3), "$fur", smooth=True)
    r.draw("front").poly(seg((0, -90), (0, -70), 13, 11, ext=2), "$fur", smooth=True).draw("up@front").draw()
    part(r, "trunk_3", (112, -50)).poly(seg((112, -50), (115, -24), 10, 8, ext=3), "$fur", smooth=True)
    r.poly(seg((115, -26), (121, -18), 8, 7, ext=2), "$fur", smooth=True)
    r.draw("front").poly(seg((0, -70), (1, -58), 11, 10, ext=2), "$fur", smooth=True).draw("up@front").draw()
    tusk = [[92, -113], [104, -112], [116, -110], [126, -110], [130, -115], [120, -116], [106, -118], [94, -120]]
    ftusk = [[7, -116], [14, -108], [19, -96], [17, -90], [12, -100], [5, -110]]
    part(r, "tusk", (96, -114)).poly(tusk, "$fur", smooth=True).poly(tusk, "$tusk", smooth=True, **NONE)
    r.draw("front")
    for t in (ftusk, mirror(ftusk)):
        r.poly(t, "$fur", smooth=True).poly(t, "$tusk", smooth=True, **NONE)
    r.draw()
    part(r, "tail_1", (-92, -122)).poly(seg((-92, -122), (-98, -98), 5, 3.8, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-98, -98)).poly(seg((-98, -98), (-99, -80), 3.8, 3.0, ext=2), "$fur", smooth=True)
    tuft = [[-100.5, -84], [-97.5, -84], [-97, -74], [-99, -64], [-101, -74]]
    r.poly(tuft, "$fur", smooth=True).poly(tuft, "$tuft", smooth=True, **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 38 + dx, -62 + dx * 0.8
        ffx = 25 if far else -25
        hfx = 37 if far else -37
        part(r, f"arm_upper_{s}", (fx, -98))
        r.poly([[fx - 14, -106], [fx + 14, -108], [fx + 12, -72], [fx + 10, -44], [fx - 10, -44], [fx - 12, -72]],
               fill, smooth=True)
        r.draw("front").poly(seg((ffx, -90), (ffx, -46), 20, 19, ext=2), "$fur", smooth=True).draw()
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
        bk = 6 if far else 0
        thigh = [[hx + 20, -114], [hx + 14, -74], [hx + 10, -44], [hx - 10, -44], [hx - 16, -72],
                 [hx - 26 + bk, -96], [hx - 26 + bk, -112]]
        part(r, f"leg_upper_{s}", (hx, -100)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -80), (hfx, -44), 15, 14, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx, -46)).poly(seg((hx, -48), (hx + 1, -10), 20, 19, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((hfx, -44), (hfx, -10), 14, 14, ext=3), "$fur.shade", smooth=True).draw()
        hpad = [[hx - 10, 0], [hx - 10, -12], [hx + 12, -12], [hx + 14, 0]]
        part(r, f"foot_{s}", (hx + 1, -10)).poly(hpad, fill, smooth=True)
        r.ellipse(hx + 9, -3, 2.6, 2.2, "$nail", **NONE).ellipse(hx + 3, -3, 2.6, 2.2, "$nail", **NONE)
        r.draw("front").poly([[hfx - 8, 0], [hfx - 8, -11], [hfx + 8, -11], [hfx + 8, 0]], "$fur.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    front_view(r)
    return states(r, (-82, -60), None)


COLOURS = {
    "rounded": {"fur": "#9aa3ad", "ear": "#ff8fa3", "tusk": "#fff3dc", "nail": "#fff3dc", "tuft": "#4a4f5a",
                "eye": "#2b2118", "line": "#2a2f37"},
    "simple": {"fur": "#9aa3ad", "ear": "#ff9fb0", "tusk": "#fff3dc", "nail": "#fff3dc", "tuft": "#4a4f5a",
               "eye": "#2b2118", "line": "#4a5059"},
    "professional": {"fur": "#9b9ea3", "ear": "#8f9297", "inner": "#d9a5a8", "tusk": "#f2e8d2", "nail": "#e8dcc0",
                     "tuft": "#4a4f5a", "eye": "#262b33", "line": "#3e4146"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 300, "w": 372, "d": 232}, "simple": {"h": 300, "w": 360, "d": 236},
        "professional": {"h": 300, "w": 385, "d": 236}}


def _build_body(style: str) -> Rig:
    """One style of the elephant: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Elephant", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} grey elephant with big ears, a long trunk and cream tusks, "
                             "side view facing right; front view; walks, blinks, talks, raises its trunk "
                             "(state trumpet).")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "elephant"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"elephant-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
