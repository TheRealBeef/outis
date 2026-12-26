#!/usr/bin/env python3
""""shovel" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the wooden shaft with its D grip, pivot at the grip end on the ground) + blade (the steel
  socket and spade blade: another material past the shaft's silhouette, its own part) + load (a heap of soil on
  the blade, drawn only in the state "full") + grip (drawing-less: where a hand holds it), the same in every style;
- ``PROPS``: per style the shaft length / width, the D grip, the socket and the blade's shoulders / tip;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states empty / full + wear hint.

    python scripts/dev/assets/items/shovel.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/shovel.py --style simple --save

Side view of a digging shovel leaning at 42 degrees, D grip on the ground at the lower left, the blade at the
upper right (working end up and right): a long wooden shaft, a steel socket tapering into a pointed spade blade
with flat foot treads on its shoulders. Rounded = a chunky pill shaft, a fat D grip with a round hole and one soft
blade hull, flat, the lower-right side in the shade tone; simple = cut-card straight shaft, a straight-sided D and
a blade with a faceted tip, one straight-chord shade; professional = slim real-ratio shaft, a real blade (treads,
centre ridge), thin colour edges, shade + gloss streak.

Local coords: u along the shaft from the grip end (0) to the blade tip (L), v across it (+ = the lower-right
side); turned to ANGLE, then r.ground() stands the lowest point on y 0 and centres x.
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

META = dict(id="shovel", name="shovel", emoji="1FA8F", group="objects", subgroup="tool",
            tags=["shovel", "spade", "dig", "digging", "garden", "gardening", "tool", "soil", "dirt", "snow"],
            kind="object", template="object_rigid", drawn="side", main="wood", tier=1,
            aliases=["spade", "digging shovel", "garden spade"])

SKELETON = {"body": (None, 0), "blade": ("body", 1), "load": ("blade", 2), "grip": ("body", 3)}

ANGLE = 42.0

PROPS = {
    "rounded": {"L": 220, "T": 17, "Gd": 58, "Gw": 60, "gb": 9, "ga": 9, "S0": 124, "Bs": 148, "Bw": 54,
                "rad": 9, "rt": 8},
    "simple": {"L": 226, "T": 15, "Gd": 50, "Gw": 48, "gb": 8, "ga": 7, "S0": 128, "Bs": 152, "Bw": 52,
               "rad": 3, "rt": 2},
    "professional": {"L": 246, "T": 9, "Gd": 34, "Gw": 30, "gb": 6, "ga": 5, "S0": 148, "Bs": 176, "Bw": 44,
                     "rad": 2, "rt": 1.5},
}

COLOURS = {
    "rounded": {"wood": "#d08a45", "metal": "#b8c4d2", "soil": "#8a5a34", "line": "#5a3214"},
    "simple": {"wood": "#c98a4b", "metal": "#b8c4d2", "soil": "#87593a", "line": "#7a4f26"},
    "professional": {"wood": "#c08a56", "metal": "#a9b0b8", "soil": "#7d5538", "line": "#4d3722"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE_H = 75.0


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


def wood_outline(P):
    """The shaft + D grip (local): the grip bar across u 0, two arms meeting the shaft at u Gd, the shaft up into
    the socket. Returns (outline, hole)."""
    T, Gd, Gw, gb, ga, S0 = P["T"], P["Gd"], P["Gw"], P["gb"], P["ga"], P["S0"]
    top = S0 + 10
    out = [(0, -Gw / 2), (0, Gw / 2), (gb * 0.6, Gw / 2), (Gd, T / 2), (top, T / 2), (top, -T / 2), (Gd, -T / 2),
           (gb * 0.6, -Gw / 2)]
    k = (Gw / 2 - T / 2) / (Gd - gb * 0.6)
    side = Gw / 2 - ga * math.sqrt(1 + k * k)
    hole = [(gb, -side + k * (gb - gb * 0.6)), (gb, side - k * (gb - gb * 0.6)), (Gd - ga * 0.9, 0)]
    return out, hole


def blade_outline(P, n):
    """The socket + blade (local), from the socket's upper-left start round to its lower-right start: points +
    corner radii."""
    T, S0, Bs, Bw, L = P["T"], P["S0"], P["Bs"], P["Bw"], P["L"]
    hw = Bw / 2
    mid = Bs + (L - Bs) * 0.5
    up = bez((mid, -hw * 0.98), (L - 4, -hw * 0.75), (L, 0), n)
    lo = list(reversed(bez((mid, hw * 0.98), (L - 4, hw * 0.75), (L, 0), n)))[1:]
    pts = ([(S0, -T / 2 - 1.5), (Bs - 4, -T * 0.72), (Bs, -hw)] + up + lo
           + [(Bs, hw), (Bs - 4, T * 0.72), (S0, T / 2 + 1.5)])
    rads = ([1, 2, P["rad"]] + [0] * (len(up) - 1) + [P["rt"]] + [0] * len(lo)
            + [P["rad"], 2, 1])
    return pts, rads


def soil_heap(P, n=7):
    """The soil heap (local): on the blade's lower half, lumps poking past the upper-left edge."""
    Bs, Bw, L = P["Bs"], P["Bw"], P["L"]
    hw = Bw / 2
    u0, u1 = Bs + 5, Bs + (L - Bs) * 0.62
    top = []
    for i in range(n + 1):
        t = i / n
        u = u0 + (u1 - u0) * t
        bump = math.sin(math.pi * t) * hw * 0.42 + (hw * 0.08 if i % 2 else 0)
        top.append((u, -hw * 0.75 - bump))
    base = [(u1 + 2, -hw * 0.2), (u1 - 4, hw * 0.55), (u0 + 4, hw * 0.6), (u0, hw * 0.1)]
    return top + base


