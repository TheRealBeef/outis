#!/usr/bin/env python3
""""axe" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the wooden handle, pivot at the knob end on the ground) + axe_head (the steel head: another
  material sticking out of the handle's silhouette, its own part) + grip (drawing-less: where a hand holds it), the
  same in every style;
- ``PROPS``: per style the handle length / width, the knob, the head's height at the eye, the blade reach, the
  edge's toe / beard flare and the poll;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + wear hint.

    python scripts/dev/assets/items/axe.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/axe.py --style simple --save

Side view of a felling axe leaning at 45 degrees, knob end on the ground at the lower left, head at the upper
right across the handle: the wide curved bit up-left (a bright honed strip along the edge), a short flat poll
down-right. Rounded = a chunky pill handle with a round knob and one soft head hull with a fat round bit, flat, the
underside in the shade tone; simple = cut-card straight handle and a straight-sided head with a faceted edge, one
straight-chord shade; professional = slim real-ratio handle with a flared knob, real head (narrow cheek, flared
bit, honed bevel), thin colour edges, shade + gloss streak.

Local coords: u along the handle from the knob end (0) to the top (L), v across it (+ = the lower-right side);
turned to 45 degrees, then r.ground() stands the lowest point on y 0 and centres x.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, fillet, shade_split, soft  # noqa: E402

META = dict(id="axe", name="axe", emoji="1FA93", group="objects", subgroup="tool",
            tags=["axe", "hatchet", "tool", "chop", "wood", "lumberjack", "firewood", "forest", "cut"],
            kind="object", template="object_rigid", drawn="side", main="wood", tier=1,
            aliases=["hatchet", "felling axe", "wood axe"])

SKELETON = {"body": (None, 0), "axe_head": ("body", 1), "grip": ("body", 2)}

ANGLE = 45.0

PROPS = {
    "rounded": {"L": 140, "T": 22, "Tk": 32, "Hh": 28, "Pv": 10, "Bv": 58, "Bu": 22, "Bd": 28, "wst": 0.36,
                "bulge": 12, "ew": 11, "rad": 7, "rt": 6},
    "simple": {"L": 150, "T": 20, "Tk": 27, "Hh": 26, "Pv": 11, "Bv": 60, "Bu": 22, "Bd": 28, "wst": 0.36,
               "bulge": 10, "ew": 11, "rad": 3, "rt": 2},
    "professional": {"L": 182, "T": 13, "Tk": 19, "Hh": 19, "Pv": 8, "Bv": 50, "Bu": 15, "Bd": 20, "wst": 0.34,
                     "bulge": 8, "ew": 6, "rad": 2, "rt": 1.2},
}

COLOURS = {
    "rounded": {"wood": "#d08a45", "metal": "#b8c4d2", "edge": "#eef3f8", "line": "#5a3214"},
    "simple": {"wood": "#c98a4b", "metal": "#b8c4d2", "edge": "#eef2f6", "line": "#7a4f26"},
    "professional": {"wood": "#c08a56", "metal": "#a9b0b8", "edge": "#dde2e7", "line": "#4d3722"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE_H = 50.0


class Frame:
    """Local (u, v) -> rig px: turned to ANGLE."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [(round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2)) for u, v in pts]

    def pt(self, u, v):
        return list(self([(u, v)])[0])


def bez(p0, c, p1, n):
    """n + 1 points of a quadratic curve p0 -> p1 (c the control), both ends included."""
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1]) for t in (i / n for i in range(n + 1))]


def edge_arc(P, n):
    """The cutting edge (local) from the beard tip to the toe tip, bulging out (-v)."""
    L, Hh, Bv, Bu, Bd = P["L"], P["Hh"], P["Bv"], P["Bu"], P["Bd"]
    lo = L - Hh
    beard, toe = (lo - Bd, -Bv + 4), (L + Bu, -Bv + 4)
    return bez(beard, ((beard[0] + toe[0]) / 2, -Bv - P["bulge"]), toe, n)


