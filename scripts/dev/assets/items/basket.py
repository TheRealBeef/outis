#!/usr/bin/env python3
"""basket (wicker picnic basket) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the woven tub and its rim), handle (the arched wicker handle, behind the rim, its ends
  tucked into the tub) and cloth (the checked cloth bunched up above the rim, behind it: another material that
  sticks out of the silhouette, its own part);
- ``PROPS``: proportions per style (tub widths, height, rim, handle arch);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata. Default motion: sway (items table).

    python scripts/dev/assets/items/basket.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/basket.py --style simple --save

Styles differ by shape language: rounded = one soft tub hull with a pill rim, a chunky round handle, two soft weave
bands, a red cloth with a wavy cream stripe, no gloss; simple = a straight-sided tub cut by one straight chord, a
squared rim, a faceted handle arch, slat bands, a peaked cloth with a zigzag band; professional = a real-ratio picnic basket with a
basket-weave pattern, hard shade on the far side, a gloss streak on the handle and a gingham cloth.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402,F401

META = dict(id="basket", name="basket", emoji="1F9FA", group="objects", subgroup="household",
            tags=["basket", "wicker", "picnic", "hamper", "laundry", "woven", "carry"], kind="object",
            template="object_rigid", drawn="side", main="wicker", tier=1, aliases=["picnic basket", "hamper"])

SKELETON = {"body": (None, 0, "body"), "handle": ("body", -2, None), "cloth": ("body", -1, None)}

PROPS = {
    "rounded": {"bw": 58, "tw": 74, "H": 76, "rh": 16, "rw": 80, "ah": 62, "ht": 14, "ax": 60,
                "size": {"h": 40, "w": 42}},
    "simple": {"bw": 60, "tw": 74, "H": 78, "rh": 14, "rw": 79, "ah": 60, "ht": 12, "ax": 60,
               "size": {"h": 40, "w": 42}},
    "professional": {"bw": 64, "tw": 74, "H": 74, "rh": 11, "rw": 77, "ah": 64, "ht": 8, "ax": 58,
                     "size": {"h": 40, "w": 42}},
}


def joints(P):
    top = -P["H"] - P["rh"]
    return {"body": (0, -P["H"] / 2), "handle": (0, -P["H"] - P["rh"] / 2), "cloth": (-P["tw"] * 0.45, top)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def arch(cx, cy, rx, ry, t, n, drop):
    """The handle: a band of width t along a half ellipse (centre cx, cy; outer radii rx, ry) over the top, both
    legs run ``drop`` px down below cy (tucked into the tub). n points per edge (few = faceted)."""
    outer = [(round(cx + rx * math.cos(math.radians(a)), 2), round(cy + ry * math.sin(math.radians(a)), 2))
             for a in [180 + 180 * i / n for i in range(n + 1)]]
    inner = [(round(cx + (rx - t) * math.cos(math.radians(a)), 2), round(cy + (ry - t) * math.sin(math.radians(a)), 2))
             for a in [180 + 180 * i / n for i in range(n + 1)]]
    return [(cx - rx, cy + drop)] + outer + [(cx + rx, cy + drop), (cx + rx - t, cy + drop)] + \
        list(reversed(inner)) + [(cx - rx + t, cy + drop)]


def soft(pts, rad, n=3):
    """Rounded: each corner replaced by a short quadratic curve (fillet of about ``rad``)."""
    out = []
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % len(pts)]
        da, db = math.dist(a, p) or 1, math.dist(b, p) or 1
        ka, kb = min(rad, da * 0.45) / da, min(rad, db * 0.45) / db
        p0 = [p[0] + (a[0] - p[0]) * ka, p[1] + (a[1] - p[1]) * ka]
        p1 = [p[0] + (b[0] - p[0]) * kb, p[1] + (b[1] - p[1]) * kb]
        for k in range(n + 1):
            t = k / n
            out.append([round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p[0] + t * t * p1[0], 2),
                        round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p[1] + t * t * p1[1], 2)])
    return out


def even(pts, step):
    """Extra points along long edges about ``step`` apart (smoothing overshoots where a fillet meets a long edge)."""
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        n = max(1, int(math.dist(p, q) // max(step, 1)))
        out += [[round(p[0] + (q[0] - p[0]) * k / n, 2), round(p[1] + (q[1] - p[1]) * k / n, 2)] for k in range(n)]
    return out


def tub(P, y0=0.0, y1=None, inset=0.0):
    y1 = -P["H"] if y1 is None else y1

    def half(y):
        return P["bw"] + (P["tw"] - P["bw"]) * (-y / P["H"]) - inset
    return [(-half(y0), y0), (half(y0), y0), (half(y1), y1), (-half(y1), y1)]


def draw_rounded(r, J, P):
    H, rh, rw = P["H"], P["rh"], P["rw"]
    part(r, J, "body")
    hull = [(-P["bw"], 0), (P["bw"], 0), (P["tw"], -H), (rw, -H), (rw, -H - rh), (-rw, -H - rh), (-P["tw"], -H)]
    r.poly(even(soft(hull, 14), 8), "$wicker", smooth=True)
    for y0, y1 in ((-H * 0.3, -H * 0.42), (-H * 0.62, -H * 0.74)):
        band = tub(P, y0, y1, inset=7)
        r.poly(even(soft(band, 4), 6), "$wicker.shade", smooth=True, stroke="none")
    r.poly(even(soft(tub(P, -H + 9, -H + 1, inset=4), 3), 6), "$wicker.shade", smooth=True, stroke="none")
    part(r, J, "handle")
    r.poly(even(arch(0, -H - rh / 2, P["ax"] + P["ht"] / 2, P["ah"] + rh / 2, P["ht"], 16, 14), 7), "$wicker",
           smooth=True)
    top = -H - rh
    part(r, J, "cloth")
    r.poly(even(soft([(-70, top + 12), (-68, top - 12), (-54, top - 26), (-38, top - 20), (-22, top - 28),
                      (-6, top - 16), (-2, top + 12)], 10), 6), "$cloth", smooth=True)
    r.poly(even(soft([(-64, top - 7), (-50, top - 15), (-38, top - 10), (-22, top - 17), (-9, top - 8),
                      (-9, top - 3), (-22, top - 11), (-38, top - 4), (-50, top - 9), (-64, top - 1)], 2), 3),
           "$check", smooth=True, stroke="none")


def draw_simple(r, J, P):
    H, rh, rw = P["H"], P["rh"], P["rw"]
    part(r, J, "body")
    shape = [(-P["bw"] + 3, 0), (P["bw"] - 3, 0), (P["bw"], -3), (P["tw"], -H), (rw - 2, -H), (rw, -H - 2),
             (rw, -H - rh + 2), (rw - 2, -H - rh), (-rw + 2, -H - rh), (-rw, -H - rh + 2), (-rw, -H - 2),
             (-rw + 2, -H), (-P["tw"], -H), (-P["bw"], -3)]
    r.poly(shape, "$wicker")
    for y0, y1 in ((-H * 0.3, -H * 0.4), (-H * 0.62, -H * 0.72)):
        r.poly(tub(P, y0, y1, inset=6), "$wicker.shade", stroke="none")
    _, dark = chord_split(shape, (P["bw"] * 0.2, 2), (P["tw"] + 4, -H * 0.85), least=6)
    if dark:
        r.poly(dark, "$wicker.shade", stroke="none")
    r.poly(tub(P, -H + 8, -H, inset=3), "$wicker.shade", stroke="none")
    part(r, J, "handle")
    r.poly(arch(0, -H - rh / 2, P["ax"] + P["ht"] / 2, P["ah"] + rh / 2, P["ht"], 6, 12), "$wicker")
    top = -H - rh
    part(r, J, "cloth")
    r.poly([(-68, top + 12), (-66, top - 10), (-52, top - 26), (-38, top - 14), (-22, top - 28), (-6, top - 12),
            (-4, top + 12)], "$cloth")
    r.poly([(-63, top - 7), (-52, top - 19), (-38, top - 8), (-22, top - 21), (-10, top - 9), (-10, top - 3),
            (-22, top - 15), (-38, top - 2), (-52, top - 13), (-63, top - 1)], "$check", stroke="none")


def draw_professional(r, J, P):
    H, rh, rw = P["H"], P["rh"], P["rw"]
    part(r, J, "body")
    body = [(-P["bw"] + 3, 0), (P["bw"] - 3, 0), (P["bw"], -2.5), (P["tw"], -H), (rw, -H), (rw, -H - rh),
            (-rw, -H - rh), (-rw, -H), (-P["tw"], -H), (-P["bw"], -2.5)]
    r.poly(body, "$wicker")
    rows = 5
    for i in range(rows):
        y0, y1 = -H * (i + 0.18) / rows, -H * (i + 0.82) / rows
        band = tub(P, y0, y1, inset=4)
        xa, xb = band[0][0], band[1][0]
        n = 6
        for j in range(n):
            if (i + j) % 2:
                continue
            u0, u1 = xa + (xb - xa) * (j + 0.08) / n, xa + (xb - xa) * (j + 0.92) / n
            if u1 > P["tw"] * (0.55 + 0.23 * (-y0 / H)) - 2:
                continue
            r.rrect(u0, y1, u1 - u0, y0 - y1, 1.2, "$wicker.shade", stroke="none")
    _, dark = chord_split(tub(P), (P["tw"] * 0.55, 1), (P["tw"] * 0.78, -H), least=4)
    if dark:
        r.poly(dark, "$wicker.shade", stroke="none")
    r.rrect(-rw, -H - rh, 2 * rw, rh, 3, "$rim")
    r.rrect(-rw + 6, -H - rh + 2.5, rw * 0.9, 2.4, 1.2, "$rim.light", stroke="none")
    part(r, J, "handle")
    r.poly(arch(0, -H - rh / 2, P["ax"] + P["ht"] / 2, P["ah"] + rh / 2, P["ht"], 24, 10), "$rim", smooth=True)
    r.poly(crescent(0, -H - rh / 2, P["ax"] + P["ht"] / 2 - 2, P["ah"] + rh / 2 - 2, 200, 250, 3), "$rim.light",
           smooth=True, stroke="none")
    top = -H - rh
    part(r, J, "cloth")
    mound = [(-66, top + 10), (-65, top - 8), (-53, top - 24), (-38, top - 17), (-24, top - 26), (-9, top - 15),
             (-5, top + 10)]
    r.poly(mound, "$check", smooth=True)
    for i, y in enumerate(range(-24, 4, 6)):
        for j, x in enumerate(range(-62, -6, 6)):
            if (i + j) % 2 == 0 and inside((x + 3, y + 3), mound, 3.5, top):
                r.rrect(x, top + y, 6, 6, 0.6, "$cloth", stroke="none")
    r.poly([(-40, top - 15), (-33, top - 6), (-30, top + 2), (-35, top - 5)], "$check.shade", stroke="none")


def inside(p, poly, margin, top):
    """p (relative to the rim top y ``top``) at least ``margin`` px inside poly (a point-in-polygon test on the
    shrunk test points)."""
    x, y = p[0], p[1] + top
    for dx, dy in ((margin, 0), (-margin, 0), (0, margin), (0, -margin)):
        px, py, c = x + dx, y + dy, False
        for k in range(len(poly)):
            (x1, y1), (x2, y2) = poly[k - 1], poly[k]
            if (y1 > py) != (y2 > py) and px < x1 + (py - y1) * (x2 - x1) / (y2 - y1):
                c = not c
        if not c:
            return False
    return True


COLOURS = {
    "rounded": {"wicker": "#f0b040", "cloth": "#e8443a", "check": "#fff3dc", "line": "#5a3a10"},
    "simple": {"wicker": "#e8a64c", "cloth": "#e8443a", "check": "#fff3dc", "line": "#8a5a1c"},
    "professional": {"wicker": "#cf9f6e", "rim": "#b98552", "cloth": "#c94a3f", "check": "#f8efdc",
                     "line": "#533f2c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft golden tub with a chunky round handle and a red striped cloth",
        "simple": "straight-sided cut-card tub with a faceted handle and a peaked red cloth",
        "professional": "picnic basket with a basket-weave pattern, a bent wicker handle and a gingham cloth"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Basket", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} woven wicker basket with an arched handle over the top and a "
                             f"checked cloth over the rim: {LOOK[style]}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "basket"),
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
        sheet.save(os.path.join(a.out, f"basket-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
