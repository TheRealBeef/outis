#!/usr/bin/env python3
"""Spoon in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the whole spoon, bowl + neck + handle in one piece of metal), the same in every style;
- ``PROPS``: proportions per style (length, bowl length / width, neck and handle-end widths);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the wooden colour variant.

    python scripts/dev/assets/items/spoon.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/spoon.py --style simple --save

A table spoon seen from above (its long face), leaning 40 degrees like the other long thin objects: the bowl (the
working end) up on the right, the handle running down to the lower left, its end on the ground. Rounded = one
soft chunky hull (fat egg bowl, thick handle), flat, a soft shade crescent in the bowl's hollow; simple = a
faceted 12-sided bowl and a straight-sided tapered handle, one straight-chord shade per piece; professional =
real-ratio smooth contour (slim neck, handle flaring to a rounded end), hard shade in the hollow, a white gloss
streak on the bowl and a light streak along the handle.

Rig coords: y down, ground at y 0, x 0 under the drawing's centre (r.ground()); light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, even  # noqa: E402

META = dict(id="spoon", name="spoon", emoji="1F944", group="food_drink", subgroup="dishware",
            tags=["spoon", "cutlery", "tableware", "teaspoon", "tablespoon", "eat", "soup", "stir", "kitchen"],
            kind="object", template="object_rigid", drawn="side", main="metal", tier=1,
            aliases=["teaspoon", "tablespoon", "soup spoon"])
REAL_LENGTH_CM = 18.0
LEAN = 40.0

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"L": 190, "bowl": (72, 58), "neck": 15, "end": 26},
    "simple": {"L": 192, "bowl": (70, 52), "neck": 12, "end": 22, "cut": 3.0},
    "professional": {"L": 196, "bowl": (66, 44), "neck": 7, "end": 17},
}
_a = math.radians(LEAN)
D = (-math.sin(_a), math.cos(_a))
N = (math.cos(_a), math.sin(_a))


def at(u, v=0.0):
    """Axis frame -> rig px (before r.ground()): u along the spoon from the bowl tip, v across it."""
    return (round(u * D[0] + v * N[0], 2), round(u * D[1] + v * N[1], 2))


def joints(P):
    return {"body": at(P["L"] * 0.45)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def bowl_half(u, P, egg=0.12):
    """Half-width of the bowl at u (0 at the tip): an egg, widest a little towards the tip."""
    B, W = P["bowl"]
    if u <= 0 or u >= B:
        return 0.0
    t = u / B
    t = t ** (1 + egg) if t < 1 else t
    return W / 2 * math.sqrt(max(0.0, 1 - (2 * t - 1) ** 2))


def handle_half(u, P, flare=1.6):
    """Half-width of the neck / handle at u: the neck at the bowl's end, flaring towards the handle end."""
    B, _W = P["bowl"]
    L, n, e = P["L"], P["neck"] / 2, P["end"] / 2
    k = min(1.0, max(0.0, (u - B) / (L - e - B)))
    return n + (e - n) * k ** flare


def outline(P, step=3.0, flare=1.6):
    """The whole spoon's contour (one hull): bowl egg, a smooth neck, handle flaring to a round end."""
    B, _W = P["bowl"]
    L, e = P["L"], P["end"] / 2
    us = [B * (1 - math.cos(math.pi * i / 40)) / 2 for i in range(1, 41)]
    us += [B + (L - e - B) * i / 30 for i in range(1, 31)]
    side = []
    for u in us:
        h = max(bowl_half(u, P), handle_half(u, P, flare) if u > B * 0.55 else 0.0)
        side.append((u, h))
    cap = [(L - e + e * math.sin(math.radians(a)), e * math.cos(math.radians(a))) for a in range(15, 166, 15)]
    pts = [at(0.0, 0.0)] + [at(u, -h) for u, h in side] + [at(u, -v) for u, v in cap] + \
        [at(u, h) for u, h in reversed(side)]
    return even(pts, step)


def facets(P, n=12, inset=0.0):
    """Simple's bowl: an n-sided faceted ellipse along the axis."""
    B, W = P["bowl"]
    c, a, b = B / 2, B / 2 - inset, W / 2 - inset
    return [at(c + a * math.cos(2 * math.pi * i / n + 0.26), b * math.sin(2 * math.pi * i / n + 0.26))
            for i in range(n)]


def hollow(P, k=0.78, shift=0.04):
    """The bowl's hollow (concave face): a smaller egg inside the rim, a little towards the tip."""
    B, W = P["bowl"]
    c = B * (0.5 - shift)
    a, b = B / 2 * k, W / 2 * k
    return [at(c + a * math.cos(2 * math.pi * i / 36), b * math.sin(2 * math.pi * i / 36)) for i in range(36)]


