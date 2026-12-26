#!/usr/bin/env python3
"""The parrot (1F99C) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bird.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared;
every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/parrot.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/parrot.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan perching: a macaw-like parrot perched upright, side view facing right. Red body leaning
forward, round head with a pale bare face patch round the eye, a big hooked beak (pale upper bill = extra part
"beak", dark lower bill = the jaw that opens), the folded wing banded red -> yellow -> blue, a long tapered red tail
with a blue tip, short grey legs on zygodactyl feet (two toes forward, two back). Wings "open" (upstroke) / "down"
(downstroke) = the spread blade from the shoulder in the same three bands. Colour variants: green (amazon-like),
blue (blue-and-yellow macaw-like).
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

from outis_anim import Rig, chord_split, clip, crescent, even  # noqa: E402

META = dict(id="parrot", name="parrot", emoji="1F99C", group="animals_nature", subgroup="animal-bird",
            tags=["parrot", "macaw", "bird", "animal", "tropical", "pet"], kind="creature", template="bird",
            plan="perching", drawn="side", main="body", tier=1, size_cm={"h": 45, "w": 43})

SKELETON = {
    "hips": (None, 0), "head": ("hips", 6), "jaw": ("head", 7.5), "beak": ("head", 8.5), "eye_r": ("head", 9),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
STD = {k for k in SKELETON if k != "beak"}
PROPS = {
    "rounded": {"cy": -47, "L": 30, "W": 23, "lean": 20, "hr": 24, "hd": (4, -16), "tail": 44, "tang": 148,
                "tw": 17, "far": 7, "leg": 1},
    "simple": {"cy": -48, "L": 31, "W": 22, "lean": 20, "hr": 22, "hd": (4, -15), "tail": 46, "tang": 148,
               "tw": 15, "far": 7, "leg": 1},
    "professional": {"cy": -52, "L": 36, "W": 19, "lean": 22, "hr": 16, "hd": (4, -11), "tail": 60, "tang": 152,
                     "tw": 13, "far": 6, "leg": 2},
}
NONE = {"stroke": "none"}


def _rot(u, v, P):
    """Body frame -> rig px: u across the body (forward +, x W), v along it (down +, x L), turned by the lean."""
    a = math.radians(P["lean"])
    x, y = u * P["W"], v * P["L"]
    return (round(x * math.cos(a) - y * math.sin(a), 2), round(P["cy"] + x * math.sin(a) + y * math.cos(a), 2))


def B(pts, P, dx=0.0, dy=0.0):
    return [(round(_rot(u, v, P)[0] + dx, 2), round(_rot(u, v, P)[1] + dy, 2)) for u, v in pts]


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    top = _rot(0.15, -1.0, P)
    hc = (top[0] + P["hd"][0], top[1] + P["hd"][1])
    hr = P["hr"]
    J = {"hips": (0, P["cy"]), "_c": (0, P["cy"]), "_hc": hc, "head": _rot(0.2, -0.85, P),
         "eye_r": (hc[0] + hr * 0.22, hc[1] - hr * 0.12), "jaw": (hc[0] + hr * 0.66, hc[1] + hr * 0.24),
         "beak": (hc[0] + hr * 0.62, hc[1] - hr * 0.1), "tail_1": _rot(-0.45, 0.82, P)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        sx, sy = _rot(0.3, -0.62, P)
        J[f"wing_{s}"] = (sx + dx, sy)
        tx, ty = _rot(-0.6, 0.95, P)
        J[f"wing_tip_{s}"] = (tx + dx, ty)
        lx = P["leg"] + dx
        J[f"leg_upper_{s}"] = (lx, P["cy"] - P["L"] * 0.1)
        J[f"leg_lower_{s}"] = (lx + 1, -9)
        J[f"foot_{s}"] = (lx + 2, -2.5)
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


def _at(pts, cx, cy, sx, sy=None):
    sy = sx if sy is None else sy
    return [(round(cx + x * sx, 2), round(cy + y * sy, 2)) for x, y in pts]


WING_SMOOTH = [(0.55, -0.6), (0.2, -0.82), (-0.45, -0.6), (-0.85, -0.1), (-0.9, 0.5), (-0.75, 1.0),
               (-0.58, 1.32), (-0.3, 1.05), (0.1, 0.55), (0.5, -0.1)]
WING_CUT = [(0.55, -0.62), (0.15, -0.84), (-0.55, -0.55), (-0.9, 0.05), (-0.8, 0.95), (-0.58, 1.34),
            (-0.22, 0.95), (0.25, 0.3)]
BAND_Y = (0.05, 0.4)


def wing_bands(pts, P, dx=0.0):
    """The folded wing's yellow and blue bands: the wing outline clipped to two convex windows across the body."""
    wins = {}
    for name, v0, v1 in (("gold", BAND_Y[0], BAND_Y[1]), ("flight", BAND_Y[1], 2.0)):
        wins[name] = clip(pts, B([(-2, v0), (2, v0), (2, v1), (-2, v1)], P, dx))
    return wins


