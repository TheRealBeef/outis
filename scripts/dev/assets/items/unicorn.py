#!/usr/bin/env python3
"""The unicorn in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/unicorn.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/unicorn.py --style simple --save  # check, and save when the self-check is clear

A white horse (hoofed quadruped plan, horse bone structure: zebra / deer / goat retarget onto the same joints):
a level back over a round croup, long legs with a knee in front and a hock behind, a crested neck rising
forward to a long head angled down, upright pointed ears, a golden spiral horn on the forehead, a pink mane on
the neck crest (its own stroked first shape on the neck part, so it joins the silhouette) with a forelock, and
a long flowing pink tail with a purple streak. Front view: the long face over the chest, horn and ears up,
forelegs apart, hind legs peeking out wider behind.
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

from outis_anim import Rig  # noqa: E402

META = dict(id="unicorn", name="unicorn", emoji="1F984", group="animals_nature", subgroup="animal-mammal",
            tags=["unicorn", "animal", "mammal", "horse", "fantasy", "magic", "horn"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=1,
            aliases=["magical horse"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", 1), "tail_2": ("tail_1", 1),
    "tail_3": ("tail_2", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "tail_3": -14, "ear_l": 5, "ear_r": 5, "neck": 1}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}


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


def mirror(pts, cx=0.0):
    return [[2 * cx - x, y] for x, y in pts]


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


def sh(pts, dx=0.0, dy=0.0):
    return [[x + dx, y + dy] for x, y in pts]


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


def horn(r, shape, grooves=(), gloss=None):
    """The horn on the head part: a stroked base-fill copy (joins the silhouette; the head share skips it by
    geometry), the gold laid on unstroked, spiral grooves as stroke-none $horn.shade slivers."""
    shape("$fur", {})
    shape("$horn", NONE)
    for g in grooves:
        r.poly(g, "$horn.shade", **NONE)
    if gloss:
        gloss()


def grooves(base_l, base_r, tip, n, w=1.4):
    """n slanted spiral bands across a horn from its base (left / right corners) to the tip."""
    out = []
    for i in range(1, n + 1):
        t = 0.12 + 0.5 * i / (n + 1.0)
        lx, ly = base_l[0] + (tip[0] - base_l[0]) * t, base_l[1] + (tip[1] - base_l[1]) * t
        t2 = min(1.0, t + 0.09)
        rx, ry = base_r[0] + (tip[0] - base_r[0]) * t2, base_r[1] + (tip[1] - base_r[1]) * t2
        cx, cy = (lx + rx) / 2, (ly + ry) / 2
        lx, ly = cx + (lx - cx) * 0.9, cy + (ly - cy) * 0.9
        rx, ry = cx + (rx - cx) * 0.9, cy + (ry - cy) * 0.9
        out.append([[lx, ly - w], [rx, ry - w], [rx, ry + w], [lx, ly + w]])
    return out


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-24, -92)).ellipse(-26, -92, 34, 26, "$fur").ellipse(0, -96, 28, 22, "$fur")
    r.draw("front").ellipse(0, -92, 32, 26, "$fur").draw()
    part(r, "chest", (18, -94)).ellipse(20, -94, 34, 27, "$fur")
    r.draw("front").ellipse(0, -86, 25, 22, "$fur").draw()
    mane = [[62, -171], [52, -175], [42, -170], [37, -161], [28, -157], [21, -148], [19, -138], [11, -131],
            [7, -120], [9, -109], [18, -102], [28, -108], [37, -124], [46, -141], [55, -157]]
    part(r, "neck", (40, -112)).poly(mane, "$fur", smooth=True)
    r.ellipse(46, -126, 15, 29, "$fur", rotate=25).ellipse(58, -122, 11, 13, "$fur")
    r.poly(mane, "$mane", smooth=True, **NONE)
    r.ellipse(29, -134, 6, 4, "$streak", rotate=-55, **NONE)
    r.draw("front")
    flobes = [(-21, -150, 9, 11, 0), (-24, -132, 9, 11, 0), (-21, -116, 8, 9, 0)]
    for x, y, a, b, rot in flobes:
        r.ellipse(x, y, a, b, "$mane", rotate=rot)
    r.ellipse(-23, -134, 4, 6, "$streak", **NONE)
    r.draw()
    part(r, "head", (58, -146))
    r.circle(60, -150, 25, "$fur")
    r.ellipse(82, -132, 17, 14, "$fur", rotate=-20).ellipse(82, -132, 17, 14, "$muzzle", rotate=-20, **NONE)
    r.ellipse(92, -137, 3.4, 2.8, "$nose", rotate=-30, **NONE)
    r.ellipse(52, -168, 9, 5, "$mane", rotate=-25, **NONE)
    r.line([[78, -124], [84, -122.5], [91, -125]], "$line", 2.6)
    hp = [[63, -170], [67, -180], [72, -190], [76, -197], [78, -189], [77, -178], [75, -168]]
    horn(r, lambda f, k: r.poly(hp, f, smooth=True, **k))
    r.draw("front")
    r.ellipse(0, -150, 21, 25, "$fur")
    r.ellipse(0, -126, 16, 12, "$fur").ellipse(0, -126, 16, 12, "$muzzle", **NONE)
    for m in (1, -1):
        r.ellipse(m * 6, -127, 3, 2.6, "$nose", **NONE)
    r.ellipse(-6, -171, 8, 4.5, "$mane", rotate=15, **NONE)
    r.line([[-5, -119.5], [0, -118], [5, -119.5]], "$line", 2.6)
    fp = [[-6, -170], [-3, -184], [0, -197], [3, -184], [6, -170]]
    horn(r, lambda f, k: r.poly(fp, f, smooth=True, **k))
    r.draw()
    eyes(r, 66, -154, (-9, 9), -152, lambda r_, x, y: RD.eye(r_, x, y, 5.8, 6.6),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 5.2))
    ear = [[46, -166], [46, -178], [49, -190], [53, -194], [57, -184], [59, -170]]
    inner = [[49, -171], [49, -181], [52.5, -188.5], [56, -180], [56, -171]]
    fear = [[10, -170], [13, -182], [18, -192], [22, -186], [22, -168]]
    finn = [[14, -174], [17, -183], [19, -186], [20, -176]]
    part(r, "ear_l", (50, -166)).poly(sh(ear, -6, 2), "$fur.shade", smooth=True)
    r.draw("front").poly(mirror(fear), "$fur", smooth=True)
    r.poly(mirror(finn), "$muzzle", smooth=True, **NONE).draw()
    part(r, "ear_r", (52, -166)).poly(ear, "$fur", smooth=True).poly(inner, "$muzzle", smooth=True, **NONE)
    r.draw("front").poly(fear, "$fur", smooth=True).poly(finn, "$muzzle", smooth=True, **NONE).draw()
    part(r, "tail_1", (-56, -110)).capsule([-56, -110], [-78, -96], 10, 9.5, "$mane")
    r.draw("front").draw()
    part(r, "tail_2", (-78, -96)).capsule([-78, -96], [-94, -68], 9.5, 7.5, "$mane")
    r.capsule([-81, -90], [-92, -72], 3.5, 3, "$streak", **NONE)
    r.draw("front").draw()
    part(r, "tail_3", (-94, -68)).capsule([-94, -68], [-92, -40], 7.5, 4.5, "$mane")
    r.draw("front").draw()
    L = 8.0
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 30 + dx, -36 + dx
        ffx = 20 if far else -20
        part(r, f"arm_upper_{s}", (fx, -76)).capsule([fx, -76], [fx, -50], L + 1, L, fill)
        r.draw("front").capsule([ffx, -72], [ffx, -50], L - 0.5, L - 1, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -50)).capsule([fx, -50], [fx, -9], L, L - 0.5, fill)
        r.draw("front").capsule([ffx, -50], [ffx, -9], L - 1, L - 1.5, "$fur").draw()
        part(r, f"hand_{s}", (fx, -8)).ellipse(fx + 2, -6, L + 2.5, 6, fill)
        r.ellipse(fx + 2, -6, L + 2.5, 6, hoof, **NONE)
        r.draw("front").ellipse(ffx, -6, L + 1, 6, "$fur").ellipse(ffx, -6, L + 1, 6, "$hoof", **NONE).draw()
        hfx = 30 if far else -30
        part(r, f"leg_upper_{s}", (hx, -84)).capsule([hx + 2, -84], [hx - 2, -50], L + 4, L, fill)
        r.draw("front").capsule([hfx, -64], [hfx, -48], L - 1.5, L - 2, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 2, -50)).capsule([hx - 2, -50], [hx, -9], L, L - 0.5, fill)
        r.draw("front").capsule([hfx, -48], [hfx, -9], L - 2, L - 2.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -8)).ellipse(hx + 2, -6, L + 2.5, 6, fill)
        r.ellipse(hx + 2, -6, L + 2.5, 6, hoof, **NONE)
        r.draw("front").ellipse(hfx, -6, L, 5.5, "$fur.shade").ellipse(hfx, -6, L, 5.5, "$hoof.shade", **NONE)
        r.draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block hooves, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[12, -116], [-24, -117], [-44, -119], [-58, -115], [-66, -104], [-68, -88], [-62, -74], [-46, -66],
            [-16, -64], [12, -64]]
    chest = [[-16, -116], [22, -116], [40, -118], [52, -111], [58, -98], [57, -82], [48, -70], [30, -64],
             [-16, -64]]
    part(r, "hips", (-24, -90)).poly(hips, "$fur")
    r.poly([[-68, -88], [-62, -74], [-46, -66], [-16, -64], [-14, -70], [-50, -73]], "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-26, -118], [26, -118], [35, -106], [38, -90], [33, -74], [24, -68], [-24, -68], [-33, -74],
              [-38, -90], [-35, -106]]
    r.poly(barrel, "$fur").poly([[38, -90], [33, -74], [24, -68], [10, -68], [35, -90]], "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (20, -90)).poly(chest, "$fur")
    r.poly([[57, -86], [48, -70], [30, -64], [8, -64], [8, -69], [34, -71]], "$fur.shade", **NONE)
    r.draw("front")
    brisket = [[-20, -112], [20, -112], [25, -96], [22, -80], [14, -72], [-14, -72], [-22, -80], [-25, -96]]
    r.poly(brisket, "$fur").poly([[25, -96], [22, -80], [14, -72], [4, -72], [21, -96]], "$fur.shade", **NONE)
    r.draw()
    mane = [[56, -170], [44, -168], [38, -158], [30, -154], [28, -142], [20, -136], [18, -124], [10, -118],
            [24, -114], [38, -130], [50, -150], [62, -162]]
    neck = [[22, -116], [36, -134], [48, -156], [60, -168], [72, -160], [72, -142], [64, -118], [58, -96],
            [44, -86], [28, -98]]
    part(r, "neck", (42, -110)).poly(mane, "$fur").poly(neck, "$fur").poly(mane, "$mane", **NONE)
    r.poly([[36, -156], [30, -152], [28, -142], [33, -144]], "$streak", **NONE)
    r.draw("front")
    fm = [[-12, -176], [-24, -164], [-30, -146], [-28, -126], [-20, -118], [-14, -140]]
    r.poly(fm, "$mane").poly([[-22, -158], [-27, -146], [-25, -132], [-21, -144]], "$streak", **NONE)
    r.draw()
    head = [[56, -176], [70, -178], [82, -168], [92, -154], [100, -142], [100, -130], [90, -124], [78, -128],
            [66, -140], [56, -156]]
    muz = [[88, -152], [96, -146], [100, -138], [100, -130], [90, -124], [80, -127], [84, -142]]
    part(r, "head", (62, -156)).poly(head, "$fur").poly(muz, "$muzzle", **NONE)
    r.poly([[100, -136], [100, -130], [90, -124], [80, -127], [80, -131], [92, -129]], "$muzzle.shade", **NONE)
    r.poly([[92, -143], [98, -142], [98, -136], [92, -137]], "$nose", **NONE)
    r.poly([[79, -127.5], [66, -140], [62, -147], [74, -138], [82, -131.5]], "$fur.shade", **NONE)
    r.poly([[56, -172], [66, -176], [64, -166], [58, -162]], "$mane", **NONE)
    r.line([[84, -131], [90, -129.5], [96, -131]], "$line", 2.8)
    hp = [[64, -175], [84, -206], [87, -205], [73, -173]]
    horn(r, lambda f, k: r.poly(hp, f, **k), grooves(hp[0], hp[3], (85.5, -205), 2, 2.7))
    r.draw("front")
    fh = sym([[0, -180], [12, -180], [18, -172], [18, -156], [14, -142], [15, -128], [11, -118], [0, -116]])
    fmz = sym([[0, -140], [13, -140], [15, -130], [11, -118], [0, -116]])
    r.poly(fh, "$fur").poly(fmz, "$muzzle", **NONE)
    r.poly([[18, -156], [14, -142], [15, -128], [11, -118], [0, -116], [0, -120], [10, -124], [12, -142]],
           "$fur.shade", **NONE)
    for m in (1, -1):
        r.poly(sh([[-3, -3], [3, -3], [3, 3], [-3, 3]], m * 7, -131), "$nose", **NONE)
    r.poly([[-10, -179], [4, -179], [-2, -168], [-8, -170]], "$mane", **NONE)
    r.line([[-6, -122.5], [0, -121], [6, -122.5]], "$line", 2.8)
    fhp = [[-5, -179], [-1.5, -208], [1.5, -208], [5, -179]]
    horn(r, lambda f, k: r.poly(fhp, f, **k), grooves(fhp[0], fhp[3], (0, -208), 2, 2.7))
    r.draw()
    eyes(r, 72, -160, (-9, 9), -160, lambda r_, x, y: D._eye_plain(r_, x, y, 34),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 34))
    ear = [[54, -170], [58, -198], [66, -174]]
    inner = [[56.5, -175], [59, -191], [63.5, -176]]
    fear = [[8, -176], [14, -198], [20, -176]]
    finn = [[11, -179], [14, -192], [17, -179]]
    part(r, "ear_l", (58, -170)).poly(sh(ear, -6, 2), "$fur.shade")
    r.draw("front").poly(mirror(fear), "$fur").poly(mirror(finn), "$muzzle", **NONE).draw()
    part(r, "ear_r", (60, -170)).poly(ear, "$fur").poly(inner, "$muzzle", **NONE)
    r.draw("front").poly(fear, "$fur").poly(finn, "$muzzle", **NONE).draw()
    part(r, "tail_1", (-62, -110)).poly(seg((-62, -110), (-78, -92), 15, 13.5, ext=3), "$mane")
    r.draw("front").draw()
    part(r, "tail_2", (-78, -92)).poly(seg((-78, -92), (-88, -64), 13.5, 11, ext=2), "$mane")
    r.poly(seg((-79, -88), (-87, -66), 4, 3.5, ext=0), "$streak", **NONE)
    r.draw("front").draw()
    part(r, "tail_3", (-88, -64)).poly([[-93.5, -66], [-82.5, -66], [-82, -46], [-88, -30], [-92, -46]], "$mane")
    r.draw("front").draw()
    for s, dx, far in (("l", -11, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 40 + dx, -44 + dx * 0.8
        fxf = 15 if far else -15
        part(r, f"arm_upper_{s}", (fx, -78)).poly(seg((fx, -80), (fx, -50), 17, 12, ext=8), fill)
        r.draw("front").poly(seg((fxf, -76), (fxf, -50), 12.5, 11, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -50)).poly(seg((fx, -50), (fx + 1, -10), 12, 10, ext=3), fill)
        r.draw("front").poly(seg((fxf, -50), (fxf, -10), 11, 10, ext=3), "$fur").draw()
        hf = [[fx - 6, 0], [fx - 6, -9], [fx + 7, -9], [fx + 8, 0]]
        part(r, f"hand_{s}", (fx + 1, -10)).poly([[fx - 6, 0], [fx - 4.5, -13], [fx + 6, -13], [fx + 8, 0]], fill)
        r.poly(hf, hoof, **NONE)
        fhf = [[fxf - 7, 0], [fxf - 6.5, -9], [fxf + 6.5, -9], [fxf + 7, 0]]
        r.draw("front").poly(fhf, "$fur").poly(fhf, "$hoof", **NONE).draw()
        hfx = 28 if far else -28
        thigh = [[hx + 18, -112], [hx + 12, -76], [hx + 6, -52], [hx - 6, -50], [hx - 14, -72], [hx - 20, -100]]
        part(r, f"leg_upper_{s}", (hx, -90)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -66), (hfx, -50), 10, 9.5, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -52)).poly(seg((hx, -54), (hx + 1, -10), 11.5, 10, ext=3), fill)
        r.draw("front").poly(seg((hfx, -50), (hfx, -10), 9.5, 9, ext=3), "$fur.shade").draw()
        hh = [[hx - 5, 0], [hx - 5, -9], [hx + 8, -9], [hx + 9, 0]]
        part(r, f"foot_{s}", (hx + 1, -10)).poly([[hx - 5, 0], [hx - 4.5, -13], [hx + 6.5, -13], [hx + 9, 0]], fill)
        r.poly(hh, hoof, **NONE)
        fhh = [[hfx - 6, 0], [hfx - 5.5, -9], [hfx + 5.5, -9], [hfx + 6, 0]]
        r.draw("front").poly(fhh, "$fur.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: a real horse contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[10, -120], [-20, -121], [-44, -124], [-62, -121], [-75, -111], [-80, -97], [-77, -84], [-66, -77],
            [-42, -73], [-12, -71], [10, -71], [14, -96]]
    chest = [[-14, -118], [10, -119.5], [30, -121], [44, -123], [56, -117], [64, -104], [66, -90], [60, -79],
             [44, -73], [-14, -71], [-18, -96]]
    part(r, "hips", (-34, -98)).poly(hips, "$fur", smooth=True)
    r.poly([[-77, -84], [-66, -77], [-42, -73], [-12, -71], [10, -71], [10, -77], [-40, -79], [-66, -84]],
           "$fur.shade", smooth=True, **NONE)
    r.draw("front")
    barrel = [[-30, -122], [30, -122], [40, -108], [43, -92], [38, -80], [28, -74], [-28, -74], [-38, -80],
              [-43, -92], [-40, -108]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[43, -92], [38, -80], [28, -74], [14, -75], [34, -82], [40, -92]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "chest", (24, -98)).poly(chest, "$fur", smooth=True)
    r.poly([[-14, -71], [44, -73], [60, -79], [54, -82], [30, -80], [-14, -78]], "$fur.shade", smooth=True, **NONE)
    r.draw("front")
    brisket = [[-21, -116], [21, -116], [26, -100], [23, -86], [15, -77], [-15, -77], [-23, -86], [-26, -100]]
    r.poly(brisket, "$fur", smooth=True)
    r.poly([[-10, -114], [10, -114], [8, -106], [-8, -106]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    mane = [[84, -184], [72, -183], [64, -176], [56, -172], [52, -162], [44, -156], [42, -146], [34, -140],
            [32, -130], [26, -124], [38, -122], [52, -140], [66, -158], [78, -172]]
    neck = [[30, -121], [42, -130], [54, -146], [66, -162], [76, -174], [88, -176], [94, -160], [90, -142],
            [80, -122], [70, -100], [58, -96], [46, -110]]
    part(r, "neck", (60, -112)).poly(mane, "$fur", smooth=True).poly(neck, "$fur", smooth=True)
    r.poly(mane, "$mane", smooth=True, **NONE)
    r.poly([[60, -170], [54, -168], [48, -158], [44, -150], [52, -152], [58, -162]], "$streak", smooth=True, **NONE)
    r.draw("front")
    fm = [[-12, -182], [-22, -172], [-28, -154], [-28, -134], [-22, -120], [-16, -132], [-15, -160]]
    r.poly(fm, "$mane", smooth=True)
    r.poly([[-20, -166], [-25, -152], [-25, -136], [-21, -146]], "$streak", smooth=True, **NONE)
    r.draw()
    head = [[76, -182], [86, -188], [96, -182], [106, -168], [116, -154], [124, -144], [124, -134], [116, -129],
            [104, -132], [96, -142], [86, -152], [76, -164], [72, -174]]
    muz = [[114, -156], [121, -148], [125, -140], [124, -134], [116, -129], [108, -131], [110, -146]]
    part(r, "head", (82, -172)).poly(head, "$fur", smooth=True).poly(muz, "$muzzle", smooth=True)
    r.ellipse(119, -143, 2.6, 1.6, "$nose", rotate=-40, **NONE)
    r.ellipse(90, -175, 4.5, 1.6, "$fur.light", rotate=-40, **NONE)
    r.poly([[76, -180], [86, -187], [92, -182], [88, -174], [82, -168], [78, -172]], "$mane", smooth=True, **NONE)
    r.line([[121, -132], [115.5, -131], [110, -132.5]], "$line", 1.6)
    hp = [[88, -184], [98, -200], [108, -214], [114, -219], [110, -208], [104, -194], [97, -180]]
    horn(r, lambda f, k: r.poly(hp, f, smooth=True, **k), grooves(hp[0], hp[-1], (113, -218), 4, 1.6),
         lambda: r.ellipse(97, -195, 1.4, 5, "$horn.light", rotate=35, **NONE))
    r.draw("front")
    fh = sym([[0, -188], [11, -188], [17, -180], [18, -166], [14, -150], [13, -134], [12, -124], [8, -118],
              [0, -117]])
    fmz = sym([[0, -138], [12, -138], [14, -128], [11, -120], [6, -117], [0, -116.5]])
    r.poly(fh, "$fur", smooth=True).poly(fmz, "$muzzle", smooth=True)
    r.poly([[17, -170], [16, -158], [13, -146], [12, -138], [9, -140], [11, -154]], "$fur.shade", smooth=True,
           **NONE)
    for m in (1, -1):
        r.ellipse(m * 6, -127, 2.6, 2, "$nose", rotate=m * 20, **NONE)
    r.ellipse(-7, -176, 1.6, 4.5, "$fur.light", rotate=20, **NONE)
    r.poly([[-10, -187], [6, -187], [2, -178], [-4, -172], [-8, -178]], "$mane", smooth=True, **NONE)
    r.line([[-5, -120.5], [0, -119.5], [5, -120.5]], "$line", 1.6)
    fhp = [[-5, -186], [-3, -204], [0, -222], [3, -204], [5, -186]]
    horn(r, lambda f, k: r.poly(fhp, f, smooth=True, **k), grooves(fhp[0], fhp[-1], (0, -220), 4, 1.6),
         lambda: r.ellipse(-1.8, -198, 1.5, 4.5, "$horn.light", **NONE))
    r.draw()
    eyes(r, 98, -164, (-10, 10), -164, lambda r_, x, y: D._eye_oval(r_, x, y, 44),
         lambda r_, x, y: D._blink(2)(r_, x, y, 40))
    ear = [[78, -180], [77, -192], [80, -202], [86, -192], [87, -182]]
    inner = [[80, -184], [80, -192], [81.5, -197], [84, -190], [84, -184]]
    fear = [[8, -184], [11, -196], [17, -206], [21, -196], [20, -184]]
    finn = [[11, -186], [14, -196], [16.5, -200], [18, -194], [18, -186]]
    part(r, "ear_l", (80, -182)).poly(sh(ear, -5, 2), "$fur.shade", smooth=True)
    r.draw("front").poly(mirror(fear), "$fur", smooth=True).poly(mirror(finn), "$muzzle", smooth=True)
    r.draw()
    part(r, "ear_r", (82, -182)).poly(ear, "$fur", smooth=True).poly(inner, "$muzzle", smooth=True)
    r.draw("front").poly(fear, "$fur", smooth=True).poly(finn, "$muzzle", smooth=True).draw()
    part(r, "tail_1", (-74, -114)).poly(seg((-74, -114), (-90, -96), 13, 13, ext=3), "$mane", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-90, -96)).poly(seg((-90, -96), (-100, -64), 13, 10.5, ext=3), "$mane", smooth=True)
    r.poly(seg((-91, -92), (-99, -68), 3.5, 3, ext=0), "$streak", smooth=True, **NONE)
    r.draw("front").draw()
    part(r, "tail_3", (-100, -64)).poly([[-105, -67], [-95, -67], [-93, -48], [-97, -30], [-102, -46]], "$mane",
                                        smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 46 + dx, -58 + dx * 0.8
        fxf = 15 if far else -15
        part(r, f"arm_upper_{s}", (fx, -96))
        r.poly([[fx - 12, -100], [fx + 12, -102], [fx + 8, -72], [fx + 5, -52], [fx - 5, -52], [fx - 9, -72]],
               fill, smooth=True)
        r.draw("front").poly(seg((fxf, -84), (fxf, -50), 13, 10, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -52)).poly(seg((fx, -54), (fx + 1, -11), 9.5, 8, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -50), (fxf, -11), 10, 8.5, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -11)).poly(seg((fx + 1, -13), (fx + 2, -7), 8, 9, ext=2), fill, smooth=True)
        hf = [[fx - 4, 0], [fx - 4, -8], [fx + 6, -8], [fx + 9, 0]]
        r.poly(hf, fill).poly(hf, hoof, **NONE)
        fhf = [[fxf - 6, 0], [fxf - 5, -8], [fxf + 5, -8], [fxf + 6, 0]]
        r.draw("front").poly(seg((fxf, -13), (fxf, -7), 8.5, 9.5, ext=2), "$fur", smooth=True).poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 30 if far else -30
        bk = 7 if far else 0
        thigh = [[hx + 22, -116], [hx + 14, -82], [hx + 8, -64], [hx + 4, -52], [hx - 8, -52], [hx - 12, -64],
                 [hx - 24 + bk * 0.6, -88], [hx - 26 + bk, -106]]
        part(r, f"leg_upper_{s}", (hx, -100)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -74), (hfx, -50), 10, 8.5, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 2, -54)).poly(seg((hx - 2, -56), (hx + 1, -11), 9, 8, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -50), (hfx, -11), 8.5, 7.5, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -11)).poly(seg((hx + 1, -13), (hx + 2, -7), 8, 9, ext=2), fill, smooth=True)
        hh = [[hx - 3, 0], [hx - 3, -8], [hx + 7, -8], [hx + 10, 0]]
        r.poly(hh, fill).poly(hh, hoof, **NONE)
        fhh = [[hfx - 5, 0], [hfx - 4, -8], [hfx + 4, -8], [hfx + 5, 0]]
        r.draw("front").poly(seg((hfx, -13), (hfx, -7), 7.5, 8, ext=2), "$fur.shade", smooth=True)
        r.poly(fhh, "$fur.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#fbf8fd", "mane": "#ff8fb8", "streak": "#9b6bff", "horn": "#f0b040", "hoof": "#b9a6e0",
                "muzzle": "#ffc4d6", "nose": "#c0507a", "eye": "#2b2118", "line": "#3a2f52"},
    "simple": {"fur": "#f8f5fa", "mane": "#ff8fb0", "streak": "#9b6bff", "horn": "#ffd23f", "hoof": "#ab9cd0",
               "muzzle": "#ffc6d6", "nose": "#b84a70", "eye": "#2b2118", "line": "#5c5276"},
    "professional": {"fur": "#f4f1f6", "mane": "#d98aaa", "streak": "#7b5ea8", "horn": "#e2b843",
                     "hoof": "#9c92b0", "muzzle": "#ebbcc8", "nose": "#8a4a5e", "eye": "#262b33",
                     "line": "#4b4460"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 240, "w": 230, "d": 85}, "simple": {"h": 240, "w": 230, "d": 80},
        "professional": {"h": 240, "w": 250, "d": 80}}


def _build_body(style: str) -> Rig:
    """One style of the unicorn: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Unicorn", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} white unicorn with a golden spiral horn and a flowing pink mane "
                             "and tail, side view facing right; front view; walks (hoofed), blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "unicorn"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"unicorn-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
