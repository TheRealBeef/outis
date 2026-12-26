#!/usr/bin/env python3
"""The dog in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/ Making assets): SKELETON + PROPS per style + joints(P) + draw_<style>(r, J, P) +
build(style).

    python scripts/dev/assets/items/dog.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/dog.py --style simple --save  # check, and save when the self-check is clear

Labrador-like golden dog: level back, deep chest, drop ears, square muzzle, thick tapering otter tail, red collar.
Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

META = dict(id="dog", name="dog", emoji="1F415", group="animals_nature", subgroup="animal-mammal",
            tags=["dog", "animal", "mammal", "pet", "labrador", "puppy"], kind="creature", template="quadruped",
            size_cm={"h": 65, "w": 85, "d": 34}, plan="paw", drawn="side", main="fur", tier=1, aliases=["puppy", "doggy"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", 1), "tail_2": ("tail_1", -5),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": -3, "arm_upper_r": -3, "arm_lower_l": -2, "arm_lower_r": -2, "hand_l": -1, "hand_r": -1,
           "ear_l": 7, "ear_r": 7, "tail_1": -10, "tail_2": -11, "leg_upper_l": -12, "leg_upper_r": -12,
           "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12, "foot_r": -12}
PROPS = {
    "rounded": {"bl": 112, "bh": 40, "leg": 25, "head": 62, "lw": 15, "cw": 58, "tail": 24, "tw": 11, "far": 6,
                "fw": 0.66, "bk": 1.16},
    "simple": {"bl": 84, "bh": 34, "leg": 34, "head": 44, "lw": 12, "cw": 54, "tail": 30, "tw": 10, "far": 7,
               "fw": 0.6, "bk": 1.02},
    "professional": {"bl": 104, "bh": 36, "leg": 46, "head": 33, "lw": 10.5, "cw": 54, "tail": 38, "tw": 9, "far": 8,
                     "fw": 0.84},
}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    bl, bh, leg, hd, far = P["bl"], P["bh"], P["leg"], P["head"], P["far"]
    T = -(leg + bh)
    hx, hy = bl * 0.52, T - hd * 0.55
    tl = P["tail"]
    t1 = (-bl * 0.47, T + bh * 0.16)
    J = {"hips": (-bl * 0.22, T + bh * 0.5), "chest": (bl * 0.18, T + bh * 0.5), "neck": (bl * 0.36, T + bh * 0.25),
         "head": (hx - hd * 0.22, hy + hd * 0.32), "eye_r": (hx + hd * 0.12, hy - hd * 0.14),
         "ear_r": (hx - hd * 0.12, hy - hd * 0.36), "ear_l": (hx - hd * 0.2, hy - hd * 0.4),
         "tail_1": t1, "tail_2": (t1[0] - tl * 0.42, t1[1] - tl * 0.3), "_h": (hx, hy), "_T": (0, T)}
    for s, dx in (("l", -far), ("r", 0)):
        ax = bl * 0.33 + dx
        J[f"arm_upper_{s}"] = (ax, T + bh * 0.38)
        J[f"arm_lower_{s}"] = (ax - 1, -leg - 1)
        J[f"hand_{s}"] = (ax, -leg * 0.2)
    for s, dx in (("l", far * 1.3), ("r", 0)):
        gx = -bl * 0.3 + dx
        J[f"leg_upper_{s}"] = (gx, T + bh * 0.45)
        J[f"leg_lower_{s}"] = (gx + bl * 0.07, -leg * 0.8)
        J[f"foot_{s}"] = (gx - bl * 0.05, -leg * 0.3)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def front_view(r, z=None):
    """The front view; ``z`` = extra / changed front depths (a harness handle), FRONT_Z itself never changes."""
    fz = {**FRONT_Z, **(z or {})}
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": fz[p["id"]]} if p["id"] in fz else {})}
    return r.view("front", pose)


def seg(a, b, w0, w1, ext=2.0, cap=0.0):
    """A tapered limb from joint a to b, reaching ext past a into the parent; cap > 0 adds a bulge at each end
    (rounded ends once smoothed)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    nx, ny = -uy, ux
    a2 = (a[0] - ux * ext, a[1] - uy * ext)
    b2 = (b[0] + ux * ext * 0.5, b[1] + uy * ext * 0.5)
    pts = [[a2[0] + nx * w0 / 2, a2[1] + ny * w0 / 2], [b2[0] + nx * w1 / 2, b2[1] + ny * w1 / 2]]
    if cap:
        pts.append([b2[0] + ux * w1 * cap, b2[1] + uy * w1 * cap])
    pts += [[b2[0] - nx * w1 / 2, b2[1] - ny * w1 / 2], [a2[0] - nx * w0 / 2, a2[1] - ny * w0 / 2]]
    if cap:
        pts.append([a2[0] - ux * w0 * cap, a2[1] - uy * w0 * cap])
    return pts


