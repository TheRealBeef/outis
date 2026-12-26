#!/usr/bin/env python3
"""The dove (1F54A) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bird.py. Shared: the bird skeleton (the same part ids, parents and z as bird / bat, so
every bird clip retargets), joint names, metadata, states; each style builds its own bodies.

White dove of peace, side view facing right: small round head on a full, puffed breast, a long rounded tail,
pale grey folded wing, short coral legs, coral beak. State "branch" = an olive sprig held in the beak (own part
"sprig" on the jaw, so it opens and shuts with the beak); "plain" = no sprig.

    python scripts/dev/assets/items/dove.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/dove.py --style simple --save  # check, and save when the self-check is clear
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, crescent, even, fillet  # noqa: E402

META = dict(id="dove", name="dove", emoji="1F54A FE0F", group="animals_nature", subgroup="animal-bird",
            tags=["dove", "bird", "animal", "peace", "pigeon", "white"], kind="creature", template="bird",
            plan="perching", drawn="side", main="body", tier=1, size_cm={"h": 20, "w": 30},
            aliases=["peace dove", "white dove"])

SKELETON = {
    "hips": (None, 0), "head": ("hips", 6), "eye_r": ("head", 9), "jaw": ("head", 8), "sprig": ("jaw", 10),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
STD = {k for k in SKELETON if k != "sprig"}
PROPS = {
    "rounded": {"leg": 16, "bw": 42, "bh": 29, "hr": 21, "hy": 0.3, "tail": 36, "beak": 10, "far": 6, "hip": -0.55},
    "simple": {"leg": 18, "bw": 44, "bh": 28, "hr": 21, "hy": 0.25, "tail": 30, "beak": 11, "far": 6, "hip": -0.55},
    "professional": {"leg": 17, "bw": 55, "bh": 30, "hr": 18, "hy": 0.15, "tail": 42, "beak": 11, "far": 5,
                     "hip": -0.6},
}
NONE = {"stroke": "none"}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, hr = P["leg"], P["bw"], P["bh"], P["hr"]
    cy = -(leg + bh)
    hc = (bw * 0.64, cy - bh - hr * P["hy"])
    J = {"hips": (0, cy), "head": (bw * 0.52, cy - bh * 0.72), "_c": (0, cy), "_hc": hc,
         "eye_r": (hc[0] + hr * 0.28, hc[1] - hr * 0.1), "jaw": (hc[0] + hr * 0.84, hc[1] + hr * 0.06),
         "tail_1": (-bw * 0.76, cy - bh * 0.12)}
    J["sprig"] = J["jaw"]
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (bw * 0.36 + dx, cy - bh * 0.6)
        J[f"wing_tip_{s}"] = (-bw * 0.45 + dx, cy - bh * 0.05)
        lx = bw * 0.1 + dx
        J[f"leg_upper_{s}"] = (lx, cy + bh * P["hip"])
        J[f"_thigh_{s}"] = (lx, cy + bh * 0.6)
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


def soft(pts, rad=40, step=2.5):
    """Smooth-poly points from coarse corners: every corner filleted (capped at 45% of its edges), then evenly
    resampled (even() alone keeps the straight edges between coarse corners)."""
    return even(fillet(pts, rad, n=6), step)


def _at(pts, cx, cy, sx, sy):
    return [[cx + x * sx, cy + y * sy] for x, y in pts]


def far_wing_pts(P, J):
    """The far wing: a blade inside the body outline at rest (hidden), it shows when flap / fly lift the wings."""
    bw, bh = P["bw"], P["bh"]
    cy, dx = J["_c"][1], -P["far"]
    pts = [[0.42, -0.6], [0.12, -0.72], [-0.3, -0.66], [-0.62, -0.3], [-0.5, -0.22], [-0.3, -0.26],
           [-0.1, -0.2], [0.3, -0.36]]
    return [[x * bw + dx, cy + y * bh] for x, y in pts]


def spread_wing(P, J, s, kind, notch="cut"):
    """A spread wing from the shoulder: "open" = raised above the back (upstroke), "down" = swept below the body
    (downstroke). A long blade, round leading edge in front, feather lobes / notches on the trailing edge."""
    bw, bh = P["bw"], P["bh"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = {"open": -112 if far else -122, "down": 100 if far else 108}[kind]
    if notch == "scallop" and kind == "open":
        ang = -140 if far else -104
    ang = math.radians(ang)
    ln, wd = bw * (1.45 if kind == "open" else 1.4), bh * (1.0 if notch != "finger" else 1.35)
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
    elif notch == "cut":
        trail = [(0.86, -0.32), (0.76, -0.14), (0.64, -0.42), (0.52, -0.2), (0.38, -0.44), (0.24, -0.24),
                 (0.06, -0.36)]
    else:
        trail = [(0.9, -0.26), (0.84, -0.14), (0.76, -0.36), (0.68, -0.2), (0.58, -0.42), (0.48, -0.26),
                 (0.36, -0.44), (0.22, -0.3), (0.06, -0.36)]
    return [[sx + ux * a * ln + nx * b * wd * lead, sy + uy * a * ln + ny * b * wd * lead] for a, b in rows + trail]


def spread(r, J, P, notch, smooth, near="$wing", far="$wing.shade"):
    """The open / down drawings of both wings, empty tips while spread (the blade holds the primaries)."""
    for s, fill in (("l", far), ("r", near)):
        for kind in ("open", "down"):
            pts = spread_wing(P, J, s, kind, notch)
            _sel(r, f"wing_{s}").draw(kind).poly(soft(pts, 6, 2) if smooth else pts, fill, smooth=smooth)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def beak_pts(P, J):
    """A short slim dove's beak, tip turned down a little."""
    hx, hy = J["_hc"]
    hr, b = P["hr"], P["beak"]
    x0 = hx + hr * 0.8
    return [[x0 - 1, hy - hr * 0.22], [x0 + b * 0.5, hy - hr * 0.1], [x0 + b, hy + hr * 0.08],
            [x0 + b * 0.9, hy + hr * 0.2], [x0 + b * 0.4, hy + hr * 0.18], [x0 - 1, hy + hr * 0.24]]


