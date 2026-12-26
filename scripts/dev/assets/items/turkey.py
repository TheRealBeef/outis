#!/usr/bin/env python3
"""The turkey (1F983) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/rooster.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared;
every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional contours).

    python scripts/dev/assets/items/turkey.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/turkey.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan waddling (the chicken family). A wild tom turkey strutting, side view facing right: bronze-brown
body, a big upright fanned tail with a pale band at the feather tips (the signature, tail_1 behind the body), brown
folded wing with white bars, bare blue head on a red bare neck, red snood (own part) drooping over the beak, big red
wattle (own part) under the throat, a dark beard tuft on the breast, horn-coloured beak and legs. Wings "open"
(upstroke) / "down" (downstroke) = spread from the shoulder for flap / fly. States: gobble = neck forward, head up,
beak open; folded = the fan closed to a short tail. Colour variant white = a white farm turkey (red head kept).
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

META = dict(id="turkey", name="turkey", emoji="1F983", group="animals_nature", subgroup="animal-bird",
            tags=["turkey", "bird", "animal", "farm", "thanksgiving", "gobble", "poultry"], kind="creature",
            template="bird", plan="waddling", drawn="side", main="body", tier=2, size_cm={"h": 100, "w": 105},
            aliases=["tom turkey", "gobbler"])

SKELETON = {
    "hips": (None, 0), "neck": ("hips", 4), "head": ("neck", 6), "wattle": ("head", 5), "jaw": ("head", 8),
    "eye_r": ("head", 9), "snood": ("head", 7),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
STD = {k for k in SKELETON if k not in ("snood", "wattle")}
PROPS = {
    "rounded": {"leg": 24, "bw": 38, "bh": 31, "hr": 21, "nk": 18, "fan": 56, "beak": 9, "far": 7, "hip": -0.4},
    "simple": {"leg": 26, "bw": 38, "bh": 29, "hr": 20, "nk": 20, "fan": 58, "beak": 10, "far": 7, "hip": -0.4},
    "professional": {"leg": 30, "bw": 42, "bh": 28, "hr": 16, "nk": 24, "fan": 56, "beak": 7, "far": 6,
                     "hip": -0.5},
}
FAN_A = (158, 300)


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, hr, nk = P["leg"], P["bw"], P["bh"], P["hr"], P["nk"]
    cy = -(leg + bh)
    hc = (bw * 0.72, cy - bh * 0.7 - nk)
    J = {"hips": (0, cy), "_c": (0, cy), "_hc": hc,
         "neck": (bw * 0.55, cy - bh * 0.5),
         "head": (hc[0] - hr * 0.1, hc[1] + hr * 0.8),
         "eye_r": (hc[0] + hr * 0.25, hc[1] - hr * 0.15),
         "jaw": (hc[0] + hr * 0.8, hc[1] + hr * 0.04),
         "snood": (hc[0] + hr * 0.72, hc[1] - hr * 0.4),
         "wattle": (hc[0] + hr * 0.3, hc[1] + hr * 0.55),
         "tail_1": (-bw * 0.55, cy - bh * 0.3)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (bw * 0.2 + dx, cy - bh * 0.42)
        J[f"wing_tip_{s}"] = (-bw * 0.4 + dx, cy + bh * 0.1)
        lx = bw * 0.04 + dx
        J[f"leg_upper_{s}"] = (lx, cy + bh * P["hip"])
        J[f"_thigh_{s}"] = (lx, cy + bh * 0.3)
        J[f"leg_lower_{s}"] = (lx + 1, -leg + 3)
        J[f"foot_{s}"] = (lx + 2, -3)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    j = J[pid]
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


def _at(pts, cx, cy, sx, sy):
    return [[cx + x * sx, cy + y * sy] for x, y in pts]


def _pol(J, rad, deg):
    tx, ty = J["tail_1"]
    a = math.radians(deg)
    return [tx + rad * math.cos(a), ty + rad * math.sin(a)]


def fan_edge(P, J, n, edge, depth):
    """The fan's outer edge over FAN_A, n feathers: "scallop" (round lobes), "cut" (pointed tips, V notches),
    "fine" (small round tips with shallow notches)."""
    R = P["fan"]
    a0, a1 = FAN_A
    pts = []
    for i in range(n):
        f0, f1 = a0 + (a1 - a0) * i / n, a0 + (a1 - a0) * (i + 1) / n
        if edge == "cut":
            pts += [_pol(J, R * (1 - depth), f0), _pol(J, R, (f0 + f1) / 2)]
        else:
            k = 8 if edge == "scallop" else 6
            for j in range(k):
                t = j / k
                pts.append(_pol(J, R * (1 - depth * (1 - math.sin(math.pi * t))), f0 + (f1 - f0) * t))
    pts.append(_pol(J, R * (1 - depth), a1))
    return pts


def fan_pts(P, J, n, edge, depth):
    """The whole fan: its edge, closed through two root points inside the body."""
    tx, ty = J["tail_1"]
    return fan_edge(P, J, n, edge, depth) + [[tx + P["bw"] * 0.35, ty + 2], [tx + 4, ty + P["bh"] * 0.45]]


def fan_band(P, J, r0, r1, step=4):
    """A ring band across the fan between r0 and r1 (shares of the radius), a little inside the arc ends."""
    a0, a1 = FAN_A[0] + 2, FAN_A[1] - 2
    R = P["fan"]
    m = max(6, int((a1 - a0) / step))
    out = [_pol(J, R * r1, a0 + (a1 - a0) * i / m) for i in range(m + 1)]
    inn = [_pol(J, R * r0, a1 - (a1 - a0) * i / m) for i in range(m + 1)]
    return out + inn


def folded_pts(P, J, unit):
    """The closed tail (state folded): unit points (x share of fan radius back, y share up) from the root."""
    tx, ty = J["tail_1"]
    R = P["fan"]
    return [[tx - x * R, ty - y * R] for x, y in unit]


def far_wing_pts(P, J):
    """The far wing as a blade inside the body outline: hidden at rest, it rises above the back in fly / flap."""
    bw, bh = P["bw"], P["bh"]
    cy, dx = J["_c"][1], -P["far"]
    pts = [[0.42, -0.55], [0.12, -0.68], [-0.3, -0.6], [-0.6, -0.3], [-0.5, -0.2], [-0.3, -0.24], [-0.1, -0.16],
           [0.1, -0.2], [0.3, -0.34]]
    return [[x * bw + dx, cy + y * bh] for x, y in pts]


def spread_wing(P, J, s, kind, notch):
    """A spread wing from the shoulder: open = raised above the back (upstroke), down = swept below (downstroke).
    notch: "scallop" (round lobes, rounded), "cut" (straight V notches, simple), "fine" (feather notches, pro)."""
    bw, bh = P["bw"], P["bh"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = math.radians({"open": -122 if far else -134, "down": 100 if far else 110}[kind])
    if notch == "scallop" and kind == "open":
        ang = math.radians(-150 if far else -126)
    ln, wd = bw * (1.3 if kind == "open" else 1.25), bh * 1.0
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    lead = 1 if kind == "open" else -1
    if nx * lead < 0:
        lead = -lead
    rows = [(-0.08, 0.28), (0.25, 0.5), (0.62, 0.38), (0.92, 0.12), (1.0, -0.05)]
    if notch == "scallop":
        trail = []
        for a0, a1, depth in ((0.96, 0.64, 0.4), (0.64, 0.36, 0.34), (0.36, 0.08, 0.28)):
            for i in range(1, 9):
                t = i / 8
                a = a0 + (a1 - a0) * t
                base = -0.14 - 0.16 * (0.96 - a) / 0.88
                trail.append((a, base - depth * math.sin(math.pi * t)))
    else:
        trail = [(0.86, -0.3), (0.76, -0.14), (0.64, -0.4), (0.52, -0.2), (0.38, -0.44), (0.24, -0.24),
                 (0.06, -0.36)]
    return [[sx + ux * a * ln + nx * b * wd * lead, sy + uy * a * ln + ny * b * wd * lead] for a, b in rows + trail]


def spread(r, J, P, notch, smooth):
    """The open / down drawings of both wings, empty tips while spread (the blade holds the primaries)."""
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        for kind in ("open", "down"):
            pts = spread_wing(P, J, s, kind, notch)
            _sel(r, f"wing_{s}").draw(kind).poly(even(pts, 3) if smooth else pts, fill, smooth=smooth)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def neck_line(P, J):
    """Neck centre line: from inside the breast up to under the head."""
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cy = J["_c"][1]
    hx, hy = J["_hc"]
    return (bw * 0.62, cy - bh * 0.3), (hx - hr * 0.15, hy + hr * 0.35)


def beak_pts(P, J, k=0.27):
    hx, hy = J["_hc"]
    hr, b = P["hr"], P["beak"]
    x0 = hx + hr * 0.78
    return [[x0 - 1, hy - hr * k], [x0 + b * 0.6, hy - hr * 0.12], [x0 + b, hy + hr * 0.08],
            [x0 + b * 0.4, hy + hr * 0.22], [x0 - 1, hy + hr * k]]


# from the forehead joint, x / y shares of hr: drapes over the beak base and hangs down beside it, its tip
# short of the beak tip (the beak is the front of the head: it takes and gives; a snood out front took the
# parcel at the eye)
SNOOD = [(-0.12, -0.12), (0.12, -0.12), (0.3, 0.3), (0.38, 0.8), (0.32, 1.22), (0.16, 1.28), (0.14, 0.86),
         (0.06, 0.4), (-0.12, 0.12)]
WATTLE = [(-0.3, -0.2), (0.3, -0.2), (0.42, 0.3), (0.3, 0.8), (0.42, 1.2), (0.2, 1.6), (-0.1, 1.55),
          (-0.2, 1.15), (-0.36, 0.7), (-0.42, 0.2)]


def _rel(J, pid, unit, hr):
    x, y = J[pid]
    return [[x + a * hr, y + b * hr] for a, b in unit]


def legs(r, J, P, thigh, shank, foot, smooth=False):
    """Both legs: thigh (body-coloured), shank and toes (horn) from the style's limb maker callbacks."""
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"_thigh_{s}"]
        thigh(part(r, J, f"leg_upper_{s}"), x, y, bd)
        x, y = J[f"leg_lower_{s}"]
        shank(part(r, J, f"leg_lower_{s}"), x, y, lg)
        x, y = J[f"foot_{s}"]
        foot(part(r, J, f"foot_{s}"), x, y, lg)


