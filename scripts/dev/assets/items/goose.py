#!/usr/bin/env python3
"""The goose (1FABF) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/swan.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared;
every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/goose.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/goose.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan waddling: a grey-brown greylag (farmyard) goose standing, side view facing right. Plump body
tilted breast-up, white vent under the tail, the folded wing along the back with its tips over the short tail, a
thick upright neck (the neck part is the lower neck, the head part = the upper neck + head), a deep orange
bill, orange legs on webbed feet, dark eye. Wings "open" (upstroke) / "down" (downstroke) = the spread wing from the
shoulder, feathered trailing edge. Colour variant white = the white domestic goose.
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

from outis_anim import Rig, chord_split, clip, convex, crescent, even, ribbon  # noqa: E402

META = dict(id="goose", name="goose", emoji="1FABF", group="animals_nature", subgroup="animal-bird",
            tags=["goose", "bird", "animal", "farm", "water bird", "greylag"], kind="creature", template="bird",
            plan="waddling", drawn="side", main="body", tier=2, size_cm={"h": 75, "w": 80})

SKELETON = {
    "hips": (None, 0), "neck": ("hips", 4), "head": ("neck", 6), "eye_r": ("head", 9), "jaw": ("head", 8),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
PROPS = {
    "rounded": {"leg": 20, "bw": 46, "bh": 27, "tilt": -10, "nu": 21, "n0": 25, "n1": 19, "hr": 16, "bill": 14,
                "far": 7, "hip": -0.35},
    "simple": {"leg": 22, "bw": 48, "bh": 25, "tilt": -10, "nu": 24, "n0": 22, "n1": 15, "hr": 14, "bill": 15,
               "far": 7, "hip": -0.35},
    "professional": {"leg": 25, "bw": 52, "bh": 24, "tilt": -12, "nu": 27, "n0": 22, "n1": 13, "hr": 11,
                     "bill": 15, "far": 6, "hip": -0.5},
}
NONE = {"stroke": "none"}
NECK = [(0.0, 0.0), (0.14, -0.5), (0.14, -1.0), (0.1, -1.42), (0.14, -1.78), (0.36, -1.96)]
HEAD_AT = 3


def _rot(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, nu = P["leg"], P["bw"], P["bh"], P["nu"]
    cy = -(leg + bh)

    def B(x, y, dx=0.0):
        px, py = _rot(x * bw, y * bh, P["tilt"])
        return (px + dx, cy + py)

    base = B(0.66, -0.35)
    line = [(base[0] + x * nu, base[1] + y * nu) for x, y in NECK]
    hc = line[-1]
    hr = P["hr"]
    J = {"hips": (0, cy), "_c": (0, cy), "_B": B, "_neck": line, "_hc": hc,
         "neck": (base[0] + 2, base[1] - bh * 0.2), "head": line[HEAD_AT],
         "eye_r": (hc[0] + hr * 0.18, hc[1] - hr * 0.2), "jaw": (hc[0] + hr * 0.72, hc[1] + hr * 0.1),
         "tail_1": B(-0.88, -0.1)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = B(0.4, -0.5, dx)
        J[f"wing_tip_{s}"] = B(-0.6, -0.55, dx)
        lx = -bw * 0.02 + dx
        J[f"leg_upper_{s}"] = (lx, cy + bh * P["hip"])
        J[f"leg_lower_{s}"] = (lx + 1, -leg + 3)
        J[f"foot_{s}"] = (lx + 2, -3)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    j = J[pid]
    return r.part(pid, [round(j[0], 2), round(j[1], 2)], parent=parent, std=pid, z=z)


def _sel(r, pid):
    """Select an existing part again (later shapes / draw() go to it)."""
    r._cur = next(p for p in r.data["parts"] if p["id"] == pid)
    r._into = None
    return r


def quad(x0, y0, x1, y1, w0, w1):
    """A tapered limb quad from to."""
    dx, dy = x1 - x0, y1 - y0
    n = math.hypot(dx, dy) or 1
    nx, ny = -dy / n, dx / n
    return [[x0 + nx * w0 / 2, y0 + ny * w0 / 2], [x1 + nx * w1 / 2, y1 + ny * w1 / 2],
            [x1 - nx * w1 / 2, y1 - ny * w1 / 2], [x0 - nx * w0 / 2, y0 - ny * w0 / 2]]


def _at(pts, cx, cy, sx, sy):
    return [[cx + x * sx, cy + y * sy] for x, y in pts]


def _body(J, pts, dx=0.0):
    """Body-relative points (share of bw / bh) -> rig points on the tilted body."""
    return [list(J["_B"](x, y, dx)) for x, y in pts]


def _ell(n=36, k=1.0, ox=0.0, oy=0.0):
    """An ellipse outline in body shares (k = size, ox / oy = centre)."""
    return [(ox + k * math.cos(2 * math.pi * i / n), oy + k * math.sin(2 * math.pi * i / n)) for i in range(n)]


def _curve(pts, n=6):
    """A smooth centre line through the points (Catmull-Rom, n steps per span)."""
    p = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        for k in range(n):
            t = k / n
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                    + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in (0, 1)))
    out.append(tuple(pts[-1]))
    return out


def neck_lines(J, smooth=True):
    """(lower neck centre line, upper neck centre line): the neck part runs from the breast to a little past the
    head joint; the head part's upper neck reaches a little back below it."""
    line = J["_neck"]
    lo, hi = line[:HEAD_AT + 2], line[HEAD_AT - 1:]
    return (_curve(lo), _curve(hi)) if smooth else (lo, hi)


