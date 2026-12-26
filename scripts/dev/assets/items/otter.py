#!/usr/bin/env python3
"""The otter in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/raccoon.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/otter.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/otter.py --style simple --save  # check, and save when the self-check is clear

River otter on all fours: a long, low, sinuous brown body with the back arched, short legs with dark webbed
paws, a small flat round head on a thick neck, tiny round ears, a broad pale muzzle and throat, a dark nose,
and the signature: a thick tail tapering to a point, held low behind (tail_1..tail_3). Front view: the head
over the chest, the pale muzzle and throat, forelegs apart, hind paws peeking out wider, the tail sweeping
out low to one side. Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side
(shade tone, set back).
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

META = dict(id="otter", name="otter", emoji="1F9A6", group="animals_nature", subgroup="animal-mammal",
            tags=["otter", "animal", "mammal", "wild", "river", "water", "swimmer"], kind="creature",
            template="quadruped", plan="paw", drawn="side", main="fur", tier=2)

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
REAL_H = 33


def part(r, pid, joint, z=None):
    parent, z0 = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z0 if z is None else z)


def front_view(r, z=None, fpts=None):
    """fpts: the front tail's joints (the tail pivots where the front view draws it)."""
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


def shade(r, pts, a, b, least=4, smooth=False):
    """simple's one straight chord: the lower-right piece of pts in the shade tone."""
    _, dark = chord_split(pts, a, b, least=least)
    if dark:
        r.poly(dark, "$fur.shade", smooth=smooth, **NONE)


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
    part(r, "hips", (-18, -30)).ellipse(-20, -32, 33, 15.5, "$fur")
    r.draw("front").ellipse(0, -27, 21, 15, "$fur").draw()
    part(r, "chest", (14, -30)).ellipse(16, -31, 24, 14, "$fur")
    r.ellipse(29, -28, 8, 7, "$belly", **NONE)
    r.draw("front").ellipse(0, -27, 19, 14, "$fur").ellipse(0, -24, 10, 9, "$belly", **NONE).draw()
    part(r, "neck", (36, -34))
    r.draw("front").draw()
    part(r, "head", (40, -38)).circle(50, -44, 15, "$fur")
    r.ellipse(61, -38.5, 11, 8.5, "$fur")
    r.ellipse(62, -37.5, 8.5, 6, "$belly", **NONE)
    r.ellipse(50, -33, 9, 4, "$belly", **NONE)
    r.ellipse(67.5, -41.5, 3.4, 2.8, "$nose", **NONE)
    r.line([[67, -36.5], [61, -34.2], [55, -34.8]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -44, 16.5, 14, "$fur")
    r.ellipse(0, -37, 11, 6.5, "$belly", **NONE)
    r.ellipse(0, -40.5, 4, 3, "$nose", **NONE)
    r.line([[-5, -35.5], [0, -34], [5, -35.5]], "$line", 2.6)
    r.draw()
    eyes(r, 53, -49, (-6.5, 6.5), -47, lambda r_, x, y: RD.eye(r_, x, y, 3, 3.8),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3))
    part(r, "ear_l", (38, -54)).circle(38, -56, 5, "$fur.shade")
    r.draw("front").circle(14, -53, 5, "$fur").circle(14, -53, 2.6, "$inner", **NONE).draw()
    part(r, "ear_r", (43, -56)).circle(43, -58, 5.2, "$fur").circle(43, -58, 2.6, "$inner", **NONE)
    r.draw("front").circle(-14, -53, 5, "$fur").circle(-14, -53, 2.6, "$inner", **NONE).draw()
    pts = [(-46, -30), (-68, -24), (-88, -15), (-106, -7)]
    rad = [11, 9.5, 6.5, 3.5]
    fpts = [(16, -20), (30, -17), (42, -11), (52, -5)]
    for i, pid in enumerate(TAIL):
        fill = "$fur.shade" if i == 0 else "$fur"
        part(r, pid, pts[i]).capsule(pts[i], pts[i + 1], rad[i], rad[i + 1], fill)
        r.draw("front").capsule(fpts[i], fpts[i + 1], rad[i] * 0.8, rad[i + 1] * 0.8, "$fur").draw()
    RD.quad_legs(r, fx=20, hx=-26, top_f=-26, top_h=-34, X=0, limb=6, low="$fur", paw="$paw", knee=-16,
                 thigh=(12, 11), front_sep=11, hind_sep=20)
    r.data["merge_outline"] = ["leg_upper_r"]
    fz = dict(RD.QUAD_FRONT_Z)
    fz.update({"ear_l": 3, "ear_r": 3, "tail_1": -14, "tail_2": -14, "tail_3": -14,
               "arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 4, "arm_lower_r": 4, "hand_l": 5, "hand_r": 5})
    return front_view(r, fz, fpts)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat paws, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[-50, -27], [-52, -36], [-44, -44], [-28, -48], [-10, -47], [4, -43], [6, -19], [-20, -17], [-40, -20]]
    chest = [[-16, -45], [12, -43], [26, -40], [36, -34], [37, -25], [30, -19], [-16, -17.5]]
    part(r, "hips", (-18, -30)).poly(hips, "$fur")
    shade(r, hips, (-56, -17), (10, -28))
    r.draw("front")
    barrel = [[-15, -40], [15, -40], [21, -34], [22, -24], [18, -14], [-18, -14], [-22, -24], [-21, -34]]
    r.poly(barrel, "$fur")
    shade(r, barrel, (-10, -8), (26, -30))
    r.draw()
    part(r, "chest", (14, -30)).poly(chest, "$fur")
    shade(r, chest, (0, -13), (42, -28))
    r.poly([[24, -38], [34, -33], [35.5, -24], [29, -18.5], [22, -27]], "$belly", **NONE)
    r.draw("front")
    r.poly(sym([[0, -36], [8, -34], [10, -25], [6, -18], [0, -17]]), "$belly", **NONE).draw()
    part(r, "neck", (32, -36))
    r.draw("front").draw()
    head = [[34, -40], [36, -50], [44, -58], [56, -59], [64, -53], [72, -47], [73, -40], [66, -34], [52, -31],
            [40, -33]]
    part(r, "head", (38, -40)).poly(head, "$fur")
    shade(r, head, (38, -24), (78, -46))
    r.poly([[54, -43], [64, -47], [71.5, -44], [71.5, -40], [65.5, -35], [53, -33.5], [46, -35]], "$belly", **NONE)
    r.poly([[67, -48], [72, -46.5], [72, -42.5], [67, -43.5]], "$nose", **NONE)
    r.line([[69, -37.5], [62, -35.5], [55, -36]], "$line", 2.6)
    r.draw("front")
    fh = sym([[0, -59], [10, -58], [17, -52], [18, -44], [14, -37], [7, -33], [0, -32]])
    r.poly(fh, "$fur")
    shade(r, fh, (-4, -26), (20, -46))
    r.poly(sym([[0, -44], [7, -42], [9.5, -37], [5, -33.5], [0, -33]]), "$belly", **NONE)
    r.poly([[-3.8, -45], [3.8, -45], [3.2, -41], [-3.2, -41]], "$nose", **NONE)
    r.line([[-5, -36.5], [0, -35.2], [5, -36.5]], "$line", 2.6)
    r.draw()
    eyes(r, 54, -50, (-6.5, 6.5), -50, lambda r_, x, y: D._eye_plain(r_, x, y, 30),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 30))
    part(r, "ear_l", (40, -56)).poly(facets(40, -57, 5, 5, 6, 0), "$fur.shade")
    r.draw("front").poly(facets(14, -54, 5, 5.2, 6, 0), "$fur")
    r.poly(facets(14, -53.5, 2.6, 2.8, 6, 0), "$inner", **NONE).draw()
    part(r, "ear_r", (45, -57)).poly(facets(45, -58.5, 5.2, 5.2, 6, 0), "$fur")
    r.poly(facets(45, -58, 2.6, 2.8, 6, 0), "$inner", **NONE)
    r.draw("front").poly(facets(-14, -54, 5, 5.2, 6, 0), "$fur")
    r.poly(facets(-14, -53.5, 2.6, 2.8, 6, 0), "$inner", **NONE).draw()
    pts = [(-48, -30), (-70, -24), (-90, -15), (-108, -7)]
    w = [20, 16, 10, 3]
    fpts = [(16, -20), (30, -17), (42, -11), (52, -5)]
    for i, pid in enumerate(TAIL):
        fill = "$fur.shade" if i == 0 else "$fur"
        part(r, pid, pts[i]).poly(seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=4), fill)
        r.draw("front").poly(seg(fpts[i], fpts[i + 1], w[i] * 0.8, w[i + 1] * 0.8, ext=4), "$fur").draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 20 + dx, -28 + dx
        fxf = 11 if far else -11
        part(r, f"arm_upper_{s}", (fx, -26)).poly(seg((fx, -30), (fx, -16), 11, 9.5, ext=4), fill)
        r.draw("front").poly(seg((fxf, -24), (fxf, -14), 10, 9.5, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -16)).poly(seg((fx, -16), (fx + 1, -7), 9.5, 8.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -14), (fxf, -7), 9.5, 8.5, ext=3), "$fur").draw()
        part(r, f"hand_{s}", (fx + 1, -7)).poly([[fx - 4, 0], [fx - 3.5, -8], [fx + 5, -8], [fx + 9, -3],
                                                 [fx + 9, 0]], paw)
        r.draw("front").poly([[fxf - 6, 0], [fxf - 5.5, -8], [fxf + 5.5, -8], [fxf + 6, 0]], "$paw").draw()
        hfx = 20 if far else -20
        thigh = [[hx + 12, -44], [hx + 10, -30], [hx + 5, -19], [hx - 6, -19], [hx - 13, -28], [hx - 14, -40]]
        part(r, f"leg_upper_{s}", (hx, -34)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -24), (hfx, -16), 10.5, 9.5, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -19)).poly(seg((hx, -21), (hx + 1, -7), 9.5, 8.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -16), (hfx, -7), 9.5, 8.5, ext=3), "$fur.shade").draw()
        part(r, f"foot_{s}", (hx + 1, -7)).poly([[hx - 6, 0], [hx - 5.5, -8], [hx + 8, -8], [hx + 14, -3],
                                                 [hx + 14, 0]], paw)
        r.draw("front").poly([[hfx - 6, 0], [hfx - 5.5, -8], [hfx + 5.5, -8], [hfx + 6, 0]], "$paw.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


def pro_eye(r, x, y):
    """professional small oval eye + catchlight (catchlight above the style's minimum feature)."""
    r.ellipse(x, y, 2.1, 2.7, "$eye", stroke="none").circle(x + 0.6, y - 1, 1.3, "#ffffff", stroke="none")


# ── professional: real otter contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[-52, -24], [-54, -34], [-46, -44], [-30, -50], [-10, -50], [6, -46], [10, -18], [-16, -14],
            [-40, -17]]
    chest = [[-4, -47], [14, -45], [28, -42], [38, -37], [42, -28], [38, -19], [24, -15], [-4, -15]]
    part(r, "hips", (-18, -30)).poly(hips, "$fur", smooth=True)
    r.poly([[-50, -21], [-40, -17], [-16, -14], [10, -18], [10, -22], [-16, -19], [-38, -21], [-51, -27]],
           "$fur.shade", smooth=True, **NONE)
    r.ellipse(-22, -46.5, 10, 1.8, "$fur.light", rotate=-4, **NONE)
    r.draw("front")
    barrel = [[-15, -42], [15, -42], [21, -34], [22, -24], [18, -15], [-18, -15], [-22, -24], [-21, -34]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[22, -26], [18, -15], [6, -15], [16, -20], [20, -28]], "$fur.shade", smooth=True, **NONE).draw()
    part(r, "chest", (14, -30)).poly(chest, "$fur", smooth=True)
    r.poly([[28, -40], [37, -36], [41.5, -28], [37.5, -19.5], [30, -21], [26, -31]], "$belly", smooth=True)
    r.draw("front")
    r.poly(sym([[0, -36], [8, -34], [10, -26], [6, -18], [0, -17]]), "$belly", smooth=True).draw()
    part(r, "neck", (36, -36))
    r.draw("front").draw()
    head = [[36, -40], [40, -48], [49, -53], [58, -53], [65, -49], [71, -46], [74, -43], [73.5, -38.5], [67, -35],
            [56, -33], [45, -33], [38, -35]]
    part(r, "head", (40, -40)).poly(head, "$fur", smooth=True)
    r.poly([[50, -36.5], [58, -38.5], [66, -40], [73.6, -40], [73.4, -38.4], [67, -35], [56, -33], [46, -33],
            [40, -35]], "$belly", smooth=True)
    r.line([[71, -38.3], [66, -37], [61, -37.2]], "$line", 1.6)
    r.ellipse(51, -50, 6, 1.4, "$fur.light", rotate=-10, **NONE)
    r.ellipse(71.2, -43.5, 2.4, 2, "$nose", **NONE)
    r.draw("front")
    fh = sym([[0, -54], [10, -53], [16, -48], [17, -41], [12, -35], [6, -32], [0, -31]])
    r.poly(fh, "$fur", smooth=True)
    r.poly(sym([[0, -42], [7, -41], [10, -37], [6, -32.5], [0, -32]]), "$belly", smooth=True)
    r.ellipse(-5, -52, 4.5, 1.3, "$fur.light", rotate=-8, **NONE)
    r.ellipse(0, -41.5, 3, 2.2, "$nose", **NONE)
    r.line([[-3.5, -36], [0, -35.2], [3.5, -36]], "$line", 1.6)
    r.draw()
    eyes(r, 59, -46.5, (-6.5, 6.5), -46, pro_eye,
         lambda r_, x, y: D._blink(2)(r_, x, y, 24))
    part(r, "ear_l", (43, -50)).ellipse(43, -51.5, 4, 3.4, "$fur.shade", rotate=-14)
    r.draw("front").ellipse(15, -50, 4, 3.4, "$fur", rotate=14).draw()
    part(r, "ear_r", (47, -51)).ellipse(47.5, -53, 4.2, 3.5, "$fur", rotate=-14)
    r.draw("front").ellipse(-15, -50, 4, 3.4, "$fur", rotate=-14).draw()
    pts = [(-50, -31), (-72, -24), (-92, -14), (-110, -6)]
    w = [18, 14, 9, 3]
    fpts = [(16, -20), (30, -17), (42, -11), (52, -5)]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).poly(seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=4), "$fur", smooth=True)
        r.draw("front").poly(seg(fpts[i], fpts[i + 1], w[i] * 0.8, w[i + 1] * 0.8, ext=4), "$fur",
                             smooth=True).draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 26 + dx, -30 + dx
        fxf = 10 if far else -10
        part(r, f"arm_upper_{s}", (fx, -28))
        r.poly([[fx - 7, -32], [fx + 6, -32], [fx + 4, -15], [fx - 4, -15]], fill, smooth=True)
        r.draw("front").poly(seg((fxf, -24), (fxf, -15), 8, 7, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -16)).poly(seg((fx, -17), (fx + 1, -6), 7.5, 6.5, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -15), (fxf, -6), 7, 6.5, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -6)).poly([[fx - 3.5, 0], [fx - 3.5, -7], [fx + 5, -7], [fx + 10, -2.5],
                                                 [fx + 10, 0]], paw, smooth=True)
        r.draw("front").poly([[fxf - 5, 0], [fxf - 4.5, -7], [fxf + 4.5, -7], [fxf + 5, 0]], "$paw",
                             smooth=True).draw()
        hfx = 19 if far else -19
        thigh = [[hx + 16, -44], [hx + 13, -28], [hx + 6, -15], [hx - 8, -14], [hx - 16, -24], [hx - 18, -38]]
        part(r, f"leg_upper_{s}", (hx, -32)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -24), (hfx, -15), 8, 7, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 2, -16)).poly(seg((hx - 2, -17), (hx - 4, -6), 8, 7, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -15), (hfx, -6), 7, 6.5, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx - 4, -6)).poly([[hx - 9, 0], [hx - 8.5, -7], [hx + 4, -6], [hx + 12, -2.5],
                                                 [hx + 12, 0]], paw, smooth=True)
        r.draw("front").poly([[hfx - 5, 0], [hfx - 4.5, -7], [hfx + 4.5, -7], [hfx + 5, 0]], "$paw.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


COLOURS = {
    "rounded": {"fur": "#a8653a", "belly": "#fbe6c4", "paw": "#6b3f22", "inner": "#6b3f22", "nose": "#2b2118",
                "eye": "#2b2118", "line": "#4a2a14"},
    "simple": {"fur": "#a8653a", "belly": "#f8e0b8", "paw": "#6e4226", "inner": "#6e4226", "nose": "#2b2118",
               "eye": "#2b2118", "line": "#7a4626"},
    "professional": {"fur": "#8a5a3a", "belly": "#e6cfa8", "paw": "#6e4c38", "inner": "#6e4c38", "nose": "#2a201a",
                     "eye": "#262b33", "line": "#3e2818"},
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
    """One style of the otter: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Otter", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r = DRAW[style](r)
    r.asset(size_cm=_size(r))
    r.data["description"] = (f"{style.capitalize()} brown river otter on all fours: a long low body, short legs "
                             "with dark paws, a small round head with tiny ears, a pale muzzle and throat, and a "
                             "thick tail tapering to a point; side view facing right; front view; walks, trots, "
                             "blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "otter"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"otter-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
