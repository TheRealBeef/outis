#!/usr/bin/env python3
"""The shrimp in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/fish.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded overlapping blobs and pills, simple faceted cut-card blocks, professional
real-ratio contours with shell bands, a cream underside and a gloss).

    python scripts/dev/assets/items/shrimp.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/shrimp.py --style simple --save  # check, and save when the self-check is clear

Fish template (side view only, facing right; items row shadow none: it lives in the water): hips (root) = the
carapace's back half and the first shell band (the hump of the back); head = the carapace front with the rostrum
spike and the stalked eye (eye_r); tail_1 -> tail_2 -> tail_3 = the abdomen bands arching down and back to the
fan tail (the built-in swim clip sweeps the chain); fin_top = the long antennae swept back over the body (they
wave a little when it swims); fin_r = the near legs under the carapace, fin_l = the far legs / swimmerets in the
shade tone. Colour variant: grey (a raw, see-through grey-blue shrimp). Rig coords face right, y down, lowest
point on y 0, x 0 at the box centre.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, even, ribbon, shade_split, spline  # noqa: E402

META = dict(id="shrimp", name="shrimp", emoji="1F990", group="animals_nature", subgroup="animal-marine",
            tags=["shrimp", "prawn", "animal", "marine", "sea", "crustacean", "seafood", "water", "swim"],
            kind="creature", template="fish", plan="finned", drawn="side", main="body", tier=2)

SKELETON = {
    "hips": (None, 0), "antenna_l": ("hips", -7), "fin_top": ("hips", -6), "fin_l": ("hips", -5), "tail_1": ("hips", -2),
    "tail_2": ("tail_1", -3), "tail_3": ("tail_2", -4), "head": ("hips", 4), "fin_r": ("hips", 6),
    "eye_r": ("head", 8),
}
NONE = {"stroke": "none"}


STD = {"antenna_l": "fin_top"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    kw = {"lag": 0.15} if pid in STD else {}
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=STD.get(pid, pid), z=z, **kw)


NEAR_ANT = [(74, -84), (80, -116), (56, -140), (10, -150), (-40, -142)]
FAR_ANT = [(60, -88), (54, -110), (30, -122), (-8, -124), (-44, -114)]


def eye(r, at, draw_open, draw_closed):
    part(r, "eye_r", at)
    draw_open(r, *at)
    r.draw("closed")
    draw_closed(r, *at)
    r.draw()


def smooth(r, pts, fill, step=3.0, **kw):
    return r.poly(even(pts, step), fill, smooth=True, **kw)


def whip(pts, w0, w1):
    """An antenna: a tapered ribbon along a smooth centre line."""
    return ribbon(even(spline(pts, 8, closed=False), 4, False), w0, w1)


def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (6, -62)).ellipse(18, -62, 30, 28, "$body")
    part(r, "antenna_l", FAR_ANT[0])
    ant = [(72, -86), (90, -116), (70, -144), (20, -154), (-40, -144)]
    part(r, "fin_top", ant[0]).poly(whip(ant, 6.6, 4.4), "$body", smooth=True)
    part(r, "fin_l", (22, -42))
    for x0, x1 in ((10, 2), (34, 30)):
        r.capsule((x0, -42), (x1, -20), 4.6, 4.0, "$body.shade")
    part(r, "tail_1", (-8, -64))
    r.ellipse(-20, -64, 22, 25, "$body", rotate=-15)
    r.ellipse(-40, -54, 19, 21, "$body", rotate=-35)
    part(r, "tail_2", (-46, -48))
    r.ellipse(-52, -40, 16, 17, "$body", rotate=-55)
    r.ellipse(-58, -26, 13, 14, "$body", rotate=-70)
    part(r, "tail_3", (-58, -24))
    r.ellipse(-72, -12, 9, 15, "$body", rotate=40)
    r.ellipse(-46, -10, 9, 15, "$body", rotate=-40)
    r.ellipse(-59, -7, 8.5, 15, "$body")
    part(r, "head", (40, -62)).circle(56, -64, 28, "$body")
    smooth(r, [[56, -88], [76, -90], [96, -89], [106, -84], [98, -78], [82, -74], [66, -74]], "$body")
    r.line([[82, -48], [76, -46], [70, -47]], "$line", 3.2)
    eye(r, (68, -72), lambda r_, x, y: r_.ellipse(x, y, 5.2, 6.4, "$eye", **NONE).circle(x + 1.7, y - 2.4, 2.4,
                                                                                        "#ffffff", **NONE),
        lambda r_, x, y: RD.closed_eye(r_, x, y, 5.2))
    part(r, "fin_r", (34, -42))
    for x0, x1 in ((20, 14), (46, 46)):
        r.capsule((x0, -44), (x1, -18), 5, 4.4, "$body")
    r.ground()
    r.data["merge_outline"] = ["fin_r", "fin_l"]
    return r


def draw_simple(r):
    import dog as D

    def shaded(pts, a, b, fill="$body"):
        r.poly(pts, fill)
        _, dark = shade_split(pts, a, b, least=7)
        if dark:
            r.poly(dark, f"{fill}.shade", **NONE)
    part(r, "hips", (4, -62))
    shaded([[-10, -90], [14, -92], [36, -86], [42, -60], [36, -38], [12, -34], [-12, -38], [-18, -62]],
           (-20, -40), (44, -70))
    part(r, "antenna_l", FAR_ANT[0]).poly(ribbon(FAR_ANT, 5.5, 3.4, tip=6), "$body.shade")
    part(r, "fin_top", NEAR_ANT[0]).poly(ribbon(NEAR_ANT, 6, 3.6, tip=6), "$body")
    part(r, "fin_l", (20, -40))
    for x0, x1 in ((8, 0), (32, 28)):
        r.poly([[x0 - 4, -42], [x0 + 4, -42], [x1 + 3, -20], [x1 - 3, -20]], "$body.shade")
    part(r, "tail_1", (-10, -64))
    r.poly([[-6, -92], [-30, -84], [-50, -68], [-56, -50], [-34, -40], [-14, -38], [-6, -50]], "$body")
    part(r, "tail_2", (-46, -50))
    r.poly([[-42, -70], [-58, -58], [-68, -40], [-70, -24], [-54, -20], [-44, -32], [-36, -46]], "$body")
    part(r, "tail_3", (-60, -24))
    r.poly([[-54, -30], [-70, -30], [-84, -14], [-80, -2], [-68, -10], [-60, 4], [-52, -10], [-40, -4],
            [-40, -18]], "$body")
    part(r, "head", (38, -62))
    shaded([[34, -88], [54, -94], [88, -100], [104, -102], [96, -92], [80, -84], [84, -70], [82, -52],
            [70, -40], [50, -36], [34, -38]], (36, -40), (90, -64))
    r.line([[79, -50], [73, -48], [67, -49]], "$line", 3.3)
    eye(r, (68, -72), lambda r_, x, y: D._eye_plain(r_, x, y, 64), lambda r_, x, y: D._blink(2.8)(r_, x, y, 64))
    part(r, "fin_r", (32, -40))
    for x0, x1 in ((18, 12), (44, 44)):
        r.poly([[x0 - 5, -42], [x0 + 5, -42], [x1 + 3.5, -18], [x1 - 3.5, -18]], "$body")
    r.ground()
    r.data["merge_outline"] = ["fin_r", "fin_l"]
    return r


# ── professional: a slim real shrimp: arched banded abdomen, long thin antennae, thin legs; shade + gloss ───

def draw_professional(r):
    import dog as D
    part(r, "hips", (6, -62))
    smooth(r, [[-14, -84], [6, -90], [30, -90], [44, -80], [46, -60], [40, -46], [20, -42], [-4, -44],
               [-16, -56]], "$body", step=2.5)
    smooth(r, [[38, -49], [20, -46], [-2, -48], [-10, -53], [-2, -51], [20, -50], [38, -53]], "$belly", step=2,
           **NONE)
    r.poly([[-8, -84], [-11, -64], [-8, -48], [-4, -48], [-7, -64], [-4, -86]], "$body.shade", **NONE)
    r.ellipse(14, -84, 14, 2.4, "$body.light", rotate=-3, **NONE)
    far = [(66, -84), (68, -106), (50, -122), (10, -128), (-40, -122), (-62, -110)]
    near = [(76, -82), (92, -106), (84, -132), (44, -148), (-14, -150), (-58, -138)]
    part(r, "antenna_l", far[0]).poly(whip(far, 2.6, 1.6), "$body.shade", smooth=True, **NONE)
    part(r, "fin_top", near[0]).poly(whip(near, 3, 1.8), "$body", smooth=True, **NONE)
    part(r, "fin_l", (18, -44))
    for x0, x1 in ((6, -2), (20, 14), (34, 30)):
        r.poly(ribbon([(x0, -46), ((x0 + x1) / 2 - 2, -32), (x1, -20)], 3.4, 2.2), "$body.shade",
               smooth=True)
    for x0, x1 in ((-20, -24), (-38, -44)):
        r.poly(ribbon([(x0, -50), (x1, -36)], 4.4, 2.8), "$body.shade", smooth=True)
    part(r, "tail_1", (-10, -64))
    smooth(r, [[-4, -88], [-26, -86], [-44, -76], [-56, -60], [-54, -48], [-38, -46], [-20, -46], [-6, -48]],
           "$body", step=2.5)
    r.poly([[-27, -82], [-34, -62], [-33, -50], [-30, -50], [-31, -62], [-24, -83]], "$body.shade", **NONE)
    part(r, "tail_2", (-48, -56))
    smooth(r, [[-42, -78], [-56, -68], [-66, -52], [-70, -34], [-66, -24], [-54, -26], [-46, -38], [-38, -54]],
           "$body", step=2.5)
    r.poly([[-56, -64], [-60, -48], [-63, -36], [-59, -36], [-56, -48], [-52, -64]], "$body.shade", **NONE)
    part(r, "tail_3", (-62, -28))
    smooth(r, [[-58, -32], [-68, -32], [-84, -22], [-94, -10], [-86, -4], [-74, -8], [-66, 2], [-58, -6],
               [-48, 0], [-40, -6], [-46, -18], [-52, -28]], "$body", step=2.5)
    r.poly([[-74, -8], [-66, 1], [-58, -6], [-64, -14]], "$body.shade", smooth=True, **NONE)
    part(r, "head", (40, -62))
    smooth(r, [[36, -88], [56, -92], [72, -90], [90, -98], [110, -102], [98, -90], [84, -82], [88, -68],
               [82, -54], [68, -46], [48, -44], [36, -46]], "$body", step=2.5)
    r.ellipse(56, -86, 12, 2.2, "$body.light", rotate=-6, **NONE)
    r.line([[86, -58], [80, -56], [74, -57]], "$line", 1.6)
    eye(r, (74, -76), lambda r_, x, y: D._eye_oval(r_, x, y, 50),
        lambda r_, x, y: D._blink(1.8)(r_, x, y, 44))
    part(r, "fin_r", (30, -44))
    for x0, x1 in ((14, 6), (28, 24), (42, 42)):
        r.poly(ribbon([(x0, -46), ((x0 + x1) / 2 - 2, -32), (x1, -18)], 3.8, 2.4), "$body", smooth=True)
    r.ground()
    r.data["merge_outline"] = ["fin_r", "fin_l"]
    return r


COLOURS = {
    "rounded": {"body": "#ff7a52", "belly": "#ffe6d6", "eye": "#2b2118", "line": "#5a1e0e"},
    "simple": {"body": "#ff8a5c", "belly": "#ffe6d6", "eye": "#2b2118", "line": "#99422a"},
    "professional": {"body": "#d9735a", "belly": "#f3d6c8", "eye": "#262b33", "line": "#572e24"},
}
VARIANTS = {
    "rounded": {"grey": {"body": "#9aa3ad", "belly": "#e6ebf0", "line": "#2f3a48"}},
    "simple": {"grey": {"body": "#9aa3ad", "belly": "#e6ebf0", "line": "#4f5863"}},
    "professional": {"grey": {"body": "#9b9ea3", "belly": "#dde1e5", "line": "#3a3e44"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 7, "w": 10, "d": 2.5}, "simple": {"h": 7, "w": 10, "d": 2.5},
        "professional": {"h": 7, "w": 10, "d": 2}}


def _build_body(style: str) -> Rig:
    r = Rig("Shrimp", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} coral shrimp, side view facing right: banded body arching "
                             "back to a fan tail, long antennae swept back, stalked eye; the tail chain sweeps "
                             "and the legs paddle when it swims (swim clip), blinks, opens its mouth; no ground "
                             "shadow (water).")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "shrimp"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"shrimp-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
