#!/usr/bin/env python3
"""The donkey in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/donkey.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/donkey.py --style simple --save  # check, and save when the self-check is clear

Grey donkey: a stocky equine with a straight back, a big heavy head carried low and forward, very long upright
ears (pale inside, dark tips: its signature), a white muzzle, a short upright dark mane (a stiff brush along the
crest), a thin cow-like tail ending in a dark tuft, short sturdy legs and dark hooves. Hoofed body plan on the
horse's skeleton (hips -> chest -> neck -> head, mane on the neck, four legs of three pieces) plus a third tail
piece for the tuft, so the hoofed motions retarget across horse / zebra / donkey.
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

from outis_anim import Rig, bounds, clip, even  # noqa: E402

META = dict(id="donkey", name="donkey", emoji="1FACF", group="animals_nature", subgroup="animal-mammal",
            tags=["donkey", "animal", "mammal", "farm", "ass", "burro", "mule", "equine"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=2, aliases=["ass", "burro"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "mane": ("neck", 3), "neck": ("chest", 4), "head": ("neck", 6),
    "eye_r": ("head", 9), "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", 1),
    "tail_2": ("tail_1", 1), "tail_3": ("tail_2", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
EXTRA = {"mane"}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "tail_3": -14, "ear_l": 5, "ear_r": 5, "neck": 1,
           "mane": -2}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}
H_CM = 165


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent,
                  std=None if pid in EXTRA else pid, z=z)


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


def leaf(base, tip, w, n=10, belly=0.15, t0=0.0, t1=1.0):
    """An ear blade from base to tip, w wide near the base, narrowing to the tip (n samples per side; few = facets).
    t0 / t1 cut a stretch of it (an inner ear inset)."""
    bx, by = base
    dx, dy = tip[0] - bx, tip[1] - by
    ln = math.hypot(dx, dy) or 1.0
    ux, uy = dx / ln, dy / ln
    nx, ny = -uy, ux
    side_a, side_b = [], []
    for i in range(n + 1):
        t = t0 + (t1 - t0) * i / n
        hw = w / 2 * math.sqrt(max(0.0, 1 - t ** 2.4)) * (1 - belly + belly * math.sin(math.pi * min(1.0, t * 1.4)))
        cx, cy = bx + dx * t, by + dy * t
        side_a.append([cx + nx * hw, cy + ny * hw])
        side_b.append([cx - nx * hw, cy - ny * hw])
    pts = side_a + [p for p in reversed(side_b)]
    out = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 0.3:
            out.append([round(p[0], 2), round(p[1], 2)])
    return out


def tip_window(base, tip, t=0.74):
    """A convex window over the ear's tip end, from t along the axis (the dark ear tip)."""
    dx, dy = tip[0] - base[0], tip[1] - base[1]
    ln = math.hypot(dx, dy) or 1.0
    ux, uy = dx / ln, dy / ln
    nx, ny = -uy, ux
    px, py = base[0] + dx * t, base[1] + dy * t
    return [[px + nx * 40, py + ny * 40], [px + nx * 40 + ux * 60, py + ny * 40 + uy * 60],
            [px - nx * 40 + ux * 60, py - ny * 40 + uy * 60], [px - nx * 40, py - ny * 40]]


def ear(r, base, tip, w, fill, inner, n, smooth, step=None, shade=False, inner_w=0.5):
    """One long donkey ear: the blade, a pale inside (near ears), a dark tip."""
    pts = leaf(base, tip, w, n)
    if step:
        pts = even(pts, step)
    r.poly(pts, fill, smooth=smooth)
    if not shade:
        ins = leaf((base[0] + (tip[0] - base[0]) * 0.08, base[1] + (tip[1] - base[1]) * 0.08), tip, w * inner_w,
                   n, t1=0.66)
        if step:
            ins = even(ins, step * 0.8)
        r.poly(ins, inner, smooth=smooth, **NONE)
    cut = clip(pts, tip_window(base, tip))
    if cut:
        r.poly(cut, "$mane.shade" if shade else "$mane", smooth=False, **NONE)
    return r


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


