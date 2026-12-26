#!/usr/bin/env python3
"""The wild boar in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/boar.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/boar.py --style simple --save  # check, and save when the self-check is clear

Wild boar: front-heavy wedge body (high shoulders, back sloping down to a smaller rump), a dark bristle mane along
the neck and shoulders, a long wedge head carried low ending in a flat snout disc, cream tusks curving up past the
snout, small upright pointed ears, slim legs on small dark hooves, a thin hanging tail with a dark tuft.
Body plan hoofed (same quadruped skeleton as pig / cow / horse, so hoofed motions retarget).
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

from outis_anim import Rig, clip, split_pieces  # noqa: E402

META = dict(id="boar", name="boar", emoji="1F417", group="animals_nature", subgroup="animal-mammal",
            tags=["boar", "wild boar", "animal", "mammal", "wild", "forest", "hog", "tusks"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=2, aliases=["wild boar", "wild pig"])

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


def crest(r, body, low_back, low_front):
    """The shoulder part of the bristle mane: the chest's top cut off along a line (low_back at x -40, low_front at
    x 70), stroke none, so it shares the body's rim (the nape part of the mane is the neck's stroked first shape)."""
    win = [[-40, -160], [70, -160], [70, low_front], [-40, low_back]]
    for pc in split_pieces(clip(body, win)):
        r.poly(pc, "$mane", **NONE)


def ellipse_pts(cx, cy, rx, ry, n=72):
    return [[cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)] for i in range(n)]


def tusk(r, pts, shape):
    """A tusk: a stroked fur copy (joins the silhouette where it pokes out) under the cream fill (stroke none)."""
    shape(pts, "$fur", {})
    shape(pts, "$tusk", NONE)


# ── rounded: overlapping blobs and pills (rounded pig / cow family) ───────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-24, -66)).ellipse(-28, -68, 31, 24, "$fur").ellipse(-4, -73, 30, 27, "$fur")
    r.draw("front").ellipse(0, -66, 26, 25, "$fur").draw()
    part(r, "chest", (22, -70)).ellipse(24, -77, 34, 32, "$fur")
    crest(r, ellipse_pts(24, -77, 34, 32), -86, -96)
    r.draw("front").ellipse(0, -60, 24, 22, "$fur").draw()
    mane = [[34, -110], [42, -112], [50, -107], [58, -98], [62, -88], [54, -84], [44, -94], [36, -100]]
    part(r, "neck", (50, -82)).poly(mane, "$mane", smooth=True)
    r.ellipse(54, -72, 12, 14, "$fur")
    r.draw("front").ellipse(0, -102, 21, 15, "$mane").draw()
    part(r, "head", (56, -80))
    r.ellipse(67, -76, 22, 21, "$fur")
    r.capsule([80, -68], [98, -60], 11, 9.5, "$fur")
    r.ellipse(102, -60, 5.5, 10, "$fur").ellipse(102, -60, 5.5, 10, "$snout", **NONE)
    r.ellipse(103, -58, 2.6, 3.8, "$nose", **NONE)

    def soft(pts, fill, kw):
        r.poly(pts, fill, smooth=True, **kw)
    tusk(r, [[86, -52], [91, -55], [95, -61], [97, -69], [96, -77], [93, -71], [90, -63], [85, -57]], soft)
    r.line([[76, -54], [83, -52], [88, -54]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -76, 23, 22, "$fur")
    r.ellipse(0, -62, 13, 10, "$fur").ellipse(0, -62, 13, 10, "$snout", **NONE)
    for m in (1, -1):
        r.ellipse(m * 4.8, -62, 2.7, 3.6, "$nose", **NONE)
    for m in (1, -1):
        tusk(r, [[m * 10, -55], [m * 15, -58], [m * 18, -65], [m * 18, -72], [m * 15, -67], [m * 11, -61]], soft)
    r.line([[-6, -49.5], [0, -48], [6, -49.5]], "$line", 2.6)
    r.draw()
    eyes(r, 70, -84, (-10, 10), -82, lambda r_, x, y: RD.eye(r_, x, y, 3.2, 4.2),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.2))
    E = [[54, -90], [55, -102], [60, -112], [66, -106], [67, -94]]
    EI = [[57.5, -95], [58.5, -102], [61, -107], [63.5, -102], [63.5, -96]]
    FE = [[10, -92], [14, -104], [22, -112], [28, -104], [24, -94]]
    FI = [[14, -96], [16.5, -103], [22, -107], [24.5, -102], [21, -97]]
    ears(r, E, sh(E, -8, 2), FE, EI, FI, (60, -92), (52, -90), soft)
    # tail: a thin tail hanging off the rump, two tapering pills and a dark tuft blob
    part(r, "tail_1", (-56, -80)).capsule([-56, -80], [-64, -70], 3.4, 2.9, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-64, -70)).capsule([-64, -70], [-66, -59], 2.9, 2.5, "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-66, -59)).ellipse(-66, -54, 4, 6.5, "$mane")
    r.draw("front").draw()
    L = 7.5
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 34 + dx, -32 + dx
        ffx = 18 if far else -18
        part(r, f"arm_upper_{s}", (fx, -54)).capsule([fx, -56], [fx, -32], L + 1.5, L, fill)
        r.draw("front").capsule([ffx, -46], [ffx, -32], L, L, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -32)).capsule([fx, -32], [fx, -7], L, L - 0.5, fill)
        r.draw("front").capsule([ffx, -32], [ffx, -7], L, L - 0.5, "$fur").draw()
        part(r, f"hand_{s}", (fx, -6)).ellipse(fx + 1.5, -5, L + 2, 5, fill)
        r.ellipse(fx + 1.5, -5, L + 2, 5, hoof, **NONE)
        r.draw("front").ellipse(ffx, -5, L + 1, 5, "$fur").ellipse(ffx, -5, L + 1, 5, "$hoof", **NONE).draw()
        hfx = 25 if far else -25
        part(r, f"leg_upper_{s}", (hx, -54)).capsule([hx + 2, -58], [hx, -32], L + 3, L, fill)
        r.draw("front").capsule([hfx, -42], [hfx, -30], L - 0.5, L - 1, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -32)).capsule([hx, -32], [hx, -7], L, L - 0.5, fill)
        r.draw("front").capsule([hfx, -30], [hfx, -7], L - 1, L - 1.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -6)).ellipse(hx + 1.5, -5, L + 2, 5, fill)
        r.ellipse(hx + 1.5, -5, L + 2, 5, hoof, **NONE)
        r.draw("front").ellipse(hfx, -5, L + 0.5, 4.5, "$fur.shade")
        r.ellipse(hfx, -5, L + 0.5, 4.5, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block hooves, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[10, -100], [-16, -98], [-40, -92], [-56, -82], [-62, -68], [-58, -54], [-46, -45], [-24, -42],
            [10, -42]]
    chest = [[-20, -100], [0, -108], [24, -112], [42, -106], [56, -94], [60, -76], [54, -56], [38, -44],
             [-20, -42]]
    part(r, "hips", (-22, -66)).poly(hips, "$fur")
    r.poly([[-62, -66], [-58, -54], [-46, -45], [-24, -42], [-22, -48], [-52, -52]], "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-24, -92], [24, -92], [34, -82], [38, -64], [34, -48], [24, -42], [-24, -42], [-34, -48],
              [-38, -64], [-34, -82]]
    r.poly(barrel, "$fur").poly([[38, -62], [34, -48], [24, -42], [10, -42], [34, -62]], "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (22, -70)).poly(chest, "$fur")
    crest(r, chest, -90, -100)
    r.poly([[60, -72], [54, -56], [38, -44], [10, -42], [10, -47], [48, -56]], "$fur.shade", **NONE)
    r.draw("front").draw()
    mane = [[34, -108], [40, -121], [44, -110], [50, -114], [54, -104], [62, -102], [60, -94], [66, -88],
            [56, -84], [44, -96], [36, -102]]
    part(r, "neck", (50, -80)).poly(mane, "$mane")
    r.poly([[48, -90], [60, -90], [64, -72], [52, -56], [42, -66]], "$fur")
    r.draw("front")
    r.poly([[-26, -98], [-18, -110], [-8, -106], [0, -116], [8, -106], [18, -110], [26, -98], [0, -92]], "$mane")
    r.draw()
    head = [[52, -96], [66, -98], [78, -91], [92, -80], [104, -72], [108, -68], [108, -52], [96, -48],
            [78, -46], [62, -52], [52, -72]]
    disc = [[103, -70], [108.5, -70], [108, -53], [103, -53]]
    part(r, "head", (58, -78)).poly(head, "$fur").poly(disc, "$snout", **NONE)
    r.poly([[103.2, -65], [108, -65], [108, -58.5], [103.2, -58.5]], "$nose", **NONE)
    r.poly([[108, -55], [108, -52], [96, -48], [78, -46], [62, -52], [60, -56], [78, -51.5], [96, -53]],
           "$fur.shade", **NONE)

    def flat(pts, fill, kw):
        r.poly(pts, fill, **kw)
    tusk(r, [[90, -50], [96, -54], [100, -62], [101, -80], [96, -68], [92, -60], [87, -55]], flat)
    r.line([[80, -51.5], [86, -50], [91, -52]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -100], [14, -100], [22, -92], [24, -78], [21, -62], [12, -54], [0, -52]])
    fd = sym([[0, -74], [12, -74], [13, -64], [11, -58], [0, -57]])
    r.poly(fh, "$fur").poly(fd, "$snout", **NONE)
    r.poly([[24, -76], [21, -62], [12, -54], [0, -52], [0, -55], [11, -57], [19, -64]], "$fur.shade", **NONE)
    for m in (1, -1):
        r.poly(sh([[-2.5, -3], [2.5, -3], [2.5, 3], [-2.5, 3]], m * 5.4, -66), "$nose", **NONE)
    for m in (1, -1):
        tusk(r, [[m * 11, -56], [m * 17, -60], [m * 20, -68], [m * 21, -80], [m * 16, -68], [m * 12, -62]], flat)
    r.line([[-6, -52.5], [0, -51], [6, -52.5]], "$line", 2.4)
    r.draw()
    eyes(r, 76, -86, (-10, 10), -84, lambda r_, x, y: D._eye_plain(r_, x, y, 36),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 36))
    E = [[56, -96], [58, -108], [63, -116], [70, -104], [68, -96]]
    EI = [[59.5, -100], [61, -107], [63.5, -111], [66.5, -103], [65, -99]]
    FE = [[10, -96], [12, -108], [20, -116], [28, -104], [24, -96]]
    FI = [[13.5, -100], [15, -107], [20, -111], [24.5, -103], [21.5, -99]]
    ears(r, E, sh(E, -9, 2), FE, EI, FI, (62, -96), (53, -94), flat)
    # tail: a thin tail hanging off the rump, two tapered quads and a dark faceted tuft
    part(r, "tail_1", (-58, -78)).poly(seg((-58, -78), (-65, -68), 6, 5, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-65, -68)).poly(seg((-65, -68), (-67, -58), 5, 4.2, ext=2), "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-67, -58)).poly([[-70, -60], [-64, -60], [-62.5, -52], [-67, -46], [-71.5, -52]], "$mane")
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 36 + dx, -36 + dx
        fxf = 15 if far else -15
        part(r, f"arm_upper_{s}", (fx, -54)).poly(seg((fx, -58), (fx, -32), 16, 12, ext=6), fill)
        r.draw("front").poly(seg((fxf, -48), (fxf, -32), 13, 12, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -32)).poly(seg((fx, -32), (fx + 1, -8), 12, 10, ext=3), fill)
        r.draw("front").poly(seg((fxf, -32), (fxf, -8), 12, 10.5, ext=3), "$fur").draw()
        hf = [[fx - 5.5, 0], [fx - 5.5, -7], [fx + 7, -7], [fx + 8, 0]]
        part(r, f"hand_{s}", (fx + 1, -8)).poly([[fx - 5.5, 0], [fx - 4.2, -11], [fx + 6.2, -11], [fx + 8, 0]],
                                                 fill)
        r.poly(hf, hoof, **NONE)
        fhf = [[fxf - 6.5, 0], [fxf - 6, -7], [fxf + 6, -7], [fxf + 6.5, 0]]
        r.draw("front").poly([[fxf - 6.5, 0], [fxf - 5.5, -11], [fxf + 5.5, -11], [fxf + 6.5, 0]], "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 22 if far else -22
        thigh = [[hx + 14, -70], [hx + 9, -46], [hx + 6, -30], [hx - 6, -30], [hx - 11, -48], [hx - 14, -64]]
        part(r, f"leg_upper_{s}", (hx, -54)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -44), (hfx, -30), 11, 10, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -32)).poly(seg((hx, -34), (hx + 1, -8), 12, 10, ext=3), fill)
        r.draw("front").poly(seg((hfx, -30), (hfx, -8), 10, 9.5, ext=3), "$fur.shade").draw()
        hh = [[hx - 5, 0], [hx - 5, -7], [hx + 7, -7], [hx + 8, 0]]
        part(r, f"foot_{s}", (hx + 1, -8)).poly([[hx - 5, 0], [hx - 4.2, -11], [hx + 6.2, -11], [hx + 8, 0]], fill)
        r.poly(hh, hoof, **NONE)
        fhh = [[hfx - 6, 0], [hfx - 5.5, -7], [hfx + 5.5, -7], [hfx + 6, 0]]
        r.draw("front").poly([[hfx - 6, 0], [hfx - 5, -11], [hfx + 5, -11], [hfx + 6, 0]], "$fur.shade")
        r.poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real boar contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[8, -98], [-16, -98], [-40, -94], [-60, -86], [-72, -74], [-74, -60], [-68, -50], [-52, -45],
            [-26, -43], [8, -43], [14, -70]]
    chest = [[-16, -98], [0, -106], [20, -110], [38, -106], [52, -96], [60, -82], [62, -66], [56, -53],
             [40, -45], [-16, -43], [-20, -70]]
    part(r, "hips", (-34, -66)).poly(hips, "$fur", smooth=True)
    r.poly([[-72, -58], [-68, -50], [-52, -45], [-26, -43], [10, -43], [10, -49], [-28, -50], [-56, -52]],
           "$fur.shade", smooth=True, **NONE)
    r.draw("front")
    barrel = [[-22, -94], [22, -94], [31, -82], [33, -66], [28, -50], [16, -43], [-16, -43], [-28, -50],
              [-33, -66], [-31, -82]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[33, -66], [28, -50], [16, -43], [8, -43], [25, -52], [30, -66]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "chest", (24, -70)).poly(chest, "$fur", smooth=True)
    crest(r, chest, -88, -98)
    r.poly([[-16, -43], [40, -45], [56, -53], [60, -60], [50, -55], [34, -51], [-16, -50]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    brisket = [[-17, -80], [17, -80], [21, -66], [19, -54], [12, -46], [-12, -46], [-19, -54], [-21, -66]]
    r.poly(brisket, "$fur", smooth=True)
    r.poly([[-19, -64], [19, -64], [20, -56], [11, -50], [-11, -50], [-20, -56]], "$fur.shade", smooth=True,
           **NONE)
    r.draw()
    mane = [[40, -106], [46, -117], [50, -110], [54, -106], [58, -98], [63, -91], [58, -88], [52, -95],
            [44, -100]]
    part(r, "neck", (58, -74)).poly(mane, "$mane", smooth=True)
    r.poly([[50, -88], [62, -88], [70, -78], [70, -66], [62, -58], [52, -56], [48, -66]], "$fur", smooth=True)
    r.draw("front")
    r.poly(sym([[0, -114], [9, -112], [17, -106], [21, -96], [12, -90], [0, -88]]), "$mane", smooth=True)
    r.draw()
    head = [[60, -90], [72, -92], [84, -86], [98, -76], [110, -68], [120, -62], [122, -56], [118, -51],
            [104, -49], [88, -48], [74, -50], [62, -60], [58, -76]]
    part(r, "head", (66, -74)).poly(head, "$fur", smooth=True)
    r.ellipse(119, -57, 3, 6.2, "$snout", rotate=-6)
    r.ellipse(119, -58, 1.45, 2.4, "$nose", rotate=-6, **NONE)
    r.poly([[118, -51], [104, -49], [88, -48], [74, -50], [70, -54], [88, -52.5], [104, -53]], "$fur.shade",
           smooth=True, **NONE)
    r.ellipse(76, -87, 6, 1.5, "$fur.light", rotate=-14, **NONE)

    def soft(pts, fill, kw):
        r.poly(pts, fill, smooth=True, **kw)
    tusk(r, [[103, -49], [108, -52], [111, -58], [112, -66], [110, -73], [108.5, -66], [106.5, -59], [101, -53]],
         soft)
    r.line([[98, -51], [92, -50.5], [86, -51.5]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -94], [12, -93], [19, -86], [20, -72], [17, -60], [10, -52], [0, -50]])
    r.poly(fh, "$fur", smooth=True)
    r.ellipse(0, -60, 9.5, 7, "$snout")
    for m in (1, -1):
        r.ellipse(m * 3.6, -60, 1.5, 2.4, "$nose", **NONE)
    r.poly([[20, -70], [17, -60], [10, -52], [0, -50], [0, -53], [9, -55], [15, -62]], "$fur.shade",
           smooth=True, **NONE)
    r.ellipse(-8, -88, 5, 1.4, "$fur.light", rotate=-10, **NONE)
    for m in (1, -1):
        tusk(r, [[m * 9, -54], [m * 13, -57], [m * 15.5, -63], [m * 16, -71], [m * 13.5, -64], [m * 10, -58.5]],
             soft)
    r.line([[-5, -51.8], [0, -51], [5, -51.8]], "$line", 1.6)
    r.draw()
    eyes(r, 84, -79, (-9, 9), -78, lambda r_, x, y: D._eye_oval(r_, x, y, 38),
         lambda r_, x, y: D._blink(2)(r_, x, y, 36))
    E = [[64, -86], [65, -98], [69, -108], [75, -104], [77, -92], [74, -86]]
    EI = [[67.5, -90], [68, -98], [70.5, -103], [73, -100], [73.5, -92]]
    FE = [[10, -90], [13, -101], [19, -109], [25, -103], [24, -92]]
    FI = [[13, -93], [15, -100], [19, -105], [22, -101], [21, -94]]
    ears(r, E, sh(E, -8, 2), FE, EI, FI, (70, -88), (62, -86), soft)
    # tail: a thin tail hanging off the rump, two tapering pieces and a dark tuft
    part(r, "tail_1", (-72, -76)).poly(seg((-72, -76), (-79, -66), 4.2, 3.2, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-79, -66)).poly(seg((-79, -66), (-81, -56), 3.2, 2.7, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_3", (-81, -56)).poly([[-83.5, -58], [-78.5, -58], [-77.5, -51], [-81, -45], [-84.5, -51]],
                                        "$mane", smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 40 + dx, -50 + dx * 0.8
        fxf = 15 if far else -15
        part(r, f"arm_upper_{s}", (fx, -56))
        r.poly([[fx - 11, -64], [fx + 11, -66], [fx + 6, -46], [fx + 4.5, -30], [fx - 4.5, -30], [fx - 7, -46]],
               fill, smooth=True)
        r.draw("front").poly(seg((fxf, -50), (fxf, -30), 12, 9.5, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -30)).poly(seg((fx, -32), (fx + 1, -9), 9, 7.5, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -30), (fxf, -9), 9.5, 8, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -9)).poly(seg((fx + 1, -11), (fx + 2, -6), 7.5, 8, ext=2), fill, smooth=True)
        hf = [[fx - 3.5, 0], [fx - 3.5, -7], [fx + 5.5, -7], [fx + 8.5, 0]]
        r.poly(hf, fill).poly(hf, hoof, **NONE)
        fhf = [[fxf - 5, 0], [fxf - 4.5, -7], [fxf + 4.5, -7], [fxf + 5, 0]]
        r.draw("front").poly(seg((fxf, -11), (fxf, -6), 8, 8.5, ext=2), "$fur", smooth=True).poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 17 if far else -17
        thigh = [[hx + 18, -76], [hx + 11, -52], [hx + 5, -40], [hx + 3.5, -30], [hx - 6.5, -30], [hx - 11, -42],
                 [hx - 20, -60], [hx - 21, -72]]
        part(r, f"leg_upper_{s}", (hx, -60)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -46), (hfx, -28), 10, 8, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 1, -32)).poly(seg((hx - 1, -34), (hx + 1, -9), 9, 7.5, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -28), (hfx, -9), 8, 7, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -9)).poly(seg((hx + 1, -11), (hx + 2, -6), 7.5, 8, ext=2), fill, smooth=True)
        hh = [[hx - 2.5, 0], [hx - 2.5, -7], [hx + 6.5, -7], [hx + 9.5, 0]]
        r.poly(hh, fill).poly(hh, hoof, **NONE)
        fhh = [[hfx - 4.5, 0], [hfx - 4, -7], [hfx + 4, -7], [hfx + 4.5, 0]]
        r.draw("front").poly(seg((hfx, -11), (hfx, -6), 7, 7, ext=2), "$fur.shade", smooth=True)
        r.poly(fhh, "$fur.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#a8693a", "mane": "#6e4428", "snout": "#d9a69c", "nose": "#5d3a2e", "inner": "#6e4428",
                "hoof": "#4a3a30", "tusk": "#fff3dc", "eye": "#2b2118", "line": "#4a2a14"},
    "simple": {"fur": "#a8693a", "mane": "#6e4428", "snout": "#d9a69c", "nose": "#5d3a2e", "inner": "#6e4428",
               "hoof": "#4a3a30", "tusk": "#fff3dc", "eye": "#2b2118", "line": "#6e4426"},
    "professional": {"fur": "#7d5a40", "mane": "#4f3828", "snout": "#c49a92", "nose": "#4a3028",
                     "inner": "#4f3828", "hoof": "#3e3430", "tusk": "#f8efdc", "eye": "#262b33", "line": "#3e2a1c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 100, "w": 145, "d": 55}, "simple": {"h": 100, "w": 150, "d": 55},
        "professional": {"h": 100, "w": 170, "d": 55}}


def _build_body(style: str) -> Rig:
    """One style of the boar: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Boar", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} wild boar with a dark bristle mane, cream tusks, a flat snout "
                             "and a tufted tail, side view facing right; front view; walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "boar"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"boar-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
