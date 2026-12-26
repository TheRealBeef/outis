#!/usr/bin/env python3
"""The giraffe in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/giraffe.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/giraffe.py --style simple --save  # check, and save when the self-check is clear

Giraffe: quadruped template, long_neck plan (paces). Golden coat with chestnut patches, withers high and the back
sloping down to the rump, long slim legs with dark hooves, a long neck rising forward with a short brown mane, a
small head with a cream muzzle, two ossicones (fur-covered, dark knobbed tips: slot horn / horn_tip, so the head
share leaves them out) carried on the ear parts, ears out to the side, a thin tail to the hock with a dark tuft.
Front view: the head on top of the neck column, the neck over a short chest barrel, forelegs apart, hind legs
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

from outis_anim import Rig, chord_split, even, fillet  # noqa: E402

META = dict(id="giraffe", name="giraffe", emoji="1F992", group="animals_nature", subgroup="animal-mammal",
            tags=["giraffe", "animal", "mammal", "savanna", "africa", "wildlife", "zoo"], kind="creature",
            template="quadruped", plan="long_neck", drawn="side", main="fur", tier=1)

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
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "tail_3": -14, "ear_l": 5, "ear_r": 5, "neck": 4}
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


def hexa(cx, cy, rx, ry, rot=0.0, n=6):
    """A patch: an n-cornered blob (giraffe coat patch) round cx, cy."""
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


def oss_ear(base, ear, oss, knob, inner=None, horn="$horn", tip="$horn_tip"):
    """One ear + ossicone drawing: the ear in the part's base fill (its first shape), the ossicone and its knob as
    stroked base-fill copies (they join the silhouette and stay body, not markings), then the horn / knob colours
    laid on unstroked (slot horn: the head share leaves the ossicones out). ear / oss / knob / inner: callables
    (fill, kw) drawing one shape."""
    ear(base, {})
    if inner:
        inner("$belly", NONE)
    oss(base, {})
    oss(horn, NONE)
    knob(base, {})
    knob(tip, NONE)


def ear_part(r, pid, joint, side, front):
    """An ear part carrying its side's ossicone: ossicone (stroked, slot horn = the coat colour, so it joins the
    silhouette with no colour edge), its dark knob, the ear, the ear's cream inside. side / front: callables drawing
    the side-view and front-view shapes."""
    part(r, pid, joint)
    side()
    r.draw("front")
    front()
    r.draw()


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-26, -86)).ellipse(-26, -86, 30, 20, "$fur")
    r.ellipse(-36, -90, 8, 6, "$spot", rotate=-15, **NONE).ellipse(-16, -77, 7, 5, "$spot", rotate=10, **NONE)
    r.draw("front").ellipse(0, -88, 25, 20, "$fur").draw()
    part(r, "chest", (12, -92)).ellipse(12, -93, 32, 24, "$fur")
    r.ellipse(4, -102, 8, 6, "$spot", rotate=8, **NONE).ellipse(22, -84, 7.5, 5.5, "$spot", rotate=-10, **NONE)
    r.draw("front").ellipse(0, -92, 26, 24, "$fur").draw()
    part(r, "neck", (30, -104)).capsule([30, -100], [52, -146], 13, 11, "$fur")
    r.capsule([24.5, -104], [46.5, -147], 4, 3.5, "$mane", **NONE)
    r.ellipse(37, -112, 6, 5, "$spot", rotate=-25, **NONE).ellipse(46, -130, 5.5, 4.5, "$spot", rotate=-25, **NONE)
    r.draw("front").capsule([0, -100], [0, -146], 11, 10, "$fur")
    r.ellipse(0, -118, 6, 5, "$spot", **NONE).draw()
    part(r, "head", (52, -146))
    r.circle(60, -156, 21, "$fur")
    r.ellipse(80, -140, 15, 12, "$fur").ellipse(80, -140, 15, 12, "$muzzle", **NONE)
    r.ellipse(90, -145, 3.2, 2.6, "$nose", **NONE)
    r.line([[73, -133], [80, -131.5], [87, -134]], "$line", 2.6)
    r.draw("front")
    r.circle(0, -158, 20, "$fur")
    r.ellipse(0, -138, 13, 11, "$fur").ellipse(0, -138, 13, 11, "$muzzle", **NONE)
    for m in (1, -1):
        r.ellipse(m * 5, -141, 2.8, 2.5, "$nose", **NONE)
    r.line([[-5, -132], [0, -130.5], [5, -132]], "$line", 2.6)
    r.draw()
    eyes(r, 66, -160, (-8, 8), -160, lambda r_, x, y: RD.eye(r_, x, y, 3.8, 4.8),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))

    def cap(x0, y0, x1, y1):
        return lambda f, k: r.capsule([x0, y0], [x1, y1], 4, 3.6, f, **k)

    def knob(x, y):
        return lambda f, k: r.circle(x, y, 5.5, f, **k)

    def leaf(pts):
        return lambda f, k: r.poly(even(pts, 3), f, smooth=True, **k)

    def ell(*a, **kw):
        return lambda f, k: r.ellipse(*a, f, **{**kw, **k})
    EAR = [[54, -164], [40, -170], [30, -170], [37, -161], [52, -157]]
    FEAR = [[16, -166], [28, -172], [36, -170], [30, -161], [16, -160]]

    def side_l():
        oss_ear("$fur.shade", leaf(sh(EAR, -6, -2)), cap(48, -168, 45, -185), knob(45, -187), horn="$horn.shade")

    def front_l():
        oss_ear("$fur", leaf(mirror(FEAR)), cap(-8, -172, -11, -189), knob(-11, -191),
                ell(-27, -167, 5, 2.8, rotate=-12))

    def side_r():
        oss_ear("$fur", leaf(EAR), cap(57, -172, 55, -189), knob(55, -191), ell(41, -165, 5.5, 2.8, rotate=-14))

    def front_r():
        oss_ear("$fur", leaf(FEAR), cap(8, -172, 11, -189), knob(11, -191), ell(27, -167, 5, 2.8, rotate=12))
    ear_part(r, "ear_l", (50, -166), side_l, front_l)
    ear_part(r, "ear_r", (54, -164), side_r, front_r)
    # tail: thin, hanging from the top of the rump to the hock, three tapering pills and a dark tuft
    part(r, "tail_1", (-54, -94)).capsule([-54, -94], [-60, -78], 4.4, 3.6, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-60, -78)).capsule([-60, -78], [-63, -62], 3.6, 3, "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-63, -62)).capsule([-63, -62], [-63, -50], 3, 2.6, "$fur")
    tuft = even([[-63, -54], [-60.4, -46], [-61, -39], [-63, -33], [-65, -39], [-65.6, -46]], 2.5)
    r.poly(tuft, "$fur", smooth=True).poly(tuft, "$tuft", smooth=True, **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 24 + dx, -34 + dx
        ffx = 19 if far else -19
        part(r, f"arm_upper_{s}", (fx, -76)).capsule([fx, -76], [fx, -46], 8, 7, fill)
        r.draw("front").capsule([ffx, -74], [ffx, -46], 7.5, 7, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -46)).capsule([fx, -46], [fx, -9], 7, 6.5, fill)
        r.draw("front").capsule([ffx, -46], [ffx, -9], 7, 6.5, "$fur").draw()
        part(r, f"hand_{s}", (fx, -7)).ellipse(fx + 1.5, -5, 8.5, 5, hoof)
        r.draw("front").ellipse(ffx, -5, 8, 5, "$hoof").draw()
        hfx = 27 if far else -27
        part(r, f"leg_upper_{s}", (hx, -78)).capsule([hx + 1, -80], [hx - 1, -46], 9, 7, fill)
        r.draw("front").capsule([hfx, -66], [hfx, -46], 6.5, 6, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 1, -46)).capsule([hx - 1, -46], [hx, -9], 7, 6.5, fill)
        r.draw("front").capsule([hfx, -46], [hfx, -9], 6, 5.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -7)).ellipse(hx + 1.5, -5, 8.5, 5, hoof)
        r.draw("front").ellipse(hfx, -5, 7, 4.5, "$hoof.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block hooves, one chord shade ───

def _chord(r, pts, a, b, fill):
    """simple's shade: the shape, then its lower-right piece cut by the straight line a -> b."""
    r.poly(pts, fill)
    _lit, dark = chord_split(pts, a, b, least=6)
    if dark:
        r.poly(dark, f"{fill}.shade", **NONE)


