#!/usr/bin/env python3
"""The seal in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/dolphin.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded an egg body, a pill neck, a round head and pill tail; simple faceted
straight-sided blocks; professional the real hauled-out seal contour).

    python scripts/dev/assets/items/seal.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/seal.py --style simple --save  # check, and save when the self-check is clear

Fish template (side view only, facing right), the seal hauled out on its belly with the head raised:
hips (root, chest and belly) -> head (the raised neck and head with a short muzzle); tail_1 (the rear body) ->
tail_2 (the narrow hind end) -> tail_3 (the hind flippers, held together, trailing): the built-in swim clip bends
that chain; fin_r (near fore flipper, in front), fin_l (far fore flipper, shade, behind). Plan flipper: no dorsal
fin (fin_top), swim with the head lowered, walk = the belly crawl ashore. It lies on the shore, so it keeps the style's ground shadow (the belly is the lowest line,
y 0). Colour variants recolour the whole coat. Rig coords face right, y down, ground at y 0, x 0 under the body.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, clip, convex, even, shade_split, spline, split_pieces  # noqa: E402

META = dict(id="seal", name="seal", emoji="1F9AD", group="animals_nature", subgroup="animal-marine",
            tags=["seal", "animal", "marine", "sea", "ocean", "mammal", "flipper", "pinniped", "swim", "shore"],
            kind="creature", template="fish", plan="flipper", drawn="side", main="body", tier=2)

SKELETON = {
    "hips": (None, 0), "tail_1": ("hips", -1), "tail_2": ("tail_1", -2), "tail_3": ("tail_2", -3),
    "fin_l": ("hips", -5), "head": ("hips", 2), "fin_r": ("hips", 4), "eye_r": ("head", 8),
}
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z)


def eye(r, at, draw_open, draw_closed):
    part(r, "eye_r", at)
    draw_open(r, *at)
    r.draw("closed")
    draw_closed(r, *at)
    r.draw()


def inside(hull, window):
    """Pieces of hull inside a convex window (a marking that keeps to its part)."""
    return [pc for pc in split_pieces(clip(hull, convex(window))) if len(pc) >= 3]


# ── rounded: one egg body, a pill neck under a big round head with a snout blob, pill tail, soft flippers ───

def draw_rounded(r):
    import _rounded as RD

    def soft(pts, fill, **kw):
        r.poly(even(pts, 3), fill, smooth=True, **kw)
    part(r, "fin_l", (40, -30))
    soft([[32, -36], [48, -36], [56, -22], [64, -8], [62, -1], [50, -1], [38, -12], [32, -24]], "$body.shade")
    part(r, "tail_3", (-104, -14))
    soft([[-98, -21], [-110, -25], [-122, -31], [-136, -38], [-148, -40], [-150, -33], [-140, -24], [-127, -15],
          [-140, -8], [-150, -4], [-150, 0], [-136, 0], [-120, -4], [-108, -7], [-98, -8]], "$body")
    soft([[-118, -23], [-130, -30], [-143, -36], [-144, -31], [-134, -24], [-124, -19]], "$body.shade", **NONE)
    part(r, "tail_2", (-84, -17)).capsule((-80, -18), (-106, -14), 15, 10, "$body")
    part(r, "tail_1", (-42, -26)).capsule((-36, -28), (-84, -19), 24, 16, "$body")
    part(r, "hips", (0, -32)).ellipse(0, -32, 58, 32, "$body", rotate=-4)
    for pc in inside([[x, y] for x, y in _ell(0, -32, 56, 30, -4)], [[-44, -14], [50, -14], [50, -2], [-44, -2]]):
        r.poly(pc, "$belly", **NONE)
    part(r, "head", (34, -46)).capsule((30, -40), (58, -76), 24, 22, "$body")
    r.circle(66, -86, 28, "$body")
    r.ellipse(94, -77, 17, 12.5, "$body", rotate=6)
    for pc in inside(_cap((30, -40), (58, -76), 24, 22), _ell(55, -50, 9, 19, -36, n=24)):
        r.poly(pc, "$belly", **NONE)
    r.ellipse(103, -81, 4.5, 3.4, "$nose", **NONE)
    r.line([[110, -72], [101, -70.5], [91, -72.5]], "$line", 3.6)
    eye(r, (74, -92), lambda r_, x, y: r_.ellipse(x, y, 6, 7.4, "$eye", **NONE).circle(x + 2.1, y - 3, 3.45, "#ffffff", **NONE),
        lambda r_, x, y: RD.closed_eye(r_, x, y, 6))
    part(r, "fin_r", (26, -30))
    soft([[18, -36], [34, -36], [40, -22], [46, -8], [44, -1], [32, -1], [22, -12], [18, -24]], "$body")
    return r


def _cap(a, b, r0, r1, n=24):
    """Outline points of a capsule a -> b (radii r0, r1): the hull of its two end circles."""
    import math
    pts = [(a[0] + r0 * math.cos(2 * math.pi * i / n), a[1] + r0 * math.sin(2 * math.pi * i / n)) for i in range(n)]
    pts += [(b[0] + r1 * math.cos(2 * math.pi * i / n), b[1] + r1 * math.sin(2 * math.pi * i / n)) for i in range(n)]
    return [list(p) for p in convex(pts)]


def _ell(cx, cy, rx, ry, rot, n=40):
    from outis_anim import ellipse_points
    return ellipse_points(cx, cy, rx, ry, n=n, rotate=rot)


# ── simple: straight-sided faceted blocks (cut card), a faceted head, one straight-chord shade per main shape ───

def draw_simple(r):
    import dog as D

    def shaded(pts, a, b, fill="$body"):
        r.poly(pts, fill)
        _, dark = shade_split(pts, a, b, least=6)
        if dark:
            r.poly(dark, f"{fill}.shade", **NONE)
    part(r, "fin_l", (42, -28)).poly([[34, -34], [48, -34], [54, -18], [63, -3], [61, 0], [48, 0], [36, -14]],
                                     "$body.shade")
    part(r, "tail_3", (-116, -13)).poly(
        [[-108, -20], [-122, -25], [-140, -34], [-162, -42], [-156, -30], [-138, -15], [-156, -6], [-164, 2],
         [-146, 0], [-126, -5], [-108, -7]], "$body")
    r.poly([[-124, -22], [-140, -31], [-156, -38], [-152, -30], [-140, -21]], "$body.shade", **NONE)
    part(r, "tail_2", (-96, -14)).poly([[-88, -27], [-104, -22], [-120, -19], [-122, -9], [-104, -6], [-88, -4]],
                                       "$body")
    part(r, "tail_1", (-52, -24))
    shaded([[-40, -50], [-62, -42], [-80, -33], [-96, -26], [-98, -5], [-78, -2], [-56, 0], [-40, 0]],
           (-110, -6), (-30, -10))
    hips = [[-56, -44], [-30, -54], [0, -60], [26, -60], [48, -52], [60, -36], [62, -16], [56, -4], [44, 0],
            [-56, 0]]
    part(r, "hips", (0, -32))
    shaded(hips, (-60, -8), (66, -30))
    belly = [[-48, -3], [-30, -10], [0, -13], [30, -14], [52, -12], [56, -5], [50, -2]]
    shaded(belly, (-60, -8), (66, -30), "$belly")
    head = [[24, -58], [36, -72], [46, -94], [58, -108], [74, -112], [88, -106], [96, -96], [112, -92], [118, -84],
            [116, -74], [100, -68], [86, -66], [78, -56], [70, -36], [64, -18], [48, -22], [30, -40]]
    part(r, "head", (36, -46))
    shaded(head, (64, -48), (122, -92))
    throat = [[64, -62], [84, -66], [78, -56], [70, -36], [64, -22], [58, -30], [60, -48]]
    shaded(throat, (52, -8), (80, -58), "$belly")
    r.poly([[103, -91], [111, -89.5], [111, -82], [103, -83]], "$nose", **NONE)
    r.line([[117, -75], [106, -73], [96, -75]], "$line", 3.6)
    eye(r, (84, -94), lambda r_, x, y: D._eye_plain(r_, x, y, 64), lambda r_, x, y: D._blink(2.6)(r_, x, y, 64))
    part(r, "fin_r", (30, -28)).poly([[22, -34], [38, -34], [46, -18], [54, -3], [50, 0], [34, 0], [24, -14]],
                                     "$body")
    return r


# ── eyes), thin ink, pale belly, back spots, an underside shade and a gloss streak ───

def draw_professional(r):
    import dog as D

    def smooth(pts, fill, per=5, **kw):
        r.poly(even(spline(pts, per=per), 2.5), fill, smooth=True, **kw)

    part(r, "fin_l", (46, -24))
    smooth([[40, -30], [52, -30], [60, -16], [68, -4], [66, 0], [54, -1], [42, -12]], "$body.shade")
    part(r, "tail_3", (-132, -12))
    smooth([[-124, -19], [-138, -22], [-154, -30], [-170, -38], [-178, -36], [-170, -26], [-152, -13], [-168, -8],
            [-180, -4], [-178, 0], [-162, -1], [-144, -4], [-124, -6]], "$body", per=4)
    smooth([[-140, -22], [-156, -30], [-170, -35], [-168, -29], [-156, -22]], "$body.shade", per=3, **NONE)
    part(r, "tail_2", (-110, -12))
    smooth([[-96, -24], [-114, -19], [-134, -16], [-136, -8], [-114, -5], [-96, -3]], "$body", per=3)
    part(r, "tail_1", (-62, -20))
    t1 = [[-44, -44], [-70, -36], [-92, -28], [-108, -21], [-110, -6], [-88, -2], [-64, 0], [-44, 0]]
    smooth(t1, "$body", per=3)
    for x, y, rx, ry in ((-58, -30, 4.5, 3.2), (-82, -22, 3.6, 2.6), (-70, -14, 3.0, 2.2)):
        r.ellipse(x, y, rx, ry, "$spot", rotate=-12, **NONE)
    hips = [[-60, -40], [-30, -50], [0, -56], [26, -56], [48, -46], [62, -28], [64, -12], [56, -2], [40, 0],
            [-60, 0]]
    part(r, "hips", (0, -28))
    smooth(hips, "$body", per=4)
    smooth([[-54, -1.2], [-36, -8], [-10, -15], [20, -19], [46, -20], [60, -16], [60, -6], [52, -1.2]], "$belly",
           per=4, **NONE)
    smooth([[-36, -1.2], [-10, -4.5], [20, -6], [46, -6], [56, -3], [50, -1.2]], "$belly.shade", per=4, **NONE)
    for x, y, rx, ry in ((-30, -40, 5, 3.4), (-8, -46, 3.8, 2.8), (14, -38, 4.4, 3.0), (-18, -26, 3.2, 2.4)):
        r.ellipse(x, y, rx, ry, "$spot", rotate=-8, **NONE)
    r.ellipse(-4, -52, 22, 2.4, "$body.light", rotate=-6, **NONE)
    head = [[20, -54], [36, -66], [48, -82], [60, -94], [76, -100], [92, -98], [102, -92], [112, -86], [121, -82],
            [123, -76], [118, -72], [106, -70], [94, -66], [84, -56], [76, -40], [68, -22], [56, -14], [36, -28]]
    part(r, "head", (36, -42))
    smooth(head, "$body", per=4)
    smooth([[106, -72.5], [95, -69], [85, -59.5], [77, -43], [69, -25.5], [59, -18], [58, -28], [64, -45],
            [76, -61], [92, -70.5]], "$belly", per=4, **NONE)
    r.ellipse(72, -93, 9, 2.4, "$body.light", rotate=-28, **NONE)
    r.ellipse(118.5, -80, 3.6, 2.6, "$nose", rotate=20, **NONE)
    r.line([[120, -73.6], [110, -72.4], [102, -73.8]], "$line", 1.6)
    eye(r, (94, -86), lambda r_, x, y: D._eye_oval(r_, x, y, 64), lambda r_, x, y: D._blink(1.8)(r_, x, y, 40))
    part(r, "fin_r", (34, -24))
    smooth([[28, -30], [40, -30], [48, -16], [56, -4], [54, 0], [40, -1], [30, -12]], "$body")
    return r


COLOURS = {
    "rounded": {"body": "#93a0ae", "belly": "#eef2f5", "nose": "#4a4f5a", "eye": "#1d2633", "line": "#2b3138"},
    "simple": {"body": "#9aa3ad", "belly": "#eef2f5", "nose": "#4a4f5a", "eye": "#1d2633", "line": "#4d555e"},
    "professional": {"body": "#8d959f", "belly": "#d8dce0", "spot": "#6c747e", "nose": "#2f3338", "eye": "#262b33",
                     "line": "#383d44"},
}
VARIANTS = {
    "rounded": {"brown": {"body": "#a7825c", "line": "#3d2a18"}, "white": {"body": "#f2f1ec", "line": "#555b63"}},
    "simple": {"brown": {"body": "#a7825c", "line": "#64472c"}, "white": {"body": "#f2f1ec", "line": "#6b7179"}},
    "professional": {"brown": {"body": "#8a6c52", "spot": "#6a5240", "line": "#3a2c20"},
                     "white": {"body": "#efeee9", "belly": "#f8f7f3", "spot": "#dcdbd5", "line": "#5e646c"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 55, "w": 125, "d": 45}, "simple": {"h": 55, "w": 135, "d": 45},
        "professional": {"h": 55, "w": 145, "d": 45}}


def _build_body(style: str) -> Rig:
    r = Rig("Seal", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.ground()
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["merge_outline"] = ["fin_l", "fin_r", "tail_1", "tail_2", "tail_3"]
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} seal hauled out on its belly, side view facing right: grey "
                             "spindle body, raised round head with a short muzzle, dark nose and big eyes, fore "
                             "flippers, hind flippers trailing; the swim clip ripples the body and flippers, "
                             "blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "seal"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"seal-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
