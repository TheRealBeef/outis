#!/usr/bin/env python3
"""The raccoon in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/chipmunk.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every
style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio
contours).

    python scripts/dev/assets/items/raccoon.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/raccoon.py --style simple --save  # check, and save when the self-check is clear

Raccoon on all fours: a grey body with the rump higher than the shoulders, a round head with a pointed white
muzzle, the black bandit mask across both eyes under white brows, small round ears with white rims, dark
paws, and the signature: a bushy tail with black rings and a black tip held out behind (tail_1..tail_3).
Front view: the head over the chest, the mask across both eyes, forelegs apart, hind paws peeking out wider,
the tail out to one side. Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far
side (shade tone, set back).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, chord_split, clip, convex, ellipse_points  # noqa: E402

META = dict(id="raccoon", name="raccoon", emoji="1F99D", group="animals_nature", subgroup="animal-mammal",
            tags=["raccoon", "animal", "mammal", "wild", "masked", "night"], kind="creature",
            template="quadruped", plan="paw", drawn="side", main="fur", tier=2)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", -4), "tail_2": ("tail_1", -5),
    "tail_3": ("tail_2", -6),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "tail_3": -14, "ear_l": 3, "ear_r": 3}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}
TAIL = ("tail_1", "tail_2", "tail_3")
REAL_H = 38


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


def mirror(pts, cx=0.0):
    return [[2 * cx - x, y] for x, y in pts]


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


def cap_pts(a, b, ra, rb, inset=0.0):
    """A capsule's outline as a convex polygon (rings are clipped to it), `inset` px inside."""
    return convex(ellipse_points(a[0], a[1], ra - inset, ra - inset, 24)
                  + ellipse_points(b[0], b[1], rb - inset, rb - inset, 24))


