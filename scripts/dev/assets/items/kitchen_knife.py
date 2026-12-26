#!/usr/bin/env python3
""""kitchen knife" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the steel blade with its bolster, pivot at the handle's butt on the ground) + handle
  (the wooden handle: another material sticking out of the blade's silhouette, its own part), the same in every
  style;
- ``PROPS``: per style the length, handle length / width, blade height and the tip's drop;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/kitchen_knife.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/kitchen_knife.py --style simple --save

Side view of a chef knife leaning at 40 degrees like the emoji (lean rule for long thin things): handle at the lower
left with its butt on the ground, point up and right; straight spine on the upper-left side, the edge (lower right)
curving up to the point. Rounded = one soft blade hull and a chunky pill handle with round rivets, flat, the edge
band and the handle's underside in the shade tone; simple = cut-card blade (straight spine, faceted belly) and a
square-ended handle, one straight-chord shade each; professional = slim real-ratio chef knife, bolster, ground
bevel along the edge, three rivets, thin colour edges, shade + white gloss streak along the spine.

Local coords: u along the knife from the butt (0) to the point (L), v across it (+ = the edge side, lower right);
turned to 40 degrees, then r.ground() stands the lowest point on y 0 and centres x. Food default motion (pulse)
comes from the items rules; no states (a knife has no moving part).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, soft, spline  # noqa: E402

META = dict(id="kitchen_knife", name="kitchen knife", emoji="1F52A", group="food_drink", subgroup="dishware",
            tags=["knife", "kitchen knife", "chef knife", "cook", "cooking", "cut", "chop", "slice", "kitchen",
                  "blade", "utensil"],
            kind="object", template="object_rigid", drawn="side", main="metal", tier=1,
            aliases=["chef knife", "hocho", "cooking knife"])

SKELETON = {"body": (None, 0), "handle": ("body", 1)}

ANGLE = 40.0
REAL_L = 33.0

PROPS = {
    "rounded": {"L": 196, "Lh": 74, "Hw": 28, "Bw": 46, "td": 15, "bol": 10, "rv": 3.6},
    "simple": {"L": 204, "Lh": 72, "Hw": 23, "Bw": 41, "td": 13, "bol": 9, "rv": 3.2},
    "professional": {"L": 214, "Lh": 76, "Hw": 18, "Bw": 34, "td": 10, "bol": 8, "rv": 2.2},
}

COLOURS = {
    "rounded": {"metal": "#b8c4d2", "wood": "#c0703a", "line": "#2f3a48"},
    "simple": {"metal": "#b8c4d2", "wood": "#a8673a", "line": "#55606e"},
    "professional": {"metal": "#c4cad1", "wood": "#7a4a2c", "line": "#4b525b"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Local (u, v) -> rig px: turned to ANGLE (before r.ground() moves the whole drawing)."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2)] for u, v in pts]

    def pt(self, u, v):
        return self([(u, v)])[0]


def bez(p0, c, p1, n):
    """n points of a quadratic curve p0 -> p1 (c the control), p0 left out."""
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1]) for t in (i / n for i in range(1, n + 1))]


def anchors(P):
    """Shared landmarks (local): spine line, heel edge line, the point, the edge's belly start."""
    L, Lh, Hw, Bw, td, bol = (P[k] for k in ("L", "Lh", "Hw", "Bw", "td", "bol"))
    vs = -Hw / 2
    ve = vs + Bw
    tip = (L, vs + td)
    belly = (Lh + bol + (L - Lh - bol) * 0.36, ve)
    return vs, ve, tip, belly


def belly_curve(P, n):
    """The edge's belly (local), belly start -> point, n points (the start left out): one shared curve each style
    samples its own way (rounded smooth, simple a few facets, professional fine)."""
    vs, ve, tip, belly = anchors(P)
    return bez(belly, (belly[0] + (tip[0] - belly[0]) * 0.5, ve), tip, n)


def spine_drop(P):
    """Where the straight spine starts to drop to the point (u)."""
    return P["L"] * 0.72


