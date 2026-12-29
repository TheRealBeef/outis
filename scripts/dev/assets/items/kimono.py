#!/usr/bin/env python3
"""Kimono in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the long straight robe with its crossed collar) + sleeve_r / sleeve_l (std prop: the deep
  hanging sleeves behind the robe, pivots at the shoulders, so sway swings them) + obi (the wide sash with its cord) +
  wear (drawing-less: where it hangs on a wearer's chest), the same in every style;
- ``PROPS``: proportions per style; ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states (tied, untied) + colour variants.

    python scripts/dev/assets/items/kimono.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/kimono.py --style simple --save

Drawn front. The wearer's left side (the viewer's right) crosses on top, as a kimono is worn.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft  # noqa: E402

META = dict(id="kimono", name="kimono", emoji="1F458", group="objects", subgroup="clothing",
            tags=["kimono", "robe", "japanese", "japan", "traditional", "obi", "clothing", "clothes", "wearable"],
            kind="object", template="object_rigid", drawn="front", main="robe", tier=2)
REAL_H = 140

SKELETON = {"body": (None, 0, "body"), "sleeve_r": ("body", -1, "prop"), "sleeve_l": ("body", -1, "prop"),
            "obi": ("body", 1, None), "wear": ("body", 2, None)}

# H height; nk / sh / hw half widths of neck, shoulders, hem; sy shoulder drop; cx open collar bend depth;
# cw collar width; wx / wd wrist corner (out, down from the shoulder line); bx / by sleeve bottom corner (out, height);
# oy / oh obi top and height; ow obi half width; wy the wear spot below the collar top
PROPS = {
    "rounded": {"H": 150, "nk": 24, "sh": 39, "hw": 42, "sy": 11, "cx": 36, "cw": 9.5, "wx": 73, "wd": 13,
                "bx": 77, "by": 58, "oy": 96, "oh": 27, "ow": 41, "wy": -9},
    "simple": {"H": 154, "nk": 20, "sh": 36, "hw": 39, "sy": 9, "cx": 37, "cw": 8.5, "wx": 71, "wd": 10, "bx": 73,
               "by": 58, "oy": 100, "oh": 26, "ow": 38, "wy": 6},
    "professional": {"H": 164, "nk": 15, "sh": 33, "hw": 34, "sy": 10, "cx": 36, "cw": 6.5, "wx": 65, "wd": 17,
                     "bx": 67, "by": 66, "oy": 110, "oh": 26, "ow": 34, "wy": 3},
}
# blossoms: (x, height, radius) on the robe, clear of the open front; sleeve = (in from the outer edge, height, radius)
FLOWERS = {
    "rounded": {"body": [(28, 45, 8.5), (27.5, 19, 7), (-28.5, 28, 7.5)], "sleeve": (25, 78, 8)},
    "simple": {"body": [(27, 49, 8.5), (26.5, 21, 7.5), (-27, 31, 8)], "sleeve": (23, 79, 8)},
    "professional": {"body": [(23.5, 57, 6.6), (25, 37, 5), (23, 15, 7.2), (-23.5, 25, 6.2)], "sleeve": (20, 86, 6.5)},
}


def joints(P):
    x, y = P["sh"] - 7, -P["H"] + P["sy"] + 6
    return {"body": (0.0, 0.0), "sleeve_r": (-x, y), "sleeve_l": (x, y), "obi": (0.0, -P["oy"] + P["oh"] / 2),
            "wear": (0.0, -P["H"] + P["wy"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def flip(pts, s):
    return [(s * x, y) for x, y in pts]


def hull_pts(P):
    T, nk, sh, hw, ys = -P["H"], P["nk"], P["sh"], P["hw"], -P["H"] + P["sy"]
    return [(-nk, T), (nk, T), (sh, ys), (hw, 0), (-hw, 0), (-sh, ys)]


def sleeve_pts(P):
    """The viewer's right sleeve: the shoulder line runs on to the wrist, the cloth hangs deep below it; its inner
    edge is tucked under the robe far enough to swing without a gap."""
    ys = -P["H"] + P["sy"]
    return [(P["sh"] - 13, ys + 2), (P["sh"] - 1, ys + 0.5), (P["wx"], ys + P["wd"]), (P["bx"], -P["by"]),
            (P["sh"] - 14, -P["by"] + 1)]


def collar(P, s, end_x, end_y, e=0.0):
    """One collar band from the neck (side s) down to (end_x, end_y), cw wide; e insets its top."""
    T, nk, w = -P["H"], P["nk"], P["cw"]
    a, b = (s * (nk - e), T + e), (end_x, end_y)
    n = math.hypot(b[0] - a[0], b[1] - a[1])
    dx = s * w * n / abs(b[1] - a[1])
    return [a, b, (b[0] - dx, b[1]), (a[0] - dx, a[1])]


def neck(P, e, k):
    """The inside seen in the neck, down to where the collar bands' outer edges cross."""
    T, nk = -P["H"], P["nk"]
    return [(-nk + e + 2, T + e), (nk - e - 2, T + e), (0, T + (P["H"] - P["oy"]) * nk / (nk + k))]


