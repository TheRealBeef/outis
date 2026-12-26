#!/usr/bin/env python3
"""The crocodile in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/hamster.py. Quadruped template, plan paw (sprawling four-legged walk), the tail a two-piece spine
chain (tail_1, tail_2; the 24-part budget) so lizard-like reptiles retarget the same bones. Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies.

    python scripts/dev/assets/items/crocodile.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/crocodile.py --style simple --save  # check, and save when the self-check is clear

Long low body on short splayed legs, a long snout with white teeth over the lip, a hinged lower jaw (part jaw;
states closed / open: the jaw drops and the pink mouth inside shows; the inside is a jaw shape hidden under the
skull at rest), eye bumps on top of the head, ridge bumps along the back, a long tapering tail. Front view: the wide
snout end-on under the two eye bumps, legs splayed out. Colour variant brown recolours the whole hide.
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

from outis_anim import Rig, chord_split, in_px  # noqa: E402

META = dict(id="crocodile", name="crocodile", emoji="1F40A", group="animals_nature", subgroup="animal-reptile",
            tags=["crocodile", "alligator", "animal", "reptile", "wild"], kind="creature", template="quadruped",
            plan="paw", drawn="side", main="fur", tier=1)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 7), "jaw": ("head", 5),
    "eye_r": ("head", 9), "ear_l": ("head", 3), "ear_r": ("head", 8),
    "tail_1": ("hips", -4), "tail_2": ("tail_1", -5),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"head": 30, "jaw": 29, "eye_r": 32, "ear_l": 3, "ear_r": 3,
           "arm_upper_l": 12, "arm_upper_r": 12, "arm_lower_l": 13, "arm_lower_r": 13, "hand_l": 14, "hand_r": 14,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -11, "leg_lower_r": -11, "foot_l": -10,
           "foot_r": -10, "tail_1": -20, "tail_2": -21}
TAIL = ("tail_1", "tail_2")
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}
JAW_OPEN = {}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z)


def front_view(r, fj=None):
    """fj: {part: (x, y)} pivots where the front view draws them (tail pieces, legs)."""
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_Z[p["id"]]} if p["id"] in FRONT_Z else {})}
            if fj and p["id"] in fj:
                pose[p["id"]].update({"joint_x": fj[p["id"]][0], "joint_y": fj[p["id"]][1]})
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


def facets(cx, cy, rx, ry, n=8, rot=22.5):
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


def empty_ears(r, at):
    """No outer ears on a crocodile: the standard ear joints with empty drawings (every clip finds them)."""
    for s in ("l", "r"):
        part(r, f"ear_{s}", at)
        r.draw("front").draw()


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    sm = {"smooth": True}
    part(r, "hips", (-14, -46)).ellipse(-14, -46, 30, 20, "$fur")
    for x, y in ((-34, -60), (-20, -64), (-5, -64)):
        r.circle(x, y, 5.5, "$fur")
    r.draw("front").ellipse(0, -38, 30, 20, "$fur").draw()
    part(r, "chest", (18, -46)).ellipse(20, -45, 26, 19, "$fur")
    r.circle(11, -62, 5, "$fur")
    r.ellipse(18, -35, 18, 4.5, "$belly", **NONE)
    r.draw("front").ellipse(0, -40, 27, 15, "$fur").draw()
    part(r, "neck", (44, -50))
    r.draw("front").draw()
    part(r, "head", (46, -52)).ellipse(54, -53, 17, 14, "$fur")
    r.capsule((62, -52), (98, -50), 11, 9.5, "$fur")
    r.circle(54, -63, 8, "$fur")
    r.ellipse(99, -56, 5, 4.5, "$fur")
    r.ellipse(101, -57, 3.4, 3.2, "$nose", **NONE)
    for x in (72, 84, 95):
        r.poly([[x - 4, -42.5], [x + 4, -42.5], [x, -36.5]], "$tooth", **sm)
    r.line([[101, -41], [62, -41]], "$line", 2.8)
    r.draw("front")
    r.ellipse(0, -52, 25, 13, "$fur")
    r.circle(-9, -62, 6.5, "$fur").circle(9, -62, 6.5, "$fur")
    r.ellipse(0, -50, 12, 8, "$fur")
    r.ellipse(-4.5, -54, 2.8, 2.6, "$nose", **NONE).ellipse(4.5, -54, 2.8, 2.6, "$nose", **NONE)
    for x in (-17, 17):
        r.poly([[x - 3.5, -43.5], [x + 3.5, -43.5], [x, -38]], "$tooth", **sm)
    r.line([[-19, -42], [19, -42]], "$line", 2.8)
    r.draw()

    def eye(r_, x, y):
        r_.ellipse(x, y, 4, 5, "$eye", **NONE).circle(x + 1.4, y - 2, 3.1, "#ffffff", **NONE)
    eyes(r, 56, -64, (-9, 9), -63, eye, lambda r_, x, y: RD.closed_eye(r_, x, y, 4))
    empty_ears(r, (50, -60))
    part(r, "jaw", (50, -44)).capsule((56, -43), (96, -41), 8.5, 7, "$fur")
    r.poly([[50, -44], [94, -44], [94, -56], [52, -47]], "$mouth", **sm)
    r.draw("front").ellipse(0, -39, 22, 7.5, "$fur")
    r.poly(sym([[0, -50], [16, -50], [18, -45], [0, -44]]), "$mouth", **sm).draw()
    JAW_OPEN["rounded"] = (15, 6)
    tl = [((-40, -48), (-64, -49), 13, 11), ((-62, -49), (-90, -63), 10.5, 5)]
    for pid, (a, b, w0, w1) in zip(TAIL, tl):
        part(r, pid, a).capsule(a, b, w0, w1, "$fur")
        if pid == "tail_1":
            r.circle(-54, -58, 4.5, "$fur")
        r.draw("front").capsule((0, -44), (0, -46), 6, 5, "$fur").draw()
    fj = {}
    for s, dx, far in (("l", -6, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        sx = 1 if far else -1
        fx, hx = 26 + dx, -24 + dx
        part(r, f"arm_upper_{s}", (fx, -36)).capsule((fx, -38), (fx + 1, -24), 8, 7.5, fill)
        r.draw("front").capsule((sx * 19, -38), (sx * 25, -25), 7.5, 7, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx + 1, -24)).capsule((fx + 1, -24), (fx + 2, -6), 7.5, 7, fill)
        r.draw("front").capsule((sx * 25, -25), (sx * 27, -6), 7, 6.5, "$fur").draw()
        part(r, f"hand_{s}", (fx + 2, -6)).ellipse(fx + 6, -5, 9.5, 5, fill)
        r.draw("front").ellipse(sx * 29, -5, 8.5, 5, "$fur").draw()
        fj.update({f"arm_upper_{s}": (sx * 19, -38), f"arm_lower_{s}": (sx * 25, -25), f"hand_{s}": (sx * 27, -6)})
        part(r, f"leg_upper_{s}", (hx, -40)).ellipse(hx - 2, -34, 15, 12.5, fill, rotate=-15)
        r.draw("front").capsule((sx * 22, -38), (sx * 29, -25), 7.5, 7, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 4, -24)).capsule((hx - 4, -25), (hx - 3, -6), 7.5, 7, fill)
        r.draw("front").capsule((sx * 29, -25), (sx * 32, -6), 7, 6.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx - 3, -6)).ellipse(hx + 1, -5, 9.5, 5, fill)
        r.draw("front").ellipse(sx * 34, -5, 8.5, 5, "$fur.shade").draw()
        fj.update({f"leg_upper_{s}": (sx * 22, -38), f"leg_lower_{s}": (sx * 29, -25), f"foot_{s}": (sx * 32, -6)})
    for pid in TAIL:
        fj[pid] = (0, -45)
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fj)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat feet, one chord shade ───

def chorded(r, pts, fill, a, b):
    r.poly(pts, fill)
    _lit, dark = chord_split(pts, a, b, least=4)
    if dark:
        r.poly(dark, fill + ".shade", **NONE)
    return r


def draw_simple(r):
    import dog as D
    hips = [[-56, -34], [-56, -50], [-44, -61], [-22, -66], [4, -64], [10, -28], [-26, -25], [-48, -28]]
    chest = [[-6, -64], [22, -63], [40, -58], [48, -49], [46, -35], [36, -28], [-6, -25]]
    part(r, "hips", (-20, -46))
    chorded(r, hips, "$fur", (-64, -26), (20, -40))
    for x, yt in ((-40, -62), (-26, -65)):
        r.poly([[x - 5, yt + 3], [x, yt - 6], [x + 5, yt + 3]], "$fur")
    r.draw("front")
    chorded(r, [[-26, -58], [26, -58], [32, -46], [28, -22], [-28, -22], [-32, -46]], "$fur", (-10, -16), (40, -50))
    r.draw()
    part(r, "chest", (18, -46))
    chorded(r, chest, "$fur", (-6, -26), (52, -44))
    r.poly([[2, -37], [36, -37], [32, -31], [4, -30]], "$belly", **NONE)
    r.poly([[-17, -62], [-12, -71], [-7, -63]], "$fur")
    r.draw("front").draw()
    part(r, "neck", (44, -50))
    r.draw("front").draw()
    head = [[38, -44], [38, -58], [46, -64], [68, -63], [78, -58], [108, -56], [114, -58], [120, -53], [120, -47],
            [114, -43], [46, -41]]
    part(r, "head", (46, -52))
    chorded(r, head, "$fur", (38, -38), (122, -50))
    r.poly(facets(56, -62, 7, 7, 8), "$fur")
    r.poly([[109, -54], [115, -54], [115, -48], [109, -48]], "$nose", **NONE)
    for x in (66, 78, 90, 102):
        r.poly([[x - 3.5, -43], [x + 3.5, -43], [x, -37]], "$tooth")
    r.line([[118, -44], [60, -44]], "$line", 3)
    r.draw("front")
    fh = sym([[0, -62], [20, -62], [27, -54], [27, -46], [21, -43], [0, -43]])
    chorded(r, fh, "$fur", (-30, -40), (32, -54))
    r.poly(facets(-9, -62, 5.5, 5.5, 8), "$fur").poly(facets(9, -62, 5.5, 5.5, 8), "$fur")
    r.poly(sym([[0, -58], [9, -57], [12, -51], [9, -46], [0, -46]]), "$fur")
    r.poly([[-7, -55], [-2.5, -55], [-2.5, -51.5], [-7, -51.5]], "$nose", **NONE)
    r.poly([[2.5, -55], [7, -55], [7, -51.5], [2.5, -51.5]], "$nose", **NONE)
    for x in (-17, 17):
        r.poly([[x - 3, -45], [x + 3, -45], [x, -40]], "$tooth")
    r.line([[-22, -45], [22, -45]], "$line", 3)
    r.draw()
    eyes(r, 58, -63, (-9, 9), -62, lambda r_, x, y: D._eye_plain(r_, x, y, 36),
         lambda r_, x, y: D._blink(3)(r_, x, y, 36))
    empty_ears(r, (50, -60))
    jaw = [[48, -47], [114, -47], [120, -43], [116, -37], [62, -34], [48, -38]]
    part(r, "jaw", (50, -46))
    chorded(r, jaw, "$fur", (50, -30), (122, -42))
    r.poly([[50, -46], [100, -46], [100, -55], [52, -48]], "$mouth")
    r.draw("front")
    r.poly(sym([[0, -46], [22, -46], [24, -40], [16, -35], [0, -35]]), "$fur")
    r.poly(sym([[0, -53], [19, -53], [21, -48], [0, -47]]), "$mouth").draw()
    JAW_OPEN["simple"] = (11, 6)
    tl = [((-52, -46), (-80, -44), 22, 17), ((-78, -44), (-116, -54), 16, 2.5)]
    for i, (pid, (a, b, w0, w1)) in enumerate(zip(TAIL, tl)):
        part(r, pid, a).poly(seg(a, b, w0, w1, ext=4), "$fur")
        if True:
            t = 0.5 - 0.25 * i
            mx_ = a[0] + (b[0] - a[0]) * t
            my_ = a[1] + (b[1] - a[1]) * t - (w0 + (w1 - w0) * t) / 2
            r.poly([[mx_ - 5, my_ + 3], [mx_, my_ - 6], [mx_ + 5, my_ + 3]], "$fur")
        r.draw("front").poly(seg((0, -44), (0, -48), 8, 6), "$fur").draw()
    fj = {}
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        sx = 1 if far else -1
        fx, hx = 28 + dx, -30 + dx
        part(r, f"arm_upper_{s}", (fx, -36)).poly(seg((fx, -40), (fx + 1, -23), 14, 12, ext=3), fill)
        r.draw("front").poly(seg((sx * 19, -40), (sx * 26, -25), 13, 11), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx + 1, -23)).poly(seg((fx + 1, -23), (fx + 2, -7), 12, 10, ext=3), fill)
        r.draw("front").poly(seg((sx * 26, -25), (sx * 28, -7), 11, 9.5), "$fur").draw()
        part(r, f"hand_{s}", (fx + 2, -7)).poly([[fx - 4, 0], [fx - 3.5, -9], [fx + 7, -9], [fx + 13, -3],
                                                 [fx + 13, 0]], fill)
        r.draw("front").poly([[sx * 28 - 7, 0], [sx * 28 - 6, -8], [sx * 28 + 6, -8], [sx * 28 + 7, 0]],
                             "$fur").draw()
        fj.update({f"arm_upper_{s}": (sx * 19, -40), f"arm_lower_{s}": (sx * 26, -25), f"hand_{s}": (sx * 28, -7)})
        thigh = [[hx + 14, -54], [hx + 12, -36], [hx + 6, -23], [hx - 8, -23], [hx - 16, -36], [hx - 14, -50]]
        part(r, f"leg_upper_{s}", (hx, -42)).poly(thigh, fill)
        r.draw("front").poly(seg((sx * 23, -40), (sx * 31, -25), 12, 10.5), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 2, -23)).poly(seg((hx - 2, -24), (hx - 1, -7), 12, 10, ext=3), fill)
        r.draw("front").poly(seg((sx * 31, -25), (sx * 33, -7), 10.5, 9.5), "$fur.shade").draw()
        part(r, f"foot_{s}", (hx - 1, -7)).poly([[hx - 7, 0], [hx - 6.5, -9], [hx + 5, -9], [hx + 11, -3],
                                                 [hx + 11, 0]], fill)
        r.draw("front").poly([[sx * 34 - 7, 0], [sx * 34 - 6, -8], [sx * 34 + 6, -8], [sx * 34 + 7, 0]],
                             "$fur.shade").draw()
        fj.update({f"leg_upper_{s}": (sx * 23, -40), f"leg_lower_{s}": (sx * 31, -25), f"foot_{s}": (sx * 33, -7)})
    for pid in TAIL:
        fj[pid] = (0, -46)
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fj)


# ── professional: the real crocodile's long low contour, thin ink, colour edges, one shade + gloss ───

def scute(r, x, y, rx, ry):
    """A ridge scute: a hide bump on the silhouette with a darker stroke-none top inside it."""
    r.ellipse(x, y, rx, ry, "$fur")
    r.ellipse(x, y + ry * 0.1, max(2.1, rx * 0.62), max(2.1, ry * 0.7), "$ridge", **NONE)


def draw_professional(r):
    sm = {"smooth": True}
    hips = [[-70, -34], [-66, -46], [-46, -54], [-18, -57], [10, -55], [16, -26], [-24, -23], [-56, -26]]
    chest = [[-8, -55], [22, -54], [44, -50], [54, -44], [52, -34], [40, -27], [-8, -24]]
    part(r, "hips", (-26, -42)).poly(hips, "$fur", **sm)
    r.poly([[-68, -33], [-56, -26], [-24, -23], [14, -25], [14, -31], [-24, -30], [-56, -32]], "$fur.shade", **sm,
           **NONE)
    r.ellipse(-30, -51.5, 14, 2.2, "$fur.light", rotate=-4, **NONE)
    for x, y in ((-56, -50.5), (-42, -55), (-28, -56.5), (-14, -57)):
        scute(r, x, y, 4.2, 3)
    r.draw("front")
    r.poly(sym([[0, -54], [18, -53], [27, -46], [27, -30], [20, -21], [0, -20]]), "$fur", **sm).draw()
    part(r, "chest", (20, -42)).poly(chest, "$fur", **sm)
    r.poly([[-6, -31], [40, -31], [48, -34], [40, -27], [-8, -24]], "$belly", **sm)
    scute(r, 0, -55.5, 4, 2.8)
    r.draw("front").draw()
    part(r, "neck", (48, -46))
    r.draw("front").draw()
    head = [[44, -42], [44, -52], [52, -57], [74, -56], [86, -52], [124, -49], [132, -50], [138, -47], [138, -43],
            [130, -40], [56, -39]]
    part(r, "head", (50, -46)).poly(head, "$fur", **sm)
    r.ellipse(64, -56, 8, 4, "$fur", rotate=-6)
    r.ellipse(133, -49, 4.5, 3, "$fur")
    r.poly([[56, -43], [128, -44], [132, -40.5], [56, -39.2]], "$fur.shade", **sm, **NONE)
    r.ellipse(96, -48.5, 10, 2, "$fur.light", rotate=-3, **NONE)
    r.ellipse(134, -49.5, 2.2, 2.1, "$nose", **NONE)
    for x in (80, 95, 110, 124):
        r.poly([[x - 3.2, -42], [x + 3.2, -42], [x, -36.5]], "$tooth")
    r.line([[134, -41], [66, -41]], "$line", 2)
    r.draw("front")
    r.poly(sym([[0, -56], [14, -55], [19, -50], [19, -44], [14, -41], [0, -41]]), "$fur", **sm)
    r.ellipse(-7, -57, 5, 3.5, "$fur").ellipse(7, -57, 5, 3.5, "$fur")
    r.ellipse(-6, -51.5, 4, 2, "$fur.light", **NONE)
    r.poly(sym([[0, -56], [7, -55.5], [9, -50], [7, -46], [0, -45]]), "$fur", **sm)
    r.ellipse(-3, -52.5, 2.2, 2.1, "$nose", **NONE).ellipse(3, -52.5, 2.2, 2.1, "$nose", **NONE)
    for x in (-13, 13):
        r.poly([[x - 2.2, -42.5], [x + 2.2, -42.5], [x, -38.5]], "$tooth")
    r.line([[-15, -42], [15, -42]], "$line", 2)
    r.draw()

    def eye(r_, x, y):
        r_.ellipse(x, y, 2.6, 3.4, "$eye", **NONE).circle(x + 0.9, y - 1.2, 2.1, "#ffffff", **NONE)

    def blink(r_, x, y):
        r_.line([[x - 3, y], [x, y + 1.6], [x + 3, y]], "$eye", 2.1)
    eyes(r, 66, -56, (-7, 7), -57.5, eye, blink)
    empty_ears(r, (56, -54))
    jaw = [[52, -42], [132, -43], [138, -41], [132, -36], [70, -32], [52, -34]]
    part(r, "jaw", (54, -41)).poly(jaw, "$fur", **sm)
    r.poly([[62, -36], [128, -38.5], [132, -36], [70, -32], [56, -33.5]], "$belly", **sm)
    r.poly([[54, -41], [100, -41], [100, -50], [56, -42.5]], "$mouth")
    r.draw("front")
    r.poly(sym([[0, -43], [16, -43], [17, -39], [11, -35], [0, -34.5]]), "$fur", **sm)
    r.poly(sym([[0, -38], [10, -38], [8, -35.5], [0, -35]]), "$belly", **sm)
    r.poly(sym([[0, -50], [13, -50], [15, -46], [0, -45]]), "$mouth", **sm).draw()
    JAW_OPEN["professional"] = (11, 5)
    tl = [((-62, -42), (-102, -38), 20, 15), ((-100, -38), (-168, -37), 15, 2)]
    for i, (pid, (a, b, w0, w1)) in enumerate(zip(TAIL, tl)):
        part(r, pid, a).poly(seg(a, b, w0, w1, ext=6), "$fur", **sm)
        for t in ((0.3, 0.75) if i == 0 else (0.2, 0.45)):
            cx = a[0] + (b[0] - a[0]) * t
            cy = a[1] + (b[1] - a[1]) * t - (w0 + (w1 - w0) * t) / 2 + 0.8
            scute(r, cx, cy, 3.6 - i * 0.5, 2.6 - i * 0.3)
        r.draw("front").poly(seg((0, -40), (0, -44), 8, 6), "$fur", **sm).draw()
    fj = {}
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        sx = 1 if far else -1
        fx, hx = 30 + dx, -38 + dx
        part(r, f"arm_upper_{s}", (fx, -36)).poly(seg((fx, -40), (fx - 3, -20), 12, 8, ext=2), fill, **sm)
        r.draw("front").poly(seg((sx * 17, -40), (sx * 25, -22), 10, 7.5), "$fur", **sm).draw()
        part(r, f"arm_lower_{s}", (fx - 3, -20)).poly(seg((fx - 3, -21), (fx + 2, -5), 8, 6, ext=3), fill, **sm)
        r.draw("front").poly(seg((sx * 25, -22), (sx * 27, -5), 7.5, 6), "$fur", **sm).draw()
        part(r, f"hand_{s}", (fx + 2, -5)).poly([[fx - 3, 0], [fx - 2, -6], [fx + 6, -6], [fx + 12, -2],
                                                 [fx + 13, 0]], fill, **sm)
        r.draw("front").poly([[sx * 27 - 6, 0], [sx * 27 - 4, -5], [sx * 27 + 4, -5], [sx * 27 + 6, 0]], "$fur",
                             **sm).draw()
        fj.update({f"arm_upper_{s}": (sx * 17, -40), f"arm_lower_{s}": (sx * 25, -22), f"hand_{s}": (sx * 27, -5)})
        thigh = [[hx + 16, -50], [hx + 12, -32], [hx + 2, -20], [hx - 8, -20], [hx - 16, -34], [hx - 12, -48]]
        part(r, f"leg_upper_{s}", (hx, -40)).poly(thigh, fill, **sm)
        r.draw("front").poly(seg((sx * 21, -38), (sx * 29, -22), 10, 7.5), "$fur.shade", **sm).draw()
        part(r, f"leg_lower_{s}", (hx - 3, -21)).poly(seg((hx - 3, -22), (hx + 1, -5), 8.5, 6.5, ext=3), fill, **sm)
        r.draw("front").poly(seg((sx * 29, -22), (sx * 31, -5), 7.5, 6), "$fur.shade", **sm).draw()
        part(r, f"foot_{s}", (hx + 1, -5)).poly([[hx - 4, 0], [hx - 3, -6], [hx + 5, -6], [hx + 13, -2],
                                                 [hx + 14, 0]], fill, **sm)
        r.draw("front").poly([[sx * 32 - 6, 0], [sx * 32 - 4, -5], [sx * 32 + 4, -5], [sx * 32 + 6, 0]],
                             "$fur.shade", **sm).draw()
        fj.update({f"leg_upper_{s}": (sx * 21, -38), f"leg_lower_{s}": (sx * 29, -22), f"foot_{s}": (sx * 31, -5)})
    for pid in TAIL:
        fj[pid] = (0, -42)
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fj)


COLOURS = {
    "rounded": {"fur": "#5cc46a", "belly": "#fff3dc", "nose": "#1f4a24", "eye": "#2b2118", "mouth": "#ff8fa3",
                "tooth": "#ffffff", "line": "#1f4a24"},
    "simple": {"fur": "#5cc46a", "belly": "#fff3dc", "nose": "#24502a", "eye": "#2b2118", "mouth": "#ff8fa3",
               "tooth": "#f7f5ee", "line": "#2f6b37"},
    "professional": {"fur": "#6a9a4a", "belly": "#ece3b8", "ridge": "#4e7436", "nose": "#262b33", "eye": "#262b33",
                     "mouth": "#e3a0a0", "tooth": "#ffffff", "line": "#2a3e1e"},
}
VARIANTS = {
    "rounded": {"brown": {"fur": "#b0864a", "line": "#4a3014"}},
    "simple": {"brown": {"fur": "#b98a52", "line": "#6b4a22"}},
    "professional": {"brown": {"fur": "#8a7445", "ridge": "#6b5832", "line": "#3a2e18"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 50, "w": 140, "d": 70}, "simple": {"h": 50, "w": 165, "d": 70},
        "professional": {"h": 50, "w": 250, "d": 80}}


def _mouth(data):
    """The mouth rides on the jaw (a dropped jaw takes the lip line with it); its expression drawings flattened to
    the long narrow jaw (the kit's side mouth would hang a deep wedge below the chin)."""
    m = next((p for p in data["parts"] if p["id"] == "mouth"), None)
    if not m:
        return
    m["parent"] = "jaw"

    def flat(sh, cy, k):
        sh = dict(sh)
        if "points" in sh:
            sh["points"] = [[x, round(cy + (y - cy) * k, 2)] for x, y in sh["points"]]
        if "cy" in sh:
            sh["cy"] = round(cy + (sh["cy"] - cy) * k, 2)
            sh["ry"] = round(max(3.0, sh["ry"] * k), 2)
        return sh
    for name, sw in (m.get("swaps") or {}).items():
        base = sw.get("shapes") or []
        ys = [q[1] for sh in base for q in (sh.get("points") or [])] + [sh["cy"] for sh in base if "cy" in sh]
        if not ys or name == "front":
            continue
        sw["shapes"] = [flat(sh, min(ys), 0.45) for sh in base]


def _states(data, style):
    deg, drop = JAW_OPEN[style]
    st = data.setdefault("states", {})
    st["closed"] = {"jaw": {"rotate": 0, "y": 0}}
    st["open"] = {"jaw": {"rotate": deg, "y": 0}}
    st["closed@front"] = {"jaw": {"rotate": 0, "y": 0}}
    st["open@front"] = {"jaw": {"rotate": 0, "y": in_px(drop)}}


def _build_body(style: str) -> Rig:
    """One style of the crocodile: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Crocodile", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} green crocodile with a long toothy snout, eye bumps, ridged back "
                             "and a long tapering tail, side view facing right; front view; jaw opens (state open); "
                             "walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    r = _faces.add(_build_body(style), style)
    _mouth(r.data)
    _states(r.data, style)
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "crocodile"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"crocodile-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
