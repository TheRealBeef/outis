#!/usr/bin/env python3
"""Monkey in every style (rounded, simple, professional) from one shared structure (biped template, plan
upright), built by following the asset prompt (Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/monkey.py                         # every style: check sheets (no save)
    python scripts/dev/assets/items/monkey.py --style simple --save   # check, save when the self-check is clear

Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
Standing monkey: round head with a tan face mask and a muzzle, big round ears, long arms (hands by the thighs),
short bent legs with long feet, a long tail curling up behind (tail_1 -> tail_2).
Views: side (drawn), three_quarter (head and torso turned, limbs as drawn), front.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, chord_split, ellipse_points, even, ribbon  # noqa: E402

META = dict(id="monkey", name="monkey", emoji="1F412", group="animals_nature", subgroup="animal-mammal",
            tags=["monkey", "ape", "primate", "animal", "mammal", "jungle"], kind="creature", template="biped",
            size_cm={"h": 60, "w": 38}, plan="upright", drawn="side", main="fur", tier=1)
VIEWS = ("side", "three_quarter", "front")

SKELETON = {
    "hips": (None, 0, 0, 0), "spine": ("hips", 2, 2, 2), "neck": ("spine", 3, 3, 3), "head": ("neck", 6, 6, 6),
    "ear_l": ("head", 4, 4, 4), "ear_r": ("head", 5, 5, 5), "jaw": ("head", 7, 7, 7), "eye_r": ("head", 9, 9, 9),
    "tail_1": ("hips", -6, -6, -10), "tail_2": ("tail_1", -7, -7, -11),
    "arm_upper_l": ("spine", -20, -20, 20), "arm_lower_l": ("arm_upper_l", -19, -19, 21),
    "hand_l": ("arm_lower_l", -18, -18, 22),
    "leg_upper_l": ("hips", -15, -15, 1), "leg_lower_l": ("leg_upper_l", -14, -14, 1.5),
    "foot_l": ("leg_lower_l", -13, -13, 3),
    "leg_upper_r": ("hips", 1, 1, 1), "leg_lower_r": ("leg_upper_r", 1.5, 1.5, 1.5), "foot_r": ("leg_lower_r", 3, 3, 3),
    "arm_upper_r": ("spine", 20, 20, 20), "arm_lower_r": ("arm_upper_r", 21, 21, 21),
    "hand_r": ("arm_lower_r", 22, 22, 22),
}
# facing views: cancel the idle's arm spread so the arms hang straight (as the person base does)
VIEW_ROT = {"front": {"arm_upper_r": 4, "arm_lower_r": 12, "arm_upper_l": -5, "arm_lower_l": 8},
            "three_quarter": {}}

PROPS = {
    "rounded": dict(hc=(8, -118), hrx=30, hry=29, chest=(4, -70, 21, 23), pelvis=(0, -46, 22, 19),
                    S=(6, -84), E=(9, -61), W=(11, -40), H=(0, -40), K=(6, -22), A=(2, -9),
                    aw=(14, 13), lw=(16, 15), hand=(7.5, 8.5), foot=(13, 6), neck=(6, -90), far=-6, ol=5.0,
                    tail=[(-16, -40), (-30, -37), (-42, -44), (-48, -58), (-46, -71), (-37, -77), (-31, -71)],
                    tw=(12, 7)),
    "simple": dict(hc=(8, -134), hrx=24, hry=23, chest=(4, -86, 20, 25), pelvis=(0, -55, 21, 18),
                   S=(6, -104), E=(9, -76), W=(11, -46), H=(0, -50), K=(6, -28), A=(2, -10),
                   aw=(14, 11), lw=(17, 13), hand=(6, 7), foot=(12, 5), neck=(6, -110), far=-6, ol=3.2, fso=8,
                   tail=[(-16, -50), (-31, -47), (-45, -55), (-51, -72), (-47, -87), (-37, -91), (-32, -84)],
                   tw=(11, 5)),
    "professional": dict(hc=(10, -152), hrx=15, hry=15, S=(3, -128), E=(6, -98), W=(10, -68), H=(-2, -80),
                         K=(8, -46), A=(0, -10), aw=(11, 7.5), lw=(18, 9), neck=(6, -138), far=-5, ol=2.0,
                         tail=[(-15, -82), (-33, -75), (-51, -80), (-61, -98), (-60, -116), (-50, -124),
                               (-43, -117)],
                         tw=(8, 4)),
}
TAIL_J = (0, 3)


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
    """Select a drawing of the current part: the main one (side), the view's, or name@view."""
    if name:
        return r.draw(name if view == "side" else f"{name}@{view}")
    return r.draw(None if view == "side" else view)


