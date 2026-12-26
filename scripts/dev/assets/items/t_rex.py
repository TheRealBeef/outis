#!/usr/bin/env python3
"""T-Rex in every style (rounded, simple, professional) from one shared structure (biped template, plan
upright), built by following the asset prompt (Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/t_rex.py                         # every style: check sheets (no save)
    python scripts/dev/assets/items/t_rex.py --style simple --save   # check, save when the self-check is clear

Rig coords face right, y down, ground at y 0, x 0 under the hips; _r = near side (z > 0), _l = far side.
Walking T-Rex: big head (skull + lower jaw) on a short thick neck, body leaning forward over the hips, tiny two-claw
arms, drumstick thigh -> shin back to the ankle -> long foot forward, long tapering tail held off the ground
(tail_1 -> tail_2). Views: side (drawn), three_quarter (head turned), front.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, chord_split, ellipse_points, even, ribbon  # noqa: E402

META = dict(id="t_rex", name="T-Rex", emoji="1F996", group="animals_nature", subgroup="animal-reptile",
            tags=["t-rex", "tyrannosaurus", "dinosaur", "reptile", "animal", "prehistoric"], kind="creature",
            template="biped", size_cm={"h": 400, "w": 760}, plan="upright", drawn="side", main="skin", tier=1)
VIEWS = ("side", "three_quarter", "front")

SKELETON = {
    "hips": (None, 0, 0, 0), "spine": ("hips", 2, 2, 2), "neck": ("spine", 3, 3, 3), "head": ("neck", 6, 6, 6),
    "jaw": ("head", 5, 5, 5), "eye_r": ("head", 9, 9, 9),
    "tail_1": ("hips", -6, -6, -10), "tail_2": ("tail_1", -7, -7, -11),
    "arm_upper_l": ("spine", -20, -20, 20), "arm_lower_l": ("arm_upper_l", -19, -19, 21),
    "hand_l": ("arm_lower_l", -18, -18, 22),
    "leg_upper_l": ("hips", -15, -15, 1), "leg_lower_l": ("leg_upper_l", -14, -14, 0.5),
    "foot_l": ("leg_lower_l", -13, -13, 3),
    "leg_upper_r": ("hips", 1, 1, 1), "leg_lower_r": ("leg_upper_r", 0.5, 0.5, 0.5), "foot_r": ("leg_lower_r", 3, 3, 3),
    "arm_upper_r": ("spine", 20, 20, 20), "arm_lower_r": ("arm_upper_r", 21, 21, 21),
    "hand_r": ("arm_lower_r", 22, 22, 22),
}
VIEW_ROT = {"front": {"arm_upper_r": 4, "arm_lower_r": 12, "arm_upper_l": -5, "arm_lower_l": 8},
            "three_quarter": {}}

PROPS = {
    "rounded": dict(hips=(0, -72), spine=(14, -82), neck=(44, -102),
                    chest=(24, -86, 26, 24), pelvis=(-4, -73, 30, 27),
                    hc=(62, -124), hrx=30, hry=25, snout=(88, -118, 24, 15), jawb=(84, -102, 23, 8.5),
                    S=(40, -80), E=(47, -71), W=(53, -71), H=(0, -64), K=(16, -36), A=(2, -12),
                    aw=(10, 8), lw=(32, 13), hand=4.5, foot=(30, 7.5), far=-8, ol=5.0,
                    tail=[(-24, -82), (-48, -74), (-74, -62), (-98, -48), (-118, -36), (-136, -28)], tw=(32, 8)),
    "simple": dict(hips=(0, -72), spine=(14, -82), neck=(44, -100),
                   chest=(24, -85, 26, 23), pelvis=(-4, -73, 29, 26),
                   hc=(60, -120), hrx=27, hry=21, snout=(86, -115, 25, 13), jawb=(82, -100, 23, 8),
                   S=(40, -80), E=(47, -71), W=(53, -71), H=(0, -64), K=(16, -36), A=(2, -12),
                   aw=(9, 7), lw=(30, 12), hand=4.5, foot=(32, 7), far=-8, ol=3.0,
                   tail=[(-24, -82), (-50, -76), (-78, -66), (-104, -54), (-126, -42), (-146, -32)], tw=(30, 6)),
}
PRO = dict(hips=(0, -80), spine=(16, -84), neck=(46, -104), far=-5,
           S=(44, -82), E=(50, -74), W=(56, -75), H=(4, -76), K=(22, -44), A=(6, -14), aw=(7, 5), lw=(30, 10),
           tail=[(-24, -87), (-56, -87), (-90, -83), (-120, -76), (-148, -68), (-170, -62)], tw=(26, 3))


def chamfer(pts, c):
    """Each corner cut by c along both edges (simple's crisp facets, small corners)."""
    out = []
    for i, p in enumerate(pts):
        for q in (pts[i - 1], pts[(i + 1) % len(pts)]):
            d = math.hypot(q[0] - p[0], q[1] - p[1]) or 1
            k = min(c, d * 0.3) / d
            out.append([p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k])
    return out


def into(r, view, name=""):
    if name:
        return r.draw(name if view == "side" else f"{name}@{view}")
    return r.draw(None if view == "side" else view)


def pick(r, pid, view="side", name=""):
    """Select an existing part and one of its drawings (parts are made once, by the skeleton)."""
    r._cur = next(p for p in r.data["parts"] if p["id"] == pid)
    r._into = None
    return into(r, view, name)


def part(r, J, pid):
    parent, z, _zq, _zf = SKELETON[pid]
    return r.part(pid, [round(J[pid][0], 2), round(J[pid][1], 2)], parent=parent, std=pid, z=z)


def sx(pts, x0, k):
    """Points squeezed along x about x0 (three-quarter: the snout turned towards the viewer)."""
    return [(x0 + (x - x0) * k, y) for x, y in pts]


class Kit:
    """One style's primitives: rounded blobs and pills, simple facets and tapered quads, professional contours."""

    def __init__(self, r, style):
        self.r, self.style = r, style

    def blob(self, cx, cy, rx, ry, fill, n=10, **kw):
        if self.style == "simple":
            return self.r.poly(chamfer([list(p) for p in ellipse_points(cx, cy, rx, ry, n=n)], 1.4), fill, **kw)
        return self.r.ellipse(cx, cy, rx, ry, fill, **kw)

    def limb(self, a, b, w0, w1, fill):
        if self.style == "rounded":
            return self.r.capsule(a, b, (w0 + w1) / 4, (w0 + w1) / 4, fill)
        if self.style == "professional":
            return self.r.capsule(a, b, w0 / 2, w1 / 2, fill)
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy) or 1
        ux, uy, nx, ny = dx / ln, dy / ln, -dy / ln, dx / ln
        a2 = (a[0] - ux * w0 * 0.35, a[1] - uy * w0 * 0.35)
        b2 = (b[0] + ux * w1 * 0.3, b[1] + uy * w1 * 0.3)
        pts = [[a2[0] + nx * w0 / 2, a2[1] + ny * w0 / 2], [b2[0] + nx * w1 / 2, b2[1] + ny * w1 / 2],
               [b2[0] - nx * w1 / 2, b2[1] - ny * w1 / 2], [a2[0] - nx * w0 / 2, a2[1] - ny * w0 / 2]]
        return self.r.poly(chamfer(pts, 2.4), fill)

    def chord(self, cx, cy, rx, ry, n=10, fill="$skin.shade"):
        """simple: the straight-chord shade over the lower right of a faceted blob."""
        if self.style != "simple":
            return
        pts = [list(p) for p in chamfer([list(p) for p in ellipse_points(cx, cy, rx, ry, n=n)], 1.4)]
        _lit, dark = chord_split(pts, (cx - rx * 0.1, cy + ry * 1.2), (cx + rx * 1.2, cy - ry * 0.05), least=7)
        if dark:
            self.r.poly(dark, fill, stroke="none")


