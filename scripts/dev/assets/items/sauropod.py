#!/usr/bin/env python3
"""The sauropod in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/sauropod.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/sauropod.py --style simple --save  # check, and save when the self-check is clear

Sauropod: quadruped template, long_neck plan (paces, the long neck swings; same bone structure as the giraffe). Green
hide with darker spots along the back, a pale cream belly / throat; a big barrel body with the back highest over the
hips, a long neck rising forward to a small head, thick column legs on round feet, a long tail (tail_1..tail_3)
tapering back to a point. Ears are empty joints (a sauropod shows none). Front view: the head on top of the neck
column, the neck over a short chest barrel, column forelegs apart, hind legs peeking out wider behind.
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

META = dict(id="sauropod", name="sauropod", emoji="1F995", group="animals_nature", subgroup="animal-reptile",
            tags=["sauropod", "dinosaur", "brachiosaurus", "diplodocus", "brontosaurus", "reptile", "prehistoric",
                  "animal"], kind="creature", template="quadruped", plan="long_neck", drawn="side", main="hide",
            tier=1)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", -1), "tail_2": ("tail_1", -2),
    "tail_3": ("tail_2", -3),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "tail_3": -14, "neck": 4}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}
TAIL = ("tail_1", "tail_2", "tail_3")


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z)


def front_view(r, z=None):
    z = FRONT_Z if z is None else z
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": z[p["id"]]} if p["id"] in z else {})}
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


def blob(cx, cy, rx, ry, rot=0.0, n=6):
    """A spot: an n-cornered blob round cx, cy."""
    out = []
    for i in range(n):
        a = math.radians(rot + 360.0 * i / n)
        k = 1.0 if i % 2 == 0 else 0.86
        out.append([round(cx + math.cos(a) * rx * k, 2), round(cy + math.sin(a) * ry * k, 2)])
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


def no_ears(r, joint):
    """ear_l / ear_r: kept as empty joints (a sauropod shows no ears), so every clip finds the same skeleton."""
    part(r, "ear_l", (joint[0] - 4, joint[1] - 2))
    part(r, "ear_r", joint)


def empty_front(r):
    return r.draw("front").draw()


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def _eye_rounded(r, x, y):
    """rounded dot eye (as _rounded.eye) with a catchlight big enough for this long figure's minimum feature."""
    r.ellipse(x, y, 3.8, 4.8, "$eye", stroke="none").circle(x + 1.3, y - 1.9, 2.9, "#ffffff", stroke="none")


