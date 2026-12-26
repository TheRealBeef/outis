#!/usr/bin/env python3
"""Kangaroo in every style (rounded, simple, professional) from one shared structure (biped template, plan
hopping), built by following the asset prompt (Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/kangaroo.py                         # every style: check sheets (no save)
    python scripts/dev/assets/items/kangaroo.py --style simple --save   # check, save when the self-check is clear

Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
Standing kangaroo: head with long upright ears and a forward muzzle, narrow chest, big haunch, short forearms held
in front, thigh -> shin back to the heel -> long foot flat on the ground, thick tail resting on the ground behind
(tail_1 -> tail_2). Views: side (drawn), three_quarter (head and chest turned, limbs as drawn), front.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, chord_split, ellipse_points, even, ribbon  # noqa: E402

META = dict(id="kangaroo", name="kangaroo", emoji="1F998", group="animals_nature", subgroup="animal-mammal",
            tags=["kangaroo", "roo", "marsupial", "animal", "mammal", "australia"], kind="creature",
            template="biped", size_cm={"h": 150, "w": 140}, plan="hopping", drawn="side", main="fur", tier=1)
VIEWS = ("side", "three_quarter", "front")

SKELETON = {
    "hips": (None, 0, 0, 0), "spine": ("hips", 2, 2, 2), "neck": ("spine", 3, 3, 3), "head": ("neck", 6, 6, 6),
    "ear_l": ("head", 4, 4, 4), "ear_r": ("head", 5, 5, 5), "jaw": ("head", 7, 7, 7), "eye_r": ("head", 9, 9, 9),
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
    "rounded": dict(hc=(22, -103), hrx=23, hry=24, ear=((11, -120), (3, -150), 15),
                    chest=(10, -63, 17, 21), pelvis=(-4, -35, 24, 22),
                    S=(24, -70), E=(26, -55), W=(29, -42), H=(-2, -36), K=(12, -23), A=(-8, -9),
                    aw=(11, 9), lw=(24, 11), hand=5.5, foot=(36, 6.5), neck=(16, -82), far=-6, ol=5.0, mirror=True,
                    tail=[(-18, -30), (-31, -21), (-44, -14), (-58, -9.5), (-72, -8), (-84, -9)], tw=(19, 8)),
    "simple": dict(hc=(22, -108), hrx=21, hry=20, ear=((12, -122), (4, -150), 13),
                   chest=(10, -68, 17, 23), pelvis=(-4, -36, 24, 22),
                   S=(24, -81), E=(27, -61), W=(30, -41), H=(-2, -38), K=(13, -24), A=(-8, -9),
                   aw=(11, 8), lw=(24, 10), hand=5, foot=(38, 6), neck=(16, -88), far=-6, ol=3.0,
                   tail=[(-18, -32), (-32, -22), (-46, -14), (-61, -9), (-76, -7), (-88, -7)], tw=(18, 6)),
    "professional": dict(hc=(34, -138), neck=(22, -124), far=-5, ol=2.0,
                         S=(27, -116), E=(30, -97), W=(32, -79), H=(-6, -50), K=(16, -31), A=(-14, -11),
                         aw=(8, 5.5), lw=(26, 8), hand=4,
                         tail=[(-22, -46), (-38, -32), (-55, -20), (-74, -11), (-94, -6), (-110, -5)],
                         tw=(17, 4)),
}


def chamfer(pts, c):
    """Each corner cut by c along both edges (simple's crisp facets, small corners)."""
    out = []
    for i, p in enumerate(pts):
        for q in (pts[i - 1], pts[(i + 1) % len(pts)]):
            d = math.hypot(q[0] - p[0], q[1] - p[1]) or 1
            k = min(c, d * 0.3) / d
            out.append([p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k])
    return out


def leaf(base, tip, w, prof=(0.36, 0.5, 0.44, 0.24)):
    """An ear: a pointed leaf from its base to its tip (left side up to the tip, back down the right)."""
    dx, dy = tip[0] - base[0], tip[1] - base[1]
    ln = math.hypot(dx, dy) or 1
    nx, ny = -dy / ln, dx / ln
    ts = (0.0, 0.3, 0.62, 0.88)
    left = [[base[0] + dx * t + nx * w * h, base[1] + dy * t + ny * w * h] for t, h in zip(ts, prof)]
    right = [[base[0] + dx * t - nx * w * h, base[1] + dy * t - ny * w * h] for t, h in zip(ts, prof)]
    return left + [[tip[0], tip[1]]] + right[::-1]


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


class Kit:
    """One style's primitives: rounded blobs and pills, simple facets and tapered quads, professional contours."""

    def __init__(self, r, style):
        self.r, self.style = r, style

    def blob(self, cx, cy, rx, ry, fill, n=10, **kw):
        if self.style == "simple":
            return self.r.poly(chamfer([list(p) for p in ellipse_points(cx, cy, rx, ry, n=n)], 1.4), fill, **kw)
        return self.r.ellipse(cx, cy, rx, ry, fill, **kw)

    def ear(self, base, tip, w, fill, **kw):
        pts = leaf(base, tip, w)
        if self.style == "simple":
            return self.r.poly(chamfer(pts[:4], 1.6)[1:] + [pts[4]] + chamfer(pts[5:], 1.6)[:-1], fill, **kw)
        return self.r.poly(even(pts, 2.5), fill, smooth=True, **kw)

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

    def chord(self, cx, cy, rx, ry, n=10, fill="$fur.shade"):
        """simple: the straight-chord shade over the lower right of a faceted blob."""
        if self.style != "simple":
            return
        pts = [list(p) for p in chamfer([list(p) for p in ellipse_points(cx, cy, rx, ry, n=n)], 1.4)]
        _lit, dark = chord_split(pts, (cx - rx * 0.1, cy + ry * 1.2), (cx + rx * 1.2, cy - ry * 0.05), least=5)
        if dark:
            self.r.poly(dark, fill, stroke="none")


# ── rounded / simple head layout per view ─────────────────────────────────

def head_geo(P, view):
    (hx, hy), rx, ry = P["hc"], P["hrx"], P["hry"]
    (bx, by), (tx, ty), ew = P["ear"]
    if view == "side":
        return dict(c=(hx, hy), muzzle=(hx + rx * 0.86, hy + ry * 0.28, rx * 0.56, ry * 0.42),
                    chin=(hx + rx * 0.78, hy + ry * 0.52, rx * 0.36, ry * 0.2),
                    eyes=[(hx + rx * 0.42, hy - ry * 0.18, 1.0)], noses=[(hx + rx * 1.34, hy + ry * 0.12)],
                    mouth=[(hx + rx * 1.28, hy + ry * 0.5), (hx + rx * 1.06, hy + ry * 0.56),
                           (hx + rx * 0.86, hy + ry * 0.5)],
                    ears=[("r", (bx, by), (tx, ty), ew), ("l", (bx - 7, by + 3), (tx - 9, ty + 5), ew * 0.9)])
    if view == "front":
        return dict(c=(0, hy), muzzle=(0, hy + ry * 0.4, rx * 0.5, ry * 0.36), chin=None,
                    eyes=[(-rx * 0.4, hy - ry * 0.16, 1.0), (rx * 0.4, hy - ry * 0.16, 1.0)],
                    noses=[(0, hy + ry * 0.22)],
                    mouth=[(-rx * 0.24, hy + ry * 0.56), (0, hy + ry * 0.64), (rx * 0.24, hy + ry * 0.56)],
                    ears=[("r", (rx * 0.45, hy - ry * 0.7), (rx * 0.9, ty), ew),
                          ("l", (-rx * 0.45, hy - ry * 0.7), (-rx * 0.9, ty), ew)])
    cx = hx - 4
    return dict(c=(cx, hy), muzzle=(cx + rx * 0.62, hy + ry * 0.32, rx * 0.52, ry * 0.4),
                chin=(cx + rx * 0.58, hy + ry * 0.56, rx * 0.32, ry * 0.18),
                eyes=[(cx - rx * 0.12, hy - ry * 0.18, 0.8), (cx + rx * 0.42, hy - ry * 0.2, 1.05)],
                noses=[(cx + rx * 1.06, hy + ry * 0.2)],
                mouth=[(cx + rx * 0.94, hy + ry * 0.54), (cx + rx * 0.74, hy + ry * 0.6),
                       (cx + rx * 0.56, hy + ry * 0.54)],
                ears=[("r", (bx - 2, by), (tx - 2, ty), ew), ("l", (cx + rx * 0.3, by - 1), (cx + rx * 0.62, ty + 3),
                                                              ew * 0.85)])


# ── professional contours (real ratios) ───────────────────────────────────

PRO_HEAD = {
    "side": dict(skull=[(14, -135), (16, -142), (22, -148), (30, -150.5), (37, -149), (44, -144.5), (51, -140),
                        (56, -136.5), (58.5, -133), (57, -129.5), (50, -128), (41, -126.5), (31, -125),
                        (22, -126.5), (16, -130)],
                 chin=[(30, -127), (40, -128), (50, -129.5), (52, -128.2), (42, -126.6), (31, -125.6)],
                 eyes=[(36, -140.5, 1.0)], noses=[(56.2, -134)], mouth=[(54, -129.6), (49.5, -129.2),
                                                                         (45, -129.6)],
                 gloss=(24, -145, 5.5, 1.7, -25),
                 ears=[("r", (22, -146), (17, -173), 9), ("l", (17, -144), (9, -170), 8)]),
    "three_quarter": dict(skull=None, c=(31, -138, 12.5, 12.5), muzzle=(42, -133, 9, 6),
                          eyes=[(27, -141, 0.8), (37, -141, 1.0)], noses=[(50, -135)],
                          mouth=[(48, -129.2), (44.5, -128.6), (41, -129.2)], gloss=(24, -146, 4.5, 1.5, -15),
                          ears=[("r", (24, -147), (17, -173), 9), ("l", (36, -148), (41, -171), 7.5)]),
    "front": dict(skull=None, c=(0, -138, 12, 12.5), muzzle=(0, -131, 7, 6),
                  eyes=[(-5.5, -141, 1.0), (5.5, -141, 1.0)], noses=[(0, -133)],
                  mouth=[(-3, -127.6), (0, -126.8), (3, -127.6)], gloss=(-5, -146, 4.5, 1.5, -15),
                  ears=[("r", (6, -147), (12, -173), 8.5), ("l", (-6, -147), (-12, -173), 8.5)]),
}
PRO_TORSO = {
    "side": dict(body=[(12, -130), (24, -128), (30, -116), (32, -100), (30, -82), (24, -64), (10, -54), (-8, -58),
                       (-16, -74), (-12, -96), (-4, -114), (4, -126)],
                 belly=[(26, -119), (30, -102), (28.5, -84), (23, -67), (16, -62), (19, -84), (20.5, -104)],
                 shade=[(2, -124), (-6, -110), (-13, -92), (-14.5, -76), (-9, -62), (-7, -76), (-8, -94),
                        (-2, -110)]),
    "three_quarter": dict(body=[(12, -130), (25, -128), (32, -116), (34, -100), (32, -82), (25, -64), (10, -54),
                                (-8, -58), (-15, -74), (-11, -96), (-3, -114), (4, -126)],
                          belly=[(20, -120), (29, -110), (30.5, -94), (27, -74), (19, -62), (13, -74), (12, -96),
                                 (14, -112)],
                          shade=[(2, -124), (-5, -110), (-12, -92), (-13.5, -76), (-8, -62), (-6, -76), (-7, -94),
                                 (-1, -110)]),
    "front": dict(body=[(0, -128), (8, -127), (13, -120), (16, -106), (19, -88), (21, -72), (19, -58), (10, -52),
                        (0, -51), (-10, -52), (-19, -58), (-21, -72), (-19, -88), (-16, -106), (-13, -120),
                        (-8, -127)],
                  belly=[(0, -122), (7, -114), (10, -96), (11, -76), (8, -60), (0, -56), (-8, -60), (-11, -76),
                         (-10, -96), (-7, -114)],
                  shade=[(15, -110), (18, -92), (20, -74), (18.5, -60), (14, -56), (16, -72), (15.5, -90),
                         (13, -104)]),
}
PRO_HIPS = {"side": (-10, -46, 20, 18), "three_quarter": (-9, -46, 20, 18), "front": (0, -42, 25, 17)}


def joints(P, style):
    J = {"hips": (0, -40), "spine": (2, -56), "neck": P["neck"], "head": P["neck"]}
    if style == "professional":
        g = PRO_HEAD["side"]
        J["eye_r"] = g["eyes"][0][:2]
        J["ear_r"], J["ear_l"] = g["ears"][0][1], g["ears"][1][1]
        J["jaw"] = (40, -132)
    else:
        g = head_geo(P, "side")
        J["eye_r"] = g["eyes"][0][:2]
        J["ear_r"], J["ear_l"] = g["ears"][0][1], g["ears"][1][1]
        J["jaw"] = (g["muzzle"][0] - g["muzzle"][2] * 0.6, g["muzzle"][1])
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
    """Front-view pivots: shoulders at the chest sides, hind legs apart (a gap of about 4 outline widths)."""
    if style == "professional":
        S, E, W = (13, -114), (17, -96), (15, -78)
        H, K, A = (15, -48), (16, -28), (14, -10)
    else:
        cx, cy, crx, cry = P["chest"]
        S, E, W = (crx - 2, P["S"][1]), (crx + 2, P["E"][1] + 2), (crx - 4, P["W"][1] + 6)
        lx = P["lw"][1] / 2 + P["ol"] * 2.4
        H, K, A = (lx + 4, P["H"][1]), (lx + 3, P["K"][1]), (lx + 2, P["A"][1])
    out = {}
    for s, k in (("r", -1), ("l", 1)):
        for pid, p in (("arm_upper", S), ("arm_lower", E), ("hand", W)):
            out[f"{pid}_{s}"] = (p[0] * k, p[1])
        for pid, p in (("leg_upper", H), ("leg_lower", K), ("foot", A)):
            out[f"{pid}_{s}"] = (p[0] * k, p[1])
    return out


def tail_front(P, style):
    """Front view: the tail lies on the ground and sweeps out to the viewer's left behind the far foot."""
    if style == "professional":
        return [(-10, -36), (-22, -26), (-34, -14), (-46, -8), (-58, -6), (-66, -6)]
    w = P["pelvis"][2]
    return [(-w * 0.4, -24), (-w * 0.8, -16), (-w - 6, -10), (-w - 16, -8), (-w - 25, -8), (-w - 32, -9)]


# ── drawing ───────────────────────────────────────────────────────────────

def draw_tail(r, K, P, J, view):
    t = P["tail"] if view != "front" else tail_front(P, K.style)
    n = len(t)
    w0, w1 = P["tw"]

    def w(i):
        return w0 + (w1 - w0) * i / (n - 1)
    spans = [(0, 3), (2, n - 1)]
    for i, (a, b) in enumerate(spans):
        pick(r, f"tail_{i + 1}", view)
        pts = t[a:b + 1]
        if K.style == "rounded":
            for j in range(len(pts) - 1):
                K.r.capsule(pts[j], pts[j + 1], w(a + j) / 2, w(a + j + 1) / 2, "$fur")
        else:
            c = even(pts, 3, closed=False) if K.style == "professional" else pts
            K.r.poly(ribbon(c, w(a), w(b), tip=(w(b) * 0.8 if i == 1 else 0)), "$fur",
                     smooth=K.style == "professional")
        r.draw()


def draw_head_blob(r, K, P, J, view):
    """rounded / simple head, muzzle, ears, eyes for one view."""
    g = head_geo(P, view)
    rx, ry = P["hrx"], P["hry"]
    cx, cy = g["c"]
    simple = K.style == "simple"
    pick(r, "head", view)
    K.blob(cx, cy, rx, ry, "$fur", n=12)
    K.chord(cx, cy, rx, ry, n=12)
    if view == "front":
        mx, my, mrx, mry = g["muzzle"]
        K.blob(mx, my, mrx, mry, "$belly", n=10, stroke="none")
        for nx, ny in g["noses"]:
            K.blob(nx, ny, rx * 0.17, rx * 0.12, "$nose", n=6, stroke="none")
    r.line([list(p) for p in g["mouth"]], "$line", 2.6 if not simple else 2.4)
    r.draw()
    pick(r, "jaw", view)
    if view != "front":
        mx, my, mrx, mry = g["muzzle"]
        K.blob(mx, my, mrx, mry, "$fur", n=10)
        chx, chy, chrx, chry = g["chin"]
        K.blob(chx, chy, chrx, chry, "$belly", n=8, stroke="none")
        for nx, ny in g["noses"]:
            K.blob(nx - rx * 0.06, ny, rx * 0.13, rx * 0.11, "$nose", n=6, stroke="none")
    r.draw()
    for s, base, tip, ew in g["ears"]:
        pick(r, f"ear_{s}", view)
        far = view != "front" and s == "l"
        K.ear(base, tip, ew, "$fur.shade" if far else "$fur")
        if not far:
            mid = ((base[0] + tip[0]) / 2, (base[1] + tip[1]) / 2)
            K.ear(((base[0] + mid[0]) / 2, (base[1] + mid[1]) / 2 + 2),
                  (tip[0] + (mid[0] - tip[0]) * 0.3, tip[1] + (mid[1] - tip[1]) * 0.3), ew * 0.45, "$belly",
                  stroke="none")
        r.draw()
    for name in ("", "closed"):
        pick(r, "eye_r", view, name)
        for ex, ey, k in g["eyes"]:
            ery = ry * (0.17 if K.style == "rounded" else 0.16) * k
            erx = ery * 0.8
            if name:
                r.line([[ex - erx * 1.3, ey], [ex, ey + erx * 0.7], [ex + erx * 1.3, ey]], "$eye",
                       3 if K.style == "rounded" else 2.4)
            else:
                r.ellipse(ex, ey, erx, ery, "$eye", stroke="none")
                if K.style == "rounded":
                    r.circle(ex + erx * 0.4, ey - ery * 0.45, max(2.0, erx * 0.5), "#ffffff", stroke="none")
    r.draw()


def draw_head_pro(r, K, P, J, view):
    g = PRO_HEAD[view]
    pick(r, "head", view)
    if g["skull"]:
        r.poly(even(g["skull"], 2.5), "$fur", smooth=True)
        r.poly(g["chin"], "$belly", smooth=True, stroke="none")
        for nx, ny in g["noses"]:
            r.ellipse(nx - 1, ny, 2.6, 1.8, "$nose", stroke="none")
    else:
        cx, cy, rx, ry = g["c"]
        r.ellipse(cx, cy, rx, ry, "$fur")
    gx, gy, grx, gry, grot = g["gloss"]
    r.ellipse(gx, gy, grx, gry, "$fur.light", rotate=grot, stroke="none")
    r.line([list(p) for p in g["mouth"]], "$line", 1.4)
    r.draw()
    pick(r, "jaw", view)
    if not g["skull"]:
        mx, my, mrx, mry = g["muzzle"]
        if view == "front":
            r.ellipse(mx, my, mrx, mry, "$belly", stroke="none")
        else:
            r.ellipse(mx, my, mrx, mry, "$fur")
            r.ellipse(mx + 1, my + mry * 0.45, mrx * 0.7, mry * 0.4, "$belly", stroke="none")
        for nx, ny in g["noses"]:
            r.ellipse(nx, ny, 2.6, 1.8, "$nose", stroke="none")
    r.draw()
    for s, base, tip, ew in g["ears"]:
        pick(r, f"ear_{s}", view)
        far = view != "front" and s == "l"
        K.ear(base, tip, ew, "$fur.shade" if far else "$fur")
        if not far:
            mid = ((base[0] + tip[0]) / 2, (base[1] + tip[1]) / 2)
            K.ear(((base[0] + mid[0]) / 2, (base[1] + mid[1]) / 2 + 1),
                  (tip[0] + (mid[0] - tip[0]) * 0.3, tip[1] + (mid[1] - tip[1]) * 0.3), ew * 0.45, "$belly",
                  stroke="none")
        r.draw()
    for name in ("", "closed"):
        pick(r, "eye_r", view, name)
        for ex, ey, k in g["eyes"]:
            erx, ery = 1.9 * k, 2.4 * k
            if name:
                r.line([[ex - erx * 1.4, ey], [ex, ey + erx * 0.6], [ex + erx * 1.4, ey]], "$eye", 1.4)
            else:
                r.ellipse(ex, ey, erx, ery, "$eye", stroke="none")
                r.circle(ex + erx * 0.35, ey - ery * 0.4, 1.05, "#ffffff", stroke="none")
    r.draw()


def draw_torso(r, K, P, J, view):
    if K.style == "professional":
        g = PRO_TORSO[view]
        pick(r, "spine", view)
        r.poly(even(g["body"], 3), "$fur", smooth=True)
        r.poly(g["shade"], "$fur.shade", smooth=True, stroke="none")
        r.poly(g["belly"], "$belly", smooth=True, stroke="none")
        r.draw()
        pick(r, "hips", view)
        hx, hy, hrx, hry = PRO_HIPS[view]
        r.ellipse(hx, hy, hrx, hry, "$fur")
        r.draw()
        return
    cx, cy, crx, cry = P["chest"]
    px, py, prx, pry = P["pelvis"]
    if view == "front":
        cx = px = 0
        prx += 3
        bx, brx = 0, crx * 0.6
    elif view == "three_quarter":
        cx, px, crx, prx = cx - 1, px + 1, crx + 1, prx + 1
        bx, brx = cx + crx * 0.3, crx * 0.55
    else:
        bx, brx = cx + crx * 0.42, crx * 0.5
    pick(r, "spine", view)
    K.blob(cx, cy, crx, cry, "$fur", n=12)
    K.chord(cx, cy, crx, cry, n=12)
    K.blob(bx, cy + cry * 0.2, brx, cry * 0.7, "$belly", n=10, stroke="none")
    r.draw()
    pick(r, "hips", view)
    K.blob(px, py, prx, pry, "$fur", n=12)
    K.chord(px, py, prx, pry, n=12)
    r.draw()


def draw_foot(r, K, P, A, view, s, fill):
    ax, ay = A
    if view == "front":
        out = 1 if s == "r" else -1
        fx = ax + out * 1.5
        if K.style == "rounded":
            r.ellipse(fx, -6.5, 8.5, 6.5, fill)
        elif K.style == "simple":
            r.poly(chamfer([[fx - 7.5, -11], [fx + 7.5, -11], [fx + 9, 0], [fx - 9, 0]], 2.2), fill)
        else:
            r.poly([[fx - 4.5, -9], [fx + 4.5, -9], [fx + 6.5, -4], [fx + 6, 0], [fx - 6, 0], [fx - 6.5, -4]], fill,
                   smooth=True)
        return
    if K.style == "rounded":
        fl, fh = P["foot"]
        r.ellipse(ax + fl * 0.38, -fh, fl * 0.62, fh, fill)
    elif K.style == "simple":
        fl, fh = P["foot"]
        r.poly(chamfer([[ax - 6, -13], [ax + 4, -11], [ax + fl - 4, -8], [ax + fl, -4], [ax + fl, 0], [ax - 7, 0]],
                       2.0), fill)
    else:
        r.poly(even([[ax - 6, -14], [ax + 2, -11], [ax + 22, -8], [ax + 48, -6.5], [ax + 56, -4], [ax + 56.5, 0],
                     [ax - 7, 0], [ax - 8.5, -6]], 3), fill, smooth=True)


def draw_hand(r, K, P, W, view, s, fill):
    wx, wy = W
    if K.style == "rounded":
        r.ellipse(wx + 2.5, wy + 1, P["hand"] * 1.1, P["hand"], fill)
    elif K.style == "simple":
        h = P["hand"]
        r.poly(chamfer([[wx - 2, wy - h], [wx + h * 1.6, wy - h * 0.8], [wx + h * 1.8, wy + h], [wx - 1, wy + h]],
                       1.8), fill)
    else:
        d = 1 if view != "front" else (-1 if s == "r" else 1)
        r.poly([[wx - 3 * d, wy - 3], [wx + 3 * d, wy - 3.5], [wx + 6.5 * d, wy - 1], [wx + 7.5 * d, wy + 2.5],
                [wx + 4 * d, wy + 4.5], [wx - 2 * d, wy + 3.5]], fill, smooth=True)
        r.poly([[wx + 2 * d, wy - 3], [wx + 5.5 * d, wy - 6], [wx + 7 * d, wy - 4.5], [wx + 5 * d, wy - 1]], fill,
               smooth=True)


def draw_limbs(r, K, P, J, view):
    FL = front_limbs(P, K.style)
    for s in ("l", "r"):
        far = s == "l" and view != "front"
        fur = "$fur.shade" if far else "$fur"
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
        K.limb(S, E, aw[0], am, fur)
        r.draw()
        pick(r, f"arm_lower_{s}", view)
        K.limb(E, W, am, aw[1], fur)
        r.draw()
        pick(r, f"hand_{s}", view)
        draw_hand(r, K, P, W, view, s, fur)
        r.draw()
        pick(r, f"leg_upper_{s}", view)
        if view == "front" and K.style != "professional":
            K.limb(H, Kn, lw[0] * 0.7, lm * 0.8, fur)
        else:
            K.limb(H, Kn, lw[0], lm, fur)
        r.draw()
        pick(r, f"leg_lower_{s}", view)
        K.limb(Kn, A, lm * (0.8 if view == "front" else 0.62), lw[1], fur)
        r.draw()
        pick(r, f"foot_{s}", view)
        draw_foot(r, K, P, A, view, s, fur)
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
                elif pid in ("head", "neck"):
                    pr["joint_x"] = 0
            pose[pid] = pr
        r.view(v, pose)


COLOURS = {
    "rounded": {"fur": "#d9823f", "belly": "#fff3dc", "eye": "#2b2118", "nose": "#5d4037", "line": "#5a2c0e"},
    "simple": {"fur": "#d0874a", "belly": "#fff3dc", "eye": "#2b2118", "nose": "#5d4037", "line": "#7a4520"},
    "professional": {"fur": "#ad6a3e", "belly": "#f1dfc4", "eye": "#262b33", "nose": "#3e2618", "line": "#472a18"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P, style)
    r = Rig("Kangaroo", "biped", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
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
    r.data["merge_outline"] = ["arm_upper_r", "arm_upper_l", "leg_upper_r", "leg_upper_l", "jaw", "tail_1"]
    label = {"rounded": "Rounded (picture-book)", "simple": "Simple (cut card)", "professional": "Professional"}[style]
    r.data["description"] = (f"{label} kangaroo standing on its long hind feet, side view facing right; three-quarter "
                             "and front views; long ears, short forearms, thick tail on the ground; moves by hops.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "kangaroo"))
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
        sheet.save(os.path.join(a.out, f"kangaroo-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        bad += bool(found)
        print(name, "issues:", found or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
