#!/usr/bin/env python3
"""The koala in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/hamster.py (same bones: the paw-plan quadruped skeleton, so motions retarget). Only the skeleton (part
ids, parents, z), joint names and metadata are shared; every style builds its own bodies.

    python scripts/dev/assets/items/koala.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/koala.py --style simple --save  # check, and save when the self-check is clear

Koala on all fours (body plan paw): a stocky grey body with a round rump, a big round head, big round fluffy ears
with white fluff inside (the signature, out to the sides in the front view), a big dark spoon nose, a white chin and
chest, short sturdy legs with dark paws, no real tail (a tiny stub, tail_1 only).
Colour variants recolour the whole coat (grey = as drawn, brown).
Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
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

META = dict(id="koala", name="koala", emoji="1F428", group="animals_nature", subgroup="animal-mammal",
            tags=["koala", "animal", "mammal", "marsupial", "australia"], kind="creature", template="quadruped",
            plan="paw", drawn="side", main="fur", tier=1)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", -4),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "ear_l": 3, "ear_r": 3}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}
TAIL = ("tail_1",)
FTAIL = [(0, -56), (0, -60)]


def part(r, pid, joint, z=None):
    parent, z0 = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z0 if z is None else z)


def front_view(r, z=None, fpts=None):
    """fpts: the front tail's joints (the stub pivots where the front view draws it)."""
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