def draw_rounded(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx, cy, bw, bh, "$body", rotate=-10)
    r.ellipse(cx + bw * 0.45, cy - bh * 0.15, bw * 0.5, bh * 0.75, "$body", rotate=-20)
    r.poly(even(_at([(0.72, -0.05), (0.84, 0.05), (0.8, 0.5), (0.7, 0.62), (0.64, 0.2)], cx, cy, bw, bh), 2.5),
           "$eye", smooth=True, stroke="none")
    a, b = neck_line(P, J)
    part(r, J, "neck").capsule(list(a), list(b), hr * 0.55, hr * 0.42, "$wattle")
    part(r, J, "head").circle(hx, hy, hr, "$face")
    part(r, J, "wattle").poly(even(_rel(J, "wattle", WATTLE, hr), 2.5), "$wattle", smooth=True)
    part(r, J, "jaw").poly(even(beak_pts(P, J), 2.5), "$beak", smooth=True)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.16, hr * 0.2, "$eye", stroke="none")
    r.circle(ex + hr * 0.06, ey - hr * 0.08, max(2.5, hr * 0.07), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.2, ey], [ex, ey + hr * 0.12], [ex + hr * 0.2, ey]], "$eye", 2.8)
    r.draw()
    part(r, J, "snood").poly(even(_rel(J, "snood", SNOOD, hr), 2.2), "$wattle", smooth=True)
    part(r, J, "tail_1").poly(even(fan_pts(P, J, 7, "scallop", 0.12), 3), "$tail", smooth=True)
    r.poly(even(fan_band(P, J, 0.7, 0.82), 3), "$tip", smooth=True, stroke="none")
    r.draw("folded").poly(even(folded_pts(P, J, [(-0.2, 0.12), (0.3, 0.2), (0.62, 0.12), (0.7, -0.02),
                                                  (0.5, -0.14), (0.1, -0.18), (-0.2, -0.12)]), 3),
                          "$tail", smooth=True)
    r.draw()
    part(r, J, "wing_l").poly(even(far_wing_pts(P, J), 3), "$wing.shade", smooth=True)
    part(r, J, "wing_tip_l")
    part(r, J, "wing_r").poly(even(_at([(0.5, -0.34), (0.28, -0.5), (-0.1, -0.46), (-0.48, -0.22), (-0.72, 0.1),
                                        (-0.4, 0.34), (0.08, 0.38), (0.42, 0.14)], cx, cy, bw, bh), 3),
                              "$wing", smooth=True, stroke="none")
    part(r, J, "wing_tip_r")
    legs(r, J, P,
         lambda q, x, y, f: q.capsule([x, y], [x + 1, -P["leg"] + 6], 9, 7, f),
         lambda q, x, y, f: q.capsule([x, y - 4], [x + 1, -4], 4.2, 3.8, f),
         lambda q, x, y, f: q.ellipse(x + 4, -4, 10, 4, f))
    spread(r, J, P, "scallop", True)


