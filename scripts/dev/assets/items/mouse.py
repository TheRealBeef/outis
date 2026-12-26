#!/usr/bin/env python3
"""The mouse in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/cow.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/mouse.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/mouse.py --style simple --save  # check, and save when the self-check is clear

House mouse on all fours: high round rump tapering to a pointed snout with a pink nose, big round ears with
pink insides, small pink paws, a long thin pink tail in four pieces (tail_1..tail_4) sweeping back and
curling up. Front view: the head over the chest, the two big ears out to the sides, forelegs apart, hind
paws peeking out wider, the tail curling out to one side. Colour variants recolour the whole coat (grey = as
drawn, brown, white). Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z >
0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="mouse", name="mouse", emoji="1F401", group="animals_nature", subgroup="animal-mammal",
            tags=["mouse", "animal", "mammal", "rodent", "pet", "mice"], kind="creature", template="quadruped",
            plan="paw", drawn="side", main="fur", tier=1)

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
    """fpts: the front tail's joints (the tail pivots where the front view draws it, not at the side joints: the
    idle tail swing about a side joint threw the front tail up beside the ear)."""
    z = FRONT_Z if z is None else z
    fj = {pid: {"joint_x": fpts[i][0], "joint_y": fpts[i][1]} for i, pid in enumerate(TAIL)} if fpts else {}
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": z[p["id"]]} if p["id"] in z else {}), **fj.get(p["id"], {})}
    return r.view("front", pose)


def mirror(pts, cx=0.0):
    return [[2 * cx - x, y] for x, y in pts]


def sym(half, cx=0.0):
    """A symmetric outline from its right half (top to bottom, x >= cx)."""
    return [[x, y] for x, y in half] + [[2 * cx - x, y] for x, y in reversed(half)]


def sh(pts, dx=0.0, dy=0.0):
    return [[x + dx, y + dy] for x, y in pts]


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


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-12, -42)).ellipse(-14, -43, 31, 22, "$fur")
    r.draw("front").ellipse(0, -40, 25, 21, "$fur").draw()
    part(r, "chest", (14, -40)).ellipse(14, -40, 21, 19, "$fur")
    r.draw("front").ellipse(0, -36, 20, 18, "$fur").ellipse(0, -31, 12, 12, "$belly", **NONE).draw()
    part(r, "neck", (30, -50))
    r.draw("front").draw()
    part(r, "head", (34, -56)).ellipse(42, -64, 21, 20, "$fur")
    r.ellipse(59, -57, 14, 9.5, "$fur", rotate=14)
    r.ellipse(70, -55, 4.6, 4, "$nose", **NONE)
    r.line([[58, -50], [62, -48], [66, -50]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -62, 22, 20, "$fur")
    r.ellipse(0, -51, 10, 8, "$fur").ellipse(0, -51, 10, 8, "$belly", **NONE)
    r.ellipse(0, -55, 4.6, 3.8, "$nose", **NONE)
    r.line([[-4, -47.5], [0, -46], [4, -47.5]], "$line", 2.6)
    r.draw()
    eyes(r, 50, -68, (-9, 9), -66, lambda r_, x, y: RD.eye(r_, x, y, 4.2, 5.4),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 4.2))
    part(r, "ear_l", (24, -78)).circle(21, -89, 15, "$fur.shade")
    r.draw("front").circle(21, -82, 15.5, "$fur").circle(21.5, -81.5, 9.5, "$inner", **NONE).draw()
    part(r, "ear_r", (34, -78)).circle(33, -88, 16, "$fur").circle(34, -87, 10, "$inner", **NONE)
    r.draw("front").circle(-21, -82, 15.5, "$fur").circle(-21.5, -81.5, 9.5, "$inner", **NONE).draw()
    pts = [(-40, -38), (-58, -30), (-80, -33), (-88, -56)]
    rad = [4.6, 3.9, 3.2, 2.4]
    fpts = [(14, -22), (32, -14), (44, -22), (48, -36)]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).capsule(pts[i], pts[i + 1], rad[i], rad[i + 1], "$tail")
        r.draw("front").capsule(fpts[i], fpts[i + 1], rad[i], rad[i + 1], "$tail").draw()
    RD.quad_legs(r, fx=16, hx=-20, top_f=-34, top_h=-42, X=0, limb=6, low="$fur", paw="$paw", knee=-27,
                 thigh=(15, 14), front_sep=12, hind_sep=21)
    r.data["merge_outline"] = ["leg_upper_r"]
    fz = dict(RD.QUAD_FRONT_Z)
    fz.update({"ear_l": 3, "ear_r": 3, "tail_1": -14, "tail_2": -14, "tail_3": -14})
    return front_view(r, fz, fpts)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat pink paws, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[-52, -30], [-55, -44], [-47, -58], [-31, -66], [-11, -67], [8, -61], [10, -25], [-24, -22],
            [-44, -24]]
    chest = [[-6, -63], [12, -60], [26, -53], [34, -43], [32, -32], [22, -25], [-6, -24]]
    lit, dark = chord_split(hips, (-60, -26), (14, -44), least=4)
    part(r, "hips", (-22, -44)).poly(hips, "$fur")
    if dark:
        r.poly(dark, "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-14, -60], [14, -60], [24, -52], [27, -38], [22, -24], [-22, -24], [-27, -38], [-24, -52]]
    r.poly(barrel, "$fur")
    _, fdark = chord_split(barrel, (-10, -20), (30, -46), least=4)
    if fdark:
        r.poly(fdark, "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (16, -42)).poly(chest, "$fur")
    _, cdark = chord_split(chest, (6, -22), (40, -40), least=4)
    if cdark:
        r.poly(cdark, "$fur.shade", **NONE)
    r.draw("front")
    bib = sym([[0, -50], [9, -48], [11, -36], [6, -27], [0, -26]])
    r.poly(bib, "$belly", **NONE).draw()
    part(r, "neck", (28, -52))
    r.draw("front").draw()
    head = [[23, -60], [30, -75], [44, -82], [56, -77], [64, -66], [74, -58], [73, -51], [60, -45], [44, -42],
            [30, -46]]
    part(r, "head", (32, -56)).poly(head, "$fur")
    _, hdark = chord_split(head, (34, -40), (78, -56), least=4)
    if hdark:
        r.poly(hdark, "$fur.shade", **NONE)
    r.poly([[69, -59], [74, -57.5], [73, -52], [68, -54]], "$nose", **NONE)
    r.line([[59, -49], [63, -47.5], [67, -49]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -84], [12, -82], [21, -72], [22, -60], [15, -50], [7, -44], [0, -42]])
    r.poly(fh, "$fur")
    r.poly(sym([[0, -56], [8, -54], [9, -48], [4, -45], [0, -44.5]]), "$belly", **NONE)
    r.poly([[-3.5, -56], [3.5, -56], [3, -51.5], [-3, -51.5]], "$nose", **NONE)
    r.line([[-4, -47.5], [0, -46.5], [4, -47.5]], "$line", 2.4)
    r.draw()
    eyes(r, 52, -66, (-9, 9), -66, lambda r_, x, y: D._eye_plain(r_, x, y, 40),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 40))
    part(r, "ear_l", (24, -78)).poly(facets(22, -90, 14, 15, 8, 22.5), "$fur.shade")
    r.draw("front").poly(facets(22, -84, 14.5, 15, 8, 22.5), "$fur")
    r.poly(facets(22.5, -83.5, 8.5, 9, 8, 22.5), "$inner", **NONE).draw()
    part(r, "ear_r", (34, -78)).poly(facets(34, -89, 15, 16, 8, 22.5), "$fur")
    r.poly(facets(35, -88, 9, 10, 8, 22.5), "$inner", **NONE)
    r.draw("front").poly(facets(-22, -84, 14.5, 15, 8, 22.5), "$fur")
    r.poly(facets(-22.5, -83.5, 8.5, 9, 8, 22.5), "$inner", **NONE).draw()
    pts = [(-50, -36), (-68, -27), (-90, -30), (-98, -52)]
    w = [7.5, 6.0, 4.6, 3.2]
    fpts = [(16, -22), (32, -14), (42, -22), (46, -36)]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).poly(seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=3), "$tail")
        r.draw("front").poly(seg(fpts[i], fpts[i + 1], w[i], w[i + 1], ext=3), "$tail").draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 20 + dx, -30 + dx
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


# ── professional: real mouse contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[-58, -30], [-63, -44], [-57, -58], [-42, -68], [-20, -71], [2, -68], [16, -60], [18, -24],
            [-20, -18], [-46, -21]]
    chest = [[-6, -66], [14, -64], [32, -58], [44, -50], [49, -38], [44, -26], [28, -19], [-6, -19]]
    part(r, "hips", (-24, -44)).poly(hips, "$fur", smooth=True)
    r.poly([[-56, -27], [-46, -21], [-20, -18], [12, -19], [12, -26], [-20, -26], [-44, -28], [-58, -34]],
           "$fur.shade", smooth=True, **NONE)
    r.ellipse(-30, -63, 13, 2.6, "$fur.light", rotate=-10, **NONE)
    r.draw("front")
    barrel = [[-18, -62], [18, -62], [26, -52], [28, -38], [22, -24], [-22, -24], [-28, -38], [-26, -52]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[28, -40], [22, -24], [8, -24], [20, -32], [26, -42]], "$fur.shade", smooth=True, **NONE).draw()
    part(r, "chest", (18, -40)).poly(chest, "$fur", smooth=True)
    r.draw("front")
    r.poly(sym([[0, -50], [10, -48], [12, -36], [8, -26], [0, -25]]), "$belly", smooth=True).draw()
    part(r, "neck", (36, -50))
    r.draw("front").draw()
    head = [[36, -60], [44, -70], [56, -75], [68, -72], [78, -63], [90, -53], [95, -47], [92, -42], [80, -38],
            [64, -36], [48, -39], [38, -48]]
    part(r, "head", (42, -54)).poly(head, "$fur", smooth=True)
    r.poly([[48, -39], [64, -36], [80, -38], [88, -41], [76, -42], [60, -41]], "$fur.shade", smooth=True, **NONE)
    r.ellipse(57, -69, 7, 1.8, "$fur.light", rotate=-14, **NONE)
    r.ellipse(93, -47, 3.2, 2.6, "$nose", **NONE)
    r.line([[91, -41.5], [86, -40.4], [81, -41.2]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -80], [11, -78], [19, -70], [21, -60], [16, -50], [8, -43], [0, -41]])
    r.poly(fh, "$fur", smooth=True)
    r.poly(sym([[0, -54], [6, -53], [8, -48], [4, -44], [0, -43.5]]), "$belly", smooth=True)
    r.ellipse(-5, -74, 6, 1.6, "$fur.light", rotate=-10, **NONE)
    r.ellipse(0, -54, 3, 2.4, "$nose", **NONE)
    r.line([[-3.5, -46.5], [0, -45.6], [3.5, -46.5]], "$line", 1.6)
    r.draw()
    eyes(r, 70, -60, (-8, 8), -64, lambda r_, x, y: D._eye_oval(r_, x, y, 42),
         lambda r_, x, y: D._blink(2)(r_, x, y, 38))
    part(r, "ear_l", (44, -70)).ellipse(40, -84, 12.5, 14.5, "$fur.shade", rotate=-12)
    r.draw("front").ellipse(21, -82, 13, 14, "$fur", rotate=14)
    r.ellipse(21.5, -81.5, 8.5, 9.5, "$inner", rotate=14, smooth=True).draw()
    part(r, "ear_r", (52, -70)).ellipse(50, -84, 13.5, 15.5, "$fur", rotate=-12)
    r.ellipse(51, -83, 9, 11, "$inner", rotate=-12)
    r.draw("front").ellipse(-21, -82, 13, 14, "$fur", rotate=-14)
    r.ellipse(-21.5, -81.5, 8.5, 9.5, "$inner", rotate=-14).draw()
    pts = [(-58, -34), (-80, -18), (-110, -14), (-130, -30)]
    w = [5.2, 4.0, 2.9, 1.9]
    fpts = [(16, -24), (32, -14), (44, -18), (50, -32)]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).poly(seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=3), "$tail", smooth=True)
        r.draw("front").poly(seg(fpts[i], fpts[i + 1], w[i], w[i + 1], ext=3), "$tail", smooth=True).draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 30 + dx, -30 + dx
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
        part(r, f"foot_{s}", (hx - 6, -6)).poly([[hx - 10, 0], [hx - 9.5, -7], [hx + 4, -6], [hx + 11, -2.5],
                                                 [hx + 11, 0]], paw, smooth=True)
        r.draw("front").poly([[hfx - 4.5, 0], [hfx - 4, -6.5], [hfx + 4, -6.5], [hfx + 4.5, 0]], "$paw.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


COLOURS = {
    "rounded": {"fur": "#9aa3ad", "belly": "#fff3dc", "inner": "#ff8fa3", "nose": "#ff6f8a", "paw": "#ff8fa3",
                "tail": "#ff9fb0", "eye": "#2b2118", "line": "#2e333b"},
    "simple": {"fur": "#9aa3ad", "belly": "#fff3dc", "inner": "#ff8fa3", "nose": "#ff6f8a", "paw": "#ff9fb0",
               "tail": "#ff9fb0", "eye": "#2b2118", "line": "#50575f"},
    "professional": {"fur": "#9b9ea3", "belly": "#f8efdc", "inner": "#e9a3a8", "nose": "#c96a78", "paw": "#e9a3a8",
                     "tail": "#e2a0a6", "eye": "#262b33", "line": "#45484d"},
}
VARIANTS = {
    "rounded": {"brown": {"fur": "#b07a4a", "line": "#4a2a12"}, "white": {"fur": "#f4f1ea", "line": "#4a4f5a"}},
    "simple": {"brown": {"fur": "#b98552", "line": "#6b4422"}, "white": {"fur": "#f4f1ea", "line": "#5a5f68"}},
    "professional": {"brown": {"fur": "#9a6b45", "line": "#4a2e18"}, "white": {"fur": "#f2efe8", "line": "#55585e"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 6, "w": 9, "d": 5}, "simple": {"h": 6, "w": 9.5, "d": 5},
        "professional": {"h": 6, "w": 13, "d": 5}}


def _build_body(style: str) -> Rig:
    """One style of the mouse: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Mouse", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} grey house mouse with big round ears, a pink nose and a long "
                             "pink tail, side view facing right; front view; walks, trots, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "mouse"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"mouse-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
