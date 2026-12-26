#!/usr/bin/env python3
""""necktie" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root = the knot, pivot at the knot's top: a hanging tie swings from it), prop (the blade,
  behind the knot, pivot at the knot's bottom: sway wavers it) and wear (drawing-less, the knot's top centre: the
  point that sits at a person's collar), the same in every style;
- ``PROPS``: per style the knot and blade sizes;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states (hanging, windblown) + the blue colour variant.

    python scripts/dev/assets/items/necktie.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/necktie.py --style simple --save

Drawn front (a flat thing shows its face): the knot on top, the blade flaring down to a pointed tip on y 0,
diagonal stripes in a lighter tone. Rounded = a chunky soft toy tie, a soft knot blob, three wide pink bands, a
shade band under the knot; simple = a cut-card tie with straight sides and a sharp point, two straight stripes,
a straight-chord shade on the lower right of the blade and the knot; professional = a real-ratio silk tie, a knot
with a dimple crease and shaded sides, narrow stripes, a hard shade strip down the right edge and a white gloss
streak on the knot.

Worn (attach): the tie's anchor is its tip (ground point), so ``attach {"to": <person>, "part": "spine",
"point": "joint"}`` puts the tip at the waist and the knot at the collar of a front-view person (it turns with
the torso); ``wear`` marks the knot's top for scenes that pin it at the neck instead.

Rig coords: y down, ground at y 0, x 0 under the tip; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, even, fillet, shade_split, soft, in_px  # noqa: E402

META = dict(id="necktie", name="necktie", emoji="1F454", group="objects", subgroup="clothing",
            tags=["necktie", "tie", "clothing", "office", "business", "formal", "suit", "wearable"],
            kind="object", template="object_rigid", drawn="front", main="tie", tier=1,
            aliases=["tie", "neck tie", "business tie"])
REAL_H = 48

# part id: (parent, z, std); the blade hangs behind the knot
SKELETON = {"body": (None, 0, "body"), "prop": ("body", -1, "prop"), "wear": ("body", 1, None)}

PROPS = {
    "rounded": {"H": 166, "kt": 40, "kb": 26, "kh": 30, "nw": 20, "bw": 42, "th": 20, "tuck": 10, "wind": -28},
    "simple": {"H": 168, "kt": 32, "kb": 20, "kh": 26, "nw": 17, "bw": 36, "th": 18, "tuck": 9, "wind": -28},
    "professional": {"H": 172, "kt": 25, "kb": 14, "kh": 22, "nw": 12, "bw": 30, "th": 15, "tuck": 8, "wind": -28},
}

COLOURS = {
    "rounded": {"tie": "#e8443a", "stripe": "#ff8fa3", "line": "#5a1410"},
    "simple": {"tie": "#e8443a", "stripe": "#ff9a8f", "line": "#8a2219"},
    "professional": {"tie": "#c94a3f", "stripe": "#e48a7f", "line": "#521d18", "gloss": "#ffffff"},
}
BLUE = {
    "rounded": {"tie": "#3d8bff", "stripe": "#bfe3ff", "line": "#143468"},
    "simple": {"tie": "#3d8bff", "stripe": "#a8d4ff", "line": "#22508f"},
    "professional": {"tie": "#3a7cc4", "stripe": "#8fb9e4", "line": "#17324f"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    H, kh = P["H"], P["kh"]
    return {"body": (0.0, -H), "prop": (0.0, -H + kh), "wear": (0.0, -H)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, [round(J[pid][0], 2), round(J[pid][1], 2)], parent=parent, std=std, z=z)


def knot_pts(P, m=0.0):
    """The knot: a trapezoid, wide at the collar, narrow where the blade leaves it (m = inset)."""
    H, kt, kb, kh = P["H"], P["kt"], P["kb"], P["kh"]
    return [(-kt / 2 + m, -H + m), (kt / 2 - m, -H + m), (kb / 2 - m * 0.8, -H + kh - m),
            (-kb / 2 + m * 0.8, -H + kh - m)]


def blade_pts(P, m=0.0):
    """The blade: narrow under the knot, flaring to its widest, then the point on y 0 (m = inset, convex)."""
    top = -P["H"] + P["kh"] - P["tuck"]
    nw, bw, th = P["nw"], P["bw"], P["th"]
    return [(-nw / 2 + m * 0.6, top + m), (nw / 2 - m * 0.6, top + m), (bw / 2 - m, -th - m * 0.3),
            (0.0, -m * 1.4), (-bw / 2 + m, -th - m * 0.3)]


def stripes(P, m, width, gap, slope=0.55, phase=0.0):
    """Diagonal bands (rising to the right, like a regimental tie) clipped into the blade inset by m."""
    win = blade_pts(P, m)
    top = -P["H"] + P["kh"]
    out = []
    y = top + phase
    while y < 0:
        band = [(-60, y + 60 * slope), (60, y - 60 * slope), (60, y - 60 * slope + width),
                (-60, y + 60 * slope + width)]
        piece = clip(band, win)
        if len(piece) >= 3:
            out.append([(round(x, 2), round(yy, 2)) for x, yy in piece])
        y += width + gap
    return out


def rotated_low(P, ang):
    """Lowest y of the blade turned by ang degrees about its joint (the windblown state's lift)."""
    px, py = 0.0, -P["H"] + P["kh"]
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    ys = [py + (x - px) * s + (y - py) * c for x, y in blade_pts(P)]
    return max(ys + [py])


def draw_rounded(r, J, P):
    part(r, J, "body")
    r.poly(even(fillet(knot_pts(P), [12, 12, 8, 8]), 3), "$tie", smooth=True)
    part(r, J, "prop")
    r.poly(even(fillet(blade_pts(P), [6, 6, 9, 7, 9]), 3), "$tie", smooth=True)
    for band in stripes(P, 5, 12, 20, phase=22):
        r.poly(band, "$stripe", stroke="none")
    top = -P["H"] + P["kh"]
    r.poly([(-P["nw"] / 2 + 2, top - 2), (P["nw"] / 2 - 2, top - 2), (P["nw"] / 2 - 1, top + 7),
            (-P["nw"] / 2 + 1, top + 7)], "$tie.shade", stroke="none")
    part(r, J, "wear")


def draw_simple(r, J, P):
    part(r, J, "body")
    knot = fillet(knot_pts(P), [3, 3, 2, 2])
    r.poly(knot, "$tie")
    _, dark = shade_split(knot_pts(P), (P["kb"] / 2 - 9, -P["H"] + P["kh"] + 1), (P["kt"] / 2 + 1, -P["H"] + 9),
                          least=6)
    if dark:
        r.poly(dark, "$tie.shade", stroke="none")
    part(r, J, "prop")
    blade = fillet(blade_pts(P), [2, 2, 3, 0, 3])
    r.poly(blade, "$tie")
    for band in stripes(P, 3, 10, 26, phase=30):
        r.poly(band, "$stripe", stroke="none")
    _, bdark = shade_split(blade_pts(P), (0.0, -1.0), (P["bw"] / 2 + 2, -P["th"] - 28), least=6)
    if bdark:
        r.poly(bdark, "$tie.shade", stroke="none")
    top = -P["H"] + P["kh"]
    r.poly([(-P["nw"] / 2 + 1.5, top - 2), (P["nw"] / 2 - 1.5, top - 2), (P["nw"] / 2 - 1, top + 5),
            (-P["nw"] / 2 + 1, top + 5)], "$tie.shade", stroke="none")
    part(r, J, "wear")


def draw_professional(r, J, P):
    H, kh, kt, kb = P["H"], P["kh"], P["kt"], P["kb"]
    part(r, J, "body")
    r.poly(fillet(knot_pts(P), [2.5, 2.5, 2, 2]), "$tie")
    r.poly([(kt / 2 - 6, -H + 1.5), (kt / 2 - 1.5, -H + 1.5), (kb / 2 - 1.2, -H + kh - 1.5), (kb / 2 - 4, -H + kh - 1.5)],
           "$tie.shade", stroke="none")
    r.poly([(-kt / 2 + 1.5, -H + 1.5), (-kt / 2 + 4, -H + 1.5), (-kb / 2 + 2.5, -H + kh - 1.5),
            (-kb / 2 + 1.2, -H + kh - 1.5)], "$tie.shade", stroke="none")
    r.poly([(-0.8, -H + kh - 9), (0.8, -H + kh - 9), (1.2, -H + kh - 1.5), (-1.2, -H + kh - 1.5)],
           "$tie.shade", stroke="none")
    r.ellipse(-kt / 2 + 8, -H + 8, 1.3, 5.5, "$gloss", rotate=-22, stroke="none")
    part(r, J, "prop")
    r.poly(fillet(blade_pts(P), [1.5, 1.5, 2.5, 1, 2.5]), "$tie")
    for band in stripes(P, 1.5, 5, 13, phase=16):
        r.poly(band, "$stripe", stroke="none")
    b = blade_pts(P, 1.2)
    strip = [b[1], b[2], b[3], (b[3][0] + 0.5, b[3][1] - 4), (b[2][0] - 4, b[2][1] + 0.5), (b[1][0] - 2.5, b[1][1])]
    r.poly([(round(x, 2), round(y, 2)) for x, y in strip], "$tie.shade", stroke="none")
    top = -H + kh
    r.poly([(-P["nw"] / 2 + 1, top - 2), (P["nw"] / 2 - 1, top - 2), (P["nw"] / 2 - 0.5, top + 4),
            (-P["nw"] / 2 + 0.5, top + 4)], "$tie.shade", stroke="none")
    r.poly([(-P["nw"] / 2 + 2.5, top + 8), (-P["nw"] / 2 + 4.5, top + 8), (-P["bw"] / 2 + 6, -P["th"] - 4),
            (-P["bw"] / 2 + 3.5, -P["th"] - 4)], "$tie.light", stroke="none")
    part(r, J, "wear")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky soft toy tie with a blob knot and three wide pink bands",
        "simple": "a cut-card tie with straight sides, a sharp point, two stripes and a straight-chord shade",
        "professional": "a slim silk tie at real ratios with narrow stripes, a shaded knot and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Necktie", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), 1)}, **META)
    lift = round(-rotated_low(P, P["wind"]), 2)
    r.state("hanging", {"prop": {"rotate": 0}, "body": {"y": 0}})
    r.state("windblown", {"prop": {"rotate": P["wind"]}, "body": {"y": in_px(lift)}})
    r.variant("colour", "blue", colours=BLUE[style])
    r.wear("spine", "top", fit={"rounded": 0.3, "simple": 0.22, "professional": 0.18}[style])
    r.data["description"] = (
        f"{style.capitalize()} red necktie seen from the front, knot on top, tip on the ground line: {LOOK[style]}; "
        "colour variant blue. States hanging (rest) and windblown (the blade flies out to the right); sway "
        "(default) swings the blade from the knot. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "necktie"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"necktie-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