def tail_frame(P, J):
    tx, ty = J["tail_1"]
    a = math.radians(P["tang"])
    ux, uy = math.cos(a), math.sin(a)
    return tx, ty, ux, uy, -uy, ux


def T(pts, P, J, dx=0.0):
    """Tail frame -> rig px: a along the tail (0 root .. 1 tip, x tail), b across (x tw / 2)."""
    tx, ty, ux, uy, nx, ny = tail_frame(P, J)
    L, w = P["tail"], P["tw"] / 2
    return [(round(tx + dx + ux * a * L + nx * b * w, 2), round(ty + uy * a * L + ny * b * w, 2)) for a, b in pts]


def tail_tip_window(P, J, a0=0.62):
    return T([(a0, -3), (1.4, -3), (1.4, 3), (a0, 3)], P, J)


SPREAD_ANG = {"open": {False: -118, True: -136}, "down": {False: 112, True: 128}}


def spread_frame(P, J, s, kind):
    sx, sy = J[f"wing_{s}"]
    ang = math.radians(SPREAD_ANG[kind][s == "l"])
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if nx < 0:
        nx, ny = -nx, -ny
    ln, wd = P["L"] * 2.5, P["L"] * 1.15
    return sx, sy, ux, uy, nx, ny, ln, wd


def S(pts, P, J, s, kind):
    sx, sy, ux, uy, nx, ny, ln, wd = spread_frame(P, J, s, kind)
    return [(round(sx + ux * a * ln + nx * b * wd, 2), round(sy + uy * a * ln + ny * b * wd, 2)) for a, b in pts]


def spread_blade(notch):
    """Blade outline in the (a, b) frame: round leading edge, long primaries at the tip, notched trailing edge."""
    lead = [(-0.06, 0.3), (0.2, 0.5), (0.55, 0.42), (0.85, 0.22), (1.0, 0.02)]
    if notch == "lobe":
        trail = []
        for a0, a1, depth in ((0.98, 0.7, 0.36), (0.7, 0.42, 0.32), (0.42, 0.1, 0.26)):
            for i in range(1, 9):
                t = i / 8
                a = a0 + (a1 - a0) * t
                base = -0.18 - 0.14 * (0.98 - a) / 0.88
                trail.append((a, base - depth * math.sin(math.pi * t)))
    elif notch == "cut":
        trail = [(0.86, -0.36), (0.78, -0.18), (0.62, -0.44), (0.52, -0.22), (0.36, -0.46), (0.26, -0.26),
                 (0.08, -0.4)]
    else:
        trail = [(0.92, -0.2), (0.86, -0.3), (0.8, -0.2), (0.72, -0.38), (0.66, -0.24), (0.56, -0.44),
                 (0.5, -0.28), (0.4, -0.46), (0.33, -0.3), (0.22, -0.44), (0.1, -0.36)]
    return lead + trail


def spread_bands(P, J, s, kind, blade):
    """Coverts (body colour, near the leading edge), the yellow band and the blue flight feathers of a spread
    wing, in the blade's frame (blade = its outline in rig px)."""
    out = {}
    for name, (a0, a1, b0, b1) in {"flight": (-1, 2, -2, 0.05), "gold": (-1, 0.62, 0.05, 0.22)}.items():
        win = S([(a0, b0), (a1, b0), (a1, b1), (a0, b1)], P, J, s, kind)
        out[name] = clip(blade, win)
    return out


