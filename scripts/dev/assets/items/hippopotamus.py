#!/usr/bin/env python3
"""The hippopotamus in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/pig.py / crocodile.py. Only the skeleton (part ids, parents, z), joint names, states and metadata are
shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional
real-ratio contours).

    python scripts/dev/assets/items/hippopotamus.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/hippopotamus.py --style simple --save  # check, and save when the self-check is clear

Hippopotamus (quadruped template, heavy plan): a huge grey-purple barrel on short pillar legs, a big head carried
low with a broad boxy muzzle, nostril bumps on top of the muzzle, eyes on bumps high on the skull, small round
ears, a short flat tail with a dark tuft. A hinged lower jaw (part jaw, under the head): states closed / open (the
famous yawn: the jaw drops, the pink mouth and the lower tusks show; at rest the mouth inside sits hidden under
the muzzle). Front view: the wide muzzle towards the viewer under the eye bumps, forelegs apart, hind legs behind.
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

from outis_anim import Rig, in_px  # noqa: E402

META = dict(id="hippopotamus", name="hippopotamus", emoji="1F99B", group="animals_nature",
            subgroup="animal-mammal", tags=["hippopotamus", "hippo", "animal", "mammal", "wild", "safari", "river"],
            kind="creature", template="quadruped", plan="heavy", drawn="side", main="fur", tier=2,
            aliases=["hippo"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 7), "jaw": ("head", 5),
    "eye_r": ("head", 9), "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", 1),
    "tail_2": ("tail_1", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"head": 30, "jaw": 29, "eye_r": 32, "ear_l": 26, "ear_r": 26, "neck": 1,
           "arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}
JAW_OPEN = {}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z)


def front_view(r):
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_Z[p["id"]]} if p["id"] in FRONT_Z else {})}
    return r.view("front", pose)


def sym(half, cx=0.0):
    """A symmetric outline from its right half (top to bottom, x >= cx)."""
    return [[x, y] for x, y in half] + [[2 * cx - x, y] for x, y in reversed(half)]


def mirror(pts, cx=0.0):
    return [[2 * cx - x, y] for x, y in pts]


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
    if inner_r:
        shape(inner_r, "$inner", NONE)
    r.draw("front")
    shape(front_r, "$fur", {})
    shape(inner_front, "$inner", NONE)
    r.draw()


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    sm = {"smooth": True}
    part(r, "hips", (-24, -60)).ellipse(-26, -61, 36, 31, "$fur").ellipse(-2, -63, 32, 31, "$fur")
    r.draw("front").ellipse(0, -60, 30, 27, "$fur").draw()
    part(r, "chest", (22, -60)).ellipse(22, -61, 31, 30, "$fur")
    r.draw("front").ellipse(0, -52, 24, 19, "$fur").draw()
    part(r, "neck", (46, -64)).ellipse(46, -63, 14, 21, "$fur")
    r.draw("front").draw()
    part(r, "head", (54, -68))
    r.ellipse(60, -73, 19, 18, "$fur")
    r.ellipse(84, -66, 19, 16, "$fur")
    r.ellipse(98, -64, 13, 15, "$fur")
    r.circle(62, -88, 8, "$fur")
    r.ellipse(100, -78, 7.5, 5.5, "$fur")
    r.ellipse(102, -79, 3.2, 2.5, "$nose", **NONE)
    r.line([[108, -55], [92, -52], [78, -53], [70, -58]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -78, 21, 16, "$fur")
    r.circle(-12, -88, 7.5, "$fur").circle(12, -88, 7.5, "$fur")
    r.ellipse(0, -58, 25, 17, "$fur")
    for m in (1, -1):
        r.ellipse(m * 10, -72, 7, 5, "$fur")
        r.ellipse(m * 10, -73, 3.2, 2.5, "$nose", **NONE)
    r.line([[-20, -47], [-8, -44], [8, -44], [20, -47]], "$line", 2.6)
    r.draw()

    def eye(r_, x, y):
        RD.eye(r_, x, y, 3.4, 4.4)
    eyes(r, 64, -89, (-12, 12), -89, eye, lambda r_, x, y: RD.closed_eye(r_, x, y, 3.4))
    E = [[50, -86], [49, -95], [53, -101], [58, -98], [57, -90]]
    FE = [[18, -94], [20, -102], [26, -106], [30, -101], [27, -94]]
    FI = [[21, -97], [23, -102], [26, -103], [27, -99], [25, -96]]

    def shape(pts, fill, kw):
        r.poly(pts, fill, **sm, **kw)
    ears(r, E, sh(E, -6, 2), FE, None, FI, (54, -90), (48, -88), shape)
    part(r, "jaw", (66, -56))
    r.capsule((70, -49), (102, -50), 8.5, 8.5, "$fur")
    r.poly([[64, -56], [80, -64], [100, -70], [106, -62], [104, -57], [70, -57]], "$mouth", **sm)
    for x in (82, 100):
        r.poly([[x - 3.5, -55], [x + 3.5, -55], [x + 1, -66], [x - 1.5, -66]], "$tooth", **sm, **NONE)
    r.draw("front")
    r.ellipse(0, -43, 20, 7.5, "$fur")
    r.ellipse(0, -52, 20, 9, "$mouth")
    for m in (1, -1):
        r.poly([[m * 12 - 3, -46], [m * 12 + 3, -46], [m * 12 + 1, -56], [m * 12 - 1, -56]], "$tooth",
               **sm, **NONE)
    r.draw()
    JAW_OPEN["rounded"] = (36, 12)
    part(r, "tail_1", (-58, -72)).capsule((-58, -72), (-67, -64), 4.8, 3.4, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-67, -64)).capsule((-67, -64), (-70, -57), 3.4, 2.4, "$tuft")
    r.draw("front").draw()
    L = 10
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 30 + dx, -36 + dx
        ffx = 20 if far else -20
        part(r, f"arm_upper_{s}", (fx, -44)).capsule([fx, -48], [fx, -26], L + 1, L, fill)
        r.draw("front").capsule([ffx, -40], [ffx, -26], L, L, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -26)).capsule([fx, -26], [fx, -8], L, L, fill)
        r.draw("front").capsule([ffx, -26], [ffx, -8], L, L, "$fur").draw()
        part(r, f"hand_{s}", (fx, -7)).ellipse(fx + 1.5, -5.5, L + 2.5, 5.5, fill)
        r.draw("front").ellipse(ffx, -5.5, L + 2, 5.5, "$fur").draw()
        hfx = 27 if far else -27
        part(r, f"leg_upper_{s}", (hx, -46)).capsule([hx + 2, -50], [hx, -26], L + 3, L, fill)
        r.draw("front").capsule([hfx, -36], [hfx, -26], L - 2, L - 2, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -26)).capsule([hx, -26], [hx, -8], L, L, fill)
        r.draw("front").capsule([hfx, -26], [hfx, -8], L - 2, L - 2, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -7)).ellipse(hx + 1.5, -5.5, L + 2.5, 5.5, fill)
        r.draw("front").ellipse(hfx, -5.5, L, 5, "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block feet, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[16, -96], [-20, -98], [-46, -94], [-62, -84], [-68, -66], [-64, -48], [-52, -37], [-26, -32],
            [16, -31]]
    chest = [[-20, -97], [18, -95], [38, -89], [50, -78], [54, -62], [48, -44], [32, -34], [-20, -31]]
    part(r, "hips", (-22, -62)).poly(hips, "$fur")
    r.poly([[-68, -64], [-64, -48], [-52, -37], [-26, -32], [-24, -39], [-56, -45]], "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-10, -86], [10, -86], [26, -80], [33, -64], [27, -42], [17, -34], [-17, -34], [-27, -42],
              [-33, -64], [-26, -80]]
    r.poly(barrel, "$fur").poly([[33, -62], [27, -42], [17, -34], [8, -34], [29, -62]], "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (18, -62)).poly(chest, "$fur")
    r.poly([[54, -60], [48, -44], [32, -34], [10, -32], [10, -38], [44, -46]], "$fur.shade", **NONE)
    r.draw("front").draw()
    part(r, "neck", (46, -66)).poly([[34, -90], [56, -92], [64, -60], [52, -42], [38, -56]], "$fur")
    r.draw("front").draw()
    head = [[50, -88], [56, -94], [70, -96], [76, -86], [88, -82], [104, -84], [112, -78], [114, -66],
            [112, -54], [96, -50], [76, -51], [58, -56], [50, -70]]
    part(r, "head", (56, -70)).poly(head, "$fur")
    r.poly([[114, -64], [112, -54], [96, -50], [76, -51], [64, -54], [66, -58], [96, -56]], "$fur.shade",
           **NONE)
    r.poly([[102, -82], [108, -82], [108, -77], [102, -77]], "$nose", **NONE)
    r.line([[112, -57], [96, -54], [80, -55], [72, -60]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -96], [12, -96], [18, -88], [19, -76], [25, -70], [27, -56], [22, -46], [0, -44]])
    r.poly(fh, "$fur")
    r.poly([[27, -58], [22, -46], [0, -44], [0, -48], [18, -50]], "$fur.shade", **NONE)
    for m in (1, -1):
        r.poly(sh([[-3, -2.5], [3, -2.5], [3, 2.5], [-3, 2.5]], m * 11, -66), "$nose", **NONE)
    r.line([[-20, -50], [-8, -47.5], [8, -47.5], [20, -50]], "$line", 2.4)
    r.draw()
    eyes(r, 64, -88, (-12, 12), -86, lambda r_, x, y: D._eye_plain(r_, x, y, 36),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 36))
    E = [[48, -88], [48, -98], [53, -103], [58, -100], [57, -90]]
    FE = [[14, -94], [16, -103], [22, -107], [27, -103], [25, -94]]
    FI = [[17, -97], [19, -102], [22, -104], [24, -101], [23, -97]]

    def shape(pts, fill, kw):
        r.poly(pts, fill, **kw)
    ears(r, E, sh(E, -6, 2), FE, None, FI, (53, -92), (47, -90), shape)
    part(r, "jaw", (64, -58))
    r.poly([[66, -54], [96, -56], [110, -54], [110, -46], [100, -42], [74, -43], [66, -48]], "$fur")
    r.poly([[62, -57], [80, -66], [104, -72], [110, -64], [108, -55], [68, -54]], "$mouth")
    for x in (84, 104):
        r.poly([[x - 3.5, -55], [x + 3.5, -55], [x + 1.5, -67], [x - 2, -67]], "$tooth", **NONE)
    r.draw("front")
    r.poly(sym([[0, -50], [20, -50], [22, -42], [16, -37], [0, -36]]), "$fur")
    r.poly(sym([[0, -60], [20, -60], [22, -50], [0, -48]]), "$mouth")
    for m in (1, -1):
        r.poly([[m * 13 - 3, -48], [m * 13 + 3, -48], [m * 13 + 1.5, -58], [m * 13 - 1.5, -58]], "$tooth",
               **NONE)
    r.draw()
    JAW_OPEN["simple"] = (36, 12)
    part(r, "tail_1", (-66, -74)).poly(seg((-66, -74), (-74, -64), 8, 5, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-74, -64)).poly([[-77, -66], [-71, -66], [-72.5, -54], [-75.5, -54]], "$tuft")
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 32 + dx, -42 + dx
        fxf = 20 if far else -20
        part(r, f"arm_upper_{s}", (fx, -46)).poly(seg((fx, -50), (fx, -26), 21, 18, ext=6), fill)
        r.draw("front").poly(seg((fxf, -44), (fxf, -26), 18, 17, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -26)).poly(seg((fx, -26), (fx, -9), 18, 17, ext=3), fill)
        r.draw("front").poly(seg((fxf, -26), (fxf, -9), 17, 16, ext=3), "$fur").draw()
        part(r, f"hand_{s}", (fx, -9)).poly([[fx - 9.5, 0], [fx - 8.5, -11], [fx + 9, -11], [fx + 11, 0]], fill)
        r.draw("front").poly([[fxf - 10, 0], [fxf - 8.5, -11], [fxf + 8.5, -11], [fxf + 10, 0]], "$fur").draw()
        hfx = 22 if far else -22
        thigh = [[hx + 18, -64], [hx + 12, -42], [hx + 9, -26], [hx - 9, -26], [hx - 14, -44], [hx - 18, -60]]
        part(r, f"leg_upper_{s}", (hx, -46)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -40), (hfx, -26), 16, 15, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -26)).poly(seg((hx, -28), (hx, -9), 18, 17, ext=3), fill)
        r.draw("front").poly(seg((hfx, -26), (hfx, -9), 15, 14, ext=3), "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -9)).poly([[hx - 9.5, 0], [hx - 8.5, -11], [hx + 9, -11], [hx + 11, 0]], fill)
        r.draw("front").poly([[hfx - 9, 0], [hfx - 7.5, -11], [hfx + 7.5, -11], [hfx + 9, 0]], "$fur.shade")
        r.draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real hippo contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    sm = {"smooth": True}
    hips = [[10, -100], [-24, -102], [-52, -99], [-74, -90], [-86, -74], [-88, -56], [-80, -40], [-62, -30],
            [-30, -26], [10, -25], [16, -60], [16, -90]]
    chest = [[-14, -98], [10, -100], [30, -100], [48, -94], [58, -80], [61, -60], [56, -42], [40, -30],
             [-14, -25], [-18, -60]]
    part(r, "hips", (-34, -60)).poly(hips, "$fur", **sm)
    r.poly([[-80, -40], [-62, -30], [-30, -26], [12, -25], [12, -33], [-30, -34], [-62, -38], [-76, -48]],
           "$fur.shade", **sm, **NONE)
    r.ellipse(-46, -96, 16, 2.4, "$fur.light", rotate=-4, **NONE)
    r.draw("front")
    r.poly(sym([[0, -86], [14, -86], [25, -80], [30, -68], [29, -56], [24, -46], [15, -39], [0, -36]]), "$fur", **sm)
    r.poly([[28, -58], [23, -47], [14, -40], [6, -38], [20, -47], [26, -60]], "$fur.shade", **sm, **NONE)
    r.draw()
    part(r, "chest", (22, -60)).poly(chest, "$fur", **sm)
    r.draw("front").draw()
    part(r, "neck", (54, -66)).poly([[40, -96], [58, -92], [72, -78], [74, -56], [64, -42], [50, -40], [46, -66]],
                                    "$fur", **sm)
    r.draw("front").draw()
    head = [[60, -86], [68, -90], [76, -88], [84, -82], [98, -80], [114, -80], [122, -75], [125, -67],
            [124, -60], [116, -56], [98, -55], [80, -56], [66, -58], [60, -70]]
    part(r, "head", (66, -70)).poly(head, "$fur", **sm)
    r.ellipse(116, -80, 6.5, 3.6, "$fur")
    r.ellipse(117.5, -80.5, 2.3, 1.6, "$nose", **NONE)
    r.poly([[124, -62], [116, -57], [98, -56], [80, -57], [68, -59], [80, -60], [100, -59], [116, -60]],
           "$fur.shade", **sm, **NONE)
    r.ellipse(98, -77, 8, 1.6, "$fur.light", rotate=-2, **NONE)
    r.line([[123, -60], [106, -58], [88, -58], [76, -61]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -97], [11, -97], [16, -89], [17, -78], [22, -71], [23, -58], [19, -49], [0, -47]])
    r.poly(fh, "$fur", **sm)
    for m in (1, -1):
        r.ellipse(m * 9, -72, 5, 3.6, "$fur")
        r.ellipse(m * 9, -73, 2.3, 1.6, "$nose", **NONE)
    r.poly([[23, -60], [19, -49], [0, -47], [0, -50], [17, -52]], "$fur.shade", **sm, **NONE)
    r.ellipse(-8, -94, 5, 1.4, "$fur.light", rotate=-6, **NONE)
    r.line([[-17, -51], [-7, -49.5], [7, -49.5], [17, -51]], "$line", 1.6)
    r.draw()
    eyes(r, 74, -87, (-10, 10), -90, lambda r_, x, y: D._eye_oval(r_, x, y, 40),
         lambda r_, x, y: D._blink(2)(r_, x, y, 38))
    E = [[60, -88], [60, -96], [63, -100], [67, -97], [66, -90]]
    EI = [[61.5, -91], [62, -96], [64, -98], [65.5, -95], [65, -91]]
    FE = [[14, -92], [16, -99], [20, -102], [24, -99], [23, -92]]
    FI = [[16.5, -94], [18, -98.5], [20, -100], [22, -98], [21.5, -94]]

    def shape(pts, fill, kw):
        r.poly(pts, fill, **sm, **kw)
    ears(r, E, sh(E, -5, 2), FE, EI, FI, (63, -92), (58, -90), shape)
    part(r, "jaw", (70, -60))
    r.poly([[68, -58], [100, -59], [121, -58], [121, -52], [112, -47], [86, -47], [70, -52]], "$fur", **sm)
    r.poly([[66, -59], [86, -66], [112, -72], [120, -66], [119, -59], [72, -58]], "$mouth", **sm)
    for x in (94, 112):
        r.poly([[x - 3, -58], [x + 3, -58], [x + 1.5, -69], [x - 2, -69]], "$tooth", **sm, **NONE)
    r.draw("front")
    r.poly(sym([[0, -51], [18, -51], [19, -44], [14, -40], [0, -39]]), "$fur", **sm)
    r.poly(sym([[0, -59], [18, -59], [19, -51], [0, -49]]), "$mouth", **sm)
    for m in (1, -1):
        r.poly([[m * 12 - 2.5, -50], [m * 12 + 2.5, -50], [m * 12 + 1, -58], [m * 12 - 1, -58]], "$tooth",
               **sm, **NONE)
    r.draw()
    JAW_OPEN["professional"] = (34, 12)
    part(r, "tail_1", (-86, -74)).poly(seg((-86, -74), (-94, -62), 7, 4.5, ext=3), "$fur", **sm)
    r.draw("front").draw()
    part(r, "tail_2", (-94, -62)).poly(seg((-94, -62), (-96, -54), 4.8, 3.6, ext=2), "$tuft", **sm)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 36 + dx, -58 + dx * 0.8
        fxf = 20 if far else -20
        part(r, f"arm_upper_{s}", (fx, -52))
        r.poly([[fx - 14, -64], [fx + 13, -66], [fx + 10, -44], [fx + 8, -26], [fx - 8, -26], [fx - 11, -44]],
               fill, **sm)
        r.draw("front").poly(seg((fxf, -44), (fxf, -26), 15, 14, ext=2), "$fur", **sm).draw()
        part(r, f"arm_lower_{s}", (fx, -26)).poly(seg((fx, -28), (fx, -8), 15, 14, ext=3), fill, **sm)
        r.draw("front").poly(seg((fxf, -26), (fxf, -8), 14, 13, ext=3), "$fur", **sm).draw()
        foot = [[fx - 8, -10], [fx + 8, -10], [fx + 10, -3], [fx + 9, 0], [fx - 9, 0], [fx - 9.5, -4]]
        part(r, f"hand_{s}", (fx, -8)).poly(foot, fill, **sm)
        r.draw("front").poly(sh(foot, fxf - fx), "$fur", **sm).draw()
        hfx = 22 if far else -22
        thigh = [[hx + 22, -80], [hx + 14, -50], [hx + 9, -36], [hx + 8, -26], [hx - 8, -26], [hx - 12, -40],
                 [hx - 22, -60], [hx - 24, -76]]
        part(r, f"leg_upper_{s}", (hx, -56)).poly(thigh, fill, **sm)
        r.draw("front").poly(seg((hfx, -40), (hfx, -26), 14, 13, ext=2), "$fur.shade", **sm).draw()
        part(r, f"leg_lower_{s}", (hx, -26)).poly(seg((hx, -28), (hx + 1, -8), 15, 14, ext=3), fill, **sm)
        r.draw("front").poly(seg((hfx, -26), (hfx, -8), 13, 12, ext=3), "$fur.shade", **sm).draw()
        hfoot = sh(foot, hx + 1 - fx)
        part(r, f"foot_{s}", (hx + 1, -8)).poly(hfoot, fill, **sm)
        r.draw("front").poly(sh(foot, hfx - fx), "$fur.shade", **sm).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#9b7fd4", "inner": "#ff8fa3", "mouth": "#ff8fa3", "tooth": "#fffaf0",
                "nose": "#3a2a5a", "tuft": "#5d4a80", "eye": "#2b2118", "line": "#2e1e55"},
    "simple": {"fur": "#9b7fd4", "inner": "#ff8fa3", "mouth": "#ff8fa3", "tooth": "#fffaf0",
               "nose": "#3a2a5a", "tuft": "#5d4a80", "eye": "#2b2118", "line": "#4f3a86"},
    "professional": {"fur": "#8f8798", "inner": "#d0868e", "mouth": "#d0868e",
                     "tooth": "#f8efdc", "nose": "#3a3440", "tuft": "#5a5460", "eye": "#262b33", "line": "#3a3540"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 150, "w": 255, "d": 100}, "simple": {"h": 150, "w": 265, "d": 100},
        "professional": {"h": 150, "w": 315, "d": 100}}


def _mouth(data):
    """The mouth line rides on the jaw (a dropped jaw takes the lip line with it); its expression drawings
    flattened to the long low muzzle (the kit's side mouth would hang a deep wedge below the chin)."""
    m = next((p for p in data["parts"] if p["id"] == "mouth"), None)
    if not m:
        return
    m["parent"] = "jaw"
    front = (data.get("views") or {}).get("front") or {}
    for pid, z in (("mouth", 31), ("brow_r", 33)):
        if pid in front or any(p["id"] == pid for p in data["parts"]):
            front.setdefault(pid, {})["z"] = z

    def flat(s, cy, k):
        s = dict(s)
        if "points" in s:
            s["points"] = [[x, round(cy + (y - cy) * k, 2)] for x, y in s["points"]]
        if "cy" in s:
            s["cy"] = round(cy + (s["cy"] - cy) * k, 2)
            s["ry"] = round(max(3.0, s["ry"] * k), 2)
        return s
    for name, sw in (m.get("swaps") or {}).items():
        base = sw.get("shapes") or []
        ys = [q[1] for s in base for q in (s.get("points") or [])] + [s["cy"] for s in base if "cy" in s]
        if not ys or name == "front" or "@front" in name:
            continue
        sw["shapes"] = [flat(s, min(ys), 0.8) for s in base]


def _states(data, style):
    deg, drop = JAW_OPEN[style]
    st = data.setdefault("states", {})
    st["closed"] = {"jaw": {"rotate": 0, "y": 0}}
    st["open"] = {"jaw": {"rotate": deg, "y": 0}}
    st["closed@front"] = {"jaw": {"rotate": 0, "y": 0}}
    st["open@front"] = {"jaw": {"rotate": 0, "y": in_px(drop)}}


def _build_body(style: str) -> Rig:
    """One style of the hippopotamus: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Hippopotamus", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} grey-purple hippopotamus with a huge barrel body, short legs, "
                             "a broad muzzle and small ears, side view facing right; front view; yawns wide "
                             "(state open: jaw drops, tusks show; closed); walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    r = _faces.add(_build_body(style), style)
    _mouth(r.data)
    _states(r.data, style)
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "hippopotamus"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"hippopotamus-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