def sprig_pts(P, J):
    """The olive sprig's stem (centre line, beak middle forward and down) and its leaves (centre, length, angle)."""
    hx, hy = J["_hc"]
    hr, b = P["hr"], P["beak"]
    x0, y0 = hx + hr * 0.8 + b * 0.35, hy + hr * 0.05
    k = hr / 20
    stem = [(x0 - 3 * k, y0 - 1 * k), (x0 + 30 * k, y0 + 22 * k)]
    leaves = [(0.32, 1, 40), (0.52, -1, -20), (0.72, 1, 70), (0.98, 0, 40)]
    out = []
    for t, side, ang in leaves:
        sx = stem[0][0] + (stem[1][0] - stem[0][0]) * t
        sy = stem[0][1] + (stem[1][1] - stem[0][1]) * t
        a = math.radians(ang)
        L = 11 * k
        out.append((sx + math.cos(a) * L * 0.45 * (1 if side >= 0 else 1), sy + math.sin(a) * L * 0.45, L, ang))
    return stem, out, k


def leaf_pts(cx, cy, L, ang, w=0.36, n=10):
    """A pointed olive leaf (lens) along angle ang, length L."""
    a = math.radians(ang)
    ux, uy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    pts = []
    for i in range(n + 1):
        t = -1 + 2 * i / n
        h = w * L / 2 * (1 - t * t) ** 0.8
        pts.append([cx + ux * t * L / 2 + nx * h, cy + uy * t * L / 2 + ny * h])
    for i in range(n - 1, 0, -1):
        t = -1 + 2 * i / n
        h = w * L / 2 * (1 - t * t) ** 0.8
        pts.append([cx + ux * t * L / 2 - nx * h, cy + uy * t * L / 2 - ny * h])
    return pts