def neck_ribbon(line, w0, w1, smooth, step=3):
    pts = ribbon(line, w0, w1)
    return even(pts, step) if smooth else pts


def bill_pts(P, J):
    """The bill: deep at the base, tapering straight forward to a blunt tip (the nail)."""
    hx, hy = J["_hc"]
    hr, b = P["hr"], P["bill"]
    x0 = hx + hr * 0.6
    return [[x0 - 1, hy - hr * 0.42], [x0 + b * 0.45, hy - hr * 0.22], [x0 + b * 0.92, hy + hr * 0.02],
            [x0 + b, hy + hr * 0.2], [x0 + b * 0.85, hy + hr * 0.36], [x0 + b * 0.35, hy + hr * 0.42],
            [x0 - 1, hy + hr * 0.4]]


def spread_wing(P, J, s, kind, notch="arc"):
    """A spread wing from the shoulder: kind "open" = raised above the back (upstroke), "down" = swept below the
    body (downstroke). Long blade, round leading edge, 3 big feather lobes / notches on the trailing edge."""
    bw, bh = P["bw"], P["bh"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = math.radians({"open": -142 if far else -126, "down": 112 if far else 124}[kind])
    ln, wd = bw * 1.45, bh * 1.3
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if nx > 0:
        nx, ny = -nx, -ny
    lead = [(-0.06, -0.25), (0.25, -0.32), (0.62, -0.24), (0.9, -0.1), (1.0, 0.04)]
    if notch == "cut":
        trail = [(0.9, 0.36), (0.8, 0.2), (0.66, 0.5), (0.54, 0.3), (0.38, 0.58), (0.24, 0.38), (0.06, 0.5)]
    else:
        trail = []
        for a0, a1, depth in ((0.98, 0.7, 0.34), (0.7, 0.42, 0.3), (0.42, 0.12, 0.26)):
            for i in range(1, 7):
                t = i / 6
                a = a0 + (a1 - a0) * t
                trail.append((a, 0.2 + 0.26 * (0.98 - a) / 0.86 + depth * math.sin(math.pi * t)))
    return [[sx + ux * a * ln + nx * b * wd, sy + uy * a * ln + ny * b * wd] for a, b in lead + trail]


def spread(r, J, P, notch, smooth):
    """The open / down drawings of both wings (empty tips: the spread blade holds them)."""
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        for kind in ("open", "down"):
            pts = spread_wing(P, J, s, kind, notch)
            _sel(r, f"wing_{s}").draw(kind).poly(even(pts, 3) if smooth else pts, fill, smooth=smooth)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


FOLDED = [(0.6, -0.38), (0.42, -0.86), (0.0, -1.0), (-0.5, -0.95), (-0.95, -0.86), (-1.14, -0.76),
          (-1.02, -0.54), (-0.78, -0.3), (-0.4, -0.04), (0.0, 0.14), (0.4, 0.1), (0.6, -0.12)]
FAR = [(0.1, -0.9), (-0.5, -1.0), (-0.98, -0.94), (-1.2, -0.84), (-1.04, -0.62), (-0.6, -0.62), (0.1, -0.62)]
TAIL = [(0.12, -0.25), (-0.12, -0.42), (-0.3, -0.42), (-0.32, -0.1), (-0.12, 0.25), (0.14, 0.4)]
VENT = (-0.8, 0.62, 0.42, 0.4)


def tail_pts(J, P):
    tx, ty = J["tail_1"]
    bw, bh = P["bw"], P["bh"]
    out = []
    for x, y in TAIL:
        px, py = _rot(x * bw, y * bh, P["tilt"])
        out.append([tx + px, ty + py])
    return out


def vent_patch(J, P, hull):
    cx, cy, rx, ry = VENT
    pts = _body(J, [(cx + rx * math.cos(2 * math.pi * i / 28), cy + ry * math.sin(2 * math.pi * i / 28))
                    for i in range(28)])
    return clip(pts, convex(hull))


def _shrink(pts, J, k):
    cx, cy = J["_c"]
    return [[cx + (x - cx) * k, cy + (y - cy) * k] for x, y in pts]


def legs(r, J, P, kind):
    """Orange legs: thigh hidden in the belly feathers, shank, a webbed foot."""
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"leg_upper_{s}"]
        top = -P["leg"] - P["bh"] * 0.25
        if kind == "rounded":
            part(r, J, f"leg_upper_{s}").ellipse(x + 1, -P["leg"] - 3, 10, 9, bd)
        elif kind == "simple":
            part(r, J, f"leg_upper_{s}").poly(quad(x, top, x + 1, -P["leg"] - 1, 15, 11), bd)
        else:
            part(r, J, f"leg_upper_{s}").poly(even(quad(x, top, x + 1, -P["leg"] - 1, 13, 9), 2), bd, smooth=True)
        x, y = J[f"leg_lower_{s}"]
        if kind == "rounded":
            part(r, J, f"leg_lower_{s}").capsule([x, y - 5], [x + 1, -4], 4.5, 4, lg)
        elif kind == "simple":
            part(r, J, f"leg_lower_{s}").poly(quad(x, y - 5, x + 1, -3, 7, 6), lg)
        else:
            part(r, J, f"leg_lower_{s}").poly(quad(x, y - 5, x + 1, -2, 5, 4), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        if kind == "rounded":
            r.poly(even([[x - 5, -1], [x - 3, -7], [x + 6, -7], [x + 16, -3], [x + 16, 0], [x - 3, 0]], 2.5),
                   lg, smooth=True)
        elif kind == "simple":
            r.poly([[x - 5, 0], [x - 3, -6], [x + 4, -6.5], [x + 16, -1.5], [x + 16, 0]], lg)
        else:
            r.poly(even([[x - 4, -0.4], [x - 2, -4.5], [x + 3, -5], [x + 16, -1.6], [x + 16.5, 0], [x - 3, 0]],
                        1.5), lg, smooth=True)


def draw_rounded(r, J, P):
    hr = P["hr"]
    hx, hy = J["_hc"]
    body = _body(J, _ell(40, 1.0, -0.06, 0.0))
    part(r, J, "hips").poly(even(body, 3), "$body", smooth=True)
    breast = _body(J, _ell(30, 1.0, 0.0, 0.0))
    breast = [[J["_B"](0.5, 0.0)[0] + (x - J["_c"][0]) * 0.5, J["_B"](0.5, 0.0)[1] + (y - J["_c"][1]) * 0.88]
              for x, y in breast]
    r.poly(even(breast, 3), "$body", smooth=True)
    v = vent_patch(J, P, _shrink(body, J, 0.9))
    if v:
        r.poly(even(v, 2.5), "$belly", smooth=True, stroke="none")
    lo, hi = neck_lines(J)
    part(r, J, "neck").poly(neck_ribbon(lo, P["n0"], P["n1"] * 0.85, True), "$body", smooth=True)
    part(r, J, "head").poly(neck_ribbon(hi, P["n1"] * 0.8, P["n1"], True), "$body", smooth=True)
    r.circle(hx, hy, hr, "$body")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.16, hr * 0.19, "$eye", stroke="none")
    r.circle(ex + hr * 0.06, ey - hr * 0.08, max(2.2, hr * 0.07), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.2, ey], [ex, ey + hr * 0.12], [ex + hr * 0.2, ey]], "$eye", 2.8)
    r.draw()
    part(r, J, "jaw").poly(even(bill_pts(P, J), 2.5), "$bill", smooth=True)
    part(r, J, "tail_1").poly(even(tail_pts(J, P), 2.5), "$wing.shade", smooth=True)
    part(r, J, "wing_l").poly(even(_body(J, FAR, -P["far"]), 3), "$wing.shade", smooth=True)
    part(r, J, "wing_tip_l")
    part(r, J, "wing_r").poly(even(_body(J, FOLDED), 3), "$wing", smooth=True)
    part(r, J, "wing_tip_r")
    legs(r, J, P, "rounded")
    spread(r, J, P, "arc", True)


