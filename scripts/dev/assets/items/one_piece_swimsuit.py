#!/usr/bin/env python3
"""One-piece swimsuit in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the whole suit laid flat, face-on, its lowest edge on y 0) + wear (drawing-less: the
  shoulder line, where the straps hang on a wearer's chest), the same in every style; one rigid piece;
- ``PROPS``: proportions per style (straps, necklines, underarm, waist, hip, leg openings, stripes);
- ``draw_<style>(r, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + colour variants.

    python scripts/dev/assets/items/one_piece_swimsuit.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/one_piece_swimsuit.py --style simple --save

The suit: two shoulder straps, a scoop neckline with the inside of the lower back in the shade tone, a shaped waist
with two cream stripes and round leg openings cut up to the hips. Styles differ by shape language: rounded = one
soft chunky hull with wide straps, flat, only the inside of the back shaded; simple = straight cuts for the
neckline and the leg openings and one hard chord shade; professional = a real-ratio contour with slim straps, a hard
shade side, elastic edges at the legs and a light streak.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, even, fillet, shade_split, soft, split_pieces  # noqa: E402

META = dict(id="one_piece_swimsuit", name="one-piece swimsuit", emoji="1FA71", group="objects", subgroup="clothing",
            tags=["one-piece swimsuit", "swimsuit", "bathing suit", "swimwear", "swimming", "beach", "pool", "clothing",
                  "clothes", "wearable"],
            kind="object", template="object_rigid", drawn="front", main="suit", tier=2)
REAL_H = 68

# part id: (parent, z, std)
SKELETON = {"body": (None, 0, "body"), "wear": ("body", 1, None)}

# H height; si / so strap inner / outer half width; db / df back / front neckline depth; bw, ay underarm; ww, wy
# waist; hw, hy hip corner; gw gusset half width; stripes (top, bottom) pairs above the ground
PROPS = {
    "rounded": {"H": 146, "si": 19, "so": 34, "db": 27, "df": 50, "bw": 42, "ay": 92, "ww": 36, "wy": 64, "hw": 45,
                "hy": 36, "gw": 13, "stripes": [(76, 67), (58, 49)]},
    "simple": {"H": 148, "si": 18, "so": 29, "db": 25, "df": 46, "bw": 38, "ay": 98, "ww": 31, "wy": 66, "hw": 41,
               "hy": 34, "gw": 11, "stripes": [(77, 69), (61, 53)]},
    "professional": {"H": 152, "si": 18, "so": 25.5, "db": 28, "df": 47, "bw": 35, "ay": 104, "ww": 28.5, "wy": 70,
                     "hw": 38.5, "hy": 34, "gw": 9, "stripes": [(80, 74), (68, 62)]},
}


def joints(P):
    return {"body": (0.0, 0.0), "wear": (0.0, -P["H"] + 4)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def bez(a, b, c, d, n=10):
    """Points of the cubic curve a -> d (controls b, c), both ends included."""
    out = []
    for i in range(n + 1):
        t = i / n
        k = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)
        out.append(tuple(round(sum(w * p[j] for w, p in zip(k, (a, b, c, d))), 2) for j in (0, 1)))
    return out


def mirror(right):
    """A symmetric outline from its right half (top centre -> bottom centre): the left half mirrored back up."""
    return [tuple(p) for p in right] + [(-x, y) for x, y in reversed(right) if abs(x) > 0.01]


def neck(P, depth, n=8):
    """Right half of a scoop neckline ``depth`` px deep: centre -> strap's inner top corner."""
    H, si = P["H"], P["si"]
    y = -H + depth
    return bez((0, y), (si * 0.72, y), (si, y - depth * 0.35), (si, -H), n)


