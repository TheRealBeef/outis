#!/usr/bin/env python3
"""Fork and knife with plate (a place setting) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the plate, face-on, pivot at its centre) + fork (left) + knife (right): cutlery sticks
  out of the plate's silhouette in another material, so each is its own part (no std), pivot at its middle;
- ``PROPS``: proportions per style (plate radius, cutlery length / widths, tines, gap to the plate);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/fork_and_knife_with_plate.py                    # every style: check sheets
    python scripts/dev/assets/items/fork_and_knife_with_plate.py --style simple --save

A flat face-on thing: the plate seen from above (its known face, drawn as "side"), the fork upright on its left
(tines up), the knife upright on its right (blade up, edge towards the plate). Rounded = soft round plate with a
fat blue band, chunky 3-tine fork and paddle knife as soft hulls, one soft lower-right shade crescent, no gloss;
simple = 14-facet plate and well, square-cut 3-tine fork and straight-backed knife, straight-chord shades;
professional = real-ratio plate with rim, well and thin band, slim 4-tine fork and table knife at real ratios,
hard shade strips + white gloss streaks on the steel.

Default motion: pulse (food_drink). Rig coords: y down, ground at y 0, x 0 under the centre; light top left.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, ellipse_points, fillet, soft  # noqa: E402

META = dict(id="fork_and_knife_with_plate", name="fork and knife with plate", emoji="1F37D FE0F",
            group="food_drink", subgroup="dishware", kind="object", template="object_rigid", drawn="side",
            main="plate", tier=1, size_cm={"h": 26, "w": 37},
            tags=["plate", "fork", "knife", "cutlery", "dinner", "meal", "restaurant", "place setting", "dishware"],
            aliases=["place setting", "dinner plate", "plate and cutlery"])

SKELETON = {"body": (None, 0), "fork": ("body", 2), "knife": ("body", 2)}

PROPS = {
    "rounded": {"R": 68, "well": 0.66, "band": 0.83, "bw": 7, "L": 0.88, "wh": 29, "wn": 12, "we": 19, "tines": 3,
                "tg": 5, "td": 0.2, "kb": 20, "kn": 11, "ke": 19, "gap": 20, "kgap": 21},
    "simple": {"R": 64, "well": 0.66, "band": 0.84, "bw": 5, "L": 0.88, "wh": 30, "wn": 10, "we": 17, "tines": 3,
               "tg": 5, "td": 0.21, "kb": 19, "kn": 9, "ke": 16, "gap": 11},
    "professional": {"R": 66, "well": 0.64, "band": 0.86, "bw": 3, "L": 0.82, "wh": 22, "wn": 6, "we": 13,
                     "tines": 4, "tg": 3, "td": 0.22, "kb": 15, "kn": 6, "ke": 12, "gap": 9},
}


def joints(P):
    R = P["R"]
    xf = -(R + P["gap"] + P["wh"] / 2)
    xk = R + P.get("kgap", P["gap"]) + P["kb"] / 2 + 1
    return {"body": (0, -R), "fork": (xf, -R), "knife": (xk, -R)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def fork_pts(P, cx, cy, square=False):
    """Fork outline seen from above, tines up: sharp corner points (each style rounds them its own way)."""
    L = 2 * P["R"] * P["L"]
    top, bot = cy - L / 2, cy + L / 2
    wh, wn, we, n, g = P["wh"], P["wn"], P["we"], P["tines"], P["tg"]
    tw = (wh - (n - 1) * g) / n
    td = L * P["td"]
    left = [(cx - we / 2, bot), (cx - wn * 0.55, top + L * 0.5), (cx - wn / 2, top + L * 0.4),
            (cx - wh / 2, top + td + L * 0.1)]
    tines = []
    for i in range(n):
        x0 = cx - wh / 2 + i * (tw + g)
        tines += [(x0, top), (x0 + tw, top)]
        if i < n - 1:
            tines += [(x0 + tw, top + td), (x0 + tw + g, top + td)]
    right = [(cx + wh / 2, top + td + L * 0.1), (cx + wn / 2, top + L * 0.4), (cx + wn * 0.55, top + L * 0.5),
             (cx + we / 2, bot)]
    return left + tines + right


def knife_pts(P, cx, cy):
    """Knife seen from above, blade up, rounded tip, cutting edge on the left (towards the plate), straight back."""
    L = 2 * P["R"] * P["L"]
    top, bot = cy - L / 2, cy + L / 2
    kb, kn, ke = P["kb"], P["kn"], P["ke"]
    return [(cx - ke / 2, bot), (cx - kn / 2, top + L * 0.6), (cx - kb / 2, top + L * 0.55),
            (cx - kb / 2 - 1, top + L * 0.3), (cx - kb * 0.3, top + L * 0.06), (cx + kb * 0.15, top),
            (cx + kb / 2, top + L * 0.1), (cx + kb / 2, top + L * 0.55), (cx + kn / 2, top + L * 0.6),
            (cx + ke / 2, bot)]


def ngon(cx, cy, rad, n, rot=-90.0):
    return ellipse_points(cx, cy, rad, rad, n, rot)


def right_half(pts, cx, top, bot, lean=0.0):
    """The lower-right piece of a long upright shape cut by a near-vertical chord (simple shade)."""
    a, b = (cx + lean, bot + 4), (cx - lean, top - 4)
    p, q = chord_split(pts, a, b, least=3)
    if not p or not q:
        return p or q
    return p if sum(x for x, _ in p) / len(p) > sum(x for x, _ in q) / len(q) else q


def draw_rounded(r, J, P):
    R = P["R"]
    cx, cy = J["body"]
    part(r, J, "body")
    r.circle(cx, cy, R, "$plate")
    r.ring(cx, cy, R * P["band"] + P["bw"] / 2, R * P["band"] - P["bw"] / 2, "$band", stroke="none")
    r.circle(cx, cy, R * P["well"], "$well", stroke="none")
    r.poly(crescent(cx, cy, R - 4, R - 4, -10, 110, 9), "$plate.shade", smooth=True, stroke="none")
    fx, fy = J["fork"]
    part(r, J, "fork")
    r.poly(soft(fork_pts(P, fx, fy), 4, 64), "$steel", smooth=True)
    kx, ky = J["knife"]
    part(r, J, "knife")
    r.poly(soft(knife_pts(P, kx, ky), 6, 40), "$steel", smooth=True)


def draw_simple(r, J, P):
    R = P["R"]
    cx, cy = J["body"]
    part(r, J, "body")
    plate = ngon(cx, cy, R, 14)
    r.poly(plate, "$plate")
    _, dark = chord_split(plate, (cx - R, cy + R * 0.55), (cx + R, cy - R * 0.25), least=6)
    if dark:
        r.poly(dark, "$plate.shade", stroke="none")
    r.poly(ngon(cx, cy, R * P["band"] + P["bw"] / 2, 14), "$band", stroke="none",
           holes=[ngon(cx, cy, R * P["band"] - P["bw"] / 2, 14)])
    well = ngon(cx, cy, R * P["well"], 14)
    r.poly(well, "$well", stroke="none")
    L = 2 * R * P["L"]
    fx, fy = J["fork"]
    part(r, J, "fork")
    fk = fillet(fork_pts(P, fx, fy), 1.5, 2)
    r.poly(fk, "$steel")
    sh = right_half(fk, fx + 1, fy - L / 2, fy + L / 2, 1.5)
    if sh:
        r.poly(sh, "$steel.shade", stroke="none")
    kx, ky = J["knife"]
    part(r, J, "knife")
    kn = fillet(knife_pts(P, kx, ky), 2, 2)
    r.poly(kn, "$steel")
    sh = right_half(kn, kx + 2, ky - L / 2, ky + L / 2, 1.5)
    if sh:
        r.poly(sh, "$steel.shade", stroke="none")


def draw_professional(r, J, P):
    R = P["R"]
    cx, cy = J["body"]
    part(r, J, "body")
    r.circle(cx, cy, R, "$plate")
    r.poly(crescent(cx, cy, R - 2, R - 2, -20, 115, 7), "$plate.shade", smooth=True, stroke="none")
    r.ring(cx, cy, R * P["band"] + P["bw"] / 2, R * P["band"] - P["bw"] / 2, "$band")
    rw = R * P["well"]
    r.circle(cx, cy, rw, "$well")
    r.poly(crescent(cx, cy, rw - 1.5, rw - 1.5, 200, 330, 5), "$plate.shade", smooth=True, stroke="none")
    L = 2 * R * P["L"]
    fx, fy = J["fork"]
    part(r, J, "fork")
    fk = fillet(fork_pts(P, fx, fy), 1.2, 3)
    r.poly(fk, "$steel")
    sh = right_half(fk, fx + 1.5, fy - L / 2 + L * 0.3, fy + L / 2, 1.0)
    if sh:
        r.poly(sh, "$steel.shade", stroke="none")
    r.ellipse(fx - 1.6, fy + L * 0.25, 1.5, L * 0.13, "#ffffff", stroke="none")
    kx, ky = J["knife"]
    part(r, J, "knife")
    kn = fillet(knife_pts(P, kx, ky), 2, 3)
    r.poly(kn, "$steel")
    sh = right_half(kn, kx + 2.5, ky - L / 2 + L * 0.08, ky + L / 2, 1.0)
    if sh:
        r.poly(sh, "$steel.shade", stroke="none")
    r.ellipse(kx - 2, ky + L * 0.27, 1.6, L * 0.12, "#ffffff", stroke="none")
    r.ellipse(kx - 2.5, ky - L * 0.22, 1.6, L * 0.1, "#ffffff", stroke="none")


COLOURS = {
    "rounded": {"plate": "#ffffff", "well": "#eef3f9", "band": "#3d8bff", "steel": "#b8c4d2", "line": "#333b47"},
    "simple": {"plate": "#ffffff", "well": "#f1f4f8", "band": "#3d8bff", "steel": "#b8c4d2", "line": "#59626e"},
    "professional": {"plate": "#ffffff", "well": "#f4f6f9", "band": "#3a7cc4", "steel": "#c4cad1",
                     "line": "#474d55"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft round plate with a fat blue band, a chunky 3-tine fork and a paddle knife",
        "simple": "faceted plate and well, square-cut 3-tine fork and straight-backed knife, straight-chord shades",
        "professional": "real-ratio plate with a thin blue band, slim 4-tine fork and table knife with gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Fork and knife with plate", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.data["description"] = (f"{style.capitalize()} place setting seen from above: a white plate face-on with the "
                             f"fork upright on its left and the knife on its right: {LOOK[style]}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "fork_and_knife_with_plate"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"fork_and_knife_with_plate-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