# ── joints ────────────────────────────────────────────────────────────────

def joints(P, style):
    J = {"hips": P["hips"], "spine": P["spine"], "neck": P["neck"], "head": P["neck"]}
    if style == "professional":
        J["eye_r"], J["jaw"] = (78, -129), (62, -118)
    else:
        (hx, hy), ry = P["hc"], P["hry"]
        J["eye_r"] = (hx + P["hrx"] * 0.2, hy - ry * 0.36)
        J["jaw"] = (P["jawb"][0] - P["jawb"][2] * 0.95, P["jawb"][1] - 2)
    for s, dx in (("l", P["far"]), ("r", 0)):
        J[f"arm_upper_{s}"] = (P["S"][0] + dx, P["S"][1])
        J[f"arm_lower_{s}"] = (P["E"][0] + dx, P["E"][1])
        J[f"hand_{s}"] = (P["W"][0] + dx, P["W"][1])
        J[f"leg_upper_{s}"] = (P["H"][0] + dx, P["H"][1])
        J[f"leg_lower_{s}"] = (P["K"][0] + dx, P["K"][1])
        J[f"foot_{s}"] = (P["A"][0] + dx, P["A"][1])
    J["tail_1"], J["tail_2"] = P["tail"][0], P["tail"][2]
    return J