SIMPLE_BODY = [(1.0, -0.5), (0.9, 0.14), (0.52, 0.74), (0.0, 0.98), (-0.5, 0.84), (-0.88, 0.36), (-0.98, -0.12),
               (-0.76, -0.6), (-0.28, -0.84), (0.3, -0.92), (0.74, -0.86)]
SIMPLE_HEAD = [(0.98, -0.14), (0.6, -0.8), (-0.1, -0.98), (-0.76, -0.62), (-0.96, 0.14), (-0.48, 0.86),
               (0.5, 0.86), (0.98, 0.32)]


def draw_simple(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _at(SIMPLE_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(body, "$body")
    _, dark = chord_split(body, [cx - bw * 0.7, cy + bh * 1.0], [cx + bw * 1.0, cy + bh * 0.1], least=4)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.poly(_at([(0.74, -0.06), (0.86, 0.04), (0.78, 0.56), (0.66, 0.2)], cx, cy, bw, bh), "$eye", stroke="none")
    a, b = neck_line(P, J)
    part(r, J, "neck").poly(quad(a[0], a[1], b[0], b[1], hr * 1.05, hr * 0.8), "$wattle")
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$face")
    _, dark = chord_split(head, [hx - hr * 0.8, hy + hr * 1.0], [hx + hr * 1.1, hy + hr * 0.2], least=4)
    if dark:
        r.poly(dark, "$face.shade", stroke="none")
    part(r, J, "wattle").poly(_rel(J, "wattle", [(-0.3, -0.2), (0.3, -0.2), (0.44, 0.5), (0.3, 1.0), (0.36, 1.4),
                                                  (0.1, 1.62), (-0.18, 1.4), (-0.4, 0.6)], hr), "$wattle")
    part(r, J, "jaw").poly(beak_pts(P, J), "$beak")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.14, hr * 0.17, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.08], [ex + hr * 0.18, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    part(r, J, "snood").poly(_rel(J, "snood", [(-0.1, -0.12), (0.2, -0.12), (0.4, 0.7), (0.38, 1.3), (0.16, 1.3),
                                                (0.12, 0.84), (-0.08, 0.16)], hr), "$wattle")
    fan = fan_pts(P, J, 8, "cut", 0.13)
    part(r, J, "tail_1").poly(fan, "$tail")
    r.poly(fan_band(P, J, 0.7, 0.8, 12), "$tip", stroke="none")
    tx, ty = J["tail_1"]
    _, dark = chord_split(fan, [tx - P["fan"] * 1.1, ty - P["fan"] * 0.05], [tx + P["fan"] * 0.3, ty - P["fan"] * 0.2],
                          least=4)
    if dark:
        r.poly(dark, "$tail.shade", stroke="none")
    r.draw("folded").poly(folded_pts(P, J, [(-0.2, 0.12), (0.3, 0.2), (0.66, 0.1), (0.66, -0.04), (0.1, -0.18),
                                            (-0.2, -0.12)]), "$tail")
    r.draw()
    part(r, J, "wing_l").poly(far_wing_pts(P, J), "$wing.shade")
    part(r, J, "wing_tip_l")
    part(r, J, "wing_r").poly(_at([(0.5, -0.36), (0.3, -0.52), (-0.18, -0.46), (-0.74, -0.08), (-0.5, 0.1),
                                   (-0.6, 0.22), (-0.2, 0.34), (0.2, 0.36), (0.46, 0.12)], cx, cy, bw, bh),
                              "$wing", stroke="none")
    part(r, J, "wing_tip_r")
    legs(r, J, P,
         lambda q, x, y, f: q.poly(quad(x, y, x + 1, -P["leg"] + 5, 17, 11), f),
         lambda q, x, y, f: q.poly(quad(x, y - 4, x + 1, -3, 7, 6), f),
         lambda q, x, y, f: q.poly([[x - 7, 0], [x - 5, -5], [x + 6, -6], [x + 15, 0]], f))
    spread(r, J, P, "cut", False)


def draw_professional(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = [[cx + bw * 0.98, cy - bh * 0.62], [cx + bw * 0.94, cy + bh * 0.1], [cx + bw * 0.62, cy + bh * 0.7],
            [cx + bw * 0.1, cy + bh * 1.0], [cx - bw * 0.45, cy + bh * 0.86], [cx - bw * 0.84, cy + bh * 0.4],
            [cx - bw * 0.98, cy - bh * 0.15], [cx - bw * 0.78, cy - bh * 0.62], [cx - bw * 0.2, cy - bh * 0.84],
            [cx + bw * 0.45, cy - bh * 0.94]]
    part(r, J, "hips").poly(even(body, 3), "$body", smooth=True)
    r.poly(crescent(cx + bw * 0.02, cy, bw * 0.88, bh * 0.86, 25, 150, bh * 0.32), "$body.shade",
           smooth=True, stroke="none")
    r.ellipse(cx + bw * 0.5, cy - bh * 0.55, bw * 0.22, bh * 0.08, "$body.light", rotate=-20, stroke="none")
    r.poly(even(_at([(0.7, -0.1), (0.8, -0.02), (0.74, 0.48), (0.66, 0.58), (0.62, 0.2)], cx, cy, bw, bh), 2),
           "$eye", smooth=True, stroke="none")
    a, b = neck_line(P, J)
    part(r, J, "neck").poly(even(quad(a[0], a[1], b[0], b[1], hr * 1.5, hr * 1.0), 2), "$wattle", smooth=True)
    head = [[hx + hr * 0.96, hy - hr * 0.25], [hx + hr * 0.6, hy - hr * 0.86], [hx - hr * 0.2, hy - hr * 0.98],
            [hx - hr * 0.88, hy - hr * 0.5], [hx - hr * 0.95, hy + hr * 0.3], [hx - hr * 0.4, hy + hr * 0.9],
            [hx + hr * 0.5, hy + hr * 0.85], [hx + hr * 0.95, hy + hr * 0.35]]
    part(r, J, "head").poly(even(head, 2), "$face", smooth=True)
    r.ellipse(hx - hr * 0.3, hy - hr * 0.55, hr * 0.32, hr * 0.12, "$face.light", rotate=-25, stroke="none")
    part(r, J, "wattle").poly(even(_rel(J, "wattle", WATTLE, hr), 1.6), "$wattle", smooth=True)
    part(r, J, "jaw").poly(even(beak_pts(P, J, 0.24), 1.4), "$beak", smooth=True)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.15, hr * 0.18, "$eye", stroke="none")
    r.circle(ex + hr * 0.05, ey - hr * 0.06, max(1.3, hr * 0.07), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.17, ey], [ex, ey + hr * 0.07], [ex + hr * 0.17, ey]], "$eye", 1.6)
    r.draw()
    part(r, J, "snood").poly(even(_rel(J, "snood", SNOOD, hr), 1.4), "$wattle", smooth=True)
    part(r, J, "tail_1").poly(even(fan_pts(P, J, 12, "fine", 0.06), 2.5), "$tail", smooth=True)
    r.poly(even(fan_band(P, J, 0.74, 0.82), 2.5), "$eye", smooth=True, stroke="none")
    r.poly(even(fan_band(P, J, 0.82, 0.9), 2.5), "$tip", smooth=True, stroke="none")
    lo = [_pol(J, P["fan"] * 0.72, FAN_A[0] + 2 + i * 4) for i in range(9)]
    r.poly(even(lo + [_pol(J, P["fan"] * 0.2, FAN_A[0] + 34), _pol(J, P["fan"] * 0.2, FAN_A[0] + 2)], 2.5),
           "$tail.shade", smooth=True, stroke="none")
    r.draw("folded").poly(even(folded_pts(P, J, [(-0.2, 0.1), (0.3, 0.16), (0.62, 0.1), (0.68, -0.02),
                                                  (0.5, -0.1), (0.1, -0.16), (-0.2, -0.1)]), 2.5),
                          "$tail", smooth=True)
    r.draw()
    part(r, J, "wing_l").poly(even(far_wing_pts(P, J), 2.5), "$wing.shade", smooth=True)
    part(r, J, "wing_tip_l")
    wing = [[0.52, -0.34], [0.4, -0.56], [0.1, -0.6], [-0.3, -0.48], [-0.66, -0.22], [-0.86, 0.04], [-0.62, 0.06],
            [-0.6, 0.16], [-0.38, 0.14], [-0.32, 0.26], [-0.1, 0.24], [-0.02, 0.34], [0.24, 0.3], [0.46, 0.1]]
    part(r, J, "wing_r").poly(even(_at(wing, cx, cy, bw, bh), 2.5), "$wing", smooth=True)
    for x0 in (-0.6, -0.44, -0.28):
        r.poly(_at([(x0, -0.2), (x0 + 0.05, -0.22), (x0 + 0.1, 0.12), (x0 + 0.05, 0.14)], cx, cy, bw, bh), "$tip",
               stroke="none")
    r.ellipse(cx + bw * 0.12, cy - bh * 0.42, bw * 0.24, bh * 0.07, "$wing.light", rotate=-8, stroke="none")
    part(r, J, "wing_tip_r")
    legs(r, J, P,
         lambda q, x, y, f: q.poly(even(quad(x, y, x + 1, -P["leg"] + 5, 15, 9), 2), f, smooth=True),
         lambda q, x, y, f: q.poly(quad(x, y - 4, x + 1, -2.5, 4.5, 3.5), f),
         lambda q, x, y, f: [q.poly(quad(x + 1, -2, ex2, ey2 - 0.6, 2.6, 1.4), f)
                             for ex2, ey2 in ((x + 15, -0.3), (x + 11, 0), (x + 6, 0), (x - 8, -0.3))])
    spread(r, J, P, "fine", True)


