#!/usr/bin/env python3
"""The fish in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/snake.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded overlapping blobs, simple faceted cut-card blocks, professional real-ratio
contours).

    python scripts/dev/assets/items/fish.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/fish.py --style simple --save  # check, and save when the self-check is clear

Fish template (side view only, facing right): hips (root, the body's middle) -> head (front, with the eye and
the mouth line); tail_1 -> tail_2 -> tail_3 back from the body (the caudal fin on tail_3; the built-in swim clip
sweeps the chain); fin_top (dorsal), fin_r (near pectoral, over the body), fin_l (far fin, peeking under the
belly in the shade tone). No ground shadow (water: items row shadow none). Colour variants recolour the whole
fish (blue = as drawn, orange, green). Rig coords face right, y down, lowest point on y 0, x 0 at the box centre.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, even  # noqa: E402

META = dict(id="fish", name="fish", emoji="1F41F", group="animals_nature", subgroup="animal-marine",
            tags=["fish", "animal", "marine", "sea", "water", "swim", "aquarium"], kind="creature",
            template="fish", plan="finned", drawn="side", main="body", tier=1)

SKELETON = {
    "hips": (None, 0), "tail_1": ("hips", -2), "tail_2": ("tail_1", -3), "tail_3": ("tail_2", -4),
    "fin_top": ("hips", -1), "fin_l": ("hips", -5), "head": ("hips", 4), "fin_r": ("hips", 6),
    "eye_r": ("head", 8),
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


def smooth(r, pts, fill, step=3.0, **kw):
    return r.poly(even(pts, step), fill, smooth=True, **kw)


def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (0, -48)).ellipse(0, -48, 60, 38, "$body")
    r.ellipse(6, -27, 32, 7.5, "$belly", **NONE)
    part(r, "fin_top", (-6, -82))
    smooth(r, [[22, -80], [10, -91], [-6, -100], [-22, -104], [-32, -100], [-36, -88], [-32, -77]], "$body")
    part(r, "tail_1", (-40, -48)).capsule((-34, -48), (-70, -48), 26, 15, "$body")
    part(r, "tail_2", (-70, -48)).capsule((-64, -48), (-88, -48), 15, 11, "$body")
    part(r, "tail_3", (-88, -48))
    smooth(r, [[-80, -57], [-96, -72], [-114, -88], [-128, -86], [-126, -66], [-118, -48], [-126, -30],
               [-128, -10], [-114, -8], [-96, -24], [-80, -39]], "$body")
    part(r, "fin_l", (8, -18))
    smooth(r, [[18, -22], [8, -12], [-6, -4], [-18, 0], [-14, -8], [-4, -18], [6, -24]], "$body.shade")
    part(r, "head", (28, -50)).circle(40, -50, 33, "$body")
    r.line([[71, -42.5], [65, -40.5], [59, -41.5]], "$line", 3.2)
    eye(r, (53, -60), lambda r_, x, y: r_.ellipse(x, y, 5.6, 6.8, "$eye", **NONE).circle(x + 1.8, y - 2.6, 2.6,
                                                                                         "#ffffff", **NONE),
        lambda r_, x, y: RD.closed_eye(r_, x, y, 5.6))
    part(r, "fin_r", (4, -42))
    smooth(r, [[6, -45], [-6, -42], [-18, -36], [-24, -30], [-16, -29], [-4, -33], [7, -38]], "$fin", step=2.5,
           **NONE)
    r.ground()
    r.data["merge_outline"] = ["fin_r", "fin_l"]
    return r


# ── simple: faceted cut-card blocks, flat back and belly lines, crisp forked tail, one straight-chord shade ───

def draw_simple(r):
    import dog as D

    def shaded(pts, a, b, fill="$body"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=7)
        if dark:
            r.poly(dark, f"{fill}.shade", **NONE)
    part(r, "hips", (0, -48))
    shaded([[40, -84], [10, -90], [-20, -88], [-46, -78], [-62, -62], [-66, -48], [-62, -34], [-46, -18],
            [-20, -8], [10, -6], [40, -12]], (-80, -24), (50, -20))
    part(r, "fin_top", (-6, -84)).poly([[24, -84], [4, -98], [-20, -106], [-34, -104], [-38, -80]], "$body")
    part(r, "tail_1", (-44, -48)).poly([[-38, -74], [-62, -64], [-76, -56], [-76, -40], [-62, -32], [-38, -22]],
                                       "$body")
    part(r, "tail_2", (-72, -48)).poly([[-66, -58], [-86, -55], [-92, -52], [-92, -44], [-86, -41], [-66, -38]],
                                       "$body")
    part(r, "tail_3", (-88, -48)).poly([[-84, -56], [-108, -82], [-122, -88], [-126, -84], [-114, -48],
                                        [-126, -12], [-122, -8], [-108, -14], [-84, -40]], "$body")
    part(r, "fin_l", (8, -14)).poly([[16, -16], [4, -6], [-16, 0], [-12, -8], [4, -18]], "$body.shade")
    part(r, "head", (22, -48))
    shaded([[16, -88], [38, -86], [56, -76], [70, -60], [75, -48], [71, -38], [58, -22], [38, -10], [16, -8]],
           (10, -19), (80, -40))
    r.line([[73, -42], [66, -40], [58, -41]], "$line", 3.3)
    eye(r, (54, -60), lambda r_, x, y: D._eye_plain(r_, x, y, 72), lambda r_, x, y: D._blink(2.8)(r_, x, y, 72))
    part(r, "fin_r", (6, -44)).poly([[8, -47], [-8, -43], [-24, -34], [-14, -31], [8, -38]], "$fin", **NONE)
    r.ground()
    r.data["merge_outline"] = ["fin_r", "fin_l"]
    return r


# ── professional: a slim real fish, small head, thin ink, silver belly edged in colour, shade + gloss ───

def draw_professional(r):
    import dog as D
    part(r, "hips", (0, -48))
    smooth(r, [[50, -80], [24, -88], [-6, -88], [-32, -81], [-50, -70], [-58, -56], [-58, -40], [-50, -28],
               [-32, -18], [-6, -11], [24, -10], [50, -16]], "$body")
    smooth(r, [[26, -13], [12, -21], [-12, -24], [-34, -27], [-50, -33], [-46, -27], [-32, -19],
               [-6, -13]], "$belly", step=2.5)
    r.ellipse(-4, -81, 24, 2.6, "$body.light", rotate=2, **NONE)
    part(r, "fin_top", (-6, -86))
    smooth(r, [[28, -84], [12, -95], [-6, -106], [-22, -111], [-30, -106], [-36, -92], [-38, -80]], "$body")
    r.poly([[-22, -108], [-29, -105], [-34, -92], [-35, -84], [-28, -88], [-24, -98]], "$body.shade",
           smooth=True, **NONE)
    part(r, "tail_1", (-44, -48))
    smooth(r, [[-36, -76], [-60, -66], [-84, -57], [-92, -53], [-92, -42], [-84, -38], [-60, -30], [-36, -22]],
           "$body")
    part(r, "tail_2", (-84, -47))
    smooth(r, [[-78, -58], [-98, -55], [-104, -51], [-104, -43], [-98, -40], [-78, -36]], "$body", step=2.5)
    part(r, "tail_3", (-100, -47))
    smooth(r, [[-96, -55], [-112, -68], [-130, -86], [-142, -92], [-138, -78], [-128, -60], [-122, -47],
               [-128, -34], [-138, -15], [-142, -2], [-130, -8], [-112, -26], [-96, -39]], "$body")
    r.poly([[-122, -47], [-128, -34], [-138, -15], [-140, -6], [-130, -12], [-118, -28], [-110, -40]],
           "$body.shade", smooth=True, **NONE)
    part(r, "fin_l", (6, -14))
    smooth(r, [[14, -16], [4, -8], [-12, -1], [-18, 0], [-10, -8], [2, -16]], "$body.shade", step=2.5)
    part(r, "head", (36, -48))
    smooth(r, [[30, -86], [56, -82], [78, -73], [94, -60], [100, -50], [98, -43], [88, -32], [70, -20],
               [50, -13], [30, -10]], "$body")
    r.poly([[42, -80], [50, -66], [52, -48], [48, -32], [44, -28], [46, -48], [44, -66]], "$body.shade",
           smooth=True, **NONE)
    r.ellipse(68, -73, 12, 2.2, "$body.light", rotate=14, **NONE)
    r.line([[99, -45.5], [92, -43.5], [85, -44.5]], "$line", 1.6)
    eye(r, (78, -56), lambda r_, x, y: (r_.ellipse(x, y, 6.2, 6.8, "$ring", **NONE), D._eye_oval(r_, x, y, 56)),
        lambda r_, x, y: (r_.ellipse(x, y, 6.2, 6.8, "$ring", **NONE), D._blink(1.8)(r_, x, y, 44)))
    part(r, "fin_r", (24, -44))
    smooth(r, [[27, -46], [16, -45], [4, -41], [-6, -35], [-11, -30], [-2, -30], [10, -34], [22, -38], [28, -42]], "$fin", step=2.5)
    r.ground()
    r.data["merge_outline"] = ["fin_l"]
    return r


COLOURS = {
    "rounded": {"body": "#3d8bff", "belly": "#fff3dc", "fin": "#8cc2ff", "eye": "#2b2118", "line": "#143468"},
    "simple": {"body": "#3d8bff", "belly": "#fff3dc", "fin": "#8cc2ff", "eye": "#2b2118", "line": "#255399"},
    "professional": {"body": "#3a7cc4", "belly": "#c9d9ea", "fin": "#6d9fd6", "eye": "#262b33", "ring": "#d6dee8",
                     "line": "#17324e"},
}
VARIANTS = {
    "rounded": {"orange": {"body": "#ff7a2e", "fin": "#ffb27a", "line": "#5a2410"},
                "green": {"body": "#5cc46a", "fin": "#a6e3ae", "line": "#1f4a24"}},
    "simple": {"orange": {"body": "#ff9a2e", "fin": "#ffc27a", "line": "#995c1c"},
               "green": {"body": "#5cc46a", "fin": "#a6e3ae", "line": "#377640"}},
    "professional": {"orange": {"body": "#d9843a", "fin": "#e8a868", "line": "#573417"},
                     "green": {"body": "#4e9a58", "fin": "#7dbb86", "line": "#1f3e23"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 12, "w": 24, "d": 5}, "simple": {"h": 12, "w": 23, "d": 5},
        "professional": {"h": 12, "w": 26, "d": 4}}


def _build_body(style: str) -> Rig:
    r = Rig("Fish", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} blue fish, side view facing right; the tail chain sweeps and "
                             "the fins paddle when it swims (swim clip), blinks, opens its mouth; no ground shadow "
                             "(water).")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "fish"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"fish-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