def pick(r, pid, view="side", name=""):
    """Select an existing part and one of its drawings (parts are made once, by the skeleton)."""
    r._cur = next(p for p in r.data["parts"] if p["id"] == pid)
    r._into = None
    return into(r, view, name)


def part(r, P, J, pid):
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

    def chord(self, cx, cy, rx, ry, n=10):
        """simple: the straight-chord shade over the lower right of a faceted blob."""
        if self.style != "simple":
            return
        pts = [list(p) for p in chamfer([list(p) for p in ellipse_points(cx, cy, rx, ry, n=n)], 1.4)]
        _lit, dark = chord_split(pts, (cx - rx * 0.1, cy + ry * 1.2), (cx + rx * 1.2, cy - ry * 0.05), least=5)
        if dark:
            self.r.poly(dark, "$fur.shade", stroke="none")


# ── head / face per view (rounded + simple share the layout, each with its own primitives) ───

def head_geo(P, view):
    (hx, hy), rx, ry = P["hc"], P["hrx"], P["hry"]
    if view == "side":
        return dict(c=(hx, hy), muzzle=(hx + rx * 0.8, hy + ry * 0.4, rx * 0.44, ry * 0.38),
                    masks=[(hx + rx * 0.4, hy - ry * 0.16, rx * 0.42, rx * 0.42)],
                    eyes=[(hx + rx * 0.63, hy - ry * 0.24, 1.0)], noses=[(hx + rx * 1.12, hy + ry * 0.3)],
                    mouth=[(hx + rx * 0.86, hy + ry * 0.62), (hx + rx * 1.0, hy + ry * 0.68),
                           (hx + rx * 1.14, hy + ry * 0.6)],
                    ears=[("r", hx - rx * 0.88, hy - ry * 0.05, rx * 0.4, -1), ("l", hx - rx * 0.72, hy - ry * 0.5,
                                                                                  rx * 0.33, -1)])
    if view == "front":
        return dict(c=(0, hy), muzzle=(0, hy + ry * 0.47, rx * 0.5, ry * 0.38),
                    masks=[(-rx * 0.33, hy - ry * 0.17, rx * 0.37, rx * 0.37),
                           (rx * 0.33, hy - ry * 0.17, rx * 0.37, rx * 0.37)],
                    eyes=[(-rx * 0.33, hy - ry * 0.2, 1.0), (rx * 0.33, hy - ry * 0.2, 1.0)],
                    noses=[(-rx * 0.1, hy + ry * 0.33), (rx * 0.1, hy + ry * 0.33)],
                    mouth=[(-rx * 0.24, hy + ry * 0.64), (0, hy + ry * 0.72), (rx * 0.24, hy + ry * 0.64)],
                    ears=[("r", rx * 1.02, hy - ry * 0.05, rx * 0.4, 1), ("l", -rx * 1.02, hy - ry * 0.05,
                                                                          rx * 0.4, -1)])
    cx = hx - 4
    return dict(c=(cx, hy), muzzle=(cx + rx * 0.62, hy + ry * 0.43, rx * 0.46, ry * 0.37),
                masks=[(cx - rx * 0.06, hy - ry * 0.17, rx * 0.3, rx * 0.33),
                       (cx + rx * 0.46, hy - ry * 0.17, rx * 0.36, rx * 0.36)],
                eyes=[(cx - rx * 0.05, hy - ry * 0.2, 0.8), (cx + rx * 0.52, hy - ry * 0.22, 1.05)],
                noses=[(cx + rx * 0.86, hy + ry * 0.3)],
                mouth=[(cx + rx * 0.5, hy + ry * 0.62), (cx + rx * 0.68, hy + ry * 0.7),
                       (cx + rx * 0.86, hy + ry * 0.61)],
                ears=[("r", cx - rx * 0.95, hy - ry * 0.03, rx * 0.4, -1), ("l", cx + rx * 0.86, hy - ry * 0.42,
                                                                             rx * 0.3, 1)])


