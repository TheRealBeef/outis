#!/usr/bin/env python3
"""Glass of milk in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making
assets prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style). A clear tumbler seen from
the side and a touch from above: the rim ellipse and the inside show, creamy milk most of the way up, the
thick glass base under it.

- ``SKELETON``: body (root: the glass, standing on y 0) + milk (the milk column, pivot at the bottom of the inside:
  a fill-level state squashes it there) + surface (the milk top, slides with the level) + glare (the front gloss);
- ``PROPS``: proportions per style (height, rim / base half widths, wall, base thickness, rim depth, fill level);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states (full / half).

    python scripts/dev/assets/items/glass_of_milk.py                        # every style: check sheets
    python scripts/dev/assets/items/glass_of_milk.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the glass. Light from the top left: shade on the lower right.
Default motion: pulse (food).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, band, chord_split, even, fillet, soft, in_px  # noqa: E402

META = dict(id="glass_of_milk", name="glass of milk", emoji="1F95B", group="food_drink", subgroup="drink", tier=1,
            tags=["milk", "glass", "drink", "dairy", "breakfast", "beverage", "white"], kind="food",
            template="object_rigid", drawn="side", main="milk", aliases=["milk", "glass of milk", "cup of milk"])
SIZE = {"h": 14, "w": 8}

SKELETON = {"body": (None, 0), "milk": ("body", 1), "surface": ("body", 2), "glare": ("body", 3)}

PROPS = {
    "rounded": {"H": 128, "T": 47, "B": 40, "wall": 7, "base": 16, "rim": 11, "fill": 0.8, "half": 0.45},
    "simple": {"H": 138, "T": 43, "B": 36, "wall": 6, "base": 13, "rim": 8, "fill": 0.8, "half": 0.45},
    "professional": {"H": 150, "T": 39, "B": 33, "wall": 4, "base": 12, "rim": 7, "fill": 0.82, "half": 0.45},
}


def fill_y(P, share):
    """The milk top's y at a level (share of the inside height, base top .. rim)."""
    return -P["base"] - (P["H"] - P["base"]) * share


