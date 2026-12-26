#!/usr/bin/env python3
"""The beetle in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/ant.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/beetle.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/beetle.py --style simple --save  # check, and save when the self-check is clear

Green beetle on six legs (quadruped template, body plan crawling like the ant / spider: the middle pair steps on
its own). Insect body on the quadruped bones: hips = the drawing-less root under the shell, elytra = the big domed
wing cases (own part, hinged at the shield), wings = the flight wings (drawn only in state open), chest = the
shield (pronotum), head on an empty neck, tail_1 = the abdomen under the shell, ear_r / ear_l = the clubbed
antennae, eye_r = the eye. Front legs = arm_upper / arm_lower / hand, hind legs = leg_upper / leg_lower / foot;
the middle pair are extra parts leg_mid_r / leg_mid_l (no std). Front view: the head under the shield, the dome
rising behind, antennae up in a V, the legs splayed to the sides. States closed (as drawn) / open (cases lifted,
wings out). Colour variants recolour the whole body (green = as drawn, black, brown). Rig coords face right,
y down, ground at y 0; _r = near side (z > 0), _l = far side.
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

META = dict(id="beetle", name="beetle", emoji="1FAB2", group="animals_nature", subgroup="animal-bug",
            tags=["beetle", "insect", "bug", "animal", "crawler"], kind="creature", template="quadruped",
            plan="crawling", drawn="side", main="shell", tier=3)

SKELETON = {
    "hips": (None, 0), "tail_1": ("hips", -4), "wings": ("hips", -3), "elytra": ("hips", 1),
    "chest": ("hips", 3), "neck": ("chest", 4), "head": ("neck", 6),
    "eye_r": ("head", 9), "ear_l": ("head", -2), "ear_r": ("head", 8),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_mid_l": ("chest", -21),
    "leg_upper_l": ("hips", -22), "leg_lower_l": ("leg_upper_l", -21), "foot_l": ("leg_lower_l", -20),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_mid_r": ("chest", 18),
    "leg_upper_r": ("hips", 16), "leg_lower_r": ("leg_upper_r", 17), "foot_r": ("leg_lower_r", 18),
}
EXTRA = ("leg_mid_l", "leg_mid_r", "elytra", "wings")
FRONT_Z = {"tail_1": -34, "wings": -33, "elytra": -30, "hips": -28, "chest": 2,
           "leg_upper_l": -14, "leg_lower_l": -13, "foot_l": -12, "leg_upper_r": -14, "leg_lower_r": -13,
           "foot_r": -12, "leg_mid_l": -8, "leg_mid_r": -8,
           "arm_upper_l": 3, "arm_lower_l": 4, "hand_l": 5, "arm_upper_r": 3, "arm_lower_r": 4, "hand_r": 5,
           "ear_l": 1, "ear_r": 1}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l", "leg_mid_r", "leg_mid_l"]
NONE = {"stroke": "none"}
HINGE = (18, -68)
OPEN_TURN = 32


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


def leaf(cx, cy, length, w, ang, n=12):
    """A long pointed blade (a flight wing) centred at cx, cy, tilted ang degrees."""
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    pts = []
    for i in range(n + 1):
        t = i / n
        pts.append((length * (t - 0.5), -w / 2 * math.sin(math.pi * t) ** 0.7))
    for i in range(n - 1, 0, -1):
        t = i / n
        pts.append((length * (t - 0.5), w / 2 * math.sin(math.pi * t) ** 0.7))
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


def head(r, at, side, front, mouth, mouth_front):
    """head: the side / front drawing with the mouth line (moved into the mouth part by _faces)."""
    part(r, "head", at)
    side(r)
    mouth(r)
    r.draw("front")
    front(r)
    mouth_front(r)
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


def shell(r, side, front, open_front, wing_side, wing_front):
    """hips (drawing-less root), elytra (the domed cases: side, front, open@front = the two cases raised in a V)
    and wings (empty at rest; open / open@front = the flight wings out behind the lifted cases)."""
    part(r, "hips", (-14, -40))
    r.draw("front").draw()
    part(r, "wings", HINGE)
    r.draw("open")
    wing_side(r)
    r.draw("front").draw("open@front")
    wing_front(r)
    r.draw()
    part(r, "elytra", HINGE)
    side(r)
    r.draw("front")
    front(r)
    r.draw("open@front")
    open_front(r)
    r.draw()


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "tail_1", (12, -34)).ellipse(-22, -34, 40, 9, "$shell.shade")
    r.draw("front").ellipse(0, -52, 30, 22, "$shell.shade").draw()
    shell(r,
          lambda r_: r_.ellipse(-16, -58, 46, 30, "$shell", rotate=-3),
          lambda r_: r_.ellipse(0, -58, 46, 30, "$shell"),
          lambda r_: r_.ellipse(-36, -72, 17, 32, "$shell", rotate=30).ellipse(36, -72, 17, 32, "$shell",
                                                                               rotate=-30),
          lambda r_: r_.poly(leaf(-44, -86, 104, 26, 14), "$wing", smooth=True),
          lambda r_: r_.poly(leaf(-60, -72, 70, 24, 24), "$wing", smooth=True)
          .poly(leaf(60, -72, 70, 24, -24), "$wing", smooth=True))
    part(r, "chest", (28, -46)).ellipse(32, -50, 19, 18, "$shell")
    r.draw("front").ellipse(0, -54, 30, 16, "$shell").draw()
    part(r, "neck", (44, -46))
    r.draw("front").draw()
    head(r, (46, -44),
         lambda r_: r_.circle(58, -44, 17, "$shell").ellipse(75, -35, 8, 5, "$shell", rotate=30),
         lambda r_: r_.circle(0, -38, 17, "$shell").ellipse(-8, -22, 6, 5, "$shell", rotate=-20)
         .ellipse(8, -22, 6, 5, "$shell", rotate=20),
         lambda r_: r_.line([[71, -36], [64, -33.5], [57, -34.5]], "$line", 3.4),
         lambda r_: r_.line([[-7, -30], [0, -28.5], [7, -30]], "$line", 3.4))
    eyes(r, (63, -49), (-8, 8), -42,
         lambda r_, x, y, f: r_.ellipse(x, y, 4.6, 5.8, "$eye", **NONE).circle(x + 1.6, y - 2.0, 2.0, "#ffffff",
                                                                               **NONE),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 4.4))
    antennae(r, (62, -58), (54, -58),
             lambda r_: r_.capsule((62, -58), (68, -74), 3.4, 3.0, "$body").capsule((68, -74), (84, -80), 3.0,
                                                                                     2.8, "$body")
             .ellipse(87, -80, 5.4, 4.4, "$body"),
             lambda r_: r_.capsule((54, -58), (56, -76), 3.4, 3.0, "$body.shade")
             .capsule((56, -76), (72, -84), 3.0, 2.8, "$body.shade").ellipse(75, -84, 5.4, 4.4, "$body.shade"),
             lambda r_: r_.capsule((-7, -52), (-17, -76), 3.4, 3.0, "$body").capsule((-17, -76), (-29, -88), 3.0,
                                                                                      2.8, "$body")
             .ellipse(-31, -91, 5.4, 4.4, "$body"),
             lambda r_: r_.capsule((7, -52), (17, -76), 3.4, 3.0, "$body").capsule((17, -76), (29, -88), 3.0,
                                                                                    2.8, "$body")
             .ellipse(31, -91, 5.4, 4.4, "$body"))
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$body.shade" if far else "$body"
        sg = 1 if far else -1
        fx, mx, hx = 34 + dx, 12 + dx, -14 + dx
        part(r, f"arm_upper_{s}", (fx, -36)).capsule((fx, -36), (fx + 10, -26), 4.6, 4.2, fill)
        r.draw("front").capsule((sg * 16, -36), (sg * 28, -42), 4.6, 4.2, fill).draw()
        part(r, f"arm_lower_{s}", (fx + 10, -26)).capsule((fx + 10, -26), (fx + 16, -8), 4.2, 4, fill)
        r.draw("front").capsule((sg * 28, -42), (sg * 31, -8), 4.2, 4, fill).draw()
        part(r, f"hand_{s}", (fx + 16, -8)).ellipse(fx + 17, -5, 7.5, 4.6, fill)
        r.draw("front").ellipse(sg * 32, -5, 7, 4.6, fill).draw()
        part(r, f"leg_mid_{s}", (mx, -34)).capsule((mx, -34), (mx + 6, -26), 4.6, 4.2, fill)
        r.capsule((mx + 6, -26), (mx + 2, -8), 4.2, 4, fill).ellipse(mx + 2, -5, 7.5, 4.6, fill)
        r.draw("front").capsule((sg * 22, -36), (sg * 44, -40), 4.6, 4.2, "$body.shade")
        r.capsule((sg * 44, -40), (sg * 47, -8), 4.2, 4, "$body.shade").ellipse(sg * 48, -5, 7, 4.6, "$body.shade")
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -34)).capsule((hx, -34), (hx - 12, -26), 4.6, 4.2, fill)
        r.draw("front").capsule((sg * 26, -32), (sg * 60, -34), 4.6, 4.2, "$body.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 12, -26)).capsule((hx - 12, -26), (hx - 18, -8), 4.2, 4, fill)
        r.draw("front").capsule((sg * 60, -34), (sg * 63, -8), 4.2, 4, "$body.shade").draw()
        part(r, f"foot_{s}", (hx - 18, -8)).ellipse(hx - 20, -5, 7.5, 4.6, fill)
        r.draw("front").ellipse(sg * 64, -5, 7, 4.6, "$body.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat feet, one chord shade ───

def draw_simple(r):
    import dog as D

    def shaded(r_, pts, a, b, fill="$shell"):
        r_.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=4)
        if dark:
            r_.poly(dark, fill + ".shade", **NONE)

    part(r, "tail_1", (12, -34)).poly([[-64, -34], [-44, -42], [16, -42], [20, -34], [12, -27], [-40, -27]],
                                      "$shell.shade")
    r.draw("front").poly(facets(0, -52, 30, 22, 10, 18), "$shell.shade").draw()
    dome = [[22, -30], [24, -50], [16, -72], [0, -84], [-20, -88], [-40, -84], [-56, -70], [-62, -52],
            [-58, -36], [-48, -28]]
    fdome = facets(0, -58, 46, 30, 12, 15)
    shell(r,
          lambda r_: shaded(r_, dome, (-50, -24), (30, -52)),
          lambda r_: shaded(r_, fdome, (-40, -24), (50, -52)),
          lambda r_: (r_.poly([[-22, -44], [-26, -76], [-38, -96], [-50, -92], [-50, -62], [-36, -44]], "$shell"),
                      r_.poly([[22, -44], [26, -76], [38, -96], [50, -92], [50, -62], [36, -44]], "$shell")),
          lambda r_: r_.poly([[14, -68], [-20, -96], [-66, -112], [-96, -104], [-60, -86], [-10, -66]], "$wing"),
          lambda r_: (r_.poly([[-20, -60], [-56, -94], [-94, -96], [-80, -74], [-34, -52]], "$wing"),
                      r_.poly([[20, -60], [56, -94], [94, -96], [80, -74], [34, -52]], "$wing")))
    part(r, "chest", (28, -46))
    shaded(r, facets(32, -50, 19, 18, 8, 22), (16, -34), (52, -52))
    r.draw("front")
    shaded(r, [[-26, -62], [26, -62], [32, -52], [24, -40], [-24, -40], [-32, -52]], (-10, -38), (34, -54))
    r.draw()
    part(r, "neck", (44, -46))
    r.draw("front").draw()
    hd = facets(58, -44, 17, 17, 8, 22)
    fh = facets(0, -38, 17, 17, 8, 22)
    jaw_s = [[68, -36], [80, -38], [84, -30], [74, -27], [66, -30]]
    jaw_f = [[-13, -28], [-3, -25], [-4, -18], [-12, -19]]
    head(r, (46, -44),
         lambda r_: (shaded(r_, hd, (46, -28), (78, -48)), r_.poly(jaw_s, "$shell")),
         lambda r_: (r_.poly(jaw_f, "$shell").poly([[-x, y] for x, y in jaw_f], "$shell"),
                     shaded(r_, fh, (-10, -18), (26, -44))),
         lambda r_: r_.line([[72, -36], [64, -33.5], [56, -34.5]], "$line", 3.2),
         lambda r_: r_.line([[-7, -30], [0, -28.6], [7, -30]], "$line", 3.2))
    eyes(r, (63, -49), (-8, 8), -42, lambda r_, x, y, f: D._eye_plain(r_, x, y, 52),
         lambda r_, x, y: D._blink(2.4)(r_, x, y, 52))
    antennae(r, (62, -58), (54, -58),
             lambda r_: r_.poly(seg((62, -58), (68, -74), 6.4, 5.6, ext=3), "$body")
             .poly(seg((68, -74), (82, -80), 5.6, 5, ext=3), "$body").poly(facets(86, -80, 6, 5, 6, 0), "$body"),
             lambda r_: r_.poly(seg((54, -58), (56, -76), 6.4, 5.6, ext=3), "$body.shade")
             .poly(seg((56, -76), (70, -84), 5.6, 5, ext=3), "$body.shade")
             .poly(facets(74, -84, 6, 5, 6, 0), "$body.shade"),
             lambda r_: r_.poly(seg((-7, -52), (-17, -76), 6.4, 5.6, ext=3), "$body")
             .poly(seg((-17, -76), (-28, -88), 5.6, 5, ext=3), "$body").poly(facets(-30, -91, 6, 5, 6, 0),
                                                                             "$body"),
             lambda r_: r_.poly(seg((7, -52), (17, -76), 6.4, 5.6, ext=3), "$body")
             .poly(seg((17, -76), (28, -88), 5.6, 5, ext=3), "$body").poly(facets(30, -91, 6, 5, 6, 0), "$body"))

    def foot(x):
        return [[x - 7, 0], [x - 6, -7], [x + 6, -7], [x + 9, -2], [x + 9, 0]]

    def ffoot(x):
        return [[x - 7, 0], [x - 6, -7], [x + 6, -7], [x + 7, 0]]

    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$body.shade" if far else "$body"
        sg = 1 if far else -1
        fx, mx, hx = 34 + dx, 12 + dx, -14 + dx
        part(r, f"arm_upper_{s}", (fx, -36)).poly(seg((fx, -36), (fx + 10, -26), 9, 8, ext=3), fill)
        r.draw("front").poly(seg((sg * 16, -36), (sg * 28, -42), 9, 8, ext=3), fill).draw()
        part(r, f"arm_lower_{s}", (fx + 10, -26)).poly(seg((fx + 10, -26), (fx + 16, -6), 8, 7, ext=3), fill)
        r.draw("front").poly(seg((sg * 28, -42), (sg * 31, -6), 8, 7, ext=3), fill).draw()
        part(r, f"hand_{s}", (fx + 16, -6)).poly(foot(fx + 17), fill)
        r.draw("front").poly(ffoot(sg * 32), fill).draw()
        part(r, f"leg_mid_{s}", (mx, -34)).poly(seg((mx, -34), (mx + 6, -26), 9, 8, ext=3), fill)
        r.poly(seg((mx + 6, -26), (mx + 2, -6), 8, 7, ext=3), fill).poly(foot(mx + 2), fill)
        r.draw("front").poly(seg((sg * 22, -36), (sg * 44, -40), 9, 8, ext=3), "$body.shade")
        r.poly(seg((sg * 44, -40), (sg * 47, -6), 8, 7, ext=3), "$body.shade").poly(ffoot(sg * 48), "$body.shade")
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -34)).poly(seg((hx, -34), (hx - 12, -26), 9, 8, ext=3), fill)
        r.draw("front").poly(seg((sg * 26, -32), (sg * 60, -34), 9, 8, ext=3), "$body.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 12, -26)).poly(seg((hx - 12, -26), (hx - 18, -6), 8, 7, ext=3), fill)
        r.draw("front").poly(seg((sg * 60, -34), (sg * 63, -6), 8, 7, ext=3), "$body.shade").draw()
        part(r, f"foot_{s}", (hx - 18, -6)).poly(foot(hx - 19), fill)
        r.draw("front").poly(ffoot(sg * 64), "$body.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real beetle contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    part(r, "tail_1", (12, -34)).poly([[-66, -35], [-46, -42], [14, -42], [18, -34], [10, -28], [-30, -27],
                                       [-50, -31]], "$shell.shade", smooth=True)
    r.draw("front").ellipse(0, -50, 30, 22, "$shell.shade").draw()
    dome = [[20, -32], [22, -52], [16, -68], [2, -80], [-18, -85], [-40, -81], [-56, -68], [-64, -50],
            [-60, -36], [-48, -30], [-14, -29]]
    fdome = sym([[0, -86], [22, -83], [38, -74], [46, -60], [45, -44], [36, -32], [16, -28], [0, -28]])

    def side(r_):
        r_.poly(dome, "$shell", smooth=True)
        r_.poly(crescent(-20, -56, 38, 24, 30, 150, 7), "$shell.shade", smooth=True, **NONE)
        r_.ellipse(-26, -76, 16, 3.4, "$shell.light", rotate=-8, **NONE)
        r_.poly([[18, -40], [20, -56], [15, -70], [12, -69], [16, -56], [14, -40]], "$shell.shade", **NONE)

    def front(r_):
        r_.poly(fdome, "$shell", smooth=True)
        r_.poly([[-1.2, -84], [1.2, -84], [1.2, -32], [-1.2, -32]], "$shell.shade", **NONE)
        r_.ellipse(-22, -74, 10, 3, "$shell.light", rotate=-24, **NONE)

    def open_front(r_):
        for sg in (-1, 1):
            r_.poly([[sg * 20, -44], [sg * 22, -72], [sg * 32, -92], [sg * 44, -94], [sg * 48, -76],
                     [sg * 40, -54], [sg * 30, -44]], "$shell", smooth=True)
        r_.ellipse(-34, -86, 6, 2.2, "$shell.light", rotate=-60, **NONE)

    shell(r, side, front, open_front,
          lambda r_: (r_.poly(leaf(-42, -88, 108, 24, 15), "$wing", smooth=True),
                      r_.poly([[8, -72], [-40, -86], [-88, -100], [-88, -98], [-40, -84], [8, -70]], "$wing.shade",
                              **NONE)),
          lambda r_: r_.poly(leaf(-60, -70, 72, 22, 24), "$wing", smooth=True)
          .poly(leaf(60, -70, 72, 22, -24), "$wing", smooth=True))
    pron = [[14, -38], [12, -52], [18, -62], [30, -66], [42, -62], [48, -52], [46, -40], [30, -36]]
    part(r, "chest", (28, -46)).poly(pron, "$shell", smooth=True)
    r.poly([[16, -40], [30, -38], [46, -42], [45, -38], [30, -36], [16, -37]], "$shell.shade", smooth=True, **NONE)
    r.ellipse(26, -60, 7, 2, "$shell.light", rotate=-16, **NONE)
    r.draw("front").poly(sym([[0, -62], [20, -60], [28, -52], [26, -42], [16, -38], [0, -38]]), "$shell",
                         smooth=True)
    r.ellipse(-12, -57, 6, 1.8, "$shell.light", rotate=-10, **NONE)
    r.draw()
    part(r, "neck", (46, -46))
    r.draw("front").draw()
    hd = [[44, -50], [48, -56], [58, -58], [66, -54], [68, -44], [62, -36], [52, -34], [44, -38]]
    jaw = [[62, -38], [72, -40], [78, -34], [74, -31], [64, -33]]
    fh = sym([[0, -48], [10, -47], [14, -40], [12, -32], [6, -28], [0, -27]])
    jf = [[-9, -30], [-3, -27], [-2, -21], [-7, -23]]

    def hside(r_):
        r_.poly(hd, "$shell", smooth=True)
        r_.poly(jaw, "$shell", smooth=True)

    def hfront(r_):
        r_.poly(fh, "$shell", smooth=True)
        r_.poly(jf, "$shell", smooth=True).poly([[-x, y] for x, y in jf], "$shell", smooth=True)

    head(r, (46, -44), hside, hfront, lambda r_: r_.line([[70, -36.5], [63, -35.5], [56, -36.5]], "$line", 2.1),
         lambda r_: r_.line([[-4, -31], [0, -30.3], [4, -31]], "$line", 2.1))
    eyes(r, (60, -48), (-8, 8), -40,
         lambda r_, x, y, f: r_.ellipse(x, y, 3.2, 4.2, "$eye", **NONE).circle(x + 0.9, y - 1.6, 1.4, "#ffffff",
                                                                                **NONE),
         lambda r_, x, y: D._blink(2.1)(r_, x, y, 36))
    antennae(r, (58, -54), (52, -54),
             lambda r_: r_.poly(seg((58, -54), (66, -70), 3.2, 2.8, ext=2), "$body", smooth=True)
             .poly(seg((66, -70), (82, -76), 2.8, 2.8, ext=2), "$body", smooth=True)
             .ellipse(86, -77, 5, 3.2, "$body", rotate=-14),
             lambda r_: r_.poly(seg((52, -54), (54, -72), 3.2, 2.8, ext=2), "$body.shade", smooth=True)
             .poly(seg((54, -72), (70, -80), 2.8, 2.8, ext=2), "$body.shade", smooth=True)
             .ellipse(74, -81, 5, 3.2, "$body.shade", rotate=-20),
             lambda r_: r_.poly(seg((-6, -44), (-15, -72), 3.2, 2.8, ext=2), "$body", smooth=True)
             .poly(seg((-15, -72), (-26, -86), 2.8, 2.8, ext=2), "$body", smooth=True)
             .ellipse(-28, -89, 4.6, 3.2, "$body", rotate=30),
             lambda r_: r_.poly(seg((6, -44), (15, -72), 3.2, 2.8, ext=2), "$body", smooth=True)
             .poly(seg((15, -72), (26, -86), 2.8, 2.8, ext=2), "$body", smooth=True)
             .ellipse(28, -89, 4.6, 3.2, "$body", rotate=-30))

    def tarsus(x, dirn):
        return [[x - dirn * 1.5, -6], [x + dirn * 6, -2.5], [x + dirn * 8, 0], [x - dirn * 3, 0]]

    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$body.shade" if far else "$body"
        sg = 1 if far else -1
        fx, mx, hx = 34 + dx, 12 + dx, -14 + dx
        part(r, f"arm_upper_{s}", (fx, -36)).poly(seg((fx, -36), (fx + 10, -26), 6, 4.8, ext=2), fill,
                                                  smooth=True)
        r.draw("front").poly(seg((sg * 14, -36), (sg * 28, -44), 6, 4.8, ext=2), fill, smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx + 10, -26)).poly(seg((fx + 10, -26), (fx + 14, -6), 4.6, 3.4, ext=2), fill,
                                                       smooth=True)
        r.draw("front").poly(seg((sg * 28, -44), (sg * 31, -6), 4.6, 3.4, ext=2), fill, smooth=True).draw()
        part(r, f"hand_{s}", (fx + 14, -6)).poly(tarsus(fx + 14, 1), fill, smooth=True)
        r.draw("front").poly(tarsus(sg * 31, sg), fill, smooth=True).draw()
        part(r, f"leg_mid_{s}", (mx, -34)).poly(seg((mx, -34), (mx + 6, -26), 6, 4.8, ext=2), fill,
                                                smooth=True)
        r.poly(seg((mx + 6, -26), (mx + 2, -6), 4.6, 3.4, ext=2), fill, smooth=True)
        r.poly(tarsus(mx + 2, -1), fill, smooth=True)
        r.draw("front").poly(seg((sg * 20, -34), (sg * 44, -42), 6, 4.8, ext=2), "$body.shade", smooth=True)
        r.poly(seg((sg * 44, -42), (sg * 47, -6), 4.6, 3.4, ext=2), "$body.shade", smooth=True)
        r.poly(tarsus(sg * 47, sg), "$body.shade", smooth=True)
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -34)).poly(seg((hx, -34), (hx - 12, -26), 6, 4.8, ext=2), fill,
                                                  smooth=True)
        r.draw("front").poly(seg((sg * 24, -32), (sg * 60, -36), 6, 4.8, ext=2), "$body.shade",
                             smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 12, -26)).poly(seg((hx - 12, -26), (hx - 18, -6), 4.6, 3.4, ext=2), fill,
                                                       smooth=True)
        r.draw("front").poly(seg((sg * 60, -36), (sg * 63, -6), 4.6, 3.4, ext=2), "$body.shade",
                             smooth=True).draw()
        part(r, f"foot_{s}", (hx - 18, -6)).poly(tarsus(hx - 18, -1), fill, smooth=True)
        r.draw("front").poly(tarsus(sg * 63, sg), "$body.shade", smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"shell": "#5cc46a", "body": "#2f8a4a", "wing": "#fff3dc", "eye": "#2b2118", "line": "#1f4a24"},
    "simple": {"shell": "#5cc46a", "body": "#2f8a4a", "wing": "#fff3dc", "eye": "#2b2118", "line": "#37763f"},
    "professional": {"shell": "#4e9a58", "body": "#30683a", "wing": "#f8efdc", "eye": "#262b33", "line": "#1f3e23"},
}
VARIANTS = {
    "rounded": {"black": {"shell": "#5a606b", "body": "#454a53", "line": "#1e2026"},
                "brown": {"shell": "#c98a4b", "body": "#8a5a2e", "line": "#4a2c12"}},
    "simple": {"black": {"shell": "#5a606b", "body": "#454a53", "line": "#2a2d33"},
               "brown": {"shell": "#c98a4b", "body": "#8a5a2e", "line": "#7a5228"}},
    "professional": {"black": {"shell": "#4a4644", "body": "#3a3634", "line": "#1a1817"},
                     "brown": {"shell": "#975f3c", "body": "#6a4029", "line": "#3c2618"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 1.0, "w": 1.8, "d": 1.4}, "simple": {"h": 1.0, "w": 1.8, "d": 1.4},
        "professional": {"h": 1.0, "w": 1.8, "d": 1.4}}


def _build_body(style: str) -> Rig:
    """One style of the beetle: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Beetle", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.state("closed", {"elytra": {"swap": "plain", "rotate": 0}, "wings": {"swap": "plain"}})
    r.state("open", {"elytra": {"swap": "plain", "rotate": OPEN_TURN}, "wings": {"swap": "open"}})
    r.state("closed@front", {"elytra": {"swap": "front", "rotate": 0}, "wings": {"swap": "front"}})
    r.state("open@front", {"elytra": {"swap": "open@front", "rotate": 0}, "wings": {"swap": "open@front"}})
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} green beetle on six legs: a big domed shell (wing cases), a "
                             "rounded shield, small head with jaws and clubbed antennae, side view facing right; "
                             "front view; walks, blinks, talks, twitches its antennae; state open lifts the wing "
                             "cases and spreads the flight wings (closed = as drawn).")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "beetle"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"beetle-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