def front_limbs(P, style):
    """Front-view pivots: shoulders at the chest sides, legs apart (a gap of about 4 outline widths)."""
    if style == "professional":
        S, E, W = (18, -88), (21, -80), (18, -76)
        H, K, A = (14, -72), (16, -44), (14, -14)
    else:
        crx = P["chest"][2]
        S, E, W = (crx - 6, P["S"][1] - 2), (crx - 3, P["E"][1]), (crx - 7, P["W"][1] + 3)
        lx = P["lw"][1] / 2 + P["ol"] * 2.4
        H, K, A = (lx + 6, P["H"][1]), (lx + 4, P["K"][1]), (lx + 3, P["A"][1])
    out = {}
    for s, k in (("r", -1), ("l", 1)):
        for pid, p in (("arm_upper", S), ("arm_lower", E), ("hand", W), ("leg_upper", H), ("leg_lower", K),
                       ("foot", A)):
            out[f"{pid}_{s}"] = (p[0] * k, p[1])
    return out


def tail_front(P, style):
    """Front view: the tail sweeps out low to the viewer's left behind the far leg."""
    if style == "professional":
        return [(-12, -70), (-26, -58), (-42, -44), (-58, -34), (-72, -28), (-84, -26)]
    w = P["pelvis"][2]
    return [(-w * 0.3, -56), (-w * 0.75, -44), (-w - 6, -32), (-w - 18, -24), (-w - 30, -19), (-w - 40, -17)]


# ── rounded / simple head per view ────────────────────────────────────────

def head_geo(P, view):
    (hx, hy), rx, ry = P["hc"], P["hrx"], P["hry"]
    sxc, syc, srx, sry = P["snout"]
    jx, jy, jrx, jry = P["jawb"]
    if view == "side":
        return dict(c=(hx, hy, rx, ry), snout=(sxc, syc, srx, sry), jaw=(jx, jy, jrx, jry),
                    throat=(jx - jrx * 0.1, jy + jry * 0.35, jrx * 0.75, jry * 0.45),
                    eyes=[(hx + rx * 0.2, hy - ry * 0.36, 1.0)], noses=[(sxc + srx * 0.78, syc - sry * 0.42)],
                    mouth=[(sxc + srx * 0.86, syc + sry * 0.62), (sxc + srx * 0.2, syc + sry * 0.78),
                           (sxc - srx * 0.55, syc + sry * 0.62)])
    if view == "front":
        return dict(c=(0, hy, rx * 0.98, ry), snout=(0, syc + 5, srx * 0.95, sry * 0.85),
                    jaw=(0, jy + 2, jrx * 0.82, jry), throat=(0, jy + 3.5, jrx * 0.55, jry * 0.5),
                    eyes=[(-rx * 0.52, hy - ry * 0.3, 1.0), (rx * 0.52, hy - ry * 0.3, 1.0)],
                    noses=[(-srx * 0.3, syc + 1), (srx * 0.3, syc + 1)],
                    mouth=[(-srx * 0.6, syc + 5 + sry * 0.5), (0, syc + 5 + sry * 0.66),
                           (srx * 0.6, syc + 5 + sry * 0.5)])
    cx = hx - 4
    sx0 = sxc - 7
    return dict(c=(cx, hy, rx, ry), snout=(sx0, syc + 1, srx * 0.9, sry * 1.02),
                jaw=(jx - 7, jy + 0.5, jrx * 0.88, jry), throat=(jx - 9, jy + jry * 0.4, jrx * 0.62, jry * 0.45),
                eyes=[(cx - rx * 0.12, hy - ry * 0.36, 0.8), (cx + rx * 0.42, hy - ry * 0.38, 1.05)],
                noses=[(sx0 + srx * 0.7, syc - sry * 0.4)],
                mouth=[(sx0 + srx * 0.78, syc + 1 + sry * 0.62), (sx0 + srx * 0.15, syc + 1 + sry * 0.78),
                       (sx0 - srx * 0.5, syc + 1 + sry * 0.62)])


