#!/usr/bin/env python3
"""The lady beetle (ladybird) in every style (rounded, simple, professional) from ONE shared structure (asset
prompt, Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/ant.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/lady_beetle.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/lady_beetle.py --style simple --save  # check, and save when the self-check is clear

Red spotted lady beetle on six short legs (quadruped template, body plan crawling like the ant: the middle pair
steps on its own). Insect body on the quadruped bones: hips = the black underside (root), chest = the black shield
(pronotum) with white side patches, head on an empty neck with a white face patch, ear_r / ear_l = the clubbed
antennae, eye_r = the eye. The spotted dome is the two wing cases (elytra) as wing_r (near: the whole dome seen from
the side) / wing_l (far), hinged at the shield: their "open" / "down" drawings lift the case and spread the pale
flight wing (up / down stroke), so the bird flap / fly clips fly it; state open = cases up, wings out at rest.
Front legs = arm_upper / arm_lower / hand, hind legs = leg_upper / leg_lower / foot, middle pair leg_mid_r / _l (no
std). Colour variants recolour the cases (red = as drawn, orange, yellow). Rig coords face right, y down, ground at
y 0; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, crescent, ellipse_points, even, shade_split  # noqa: E402

META = dict(id="lady_beetle", name="lady beetle", emoji="1F41E", group="animals_nature", subgroup="animal-bug",
            tags=["lady beetle", "ladybird", "ladybug", "beetle", "insect", "bug", "animal", "garden"],
            kind="creature", template="quadruped", plan="crawling", drawn="side", main="shell", tier=3)

SKELETON = {
    "tail_1": ("hips", -4), "hips": (None, 0),
    "wing_l": ("chest", -6), "wing_r": ("chest", 12),
    "chest": ("hips", 14), "neck": ("chest", 15), "head": ("neck", 16),
    "eye_r": ("head", 19), "ear_l": ("head", -3), "ear_r": ("head", 18),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_mid_l": ("chest", -21),
    "leg_upper_l": ("hips", -22), "leg_lower_l": ("leg_upper_l", -21), "foot_l": ("leg_lower_l", -20),
    "arm_upper_r": ("chest", 6), "arm_lower_r": ("arm_upper_r", 7), "hand_r": ("arm_lower_r", 8),
    "leg_mid_r": ("chest", 4),
    "leg_upper_r": ("hips", 3), "leg_lower_r": ("leg_upper_r", 4), "foot_r": ("leg_lower_r", 5),
}
EXTRA = ("leg_mid_l", "leg_mid_r")
FRONT_Z = {"wing_l": -2, "wing_r": -2, "hips": -30, "tail_1": -31,
           "leg_upper_l": -14, "leg_lower_l": -13, "foot_l": -12, "leg_upper_r": -14, "leg_lower_r": -13,
           "foot_r": -12, "leg_mid_l": -10, "leg_mid_r": -10,
           "arm_upper_l": -8, "arm_lower_l": -7, "hand_l": -6, "arm_upper_r": -8, "arm_lower_r": -7, "hand_r": -6,
           "ear_l": 3, "ear_r": 3}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l", "leg_mid_r", "leg_mid_l"]
NONE = {"stroke": "none"}
HINGE = (18.0, -62.0)
HINGE_F = (0.0, -76.0)
LIFT = 34.0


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


def rot(pts, c, deg):
    """Points turned deg (clockwise on screen, y down) about c."""
    a = math.radians(deg)
    cs, sn = math.cos(a), math.sin(a)
    return [[round(c[0] + (x - c[0]) * cs - (y - c[1]) * sn, 2),
             round(c[1] + (x - c[0]) * sn + (y - c[1]) * cs, 2)] for x, y in pts]


def rotp(p, c, deg):
    return rot([p], c, deg)[0]


def mirror(pts):
    return [[-x, y] for x, y in pts]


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


def facets(cx, cy, rx, ry, n=8, rot_=0.0):
    """A round thing as n flat facets (simple)."""
    return [[round(cx + rx * math.cos(math.radians(rot_ + 360 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(rot_ + 360 * i / n)), 2)] for i in range(n)]


def membrane(root, length, w, ang):
    """The pale flight wing: a long rounded blade from root, pointing ang degrees (0 = back, + = up)."""
    pts = []
    for i in range(13):
        t = i / 12
        pts.append((length * t, -w / 2 * math.sin(math.pi * min(1.0, t * 1.15)) ** 0.7))
    for i in range(11, 0, -1):
        t = i / 12
        pts.append((length * t, w / 2 * math.sin(math.pi * min(1.0, t * 1.15)) ** 0.7 * 0.8))
    a = math.radians(180 - ang)
    c, s = math.cos(a), math.sin(a)
    return [[round(root[0] + x * c + y * s, 2), round(root[1] - x * s + y * c, 2)] for x, y in pts]


def half_dome(sx, rx, ry, cy, n=32):
    """One case seen from the front: the outer rim from the top seam round to the bottom (sx -1 = viewer's left),
    closed along the seam a px past the middle (the two halves overlap there)."""
    arc = [[round(sx * rx * math.sin(math.pi * i / n), 2), round(cy - ry * math.cos(math.pi * i / n), 2)]
           for i in range(n + 1)]
    return arc + [[-sx * 1.0, cy + ry - 0.5], [-sx * 1.0, cy - ry + 0.5]]


def eyes(r, at, fxs, fy, eye, blink):
    """eye_r: the near eye (side) / both eyes (front), open + closed."""
    ex, ey = at
    part(r, "eye_r", (ex, ey))
    eye(r, ex, ey)
    r.draw("front")
    for x in fxs:
        eye(r, x, fy)
    r.draw("closed")
    blink(r, ex, ey)
    r.draw("closed@front")
    for x in fxs:
        blink(r, x, fy)
    r.draw()


def cases(r, side_case, front_case, wing_fill, wing_far, membrane_side, membrane_front):
    """wing_r / wing_l: the spotted wing cases. side_case(r, deg, far) draws the dome turned deg about HINGE,
    front_case(r, deg, sx) one half turned deg about HINGE_F (sx -1 = viewer's left); open = case up + flight wing
    up, down = case up + flight wing down; the far case hides behind the near one at rest."""
    for s, far in (("l", True), ("r", False)):
        hx = HINGE[0] - (3 if far else 0)
        hy = HINGE[1] - (2 if far else 0)
        part(r, f"wing_{s}", (hx, hy))
        side_case(r, 0.0, far)
        for kind, ang in (("open", 8), ("down", -20)):
            r.draw(kind)
            membrane_side(r, (hx - 2, hy + 2), ang + (6 if far else 0), wing_far if far else wing_fill)
            side_case(r, LIFT + (8 if far else 0), far)
        sx = 1 if far else -1
        r.draw("front")
        front_case(r, 0.0, sx)
        for kind, ang in (("open", 22), ("down", -18)):
            r.draw(f"{kind}@front")
            membrane_front(r, (sx * 4, HINGE_F[1] + 8), sx, ang, wing_fill)
            front_case(r, -sx * 32, sx)
        r.draw()


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    DOME = (-6.0, -50.0, 41.0, 30.0)
    SPOTS = [(-26, -62, 6.5), (-4, -70, 6.0), (-32, -40, 6.0), (-8, -44, 7.0), (12, -56, 5.0)]
    SPOTS_F = [(-22, -60, 6.5), (-30, -40, 6.0), (-10, -46, 5.5)]

    part(r, "hips", (-8, -28)).ellipse(-6, -27, 36, 10, "$black")
    r.draw("front").draw()
    part(r, "tail_1", (-42, -30))
    r.draw("front").draw()

    def side_case(r_, deg, far):
        cx, cy, rx, ry = DOME
        fill = "$shell.shade" if far else "$shell"
        c = rotp((cx, cy), HINGE, deg)
        r_.poly(even(rot(ellipse_points(cx, cy, rx, ry, 64), HINGE, deg), 3), fill, smooth=True)
        if not far:
            for x, y, rr in SPOTS:
                px, py = rotp((x, y), HINGE, deg)
                r_.circle(px, py, rr, "$spot", **NONE)
        return c

    def front_case(r_, deg, sx):
        r_.poly(rot(half_dome(sx, 44, 30, -50, n=40), HINGE_F, deg), "$shell")
        for x, y, rr in SPOTS_F:
            px, py = rotp((x if sx < 0 else -x, y), HINGE_F, deg)
            r_.circle(px, py, rr, "$spot", **NONE)

    def membrane_side(r_, root, ang, fill):
        r_.poly(even(membrane(root, 112, 24, ang), 3), fill, smooth=True)

    def membrane_front(r_, root, sx, ang, fill):
        r_.poly(even(membrane(root, 76, 22, ang if sx < 0 else 180 - ang), 3), fill, smooth=True)

    cases(r, side_case, front_case, "$wing", "$wing.shade", membrane_side, membrane_front)

    part(r, "chest", (24, -38)).ellipse(27, -43, 14, 15, "$black")
    r.ellipse(29, -46, 6.5, 6.5, "$patch", **NONE)
    r.draw("front").ellipse(0, -40, 25, 14, "$black").ellipse(-15, -42, 7, 6.5, "$patch", **NONE)
    r.ellipse(15, -42, 7, 6.5, "$patch", **NONE).draw()
    part(r, "neck", (38, -36))
    r.draw("front").draw()
    part(r, "head", (40, -36)).circle(47, -34, 15, "$black")
    r.ellipse(53, -33, 8.5, 10, "$patch", **NONE)
    r.line([[60, -27], [56.5, -25], [52.5, -26]], "$line", 3.0)
    r.draw("front").circle(0, -32, 16, "$black").ellipse(0, -31, 12.5, 10.5, "$patch", **NONE)
    r.line([[-4.5, -26], [0, -24], [4.5, -26]], "$line", 3.0).draw()
    eyes(r, (55, -36), (-6, 6), -34,
         lambda r_, x, y: r_.ellipse(x, y, 3.2, 4.0, "$eye", **NONE).circle(x + 1.0, y - 1.4, 1.45, "#ffffff",
                                                                             **NONE),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.2))
    part(r, "ear_l", (44, -47)).capsule((44, -47), (49, -60), 2.6, 2.4, "$black.shade")
    r.circle(50, -62, 3.6, "$black.shade")
    r.draw("front").capsule((6, -46), (14, -60), 2.6, 2.4, "$black").circle(15, -62, 3.6, "$black").draw()
    part(r, "ear_r", (49, -46)).capsule((49, -46), (57, -58), 2.6, 2.4, "$black")
    r.circle(58.5, -60, 3.6, "$black")
    r.draw("front").capsule((-6, -46), (-14, -60), 2.6, 2.4, "$black").circle(-15, -62, 3.6, "$black").draw()
    for s, dx, far in (("l", -6, True), ("r", 0, False)):
        fill = "$black.shade" if far else "$black"
        sg = 1 if far else -1
        fx, mx, hx = 22 + dx, 2 + dx, -20 + dx
        part(r, f"arm_upper_{s}", (fx, -28)).capsule((fx, -28), (fx + 8, -22), 4.2, 3.8, fill)
        r.draw("front").capsule((sg * 14, -30), (sg * 34, -30), 4.2, 3.8, fill).draw()
        part(r, f"arm_lower_{s}", (fx + 8, -22)).capsule((fx + 8, -22), (fx + 11, -6), 3.8, 3.6, fill)
        r.draw("front").capsule((sg * 34, -30), (sg * 40, -6), 3.8, 3.6, fill).draw()
        part(r, f"hand_{s}", (fx + 11, -6)).ellipse(fx + 13, -3.8, 6.5, 3.8, fill)
        r.draw("front").ellipse(sg * 41, -3.8, 6, 3.8, fill).draw()
        part(r, f"leg_mid_{s}", (mx, -28)).capsule((mx, -28), (mx + 4, -22), 4.2, 3.8, fill)
        r.capsule((mx + 4, -22), (mx + 2, -6), 3.8, 3.6, fill).ellipse(mx + 3, -3.8, 6.5, 3.8, fill)
        r.draw("front").capsule((sg * 16, -28), (sg * 40, -26), 4.2, 3.8, "$black.shade")
        r.capsule((sg * 40, -26), (sg * 46, -6), 3.8, 3.6, "$black.shade").ellipse(sg * 47, -3.8, 6, 3.8,
                                                                                    "$black.shade")
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -28)).capsule((hx, -28), (hx - 9, -22), 4.2, 3.8, fill)
        r.draw("front").capsule((sg * 14, -24), (sg * 52, -24), 4.2, 3.8, "$black.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 9, -22)).capsule((hx - 9, -22), (hx - 13, -6), 3.8, 3.6, fill)
        r.draw("front").capsule((sg * 52, -24), (sg * 58, -6), 3.8, 3.6, "$black.shade").draw()
        part(r, f"foot_{s}", (hx - 13, -6)).ellipse(hx - 15, -3.8, 6.5, 3.8, fill)
        r.draw("front").ellipse(sg * 59, -3.8, 6, 3.8, "$black.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat feet, one chord shade ───

def _flat_dome(cx, cy, rx, ry, n, floor):
    """A faceted egg cut flat underneath at y floor (simple's dome / half dome)."""
    pts = facets(cx, cy, rx, ry, n, 180.0 / n)
    return [[x, min(y, floor)] for x, y in pts]


def draw_simple(r):
    import dog as D
    DOME = _flat_dome(-6, -50, 42, 30, 14, -23)
    CHORD = ((-50, -24), (36, -60))
    SPOTS = [(-26, -62, 6.5), (-4, -70, 6.0), (-32, -40, 6.0), (-8, -44, 7.0), (12, -56, 5.0)]
    SPOTS_F = [(-22, -60, 6.5), (-30, -40, 6.0), (-10, -46, 5.5)]

    def shaded(r_, pts, a, b, fill):
        lit, dark = shade_split(pts, a, b, least=4)
        r_.poly(pts, fill)
        if dark:
            r_.poly(dark, fill + ".shade", **NONE)

    part(r, "hips", (-8, -28)).poly([[-40, -30], [24, -32], [30, -24], [22, -18], [-34, -18], [-42, -24]], "$black")
    r.draw("front").draw()
    part(r, "tail_1", (-42, -30))
    r.draw("front").draw()

    def side_case(r_, deg, far):
        pts = rot(DOME, HINGE, deg)
        if far:
            r_.poly(pts, "$shell.shade")
            return
        shaded(r_, pts, rotp(CHORD[0], HINGE, deg), rotp(CHORD[1], HINGE, deg), "$shell")
        for x, y, rr in SPOTS:
            px, py = rotp((x, y), HINGE, deg)
            r_.poly(facets(px, py, rr, rr, 6, 0), "$spot", **NONE)

    def front_case(r_, deg, sx):
        half = [[x, y] for x, y in half_dome(sx, 44, 30, -50, n=7)]
        half = [[x, min(y, -23)] for x, y in half]
        pts = rot(half, HINGE_F, deg)
        shaded(r_, pts, rotp((-46, -26), HINGE_F, deg), rotp((46, -50), HINGE_F, deg), "$shell")
        for x, y, rr in SPOTS_F:
            px, py = rotp((x if sx < 0 else -x, y), HINGE_F, deg)
            r_.poly(facets(px, py, rr, rr, 6, 0), "$spot", **NONE)

    def blade(root, length, w, ang):
        pts = membrane(root, length, w, ang)
        return [pts[i] for i in (0, 3, 6, 9, 12, 15, 18, 21)]

    def membrane_side(r_, root, ang, fill):
        r_.poly(blade(root, 112, 24, ang), fill)

    def membrane_front(r_, root, sx, ang, fill):
        r_.poly(blade(root, 76, 22, ang if sx < 0 else 180 - ang), fill)

    cases(r, side_case, front_case, "$wing", "$wing.shade", membrane_side, membrane_front)

    shield = [[14, -52], [26, -58], [38, -52], [41, -38], [34, -29], [18, -29], [13, -38]]
    part(r, "chest", (24, -38))
    shaded(r, shield, (14, -30), (42, -46), "$black")
    r.poly(facets(29, -47, 6, 6, 6, 0), "$patch", **NONE)
    r.draw("front")
    fshield = [[-24, -50], [24, -50], [27, -36], [20, -28], [-20, -28], [-27, -36]]
    shaded(r, fshield, (-28, -30), (28, -44), "$black")
    r.poly(facets(-15, -42, 7, 6.5, 6, 0), "$patch", **NONE).poly(facets(15, -42, 7, 6.5, 6, 0), "$patch", **NONE)
    r.draw()
    part(r, "neck", (38, -36))
    r.draw("front").draw()
    part(r, "head", (40, -36))
    shaded(r, facets(47, -34, 15, 15, 10, 18), (38, -20), (64, -36), "$black")
    r.poly([[49, -42], [57, -44], [61, -36], [59, -26], [51, -24], [47, -32]], "$patch", **NONE)
    r.line([[60, -27], [56.5, -25], [52.5, -26]], "$line", 2.6)
    r.draw("front")
    shaded(r, facets(0, -32, 16, 16, 10, 18), (-14, -16), (18, -30), "$black")
    r.poly([[-11, -38], [11, -38], [13, -30], [7, -23], [-7, -23], [-13, -30]], "$patch", **NONE)
    r.line([[-4.5, -27], [0, -25], [4.5, -27]], "$line", 2.6)
    r.draw()
    eyes(r, (55, -36), (-6, 6), -33, lambda r_, x, y: D._eye_plain(r_, x, y, 30),
         lambda r_, x, y: D._blink(2.4)(r_, x, y, 30))
    part(r, "ear_l", (44, -47)).poly(seg((44, -47), (49, -60), 5, 4.4, ext=3), "$black.shade")
    r.poly(facets(50, -62, 4, 4, 6, 0), "$black.shade")
    r.draw("front").poly(seg((6, -46), (14, -60), 5, 4.4, ext=3), "$black")
    r.poly(facets(15, -62, 4, 4, 6, 0), "$black").draw()
    part(r, "ear_r", (49, -46)).poly(seg((49, -46), (57, -58), 5, 4.4, ext=3), "$black")
    r.poly(facets(58.5, -60, 4, 4, 6, 0), "$black")
    r.draw("front").poly(seg((-6, -46), (-14, -60), 5, 4.4, ext=3), "$black")
    r.poly(facets(-15, -62, 4, 4, 6, 0), "$black").draw()

    def foot(x):
        return [[x - 6, 0], [x - 5, -6], [x + 5, -6], [x + 8, -2], [x + 8, 0]]

    def ffoot(x):
        return [[x - 6, 0], [x - 5, -6], [x + 5, -6], [x + 6, 0]]

    for s, dx, far in (("l", -6, True), ("r", 0, False)):
        fill = "$black.shade" if far else "$black"
        sg = 1 if far else -1
        fx, mx, hx = 22 + dx, 2 + dx, -20 + dx
        part(r, f"arm_upper_{s}", (fx, -28)).poly(seg((fx, -28), (fx + 8, -22), 8, 7, ext=3), fill)
        r.draw("front").poly(seg((sg * 14, -30), (sg * 34, -30), 8, 7, ext=3), fill).draw()
        part(r, f"arm_lower_{s}", (fx + 8, -22)).poly(seg((fx + 8, -22), (fx + 11, -5), 7, 6, ext=3), fill)
        r.draw("front").poly(seg((sg * 34, -30), (sg * 40, -5), 7, 6, ext=3), fill).draw()
        part(r, f"hand_{s}", (fx + 11, -5)).poly(foot(fx + 12), fill)
        r.draw("front").poly(ffoot(sg * 41), fill).draw()
        part(r, f"leg_mid_{s}", (mx, -28)).poly(seg((mx, -28), (mx + 4, -22), 8, 7, ext=3), fill)
        r.poly(seg((mx + 4, -22), (mx + 2, -5), 7, 6, ext=3), fill).poly(foot(mx + 2), fill)
        r.draw("front").poly(seg((sg * 16, -28), (sg * 40, -26), 8, 7, ext=3), "$black.shade")
        r.poly(seg((sg * 40, -26), (sg * 46, -5), 7, 6, ext=3), "$black.shade").poly(ffoot(sg * 47), "$black.shade")
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -28)).poly(seg((hx, -28), (hx - 9, -22), 8, 7, ext=3), fill)
        r.draw("front").poly(seg((sg * 14, -24), (sg * 52, -24), 8, 7, ext=3), "$black.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 9, -22)).poly(seg((hx - 9, -22), (hx - 13, -5), 7, 6, ext=3), fill)
        r.draw("front").poly(seg((sg * 52, -24), (sg * 58, -5), 7, 6, ext=3), "$black.shade").draw()
        part(r, f"foot_{s}", (hx - 13, -5)).poly(foot(hx - 15), fill)
        r.draw("front").poly(ffoot(sg * 59), "$black.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real lady beetle contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    top = [[round(-6 + 41 * math.cos(t), 2), round(-46 - 32 * math.sin(t), 2)]
           for t in [math.pi * i / 24 for i in range(25)]]
    DOME = [[x, y] for x, y in reversed(top)] + [[30, -40], [26, -30], [10, -24], [-16, -23], [-38, -27],
                                                 [-46, -38]]
    DOME = [list(p) for p in even(DOME[:-1], 3)]
    SPOTS = [(-26, -60, 5.5, 4.6), (-2, -68, 5.0, 4.0), (-34, -40, 4.6, 5.0), (-10, -44, 6.0, 5.0),
             (14, -54, 4.2, 4.0)]
    SPOTS_F = [(-22, -60, 5.5, 4.8), (-31, -40, 4.6, 5.0), (-10, -46, 5.0, 4.4)]

    part(r, "hips", (-8, -28)).poly(even([[-40, -30], [24, -32], [30, -24], [22, -19], [-34, -19], [-42, -24]], 3),
                                    "$black", smooth=True)
    r.draw("front").draw()
    part(r, "tail_1", (-42, -30))
    r.draw("front").draw()

    def side_case(r_, deg, far):
        if far:
            r_.poly(rot(DOME, HINGE, deg), "$shell.shade", smooth=True)
            return
        r_.poly(rot(DOME, HINGE, deg), "$shell", smooth=True)
        r_.poly(rot(crescent(-6, -44, 37, 18, 20, 160, 6), HINGE, deg), "$shell.shade", smooth=True, **NONE)
        for x, y, rx, ry in SPOTS:
            px, py = rotp((x, y), HINGE, deg)
            r_.ellipse(px, py, rx, ry, "$spot", rotate=deg, **NONE)
        gl = rot([[-30, -66], [-20, -73], [-8, -76], [-8, -73.5], [-20, -70.5], [-29, -64]], HINGE, deg)
        r_.poly(gl, "$shell.light", smooth=True, **NONE)

    def front_case(r_, deg, sx):
        pts = rot(half_dome(sx, 43, 31, -49, n=40), HINGE_F, deg)
        r_.poly(pts, "$shell")
        sh = crescent(0, -49, 40, 28, 40 if sx > 0 else 90, 90 if sx > 0 else 140, 6)
        r_.poly(rot(sh, HINGE_F, deg), "$shell.shade", smooth=True, **NONE)
        for x, y, rx, ry in SPOTS_F:
            px, py = rotp((x if sx < 0 else -x, y), HINGE_F, deg)
            r_.ellipse(px, py, rx, ry, "$spot", rotate=deg, **NONE)
        if sx < 0:
            gl = rot([[-30, -66], [-20, -74], [-10, -77], [-10, -74.5], [-20, -71.5], [-29, -64]], HINGE_F, deg)
            r_.poly(gl, "$shell.light", smooth=True, **NONE)

    def membrane_side(r_, root, ang, fill):
        r_.poly(even(membrane(root, 112, 24, ang), 3), fill, smooth=True)

    def membrane_front(r_, root, sx, ang, fill):
        r_.poly(even(membrane(root, 76, 22, ang if sx < 0 else 180 - ang), 3), fill, smooth=True)

    cases(r, side_case, front_case, "$wing", "$wing.shade", membrane_side, membrane_front)

    shield = [[16, -50], [24, -55], [34, -52], [40, -42], [38, -32], [28, -28], [18, -30], [15, -40]]
    part(r, "chest", (24, -38)).poly(even(shield, 2.5), "$black", smooth=True)
    r.ellipse(30, -46, 5, 4.4, "$patch", **NONE)
    r.draw("front").poly(even(
                              [[-24, -42], [-18, -49], [0, -50], [18, -49], [24, -42], [22, -33], [12, -29],
                                 [-12, -29], [-22, -33]], 2.5), "$black", smooth=True)
    r.ellipse(-15, -42, 5.5, 5, "$patch", **NONE).ellipse(15, -42, 5.5, 5, "$patch", **NONE).draw()
    part(r, "neck", (38, -34))
    r.draw("front").draw()
    part(r, "head", (40, -32)).ellipse(45, -31, 9.5, 9, "$black")
    r.ellipse(50, -31, 4.6, 6, "$patch", **NONE)
    r.ellipse(42, -36, 4, 1.4, "$black.light", rotate=-20, **NONE)
    r.line([[54, -26], [51.5, -24.6], [48.5, -25.4]], "$line", 1.6)
    r.draw("front").ellipse(0, -30, 11, 9.5, "$black").ellipse(0, -29, 7.5, 6.5, "$patch", **NONE)
    r.line([[-3, -25.5], [0, -24.4], [3, -25.5]], "$line", 1.6).draw()
    eyes(r, (50, -33), (-4, 4), -31,
         lambda r_, x, y: r_.ellipse(x, y, 1.8, 2.4, "$eye", **NONE).circle(x + 0.6, y - 0.9, 0.8, "#ffffff",
                                                                            **NONE),
         lambda r_, x, y: D._blink(1.6)(r_, x, y, 20))
    part(r, "ear_l", (43, -39)).poly(seg((43, -39), (49, -52), 2.6, 2.2, ext=2), "$black.shade", smooth=True)
    r.ellipse(50, -54, 2.2, 3, "$black.shade", rotate=25)
    r.draw("front").poly(seg((5, -38), (12, -52), 2.6, 2.2, ext=2), "$black", smooth=True)
    r.ellipse(13, -54, 2.2, 3, "$black", rotate=25).draw()
    part(r, "ear_r", (47, -38)).poly(seg((47, -38), (55, -50), 2.6, 2.2, ext=2), "$black", smooth=True)
    r.ellipse(56, -52, 2.2, 3, "$black", rotate=30)
    r.draw("front").poly(seg((-5, -38), (-12, -52), 2.6, 2.2, ext=2), "$black", smooth=True)
    r.ellipse(-13, -54, 2.2, 3, "$black", rotate=-25).draw()

    def tarsus(x, dirn):
        return [[x - dirn * 1.5, -5], [x + dirn * 6, -2], [x + dirn * 7.5, 0], [x - dirn * 3, 0]]

    for s, dx, far in (("l", -5, True), ("r", 0, False)):
        fill = "$black.shade" if far else "$black"
        sg = 1 if far else -1
        fx, mx, hx = 22 + dx, 2 + dx, -20 + dx
        part(r, f"arm_upper_{s}", (fx, -28)).poly(seg((fx, -28), (fx + 9, -21), 4.6, 3.8, ext=2), fill, smooth=True)
        r.draw("front").poly(seg((sg * 14, -30), (sg * 34, -32), 4.6, 3.8, ext=2), fill, smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx + 9, -21)).poly(seg((fx + 9, -21), (fx + 11, -5), 3.8, 2.8, ext=2), fill,
                                                      smooth=True)
        r.draw("front").poly(seg((sg * 34, -32), (sg * 40, -5), 3.8, 2.8, ext=2), fill, smooth=True).draw()
        part(r, f"hand_{s}", (fx + 11, -5)).poly(tarsus(fx + 11, 1), fill, smooth=True)
        r.draw("front").poly(tarsus(sg * 40, sg), fill, smooth=True).draw()
        part(r, f"leg_mid_{s}", (mx, -28)).poly(seg((mx, -28), (mx + 5, -21), 4.6, 3.8, ext=2), fill, smooth=True)
        r.poly(seg((mx + 5, -21), (mx + 1, -5), 3.8, 2.8, ext=2), fill, smooth=True)
        r.poly(tarsus(mx + 1, -1), fill, smooth=True)
        r.draw("front").poly(seg((sg * 16, -28), (sg * 40, -28), 4.6, 3.8, ext=2), "$black.shade", smooth=True)
        r.poly(seg((sg * 40, -28), (sg * 46, -5), 3.8, 2.8, ext=2), "$black.shade", smooth=True)
        r.poly(tarsus(sg * 46, sg), "$black.shade", smooth=True)
        r.draw()
        part(r, f"leg_upper_{s}", (hx, -28)).poly(seg((hx, -28), (hx - 10, -21), 4.6, 3.8, ext=2), fill,
                                                  smooth=True)
        r.draw("front").poly(seg((sg * 14, -24), (sg * 52, -26), 4.6, 3.8, ext=2), "$black.shade",
                             smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 10, -21)).poly(seg((hx - 10, -21), (hx - 13, -5), 3.8, 2.8, ext=2), fill,
                                                       smooth=True)
        r.draw("front").poly(seg((sg * 52, -26), (sg * 58, -5), 3.8, 2.8, ext=2), "$black.shade",
                             smooth=True).draw()
        part(r, f"foot_{s}", (hx - 13, -5)).poly(tarsus(hx - 13, -1), fill, smooth=True)
        r.draw("front").poly(tarsus(sg * 58, sg), "$black.shade", smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"shell": "#e8443a", "spot": "#3b3438", "black": "#646a75", "black_shade": "#555a63", "patch": "#fff3dc", "wing": "#e4edf6",
                "eye": "#2b2118", "line": "#5a1410"},
    "simple": {"shell": "#e8443a", "spot": "#3f3a3e", "black": "#646a75", "black_shade": "#555a63", "patch": "#fff3dc", "wing": "#e4edf6",
               "eye": "#2b2118", "line": "#8a2a1e"},
    "professional": {"shell": "#c94a3f", "spot": "#2f2b2c", "black": "#646a75", "black_shade": "#555a63", "patch": "#f8efdc",
                     "wing": "#dde6ef", "eye": "#262b33", "line": "#50201a"},
}
VARIANTS = {
    "rounded": {"orange": {"shell": "#ff7a2e", "line": "#5a2610"}, "yellow": {"shell": "#ffd23f", "line": "#5a4410"}},
    "simple": {"orange": {"shell": "#ff9a2e", "line": "#94461a"}, "yellow": {"shell": "#ffd23f", "line": "#86661a"}},
    "professional": {"orange": {"shell": "#d9843a", "line": "#56331a"},
                     "yellow": {"shell": "#e2b843", "line": "#5a4812"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 0.45, "w": 0.7, "d": 0.8}, "simple": {"h": 0.45, "w": 0.7, "d": 0.8},
        "professional": {"h": 0.45, "w": 0.7, "d": 0.75}}


def _build_body(style: str) -> Rig:
    """One style of the lady beetle: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Lady beetle", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.state("closed", {"wing_r": {"swap": "plain"}, "wing_l": {"swap": "plain"}})
    r.state("open", {"wing_r": {"swap": "open"}, "wing_l": {"swap": "open"}})
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} red lady beetle (ladybird) on six short legs: a spotted domed "
                             "shell (two wing cases), black shield with white patches, small black head with a "
                             "white face patch and clubbed antennae, side view facing right; front view; walks, "
                             "flies (the cases lift and the pale wings beat), blinks, talks; state open = cases "
                             "up and wings out; colour variants orange, yellow.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "lady_beetle"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"lady_beetle-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