def spread(r, J, P, notch, smooth, step=3):
    """The open / down drawings of both wings (empty tips: the spread blade holds the primaries)."""
    for s in ("l", "r"):
        far = s == "l"
        for kind in ("open", "down"):
            blade = S(spread_blade(notch), P, J, s, kind)
            if smooth:
                blade = even(blade, step)
            _sel(r, f"wing_{s}").draw(kind).poly(blade, "$body.shade" if far else "$body", smooth=smooth)
            for name, pts in spread_bands(P, J, s, kind, blade).items():
                if pts:
                    r.poly(pts, f"${name}.shade" if far else f"${name}", smooth=smooth, **NONE)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def folded_wings(r, J, P, outline, smooth, wing_stroke=None, step=3, band_stroke=False):
    """Far wing (shade, mostly hidden behind the body; its primaries peek past the near tip) and the near
    folded wing banded body -> yellow -> blue; both tips empty (the primaries are in the wing drawing)."""
    for s in ("l", "r"):
        far = s == "l"
        dx, dy = (-P["far"], -2) if far else (0, 0)
        pts = B(outline, P, dx, dy)
        if smooth:
            pts = even(pts, step)
        extra = {"stroke": wing_stroke} if (wing_stroke and not far) else {}
        part(r, J, f"wing_{s}").poly(pts, "$flight.shade" if far else "$body", smooth=smooth, **extra)
        if not far:
            for name, band in wing_bands(pts, P).items():
                if band:
                    r.poly(band, f"${name}", smooth=smooth, **({} if band_stroke else NONE))
        part(r, J, f"wing_tip_{s}")


def draw_rounded(r, J, P):
    W, L, hr = P["W"], P["L"], P["hr"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(0, P["cy"], W, L, "$body", rotate=P["lean"])
    part(r, J, "head").circle(hx, hy, hr, "$body")
    r.ellipse(hx + hr * 0.3, hy - hr * 0.02, hr * 0.5, hr * 0.42, "$face", **NONE)
    upper = [(0.55, -0.42), (0.92, -0.5), (1.24, -0.28), (1.38, 0.08), (1.3, 0.46), (1.16, 0.56), (1.14, 0.3),
             (1.02, 0.16), (0.78, 0.18), (0.55, 0.16)]
    lower = [(0.6, 0.1), (0.98, 0.14), (1.1, 0.3), (1.0, 0.52), (0.8, 0.6), (0.6, 0.5)]
    part(r, J, "jaw").poly(even(_at(lower, hx, hy, hr), 2.5), "$jaw", smooth=True)
    part(r, J, "beak").poly(even(_at(upper, hx, hy, hr), 2.5), "$beak", smooth=True)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.14, hr * 0.17, "$eye", **NONE)
    r.circle(ex + hr * 0.05, ey - hr * 0.07, max(2.4, hr * 0.065), "#ffffff", **NONE)
    r.draw("closed").line([[ex - hr * 0.17, ey], [ex, ey + hr * 0.1], [ex + hr * 0.17, ey]], "$eye", 2.8)
    r.draw()
    tail = T([(-0.15, 0.9), (0.4, 0.78), (0.8, 0.5), (1.0, 0.0), (0.8, -0.5), (0.4, -0.78), (-0.15, -0.9)], P, J)
    tail = even(tail, 3)
    part(r, J, "tail_1").poly(tail, "$body.shade", smooth=True)
    tip = clip(tail, tail_tip_window(P, J))
    if tip:
        r.poly(tip, "$flight.shade", smooth=True, **NONE)
    folded_wings(r, J, P, WING_SMOOTH, True, wing_stroke="none")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        th = "$body.shade" if s == "l" else "$body"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, P["cy"] + L * 0.4], [x + 1, -12], 8, 6.5, th)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, -12], [x + 1, -4], 4.2, 4, lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 2, -4, 9.5, 4, lg)
    spread(r, J, P, "lobe", True)


SIMPLE_BODY = [(0.62, -0.92), (0.98, -0.45), (0.96, 0.3), (0.62, 0.86), (0.1, 1.0), (-0.55, 0.88), (-0.96, 0.4),
               (-0.98, -0.32), (-0.55, -0.86), (0.05, -1.0)]
SIMPLE_HEAD = [(0.98, -0.2), (0.7, -0.74), (0.08, -0.98), (-0.62, -0.78), (-0.98, -0.12), (-0.76, 0.6),
               (-0.1, 0.96), (0.6, 0.78), (0.98, 0.3)]
SIMPLE_FACE = [(0.0, -0.4), (0.62, -0.42), (0.82, -0.05), (0.62, 0.36), (0.05, 0.38), (-0.18, 0.0)]


