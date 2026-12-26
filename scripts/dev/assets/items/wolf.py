#!/usr/bin/env python3
"""The wolf in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS per style + joints(P) + draw_<style>(r, J, P) +
build(style).

    python scripts/dev/assets/items/wolf.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/wolf.py --style simple --save  # check, and save when the self-check is clear

Grey wolf: long legs, deep narrow chest with a tuck-up, thick ruffed neck, wedge head with a long muzzle,
erect pointed ears, bushy tail hanging low with a dark tip. Rig coords face right, y down, ground at y 0, x
0 under the body; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

META = dict(id="wolf", name="wolf", emoji="1F43A", group="animals_nature", subgroup="animal-mammal",
            tags=["wolf", "animal", "mammal", "wild", "grey wolf", "canine"], kind="creature", template="quadruped",
            size_cm={"h": 100, "w": 130, "d": 45}, plan="paw", drawn="side", main="fur", tier=1)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", 1), "tail_2": ("tail_1", -5),
    "tail_3": ("tail_2", -4),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": -3, "arm_upper_r": -3, "arm_lower_l": -2, "arm_lower_r": -2, "hand_l": -1, "hand_r": -1,
           "ear_l": 7, "ear_r": 7, "tail_1": -10, "tail_2": -11, "tail_3": -12, "leg_upper_l": -12,
           "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12, "foot_r": -12}
PROPS = {
    "simple": {"bl": 88, "bh": 32, "leg": 40, "head": 44, "lw": 12.5, "cw": 50, "tail": 46, "tw": 15, "far": 7,
               "fw": 0.6, "bk": 1.02},
    "professional": {"bl": 108, "bh": 34, "leg": 54, "head": 32, "lw": 10, "cw": 50, "tail": 54, "tw": 14,
                     "far": 8, "fw": 0.8},
}
FRONT_DROP = 0.22


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    bl, bh, leg, hd, far = P["bl"], P["bh"], P["leg"], P["head"], P["far"]
    T = -(leg + bh)
    hx, hy = bl * 0.56, T - hd * 0.3
    tl = P["tail"]
    t1 = (-bl * 0.47, T + bh * 0.18)
    t2 = (t1[0] - tl * 0.3, t1[1] + tl * 0.22)
    t3 = (t2[0] - tl * 0.2, t2[1] + tl * 0.34)
    J = {"hips": (-bl * 0.22, T + bh * 0.5), "chest": (bl * 0.18, T + bh * 0.5), "neck": (bl * 0.36, T + bh * 0.25),
         "head": (hx - hd * 0.25, hy + hd * 0.35), "eye_r": (hx + hd * 0.2, hy - hd * 0.1),
         "ear_r": (hx - hd * 0.12, hy - hd * 0.36), "ear_l": (hx - hd * 0.24, hy - hd * 0.38),
         "tail_1": t1, "tail_2": t2, "tail_3": t3, "_tip": (t3[0] - tl * 0.08, t3[1] + tl * 0.3),
         "_h": (hx, hy), "_T": (0, T)}
    for s, dx in (("l", -far), ("r", 0)):
        ax = bl * 0.33 + dx
        J[f"arm_upper_{s}"] = (ax, T + bh * 0.38)
        J[f"arm_lower_{s}"] = (ax - 1, -leg * 0.62)
        J[f"hand_{s}"] = (ax, -leg * 0.2)
    for s, dx in (("l", far * 1.3), ("r", 0)):
        gx = -bl * 0.3 + dx
        J[f"leg_upper_{s}"] = (gx, T + bh * 0.45)
        J[f"leg_lower_{s}"] = (gx + bl * 0.07, -leg * 0.66)
        J[f"foot_{s}"] = (gx - bl * 0.06, -leg * 0.28)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def front_view(r):
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_Z[p["id"]]} if p["id"] in FRONT_Z else {})}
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


def ring(cx, cy, rx, ry, n=14, rot=0.0):
    """An ellipse as a polygon (n points; rot degrees)."""
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append([cx + x * c - y * s, cy + x * s + y * c])
    return out


def front_hy(P, J):
    """Head centre y in the front view (lower than the side head: the chest is foreshortened behind it)."""
    return J["_h"][1] + P["head"] * FRONT_DROP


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


def head_pts(P, J):
    """Wedge head: domed skull, a long straight muzzle to the nose, cheek ruff at the back; cream lower muzzle;
    erect pointed ears."""
    hd = P["head"]
    hx, hy = J["_h"]

    def H(dx, dy):
        return [hx + hd * dx, hy + hd * dy]
    skull = [H(-0.5, 0.12), H(-0.42, -0.3), H(-0.12, -0.5), H(0.22, -0.42), H(0.42, -0.2), H(0.98, -0.08),
             H(1.06, 0.06), H(0.96, 0.2), H(0.6, 0.32), H(0.2, 0.44), H(-0.2, 0.5), H(-0.46, 0.4)]
    muzzle = [H(0.18, 0.1), H(0.5, 0.14), H(0.74, 0.22), H(0.56, 0.3), H(0.2, 0.4), H(-0.14, 0.42),
              H(-0.08, 0.24)]
    nose = H(0.98, 0.0)
    mouth = [H(0.94, 0.2), H(0.76, 0.25), H(0.56, 0.27)]
    ear = [H(-0.34, -0.26), H(-0.14, -1.0), H(0.1, -0.34)]
    inner = [H(-0.2, -0.36), H(-0.13, -0.8), H(0.0, -0.38)]
    ear_far = [H(-0.48, -0.22), H(-0.34, -0.92), H(-0.12, -0.36)]
    return skull, muzzle, nose, mouth, ear, inner, ear_far


def front_head_pts(P, J):
    """Front face: wide cheek ruff, a narrowing muzzle, cream lower face; erect ears at the top corners."""
    hd = P["head"]
    hy = J["_h"][1] + hd * FRONT_DROP

    def F(dx, dy):
        return [hd * dx, hy + hd * dy]
    skull = [F(-0.3, -0.5), F(0.3, -0.5), F(0.48, -0.22), F(0.56, 0.12), F(0.36, 0.3), F(0.18, 0.5), F(-0.18, 0.5),
             F(-0.36, 0.3), F(-0.56, 0.12), F(-0.48, -0.22)]
    muzzle = [F(-0.12, -0.02), F(0.12, -0.02), F(0.2, 0.22), F(0.42, 0.18), F(0.3, 0.3), F(0.14, 0.44),
              F(-0.14, 0.44), F(-0.3, 0.3), F(-0.42, 0.18), F(-0.2, 0.22)]

    def ear(side):
        s = 1 if side == "l" else -1
        return [F(s * 0.14, -0.42), F(s * 0.5, -1.0), F(s * 0.5, -0.2)]

    def inner(side):
        s = 1 if side == "l" else -1
        return [F(s * 0.26, -0.44), F(s * 0.46, -0.84), F(s * 0.45, -0.34)]
    return skull, muzzle, ear, inner


def neck_pts(P, J):
    """Thick ruffed neck from the shoulders to the back of the head, a cream throat patch inside it."""
    bl, bh, leg, hd = P["bl"], P["bh"], P["leg"], P["head"]
    T = -(leg + bh)
    hx, hy = J["_h"]
    A, B = (bl * 0.2, T + bh * 0.3), (hx - hd * 0.46, hy - hd * 0.1)
    D, C = (bl * 0.52, T + bh * 0.62), (hx + hd * 0.1, hy + hd * 0.4)
    neck = [list(A), [bl * 0.28, T - bh * 0.06], list(B), [hx - hd * 0.1, hy], list(C), [bl * 0.53, T + bh * 0.2],
            list(D)]

    def at(p, q, t):
        return [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t]
    m = 0.12 * hd
    throat = [[x - m, y - m * 0.3] for x, y in (at(D, C, 0.2), at(D, C, 0.6))] + \
        [[hx - hd * 0.12, hy + hd * 0.3], [bl * 0.44, T + bh * 0.45]]
    return neck, throat


def tail_pts(J, P):
    """Bushy hanging brush: (tail_1 root, tail_2 swell, tail_3 dark tip) along one centre curve."""
    tw = P["tw"]
    t1, t2, t3, tip = J["tail_1"], J["tail_2"], J["tail_3"], J["_tip"]
    return (seg(t1, t2, tw * 0.75, tw * 1.05, ext=10), seg(t2, t3, tw * 1.08, tw * 0.95, ext=4, cap=0.3),
            seg(t3, tip, tw * 0.9, tw * 0.25, ext=4, cap=0.5))


def _draw(r, J, P, look):
    bl, bh, leg, hd, lw = P["bl"], P["bh"], P["leg"], P["head"], P["lw"]
    hx, hy = J["_h"]
    sm, cap = look["smooth"], look["cap"]
    hs = look["head_smooth"]
    dk = {"stroke": "none"} if look["flat_details"] else {}
    hips, chest, _bib = body_pts(P)
    fchest, fbib, fneck, _fcollar = front_body_pts(P, J)

    part(r, J, "hips").poly(hips, "$fur", smooth=sm)
    if look.get("under"):
        r.poly(under_pts(P, -0.36, -0.15), "$fur.shade", smooth=sm, stroke="none")
    if look.get("chord"):
        look["chord"](r, hips, (-bl * 0.55, -leg - bh * 0.05), (bl * 0.2, -leg - bh * 0.4))
    r.draw("front").draw()

    part(r, J, "chest").poly(chest, "$fur", smooth=sm)
    if look.get("under"):
        r.poly(under_pts(P, -0.15, 0.22), "$fur.shade", smooth=sm, stroke="none")
    if look.get("chord"):
        look["chord"](r, chest, (-bl * 0.2, -leg - bh * 0.25), (bl * 0.6, -leg - bh * 0.6))
    r.draw("front").poly(fchest, "$fur", smooth=sm).poly(fbib, "$belly", smooth=sm, **dk)
    r.draw()

    neck, _throat = neck_pts(P, J)
    part(r, J, "neck").poly(neck, "$fur", smooth=sm)
    r.draw("front").poly(fneck, "$fur", smooth=sm, **look.get("merge_kw", {})).draw()

    skull, muzzle, nose, mouth, ear, inner, ear_far = head_pts(P, J)
    fskull, fmuzzle, fear, finner = front_head_pts(P, J)
    part(r, J, "head").poly(skull, "$fur", smooth=hs)
    r.poly(muzzle, "$belly", smooth=hs, **dk)
    look["nose"](r, nose[0], nose[1], hd)
    r.line(mouth, "$line", look["mouth"])
    if look.get("gloss"):
        r.ellipse(hx - hd * 0.06, hy - hd * 0.32, hd * 0.18, hd * 0.06, "$fur.light", rotate=-8, stroke="none")
    fy = J["_h"][1] + hd * FRONT_DROP
    r.draw("front").poly(fskull, "$fur", smooth=hs)
    r.poly(fmuzzle, "$belly", smooth=hs, **dk)
    look["nose"](r, 0, fy + hd * 0.2, hd, front=True)
    r.line([[-hd * 0.12, fy + hd * 0.33], [0, fy + hd * 0.38], [hd * 0.12, fy + hd * 0.33]], "$line", look["mouth"])
    if look.get("gloss"):
        r.ellipse(-hd * 0.16, fy - hd * 0.36, hd * 0.14, hd * 0.05, "$fur.light", rotate=-10, stroke="none")
    r.draw()

    ex, ey = J["eye_r"]
    part(r, J, "eye_r")
    look["eye"](r, ex, ey, hd)
    fey = fy - hd * 0.08
    r.draw("front")
    for e in (-hd * 0.21, hd * 0.21):
        look["eye"](r, e, fey, hd)
    r.draw("closed")
    look["blink"](r, ex, ey, hd)
    r.draw("closed@front")
    for e in (-hd * 0.21, hd * 0.21):
        look["blink"](r, e, fey, hd)
    r.draw()

    part(r, J, "ear_l").poly(ear_far, "$fur.shade", smooth=look["ear_smooth"])
    r.draw("front").poly(fear("l"), "$fur", smooth=look["ear_smooth"])
    r.poly(finner("l"), "$inner", smooth=look["ear_smooth"], **dk).draw()
    part(r, J, "ear_r").poly(ear, "$fur", smooth=look["ear_smooth"])
    r.poly(inner, "$inner", smooth=look["ear_smooth"], **dk)
    r.draw("front").poly(fear("r"), "$fur", smooth=look["ear_smooth"])
    r.poly(finner("r"), "$inner", smooth=look["ear_smooth"], **dk).draw()

    tp1, tp2, tp3 = tail_pts(J, P)
    part(r, J, "tail_1").poly(tp1, "$fur", smooth=sm)
    r.draw("front").draw()
    part(r, J, "tail_2").poly(tp2, "$fur", smooth=sm)
    r.circle(J["tail_2"][0], J["tail_2"][1], P["tw"] * 0.48, "$fur", stroke="none")
    r.draw("front").draw()
    part(r, J, "tail_3").poly(tp3, "$tip", smooth=sm)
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
        r.draw("front").draw()
        part(r, J, f"leg_lower_{s}")
        limb(r, kn, hk, lw * 1.2, lw * 0.85, fill, look, ext=4, cap=cap)
        r.draw("front").draw()
        part(r, J, f"foot_{s}")
        limb(r, hk, (hk[0] + 2, -lw * 0.4), lw * 0.85, lw * 0.8, fill, look, ext=3)
        paw_shape(r, hk[0] + 2, lw * 1.3, lw * 0.7, fill, look)
        r.draw("front")
        limb(r, (fx3, -leg * 0.3), (fx3, -lw * 0.4), lw * 0.8, lw * 0.75, "$fur.shade", look, ext=2)
        paw_shape(r, fx3, lw * 0.85, lw * 0.6, "$fur.shade", look, front=False)
        r.draw()


def _blink(width):
    def blink(r, x, y, hd):
        r.line([[x - hd * 0.08, y], [x, y + hd * 0.05], [x + hd * 0.08, y]], "$eye", width)
    return blink


def _nose_simple(r, x, y, hd, front=False):
    """A chamfered block nose (crisp, not a blob)."""
    w, h = hd * (0.12 if front else 0.08), hd * 0.08
    r.poly([[x - w, y - h * 0.6], [x + w, y - h * 0.6], [x + w * 0.7, y + h * 0.4], [x, y + h * 0.7],
            [x - w * 0.7, y + h * 0.4]], "$nose", stroke="none")


def _eye_plain(r, x, y, hd):
    r.ellipse(x, y, hd * 0.075, hd * 0.085, "$eye", stroke="none")


def _chord(r, pts, a, b):
    """Simple's straight-chord shade: the part of pts below the line a -> b, stroke none."""
    from outis_anim import chord_split
    _lit, dark = chord_split(pts, a, b, least=4)
    if dark:
        r.poly(dark, "$fur.shade", stroke="none")


