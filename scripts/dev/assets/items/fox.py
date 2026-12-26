#!/usr/bin/env python3
"""Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (shade tone, back and up)."""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

META = dict(id="fox", name="fox", emoji="1F98A", group="animals_nature", subgroup="animal-mammal",
            tags=["fox", "animal", "mammal", "wild", "red fox"], kind="creature", template="quadruped",
            size_cm={"h": 48, "w": 72, "d": 28}, plan="paw", drawn="side", main="fur", tier=1)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "head": ("chest", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", -6), "tail_2": ("tail_1", -5),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": -3, "arm_upper_r": -3, "arm_lower_l": -2, "arm_lower_r": -2, "hand_l": -1, "hand_r": -1,
           "ear_l": 3, "ear_r": 8, "tail_1": -10, "tail_2": -9}
PROPS = {
    "rounded": {"bl": 74, "bh": 32, "leg": 40, "head": 48, "ear": 14, "ew": 0.5, "tl": 58, "tw": 32, "muz": 0.55,
                "lw": 14, "far": 5, "round": True, "fs": 0.78, "tip": 0.8},
    "simple": {"bl": 70, "bh": 30, "leg": 28, "head": 40, "ear": 16, "ew": 0.44, "tl": 56, "tw": 26, "muz": 0.78,
               "lw": 11, "far": 5, "far_ear": 0.2},
    "professional": {"bl": 80, "bh": 26, "leg": 40, "head": 30, "ear": 17, "ew": 0.38, "tl": 62, "tw": 30,
                     "muz": 1.0, "lw": 8, "far": 5, "far_sock": "#6d4c41", "fel": 0.76, "few": 1.45},
}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    bl, bh, leg, hd, tl = P["bl"], P["bh"], P["leg"], P["head"], P["tl"]
    top = leg + bh
    hx, hy = bl * 0.42 + hd * 0.12, -(top + hd * 0.22)
    J = {"hips": (-bl * 0.22, -(leg + bh * 0.5)), "chest": (bl * 0.18, -(leg + bh * 0.5)),
         "head": (bl * 0.4, -(top - bh * 0.15)), "eye_r": (hx + hd * 0.22, hy - hd * 0.1),
         "ear_l": (hx - hd * P.get("far_ear", 0.3), hy - hd * 0.36), "ear_r": (hx - hd * 0.14, hy - hd * 0.42),
         "_hx": (hx, hy), "_X": (bl * 0.3, 0)}
    t1 = (-bl * 0.46, -(leg + bh * 0.66))
    t2 = (t1[0] - tl * 0.48, t1[1] + tl * 0.24)
    J["tail_1"], J["tail_2"] = t1, t2
    J["_tip"] = (t2[0] - tl * 0.5, t2[1] + tl * 0.06)
    for s, dx in (("l", P["far"]), ("r", 0)):
        ax, gx = bl * 0.3 + dx, -bl * 0.3 - dx
        J[f"arm_upper_{s}"] = (ax, -(leg + bh * 0.4))
        J[f"leg_upper_{s}"] = (gx, -(leg + bh * 0.5))
        if P.get("round"):
            J[f"arm_lower_{s}"] = (ax, -leg * 0.8)
            J[f"hand_{s}"] = (ax, -leg * 0.16)
            J[f"leg_lower_{s}"] = (gx + bl * 0.02, -leg * 0.8)
            J[f"foot_{s}"] = (gx + bl * 0.02, -leg * 0.16)
            continue
        J[f"arm_lower_{s}"] = (ax - 1, -leg * 0.62)
        J[f"hand_{s}"] = (ax, -leg * 0.24)
        J[f"leg_lower_{s}"] = (gx + bl * 0.08, -leg * 0.6)
        J[f"foot_{s}"] = (gx - bl * 0.06, -leg * 0.3)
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


