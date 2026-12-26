#!/usr/bin/env python3
"""The flamingo (1F9A9) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bird.py / bat.py. Only the skeleton (part ids, parents, z), joint names, states and metadata
are shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional
real-ratio contours).

    python scripts/dev/assets/items/flamingo.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/flamingo.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan perching, gait walk: a pink flamingo standing on long thin legs, side view facing right. Egg body
with the tail end raised, a long S-curved neck (lower half = the neck part, upper bend + head = the head part, so the
head turns with its own curve), a small head with a down-bent beak (pale base, black tip), the near wing folded as a
coral patch with the black flight feathers over the tail (wing_tip_r). Wings "open" / "down" = the spread coral wing
with a black trailing edge. States: stand (both legs down), one_leg (near leg folded up under the body, the classic
rest), feed (neck swung down, head low).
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

META = dict(id="flamingo", name="flamingo", emoji="1F9A9", group="animals_nature", subgroup="animal-bird",
            tags=["flamingo", "bird", "animal", "pink", "wading bird", "tropical"], kind="creature", template="bird",
            plan="perching", drawn="side", main="body", tier=1, size_cm={"h": 120, "w": 70})

SKELETON = {
    "hips": (None, 0), "neck": ("hips", 5), "head": ("neck", 6), "eye_r": ("head", 9), "jaw": ("head", 8),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
PROPS = {
    "rounded": {"leg": 50, "bw": 34, "bh": 23, "hr": 22, "nw": 13, "N": 66, "A": 8, "D": 4, "hj": 0.42,
                "far": 7, "lw": 10, "hip": -0.1, "tilt": -8, "wl": 64, "ww": 32},
    "simple": {"leg": 56, "bw": 34, "bh": 21, "hr": 20, "nw": 11, "N": 68, "A": 8, "D": 4, "hj": 0.4,
               "far": 7, "lw": 8, "hip": -0.1, "tilt": -8, "wl": 66, "ww": 30},
    "professional": {"leg": 84, "bw": 37, "bh": 16, "hr": 9.5, "nw": 7, "N": 78, "A": 9, "D": 6, "hj": 0.36,
                     "far": 6, "lw": 4, "hip": -0.4, "tilt": -10, "wl": 92, "ww": 30},
}
NONE = {"stroke": "none"}


def neck_at(P, J, t):
    """The neck's centre line: an S from the chest (t 0) to the head (t 1): lower half bowed forward, upper back."""
    bx, by = J["_nb"]
    return (bx + P["A"] * math.sin(2 * math.pi * t) + P["D"] * t, by - P["N"] * t)


def neck_line(P, J, t0, t1, n=14):
    return [neck_at(P, J, t0 + (t1 - t0) * i / n) for i in range(n + 1)]


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, hr = P["leg"], P["bw"], P["bh"], P["hr"]
    cy = -(leg + bh)
    J = {"hips": (0, cy), "_c": (0, cy), "_nb": (bw * 0.7, cy - bh * 0.35)}
    J["neck"] = J["_nb"]
    J["head"] = neck_at(P, J, P["hj"])
    tx, ty = neck_at(P, J, 1.0)
    hc = (tx + hr * 0.15, ty - hr * 0.1)
    J["_hc"] = hc
    J["eye_r"] = (hc[0] + hr * 0.22, hc[1] - hr * 0.18)
    J["jaw"] = (hc[0] + hr * 0.7, hc[1] - hr * 0.05)
    J["tail_1"] = (-bw * 0.78, cy - bh * 0.25)
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (bw * 0.36 + dx, cy - bh * 0.55)
        J[f"wing_tip_{s}"] = (-bw * 0.35 + dx, cy - bh * 0.2)
        lx = -bw * 0.02 + dx
        J[f"leg_upper_{s}"] = (lx, cy + bh * P["hip"])
        J[f"leg_lower_{s}"] = (lx - 1, -leg * 0.5)
        J[f"foot_{s}"] = (lx, -3)
    return J


def part(r, J, pid, joint=None):
    parent, z = SKELETON[pid]
    j = joint or J[pid]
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


def _rot(pts, cx, cy, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c] for x, y in pts]


BEAK = [(0.62, -0.42), (1.2, -0.42), (1.62, -0.22), (1.86, 0.18), (1.8, 0.62), (1.6, 0.98), (1.42, 0.78),
        (1.38, 0.42), (1.12, 0.3), (0.7, 0.32)]


