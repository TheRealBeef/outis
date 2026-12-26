#!/usr/bin/env python3
"""The rat in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/mouse.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/rat.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/rat.py --style simple --save  # check, and save when the self-check is clear

Brown rat on all fours: a long body with a high rump, a long blunt head ending in a pink nose, small rounded
ears (smaller than a mouse's), pink paws, and the signature: a long, thick, scaly pink-grey tail about as
long as the body, carried low behind (tail_1..tail_3). Front view: the head over the chest, the small ears
out to the sides, forelegs apart, hind paws peeking out wider, the tail out to one side. Colour variants
recolour the whole coat (brown = as drawn, grey, black, white). Rig coords face right, y down, ground at y
0; _r = near side (z > 0), _l = far side (shade tone, set back).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, chord_split  # noqa: E402

META = dict(id="rat", name="rat", emoji="1F400", group="animals_nature", subgroup="animal-mammal",
            tags=["rat", "animal", "mammal", "rodent", "pet", "rats", "vermin"], kind="creature",
            template="quadruped", plan="paw", drawn="side", main="fur", tier=2)
REAL_H = 10

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", -4), "tail_2": ("tail_1", -5),
    "tail_3": ("tail_2", -6),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "tail_3": -14, "ear_l": 3, "ear_r": 3}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}
TAIL = ("tail_1", "tail_2", "tail_3")


def part(r, pid, joint, z=None):
    parent, z0 = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z0 if z is None else z)


def front_view(r, z=None, fpts=None):
    """fpts: the front tail's joints (the tail pivots where the front view draws it, not at the side joints)."""
    z = FRONT_Z if z is None else z
    fj = {pid: {"joint_x": fpts[i][0], "joint_y": fpts[i][1]} for i, pid in enumerate(TAIL)} if fpts else {}
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": z[p["id"]]} if p["id"] in z else {}), **fj.get(p["id"], {})}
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
    return [[a2[0] + nx * w0 / 2, a2[1] + ny * w0 / 2], [b2[0] + nx * w1 / 2, b2[1] + ny * w1 / 2],
            [b2[0] - nx * w1 / 2, b2[1] - ny * w1 / 2], [a2[0] - nx * w0 / 2, a2[1] - ny * w0 / 2]]


