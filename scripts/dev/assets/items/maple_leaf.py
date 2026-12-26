#!/usr/bin/env python3
"""Maple leaf in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: one body part (root, pivot at the blade's centre), the same in every style: the leaf is one
  piece (blade + stalk in one outline); the built-in ``drift`` (its default motion, items row) carries it to
  and fro, rocking about the blade's centre like a falling leaf; sway / float rock it too;
- ``PROPS``: proportions per style (blade radius, lobe outline profile, sinus depth, stalk);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the colour variants.

    python scripts/dev/assets/items/maple_leaf.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/maple_leaf.py --style simple --save

Styles differ by shape language: rounded = five fat soft-tipped lobes with one soft side bump each, thick deep
ink, veins as soft shade-tone ribbons, no gloss; simple = five straight-sided cut-card lobes with one sharp side
tooth, one straight-chord shade lower right, straight shade veins; professional = real-ratio serrated lobes
(several teeth, deep sinuses), the far half folded into a hard shade along the midrib, thin light veins and a
light streak on the lit half.
The stalk end sits on y 0 (the leaf stands on it like the emoji; a hand can hold it there).

Rig coords: y down, stalk end at y 0, x 0 under the blade; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, ribbon  # noqa: E402

META = dict(id="maple_leaf", name="maple leaf", emoji="1F341", group="animals_nature", subgroup="plant-other",
            tags=["maple", "leaf", "autumn", "fall", "canada", "nature", "plant"], kind="plant",
            template="object_rigid", drawn="side", main="leaf", tier=1, aliases=["autumn leaf", "maple"])

SKELETON = {"body": (None, 0)}

LOBES = ((-27, 0.52), (27, 0.92), (90, 1.0), (153, 0.92), (207, 0.52))

PROPS = {
    "rounded": {"R": 92, "stem": 30, "sw": (9, 8),
                "prof": [(0.42, 0.21), (0.56, 0.26), (0.64, 0.35), (0.74, 0.22), (0.9, 0.12), (1.0, 0.0)],
                "sinus": (0.4, 0.33, 0.24), "fillet": 7},
    "simple": {"R": 92, "stem": 32, "sw": (7, 6),
               "prof": [(0.4, 0.18), (0.58, 0.22), (0.66, 0.36), (0.72, 0.17), (1.0, 0.0)],
               "sinus": (0.36, 0.3, 0.22), "fillet": 0},
    "professional": {"R": 92, "stem": 34, "sw": (4.5, 3.2),
                     "prof": [(0.36, 0.16), (0.48, 0.19), (0.57, 0.32), (0.62, 0.19), (0.77, 0.16), (0.82, 0.23),
                              (0.87, 0.1), (1.0, 0.0)],
                     "sinus": (0.33, 0.28, 0.2), "fillet": 0},
}
SIZE = {"h": 16, "w": 16}


def joints(P):
    R = P["R"]
    cy = -(P["stem"] + 0.17 * R)
    return {"body": (0, round(cy, 2))}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def _at(c, a, d):
    """Point d px from c at angle a (degrees, 0 = right, 90 = up; screen y down)."""
    return (round(c[0] + d * math.cos(math.radians(a)), 2), round(c[1] - d * math.sin(math.radians(a)), 2))


def leaf_outline(P, C):
    """The whole leaf as one outline: five lobes (side profile mirrored about each lobe axis), sinuses between
    them and the stalk at the bottom, stalk end on y 0. Returns (points, tips) with tips = each lobe's tip."""
    R, prof = P["R"], P["prof"]
    s_main, s_low, s_stem = P["sinus"]
    pts, tips = [], []
    n = len(LOBES)
    for i, (a, L) in enumerate(LOBES):
        k = L * R
        u = (math.cos(math.radians(a)), -math.sin(math.radians(a)))
        vb = (math.cos(math.radians(a - 90)), -math.sin(math.radians(a - 90)))
        va = (-vb[0], -vb[1])
        before = [(C[0] + u[0] * s * k + vb[0] * t * k, C[1] + u[1] * s * k + vb[1] * t * k) for s, t in prof]
        after = [(C[0] + u[0] * s * k + va[0] * t * k, C[1] + u[1] * s * k + va[1] * t * k) for s, t in prof]
        pts += before + list(reversed(after))[1:]
        tips.append(before[-1])
        if i < n - 1:
            nxt = LOBES[i + 1]
            depth = s_main if min(L, nxt[1]) > 0.7 else s_low
            pts.append(_at(C, (a + nxt[0]) / 2, depth * R))
    w0, w1 = P["sw"]
    top = C[1] + s_stem * R * 0.75
    pts.append(_at(C, 238, s_stem * R))
    bend = 3.0
    pts += [(-w0 / 2, top), (-w0 / 2 + bend * 0.5, top + (0 - top) * 0.5), (-w1 / 2 + bend, 0.0),
            (w1 / 2 + bend, 0.0), (w0 / 2 + bend * 0.5, top + (0 - top) * 0.5), (w0 / 2, top)]
    pts.append(_at(C, 302, s_stem * R))
    return [(round(x, 2), round(y, 2)) for x, y in pts], tips