def draw_simple(r, J, P):
    _draw(r, J, P, {"smooth": False, "head_smooth": False, "ear_smooth": False, "thigh_smooth": False, "cap": 0,
                    "flat_details": True, "nose": _nose_simple, "eye": _eye_plain, "blink": _blink(2.6),
                    "mouth": 2.4, "chord": _chord, "front_leg_x": 0.58, "front_splay": 0.05, "front_leg_w": (1.25, 1.1, 0.95)})


def _nose_round(r, x, y, hd, front=False):
    r.ellipse(x, y, hd * (0.11 if front else 0.075), hd * 0.065, "$nose", stroke="none")


def _eye_oval(r, x, y, hd):
    r.ellipse(x, y, hd * 0.06, hd * 0.075, "$eye", stroke="none").circle(x + hd * 0.02, y - hd * 0.03, hd * 0.036,
                                                                         "#ffffff", stroke="none")


def draw_professional(r, J, P):
    _draw(r, J, P, {"smooth": True, "head_smooth": True, "ear_smooth": False, "thigh_smooth": True, "cap": 0.3,
                    "flat_details": False, "nose": _nose_round, "eye": _eye_oval, "blink": _blink(2), "gloss": True,
                    "mouth": 1.5, "merge_kw": {"stroke": "none"}, "under": True,
                    "front_leg_x": 0.4, "front_splay": 0.1})


