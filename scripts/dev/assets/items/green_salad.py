#!/usr/bin/env python3
"""Green salad in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root = the lettuce heap: back leaves in the shade tone, front leaves in the main green),
  toppings (cherry tomatoes and a cucumber slice nestled in the leaves), bowl (the near bowl wall in front); the
  same part ids, parents and z order in every style;
- ``PROPS``: proportions per style (rim height and half width, foot half width, heap top);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the wooden bowl variant (white is the default).

    python scripts/dev/assets/items/green_salad.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/green_salad.py --style simple --save

Styles differ by shape language: rounded = soft blobs (a heap of big overlapping leaf circles, round tomatoes, a
soft bowl hull with a crescent shade lower right), no gloss; simple = cut card (pointed faceted leaf fans, faceted
tomatoes and cucumber, a straight-sided bowl), one straight-chord shade; professional = real ratios (a shallow
bowl, frilly lettuce clumps), thin line, shade bands underneath and white gloss streaks on bowl and tomatoes.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
Food: the default motion is pulse (whole drawing; no extra parts).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, band, chord_split, clip, crescent, soft, thick  # noqa: E402

META = dict(id="green_salad", name="green salad", emoji="1F957", group="food_drink", subgroup="food-prepared",
            tags=["salad", "green salad", "lettuce", "bowl", "tomato", "cucumber", "healthy", "food", "vegetables",
                  "diet"],
            kind="food", template="object_rigid", drawn="side", main="leaf", tier=1, aliases=["salad"])

SKELETON = {"body": (None, 0), "toppings": ("body", 1), "bowl": ("body", 2)}

PROPS = {
    "rounded": {"W": 98, "Rm": 60, "F": 42, "T": 136, "size": {"h": 14, "w": 22}},
    "simple": {"W": 100, "Rm": 58, "F": 44, "T": 132, "size": {"h": 14, "w": 22}},
    "professional": {"W": 106, "Rm": 52, "F": 38, "T": 122, "size": {"h": 13, "w": 24}},
}


def joints(P):
    return {"body": (0, -P["T"] / 2), "toppings": (0, -P["Rm"] - 10), "bowl": (0, -P["Rm"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def facets(cx, cy, rad, n, rot=0.0, ry=None):
    """A round thing cut into n flat facets."""
    ry = rad if ry is None else ry
    return [(cx + rad * math.cos(math.radians(rot + 360 * i / n)), cy + ry * math.sin(math.radians(rot + 360 * i / n)))
            for i in range(n)]


def draw_rounded(r, J, P):
    W, Rm, F, T = P["W"], P["Rm"], P["F"], P["T"]
    part(r, J, "body")
    for x, y, rad in ((-58, -100, 26), (-12, -T + 28, 28), (40, -106, 27), (76, -84, 20)):
        r.circle(x, y, rad, "$leaf.shade")
    r.ellipse(0, -66, 84, 14, "$leaf")
    for x, y, rad in ((-80, -70, 22), (-48, -82, 27), (-8, -94, 29), (34, -86, 27), (72, -68, 22)):
        r.circle(x, y, rad, "$leaf")
    part(r, J, "toppings")
    r.circle(-30, -70, 18, "$tomato")
    r.circle(50, -70, 16, "$tomato")
    r.circle(12, -78, 17, "$skin")
    r.circle(12, -78, 12, "$flesh", stroke="none")
    part(r, J, "bowl")
    hull = band([(-Rm, W), (-Rm * 0.62, W * 0.93), (-Rm * 0.3, W * 0.74), (-12, F + 12), (-9, F), (0, F)])
    r.poly(soft(hull, [12, 30, 30, 10, 0, 6, 6, 0, 10, 30, 30, 12], 40), "$bowl", smooth=True)
    r.poly(crescent(0, -Rm, W - 8, Rm - 16, 8, 82, 13), "$bowl.shade", smooth=True, stroke="none")
    r.poly(soft([(-W + 12, -Rm + 12), (W - 12, -Rm + 12), (W - 16, -Rm + 20), (-W + 16, -Rm + 20)], 4, 24),
           "$band", smooth=True, stroke="none")


def zig_heap(W, base, peaks):
    """A leaf fan: a base line from -W to W with pointed leaf tips at the given (x, y) peaks between valleys."""
    pts = [(-W, base)]
    for i, (x, y) in enumerate(peaks):
        pts.append((x, y))
        if i < len(peaks) - 1:
            nx, ny = peaks[i + 1]
            pts.append(((x + nx) / 2, max(y, ny) + 16))
    pts.append((W, base))
    return pts


def draw_simple(r, J, P):
    W, Rm, F, T = P["W"], P["Rm"], P["F"], P["T"]
    part(r, J, "body")
    back = zig_heap(W - 14, -Rm + 6, [(-74, -98), (-40, -118), (-6, -T), (32, -122), (70, -102)])
    r.poly(back, "$leaf.shade")
    front = zig_heap(W - 4, -Rm + 6, [(-88, -76), (-58, -96), (-22, -106), (16, -102), (52, -94), (86, -74)])
    r.poly(front, "$leaf")
    _lit, dk = chord_split(front, (-10, -Rm + 6), (W, -96), least=6)
    for piece in ([dk] if dk and isinstance(dk[0][0], (int, float)) else dk or []):
        r.poly(piece, "$leaf.shade", stroke="none")
    part(r, J, "toppings")
    r.poly(facets(-30, -70, 18, 8, 22.5), "$tomato")
    r.poly([(-36, -88), (-30, -84), (-24, -88), (-27, -82), (-33, -82)], "$leaf.shade", stroke="none")
    r.poly(facets(50, -70, 16, 8, 22.5), "$tomato")
    r.poly(facets(12, -78, 17, 8, 22.5), "$skin")
    r.poly(facets(12, -78, 12, 8, 22.5), "$flesh", stroke="none")
    part(r, J, "bowl")
    hull = band([(-Rm, W), (-Rm * 0.45, W * 0.86), (-14, F + 16), (-10, F), (0, F)])
    r.poly(hull, "$bowl")
    _lit, dk = chord_split([(x * 0.96, y * 0.96 - 1.5) for x, y in hull], (W * 0.15, 0), (W, -Rm * 0.7), least=6)
    for piece in ([dk] if dk and isinstance(dk[0][0], (int, float)) else dk or []):
        r.poly(piece, "$bowl.shade", stroke="none")
    r.poly([(-W + 10, -Rm + 10), (W - 10, -Rm + 10), (W - 13, -Rm + 18), (-W + 13, -Rm + 18)], "$band",
           stroke="none")


def frill(cx, cy, rx, ry, lobes, amp, a0=180, a1=360, base=None):
    """A frilly lettuce clump: the top arc of an ellipse with a wavy edge, closed along a base line."""
    pts = []
    n = lobes * 4
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        k = 1 + amp * math.cos(2 * math.pi * lobes * i / n) / max(rx, ry)
        pts.append((cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)))
    yb = cy + 14 if base is None else base
    return pts + [(cx + rx * 0.9, yb), (cx - rx * 0.9, yb)]


def draw_professional(r, J, P):
    W, Rm, F, T = P["W"], P["Rm"], P["F"], P["T"]
    part(r, J, "body")
    for cx, cy, rx, ry, lob in ((-56, -86, 40, 30, 4), (0, -96, 44, T - 96, 5), (54, -86, 40, 30, 4)):
        r.poly(frill(cx, cy, rx, ry, lob, 3.0, base=-Rm + 4), "$leaf.shade")
    for cx, cy, rx, ry, lob in ((-74, -66, 26, 18, 3), (-30, -74, 34, 24, 4), (22, -76, 36, 24, 4),
                                (70, -64, 28, 18, 3)):
        r.poly(frill(cx, cy, rx, ry, lob, 2.6, base=-Rm + 4), "$leaf")
    part(r, J, "toppings")
    for cx, cy, rad in ((-34, -64, 15), (56, -62, 13)):
        r.circle(cx, cy, rad, "$tomato")
        r.poly(crescent(cx, cy, rad - 2, rad - 2, 10, 120, 5), "$tomato.shade", smooth=True, stroke="none")
        r.poly(thick([(cx - rad * 0.55, cy - rad * 0.25), (cx - rad * 0.2, cy - rad * 0.6)], 3), "#ffffff",
               stroke="none")
    r.poly([(-38, -80), (-34, -76), (-30, -80), (-32, -74), (-36, -74)], "$leaf.shade", stroke="none")
    r.ellipse(14, -72, 16, 15, "$skin")
    r.ellipse(14, -72, 12.5, 11.5, "$flesh", stroke="none")
    for a in range(0, 360, 60):
        r.ellipse(14 + 5.5 * math.cos(math.radians(a)), -72 + 5 * math.sin(math.radians(a)), 2.4, 1.8, "$seed",
                  stroke="none", rotate=a)
    part(r, J, "bowl")
    hull = band([(-Rm, W), (-Rm * 0.55, W * 0.9), (-Rm * 0.22, W * 0.66), (-8, F + 6), (-7, F), (0, F)])
    r.poly(soft(hull, [3, 24, 24, 6, 0, 3, 3, 0, 6, 24, 24, 3], 48), "$bowl", smooth=True)
    inset = [(x * 0.95, y * 0.95 - 1.5) for x, y in soft(hull, [3, 24, 24, 6, 0, 3, 3, 0, 6, 24, 24, 3], 48)]
    r.poly(clip(inset, [(-W, -Rm * 0.2), (W, -Rm * 0.48), (W, 0), (-W, 0)]), "$bowl.shade",
           stroke="none")
    r.poly(thick([(-W * 0.8, -Rm * 0.78), (-W * 0.45, -Rm * 0.9)], 4), "#ffffff", stroke="none")


COLOURS = {
    "rounded": {"leaf": "#5cc46a", "tomato": "#e8443a", "skin": "#2f8a3e", "flesh": "#d6f0a8", "bowl": "#fff8ec",
                "band": "#5cc46a", "line": "#1f4a24"},
    "simple": {"leaf": "#5cc46a", "tomato": "#e8443a", "skin": "#2f8a3e", "flesh": "#d6f0a8", "bowl": "#fafaf4",
               "band": "#5cc46a", "line": "#3a7a42"},
    "professional": {"leaf": "#4e9a58", "tomato": "#c94a3f", "skin": "#2e6b37", "flesh": "#d4e8a6",
                     "seed": "#f4f2dc", "bowl": "#f8efdc", "line": "#1f3e23"},
}
WOOD = {"rounded": "#c98a4b", "simple": "#c98a4b", "professional": "#b07a4c"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft blob", "simple": "cut-card faceted", "professional": "clean clipart"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Green salad", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.variant("bowl", "wood", colours={"bowl": WOOD[style]})
    r.data["description"] = (f"{style.capitalize()} {LOOK[style]} green salad seen from the side: fresh green "
                             f"lettuce heaped high over the rim of a white bowl, red cherry tomatoes and a cucumber "
                             f"slice among the leaves; bowl variant wood.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "green_salad"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"green_salad-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
