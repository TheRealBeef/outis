#!/usr/bin/env python3
"""The skunk in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/raccoon.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/skunk.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/skunk.py --style simple --save  # check, and save when the self-check is clear

Skunk on all fours: a low black body with the rump higher than the shoulders, a small pointed head, short
legs, a white blaze up the forehead that runs over the crown and along the back, and the signature: a huge
bushy tail raised over the back with a white stripe along it (tail_1..tail_3). Front view: the head over the
chest, the blaze between the eyes, the white saddle showing either side of the head, forelegs apart, the
raised plume rising behind to one side. Rig coords face right, y down, ground at y 0; _r = near side (z >
0), _l = far side (shade tone, set back).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, chord_split, clip, convex, crescent, ellipse_points, split_pieces  # noqa: E402

META = dict(id="skunk", name="skunk", emoji="1F9A8", group="animals_nature", subgroup="animal-mammal",
            tags=["skunk", "animal", "mammal", "wild", "striped", "smelly", "night"], kind="creature",
            template="quadruped", plan="paw", drawn="side", main="fur", tier=2)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", -6), "tail_2": ("tail_1", -5),
    "tail_3": ("tail_2", -4),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -16, "tail_2": -15, "tail_3": -14, "ear_l": 3, "ear_r": 3}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}
TAIL = ("tail_1", "tail_2", "tail_3")
REAL_H = 40


def part(r, pid, joint, z=None):
    parent, z0 = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z0 if z is None else z)


def front_view(r, z=None, fpts=None):
    """fpts: the front tail's joints (the tail pivots where the front view draws it)."""
    z = FRONT_Z if z is None else z
    fj = {pid: {"joint_x": fpts[i][0], "joint_y": fpts[i][1]} for i, pid in enumerate(TAIL)} if fpts else {}
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": z[p["id"]]} if p["id"] in z else {}), **fj.get(p["id"], {})}
    return r.view("front", pose)


def sym(half, cx=0.0):
    """A symmetric outline from its right half (top to bottom, x >= cx)."""
    return [[x, y] for x, y in half] + [[2 * cx - x, y] for x, y in reversed(half)]


def rnd(pts):
    return [[round(x, 2), round(y, 2)] for x, y in pts]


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


def joined(a, b, w0, w1, ext=5.0, n=10):
    """A tail piece with round-cut ends (convex: the quad plus its end discs as facets), so pieces stay joined
    round a bend and markings clipped to it run on across the joint."""
    return [[round(x, 2), round(y, 2)] for x, y in convex(seg(a, b, w0, w1, ext) + facets(a[0], a[1], w0 / 2, w0 / 2, n)
                                                          + facets(b[0], b[1], w1 / 2, w1 / 2, n))]


def cap_pts(a, b, ra, rb, inset=0.0):
    """A capsule's outline as a convex polygon (markings are clipped to it), `inset` px inside."""
    return convex(ellipse_points(a[0], a[1], ra - inset, ra - inset, 24)
                  + ellipse_points(b[0], b[1], rb - inset, rb - inset, 24))