def sprig(r, J, P, smooth, stem_w):
    """State-only part: empty at rest, the olive sprig in the "olive" drawing (stem + leaves, one green)."""
    stem, leaves, k = sprig_pts(P, J)
    part(r, J, "sprig").draw("olive")
    (ax, ay), (bx, by) = stem
    r.poly(quad(ax, ay, bx, by, stem_w, stem_w * 0.6), "$leaf.shade")
    for cx, cy, L, ang in leaves:
        pts = leaf_pts(cx, cy, L, ang)
        r.poly(pts, "$leaf", smooth=smooth) if smooth else r.poly(pts[::2] + [pts[-1]], "$leaf")
    r.draw()


def draw_rounded(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx - bw * 0.08, cy, bw * 0.92, bh, "$body")
    r.ellipse(cx + bw * 0.42, cy - bh * 0.12, bw * 0.56, bh * 0.86, "$body")
    part(r, J, "head").circle(hx, hy, hr, "$body")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.15, hr * 0.19, "$eye", stroke="none")
    r.circle(ex + hr * 0.06, ey - hr * 0.08, max(2.5, hr * 0.07), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.12], [ex + hr * 0.18, ey]], "$eye", 2.8)
    r.draw()
    part(r, J, "jaw").poly(soft(beak_pts(P, J), 3, 1.5), "$beak", smooth=True)
    tx, ty = J["tail_1"]
    t = P["tail"]
    tail = [[tx + 8, ty - bh * 0.34], [tx - t * 0.6, ty - bh * 0.26], [tx - t * 1.04, ty - bh * 0.16],
            [tx - t * 1.04, ty + bh * 0.04], [tx - t * 0.6, ty + bh * 0.12], [tx + 8, ty + bh * 0.34]]
    part(r, J, "tail_1").poly(soft(tail, 8, 2.5), "$wing", smooth=True)
    part(r, J, "wing_l").poly(soft(far_wing_pts(P, J), 8), "$wing.shade", smooth=True)
    part(r, J, "wing_tip_l")
    wing = [[0.42, -0.52], [0.12, -0.72], [-0.4, -0.6], [-0.95, -0.28], [-1.12, -0.12], [-0.7, 0.12],
            [-0.2, 0.3], [0.25, 0.24], [0.45, -0.1]]
    part(r, J, "wing_r").poly(soft(_at(wing, cx, cy, bw, bh), 14), "$wing", smooth=True, **NONE)
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"_thigh_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, y - 6], [x + 1, -P["leg"] + 1], 7.5, 6, bd)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y - 2], [x + 1, -5], 4.2, 3.8, lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 4, -4, 8, 4, lg)
    sprig(r, J, P, True, 3.6)
    spread(r, J, P, "scallop", True)


SIMPLE_BODY = [(0.62, -0.9), (0.94, -0.52), (1.04, 0.02), (0.82, 0.6), (0.3, 0.96), (-0.35, 0.9), (-0.78, 0.5),
               (-1.0, 0.04), (-0.92, -0.32), (-0.5, -0.74), (0.05, -0.92)]
SIMPLE_HEAD = [(0.98, -0.1), (0.66, -0.76), (0.0, -1.0), (-0.66, -0.76), (-0.98, -0.1), (-0.74, 0.62),
               (0.0, 0.96), (0.72, 0.66)]
SIMPLE_WING = [(0.42, -0.56), (0.08, -0.74), (-0.5, -0.56), (-1.12, -0.16), (-0.6, 0.18), (0.08, 0.3),
               (0.42, 0.02)]