def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-22, -86)).ellipse(-22, -86, 34, 30, "$hide")
    r.ellipse(-34, -98, 6, 4.5, "$spot", rotate=-12, **NONE).ellipse(-14, -103, 5.5, 4, "$spot", rotate=8, **NONE)
    r.draw("front").ellipse(0, -92, 32, 26, "$hide").draw()
    part(r, "chest", (18, -88)).ellipse(18, -88, 30, 28, "$hide")
    r.ellipse(6, -100, 5.5, 4, "$spot", rotate=-6, **NONE).ellipse(26, -95, 5, 3.8, "$spot", rotate=14, **NONE)
    r.draw("front").ellipse(0, -84, 36, 28, "$hide").draw()
    # neck: one thick pill rising forward to the head (flat: a throat strip would read as a gloss), one spot
    part(r, "neck", (40, -100)).capsule([40, -98], [70, -132], 14, 12, "$hide")
    r.ellipse(52, -116, 4.6, 3.6, "$spot", rotate=-48, **NONE)
    r.draw("front").capsule([0, -96], [0, -126], 13, 12, "$hide").draw()
    part(r, "head", (72, -134))
    r.circle(80, -142, 22, "$hide")
    r.ellipse(99, -133, 13, 10, "$hide")
    r.line([[89, -127], [98, -125.5], [107, -128]], "$line", 3)
    r.draw("front")
    r.circle(0, -142, 21, "$hide")
    r.ellipse(0, -127, 14, 9, "$hide")
    for m in (1, -1):
        r.ellipse(m * 5, -130, 2.6, 2.2, "$nose", **NONE)
    r.line([[-5, -123], [0, -121.5], [5, -123]], "$line", 3)
    r.draw()
    eyes(r, 85, -148, (-8.5, 8.5), -146, _eye_rounded, lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))
    no_ears(r, (76, -160))
    pts = [(-50, -94), (-76, -84), (-98, -66), (-112, -50)]
    rad = [13, 10, 6.5, 3.5]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).capsule(list(pts[i]), list(pts[i + 1]), rad[i], rad[i + 1], "$hide")
        empty_front(r)
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$hide.shade" if far else "$hide"
        fx, hx = 28 + dx, -34 + dx
        ffx = 23 if far else -23
        part(r, f"arm_upper_{s}", (fx, -78)).capsule([fx, -80], [fx, -44], 12, 11, fill)
        r.draw("front").capsule([ffx, -76], [ffx, -44], 10.5, 10, "$hide").draw()
        part(r, f"arm_lower_{s}", (fx, -44)).capsule([fx, -44], [fx, -12], 11, 10, fill)
        r.draw("front").capsule([ffx, -44], [ffx, -12], 10, 9.5, "$hide").draw()
        part(r, f"hand_{s}", (fx, -8)).ellipse(fx + 2, -6, 13, 6, fill)
        r.draw("front").ellipse(ffx, -6, 11.5, 6, "$hide").draw()
        hfx = 38 if far else -38
        part(r, f"leg_upper_{s}", (hx, -80)).capsule([hx, -82], [hx, -44], 13, 11.5, fill)
        r.draw("front").capsule([hfx, -66], [hfx, -44], 9, 8.5, "$hide.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -44)).capsule([hx, -44], [hx, -12], 11.5, 10, fill)
        r.draw("front").capsule([hfx, -44], [hfx, -12], 8.5, 8, "$hide.shade").draw()
        part(r, f"foot_{s}", (hx, -8)).ellipse(hx + 2, -6, 13.5, 6, fill)
        r.draw("front").ellipse(hfx, -6, 10, 5.5, "$hide.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block feet, one chord shade ───

def _chord(r, pts, a, b, fill):
    """simple's shade: the shape, then its lower-right piece cut by the straight line a -> b."""
    r.poly(pts, fill)
    _lit, dark = chord_split(pts, a, b, least=6)
    if dark:
        r.poly(dark, f"{fill}.shade", **NONE)


def draw_simple(r):
    import dog as D
    hips = [[4, -118], [-18, -122], [-40, -119], [-58, -108], [-67, -92], [-66, -76], [-57, -63], [-36, -56],
            [-10, -56], [4, -58]]
    chest = [[-14, -116], [8, -118], [30, -113], [47, -103], [57, -89], [56, -74], [45, -62], [22, -56], [-14, -56]]
    part(r, "hips", (-28, -88))
    _chord(r, hips, (-70, -70), (6, -66), "$hide")
    for p in (blob(-44, -100, 7, 5.5, 10), blob(-22, -106, 6.5, 5, 30)):
        r.poly(p, "$spot", **NONE)
    r.draw("front")
    r.poly(sym([[0, -116], [17, -115], [25, -104], [27, -88], [23, -72], [14, -64], [0, -63]]), "$hide")
    r.draw()
    part(r, "chest", (20, -88))
    _chord(r, chest, (-14, -62), (60, -80), "$hide")
    for p in (blob(4, -104, 6.5, 5, 20), blob(26, -100, 6, 4.5, 0)):
        r.poly(p, "$spot", **NONE)
    r.draw("front")
    barrel = sym([[0, -118], [18, -116], [28, -106], [31, -90], [28, -73], [18, -61], [0, -59]])
    _chord(r, barrel, (-31, -66), (31, -82), "$hide")
    r.draw()
    part(r, "neck", (46, -100))
    r.poly([[28, -112], [44, -120], [84, -148], [96, -140], [62, -98], [44, -90]], "$hide")
    r.poly([[90, -142], [62, -104], [56, -106], [84, -146]], "$belly", **NONE)
    r.draw("front")
    r.poly(sym([[0, -132], [12, -132], [14, -112], [16, -96], [0, -96]]), "$hide")
    r.poly(sym([[0, -126], [5, -126], [6, -102], [0, -100]]), "$belly", **NONE)
    r.draw()
    head = [[80, -152], [86, -162], [98, -166], [110, -163], [121, -154], [128, -144], [127, -133], [118, -125],
            [100, -122], [86, -126], [78, -138]]
    part(r, "head", (88, -136))
    _chord(r, head, (80, -126), (130, -140), "$hide")
    r.line([[106, -129], [115, -128], [123, -131]], "$line", 3.6)
    r.draw("front")
    fh = sym([[0, -166], [10, -166], [18, -158], [20, -146], [17, -134], [11, -124], [0, -121]])
    _chord(r, fh, (-20, -126), (20, -146), "$hide")
    for m in (1, -1):
        r.poly([[m * 5 - 2.5, -132], [m * 5 + 2.5, -132], [m * 5 + 2.5, -128], [m * 5 - 2.5, -128]], "$nose", **NONE)
    r.line([[-5, -125], [0, -123.5], [5, -125]], "$line", 3.6)
    r.draw()
    eyes(r, 102, -150, (-9, 9), -148, lambda r_, x, y: D._eye_plain(r_, x, y, 44),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 44))
    no_ears(r, (94, -160))
    pts = [(-64, -96), (-94, -84), (-122, -64), (-142, -46)]
    wid = [22, 16, 9, 2.5]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).poly(seg(pts[i], pts[i + 1], wid[i], wid[i + 1], ext=4 if i == 0 else 2.5), "$hide")
        empty_front(r)
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$hide.shade" if far else "$hide"
        fx, hx = 30 + dx, -40 + dx
        ffx = 19 if far else -19
        part(r, f"arm_upper_{s}", (fx, -78)).poly(seg((fx, -80), (fx, -44), 22, 18, ext=4), fill)
        r.draw("front").poly(seg((ffx, -76), (ffx, -44), 18, 17, ext=2), "$hide").draw()
        part(r, f"arm_lower_{s}", (fx, -44)).poly(seg((fx, -44), (fx, -10), 18, 16, ext=3), fill)
        r.draw("front").poly(seg((ffx, -44), (ffx, -10), 17, 16, ext=3), "$hide").draw()
        part(r, f"hand_{s}", (fx, -10)).poly([[fx - 10, 0], [fx - 9, -11], [fx + 10, -11], [fx + 12, 0]], fill)
        r.draw("front").poly([[ffx - 11, 0], [ffx - 10, -10], [ffx + 10, -10], [ffx + 11, 0]], "$hide").draw()
        hfx = 32 if far else -32
        thigh = [[hx + 14, -98], [hx + 12, -62], [hx + 9, -44], [hx - 9, -44], [hx - 12, -62], [hx - 16, -92]]
        part(r, f"leg_upper_{s}", (hx, -80)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -66), (hfx, -44), 15, 14, ext=2), "$hide.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -44)).poly(seg((hx, -46), (hx, -10), 18, 16, ext=3), fill)
        r.draw("front").poly(seg((hfx, -44), (hfx, -10), 14, 13, ext=3), "$hide.shade").draw()
        part(r, f"foot_{s}", (hx, -10)).poly([[hx - 10, 0], [hx - 9, -11], [hx + 10, -11], [hx + 12, 0]], fill)
        r.draw("front").poly([[hfx - 9, 0], [hfx - 8, -10], [hfx + 8, -10], [hfx + 9, 0]], "$hide.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real sauropod contour, thin ink, colour edges, one shade + gloss ───

def _eye_pro(r, x, y):
    """professional oval eye + catchlight (dog._eye_oval's shapes) at this long figure's minimum feature."""
    r.ellipse(x, y, 2.8, 3.8, "$eye", stroke="none").circle(x + 0.9, y - 1.5, 1.85, "#ffffff", stroke="none")


def draw_professional(r):
    import dog as D

    def sm(pts, fill, **kw):
        return r.poly(pts, fill, smooth=True, **kw)
    hips = [[4, -120], [-14, -125], [-34, -123], [-52, -115], [-64, -101], [-68, -86], [-64, -72], [-52, -62],
            [-30, -56], [4, -56]]
    chest = [[-14, -118], [6, -120], [26, -116], [44, -108], [56, -96], [60, -82], [56, -68], [44, -60], [24, -56],
             [-14, -56]]
    part(r, "hips", (-30, -88))
    sm(hips, "$hide")
    for p in (blob(-46, -104, 7, 5, 15), blob(-26, -112, 6.5, 4.5, 35), blob(-6, -112, 6, 4.5, 5)):
        sm(p, "$spot", **NONE)
    sm([[-64, -72], [-52, -62], [-30, -56], [4, -56], [4, -63], [-30, -63], [-50, -67]], "$hide.shade", **NONE)
    r.draw("front")
    sm(sym([[0, -118], [18, -116], [25, -104], [27, -88], [23, -72], [0, -66]]), "$hide")
    r.draw()
    part(r, "chest", (22, -88))
    sm(chest, "$hide")
    for p in (blob(14, -108, 6, 4.5, 20), blob(32, -100, 5.5, 4, 0)):
        sm(p, "$spot", **NONE)
    sm([[-14, -56], [24, -56], [44, -60], [54, -70], [40, -66], [20, -63], [-14, -63]], "$hide.shade", **NONE)
    r.draw("front")
    barrel = sym([[0, -120], [19, -118], [27, -106], [30, -88], [27, -72], [17, -61], [0, -59]])
    sm(barrel, "$hide")
    sm([[30, -88], [27, -72], [17, -61], [6, -59], [19, -72], [24, -88]], "$hide.shade", **NONE)
    r.draw()
    neck = [[22, -112], [40, -124], [58, -142], [72, -158], [82, -170], [94, -172], [94, -158], [82, -138],
            [68, -114], [60, -94], [40, -88]]
    part(r, "neck", (44, -100))
    sm(neck, "$hide")
    sm([[94, -162], [94, -158], [82, -138], [68, -114], [60, -94], [54, -94], [62, -116], [76, -140], [88, -160]],
       "$belly", **NONE)
    sm(blob(56, -124, 5, 4, 30), "$spot", **NONE)
    r.draw("front")
    sm(sym([[0, -176], [9, -176], [11, -150], [13, -122], [15, -104], [0, -102]]), "$hide")
    sm(sym([[0, -150], [5, -150], [6, -120], [7, -106], [0, -104]]), "$belly", **NONE)
    r.draw()
    head = [[82, -170], [86, -181], [96, -186], [108, -185], [119, -179], [126, -170], [126, -161], [118, -154],
            [102, -150], [88, -154]]
    part(r, "head", (90, -164))
    sm(head, "$hide")
    sm([[88, -154], [102, -150], [118, -154], [124, -160], [112, -158], [98, -157]], "$hide.shade", **NONE)
    r.ellipse(120, -173, 2.4, 1.9, "$nose", rotate=-20, **NONE)
    r.ellipse(98, -181, 5.5, 1.9, "$hide.light", rotate=-12, **NONE)
    r.line([[124, -163], [114, -161], [104, -162]], "$line", 1.9)
    r.draw("front")
    fh = sym([[0, -188], [11, -186], [16, -178], [16, -166], [13, -158], [9, -152], [0, -150]])
    sm(fh, "$hide")
    sm(sym([[0, -158], [9, -157], [8, -152], [0, -150.5]]), "$hide.shade", **NONE)
    for m in (1, -1):
        r.ellipse(m * 4, -165, 1.8, 1.4, "$nose", **NONE)
    r.ellipse(-5, -182, 4, 1.5, "$hide.light", rotate=-20, **NONE)
    r.line([[-4, -160], [0, -159.3], [4, -160]], "$line", 1.6)
    r.draw()
    eyes(r, 106, -176, (-8, 8), -174, _eye_pro,
         lambda r_, x, y: D._blink(1.8)(r_, x, y, 34))
    no_ears(r, (96, -182))
    pts = [(-64, -96), (-100, -86), (-136, -66), (-164, -50)]
    wid = [24, 15, 7, 2.4]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i])
        sm(seg(pts[i], pts[i + 1], wid[i], wid[i + 1], ext=4 if i == 0 else 2.5), "$hide")
        empty_front(r)
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$hide.shade" if far else "$hide"
        fx, hx = 34 + dx, -42 + dx
        ffx = 17 if far else -17
        part(r, f"arm_upper_{s}", (fx, -84))
        sm([[fx - 12, -96], [fx + 12, -98], [fx + 10, -70], [fx + 8.5, -46], [fx - 8.5, -46], [fx - 11, -70]], fill)
        r.draw("front").poly(seg((ffx, -78), (ffx, -46), 16, 15, ext=2), "$hide", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -48)).poly(seg((fx, -48), (fx + 1, -9), 16.5, 15, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((ffx, -46), (ffx, -9), 15, 14, ext=3), "$hide", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -9))
        r.poly([[fx - 8, 0], [fx - 8, -10], [fx + 9, -10], [fx + 11, -3], [fx + 11, 0]], fill)
        if not far:
            r.poly([[fx + 6, 0], [fx + 6.5, -4.2], [fx + 10.8, -4.2], [fx + 11, 0]], "$nail", **NONE)
        r.draw("front").poly([[ffx - 9, 0], [ffx - 8.5, -9], [ffx + 8.5, -9], [ffx + 9, 0]], "$hide")
        r.poly([[ffx - 6, 0], [ffx - 5.5, -4.2], [ffx + 5.5, -4.2], [ffx + 6, 0]], "$nail", **NONE).draw()
        hfx = 28 if far else -28
        thigh = [[hx + 16, -110], [hx + 14, -80], [hx + 9.5, -48], [hx - 9.5, -48], [hx - 15, -76], [hx - 18, -102]]
        part(r, f"leg_upper_{s}", (hx, -84)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -66), (hfx, -46), 13, 12, ext=2), "$hide.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx, -48)).poly(seg((hx, -50), (hx + 1, -9), 18, 15.5, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((hfx, -46), (hfx, -9), 12, 11, ext=3), "$hide.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -9))
        r.poly([[hx - 8, 0], [hx - 8, -10], [hx + 10, -10], [hx + 12, -3], [hx + 12, 0]], fill)
        if not far:
            r.poly([[hx + 7, 0], [hx + 7.5, -4.2], [hx + 11.8, -4.2], [hx + 12, 0]], "$nail", **NONE)
        r.draw("front").poly([[hfx - 7.5, 0], [hfx - 7, -9], [hfx + 7, -9], [hfx + 7.5, 0]], "$hide.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"hide": "#5cc46a", "spot": "#3f9a4e", "belly": "#fff3dc", "nose": "#2f5e36", "eye": "#2b2118",
                "line": "#1f4a24"},
    "simple": {"hide": "#5cc46a", "spot": "#3d9a4b", "belly": "#fff3dc", "nose": "#2c5a33", "eye": "#2b2118",
               "line": "#30683a"},
    "professional": {"hide": "#5a9a5e", "spot": "#3f7a46", "belly": "#efe6c4", "nail": "#c9ccb8", "nose": "#2a4a2e",
                     "eye": "#262b33", "line": "#2a5230"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
H_CM = 1200


def _box(r, view=""):
    import _faces as F
    shs = [sh for p in r.data["parts"] for sh in F._shapes(p, view if view in (p.get("swaps") or {}) else "")
           if view == "" or view in (p.get("swaps") or {})]
    return F._bbox(shs)


def _build_body(style: str) -> Rig:
    """One style of the sauropod: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Sauropod", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r = DRAW[style](r)
    x0, y0, x1, y1 = _box(r)
    fx0, _fy0, fx1, _fy1 = _box(r, "front")
    r.asset(size_cm={"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0) / 10) * 10,
                     "d": round(H_CM * (fx1 - fx0) / (y1 - y0) / 10) * 10})
    r.data["description"] = (f"{style.capitalize()} sauropod (long-necked dinosaur) with a long tapering tail and "
                             "column legs, side view facing right; front view; paces, swings its neck, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "sauropod"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"sauropod-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