def paw(x, w, h, front=True):
    """A flat-bottomed paw standing on y 0 at x (toes forward = right)."""
    if not front:
        return [[x - w / 2, 0], [x - w / 2, -h * 0.75], [x - w * 0.3, -h], [x + w * 0.3, -h], [x + w / 2, -h * 0.75],
                [x + w / 2, 0]]
    return [[x - w * 0.42, 0], [x - w * 0.42, -h * 0.8], [x - w * 0.15, -h], [x + w * 0.45, -h * 0.82],
            [x + w * 0.78, -h * 0.35], [x + w * 0.78, 0]]


BELLY = [(-0.36, -0.03), (-0.24, 0.12), (-0.12, 0.13), (0.0, 0.1), (0.12, 0.04), (0.24, 0.0), (0.36, 0.0)]
BELLY_BEAN = [(-0.36, 0.06), (-0.24, -0.02), (-0.12, -0.06), (0.0, -0.07), (0.12, -0.06), (0.24, -0.02), (0.36, 0.04)]


def belly(P, f):
    """Belly y at x = f * body length (linear between the BELLY points)."""
    pts = P.get("belly") or BELLY
    f = min(max(f, pts[0][0]), pts[-1][0])
    for (f0, s0), (f1, s1) in zip(pts, pts[1:]):
        if f <= f1:
            s = s0 + (s1 - s0) * (f - f0) / (f1 - f0)
            return -P["leg"] - P["bh"] * s
    return -P["leg"]


def body_pts(P):
    bl, bh, leg = P["bl"], P["bh"], P["leg"]
    T = -(leg + bh)

    def run(fs):
        return [[bl * f, belly(P, f)] for f in fs]
    lift = bh * 0.15
    hips = [[bl * 0.2, T + bh * 0.2], [bl * 0.1, T], [-bl * 0.4, T + 1], [-bl * 0.52, T + bh * 0.3],
            [-bl * 0.5, T + bh * 0.78]] + run([-0.36, -0.24, -0.12, -0.06, 0.0, 0.06, 0.12]) \
        + [[bl * 0.2, belly(P, 0.2) - lift]]
    chest = [[-bl * 0.14, T + bh * 0.2], [-bl * 0.06, T], [bl * 0.3, T - 1], [bl * 0.45, T + bh * 0.2],
             [bl * 0.52, T + bh * 0.58], [bl * 0.44, -leg + 1]] + run([0.36, 0.24, 0.12, 0.06, 0.0, -0.06]) \
        + [[-bl * 0.14, belly(P, -0.14) - lift]]
    ins = bh * 0.16
    bib = [[bl * 0.44, T + bh * 0.44], [bl * 0.475, T + bh * 0.6], [bl * 0.41, -leg - ins],
           [bl * 0.31, -leg - ins], [bl * 0.32, -leg - bh * 0.34], [bl * 0.38, -leg - bh * 0.42]]
    return hips, chest, bib


def neck_pts(P, J):
    bl, bh, leg, hd = P["bl"], P["bh"], P["leg"], P["head"]
    T = -(leg + bh)
    hx, hy = J["_h"]
    A, B = (bl * 0.24, T + bh * 0.3), (hx - hd * 0.42, hy + hd * 0.05)
    D, C = (bl * 0.5, T + bh * 0.55), (hx + hd * 0.12, hy + hd * 0.36)
    neck = [list(A), list(B), [hx - hd * 0.1, hy - hd * 0.1], list(C), list(D)]

    def at(p, q, t):
        return [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t]
    collar = [at(A, B, 0.42), at(A, B, 0.62), at(D, C, 0.52), at(D, C, 0.3)]
    tag = at(collar[0], collar[3], 0.78)
    return neck, collar, tag


