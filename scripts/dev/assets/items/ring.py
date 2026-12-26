#!/usr/bin/env python3
"""Ring in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the gold band + the setting, pivot at the band's centre), gem (the stone, behind the
  setting), wear (drawing-less attach point at the band's centre: worn on the person rig's hand_r); the same in
  every style;
- ``PROPS``: proportions per style (band radius / width, gem size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the sparkle state (gem glint) + silver / ruby variants.

    python scripts/dev/assets/items/ring.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/ring.py --style simple --save

Styles differ by shape language: rounded = one chunky soft band and a soft rounded stone, flat with a lower-right
shade band, no gloss; simple = a 12-facet band, a cut-card stone, straight-chord shades; professional = a slim
band at real ratio with a visible inner wall, a brilliant-cut stone held by prongs, hard shade + white gloss.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, even, fillet, shade_split  # noqa: E402

META = dict(id="ring", name="ring", emoji="1F48D", group="objects", subgroup="clothing",
            tags=["ring", "jewellery", "jewelry", "diamond", "engagement", "wedding", "gem", "wearable"],
            kind="object", template="object_rigid", drawn="side", main="gold", tier=1,
            aliases=["diamond ring", "engagement ring"])

SKELETON = {"body": (None, 0, "body"), "gem": ("body", -1, None), "wear": ("body", 2, None)}

PROPS = {
    "rounded": {"R": 54, "Ri": 35, "ry": 0.94, "gw": 66, "ch": 18, "ph": 30, "tw": 0.56, "sh": 14, "sw": 30,
                "size": {"h": 2.8, "w": 2.2}},
    "simple": {"R": 54, "Ri": 38, "ry": 0.94, "gw": 62, "ch": 16, "ph": 30, "tw": 0.5, "sh": 12, "sw": 26, "n": 12,
               "size": {"h": 2.8, "w": 2.2}},
    "professional": {"R": 52, "Ri": 42, "ry": 0.92, "gw": 56, "ch": 14, "ph": 28, "tw": 0.5, "sh": 9, "sw": 20,
                     "size": {"h": 2.7, "w": 2.1}},
}


def joints(P):
    cy = -P["R"] * P["ry"]
    return {"body": (0, cy), "gem": (0, 2 * cy - P["sh"] * 0.6), "wear": (0, cy)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def ell(cx, cy, rx, ry, a0, a1, n=24):
    """Points along an ellipse from angle a0 to a1 (degrees, 0 = right, 90 = down)."""
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def arc_band(cx, cy, ro, rio, ry, a0, a1, n=16):
    """An annulus sector (a stretch of the band) from angle a0 to a1."""
    return ell(cx, cy, ro, ro * ry, a0, a1, n) + ell(cx, cy, rio, rio * ry, a1, a0, n)


def ngon(cx, cy, rx, ry, n, rot=0.0):
    return [(cx + rx * math.cos(math.radians(rot + 360.0 * i / n)), cy + ry * math.sin(math.radians(rot + 360.0 * i / n)))
            for i in range(n)]


def gem_pts(P, top):
    """The stone side-on: table, crown, girdle, pavilion point (top = y of the table)."""
    g, tw = P["gw"] / 2, P["gw"] / 2 * P["tw"]
    yg = top + P["ch"]
    return [(-tw, top), (tw, top), (g, yg), (0, yg + P["ph"]), (-g, yg)], yg


def draw_rounded(r, J, P):
    R, Ri, ry = P["R"], P["Ri"], P["ry"]
    cx, cy = J["body"]
    top = cy - R * ry - P["sh"] - P["ph"] - P["ch"] + 8
    part(r, J, "body")
    r.ring(cx, cy, R, Ri, "$gold", ry_out=R * ry, ry_in=Ri * ry)
    r.poly(even(arc_band(cx, cy, R - 4, Ri + 4, ry, -10, 110), 3), "$gold.shade", smooth=True, stroke="none")
    sw, sh, yb = P["sw"], P["sh"], cy - R * ry + 4
    cup = [(-sw / 2 - 4, yb - sh), (sw / 2 + 4, yb - sh), (sw / 2 - 3, yb), (-sw / 2 + 3, yb)]
    r.poly(even(fillet(cup, 6), 3), "$gold", smooth=True)
    part(r, J, "gem")
    pts, yg = gem_pts(P, top)
    r.poly(even(fillet(pts, [5, 5, 6, 9, 6]), 3), "$gem", smooth=True)
    g = P["gw"] / 2
    r.poly(even(fillet([(0, yg), (g - 6, yg), (2, yg + P["ph"] - 8)], 3), 3), "$gem.shade", smooth=True,
           stroke="none")
    part(r, J, "wear")


def draw_simple(r, J, P):
    R, Ri, ry, n = P["R"], P["Ri"], P["ry"], P["n"]
    cx, cy = J["body"]
    top = cy - R * ry - P["sh"] - P["ph"] - P["ch"] + 7
    part(r, J, "body")
    outer = ngon(cx, cy, R, R * ry, n, -90)
    inner = ngon(cx, cy, Ri, Ri * ry, n, -90)
    r.poly(outer, "$gold", holes=[inner])
    k = [1, 2, 3, 4, 5, 6]
    r.poly([outer[i] for i in k] + [inner[i] for i in reversed(k)], "$gold.shade", stroke="none")
    sw, sh, yb = P["sw"], P["sh"], cy - R * ry + 3
    r.poly([(-sw / 2 - 3, yb - sh), (sw / 2 + 3, yb - sh), (sw / 2 - 3, yb), (-sw / 2 + 3, yb)], "$gold")
    part(r, J, "gem")
    pts, yg = gem_pts(P, top)
    r.poly(pts, "$gem")
    lit, dark = shade_split(pts, (P["gw"] * 0.12, top - 2), (-P["gw"] * 0.02, yg + P["ph"] + 2), least=6)
    if dark:
        r.poly(dark, "$gem.shade", stroke="none")
    part(r, J, "wear")


def draw_professional(r, J, P):
    R, Ri, ry = P["R"], P["Ri"], P["ry"]
    cx, cy = J["body"]
    top = cy - R * ry - P["sh"] - P["ph"] - P["ch"] + 6
    part(r, J, "body")
    r.ring(cx, cy, R, Ri, "$gold", ry_out=R * ry, ry_in=Ri * ry)
    r.poly(crescent(cx, cy, Ri + 1.5, Ri * ry + 1.5, 160, 290, -5), "$gold.shade", stroke="none")
    r.poly(arc_band(cx, cy, R - 0.5, R - 5.5, ry, -20, 120), "$gold.shade", stroke="none")
    r.poly(arc_band(cx, cy, R - 2.5, R - 5.5, ry, 200, 235, 8), "#ffffff", stroke="none")
    sw, sh, yb = P["sw"], P["sh"], cy - R * ry + 2.5
    r.poly(fillet([(-sw / 2, yb - sh), (sw / 2, yb - sh), (sw / 2 - 4, yb), (-sw / 2 + 4, yb)], 1.5), "$gold")
    part(r, J, "gem")
    pts, yg = gem_pts(P, top)
    g, tw, ph = P["gw"] / 2, P["gw"] / 2 * P["tw"], P["ph"]
    r.poly(pts, "$gem")
    r.poly([(tw, top), (g, yg), (tw * 0.35, yg)], "$gem.shade", stroke="none")
    r.poly([(0, yg), (g, yg), (0, yg + ph)], "$gem.shade", stroke="none")
    r.poly([(g * 0.45, yg), (g, yg), (0, yg + ph)], "$gem_deep", stroke="none")
    r.poly([(-tw, top), (-g, yg), (-tw * 0.35, yg)], "$gem.light", stroke="none")
    r.poly([(-tw * 0.8, top + 3), (-tw * 0.15, top + 3), (-tw * 0.55, top + 6.5)], "#ffffff", stroke="none")
    for sx in (-1, 1):
        x0 = sx * (sw / 2 - 3)
        r.poly([(x0 - 2.2, yb - sh + 1), (x0 + 2.2, yb - sh + 1), (sx * (g - 3) + 2.4, yg - 2),
                (sx * (g - 3) - 2.4, yg - 2)], "$gold")
    part(r, J, "wear")


COLOURS = {
    "rounded": {"gold": "#f0b040", "gem": "#bfe3ff", "line": "#5a3a10"},
    "simple": {"gold": "#ffd23f", "gem": "#bfe3ff", "line": "#8c6512"},
    "professional": {"gold": "#e2b843", "gem": "#d6ecfa", "gem_deep": "#9cc4e0", "line": "#5a4518"},
}
SILVER = {
    "rounded": {"gold": "#b8c4d2", "line": "#3a4350"},
    "simple": {"gold": "#b8c4d2", "line": "#5c6672"},
    "professional": {"gold": "#c4cad1", "line": "#474d55"},
}
RUBY = {"rounded": {"gem": "#e8443a"}, "simple": {"gem": "#e8443a"},
        "professional": {"gem": "#c94a3f", "gem_deep": "#8e2c26"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
GLOW = {"rounded": "#8fcbff", "simple": "#8fcbff", "professional": "#a6d2f2"}
GLOW_RAYS = {"rounded": 8, "simple": 8, "professional": 12}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky soft gold band with a soft rounded stone", "simple": "a 12-facet gold band with a "
        "straight-sided cut stone", "professional": "a slim gold band with a brilliant-cut stone in prongs"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Ring", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("plain", {"gem": {"swap": "plain"}})
    r.state("sparkle", {"gem": {"swap": "plain"}})
    gx, gy = J["gem"]
    r.glow((gx, gy - P["ph"] * 0.6), P["gw"] * 0.45, GLOW[style], states=("sparkle",), rays=GLOW_RAYS[style],
           parent="body", z=-5)
    r.variant("colour", "silver", colours=SILVER[style])
    r.variant("gem", "ruby", colours=RUBY[style])
    r.wear("hand_r", "centre", fit=0.35, pid="wear")
    r.data["description"] = (f"{style.capitalize()} ring standing upright: {LOOK[style]} on top; states plain / "
                             "sparkle (the stone glints); variants colour silver, gem ruby. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "ring"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"ring-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
