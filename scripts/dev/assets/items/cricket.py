#!/usr/bin/env python3
"""The cricket in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/ant.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/cricket.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/cricket.py --style simple --save  # check, and save when the self-check is clear

Brown house cricket on six legs (quadruped template, body plan crawling like the ant: the middle pair steps on its
own). Insect body on the quadruped bones: hips = the long abdomen (root), wing = the folded forewings lying flat on
the back (extra part, no std; state chirp lifts them, as a chirping cricket does), chest = the saddle shield
(pronotum), head on an empty neck, tail_1 = the two tail spikes (cerci: tail clips wag them), ear_r / ear_l = the
long antennae sweeping up and back (ear clips twitch them), eye_r = the compound eye. Front legs = arm_upper /
arm_lower / hand, hind legs = leg_upper (the thick jumping thigh, knee up above the back) / leg_lower (the long
shin) / foot; the middle pair are extra parts leg_mid_r / leg_mid_l. Front view: the round head over the shield,
antennae up in a V, the hind knees up beside the head, the legs splayed out. Colour variant black (field cricket).
Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, spline  # noqa: E402

META = dict(id="cricket", name="cricket", emoji="1F997", group="animals_nature", subgroup="animal-bug",
            tags=["cricket", "insect", "bug", "animal", "chirp", "grasshopper"], kind="creature",
            template="quadruped", plan="crawling", drawn="side", main="body", tier=3)

SKELETON = {
    "hips": (None, 0), "wing": ("hips", 1), "tail_1": ("hips", -4), "chest": ("hips", 3), "neck": ("chest", 4),
    "head": ("neck", 6), "eye_r": ("head", 9), "ear_l": ("head", -6), "ear_r": ("head", 8),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_mid_l": ("chest", -21),
    "leg_upper_l": ("hips", -22), "leg_lower_l": ("leg_upper_l", -23), "foot_l": ("leg_lower_l", -22),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_mid_r": ("chest", 18),
    "leg_upper_r": ("hips", 16), "leg_lower_r": ("leg_upper_r", 15), "foot_r": ("leg_lower_r", 14),
}
EXTRA = ("leg_mid_l", "leg_mid_r", "wing")
FRONT_Z = {"hips": -30, "wing": -29, "tail_1": -31, "chest": -2,
           "leg_upper_l": -14, "leg_lower_l": -15, "foot_l": -14, "leg_upper_r": -14, "leg_lower_r": -15,
           "foot_r": -14, "leg_mid_l": -8, "leg_mid_r": -8,
           "arm_upper_l": 10, "arm_lower_l": 11, "hand_l": 12, "arm_upper_r": 10, "arm_lower_r": 11, "hand_r": 12,
           "ear_l": 3, "ear_r": 3}
MERGE = ["wing", "leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l", "leg_mid_r", "leg_mid_l"]
NONE = {"stroke": "none"}

J = {"hips": (-6, -36), "wing": (22, -48), "tail_1": (-62, -38), "chest": (24, -38), "neck": (42, -44),
     "head": (44, -44), "ear_r": (60, -58), "ear_l": (54, -60),
     "shoulder": (36, -30), "elbow": (44, -18), "wrist": (47, -6),
     "mid": (14, -30), "mid_knee": (8, -18),
     "hip": (-4, -36), "knee": (-40, -66), "ankle": (-56, -7)}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent,
                  std=None if pid in EXTRA else pid, z=z)


def front_view(r):
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pid = p["id"]
            pose[pid] = {"swap": "front", **({"z": FRONT_Z[pid]} if pid in FRONT_Z else {})}
    return r.view("front", pose)


def sym(half, cx=0.0):
    """A symmetric outline from its right half (top to bottom, x >= cx)."""
    return [[x, y] for x, y in half] + [[2 * cx - x, y] for x, y in reversed(half)]


def seg(a, b, w0, w1, ext=2.0):
    """A tapered quad from joint a to b, reaching ext past a into the parent."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    nx, ny = -uy, ux
    a2 = (a[0] - ux * ext, a[1] - uy * ext)
    b2 = (b[0] + ux * ext * 0.3, b[1] + uy * ext * 0.3)
    return [[round(a2[0] + nx * w0 / 2, 2), round(a2[1] + ny * w0 / 2, 2)],
            [round(b2[0] + nx * w1 / 2, 2), round(b2[1] + ny * w1 / 2, 2)],
            [round(b2[0] - nx * w1 / 2, 2), round(b2[1] - ny * w1 / 2, 2)],
            [round(a2[0] - nx * w0 / 2, 2), round(a2[1] - ny * w0 / 2, 2)]]


