#!/usr/bin/env python3
"""The ram in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded: a cloud of overlapping wool blobs, pills and a thick round horn curl; simple: a crenellated
cut-card fleece, tapered quads and a faceted horn curl; professional: a real-ratio fleece contour and a
ridged horn).

    python scripts/dev/assets/items/ram.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/ram.py --style simple --save  # check, and save when the self-check is clear

Horned ram: the ewe's build (round fleece barrel, woolly topknot, bare face sloping to a pink nose, wool to the
knee, bare shins on dark hooves, short woolly tail) plus the signature: big spiral horns curling back from the poll,
down round the ear and forward by the cheek (near horn over the head, far horn shaded behind it).
Body plan hoofed (cow / deer / goat / ewe bone structure: hips -> chest -> neck -> head, four two-piece legs with
hooves, tail chain on the hips). Front view: the head drops over the woolly chest, a horn curl each side.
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

from outis_anim import Rig, chord_split, even  # noqa: E402

META = dict(id="ram", name="ram", emoji="1F40F", group="animals_nature", subgroup="animal-mammal",
            tags=["ram", "sheep", "tup", "horns", "animal", "mammal", "farm", "wool"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=2)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8),
    "horn_l": ("head", 2), "horn_r": ("head", 8.5), "tail_1": ("hips", 1), "tail_2": ("tail_1", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -21), "hand_l": ("arm_lower_l", -19),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -21), "foot_l": ("leg_lower_l", -19),
    "arm_upper_r": ("chest", 22), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 23),
    "leg_upper_r": ("hips", 22), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 23),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 2.5, "arm_lower_r": 2.5, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -13, "leg_lower_r": -13, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "ear_l": 5, "ear_r": 5, "neck": 1,
           "horn_l": 8.5, "horn_r": 8.5}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    std = None if pid.startswith("horn") else pid
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=std, z=z)


def curl(cx, cy, r0, r1, w0, w1, a0, a1, n=40, mx=None):
    """A horn: a band along a spiral from angle a0 to a1, its tip capped round. Angles in degrees, y down (-90 =
    top). mx mirrors x about mx. Returns (outline, centre line)."""
    out, inn, mid = [], [], []
    for i in range(n + 1):
        t = i / n
        a = math.radians(a0 + (a1 - a0) * t)
        rr, w = r0 + (r1 - r0) * t, w0 + (w1 - w0) * t
        c, s_ = math.cos(a), math.sin(a)
        out.append([cx + (rr + w / 2) * c, cy + (rr + w / 2) * s_])
        inn.append([cx + (rr - w / 2) * c, cy + (rr - w / 2) * s_])
        mid.append([cx + rr * c, cy + rr * s_])
    tx, ty = mid[-1]
    ox, oy = out[-1]
    rad = math.hypot(ox - tx, oy - ty)
    b0 = math.atan2(oy - ty, ox - tx)
    sgn = 1 if a1 > a0 else -1
    cap = [[tx + rad * math.cos(b0 + sgn * math.pi * k / 6), ty + rad * math.sin(b0 + sgn * math.pi * k / 6)]
           for k in range(1, 6)]
    pts = out + cap + inn[::-1]
    if mx is not None:
        pts = [[2 * mx - x, y] for x, y in pts]
        mid = [[2 * mx - x, y] for x, y in mid]
    return pts, mid


def horns(r, side, front, far=(-6, -3), n=40, smooth=True, deco=None):
    """horn_l (far: shaded, set back / up, behind the head) and horn_r (near, over the head), each a curl(); side /
    front = curl args, front for the viewer's right horn (horn_l; horn_r mirrors to the viewer's left).
    deco(r, geom, mx) lays the style's markings on the near / front horns (stroke none; geom = the curl
    args, mx = mirror x or None)."""
    for pid, fill, dx, dy in (("horn_l", "$horn.shade", far[0], far[1]), ("horn_r", "$horn", 0, 0)):
        g = (side[0] + dx, side[1] + dy) + tuple(side[2:])
        pts, mid = curl(*g, n=n)
        part(r, pid, mid[0]).poly(pts, fill, smooth=smooth)
        if deco and pid == "horn_r":
            deco(r, g, None)
        r.draw("front")
        mx = None if pid == "horn_l" else 0.0
        r.poly(curl(*front, n=n, mx=mx)[0], "$horn", smooth=smooth)
        if deco:
            deco(r, tuple(front), mx)
        r.draw()


def sub_curl(g, t0, t1, k_r, k_w):
    """The stretch t0..t1 of curl args g, its centre line moved k_r of the width outwards, k_w of the width wide."""
    cx, cy, r0, r1, w0, w1, a0, a1 = g
    at = lambda t, a, b: a + (b - a) * t
    wa, wb = at(t0, w0, w1), at(t1, w0, w1)
    return (cx, cy, at(t0, r0, r1) + k_r * wa, at(t1, r0, r1) + k_r * wb, k_w * wa, k_w * wb,
            at(t0, a0, a1), at(t1, a0, a1))

def front_view(r):
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_Z[p["id"]]} if p["id"] in FRONT_Z else {})}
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


def rot(pts, cx, cy, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c] for x, y in pts]


def ring(cx, cy, rx, ry, n, a0=0.0, a1=360.0, deg=0.0):
    """Points on an ellipse from angle a0 to a1 (degrees, y down: 90 = bottom, 180 = left, 270 = top)."""
    full = abs(a1 - a0) >= 360
    m = n if full else n + 1
    pts = []
    for i in range(m):
        a = math.radians(a0 + (a1 - a0) * i / n)
        pts.append([cx + rx * math.cos(a), cy + ry * math.sin(a)])
    return rot(pts, cx, cy, deg) if deg else pts


def fleece(cx, cy, rx, ry, a0, a1, bumps, depth, facet):
    """A wool rim from a0 to a1: `bumps` lobes. facet = crenellated straight cuts (simple: valley, two flat peak
    corners, valley); else dense points on a soft sine scallop (professional, smooth=True)."""
    pts = []
    if facet:
        for i in range(bumps):
            for k, f in ((0.0, 1 - depth), (0.3, 1.0), (0.7, 1.0)):
                a = math.radians(a0 + (a1 - a0) * (i + k) / bumps)
                pts.append([cx + rx * f * math.cos(a), cy + ry * f * math.sin(a)])
        a = math.radians(a1)
        pts.append([cx + rx * (1 - depth) * math.cos(a), cy + ry * (1 - depth) * math.sin(a)])
        return pts
    n = int(round(bumps * 8))
    for i in range(n + 1):
        t = i / n
        a = math.radians(a0 + (a1 - a0) * t)
        f = 1 - depth * (0.5 + 0.5 * math.cos(2 * math.pi * bumps * t))
        pts.append([cx + rx * f * math.cos(a), cy + ry * f * math.sin(a)])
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


# ── rounded: a cloud of overlapping wool blobs, a round tan face, pill legs, oval hooves ───

def draw_rounded(r):
    import _rounded as RD
    cx, cy, rx, ry, br = -4, -64, 45, 22, 11.5
    balls = []
    for i in range(12):
        a = math.radians(i * 30 + 15)
        balls.append((cx + (rx - br * 0.5) * math.cos(a), cy + (ry - br * 0.5) * math.sin(a)))
    part(r, "hips", (-18, -64)).ellipse(-18, -64, 30, 22, "$fur")
    for x, y in balls:
        if x <= cx:
            r.circle(x, y, br, "$fur")
    r.draw("front").ellipse(0, -64, 26, 22, "$fur")
    r.draw()
    part(r, "chest", (14, -64)).ellipse(12, -64, 30, 22, "$fur")
    for x, y in balls:
        if x > cx:
            r.circle(x, y, br, "$fur")
    r.draw("front").ellipse(0, -58, 22, 19, "$fur")
    for a in (30, 90, 150):
        r.circle(19 * math.cos(math.radians(a)), -60 + 16 * math.sin(math.radians(a)), 8.5, "$fur")
    r.draw()
    part(r, "neck", (32, -80)).ellipse(37, -86, 13, 15, "$fur", rotate=-25)
    r.draw("front").draw()
    part(r, "head", (44, -96))
    r.ellipse(59, -95, 14, 18, "$skin", rotate=-33).ellipse(68, -81, 10, 8.5, "$skin")
    r.ellipse(73, -84, 3.6, 2.6, "$nose", rotate=-20, **NONE)
    r.line([[63, -76], [68.5, -74.5], [73.5, -77]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -90, 14, 18, "$skin").ellipse(0, -76, 11.5, 9, "$skin")
    r.ellipse(0, -79, 4.4, 3, "$nose", **NONE)
    r.line([[-5.5, -72.5], [0, -71], [5.5, -72.5]], "$line", 2.6)
    r.draw()
    r.part("topknot", [54, -104], parent="head", z=7)
    for x, y, s in ((47, -103, 7.5), (53, -111, 8.5), (62, -112, 7.5)):
        r.circle(x, y, s, "$fur")
    r.draw("front")
    for x, y, s in ((-9, -106, 8), (0, -111, 9), (9, -106, 8)):
        r.circle(x, y, s, "$fur")
    r.draw()
    eyes(r, 63, -98, (-7, 7), -93, lambda r_, x, y: RD.eye(r_, x, y, 3.4, 4.3),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.4))
    part(r, "ear_l", (50, -102)).ellipse(43, -106, 10, 4.6, "$skin.shade", rotate=8)
    r.draw("front").ellipse(23, -84, 11.5, 5, "$skin", rotate=12)
    r.ellipse(24, -84, 6, 2.4, "$inner", rotate=12, **NONE).draw()
    part(r, "ear_r", (48, -98)).ellipse(38, -96, 11, 5, "$skin", rotate=14)
    r.ellipse(37, -96, 6.5, 2.4, "$inner", rotate=14, **NONE)
    r.draw("front").ellipse(-23, -84, 11.5, 5, "$skin", rotate=-12)
    r.ellipse(-24, -84, 6, 2.4, "$inner", rotate=-12, **NONE).draw()
    horns(r, (42, -92, 13, 7, 10, 6, -40, -330), (21, -96, 12, 6, 9.5, 5.5, -150, 150))
    part(r, "tail_1", (-50, -76)).capsule([-50, -76], [-58, -64], 7, 6, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-58, -64)).capsule([-58, -64], [-60, -56], 6, 4.6, "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        wool = "$fur.shade" if far else "$fur"
        skin = "$skin.shade" if far else "$skin"
        hoof = "$hoof.shade" if far else "$hoof"
        for kind, x0 in (("arm", 24 + dx), ("leg", -30 + dx)):
            low, end = ("arm_lower", "hand") if kind == "arm" else ("leg_lower", "foot")
            fx = (15 if kind == "arm" else 21) * (1 if far else -1)
            back = kind == "leg"
            part(r, f"{kind}_upper_{s}", (x0, -50)).capsule([x0, -52], [x0, -32], 8, 7, wool)
            r.draw("front").capsule([fx, -46], [fx, -32], 7.5, 6.5, "$fur.shade" if back else "$fur").draw()
            part(r, f"{low}_{s}", (x0, -32)).capsule([x0, -34], [x0, -8], 5.6, 5.2, skin)
            r.draw("front").capsule([fx, -34], [fx, -8], 5.6, 5.2, "$skin.shade" if back else "$skin").draw()
            part(r, f"{end}_{s}", (x0, -7)).ellipse(x0 + 1.5, -4.6, 7.4, 4.6, hoof)
            r.draw("front").ellipse(fx, -4.6, 7, 4.6, "$hoof.shade" if back else "$hoof").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: a crenellated cut-card fleece, a faceted face, tapered quad legs, block hooves, one chord shade ───

def chord(r, pts, a, b, fill):
    lit, dark = chord_split(pts, a, b, least=6)
    r.poly(pts, fill)
    if dark:
        r.poly(dark, f"{fill}.shade", **NONE)


def draw_simple(r):
    import dog as D
    cx, cy, rx, ry = -4, -66, 48, 25
    hips = fleece(cx, cy, rx, ry, 75, 285, 6, 0.1, True) + [[cx + 8, cy - 20], [cx + 8, cy + 20]]
    chest = fleece(cx, cy, rx, ry, -105, 105, 6, 0.1, True) + [[cx - 10, cy + 20], [cx - 10, cy - 20]]
    part(r, "hips", (-20, -66))
    chord(r, hips, (-60, -44), (10, -54), "$fur")
    r.draw("front")
    chord(r, fleece(0, -66, 27, 23, 0, 360, 8, 0.08, True), (-40, -46), (40, -62), "$fur")
    r.draw()
    part(r, "chest", (14, -66))
    chord(r, chest, (-10, -48), (60, -64), "$fur")
    r.draw("front")
    chord(r, fleece(0, -58, 23, 19, 0, 360, 7, 0.09, True), (-30, -44), (30, -56), "$fur")
    r.draw()
    part(r, "neck", (32, -84)).poly([[22, -90], [34, -104], [48, -98], [50, -82], [36, -70]], "$fur")
    r.draw("front").draw()
    part(r, "head", (44, -98))
    face = ring(60, -96, 13, 19, 8, 22.5, 382.5, deg=-33)
    chord(r, face + [], (50, -80), (76, -100), "$skin")
    r.poly([[60, -88], [72, -90], [79, -83], [77, -74], [66, -72], [59, -78]], "$skin")
    D._nose_simple(r, 74, -84, 40)
    r.line([[64, -76], [69, -75], [74, -77]], "$line", 2.4)
    r.draw("front")
    r.poly(ring(0, -90, 14, 19, 8, 22.5, 382.5), "$skin")
    r.poly(sym([[0, -84], [10, -84], [12, -76], [8, -68], [0, -67]]), "$skin")
    D._nose_simple(r, 0, -78, 40, front=True)
    r.line([[-5, -71.5], [0, -70], [5, -71.5]], "$line", 2.4)
    r.draw()
    r.part("topknot", [55, -106], parent="head", z=7).poly(fleece(55, -109, 13, 8, 0, 360, 5, 0.2, True), "$fur")
    r.draw("front").poly(fleece(0, -108, 15, 8, 0, 360, 6, 0.2, True), "$fur").draw()
    eyes(r, 63, -98, (-7, 7), -93, lambda r_, x, y: D._eye_plain(r_, x, y, 40),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 40))
    ear = [[50, -101], [36, -103], [28, -97], [36, -92], [50, -94]]
    fear = [[12, -100], [26, -103], [33, -97], [26, -91], [12, -93]]
    fin = [[16, -98], [26, -100], [29, -97], [26, -94], [16, -95]]
    fear, fin = sh(fear, 0, 13), sh(fin, 0, 13)
    part(r, "ear_l", (50, -102)).poly(sh(ear, 4, -6), "$skin.shade")
    r.draw("front").poly(fear, "$skin").poly(fin, "$inner", **NONE).draw()
    part(r, "ear_r", (48, -98)).poly(ear, "$skin")
    r.poly([[46, -99], [37, -100], [32, -97], [37, -95], [46, -96]], "$inner", **NONE)
    r.draw("front").poly(mirror(fear), "$skin").poly(mirror(fin), "$inner", **NONE).draw()
    def shade(r_, g, mx):
        r_.poly(curl(*sub_curl(g, 0.45, 0.97, -0.22, 0.5), n=5, mx=mx)[0], "$horn.shade", **NONE)
    horns(r, (42, -92, 13, 7, 10, 6, -40, -330), (23.5, -96, 12, 6, 9.5, 5.5, -150, 150), n=10, smooth=False,
          deco=shade)
    part(r, "tail_1", (-50, -78)).poly(seg((-50, -78), (-58, -66), 13, 10, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-58, -66)).poly(seg((-58, -66), (-60, -56), 10, 6, ext=2), "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        wool = "$fur.shade" if far else "$fur"
        skin = "$skin.shade" if far else "$skin"
        hoof = "$hoof.shade" if far else "$hoof"
        for kind, x0 in (("arm", 26 + dx), ("leg", -32 + dx)):
            low, end = ("arm_lower", "hand") if kind == "arm" else ("leg_lower", "foot")
            back = kind == "leg"
            fx = (15 if kind == "arm" else 25) * (1 if far else -1)
            fw, fs, fh = ("$fur.shade", "$skin.shade", "$hoof.shade") if back else ("$fur", "$skin", "$hoof")
            part(r, f"{kind}_upper_{s}", (x0, -52)).poly(seg((x0, -54), (x0, -32), 17, 13, ext=4), wool)
            r.draw("front").poly(seg((fx, -48), (fx, -32), 14, 12, ext=2), fw).draw()
            part(r, f"{low}_{s}", (x0, -32)).poly(seg((x0, -34), (x0 + 1, -9), 10.5, 9, ext=2), skin)
            r.draw("front").poly(seg((fx, -34), (fx, -9), 10.5, 9, ext=2), fs).draw()
            blk = [[x0 - 5.5, 0], [x0 - 5, -10], [x0 + 6.5, -10], [x0 + 8, 0]]
            part(r, f"{end}_{s}", (x0 + 1, -9)).poly(blk, skin)
            r.poly([[x0 - 5.5, 0], [x0 - 5.2, -6], [x0 + 7.3, -6], [x0 + 8, 0]], hoof, **NONE)
            fb = [[fx - 6.5, 0], [fx - 6, -10], [fx + 6, -10], [fx + 6.5, 0]]
            r.draw("front").poly(fb, fs).poly([[fx - 6.5, 0], [fx - 6.2, -6], [fx + 6.2, -6], [fx + 6.5, 0]], fh,
                                               **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


def belly_band(cx, cy, rx, ry, a0, a1, k=0.91, up=7.0):
    """The underside shade: a band hugging the fleece's lower rim inside its scallop valleys, `up` px tall."""
    low = ring(cx, cy, rx * k, ry * k, 10, a0, a1)
    return low + [[x, y - up] for x, y in reversed(ring(cx, cy, rx * k, ry * k, 10, a0 + 6, a1 - 6))]


