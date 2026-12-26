#!/usr/bin/env python3
""""popcorn" (a red-and-white striped paper box flaring to the top, heaped with fluffy popped kernels) in every
style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the box's front wall, on y 0) + corn_back (the back of the heap, in the shade tone,
  behind the box) + corn_front (the front of the heap, spilling over the rim, in front of the box); the same in
  every style;
- ``PROPS``: per style the box sizes and the kernels (x, y over the rim, radius, lobes, slot);
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata. Default motion: pulse (food).

    python scripts/dev/assets/items/popcorn.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/popcorn.py --style simple --save

Rounded = one soft box hull, chunky smooth-lobed kernels, a soft shade band down the box's right; simple = cut-card
box (straight sides, small corners), faceted kernels (straight cuts between the lobes), one straight-chord shade;
professional = a real box (slight flare, rolled rim line from the colour edges), tidy kernels each with a hard shade
on its lower right, a shade strip down the box's right and a white gloss streak on its left.

Rig coords: y down, ground at y 0, x 0 under the box centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, clip, fillet, soft  # noqa: E402

META = dict(id="popcorn", name="popcorn", emoji="1F37F", group="food_drink", subgroup="food-prepared",
            tags=["popcorn", "snack", "cinema", "movie", "film", "box", "kernels", "treat"], kind="food",
            template="object_rigid", drawn="side", main="box", tier=1,
            aliases=["pop corn", "movie snack", "cinema snack"])

SKELETON = {"body": (None, 0), "corn_back": ("body", -1), "corn_front": ("body", 1)}
HEIGHT_CM = 20

PROPS = {
    "rounded": {"bot": 30, "top": 46, "ty": -92,
                "back": [(-30, -22, 16, 5, "s"), (0, -38, 18, 5, "s"), (30, -24, 16, 4, "s")],
                "front": [(-35, -2, 15, 5, "c"), (-12, -6, 16, 4, "c"), (13, -3, 15, 5, "c"), (36, -1, 14, 4, "c"),
                          (-21, -26, 15, 4, "c"), (4, -28, 16, 5, "b"), (24, -20, 13, 4, "c")]},
    "simple": {"bot": 29, "top": 45, "ty": -92,
               "back": [(-30, -22, 16, 5, "s"), (0, -38, 18, 5, "s"), (30, -24, 16, 4, "s")],
               "front": [(-35, -2, 15, 5, "c"), (-12, -6, 16, 4, "c"), (13, -3, 15, 5, "c"), (36, -1, 14, 4, "c"),
                         (-21, -26, 15, 4, "c"), (4, -28, 16, 5, "b"), (24, -20, 13, 4, "c")]},
    "professional": {"bot": 27, "top": 42, "ty": -96,
                     "back": [(-28, -18, 12, 5, "s"), (-9, -32, 13, 5, "s"), (12, -34, 13, 4, "s"),
                              (30, -20, 12, 5, "s")],
                     "front": [(-34, -1, 11, 5, "c"), (-17, -4, 12, 4, "c"), (1, -2, 11, 5, "c"),
                               (18, -5, 12, 4, "b"), (35, 0, 11, 5, "c"), (-25, -19, 11, 4, "c"),
                               (-6, -21, 12, 5, "c"), (14, -23, 11, 4, "c"), (3, -38, 11, 5, "c"),
                               (28, -17, 10, 4, "c")]},
}

COLOURS = {
    "rounded": {"box": "#e8443a", "stripe": "#ffffff", "corn": "#fff3dc", "butter": "#ffd23f", "line": "#5a1410"},
    "simple": {"box": "#e8443a", "stripe": "#ffffff", "corn": "#fff3dc", "butter": "#ffd23f", "line": "#8f2a20"},
    "professional": {"box": "#c94a3f", "stripe": "#f8efdc", "corn": "#f8efdc", "butter": "#e2b843",
                     "line": "#50201a"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SLOT = {"c": "$corn", "b": "$butter", "s": "$corn.shade"}
STRIPES = [(-5 / 7, -3 / 7), (-1 / 7, 1 / 7), (3 / 7, 5 / 7)]


def joints(P):
    return {"body": (0, 0), "corn_back": (0, P["ty"]), "corn_front": (0, P["ty"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = pid if pid == "body" else None
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def half_w(P, y):
    """The box's half width at height y (0 at the ground, ty at the rim)."""
    return P["bot"] + (P["top"] - P["bot"]) * y / P["ty"]


def band(P, u0, u1, y0, y1):
    return [(u0 * half_w(P, y1), y1), (u1 * half_w(P, y1), y1), (u1 * half_w(P, y0), y0), (u0 * half_w(P, y0), y0)]


def kernel(cx, cy, rad, lobes, inner, n=None, phase=0.0):
    """A popped kernel: a puffy outline of ``lobes`` round bumps with notches between them. n None = one corner per
    lobe tip and notch (simple's facets), else n even samples (smooth)."""
    pts = []
    if n is None:
        for i in range(lobes * 2):
            a = math.pi * 2 * i / (lobes * 2) + phase
            k = 1.0 if i % 2 == 0 else inner
            pts.append((round(cx + rad * k * math.cos(a), 2), round(cy + rad * k * math.sin(a), 2)))
        return pts
    for i in range(n):
        a = math.pi * 2 * i / n
        k = inner + (1 - inner) * abs(math.cos(lobes * (a - phase) / 2)) ** 0.6
        pts.append((round(cx + rad * k * math.cos(a), 2), round(cy + rad * k * math.sin(a), 2)))
    return pts