def head_outline(P, n=8):
    """The head (local), from the poll's top corner round: points + corner radii (one per point)."""
    L, T, Hh, Pv, Bv, wst = P["L"], P["T"], P["Hh"], P["Pv"], P["Bv"], P["wst"]
    lo = L - Hh
    arc = edge_arc(P, n)
    pin = Hh * 0.14
    pts = ([(L, T / 2 + Pv), (lo, T / 2 + Pv), (lo, -T / 2), (lo + pin, -Bv * wst)]
           + arc
           + [(L - pin, -Bv * wst), (L, -T / 2)])
    rads = [P["rad"], P["rad"], P["rad"] * 0.6, P["rad"] * 1.6] + [P["rt"]] + [0] * (len(arc) - 2) + [P["rt"]] \
        + [P["rad"] * 1.6, P["rad"] * 0.6]
    return pts, rads


def edge_strip(P, n, pad, w):
    """The honed strip along the edge (local): from the outline (pad inside it) w deep, tapering at both ends."""
    arc = edge_arc(P, n)[1:-1]
    out, inn = [], []
    k = len(arc) - 1
    for i, (u, v) in enumerate(arc):
        t = i / k if k else 0.5
        taper = math.sin(math.pi * (0.08 + 0.84 * t)) ** 0.35
        out.append((u, v + pad))
        inn.append((u, v + pad + w * taper))
    out[0] = (out[0][0] + 3, out[0][1] + 2)
    out[-1] = (out[-1][0] - 3, out[-1][1] + 2)
    return out + list(reversed(inn))


def handle_outline(P):
    """The handle (local): knob end (u 0, width Tk) narrowing to the shaft (width T), up into the head."""
    L, T, Tk, Hh = P["L"], P["T"], P["Tk"], P["Hh"]
    top = L - Hh * 0.35
    return [(0, -Tk / 2), (Tk * 0.45, -Tk / 2), (Tk * 1.1, -T / 2), (top, -T / 2),
            (top, T / 2), (Tk * 1.1, T / 2), (Tk * 0.45, Tk / 2), (0, Tk / 2)]


def skeleton(r, P, F):
    r.part("body", F.pt(0, 0), parent=None, std="body", z=0)


def head_part(r, P, F):
    r.part("axe_head", F.pt(P["L"] - P["Hh"] / 2, 0), parent="body", z=1)


def draw_rounded(r, P, F):
    L, T, Tk, Hh = P["L"], P["T"], P["Tk"], P["Hh"]
    skeleton(r, P, F)
    hp = handle_outline(P)
    r.poly(soft(F(hp), [Tk / 2 - 1, 8, 10, 0, 0, 10, 8, Tk / 2 - 1], 44), "$wood", smooth=True)
    band = [(Tk * 1.2, T * 0.12), (L - Hh - 4, T * 0.12), (L - Hh - 4, T / 2 - 3), (Tk * 1.2, T / 2 - 3)]
    r.poly(soft(F(band), [3, 0, 0, 3], 20), "$wood.shade", stroke="none", smooth=True)
    head_part(r, P, F)
    pts, rads = head_outline(P, n=8)
    r.poly(soft(F(pts), rads, 60), "$metal", smooth=True)
    lo = L - Hh
    under = [(lo + 3, T / 2 + P["Pv"] - 3), (lo + Hh * 0.32, T / 2 + P["Pv"] - 3), (lo + Hh * 0.32, -T / 2 - 2),
             (lo + Hh * 0.14 + 4, -P["Bv"] * P["wst"]), (lo + 6, -P["Bv"] * P["wst"]), (lo + 3, -T / 2)]
    r.poly(soft(F(under), [3, 2, 2, 2, 3, 3], 24), "$metal.shade", stroke="none", smooth=True)
    r.poly(F(edge_strip(P, 10, 4.5, P["ew"])), "$edge", stroke="none", smooth=True)