def draw_simple(r):
    import dog as D
    chest = [[-12, -114], [10, -121], [30, -125], [42, -119], [49, -104], [49, -86], [41, -72], [22, -67],
             [-12, -67]]
    hips = [[2, -117], [-22, -113], [-42, -109], [-56, -103], [-63, -92], [-63, -80], [-55, -70], [-30, -66],
            [2, -67]]
    part(r, "hips", (-26, -90))
    _chord(r, hips, (-66, -72), (2, -76), "$fur")
    for p in (hexa(-40, -94, 8, 6.5, 10), hexa(-20, -98, 7, 5.5, 30)):
        r.poly(p, "$spot", **NONE)
    r.draw("front")
    rump = sym([[0, -112], [16, -112], [23, -102], [25, -88], [22, -74], [14, -70], [0, -70]])
    r.poly(rump, "$fur")
    r.draw()
    part(r, "chest", (16, -96))
    _chord(r, chest, (-12, -74), (52, -82), "$fur")
    for p in (hexa(6, -108, 8, 6.5, 20), hexa(30, -100, 7.5, 6, 0),
              ):
        r.poly(p, "$spot", **NONE)
    r.draw("front")
    barrel = sym([[0, -122], [16, -121], [24, -110], [26, -94], [23, -78], [14, -69], [0, -68]])
    _chord(r, barrel, (-26, -74), (26, -86), "$fur")
    r.draw()
    part(r, "neck", (32, -112))
    neck = [[14, -118], [42, -110], [68, -160], [52, -168]]
    r.poly(neck, "$fur")
    r.poly([[16, -121], [21, -122.5], [56, -169], [52, -168]], "$mane", **NONE)
    r.poly(hexa(40, -132, 7, 6, 25), "$spot", **NONE)
    r.draw("front")
    fneck = sym([[0, -170], [10, -170], [12, -132], [14, -108], [0, -108]])
    r.poly(fneck, "$fur").poly(hexa(0, -130, 6.5, 6, 0), "$spot", **NONE)
    r.poly(hexa(0, -152, 5.5, 5, 30), "$spot", **NONE)
    r.draw()
    head = [[48, -176], [54, -186], [66, -190], [78, -185], [90, -173], [100, -163], [101, -152], [93, -144],
            [76, -146], [60, -151], [50, -160]]
    muz = [[86, -170], [96, -166], [100, -160], [100, -152], [93, -145.5], [84, -148], [82, -160]]
    part(r, "head", (58, -162))
    _chord(r, head, (56, -148), (102, -166), "$fur")
    r.poly(muz, "$muzzle", **NONE)
    r.poly([[93, -163.5], [98.8, -163.5], [98.8, -157.7], [93, -157.7]], "$nose", **NONE)
    r.line([[86, -150], [92, -148.5], [98, -150.5]], "$line", 2.7)
    r.draw("front")
    fh = sym([[0, -190], [9, -190], [16, -182], [17, -166], [14, -156], [12, -146], [0, -143]])
    fm = sym([[0, -160], [11, -160], [12, -150], [9, -145], [0, -144]])
    _chord(r, fh, (-18, -150), (18, -170), "$fur")
    r.poly(fm, "$muzzle", **NONE)
    for m in (1, -1):
        r.poly(sh([[-3, -1.6], [3, -2.6], [3, 1.6], [-3, 1.6]], m * 5, -157), "$nose", **NONE)
    r.line([[-5, -148.5], [0, -147], [5, -148.5]], "$line", 2.7)
    r.draw()
    eyes(r, 70, -174, (-8, 8), -172, lambda r_, x, y: D._eye_plain(r_, x, y, 40),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 40))

    def pg(pts):
        return lambda f, k: r.poly(pts, f, **k)
    o_near = [[55, -184], [54, -200], [60, -201], [61, -186]]
    k_near = [[52, -199], [54, -206], [61, -207], [63, -200], [60, -197], [55, -197]]
    o_frt = [[5, -186], [7, -202], [12, -202], [11, -186]]
    k_frt = [[4, -201], [6, -208], [13, -208], [15, -202], [12, -199], [7, -199]]
    ear = [[56, -182], [38, -188], [32, -184], [52, -174]]
    fear = [[15, -180], [32, -186], [37, -180], [16, -173]]
    fin = [[19, -179], [30, -183], [33, -180], [19, -176]]

    def side_l():
        oss_ear("$fur.shade", pg(sh(ear, -4, -6)), pg(sh(o_near, -9, 3)), pg(sh(k_near, -9, 3)), horn="$horn.shade")

    def side_r():
        oss_ear("$fur", pg(ear), pg(o_near), pg(k_near), pg([[50, -180], [40, -184], [38, -182], [48, -177]]))

    def front_l():
        oss_ear("$fur", pg(mirror(fear)), pg(mirror(o_frt)), pg(mirror(k_frt)), pg(mirror(fin)))

    def front_r():
        oss_ear("$fur", pg(fear), pg(o_frt), pg(k_frt), pg(fin))
    ear_part(r, "ear_l", (54, -180), side_l, front_l)
    ear_part(r, "ear_r", (56, -178), side_r, front_r)
    # tail: three tapered quads hanging from the rump to the hock, a dark pointed tuft
    part(r, "tail_1", (-60, -100)).poly(seg((-60, -100), (-66, -82), 10, 7.6, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-66, -82)).poly(seg((-66, -82), (-68, -62), 7.6, 6.2, ext=2), "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-68, -62)).poly(seg((-68, -62), (-68, -50), 6.2, 5.6, ext=2), "$fur")
    tuft = [[-70.8, -53], [-65.2, -53], [-64.8, -44], [-68, -32], [-71.2, -44]]
    r.poly(tuft, "$fur").poly(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 32 + dx, -40 + dx
        fxf = 13 if far else -13
        part(r, f"arm_upper_{s}", (fx, -82)).poly(seg((fx, -84), (fx, -50), 16, 11, ext=6), fill)
        r.draw("front").poly(seg((fxf, -80), (fxf, -50), 12, 10.5, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -50)).poly(seg((fx, -50), (fx + 1, -9), 11, 9.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -50), (fxf, -9), 10.5, 9.5, ext=3), "$fur").draw()
        part(r, f"hand_{s}", (fx + 1, -9)).poly([[fx - 5, 0], [fx - 4.2, -11], [fx + 6.2, -11], [fx + 7, 0]], hoof)
        r.draw("front").poly([[fxf - 6, 0], [fxf - 5.5, -9], [fxf + 5.5, -9], [fxf + 6, 0]], "$hoof").draw()
        hfx = 23 if far else -23
        thigh = [[hx + 14, -98], [hx + 10, -72], [hx + 6, -50], [hx - 6, -50], [hx - 14, -74], [hx - 17, -94]]
        part(r, f"leg_upper_{s}", (hx, -82)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -70), (hfx, -48), 10, 9.5, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -50)).poly(seg((hx, -52), (hx + 1, -9), 11, 9.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -48), (hfx, -9), 9.5, 9, ext=3), "$fur.shade").draw()
        part(r, f"foot_{s}", (hx + 1, -9)).poly([[hx - 4, 0], [hx - 3.2, -11], [hx + 6.2, -11], [hx + 7, 0]], hoof)
        r.draw("front").poly([[hfx - 5.5, 0], [hfx - 5, -9], [hfx + 5, -9], [hfx + 5.5, 0]], "$hoof.shade")
        r.draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real giraffe contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    chest = [[-14, -117], [4, -122], [20, -127], [34, -128], [46, -121], [53, -106], [53, -88], [46, -74],
             [30, -67], [10, -66], [-14, -66]]
    hips = [[-2, -119], [-18, -115], [-36, -110], [-52, -106], [-63, -99], [-68, -88], [-66, -76], [-56, -68],
            [-36, -65], [-2, -66]]
    part(r, "hips", (-34, -88)).poly(hips, "$fur", smooth=True)
    for p in (hexa(-50, -94, 8, 6.5, 15), hexa(-30, -102, 8, 6, 35), hexa(-34, -82, 7, 6, 5),
              hexa(-14, -94, 7, 6.5, 25)):
        r.poly(p, "$spot", smooth=True, **NONE)
    r.poly([[-62, -76], [-56, -68], [-36, -65], [-2, -66], [-2, -72], [-36, -71], [-54, -74]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    r.poly(sym([[0, -116], [17, -115], [23, -102], [24, -86], [20, -72], [0, -70]]), "$fur", smooth=True)
    r.draw()
    part(r, "chest", (20, -96)).poly(chest, "$fur", smooth=True)
    for p in (hexa(4, -108, 8, 6.5, 20), hexa(24, -112, 7.5, 6.5, 0), hexa(42, -104, 6.5, 6, 30),
              hexa(16, -90, 8, 6.5, 10), hexa(38, -86, 6.5, 6, 20), hexa(0, -80, 6.5, 5, 0)):
        r.poly(p, "$spot", smooth=True, **NONE)
    r.poly([[-14, -66], [10, -66], [30, -67], [46, -74], [50, -80], [30, -73], [-14, -72]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    barrel = sym([[0, -126], [15, -124], [22, -112], [24, -94], [21, -78], [13, -69], [0, -68]])
    r.poly(barrel, "$fur", smooth=True)
    for p in (hexa(-11, -104, 6, 5.5, 0), hexa(11, -104, 6, 5.5, 0), hexa(0, -90, 5.5, 5, 30)):
        r.poly(p, "$spot", smooth=True, **NONE)
    r.poly([[24, -94], [21, -78], [13, -69], [4, -68], [16, -80], [21, -96]], "$fur.shade", smooth=True, **NONE)
    r.draw()
    neck = [[12, -122], [26, -136], [40, -154], [52, -172], [60, -186], [70, -190], [78, -180], [72, -164],
            [64, -144], [57, -124], [53, -106], [36, -112]]
    part(r, "neck", (36, -116)).poly(neck, "$fur", smooth=True)
    r.poly([[12, -122], [26, -136], [40, -154], [52, -172], [60, -186], [64, -183], [56, -170], [44, -152],
            [30, -134], [16, -120]], "$mane", smooth=True, **NONE)
    for p in (hexa(40, -128, 7, 6, 30), hexa(54, -146, 6.5, 5.5, 20), hexa(63, -166, 5, 4.5, 30)):
        r.poly(p, "$spot", smooth=True, **NONE)
    r.draw("front")
    r.poly(sym([[0, -178], [8, -178], [10, -150], [12, -126], [14, -112], [0, -110]]), "$fur", smooth=True)
    for p in (hexa(0, -126, 5.5, 5, 0), hexa(0, -146, 5, 4.5, 30), hexa(0, -164, 4.5, 4, 0)):
        r.poly(p, "$spot", smooth=True, **NONE)
    r.draw()
    head = [[60, -188], [64, -197], [74, -202], [84, -199], [94, -191], [104, -183], [109, -175], [106, -168],
            [96, -166], [84, -166], [72, -165], [63, -172]]
    muz = [[96, -184], [104, -182], [109, -175], [106, -168], [97, -166], [92, -172]]
    part(r, "head", (68, -180)).poly(head, "$fur", smooth=True).poly(muz, "$muzzle", smooth=True)
    r.poly([[66, -172], [72, -165], [84, -166], [96, -166], [92, -170], [80, -170], [70, -174]], "$fur.shade",
           smooth=True, **NONE)
    r.ellipse(104.5, -178, 2.2, 1.5, "$nose", rotate=-30, **NONE)
    r.ellipse(74, -197, 4.5, 1.6, "$fur.light", rotate=-12, **NONE)
    r.line([[107, -169.5], [101, -168.5], [95, -169.5]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -204], [10, -202], [14, -194], [13, -184], [10, -174], [8, -166], [0, -164]])
    fm = sym([[0, -176], [9.5, -175], [8, -166], [0, -164]])
    r.poly(fh, "$fur", smooth=True).poly(fm, "$muzzle", smooth=True)
    for m in (1, -1):
        r.ellipse(m * 4, -170, 1.8, 1.4, "$nose", **NONE)
    r.ellipse(-5, -197, 3.6, 1.5, "$fur.light", rotate=-20, **NONE)
    r.line([[-4, -166.5], [0, -165.7], [4, -166.5]], "$line", 1.6)
    r.draw()
    eyes(r, 80, -190, (-8, 8), -188, lambda r_, x, y: D._eye_oval(r_, x, y, 44),
         lambda r_, x, y: D._blink(1.8)(r_, x, y, 34))

    def pg(pts):
        return lambda f, k: r.poly(pts, f, smooth=True, **k)
    o_near = [[67, -197], [66, -208], [65.5, -213], [71, -213], [71.5, -208], [72, -198]]
    k_near = hexa(68.3, -214, 4.2, 3.2, 0, 8)
    o_frt = [[4, -201], [5, -212], [5.5, -216], [10.5, -216], [10, -212], [9.5, -201]]
    k_frt = hexa(8, -217, 4, 3, 0, 8)
    ear = [[66, -194], [56, -200], [46, -200], [52, -194], [64, -189]]
    fear = [[12, -194], [24, -200], [30, -197], [24, -191], [12, -190]]
    fin = [[15, -194], [24, -198], [27, -196], [23, -193], [15, -192]]

    def side_l():
        oss_ear("$fur.shade", pg(sh(ear, -3, -4)), pg(sh(o_near, -7, 2)), pg(sh(k_near, -7, 2)), horn="$horn.shade")

    def side_r():
        oss_ear("$fur", pg(ear), pg(o_near), pg(k_near), pg([[62, -194], [56, -197], [50, -197], [54, -194], [61, -192]]))

    def front_l():
        oss_ear("$fur", pg(mirror(fear)), pg(mirror(o_frt)), pg(mirror(k_frt)), pg(mirror(fin)))

    def front_r():
        oss_ear("$fur", pg(fear), pg(o_frt), pg(k_frt), pg(fin))
    ear_part(r, "ear_l", (64, -194), side_l, front_l)
    ear_part(r, "ear_r", (66, -192), side_r, front_r)
    # tail: thin, hanging close down the rump to the hock, three tapering pieces, a dark tuft
    part(r, "tail_1", (-64, -96)).poly(seg((-64, -96), (-70, -78), 6.4, 4.8, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-70, -78)).poly(seg((-70, -78), (-72, -60), 4.8, 3.8, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_3", (-72, -60)).poly(seg((-72, -60), (-72, -48), 3.8, 3.2, ext=2), "$fur", smooth=True)
    tuft = [[-73.6, -51], [-70.4, -51], [-70, -42], [-72, -30], [-74, -42]]
    r.poly(tuft, "$fur", smooth=True).poly(tuft, "$tuft", smooth=True, **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        hoof = "$hoof.shade" if far else "$hoof"
        fx, hx = 40 + dx, -46 + dx
        fxf = 12 if far else -12
        part(r, f"arm_upper_{s}", (fx, -92))
        r.poly([[fx - 11, -100], [fx + 10, -102], [fx + 7, -76], [fx + 5, -54], [fx - 5, -54], [fx - 8, -76]], fill,
               smooth=True)
        if not far:
            r.poly(hexa(fx, -78, 4.5, 5.5, 0), "$spot", smooth=True, **NONE)
        r.draw("front").poly(seg((fxf, -80), (fxf, -52), 11, 9, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -54)).poly(seg((fx, -56), (fx + 1, -9), 8.5, 7, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -52), (fxf, -9), 9, 7.5, ext=3), "$fur", smooth=True).draw()
        hf = [[fx - 4, 0], [fx - 3.5, -8], [fx + 5, -8], [fx + 7, 0]]
        part(r, f"hand_{s}", (fx + 1, -9)).poly(hf, hoof)
        r.draw("front").poly([[fxf - 5, 0], [fxf - 4.5, -8], [fxf + 4.5, -8], [fxf + 5, 0]], "$hoof").draw()
        hfx = 20 if far else -20
        thigh = [[hx + 16, -104], [hx + 12, -78], [hx + 5, -54], [hx - 5, -54], [hx - 13, -74], [hx - 18, -96]]
        part(r, f"leg_upper_{s}", (hx, -90)).poly(thigh, fill, smooth=True)
        if not far:
            r.poly(hexa(hx - 1, -80, 6, 6.5, 0), "$spot", smooth=True, **NONE)
        r.draw("front").poly(seg((hfx, -70), (hfx, -50), 9, 8, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx, -54)).poly(seg((hx, -56), (hx + 1, -9), 8.5, 7, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((hfx, -50), (hfx, -9), 8, 7, ext=3), "$fur.shade", smooth=True).draw()
        hh = [[hx - 3, 0], [hx - 2.5, -8], [hx + 5, -8], [hx + 7, 0]]
        part(r, f"foot_{s}", (hx + 1, -9)).poly(hh, hoof)
        r.draw("front").poly([[hfx - 4.5, 0], [hfx - 4, -8], [hfx + 4, -8], [hfx + 4.5, 0]], "$hoof.shade")
        r.draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#f0b040", "spot": "#b0581e", "mane": "#b0581e", "belly": "#fff3dc", "muzzle": "#fff3dc",
                "horn": "#f0b040", "horn_tip": "#6e4424", "hoof": "#6e4424", "tuft": "#6e4424", "nose": "#7a4020",
                "eye": "#2b2118", "line": "#5a3a10"},
    "simple": {"fur": "#f2b33d", "spot": "#b8642a", "mane": "#b8642a", "belly": "#fff3dc", "muzzle": "#fff3dc",
               "horn": "#f2b33d", "horn_tip": "#6b4a30", "hoof": "#6b4a30", "tuft": "#6b4a30", "nose": "#7a4a22",
               "eye": "#2b2118", "line": "#7a561c"},
    "professional": {"fur": "#dca54c", "spot": "#9a5530", "mane": "#9a5530", "belly": "#f8efdc",
                     "muzzle": "#f8efdc", "horn": "#dca54c", "horn_tip": "#5d4037", "hoof": "#7a5440",
                     "tuft": "#5d4037", "nose": "#5d4037", "eye": "#262b33", "line": "#58421e"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 550, "w": 470, "d": 180}, "simple": {"h": 550, "w": 480, "d": 160},
        "professional": {"h": 550, "w": 480, "d": 130}}


def _build_body(style: str) -> Rig:
    """One style of the giraffe: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Giraffe", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} giraffe with chestnut patches, a long neck and ossicones, "
                             "side view facing right; front view; paces, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "giraffe"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"giraffe-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