def draw_eyes(r, K, g, ry):
    for name in ("", "closed"):
        pick(r, "eye_r", g["view"], name)
        for ex, ey, k in g["eyes"]:
            ery = (6.6 if K.style == "rounded" else 4.4) * k
            erx = ery * 0.8
            if name:
                r.line([[ex - erx * 1.3, ey], [ex, ey + erx * 0.7], [ex + erx * 1.3, ey]], "$eye",
                       3.3)
            else:
                r.ellipse(ex, ey, erx, ery, "$eye", stroke="none")
                if K.style == "rounded":
                    r.circle(ex + erx * 0.3, ey - ery * 0.38, 3.2 * k, "#ffffff", stroke="none")
    r.draw()


def draw_head_blob(r, K, P, J, view):
    g = head_geo(P, view)
    g["view"] = view
    cx, cy, rx, ry = g["c"]
    sxc, syc, srx, sry = g["snout"]
    pick(r, "head", view)
    K.blob(cx, cy, rx, ry, "$skin", n=12)
    K.blob(sxc, syc, srx, sry, "$skin", n=10)
    K.chord(cx, cy, rx, ry, n=12)
    K.chord(sxc, syc, srx, sry, n=10)
    for nx, ny in g["noses"]:
        K.blob(nx, ny, 4.2, 4.0, "$nose", n=6, stroke="none")
    if True:
        lip = g["mouth"]
        x0, x1 = lip[2][0], lip[0][0]
        for i in range(3 if view != "front" else 4):
            t = (i + 0.7) / (3.6 if view != "front" else 4.2)
            tx = x0 + (x1 - x0) * t
            ty = lip[1][1] - 1.2
            r.poly([[tx - 3.4, ty - 6.8], [tx + 3.4, ty - 6.8], [tx, ty]], "$tooth", stroke="none",
                   smooth=K.style == "rounded")
    r.line([list(p) for p in g["mouth"]], "$line", 3.3)
    r.draw()
    pick(r, "jaw", view)
    jx, jy, jrx, jry = g["jaw"]
    K.blob(jx, jy, jrx, jry, "$skin", n=8)
    tx, ty, trx, tr_y = g["throat"]
    K.blob(tx, ty, trx, tr_y, "$belly", n=8, stroke="none")
    r.draw()
    draw_eyes(r, K, g, ry)


# ── professional contours (real ratios) ───────────────────────────────────

SKULL = [(56, -126), (60, -132.5), (69, -137), (82, -138), (96, -135.5), (108, -131), (115, -126.5),
         (117.5, -122), (115, -119.2), (104, -118.6), (90, -118), (76, -117.6), (64, -118), (57.5, -121)]
JAWP = [(60, -119), (76, -118.6), (92, -118.8), (106, -119.4), (112.5, -119.6), (110.5, -116.4), (100, -113.2),
        (86, -111.6), (72, -112), (62, -114.5)]