def curved_half(P):
    """Right half of the whole outline in soft curves (rounded, professional)."""
    H, so, bw, ay, ww, wy, hw, hy, gw = (P[k] for k in ("H", "so", "bw", "ay", "ww", "wy", "hw", "hy", "gw"))
    pts = neck(P, P["db"])
    pts += bez((so, -H), (so, -ay - (H - ay) * 0.45), (so + 1, -ay - 7), (bw, -ay))
    pts += bez((bw, -ay), (bw, -ay + 12), (ww, -wy - 12), (ww, -wy), 8)[1:]
    pts += bez((ww, -wy), (ww, -wy + 12), (hw, -hy - 14), (hw, -hy), 8)[1:]
    pts += bez((hw, -hy), (hw * 0.62, -hy + 2), (gw + 1, -hy * 0.5), (gw, 0))[1:]
    return pts + [(0, 0)]


def cut_half(P):
    """Right half of the outline in straight cuts (simple)."""
    H, si, so, db, bw, ay, ww, wy, hw, hy, gw = (P[k] for k in ("H", "si", "so", "db", "bw", "ay", "ww", "wy", "hw",
                                                                "hy", "gw"))
    return [(0, -H + db), (si * 0.55, -H + db), (si, -H + db * 0.45), (si, -H), (so, -H), (so + 1, -ay - 14), (bw, -ay),
            (ww, -wy), (hw, -hy), (hw * 0.55, -hy * 0.74), (gw, 0), (0, 0)]


def half_width(hull, y):
    """The hull's half width at height y (its widest crossing)."""
    xs = [a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1])
          for a, b in zip(hull, hull[1:] + hull[:1]) if (a[1] - y) * (b[1] - y) <= 0 and a[1] != b[1]]
    return max(xs)


def stripes(r, P, hull, shade_from=None, **kw):
    """The cream stripes across the waist, cut out of the hull; the part right of ``shade_from`` (a chord a, b)
    in the shade tone."""
    for top, low in P["stripes"]:
        win = [(-90, -top), (90, -top), (90, -low), (-90, -low)]
        for pc in split_pieces(clip(hull, win)):
            r.poly([list(p) for p in pc], "$trim", stroke="none")
            if shade_from:
                dark = shade_split(pc, *shade_from, least=3)[1]
                if dark:
                    r.poly([list(p) for p in dark], "$trim.shade", stroke="none")


def inside_back(P, back, front):
    """The inside of the lower back: between the back neckline and the deeper front one."""
    up = [(-x, y) for x, y in reversed(back)] + list(back[1:])
    down = list(reversed(front)) + [(-x, y) for x, y in front[1:]]
    return up + down[1:-1]


def side_shade(P, hull, w0, w1, y0, y1, n=12):
    """A band down the right side, following the contour: w0 px wide at the top, w1 at the bottom."""
    ys = [y0 + (y1 - y0) * i / n for i in range(n + 1)]
    out = [(half_width(hull, y), y) for y in ys]
    return out + [(x - (w0 + (w1 - w0) * i / n), y) for i, (x, y) in reversed(list(enumerate(out)))]


def draw_rounded(r, P):
    J = joints(P)
    part(r, J, "body")
    hull = even(fillet(mirror(curved_half(P)), 6, 4), 5)
    r.poly(hull, "$suit", smooth=True)
    r.poly(soft(inside_back(P, neck(P, P["db"]), neck(P, P["df"])), 1.5, count=40), "$suit.shade", smooth=True,
           stroke="none")
    stripes(r, P, hull)
    part(r, J, "wear")


def draw_simple(r, P):
    J = joints(P)
    part(r, J, "body")
    hull = fillet(mirror(cut_half(P)), 2.5, 3)
    r.poly(hull, "$suit")
    chord = ((-4, 4), (P["bw"] + 2, -P["ay"] - 14))
    dark = shade_split(hull, *chord, least=6)[1]
    for pc in split_pieces(dark):
        r.poly([list(p) for p in pc], "$suit.shade", stroke="none")
    H, si, db, df = (P[k] for k in ("H", "si", "db", "df"))
    back = [(0, -H + db), (si * 0.55, -H + db), (si, -H + db * 0.45)]
    front = [(0, -H + df), (si * 0.6, -H + df), (si, -H + db * 0.45)]
    r.poly(inside_back(P, back, front), "$suit.shade", stroke="none")
    stripes(r, P, hull, chord)
    part(r, J, "wear")


