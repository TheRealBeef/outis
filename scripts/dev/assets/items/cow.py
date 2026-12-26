#!/usr/bin/env python3
"""The cow in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/cow.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/cow.py --style simple --save  # check, and save when the self-check is clear

Holstein-type dairy cow: white coat with clean black patches, deep barrel body with a straight back, hook bone
over the hip and a square rump, short legs with dark hooves, head carried forward at back height with a broad
pink muzzle, short cream horns curving up and out, ears out to the side under them, small pink udder, long tail
hanging to the hock with a dark tuft. Front view: the head forward over the chest, forelegs apart, hind legs
peeking out wider behind.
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

META = dict(id="cow", name="cow", emoji="1F404", group="animals_nature", subgroup="animal-mammal",
            tags=["cow", "animal", "mammal", "farm", "cattle", "dairy"], kind="creature", template="quadruped",
            plan="hoofed", drawn="side", main="fur", tier=1, aliases=["cattle", "dairy cow"])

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


def horn_ear(r, base, horn, ear, inner=None, horn_fill="$horn"):
    """An ear part carrying its side's horn: the horn's base-fill copy first (stroked: it joins the silhouette and
    keeps the part's first fill), the ear, its pink inside, then the horn colour laid on unstroked.
    horn / ear / inner: callables (fill, kw) drawing one shape."""
    if horn:
        horn(base, {})
    ear(base, {})
    if inner:
        inner("$udder", NONE)
    if horn:
        horn(horn_fill, NONE)


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-22, -70)).ellipse(-22, -71, 36, 26, "$fur").ellipse(0, -76, 28, 21, "$fur")
    r.ellipse(-26, -80, 15, 11, "$spot", rotate=-10, **NONE)
    r.ellipse(-26, -48, 9, 6, "$fur").ellipse(-26, -48, 9, 6, "$udder", **NONE)
    r.draw("front").ellipse(0, -72, 32, 26, "$fur").draw()
    part(r, "chest", (18, -72)).ellipse(18, -71, 33, 26, "$fur")
    r.ellipse(20, -84, 11, 8, "$spot", rotate=8, **NONE)
    r.draw("front").ellipse(0, -64, 24, 21, "$fur").draw()
    part(r, "neck", (44, -86)).ellipse(48, -92, 14, 15, "$fur", rotate=-30)
    r.draw("front").draw()
    part(r, "head", (56, -100))
    r.ellipse(66, -106, 19, 18, "$fur")
    r.ellipse(84, -94, 14, 12, "$fur").ellipse(84, -94, 14, 12, "$muzzle", **NONE)
    r.ellipse(62, -119, 8, 5, "$spot", rotate=-20, **NONE)
    r.ellipse(89, -98, 3, 2.6, "$nose", **NONE).ellipse(80, -99, 2.8, 2.4, "$nose", **NONE)
    r.line([[76, -87], [83, -85.5], [90, -88]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -100, 20, 19, "$fur")
    r.ellipse(0, -82, 15.5, 11, "$fur").ellipse(0, -82, 15.5, 11, "$muzzle", **NONE)
    r.ellipse(9, -112, 6.5, 5.5, "$spot", **NONE)
    for m in (1, -1):
        r.ellipse(m * 6, -84, 3, 2.6, "$nose", **NONE)
    r.line([[-5, -76], [0, -74.5], [5, -76]], "$line", 2.6)
    r.draw()
    eyes(r, 72, -110, (-8, 8), -103, lambda r_, x, y: RD.eye(r_, x, y, 3.6, 4.6),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.6))
    NH = [[63, -119], [65, -128], [70, -136], [76, -139], [74, -131], [71, -121]]
    FH = [[8, -115], [14, -126], [20, -134], [25, -133], [20, -123], [15, -112]]

    def poly(pts, **kw):
        return lambda f, k: r.poly(pts, f, smooth=True, **{**kw, **k})

    def ell(*a, **kw):
        return lambda f, k: r.ellipse(*a, f, **{**kw, **k})
    part(r, "ear_l", (58, -116))
    horn_ear(r, "$fur.shade", poly(sh(NH, -10, 1)), ell(44, -118, 10, 4.6, rotate=-16), horn_fill="$horn.shade")
    r.draw("front")
    horn_ear(r, "$fur", poly(mirror(FH)), ell(-27, -104, 10, 5.5, rotate=-12),
             ell(-28, -104, 6, 3, rotate=-12))
    r.draw()
    part(r, "ear_r", (58, -112))
    horn_ear(r, "$fur", poly(NH), ell(42, -111, 11, 5.5, rotate=-10), ell(39, -111, 6, 2.8, rotate=-10))
    r.draw("front")
    horn_ear(r, "$fur", poly(FH), ell(27, -104, 10, 5.5, rotate=12), ell(28, -104, 6, 3, rotate=12))
    r.draw()
    # tail: hangs from the top of the rump to the hock, three tapering pills and a dark pointed tuft
    part(r, "tail_1", (-54, -88)).capsule([-54, -88], [-60, -72], 4.4, 3.2, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-60, -72)).capsule([-60, -72], [-62, -54], 3.2, 2.4, "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-62, -54)).capsule([-62, -54], [-62, -40], 2.4, 2.1, "$fur")
    tuft = "M -62 -44 Q -59 -36 -60.5 -29 L -62 -21 L -63.5 -29 Q -65 -36 -62 -44 Z"
    r.path(tuft, "$fur").path(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    L = 7.0
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 30 + dx, -36 + dx
        ffx = 18 if far else -18
        part(r, f"arm_upper_{s}", (fx, -60)).capsule([fx, -60], [fx, -26], L + 1, L, fill)
        r.draw("front").capsule([ffx, -56], [ffx, -26], L, L, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -26)).capsule([fx, -26], [fx, -7], L, L - 0.5, fill)
        r.draw("front").capsule([ffx, -26], [ffx, -7], L, L - 0.5, "$fur").draw()
        part(r, f"hand_{s}", (fx, -6)).ellipse(fx + 2, -5, L + 2.5, 5, fill)
        r.ellipse(fx + 2, -5, L + 2.5, 5, hoof, **NONE)
        r.draw("front").ellipse(ffx, -5, L + 1, 5, "$fur").ellipse(ffx, -5, L + 1, 5, "$hoof", **NONE).draw()
        hfx = 26 if far else -26
        part(r, f"leg_upper_{s}", (hx, -64)).capsule([hx + 2, -64], [hx - 2, -28], L + 3, L, fill)
        r.draw("front").capsule([hfx, -50], [hfx, -26], L - 0.5, L - 1, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 2, -28)).capsule([hx - 2, -28], [hx, -7], L, L - 0.5, fill)
        r.draw("front").capsule([hfx, -26], [hfx, -7], L - 1, L - 1.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -6)).ellipse(hx + 2, -5, L + 2.5, 5, fill)
        r.ellipse(hx + 2, -5, L + 2.5, 5, hoof, **NONE)
        r.draw("front").ellipse(hfx, -5, L + 1, 4.5, "$fur.shade").ellipse(hfx, -5, L + 1, 4.5, "$hoof.shade", **NONE)
        r.draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block hooves, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[14, -102], [-28, -102], [-46, -106], [-62, -103], [-70, -96], [-72, -74], [-66, -58], [-52, -50],
            [-24, -47], [14, -47]]
    chest = [[-20, -102], [30, -102], [44, -106], [54, -100], [62, -86], [62, -66], [54, -52], [36, -46],
             [-20, -47]]
    part(r, "hips", (-24, -76)).poly(hips, "$fur")
    udder = [[-38, -50], [-20, -50], [-21, -42], [-25, -38], [-33, -38], [-37, -42]]
    r.poly(udder, "$fur").poly(udder, "$udder", **NONE)
    r.poly([[-70, -78], [-66, -58], [-52, -50], [-24, -47], [-22, -52], [-58, -56]], "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-28, -104], [28, -104], [38, -92], [41, -76], [36, -58], [26, -52], [-26, -52], [-36, -58],
              [-41, -76], [-38, -92]]
    r.poly(barrel, "$fur").poly([[41, -76], [36, -58], [26, -52], [12, -52], [38, -76]], "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (20, -76)).poly(chest, "$fur")
    r.poly([[-16, -99], [12, -99], [16, -90], [6, -80], [-4, -84], [-12, -70], [-18, -84]], "$spot", **NONE)
    r.poly([[32, -99], [44, -100], [47, -91], [36, -86]], "$spot", **NONE)
    r.poly([[62, -74], [62, -66], [54, -52], [36, -46], [10, -47], [10, -52], [38, -56]], "$fur.shade", **NONE)
    r.draw("front").draw()
    part(r, "neck", (50, -92)).poly([[40, -104], [66, -116], [80, -98], [64, -66], [50, -70]], "$fur")
    r.draw("front").draw()
    head = [[64, -124], [80, -126], [92, -116], [102, -106], [107, -97], [105, -84], [94, -79], [78, -86],
            [66, -98], [62, -112]]
    muz = [[92, -105], [101, -104], [105, -96], [103, -85], [94, -81], [87, -84], [87, -98]]
    part(r, "head", (68, -108)).poly(head, "$fur").poly(muz, "$muzzle", **NONE)
    r.poly([[99, -99], [104, -98], [104, -94], [99, -93]], "$nose", **NONE)
    r.line([[90, -86.5], [96, -85], [102, -87]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -132], [13, -132], [19, -124], [19, -110], [16, -102], [18, -93], [16, -79], [0, -76]])
    fm = sym([[0, -100], [14, -100], [16, -93], [14, -81], [0, -78.5]])
    r.poly(fh, "$fur").poly(fm, "$muzzle", **NONE)
    r.poly([[4, -132], [13, -132], [18, -124], [9, -117], [3, -123]], "$spot", **NONE)
    for m in (1, -1):
        r.poly(sh([[-2.5, -2.5], [2.5, -2.5], [2.5, 2.5], [-2.5, 2.5]], m * 7, -91), "$nose", **NONE)
    r.line([[-6, -83.5], [0, -82], [6, -83.5]], "$line", 2.4)
    r.draw()
    eyes(r, 82, -112, (-9, 9), -113, lambda r_, x, y: D._eye_plain(r_, x, y, 34),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 34))
    hn = [[71, -121], [78, -123], [84, -138], [80, -139]]
    fhorn = [[9, -130], [15, -128], [27, -138], [25, -144]]
    ear = [[66, -114], [46, -121], [41, -113], [62, -106]]
    fear = [[17, -118], [36, -123], [39, -112], [17, -108]]
    fin = [[21, -116], [33, -119], [35, -113], [21, -111]]

    def poly(pts):
        return lambda f, k: r.poly(pts, f, **k)
    part(r, "ear_l", (66, -120))
    horn_ear(r, "$fur.shade", poly(sh(hn, -9, 1)), poly(sh(ear, -2, -7)), horn_fill="$horn.shade")
    r.draw("front")
    horn_ear(r, "$fur", poly(mirror(fhorn)), poly(mirror(fear)), poly(mirror(fin)))
    r.draw()
    part(r, "ear_r", (70, -116))
    horn_ear(r, "$fur", poly(hn), poly(ear), poly([[58, -114], [47, -118], [45, -114], [56, -110]]))
    r.draw("front")
    horn_ear(r, "$fur", poly(fhorn), poly(fear), poly(fin))
    r.draw()
    # tail: three tapered quads hanging from the rump to the hock, a dark pointed tuft
    part(r, "tail_1", (-66, -98)).poly(seg((-66, -98), (-74, -78), 9.6, 6.6, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-74, -78)).poly(seg((-74, -78), (-76, -56), 6.6, 5.2, ext=2), "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-76, -56)).poly(seg((-76, -56), (-76, -42), 5.2, 4.8, ext=2), "$fur")
    tuft = [[-78.4, -45], [-73.6, -45], [-73.4, -36], [-76, -23], [-78.6, -36]]
    r.poly(tuft, "$fur").poly(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -11, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 42 + dx, -50 + dx * 0.6
        fxf = 13 if far else -13
        part(r, f"arm_upper_{s}", (fx, -62)).poly(seg((fx, -64), (fx, -28), 17, 12, ext=8), fill)
        r.draw("front").poly(seg((fxf, -58), (fxf, -28), 13, 11.5, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -28)).poly(seg((fx, -28), (fx + 1, -8), 12, 10.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -28), (fxf, -8), 11.5, 10.5, ext=3), "$fur").draw()
        hf = [[fx - 6, 0], [fx - 6, -9], [fx + 7, -9], [fx + 8, 0]]
        part(r, f"hand_{s}", (fx + 1, -8)).poly([[fx - 6, 0], [fx - 4.2, -12], [fx + 6.2, -12], [fx + 8, 0]], fill)
        r.poly(hf, hoof, **NONE)
        fhf = [[fxf - 7, 0], [fxf - 6.5, -9], [fxf + 6.5, -9], [fxf + 7, 0]]
        r.draw("front").poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 29 if far else -29
        thigh = [[hx + 18, -96], [hx + 12, -58], [hx + 6, -30], [hx - 6, -30], [hx - 16, -60], [hx - 20, -90]]
        part(r, f"leg_upper_{s}", (hx, -78)).poly(thigh, fill)
        if not far:
            r.poly([[hx - 2, -96], [hx + 15, -94], [hx + 11, -68], [hx + 2, -74], [hx - 8, -60], [hx - 15, -78],
                    [hx - 16, -90]],
                   "$spot", **NONE)
        r.draw("front").poly(seg((hfx, -54), (hfx, -28), 11, 10, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -30)).poly(seg((hx, -32), (hx + 1, -8), 12, 10.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -28), (hfx, -8), 10, 9.5, ext=3), "$fur.shade").draw()
        hh = [[hx - 5, 0], [hx - 5, -9], [hx + 8, -9], [hx + 9, 0]]
        part(r, f"foot_{s}", (hx + 1, -8)).poly([[hx - 5, 0], [hx - 4.2, -12], [hx + 6.2, -12], [hx + 9, 0]], fill)
        r.poly(hh, hoof, **NONE)
        fhh = [[hfx - 6, 0], [hfx - 5.5, -9], [hfx + 5.5, -9], [hfx + 6, 0]]
        r.draw("front").poly(fhh, "$fur.shade")
        r.poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real Holstein contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[10, -121.5], [-12, -122], [-30, -122], [-56, -122.5], [-78, -121], [-91, -116], [-98, -107],
            [-100, -96], [-94, -80], [-80, -66], [-56, -60], [-30, -57], [12, -57], [18, -80], [18, -108]]
    chest = [[-12, -108], [2, -120], [16, -122], [32, -122], [44, -122.5], [58, -116], [70, -100], [74, -84],
             [70, -68], [58, -60], [30, -56], [-12, -57], [-16, -80]]
    part(r, "hips", (-40, -90)).poly(hips, "$fur", smooth=True)
    r.poly([[-88, -116], [-66, -119], [-48, -117], [-50, -100], [-58, -84], [-74, -80], [-90, -94]], "$spot",
           smooth=True, **NONE)
    r.poly([[-80, -66], [-56, -60], [-30, -57], [12, -57], [12, -66], [-30, -67], [-56, -70], [-76, -75]],
           "$fur.shade", smooth=True, **NONE)
    udder = [[-46, -60], [-22, -60], [-21, -52], [-26, -46], [-40, -46], [-46, -52]]
    r.poly(udder, "$fur", smooth=True).poly(udder, "$udder", smooth=True, **NONE)
    for tx in (-40, -28):
        r.ellipse(tx, -48, 1.8, 2.4, "$udder.shade", **NONE)
    r.draw("front")
    barrel = [[-32, -122], [32, -122], [43, -106], [47, -88], [42, -70], [30, -62], [-30, -62], [-42, -70],
              [-47, -88], [-43, -106]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[47, -88], [42, -70], [30, -62], [16, -63], [36, -72], [44, -88]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "chest", (24, -92)).poly(chest, "$fur", smooth=True)
    r.poly([[22, -118], [46, -120], [56, -108], [50, -92], [30, -88], [20, -102]], "$spot", smooth=True, **NONE)
    r.poly([[-18, -114], [8, -116], [14, -104], [4, -96], [8, -84], [-6, -80], [-18, -92]], "$spot", smooth=True,
           **NONE)
    r.poly([[-24, -57], [30, -56], [58, -60], [70, -68], [62, -68], [30, -66], [-24, -66]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    brisket = [[-22, -108], [22, -108], [27, -90], [24, -72], [16, -63], [-16, -63], [-24, -72], [-27, -90]]
    r.poly(brisket, "$fur", smooth=True)
    r.poly([[-21, -88], [21, -88], [23, -76], [10, -69], [-10, -69], [-23, -76]], "$fur.shade", smooth=True,
           **NONE)
    r.draw()
    neck = [[36, -122.5], [54, -124.5], [72, -128], [90, -130], [100, -112], [96, -98], [84, -86], [74, -72],
            [66, -70], [58, -90], [44, -112]]
    part(r, "neck", (66, -110)).poly(neck, "$fur", smooth=True)
    r.poly([[76, -82], [86, -88], [84, -80], [74, -72]], "$fur.shade", smooth=True, **NONE)
    r.draw("front").draw()
    head = [[88, -134], [100, -134], [112, -126], [124, -112], [134, -102], [138, -92], [136, -84], [128, -80],
            [116, -84], [104, -92], [94, -100], [86, -114]]
    muz = [[122, -110], [132, -104], [138, -94], [136, -84], [128, -80], [118, -84], [116, -96]]
    part(r, "head", (94, -118)).poly(head, "$fur", smooth=True).poly(muz, "$muzzle", smooth=True)
    r.poly([[90, -131], [98, -133], [100, -124], [94, -112], [88, -116]], "$spot", smooth=True, **NONE)
    r.poly([[106, -92], [116, -86], [128, -81], [116, -82], [104, -89]], "$fur.shade", smooth=True, **NONE)
    r.ellipse(132, -96, 2.6, 1.8, "$nose", rotate=-30, **NONE)
    r.ellipse(126, -103, 3.6, 1.5, "$muzzle.light", rotate=30, **NONE)
    r.line([[134, -86], [128, -84.4], [121, -85.6]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -136], [12, -136], [17, -128], [17, -114], [13, -100], [12, -88], [0, -86]])
    fm = sym([[0, -96], [12, -96], [15, -88], [14, -80], [9, -74], [0, -73]])
    r.poly(fh, "$fur", smooth=True).poly(fm, "$muzzle", smooth=True)
    r.poly([[2, -135], [12, -135], [16, -128], [8, -124], [2, -127]], "$spot", smooth=True, **NONE)
    for m in (1, -1):
        r.ellipse(m * 6, -84, 2.6, 2, "$nose", rotate=m * 20, **NONE)
    r.ellipse(-5, -92, 3.6, 1.5, "$muzzle.light", rotate=-10, **NONE)
    r.line([[-6, -76.5], [0, -75.5], [6, -76.5]], "$line", 1.6)
    r.draw()
    eyes(r, 106, -118, (-9, 9), -116, lambda r_, x, y: D._eye_oval(r_, x, y, 44),
         lambda r_, x, y: D._blink(2)(r_, x, y, 40))
    horn = [[93, -130], [100, -133], [104, -142], [106, -150], [101, -146], [95, -138]]
    fhorn = [[9, -132], [15, -130], [24, -138], [28, -150], [23, -146], [15, -138]]
    ear = [[88, -127], [76, -136], [63, -135], [68, -127], [86, -121]]
    fear = [[15, -125], [31, -130], [41, -124], [31, -116], [15, -116]]
    fin = [[19, -123], [31, -126], [36, -123], [30, -119], [19, -119]]

    def poly(pts):
        return lambda f, k: r.poly(pts, f, smooth=True, **k)
    part(r, "ear_l", (90, -126))
    horn_ear(r, "$fur.shade", poly(sh(horn, -8, 1)), poly(sh(ear, -4, -4)), horn_fill="$horn.shade")
    r.draw("front")
    horn_ear(r, "$fur", poly(mirror(fhorn)), poly(mirror(fear)), poly(mirror(fin)))
    r.draw()
    part(r, "ear_r", (92, -122))
    horn_ear(r, "$fur", poly(horn), poly(ear), poly([[80, -128], [74, -132], [67, -132], [70, -128], [80, -125]]))
    r.ellipse(101, -141, 1.6, 3.6, "$horn.light", rotate=-20, **NONE)
    r.draw("front")
    horn_ear(r, "$fur", poly(fhorn), poly(fear), poly(fin))
    r.draw()
    # tail: hangs close down the rump to the hock, three tapering pieces, a dark tuft
    part(r, "tail_1", (-95, -109)).poly(seg((-95, -109), (-101, -86), 6, 3.8, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-101, -86)).poly(seg((-101, -86), (-102, -60), 3.8, 3.0, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_3", (-102, -60)).poly(seg((-102, -60), (-102, -42), 3.0, 2.6, ext=2), "$fur", smooth=True)
    tuft = [[-103.3, -47], [-100.7, -47], [-100, -36], [-102, -23], [-104, -36]]
    r.poly(tuft, "$fur", smooth=True).poly(tuft, "$tuft", smooth=True, **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 50 + dx, -66 + dx * 0.8
        fxf = 16 if far else -16
        part(r, f"arm_upper_{s}", (fx, -92))
        r.poly([[fx - 12, -96], [fx + 12, -98], [fx + 8, -60], [fx + 5, -34], [fx - 5, -34], [fx - 9, -60]], fill,
               smooth=True)
        r.draw("front").poly(seg((fxf, -68), (fxf, -32), 14.5, 11, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -34)).poly(seg((fx, -36), (fx + 1, -10), 10, 8.5, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -34), (fxf, -10), 11, 9.5, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -10)).poly(seg((fx + 1, -12), (fx + 2, -7), 8.5, 9, ext=2), fill, smooth=True)
        hf = [[fx - 4, 0], [fx - 4, -8], [fx + 6, -8], [fx + 9, 0]]
        r.poly(hf, fill).poly(hf, hoof, **NONE)
        fhf = [[fxf - 6, 0], [fxf - 5, -8], [fxf + 5, -8], [fxf + 6, 0]]
        r.draw("front").poly(seg((fxf, -12), (fxf, -7), 9, 9.5, ext=2), "$fur", smooth=True).poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 33 if far else -33
        bk = 7 if far else 0
        thigh = [[hx + 22, -112], [hx + 14, -70], [hx + 6, -50], [hx + 4, -34], [hx - 8, -34], [hx - 12, -50],
                 [hx - 26 + bk * 0.6, -80], [hx - 30 + bk, -102]]
        part(r, f"leg_upper_{s}", (hx, -96)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -62), (hfx, -32), 11, 9, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 2, -36)).poly(seg((hx - 2, -38), (hx + 1, -10), 10, 8.5, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -32), (hfx, -10), 9, 8, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -10)).poly(seg((hx + 1, -12), (hx + 2, -7), 8.5, 9, ext=2), fill, smooth=True)
        hh = [[hx - 3, 0], [hx - 3, -8], [hx + 7, -8], [hx + 10, 0]]
        r.poly(hh, fill).poly(hh, hoof, **NONE)
        fhh = [[hfx - 5, 0], [hfx - 4, -8], [hfx + 4, -8], [hfx + 5, 0]]
        r.draw("front").poly(seg((hfx, -12), (hfx, -7), 8, 8, ext=2), "$fur.shade", smooth=True)
        r.poly(fhh, "$fur.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#f7f4ee", "spot": "#3a3d45", "muzzle": "#ff8fa3", "udder": "#ff8fa3", "horn": "#ffe7b0",
                "hoof": "#5d606a", "tuft": "#3a3d45", "nose": "#8a3048", "eye": "#2b2118", "line": "#2b2b33"},
    "simple": {"fur": "#f4f1ea", "spot": "#3f434b", "muzzle": "#ff9fb0", "udder": "#ff9fb0", "horn": "#fff3dc",
               "hoof": "#4a4f5a", "tuft": "#3f434b", "nose": "#8a3048", "eye": "#2b2118", "line": "#4d5058"},
    "professional": {"fur": "#f2efe8", "spot": "#2f3238", "muzzle": "#e9a3a8", "udder": "#e9a3a8",
                     "horn": "#e8dcc0", "hoof": "#4a4f5a", "tuft": "#2f3238", "nose": "#7a3a40", "eye": "#262b33",
                     "line": "#3e4148"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 150, "w": 190, "d": 80}, "simple": {"h": 150, "w": 205, "d": 80},
        "professional": {"h": 150, "w": 255, "d": 94}}


def _build_body(style: str) -> Rig:
    """One style of the cow: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Cow", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} black-and-white dairy cow with short horns and a pink muzzle, "
                             "side view facing right; front view; walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "cow2",
                                                  "sheets"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"cow-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
