#!/usr/bin/env python3
"""The zebra in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/zebra.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/zebra.py --style simple --save  # check, and save when the self-check is clear

Plains zebra: a stocky horse shape, white coat with bold black stripes (round the neck, body and legs, slanting
back on the rump), a short upright striped mane from the poll to the withers, a long head carried high with a
dark muzzle, big upright ears with dark tips, a thin tail with a black tuft, dark hooves. Hoofed body plan: the
skeleton is the cow's (hips -> chest -> neck -> head, four legs of three pieces, three tail pieces), so the
hoofed motions retarget across cow / horse / zebra / deer. The mane is the neck's first (stroked) shape.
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

from outis_anim import Rig, clip, even  # noqa: E402

META = dict(id="zebra", name="zebra", emoji="1F993", group="animals_nature", subgroup="animal-mammal",
            tags=["zebra", "animal", "mammal", "africa", "savanna", "stripes", "equine"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=1)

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


def ell(cx, cy, rx, ry, rot=0.0, n=28):
    """Convex polygon of an ellipse (rot degrees, clockwise on screen): a clip window for stripes."""
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    out = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append([round(cx + x * c - y * s, 2), round(cy + x * s + y * c, 2)])
    return out


def stripes(r, window, bands, fill="$stripe", smooth=False):
    """Stroke-none stripes: each band = a tapered quad a -> b, cut to the window (any polygon)."""
    for bd in bands:
        a, b, w0 = bd[0], bd[1], bd[2]
        w1 = bd[3] if len(bd) > 3 else w0
        pts = clip(window, seg(a, b, w0, w1, ext=0))
        if pts:
            r.poly([list(p) for p in pts], fill, smooth=smooth, **NONE)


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
    part(r, "hips", (-24, -74)).ellipse(-24, -76, 34, 25, "$fur")
    stripes(r, ell(-24, -76, 31, 22), [((-50, -104), (-42, -50), 7), ((-36, -106), (-30, -50), 7.5),
                                       ((-21, -106), (-17, -50), 7)])
    r.draw("front").ellipse(0, -74, 31, 25, "$fur")
    stripes(r, ell(0, -74, 28, 22), [((-24, -100), (-18, -50), 6), ((24, -100), (18, -50), 6)])
    r.draw()
    part(r, "chest", (18, -76)).ellipse(20, -77, 32, 26, "$fur")
    stripes(r, ell(20, -77, 29, 23), [((-2, -106), (-5, -50), 7), ((12, -106), (9, -50), 7),
                                      ((27, -104), (24, -52), 6.5)])
    r.draw("front").ellipse(0, -66, 24, 21, "$fur")
    stripes(r, ell(0, -66, 21, 18), [((-12, -90), (-8, -44), 6), ((0, -90), (0, -44), 6), ((12, -90), (8, -44), 6)])
    r.draw()
    mane = [[26, -98], [25, -110], [30, -126], [40, -141], [51, -152], [60, -153], [61, -143], [50, -129],
            [42, -113], [38, -98]]
    part(r, "neck", (40, -96)).poly(even(mane, 4), "$fur", smooth=True)
    stripes(r, mane, [((24, -114), (38, -112), 6), ((31, -133), (44, -127), 6)])
    r.ellipse(50, -112, 14, 25, "$fur", rotate=28)
    stripes(r, ell(50, -112, 11, 22, 28), [((36, -116), (64, -100), 6.5)])
    r.draw("front").draw()
    part(r, "head", (56, -126)).ellipse(61, -131, 22, 21, "$fur")
    r.ellipse(82, -117, 16, 12.5, "$fur", rotate=28).ellipse(82, -117, 16, 12.5, "$muzzle", rotate=28, **NONE)
    r.ellipse(93, -121, 2.8, 2.3, "$nose", rotate=28, **NONE)
    stripes(r, ell(61, -131, 19, 18), [((44, -150), (52, -112), 5.5), ((54, -153), (60, -146), 5.5)])
    r.line([[75, -107], [82, -105], [89, -107.5]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -120, 20, 23, "$fur")
    r.ellipse(0, -101, 14, 11, "$fur").ellipse(0, -101, 14, 11, "$muzzle", **NONE)
    stripes(r, ell(0, -120, 17, 20), [((-11, -146), (-8, -134), 4.5), ((0, -148), (0, -135), 4.5),
                                      ((11, -146), (8, -134), 4.5)])
    for m in (1, -1):
        r.ellipse(m * 5.5, -104, 2.6, 2.2, "$nose", **NONE)
    r.line([[-5, -95], [0, -93.5], [5, -95]], "$line", 2.6)
    r.draw()
    eyes(r, 68, -136, (-8.5, 8.5), -123, lambda r_, x, y: RD.eye(r_, x, y, 3.6, 4.6),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.6))
    part(r, "ear_l", (50, -148)).ellipse(45, -161, 6.5, 13, "$fur.shade", rotate=-18)
    r.draw("front")
    r.ellipse(-14, -144, 6.5, 13, "$fur", rotate=-28)
    stripes(r, ell(-14, -144, 6.5, 13, -28), [((-30, -156), (-10, -160), 8)])
    r.draw()
    part(r, "ear_r", (54, -148)).ellipse(53, -162, 7, 14, "$fur", rotate=-8)
    stripes(r, ell(53, -162, 7, 14, -8), [((40, -173), (66, -175), 8)])
    r.draw("front")
    r.ellipse(14, -144, 6.5, 13, "$fur", rotate=28)
    stripes(r, ell(14, -144, 6.5, 13, 28), [((30, -156), (10, -160), 8)])
    r.draw()
    # tail: thin, hangs down the rump, three tapering pills and a black tuft
    part(r, "tail_1", (-55, -92)).capsule([-55, -92], [-61, -76], 4.2, 3.2, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-61, -76)).capsule([-61, -76], [-63, -58], 3.2, 2.5, "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-63, -58)).capsule([-63, -58], [-63, -46], 2.5, 2.2, "$fur")
    tuft = "M -63 -50 Q -59 -42 -60.5 -34 L -63 -25 L -65.5 -34 Q -67 -42 -63 -50 Z"
    r.path(tuft, "$fur").path(tuft, "$stripe", **NONE)
    r.draw("front").draw()
    L = 7.0
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 32 + dx, -38 + dx
        ffx = 17 if far else -17
        part(r, f"arm_upper_{s}", (fx, -60)).capsule([fx, -62], [fx, -28], L + 1.5, L, fill)
        r.draw("front").capsule([ffx, -56], [ffx, -28], L, L, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -28)).capsule([fx, -28], [fx, -8], L, L - 0.5, fill)
        if not far:
            stripes(r, [[fx - L + 1, -28], [fx + L - 1, -28], [fx + L - 1, -10], [fx - L + 1, -10]],
                    [((fx - 9, -21), (fx + 9, -19), 5.5)])
        r.draw("front").capsule([ffx, -28], [ffx, -8], L, L - 0.5, "$fur")
        stripes(r, [[ffx - L + 1, -28], [ffx + L - 1, -28], [ffx + L - 1, -10], [ffx - L + 1, -10]],
                [((ffx - 9, -20), (ffx + 9, -20), 5.5)])
        r.draw()
        part(r, f"hand_{s}", (fx, -7)).ellipse(fx + 2, -5, L + 2, 5, hoof)
        r.draw("front").ellipse(ffx, -5, L + 1, 5, "$hoof").draw()
        hfx = 25 if far else -25
        part(r, f"leg_upper_{s}", (hx, -64)).capsule([hx + 2, -66], [hx - 2, -28], L + 3.5, L, fill)
        r.draw("front").capsule([hfx, -50], [hfx, -26], L - 0.5, L - 1, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 2, -28)).capsule([hx - 2, -28], [hx, -8], L, L - 0.5, fill)
        if not far:
            stripes(r, [[hx - L - 1, -28], [hx + L - 1, -28], [hx + L - 1, -10], [hx - L + 1, -10]],
                    [((hx - 10, -21), (hx + 8, -19), 5.5)])
        r.draw("front").capsule([hfx, -26], [hfx, -8], L - 1, L - 1.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -7)).ellipse(hx + 2, -5, L + 2, 5, hoof)
        r.draw("front").ellipse(hfx, -5, L + 1, 4.5, "$hoof.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block hooves, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[14, -104], [-30, -106], [-50, -108], [-64, -104], [-72, -94], [-73, -76], [-66, -60], [-50, -52],
            [-24, -50], [14, -50]]
    chest = [[-20, -104], [30, -104], [46, -106], [58, -98], [64, -84], [62, -66], [54, -54], [36, -48], [-20, -50]]
    part(r, "hips", (-24, -78)).poly(hips, "$fur")
    r.poly([[-73, -76], [-66, -60], [-50, -52], [-24, -50], [-22, -56], [-60, -62]], "$fur.shade", **NONE)
    stripes(r, hips, [((-44, -112), (-38, -46), 8, 7), ((-28, -112), (-24, -46), 8, 7)])
    r.draw("front")
    barrel = [[-28, -106], [28, -106], [38, -94], [41, -78], [36, -60], [26, -54], [-26, -54], [-36, -60],
              [-41, -78], [-38, -94]]
    r.poly(barrel, "$fur").poly([[41, -78], [36, -60], [26, -54], [12, -54], [38, -78]], "$fur.shade", **NONE)
    stripes(r, barrel, [((-26, -110), (-22, -50), 7, 6), ((-11, -110), (-9, -50), 7, 6), ((11, -110), (9, -50), 7, 6),
                        ((26, -110), (22, -50), 7, 6)])
    r.draw()
    part(r, "chest", (20, -78)).poly(chest, "$fur")
    r.poly([[62, -74], [62, -66], [54, -54], [36, -48], [10, -50], [10, -55], [38, -58]], "$fur.shade", **NONE)
    stripes(r, chest, [((-6, -110), (-8, -46), 8, 7), ((10, -110), (8, -46), 8, 7), ((26, -110), (24, -46), 8, 7)])
    r.draw("front").draw()
    mane = [[28, -98], [26, -106], [42, -142], [58, -160], [70, -160], [70, -150], [52, -138], [38, -102]]
    neck = [[34, -104], [52, -140], [70, -152], [82, -130], [68, -98], [58, -70], [44, -74]]
    part(r, "neck", (46, -96)).poly(mane, "$fur")
    stripes(r, mane, [((22, -120), (44, -112), 6.5), ((36, -144), (56, -132), 6.5)])
    r.poly(neck, "$fur")
    stripes(r, neck, [((38, -108), (78, -88), 7), ((48, -134), (86, -114), 7)])
    r.draw("front").draw()
    head = [[62, -162], [74, -166], [84, -158], [100, -138], [108, -124], [106, -112], [96, -108], [84, -114],
            [66, -136], [58, -150]]
    muz = [[92, -136], [101, -137], [108, -124], [106, -112], [96, -108], [86, -114]]
    part(r, "head", (66, -140)).poly(head, "$fur").poly(muz, "$muzzle", **NONE)
    stripes(r, head, [((78, -132), (96, -146), 5.5), ((60, -140), (72, -124), 6)])
    r.poly([[100, -128], [105, -128], [105, -123], [100, -123]], "$nose", **NONE)
    r.line([[90, -112.5], [97, -110.5], [103, -113]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -168], [12, -167], [18, -156], [18, -136], [15, -120], [14, -104], [9, -96], [0, -95]])
    fm = sym([[0, -118], [13, -118], [14, -104], [9, -97], [0, -96]])
    r.poly(fh, "$fur").poly(fm, "$muzzle", **NONE)
    stripes(r, fh, [((-6, -170), (-4, -154), 5), ((6, -170), (4, -154), 5), ((-20, -128), (20, -128), 5)])
    for m in (1, -1):
        r.poly(sh([[-2.5, -2.5], [2.5, -2.5], [2.5, 2.5], [-2.5, 2.5]], m * 6.5, -110), "$nose", **NONE)
    r.line([[-6, -101.5], [0, -100], [6, -101.5]], "$line", 2.4)
    r.draw()
    eyes(r, 76, -148, (-9, 9), -146, lambda r_, x, y: D._eye_plain(r_, x, y, 34),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 34))
    ear = [[64, -158], [67, -178], [72, -189], [77, -179], [76, -158]]
    fear = [[8, -160], [20, -183], [27, -184], [24, -170], [17, -156]]
    part(r, "ear_l", (64, -160)).poly(sh(ear, -8, 2), "$fur.shade")
    r.draw("front").poly(mirror(fear), "$fur")
    stripes(r, mirror(fear), [((-14, -184), (-32, -178), 8)])
    r.draw()
    part(r, "ear_r", (70, -160)).poly(ear, "$fur")
    stripes(r, ear, [((60, -183), (84, -183), 8)])
    r.draw("front").poly(fear, "$fur")
    stripes(r, fear, [((14, -184), (32, -178), 8)])
    r.draw()
    # tail: three tapered quads hanging from the rump, a black pointed tuft
    part(r, "tail_1", (-70, -98)).poly(seg((-70, -98), (-77, -80), 8.6, 6.2, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-77, -80)).poly(seg((-77, -80), (-79, -60), 6.2, 5.0, ext=2), "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-79, -60)).poly(seg((-79, -60), (-79, -46), 5.0, 4.6, ext=2), "$fur")
    tuft = [[-81.4, -49], [-76.6, -49], [-76.4, -40], [-79, -27], [-81.6, -40]]
    r.poly(tuft, "$fur").poly(tuft, "$stripe", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -11, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 42 + dx, -50 + dx * 0.6
        fxf = 13 if far else -13
        part(r, f"arm_upper_{s}", (fx, -62)).poly(seg((fx, -64), (fx, -28), 17, 12, ext=8), fill)
        r.draw("front").poly(seg((fxf, -58), (fxf, -28), 13, 11.5, ext=2), "$fur").draw()
        shin = seg((fx, -28), (fx + 1, -10), 12, 10.5, ext=3)
        part(r, f"arm_lower_{s}", (fx, -28)).poly(shin, fill)
        if not far:
            stripes(r, shin, [((fx - 10, -21), (fx + 10, -20), 6)])
        fshin = seg((fxf, -28), (fxf, -10), 11.5, 10.5, ext=3)
        r.draw("front").poly(fshin, "$fur")
        stripes(r, fshin, [((fxf - 10, -20), (fxf + 10, -20), 6)])
        r.draw()
        part(r, f"hand_{s}", (fx + 1, -10)).poly([[fx - 6, 0], [fx - 4.6, -12], [fx + 6.6, -12], [fx + 8, 0]], hoof)
        r.draw("front").poly([[fxf - 7, 0], [fxf - 6, -11], [fxf + 6, -11], [fxf + 7, 0]], "$hoof").draw()
        hfx = 29 if far else -29
        thigh = [[hx + 18, -96], [hx + 12, -58], [hx + 6, -30], [hx - 6, -30], [hx - 16, -60], [hx - 20, -90]]
        part(r, f"leg_upper_{s}", (hx, -78)).poly(thigh, fill)
        if not far:
            stripes(r, thigh, [((hx - 24, -66), (hx + 16, -88), 7.5)])
        r.draw("front").poly(seg((hfx, -54), (hfx, -28), 11, 10, ext=2), "$fur.shade").draw()
        hshin = seg((hx, -32), (hx + 1, -10), 12, 10.5, ext=3)
        part(r, f"leg_lower_{s}", (hx, -30)).poly(hshin, fill)
        if not far:
            stripes(r, hshin, [((hx - 10, -22), (hx + 10, -21), 6)])
        r.draw("front").poly(seg((hfx, -28), (hfx, -10), 10, 9.5, ext=3), "$fur.shade").draw()
        part(r, f"foot_{s}", (hx + 1, -10)).poly([[hx - 5, 0], [hx - 4.6, -12], [hx + 6.6, -12], [hx + 9, 0]], hoof)
        r.draw("front").poly([[hfx - 6, 0], [hfx - 5.5, -10], [hfx + 5.5, -10], [hfx + 6, 0]], "$hoof.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real equine contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[10, -121.5], [-12, -122], [-30, -122], [-56, -122.5], [-78, -121], [-91, -116], [-98, -107],
            [-100, -96], [-94, -80], [-80, -66], [-56, -60], [-30, -57], [12, -57], [18, -80], [18, -108]]
    chest = [[-12, -108], [2, -120], [16, -122], [32, -122], [44, -122.5], [58, -116], [70, -100], [74, -84],
             [70, -68], [58, -60], [30, -56], [-12, -57], [-16, -80]]
    part(r, "hips", (-40, -90)).poly(hips, "$fur", smooth=True)
    stripes(r, hips, [((-18, -126), (-20, -54), 7, 5), ((-38, -126), (-42, -54), 7, 5)])
    r.poly([[-80, -66], [-56, -60], [-30, -57], [12, -57], [12, -65], [-30, -65], [-56, -68], [-76, -74]],
           "$fur.shade", smooth=True, **NONE)
    r.draw("front")
    barrel = [[-32, -122], [32, -122], [43, -106], [47, -88], [42, -70], [30, -62], [-30, -62], [-42, -70],
              [-47, -88], [-43, -106]]
    r.poly(barrel, "$fur", smooth=True)
    stripes(r, barrel, [((-30, -126), (-26, -58), 6, 5), ((-16, -126), (-14, -58), 6, 5), ((16, -126), (14, -58), 6, 5),
                        ((30, -126), (26, -58), 6, 5)])
    r.poly([[47, -88], [42, -70], [30, -62], [16, -63], [36, -72], [44, -88]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "chest", (24, -92)).poly(chest, "$fur", smooth=True)
    stripes(r, chest, [((0, -126), (-4, -54), 7, 5), ((16, -126), (12, -54), 7, 5), ((32, -126), (28, -56), 7, 5),
                       ((48, -124), (44, -60), 6, 4.5)])
    r.poly([[-24, -57], [30, -56], [58, -60], [70, -68], [62, -66], [30, -64], [-24, -64]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    brisket = [[-22, -108], [22, -108], [27, -90], [24, -72], [16, -63], [-16, -63], [-24, -72], [-27, -90]]
    r.poly(brisket, "$fur", smooth=True)
    stripes(r, brisket, [((-14, -112), (-10, -60), 5.5, 4.5), ((0, -112), (0, -60), 5.5, 4.5),
                         ((14, -112), (10, -60), 5.5, 4.5)])
    r.poly([[-21, -88], [21, -88], [23, -76], [10, -69], [-10, -69], [-23, -76]], "$fur.shade", smooth=True,
           **NONE)
    r.draw()
    mane = [[26, -118], [36, -134], [54, -154], [72, -174], [88, -188], [100, -188], [100, -178], [84, -166],
            [66, -148], [48, -128], [36, -116]]
    neck = [[32, -122.5], [50, -132], [70, -152], [88, -170], [104, -176], [112, -158], [104, -140], [90, -118],
            [78, -96], [70, -72], [58, -88], [42, -110]]
    part(r, "neck", (60, -112)).poly(mane, "$fur", smooth=True)
    stripes(r, mane, [((28, -136), (46, -124), 5), ((46, -158), (64, -144), 5), ((66, -180), (84, -166), 5)])
    r.poly(neck, "$fur", smooth=True)
    stripes(r, neck, [((40, -138), (64, -82), 6, 4.5), ((56, -152), (80, -98), 6, 4.5),
                      ((74, -170), (98, -118), 6, 4.5)])
    r.draw("front").draw()
    head = [[94, -182], [106, -186], [116, -178], [130, -160], [142, -144], [146, -132], [142, -124], [132, -121],
            [122, -127], [110, -140], [98, -154], [92, -170]]
    muz = [[130, -152], [142, -144], [146, -132], [142, -124], [132, -121], [123, -127], [124, -140]]
    part(r, "head", (100, -168)).poly(head, "$fur", smooth=True).poly(muz, "$muzzle", smooth=True)
    stripes(r, head, [((104, -150), (124, -166), 4.5), ((110, -140), (132, -158), 4.5), ((94, -160), (108, -142), 4.5)])
    r.ellipse(139, -137, 3.6, 2.4, "$nose", rotate=-40, **NONE)
    r.ellipse(131, -146, 5, 2.1, "$muzzle.light", rotate=40, **NONE)
    r.line([[142, -125.5], [136, -123.8], [129, -125]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -190], [12, -188], [17, -178], [17, -160], [13, -140], [13, -122], [9, -112], [0, -110]])
    fm = sym([[0, -132], [12, -132], [14, -120], [10, -112], [0, -110]])
    r.poly(fh, "$fur", smooth=True).poly(fm, "$muzzle", smooth=True)
    stripes(r, fh, [((-6, -192), (-4, -176), 4), ((6, -192), (4, -176), 4), ((-20, -152), (20, -152), 4.5),
                    ((-20, -142), (20, -142), 4.5)])
    for m in (1, -1):
        r.ellipse(m * 6, -122, 2.6, 2, "$nose", rotate=m * 20, **NONE)
    r.ellipse(-5, -128, 3.6, 1.4, "$muzzle.light", rotate=-10, **NONE)
    r.line([[-6, -115.5], [0, -114.5], [6, -115.5]], "$line", 1.6)
    r.draw()
    eyes(r, 107, -168, (-10, 10), -168, lambda r_, x, y: D._eye_oval(r_, x, y, 58),
         lambda r_, x, y: D._blink(2)(r_, x, y, 40))
    ear = [[99, -182], [101, -196], [106, -207], [111, -198], [111, -182]]
    fear = [[9, -184], [17, -201], [23, -205], [22, -193], [17, -180]]
    part(r, "ear_l", (98, -182)).poly(sh(ear, -7, 3), "$fur.shade", smooth=True)
    r.draw("front").poly(mirror(fear), "$fur", smooth=True)
    stripes(r, mirror(fear), [((-12, -202), (-28, -198), 6)])
    r.draw()
    part(r, "ear_r", (104, -182)).poly(ear, "$fur", smooth=True)
    stripes(r, ear, [((96, -201), (116, -201), 7)])
    r.draw("front").poly(fear, "$fur", smooth=True)
    stripes(r, fear, [((12, -202), (28, -198), 6)])
    r.draw()
    # tail: thin, hangs close down the rump, three tapering pieces, a black tuft
    part(r, "tail_1", (-95, -109)).poly(seg((-95, -109), (-101, -86), 8, 5.4, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-101, -86)).poly(seg((-101, -86), (-102, -60), 5.4, 4.0, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_3", (-102, -60)).poly(seg((-102, -60), (-102, -42), 4.0, 3.4, ext=2), "$fur", smooth=True)
    tuft = [[-103.7, -47], [-100.3, -47], [-100, -36], [-102, -20], [-104, -36]]
    r.poly(tuft, "$fur", smooth=True).poly(tuft, "$stripe", smooth=True, **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 50 + dx, -66 + dx * 0.8
        fxf = 16 if far else -16
        arm = [[fx - 12, -96], [fx + 12, -98], [fx + 8, -60], [fx + 5, -34], [fx - 5, -34], [fx - 9, -60]]
        part(r, f"arm_upper_{s}", (fx, -92)).poly(arm, fill, smooth=True)
        if not far:
            stripes(r, arm, [((fx - 14, -50), (fx + 14, -53), 5.5)])
        r.draw("front").poly(seg((fxf, -68), (fxf, -32), 14.5, 11, ext=2), "$fur", smooth=True).draw()
        shin = seg((fx, -36), (fx + 1, -10), 10, 8.5, ext=3)
        part(r, f"arm_lower_{s}", (fx, -34)).poly(shin, fill, smooth=True)
        if not far:
            stripes(r, shin, [((fx - 8, -26), (fx + 8, -27), 4.5), ((fx - 8, -16), (fx + 8, -17), 4.5)])
        fshin = seg((fxf, -34), (fxf, -10), 11, 9.5, ext=3)
        r.draw("front").poly(fshin, "$fur", smooth=True)
        stripes(r, fshin, [((fxf - 8, -26), (fxf + 8, -26), 4.5), ((fxf - 8, -17), (fxf + 8, -17), 4.5)])
        r.draw()
        hf = [[fx - 4, 0], [fx - 3.5, -10], [fx + 5.5, -10], [fx + 9, 0]]
        part(r, f"hand_{s}", (fx + 1, -10)).poly(hf, hoof)
        r.poly(seg((fx + 1, -13), (fx + 2, -9), 8.5, 9, ext=2), fill, smooth=True)
        fhf = [[fxf - 6, 0], [fxf - 5, -10], [fxf + 5, -10], [fxf + 6, 0]]
        r.draw("front").poly(fhf, "$hoof").poly(seg((fxf, -13), (fxf, -9), 9, 9.5, ext=2), "$fur", smooth=True)
        r.draw()
        hfx = 33 if far else -33
        bk = 7 if far else 0
        thigh = [[hx + 22, -112], [hx + 14, -70], [hx + 6, -50], [hx + 4, -34], [hx - 8, -34], [hx - 12, -50],
                 [hx - 26 + bk * 0.6, -80], [hx - 30 + bk, -102]]
        part(r, f"leg_upper_{s}", (hx, -96)).poly(thigh, fill, smooth=True)
        if not far:
            stripes(r, thigh, [((hx - 34, -92), (hx + 20, -110), 6, 5), ((hx - 32, -74), (hx + 18, -94), 6, 5),
                               ((hx - 20, -56), (hx + 16, -74), 5.5, 4.5)])
        r.draw("front").poly(seg((hfx, -62), (hfx, -32), 11, 9, ext=2), "$fur.shade", smooth=True).draw()
        hshin = seg((hx - 2, -38), (hx + 1, -10), 10, 8.5, ext=3)
        part(r, f"leg_lower_{s}", (hx - 2, -36)).poly(hshin, fill, smooth=True)
        if not far:
            stripes(r, hshin, [((hx - 10, -28), (hx + 8, -28), 4.5), ((hx - 9, -18), (hx + 9, -18), 4.5)])
        r.draw("front").poly(seg((hfx, -32), (hfx, -10), 9, 8, ext=3), "$fur.shade", smooth=True).draw()
        hh = [[hx - 3, 0], [hx - 2.5, -10], [hx + 6.5, -10], [hx + 10, 0]]
        part(r, f"foot_{s}", (hx + 1, -10)).poly(hh, hoof)
        r.poly(seg((hx + 1, -13), (hx + 2, -9), 8.5, 9, ext=2), fill, smooth=True)
        fhh = [[hfx - 5, 0], [hfx - 4.5, -10], [hfx + 4.5, -10], [hfx + 5, 0]]
        r.draw("front").poly(fhh, "$hoof.shade")
        r.poly(seg((hfx, -13), (hfx, -9), 8, 8, ext=2), "$fur.shade", smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#f7f4ee", "stripe": "#2f323a", "muzzle": "#6b6f79", "nose": "#2f323a", "hoof": "#6a6d76",
                "eye": "#2b2118", "line": "#2b2b33"},
    "simple": {"fur": "#f4f1ea", "stripe": "#363a42", "muzzle": "#6b6f79", "nose": "#2f323a", "hoof": "#6a6d76",
               "eye": "#2b2118", "line": "#4d5058"},
    "professional": {"fur": "#f2efe8", "stripe": "#2f3238", "muzzle": "#5d6068", "nose": "#2a2c31",
                     "hoof": "#6e717a", "eye": "#262b33", "line": "#3e4148"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 200, "w": 190, "d": 90}, "simple": {"h": 200, "w": 210, "d": 90},
        "professional": {"h": 200, "w": 240, "d": 92}}


def _build_body(style: str) -> Rig:
    """One style of the zebra: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Zebra", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} black-and-white striped zebra with an upright mane, side view "
                             "facing right; front view; walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "zebra"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"zebra-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