def draw_simple(r, J, P):
    W, L, hr = P["W"], P["L"], P["hr"]
    hx, hy = J["_hc"]
    body = B(SIMPLE_BODY, P)
    part(r, J, "hips").poly(body, "$body")
    _, dark = chord_split(body, _rot(-1.2, 0.9, P), _rot(1.2, 0.1, P), least=5)
    if dark:
        r.poly(dark, "$body.shade", **NONE)
    head = _at(SIMPLE_HEAD, hx, hy, hr)
    part(r, J, "head").poly(head, "$body")
    _, dark = chord_split(head, (hx - hr * 0.9, hy + hr * 0.75), (hx + hr * 1.2, hy + hr * 0.25), least=4)
    if dark:
        r.poly(dark, "$body.shade", **NONE)
    r.poly(_at(SIMPLE_FACE, hx, hy, hr), "$face", **NONE)
    upper = [(0.55, -0.44), (0.95, -0.5), (1.3, -0.24), (1.4, 0.18), (1.3, 0.5), (1.14, 0.3), (0.9, 0.16),
             (0.55, 0.16)]
    lower = [(0.6, 0.1), (1.04, 0.16), (1.06, 0.4), (0.84, 0.58), (0.6, 0.5)]
    part(r, J, "jaw").poly(_at(lower, hx, hy, hr), "$jaw")
    part(r, J, "beak").poly(_at(upper, hx, hy, hr), "$beak")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", **NONE)
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    tail = T([(-0.15, 0.95), (0.55, 0.7), (1.0, 0.12), (1.0, -0.12), (0.55, -0.7), (-0.15, -0.95)], P, J)
    part(r, J, "tail_1").poly(tail, "$body.shade")
    tip = clip(tail, tail_tip_window(P, J))
    if tip:
        r.poly(tip, "$flight.shade", **NONE)
    folded_wings(r, J, P, WING_CUT, False, wing_stroke="none")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        th = "$body.shade" if s == "l" else "$body"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, P["cy"] + L * 0.4, x + 1, -10, 15, 11), th)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, -13, x + 1, -3, 7, 6), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 9, 0], [x - 7, -5], [x + 9, -6], [x + 13, 0]], lg)
    spread(r, J, P, "cut", False)


PRO_BODY = [(0.55, -0.98), (0.92, -0.62), (1.0, -0.1), (0.86, 0.45), (0.5, 0.86), (0.0, 1.0), (-0.5, 0.92),
            (-0.86, 0.6), (-1.0, 0.0), (-0.9, -0.55), (-0.4, -0.95), (0.1, -1.04)]
PRO_HEAD = [(0.95, -0.35), (0.7, -0.82), (0.1, -1.0), (-0.55, -0.85), (-0.95, -0.35), (-1.0, 0.25),
            (-0.75, 0.85), (-0.1, 1.05), (0.55, 0.88), (0.92, 0.35)]
PRO_FACE = [(0.0, -0.46), (0.55, -0.5), (0.8, -0.12), (0.75, 0.38), (0.35, 0.55), (-0.08, 0.38), (-0.22, -0.05)]