def front(r, P, opened, e, shape, hem):
    """The robe's front: inside at the neck, then the two collar bands (crossed under the obi, or hanging open)."""
    T, oy, oh, cw = -P["H"], P["oy"], P["oh"], P["cw"]
    if opened:
        nk, g = P["nk"], 4.5
        r.poly(shape([(-nk + e + 2, T + e), (nk - e - 2, T + e), (g + 3, T + P["cx"]), (g + 3, -hem), (-g - 3, -hem),
                      (-g - 3, T + P["cx"])], 1, 60), "$inside", stroke="none")
        for s in (-1, 1):
            band = [(nk - e, T + e), (g + cw + 1, T + P["cx"]), (g + cw + 2, -hem), (g + 2, -hem), (g + 1, T + P["cx"]),
                    (nk - e - cw * 1.1, T + e)]
            r.poly(shape(flip(band, s), 1, 60), "$collar", **EDGE[shape])
        return
    end = -oy + 5
    k = cw * 0.5
    r.poly(neck(P, e, k), "$inside", stroke="none")
    r.poly(shape(collar(P, -1, k, end, e), 1, 36), "$collar" if shape is line_shape else "$collar.shade", **EDGE[shape])
    r.poly(shape(collar(P, 1, -k, end, e), 1, 36), "$collar", **EDGE[shape])


def blob_shape(pts, rad, n):
    return soft(pts, rad, count=n)


def flat_shape(pts, rad, n):
    return list(pts)


def line_shape(pts, rad, n):
    return list(pts)


# professional's bands get the renderer's thin colour edge; the others stay flat
EDGE = {blob_shape: {"stroke": "none"}, flat_shape: {"stroke": "none"}, line_shape: {}}


def flower(r, x, y, rad, style):
    if style == "simple":
        pts = []
        for i in range(5):
            for da, k in ((-0.46, 0.98), (0.46, 0.98), (math.pi / 5, 0.6)):
                a = -math.pi / 2 + i * math.tau / 5 + da
                pts.append((round(x + rad * k * math.cos(a), 2), round(y + rad * k * math.sin(a), 2)))
        r.poly(pts, "$blossom", stroke="none")
        r.poly([(x + rad * 0.36 * math.cos(i * math.tau / 6), y + rad * 0.36 * math.sin(i * math.tau / 6))
                for i in range(6)], "$obi", stroke="none")
        return
    for i in range(5):
        a = -math.pi / 2 + i * math.tau / 5
        cx, cy = x + rad * 0.56 * math.cos(a), y + rad * 0.56 * math.sin(a)
        if style == "rounded":
            r.circle(cx, cy, rad * 0.46, "$blossom", stroke="none")
        else:
            r.ellipse(cx, cy, rad * 0.46, rad * 0.33, "$blossom", rotate=math.degrees(a), stroke="none")
    r.circle(x, y, rad * 0.3, "$obi", stroke="none")


def sleeve_flower(r, P, s, style):
    fx, fy, rad = FLOWERS[style]["sleeve"]
    flower(r, s * (P["bx"] - fx), -fy, rad, style)


def body_flowers(r, style):
    for x, y, rad in FLOWERS[style]["body"]:
        flower(r, x, -y, rad, style)


def draw_rounded(r, J, P):
    H, sh, hw, oy, oh, ow = (P[k] for k in ("H", "sh", "hw", "oy", "oh", "ow"))
    ys = -H + P["sy"]
    part(r, J, "body")
    hull = soft(hull_pts(P), [9, 9, 12, 13, 13, 12], count=72)
    for name in (None, "open"):
        r.draw(name)
        r.poly(hull, "$robe", smooth=True)
        r.poly(soft([(hw - 11, -oy + oh), (hw - 4.5, -oy + oh), (hw - 4, -14), (hw - 14, -5), (hw - 22, -5),
                     (hw - 11, -22)], 5, count=30), "$robe.shade", smooth=True, stroke="none")
        front(r, P, name, 4.5, blob_shape, 5)
        if not name:
            r.capsule((-13, -oy + oh + 4), (-15, -8), 2.4, fill="$robe.shade", stroke="none")
        body_flowers(r, "rounded")
    r.draw()
    for pid, s in (("sleeve_r", -1), ("sleeve_l", 1)):
        part(r, J, pid)
        r.poly(soft(flip(sleeve_pts(P), s), [3, 3, 12, 15, 6], count=48), "$robe", smooth=True)
        r.poly(soft(flip([(sh - 6, ys + 26), (sh + 6, ys + 28), (sh + 10, -P["by"] - 5), (sh - 6, -P["by"] - 5)], s), 3,
                    count=24), "$robe.shade", smooth=True, stroke="none")
        x0, x1 = P["wx"] - 5.5, P["bx"] - 6
        r.capsule((s * x0, ys + P["wd"] + 14), (s * x1, -P["by"] - 13), 3, fill="$collar", stroke="none")
        sleeve_flower(r, P, s, "rounded")
    part(r, J, "obi")
    r.poly(soft([(-ow, -oy), (ow, -oy), (ow + 1.5, -oy + oh), (-ow - 1.5, -oy + oh)], 7, count=44), "$obi", smooth=True)
    my = -oy + oh / 2
    r.capsule((-ow + 6, my), (ow - 6, my), 2.8, fill="$cord", stroke="none")
    r.circle(0, my, 6, "$cord", stroke="none")
    r.draw("off")
    r.draw()
    part(r, J, "wear")