def draw_rounded(r, P, F):
    L, Lh, Hw, Bw, bol, rv = (P[k] for k in ("L", "Lh", "Hw", "Bw", "bol", "rv"))
    vs, ve, tip, belly = anchors(P)
    r.part("body", F.pt(0, 0), parent=None, std="body", z=0)
    heel = Lh + bol
    edge = belly_curve(P, 6)
    sd = spine_drop(P)
    blade = ([(Lh - 10, vs + 1), (Lh + 2, vs - 2), (sd, vs - 2), (sd + (L - sd) * 0.6, vs + P["td"] * 0.35), tip]
             + list(reversed(edge[:-1])) + [belly, (heel + 6, ve), (heel, ve - 6), (heel - 2, Hw / 2 + 3),
                                            (Lh - 10, Hw / 2 - 2)])
    rads = [4, 5, 20, 14, 4] + [8] * (len(edge) - 1) + [10, 12, 6, 6, 4]
    r.poly(F(soft(blade, rads, 48)), "$metal", smooth=True)
    low = [(heel + 7, ve - 0.5), belly] + [(u, v - 0.5) for u, v in edge[:-2]]
    top = [(u - 2.5 * k / len(low), v - 9 * (1 - 0.75 * k / len(low))) for k, (u, v) in enumerate(low)]
    r.poly(F(soft(low + list(reversed(top)), 3, 32)), "$metal.shade", smooth=True, stroke="none")
    r.part("handle", F.pt(Lh, 0), parent="body", z=1)
    grip = [(0, -Hw / 2 + 1), (Lh * 0.5, -Hw / 2), (Lh + 2, -Hw / 2), (Lh + 2, Hw / 2), (Lh * 0.45, Hw / 2 + 1),
            (4, Hw / 2 + 4), (-2, Hw / 2 - 2)]
    r.poly(F(soft(grip, [10, 4, 4, 4, 6, 8, 8], 36)), "$wood", smooth=True)
    sh = [(5, Hw / 2 - 5), (Lh * 0.45, Hw / 2 - 6), (Lh, Hw / 2 - 6), (Lh, Hw / 2 - 0.5),
          (Lh * 0.45, Hw / 2 + 0.5), (5, Hw / 2 + 2.5)]
    r.poly(F(soft(sh, 2, 20)), "$wood.shade", smooth=True, stroke="none")
    for u in (Lh * 0.28, Lh * 0.68):
        c = F.pt(u, -1.5)
        r.circle(c[0], c[1], rv, "$metal", stroke="none")


def draw_simple(r, P, F):
    L, Lh, Hw, Bw, bol, rv = (P[k] for k in ("L", "Lh", "Hw", "Bw", "bol", "rv"))
    vs, ve, tip, belly = anchors(P)
    r.part("body", F.pt(0, 0), parent=None, std="body", z=0)
    heel = Lh + bol
    facets = list(reversed(belly_curve(P, 3)[:-1]))
    sd = spine_drop(P)
    blade = [(Lh - 8, vs), (sd, vs), tip] + facets + [belly, (heel + 4, ve), (heel, ve - 5), (heel, Hw / 2),
                                                     (Lh - 8, Hw / 2)]
    r.poly(F(blade), "$metal")
    inner = [(Lh - 6, vs + 1.5), (sd, vs + 1.5), (L - 8, tip[1] + 0.5)] + facets + [
        belly, (heel + 4, ve - 1.5), (heel + 1.5, ve - 5), (heel + 1.5, Hw / 2 - 1.5), (Lh - 6, Hw / 2 - 1.5)]
    lit, dark = chord_split(inner, (heel, ve - Bw * 0.34), (L - 4, tip[1] + 1), least=3)
    if dark:
        r.poly(F(dark), "$metal.shade", stroke="none")
    r.part("handle", F.pt(Lh, 0), parent="body", z=1)
    grip = [(0, -Hw / 2 - 1), (Lh + 1, -Hw / 2), (Lh + 1, Hw / 2), (0, Hw / 2 + 2)]
    from outis_anim import fillet
    r.poly(F(fillet(grip, [3, 1, 1, 3], 3)), "$wood")
    lit, dark = chord_split([(1.5, -Hw / 2), (Lh - 0.5, -Hw / 2 + 1), (Lh - 0.5, Hw / 2 - 1.5),
                             (1.5, Hw / 2 + 0.5)], (0, Hw * 0.18), (Lh, Hw * 0.12), least=3)
    if dark:
        r.poly(F(dark), "$wood.shade", stroke="none")
    for u in (Lh * 0.28, Lh * 0.68):
        cu, cv = u, -2.5
        octo = [(cu + rv * math.cos(math.radians(22.5 + 45 * k)), cv + rv * math.sin(math.radians(22.5 + 45 * k)))
                for k in range(8)]
        r.poly(F(octo), "$metal", stroke="none")


