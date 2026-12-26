#!/usr/bin/env python3
"""The phoenix (1F426 200D 1F525) in every style (rounded, simple, professional) from ONE shared structure
(asset prompt, Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/parrot.py. Only the skeleton (part ids, parents, z), joint names, metadata and
states are shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks,
professional real-ratio contours).

    python scripts/dev/assets/items/phoenix.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/phoenix.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan perching: a mythical fire bird perched upright, side view facing right. Flame-red body and
head, a golden flame crest on the head (extra part "crest", pivot at its base), a golden hooked beak (upper bill =
extra part "beak", lower bill = the jaw that opens), golden eye ring, the folded wing banded red -> orange ->
golden flight feathers, a long sweeping tail of three flame tongues (red root, orange, golden tips), golden-orange
legs. Wings "open" (upstroke) / "down" (downstroke) = the spread blade in the same bands with flame-tongue trailing
edge. States: calm (rest) / ablaze (the crest flares up and a warm fire glow surrounds the bird; flicker wavers it).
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

from outis_anim import Rig, bounds, chord_split, clip, crescent, even, split_pieces  # noqa: E402

META = dict(id="phoenix", name="phoenix", emoji="1F426 200D 1F525", group="animals_nature", subgroup="animal-bird",
            tags=["phoenix", "firebird", "bird", "fire", "mythical", "fantasy", "animal"], kind="creature",
            template="bird", plan="perching", drawn="side", main="body", tier=2)
SIZE_H = 70

SKELETON = {
    "hips": (None, 0), "head": ("hips", 6), "crest": ("head", 5.5), "jaw": ("head", 7.5), "beak": ("head", 8.5),
    "eye_r": ("head", 9),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
STD = {k for k in SKELETON if k not in ("beak", "crest")}
PROPS = {
    "rounded": {"cy": -49, "L": 29, "W": 22, "lean": 18, "hr": 22, "hd": (4, -15), "tail": 84, "tang": 190,
                "tw": 30, "far": 7, "leg": 1, "crest": 1.0},
    "simple": {"cy": -50, "L": 30, "W": 21, "lean": 18, "hr": 21, "hd": (4, -14), "tail": 86, "tang": 198,
               "tw": 28, "far": 7, "leg": 1, "crest": 1.0},
    "professional": {"cy": -54, "L": 34, "W": 18, "lean": 20, "hr": 15, "hd": (4, -10), "tail": 112, "tang": 198,
                     "tw": 32, "far": 6, "leg": 2, "crest": 1.15},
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
         "beak": (hc[0] + hr * 0.62, hc[1] - hr * 0.1), "crest": (hc[0] - hr * 0.2, hc[1] - hr * 0.8),
         "tail_1": _rot(-0.45, 0.82, P)}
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


def _polys(r, pts, fill, smooth, **kw):
    """Clipped pieces (a concave hull's clip may come back bridged): one polygon each."""
    if not pts:
        return
    for pc in split_pieces(pts):
        if len(pc) >= 3:
            r.poly(pc, fill, smooth=smooth, **kw)


WING_SMOOTH = [(0.55, -0.6), (0.2, -0.82), (-0.45, -0.6), (-0.85, -0.1), (-0.92, 0.5), (-0.8, 1.05),
               (-0.62, 1.42), (-0.32, 1.08), (0.1, 0.55), (0.5, -0.1)]
WING_CUT = [(0.55, -0.62), (0.15, -0.84), (-0.55, -0.55), (-0.92, 0.05), (-0.84, 0.95), (-0.62, 1.44),
            (-0.22, 0.95), (0.25, 0.3)]
BAND_Y = (0.05, 0.5)


def wing_bands(pts, P, dx=0.0):
    """The folded wing's orange and golden bands: the wing outline clipped to two convex windows across the body."""
    return {name: clip(pts, B([(-2, v0), (2, v0), (2, v1), (-2, v1)], P, dx))
            for name, v0, v1 in (("ember", BAND_Y[0], BAND_Y[1]), ("gold", BAND_Y[1], 2.0))}


def tail_frame(P, J):
    tx, ty = J["tail_1"]
    a = math.radians(P["tang"])
    ux, uy = math.cos(a), math.sin(a)
    return tx, ty, ux, uy, -uy, ux


def T(pts, P, J, dx=0.0):
    """Tail frame -> rig px: a along the tail (0 root .. 1 tip, x tail), b across (x tw / 2; + = upper side)."""
    tx, ty, ux, uy, nx, ny = tail_frame(P, J)
    L, w = P["tail"], P["tw"] / 2
    return [(round(tx + dx + ux * a * L + nx * b * w, 2), round(ty + uy * a * L + ny * b * w, 2)) for a, b in pts]


TAIL = [(-0.12, 0.85), (0.25, 1.05), (0.5, 1.5), (0.7, 2.1), (0.86, 2.7), (1.0, 3.1), (0.84, 2.3), (0.72, 1.6),
        (0.84, 1.3), (1.02, 1.05), (1.2, 0.7), (0.94, 0.25), (0.76, -0.15), (0.88, -0.55), (1.0, -1.1),
        (1.06, -1.7), (0.84, -1.35), (0.55, -1.2), (0.3, -1.0), (-0.12, -0.85)]


def tail_band(P, J, a0, a1):
    return T([(a0, -3), (a1, -3), (a1, 3), (a0, 3)], P, J)


SPREAD_ANG = {"open": {False: -118, True: -136}, "down": {False: 112, True: 128},
              "rest": {False: -128, True: -146}}
SPREAD_LEN = {"open": 2.6, "down": 2.6, "rest": 2.2}


def spread_frame(P, J, s, kind):
    sx, sy = J[f"wing_{s}"]
    ang = math.radians(SPREAD_ANG[kind][s == "l"])
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if nx < 0:
        nx, ny = -nx, -ny
    ln, wd = P["L"] * SPREAD_LEN[kind], P["L"] * 1.2
    return sx, sy, ux, uy, nx, ny, ln, wd


def S(pts, P, J, s, kind):
    sx, sy, ux, uy, nx, ny, ln, wd = spread_frame(P, J, s, kind)
    return [(round(sx + ux * a * ln + nx * b * wd, 2), round(sy + uy * a * ln + ny * b * wd, 2)) for a, b in pts]


def spread_blade(notch):
    """Blade outline in the (a, b) frame: round leading edge, long primaries at the tip, a trailing edge of flame
    tongues (rounded soft lobes, simple straight V cuts, professional pointed feather flames)."""
    lead = [(-0.06, 0.3), (0.2, 0.5), (0.55, 0.42), (0.85, 0.22), (1.05, 0.0)]
    if notch == "lobe":
        trail = []
        for a0, a1, depth in ((1.0, 0.7, 0.38), (0.7, 0.42, 0.34), (0.42, 0.1, 0.28)):
            for i in range(1, 9):
                t = i / 8
                a = a0 + (a1 - a0) * t
                base = -0.18 - 0.14 * (0.98 - a) / 0.88
                trail.append((a, base - depth * math.sin(math.pi * t) ** 0.8))
    elif notch == "cut":
        trail = [(0.9, -0.4), (0.8, -0.18), (0.66, -0.5), (0.54, -0.22), (0.4, -0.52), (0.28, -0.26),
                 (0.1, -0.42)]
    else:
        trail = [(0.94, -0.24), (0.86, -0.18), (0.8, -0.42), (0.7, -0.24), (0.62, -0.5), (0.52, -0.28),
                 (0.42, -0.52), (0.32, -0.3), (0.2, -0.46), (0.08, -0.36)]
    return lead + trail


def spread_bands(P, J, s, kind, blade):
    """Orange coverts band and the golden flight feathers of a spread wing (the red leading edge stays body)."""
    out = {}
    for name, (a0, a1, b0, b1) in {"gold": (-1, 2, -2, -0.1), "ember": (-1, 2, -0.1, 0.2)}.items():
        out[name] = clip(blade, S([(a0, b0), (a1, b0), (a1, b1), (a0, b1)], P, J, s, kind))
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
                _polys(r, pts, f"${name}.shade" if far else f"${name}", smooth, **NONE)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def raised_wings(r, J, P, notch, smooth, step=3, band_stroke=False):
    """Both wings raised and spread above the back at rest (the fire bird rising: its look), the far one fanned
    back in the shade tones; the open / down drawings follow from spread(); both tips empty."""
    for s in ("l", "r"):
        far = s == "l"
        blade = S(spread_blade(notch), P, J, s, "rest")
        if smooth:
            blade = even(blade, step)
        part(r, J, f"wing_{s}").poly(blade, "$body.shade" if far else "$body", smooth=smooth)
        for name, pts in spread_bands(P, J, s, "rest", blade).items():
            _polys(r, pts, f"${name}.shade" if far else f"${name}", smooth,
                   **({} if band_stroke and not far else NONE))
        part(r, J, f"wing_tip_{s}")


def folded_wings(r, J, P, outline, smooth, step=3, band_stroke=False):
    """Far wing (shade, mostly hidden behind the body; its primaries peek past the near tip) and the near folded
    wing banded red -> orange -> gold; both tips empty (the primaries are in the wing drawing)."""
    for s in ("l", "r"):
        far = s == "l"
        dx, dy = (-P["far"], -2) if far else (0, 0)
        pts = B(outline, P, dx, dy)
        if smooth:
            pts = even(pts, step)
        extra = {} if far else {"stroke": "none"}
        part(r, J, f"wing_{s}").poly(pts, "$gold.shade" if far else "$body", smooth=smooth, **extra)
        if not far:
            for name, band in wing_bands(pts, P).items():
                _polys(r, band, f"${name}", smooth, **({} if band_stroke else NONE))
        part(r, J, f"wing_tip_{s}")


def flame_tail(r, J, P, smooth, step=3, base="$body", stroke_bands=False):
    tail = T(TAIL, P, J)
    if smooth:
        tail = even(tail, step)
    part(r, J, "tail_1").poly(tail, base, smooth=smooth)
    kw = {} if stroke_bands else NONE
    _polys(r, clip(tail, tail_band(P, J, 0.22, 0.6)), "$ember", smooth, **kw)
    _polys(r, clip(tail, tail_band(P, J, 0.6, 2.4)), "$gold", smooth, **kw)
    return tail


CREST = [(0.35, 0.25), (0.42, -0.25), (0.25, -0.75), (0.32, -1.05), (0.02, -0.7), (-0.18, -1.25),
         (-0.3, -1.55), (-0.42, -1.05), (-0.62, -0.75), (-0.95, -1.05), (-0.82, -0.45), (-0.55, 0.05),
         (-0.1, 0.35)]
CREST_IN = [(0.15, 0.1), (0.12, -0.35), (-0.05, -0.5), (-0.28, -0.95), (-0.36, -0.45), (-0.5, -0.15),
            (-0.2, 0.15)]


def crest(r, J, P, smooth, step=2.5):
    hx, hy = J["_hc"]
    hr, k = P["hr"], P["crest"]
    cx, cy = J["crest"]
    pts = [(cx + x * hr * 0.75, cy + y * hr * 0.75 * k) for x, y in CREST]
    inner = [(cx + x * hr * 0.75, cy + y * hr * 0.75 * k) for x, y in CREST_IN]
    if smooth:
        pts, inner = even(pts, step), even(inner, step * 0.8)
    part(r, J, "crest").poly(pts, "$ember", smooth=smooth)
    r.poly(inner, "$gold", smooth=smooth, **NONE)


def draw_rounded(r, J, P):
    W, L, hr = P["W"], P["L"], P["hr"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(0, P["cy"], W, L, "$body", rotate=P["lean"])
    part(r, J, "head").circle(hx, hy, hr, "$body")
    crest(r, J, P, True)
    upper = [(0.62, -0.36), (0.95, -0.3), (1.38, 0.08), (1.2, 0.16), (0.62, 0.14)]
    lower = [(0.64, 0.08), (1.12, 0.14), (0.9, 0.34), (0.62, 0.4)]
    part(r, J, "jaw").poly(even(_at(lower, hx, hy, hr), 2.5), "$jaw", smooth=True)
    part(r, J, "beak").poly(even(_at(upper, hx, hy, hr), 2.5), "$beak", smooth=True)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.24, hr * 0.26, "$face", **NONE)
    r.ellipse(ex, ey, hr * 0.14, hr * 0.17, "$eye", **NONE)
    r.circle(ex + hr * 0.05, ey - hr * 0.07, max(2.4, hr * 0.065), "#ffffff", **NONE)
    r.draw("closed").line([[ex - hr * 0.17, ey], [ex, ey + hr * 0.1], [ex + hr * 0.17, ey]], "$eye", 2.8)
    r.draw()
    flame_tail(r, J, P, True)
    raised_wings(r, J, P, "lobe", True)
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
SIMPLE_RING = [(0.0, -0.4), (0.42, -0.4), (0.56, -0.12), (0.44, 0.2), (0.02, 0.22), (-0.12, -0.08)]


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
    crest(r, J, P, False)
    upper = [(0.62, -0.38), (0.98, -0.32), (1.42, 0.08), (1.2, 0.16), (0.62, 0.14)]
    lower = [(0.64, 0.08), (1.14, 0.14), (0.9, 0.36), (0.62, 0.42)]
    part(r, J, "jaw").poly(_at(lower, hx, hy, hr), "$jaw")
    part(r, J, "beak").poly(_at(upper, hx, hy, hr), "$beak")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").poly(_at(SIMPLE_RING, ex - hr * 0.22, ey + hr * 0.1, hr), "$face", **NONE)
    r.ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", **NONE)
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    flame_tail(r, J, P, False)
    raised_wings(r, J, P, "cut", False)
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


def draw_professional(r, J, P):
    W, L, hr = P["W"], P["L"], P["hr"]
    hx, hy = J["_hc"]
    part(r, J, "hips").poly(even(B(PRO_BODY, P), 3), "$body", smooth=True)
    r.poly(crescent(0, P["cy"], W - 1.5, L - 1.5, 10, 120, W * 0.3, rotate=P["lean"]), "$body.shade",
           smooth=True, **NONE)
    part(r, J, "head").poly(even(_at(PRO_HEAD, hx, hy, hr), 2.5), "$body", smooth=True)
    r.ellipse(hx - hr * 0.35, hy - hr * 0.6, hr * 0.36, hr * 0.11, "$body.light", rotate=-24, **NONE)
    crest(r, J, P, True, step=2)
    upper = [(0.66, -0.4), (1.0, -0.36), (1.32, -0.14), (1.56, 0.12), (1.36, 0.2), (0.66, 0.18)]
    lower = [(0.7, 0.12), (1.3, 0.18), (1.06, 0.38), (0.84, 0.48), (0.68, 0.44)]
    part(r, J, "jaw").poly(even(_at(lower, hx, hy, hr), 2), "$jaw", smooth=True)
    part(r, J, "beak").poly(even(_at(upper, hx, hy, hr), 2), "$beak", smooth=True)
    r.poly(even(_at([(0.82, -0.32), (1.06, -0.3), (1.26, -0.14), (1.06, -0.2)], hx, hy, hr), 1.5), "$beak.light",
           smooth=True, **NONE)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.27, hr * 0.3, "$face")
    r.ellipse(ex, ey, hr * 0.16, hr * 0.2, "$eye", **NONE)
    r.circle(ex + hr * 0.05, ey - hr * 0.07, 1.25, "#ffffff", **NONE)
    r.draw("closed").line([[ex - hr * 0.15, ey], [ex, ey + hr * 0.07], [ex + hr * 0.15, ey]], "$eye", 1.6)
    r.draw()
    tail = flame_tail(r, J, P, True, step=2.5, stroke_bands=True)
    _polys(r, clip(tail, T([(-0.2, -2.4), (0.4, -2.4), (0.4, -0.3), (-0.2, -0.3)], P, J)), "$body.shade",
           True, **NONE)
    raised_wings(r, J, P, "feather", True, step=2.5, band_stroke=True)
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        th = "$body.shade" if s == "l" else "$body"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(even(quad(x, P["cy"] + L * 0.45, x + 1, -9, 12, 8), 2), th, smooth=True)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, -12, x + 1, -2.5, 5, 4.2), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        for ex2, ey2 in ((x + 9, -0.9), (x + 5.5, -0.4), (x - 6, -0.6)):
            r.poly(quad(x, -2.2, ex2, ey2, 3.0, 1.8), lg)
    spread(r, J, P, "feather", True, step=2.5)