# ── professional head / torso contours (real ratios) ──────────────────────

PRO_HEAD = {
    "side": dict(skull=[(-5, -150), (-2, -161), (8, -167), (19, -164), (25, -158), (27, -152), (32, -148),
                        (34, -144), (32, -139), (26, -136), (16, -137), (6, -139), (-2, -143)],
                 mask=[(17, -161), (24, -158), (26.5, -152), (31, -148), (32.5, -144), (30.5, -140), (26, -138),
                       (17, -139.5), (13, -146), (13, -155)],
                 muzzle=None, eyes=[(21.5, -154, 1.0)], noses=[(31.5, -146.2)],
                 mouth=[(26.5, -140.6), (29.5, -140.2), (32, -141)], gloss=(4, -161, 5.5, 1.7, -25),
                 ears=[("r", 1, -152, 5, 6.5, 0, 7), ("l", -1, -154, 3, 4, 0, 4)]),
    "three_quarter": dict(skull=None, c=(5, -153, 15, 14.5), muzzle=(16.5, -142.5, 8, 5.5),
                          masks=[(1.5, -154, 4.6, 5.4), (13, -154, 6.4, 6.4)],
                          eyes=[(1.5, -154.5, 0.8), (13, -154.5, 1.0)], noses=[(21, -144)],
                          mouth=[(12.5, -139.4), (16, -138.6), (19.5, -139.6)], gloss=(-1, -162, 4.5, 1.5, -15),
                          ears=[("r", -10.5, -152, 5, 6.5, -1.5, 4), ("l", 19, -157, 3.5, 5, 1.0, 4)]),
    "front": dict(skull=None, c=(0, -153, 15, 14.5), muzzle=(0, -140.5, 7.5, 5),
                  masks=[(-5.5, -154, 5.6, 6.2), (5.5, -154, 5.6, 6.2)],
                  eyes=[(-5.5, -154.5, 1.0), (5.5, -154.5, 1.0)], noses=[(-1.6, -142.6), (1.6, -142.6)],
                  mouth=[(-3.6, -138.6), (0, -137.8), (3.6, -138.6)], gloss=(-6, -162, 4.5, 1.5, -15),
                  ears=[("r", 15.5, -152, 5, 6.5, 1.5, 4), ("l", -15.5, -152, 5, 6.5, -1.5, 4)]),
}
PRO_TORSO = {
    "side": dict(body=[(-2, -140), (8, -137), (14, -122), (15.5, -102), (13, -86), (6, -74), (-6, -72), (-15, -78),
                       (-17.5, -94), (-15.5, -114), (-10, -130)],
                 belly=[(9, -122), (12.5, -110), (13, -96), (10, -84), (4, -86), (4.5, -104)],
                 shade=[(-3, -137), (-10, -127), (-15, -113), (-16.5, -94), (-14, -80), (-10, -83), (-12, -98),
                        (-11, -114), (-6, -127)]),
    "three_quarter": dict(body=[(-1, -140), (10, -138), (17, -126), (17, -104), (14, -88), (8, -74), (-6, -72),
                                (-14, -80), (-15.5, -96), (-14, -116), (-9, -132)],
                          belly=[(6, -126), (12, -116), (12.5, -98), (9, -82), (2, -82), (-1, -100), (0, -118)],
                          shade=[(15.5, -122), (15.5, -104), (13, -90), (8, -78), (11, -94), (13.5, -106),
                                 (13.5, -120)]),
    "front": dict(body=[(0, -140), (8, -139), (15, -133), (17, -122), (14, -106), (13, -92), (15, -80), (10, -72),
                        (0, -70), (-10, -72), (-15, -80), (-13, -92), (-14, -106), (-17, -122), (-15, -133),
                        (-8, -139)],
                  belly=[(0, -127), (7, -119), (8, -100), (6, -85), (0, -79), (-6, -85), (-8, -100), (-7, -119)],
                  shade=[(14.5, -130), (15.5, -122), (12.6, -106), (11.8, -92), (13, -82), (10, -82), (10, -94),
                         (10.8, -108), (12.6, -122)]),
}