def heap(r, J, P, draw_kernel, core=True):
    """Both halves of the heap; each part starts with a stroke-none core blob (the cluster rule) under its kernels."""
    ty = P["ty"]
    for pid, row in (("corn_back", "back"), ("corn_front", "front")):
        part(r, J, pid)
        ks = P[row]
        if core:
            xs = [x for x, _, _, _, _ in ks]
            ys = [ty + dy for _, dy, _, _, _ in ks]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            rx, ry = (max(xs) - min(xs)) / 2 + 4, (max(ys) - min(ys)) / 2 + 4
            slot = "$corn.shade" if row == "back" else "$corn"
            r.ellipse(cx, cy, rx, ry, slot, stroke="none")
        for i, (x, dy, rad, lobes, s) in enumerate(ks):
            draw_kernel(r, x, ty + dy, rad, lobes, SLOT[s], i, row)


def stripes(r, P, y0, y1, split=None, least=4):
    """The white stripes (stroke none); split = (a, b): the part past the line in the stripe's shade tone."""
    for u0, u1 in STRIPES:
        q = band(P, u0, u1, y0, y1)
        if split is None:
            r.poly(q, "$stripe", stroke="none")
            continue
        lit, dark = chord_split(q, split[0], split[1], least=least)
        if lit:
            r.poly(lit, "$stripe", stroke="none")
        if dark:
            r.poly(dark, "$stripe.shade", stroke="none")


def draw_rounded(r, J, P):
    def k(r, x, y, rad, lobes, slot, i, row):
        r.poly(kernel(x, y, rad, lobes, 0.74, n=40, phase=0.4 * i), slot, smooth=True)
    t, b, ty = P["top"], P["bot"], P["ty"]
    part(r, J, "body").poly(soft([(-t, ty), (t, ty), (b, 0), (-b, 0)], [10, 10, 12, 12], 40), "$box", smooth=True)
    line = ((b * 0.4, 0), (t * 0.4, ty))
    _, dark = chord_split([(-t + 5, ty + 4), (t - 5, ty + 4), (b - 6, -6), (-b + 6, -6)], *line, least=6)
    if dark:
        r.poly(soft(dark, 4, 20), "$box.shade", smooth=True, stroke="none")
    stripes(r, P, -6, ty + 4, split=line)
    heap(r, J, P, k)


def draw_simple(r, J, P):
    def k(r, x, y, rad, lobes, slot, i, row):
        r.poly(fillet(kernel(x, y, rad, lobes + 1, 0.8, phase=0.5 * i), 1.5, 2), slot)
    t, b, ty = P["top"], P["bot"], P["ty"]
    part(r, J, "body").poly(fillet([(-t, ty), (t, ty), (b, 0), (-b, 0)], 3, 2), "$box")
    line = ((-b * 0.45, 0), (t + 6, ty + 30))
    _, dark = chord_split([(-t + 4, ty + 3), (t - 4, ty + 3), (b - 3, -3), (-b + 3, -3)], *line, least=6)
    if dark:
        r.poly(dark, "$box.shade", stroke="none")
    stripes(r, P, -3, ty + 3, split=line)
    heap(r, J, P, k)


def draw_professional(r, J, P):
    def k(r, x, y, rad, lobes, slot, i, row):
        r.poly(kernel(x, y, rad, lobes, 0.84, n=40, phase=0.4 * i), slot, smooth=True)
        if row == "front":
            sh = "$butter.shade" if slot == "$butter" else "$corn.shade"
            d = rad * 0.15
            win = [(x + d + 2 * rad, y + d - 2 * rad), (x + d + 2 * rad, y + d + 2 * rad),
                   (x + d - 2 * rad, y + d + 2 * rad)]
            dark = clip(kernel(x, y, rad - 1.6, lobes, 0.84, n=40, phase=0.4 * i), win)
            if dark:
                r.poly(dark, sh, smooth=True, stroke="none")
    t, b, ty = P["top"], P["bot"], P["ty"]
    part(r, J, "body").poly(fillet([(-t, ty), (t, ty), (b, 0), (-b, 0)], [2, 2, 1.5, 1.5], 2), "$box")
    line = ((b * 0.62, 0), (t * 0.62, ty))
    _, dark = chord_split([(-t + 2, ty + 2), (t - 2, ty + 2), (b - 2, -2), (-b + 2, -2)], *line, least=3)
    if dark:
        r.poly(dark, "$box.shade", stroke="none")
    stripes(r, P, -2, ty + 2, split=line, least=3)
    r.poly(band(P, -0.93, -0.83, -14, ty + 22), "#ffffff", stroke="none")
    heap(r, J, P, k)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Popcorn", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    ks = P["back"] + P["front"]
    top = min(P["ty"] + dy - rad for _, dy, rad, _, _ in ks)
    w = max([abs(x) + rad for x, _, rad, _, _ in ks] + [P["top"]])
    meta = dict(META)
    meta["size_cm"] = {"h": HEIGHT_CM, "w": round(HEIGHT_CM * 2 * w / -top, 1)}
    r.asset(style=style, **meta)
    look = {"rounded": "chunky soft", "simple": "crisp cut-card", "professional": "clean realistic"}[style]
    r.data["description"] = (f"{style.capitalize()} popcorn, side view: a {look} red-and-white striped paper box "
                             "heaped with fluffy cream popped kernels; default motion pulse.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "popcorn"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"popcorn-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