COLOURS = {
    "rounded": {"body": "#e8443a", "ember": "#ff7a2e", "gold": "#ffd23f", "beak": "#f0b040", "jaw": "#d9902a",
                "face": "#ffd23f", "leg": "#ff9a2e", "eye": "#2b2118", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "ember": "#ff9a2e", "gold": "#ffd23f", "beak": "#f0b040", "jaw": "#d9902a",
               "face": "#ffd23f", "leg": "#ff9a2e", "eye": "#2b2118", "line": "#7d241d"},
    "professional": {"body": "#c94a3f", "ember": "#d9843a", "gold": "#e2b843", "beak": "#e2b843", "jaw": "#b9892e",
                     "face": "#e2b843", "leg": "#d9843a", "eye": "#262b33", "line": "#50201b"},
}
GLOW = {"rounded": "#ffc04a", "simple": "#ffc04a", "professional": "#f0b860"}
GLOW_RAYS = {"rounded": 0, "simple": 8, "professional": 0}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Phoenix", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("calm", {"crest": {"scale": 1.0}})
    r.state("ablaze", {"crest": {"scale": 1.3}})
    r.glow((J["_c"][0] - P["W"] * 0.3, J["_c"][1] - P["L"] * 0.2), P["L"] * 1.25, GLOW[style], states=("ablaze",),
           rays=GLOW_RAYS[style], parent="hips", z=-20)
    r.data["gait"] = "hop"
    r.data["merge_outline"] = ["leg_upper_r", "wing_l", "leg_upper_l", "wing_r"]
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": SIZE_H, "w": round(SIZE_H * (x1 - x0) / (y1 - y0))})
    r.data["description"] = (f"{style.capitalize()} phoenix, side view facing right: flame-red fire bird with a "
                             "golden flame crest, golden hooked beak, wings banded red-orange-gold, long tail of "
                             "flame plumes; hops, flaps, flies; state ablaze = the crest flares and a fire glow "
                             "surrounds it (calm = rest).")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "phoenix"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"phoenix-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
