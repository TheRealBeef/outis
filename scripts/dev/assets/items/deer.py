#!/usr/bin/env python3
"""The deer in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/deer.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/deer.py --style simple --save  # check, and save when the self-check is clear

White-tailed buck: slim reddish-brown body on long slender legs with small dark hooves, a long neck carrying
the head high, big ears out to the side, a cream muzzle band behind a dark nose, a short tail with a white
underside, branched antlers (own part `antlers`; variant antlers none = a doe). Hoofed plan, same quadruped
bone structure as the cow (horse / zebra / goat / ewe / camel retarget onto it).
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

from outis_anim import Rig, chord_split, even, ribbon, thick  # noqa: E402

META = dict(id="deer", name="deer", emoji="1F98C", group="animals_nature", subgroup="animal-mammal",
            tags=["deer", "animal", "mammal", "wild", "forest", "buck", "stag", "antlers"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=1,
            aliases=["stag", "buck", "doe", "reindeer"])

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


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-18, -72)).ellipse(-18, -73, 26, 19, "$fur").ellipse(-2, -76, 20, 16, "$fur")
    r.draw("front").ellipse(0, -75, 25, 20, "$fur").draw()
    part(r, "chest", (14, -74)).ellipse(15, -75, 25, 20, "$fur")
    r.draw("front").ellipse(0, -70, 20, 16, "$fur").draw()
    part(r, "neck", (28, -84)).capsule([28, -86], [40, -110], 10, 9, "$fur")
    r.draw("front").capsule([0, -84], [0, -104], 11, 10, "$fur").draw()
    part(r, "head", (42, -112))
    r.ellipse(45, -119, 21, 20, "$fur")
    r.ellipse(64, -106, 12, 10, "$fur").ellipse(64, -106, 12, 10, "$muzzle", **NONE)
    r.ellipse(73, -109, 4.2, 3.4, "$nose", **NONE)
    r.line([[62, -100], [67, -98.5], [72, -100.5]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -120, 21, 20, "$fur")
    r.ellipse(0, -102, 13, 10, "$fur").ellipse(0, -102, 13, 10, "$muzzle", **NONE)
    r.ellipse(0, -105, 5, 3.6, "$nose", **NONE)
    r.line([[-5, -97], [0, -95.5], [5, -97]], "$line", 2.6)
    r.draw()
    eyes(r, 52, -123, (-9, 9), -123, lambda r_, x, y: RD.eye(r_, x, y, 3.8, 4.8),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))

    def side(fill, dx, dy):
        r.capsule([46 + dx, -134 + dy], [52 + dx, -160 + dy], 3.6, 3, fill)
        r.capsule([48 + dx, -146 + dy], [34 + dx, -158 + dy], 3.2, 2.8, fill)

    def front(fill, m):
        r.capsule([m * 8, -134], [m * 18, -162], 3.6, 3, fill)
        r.capsule([m * 13, -148], [m * 30, -152], 3.2, 2.8, fill)
    antlers(r, (46, -136), side, front)
    part(r, "ear_l", (36, -132)).ellipse(32, -142, 12, 6, "$fur.shade", rotate=-55).draw("front")
    r.ellipse(-28, -130, 13, 6.5, "$fur", rotate=20).ellipse(-29, -130, 8, 3.4, "$inner", rotate=20, **NONE)
    r.draw()
    part(r, "ear_r", (36, -128)).ellipse(26, -136, 13, 6.5, "$fur", rotate=-30)
    r.ellipse(25, -136, 8, 3.4, "$inner", rotate=-30, **NONE)
    r.draw("front").ellipse(28, -130, 13, 6.5, "$fur", rotate=-20)
    r.ellipse(29, -130, 8, 3.4, "$inner", rotate=-20, **NONE).draw()
    part(r, "tail_1", (-40, -84)).capsule([-40, -84], [-50, -94], 5.5, 4.5, "$fur")
    r.ellipse(-50, -94, 4, 3.6, "$belly", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 24 + dx, -32 + dx
        ffx = 16 if far else -16
        part(r, f"arm_upper_{s}", (fx, -66)).capsule([fx, -66], [fx, -36], 7, 6.4, fill)
        r.draw("front").capsule([ffx, -62], [ffx, -36], 6.4, 6.2, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -36)).capsule([fx, -36], [fx, -8], 6.2, 6, fill)
        r.draw("front").capsule([ffx, -36], [ffx, -8], 6.2, 6, "$fur").draw()
        part(r, f"hand_{s}", (fx, -7)).ellipse(fx + 2, -5, 8, 5, fill)
        r.ellipse(fx + 2, -5, 8, 5, hoof, **NONE)
        r.draw("front").ellipse(ffx, -5, 7.5, 5, "$fur").ellipse(ffx, -5, 7.5, 5, "$hoof", **NONE).draw()
        hfx = 25 if far else -25
        part(r, f"leg_upper_{s}", (hx, -70)).capsule([hx + 2, -70], [hx - 2, -36], 9, 6.6, fill)
        r.draw("front").capsule([hfx, -54], [hfx, -36], 6, 5.8, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 2, -36)).capsule([hx - 2, -36], [hx, -8], 6.2, 6, fill)
        r.draw("front").capsule([hfx, -36], [hfx, -8], 5.8, 5.6, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -7)).ellipse(hx + 2, -5, 8, 5, fill)
        r.ellipse(hx + 2, -5, 8, 5, hoof, **NONE)
        r.draw("front").ellipse(hfx, -5, 7, 4.5, "$fur.shade").ellipse(hfx, -5, 7, 4.5, "$hoof.shade", **NONE)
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
    hips = [[8, -94], [-20, -96], [-36, -94], [-46, -87], [-49, -75], [-45, -62], [-34, -55], [-14, -53],
            [8, -54]]
    chest = [[-12, -94], [14, -94], [28, -91], [38, -82], [40, -70], [35, -59], [24, -53], [-12, -53]]
    part(r, "hips", (-18, -74)).poly(hips, "$fur")
    r.poly([[-40, -58], [-34, -55], [-14, -53], [6, -54], [6, -58], [-14, -57], [-32, -59]], "$belly", **NONE)
    chord(hips, (-50, -60), (8, -64), "$fur.shade")
    r.draw("front")
    barrel = [[-24, -94], [24, -94], [32, -84], [34, -70], [30, -58], [20, -53], [-20, -53], [-30, -58],
              [-34, -70], [-32, -84]]
    r.poly(barrel, "$fur")
    chord(barrel, (6, -50), (36, -86), "$fur.shade")
    r.draw()
    part(r, "chest", (14, -74)).poly(chest, "$fur")
    chord(chest, (-12, -56), (42, -78), "$fur.shade")
    r.draw("front").draw()
    part(r, "neck", (28, -86)).poly([[18, -92], [30, -112], [42, -120], [50, -108], [38, -84], [30, -72]], "$fur")
    r.draw("front").poly([[-10, -110], [10, -110], [13, -86], [-13, -86]], "$fur").draw()
    head = [[34, -128], [40, -138], [52, -141], [61, -134], [71, -122], [76, -112], [73, -103], [63, -100],
            [50, -104], [38, -110], [33, -118]]
    part(r, "head", (42, -116)).poly(head, "$fur")
    chord(head, (36, -102), (60, -112), "$fur.shade")
    r.poly([[62, -118], [70, -121], [75, -112], [72, -104], [63, -101], [58, -108]], "$muzzle", **NONE)
    r.poly([[71, -120], [75, -116], [75, -110], [70, -112]], "$nose", **NONE)
    r.line([[62, -104.5], [67, -103.5], [71, -105.5]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -141], [12, -141], [19, -133], [20, -121], [16, -110], [12, -100], [0, -97]])
    r.poly(fh, "$fur").poly(sym([[0, -112], [11, -112], [13, -104], [9, -99], [0, -98]]), "$muzzle", **NONE)
    r.poly(sym([[0, -111], [5, -111], [6, -106], [0, -104]]), "$nose", **NONE)
    r.line([[-5, -100.5], [0, -99.5], [5, -100.5]], "$line", 2.4)
    r.draw()
    eyes(r, 50, -124, (-9, 9), -124, lambda r_, x, y: D._eye_plain(r_, x, y, 34),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 34))

    def side(fill, dx, dy):
        r.poly(thick(sh([[46, -134], [48, -150], [57, -166]], dx, dy), 5.5, join="mitre", cap="butt"), fill)
        r.poly(thick(sh([[48, -148], [36, -160]], dx, dy), 5, join="mitre", cap="butt"), fill)

    def front(fill, m):
        r.poly(thick([[m * 8, -134], [m * 17, -152], [m * 20, -168]], 5.5, join="mitre", cap="butt"), fill)
        r.poly(thick([[m * 15, -148], [m * 31, -154]], 5, join="mitre", cap="butt"), fill)
    antlers(r, (46, -136), side, front)
    ear = [[40, -130], [28, -141], [17, -146], [21, -135], [35, -125]]
    fear = [[14, -132], [27, -140], [40, -140], [34, -130], [16, -126]]
    part(r, "ear_l", (38, -132)).poly(sh(ear, 7, -3), "$fur.shade").draw("front")
    r.poly(mirror(fear), "$fur").poly(mirror([[18, -131], [28, -136], [35, -136], [31, -131], [19, -129]]),
                                      "$inner", **NONE)
    r.draw()
    part(r, "ear_r", (38, -128)).poly(ear, "$fur")
    r.poly([[35, -130], [27, -137], [22, -140], [24, -135], [33, -128]], "$inner", **NONE)
    r.draw("front").poly(fear, "$fur").poly([[18, -131], [28, -136], [35, -136], [31, -131], [19, -129]],
                                            "$inner", **NONE)
    r.draw()
    part(r, "tail_1", (-44, -86)).poly(seg((-44, -86), (-54, -98), 10, 5, ext=3), "$fur")
    r.poly(seg((-47, -86), (-54, -96), 4, 2.5, ext=0), "$belly", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 26 + dx, -32 + dx
        fxf = 14 if far else -14
        part(r, f"arm_upper_{s}", (fx, -66)).poly(seg((fx, -66), (fx, -34), 13, 10, ext=8), fill)
        r.draw("front").poly(seg((fxf, -60), (fxf, -34), 11, 10, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -34)).poly(seg((fx, -34), (fx + 1, -9), 10, 9, ext=3), fill)
        r.draw("front").poly(seg((fxf, -34), (fxf, -9), 10, 9, ext=3), "$fur").draw()
        hf = [[fx - 4.5, 0], [fx - 4, -7], [fx + 6, -7], [fx + 7, 0]]
        part(r, f"hand_{s}", (fx + 1, -9)).poly([[fx - 4.5, 0], [fx - 3.5, -11], [fx + 5.5, -11], [fx + 7, 0]], fill)
        r.poly(hf, hoof, **NONE)
        fhf = [[fxf - 5.5, 0], [fxf - 5, -8], [fxf + 5, -8], [fxf + 5.5, 0]]
        r.draw("front").poly(fhf, "$fur").poly(fhf, "$hoof", **NONE).draw()
        hfx = 24 if far else -24
        thigh = [[hx + 14, -90], [hx + 10, -62], [hx + 4, -36], [hx - 6, -36], [hx - 14, -62], [hx - 15, -84]]
        part(r, f"leg_upper_{s}", (hx, -74)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -52), (hfx, -34), 10, 9, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 1, -36)).poly(seg((hx - 1, -38), (hx + 1, -9), 10, 9, ext=3), fill)
        r.draw("front").poly(seg((hfx, -34), (hfx, -9), 9, 8.5, ext=3), "$fur.shade").draw()
        hh = [[hx - 4.5, 0], [hx - 4, -7], [hx + 6, -7], [hx + 7, 0]]
        part(r, f"foot_{s}", (hx + 1, -9)).poly([[hx - 4.5, 0], [hx - 3.5, -11], [hx + 5.5, -11], [hx + 7, 0]], fill)
        r.poly(hh, hoof, **NONE)
        fhh = [[hfx - 5, 0], [hfx - 4.5, -8], [hfx + 4.5, -8], [hfx + 5, 0]]
        r.draw("front").poly(fhh, "$fur.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real white-tailed buck contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    S = dict(smooth=True)
    hips = [[14, -104], [-10, -105], [-34, -104], [-50, -100], [-60, -92], [-64, -80], [-60, -68], [-48, -62],
            [-26, -60], [14, -60], [18, -82]]
    chest = [[-10, -100], [4, -106], [22, -108], [34, -108], [44, -102], [52, -92], [55, -80], [51, -68],
             [42, -62], [20, -60], [-10, -60], [-14, -80]]
    part(r, "hips", (-30, -84)).poly(hips, "$fur", **S)
    r.poly([[-54, -65], [-40, -61.5], [-20, -61], [14, -61], [14, -66], [-20, -66], [-40, -67], [-52, -70]],
           "$belly", **S, **NONE)
    r.ellipse(-26, -100, 14, 2, "$fur.light", rotate=-2, **NONE)
    r.draw("front")
    barrel = [[-24, -104], [24, -104], [30, -94], [32, -80], [28, -68], [18, -62], [-18, -62], [-28, -68],
              [-32, -80], [-30, -94]]
    r.poly(barrel, "$fur", **S)
    r.poly([[32, -80], [28, -68], [18, -62], [8, -62], [24, -72], [29, -86]], "$fur.shade", **S, **NONE)
    r.draw()
    part(r, "chest", (24, -84)).poly(chest, "$fur", **S)
    r.poly([[55, -80], [51, -68], [42, -62], [20, -60], [4, -60], [4, -64], [22, -66], [44, -71]], "$fur.shade",
           **S, **NONE)
    r.draw("front").draw()
    neck = [[28, -106], [40, -114], [50, -126], [56, -140], [64, -146], [74, -142], [72, -128], [64, -112],
            [58, -96], [50, -80], [42, -88]]
    part(r, "neck", (42, -102)).poly(neck, "$fur", **S)
    r.poly([[66, -128], [71, -131], [69, -120], [63, -112], [62, -121]], "$belly", **S, **NONE)
    r.draw("front").poly([[-11, -128], [11, -128], [15, -102], [-15, -102]], "$fur", **S)
    r.poly(sym([[0, -122], [6, -122], [7, -114], [0, -111]]), "$belly", **S, **NONE)
    r.draw()
    head = [[60, -144], [64, -152], [74, -155], [84, -150], [92, -142], [100, -134], [103, -127], [99, -122],
            [90, -121], [80, -123], [70, -126], [62, -133]]
    part(r, "head", (66, -140)).poly(head, "$fur", **S)
    r.poly([[90, -132], [97, -134], [103, -127], [99, -122], [90, -121], [86, -125]], "$muzzle", **S)
    r.ellipse(100, -129, 3.2, 2.6, "$nose", **NONE)
    r.ellipse(72, -150, 6, 1.6, "$fur.light", rotate=-12, **NONE)
    r.poly([[66, -132], [80, -124], [90, -121], [78, -126.5]], "$fur.shade", **S, **NONE)
    r.line([[99, -123.4], [94, -123], [89, -124]], "$line", 1.6)
    r.draw("front")
    r.poly(sym([[0, -156], [11, -155], [16, -148], [17, -138], [13, -127], [9, -119], [0, -116]]), "$fur", **S)
    r.poly(sym([[0, -127], [8, -127], [10, -121], [6, -116.5], [0, -116]]), "$muzzle", **S)
    r.ellipse(0, -123, 5.5, 3.2, "$nose", **NONE)
    r.ellipse(-6, -150, 4.5, 1.4, "$fur.light", rotate=-8, **NONE)
    r.line([[-4, -118.5], [0, -118], [4, -118.5]], "$line", 1.6)
    r.draw()
    eyes(r, 80, -141, (-10, 10), -139, lambda r_, x, y: D._eye_oval(r_, x, y, 40),
         lambda r_, x, y: D._blink(2)(r_, x, y, 40))

    def rib(c, w0, w1, fill):
        r.poly(ribbon(even(c, 3, False), w0, w1, tip=2), fill, **S)

    def side(fill, dx, dy):
        rib(sh([[70, -150], [64, -162], [66, -172], [76, -178], [92, -179]], dx, dy), 5, 2.4, fill)
        rib(sh([[66, -170], [64, -181], [66, -192]], dx, dy), 3.6, 1.6, fill)
        rib(sh([[78, -177], [79, -188], [82, -197]], dx, dy), 3.4, 1.6, fill)
        rib(sh([[65, -160], [70, -165], [74, -168]], dx, dy), 3, 1.6, fill)

    def front(fill, m):
        rib([[m * 6, -152], [m * 16, -164], [m * 26, -176], [m * 30, -192]], 5, 2.4, fill)
        rib([[m * 17, -165], [m * 14, -178], [m * 15, -187]], 3.4, 1.6, fill)
        rib([[m * 25, -175], [m * 36, -183], [m * 42, -186]], 3.2, 1.6, fill)
    antlers(r, (70, -150), side, front, far=(-11, 2))
    ear = [[70, -149], [64, -158], [55, -167], [48, -170], [50, -162], [58, -152], [64, -146]]
    fear = [[14, -148], [26, -156], [40, -158], [34, -149], [16, -142]]
    fin = [[19, -149], [28, -154], [36, -155], [31, -150], [20, -146]]
    part(r, "ear_l", (64, -148)).poly(sh(ear, 6, -3), "$fur.shade", **S).draw("front")
    r.poly(mirror(fear), "$fur", **S).poly(mirror(fin), "$inner", **S).draw()
    part(r, "ear_r", (66, -146)).poly(ear, "$fur", **S)
    r.poly([[64, -152], [58, -159], [52, -165], [53, -161], [59, -154]], "$inner", **S)
    r.draw("front").poly(fear, "$fur", **S).poly(fin, "$inner", **S).draw()
    part(r, "tail_1", (-60, -96)).poly(seg((-60, -96), (-70, -88), 9, 5, ext=2), "$fur", **S)
    r.poly(seg((-62, -93), (-70, -87), 3.5, 2.5, ext=0), "$belly", **S)
    r.draw("front").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 38 + dx, -40 + dx * 0.8
        fxf = 10 if far else -10
        part(r, f"arm_upper_{s}", (fx, -88))
        r.poly([[fx - 11, -94], [fx + 11, -96], [fx + 7, -66], [fx + 3.5, -36], [fx - 3.5, -36], [fx - 7, -62]],
               fill, **S)
        r.draw("front").poly(seg((fxf, -70), (fxf, -36), 9, 7.5, ext=2), "$fur", **S).draw()
        part(r, f"arm_lower_{s}", (fx, -36)).poly(seg((fx, -38), (fx + 1, -9), 6, 5, ext=3), fill, **S)
        r.draw("front").poly(seg((fxf, -36), (fxf, -9), 7.5, 6, ext=3), "$fur", **S).draw()
        part(r, f"hand_{s}", (fx + 1, -9)).poly(seg((fx + 1, -11), (fx + 2, -6), 5, 5.5, ext=2), fill, **S)
        hf = [[fx - 2.5, 0], [fx - 2, -6.5], [fx + 4.5, -6.5], [fx + 7, 0]]
        r.poly(hf, fill).poly(hf, hoof, **NONE)
        fhf = [[fxf - 4, 0], [fxf - 3.5, -7], [fxf + 3.5, -7], [fxf + 4, 0]]
        r.draw("front").poly(seg((fxf, -11), (fxf, -6), 5.5, 6, ext=2), "$fur", **S).poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 20 if far else -20
        thigh = [[hx + 16, -102], [hx + 12, -74], [hx + 2, -52], [hx - 4, -36], [hx - 11, -36], [hx - 11, -52],
                 [hx - 20, -72], [hx - 21, -92]]
        part(r, f"leg_upper_{s}", (hx, -88)).poly(thigh, fill, **S)
        r.draw("front").poly(seg((hfx, -56), (hfx, -34), 7, 6, ext=2), "$fur.shade", **S).draw()
        part(r, f"leg_lower_{s}", (hx - 7, -37)).poly(seg((hx - 7, -39), (hx - 2, -9), 6.5, 5, ext=3), fill, **S)
        r.draw("front").poly(seg((hfx, -34), (hfx, -9), 6, 5, ext=3), "$fur.shade", **S).draw()
        part(r, f"foot_{s}", (hx - 2, -9)).poly(seg((hx - 2, -11), (hx - 1, -6), 5, 5.5, ext=2), fill, **S)
        hh = [[hx - 5.5, 0], [hx - 5, -6.5], [hx + 1.5, -6.5], [hx + 4, 0]]
        r.poly(hh, fill).poly(hh, hoof, **NONE)
        fhh = [[hfx - 3.5, 0], [hfx - 3, -7], [hfx + 3, -7], [hfx + 3.5, 0]]
        r.draw("front").poly(seg((hfx, -11), (hfx, -6), 5, 5.5, ext=2), "$fur.shade", **S)
        r.poly(fhh, "$fur.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#c9773a", "belly": "#fff3dc", "muzzle": "#fff3dc", "inner": "#fff3dc",
                "antler": "#f0d9a8", "hoof": "#5d4037", "nose": "#3b2416", "eye": "#2b2118", "line": "#4a2410"},
    "simple": {"fur": "#c98a4b", "belly": "#fff3dc", "muzzle": "#fff3dc", "inner": "#fff3dc",
               "antler": "#f2dcae", "hoof": "#5d4037", "nose": "#3b2416", "eye": "#2b2118", "line": "#7a4a22"},
    "professional": {"fur": "#a8673a", "belly": "#f8efdc", "muzzle": "#f8efdc", "inner": "#f8efdc",
                     "antler": "#d9c49a", "hoof": "#4a3428", "nose": "#2e2420", "eye": "#262b33",
                     "line": "#4a2c18"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 180, "w": 140, "d": 88}, "simple": {"h": 180, "w": 140, "d": 72},
        "professional": {"h": 180, "w": 160, "d": 80}}


def _build_body(style: str) -> Rig:
    """One style of the deer: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Deer", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.variant("antlers", "none", swaps={"antlers": "none", "antlers_far": "none"})
    r.data["description"] = (f"{style.capitalize()} reddish-brown deer (a buck with branched antlers; antlers none "
                             "= a doe), side view facing right; front view; walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "deer"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"deer-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