def soil_blobs(r, P, F):
    """Rounded's soil: a few overlapping round clods (the silhouette outline unites them)."""
    Bs, Bw, L = P["Bs"], P["Bw"], P["L"]
    hw = Bw / 2
    for du, dv, rr in ((0.3, 0.05, 0.56), (0.5, -0.42, 0.5), (0.2, -0.62, 0.42), (0.56, 0.22, 0.42)):
        cx, cy = F.pt(Bs + (L - Bs) * du, hw * dv)
        r.circle(cx, cy, hw * rr, "$soil")


def skeleton(r, P, F):
    r.part("body", F.pt(0, 0), parent=None, std="body", z=0)


def head_part(r, P, F):
    r.part("blade", F.pt(P["Bs"], 0), parent="body", z=1)


def load_part(r, P, F, fill_kw, draw):
    r.part("load", F.pt(P["Bs"] + 20, 0), parent="blade", z=2)
    r.draw("full")
    draw(F(soil_heap(P)), fill_kw)
    r.draw()


def draw_rounded(r, P, F):
    T, Gd, Gw, Bs, Bw, L = P["T"], P["Gd"], P["Gw"], P["Bs"], P["Bw"], P["L"]
    skeleton(r, P, F)
    out, hole = wood_outline(P)
    r.poly(soft(F(out), [8, 8, 6, 8, 0, 0, 8, 6], 56), "$wood", smooth=True,
           holes=[soft(F(hole), [4, 4, 5], 24)])
    band = [(Gd + 4, T * 0.1), (P["S0"] + 6, T * 0.1), (P["S0"] + 6, T / 2 - 3), (Gd + 4, T / 2 - 3)]
    r.poly(soft(F(band), [3, 0, 0, 3], 20), "$wood.shade", stroke="none", smooth=True)
    head_part(r, P, F)
    pts, rads = blade_outline(P, 8)
    r.poly(soft(F(pts), rads, 64), "$metal", smooth=True)
    hw = Bw / 2
    mid = Bs + (L - Bs) * 0.5
    edge = [(mid, hw - 5)] + [(u, v - 5) for u, v in bez((mid, hw * 0.98), (L - 4, hw * 0.75), (L, 0), 6)[1:-1]]
    shade = ([(Bs + 6, hw - 5)] + edge + [(L - 14, 2)]
             + [(u, v * 0.45) for u, v in reversed(edge)] + [(Bs + 6, hw * 0.45)])
    r.poly(soft(F(shade), 4, 40), "$metal.shade", stroke="none", smooth=True)
    load_part(r, P, F, None, lambda pts, _kw: soil_blobs(r, P, F))