def joints(P, style):
    hx, hy = P["hc"]
    J = {"hips": (0, P["H"][1] - 4), "spine": (0, P["H"][1] - 8), "neck": P["neck"], "head": P["neck"]}
    if style == "professional":
        J["eye_r"] = (21.5, -154)
        J["ear_r"], J["ear_l"] = (1, -152), (-1, -154)
        J["jaw"] = (24, -143)
    else:
        g = head_geo(P, "side")
        J["eye_r"] = g["eyes"][0][:2]
        J["ear_r"], J["ear_l"] = g["ears"][0][1:3], g["ears"][1][1:3]
        J["jaw"] = (g["muzzle"][0] - g["muzzle"][2] * 0.6, g["muzzle"][1])
    for s, dx in (("l", P["far"]), ("r", 0)):
        J[f"arm_upper_{s}"] = (P["S"][0] + dx, P["S"][1])
        J[f"arm_lower_{s}"] = (P["E"][0] + dx, P["E"][1])
        J[f"hand_{s}"] = (P["W"][0] + dx, P["W"][1])
        J[f"leg_upper_{s}"] = (P["H"][0] + dx, P["H"][1])
        J[f"leg_lower_{s}"] = (P["K"][0] + dx, P["K"][1])
        J[f"foot_{s}"] = (P["A"][0] + dx, P["A"][1])
    for i, k in enumerate(TAIL_J):
        J[f"tail_{i + 1}"] = P["tail"][k]
    return J


def front_limbs(P, style):
    """Front-view pivots: shoulders at the chest sides, legs apart (a gap of about 4 outline widths)."""
    if style == "professional":
        S, E, W = (17, -128), (21, -98), (23, -68)
        H, K, A = (9.5, -80), (11.5, -46), (11.5, -10)
    else:
        cx, cy, crx, cry = P["chest"]
        o = P.get("fso", 3)
        S, E, W = (crx + o, P["S"][1] + 6), (crx + o + 2, P["E"][1] + 5), (crx + o + 3, P["W"][1] + 2)
        lx = P["lw"][0] / 2 + P["ol"] * 2.1
        H, K, A = (lx, P["H"][1]), (lx, P["K"][1]), (lx, P["A"][1])
    out = {}
    fr = -1
    for s, k in (("r", fr), ("l", -fr)):
        for pid, p in (("arm_upper", S), ("arm_lower", E), ("hand", W), ("leg_upper", H), ("leg_lower", K),
                       ("foot", A)):
            out[f"{pid}_{s}"] = (p[0] * k, p[1])
    return out


def tail_front(P):
    t = P["tail"]
    hy = P["H"][1]
    w = P["pelvis"][2] if "pelvis" in P else 15
    return [(-6, hy + 2), (-w - 4, hy + 10), (-w - 16, hy + 6), (-w - 22, hy - 6), (-w - 20, hy - 19),
            (-w - 12, hy - 24), (-w - 8, hy - 18)] if t else []


# ── drawing ───────────────────────────────────────────────────────────────