# ── rounded: overlapping blobs and pills (the rounded horse / cow family), big round head, long leaf ears ───

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-22, -76)).ellipse(-22, -76, 34, 24, "$fur").ellipse(0, -78, 28, 21, "$fur")
    r.draw("front").ellipse(0, -77, 32, 25, "$fur").draw()
    part(r, "chest", (18, -78)).ellipse(18, -78, 32, 24, "$fur")
    r.draw("front").ellipse(0, -72, 26, 22, "$fur").draw()
    part(r, "neck", (34, -90)).capsule([32, -84], [50, -112], 15, 13, "$fur")
    r.draw("front").capsule([0, -88], [0, -112], 14, 13, "$fur").draw()
    part(r, "mane", (36, -106)).capsule([20, -94], [42, -126], 6.5, 6.5, "$mane")
    r.draw("front").draw()
    part(r, "head", (54, -120))
    r.circle(58, -128, 22, "$fur")
    r.ellipse(78, -108, 19, 14, "$fur", rotate=40)
    r.ellipse(80, -106, 15, 11, "$muzzle", rotate=40, **NONE)
    r.ellipse(88, -110, 3.4, 2.6, "$nose", rotate=40, **NONE)
    r.line([[78, -97], [84, -95], [90, -98]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -126, 21, 23, "$fur")
    r.ellipse(0, -100, 16, 13, "$fur").ellipse(0, -100, 16, 13, "$muzzle", **NONE)
    for m in (1, -1):
        r.ellipse(m * 6, -103, 2.8, 2.4, "$nose", **NONE)
    r.line([[-5, -93], [0, -91.5], [5, -93]], "$line", 2.6)
    r.draw()
    eyes(r, 63, -133, (-10, 10), -130, lambda r_, x, y: RD.eye(r_, x, y, 3.8, 4.8),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))
    eb, et = (53, -142), (44, -190)
    part(r, "ear_l", (47, -142))
    ear(r, (eb[0] - 7, eb[1] + 2), (et[0] - 9, et[1] + 4), 15, "$fur.shade", "$inner", 12, True, step=3,
        shade=True)
    r.draw("front")
    ear(r, (10, -142), (31, -184), 15, "$fur", "$inner", 12, True, step=3)
    r.draw()
    part(r, "ear_r", (53, -142))
    ear(r, eb, et, 15, "$fur", "$inner", 12, True, step=3)
    r.draw("front")
    ear(r, (-10, -142), (-31, -184), 15, "$fur", "$inner", 12, True, step=3)
    r.draw()
    part(r, "tail_1", (-52, -92)).capsule([-52, -92], [-80, -86], 4.5, 4, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-80, -86)).capsule([-80, -86], [-88, -60], 4, 3.6, "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-88, -60)).ellipse(-89, -50, 7, 12, "$mane")
    r.draw("front").draw()
    L = 7.5
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 30 + dx, -36 + dx
        ffx = 18.5 if far else -18.5
        part(r, f"arm_upper_{s}", (fx, -66)).capsule([fx, -66], [fx, -46], L + 1, L, fill)
        r.draw("front").capsule([ffx, -60], [ffx, -46], L, L, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -46)).capsule([fx, -46], [fx, -9], L, L - 0.6, fill)
        r.draw("front").capsule([ffx, -46], [ffx, -9], L, L - 0.6, "$fur").draw()
        part(r, f"hand_{s}", (fx, -8)).ellipse(fx + 2, -5, L + 2.5, 5.2, fill)
        r.ellipse(fx + 2, -5, L + 2.5, 5.2, hoof, **NONE)
        r.draw("front").ellipse(ffx, -5, L + 1, 5.2, "$fur").ellipse(ffx, -5, L + 1, 5.2, "$hoof", **NONE).draw()
        hfx = 30 if far else -30
        part(r, f"leg_upper_{s}", (hx, -72)).capsule([hx + 2, -72], [hx - 3, -46], L + 3, L, fill)
        r.draw("front").capsule([hfx, -58], [hfx, -46], L - 0.5, L - 1, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 3, -46)).capsule([hx - 3, -46], [hx, -9], L, L - 0.6, fill)
        r.draw("front").capsule([hfx, -46], [hfx, -9], L - 1, L - 1.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -8)).ellipse(hx + 2, -5, L + 2.5, 5.2, fill)
        r.ellipse(hx + 2, -5, L + 2.5, 5.2, hoof, **NONE)
        r.draw("front").ellipse(hfx, -5, L + 0.5, 4.8, "$fur.shade")
        r.ellipse(hfx, -5, L + 0.5, 4.8, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block hooves, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[14, -102], [-24, -103], [-42, -105], [-56, -100], [-62, -88], [-62, -70], [-54, -58], [-40, -52],
            [-22, -50], [14, -50]]
    chest = [[-20, -102], [24, -102], [34, -103], [46, -98], [54, -84], [54, -68], [46, -56], [32, -50],
             [-20, -50]]
    part(r, "hips", (-24, -78)).poly(hips, "$fur")
    r.poly([[-62, -72], [-54, -58], [-40, -52], [-22, -50], [-20, -55], [-50, -60]], "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-28, -100], [28, -100], [38, -88], [40, -74], [35, -60], [25, -55], [-25, -55], [-35, -60],
              [-40, -74], [-38, -88]]
    r.poly(barrel, "$fur").poly([[40, -74], [35, -60], [25, -55], [12, -55], [37, -76]], "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (18, -78)).poly(chest, "$fur")
    r.poly([[54, -72], [54, -68], [46, -56], [32, -50], [8, -50], [8, -55], [36, -58]], "$fur.shade", **NONE)
    r.draw("front")
    brisket = [[-26, -98], [26, -98], [30, -84], [27, -68], [20, -61], [-20, -61], [-27, -68], [-30, -84]]
    r.poly(brisket, "$fur").poly([[30, -84], [27, -68], [20, -61], [6, -61], [26, -84]], "$fur.shade", **NONE)
    r.draw()
    neck = [[22, -102], [36, -116], [48, -128], [60, -132], [68, -120], [62, -100], [54, -84], [36, -86]]
    part(r, "neck", (40, -98)).poly(neck, "$fur")
    r.draw("front").poly([[-15, -92], [-13, -124], [13, -124], [15, -92]], "$fur").draw()
    a, b = (16, -100), (54, -136)
    ux, uy = (b[0] - a[0]) / math.dist(a, b), (b[1] - a[1]) / math.dist(a, b)
    nx, ny = uy, -ux
    top, base = [], []
    for i in range(6):
        t = i / 5
        cx, cy = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        o = 10 if i % 2 else 6
        top.append([round(cx + nx * o, 1), round(cy + ny * o, 1)])
        base.append([round(cx - nx * 4, 1), round(cy - ny * 4, 1)])
    part(r, "mane", (36, -116)).poly(top + list(reversed(base)), "$mane")
    r.draw("front").draw()
    head = [[50, -140], [62, -148], [74, -144], [84, -132], [92, -118], [97, -106], [94, -95], [82, -92],
            [72, -98], [62, -108], [54, -118], [49, -130]]
    muz = [[89, -118], [95, -110], [97, -106], [94, -95], [82, -92], [78, -98], [82, -110]]
    part(r, "head", (56, -126)).poly(head, "$fur").poly(muz, "$muzzle", **NONE)
    r.poly([[94, -95], [82, -92], [72, -98], [62, -108], [64, -112], [76, -103], [90, -98]], "$fur.shade", **NONE)
    r.poly([[90, -110], [95, -109], [95, -104], [90, -104]], "$nose", **NONE)
    r.line([[83, -96], [88, -95], [93, -97]], "$line", 2.7)
    r.draw("front")
    fh = sym([[0, -148], [14, -148], [19, -140], [19, -124], [16, -110], [15, -94], [0, -90]])
    fm = sym([[0, -110], [15, -110], [16, -102], [14, -94], [0, -92]])
    r.poly(fh, "$fur").poly(fm, "$muzzle", **NONE)
    r.poly([[19, -126], [16, -112], [6, -112], [18, -130]], "$fur.shade", **NONE)
    for m in (1, -1):
        r.poly(sh([[-3, -3], [3, -3], [3, 3], [-3, 3]], m * 7, -103), "$nose", **NONE)
    r.line([[-6, -96], [0, -94.5], [6, -96]], "$line", 2.7)
    r.draw()
    eyes(r, 66, -132, (-11, 11), -130, lambda r_, x, y: D._eye_plain(r_, x, y, 40),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 40))
    eb, et = (58, -144), (50, -192)
    part(r, "ear_l", (51, -144))
    ear(r, (eb[0] - 8, eb[1] + 2), (et[0] - 9, et[1] + 4), 16, "$fur.shade", "$inner", 3, False, shade=True)
    r.draw("front")
    ear(r, (10, -146), (31, -188), 16, "$fur", "$inner", 3, False)
    r.draw()
    part(r, "ear_r", (58, -144))
    ear(r, eb, et, 16, "$fur", "$inner", 3, False)
    r.draw("front")
    ear(r, (-10, -146), (-31, -188), 16, "$fur", "$inner", 3, False)
    r.draw()
    part(r, "tail_1", (-58, -96)).poly(seg((-58, -96), (-76, -82), 8, 7, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-76, -82)).poly(seg((-76, -82), (-81, -58), 7, 6, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-81, -58)).poly([[-87, -62], [-76, -62], [-74, -48], [-80, -36], [-87, -48]], "$mane")
    r.draw("front").draw()
    for s, dx, far in (("l", -11, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 38 + dx, -40 + dx * 0.6
        fxf = 15 if far else -15
        part(r, f"arm_upper_{s}", (fx, -68)).poly(seg((fx, -70), (fx, -46), 18, 13, ext=8), fill)
        r.draw("front").poly(seg((fxf, -66), (fxf, -46), 13, 12, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -46)).poly(seg((fx, -46), (fx + 1, -11), 12, 10.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -46), (fxf, -11), 12, 10.5, ext=3), "$fur").draw()
        hf = [[fx - 6, 0], [fx - 5, -9], [fx + 7, -9], [fx + 9, 0]]
        part(r, f"hand_{s}", (fx + 1, -11)).poly([[fx - 6, 0], [fx - 4.5, -14], [fx + 6.5, -14], [fx + 9, 0]],
                                                  fill)
        r.poly(hf, hoof, **NONE)
        fhf = [[fxf - 7, 0], [fxf - 6.5, -9], [fxf + 6.5, -9], [fxf + 7, 0]]
        r.draw("front").poly([[fxf - 7, 0], [fxf - 5.5, -14], [fxf + 5.5, -14], [fxf + 7, 0]], "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 29 if far else -29
        thigh = [[hx + 18, -96], [hx + 11, -66], [hx + 4, -48], [hx - 10, -46], [hx - 15, -66], [hx - 18, -88]]
        part(r, f"leg_upper_{s}", (hx, -80)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -60), (hfx, -46), 11, 10, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 4, -48)).poly(seg((hx - 4, -48), (hx + 1, -11), 12, 10.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -46), (hfx, -11), 10, 9.5, ext=3), "$fur.shade").draw()
        hh = [[hx - 5, 0], [hx - 4, -9], [hx + 8, -9], [hx + 10, 0]]
        part(r, f"foot_{s}", (hx + 1, -11)).poly([[hx - 5, 0], [hx - 4.5, -14], [hx + 6.5, -14], [hx + 10, 0]],
                                                  fill)
        r.poly(hh, hoof, **NONE)
        fhh = [[hfx - 6, 0], [hfx - 5.5, -9], [hfx + 5.5, -9], [hfx + 6, 0]]
        r.draw("front").poly([[hfx - 6, 0], [hfx - 5, -13], [hfx + 5, -13], [hfx + 6, 0]], "$fur.shade")
        r.poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real donkey contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[10, -111], [-20, -112], [-40, -113], [-56, -110], [-68, -103], [-75, -92], [-76, -80],
            [-72, -70], [-61, -64], [-42, -61], [-20, -59], [12, -59], [16, -84]]
    chest = [[-14, -96], [0, -111], [16, -112], [30, -114], [42, -110], [54, -98], [58, -84], [55, -71],
             [46, -63], [28, -58], [-14, -59], [-18, -78]]
    part(r, "hips", (-34, -86)).poly(hips, "$fur", smooth=True)
    r.poly([[-72, -70], [-61, -64], [-42, -61], [-20, -59], [12, -59], [12, -64], [-20, -66], [-42, -68],
            [-64, -72]], "$fur.shade", smooth=True, **NONE)
    r.ellipse(-46, -104, 11, 2.8, "$fur.light", rotate=-6, **NONE)
    r.draw("front")
    barrel = [[-22, -112], [22, -112], [34, -103], [40, -86], [36, -68], [26, -61], [-26, -61], [-36, -68],
              [-40, -86], [-34, -103]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[40, -82], [36, -68], [26, -61], [14, -62], [32, -69], [38, -82]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "chest", (22, -86)).poly(chest, "$fur", smooth=True)
    r.poly([[-14, -59], [28, -58], [46, -63], [52, -67], [44, -68], [28, -65], [-14, -66]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    brisket = [[-16, -112], [16, -112], [26, -103], [28, -91], [26, -76], [18, -66], [-18, -66], [-26, -76],
               [-28, -91], [-26, -103]]
    r.poly(brisket, "$fur", smooth=True)
    r.poly([[27, -88], [26, -76], [18, -66], [4, -66], [20, -73], [24, -88]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    neck = [[26, -114], [40, -124], [54, -134], [68, -142], [80, -142], [88, -130], [86, -116], [76, -104],
            [66, -92], [56, -86], [38, -98]]
    part(r, "neck", (48, -108)).poly(neck, "$fur", smooth=True)
    r.poly([[86, -116], [76, -104], [66, -92], [62, -95], [72, -106], [82, -119]], "$fur.shade", smooth=True,
           **NONE)
    r.draw("front").poly([[-20, -100], [-12, -136], [12, -136], [20, -100]], "$fur", smooth=True)
    r.poly([[10, -132], [12, -136], [20, -100], [13, -100]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    mane = [[76, -150], [66, -151], [54, -144], [42, -136], [30, -128], [18, -119], [22, -112], [34, -118],
            [48, -128], [62, -137], [74, -141]]
    part(r, "mane", (50, -134)).poly(mane, "$mane", smooth=True)
    r.draw("front").draw()
    head = [[66, -146], [76, -154], [88, -150], [98, -138], [107, -124], [115, -114], [121, -105], [121, -96],
            [114, -90], [104, -90], [94, -95], [82, -101], [70, -112], [64, -126], [63, -136]]
    muz = [[110, -119], [115, -114], [121, -105], [121, -96], [114, -90], [104, -90], [99, -93], [103, -106]]
    part(r, "head", (72, -136)).poly(head, "$fur", smooth=True).poly(muz, "$muzzle", smooth=True)
    r.ellipse(80, -138, 7.5, 6, "$muzzle", rotate=-35, **NONE)
    r.ellipse(116, -106, 2.8, 1.8, "$nose", rotate=-45, **NONE)
    r.ellipse(76, -147, 6, 1.6, "$fur.light", rotate=-30, **NONE)
    r.line([[119, -94], [113, -93], [107, -94.5]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -158], [12, -158], [17, -148], [17, -134], [14, -118], [12, -104], [13, -96], [0, -91]])
    fm = sym([[0, -112], [12, -112], [14, -103], [12, -94], [0, -90]])
    r.poly(fh, "$fur", smooth=True).poly(fm, "$muzzle", smooth=True)
    for m in (1, -1):
        r.ellipse(m * 9.5, -136, 5.5, 5, "$muzzle", **NONE)
    r.poly([[17, -136], [14, -118], [12.5, -112], [9, -112], [12, -122], [14.5, -136]], "$fur.shade",
           smooth=True, **NONE)
    for m in (1, -1):
        r.ellipse(m * 6, -101, 2.3, 1.9, "$nose", rotate=m * 25, **NONE)
    r.ellipse(-9, -150, 1.4, 4, "$fur.light", rotate=15, **NONE)
    r.line([[-5, -94], [0, -93], [5, -94]], "$line", 1.6)
    r.draw()
    eyes(r, 81, -138, (-9.5, 9.5), -136, lambda r_, x, y: D._eye_oval(r_, x, y, 46),
         lambda r_, x, y: D._blink(2)(r_, x, y, 42))
    eb, et = (72, -150), (66, -204)
    part(r, "ear_l", (66, -150))
    ear(r, (eb[0] - 7, eb[1] + 2), (et[0] - 8, et[1] + 3), 15, "$fur.shade", "$inner", 10, True, step=3,
        shade=True)
    r.draw("front")
    ear(r, (8, -156), (30, -204), 14, "$fur", "$inner", 10, True, step=3)
    r.draw()
    part(r, "ear_r", (72, -150))
    ear(r, eb, et, 15, "$fur", "$inner", 10, True, step=3)
    r.draw("front")
    ear(r, (-8, -156), (-30, -204), 14, "$fur", "$inner", 10, True, step=3)
    r.draw()
    # tail: a thin rope of coat from the croup, hanging to the hock, a dark switch of hair at the end
    part(r, "tail_1", (-72, -100)).poly([[-70, -106], [-78, -100], [-84, -88], [-79, -85], [-71, -95]], "$fur",
                                        smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-81, -87)).poly([[-78, -90], [-85, -89], [-88, -74], [-87.5, -58], [-83.5, -58],
                                        [-82, -74]], "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_3", (-85, -60)).poly([[-81, -64], [-89, -64], [-92, -52], [-90, -40], [-86, -28], [-83, -38],
                                        [-80, -52]], "$mane", smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 40 + dx, -51 + dx * 0.8
        fxf = 13 if far else -13
        part(r, f"arm_upper_{s}", (fx, -84))
        r.poly([[fx - 12, -88], [fx + 12, -90], [fx + 8, -64], [fx + 5, -46], [fx - 5, -46], [fx - 9, -64]], fill,
               smooth=True)
        r.draw("front").poly(seg((fxf, -76), (fxf, -46), 13, 10, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -46)).poly(seg((fx, -48), (fx + 1, -14), 9, 8, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -46), (fxf, -14), 9.5, 8.5, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -14))
        r.poly([[fx - 4, -18], [fx + 5.5, -18], [fx + 6.5, -10], [fx + 7.5, -7], [fx - 3, -7], [fx - 4.5, -12]],
               fill, smooth=True)
        hf = [[fx - 3.5, 0], [fx - 3, -8], [fx + 6, -8], [fx + 8, 0]]
        r.poly(hf, fill).poly(hf, hoof, **NONE)
        fhf = [[fxf - 5.5, 0], [fxf - 5, -8], [fxf + 5, -8], [fxf + 5.5, 0]]
        r.draw("front").poly(seg((fxf, -16), (fxf, -7), 8.5, 9, ext=2), "$fur", smooth=True).poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 24 if far else -24
        bk = 7 if far else 0
        thigh = [[hx + 22, -104], [hx + 14, -74], [hx + 6, -56], [hx + 2, -44], [hx - 9, -44], [hx - 13, -56],
                 [hx - 22 + bk * 0.6, -76], [hx - 25 + bk, -96]]
        part(r, f"leg_upper_{s}", (hx, -86)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -66), (hfx, -46), 11, 9, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 3, -46)).poly(seg((hx - 3, -48), (hx + 1, -14), 9, 8, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -46), (hfx, -14), 8.5, 7.5, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -14))
        r.poly([[hx - 4, -18], [hx + 5.5, -18], [hx + 6.5, -10], [hx + 7.5, -7], [hx - 3, -7], [hx - 4.5, -12]],
               fill, smooth=True)
        hh = [[hx - 3.5, 0], [hx - 3, -8], [hx + 6, -8], [hx + 8, 0]]
        r.poly(hh, fill).poly(hh, hoof, **NONE)
        fhh = [[hfx - 5, 0], [hfx - 4, -8], [hfx + 4, -8], [hfx + 5, 0]]
        r.draw("front").poly(seg((hfx, -16), (hfx, -7), 7.5, 8.5, ext=2), "$fur.shade", smooth=True)
        r.poly(fhh, "$fur.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#9aa3ad", "mane": "#5d606a", "muzzle": "#fff3dc", "inner": "#fff3dc", "hoof": "#5d606a",
                "nose": "#4a4f5a", "eye": "#2b2118", "line": "#2e3238"},
    "simple": {"fur": "#9aa3ad", "mane": "#5a5f6a", "muzzle": "#fff3dc", "inner": "#fff3dc", "hoof": "#4a4f5a",
               "nose": "#4a4f5a", "eye": "#2b2118", "line": "#4f555e"},
    "professional": {"fur": "#8f8a86", "mane": "#5d5753", "muzzle": "#ece6dc",
                     "inner": "#e6dccf", "hoof": "#4a4f5a", "nose": "#3a3634", "eye": "#262b33", "line": "#3a3836"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
DEPTH = {"rounded": 70, "simple": 66, "professional": 55}


def _build_body(style: str) -> Rig:
    """One style of the donkey: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Donkey", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=H_CM, **META)
    r = DRAW[style](r)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0)), "d": DEPTH[style]})
    r.data["description"] = (f"{style.capitalize()} grey donkey with long dark-tipped ears, a white muzzle, a short "
                             "upright mane and a tufted tail, side view facing right; front view; walks with the "
                             "hoofed four-beat gait, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "donkey"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"donkey-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
