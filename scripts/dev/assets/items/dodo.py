#!/usr/bin/env python3
"""The dodo (1F9A4) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/chicken.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared;
every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional contours).

    python scripts/dev/assets/items/dodo.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/dodo.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan waddling (a heavy flightless bird): a plump blue-grey dodo standing on stout yellow legs, side
view facing right. Big pear body, thick neck to a big head with a long hooked beak (the jaw: pale yellow-green, a
darker horn hook at the tip), bare pale skin round the eye, a white curly tail tuft raised at the rump (tail_1, its
far half tail_far), tiny stubby wings. Wings "open" / "down" = short stubby spread wings (it flaps, never flies far).
States rest / peck (neck and head bent down forward).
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

from outis_anim import Rig, chord_split, clip, crescent, even, split_pieces  # noqa: E402

META = dict(id="dodo", name="dodo", emoji="1F9A4", group="animals_nature", subgroup="animal-bird",
            tags=["dodo", "bird", "animal", "extinct", "flightless", "mauritius"], kind="creature", template="bird",
            plan="waddling", drawn="side", main="body", tier=2, size_cm={"h": 75})

SKELETON = {
    "hips": (None, 0), "neck": ("hips", 4), "head": ("neck", 6),
    "eye_r": ("head", 9), "jaw": ("head", 8),
    "tail_1": ("hips", -6), "tail_far": ("tail_1", -7),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
STD = {k for k in SKELETON if k != "tail_far"}
PROPS = {
    "rounded": {"leg": 22, "bw": 44, "bh": 36, "hr": 25, "neck": 4, "tail": 20, "beak": 32, "far": 11, "hip": -0.3,
                "leg_w": 5.6},
    "simple": {"leg": 22, "bw": 46, "bh": 35, "hr": 23, "neck": 6, "tail": 22, "beak": 34, "far": 10, "hip": -0.3,
               "leg_w": 8},
    "professional": {"leg": 25, "bw": 52, "bh": 38, "hr": 19, "neck": 12, "tail": 24, "beak": 36, "far": 10,
                     "hip": -0.4, "leg_w": 7.5},
}
NONE = {"stroke": "none"}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, hr = P["leg"], P["bw"], P["bh"], P["hr"]
    cy = -(leg + bh)
    hc = (bw * 0.7, cy - bh * 0.78 - P["neck"])
    J = {"hips": (0, cy), "_c": (0, cy), "_hc": hc,
         "neck": (bw * 0.5, cy - bh * 0.4), "head": (hc[0] - hr * 0.2, hc[1] + hr * 0.75),
         "eye_r": (hc[0] + hr * 0.2, hc[1] - hr * 0.2), "jaw": (hc[0] + hr * 0.7, hc[1] + hr * 0.05),
         "tail_1": (-bw * 0.8, cy - bh * 0.45), "tail_far": (-bw * 0.8, cy - bh * 0.45)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (bw * 0.3 + dx, cy - bh * 0.3)
        J[f"wing_tip_{s}"] = (-bw * 0.2 + dx, cy + bh * 0.1)
        lx = bw * 0.05 + dx
        J[f"leg_upper_{s}"] = (lx, cy + bh * P["hip"])
        J[f"leg_lower_{s}"] = (lx + 1, -leg * 0.7)
        J[f"foot_{s}"] = (lx + 2, -3)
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
    """Evenly spaced control points for a smooth poly, coarse enough that the curve rounds the corners."""
    per = sum(math.dist(a, b) for a, b in zip(pts, pts[1:] + pts[:1]))
    return even(pts, per / n)


def _at(pts, cx, cy, sx, sy):
    return [[cx + x * sx, cy + y * sy] for x, y in pts]


def spread_wing(P, J, s, kind, notch="scallop"):
    """A spread wing from the shoulder: "open" = raised above the back (upstroke), "down" = below the body
    (downstroke). A dodo's wing is a short stubby blade: round leading edge, a few soft feather lobes."""
    bw, bh = P["bw"], P["bh"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = math.radians({"open": -140 if far else -112, "down": 112 if far else 100}[kind])
    ln, wd = bw * 0.78, bh * 0.75
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    lead = 1 if kind == "open" else -1
    if nx * lead < 0:
        lead = -lead
    rows = [(-0.1, 0.32), (0.25, 0.52), (0.62, 0.42), (0.92, 0.16), (1.0, -0.05)]
    trail = []
    if notch == "cut":
        trail = [(0.84, -0.36), (0.66, -0.2), (0.48, -0.44), (0.3, -0.24), (0.06, -0.4)]
    else:
        for a0, a1, depth in ((0.96, 0.52, 0.42), (0.52, 0.04, 0.34)):
            for i in range(1, 9):
                t = i / 8
                a = a0 + (a1 - a0) * t
                base = -0.16 - 0.14 * (0.96 - a) / 0.9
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
    """The far wing: a small blade inside the body outline (hidden at rest), it rises above the back in flap / fly."""
    bw, bh = P["bw"], P["bh"]
    cy, dx = J["_c"][1], -P["far"]
    pts = [[0.36, -0.5], [0.1, -0.62], [-0.24, -0.56], [-0.42, -0.3], [-0.26, -0.12], [0.06, -0.12], [0.3, -0.28]]
    pts = [[x * bw + dx, cy + y * bh] for x, y in pts]
    return even(pts, 2.5) if smooth else pts


def beak_points(hx, hy, hr, L, base):
    """The hooked beak outline (side view) from the face: a deep base, a straight-ish top running out to a hook
    that bends down past the lower edge. base = the beak's x where it leaves the head. Shared by no style: each style
    passes the result through its own smoothing / faceting."""
    bx = base
    return [[bx - 2, hy - hr * 0.5], [bx + L * 0.3, hy - hr * 0.56], [bx + L * 0.62, hy - hr * 0.5],
            [bx + L * 0.85, hy - hr * 0.32], [bx + L * 0.98, hy - hr * 0.02], [bx + L, hy + hr * 0.3],
            [bx + L * 0.92, hy + hr * 0.64], [bx + L * 0.84, hy + hr * 0.5], [bx + L * 0.8, hy + hr * 0.3],
            [bx + L * 0.6, hy + hr * 0.26], [bx + L * 0.3, hy + hr * 0.36], [bx - 2, hy + hr * 0.5]]


def hook_tip(beak, x0):
    """The darker horn hook: the beak's front cut by x >= x0 (shares its rim)."""
    win = [[x0, -1000], [x0 + 400, -1000], [x0 + 400, 1000], [x0, 1000]]
    return [pc for pc in split_pieces(clip(beak, win)) if len(pc) >= 3]


def draw_rounded(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx, cy, bw, bh, "$body")
    r.ellipse(cx - bw * 0.3, cy + bh * 0.08, bw * 0.72, bh * 0.92, "$body")
    nx, ny = J["neck"]
    part(r, J, "neck").capsule([nx - 4, ny + 6], [hx - hr * 0.2, hy + hr * 0.3], hr * 0.74, hr * 0.7, "$body")
    part(r, J, "head").circle(hx, hy, hr, "$body")
    r.ellipse(hx + hr * 0.18, hy - hr * 0.12, hr * 0.5, hr * 0.42, "$skin", **NONE)
    L = P["beak"]
    beak = even(beak_points(hx, hy, hr, L, hx + hr * 0.62), 2.5)
    part(r, J, "jaw").poly(beak, "$beak", smooth=True)
    for pc in hook_tip(beak, hx + hr * 0.62 + L * 0.7):
        r.poly(pc, "$tip", **NONE)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.14, hr * 0.18, "$eye", **NONE)
    r.circle(ex + hr * 0.06, ey - hr * 0.08, max(2.4, hr * 0.07), "#ffffff", **NONE)
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.1], [ex + hr * 0.18, ey]], "$eye", 2.8)
    r.draw()
    tx, ty = J["tail_1"]
    t = P["tail"]
    part(r, J, "tail_1").ellipse(tx - t * 0.2, ty - t * 0.3, t * 0.62, t * 0.5, "$tail", rotate=-30)
    r.circle(tx - t * 0.05, ty - t * 0.82, t * 0.36, "$tail")
    part(r, J, "tail_far").ellipse(tx - t * 0.62, ty - t * 0.1, t * 0.42, t * 0.34, "$tail.shade", rotate=-20)
    part(r, J, "wing_l").poly(far_wing(P, J, True), "$body.shade", smooth=True)
    part(r, J, "wing_tip_l")
    sx, sy = J["wing_r"]
    leaf = [[sx + 4, sy - 2], [sx - bw * 0.2, sy - bh * 0.16], [sx - bw * 0.5, sy + bh * 0.04],
            [sx - bw * 0.68, sy + bh * 0.44], [sx - bw * 0.4, sy + bh * 0.42], [sx - bw * 0.08, sy + bh * 0.32],
            [sx + 6, sy + bh * 0.12]]
    part(r, J, "wing_r").poly(even(leaf, 2.5), "$wing", smooth=True)
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        fill, lg = ("$body.shade", "$leg.shade") if s == "l" else ("$body", "$leg")
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").ellipse(x, -P["leg"] - 2, bw * 0.26, bh * 0.34, fill)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y - 4], [x + 1, -4], P["leg_w"], P["leg_w"] * 0.9, lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 4, -4, 10, 4, lg)
    spread(r, J, P, "scallop", True, near="$wing")


