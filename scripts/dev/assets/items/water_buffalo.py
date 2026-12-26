#!/usr/bin/env python3
"""The water buffalo in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/water_buffalo.py                        # every style: check sheets
    python scripts/dev/assets/items/water_buffalo.py --style simple --save  # check, save when clear

Asian water buffalo: dark slate-grey hide, heavy deep barrel with a level back, short sturdy legs with dark
hooves, head carried low and forward with a broad paler grey muzzle, big crescent horns sweeping back and up from
the poll (own parts horn_r / horn_l), ears out to the side under them, a thin tail to the hock with a dark tuft.
Front view: the head low over the chest, horns a wide crescent, forelegs apart, hind legs peeking out behind.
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

from outis_anim import Rig, even, ribbon, spline  # noqa: E402

META = dict(id="water_buffalo", name="water buffalo", emoji="1F403", group="animals_nature",
            subgroup="animal-mammal", tags=["water buffalo", "buffalo", "animal", "mammal", "farm", "cattle",
                                            "horns", "asia"],
            kind="creature", template="quadruped", plan="hoofed", drawn="side", main="fur", tier=2,
            aliases=["buffalo", "carabao"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "horn_l": ("head", 2), "horn_r": ("head", 7), "ear_l": ("head", 3), "ear_r": ("head", 8),
    "tail_1": ("hips", 1), "tail_2": ("tail_1", 1), "tail_3": ("tail_2", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
NO_STD = {"horn_r", "horn_l"}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "tail_3": -14, "ear_l": 5, "ear_r": 5, "horn_l": 5,
           "horn_r": 5, "neck": 1}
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


def horn_curve(ctrl, w0, w1, tip, curve=True):
    """One crescent horn: a tapered ribbon along its centre line (base -> tip). curve: a smooth Catmull-Rom line
    (rounded / professional), else the control corners as straight facets (simple)."""
    line = even(spline(ctrl, per=8, closed=False), 3, False) if curve else ctrl
    return ribbon(line, w0, w1, tip)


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


def horns(r, joint, side_ctrl, front_ctrl, w0, w1, tip, curve, far=(-3, -3), gloss=None):
    """horn_l (side: the far horn set back and up, shaded; front: the viewer's right one) and horn_r (side: the
    near horn; front: the viewer's left one, the animal's right). gloss(r, view) adds a light streak."""
    poly = (lambda pts, f: r.poly(even(pts, 2.5), f, smooth=True)) if curve else (lambda pts, f: r.poly(pts, f))
    part(r, "horn_l", (joint[0] + far[0], joint[1] + far[1]))
    poly(horn_curve(sh(side_ctrl, *far), w0, w1, tip, curve), "$horn.shade")
    r.draw("front")
    poly(horn_curve(mirror(front_ctrl), w0, w1, tip, curve), "$horn")
    r.draw()
    part(r, "horn_r", joint)
    poly(horn_curve(side_ctrl, w0, w1, tip, curve), "$horn")
    if gloss:
        gloss(r, "side")
    r.draw("front")
    poly(horn_curve(front_ctrl, w0, w1, tip, curve), "$horn")
    if gloss:
        gloss(r, "front")
    r.draw()


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-22, -70)).ellipse(-22, -72, 38, 27, "$fur").ellipse(0, -76, 30, 22, "$fur")
    r.draw("front").ellipse(0, -72, 34, 27, "$fur").draw()
    part(r, "chest", (18, -72)).ellipse(20, -72, 34, 28, "$fur")
    r.draw("front").ellipse(0, -64, 26, 22, "$fur").draw()
    part(r, "neck", (44, -80)).ellipse(48, -82, 15, 16, "$fur", rotate=-20)
    r.draw("front").draw()
    part(r, "head", (56, -86))
    r.ellipse(66, -88, 19, 18, "$fur")
    r.ellipse(82, -74, 14, 12, "$fur").ellipse(82, -74, 14, 12, "$muzzle", **NONE)
    r.ellipse(91, -77, 3, 2.6, "$nose", **NONE).ellipse(84, -79, 2.8, 2.4, "$nose", **NONE)
    r.line([[77, -66.5], [84, -65], [91, -67.5]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -90, 20, 19, "$fur")
    r.ellipse(0, -72, 16, 11, "$fur").ellipse(0, -72, 16, 11, "$muzzle", **NONE)
    for m in (1, -1):
        r.ellipse(m * 6, -74, 3, 2.6, "$nose", **NONE)
    r.line([[-5, -66], [0, -64.5], [5, -66]], "$line", 2.6)
    r.draw()
    eyes(r, 71, -94, (-8, 8), -94, lambda r_, x, y: RD.eye(r_, x, y, 3.6, 4.6),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.6))
    horns(r, (62, -102), [[67, -102], [54, -112], [40, -118], [28, -124], [21, -137]],
          [[-10, -104], [-24, -110], [-38, -116], [-48, -126], [-50, -138]], 12, 5, 2, True)
    part(r, "ear_l", (54, -96)).ellipse(44, -98, 10, 4.6, "$fur.shade", rotate=12)
    r.draw("front")
    r.ellipse(27, -94, 10, 5.5, "$fur", rotate=12).ellipse(28, -94, 6, 3, "$muzzle", rotate=12, **NONE)
    r.draw()
    part(r, "ear_r", (56, -94)).ellipse(46, -91, 11, 5.5, "$fur", rotate=14)
    r.ellipse(43, -90.5, 6, 2.8, "$muzzle", rotate=14, **NONE)
    r.draw("front")
    r.ellipse(-27, -94, 10, 5.5, "$fur", rotate=-12).ellipse(-28, -94, 6, 3, "$muzzle", rotate=-12, **NONE)
    r.draw()
    # tail: hangs from the top of the rump to the hock, three tapering pills and a dark pointed tuft
    part(r, "tail_1", (-56, -86)).capsule([-56, -86], [-62, -70], 4.2, 3.2, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-62, -70)).capsule([-62, -70], [-64, -52], 3.2, 2.4, "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-64, -52)).capsule([-64, -52], [-64, -40], 2.4, 2.1, "$fur")
    tuft = "M -64 -44 Q -61 -36 -62.5 -29 L -64 -21 L -65.5 -29 Q -67 -36 -64 -44 Z"
    r.path(tuft, "$fur").path(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    L = 7.5
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 32 + dx, -38 + dx
        ffx = 18 if far else -18
        part(r, f"arm_upper_{s}", (fx, -60)).capsule([fx, -60], [fx, -26], L + 1, L, fill)
        r.draw("front").capsule([ffx, -56], [ffx, -26], L, L, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -26)).capsule([fx, -26], [fx, -7], L, L - 0.5, fill)
        r.draw("front").capsule([ffx, -26], [ffx, -7], L, L - 0.5, "$fur").draw()
        part(r, f"hand_{s}", (fx, -6)).ellipse(fx + 2, -5, L + 2.5, 5, fill)
        r.ellipse(fx + 2, -5, L + 2.5, 5, hoof, **NONE)
        r.draw("front").ellipse(ffx, -5, L + 1, 5, "$fur").ellipse(ffx, -5, L + 1, 5, "$hoof", **NONE).draw()
        hfx = 27 if far else -27
        part(r, f"leg_upper_{s}", (hx, -64)).capsule([hx + 2, -64], [hx - 2, -28], L + 3, L, fill)
        r.draw("front").capsule([hfx, -50], [hfx, -26], L - 0.5, L - 1, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 2, -28)).capsule([hx - 2, -28], [hx, -7], L, L - 0.5, fill)
        r.draw("front").capsule([hfx, -26], [hfx, -7], L - 1, L - 1.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -6)).ellipse(hx + 2, -5, L + 2.5, 5, fill)
        r.ellipse(hx + 2, -5, L + 2.5, 5, hoof, **NONE)
        r.draw("front").ellipse(hfx, -5, L + 1, 4.5, "$fur.shade").ellipse(hfx, -5, L + 1, 4.5, "$hoof.shade",
                                                                            **NONE)
        r.draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block hooves, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[14, -102], [-28, -102], [-46, -105], [-62, -102], [-70, -95], [-72, -74], [-66, -58], [-52, -48],
            [-24, -45], [14, -45]]
    chest = [[-20, -102], [30, -102], [44, -105], [54, -99], [62, -86], [62, -64], [54, -50], [36, -44],
             [-20, -45]]
    part(r, "hips", (-24, -76)).poly(hips, "$fur")
    r.poly([[-70, -78], [-66, -58], [-52, -48], [-24, -45], [-22, -50], [-58, -55]], "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-30, -104], [30, -104], [40, -92], [43, -74], [38, -56], [28, -48], [-28, -48], [-38, -56],
              [-43, -74], [-40, -92]]
    r.poly(barrel, "$fur").poly([[43, -74], [38, -56], [28, -48], [12, -48], [40, -74]], "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (20, -76)).poly(chest, "$fur")
    r.poly([[62, -72], [62, -64], [54, -50], [36, -44], [10, -45], [10, -50], [38, -54]], "$fur.shade", **NONE)
    r.draw("front").draw()
    part(r, "neck", (50, -90)).poly([[36, -102], [60, -110], [74, -96], [64, -68], [48, -72]], "$fur")
    r.draw("front").draw()
    head = [[60, -112], [74, -114], [86, -106], [96, -96], [101, -86], [100, -76], [92, -70], [78, -72],
            [66, -82], [58, -98]]
    muz = [[88, -94], [97, -92], [101, -84], [100, -76], [92, -71], [84, -74], [84, -88]]
    part(r, "head", (64, -96)).poly(head, "$fur").poly(muz, "$muzzle", **NONE)
    r.poly([[94, -88], [99, -87], [99, -82], [94, -81]], "$nose", **NONE)
    r.line([[85, -75.5], [91, -74], [97, -76]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -118], [13, -118], [19, -110], [19, -96], [16, -88], [18, -80], [16, -66], [0, -63]])
    fm = sym([[0, -86], [14, -86], [16, -79], [14, -67], [0, -64.5]])
    r.poly(fh, "$fur").poly(fm, "$muzzle", **NONE)
    for m in (1, -1):
        r.poly(sh([[-2.5, -2.5], [2.5, -2.5], [2.5, 2.5], [-2.5, 2.5]], m * 7, -77), "$nose", **NONE)
    r.line([[-6, -69.5], [0, -68], [6, -69.5]], "$line", 2.4)
    r.draw()
    eyes(r, 75, -100, (-9, 9), -100, lambda r_, x, y: D._eye_plain(r_, x, y, 34),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 34))
    horns(r, (68, -110), [[73, -108], [58, -117], [42, -122], [28, -128], [22, -142]],
          [[-11, -114], [-26, -120], [-40, -128], [-48, -138], [-50, -148]], 12, 4, 4, False)
    ear = [[64, -104], [44, -104], [40, -97], [60, -94]]
    fear = [[17, -104], [36, -106], [39, -96], [17, -94]]
    fin = [[21, -102], [33, -104], [35, -98], [21, -96]]
    part(r, "ear_l", (62, -102)).poly(sh(ear, -2, -6), "$fur.shade")
    r.draw("front").poly(fear, "$fur").poly(fin, "$muzzle", **NONE).draw()
    part(r, "ear_r", (64, -100)).poly(ear, "$fur")
    r.poly([[58, -102], [47, -102], [45, -98], [56, -97]], "$muzzle", **NONE)
    r.draw("front").poly(mirror(fear), "$fur").poly(mirror(fin), "$muzzle", **NONE).draw()
    # tail: three tapered quads hanging from the rump to the hock, a dark pointed tuft
    part(r, "tail_1", (-66, -96)).poly(seg((-66, -96), (-74, -76), 9, 6.4, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-74, -76)).poly(seg((-74, -76), (-76, -54), 6.4, 5.2, ext=2), "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-76, -54)).poly(seg((-76, -54), (-76, -40), 5.2, 4.8, ext=2), "$fur")
    tuft = [[-78.4, -43], [-73.6, -43], [-73.4, -34], [-76, -21], [-78.6, -34]]
    r.poly(tuft, "$fur").poly(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -11, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 42 + dx, -50 + dx * 0.6
        fxf = 13 if far else -13
        part(r, f"arm_upper_{s}", (fx, -62)).poly(seg((fx, -64), (fx, -28), 18, 13, ext=8), fill)
        r.draw("front").poly(seg((fxf, -58), (fxf, -28), 13.5, 12, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -28)).poly(seg((fx, -28), (fx + 1, -8), 13, 11, ext=3), fill)
        r.draw("front").poly(seg((fxf, -28), (fxf, -8), 12, 11, ext=3), "$fur").draw()
        hf = [[fx - 6, 0], [fx - 6, -9], [fx + 7, -9], [fx + 8, 0]]
        part(r, f"hand_{s}", (fx + 1, -8)).poly([[fx - 6, 0], [fx - 4.6, -12], [fx + 6.6, -12], [fx + 8, 0]], fill)
        r.poly(hf, hoof, **NONE)
        fhf = [[fxf - 7, 0], [fxf - 6.5, -9], [fxf + 6.5, -9], [fxf + 7, 0]]
        r.draw("front").poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 29 if far else -29
        thigh = [[hx + 18, -96], [hx + 12, -58], [hx + 6, -30], [hx - 7, -30], [hx - 16, -60], [hx - 20, -90]]
        part(r, f"leg_upper_{s}", (hx, -78)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -54), (hfx, -28), 11.5, 10.5, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -30)).poly(seg((hx, -32), (hx + 1, -8), 13, 11, ext=3), fill)
        r.draw("front").poly(seg((hfx, -28), (hfx, -8), 10.5, 10, ext=3), "$fur.shade").draw()
        hh = [[hx - 5, 0], [hx - 5, -9], [hx + 8, -9], [hx + 9, 0]]
        part(r, f"foot_{s}", (hx + 1, -8)).poly([[hx - 5, 0], [hx - 4.6, -12], [hx + 6.6, -12], [hx + 9, 0]], fill)
        r.poly(hh, hoof, **NONE)
        fhh = [[hfx - 6, 0], [hfx - 5.5, -9], [hfx + 5.5, -9], [hfx + 6, 0]]
        r.draw("front").poly(fhh, "$fur.shade")
        r.poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real water-buffalo contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[10, -121.5], [-12, -122], [-30, -122], [-56, -122.5], [-78, -121], [-91, -116], [-98, -107],
            [-100, -96], [-94, -80], [-80, -64], [-56, -58], [-30, -55], [12, -55], [18, -80], [18, -108]]
    chest = [[-12, -108], [2, -120], [16, -122], [32, -123], [44, -124], [58, -118], [70, -100], [74, -84],
             [70, -66], [58, -58], [30, -54], [-12, -55], [-16, -80]]
    part(r, "hips", (-40, -90)).poly(hips, "$fur", smooth=True)
    r.poly([[-80, -64], [-56, -58], [-30, -55], [12, -55], [12, -64], [-30, -65], [-56, -68], [-76, -73]],
           "$fur.shade", smooth=True, **NONE)
    r.draw("front")
    barrel = [[-33, -122], [33, -122], [44, -106], [48, -88], [43, -68], [31, -60], [-31, -60], [-43, -68],
              [-48, -88], [-44, -106]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[48, -88], [43, -68], [31, -60], [16, -61], [37, -70], [45, -88]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "chest", (24, -92)).poly(chest, "$fur", smooth=True)
    r.poly([[-24, -55], [30, -54], [58, -58], [70, -66], [62, -66], [30, -64], [-24, -64]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    brisket = [[-22, -108], [22, -108], [27, -90], [24, -72], [16, -61], [-16, -61], [-24, -72], [-27, -90]]
    r.poly(brisket, "$fur", smooth=True)
    r.draw()
    neck = [[36, -123.5], [54, -124.5], [72, -124], [88, -120], [100, -106], [96, -92], [84, -80], [74, -70],
            [66, -66], [58, -88], [44, -112]]
    part(r, "neck", (66, -104)).poly(neck, "$fur", smooth=True)
    r.poly([[74, -76], [84, -82], [82, -74], [72, -68]], "$fur.shade", smooth=True, **NONE)
    r.draw("front").draw()
    head = [[88, -120], [100, -121], [114, -114], [126, -104], [136, -96], [142, -88], [140, -80], [132, -77],
            [118, -79], [104, -85], [94, -92], [85, -106]]
    muz = [[128, -100], [136, -95], [142, -88], [140, -80], [132, -77], [122, -80], [120, -91]]
    part(r, "head", (94, -106)).poly(head, "$fur", smooth=True).poly(muz, "$muzzle", smooth=True)
    r.poly([[106, -85], [118, -81], [130, -78], [118, -79.5], [104, -83]], "$fur.shade", smooth=True, **NONE)
    r.ellipse(136, -91, 2.6, 1.8, "$nose", rotate=-30, **NONE)
    r.ellipse(104, -113, 5, 1.8, "$fur.light", rotate=-25, **NONE)
    r.ellipse(129, -95, 3.6, 1.5, "$muzzle.light", rotate=30, **NONE)
    r.line([[138, -81.5], [132, -79.9], [125, -81.1]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -122], [12, -122], [17, -114], [17, -102], [13, -92], [12, -84], [0, -82]])
    fm = sym([[0, -93], [12, -93], [15, -87], [14, -81], [9, -76], [0, -75]])
    r.poly(fh, "$fur", smooth=True).poly(fm, "$muzzle", smooth=True)
    for m in (1, -1):
        r.ellipse(m * 6, -84.5, 2.6, 2, "$nose", rotate=m * 20, **NONE)
    r.ellipse(-7, -115, 4.6, 1.6, "$fur.light", rotate=-15, **NONE)
    r.ellipse(-5, -90, 3.6, 1.5, "$muzzle.light", rotate=-10, **NONE)
    r.line([[-6, -78.5], [0, -77.5], [6, -78.5]], "$line", 1.6)
    r.draw()
    eyes(r, 108, -104, (-9, 9), -105, lambda r_, x, y: D._eye_oval(r_, x, y, 44),
         lambda r_, x, y: D._blink(2)(r_, x, y, 40))

    def gloss(r_, view):
        if view == "side":
            r_.poly([[84, -133], [72, -138.5], [60, -142.5], [61, -140], [73, -135.5], [85, -130.5]], "$horn.light",
                    smooth=True, **NONE)
        else:
            r_.poly([[-18, -123], [-30, -129], [-42, -137], [-40, -134], [-29, -126.5], [-17, -120.5]],
                    "$horn.light", smooth=True, **NONE)
    horns(r, (94, -118), [[98, -121], [82, -132], [64, -139], [48, -145], [38, -158]],
          [[-11, -120], [-28, -128], [-44, -138], [-54, -150], [-56, -160]], 13, 3, 3, True,
          gloss=gloss)
    ear = [[86, -112], [74, -117], [62, -115], [66, -107], [84, -104]]
    fear = [[15, -112], [31, -116], [41, -110], [31, -102], [15, -102]]
    fin = [[19, -110], [31, -113], [36, -110], [30, -105], [19, -105]]
    part(r, "ear_l", (88, -112)).poly(sh(ear, -4, -4), "$fur.shade", smooth=True)
    r.draw("front").poly(fear, "$fur", smooth=True).poly(fin, "$muzzle", smooth=True, **NONE).draw()
    part(r, "ear_r", (90, -108)).poly(ear, "$fur", smooth=True)
    r.poly([[80, -112], [74, -114], [67, -113], [70, -109], [80, -107]], "$muzzle", smooth=True, **NONE)
    r.draw("front").poly(mirror(fear), "$fur", smooth=True).poly(mirror(fin), "$muzzle", smooth=True, **NONE)
    r.draw()
    # tail: thin, hangs close down the rump to the hock, three tapering pieces, a dark tuft
    part(r, "tail_1", (-95, -109)).poly(seg((-95, -109), (-101, -86), 8, 5.5, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-101, -86)).poly(seg((-101, -86), (-102, -60), 5.5, 4, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_3", (-102, -60)).poly(seg((-102, -60), (-102, -42), 4, 3, ext=2), "$fur", smooth=True)
    tuft = [[-103.5, -47], [-100.5, -47], [-100, -36], [-102, -23], [-104, -36]]
    r.poly(tuft, "$fur", smooth=True).poly(tuft, "$tuft", smooth=True, **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 50 + dx, -66 + dx * 0.8
        fxf = 16 if far else -16
        part(r, f"arm_upper_{s}", (fx, -92))
        r.poly([[fx - 13, -96], [fx + 13, -98], [fx + 9, -60], [fx + 6, -34], [fx - 6, -34], [fx - 10, -60]], fill,
               smooth=True)
        r.draw("front").poly(seg((fxf, -68), (fxf, -32), 15, 11.5, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -34)).poly(seg((fx, -36), (fx + 1, -10), 11, 9.5, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -34), (fxf, -10), 11.5, 10, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -10)).poly(seg((fx + 1, -12), (fx + 2, -7), 9.5, 10, ext=2), fill, smooth=True)
        hf = [[fx - 4.5, 0], [fx - 4.5, -8], [fx + 6.5, -8], [fx + 9.5, 0]]
        r.poly(hf, fill).poly(hf, hoof, **NONE)
        fhf = [[fxf - 6.5, 0], [fxf - 5.5, -8], [fxf + 5.5, -8], [fxf + 6.5, 0]]
        r.draw("front").poly(seg((fxf, -12), (fxf, -7), 9.5, 10, ext=2), "$fur", smooth=True).poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 33 if far else -33
        bk = 7 if far else 0
        thigh = [[hx + 22, -112], [hx + 14, -70], [hx + 6, -50], [hx + 4, -34], [hx - 8, -34], [hx - 12, -50],
                 [hx - 26 + bk * 0.6, -80], [hx - 30 + bk, -102]]
        part(r, f"leg_upper_{s}", (hx, -96)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -62), (hfx, -32), 11.5, 9.5, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 2, -36)).poly(seg((hx - 2, -38), (hx + 1, -10), 11, 9.5, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -32), (hfx, -10), 9.5, 8.5, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -10)).poly(seg((hx + 1, -12), (hx + 2, -7), 9.5, 10, ext=2), fill, smooth=True)
        hh = [[hx - 3.5, 0], [hx - 3.5, -8], [hx + 7.5, -8], [hx + 10.5, 0]]
        r.poly(hh, fill).poly(hh, hoof, **NONE)
        fhh = [[hfx - 5, 0], [hfx - 4, -8], [hfx + 4, -8], [hfx + 5, 0]]
        r.draw("front").poly(seg((hfx, -12), (hfx, -7), 8.5, 8.5, ext=2), "$fur.shade", smooth=True)
        r.poly(fhh, "$fur.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#7a8292", "muzzle": "#b8c0cc", "horn": "#a49c8e", "hoof": "#33373f", "tuft": "#2c3038",
                "nose": "#2c3038", "eye": "#1a1614", "line": "#1e222a"},
    "simple": {"fur": "#78808e", "muzzle": "#b4bcc8", "horn": "#a8a092", "hoof": "#33373f", "tuft": "#2e3239",
               "nose": "#2e3239", "eye": "#1a1614", "line": "#30343c"},
    "professional": {"fur": "#6a717e", "muzzle": "#9ea5af", "horn": "#8f887c", "hoof": "#2e3138",
                     "tuft": "#2a2d33", "nose": "#22252a", "eye": "#1d1714", "line": "#1c1f25"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 165, "w": 200, "d": 125}, "simple": {"h": 165, "w": 200, "d": 112},
        "professional": {"h": 165, "w": 255, "d": 110}}


def _build_body(style: str) -> Rig:
    """One style of the water buffalo: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Water buffalo", "quadruped", line={"colour": "$line", "width": LINE_W[style]},
            colours=dict(COLOURS[style]))
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} dark slate-grey water buffalo with big crescent horns swept "
                             "back and a broad grey muzzle, head carried low, side view facing right; front view; "
                             "walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "water_buffalo"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"water_buffalo-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