def facets(cx, cy, rx, ry, n=8, rot=0.0):
    """A round thing as n flat facets (simple)."""
    return [[cx + rx * math.cos(math.radians(rot + 360 * i / n)), cy + ry * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def eyes(r, ex, ey, fxs, fy, eye, blink):
    """eye_r: the near eye (side) / both eyes (front), open + closed."""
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


def _eye_rounded(r, x, y):
    """Rounded dot eye with a catchlight big enough for the long-tailed asset's minimum feature."""
    r.ellipse(x, y, 3.8, 5, "$eye", stroke="none").circle(x + 1.4, y - 2, 2.8, "#ffffff", stroke="none")


def _eye_pro(r, x, y):
    """Professional small oval eye with one catchlight (dog kit's shape, sized for the long tail)."""
    r.ellipse(x, y, 2.6, 3.5, "$eye", stroke="none").circle(x + 0.8, y - 1.4, 1.65, "#ffffff", stroke="none")


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-18, -42)).ellipse(-20, -44, 36, 23, "$fur")
    r.draw("front").ellipse(0, -40, 26, 21, "$fur").draw()
    part(r, "chest", (16, -40)).ellipse(16, -40, 23, 19, "$fur")
    r.draw("front").ellipse(0, -36, 21, 18, "$fur").ellipse(0, -31, 12, 12, "$belly", **NONE).draw()
    part(r, "neck", (34, -48))
    r.draw("front").draw()
    part(r, "head", (38, -54)).ellipse(46, -60, 19, 17, "$fur")
    r.ellipse(66, -53, 16, 10, "$fur", rotate=14)
    r.ellipse(77.5, -50.5, 4.6, 4, "$nose", **NONE)
    r.line([[63, -45.5], [68, -43.8], [73, -45.5]], "$line", 2.8)
    r.draw("front")
    r.ellipse(0, -58, 21, 18, "$fur")
    r.ellipse(0, -48, 10, 8, "$fur").ellipse(0, -48, 10, 8, "$belly", **NONE)
    r.ellipse(0, -52, 4.6, 3.8, "$nose", **NONE)
    r.line([[-4.5, -44.5], [0, -43], [4.5, -44.5]], "$line", 2.8)
    r.draw()
    eyes(r, 54, -63, (-8, 8), -62, _eye_rounded,
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))
    part(r, "ear_l", (32, -70)).circle(32, -78, 9.5, "$fur.shade")
    r.draw("front").circle(17, -73, 10, "$fur").circle(17.5, -72.5, 6, "$inner", **NONE).draw()
    part(r, "ear_r", (40, -70)).circle(41, -77, 10.5, "$fur").circle(42, -76, 6.5, "$inner", **NONE)
    r.draw("front").circle(-17, -73, 10, "$fur").circle(-17.5, -72.5, 6, "$inner", **NONE).draw()
    pts = [(-50, -36), (-74, -24), (-102, -21), (-124, -32)]
    rad = [6, 5, 3.9, 2.8]
    fpts = [(14, -20), (32, -12), (46, -16), (54, -30)]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).capsule(pts[i], pts[i + 1], rad[i], rad[i + 1], "$tail")
        r.draw("front").capsule(fpts[i], fpts[i + 1], rad[i] * 0.85, rad[i + 1] * 0.85, "$tail").draw()
    RD.quad_legs(r, fx=18, hx=-26, top_f=-34, top_h=-42, X=0, limb=6, low="$fur", paw="$paw", knee=-27,
                 thigh=(16, 14), front_sep=12, hind_sep=21)
    r.data["merge_outline"] = ["leg_upper_r"]
    fz = dict(RD.QUAD_FRONT_Z)
    fz.update({"ear_l": 3, "ear_r": 3, "tail_1": -14, "tail_2": -14, "tail_3": -14})
    return front_view(r, fz, fpts)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat pink paws, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[-60, -28], [-64, -42], [-57, -57], [-40, -66], [-18, -68], [4, -63], [10, -25], [-26, -21],
            [-50, -23]]
    chest = [[-6, -62], [12, -59], [26, -52], [34, -42], [32, -31], [22, -24], [-6, -23]]
    part(r, "hips", (-26, -44)).poly(hips, "$fur")
    _, dark = chord_split(hips, (-68, -25), (14, -44), least=4)
    if dark:
        r.poly(dark, "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-14, -58], [14, -58], [24, -50], [27, -37], [22, -24], [-22, -24], [-27, -37], [-24, -50]]
    r.poly(barrel, "$fur")
    _, fdark = chord_split(barrel, (-10, -20), (30, -44), least=4)
    if fdark:
        r.poly(fdark, "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (16, -42)).poly(chest, "$fur")
    _, cdark = chord_split(chest, (6, -22), (40, -40), least=4)
    if cdark:
        r.poly(cdark, "$fur.shade", **NONE)
    r.draw("front")
    r.poly(sym([[0, -48], [9, -46], [11, -35], [6, -27], [0, -26]]), "$belly", **NONE).draw()
    part(r, "neck", (28, -50))
    r.draw("front").draw()
    head = [[23, -58], [30, -70], [42, -76], [54, -73], [63, -64], [76, -57], [80, -52], [78, -47], [62, -42],
            [44, -40], [30, -45]]
    part(r, "head", (32, -54)).poly(head, "$fur")
    _, hdark = chord_split(head, (34, -38), (82, -55), least=4)
    if hdark:
        r.poly(hdark, "$fur.shade", **NONE)
    r.poly([[75, -56], [79.5, -54], [78.5, -49.5], [74, -51]], "$nose", **NONE)
    r.line([[61, -45.5], [66, -43.8], [71, -45.5]], "$line", 2.8)
    r.draw("front")
    r.poly(sym([[0, -78], [11, -76], [19, -67], [20, -56], [14, -47], [7, -42], [0, -40]]), "$fur")
    r.poly(sym([[0, -53], [8, -51], [9, -45], [4, -42.5], [0, -42]]), "$belly", **NONE)
    r.poly([[-3.5, -53], [3.5, -53], [3, -48.5], [-3, -48.5]], "$nose", **NONE)
    r.line([[-4.5, -45], [0, -44], [4.5, -45]], "$line", 2.8)
    r.draw()
    eyes(r, 52, -63, (-8, 8), -63, lambda r_, x, y: D._eye_plain(r_, x, y, 38),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 38))
    part(r, "ear_l", (30, -72)).poly(facets(31, -80, 9, 10, 8, 22.5), "$fur.shade")
    r.draw("front").poly(facets(17, -76, 10, 10.5, 8, 22.5), "$fur")
    r.poly(facets(17.5, -75.5, 5.5, 6, 8, 22.5), "$inner", **NONE).draw()
    part(r, "ear_r", (38, -72)).poly(facets(40, -79, 10, 11, 8, 22.5), "$fur")
    r.poly(facets(41, -78, 6, 6.5, 8, 22.5), "$inner", **NONE)
    r.draw("front").poly(facets(-17, -76, 10, 10.5, 8, 22.5), "$fur")
    r.poly(facets(-17.5, -75.5, 5.5, 6, 8, 22.5), "$inner", **NONE).draw()
    pts = [(-56, -34), (-80, -22), (-108, -20), (-128, -32)]
    w = [10, 8, 5.8, 3.6]
    fpts = [(16, -20), (32, -12), (44, -16), (50, -30)]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).poly(seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=3), "$tail")
        r.draw("front").poly(seg(fpts[i], fpts[i + 1], w[i] * 0.85, w[i + 1] * 0.85, ext=3), "$tail").draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 20 + dx, -34 + dx
        fxf = 12 if far else -12
        part(r, f"arm_upper_{s}", (fx, -40)).poly(seg((fx, -44), (fx, -28), 12, 10, ext=4), fill)
        r.draw("front").poly(seg((fxf, -36), (fxf, -26), 10.5, 10, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -28)).poly(seg((fx, -28), (fx + 1, -8), 10, 8.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -26), (fxf, -8), 10, 9, ext=3), "$fur").draw()
        part(r, f"hand_{s}", (fx + 1, -8)).poly([[fx - 4, 0], [fx - 3.5, -9], [fx + 5, -9], [fx + 9, -3],
                                                 [fx + 9, 0]], paw)
        r.draw("front").poly([[fxf - 6, 0], [fxf - 5.5, -8], [fxf + 5.5, -8], [fxf + 6, 0]], "$paw").draw()
        hfx = 24 if far else -24
        thigh = [[hx + 14, -60], [hx + 12, -42], [hx + 6, -28], [hx - 6, -28], [hx - 16, -40], [hx - 17, -54]]
        part(r, f"leg_upper_{s}", (hx, -46)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -38), (hfx, -26), 11, 10, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -28)).poly(seg((hx, -30), (hx + 1, -8), 10, 8.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -26), (hfx, -8), 10, 9, ext=3), "$fur.shade").draw()
        part(r, f"foot_{s}", (hx + 1, -8)).poly([[hx - 5, 0], [hx - 4.5, -9], [hx + 8, -9], [hx + 14, -3],
                                                 [hx + 14, 0]], paw)
        r.draw("front").poly([[hfx - 6, 0], [hfx - 5.5, -8], [hfx + 5.5, -8], [hfx + 6, 0]], "$paw.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


# ── professional: real rat contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[-64, -30], [-70, -44], [-64, -58], [-48, -68], [-24, -72], [0, -69], [16, -61], [18, -24],
            [-22, -18], [-50, -21]]
    chest = [[-6, -66], [14, -63], [32, -57], [44, -48], [48, -37], [42, -25], [28, -19], [-6, -19]]
    part(r, "hips", (-28, -44)).poly(hips, "$fur", smooth=True)
    r.poly([[-62, -27], [-50, -21], [-22, -18], [12, -19], [12, -26], [-22, -26], [-48, -28], [-64, -34]],
           "$fur.shade", smooth=True, **NONE)
    r.ellipse(-34, -64, 14, 2.6, "$fur.light", rotate=-10, **NONE)
    r.draw("front")
    barrel = [[-18, -60], [18, -60], [26, -50], [28, -37], [22, -24], [-22, -24], [-28, -37], [-26, -50]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[28, -39], [22, -24], [8, -24], [20, -31], [26, -41]], "$fur.shade", smooth=True, **NONE).draw()
    part(r, "chest", (18, -40)).poly(chest, "$fur", smooth=True)
    r.draw("front")
    r.poly(sym([[0, -48], [10, -46], [12, -35], [8, -26], [0, -25]]), "$belly", smooth=True).draw()
    part(r, "neck", (36, -48))
    r.draw("front").draw()
    head = [[36, -57], [44, -64], [56, -67], [68, -65], [80, -58], [92, -51], [97, -46], [95, -42], [82, -38.5],
            [64, -37.5], [48, -40], [38, -47]]
    part(r, "head", (42, -52)).poly(head, "$fur", smooth=True)
    r.poly([[48, -40], [64, -37.5], [82, -38.5], [90, -41], [78, -42], [60, -42]], "$fur.shade", smooth=True,
           **NONE)
    r.ellipse(57, -62.5, 7, 1.8, "$fur.light", rotate=-14, **NONE)
    r.ellipse(94.5, -45.5, 3.2, 2.6, "$nose", **NONE)
    r.line([[92, -40.5], [87, -39.4], [82, -40.2]], "$line", 1.6)
    r.draw("front")
    r.poly(sym([[0, -76], [11, -74], [18, -66], [20, -56], [15, -47], [8, -41], [0, -39]]), "$fur", smooth=True)
    r.poly(sym([[0, -52], [6, -51], [8, -46], [4, -42], [0, -41.5]]), "$belly", smooth=True)
    r.ellipse(-5, -71, 6, 1.6, "$fur.light", rotate=-10, **NONE)
    r.ellipse(0, -52, 3, 2.4, "$nose", **NONE)
    r.line([[-3.5, -44.5], [0, -43.6], [3.5, -44.5]], "$line", 1.6)
    r.draw()
    eyes(r, 70, -57, (-8, 8), -61, _eye_pro,
         lambda r_, x, y: D._blink(2)(r_, x, y, 34))
    part(r, "ear_l", (48, -64)).ellipse(47, -72, 8, 9.5, "$fur.shade", rotate=-12)
    r.draw("front").ellipse(18, -75, 9, 10, "$fur", rotate=14)
    r.ellipse(18.5, -74.5, 5.5, 6.5, "$inner", rotate=14, smooth=True).draw()
    part(r, "ear_r", (54, -64)).ellipse(55, -72, 9, 10.5, "$fur", rotate=-12)
    r.ellipse(56, -71, 5.8, 7, "$inner", rotate=-12)
    r.draw("front").ellipse(-18, -75, 9, 10, "$fur", rotate=-14)
    r.ellipse(-18.5, -74.5, 5.5, 6.5, "$inner", rotate=-14).draw()
    pts = [(-64, -34), (-92, -17), (-126, -12), (-152, -22)]
    w = [8, 6, 4.2, 2.4]
    fpts = [(16, -24), (32, -14), (44, -18), (50, -32)]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).poly(seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=3), "$tail", smooth=True)
        r.draw("front").poly(seg(fpts[i], fpts[i + 1], w[i] * 0.8, w[i + 1] * 0.8, ext=3), "$tail",
                             smooth=True).draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 30 + dx, -34 + dx
        fxf = 11 if far else -11
        part(r, f"arm_upper_{s}", (fx, -38))
        r.poly([[fx - 8, -42], [fx + 7, -42], [fx + 4, -18], [fx - 3, -18]], fill, smooth=True)
        r.draw("front").poly(seg((fxf, -34), (fxf, -18), 8.5, 7, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -19)).poly(seg((fx, -20), (fx + 1, -6), 6.5, 5.2, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -18), (fxf, -6), 7, 6, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -6)).poly([[fx - 2.5, 0], [fx - 2.5, -7], [fx + 4, -7], [fx + 9, -2.5],
                                                 [fx + 9, 0]], paw, smooth=True)
        r.draw("front").poly([[fxf - 4.5, 0], [fxf - 4, -6.5], [fxf + 4, -6.5], [fxf + 4.5, 0]], "$paw",
                             smooth=True).draw()
        hfx = 22 if far else -22
        thigh = [[hx + 20, -58], [hx + 16, -36], [hx + 6, -20], [hx - 8, -18], [hx - 20, -30], [hx - 22, -48]]
        part(r, f"leg_upper_{s}", (hx, -42)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -32), (hfx, -18), 8, 7, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 3, -20)).poly(seg((hx - 3, -21), (hx - 6, -6), 7, 5.4, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -18), (hfx, -6), 7, 6, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx - 6, -6)).poly([[hx - 10, 0], [hx - 9.5, -7], [hx + 5, -6], [hx + 13, -2.5],
                                                 [hx + 13, 0]], paw, smooth=True)
        r.draw("front").poly([[hfx - 4.5, 0], [hfx - 4, -6.5], [hfx + 4, -6.5], [hfx + 4.5, 0]], "$paw.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


COLOURS = {
    "rounded": {"fur": "#b8763f", "belly": "#fff3dc", "inner": "#ff8fa3", "nose": "#ff6f8a", "paw": "#ff8fa3",
                "tail": "#f2a0ac", "eye": "#2b2118", "line": "#4a2a12"},
    "simple": {"fur": "#bb7f48", "belly": "#fff3dc", "inner": "#ff8fa3", "nose": "#ff6f8a", "paw": "#ff9fb0",
               "tail": "#eea4ae", "eye": "#2b2118", "line": "#6b4422"},
    "professional": {"fur": "#8f6a4c", "belly": "#e9ddc8", "inner": "#d9989c", "nose": "#c96a78", "paw": "#e3a7aa",
                     "tail": "#cf9a9a", "eye": "#262b33", "line": "#3d2b1e"},
}
VARIANTS = {
    "rounded": {"grey": {"fur": "#9aa3ad", "line": "#2e333b"}, "black": {"fur": "#5b6270", "line": "#22262d"},
                "white": {"fur": "#f4f1ea", "line": "#4a4f5a"}},
    "simple": {"grey": {"fur": "#9aa3ad", "line": "#50575f"}, "black": {"fur": "#5b6270", "line": "#2f343c"},
               "white": {"fur": "#f4f1ea", "line": "#5a5f68"}},
    "professional": {"grey": {"fur": "#8e9298", "line": "#3c3f44"}, "black": {"fur": "#555b66", "line": "#24272c"},
                     "white": {"fur": "#f2efe8", "line": "#55585e"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _size(r) -> dict:
    """size_cm from the drawing: REAL_H tall, w / d at the drawn side / front ratios (cartoon styles squash)."""
    x0, y0, x1, y1 = bounds(r.shapes())
    fr = []
    for p in r.data["parts"]:
        sw = (p.get("swaps") or {}).get("front")
        fr += (sw or {}).get("shapes") or []
    fx0, fy0, fx1, fy1 = bounds(fr)
    h = y1 - y0
    return {"h": REAL_H, "w": round(REAL_H * (x1 - x0) / h, 1), "d": round(REAL_H * (fx1 - fx0) / (fy1 - fy0), 1)}


def _build_body(style: str) -> Rig:
    """One style of the rat: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Rat", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r = DRAW[style](r)
    r.asset(size_cm=_size(r))
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} brown rat with small round ears, a long blunt snout with a pink "
                             "nose and a long thick pink tail, side view facing right; front view; walks, trots, "
                             "blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "rat"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"rat-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
