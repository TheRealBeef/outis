#!/usr/bin/env python3
"""The orca (killer whale) in every style (rounded, simple, professional) from ONE shared structure (asset
prompt, Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/dolphin.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded overlapping egg / circle / pills, simple faceted straight-sided blocks,
professional the real robust contour).

    python scripts/dev/assets/items/orca.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/orca.py --style simple --save  # check, and save when the self-check is clear

Fish template (side view only, facing right): hips (root, the trunk) -> head (blunt rounded head, no beak);
tail_1 (tail stock) -> tail_2 (peduncle) -> tail_3 (flukes): the built-in swim clip bends that chain; fin_top (the
tall dorsal fin), fin_r (near paddle flipper, in front), fin_l (far flipper, shade, behind); eye_r on the front of
the white eye patch (a dark eye on the black skin would vanish); extra part spout (no std): empty at rest, a
water spout over the blowhole in state blow (state calm = as drawn). Black and white: black skin, white chin /
belly sweeping up into the flank patch, white eye patch; professional adds the grey saddle behind the fin.
Lives in water: no ground shadow (items row shadow none); the near flipper tip is the lowest point (y 0).
Rig coords face right, y down, ground at y 0, x 0 under the body.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, chord_split, even  # noqa: E402
from dolphin import _at, _ramp, piece, strip  # noqa: E402

META = dict(id="orca", name="orca", emoji="1FACD", group="animals_nature", subgroup="animal-marine",
            tags=["orca", "killer whale", "whale", "animal", "marine", "sea", "ocean", "mammal", "swim", "spout"],
            kind="creature", template="fish", plan="finned", drawn="side", main="body", tier=2)

SKELETON = {
    "hips": (None, 0), "tail_1": ("hips", -1), "tail_2": ("tail_1", -2), "tail_3": ("tail_2", -3),
    "fin_top": ("hips", -2), "fin_l": ("hips", -5), "head": ("hips", 2), "spout": ("head", 1),
    "fin_r": ("hips", 4), "eye_r": ("head", 8),
}
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent,
                  std=None if pid == "spout" else pid, z=z)


def eye(r, at, draw_open, draw_closed):
    part(r, "eye_r", at)
    draw_open(r, *at)
    r.draw("closed")
    draw_closed(r, *at)
    r.draw()


def spout(r, at, draw_blow):
    """The water spout: empty at rest, drawn in its "blow" swap (state blow)."""
    part(r, "spout", at)
    r.draw("blow")
    draw_blow(r, *at)
    r.draw()


def states(r):
    r.state("calm", {"spout": {"swap": "plain"}})
    r.state("blow", {"spout": {"swap": "blow"}})


def top_strip(top, bot, x0, x1, frac, inset=0.6, linear=False, xs=None):
    """A band along the back between x0 and x1: from the top profile (inset px inside) down frac(x) of the body's
    thickness (the saddle patch)."""
    if xs is None:
        n = max(2, int(abs(x1 - x0) / 3))
        xs = [x0 + (x1 - x0) * i / n for i in range(n + 1)]
    hi, lo = [], []
    for x in xs:
        yt, yb = _at(top, x, linear), _at(bot, x, linear)
        hi.append((x, yt + inset))
        lo.append((x, yt + inset + max(0.0, frac(x)) * (yb - yt)))
    return [[round(x, 2), round(y, 2)] for x, y in hi + lo[::-1]]


def draw_rounded(r):
    import _rounded as RD

    def soft(pts, fill, step=3, **kw):
        r.poly(even(pts, step), fill, smooth=True, **kw)
    part(r, "fin_l", (30, -30))
    soft([[16, -40], [42, -38], [48, -24], [40, -6], [24, 4], [6, 4], [0, -8], [6, -28]], "$body.shade")
    part(r, "tail_3", (-108, -64))
    soft([[-100, -70], [-114, -76], [-128, -86], [-142, -98], [-152, -96], [-150, -84], [-138, -68],
          [-150, -56], [-156, -44], [-148, -38], [-132, -48], [-114, -56], [-100, -60]], "$body")
    part(r, "tail_2", (-82, -58)).capsule((-80, -58), (-108, -65), 17, 10, "$body")
    part(r, "tail_1", (-50, -54)).capsule((-46, -54), (-84, -58), 26, 17, "$body")
    part(r, "fin_top", (-6, -88))
    soft([[-30, -82], [-28, -98], [-24, -118], [-20, -134], [-14, -140], [-8, -134], [0, -116], [10, -100],
          [22, -88], [20, -80]], "$body")
    part(r, "hips", (0, -52)).ellipse(0, -52, 70, 40, "$body", rotate=-3)
    r.ellipse(14, -30, 44, 12, "$belly", rotate=-3, **NONE)
    r.ellipse(-38, -40, 24, 10, "$belly", rotate=-28, **NONE)
    part(r, "head", (40, -52)).circle(58, -58, 35, "$body")
    r.ellipse(90, -48, 20, 15, "$body", rotate=6)
    r.ellipse(80, -39, 20, 6, "$belly", rotate=-8, **NONE)
    r.ellipse(58, -72, 19, 11, "$belly", rotate=-10, **NONE)
    r.line([[108, -46], [94, -44], [80, -47]], "$line", 3.6)
    eye(r, (70, -70), lambda r_, x, y: r_.ellipse(x, y, 6, 7.4, "$eye", **NONE).circle(x + 2.1, y - 3, 3.45, "#ffffff",
                                                                                      **NONE),
        lambda r_, x, y: RD.closed_eye(r_, x, y, 6))
    part(r, "fin_r", (44, -32))
    soft([[30, -40], [56, -38], [62, -24], [54, -4], [38, 10], [18, 12], [10, 2], [16, -22]], "$body")
    spout(r, (66, -96), lambda r_, x, y: (
        r_.capsule((x, y + 2), (x, y - 22), 5, 6, "$spout"),
        r_.circle(x - 12, y - 28, 7.5, "$spout"), r_.circle(x + 12, y - 28, 7.5, "$spout"),
        r_.circle(x, y - 32, 8.5, "$spout")))
    return r


# ── simple: straight-sided faceted blocks (cut card), a tall straight-edged fin, one straight-chord shade ───

S_TOP = [(-122, -60), (-100, -64), (-70, -76), (-35, -88), (5, -92), (40, -90), (64, -84), (80, -74), (92, -62),
         (98, -52)]
S_BOT = [(-122, -54), (-100, -50), (-70, -36), (-35, -22), (5, -16), (40, -18), (66, -26), (84, -34), (94, -42),
         (98, -48)]
S_BELLY = [(-60, -24), (-30, -30), (0, -34), (40, -34), (70, -36), (88, -40), (98, -48)]
S_XS = [x for x, _ in S_TOP] + [x for x, _ in S_BOT]


def draw_simple(r):
    import dog as D
    T, Bt = S_TOP, S_BOT

    def body(x0, x1, **kw):
        return piece(T, Bt, x0, x1, xs=S_XS, linear=True, n_cap=2, **kw)

    def shaded(pts, a, b, fill="$body"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=6)
        if dark:
            r.poly(dark, f"{fill}.shade", **NONE)

    part(r, "fin_l", (38, -30)).poly([[22, -38], [48, -36], [46, -22], [30, -8], [8, -5], [6, -14], [12, -26]],
                                     "$body.shade")
    part(r, "tail_3", (-116, -57)).poly(
        [[-108, -61.5], [-124, -61.2], [-140, -76], [-156, -94], [-150, -76], [-142, -60], [-152, -42], [-158, -28],
         [-140, -40], [-124, -52.5], [-108, -53]], "$body")
    part(r, "tail_2", (-90, -56)).poly(body(-120, -76, k1=0.8), "$body")
    part(r, "tail_1", (-50, -55)).poly(body(-96, -40, k1=0.8), "$body")
    part(r, "fin_top", (-6, -88)).poly([[-30, -84], [-26, -112], [-20, -140], [-10, -138], [6, -110],
                                        [24, -92], [26, -86]], "$body")
    part(r, "hips", (0, -52))
    shaded(body(-58, 56), (-70, -24), (70, -34))

    def level(x):
        yt, yb = _at(T, x, True), _at(Bt, x, True)
        return max(0.0, (yb - _at(S_BELLY, x, True)) / ((yb - yt) or 1))
    r.poly(strip(T, Bt, -52, 54, level, linear=True, xs=[-52, -30, 0, 40, 54]), "$belly", **NONE)
    r.poly([[-56, -24], [-34, -26], [-24, -38], [-46, -52], [-60, -50], [-58, -34]], "$belly", **NONE)
    part(r, "head", (42, -52))
    shaded(body(30, 98, cap=(0.05, 1.0)), (40, -30), (104, -50))
    r.poly(strip(T, Bt, 30, 96, level, linear=True, xs=[30, 40, 70, 88, 96]), "$belly", **NONE)
    r.poly([[48, -74], [62, -79], [79, -77], [84, -71], [70, -65], [52, -67]], "$belly", **NONE)
    r.line([[97, -46], [86, -44], [74, -46]], "$line", 3.6)
    eye(r, (74, -74), lambda r_, x, y: D._eye_plain(r_, x, y, 50), lambda r_, x, y: D._blink(2.6)(r_, x, y, 50))
    part(r, "fin_r", (50, -30)).poly([[36, -38], [62, -36], [60, -20], [44, -4], [20, 0], [16, -12], [24, -26]], "$body")
    spout(r, (62, -96), lambda r_, x, y: (
        r_.poly([(x - 5, y + 2), (x - 5, y - 20), (x - 17, y - 28), (x - 13, y - 37), (x, y - 30), (x + 13, y - 37),
                 (x + 17, y - 28), (x + 5, y - 20), (x + 5, y + 2)], "$spout")))
    return r


# ── thin ink, white chin / belly / flank patch, eye patch, grey saddle, an underside shade and a gloss streak ───

P_TOP = [(-150, -64), (-125, -66), (-100, -70), (-70, -80), (-40, -88), (-10, -92), (25, -92), (55, -88), (80, -80),
         (98, -70), (110, -60), (116, -52)]
P_BOT = [(-150, -58), (-125, -55), (-100, -48), (-70, -36), (-40, -26), (-10, -21), (25, -21), (55, -25),
         (80, -32), (98, -39), (110, -44), (116, -48)]
P_BELLY = [(-40, -30), (-10, -38), (25, -41), (55, -42), (80, -44), (98, -47), (110, -49), (116, -49)]


def draw_professional(r):
    import dog as D
    T, Bt = P_TOP, P_BOT

    def smooth(pts, fill, step=2.5, **kw):
        r.poly(even(pts, step), fill, smooth=True, **kw)

    def level(x):
        yt, yb = _at(T, x), _at(Bt, x)
        return max(0.0, (yb - _at(P_BELLY, x)) / ((yb - yt) or 1))

    part(r, "fin_l", (42, -30))
    smooth([[34, -34], [50, -33], [52, -22], [46, -10], [34, -3], [24, -5], [24, -16]], "$body.shade")
    part(r, "tail_3", (-140, -61))
    smooth([[-130, -64.4], [-146, -64.6], [-160, -76], [-174, -88], [-186, -96], [-182, -84], [-174, -72],
            [-168, -62], [-175, -51], [-186, -39], [-172, -41], [-158, -49], [-146, -56.5], [-130, -57.4]], "$body")
    smooth([[-168, -62], [-174, -52], [-182, -42], [-172, -44], [-160, -51]], "$body.shade", **NONE)
    part(r, "tail_2", (-106, -59))
    smooth(piece(T, Bt, -148, -92, k1=0.8), "$body")
    part(r, "tail_1", (-58, -56))
    smooth(piece(T, Bt, -112, -44, k1=0.8), "$body")
    part(r, "fin_top", (-6, -86))
    smooth([[-28, -84], [-26, -100], [-22, -118], [-18, -134], [-14, -144], [-9, -146], [-6, -138], [0, -122],
            [8, -106], [18, -94], [30, -88]], "$body")
    smooth([[-12, -140], [-8, -142], [-4, -130], [2, -116], [-4, -118], [-10, -130]], "$body.light", 1.5, **NONE)
    part(r, "hips", (0, -54))
    smooth(piece(T, Bt, -64, 116, cap=(1.0, 1.0)), "$body")
    # is one patch here (a second patch in the head would edge a seam across the white)

    def flank(x):
        import math
        lobe = 0.6 * math.cos(min(1.0, abs(x + 40) / 20) * math.pi / 2) ** 2
        return max(level(x) * _ramp(x, -60, -36), lobe)
    smooth(strip(T, Bt, -62, 114, flank), "$belly", **NONE)
    smooth(strip(T, Bt, -40, 100, lambda x: 0.08 * _ramp(x, -40, -20)), "$belly.shade", **NONE)
    smooth(top_strip(T, Bt, -48, -4, lambda x: 0.2 * min(_ramp(x, -48, -36), _ramp(x, -4, -14))), "$saddle", **NONE)
    r.ellipse(24, -86, 22, 2.4, "$body.light", rotate=1, **NONE)
    part(r, "head", (48, -54))
    smooth(piece(T, [(x, y + 0.6) for x, y in P_BELLY], 38, 116, cap=(0.05, 1.0)), "$body")
    smooth([[66, -70], [76, -76], [90, -76], [96, -72], [88, -67], [74, -66]], "$belly", 2, **NONE)
    r.ellipse(68, -84, 9, 2, "$body.light", rotate=6, **NONE)
    r.line([[116, -49.5], [104, -48], [92, -50]], "$line", 1.6)
    eye(r, (94, -70), lambda r_, x, y: D._eye_oval(r_, x, y, 64), lambda r_, x, y: D._blink(1.8)(r_, x, y, 36))
    part(r, "fin_r", (54, -32))
    smooth([[44, -40], [60, -38], [64, -28], [58, -14], [46, -4], [32, 0], [26, -4], [30, -18], [38, -32]], "$body")
    spout(r, (70, -92), lambda r_, x, y: (
        r_.poly(even([(x - 3, y + 1), (x - 4, y - 16), (x - 14, y - 26), (x - 12, y - 32), (x - 2, y - 24),
                      (x + 8, y - 34), (x + 14, y - 30), (x + 4, y - 18), (x + 3, y + 1)], 2), "$spout",
                smooth=True)))
    return r


COLOURS = {
    "rounded": {"body": "#343b4a", "belly": "#fff3dc", "spout": "#bfe3ff", "eye": "#1d2029", "line": "#181c24"},
    "simple": {"body": "#3a4150", "belly": "#f4f3ee", "spout": "#bfe3ff", "eye": "#1d2029", "line": "#1e222b"},
    "professional": {"body": "#2f343d", "belly": "#f8f8f4", "saddle": "#9b9ea3", "spout": "#d6ebf8",
                     "eye": "#1b1e24", "line": "#17191e"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
H_CM = 340


def _build_body(style: str) -> Rig:
    r = Rig("Orca", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm={"h": H_CM, "w": 700, "d": 160}, **META)
    r = DRAW[style](r)
    r.ground(centre=False)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.data["asset"]["size_cm"] = {"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0)), "d": 160}
    states(r)
    r.data["merge_outline"] = ["fin_top", "fin_l", "fin_r", "tail_1", "tail_2", "tail_3"]
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} orca (killer whale) swimming, side view facing right: black "
                             "body, white chin, belly and flank patch, white eye patch, tall dorsal fin, paddle "
                             "flippers, flukes; swims by bending the tail chain, spouts (states calm / blow), "
                             "blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1", "orca"),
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
        sheet.save(os.path.join(a.out, f"orca-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