def draw_tail(r, K, P, J, view):
    t = P["tail"] if view != "front" else tail_front(P)
    n = len(t)
    w0, w1 = P["tw"]

    def w(i):
        return w0 + (w1 - w0) * i / (n - 1)
    spans = [(0, 4), (3, n - 1)]
    for i, (a, b) in enumerate(spans):
        pid = f"tail_{i + 1}"
        pick(r, pid, view)
        pts = t[max(0, a - (1 if i else 0)):b + 1] if i else t[a:b + 1]
        i0 = max(0, a - (1 if i else 0)) if i else a
        if K.style == "rounded":
            for j in range(len(pts) - 1):
                K.r.capsule(pts[j], pts[j + 1], w(i0 + j) / 2, w(i0 + j + 1) / 2, "$fur")
        else:
            c = even(pts, 3, closed=False) if K.style == "professional" else pts
            K.r.poly(ribbon(c, w(i0), w(b), tip=(w(b) * 0.8 if i == 1 else 0)), "$fur",
                     smooth=K.style == "professional")
        r.draw()


def draw_head_blob(r, K, P, J, view):
    """rounded / simple head, ears, eyes for one view."""
    g = head_geo(P, view)
    rx, ry = P["hrx"], P["hry"]
    cx, cy = g["c"]
    simple = K.style == "simple"
    pick(r, "head", view)
    K.blob(cx, cy, rx, ry, "$fur", n=12)
    K.chord(cx, cy, rx, ry, n=12)
    for mx, my, mrx, mry in g["masks"]:
        K.blob(mx, my, mrx, mry, "$skin", n=10, stroke="none")
    r.line([list(p) for p in g["mouth"]], "$line", 2.6 if not simple else 2.4)
    r.draw()
    pick(r, "jaw", view)
    mx, my, mrx, mry = g["muzzle"]
    K.blob(mx, my, mrx, mry, "$skin", n=10, **({"stroke": "none"} if view == "front" else {}))
    for nx, ny in g["noses"]:
        K.blob(nx, ny, rx * 0.1, rx * 0.095, "$nose", n=6, stroke="none")
    r.draw()
    for s, ex, ey, er, out in g["ears"]:
        pick(r, f"ear_{s}", view)
        far = view == "side" and s == "l"
        K.blob(ex, ey, er, er, "$fur.shade" if far else "$fur", n=8)
        if not far:
            K.blob(ex + out * er * 0.25, ey, er * 0.55, er * 0.55, "$skin", n=8, stroke="none")
        r.draw()
    for name in ("", "closed"):
        pick(r, "eye_r", view, name)
        for ex, ey, k in g["eyes"]:
            ery = ry * (0.17 if K.style == "rounded" else 0.15) * k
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
        r.poly(g["skull"], "$fur", smooth=True)
        r.poly(g["mask"], "$skin", smooth=True, stroke="none")
    else:
        cx, cy, rx, ry = g["c"]
        r.ellipse(cx, cy, rx, ry, "$fur")
        for mx, my, mrx, mry in g["masks"]:
            r.ellipse(mx, my, mrx, mry, "$skin", stroke="none")
    gx, gy, grx, gry, grot = g["gloss"]
    r.ellipse(gx, gy, grx, gry, "$fur.light", rotate=grot, stroke="none")
    if not g["muzzle"]:
        for nx, ny in g["noses"]:
            r.ellipse(nx, ny, 1.5, 1.15, "$nose", stroke="none")
    r.line([list(p) for p in g["mouth"]], "$line", 1.4)
    r.draw()
    pick(r, "jaw", view)
    if g["muzzle"]:
        mx, my, mrx, mry = g["muzzle"]
        r.ellipse(mx, my, mrx, mry, "$skin")
        for nx, ny in g["noses"]:
            r.ellipse(nx, ny, 1.5, 1.15, "$nose", stroke="none")
    r.draw()
    for s, ex, ey, erx, ery, out, _z in g["ears"]:
        pick(r, f"ear_{s}", view)
        far = view == "side" and s == "l"
        r.ellipse(ex, ey, erx, ery, "$fur.shade" if far else "$fur")
        if not far:
            r.ellipse(ex + out, ey, erx * 0.56, ery * 0.64, "$skin", stroke="none")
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
        r.poly(g["body"], "$fur", smooth=True)
        r.poly(g["shade"], "$fur.shade", smooth=True, stroke="none")
        r.poly(g["belly"], "$skin", smooth=True, stroke="none")
        r.draw()
        pick(r, "hips", view)
        r.ellipse(0 if view == "front" else -2, -80, 15, 11, "$fur")
        r.draw()
        return
    cx, cy, crx, cry = P["chest"]
    px, py, prx, pry = P["pelvis"]
    if view == "front":
        cx = px = 0
        bx, brx = 0, crx * 0.6
    elif view == "three_quarter":
        cx, px, crx, prx = cx - 1, px + 1, crx + 1, prx + 1
        bx, brx = cx + crx * 0.35, crx * 0.55
    else:
        bx, brx = cx + crx * 0.45, crx * 0.48
    pick(r, "spine", view)
    K.blob(cx, cy, crx, cry, "$fur", n=12)
    K.chord(cx, cy, crx, cry, n=12)
    K.blob(bx, cy + cry * 0.22, brx, cry * 0.68, "$skin", n=10, stroke="none")
    r.draw()
    pick(r, "hips", view)
    K.blob(px, py, prx, pry, "$fur", n=10)
    K.chord(px, py, prx, pry, n=10)
    r.draw()


