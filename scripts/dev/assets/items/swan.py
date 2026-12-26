#!/usr/bin/env python3
"""The swan (1F9A2) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bird.py / items/bat.py. Only the skeleton (part ids, parents, z), joint names and metadata
are shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional
real-ratio contours).

    python scripts/dev/assets/items/swan.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/swan.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan waddling (short black legs, webbed feet): a white mute swan standing, side view facing right.
Long boat body with an upturned tail point, the folded wing over the back (feather tips raised at the rear), the
long S neck: the neck part is the lower neck, the head part = the upper neck + head (the bird head-share band is for
songbirds; a swan's head alone is under a tenth of its height), orange bill with a black knob / face base, dark eye.
Wings "open" (upstroke) / "down" (downstroke) = the long spread wing from the shoulder, feathered trailing edge.
Colour variant black = a black swan with a red bill.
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

from outis_anim import Rig, chord_split, crescent, even, ribbon  # noqa: E402

META = dict(id="swan", name="swan", emoji="1F9A2", group="animals_nature", subgroup="animal-bird",
            tags=["swan", "bird", "animal", "water bird", "lake", "elegant"], kind="creature", template="bird",
            plan="waddling", drawn="side", main="body", tier=1, size_cm={"h": 125, "w": 130})

SKELETON = {
    "hips": (None, 0), "neck": ("hips", 4), "head": ("neck", 6), "eye_r": ("head", 9), "jaw": ("head", 8),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
PROPS = {
    "rounded": {"leg": 15, "bw": 50, "bh": 27, "nu": 27, "n0": 24, "n1": 17, "hr": 16, "bill": 13, "far": 7,
                "hip": -0.3},
    "simple": {"leg": 17, "bw": 54, "bh": 25, "nu": 32, "n0": 20, "n1": 13, "hr": 13, "bill": 14, "far": 7,
               "hip": -0.3},
    "professional": {"leg": 19, "bw": 62, "bh": 24, "nu": 39, "n0": 17, "n1": 9.5, "hr": 10, "bill": 15, "far": 6,
                     "hip": -0.5},
}
NONE = {"stroke": "none"}
NECK = [(0.0, 0.0), (0.3, -0.55), (0.3, -1.05), (0.08, -1.5), (0.0, -1.88), (0.12, -2.2), (0.38, -2.32)]
HEAD_AT = 3


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, nu = P["leg"], P["bw"], P["bh"], P["nu"]
    cy = -(leg + bh)
    base = (bw * 0.62, cy - bh * 0.3)
    line = [(base[0] + x * nu, base[1] + y * nu) for x, y in NECK]
    hc = line[-1]
    hr = P["hr"]
    J = {"hips": (0, cy), "_c": (0, cy), "_neck": line, "_hc": hc,
         "neck": (base[0] + 2, base[1] - bh * 0.25), "head": line[HEAD_AT],
         "eye_r": (hc[0] + hr * 0.2, hc[1] - hr * 0.18), "jaw": (hc[0] + hr * 0.72, hc[1] + hr * 0.12),
         "tail_1": (-bw * 0.86, cy - bh * 0.25)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (bw * 0.42 + dx, cy - bh * 0.55)
        J[f"wing_tip_{s}"] = (-bw * 0.55 + dx, cy - bh * 0.6)
        lx = bw * 0.06 + dx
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


def neck_lines(J, P, smooth=True):
    """(lower neck centre line, upper neck centre line, width at the head joint): the neck part runs from the
    breast to a little past the head joint; the head part's upper neck reaches a little back below it."""
    line = J["_neck"]
    lo = line[:HEAD_AT + 2]
    hi = line[HEAD_AT - 1:]
    if smooth:
        lo, hi = _curve(lo), _curve(hi)
    return lo, hi


def width_at(P, t):
    """Neck width at t (0 = base, 1 = head)."""
    return P["n0"] + (P["n1"] - P["n0"]) * min(1.0, t)


def neck_ribbon(line, w0, w1, smooth, step=3):
    pts = ribbon(line, w0, w1)
    return even(pts, step) if smooth else pts


def bill_pts(P, J, k=1.0):
    """The bill: from the face forward and down to a blunt tip (the nail)."""
    hx, hy = J["_hc"]
    hr, b = P["hr"], P["bill"] * k
    x0 = hx + hr * 0.55
    return [[x0, hy - hr * 0.38], [x0 + b * 0.5, hy - hr * 0.08], [x0 + b * 0.95, hy + hr * 0.3],
            [x0 + b, hy + hr * 0.5], [x0 + b * 0.8, hy + hr * 0.6], [x0 + b * 0.35, hy + hr * 0.42],
            [x0 - 1, hy + hr * 0.42]]


