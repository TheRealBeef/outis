#!/usr/bin/env python3
"""Sandwich in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root = the bottom slice, standing on y 0), lettuce, tomato, ham, cheese, bread_top; the same
  part ids, parents and z order in every style;
- ``PROPS``: proportions per style (slice half width, layer tops);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the closed / open states (the top slice tips up off the
  stack, pivoting on its left end).

    python scripts/dev/assets/items/sandwich.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/sandwich.py --style simple --save

Seen from the side as a cut stack: each bread slice is golden crumb with a crust cap (the top slice a crust arch
over the crumb, the bottom slice a crust tray under it); the fillings poke out at the ends. Styles differ by
shape language: rounded = soft pillows, pill tomato, scalloped lettuce, round cheese drips, flat, no gloss;
simple = cut card (chamfered blocks, zigzag lettuce, sharp cheese triangles), one straight-chord shade;
professional = real ratios (thinner slices), thin line, colour edges between the layers, shade bands under each
slice and a gloss streak on the top crust.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, in_px  # noqa: E402

META = dict(id="sandwich", name="sandwich", emoji="1F96A", group="food_drink", subgroup="food-prepared",
            tags=["sandwich", "food", "lunch", "bread", "snack", "ham", "cheese", "picnic"], kind="food",
            template="object_rigid", drawn="side", main="bread", tier=1, aliases=["sub", "club sandwich"])

SKELETON = {"body": (None, 0), "lettuce": ("body", 1), "tomato": ("body", 2), "ham": ("body", 3),
            "cheese": ("body", 4), "bread_top": ("body", 5)}

PROPS = {
    "rounded": {"W": 80, "b": 31, "l": 41, "t": 53, "h": 64, "c": 70, "top": 104, "size": {"h": 7.5, "w": 12.5}},
    "simple": {"W": 80, "b": 30, "l": 40, "t": 51, "h": 62, "c": 68, "top": 100, "size": {"h": 7.5, "w": 12.5}},
    "professional": {"W": 92, "b": 29, "l": 38, "t": 50, "h": 61, "c": 67, "top": 100,
                     "size": {"h": 6.5, "w": 13}},
}


def joints(P):
    return {"body": (0, -P["b"] / 2), "lettuce": (0, -(P["b"] + P["l"]) / 2), "tomato": (0, -(P["l"] + P["t"]) / 2),
            "ham": (0, -(P["t"] + P["h"]) / 2), "cheese": (0, -(P["h"] + P["c"]) / 2),
            "bread_top": (-P["W"] + 6, -P["c"] + 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def wave(x0, x1, y, amp, n, phase=0.0):
    """Points of a wavy edge from x0 to x1 (n full waves)."""
    k = 6 * n
    return [(x0 + (x1 - x0) * i / k, y + amp * math.sin(phase + 2 * math.pi * n * i / k)) for i in range(k + 1)]


def draw_rounded(r, J, P):
    W, b, l, t, h, c, top = P["W"], P["b"], P["l"], P["t"], P["h"], P["c"], P["top"]
    part(r, J, "body")
    r.rrect(-W, -b - 3, 2 * W, b + 3, 13, "$crust")
    r.rrect(-W + 8, -b - 3, 2 * W - 16, b - 3, 8, "$bread", stroke="none")
    r.rrect(-W + 10, -9, 2 * W - 20, 4, 2, "$bread.shade", stroke="none")
    part(r, J, "lettuce")
    lw = W + 7
    pts = ([(-lw + 3, -l), (-lw, -b + 2)] + [(x, y + 1) for x, y in wave(-lw + 6, lw - 6, -b + 2, 3.4, 5)]
           + [(lw, -b + 2), (lw - 3, -l)])
    r.poly(pts, "$lettuce", smooth=True)
    part(r, J, "tomato")
    r.capsule((-W + 6, -(l + t) / 2), (W - 6, -(l + t) / 2), (t - l) / 2 + 2, fill="$tomato")
    part(r, J, "ham")
    r.capsule((-W - 2, -(t + h) / 2), (W + 2, -(t + h) / 2), (h - t) / 2 + 2, fill="$ham")
    part(r, J, "cheese")
    hw = W - 1
    r.rrect(-hw, -c - 2, 2 * hw, c - h + 4, 3, "$cheese")
    for x0, x1 in ((-hw + 3, -hw - 3), (hw - 3, hw + 3)):
        r.capsule((x0, -c + 1), (x1, -t - 1), 5.5, 4.5, fill="$cheese")
    part(r, J, "bread_top")
    base = -c + 3
    r.rrect(-W, -top, 2 * W, top + base, 20, "$crust")
    r.rrect(-W + 8, -top + 9, 2 * W - 16, top + base - 12, 12, "$bread", stroke="none")
    r.rrect(-W + 10, base - 10, 2 * W - 20, 5, 2.5, "$bread.shade", stroke="none")


def chamfer(x0, y0, x1, y1, k):
    return [(x0 + k, y0), (x1 - k, y0), (x1, y0 + k), (x1, y1 - k), (x1 - k, y1), (x0 + k, y1), (x0, y1 - k),
            (x0, y0 + k)]


def draw_simple(r, J, P):
    W, b, l, t, h, c, top = P["W"], P["b"], P["l"], P["t"], P["h"], P["c"], P["top"]
    part(r, J, "body")
    r.poly(chamfer(-W, -b - 3, W, 0, 7), "$crust")
    crumb = chamfer(-W + 8, -b - 3, W - 8, -6, 4)
    r.poly(crumb, "$bread", stroke="none")
    _lit, dk = chord_split(crumb, (W * 0.25, -6), (W - 8, -b + 2), least=4)
    r.poly(dk, "$bread.shade", stroke="none")
    part(r, J, "lettuce")
    lw = W + 7
    zig = [(-lw + 3, -l), (-lw, -b + 2)]
    n = 14
    for i in range(n + 1):
        x = -lw + 4 + (2 * lw - 8) * i / n
        zig.append((x, -b + (5 if i % 2 == 0 else -1)))
    zig += [(lw, -b + 2), (lw - 3, -l)]
    r.poly(zig, "$lettuce")
    part(r, J, "tomato")
    r.poly(chamfer(-W + 4, -t - 1, W - 4, -l + 2, 3), "$tomato")
    part(r, J, "ham")
    r.poly(chamfer(-W - 3, -h - 1, W + 3, -t + 1, 3), "$ham")
    part(r, J, "cheese")
    hw = W - 1
    r.poly([(-hw, -c - 2), (hw, -c - 2), (hw + 4, -c + 2), (hw + 4, -t - 3), (hw - 1, -h + 1), (-hw + 1, -h + 1),
            (-hw - 4, -t - 3), (-hw - 4, -c + 2)], "$cheese")
    part(r, J, "bread_top")
    base = -c + 3
    r.poly(chamfer(-W, -top, W, base, 12), "$crust")
    crumb = chamfer(-W + 8, -top + 8, W - 8, base - 4, 7)
    r.poly(crumb, "$bread", stroke="none")
    _lit, dk = chord_split(crumb, (W * 0.1, base - 4), (W - 8, -top + 20), least=4)
    r.poly(dk, "$bread.shade", stroke="none")


def draw_professional(r, J, P):
    W, b, l, t, h, c, top = P["W"], P["b"], P["l"], P["t"], P["h"], P["c"], P["top"]
    part(r, J, "body")
    r.rrect(-W, -b - 2, 2 * W, b + 2, 7, "$crust")
    r.rrect(-W + 5, -b - 2, 2 * W - 10, b - 2, 4, "$bread")
    r.rrect(-W + 6, -8, 2 * W - 12, 3.5, 1.5, "$bread.shade", stroke="none")
    part(r, J, "lettuce")
    lw = W + 5
    pts = ([(-lw + 2, -l), (-lw, -b + 1)] + [(x, y + 1) for x, y in wave(-lw + 4, lw - 4, -b + 1, 2.4, 7)]
           + [(lw, -b + 1), (lw - 2, -l)])
    r.poly(pts, "$lettuce", smooth=True)
    part(r, J, "tomato")
    r.rrect(-W + 4, -t - 1, 2 * W - 8, t - l + 3, 4, "$tomato")
    r.rrect(-W + 6, -l - 1.5, 2 * W - 12, 2.6, 1.2, "$tomato.shade", stroke="none")
    part(r, J, "ham")
    r.poly([(-W - 4, -h), (W + 2, -h - 1), (W + 6, -h + 3), (W + 7, -t + 1), (-W - 2, -t + 2), (-W - 5, -t - 2)],
           "$ham", smooth=False)
    r.rrect(-W + 2, -t - 2, 2 * W - 2, 2.4, 1.2, "$ham.shade", stroke="none")
    part(r, J, "cheese")
    hw = W - 1
    r.poly([(-hw, -c - 1.5), (hw, -c - 1.5), (hw + 4, -c + 1.5), (hw + 5, -t - 4), (hw + 1, -t - 2),
            (hw - 2, -h + 1), (-hw + 2, -h + 1), (-hw - 1, -t - 2), (-hw - 5, -t - 4), (-hw - 4, -c + 1.5)],
           "$cheese", smooth=False)
    part(r, J, "bread_top")
    base = -c + 2
    r.rrect(-W, -top, 2 * W, top + base, 12, "$crust")
    r.rrect(-W + 5, -top + 5, 2 * W - 10, top + base - 7, 8, "$bread")
    r.rrect(-W + 6, base - 7, 2 * W - 12, 4, 1.5, "$bread.shade", stroke="none")
    r.ellipse(-W * 0.55, -top + 2.6, 15, 1.5, "$crust.light", stroke="none")


COLOURS = {
    "rounded": {"bread": "#f7c65c", "crust": "#d98a32", "lettuce": "#5cc46a", "tomato": "#e8443a",
                "ham": "#ff8fa3", "cheese": "#ffe14d", "line": "#5a3a10"},
    "simple": {"bread": "#f7c65c", "crust": "#d98a32", "lettuce": "#5cc46a", "tomato": "#e8443a",
               "ham": "#ff8fa3", "cheese": "#ffe14d", "line": "#8c5a1c"},
    "professional": {"bread": "#e7c27a", "crust": "#b9773d", "lettuce": "#4e9a58", "tomato": "#c94a3f",
                     "ham": "#e3909a", "cheese": "#e8c64e", "line": "#5a3c18"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft blob", "simple": "cut-card", "professional": "clean clipart"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Sandwich", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.state("closed", {"bread_top": {"rotate": 0, "y": 0}})
    r.state("open", {"bread_top": {"rotate": -14, "y": in_px(-8)}})
    r.data["description"] = (f"{style.capitalize()} {LOOK[style]} sandwich seen from the side: two golden bread "
                             f"slices with crust caps around cheese drooping at the ends, pink ham, red tomato "
                             f"and a wavy green lettuce leaf; states closed / open (the top slice tips up).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "sandwich"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"sandwich-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
