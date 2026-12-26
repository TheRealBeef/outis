#!/usr/bin/env python3
"""The turtle in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/hamster.py / elephant.py (quadruped template, body plan heavy: slow, straight-legged, no flight, so
the elephant / bear gaits retarget). Only the skeleton (part ids, parents, z), joint names and metadata are
shared; every style builds its own bodies.

    python scripts/dev/assets/items/turtle.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/turtle.py --style simple --save  # check, and save when the self-check is clear

A land turtle on all fours: a high domed green shell with lighter scute plates (on hips, the root), a pale yellow
rim, a yellow-green head on a short neck coming out under the shell front, four stumpy straight legs, a small
pointed tail. The shell sits in FRONT of the neck, head and legs (z), so state "hide" pulls the head and legs in.
Front view: the dome behind, the head under the shell's front rim, forelegs splayed at the sides, hind feet
peeking out wider. Colour variant brown = a tortoise-brown shell.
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

from outis_anim import Rig, chord_split, even, fillet, in_px  # noqa: E402

META = dict(id="turtle", name="turtle", emoji="1F422", group="animals_nature", subgroup="animal-reptile",
            tags=["turtle", "tortoise", "animal", "reptile", "shell", "slow"], kind="creature",
            template="quadruped", plan="heavy", drawn="side", main="shell", tier=1)

SKELETON = {
    "hips": (None, 10), "rim": ("hips", 9), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 5), "eye_r": ("head", 7),
    "ear_l": ("head", 3), "ear_r": ("head", 6), "tail_1": ("hips", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 3), "arm_lower_r": ("arm_upper_r", 3.2), "hand_r": ("arm_lower_r", 3.4),
    "leg_upper_r": ("hips", 3), "leg_lower_r": ("leg_upper_r", 3.2), "foot_r": ("leg_lower_r", 3.4),
}
FRONT_Z = {"leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14}
NONE = {"stroke": "none"}
EXTRA = {"rim"}
LIMBS = [f"{a}_{s}" for a in ("arm_upper", "arm_lower", "hand", "leg_upper", "leg_lower", "foot") for s in "lr"]


def part(r, pid, joint, z=None):
    parent, z0 = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=None if pid in EXTRA else pid,
                  z=z0 if z is None else z)


def front_view(r):
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_Z[p["id"]]} if p["id"] in FRONT_Z else {})}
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


def dome(cx, base, rx, h, n=24):
    """The upper half of an ellipse standing on y = base (left to right over the top)."""
    return [[cx - rx * math.cos(math.pi * i / n), base - h * math.sin(math.pi * i / n)] for i in range(n + 1)]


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
    for pid in ("ear_l", "ear_r"):
        part(r, pid, (ex - 6, ey - 8))


def states(r, k):
    """out = as drawn; hide = head pulled in behind the shell (z below it), legs tucked (empty drawings), the
    shell settling onto its rim. k: (neck dx, neck dy, front neck dy, side drop, front drop)."""
    ndx, ndy, fdy, drop, fdrop = k
    for pid in LIMBS + ["neck"]:
        r._cur = next(p for p in r.data["parts"] if p["id"] == pid)
        r.draw("tucked").draw()
        r.draw("tucked@front").draw()
    out = {pid: {"swap": "plain"} for pid in LIMBS}
    tuck = {pid: {"swap": "tucked"} for pid in LIMBS}
    ftuck = {pid: {"swap": "tucked@front"} for pid in LIMBS}
    r.state("out", {"hips": {"y": 0}, "neck": {"x": 0, "y": 0, "swap": "plain"}, **out})
    r.state("hide", {"hips": {"y": in_px(drop)}, "neck": {"x": in_px(ndx), "y": in_px(ndy), "swap": "tucked"}, **tuck})
    r.state("out@front", {"hips": {"y": 0}, "neck": {"x": 0, "y": 0, "swap": "plain"}, **out})
    r.state("hide@front", {"hips": {"y": in_px(fdrop)}, "neck": {"x": 0, "y": in_px(fdy), "swap": "tucked@front"}, **ftuck})
    return r


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD

    def soft(pts, rad=8):
        return even(fillet(pts, rad), 3)
    part(r, "rim", (-8, -30)).capsule((-56, -30), (42, -30), 7.5, 7.5, "$belly")
    r.draw("front").capsule((-45, -48), (45, -48), 6.5, 6.5, "$belly").draw()
    part(r, "hips", (-8, -36)).poly(soft(dome(-8, -31, 52, 53)), "$shell", smooth=True)
    r.ellipse(-8, -60, 15, 12, "$scute", **NONE)
    r.ellipse(-36, -49, 10, 11, "$scute", rotate=20, **NONE)
    r.ellipse(20, -49, 10, 11, "$scute", rotate=-20, **NONE)
    r.draw("front").poly(soft(dome(0, -49, 50, 36)), "$shell", smooth=True)
    r.ellipse(0, -68, 14, 9, "$scute", **NONE)
    r.ellipse(-30, -60, 9, 8, "$scute", **NONE).ellipse(30, -60, 9, 8, "$scute", **NONE).draw()
    part(r, "tail_1", (-54, -30)).capsule((-54, -30), (-68, -23), 6, 3, "$skin")
    r.draw("front").draw()
    part(r, "chest", (24, -34)).ellipse(26, -34, 14, 10, "$skin")
    r.draw("front").draw()
    part(r, "neck", (36, -36)).capsule((32, -32), (56, -52), 9.5, 8.5, "$skin")
    r.draw("front").draw()
    part(r, "head", (54, -50)).circle(63, -58, 17, "$skin")
    r.ellipse(77, -53, 9.5, 8, "$skin")
    r.line([[85, -49], [79, -47], [72, -48.5]], "$line", 2.6)
    r.draw("front").circle(0, -31, 17, "$skin")
    r.line([[-7, -21], [0, -19], [7, -21]], "$line", 2.6).draw()
    eyes(r, 67, -63, (-7, 7), -34, lambda r_, x, y: RD.eye(r_, x, y, 3.8, 4.9),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$skin.shade" if far else "$skin"
        fx, hx = 30 + dx, -34 + dx
        fxf = 30 if far else -30
        hfx = 46 if far else -46
        part(r, f"arm_upper_{s}", (fx, -32)).capsule((fx, -34), (fx + 1, -21), 9, 8.5, fill)
        r.draw("front").capsule((fxf, -46), (fxf * 1.17, -21), 8.5, 8, "$skin").draw()
        part(r, f"arm_lower_{s}", (fx + 1, -21)).capsule((fx + 1, -21), (fx + 2, -7), 8.5, 8, fill)
        r.draw("front").capsule((fxf * 1.17, -21), (fxf * 1.33, -7), 8, 7.5, "$skin").draw()
        part(r, f"hand_{s}", (fx + 2, -7)).ellipse(fx + 5, -5.5, 11.5, 5.5, fill)
        r.draw("front").ellipse(fxf * 1.33, -5.5, 10, 5.5, "$skin").draw()
        part(r, f"leg_upper_{s}", (hx, -32)).capsule((hx, -34), (hx - 1, -21), 9.5, 9, fill)
        r.draw("front").capsule((hfx, -44), (hfx, -21), 8, 7.5, "$skin.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 1, -21)).capsule((hx - 1, -21), (hx - 1, -7), 9, 8.5, fill)
        r.draw("front").capsule((hfx, -21), (hfx, -7), 7.5, 7, "$skin.shade").draw()
        part(r, f"foot_{s}", (hx - 1, -7)).ellipse(hx + 2, -5.5, 12, 5.5, fill)
        r.draw("front").ellipse(hfx, -5.5, 9.5, 5.5, "$skin.shade").draw()
    front_view(r)
    return states(r, (-46, 8, -30, 22.5, 41.5))


# ── simple: straight-sided faceted blocks, tapered quad legs, flat feet, one chord shade ───

def draw_simple(r):
    import dog as D

    def chorded(pts, a, b, fill):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=4)
        if dark:
            r.poly(dark, f"{fill}.shade", **NONE)
    shell = [[-60, -31], [-56, -50], [-44, -68], [-24, -81], [2, -83], [24, -74], [38, -57], [44, -31]]
    part(r, "rim", (-8, -30)).poly([[-63, -36], [47, -36], [50, -27], [46, -23], [-61, -23], [-65, -28]],
                                   "$belly")
    r.draw("front").poly(sym([[0, -54], [47, -54], [49, -47], [45, -42], [0, -42]]), "$belly").draw()
    part(r, "hips", (-8, -36))
    chorded(shell, (-20, -26), (52, -66), "$shell")
    r.poly(facets(-10, -60, 13, 12, 6, 30), "$scute", **NONE)
    r.poly(facets(-36, -50, 9, 10, 6, 30), "$scute", **NONE)
    r.poly(facets(16, -52, 9, 10, 6, 30), "$scute", **NONE)
    r.draw("front")
    fshell = sym([[0, -84], [26, -80], [44, -70], [52, -52]])
    chorded(fshell, (-10, -40), (60, -78), "$shell")
    r.poly(facets(0, -70, 12, 8, 6, 0), "$scute", **NONE)
    r.poly(facets(-30, -62, 8, 7, 6, 0), "$scute", **NONE).poly(facets(30, -62, 8, 7, 6, 0), "$scute", **NONE)
    r.draw()
    part(r, "tail_1", (-58, -30)).poly(seg((-56, -31), (-71, -24), 10, 2, ext=3), "$skin")
    r.draw("front").draw()
    part(r, "chest", (24, -34)).poly(facets(26, -34, 14, 10, 8, 22.5), "$skin")
    r.draw("front").draw()
    part(r, "neck", (36, -36)).poly(seg((32, -32), (54, -52), 17, 15, ext=3), "$skin")
    r.draw("front").draw()
    head = [[46, -64], [52, -73], [63, -77], [74, -72], [80, -63], [88, -58], [88, -50], [80, -45], [64, -42],
            [50, -46]]
    part(r, "head", (54, -50))
    chorded(head, (54, -40), (92, -62), "$skin")
    r.line([[86, -50], [79, -48.5], [72, -49.5]], "$line", 2.4)
    r.draw("front")
    chorded(facets(0, -31, 17, 16, 10, 18), (-12, -12), (22, -36), "$skin")
    r.line([[-7, -21], [0, -19.5], [7, -21]], "$line", 2.4).draw()
    eyes(r, 68, -63, (-7, 7), -34, lambda r_, x, y: D._eye_plain(r_, x, y, 40),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 40))
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$skin.shade" if far else "$skin"
        fx, hx = 30 + dx, -34 + dx
        fxf = 34 if far else -34
        hfx = 50 if far else -50
        part(r, f"arm_upper_{s}", (fx, -32)).poly(seg((fx, -36), (fx + 1, -21), 17, 15, ext=2), fill)
        r.draw("front").poly(seg((fxf, -46), (fxf * 1.17, -21), 16, 14, ext=2), "$skin").draw()
        part(r, f"arm_lower_{s}", (fx + 1, -21)).poly(seg((fx + 1, -21), (fx + 2, -8), 15, 13, ext=3), fill)
        r.draw("front").poly(seg((fxf * 1.17, -21), (fxf * 1.33, -8), 14, 13, ext=3), "$skin").draw()
        part(r, f"hand_{s}", (fx + 2, -8)).poly([[fx - 6, 0], [fx - 6, -9], [fx + 9, -9], [fx + 14, -3],
                                                 [fx + 14, 0]], fill)
        r.draw("front").poly([[fxf * 1.33 - 9, 0], [fxf * 1.33 - 8, -9], [fxf * 1.33 + 8, -9],
                              [fxf * 1.33 + 9, 0]], "$skin").draw()
        part(r, f"leg_upper_{s}", (hx, -32)).poly(seg((hx, -36), (hx - 1, -21), 18, 16, ext=2), fill)
        r.draw("front").poly(seg((hfx, -44), (hfx, -21), 14, 13, ext=2), "$skin.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 1, -21)).poly(seg((hx - 1, -21), (hx - 1, -8), 16, 14, ext=3), fill)
        r.draw("front").poly(seg((hfx, -21), (hfx, -8), 13, 12, ext=3), "$skin.shade").draw()
        part(r, f"foot_{s}", (hx - 1, -8)).poly([[hx - 9, 0], [hx - 9, -9], [hx + 7, -9], [hx + 12, -3],
                                                 [hx + 12, 0]], fill)
        r.draw("front").poly([[hfx - 8, 0], [hfx - 7, -9], [hfx + 7, -9], [hfx + 8, 0]], "$skin.shade").draw()
    front_view(r)
    return states(r, (-46, 8, -30, 23, 42))


# ── professional: a real turtle contour, thin ink, colour edges (scute plates), one shade + gloss ───

def draw_professional(r):
    import dog as D
    shell = [[-64, -30], [-61, -44], [-50, -61], [-32, -73], [-8, -78], [16, -74], [34, -62], [45, -46], [48, -30]]
    part(r, "rim", (-8, -30)).poly([[-66, -35], [49, -35], [51, -28], [46, -24], [-62, -24], [-68, -29]],
                                   "$belly", smooth=True)
    r.draw("front").poly(sym([[0, -51], [48, -51], [49, -45], [45, -41], [0, -42]]), "$belly", smooth=True).draw()
    part(r, "hips", (-8, -36)).poly(shell, "$shell", smooth=True)
    r.poly([[-63, -33], [47, -33], [44, -38], [20, -40], [-10, -41], [-40, -40], [-60, -38]], "$shell.shade",
           smooth=True, **NONE)
    for pl in ([[-24, -66], [-8, -72], [8, -67], [8, -52], [-8, -47], [-24, -52]],
               [[-52, -48], [-42, -64], [-29, -63], [-28, -50], [-38, -42], [-52, -42]],
               [[13, -64], [28, -58], [38, -46], [32, -42], [14, -47]]):
        r.poly(pl, "$scute", smooth=True)
    r.ellipse(-30, -66, 11, 2.4, "$shell.light", rotate=-30, **NONE)
    r.draw("front")
    fshell = sym([[0, -78], [22, -76], [40, -68], [50, -55], [52, -48]])
    r.poly(fshell, "$shell", smooth=True)
    r.poly(sym([[0, -60], [12, -60], [12, -70], [0, -74]]), "$scute", smooth=True)
    r.poly([[18, -60], [34, -56], [42, -62], [30, -70], [18, -71]], "$scute", smooth=True)
    r.poly([[-18, -60], [-34, -56], [-42, -62], [-30, -70], [-18, -71]], "$scute", smooth=True)
    r.ellipse(-22, -72, 9, 2, "$shell.light", rotate=-12, **NONE)
    r.draw()
    part(r, "tail_1", (-60, -30)).poly(seg((-58, -31), (-72, -25), 8, 1.5, ext=3), "$skin", smooth=True)
    r.draw("front").draw()
    part(r, "chest", (24, -34)).ellipse(26, -34, 13, 9, "$skin")
    r.draw("front").draw()
    part(r, "neck", (36, -36)).poly(seg((32, -32), (56, -48), 13, 11, ext=3), "$skin", smooth=True)
    r.draw("front").draw()
    head = [[50, -54], [56, -61], [66, -64], [76, -61], [82, -55], [84, -49], [78, -45], [64, -43], [52, -46]]
    part(r, "head", (54, -48)).poly(head, "$skin", smooth=True)
    r.poly([[58, -45], [66, -47.5], [77, -46.5], [76, -44.5], [64, -43.2]], "$skin.shade", smooth=True, **NONE)
    r.ellipse(64, -60.5, 5, 1.3, "$skin.light", rotate=-8, **NONE)
    r.line([[83, -48.5], [77, -47.5], [70, -48]], "$line", 1.5)
    r.draw("front")
    fh = sym([[0, -50], [10, -49], [14, -41], [13, -31], [8, -23], [0, -21]])
    r.poly(fh, "$skin", smooth=True)
    r.ellipse(-4, -44, 4, 1.2, "$skin.light", rotate=-10, **NONE)
    r.line([[-5, -26], [0, -25], [5, -26]], "$line", 1.5).draw()
    eyes(r, 71, -55.5, (-6, 6), -37, lambda r_, x, y: D._eye_oval(r_, x, y, 30),
         lambda r_, x, y: D._blink(1.6)(r_, x, y, 26))
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$skin.shade" if far else "$skin"
        fx, hx = 30 + dx, -36 + dx
        fxf = 34 if far else -34
        hfx = 49 if far else -49
        part(r, f"arm_upper_{s}", (fx, -32)).poly(seg((fx - 1, -36), (fx + 1, -20), 14, 12, ext=2), fill,
                                                 smooth=True)
        r.draw("front").poly(seg((fxf, -46), (fxf * 1.16, -20), 12, 10.5, ext=2), "$skin", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx + 1, -20)).poly(seg((fx + 1, -20), (fx + 2, -6), 11.5, 10, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((fxf * 1.16, -20), (fxf * 1.3, -6), 10.5, 9.5, ext=3), "$skin",
                             smooth=True).draw()
        part(r, f"hand_{s}", (fx + 2, -6)).poly([[fx - 4, 0], [fx - 4, -6], [fx + 7, -7], [fx + 11, -2.5],
                                                 [fx + 11, 0]], fill, smooth=True)
        r.draw("front").poly([[fxf * 1.3 - 7, 0], [fxf * 1.3 - 6, -6.5], [fxf * 1.3 + 6, -6.5],
                              [fxf * 1.3 + 7, 0]], "$skin", smooth=True).draw()
        part(r, f"leg_upper_{s}", (hx, -32)).poly(seg((hx + 1, -36), (hx - 1, -20), 16, 13, ext=2), fill,
                                                 smooth=True)
        r.draw("front").poly(seg((hfx, -44), (hfx, -20), 11, 10, ext=2), "$skin.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 1, -20)).poly(seg((hx - 1, -20), (hx - 1, -6), 12.5, 11, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -20), (hfx, -6), 10, 9, ext=3), "$skin.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx - 1, -6)).poly([[hx - 8, 0], [hx - 8, -6.5], [hx + 5, -7], [hx + 9, -2.5],
                                                 [hx + 9, 0]], fill, smooth=True)
        r.draw("front").poly([[hfx - 6.5, 0], [hfx - 6, -6.5], [hfx + 6, -6.5], [hfx + 6.5, 0]], "$skin.shade",
                             smooth=True).draw()
    front_view(r)
    return states(r, (-46, 6, -30, 24, 41))


COLOURS = {
    "rounded": {"shell": "#3fae55", "scute": "#8fdc78", "skin": "#b9dc52", "belly": "#ffe27a", "eye": "#2b2118",
                "line": "#163f1d"},
    "simple": {"shell": "#4cb85e", "scute": "#8fdc7a", "skin": "#bcd95c", "belly": "#ffe58a", "eye": "#2b2118",
               "line": "#2e6b38"},
    "professional": {"shell": "#4e9a58", "scute": "#74b25f", "skin": "#a9bd6a", "belly": "#e8dc9a",
                     "eye": "#262b33", "line": "#1f3f24"},
}
VARIANTS = {
    "rounded": {"brown": {"shell": "#b0703a", "scute": "#e0a860", "skin": "#c9a86a", "line": "#4a2a12"}},
    "simple": {"brown": {"shell": "#b67a42", "scute": "#e2ad66", "skin": "#cdb070", "line": "#6b4422"}},
    "professional": {"brown": {"shell": "#975f3c", "scute": "#b98250", "skin": "#b4a070", "line": "#3c2616"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 15, "w": 28, "d": 20}, "simple": {"h": 15, "w": 28, "d": 20},
        "professional": {"h": 15, "w": 30, "d": 22}}


def _build_body(style: str) -> Rig:
    """One style of the turtle: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Turtle", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} green turtle with a high domed shell of lighter plates, a "
                             "yellow-green head on a short neck and four stumpy legs, side view facing right; front "
                             "view; walks slowly, blinks, talks; state hide pulls the head and legs into the shell.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "turtle"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"turtle-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