def mask_pts(P, J):
    """The black face base between the eye and the bill, with the knob on top of the bill root."""
    hx, hy = J["_hc"]
    hr = P["hr"]
    return [[hx + hr * 0.38, hy - hr * 0.3], [hx + hr * 0.62, hy - hr * 0.58], [hx + hr * 0.86, hy - hr * 0.5],
            [hx + hr * 0.92, hy - hr * 0.25], [hx + hr * 0.8, hy + hr * 0.4], [hx + hr * 0.45, hy + hr * 0.28]]


def spread_wing(P, J, s, kind, notch="arc"):
    """A spread wing from the shoulder: kind "open" = raised above the back (upstroke), "down" = swept below the
    body (downstroke). Long blade, round leading edge, 3 big feather lobes / notches on the trailing edge."""
    bw, bh = P["bw"], P["bh"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = math.radians({"open": -142 if far else -126, "down": 112 if far else 124}[kind])
    ln, wd = bw * 1.5, bh * 1.35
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


def spread(r, J, P, notch, smooth, near="$wing"):
    """The open / down drawings of both wings (empty tips: the spread blade holds them)."""
    for s, fill in (("l", "$wing.shade"), ("r", near)):
        for kind in ("open", "down"):
            pts = spread_wing(P, J, s, kind, notch)
            _sel(r, f"wing_{s}").draw(kind).poly(even(pts, 3) if smooth else pts, fill, smooth=smooth)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def folded_wing(P, J, s="r"):
    """The near folded wing over the back: round shoulder, the line of the back raised a little, the feather
    tips lifting over the tail; lower edge sweeping forward to the shoulder. (x share of bw, y share of bh)."""
    bw, bh = P["bw"], P["bh"]
    cy = J["_c"][1]
    dx = 0 if s == "r" else -P["far"]
    pts = [(0.58, -0.45), (0.42, -0.92), (0.05, -1.12), (-0.5, -1.14), (-0.92, -1.3), (-1.12, -1.5),
           (-1.02, -1.02), (-0.82, -0.55), (-0.45, -0.1), (0.0, 0.18), (0.4, 0.12), (0.6, -0.12)]
    return [[x * bw + dx, cy + y * bh] for x, y in pts]


def far_wing(P, J):
    """The far wing: a sliver of its raised tips behind the near wing's (shade tone)."""
    bw, bh = P["bw"], P["bh"]
    cy = J["_c"][1]
    dx = -P["far"]
    pts = [(0.2, -0.85), (-0.4, -1.08), (-0.86, -1.36), (-1.02, -1.52), (-0.92, -1.1), (-0.6, -0.7), (0.0, -0.5)]
    return [[x * bw + dx, cy + y * bh] for x, y in pts]


def tail_pts(P, J):
    """The tail: an upturned point at the rear (mostly under the wing tips)."""
    tx, ty = J["tail_1"]
    bw, bh = P["bw"], P["bh"]
    return [[tx + bw * 0.16, ty - bh * 0.3], [tx - bw * 0.1, ty - bh * 0.62], [tx - bw * 0.24, ty - bh * 0.8],
            [tx - bw * 0.2, ty - bh * 0.34], [tx - bw * 0.06, ty + bh * 0.2], [tx + bw * 0.18, ty + bh * 0.45]]


def legs(r, J, P, kind):
    """Short dark legs: thigh hidden in the belly feathers, shank, a webbed foot (3 toes forward)."""
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"leg_upper_{s}"]
        top = -P["leg"] - P["bh"] * 0.25
        if kind == "rounded":
            part(r, J, f"leg_upper_{s}").ellipse(x + 1, -P["leg"] - 2, 9, 8, bd)
        elif kind == "simple":
            part(r, J, f"leg_upper_{s}").poly(quad(x, top, x + 1, -P["leg"] - 1, 14, 10), bd)
        else:
            part(r, J, f"leg_upper_{s}").poly(even(quad(x, top, x + 1, -P["leg"] - 1, 12, 8), 2), bd, smooth=True)
        x, y = J[f"leg_lower_{s}"]
        if kind == "rounded":
            part(r, J, f"leg_lower_{s}").capsule([x, y - 4], [x + 1, -4], 4, 3.5, lg)
        elif kind == "simple":
            part(r, J, f"leg_lower_{s}").poly(quad(x, y - 4, x + 1, -3, 6.5, 5.5), lg)
        else:
            part(r, J, f"leg_lower_{s}").poly(quad(x, y - 4, x + 1, -2, 4.5, 3.5), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        if kind == "rounded":
            r.poly(even([[x - 5, -1], [x - 3, -6.5], [x + 6, -6.5], [x + 15, -3], [x + 15, 0], [x - 3, 0]], 2.5),
                   lg, smooth=True)
        elif kind == "simple":
            r.poly([[x - 5, 0], [x - 3, -5.5], [x + 4, -6], [x + 15, -1.5], [x + 15, 0]], lg)
        else:
            r.poly(even([[x - 4, -0.4], [x - 2, -4], [x + 3, -4.5], [x + 15, -1.6], [x + 15.5, 0], [x - 3, 0]],
                        1.5), lg, smooth=True)


def draw_rounded(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx - bw * 0.08, cy, bw * 0.92, bh, "$body")
    r.ellipse(cx + bw * 0.5, cy + bh * 0.08, bw * 0.48, bh * 0.9, "$body")
    lo, hi = neck_lines(J, P)
    part(r, J, "neck").poly(neck_ribbon(lo, P["n0"], P["n1"] * 0.8, True), "$body", smooth=True)
    part(r, J, "head").poly(neck_ribbon(hi, P["n1"] * 0.75, P["n1"], True), "$body", smooth=True)
    r.circle(hx, hy, hr, "$body")
    r.poly(even(mask_pts(P, J), 2), "$mask", smooth=True, stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.16, hr * 0.2, "$eye", stroke="none")
    r.circle(ex + hr * 0.06, ey - hr * 0.08, max(2.2, hr * 0.07), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.2, ey], [ex, ey + hr * 0.12], [ex + hr * 0.2, ey]], "$eye", 2.8)
    r.draw()
    part(r, J, "jaw").poly(even(bill_pts(P, J), 2.5), "$bill", smooth=True)
    part(r, J, "tail_1").poly(even(tail_pts(P, J), 2.5), "$body.shade", smooth=True)
    part(r, J, "wing_l").poly(even(far_wing(P, J), 3), "$wing.shade", smooth=True)
    part(r, J, "wing_tip_l")
    part(r, J, "wing_r").poly(even(folded_wing(P, J), 3), "$wing", smooth=True)
    part(r, J, "wing_tip_r")
    legs(r, J, P, "rounded")
    spread(r, J, P, "arc", True)


