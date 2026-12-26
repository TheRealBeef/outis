#!/usr/bin/env python3
"""Mirror in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the round foot and the stem) + mirror (std screen: the oval frame and its glass,
  pivoting on the stem top, the frame's bottom edge) + glint (the glint state's sparkle on the glass: an empty
  main drawing, its "on" drawing shown only in that state; no glow part, so furniture keeps no default motion);
- ``PROPS``: proportions per style (oval, frame width, stem, foot);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (upright, tilted, turned, glint) + colour
  variant gold.

    python scripts/dev/assets/items/mirror.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/mirror.py --style simple --save

A tabletop vanity mirror seen face-on (drawn side = its known face): an upright oval glass in a wooden frame on a
short stem and a round foot. Household furniture: no default motion. States: ``upright`` = the rest drawing;
``tilted`` = the oval tipped back about the stem top (it shortens towards the pivot); ``turned`` = swivelled on
the stem (narrower); ``glint`` = a sparkle flashes on the glass. Rig coords: y down, ground at y 0, x 0 under the
stem; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import (Rig, bounds, clip, crescent, ellipse_points, even, fillet, shade_split,  # noqa: E402
                        soft)

META = dict(id="mirror", name="mirror", emoji="1FA9E", group="objects", subgroup="household",
            tags=["mirror", "looking glass", "vanity", "reflection", "glass", "dressing table", "home"],
            kind="object", template="object_rigid", drawn="side", main="frame", tier=1)

SKELETON = {"body": (None, 0, "body"), "mirror": ("body", 2, "screen"), "glint": ("mirror", 4, None)}

PROPS = {
    "rounded": {"cy": -108, "rx": 50, "ry": 62, "fw": 12, "sw": (9, 11), "fh": 16, "fwd": 44},
    "simple": {"cy": -110, "rx": 48, "ry": 62, "fw": 10, "sw": (6, 9), "fh": 13, "fwd": 42},
    "professional": {"cy": -116, "rx": 44, "ry": 60, "fw": 7, "sw": (3.5, 5), "fh": 9, "fwd": 38},
}
REAL_H = 45.0
TILT = 0.84
TURN = 0.5


def joints(P):
    bottom = P["cy"] + P["ry"]
    return {"body": (0.0, -P["fh"]), "mirror": (0.0, round(bottom - P["fw"] * 0.4, 2)),
            "glint": (round(-P["rx"] * 0.36, 2), round(P["cy"] - P["ry"] * 0.42, 2))}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def streak(cx, cy, rx, ry, k0, k1, w, ang=-50):
    a = math.radians(ang)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    L = max(rx, ry) * 1.6
    ox, oy = cx + nx * (k0 * rx), cy + ny * (k0 * rx)
    d = (k1 - k0) * rx if w is None else w
    return [(ox - ux * L, oy - uy * L), (ox + ux * L, oy + uy * L),
            (ox + ux * L + nx * d, oy + uy * L + ny * d), (ox - ux * L + nx * d, oy - uy * L + ny * d)]


def clip_to(poly, window):
    """``poly`` kept inside a convex window (the glass)."""
    return clip(poly, window)


def star(cx, cy, R, k=0.22, n=4, rot=0.0):
    """A sparkle: an n-point star (outer radius R, inner k * R)."""
    out = []
    for i in range(2 * n):
        rad = R if i % 2 == 0 else R * k
        a = math.radians(rot - 90 + 180 * i / n)
        out.append((round(cx + rad * math.cos(a), 2), round(cy + rad * math.sin(a), 2)))
    return out


def glint(r, J, P, style):
    """The glint state's sparkle (empty at rest): a four-point star with a smaller one beside it."""
    part(r, J, "glint")
    x, y = J["glint"]
    R = P["rx"] * 0.3
    r.draw("on")
    if style == "rounded":
        r.poly(even(soft(star(x, y, R, 0.3), 2.5, 24), 2), "$glint", smooth=True, stroke="none")
        r.poly(even(soft(star(x + R * 0.95, y + R * 0.75, R * 0.45, 0.32), 1.5, 16), 1.5), "$glint", smooth=True,
               stroke="none")
    else:
        k = 0.22 if style == "simple" else 0.16
        r.poly(star(x, y, R, k), "$glint", stroke="none")
        r.poly(star(x + R * 0.95, y + R * 0.75, R * 0.45, k), "$glint", stroke="none")
    r.draw()


