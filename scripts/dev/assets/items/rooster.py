#!/usr/bin/env python3
"""The rooster (1F413) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bird.py / bat.py. Only the skeleton (part ids, parents, z), joint names and metadata are
shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional contours).

    python scripts/dev/assets/items/rooster.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/rooster.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan waddling (the chicken family: penguin, duck, swan, chicken share it). A farmyard rooster
standing tall, side view facing right: orange-red body, golden hackle cape on the neck (the neck part's drawing),
dark red-brown folded wing, a big arching dark green sickle tail (the signature), red comb (own part on the head)
and wattle (own part under the beak), yellow beak and legs. Wings "open" (upstroke) / "down" (downstroke) = spread
from the shoulder for flap / fly. State crow = neck back, head up, beak open. Colour variant white = a white
leghorn (red comb kept).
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

META = dict(id="rooster", name="rooster", emoji="1F413", group="animals_nature", subgroup="animal-bird",
            tags=["rooster", "cockerel", "chicken", "bird", "animal", "farm", "morning"], kind="creature",
            template="bird", plan="waddling", drawn="side", main="body", tier=1, size_cm={"h": 65, "w": 70},
            aliases=["cockerel", "cock"])

SKELETON = {
    "hips": (None, 0), "neck": ("hips", 4), "head": ("neck", 6), "comb": ("head", 5), "wattle": ("head", 7),
    "eye_r": ("head", 9), "jaw": ("head", 8),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
STD = {k for k in SKELETON if k not in ("comb", "wattle")}
PROPS = {
    "rounded": {"leg": 25, "bw": 36, "bh": 27, "hr": 22, "nk": 20, "tl": 52, "th": 56, "beak": 11, "far": 7,
                "hip": -0.4},
    "simple": {"leg": 27, "bw": 37, "bh": 26, "hr": 20, "nk": 22, "tl": 54, "th": 58, "beak": 12, "far": 7,
               "hip": -0.4},
    "professional": {"leg": 31, "bw": 40, "bh": 24, "hr": 16, "nk": 30, "tl": 60, "th": 64, "beak": 11, "far": 6,
                     "hip": -0.5},
}
NONE = {"stroke": "none"}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, hr, nk = P["leg"], P["bw"], P["bh"], P["hr"], P["nk"]
    cy = -(leg + bh)
    hc = (bw * 0.62, cy - bh * 0.75 - nk)
    J = {"hips": (0, cy), "_c": (0, cy), "_hc": hc,
         "neck": (bw * 0.5, cy - bh * 0.55),
         "head": (hc[0] - hr * 0.15, hc[1] + hr * 0.7),
         "eye_r": (hc[0] + hr * 0.3, hc[1] - hr * 0.12),
         "jaw": (hc[0] + hr * 0.8, hc[1] + hr * 0.04),
         "comb": (hc[0] + hr * 0.05, hc[1] - hr * 0.8),
         "wattle": (hc[0] + hr * 0.62, hc[1] + hr * 0.5),
         "tail_1": (-bw * 0.7, cy - bh * 0.4)}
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


def tail_at(P, J, unit):
    """Tail outline from unit points (x share of tl back from the root, y share of th up from the root)."""
    tx, ty = J["tail_1"]
    return [[tx - x * P["tl"], ty + y * P["th"]] for x, y in unit]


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


def hackle_pts(P, J, tips):
    """The golden neck cape from under the head down over the shoulders; ``tips`` = (x share of bw, y share of bh)
    zigzag along its lower edge, back to front."""
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cy = J["_c"][1]
    hx, hy = J["_hc"]
    return ([[hx - hr * 0.7, hy + hr * 0.05], [hx - hr * 0.98, hy + hr * 0.75], [bw * 0.02, cy - bh * 0.7]]
            + [[x * bw, cy + y * bh] for x, y in tips]
            + [[bw * 0.95, cy - bh * 0.42], [hx + hr * 0.5, hy + hr * 0.8]])


def beak_pts(P, J, k=0.27):
    hx, hy = J["_hc"]
    hr, b = P["hr"], P["beak"]
    x0 = hx + hr * 0.78
    return [[x0 - 1, hy - hr * k], [x0 + b * 0.6, hy - hr * 0.14], [x0 + b, hy + hr * 0.06],
            [x0 + b * 0.4, hy + hr * 0.2], [x0 - 1, hy + hr * k]]


ROUNDED_TAIL = [(-0.06, -0.2), (0.2, -0.52), (0.42, -0.84), (0.66, -0.98), (0.9, -0.88), (1.06, -0.62),
                (1.14, -0.28), (1.14, 0.08), (1.0, -0.12), (0.94, 0.28), (0.8, 0.02), (0.72, 0.4), (0.58, 0.14),
                (0.38, 0.32), (0.1, 0.34), (-0.06, 0.24)]
ROUNDED_HACKLE = [(0.14, -0.28), (0.24, -0.46), (0.36, -0.2), (0.48, -0.4), (0.6, -0.12), (0.72, -0.34),
                  (0.86, -0.12)]


def draw_rounded(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx, cy, bw, bh, "$body", rotate=-12)
    r.ellipse(cx + bw * 0.5, cy - bh * 0.25, bw * 0.48, bh * 0.68, "$body", rotate=-20)
    part(r, J, "neck").poly(even(hackle_pts(P, J, ROUNDED_HACKLE), 3), "$hackle", smooth=True)
    part(r, J, "head").circle(hx, hy, hr, "$hackle")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.15, hr * 0.19, "$eye", stroke="none")
    r.circle(ex + hr * 0.06, ey - hr * 0.08, max(2.5, hr * 0.07), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.12], [ex + hr * 0.18, ey]], "$eye", 2.8)
    r.draw()
    part(r, J, "comb")
    for dx, dy, k in ((-0.42, -0.86, 0.3), (-0.02, -1.04, 0.36), (0.4, -0.88, 0.3)):
        r.circle(hx + hr * dx, hy + hr * dy, hr * k, "$comb")
    r.ellipse(hx, hy - hr * 0.72, hr * 0.58, hr * 0.26, "$comb")
    wx, wy = J["wattle"]
    part(r, J, "wattle").poly(even([[wx - hr * 0.16, wy - hr * 0.1], [wx + hr * 0.2, wy - hr * 0.1],
                                    [wx + hr * 0.24, wy + hr * 0.35], [wx + hr * 0.04, wy + hr * 0.58],
                                    [wx - hr * 0.18, wy + hr * 0.35]], 2.5), "$comb", smooth=True)
    part(r, J, "jaw").poly(even(beak_pts(P, J), 2.5), "$beak", smooth=True)
    tail = tail_at(P, J, ROUNDED_TAIL)
    part(r, J, "tail_1").poly(even(tail, 3), "$tail", smooth=True)
    part(r, J, "wing_l").poly(even(far_wing_pts(P, J), 3), "$wing.shade", smooth=True)
    part(r, J, "wing_tip_l")
    part(r, J, "wing_r").poly(even(_at([(0.5, -0.34), (0.28, -0.5), (-0.1, -0.46), (-0.48, -0.22), (-0.7, 0.08),
                                        (-0.36, 0.3), (0.08, 0.36), (0.42, 0.14)], cx, cy, bw, bh), 3),
                              "$wing", smooth=True, stroke="none")
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"_thigh_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, y], [x + 1, -P["leg"] + 6], 9, 7, bd)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y - 4], [x + 1, -4], 4.2, 3.8, lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 4, -4, 10, 4, lg)
    spread(r, J, P, "scallop", True)


SIMPLE_BODY = [(1.0, -0.62), (0.86, 0.1), (0.5, 0.72), (0.0, 0.98), (-0.5, 0.82), (-0.86, 0.36), (-0.98, -0.12),
               (-0.78, -0.62), (-0.3, -0.82), (0.3, -0.88), (0.7, -0.96)]
SIMPLE_HEAD = [(0.98, -0.12), (0.62, -0.78), (-0.1, -0.98), (-0.78, -0.62), (-0.98, 0.12), (-0.5, 0.88),
               (0.52, 0.86), (0.98, 0.3)]
SIMPLE_TAIL = [(-0.06, -0.2), (0.2, -0.54), (0.44, -0.88), (0.7, -1.0), (0.96, -0.82), (1.12, -0.48), (1.16, -0.1),
               (1.14, 0.1), (1.0, -0.1), (0.96, 0.3), (0.82, 0.04), (0.74, 0.42), (0.58, 0.16), (0.1, 0.34),
               (-0.06, 0.24)]
SIMPLE_HACKLE = [(0.12, -0.3), (0.24, -0.5), (0.36, -0.2), (0.48, -0.42), (0.6, -0.12), (0.72, -0.36),
                 (0.86, -0.12)]


def draw_simple(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _at(SIMPLE_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(body, "$body")
    _, dark = chord_split(body, [cx - bw * 0.7, cy + bh * 1.0], [cx + bw * 1.0, cy + bh * 0.1], least=4)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    part(r, J, "neck").poly(hackle_pts(P, J, SIMPLE_HACKLE), "$hackle")
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$hackle")
    _, dark = chord_split(head, [hx - hr * 0.8, hy + hr * 1.0], [hx + hr * 1.1, hy + hr * 0.2], least=4)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.poly(_at([(0.05, -0.2), (0.5, -0.36), (0.72, 0.1), (0.5, 0.5), (0.1, 0.4)], hx, hy, hr, hr), "$comb",
           stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    part(r, J, "comb").poly(_at([(-0.7, -0.5), (-0.66, -0.92), (-0.46, -1.08), (-0.34, -0.9), (-0.12, -1.28),
                                 (0.06, -1.04), (0.3, -1.2), (0.44, -0.94), (0.68, -0.98), (0.66, -0.6)],
                                hx, hy, hr, hr), "$comb")
    wx, wy = J["wattle"]
    part(r, J, "wattle").poly([[wx - hr * 0.16, wy - hr * 0.1], [wx + hr * 0.22, wy - hr * 0.1],
                               [wx + hr * 0.24, wy + hr * 0.4], [wx + hr * 0.04, wy + hr * 0.62],
                               [wx - hr * 0.16, wy + hr * 0.4]], "$comb")
    part(r, J, "jaw").poly(beak_pts(P, J), "$beak")
    tail = tail_at(P, J, SIMPLE_TAIL)
    part(r, J, "tail_1").poly(tail, "$tail")
    tx, ty = J["tail_1"]
    _, dark = chord_split(tail, [tx - P["tl"] * 1.25, ty + P["th"] * 0.02], [tx + P["tl"] * 0.05, ty - P["th"] * 0.3],
                          least=4)
    if dark:
        r.poly(dark, "$tail.shade", stroke="none")
    part(r, J, "wing_l").poly(far_wing_pts(P, J), "$wing.shade")
    part(r, J, "wing_tip_l")
    part(r, J, "wing_r").poly(_at([(0.5, -0.36), (0.3, -0.52), (-0.18, -0.46), (-0.72, -0.1), (-0.46, 0.08),
                                   (-0.58, 0.2), (-0.2, 0.3), (0.2, 0.34), (0.46, 0.12)], cx, cy, bw, bh),
                              "$wing", stroke="none")
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"_thigh_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y, x + 1, -P["leg"] + 5, 17, 11), bd)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 4, x + 1, -3, 7, 6), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 7, 0], [x - 5, -5], [x + 6, -6], [x + 15, 0]], lg)
    spread(r, J, P, "cut", False)


PRO_TAIL = [(-0.06, -0.2), (0.2, -0.54), (0.42, -0.86), (0.68, -1.0), (0.92, -0.9), (1.08, -0.64), (1.16, -0.3),
            (1.16, 0.06), (1.1, 0.2), (1.04, -0.06), (0.98, -0.22), (1.0, 0.14), (0.92, 0.36), (0.86, 0.1),
            (0.8, -0.06), (0.8, 0.26), (0.7, 0.46), (0.62, 0.22), (0.4, 0.3), (0.1, 0.34), (-0.06, 0.24)]
PRO_HACKLE = [(0.12, -0.26), (0.2, -0.46), (0.28, -0.14), (0.36, -0.4), (0.46, -0.06), (0.54, -0.36),
              (0.64, -0.04), (0.74, -0.32), (0.86, -0.08)]


def draw_professional(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = [[cx + bw * 0.98, cy - bh * 0.7], [cx + bw * 0.92, cy + bh * 0.05], [cx + bw * 0.62, cy + bh * 0.66],
            [cx + bw * 0.1, cy + bh * 1.0], [cx - bw * 0.45, cy + bh * 0.86], [cx - bw * 0.82, cy + bh * 0.4],
            [cx - bw * 0.98, cy - bh * 0.15], [cx - bw * 0.78, cy - bh * 0.62], [cx - bw * 0.2, cy - bh * 0.82],
            [cx + bw * 0.45, cy - bh * 0.92]]
    part(r, J, "hips").poly(even(body, 3), "$body", smooth=True)
    r.poly(crescent(cx + bw * 0.02, cy + bh * 0.0, bw * 0.88, bh * 0.86, 25, 150, bh * 0.32), "$body.shade",
           smooth=True, stroke="none")
    part(r, J, "neck").poly(even(hackle_pts(P, J, PRO_HACKLE), 2), "$hackle", smooth=True)
    head = [[hx + hr * 0.96, hy - hr * 0.25], [hx + hr * 0.6, hy - hr * 0.86], [hx - hr * 0.2, hy - hr * 0.98],
            [hx - hr * 0.88, hy - hr * 0.5], [hx - hr * 0.95, hy + hr * 0.3], [hx - hr * 0.4, hy + hr * 0.9],
            [hx + hr * 0.5, hy + hr * 0.85], [hx + hr * 0.95, hy + hr * 0.35]]
    part(r, J, "head").poly(even(head, 2.5), "$hackle", smooth=True)
    r.poly(even(_at([(0.0, -0.3), (0.45, -0.5), (0.82, -0.1), (0.7, 0.5), (0.2, 0.6), (-0.05, 0.15)], hx, hy, hr, hr),
                2), "$comb", smooth=True)
    r.ellipse(hx - hr * 0.42, hy - hr * 0.55, hr * 0.32, hr * 0.12, "$hackle.light", rotate=-30, stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", stroke="none")
    r.circle(ex + hr * 0.04, ey - hr * 0.05, hr * 0.055, "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.15, ey], [ex, ey + hr * 0.07], [ex + hr * 0.15, ey]], "$eye", 1.6)
    r.draw()
    comb = [[-0.72, -0.5], [-0.8, -0.86], [-0.6, -1.12], [-0.42, -0.96], [-0.26, -1.34], [-0.04, -1.08],
            [0.14, -1.36], [0.32, -1.04], [0.54, -1.2], [0.64, -0.9], [0.8, -0.86], [0.7, -0.55]]
    part(r, J, "comb").poly(even(_at(comb, hx, hy, hr, hr), 1.8), "$comb", smooth=True)
    r.ellipse(hx - hr * 0.3, hy - hr * 1.02, hr * 0.22, hr * 0.07, "$comb.light", rotate=-30, stroke="none")
    wx, wy = J["wattle"]
    part(r, J, "wattle").poly(even([[wx - hr * 0.2, wy - hr * 0.1], [wx + hr * 0.2, wy - hr * 0.1],
                                    [wx + hr * 0.26, wy + hr * 0.5], [wx + hr * 0.04, wy + hr * 0.8],
                                    [wx - hr * 0.2, wy + hr * 0.5]], 1.8), "$comb", smooth=True)
    part(r, J, "jaw").poly(even(beak_pts(P, J, 0.24), 1.6), "$beak", smooth=True)
    tail = tail_at(P, J, PRO_TAIL)
    part(r, J, "tail_1").poly(even(tail, 2.5), "$tail", smooth=True)
    r.poly(even(tail_at(P, J, [(0.28, -0.6), (0.5, -0.88), (0.74, -0.9), (0.56, -0.8), (0.36, -0.56)]), 2),
           "$tail.light", smooth=True, stroke="none")
    r.poly(even(tail_at(P, J, [(-0.05, -0.05), (0.2, -0.15), (0.45, 0.0), (0.5, 0.16), (0.3, 0.22), (0.0, 0.24)]),
                2), "$tail.shade", smooth=True, stroke="none")
    part(r, J, "wing_l").poly(even(far_wing_pts(P, J), 2.5), "$wing.shade", smooth=True)
    part(r, J, "wing_tip_l")
    wing = [[0.52, -0.34], [0.4, -0.56], [0.1, -0.6], [-0.3, -0.48], [-0.66, -0.22], [-0.86, 0.04], [-0.62, 0.06],
            [-0.6, 0.16], [-0.38, 0.14], [-0.32, 0.26], [-0.1, 0.24], [-0.02, 0.34], [0.24, 0.3], [0.46, 0.1]]
    part(r, J, "wing_r").poly(even(_at(wing, cx, cy, bw, bh), 2.5), "$wing", smooth=True)
    r.ellipse(cx + bw * 0.12, cy - bh * 0.4, bw * 0.24, bh * 0.07, "$wing.light", rotate=-8, stroke="none")
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"_thigh_{s}"]
        part(r, J, f"leg_upper_{s}").poly(even(quad(x, y, x + 1, -P["leg"] + 5, 15, 9), 2), bd, smooth=True)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 4, x + 1, -2.5, 4.5, 3.5), lg)
        r.poly([[x - 1.5, -12], [x - 7, -14], [x - 1.5, -9]], lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        for ex2, ey2 in ((x + 15, -0.3), (x + 11, 0), (x + 6, 0), (x - 8, -0.3)):
            r.poly(quad(x + 1, -2, ex2, ey2 - 0.6, 2.6, 1.4), lg)
    spread(r, J, P, "fine", True)


COLOURS = {
    "rounded": {"body": "#ff7a2e", "hackle": "#f0b040", "wing": "#b8452a", "tail": "#2f8a5e", "comb": "#e8443a",
                "beak": "#ffd23f", "leg": "#ffc23f", "eye": "#2b2118", "line": "#5a2410"},
    "simple": {"body": "#ff7a2e", "hackle": "#ffbf3f", "wing": "#c0502e", "tail": "#2f8a5e", "comb": "#e8443a",
               "beak": "#ffd23f", "leg": "#ffc23f", "eye": "#2b2118", "line": "#8a3a12"},
    "professional": {"body": "#c9663a", "hackle": "#d9943a", "wing": "#8e3e26", "tail": "#2c5e4a", "comb": "#c94a3f",
                     "beak": "#e2b843", "leg": "#e2b843", "eye": "#262b33", "line": "#55281a"},
}
WHITE = {
    "rounded": {"body": "#fbf8f2", "hackle": "#fff3dc", "wing": "#ece6da", "tail": "#f2eee6", "line": "#6a5a48"},
    "simple": {"body": "#fbf8f2", "hackle": "#fff3dc", "wing": "#ece6da", "tail": "#f2eee6", "line": "#7a6a56"},
    "professional": {"body": "#f6f3ee", "hackle": "#f8efdc", "wing": "#e6e1d8", "tail": "#ece8e0", "line": "#6a5e50"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Rooster", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "white", colours=WHITE[style])
    r.data["gait"] = "walk"
    merge = ["leg_upper_r", "leg_upper_l", "wing_l", "neck"]
    if style != "professional":
        merge.append("wing_r")
    r.data["merge_outline"] = merge
    r.data["description"] = (f"{style.capitalize()} farmyard rooster, side view facing right: orange-red body, "
                             "golden hackles, red comb and wattle, big arching dark green sickle tail; waddles, "
                             "flaps, crows (state crow); colour white = a white leghorn.")
    return r


def build(style: str) -> Rig:
    import _faces
    r = _faces.add(_build_body(style), style)
    r.state("rest", {"neck": {"rotate": 0}, "head": {"rotate": 0}, "jaw": {"swap": "plain"}})
    r.state("crow", {"neck": {"rotate": -14}, "head": {"rotate": -26}, "jaw": {"swap": "open"}})
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "rooster"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"rooster-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