def under_pts(P, f0, f1, depth=0.22):
    """Underside shade band from x = f0 to f1 (x body length): the belly line below, depth x body height above it
    (thinning to the ends), kept a hair inside the silhouette."""
    bl, bh = P["bl"], P["bh"]
    n = 8
    fs = [f0 + (f1 - f0) * i / n for i in range(n + 1)]
    low = [[bl * f, belly(P, f) - 0.6] for f in fs]
    high = [[bl * f, belly(P, f) - bh * depth * (0.35 + 0.65 * math.sin(math.pi * (0.15 + 0.7 * i / n)))]
            for i, f in enumerate(fs)]
    return low + high[::-1]


def limb(r, a, b, w0, w1, fill, look, ext=2.0, cap=0.0):
    """One limb piece a -> b on the current drawing: a pill (capsule) in pill styles, else a tapered quad."""
    if look.get("pill"):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1.0
        a2 = (a[0] - dx / n * ext * 0.5, a[1] - dy / n * ext * 0.5)
        return r.capsule(a2, b, w0 / 2, w1 / 2, fill)
    return r.poly(seg(a, b, w0, w1, ext=ext, cap=cap), fill, smooth=look["smooth"])


def paw_shape(r, x, w, h, fill, look, front=True):
    """A paw on y 0: a round oval in pill styles, else the flat-bottomed paw."""
    if look.get("pill"):
        return r.ellipse(x + (w * 0.18 if front else 0), -h * 0.5, w * 0.62, h * 0.55, fill)
    return r.poly(paw(x, w, h, front=front), fill, smooth=look["smooth"])


def head_pts(P, J):
    hd = P["head"]
    hx, hy = J["_h"]
    skull = [[hx - hd * 0.45, hy + hd * 0.08], [hx - hd * 0.4, hy - hd * 0.32], [hx - hd * 0.08, hy - hd * 0.5],
             [hx + hd * 0.26, hy - hd * 0.4], [hx + hd * 0.38, hy - hd * 0.2], [hx + hd * 0.78, hy - hd * 0.13],
             [hx + hd * 0.84, hy + hd * 0.1], [hx + hd * 0.72, hy + hd * 0.33], [hx + hd * 0.22, hy + hd * 0.42],
             [hx - hd * 0.26, hy + hd * 0.36]]
    muzzle = [[hx + hd * 0.4, hy - hd * 0.14], [hx + hd * 0.78, hy - hd * 0.1], [hx + hd * 0.83, hy + hd * 0.1],
              [hx + hd * 0.71, hy + hd * 0.32], [hx + hd * 0.3, hy + hd * 0.39], [hx + hd * 0.28, hy + hd * 0.08]]
    nose = (hx + hd * 0.79, hy - hd * 0.04)
    mouth = [[hx + hd * 0.78, hy + hd * 0.17], [hx + hd * 0.64, hy + hd * 0.22], [hx + hd * 0.46, hy + hd * 0.2]]
    ear = [[hx - hd * 0.24, hy - hd * 0.42], [hx + hd * 0.02, hy - hd * 0.4], [hx + hd * 0.07, hy + hd * 0.02],
           [hx - hd * 0.02, hy + hd * 0.32], [hx - hd * 0.2, hy + hd * 0.24], [hx - hd * 0.3, hy - hd * 0.12]]
    ear_far = [[hx - hd * 0.36, hy - hd * 0.28], [hx - hd * 0.16, hy - hd * 0.5], [hx - hd * 0.02, hy - hd * 0.44],
               [hx - hd * 0.3, hy - hd * 0.02]]
    return skull, muzzle, nose, mouth, ear, ear_far


def ring(cx, cy, rx, ry, n=14, rot=0.0):
    """An ellipse as a polygon (n points; rot degrees)."""
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append([cx + x * c - y * s, cy + x * s + y * c])
    return out


