#!/usr/bin/env python3
"""Gem stone in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the cut stone seen side-on: flat table up, crown, girdle, pavilion down to the culet
  point on y 0) + piece_1-3 (sparkle glints: empty main drawings, drawing "glint" in the sparkle state; the
  built-in ``ripple`` (the items row's motion) swells them one after another, played in that state);
- ``PROPS``: proportions per style (girdle half width, crown / pavilion heights, table share, glint sizes);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states plain / sparkle + colour variants ruby / emerald /
  amethyst.

    python scripts/dev/assets/items/gem_stone.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/gem_stone.py --style simple --save

Styles differ by shape language: rounded = one soft rounded hull, a pale table facet and a shaded lower-right
pavilion facet laid on (no inner lines, no gloss); simple = crisp cut-card poly with straight facets, the
lower-right pavilion facet as the straight-chord shade; professional = real brilliant-cut ratio with a girdle
band, crown and pavilion facets in light / main / shade / deep tones (the renderer edges them), white gloss
streak on the table.

Rig coords: y down, ground at y 0 (the culet point), x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet  # noqa: E402

META = dict(id="gem_stone", name="gem stone", emoji="1F48E", group="objects", subgroup="clothing",
            tags=["gem", "gemstone", "diamond", "jewel", "sapphire", "ruby", "emerald", "treasure", "precious",
                  "sparkle"],
            kind="object", template="object_rigid", drawn="side", main="gem", tier=1,
            aliases=["gem", "diamond", "jewel"])

SKELETON = {"body": (None, 0, "body"), "piece_1": ("body", 2, None), "piece_2": ("body", 2, None),
            "piece_3": ("body", 2, None)}

PROPS = {
    "rounded": {"W": 84, "Hp": 82, "Hc": 44, "t": 0.5, "g": 0,
                "glints": ((-96, -146, 17), (96, -138, 13), (-104, -62, 11))},
    "simple": {"W": 82, "Hp": 84, "Hc": 42, "t": 0.5, "g": 0,
               "glints": ((-94, -144, 16), (94, -136, 12), (-102, -60, 10))},
    "professional": {"W": 80, "Hp": 86, "Hc": 38, "t": 0.5, "g": 4,
                     "glints": ((-92, -140, 15), (92, -132, 11), (-98, -60, 9))},
}


def joints(P):
    gy = -P["Hp"] - P["g"] / 2
    return {"body": (0, round(gy, 2)), **{f"piece_{k}": (x, y) for k, (x, y, _) in enumerate(P["glints"], 1)}}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def outline(P):
    """The stone's corner points: girdle left (top / bottom), table left / right, girdle right, culet."""
    W, Hp, Hc, g = P["W"], P["Hp"], P["Hc"], P["g"]
    T = W * P["t"]
    top = -Hp - g - Hc
    pts = [(-W, -Hp - g), (-T, top), (T, top), (W, -Hp - g)]
    if g:
        pts += [(W, -Hp)]
    pts += [(0, 0)]
    if g:
        pts += [(-W, -Hp)]
    return pts


def sparkle(cx, cy, R, waist):
    """A four-point star glint (long vertical arms, shorter side arms)."""
    pts = []
    for i in range(8):
        a = math.radians(-90 + 45 * i)
        if i % 2 == 0:
            rr = R if i % 4 == 0 else R * 0.72
        else:
            rr = R * waist
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def glints(r, J, P, draw_one):
    for k, (x, y, R) in enumerate(P["glints"], 1):
        part(r, J, f"piece_{k}")
        r.draw("glint")
        draw_one(x, y, R)
        r.draw()


def draw_rounded(r, J, P):
    W, Hp, Hc = P["W"], P["Hp"], P["Hc"]
    T = W * P["t"]
    pts = outline(P)
    win = fillet(pts, [14, 16, 16, 14, 12], 6)
    part(r, J, "body")
    r.poly(even(win, 3), "$gem", smooth=True)
    hull = [(x * 0.985, (y + 63) * 0.985 - 63) for x, y in win]
    top = -Hp - Hc
    table = [(-T + 4, top + 1), (T - 4, top + 1), (T * 0.62, -Hp), (-T * 0.62, -Hp)]
    r.poly(clip(table, hull), "$facet", stroke="none")
    r.poly(clip([(-W, -Hp), (-T * 0.62, -Hp), (0, 0)], hull), "$facet", stroke="none")
    r.poly(clip([(T * 0.62, -Hp), (W, -Hp), (W, -Hp + 2), (0, 0)], hull), "$gem.shade", stroke="none")

    def one(x, y, R):
        r.poly(even(fillet(sparkle(x, y, R, 0.3), 2.5, 4), 1.5), "$glint", smooth=True)
    glints(r, J, P, one)