def beak(P, J, k=1.0):
    hx, hy = J["_hc"]
    hr = P["hr"]
    pts = [[hx + (0.62 + (x - 0.62) * k) * hr, hy + y * hr * (0.85 + 0.15 * k)] for x, y in BEAK]
    tip_line = ([hx + hr * (0.9 + 0.4 * k), hy + hr * 0.42], [hx + hr * (1.3 + 0.8 * k), hy + hr * 0.02])
    return pts, tip_line


def spread_wing(P, J, s, kind, notch="cut"):
    bw, bh = P["bw"], P["bh"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = math.radians({"open": -112 if far else -124, "down": 100 if far else 110}[kind])
    if notch == "scallop" and kind == "open":
        ang = math.radians(-140 if far else -106)
    ln, wd = P["wl"], P["ww"]
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if nx > 0:
        nx, ny = -nx, -ny
    rows = [(-0.08, -0.26), (0.25, -0.46), (0.62, -0.36), (0.92, -0.12), (1.0, 0.05)]
    if notch == "scallop":
        trail = []
        for a0, a1, depth in ((0.96, 0.64, 0.4), (0.64, 0.36, 0.34), (0.36, 0.08, 0.28)):
            for i in range(1, 9):
                t = i / 8
                a = a0 + (a1 - a0) * t
                base = 0.14 + 0.16 * (0.96 - a) / 0.88
                trail.append((a, base + depth * math.sin(math.pi * t)))
    elif notch == "cut":
        trail = [(0.86, 0.3), (0.76, 0.14), (0.64, 0.42), (0.52, 0.2), (0.38, 0.46), (0.24, 0.24), (0.06, 0.36)]
    else:
        trail = [(0.9, 0.24), (0.8, 0.34), (0.7, 0.3), (0.6, 0.44), (0.48, 0.38), (0.36, 0.5), (0.2, 0.42),
                 (0.04, 0.34)]
    pts = [[sx + ux * a * ln + nx * b * wd, sy + uy * a * ln + ny * b * wd] for a, b in rows + trail]
    a = [sx + ux * 0.3 * ln + nx * 0.24 * wd, sy + uy * 0.3 * ln + ny * 0.24 * wd]
    b = [sx + ux * 1.1 * ln - nx * 0.06 * wd, sy + uy * 1.1 * ln - ny * 0.06 * wd]
    return pts, (a, b)


def spread(r, J, P, notch, smooth, step=3):
    """Open / down drawings of both wings: the coral blade, black flight feathers on the trailing edge (a
    stroke-none piece cut along the blade); empty tips while spread."""
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        for kind in ("open", "down"):
            pts, (a, b) = spread_wing(P, J, s, kind, notch)
            _sel(r, f"wing_{s}").draw(kind).poly(even(pts, step) if smooth else pts, fill, smooth=smooth)
            pieces = chord_split(pts, a, b, least=4)
            cand = [q for q in pieces if q]
            if cand:
                dark = min(cand, key=lambda q: sum(x for x, _y in q) / len(q))
                r.poly(dark, "$flight.shade" if s == "l" else "$flight", smooth=False, stroke="none")
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def eye(r, J, rx, ry, glint, closed_w, smooth=True):
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, rx, ry, "$eye", stroke="none")
    if glint:
        r.circle(ex + rx * 0.3, ey - ry * 0.35, glint, "#ffffff", stroke="none")
    r.draw("closed").line([[ex - rx * 1.2, ey], [ex, ey + ry * 0.5], [ex + rx * 1.2, ey]], "$eye", closed_w,
                          smooth=smooth)
    r.draw()


def states(r):
    """stand / one_leg / feed: absolute (every state sets every part any state sets)."""
    legs0 = {"leg_upper_r": {"rotate": 0}, "leg_lower_r": {"rotate": 0}, "foot_r": {"rotate": 0}}
    neck0 = {"neck": {"rotate": 0}, "head": {"rotate": 0}}
    r.state("stand", {**legs0, **neck0})
    r.state("one_leg", {"leg_upper_r": {"rotate": -28}, "leg_lower_r": {"rotate": 150}, "foot_r": {"rotate": 40},
                        **neck0})
    r.state("feed", {**legs0, "neck": {"rotate": 125}, "head": {"rotate": 35}})