PRO_HEAD = {
    "side": dict(skull=SKULL, jaw=JAWP, eyes=[(78, -129.5, 1.0)], noses=[(112.5, -127)],
                 brow=[(70.5, -133.2), (78, -135.6), (86.5, -134), (84, -131.6), (78, -132.2), (71.5, -131.2)],
                 mouth=[(113, -120.6), (98, -120.2), (82, -119.8), (68, -119.6)], teeth=(84, 92, 100, 108),
                 gloss=(86, -135.2, 7, 1.8, -6),
                 throat=[(66, -114.4), (80, -112.6), (96, -113.8), (104, -116.4), (94, -117), (80, -116.6),
                         (68, -117)]),
    "three_quarter": dict(skull=sx(SKULL, 56, 0.8), jaw=sx(JAWP, 56, 0.8),
                          eyes=[(69, -130, 0.75), (76, -129.5, 1.0)], noses=[(91, -127.5), (95, -126.5)],
                          brow=[(70, -133.2), (76, -135.6), (83.5, -134), (81.5, -131.6), (76, -132.2), (71, -131.2)],
                          mouth=[(92, -120.6), (80, -120.2), (68, -119.8), (60, -119.6)], teeth=(74, 80, 86),
                          gloss=(76, -135, 6, 1.8, -6),
                          throat=[(63, -114.4), (74, -112.8), (86, -114), (89, -116.4), (82, -117),
                                  (72, -116.6), (64, -117)]),
    "front": dict(skull=None, c=(0, -126, 17, 12), jawc=(0, -112.5, 13.5, 5.2),
                  eyes=[(-9, -129.5, 1.0), (9, -129.5, 1.0)], noses=[(-3.6, -122.5), (3.6, -122.5)],
                  brow=None, mouth=[(-11, -120), (0, -119), (11, -120)], teeth=(-6, -2, 2, 6),
                  gloss=(-6, -134, 5, 1.8, -10), throat=None),
}
PRO_BODY = {
    "side": dict(body=[(46, -106), (30, -109.5), (12, -108.5), (-8, -105), (-26, -101), (-34, -90), (-32, -78),
                       (-20, -66), (-2, -58.5), (18, -56.5), (34, -62), (46, -74), (52, -88), (51, -100)],
                 belly=[(-6, -61.5), (12, -58.5), (28, -60.5), (40, -68), (47, -80), (49.5, -90), (44, -84),
                        (36, -72), (24, -64.5), (8, -63)],
                 shade=[(-31, -86), (-28, -74), (-18, -66), (-8, -62), (-14, -68), (-22, -76)],
                 neck=[(38, -102), (46, -114), (55, -124), (66, -121), (68, -112), (62, -100), (53, -88), (44, -93)],
                 throat=[(50, -92), (57, -102), (63, -112), (65.5, -117), (60.5, -112), (54, -102), (47, -94.5)],
                 hips=(-6, -84, 24, 18)),
    "three_quarter": dict(body=[(46, -106), (30, -110), (12, -109), (-8, -105.5), (-26, -101), (-34, -90), (-32, -78),
                                (-20, -66), (-2, -58), (18, -56), (35, -62), (47, -74), (53, -88), (52, -100)],
                          belly=[(-2, -61), (14, -58), (30, -60), (42, -68), (49, -80), (51.5, -92), (44, -86),
                                 (34, -72), (22, -64.5), (8, -63.5)],
                          shade=[(-31, -86), (-28, -74), (-18, -66), (-8, -62), (-14, -68), (-22, -76)],
                          neck=[(38, -102), (46, -114), (55, -124), (64, -122), (67, -112), (62, -100), (53, -88),
                                (44, -93)],
                          throat=[(51, -92), (58, -102), (62.5, -112), (64, -117), (59.5, -112), (54, -102),
                                  (47, -94.5)],
                          hips=(-6, -84, 24, 18)),
    "front": dict(body=[(0, -110), (13, -106), (21, -94), (24, -80), (22, -66), (14, -58), (0, -55.5), (-14, -58),
                        (-22, -66), (-24, -80), (-21, -94), (-13, -106)],
                  belly=[(0, -104), (8, -98), (11.5, -84), (11, -70), (6, -61), (0, -59.5), (-6, -61), (-11, -70),
                         (-11.5, -84), (-8, -98)],
                  shade=[(17, -96), (21, -82), (20, -68), (15, -61), (17, -72), (17.5, -86)],
                  neck=[(-11, -100), (-11.5, -108), (-9, -116), (9, -116), (11.5, -108), (11, -100)],
                  throat=[(-5, -101), (-5.5, -108), (-4.5, -113), (4.5, -113), (5.5, -108), (5, -101)],
                  hips=(0, -76, 22, 15)),
}


