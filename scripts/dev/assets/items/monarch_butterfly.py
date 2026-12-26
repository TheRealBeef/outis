#!/usr/bin/env python3
"""The monarch butterfly (1FACC tier 3) in every style (rounded, simple, professional) from ONE shared
structure (asset prompt, Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own
draw_<style>(r, J, P) + build(style). Only the skeleton (part ids, parents, z), joint names and metadata are
shared; every style builds its own bodies and wings (rounded soft lobes and pills, simple straight-cut card,
professional real monarch contours).

    python scripts/dev/assets/items/monarch_butterfly.py                        # every style: check sheets
    python scripts/dev/assets/items/monarch_butterfly.py --style simple --save  # check, save when clear

Bird template, plan insect (one skeleton for winged bugs: antenna_* / leg_front_* / leg_hind_* beside the standard
middle legs, as butterfly / honeybee): perched side view facing right. Thorax = hips, abdomen = tail_1, round head
with two clubbed antennae (far one in shade), six thin black legs. Each wing = a long forewing with a blunt-pointed
apex + a round hindwing from the shoulder; the monarch tell = orange cells between bold black veins, a black border
with white dots, a black forewing tip; the body is black dotted white. Rest = wings spread in a wide V (near wing
up-back, far wing fanned up-forward behind it); "open" = clapped up (upstroke, also the closed state), "down" =
swept below (downstroke). Rig coords face right, y down, ground at y 0, x 0 under the thorax; _r near (z > 0).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, ellipse_points, even, ribbon, soft, thick  # noqa: E402

META = dict(id="monarch_butterfly", name="monarch butterfly", emoji="1FACC", group="animals_nature",
            subgroup="animal-bug", kind="creature", template="bird", plan="insect", drawn="side", main="wing",
            tier=3, size_cm={"h": 7, "w": 7.5},
            tags=["monarch butterfly", "monarch", "butterfly", "insect", "bug", "wings", "migration", "garden",
                  "flying", "pollinator"])

SKELETON = {
    "hips": (None, 0), "neck": ("hips", 1), "head": ("neck", 6), "eye_r": ("head", 9), "jaw": ("head", 8),
    "antenna_l": ("head", -2), "antenna_r": ("head", 7),
    "leg_front_l": ("hips", -15), "leg_hind_l": ("hips", -16), "leg_front_r": ("hips", 3), "leg_hind_r": ("hips", 3),
    "tail_1": ("hips", -1),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
STD = {k for k in SKELETON if not k.startswith(("antenna_", "leg_front_", "leg_hind_"))}
PROPS = {
    "rounded": {"leg": 13, "bl": 13, "bh": 8, "hr": 9.5, "al": 34, "ant": 30, "far": 10, "wl": 80, "ww": 62},
    "simple": {"leg": 13, "bl": 13, "bh": 7.5, "hr": 9, "al": 36, "ant": 30, "far": 10, "wl": 82, "ww": 62},
    "professional": {"leg": 12, "bl": 11, "bh": 6, "hr": 6, "al": 40, "ant": 32, "far": 9, "wl": 90, "ww": 64},
}
WING_ANG = {"rest": {False: -118, True: -66}, "open": {False: -95, True: -105}, "down": {False: 112, True: 130}}


def joints(P):
    leg, bl, bh, hr = P["leg"], P["bl"], P["bh"], P["hr"]
    cy = -(leg + bh)
    hc = (bl + hr * 0.7, cy - hr * 0.35)
    J = {"hips": (0, cy), "_c": (0, cy), "_hc": hc, "neck": (bl * 0.8, cy - bh * 0.1),
         "head": (bl * 0.85, cy), "eye_r": (hc[0] + hr * 0.38, hc[1] - hr * 0.12),
         "jaw": (hc[0] + hr * 0.8, hc[1] + hr * 0.4), "tail_1": (-bl * 0.55, cy + bh * 0.1),
         "antenna_r": (hc[0] + hr * 0.25, hc[1] - hr * 0.8), "antenna_l": (hc[0] + hr * 0.02, hc[1] - hr * 0.86)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (bl * 0.05 + dx, cy - bh * 0.75 + (-2 if s == "l" else 0))
        J[f"wing_tip_{s}"] = (J[f"wing_{s}"][0] - P["wl"] * 0.2, J[f"wing_{s}"][1] - P["wl"] * 0.95)
        lx = bl * 0.25 + dx * 0.5
        J[f"leg_upper_{s}"] = (lx, cy + bh * 0.55)
        J[f"leg_lower_{s}"] = (lx + 3, -leg * 0.45)
        J[f"foot_{s}"] = (lx + 5, -2)
        J[f"leg_front_{s}"] = (bl * 0.7 + dx * 0.5, cy + bh * 0.5)
        J[f"leg_hind_{s}"] = (-bl * 0.45 + dx * 0.5, cy + bh * 0.6)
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
    dx, dy = x1 - x0, y1 - y0
    n = math.hypot(dx, dy) or 1
    nx, ny = -dy / n, dx / n
    return [[x0 + nx * w0 / 2, y0 + ny * w0 / 2], [x1 + nx * w1 / 2, y1 + ny * w1 / 2],
            [x1 - nx * w1 / 2, y1 - ny * w1 / 2], [x0 - nx * w0 / 2, y0 - ny * w0 / 2]]


def frame(P, J, s, kind):
    """(a, b) -> rig point for wing s in drawing kind (a along the axis 0 -> apex 1, b towards the trailing side)."""
    L, W = P["wl"], P["ww"]
    sx, sy = J[f"wing_{s}"]
    ang = math.radians(WING_ANG[kind][s == "l"])
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if nx > 0:
        nx, ny = -nx, -ny

    def at(a, b):
        return [round(sx + ux * a * L + nx * b * W, 2), round(sy + uy * a * L + ny * b * W, 2)]
    return at


def band(at, lobe, idx, centre, depth):
    """A border band along lobe points idx (a, b), `depth` px deep towards centre (a number or one per point)."""
    rim = [at(*lobe[i]) for i in idx]
    cx, cy = at(*centre)
    ds = depth if isinstance(depth, (list, tuple)) else [depth] * len(rim)
    inner = []
    for (x, y), d in zip(rim, ds):
        n = math.hypot(cx - x, cy - y) or 1
        inner.append([round(x + (cx - x) / n * d, 2), round(y + (cy - y) / n * d, 2)])
    return rim, inner


def soft_band(outline, start, end, centre, depth):
    """A border band along a smooth closed outline from the point nearest `start` to the one nearest `end`
    (forward), `depth(t)` px deep towards centre (t = 0 -> 1 along the run)."""
    n = len(outline)
    i0 = min(range(n), key=lambda i: math.dist(outline[i], start))
    i1 = min(range(n), key=lambda i: math.dist(outline[i], end))
    run = [outline[(i0 + k) % n] for k in range((i1 - i0) % n + 1)]
    cx, cy = centre
    inner = []
    for k, (x, y) in enumerate(run):
        d = depth(k / max(1, len(run) - 1))
        m = math.hypot(cx - x, cy - y) or 1
        inner.append([round(x + (cx - x) / m * d, 2), round(y + (cy - y) / m * d, 2)])
    return [list(p) for p in run], inner


def wing_parts(r, J, P, fn):
    """Each wing into its own part: rest (plain) + open + down; empty tips."""
    for s in ("l", "r"):
        part(r, J, f"wing_{s}")
        fn(r, J, P, "rest", s)
        part(r, J, f"wing_tip_{s}")
    for kind in ("open", "down"):
        for s in ("l", "r"):
            _sel(r, f"wing_{s}").draw(kind)
            fn(r, J, P, kind, s)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


R_FORE = [(0.0, -0.04), (0.3, -0.16), (0.7, -0.18), (0.98, -0.06), (0.96, 0.26), (0.74, 0.46), (0.46, 0.52),
          (0.18, 0.38)]
R_HIND = [(0.08, 0.2), (0.42, 0.42), (0.58, 0.68), (0.5, 0.94), (0.22, 0.98), (0.02, 0.76), (-0.02, 0.48)]


def wings_rounded(r, J, P, kind, s):
    at = frame(P, J, s, kind)
    far = s == "l"
    fill = "$wing.shade" if far else "$wing"
    hind = soft([at(a, b) for a, b in R_HIND], 14, 28)
    fore = soft([at(a, b) for a, b in R_FORE], 14, 30)
    r.poly(hind, fill, smooth=True)
    r.poly(fore, fill, smooth=True)
    rim, inner = soft_band(hind, at(0.42, 0.42), at(0.02, 0.76), at(0.2, 0.62), lambda t: 8)
    r.poly(even(rim + inner[::-1], 2.5), "$vein", smooth=True, stroke="none")
    rim2, inner2 = soft_band(fore, at(0.55, -0.16), at(0.5, 0.5), at(0.4, 0.2),
                             lambda t: 8 + 5 * math.sin(math.pi * min(1, t * 1.6)))
    r.poly(even(rim2 + inner2[::-1], 2.5), "$vein", smooth=True, stroke="none")
    for pts in (((0.12, 0.1), (0.62, 0.1)), ((0.14, 0.24), (0.66, 0.4)), ((0.08, 0.5), (0.32, 0.8))):
        r.poly(thick([at(*p) for p in pts], 4.2), "$vein", stroke="none")
    if not far:
        for rm, inn, ts in ((rim2, inner2, (0.22, 0.5)), (rim, inner, (0.35, 0.7))):
            for t in ts:
                k = int(t * (len(rm) - 1))
                (x0, y0), (x1, y1) = rm[k], inn[k]
                r.circle((x0 + x1) / 2, (y0 + y1) / 2, 3.0, "$spot", stroke="none")


def draw_rounded(r, J, P):
    bl, bh, hr = P["bl"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx, cy, bl, bh, "$body")
    r.circle(cx + bl * 0.25, cy - bh * 0.3, 2.4, "$spot", stroke="none")
    part(r, J, "neck")
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").capsule([tx + 4, ty], [tx - P["al"], ty - 4], bh * 0.9, bh * 0.55, "$body")
    for s in ("l", "r"):
        ax, ay = J[f"antenna_{s}"]
        fill = "$body.shade" if s == "l" else "$body"
        L = P["ant"] * (0.92 if s == "l" else 1.0)
        pts = [[ax, ay], [ax + L * 0.25, ay - L * 0.5], [ax + L * 0.55, ay - L * 0.82]]
        part(r, J, f"antenna_{s}").poly(even(ribbon(even(pts, 4, False), 4.2, 3.4), 2), fill, smooth=True)
        r.circle(pts[-1][0] + 1, pts[-1][1] - 1, 4.6, fill)
    part(r, J, "head").circle(hx, hy, hr, "$body")
    r.circle(hx - hr * 0.45, hy - hr * 0.45, 2.2, "$spot", stroke="none")
    r.line([[hx + hr * 0.3, hy + hr * 0.45], [hx + hr * 0.52, hy + hr * 0.56], [hx + hr * 0.74, hy + hr * 0.45]],
           "$line", 2.6)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.24, hr * 0.28, "$eye", stroke="none")
    r.circle(ex + hr * 0.07, ey - hr * 0.09, max(2.0, hr * 0.09), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.2, ey], [ex, ey + hr * 0.12], [ex + hr * 0.2, ey]], "$eye", 2.8)
    r.draw()
    part(r, J, "jaw")
    for s in ("l", "r"):
        lg = "$body.shade" if s == "l" else "$body"
        x, y = J[f"leg_upper_{s}"]
        lx, ly = J[f"leg_lower_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, y], [lx, ly], 3.6, 3.2, lg)
        fx, fy = J[f"foot_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([lx, ly], [fx, fy - 1], 3.2, 2.8, lg)
        part(r, J, f"foot_{s}").ellipse(fx + 2, -2.6, 4.6, 2.6, lg)
    for s in ("l", "r"):
        lg = "$body.shade" if s == "l" else "$body"
        for pid, dx in ((f"leg_front_{s}", 9), (f"leg_hind_{s}", -10)):
            x, y = J[pid]
            kx, ky = x + dx * 0.7, y * 0.45
            part(r, J, pid).capsule([x, y], [kx, ky], 3.0, 3.0, lg)
            r.capsule([kx, ky], [x + dx, -1.5], 2.6, 2.4, lg)
    wing_parts(r, J, P, wings_rounded)


S_FORE = [(0.0, -0.03), (0.6, -0.17), (0.94, -0.1), (1.02, 0.08), (0.86, 0.4), (0.48, 0.5), (0.08, 0.24)]
S_HIND = [(0.12, 0.18), (0.52, 0.52), (0.56, 0.8), (0.34, 0.96), (0.08, 0.82), (-0.02, 0.46)]
SIMPLE_HEAD = [(0.98, -0.2), (1.0, 0.25), (0.72, 0.72), (0.2, 0.98), (-0.45, 0.9), (-0.92, 0.42), (-0.98, -0.2),
               (-0.62, -0.78), (0.0, -1.0), (0.62, -0.8)]
SIMPLE_THORAX = [(1.0, -0.3), (0.85, 0.75), (0.1, 1.0), (-0.85, 0.8), (-1.0, 0.0), (-0.7, -0.85), (0.3, -1.0)]


def _at(pts, cx, cy, sx, sy):
    return [[round(cx + x * sx, 2), round(cy + y * sy, 2)] for x, y in pts]


def wings_simple(r, J, P, kind, s):
    at = frame(P, J, s, kind)
    far = s == "l"
    fill = "$wing.shade" if far else "$wing"
    hind = [at(a, b) for a, b in S_HIND]
    fore = [at(a, b) for a, b in S_FORE]
    r.poly(hind, fill)
    r.poly(fore, fill)
    if not far:
        _, low = chord_split(hind, at(0.56, 0.66), at(0.0, 1.05), least=4)
        if low:
            r.poly(low, "$wing.shade", stroke="none")
    rim, inner = band(at, S_HIND, [1, 2, 3, 4], (0.2, 0.55), 8)
    rim2, inner2 = band(at, S_FORE, [1, 2, 3, 4, 5], (0.4, 0.2), [8, 12, 12, 8, 7])
    for pts in (((0.1, 0.1), (0.6, 0.08)), ((0.12, 0.22), (0.7, 0.38)), ((0.08, 0.46), (0.36, 0.8))):
        r.poly(thick([at(*p) for p in pts], 4.0, join="mitre", cap="butt"), "$vein", stroke="none")
    for (rm, inn), spots in (((rim, inner), [(1, 0.5), (2, 0.5)]), ((rim2, inner2), [(1, 0.55), (2, 0.45), (3, 0.5)])):
        poly = rm + inn[::-1]
        holes = []
        if not far:
            for i, t in spots:
                (x0, y0), (x1, y1) = rm[i], inn[i]
                x, y, d = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, 2.6
                holes.append([[x - d, y - d], [x + d, y - d], [x + d, y + d], [x - d, y + d]])
            r.poly(poly, "$spot", stroke="none")
        r.poly(poly, "$vein", stroke="none", holes=holes or None)


def draw_simple(r, J, P):
    bl, bh, hr = P["bl"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    th = _at(SIMPLE_THORAX, cx, cy, bl, bh)
    part(r, J, "hips").poly(th, "$body")
    _, dark = chord_split(th, [cx - bl, cy + bh * 0.5], [cx + bl, cy + bh * 0.1], least=4)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    part(r, J, "neck")
    tx, ty = J["tail_1"]
    al = P["al"]
    abd = [[tx + 4, ty - bh * 0.8], [tx - al * 0.55, ty - bh * 0.55], [tx - al, ty + 3], [tx - al * 0.6, ty + bh * 0.8],
           [tx + 4, ty + bh * 0.85]]
    part(r, J, "tail_1").poly(abd, "$body")
    _, dark = chord_split(abd, [tx - al * 0.9, ty + bh * 0.1], [tx + 6, ty + bh * 0.55], least=4)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    for s in ("l", "r"):
        ax, ay = J[f"antenna_{s}"]
        fill = "$body.shade" if s == "l" else "$body"
        L = P["ant"] * (0.92 if s == "l" else 1.0)
        tip = [ax + L * 0.55, ay - L * 0.85]
        part(r, J, f"antenna_{s}").poly(quad(ax, ay, tip[0], tip[1], 3.6, 2.8), fill)
        r.poly([[tip[0] - 4, tip[1] + 2], [tip[0] - 2, tip[1] - 4], [tip[0] + 4, tip[1] - 5], [tip[0] + 4.5, tip[1] + 1],
                [tip[0] + 0.5, tip[1] + 3.5]], fill)
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$body")
    _, dark = chord_split(head, [hx - hr * 0.8, hy + hr * 1.0], [hx + hr * 1.2, hy + hr * 0.1], least=4)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.line([[hx + hr * 0.28, hy + hr * 0.42], [hx + hr * 0.5, hy + hr * 0.52], [hx + hr * 0.72, hy + hr * 0.4]],
           "$line", 2.4, smooth=False)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.22, hr * 0.25, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.08], [ex + hr * 0.18, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    part(r, J, "jaw")
    for s in ("l", "r"):
        lg = "$body.shade" if s == "l" else "$body"
        x, y = J[f"leg_upper_{s}"]
        lx, ly = J[f"leg_lower_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y - 2, lx, ly, 6, 5), lg)
        fx, fy = J[f"foot_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(lx, ly - 1, fx, fy, 5, 4), lg)
        part(r, J, f"foot_{s}").poly([[fx - 2, 0], [fx - 1, -4], [fx + 5, -4], [fx + 7, 0]], lg)
    for s in ("l", "r"):
        lg = "$body.shade" if s == "l" else "$body"
        for pid, dx in ((f"leg_front_{s}", 9), (f"leg_hind_{s}", -10)):
            x, y = J[pid]
            kx, ky = x + dx * 0.7, y * 0.45
            part(r, J, pid).poly(quad(x, y, kx, ky, 4.4, 3.4), lg)
            r.poly(quad(kx, ky + 0.5, x + dx, 0, 3.4, 2.8), lg)
    wing_parts(r, J, P, wings_simple)


P_FORE = [(0.0, -0.03), (0.22, -0.11), (0.5, -0.15), (0.78, -0.13), (0.95, -0.07), (1.02, 0.02), (0.99, 0.13),
          (0.9, 0.28), (0.78, 0.4), (0.6, 0.47), (0.4, 0.46), (0.2, 0.34), (0.05, 0.16)]
P_HIND = [(0.1, 0.18), (0.3, 0.34), (0.46, 0.48), (0.55, 0.62), (0.56, 0.76), (0.49, 0.89), (0.36, 0.96),
          (0.2, 0.95), (0.08, 0.84), (0.0, 0.66), (-0.02, 0.44)]
P_VEINS_FORE = [((0.04, 0.06), (0.94, -0.06)), ((0.06, 0.12), (0.5, 0.14), (0.98, 0.1)),
                ((0.5, 0.14), (0.9, 0.26)), ((0.06, 0.2), (0.46, 0.26), (0.78, 0.38)),
                ((0.46, 0.26), (0.58, 0.44)), ((0.06, 0.24), (0.34, 0.42))]
P_VEINS_HIND = [((0.04, 0.4), (0.3, 0.5), (0.52, 0.66)), ((0.3, 0.5), (0.5, 0.84)),
                ((0.04, 0.46), (0.28, 0.62), (0.32, 0.92)), ((0.28, 0.62), (0.14, 0.9)),
                ((0.02, 0.5), (0.04, 0.78))]


def wings_pro(r, J, P, kind, s):
    at = frame(P, J, s, kind)
    far = s == "l"
    fill = "$wing.shade" if far else "$wing"
    hind = [at(a, b) for a, b in P_HIND]
    fore = [at(a, b) for a, b in P_FORE]
    r.poly(even(hind, 2.5), fill, smooth=True)
    r.poly(even(fore, 2.5), fill, smooth=True)
    if not far:
        sh = [at(a, b) for a, b in ((0.5, 0.6), (0.54, 0.76), (0.47, 0.88), (0.34, 0.94), (0.2, 0.93), (0.3, 0.8))]
        r.poly(even(sh, 2), "$wing.shade", smooth=True, stroke="none")
    for veins in ((P_VEINS_FORE[:3], P_VEINS_HIND[:2]) if far else (P_VEINS_FORE, P_VEINS_HIND)):
        for v in veins:
            r.poly(even(ribbon([at(*p) for p in v], 2.2, 1.8), 1.5), "$vein", smooth=True, stroke="none")
    hind_o, fore_o = even(hind, 2.5), even(fore, 2.5)
    rim, inner = soft_band(hind_o, at(0.46, 0.48), at(0.0, 0.66), at(0.22, 0.6), lambda t: 7)
    rim2, inner2 = soft_band(fore_o, at(0.78, -0.13), at(0.4, 0.46), at(0.4, 0.18),
                             lambda t: 6 + 8 * math.sin(math.pi * min(1, t * 1.4)))
    for rm, inn, rows, cnt in ((rim, inner, (0.3, 0.72), 6), (rim2, inner2, (0.28, 0.66), 8)):
        poly = rm + inn[::-1]
        holes = []
        if not far:
            step = max(1, len(rm) // cnt)
            for k in range(step // 2, len(rm) - 1, step):
                (x0, y0), (x1, y1) = rm[k], inn[k]
                for t in rows:
                    holes.append(ellipse_points(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, 1.2, 1.2, 10))
            r.poly(poly, "$spot", stroke="none")
        r.poly(poly, "$vein", stroke="none", holes=holes or None)
    if far:
        return
    gx, gy = at(0.45, 0.02)
    r.ellipse(gx, gy, P["ww"] * 0.14, P["ww"] * 0.028, "$wing.light", rotate=WING_ANG[kind][False], stroke="none")


def draw_professional(r, J, P):
    bl, bh, hr = P["bl"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    thorax = [[cx + bl * 1.0, cy - bh * 0.2], [cx + bl * 0.7, cy + bh * 0.85], [cx - bl * 0.3, cy + bh * 1.0],
              [cx - bl * 1.0, cy + bh * 0.4], [cx - bl * 0.9, cy - bh * 0.6], [cx + bl * 0.1, cy - bh * 1.05],
              [cx + bl * 0.8, cy - bh * 0.8]]
    part(r, J, "hips").poly(even(thorax, 2.5), "$body", smooth=True)
    for dx, dy in ((0.35, -0.35), (-0.25, -0.45)):
        r.circle(cx + bl * dx, cy + bh * dy, 1.1, "$spot", stroke="none")
    part(r, J, "neck")
    tx, ty = J["tail_1"]
    al = P["al"]
    abd = [[tx + 4, ty - bh * 0.75], [tx - al * 0.4, ty - bh * 0.7], [tx - al * 0.85, ty - bh * 0.2], [tx - al, ty + 2],
           [tx - al * 0.85, ty + bh * 0.55], [tx - al * 0.4, ty + bh * 0.9], [tx + 4, ty + bh * 0.8]]
    part(r, J, "tail_1").poly(even(abd, 2.5), "$body", smooth=True)
    r.poly(even([[tx, ty + bh * 0.35], [tx - al * 0.6, ty + bh * 0.5], [tx - al * 0.85, ty + bh * 0.25],
                 [tx - al * 0.55, ty + bh * 0.75], [tx, ty + bh * 0.72]], 1.5), "$body.shade", smooth=True,
           stroke="none")
    for s in ("l", "r"):
        ax, ay = J[f"antenna_{s}"]
        fill = "$body.shade" if s == "l" else "$body"
        L = P["ant"] * (0.92 if s == "l" else 1.0)
        pts = [[ax, ay], [ax + L * 0.3, ay - L * 0.5], [ax + L * 0.6, ay - L * 0.82]]
        part(r, J, f"antenna_{s}").poly(even(ribbon(pts, 2.6, 2.0), 1.5), fill, smooth=True)
        r.ellipse(pts[-1][0] + 1, pts[-1][1] - 1.5, 2.6, 3.4, fill, rotate=35)
    head = [[hx + hr * 0.95, hy - hr * 0.2], [hx + hr * 1.0, hy + hr * 0.3], [hx + hr * 0.6, hy + hr * 0.85],
            [hx - hr * 0.1, hy + hr * 1.0], [hx - hr * 0.8, hy + hr * 0.6], [hx - hr * 1.0, hy - hr * 0.1],
            [hx - hr * 0.55, hy - hr * 0.85], [hx + hr * 0.25, hy - hr * 1.0], [hx + hr * 0.75, hy - hr * 0.65]]
    part(r, J, "head").poly(even(head, 2.2), "$body", smooth=True)
    r.ellipse(hx - hr * 0.35, hy - hr * 0.55, hr * 0.32, hr * 0.12, "$body.light", rotate=-30, stroke="none")
    r.circle(hx - hr * 0.55, hy + hr * 0.2, 1.1, "$spot", stroke="none")
    r.line([[hx + hr * 0.36, hy + hr * 0.5], [hx + hr * 0.56, hy + hr * 0.58], [hx + hr * 0.76, hy + hr * 0.46]],
           "$line", 1.6)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.2, hr * 0.24, "$eye", stroke="none")
    r.circle(ex + hr * 0.06, ey - hr * 0.08, max(0.9, hr * 0.09), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.2, ey], [ex, ey + hr * 0.08], [ex + hr * 0.2, ey]], "$eye", 1.6)
    r.draw()
    part(r, J, "jaw")
    for s in ("l", "r"):
        lg = "$body.shade" if s == "l" else "$body"
        x, y = J[f"leg_upper_{s}"]
        lx, ly = J[f"leg_lower_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y - 2, lx, ly, 3.6, 2.8), lg)
        fx, fy = J[f"foot_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(lx, ly - 1, fx, fy, 2.8, 2.2), lg)
        part(r, J, f"foot_{s}").poly(quad(fx - 1, fy, fx + 5, 0, 2.4, 1.6), lg)
    for s in ("l", "r"):
        lg = "$body.shade" if s == "l" else "$body"
        for pid, dx in ((f"leg_front_{s}", 9), (f"leg_hind_{s}", -10)):
            x, y = J[pid]
            kx, ky = x + dx * 0.7, y * 0.45
            part(r, J, pid).poly(quad(x, y, kx, ky, 2.6, 1.8), lg)
            r.poly(quad(kx, ky + 0.5, x + dx, 0, 1.8, 1.5), lg)
    wing_parts(r, J, P, wings_pro)


COLOURS = {
    "rounded": {"wing": "#ff7a2e", "vein": "#2b2118", "spot": "#ffffff", "body": "#5f6570", "eye": "#1e1a16",
                "line": "#5a2410"},
    "simple": {"wing": "#ff9a2e", "vein": "#2b2118", "spot": "#ffffff", "body": "#5f6570", "eye": "#1e1a16",
               "line": "#994f00"},
    "professional": {"wing": "#d9843a", "vein": "#262b33", "spot": "#f8f6f0", "body": "#656b76", "eye": "#15181d",
                     "line": "#573417"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Monarch butterfly", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("open", {"wing_r": {"swap": "plain"}, "wing_l": {"swap": "plain"}})
    r.state("closed", {"wing_r": {"swap": "open"}, "wing_l": {"swap": "open"}})
    r.data["merge_outline"] = ["leg_upper_r", "leg_upper_l", "tail_1", "antenna_l"]
    r.data["description"] = (f"{style.capitalize()} monarch butterfly perched, side view facing right: orange wings "
                             "with bold black veins, a black border dotted white and a black forewing tip, spread in "
                             "a wide V; black body dotted white, clubbed antennae; flaps and flies; states open / "
                             "closed.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "monarch_butterfly"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"monarch_butterfly-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
