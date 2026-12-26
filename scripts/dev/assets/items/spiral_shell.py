#!/usr/bin/env python3
"""Spiral shell in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole shell, joint at its middle so spin / pulse turn it about its centre) and
  grip (drawing-less, on the body whorl: where a hand holds it, e.g. to the ear), the same in every style;
- ``PROPS``: proportions per style (axis length, whorl lobes, opening, seam width);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the white colour variant + how it is held.

    python scripts/dev/assets/items/spiral_shell.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/spiral_shell.py --style simple --save

A conch-like sea snail shell lying on its side: the wide body whorl low on the left with the pink opening (lip)
facing the viewer and the short siphonal canal at the lower-left end, the spire of ever smaller whorls rising up
and right to a point, each whorl a bump on the outline with a slanted seam (suture) across the face: the spiral.
One rigid piece. Styles differ by shape language: rounded = soft overlapping whorl blobs in one hull, flat, a soft
shade band along the lower edge of the spire; simple = cut-card facets with sharp notches, the lower half in one
straight-chord shade; professional = real-ratio conch with shoulder knobs, hard underside shade, thin seams and a
gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, convex, clip, even, fillet, ribbon, shade_split, soft, split_pieces, spline  # noqa: E402,F401

META = dict(id="spiral_shell", name="spiral shell", emoji="1F41A", group="animals_nature", subgroup="animal-marine",
            tags=["shell", "seashell", "conch", "spiral", "beach", "sea", "ocean", "mollusc", "nature"], kind="prop",
            template="object_rigid", drawn="side", main="shell", tier=2,
            aliases=["seashell", "conch", "sea shell"])
LENGTH_CM = 15.0

SKELETON = {"body": (None, 0), "grip": ("body", 1)}

PROPS = {
    "rounded": {"L": 190, "W": 50, "p": 0.55, "seam": 5.0, "mouth": (0.1, 0.5), "slant": 0.05,
                "lobes": [(0.0, 0.3, 0.2, 0.26), (0.05, 0.62, 0.9, 1.04), (0.48, 0.8, 0.58, 0.6),
                          (0.68, 0.93, 0.36, 0.38), (0.84, 1.0, 0.2, 0.2)]},
    "simple": {"L": 192, "W": 48, "seam": 4.5, "mouth": (0.1, 0.5), "slant": 0.05,
               "lobes": [(0.0, 0.3, 0.22, 0.28), (0.05, 0.62, 0.9, 1.04), (0.5, 0.8, 0.58, 0.6),
                         (0.7, 0.93, 0.36, 0.38), (0.85, 1.0, 0.2, 0.2)]},
    "professional": {"L": 196, "W": 44, "p": 0.6, "seam": 2.4, "mouth": (0.08, 0.52), "slant": 0.04,
                     "lobes": [(0.0, 0.3, 0.16, 0.22), (0.05, 0.62, 0.88, 1.06), (0.5, 0.79, 0.54, 0.56),
                               (0.69, 0.9, 0.34, 0.35), (0.82, 0.96, 0.2, 0.2), (0.92, 1.0, 0.09, 0.09)],
                     "knobs": [(0.3, 0.04, 0.98), (0.4, 0.04, 1.02), (0.5, 0.04, 0.96)]},
}
TILT = -28.0
GRIP_T = 0.32


def axes():
    a = math.radians(TILT)
    return (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))


def to_xy(P, u, v):
    """Shell coords (u along the axis from the canal tip, v across, + = lower right) -> rig px; the middle of the
    axis sits on (0, 0)."""
    d, n = axes()
    u = u - P["L"] * 0.5
    return (round(d[0] * u + n[0] * v, 2), round(d[1] * u + n[1] * v, 2))


def xy(P, pts):
    return [to_xy(P, u, v) for u, v in pts]


def joints(P):
    return {"body": (0.0, 0.0), "grip": to_xy(P, P["L"] * GRIP_T, 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def lobe(P, t, t0, t1, k):
    if not t0 < t < t1:
        return 0.0
    s = math.sin(math.pi * (t - t0) / (t1 - t0))
    return k * s ** P.get("p", 1.0)


def half(P, t, side):
    """Half width (px) at t on one side (-1 upper, +1 lower): the widest whorl lobe there (the notches between
    neighbouring lobes are the seams on the outline)."""
    w = max((lobe(P, t, t0, t1, ku if side < 0 else kl) for t0, t1, ku, kl in P["lobes"]), default=0.0)
    if side < 0:
        for tc, dt, k in P.get("knobs", []):
            w = max(w, lobe({"p": 0.8}, t, tc - dt, tc + dt, k))
    return w * P["W"]


def outline_uv(P, ts):
    """Closed outline in (u, v): along the upper side canal tip -> apex, back along the lower side."""
    L = P["L"]
    up = [(t * L, -half(P, t, -1)) for t in ts]
    down = [(t * L, half(P, t, 1)) for t in reversed(ts[1:-1])]
    return up + down


def seams(P):
    """Each seam (suture) between neighbouring whorls: (t on the upper edge, t on the lower edge) where the two
    lobes cross (the notch), the lower end a little further on towards the apex (the spiral)."""
    out = []
    lobes = P["lobes"][1:]
    for (a0, a1, au, al), (b0, b1, bu, bl) in zip(lobes, lobes[1:]):
        best, tb = 9e9, None
        for i in range(400):
            t = b0 + (a1 - b0) * i / 399
            d = abs(lobe(P, t, a0, a1, au) - lobe(P, t, b0, b1, bu))
            if d < best:
                best, tb = d, t
        out.append((tb, tb + P["slant"]))
    return out


def seam_line(P, tu, tl, inset):
    """A seam's centre line across the face: from just inside the upper notch, bowing back towards the canal, to
    just inside the lower edge."""
    L = P["L"]
    vu = -half(P, tu, -1) + inset
    vl = half(P, tl, 1) - inset
    mid = ((tu + tl) * 0.5 - 0.035) * L
    return spline([(tu * L, vu), (mid, (vu + vl) * 0.5), (tl * L, vl)], per=6, closed=False)


def mouth_uv(P, n=24):
    """The opening (lip) on the near face of the body whorl: a long lens below the axis; outer edge just inside
    the flared lower outline, inner edge (the columella) bowed up towards the axis."""
    L, W = P["L"], P["W"]
    t0, t1 = P["mouth"]
    outer, inner = [], []
    for i in range(n + 1):
        t = t0 + (t1 - t0) * i / n
        s = math.sin(math.pi * i / n)
        vo = half(P, t, 1) * 0.84
        outer.append((t * L, vo))
        inner.append((t * L, vo - W * 0.62 * s ** 0.8))
    return outer, inner


def hollow_uv(P, outer, inner):
    """The dark inside of the opening: the upper (far) part of the lens (a hollow: the far, upper-left wall in
    shade, the lit lower right stays lip colour)."""
    n = len(outer) - 1
    mid = [(u, vi + (vo - vi) * 0.48) for (u, vo), (_, vi) in zip(outer, inner)]
    return inner[2:n - 1] + list(reversed(mid[2:n - 1]))


def draw_rounded(r, J, P):
    part(r, J, "body")
    L = P["L"]
    ts = [i / 120 for i in range(121)]
    hull = even(xy(P, outline_uv(P, ts)), 3)
    r.poly(hull, "$shell", smooth=True)
    band = [(t * L, half(P, t, 1) - 3.5) for t in [0.5 + i / 100 for i in range(45)]]
    back = [(u, v - 9.0 * math.sin(math.pi * (u / L - 0.5) / 0.44)) for u, v in reversed(band)]
    r.poly(even(xy(P, band + back), 3), "$shell.shade", smooth=True, stroke="none")
    for tu, tl in seams(P):
        line = xy(P, seam_line(P, tu, tl, 4.0))
        r.poly(ribbon(even(line, 3, False), P["seam"], P["seam"] * 0.7), "$shell.shade", smooth=True,
               stroke="none")
    outer, inner = mouth_uv(P)
    r.poly(even(xy(P, outer + list(reversed(inner[1:-1]))), 3), "$lip", smooth=True, stroke="none")
    r.poly(even(xy(P, hollow_uv(P, outer, inner)), 3), "$lip.shade", smooth=True, stroke="none")
    part(r, J, "grip")


def facet_ts(P):
    """Facet corners along the axis: the ends, each lobe's crest, each seam notch, and one corner between a crest
    and a notch on long spans (cut-card facets that keep the whorl steps sharp)."""
    keys = {0.0, 1.0} | {round((t0 + t1) / 2, 4) for t0, t1, _, _ in P["lobes"]} | {round(tu, 4) for tu, _ in seams(P)}
    keys = sorted(keys)
    out = []
    for a, b in zip(keys, keys[1:]):
        out.append(a)
        n = int((b - a) / 0.1)
        out += [a + (b - a) * i / (n + 1) for i in range(1, n + 1)]
    return out + [1.0]


def draw_simple(r, J, P):
    part(r, J, "body")
    L = P["L"]
    uv = outline_uv(P, facet_ts(P))
    rad = [2.0] * len(uv)
    hull = fillet(xy(P, uv), rad, n=3)
    r.poly(hull, "$shell")
    _lit, dark = shade_split(hull, to_xy(P, -10, P["W"] * 0.12), to_xy(P, L + 10, P["W"] * 0.02), least=6)
    for pc in split_pieces(dark):
        r.poly(pc, "$shell.shade", stroke="none")
    for tu, tl in seams(P):
        a = (tu * L, -half(P, tu, -1) + 3.0)
        b = (tl * L - 4, P["W"] * 0.1)
        w = P["seam"] / 2
        r.poly(xy(P, [(a[0] - w, a[1]), (a[0] + w, a[1]), (b[0] + w, b[1]), (b[0] - w, b[1])]), "$shell.shade",
               stroke="none")
    outer, inner = mouth_uv(P, n=8)
    lens = outer + list(reversed(inner[1:-1]))
    r.poly(fillet(xy(P, lens), 1.5, n=2), "$lip", stroke="none")
    r.poly(xy(P, hollow_uv(P, outer, inner)), "$lip.shade", stroke="none")
    part(r, J, "grip")


def draw_professional(r, J, P):
    part(r, J, "body")
    L, W = P["L"], P["W"]
    ts = [i / 160 for i in range(161)]
    hull = even(xy(P, outline_uv(P, ts)), 2.5)
    r.poly(hull, "$shell", smooth=True)
    band = [(t * L, half(P, t, 1) - 1.5) for t in [0.03 + i / 100 for i in range(92)]]
    back = [(u, v - 10.0 * math.sin(math.pi * (u / L - 0.03) / 0.92) ** 0.6) for u, v in reversed(band)]
    r.poly(even(xy(P, band + back), 2.5), "$shell.shade", smooth=True, stroke="none")
    for tu, tl in seams(P):
        line = xy(P, seam_line(P, tu, tl, 2.0))
        r.poly(ribbon(even(line, 3, False), P["seam"], P["seam"] * 0.6), "$shell.shade", smooth=True,
               stroke="none")
    for k in (0.42, 0.66):
        ridge = [(t * L, -half(P, t, -1) * k) for t in [0.16 + i / 40 for i in range(15)]]
        r.poly(ribbon(even(xy(P, ridge), 3, False), 1.8, 0.8), "$shell.light", smooth=True, stroke="none")
    outer, inner = mouth_uv(P)
    r.poly(even(xy(P, outer + list(reversed(inner[1:-1]))), 2.5), "$lip", smooth=True)
    r.poly(even(xy(P, hollow_uv(P, outer, inner)), 2.5), "$lip.shade", smooth=True, stroke="none")
    g = to_xy(P, L * 0.34, -W * 0.5)
    r.ellipse(g[0], g[1], L * 0.075, 2.2, "#ffffff", rotate=TILT - 4, stroke="none")
    part(r, J, "grip")


COLOURS = {
    "rounded": {"shell": "#ff9a4a", "lip": "#ff8fa3", "line": "#5a2a10"},
    "simple": {"shell": "#ff9a2e", "lip": "#ff8fa3", "line": "#9a5418"},
    "professional": {"shell": "#d9843a", "lip": "#e39aa0", "line": "#573418"},
}
VARIANTS = {
    "white": {
        "rounded": {"shell": "#f7efe2", "line": "#4a3826"},
        "simple": {"shell": "#fdf4e3", "line": "#644f38"},
        "professional": {"shell": "#f3ece0", "line": "#5a4a38"},
    },
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft overlapping whorl blobs in one hull, wide soft seams, flat with a soft shade band "
                   "under the spire",
        "simple": "cut-card facets with sharp seam notches, the lower half in one straight-chord shade",
        "professional": "a real-ratio conch with shoulder knobs, thin seams, a hard underside shade and a gloss "
                        "streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Spiral shell", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = LENGTH_CM / P["L"]
    r.asset(style=style, size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1),
                                  "d": round(P["W"] * 1.6 * k, 1)}, **META)
    for name, by_style in VARIANTS.items():
        r.variant("colour", name, colours=by_style[style])
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} conch-like spiral sea shell lying on its side, the wide body "
                             "whorl low left with its pink opening facing the viewer, the spire of smaller whorls "
                             f"rising up and right to a point: {LOOK[style]}; peach-orange by default, colour "
                             "variant white. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "spiral_shell"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"spiral_shell-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