def draw_rounded(r, J, P):
    cy, rx, ry, fw = P["cy"], P["rx"], P["ry"], P["fw"]
    part(r, J, "body")
    fh, fwd = P["fh"], P["fwd"]
    foot = [(-fwd, 0), (fwd, 0), (fwd * 0.92, -fh * 0.55), (fwd * 0.55, -fh), (-fwd * 0.55, -fh),
            (-fwd * 0.92, -fh * 0.55)]
    r.poly(even(soft(foot, 7, 24), 3), "$frame", smooth=True)
    r.poly(crescent(0, -fh * 0.5, fwd - 5, fh * 0.5 - 3, -10, 60, 4), "$frame.shade", smooth=True, stroke="none")
    t0, t1 = P["sw"]
    r.capsule([0, -fh + 2], [0, cy + ry - 4], t1, t0, fill="$frame")
    part(r, J, "mirror")
    r.ellipse(0, cy, rx, ry, "$frame")
    r.poly(crescent(0, cy, rx - 4, ry - 4, -10, 110, fw * 0.55), "$frame.shade", smooth=True, stroke="none")
    gx, gy = rx - fw, ry - fw
    r.ellipse(0, cy, gx, gy, "$glass", stroke="none")
    r.poly(crescent(0, cy, gx - 3, gy - 3, -5, 105, 12), "$glass.shade", smooth=True, stroke="none")
    glass = ellipse_points(0, cy, gx - 1, gy - 1, 48)
    for k0, w in ((-0.42, 13), (-0.05, 7)):
        band = clip_to(streak(0, cy, gx, gy, k0, 0, w), glass)
        if band:
            r.poly(band, "$shine", stroke="none")