SIMPLE_BODY = [(1.0, 0.0), (0.86, -0.62), (0.5, -0.92), (-0.3, -0.98), (-0.82, -0.9), (-1.0, -0.55),
               (-0.92, 0.1), (-0.6, 0.72), (0.05, 0.98), (0.62, 0.86), (0.92, 0.48)]
SIMPLE_HEAD = [(1.0, -0.1), (0.62, -0.82), (-0.1, -1.0), (-0.78, -0.62), (-0.96, 0.12), (-0.5, 0.86),
               (0.42, 0.82), (0.9, 0.4)]


def draw_simple(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _at(SIMPLE_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(body, "$body")
    _, dark = chord_split(body, [cx - bw * 0.7, cy + bh * 1.0], [cx + bw * 1.05, cy + bh * 0.1], least=5)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    lo, hi = neck_lines(J, P, smooth=False)
    part(r, J, "neck").poly(neck_ribbon(lo, P["n0"], P["n1"] * 0.8, False), "$body")
    part(r, J, "head").poly(neck_ribbon(hi, P["n1"] * 0.75, P["n1"], False), "$body")
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    r.poly(head, "$body")
    r.poly(mask_pts(P, J), "$mask", stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.15, hr * 0.18, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.1], [ex + hr * 0.18, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    part(r, J, "jaw").poly(bill_pts(P, J), "$bill")
    part(r, J, "tail_1").poly(tail_pts(P, J), "$body.shade")
    part(r, J, "wing_l").poly(far_wing(P, J), "$wing.shade")
    part(r, J, "wing_tip_l")
    part(r, J, "wing_r").poly(folded_wing(P, J), "$wing", stroke="none")
    part(r, J, "wing_tip_r")
    legs(r, J, P, "simple")
    spread(r, J, P, "cut", False)


def draw_professional(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = [(1.0, 0.05), (0.9, -0.5), (0.6, -0.85), (0.0, -0.98), (-0.6, -0.95), (-0.92, -0.75), (-1.02, -0.3),
            (-0.82, 0.3), (-0.4, 0.82), (0.2, 0.98), (0.7, 0.82), (0.95, 0.45)]
    part(r, J, "hips").poly(even(_at(body, cx, cy, bw, bh), 3), "$body", smooth=True)
    r.poly(crescent(cx + bw * 0.05, cy + bh * 0.05, bw * 0.9, bh * 0.85, 30, 150, bh * 0.28), "$body.shade",
           smooth=True, stroke="none")
    lo, hi = neck_lines(J, P)
    part(r, J, "neck").poly(neck_ribbon(lo, P["n0"], P["n1"] * 0.8, True, 2.5), "$body", smooth=True)
    part(r, J, "head").poly(neck_ribbon(hi, P["n1"] * 0.75, P["n1"], True, 2.5), "$body", smooth=True)
    head = [(1.0, -0.1), (0.6, -0.8), (-0.1, -1.0), (-0.75, -0.65), (-0.95, 0.1), (-0.55, 0.75), (0.3, 0.85),
            (0.85, 0.5)]
    r.poly(even(_at(head, hx, hy, hr * 1.05, hr), 2), "$body", smooth=True)
    r.ellipse(hx - hr * 0.25, hy - hr * 0.6, hr * 0.42, hr * 0.15, "$body.light", rotate=-20, stroke="none")
    r.poly(even(mask_pts(P, J), 1.5), "$mask", smooth=True, stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.17, hr * 0.2, "$eye", stroke="none")
    r.circle(ex + hr * 0.05, ey - hr * 0.06, hr * 0.1, "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 1.6)
    r.draw()
    part(r, J, "jaw").poly(even(bill_pts(P, J), 2), "$bill", smooth=True)
    part(r, J, "tail_1").poly(even(tail_pts(P, J), 2.5), "$body", smooth=True)
    part(r, J, "wing_l").poly(even(far_wing(P, J), 3), "$wing.shade", smooth=True)
    part(r, J, "wing_tip_l")
    wing = folded_wing(P, J)
    part(r, J, "wing_r").poly(even(wing, 3), "$wing", smooth=True)
    edge = [(-1.0, -1.32), (-0.94, -1.0), (-0.78, -0.58), (-0.45, -0.18), (0.0, 0.08), (0.36, 0.04)]
    inner = [(x + 0.04, y - 0.3) for x, y in reversed(edge[1:-1])]
    r.poly(even([[x * bw, cy + y * bh] for x, y in edge + inner], 2), "$wing.shade", smooth=True, stroke="none")
    part(r, J, "wing_tip_r")
    legs(r, J, P, "professional")
    spread(r, J, P, "arc", True)


COLOURS = {
    "rounded": {"body": "#fbfbf8", "wing": "#eef1f4", "bill": "#ff7a2e", "mask": "#2b2118", "leg": "#6a707a",
                "eye": "#2b2118", "line": "#323a44"},
    "simple": {"body": "#f8f8f5", "wing": "#e4e9ee", "bill": "#ff9a2e", "mask": "#2b2118", "leg": "#6a707a",
               "eye": "#2b2118", "line": "#58616b"},
    "professional": {"body": "#f6f7f8", "wing": "#e9ecef", "bill": "#d9843a", "mask": "#262b33", "leg": "#6a707a",
                     "eye": "#262b33", "line": "#4a525c"},
}
BLACK = {
    "rounded": {"body": "#3a3a40", "wing": "#2e2e34", "bill": "#e8443a", "mask": "#e8443a", "line": "#141317"},
    "simple": {"body": "#3a3a40", "wing": "#2e2e34", "bill": "#e8443a", "mask": "#e8443a", "line": "#1c1b20"},
    "professional": {"body": "#36383e", "wing": "#2b2d32", "bill": "#c94a3f", "mask": "#c94a3f", "line": "#141519"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Swan", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "black", colours=BLACK[style])
    r.data["merge_outline"] = ["neck", "leg_upper_r", "leg_upper_l", "wing_l"] + (
        ["wing_r"] if style == "simple" else [])
    r.data["description"] = (f"{style.capitalize()} white mute swan, side view facing right: long S neck, orange "
                             "bill with a black knob, folded wing over the back; waddles, flaps and flies on long "
                             "spread wings; colour black = a black swan.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "swan"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"swan-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
