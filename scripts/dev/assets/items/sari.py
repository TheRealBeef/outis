#!/usr/bin/env python3
"""Sari in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the wrapped skirt with its front pleats and the drape rising across the chest to one
  shoulder, one cloth) + blouse (the short-sleeved choli behind the drape) + prop (std prop: the loose end hanging
  behind that shoulder, pivot at the shoulder) + wear (drawing-less: the shoulder line), the same in every style;
- ``PROPS``: proportions per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + colour variants.

    python scripts/dev/assets/items/sari.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/sari.py --style simple --save

Drawn face-on (template view "side" = the face it is known by), draped as worn: over the wearer's left shoulder
(the viewer's right). Default motion sway (items row): the loose end swings from the shoulder.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, even, fillet, shade_split, soft, split_pieces, spline  # noqa: E402

META = dict(id="sari", name="sari", emoji="1F97B", group="objects", subgroup="clothing",
            tags=["sari", "saree", "clothing", "clothes", "dress", "drape", "traditional", "wear", "wearable"],
            kind="object", template="object_rigid", drawn="side", main="sari", tier=2)
REAL_H = 142

# part id: (parent, z, std)
SKELETON = {"body": (None, 0, "body"), "blouse": ("body", -1, None), "prop": ("body", -2, "prop"),
            "wear": ("body", 1, None)}

# H shoulder height; ni / no neck inner and shoulder outer x; nd neckline depth; bw / ay bust half width and armpit
# height; ww / wy waist; hw / hy hips; fw hem half width; sx / sy sleeve end (outer x, height); tx / ty the loose
# end's outer x and its hem height; bd border width
PROPS = {
    "rounded": {"H": 150, "ni": 13, "no": 30, "nd": 17, "bw": 32, "ay": 112, "ww": 30, "wy": 86, "hw": 38, "hy": 62,
                "fw": 43, "sx": 50, "sy": 111, "tx": 68, "ty": 24, "bd": 8, "lift": 9},
    "simple": {"H": 152, "ni": 12, "no": 28, "nd": 16, "bw": 28, "ay": 116, "ww": 25, "wy": 90, "hw": 34, "hy": 66,
               "fw": 39, "sx": 45, "sy": 116, "tx": 62, "ty": 26, "bd": 7, "lift": 3},
    "professional": {"H": 160, "ni": 10, "no": 22, "nd": 15, "bw": 22, "ay": 130, "ww": 18, "wy": 102, "hw": 26,
                     "hy": 80, "fw": 33, "sx": 33, "sy": 124, "tx": 48, "ty": 30, "bd": 4.5, "lift": -2},
}


def joints(P):
    return {"body": (0.0, 0.0), "blouse": (0.0, -float(P["wy"])), "prop": ((P["ni"] + P["no"]) / 2, -P["H"] + 6.0),
            "wear": (0.0, -P["H"] - P["lift"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def lay(r, mark, hull, fill):
    """A convex marking cut to its hull, one polygon per piece."""
    for pc in split_pieces(clip(hull, mark)):
        if len(pc) > 2:
            r.poly([list(p) for p in pc], fill, stroke="none")


def drape_edge(P):
    """The drape's top edge, from the waist (viewer's left) up to the neck side of the shoulder."""
    ni, H, ww, wy = P["ni"], P["H"], P["ww"], P["wy"]
    return [(-ww, -wy), (-ww * 0.25, -wy - (H - wy) * 0.27), (ni * 0.45, -wy - (H - wy) * 0.62), (ni, -H)]


def cloth(P):
    """Skirt and drape as one outline: up the top edge, over the shoulder, down the side to the hem and back."""
    H, no, bw, ay, ww, wy, hw, hy, fw = (P[k] for k in ("H", "no", "bw", "ay", "ww", "wy", "hw", "hy", "fw"))
    return [list(p) for p in drape_edge(P)] + [[no, -H + 3], [bw, -ay], [ww, -wy], [hw, -hy], [fw, 0], [-fw, 0],
                                               [-hw, -hy]]


def blouse(P):
    """The choli: scoop neck, short sleeves, its lower edge under the drape."""
    H, ni, no, nd, bw, ay, ww, wy, sx, sy = (P[k] for k in ("H", "ni", "no", "nd", "bw", "ay", "ww", "wy", "sx",
                                                              "sy"))
    right = [[ni * 0.62, -H + nd * 0.8], [ni, -H], [no, -H + 3], [sx, -sy - 6], [sx - 7, -sy + 5], [bw, -ay],
             [ww - 1, -wy + 5]]
    return right + [[-x, y] for x, y in reversed(right)]


def tail(P):
    """The loose end behind the shoulder: falls past the sleeve to about the knee."""
    H, ni, no, tx, ty = (P[k] for k in ("H", "ni", "no", "tx", "ty"))
    return [[ni + 3, -H + 3], [no, -H + 4], [tx - 14, -H * 0.72], [tx - 8, -H * 0.45], [tx, -ty - 5], [ni - 9, -ty + 8]]


def tail_band(P, up, d):
    """A gold band across the loose end, ``up`` px above its slanted hem."""
    ni, tx, ty = P["ni"], P["tx"], P["ty"]
    a, b = (ni - 14, -ty + 9.5 - up), (tx + 10, -ty - 7.5 - up)
    return [[a[0], a[1] - d], [b[0], b[1] - d], [b[0], b[1]], [a[0], a[1]]]


def edge_band(P, d, inset=0.0):
    """A strip ``d`` wide along the drape's top edge, inside the cloth."""
    e = spline([(x, y) for x, y in drape_edge(P)], per=6, closed=False)
    out = []
    for i, (x, y) in enumerate(e):
        a, b = e[max(0, i - 1)], e[min(len(e) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = (dx * dx + dy * dy) ** 0.5 or 1.0
        out.append(((x, y), (-dy / n, dx / n)))
    lo = -P["H"] + 3 + inset
    near = [[x + nx * inset, y + ny * inset] for (x, y), (nx, ny) in out]
    far = [[x + nx * (inset + d), y + ny * (inset + d)] for (x, y), (nx, ny) in out]
    return [[x, max(y, lo)] for x, y in near + far[::-1]]


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def pleat(xt, xb, wt, wb, yt, yb):
    """One front pleat's shade: narrow at the waist, wider at the hem."""
    return [[xt - wt, yt], [xt + wt, yt], [xb + wb, yb], [xb - wb, yb]]


def draw_rounded(r, J, P):
    bd, fw, wy, ty, tx = P["bd"], P["fw"], P["wy"], P["ty"], P["tx"]
    part(r, J, "body")
    hull = soft(cloth(P), [6, 0, 0, 6, 8, 12, 14, 16, 12, 12, 16], count=84)
    r.poly(hull, "$sari", smooth=True)
    for xt, xb in ((-9, -14), (6, 7)):
        lay(r, soft(pleat(xt, xb, 2, 3.4, -wy + 16, -bd - 8), 2, count=20), hull, "$sari.shade")
    lay(r, box(-fw - 5, -bd - 5, fw + 5, -5), hull, "$border")
    r.poly(edge_band(P, bd, 2), "$border", stroke="none")
    part(r, J, "blouse")
    r.poly(soft(blouse(P), [8, 5, 10, 7, 7, 4, 4] + [4, 4, 7, 7, 10, 5, 8], count=84), "$blouse", smooth=True)
    part(r, J, "prop")
    t = soft(tail(P), [4, 8, 16, 14, 9, 6], count=60)
    r.poly(t, "$sari.shade", smooth=True)
    lay(r, tail_band(P, 6, bd * 1.5), t, "$border")
    part(r, J, "wear")


def draw_simple(r, J, P):
    bd, fw, wy, ty, tx, H = P["bd"], P["fw"], P["wy"], P["ty"], P["tx"], P["H"]
    part(r, J, "body")
    pts = cloth(P)
    pts = [pts[0], pts[3]] + pts[4:]
    hull = [list(p) for p in fillet(pts, [2, 2, 3, 3, 3, 3, 3, 3, 3], 3)]
    r.poly(hull, "$sari")
    dark = shade_split(hull, (fw * 0.35, 2), (P["bw"] + 2, -H * 0.62), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$sari.shade", stroke="none")
    for xt, xb in ((-9, -16), (1, -1)):
        lay(r, pleat(xt, xb, 1.2, 3, -wy + 14, -bd - 4), hull, "$sari.shade")
    lay(r, box(-fw - 5, -bd - 4, fw + 5, -4), hull, "$border")
    a, b = pts[0], pts[1]
    n = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
    nx, ny = -(b[1] - a[1]) / n, (b[0] - a[0]) / n
    lay(r, [[a[0], a[1]], [b[0], b[1]], [b[0] + nx * bd, b[1] + ny * bd], [a[0] + nx * bd, a[1] + ny * bd]], hull,
        "$border")
    part(r, J, "blouse")
    bl = [list(p) for p in fillet(blouse(P), 2, 3)]
    r.poly(bl, "$blouse")
    part(r, J, "prop")
    raw = tail(P)
    t = [list(p) for p in fillet([raw[0], raw[1], raw[2], raw[4], raw[5]], 3, 3)]
    r.poly(t, "$sari")  # lit: the skirt's chord shade beside it keeps the two apart
    lay(r, tail_band(P, 5, bd * 1.6), t, "$border")
    part(r, J, "wear")


def draw_professional(r, J, P):
    H, bd, fw, wy, ty, tx, bw, ay, ww, hw, hy, no, ni = (P[k] for k in ("H", "bd", "fw", "wy", "ty", "tx", "bw", "ay",
                                                                       "ww", "hw", "hy", "no", "ni"))
    part(r, J, "body")
    pts = cloth(P)
    # the pleats' hem: shallow scallops across the middle
    hem = [[fw, -1], [fw * 0.55, 0], [fw * 0.4, -2.4], [fw * 0.22, 0], [fw * 0.05, -2.4], [-fw * 0.12, 0],
           [-fw * 0.29, -2.4], [-fw * 0.46, 0], [-fw, -1]]
    top = [list(p) for p in spline([tuple(p) for p in pts[:4]], per=5, closed=False)]
    side = [list(p) for p in spline([(no, -H + 3), (bw, -ay), (ww, -wy), (hw, -hy), (fw - 1, -30)], per=5, closed=False)]
    back = [list(p) for p in spline([(-fw + 1, -30), (-hw, -hy), (-ww, -wy)], per=5, closed=False)][:-1]
    hull = [list(p) for p in even(top + side + hem + back, 2.5)]
    r.poly(hull, "$sari", smooth=True)
    down = [p for p in side if p[1] > -H + 8]
    r.poly([[x - 0.4, y] for x, y in down] + [[fw - 1, -2], [fw * 0.7, -2]]
           + [[x - 4 - 4 * (1 + y / H), y] for x, y in reversed(down)], "$sari.shade", stroke="none")
    for xt, xb in ((-5, -fw * 0.29), (-1, fw * 0.05), (3, fw * 0.4)):
        lay(r, pleat(xt, xb, 0.5, 2, -wy + 14, -2), hull, "$sari.shade")
    # folds of the drape, fanning from the shoulder to the hip
    for k, (x, y) in enumerate(((ww * 0.2, -wy + 2), (ww * 0.75, -wy - 2))):
        xs = ni + 5 + 4 * k
        lay(r, [[xs - 0.5, -H + 6], [xs + 0.5, -H + 6], [x + 1.6, y], [x - 1.6, y]], hull, "$sari.shade")
    lay(r, soft([[-hw + 5, -hy + 2], [-hw + 8, -hy], [-fw + 10, -30], [-fw + 6, -28]], 1.5, count=16), hull,
        "$sari.light")
    lay(r, box(-fw - 5, -bd - 4, fw + 5, -4), hull, "$border")
    r.poly(edge_band(P, bd, 0), "$border", stroke="none")
    part(r, J, "blouse")
    bl = [list(p) for p in even(fillet(blouse(P), [5, 2, 4, 2, 2, 2, 1, 1, 2, 2, 2, 4, 2, 5], 4), 2)]
    r.poly(bl, "$blouse", smooth=True)
    sx, sy = P["sx"], P["sy"]
    for s in (-1, 1):
        lay(r, [[s * (sx + 3), -sy - 9.5], [s * (sx - 9), -sy + 3], [s * (sx - 5), -sy + 9], [s * (sx + 6), -sy - 5]],
            bl, "$border")
    part(r, J, "prop")
    raw = tail(P)
    out = [list(p) for p in spline([tuple(p) for p in raw[1:5]], per=6, closed=False)]
    t = [list(p) for p in even([raw[0]] + out + [raw[5]], 2.5)]
    r.poly(t, "$sari.shade", smooth=True)
    lay(r, tail_band(P, 3, bd * 2.2), t, "$border")
    lay(r, tail_band(P, 5 + bd * 2.2, 2.4), t, "$border")
    part(r, J, "wear")


COLOURS = {
    "rounded": {"sari": "#ff4f93", "border": "#ffd23f", "blouse": "#9b6bff", "line": "#6b1238"},
    "simple": {"sari": "#f2508f", "border": "#ffd23f", "blouse": "#9b6bff", "line": "#99245a"},
    "professional": {"sari": "#c9507f", "border": "#e2b843", "blouse": "#7b5ea8", "line": "#521c33"},
}
VARIANTS = {
    "red": {"rounded": {"sari": "#e8443a", "blouse": "#5cc46a", "line": "#5a1410"},
            "simple": {"sari": "#e8443a", "blouse": "#5cc46a", "line": "#8b2822"},
            "professional": {"sari": "#c94a3f", "blouse": "#4e9a58", "line": "#50201b"}},
    "green": {"rounded": {"sari": "#3fb878", "blouse": "#e8443a", "line": "#124a30"},
              "simple": {"sari": "#3fb878", "blouse": "#e8443a", "line": "#1f6b45"},
              "professional": {"sari": "#3f9470", "blouse": "#c94a3f", "line": "#1a3d2e"}},
    "blue": {"rounded": {"sari": "#3d8bff", "blouse": "#ff7a2e", "line": "#143468"},
             "simple": {"sari": "#3d8bff", "blouse": "#ff9a2e", "line": "#1f4f99"},
             "professional": {"sari": "#3a7cc4", "blouse": "#d9843a", "line": "#17324f"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FIT = {"rounded": 1.95, "simple": 1.75, "professional": 1.5}


def build(style: str) -> Rig:
    """One style of the sari: the shared skeleton and metadata, that style's drawing, colour variants."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Sari", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0))}, **META)
    r.view("side", {})
    for name, by_style in VARIANTS.items():
        r.variant("colour", name, colours=by_style[style])
    r.wear("spine", "top", fit=FIT[style])
    r.data["description"] = (
        f"{style.capitalize()} sari draped as worn, seen face-on: a long wrapped skirt with front pleats, the cloth "
        "rising across the chest over one shoulder with its loose end hanging behind, a gold border and a "
        "short-sleeved blouse; pink with a purple blouse, red, green and blue colour variants. Default motion sway: "
        "the loose end (prop part, pivot at the shoulder) swings. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2", "sari"),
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
        sheet.save(os.path.join(a.out, f"sari-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
