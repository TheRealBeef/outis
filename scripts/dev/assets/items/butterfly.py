#!/usr/bin/env python3
"""The butterfly (1F98B) in every style (rounded, simple, professional) from ONE shared structure (asset
prompt, Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bat.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared;
every style builds its own bodies (rounded blobs and pills, simple straight-cut card, professional real contours).

    python scripts/dev/assets/items/butterfly.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/butterfly.py --style simple --save  # check, and save when the self-check is clear

Bird template (plan perching: a butterfly flaps and flies with the winged clips): perched side view facing right.
Thorax = hips, abdomen = tail_1, round head with two clubbed antennae (own parts, far one in shade), short legs.
Each wing = forewing + hindwing lobe from the shoulder (the notch between them survives smoothing). Rest = wings
raised in a narrow V over the back (far wing fanned behind); "open" = clapped up (upstroke, also the "closed"
state), "down" = swept below (downstroke). Colour variant blue recolours the wings.
Rig coords face right, y down, ground at y 0, x 0 under the thorax; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, even, ribbon  # noqa: E402

META = dict(id="butterfly", name="butterfly", emoji="1F98B", group="animals_nature", subgroup="animal-bug",
            tags=["butterfly", "insect", "bug", "wings", "garden", "spring", "flying"], kind="creature",
            template="bird", plan="insect", drawn="side", main="wing", tier=1, size_cm={"h": 5, "w": 5.2})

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
    "rounded": {"leg": 13, "bl": 13, "bh": 8, "hr": 9.5, "al": 36, "ant": 30, "far": 10, "wl": 74, "ww": 60},
    "simple": {"leg": 13, "bl": 13, "bh": 7.5, "hr": 9, "al": 36, "ant": 30, "far": 10, "wl": 76, "ww": 60},
    "professional": {"leg": 12, "bl": 11, "bh": 6, "hr": 6, "al": 42, "ant": 32, "far": 9, "wl": 84, "ww": 64},
}
NONE = {"stroke": "none"}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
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
    """A tapered limb quad from to."""
    dx, dy = x1 - x0, y1 - y0
    n = math.hypot(dx, dy) or 1
    nx, ny = -dy / n, dx / n
    return [[x0 + nx * w0 / 2, y0 + ny * w0 / 2], [x1 + nx * w1 / 2, y1 + ny * w1 / 2],
            [x1 - nx * w1 / 2, y1 - ny * w1 / 2], [x0 - nx * w0 / 2, y0 - ny * w0 / 2]]


WING_ANG = {"rest": {False: -112, True: -70}, "open": {False: -94, True: -106}, "down": {False: 112, True: 130}}
FORE = [(0.0, -0.02), (0.25, -0.12), (0.6, -0.15), (0.88, -0.1), (1.0, 0.04), (0.98, 0.24), (0.86, 0.42),
        (0.64, 0.52), (0.36, 0.46), (0.1, 0.26)]
HIND = [(0.14, 0.12), (0.4, 0.36), (0.56, 0.52), (0.57, 0.72), (0.46, 0.88), (0.26, 0.92), (0.08, 0.76),
        (-0.02, 0.42)]
FORE_CUT = [(0.0, -0.02), (0.55, -0.16), (0.92, -0.1), (1.0, 0.1), (0.88, 0.42), (0.6, 0.52), (0.1, 0.26)]
HIND_CUT = [(0.14, 0.12), (0.55, 0.5), (0.55, 0.78), (0.32, 0.92), (0.08, 0.78), (-0.02, 0.42)]


def frame(P, J, s, kind):
    """(a, b) -> rig point for wing s in drawing kind."""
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


def extra_legs(r, J, style):
    """Front and hind leg pairs (the insect plan's own parts): thin, two segments, feet on the ground."""
    w0, w1 = {"rounded": (3.0, 2.6), "simple": (4.4, 3.4), "professional": (2.6, 1.8)}[style]
    for s in ("l", "r"):
        lg = "$body.shade" if s == "l" else "$body"
        for pid, dx in ((f"leg_front_{s}", 9), (f"leg_hind_{s}", -10)):
            x, y = J[pid]
            kx, ky = x + dx * 0.7, y * 0.45
            fx = x + dx
            part(r, J, pid)
            if style == "rounded":
                r.capsule([x, y], [kx, ky], w0, w0, lg)
                r.capsule([kx, ky], [fx, -1.5], w1, w1 * 0.9, lg)
            else:
                r.poly(quad(x, y, kx, ky, w0, w1), lg)
                r.poly(quad(kx, ky + 0.5, fx, 0, w1, w1 * 0.8), lg)


def shrink(pts, k):
    """A polygon scaled about its centroid (an inset panel inside a convex wing lobe)."""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return [[round(cx + (x - cx) * k, 2), round(cy + (y - cy) * k, 2)] for x, y in pts]


SIMPLE_HEAD = [(0.98, -0.2), (1.0, 0.25), (0.72, 0.72), (0.2, 0.98), (-0.45, 0.9), (-0.92, 0.42), (-0.98, -0.2),
               (-0.62, -0.78), (0.0, -1.0), (0.62, -0.8)]
SIMPLE_THORAX = [(1.0, -0.3), (0.85, 0.75), (0.1, 1.0), (-0.85, 0.8), (-1.0, 0.0), (-0.7, -0.85), (0.3, -1.0)]


def _at(pts, cx, cy, sx, sy):
    return [[round(cx + x * sx, 2), round(cy + y * sy, 2)] for x, y in pts]


def wings_simple(r, J, P, kind, only):
    ww = P["ww"]
    for s in (only,):
        at = frame(P, J, s, kind)
        fill = "$wing.shade" if s == "l" else "$wing"
        hind = [at(a, b) for a, b in HIND_CUT]
        fore = [at(a, b) for a, b in FORE_CUT]
        r.poly(hind, fill)
        r.poly(fore, fill)
        if s == "r":
            _, tip = chord_split(fore, at(0.72, -0.4), at(0.98, 0.62), least=4)
            _, low = chord_split(hind, at(0.6, 0.62), at(0.12, 1.1), least=4)
            if low:
                r.poly(low, "$wing.shade", stroke="none")
            if tip:
                r.poly(tip, "$edge", stroke="none")
            for (a, b), k in (((0.5, 0.2), 0.07), ((0.3, 0.62), 0.075)):
                x, y = at(a, b)
                d = ww * k
                r.poly([[x, y - d], [x + d * 0.8, y], [x, y + d], [x - d * 0.8, y]], "$spot", stroke="none")


def draw_simple(r, J, P):
    bl, bh, hr = P["bl"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").poly(_at(SIMPLE_THORAX, cx, cy, bl, bh), "$body")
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
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.2, hr * 0.23, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 2.4,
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
    extra_legs(r, J, "simple")
    for s in ("l", "r"):
        part(r, J, f"wing_{s}")
        wings_simple(r, J, P, "rest", only=s)
        part(r, J, f"wing_tip_{s}")
    for kind in ("open", "down"):
        for s in ("l", "r"):
            _sel(r, f"wing_{s}").draw(kind)
            wings_simple(r, J, P, kind, only=s)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def wings_pro(r, J, P, kind, s):
    ww = P["ww"]
    at = frame(P, J, s, kind)
    fill = "$wing.shade" if s == "l" else "$wing"
    hind = [at(a, b) for a, b in HIND]
    fore = [at(a, b) for a, b in FORE]
    r.poly(even(hind, 2.5), fill, smooth=True)
    r.poly(even(fore, 2.5), fill, smooth=True)
    edge = "$edge.shade" if s == "l" else "$edge"
    for lobe, (i0, i1) in ((HIND, (2, 7)), (FORE, (2, 8))):
        rim = shrink([at(a, b) for a, b in lobe], 0.97)[i0:i1]
        cx, cy = at(0.1, 0.3)
        inner = [[x + (cx - x) * 0.2, y + (cy - y) * 0.2] for x, y in rim]
        r.poly(even(rim + inner[::-1], 2.5), edge, smooth=True, stroke="none")
    if s == "r":
        for a, b in ((0.95, 0.06), (0.93, 0.26), (0.82, 0.4), (0.46, 0.83), (0.27, 0.86), (0.1, 0.71)):
            x, y = at(a, b)
            r.circle(x, y, ww * 0.022, "$spot", stroke="none")
        sh = [at(a, b) for a, b in ((0.3, 0.52), (0.46, 0.58), (0.46, 0.7), (0.36, 0.76), (0.2, 0.76), (0.14, 0.64))]
        r.poly(even(sh, 2), "$wing.shade", smooth=True, stroke="none")
        gx, gy = at(0.5, 0.06)
        ang = math.degrees(math.radians(WING_ANG[kind][False]))
        r.ellipse(gx, gy, ww * 0.16, ww * 0.035, "$wing.light", rotate=ang, stroke="none")


def draw_professional(r, J, P):
    bl, bh, hr = P["bl"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    thorax = [[cx + bl * 1.0, cy - bh * 0.2], [cx + bl * 0.7, cy + bh * 0.85], [cx - bl * 0.3, cy + bh * 1.0],
              [cx - bl * 1.0, cy + bh * 0.4], [cx - bl * 0.9, cy - bh * 0.6], [cx + bl * 0.1, cy - bh * 1.05],
              [cx + bl * 0.8, cy - bh * 0.8]]
    part(r, J, "hips").poly(even(thorax, 2.5), "$body", smooth=True)
    part(r, J, "neck")
    tx, ty = J["tail_1"]
    al = P["al"]
    abd = [[tx + 4, ty - bh * 0.75], [tx - al * 0.4, ty - bh * 0.7], [tx - al * 0.85, ty - bh * 0.2], [tx - al, ty + 2],
           [tx - al * 0.85, ty + bh * 0.55], [tx - al * 0.4, ty + bh * 0.9], [tx + 4, ty + bh * 0.8]]
    part(r, J, "tail_1").poly(even(abd, 2.5), "$body", smooth=True)
    for k in (0.25, 0.45, 0.65):
        x = tx - al * k
        r.poly([[x, ty - bh * 0.55], [x + 2, ty - bh * 0.55], [x + 2, ty + bh * 0.6], [x, ty + bh * 0.6]],
               "$body.shade", stroke="none")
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
    r.line([[hx + hr * 0.36, hy + hr * 0.5], [hx + hr * 0.56, hy + hr * 0.58], [hx + hr * 0.76, hy + hr * 0.46]],
           "$line", 1.6)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.15, hr * 0.19, "$eye", stroke="none")
    r.circle(ex + hr * 0.05, ey - hr * 0.07, max(0.9, hr * 0.09), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 1.6)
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
    extra_legs(r, J, "professional")
    for s in ("l", "r"):
        part(r, J, f"wing_{s}")
        wings_pro(r, J, P, "rest", s)
        part(r, J, f"wing_tip_{s}")
    for kind in ("open", "down"):
        for s in ("l", "r"):
            _sel(r, f"wing_{s}").draw(kind)
            wings_pro(r, J, P, kind, s)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def _rounded_wings(r, J, P, kind, s):
    ww = P["ww"]
    at = frame(P, J, s, kind)
    fill = "$wing.shade" if s == "l" else "$wing"
    ang = WING_ANG[kind][s == "l"]
    for (a, b), (ka, kb) in (((0.3, 0.6), (0.33, 0.32)), ((0.54, 0.2), (0.5, 0.36))):
        x, y = at(a, b)
        r.ellipse(x, y, P["wl"] * ka, ww * kb, fill, rotate=ang)
    if s == "r":
        for (a, b), k in (((0.78, 0.12), 0.075), ((0.6, 0.26), 0.055), ((0.3, 0.64), 0.07)):
            x, y = at(a, b)
            r.circle(x, y, ww * k, "$spot", stroke="none")


def _draw_rounded(r, J, P):
    """draw_rounded with the wings drawn per side (each into its own part, rest + open + down)."""
    draw_rounded_body(r, J, P)
    for s in ("l", "r"):
        part(r, J, f"wing_{s}")
        _rounded_wings(r, J, P, "rest", s)
        part(r, J, f"wing_tip_{s}")
    for kind in ("open", "down"):
        for s in ("l", "r"):
            _sel(r, f"wing_{s}").draw(kind)
            _rounded_wings(r, J, P, kind, s)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def draw_rounded_body(r, J, P):
    bl, bh, hr = P["bl"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx, cy, bl, bh, "$body")
    part(r, J, "neck")
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").capsule([tx + 4, ty], [tx - P["al"], ty - 4], bh * 0.95, bh * 0.6, "$body")
    for s in ("l", "r"):
        ax, ay = J[f"antenna_{s}"]
        fill = "$body.shade" if s == "l" else "$body"
        L = P["ant"] * (0.92 if s == "l" else 1.0)
        pts = [[ax, ay], [ax + L * 0.25, ay - L * 0.5], [ax + L * 0.55, ay - L * 0.82]]
        part(r, J, f"antenna_{s}").poly(even(ribbon(even(pts, 4, False), 4.4, 3.6), 2), fill, smooth=True)
        r.circle(pts[-1][0] + 1, pts[-1][1] - 1, 4.8, fill)
    part(r, J, "head").circle(hx, hy, hr, "$body")
    r.line([[hx + hr * 0.3, hy + hr * 0.45], [hx + hr * 0.52, hy + hr * 0.56], [hx + hr * 0.74, hy + hr * 0.45]],
           "$line", 2.6)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.2, hr * 0.24, "$eye", stroke="none")
    r.circle(ex + hr * 0.06, ey - hr * 0.08, max(2.0, hr * 0.08), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.12], [ex + hr * 0.18, ey]], "$eye", 2.8)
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
    extra_legs(r, J, "rounded")


