#!/usr/bin/env python3
"""Wine glass in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: foot, stem, bowl and rim, standing on y 0), wine (the wine in the bowl: states full /
  empty swap it), shine (professional's gloss streak over the wine; empty in rounded / simple), the same in
  every style; the default food motion (pulse) grows the whole glass;
- ``PROPS``: proportions per style (bowl rim / bottom / height, stem, foot, wine level);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states + wine colour variants.

    python scripts/dev/assets/items/wine_glass.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/wine_glass.py --style simple --save

Styles differ by shape language: rounded = a fat round bowl on a chunky pill stem and an oval foot, thick deep
ink, one soft shade crescent lower right on the wine, no gloss; simple = a faceted cut-card bowl on a straight
tapered stem and a trapezoid foot, one straight-chord shade on the wine; professional = a real-ratio tulip bowl on
a slim stem and a thin flared foot, hard shade on the far side, one white gloss streak on the wine.

Rig coords: y down, foot on y 0, x 0 under the stem; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, ellipse_points, even, fillet, spline  # noqa: E402

META = dict(id="wine_glass", name="wine glass", emoji="1F377", group="food_drink", subgroup="drink",
            tags=["wine", "glass", "drink", "red wine", "bar", "dinner", "toast", "alcohol"], kind="food",
            template="object_rigid", drawn="side", main="glass", tier=1, aliases=["glass of wine", "red wine"])
SIZE = {"h": 21, "w": 9.5}

SKELETON = {"body": (None, 0), "wine": ("body", 1), "shine": ("body", 2)}

PROPS = {
    "rounded": {"rim": -156, "rx": 34, "ry": 6.5, "wy": -124, "stem": 6.5, "foot": 34, "fh": 13, "base": -74},
    "simple": {"rim": -160, "rx": 33, "ry": 6, "wy": -126, "stem": 4.5, "foot": 32, "fh": 11, "base": -77},
    "professional": {"rim": -168, "rx": 28, "ry": 4.5, "wy": -130, "stem": 2.4, "foot": 29, "fh": 9, "base": -91},
}


def joints(P):
    return {"body": (0, P["base"] * 0.5), "wine": (0, P["wy"]), "shine": (0, P["wy"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def shrink(pts, k, cx, cy):
    """Points pulled towards (cx, cy) by factor k (the wine inside the glass wall)."""
    return [(round(cx + (x - cx) * k, 2), round(cy + (y - cy) * k, 2)) for x, y in pts]


def below(pts, y):
    """The part of a closed outline under the horizontal line y (y down)."""
    return chord_split(pts, (-500, y), (500, y))[1]


def width_at(pts, y):
    """Half width of the outline at height y (widest crossing)."""
    xs = []
    q = [tuple(p) for p in pts]
    for i, b in enumerate(q):
        a = q[i - 1]
        if (a[1] - y) * (b[1] - y) <= 0 and a[1] != b[1]:
            t = (y - a[1]) / (b[1] - a[1])
            xs.append(a[0] + (b[0] - a[0]) * t)
    return (max(xs) - min(xs)) / 2 if xs else 0.0


def _wine(r, J, P, bowl, k, surface_pts, stroke_wine):
    """The wine part: bowl below the surface line (pulled a little inside the glass), the surface ellipse on top;
    an empty drawing for the empty state."""
    part(r, J, "wine")
    cy = (P["rim"] + P["base"]) / 2
    inner = shrink(bowl, k, 0, cy - (P["base"] - cy) * 0.05)
    body = below(inner, P["wy"])
    kw = {} if stroke_wine else {"stroke": "none"}
    r.poly(body, "$wine", **kw)
    return inner, body


def draw_rounded(r, J, P):
    rim, rx, base = P["rim"], P["rx"], P["base"]
    part(r, J, "body")
    r.ellipse(0, -P["fh"] / 2, P["foot"], P["fh"] / 2, "$glass")
    r.capsule([0, -P["fh"] * 0.5], [0, base - 6], P["stem"], P["stem"], "$glass")
    ctrl = [(-rx, rim), (rx, rim), (rx + 7, rim + 24), (rx + 4, rim + 52), (17, base - 4), (0, base),
            (-17, base - 4), (-rx - 4, rim + 52), (-rx - 7, rim + 24)]
    bowl = even(spline(ctrl, 8), 3)
    r.poly(bowl, "$glass", smooth=True)
    r.ellipse(0, rim, rx, P["ry"], "$glass")
    r.ellipse(0, rim + 0.5, rx - 5, P["ry"] - 2.5, "$glass.shade", stroke="none")
    inner, body = _wine(r, J, P, bowl, 0.9, None, False)
    wr = width_at(inner, P["wy"]) - 1
    r.ellipse(0, P["wy"], wr, P["ry"] * 0.8, "$surface", stroke="none")
    cy = (rim + base) / 2 + 8
    r.poly(crescent(0, cy, rx - 1, (base - cy) - 7, 5, 95, 11), "$wine.shade", smooth=True, stroke="none")
    part(r, J, "shine")


def draw_simple(r, J, P):
    rim, rx, base, fh, f, s = P["rim"], P["rx"], P["base"], P["fh"], P["foot"], P["stem"]
    part(r, J, "body")
    r.poly([(-f, 0), (f, 0), (f - 1, -5), (s + 5, -fh), (-s - 5, -fh), (-f + 1, -5)], "$glass")
    r.poly([(-s, base + 4), (s, base + 4), (s + 1, -fh + 1), (-s - 1, -fh + 1)], "$glass")
    bowl = [(-rx, rim), (rx, rim), (rx + 6, rim + 26), (rx + 3, rim + 52), (24, base - 9), (8, base),
            (-8, base), (-24, base - 9), (-rx - 3, rim + 52), (-rx - 6, rim + 26)]
    r.poly(bowl, "$glass")
    r.poly(facet_oval(0, rim, rx, P["ry"]), "$glass")
    r.poly(facet_oval(0, rim + 0.5, rx - 6, P["ry"] - 2.5), "$glass.shade", stroke="none")
    inner, body = _wine(r, J, P, bowl, 0.91, None, False)
    wr = width_at(inner, P["wy"]) - 1
    face = body
    _, dark = chord_split(face, (-rx, base + 2), (rx + 8, P["wy"] + 6), least=6)
    if dark:
        r.poly(dark, "$wine.shade", stroke="none")
    r.poly(facet_oval(0, P["wy"], wr, P["ry"] * 0.8), "$surface", stroke="none")
    part(r, J, "shine")


def facet_oval(cx, cy, rx, ry):
    """A flat hexagon in an ellipse's box: simple draws round things as a few straight facets."""
    return [(cx - rx, cy), (cx - rx * 0.6, cy - ry), (cx + rx * 0.6, cy - ry), (cx + rx, cy),
            (cx + rx * 0.6, cy + ry), (cx - rx * 0.6, cy + ry)]