def joints(P):
    return {"body": (0, -P["H"] / 2), "milk": (0, -P["base"]), "surface": (0, round(fill_y(P, P["fill"]), 2)),
            "glare": (0, -P["H"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std={"body": "body"}.get(pid), z=z)


def wall_x(P, y):
    """Outer wall half width at height y (y < 0): straight taper from the foot to the rim."""
    return P["B"] + (P["T"] - P["B"]) * (-y / P["H"])


def inner_x(P, y):
    return wall_x(P, y) - P["wall"]


def glass_pts(P):
    return band([(-P["H"], P["T"]), (0, P["B"])])


def milk_pts(P, n=6):
    """The milk column: from the fill line down the inner walls to the base top."""
    top, bot = fill_y(P, P["fill"]), -P["base"]
    prof = [(top + (bot - top) * j / n, inner_x(P, top + (bot - top) * j / n)) for j in range(n + 1)]
    return band(prof)


def facet_oval(cx, cy, rx, ry, n=8):
    """An ellipse as n flat facets (simple's round things), flat ends left and right."""
    return [(round(cx - rx * math.cos(math.tau * j / n), 2), round(cy - ry * math.sin(math.tau * j / n), 2))
            for j in range(n)]


def draw_rounded(r, J, P):
    H, T, rim, wall = P["H"], P["T"], P["rim"], P["wall"]
    part(r, J, "body")
    r.poly(soft(fillet(glass_pts(P), [5, 5, 16, 16]), 1, 40), "$glass", smooth=True)
    r.ellipse(0, -H, T, rim, "$glass")
    r.ellipse(0, -H, T - wall, rim - 3.5, "$glass.shade", stroke="none")
    part(r, J, "milk")
    top, bot = fill_y(P, P["fill"]), -P["base"]
    r.poly(soft(fillet(milk_pts(P), [0, 0, 0, 0, 0, 0, 10, 10, 0, 0, 0, 0, 0, 0]), 1, 36), "$milk", smooth=True,
           stroke="none")
    xr = inner_x(P, top)
    band_pts = [(xr * 0.62, top + 4), (xr - 1, top), (inner_x(P, bot) - 1, bot - 9), (inner_x(P, bot) - 10, bot),
                (inner_x(P, bot) * 0.66, bot)]
    r.poly(soft(band_pts, 6, 24), "$milk.shade", smooth=True, stroke="none")
    part(r, J, "surface")
    r.ellipse(0, round(top, 2), round(inner_x(P, top), 2), rim - 3.5, "$cream", stroke="none")
    part(r, J, "glare")


def draw_simple(r, J, P):
    H, T, rim, wall = P["H"], P["T"], P["rim"], P["wall"]
    part(r, J, "body")
    r.poly(fillet(glass_pts(P), [2, 2, 5, 5]), "$glass")
    r.poly(facet_oval(0, -H, T, rim), "$glass")
    r.poly(facet_oval(0, -H, T - wall, rim - 3), "$glass.shade", stroke="none")
    part(r, J, "milk")
    top, bot = fill_y(P, P["fill"]), -P["base"]
    col = fillet(milk_pts(P, 2), [0, 0, 4, 4, 0, 0])
    lit, dark = chord_split(col, (inner_x(P, bot) * 0.1, bot + 1), (inner_x(P, top) + 1, top + (bot - top) * 0.3),
                            least=6)
    r.poly(lit, "$milk", stroke="none")
    if dark:
        r.poly(dark, "$milk.shade", stroke="none")
    part(r, J, "surface")
    r.poly(facet_oval(0, round(top, 2), round(inner_x(P, top), 2), rim - 3), "$cream", stroke="none")
    part(r, J, "glare")


def draw_professional(r, J, P):
    H, T, rim, wall = P["H"], P["T"], P["rim"], P["wall"]
    part(r, J, "body")
    r.poly(fillet(glass_pts(P), [1.5, 1.5, 4, 4]), "$glass")
    r.ellipse(0, -H, T, rim, "$glass")
    r.ellipse(0, -H, T - wall, rim - 2, "$glass.shade")
    part(r, J, "milk")
    top, bot = fill_y(P, P["fill"]), -P["base"]
    r.poly(fillet(milk_pts(P, 2), [0, 0, 3, 3, 0, 0]), "$milk")
    xt, xb = inner_x(P, top), inner_x(P, bot)
    r.poly([(xt * 0.62, top), (xt, top), (xb, bot + 3), (xb - 3, bot), (xb * 0.62, bot)], "$milk.shade",
           stroke="none")
    part(r, J, "surface")
    r.ellipse(0, round(top, 2), round(inner_x(P, top), 2), rim - 2, "$cream", stroke="none")
    part(r, J, "glare")
    gx, gy, gl = -T * 0.66, -H + rim + 5, H * 0.5
    r.poly(even([(gx, gy), (gx + 5, gy + 1), (gx + 3.4, gy + gl), (gx + 1.2, gy + gl)], 4), "#ffffff",
           smooth=True, stroke="none")


COLOURS = {
    "rounded": {"glass": "#cfe9ff", "milk": "#fffaf0", "cream": "#ffffff", "line": "#22384f"},
    "simple": {"glass": "#cfe7fa", "milk": "#f8efdc", "cream": "#fff7e6", "line": "#3f5d7a"},
    "professional": {"glass": "#d6e8f5", "milk": "#f4efe3", "cream": "#fbf8f1", "line": "#34485c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky soft pale-blue tumbler with a fat round rim, creamy milk with a soft shade band",
        "simple": "a straight-sided pale-blue tumbler with a faceted rim, milk cut by one straight-chord shade",
        "professional": "a tall thin-walled tumbler with a thick base, cream milk with a shade strip and a white "
                        "gloss streak"}


def states(r, P):
    k = P["half"] / P["fill"]
    full_y, half_y = fill_y(P, P["fill"]), fill_y(P, P["half"])
    sx = inner_x(P, half_y) / inner_x(P, full_y)
    r.state("full", {"milk": {"scale_y": 1.0}, "surface": {"y": 0, "scale_x": 1.0}})
    r.state("half", {"milk": {"scale_y": round(k, 3)},
                     "surface": {"y": in_px(round(half_y - full_y, 2)), "scale_x": round(sx, 3)}})


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Glass of milk", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.data["merge_outline"] = ["milk", "surface", "glare"]
    r.view("side", {})
    states(r, P)
    r.data["description"] = (f"{style.capitalize()} glass of milk, side view: {LOOK[style]}; the glass (body) "
                             "stands on the ground, the milk column and its surface sit inside; states full / half "
                             "(the level drops); default motion pulse.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "glass_of_milk"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"glass_of_milk-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
