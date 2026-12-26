#!/usr/bin/env python3
"""Coin in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the coin's centre, standing on its edge on y 0), the same in every style;
- ``PROPS``: proportions per style (face radius, edge thickness, emblem size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the silver / copper colour variants.

    python scripts/dev/assets/items/coin.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/coin.py --style simple --save

Styles differ by shape language: rounded = one soft disc hull with the edge peeking out on the right, a sunk
ring and a soft star, flat with one lower-right shade crescent, no gloss; simple = faceted 12-sided disc, sharp
star, one straight-chord shade; professional = thin real-ratio disc with a milled edge band, rim ring, star
emblem, hard shade + white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent  # noqa: E402

META = dict(id="coin", name="coin", emoji="1FA99", group="objects", subgroup="money",
            tags=["coin", "money", "gold", "cash", "currency", "treasure"], kind="object", template="object_rigid",
            drawn="side", main="coin", tier=1, aliases=["gold coin"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"R": 62, "e": 16, "ring": 0.74, "star": 0.46, "size": {"h": 2.6, "w": 3.2, "d": 0.3}},
    "simple": {"R": 62, "e": 13, "ring": 0.76, "star": 0.48, "n": 12, "size": {"h": 2.6, "w": 3.0, "d": 0.3}},
    "professional": {"R": 64, "e": 10, "ring": 0.8, "star": 0.46, "size": {"h": 2.6, "w": 2.9, "d": 0.2}},
}


def joints(P):
    return {"body": (0, -P["R"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def star(cx, cy, ro, ri, n=5, rot=-90.0):
    pts = []
    for i in range(2 * n):
        a = math.radians(rot + 180.0 * i / n)
        rr = ro if i % 2 == 0 else ri
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def ngon(cx, cy, rx, ry, n, rot=0.0):
    return [(cx + rx * math.cos(math.radians(rot + 360.0 * i / n)), cy + ry * math.sin(math.radians(rot + 360.0 * i / n)))
            for i in range(n)]


def ell_pts(cx, cy, rx, ry, a0, a1, n=24):
    """Points along an ellipse from angle a0 to a1 (degrees, 0 = right, 90 = down)."""
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def draw_rounded(r, J, P):
    R, e = P["R"], P["e"]
    fx, cy = -e / 2, -R
    rx = R * 0.9
    part(r, J, "body")
    hull = ell_pts(fx, cy, rx, R, 90, 270, 18) + ell_pts(fx + e, cy, rx, R, -90, 90, 18)[1:-1]
    r.poly(hull, "$coin.shade", smooth=True)
    r.ellipse(fx, cy, rx, R - 1, "$coin", stroke="none")
    r.ellipse(fx, cy, rx * P["ring"], R * P["ring"], "$coin.shade", stroke="none")
    r.ellipse(fx + 1.5, cy + 1.5, rx * P["ring"] - 7, R * P["ring"] - 7, "$coin", stroke="none")
    r.poly(crescent(fx, cy, rx - 2, R - 2, -15, 100, 11), "$coin.shade", smooth=True, stroke="none")
    ro = R * P["star"]
    r.poly(star(fx, cy + 2, ro, ro * 0.55), "$coin.shade", smooth=True, stroke="none")


def draw_simple(r, J, P):
    R, e, n = P["R"], P["e"], P["n"]
    fx, cy = -e / 2, -R
    rx = R * 0.9
    face = ngon(fx, cy, rx, R, n, 90)
    edge = ngon(fx + e, cy, rx, R, n, 90)
    part(r, J, "body")
    hull = [p for p in edge if p[0] >= fx + e - 0.1] + [p for p in face if p[0] < fx + 0.1]
    hull.sort(key=lambda p: math.atan2(p[1] - cy, p[0] - (fx + e / 2)))
    r.poly(hull, "$coin.shade")
    r.poly(face, "$coin", stroke="none")
    r.poly([face[i % n] for i in range(n - 4, n + 1)], "$coin.shade", stroke="none")
    ring = ngon(fx, cy, rx * P["ring"], R * P["ring"], n, 90)
    r.poly(ring, "$coin.shade", stroke="none")
    r.poly(ngon(fx, cy, rx * P["ring"] - 6, R * P["ring"] - 6, n, 90), "$coin", stroke="none")
    ro = R * P["star"]
    r.poly(star(fx, cy + 2, ro, ro * 0.45), "$coin.shade", stroke="none")


def draw_professional(r, J, P):
    R, e = P["R"], P["e"]
    fx, cy = -e / 2, -R
    rx = R * 0.94
    part(r, J, "body")
    edge = ell_pts(fx, cy, rx, R, -90, 90, 20) + ell_pts(fx + e, cy, rx, R, 90, -90, 20)[1:-1]
    r.poly(edge, "$edge", smooth=True)
    for k in range(-5, 6):
        a = math.radians(k * 14)
        x0, y0 = fx + rx * math.cos(a) + 2.5, cy + R * math.sin(a)
        r.poly([(x0, y0 - 2.2), (x0 + e - 4, y0 - 2.2), (x0 + e - 4, y0 + 0.6), (x0, y0 + 0.6)],
               "$edge.shade", stroke="none")
    r.ellipse(fx, cy, rx, R, "$coin")
    r.poly(crescent(fx, cy, rx - 1, R - 1, -30, 120, 9), "$coin.shade", smooth=True, stroke="none")
    r.ellipse(fx, cy, rx * P["ring"], R * P["ring"], "$rim")
    r.ellipse(fx, cy, rx * P["ring"] - 4.5, R * P["ring"] - 4.5, "$coin")
    ro = R * P["star"]
    r.poly(star(fx, cy + 1.5, ro, ro * 0.44), "$rim")
    r.ellipse(fx - rx * 0.52, cy - R * 0.5, 4.2, 15, "#ffffff", rotate=38, stroke="none")


COLOURS = {
    "rounded": {"coin": "#f0b040", "line": "#5a3a10"},
    "simple": {"coin": "#ffd23f", "line": "#8c6512"},
    "professional": {"coin": "#e2b843", "edge": "#c99a2e", "rim": "#d4a93a", "line": "#5a4518"},
}
SILVER = {
    "rounded": {"coin": "#b8c4d2", "line": "#3a4350"},
    "simple": {"coin": "#b8c4d2", "line": "#5c6672"},
    "professional": {"coin": "#c4cad1", "edge": "#a4abb4", "rim": "#b3bac2", "line": "#474d55"},
}
COPPER = {
    "rounded": {"coin": "#d9813f", "line": "#4f2810"},
    "simple": {"coin": "#d9813f", "line": "#7f4518"},
    "professional": {"coin": "#c07a46", "edge": "#a3633a", "rim": "#b16e40", "line": "#4a2c18"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft round disc with a sunk ring and a soft star", "simple": "faceted 12-sided disc with a "
        "sharp star", "professional": "thin disc with a milled edge, a raised rim ring and a star emblem"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Coin", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.variant("colour", "silver", colours=SILVER[style])
    r.variant("colour", "copper", colours=COPPER[style])
    r.data["description"] = (f"{style.capitalize()} gold coin standing on its edge, turned a little so the edge "
                             f"shows on the right: {LOOK[style]}; colour variants silver and copper.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "coin"),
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
        sheet.save(os.path.join(a.out, f"coin-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