def draw_professional(r, P, F):
    L, Lh, Hw, Bw, bol, rv = (P[k] for k in ("L", "Lh", "Hw", "Bw", "bol", "rv"))
    vs, ve, tip, belly = anchors(P)
    r.part("body", F.pt(0, 0), parent=None, std="body", z=0)
    heel = Lh + bol
    edge = [belly] + belly_curve(P, 16)
    sd = spine_drop(P)
    spine = spline([(sd - 10, vs - 1), (sd, vs - 1), (sd + (L - sd) * 0.55, vs + P["td"] * 0.3), tip], per=5,
                   closed=False)[2:-1]
    blade = ([(Lh - 6, vs + 0.5), (Lh + 1, vs - 1)] + spine + [tip]
             + list(reversed(edge[1:-1])) + [belly, (heel + 3, ve), (heel + 0.5, ve - 3), (heel - 1, Hw / 2 + 2),
                                             (Lh - 6, Hw / 2 - 1)])
    r.poly(F(blade), "$metal")
    bev_low = [(heel + 4, ve - 1.0), belly] + [(u, v - 0.8) for u, v in edge[1:-3]]
    bev_top = [(u - 1.5 * k / len(bev_low), v - 6.5 * (1 - 0.7 * k / len(bev_low))) for k, (u, v) in
               enumerate(bev_low)]
    r.poly(F(bev_low + list(reversed(bev_top))), "$metal.shade", stroke="none")
    r.poly(F([(heel - 0.5, vs + 1), (heel + 1.8, vs + 1), (heel + 1.8, Hw / 2 + 1), (heel - 0.5, Hw / 2 + 1)]),
           "$metal.shade", stroke="none")
    r.poly(F([(heel + 10, vs + 3), (L * 0.66, vs + 2.6), (L * 0.66, vs + 4.6), (heel + 10, vs + 5.6)]), "#ffffff",
           stroke="none")
    r.part("handle", F.pt(Lh, 0), parent="body", z=1)
    grip = spline([(1, -Hw / 2 + 0.5), (Lh * 0.5, -Hw / 2), (Lh + 1, -Hw / 2 + 0.5), (Lh + 1, Hw / 2 - 0.5),
                   (Lh * 0.5, Hw / 2 + 0.5), (6, Hw / 2 + 3.5), (-1, Hw / 2 - 1), (-1.5, 0)], per=5)
    r.poly(F(grip), "$wood")
    r.poly(F([(4, Hw / 2 - 3.5), (Lh * 0.5, Hw / 2 - 3.2), (Lh, Hw / 2 - 3.2), (Lh, Hw / 2 - 1.2),
              (Lh * 0.5, Hw / 2 - 0.8), (6, Hw / 2 + 1.5)]), "$wood.shade", stroke="none")
    r.poly(F([(8, -Hw / 2 + 2), (Lh * 0.9, -Hw / 2 + 1.8), (Lh * 0.9, -Hw / 2 + 3.4), (8, -Hw / 2 + 3.6)]),
           "$wood.light", stroke="none")
    for u in (Lh * 0.2, Lh * 0.5, Lh * 0.8):
        c = F.pt(u, -0.5)
        r.circle(c[0], c[1], rv, "$metal", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "one soft blade hull and a chunky pill handle with round rivets, flat, edge band shaded",
        "simple": "cut-card blade with a faceted belly and a square-ended handle, one chord shade each",
        "professional": "slim real-ratio chef knife with a bolster, ground bevel, three rivets and a gloss streak"}


def _make(style):
    r = Rig("Kitchen knife", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, PROPS[style], Frame())
    r.ground()
    return r


def _size():
    """size_cm from the middle style (simple): real length REAL_L, drawn box at the lean."""
    r = _make("simple")
    from src.gallery.visuals import rigs as RG
    r.asset(style="simple", size_cm={"h": 1}, **META)
    x0, y0, x1, y1 = RG.bounds(RG.validate_rig(r.data)[0])
    k = REAL_L / PROPS["simple"]["L"]
    return {"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 2.0}


def build(style: str) -> Rig:
    r = _make(style)
    r.asset(style=style, size_cm=_size(), **META)
    r.data["description"] = (f"{style.capitalize()} chef's kitchen knife leaning at 40 degrees, handle butt on the "
                             f"ground, point up and right: {LOOK[style]}; silver steel blade, brown wooden handle.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "kitchen_knife"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"kitchen_knife-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
