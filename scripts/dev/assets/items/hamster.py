#!/usr/bin/env python3
"""The hamster in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/mouse.py (same bones: the rodents share the paw-plan quadruped skeleton so motions retarget). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies.

    python scripts/dev/assets/items/hamster.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/hamster.py --style simple --save  # check, and save when the self-check is clear

Golden hamster on all fours (body plan paw): a round ball body, a big head with no neck, puffy white cheek pouches,
small round ears with pink insides, a pink nose and paws, a tiny stub tail (tail_1 only). Front view: the head over
the round chest, white cheeks either side of the muzzle, short forelegs apart, hind paws peeking out wider.
Colour variants recolour the whole coat (golden = as drawn, grey, white, brown).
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

META = dict(id="hamster", name="hamster", emoji="1F439", group="animals_nature", subgroup="animal-mammal",
            tags=["hamster", "animal", "mammal", "rodent", "pet"], kind="creature", template="quadruped",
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
FTAIL = [(0, -40), (0, -44)]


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
    part(r, "hips", (-12, -40)).ellipse(-12, -42, 32, 27, "$fur")
    r.draw("front").ellipse(0, -38, 18, 22, "$fur").draw()
    part(r, "chest", (14, -40)).ellipse(14, -38, 24, 23, "$fur")
    r.ellipse(20, -28, 13, 9, "$belly", rotate=-10, **NONE)
    r.draw("front").ellipse(0, -35, 17, 18, "$fur").ellipse(0, -31, 10, 10, "$belly", **NONE).draw()
    part(r, "neck", (30, -50))
    r.draw("front").draw()
    part(r, "head", (32, -54)).ellipse(38, -60, 21, 20, "$fur")
    r.ellipse(54, -53, 11, 9.5, "$fur", rotate=12)
    r.ellipse(46, -50, 11, 7.5, "$belly", rotate=-8, **NONE)
    r.ellipse(63, -56, 4, 3.4, "$nose", **NONE)
    r.draw("front")
    r.ellipse(0, -60, 21, 20, "$fur")
    r.ellipse(-10, -49, 9.5, 7.5, "$belly", **NONE).ellipse(10, -49, 9.5, 7.5, "$belly", **NONE)
    r.ellipse(0, -51, 6, 5, "$belly", **NONE)
    r.ellipse(0, -54, 3.8, 3.2, "$nose", **NONE)
    r.draw()
    eyes(r, 47, -64, (-9, 9), -62, lambda r_, x, y: RD.eye(r_, x, y, 3.8, 4.9),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))
    part(r, "ear_l", (24, -74)).circle(23, -80, 8, "$fur.shade")
    r.draw("front").circle(19, -79, 8.5, "$fur").circle(19.5, -79, 4.6, "$inner", **NONE).draw()
    part(r, "ear_r", (32, -74)).circle(32, -79, 8.5, "$fur").circle(32.5, -79, 4.6, "$inner", **NONE)
    r.draw("front").circle(-19, -79, 8.5, "$fur").circle(-19.5, -79, 4.6, "$inner", **NONE).draw()
    part(r, "tail_1", (-40, -44)).capsule((-40, -44), (-46, -48), 5, 4, "$fur.shade")
    r.draw("front").capsule(FTAIL[0], FTAIL[1], 4, 3.5, "$fur.shade").draw()
    RD.quad_legs(r, fx=18, hx=-20, top_f=-30, top_h=-38, X=0, limb=6, low="$fur", paw="$paw", knee=-21,
                 thigh=(15, 13), front_sep=10, hind_sep=23)
    r.data["merge_outline"] = ["leg_upper_r"]
    fz = dict(RD.QUAD_FRONT_Z)
    fz.update({"ear_l": 3, "ear_r": 3, "tail_1": -14})
    return front_view(r, fz, FTAIL)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat pink paws, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[-46, -26], [-51, -42], [-45, -58], [-29, -68], [-9, -70], [9, -64], [12, -22], [-22, -18],
            [-40, -20]]
    chest = [[-4, -64], [14, -62], [28, -54], [34, -42], [32, -30], [22, -21], [-4, -19]]
    _, dark = chord_split(hips, (-56, -24), (16, -40), least=4)
    part(r, "hips", (-20, -42)).poly(hips, "$fur")
    if dark:
        r.poly(dark, "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-12, -60], [12, -60], [18, -52], [20, -38], [17, -22], [-17, -22], [-20, -38], [-18, -52]]
    r.poly(barrel, "$fur")
    _, fdark = chord_split(barrel, (-10, -18), (32, -44), least=4)
    if fdark:
        r.poly(fdark, "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (16, -42)).poly(chest, "$fur")
    r.draw("front")
    r.poly(sym([[0, -46], [9, -44], [11, -37], [6, -31], [0, -30]]), "$belly", **NONE).draw()
    part(r, "neck", (28, -52))
    r.draw("front").draw()
    head = [[20, -60], [24, -72], [34, -80], [48, -80], [57, -73], [62, -63], [68, -57], [66, -50], [56, -44],
            [42, -41], [28, -45]]
    part(r, "head", (30, -54)).poly(head, "$fur")
    _, hdark = chord_split(head, (24, -42), (70, -60), least=4)
    if hdark:
        r.poly(hdark, "$fur.shade", **NONE)
    r.poly([[36, -50], [46, -55], [58, -53], [60, -48], [52, -45], [40, -45]], "$belly", **NONE)
    r.poly([[63, -59], [67, -58], [67, -54], [63, -55]], "$nose", **NONE)
    r.draw("front")
    fh = sym([[0, -81], [11, -79], [19, -72], [21, -62], [19, -51], [11, -43], [0, -41]])
    r.poly(fh, "$fur")
    r.poly(facets(-10, -50, 8, 6.5, 8, 22.5), "$belly", **NONE).poly(facets(10, -50, 8, 6.5, 8, 22.5), "$belly",
                                                                    **NONE)
    r.poly(sym([[0, -55], [5, -54], [6, -49], [3, -46], [0, -45.5]]), "$belly", **NONE)
    r.poly([[-3.5, -56], [3.5, -56], [3, -52], [-3, -52]], "$nose", **NONE)
    r.draw()
    eyes(r, 49, -65, (-9, 9), -63, lambda r_, x, y: D._eye_plain(r_, x, y, 38),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 38))
    part(r, "ear_l", (26, -76)).poly(facets(25, -82, 7.5, 8, 8, 22.5), "$fur.shade")
    r.draw("front").poly(facets(19, -81, 8, 8.5, 8, 22.5), "$fur")
    r.poly(facets(19.5, -81, 4.3, 4.6, 8, 22.5), "$inner", **NONE).draw()
    part(r, "ear_r", (33, -76)).poly(facets(33, -82, 8, 8.5, 8, 22.5), "$fur")
    r.poly(facets(33.5, -82, 4.3, 4.6, 8, 22.5), "$inner", **NONE)
    r.draw("front").poly(facets(-19, -81, 8, 8.5, 8, 22.5), "$fur")
    r.poly(facets(-19.5, -81, 4.3, 4.6, 8, 22.5), "$inner", **NONE).draw()
    part(r, "tail_1", (-45, -44)).poly(seg((-45, -44), (-54, -47), 8, 5, ext=3), "$fur.shade")
    r.draw("front").poly(seg(FTAIL[0], FTAIL[1], 7, 5, ext=2), "$fur.shade").draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 20 + dx, -26 + dx
        fxf = 12 if far else -12
        part(r, f"arm_upper_{s}", (fx, -38)).poly(seg((fx, -42), (fx, -26), 12, 10, ext=4), fill)
        r.draw("front").poly(seg((fxf, -34), (fxf, -24), 10.5, 10, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -26)).poly(seg((fx, -26), (fx + 1, -8), 10, 8.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -24), (fxf, -8), 10, 9, ext=3), "$fur").draw()
        part(r, f"hand_{s}", (fx + 1, -8)).poly([[fx - 4, 0], [fx - 3.5, -9], [fx + 5, -9], [fx + 9, -3],
                                                 [fx + 9, 0]], paw)
        r.draw("front").poly([[fxf - 6, 0], [fxf - 5.5, -8], [fxf + 5.5, -8], [fxf + 6, 0]], "$paw").draw()
        hfx = 26 if far else -26
        thigh = [[hx + 14, -58], [hx + 12, -40], [hx + 6, -26], [hx - 6, -26], [hx - 16, -38], [hx - 17, -52]]
        part(r, f"leg_upper_{s}", (hx, -44)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -30), (hfx, -22), 11, 10, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -26)).poly(seg((hx, -28), (hx + 1, -8), 10, 8.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -22), (hfx, -8), 10, 9, ext=3), "$fur.shade").draw()
        part(r, f"foot_{s}", (hx + 1, -8)).poly([[hx - 5, 0], [hx - 4.5, -9], [hx + 8, -9], [hx + 14, -3],
                                                 [hx + 14, 0]], paw)
        r.draw("front").poly([[hfx - 6, 0], [hfx - 5.5, -8], [hfx + 5.5, -8], [hfx + 6, 0]], "$paw.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=FTAIL)


# ── professional: real hamster contour, thin ink, colour edges, one shade + gloss ───

def sqy(pts, k=0.86, y0=-60.0):
    return [[x, y0 + (y - y0) * k] for x, y in pts]


def draw_professional(r):
    import dog as D
    hips = [[-50, -26], [-56, -42], [-50, -58], [-34, -68], [-12, -72], [8, -68], [18, -58], [20, -20],
            [-16, -15], [-40, -17]]
    chest = [[-4, -66], [16, -62], [32, -54], [40, -42], [38, -28], [26, -18], [-4, -16]]
    part(r, "hips", (-20, -42)).poly(hips, "$fur", smooth=True)
    r.poly([[-49, -23], [-40, -17], [-16, -15], [14, -17], [14, -23], [-16, -22], [-38, -24], [-52, -31]],
           "$fur.shade", smooth=True, **NONE)
    r.ellipse(-26, -64, 12, 2.6, "$fur.light", rotate=-14, **NONE)
    r.draw("front")
    barrel = [[-13, -60], [13, -60], [18, -50], [20, -36], [17, -22], [-17, -22], [-20, -36], [-18, -50]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[20, -38], [17, -22], [6, -22], [15, -30], [18, -40]], "$fur.shade", smooth=True, **NONE).draw()
    part(r, "chest", (18, -40)).poly(chest, "$fur", smooth=True)
    r.draw("front")
    r.poly(sym([[0, -48], [12, -46], [15, -34], [9, -24], [0, -23]]), "$belly", smooth=True).draw()
    part(r, "neck", (32, -50))
    r.draw("front").draw()
    head = [[26, -60], [32, -70], [42, -76], [54, -76], [63, -69], [68, -60], [74, -55], [72, -50], [62, -45],
            [48, -42], [34, -44], [27, -51]]
    head = sqy(head)
    part(r, "head", (34, -54)).poly(head, "$fur", smooth=True)
    r.poly(sqy([[40, -50], [52, -54], [64, -52], [63, -48], [52, -45.5], [41, -46]]), "$belly", smooth=True)
    r.ellipse(46, -72, 6, 1.6, "$fur.light", rotate=-12, **NONE)
    r.ellipse(72.5, -55.2, 2.6, 2.2, "$nose", **NONE)
    r.draw("front")
    fh = sym([[0, -78], [11, -76], [19, -68], [21, -58], [17, -49], [9, -43], [0, -41]])
    r.poly(fh, "$fur", smooth=True)
    r.poly(sym([[0, -55], [6, -55], [15, -54], [17, -48], [11, -44], [0, -43]]), "$belly", smooth=True)
    r.ellipse(-6, -72, 5, 1.5, "$fur.light", rotate=-10, **NONE)
    r.ellipse(0, -54, 2.6, 2.1, "$nose", **NONE)
    r.draw()
    eyes(r, 57, -62, (-8, 8), -63, lambda r_, x, y: D._eye_oval(r_, x, y, 38),
         lambda r_, x, y: D._blink(2)(r_, x, y, 34))
    part(r, "ear_l", (40, -70)).ellipse(39, -76, 6, 7, "$fur.shade", rotate=-12)
    r.draw("front").ellipse(16, -77, 6.5, 7, "$fur", rotate=14)
    r.ellipse(16.3, -76.8, 3.8, 4.3, "$inner", rotate=14, smooth=True).draw()
    part(r, "ear_r", (46, -70)).ellipse(46, -76, 6.5, 7.5, "$fur", rotate=-12)
    r.ellipse(46.4, -75.6, 3.8, 4.6, "$inner", rotate=-12)
    r.draw("front").ellipse(-16, -77, 6.5, 7, "$fur", rotate=-14)
    r.ellipse(-16.3, -76.8, 3.8, 4.3, "$inner", rotate=-14).draw()
    part(r, "tail_1", (-52, -40)).poly(seg((-52, -40), (-59, -42), 6, 3.6, ext=3), "$fur", smooth=True)
    r.draw("front").poly(seg(FTAIL[0], FTAIL[1], 6, 4, ext=2), "$fur", smooth=True).draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 26 + dx, -28 + dx
        fxf = 11 if far else -11
        part(r, f"arm_upper_{s}", (fx, -36))
        r.poly([[fx - 8, -40], [fx + 7, -40], [fx + 4, -18], [fx - 3, -18]], fill, smooth=True)
        r.draw("front").poly(seg((fxf, -32), (fxf, -18), 8.5, 7, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -19)).poly(seg((fx, -20), (fx + 1, -6), 6.5, 5.2, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -18), (fxf, -6), 7, 6, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -6)).poly([[fx - 2.5, 0], [fx - 2.5, -7], [fx + 4, -7], [fx + 8, -2.5],
                                                 [fx + 8, 0]], paw, smooth=True)
        r.draw("front").poly([[fxf - 4.5, 0], [fxf - 4, -6.5], [fxf + 4, -6.5], [fxf + 4.5, 0]], "$paw",
                             smooth=True).draw()
        hfx = 24 if far else -24
        thigh = [[hx + 20, -56], [hx + 16, -34], [hx + 6, -18], [hx - 8, -16], [hx - 20, -28], [hx - 22, -46]]
        part(r, f"leg_upper_{s}", (hx, -40)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -26), (hfx, -16), 8, 7, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 3, -19)).poly(seg((hx - 3, -20), (hx - 5, -6), 7, 5.4, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -18), (hfx, -6), 7, 6, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx - 5, -6)).poly([[hx - 9, 0], [hx - 8.5, -7], [hx + 3, -6], [hx + 9, -2.5],
                                                 [hx + 9, 0]], paw, smooth=True)
        r.draw("front").poly([[hfx - 4.5, 0], [hfx - 4, -6.5], [hfx + 4, -6.5], [hfx + 4.5, 0]], "$paw.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=FTAIL)


COLOURS = {
    "rounded": {"fur": "#f0a040", "belly": "#fff3dc", "inner": "#ff8fa3", "nose": "#ff6f8a", "paw": "#ff9fb0",
                "eye": "#2b2118", "line": "#5a3410"},
    "simple": {"fur": "#eda24c", "belly": "#fff3dc", "inner": "#ff8fa3", "nose": "#ff6f8a", "paw": "#ff9fb0",
               "eye": "#2b2118", "line": "#8a5420"},
    "professional": {"fur": "#d9934f", "belly": "#f8efdc", "inner": "#e9a3a8", "nose": "#c96a78", "paw": "#e9a3a8",
                     "eye": "#262b33", "line": "#5a3820"},
}
VARIANTS = {
    "rounded": {"grey": {"fur": "#9aa3ad", "line": "#2e333b"}, "white": {"fur": "#f4f1ea", "line": "#4a4f5a"},
                "brown": {"fur": "#b07a4a", "line": "#4a2a12"}},
    "simple": {"grey": {"fur": "#9aa3ad", "line": "#50575f"}, "white": {"fur": "#f4f1ea", "line": "#5a5f68"},
               "brown": {"fur": "#b98552", "line": "#6b4422"}},
    "professional": {"grey": {"fur": "#9b9ea3", "line": "#45484d"}, "white": {"fur": "#f2efe8", "line": "#55585e"},
                     "brown": {"fur": "#9a6b45", "line": "#4a2e18"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 7, "w": 9.5, "d": 6}, "simple": {"h": 7, "w": 9.5, "d": 6},
        "professional": {"h": 7, "w": 11, "d": 6}}


def _build_body(style: str) -> Rig:
    """One style of the hamster: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Hamster", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} golden hamster with a round body, puffy white cheeks, small "
                             "round ears and a pink nose, side view facing right; front view; walks, trots, blinks, "
                             "talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "hamster"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"hamster-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