COLOURS = {
    "rounded": {"wing": "#ff7a2e", "edge": "#5d3020", "spot": "#fff3dc", "body": "#7a5646", "eye": "#2b2118",
                "line": "#5a2410"},
    "simple": {"wing": "#ff9a2e", "edge": "#6a3818", "spot": "#fff3dc", "body": "#7a5646", "eye": "#2b2118",
               "line": "#994f00"},
    "professional": {"wing": "#d9843a", "edge": "#3e2a22", "spot": "#f8efdc", "body": "#6d5a4e", "eye": "#262b33",
                     "line": "#573417"},
}
BLUE = {
    "rounded": {"wing": "#3d8bff", "line": "#143468"},
    "simple": {"wing": "#3d8bff", "line": "#1f4f99"},
    "professional": {"wing": "#3a7cc4", "line": "#1e3a5e"},
}
DRAW = {"rounded": _draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Butterfly", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("open", {"wing_r": {"swap": "plain"}, "wing_l": {"swap": "plain"}})
    r.state("closed", {"wing_r": {"swap": "open"}, "wing_l": {"swap": "open"}})
    r.variant("colour", "blue", colours=BLUE[style])
    r.data["merge_outline"] = ["leg_upper_r", "leg_upper_l", "tail_1", "antenna_l"]
    r.data["description"] = (f"{style.capitalize()} orange butterfly perched, side view facing right, wings raised "
                             "over the back (pale spots, dark tips), clubbed antennae; flaps and flies; states open / "
                             "closed; colour blue.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "butterfly"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"butterfly-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