def tufts(cx, cy, rx, ry, n=7, depth=0.12, a0=0.0, a1=360.0, step=4):
    """A fluffy ear rim: an ellipse whose rim swells into n soft tufts between a0 and a1 (degrees)."""
    pts = []
    k = max(12, int(360 / step))
    for i in range(k):
        t = 360 * i / k
        inside = a0 <= t <= a1 if a0 <= a1 else (t >= a0 or t <= a1)
        span = (a1 - a0) % 360 or 360
        u = ((t - a0) % 360) / span
        f = 1 + depth * abs(math.sin(math.pi * n * u)) if inside else 1.0
        pts.append([cx + rx * f * math.cos(math.radians(t)), cy + ry * f * math.sin(math.radians(t))])
    return pts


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
    part(r, "hips", (-20, -56)).ellipse(-22, -60, 38, 29, "$fur")
    r.draw("front").ellipse(0, -52, 30, 27, "$fur").draw()
    part(r, "chest", (16, -56)).ellipse(16, -58, 27, 27, "$fur")
    r.ellipse(27, -46, 12, 11, "$belly", rotate=-20, **NONE)
    r.draw("front").ellipse(0, -50, 26, 25, "$fur").ellipse(0, -44, 14, 14, "$belly", **NONE).draw()
    part(r, "neck", (34, -70))
    r.draw("front").draw()
    part(r, "head", (36, -74)).circle(46, -88, 25, "$fur")
    r.ellipse(50, -71, 8, 4.5, "$belly", rotate=-10, **NONE)
    r.ellipse(61, -82, 7, 10, "$nose", rotate=-8, **NONE)
    r.draw("front")
    r.circle(0, -86, 26, "$fur")
    r.ellipse(0, -66, 11, 6, "$belly", **NONE)
    r.ellipse(0, -78, 8, 11, "$nose", **NONE)
    r.draw()
    eyes(r, 48, -94, (-12, 12), -90, lambda r_, x, y: RD.eye(r_, x, y, 3.6, 4.6),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.6))
    part(r, "ear_l", (28, -104)).circle(24, -112, 15, "$fur.shade")
    r.draw("front").circle(26, -108, 16, "$fur").circle(27.5, -107, 10, "$inner", **NONE).draw()
    part(r, "ear_r", (34, -102)).circle(32, -108, 16, "$fur").circle(30.5, -107, 10, "$inner", **NONE)
    r.draw("front").circle(-26, -108, 16, "$fur").circle(-27.5, -107, 10, "$inner", **NONE).draw()
    part(r, "tail_1", (-56, -64)).capsule((-56, -64), (-62, -66), 5, 4, "$fur.shade")
    r.draw("front").capsule(FTAIL[0], FTAIL[1], 4, 3.5, "$fur.shade").draw()
    RD.quad_legs(r, fx=20, hx=-26, top_f=-44, top_h=-54, X=0, limb=8, low="$fur", paw="$paw", knee=-30,
                 thigh=(19, 17), front_sep=16, hind_sep=24)
    r.data["merge_outline"] = ["leg_upper_r"]
    fz = dict(RD.QUAD_FRONT_Z)
    fz.update({"ear_l": 3, "ear_r": 3, "tail_1": -14})
    return front_view(r, fz, FTAIL)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat dark paws, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[-56, -36], [-62, -56], [-55, -76], [-38, -88], [-16, -90], [6, -84], [12, -32], [-28, -27],
            [-48, -29]]
    chest = [[-6, -84], [16, -82], [32, -74], [40, -60], [38, -44], [28, -33], [-6, -30]]
    _, dark = chord_split(hips, (-66, -34), (16, -52), least=4)
    part(r, "hips", (-24, -56)).poly(hips, "$fur")
    if dark:
        r.poly(dark, "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-18, -78], [18, -78], [30, -68], [33, -50], [27, -30], [-27, -30], [-33, -50], [-30, -68]]
    r.poly(barrel, "$fur")
    _, fdark = chord_split(barrel, (-10, -24), (36, -56), least=4)
    if fdark:
        r.poly(fdark, "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (16, -56)).poly(chest, "$fur")
    r.poly([[22, -64], [33, -62], [37, -52], [33, -42], [25, -40], [21, -50]], "$belly", **NONE)
    r.draw("front")
    r.poly(sym([[0, -62], [9, -60], [12, -52], [9, -44], [0, -40]]), "$belly", **NONE).draw()
    part(r, "neck", (34, -70))
    r.draw("front").draw()
    head = facets(46, -88, 25, 24, 12, 15)
    part(r, "head", (36, -74)).poly(head, "$fur")
    _, hdark = chord_split(head, (28, -62), (74, -84), least=4)
    if hdark:
        r.poly(hdark, "$fur.shade", **NONE)
    r.poly([[44, -72], [54, -74], [60, -70], [53, -67], [46, -68]], "$belly", **NONE)
    r.poly([[56, -92], [64, -92], [67, -84], [66, -74], [60, -72], [55, -76], [54, -86]], "$nose", **NONE)
    r.draw("front")
    fh = facets(0, -86, 26, 25, 12, 15)
    r.poly(fh, "$fur")
    _, fhd = chord_split(fh, (-14, -58), (30, -82), least=4)
    if fhd:
        r.poly(fhd, "$fur.shade", **NONE)
    r.poly(sym([[0, -70], [8, -69], [11, -65], [6, -62], [0, -61.5]]), "$belly", **NONE)
    r.poly(sym([[0, -90], [6, -89], [9, -82], [8, -74], [4, -71], [0, -71]]), "$nose", **NONE)
    r.draw()
    eyes(r, 49, -95, (-12, 12), -90, lambda r_, x, y: D._eye_plain(r_, x, y, 48),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 48))
    part(r, "ear_l", (28, -104)).poly(facets(24, -112, 15, 15, 10, 18), "$fur.shade")
    r.draw("front").poly(facets(26, -108, 16, 16, 10, 18), "$fur")
    r.poly(facets(27.5, -107, 9.5, 9.5, 10, 18), "$inner", **NONE).draw()
    part(r, "ear_r", (34, -102)).poly(facets(32, -108, 16, 16, 10, 18), "$fur")
    r.poly(facets(30.5, -107, 9.5, 9.5, 10, 18), "$inner", **NONE)
    r.draw("front").poly(facets(-26, -108, 16, 16, 10, 18), "$fur")
    r.poly(facets(-27.5, -107, 9.5, 9.5, 10, 18), "$inner", **NONE).draw()
    part(r, "tail_1", (-58, -62)).poly(seg((-58, -62), (-66, -64), 8, 5, ext=3), "$fur.shade")
    r.draw("front").poly(seg(FTAIL[0], FTAIL[1], 7, 5, ext=2), "$fur.shade").draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 22 + dx, -30 + dx
        fxf = 13 if far else -13
        part(r, f"arm_upper_{s}", (fx, -46)).poly(seg((fx, -52), (fx, -30), 15, 12, ext=4), fill)
        r.draw("front").poly(seg((fxf, -44), (fxf, -30), 12, 11.5, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -30)).poly(seg((fx, -30), (fx + 1, -9), 12, 10, ext=3), fill)
        r.draw("front").poly(seg((fxf, -30), (fxf, -9), 11.5, 10.5, ext=3), "$fur").draw()
        part(r, f"hand_{s}", (fx + 1, -9)).poly([[fx - 5, 0], [fx - 4.5, -10], [fx + 6, -10], [fx + 10, -3],
                                                 [fx + 10, 0]], paw)
        r.draw("front").poly([[fxf - 7, 0], [fxf - 6.5, -9], [fxf + 6.5, -9], [fxf + 7, 0]], "$paw").draw()
        hfx = 26 if far else -26
        thigh = [[hx + 16, -72], [hx + 14, -50], [hx + 7, -32], [hx - 7, -32], [hx - 18, -46], [hx - 19, -64]]
        part(r, f"leg_upper_{s}", (hx, -54)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -44), (hfx, -30), 12, 11, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -32)).poly(seg((hx, -34), (hx + 1, -9), 12, 10, ext=3), fill)
        r.draw("front").poly(seg((hfx, -30), (hfx, -9), 11, 10, ext=3), "$fur.shade").draw()
        part(r, f"foot_{s}", (hx + 1, -9)).poly([[hx - 6, 0], [hx - 5.5, -10], [hx + 8, -10], [hx + 14, -3],
                                                 [hx + 14, 0]], paw)
        r.draw("front").poly([[hfx - 7, 0], [hfx - 6.5, -9], [hfx + 6.5, -9], [hfx + 7, 0]], "$paw.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=FTAIL)


# ── professional: real koala contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[-62, -38], [-68, -54], [-62, -72], [-44, -84], [-20, -88], [2, -84], [14, -72], [16, -30],
            [-24, -26], [-50, -28]]
    chest = [[-6, -80], [16, -78], [32, -70], [40, -56], [38, -40], [28, -30], [-6, -27]]
    part(r, "hips", (-26, -56)).poly(hips, "$fur", smooth=True)
    r.poly([[-61, -34], [-50, -28], [-24, -26], [12, -28], [12, -34], [-24, -33], [-48, -35], [-64, -42]],
           "$fur.shade", smooth=True, **NONE)
    r.ellipse(-30, -82, 14, 3, "$fur.light", rotate=-10, **NONE)
    r.draw("front")
    barrel = [[-20, -76], [20, -76], [29, -64], [30, -48], [22, -32], [-22, -32], [-30, -48], [-29, -64]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[30, -50], [22, -32], [10, -32], [22, -40], [28, -52]], "$fur.shade", smooth=True, **NONE).draw()
    part(r, "chest", (18, -54)).poly(chest, "$fur", smooth=True)
    r.poly([[16, -56], [32, -62], [39, -50], [35, -38], [26, -31], [16, -34]], "$belly", smooth=True)
    r.draw("front")
    r.poly(sym([[0, -60], [6, -59], [8, -52], [5, -45], [0, -43]]), "$belly", smooth=True).draw()
    part(r, "neck", (34, -66))
    r.draw("front").draw()
    head = [[26, -78], [30, -92], [40, -102], [54, -104], [66, -98], [72, -88], [73, -76], [68, -66], [56, -60],
            [42, -60], [30, -66]]
    part(r, "head", (36, -70)).poly(head, "$fur", smooth=True)
    r.poly([[64, -90], [70, -89], [74, -82], [74, -74], [70, -70], [65, -72], [62, -80]], "$nose", smooth=True,
           **NONE)
    r.ellipse(46, -100, 7, 1.8, "$fur.light", rotate=-12, **NONE)
    r.draw("front")
    fh = sym([[0, -104], [14, -102], [23, -94], [25, -82], [22, -70], [13, -61], [0, -59]])
    r.poly(fh, "$fur", smooth=True)
    r.poly(sym([[0, -90], [4.5, -89], [7, -82], [6.5, -74], [3, -71], [0, -71]]), "$nose", smooth=True, **NONE)
    r.ellipse(-8, -99, 6, 1.6, "$fur.light", rotate=-10, **NONE)
    r.draw()
    eyes(r, 58, -88, (-11, 11), -86, lambda r_, x, y: D._eye_oval(r_, x, y, 44),
         lambda r_, x, y: D._blink(2)(r_, x, y, 40))
    part(r, "ear_l", (34, -98)).poly(tufts(30, -104, 13, 12, 6, 0.1, 120, 330), "$fur.shade", smooth=True)
    r.draw("front").poly(tufts(25, -98, 13, 12, 6, 0.1, 210, 60), "$fur", smooth=True)
    r.poly(tufts(26.5, -97, 8, 7.5, 5, 0.12, 0, 359), "$inner", smooth=True).draw()
    part(r, "ear_r", (40, -98)).poly(tufts(38, -102, 13.5, 12.5, 6, 0.1, 120, 330), "$fur", smooth=True)
    r.poly(tufts(36.5, -101, 8, 7.5, 5, 0.12, 0, 359), "$inner", smooth=True)
    r.draw("front").poly(tufts(-25, -98, 13, 12, 6, 0.1, 120, 330), "$fur", smooth=True)
    r.poly(tufts(-26.5, -97, 8, 7.5, 5, 0.12, 0, 359), "$inner", smooth=True).draw()
    part(r, "tail_1", (-64, -58)).poly(seg((-64, -58), (-70, -60), 6, 3.6, ext=3), "$fur", smooth=True)
    r.draw("front").poly(seg(FTAIL[0], FTAIL[1], 6, 4, ext=2), "$fur", smooth=True).draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 24 + dx, -34 + dx
        fxf = 14 if far else -14
        part(r, f"arm_upper_{s}", (fx, -46))
        r.poly([[fx - 10, -52], [fx + 9, -52], [fx + 5, -26], [fx - 4, -26]], fill, smooth=True)
        r.draw("front").poly(seg((fxf, -42), (fxf, -26), 9.5, 8.5, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -27)).poly(seg((fx, -28), (fx + 1, -7), 9, 7.5, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -26), (fxf, -7), 8.5, 7.5, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -7)).poly([[fx - 3.5, 0], [fx - 3.5, -8], [fx + 5, -8], [fx + 10, -3],
                                                 [fx + 10, 0]], paw, smooth=True)
        r.draw("front").poly([[fxf - 5.5, 0], [fxf - 5, -7.5], [fxf + 5, -7.5], [fxf + 5.5, 0]], "$paw",
                             smooth=True).draw()
        hfx = 24 if far else -24
        thigh = [[hx + 24, -72], [hx + 20, -44], [hx + 8, -26], [hx - 10, -24], [hx - 24, -38], [hx - 26, -60]]
        part(r, f"leg_upper_{s}", (hx, -52)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -42), (hfx, -26), 10, 9, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 3, -27)).poly(seg((hx - 3, -28), (hx - 5, -7), 9, 7, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -26), (hfx, -7), 9, 8, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx - 5, -7)).poly([[hx - 10, 0], [hx - 9.5, -8], [hx + 4, -7], [hx + 11, -3],
                                                 [hx + 11, 0]], paw, smooth=True)
        r.draw("front").poly([[hfx - 5.5, 0], [hfx - 5, -7.5], [hfx + 5, -7.5], [hfx + 5.5, 0]], "$paw.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=FTAIL)


COLOURS = {
    "rounded": {"fur": "#9aa3ad", "belly": "#fff3dc", "inner": "#fff3dc", "nose": "#3a3e46", "paw": "#6b717b",
                "eye": "#2b2118", "line": "#2e333b"},
    "simple": {"fur": "#9aa3ad", "belly": "#fff3dc", "inner": "#fff3dc", "nose": "#3a3e46", "paw": "#6b717b",
               "eye": "#2b2118", "line": "#50575f"},
    "professional": {"fur": "#9b9ea3", "belly": "#f4f1ea", "inner": "#e2e0da", "nose": "#2f3237", "paw": "#72767c",
                     "eye": "#262b33", "line": "#45484d"},
}
VARIANTS = {
    "rounded": {"brown": {"fur": "#a88a6e", "line": "#3e2e20"}},
    "simple": {"brown": {"fur": "#a88a6e", "line": "#5e4a38"}},
    "professional": {"brown": {"fur": "#9c8670", "line": "#4a3c2e"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 45, "w": 52, "d": 30}, "simple": {"h": 45, "w": 52, "d": 30},
        "professional": {"h": 45, "w": 56, "d": 30}}


def _build_body(style: str) -> Rig:
    """One style of the koala: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Koala", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} grey koala on all fours with a stocky body, big round fluffy "
                             "ears, a big dark nose and a white chin and chest, side view facing right; front view; "
                             "walks, trots, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "koala"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"koala-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