def draw_head_pro(r, K, P, J, view):
    g = PRO_HEAD[view]
    pick(r, "head", view)
    if g["skull"]:
        r.poly(even(g["skull"], 2.5), "$skin", smooth=True)
    else:
        cx, cy, rx, ry = g["c"]
        r.ellipse(cx, cy, rx, ry, "$skin")
    if g["brow"]:
        r.poly(g["brow"], "$skin.shade", smooth=True, stroke="none")
    gx, gy, grx, gry, grot = g["gloss"]
    r.ellipse(gx, gy, grx, gry, "$skin.light", rotate=grot, stroke="none")
    for nx, ny in g["noses"]:
        r.ellipse(nx, ny, 2.4, 1.8, "$nose", stroke="none")
    ty = g["mouth"][1][1]
    for tx in g["teeth"]:
        r.poly([[tx - 2.2, ty - 0.2], [tx + 2.2, ty - 0.2], [tx, ty + 3.6]], "$tooth", stroke="none")
    r.line([list(p) for p in g["mouth"]], "$line", 1.8)
    r.draw()
    pick(r, "jaw", view)
    if g["skull"]:
        r.poly(even(g["jaw"], 2.2), "$skin", smooth=True)
        r.poly(g["throat"], "$belly", smooth=True, stroke="none")
    else:
        mx, my, mrx, mry = g["jawc"]
        r.ellipse(mx, my, mrx, mry, "$skin")
        r.ellipse(mx, my + mry * 0.35, mrx * 0.7, mry * 0.5, "$belly", stroke="none")
    r.draw()
    for name in ("", "closed"):
        pick(r, "eye_r", view, name)
        for ex, ey, k in g["eyes"]:
            erx, ery = 2.3 * k, 2.9 * k
            if name:
                r.line([[ex - erx * 1.4, ey], [ex, ey + erx * 0.6], [ex + erx * 1.4, ey]], "$eye", 1.4)
            else:
                r.ellipse(ex, ey, erx, ery, "$eye", stroke="none")
                r.circle(ex + erx * 0.3, ey - ery * 0.35, 1.75 * k, "#ffffff", stroke="none")
    r.draw()


def draw_torso(r, K, P, J, view):
    if K.style == "professional":
        g = PRO_BODY[view]
        pick(r, "spine", view)
        r.poly(even(g["body"], 3), "$skin", smooth=True)
        r.poly(g["shade"], "$skin.shade", smooth=True, stroke="none")
        r.poly(g["belly"], "$belly", smooth=True, stroke="none")
        r.draw()
        pick(r, "neck", view)
        r.poly(even(g["neck"], 2.5), "$skin", smooth=True)
        r.poly(g["throat"], "$belly", smooth=True, stroke="none")
        r.draw()
        pick(r, "hips", view)
        hx, hy, hrx, hry = g["hips"]
        r.ellipse(hx, hy, hrx, hry, "$skin")
        r.draw()
        return
    cx, cy, crx, cry = P["chest"]
    px, py, prx, pry = P["pelvis"]
    nx0, ny0 = P["neck"]
    hx, hy = P["hc"]
    if view == "front":
        cx = px = 0
        crx, prx, pry = crx + 2, prx - 2, pry - 4
        py += 6
        bx, by, brx, bry = 0, cy + cry * 0.15, crx * 0.55, cry * 0.7
        neck = ((0, cy - cry * 0.6), (0, hy + 10), 15)
    elif view == "three_quarter":
        cx, px, crx, prx = cx - 1, px + 1, crx + 1, prx + 1
        bx, by, brx, bry = cx + crx * 0.3, cy + cry * 0.3, crx * 0.55, cry * 0.6
        neck = ((nx0 - 8, ny0 + 8), (hx - 8, hy + 12), 14)
    else:
        bx, by, brx, bry = cx + crx * 0.4, cy + cry * 0.35, crx * 0.5, cry * 0.55
        neck = ((nx0 - 6, ny0 + 8), (hx - 4, hy + 12), 14)
    pick(r, "spine", view)
    K.blob(cx, cy, crx, cry, "$skin", n=12)
    K.chord(cx, cy, crx, cry, n=12)
    K.blob(bx, by, brx, bry, "$belly", n=10, stroke="none")
    r.draw()
    pick(r, "neck", view)
    a, b, w = neck
    if K.style == "rounded":
        r.capsule(a, b, w, w * 0.9, "$skin")
    else:
        K.limb(a, b, w * 2, w * 1.8, "$skin")
    r.draw()
    pick(r, "hips", view)
    K.blob(px, py, prx, pry, "$skin", n=12)
    K.chord(px, py, prx, pry, n=12)
    r.draw()


