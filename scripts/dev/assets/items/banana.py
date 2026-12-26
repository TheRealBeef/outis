#!/usr/bin/env python3
"""Banana in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the fruit lying on its belly on y 0, ends curving up) + stem (own part: another
  material sticking out of the silhouette at the left end), the same in every style;
- ``PROPS``: proportions per style (length, curve, thickness, stem size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the green (unripe) colour variant.

    python scripts/dev/assets/items/banana.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/banana.py --style simple --save

Styles differ by shape language: rounded = one plump smooth crescent, capsule-ish stem, soft shade band along
the belly, no gloss; simple = a cut-card crescent of straight facets (the banana's ridges as corners), one
straight-chord shade, quad stem; professional = slim real-ratio curve, hard shade along the belly + a lit
ridge band and a white gloss streak, slim stem with a darker cut end.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="banana", name="banana", emoji="1F34C", group="food_drink", subgroup="food-fruit",
            tags=["banana", "fruit", "food", "yellow", "healthy", "snack"], kind="food", template="object_rigid",
            size_cm={"h": 7, "w": 19, "d": 4}, drawn="side", main="banana", tier=1)

SKELETON = {"body": (None, 0), "stem": ("body", -1)}

PROPS = {
    "rounded": {"R": 150, "T": 0.78, "hw": 30, "tip": 0.42, "neck": 0.36, "stem": 26, "sw": 15, "n": 28},
    "simple": {"R": 165, "T": 0.74, "hw": 26, "tip": 0.36, "neck": 0.32, "stem": 30, "sw": 12, "n": 6},
    "professional": {"R": 175, "T": 0.72, "hw": 23, "tip": 0.3, "neck": 0.28, "stem": 30, "sw": 9, "n": 28},
}


def centre(P, t):
    """Centreline point and outward (down) normal at sweep angle t (0 = middle, -T = stem end)."""
    R, hw = P["R"], P["hw"]
    return (R * math.sin(t), -hw - R * (1 - math.cos(t))), (math.sin(t), math.cos(t))


def half(P, t):
    """Half thickness at t: full in the middle, tapering to the stem neck (left) and the blunt tip (right)."""
    u = t / P["T"]
    end = P["neck"] if u < 0 else P["tip"]
    return P["hw"] * (end + (1 - end) * (1 - abs(u) ** 2.2) ** 0.7)


def edges(P, n=None, belly=1.0):
    """(outer = belly edge left -> right, inner = top edge left -> right)."""
    n = n or P["n"]
    T = P["T"]
    outer, inner = [], []
    for i in range(n + 1):
        t = -T + 2 * T * i / n
        (cx, cy), (nx, ny) = centre(P, t)
        h = half(P, t)
        outer.append((cx + nx * h * belly, cy + ny * h * belly))
        inner.append((cx - nx * h, cy - ny * h))
    return outer, inner


def band(P, k0, k1, t0, t1, n=24):
    T = P["T"]
    a, b = [], []
    for i in range(n + 1):
        f = i / n
        t = T * (t0 + (t1 - t0) * f)
        (cx, cy), (nx, ny) = centre(P, t)
        h = half(P, t)
        taper = math.sin(math.pi * f) ** 0.6
        km = k0 + (k1 - k0) * (1 - taper)
        a.append((cx + nx * h * k1, cy + ny * h * k1))
        b.append((cx + nx * h * km, cy + ny * h * km))
    return a + list(reversed(b[1:-1]))


def joints(P):
    (cx, cy), _ = centre(P, -P["T"])
    return {"body": (0, -P["hw"]), "stem": (round(cx + 4, 1), round(cy, 1))}


def stem_quad(P, J, back=8, taper=0.8):
    """Stem standing out of the left end along the curve's tangent, up and to the left."""
    sx, sy = J["stem"]
    T = P["T"]
    dx, dy = -math.cos(T), -math.sin(T)
    nx, ny = -dy, dx
    L, w = P["stem"], P["sw"] / 2
    x0, y0 = sx - dx * back, sy - dy * back
    x1, y1 = sx + dx * L, sy + dy * L
    return [(x0 + nx * w, y0 + ny * w), (x1 + nx * w * taper, y1 + ny * w * taper),
            (x1 - nx * w * taper, y1 - ny * w * taper), (x0 - nx * w, y0 - ny * w)], (dx, dy, nx, ny, x1, y1)


def _walk(pts, d):
    """Points of polyline ``pts`` from its end back along it for length d (end first)."""
    out = [pts[-1]]
    left = d
    for i in range(len(pts) - 1, 0, -1):
        (x1, y1), (x0, y0) = pts[i], pts[i - 1]
        L = math.hypot(x1 - x0, y1 - y0)
        if L >= left:
            k = left / L
            out.append((x1 + (x0 - x1) * k, y1 + (y0 - y1) * k))
            return out
        out.append((x0, y0))
        left -= L
    return out


