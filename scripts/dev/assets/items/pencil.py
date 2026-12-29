#!/usr/bin/env python3
""""pencil" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0), the same in every style (one piece: nothing moves);
- ``PROPS``: per style the pencil's length, thickness and segment lengths (point, cone, ferrule, eraser);
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/pencil.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/pencil.py --style simple --save

Side view of a sharpened pencil held at 45 degrees, writing point down on the ground at the left, eraser up at
the right: yellow barrel, bare wood cone, graphite point, silver ferrule, pink eraser.
Rounded = one chunky soft hull, flat colours laid on, a shade facet along the lower side; simple = straight-sided
cut-card segments, zigzag paint edge, one straight-chord shade along the barrel; professional = thin real-ratio
pencil, hex facets (light / main / shade), scalloped paint edge, ridged ferrule, gloss streak.

Local coords: u along the pencil from the point (0) to the eraser end (L), v across it (+ = the lower-right side);
turned to 45 degrees and shifted so the point stands on y 0 and the box centre sits over x 0.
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

META = dict(id="pencil", name="pencil", emoji="270F FE0F", group="objects", subgroup="writing",
            tags=["pencil", "write", "writing", "draw", "edit", "school", "office", "note"], kind="object",
            template="object_rigid", drawn="side", main="yellow", tier=1, aliases=["lead pencil"])

SKELETON = {"body": (None, 0)}

ANGLE = 45.0
GRIP = 0.32  # of its length from the point

PROPS = {
    "rounded": {"L": 168, "T": 40, "g": 15, "c": 46, "fe": 20, "er": 26, "rad": (5, 7, 16)},
    "simple": {"L": 182, "T": 30, "g": 13, "c": 40, "fe": 18, "er": 20, "rad": (1.5, 2, 4)},
    "professional": {"L": 200, "T": 19, "g": 8, "c": 30, "fe": 15, "er": 13, "rad": (1, 1, 4)},
}

COLOURS = {
    "rounded": {"yellow": "#ffd23f", "wood": "#f7c98f", "graphite": "#4a4f5a", "metal": "#b8c4d2",
                "eraser": "#ff8fa3", "line": "#5a3a10"},
    "simple": {"yellow": "#ffd23f", "wood": "#f2c28a", "graphite": "#4a4f5a", "metal": "#b8c4d2",
               "eraser": "#ff8fa3", "line": "#8f6a12"},
    "professional": {"yellow": "#e2b843", "wood": "#e8c79c", "graphite": "#5a5f68", "metal": "#c4cad1",
                     "eraser": "#e08a98", "line": "#5a4618"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Local (u, v) -> rig px: turned to ANGLE, then shifted by off."""

    def __init__(self, off=(0.0, 0.0)):
        a = math.radians(ANGLE)
        self.c, self.s, self.off = math.cos(a), math.sin(a), off

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s + self.off[0], 2), round(-u * self.s + v * self.c + self.off[1], 2)]
                for u, v in pts]


def rpath(pts, rads):
    """SVG path of a polygon with a rounded corner of rads[i] px at point i (quadratic curves)."""
    n, out = len(pts), []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        rad = rads[i]

        def toward(a, b):
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            k = min(rad, d / 2) / d
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        a, b = toward(p1, p0), toward(p1, p2)
        out.append(f"{'M' if not i else 'L'} {a[0]:.2f} {a[1]:.2f} Q {p1[0]:.2f} {p1[1]:.2f} {b[0]:.2f} {b[1]:.2f}")
    return " ".join(out) + " Z"


def hull(P):
    """The silhouette (local): point, cone shoulders, eraser end corners; with each corner's radius."""
    L, T, c = P["L"], P["T"], P["c"]
    rp, rs, re = P["rad"]
    return [(0, 0), (c, -T / 2), (L, -T / 2), (L, T / 2), (c, T / 2)], [rp, rs, re, re, rs]


def cone_w(P, u):
    """Half-width of the cone at u (0 at the point, T / 2 at the shoulder)."""
    return P["T"] / 2 * min(1.0, u / P["c"])