def facets(cx, cy, rx, ry, n=8, rot=0.0):
    """A round thing as n flat facets (simple)."""
    return [[cx + rx * math.cos(math.radians(rot + 360 * i / n)), cy + ry * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def rings(r, a, b, window, ts, width, fill, smooth=False):
    """Dark tail rings: bands across the a -> b axis at fractions ts (width px along it), clipped to the piece."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    nx, ny = -uy, ux
    for t in ts:
        cx, cy = a[0] + dx * t, a[1] + dy * t
        w = width / 2
        band = [[cx - ux * w + nx * 40, cy - uy * w + ny * 40], [cx + ux * w + nx * 40, cy + uy * w + ny * 40],
                [cx + ux * w - nx * 40, cy + uy * w - ny * 40], [cx - ux * w - nx * 40, cy - uy * w - ny * 40]]
        pc = clip(band, window)
        if pc:
            r.poly([[round(x, 2), round(y, 2)] for x, y in pc], fill, smooth=smooth, **NONE)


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
    part(r, "hips", (-14, -40)).ellipse(-14, -43, 30, 22, "$fur")
    r.draw("front").ellipse(0, -38, 25, 20, "$fur").draw()
    part(r, "chest", (14, -38)).ellipse(15, -38, 20, 17, "$fur")
    r.draw("front").ellipse(0, -34, 20, 17, "$fur").ellipse(0, -30, 11, 11, "$belly", **NONE).draw()
    part(r, "neck", (30, -48))
    r.draw("front").draw()
    part(r, "head", (32, -52)).circle(40, -60, 18, "$fur")
    r.ellipse(56, -52.5, 12, 8, "$fur", rotate=12)
    r.ellipse(56.5, -51.5, 9.5, 5.8, "$belly", rotate=12, **NONE)
    r.ellipse(64.5, -54, 3.6, 3.2, "$nose", **NONE)
    r.poly([[25, -60], [30, -67], [42, -70], [53, -66], [57, -59], [52, -55], [44, -55], [36, -57], [28, -55]],
           "$mask", smooth=True, **NONE)
    r.ellipse(47, -62, 6.4, 7.2, "$socket", **NONE)
    r.capsule([33, -71.5], [52, -70], 2.2, 2.4, "$belly", **NONE)
    r.line([[56, -46.5], [60, -45], [64, -47]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -60, 21, 19, "$fur")
    r.poly(sym([[0, -66], [10, -68], [20, -64], [21, -57], [15, -53], [6, -55], [0, -58]]), "$mask", smooth=True,
           **NONE)
    r.ellipse(-9, -61, 6.4, 7.2, "$socket", **NONE).ellipse(9, -61, 6.4, 7.2, "$socket", **NONE)
    r.capsule([-16, -71], [-4, -73], 2.2, 2.2, "$belly", **NONE).capsule([4, -73], [16, -71], 2.2, 2.2, "$belly",
                                                                        **NONE)
    r.ellipse(0, -49, 9.5, 7.5, "$belly", **NONE)
    r.ellipse(0, -53, 4.2, 3.4, "$nose", **NONE)
    r.line([[-4, -46.5], [0, -45], [4, -46.5]], "$line", 2.6)
    r.draw()
    eyes(r, 47, -62, (-9, 9), -61, lambda r_, x, y: RD.eye(r_, x, y, 3.6, 4.6),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.6))
    part(r, "ear_l", (27, -74)).circle(27, -80, 8.5, "$fur.shade")
    r.draw("front").circle(15, -78, 9, "$fur").circle(15, -77.5, 5.5, "$mask", **NONE).draw()
    part(r, "ear_r", (35, -76)).circle(35, -82, 9, "$fur").circle(35.5, -81.5, 5.5, "$inner", **NONE)
    r.draw("front").circle(-15, -78, 9, "$fur").circle(-15, -77.5, 5.5, "$mask", **NONE).draw()
    pts = [(-40, -50), (-58, -54), (-76, -50), (-90, -40)]
    rad = [7, 10, 10, 6.5]
    fpts = [(18, -32), (34, -36), (48, -30), (56, -18)]
    for i, pid in enumerate(TAIL):
        fill = "$fur.shade" if i == 0 else "$fur"
        part(r, pid, pts[i]).capsule(pts[i], pts[i + 1], rad[i], rad[i + 1], fill)
        win = cap_pts(pts[i], pts[i + 1], rad[i], rad[i + 1], 0.5)
        rings(r, pts[i], pts[i + 1], win, [0.62] if i < 2 else [0.3, 0.8], 5.5 if i < 2 else 6, "$ring")
        if i == 2:
            r.poly(clip([[-120, -80], [-84, -80], [-84, 0], [-120, 0]], win), "$ring", smooth=False, **NONE)
        r.draw("front").capsule(fpts[i], fpts[i + 1], rad[i], rad[i + 1], "$fur")
        fwin = cap_pts(fpts[i], fpts[i + 1], rad[i], rad[i + 1], 0.5)
        rings(r, fpts[i], fpts[i + 1], fwin, [0.62] if i < 2 else [0.3, 0.8], 5.5 if i < 2 else 6, "$ring")
        r.draw()
    RD.quad_legs(r, fx=16, hx=-20, top_f=-32, top_h=-40, X=0, limb=6.5, low="$fur", paw="$paw", knee=-22,
                 thigh=(15, 14), front_sep=11, hind_sep=21)
    r.data["merge_outline"] = ["leg_upper_r"]
    fz = dict(RD.QUAD_FRONT_Z)
    fz.update({"ear_l": 3, "ear_r": 3, "tail_1": -14, "tail_2": -14, "tail_3": -14})
    return front_view(r, fz, fpts)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat paws, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[-46, -32], [-48, -46], [-40, -60], [-26, -67], [-8, -66], [6, -60], [8, -24], [-20, -21], [-38, -24]]
    chest = [[-6, -60], [10, -57], [22, -50], [29, -40], [27, -30], [18, -23], [-6, -22]]
    part(r, "hips", (-18, -42)).poly(hips, "$fur")
    _, dark = chord_split(hips, (-52, -24), (14, -40), least=4)
    if dark:
        r.poly(dark, "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-14, -56], [14, -56], [23, -49], [26, -36], [21, -22], [-21, -22], [-26, -36], [-23, -49]]
    r.poly(barrel, "$fur")
    _, fdark = chord_split(barrel, (-10, -18), (28, -42), least=4)
    if fdark:
        r.poly(fdark, "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (14, -40)).poly(chest, "$fur")
    _, cdark = chord_split(chest, (4, -20), (34, -36), least=4)
    if cdark:
        r.poly(cdark, "$fur.shade", **NONE)
    r.draw("front")
    r.poly(sym([[0, -46], [8, -44], [10, -34], [6, -26], [0, -25]]), "$belly", **NONE).draw()
    part(r, "neck", (26, -50))
    r.draw("front").draw()
    head = [[22, -58], [26, -71], [38, -79], [50, -77], [58, -69], [70, -58], [70, -53], [60, -47], [44, -44],
            [30, -47]]
    part(r, "head", (30, -54)).poly(head, "$fur")
    _, hdark = chord_split(head, (34, -40), (72, -60), least=4)
    if hdark:
        r.poly(hdark, "$fur.shade", **NONE)
    r.poly([[46, -58], [58, -64], [69, -57.5], [69, -53.5], [60, -48], [48, -48]], "$belly", **NONE)
    r.poly([[24, -59], [29, -67], [42, -69], [54, -66], [58, -60], [52, -56], [42, -57], [32, -56], [25, -55]],
           "$mask", **NONE)
    r.poly(facets(47, -62, 5.6, 6.4, 8, 22.5), "$socket", **NONE)
    r.poly([[32, -74], [46, -75], [54, -71], [53, -68.5], [45, -71.5], [32, -71]], "$belly", **NONE)
    r.poly([[66, -59], [71, -57.5], [70.5, -53], [65.5, -54.5]], "$nose", **NONE)
    r.line([[53, -51.5], [57, -50.2], [61, -51.8]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -80], [11, -78], [19, -70], [22, -58], [16, -49], [7, -44], [0, -43]])
    r.poly(fh, "$fur")
    r.poly(sym([[0, -66], [10, -68], [20, -64], [21, -57], [15, -53], [6, -55], [0, -58]]), "$mask", **NONE)
    r.poly(facets(-9, -61, 5.6, 6.4, 8, 22.5), "$socket", **NONE).poly(facets(9, -61, 5.6, 6.4, 8, 22.5),
                                                                       "$socket", **NONE)
    r.poly([[-17, -71], [-4, -74], [-3, -71.5], [-16, -68.5]], "$belly", **NONE)
    r.poly(mirror([[-17, -71], [-4, -74], [-3, -71.5], [-16, -68.5]]), "$belly", **NONE)
    r.poly(sym([[0, -55], [9, -53], [11, -48], [6, -44.5], [0, -44]]), "$belly", **NONE)
    r.poly([[-3.8, -55], [3.8, -55], [3.2, -50.5], [-3.2, -50.5]], "$nose", **NONE)
    r.line([[-4, -47.5], [0, -46.5], [4, -47.5]], "$line", 2.4)
    r.draw()
    eyes(r, 47, -62, (-9, 9), -61, lambda r_, x, y: D._eye_plain(r_, x, y, 36),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 36))
    part(r, "ear_l", (28, -74)).poly(facets(27, -80, 8.5, 9, 6, 0), "$fur.shade")
    r.draw("front").poly(facets(15, -78, 9, 9.5, 6, 0), "$belly")
    r.poly(facets(15, -77.5, 5.5, 6, 6, 0), "$mask", **NONE).draw()
    part(r, "ear_r", (35, -76)).poly(facets(35, -82, 9, 9.5, 6, 0), "$fur")
    r.poly(facets(35.5, -81.5, 5.5, 6, 6, 0), "$inner", **NONE)
    r.draw("front").poly(facets(-15, -78, 9, 9.5, 6, 0), "$belly")
    r.poly(facets(-15, -77.5, 5.5, 6, 6, 0), "$mask", **NONE).draw()
    pts = [(-42, -48), (-60, -54), (-78, -50), (-94, -38)]
    w = [13, 19, 18, 9]
    fpts = [(18, -32), (34, -36), (48, -30), (56, -16)]
    for i, pid in enumerate(TAIL):
        fill = "$fur.shade" if i == 0 else "$fur"
        q = seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=4)
        part(r, pid, pts[i]).poly(q, fill)
        rings(r, pts[i], pts[i + 1], q, [0.62] if i < 2 else [0.3, 0.88], 5.5 if i < 2 else 6, "$ring")
        r.draw("front")
        fq = seg(fpts[i], fpts[i + 1], w[i], w[i + 1], ext=4)
        r.poly(fq, "$fur")
        rings(r, fpts[i], fpts[i + 1], fq, [0.62] if i < 2 else [0.3, 0.88], 5.5 if i < 2 else 6, "$ring")
        r.draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 18 + dx, -26 + dx
        fxf = 11 if far else -11
        part(r, f"arm_upper_{s}", (fx, -38)).poly(seg((fx, -42), (fx, -24), 11, 9.5, ext=4), fill)
        r.draw("front").poly(seg((fxf, -34), (fxf, -22), 10, 9.5, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -24)).poly(seg((fx, -24), (fx + 1, -8), 9.5, 8, ext=3), fill)
        r.draw("front").poly(seg((fxf, -22), (fxf, -8), 9.5, 8.5, ext=3), "$fur").draw()
        part(r, f"hand_{s}", (fx + 1, -8)).poly([[fx - 4, 0], [fx - 3.5, -10], [fx + 5, -10], [fx + 9, -3],
                                                 [fx + 9, 0]], paw)
        r.draw("front").poly([[fxf - 6, 0], [fxf - 5.5, -9], [fxf + 5.5, -9], [fxf + 6, 0]], "$paw").draw()
        hfx = 22 if far else -22
        thigh = [[hx + 13, -58], [hx + 11, -40], [hx + 6, -27], [hx - 6, -27], [hx - 15, -38], [hx - 16, -52]]
        part(r, f"leg_upper_{s}", (hx, -44)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -36), (hfx, -24), 10.5, 9.5, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -27)).poly(seg((hx, -29), (hx + 1, -8), 9.5, 8, ext=3), fill)
        r.draw("front").poly(seg((hfx, -24), (hfx, -8), 9.5, 8.5, ext=3), "$fur.shade").draw()
        part(r, f"foot_{s}", (hx + 1, -8)).poly([[hx - 6, 0], [hx - 5.5, -10], [hx + 8, -10], [hx + 14, -3],
                                                 [hx + 14, 0]], paw)
        r.draw("front").poly([[hfx - 6, 0], [hfx - 5.5, -9], [hfx + 5.5, -9], [hfx + 6, 0]], "$paw.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


# ── professional: real raccoon contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[-48, -30], [-52, -44], [-46, -58], [-32, -68], [-12, -70], [6, -65], [16, -56], [18, -24],
            [-14, -20], [-38, -22]]
    chest = [[-4, -62], [14, -59], [28, -54], [38, -46], [42, -36], [37, -26], [22, -21], [-4, -21]]
    part(r, "hips", (-18, -44)).poly(hips, "$fur", smooth=True)
    r.poly([[-46, -27], [-38, -22], [-14, -20], [14, -21], [14, -28], [-14, -27], [-36, -29], [-48, -35]],
           "$fur.shade", smooth=True, **NONE)
    r.ellipse(-18, -64, 9, 2.2, "$fur.light", rotate=6, **NONE)
    r.draw("front")
    barrel = [[-16, -58], [16, -58], [24, -48], [26, -36], [21, -24], [-21, -24], [-26, -36], [-24, -48]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[26, -38], [21, -24], [8, -24], [19, -31], [24, -40]], "$fur.shade", smooth=True, **NONE).draw()
    part(r, "chest", (16, -42)).poly(chest, "$fur", smooth=True)
    r.draw("front")
    r.poly(sym([[0, -48], [9, -46], [11, -36], [7, -28], [0, -27]]), "$fur.light", smooth=True, **NONE).draw()
    part(r, "neck", (34, -50))
    r.draw("front").draw()
    head = [[32, -56], [36, -66], [46, -72], [56, -71], [64, -65], [74, -58], [82, -54], [83, -50], [78, -47],
            [64, -44], [50, -42], [38, -46]]
    part(r, "head", (40, -54)).poly(head, "$fur", smooth=True)
    r.poly([[40, -51], [52, -53.5], [62, -53], [72, -51.5], [80, -52], [82.2, -50.2], [77.6, -47.6],
            [64, -44.8], [50, -42.9], [39.5, -46.5]], "$belly", smooth=True)
    r.poly([[36, -58], [40, -64], [50, -66], [60, -64], [68, -58.5], [62, -54.5], [54, -54.5], [46, -53.5],
            [38, -52.5]], "$mask", smooth=True, **NONE)
    r.poly([[42, -67], [52, -70], [62, -67.5], [61, -66], [52, -67.5], [43, -65.5]], "$belly", smooth=True)
    r.ellipse(54, -60, 4.2, 4.6, "$socket", **NONE)
    r.ellipse(50, -70, 5, 1.4, "$fur.light", rotate=-12, **NONE)
    r.ellipse(81.5, -51.5, 2.6, 2.3, "$nose", **NONE)
    r.line([[78, -45.5], [74, -44.6], [70, -45.4]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -76], [11, -74], [18, -66], [20, -56], [14, -47], [6, -42], [0, -41]])
    r.poly(fh, "$fur", smooth=True)
    r.poly(sym([[0, -64], [9, -65], [18, -61], [19, -55], [13, -52], [5, -54], [0, -57]]), "$mask", smooth=True,
           **NONE)
    r.poly(sym([[0, -54], [6, -53], [9, -48], [5, -43], [0, -42]]), "$belly", smooth=True)
    r.ellipse(-8, -59.5, 3.8, 4.2, "$socket", **NONE).ellipse(8, -59.5, 3.8, 4.2, "$socket", **NONE)
    r.poly([[-15, -67], [-4, -70], [-3, -68], [-14, -65]], "$belly", smooth=True)
    r.poly(mirror([[-15, -67], [-4, -70], [-3, -68], [-14, -65]]), "$belly", smooth=True)
    r.ellipse(-6, -73, 5, 1.4, "$fur.light", rotate=-10, **NONE)
    r.ellipse(0, -51, 2.8, 2.2, "$nose", **NONE)
    r.line([[-3.5, -45.5], [0, -44.7], [3.5, -45.5]], "$line", 1.6)
    r.draw()
    eyes(r, 54, -60, (-8, 8), -59.5, lambda r_, x, y: D._eye_oval(r_, x, y, 36),
         lambda r_, x, y: D._blink(2)(r_, x, y, 32))
    part(r, "ear_l", (40, -68)).ellipse(39, -74, 6, 7.5, "$fur.shade", rotate=-14)
    r.draw("front").ellipse(13, -74, 6.5, 7.5, "$belly", rotate=14)
    r.ellipse(13.3, -73.3, 4, 5, "$mask", rotate=14, **NONE).draw()
    part(r, "ear_r", (46, -70)).ellipse(46, -76, 6.5, 8, "$fur", rotate=-14)
    r.ellipse(46.4, -75.4, 3.6, 4.8, "$inner", rotate=-14, **NONE)
    r.draw("front").ellipse(-13, -74, 6.5, 7.5, "$belly", rotate=-14)
    r.ellipse(-13.3, -73.3, 4, 5, "$mask", rotate=-14, **NONE).draw()
    pts = [(-44, -46), (-62, -50), (-80, -44), (-94, -30)]
    w = [11, 17, 16, 7]
    fpts = [(18, -32), (32, -36), (44, -30), (52, -16)]
    for i, pid in enumerate(TAIL):
        q = seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=4)
        part(r, pid, pts[i]).poly(q, "$fur", smooth=True)
        rings(r, pts[i], pts[i + 1], q, [0.6] if i < 2 else [0.28, 0.85], 4.5 if i < 2 else 5, "$ring", smooth=True)
        r.draw("front")
        fq = seg(fpts[i], fpts[i + 1], w[i], w[i + 1], ext=4)
        r.poly(fq, "$fur", smooth=True)
        rings(r, fpts[i], fpts[i + 1], fq, [0.6] if i < 2 else [0.28, 0.85], 4.5 if i < 2 else 5, "$ring",
              smooth=True)
        r.draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 26 + dx, -26 + dx
        fxf = 10 if far else -10
        part(r, f"arm_upper_{s}", (fx, -38))
        r.poly([[fx - 8, -42], [fx + 7, -42], [fx + 5, -19], [fx - 4, -19]], fill, smooth=True)
        r.draw("front").poly(seg((fxf, -34), (fxf, -19), 8, 7, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -20)).poly(seg((fx, -21), (fx + 1, -7), 8.5, 7, ext=3), paw, smooth=True)
        r.draw("front").poly(seg((fxf, -19), (fxf, -7), 7, 6, ext=3), "$paw", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -7)).poly([[fx - 3.5, 0], [fx - 3.5, -8], [fx + 5, -8], [fx + 10, -2.5],
                                                 [fx + 10, 0]], paw, smooth=True)
        r.draw("front").poly([[fxf - 4.5, 0], [fxf - 4, -7], [fxf + 4, -7], [fxf + 4.5, 0]], "$paw",
                             smooth=True).draw()
        hfx = 21 if far else -21
        thigh = [[hx + 18, -58], [hx + 15, -38], [hx + 6, -22], [hx - 8, -20], [hx - 18, -32], [hx - 20, -48]]
        part(r, f"leg_upper_{s}", (hx, -42)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -32), (hfx, -19), 8, 7, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 3, -22)).poly(seg((hx - 3, -23), (hx - 6, -7), 9, 7.2, ext=3), paw,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -19), (hfx, -7), 7, 6, ext=3), "$paw.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx - 6, -7)).poly([[hx - 11, 0], [hx - 10.5, -8.5], [hx + 4, -7], [hx + 13, -2.5],
                                                 [hx + 13, 0]], paw, smooth=True)
        r.draw("front").poly([[hfx - 4.5, 0], [hfx - 4, -7], [hfx + 4, -7], [hfx + 4.5, 0]], "$paw.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


COLOURS = {
    "rounded": {"fur": "#9aa3ad", "belly": "#fff8ee", "mask": "#3a3f48", "socket": "#d9dde2", "ring": "#4a4f5a", "inner": "#6b717b",
                "paw": "#5d6570", "nose": "#2b2118", "eye": "#2b2118", "line": "#2c323a"},
    "simple": {"fur": "#9aa3ad", "belly": "#fff8ee", "mask": "#3a3f48", "socket": "#d9dde2", "ring": "#4a4f5a", "inner": "#6b717b",
               "paw": "#5d6570", "nose": "#2b2118", "eye": "#2b2118", "line": "#4d5560"},
    "professional": {"fur": "#9b9690", "belly": "#f4f1ea", "mask": "#34312f", "socket": "#d6d3cd",
                     "ring": "#4a4644", "inner": "#6e6a66", "paw": "#6e6862", "nose": "#2e2a27", "eye": "#262b33", "line": "#3e3a36"},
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
    """One style of the raccoon: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Raccoon", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r = DRAW[style](r)
    r.asset(size_cm=_size(r))
    r.data["description"] = (f"{style.capitalize()} grey raccoon with a black bandit mask, white muzzle and brows, "
                             "dark paws and a bushy black-ringed tail, side view facing right; front view; walks, "
                             "trots, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "raccoon"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"raccoon-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