SIMPLE_BODY = [(0.96, -0.42), (0.62, -0.82), (0.0, -0.9), (-0.6, -0.86), (-1.0, -0.5), (-1.04, 0.16),
               (-0.76, 0.72), (-0.2, 1.0), (0.46, 0.92), (0.9, 0.42)]
SIMPLE_HEAD = [(0.96, -0.16), (0.6, -0.8), (-0.12, -1.0), (-0.78, -0.64), (-0.98, 0.1), (-0.56, 0.84),
               (0.3, 0.95), (0.92, 0.46)]
SIMPLE_WING = [(0.3, -0.36), (-0.12, -0.42), (-0.5, -0.2), (-0.56, 0.12), (-0.24, 0.3), (0.16, 0.24)]
SIMPLE_TUFT = [(0.3, 0.4), (-0.4, 0.3), (-0.9, -0.05), (-0.62, -0.32), (-0.7, -0.78), (-0.26, -0.62),
               (-0.1, -1.08), (0.28, -0.72), (0.5, -0.2)]


def draw_simple(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _at(SIMPLE_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(body, "$body")
    _, dark = chord_split(body, [cx - bw * 0.8, cy + bh * 1.1], [cx + bw * 1.05, cy + bh * 0.05], least=4)
    if dark:
        r.poly(dark, "$body.shade", **NONE)
    nx, ny = J["neck"]
    part(r, J, "neck").poly([[nx - hr * 0.7, ny + 8], [hx - hr * 0.72, hy + hr * 0.1], [hx + hr * 0.45, hy + hr * 0.5],
                             [nx + hr * 0.8, ny + 10]], "$body")
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$body")
    _, dark = chord_split(head, [hx - hr * 0.7, hy + hr * 0.95], [hx + hr * 1.1, hy + hr * 0.5], least=4)
    if dark:
        r.poly(dark, "$body.shade", **NONE)
    r.poly(_at([(0.6, -0.5), (0.2, -0.62), (-0.24, -0.4), (-0.24, 0.1), (0.16, 0.3), (0.6, 0.16)], hx, hy, hr, hr),
           "$skin", **NONE)
    L = P["beak"]
    b = beak_points(hx, hy, hr, L, hx + hr * 0.7)
    beak = [b[0], b[1], b[3], b[4], b[5], b[6], b[8], b[11]]
    part(r, J, "jaw").poly(beak, "$beak")
    for pc in hook_tip(beak, hx + hr * 0.7 + L * 0.7):
        r.poly(pc, "$tip", **NONE)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", **NONE)
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    tx, ty = J["tail_1"]
    t = P["tail"]
    part(r, J, "tail_1").poly(_at(SIMPLE_TUFT, tx, ty, t, t), "$tail")
    part(r, J, "tail_far").poly([[tx, ty + 4], [tx - t * 0.9, ty + t * 0.1], [tx - t * 1.1, ty - t * 0.36],
                                 [tx - t * 0.4, ty - t * 0.2]], "$tail.shade")
    part(r, J, "wing_l").poly(far_wing(P, J, False), "$body.shade")
    part(r, J, "wing_tip_l")
    sx, sy = J["wing_r"]
    part(r, J, "wing_r").poly(_at(SIMPLE_WING, sx - bw * 0.2, sy + bh * 0.26, bw, bh), "$wing", **NONE)
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        fill, lg = ("$body.shade", "$leg.shade") if s == "l" else ("$body", "$leg")
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, -P["leg"] - bh * 0.4, x + 1, -P["leg"] * 0.6, bw * 0.42,
                                               bw * 0.22), fill)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 3, x + 1, -3, P["leg_w"], P["leg_w"] * 0.85), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 6, 0], [x - 5, -6], [x + 8, -6], [x + 16, -1], [x + 15, 0]], lg)
    spread(r, J, P, "cut", False, near="$wing")