def draw_simple(r, J, P):
    W, Hp, Hc = P["W"], P["Hp"], P["Hc"]
    T = W * P["t"]
    pts = outline(P)
    hull = fillet(pts, [4, 4, 4, 4, 3], 3)
    part(r, J, "body")
    r.poly(hull, "$gem")
    top = -Hp - Hc
    m = T * 0.55
    r.poly(clip([(-T, top), (T, top), (m, -Hp), (-m, -Hp)], hull), "$facet", stroke="none")
    r.poly(clip([(-W, -Hp), (-m, -Hp), (0, 0)], hull), "$facet", stroke="none")
    r.poly(clip([(m, -Hp), (W, -Hp), (0, 0)], hull), "$gem.shade", stroke="none")
    r.poly(clip([(T, top), (W, -Hp), (m, -Hp)], hull), "$gem.shade", stroke="none")

    def one(x, y, R):
        r.poly(sparkle(x, y, R, 0.26), "$glint")
    glints(r, J, P, one)


def draw_professional(r, J, P):
    W, Hp, Hc, g = P["W"], P["Hp"], P["Hc"], P["g"]
    T = W * P["t"]
    pts = outline(P)
    hull = fillet(pts, [1.5, 1.5, 1.5, 1.5, 1.5, 1, 1.5], 3)
    gt, gb = -Hp - g, -Hp
    top = gt - Hc
    s = W * 0.66
    part(r, J, "body")
    r.poly(hull, "$gem")
    r.poly([(-T, top), (T, top), (0, gt)], "$facet")
    r.poly([(-W, gt), (-T, top), (-s, gt)], "$facet")
    r.poly([(s, gt), (T, top), (W, gt)], "$gem.shade")
    r.poly([(-W, gt), (W, gt), (W, gb), (-W, gb)], "$gem.light")
    r.poly([(-W, gb), (-s, gb), (0, 0)], "$facet")
    r.poly([(s * 0.2, gb), (s, gb), (0, 0)], "$gem.shade")
    r.poly([(s, gb), (W, gb), (0, 0)], "$deep")
    r.ellipse(-T * 0.45, top + Hc * 0.32, 13, 3.2, "#ffffff", rotate=-8, stroke="none")

    def one(x, y, R):
        r.poly(sparkle(x, y, R, 0.22), "$glint")
    glints(r, J, P, one)


COLOURS = {
    "rounded": {"gem": "#3fa9ff", "facet": "#bfe3ff", "glint": "#ffffff", "line": "#0d3a66"},
    "simple": {"gem": "#4aa8f0", "facet": "#bfe3ff", "glint": "#ffffff", "line": "#22608f"},
    "professional": {"gem": "#5ca2d6", "facet": "#a9d3f2", "deep": "#3a7cc4", "glint": "#ffffff",
                     "line": "#22415c"},
}
RUBY = {
    "rounded": {"gem": "#e8443a", "facet": "#ffb3ad", "line": "#5a1410"},
    "simple": {"gem": "#e8443a", "facet": "#ffb3ad", "line": "#8c2a24"},
    "professional": {"gem": "#c94a3f", "facet": "#eba59e", "deep": "#9c3028", "line": "#501d19"},
}
EMERALD = {
    "rounded": {"gem": "#2fbf6a", "facet": "#b4f0c8", "line": "#0e4424"},
    "simple": {"gem": "#3cbf6e", "facet": "#b4f0c8", "line": "#22733f"},
    "professional": {"gem": "#4e9a58", "facet": "#a6d6ad", "deep": "#35723e", "line": "#1f3e23"},
}
AMETHYST = {
    "rounded": {"gem": "#9b6bff", "facet": "#dccbff", "line": "#2e1866"},
    "simple": {"gem": "#9b6bff", "facet": "#dccbff", "line": "#5c3f99"},
    "professional": {"gem": "#7b5ea8", "facet": "#c4b2e0", "deep": "#5a4383", "line": "#312543"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft rounded stone with a pale table and a shaded lower-right facet",
        "simple": "crisp cut-card stone with straight facets and a straight-cut shade",
        "professional": "brilliant cut at real ratio with a girdle band, toned crown and pavilion facets and a "
                        "white gloss on the table"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Gem stone", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm={"h": 1.6, "w": 2.1}, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("plain", {f"piece_{k}": {"swap": "plain"} for k in (1, 2, 3)})
    r.state("sparkle", {f"piece_{k}": {"swap": "glint"} for k in (1, 2, 3)})
    r.variant("colour", "ruby", colours=RUBY[style])
    r.variant("colour", "emerald", colours=EMERALD[style])
    r.variant("colour", "amethyst", colours=AMETHYST[style])
    r.data["description"] = (
        f"{style.capitalize()} cut gem stone seen side-on, table up and the culet point on the ground: "
        f"{LOOK[style]}. States plain / sparkle (three white four-point glints, piece_1-3; ripple, the default "
        "motion, swells them in turn). Colour variants ruby, emerald, amethyst. One piece: float / pulse / shake "
        "move the whole stone. To hold it, attach it to a character's hand_r (point centre).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "gem_stone"),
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
        sheet.save(os.path.join(a.out, f"gem_stone-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