def draw_rounded(r):
    import _rounded as RD
    X = 6
    r.part("hips", [-14, -44], std="hips", z=0).ellipse(-16, -44, 29, 20, "$fur")
    r.draw("front").ellipse(X, -42, 25, 24, "$fur").draw()
    r.part("chest", [12, -48], parent="hips", std="chest", z=2).ellipse(12, -48, 23, 22, "$fur")
    r.ellipse(22, -44, 9, 12, "$belly", rotate=-15, stroke="none")
    r.draw("front").ellipse(X, -48, 22, 21, "$fur").ellipse(X, -42, 12, 14, "$belly", stroke="none").draw()
    r.part("neck", [24, -60], parent="chest", std="neck", z=4).ellipse(22, -66, 17, 20, "$fur", rotate=-20)
    r.draw("front").draw()
    r.part("head", [26, -70], parent="neck", std="head", z=6).ellipse(30, -88, 25, 22, "$fur")
    snout = "M 44 -100 Q 66 -94 84 -84 Q 82 -72 52 -70 Z"
    r.path(snout, "$fur")
    cheek = "M 8 -86 Q 12 -66 30 -64 Q 58 -64 82 -79 Q 62 -78 48 -82 Q 30 -84 20 -92 Q 10 -92 8 -86 Z"
    r.path(cheek, "$fur").ellipse(82, -84, 5.5, 4.5, "$fur")
    r.path(cheek, "$belly", stroke="none")
    r.ellipse(82, -84, 5.5, 4.5, "$nose", stroke="none")
    r.line([[80, -76], [72, -73], [62, -73]], "$line", 2.6)
    r.draw("front").ellipse(X, -88, 28, 24, "$fur")
    r.path(f"M {X - 28} -86 Q {X - 16} -64 {X} -66 Q {X + 16} -64 {X + 28} -86 Q {X + 14} -76 {X} -78 "
           f"Q {X - 14} -76 {X - 28} -86 Z", "$belly", stroke="none")
    r.ellipse(X, -74, 10, 8, "$belly").ellipse(X, -77, 5.5, 4.5, "$nose", stroke="none")
    r.line([[X - 6, -67], [X, -65], [X + 6, -67]], "$line", 2.6).draw()
    r.part("eye_r", [46, -94], parent="head", std="eye_r", z=9)
    RD.eye(r, 46, -94, 4.4, 5.6)
    r.draw("front")
    for ex in (X - 12, X + 12):
        RD.eye(r, ex, -92, 4.4, 5.6)
    r.draw("closed")
    RD.closed_eye(r, 46, -94, 4.4)
    r.draw("closed@front")
    for ex in (X - 12, X + 12):
        RD.closed_eye(r, ex, -92, 4.4)
    r.draw()
    r.part("ear_l", [18, -104], parent="head", std="ear_l", z=3)
    r.path("M 6 -100 Q 10 -122 16 -132 Q 28 -120 30 -102 Z", "$fur.shade")
    r.draw("front").path(f"M {X + 8} -104 Q {X + 14} -124 {X + 24} -134 Q {X + 30} -116 {X + 28} -96 Z", "$fur")
    r.path(f"M {X + 13} -104 Q {X + 17} -118 {X + 22} -124 Q {X + 25} -112 {X + 24} -102 Z", "$inner",
           stroke="none").draw()
    r.part("ear_r", [30, -106], parent="head", std="ear_r", z=8)
    r.path("M 18 -104 Q 22 -128 30 -138 Q 42 -124 42 -102 Z", "$fur")
    r.path("M 24 -106 Q 27 -122 30 -128 Q 36 -118 36 -106 Z", "$inner", stroke="none")
    r.draw("front").path(f"M {X - 8} -104 Q {X - 14} -124 {X - 24} -134 Q {X - 30} -116 {X - 28} -96 Z", "$fur")
    r.path(f"M {X - 13} -104 Q {X - 17} -118 {X - 22} -124 Q {X - 25} -112 {X - 24} -102 Z", "$inner",
           stroke="none").draw()
    # bushy tail hanging low: swells, then a dark tip (round end)
    r.part("tail_1", [-38, -52], parent="hips", std="tail_1", z=1).capsule([-38, -52], [-56, -44], 9, 13, "$fur")
    r.draw("front").draw()
    r.part("tail_2", [-56, -44], parent="tail_1", std="tail_2", z=-5).capsule([-56, -44], [-68, -28], 13, 13,
                                                                                "$fur")
    r.draw("front").draw()
    r.part("tail_3", [-68, -28], parent="tail_2", std="tail_3", z=-4).capsule([-68, -28], [-73, -16], 12, 7,
                                                                                "$tip")
    r.draw("front").draw()
    RD.shift(r, -10)
    RD.quad_legs(r, fx=16, hx=-24, top_f=-46, top_h=-56, X=X, limb=6.8, low="$fur", paw="$fur", knee=-24,
                 thigh=(16, 14))
    r.data["merge_outline"] = ["leg_upper_r"]
    return RD.views(r, "front", {**RD.QUAD_FRONT_Z, "tail_1": -10, "tail_2": -11, "tail_3": -12})


