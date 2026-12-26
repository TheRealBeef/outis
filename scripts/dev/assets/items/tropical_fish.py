#!/usr/bin/env python3
"""The tropical fish in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/snake.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded overlapping blobs, simple faceted cut card, professional real-ratio
contours).

    python scripts/dev/assets/items/tropical_fish.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/tropical_fish.py --style simple --save  # check, save when the self-check is clear

Fish template (side view only, facing right): hips (root, the deep body) -> head (the face end of the body, same
fill: one silhouette); tail_1 (peduncle) -> tail_2 -> tail_3 (the tail fan), bent by the built-in swim clip;
fin_top (tall back fin), fin_l (far side fin, shade tone, behind), fin_r (near side fin, pale, on the body). Extra
part fin_low (no std): the tall belly fin. A deep-bodied reef fish: yellow with two blue bands, a blue tail fan.
No ground shadow (water: items row). Colour variants recolour the coat (yellow = as drawn, orange, blue).
Rig coords face right, y down, the lowest fin tip on y 0, x 0 under the body centre.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, clip, crescent, ellipse_points, even, fillet  # noqa: E402

META = dict(id="tropical_fish", name="tropical fish", emoji="1F420", group="animals_nature",
            subgroup="animal-marine", tags=["tropical fish", "fish", "reef", "animal", "marine", "sea", "swim",
                                            "aquarium"],
            kind="creature", template="fish", plan="finned", drawn="side", main="body", tier=1)

SKELETON = {
    "hips": (None, 0), "fin_l": ("hips", -4), "fin_top": ("hips", -1), "fin_low": ("hips", -1),
    "tail_1": ("hips", -2), "tail_2": ("tail_1", -3), "tail_3": ("tail_2", -4), "head": ("hips", 2),
    "fin_r": ("hips", 5), "eye_r": ("head", 8),
}
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent,
                  std=None if pid == "fin_low" else pid, z=z)


def eye(r, at, draw_open, draw_closed):
    part(r, "eye_r", at)
    draw_open(r, *at)
    r.draw("closed")
    draw_closed(r, *at)
    r.draw()


def shrink(pts, k, c=None):
    """The outline pulled towards its centre (a window for markings that stay inside the part)."""
    if c is None:
        c = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    return [(round(c[0] + (p[0] - c[0]) * k, 2), round(c[1] + (p[1] - c[1]) * k, 2)) for p in pts]


def soft(pts, rad=6, step=3):
    return even(fillet(pts, rad), step)


def draw_rounded(r):
    import _rounded as RD
    body_c, body_r = (0, -68), (50, 44)
    part(r, "hips", body_c).ellipse(*body_c, *body_r, "$body")
    win = ellipse_points(body_c[0], body_c[1], body_r[0] - 4, body_r[1] - 4, n=40)
    for band in ([(-4, -130), (10, -130), (10, -10), (-4, -10)], [(-34, -130), (-20, -130), (-22, -10), (-36, -10)]):
        got = clip(band, win)
        if got:
            r.poly(got, "$stripe", **NONE)
    part(r, "fin_top", (-6, -104)).poly(soft([(26, -100), (8, -128), (-16, -142), (-36, -132), (-48, -104),
                                              (-36, -92), (0, -96)], 9), "$body", smooth=True)
    part(r, "fin_low", (-6, -32)).poly(soft([(20, -36), (4, -12), (-18, 0), (-36, -6), (-46, -30), (-30, -44),
                                             (0, -40)], 9), "$body", smooth=True)
    part(r, "fin_l", (26, -40)).poly(soft([(30, -42), (20, -18), (8, -14), (10, -34)], 5), "$body.shade", smooth=True)
    part(r, "tail_1", (-38, -68)).capsule((-30, -68), (-56, -68), 15, 11, "$body")
    part(r, "tail_2", (-54, -68)).capsule((-50, -68), (-64, -68), 11, 9, "$tail")
    part(r, "tail_3", (-64, -68)).poly(soft([(-58, -76), (-78, -102), (-100, -108), (-106, -88), (-98, -68),
                                            (-106, -48), (-100, -28), (-78, -34), (-58, -60)], 8), "$tail",
                                       smooth=True)
    part(r, "head", (30, -68)).ellipse(34, -70, 28, 36, "$body")
    r.ellipse(62, -62, 9, 8, "$body")
    r.line([[70, -60], [62, -58.5]], "$line", 3.2)
    part(r, "fin_r", (14, -62)).poly(soft([(16, -66), (-2, -78), (-12, -70), (-8, -58), (14, -58)], 5), "$fin",
                                     smooth=True, **NONE)
    eye(r, (40, -82), lambda r_, x, y: r_.ellipse(x, y, 6.2, 7.2, "$eye", **NONE).circle(x + 2.2, y - 2.8, 2.6,
                                                                                         "#ffffff", **NONE),
        lambda r_, x, y: RD.closed_eye(r_, x, y, 6.2))
    return r


def draw_simple(r):
    import dog as D

    def shaded(pts, a, b, fill="$body"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=7)
        if dark:
            r.poly(dark, f"{fill}.shade", **NONE)
    body = [(-44, -94), (-26, -108), (0, -114), (22, -108), (40, -94), (40, -42), (22, -28), (0, -22), (-26, -28),
            (-44, -42), (-50, -68)]
    part(r, "hips", (0, -68))
    shaded(body, (-60, -24), (60, -60))
    win = shrink(body, 0.9)
    for band in ([(-6, -130), (8, -130), (8, -10), (-6, -10)], [(-32, -130), (-19, -130), (-21, -10), (-34, -10)]):
        got = clip(band, win)
        if got:
            r.poly(got, "$stripe", **NONE)
    part(r, "fin_top", (-6, -104)).poly([(26, -104), (-14, -144), (-34, -134), (-48, -96), (0, -106)], "$body")
    part(r, "fin_low", (-6, -32)).poly([(22, -34), (-18, 0), (-38, -4), (-48, -40), (0, -26)], "$body")
    part(r, "fin_l", (26, -36)).poly([(30, -40), (16, -14), (6, -18), (12, -36)], "$body.shade")
    part(r, "tail_1", (-40, -68)).poly([(-32, -84), (-58, -78), (-58, -58), (-32, -52)], "$body")
    part(r, "tail_2", (-56, -68)).poly([(-52, -78), (-66, -76), (-66, -60), (-52, -58)], "$tail")
    part(r, "tail_3", (-64, -68)).poly([(-60, -78), (-96, -108), (-104, -102), (-90, -68), (-104, -34), (-96, -28),
                                       (-60, -58)], "$tail")
    head = [(22, -108), (40, -100), (56, -84), (66, -66), (64, -56), (52, -40), (34, -32), (22, -32)]
    part(r, "head", (30, -68))
    shaded(head, (30, -20), (80, -70))
    r.line([[66, -59], [56, -57.5]], "$line", 3.2)
    part(r, "fin_r", (14, -62)).poly([(16, -66), (-6, -80), (-10, -62), (14, -58)], "$fin", **NONE)
    eye(r, (42, -82), lambda r_, x, y: D._eye_plain(r_, x, y, 72), lambda r_, x, y: D._blink(2.8)(r_, x, y, 72))
    return r


def draw_professional(r):
    import dog as D
    body = [(-48, -84), (-34, -102), (-12, -112), (12, -112), (32, -104), (44, -92), (50, -80), (50, -56),
            (42, -42), (26, -30), (4, -24), (-18, -26), (-36, -36), (-48, -52), (-52, -68)]
    part(r, "hips", (0, -68)).poly(body, "$body", smooth=True)
    r.poly(crescent(0, -68, 46, 40, 20, 160, 9), "$body.shade", **NONE)
    win = shrink(body, 0.93)
    for band in ([(-6, -130), (6, -130), (6, -10), (-6, -10)], [(-30, -130), (-20, -130), (-22, -10), (-32, -10)]):
        got = clip(band, win)
        if got:
            r.poly(got, "$stripe", **NONE)
    top = [(30, -104), (18, -122), (4, -130), (-14, -134), (-34, -128), (-50, -110), (-56, -92), (-46, -88),
           (-10, -106)]
    part(r, "fin_top", (-6, -106)).poly(top, "$body", smooth=True)
    r.poly([(14, -120), (2, -126), (-14, -130), (-32, -124), (-46, -108), (-50, -95), (-44, -100), (-32, -118),
            (-14, -125), (2, -122)], "$stripe", smooth=True, **NONE)
    low = [(26, -32), (14, -12), (-6, -2), (-26, 0), (-42, -12), (-50, -40), (-36, -34)]
    part(r, "fin_low", (-6, -30)).poly(low, "$body", smooth=True)
    r.poly([(10, -12), (-6, -5), (-26, -3.5), (-39, -13), (-44, -28), (-36, -16), (-24, -8), (-6, -9)], "$stripe",
           smooth=True, **NONE)
    part(r, "fin_l", (28, -38)).poly([(30, -40), (22, -20), (14, -14), (16, -32)], "$body.shade", smooth=True)
    part(r, "tail_1", (-44, -68)).poly([(-38, -84), (-58, -78), (-58, -58), (-38, -52)], "$body", smooth=True)
    part(r, "tail_2", (-56, -68)).poly([(-54, -78), (-66, -77), (-66, -59), (-54, -58)], "$tail", smooth=True)
    part(r, "tail_3", (-64, -68)).poly([(-60, -78), (-76, -96), (-92, -100), (-98, -84), (-96, -68), (-98, -52),
                                       (-92, -36), (-76, -40), (-60, -58)], "$tail", smooth=True)
    head = [(18, -108), (36, -100), (50, -86), (62, -74), (72, -66), (72, -60), (62, -56), (50, -46), (34, -36),
            (18, -34)]
    part(r, "head", (30, -68)).poly(head, "$body", smooth=True)
    r.poly([(62, -56), (50, -46), (34, -36), (20, -35), (36, -42), (52, -52)], "$body.shade", smooth=True, **NONE)
    r.ellipse(34, -98, 9, 2.4, "$body.light", rotate=28, **NONE)
    r.line([[72, -62], [64, -61]], "$line", 1.6)
    part(r, "fin_r", (16, -62)).poly([(18, -66), (2, -78), (-10, -74), (-8, -62), (16, -58)], "$fin", smooth=True,
                                     **NONE)
    eye(r, (44, -78), lambda r_, x, y: D._eye_oval(r_, x, y, 80), lambda r_, x, y: D._blink(1.8)(r_, x, y, 60))
    return r


COLOURS = {
    "rounded": {"body": "#ffd23f", "stripe": "#3d8bff", "tail": "#3d8bff", "fin": "#fff3a8", "eye": "#2b2118",
                "line": "#5a4410"},
    "simple": {"body": "#ffd23f", "stripe": "#3d8bff", "tail": "#3d8bff", "fin": "#fff3a8", "eye": "#2b2118",
               "line": "#8a6a18"},
    "professional": {"body": "#e2b843", "stripe": "#3a7cc4", "tail": "#3a7cc4", "fin": "#f4e6a6",
                     "eye": "#262b33", "line": "#5a4818"},
}
VARIANTS = {
    "rounded": {"orange": {"body": "#ff7a2e", "stripe": "#fff3dc", "tail": "#ff7a2e", "fin": "#ffd2b0",
                           "line": "#5a2410"},
                "blue": {"body": "#3d8bff", "stripe": "#ffd23f", "tail": "#ffd23f", "fin": "#bfe3ff",
                         "line": "#143468"}},
    "simple": {"orange": {"body": "#ff9a2e", "stripe": "#fff3dc", "tail": "#ff9a2e", "fin": "#ffd2b0",
                          "line": "#9a4e18"},
               "blue": {"body": "#3d8bff", "stripe": "#ffd23f", "tail": "#ffd23f", "fin": "#bfe3ff",
                        "line": "#24549a"}},
    "professional": {"orange": {"body": "#d9843a", "stripe": "#f8efdc", "tail": "#d9843a", "fin": "#f2cfa6",
                                "line": "#56341a"},
                     "blue": {"body": "#3a7cc4", "stripe": "#e2b843", "tail": "#e2b843", "fin": "#bcd6ee",
                              "line": "#1e3e62"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 11, "w": 14, "d": 3}, "simple": {"h": 11, "w": 13.5, "d": 3},
        "professional": {"h": 11, "w": 13.5, "d": 3}}


def _build_body(style: str) -> Rig:
    r = Rig("Tropical fish", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} deep-bodied tropical reef fish, yellow with two blue bands, "
                             "tall back and belly fins and a blue tail fan, side view facing right; swims (tail "
                             "chain bends, side fins paddle), blinks, opens its mouth.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "tropical_fish"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"tropical_fish-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