def draw_rounded(r, J, P):
    B, W = P["bowl"]
    part(r, J, "body")
    r.poly(outline(P, 3.0), "$metal", smooth=True)
    c = at(B * 0.5)
    r.poly(crescent(c[0], c[1], B / 2 - 9, W / 2 - 9, 10, 170, 11, rotate=LEAN - 90), "$metal.shade",
           smooth=True, stroke="none")


def lower_right(pieces):
    """Of the two chord_split pieces, the one further to the lower right (the shade side, light top left)."""
    pieces = [q for q in pieces if q]
    if not pieces:
        return []
    return max(pieces, key=lambda q: sum(x + y for x, y in q) / len(q))


def draw_simple(r, J, P):
    B, W = P["bowl"]
    L, n, e, cut = P["L"], P["neck"], P["end"], P["cut"]
    part(r, J, "body")
    bowl = facets(P)
    r.poly(bowl, "$metal")
    dark = lower_right(chord_split(bowl, at(B * 0.2, W * 0.6), at(B * 0.95, -W * 0.05), least=6))
    if dark:
        r.poly(dark, "$metal.shade", stroke="none")
    u0, u1 = B - 6, L
    grip = [at(u0, -n / 2), at(u1 - cut * 2, -e / 2), at(u1, -e / 2 + cut * 2), at(u1, e / 2 - cut * 2),
            at(u1 - cut * 2, e / 2), at(u0, n / 2)]
    r.poly(grip, "$metal")
    dark = lower_right(chord_split(grip, at(u0 - 4, 1), at(u1 + 4, 2.5), least=4))
    if dark:
        r.poly(dark, "$metal.shade", stroke="none")


def draw_professional(r, J, P):
    B, W = P["bowl"]
    L, e = P["L"], P["end"] / 2
    part(r, J, "body")
    r.poly(outline(P, 2.5, flare=1.9), "$metal", smooth=True)
    c = at(B * 0.48)
    r.poly(crescent(c[0], c[1], B / 2 * 0.8, W / 2 * 0.8, 5, 175, 7, rotate=LEAN - 90), "$metal.shade",
           smooth=True, stroke="none")
    g = at(B * 0.42, -W * 0.22)
    r.ellipse(g[0], g[1], 12, 3.0, "#ffffff", rotate=LEAN - 90, stroke="none")
    us = [B + 22 + (L - e - B - 30) * i / 10 for i in range(11)]
    band = [at(u, handle_half(u, P, 1.9) - 0.8) for u in us] + \
        [at(u, handle_half(u, P, 1.9) * 0.2) for u in reversed(us)]
    r.poly(band, "$metal.shade", smooth=True, stroke="none")
    r.capsule(at(B + 30, -handle_half(B + 30, P, 1.9) + 1.8), at(L - e - 8, -handle_half(L - e - 8, P, 1.9) + 2.6),
              1.2, fill="$metal.light", stroke="none")


COLOURS = {
    "rounded": {"metal": "#b8c4d2", "line": "#2a3240"},
    "simple": {"metal": "#b8c4d2", "line": "#56606e"},
    "professional": {"metal": "#c4cad1", "line": "#4a5058"},
}
VARIANTS = {
    "wood": {"rounded": {"metal": "#c98a4b", "line": "#4a2a10"},
             "simple": {"metal": "#c98a4b", "line": "#7a4f26"},
             "professional": {"metal": "#cf9f6e", "line": "#5a3a1e"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one chunky soft hull, fat egg bowl with a soft shade crescent, thick handle",
        "simple": "12-facet bowl, straight-sided tapered handle, one chord shade per piece",
        "professional": "slim real-ratio contour, hard shade in the hollow, gloss streak on the bowl"}


def size_cm(r, P):
    from outis_anim import _shape_pts
    pts = [q for p in r.data["parts"] for q in _shape_pts(p.get("shapes") or [])]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    ppc = P["L"] / REAL_LENGTH_CM
    return {"h": round((max(ys) - min(ys)) / ppc, 1), "w": round((max(xs) - min(xs)) / ppc, 1)}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Spoon", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.ground()
    r.asset(style=style, size_cm=size_cm(r, P), **META)
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    r.data["description"] = (f"{style.capitalize()} silver table spoon seen from above, leaning {LEAN:.0f} degrees, "
                             f"bowl up on the right, handle down to the lower left: {LOOK[style]}; "
                             f"colour variant wood.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "spoon"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"spoon-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
