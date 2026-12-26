#!/usr/bin/env python3
""""bread" (a tin loaf with a domed, scored top) in every style (rounded, simple, professional) from one shared
structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the whole loaf, on y 0), the same in every style; one piece (nothing moves: the
  built-in prop motions by name, e.g. pulse / sway, turn the whole drawing);
- ``PROPS``: per style the loaf's half width, tin height, dome height, lip overhang and score slashes;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/bread.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/bread.py --style simple --save

Rounded = one soft mushroom hull (fat dome over a short tin body), three cream pill slashes, a soft shade band
down the lower right; simple = cut-card loaf: a faceted dome over a straight-sided block, slim quad slashes, one
straight chord shade on the lower right; professional = real tin-loaf ratio: brown domed crust over a paler tan
side band, hard shade under the lip and down the right, a gloss streak top left, cream slashes edged by the
renderer.

Rig coords: y down, ground at y 0, x 0 under the loaf centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="bread", name="bread", emoji="1F35E", group="food_drink", subgroup="food-prepared",
            tags=["bread", "loaf", "bakery", "food", "baking", "breakfast", "toast"],
            kind="food", template="object_rigid", drawn="side", main="crust", tier=1,
            aliases=["loaf", "loaf of bread"])

SKELETON = {"body": (None, 0)}
SIZE_CM = {"h": 12, "w": 27}

PROPS = {
    "rounded": {"W": 112, "tin": 44, "dome": 58, "ov": 7, "foot": 3, "k": 2.0,
                "slash": [(-0.5, 34, 11, -38), (0.0, 38, 12, -38), (0.5, 34, 11, -38)], "rad": 16},
    "simple": {"W": 114, "tin": 48, "dome": 52, "ov": 6, "foot": 2, "k": 2.4,
               "slash": [(-0.5, 36, 9, -36), (0.0, 40, 9, -36), (0.5, 36, 9, -36)], "rad": 4},
    "professional": {"W": 116, "tin": 46, "dome": 52, "ov": 5, "foot": 2, "k": 2.6,
                     "slash": [(-0.52, 38, 7, -34), (0.0, 42, 7.5, -34), (0.52, 38, 7, -34)], "rad": 3},
}

COLOURS = {
    "rounded": {"crust": "#f0b040", "crumb": "#fff3dc", "line": "#5a3a10"},
    "simple": {"crust": "#d9944a", "crumb": "#fff3dc", "line": "#82552a"},
    "professional": {"crust": "#b5713c", "side": "#cf9f6e", "crumb": "#f8efdc", "line": "#4a2e18"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def dome_y(P, x):
    """Top of the dome above x (|x| <= W): a superellipse cap standing on the lip line."""
    u = min(1.0, abs(x) / P["W"])
    return -P["tin"] - P["dome"] * (1 - u ** P["k"]) ** (1 / P["k"])


def dome_pts(P, n):
    """n + 1 dome points right to left (x = W ... -W), evenly spaced by angle (dense at the shoulders)."""
    out = []
    for i in range(n + 1):
        t = math.pi * i / n
        c = math.cos(t)
        x = P["W"] * math.copysign(abs(c) ** (2 / P["k"]), c)
        out.append((x, dome_y(P, x)))
    return out


def outline(P, n=16):
    """The loaf clockwise from the bottom left: base, right tin side, lip out, dome over, lip in, left side."""
    W, tin, ov, foot = P["W"], P["tin"], P["ov"], P["foot"]
    wt = W - ov
    pts = [(-wt + foot, 0), (wt - foot, 0), (wt, -tin * 0.55), (wt, -tin + 1)]
    pts += dome_pts(P, n)
    pts += [(-wt, -tin + 1), (-wt, -tin * 0.55)]
    return pts


def rpoly(r, pts, fill, rad, **kw):
    """Polygon with rounded corners (quadratic curve at each corner, rad px back); rad may be a list."""
    n, out = len(pts), []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        ri = rad[i] if isinstance(rad, (list, tuple)) else rad

        def toward(a, b):
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            k = min(ri, d / 2) / d
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        a, b = toward(p1, p0), toward(p1, p2)
        out.append(f"{'M' if not i else 'L'} {a[0]:.1f} {a[1]:.1f} Q {p1[0]:.1f} {p1[1]:.1f} {b[0]:.1f} {b[1]:.1f}")
    return r.path(" ".join(out) + " Z", fill, **kw)


def slash_frame(P, s, sink=0.0):
    """A score's centre (on the dome, sunk ``sink`` px below its top line), direction and normal."""
    xs, L, w, ang = s
    x = xs * P["W"]
    cx, cy = x, dome_y(P, x) + w * 0.5 + 5 + sink
    a = math.radians(ang + math.degrees(math.atan2(dome_y(P, x + 1) - dome_y(P, x - 1), 2)) * 0.6)
    return (cx, cy), (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))


def lens(P, s, n=10, sink=0.0):
    """A score as a lens (pointed both ends) across the dome."""
    (cx, cy), (ux, uy), (vx, vy) = slash_frame(P, s, sink)
    _, L, w, _ = s
    top, bot = [], []
    for i in range(n + 1):
        t = -1 + 2 * i / n
        half = w / 2 * (1 - t * t) ** 0.8
        px, py = cx + ux * L / 2 * t, cy + uy * L / 2 * t
        top.append((px - vx * half, py - vy * half))
        bot.append((px + vx * half, py + vy * half))
    return top + bot[::-1][1:-1]


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, joint, parent=parent, std="body" if pid == "body" else None, z=z)


