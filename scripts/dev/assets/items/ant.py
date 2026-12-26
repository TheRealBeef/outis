#!/usr/bin/env python3
"""The ant in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/lizard.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/ant.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/ant.py --style simple --save  # check, and save when the self-check is clear

Red-brown ant on its six legs (quadruped template, body plan crawling like the spider / crab: the same bones,
the middle pair steps on its own). Insect body on the quadruped bones: hips = the waist node (petiole, root), chest = the thorax,
head on an empty neck, tail_1 = the big oval abdomen (gaster: tail clips wag it), ear_r / ear_l = the elbowed
antennae (ear clips twitch them), eye_r = the compound eye. Front legs = arm_upper / arm_lower / hand, hind legs
= leg_upper / leg_lower / foot (the gaits move them); the middle pair are extra parts leg_mid_r / leg_mid_l (no
std: no clip moves them, they stand under the thorax). Front view: the head over the thorax, antennae up in a V,
the six legs splayed out to the sides, the abdomen peeking out behind. State carry: a leaf held up in the jaws
(a head drawing). Colour variants recolour the whole body (red = as drawn, black). Rig coords face right, y down,
ground at y 0; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="ant", name="ant", emoji="1F41C", group="animals_nature", subgroup="animal-bug",
            tags=["ant", "insect", "bug", "animal", "colony"], kind="creature", template="quadruped",
            plan="crawling", drawn="side", main="body", tier=1)

SKELETON = {
    "tail_1": ("hips", -4), "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6),
    "eye_r": ("head", 9), "ear_l": ("head", -2), "ear_r": ("head", 8),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_mid_l": ("chest", -21),
    "leg_upper_l": ("hips", -22), "leg_lower_l": ("leg_upper_l", -21), "foot_l": ("leg_lower_l", -20),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_mid_r": ("chest", 18),
    "leg_upper_r": ("hips", 16), "leg_lower_r": ("leg_upper_r", 17), "foot_r": ("leg_lower_r", 18),
}
EXTRA = ("leg_mid_l", "leg_mid_r")
FRONT_Z = {"tail_1": -30, "hips": -28, "chest": 2,
           "leg_upper_l": -14, "leg_lower_l": -13, "foot_l": -12, "leg_upper_r": -14, "leg_lower_r": -13,
           "foot_r": -12, "leg_mid_l": -8, "leg_mid_r": -8,
           "arm_upper_l": 10, "arm_lower_l": 11, "hand_l": 12, "arm_upper_r": 10, "arm_lower_r": 11, "hand_r": 12,
           "ear_l": 3, "ear_r": 3}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l", "leg_mid_r", "leg_mid_l"]
NONE = {"stroke": "none"}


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


def facets(cx, cy, rx, ry, n=8, rot=0.0):
    """A round thing as n flat facets (simple)."""
    return [[round(cx + rx * math.cos(math.radians(rot + 360 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(rot + 360 * i / n)), 2)] for i in range(n)]


def leaf(cx, cy, length, w, ang):
    """A pointed leaf (the carried piece) centred at cx, cy, tilted ang degrees."""
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    pts = []
    for i in range(13):
        t = i / 12
        pts.append((length * (t - 0.5), -w / 2 * math.sin(math.pi * t) ** 0.8))
    for i in range(11, 0, -1):
        t = i / 12
        pts.append((length * (t - 0.5), w / 2 * math.sin(math.pi * t) ** 0.8))
    return [[round(cx + x * c - y * s, 2), round(cy + x * s + y * c, 2)] for x, y in pts]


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


def head(r, at, side, front, mouth, mouth_front, carry_side, carry_front):
    """head: the side / front drawing with the mouth line (moved into the mouth part by _faces), plus "carry" /
    "carry@front" = the same head holding a leaf up in its jaws (state carry; a head drawing, not a part)."""
    part(r, "head", at)
    side(r)
    mouth(r)
    r.draw("front")
    front(r)
    mouth_front(r)
    r.draw("carry")
    carry_side(r)
    side(r)
    r.draw("carry@front")
    carry_front(r)
    front(r)
    r.draw()


def antennae(r, near_at, far_at, near_side, far_side, near_front, far_front):
    """ear_r: the near antenna, ear_l: the far one (shade tone, behind the head); both pivot at their base."""
    part(r, "ear_l", far_at)
    far_side(r)
    r.draw("front")
    far_front(r)
    r.draw()
    part(r, "ear_r", near_at)
    near_side(r)
    r.draw("front")
    near_front(r)
    r.draw()


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-14, -40)).ellipse(-16, -40, 10, 10, "$body")
    r.draw("front").draw()
    part(r, "tail_1", (-22, -40)).ellipse(-56, -46, 37, 27, "$body", rotate=-14)
    r.draw("front").ellipse(0, -50, 34, 25, "$body.shade").draw()
    part(r, "chest", (2, -40)).ellipse(14, -45, 23, 13, "$body", rotate=-14)
    r.draw("front").ellipse(0, -36, 18, 12, "$body").draw()
    part(r, "neck", (34, -52))
    r.draw("front").draw()
    head(r, (36, -54),
         lambda r_: r_.circle(56, -60, 22, "$body").ellipse(75, -46, 10, 7, "$body", rotate=30),
         lambda r_: r_.circle(0, -62, 23, "$body").ellipse(-8, -41, 7, 6, "$body", rotate=-20)
         .ellipse(8, -41, 7, 6, "$body", rotate=20),
         lambda r_: r_.line([[70, -50], [63, -47.5], [56, -48.5]], "$line", 3.4),
         lambda r_: r_.line([[-7, -48], [0, -46.5], [7, -48]], "$line", 3.4),
         lambda r_: r_.poly(leaf(88, -70, 52, 26, -60), "$leaf"),
         lambda r_: r_.poly(leaf(0, -100, 42, 24, -90), "$leaf"))
    eyes(r, (62, -64), (-14, 14), -64,
         lambda r_, x, y, f: r_.ellipse(x, y, 5.6, 7, "$eye", **NONE).circle(x + 1.8, y - 2.4, 2.4, "#ffffff",
                                                                               **NONE),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 5.2))
    antennae(r, (58, -78), (48, -78),
             lambda r_: r_.capsule((58, -78), (64, -98), 3.6, 3.2, "$body").capsule((64, -98), (84, -94), 3.2,
                                                                                    3.0, "$body")
             .circle(86, -93, 4.4, "$body"),
             lambda r_: r_.capsule((48, -78), (50, -99), 3.6, 3.2, "$body.shade")
             .capsule((50, -99), (70, -99), 3.2, 3.0, "$body.shade").circle(72, -99, 4.4, "$body.shade"),
             lambda r_: r_.capsule((-9, -80), (-18, -100), 3.6, 3.2, "$body").capsule((-18, -100), (-34, -92), 3.2,
                                                                                      3.0, "$body")
             .circle(-36, -91, 4.4, "$body"),
             lambda r_: r_.capsule((9, -80), (18, -100), 3.6, 3.2, "$body").capsule((18, -100), (34, -92), 3.2,
                                                                                    3.0, "$body")
             .circle(36, -91, 4.4, "$body"))
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$body.shade" if far else "$body"
        sg = 1 if far else -1
        fx, mx, hx = 22 + dx, 8 + dx, -4 + dx
        ff = "$body.shade" if far else "$body"
        part(r, f"arm_upper_{s}", (fx, -38)).capsule((fx, -38), (fx + 8, -26), 4.6, 4.2, fill)
        r.draw("front").capsule((sg * 14, -40), (sg * 34, -46), 4.6, 4.2, ff).draw()
        part(r, f"arm_lower_{s}", (fx + 8, -26)).capsule((fx + 8, -26), (fx + 12, -8), 4.2, 4, fill)
        r.draw("front").capsule((sg * 34, -46), (sg * 40, -8), 4.2, 4, ff).draw()
        part(r, f"hand_{s}", (fx + 12, -8)).ellipse(fx + 13, -5, 7.5, 4.6, fill)
        r.draw("front").ellipse(sg * 41, -5, 7, 4.6, ff).draw()
        part(r, f"leg_mid_{s}", (mx, -36)).capsule((mx, -36), (mx + 4, -26), 4.6, 4.2, fill)
        r.capsule((mx + 4, -26), (mx - 2, -8), 4.2, 4, fill).ellipse(mx - 1, -5, 7.5, 4.6, fill)
        r.draw("front").capsule((sg * 14, -36), (sg * 50, -40), 4.6, 4.2, "$body.shade")
        r.capsule((sg * 50, -40), (sg * 58, -8), 4.2, 4, "$body.shade").ellipse(sg * 59, -5, 7, 4.6, "$body.shade")
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -38)).capsule((hx, -38), (hx - 10, -26), 4.6, 4.2, fill)
        r.draw("front").capsule((sg * 12, -34), (sg * 66, -32), 4.6, 4.2, "$body.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 10, -26)).capsule((hx - 10, -26), (hx - 14, -8), 4.2, 4, fill)
        r.draw("front").capsule((sg * 66, -32), (sg * 76, -8), 4.2, 4, "$body.shade").draw()
        part(r, f"foot_{s}", (hx - 14, -8)).ellipse(hx - 16, -5, 7.5, 4.6, fill)
        r.draw("front").ellipse(sg * 78, -5, 7, 4.6, "$body.shade").draw()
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

    part(r, "hips", (-14, -40))
    shaded(facets(-16, -41, 10, 10, 6, 30), (-30, -34), (-2, -48))
    r.draw("front").draw()
    gaster = [[-22, -50], [-34, -66], [-56, -74], [-78, -70], [-92, -56], [-94, -40], [-84, -26], [-62, -18],
              [-38, -22], [-24, -34]]
    part(r, "tail_1", (-22, -40))
    shaded(gaster, (-96, -30), (-20, -26))
    r.draw("front")
    r.poly(facets(0, -50, 34, 25, 10, 18), "$body.shade")
    r.draw()
    thorax = [[-8, -46], [4, -54], [22, -60], [34, -56], [36, -44], [24, -34], [4, -32], [-8, -36]]
    part(r, "chest", (2, -40))
    shaded(thorax, (-10, -32), (40, -44))
    r.draw("front")
    shaded([[-16, -44], [16, -44], [20, -34], [12, -26], [-12, -26], [-20, -34]], (-10, -22), (26, -40))
    r.draw()
    part(r, "neck", (34, -52))
    r.draw("front").draw()
    hd = facets(56, -60, 22, 21, 10, 9)
    fh = facets(0, -62, 23, 22, 10, 18)
    jaw_s = [[66, -48], [80, -50], [84, -42], [74, -38], [64, -42]]
    jaw_f = [[-14, -46], [-3, -44], [-4, -36], [-12, -36]]
    head(r, (36, -54),
         lambda r_: (shaded(hd, (48, -36), (82, -58)), r_.poly(jaw_s, "$body")),
         lambda r_: (r_.poly(jaw_f, "$body").poly([[-x, y] for x, y in jaw_f], "$body"),
                     shaded(fh, (-10, -36), (28, -58))),
         lambda r_: r_.line([[72, -49], [64, -47], [56, -48]], "$line", 3.2),
         lambda r_: r_.line([[-7, -48], [0, -46.6], [7, -48]], "$line", 3.2),
         lambda r_: r_.poly([[78, -50], [82, -66], [92, -80], [106, -88], [108, -74], [100, -60], [86, -48]],
                            "$leaf"),
         lambda r_: r_.poly([[-10, -100], [0, -120], [10, -100], [11, -88], [0, -78], [-11, -88]], "$leaf"))
    eyes(r, (62, -64), (-14, 14), -64, lambda r_, x, y, f: D._eye_plain(r_, x, y, 64),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 64))
    antennae(r, (58, -78), (48, -78),
             lambda r_: r_.poly(seg((58, -78), (64, -98), 7, 6, ext=3), "$body")
             .poly(seg((64, -98), (82, -94), 6, 5, ext=3), "$body").poly(facets(85, -93, 5, 4.6, 6, 0), "$body"),
             lambda r_: r_.poly(seg((48, -78), (50, -99), 7, 6, ext=3), "$body.shade")
             .poly(seg((50, -99), (68, -99), 6, 5, ext=3), "$body.shade")
             .poly(facets(71, -99, 5, 4.6, 6, 0), "$body.shade"),
             lambda r_: r_.poly(seg((-9, -80), (-18, -100), 7, 6, ext=3), "$body")
             .poly(seg((-18, -100), (-33, -92), 6, 5, ext=3), "$body").poly(facets(-36, -91, 5, 4.6, 6, 0), "$body"),
             lambda r_: r_.poly(seg((9, -80), (18, -100), 7, 6, ext=3), "$body")
             .poly(seg((18, -100), (33, -92), 6, 5, ext=3), "$body").poly(facets(36, -91, 5, 4.6, 6, 0), "$body"))

    def foot(x, fill):
        return [[x - 7, 0], [x - 6, -7], [x + 6, -7], [x + 9, -2], [x + 9, 0]]

    def ffoot(x):
        return [[x - 7, 0], [x - 6, -7], [x + 6, -7], [x + 7, 0]]

    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$body.shade" if far else "$body"
        sg = 1 if far else -1
        fx, mx, hx = 22 + dx, 8 + dx, -4 + dx
        part(r, f"arm_upper_{s}", (fx, -38)).poly(seg((fx, -38), (fx + 8, -26), 9, 8, ext=3), fill)
        r.draw("front").poly(seg((sg * 14, -38), (sg * 34, -46), 9, 8, ext=3), fill).draw()
        part(r, f"arm_lower_{s}", (fx + 8, -26)).poly(seg((fx + 8, -26), (fx + 12, -6), 8, 7, ext=3), fill)
        r.draw("front").poly(seg((sg * 34, -46), (sg * 40, -6), 8, 7, ext=3), fill).draw()
        part(r, f"hand_{s}", (fx + 12, -6)).poly(foot(fx + 13, fill), fill)
        r.draw("front").poly(ffoot(sg * 41), fill).draw()
        part(r, f"leg_mid_{s}", (mx, -36)).poly(seg((mx, -36), (mx + 4, -26), 9, 8, ext=3), fill)
        r.poly(seg((mx + 4, -26), (mx - 2, -6), 8, 7, ext=3), fill).poly(foot(mx - 1, fill), fill)
        r.draw("front").poly(seg((sg * 14, -34), (sg * 50, -40), 9, 8, ext=3), "$body.shade")
        r.poly(seg((sg * 50, -40), (sg * 58, -6), 8, 7, ext=3), "$body.shade").poly(ffoot(sg * 59), "$body.shade")
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -38)).poly(seg((hx, -38), (hx - 10, -26), 9, 8, ext=3), fill)
        r.draw("front").poly(seg((sg * 12, -32), (sg * 66, -32), 9, 8, ext=3), "$body.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 10, -26)).poly(seg((hx - 10, -26), (hx - 14, -6), 8, 7, ext=3), fill)
        r.draw("front").poly(seg((sg * 66, -32), (sg * 76, -6), 8, 7, ext=3), "$body.shade").draw()
        part(r, f"foot_{s}", (hx - 14, -6)).poly(foot(hx - 15, fill), fill)
        r.draw("front").poly(ffoot(sg * 78), "$body.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real ant contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    part(r, "hips", (-18, -40)).poly([[-28, -40], [-24, -50], [-18, -52], [-13, -46], [-8, -40], [-14, -36],
                                      [-24, -36]], "$body", smooth=True)
    r.draw("front").draw()
    part(r, "tail_1", (-26, -40)).ellipse(-60, -44, 34, 23, "$body", rotate=-10)
    r.poly(crescent(-60, -44, 31, 20, 20, 160, 7, rotate=-10), "$body.shade", smooth=True, **NONE)
    r.ellipse(-66, -59, 13, 3.4, "$body.light", rotate=-16, **NONE)
    r.draw("front").ellipse(0, -48, 30, 21, "$body.shade").draw()
    thorax = [[-12, -40], [-8, -48], [2, -50], [10, -55], [24, -58], [36, -54], [40, -46], [32, -38], [14, -35],
              [-2, -35]]
    part(r, "chest", (4, -42)).poly(thorax, "$body", smooth=True)
    r.poly([[-6, -37], [14, -37], [32, -40], [38, -44], [36, -40], [30, -37], [14, -35], [-2, -35]],
           "$body.shade", smooth=True, **NONE)
    r.ellipse(22, -54, 8, 2, "$body.light", rotate=-12, **NONE)
    r.draw("front").poly(sym([[0, -46], [12, -44], [15, -36], [9, -28], [0, -27]]), "$body", smooth=True).draw()
    part(r, "neck", (40, -50))
    r.draw("front").draw()
    hd = [[42, -54], [46, -66], [56, -74], [68, -72], [76, -62], [76, -50], [66, -44], [52, -44]]
    jaw = [[68, -48], [78, -50], [86, -44], [82, -40], [72, -41]]
    fh = sym([[0, -80], [11, -78], [17, -68], [16, -54], [10, -46], [0, -44]])
    jf = [[-10, -48], [-3, -45], [-2, -38], [-8, -40]]

    def side(r_):
        r_.poly(hd, "$body", smooth=True)
        r_.poly(jaw, "$body", smooth=True)
        r_.ellipse(56, -69, 7, 2.2, "$body.light", rotate=-20, **NONE)

    def front(r_):
        r_.poly(fh, "$body", smooth=True)
        r_.poly(jf, "$body", smooth=True).poly([[-x, y] for x, y in jf], "$body", smooth=True)
        r_.ellipse(-6, -74, 5, 1.8, "$body.light", rotate=-12, **NONE)

    head(r, (42, -54), side, front, lambda r_: r_.line([[78, -47.5], [70, -46.5], [62, -47.5]], "$line", 2.1),
         lambda r_: r_.line([[-5, -49], [0, -48.2], [5, -49]], "$line", 2.1),
         lambda r_: (r_.poly(leaf(96, -66, 44, 22, -55), "$leaf", smooth=True),
                     r_.poly([[86, -46], [95, -65], [96, -65], [88, -45]], "$leaf.shade", **NONE)),
         lambda r_: r_.poly(leaf(0, -96, 38, 20, -90), "$leaf", smooth=True))
    eyes(r, (64, -60), (-12, 12), -64,
         lambda r_, x, y, f: r_.ellipse(x, y, 3.6, 4.8, "$eye", **NONE).circle(x + 1, y - 1.8, 1.6, "#ffffff",
                                                                                **NONE),
         lambda r_, x, y: D._blink(2.1)(r_, x, y, 40))
    antennae(r, (60, -72), (52, -72),
             lambda r_: r_.poly(seg((60, -72), (64, -94), 3.6, 3, ext=2), "$body", smooth=True)
             .poly(seg((64, -94), (88, -86), 3, 3.6, ext=2), "$body", smooth=True),
             lambda r_: r_.poly(seg((52, -72), (52, -95), 3.6, 3, ext=2), "$body.shade", smooth=True)
             .poly(seg((52, -95), (74, -92), 3, 3.6, ext=2), "$body.shade", smooth=True),
             lambda r_: r_.poly(seg((-6, -78), (-16, -98), 3.6, 3, ext=2), "$body", smooth=True)
             .poly(seg((-16, -98), (-34, -90), 3, 3.6, ext=2), "$body", smooth=True),
             lambda r_: r_.poly(seg((6, -78), (16, -98), 3.6, 3, ext=2), "$body", smooth=True)
             .poly(seg((16, -98), (34, -90), 3, 3.6, ext=2), "$body", smooth=True))

    def tarsus(x, dirn, fill):
        return [[x - dirn * 1.5, -6], [x + dirn * 6, -2.5], [x + dirn * 8, 0], [x - dirn * 3, 0]]

    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$body.shade" if far else "$body"
        sg = 1 if far else -1
        fx, mx, hx = 26 + dx, 12 + dx, -4 + dx
        part(r, f"arm_upper_{s}", (fx, -38)).poly(seg((fx, -38), (fx + 10, -28), 5.4, 4.4, ext=2), fill,
                                                  smooth=True)
        r.draw("front").poly(seg((sg * 12, -36), (sg * 32, -48), 5.4, 4.4, ext=2), fill, smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx + 10, -28)).poly(seg((fx + 10, -28), (fx + 10, -6), 4.4, 3.2, ext=2), fill,
                                                       smooth=True)
        r.draw("front").poly(seg((sg * 32, -48), (sg * 40, -6), 4.4, 3.2, ext=2), fill, smooth=True).draw()
        part(r, f"hand_{s}", (fx + 10, -6)).poly(tarsus(fx + 10, 1, fill), fill, smooth=True)
        r.draw("front").poly(tarsus(sg * 40, sg, fill), fill, smooth=True).draw()
        part(r, f"leg_mid_{s}", (mx, -36)).poly(seg((mx, -36), (mx + 2, -48), 5.4, 4.4, ext=2), fill,
                                                smooth=True)
        r.poly(seg((mx + 2, -48), (mx - 8, -6), 4.4, 3.2, ext=2), fill, smooth=True)
        r.poly(tarsus(mx - 8, -1, fill), fill, smooth=True)
        r.draw("front").poly(seg((sg * 12, -33), (sg * 52, -42), 5.4, 4.4, ext=2), "$body.shade", smooth=True)
        r.poly(seg((sg * 52, -42), (sg * 60, -6), 4.4, 3.2, ext=2), "$body.shade", smooth=True)
        r.poly(tarsus(sg * 60, sg, "$body.shade"), "$body.shade", smooth=True)
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -38)).poly(seg((hx, -38), (hx - 12, -28), 5.4, 4.4, ext=2), fill,
                                                  smooth=True)
        r.draw("front").poly(seg((sg * 10, -32), (sg * 68, -36), 5.4, 4.4, ext=2), "$body.shade",
                             smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 12, -28)).poly(seg((hx - 12, -28), (hx - 12, -6), 4.4, 3.2, ext=2), fill,
                                                       smooth=True)
        r.draw("front").poly(seg((sg * 68, -36), (sg * 78, -6), 4.4, 3.2, ext=2), "$body.shade",
                             smooth=True).draw()
        part(r, f"foot_{s}", (hx - 12, -6)).poly(tarsus(hx - 12, -1, fill), fill, smooth=True)
        r.draw("front").poly(tarsus(sg * 78, sg, "$body.shade"), "$body.shade", smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"body": "#e04a34", "leaf": "#5cc46a", "eye": "#2b2118", "line": "#5a1810"},
    "simple": {"body": "#d9483a", "leaf": "#5cc46a", "eye": "#2b2118", "line": "#8a2a1e"},
    "professional": {"body": "#a8452e", "leaf": "#4e9a58", "eye": "#262b33", "line": "#431b12"},
}
VARIANTS = {
    "rounded": {"black": {"body": "#4a4f5a", "line": "#1e2026"}},
    "simple": {"black": {"body": "#4a4f5a", "line": "#2a2d33"}},
    "professional": {"black": {"body": "#34302e", "line": "#1a1817"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 0.5, "w": 0.95, "d": 0.8}, "simple": {"h": 0.5, "w": 1.0, "d": 0.8},
        "professional": {"h": 0.5, "w": 0.95, "d": 0.8}}


def _build_body(style: str) -> Rig:
    """One style of the ant: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Ant", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.state("empty", {"head": {"swap": "plain"}})
    r.state("carry", {"head": {"swap": "carry"}})
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} red-brown ant on six legs: round head with jaws, elbowed "
                             "antennae, slim thorax, waist node and a big oval abdomen, side view facing right; "
                             "front view; walks, blinks, talks, twitches its antennae, carries a leaf (state carry).")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "ant"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"ant-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