def draw_professional(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _at([(0.98, -0.38), (0.78, -0.78), (0.35, -0.92), (-0.2, -0.88), (-0.66, -0.78), (-0.98, -0.42),
                (-1.04, 0.12), (-0.82, 0.62), (-0.35, 0.96), (0.25, 1.0), (0.7, 0.74), (0.96, 0.2)],
               cx, cy, bw, bh)
    part(r, J, "hips").poly(soft(body), "$body", smooth=True)
    r.poly(crescent(cx + bw * 0.02, cy + bh * 0.02, bw * 0.92, bh * 0.92, 25, 140, bh * 0.28), "$body.shade",
           **NONE)
    nx, ny = J["neck"]
    neck = [[nx - hr * 1.0, ny + 8], [hx - hr * 1.0, hy + hr * 0.3], [hx - hr * 0.4, hy - hr * 0.2],
            [hx + hr * 0.6, hy + hr * 0.5], [nx + hr * 1.4, ny + 4], [nx + hr * 1.1, ny + 16]]
    part(r, J, "neck").poly(soft(neck), "$body", smooth=True)
    head = [[hx + hr * 0.95, hy - hr * 0.2], [hx + hr * 0.6, hy - hr * 0.82], [hx - hr * 0.1, hy - hr * 1.0],
            [hx - hr * 0.8, hy - hr * 0.62], [hx - hr * 1.0, hy + hr * 0.15], [hx - hr * 0.5, hy + hr * 0.92],
            [hx + hr * 0.5, hy + hr * 0.86]]
    part(r, J, "head").poly(soft(head), "$body", smooth=True)
    r.poly(soft([[hx + hr * 0.72, hy - hr * 0.5], [hx + hr * 0.2, hy - hr * 0.66], [hx - hr * 0.34, hy - hr * 0.34],
                 [hx - hr * 0.3, hy + hr * 0.16], [hx + hr * 0.2, hy + hr * 0.36], [hx + hr * 0.74, hy + hr * 0.2]],
                16), "$skin", smooth=True, **NONE)
    r.ellipse(hx - hr * 0.5, hy - hr * 0.62, hr * 0.3, hr * 0.1, "$body.light", rotate=-35, **NONE)
    L = P["beak"]
    beak = soft(beak_points(hx, hy, hr, L, hx + hr * 0.78), 30)
    part(r, J, "jaw").poly(beak, "$beak", smooth=True)
    for pc in hook_tip(beak, hx + hr * 0.78 + L * 0.72):
        r.poly(pc, "$tip", **NONE)
    r.ellipse(hx + hr * 0.78 + L * 0.42, hy - hr * 0.3, L * 0.22, hr * 0.06, "$beak.light", rotate=4, **NONE)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.15, "$eye", **NONE)
    r.circle(ex + hr * 0.05, ey - hr * 0.05, hr * 0.05, "#ffffff", **NONE)
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 1.6)
    r.draw()
    tx, ty = J["tail_1"]
    t = P["tail"]
    tuft = [[tx + 8, ty + 10], [tx - t * 0.4, ty + t * 0.12], [tx - t * 0.8, ty - t * 0.2],
            [tx - t * 0.98, ty - t * 0.6], [tx - t * 0.74, ty - t * 0.62], [tx - t * 0.62, ty - t * 0.98],
            [tx - t * 0.3, ty - t * 0.78], [tx - t * 0.08, ty - t * 1.14], [tx + t * 0.2, ty - t * 0.8],
            [tx + t * 0.4, ty - t * 0.24], [tx + 12, ty + 4]]
    part(r, J, "tail_1").poly(soft(tuft, 30), "$tail", smooth=True)
    r.poly(even([[tx - t * 0.2, ty - t * 0.1], [tx - t * 0.6, ty - t * 0.3], [tx - t * 0.36, ty - t * 0.5],
                 [tx - t * 0.02, ty - t * 0.24]], 2), "$tail.shade", smooth=True, **NONE)
    part(r, J, "tail_far").poly(soft([[tx + 2, ty + 4], [tx - t * 0.5, ty - t * 0.2], [tx - t * 1.1, ty - t * 0.4],
                                      [tx - t * 0.6, ty - t * 0.62], [tx - t * 0.1, ty - t * 0.4]], 14),
                                "$tail.shade", smooth=True)
    part(r, J, "wing_l").poly(far_wing(P, J, True), "$body.shade", smooth=True)
    part(r, J, "wing_tip_l")
    sx, sy = J["wing_r"]
    wing = [[sx + 4, sy - 2], [sx - bw * 0.18, sy - bh * 0.16], [sx - bw * 0.46, sy - bh * 0.02],
            [sx - bw * 0.66, sy + bh * 0.4], [sx - bw * 0.5, sy + bh * 0.38], [sx - bw * 0.42, sy + bh * 0.48],
            [sx - bw * 0.14, sy + bh * 0.36], [sx + 6, sy + bh * 0.14]]
    part(r, J, "wing_r").poly(soft(wing), "$wing", smooth=True)
    r.poly(soft([[sx - bw * 0.1, sy + bh * 0.06], [sx - bw * 0.44, sy + bh * 0.14], [sx - bw * 0.5, sy + bh * 0.24],
                 [sx - bw * 0.14, sy + bh * 0.18]], 12), "$wing.shade", smooth=True, **NONE)
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        fill, lg = ("$body.shade", "$leg.shade") if s == "l" else ("$body", "$leg")
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(even(quad(x, -P["leg"] - bh * 0.3, x + 2, -P["leg"] * 0.62, bw * 0.32,
                                                    bw * 0.16), 2.5), fill, smooth=True)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 3, x + 1, -2.5, P["leg_w"], P["leg_w"] * 0.8), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        for ex2, ey2 in ((x + 15, -0.6), (x + 11, 0), (x + 6, 0), (x - 7, -0.4)):
            r.poly(quad(x, -2.4, ex2, ey2 - 0.9, 3.4, 2.0), lg)
    spread(r, J, P, "scallop", True, near="$wing")