COLOURS = {
    "rounded": {"fur": "#9aa3ad", "belly": "#fff3dc", "inner": "#fff3dc", "tip": "#5d6570", "nose": "#2b2118",
                "eye": "#2b2118", "line": "#2c323a"},
    "simple": {"fur": "#9aa3ad", "belly": "#fff3dc", "inner": "#fff3dc", "tip": "#5d6570", "nose": "#2b2118",
               "eye": "#2b2118", "line": "#4d5560"},
    "professional": {"fur": "#9b9690", "belly": "#f4ede0", "inner": "#f4ede0", "tip": "#5e5852", "nose": "#2e2a27",
                     "eye": "#262b33", "line": "#3e3a36"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
STYLES = ("rounded", "simple", "professional")
SIZE = {"rounded": {"size_cm": {"h": 100, "w": 113, "d": 36}}, "simple": {"size_cm": {"h": 100, "w": 118, "d": 46}}}


def build_body(style: str) -> Rig:
    """One style of the wolf: the shared skeleton and metadata, that style's drawing."""
    r = Rig("Wolf", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **{**META, **SIZE.get(style, {})})
    if style == "rounded":
        r = draw_rounded(r)
    else:
        P = PROPS[style]
        J = joints(P)
        (draw_simple if style == "simple" else draw_professional)(r, J, P)
        r.data["merge_outline"] = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
        r = front_view(r)
    r.data["description"] = (f"{style.capitalize()} grey wolf with erect ears, a long muzzle and a bushy dark-tipped "
                             "tail, side view facing right; front view; trots, blinks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "wolf"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or STYLES:
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"wolf-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
