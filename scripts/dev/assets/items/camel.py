#!/usr/bin/env python3
"""The camel in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded blobs and pills, simple faceted blocks, professional real-ratio contours). Same bone structure as
the cow (hoofed plan): hips -> chest -> neck -> head, forelegs on the chest, hind legs on the hips,
tail_1..3.

    python scripts/dev/assets/items/camel.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/camel.py --style simple --save  # check, and save when the self-check is clear

Dromedary: sandy tan coat, one big hump over the middle of the back (drawn on the hips), a long neck dipping
forward from the withers and rising to a small head held above the hump, drooping split lip with a cream muzzle,
small round ears, long slim legs with knee pads and wide flat padded feet, a thin tail with a dark tuft. Front
view: the head on top of the neck column, the hump peeking either side, forelegs apart, hind legs wider behind.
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

META = dict(id="camel", name="camel", emoji="1F42A", group="animals_nature", subgroup="animal-mammal",
            tags=["camel", "dromedary", "animal", "mammal", "desert", "hump"], kind="creature",
            template="quadruped", plan="hoofed", drawn="side", main="fur", tier=1, aliases=["dromedary"])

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
           "foot_r": -12, "tail_1": -14, "tail_2": -14, "tail_3": -14, "ear_l": 5, "ear_r": 5}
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


def dark_cut(r, pts, a, b, fill="$fur.shade", least=5, **kw):
    """simple: the lower-right piece of a shape cut by the chord a -> b, laid on unstroked."""
    _lit, dark = chord_split(pts, a, b, least=least)
    if dark:
        r.poly(dark, fill, **NONE, **kw)


def _eye_plain(r, x, y, hd):
    r.ellipse(x, y, hd * 0.085, hd * 0.1, "$eye", stroke="none")


def _eye_oval(r, x, y, hd):
    r.ellipse(x, y, hd * 0.065, hd * 0.09, "$eye", stroke="none").circle(x + hd * 0.02, y - hd * 0.035, hd * 0.034,
                                                                         "#ffffff", stroke="none")


def _blink(width):
    def blink(r, x, y, hd):
        r.line([[x - hd * 0.08, y], [x, y + hd * 0.05], [x + hd * 0.08, y]], "$eye", width)
    return blink


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-20, -84)).ellipse(-20, -84, 34, 24, "$fur").ellipse(-4, -108, 26, 22, "$fur")
    r.draw("front").ellipse(0, -84, 30, 24, "$fur").ellipse(0, -108, 21, 19, "$fur").draw()
    part(r, "chest", (16, -84)).ellipse(16, -84, 30, 24, "$fur")
    r.draw("front").ellipse(0, -78, 24, 20, "$fur").draw()
    part(r, "neck", (38, -96)).capsule([36, -92], [60, -128], 12, 10, "$fur")
    r.draw("front").capsule([0, -96], [0, -132], 12, 11, "$fur").draw()
    part(r, "head", (60, -136))
    r.ellipse(62, -150, 22, 26, "$fur")
    r.ellipse(84, -138, 15, 12, "$fur").ellipse(84, -138, 15, 12, "$muzzle", **NONE)
    r.ellipse(83, -126, 10, 6, "$fur").ellipse(83, -126, 10, 6, "$muzzle", **NONE)
    r.ellipse(92, -143, 3.6, 2.5, "$nose", rotate=-35, **NONE)
    r.line([[76, -131], [84, -130], [93, -132]], "$line", 2.6)
    r.draw("front")
    r.ellipse(0, -152, 22, 26, "$fur")
    r.ellipse(0, -134, 15, 12, "$fur").ellipse(0, -134, 15, 12, "$muzzle", **NONE)
    r.ellipse(0, -123, 10, 6, "$fur").ellipse(0, -123, 10, 6, "$muzzle", **NONE)
    for m in (1, -1):
        r.ellipse(m * 6, -138, 2.8, 2, "$nose", rotate=m * 30, **NONE)
    r.line([[-6, -128], [0, -126.5], [6, -128]], "$line", 2.6)
    r.draw()
    eyes(r, 68, -156, (-9, 9), -158, lambda r_, x, y: RD.eye(r_, x, y, 3.8, 4.8),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.8))
    part(r, "ear_l", (50, -168)).ellipse(46, -174, 5.5, 9, "$fur.shade", rotate=-25)
    r.draw("front").ellipse(-19, -170, 9, 5.5, "$fur", rotate=20).draw()
    part(r, "ear_r", (52, -168)).ellipse(50, -174, 6, 9.5, "$fur", rotate=-20)
    r.draw("front").ellipse(19, -170, 9, 5.5, "$fur", rotate=-20).draw()
    # tail: hangs from the rump, three tapering pills and a dark pointed tuft
    part(r, "tail_1", (-50, -96)).capsule([-50, -96], [-58, -82], 5, 4, "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-58, -82)).capsule([-58, -82], [-61, -66], 4, 3.3, "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-61, -66)).capsule([-61, -66], [-61, -56], 3.3, 3, "$fur")
    tuft = "M -61 -61 Q -57 -52 -58.5 -46 L -61 -37 L -63.5 -46 Q -65 -52 -61 -61 Z"
    r.path(tuft, "$fur").path(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    L = 7.0
    for s, dx, far in (("l", -9, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        pad = "$hoof.shade" if far else "$hoof"
        fx, hx = 30 + dx, -36 + dx
        ffx = 18 if far else -18
        part(r, f"arm_upper_{s}", (fx, -72)).capsule([fx, -72], [fx, -46], L + 1.5, L, fill)
        r.draw("front").capsule([ffx, -64], [ffx, -46], L, L, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -46)).capsule([fx, -46], [fx, -8], L, L - 1, fill)
        r.draw("front").capsule([ffx, -46], [ffx, -8], L, L - 1, "$fur").draw()
        part(r, f"hand_{s}", (fx, -7)).ellipse(fx + 2, -5, L + 3.5, 5, fill)
        r.ellipse(fx + 2, -3, L + 2, 2.6, pad, **NONE)
        r.draw("front").ellipse(ffx, -5, L + 2, 5, "$fur").ellipse(ffx, -3, L + 0.5, 2.6, "$hoof", **NONE).draw()
        hfx = 27 if far else -27
        part(r, f"leg_upper_{s}", (hx, -76)).capsule([hx + 2, -76], [hx - 2, -46], L + 3, L, fill)
        r.draw("front").capsule([hfx, -58], [hfx, -46], L - 0.5, L - 1, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx - 2, -46)).capsule([hx - 2, -46], [hx, -8], L, L - 1, fill)
        r.draw("front").capsule([hfx, -46], [hfx, -8], L - 1, L - 1.5, "$fur.shade").draw()
        part(r, f"foot_{s}", (hx, -7)).ellipse(hx + 2, -5, L + 3.5, 5, fill)
        r.ellipse(hx + 2, -3, L + 2, 2.6, pad, **NONE)
        r.draw("front").ellipse(hfx, -5, L + 1.5, 4.5, "$fur.shade")
        r.ellipse(hfx, -3, L, 2.4, "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block pads, one chord shade ───

def draw_simple(r):
    hips = [[34, -114], [10, -132], [-4, -142], [-20, -141], [-34, -130], [-50, -120], [-64, -114], [-74, -102],
            [-75, -86], [-68, -74], [-48, -68], [-16, -66], [18, -67]]
    chest = [[-14, -116], [12, -122], [26, -118], [40, -113], [50, -106], [56, -96], [55, -80], [46, -69], [22, -64],
             [-14, -66]]
    part(r, "hips", (-24, -92)).poly(hips, "$fur")
    dark_cut(r, hips, (-90, -72), (30, -96))
    r.draw("front")
    barrel = [[-13, -142], [13, -142], [22, -128], [34, -116], [38, -96], [35, -78], [25, -68], [-25, -68],
              [-35, -78], [-38, -96], [-34, -116], [-22, -128]]
    r.poly(barrel, "$fur")
    dark_cut(r, barrel, (-10, -64), (44, -112))
    r.draw()
    part(r, "chest", (20, -92)).poly(chest, "$fur")
    dark_cut(r, chest, (0, -62), (64, -100))
    r.draw("front")
    brisket = [[-22, -114], [22, -114], [28, -98], [26, -78], [18, -69], [-18, -69], [-26, -78], [-28, -98]]
    r.poly(brisket, "$fur")
    dark_cut(r, brisket, (-4, -64), (34, -106))
    r.draw()
    neck = [[26, -116], [36, -115], [46, -114], [54, -112], [62, -126], [66, -146], [82, -146], [80, -124],
            [70, -102], [56, -86], [38, -102]]
    part(r, "neck", (36, -112)).poly(neck, "$fur")
    dark_cut(r, neck, (54, -80), (90, -132))
    r.draw("front")
    fneck = sym([[0, -154], [11, -154], [12, -128], [16, -108], [0, -106]])
    r.poly(fneck, "$fur")
    r.draw()
    head = [[62, -172], [78, -180], [94, -175], [106, -164], [114, -152], [114, -138], [106, -128], [92, -129],
            [78, -133], [66, -144], [60, -158]]
    muz = [[98, -163], [108, -161], [114, -152], [114, -138], [106, -128], [94, -130], [93, -150]]
    part(r, "head", (72, -146)).poly(head, "$fur")
    dark_cut(r, head, (70, -126), (96, -146), least=6)
    r.poly(muz, "$muzzle", **NONE)
    r.poly([[107, -153], [112, -151], [111, -148], [106, -150]], "$nose", **NONE)
    r.line([[112, -135], [105, -133.5], [98, -135]], "$line", 2.6)
    r.draw("front")
    fh = sym([[0, -184], [13, -183], [19, -174], [20, -160], [16, -148], [14, -132], [0, -128]])
    fm = sym([[0, -150], [13, -150], [15, -140], [12, -130], [0, -127]])
    r.poly(fh, "$fur")
    dark_cut(r, fh, (6, -126), (26, -158))
    r.poly(fm, "$muzzle", **NONE)
    for m in (1, -1):
        r.poly(sh([[-2.5, -1.6], [2.5, -1.6], [2.5, 1.6], [-2.5, 1.6]], m * 6, -143), "$nose", **NONE)
    r.line([[-6, -134], [0, -132.5], [6, -134]], "$line", 2.6)
    r.draw()
    eyes(r, 84, -160, (-11, 11), -164, lambda r_, x, y: _eye_plain(r_, x, y, 50), lambda r_, x, y: _blink(2.6)(
        r_, x, y, 46))
    ear = [[66, -168], [58, -182], [64, -188], [72, -176]]
    fear = [[18, -172], [30, -180], [34, -174], [20, -164]]
    part(r, "ear_l", (64, -170)).poly(sh(ear, -5, 1), "$fur.shade")
    r.draw("front").poly(mirror(fear), "$fur").draw()
    part(r, "ear_r", (68, -170)).poly(ear, "$fur")
    r.draw("front").poly(fear, "$fur").draw()
    # tail: three tapered quads hanging from the rump, a dark pointed tuft
    part(r, "tail_1", (-72, -104)).poly(seg((-72, -104), (-78, -86), 8.4, 6.2, ext=3), "$fur")
    r.draw("front").draw()
    part(r, "tail_2", (-78, -86)).poly(seg((-78, -86), (-80, -68), 6.2, 5.0, ext=2), "$fur")
    r.draw("front").draw()
    part(r, "tail_3", (-80, -68)).poly(seg((-80, -68), (-80, -58), 5.0, 4.6, ext=2), "$fur")
    tuft = [[-82.4, -62], [-77.6, -62], [-77.4, -52], [-80, -40], [-82.6, -52]]
    r.poly(tuft, "$fur").poly(tuft, "$tuft", **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -11, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        pad = "$hoof.shade" if far else "$hoof"
        fx, hx = 40 + dx, -52 + dx * 0.6
        fxf = 15 if far else -15
        part(r, f"arm_upper_{s}", (fx, -76)).poly(seg((fx, -78), (fx, -48), 16, 11.5, ext=8), fill)
        r.draw("front").poly(seg((fxf, -72), (fxf, -48), 12.5, 11, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx, -48)).poly(seg((fx, -48), (fx + 1, -9), 11.5, 9.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -48), (fxf, -9), 11, 9.5, ext=3), "$fur").draw()
        hf = [[fx - 7, 0], [fx - 6.4, -5.5], [fx + 8.6, -5.5], [fx + 10, 0]]
        part(r, f"hand_{s}", (fx + 1, -9)).poly([[fx - 7, 0], [fx - 5, -12], [fx + 6, -12], [fx + 10, 0]], fill)
        r.poly(hf, pad, **NONE)
        fhf = [[fxf - 8, 0], [fxf - 6.5, -10], [fxf + 6.5, -10], [fxf + 8, 0]]
        r.draw("front").poly(fhf, "$fur")
        r.poly([[fxf - 8, 0], [fxf - 7.4, -5.5], [fxf + 7.4, -5.5], [fxf + 8, 0]], "$hoof", **NONE).draw()
        hfx = 29 if far else -29
        thigh = [[hx + 18, -106], [hx + 11, -78], [hx + 5, -50], [hx - 6, -50], [hx - 14, -76], [hx - 18, -98]]
        part(r, f"leg_upper_{s}", (hx, -86)).poly(thigh, fill)
        r.draw("front").poly(seg((hfx, -66), (hfx, -48), 11, 10, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx, -50)).poly(seg((hx, -52), (hx + 1, -9), 11.5, 9.5, ext=3), fill)
        r.draw("front").poly(seg((hfx, -48), (hfx, -9), 10, 9, ext=3), "$fur.shade").draw()
        hh = [[hx - 7, 0], [hx - 6.4, -5.5], [hx + 8.6, -5.5], [hx + 10, 0]]
        part(r, f"foot_{s}", (hx + 1, -9)).poly([[hx - 7, 0], [hx - 5, -12], [hx + 6, -12], [hx + 10, 0]], fill)
        r.poly(hh, pad, **NONE)
        fhh = [[hfx - 7, 0], [hfx - 6, -10], [hfx + 6, -10], [hfx + 7, 0]]
        r.draw("front").poly(fhh, "$fur.shade")
        r.poly([[hfx - 7, 0], [hfx - 6.4, -5.5], [hfx + 6.4, -5.5], [hfx + 7, 0]], "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real dromedary contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    hips = [[40, -146], [16, -166], [6, -177], [-6, -181], [-20, -178], [-34, -168], [-48, -156], [-62, -148],
            [-74, -142], [-82, -132], [-84, -120], [-80, -108], [-68, -102], [-46, -104], [-20, -102], [10, -100],
            [22, -112]]
    part(r, "hips", (-30, -125)).poly(hips, "$fur", smooth=True)
    r.poly([[-80, -108], [-68, -102], [-46, -104], [-20, -102], [10, -100], [10, -108], [-20, -110],
            [-46, -112], [-70, -113]], "$fur.shade", smooth=True, **NONE)
    r.ellipse(-16, -172, 8, 2.4, "$fur.light", rotate=-18, **NONE)
    r.draw("front")
    barrel = sym([[0, -183], [12, -181], [20, -172], [28, -156], [36, -140], [37, -120], [32, -104], [22, -98],
                  [0, -97]])
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[37, -120], [32, -104], [22, -98], [8, -98], [26, -106], [34, -122]], "$fur.shade", smooth=True,
           **NONE)
    r.ellipse(-7, -176, 5, 1.8, "$fur.light", rotate=-20, **NONE)
    r.draw()
    chest = [[-14, -118], [-6, -148], [10, -157], [24, -152], [36, -146], [54, -138], [62, -124], [63, -110],
             [56, -98], [40, -93], [10, -96], [-14, -100]]
    part(r, "chest", (25, -125)).poly(chest, "$fur", smooth=True)
    r.poly([[56, -98], [40, -93], [10, -96], [-12, -100], [-12, -106], [10, -103], [40, -101]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    brisket = sym([[0, -150], [20, -150], [28, -138], [30, -118], [26, -102], [16, -94], [0, -93]])
    r.poly(brisket, "$fur", smooth=True)
    r.poly([[28, -126], [26, -104], [16, -95], [4, -94], [18, -102], [24, -122]], "$fur.shade", smooth=True,
           **NONE)
    r.draw()
    neck = [[32, -146], [44, -147], [56, -143], [70, -137], [82, -139], [91, -150], [97, -166],
            [100, -182], [112, -176], [114, -160], [110, -146], [103, -131], [93, -118], [80, -110], [66, -107], [56, -112], [44, -124], [32, -140]]
    part(r, "neck", (40, -142)).poly(neck, "$fur", smooth=True)
    r.poly([[110, -146], [103, -131], [93, -118], [80, -110], [66, -107], [70, -114], [84, -118], [96, -127],
            [105, -141]], "$fur.shade", smooth=True, **NONE)
    r.draw("front")
    fneck = sym([[0, -180], [10, -180], [11, -160], [13, -142], [17, -130], [0, -128]])
    r.poly(fneck, "$fur", smooth=True)
    r.draw()
    head = [[95, -186], [104, -195], [116, -197], [127, -193], [135, -187], [143, -181], [149, -174], [151, -166],
            [148, -158], [141, -153], [133, -156], [125, -156], [115, -159], [105, -164], [97, -173]]
    muz = [[143, -181], [148, -175], [151, -166], [148, -158], [141, -153], [135, -155], [136, -168]]
    part(r, "head", (100, -170)).poly(head, "$fur", smooth=True).poly(muz, "$muzzle", smooth=True)
    r.poly([[105, -164], [115, -159], [125, -156], [131, -157], [124, -162], [112, -166]], "$fur.shade",
           smooth=True, **NONE)
    r.ellipse(146.5, -175, 3.4, 1.6, "$nose", rotate=-45, **NONE)
    r.ellipse(110, -191, 6, 1.8, "$fur.light", rotate=-12, **NONE)
    r.line([[150, -161], [143, -160], [135, -161]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -198], [11, -197], [17, -190], [18, -180], [14, -170], [12, -160], [11, -152], [0, -150]])
    fm = sym([[0, -171], [11, -171], [13, -161], [11, -152], [0, -149]])
    r.poly(fh, "$fur", smooth=True).poly(fm, "$muzzle", smooth=True)
    r.ellipse(-6, -193, 5, 1.6, "$fur.light", rotate=-10, **NONE)
    for m in (1, -1):
        r.ellipse(m * 5, -164, 2.8, 1.6, "$nose", rotate=m * 50, **NONE)
    r.line([[-6, -155], [0, -154], [6, -155]], "$line", 1.6)
    r.draw()
    eyes(r, 118, -183, (-11, 11), -184, lambda r_, x, y: _eye_oval(r_, x, y, 44),
         lambda r_, x, y: _blink(2)(r_, x, y, 40))
    ear = [[100, -188], [97, -198], [101, -203], [107, -196], [107, -189]]
    fear = [[14, -190], [22, -196], [27, -193], [22, -186], [14, -185]]
    part(r, "ear_l", (101, -190)).poly(sh(ear, -4, 1), "$fur.shade", smooth=True)
    r.draw("front").poly(mirror(fear), "$fur", smooth=True).draw()
    part(r, "ear_r", (103, -190)).poly(ear, "$fur", smooth=True)
    r.draw("front").poly(fear, "$fur", smooth=True).draw()
    # tail: thin, hangs close down the rump, a dark tuft
    part(r, "tail_1", (-80, -132)).poly(seg((-80, -132), (-85, -112), 5.6, 3.8, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_2", (-85, -112)).poly(seg((-85, -112), (-87, -92), 3.8, 3.0, ext=2), "$fur", smooth=True)
    r.draw("front").draw()
    part(r, "tail_3", (-87, -92)).poly(seg((-87, -92), (-87, -80), 3.0, 2.6, ext=2), "$fur", smooth=True)
    tuft = [[-88.4, -84], [-85.6, -84], [-85, -74], [-87, -62], [-89, -74]]
    r.poly(tuft, "$fur", smooth=True).poly(tuft, "$tuft", smooth=True, **NONE)
    r.draw("front").draw()
    for s, dx, far in (("l", -10, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        pad = "$hoof.shade" if far else "$hoof"
        fx, hx = 42 + dx, -54 + dx * 0.8
        fxf = 16 if far else -16
        part(r, f"arm_upper_{s}", (fx, -112))
        r.poly([[fx - 9, -122], [fx + 10, -124], [fx + 6, -92], [fx + 4.5, -62], [fx - 4.5, -62], [fx - 7, -92]],
               fill, smooth=True)
        r.draw("front").poly(seg((fxf, -112), (fxf, -62), 12, 9, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx, -64)).poly(seg((fx, -66), (fx + 1, -14), 8.5, 6.5, ext=3), fill,
                                                  smooth=True)
        r.ellipse(fx + 1, -62, 4.6, 5, "$knee" if not far else "$knee.shade", **NONE)
        r.draw("front").poly(seg((fxf, -62), (fxf, -14), 9, 7.5, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 1, -14)).poly(seg((fx + 1, -16), (fx + 2, -8), 6.5, 8, ext=2), fill,
                                                 smooth=True)
        hf = [[fx - 6, 0], [fx - 4, -8], [fx + 7, -8], [fx + 11, 0]]
        r.poly(hf, fill).poly([[fx - 6, 0], [fx - 5.4, -3], [fx + 10, -3], [fx + 11, 0]], pad, **NONE)
        fhf = [[fxf - 7, 0], [fxf - 5.5, -8], [fxf + 5.5, -8], [fxf + 7, 0]]
        r.draw("front").poly(seg((fxf, -16), (fxf, -8), 7.5, 8, ext=2), "$fur", smooth=True).poly(fhf, "$fur")
        r.poly([[fxf - 7, 0], [fxf - 6.5, -3], [fxf + 6.5, -3], [fxf + 7, 0]], "$hoof", **NONE).draw()
        hfx = 28 if far else -28
        bk = 6 if far else 0
        thigh = [[hx + 20, -140], [hx + 14, -110], [hx + 7, -82], [hx + 3, -60], [hx - 7, -60], [hx - 14, -84],
                 [hx - 22 + bk * 0.6, -110], [hx - 25 + bk, -132]]
        part(r, f"leg_upper_{s}", (hx, -120)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -100), (hfx, -60), 10, 8, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx - 2, -62)).poly(seg((hx - 2, -64), (hx + 1, -14), 8.5, 6.5, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -60), (hfx, -14), 8, 7, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx + 1, -14)).poly(seg((hx + 1, -16), (hx + 2, -8), 6.5, 8, ext=2), fill,
                                                 smooth=True)
        hh = [[hx - 5, 0], [hx - 3, -8], [hx + 8, -8], [hx + 12, 0]]
        r.poly(hh, fill).poly([[hx - 5, 0], [hx - 4.4, -3], [hx + 11, -3], [hx + 12, 0]], pad, **NONE)
        fhh = [[hfx - 6, 0], [hfx - 5, -8], [hfx + 5, -8], [hfx + 6, 0]]
        r.draw("front").poly(seg((hfx, -16), (hfx, -8), 7, 7.5, ext=2), "$fur.shade", smooth=True)
        r.poly(fhh, "$fur.shade").poly([[hfx - 6, 0], [hfx - 5.6, -3], [hfx + 5.6, -3], [hfx + 6, 0]],
                                       "$hoof.shade", **NONE).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#e8a94e", "belly": "#fff3dc", "muzzle": "#fff3dc", "hoof": "#7a5234", "tuft": "#8a5226",
                "nose": "#5d4037", "eye": "#2b2118", "line": "#5a3812"},
    "simple": {"fur": "#e0a456", "belly": "#fff3dc", "muzzle": "#fff3dc", "hoof": "#6b4a30", "tuft": "#8a5226",
               "nose": "#5d4037", "eye": "#2b2118", "line": "#86581f"},
    "professional": {"fur": "#cf9f6e", "belly": "#f3e6cc", "muzzle": "#f3e6cc", "hoof": "#6a5240",
                     "knee": "#b0865a", "tuft": "#7a4c2c", "nose": "#4a3020", "eye": "#262b33", "line": "#5a3f28"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 220, "w": 210, "d": 90}, "simple": {"h": 220, "w": 230, "d": 90},
        "professional": {"h": 220, "w": 255, "d": 80}}


def _build_body(style: str) -> Rig:
    """One style of the camel: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Camel", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["description"] = (f"{style.capitalize()} sandy one-humped camel (dromedary) with a long neck, side view "
                             "facing right; front view; walks, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "camel"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"camel-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
