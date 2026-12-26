#!/usr/bin/env python3
"""National park in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets). A scenery piece: a backdrop or far-plane layer (snow-capped mountains, green hills, a river winding
down the valley, evergreen trees), no default motion, no ground shadow (its own ground).

- ``SKELETON``: body (root, on y 0: mountains, hills, river) + tree_1..tree_3 (rigid pine parts on the hills);
- ``PROPS``: proportions per style (peaks, hill line, tree spots);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the autumn season variant.

    python scripts/dev/assets/items/national_park.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/national_park.py --style simple --save

Styles differ by shape language: rounded = soft rounded peaks, the far peak in the shade tone, rolling blob hills,
pines as soft stacked cones; simple = cut-card triangles and faceted hills, one straight-chord shade per mass;
professional = jagged real-ratio ridges with a shaded far face and a lit streak, layered spruces, river gloss.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, convex, even, fillet, shade_split, spline, split_pieces  # noqa: E402

META = dict(id="national_park", name="national park", emoji="1F3DE FE0F", group="travel_places",
            subgroup="place-geographic", kind="place", template="object_rigid",
            size_cm={"h": 800, "w": 1230}, drawn="side", main="grass", tier=1,
            tags=["national park", "park", "landscape", "mountains", "valley", "river", "forest", "nature",
                  "scenery", "backdrop", "far plane", "outdoors", "hiking"],
            aliases=["park", "valley", "landscape", "wilderness", "nature reserve"])

SKELETON = {"body": (None, 0), "tree_2": ("body", 1), "tree_1": ("body", 2), "tree_3": ("body", 3)}

PROPS = {
    "rounded": {
        "A": (-96, (-30, -128), 40), "B": (2, (54, -100), 98),
        "hills": [(-100, -36), (-78, -50), (-52, -46), (-26, -38), (4, -41), (34, -46), (62, -50), (86, -45),
                  (100, -36)],
        "trees": {"tree_1": (-74, -40, 64, 17), "tree_2": (-50, -36, 44, 13), "tree_3": (76, -40, 52, 15)},
        "river": ([(12, -38), (5, -31), (16, -21), (5, -9), (7, -1)], (2.5, 3.5, 5.5, 8, 10)),
    },
    "simple": {
        "A": (-96, (-30, -128), 40), "B": (2, (54, -100), 98),
        "hills": [(-100, -36), (-76, -50), (-48, -44), (-24, -38), (6, -40), (34, -46), (62, -50), (86, -44),
                  (100, -34)],
        "trees": {"tree_1": (-74, -40, 64, 16), "tree_2": (-50, -36, 44, 12), "tree_3": (76, -40, 52, 14)},
        "river": ([(12, -38), (3, -32), (17, -24), (1, -14), (8, -6), (8, -1)], (2.5, 3.5, 5, 7, 9.5, 10.5)),
    },
    "professional": {
        "A": (-98, (-30, -130), 42), "B": (0, (56, -102), 100),
        "hills": [(-100, -34), (-80, -46), (-56, -44), (-30, -37), (2, -39), (32, -44), (60, -48), (84, -43),
                  (100, -33)],
        "trees": {"tree_1": (-76, -38, 66, 13), "tree_2": (-58, -36, 46, 10), "tree_3": (78, -38, 54, 11)},
        "river": ([(12, -37), (5, -30), (16, -20), (5, -8), (7, -1)], (2, 3, 4.5, 7, 9)),
    },
}


def joints(P):
    J = {"body": (0, 0)}
    for pid, (x, y, _h, _w) in P["trees"].items():
        J[pid] = (x, y)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def mountain(spec, base=-28):
    x0, (px, py), x1 = spec
    return [(x0, base), (px, py), (x1, base)]


def slope_x(spec, y, side):
    """x on the left (side -1) or right (side 1) slope of a mountain at height y (base -28)."""
    x0, (px, py), x1 = spec
    xb = x0 if side < 0 else x1
    return px + (xb - px) * (y - py) / (-28 - py)


def hills_poly(P):
    return [(-100, 0)] + P["hills"] + [(100, 0)]


def cap_window(spec, depth, waves=3, dip=6.0, pad=30):
    """A snow-cap shape (wider than the peak; clip() trims it to the mountain): a zigzag lower edge."""
    x0, (px, py), x1 = spec
    y = py + depth
    xl, xr = slope_x(spec, y, -1) - 4, slope_x(spec, y, 1) + 4
    pts = [(px - pad, py - 20), (px + pad, py - 20), (xr + 2, y)]
    n = waves * 2
    for k in range(1, n):
        x = xr - (xr - xl) * k / n
        pts.append((x, y + (dip if k % 2 else -dip * 0.3)))
    pts.append((xl - 2, y))
    return pts


def river_poly(cl, hw, per=0):
    """The river: a band along the centre line, half width easing from hw[0] to hw[-1]."""
    if per:
        pts = spline(cl, per=per, closed=False)
    else:
        pts = list(cl)
    n = len(pts)
    ws = []
    for i in range(n):
        t = i / (n - 1) * (len(hw) - 1)
        k = min(int(t), len(hw) - 2)
        ws.append(hw[k] + (hw[k + 1] - hw[k]) * (t - k))
    left, right = [], []
    for i, (x, y) in enumerate(pts):
        a, b = pts[max(i - 1, 0)], pts[min(i + 1, n - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / d, dx / d
        left.append((x + nx * ws[i], y + ny * ws[i]))
        right.append((x - nx * ws[i], y - ny * ws[i]))
    return left + right[::-1]


def hill_windows(P):
    """The hill band cut into convex slabs (clip() wants a convex window)."""
    hp = P["hills"]
    return [[(hp[i][0], 0), hp[i], hp[i + 1], (hp[i + 1][0], 0)] for i in range(len(hp) - 1)]


def clip_hills(pts, P):
    out = []
    for w in hill_windows(P):
        got = clip(pts, w)
        if got:
            out += [pc for pc in split_pieces(got) if len(pc) > 2]
    return out


def draw_rounded(r, J, P):
    part(r, J, "body")
    B, A = mountain(P["B"]), mountain(P["A"])
    hb = even(fillet(B, [4, 14, 4]), 3)
    ha = even(fillet(A, [4, 16, 4]), 3)
    r.poly(hb, "$rock.shade", smooth=True)
    r.poly(ha, "$rock", smooth=True)
    hill = even(fillet(hills_poly(P), [8] + [10] * len(P["hills"]) + [8]), 3)
    r.poly(hill, "$grass", smooth=True)
    for spec, hull in ((P["B"], hb), (P["A"], ha)):
        for pc in split_pieces(clip(cap_window(spec, 26, waves=2, dip=6), hull)):
            r.poly(even(fillet(pc, 3), 2), "$snow", smooth=True, stroke="none")
    cl, hw = P["river"]
    r.poly(river_poly(cl, hw, per=6), "$water", stroke="none")
    for pid, (x, y, h, w) in P["trees"].items():
        part(r, J, pid)
        tiers = [(w, -h * 0.12, -h * 0.62), (w * 0.82, -h * 0.42, -h * 0.86), (w * 0.6, -h * 0.66, -h)]
        for k, (tw, base, top) in enumerate(tiers):
            pts = [(x - tw, y + base), (x, y + top), (x + tw, y + base)]
            r.poly(even(fillet(pts, [5, 5, 5]), 2.5), "$leaf", smooth=True)
        r.poly(even(fillet([(x - 4.5, y - h * 0.16), (x + 4.5, y - h * 0.16), (x + 4.5, y + 2), (x - 4.5, y + 2)],
                           3), 2), "$bark", smooth=True)


def draw_simple(r, J, P):
    part(r, J, "body")
    B, A = mountain(P["B"]), mountain(P["A"])
    fb, fa = fillet(B, [1, 3, 1], n=2), fillet(A, [1, 3, 1], n=2)
    r.poly(fb, "$rock")
    r.poly(fa, "$rock")
    (bx, by) = P["B"][1]
    _, dark = shade_split(fb, (bx, by + 4), (bx + 6, -28), least=6)
    if dark:
        r.poly(dark, "$rock.shade", stroke="none")
    (ax, ay) = P["A"][1]
    _, dark = shade_split(fa, (ax, ay + 4), (ax + 12, -28), least=6)
    if dark:
        r.poly(dark, "$rock.shade", stroke="none")
    for spec, hull in ((P["B"], fb), (P["A"], fa)):
        for pc in split_pieces(clip(cap_window(spec, 26, waves=2, dip=6), hull)):
            r.poly(pc, "$snow", stroke="none")
            (px, py) = spec[1]
            _, dk = shade_split(pc, (px, py + 3), (px + 6, py + 40), least=5)
            if dk:
                r.poly(dk, "$snow.shade", stroke="none")
    r.poly(fillet(hills_poly(P), [2] + [3] * len(P["hills"]) + [2], n=2), "$grass")
    r.poly([(34, -1), (98.5, -31), (98.5, -1)], "$grass.shade", stroke="none")
    cl, hw = P["river"]
    r.poly(river_poly(cl, hw), "$water", stroke="none")
    for pid, (x, y, h, w) in P["trees"].items():
        part(r, J, pid)
        tiers = [(w, -h * 0.12, -h * 0.62), (w * 0.8, -h * 0.42, -h * 0.86), (w * 0.58, -h * 0.66, -h)]
        for tw, base, top in tiers:
            pts = fillet([(x - tw, y + base), (x, y + top), (x + tw, y + base)], [1.5, 1, 1.5], n=2)
            r.poly(pts, "$leaf")
            _, dk = shade_split(pts, (x, y + top + 4), (x + tw * 0.35, y + base), least=5)
            if dk:
                r.poly(dk, "$leaf.shade", stroke="none")
        r.poly([(x - 4, y - h * 0.16), (x + 4, y - h * 0.16), (x + 4, y + 2), (x - 4, y + 2)], "$bark")


def draw_professional(r, J, P):
    part(r, J, "body")
    xa0, (ax, ay), xa1 = P["A"]
    xb0, (bx, by), xb1 = P["B"]
    B = [(xb0, -28), (bx - 22, by + 30), (bx - 12, by + 16), (bx, by), (bx + 14, by + 22), (bx + 22, by + 30),
         (xb1, -28)]
    A = [(xa0, -28), (ax - 40, ay + 58), (ax - 26, ay + 40), (ax - 12, ay + 20), (ax, ay), (ax + 10, ay + 18),
         (ax + 24, ay + 32), (ax + 34, ay + 56), (xa1, -28)]
    r.poly(B, "$rock")
    r.poly([(bx, by), (bx + 14, by + 22), (bx + 22, by + 30), (xb1 - 1, -28), (bx + 4, -28)], "$rock.shade",
           stroke="none")
    r.poly(A, "$rock")
    r.poly([(ax, ay), (ax + 10, ay + 18), (ax + 24, ay + 32), (ax + 34, ay + 56), (xa1 - 1, -28), (ax + 6, -28),
            (ax + 2, ay + 50)], "$rock.shade", stroke="none")
    hill = spline(hills_poly(P)[1:-1], per=5, closed=False)
    r.poly([(-100, 0)] + hill + [(100, 0)], "$grass")
    for (px, py), hull, depth in (((bx, by), B, 24), ((ax, ay), A, 30)):
        win = [(px - 40, py - 10), (px + 40, py - 10), (px + 40, py + depth), (px + 14, py + depth - 6),
               (px + 4, py + depth + 4), (px - 8, py + depth - 7), (px - 18, py + depth + 2), (px - 40, py + depth)]
        for pc in clip_cap(hull, win):
            lit, dark = shade_split(pc, (px, py), (px + 3, py + depth + 6), least=3)
            if lit:
                r.poly(lit, "$snow", stroke="none")
            if dark:
                r.poly(dark, "$snow.shade", stroke="none")
    r.poly([(ax - 6, ay + 14), (ax - 3, ay + 16), (ax - 22, ay + 62), (ax - 27, ay + 62)], "$rock.light",
           stroke="none")
    for pc in clip_hills([(40, 0), (100, -40), (100, 0)], P):
        r.poly(pc, "$grass.shade", stroke="none")
    cl, hw = P["river"]
    r.poly(river_poly(cl, hw, per=6), "$water", stroke="none")
    r.poly([(2, -9), (5, -11), (5, -4), (2, -3)], "$water.light", stroke="none")
    for pid, (x, y, h, w) in P["trees"].items():
        part(r, J, pid)
        pts = [(x, y - h)]
        tiers = [(-h * 0.72, w * 0.55), (-h * 0.46, w * 0.8), (-h * 0.14, w)]
        for k, (yy, ww) in enumerate(tiers):
            pts.append((x + ww, y + yy))
            if k < 2:
                pts.append((x + ww * 0.45, y + yy - 2))
        for k, (yy, ww) in reversed(list(enumerate(tiers))):
            if k < 2:
                pts.append((x - ww * 0.45, y + yy - 2))
            pts.append((x - ww, y + yy))
        r.poly(pts, "$leaf")
        right = [(x, y - h)] + [p for p in pts if p[0] > x] + [(x + 1.5, y - h * 0.14)]
        r.poly([(x + 1.5, y - h + 8)] + right[1:], "$leaf.shade", stroke="none")
        r.poly([(x - 3, y - h * 0.15), (x + 3, y - h * 0.15), (x + 3, y + 2), (x - 3, y + 2)], "$bark")


def clip_cap(hull, win):
    """Snow-cap pieces: the (concave) ridge clipped to the window's hull, then to each zigzag tooth (convex)."""
    got = clip(hull, convex(win))
    pieces = [pc for pc in split_pieces(got) if len(pc) > 2] if got else []
    out = []
    teeth = []
    lower = sorted(win[2:], key=lambda p: -p[0])
    for i in range(len(lower) - 1):
        (xr, yr), (xl, yl) = lower[i], lower[i + 1]
        teeth.append([(xl, win[0][1]), (xr, win[0][1]), (xr, yr), (xl, yl)])
    for pc in pieces:
        for t in teeth:
            got = clip(pc, t)
            if got:
                out += [q for q in split_pieces(got) if len(q) > 2]
    return out