def chord_pieces(points, a, b):
    """The parts of a concave outline on the right of the line a -> b (y down: the lower right for a line from
    lower left to upper right), one polygon per piece. clip() / chord_split() bridge a deeply lobed outline with
    zero-width seams along the cut; this pairs the crossings along the line instead."""
    def side(p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    d = (b[0] - a[0], b[1] - a[1])
    ring = []
    n = len(points)
    for i in range(n):
        p, q = points[i], points[(i + 1) % n]
        sp, sq = side(p), side(q)
        ring.append((p, None, sp > 0))
        if (sp > 0) != (sq > 0) and sp != sq:
            k = sp / (sp - sq)
            x = (p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k)
            ring.append((x, (x[0] - a[0]) * d[0] + (x[1] - a[1]) * d[1], True))
    cross = sorted((t, j) for j, (_, t, _) in enumerate(ring) if t is not None)
    partner = {}
    for m in range(0, len(cross) - 1, 2):
        partner[cross[m][1]] = cross[m + 1][1]
        partner[cross[m + 1][1]] = cross[m][1]
    L = len(ring)
    entries = [j for j in partner if ring[(j + 1) % L][2] and ring[(j + 1) % L][1] is None]
    seen, pieces = set(), []
    for start in entries:
        if start in seen:
            continue
        piece, j = [], start
        for _ in range(4 * L):
            seen.add(j)
            piece.append(ring[j][0])
            j = (j + 1) % L
            while ring[j][1] is None:
                piece.append(ring[j][0])
                j = (j + 1) % L
            piece.append(ring[j][0])
            j = partner[j]
            if j == start:
                break
        if len(piece) >= 3:
            pieces.append([(round(x, 2), round(y, 2)) for x, y in piece])
    return pieces


def veins(P, C, tips, share=0.82):
    """Centre lines of the midrib + lobe veins: from the blade's base out along each lobe axis."""
    base = (C[0], C[1] + 0.12 * P["R"])
    out = []
    for (a, L), tip in zip(LOBES, tips):
        end = (base[0] + (tip[0] - base[0]) * share, base[1] + (tip[1] - base[1]) * share)
        out.append((base, end))
    return out


def draw_rounded(r, J, P):
    C = J["body"]
    part(r, J, "body")
    leaf, tips = leaf_outline(P, C)
    r.poly(even(fillet(leaf, P["fillet"]), 3), "$leaf", smooth=True)
    for i, (a, b) in enumerate(veins(P, C, tips, share=0.7)):
        w = 6 if i == 2 else 5
        r.poly(ribbon(even([a, b], 4, closed=False), w, w * 0.7, tip=4), "$leaf.shade", smooth=True, stroke="none")


def draw_simple(r, J, P):
    C = J["body"]
    R = P["R"]
    part(r, J, "body")
    leaf, tips = leaf_outline(P, C)
    r.poly(leaf, "$leaf")
    for dark in chord_pieces(leaf, (C[0] - R, C[1] + R * 0.62), (C[0] + R, C[1] - R * 0.38)):
        r.poly(dark, "$leaf.shade", stroke="none")
    for i, (p, q) in enumerate(veins(P, C, tips, share=0.72)):
        w = 5 if i == 2 else 4
        r.poly(ribbon([p, q], w, w * 0.75, tip=3), "$leaf.shade", stroke="none")


def draw_professional(r, J, P):
    C = J["body"]
    R = P["R"]
    part(r, J, "body")
    leaf, tips = leaf_outline(P, C)
    r.poly(leaf, "$leaf")
    window = [(C[0] + 0.5, C[1] - R * 1.2), (C[0] + R * 1.3, C[1] - R * 1.2), (C[0] + R * 1.3, 40.0),
              (C[0] + 0.5, 40.0)]
    dark = clip(leaf, window)
    if dark:
        r.poly(dark, "$leaf.shade", stroke="none")
    for i, (p, q) in enumerate(veins(P, C, tips, share=0.86)):
        w = 3.0 if i == 2 else 2.4
        r.poly(ribbon([p, q], w, 1.0, tip=4), "$leaf.light", stroke="none")
    a, L = LOBES[3]
    s = _at(C, a + 9, 0.5 * L * R)
    r.ellipse(s[0], s[1], 3.2, 11, "$leaf.light", rotate=90 - a, stroke="none")


COLOURS = {
    "rounded": {"leaf": "#e8443a", "line": "#5a1410"},
    "simple": {"leaf": "#e8443a", "line": "#8e2a22"},
    "professional": {"leaf": "#c94a3f", "line": "#521e19"},
}
VARIANTS = {
    "orange": {"rounded": ("#ff7a2e", "#5a2408"), "simple": ("#ff9a2e", "#9a5410"),
               "professional": ("#d9843a", "#5a3214")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"),
               "professional": ("#e2b843", "#5a4518")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f6e38"),
              "professional": ("#4e9a58", "#1f3e23")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "five fat soft-tipped lobes with soft shade veins", "simple": "five straight-sided cut-card "
        "lobes with sharp side teeth and a straight-chord shade", "professional": "real-ratio serrated lobes, the "
        "far half shaded along the midrib, thin light veins"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Maple leaf", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"leaf": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} maple leaf standing on its stalk (stalk end on the ground "
                             f"line; drifts like a falling leaf): {LOOK[style]}; autumn red, colour variants "
                             f"{', '.join(VARIANTS)}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "maple_leaf"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"maple_leaf-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
