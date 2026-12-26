#!/usr/bin/env python3
"""The chicken (1F414) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bird.py / bat.py. Only the skeleton (part ids, parents, z), joint names and metadata are
shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional contours).

    python scripts/dev/assets/items/chicken.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/chicken.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan waddling (short stiff steps; chickens walk, they do not hop): a white hen standing on yellow
legs, side view facing right. Plump body with the rump rising into a raised tail fan, neck up to a small head, red
comb (own part, behind the crown) and wattle (own part, under the beak), short yellow beak = the jaw, folded wing on
the body side. Wings "open" (upstroke) / "down" (downstroke) = short rounded spread wings from the shoulder (a hen
flutters). States rest / peck (neck and head bent down forward). Colour variant brown = a russet hen.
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

from outis_anim import Rig, chord_split, crescent, even  # noqa: E402

META = dict(id="chicken", name="chicken", emoji="1F414", group="animals_nature", subgroup="animal-bird",
            tags=["chicken", "hen", "animal", "bird", "farm", "poultry"], kind="creature", template="bird",
            plan="waddling", drawn="side", main="body", tier=1, size_cm={"h": 45})

SKELETON = {
    "hips": (None, 0), "neck": ("hips", 4), "head": ("neck", 6), "comb": ("head", 5), "wattle": ("head", 5.5),
    "eye_r": ("head", 9), "jaw": ("head", 8),
    "tail_1": ("hips", -6), "tail_far": ("tail_1", -7),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
STD = {k for k in SKELETON if k not in ("comb", "wattle", "tail_far")}
PROPS = {
    "rounded": {"leg": 18, "bw": 40, "bh": 31, "hr": 25, "neck": 9, "tail": 34, "beak": 11, "far": 7, "hip": -0.3},
    "simple": {"leg": 20, "bw": 42, "bh": 30, "hr": 23, "neck": 12, "tail": 36, "beak": 12, "far": 7, "hip": -0.3},
    "professional": {"leg": 27, "bw": 50, "bh": 33, "hr": 18, "neck": 22, "tail": 44, "beak": 10, "far": 6,
                     "hip": -0.4},
}
NONE = {"stroke": "none"}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, hr = P["leg"], P["bw"], P["bh"], P["hr"]
    cy = -(leg + bh)
    hc = (bw * 0.74, cy - bh * 0.72 - P["neck"])
    J = {"hips": (0, cy), "_c": (0, cy), "_hc": hc,
         "neck": (bw * 0.5, cy - bh * 0.4), "head": (hc[0] - hr * 0.15, hc[1] + hr * 0.75),
         "comb": (hc[0] - hr * 0.05, hc[1] - hr * 0.75), "wattle": (hc[0] + hr * 0.62, hc[1] + hr * 0.5),
         "eye_r": (hc[0] + hr * 0.28, hc[1] - hr * 0.15), "jaw": (hc[0] + hr * 0.8, hc[1] + hr * 0.02),
         "tail_1": (-bw * 0.72, cy - bh * 0.35), "tail_far": (-bw * 0.72, cy - bh * 0.35)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (bw * 0.36 + dx, cy - bh * 0.42)
        J[f"wing_tip_{s}"] = (-bw * 0.5 + dx, cy + bh * 0.05)
        lx = bw * 0.04 + dx
        J[f"leg_upper_{s}"] = (lx, cy + bh * P["hip"])
        J[f"leg_lower_{s}"] = (lx + 2, -leg * 0.62)
        J[f"foot_{s}"] = (lx + 3, -2.5)
    return J


def part(r, J, pid, joint=None):
    parent, z = SKELETON[pid]
    j = joint or J[pid]
    return r.part(pid, [round(j[0], 2), round(j[1], 2)], parent=parent, std=pid if pid in STD else None, z=z)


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


def soft(pts, n=26):
    """Evenly spaced control points for a smooth poly, coarse enough that the curve rounds the corners (a fine
    step keeps the polygon)."""
    per = sum(math.dist(a, b) for a, b in zip(pts, pts[1:] + pts[:1]))
    return even(pts, per / n)


def _at(pts, cx, cy, sx, sy):
    return [[cx + x * sx, cy + y * sy] for x, y in pts]


def spread_wing(P, J, s, kind, notch="scallop"):
    """A spread wing from the shoulder: kind "open" = raised above the back (upstroke), "down" = swept below the
    body (downstroke). A short broad blade (a hen's wing), round leading edge, feather lobes on the trailing edge."""
    bw, bh = P["bw"], P["bh"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = math.radians({"open": -140 if far else -110, "down": 112 if far else 100}[kind])
    ln, wd = bw * 1.2, bh * 0.95
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    lead = 1 if kind == "open" else -1
    if nx * lead < 0:
        lead = -lead
    rows = [(-0.08, 0.3), (0.25, 0.5), (0.62, 0.4), (0.92, 0.14), (1.0, -0.05)]
    trail = []
    if notch == "cut":
        trail = [(0.86, -0.32), (0.74, -0.16), (0.62, -0.42), (0.48, -0.22), (0.34, -0.44), (0.2, -0.26),
                 (0.04, -0.36)]
    else:
        for a0, a1, depth in ((0.96, 0.64, 0.42), (0.64, 0.36, 0.36), (0.36, 0.06, 0.3)):
            for i in range(1, 9):
                t = i / 8
                a = a0 + (a1 - a0) * t
                base = -0.14 - 0.16 * (0.96 - a) / 0.9
                trail.append((a, base - depth * math.sin(math.pi * t)))
    return [[sx + ux * a * ln + nx * b * wd * lead, sy + uy * a * ln + ny * b * wd * lead] for a, b in rows + trail]


def spread(r, J, P, notch, smooth, near="$wing", far="$wing.shade"):
    """The open / down drawings of both wings (empty tips: the spread blade holds the primaries)."""
    for s, fill in (("l", far), ("r", near)):
        for kind in ("open", "down"):
            pts = spread_wing(P, J, s, kind, notch)
            _sel(r, f"wing_{s}").draw(kind).poly(even(pts, 2.5) if smooth else pts, fill, smooth=smooth)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def far_wing(P, J, smooth):
    """The far wing: a blade inside the body outline (hidden at rest), it rises above the back in flap / fly."""
    bw, bh = P["bw"], P["bh"]
    cy, dx = J["_c"][1], -P["far"]
    pts = [[0.42, -0.55], [0.12, -0.7], [-0.3, -0.62], [-0.6, -0.3], [-0.4, -0.12], [0.0, -0.1], [0.32, -0.3]]
    pts = [[x * bw + dx, cy + y * bh] for x, y in pts]
    return even(pts, 2.5) if smooth else pts


def draw_rounded(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx, cy, bw, bh, "$body")
    r.ellipse(cx - bw * 0.42, cy - bh * 0.2, bw * 0.55, bh * 0.78, "$body")
    nx, ny = J["neck"]
    part(r, J, "neck").capsule([nx - 2, ny + 4], [hx - hr * 0.1, hy + hr * 0.2], hr * 0.62, hr * 0.6, "$body")
    part(r, J, "comb")
    for (dx, dy, k) in ((-0.42, -0.9, 0.3), (0.0, -1.04, 0.34), (0.4, -0.92, 0.3)):
        r.circle(hx + hr * dx, hy + hr * dy, hr * k, "$comb")
    part(r, J, "wattle").ellipse(hx + hr * 0.66, hy + hr * 0.72, hr * 0.2, hr * 0.3, "$comb")
    part(r, J, "head").circle(hx, hy, hr, "$body")
    bx = hx + hr * 0.78
    part(r, J, "jaw").poly(even([[bx, hy - hr * 0.3], [bx + P["beak"] * 0.6, hy - hr * 0.2],
                                 [bx + P["beak"], hy + hr * 0.02], [bx + P["beak"] * 0.5, hy + hr * 0.2],
                                 [bx, hy + hr * 0.28]], 2.5), "$beak", smooth=True)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.14, hr * 0.18, "$eye", **NONE)
    r.circle(ex + hr * 0.06, ey - hr * 0.08, max(2.4, hr * 0.07), "#ffffff", **NONE)
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.1], [ex + hr * 0.18, ey]], "$eye", 2.8)
    r.draw()
    tx, ty = J["tail_1"]
    t = P["tail"]
    part(r, J, "tail_1").ellipse(tx - t * 0.2, ty - t * 0.42, t * 0.34, t * 0.6, "$body", rotate=-28)
    part(r, J, "tail_far").ellipse(tx - t * 0.42, ty - t * 0.28, t * 0.26, t * 0.48, "$body.shade", rotate=-52)
    part(r, J, "wing_l").poly(far_wing(P, J, True), "$body.shade", smooth=True)
    part(r, J, "wing_tip_l")
    sx, sy = J["wing_r"]
    part(r, J, "wing_r").ellipse(sx - bw * 0.42, sy + bh * 0.32, bw * 0.55, bh * 0.4, "$wing", rotate=-12)
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        fill, lg = ("$body.shade", "$leg.shade") if s == "l" else ("$body", "$leg")
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").ellipse(x, -P["leg"] - 1, bw * 0.24, bh * 0.36, fill)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y - 4], [x + 1, -4], 3.6, 3.4, lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 3, -3.6, 8.5, 3.6, lg)
    spread(r, J, P, "scallop", True, near="$wing")


