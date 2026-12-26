#!/usr/bin/env python3
"""Hamburger in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root = the bottom bun, standing on y 0), patty, cheese, lettuce, tomato, bun_top; the same
  part ids, parents and z order in every style;
- ``PROPS``: proportions per style (bun width, layer heights, dome height);
- ``draw_<style>(r, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the closed / open states (the top bun tips up off the stack,
  pivoting on its left rim).

    python scripts/dev/assets/items/hamburger.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/hamburger.py --style simple --save

Styles differ by shape language: rounded = soft blobs (a big egg dome, pill patty, scalloped lettuce, round cheese
drips), flat with one soft crescent on the dome's lower right, no gloss; simple = cut card (a faceted dome, block
layers, zigzag lettuce, sharp cheese triangles, straight-cut seeds), one straight-chord shade; professional =
real ratios, thin line, colour edges between the layers, a shade band under the dome and a white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, in_px  # noqa: E402

META = dict(id="hamburger", name="hamburger", emoji="1F354", group="food_drink", subgroup="food-prepared",
            tags=["hamburger", "burger", "cheeseburger", "food", "fast food", "lunch", "bun"], kind="food",
            template="object_rigid", drawn="side", main="bun", tier=1, aliases=["burger", "cheeseburger"])

SKELETON = {"body": (None, 0), "patty": ("body", 1), "cheese": ("body", 2), "lettuce": ("body", 3),
            "tomato": ("body", 4), "bun_top": ("body", 5)}

PROPS = {
    "rounded": {"W": 62, "b": 22, "p": 42, "c": 47, "l": 55, "t": 63, "dome": 118,
                "size": {"h": 10, "w": 12}},
    "simple": {"W": 62, "b": 21, "p": 41, "c": 46, "l": 54, "t": 61, "dome": 113, "n": 10,
               "size": {"h": 10, "w": 12}},
    "professional": {"W": 64, "b": 20, "p": 39, "c": 43, "l": 50, "t": 59, "dome": 107,
                     "size": {"h": 9.5, "w": 12}},
}


def joints(P):
    return {"body": (0, -P["b"] / 2), "patty": (0, -(P["b"] + P["p"]) / 2), "cheese": (0, -P["c"]),
            "lettuce": (0, -P["l"]), "tomato": (0, -P["t"]), "bun_top": (-P["W"] + 4, -P["t"] + 4)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def ell_pts(cx, cy, rx, ry, a0, a1, n=24):
    """Points along an ellipse from angle a0 to a1 (degrees, 0 = right, 90 = down)."""
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def wave(x0, x1, y, amp, n, phase=0.0):
    """Points of a wavy edge from x0 to x1 (n full waves)."""
    k = 6 * n
    return [(x0 + (x1 - x0) * i / k, y + amp * math.sin(phase + 2 * math.pi * n * i / k)) for i in range(k + 1)]


def draw_rounded(r, J, P):
    W, b, p, c, l, t, dome = P["W"], P["b"], P["p"], P["c"], P["l"], P["t"], P["dome"]
    part(r, J, "body")
    r.rrect(-W, -b - 4, 2 * W, b + 4, 13, "$bun")
    r.rrect(-W + 6, -6, 2 * W - 12, 4, 2, "$bun.shade", stroke="none")
    part(r, J, "patty")
    r.capsule((-W - 1, -(b + p) / 2), (W + 1, -(b + p) / 2), (p - b) / 2 + 2, fill="$patty")
    part(r, J, "cheese")
    hw = W - 4
    r.rrect(-hw, -c, 2 * hw, c - p + 6, 3, "$cheese")
    for x in (-hw + 7, hw - 9):
        r.capsule((x, -c + 3), (x + 1, -p + 9), 5.5, 4.5, fill="$cheese")
    part(r, J, "lettuce")
    lw = W + 4
    pts = ([(-lw + 2, -l), (-lw + 3, -p + 1)] + [(x, y + 2) for x, y in wave(-lw + 6, lw - 6, -c + 3, 3.2, 5)]
           + [(lw - 3, -p + 1), (lw - 2, -l)])
    r.poly(pts, "$lettuce", smooth=True)
    part(r, J, "tomato")
    r.capsule((-W + 12, -(l + t) / 2 + 1), (W - 12, -(l + t) / 2 + 1), (t - l) / 2 + 2, fill="$tomato")
    part(r, J, "bun_top")
    base = -t + 3
    hull = ell_pts(0, base, W + 1, dome + base, 180, 360, 28)
    hull += [(W - 2, base + 1), (W - 8, base + 3), (-W + 8, base + 3), (-W + 2, base + 1)]
    r.poly(hull, "$bun", smooth=True)
    r.poly(crescent(0, base, W - 3, dome + base - 3, 300, 360, 10), "$bun.shade", smooth=True, stroke="none")
    for sx, sy, a in ((-30, -dome + 26, -30), (-8, -dome + 14, -8), (16, -dome + 16, 14), (36, -dome + 30, 34),
                      (-44, -dome + 44, -46), (2, -dome + 34, 0), (-20, -dome + 40, -16), (26, -dome + 44, 20)):
        r.ellipse(sx, sy, 4.6, 2.6, "$seed", rotate=a, stroke="none")


def draw_simple(r, J, P):
    W, b, p, c, l, t, dome = P["W"], P["b"], P["p"], P["c"], P["l"], P["t"], P["dome"]
    part(r, J, "body")
    bun = [(-W, -b - 3), (W, -b - 3), (W, -8), (W - 8, 0), (-W + 8, 0), (-W, -8)]
    r.poly(bun, "$bun")
    _lit, dk = chord_split([(x * 0.97, y - 0.5) for x, y in bun], (W * 0.15, 0), (W, -b * 0.75), least=6)
    r.poly(dk, "$bun.shade", stroke="none")
    part(r, J, "patty")
    pt = [(-W - 3, -p), (W + 3, -p), (W + 3, -b - 6), (W - 3, -b + 1), (-W + 3, -b + 1), (-W - 3, -b - 6)]
    r.poly(pt, "$patty")
    _lit, dk = chord_split([(x * 0.97, y) for x, y in pt], (W * 0.2, -b + 1), (W + 3, -p + 9), least=6)
    r.poly(dk, "$patty.shade", stroke="none")
    part(r, J, "cheese")
    hw = W - 3
    r.poly([(-hw, -c), (hw, -c), (hw, -p + 4), (hw - 6, -p + 4), (hw - 11, -p + 14), (hw - 16, -p + 4),
            (-hw + 18, -p + 4), (-hw + 12, -p + 15), (-hw + 6, -p + 4), (-hw, -p + 4)], "$cheese")
    part(r, J, "lettuce")
    lw = W + 4
    zig = [(-lw + 3, -l)]
    n = 12
    for i in range(n + 1):
        x = -lw + 2 * lw * i / n
        zig.append((x, -c + (5 if i % 2 == 0 or i in (1, n - 1) else 0)))
    zig.append((lw - 3, -l))
    r.poly(zig, "$lettuce")
    part(r, J, "tomato")
    r.poly([(-W + 10, -t), (W - 10, -t), (W - 7, -t + 3), (W - 7, -l + 2), (W - 10, -l + 4), (-W + 10, -l + 4),
            (-W + 7, -l + 2), (-W + 7, -t + 3)], "$tomato")
    part(r, J, "bun_top")
    base = -t + 3
    n = P["n"]
    dm = [(W * math.cos(math.radians(180 + 180 * i / n)), base + (dome + base) * math.sin(math.radians(180 + 180 * i / n)))
          for i in range(n + 1)]
    dm = [(x, min(y, base)) for x, y in dm] + [(W - 4, base + 2), (-W + 4, base + 2)]
    r.poly(dm, "$bun")
    _lit, dk = chord_split([(x * 0.97, y + (1.5 if y < base else -0.5)) for x, y in dm],
                           (-W * 0.05, base + 2), (W * 0.95, -dome * 0.72), least=6)
    r.poly(dk, "$bun.shade", stroke="none")
    for sx, sy, a in ((-30, -dome + 24, -30), (-8, -dome + 12, -8), (16, -dome + 15, 14), (36, -dome + 30, 34),
                      (-44, -dome + 42, -46), (2, -dome + 32, 0), (-20, -dome + 38, -16)):
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        q = [(-5, 0), (0, -2.4), (5, 0), (0, 2.4)]
        r.poly([(sx + x * ca - y * sa, sy + x * sa + y * ca) for x, y in q], "$seed", stroke="none")


def draw_professional(r, J, P):
    W, b, p, c, l, t, dome = P["W"], P["b"], P["p"], P["c"], P["l"], P["t"], P["dome"]
    part(r, J, "body")
    bw = W - 5
    bun = ell_pts(0, -b + 2, bw, b - 2, 0, 180, 20) + [(-bw, -b), (-bw + 2, -b - 3), (bw - 2, -b - 3), (bw, -b)]
    r.poly(bun, "$bun", smooth=True)
    r.poly(crescent(0, -b + 2, bw - 1.5, b - 3.5, 10, 95, 5), "$bun.shade", smooth=True, stroke="none")
    part(r, J, "patty")
    r.capsule((-W + 5, -(b + p) / 2), (W - 5, -(b + p) / 2), (p - b) / 2 + 3, fill="$patty")
    r.poly([(-W + 7, -b + 0.5), (W - 7, -b + 0.5), (W - 9, -b + 2.6), (-W + 9, -b + 2.6)], "$patty.shade",
           stroke="none")
    part(r, J, "cheese")
    hw = W - 2
    r.poly([(-hw, -c), (hw, -c), (hw + 2, -p + 1), (hw - 8, -p + 2), (hw - 12, -p + 13), (hw - 17, -p + 2),
            (-hw + 20, -p + 2), (-hw + 13, -p + 14), (-hw + 7, -p + 2), (-hw - 2, -p + 1)], "$cheese", smooth=False)
    part(r, J, "lettuce")
    lw = W + 4
    pts = [(-lw + 2, -l)] + [(x, y + 1.5) for x, y in wave(-lw, lw, -c + 2, 2.2, 6)] + [(lw - 2, -l)]
    r.poly(pts, "$lettuce", smooth=True)
    part(r, J, "tomato")
    r.rrect(-W + 6, -t, 2 * W - 12, t - l + 2, 3, "$tomato")
    part(r, J, "bun_top")
    base = -t + 2
    hull = ell_pts(0, base, W + 1, dome + base, 180, 360, 32) + [(W - 2, base + 2), (-W + 2, base + 2)]
    r.poly(hull, "$bun", smooth=True)
    r.poly([(-W + 1, base - 4), (W - 1, base - 4), (W - 2, base + 2), (-W + 2, base + 2)], "$bun.shade",
           stroke="none")
    r.poly(crescent(0, base, W - 1, dome + base - 1, 300, 358, 7), "$bun.shade", smooth=True, stroke="none")
    for sx, sy, a in ((-30, -dome + 22, -30), (-8, -dome + 10, -8), (16, -dome + 13, 14), (36, -dome + 26, 34),
                      (4, -dome + 28, 0), (-18, -dome + 34, -16), (26, -dome + 40, 20),
                      (46, -dome + 42, 44)):
        r.ellipse(sx, sy, 3.6, 1.9, "$seed", rotate=a, stroke="none")
    r.ellipse(-W * 0.58, -dome + 34, 2.4, 9, "#ffffff", rotate=48, stroke="none")


COLOURS = {
    "rounded": {"bun": "#f0a03c", "patty": "#9a5228", "cheese": "#ffd23f", "lettuce": "#5cc46a",
                "tomato": "#e8443a", "seed": "#fff3dc", "line": "#5a3410"},
    "simple": {"bun": "#f0a03c", "patty": "#9a5228", "cheese": "#ffd23f", "lettuce": "#5cc46a",
               "tomato": "#e8443a", "seed": "#fff3dc", "line": "#8c5a1c"},
    "professional": {"bun": "#d9903e", "patty": "#7d4a2c", "cheese": "#e2b843", "lettuce": "#4e9a58",
                     "tomato": "#c94a3f", "seed": "#f8efdc", "line": "#573614"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft blob", "simple": "cut-card faceted", "professional": "clean clipart"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Hamburger", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.state("closed", {"bun_top": {"rotate": 0, "y": 0}})
    r.state("open", {"bun_top": {"rotate": -16, "y": in_px(-6)}})
    r.data["description"] = (f"{style.capitalize()} {LOOK[style]} hamburger seen from the side: sesame bun dome, "
                             f"tomato, wavy lettuce, cheese slice dripping over a brown patty, bottom bun; states "
                             f"closed / open (the top bun tips up off the stack).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "hamburger"),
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
        sheet.save(os.path.join(a.out, f"hamburger-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