# ── professional: real ewe contour, soft wool bumps, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    cx, cy, rx, ry = -8, -84, 58, 27
    hips = fleece(cx, cy, rx, ry, 80, 280, 20 / 3, 0.1, False) + [[cx + 12, cy - 14], [cx + 12, cy + 14]]
    chest = fleece(cx, cy, rx, ry, -100, 100, 20 / 3, 0.1, False) + [[cx - 14, cy + 14], [cx - 14, cy - 14]]
    part(r, "hips", (-28, -84)).poly(hips, "$fur", smooth=True)
    r.poly(belly_band(cx, cy, rx, ry, 92, 150), "$fur.shade", smooth=True, **NONE)
    r.draw("front")
    r.poly(fleece(0, -82, 32, 26, 0, 360, 10, 0.05, False), "$fur", smooth=True)
    r.poly([[-28, -70], [-14, -60], [14, -60], [28, -70], [14, -66], [-14, -66]], "$fur.shade", smooth=True,
           **NONE)
    r.draw()
    part(r, "chest", (20, -84)).poly(chest, "$fur", smooth=True)
    r.poly(belly_band(cx, cy, rx, ry, 35, 96), "$fur.shade", smooth=True, **NONE)
    r.ellipse(20, -104, 9, 2.6, "$fur.light", rotate=-6, **NONE)
    r.draw("front")
    r.poly(fleece(0, -74, 26, 20, 0, 360, 9, 0.06, False), "$fur", smooth=True)
    r.poly([[-22, -66], [-10, -58], [10, -58], [22, -66], [10, -62], [-10, -62]], "$fur.shade", smooth=True,
           **NONE)
    r.draw()
    neck = [[34, -106], [46, -116], [58, -118], [66, -108], [62, -94], [52, -80], [40, -74], [30, -84]]
    part(r, "neck", (44, -98)).poly(neck, "$fur", smooth=True)
    r.draw("front").draw()
    head = [[52, -118], [60, -126], [70, -124], [78, -114], [86, -102], [92, -92], [91, -85], [84, -82],
            [76, -86], [66, -96], [56, -104], [50, -112]]
    part(r, "head", (56, -112)).poly(head, "$skin", smooth=True)
    r.poly([[66, -96], [76, -86], [84, -82], [78, -88], [70, -96]], "$skin.shade", smooth=True, **NONE)
    r.ellipse(76, -108, 4.6, 1.5, "$skin.light", rotate=50, **NONE)
    r.ellipse(88, -93, 2.2, 1.5, "$nose", rotate=-30, **NONE)
    r.line([[90, -86.5], [85.5, -85], [80.5, -86.5]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -126], [9, -125], [12, -116], [12, -102], [9, -88], [7, -80], [0, -78]])
    r.poly(fh, "$skin", smooth=True)
    r.ellipse(-5, -106, 1.5, 4.6, "$skin.light", rotate=8, **NONE)
    for m in (1, -1):
        r.ellipse(m * 3.4, -86, 2, 1.5, "$nose", rotate=m * 25, **NONE)
    r.line([[-4.5, -80.5], [0, -79.5], [4.5, -80.5]], "$line", 1.6)
    r.draw()
    r.part("topknot", [58, -122], parent="head", z=7)
    r.poly(fleece(58, -124, 11, 6.5, 0, 360, 6, 0.12, False), "$fur", smooth=True)
    r.draw("front").poly(fleece(0, -124, 13, 6.5, 0, 360, 7, 0.12, False), "$fur", smooth=True).draw()
    eyes(r, 72, -110, (-8, 8), -106, lambda r_, x, y: D._eye_oval(r_, x, y, 42),
         lambda r_, x, y: D._blink(2)(r_, x, y, 38))
    ear = [[60, -116], [46, -119], [36, -116], [44, -111], [60, -111]]
    fear = [[10, -113], [24, -116], [33, -112], [24, -108], [10, -108]]
    fin = [[13, -112], [24, -114], [29, -112], [24, -110], [13, -110]]
    fear, fin = sh(fear, 0, 14), sh(fin, 0, 14)
    part(r, "ear_l", (58, -118)).poly(sh(ear, 3, -6), "$skin.shade", smooth=True)
    r.draw("front").poly(fear, "$skin", smooth=True).poly(fin, "$inner", smooth=True, **NONE).draw()
    part(r, "ear_r", (58, -114)).poly(ear, "$skin", smooth=True)
    r.poly([[56, -115], [46, -117], [40, -115], [46, -113], [56, -113]], "$inner", smooth=True, **NONE)
    r.draw("front").poly(mirror(fear), "$skin", smooth=True).poly(mirror(fin), "$inner", smooth=True, **NONE).draw()
    def ridges(r_, g, mx):
        r_.poly(curl(*sub_curl(g, 0.5, 0.97, -0.25, 0.45), n=16, mx=mx)[0], "$horn.shade", smooth=True, **NONE)
        for t in (0.12, 0.24, 0.36, 0.48, 0.6):
            r_.poly(curl(*sub_curl(g, t, t + 0.012, 0, 0.92), n=2, mx=mx)[0], "$horn.shade", **NONE)
        r_.poly(curl(*sub_curl(g, 0.08, 0.3, 0.28, 0.2), n=10, mx=mx)[0], "$horn.light", smooth=True, **NONE)
    horns(r, (55, -106, 15, 7, 12, 5, -70, -340), (24, -112, 13, 6, 10, 4.5, -150, 150), far=(-6, -4),
          deco=ridges)
    # tail: a short wool tail hanging close to the rump
    part(r, "tail_1", (-62, -96)).poly(seg((-62, -96), (-69, -82), 11, 8, ext=3), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-69, -82)).poly(seg((-69, -82), (-70, -72), 8, 5, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        wool = "$fur.shade" if far else "$fur"
        skin = "$skin.shade" if far else "$skin"
        hoof = "$hoof.shade" if far else "$hoof"
        for kind, x0 in (("arm", 32 + dx), ("leg", -42 + dx)):
            low, end = ("arm_lower", "hand") if kind == "arm" else ("leg_lower", "foot")
            back = kind == "leg"
            fx = (12 if kind == "arm" else 23) * (1 if far else -1)
            fw, fs, fh = ("$fur.shade", "$skin.shade", "$hoof.shade") if back else ("$fur", "$skin", "$hoof")
            kx = x0 - 3 if back else x0
            part(r, f"{kind}_upper_{s}", (x0, -70))
            r.poly(seg((x0, -72), (kx, -40), 22 if back else 18, 11, ext=4), wool, smooth=True)
            r.draw("front").poly(seg((fx, -64), (fx, -40), 15, 11, ext=2), fw, smooth=True).draw()
            part(r, f"{low}_{s}", (kx, -40)).poly(seg((kx, -42), (x0, -9), 7.5, 6, ext=2), skin, smooth=True)
            r.draw("front").poly(seg((fx, -42), (fx, -9), 7.5, 6.5, ext=2), fs, smooth=True).draw()
            hf = [[x0 - 4, 0], [x0 - 3.5, -9], [x0 + 4.5, -9], [x0 + 7.5, 0]]
            part(r, f"{end}_{s}", (x0, -9)).poly(seg((x0, -11), (x0 + 0.5, -7), 6, 6.5, ext=2), skin, smooth=True)
            r.poly(hf, skin).poly(hf, hoof, **NONE)
            fb = [[fx - 5, 0], [fx - 4, -9], [fx + 4, -9], [fx + 5, 0]]
            r.draw("front").poly(fb, fs).poly(fb, fh, **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#fbf6ea", "skin": "#eec497", "horn": "#e0b060", "inner": "#ff9fb0", "nose": "#e8788f", "hoof": "#7a6452",
                "eye": "#2b2118", "line": "#3d3128"},
    "simple": {"fur": "#f7f1e3", "skin": "#e6bb8e", "horn": "#d9a95e", "inner": "#ff9fb0", "nose": "#c9677d", "hoof": "#5d4a40",
               "eye": "#2b2118", "line": "#5f5044"},
    "professional": {"fur": "#f2ede2", "skin": "#d9b893", "horn": "#c9a46e", "inner": "#e9a3a8", "nose": "#8a5a50",
                     "hoof": "#4a4038", "eye": "#262b33", "line": "#4c4238"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 110, "w": 128, "d": 76}, "simple": {"h": 110, "w": 130, "d": 76},
        "professional": {"h": 110, "w": 132, "d": 64}}


def _build_body(style: str) -> Rig:
    """One style of the ram: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Ram", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} woolly white ram with big spiral horns curling round its ears, a bare "
                             "tan face and dark hooves, side view facing right; front view; walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "ram"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"ram-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