def strip(pts, w0, w1):
    """A tapered ribbon along a polyline: an antenna."""
    left, right = [], []
    n = len(pts)
    for i, (x, y) in enumerate(pts):
        a = pts[max(i - 1, 0)]
        b = pts[min(i + 1, n - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        w = (w0 + (w1 - w0) * i / max(n - 1, 1)) / 2
        left.append([round(x - dy / d * w, 2), round(y + dx / d * w, 2)])
        right.append([round(x + dy / d * w, 2), round(y - dx / d * w, 2)])
    return left + right[::-1]


def facets(cx, cy, rx, ry, n=8, rot=0.0):
    """A round thing as n flat facets (simple)."""
    return [[round(cx + rx * math.cos(math.radians(rot + 360 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(rot + 360 * i / n)), 2)] for i in range(n)]


def eyes(r, at, fxs, fy, eye, blink):
    """eye_r: the near eye (side) / both eyes (front), open + closed."""
    ex, ey = at
    part(r, "eye_r", (ex, ey))
    eye(r, ex, ey, False)
    r.draw("front")
    for x in fxs:
        eye(r, x, fy, True)
    r.draw("closed")
    blink(r, ex, ey)
    r.draw("closed@front")
    for x in fxs:
        blink(r, x, fy)
    r.draw()


def head(r, side, front, mouth, mouth_front):
    """head: the side / front drawing with the mouth line (moved into the mouth part by _faces)."""
    part(r, "head", J["head"])
    side(r)
    mouth(r)
    r.draw("front")
    front(r)
    mouth_front(r)
    r.draw()


def antennae(r, near_side, far_side, near_front, far_front):
    """ear_r: the near antenna, ear_l: the far one (shade tone, behind the head); both pivot at their base."""
    part(r, "ear_l", J["ear_l"])
    far_side(r)
    r.draw("front")
    far_front(r)
    r.draw()
    part(r, "ear_r", J["ear_r"])
    near_side(r)
    r.draw("front")
    near_front(r)
    r.draw()


ANT_SIDE = [(60, -58), (70, -76), (68, -92), (54, -103), (30, -108), (2, -107), (-26, -101)]
ANT_FRONT = [(8, -58), (16, -76), (30, -92), (48, -100), (66, -100)]


def antenna_line(pts, dx=0.0, dy=0.0, mirror=False):
    return spline([[(-x if mirror else x) + dx, y + dy] for x, y in pts], per=5, closed=False)


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", J["hips"]).ellipse(-20, -35, 44, 17, "$body", rotate=-3)
    r.ellipse(-16, -24, 30, 5.5, "$belly", rotate=-2, **NONE)
    r.draw("front").ellipse(0, -40, 26, 18, "$body.shade").draw()
    part(r, "wing", J["wing"]).capsule((22, -45), (-62, -42), 9, 7, "$wing")
    r.draw("front").draw()
    part(r, "tail_1", J["tail_1"]).capsule((-60, -39), (-82, -50), 3, 2.4, "$body")
    r.capsule((-62, -37), (-84, -40), 2.8, 2.2, "$body")
    r.draw("front").draw()
    part(r, "chest", J["chest"]).ellipse(30, -40, 15, 15, "$body")
    r.draw("front").ellipse(0, -48, 22, 14, "$body").draw()
    part(r, "neck", J["neck"])
    r.draw("front").draw()
    head(r, lambda r_: r_.circle(54, -44, 18, "$body").ellipse(62, -27, 7, 5, "$body", rotate=20),
         lambda r_: r_.circle(0, -46, 19, "$body").ellipse(0, -28, 8, 5, "$body"),
         lambda r_: r_.line([[67, -34], [61, -31.5], [55, -32.5]], "$line", 3.4),
         lambda r_: r_.line([[-7, -35], [0, -33.5], [7, -35]], "$line", 3.4))
    eyes(r, (58, -49), (-9, 9), -50,
         lambda r_, x, y, f: r_.ellipse(x, y, 4.8, 6.2, "$eye", **NONE).circle(x + 1.6, y - 2.2, 2.1, "#ffffff",
                                                                                **NONE),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 4.6))

    def whip(r_, pts, fill):
        r_.poly(strip(pts, 5.8, 4.6), fill, smooth=True)
        r_.circle(pts[-1][0], pts[-1][1], 2.6, fill)
    antennae(r, lambda r_: whip(r_, antenna_line(ANT_SIDE), "$body"),
             lambda r_: whip(r_, antenna_line(ANT_SIDE, -6, -3), "$body.shade"),
             lambda r_: whip(r_, antenna_line(ANT_FRONT, mirror=True), "$body"),
             lambda r_: whip(r_, antenna_line(ANT_FRONT), "$body"))
    sh, el, wr, md, mk, hp, kn, an = (J[k] for k in ("shoulder", "elbow", "wrist", "mid", "mid_knee", "hip",
                                                     "knee", "ankle"))
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$body.shade" if far else "$body"
        sg = 1 if far else -1

        def m(p):
            return (p[0] + dx, p[1])
        part(r, f"arm_upper_{s}", m(sh)).capsule(m(sh), m(el), 4.4, 3.8, fill)
        r.draw("front").capsule((sg * 10, -30), (sg * 16, -18), 4.4, 3.8, fill).draw()
        part(r, f"arm_lower_{s}", m(el)).capsule(m(el), m(wr), 3.8, 3.4, fill)
        r.draw("front").capsule((sg * 16, -18), (sg * 16, -6), 3.8, 3.4, fill).draw()
        part(r, f"hand_{s}", m(wr)).ellipse(wr[0] + dx + 2, -3.6, 6.5, 3.6, fill)
        r.draw("front").ellipse(sg * 17, -3.6, 6, 3.6, fill).draw()
        part(r, f"leg_mid_{s}", m(md)).capsule(m(md), m(mk), 4.4, 3.8, fill)
        r.capsule(m(mk), (mk[0] + dx - 6, -6), 3.8, 3.4, fill).ellipse(mk[0] + dx - 8, -3.6, 6.5, 3.6, fill)
        r.draw("front").capsule((sg * 14, -32), (sg * 40, -24), 4.4, 3.8, "$body.shade")
        r.capsule((sg * 40, -24), (sg * 46, -6), 3.8, 3.4, "$body.shade").ellipse(sg * 47, -3.6, 6, 3.6,
                                                                                  "$body.shade")
        r.draw()
        part(r, f"leg_upper_{s}", m(hp)).capsule(m(hp), m(kn), 9.5, 5, fill)
        r.draw("front").capsule((sg * 18, -40), (sg * 50, -74), 8.5, 5, fill).draw()
        part(r, f"leg_lower_{s}", m(kn)).capsule(m(kn), m(an), 3.8, 3.2, fill)
        r.draw("front").capsule((sg * 50, -74), (sg * 78, -6), 3.8, 3.2, "$body.shade").draw()
        part(r, f"foot_{s}", m(an)).ellipse(an[0] + dx - 4, -3.6, 7.5, 3.6, fill)
        r.draw("front").ellipse(sg * 80, -3.6, 6.5, 3.6, "$body.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat feet, one chord shade ───

def draw_simple(r):
    import dog as D

    def shaded(pts, a, b, fill="$body"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=4)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)

    abd = [[22, -50], [4, -53], [-24, -52], [-48, -48], [-64, -40], [-66, -32], [-56, -24], [-34, -19],
           [-8, -18], [14, -21], [24, -30]]
    part(r, "hips", J["hips"])
    shaded(abd, (-70, -26), (26, -14))
    r.poly([[-44, -22], [-30, -20], [-6, -19], [12, -22], [6, -25], [-30, -25]], "$belly", **NONE)
    r.draw("front")
    r.poly(facets(0, -40, 26, 18, 10, 18), "$body.shade")
    r.draw()
    part(r, "wing", J["wing"]).poly([[24, -52], [-30, -55], [-62, -50], [-72, -44], [-62, -38], [-30, -36],
                                     [22, -39]], "$wing")
    r.draw("front").draw()
    part(r, "tail_1", J["tail_1"]).poly(seg((-60, -40), (-84, -52), 5.6, 3.6, ext=3), "$body")
    r.poly(seg((-62, -37), (-86, -40), 5.2, 3.4, ext=3), "$body")
    r.draw("front").draw()
    part(r, "chest", J["chest"])
    shaded([[16, -50], [32, -56], [44, -52], [46, -36], [40, -26], [20, -26], [14, -36]], (14, -28), (48, -42))
    r.draw("front")
    shaded([[-20, -56], [20, -56], [24, -44], [18, -36], [-18, -36], [-24, -44]], (-10, -34), (26, -50))
    r.draw()
    part(r, "neck", J["neck"])
    r.draw("front").draw()
    hd = facets(54, -44, 18, 18, 10, 9)
    fh = facets(0, -46, 19, 19, 10, 18)
    head(r, lambda r_: (shaded(hd, (44, -24), (76, -44)),
                        r_.poly([[56, -30], [68, -32], [70, -24], [60, -22]], "$body")),
         lambda r_: (r_.poly([[-8, -32], [8, -32], [6, -24], [-6, -24]], "$body"),
                     shaded(fh, (-10, -26), (24, -42))),
         lambda r_: r_.line([[68, -35], [62, -32.5], [55, -33]], "$line", 3.2),
         lambda r_: r_.line([[-7, -36], [0, -34.6], [7, -36]], "$line", 3.2))
    eyes(r, (58, -49), (-9, 9), -50, lambda r_, x, y, f: D._eye_plain(r_, x, y, 64),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 64))

    def chain(r_, pts, fill):
        n = len(pts)
        for i in range(n - 1):
            r_.poly(seg(pts[i], pts[i + 1], 5.4 - i * 0.3, 5.1 - i * 0.3, ext=2.5), fill)
    sidep = ANT_SIDE[:-1]
    antennae(r, lambda r_: chain(r_, sidep, "$body"),
             lambda r_: chain(r_, [(x - 6, y - 2) for x, y in sidep], "$body.shade"),
             lambda r_: chain(r_, [(-x, y) for x, y in ANT_FRONT], "$body"),
             lambda r_: chain(r_, ANT_FRONT, "$body"))

    def foot(x):
        return [[x - 6, 0], [x - 5, -6], [x + 5, -6], [x + 8, -2], [x + 8, 0]]

    def bfoot(x):
        return [[x - 8, 0], [x - 6, -6], [x + 4, -6], [x + 6, -2], [x + 6, 0]]

    def ffoot(x):
        return [[x - 6, 0], [x - 5, -6], [x + 5, -6], [x + 6, 0]]

    sh, el, wr, md, mk, hp, kn, an = (J[k] for k in ("shoulder", "elbow", "wrist", "mid", "mid_knee", "hip",
                                                     "knee", "ankle"))
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$body.shade" if far else "$body"
        sg = 1 if far else -1

        def m(p):
            return (p[0] + dx, p[1])
        part(r, f"arm_upper_{s}", m(sh)).poly(seg(m(sh), m(el), 8.4, 7.4, ext=3), fill)
        r.draw("front").poly(seg((sg * 10, -30), (sg * 16, -18), 8.4, 7.4, ext=3), fill).draw()
        part(r, f"arm_lower_{s}", m(el)).poly(seg(m(el), m(wr), 7.4, 6.4, ext=3), fill)
        r.draw("front").poly(seg((sg * 16, -18), (sg * 16, -5), 7.4, 6.4, ext=3), fill).draw()
        part(r, f"hand_{s}", m(wr)).poly(foot(wr[0] + dx + 1), fill)
        r.draw("front").poly(ffoot(sg * 16), fill).draw()
        part(r, f"leg_mid_{s}", m(md)).poly(seg(m(md), m(mk), 8.4, 7.4, ext=3), fill)
        r.poly(seg(m(mk), (mk[0] + dx - 6, -5), 7.4, 6.4, ext=3), fill).poly(bfoot(mk[0] + dx - 6), fill)
        r.draw("front").poly(seg((sg * 14, -32), (sg * 40, -24), 8.4, 7.4, ext=3), "$body.shade")
        r.poly(seg((sg * 40, -24), (sg * 46, -5), 7.4, 6.4, ext=3), "$body.shade").poly(ffoot(sg * 47),
                                                                                        "$body.shade")
        r.draw()
        part(r, f"leg_upper_{s}", m(hp)).poly(seg(m(hp), m(kn), 17, 9, ext=4), fill)
        r.draw("front").poly(seg((sg * 18, -40), (sg * 50, -74), 15, 9, ext=4), fill).draw()
        part(r, f"leg_lower_{s}", m(kn)).poly(seg(m(kn), m(an), 7.4, 6, ext=3), fill)
        r.draw("front").poly(seg((sg * 50, -74), (sg * 78, -5), 7.4, 6, ext=3), "$body.shade").draw()
        part(r, f"foot_{s}", m(an)).poly(bfoot(an[0] + dx - 3), fill)
        r.draw("front").poly(ffoot(sg * 80), "$body.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real cricket contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    abd = [[22, -46], [0, -50], [-30, -49], [-54, -44], [-66, -38], [-64, -31], [-50, -25], [-26, -21],
           [0, -20], [18, -24], [26, -34]]
    part(r, "hips", J["hips"]).poly(abd, "$body", smooth=True)
    r.poly([[-50, -27], [-26, -23], [0, -22], [16, -26], [12, -28], [-24, -27], [-48, -30]], "$belly",
           smooth=True, **NONE)
    r.draw("front").ellipse(0, -40, 22, 15, "$body.shade").draw()
    wing = [[24, -50], [0, -53], [-36, -52], [-64, -46], [-72, -41], [-62, -37], [-30, -38], [0, -39],
            [22, -41]]
    part(r, "wing", J["wing"]).poly(wing, "$wing", smooth=True)
    r.poly([[18, -42], [-20, -40.5], [-60, -39.5], [-62, -38], [-30, -38], [0, -39], [20, -41]], "$wing.shade",
           smooth=True, **NONE)
    r.poly([[10, -49.5], [-24, -49.5], [-46, -47], [-24, -48], [8, -48]], "$wing.light", smooth=True, **NONE)
    r.draw("front").draw()
    part(r, "tail_1", J["tail_1"]).poly(seg((-60, -38), (-86, -48), 3.4, 1.8, ext=2), "$body", smooth=True)
    r.poly(seg((-62, -35), (-88, -38), 3.2, 1.8, ext=2), "$body", smooth=True)
    r.draw("front").draw()
    pron = [[16, -46], [22, -52], [36, -54], [44, -50], [46, -40], [42, -30], [24, -29], [16, -36]]
    part(r, "chest", J["chest"]).poly(pron, "$body", smooth=True)
    r.poly([[18, -33], [26, -31], [42, -32], [44, -36], [42, -30], [24, -29], [17, -33]], "$body.shade",
           smooth=True, **NONE)
    r.ellipse(30, -50, 7, 1.8, "$body.light", rotate=-6, **NONE)
    r.draw("front").poly(sym([[0, -56], [16, -54], [20, -46], [17, -38], [0, -37]]), "$body", smooth=True).draw()
    part(r, "neck", J["neck"])
    r.draw("front").draw()
    hd = [[42, -48], [46, -56], [54, -58], [62, -54], [66, -44], [64, -34], [56, -28], [46, -30], [42, -38]]
    fh = sym([[0, -60], [10, -58], [15, -50], [14, -38], [9, -30], [0, -28]])

    def side(r_):
        r_.poly(hd, "$body", smooth=True)
        r_.poly([[56, -30], [64, -31], [66, -24], [60, -22], [55, -26]], "$body", smooth=True)
        r_.ellipse(50, -54, 5, 1.6, "$body.light", rotate=-25, **NONE)

    def front(r_):
        r_.poly(fh, "$body", smooth=True)
        r_.poly([[-6, -31], [6, -31], [5, -23], [-5, -23]], "$body", smooth=True)
        r_.ellipse(-5, -56, 4, 1.4, "$body.light", rotate=-12, **NONE)

    head(r, side, front, lambda r_: r_.line([[64, -33], [59, -31.5], [54, -32.5]], "$line", 2.1),
         lambda r_: r_.line([[-5, -34], [0, -33.2], [5, -34]], "$line", 2.1))
    eyes(r, (57, -47), (-8, 8), -48,
         lambda r_, x, y, f: r_.ellipse(x, y, 3.2, 4.4, "$eye", **NONE).circle(x + 0.9, y - 1.6, 1.4, "#ffffff",
                                                                                **NONE),
         lambda r_, x, y: D._blink(2.1)(r_, x, y, 40))
    sidep = [(58, -52)] + ANT_SIDE[1:]
    antennae(r, lambda r_: r_.poly(strip(antenna_line(sidep), 3.4, 2.0), "$body", smooth=True),
             lambda r_: r_.poly(strip(antenna_line(sidep, -5, -2), 3.4, 2.0), "$body.shade", smooth=True),
             lambda r_: r_.poly(strip(antenna_line(ANT_FRONT, mirror=True), 3.4, 2.0), "$body", smooth=True),
             lambda r_: r_.poly(strip(antenna_line(ANT_FRONT), 3.4, 2.0), "$body", smooth=True))

    def tarsus(x, dirn):
        return [[x - dirn * 1.5, -5], [x + dirn * 6, -2.4], [x + dirn * 8, 0], [x - dirn * 3, 0]]

    def thigh(a, b, w):
        """The hind femur: a drumstick, widest a third of the way from the hip."""
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy)
        ux, uy = dx / n, dy / n
        nx, ny = -uy, ux
        prof = [(-0.08, 0.35), (0.0, 0.8), (0.3, 1.0), (0.7, 0.55), (1.0, 0.32), (1.06, 0.0)]
        top = [[a[0] + ux * t * n + nx * w * k / 2, a[1] + uy * t * n + ny * w * k / 2] for t, k in prof]
        bot = [[a[0] + ux * t * n - nx * w * k / 2, a[1] + uy * t * n - ny * w * k / 2] for t, k in prof[:-1]]
        return [[round(x, 2), round(y, 2)] for x, y in top + bot[::-1]]

    sh, el, wr, md, mk, hp, kn, an = (J[k] for k in ("shoulder", "elbow", "wrist", "mid", "mid_knee", "hip",
                                                     "knee", "ankle"))
    for s, dx, far in (("l", -6, True), ("r", 0, False)):
        fill = "$body.shade" if far else "$body"
        sg = 1 if far else -1

        def m(p):
            return (p[0] + dx, p[1])
        part(r, f"arm_upper_{s}", m(sh)).poly(seg(m(sh), m(el), 5, 4, ext=2), fill, smooth=True)
        r.draw("front").poly(seg((sg * 10, -30), (sg * 16, -18), 5, 4, ext=2), fill, smooth=True).draw()
        part(r, f"arm_lower_{s}", m(el)).poly(seg(m(el), m(wr), 4, 3, ext=2), fill, smooth=True)
        r.draw("front").poly(seg((sg * 16, -18), (sg * 16, -5), 4, 3, ext=2), fill, smooth=True).draw()
        part(r, f"hand_{s}", m(wr)).poly(tarsus(wr[0] + dx, 1), fill, smooth=True)
        r.draw("front").poly(tarsus(sg * 16, sg), fill, smooth=True).draw()
        part(r, f"leg_mid_{s}", m(md)).poly(seg(m(md), m(mk), 5, 4, ext=2), fill, smooth=True)
        r.poly(seg(m(mk), (mk[0] + dx - 6, -5), 4, 3, ext=2), fill, smooth=True)
        r.poly(tarsus(mk[0] + dx - 6, -1), fill, smooth=True)
        r.draw("front").poly(seg((sg * 14, -32), (sg * 40, -24), 5, 4, ext=2), "$body.shade", smooth=True)
        r.poly(seg((sg * 40, -24), (sg * 46, -5), 4, 3, ext=2), "$body.shade", smooth=True)
        r.poly(tarsus(sg * 46, sg), "$body.shade", smooth=True)
        r.draw()
        part(r, f"leg_upper_{s}", m(hp)).poly(thigh(m(hp), m(kn), 13), fill, smooth=True)
        if not far:
            r.poly(seg((-14, -46), (-34, -62), 2.2, 1.4, ext=0), "$body.light", smooth=True, **NONE)
        r.draw("front").poly(thigh((sg * 18, -40), (sg * 50, -74), 12), fill, smooth=True).draw()
        part(r, f"leg_lower_{s}", m(kn)).poly(seg(m(kn), m(an), 4, 2.8, ext=2), fill, smooth=True)
        r.draw("front").poly(seg((sg * 50, -74), (sg * 78, -5), 4, 2.8, ext=2), "$body.shade", smooth=True).draw()
        part(r, f"foot_{s}", m(an)).poly(tarsus(an[0] + dx, -1), fill, smooth=True)
        r.draw("front").poly(tarsus(sg * 78, sg), "$body.shade", smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"body": "#c47a38", "wing": "#8e5426", "belly": "#fff3dc", "eye": "#2b2118", "line": "#5a3210"},
    "simple": {"body": "#c98a4b", "wing": "#94592a", "belly": "#fff3dc", "eye": "#2b2118", "line": "#7a4a1c"},
    "professional": {"body": "#975f3c", "wing": "#6e4226", "belly": "#cf9f6e", "eye": "#262b33",
                     "line": "#3e2616"},
}
VARIANTS = {
    "rounded": {"black": {"body": "#5d626c", "wing": "#4a4f5a", "belly": "#9aa3ad", "line": "#1e2026"}},
    "simple": {"black": {"body": "#5d626c", "wing": "#4a4f5a", "belly": "#9aa3ad", "line": "#2a2d33"}},
    "professional": {"black": {"body": "#4a4542", "wing": "#3a3634", "belly": "#7a706a", "line": "#1a1817"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 2.0, "w": 3.2, "d": 3.3}, "simple": {"h": 2.0, "w": 3.2, "d": 3.3},
        "professional": {"h": 2.0, "w": 3.2, "d": 3.3}}


def _build_body(style: str) -> Rig:
    """One style of the cricket: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Cricket", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.state("rest", {"wing": {"rotate": 0}})
    r.state("chirp", {"wing": {"rotate": 14}})
    r.state("rest@front", {"wing": {"rotate": 0}})
    r.state("chirp@front", {"wing": {"rotate": 0}})
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} brown cricket on six legs: round head, very long antennae "
                             "arching back, saddle shield, long body under flat folded wings, thick jumping hind "
                             "thighs with the knees up, two tail spikes; side view facing right; front view; "
                             "walks, blinks, talks, twitches its antennae, lifts its wings to chirp (state chirp); "
                             "colour variant black.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "cricket"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"cricket-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