def draw_rounded(r, J, P):
    bw, bh, hr, nw = P["bw"], P["bh"], P["hr"], P["nw"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx, cy, bw, bh, "$body", rotate=P["tilt"])
    part(r, J, "neck").poly(even(ribbon(even(neck_line(P, J, -0.12, P["hj"] + 0.06), 4, False), nw * 1.35,
                                        nw * 1.05), 3), "$body", smooth=True)
    part(r, J, "head").poly(even(ribbon(even(neck_line(P, J, P["hj"] - 0.04, 0.92), 4, False), nw * 1.05, nw),
                                 3), "$body", smooth=True)
    r.circle(hx, hy, hr, "$body")
    bk, tl = beak(P, J, 0.9)
    part(r, J, "jaw").poly(even(bk, 2.5), "$beak", smooth=True)
    _l, tip = chord_split(even(bk, 2.5), *tl, least=3)
    if tip:
        r.poly(tip, "$tip", smooth=True, stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.15, hr * 0.19, "$eye", stroke="none")
    r.circle(ex + hr * 0.05, ey - hr * 0.08, max(2.4, hr * 0.07), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.12], [ex + hr * 0.18, ey]], "$eye", 2.8)
    r.draw()
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly(even([[tx + 8, ty - 6], [tx - 8, ty - 9], [tx - 16, ty - 8], [tx - 12, ty + 2],
                                    [tx + 8, ty + 8]], 2.5), "$body.shade", smooth=True)
    part(r, J, "wing_l").ellipse(cx - bw * 0.1 - P["far"], cy - bh * 0.3, bw * 0.55, bh * 0.4, "$wing.shade",
                                 rotate=P["tilt"])
    part(r, J, "wing_tip_l")
    leaf = [[bw * 0.5, -bh * 0.45], [bw * 0.1, -bh * 0.72], [-bw * 0.5, -bh * 0.55], [-bw * 0.8, -bh * 0.2],
            [-bw * 0.4, bh * 0.25], [bw * 0.2, bh * 0.3], [bw * 0.55, bh * 0.0]]
    part(r, J, "wing_r").poly(even(_rot(_at(leaf, cx, cy, 1, 1), cx, cy, P["tilt"]), 3), "$wing", smooth=True,
                              **NONE)
    feathers = [[-bw * 0.32, -bh * 0.58], [-bw * 0.9, -bh * 0.62], [-bw * 1.28, -bh * 0.66], [-bw * 1.18, -bh * 0.28],
                [-bw * 0.8, -bh * 0.05], [-bw * 0.36, -bh * 0.1]]
    part(r, J, "wing_tip_r").poly(even(_rot(_at(feathers, cx, cy, 1, 1), cx, cy, P["tilt"]), 2.5), "$flight",
                                  smooth=True)
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"leg_upper_{s}"]
        kx, ky = J[f"leg_lower_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, y], [kx, ky], P["lw"] / 2, P["lw"] / 2 * 0.95, lg)
        fx, fy = J[f"foot_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([kx, ky - 1], [fx, fy - 2], P["lw"] / 2 * 0.95, P["lw"] / 2 * 0.85, lg)
        part(r, J, f"foot_{s}").ellipse(fx + 5, -4.5, 10, 4.5, lg)
    spread(r, J, P, "scallop", True)


SIMPLE_BODY = [(0.98, -0.2), (0.7, -0.78), (0.1, -1.0), (-0.55, -0.92), (-1.02, -0.62), (-0.9, 0.05), (-0.5, 0.72),
               (0.1, 0.98), (0.7, 0.7)]
SIMPLE_HEAD = [(0.96, -0.28), (0.6, -0.86), (-0.05, -1.0), (-0.7, -0.7), (-0.98, -0.05), (-0.7, 0.66),
               (-0.05, 0.96), (0.62, 0.78), (0.98, 0.3)]


def draw_simple(r, J, P):
    bw, bh, hr, nw = P["bw"], P["bh"], P["hr"], P["nw"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _rot(_at(SIMPLE_BODY, cx, cy, bw, bh), cx, cy, P["tilt"])
    part(r, J, "hips").poly(body, "$body")
    _l, dark = chord_split(body, [cx - bw * 0.7, cy + bh * 1.1], [cx + bw * 1.1, cy - bh * 0.05], least=5)
    if dark:
        r.poly(dark, "$body.shade", **NONE)
    part(r, J, "neck").poly(ribbon(neck_line(P, J, -0.12, P["hj"] + 0.06, 5), nw * 1.35, nw * 1.05), "$body")
    part(r, J, "head").poly(ribbon(neck_line(P, J, P["hj"] - 0.04, 0.92, 5), nw * 1.05, nw), "$body")
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    r.poly(head, "$body")
    _l, dark = chord_split(head, [hx - hr * 0.8, hy + hr * 1.0], [hx + hr * 1.1, hy + hr * 0.1], least=4)
    if dark:
        r.poly(dark, "$body.shade", **NONE)
    bk, tl = beak(P, J, 1.0)
    part(r, J, "jaw").poly(bk, "$beak")
    _l, tip = chord_split(bk, *tl, least=3)
    if tip:
        r.poly(tip, "$tip", **NONE)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly([[tx + 8, ty - 6], [tx - 16, ty - 9], [tx - 12, ty + 3], [tx + 8, ty + 8]],
                              "$body.shade")
    part(r, J, "wing_l").poly(_rot(_at([(0.4, -0.6), (-0.6, -0.7), (-0.8, 0.0), (0.2, 0.1)], cx - P["far"], cy, bw, bh),
                                   cx, cy, P["tilt"]), "$wing.shade")
    part(r, J, "wing_tip_l")
    shard = [(0.52, -0.5), (0.1, -0.76), (-0.6, -0.62), (-0.86, -0.2), (-0.36, 0.28), (0.24, 0.3), (0.56, -0.05)]
    part(r, J, "wing_r").poly(_rot(_at(shard, cx, cy, bw, bh), cx, cy, P["tilt"]), "$wing", **NONE)
    feathers = [(-0.3, -0.6), (-1.3, -0.7), (-1.14, -0.24), (-0.36, -0.08)]
    part(r, J, "wing_tip_r").poly(_rot(_at(feathers, cx, cy, bw, bh), cx, cy, P["tilt"]), "$flight")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"leg_upper_{s}"]
        kx, ky = J[f"leg_lower_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y, kx, ky + 1, P["lw"], P["lw"] * 0.85), lg)
        fx, fy = J[f"foot_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(kx, ky - 2, fx, fy - 1, P["lw"] * 0.95, P["lw"] * 0.8), lg)
        part(r, J, f"foot_{s}").poly([[fx - 5, 0], [fx - 3, -6], [fx + 8, -6], [fx + 15, 0]], lg)
    spread(r, J, P, "cut", False)


def draw_professional(r, J, P):
    bw, bh, hr, nw = P["bw"], P["bh"], P["hr"], P["nw"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = [(0.98, -0.1), (0.8, -0.72), (0.3, -1.0), (-0.4, -0.95), (-0.9, -0.72), (-1.22, -0.6), (-0.95, -0.1),
            (-0.6, 0.62), (0.0, 0.98), (0.6, 0.78)]
    bp = _rot(_at(body, cx, cy, bw, bh), cx, cy, P["tilt"])
    part(r, J, "hips").poly(even(bp, 3), "$body", smooth=True)
    r.poly(crescent(cx + bw * 0.02, cy + bh * 0.02, bw * 0.84, bh * 0.82, 20, 150, bh * 0.4, rotate=P["tilt"]),
           "$body.shade", smooth=True, **NONE)
    part(r, J, "neck").poly(even(ribbon(even(neck_line(P, J, -0.1, P["hj"] + 0.06), 3, False), nw * 1.5,
                                        nw * 1.05), 2.5), "$body", smooth=True)
    part(r, J, "head").poly(even(ribbon(even(neck_line(P, J, P["hj"] - 0.04, 0.9), 3, False), nw * 1.05, nw), 2.5),
                            "$body", smooth=True)
    head = [(1.0, -0.2), (0.6, -0.85), (-0.1, -1.0), (-0.8, -0.65), (-1.0, 0.05), (-0.6, 0.75), (0.2, 0.95),
            (0.85, 0.55)]
    r.ellipse(hx + hr * 0.05, hy, hr * 1.08, hr, "$body")
    r.ellipse(hx - hr * 0.3, hy - hr * 0.55, hr * 0.45, hr * 0.16, "$body.light", rotate=-24, **NONE)
    bk, tl = beak(P, J, 1.15)
    part(r, J, "jaw").poly(even(bk, 1.6), "$beak", smooth=True)
    _l, tip = chord_split(even(bk, 1.6), *tl, least=2)
    if tip:
        r.poly(tip, "$tip", smooth=True, **NONE)
    eye(r, J, hr * 0.2, hr * 0.24, hr * 0.13, 1.4)
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly(even([[tx + 8, ty - 4], [tx - 8, ty - 6], [tx - 14, ty - 5], [tx - 10, ty + 1],
                                    [tx + 8, ty + 5]], 2), "$body.shade", smooth=True)
    part(r, J, "wing_l").poly(even(_rot(_at([(0.4, -0.75), (-0.6, -0.8), (-0.9, -0.3), (0.2, -0.2)],
                                            cx - P["far"], cy, bw, bh), cx, cy, P["tilt"]), 2.5), "$wing.shade",
                              smooth=True)
    part(r, J, "wing_tip_l")
    cov = [(0.55, -0.62), (0.2, -0.9), (-0.45, -0.88), (-0.9, -0.62), (-0.78, -0.3), (-0.6, -0.16), (-0.42, -0.04),
           (-0.2, 0.04), (0.05, 0.08), (0.3, 0.0), (0.55, -0.22)]
    part(r, J, "wing_r").poly(even(_rot(_at(cov, cx, cy, bw, bh), cx, cy, P["tilt"]), 2.5), "$wing", smooth=True)
    r.ellipse(cx + bw * 0.05, cy - bh * 0.7, bw * 0.3, bh * 0.1, "$wing.light", rotate=P["tilt"] - 4, **NONE)
    feathers = [(-0.4, -0.72), (-1.0, -0.82), (-1.42, -0.9), (-1.3, -0.62), (-0.9, -0.32), (-0.5, -0.32)]
    part(r, J, "wing_tip_r").poly(even(_rot(_at(feathers, cx, cy, bw, bh), cx, cy, P["tilt"]), 2), "$flight",
                                  smooth=True)
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"leg_upper_{s}"]
        kx, ky = J[f"leg_lower_{s}"]
        part(r, J, f"leg_upper_{s}").poly(even(quad(x, y, kx, ky, P["lw"] * 1.6, P["lw"] * 1.05), 2), lg,
                                          smooth=True)
        r.ellipse(kx, ky, P["lw"] * 0.75, P["lw"] * 0.95, lg, **NONE)
        fx, fy = J[f"foot_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(kx, ky - 1, fx, fy, P["lw"] * 1.05, P["lw"] * 0.8), lg)
        part(r, J, f"foot_{s}").poly(even([[fx - 3, 0], [fx - 1, -3.5], [fx + 6, -3], [fx + 13, -0.5],
                                           [fx + 12, 0]], 1.5), lg, smooth=True)
    spread(r, J, P, "soft", True, step=2.5)


COLOURS = {
    "rounded": {"body": "#ff7f99", "wing": "#ff5c7a", "flight": "#555a63", "beak": "#fff3dc", "tip": "#4a4f5a",
                "leg": "#ff9db0", "eye": "#2b2118", "line": "#5a1a2a"},
    "simple": {"body": "#ff8fa3", "wing": "#f76a85", "flight": "#555a63", "beak": "#fff3dc", "tip": "#4a4f5a",
               "leg": "#ff9db0", "eye": "#2b2118", "line": "#7a2236"},
    "professional": {"body": "#e57f91", "wing": "#d65f6c", "flight": "#555a63", "beak": "#f3dfd6", "tip": "#2f3036",
                     "leg": "#e894a2", "eye": "#262b33", "line": "#5c2833"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Flamingo", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    states(r)
    r.data["gait"] = "walk"
    merge = ["leg_upper_r", "leg_upper_l", "wing_l", "wing_tip_r", "neck"]
    r.data["merge_outline"] = merge + (["wing_r"] if style != "professional" else
                                       ["leg_lower_r", "leg_lower_l", "foot_r", "foot_l"])
    r.data["description"] = (f"{style.capitalize()} pink flamingo, side view facing right: long S neck, down-bent "
                             "black-tipped beak, coral wing with black flight feathers, long thin legs; walks, flaps, "
                             "flies; states stand / one_leg / feed.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "flamingo"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"flamingo-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