SIMPLE_BODY = [(0.98, -0.35), (0.7, -0.75), (0.1, -0.8), (-0.55, -1.12), (-0.98, -0.85), (-1.02, -0.1),
               (-0.7, 0.62), (-0.2, 0.96), (0.42, 0.92), (0.88, 0.45)]
SIMPLE_HEAD = [(0.98, -0.1), (0.62, -0.78), (-0.1, -0.98), (-0.78, -0.62), (-0.98, 0.12), (-0.55, 0.86),
               (0.3, 0.95), (0.92, 0.42)]
SIMPLE_WING = [(0.42, -0.5), (-0.15, -0.6), (-0.82, -0.36), (-0.92, 0.05), (-0.5, 0.36), (0.02, 0.4),
               (0.36, 0.1)]


def draw_simple(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _at(SIMPLE_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(body, "$body")
    _, dark = chord_split(body, [cx - bw * 0.7, cy + bh * 1.1], [cx + bw * 1.05, cy + bh * 0.05], least=4)
    if dark:
        r.poly(dark, "$body.shade", **NONE)
    nx, ny = J["neck"]
    part(r, J, "neck").poly([[nx - hr * 0.55, ny + 6], [hx - hr * 0.62, hy + hr * 0.1], [hx + hr * 0.45, hy + hr * 0.4],
                             [nx + hr * 0.75, ny + 8]], "$body")
    part(r, J, "comb").poly([[hx - hr * 0.62, hy - hr * 0.62], [hx - hr * 0.62, hy - hr * 1.12],
                             [hx - hr * 0.32, hy - hr * 0.86], [hx - hr * 0.08, hy - hr * 1.32],
                             [hx + hr * 0.18, hy - hr * 0.9], [hx + hr * 0.5, hy - hr * 1.16],
                             [hx + hr * 0.58, hy - hr * 0.62]], "$comb")
    part(r, J, "wattle").poly([[hx + hr * 0.46, hy + hr * 0.36], [hx + hr * 0.88, hy + hr * 0.36],
                               [hx + hr * 0.86, hy + hr * 0.84], [hx + hr * 0.64, hy + hr * 1.04],
                               [hx + hr * 0.46, hy + hr * 0.8]], "$comb")
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$body")
    _, dark = chord_split(head, [hx - hr * 0.7, hy + hr * 0.95], [hx + hr * 1.1, hy + hr * 0.5], least=4)
    if dark:
        r.poly(dark, "$body.shade", **NONE)
    bx = hx + hr * 0.8
    part(r, J, "jaw").poly([[bx, hy - hr * 0.3], [bx + P["beak"], hy + hr * 0.02], [bx, hy + hr * 0.3]], "$beak")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", **NONE)
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    tx, ty = J["tail_1"]
    t = P["tail"]
    fan = [[tx + 4, ty + 8], [tx - t * 0.36, ty - t * 0.08], [tx - t * 0.62, ty - t * 0.72], [tx - t * 0.32, ty - t * 0.6],
           [tx - t * 0.22, ty - t * 1.0], [tx + t * 0.04, ty - t * 0.72], [tx + t * 0.22, ty - t * 0.86],
           [tx + t * 0.3, ty - t * 0.3], [tx + 10, ty]]
    part(r, J, "tail_1").poly(fan, "$body")
    part(r, J, "tail_far").poly([[tx, ty + 4], [tx - t * 0.6, ty - t * 0.2], [tx - t * 0.8, ty - t * 0.56],
                                 [tx - t * 0.3, ty - t * 0.3]], "$body.shade")
    part(r, J, "wing_l").poly(far_wing(P, J, False), "$body.shade")
    part(r, J, "wing_tip_l")
    sx, sy = J["wing_r"]
    part(r, J, "wing_r").poly(_at(SIMPLE_WING, sx - bw * 0.42, sy + bh * 0.25, bw, bh), "$wing", **NONE)
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        fill, lg = ("$body.shade", "$leg.shade") if s == "l" else ("$body", "$leg")
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, -P["leg"] - bh * 0.4, x + 1, -P["leg"] * 0.55, bw * 0.4,
                                               bw * 0.2), fill)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 3, x + 1, -3, 6.5, 5.5), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 5, 0], [x - 4, -5], [x + 6, -5], [x + 14, -1], [x + 13, 0]], lg)
    spread(r, J, P, "cut", False, near="$wing")


