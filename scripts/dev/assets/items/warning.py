#!/usr/bin/env python3
"""Warning sign in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole sign: a yellow triangle standing on its base, an exclamation mark in the
  middle), the same in every style; the built-in ``pulse`` (its default motion: an attention throb) grows it
  about the drawing centre;
- ``PROPS``: proportions per style (width, height, corner radius, mark sizes, band);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/warning.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/warning.py --style simple --save

Styles differ by shape language: rounded = one fat soft triangle hull with big round corners, a pill bar and a
round dot, bright yellow, thick deep ink, flat; simple = a crisp triangle with small corners, a tapered block bar
and a square-cut dot, one straight chord shading the lower right; professional = a real road-sign triangle: a
thin yellow rim, a dark border band, the lower right of the face in the shade tone, a white gloss streak along
the upper left edge, a tapered bar and a round dot.
No face. Drawn face-on (its known face; the template's one view "side"). Size: a car warning triangle.

Rig coords: y down, the lowest point on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet  # noqa: E402

META = dict(id="warning", name="warning", emoji="26A0 FE0F", group="symbols", subgroup="warning",
            tags=["warning", "caution", "danger", "hazard", "alert", "attention", "sign", "triangle", "symbol"],
            kind="prop", template="object_rigid", size_cm={"h": 39, "w": 45}, drawn="side", main="sign", tier=1)

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"W": 176, "H": 152, "rad": 30, "bar": (0.70, 0.36, 11, 8), "dot": (0.20, 10.5)},
    "simple": {"W": 172, "H": 149, "rad": 11, "bar": (0.70, 0.35, 10, 6.5), "dot": (0.19, 9)},
    "professional": {"W": 172, "H": 149, "rad": 9, "bar": (0.66, 0.34, 7.5, 4.5), "dot": (0.21, 7.5),
                     "band": (5.5, 9.5)},
}


def joints(P):
    return {"body": (0.0, -P["H"] / 3)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def tri(P):
    """The triangle's corners: apex, lower right, lower left (y down, base on y 0)."""
    W, H = P["W"], P["H"]
    return [(0.0, -H), (W / 2, 0.0), (-W / 2, 0.0)]


def inset(pts, d):
    """A triangle shrunk by ``d`` px on every edge (scaled about its incentre)."""
    a, b, c = pts
    la, lb, lc = math.dist(b, c), math.dist(c, a), math.dist(a, b)
    s = la + lb + lc
    ix = (la * a[0] + lb * b[0] + lc * c[0]) / s
    iy = (la * a[1] + lb * b[1] + lc * c[1]) / s
    area = abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2
    rin = 2 * area / s
    k = (rin - d) / rin
    return [(ix + (x - ix) * k, iy + (y - iy) * k) for x, y in pts]


def bar(P):
    """The exclamation bar's corners: top left, top right, bottom right, bottom left (tapering down)."""
    H = P["H"]
    yt, yb, wt, wb = P["bar"]
    return [(-wt, -H * yt), (wt, -H * yt), (wb, -H * yb), (-wb, -H * yb)]


def chord(P, hull, a, b):
    """The lower-right piece of ``hull`` cut by the line a -> b (the piece holding the lower right corner)."""
    lit, dark = chord_split(hull, a, b, least=6)
    corner = (P["W"] / 2, 0.0)

    def near(piece):
        return min(math.dist(p, corner) for p in piece) if piece else 1e9

    return dark if near(dark) <= near(lit) else lit


def draw_rounded(r, J, P):
    body = part(r, J, "body")
    body.poly(even(fillet(tri(P), P["rad"], 10), 3), "$sign", smooth=True)
    H = P["H"]
    yt, yb, wt, wb = P["bar"]
    pts = even(fillet(bar(P), [wt * 0.95, wt * 0.95, wb * 0.95, wb * 0.95], 8), 2)
    r.poly(pts, "$mark", stroke="none", smooth=True)
    dy, dr = P["dot"]
    r.ellipse(0, -H * dy, dr, dr, "$mark", stroke="none")


def draw_simple(r, J, P):
    body = part(r, J, "body")
    hull = fillet(tri(P), P["rad"], 3)
    body.poly(hull, "$sign")
    W, H = P["W"], P["H"]
    shade = chord(P, hull, (W * 0.10, 4.0), (W * 0.42, -H * 0.80))
    if shade:
        r.poly(shade, "$sign.shade", stroke="none")
    r.poly(fillet(bar(P), 2.5, 2), "$mark", stroke="none")
    dy, dr = P["dot"]
    cy = -H * dy
    r.poly([(round(dr * math.cos(math.pi / 8 + i * math.pi / 4), 2), round(cy + dr * math.sin(math.pi / 8 + i * math.pi / 4), 2))
            for i in range(8)], "$mark", stroke="none")


def draw_professional(r, J, P):
    body = part(r, J, "body")
    T = tri(P)
    body.poly(fillet(T, P["rad"], 4), "$sign")
    W, H = P["W"], P["H"]
    rim, bw = P["band"]
    outer = inset(T, rim)
    inner = inset(T, rim + bw)
    face = fillet(inner, max(2.0, P["rad"] - rim - bw * 0.5), 3)
    shade = chord(P, face, (W * 0.08, 4.0), (W * 0.40, -H * 0.80))
    if shade:
        r.poly(shade, "$sign.shade", stroke="none")
    ax, ay = inner[0]
    lx, ly = inner[2]
    t0, t1 = 0.22, 0.52
    p0 = (ax + (lx - ax) * t0, ay + (ly - ay) * t0)
    p1 = (ax + (lx - ax) * t1, ay + (ly - ay) * t1)
    nx, ny = 0.866, 0.5
    g = [(p0[0] + nx * 4, p0[1] + ny * 4), (p1[0] + nx * 4, p1[1] + ny * 4),
         (p1[0] + nx * 8.5, p1[1] + ny * 8.5), (p0[0] + nx * 7.5, p0[1] + ny * 7.5)]
    r.poly(even(fillet(g, 2, 3), 1.5), "$sign.light", stroke="none", smooth=True)
    r.poly(fillet(outer, max(2.0, P["rad"] - rim * 0.5), 3), "$mark", stroke="none", holes=[face])
    r.poly(fillet(bar(P), [5, 5, 3.5, 3.5], 4), "$mark", stroke="none")
    dy, dr = P["dot"]
    r.ellipse(0, -H * dy, dr, dr, "$mark", stroke="none")


COLOURS = {
    "rounded": {"sign": "#ffd23f", "mark": "#3a2c12", "line": "#5a3e0c"},
    "simple": {"sign": "#ffd23f", "mark": "#3a3022", "line": "#8f6a14"},
    "professional": {"sign": "#e2b843", "mark": "#2e3035", "line": "#5c4a16"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat soft yellow triangle with a dark pill bar and dot",
        "simple": "a crisp yellow triangle with a block exclamation mark and a straight-chord shade",
        "professional": "a yellow road-sign triangle with a dark border band, shaded lower right, with a gloss "
                        "streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Warning", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.data["description"] = (f"{style.capitalize()} warning sign: {LOOK[style]}. One piece (pulse throbs it; "
                             "spin / float / sway move it). No face. Stands on its base; scale it in the scene, "
                             "or attach it beside a character as an alert.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "warning"),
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
        sheet.save(os.path.join(a.out, f"warning-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
