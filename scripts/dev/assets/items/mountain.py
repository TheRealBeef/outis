#!/usr/bin/env python3
"""Mountain in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the main peak, grey rock with a white snow cap and a green foothill band) +
  peak_back (a lower far peak behind on the left, in the far tone), the same in every style; no moving parts:
  large scenery (a backdrop / far-plane piece), items row motion none;
- ``PROPS``: proportions per style (base half width, summit, shoulder, snow line, foothill band);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + side view.

    python scripts/dev/assets/items/mountain.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/mountain.py --style simple --save

Styles differ by shape language: rounded = one soft hull per peak with rounded tips, a scalloped snow cap, a soft
shade band down the right face, thick deep slate ink; simple = straight-sided cut-card peaks with small corners, a
zigzag snow cap and one straight chord from the summit cutting the right face into shade; professional = a real
jagged ridge line, the right face in a hard shade with a stepped edge, a lit streak on the upper left face, snow
tongues running down the gullies, a dark green tree line at the foot.
Light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, clip, convex, shade_split, soft, split_pieces  # noqa: E402

META = dict(id="mountain", name="mountain", emoji="26F0 FE0F", group="travel_places", subgroup="place-geographic",
            tags=["mountain", "peak", "summit", "alps", "snow", "scenery", "landscape", "backdrop", "place"],
            kind="place", template="object_rigid", drawn="side", main="rock", tier=1,
            aliases=["snow-capped mountain", "peak"])

SKELETON = {"body": (None, 0, "body"), "peak_back": ("body", -1, None)}

PROPS = {
    "rounded": {"hw": 100, "top": (10, -132), "sh": (-46, -70), "back": (-112, 0, -58, -98), "snow": -96,
                "snow_b": -78, "grass": -16},
    "simple": {"hw": 102, "top": (8, -134), "sh": (-46, -70), "back": (-114, 2, -60, -100), "snow": -98,
               "snow_b": -80, "grass": -15},
    "professional": {"hw": 104, "top": (10, -136), "sh": (-48, -72), "back": (-116, 4, -62, -102), "snow": -96,
                     "snow_b": -84, "grass": -13},
}


def joints(P):
    x0, x1 = P["back"][0], P["back"][1]
    return {"body": (0, 0), "peak_back": ((x0 + x1) / 2, 0)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def cut_above(hull, edge):
    """The part of a closed outline above a lower edge: hull points over the edge's end height, then the edge
    (a list of points from the right crossing to the left one). The edge's end points are interpolated on the
    hull at y = edge[0][1] (right) and edge[-1][1] (left)."""
    yr, yl = edge[0][1], edge[-1][1]
    y = min(yr, yl)
    top = [p for p in hull if p[1] < y]
    n = len(hull)
    start = next(i for i in range(n) if hull[i][1] >= y and hull[(i + 1) % n][1] < y)
    seq = []
    i = (start + 1) % n
    while hull[i][1] < y:
        seq.append(list(hull[i]))
        i = (i + 1) % n
    del top
    if seq[0][0] > seq[-1][0]:
        seq.reverse()
    return seq + [list(p) for p in edge]


def cut_below(hull, y):
    """The part of a closed outline below the height y (a ground band): convex window clip."""
    return clip(hull, [[-400, y], [400, y], [400, 10], [-400, 10]])


def slope_x(hull, y, side):
    """x where the outline crosses height y on the left (side -1) or right (+1) slope."""
    xs = []
    n = len(hull)
    for i in range(n):
        (ax, ay), (bx, by) = hull[i], hull[(i + 1) % n]
        if (ay - y) * (by - y) < 0:
            xs.append(ax + (bx - ax) * (y - ay) / (by - ay))
    return min(xs) if side < 0 else max(xs)


def main_pts(P, jag=False):
    hw, (tx, ty), (sx, sy) = P["hw"], P["top"], P["sh"]
    pts = [[-hw, 0], [sx - 18, sy + 30], [sx, sy], [sx + 14, sy - 6], [tx, ty],
           [tx + 26, ty + 34], [tx + 40, ty + 44], [tx + 62, ty + 86], [hw, 0]]
    if jag:
        pts = [[-hw, 0], [sx - 26, sy + 40], [sx - 12, sy + 10], [sx, sy], [sx + 10, sy - 4], [sx + 18, sy - 2],
               [tx - 16, ty + 22], [tx - 7, ty + 9], [tx, ty], [tx + 8, ty + 8], [tx + 15, ty + 10],
               [tx + 30, ty + 36], [tx + 40, ty + 42], [tx + 50, ty + 60], [tx + 66, ty + 92], [hw, 0]]
    return pts


def back_pts(P, jag=False):
    x0, x1, bx, by = P["back"]
    pts = [[x0, 0], [bx, by], [bx + 26, by + 34], [x1, 0]]
    if jag:
        pts = [[x0, 0], [bx - 20, by + 40], [bx - 6, by + 8], [bx, by], [bx + 7, by + 7], [bx + 14, by + 8],
               [bx + 28, by + 36], [x1, 0]]
    return pts


def draw_rounded(r, J, P):
    tx, ty = P["top"]
    part(r, J, "body")
    hull = soft(main_pts(P), [6, 10, 12, 10, 12, 12, 10, 14, 6], count=60)
    r.poly(hull, "$rock", smooth=True)
    band = soft([[tx + 6, ty + 14], [tx + 34, ty + 50], [tx + 48, ty + 92], [P["hw"] - 16, -4],
                 [tx + 26, -4], [tx + 22, ty + 70]], 10, count=36)
    for pc in split_pieces(clip(band, convex(hull))):
        r.poly(pc, "$rock.shade", stroke="none", smooth=True)
    sl = P["snow"]
    xl, xr = slope_x(hull, sl, -1), slope_x(hull, sl, 1)
    k = 4
    edge = [[xr, sl]] + [[xr + (xl - xr) * (i + 0.5) / k, sl + (9 if i % 2 == 0 else 3)] for i in range(k)] + [[xl, sl]]
    cap = soft(cut_above(hull, edge), 3, count=40)
    r.poly(cap, "$snow", stroke="none", smooth=True)
    g = P["grass"]
    hw = P["hw"]
    wave = [[x, g - 6 * abs(math.sin((x + hw) / (2 * hw) * 3 * math.pi))] for x in range(-hw - 6, hw + 7, 3)]
    for pc in split_pieces(clip(wave + [[hw + 6, 6], [-hw - 6, 6]], convex(hull))):
        r.poly(pc, "$grass", stroke="none")
    part(r, J, "peak_back")
    bh = soft(back_pts(P), [6, 12, 10, 6], count=40)
    r.poly(bh, "$rock.shade", smooth=True)
    sb = P["snow_b"]
    bl, br = slope_x(bh, sb, -1), slope_x(bh, sb, 1)
    edge = [[br, sb], [(bl + br) / 2 + 6, sb + 7], [(bl + br) / 2 - 6, sb + 3], [bl, sb]]
    r.poly(soft(cut_above(bh, edge), 3, count=28), "$snow.shade", stroke="none", smooth=True)


def rp(r, pts, fill, rad=2.5, **kw):
    import _rounded
    return _rounded.rpoly(r, pts, fill, rad=rad, **kw)


def draw_simple(r, J, P):
    tx, ty = P["top"]
    hw = P["hw"]
    part(r, J, "body")
    hull = main_pts(P)
    rp(r, hull, "$rock")
    a, b = (tx, ty + 2), (tx + 30, 4)
    lit, dark = shade_split(hull, a, b, least=6)
    if dark:
        r.poly(dark, "$rock.shade", stroke="none")
    sl = P["snow"]
    xl, xr = slope_x(hull, sl, -1), slope_x(hull, sl, 1)
    n = 5
    edge = [[xr, sl]]
    for i in range(1, n):
        x = xr + (xl - xr) * i / n
        edge.append([x, sl + (10 if i % 2 else 0)])
    edge.append([xl, sl])
    cap = cut_above(hull, edge)
    lit, dark = shade_split(cap, a, b, least=4)
    r.poly(lit, "$snow", stroke="none")
    if dark:
        r.poly(dark, "$snow.shade", stroke="none")
    g = P["grass"]
    band = cut_below(hull, g)
    lit, dark = shade_split(band, a, b, least=4)
    r.poly(lit, "$grass", stroke="none")
    if dark:
        r.poly(dark, "$grass.shade", stroke="none")
    del hw
    part(r, J, "peak_back")
    bh = back_pts(P)
    rp(r, bh, "$back")
    sb = P["snow_b"]
    bl, br = slope_x(bh, sb, -1), slope_x(bh, sb, 1)
    edge = [[br, sb], [(bl + br) / 2 + 4, sb + 8], [(bl + br) / 2 - 4, sb], [bl, sb]]
    r.poly(cut_above(bh, edge), "$snow.shade", stroke="none")


def draw_professional(r, J, P):
    tx, ty = P["top"]
    hw = P["hw"]
    part(r, J, "body")
    hull = main_pts(P, jag=True)
    r.poly(hull, "$rock")
    face = [[tx, ty], [tx + 8, ty + 8], [tx + 15, ty + 10], [tx + 30, ty + 36], [tx + 40, ty + 42],
            [tx + 50, ty + 60], [tx + 66, ty + 92], [hw, 0], [tx + 30, 0], [tx + 26, ty + 96], [tx + 14, ty + 70],
            [tx + 12, ty + 44], [tx + 4, ty + 26]]
    for pc in split_pieces(clip(face, convex(hull))):
        r.poly(pc, "$rock.shade", stroke="none")
    r.poly([[tx - 8, ty + 14], [tx - 3, ty + 20], [tx - 30, ty + 72], [tx - 40, ty + 80], [tx - 34, ty + 64]],
           "$rock.light", stroke="none")
    sl = P["snow"]
    xl, xr = slope_x(hull, sl, -1), slope_x(hull, sl, 1)
    edge = [[xr, sl], [tx + 30, sl + 6], [tx + 22, sl + 18], [tx + 16, sl + 4], [tx + 8, sl + 10],
            [tx + 2, sl + 26], [tx - 4, sl + 6], [tx - 12, sl + 12], [tx - 18, sl + 4], [xl + 3, sl + 6], [xl, sl]]
    cap = cut_above(hull, edge)
    lit, dark = shade_split(cap, (tx + 1, ty + 4), (tx + 14, sl + 24), least=3)
    del lit
    r.poly(cap, "$snow")
    for pc in split_pieces(dark):
        r.poly(pc, "$snow.shade", stroke="none")
    for (x, y, w) in ((-34, -50, 18), (-60, -26, 22), (-14, -38, 14)):
        r.poly([[x, y], [x + w, y - 3], [x + w - 2, y], [x + 2, y + 2]], "$rock.shade", stroke="none")
    g = P["grass"]
    gl, gr = slope_x(hull, g, -1), slope_x(hull, g, 1)
    teeth = [[gl, g + 2]]
    n = 14
    for i in range(1, n):
        x = gl + (gr - gl) * i / n
        teeth.append([x, g - (5 if i % 2 else 0)])
    teeth += [[gr, g + 2], [gr + 6, 0], [gl - 6, 0]]
    for pc in split_pieces(clip(teeth, convex(hull))):
        r.poly(pc, "$grass")
    band = clip(hull, [[-400, g + 3], [400, g + 3], [400, 4], [-400, 4]])
    lit, dark = shade_split(band, (tx + 22, g), (tx + 34, 4), least=4)
    for pc in split_pieces(dark):
        r.poly(pc, "$grass.shade", stroke="none")
    part(r, J, "peak_back")
    bh = back_pts(P, jag=True)
    r.poly(bh, "$back")
    x0, x1, bx, by = P["back"]
    r.poly([[bx, by], [bx + 7, by + 7], [bx + 14, by + 8], [bx + 28, by + 36], [bx + 30, by + 60],
            [bx + 12, by + 30]], "$back.shade", stroke="none")
    sb = P["snow_b"]
    bl, br = slope_x(bh, sb, -1), slope_x(bh, sb, 1)
    edge = [[br, sb], [bx + 6, sb + 10], [bx, sb + 2], [bx - 6, sb + 8], [bl, sb]]
    r.poly(cut_above(bh, edge), "$snow")


COLOURS = {
    "rounded": {"rock": "#8e99ab", "snow": "#ffffff", "grass": "#5cc46a", "line": "#2c3442"},
    "simple": {"rock": "#929cad", "back": "#b8c4d2", "snow": "#ffffff", "grass": "#5cc46a", "line": "#4a5263"},
    "professional": {"rock": "#9b9ea3", "back": "#b9c0c9", "snow": "#f6f8fa", "grass": "#4e7a4f",
                     "line": "#3c3f44"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft rounded peaks, a scalloped snow cap, a soft shade band down the right face",
        "simple": "straight-sided cut-card peaks, a zigzag snow cap, one straight-chord shade on the right face",
        "professional": "a real jagged ridge, a hard stepped shade on the right face, a lit streak on the left, "
                        "snow tongues and a dark green tree line"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Mountain", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.view("side", {})
    r.asset(style=style, size_cm={"h": 1500, "w": 2400}, **META)
    r.data["description"] = (f"{style.capitalize()} mountain, side: a snow-capped grey peak with a lower far peak "
                             f"behind on the left and green foothills at the foot; large scenery (stage scale, "
                             f"h 1500 cm): a backdrop or far-plane piece, no moving parts; {LOOK[style]}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "mountain"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"mountain-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