def round_head_pts(P, J):
    """Rounded's head: a round skull with a round muzzle bulb in front (no square snout), a round drop ear."""
    hd = P["head"]
    hx, hy = J["_h"]
    skull = ring(hx - hd * 0.04, hy - hd * 0.04, hd * 0.47, hd * 0.45, 18)
    bulb = ring(hx + hd * 0.47, hy + hd * 0.14, hd * 0.33, hd * 0.25, 16)
    muzzle = ring(hx + hd * 0.47, hy + hd * 0.14, hd * 0.31, hd * 0.23, 16)
    nose = (hx + hd * 0.66, hy + hd * 0.04)
    mouth = [[hx + hd * 0.72, hy + hd * 0.2], [hx + hd * 0.6, hy + hd * 0.25], [hx + hd * 0.47, hy + hd * 0.2]]
    ear = ring(hx - hd * 0.14, hy + hd * 0.02, hd * 0.15, hd * 0.27, 14, rot=12)
    ear_far = ring(hx - hd * 0.3, hy - hd * 0.3, hd * 0.12, hd * 0.18, 12, rot=-30)
    return (skull, bulb), muzzle, nose, mouth, ear, ear_far


FRONT_DROP = 0.26


def front_hy(P, J):
    """Head centre y in the front view (lower than the side head: the chest is foreshortened behind it)."""
    return J["_h"][1] + P["head"] * FRONT_DROP


def front_head_pts(P, J, round_=False):
    hd = P["head"]
    hy = front_hy(P, J)
    if round_:
        def oval_ear(side):
            s = 1 if side == "l" else -1
            return ring(s * hd * 0.42, hy + hd * 0.02, hd * 0.14, hd * 0.27, 14, rot=-s * 12)
        return (ring(0, hy - hd * 0.02, hd * 0.47, hd * 0.44, 18), ring(0, hy + hd * 0.22, hd * 0.25, hd * 0.19, 16),
                oval_ear)
    skull = [[-hd * 0.3, hy - hd * 0.5], [hd * 0.3, hy - hd * 0.5], [hd * 0.46, hy - hd * 0.2],
             [hd * 0.42, hy + hd * 0.18], [hd * 0.24, hy + hd * 0.42], [-hd * 0.24, hy + hd * 0.42],
             [-hd * 0.42, hy + hd * 0.18], [-hd * 0.46, hy - hd * 0.2]]
    muzzle = [[-hd * 0.2, hy + hd * 0.04], [hd * 0.2, hy + hd * 0.04], [hd * 0.27, hy + hd * 0.22],
              [hd * 0.2, hy + hd * 0.42], [-hd * 0.2, hy + hd * 0.42], [-hd * 0.27, hy + hd * 0.22]]

    def ear(side):
        s = 1 if side == "l" else -1
        return [[s * hd * 0.28, hy - hd * 0.48], [s * hd * 0.5, hy - hd * 0.36], [s * hd * 0.6, hy + hd * 0.02],
                [s * hd * 0.54, hy + hd * 0.3], [s * hd * 0.4, hy + hd * 0.22], [s * hd * 0.36, hy - hd * 0.2]]
    return skull, muzzle, ear


FRONT_W = 0.8


def front_body_pts(P, J):
    """Front view of a standing dog: a deep, narrow chest under the lowered head, the front legs straight under it,
    a curved collar under the chin, a cream shield inside the chest outline."""
    bh, leg, hd = P["bh"], P["leg"], P["head"]
    W = P["cw"] * P.get("fw", FRONT_W)
    T = -(leg + bh)
    hy = front_hy(P, J)
    bk = -leg * P.get("bk", 0.84)
    chest = [[-W * 0.36, T], [W * 0.36, T], [W * 0.5, T + bh * 0.4], [W * 0.42, -leg * 0.96], [W * 0.2, bk],
             [0, bk - bh * 0.12], [-W * 0.2, bk], [-W * 0.42, -leg * 0.96], [-W * 0.5, T + bh * 0.4]]
    cy = hy + hd * 0.38
    ins = bh * 0.2
    bib = [[-W * 0.2, cy + hd * 0.12], [W * 0.2, cy + hd * 0.12], [W * 0.17, bk - ins - bh * 0.25],
           [0, bk - ins], [-W * 0.17, bk - ins - bh * 0.25]]
    neck = [[-W * 0.44, T + bh * 0.3], [-hd * 0.38, hy], [hd * 0.38, hy], [W * 0.44, T + bh * 0.3]]
    hw, sag, th = hd * 0.33, hd * 0.1, hd * 0.13
    xs = [hw * (i / 4.0) for i in range(-4, 5)]
    top = [[x, cy + sag * (1 - (x / hw) ** 2)] for x in xs]
    collar = top + [[x, y + th] for x, y in reversed(top)]
    return chest, bib, neck, collar


