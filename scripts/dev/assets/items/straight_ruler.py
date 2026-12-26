#!/usr/bin/env python3
"""Straight ruler in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the flat yellow strip, one piece: tick marks along the upper measuring edge, the
  strip's thickness showing as a shade band along the lower edge, a hanging hole at the far end) + grip
  (drawing-less, near the lower end: where a hand holds it);
- ``PROPS``: proportions per style (length, width, corner radius, tick count / sizes, hole);
- ``draw_<style>(r, P, F)``: that style's own shapes, drawn along the ruler (u from the low end to the high end,
  v across it, + = the lower-right side) and turned by ``F`` to lean 40 degrees, up and right;
- ``build(style)``: skeleton + drawing + metadata + view, grounded with ``r.ground()``, held with ``r.wear``.

    python scripts/dev/assets/items/straight_ruler.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/straight_ruler.py --style simple --save

Holdable: a person holds it by the ``grip`` part in the right hand (asset.wear; attach {"to": <person>}).
Light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, even, fillet, shade_split  # noqa: E402

META = dict(id="straight_ruler", name="straight ruler", emoji="1F4CF", group="objects", subgroup="office",
            tags=["ruler", "straight ruler", "measure", "measuring", "length", "school", "office", "geometry",
                  "holdable"], kind="object", template="object_rigid", drawn="side", main="wood", tier=1,
            aliases=["ruler", "rule"])

SKELETON = {"body": (None, 0, "body"), "grip": ("body", 1, None)}

ANGLE = 40.0
REAL_CM = 30.0

PROPS = {
    "rounded": {"L": 214, "W": 46, "rad": 15, "n": 9, "tw": 5.5, "ts": 0.26, "tl": 0.44, "every": 4,
                "m": 22, "ed": 0.2, "hole": 11, "hu": 26},
    "simple": {"L": 226, "W": 38, "rad": 5, "n": 13, "tw": 3.6, "ts": 0.24, "tl": 0.44, "every": 4,
               "m": 16, "ed": 0.2, "hole": 7.5, "hu": 19},
    "professional": {"L": 240, "W": 30, "rad": 3, "n": 29, "tw": 1.8, "ts": 0.2, "tl": 0.42, "every": 5,
                     "m": 12, "ed": 0.16, "hole": 3.8, "hu": 11},
}

COLOURS = {
    "rounded": {"wood": "#ffd23f", "edge": "#f0b040", "mark": "#5a3a10", "line": "#5a3a10"},
    "simple": {"wood": "#ffd23f", "edge": "#f0a830", "mark": "#6e5010", "line": "#8f6a12"},
    "professional": {"wood": "#e2b843", "edge": "#c99a2e", "mark": "#4a3a14", "line": "#5a4618"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Local (u along the ruler, v across it) -> rig px, turned to ANGLE (u points up and right)."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2)] for u, v in pts]

    def pt(self, u, v=0.0):
        return self([(u, v)])[0]


def joints(P, F):
    return {"body": F.pt(P["L"] / 2, 0), "grip": F.pt(P["L"] * 0.28, 0)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def strip(P, inset=0.0):
    L, W = P["L"], P["W"]
    return [(inset, -W / 2 + inset), (L - inset, -W / 2 + inset), (L - inset, W / 2 - inset), (inset, W / 2 - inset)]


def hole_ring(P, F, n):
    """The hanging hole (rig px), n points, counter to the hull's winding."""
    if not P["hole"]:
        return None
    cu = P["L"] - P["hu"]
    return F([(cu + P["hole"] * math.cos(-math.tau * i / n), P["hole"] * math.sin(-math.tau * i / n))
              for i in range(n)])


def ticks(P):
    """(u, length) of every tick along the upper edge, low end first."""
    L, n = P["L"], P["n"]
    u0, u1 = P["m"], L - P["hu"] - P["hole"] - P["m"] * 0.6
    step = (u1 - u0) / (n - 1)
    return [(u0 + i * step, P["W"] * (P["tl"] if i % P["every"] == 0 else P["ts"])) for i in range(n)]