def facets(cx, cy, rx, ry, n, rot=0.0):
    return [(round(cx + rx * math.cos(math.radians(rot + 360 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(rot + 360 * i / n)), 2)) for i in range(n)]


def draw_simple(r, J, P):
    cy, rx, ry, fw = P["cy"], P["rx"], P["ry"], P["fw"]
    part(r, J, "body")
    fh, fwd = P["fh"], P["fwd"]
    foot = fillet([(-fwd, 0), (fwd, 0), (fwd * 0.7, -fh), (-fwd * 0.7, -fh)], [2, 2, 2, 2])
    r.poly(foot, "$frame")
    dark = shade_split(foot, (fwd * 0.25, 0), (fwd * 0.85, -fh), least=4)[1]
    if dark:
        r.poly(dark, "$frame.shade", stroke="none")
    t0, t1 = P["sw"]
    stem = [(-t0, cy + ry - 6), (t0, cy + ry - 6), (t1, -fh + 1), (-t1, -fh + 1)]
    r.poly(stem, "$frame")
    r.poly([(t0 * 0.1, cy + ry - 6), (t0, cy + ry - 6), (t1, -fh + 1), (t1 * 0.1, -fh + 1)], "$frame.shade",
           stroke="none")
    part(r, J, "mirror")
    frame = facets(0, cy, rx, ry, 14, 90 / 7)
    r.poly(frame, "$frame")
    dark = shade_split(frame, (-rx * 0.2, cy + ry), (rx, cy + ry * 0.05), least=6)[1]
    if dark:
        r.poly(dark, "$frame.shade", stroke="none")
    glass = facets(0, cy, rx - fw, ry - fw, 14, 90 / 7)
    r.poly(glass, "$glass", stroke="none")
    gdark = shade_split(glass, (-rx * 0.1, cy + ry), (rx, cy + ry * 0.12), least=6)[1]
    if gdark:
        r.poly(gdark, "$glass.shade", stroke="none")
    for k0, w in ((-0.42, 12), (-0.06, 6)):
        band = clip_to(streak(0, cy, rx - fw, ry - fw, k0, 0, w), glass)
        if band:
            r.poly(band, "$shine", stroke="none")


def draw_professional(r, J, P):
    cy, rx, ry, fw = P["cy"], P["rx"], P["ry"], P["fw"]
    part(r, J, "body")
    fh, fwd = P["fh"], P["fwd"]
    foot = [(-fwd, 0), (fwd, 0), (fwd, -fh * 0.35), (fwd * 0.62, -fh), (-fwd * 0.62, -fh), (-fwd, -fh * 0.35)]
    r.poly(fillet(foot, [1.5, 1.5, 2, 4, 4, 2]), "$frame")
    r.poly([(-fwd + 1, -fh * 0.35), (fwd - 1, -fh * 0.35), (fwd - 1, -1), (-fwd + 1, -1)], "$frame.shade",
           stroke="none")
    t0, t1 = P["sw"]
    stem = [(-t0, cy + ry - 4), (t0, cy + ry - 4), (t1, -fh * 1.6), (t1 * 1.9, -fh - 1), (-t1 * 1.9, -fh - 1),
            (-t1, -fh * 1.6)]
    r.poly(fillet(stem, [0, 0, 2, 1, 1, 2]), "$frame")
    r.poly([(t0 * 0.15, cy + ry - 4), (t0, cy + ry - 4), (t1, -fh * 1.6), (t1 * 0.15, -fh * 1.6)],
           "$frame.shade", stroke="none")
    part(r, J, "mirror")
    r.ellipse(0, cy, rx, ry, "$frame")
    r.poly(crescent(0, cy, rx - 1.5, ry - 1.5, -15, 115, fw * 0.6), "$frame.shade", smooth=True, stroke="none")
    r.poly(crescent(0, cy, rx - 1.5, ry - 1.5, 195, 255, fw * 0.45), "$frame.light", smooth=True,
           stroke="none")
    gx, gy = rx - fw, ry - fw
    r.ellipse(0, cy, gx, gy, "$glass")
    r.poly(crescent(0, cy, gx - 1, gy - 1, -10, 110, 10), "$glass.shade", smooth=True, stroke="none")
    glass = ellipse_points(0, cy, gx - 1.5, gy - 1.5, 64)
    for k0, w in ((-0.4, 9), (-0.12, 4)):
        band = clip_to(streak(0, cy, gx, gy, k0, 0, w), glass)
        if band:
            r.poly(band, "$shine", stroke="none")


COLOURS = {
    "rounded": {"frame": "#c98a4b", "glass": "#9fd4ff", "shine": "#ffffff", "glint": "#fffdf2", "line": "#4f2a0e"},
    "simple": {"frame": "#c98a4b", "glass": "#9cc9f5", "shine": "#f4fbff", "glint": "#fffdf2", "line": "#6b4423"},
    "professional": {"frame": "#975f3c", "glass": "#b4d3ea", "shine": "#ffffff", "glint": "#fffdf2", "line": "#3c2618"},
}
VARIANTS = {
    "rounded": {"gold": {"frame": "#f0b040", "line": "#5a3a10"}},
    "simple": {"gold": {"frame": "#f0b040", "line": "#7a5414"}},
    "professional": {"gold": {"frame": "#e2b843", "line": "#5a4410"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky toy mirror, fat soft frame, flat bright glass with two pale bands",
        "simple": "crisp faceted frame, straight-chord shades, cut-card reflection strips",
        "professional": "slim moulded frame at real ratios, shaded glass with gloss streaks"}


def build(style: str) -> Rig:
    """One style of the mirror: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Mirror", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    DRAW[style](r, J, P)
    glint(r, J, P, style)
    x0, y0, x1, y1 = bounds(r.shapes())
    px = -y0 / REAL_H
    r.asset(style=style, size_cm={"h": REAL_H, "w": round((x1 - x0) / px, 1)}, **META)
    r.view("side", {})
    off = {"swap": "plain"}
    r.state("upright", {"mirror": {"scale_x": 1, "scale_y": 1}, "glint": off})
    r.state("tilted", {"mirror": {"scale_x": 1, "scale_y": TILT}, "glint": off})
    r.state("turned", {"mirror": {"scale_x": TURN, "scale_y": 1}, "glint": off})
    r.state("glint", {"mirror": {"scale_x": 1, "scale_y": 1}, "glint": {"swap": "on"}})
    for value, cols in VARIANTS[style].items():
        r.variant("colour", value, colours=cols)
    r.data["description"] = (f"{style.capitalize()} tabletop vanity mirror, face-on: an upright oval glass in a "
                             f"wooden frame on a short stem and a round foot; {LOOK[style]}. Furniture: no "
                             "default motion. States upright, tilted (the oval tips back on the stem top), turned "
                             "(swivelled on the stem) and glint (a sparkle flashes on the glass); colour variant "
                             "gold (gilded frame).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "mirror"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"mirror-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