def ribbon(pts, ws):
    """A tapered band along a centre line (pts) with widths ws (0 = a point): limbs, tails."""
    left, right = [], []
    n = len(pts)
    for i, ((x, y), w) in enumerate(zip(pts, ws)):
        a = pts[max(i - 1, 0)]
        b = pts[min(i + 1, n - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / d, dx / d
        if w <= 0:
            left.append([x, y])
            continue
        left.append([x + nx * w / 2, y + ny * w / 2])
        right.append([x - nx * w / 2, y - ny * w / 2])
    return left + right[::-1]


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def H(J, P, dx, dy):
    """A point on the side head, in head heights from the skull centre."""
    hx, hy = J["_hx"]
    return [hx + dx * P["head"], hy + dy * P["head"]]


FRONT_DROP = 0.24


def F(J, P, dx, dy):
    """A point on the front face (centre line X), the head lowered by FRONT_DROP."""
    X = J["_X"][0]
    return [X + dx * P["head"], J["_hx"][1] + (dy + FRONT_DROP) * P["head"]]


def side_head(J, P):
    m = P["muz"]
    return [H(J, P, 0.0, -0.5), H(J, P, -0.36, -0.4), H(J, P, -0.5, -0.05), H(J, P, -0.38, 0.32),
            H(J, P, -0.1, 0.5), H(J, P, 0.3, 0.42), H(J, P, 0.45 + m * 0.4, 0.3), H(J, P, 0.42 + m * 0.55, 0.16),
            H(J, P, 0.38 + m * 0.5, 0.06), H(J, P, 0.36, -0.18), H(J, P, 0.22, -0.4)]


def side_cheek(J, P):
    m = P["muz"]
    return [H(J, P, -0.42, 0.12), H(J, P, 0.0, 0.1), H(J, P, 0.42, 0.14), H(J, P, 0.42 + m * 0.5, 0.2),
            H(J, P, 0.44 + m * 0.38, 0.29), H(J, P, 0.3, 0.4), H(J, P, -0.1, 0.48), H(J, P, -0.34, 0.32)]


def nose_at(J, P):
    return H(J, P, 0.41 + P["muz"] * 0.55, 0.12)


def front_head(J, P):
    return [F(J, P, 0, -0.5), F(J, P, 0.4, -0.38), F(J, P, 0.52, -0.05), F(J, P, 0.66, 0.16), F(J, P, 0.3, 0.38),
            F(J, P, 0, 0.52), F(J, P, -0.3, 0.38), F(J, P, -0.66, 0.16), F(J, P, -0.52, -0.05), F(J, P, -0.4, -0.38)]


def front_cheek(J, P):
    return [F(J, P, -0.62, 0.15), F(J, P, -0.2, 0.06), F(J, P, 0, 0.16), F(J, P, 0.2, 0.06), F(J, P, 0.62, 0.15),
            F(J, P, 0.28, 0.37), F(J, P, 0, 0.5), F(J, P, -0.28, 0.37)]


def side_body(J, P):
    bl, bh, leg = P["bl"], P["bh"], P["leg"]
    hips = [[-bl * 0.52, -(leg + bh * 0.25)], [-bl * 0.5, -(leg + bh * 0.88)], [-bl * 0.25, -(leg + bh)],
            [bl * 0.05, -(leg + bh * 0.96)], [bl * 0.05, -leg * 1.02], [-bl * 0.3, -leg * 1.05]]
    hx, hy = J["_hx"]
    hd = P["head"]
    chest = [[-bl * 0.06, -(leg + bh * 0.96)], [bl * 0.2, -(leg + bh * 1.0)], [hx - hd * 0.35, hy - hd * 0.05],
             [hx + hd * 0.1, hy + hd * 0.25], [bl * 0.5, -(leg + bh * 0.45)], [bl * 0.4, -leg * 0.95],
             [-bl * 0.06, -leg * 1.02]]
    bib = [[hx - hd * 0.05, hy + hd * 0.3], [bl * 0.5, -(leg + bh * 0.5)], [bl * 0.42, -leg * 1.05],
           [bl * 0.3, -(leg + bh * 0.35)]]
    return hips, chest, bib


def front_body(J, P):
    X, bh, leg = J["_X"][0], P["bh"] * P.get("fs", 1.0), P["leg"]
    hy = F(J, P, 0, 0.3)[1]
    chest = [[X - bh * 0.42, hy], [X + bh * 0.42, hy], [X + bh * 0.72, -(leg + bh * 0.6)],
             [X + bh * 0.62, -leg * 0.98], [X + bh * 0.3, -leg * 0.9], [X - bh * 0.3, -leg * 0.9],
             [X - bh * 0.62, -leg * 0.98], [X - bh * 0.72, -(leg + bh * 0.6)]]
    bib = [[X - bh * 0.32, hy + 2], [X + bh * 0.32, hy + 2], [X + bh * 0.24, -(leg + bh * 0.2)],
           [X, -leg * 0.94], [X - bh * 0.24, -(leg + bh * 0.2)]]
    return chest, bib


def tail_lines(J, P, along_back=False):
    """along_back: the root runs up into the rump along the back line, so the tail's top edge continues the back
    (the root used to meet the rounded rump corner below it: a notch)."""
    t1, t2, tip = J["tail_1"], J["tail_2"], J["_tip"]
    tw = P["tw"]
    c1 = [(t1[0] + 7, t1[1] - 1), t1, lerp(t1, t2, 0.5), lerp(t1, t2, 1.12)]
    if along_back:
        c1 = [(t1[0] + 12, t1[1] - 4), t1, lerp(t1, t2, 0.5), lerp(t1, t2, 1.12)]
    w1 = [tw * (0.29 if along_back else 0.32), tw * (0.5 if along_back else 0.4), tw * 0.78, tw * 0.8]
    c2 = [lerp(t2, t1, 0.12), t2, lerp(t2, tip, 0.45), lerp(t2, tip, 0.8), tip]
    w2 = [tw * 0.8, tw, tw * 0.82, tw * 0.48, 0]
    if along_back:
        c2 = [lerp(t2, t1, 0.35), lerp(t2, t1, 0.12), t2, lerp(t2, tip, 0.45), lerp(t2, tip, 0.8), tip]
        w2 = [tw * 0.5, tw * 0.76, tw * 0.94, tw * 0.82, tw * 0.48, 0]
    c3 = [lerp(t2, tip, 0.56), lerp(t2, tip, 0.8), tip]
    w3 = [tw * 0.72, tw * 0.48, 0]
    return ribbon(c1, w1), ribbon(c2, w2), ribbon(c3, w3)


def front_tail(J, P):
    X, bh, leg, tw = J["_X"][0], P["bh"] * P.get("fs", 1.0), P["leg"], P["tw"]
    # brush hanging behind, sweeping out past the far side's hind leg
    c = [(X + bh * 0.5, -leg * 0.8), (X + bh * 0.85, -leg * 0.55), (X + bh * 1.02, -leg * 0.3)]
    return ribbon(c, [tw * 0.4, tw * 0.55, tw * 0.45]), \
        ribbon([(X + bh * 0.98, -leg * 0.36), (X + bh * 1.07, -leg * 0.22), (X + bh * 1.1, -leg * 0.1)],
               [tw * 0.45, tw * 0.3, 0])


def side_ears(J, P, s):
    x0, y0 = J[f"ear_{s}"]
    el, w = P["ear"] * 1.6, P["head"] * P["ew"]
    tilt = -4 if s == "l" else -1
    outer = [[x0 - w / 2, y0 + 4], [x0 + tilt, y0 - el], [x0 + w / 2, y0 + 4]]
    inner = [[x0 - w * 0.17, y0 + 1], [x0 + tilt * 0.9, y0 - el * 0.5], [x0 + w * 0.17, y0 + 1]]
    k = P.get("tip", 0.62)
    tip = [lerp(outer[0], outer[1], k), outer[1], lerp(outer[2], outer[1], k)]
    return outer, inner, tip


def front_ears(J, P, s):
    sign = 1 if s == "l" else -1
    el, w = P["ear"] * 1.6 * P.get("fel", 1.0), P["head"] * P["ew"] * P.get("few", 1.0)
    bx, by = F(J, P, sign * 0.3, -0.36)
    outer = [[bx - w / 2, by + 4], [bx + sign * w * 0.3, by - el], [bx + w / 2, by + 4]]
    inner = [[bx - w * 0.22, by + 1], [bx + sign * w * 0.24, by - el * 0.6], [bx + w * 0.22, by + 1]]
    tip = [lerp(outer[0], outer[1], 0.7), outer[1], lerp(outer[2], outer[1], 0.7)]
    return outer, inner, tip


def clip_above(pts, y_max):
    """The part of a polygon above y_max (y down): a seam cover stops at the belly line (Sutherland-Hodgman)."""
    out = []
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        ia, ib = a[1] <= y_max, b[1] <= y_max
        if ia:
            out.append(list(a))
        if ia != ib:
            t = (y_max - a[1]) / (b[1] - a[1])
            out.append([a[0] + (b[0] - a[0]) * t, y_max])
    return out


def grow(pts, k):
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return [[cx + (x - cx) * k, cy + (y - cy) * k] for x, y in pts]


def paw(top, w_top, base_x, w, toe):
    """Pastern + paw in one outline: from the wrist / hock (top) down to a low rounded paw pointing forward."""
    tx, ty = top
    h = w * 0.62
    pts = [[tx - w_top / 2, ty], [base_x - w * 0.52, -h * 1.1], [base_x - w * 0.5, 0], [base_x + w * 0.5 + toe, 0],
           [base_x + w * 0.5 + toe, -h * 0.55], [base_x + w * 0.35, -h * 1.05], [tx + w_top / 2, ty]]
    return pts


def legs(r, J, P, smooth=False, cover=False):
    """Legs (every style): tapered limbs with an elbow / stifle and an angled pastern / hock, the paw in a dark sock
    tapering out of the leg; far side in the shade tone. cover: unstroked same-colour patches over each child
    segment's top end and the near limb roots inside the body, so styles with inner lines show no segment seams."""
    bl, bh, leg, lw = P["bl"], P["bh"], P["leg"], P["lw"]
    X = J["_X"][0]
    belly = -leg * 1.07
    for s in ("l", "r"):
        fill = "$fur.shade" if s == "l" else "$fur"
        sock = "$sock"
        sock_side = P.get("far_sock", "$sock.shade") if s == "l" else sock
        near = s == "r"
        ax, ay = J[f"arm_upper_{s}"]
        lx, ly = J[f"arm_lower_{s}"]
        hx_, hy_ = J[f"hand_{s}"]
        up = [(ax - 2, ay - 7), lerp((ax - 2, ay - 7), (lx, ly), 0.5), (lx, ly + 3)]
        arm = ribbon(up, [lw * 1.6, lw * 1.3, lw * 1.05])
        part(r, J, f"arm_upper_{s}").poly(arm, fill, smooth=smooth)
        if cover and near:
            r.poly(clip_above(ribbon(up, [lw * 1.6 + 3, lw * 1.3 + 3, lw * 1.05 + 3]), belly), fill, smooth=smooth,
                   stroke="none")
        sx = 1 if s == "l" else -1
        fx, fx0 = X + sx * bh * 0.44, X + sx * bh * 0.34
        fu = [(fx0, -leg * 0.95), (fx, -leg * 0.4)]
        r.draw("front").poly(ribbon(fu, [lw * 1.25, lw * 1.05]), "$fur", smooth=smooth).draw()
        fore = [(lx, ly - 2), lerp((lx, ly), (hx_, hy_), 0.5), (hx_, hy_ + 2)]
        part(r, J, f"arm_lower_{s}").poly(ribbon(fore, [lw * 1.05, lw * 0.92, lw * 0.82]), fill, smooth=smooth)
        if cover:
            r.poly(ribbon([(lx, ly - 6), fore[1]], [lw * 0.85, lw * 0.75]), fill, smooth=smooth, stroke="none")
        fl = [(fx, -leg * 0.46), (fx, -leg * 0.14)]
        r.draw("front").poly(ribbon(fl, [lw, lw * 0.88]), "$fur", smooth=smooth)
        if cover:
            r.poly(ribbon([(fx, -leg * 0.53), fl[1]], [lw * 0.8, lw * 0.7]), "$fur", smooth=smooth, stroke="none")
        r.draw()
        part(r, J, f"hand_{s}").poly(paw((hx_, hy_ - 1), lw * 0.82, hx_ + lw * 0.3, lw * 0.88, lw * 0.25),
                                     sock_side, smooth=smooth)
        if cover:
            r.poly(ribbon([(hx_, hy_ - 1), (hx_ + lw * 0.15, hy_ * 0.5)], [lw * 0.62, lw * 0.6]), sock_side,
                   smooth=smooth, stroke="none")
        fp = [[fx - lw * 0.44, -leg * 0.18], [fx - lw * 0.62, -lw * 0.4], [fx - lw * 0.55, 0], [fx + lw * 0.55, 0],
              [fx + lw * 0.62, -lw * 0.4], [fx + lw * 0.44, -leg * 0.18]]
        r.draw("front").poly(fp, sock, smooth=smooth)
        if cover:
            r.poly([[fx - lw * 0.32, -leg * 0.2], [fx + lw * 0.32, -leg * 0.2], [fx + lw * 0.3, -leg * 0.1],
                    [fx - lw * 0.3, -leg * 0.1]], sock, stroke="none")
        r.draw()
        gx, gy = J[f"leg_upper_{s}"]
        kx, ky = J[f"leg_lower_{s}"]
        tx, ty = J[f"foot_{s}"]
        haunch = [[gx - bl * 0.16, gy - bh * 0.3], [gx + bl * 0.1, gy - bh * 0.38], [gx + bl * 0.15, gy + bh * 0.2],
                  [kx + lw * 0.65, ky + 2], [kx - lw * 0.75, ky + 3], [gx - bl * 0.17, gy + bh * 0.25]]
        part(r, J, f"leg_upper_{s}").poly(haunch, fill, smooth=smooth)
        if cover and near:
            r.poly(clip_above(grow(haunch, 1.06), belly), fill, smooth=smooth, stroke="none")
        r.draw("front").draw()
        gask = [(kx, ky - 3), lerp((kx, ky), (tx, ty), 0.5), (tx, ty + 1)]
        part(r, J, f"leg_lower_{s}").poly(ribbon(gask, [lw * 1.15, lw * 0.95, lw * 0.8]), fill, smooth=smooth)
        if cover:
            r.poly(ribbon([(kx, ky - 7), gask[1]], [lw * 0.95, lw * 0.78]), fill, smooth=smooth, stroke="none")
        r.draw("front").draw()
        part(r, J, f"foot_{s}").poly(paw((tx, ty - 1), lw * 0.78, tx + lw * 0.4, lw * 0.88, lw * 0.25),
                                     sock_side, smooth=smooth)
        if cover:
            r.poly(ribbon([(tx, ty - 1), (tx + lw * 0.2, ty * 0.5)], [lw * 0.6, lw * 0.58]), sock_side, smooth=smooth,
                   stroke="none")
        hx2 = X + sx * bh * 0.74
        def hind(k, top):
            """Leg + paw outline from y top down to the ground, k x the width."""
            half = [[lw * 0.47, top], [lw * 0.44, -leg * 0.2], [lw * 0.58, -lw * 0.4], [lw * 0.5, 0]]
            return [[hx2 - w * k, y] for w, y in half] + [[hx2 + w * k, y] for w, y in half[::-1]]
        r.draw("front").poly(hind(1.0, -leg * 0.42), "$fur.shade", smooth=smooth)
        r.poly(hind(0.88, -leg * 0.19)[1:-1], sock, smooth=smooth).draw()


def eyes(r, J, P, eye_fn, closed_w):
    ex, ey = J["eye_r"]
    part(r, J, "eye_r")
    eye_fn(r, ex, ey)
    r.draw("front")
    efy = F(J, P, 0, -0.1)[1]
    for dx in (-0.22, 0.22):
        eye_fn(r, F(J, P, dx, 0)[0], efy)
    rr = P["head"] * 0.09
    r.draw("closed").line([[ex - rr, ey], [ex, ey + rr * 0.6], [ex + rr, ey]], "$eye", closed_w)
    r.draw("closed@front")
    for dx in (-0.22, 0.22):
        e = F(J, P, dx, 0)[0]
        r.line([[e - rr, efy], [e, efy + rr * 0.6], [e + rr, efy]], "$eye", closed_w)
    r.draw()


def draw_simple(r, J, P):
    hips, chest, bib = side_body(J, P)
    fchest, fbib = front_body(J, P)
    part(r, J, "hips").poly(hips, "$fur")
    r.draw("front").draw()
    part(r, J, "chest").poly(chest, "$fur").poly(bib, "$belly", stroke="none")
    r.draw("front").poly(fchest, "$fur").poly(fbib, "$belly", stroke="none").draw()
    part(r, J, "head").poly(side_head(J, P), "$fur").poly(side_cheek(J, P), "$belly", stroke="none")
    nx, ny = nose_at(J, P)
    r.poly([[nx - 4, ny - 3], [nx + 2, ny - 2], [nx + 1, ny + 3], [nx - 4, ny + 2]], "$nose", stroke="none")
    r.draw("front").poly(front_head(J, P), "$fur").poly(front_cheek(J, P), "$belly", stroke="none")
    fx, fy = F(J, P, 0, 0.3)
    r.poly([[fx - 4, fy - 3], [fx + 4, fy - 3], [fx, fy + 3]], "$nose", stroke="none").draw()

    def dot(r_, x, y):
        hd = P["head"]
        r_.ellipse(x, y, hd * 0.075, hd * 0.095, "$eye", stroke="none")
    eyes(r, J, P, dot, 2.6)
    for s in ("l", "r"):
        outer, inner, tip = side_ears(J, P, s)
        part(r, J, f"ear_{s}").poly(outer, "$fur.shade" if s == "l" else "$fur")
        if s == "r":
            r.poly(tip, "$sock", stroke="none")
            r.poly(inner, "$belly", stroke="none")
        fo, fi, ft = front_ears(J, P, s)
        r.draw("front").poly(fo, "$fur").poly(ft, "$sock", stroke="none").poly(fi, "$belly", stroke="none").draw()
    a, b, c = tail_lines(J, P)
    part(r, J, "tail_1").poly(a, "$fur")
    fa, fb = front_tail(J, P)
    r.draw("front").poly(fa, "$fur").draw()
    part(r, J, "tail_2").poly(b, "$fur").poly(c, "$belly", stroke="none")
    r.draw("front").poly(fb, "$belly").draw()
    legs(r, J, P, smooth=False)


def draw_professional(r, J, P):
    hips, chest, bib = side_body(J, P)
    fchest, fbib = front_body(J, P)
    bl, bh, leg = P["bl"], P["bh"], P["leg"]
    part(r, J, "hips").poly(hips, "$fur", smooth=True)
    r.poly([[-bl * 0.48, -(leg + bh * 0.3)], [-bl * 0.1, -(leg + bh * 0.28)], [bl * 0.05, -(leg + bh * 0.22)],
            [bl * 0.05, -leg * 1.03], [-bl * 0.3, -leg * 1.05]], "$fur.shade", smooth=True, stroke="none")
    r.draw("front").draw()
    part(r, J, "chest").poly(chest, "$fur", smooth=True).poly(bib, "$belly", smooth=True)
    r.draw("front").poly(fchest, "$fur", smooth=True).poly(fbib, "$belly", smooth=True).draw()
    part(r, J, "head").poly(side_head(J, P), "$fur", smooth=True).poly(side_cheek(J, P), "$belly", smooth=True)
    hx, hy = J["_hx"]
    hd = P["head"]
    r.ellipse(hx + hd * 0.2, hy - hd * 0.19, hd * 0.13, hd * 0.055, "$fur.light", rotate=-12, stroke="none")
    nx, ny = nose_at(J, P)
    r.ellipse(nx - 1, ny, 3.4, 2.8, "$nose", stroke="none")
    r.draw("front").poly(front_head(J, P), "$fur", smooth=True).poly(front_cheek(J, P), "$belly", smooth=True)
    gx, gy = F(J, P, -0.14, -0.13)
    r.ellipse(gx, gy, hd * 0.14, hd * 0.045, "$fur.light", rotate=-12, stroke="none")
    fx, fy = F(J, P, 0, 0.3)
    r.ellipse(fx, fy, 3.6, 2.8, "$nose", stroke="none").draw()

    def oval(r_, x, y):
        r_.ellipse(x, y, hd * 0.075, hd * 0.1, "$eye", stroke="none").circle(x + 1.0, y - 1.6, max(hd * 0.032, 1.3),
                                                                            "#ffffff", stroke="none")
    eyes(r, J, P, oval, 2)
    for s in ("l", "r"):
        outer, inner, tip = side_ears(J, P, s)
        part(r, J, f"ear_{s}").poly(outer, "$fur.shade" if s == "l" else "$fur")
        r.poly(tip, "$sock", stroke="none")
        if s == "r":
            r.poly(inner, "$belly", smooth=True)
        fo, fi, ft = front_ears(J, P, s)
        r.draw("front").poly(fo, "$fur").poly(ft, "$sock", stroke="none").poly(fi, "$belly", smooth=True).draw()
    a, b, c = tail_lines(J, P, along_back=True)
    part(r, J, "tail_1").poly(a, "$fur", smooth=True)
    fa, fb = front_tail(J, P)
    r.draw("front").poly(fa, "$fur", smooth=True).draw()
    part(r, J, "tail_2").poly(b, "$fur", smooth=True)
    r.poly(c, "$belly", smooth=True)
    r.draw("front").poly(fb, "$belly", smooth=True).draw()
    legs(r, J, P, smooth=True)


# items table: red-orange fur, cream-white muzzle / chest / tail tip, dark brown socks on the paws, dark ear
# backs, amber eyes (rounded / simple dots and professional ovals are dark: the style's eye kind wins)
COLOURS = {
    "rounded": {"fur": "#ff9a2e", "belly": "#fff3dc", "sock": "#4a2a12", "nose": "#2b2118", "eye": "#2b2118",
                "line": "#6b3a10"},
    "simple": {"fur": "#ff8a2e", "belly": "#fff3dc", "sock": "#4a2a12", "nose": "#2b2118", "eye": "#2b2118",
               "line": "#994f00"},
    "professional": {"fur": "#d9843a", "belly": "#f8efdc", "sock": "#5d4037", "nose": "#262b33", "eye": "#262b33",
                     "line": "#573417"},
}
DRAW = {"rounded": None, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    if style == "rounded":
        sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
        import _rounded
        return _rounded.build("fox")
    P = PROPS[style]
    J = joints(P)
    r = Rig("Fox", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.data["gait"] = "trot"
    r.data["merge_outline"] = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
    r.data["description"] = (f"{style.replace('_', '-').capitalize()} red fox, side view facing right; front view; "
                             "big bushy tail with a cream tip; trots.")
    return front_view(r)


_build_body = build


def build(style: str) -> Rig:
    sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23c", "fox"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"fox-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