COLOURS = {
    "rounded": {"body": "#a8642e", "wing": "#8a5226", "tail": "#c98a4b", "tip": "#fff3dc",
                "face": "#8cc4ff", "wattle": "#e8443a", "beak": "#e6cfb0", "leg": "#f0a59a", "eye": "#2b2118",
                "line": "#3e2010"},
    "simple": {"body": "#a8642e", "wing": "#8f5628", "tail": "#c98a4b", "tip": "#fff3dc",
               "face": "#8cc4ff", "wattle": "#e8443a", "beak": "#e6cfb0", "leg": "#f0a59a", "eye": "#2b2118",
               "line": "#653c1c"},
    "professional": {"body": "#7a5232", "wing": "#6a4428", "tail": "#9a6a42", "tip": "#e8d8b8",
                     "face": "#8fb6d8", "wattle": "#c94a3f", "beak": "#cdb898", "leg": "#c99a90", "eye": "#262b33",
                     "line": "#3a2414"},
}
WHITE = {
    "rounded": {"body": "#fbf8f2", "wing": "#ece6da", "tail": "#f2eee6", "tip": "#ffffff",
                "face": "#ff8fa3", "line": "#6a5a48"},
    "simple": {"body": "#fbf8f2", "wing": "#ece6da", "tail": "#f2eee6", "tip": "#ffffff",
               "face": "#ff8fa3", "line": "#7a6a56"},
    "professional": {"body": "#f6f3ee", "wing": "#e6e1d8", "tail": "#ece8e0", "tip": "#ffffff",
                     "face": "#e89a9a", "line": "#6a5e50"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Turkey", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "white", colours=WHITE[style])
    r.data["gait"] = "walk"
    merge = ["leg_upper_r", "leg_upper_l", "wing_l"]
    if style != "professional":
        merge.append("wing_r")
    r.data["merge_outline"] = merge
    r.data["description"] = (f"{style.capitalize()} wild tom turkey strutting, side view facing right: bronze-brown "
                             "body, big upright fanned tail with pale feather tips, white-barred wings, bare blue "
                             "head on a red neck, red snood and wattle, beard tuft; waddles, flaps, gobbles (state "
                             "gobble), folds its fan (state folded); colour white = a white farm turkey.")
    return r


def build(style: str) -> Rig:
    import _faces
    r = _faces.add(_build_body(style), style)
    r.state("rest", {"neck": {"rotate": 0}, "head": {"rotate": 0}, "jaw": {"swap": "plain"},
                     "tail_1": {"swap": "plain"}})
    r.state("gobble", {"neck": {"rotate": 16}, "head": {"rotate": -22}, "jaw": {"swap": "open"},
                       "tail_1": {"swap": "plain"}})
    r.state("folded", {"neck": {"rotate": 0}, "head": {"rotate": 0}, "jaw": {"swap": "plain"},
                       "tail_1": {"swap": "folded"}})
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "turkey"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"turkey-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