def draw_limbs(r, K, P, J, view):
    pro = K.style == "professional"
    FL = front_limbs(P, K.style)
    for s in ("l", "r"):
        far = s == "l" and view != "front"
        fur = "$fur.shade" if far else "$fur"
        skin = "$skin.shade" if far else "$skin"
        if view == "front":
            S, E, W = FL[f"arm_upper_{s}"], FL[f"arm_lower_{s}"], FL[f"hand_{s}"]
            H, Kn, A = FL[f"leg_upper_{s}"], FL[f"leg_lower_{s}"], FL[f"foot_{s}"]
            out = (1 if s == "r" else -1) * (-1 if K.style == "rounded" else 1)
        else:
            S, E, W = J[f"arm_upper_{s}"], J[f"arm_lower_{s}"], J[f"hand_{s}"]
            H, Kn, A = J[f"leg_upper_{s}"], J[f"leg_lower_{s}"], J[f"foot_{s}"]
            out = 0
        aw, lw = P["aw"], P["lw"]
        am = (aw[0] + aw[1]) / 2
        lm = (lw[0] + lw[1]) / 2

        def sel(pid):
            pick(r, pid, view)
        sel(f"arm_upper_{s}")
        K.limb(S, E, aw[0], am, fur)
        r.draw()
        sel(f"arm_lower_{s}")
        K.limb(E, W, am, aw[1], fur)
        r.draw()
        sel(f"hand_{s}")
        wx, wy = W
        if K.style == "rounded":
            r.ellipse(wx + 1 + out, wy + P["hand"][1] * 0.8, P["hand"][0], P["hand"][1], skin)
        elif K.style == "simple":
            hw, hh = P["hand"]
            r.poly(chamfer([[wx - hw, wy - 3], [wx + hw, wy - 3], [wx + hw + 0.5, wy + hh * 1.7],
                            [wx - hw + 0.5, wy + hh * 1.8]], 2.2), skin)
        else:
            d = 1 if view == "side" else (-1 if s == "r" else 1)
            r.poly([[wx - 4, wy - 2], [wx + 4, wy - 2], [wx + 4.5 * d if d > 0 else wx + 4.5, wy + 3],
                    [wx + 4.6, wy + 10], [wx + 1, wy + 14], [wx - 3, wy + 12.5], [wx - 4.6, wy + 6]], skin,
                   smooth=True)
            r.poly([[wx + 3.5 * d, wy + 2], [wx + 7 * d, wy + 5], [wx + 6.5 * d, wy + 8], [wx + 3.5 * d, wy + 8]],
                   skin, smooth=True)
        r.draw()
        sel(f"leg_upper_{s}")
        K.limb(H, Kn, lw[0], lm, fur)
        r.draw()
        sel(f"leg_lower_{s}")
        K.limb(Kn, A, lm, lw[1], fur)
        r.draw()
        sel(f"foot_{s}")
        ax, ay = A
        if view == "front":
            fx = ax + out * 3
            if K.style == "rounded":
                r.ellipse(fx, -P["foot"][1], P["foot"][0] * 0.78, P["foot"][1], skin)
            elif K.style == "simple":
                r.poly(chamfer([[fx - 9, -9], [fx + 9, -9], [fx + 10, 0], [fx - 10, 0]], 2.2), skin)
            else:
                r.poly([[fx - 5, -7], [fx + 5, -7], [fx + 7.5, -3], [fx + 6.5, 0], [fx - 6.5, 0], [fx - 7.5, -3]],
                       skin, smooth=True)
        elif K.style == "rounded":
            fl, fh = P["foot"]
            r.ellipse(ax + fl * 0.55, -fh, fl, fh, skin)
        elif K.style == "simple":
            r.poly(chamfer([[ax - 7, -11], [ax + 5, -11], [ax + 19, -6], [ax + 19, 0], [ax - 7, 0]], 2.0), skin)
        else:
            r.poly([[ax - 6, -10], [ax + 4, -11], [ax + 16, -6], [ax + 21, -3], [ax + 20.5, 0], [ax - 7, 0]], skin,
                   smooth=True)
        r.draw()


