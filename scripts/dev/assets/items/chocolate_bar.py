#!/usr/bin/env python3
""""chocolate bar" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the chocolate slab, pivot at its centre, base on y 0) and wrapper (the red paper
  sleeve with the torn foil, its own part so a state can swap it), the same in every style;
- ``PROPS``: per style the bar's half width / height, the wrapper line, the corner radii and the real size;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states (open / wrapped) + wrapper colour variants.

    python scripts/dev/assets/items/chocolate_bar.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/chocolate_bar.py --style simple --save

A bar standing on its short end, face on: the top half unwrapped (a grid of chocolate squares), the bottom half
in a red paper sleeve with a cream band, torn silver foil peeking over the sleeve. Rounded = one soft chunky slab
and a soft sleeve, flat; simple = crisp cut-card blocks, a zigzag foil, one straight-chord shade; professional =
real-ratio bar with bevelled squares, thin colour edges, a hard shade and a gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, fillet, soft, spline  # noqa: E402,F401

META = dict(id="chocolate_bar", name="chocolate bar", emoji="1F36B", group="food_drink", subgroup="food-sweet",
            tags=["chocolate", "chocolate bar", "candy", "sweet", "snack", "dessert", "treat"], kind="food",
            template="object_rigid", drawn="side", main="choc", tier=1,
            size_cm={"h": 15, "w": 7.5, "d": 1}, aliases=["chocolate", "candy bar"])

SKELETON = {"body": (None, 0, "body"), "wrapper": ("body", 1, None)}

PROPS = {
    "rounded": {"hw": 44, "h": 160, "wy": 0.56, "rows": 5, "rad": 16, "ww": 4, "foil": 14, "teeth": 4,
                "groove": 5.5},
    "simple": {"hw": 41, "h": 160, "wy": 0.56, "rows": 5, "rad": 5, "ww": 3, "foil": 13, "teeth": 5,
               "groove": 4.5},
    "professional": {"hw": 39, "h": 160, "wy": 0.52, "rows": 5, "rad": 4, "ww": 2.5, "foil": 11, "teeth": 7,
                     "groove": 2.6},
}


def joints(P):
    return {"body": (0, -P["h"] * 0.5), "wrapper": (0, -P["h"] * P["wy"] * 0.5)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def wtop(P):
    return -P["h"] * P["wy"]


def foil_edge(P, amp, sharp=True):
    """Torn foil outline: zigzag top from left to right, down to the wrapper line (closed polygon)."""
    hw, n = P["hw"] - 1, P["teeth"]
    y0 = wtop(P) - P["foil"]
    top = []
    for i in range(2 * n + 1):
        x = -hw + 2 * hw * i / (2 * n)
        top.append((round(x, 2), round(y0 + (0 if i % 2 else amp), 2)))
    top[0] = (top[0][0], y0 + amp * 0.5)
    top[-1] = (top[-1][0], y0 + amp * 0.5)
    return top + [(hw, wtop(P) + 6), (-hw, wtop(P) + 6)]


def squares(P, inset):
    """Square pads of the grid above the wrapper and just under it (the sleeve covers the rest)."""
    hw, h, g = P["hw"], P["h"], P["groove"]
    rh = h / P["rows"]
    out = []
    for row in range(P["rows"]):
        y0, y1 = -h + row * rh, -h + (row + 1) * rh
        for x0, x1 in ((-hw, 0), (0, hw)):
            out.append((x0 + (inset if x0 < 0 else g / 2), y0 + (inset if row == 0 else g / 2),
                        x1 - (inset if x1 > 0 else g / 2), y1 - (inset if row == P["rows"] - 1 else g / 2)))
    return out


def draw_rounded(r, J, P):
    hw, h, ww = P["hw"], P["h"], P["ww"]
    part(r, J, "body")
    r.poly(soft([(-hw, -h), (hw, -h), (hw, 0), (-hw, 0)], P["rad"], 40), "$choc", smooth=True)
    g = P["groove"]
    r.rect(-g / 2, -h + 9, g, h - 18, "$choc.shade", r=g / 2, stroke="none")
    for k in range(1, P["rows"]):
        y = -h + k * h / P["rows"]
        r.rect(-hw + 9, y - g / 2, 2 * hw - 18, g, "$choc.shade", r=g / 2, stroke="none")
    part(r, J, "wrapper")
    wy = wtop(P)
    r.poly(soft(foil_edge(P, 7), 2.5, 36), "$foil", smooth=True)
    sleeve = [(-hw - ww, wy), (hw + ww, wy), (hw + ww, 2), (-hw - ww, 2)]
    r.poly(soft(sleeve, [4, 4, P["rad"], P["rad"]], 36), "$wrap", smooth=True)
    r.rect(-hw - ww + 4, wy + (-wy) * 0.36, 2 * (hw + ww) - 8, (-wy) * 0.28, "$label", r=6, stroke="none")
    r.draw("full")
    full = [(-hw - ww, -h - 2), (hw + ww, -h - 2), (hw + ww, 2), (-hw - ww, 2)]
    r.poly(soft(full, P["rad"] + 2, 40), "$wrap", smooth=True)
    r.rect(-hw - ww + 4, -h * 0.6, 2 * (hw + ww) - 8, h * 0.2, "$label", r=6, stroke="none")
    r.draw()


def chord(r, pts, a, b, fill):
    lit, dark = chord_split(pts, a, b, least=6)
    if dark:
        r.poly(dark, fill, stroke="none")


def draw_simple(r, J, P):
    hw, h, ww = P["hw"], P["h"], P["ww"]
    part(r, J, "body")
    slab = fillet([(-hw, -h), (hw, -h), (hw, 0), (-hw, 0)], P["rad"], 2)
    r.poly(slab, "$choc")
    wy = wtop(P)
    chord(r, slab, (hw * 0.15, wy + 4), (hw + 2, -h * 0.82), "$choc.shade")
    g = P["groove"]
    r.rect(-g / 2, -h + 7, g, h - 14, "$groove", stroke="none")
    for k in range(1, P["rows"]):
        y = -h + k * h / P["rows"]
        r.rect(-hw + 7, y - g / 2, 2 * hw - 14, g, "$groove", stroke="none")
    part(r, J, "wrapper")
    r.poly(foil_edge(P, 8), "$foil")
    sleeve = fillet([(-hw - ww, wy), (hw + ww, wy), (hw + ww, 1.5), (-hw - ww, 1.5)], [1, 1, P["rad"], P["rad"]], 2)
    r.poly(sleeve, "$wrap")
    band = [(-hw - ww + 3, wy * 0.64), (hw + ww - 3, wy * 0.64), (hw + ww - 3, wy * 0.36), (-hw - ww + 3, wy * 0.36)]
    r.poly(band, "$label", stroke="none")
    chord(r, sleeve, (hw * 0.25, 2), (hw + ww + 2, wy * 0.55), "$wrap.shade")
    r.draw("full")
    full = fillet([(-hw - ww, -h - 1.5), (hw + ww, -h - 1.5), (hw + ww, 1.5), (-hw - ww, 1.5)], P["rad"] + 1, 2)
    r.poly(full, "$wrap")
    r.poly([(-hw - ww + 3, -h * 0.6), (hw + ww - 3, -h * 0.6), (hw + ww - 3, -h * 0.4), (-hw - ww + 3, -h * 0.4)],
           "$label", stroke="none")
    chord(r, full, (hw * 0.1, 2), (hw + ww + 2, -h * 0.45), "$wrap.shade")
    r.draw()


def draw_professional(r, J, P):
    hw, h, ww = P["hw"], P["h"], P["ww"]
    part(r, J, "body")
    slab = fillet([(-hw, -h), (hw, -h), (hw, 0), (-hw, 0)], P["rad"], 3)
    r.poly(slab, "$choc.shade")
    wy = wtop(P)
    for x0, y0, x1, y1 in squares(P, 3.2):
        if y0 > wy + 4:
            continue
        r.rect(x0, y0, x1 - x0, y1 - y0, "$choc", r=1.5, stroke="none")
        b = min(3.0, (x1 - x0) * 0.12)
        r.poly([(x0, y0), (x1, y0), (x1 - b, y0 + b), (x0 + b, y0 + b), (x0 + b, y1 - b), (x0, y1)],
               "$choc.light", stroke="none")
    r.rect(-hw * 0.74, -h * 0.955, 3.2, h * 0.1, "#ffffff", r=1.6, stroke="none")
    part(r, J, "wrapper")
    r.poly(foil_edge(P, 5), "$foil")
    r.poly(clip(foil_edge(P, 5), [(hw * 0.35, -h), (hw + 9, -h), (hw + 9, 0), (hw * 0.35, 0)]), "$foil.shade",
           stroke="none")
    sleeve = fillet([(-hw - ww, wy), (hw + ww, wy), (hw + ww, 1), (-hw - ww, 1)], [1, 1, P["rad"], P["rad"]], 3)
    r.poly(sleeve, "$wrap")
    r.poly(clip([(-hw - ww, wy * 0.66), (hw + ww, wy * 0.66), (hw + ww, wy * 0.38), (-hw - ww, wy * 0.38)], sleeve),
           "$label")
    r.poly(clip([(hw * 0.62, wy), (hw + ww + 1, wy), (hw + ww + 1, 2), (hw * 0.62, 2)], sleeve), "$wrap.shade",
           stroke="none")
    r.rect(-hw * 0.78, wy * 0.9, 3.2, -wy * 0.16, "#ffffff", r=1.6, stroke="none")
    r.draw("full")
    full = fillet([(-hw - ww, -h - 1), (hw + ww, -h - 1), (hw + ww, 1), (-hw - ww, 1)], P["rad"] + 1, 3)
    r.poly(full, "$wrap")
    r.poly(clip([(-hw - ww, -h * 0.6), (hw + ww, -h * 0.6), (hw + ww, -h * 0.42), (-hw - ww, -h * 0.42)], full),
           "$label")
    r.poly(clip([(hw * 0.62, -h - 2), (hw + ww + 1, -h - 2), (hw + ww + 1, 2), (hw * 0.62, 2)], full),
           "$wrap.shade", stroke="none")
    r.rect(-hw * 0.78, -h * 0.94, 3.2, h * 0.22, "#ffffff", r=1.6, stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"choc": "#a8622f", "wrap": "#e8443a", "label": "#fff3dc", "foil": "#b8c4d2", "line": "#4a2410"},
    "simple": {"choc": "#ad6532", "groove": "#7d4520", "wrap": "#e8443a", "label": "#fff3dc", "foil": "#b8c4d2", "line": "#6b3c1a"},
    "professional": {"choc": "#975f3c", "wrap": "#c94a3f", "label": "#f8efdc", "foil": "#c4cad1",
                     "line": "#3c2618"},
}
WRAP = {
    "blue": {"rounded": "#3d8bff", "simple": "#3d8bff", "professional": "#3a7cc4"},
    "purple": {"rounded": "#9b6bff", "simple": "#9b6bff", "professional": "#7b5ea8"},
    "gold": {"rounded": "#f0b040", "simple": "#ffd23f", "professional": "#e2b843"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft chunky slab with round grooves and a soft red sleeve",
        "simple": "a crisp cut-card bar with a zigzag foil and a straight-chord shade",
        "professional": "a real-ratio bar with bevelled squares, a banded sleeve and gloss streaks"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Chocolate bar", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("open", {"wrapper": {"swap": "plain"}})
    r.state("wrapped", {"wrapper": {"swap": "full"}})
    for name, cols in WRAP.items():
        r.variant("colour", name, colours={"wrap": cols[style]})
    r.data["description"] = (f"{style.capitalize()} chocolate bar standing on end, top half unwrapped to a grid of "
                             f"squares, torn silver foil over a red paper sleeve: {LOOK[style]}; states open / "
                             f"wrapped, wrapper colours red / blue / purple / gold.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "chocolate_bar"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"chocolate_bar-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