def segs(P):
    L = P["L"]
    fe0 = L - P["er"] - P["fe"]
    return fe0, L - P["er"]


def draw_rounded(r, P, F):
    L, T, c, g = P["L"], P["T"], P["c"], P["g"]
    fe0, er0 = segs(P)
    pts, rads = hull(P)
    r.path(rpath(F(pts), rads), "$yellow")
    r.path(rpath(F([(c + 4, T / 6), (fe0, T / 6), (fe0, T / 2), (c + 4, T / 2)]), [3, 0, 0, 0]), "$yellow.shade",
           stroke="none")
    k = P["rad"][1]
    r.poly(F([(g - 1, -cone_w(P, g - 1)), (c - k, -cone_w(P, c - k)), (c, -T / 2 + 1.5), (c, T / 2 - 1.5),
              (c - k, cone_w(P, c - k)), (g - 1, cone_w(P, g - 1))]), "$wood", stroke="none")
    for k in (-1, 0, 1):
        v = k * T * 0.27
        rr = T / 7
        cx, cy = F([(c, v)])[0]
        r.circle(cx, cy, rr, "$wood", stroke="none")
    r.path(rpath(F([(0, 0), (g, -cone_w(P, g)), (g, cone_w(P, g))]), [P["rad"][0], 1, 1]), "$graphite",
           stroke="none")
    r.poly(F([(fe0, -T / 2), (er0, -T / 2), (er0, T / 2), (fe0, T / 2)]), "$metal", stroke="none")
    for f in (0.33, 0.66):
        u = fe0 + P["fe"] * f
        r.poly(F([(u - 2, -T / 2), (u + 2, -T / 2), (u + 2, T / 2), (u - 2, T / 2)]), "$metal.shade", stroke="none")
    re = P["rad"][2]
    r.path(rpath(F([(er0, -T / 2 + 0.6), (L - 0.6, -T / 2 + 0.6), (L - 0.6, T / 2 - 0.6), (er0, T / 2 - 0.6)]),
                 [0, re, re, 0]), "$eraser", stroke="none")


def draw_simple(r, P, F):
    L, T, c, g = P["L"], P["T"], P["c"], P["g"]
    fe0, er0 = segs(P)
    pts, rads = hull(P)
    r.path(rpath(F(pts), rads), "$yellow")
    cut_a, cut_b = (0, T / 6), (L, T / 6)

    def shaded(face, slot):
        lit, dark = chord_split(face, cut_a, cut_b, least=3)
        if lit:
            r.poly(F(lit), f"${slot}", stroke="none")
        if dark:
            r.poly(F(dark), f"${slot}.shade", stroke="none")

    shaded([(c, -T / 2), (fe0, -T / 2), (fe0, T / 2), (c, T / 2)], "yellow")
    zig, n = [], 3
    for i in range(2 * n + 1):
        v = -T / 2 + T * i / (2 * n)
        zig.append((c + (8 if i % 2 else 0), v))
    shaded([(g - 1, -cone_w(P, g - 1))] + zig + [(g - 1, cone_w(P, g - 1))], "wood")
    r.poly(F([(0, 0), (g, -cone_w(P, g)), (g, cone_w(P, g))]), "$graphite", stroke="none")
    shaded([(fe0, -T / 2), (er0, -T / 2), (er0, T / 2), (fe0, T / 2)], "metal")
    for f in (0.33, 0.66):
        u = fe0 + P["fe"] * f
        r.poly(F([(u - 1.5, -T / 2), (u + 1.5, -T / 2), (u + 1.5, T / 2), (u - 1.5, T / 2)]), "$metal.shade",
               stroke="none")
    k = P["rad"][2]
    shaded([(er0, -T / 2), (L - k, -T / 2), (L, -T / 2 + k), (L, T / 2 - k), (L - k, T / 2), (er0, T / 2)],
           "eraser")