def _draw(r, J, P, look):
    """The parts every style has, drawn with that style's corners (sm), tones and details (look)."""
    bl, bh, leg, hd, lw = P["bl"], P["bh"], P["leg"], P["head"], P["lw"]
    T = -(leg + bh)
    hx, hy = J["_h"]
    sm, cap = look["smooth"], look["cap"]
    look["detail_kw"] = {"stroke": "none"} if look["flat_details"] else {}
    hips, chest, bib = body_pts(P)
    fchest, fbib, fneck, fcollar = front_body_pts(P, J)

    part(r, J, "hips").poly(hips, "$fur", smooth=sm)
    if look.get("under"):
        r.poly(under_pts(P, -0.36, -0.15), "$fur.shade", smooth=sm, stroke="none")
    r.draw("front").draw()

    part(r, J, "chest").poly(chest, "$fur", smooth=sm)
    if look.get("under"):
        r.poly(under_pts(P, -0.15, 0.22), "$fur.shade", smooth=sm, stroke="none")
    r.draw("front").poly(fchest, "$fur", smooth=sm).poly(fbib, "$belly", smooth=sm)
    r.draw()

    neck, collar, tag = neck_pts(P, J)
    ck = look.get("merge_kw", {})
    part(r, J, "neck").poly(neck, "$fur", smooth=sm)
    r.poly(collar, "$collar", smooth=sm, **ck)
    if look.get("tag"):
        r.circle(tag[0], tag[1] + hd * 0.02, hd * 0.07, "$tag", **ck)
    r.draw("front").poly(fneck, "$fur", smooth=sm, **look.get("merge_kw", {})).poly(fcollar, "$collar", smooth=sm)
    if look.get("tag"):
        r.circle(0, max(p[1] for p in fcollar) + hd * 0.02, hd * 0.07, "$tag")
    r.draw()

    rh = look.get("round_head")
    skull, muzzle, nose, mouth, ear, ear_far = (round_head_pts if rh else head_pts)(P, J)
    fskull, fmuzzle, fear = front_head_pts(P, J, round_=rh)
    part(r, J, "head")
    for sk in (skull if rh else (skull,)):
        r.poly(sk, "$fur", smooth=look["head_smooth"])
    r.poly(muzzle, "$belly", smooth=look["head_smooth"], **look["detail_kw"])
    look["nose"](r, nose[0], nose[1], hd)
    if look.get("mouth"):
        r.line(mouth, "$fur.shade", look["mouth"])
    if look.get("gloss"):
        r.ellipse(hx - hd * 0.1, hy - hd * 0.32, hd * 0.16, hd * 0.06, "$fur.light", rotate=-12, stroke="none")
    fy = front_hy(P, J)
    r.draw("front").poly(fskull, "$fur", smooth=look["head_smooth"])
    r.poly(fmuzzle, "$belly", smooth=look["head_smooth"], **look["detail_kw"])
    look["nose"](r, 0, fy + hd * 0.12, hd, front=True)
    if look.get("mouth"):
        r.line([[-hd * 0.13, fy + hd * 0.26], [0, fy + hd * 0.33], [hd * 0.13, fy + hd * 0.26]], "$fur.shade",
               look["mouth"])
    if look.get("gloss"):
        r.ellipse(-hd * 0.16, fy - hd * 0.36, hd * 0.14, hd * 0.05, "$fur.light", rotate=-10, stroke="none")
    r.draw()

    ex, ey = J["eye_r"]
    part(r, J, "eye_r")
    look["eye"](r, ex, ey, hd)
    fey = ey + hd * FRONT_DROP
    r.draw("front")
    for e in (-hd * 0.2, hd * 0.2):
        look["eye"](r, e, fey, hd)
    r.draw("closed")
    look["blink"](r, ex, ey, hd)
    r.draw("closed@front")
    for e in (-hd * 0.2, hd * 0.2):
        look["blink"](r, e, fey, hd)
    r.draw()

    part(r, J, "ear_l").poly(ear_far, "$ear.shade", smooth=look["head_smooth"])
    r.draw("front").poly(fear("l"), "$ear", smooth=look["head_smooth"]).draw()
    part(r, J, "ear_r").poly(ear, "$ear", smooth=look["head_smooth"])
    r.draw("front").poly(fear("r"), "$ear", smooth=look["head_smooth"]).draw()

    tl, tw = P["tail"], P["tw"]
    t1, t2 = J["tail_1"], J["tail_2"]
    tip = (t2[0] - tl * 0.18, t2[1] - tl * 0.5)
    part(r, J, "tail_1").poly(seg(t1, t2, tw * 1.15, tw * 0.8, ext=10), "$fur", smooth=sm)
    r.draw("front").draw()
    part(r, J, "tail_2").poly(seg(t2, tip, tw * 0.8, tw * 0.3, ext=3, cap=cap * 0.6), "$fur", smooth=sm)
    r.circle(t2[0], t2[1], tw * 0.4, "$fur", stroke="none")
    r.draw("front").draw()

    W = P["cw"]
    for s in ("l", "r"):
        fill = "$fur.shade" if s == "l" else "$fur"
        sx = 1 if s == "l" else -1
        Wf = W * P.get("fw", FRONT_W)
        fl = look.get("front_leg_x", 0.3)
        fsp = look.get("front_splay", 0.03)
        fx, fx2, fx3 = sx * Wf * fl, sx * Wf * (fl + fsp / 3), sx * Wf * (fl + fsp)
        fw0, fw1, fw2 = look.get("front_leg_w", (1.3, 1.15, 1.05))
        sh, el = J[f"arm_upper_{s}"], J[f"arm_lower_{s}"]
        wr = J[f"hand_{s}"]
        part(r, J, f"arm_upper_{s}")
        limb(r, sh, el, lw * 1.7, lw * 1.1, fill, look, ext=6, cap=cap)
        r.draw("front")
        limb(r, (fx, sh[1]), (fx2, el[1]), lw * fw0, lw * fw1, "$fur", look, ext=2, cap=cap)
        r.draw()
        part(r, J, f"arm_lower_{s}")
        limb(r, el, wr, lw * 1.05, lw * 0.85, fill, look, ext=3, cap=cap)
        r.draw("front")
        limb(r, (fx2, el[1]), (fx3, wr[1]), lw * fw1, lw * fw2, "$fur", look, ext=3, cap=cap)
        r.draw()
        part(r, J, f"hand_{s}")
        limb(r, wr, (wr[0] + 1, -lw * 0.4), lw * 0.85, lw * 0.8, fill, look, ext=2)
        paw_shape(r, wr[0] + 1, lw * 1.3, lw * 0.7, fill, look)
        r.draw("front")
        paw_shape(r, fx3, lw * look.get("front_paw_w", 1.35), lw * 0.8, "$fur", look, front=False)
        r.draw()

        hp, kn, hk = J[f"leg_upper_{s}"], J[f"leg_lower_{s}"], J[f"foot_{s}"]
        thigh = [[hp[0] - bl * 0.17, hp[1] - bh * 0.17], [hp[0] + bl * 0.07, hp[1] - bh * 0.3],
                 [kn[0] + lw * 0.7, kn[1] - 2], [kn[0] + lw * 0.3, kn[1] + lw * 0.55], [kn[0] - lw * 0.8, kn[1] + 1],
                 [hp[0] - bl * 0.17, -leg - bh * 0.08]]
        part(r, J, f"leg_upper_{s}").poly(thigh, fill, smooth=look["thigh_smooth"])
        r.draw("front")
        if look.get("haunch"):
            r.ellipse(sx * Wf * 0.47, -leg * 1.02, lw * 0.6, bh * 0.26, "$fur.shade")
        r.draw()
        part(r, J, f"leg_lower_{s}")
        limb(r, kn, hk, lw * 1.25, lw * 0.85, fill, look, ext=4, cap=cap)
        r.draw("front").draw()
        part(r, J, f"foot_{s}")
        limb(r, hk, (hk[0] + 2, -lw * 0.4), lw * 0.85, lw * 0.8, fill, look, ext=3)
        paw_shape(r, hk[0] + 2, lw * 1.3, lw * 0.7, fill, look)
        r.draw("front")
        limb(r, (fx3, -leg * 0.3), (fx3, -lw * 0.4), lw * 0.8, lw * 0.75, "$fur.shade", look, ext=2)
        paw_shape(r, fx3, lw * 0.85, lw * 0.6, "$fur.shade", look, front=False)
        r.draw()


