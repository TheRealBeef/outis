#!/usr/bin/env python3
"""The pig in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/pig.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/pig.py --style simple --save  # check, and save when the self-check is clear

Domestic pig: pink barrel body with a round rump and a slightly arched back, short legs on small dark hooves,
a big head carried low with a flat snout disc (two nostrils), pointed ears tipping forward, a thin curly tail.
Body plan hoofed (same quadruped skeleton as cow / horse / goat, so hoofed motions retarget).
Colour variants brown (ginger breeds) and black (black breeds) recolour the whole coat.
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

from outis_anim import Rig  # noqa: E402

META = dict(id="pig", name="pig", emoji="1F416", group="animals_nature", subgroup="animal-mammal",
            tags=["pig", "animal", "mammal", "farm", "hog", "swine"], kind="creature", template="quadruped",
            plan="hoofed", drawn="side", main="fur", tier=1, aliases=["hog", "swine"])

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
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "tail_3": -14, "ear_l": 5, "ear_r": 5, "neck": 1}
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


def ears(r, side_r, side_l, front_r, inner_r, inner_front, joint_r, joint_l, shape):
    """ear_l (far, shade, behind the head) + ear_r (near), each with a front drawing; shape(pts, fill, kw)."""
    part(r, "ear_l", joint_l)
    shape(side_l, "$fur.shade", {})
    r.draw("front")
    shape(mirror(front_r), "$fur", {})
    shape(mirror(inner_front), "$inner", NONE)
    r.draw()
    part(r, "ear_r", joint_r)
    shape(side_r, "$fur", {})
    shape(inner_r, "$inner", NONE)
    r.draw("front")
    shape(front_r, "$fur", {})
    shape(inner_front, "$inner", NONE)
    r.draw()


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-20, -60)).ellipse(-20, -61, 38, 29, "$fur").ellipse(0, -63, 30, 25, "$fur")
    r.draw("front").ellipse(0, -58, 30, 26, "$fur").draw()
    part(r, "chest", (18, -60)).ellipse(20, -60, 33, 28, "$fur")
    r.draw("front").ellipse(0, -52, 23, 20, "$fur").draw()
    part(r, "neck", (44, -66)).ellipse(46, -66, 14, 17, "$fur")
    r.draw("front").draw()
    part(r, "head", (52, -70))
    r.ellipse(60, -73, 23, 21, "$fur")
    r.capsule([74, -66], [86, -64], 11, 10, "$fur")
    r.ellipse(90, -64, 5.5, 10.5, "$fur").ellipse(90, -64, 5.5, 10.5, "$snout", **NONE)
    r.ellipse(91, -62, 2.2, 3.6, "$nose", **NONE)
    r.line([[75, -55.5], [81, -54], [87, -56]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -70, 24, 22, "$fur")
    r.ellipse(0, -60, 13, 9.5, "$fur").ellipse(0, -60, 13, 9.5, "$snout", **NONE)
    for m in (1, -1):
        r.ellipse(m * 4.8, -60, 2.3, 3.4, "$nose", **NONE)
    r.line([[-6, -47.5], [0, -46], [6, -47.5]], "$line", 2.6)
    r.draw()
    eyes(r, 68, -80, (-10, 10), -76, lambda r_, x, y: RD.eye(r_, x, y, 3.4, 4.4),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.4))
    E = [[44, -86], [47, -98], [56, -105], [67, -104], [64, -96], [58, -88]]
    EI = [[50, -91], [53, -98], [59, -101], [62, -98], [57, -92]]
    FE = [[7, -86], [14, -97], [27, -104], [37, -100], [30, -91], [19, -84]]
    FI = [[13, -91], [18, -97], [27, -100], [30, -96], [21, -90]]

    def shape(pts, fill, kw):
        r.poly(pts, fill, smooth=True, **kw)
    ears(r, E, sh(E, -9, 3), FE, EI, FI, (54, -88), (46, -86), shape)
    part(r, "tail_1", (-54, -70)).capsule([-54, -70], [-63, -76], 3.4, 2.9, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-63, -76)).capsule([-63, -76], [-63, -86], 2.9, 2.5, "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-63, -86)).capsule([-63, -86], [-56, -87], 2.5, 2.3, "$fur")
    r.draw("front").draw()
    L = 7.5
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 32 + dx, -36 + dx
        ffx = 16 if far else -16
        part(r, f"arm_upper_{s}", (fx, -48)).capsule([fx, -50], [fx, -30], L + 1, L, fill)
        r.draw("front").capsule([ffx, -44], [ffx, -30], L, L, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -30)).capsule([fx, -30], [fx, -7], L, L - 0.5, fill)
        r.draw("front").capsule([ffx, -30], [ffx, -7], L, L - 0.5, "$fur").draw()
        part(r, f"hand_{s}", (fx, -6)).ellipse(fx + 1.5, -5, L + 2, 5, fill)
        r.ellipse(fx + 1.5, -5, L + 2, 5, hoof, **NONE)
        r.draw("front").ellipse(ffx, -5, L + 1, 5, "$fur").ellipse(ffx, -5, L + 1, 5, "$hoof", **NONE).draw()
        hfx = 22 if far else -22
        part(r, f"leg_upper_{s}", (hx, -50)).capsule([hx + 2, -52], [hx, -30], L + 3, L, fill)
        r.draw("front").capsule([hfx, -40], [hfx, -28], L - 0.5, L - 1, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -30)).capsule([hx, -30], [hx, -7], L, L - 0.5, fill)
        r.draw("front").capsule([hfx, -28], [hfx, -7], L - 1, L - 1.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -6)).ellipse(hx + 1.5, -5, L + 2, 5, fill)
        r.ellipse(hx + 1.5, -5, L + 2, 5, hoof, **NONE)
        r.draw("front").ellipse(hfx, -5, L + 0.5, 4.5, "$fur.shade")
        r.ellipse(hfx, -5, L + 0.5, 4.5, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block hooves, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[14, -94], [-22, -96], [-46, -93], [-62, -84], [-68, -68], [-64, -50], [-52, -39], [-26, -35],
            [14, -34]]
    chest = [[-20, -96], [18, -94], [38, -89], [50, -79], [54, -62], [48, -45], [32, -36], [-20, -34]]
    part(r, "hips", (-22, -62)).poly(hips, "$fur")
    r.poly([[-68, -66], [-64, -50], [-52, -39], [-26, -35], [-24, -41], [-56, -47]], "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-24, -94], [24, -94], [34, -84], [38, -64], [34, -44], [24, -36], [-24, -36], [-34, -44],
              [-38, -64], [-34, -84]]
    r.poly(barrel, "$fur").poly([[38, -62], [34, -44], [24, -36], [10, -36], [34, -62]], "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (18, -62)).poly(chest, "$fur")
    r.poly([[54, -60], [48, -45], [32, -36], [10, -35], [10, -40], [44, -47]], "$fur.shade", **NONE)
    r.draw("front").draw()
    part(r, "neck", (46, -68)).poly([[36, -88], [56, -90], [64, -62], [50, -46], [38, -58]], "$fur")
    r.draw("front").draw()
    head = [[52, -98], [66, -100], [78, -92], [88, -82], [100, -78], [102, -70], [101, -58], [90, -54], [72, -52],
            [58, -58], [50, -74]]
    disc = [[96, -77], [101.5, -77], [101, -58], [96, -58]]
    part(r, "head", (58, -74)).poly(head, "$fur").poly(disc, "$snout", **NONE)
    r.poly([[96.2, -71.5], [101, -71.5], [101, -65], [96.2, -65]], "$nose", **NONE)
    r.poly([[101, -60], [101, -58], [90, -54], [72, -52], [58, -58], [56, -62], [74, -58], [92, -59]],
           "$fur.shade", **NONE)
    r.line([[84, -58.5], [90, -57], [95, -59]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -98], [14, -98], [22, -90], [24, -76], [21, -60], [12, -52], [0, -50]])
    fd = sym([[0, -72], [12, -72], [13, -62], [11, -56], [0, -55]])
    r.poly(fh, "$fur").poly(fd, "$snout", **NONE)
    r.poly([[24, -74], [21, -60], [12, -52], [0, -50], [0, -53], [11, -55], [19, -62]], "$fur.shade", **NONE)
    for m in (1, -1):
        r.poly(sh([[-2.5, -3], [2.5, -3], [2.5, 3], [-2.5, 3]], m * 5.4, -64), "$nose", **NONE)
    r.line([[-6, -50.5], [0, -49], [6, -50.5]], "$line", 2.4)
    r.draw()
    eyes(r, 74, -84, (-10, 10), -80, lambda r_, x, y: D._eye_plain(r_, x, y, 36),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 36))
    E = [[54, -94], [57, -108], [66, -114], [78, -112], [68, -98]]
    EI = [[59, -100], [61, -107], [66, -110], [71, -109], [65, -101]]
    FE = [[8, -94], [12, -106], [24, -114], [34, -110], [26, -94]]
    FI = [[13, -99], [16, -105], [24, -109], [28, -106], [22, -98]]

    def shape(pts, fill, kw):
        r.poly(pts, fill, **kw)
    ears(r, E, sh(E, -10, 3), FE, EI, FI, (62, -96), (52, -93), shape)
    part(r, "tail_1", (-64, -76)).poly(seg((-64, -76), (-73, -82), 6.4, 5, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-73, -82)).poly(seg((-73, -82), (-73, -93), 5, 4.2, ext=2), "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-73, -93)).poly(seg((-73, -93), (-65, -95), 4.2, 3.6, ext=2), "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 34 + dx, -42 + dx
        fxf = 15 if far else -15
        part(r, f"arm_upper_{s}", (fx, -50)).poly(seg((fx, -52), (fx, -30), 16, 12.5, ext=6), fill)
        r.draw("front").poly(seg((fxf, -46), (fxf, -30), 13, 12, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -30)).poly(seg((fx, -30), (fx + 1, -8), 12.5, 10.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -30), (fxf, -8), 12, 10.5, ext=3), "$fur").draw()
        hf = [[fx - 5.5, 0], [fx - 5.5, -7], [fx + 7, -7], [fx + 8, 0]]
        part(r, f"hand_{s}", (fx + 1, -8)).poly([[fx - 5.5, 0], [fx - 4.2, -11], [fx + 6.2, -11], [fx + 8, 0]],
                                                 fill)
        r.poly(hf, hoof, **NONE)
        fhf = [[fxf - 6.5, 0], [fxf - 6, -7], [fxf + 6, -7], [fxf + 6.5, 0]]
        r.draw("front").poly([[fxf - 6.5, 0], [fxf - 5.5, -11], [fxf + 5.5, -11], [fxf + 6.5, 0]], "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 22 if far else -22
        thigh = [[hx + 16, -64], [hx + 10, -42], [hx + 6, -28], [hx - 6, -28], [hx - 12, -44], [hx - 16, -60]]
        part(r, f"leg_upper_{s}", (hx, -50)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -42), (hfx, -28), 11, 10, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -30)).poly(seg((hx, -32), (hx + 1, -8), 12, 10.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -28), (hfx, -8), 10, 9.5, ext=3), "$fur.shade").draw()
        hh = [[hx - 5, 0], [hx - 5, -7], [hx + 7, -7], [hx + 8, 0]]
        part(r, f"foot_{s}", (hx + 1, -8)).poly([[hx - 5, 0], [hx - 4.2, -11], [hx + 6.2, -11], [hx + 8, 0]], fill)
        r.poly(hh, hoof, **NONE)
        fhh = [[hfx - 6, 0], [hfx - 5.5, -7], [hfx + 5.5, -7], [hfx + 6, 0]]
        r.draw("front").poly([[hfx - 6, 0], [hfx - 5, -11], [hfx + 5, -11], [hfx + 6, 0]], "$fur.shade")
        r.poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real pig contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[10, -95], [-18, -97], [-44, -96], [-62, -90], [-74, -78], [-78, -62], [-74, -48], [-62, -38],
            [-36, -33], [10, -32], [16, -60], [16, -86]]
    chest = [[-14, -90], [0, -95], [20, -95], [38, -91], [52, -83], [60, -70], [61, -54], [54, -42], [36, -34],
             [-14, -32], [-18, -60]]
    part(r, "hips", (-34, -62)).poly(hips, "$fur", smooth=True)
    r.poly([[-74, -48], [-62, -38], [-36, -33], [12, -32], [12, -39], [-36, -41], [-62, -45], [-72, -55]],
           "$fur.shade", smooth=True, **NONE)
    r.ellipse(-40, -90, 12, 2.2, "$fur.light", rotate=-3, **NONE)
    r.draw("front")
    barrel = [[-22, -92], [22, -92], [30, -80], [32, -64], [27, -46], [16, -38], [-16, -38], [-27, -46],
              [-32, -64], [-30, -80]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[32, -64], [27, -46], [16, -38], [8, -38], [24, -48], [29, -64]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "chest", (22, -62)).poly(chest, "$fur", smooth=True)
    r.poly([[-14, -32], [36, -34], [54, -42], [58, -50], [50, -46], [34, -41], [-14, -40]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    brisket = [[-20, -76], [20, -76], [25, -62], [22, -48], [14, -40], [-14, -40], [-22, -48], [-25, -62]]
    r.poly(brisket, "$fur", smooth=True)
    r.poly([[-22, -64], [22, -64], [23, -54], [12, -46], [-12, -46], [-23, -54]], "$fur.shade", smooth=True,
           **NONE)
    r.draw()
    neck = [[40, -90], [56, -90], [68, -78], [72, -60], [66, -46], [54, -42], [46, -60]]
    part(r, "neck", (58, -68)).poly(neck, "$fur", smooth=True)
    r.poly([[66, -50], [70, -58], [70, -50], [62, -44]], "$fur.shade", smooth=True, **NONE)
    r.draw("front").draw()
    head = [[60, -88], [72, -89], [84, -84], [96, -76], [107, -70], [113, -66], [114, -58], [110, -53],
            [98, -50], [84, -48], [70, -50], [60, -58], [57, -74]]
    part(r, "head", (66, -72)).poly(head, "$fur", smooth=True)
    r.ellipse(110.5, -60, 3.4, 7.2, "$snout", rotate=-6)
    r.ellipse(110.5, -61.5, 1.3, 2.4, "$nose", rotate=-6, **NONE)
    r.poly([[110, -53], [98, -50], [84, -48], [70, -50], [66, -54], [84, -53], [100, -54]], "$fur.shade",
           smooth=True, **NONE)
    r.ellipse(76, -84, 6, 1.6, "$fur.light", rotate=-14, **NONE)
    r.line([[106, -52.5], [98, -51.5], [90, -53]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -92], [13, -91], [20, -84], [21, -70], [18, -58], [11, -50], [0, -48]])
    r.poly(fh, "$fur", smooth=True)
    r.ellipse(0, -60, 10.5, 7.5, "$snout")
    for m in (1, -1):
        r.ellipse(m * 3.8, -60, 1.6, 2.6, "$nose", **NONE)
    r.poly([[21, -68], [18, -58], [11, -50], [0, -48], [0, -51], [10, -53], [16, -60]], "$fur.shade",
           smooth=True, **NONE)
    r.ellipse(-8, -86, 5, 1.5, "$fur.light", rotate=-10, **NONE)
    r.line([[-5, -49.8], [0, -49], [5, -49.8]], "$line", 1.6)
    r.draw()
    eyes(r, 84, -76, (-10, 10), -76, lambda r_, x, y: D._eye_oval(r_, x, y, 40),
         lambda r_, x, y: D._blink(2)(r_, x, y, 38))
    E = [[64, -86], [66, -98], [72, -108], [82, -112], [84, -104], [78, -90]]
    EI = [[69, -90], [70, -99], [75, -106], [80, -106], [76, -92]]
    FE = [[10, -88], [16, -99], [27, -107], [35, -106], [30, -96], [20, -88]]
    FI = [[14, -92], [19, -100], [27, -104], [30, -100], [21, -92]]

    def shape(pts, fill, kw):
        r.poly(pts, fill, smooth=True, **kw)
    ears(r, E, sh(E, -8, 3), FE, EI, FI, (72, -88), (64, -86), shape)
    part(r, "tail_1", (-76, -72)).poly(seg((-76, -72), (-84, -78), 4.2, 3.2, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-84, -78)).poly(seg((-84, -78), (-85, -88), 3.2, 2.7, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_3", (-85, -88)).poly(seg((-85, -88), (-78, -90), 2.7, 2.2, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 40 + dx, -50 + dx * 0.8
        fxf = 12 if far else -12
        part(r, f"arm_upper_{s}", (fx, -54))
        r.poly([[fx - 11, -60], [fx + 11, -62], [fx + 7, -42], [fx + 5, -28], [fx - 5, -28], [fx - 8, -42]], fill,
               smooth=True)
        r.draw("front").poly(seg((fxf, -48), (fxf, -28), 13, 10.5, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -28)).poly(seg((fx, -30), (fx + 1, -9), 10, 8.5, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -28), (fxf, -9), 10.5, 9, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -9)).poly(seg((fx + 1, -11), (fx + 2, -6), 8.5, 9, ext=2), fill, smooth=True)
        hf = [[fx - 4, 0], [fx - 4, -7], [fx + 6, -7], [fx + 9, 0]]
        r.poly(hf, fill).poly(hf, hoof, **NONE)
        fhf = [[fxf - 5.5, 0], [fxf - 5, -7], [fxf + 5, -7], [fxf + 5.5, 0]]
        r.draw("front").poly(seg((fxf, -11), (fxf, -6), 9, 9.5, ext=2), "$fur", smooth=True).poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 20 if far else -20
        thigh = [[hx + 20, -76], [hx + 12, -50], [hx + 6, -38], [hx + 4, -28], [hx - 7, -28], [hx - 12, -40],
                 [hx - 22, -58], [hx - 24, -72]]
        part(r, f"leg_upper_{s}", (hx, -60)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -44), (hfx, -26), 11, 9, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 1, -30)).poly(seg((hx - 1, -32), (hx + 1, -9), 10, 8.5, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -26), (hfx, -9), 9, 8, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -9)).poly(seg((hx + 1, -11), (hx + 2, -6), 8.5, 9, ext=2), fill, smooth=True)
        hh = [[hx - 3, 0], [hx - 3, -7], [hx + 7, -7], [hx + 10, 0]]
        r.poly(hh, fill).poly(hh, hoof, **NONE)
        fhh = [[hfx - 5, 0], [hfx - 4, -7], [hfx + 4, -7], [hfx + 5, 0]]
        r.draw("front").poly(seg((hfx, -11), (hfx, -6), 8, 8, ext=2), "$fur.shade", smooth=True)
        r.poly(fhh, "$fur.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#ff8fa3", "snout": "#ffc8d3", "inner": "#e8587a", "hoof": "#8a4b5a", "nose": "#8a3048",
                "eye": "#2b2118", "line": "#6a1a2c"},
    "simple": {"fur": "#ff8fa3", "snout": "#ffc8d3", "inner": "#e8607e", "hoof": "#8a4b5a", "nose": "#8a3048",
               "eye": "#2b2118", "line": "#9a3550"},
    "professional": {"fur": "#dc8a9a", "snout": "#f0b8c2", "inner": "#c06478", "hoof": "#6e4a50",
                     "nose": "#6a2a38", "eye": "#262b33", "line": "#5a2f3a"},
}
BROWN = {
    "rounded": {"fur": "#c97a45", "snout": "#ffc8a8", "inner": "#a8552a", "line": "#4a2410"},
    "simple": {"fur": "#c97a45", "snout": "#ffc8a8", "inner": "#a8552a", "line": "#7a4220"},
    "professional": {"fur": "#a8673e", "snout": "#e0a888", "inner": "#86492a", "line": "#45281a"},
}
BLACK = {
    "rounded": {"fur": "#5a5560", "snout": "#ff9fb2", "inner": "#3e3a44", "hoof": "#8a8a90", "line": "#2b2830"},
    "simple": {"fur": "#5a5560", "snout": "#ff9fb2", "inner": "#3e3a44", "hoof": "#8a8a90", "line": "#36323a"},
    "professional": {"fur": "#58545c", "snout": "#e8a0ad", "inner": "#3e3a44", "hoof": "#8a8a90",
                     "line": "#2a282e"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 95, "w": 135, "d": 55}, "simple": {"h": 95, "w": 140, "d": 55},
        "professional": {"h": 95, "w": 175, "d": 55}}


def _build_body(style: str) -> Rig:
    """One style of the pig: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Pig", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.variant("colour", "pink", colours={})
    r.variant("colour", "brown", colours=BROWN[style])
    r.variant("colour", "black", colours=BLACK[style])
    r.data["description"] = (f"{style.capitalize()} pink pig with a flat snout, pointed ears and a curly tail, "
                             "side view facing right; front view; walks, blinks, talks; colour pink / brown / black.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "pig"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"pig-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