def draw_simple(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _at(SIMPLE_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(body, "$body")
    _, dark = chord_split(body, [cx - bw * 0.6, cy + bh * 1.2], [cx + bw * 1.2, cy + bh * 0.1], least=4)
    if dark:
        r.poly(dark, "$body.shade", **NONE)
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$body")
    _, dark = chord_split(head, [hx - hr * 0.6, hy + hr * 1.1], [hx + hr * 1.2, hy + hr * 0.2], least=4)
    if dark:
        r.poly(dark, "$body.shade", **NONE)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", **NONE)
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    part(r, J, "jaw").poly(beak_pts(P, J), "$beak")
    tx, ty = J["tail_1"]
    t = P["tail"]
    tail = [[tx + 8, ty - bh * 0.3], [tx - t * 0.6, ty - bh * 0.34], [tx - t * 1.04, ty - bh * 0.26],
            [tx - t * 1.04, ty + bh * 0.08], [tx - t * 0.6, ty + bh * 0.2], [tx + 8, ty + bh * 0.3]]
    part(r, J, "tail_1").poly(tail, "$wing")
    part(r, J, "wing_l").poly(far_wing_pts(P, J), "$wing.shade")
    part(r, J, "wing_tip_l")
    part(r, J, "wing_r").poly(_at(SIMPLE_WING, cx, cy, bw, bh), "$wing", **NONE)
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"_thigh_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y - 6, x + 1, -P["leg"] + 3, 14, 9), bd)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 2, x + 1, -3, 6, 5), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 5, 0], [x - 4, -5], [x + 7, -5.5], [x + 12, 0]], lg)
    sprig(r, J, P, False, 3.2)
    spread(r, J, P, "cut", False)


PRO_BODY = [(0.7, -0.86), (0.95, -0.5), (1.05, -0.05), (0.92, 0.45), (0.55, 0.82), (0.0, 0.98), (-0.48, 0.8),
            (-0.82, 0.38), (-0.98, 0.02), (-0.9, -0.3), (-0.5, -0.7), (0.1, -0.94)]
PRO_HEAD = [(1.0, 0.05), (0.82, -0.58), (0.25, -0.98), (-0.45, -0.88), (-0.95, -0.35), (-1.0, 0.35),
            (-0.6, 0.95), (0.3, 0.95), (0.85, 0.55)]
PRO_WING = [(0.48, -0.5), (0.32, -0.84), (-0.1, -0.93), (-0.55, -0.72), (-0.98, -0.2), (-0.72, -0.06),
            (-0.66, 0.04), (-0.44, 0.04), (-0.38, 0.16), (-0.14, 0.14), (-0.06, 0.28), (0.22, 0.24), (0.44, 0.04)]
PRO_TIP = [(-0.55, -0.42), (-0.98, -0.2), (-1.28, -0.04), (-0.98, 0.06), (-0.55, 0.02)]


def draw_professional(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").poly(soft(_at(PRO_BODY, cx, cy, bw, bh)), "$body", smooth=True)
    # white main: the underside shade is the light shade tone (one hard crescent), never a grey band
    r.poly(crescent(cx + bw * 0.02, cy + bh * 0.02, bw * 0.9, bh * 0.88, 20, 150, bh * 0.28), "$body.shade",
           **NONE)
    part(r, J, "head").poly(soft(_at(PRO_HEAD, hx, hy, hr, hr), 20, 2), "$body", smooth=True)
    r.ellipse(hx - hr * 0.3, hy - hr * 0.58, hr * 0.36, hr * 0.13, "$body.light", rotate=-26, **NONE)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.12, hr * 0.15, "$eye", **NONE)
    r.circle(ex + hr * 0.04, ey - hr * 0.05, hr * 0.05, "#ffffff", **NONE)
    r.draw("closed").line([[ex - hr * 0.15, ey], [ex, ey + hr * 0.07], [ex + hr * 0.15, ey]], "$eye", 1.6)
    r.draw()
    part(r, J, "jaw").poly(soft(beak_pts(P, J), 3, 1.2), "$beak", smooth=True)
    bx = hx + hr * 0.8
    r.ellipse(bx + 2.2, hy - hr * 0.12, 2.6, 1.6, "$cere", **NONE)
    tx, ty = J["tail_1"]
    t = P["tail"]
    tail = [[tx + 8, ty - bh * 0.32], [tx - t * 0.55, ty - bh * 0.22], [tx - t * 1.0, ty - bh * 0.12],
            [tx - t * 1.04, ty + bh * 0.02], [tx - t * 0.96, ty + bh * 0.1], [tx - t * 0.5, ty + bh * 0.16],
            [tx + 8, ty + bh * 0.32]]
    part(r, J, "tail_1").poly(soft(tail, 8, 2), "$body", smooth=True)
    r.poly(soft([[tx - t * 0.2, ty + bh * 0.06], [tx - t * 0.94, ty + bh * 0.03], [tx - t * 0.9, ty + bh * 0.08],
                 [tx - t * 0.5, ty + bh * 0.12], [tx - t * 0.2, ty + bh * 0.16]], 4, 1.5), "$body.shade",
           smooth=True, **NONE)
    part(r, J, "wing_l").poly(soft(far_wing_pts(P, J), 8), "$wing.shade", smooth=True)
    part(r, J, "wing_tip_l")
    part(r, J, "wing_r").poly(soft(_at(PRO_WING, cx, cy, bw, bh), 5, 2), "$wing", smooth=True)
    r.poly(soft(_at([(0.3, -0.06), (-0.1, 0.0), (-0.5, -0.12), (-0.62, -0.02), (-0.38, 0.1), (0.02, 0.14),
                     (0.3, 0.12)], cx, cy, bw, bh), 8, 2), "$wing.shade", smooth=True, **NONE)
    part(r, J, "wing_tip_r").poly(soft(_at(PRO_TIP, cx, cy, bw, bh), 6, 2), "$tip", smooth=True)
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"_thigh_{s}"]
        part(r, J, f"leg_upper_{s}").poly(soft(quad(x, y - 6, x + 1, -P["leg"] + 4, 15, 8), 4, 2), bd, smooth=True)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 2, x + 1, -2, 3.6, 3), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        for ex2, ey2 in ((x + 12, -0.4), (x + 8, 0), (x + 4.5, 0), (x - 6, 0)):
            r.poly(quad(x + 1, -1.6, ex2, ey2 - 0.6, 2.2, 1.3), lg)
    sprig(r, J, P, True, 2.4)
    spread(r, J, P, "finger", True)