SIMPLE_BODY = [(1.0, 0.0), (0.86, -0.62), (0.5, -0.94), (-0.3, -0.98), (-0.84, -0.84), (-1.04, -0.4),
               (-0.94, 0.2), (-0.6, 0.74), (0.05, 0.98), (0.62, 0.86), (0.92, 0.48)]
SIMPLE_HEAD = [(1.0, -0.1), (0.62, -0.82), (-0.1, -1.0), (-0.78, -0.62), (-0.96, 0.12), (-0.5, 0.86),
               (0.42, 0.82), (0.9, 0.4)]
SIMPLE_VENT = [(-0.95, 0.1), (-0.62, 0.1), (-0.3, 0.6), (-0.6, 0.74), (-0.94, 0.2)]


def draw_simple(r, J, P):
    hr = P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _body(J, SIMPLE_BODY)
    part(r, J, "hips").poly(body, "$body")
    v = clip(_body(J, [(-1.1, 0.1), (-0.55, 0.1), (-0.25, 0.62), (-0.6, 0.9), (-1.1, 0.9)]),
             _shrink(body, J, 0.93))
    if v:
        r.poly(v, "$belly", stroke="none")
    _, dark = chord_split(body, J["_B"](-0.2, 1.1), J["_B"](1.1, 0.15), least=5)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    lo, hi = neck_lines(J, smooth=False)
    part(r, J, "neck").poly(neck_ribbon(lo, P["n0"], P["n1"] * 0.85, False), "$body")
    part(r, J, "head").poly(neck_ribbon(hi, P["n1"] * 0.8, P["n1"], False), "$body")
    r.poly(_at(SIMPLE_HEAD, hx, hy, hr, hr), "$body")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.15, hr * 0.18, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.1], [ex + hr * 0.18, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    part(r, J, "jaw").poly(bill_pts(P, J), "$bill")
    part(r, J, "tail_1").poly(tail_pts(J, P), "$wing.shade")
    part(r, J, "wing_l").poly(_body(J, FAR, -P["far"]), "$wing.shade")
    part(r, J, "wing_tip_l")
    part(r, J, "wing_r").poly(_body(J, FOLDED), "$wing", stroke="none")
    part(r, J, "wing_tip_r")
    legs(r, J, P, "simple")
    spread(r, J, P, "cut", False)


PRO_BODY = [(1.0, 0.05), (0.9, -0.5), (0.6, -0.86), (0.0, -0.98), (-0.6, -0.94), (-0.94, -0.7), (-1.06, -0.25),
            (-0.88, 0.32), (-0.42, 0.84), (0.2, 0.98), (0.7, 0.82), (0.95, 0.45)]
PRO_HEAD = [(1.0, -0.1), (0.6, -0.8), (-0.1, -1.0), (-0.75, -0.65), (-0.95, 0.1), (-0.55, 0.75), (0.3, 0.85),
            (0.85, 0.5)]
PRO_BARS = [[(0.25, -0.62), (0.0, -0.5), (-0.3, -0.42)], [(0.1, -0.86), (-0.25, -0.76), (-0.6, -0.68)],
            [(0.3, -0.25), (0.05, -0.12), (-0.2, -0.08)]]


def draw_professional(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _body(J, PRO_BODY)
    part(r, J, "hips").poly(even(body, 3), "$body", smooth=True)
    sh = crescent(cx + bw * 0.05, cy + bh * 0.05, bw * 0.86, bh * 0.82, 30, 150, bh * 0.28, rotate=P["tilt"])
    r.poly(sh, "$body.shade", smooth=True, stroke="none")
    v = vent_patch(J, P, _shrink(body, J, 0.94))
    if v:
        r.poly(even(v, 2), "$belly", smooth=True, stroke="none")
    lo, hi = neck_lines(J)
    part(r, J, "neck").poly(neck_ribbon(lo, P["n0"], P["n1"] * 0.85, True, 2.5), "$body", smooth=True)
    part(r, J, "head").poly(neck_ribbon(hi, P["n1"] * 0.8, P["n1"], True, 2.5), "$body", smooth=True)
    r.poly(even(_at(PRO_HEAD, hx, hy, hr * 1.05, hr), 2), "$body", smooth=True)
    r.ellipse(hx - hr * 0.25, hy - hr * 0.6, hr * 0.42, hr * 0.15, "$body.light", rotate=-20, stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.17, hr * 0.2, "$eye", stroke="none")
    r.circle(ex + hr * 0.05, ey - hr * 0.06, hr * 0.1, "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 1.6)
    r.draw()
    part(r, J, "jaw").poly(even(bill_pts(P, J), 2), "$bill", smooth=True)
    part(r, J, "tail_1").poly(even(tail_pts(J, P), 2.5), "$wing.shade", smooth=True)
    part(r, J, "wing_l").poly(even(_body(J, FAR, -P["far"]), 3), "$wing.shade", smooth=True)
    part(r, J, "wing_tip_l")
    wing = _body(J, FOLDED)
    part(r, J, "wing_r").poly(even(wing, 3), "$wing", smooth=True)
    edge = [(-1.06, -0.7), (-0.96, -0.56), (-0.76, -0.34), (-0.4, -0.08), (0.0, 0.08), (0.36, 0.04)]
    inner = [(x + 0.04, y - 0.22) for x, y in reversed(edge[1:-1])]
    r.poly(even(_body(J, edge + inner), 2), "$wing.shade", smooth=True, stroke="none")
    for bar in PRO_BARS:
        r.poly(even(ribbon(_curve(_body(J, bar), 4), 2.6, 1.2), 1.5), "$wing.light", smooth=True, stroke="none")
    part(r, J, "wing_tip_r")
    legs(r, J, P, "professional")
    spread(r, J, P, "arc", True)


COLOURS = {
    "rounded": {"body": "#a99d90", "wing": "#8b7f73", "belly": "#fff3dc", "bill": "#ff7a2e", "leg": "#ff9a5c",
                "eye": "#2b2118", "line": "#3a322b"},
    "simple": {"body": "#aaa197", "wing": "#8e857a", "belly": "#fff3dc", "bill": "#ff9a2e", "leg": "#ff9a5c",
               "eye": "#2b2118", "line": "#625a51"},
    "professional": {"body": "#a39b92", "wing": "#857b70", "belly": "#f8efdc", "bill": "#d9843a",
                     "leg": "#e09a6c", "eye": "#262b33", "line": "#4c453e"},
}
WHITE = {
    "rounded": {"body": "#fbfbf8", "wing": "#eef1f4", "belly": "#ffffff", "line": "#323a44"},
    "simple": {"body": "#f8f8f5", "wing": "#e4e9ee", "belly": "#ffffff", "line": "#58616b"},
    "professional": {"body": "#f6f7f8", "wing": "#e9ecef", "belly": "#ffffff", "line": "#4a525c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Goose", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "white", colours=WHITE[style])
    r.data["merge_outline"] = ["neck", "leg_upper_r", "leg_upper_l", "wing_l"] + (
        ["wing_r"] if style == "simple" else [])
    r.data["description"] = (f"{style.capitalize()} grey-brown greylag goose, side view facing right: plump body "
                             "with a white vent, thick upright neck, deep orange bill, orange legs on webbed feet, "
                             "folded wing along the back; waddles, flaps and flies on broad spread wings; colour "
                             "white = the white farmyard goose.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "goose"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"goose-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