def draw_simple(r, P, F):
    L, T, Tk, Hh = P["L"], P["T"], P["Tk"], P["Hh"]
    skeleton(r, P, F)
    hp = handle_outline(P)
    r.poly(fillet(F(hp), [3, 2, 2, 0, 0, 2, 2, 3], 3), "$wood")
    inner = [(max(u, 2.0), v * 0.92) for u, v in hp]
    lit, dark = shade_split(inner, (0, Tk / 7), (L, T / 7), least=3)
    if dark:
        r.poly(F(dark), "$wood.shade", stroke="none")
    head_part(r, P, F)
    pts, rads = head_outline(P, n=4)
    r.poly(fillet(F(pts), rads, 3), "$metal")
    lo = L - Hh
    inner = [(u + (1.6 if u < (lo + L) / 2 else -1.6), v) for u, v in pts]
    lit, dark = shade_split(inner, (lo + Hh * 0.34, P["Pv"] + T), (lo + Hh * 0.2, -P["Bv"] - 12), least=3)
    if dark:
        r.poly(F(dark), "$metal.shade", stroke="none")
    strip = edge_strip(P, 4, 4.0, P["ew"])
    r.poly(F(strip), "$edge", stroke="none")


def draw_professional(r, P, F):
    L, T, Tk, Hh = P["L"], P["T"], P["Tk"], P["Hh"]
    skeleton(r, P, F)
    hp = handle_outline(P)
    r.poly(fillet(F(hp), [5, 6, 8, 0, 0, 8, 6, 5], 5), "$wood")
    r.poly(F([(Tk * 1.2, T / 2 * 0.25), (L - Hh - 2, T / 2 * 0.25), (L - Hh - 2, T / 2 - 0.8),
              (Tk * 1.2, T / 2 - 0.8), (Tk * 0.7, T / 2 + (Tk - T) * 0.3)]), "$wood.shade", stroke="none")
    r.poly(F([(Tk * 1.4, -T / 2 + 1.6), (L * 0.6, -T / 2 + 1.6), (L * 0.6, -T / 2 + 3.6),
              (Tk * 1.4, -T / 2 + 3.6)]), "$wood.light", stroke="none")
    head_part(r, P, F)
    pts, rads = head_outline(P, n=10)
    r.poly(fillet(F(pts), rads, 4), "$metal")
    lo = L - Hh
    r.poly(F([(lo + 0.8, T / 2 + P["Pv"] - 0.8), (lo + Hh * 0.28, T / 2 + P["Pv"] - 0.8),
              (lo + Hh * 0.28, -T / 2 - 1), (lo + Hh * 0.14 + 2.5, -P["Bv"] * P["wst"] + 1),
              (lo + Hh * 0.14 + 0.8, -P["Bv"] * P["wst"] + 1), (lo + 0.8, -T / 2)]), "$metal.shade",
           stroke="none")
    r.poly(F(edge_strip(P, 12, 1.2, P["ew"])), "$edge")
    r.poly(F([(L - 2.2, -T / 2 - 2), (L - 2.2, -P["Bv"] * 0.42), (L - 4.6, -P["Bv"] * 0.4),
              (L - 4.6, -T / 2 - 2.5)]), "#ffffff", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "chunky pill handle with a round knob and a soft head with a fat round bit",
        "simple": "cut-card tapered handle and a straight-sided head with a faceted edge, one chord shade",
        "professional": "slim real-ratio handle with a flared knob, narrow cheek and flared bit with a honed "
                        "bevel, thin colour edges, gloss streak"}
GRIP_U = 0.3

def build(style: str) -> Rig:
    P, F = PROPS[style], Frame()
    r = Rig("Axe", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P, F)
    r.part("grip", F.pt(P["L"] * GRIP_U, 0), parent="body", z=2)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": SIZE_H, "w": round(SIZE_H * (x1 - x0) / (y1 - y0), 1), "d": 3.0}, **META)
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} felling axe leaning at 45 degrees, knob end on the ground: "
                             f"{LOOK[style]}; light-brown wooden handle, grey steel head with a bright honed edge. "
                             + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "axe"),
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
        sheet.save(os.path.join(a.out, f"axe-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