def draw_rounded(r, P):
    part(r, "body", [0, 0])
    pts = outline(P, 18)
    rad = [P["rad"], P["rad"], 6, 5] + [10] * 19 + [5, 6]
    rpoly(r, pts, "$crust", rad)
    W, tin, ov = P["W"], P["tin"], P["ov"]
    wt = W - ov
    rim = [(-wt * 0.3, -3.5), (wt * 0.2, -3.5), (wt - 16, -3.5), (wt - 4.5, -9), (wt - 3.5, -tin * 0.45),
           (wt - 3.5, -tin + 6)]
    inner = [(wt - 9, -tin + 9), (wt - 13, -tin * 0.45), (wt - 18, -14), (wt * 0.2, -12), (-wt * 0.3, -4.5)]
    r.poly(rim + inner, "$crust.shade", smooth=True, stroke="none")
    for s in P["slash"]:
        (cx, cy), (ux, uy), _ = slash_frame(P, s, 6)
        L, w = s[1], s[2]
        r.capsule((cx - ux * (L - w) / 2, cy - uy * (L - w) / 2), (cx + ux * (L - w) / 2, cy + uy * (L - w) / 2),
                  w / 2, fill="$crumb", stroke="none")


def draw_simple(r, P):
    part(r, "body", [0, 0])
    pts = outline(P, 8)
    rpoly(r, pts, "$crust", P["rad"])
    W, tin = P["W"], P["tin"]
    inner = [(x * 0.985, min(-1.5, y + 1.5)) for x, y in outline(P, 8)]
    _, dark = chord_split(inner, (-W * 0.25, 0), (W, -tin - P["dome"] * 0.55), least=6)
    if dark:
        r.poly(dark, "$crust.shade", stroke="none")
    for s in P["slash"]:
        (cx, cy), (ux, uy), (vx, vy) = slash_frame(P, s, 6)
        L, w = s[1], s[2]
        r.poly([(cx - ux * L / 2, cy - uy * L / 2), (cx - vx * w / 2, cy - vy * w / 2),
                (cx + ux * L / 2, cy + uy * L / 2), (cx + vx * w / 2, cy + vy * w / 2)], "$crumb", stroke="none")


def draw_professional(r, P):
    part(r, "body", [0, 0])
    pts = outline(P, 22)
    rad = [P["rad"], P["rad"], 3, 2] + [6] * 23 + [2, 3]
    rpoly(r, pts, "$crust", rad)
    W, tin, ov, foot = P["W"], P["tin"], P["ov"], P["foot"]
    wt = W - ov
    side = [(-wt + foot + 1.2, -1.2), (wt - foot - 1.2, -1.2), (wt - 1.2, -tin * 0.55), (wt - 1.2, -tin + 4),
            (-wt + 1.2, -tin + 4), (-wt + 1.2, -tin * 0.55)]
    rpoly(r, side, "$side", 2)
    r.poly([(wt - 22, -1.8), (wt - foot - 1.8, -1.8), (wt - 1.8, -tin * 0.55), (wt - 1.8, -tin + 4.6),
            (wt - 14, -tin + 4.6), (wt - 18, -tin * 0.5)], "$side.shade", stroke="none")
    r.poly([(-wt + 1.8, -tin + 4.6), (wt - 14, -tin + 4.6), (wt - 15, -tin + 9), (-wt + 1.8, -tin + 8)],
           "$side.shade", stroke="none")
    rim = [(x - 1.2, y + 1.2) for x, y in dome_pts(P, 40) if x > W * 0.3]
    rim[0] = (W - 1.5, -tin - 1.2)
    n = len(rim) - 1
    inner = []
    for j, (x, y) in enumerate(rim):
        t = 1 - j / n
        inner.append((x - 26 * t ** 0.7, y + 2 * t))
    inner[0] = (W - 30, -tin - 1.2)
    r.poly(rim + inner[::-1][1:], "$crust.shade", stroke="none")
    gx = -W * 0.72
    r.poly([(gx - 6, dome_y(P, gx - 6) + 6), (gx + 8, dome_y(P, gx + 8) + 4.5), (gx + 26, dome_y(P, gx + 26) + 4),
            (gx + 24, dome_y(P, gx + 24) + 7.5), (gx + 8, dome_y(P, gx + 8) + 8.5), (gx - 4, dome_y(P, gx - 4) + 11)],
           "$crust.light", smooth=True, stroke="none")
    for s in P["slash"]:
        r.poly(lens(P, s, 10, 5), "$crumb")
        lo = lens(P, s, 10, 5)
        n = len(lo)
        bottom = lo[n // 2 + 1:] if n > 4 else lo
        (cx, cy), _, (vx, vy) = slash_frame(P, s, 5)
        r.poly([(x - vx * 0.6, y - vy * 0.6) for x, y in bottom] + [(cx + vx * 0.8, cy + vy * 0.8)],
               "$crumb.shade", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Bread", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    meta = dict(META)
    meta["size_cm"] = dict(SIZE_CM)
    r.asset(style=style, **meta)
    look = {"rounded": "chunky soft", "simple": "crisp cut-card", "professional": "clean real-ratio"}[style]
    r.data["description"] = (f"{style.capitalize()} bread, side view: a {look} golden-brown tin loaf with a domed "
                             "top and three cream score cuts.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "bread"),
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
        sheet.save(os.path.join(a.out, f"bread-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