def draw_professional(r, P):
    J = joints(P)
    part(r, J, "body")
    hull = even(fillet(mirror(curved_half(P)), 1.5, 3), 2.5)
    r.poly(hull, "$suit", smooth=True)
    r.poly(inside_back(P, neck(P, P["db"], 12), neck(P, P["df"], 12)), "$suit.shade")
    w0, w1, y0, y1 = 4, 8, -P["ay"] + 1, -P["hy"] - 1
    r.poly(side_shade(P, hull, w0, w1, y0, y1), "$suit.shade", stroke="none")
    stripes(r, P, hull)
    for top, low in P["stripes"]:
        a, b = (w0 + (w1 - w0) * (-y - y0) / (y1 - y0) for y in (top, low))
        r.poly(side_shade(P, hull, a, b, -top, -low, n=3), "$trim.shade", stroke="none")
    # elastic edge along each leg opening
    hw, hy, gw = P["hw"], P["hy"], P["gw"]
    leg = bez((hw, -hy), (hw * 0.62, -hy + 2), (gw + 1, -hy * 0.5), (gw, 0))
    inner = bez((hw - 1, -hy - 4), (hw * 0.58, -hy - 2), (gw - 3, -hy * 0.55), (gw - 3.5, 0))
    for s in (1, -1):
        r.poly([(s * x, y) for x, y in leg + inner[::-1]], "$suit.shade", stroke="none")
    bw, ay, ww, wy = P["bw"], P["ay"], P["ww"], P["wy"]
    r.poly(soft([(-bw + 6, -ay + 2), (-bw + 9.5, -ay + 1), (-ww + 8, -wy - 13), (-ww + 5, -wy - 13)], 1.5, count=16),
           "$suit.light", smooth=True, stroke="none")
    part(r, J, "wear")


COLOURS = {
    "rounded": {"suit": "#e8443a", "trim": "#fff3dc", "line": "#5a1410"},
    "simple": {"suit": "#e8443a", "trim": "#fff3dc", "line": "#8b2822"},
    "professional": {"suit": "#c94a3f", "trim": "#f8efdc", "line": "#50201b"},
}
VARIANTS = {
    "blue": {"rounded": {"suit": "#3d8bff", "line": "#143468"}, "simple": {"suit": "#3d8bff", "line": "#1f4f99"},
             "professional": {"suit": "#3a7cc4", "line": "#1d4a7c"}},
    "green": {"rounded": {"suit": "#5cc46a", "line": "#1f4a24"}, "simple": {"suit": "#5cc46a", "line": "#2f7a3b"},
              "professional": {"suit": "#4e9a58", "line": "#1f3e23"}},
    "purple": {"rounded": {"suit": "#9b6bff", "line": "#3a2468"}, "simple": {"suit": "#9b6bff", "line": "#5a3a9e"},
               "professional": {"suit": "#7b5ea8", "line": "#4a3470"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FIT = {"rounded": 0.95, "simple": 0.9, "professional": 0.9}
# where on the drawing the chest top lands (share of its height below the strap tops; negative = straps hang lower,
# clear of a big head's chin)
HANG = {"rounded": -0.12, "simple": 0.0, "professional": -0.02}


def build(style: str) -> Rig:
    """One style of the swimsuit: the shared skeleton and metadata, that style's drawing, colour variants."""
    r = Rig("One-piece swimsuit", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, PROPS[style])
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": 38, "d": 1}, **META)
    r.view("front", {})
    for name, by_style in VARIANTS.items():
        r.variant("colour", name, colours=by_style[style])
    r.wear("spine", "top", fit=FIT[style], spot=(0.0, y0 + HANG[style] * (y1 - y0)))
    r.data["description"] = (
        f"{style.capitalize()} one-piece swimsuit laid flat, face-on: two shoulder straps, a scoop neckline, a shaped "
        "waist with two cream stripes and round leg openings; red, with blue, green and purple colour variants. One "
        "rigid piece (float / shake move it). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2",
                                                  "one_piece_swimsuit"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"one_piece_swimsuit-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