def draw_foot(r, K, P, A, view, s, fill):
    ax, ay = A
    if view == "front":
        out = 1 if s == "r" else -1
        fx = ax + out * 1.5
        if K.style == "rounded":
            r.ellipse(fx, -7, 10, 7, fill)
        elif K.style == "simple":
            r.poly(chamfer([[fx - 8, -12], [fx + 8, -12], [fx + 10, 0], [fx - 10, 0]], 2.2), fill)
        else:
            r.poly([[fx - 5, -10], [fx + 5, -10], [fx + 7.5, -4], [fx + 7, 0], [fx - 7, 0], [fx - 7.5, -4]], fill,
                   smooth=True)
        return
    if K.style == "rounded":
        fl, fh = P["foot"]
        r.ellipse(ax + fl * 0.34, -fh, fl * 0.62, fh, fill)
    elif K.style == "simple":
        fl, fh = P["foot"]
        r.poly(chamfer([[ax - 6, -15], [ax + 5, -12], [ax + fl - 6, -8], [ax + fl, -4], [ax + fl, 0], [ax - 8, 0]],
                       2.0), fill)
    else:
        r.poly(even([[ax - 5, -17], [ax + 4, -14], [ax + 18, -7], [ax + 30, -5], [ax + 34, -2.5], [ax + 34, 0],
                     [ax - 7, 0], [ax - 8, -8]], 2.5), fill, smooth=True)


def draw_hand(r, K, P, W, view, s, fill):
    wx, wy = W
    d = 1 if view != "front" else (1 if s == "r" else -1)
    if K.style == "rounded":
        r.ellipse(wx + 2 * d, wy + 1, P["hand"] * 1.1, P["hand"], fill)
    elif K.style == "simple":
        h = P["hand"]
        r.poly(chamfer([[wx - 2 * d, wy - h], [wx + h * 1.5 * d, wy - h * 0.6], [wx + h * 1.6 * d, wy + h],
                        [wx - 1 * d, wy + h]], 1.6), fill)
    else:
        r.poly([[wx - 2.5 * d, wy - 2.5], [wx + 3 * d, wy - 2.5], [wx + 6.5 * d, wy + 1], [wx + 5 * d, wy + 2.2],
                [wx + 2 * d, wy + 1], [wx + 3 * d, wy + 4], [wx + 1.5 * d, wy + 4.6], [wx - 2.5 * d, wy + 2.5]],
               fill, smooth=True)


def draw_limbs(r, K, P, J, view):
    FL = front_limbs(P, K.style)
    for s in ("l", "r"):
        far = s == "l" and view != "front"
        fill = "$skin.shade" if far else "$skin"
        if view == "front":
            S, E, W = FL[f"arm_upper_{s}"], FL[f"arm_lower_{s}"], FL[f"hand_{s}"]
            H, Kn, A = FL[f"leg_upper_{s}"], FL[f"leg_lower_{s}"], FL[f"foot_{s}"]
        else:
            S, E, W = J[f"arm_upper_{s}"], J[f"arm_lower_{s}"], J[f"hand_{s}"]
            H, Kn, A = J[f"leg_upper_{s}"], J[f"leg_lower_{s}"], J[f"foot_{s}"]
        aw, lw = P["aw"], P["lw"]
        am = (aw[0] + aw[1]) / 2
        lm = (lw[0] * 0.55 + lw[1] * 0.45)
        pick(r, f"arm_upper_{s}", view)
        K.limb(S, E, aw[0], am, fill)
        r.draw()
        pick(r, f"arm_lower_{s}", view)
        K.limb(E, W, am, aw[1], fill)
        r.draw()
        pick(r, f"hand_{s}", view)
        draw_hand(r, K, P, W, view, s, fill)
        r.draw()
        pick(r, f"leg_upper_{s}", view)
        if view == "front":
            K.limb(H, Kn, lw[0] * 0.7, lm * 0.8, fill)
        else:
            K.limb(H, Kn, lw[0], lm, fill)
        r.draw()
        pick(r, f"leg_lower_{s}", view)
        K.limb(Kn, A, lm * (0.8 if view == "front" else 0.62), lw[1], fill)
        r.draw()
        pick(r, f"foot_{s}", view)
        draw_foot(r, K, P, A, view, s, fill)
        r.draw()