COLOURS = {
    "rounded": {"grass": "#5cc46a", "leaf": "#2f9e52", "rock": "#9aa3ad", "snow": "#ffffff", "water": "#3d8bff",
                "bark": "#c98a4b", "line": "#1f4a24"},
    "simple": {"grass": "#5cc46a", "leaf": "#35a862", "rock": "#9aa3ad", "snow": "#f6f9ff", "water": "#3d8bff",
               "bark": "#c98a4b", "line": "#2f6b39"},
    "professional": {"grass": "#4e9a58", "leaf": "#3a8250", "rock": "#9b9ea3", "snow": "#f4f7fb",
                     "water": "#3a7cc4", "bark": "#975f3c", "line": "#1f3e24"},
}
AUTUMN = {"rounded": {"leaf": "#ff7a2e"}, "simple": {"leaf": "#ff9a2e"}, "professional": {"leaf": "#d9843a"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft rounded peaks (the far one in shade), rolling blob hills and soft stacked pines",
        "simple": "cut-card peaks and faceted hills with straight-chord shades, stacked triangle pines",
        "professional": "jagged ridges with shaded far faces and a lit streak, layered spruces, a glossy river"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("National park", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.view("side", {})
    r.variant("season", "autumn", colours=AUTUMN[style])
    r.data["description"] = (f"{style.capitalize()} national park scene: {LOOK[style]}; snow-capped grey mountains "
                             "behind green hills, a blue river winding down the valley, evergreen trees (parts "
                             "tree_1..tree_3). Scenery: a backdrop or far-plane layer, no motion, no ground shadow; "
                             "variant season autumn (orange trees).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "national_park"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"national_park-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
