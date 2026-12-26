#!/usr/bin/env python3
"""The lion in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS per style + joints(P) + draw_<style>(r, J, P)
+ build(style).

    python scripts/dev/assets/items/lion.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/lion.py --style simple --save  # check, and save when the self-check is clear

Adult male lion: tawny body, level back, deep chest, big mane round the face (its own part "mane" on the
head, so it nods with it and stays out of the head share), cream muzzle, small round ears, long tail with a
dark tuft. Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l =
far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, even  # noqa: E402

META = dict(id="lion", name="lion", emoji="1F981", group="animals_nature", subgroup="animal-mammal",
            tags=["lion", "animal", "mammal", "big cat", "wild", "savanna", "king"], kind="creature",
            template="quadruped", size_cm={"h": 125, "w": 200, "d": 70}, plan="paw", drawn="side", main="fur",
            tier=1, aliases=["lion face", "big cat"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6),
    "eye_r": ("head", 9), "ear_l": ("head", 3), "ear_r": ("head", 8),
    "tail_1": ("hips", 1), "tail_2": ("tail_1", -5), "tail_3": ("tail_2", -6),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": -3, "arm_upper_r": -3, "arm_lower_l": -2, "arm_lower_r": -2, "hand_l": -1, "hand_r": -1,
           "ear_l": 7, "ear_r": 7, "tail_1": -10, "tail_2": -11, "tail_3": -12, "leg_upper_l": -12,
           "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12, "foot_r": -12}
PROPS = {
    "simple": {"bl": 96, "bh": 38, "leg": 36, "head": 42, "lw": 13, "cw": 60, "tail": 56, "tw": 8, "far": 7,
               "fw": 0.62, "bk": 1.02, "mane": 1.0},
    "professional": {"bl": 120, "bh": 42, "leg": 52, "head": 34, "lw": 12.5, "cw": 64, "tail": 80, "tw": 7.5,
                     "far": 9, "fw": 0.95, "bk": 0.9, "mane": 1.05},
}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    bl, bh, leg, hd, far = P["bl"], P["bh"], P["leg"], P["head"], P["far"]
    T = -(leg + bh)
    hx, hy = bl * 0.5, T - hd * 0.42
    tl = P["tail"]
    t1 = (-bl * 0.48, T + bh * 0.18)
    t2 = (t1[0] - tl * 0.3, t1[1] + tl * 0.34)
    t3 = (t2[0] - tl * 0.28, t2[1] + tl * 0.16)
    tip = (t3[0] - tl * 0.2, t3[1] - tl * 0.14)
    J = {"hips": (-bl * 0.22, T + bh * 0.5), "chest": (bl * 0.18, T + bh * 0.5), "neck": (bl * 0.34, T + bh * 0.25),
         "head": (hx - hd * 0.25, hy + hd * 0.35),
         "eye_r": (hx + hd * 0.2, hy - hd * 0.16),
         "ear_r": (hx - hd * 0.2, hy - hd * 0.5), "ear_l": (hx - hd * 0.3, hy - hd * 0.52),
         "tail_1": t1, "tail_2": t2, "tail_3": tip, "_t3": t3, "_h": (hx, hy), "_T": (0, T)}
    for s, dx in (("l", -far), ("r", 0)):
        ax = bl * 0.32 + dx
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


def front_view(r):
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_Z[p["id"]]} if p["id"] in FRONT_Z else {})}
    return r.view("front", pose)


def seg(a, b, w0, w1, ext=2.0, cap=0.0):
    """A tapered limb from joint a to b, reaching ext past a into the parent."""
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
    """A broad flat-bottomed paw standing on y 0 at x (toes forward = right)."""
    if not front:
        return [[x - w / 2, 0], [x - w / 2, -h * 0.7], [x - w * 0.3, -h], [x + w * 0.3, -h], [x + w / 2, -h * 0.7],
                [x + w / 2, 0]]
    return [[x - w * 0.42, 0], [x - w * 0.42, -h * 0.8], [x - w * 0.12, -h], [x + w * 0.45, -h * 0.85],
            [x + w * 0.8, -h * 0.4], [x + w * 0.8, 0]]


BELLY = [(-0.38, -0.02), (-0.26, 0.1), (-0.12, 0.12), (0.0, 0.08), (0.12, 0.02), (0.24, -0.02), (0.36, -0.02)]


def belly(P, f):
    pts = BELLY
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
    hips = [[bl * 0.2, T + bh * 0.2], [bl * 0.1, T + 1], [-bl * 0.4, T + 2], [-bl * 0.52, T + bh * 0.3],
            [-bl * 0.5, T + bh * 0.8]] + run([-0.38, -0.26, -0.12, -0.06, 0.0, 0.06, 0.12]) \
        + [[bl * 0.2, belly(P, 0.2) - lift]]
    chest = [[-bl * 0.14, T + bh * 0.2], [-bl * 0.06, T], [bl * 0.3, T - 1], [bl * 0.45, T + bh * 0.22],
             [bl * 0.5, T + bh * 0.6], [bl * 0.43, -leg + 1]] + run([0.36, 0.24, 0.12, 0.06, 0.0, -0.06]) \
        + [[-bl * 0.14, belly(P, -0.14) - lift]]
    return hips, chest


def under_pts(P, f0, f1, depth=0.22):
    bl, bh = P["bl"], P["bh"]
    n = 8
    fs = [f0 + (f1 - f0) * i / n for i in range(n + 1)]
    low = [[bl * f, belly(P, f) - 0.8] for f in fs]
    high = [[bl * f, belly(P, f) - bh * depth * (0.35 + 0.65 * math.sin(math.pi * (0.15 + 0.7 * i / n)))]
            for i, f in enumerate(fs)]
    return low + high[::-1]


def head_pts(P, J):
    """Side face: rounded skull, broad blunt muzzle, strong chin (the mane frames it from behind)."""
    hd = P["head"]
    hx, hy = J["_h"]
    skull = [[hx - hd * 0.42, hy + hd * 0.1], [hx - hd * 0.38, hy - hd * 0.3], [hx - hd * 0.08, hy - hd * 0.5],
             [hx + hd * 0.28, hy - hd * 0.42], [hx + hd * 0.5, hy - hd * 0.28], [hx + hd * 0.76, hy - hd * 0.2],
             [hx + hd * 0.84, hy + hd * 0.02], [hx + hd * 0.78, hy + hd * 0.24], [hx + hd * 0.56, hy + hd * 0.44],
             [hx + hd * 0.2, hy + hd * 0.48], [hx - hd * 0.24, hy + hd * 0.38]]
    muzzle = [[hx + hd * 0.42, hy - hd * 0.12], [hx + hd * 0.72, hy - hd * 0.1], [hx + hd * 0.76, hy + hd * 0.2],
              [hx + hd * 0.56, hy + hd * 0.38], [hx + hd * 0.28, hy + hd * 0.4], [hx + hd * 0.26, hy + hd * 0.1]]
    nose = (hx + hd * 0.76, hy - hd * 0.1)
    mouth = [[hx + hd * 0.74, hy + hd * 0.16], [hx + hd * 0.6, hy + hd * 0.22], [hx + hd * 0.44, hy + hd * 0.2]]
    return skull, muzzle, nose, mouth


def mane_pts(P, J, spikes=11, jag=0.12):
    """Side mane: a ring of fur behind the face from over the brow, back over the nape and down to the chest
    front under the chin; ``jag`` = how deep the tufts on the outer edge cut (x the reach)."""
    hd, k = P["head"], P["mane"]
    hx, hy = J["_h"]
    cx, cy = hx - hd * 0.4, hy + hd * 0.22
    rx, ry = hd * 1.05 * k, hd * 1.02 * k
    out = []
    a0, a1 = -105, 138
    n = spikes * 2
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n + 180)
        f = 1.0 if i % 2 == 0 else 1.0 - jag
        out.append([cx + math.cos(a) * rx * f, cy + math.sin(a) * ry * f])
    out += [[hx + hd * 0.2, hy + hd * 0.5], [hx + hd * 0.1, hy - hd * 0.1], [hx + hd * 0.2, hy - hd * 0.46]]
    return out


def ear_pts(P, J, far=False):
    hd = P["head"]
    x, y = J["ear_l" if far else "ear_r"]
    r = hd * 0.16
    return [[x + math.cos(math.radians(a)) * r, y + math.sin(math.radians(a)) * r * 1.05] for a in range(180, 361, 30)] \
        + [[x + r * 0.7, y + r * 1.2], [x - r * 0.7, y + r * 1.2]]


def front_hy(P, J):
    return J["_h"][1] + P["head"] * 0.3


def front_head_pts(P, J):
    hd = P["head"]
    hy = front_hy(P, J)
    skull = [[-hd * 0.34, hy - hd * 0.5], [hd * 0.34, hy - hd * 0.5], [hd * 0.5, hy - hd * 0.18],
             [hd * 0.46, hy + hd * 0.18], [hd * 0.26, hy + hd * 0.48], [-hd * 0.26, hy + hd * 0.48],
             [-hd * 0.46, hy + hd * 0.18], [-hd * 0.5, hy - hd * 0.18]]
    muzzle = [[-hd * 0.1, hy + hd * 0.08], [hd * 0.1, hy + hd * 0.08], [hd * 0.3, hy + hd * 0.22],
              [hd * 0.3, hy + hd * 0.36], [hd * 0.12, hy + hd * 0.45], [-hd * 0.12, hy + hd * 0.45],
              [-hd * 0.3, hy + hd * 0.36], [-hd * 0.3, hy + hd * 0.22]]
    return skull, muzzle


def front_mane_pts(P, J, spikes=16, jag=0.12):
    hd, k = P["head"], P["mane"]
    hy = front_hy(P, J)
    cx, cy = 0, hy + hd * 0.08
    rx, ry = hd * 0.92 * k, hd * 0.92 * k
    out = []
    n = spikes * 2
    for i in range(n):
        a = math.radians(-90 + 360 * i / n)
        f = 1.0 if i % 2 == 0 else 1.0 - jag
        out.append([cx + math.cos(a) * rx * f, cy + math.sin(a) * ry * f])
    return out


def front_ear_pts(P, J, side):
    hd = P["head"]
    hy = front_hy(P, J)
    s = 1 if side == "l" else -1
    x, y, r = s * hd * 0.42, hy - hd * 0.5, hd * 0.17
    return [[x + math.cos(math.radians(a)) * r, y + math.sin(math.radians(a)) * r] for a in range(180, 361, 30)] \
        + [[x + r * 0.8, y + r * 1.1], [x - r * 0.8, y + r * 1.1]]


def front_body_pts(P, J):
    bh, leg, hd = P["bh"], P["leg"], P["head"]
    W = P["cw"] * P["fw"]
    T = -(leg + bh)
    bk = -leg * P["bk"]
    chest = [[-W * 0.38, T], [W * 0.38, T], [W * 0.52, T + bh * 0.4], [W * 0.44, -leg * 0.96], [W * 0.2, bk],
             [0, bk - bh * 0.12], [-W * 0.2, bk], [-W * 0.44, -leg * 0.96], [-W * 0.52, T + bh * 0.4]]
    return chest


def limb(r, a, b, w0, w1, fill, look, ext=2.0, cap=0.0):
    return r.poly(seg(a, b, w0, w1, ext=ext, cap=cap), fill, smooth=look["smooth"])


def _draw(r, J, P, look):
    bl, bh, leg, hd, lw = P["bl"], P["bh"], P["leg"], P["head"], P["lw"]
    T = -(leg + bh)
    hx, hy = J["_h"]
    sm = look["smooth"]
    simple = look["simple"]
    hips, chest = body_pts(P)
    fchest = front_body_pts(P, J)

    part(r, J, "hips").poly(hips, "$fur", smooth=sm)
    if simple:
        _lit, dark = chord_split(hips, (-bl * 0.55, -leg - bh * 0.02), (bl * 0.25, -leg - bh * 0.42), least=4)
        if dark:
            r.poly(dark, "$fur.shade", stroke="none")
    else:
        r.poly(under_pts(P, -0.38, -0.15), "$fur.shade", smooth=True, stroke="none")
    r.draw("front").draw()

    part(r, J, "chest").poly(chest, "$fur", smooth=sm)
    if simple:
        _lit, dark = chord_split(chest, (-bl * 0.2, -leg - bh * 0.32), (bl * 0.55, -leg - bh * 0.02), least=4)
        if dark:
            r.poly(dark, "$fur.shade", stroke="none")
    else:
        r.poly(under_pts(P, -0.15, 0.24), "$fur.shade", smooth=True, stroke="none")
    r.draw("front").poly(fchest, "$fur", smooth=sm)
    W = P["cw"] * P["fw"]
    if simple:
        _lit, dark = chord_split(fchest, (-W * 0.6, -leg * 0.9), (W * 0.6, T + bh * 0.3), least=4)
        if dark:
            r.poly(dark, "$fur.shade", stroke="none")
    r.draw()

    mp = mane_pts(P, J, **look["mane"])
    part(r, J, "neck").poly(mp, "$mane", smooth=look["mane_smooth"])
    hxm, hym = hx - hd * 0.4, hy + hd * 0.22
    if simple:
        _lit, dark = chord_split(mp, (hxm - hd * 1.3, hym + hd * 0.45), (hxm + hd * 0.6, hym + hd * 1.2), least=4)
        if dark:
            r.poly(dark, "$mane.shade", stroke="none")
    else:
        r.poly([[hxm - hd * 0.85, hym + hd * 0.15], [hxm - hd * 0.55, hym + hd * 0.7], [hxm + hd * 0.1, hym + hd * 0.9],
                [hxm + hd * 0.45, hym + hd * 0.72], [hxm, hym + hd * 0.5], [hxm - hd * 0.5, hym + hd * 0.15]],
               "$mane.shade", smooth=True, stroke="none")
    fm = front_mane_pts(P, J, **look["fmane"])
    r.draw("front").poly(fm, "$mane", smooth=look["mane_smooth"])
    fy = front_hy(P, J)
    if simple:
        _lit, dark = chord_split(fm, (-hd * 1.2, fy + hd * 0.9), (hd * 1.2, fy - hd * 0.1), least=4)
        if dark:
            r.poly(dark, "$mane.shade", stroke="none")
    r.draw()

    skull, muzzle, nose, mouth = head_pts(P, J)
    fskull, fmuzzle = front_head_pts(P, J)
    part(r, J, "head").poly(skull, "$fur", smooth=look["head_smooth"])
    if simple:
        _lit, dark = chord_split(skull, (hx - hd * 0.5, hy + hd * 0.42), (hx + hd * 0.1, hy + hd * 0.6), least=3)
        if dark:
            r.poly(dark, "$fur.shade", stroke="none")
    r.poly(muzzle, "$belly", smooth=look["head_smooth"], **look["detail_kw"])
    look["nose"](r, nose[0], nose[1], hd)
    r.line(mouth, "$line", look["mouth"])
    if look.get("gloss"):
        r.ellipse(hx - hd * 0.05, hy - hd * 0.33, hd * 0.17, hd * 0.06, "$fur.light", rotate=-10, stroke="none")
    r.draw("front").poly(fskull, "$fur", smooth=look["head_smooth"])
    r.poly(fmuzzle, "$belly", smooth=look["head_smooth"], **look["detail_kw"])
    look["nose"](r, 0, fy + hd * 0.14, hd, front=True)
    r.line([[-hd * 0.14, fy + hd * 0.28], [0, fy + hd * 0.34], [hd * 0.14, fy + hd * 0.28]], "$line", look["mouth"])
    if look.get("gloss"):
        r.ellipse(-hd * 0.18, fy - hd * 0.34, hd * 0.14, hd * 0.05, "$fur.light", rotate=-10, stroke="none")
    r.draw()

    ex, ey = J["eye_r"]
    fey = fy - hd * 0.12
    part(r, J, "eye_r")
    look["eye"](r, ex, ey, hd)
    r.draw("front")
    for e in (-hd * 0.2, hd * 0.2):
        look["eye"](r, e, fey, hd)
    r.draw("closed")
    look["blink"](r, ex, ey, hd)
    r.draw("closed@front")
    for e in (-hd * 0.2, hd * 0.2):
        look["blink"](r, e, fey, hd)
    r.draw()

    part(r, J, "ear_l").poly(ear_pts(P, J, far=True), "$fur.shade", smooth=look["head_smooth"])
    r.draw("front").poly(front_ear_pts(P, J, "l"), "$fur", smooth=look["head_smooth"])
    _inner(r, front_ear_pts(P, J, "l"), look)
    r.draw()
    part(r, J, "ear_r").poly(ear_pts(P, J), "$fur", smooth=look["head_smooth"])
    _inner(r, ear_pts(P, J), look)
    r.draw("front").poly(front_ear_pts(P, J, "r"), "$fur", smooth=look["head_smooth"])
    _inner(r, front_ear_pts(P, J, "r"), look)
    r.draw()

    # tail: one long curve down from the rump, hanging, the tip curling up into a dark tuft
    tl, tw = P["tail"], P["tw"]
    t1, t2, t3, tip = J["tail_1"], J["tail_2"], J["_t3"], J["tail_3"]
    part(r, J, "tail_1").poly(seg(t1, t2, tw * 1.2, tw * 0.9, ext=8), "$fur", smooth=sm)
    r.draw("front").draw()
    part(r, J, "tail_2").poly(seg(t2, t3, tw * 0.9, tw * 0.7, ext=3), "$fur", smooth=sm)
    r.poly(seg(t3, tip, tw * 0.7, tw * 0.55, ext=1), "$fur", smooth=sm)
    r.circle(t2[0], t2[1], tw * 0.45, "$fur", stroke="none")
    r.draw("front").draw()
    part(r, J, "tail_3")
    look["tuft"](r, tip, t3, tw)
    r.draw("front").draw()

    for s in ("l", "r"):
        fill = "$fur.shade" if s == "l" else "$fur"
        sx = 1 if s == "l" else -1
        Wf = P["cw"] * P["fw"]
        fl, fsp = look["front_leg_x"], look["front_splay"]
        fx, fx2, fx3 = sx * Wf * fl, sx * Wf * (fl + fsp / 3), sx * Wf * (fl + fsp)
        fw0, fw1, fw2 = look["front_leg_w"]
        sh, el, wr = J[f"arm_upper_{s}"], J[f"arm_lower_{s}"], J[f"hand_{s}"]
        part(r, J, f"arm_upper_{s}")
        limb(r, sh, el, lw * 1.75, lw * 1.15, fill, look, ext=6, cap=look["cap"])
        r.draw("front")
        limb(r, (fx, sh[1]), (fx2, el[1]), lw * fw0, lw * fw1, "$fur", look, ext=2, cap=look["cap"])
        r.draw()
        part(r, J, f"arm_lower_{s}")
        limb(r, el, wr, lw * 1.1, lw * 0.92, fill, look, ext=3, cap=look["cap"])
        r.draw("front")
        limb(r, (fx2, el[1]), (fx3, wr[1]), lw * fw1, lw * fw2, "$fur", look, ext=3, cap=look["cap"])
        r.draw()
        part(r, J, f"hand_{s}")
        limb(r, wr, (wr[0] + 1, -lw * 0.4), lw * 0.92, lw * 0.88, fill, look, ext=2)
        r.poly(paw(wr[0] + 1, lw * 1.4, lw * 0.75), fill, smooth=sm)
        r.draw("front")
        r.poly(paw(fx3, lw * 1.4, lw * 0.85, front=False), "$fur", smooth=sm)
        r.draw()

        hp, kn, hk = J[f"leg_upper_{s}"], J[f"leg_lower_{s}"], J[f"foot_{s}"]
        thigh = [[hp[0] - bl * 0.16, hp[1] - bh * 0.17], [hp[0] + bl * 0.07, hp[1] - bh * 0.3],
                 [kn[0] + lw * 0.7, kn[1] - 2], [kn[0] + lw * 0.3, kn[1] + lw * 0.55], [kn[0] - lw * 0.8, kn[1] + 1],
                 [hp[0] - bl * 0.16, -leg - bh * 0.08]]
        part(r, J, f"leg_upper_{s}").poly(thigh, fill, smooth=look["thigh_smooth"])
        r.draw("front").draw()
        part(r, J, f"leg_lower_{s}")
        limb(r, kn, hk, lw * 1.25, lw * 0.9, fill, look, ext=4, cap=look["cap"])
        r.draw("front").draw()
        part(r, J, f"foot_{s}")
        limb(r, hk, (hk[0] + 2, -lw * 0.4), lw * 0.9, lw * 0.86, fill, look, ext=3)
        r.poly(paw(hk[0] + 2, lw * 1.4, lw * 0.75), fill, smooth=sm)
        r.draw("front")
        limb(r, (fx3, -leg * 0.3), (fx3, -lw * 0.4), lw * 0.85, lw * 0.8, "$fur.shade", look, ext=2)
        r.poly(paw(fx3, lw * 0.95, lw * 0.65, front=False), "$fur.shade", smooth=sm)
        r.draw()


def _inner(r, pts, look):
    """Dark inner ear: the ear shape shrunk towards its base centre (stroke none)."""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = max(p[1] for p in pts)
    r.poly([[cx + (x - cx) * 0.55, cy + (y - cy) * 0.6] for x, y in pts], "$inner", smooth=look["head_smooth"],
           stroke="none")


def _blink(width):
    def blink(r, x, y, hd):
        r.line([[x - hd * 0.09, y], [x, y + hd * 0.05], [x + hd * 0.09, y]], "$eye", width)
    return blink


def _eye_plain(r, x, y, hd):
    r.ellipse(x, y, hd * 0.085, hd * 0.1, "$eye", stroke="none")


def _nose_simple(r, x, y, hd, front=False):
    w = hd * 0.11
    h = w * 1.1
    x += 0 if front else -w * 0.45
    r.poly([[x - w, y - h * 0.5], [x + w, y - h * 0.5], [x + w * 0.25, y + h * 0.55], [x - w * 0.25, y + h * 0.55]],
           "$nose", stroke="none")


def _tuft_simple(r, tip, base, tw):
    ang = math.atan2(tip[1] - base[1], tip[0] - base[0])
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    L, W = tw * 2.6, tw * 1.15
    bx, by = tip[0] - ux * tw * 0.8, tip[1] - uy * tw * 0.8
    r.poly([[bx + nx * W * 0.5, by + ny * W * 0.5], [bx + ux * L * 0.45 + nx * W, by + uy * L * 0.45 + ny * W],
            [bx + ux * L, by + uy * L], [bx + ux * L * 0.45 - nx * W, by + uy * L * 0.45 - ny * W],
            [bx - nx * W * 0.5, by - ny * W * 0.5]], "$tuft")


def draw_simple(r, J, P):
    _draw(r, J, P, {"simple": True, "smooth": False, "head_smooth": False, "thigh_smooth": False, "cap": 0,
                    "detail_kw": {"stroke": "none"}, "nose": _nose_simple, "eye": _eye_plain, "blink": _blink(2.6),
                    "mouth": 2.6, "tuft": _tuft_simple, "mane": {"spikes": 9, "jag": 0.2},
                    "fmane": {"spikes": 10, "jag": 0.14}, "mane_smooth": False,
                    "front_leg_x": 0.56, "front_splay": 0.05, "front_leg_w": (1.25, 1.1, 1.0)})


def _eye_oval(r, x, y, hd):
    r.ellipse(x, y, hd * 0.065, hd * 0.085, "$eye", stroke="none").circle(x + hd * 0.02, y - hd * 0.03,
                                                                         hd * 0.045, "#ffffff", stroke="none")


def _nose_round(r, x, y, hd, front=False):
    r.ellipse(x, y, hd * (0.13 if front else 0.085), hd * 0.07, "$nose", stroke="none")


def _tuft_pro(r, tip, base, tw):
    ang = math.atan2(tip[1] - base[1], tip[0] - base[0])
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    L, W = tw * 3.0, tw * 1.05
    bx, by = tip[0] - ux * tw * 0.9, tip[1] - uy * tw * 0.9
    r.poly([[bx + nx * W * 0.45, by + ny * W * 0.45], [bx + ux * L * 0.5 + nx * W, by + uy * L * 0.5 + ny * W],
            [bx + ux * L, by + uy * L], [bx + ux * L * 0.5 - nx * W, by + uy * L * 0.5 - ny * W],
            [bx - nx * W * 0.45, by - ny * W * 0.45]], "$tuft", smooth=True)


def draw_professional(r, J, P):
    _draw(r, J, P, {"simple": False, "smooth": True, "head_smooth": True, "thigh_smooth": True, "cap": 0.3,
                    "detail_kw": {}, "nose": _nose_round, "eye": _eye_oval, "blink": _blink(2), "gloss": True,
                    "mouth": 1.5, "tuft": _tuft_pro, "mane": {"spikes": 9, "jag": 0.08},
                    "fmane": {"spikes": 13, "jag": 0.07}, "mane_smooth": True,
                    "front_leg_x": 0.4, "front_splay": 0.08, "front_leg_w": (1.3, 1.15, 1.05)})


def draw_rounded(r):
    import _rounded as RD
    X = 6
    r.part("hips", [-16, -44], std="hips", z=0).ellipse(-18, -44, 30, 21, "$fur")
    r.draw("front").ellipse(X, -42, 24, 22, "$fur").draw()
    r.part("chest", [14, -48], parent="hips", std="chest", z=2).ellipse(14, -48, 25, 24, "$fur")
    r.ellipse(28, -40, 10, 13, "$belly", rotate=-15, stroke="none")
    r.draw("front").ellipse(X, -48, 23, 22, "$fur").ellipse(X, -40, 12, 13, "$belly", stroke="none").draw()
    hx, hy = 40, -88
    r.part("neck", [30, -66], parent="chest", std="neck", z=4).circle(hx - 7, hy + 4, 33, "$mane")
    for a, rr in ((200, 13), (240, 13), (285, 13), (155, 14), (115, 14), (72, 13)):
        t = math.radians(a)
        r.circle(hx - 7 + math.cos(t) * 31, hy + 4 + math.sin(t) * 31, rr, "$mane")
    r.draw("front").circle(X, hy + 4, 34, "$mane")
    for a in range(0, 360, 45):
        t = math.radians(a - 90)
        r.circle(X + math.cos(t) * 32, hy + 4 + math.sin(t) * 32, 12, "$mane")
    r.draw()
    r.part("head", [34, -70], parent="neck", std="head", z=6).ellipse(hx + 2, hy, 21, 20, "$fur")
    muzzle = (hx + 20, hy + 7)
    r.ellipse(muzzle[0], muzzle[1], 13, 11, "$fur")
    r.ellipse(muzzle[0], muzzle[1] + 1, 11, 9, "$belly", stroke="none")
    r.ellipse(muzzle[0] + 6.5, muzzle[1] - 4.5, 5, 4.2, "$nose", stroke="none")
    r.line([[muzzle[0] - 4, muzzle[1] + 6], [muzzle[0] + 2, muzzle[1] + 8], [muzzle[0] + 8, muzzle[1] + 5]],
           "$line", 2.6)
    r.draw("front").ellipse(X, hy + 2, 23, 21, "$fur").ellipse(X, hy + 12, 14, 10, "$belly", stroke="none")
    r.ellipse(X, hy + 7, 6.5, 5, "$nose", stroke="none")
    r.line([[X - 6, hy + 16], [X, hy + 18], [X + 6, hy + 16]], "$line", 2.6).draw()
    r.part("eye_r", [hx + 10, hy - 6], parent="head", std="eye_r", z=9)
    RD.eye(r, hx + 10, hy - 6, 4.2, 5.6)
    r.draw("front")
    for ex in (X - 10, X + 10):
        RD.eye(r, ex, hy - 4, 4.2, 5.6)
    r.draw("closed")
    RD.closed_eye(r, hx + 10, hy - 6, 4.2)
    r.draw("closed@front")
    for ex in (X - 10, X + 10):
        RD.closed_eye(r, ex, hy - 4, 4.2)
    r.draw()
    r.part("ear_l", [hx - 14, hy - 18], parent="head", std="ear_l", z=3).circle(hx - 16, hy - 20, 8, "$fur.shade")
    r.draw("front").circle(X + 19, hy - 18, 8, "$fur").circle(X + 19, hy - 17, 4.5, "$inner", stroke="none").draw()
    r.part("ear_r", [hx - 6, hy - 20], parent="head", std="ear_r", z=8).circle(hx - 6, hy - 20, 8, "$fur")
    r.circle(hx - 6, hy - 19, 4.5, "$inner", stroke="none")
    r.draw("front").circle(X - 19, hy - 18, 8, "$fur").circle(X - 19, hy - 17, 4.5, "$inner", stroke="none").draw()
    # tail: hangs from the rump, curls up at the end into a big round dark tuft
    r.part("tail_1", [-44, -54], parent="hips", std="tail_1", z=-4).capsule([-44, -54], [-62, -38], 5.5, 5, "$fur")
    r.draw("front").draw()
    r.part("tail_2", [-62, -38], parent="tail_1", std="tail_2", z=-5).capsule([-62, -38], [-80, -34], 5, 4.2, "$fur")
    r.capsule([-80, -34], [-90, -42], 4.2, 3.6, "$fur")
    r.draw("front").draw()
    tuft = [(-92 + 9 * math.cos(math.radians(a)), -47 + 9 * math.sin(math.radians(a))) for a in range(-60, 181, 20)]
    tuft = tuft[::-1] + [(-103, -63)]
    r.part("tail_3", [-90, -42], parent="tail_2", std="tail_3", z=-6).poly(even(tuft, 2.5), "$tuft", smooth=True)
    r.draw("front").draw()
    RD.shift(r, -4)
    RD.quad_legs(r, fx=20, hx=-28, top_f=-36, top_h=-46, X=X, limb=8, low="$fur", paw="$fur", knee=-20,
                 thigh=(19, 17), front_sep=10, hind_sep=19)
    return RD.views(r, "front", {**RD.QUAD_FRONT_Z, "neck": 4, "ear_l": 7, "ear_r": 7, "tail_3": -12})


COLOURS = {
    "rounded": {"fur": "#f0b040", "mane": "#c0642a", "belly": "#fff3dc", "inner": "#7a4424", "nose": "#5d3a2a",
                "tuft": "#7a4424", "eye": "#2b2118", "line": "#5a3a10"},
    "simple": {"fur": "#eaa94c", "mane": "#b8642c", "belly": "#fff3dc", "inner": "#7a4424", "nose": "#5d3a2a",
               "tuft": "#7a4424", "eye": "#2b2118", "line": "#865213"},
    "professional": {"fur": "#d6a462", "mane": "#975f3c", "belly": "#f8efdc", "inner": "#6b4128", "nose": "#5a3a2e",
                     "tuft": "#6b4128", "eye": "#262b33", "line": "#553a20"},
}
DRAW = {"rounded": None, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 125, "w": 165, "d": 80}}


def _build_body(style: str) -> Rig:
    r = Rig("Lion", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **{**META, **({"size_cm": SIZE[style]} if style in SIZE else {})})
    if style == "rounded":
        r = draw_rounded(r)
        r.data["merge_outline"] = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
    else:
        P = PROPS[style]
        J = joints(P)
        DRAW[style](r, J, P)
        r.data["merge_outline"] = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
        r = front_view(r)
    r.data["description"] = (f"{style.capitalize()} lion with a big mane and a tufted tail, side view facing right; "
                             "front view; trots, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "lion"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"lion-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