def draw_professional(r, J, P):
    W, L, hr = P["W"], P["L"], P["hr"]
    hx, hy = J["_hc"]
    part(r, J, "hips").poly(even(B(PRO_BODY, P), 3), "$body", smooth=True)
    r.poly(crescent(0, P["cy"], W - 1.5, L - 1.5, 10, 120, W * 0.3, rotate=P["lean"]), "$body.shade",
           smooth=True, **NONE)
    part(r, J, "head").poly(even(_at(PRO_HEAD, hx, hy, hr), 2.5), "$body", smooth=True)
    r.poly(even(_at(PRO_FACE, hx, hy, hr), 2), "$face", smooth=True)
    r.ellipse(hx - hr * 0.35, hy - hr * 0.6, hr * 0.36, hr * 0.11, "$body.light", rotate=-24, **NONE)
    upper = [(0.6, -0.45), (0.95, -0.56), (1.3, -0.36), (1.5, 0.05), (1.46, 0.48), (1.34, 0.68), (1.3, 0.36),
             (1.16, 0.2), (0.85, 0.2), (0.6, 0.2)]
    lower = [(0.66, 0.14), (1.08, 0.2), (1.2, 0.38), (1.06, 0.62), (0.82, 0.7), (0.64, 0.58)]
    part(r, J, "jaw").poly(even(_at(lower, hx, hy, hr), 2), "$jaw", smooth=True)
    part(r, J, "beak").poly(even(_at(upper, hx, hy, hr), 2), "$beak", smooth=True)
    r.poly(even(_at([(0.8, -0.42), (1.1, -0.4), (1.3, -0.2), (1.12, -0.28)], hx, hy, hr), 1.5), "$beak.light",
           smooth=True, **NONE)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.16, hr * 0.2, "$eye", **NONE)
    r.circle(ex + hr * 0.05, ey - hr * 0.07, 0.95, "#ffffff", **NONE)
    r.draw("closed").line([[ex - hr * 0.15, ey], [ex, ey + hr * 0.07], [ex + hr * 0.15, ey]], "$eye", 1.6)
    r.draw()
    tail = T([(-0.15, 0.95), (0.3, 0.86), (0.7, 0.55), (0.96, 0.18), (1.0, 0.0), (0.96, -0.18), (0.7, -0.55),
              (0.3, -0.86), (-0.15, -0.95)], P, J)
    tail = even(tail, 2.5)
    part(r, J, "tail_1").poly(tail, "$body", smooth=True)
    tip = clip(tail, tail_tip_window(P, J, 0.55))
    if tip:
        r.poly(tip, "$flight", smooth=True)
    r.poly(clip(tail, T([(-0.2, -1.2), (1.2, -1.2), (1.2, -0.25), (-0.2, -0.25)], P, J)), "$body.shade",
           smooth=True, **NONE)
    folded_wings(r, J, P, WING_SMOOTH, True, wing_stroke="none", step=2.5, band_stroke=True)
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        th = "$body.shade" if s == "l" else "$body"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(even(quad(x, P["cy"] + L * 0.45, x + 1, -9, 12, 8), 2), th, smooth=True)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, -12, x + 1, -2.5, 5, 4.2), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        for ex2, ey2 in ((x + 9, -0.9), (x + 6.5, -0.4), (x - 6.5, -0.4), (x - 4, -0.9)):
            r.poly(quad(x, -2.2, ex2, ey2, 3.0, 1.8), lg)
    spread(r, J, P, "feather", True, step=2.5)


COLOURS = {
    "rounded": {"body": "#e8443a", "face": "#fff3dc", "beak": "#efe3c8", "jaw": "#555a63", "gold": "#ffd23f",
                "flight": "#3d8bff", "leg": "#9aa3ad", "eye": "#2b2118", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "face": "#fff3dc", "beak": "#efe3c8", "jaw": "#555a63", "gold": "#ffd23f",
               "flight": "#3d8bff", "leg": "#9aa3ad", "eye": "#2b2118", "line": "#7d241d"},
    "professional": {"body": "#c94a3f", "face": "#f6f2ea", "beak": "#e4dccb", "jaw": "#555a63", "gold": "#e2b843",
                     "flight": "#3a7cc4", "leg": "#9b9ea3", "eye": "#262b33", "line": "#50201b"},
}
GREEN = {
    "rounded": {"body": "#5cc46a", "gold": "#ffd23f", "flight": "#3d8bff", "line": "#1f4a24"},
    "simple": {"body": "#5cc46a", "gold": "#ffd23f", "flight": "#3d8bff", "line": "#2f6e37"},
    "professional": {"body": "#4e9a58", "gold": "#e2b843", "flight": "#3a7cc4", "line": "#1f3e23"},
}
BLUE = {
    "rounded": {"body": "#3d8bff", "gold": "#ffd23f", "flight": "#2a5fc8", "line": "#143468"},
    "simple": {"body": "#3d8bff", "gold": "#ffd23f", "flight": "#2a5fc8", "line": "#24529a"},
    "professional": {"body": "#3a7cc4", "gold": "#e2b843", "flight": "#2c4c7c", "line": "#173252"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Parrot", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "green", colours=GREEN[style])
    r.variant("colour", "blue", colours=BLUE[style])
    r.data["gait"] = "hop"
    r.data["merge_outline"] = ["leg_upper_r", "wing_l", "leg_upper_l", "wing_r"]
    r.data["description"] = (f"{style.capitalize()} macaw-like parrot, side view facing right: red body, pale "
                             "hooked beak, white face patch, wings banded red-yellow-blue, long tail; hops, flaps, "
                             "flies; colour green / blue.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "parrot"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"parrot-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
