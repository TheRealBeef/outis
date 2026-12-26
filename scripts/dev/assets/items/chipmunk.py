#!/usr/bin/env python3
"""The chipmunk in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/mouse.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/chipmunk.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/chipmunk.py --style simple --save  # check, and save when the self-check is clear

Eastern chipmunk on all fours: a compact orange-brown body with dark and cream stripes along the back, a
round head with a short snout, a cream cheek and a cream stripe over the eye, small round ears, and the
signature: a bushy tail in three pieces (tail_1..tail_3) raised up behind the back. Front view: the head
over the chest, ears up, forelegs apart, hind paws peeking out wider, the tail rising out to one side. Rig
coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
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

META = dict(id="chipmunk", name="chipmunk", emoji="1F43F FE0F", group="animals_nature", subgroup="animal-mammal",
            tags=["chipmunk", "squirrel", "animal", "mammal", "rodent", "forest"], kind="creature",
            template="quadruped", plan="paw", drawn="side", main="fur", tier=1)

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


def arc_band(cx, cy, rx, ry, a0, a1, inset, width, n=16, taper=True):
    """A stripe hugging an ellipse rim from angle a0 to a1 (degrees, y down: -90 = top), `inset` px inside it and
    `width` px thick, tapering to points at both ends (back stripes)."""
    outer, inner = [], []
    for i in range(n + 1):
        t = i / n
        a = math.radians(a0 + (a1 - a0) * t)
        w = width * (math.sin(math.pi * t) ** 0.6 if taper else 1.0)
        for lst, d in ((outer, inset), (inner, inset + w)):
            lst.append([round(cx + (rx - d) * math.cos(a), 2), round(cy + (ry - d) * math.sin(a), 2)])
    return outer + inner[::-1]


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
    part(r, "hips", (-12, -40)).ellipse(-12, -41, 28, 21, "$fur")
    r.poly(arc_band(-12, -41, 28, 21, -165, -40, 4.5, 5), "$stripe", **NONE)
    r.poly(arc_band(-12, -41, 28, 21, -160, -50, 9.5, 4.2), "$belly", **NONE)
    r.poly(arc_band(-12, -41, 28, 21, -155, -60, 13.7, 4.2), "$stripe", **NONE)
    r.draw("front").ellipse(0, -38, 24, 20, "$fur").draw()
    part(r, "chest", (14, -38)).ellipse(15, -37, 19, 17, "$fur")
    r.draw("front").ellipse(0, -34, 19, 17, "$fur").ellipse(0, -30, 11, 11, "$belly", **NONE).draw()
    part(r, "neck", (30, -48))
    r.draw("front").draw()
    part(r, "head", (32, -54)).circle(40, -62, 19, "$fur")
    r.ellipse(54, -55, 11, 9, "$fur", rotate=12)
    r.ellipse(63.5, -57, 3.6, 3.2, "$nose", **NONE)
    r.ellipse(47, -51.5, 9.5, 6, "$belly", rotate=-8, **NONE)
    r.capsule([28, -64], [42, -64], 1.9, 2.1, "$stripe", **NONE)
    r.capsule([35, -71.5], [53, -71.5], 1.8, 1.9, "$belly", **NONE)
    r.line([[54, -49], [58, -47], [62, -49]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -60, 21, 19, "$fur")
    r.ellipse(-9, -50, 9, 6.5, "$belly", **NONE).ellipse(9, -50, 9, 6.5, "$belly", **NONE)
    r.ellipse(0, -55, 4.4, 3.6, "$nose", **NONE)
    r.line([[-4, -47.5], [0, -46], [4, -47.5]], "$line", 2.6)
    r.draw()
    eyes(r, 49, -64, (-9, 9), -63, lambda r_, x, y: RD.eye(r_, x, y, 4.2, 5.4),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 4.2))
    part(r, "ear_l", (26, -76)).circle(26, -82, 8.5, "$fur.shade")
    r.draw("front").circle(15, -78, 9, "$fur").circle(15, -78, 5, "$inner", **NONE).draw()
    part(r, "ear_r", (34, -76)).circle(34, -83, 9, "$fur").circle(34.5, -82.5, 5, "$inner", **NONE)
    r.draw("front").circle(-15, -78, 9, "$fur").circle(-15, -78, 5, "$inner", **NONE).draw()
    pts = [(-34, -48), (-50, -62), (-56, -84), (-48, -102)]
    rad = [6.5, 9.5, 9.5, 6]
    fpts = [(16, -26), (34, -40), (48, -68), (44, -98)]
    for i, pid in enumerate(TAIL):
        fill = "$fur.shade" if i == 0 else "$fur"
        part(r, pid, pts[i]).capsule(pts[i], pts[i + 1], rad[i], rad[i + 1], fill)
        r.draw("front").capsule(fpts[i], fpts[i + 1], rad[i], rad[i + 1], "$fur").draw()
    RD.quad_legs(r, fx=16, hx=-18, top_f=-32, top_h=-40, X=0, limb=6, low="$fur", paw="$paw", knee=-24,
                 thigh=(14, 13), front_sep=11, hind_sep=20)
    r.data["merge_outline"] = ["leg_upper_r"]
    fz = dict(RD.QUAD_FRONT_Z)
    fz.update({"ear_l": 3, "ear_r": 3, "tail_1": -14, "tail_2": -14, "tail_3": -14})
    return front_view(r, fz, fpts)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat paws, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[-44, -30], [-46, -44], [-39, -57], [-25, -64], [-8, -64], [6, -58], [8, -24], [-20, -21],
            [-38, -23]]
    chest = [[-6, -60], [10, -57], [22, -50], [29, -40], [27, -30], [18, -23], [-6, -22]]
    lit, dark = chord_split(hips, (-52, -24), (14, -40), least=4)
    part(r, "hips", (-18, -42)).poly(hips, "$fur")
    if dark:
        r.poly(dark, "$fur.shade", **NONE)
    r.poly([[-38, -54], [-25, -60.5], [-8, -60.5], [4, -55], [3, -52], [-8, -57], [-25, -57], [-36, -51]],
           "$stripe", **NONE)
    r.poly([[-36, -51], [-25, -57], [-8, -57], [3, -52], [2, -49], [-8, -53.5], [-25, -53.5], [-34, -48]],
           "$belly", **NONE)
    r.poly([[-34, -48], [-25, -53.5], [-8, -53.5], [2, -49], [1, -46], [-8, -50], [-25, -50], [-32, -45]],
           "$stripe", **NONE)
    r.draw("front")
    barrel = [[-13, -56], [13, -56], [22, -49], [25, -36], [20, -22], [-20, -22], [-25, -36], [-22, -49]]
    r.poly(barrel, "$fur")
    _, fdark = chord_split(barrel, (-10, -18), (28, -42), least=4)
    if fdark:
        r.poly(fdark, "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (14, -40)).poly(chest, "$fur")
    _, cdark = chord_split(chest, (4, -20), (34, -36), least=4)
    if cdark:
        r.poly(cdark, "$fur.shade", **NONE)
    r.draw("front")
    r.poly(sym([[0, -46], [8, -44], [10, -34], [6, -26], [0, -25]]), "$belly", **NONE).draw()
    part(r, "neck", (26, -50))
    r.draw("front").draw()
    head = [[22, -58], [26, -72], [38, -80], [50, -78], [59, -69], [66, -61], [66, -54], [58, -47], [44, -44],
            [30, -47]]
    part(r, "head", (30, -54)).poly(head, "$fur")
    _, hdark = chord_split(head, (34, -40), (70, -58), least=4)
    if hdark:
        r.poly(hdark, "$fur.shade", **NONE)
    r.poly([[42, -55], [54, -55], [57, -50], [50, -47.5], [42, -49]], "$belly", **NONE)
    r.poly([[30, -70], [44, -74], [55, -72], [55, -69], [44, -70.5], [31, -67]], "$belly", **NONE)
    r.poly([[27, -65], [43, -65], [43, -61], [27, -61]], "$stripe", **NONE)
    r.poly([[62, -61], [66.5, -59.5], [66, -55], [61.5, -56.5]], "$nose", **NONE)
    r.line([[54, -50], [58, -48.5], [62, -50]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -80], [11, -78], [19, -70], [21, -58], [16, -49], [7, -44], [0, -43]])
    r.poly(fh, "$fur")
    r.poly(sym([[0, -54], [10, -54], [12, -49], [6, -45.5], [0, -45]]), "$belly", **NONE)
    r.poly([[-3.5, -57], [3.5, -57], [3, -52.5], [-3, -52.5]], "$nose", **NONE)
    r.line([[-4, -48.5], [0, -47.5], [4, -48.5]], "$line", 2.4)
    r.draw()
    eyes(r, 49, -63, (-9, 9), -63, lambda r_, x, y: D._eye_plain(r_, x, y, 40),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 40))
    part(r, "ear_l", (28, -74)).poly(facets(27, -81, 8.5, 9, 6, 0), "$fur.shade")
    r.draw("front").poly(facets(15, -78, 9, 9.5, 6, 0), "$fur")
    r.poly(facets(15, -78, 5, 5.5, 6, 0), "$inner", **NONE).draw()
    part(r, "ear_r", (35, -76)).poly(facets(35, -83, 9, 9.5, 6, 0), "$fur")
    r.poly(facets(35.5, -82.5, 5, 5.5, 6, 0), "$inner", **NONE)
    r.draw("front").poly(facets(-15, -78, 9, 9.5, 6, 0), "$fur")
    r.poly(facets(-15, -78, 5, 5.5, 6, 0), "$inner", **NONE).draw()
    pts = [(-40, -42), (-54, -58), (-60, -80), (-54, -102)]
    w = [12, 18, 17, 8]
    fpts = [(16, -26), (34, -40), (48, -68), (44, -100)]
    for i, pid in enumerate(TAIL):
        fill = "$fur.shade" if i == 0 else "$fur"
        part(r, pid, pts[i]).poly(seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=4), fill)
        r.draw("front").poly(seg(fpts[i], fpts[i + 1], w[i], w[i + 1], ext=4), "$fur").draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 18 + dx, -26 + dx
        fxf = 11 if far else -11
        part(r, f"arm_upper_{s}", (fx, -38)).poly(seg((fx, -42), (fx, -26), 11, 9.5, ext=4), fill)
        r.draw("front").poly(seg((fxf, -34), (fxf, -24), 10, 9.5, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -26)).poly(seg((fx, -26), (fx + 1, -8), 9.5, 8, ext=3), fill)
        r.draw("front").poly(seg((fxf, -24), (fxf, -8), 9.5, 8.5, ext=3), "$fur").draw()
        part(r, f"hand_{s}", (fx + 1, -8)).poly([[fx - 4, 0], [fx - 3.5, -9], [fx + 5, -9], [fx + 9, -3],
                                                 [fx + 9, 0]], paw)
        r.draw("front").poly([[fxf - 6, 0], [fxf - 5.5, -8], [fxf + 5.5, -8], [fxf + 6, 0]], "$paw").draw()
        hfx = 22 if far else -22
        thigh = [[hx + 13, -56], [hx + 11, -40], [hx + 6, -27], [hx - 6, -27], [hx - 15, -38], [hx - 16, -51]]
        part(r, f"leg_upper_{s}", (hx, -44)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -36), (hfx, -24), 10.5, 9.5, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -27)).poly(seg((hx, -29), (hx + 1, -8), 9.5, 8, ext=3), fill)
        r.draw("front").poly(seg((hfx, -24), (hfx, -8), 9.5, 8.5, ext=3), "$fur.shade").draw()
        part(r, f"foot_{s}", (hx + 1, -8)).poly([[hx - 5, 0], [hx - 4.5, -9], [hx + 8, -9], [hx + 13, -3],
                                                 [hx + 13, 0]], paw)
        r.draw("front").poly([[hfx - 6, 0], [hfx - 5.5, -8], [hfx + 5.5, -8], [hfx + 6, 0]], "$paw.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


# ── professional: real chipmunk contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[-46, -28], [-50, -42], [-44, -55], [-30, -64], [-12, -66], [4, -62], [14, -54], [16, -22],
            [-14, -17], [-36, -19]]
    chest = [[-4, -60], [14, -58], [28, -52], [38, -44], [42, -34], [37, -24], [22, -18], [-4, -18]]
    part(r, "hips", (-18, -42)).poly(hips, "$fur", smooth=True)
    r.poly([[-44, -25], [-36, -19], [-14, -17], [12, -18], [12, -25], [-14, -24], [-34, -26], [-46, -32]],
           "$fur.shade", smooth=True, **NONE)
    r.poly(arc_band(-16, -38, 32, 26, -165, -45, 3, 4.5), "$stripe", smooth=True, **NONE)
    r.poly(arc_band(-16, -38, 32, 26, -160, -55, 7.5, 3.6), "$belly", smooth=True, **NONE)
    r.poly(arc_band(-16, -38, 32, 26, -155, -65, 11.1, 3.6), "$stripe", smooth=True, **NONE)
    r.ellipse(2, -58, 7, 1.8, "$fur.light", rotate=12, **NONE)
    r.draw("front")
    barrel = [[-16, -58], [16, -58], [24, -48], [26, -36], [21, -22], [-21, -22], [-26, -36], [-24, -48]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[26, -38], [21, -22], [8, -22], [19, -30], [24, -40]], "$fur.shade", smooth=True, **NONE).draw()
    part(r, "chest", (16, -40)).poly(chest, "$fur", smooth=True)
    r.poly([[39, -29], [35, -23.5], [22, -19.5], [8, -19.5], [8, -22], [22, -23], [34, -27]], "$belly", smooth=True)
    r.draw("front")
    r.poly(sym([[0, -48], [9, -46], [11, -34], [7, -25], [0, -24]]), "$belly", smooth=True).draw()
    part(r, "neck", (34, -48))
    r.draw("front").draw()
    head = [[32, -56], [38, -67], [50, -73], [62, -71], [70, -63], [78, -55], [80, -50], [76, -45], [64, -41],
            [50, -40], [38, -45]]
    part(r, "head", (40, -52)).poly(head, "$fur", smooth=True)
    r.poly([[50, -52], [60, -53.5], [67, -49.5], [61, -45], [51, -46]], "$belly", smooth=True)
    r.poly([[42, -63], [54, -67.5], [66, -66], [66, -64], [54, -65], [43, -61]], "$belly", smooth=True)
    r.poly([[37, -61], [53, -61.5], [53, -58.5], [38, -58]], "$stripe", smooth=True, **NONE)
    r.ellipse(52, -70, 6, 1.6, "$fur.light", rotate=-12, **NONE)
    r.ellipse(78.5, -51, 2.8, 2.4, "$nose", **NONE)
    r.line([[76, -44.5], [72, -43.6], [68, -44.4]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -76], [11, -74], [18, -66], [20, -56], [15, -47], [7, -42], [0, -41]])
    r.poly(fh, "$fur", smooth=True)
    r.poly(sym([[0, -52], [8, -52], [11, -47], [5, -43], [0, -42.5]]), "$belly", smooth=True)
    r.ellipse(-6, -72, 5, 1.4, "$fur.light", rotate=-10, **NONE)
    r.ellipse(0, -53, 2.8, 2.2, "$nose", **NONE)
    r.line([[-3.5, -46], [0, -45.2], [3.5, -46]], "$line", 1.6)
    r.draw()
    eyes(r, 60, -60, (-8, 8), -61, lambda r_, x, y: D._eye_oval(r_, x, y, 40),
         lambda r_, x, y: D._blink(2)(r_, x, y, 36))
    part(r, "ear_l", (42, -68)).ellipse(41, -74, 6, 7.5, "$fur.shade", rotate=-10)
    r.draw("front").ellipse(13, -74, 6.5, 7.5, "$fur", rotate=14)
    r.ellipse(13.3, -73.5, 3.6, 4.5, "$inner", rotate=14, **NONE).draw()
    part(r, "ear_r", (48, -70)).ellipse(48, -76, 6.5, 8, "$fur", rotate=-10)
    r.ellipse(48.5, -75.5, 3.6, 5, "$inner", rotate=-10, **NONE)
    r.draw("front").ellipse(-13, -74, 6.5, 7.5, "$fur", rotate=-14)
    r.ellipse(-13.3, -73.5, 3.6, 4.5, "$inner", rotate=-14, **NONE).draw()
    pts = [(-42, -38), (-58, -54), (-66, -80), (-58, -104)]
    w = [10, 17, 16, 6]
    fpts = [(16, -26), (32, -40), (44, -68), (40, -100)]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).poly(seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=4), "$fur", smooth=True)
        if i:
            r.poly(seg(pts[i], pts[i + 1], w[i] * 0.3, w[i + 1] * 0.3, ext=2), "$fur.shade", smooth=True, **NONE)
        r.draw("front").poly(seg(fpts[i], fpts[i + 1], w[i], w[i + 1], ext=4), "$fur", smooth=True).draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 26 + dx, -24 + dx
        fxf = 10 if far else -10
        part(r, f"arm_upper_{s}", (fx, -36))
        r.poly([[fx - 7, -40], [fx + 6, -40], [fx + 4, -17], [fx - 3, -17]], fill, smooth=True)
        r.draw("front").poly(seg((fxf, -32), (fxf, -17), 8, 7, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -18)).poly(seg((fx, -19), (fx + 1, -6), 6.5, 5.2, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -17), (fxf, -6), 7, 6, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -6)).poly([[fx - 2.5, 0], [fx - 2.5, -7], [fx + 4, -7], [fx + 8, -2.5],
                                                 [fx + 8, 0]], paw, smooth=True)
        r.draw("front").poly([[fxf - 4.5, 0], [fxf - 4, -6.5], [fxf + 4, -6.5], [fxf + 4.5, 0]], "$paw",
                             smooth=True).draw()
        hfx = 21 if far else -21
        thigh = [[hx + 18, -56], [hx + 15, -36], [hx + 6, -20], [hx - 8, -18], [hx - 18, -30], [hx - 20, -46]]
        part(r, f"leg_upper_{s}", (hx, -40)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -30), (hfx, -17), 8, 7, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 3, -20)).poly(seg((hx - 3, -21), (hx - 6, -6), 7, 5.4, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -17), (hfx, -6), 7, 6, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx - 6, -6)).poly([[hx - 10, 0], [hx - 9.5, -7], [hx + 3, -6], [hx + 10, -2.5],
                                                 [hx + 10, 0]], paw, smooth=True)
        r.draw("front").poly([[hfx - 4.5, 0], [hfx - 4, -6.5], [hfx + 4, -6.5], [hfx + 4.5, 0]], "$paw.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


COLOURS = {
    "rounded": {"fur": "#e8873a", "belly": "#fff3dc", "stripe": "#5d3a1a", "inner": "#f7b48a", "nose": "#5d4037",
                "paw": "#f6c99a", "eye": "#2b2118", "line": "#5a2a0c"},
    "simple": {"fur": "#e8903f", "belly": "#fff3dc", "stripe": "#5d3a1a", "inner": "#f7b48a", "nose": "#5d4037",
               "paw": "#f6c99a", "eye": "#2b2118", "line": "#874616"},
    "professional": {"fur": "#c47a42", "belly": "#f8efdc", "stripe": "#4a2e18", "inner": "#e0a487",
                     "nose": "#4a2e18", "paw": "#dcae84", "eye": "#262b33", "line": "#55331a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 13, "w": 15, "d": 11}, "simple": {"h": 13, "w": 15, "d": 11},
        "professional": {"h": 13, "w": 19, "d": 9.6}}


def _build_body(style: str) -> Rig:
    """One style of the chipmunk: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Chipmunk", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} orange-brown chipmunk with dark and cream back stripes, cream "
                             "cheeks and a bushy raised tail, side view facing right; front view; walks, trots, "
                             "blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "chipmunk"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"chipmunk-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