def facets(cx, cy, rx, ry, n=8, rot=0.0):
    """A round thing as n flat facets (simple)."""
    return [[cx + rx * math.cos(math.radians(rot + 360 * i / n)), cy + ry * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def band(pts, ws, off=0.0):
    """A band along a centre line (pts) with widths ws, shifted `off` px to the left of travel (y down)."""
    left, right = [], []
    n = len(pts)
    for i, ((x, y), w) in enumerate(zip(pts, ws)):
        a, b = pts[max(i - 1, 0)], pts[min(i + 1, n - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = dy / d, -dx / d
        cx, cy = x + nx * off, y + ny * off
        left.append([cx + nx * w / 2, cy + ny * w / 2])
        right.append([cx - nx * w / 2, cy - ny * w / 2])
    return left + right[::-1]


def mark(r, pts, window, fill, smooth=False):
    """A stroke-none marking kept inside its part (clipped to the convex window)."""
    pc = clip(pts, window)
    for piece in (split_pieces(pc) if pc else []):
        if len(piece) >= 3:
            r.poly(rnd(piece), fill, smooth=smooth, **NONE)


def tail_stripe(pts, ws, k, off, tip):
    """The white stripe of the WHOLE tail as one band (k x the tail's width, shifted off x the width to the left of
    travel), running on `tip` px past the last joint; each piece shows its share of it (clip to the piece), so the
    stripe runs on unbroken across the joints."""
    (ax, ay), (bx, by) = pts[-2], pts[-1]
    d = math.hypot(bx - ax, by - ay) or 1.0
    cl = list(pts) + [(bx + (bx - ax) / d * tip, by + (by - ay) / d * tip)]
    wl = list(ws) + [ws[-1] * 0.5]
    fine, fw = [], []
    for i in range(len(cl) - 1):
        for j in range(6):
            t = j / 6
            fine.append((cl[i][0] + (cl[i + 1][0] - cl[i][0]) * t, cl[i][1] + (cl[i + 1][1] - cl[i][1]) * t))
            fw.append(wl[i] + (wl[i + 1] - wl[i]) * t)
    fine.append(cl[-1])
    fw.append(wl[-1])
    left, right = [], []
    for i, ((x, y), w) in enumerate(zip(fine, fw)):
        a, b = fine[max(i - 1, 0)], fine[min(i + 1, len(fine) - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        dd = math.hypot(dx, dy) or 1.0
        nx, ny = dy / dd, -dx / dd
        cx, cy = x + nx * w * off, y + ny * w * off
        left.append([cx + nx * w * k / 2, cy + ny * w * k / 2])
        right.append([cx - nx * w * k / 2, cy - ny * w * k / 2])
    return left + right[::-1]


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
    part(r, "hips", (-12, -44)).ellipse(-12, -46, 30, 20, "$fur")
    r.poly(rnd(crescent(-12, -46, 29, 19, 198, 322, 8)), "$white", smooth=True, **NONE)
    r.draw("front").ellipse(0, -42, 25, 20, "$fur")
    r.poly(rnd(crescent(0, -42, 24, 19, 196, 344, 7)), "$white", smooth=True, **NONE).draw()
    part(r, "chest", (16, -40)).ellipse(16, -40, 20, 15, "$fur")
    r.poly(rnd(crescent(16, -40, 19, 14, 232, 300, 5)), "$white", smooth=True, **NONE)
    r.draw("front").ellipse(0, -36, 20, 16, "$fur").draw()
    part(r, "neck", (30, -48))
    r.draw("front").draw()
    part(r, "head", (32, -50)).circle(40, -54, 17, "$fur")
    r.ellipse(55, -47, 11, 7.5, "$fur", rotate=14)
    r.ellipse(63.5, -45.5, 3.6, 3.1, "$nose", **NONE)
    mark(r, band([(55, -57), (48, -64), (39, -68), (28, -66), (22, -60)], [3.4, 5, 7, 8, 8], 0),
         ellipse_points(40, -54, 16.2, 16.2, 36), "$white", smooth=True)
    r.draw("front")
    r.circle(0, -58, 19, "$fur")
    r.ellipse(0, -47, 9.5, 7.5, "$fur")
    mark(r, band([(0, -76), (0, -68), (0, -58), (0, -52)], [8, 6, 4, 3], 0), ellipse_points(0, -58, 18.2, 18.2, 36),
         "$white", smooth=True)
    r.ellipse(0, -49.5, 4.4, 3.4, "$nose", **NONE)
    r.draw()
    eyes(r, 47, -55, (-8.5, 8.5), -59, lambda r_, x, y: RD.eye(r_, x, y, 3.4, 4.4),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.4))
    part(r, "ear_l", (30, -66)).circle(29, -70, 6.5, "$fur.shade")
    r.draw("front").circle(14, -73, 7, "$fur").draw()
    part(r, "ear_r", (35, -68)).circle(34, -71, 6.5, "$fur")
    r.draw("front").circle(-14, -73, 7, "$fur").draw()
    # tail: the signature: a huge bushy plume raised over the back, the white stripe running up it (each piece
    # over the one before: the stripe starts on tail_2 and runs under the white tip, tail_3, so it never
    # crosses a piece's edge)
    pts = [(-34, -56), (-46, -68), (-60, -94), (-52, -114)]
    rad = [9, 13, 16, 4]
    fpts = [(14, -46), (24, -58), (38, -86), (30, -106)]
    stripe = tail_stripe(pts[:3], [r_ * 2 for r_ in rad[:3]], 0.42, 0.04, rad[2])
    fstripe = tail_stripe(fpts[:3], [r_ * 2 for r_ in rad[:3]], 0.42, -0.04, rad[2])
    for i, pid in enumerate(TAIL):
        fill = ("$fur.shade", "$fur", "$white")[i]
        ra, rb = rad[i], rad[i + 1]
        part(r, pid, pts[i]).capsule(pts[i], pts[i + 1], ra, rb, fill)
        if i == 1:
            mark(r, stripe, cap_pts(pts[i], pts[i + 1], rad[i], rad[i + 1], 0.5), "$white")
        r.draw("front").capsule(fpts[i], fpts[i + 1], ra, rb, ("$fur", "$fur", "$white")[i])
        if i == 1:
            mark(r, fstripe, cap_pts(fpts[i], fpts[i + 1], rad[i], rad[i + 1], 0.5), "$white")
        r.draw()
    RD.quad_legs(r, fx=18, hx=-18, top_f=-34, top_h=-42, X=0, limb=6.5, low="$fur", paw="$fur", knee=-24,
                 thigh=(15, 13), front_sep=11, hind_sep=21)
    r.data["merge_outline"] = ["leg_upper_r"]
    fz = dict(RD.QUAD_FRONT_Z)
    fz.update({"ear_l": 3, "ear_r": 3, "tail_1": -16, "tail_2": -15, "tail_3": -14})
    return front_view(r, fz, fpts)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat paws, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[-44, -34], [-46, -48], [-38, -62], [-24, -68], [-6, -67], [8, -60], [10, -28], [-18, -25], [-36, -27]]
    chest = [[-4, -58], [12, -56], [24, -50], [31, -41], [29, -31], [20, -25], [-4, -25]]
    part(r, "hips", (-16, -44)).poly(hips, "$fur")
    _, dark = chord_split(hips, (-50, -26), (16, -42), least=4)
    if dark:
        r.poly(rnd(dark), "$fur.shade", **NONE)
    mark(r, [[-42, -50], [-36, -63], [-24, -70], [-6, -69], [10, -62], [8, -56], [-6, -61], [-22, -62],
             [-33, -57], [-40, -46]], convex(hips), "$white")
    r.draw("front")
    barrel = [[-16, -60], [16, -60], [24, -53], [27, -40], [22, -26], [-22, -26], [-27, -40], [-24, -53]]
    r.poly(barrel, "$fur")
    _, fdark = chord_split(barrel, (-10, -20), (30, -46), least=4)
    if fdark:
        r.poly(rnd(fdark), "$fur.shade", **NONE)
    mark(r, [[-26, -50], [-22, -58], [-14, -62], [14, -62], [22, -58], [26, -50], [18, -52], [12, -56],
             [-12, -56], [-18, -52]], barrel, "$white")
    r.draw()
    part(r, "chest", (14, -42)).poly(chest, "$fur")
    _, cdark = chord_split(chest, (4, -22), (36, -40), least=4)
    if cdark:
        r.poly(rnd(cdark), "$fur.shade", **NONE)
    mark(r, [[-6, -61], [12, -59], [24, -53], [22, -49], [11, -53], [-6, -55]], chest, "$white")
    r.draw("front").draw()
    part(r, "neck", (28, -50))
    r.draw("front").draw()
    head = [[22, -58], [25, -67], [34, -73], [46, -72], [55, -64], [68, -52], [67, -47], [57, -42], [42, -40],
            [29, -45]]
    part(r, "head", (30, -52)).poly(head, "$fur")
    _, hdark = chord_split(head, (30, -36), (72, -54), least=4)
    if hdark:
        r.poly(rnd(hdark), "$fur.shade", **NONE)
    mark(r, [[22, -62], [26, -69], [34, -75], [47, -74], [57, -63], [54, -60], [45, -67], [35, -67], [27, -61]],
         head, "$white")
    r.poly([[63, -53], [68.5, -51.5], [68, -47], [63, -48]], "$nose", **NONE)
    r.draw("front")
    fh = sym([[0, -78], [11, -76], [19, -68], [21, -57], [15, -48], [7, -42], [0, -41]])
    r.poly(fh, "$fur")
    mark(r, sym([[0, -80], [5, -79], [3, -62], [2, -56], [0, -55]]), fh, "$white")
    r.poly([[-4, -52], [4, -52], [3.4, -47.5], [-3.4, -47.5]], "$nose", **NONE)
    r.draw()
    eyes(r, 47, -56, (-8.5, 8.5), -60, lambda r_, x, y: D._eye_plain(r_, x, y, 34),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 34))
    part(r, "ear_l", (28, -68)).poly(facets(28, -72, 6.5, 7, 6, 0), "$fur.shade")
    r.draw("front").poly(facets(14, -74, 7, 7.5, 6, 0), "$fur").draw()
    part(r, "ear_r", (34, -70)).poly(facets(34, -74, 7, 7.5, 6, 0), "$fur")
    r.draw("front").poly(facets(-14, -74, 7, 7.5, 6, 0), "$fur").draw()
    pts = [(-40, -58), (-50, -70), (-64, -98), (-56, -118)]
    w = [15, 22, 30, 5]
    fpts = [(14, -48), (24, -60), (38, -88), (30, -108)]
    stripe = tail_stripe(pts[:3], w[:3], 0.42, 0.04, w[2] / 2)
    fstripe = tail_stripe(fpts[:3], w[:3], 0.42, -0.04, w[2] / 2)
    for i, pid in enumerate(TAIL):
        wa, wb = w[i], w[i + 1]
        q = joined(pts[i], pts[i + 1], wa, wb, ext=5, n=6)
        part(r, pid, pts[i]).poly(rnd(q), ("$fur.shade", "$fur", "$white")[i])
        if i == 1:
            mark(r, stripe, q, "$white")
        r.draw("front")
        fq = joined(fpts[i], fpts[i + 1], wa, wb, ext=5, n=6)
        r.poly(rnd(fq), ("$fur", "$fur", "$white")[i])
        if i == 1:
            mark(r, fstripe, fq, "$white")
        r.draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$fur.shade" if far else "$fur"
        fx, hx = 18 + dx, -24 + dx
        fxf = 11 if far else -11
        part(r, f"arm_upper_{s}", (fx, -40)).poly(rnd(seg((fx, -44), (fx, -26), 11, 9.5, ext=4)), fill)
        r.draw("front").poly(rnd(seg((fxf, -36), (fxf, -24), 10, 9.5, ext=2)), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -26)).poly(rnd(seg((fx, -26), (fx + 1, -8), 9.5, 8, ext=3)), fill)
        r.draw("front").poly(rnd(seg((fxf, -24), (fxf, -8), 9.5, 8.5, ext=3)), "$fur").draw()
        part(r, f"hand_{s}", (fx + 1, -8)).poly([[fx - 4, 0], [fx - 3.5, -10], [fx + 5, -10], [fx + 9, -3],
                                                 [fx + 9, 0]], paw)
        r.draw("front").poly([[fxf - 6, 0], [fxf - 5.5, -9], [fxf + 5.5, -9], [fxf + 6, 0]], "$fur").draw()
        hfx = 22 if far else -22
        thigh = [[hx + 13, -60], [hx + 11, -42], [hx + 6, -29], [hx - 6, -29], [hx - 15, -40], [hx - 16, -54]]
        part(r, f"leg_upper_{s}", (hx, -46)).poly(thigh, fill)
        r.draw("front").poly(rnd(seg((hfx, -38), (hfx, -24), 10.5, 9.5, ext=2)), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -29)).poly(rnd(seg((hx, -31), (hx + 1, -8), 9.5, 8, ext=3)), fill)
        r.draw("front").poly(rnd(seg((hfx, -24), (hfx, -8), 9.5, 8.5, ext=3)), "$fur.shade").draw()
        part(r, f"foot_{s}", (hx + 1, -8)).poly([[hx - 6, 0], [hx - 5.5, -10], [hx + 8, -10], [hx + 14, -3],
                                                 [hx + 14, 0]], paw)
        r.draw("front").poly([[hfx - 6, 0], [hfx - 5.5, -9], [hfx + 5.5, -9], [hfx + 6, 0]], "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


# ── professional: real skunk contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[-48, -30], [-52, -42], [-46, -56], [-32, -66], [-12, -68], [6, -63], [16, -55], [18, -24],
            [-14, -20], [-38, -22]]
    chest = [[-4, -60], [14, -57], [28, -52], [38, -44], [42, -35], [37, -25], [22, -21], [-4, -21]]
    part(r, "hips", (-18, -42)).poly(hips, "$fur", smooth=True)
    r.poly([[-46, -27], [-38, -22], [-14, -20], [14, -21], [14, -28], [-14, -27], [-36, -29], [-48, -35]],
           "$fur.shade", smooth=True, **NONE)
    mark(r, [[-50, -46], [-45, -58], [-32, -68], [-12, -70], [8, -65], [18, -57], [12, -55], [-2, -60], [-14, -62],
             [-30, -60], [-42, -52]], convex(hips), "$white", smooth=True)
    r.draw("front")
    barrel = [[-16, -58], [16, -58], [24, -48], [26, -36], [21, -24], [-21, -24], [-26, -36], [-24, -48]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[26, -38], [21, -24], [8, -24], [19, -31], [24, -40]], "$fur.shade", smooth=True, **NONE)
    mark(r, [[-25, -46], [-20, -55], [-14, -60], [14, -60], [20, -55], [25, -46], [18, -49], [12, -54],
             [-12, -54], [-18, -49]], barrel, "$white", smooth=True)
    r.draw()
    part(r, "chest", (16, -40)).poly(chest, "$fur", smooth=True)
    mark(r, [[-6, -62], [14, -59], [28, -54], [26, -50], [13, -54], [-6, -56]], convex(chest), "$white", smooth=True)
    r.draw("front").draw()
    part(r, "neck", (32, -48))
    r.draw("front").draw()
    head = [[30, -54], [34, -63], [44, -68], [54, -66], [62, -59], [72, -52], [78, -48], [78, -44], [72, -42],
            [60, -40], [46, -39], [36, -43]]
    part(r, "head", (38, -50)).poly(head, "$fur", smooth=True)
    r.poly([[38, -42], [48, -40], [62, -41], [74, -43], [70, -41], [58, -39.6], [46, -39.4], [37, -43]],
           "$fur.shade", smooth=True, **NONE)
    mark(r, [[29, -58], [33, -66], [44, -71], [55, -69], [66, -57], [72, -52], [66, -53], [56, -61], [46, -64],
             [36, -62], [31, -56]], convex(head), "$white", smooth=True)
    r.ellipse(42, -63, 4, 1.2, "$fur.light", rotate=-14, **NONE)
    r.ellipse(76.5, -46.5, 2.6, 2.3, "$nose", **NONE)
    r.draw("front")
    fh = sym([[0, -74], [10, -72], [17, -64], [19, -55], [13, -46], [6, -41], [0, -40]])
    r.poly(fh, "$fur", smooth=True)
    mark(r, sym([[0, -76], [4, -75], [2.4, -60], [1.6, -54], [0, -53]]), fh, "$white", smooth=True)
    r.ellipse(-8, -68, 3, 0.9, "$fur.light", rotate=-14, **NONE)
    r.ellipse(0, -47, 3, 2.3, "$nose", **NONE)
    r.draw()
    eyes(r, 52, -55, (-7.5, 7.5), -58, lambda r_, x, y: D._eye_oval(r_, x, y, 36),
         lambda r_, x, y: D._blink(2)(r_, x, y, 32))
    part(r, "ear_l", (36, -64)).ellipse(35, -67, 4.5, 5.5, "$fur.shade", rotate=-14)
    r.draw("front").ellipse(13, -70, 5, 5.5, "$fur", rotate=14).draw()
    part(r, "ear_r", (40, -65)).ellipse(40, -68.5, 5, 6, "$fur", rotate=-14)
    r.draw("front").ellipse(-13, -70, 5, 5.5, "$fur", rotate=-14).draw()
    pts = [(-44, -50), (-54, -62), (-68, -94), (-63, -112)]
    w = [16, 22, 27, 4]
    fpts = [(14, -46), (24, -58), (38, -86), (33, -104)]
    stripe = tail_stripe(pts[:3], w[:3], 0.38, 0.04, w[2] / 2)
    fstripe = tail_stripe(fpts[:3], w[:3], 0.38, -0.04, w[2] / 2)
    for i, pid in enumerate(TAIL):
        wa, wb = w[i], w[i + 1]
        q = joined(pts[i], pts[i + 1], wa, wb, ext=5, n=10)
        part(r, pid, pts[i]).poly(rnd(q), ("$fur", "$fur", "$white")[i], smooth=True)
        if i == 1:
            mark(r, stripe, q, "$white")
        r.draw("front")
        fq = joined(fpts[i], fpts[i + 1], wa, wb, ext=5, n=10)
        r.poly(rnd(fq), ("$fur", "$fur", "$white")[i], smooth=True)
        if i == 1:
            mark(r, fstripe, fq, "$white")
        r.draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$fur.shade" if far else "$fur"
        fx, hx = 26 + dx, -26 + dx
        fxf = 10 if far else -10
        part(r, f"arm_upper_{s}", (fx, -38))
        r.poly([[fx - 8, -42], [fx + 7, -42], [fx + 5, -19], [fx - 4, -19]], fill, smooth=True)
        r.draw("front").poly(rnd(seg((fxf, -34), (fxf, -19), 8, 7, ext=2)), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -20)).poly(rnd(seg((fx, -21), (fx + 1, -7), 8.5, 7, ext=3)), fill,
                                                 smooth=True)
        r.draw("front").poly(rnd(seg((fxf, -19), (fxf, -7), 7, 6, ext=3)), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -7)).poly([[fx - 3.5, 0], [fx - 3.5, -8], [fx + 5, -8], [fx + 10, -2.5],
                                                 [fx + 10, 0]], paw, smooth=True)
        r.draw("front").poly([[fxf - 4.5, 0], [fxf - 4, -7], [fxf + 4, -7], [fxf + 4.5, 0]], "$fur",
                             smooth=True).draw()
        hfx = 21 if far else -21
        thigh = [[hx + 18, -56], [hx + 15, -38], [hx + 6, -22], [hx - 8, -20], [hx - 18, -32], [hx - 20, -46]]
        part(r, f"leg_upper_{s}", (hx, -42)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(rnd(seg((hfx, -32), (hfx, -19), 8, 7, ext=2)), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 3, -22)).poly(rnd(seg((hx - 3, -23), (hx - 6, -7), 9, 7.2, ext=3)), fill,
                                                     smooth=True)
        r.draw("front").poly(rnd(seg((hfx, -19), (hfx, -7), 7, 6, ext=3)), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx - 6, -7)).poly([[hx - 11, 0], [hx - 10.5, -8.5], [hx + 4, -7], [hx + 13, -2.5],
                                                 [hx + 13, 0]], paw, smooth=True)
        r.draw("front").poly([[hfx - 4.5, 0], [hfx - 4, -7], [hfx + 4, -7], [hfx + 4.5, 0]], "$fur.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


# agreed colours (items table: black fur, white blaze / saddle stripes / tail stripe, black nose and paws,
# dark eyes). A near-black main loses its ring on the dark theme, so rounded / simple take a lifted charcoal
# (as gorilla) and professional a deeper one; the ink goes darker still; paws stay the fur's tone (no darker
# stroked fill)
COLOURS = {
    "rounded": {"fur": "#575c68", "white": "#fff8ee", "nose": "#1f2228",
                "eye": "#1a1c21", "line": "#1d2027"},
    "simple": {"fur": "#53585f", "white": "#fff8ee", "nose": "#1f2228",
               "eye": "#1a1c21", "line": "#1b1e24"},
    "professional": {"fur": "#34373e", "white": "#f4f2ec", "nose": "#18191d",
                     "eye": "#121316", "line": "#15171b"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _size(r) -> dict:
    """size_cm from the drawing: REAL_H tall, w / d at the drawn side / front ratios (cartoon styles squash)."""
    x0, y0, x1, y1 = bounds(r.shapes())
    fr = []
    for p in r.data["parts"]:
        sw = (p.get("swaps") or {}).get("front")
        fr += (sw or {}).get("shapes") or []
    fx0, fy0, fx1, fy1 = bounds(fr)
    h = y1 - y0
    return {"h": REAL_H, "w": round(REAL_H * (x1 - x0) / h, 1), "d": round(REAL_H * (fx1 - fx0) / (fy1 - fy0), 1)}


def _build_body(style: str) -> Rig:
    """One style of the skunk: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Skunk", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r = DRAW[style](r)
    r.asset(size_cm=_size(r))
    r.data["description"] = (f"{style.capitalize()} black skunk with a white blaze and back stripe and a huge bushy "
                             "tail raised over its back, side view facing right; front view; walks, trots, blinks, "
                             "talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "skunk"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"skunk-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