COLOURS = {
    "rounded": {"body": "#8d9bb4", "wing": "#b4bfd2", "skin": "#c9d2e0", "beak": "#e6dc6a", "tip": "#b8963e",
                "tail": "#fbf8f0", "leg": "#ffd23f", "eye": "#2b2118", "line": "#283041"},
    "simple": {"body": "#8d9bb4", "wing": "#adb8cc", "skin": "#c6cfdd", "beak": "#e2d870", "tip": "#b8963e",
               "tail": "#fbf8f0", "leg": "#ffd23f", "eye": "#2b2118", "line": "#4a5468"},
    "professional": {"body": "#8b929e", "wing": "#a3aab4", "skin": "#c3c8cf", "beak": "#d8cf86",
                     "tip": "#9c7f48", "tail": "#f4f1ea", "leg": "#e2b843", "eye": "#262b33", "line": "#3c424c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Dodo", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("rest", {"neck": {"rotate": 0}, "head": {"rotate": 0}})
    r.state("peck", {"neck": {"rotate": 50}, "head": {"rotate": 28}})
    r.data["gait"] = "walk"
    merge = ["neck", "leg_upper_r", "leg_upper_l", "wing_l"]
    if style == "simple":
        merge.append("wing_r")
    r.data["merge_outline"] = merge
    r.data["description"] = (f"{style.capitalize()} dodo, side view facing right: plump blue-grey body, big head with "
                             "a long hooked yellow-green beak, white curly tail tuft, stout yellow legs; waddles, "
                             "pecks (state peck), flaps its stubby wings.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1", "dodo"),
                    help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"dodo-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
