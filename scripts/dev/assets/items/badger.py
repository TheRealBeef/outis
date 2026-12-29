#!/usr/bin/env python3
"""The badger in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/raccoon.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/badger.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/badger.py --style simple --save  # check, and save when the self-check is clear

Badger on all fours: a long, low, grizzled grey body with the rump the highest point, short black legs with
big front claws, a short grey tail, and the signature: a white wedge head carried low with a black stripe
from the nose over each eye to the small white-rimmed ears. Front view: the low head over a wide chest, the
white blaze between two black stripes, forelegs apart, hind paws peeking out wider, the tail out to one
side. Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (shade tone, set
back).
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

META = dict(id="badger", name="badger", emoji="1F9A1", group="animals_nature", subgroup="animal-mammal",
            tags=["badger", "animal", "mammal", "wild", "woodland", "night", "digger"], kind="creature",
            template="quadruped", plan="paw", drawn="side", main="fur", tier=2)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", -4), "tail_2": ("tail_1", -5),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "ear_l": 3, "ear_r": 3}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}
TAIL = ("tail_1", "tail_2")
REAL_H = 30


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


def mirror(pts, cx=0.0):
    return [[round(2 * cx - x, 2), y] for x, y in pts]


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


def stripe(centre, widths):
    """A band along an open centre line, its own width at each point (the face stripe: narrow at the nose)."""
    left, right = [], []
    n = len(centre)
    for i, (x, y) in enumerate(centre):
        a = centre[max(0, i - 1)]
        b = centre[min(n - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / L, dx / L
        w = widths[i] / 2
        left.append([round(x + nx * w, 2), round(y + ny * w, 2)])
        right.append([round(x - nx * w, 2), round(y - ny * w, 2)])
    return left + list(reversed(right))


def facets(cx, cy, rx, ry, n=8, rot=0.0):
    """A round thing as n flat facets (simple)."""
    return [[round(cx + rx * math.cos(math.radians(rot + 360 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(rot + 360 * i / n)), 2)] for i in range(n)]


def eyes(r, ex, ey, fxs, fy, eye, blink, sock):
    """eye_r: the near eye (side) / both eyes (front), open + closed; a light socket so it reads on the stripe."""
    part(r, "eye_r", (ex, ey))
    sock(r, ex, ey)
    eye(r, ex, ey)
    r.draw("front")
    for x in fxs:
        sock(r, x, fy)
        eye(r, x, fy)
    r.draw("closed")
    sock(r, ex, ey)
    blink(r, ex, ey)
    r.draw("closed@front")
    for x in fxs:
        sock(r, x, fy)
        blink(r, x, fy)
    r.draw()


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def _rounded_legs(r, *, fx, hx, top_f, top_h, knee, limb, front_sep, hind_sep):
    """Short thick black pill legs (the haunch a grey bump), far pair set back and shaded; front-view drawings."""
    for s, dx, z in (("l", 7, -20), ("r", 0, 20)):
        far = s == "l"
        fur = "$fur.shade" if far else "$fur"
        leg = "$leg.shade" if far else "$leg"
        x = fx + dx
        xf = front_sep if far else -front_sep
        part(r, f"arm_upper_{s}", (x, top_f), z=z).capsule([x, top_f - 4], [x + 1, knee], limb + 1.5, limb, leg)
        r.draw("front").capsule([xf, -22], [xf, -14], limb, limb - 0.3, "$leg").draw()
        part(r, f"arm_lower_{s}", (x + 1, knee), z=z + 1).capsule([x + 1, knee], [x + 1, -5], limb, limb - 0.5, leg)
        r.draw("front").capsule([xf, -14], [xf, -5], limb - 0.3, limb - 0.8, "$leg").draw()
        part(r, f"hand_{s}", (x + 1, -5), z=z + 2).ellipse(x + 5, -5, limb + 2.5, 5, leg)
        r.draw("front").ellipse(xf, -5, limb + 1, 5, "$leg").draw()
        h = hx + dx * 0.6
        hf = hind_sep if far else -hind_sep
        part(r, f"leg_upper_{s}", (h, top_h), z=z).ellipse(h - 1, top_h + 8, 15, 13, fur, rotate=-15)
        r.draw("front").ellipse(hf, top_h + 12, 9, 12, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (h - 4, knee), z=z + 1).capsule([h - 4, knee - 4], [h - 4, -5], limb, limb - 0.5,
                                                                  leg)
        r.draw("front").draw()
        part(r, f"foot_{s}", (h - 4, -5), z=z + 2).ellipse(h, -5, limb + 2.5, 5, leg)
        r.draw("front").ellipse(hf + (2 if far else -2), -5, limb + 1, 5, "$leg.shade").draw()


def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-24, -42)).ellipse(-26, -44, 38, 24, "$fur")
    r.draw("front").ellipse(0, -44, 31, 24, "$fur").draw()
    part(r, "chest", (18, -40)).ellipse(18, -40, 27, 20, "$fur")
    r.draw("front").ellipse(0, -35, 25, 17, "$fur").draw()
    part(r, "neck", (44, -42))
    r.draw("front").draw()
    part(r, "head", (46, -42)).ellipse(56, -42, 19, 16.5, "$face")
    r.ellipse(76, -34, 13.5, 8.5, "$face", rotate=20)
    r.poly(stripe([[83.5, -33.5], [76, -38.5], [66, -44], [56, -48.5], [46, -50], [40, -48]],
                  [4, 8, 11, 12.5, 12, 9]), "$mask", smooth=True, **NONE)
    r.ellipse(87, -31.5, 3.8, 3.4, "$nose", **NONE)
    r.line([[74, -27.5], [79, -26.5], [84, -28]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -46, 18, 15.5, "$face")
    r.ellipse(0, -36, 9.5, 7.5, "$face")
    for sx in (-1, 1):
        r.poly(stripe([[sx * 3.5, -37], [sx * 6.5, -42], [sx * 8.5, -48], [sx * 11.5, -54]], [4, 7, 9, 8]),
               "$mask", smooth=True, **NONE)
    r.ellipse(0, -35, 4.4, 3.4, "$nose", **NONE)
    r.line([[-3.5, -30.5], [0, -29.5], [3.5, -30.5]], "$line", 2.6)
    r.draw()
    eyes(r, 59, -46.5, (-8.5, 8.5), -48, lambda r_, x, y: RD.eye(r_, x, y, 3.2, 4),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.2),
         lambda r_, x, y: r_.ellipse(x, y, 4.6, 5.2, "$socket", **NONE))
    part(r, "ear_l", (40, -54)).circle(39, -58, 6.5, "$face.shade")
    r.draw("front").circle(14, -57, 7, "$face").circle(14, -56.5, 4, "$mask", **NONE).draw()
    part(r, "ear_r", (45, -54)).circle(45, -58, 7, "$face").circle(45.3, -57.6, 4, "$mask", **NONE)
    r.draw("front").circle(-14, -57, 7, "$face").circle(-14, -56.5, 4, "$mask", **NONE).draw()
    pts = [(-60, -52), (-72, -50), (-82, -44)]
    rad = [6.5, 6, 4]
    fpts = [(24, -30), (34, -28), (41, -22)]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).capsule(pts[i], pts[i + 1], rad[i], rad[i + 1], "$fur.shade" if i == 0 else "$fur")
        r.draw("front").capsule(fpts[i], fpts[i + 1], rad[i], rad[i + 1], "$fur.shade").draw()
    _rounded_legs(r, fx=26, hx=-36, top_f=-30, top_h=-38, knee=-18, limb=7, front_sep=11, hind_sep=23)
    r.data["merge_outline"] = list(MERGE)
    fz = dict(RD.QUAD_FRONT_Z)
    fz.update({"ear_l": 3, "ear_r": 3, "tail_1": -14, "tail_2": -14})
    return front_view(r, fz, fpts)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat paws, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[-64, -30], [-66, -44], [-58, -59], [-42, -67], [-20, -68], [-2, -63], [8, -24], [-22, -20], [-50, -22]]
    chest = [[-6, -62], [14, -59], [32, -52], [43, -42], [41, -30], [32, -21], [-6, -20]]
    part(r, "hips", (-24, -42)).poly(hips, "$fur")
    _, dark = chord_split(hips, (-70, -24), (14, -40), least=4)
    if dark:
        r.poly(dark, "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-11, -68], [11, -68], [24, -63], [30, -50], [22, -24], [-22, -24], [-30, -50], [-24, -63]]
    r.poly(barrel, "$fur")
    _, fdark = chord_split(barrel, (-10, -18), (34, -48), least=4)
    if fdark:
        r.poly(fdark, "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (18, -40)).poly(chest, "$fur")
    _, cdark = chord_split(chest, (4, -18), (46, -36), least=4)
    if cdark:
        r.poly(cdark, "$fur.shade", **NONE)
    r.draw("front").poly(sym([[0, -50], [20, -48], [23, -36], [17, -22], [0, -21]]), "$fur").draw()
    part(r, "neck", (42, -42))
    r.draw("front").draw()
    head = [[38, -44], [42, -53], [52, -58], [62, -56], [74, -48], [86, -38], [88, -32], [84, -28], [70, -27],
            [54, -28], [42, -34]]
    part(r, "head", (44, -42)).poly(head, "$face")
    _, hdark = chord_split(head, (50, -22), (90, -40), least=4)
    if hdark:
        r.poly(hdark, "$face.shade", **NONE)
    r.poly([[85.5, -34.5], [80, -39], [70, -45.5], [58, -51], [46, -53], [41, -50], [42, -45], [54, -43], [66, -39.5],
            [77, -34.5], [85, -31.5]], "$mask", **NONE)
    r.poly([[85, -35], [89, -33], [88.5, -29.5], [84.5, -30]], "$nose", **NONE)
    r.line([[73, -30], [77, -29], [81, -30.5]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -57], [12, -55], [18, -47], [17, -37], [10, -28], [5, -25], [0, -24.5]])
    r.poly(fh, "$face")
    for sx in (-1, 1):
        r.poly([[sx * 2.5, -30], [sx * 5, -32], [sx * 10, -42], [sx * 14, -52], [sx * 9, -54], [sx * 4, -43],
                [sx * 1.5, -33]], "$mask", **NONE)
    r.poly([[-4, -31], [4, -31], [3.2, -27], [-3.2, -27]], "$nose", **NONE)
    r.line([[-4, -25.5], [0, -24.8], [4, -25.5]], "$line", 2.2)
    r.draw()
    eyes(r, 60, -47, (-8, 8), -43, lambda r_, x, y: D._eye_plain(r_, x, y, 34),
         lambda r_, x, y: D._blink(2.4)(r_, x, y, 34),
         lambda r_, x, y: r_.poly(facets(x, y, 5, 5.6, 8, 22.5), "$socket", **NONE))
    part(r, "ear_l", (41, -54)).poly(facets(40, -58, 6.5, 6.5, 6, 0), "$face.shade")
    r.draw("front").poly(facets(14, -55, 7, 7, 6, 0), "$face")
    r.poly(facets(14, -54.5, 4, 4, 6, 0), "$mask", **NONE).draw()
    part(r, "ear_r", (46, -55)).poly(facets(46, -59, 7, 7, 6, 0), "$face")
    r.poly(facets(46.3, -58.6, 4, 4, 6, 0), "$mask", **NONE)
    r.draw("front").poly(facets(-14, -55, 7, 7, 6, 0), "$face")
    r.poly(facets(-14, -54.5, 4, 4, 6, 0), "$mask", **NONE).draw()
    pts = [(-62, -52), (-74, -50), (-86, -42)]
    w = [13, 11, 4]
    fpts = [(26, -32), (36, -30), (44, -22)]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).poly(seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=4),
                                  "$fur.shade" if i == 0 else "$fur")
        r.draw("front").poly(seg(fpts[i], fpts[i + 1], w[i], w[i + 1], ext=4), "$fur.shade").draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        leg = "$leg.shade" if far else "$leg"
        fx, hx = 24 + dx, -36 + dx
        fxf = 11 if far else -11
        part(r, f"arm_upper_{s}", (fx, -32)).poly(seg((fx, -38), (fx, -19), 13, 11, ext=4), leg)
        r.draw("front").poly(seg((fxf, -30), (fxf, -19), 11, 10.5, ext=2), "$leg").draw()
        part(r, f"arm_lower_{s}", (fx, -19)).poly(seg((fx, -19), (fx + 1, -8), 11, 9.5, ext=3), leg)
        r.draw("front").poly(seg((fxf, -19), (fxf, -8), 10.5, 9.5, ext=3), "$leg").draw()
        part(r, f"hand_{s}", (fx + 1, -8)).poly([[fx - 5, 0], [fx - 4.5, -10], [fx + 6, -10], [fx + 11, -3],
                                                 [fx + 11, 0]], leg)
        r.draw("front").poly([[fxf - 6.5, 0], [fxf - 6, -9], [fxf + 6, -9], [fxf + 6.5, 0]], "$leg").draw()
        hfx = 23 if far else -23
        thigh = [[hx + 14, -56], [hx + 12, -38], [hx + 7, -24], [hx - 6, -24], [hx - 16, -36], [hx - 16, -50]]
        part(r, f"leg_upper_{s}", (hx, -42)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -32), (hfx, -19), 10.5, 10, ext=2), "$leg.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -24)).poly(seg((hx, -28), (hx + 1, -8), 11, 9.5, ext=3), leg)
        r.draw("front").poly(seg((hfx, -19), (hfx, -8), 10, 9.5, ext=3), "$leg.shade").draw()
        part(r, f"foot_{s}", (hx + 1, -8)).poly([[hx - 5, 0], [hx - 4.5, -10], [hx + 7, -10], [hx + 12, -3],
                                                 [hx + 12, 0]], leg)
        r.draw("front").poly([[hfx - 6.5, 0], [hfx - 6, -9], [hfx + 6, -9], [hfx + 6.5, 0]], "$leg.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


# ── professional: real badger contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[-64, -30], [-68, -44], [-60, -57], [-42, -66], [-18, -68], [2, -63], [12, -52], [14, -22],
            [-20, -19], [-50, -22]]
    chest = [[-2, -61], [18, -58], [36, -52], [46, -44], [48, -34], [42, -24], [22, -18], [-2, -19]]
    part(r, "hips", (-24, -42)).poly(hips, "$fur", smooth=True)
    r.ellipse(-26, -63, 12, 2.2, "$fur.light", rotate=3, **NONE)
    r.draw("front")
    barrel = [[-10, -68], [10, -68], [23, -64], [30, -50], [23, -26], [-23, -26], [-30, -50], [-23, -64]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[31, -46], [27, -26], [12, -26], [24, -34], [29, -48]], "$fur.shade", smooth=True, **NONE)
    r.ellipse(-12, -64, 7, 1.8, "$fur.light", rotate=-6, **NONE).draw()
    part(r, "chest", (18, -40)).poly(chest, "$fur", smooth=True)
    r.draw("front")
    r.poly(sym([[0, -48], [20, -46], [24, -36], [20, -24], [0, -23]]), "$fur", smooth=True)
    r.poly(sym([[0, -34], [14, -33], [18, -26], [0, -24]]), "$leg", smooth=True, **NONE).draw()
    part(r, "neck", (44, -42))
    r.draw("front").draw()
    head = [[40, -42], [44, -50], [52, -54.5], [62, -54], [72, -48], [84, -40], [92, -34], [93, -31], [89, -29],
            [76, -28], [60, -29], [48, -32]]
    part(r, "head", (46, -42)).poly(head, "$face", smooth=True)
    r.poly([[52, -30.5], [64, -29.5], [78, -29.3], [86, -30], [76, -32.5], [60, -33]], "$face.shade", smooth=True,
           **NONE)
    r.poly([[92, -33.5], [84, -37.5], [74, -42], [62, -47], [50, -49.5], [43, -47.5], [44, -43], [54, -42.5],
            [66, -40], [78, -35.5], [88, -32]], "$mask", smooth=True, **NONE)
    r.ellipse(56, -52.5, 5, 1.2, "$face.light", rotate=-6, **NONE)
    r.ellipse(92, -32.5, 2.4, 2.2, "$nose", **NONE)
    r.line([[86, -29.6], [82, -29], [78, -29.6]], "$line", 1.5)
    r.draw("front")
    fh = sym([[0, -55], [10, -53], [15, -45], [14, -37], [8, -29], [4, -26], [0, -25.5]])
    r.poly(fh, "$face", smooth=True)
    for sx in (-1, 1):
        r.poly([[sx * 2, -30], [sx * 4, -31.5], [sx * 9, -41], [sx * 12, -50], [sx * 8, -52], [sx * 3.5, -42],
                [sx * 1.2, -33]], "$mask", smooth=True, **NONE)
    r.ellipse(-3, -51, 3.5, 1, "$face.light", rotate=-8, **NONE)
    r.ellipse(0, -29, 2.6, 2, "$nose", **NONE)
    r.line([[-3, -26.6], [0, -26], [3, -26.6]], "$line", 1.4)
    r.draw()
    eyes(r, 62, -44.5, (-7, 7), -42, lambda r_, x, y: D._eye_oval(r_, x, y, 34),
         lambda r_, x, y: D._blink(1.8)(r_, x, y, 28),
         lambda r_, x, y: r_.ellipse(x, y, 3.4, 3.8, "$socket", **NONE))
    part(r, "ear_l", (43, -50)).ellipse(42, -54, 4.5, 5, "$face.shade", rotate=-14)
    r.draw("front").ellipse(13, -52, 5, 5, "$face", rotate=14)
    r.ellipse(13.2, -51.6, 2.8, 3, "$mask", rotate=14, **NONE).draw()
    part(r, "ear_r", (47, -51)).ellipse(47, -55, 5, 5.5, "$face", rotate=-14)
    r.ellipse(47.3, -54.6, 2.8, 3.4, "$mask", rotate=-14, **NONE)
    r.draw("front").ellipse(-13, -52, 5, 5, "$face", rotate=-14)
    r.ellipse(-13.2, -51.6, 2.8, 3, "$mask", rotate=-14, **NONE).draw()
    pts = [(-64, -50), (-75, -48), (-84, -43)]
    w = [12, 10, 5]
    fpts = [(24, -32), (33, -30), (40, -23)]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).poly(seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=4), "$fur", smooth=True)
        r.draw("front").poly(seg(fpts[i], fpts[i + 1], w[i], w[i + 1], ext=4), "$fur.shade", smooth=True).draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        leg = "$leg.shade" if far else "$leg"
        fx, hx = 28 + dx, -36 + dx
        fxf = 10 if far else -10
        part(r, f"arm_upper_{s}", (fx, -34))
        r.poly([[fx - 9, -40], [fx + 8, -40], [fx + 6, -17], [fx - 5, -17]], leg, smooth=True)
        r.draw("front").poly(seg((fxf, -28), (fxf, -17), 8.5, 8, ext=2), "$leg", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -18)).poly(seg((fx, -19), (fx + 1, -6), 9.5, 8, ext=3), leg, smooth=True)
        r.draw("front").poly(seg((fxf, -17), (fxf, -6), 8.5, 7.5, ext=3), "$leg", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -6)).poly([[fx - 4, 0], [fx - 4, -7.5], [fx + 5, -7.5], [fx + 9, -2.5],
                                                 [fx + 9, 0]], leg, smooth=True)
        r.poly([[fx + 2.5, -4.4], [fx + 8.4, -1.4], [fx + 2.5, -0.9]], "$claw", **NONE)
        r.draw("front").poly([[fxf - 5, 0], [fxf - 4.5, -7], [fxf + 4.5, -7], [fxf + 5, 0]], "$leg",
                             smooth=True).draw()
        hfx = 18 if far else -18
        thigh = [[hx + 18, -56], [hx + 15, -36], [hx + 6, -21], [hx - 8, -19], [hx - 18, -30], [hx - 20, -46]]
        part(r, f"leg_upper_{s}", (hx, -40)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -26), (hfx, -17), 8, 7.5, ext=2), "$leg.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 2, -21)).poly(seg((hx - 2, -24), (hx - 4, -6), 10, 8, ext=3), leg,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -17), (hfx, -6), 7.5, 6.5, ext=3), "$leg.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx - 4, -6)).poly([[hx - 10, 0], [hx - 9.5, -7.5], [hx + 4, -7], [hx + 11, -2.5],
                                                 [hx + 11, 0]], leg, smooth=True)
        r.draw("front").poly([[hfx - 4.5, 0], [hfx - 4, -7], [hfx + 4, -7], [hfx + 4.5, 0]], "$leg.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=fpts)


COLOURS = {
    "rounded": {"fur": "#9aa3ad", "face": "#fff8ee", "mask": "#3a3f48", "socket": "#d9dde2", "leg": "#646a74",
                "nose": "#2b2118", "eye": "#2b2118", "line": "#2c323a"},
    "simple": {"fur": "#9aa3ad", "face": "#fff8ee", "mask": "#3a3f48", "socket": "#d9dde2", "leg": "#646a74",
               "nose": "#2b2118", "eye": "#2b2118", "line": "#4d5560"},
    "professional": {"fur": "#9b9ea3", "face": "#f4f1ea", "mask": "#34363a", "socket": "#d6d7d9",
                     "leg": "#646a74", "claw": "#e8e2d4", "nose": "#2e2a27", "eye": "#262b33",
                     "line": "#3a3d42"},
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
    """One style of the badger: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Badger", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r = DRAW[style](r)
    r.asset(size_cm=_size(r))
    r.data["description"] = (f"{style.capitalize()} grey badger, long and low, with a white head carried low, a black "
                             "stripe from the nose over each eye to the small white-rimmed ears, short black legs "
                             "and a short grey tail, side view facing right; front view; walks, trots, blinks, "
                             "talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "badger"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"badger-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