def draw_simple(r, P, F):
    T, Bs, Bw, L = P["T"], P["Bs"], P["Bw"], P["L"]
    skeleton(r, P, F)
    out, hole = wood_outline(P)
    r.poly(fillet(F(out), [3, 3, 2, 2, 0, 0, 2, 2], 3), "$wood", holes=[fillet(F(hole), 2, 3)])
    shaft = [(P["Gd"] + 2, -T / 2 + 1.5), (P["S0"] + 8, -T / 2 + 1.5), (P["S0"] + 8, T / 2 - 1.5),
             (P["Gd"] + 2, T / 2 - 1.5)]
    lit, dark = shade_split(shaft, (0, T * 0.12), (L, T * 0.12), least=3)
    if dark:
        r.poly(F(dark), "$wood.shade", stroke="none")
    head_part(r, P, F)
    pts, rads = blade_outline(P, 3)
    r.poly(fillet(F(pts), rads, 3), "$metal")
    inner = [(u - 2 if u > Bs + 10 else u + 2, v * 0.9) for u, v in pts]
    lit, dark = shade_split(inner, (P["S0"], T * 0.05), (L, Bw * 0.06), least=3)
    if dark:
        r.poly(F(dark), "$metal.shade", stroke="none")
    load_part(r, P, F, None, lambda pts, _kw: r.poly(fillet(pts, 2, 3), "$soil"))


def draw_professional(r, P, F):
    T, Gd, Bs, Bw, L, S0 = P["T"], P["Gd"], P["Bs"], P["Bw"], P["L"], P["S0"]
    skeleton(r, P, F)
    out, hole = wood_outline(P)
    r.poly(fillet(F(out), [3, 3, 2, 4, 0, 0, 4, 2], 4), "$wood", holes=[fillet(F(hole), 1.5, 3)])
    r.poly(F([(Gd + 2, T / 2 * 0.2), (S0 + 6, T / 2 * 0.2), (S0 + 6, T / 2 - 0.8), (Gd + 2, T / 2 - 0.8)]),
           "$wood.shade", stroke="none")
    r.poly(F([(Gd + 8, -T / 2 + 1.4), (S0 * 0.75, -T / 2 + 1.4), (S0 * 0.75, -T / 2 + 3.0),
              (Gd + 8, -T / 2 + 3.0)]), "$wood.light", stroke="none")
    head_part(r, P, F)
    pts, rads = blade_outline(P, 10)
    r.poly(fillet(F(pts), rads, 4), "$metal")
    hw = Bw / 2
    r.poly(F([(S0 + 3, T * 0.15), (Bs + (L - Bs) * 0.5, T * 0.15), (L - 10, 1.0), (L - 14, hw * 0.45),
              (Bs + (L - Bs) * 0.5, hw - 1.5), (Bs + 2, hw - 1.5), (Bs - 3, T * 0.6)]), "$metal.shade",
           stroke="none")
    r.poly(F([(Bs + 0.5, -hw + 1), (Bs + 5, -hw + 1), (Bs + 5, -T * 0.8), (Bs + 0.5, -T * 0.8)]), "$metal.light")
    r.poly(F([(Bs + 0.5, T * 0.8), (Bs + 5, T * 0.8), (Bs + 5, hw - 1), (Bs + 0.5, hw - 1)]), "$metal.light")
    r.circle(*F.pt(S0 + 11, 0), 1.8, "$metal.shade", stroke="none")
    r.poly(F([(Bs + 10, -hw + 4), (Bs + (L - Bs) * 0.48, -hw + 4), (Bs + (L - Bs) * 0.48, -hw + 7),
              (Bs + 10, -hw + 7)]), "#ffffff", stroke="none")
    load_part(r, P, F, None, lambda pts, _kw: r.poly(fillet(pts, 3, 4), "$soil"))


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "chunky pill shaft with a fat D grip and one soft pointed blade",
        "simple": "cut-card straight shaft and D grip, a straight-sided blade with a faceted tip, one chord shade",
        "professional": "slim real-ratio shaft and D grip, steel socket, pointed blade with foot treads, thin "
                        "colour edges, gloss streak"}
GRIP_U = 0.45

def build(style: str) -> Rig:
    P, F = PROPS[style], Frame()
    r = Rig("Shovel", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P, F)
    r.part("grip", F.pt(P["L"] * GRIP_U, 0), parent="body", z=3)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": SIZE_H, "w": round(SIZE_H * (x1 - x0) / (y1 - y0), 1), "d": 22.0}, **META)
    r.view("side", {})
    r.state("empty", {"load": {"swap": "plain"}})
    r.state("full", {"load": {"swap": "full"}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} digging shovel leaning at 42 degrees, D grip on the ground: "
                             f"{LOOK[style]}; light-brown wooden shaft and grip, grey steel blade; states empty / "
                             f"full (a heap of soil on the blade). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "shovel"),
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
        sheet.save(os.path.join(a.out, f"shovel-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
