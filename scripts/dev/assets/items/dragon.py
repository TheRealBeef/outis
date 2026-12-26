#!/usr/bin/env python3
"""The dragon (1F409) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS per style + joints(P) + each style's own
draw_<style>(r, J, P) + build(style).

    python scripts/dev/assets/items/dragon.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/dragon.py --style simple --save  # check, and save when the self-check is clear

A four-legged green dragon standing side-on facing right: a raised neck, a horned head with a long snout and a
finned ear, a pale belly / throat, golden spikes down the back, a long tail curling up to a golden spade, and bat
wings half-raised over the back (pale membranes, green arm bones). Quadruped template, paw plan: the lizard /
crocodile bone structure (same joints and parents, tail_1-4) plus wings (wing_r / wing_l / wing_tip_*, std names:
the bird flap / fly clips bind to them; the wings get "open" (upstroke) and "down" (downstroke) drawings).
Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, chord_split, even  # noqa: E402

META = dict(id="dragon", name="dragon", emoji="1F409", group="animals_nature", subgroup="animal-reptile",
            tags=["dragon", "animal", "reptile", "fantasy", "myth", "wings", "flying", "fairy tale"], kind="creature",
            template="quadruped", size_cm={"h": 250, "w": 400, "d": 360}, plan="paw", drawn="side", main="scales",
            tier=1)

SKELETON = {
    "wing_l": ("chest", -25),
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6),
    "eye_r": ("head", 9), "ear_l": ("head", 5), "ear_r": ("head", 7), "tail_1": ("hips", 1),
    "wing_r": ("chest", 12),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"wing_l": -30, "wing_r": -30,
           "arm_upper_l": -3, "arm_upper_r": -3, "arm_lower_l": -2, "arm_lower_r": -2, "hand_l": -1, "hand_r": -1,
           "ear_l": 7, "ear_r": 7, "tail_1": -10, "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12,
           "leg_lower_r": -12, "foot_l": -12, "foot_r": -12}
PROPS = {
    "rounded": {"bl": 74, "bh": 36, "leg": 36, "head": 46, "rise": 30, "reach": 20, "tail": 70, "tw": 15, "lw": 14,
                "wl": 68, "far": 8, "cw": 50, "fw": 1.0},
    "simple": {"bl": 82, "bh": 34, "leg": 38, "head": 40, "rise": 34, "reach": 24, "tail": 76, "tw": 15, "lw": 12.5,
               "wl": 72, "far": 7, "cw": 50, "fw": 0.9},
    "professional": {"bl": 96, "bh": 34, "leg": 42, "head": 30, "rise": 44, "reach": 30, "tail": 96, "tw": 14,
                     "lw": 10.5, "wl": 84, "far": 8, "cw": 48, "fw": 0.85},
}
FRONT_DROP = 0.12


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    bl, bh, leg, hd, far, tl = P["bl"], P["bh"], P["leg"], P["head"], P["far"], P["tail"]
    T = -(leg + bh)
    hx, hy = bl * 0.36 + P["reach"], T - P["rise"]
    t1 = (-bl * 0.44, T + bh * 0.36)
    J = {"hips": (-bl * 0.22, T + bh * 0.5), "chest": (bl * 0.18, T + bh * 0.5), "neck": (bl * 0.34, T + bh * 0.3),
         "head": (hx - hd * 0.35, hy + hd * 0.3), "eye_r": (hx + hd * 0.14, hy - hd * 0.16),
         "ear_r": (hx - hd * 0.2, hy - hd * 0.36), "ear_l": (hx - hd * 0.06, hy - hd * 0.4),
         "tail_1": t1, "_h": (hx, hy), "_T": (0, T)}
    J["_tail"] = [t1, (t1[0] - tl * 0.3, t1[1] + tl * 0.16), (t1[0] - tl * 0.6, t1[1] + tl * 0.2),
                  (t1[0] - tl * 0.84, t1[1] + tl * 0.06), (t1[0] - tl * 0.96, t1[1] - tl * 0.16)]
    for s, dx, dy in (("l", -far, -4), ("r", 0, 0)):
        J[f"wing_{s}"] = (bl * 0.06 + dx, T + bh * 0.14 + dy)
    for s, dx in (("l", -far), ("r", 0)):
        ax = bl * 0.3 + dx
        J[f"arm_upper_{s}"] = (ax, T + bh * 0.4)
        J[f"arm_lower_{s}"] = (ax - 1, -leg * 0.6)
        J[f"hand_{s}"] = (ax, -leg * 0.2)
    for s, dx in (("l", far * 1.3), ("r", 0)):
        gx = -bl * 0.3 + dx
        J[f"leg_upper_{s}"] = (gx, T + bh * 0.45)
        J[f"leg_lower_{s}"] = (gx + bl * 0.06, -leg * 0.62)
        J[f"foot_{s}"] = (gx - bl * 0.05, -leg * 0.24)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    j = J[pid]
    return r.part(pid, [round(j[0], 2), round(j[1], 2)], parent=parent, std=pid, z=z)


def front_view(r):
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_Z[p["id"]]} if p["id"] in FRONT_Z else {})}
    return r.view("front", pose)


WINGS = {
    "rest": ((-0.16, -0.74), [(-0.66, -0.7), (-0.9, -0.42), (-0.8, -0.1)], (-0.46, 0.06)),
    "open": ((0.02, -0.98), [(-0.46, -1.06), (-0.84, -0.8), (-0.92, -0.38)], (-0.46, 0.04)),
    "down": ((-0.02, 0.72), [(-0.5, 0.9), (-0.84, 0.62), (-0.82, 0.24)], (-0.46, 0.08)),
    "front": ((-0.5, -0.64), [(-0.98, -0.5), (-1.08, -0.16), (-0.8, 0.12)], (-0.2, 0.2)),
}


def _wing_local(kind, depth, n, claw):
    """The membrane outline in wing units (shoulder at 0, 0), plus the bone lines (arm, fingers)."""
    w, tips, root = WINGS[kind]
    cx = sum(t[0] for t in tips) / 3
    cy = sum(t[1] for t in tips) / 3
    lx, ly = w
    L = math.hypot(lx, ly) or 1.0
    nx, ny = -ly / L, lx / L
    if nx * (cx - lx / 2) + ny * (cy - ly / 2) > 0:
        nx, ny = -nx, -ny
    pts = [[0.1 * (1 if kind != "down" else 0.6), 0.04], [lx * 0.5 + nx * 0.05, ly * 0.5 + ny * 0.05], [lx, ly]]
    if claw:
        pts.append([lx + lx / L * 0.06 + nx * 0.01, ly + ly / L * 0.06 + ny * 0.01])
        pts.append([lx - lx / L * 0.02 - nx * 0.05, ly - ly / L * 0.02 - ny * 0.05])
    seq = tips + [root]
    pts.append(list(seq[0]))
    for a, b in zip(seq, seq[1:]):
        for i in range(1, n + 1):
            t = i / (n + 1)
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            dx, dy = lx - x, ly - y
            d = math.hypot(dx, dy) or 1.0
            k = depth * math.sin(math.pi * t)
            pts.append([x + dx / d * k, y + dy / d * k])
        pts.append(list(b))
    pts.append([-0.08, 0.12])
    return pts, (nx, ny), (lx, ly), tips


def _place(pts, S, wl, sx):
    return [[S[0] + x * wl * sx, S[1] + y * wl] for x, y in pts]


def wing_pts(S, wl, kind, sx=1.0, depth=0.12, n=3, claw=True):
    """The membrane: shoulder, leading edge to the wrist (a claw on it), finger tips with scalloped edges between
    them, back to the root on the body. sx = -1 mirrors it (the front view's other side)."""
    pts, _n, _w, _t = _wing_local(kind, depth, n, claw)
    return _place(pts, S, wl, sx)


def bones(S, wl, kind, sx=1.0, w0=5.0, w1=2.0, fingers=3):
    """Arm bone (shoulder -> wrist, set inside the leading edge) and finger bones (wrist -> towards the tips) as
    thin tapered quads, kept inside the membrane."""
    _p, (nx, ny), (lx, ly), tips = _wing_local(kind, 0.12, 1, False)
    ins0, ins1 = (w0 * 0.5 + 2.5) / wl, (w0 * 0.35 + 2.5) / wl
    a = (0.04 - nx * ins0, 0.02 - ny * ins0)
    b = (lx - nx * ins1 - lx * 0.02, ly - ny * ins1 - ly * 0.02)
    out = [seg(a, b, w0 / wl, w0 * 0.7 / wl, ext=0)]
    pick = tips if fingers == 3 else [tips[0], tips[1]] if fingers == 2 else [tips[1]]
    gx = sum(q[0] for q in tips) / 3
    gy = sum(q[1] for q in tips) / 3
    for t in pick:
        t = (t[0] + (gx - t[0]) * 0.22, t[1] + (gy - t[1]) * 0.22)
        st = (b[0] + (t[0] - b[0]) * 0.12, b[1] + (t[1] - b[1]) * 0.12)
        e = (b[0] + (t[0] - b[0]) * 0.66, b[1] + (t[1] - b[1]) * 0.66)
        out.append(seg(st, e, w1 / wl, w1 * 0.45 / wl, ext=0))
    return [_place(q, S, wl, sx) for q in out]


def wrist(S, wl, kind, sx=1.0):
    w = WINGS[kind][0]
    return (S[0] + w[0] * wl * sx, S[1] + w[1] * wl)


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


def ring(cx, cy, rx, ry, n=14, rot=0.0, a0=0.0):
    """An ellipse as a polygon (n points; rot degrees; a0 = start angle offset)."""
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n + a0
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append([cx + x * c - y * s, cy + x * s + y * c])
    return out


def body_ellipses(P):
    """(cx, cy, rx, ry) of the hind and fore body masses (shared by every style's body and spike row)."""
    bl, bh, leg = P["bl"], P["bh"], P["leg"]
    T = -(leg + bh)
    return (-bl * 0.18, T + bh * 0.5, bl * 0.34, bh * 0.52), (bl * 0.2, T + bh * 0.52, bl * 0.3, bh * 0.5)


def body_top(P, x):
    """Top of the body (the union of both masses) at x."""
    best = None
    for cx, cy, rx, ry in body_ellipses(P):
        u = (x - cx) / rx
        if abs(u) < 1:
            y = cy - ry * math.sqrt(1 - u * u)
            best = y if best is None else min(best, y)
    return best if best is not None else -(P["leg"] + P["bh"] * 0.5)


def spike_pts(P, x0, x1, n, h, round_tips=False):
    """One row of back spikes from x0 to x1: n teeth of height h on the body top; the base sinks into the body."""
    sink = P["bh"] * 0.3
    pts = []
    for i in range(n):
        a = x0 + (x1 - x0) * i / n
        b = x0 + (x1 - x0) * (i + 1) / n
        hi = h * (0.7 + 0.3 * math.sin(math.pi * (i + 0.5) / n))
        pts.append([a, body_top(P, a) + 2])
        m = a + (b - a) * 0.62
        if round_tips:
            pts.append([m - (b - a) * 0.16, body_top(P, m) - hi * 0.9])
            pts.append([m + (b - a) * 0.1, body_top(P, m) - hi * 0.92])
        else:
            pts.append([m, body_top(P, m) - hi])
    pts.append([x1, body_top(P, x1) + 2])
    pts += [[x1 - 3, body_top(P, x1) + sink], [x0 + 3, body_top(P, x0) + sink]]
    return pts


def head_pts(P, J):
    """Side head: domed skull, brow ridge, long snout to a rounded nose, jaw back to the throat."""
    hd = P["head"]
    hx, hy = J["_h"]

    def H(dx, dy):
        return [hx + hd * dx, hy + hd * dy]
    skull = [H(-0.5, 0.06), H(-0.44, -0.3), H(-0.18, -0.48), H(0.12, -0.46), H(0.32, -0.32), H(0.66, -0.22),
             H(0.98, -0.14), H(1.1, 0.0), H(1.04, 0.16), H(0.66, 0.26), H(0.26, 0.4), H(-0.18, 0.46), H(-0.46, 0.32)]
    jaw = [H(0.92, 0.17), H(0.66, 0.22), H(0.28, 0.34), H(-0.02, 0.36), H(0.3, 0.27), H(0.66, 0.17)]
    nostril = H(0.94, -0.04)
    mouth = [H(1.02, 0.12), H(0.7, 0.16), H(0.42, 0.15)]
    return skull, jaw, nostril, mouth


def horn_pts(P, J, s):
    """A horn swept back from the crown (the ear part): thick base, curving to a point."""
    hd = P["head"]
    bx, by = J[f"ear_{s}"]
    return [[bx - hd * 0.12, by + hd * 0.12], [bx + hd * 0.13, by + hd * 0.05], [bx - hd * 0.12, by - hd * 0.16],
            [bx - hd * 0.36, by - hd * 0.3], [bx - hd * 0.6, by - hd * 0.34], [bx - hd * 0.38, by - hd * 0.16],
            [bx - hd * 0.22, by - hd * 0.0]]


def neck_pts(P, J):
    """A thick neck from the shoulders up to the back of the head; the pale throat strip along its front edge."""
    bl, bh, leg, hd = P["bl"], P["bh"], P["leg"], P["head"]
    T = -(leg + bh)
    hx, hy = J["_h"]
    A, B = (bl * 0.16, T + bh * 0.12), (hx - hd * 0.46, hy - hd * 0.04)
    C, D = (hx - hd * 0.02, hy + hd * 0.4), (bl * 0.48, T + bh * 0.66)
    midb = ((A[0] + B[0]) / 2 - hd * 0.08, (A[1] + B[1]) / 2 - hd * 0.06)
    midf = ((C[0] + D[0]) / 2 + hd * 0.12, (C[1] + D[1]) / 2 + hd * 0.02)
    neck = [list(A), list(midb), list(B), [hx - hd * 0.2, hy + hd * 0.1], list(C), list(midf), list(D),
            [bl * 0.26, T + bh * 0.5]]
    k = hd * 0.13
    throat = [[C[0] - k * 1.0, C[1] - k * 0.5], [midf[0] - k * 0.7, midf[1] - k * 0.2],
              [D[0] - k * 1.0, D[1] - k * 1.6], [D[0] - k * 2.4, D[1] - k * 1.8],
              [midf[0] - k * 2.0, midf[1] - k * 0.5], [C[0] - k * 2.0, C[1] - k * 0.8]]
    return neck, throat


def spade_pts(J, P, k=1.0):
    """The spade at the tail tip (an arrowhead pointing along the tail's last stretch)."""
    c = J["_tail"]
    a, tip = c[-2], c[-1]
    dx, dy = tip[0] - a[0], tip[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    nx, ny = -uy, ux
    s = P["tw"] * 0.95 * k

    def at(p, q):
        return [tip[0] + ux * p * s + nx * q * s, tip[1] + uy * p * s + ny * q * s]
    return [at(-0.7, 0.12), at(-0.3, 0.56), at(0.5, 0.4), at(1.4, 0.0), at(0.5, -0.4), at(-0.3, -0.56),
            at(-0.7, -0.12)]


def front_parts(P, J):
    """Front view: a short wide chest barrel under the head, the neck column, a pale shield down the middle."""
    bh, leg, hd = P["bh"], P["leg"], P["head"]
    W = P["cw"] * P["fw"]
    T = -(leg + bh)
    hy = J["_h"][1] + hd * FRONT_DROP
    bk = -leg * 0.98
    chest = [[-W * 0.36, T], [W * 0.36, T], [W * 0.5, T + bh * 0.4], [W * 0.44, -leg * 0.96], [W * 0.2, bk],
             [0, bk - bh * 0.12], [-W * 0.2, bk], [-W * 0.44, -leg * 0.96], [-W * 0.5, T + bh * 0.4]]
    shield = [[-W * 0.2, T + bh * 0.16], [W * 0.2, T + bh * 0.16], [W * 0.17, bk - bh * 0.42], [0, bk - bh * 0.3],
              [-W * 0.17, bk - bh * 0.42]]
    neck = [[-W * 0.34, T + bh * 0.3], [-hd * 0.32, hy], [hd * 0.32, hy], [W * 0.34, T + bh * 0.3]]
    throat = [[-hd * 0.13, hy + hd * 0.5], [hd * 0.13, hy + hd * 0.5], [W * 0.16, T + bh * 0.24],
              [-W * 0.16, T + bh * 0.24]]
    return chest, shield, neck, throat, hy


def front_head_pts(P, J):
    """Front face: a wide skull, the snout coming at the viewer below the eyes."""
    hd = P["head"]
    hy = J["_h"][1] + hd * FRONT_DROP

    def F(dx, dy):
        return [hd * dx, hy + dy * hd]
    skull = [F(-0.3, -0.48), F(0.3, -0.48), F(0.5, -0.22), F(0.52, 0.08), F(0.36, 0.3), F(0.28, 0.52),
             F(-0.28, 0.52), F(-0.36, 0.3), F(-0.52, 0.08), F(-0.5, -0.22)]
    snout = [F(-0.22, 0.14), F(0.22, 0.14), F(0.28, 0.3), F(0.2, 0.44), F(-0.2, 0.44), F(-0.28, 0.3)]
    return skull, snout, hy


def front_horn(P, hy, s):
    hd = P["head"]
    k = 1 if s == "l" else -1
    return [[k * hd * 0.12, hy - hd * 0.36], [k * hd * 0.36, hy - hd * 0.4], [k * hd * 0.52, hy - hd * 0.6],
            [k * hd * 0.76, hy - hd * 0.78], [k * hd * 0.44, hy - hd * 0.7], [k * hd * 0.18, hy - hd * 0.54]]


def front_wing_S(P, J, s):
    T = J["_T"][1]
    k = -1 if s == "r" else 1
    return (k * P["cw"] * P["fw"] * 0.3, T + P["bh"] * 0.2), -k


def thigh_pts(P, J, s):
    bl, bh, leg, lw = P["bl"], P["bh"], P["leg"], P["lw"]
    hp, kn = J[f"leg_upper_{s}"], J[f"leg_lower_{s}"]
    return [[hp[0] - bl * 0.16, hp[1] - bh * 0.16], [hp[0] + bl * 0.08, hp[1] - bh * 0.28],
            [kn[0] + lw * 0.7, kn[1] - 2], [kn[0] + lw * 0.3, kn[1] + lw * 0.55], [kn[0] - lw * 0.8, kn[1] + 1],
            [hp[0] - bl * 0.16, -leg - bh * 0.1]]


def paw(x, w, h, front=True):
    """A flat-bottomed clawed foot standing on y 0 at x (toes forward = right)."""
    if not front:
        return [[x - w / 2, 0], [x - w / 2, -h * 0.75], [x - w * 0.3, -h], [x + w * 0.3, -h], [x + w / 2, -h * 0.75],
                [x + w / 2, 0]]
    return [[x - w * 0.42, 0], [x - w * 0.42, -h * 0.9], [x - w * 0.1, -h * 1.15], [x + w * 0.35, -h * 0.85],
            [x + w * 0.8, -h * 0.3], [x + w * 0.86, 0]]


def _draw(r, J, P, L):
    bl, bh, leg, hd, lw, wl = P["bl"], P["bh"], P["leg"], P["head"], P["lw"], P["wl"]
    hx, hy = J["_h"]
    sm = L["smooth"]
    n = L["facets"]
    flat = {"stroke": "none"}
    (hcx, hcy, hrx, hry), (ccx, ccy, crx, cry) = body_ellipses(P)
    fchest, fshield, fneck, fthroat, fy = front_parts(P, J)
    bw = dict(w0=lw * 0.5, w1=lw * L["finger_w"], fingers=L["fingers"])

    def wing(s, fill, arm):
        S = J[f"wing_{s}"]
        part(r, J, f"wing_{s}").poly(wing_pts(S, wl, "rest", n=L["scallop_n"]), fill, smooth=sm)
        for b in bones(S, wl, "rest", **bw):
            r.poly(b, arm, **flat)
        for kind in ("open", "down"):
            r.draw(kind).poly(wing_pts(S, wl, kind, n=L["scallop_n"]), fill, smooth=sm)
            for b in bones(S, wl, kind, **bw):
                r.poly(b, arm, **flat)
        Sf, k = front_wing_S(P, J, s)
        r.draw("front").poly(wing_pts(Sf, wl * 1.05, "front", sx=k, n=L["scallop_n"]), "$wing", smooth=sm)
        for b in bones(Sf, wl * 1.05, "front", sx=k, **bw):
            r.poly(b, "$scales", **flat)
        r.draw()
    wing("l", "$wing.shade", "$scales.shade")

    hips = ring(hcx, hcy, hrx, hry, n, a0=L["a0"])
    part(r, J, "hips").poly(hips, "$scales", smooth=sm)
    r.poly(spike_pts(P, -bl * 0.46, bl * 0.28, L["spikes"], hd * 0.3), "$scales", smooth=False)
    if L.get("under"):
        r.poly(ring(hcx + 2, hcy + hry * 0.6, hrx * 0.7, hry * 0.22, 16), "$scales.shade", smooth=True, **flat)
    if L.get("chord"):
        L["chord"](r, hips, (hcx - hrx, hcy + hry * 0.3), (hcx + hrx, hcy - 2))
    r.draw("front").draw()

    chest = ring(ccx, ccy, crx, cry, n, a0=L["a0"])
    part(r, J, "chest").poly(chest, "$scales", smooth=sm)
    r.poly(ring(ccx + crx * 0.12, ccy + cry * 0.4, crx * 0.6, cry * 0.3, n), "$belly", smooth=sm, **flat)
    if L.get("chord"):
        L["chord"](r, chest, (ccx - crx, ccy + cry * 0.62), (ccx + crx, ccy + 2))
    r.draw("front").poly(fchest, "$scales", smooth=sm).poly(fshield, "$belly", smooth=sm, **flat)
    if L.get("chord"):
        L["chord"](r, fchest, (-P["cw"], -leg * 0.7), (P["cw"], -leg - bh * 0.3))
    r.draw()

    neck, throat = neck_pts(P, J)
    part(r, J, "neck").poly(neck, "$scales", smooth=sm)
    r.poly(throat, "$belly", smooth=sm, **flat)
    r.draw("front").poly(fneck, "$scales", smooth=sm)
    r.poly(fthroat, "$belly", smooth=sm, **flat).draw()

    skull, jaw, nostril, mouth = head_pts(P, J)
    fskull, fsnout, fhy = front_head_pts(P, J)
    part(r, J, "head").poly(skull, "$scales", smooth=L["head_smooth"])
    r.poly(jaw, "$belly", smooth=L["head_smooth"], **flat)
    if L.get("chord"):
        L["chord"](r, skull, (hx - hd * 0.6, hy + hd * 0.18), (hx + hd * 1.2, hy + hd * 0.02))
    r.ellipse(nostril[0], nostril[1], hd * 0.09, hd * 0.07, "$nose", rotate=-20, **flat)
    if L.get("gloss"):
        r.ellipse(hx - hd * 0.08, hy - hd * 0.33, hd * 0.22, hd * 0.06, "$scales.light", rotate=-6, **flat)
    r.line(mouth, "$line", L["mouth"])
    r.draw("front").poly(fskull, "$scales", smooth=L["head_smooth"])
    r.poly(fsnout, "$belly", smooth=L["head_smooth"], **flat)
    for k in (-1, 1):
        r.ellipse(k * hd * 0.1, fhy + hd * 0.24, hd * 0.06, hd * 0.045, "$nose", **flat)
    if L.get("gloss"):
        r.ellipse(-hd * 0.18, fhy - hd * 0.34, hd * 0.15, hd * 0.05, "$scales.light", rotate=-10, **flat)
    r.line([[-hd * 0.16, fhy + hd * 0.36], [0, fhy + hd * 0.4], [hd * 0.16, fhy + hd * 0.36]], "$line", L["mouth"])
    r.draw()

    ex, ey = J["eye_r"]
    fey = fhy - hd * 0.08
    part(r, J, "eye_r")
    L["eye"](r, ex, ey, hd)
    r.draw("front")
    for e in (-hd * 0.24, hd * 0.24):
        L["eye"](r, e, fey, hd)
    r.draw("closed")
    L["blink"](r, ex, ey, hd)
    r.draw("closed@front")
    for e in (-hd * 0.24, hd * 0.24):
        L["blink"](r, e, fey, hd)
    r.draw()

    for s, fill in (("l", "$horn.shade"), ("r", "$horn")):
        part(r, J, f"ear_{s}").poly(horn_pts(P, J, s), fill, smooth=L["horn_smooth"])
        r.draw("front").poly(front_horn(P, fhy, s), "$horn", smooth=L["horn_smooth"]).draw()

    c = J["_tail"]
    tw = P["tw"]
    part(r, J, "tail_1")
    if L["tail_ribbon"]:
        cen = even([c[0]] + [list(q) for q in c[1:]], 4, False)
        r.poly(ribbon_pts([(c[0][0] + 12, c[0][1] - 3)] + [tuple(q) for q in cen], tw * 2.0, tw * 0.3), "$scales",
               smooth=True)
    else:
        ws = [tw * 1.9, tw * 1.3, tw * 0.9, tw * 0.6, tw * 0.35]
        for i in range(4):
            a = c[i] if i else (c[0][0] + 12, c[0][1] - 3)
            r.poly(seg(a, c[i + 1], ws[i], ws[i + 1], ext=3), "$scales")
    r.poly(spade_pts(J, P), "$scales", smooth=L["horn_smooth"])
    r.draw("front").draw()

    W = P["cw"] * P["fw"]
    for s in ("l", "r"):
        fill = "$scales.shade" if s == "l" else "$scales"
        sx = 1 if s == "l" else -1
        fx = sx * W * 0.32
        fx3 = sx * W * 0.35
        sh, el, wr = J[f"arm_upper_{s}"], J[f"arm_lower_{s}"], J[f"hand_{s}"]
        part(r, J, f"arm_upper_{s}")
        r.poly(seg(sh, el, lw * 1.7, lw * 1.1, ext=6, cap=L["cap"]), fill, smooth=sm)
        r.draw("front").poly(seg((fx, sh[1]), (fx, el[1]), lw * 1.3, lw * 1.12, ext=2, cap=L["cap"]), "$scales",
                             smooth=sm).draw()
        part(r, J, f"arm_lower_{s}")
        r.poly(seg(el, (wr[0] + 1, -lw * 0.5), lw * 1.05, lw * 0.85, ext=3, cap=L["cap"]), fill, smooth=sm)
        r.draw("front").poly(seg((fx, el[1]), (fx3, -lw * 0.5), lw * 1.12, lw * 1.0, ext=3, cap=L["cap"]),
                             "$scales", smooth=sm).draw()
        part(r, J, f"hand_{s}")
        r.poly(paw(wr[0] + 1, lw * 1.4, lw * 0.75), fill, smooth=L["paw_smooth"])
        r.draw("front").poly(paw(fx3, lw * 1.4, lw * 0.8, front=False), "$scales", smooth=L["paw_smooth"]).draw()

        part(r, J, f"leg_upper_{s}").poly(thigh_pts(P, J, s), fill, smooth=sm)
        r.draw("front").draw()
        kn, hk = J[f"leg_lower_{s}"], J[f"foot_{s}"]
        part(r, J, f"leg_lower_{s}").poly(seg(kn, hk, lw * 1.2, lw * 0.85, ext=4, cap=L["cap"]), fill, smooth=sm)
        r.draw("front").draw()
        part(r, J, f"foot_{s}")
        r.poly(seg(hk, (hk[0] + 2, -lw * 0.5), lw * 0.85, lw * 0.8, ext=3) + [], fill, smooth=sm)
        r.poly(paw(hk[0] + 2, lw * 1.4, lw * 0.75), fill, smooth=L["paw_smooth"])
        hx2 = sx * W * 0.62
        r.draw("front").poly(seg((hx2, -leg * 0.32), (hx2, -lw * 0.4), lw * 0.85, lw * 0.8, ext=2), "$scales.shade",
                             smooth=sm)
        r.poly(paw(hx2, lw * 1.0, lw * 0.62, front=False), "$scales.shade", smooth=L["paw_smooth"]).draw()

    wing("r", "$wing", "$scales")


def ribbon_pts(centre, w0, w1):
    """A tapered tail outline along a centre line, the end closed round."""
    from outis_anim import ribbon
    return [list(p) for p in ribbon(centre, w0, w1, tip=w1 * 0.6)]


def _chord(r, pts, a, b):
    """Simple's straight-chord shade: the part of pts below the line a -> b, stroke none."""
    _lit, dark = chord_split(pts, a, b, least=4)
    if dark:
        r.poly(dark, "$scales.shade", stroke="none")


def _blink(width):
    def blink(r, x, y, hd):
        r.line([[x - hd * 0.1, y], [x, y + hd * 0.055], [x + hd * 0.1, y]], "$eye", width)
    return blink


def _eye_plain(r, x, y, hd):
    r.ellipse(x, y, hd * 0.08, hd * 0.095, "$eye", stroke="none")


def _eye_oval(r, x, y, hd):
    r.ellipse(x, y, hd * 0.07, hd * 0.085, "$eye", stroke="none").circle(x + hd * 0.024, y - hd * 0.032, hd * 0.05,
                                                                         "#ffffff", stroke="none")


def draw_simple(r, J, P):
    _draw(r, J, P, {"smooth": False, "head_smooth": False, "horn_smooth": False, "paw_smooth": False,
                    "facets": 12, "a0": math.pi / 12, "cap": 0, "scallop_n": 1, "spikes": 5, "fingers": 2, "finger_w": 0.46,
                    "eye": _eye_plain, "blink": _blink(2.6), "mouth": 3.0, "chord": _chord, "tail_ribbon": False})


def draw_professional(r, J, P):
    _draw(r, J, P, {"smooth": True, "head_smooth": True, "horn_smooth": True, "paw_smooth": True,
                    "facets": 28, "a0": 0.0, "cap": 0.3, "scallop_n": 3, "spikes": 8, "fingers": 3, "finger_w": 0.34,
                    "eye": _eye_oval, "blink": _blink(1.8), "mouth": 1.5, "gloss": True, "under": True,
                    "tail_ribbon": True})


def draw_rounded(r, J, P):
    import _rounded as RD
    bl, bh, hd, lw, wl = P["bl"], P["bh"], P["head"], P["lw"], P["wl"]
    hx, hy = J["_h"]
    T = J["_T"][1]
    flat = {"stroke": "none"}
    (hcx, hcy, hrx, hry), (ccx, ccy, crx, cry) = body_ellipses(P)
    W = P["cw"] * P["fw"]
    fhy = hy + hd * FRONT_DROP

    def wing(s, fill, arm):
        S = J[f"wing_{s}"]
        part(r, J, f"wing_{s}").poly(even(wing_pts(S, wl, "rest", depth=0.22, n=3, claw=False), 3), fill, smooth=True)
        r.poly(bones(S, wl, "rest", w0=lw * 0.55, fingers=0)[0], arm, smooth=True, **flat)
        for kind in ("open", "down"):
            r.draw(kind).poly(even(wing_pts(S, wl, kind, depth=0.22, n=3, claw=False), 3), fill, smooth=True)
            r.poly(bones(S, wl, kind, w0=lw * 0.55, fingers=0)[0], arm, smooth=True, **flat)
        Sf, k = front_wing_S(P, J, s)
        r.draw("front").poly(even(wing_pts(Sf, wl * 1.05, "front", sx=k, depth=0.22, n=3, claw=False), 3), "$wing",
                             smooth=True)
        r.poly(bones(Sf, wl * 1.05, "front", sx=k, w0=lw * 0.55, fingers=0)[0], "$scales", smooth=True, **flat)
        r.draw()
    wing("l", "$wing.shade", "$scales.shade")

    part(r, J, "hips").ellipse(hcx, hcy, hrx, hry * 1.02, "$scales")
    r.poly(even(spike_pts(P, -bl * 0.44, bl * 0.26, 4, hd * 0.26, round_tips=True), 3), "$scales", smooth=True)
    r.draw("front").draw()
    part(r, J, "chest").ellipse(ccx, ccy, crx, cry, "$scales")
    r.ellipse(ccx + crx * 0.1, ccy + cry * 0.42, crx * 0.6, cry * 0.32, "$belly", **flat)
    r.draw("front").ellipse(0, T + bh * 0.62, W * 0.5, bh * 0.62 + 4, "$scales")
    r.ellipse(0, T + bh * 0.72, W * 0.26, bh * 0.4, "$belly", **flat).draw()

    A = (bl * 0.28, T + bh * 0.3)
    hj = J["head"]
    part(r, J, "neck").capsule(list(A), [hj[0] + hd * 0.08, hj[1] - hd * 0.1], hd * 0.3, hd * 0.24, "$scales")
    r.capsule([A[0] + hd * 0.1, A[1] + hd * 0.08], [hj[0] + hd * 0.2, hj[1] - hd * 0.02], hd * 0.1, hd * 0.08,
              "$belly", **flat)
    r.draw("front").capsule([0, T + bh * 0.2], [0, fhy + hd * 0.2], hd * 0.3, hd * 0.27, "$scales")
    r.capsule([0, T + bh * 0.3], [0, fhy + hd * 0.5], hd * 0.12, hd * 0.11, "$belly", **flat).draw()

    hr = hd * 0.5
    part(r, J, "head").circle(hx, hy, hr, "$scales")
    r.ellipse(hx + hr * 1.0, hy + hr * 0.2, hr * 0.8, hr * 0.54, "$scales")
    r.ellipse(hx + hr * 0.95, hy + hr * 0.5, hr * 0.6, hr * 0.17, "$belly", **flat)
    r.ellipse(hx + hr * 1.46, hy + hr * 0.02, hr * 0.14, hr * 0.11, "$nose", **flat)
    r.line([[hx + hr * 1.6, hy + hr * 0.36], [hx + hr * 1.2, hy + hr * 0.44], [hx + hr * 0.82, hy + hr * 0.38]],
           "$line", 2.8)
    r.draw("front").circle(0, fhy, hr * 1.04, "$scales")
    r.ellipse(0, fhy + hr * 0.5, hr * 0.66, hr * 0.44, "$scales")
    for k in (-1, 1):
        r.ellipse(k * hr * 0.24, fhy + hr * 0.44, hr * 0.12, hr * 0.09, "$nose", **flat)
    r.line([[-hr * 0.3, fhy + hr * 0.72], [0, fhy + hr * 0.78], [hr * 0.3, fhy + hr * 0.72]], "$line", 2.8).draw()

    ex, ey = J["eye_r"]
    erx, ery = hr * 0.18, hr * 0.23
    part(r, J, "eye_r")
    RD.eye(r, ex + hr * 0.06, ey, erx, ery)
    r.draw("front")
    for e in (-hr * 0.42, hr * 0.42):
        RD.eye(r, e, fhy - hr * 0.12, erx, ery)
    r.draw("closed")
    RD.closed_eye(r, ex + hr * 0.06, ey, erx)
    r.draw("closed@front")
    for e in (-hr * 0.42, hr * 0.42):
        RD.closed_eye(r, e, fhy - hr * 0.12, erx)
    r.draw()

    for s, fill in (("l", "$horn.shade"), ("r", "$horn")):
        part(r, J, f"ear_{s}").poly(even(horn_pts(P, J, s), 2.5), fill, smooth=True)
        r.draw("front").poly(even(front_horn(P, fhy, s), 2.5), "$horn", smooth=True).draw()

    tw = P["tw"]
    c = J["_tail"]
    rads = [tw * 0.95, tw * 0.7, tw * 0.5, tw * 0.36, tw * 0.26]
    part(r, J, "tail_1")
    for i in range(3):
        a = c[i] if i else (c[0][0] + 8, c[0][1] - 2)
        r.capsule(list(a), list(c[i + 1]), rads[i], rads[i + 1], "$scales")
    r.capsule(list(c[3]), list(c[4]), rads[3], rads[4], "$scales")
    r.poly(even(spade_pts(J, P, 1.0), 2.5), "$scales", smooth=True)
    r.draw("front").draw()

    for s in ("l", "r"):
        far = s == "l"
        fill = "$scales.shade" if far else "$scales"
        sx = 1 if far else -1
        fx = sx * W * 0.3
        sh, el, wr = J[f"arm_upper_{s}"], J[f"arm_lower_{s}"], J[f"hand_{s}"]
        part(r, J, f"arm_upper_{s}").capsule(list(sh), list(el), lw * 0.55, lw * 0.5, fill)
        r.draw("front").capsule([fx, T + bh * 0.5], [fx, el[1]], lw * 0.52, lw * 0.5, "$scales").draw()
        part(r, J, f"arm_lower_{s}").capsule(list(el), [wr[0], -lw * 0.3], lw * 0.5, lw * 0.45, fill)
        r.draw("front").capsule([fx, el[1]], [fx, -lw * 0.3], lw * 0.5, lw * 0.45, "$scales").draw()
        part(r, J, f"hand_{s}").ellipse(wr[0] + lw * 0.3, -lw * 0.36, lw * 0.72, lw * 0.38, fill)
        r.draw("front").ellipse(fx, -lw * 0.36, lw * 0.62, lw * 0.38, "$scales").draw()
        hp, kn, hk = J[f"leg_upper_{s}"], J[f"leg_lower_{s}"], J[f"foot_{s}"]
        part(r, J, f"leg_upper_{s}").ellipse(hp[0] + 2, hp[1] + bh * 0.25, lw * 1.1, bh * 0.45, fill, rotate=-12)
        r.draw("front").draw()
        part(r, J, f"leg_lower_{s}").capsule(list(kn), [hk[0], -lw * 0.3], lw * 0.52, lw * 0.45, fill)
        r.draw("front").draw()
        part(r, J, f"foot_{s}").ellipse(hk[0] + lw * 0.3, -lw * 0.36, lw * 0.72, lw * 0.38, fill)
        hx2 = sx * W * 0.62
        r.draw("front").ellipse(hx2, -lw * 0.34, lw * 0.5, lw * 0.34, "$scales.shade").draw()

    wing("r", "$wing", "$scales")


COLOURS = {
    "rounded": {"scales": "#5cc46a", "belly": "#fff3b0", "wing": "#ffe9a0", "horn": "#fff3dc",
                "nose": "#1f4a24", "eye": "#2b2118", "line": "#1f4a24"},
    "simple": {"scales": "#5cc46a", "belly": "#fff3b0", "wing": "#ffe9a0", "horn": "#fff3dc",
               "nose": "#2a5a30", "eye": "#2b2118", "line": "#2f6e38"},
    "professional": {"scales": "#4e9a58", "belly": "#f1e3b0", "wing": "#e9d58e", "horn": "#f8efdc",
                     "nose": "#1e3d22", "eye": "#262b33", "line": "#1f3e24"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
STYLES = ("rounded", "simple", "professional")
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
SIZE = {"rounded": {"size_cm": {"h": 250, "w": 380, "d": 342}},
        "professional": {"size_cm": {"h": 250, "w": 412, "d": 382}}}


def build_body(style: str) -> Rig:
    """One style of the dragon: the shared skeleton and metadata, that style's drawing."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Dragon", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **{**META, **SIZE.get(style, {})})
    DRAW[style](r, J, P)
    r.data["merge_outline"] = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
    r = front_view(r)
    r.data["description"] = (f"{style.capitalize()} green dragon with horns, back spikes, a spade-tipped tail and bat "
                             "wings, side view facing right; front view; walks, flaps and flies, blinks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "dragon"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or STYLES:
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"dragon-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