def _nose_simple(r, x, y, hd, front=False):
    """Rounded triangle, point down (corners chamfered: crisp, not a blob)."""
    w = hd * 0.09
    h = w * 1.25
    x += 0 if front else w * 0.3
    top, bot = y - h * 0.55, y + h * 0.6
    c = 0.28
    a, b, d = (x - w, top), (x + w, top), (x, bot)

    def cut(p, q):
        return [p[0] + (q[0] - p[0]) * c, p[1] + (q[1] - p[1]) * c]
    pts = [cut(a, d), cut(a, b), cut(b, a), cut(b, d), cut(d, b), cut(d, a)]
    r.poly(pts, "$nose", stroke="none")


def _blink(width):
    def blink(r, x, y, hd):
        r.line([[x - hd * 0.08, y], [x, y + hd * 0.05], [x + hd * 0.08, y]], "$eye", width)
    return blink


def draw_simple(r, J, P):
    _draw(r, J, P, {"smooth": False, "head_smooth": True, "thigh_smooth": False, "cap": 0, "flat_details": True,
                    "nose": _nose_simple, "eye": _eye_plain, "blink": _blink(2.6), "mouth": 2.2,
                    "front_leg_x": 0.58, "front_splay": 0.05, "front_leg_w": (1.25, 1.1, 0.95)})


