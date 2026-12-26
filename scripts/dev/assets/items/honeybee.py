#!/usr/bin/env python3
"""The honeybee (1F41D) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bat.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared;
every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/honeybee.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/honeybee.py --style simple --save  # check, and save when the self-check is clear

Bird template (plan perching: a bee hops, flaps and flies with the bird clips; every winged rig shares wing_l /
wing_r): side view facing right, standing on six short legs. hips = the body (striped golden abdomen behind, fuzzy
amber thorax in front), head on the thorax, near eye, two elbowed antennae (own parts, far one in shade), tail_1 =
the stinger at the abdomen tip. Middle legs = the standard legs (walk / hop move them); front and hind legs are extra
parts on the body. Wings: rest = fore + hind wing folded back over the abdomen; "open" (upstroke) raised above the
back, "down" (downstroke) swept below the body, the empty wing tips as in every bird. State wings_open holds them up.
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

from outis_anim import Rig, chord_split, clip, crescent, ellipse_points, even, fillet, thick  # noqa: E402

META = dict(id="honeybee", name="honeybee", emoji="1F41D", group="animals_nature", subgroup="animal-bug",
            tags=["honeybee", "bee", "insect", "bug", "honey", "pollinator", "flying"], kind="creature",
            template="bird", plan="insect", drawn="side", main="body", tier=1, size_cm={"h": 1.0, "w": 1.6})

SKELETON = {
    "hips": (None, 0), "thorax": ("hips", 1), "head": ("hips", 6), "eye_r": ("head", 9), "jaw": ("head", 8),
    "antenna_l": ("head", 3), "antenna_r": ("head", 5),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_front_l": ("hips", -15), "leg_hind_l": ("hips", -16),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_front_r": ("hips", 2), "leg_hind_r": ("hips", 2),
    "leg_upper_r": ("hips", 3), "leg_lower_r": ("leg_upper_r", 4), "foot_r": ("leg_lower_r", 5),
}
STD = {k for k in SKELETON if not k.startswith(("antenna_", "leg_front_", "leg_hind_", "thorax"))}
PROPS = {
    "rounded": {"leg": 18, "tr": 26, "arx": 44, "ary": 31, "hr": 27, "ant": 34, "far": 5, "wl": 66, "ww": 36,
                "lw": 8.5, "tilt": -12},
    "simple": {"leg": 18, "tr": 25, "arx": 45, "ary": 30, "hr": 25, "ant": 34, "far": 5, "wl": 68, "ww": 34,
               "lw": 9, "tilt": -10},
    "professional": {"leg": 20, "tr": 23, "arx": 48, "ary": 27, "hr": 18, "ant": 36, "far": 4, "wl": 78, "ww": 30,
                     "lw": 4.5, "tilt": -14},
}
NONE = {"stroke": "none"}


def rot(p, c, deg):
    a = math.radians(deg)
    x, y = p[0] - c[0], p[1] - c[1]
    return (c[0] + x * math.cos(a) - y * math.sin(a), c[1] + x * math.sin(a) + y * math.cos(a))


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, tr, arx, ary, hr = P["leg"], P["tr"], P["arx"], P["ary"], P["hr"]
    T = (6.0, -(leg + tr * 0.95))
    A = (T[0] - tr * 0.55 - arx * 0.82, -(leg + ary * 0.98) + 3)
    H = (T[0] + tr * 0.72 + hr * 0.78, T[1] - tr * 0.22)
    tip = rot((A[0] - arx * 0.98, A[1]), A, P["tilt"])
    J = {"hips": T, "thorax": T, "_t": T, "_a": A, "_h": H, "_tip": tip,
         "head": (H[0] - hr * 0.7, H[1] + hr * 0.15),
         "eye_r": (H[0] + hr * 0.36, H[1] - hr * 0.12), "jaw": (H[0] + hr * 0.75, H[1] + hr * 0.5),
         "antenna_r": (H[0] + hr * 0.3, H[1] - hr * 0.8), "antenna_l": (H[0] + hr * 0.02, H[1] - hr * 0.88),
         "tail_1": (tip[0] + 4, tip[1])}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (T[0] - tr * 0.25 + dx, T[1] - tr * 0.72 + (-2 if s == "l" else 0))
        J[f"wing_tip_{s}"] = J[f"wing_{s}"]
        lx = T[0] + 1 + dx
        J[f"leg_upper_{s}"] = (lx, T[1] + tr * 0.3)
        J[f"leg_lower_{s}"] = (lx - 2, -leg * 0.55)
        J[f"foot_{s}"] = (lx - 1, -2.5)
        J[f"leg_front_{s}"] = (T[0] + tr * 0.62 + dx, T[1] + tr * 0.55)
        J[f"leg_hind_{s}"] = (T[0] - tr * 0.62 + dx, T[1] + tr * 0.6)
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


WING_ANG = {"rest": {False: (-156, -170), True: (-146, -160)},
            "open": {False: (-100, -120), True: (-112, -132)},
            "down": {False: (112, 132), True: (124, 144)}}


def wing_pts(base, ang, L, W, n=28, facets=0):
    """A wing blade from its base: narrow root, broad rounded tip (facets > 0 = that many straight corners)."""
    a = math.radians(ang)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    k = facets or n
    out = []
    for i in range(k):
        t = math.tau * i / k
        u = L * (1 - math.cos(t)) / 2
        v = W / 2 * math.sin(t) * (0.3 + 0.7 * (u / L)) ** 0.6
        out.append([round(base[0] + ux * u + nx * v, 2), round(base[1] + uy * u + ny * v, 2)])
    return out


def wings(P, J, s, kind, facets=0):
    """(forewing, hindwing) points of one side in one drawing."""
    far = s == "l"
    fa, ha = WING_ANG[kind][far]
    b = J[f"wing_{s}"]
    fore = wing_pts(b, fa, P["wl"], P["ww"], facets=facets)
    hb = (b[0] - 3, b[1] + 2)
    hind = wing_pts(hb, ha, P["wl"] * 0.68, P["ww"] * 0.7, facets=max(0, facets - 1) if facets else 0)
    return fore, hind


def veins(P, J, s, kind, w):
    """Professional wing veins: two slim stroke-none strips along the forewing."""
    fa, _ = WING_ANG[kind][s == "l"]
    a = math.radians(fa)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    bx, by = J[f"wing_{s}"]
    L, W = P["wl"], P["ww"]
    out = []
    for u0, v0, u1, v1 in ((0.12, -0.04, 0.78, -0.2), (0.2, 0.04, 0.7, 0.16)):
        out.append(quad(bx + ux * L * u0 + nx * W * v0, by + uy * L * u0 + ny * W * v0,
                        bx + ux * L * u1 + nx * W * v1, by + uy * L * u1 + ny * W * v1, w, w * 0.5))
    return out


def abdomen_pts(P, J, n=40):
    A = J["_a"]
    return ellipse_points(A[0], A[1], P["arx"], P["ary"], n, P["tilt"])


def bands(P, J, window, xs, width):
    """Dark bands across the abdomen at fractions ``xs`` of its length (rear = 0), clipped inside ``window``."""
    A = J["_a"]
    arx, ary, tl = P["arx"], P["ary"], P["tilt"]
    out = []
    for f in xs:
        x = A[0] - arx + 2 * arx * f
        rect = [(x - width / 2, A[1] - ary * 1.6), (x + width / 2, A[1] - ary * 1.6),
                (x + width / 2 + 4, A[1] + ary * 1.6), (x - width / 2 + 4, A[1] + ary * 1.6)]
        rect = [rot(p, A, tl) for p in rect]
        got = clip(rect, window)
        if got:
            out.append([[round(p[0], 2), round(p[1], 2)] for p in got])
    return out


def antenna_line(P, J, s):
    """Elbowed antenna centre line: up from the head, then forward."""
    x, y = J[f"antenna_{s}"]
    L = P["ant"]
    lean = 0 if s == "r" else -6
    elbow = (x + L * 0.18 + lean * 0.3, y - L * 0.55)
    tip = (x + L * 0.62 + lean, y - L * 0.78)
    return [(x - 1, y + 4), elbow, tip]


def draw_rounded(r, J, P):
    tr, hr = P["tr"], P["hr"]
    T, A, H = J["_t"], J["_a"], J["_h"]
    part(r, J, "hips").ellipse(A[0], A[1], P["arx"], P["ary"], "$body", rotate=P["tilt"])
    win = ellipse_points(A[0], A[1], P["arx"] - 1, P["ary"] - 1, 40, P["tilt"])
    for b in bands(P, J, win, (0.04, 0.3, 0.56), 13):
        r.poly(b, "$band", stroke="none")
    part(r, J, "thorax").circle(T[0], T[1], tr, "$fuzz")
    for s in ("l", "r"):
        fill = "$leg.shade" if s == "l" else "$leg"
        pts = antenna_line(P, J, s)
        part(r, J, f"antenna_{s}").poly(even(thick(pts, 5.5), 2.5), fill, smooth=True)
        r.circle(pts[-1][0], pts[-1][1], 5.5, fill)
    part(r, J, "head").circle(H[0], H[1], hr, "$fuzz")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.17, hr * 0.21, "$eye", stroke="none")
    r.circle(ex + hr * 0.07, ey - hr * 0.09, max(2.5, hr * 0.075), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.19, ey], [ex, ey + hr * 0.12], [ex + hr * 0.19, ey]], "$eye", 3.0)
    r.draw()
    part(r, J, "jaw")
    tx, ty = J["_tip"]
    part(r, J, "tail_1").poly(even([[tx + 6, ty - 5], [tx - 9, ty + 1], [tx + 6, ty + 5]], 2.5), "$leg",
                              smooth=True)
    legs_rounded(r, J, P)
    for kind in ("rest", "open", "down"):
        for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
            fore, hind = wings(P, J, s, kind)
            sel = part(r, J, f"wing_{s}") if kind == "rest" else _sel(r, f"wing_{s}").draw(kind)
            sel.poly(even(hind, 3), fill, smooth=True)
            r.poly(even(fore, 3), fill, smooth=True)
            part(r, J, f"wing_tip_{s}") if kind == "rest" else _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def legs_rounded(r, J, P):
    lw, leg = P["lw"], P["leg"]
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, y + 6], [x - 2, -leg * 0.55], lw / 2, lw / 2 - 0.5, lg)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y - 1], [x + 1, -4.5], lw / 2 - 0.5, lw / 2 - 1, lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 3.5, -4, 7, 4, lg)
        x, y = J[f"leg_front_{s}"]
        part(r, J, f"leg_front_{s}").capsule([x, y], [x + 11, -leg * 0.55], lw / 2 - 0.5, lw / 2 - 1, lg)
        r.capsule([x + 11, -leg * 0.55], [x + 15, -4.5], lw / 2 - 1, lw / 2 - 1.5, lg)
        r.ellipse(x + 18, -4, 6, 3.6, lg)
        x, y = J[f"leg_hind_{s}"]
        part(r, J, f"leg_hind_{s}").capsule([x, y], [x - 12, -leg * 0.6], lw / 2 + 0.5, lw / 2, lg)
        r.capsule([x - 12, -leg * 0.6], [x - 17, -4.5], lw / 2 - 0.5, lw / 2 - 1, lg)
        r.ellipse(x - 19, -4, 6, 3.6, lg)


def facet(cx, cy, rx, ry, n, rotate=0.0, phase=0.5):
    c, s = math.cos(math.radians(rotate)), math.sin(math.radians(rotate))
    out = []
    for i in range(n):
        t = math.tau * (i + phase) / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append([round(cx + x * c - y * s, 2), round(cy + x * s + y * c, 2)])
    return out


def draw_simple(r, J, P):
    tr, hr = P["tr"], P["hr"]
    T, A, H = J["_t"], J["_a"], J["_h"]
    ab = facet(A[0], A[1], P["arx"], P["ary"], 12, P["tilt"])
    part(r, J, "hips").poly(ab, "$body")
    _, dark = chord_split(ab, [A[0] - P["arx"] * 0.9, A[1] + P["ary"] * 1.1],
                          [A[0] + P["arx"] * 0.7, A[1] + P["ary"] * 0.2], least=5)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    for b in bands(P, J, facet(A[0], A[1], P["arx"] - 1, P["ary"] - 1, 12, P["tilt"]), (0.04, 0.3, 0.56), 12):
        r.poly(b, "$band", stroke="none")
    th = facet(T[0], T[1], tr, tr * 0.96, 9)
    part(r, J, "thorax").poly(th, "$fuzz")
    _, dark = chord_split(th, [T[0] - tr * 0.6, T[1] + tr * 1.1], [T[0] + tr * 1.1, T[1] + tr * 0.1], least=5)
    if dark:
        r.poly(dark, "$fuzz.shade", stroke="none")
    for s in ("l", "r"):
        fill = "$leg.shade" if s == "l" else "$leg"
        pts = antenna_line(P, J, s)
        part(r, J, f"antenna_{s}").poly(thick(pts, 5, join="mitre", cap="butt"), fill)
        r.poly(facet(pts[-1][0], pts[-1][1], 5.5, 5.5, 6), fill)
    hd = facet(H[0], H[1], hr, hr * 0.98, 10)
    part(r, J, "head").poly(hd, "$fuzz")
    _, dark = chord_split(hd, [H[0] - hr * 0.6, H[1] + hr * 1.1], [H[0] + hr * 1.2, H[1] + hr * 0.05], least=5)
    if dark:
        r.poly(dark, "$fuzz.shade", stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.18, hr * 0.21, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.17, ey], [ex, ey + hr * 0.09], [ex + hr * 0.17, ey]], "$eye", 2.6,
                          smooth=False)
    r.draw()
    mx, my = ex - hr * 0.05, ey + hr * 0.5
    r.part("mouth", [round(mx, 2), round(my, 2)], parent="head", std="mouth", z=10)
    r.line([[mx - hr * 0.32, my - 1.5], [mx, my + 1.6], [mx + hr * 0.32, my - 1.5]], "$line", 2.4, smooth=False)
    part(r, J, "jaw")
    tx, ty = J["_tip"]
    part(r, J, "tail_1").poly([[tx + 6, ty - 5], [tx - 10, ty + 1], [tx + 6, ty + 5]], "$leg")
    lw, leg = P["lw"], P["leg"]
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y + 6, x - 2, -leg * 0.55, lw, lw * 0.85), lg)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 2, x + 1, -4, lw * 0.85, lw * 0.7), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 4, 0], [x - 3, -6], [x + 6, -6], [x + 10, 0]], lg)
        x, y = J[f"leg_front_{s}"]
        part(r, J, f"leg_front_{s}").poly(quad(x, y, x + 11, -leg * 0.55, lw * 0.85, lw * 0.75), lg)
        r.poly(quad(x + 11, -leg * 0.55 - 2, x + 15, -4, lw * 0.75, lw * 0.6), lg)
        r.poly([[x + 11, 0], [x + 12, -5], [x + 20, -5], [x + 23, 0]], lg)
        x, y = J[f"leg_hind_{s}"]
        part(r, J, f"leg_hind_{s}").poly(quad(x, y, x - 12, -leg * 0.6, lw * 1.05, lw * 0.9), lg)
        r.poly(quad(x - 12, -leg * 0.6 - 2, x - 16, -4, lw * 0.85, lw * 0.65), lg)
        r.poly([[x - 23, 0], [x - 21, -5], [x - 13, -5], [x - 11, 0]], lg)
    for kind in ("rest", "open", "down"):
        for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
            fore, hind = wings(P, J, s, kind, facets=8)
            sel = part(r, J, f"wing_{s}") if kind == "rest" else _sel(r, f"wing_{s}").draw(kind)
            sel.poly(hind, fill)
            r.poly(fore, fill)
            part(r, J, f"wing_tip_{s}") if kind == "rest" else _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def draw_professional(r, J, P):
    tr, hr, arx, ary = P["tr"], P["hr"], P["arx"], P["ary"]
    T, A, H = J["_t"], J["_a"], J["_h"]
    tl = P["tilt"]
    loc = []
    for i in range(40):
        t = math.tau * i / 40
        x = arx * math.cos(t)
        k = 1.0 if x > 0 else 0.62 + 0.38 * (1 + x / arx) ** 0.5
        loc.append((A[0] + x, A[1] + ary * math.sin(t) * k))
    ab = [[round(p[0], 2), round(p[1], 2)] for p in (rot(q, A, tl) for q in loc)]
    part(r, J, "hips").poly(even(ab, 3), "$body", smooth=True)
    for b in bands(P, J, ab, (0.03, 0.25, 0.46, 0.65), 10):
        r.poly(b, "$band", stroke="none")
    r.poly(crescent(A[0] + arx * 0.15, A[1] - 1, arx * 0.72, ary - 4, 50, 135, ary * 0.3, rotate=tl), "$body.shade",
           stroke="none")
    r.ellipse(A[0] + arx * 0.35, A[1] - ary * 0.62, arx * 0.22, ary * 0.12, "$body.light", rotate=tl - 4,
              stroke="none")
    part(r, J, "thorax").poly(even([[round(p[0], 2), round(p[1], 2)] for p in ellipse_points(T[0], T[1], tr,
                                                                                       tr * 0.92, 32)], 3),
                              "$fuzz", smooth=True)
    r.poly(crescent(T[0], T[1], tr - 2, tr * 0.92 - 2, 30, 150, tr * 0.3), "$fuzz.shade", stroke="none")
    r.ellipse(T[0] - tr * 0.25, T[1] - tr * 0.6, tr * 0.32, tr * 0.12, "$fuzz.light", rotate=-20, stroke="none")
    for s in ("l", "r"):
        fill = "$leg.shade" if s == "l" else "$leg"
        pts = antenna_line(P, J, s)
        part(r, J, f"antenna_{s}").poly(thick(pts, 3), fill)
        r.circle(pts[-1][0], pts[-1][1], 2.6, fill)
    hd = [[H[0] + hr * 0.85, H[1] - hr * 0.55], [H[0] + hr * 1.1, H[1] + hr * 0.1], [H[0] + hr * 0.85, H[1] + hr * 0.8],
          [H[0] + hr * 0.2, H[1] + hr * 1.0], [H[0] - hr * 0.75, H[1] + hr * 0.55], [H[0] - hr * 0.9, H[1] - hr * 0.3],
          [H[0] - hr * 0.3, H[1] - hr * 0.95], [H[0] + hr * 0.4, H[1] - hr * 0.95]]
    part(r, J, "head").poly(even(fillet(hd, hr * 0.45, 6), 2.5), "$head", smooth=True)
    r.ellipse(H[0] - hr * 0.25, H[1] - hr * 0.62, hr * 0.36, hr * 0.12, "$head.light", rotate=-18, stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.2, hr * 0.28, "$eye", stroke="none")
    r.circle(ex + hr * 0.05, ey - hr * 0.1, hr * 0.07, "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.2, ey], [ex, ey + hr * 0.08], [ex + hr * 0.2, ey]], "$eye", 1.6)
    r.draw()
    part(r, J, "jaw")
    tx, ty = J["_tip"]
    part(r, J, "tail_1").poly([[tx + 5, ty - 3], [tx - 9, ty + 1.5], [tx + 5, ty + 3]], "$leg")
    lw, leg = P["lw"], P["leg"]
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y + 6, x - 3, -leg * 0.55, lw * 1.2, lw), lg)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x - 1, y - 1, x + 1, -3, lw, lw * 0.7), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly(quad(x, -1.8, x + 8, -1.6, 3.2, 2.2), lg)
        x, y = J[f"leg_front_{s}"]
        part(r, J, f"leg_front_{s}").poly(quad(x, y, x + 12, -leg * 0.55, lw * 1.1, lw * 0.9), lg)
        r.poly(quad(x + 12, -leg * 0.55 - 1, x + 15, -2, lw * 0.9, lw * 0.6), lg)
        r.poly(quad(x + 14, -1.8, x + 21, -1.6, 3.0, 2.0), lg)
        x, y = J[f"leg_hind_{s}"]
        part(r, J, f"leg_hind_{s}").poly(quad(x, y, x - 13, -leg * 0.62, lw * 1.3, lw * 1.1), lg)
        r.poly(quad(x - 13, -leg * 0.62 - 1, x - 17, -2, lw * 1.5, lw * 0.7), lg)
        r.poly(quad(x - 16, -1.8, x - 23, -1.6, 3.0, 2.0), lg)
    for kind in ("rest", "open", "down"):
        for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
            fore, hind = wings(P, J, s, kind)
            sel = part(r, J, f"wing_{s}") if kind == "rest" else _sel(r, f"wing_{s}").draw(kind)
            sel.poly(even(hind, 3), fill, smooth=True)
            r.poly(even(fore, 3), fill, smooth=True)
            for q in veins(P, J, s, kind, 2.2):
                r.poly(q, "$vein", stroke="none")
            part(r, J, f"wing_tip_{s}") if kind == "rest" else _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


COLOURS = {
    "rounded": {"body": "#ffcf2e", "fuzz": "#f0a030", "band": "#4a3020", "leg": "#6b4a32", "wing": "#dff1ff",
                "eye": "#2b2118", "line": "#5a3a10"},
    "simple": {"body": "#ffd23f", "fuzz": "#f0a838", "band": "#4a3020", "leg": "#6b4a32", "wing": "#dff1ff",
               "eye": "#2b2118", "line": "#7a5414"},
    "professional": {"body": "#e2b843", "fuzz": "#c98d3e", "head": "#8a5a30", "band": "#3e2a1c", "leg": "#7a5440",
                     "wing": "#e4eef5", "vein": "#a9bccb", "eye": "#262b33", "line": "#5a4418"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Honeybee", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    up = {"wing_r": {"swap": "open"}, "wing_l": {"swap": "open"},
          "wing_tip_r": {"swap": "open"}, "wing_tip_l": {"swap": "open"}}
    r.state("wings_open", up)
    r.state("wings_folded", {k: {"swap": "plain"} for k in up})
    r.data["gait"] = "hop"
    r.data["merge_outline"] = ["thorax", "leg_upper_r", "leg_upper_l", "leg_front_r", "leg_front_l", "leg_hind_r",
                               "leg_hind_l", "tail_1"]
    r.data["description"] = (f"{style.capitalize()} honeybee, side view facing right: striped golden abdomen, fuzzy "
                             "amber thorax and head, elbowed antennae, six short legs, pale wings folded over the "
                             "back; flaps and flies; state wings_open.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "honeybee"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"honeybee-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
