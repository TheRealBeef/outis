#!/usr/bin/env python3
"""The beaver in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/chipmunk.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every
style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio
contours).

    python scripts/dev/assets/items/beaver.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/beaver.py --style simple --save  # check, and save when the self-check is clear

Beaver on all fours: a heavy chestnut body humped highest over the rump, short legs, a round head with small
round ears, a blunt tan muzzle, a dark nose and the orange front incisors (own part `teeth`), dark paws, and
the signature: a broad flat scaly paddle (own part `paddle`, another material than the fur) trailing low
behind on a short furry root (tail_1). Front view: the head over the chest, the incisors under the nose,
forelegs apart, hind paws peeking out wider, the paddle lying out to one side. Rig coords face right, y
down, ground at y 0; _r = near side (z > 0), _l = far side (shade tone, set back).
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

META = dict(id="beaver", name="beaver", emoji="1F9AB", group="animals_nature", subgroup="animal-mammal",
            tags=["beaver", "animal", "mammal", "rodent", "river", "wild"], kind="creature",
            template="quadruped", plan="paw", drawn="side", main="fur", tier=2)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "teeth": ("head", 5),
    "eye_r": ("head", 9), "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", -4),
    "paddle": ("tail_1", -5),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "paddle": -14, "ear_l": 3, "ear_r": 3, "teeth": 7}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}
TAIL = ("tail_1", "paddle")
EXTRA = ("teeth", "paddle")
REAL_H = 35


def part(r, pid, joint, z=None):
    parent, z0 = SKELETON[pid]
    std = None if pid in EXTRA else pid
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=std,
                  z=z0 if z is None else z)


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


def facets(cx, cy, rx, ry, n=8, rot=0.0, tilt=0.0):
    """A round thing as n flat facets (simple); tilt turns the whole outline (degrees)."""
    t = math.radians(tilt)
    out = []
    for i in range(n):
        a = math.radians(rot + 360 * i / n)
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append([round(cx + x * math.cos(t) - y * math.sin(t), 2), round(cy + x * math.sin(t) + y * math.cos(t), 2)])
    return out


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
    part(r, "hips", (-12, -42)).ellipse(-12, -44, 32, 27, "$fur")
    r.draw("front").ellipse(0, -40, 26, 24, "$fur").draw()
    part(r, "chest", (16, -38)).ellipse(16, -38, 21, 19, "$fur")
    r.draw("front").ellipse(0, -33, 20, 17, "$fur").draw()
    part(r, "neck", (30, -44))
    r.draw("front").draw()
    part(r, "head", (32, -48)).circle(38, -52, 16, "$fur")
    r.ellipse(52, -45, 10, 8.5, "$fur")
    r.ellipse(53, -42.5, 8, 5.5, "$belly", **NONE)
    r.ellipse(57.5, -48, 3.8, 3.2, "$nose", **NONE)
    r.line([[51, -38.5], [55, -37.5], [58.5, -39]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -52, 18, 16, "$fur")
    r.ellipse(0, -43, 10, 7, "$belly", **NONE)
    r.ellipse(0, -47.5, 4.6, 3.6, "$nose", **NONE)
    r.line([[-4.5, -42], [0, -40.5], [4.5, -42]], "$line", 2.6)
    r.draw()
    eyes(r, 45, -56, (-8, 8), -56, lambda r_, x, y: RD.eye(r_, x, y, 3.6, 4.6),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.6))
    part(r, "teeth", (56, -38)).rect(53.5, -40, 6, 7, "$teeth", r=1.6)
    r.draw("front").rect(-3.5, -41, 7, 7, "$teeth", r=1.6).draw()
    part(r, "ear_l", (27, -63)).circle(26, -65, 5.8, "$fur.shade")
    r.draw("front").circle(14, -64, 6.5, "$fur").circle(14, -64, 3.2, "$inner", **NONE).draw()
    part(r, "ear_r", (31, -63)).circle(31, -65.5, 6.2, "$fur").circle(31.3, -65.2, 3.2, "$inner", **NONE)
    r.draw("front").circle(-14, -64, 6.5, "$fur").circle(-14, -64, 3.2, "$inner", **NONE).draw()
    part(r, "tail_1", (-38, -30)).capsule([-38, -30], [-50, -20], 7, 6, "$fur.shade")
    r.draw("front").capsule([14, -20], [24, -12], 6, 5.5, "$fur").draw()
    part(r, "paddle", (-48, -21)).ellipse(-68, -15, 22, 9.5, "$tail", rotate=-12)
    r.draw("front").ellipse(36, -9, 14, 6, "$tail", rotate=8).draw()
    RD.quad_legs(r, fx=18, hx=-18, top_f=-30, top_h=-38, X=0, limb=6, low="$fur", paw="$paw", knee=-21,
                 thigh=(15, 14), front_sep=12, hind_sep=22)
    r.data["merge_outline"] = ["leg_upper_r"]
    fz = dict(RD.QUAD_FRONT_Z)
    fz.update({"ear_l": 3, "ear_r": 3, "tail_1": -14, "paddle": -14, "teeth": 7, "arm_upper_l": 3, "arm_upper_r": 3,
               "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3})
    return front_view(r, fz, [(14, -20), (24, -12)])


# ── simple: straight-sided faceted blocks, tapered quad legs, flat paws, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[-44, -24], [-47, -40], [-41, -57], [-26, -68], [-8, -69], [6, -62], [12, -22], [-18, -17],
            [-36, -18]]
    chest = [[-2, -60], [12, -57], [25, -48], [30, -36], [26, -24], [14, -18], [-2, -18]]
    part(r, "hips", (-14, -42)).poly(hips, "$fur")
    _, dark = chord_split(hips, (-52, -22), (16, -40), least=4)
    if dark:
        r.poly(dark, "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-14, -52], [14, -52], [25, -46], [28, -36], [22, -22], [-22, -22], [-28, -36], [-25, -46]]
    r.poly(barrel, "$fur")
    _, fdark = chord_split(barrel, (-10, -18), (30, -44), least=4)
    if fdark:
        r.poly(fdark, "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (14, -38)).poly(chest, "$fur")
    _, cdark = chord_split(chest, (4, -20), (34, -36), least=4)
    if cdark:
        r.poly(cdark, "$fur.shade", **NONE)
    r.draw("front").draw()
    part(r, "neck", (28, -46))
    r.draw("front").draw()
    head = [[22, -50], [24, -60], [33, -67], [45, -66], [53, -58], [60, -54], [63, -47], [60, -40], [50, -37],
            [36, -38], [26, -42]]
    part(r, "head", (30, -46)).poly(head, "$fur")
    _, hdark = chord_split(head, (30, -32), (66, -52), least=4)
    if hdark:
        r.poly(hdark, "$fur.shade", **NONE)
    r.poly([[46, -47], [57, -48], [60, -43], [56, -39.5], [47, -40]], "$belly", **NONE)
    r.poly([[55.5, -53], [59.5, -51.5], [59, -47.5], [55, -48.5]], "$nose", **NONE)
    r.line([[49, -40.5], [53, -39.5], [57, -41]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -67], [10, -66], [17, -60], [19, -50], [15, -42], [7, -37], [0, -36]])
    r.poly(fh, "$fur")
    r.poly(sym([[0, -47], [8, -46.5], [10, -42], [6, -38.5], [0, -38]]), "$belly", **NONE)
    r.poly([[-4, -50], [4, -50], [3.5, -46], [-3.5, -46]], "$nose", **NONE)
    r.line([[-4.5, -41.5], [0, -40.5], [4.5, -41.5]], "$line", 2.4)
    r.draw()
    eyes(r, 44, -55, (-8, 8), -56, lambda r_, x, y: D._eye_plain(r_, x, y, 40),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 40))
    part(r, "teeth", (54, -39)).poly([[51.5, -40], [57.5, -40], [57.5, -34.5], [51.5, -34.5]], "$teeth")
    r.draw("front").poly([[-3.5, -38.5], [3.5, -38.5], [3.5, -33], [-3.5, -33]], "$teeth").draw()
    part(r, "ear_l", (27, -62)).poly(facets(26, -65, 5.8, 6, 6, 0), "$fur.shade")
    r.draw("front").poly(facets(13, -64, 6.5, 6.5, 6, 0), "$fur")
    r.poly(facets(13, -64, 3.4, 3.4, 6, 0), "$inner", **NONE).draw()
    part(r, "ear_r", (31, -63)).poly(facets(31, -66, 6.2, 6.4, 6, 0), "$fur")
    r.poly(facets(31.3, -65.6, 3.3, 3.4, 6, 0), "$inner", **NONE)
    r.draw("front").poly(facets(-13, -64, 6.5, 6.5, 6, 0), "$fur")
    r.poly(facets(-13, -64, 3.4, 3.4, 6, 0), "$inner", **NONE).draw()
    part(r, "tail_1", (-40, -28)).poly(seg((-40, -28), (-52, -19), 12, 10, ext=4), "$fur.shade")
    r.draw("front").poly(seg((14, -20), (24, -12), 10, 9, ext=3), "$fur").draw()
    paddle = facets(-70, -14, 23, 9.5, 8, 22.5, tilt=-12)
    part(r, "paddle", (-50, -20)).poly(paddle, "$tail")
    _, tdark = chord_split(paddle, (-96, -2), (-46, -14), least=4)
    if tdark:
        r.poly(tdark, "$tail.shade", **NONE)
    r.draw("front").poly(facets(36, -9, 14, 6, 8, 22.5, tilt=8), "$tail").draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 18 + dx, -22 + dx
        fxf = 10 if far else -10
        part(r, f"arm_upper_{s}", (fx, -34)).poly(seg((fx, -38), (fx, -21), 12, 10, ext=4), fill)
        r.draw("front").poly(seg((fxf, -32), (fxf, -20), 10.5, 10, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -21)).poly(seg((fx, -21), (fx + 1, -7), 10, 8.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -20), (fxf, -7), 10, 9, ext=3), "$fur").draw()
        part(r, f"hand_{s}", (fx + 1, -7)).poly([[fx - 4, 0], [fx - 3.5, -8], [fx + 5, -8], [fx + 9, -3],
                                                 [fx + 9, 0]], paw)
        r.draw("front").poly([[fxf - 6, 0], [fxf - 5.5, -7.5], [fxf + 5.5, -7.5], [fxf + 6, 0]], "$paw").draw()
        hfx = 22 if far else -22
        thigh = [[hx + 14, -56], [hx + 12, -38], [hx + 6, -23], [hx - 6, -23], [hx - 16, -36], [hx - 17, -50]]
        part(r, f"leg_upper_{s}", (hx, -40)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -34), (hfx, -21), 11, 10, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -23)).poly(seg((hx, -25), (hx + 1, -7), 10, 8.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -21), (hfx, -7), 10, 9, ext=3), "$fur.shade").draw()
        part(r, f"foot_{s}", (hx + 1, -7)).poly([[hx - 6, 0], [hx - 5.5, -8], [hx + 8, -8], [hx + 14, -3],
                                                 [hx + 14, 0]], paw)
        r.draw("front").poly([[hfx - 6.5, 0], [hfx - 6, -7.5], [hfx + 6, -7.5], [hfx + 6.5, 0]],
                             "$paw.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=[(14, -20), (24, -12)])


# ── professional: real beaver contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[-48, -24], [-54, -38], [-50, -54], [-36, -67], [-16, -72], [4, -68], [16, -58], [18, -18],
            [-14, -13], [-38, -15]]
    chest = [[-4, -64], [14, -60], [30, -52], [40, -42], [42, -30], [36, -20], [20, -15], [-4, -15]]
    part(r, "hips", (-18, -42)).poly(hips, "$fur", smooth=True)
    r.poly([[-46, -21], [-38, -15], [-14, -13], [14, -15], [14, -22], [-14, -21], [-36, -22], [-50, -30]],
           "$fur.shade", smooth=True, **NONE)
    r.ellipse(-22, -66, 10, 2.2, "$fur.light", rotate=-8, **NONE)
    r.draw("front")
    barrel = [[-14, -50], [14, -50], [24, -44], [28, -34], [23, -20], [-23, -20], [-28, -34], [-24, -44]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[27.5, -36], [23, -21], [8, -21], [20, -27], [25.5, -38]], "$fur.shade", smooth=True, **NONE).draw()
    part(r, "chest", (16, -40)).poly(chest, "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "neck", (32, -44))
    r.draw("front").draw()
    head = [[32, -48], [35, -55], [43, -60], [53, -60], [60, -55], [66, -50], [69, -45], [66, -40], [58, -37],
            [46, -36], [36, -40]]
    part(r, "head", (36, -46)).poly(head, "$fur", smooth=True)
    r.poly([[54, -44], [63, -46], [68, -43], [65, -39.5], [58, -37.5], [53, -38.5], [52, -41]], "$belly",
           smooth=True)
    r.ellipse(44, -57.5, 5, 1.4, "$fur.light", rotate=-10, **NONE)
    r.ellipse(66, -46.6, 2.6, 2.1, "$nose", **NONE)
    r.line([[65, -40.2], [61, -39.5], [57.5, -40]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -60], [9, -59], [15, -53], [17, -45], [13, -39], [6, -35], [0, -34]])
    r.poly(fh, "$fur", smooth=True)
    r.poly(sym([[0, -44], [7, -44], [9, -39.5], [5, -36], [0, -35.5]]), "$belly", smooth=True)
    r.ellipse(-5, -56.5, 4.5, 1.3, "$fur.light", rotate=-10, **NONE)
    r.ellipse(0, -46, 3.2, 2.3, "$nose", **NONE)
    r.line([[-3.5, -39.5], [0, -38.8], [3.5, -39.5]], "$line", 1.6)
    r.draw()
    eyes(r, 50, -51, (-6.5, 6.5), -51, lambda r_, x, y: D._eye_oval(r_, x, y, 36),
         lambda r_, x, y: D._blink(2)(r_, x, y, 32))
    part(r, "teeth", (61, -38)).poly([[59, -39], [63.5, -39], [63.2, -33.5], [59.3, -33.5]], "$teeth")
    r.draw("front").poly([[-3, -37], [3, -37], [2.8, -31.5], [-2.8, -31.5]], "$teeth").draw()
    part(r, "ear_l", (35, -56)).ellipse(34, -58, 3.8, 4.2, "$fur.shade")
    r.draw("front").ellipse(12, -57, 4.2, 4.4, "$fur").ellipse(12, -57, 2.2, 2.4, "$inner", **NONE).draw()
    part(r, "ear_r", (39, -57)).ellipse(39, -59, 4.2, 4.6, "$fur").ellipse(39.3, -58.6, 2.2, 2.6, "$inner", **NONE)
    r.draw("front").ellipse(-12, -57, 4.2, 4.4, "$fur").ellipse(-12, -57, 2.2, 2.6, "$inner", **NONE).draw()
    part(r, "tail_1", (-46, -26)).poly(seg((-46, -26), (-60, -16), 12, 9, ext=4), "$fur", smooth=True)
    r.draw("front").poly(seg((14, -18), (24, -10), 9, 8, ext=3), "$fur", smooth=True).draw()
    paddle = [[-58, -20], [-66, -24], [-80, -25], [-94, -21], [-102, -14], [-100, -7], [-90, -4], [-76, -5],
              [-64, -9], [-57, -14]]
    part(r, "paddle", (-58, -17)).poly(paddle, "$tail", smooth=True)
    r.poly([[-62, -11], [-76, -7], [-90, -6], [-99, -9], [-100, -7], [-90, -4], [-76, -5], [-64, -9]],
           "$tail.shade", smooth=True, **NONE)
    r.ellipse(-82, -21, 9, 1.6, "$tail.light", rotate=-3, **NONE)
    r.draw("front").ellipse(34, -8, 12, 4.8, "$tail", rotate=8).draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        fx, hx = 26 + dx, -26 + dx
        fxf = 10 if far else -10
        part(r, f"arm_upper_{s}", (fx, -34))
        r.poly([[fx - 7, -40], [fx + 6, -40], [fx + 4, -18], [fx - 4, -18]], fill, smooth=True)
        r.draw("front").poly(seg((fxf, -32), (fxf, -18), 9, 8, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -19)).poly(seg((fx, -20), (fx + 1, -6), 7.5, 6, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -18), (fxf, -6), 8, 7, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -6)).poly([[fx - 3, 0], [fx - 3, -7], [fx + 4, -7], [fx + 9, -2.5],
                                                 [fx + 9, 0]], paw, smooth=True)
        r.draw("front").poly([[fxf - 5, 0], [fxf - 4.5, -6.5], [fxf + 4.5, -6.5], [fxf + 5, 0]], "$paw",
                             smooth=True).draw()
        hfx = 21 if far else -21
        thigh = [[hx + 20, -60], [hx + 17, -38], [hx + 8, -20], [hx - 8, -18], [hx - 20, -30], [hx - 22, -48]]
        part(r, f"leg_upper_{s}", (hx, -40)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -32), (hfx, -18), 9, 8, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 2, -20)).poly(seg((hx - 2, -21), (hx - 4, -6), 8, 6.5, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -18), (hfx, -6), 8, 7, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx - 4, -6)).poly([[hx - 10, 0], [hx - 9.5, -7], [hx + 4, -6.5], [hx + 13, -3],
                                                 [hx + 14, 0]], paw, smooth=True)
        r.draw("front").poly([[hfx - 5.5, 0], [hfx - 5, -6.5], [hfx + 5, -6.5], [hfx + 5.5, 0]], "$paw.shade",
                             smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts=[(14, -18), (24, -10)])


COLOURS = {
    "rounded": {"fur": "#bb6a2c", "belly": "#f3c890", "tail": "#6e5a4e", "teeth": "#ff9a2e", "inner": "#7a3f18",
                "nose": "#3a2418", "paw": "#6b4a35", "eye": "#2b2118", "line": "#4a2410"},
    "simple": {"fur": "#c47438", "belly": "#f3c890", "tail": "#6e5a4e", "teeth": "#ff9a2e", "inner": "#7a3f18",
               "nose": "#3a2418", "paw": "#6b4a35", "eye": "#2b2118", "line": "#7a4220"},
    "professional": {"fur": "#975f3c", "belly": "#cf9f6e", "tail": "#5e524c", "teeth": "#d9843a",
                     "inner": "#6e4028", "nose": "#2e221b", "paw": "#6e5444", "eye": "#262b33", "line": "#3e2616"},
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
    """One style of the beaver: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Beaver", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r = DRAW[style](r)
    r.asset(size_cm=_size(r))
    r.data["description"] = (f"{style.capitalize()} chestnut-brown beaver with a tan muzzle, orange front teeth, "
                             "small round ears, dark paws and a broad flat paddle tail trailing low behind, side "
                             "view facing right; front view; walks, trots, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "beaver"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"beaver-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