def draw_professional(r, J, P):
    rim, rx, base, fh, f, s = P["rim"], P["rx"], P["base"], P["fh"], P["foot"], P["stem"]
    part(r, J, "body")
    foot = [(-f, 0), (f, 0), (f, -2.5), (f - 10, -4.5), (s + 3, -fh + 2), (s, -fh - 2), (-s, -fh - 2),
            (-s - 3, -fh + 2), (-f + 10, -4.5), (-f, -2.5)]
    r.poly(even(fillet(foot, [0, 0, 1.5, 4, 3, 0, 0, 3, 4, 1.5]), 2), "$glass", smooth=True)
    r.poly([(-s, base + 2), (s, base + 2), (s, -fh), (-s, -fh)], "$glass")
    ctrl = [(-rx, rim), (rx, rim), (rx + 5, rim + 26), (rx + 5, rim + 50), (21, base - 8), (s + 1, base),
            (-s - 1, base), (-21, base - 8), (-rx - 5, rim + 50), (-rx - 5, rim + 26)]
    bowl = spline(ctrl, 8)
    r.poly(bowl, "$glass")
    r.poly(crescent(0, rim + 40, rx + 2, 38, -80, -5, 6), "$glass.shade", stroke="none")
    r.ellipse(0, rim, rx, P["ry"], "$glass")
    r.ellipse(0, rim + 0.4, rx - 3, P["ry"] - 1.6, "$glass.shade", stroke="none")
    inner, body = _wine(r, J, P, bowl, 0.93, None, True)
    wr = width_at(inner, P["wy"]) - 0.5
    cy = (rim + base) / 2 + 6
    r.poly(crescent(0, cy, rx + 1, (base - cy) - 3, 10, 92, 7), "$wine.shade", smooth=True, stroke="none")
    r.ellipse(0, P["wy"], wr, P["ry"] * 0.85, "$surface", stroke="none")
    part(r, J, "shine")
    gx, gy = -rx * 0.62, P["wy"] + 9
    r.poly(even(spline([(gx, gy), (gx + 3.5, gy + 1), (gx + 3, gy + 18), (gx + 0.5, gy + 22), (gx - 1, gy + 12)],
                       5), 1.5), "#ffffff", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"glass": "#e9eef1", "wine": "#d62e48", "surface": "#ec6a7c", "line": "#26323d"},
    "simple": {"glass": "#e9eef1", "wine": "#cc3344", "surface": "#e2626f", "line": "#3e4c58"},
    "professional": {"glass": "#e9eef1", "wine": "#9e2a3a", "surface": "#b9505d", "line": "#2f3a44"},
}
VARIANTS = {
    "rose": {"rounded": ("#ff7d96", "#ffa6b6"), "simple": ("#f47a8e", "#fba2b0"), "professional": ("#d97a8c", "#e59eab")},
    "white": {"rounded": ("#f0cf4a", "#f8e48a"), "simple": ("#e9c94e", "#f3df8c"), "professional": ("#d9bb52", "#e8d38a")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat round bowl on a chunky pill stem and an oval foot", "simple": "faceted cut-card bowl on a "
        "straight stem and a trapezoid foot", "professional": "real-ratio tulip bowl on a slim stem with a gloss "
        "streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Wine glass", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    wine = next(p for p in r.data["parts"] if p["id"] == "wine")
    shine = next(p for p in r.data["parts"] if p["id"] == "shine")
    for p in (wine, shine):
        p.setdefault("swaps", {})["empty"] = {"shapes": []}
    r.view("side", {})
    r.state("full", {"wine": {"swap": "plain"}, "shine": {"swap": "plain"}})
    r.state("empty", {"wine": {"swap": "empty"}, "shine": {"swap": "empty"}})
    for name, per in VARIANTS.items():
        fill, top = per[style]
        r.variant("wine", name, colours={"wine": fill, "surface": top})
    r.data["description"] = (f"{style.capitalize()} glass of red wine, side view: {LOOK[style]}; states full / "
                             f"empty, wine variants {', '.join(VARIANTS)}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "wine_glass"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"wine_glass-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