COLOURS = {
    "rounded": {"body": "#fbfcff", "wing": "#dde4ee", "beak": "#ff8f7a", "leg": "#ff8fa3", "eye": "#2b2118",
                "leaf": "#5cc46a", "line": "#2c3644"},
    "simple": {"body": "#fbfcff", "wing": "#dde4ee", "beak": "#ff8f7a", "leg": "#ff8fa3", "eye": "#2b2118",
               "leaf": "#5cc46a", "line": "#55606e"},
    "professional": {"body": "#f4f6f9", "wing": "#e4e8ee", "tip": "#b4bcc7", "beak": "#d98a86", "cere": "#f8efdc",
                     "leg": "#d9737a", "eye": "#262b33", "leaf": "#4e9a58", "line": "#4a5260"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Dove", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("plain", {"sprig": {"swap": "plain"}})
    r.state("branch", {"sprig": {"swap": "olive"}})
    r.data["gait"] = "hop"
    merge = ["leg_upper_r", "leg_upper_l", "wing_l"]
    r.data["merge_outline"] = merge + (["wing_r"] if style != "professional" else [])
    r.data["description"] = (f"{style.capitalize()} white dove of peace, side view facing right: small round head, "
                             "full breast, long rounded tail, pale grey wing, coral beak and legs; hops, flaps, flies; "
                             "state branch = an olive sprig in the beak.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "dove"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"dove-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