def draw_simple(r, J, P):
    H, sh, hw, oy, oh, ow = (P[k] for k in ("H", "sh", "hw", "oy", "oh", "ow"))
    ys = -H + P["sy"]
    part(r, J, "body")
    hull = fillet(hull_pts(P), [3, 3, 4, 3, 3, 4], 3)
    for name in (None, "open"):
        r.draw(name)
        r.poly(hull, "$robe")
        dark = shade_split(hull, (hw * 0.1, 2), (hw + 4, -H * 0.55), least=6)[1]
        if dark:
            r.poly(dark, "$robe.shade", stroke="none")
        front(r, P, name, 3, flat_shape, 3)
        if not name:
            r.poly([(-13, -oy + oh), (-9, -oy + oh), (-12, -3), (-16, -3)], "$robe.shade", stroke="none")
        body_flowers(r, "simple")
    r.draw()
    for pid, s in (("sleeve_r", -1), ("sleeve_l", 1)):
        part(r, J, pid)
        q = flip(sleeve_pts(P), s)
        r.poly(fillet(q, [1, 1, 4, 4, 2], 3), "$robe")
        r.poly(flip([(sh - 6, ys + 22), (sh + 2, ys + 22), (sh + 9, -P["by"] - 2.5), (sh - 6, -P["by"] - 2.5)], s),
               "$robe.shade", stroke="none")
        wt, bt = ys + P["wd"] + 10, -P["by"] - 8
        r.poly(flip([(P["wx"] - 7.5, wt), (P["wx"] - 2.3, wt), (P["bx"] - 2.8, bt), (P["bx"] - 8, bt)], s), "$collar",
               stroke="none")
        sleeve_flower(r, P, s, "simple")
    part(r, J, "obi")
    r.poly(fillet([(-ow, -oy), (ow, -oy), (ow + 1, -oy + oh), (-ow - 1, -oy + oh)], 2, 3), "$obi")
    r.poly([(ow - 13, -oy + 2), (ow - 1.5, -oy + 2), (ow - 0.5, -oy + oh - 2), (ow - 20, -oy + oh - 2)], "$obi.shade",
           stroke="none")
    my = -oy + oh / 2
    r.poly([(-ow + 2, my - 2.5), (ow - 2, my - 2.5), (ow - 2, my + 2.5), (-ow + 2, my + 2.5)], "$cord", stroke="none")
    r.poly(fillet([(-6, my - 5.5), (6, my - 5.5), (6, my + 5.5), (-6, my + 5.5)], 1.5, 2), "$cord", stroke="none")
    r.draw("off")
    r.draw()
    part(r, J, "wear")