def _eye_plain(r, x, y, hd):
    r.ellipse(x, y, hd * 0.085, hd * 0.1, "$eye", stroke="none")


def _nose_round(r, x, y, hd, front=False):
    r.ellipse(x, y, hd * (0.11 if front else 0.075), hd * 0.065, "$nose", stroke="none")


def _eye_oval(r, x, y, hd):
    r.ellipse(x, y, hd * 0.065, hd * 0.09, "$eye", stroke="none").circle(x + hd * 0.02, y - hd * 0.035, hd * 0.034,
                                                                         "#ffffff", stroke="none")


def draw_professional(r, J, P):
    _draw(r, J, P, {"smooth": True, "head_smooth": True, "thigh_smooth": True, "cap": 0.3, "flat_details": False,
                    "nose": _nose_round, "eye": _eye_oval, "blink": _blink(2), "gloss": True,
                    "tag": True, "mouth": 1.5, "merge_kw": {"stroke": "none"}, "under": True,
                    "front_leg_x": 0.4, "front_splay": 0.1})


COLOURS = {
    "rounded": {"fur": "#e8a24c", "belly": "#fff3dc", "ear": "#c98a4b", "nose": "#3b2416", "eye": "#2b2118",
                "collar": "#e8443a", "line": "#5a3410"},
    "simple": {"fur": "#e8a24c", "belly": "#fff3dc", "ear": "#c98a4b", "nose": "#3b2416", "eye": "#2b2118",
               "collar": "#e8443a", "line": "#865213"},
    "professional": {"fur": "#d6a062", "belly": "#f8efdc", "ear": "#b98149", "nose": "#4a2e1e", "eye": "#262b33",
                     "collar": "#c94a3f", "tag": "#e2b843", "line": "#553a20"},
}
DRAW = {"rounded": None, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the dog: the shared skeleton and metadata, that style's drawing."""
    if style == "rounded":
        sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
        import _rounded
        return _rounded.build("dog")
    P = PROPS[style]
    J = joints(P)
    r = Rig("Dog", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.data["merge_outline"] = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
    r.data["description"] = (f"{style.replace('_', '-').capitalize()} golden Labrador-type dog with a red collar, "
                             "side view facing right; front view; walks, blinks.")
    r = front_view(r)
    return r


_build_body = build


def build(style: str) -> Rig:
    sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23c", "dog"),
                    help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"dog-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