def draw_professional(r, P, F):
    L, T, c, g = P["L"], P["T"], P["c"], P["g"]
    fe0, er0 = segs(P)
    pts, rads = hull(P)
    r.path(rpath(F(pts), rads), "$yellow")
    r.poly(F([(c + 6, T / 6), (fe0, T / 6), (fe0, T / 2), (c + 6, T / 2)]), "$yellow.shade", stroke="none")
    r.poly(F([(c + 6, -T / 2), (fe0, -T / 2), (fe0, -T / 6), (c + 6, -T / 6)]), "$yellow.light", stroke="none")
    r.poly(F([(c + 20, -T / 2 + 2.2), (c + 20 + (fe0 - c) * 0.45, -T / 2 + 2.2),
              (c + 18 + (fe0 - c) * 0.45, -T / 2 + 4.2), (c + 22, -T / 2 + 4.2)]), "#ffffff", stroke="none")
    sc = [(g - 1, -cone_w(P, g - 1))]
    n = 3
    for i in range(2 * n + 1):
        v = -T / 2 + T * i / (2 * n)
        sc.append((c + (5 if i % 2 else 0), v))
    sc.append((g - 1, cone_w(P, g - 1)))
    r.poly(F(sc), "$wood")
    r.poly(F([(g + 2, T / 6 * g / c * 3), (c, T / 6), (c, T / 2 - 0.6), (g + 2, cone_w(P, g + 2) - 0.6)]),
           "$wood.shade", stroke="none")
    r.path(rpath(F([(0, 0), (g, -cone_w(P, g)), (g, cone_w(P, g))]), [P["rad"][0], 0.5, 0.5]), "$graphite")
    r.poly(F([(fe0, -T / 2), (er0, -T / 2), (er0, T / 2), (fe0, T / 2)]), "$metal")
    for f in (0.3, 0.65):
        u = fe0 + P["fe"] * f
        r.poly(F([(u - 1.1, -T / 2 + 0.8), (u + 1.1, -T / 2 + 0.8), (u + 1.1, T / 2 - 0.8), (u - 1.1, T / 2 - 0.8)]),
               "$metal.shade", stroke="none")
    re = P["rad"][2]
    r.path(rpath(F([(er0, -T / 2), (L, -T / 2), (L, T / 2), (er0, T / 2)]), [0, re, re, 0]), "$eraser")
    r.poly(F([(er0 + 1, T / 6), (L - 2.5, T / 6), (L - 3.5, T / 2 - 0.8), (er0 + 1, T / 2 - 0.8)]), "$eraser.shade",
           stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def _make(style, off):
    P = PROPS[style]
    r = Rig("Pencil", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    parent, z = SKELETON["body"]
    F = Frame(off)
    r.part("body", F([(0, 0)])[0], parent=parent, std="body", z=z)
    DRAW[style](r, P, F)
    r.part("tip", F([(0, 0)])[0], parent="body", z=1)
    r.wear("hand_r", "centre", spot=F([(P["L"] * GRIP, 0)])[0])
    return r


def build(style: str) -> Rig:
    probe = _make(style, (0.0, 0.0))
    probe.asset(style=style, size_cm={"h": 14}, **META)
    from src.gallery.visuals import rigs as RG
    x0, y0, x1, y1 = RG.bounds(RG.validate_rig(probe.data)[0])
    r = _make(style, (-(x0 + x1) / 2, -y1))
    h_cm = 19.0 * math.sin(math.radians(ANGLE)) + 0.8
    meta = dict(META)
    meta["size_cm"] = {"h": round(h_cm, 1), "w": round(h_cm * (x1 - x0) / (y1 - y0), 1), "d": 0.8}
    r.asset(style=style, **meta)
    look = {"rounded": "chunky soft toy", "simple": "crisp cut-card", "professional": "clean real-ratio hexagonal"}
    r.data["description"] = (f"{style.capitalize()} {look[style]} pencil at 45 degrees, point down on the ground at "
                             "the left: yellow barrel, bare wood cone, graphite point, silver ferrule, pink eraser. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "pencil"),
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
        sheet.save(os.path.join(a.out, f"pencil-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