def draw_tail(r, K, P, J, view):
    t = P["tail"] if view != "front" else tail_front(P, K.style)
    n = len(t)
    w0, w1 = P["tw"]

    def w(i):
        return w0 + (w1 - w0) * i / (n - 1)
    for i, (a, b) in enumerate([(0, 3), (2, n - 1)]):
        pick(r, f"tail_{i + 1}", view)
        pts = t[a:b + 1]
        if K.style == "rounded":
            for j in range(len(pts) - 1):
                r.capsule(pts[j], pts[j + 1], w(a + j) / 2, w(a + j + 1) / 2, "$skin")
        else:
            c = even(pts, 3, closed=False) if K.style == "professional" else pts
            r.poly(ribbon(c, w(a), w(b), tip=w(b) * (0.8 if i == 1 else 0.5)), "$skin",
                   smooth=K.style == "professional")
        r.draw()


def set_views(r, P, J, style):
    FL = front_limbs(P, style)
    tf = tail_front(P, style)
    for v, col in (("three_quarter", 2), ("front", 3)):
        pose = {}
        for p in r.data["parts"]:
            if v not in (p.get("swaps") or {}):
                continue
            pid = p["id"]
            pr = {"swap": v}
            z = SKELETON[pid][col]
            if z != SKELETON[pid][1]:
                pr["z"] = z
            if VIEW_ROT[v].get(pid):
                pr["rotate"] = VIEW_ROT[v][pid]
            if v == "front":
                if pid in FL:
                    pr["joint_x"], pr["joint_y"] = round(FL[pid][0], 2), round(FL[pid][1], 2)
                elif pid.startswith("tail_"):
                    q = tf[0 if pid == "tail_1" else 2]
                    pr["joint_x"], pr["joint_y"] = round(q[0], 2), round(q[1], 2)
                elif pid in ("head", "neck", "jaw", "eye_r", "spine", "hips"):
                    pr["joint_x"] = 0
            pose[pid] = pr
        r.view(v, pose)


COLOURS = {
    "rounded": {"skin": "#5cc46a", "belly": "#fff3dc", "tooth": "#ffffff", "eye": "#2b2118", "nose": "#2f8a3e",
                "line": "#1f4a24"},
    "simple": {"skin": "#5cc46a", "belly": "#fff3dc", "tooth": "#ffffff", "eye": "#2b2118", "nose": "#3d9348",
               "line": "#2c6a35"},
    "professional": {"skin": "#4e9a58", "belly": "#ecdfbf", "tooth": "#f8efdc", "eye": "#262b33", "nose": "#1f3e23",
                     "line": "#1f3e23"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build_body(style: str) -> Rig:
    P = PRO if style == "professional" else PROPS[style]
    J = joints(P, style)
    r = Rig("T-Rex", "biped", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    K = Kit(r, style)
    for pid in SKELETON:
        part(r, J, pid)
    head = draw_head_pro if style == "professional" else draw_head_blob
    for v in VIEWS:
        draw_torso(r, K, P, J, v)
        head(r, K, P, J, v)
        draw_limbs(r, K, P, J, v)
        draw_tail(r, K, P, J, v)
    set_views(r, P, J, style)
    r.data["merge_outline"] = ["arm_upper_r", "arm_upper_l", "leg_upper_r", "leg_upper_l", "jaw", "neck",
                               "tail_1"]
    label = {"rounded": "Rounded (picture-book)", "simple": "Simple (cut card)", "professional": "Professional"}[style]
    r.data["description"] = (f"{label} T-Rex walking upright, side view facing right; three-quarter and front views; "
                             "big head with a toothy jaw, tiny two-claw arms, strong legs, long tail held out behind.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "t_rex"))
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    bad = 0
    for name in a.style or ("rounded", "simple", "professional"):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"t_rex-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        bad += bool(found)
        print(name, "issues:", found or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
