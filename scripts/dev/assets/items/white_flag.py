#!/usr/bin/env python3
"""White flag in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the wooden pole with its round knob, standing on y 0) + prop (std prop: the white
  cloth, its joint on the pole at the middle of the hoisted edge, so a sway keeps that edge on the pole), the same in every style; the cloth sits
  behind the pole, so the pole hides its hoisted edge;
- ``PROPS``: proportions per style (pole height and width, knob, cloth length / depth, ripple);
- ``draw_<style>(r, J, P)``: that style's own shapes (plus the ``limp`` drawing of the prop: the cloth hanging
  down along the pole, no wind);
- ``build(style)``: skeleton + drawing + metadata + states (waving / limp).

    python scripts/dev/assets/items/white_flag.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/white_flag.py --style simple --save

Drawn side: an upright pole, the cloth flying out to the right in one ripple. Default motion sway (items row):
the cloth wavers about the middle of its hoist and the pole rocks a little about its foot. A character holds it by the pole
(attach the flag to hand_r). Styles differ by shape language: rounded = a fat pill pole, a big knob and one soft
bellied cloth blob with a shade fold in its trough; simple = a straight card pole, a faceted knob and a cloth cut
as three straight panels, the middle (turned-away) panel in the hard shade tone; professional = a slim pole with a
gloss streak, a small knob, a cloth at real ratios with an S ripple, shade in the troughs and a light streak on
the crest.
Rig coords: y down, ground at y 0, x 0 under the pole; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, ellipse_points, fillet, soft, spline  # noqa: E402

META = dict(id="white_flag", name="white flag", emoji="1F3F3 FE0F", group="flags", subgroup="flag",
            tags=["flag", "white flag", "surrender", "truce", "peace", "give up", "waving"], kind="prop",
            template="object_rigid", drawn="side", main="cloth", tier=1,
            aliases=["waving white flag", "flag of truce", "surrender flag"])
REAL_H = 110

# part id: (parent, z); the cloth hangs behind the pole
SKELETON = {"body": (None, 0), "prop": ("body", -1)}

PROPS = {
    "rounded": {"T": 146, "pw": 13, "kr": 11, "ct": 6, "ch": 62, "cw": 94, "A": 8, "lw": 38, "lh": 80},
    "simple": {"T": 150, "pw": 12, "kr": 9, "ct": 6, "ch": 58, "cw": 96, "A": 7, "lw": 34, "lh": 82},
    "professional": {"T": 156, "pw": 7, "kr": 6, "ct": 4, "ch": 56, "cw": 98, "A": 5, "lw": 26, "lh": 84},
}


def joints(P):
    return {"body": (0.0, 0.0), "prop": (0.0, -P["T"] + P["ct"] + P["ch"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def draw_rounded(r, J, P):
    T, pw, kr = P["T"], P["pw"], P["kr"]
    part(r, J, "body")
    r.capsule((0, -pw / 2), (0, -T), pw / 2, fill="$pole")
    r.ellipse(0, -T - kr + 3, kr, kr, "$pole")
    part(r, J, "prop")
    y0, ch, cw, A = -T + P["ct"], P["ch"], P["cw"], P["A"]
    hull = [(-4, y0), (cw * 0.34, y0 - A), (cw * 0.62, y0 + A * 0.6), (cw, y0 - A * 0.4),
            (cw + 4, y0 + ch * 0.5), (cw - 2, y0 + ch - A), (cw * 0.62, y0 + ch + A * 0.4),
            (cw * 0.34, y0 + ch - A * 0.6), (-4, y0 + ch)]
    shell = soft(hull, [3, 16, 18, 10, 14, 10, 18, 16, 3], count=40)
    r.poly(shell, "$cloth", smooth=True)
    fold = clip(shell, ellipse_points(cw * 0.6, y0 + ch / 2, 9, ch * 0.75, n=28, rotate=-12))
    if fold:
        r.poly(fold, "$cloth.shade", stroke="none")
    # limp: no wind, the cloth hangs down beside the pole in two soft folds
    r.draw("limp")
    lw, lh = P["lw"], P["lh"]
    limp = [(-4, y0 - 1), (lw * 0.7, y0 - 1), (lw, y0 + lh * 0.35), (lw * 0.9, y0 + lh * 0.75),
            (lw * 0.55, y0 + lh), (lw * 0.2, y0 + lh * 0.92), (-4, y0 + lh * 0.7)]
    r.poly(soft(limp, [3, 8, 14, 14, 10, 10, 3], count=36), "$cloth", smooth=True)
    r.poly(soft([(lw * 0.45, y0 + 10), (lw * 0.62, y0 + lh * 0.45), (lw * 0.56, y0 + lh * 0.86),
                 (lw * 0.38, y0 + lh * 0.5)], 5, count=18), "$cloth.shade", smooth=True, stroke="none")
    r.draw()


def draw_simple(r, J, P):
    T, pw, kr = P["T"], P["pw"], P["kr"]
    part(r, J, "body")
    r.poly(fillet([(-pw / 2, 0), (-pw / 2, -T), (pw / 2, -T), (pw / 2, 0)], 1.5, 3), "$pole")
    r.poly([(pw / 2 - 5.5, -2), (pw / 2 - 5.5, -T + 1), (pw / 2 - 1, -T + 1), (pw / 2 - 1, -2)], "$pole.shade",
           stroke="none")
    knob = [(kr * math.cos(math.pi * 2 * i / 8 + math.pi / 8), -T - kr + 2 + kr * math.sin(math.pi * 2 * i / 8 + math.pi / 8))
            for i in range(8)]
    r.poly(knob, "$pole")
    part(r, J, "prop")
    y0, ch, cw, A = -T + P["ct"], P["ch"], P["cw"], P["A"]
    xa, xb = cw * 0.34, cw * 0.66
    top = [(-3, y0), (xa, y0 - A), (xb, y0 + A), (cw, y0 - A * 0.6)]
    bot = [(cw, y0 + ch - A * 0.6), (xb, y0 + ch + A), (xa, y0 + ch - A), (-3, y0 + ch)]
    cloth = top + bot
    r.poly(fillet(cloth, [0, 2, 2, 3, 3, 2, 2, 0], 3), "$cloth")
    r.poly([(xa + 1, y0 - A + 2), (xb, y0 + A + 1), (xb, y0 + ch + A - 1), (xa + 1, y0 + ch - A - 2)],
           "$cloth.shade", stroke="none")
    r.draw("limp")
    lw, lh = P["lw"], P["lh"]
    limp = [(-3, y0 - 1), (lw * 0.8, y0 - 1), (lw, y0 + lh * 0.6), (lw * 0.6, y0 + lh), (-3, y0 + lh * 0.8)]
    r.poly(fillet(limp, [0, 2, 2, 2, 0], 3), "$cloth")
    r.poly([(lw * 0.5, y0 + 2), (lw * 0.8, y0 + 2), (lw * 0.97, y0 + lh * 0.6), (lw * 0.62, y0 + lh * 0.97)],
           "$cloth.shade", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    T, pw, kr = P["T"], P["pw"], P["kr"]
    part(r, J, "body")
    r.poly(fillet([(-pw / 2, 0), (-pw / 2, -T), (pw / 2, -T), (pw / 2, 0)], 1.2, 3), "$pole")
    r.poly([(pw / 2 - 2.8, -1), (pw / 2 - 2.8, -T + 1), (pw / 2 - 0.6, -T + 1), (pw / 2 - 0.6, -1)], "$pole.shade",
           stroke="none")
    r.poly([(-pw / 2 + 1, -6), (-pw / 2 + 1, -T + 26), (-pw / 2 + 3.2, -T + 26), (-pw / 2 + 3.2, -6)],
           "$pole.light", stroke="none")
    r.ellipse(0, -T - kr + 1.5, kr, kr, "$pole")
    r.poly(soft([(-kr * 0.6, -T - kr * 1.1), (-kr * 0.1, -T - kr * 1.6), (-kr * 0.2, -T - kr * 1.2),
                 (-kr * 0.65, -T - kr * 0.75)], 1.5, count=12), "$pole.light", smooth=True, stroke="none")
    part(r, J, "prop")
    y0, ch, cw, A = -T + P["ct"], P["ch"], P["cw"], P["A"]
    top = [(-1, y0), (cw * 0.22, y0 - A), (cw * 0.48, y0 + A), (cw * 0.74, y0 - A * 0.6), (cw, y0 + A * 0.8)]
    bot = [(cw - 1, y0 + ch - A * 0.4), (cw * 0.74, y0 + ch - A * 0.4), (cw * 0.48, y0 + ch + A * 1.2),
           (cw * 0.22, y0 + ch), (-1, y0 + ch)]
    cloth = spline(top, per=6, closed=False) + spline(bot, per=6, closed=False)
    r.poly(cloth, "$cloth")
    for xc, w, tilt in ((cw * 0.5, 8, -8), (cw * 0.95, 6, -6)):
        band = clip(cloth, ellipse_points(xc, y0 + ch / 2, w, ch * 0.75, n=28, rotate=tilt))
        if band:
            r.poly(band, "$cloth.shade", stroke="none")
    r.poly(spline([(cw * 0.17, y0 - A + 5), (cw * 0.27, y0 - A + 5), (cw * 0.25, y0 + ch * 0.45),
                   (cw * 0.19, y0 + ch * 0.4)], per=5), "$cloth.light", stroke="none")
    # limp: a long narrow drop, two hanging folds
    r.draw("limp")
    lw, lh = P["lw"], P["lh"]
    limp = [(-1, y0), (lw * 0.75, y0), (lw * 1.0, y0 + lh * 0.5), (lw * 0.85, y0 + lh * 0.9), (lw * 0.55, y0 + lh),
            (lw * 0.3, y0 + lh * 0.9), (-1, y0 + lh * 0.72)]
    r.poly(spline(limp, per=5, closed=False), "$cloth")
    r.poly(spline([(lw * 0.5, y0 + 4), (lw * 0.62, y0 + lh * 0.5), (lw * 0.58, y0 + lh * 0.92),
                   (lw * 0.44, y0 + lh * 0.5)], per=5), "$cloth.shade", stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"cloth": "#ffffff", "cloth_shade": "#d3dbe6", "pole": "#c98a4b", "line": "#3a3f48"},
    "simple": {"cloth": "#ffffff", "cloth_shade": "#d6dde7", "pole": "#c98a4b", "line": "#545a64"},
    "professional": {"cloth": "#f9f9f7", "cloth_shade": "#d9dee5", "cloth_light": "#ffffff", "pole": "#975f3c",
                     "line": "#4a4f58"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat pill pole with a big knob and one soft bellied cloth blob, a shade fold in its trough",
        "simple": "a straight card pole with a faceted knob, the cloth cut as three straight panels, the middle one "
                  "in the hard shade tone",
        "professional": "a slim pole with a gloss streak, a cloth at real ratios with an S ripple, shaded troughs "
                        "and a light streak on the crest"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("White flag", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    DRAW[style](r, J, P)
    r.ground(centre=False)
    from src.gallery.visuals import rigs as R
    x0, y0, x1, y1 = R.bounds(R.validate_rig(r.data)[0])
    k = REAL_H / (y1 - y0)
    r.asset(style=style, size_cm={"h": REAL_H, "w": round((x1 - x0) * k)}, **META)
    r.view("side", {})
    r.state("waving", {"prop": {"swap": "plain"}})
    r.state("limp", {"prop": {"swap": "limp"}})
    r.data["description"] = (f"{style.capitalize()} white flag on a wooden pole: {LOOK[style]}. States waving / limp "
                             "(no wind: the cloth hangs down). Sway (default) wavers the cloth about the middle of its hoist and "
                             "rocks the pole a little; a character holds it by the pole (attach to hand_r).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "white_flag"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"white_flag-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