def set_views(r, P, J, style):
    FL = front_limbs(P, style)
    tf = tail_front(P)
    for v, col in (("three_quarter", 2), ("front", 3)):
        pose = {}
        for p in r.data["parts"]:
            if v not in (p.get("swaps") or {}):
                continue
            pid = p["id"]
            pr = {"swap": v}
            z = SKELETON[pid][col]
            if z != p.get("z", SKELETON[pid][1]):
                pr["z"] = z
            if VIEW_ROT[v].get(pid):
                pr["rotate"] = VIEW_ROT[v][pid]
            if v == "front":
                if pid in FL:
                    pr["joint_x"], pr["joint_y"] = round(FL[pid][0], 2), round(FL[pid][1], 2)
                elif pid.startswith("tail_"):
                    q = tf[TAIL_J[int(pid[-1]) - 1]]
                    pr["joint_x"], pr["joint_y"] = round(q[0], 2), round(q[1], 2)
                elif pid in ("head", "neck"):
                    pr["joint_x"] = 0
            pose[pid] = pr
        r.view(v, pose)


COLOURS = {
    "rounded": {"fur": "#b86f34", "skin": "#ffd9a8", "eye": "#2b2118", "nose": "#6e3c1a", "line": "#55300f"},
    "simple": {"fur": "#b97a40", "skin": "#f6d2a2", "eye": "#2b2118", "nose": "#6a3c1c", "line": "#74461f"},
    "professional": {"fur": "#8a5a35", "skin": "#e3bf96", "eye": "#262b33", "nose": "#4a2c18", "line": "#45291a"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P, style)
    r = Rig("Monkey", "biped", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    K = Kit(r, style)
    for pid in SKELETON:
        part(r, P, J, pid)
    if style == "professional":
        next(p for p in r.data["parts"] if p["id"] == "ear_r")["z"] = 7.5
    head = draw_head_pro if style == "professional" else draw_head_blob
    for v in VIEWS:
        draw_torso(r, K, P, J, v)
        head(r, K, P, J, v)
        draw_limbs(r, K, P, J, v)
        draw_tail(r, K, P, J, v)
    set_views(r, P, J, style)
    r.data["merge_outline"] = ["arm_upper_r", "arm_upper_l", "leg_upper_r", "leg_upper_l", "jaw"]
    label = {"rounded": "Rounded (picture-book)", "simple": "Simple (cut card)", "professional": "Professional"}[style]
    r.data["description"] = (f"{label} monkey standing upright, side view facing right; three-quarter and front "
                             "views; long arms, curling tail; walks upright.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "monkey"))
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
        sheet.save(os.path.join(a.out, f"monkey-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        bad += bool(found)
        print(name, "issues:", found or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