def tick_quad(P, u, ln, start, w=None):
    w = w or P["tw"]
    v0 = -P["W"] / 2 + start
    return [(u - w / 2, v0), (u + w / 2, v0), (u + w / 2, v0 + ln), (u - w / 2, v0 + ln)]


# ── rounded: one chunky soft hull, a soft shade band along the lower edge (the strip's thickness), fat
# round-ended ticks, a big hanging hole ──

def draw_rounded(r, P, F):
    part(r, J_CUR, "body")
    hull = F(even(fillet(strip(P), P["rad"], 8), 3))
    hole = hole_ring(P, F, 20)
    r.poly(hull, "$wood", smooth=True, holes=[hole] if hole else None)
    W, L, ed = P["W"], P["L"], P["ed"] * P["W"]
    band = [(4, W / 2 - ed), (L - 4, W / 2 - ed), (L - 4, W / 2 - 4), (4, W / 2 - 4)]
    r.poly(F(even(fillet(band, [3, 3, 9, 9], 5), 3)), "$edge", smooth=True, stroke="none")
    for u, ln in ticks(P):
        q = tick_quad(P, u, ln, 5)
        r.poly(F(even(fillet(q, P["tw"] / 2 - 0.2, 4), 1.5)), "$mark", smooth=True, stroke="none")
    part(r, J_CUR, "grip")


def draw_simple(r, P, F):
    part(r, J_CUR, "body")
    hull = F(fillet(strip(P), P["rad"], 3))
    hole = hole_ring(P, F, 16)
    r.poly(hull, "$wood", holes=[hole] if hole else None)
    W, L = P["W"], P["L"]
    k = W / 2 - P["ed"] * W
    lit, dark = shade_split(hull, F.pt(-10, k - 3), F.pt(L + 10, k + 3), least=5)
    if dark:
        r.poly([list(p) for p in dark], "$wood.shade", stroke="none")
    for u, ln in ticks(P):
        r.poly(F(tick_quad(P, u, ln, 3.5)), "$mark", stroke="none")
    part(r, J_CUR, "grip")


def draw_professional(r, P, F):
    part(r, J_CUR, "body")
    hull = F(fillet(strip(P), P["rad"], 3))
    hole = hole_ring(P, F, 18)
    r.poly(hull, "$wood", holes=[hole] if hole else None)
    W, L, ed = P["W"], P["L"], P["ed"] * P["W"]
    r.poly(F(fillet([(1.2, W / 2 - ed), (L - 1.2, W / 2 - ed), (L - 1.2, W / 2 - 1.2), (1.2, W / 2 - 1.2)],
                    [0, 0, 2, 2], 3)), "$wood.shade", stroke="none")
    r.poly(F([(L * 0.32, W * 0.06), (L * 0.66, W * 0.06), (L * 0.65, W * 0.16), (L * 0.33, W * 0.16)]),
           "$wood.light", stroke="none")
    for u, ln in ticks(P):
        r.poly(F(tick_quad(P, u, ln, 1.6)), "$mark", stroke="none")
    part(r, J_CUR, "grip")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
J_CUR: dict = {}


def build(style: str) -> Rig:
    """One style of the straight ruler: the shared skeleton and metadata, that style's drawing and view."""
    global J_CUR
    P = PROPS[style]
    F = Frame()
    J_CUR = joints(P, F)
    r = Rig("Straight ruler", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, P, F)
    r.view("side", {})
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_CM / P["L"]
    r.asset(size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 0.3})
    look = {"rounded": "chunky toy", "simple": "crisp cut-card", "professional": "clean real-ratio"}
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} {look[style]} straight ruler leaning 40 degrees, up and right: a flat yellow strip "
        "with dark tick marks along the upper measuring edge (long ones every few), its thickness as a darker band "
        "along the lower edge and a hanging hole at the high end. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "straight_ruler"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"straight_ruler-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