def tip_cap(P, d=14, inset=2.5):
    """The blossom-end cap: the last d px of the body's own edges (right end), pulled an outline width inside so
    it never pokes past the silhouette (simple's facets included); a stroke-none marking."""
    outer, inner = edges(P)
    o, i = _walk(outer, d), _walk(inner, d)
    pts = list(reversed(o)) + i
    cx = sum(x for x, _ in pts) / len(pts)
    cy = sum(y for _, y in pts) / len(pts)
    out = []
    for x, y in pts:
        dx, dy = cx - x, cy - y
        L = math.hypot(dx, dy) or 1
        out.append((round(x + dx / L * inset, 2), round(y + dy / L * inset, 2)))
    return out


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def draw_rounded(r, J, P):
    outer, inner = edges(P)
    part(r, J, "body").poly(outer + list(reversed(inner)), "$banana", smooth=True)
    r.poly(band(P, 0.25, 0.9, -0.55, 0.85), "$banana.shade", smooth=True, stroke="none")
    r.poly(tip_cap(P, 16, 0.3), "$tip", smooth=True, stroke="none")
    q, _ = stem_quad(P, J, taper=0.85)
    part(r, J, "stem").poly(q, "$stem", smooth=True)


def draw_simple(r, J, P):
    outer, inner = edges(P)
    body = outer + list(reversed(inner))
    part(r, J, "body").poly(body, "$banana")
    (ax, ay), _ = centre(P, -P["T"] * 0.75)
    (bx, by), _ = centre(P, P["T"] * 0.95)
    _lit, dark = chord_split(body, (ax, ay + half(P, -P["T"] * 0.75) * 0.9), (bx, by + half(P, P["T"] * 0.95) * 0.85), least=6)
    if dark:
        r.poly(dark, "$banana.shade", stroke="none")
    r.poly(tip_cap(P, 15, 0.3), "$tip", stroke="none")
    q, _ = stem_quad(P, J, taper=0.75)
    part(r, J, "stem").poly(q, "$stem")


def draw_professional(r, J, P):
    outer, inner = edges(P)
    part(r, J, "body").poly(outer + list(reversed(inner)), "$banana", smooth=True)
    r.poly(band(P, 0.2, 0.95, -0.8, 0.95), "$banana.shade", smooth=True, stroke="none")
    r.poly(band(P, -0.2, -0.75, -0.7, 0.55), "$banana.light", smooth=True, stroke="none")
    r.poly(band(P, -0.42, -0.66, -0.55, -0.05, 14), "#ffffff", smooth=True, stroke="none")
    r.poly(tip_cap(P, 13, 0.3), "$tip", smooth=True, stroke="none")
    q, (dx, dy, nx, ny, x1, y1) = stem_quad(P, J, taper=0.85)
    part(r, J, "stem").poly(q, "$stem")
    w = P["sw"] / 2 * 0.85
    r.poly([(x1 + nx * w, y1 + ny * w), (x1 - nx * w, y1 - ny * w),
            (x1 - nx * w - dx * 4, y1 - ny * w - dy * 4), (x1 + nx * w - dx * 4, y1 + ny * w - dy * 4)],
           "$stem.shade", stroke="none")


COLOURS = {
    "rounded": {"banana": "#ffd23f", "stem": "#8fb04a", "tip": "#5d4037", "line": "#5a4410"},
    "simple": {"banana": "#ffd23f", "stem": "#8fb04a", "tip": "#5d4037", "line": "#8c6a12"},
    "professional": {"banana": "#e2b843", "stem": "#7f9447", "tip": "#5d4037", "line": "#5a4518"},
}
GREEN = {
    "rounded": {"banana": "#a8d24a", "stem": "#5c8a3a", "line": "#2f4a14"},
    "simple": {"banana": "#a8d24a", "stem": "#5c8a3a", "line": "#4f6e1c"},
    "professional": {"banana": "#9bbf4a", "stem": "#5f7f3a", "line": "#35481a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a plump smooth crescent with a soft belly shade", "simple": "a crescent of straight facets "
        "with one straight-chord shade", "professional": "a slim real-ratio curve with a hard belly shade, a lit "
        "ridge and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Banana", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "green", colours=GREEN[style])
    r.data["description"] = (f"{style.capitalize()} banana lying on its side, ends curving up, stem on the left: "
                             f"{LOOK[style]}; colour variant green (unripe).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "banana"),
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
        sheet.save(os.path.join(a.out, f"banana-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