def draw_professional(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _at([(0.98, -0.3), (0.82, -0.72), (0.45, -0.9), (-0.1, -0.86), (-0.55, -1.05), (-0.9, -0.85),
                (-1.0, -0.35), (-0.82, 0.35), (-0.35, 0.9), (0.25, 1.0), (0.7, 0.72), (0.96, 0.2)], cx, cy, bw, bh)
    part(r, J, "hips").poly(soft(body), "$body", smooth=True)
    r.poly(crescent(cx + bw * 0.02, cy + bh * 0.02, bw * 0.92, bh * 0.92, 25, 140, bh * 0.28), "$body.shade",
           **NONE)
    nx, ny = J["neck"]
    neck = [[nx - hr * 0.9, ny + 8], [hx - hr * 0.95, hy + hr * 0.25], [hx - hr * 0.4, hy - hr * 0.2],
            [hx + hr * 0.6, hy + hr * 0.5], [nx + hr * 1.3, ny + 4], [nx + hr * 1.0, ny + 14]]
    part(r, J, "neck").poly(soft(neck), "$body", smooth=True)
    comb = [[hx - hr * 0.7, hy - hr * 0.6], [hx - hr * 0.86, hy - hr * 0.98], [hx - hr * 0.58, hy - hr * 1.02],
            [hx - hr * 0.42, hy - hr * 1.38], [hx - hr * 0.16, hy - hr * 1.1], [hx + hr * 0.08, hy - hr * 1.5],
            [hx + hr * 0.3, hy - hr * 1.1], [hx + hr * 0.6, hy - hr * 1.32], [hx + hr * 0.66, hy - hr * 0.92],
            [hx + hr * 0.86, hy - hr * 0.82], [hx + hr * 0.6, hy - hr * 0.5]]
    part(r, J, "comb").poly(soft(comb, 30), "$comb", smooth=True)
    wat = [[hx + hr * 0.44, hy + hr * 0.4], [hx + hr * 0.92, hy + hr * 0.36], [hx + hr * 0.94, hy + hr * 0.88],
           [hx + hr * 0.72, hy + hr * 1.18], [hx + hr * 0.5, hy + hr * 0.92]]
    part(r, J, "wattle").poly(soft(wat, 14), "$comb", smooth=True)
    head = [[hx + hr * 0.95, hy - hr * 0.1], [hx + hr * 0.6, hy - hr * 0.8], [hx - hr * 0.1, hy - hr * 0.98],
            [hx - hr * 0.8, hy - hr * 0.6], [hx - hr * 0.98, hy + hr * 0.15], [hx - hr * 0.5, hy + hr * 0.9],
            [hx + hr * 0.5, hy + hr * 0.82]]
    part(r, J, "head").poly(soft(head), "$body", smooth=True)
    r.ellipse(hx + hr * 0.6, hy + hr * 0.42, hr * 0.24, hr * 0.16, "$face", rotate=-20, **NONE)
    r.ellipse(hx - hr * 0.42, hy - hr * 0.52, hr * 0.32, hr * 0.12, "$body.light", rotate=-30, **NONE)
    bx = hx + hr * 0.82
    part(r, J, "jaw").poly(even([[bx, hy - hr * 0.3], [bx + P["beak"] * 0.6, hy - hr * 0.18],
                                 [bx + P["beak"], hy + hr * 0.06], [bx + P["beak"] * 0.45, hy + hr * 0.18],
                                 [bx, hy + hr * 0.26]], 2), "$beak", smooth=True)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", **NONE)
    r.circle(ex + hr * 0.05, ey - hr * 0.06, hr * 0.055, "#ffffff", **NONE)
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 1.6)
    r.draw()
    tx, ty = J["tail_1"]
    t = P["tail"]
    tail = [[tx + 6, ty + 10], [tx - t * 0.2, ty - t * 0.2], [tx - t * 0.55, ty - t * 0.72],
            [tx - t * 0.48, ty - t * 0.95], [tx - t * 0.32, ty - t * 0.88], [tx - t * 0.18, ty - t * 1.0],
            [tx + t * 0.0, ty - t * 0.9], [tx + t * 0.14, ty - t * 0.92], [tx + t * 0.26, ty - t * 0.62],
            [tx + t * 0.35, ty - t * 0.2], [tx + 12, ty + 6]]
    part(r, J, "tail_1").poly(soft(tail), "$body", smooth=True)
    r.poly(even([[tx - t * 0.12, ty - t * 0.2], [tx - t * 0.48, ty - t * 0.75], [tx - t * 0.32, ty - t * 0.62],
                 [tx - t * 0.02, ty - t * 0.2]], 2), "$body.shade", smooth=True, **NONE)
    part(r, J, "wing_l").poly(far_wing(P, J, True), "$body.shade", smooth=True)
    part(r, J, "wing_tip_l")
    sx, sy = J["wing_r"]
    wing = [[sx + 4, sy], [sx - bw * 0.2, sy - bh * 0.22], [sx - bw * 0.7, sy - bh * 0.12],
            [sx - bw * 1.08, sy + bh * 0.3], [sx - bw * 0.86, sy + bh * 0.38], [sx - bw * 0.8, sy + bh * 0.5],
            [sx - bw * 0.56, sy + bh * 0.5], [sx - bw * 0.5, sy + bh * 0.66], [sx - bw * 0.24, sy + bh * 0.62],
            [sx - bw * 0.14, sy + bh * 0.74], [sx + bw * 0.08, sy + bh * 0.45]]
    part(r, J, "wing_r").poly(soft(wing), "$wing", smooth=True)
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        fill, lg = ("$body.shade", "$leg.shade") if s == "l" else ("$body", "$leg")
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(even(quad(x, -P["leg"] - bh * 0.3, x + 2, -P["leg"] * 0.6, bw * 0.3,
                                                    bw * 0.14), 2.5), fill, smooth=True)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 3, x + 1, -2.5, 4.6, 3.8), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        for ex2, ey2 in ((x + 13, -0.6), (x + 9, 0), (x + 5, 0), (x - 7, -0.4)):
            r.poly(quad(x, -2.2, ex2, ey2 - 0.8, 2.6, 1.6), lg)
    spread(r, J, P, "scallop", True, near="$wing")


