#!/usr/bin/env python3
"""The ox in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/ox.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/ox.py --style simple --save  # check, and save when the self-check is clear

Draught ox: reddish-brown coat, heavy shoulders with a hump at the withers and a back that slopes down to the
rump, a deep dewlap under the neck, the head carried low with a broad cream muzzle, long cream horns sweeping out
and up from the poll (the signature: they make it an ox, not a cow), ears out to the side under them, sturdy legs
with dark hooves, a long tail hanging to the hock with a dark tuft. Front view: the wide lyre of horns over the
head, forelegs apart, hind legs peeking out wider behind.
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

from outis_anim import Rig, bounds, even, ribbon, shade_split, spline  # noqa: E402

META = dict(id="ox", name="ox", emoji="1F402", group="animals_nature", subgroup="animal-mammal",
            tags=["ox", "animal", "mammal", "farm", "cattle", "bull", "draught", "horns"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=2, aliases=["bullock", "bull"])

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


def horn_curve(ctrl, w0, w1, tip, smooth=True):
    """A horn: a tapered ribbon along a curved centre line (base at ctrl[0]), closed in a short point."""
    if smooth:
        centre = even(spline(ctrl, per=8, closed=False), 3, closed=False)
    else:
        centre = ctrl
    return [[round(x, 2), round(y, 2)] for x, y in ribbon(centre, w0, w1, tip=tip)]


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


def horn_ear(r, base, horn, ear, inner=None, horn_fill="$horn", tip=None, tip_fill="$tip"):
    """An ear part carrying its side's horn: the horn's base-fill copy first (stroked: it joins the silhouette and
    keeps the part's first fill), the ear, its inside, then the horn colour laid on unstroked (and its dark tip).
    horn / ear / inner / tip: callables (fill, kw) drawing one shape."""
    horn(base, {})
    ear(base, {})
    if inner:
        inner("$inner", NONE)
    horn(horn_fill, NONE)
    if tip:
        tip(tip_fill, NONE)


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-22, -68)).ellipse(-24, -70, 34, 25, "$fur").ellipse(-2, -74, 28, 22, "$fur")
    r.draw("front").ellipse(0, -72, 34, 27, "$fur").draw()
    part(r, "chest", (18, -72)).ellipse(20, -74, 34, 29, "$fur").ellipse(12, -93, 22, 13, "$fur")
    r.draw("front").ellipse(0, -64, 26, 22, "$fur").ellipse(0, -60, 14, 12, "$belly", **NONE).draw()
    # neck: a thick blob from the hump down to the low head, the dewlap hanging under it
    part(r, "neck", (42, -84)).ellipse(46, -86, 16, 17, "$fur", rotate=-30).ellipse(46, -64, 9, 12, "$fur")
    r.draw("front").draw()
    part(r, "head", (56, -92))
    r.ellipse(66, -94, 19, 18, "$fur")
    r.ellipse(83, -81, 14, 12, "$fur").ellipse(83, -81, 14, 12, "$muzzle", **NONE)
    r.ellipse(89, -85, 3, 2.6, "$nose", **NONE).ellipse(80, -86, 2.8, 2.4, "$nose", **NONE)
    r.line([[75, -74], [82, -72.5], [89, -75]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -94, 20, 19, "$fur")
    r.ellipse(0, -76, 15.5, 11, "$fur").ellipse(0, -76, 15.5, 11, "$muzzle", **NONE)
    for m in (1, -1):
        r.ellipse(m * 6, -78, 3, 2.6, "$nose", **NONE)
    r.line([[-5, -70], [0, -68.5], [5, -70]], "$line", 2.6)
    r.draw()
    eyes(r, 71, -101, (-8, 8), -97, lambda r_, x, y: RD.eye(r_, x, y, 3.6, 4.6),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.6))
    NH = horn_curve([[62, -106], [61, -118], [66, -129], [76, -136], [84, -137]], 11, 4, 3)
    NT = horn_curve([[76, -136], [84, -137]], 4.4, 3.6, 3, smooth=False)
    FH = horn_curve([[9, -106], [22, -112], [34, -116], [42, -126], [42, -138]], 11, 4, 3)
    FT = horn_curve([[42.6, -130], [42, -138]], 4.6, 3.8, 3, smooth=False)

    def poly(pts, **kw):
        return lambda f, k: r.poly(pts, f, smooth=True, **{**kw, **k})

    def ell(*a, **kw):
        return lambda f, k: r.ellipse(*a, f, **{**kw, **k})
    part(r, "ear_l", (58, -106))
    horn_ear(r, "$fur.shade", poly(sh(NH, -9, 1)), ell(47, -108, 10, 4.6, rotate=-22), horn_fill="$horn.shade",
             tip=poly(sh(NT, -9, 1)), tip_fill="$tip.shade")
    r.draw("front")
    horn_ear(r, "$fur", poly(mirror(FH)), ell(-26, -100, 10, 5.5, rotate=-14), ell(-27, -100, 6, 3, rotate=-14),
             tip=poly(mirror(FT)))
    r.draw()
    part(r, "ear_r", (58, -104))
    horn_ear(r, "$fur", poly(NH), ell(48, -105, 11, 5.5, rotate=-20), ell(45, -104, 6, 2.8, rotate=-20),
             tip=poly(NT))
    r.draw("front")
    horn_ear(r, "$fur", poly(FH), ell(26, -100, 10, 5.5, rotate=14), ell(27, -100, 6, 3, rotate=14),
             tip=poly(FT))
    r.draw()
    # tail: hangs from the top of the rump to the hock, three tapering pills and a dark pointed tuft
    part(r, "tail_1", (-54, -86)).capsule([-54, -86], [-60, -70], 4.6, 3.4, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-60, -70)).capsule([-60, -70], [-62, -52], 3.4, 2.6, "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-62, -52)).capsule([-62, -52], [-62, -38], 2.6, 2.2, "$fur")
    tuft = "M -62 -43 Q -58.5 -35 -60 -28 L -62 -19 L -64 -28 Q -65.5 -35 -62 -43 Z"
    r.path(tuft, "$fur").path(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    L = 8.0
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 30 + dx, -36 + dx
        ffx = 18 if far else -18
        part(r, f"arm_upper_{s}", (fx, -60)).capsule([fx, -62], [fx, -26], L + 2, L, fill)
        r.draw("front").capsule([ffx, -54], [ffx, -26], L, L, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -26)).capsule([fx, -26], [fx, -7], L, L - 0.5, fill)
        r.draw("front").capsule([ffx, -26], [ffx, -7], L, L - 0.5, "$fur").draw()
        part(r, f"hand_{s}", (fx, -6)).ellipse(fx + 2, -5, L + 2.5, 5, fill)
        r.ellipse(fx + 2, -5, L + 2.5, 5, hoof, **NONE)
        r.draw("front").ellipse(ffx, -5, L + 1, 5, "$fur").ellipse(ffx, -5, L + 1, 5, "$hoof", **NONE).draw()
        hfx = 27 if far else -27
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
    hips = [[14, -98], [-28, -97], [-46, -99], [-62, -97], [-70, -90], [-72, -72], [-66, -56], [-52, -49],
            [-24, -47], [14, -47]]
    chest = [[-20, -98], [4, -106], [24, -112], [40, -108], [54, -96], [62, -80], [62, -64], [54, -52],
             [36, -46], [-20, -47]]
    part(r, "hips", (-24, -74)).poly(hips, "$fur")
    lit, dark = shade_split(hips, (-74, -66), (14, -44), least=4)
    r.poly(dark, "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-28, -100], [28, -100], [38, -88], [41, -72], [36, -56], [26, -50], [-26, -50], [-36, -56],
              [-41, -72], [-38, -88]]
    r.poly(barrel, "$fur").poly([[41, -72], [36, -56], [26, -50], [12, -50], [38, -72]], "$fur.shade", **NONE)
    r.draw()
    part(r, "chest", (20, -76)).poly(chest, "$fur")
    r.poly([[62, -70], [62, -64], [54, -52], [36, -46], [10, -47], [10, -52], [38, -55]], "$fur.shade", **NONE)
    r.draw("front")
    fb = sym([[0, -88], [22, -88], [27, -76], [24, -60], [14, -52], [0, -50]])
    r.poly(fb, "$fur").poly(sym([[0, -72], [10, -72], [12, -62], [6, -55], [0, -54]]), "$belly", **NONE)
    r.draw()
    part(r, "neck", (48, -88)).poly([[30, -108], [56, -104], [76, -90], [70, -66], [60, -52], [52, -54],
                                     [46, -72]], "$fur")
    r.draw("front").draw()
    head = [[62, -112], [78, -112], [90, -102], [100, -92], [105, -83], [103, -70], [92, -65], [76, -72],
            [64, -84], [60, -98]]
    muz = [[90, -91], [99, -90], [103, -82], [101, -71], [92, -67], [85, -70], [85, -84]]
    part(r, "head", (66, -94)).poly(head, "$fur").poly(muz, "$muzzle", **NONE)
    r.poly([[97, -85], [102, -84], [102, -80], [97, -79]], "$nose", **NONE)
    r.line([[88, -72.5], [94, -71], [100, -73]], "$line", 2.4)
    r.draw("front")
    fh = sym([[0, -114], [13, -114], [19, -106], [19, -92], [16, -84], [18, -75], [16, -61], [0, -58]])
    fm = sym([[0, -82], [14, -82], [16, -75], [14, -63], [0, -60.5]])
    r.poly(fh, "$fur").poly(fm, "$muzzle", **NONE)
    for m in (1, -1):
        r.poly(sh([[-2.5, -2.5], [2.5, -2.5], [2.5, 2.5], [-2.5, 2.5]], m * 7, -73), "$nose", **NONE)
    r.line([[-6, -65.5], [0, -64], [6, -65.5]], "$line", 2.4)
    r.draw()
    eyes(r, 80, -98, (-9, 9), -97, lambda r_, x, y: D._eye_plain(r_, x, y, 34),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 34))
    hn = horn_curve([[70, -108], [70, -122], [80, -134], [92, -137]], 11, 4.5, 4, smooth=False)
    ht = horn_curve([[85, -136], [92, -137]], 5.4, 4.5, 4, smooth=False)
    fhorn = horn_curve([[8, -110], [26, -116], [38, -126], [40, -142]], 11, 4.5, 4, smooth=False)
    ftip = horn_curve([[39.4, -135], [40, -142]], 5.4, 4.5, 4, smooth=False)
    ear = [[68, -101], [48, -113], [42, -107], [62, -94]]
    fear = [[14, -104], [34, -108], [38, -98], [16, -94]]
    fin = [[19, -102], [32, -104], [34, -99], [19, -97]]

    def poly(pts):
        return lambda f, k: r.poly(pts, f, **k)
    part(r, "ear_l", (66, -106))
    horn_ear(r, "$fur.shade", poly(sh(hn, -9, 1)), poly(sh(ear, -2, -6)), horn_fill="$horn.shade",
             tip=poly(sh(ht, -9, 1)), tip_fill="$tip.shade")
    r.draw("front")
    horn_ear(r, "$fur", poly(mirror(fhorn)), poly(mirror(fear)), poly(mirror(fin)), tip=poly(mirror(ftip)))
    r.draw()
    part(r, "ear_r", (68, -102))
    horn_ear(r, "$fur", poly(hn), poly(ear), poly([[60, -101], [49, -108], [46, -105], [58, -98]]), tip=poly(ht))
    r.draw("front")
    horn_ear(r, "$fur", poly(fhorn), poly(fear), poly(fin), tip=poly(ftip))
    r.draw()
    # tail: three tapered quads hanging from the rump to the hock, a dark pointed tuft
    part(r, "tail_1", (-66, -92)).poly(seg((-66, -92), (-74, -74), 9.6, 6.6, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-74, -74)).poly(seg((-74, -74), (-76, -54), 6.6, 5.2, ext=2), "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-76, -54)).poly(seg((-76, -54), (-76, -40), 5.2, 4.8, ext=2), "$fur")
    tuft = [[-78.4, -43], [-73.6, -43], [-73.4, -34], [-76, -21], [-78.6, -34]]
    r.poly(tuft, "$fur").poly(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -11, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 42 + dx, -50 + dx * 0.6
        fxf = 14 if far else -14
        part(r, f"arm_upper_{s}", (fx, -62)).poly(seg((fx, -64), (fx, -28), 19, 13, ext=8), fill)
        r.draw("front").poly(seg((fxf, -56), (fxf, -28), 14, 12.5, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -28)).poly(seg((fx, -28), (fx + 1, -8), 13, 11.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -28), (fxf, -8), 12.5, 11.5, ext=3), "$fur").draw()
        hf = [[fx - 6.5, 0], [fx - 6.5, -9], [fx + 7.5, -9], [fx + 8.5, 0]]
        part(r, f"hand_{s}", (fx + 1, -8)).poly([[fx - 6.5, 0], [fx - 4.7, -12], [fx + 6.7, -12], [fx + 8.5, 0]],
                                               fill)
        r.poly(hf, hoof, **NONE)
        fhf = [[fxf - 7.5, 0], [fxf - 7, -9], [fxf + 7, -9], [fxf + 7.5, 0]]
        r.draw("front").poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 30 if far else -30
        thigh = [[hx + 18, -94], [hx + 12, -58], [hx + 6, -30], [hx - 6, -30], [hx - 16, -60], [hx - 20, -88]]
        part(r, f"leg_upper_{s}", (hx, -76)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -54), (hfx, -28), 12, 11, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -30)).poly(seg((hx, -32), (hx + 1, -8), 13, 11.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -28), (hfx, -8), 11, 10.5, ext=3), "$fur.shade").draw()
        hh = [[hx - 5.5, 0], [hx - 5.5, -9], [hx + 8.5, -9], [hx + 9.5, 0]]
        part(r, f"foot_{s}", (hx + 1, -8)).poly([[hx - 5.5, 0], [hx - 4.7, -12], [hx + 6.7, -12], [hx + 9.5, 0]],
                                               fill)
        r.poly(hh, hoof, **NONE)
        fhh = [[hfx - 6.5, 0], [hfx - 6, -9], [hfx + 6, -9], [hfx + 6.5, 0]]
        r.draw("front").poly(fhh, "$fur.shade")
        r.poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real draught-ox contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[10, -122], [-12, -120], [-30, -119], [-56, -119], [-78, -118], [-91, -113], [-98, -104],
            [-100, -93], [-94, -78], [-80, -64], [-56, -58], [-30, -56], [12, -56], [18, -80], [18, -108]]
    chest = [[-12, -108], [0, -122], [14, -128], [30, -133], [44, -131], [58, -120], [70, -102], [74, -84],
             [70, -68], [58, -60], [30, -56], [-12, -56], [-16, -80]]
    part(r, "hips", (-40, -88)).poly(hips, "$fur", smooth=True)
    r.poly([[-80, -64], [-56, -58], [-30, -56], [12, -56], [12, -65], [-30, -66], [-56, -68], [-76, -73]],
           "$fur.shade", smooth=True, **NONE)
    r.draw("front")
    barrel = [[-32, -120], [32, -120], [43, -104], [47, -86], [42, -68], [30, -60], [-30, -60], [-42, -68],
              [-47, -86], [-43, -104]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[47, -86], [42, -68], [30, -60], [16, -61], [36, -70], [44, -86]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    part(r, "chest", (24, -92)).poly(chest, "$fur", smooth=True)
    r.poly([[-24, -56], [30, -56], [58, -60], [70, -68], [62, -68], [30, -65], [-24, -65]], "$fur.shade",
           smooth=True, **NONE)
    r.ellipse(26, -124, 12, 3, "$fur.light", rotate=-14, **NONE)
    r.draw("front")
    brisket = [[-24, -110], [24, -110], [29, -90], [26, -72], [17, -62], [-17, -62], [-26, -72], [-29, -90]]
    r.poly(brisket, "$fur", smooth=True)
    r.poly(sym([[0, -84], [12, -84], [13, -72], [7, -65], [0, -64]]), "$belly", smooth=True)
    r.poly([[-23, -96], [23, -96], [26, -84], [12, -80], [-12, -80], [-26, -84]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    # neck: from the hump down to the low head; the dewlap hangs in a deep fold under it
    neck = [[34, -133], [52, -128], [70, -120], [88, -114], [100, -98], [96, -84], [86, -74], [80, -60],
            [72, -50], [64, -52], [58, -76], [44, -108]]
    part(r, "neck", (66, -104)).poly(neck, "$fur", smooth=True)
    r.poly([[83, -76], [78, -63], [72, -54], [69, -58], [75, -68]], "$fur.shade", smooth=True, **NONE)
    r.draw("front").draw()
    head = [[88, -118], [100, -118], [112, -110], [124, -96], [134, -86], [138, -76], [136, -68], [128, -64],
            [116, -68], [104, -76], [94, -84], [86, -98]]
    muz = [[122, -94], [132, -88], [138, -78], [136, -68], [128, -64], [118, -68], [116, -80]]
    part(r, "head", (94, -102)).poly(head, "$fur", smooth=True).poly(muz, "$muzzle", smooth=True)
    r.poly([[106, -76], [116, -70], [128, -65], [116, -66], [104, -73]], "$fur.shade", smooth=True, **NONE)
    r.ellipse(104, -112, 7, 2.2, "$fur.light", rotate=20, **NONE)
    r.ellipse(132, -80, 2.6, 1.8, "$nose", rotate=-30, **NONE)
    r.line([[134, -70], [128, -68.4], [121, -69.6]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -120], [12, -120], [17, -112], [17, -98], [13, -84], [12, -72], [0, -70]])
    fm = sym([[0, -82], [12, -82], [15, -74], [14, -66], [9, -60], [0, -59]])
    r.poly(fh, "$fur", smooth=True).poly(fm, "$muzzle", smooth=True)
    r.ellipse(-6, -112, 5, 1.8, "$fur.light", rotate=-10, **NONE)
    for m in (1, -1):
        r.ellipse(m * 6, -70, 2.6, 2, "$nose", rotate=m * 20, **NONE)
    r.line([[-6, -62.5], [0, -61.5], [6, -62.5]], "$line", 1.6)
    r.draw()
    eyes(r, 106, -102, (-9, 9), -100, lambda r_, x, y: D._eye_oval(r_, x, y, 44),
         lambda r_, x, y: D._blink(2)(r_, x, y, 40))
    horn = horn_curve([[94, -114], [93, -126], [99, -138], [110, -146], [121, -147]], 9, 3.4, 3)
    tip = horn_curve([[113, -147], [121, -147]], 4.2, 3.4, 3, smooth=False)
    fhorn = horn_curve([[10, -116], [24, -122], [38, -128], [47, -140], [46, -154]], 9, 3.4, 3)
    ftip = horn_curve([[46.8, -146], [46, -154]], 4.2, 3.4, 3, smooth=False)
    ear = [[90, -112], [74, -125], [61, -125], [66, -117], [86, -106]]
    fear = [[15, -109], [31, -114], [41, -108], [31, -100], [15, -100]]
    fin = [[19, -107], [31, -110], [36, -107], [30, -103], [19, -103]]

    def poly(pts):
        return lambda f, k: r.poly(pts, f, smooth=True, **k)
    part(r, "ear_l", (90, -110))
    horn_ear(r, "$fur.shade", poly(sh(horn, -8, 1)), poly(sh(ear, -4, -4)), horn_fill="$horn.shade",
             tip=poly(sh(tip, -8, 1)), tip_fill="$tip.shade")
    r.draw("front")
    horn_ear(r, "$fur", poly(mirror(fhorn)), poly(mirror(fear)), poly(mirror(fin)), tip=poly(mirror(ftip)))
    r.draw()
    part(r, "ear_r", (92, -106))
    horn_ear(r, "$fur", poly(horn), poly(ear), poly([[82, -113], [73, -121], [66, -121], [69, -117], [80, -110]]),
             tip=poly(tip))
    r.ellipse(96, -128, 2, 4.6, "$horn.light", rotate=-10, **NONE)
    r.draw("front")
    horn_ear(r, "$fur", poly(fhorn), poly(fear), poly(fin), tip=poly(ftip))
    r.ellipse(26, -122, 4.6, 2, "$horn.light", rotate=20, **NONE)
    r.draw()
    # tail: hangs close down the rump to the hock, three tapering pieces, a dark tuft
    part(r, "tail_1", (-95, -106)).poly(seg((-95, -106), (-101, -84), 6, 3.8, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-101, -84)).poly(seg((-101, -84), (-102, -58), 3.8, 3.0, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_3", (-102, -58)).poly(seg((-102, -58), (-102, -40), 3.0, 2.6, ext=2), "$fur", smooth=True)
    tuft = [[-103.3, -45], [-100.7, -45], [-100, -34], [-102, -21], [-104, -34]]
    r.poly(tuft, "$fur", smooth=True).poly(tuft, "$tuft", smooth=True, **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 50 + dx, -66 + dx * 0.8
        fxf = 17 if far else -17
        part(r, f"arm_upper_{s}", (fx, -92))
        r.poly([[fx - 13, -98], [fx + 13, -100], [fx + 9, -60], [fx + 6, -34], [fx - 6, -34], [fx - 10, -60]], fill,
               smooth=True)
        r.draw("front").poly(seg((fxf, -68), (fxf, -32), 15.5, 12, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -34)).poly(seg((fx, -36), (fx + 1, -10), 11, 9.5, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -34), (fxf, -10), 12, 10, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -10)).poly(seg((fx + 1, -12), (fx + 2, -7), 9.5, 10, ext=2), fill, smooth=True)
        hf = [[fx - 4.5, 0], [fx - 4.5, -8], [fx + 6.5, -8], [fx + 9.5, 0]]
        r.poly(hf, fill).poly(hf, hoof, **NONE)
        fhf = [[fxf - 6.5, 0], [fxf - 5.5, -8], [fxf + 5.5, -8], [fxf + 6.5, 0]]
        r.draw("front").poly(seg((fxf, -12), (fxf, -7), 10, 10.5, ext=2), "$fur", smooth=True).poly(fhf, "$fur")
        r.poly(fhf, "$hoof", **NONE).draw()
        hfx = 34 if far else -34
        bk = 7 if far else 0
        thigh = [[hx + 22, -110], [hx + 14, -70], [hx + 6, -50], [hx + 4, -34], [hx - 8, -34], [hx - 12, -50],
                 [hx - 26 + bk * 0.6, -80], [hx - 30 + bk, -100]]
        part(r, f"leg_upper_{s}", (hx, -94)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -62), (hfx, -32), 12, 10, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 2, -36)).poly(seg((hx - 2, -38), (hx + 1, -10), 11, 9.5, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -32), (hfx, -10), 10, 9, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -10)).poly(seg((hx + 1, -12), (hx + 2, -7), 9.5, 10, ext=2), fill, smooth=True)
        hh = [[hx - 3.5, 0], [hx - 3.5, -8], [hx + 7.5, -8], [hx + 10.5, 0]]
        r.poly(hh, fill).poly(hh, hoof, **NONE)
        fhh = [[hfx - 5.5, 0], [hfx - 4.5, -8], [hfx + 4.5, -8], [hfx + 5.5, 0]]
        r.draw("front").poly(seg((hfx, -12), (hfx, -7), 9, 9, ext=2), "$fur.shade", smooth=True)
        r.poly(fhh, "$fur.shade").poly(fhh, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#c8703a", "belly": "#fff3dc", "muzzle": "#fff3dc", "inner": "#ff8fa3", "horn": "#fff3dc",
                "tip": "#6b4a32", "hoof": "#5d4037", "tuft": "#5d4037", "nose": "#5d4037", "eye": "#2b2118",
                "line": "#5a2a10"},
    "simple": {"fur": "#c0723f", "belly": "#fff3dc", "muzzle": "#fff3dc", "inner": "#ff8fa3", "horn": "#fff3dc",
               "tip": "#6b4a32", "hoof": "#5d4037", "tuft": "#5d4037", "nose": "#5d4037", "eye": "#2b2118",
               "line": "#74401f"},
    "professional": {"fur": "#975f3c", "belly": "#e8d6b8", "muzzle": "#e8d6b8", "inner": "#c98a7a",
                     "horn": "#ece2c8", "tip": "#5a4636", "hoof": "#4a4f5a", "tuft": "#3e2a1e", "nose": "#4a3024",
                     "eye": "#262b33", "line": "#3c2618"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
H_CM = 185
D_CM = {"rounded": 118, "simple": 110, "professional": 117}


def _build_body(style: str) -> Rig:
    """One style of the ox: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Ox", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm={"h": H_CM, "w": 250, "d": 90}, **META)
    r = DRAW[style](r)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.data["asset"]["size_cm"] = {"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0)),
                                     "d": D_CM[style]}
    r.data["description"] = (f"{style.capitalize()} reddish-brown draught ox with long upswept horns, a hump and a "
                             "dewlap, side view facing right; front view; walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1", "ox"),
                    help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"ox-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