def draw_professional(r, J, P):
    H, sh, hw, oy, oh, ow = (P[k] for k in ("H", "sh", "hw", "oy", "oh", "ow"))
    ys = -H + P["sy"]
    part(r, J, "body")
    hull = even(fillet(hull_pts(P), [2, 2, 5, 2.5, 2.5, 5], 4), 3)
    for name in (None, "open"):
        r.draw(name)
        r.poly(hull, "$robe")
        r.poly([(hw - 6, -oy + oh), (hw - 1.4, -oy + oh), (hw - 1.4, -1.5), (hw - 13, -1.5), (hw - 7, -34)],
               "$robe.shade", stroke="none")
        r.poly(soft([(-sh + 4, ys + 4), (-P["nk"] - 5, -H + 5.5), (-P["nk"] - 4, -H + 8.5), (-sh + 5, ys + 7.5)], 1.2,
                    count=16), "$robe.light", stroke="none")
        front(r, P, name, 1.2, line_shape, 1.2)
        if not name:
            r.poly([(-11, -oy + oh), (-9.2, -oy + oh), (-12.5, -1.5), (-15.5, -1.5)], "$robe.shade", stroke="none")
            r.poly([(6, -oy + oh), (7.6, -oy + oh), (4.5, -36)], "$robe.shade", stroke="none")
            r.poly([(-22, -oy + oh), (-20.4, -oy + oh), (-23, -44)], "$robe.shade", stroke="none")
        body_flowers(r, "professional")
    r.draw()
    for pid, s in (("sleeve_r", -1), ("sleeve_l", 1)):
        part(r, J, pid)
        r.poly(even(fillet(flip(sleeve_pts(P), s), [1, 1, 3, 9, 2], 5), 3), "$robe")
        r.poly(flip([(sh - 6, ys + 16), (sh + 1, ys + 16), (sh + 6, -P["by"] - 1.5), (sh - 6, -P["by"] - 1.5)], s),
               "$robe.shade", stroke="none")
        r.poly(flip([(sh + 8, ys + 14), (sh + 9.6, ys + 14.8), (sh + 15, -P["by"] - 22)], s), "$robe.shade",
               stroke="none")
        wt, bt = ys + P["wd"] + 5, -P["by"] - 11
        r.poly(flip([(P["wx"] - 4.6, wt), (P["wx"] - 0.9, wt), (P["bx"] - 1.1, bt), (P["bx"] - 4.8, bt)], s), "$collar",
               stroke="none")
        sleeve_flower(r, P, s, "professional")
    part(r, J, "obi")
    r.poly(fillet([(-ow, -oy), (ow, -oy), (ow + 0.6, -oy + oh), (-ow - 0.6, -oy + oh)], 1.5, 3), "$obi")
    r.poly([(ow - 7, -oy + 1.2), (ow - 1.2, -oy + 1.2), (ow - 0.8, -oy + oh - 1.2), (ow - 10, -oy + oh - 1.2)],
           "$obi.shade", stroke="none")
    r.poly(soft([(-ow + 4, -oy + 4), (-ow + 18, -oy + 4), (-ow + 17, -oy + 6.6), (-ow + 4, -oy + 6.6)], 1, count=16),
           "$obi.light", stroke="none")
    my = -oy + oh / 2 + 1
    r.poly([(-ow, my - 1.8), (ow, my - 1.8), (ow, my + 1.8), (-ow, my + 1.8)], "$cord")
    r.poly(fillet([(-4.5, my - 3.6), (4.5, my - 3.6), (4.5, my + 3.6), (-4.5, my + 3.6)], 1.5, 3), "$cord")
    r.draw("off")
    r.draw()
    part(r, J, "wear")


COLOURS = {
    "rounded": {"robe": "#e8443a", "collar": "#fff3dc", "inside": "#a82a30", "obi": "#ffd23f", "cord": "#9b6bff",
                "blossom": "#fff3dc", "line": "#5a1410"},
    "simple": {"robe": "#e8443a", "collar": "#fff3dc", "inside": "#a82a30", "obi": "#ffd23f", "cord": "#9b6bff",
               "blossom": "#fff3dc", "line": "#8b2822"},
    "professional": {"robe": "#c94a3f", "collar": "#f8efdc", "inside": "#8a3230", "obi": "#e2b843", "cord": "#7b5ea8",
                     "blossom": "#f8efdc", "line": "#50201b"},
}
VARIANTS = {
    "blue": {"rounded": {"robe": "#3d8bff", "inside": "#2458ad", "line": "#143468"},
             "simple": {"robe": "#3d8bff", "inside": "#2458ad", "line": "#1f4f99"},
             "professional": {"robe": "#3a7cc4", "inside": "#264f80", "line": "#17324f"}},
    "pink": {"rounded": {"robe": "#ff8fa3", "inside": "#c4506e", "line": "#6b1f30"},
             "simple": {"robe": "#ff8fa3", "inside": "#c4506e", "line": "#a3405a"},
             "professional": {"robe": "#d97a92", "inside": "#99485f", "line": "#5a2533"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FIT = {"rounded": 2.5, "simple": 2.05, "professional": 1.9}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Kimono", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0))}, **META)
    r.view("front", {})
    r.state("tied", {"body": {"swap": "plain"}, "obi": {"swap": "plain"}})
    r.state("untied", {"body": {"swap": "open"}, "obi": {"swap": "off"}})
    for name, by_style in VARIANTS.items():
        r.variant("colour", name, colours=by_style[style])
    r.wear("spine", "top", fit=FIT[style])
    r.data["description"] = (
        f"{style.capitalize()} red ankle-length kimono, front view: a cream collar crossed the wearer's left side over "
        "the right, a wide gold obi sash with a purple cord, deep hanging sleeves (sleeve_r on the viewer's left, "
        "sleeve_l on the right, pivots at the shoulders) and cream blossoms; colour variants blue, pink. States tied "
        "(rest) and untied (obi off, the front hangs open on its darker inside). Default motion sway swings the "
        "sleeves. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2",
                                                  "kimono"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"kimono-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