COLOURS = {
    "rounded": {"body": "#fbf6ea", "wing": "#fbf6ea", "comb": "#e8443a", "beak": "#ffb02e", "leg": "#ff9a2e",
                "eye": "#2b2118", "line": "#3d3128"},
    "simple": {"body": "#f7f1e3", "wing": "#e6dccb", "comb": "#e8443a", "beak": "#ffb02e", "leg": "#ff9a2e",
               "eye": "#2b2118", "line": "#5f5044"},
    "professional": {"body": "#f4efe4", "wing": "#e4dccd", "comb": "#c94a3f", "face": "#d9645a", "beak": "#e2b843",
                     "leg": "#e0a845", "eye": "#262b33", "line": "#4c4238"},
}
BROWN = {
    "rounded": {"body": "#c8733a", "wing": "#c8733a", "line": "#4a2410"},
    "simple": {"body": "#c8733a", "wing": "#a85a28", "line": "#6e3a18"},
    "professional": {"body": "#a8653a", "wing": "#8a4f2c", "line": "#4a2a16"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Chicken", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "brown", colours=BROWN[style])
    r.state("rest", {"neck": {"rotate": 0}, "head": {"rotate": 0}})
    r.state("peck", {"neck": {"rotate": 58}, "head": {"rotate": 32}})
    r.data["gait"] = "walk"
    merge = ["neck", "leg_upper_r", "leg_upper_l", "wing_l"]
    if style == "simple":
        merge.append("wing_r")
    r.data["merge_outline"] = merge
    r.data["description"] = (f"{style.capitalize()} white hen, side view facing right: red comb and wattle, raised "
                             "tail fan, yellow legs; waddles, pecks (state peck), flutters; colour brown.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "chicken"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"chicken-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
