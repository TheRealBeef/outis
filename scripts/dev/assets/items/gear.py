#!/usr/bin/env python3
"""Gear in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the wheel's centre, standing on its bottom tooth on y 0), the same in every
  style; the built-in ``spin`` motion (items row) turns the whole drawing about its centre, so no extra parts;
- ``PROPS``: proportions per style (tip / root radius, tooth count, hub and axle hole);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the brass / iron colour variants.

    python scripts/dev/assets/items/gear.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/gear.py --style simple --save

Styles differ by shape language: rounded = one soft toothed hull (chunky round-tipped teeth), a sunk face ring,
a round hub and axle hole, one soft lower-right shade crescent, no gloss; simple = straight-sided trapezoid teeth,
an octagon hub and hole, one straight-chord shade; professional = many slim real-profile teeth, a recessed web
with lightening holes, raised hub with a keyed axle bore, hard shade + white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="gear", name="gear", emoji="2699 FE0F", group="objects", subgroup="tool",
            tags=["gear", "cog", "cogwheel", "settings", "machine", "mechanism", "tool"], kind="object",
            template="object_rigid", drawn="side", main="metal", tier=1, aliases=["cog", "cogwheel"])

SKELETON = {"body": (None, 0), "shade": ("body", 1)}

PROPS = {
    "rounded": {"Ro": 66, "Rr": 50, "n": 8, "face": 38, "hub": 22, "hole": 10, "size": {"h": 8, "w": 8}},
    "simple": {"Ro": 66, "Rr": 52, "n": 8, "tip": 0.17, "base": 0.27, "face": 40, "hub": 21, "hole": 10,
               "size": {"h": 8, "w": 8}},
    "professional": {"Ro": 68, "Rr": 58, "n": 14, "tip": 0.15, "base": 0.26, "web": 47, "hub": 19, "hole": 9,
                     "holes": 5, "size": {"h": 8, "w": 8}},
}


def centre(style, P):
    """Wheel centre above the ground: the bottom tooth's (flat) tip stands on y 0."""
    if style == "rounded":
        return -P["Ro"]
    ta = math.pi * 2 / P["n"] * P["tip"]
    return -P["Ro"] * math.cos(ta)


def part(r, J, pid):
    parent, z = SKELETON[pid]
    if pid == "shade":
        return r.part(pid, list(J["body"]), parent=parent, z=z, steady=True)
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def ngon(cx, cy, rx, ry, n, rot=0.0):
    return [(cx + rx * math.cos(math.radians(rot + 360.0 * i / n)), cy + ry * math.sin(math.radians(rot + 360.0 * i / n)))
            for i in range(n)]


def teeth_trapezoid(cx, cy, Ro, Rr, n, tip, base, root_pts=3):
    """Straight-sided teeth: per tooth root corner, two tip corners, root corner, then a short root arc. One tooth
    points straight down (90 degrees) so the wheel stands on its flat tip."""
    pitch = 2 * math.pi / n
    pts = []
    for i in range(n):
        th = math.pi / 2 + i * pitch
        ta, ba = pitch * tip, pitch * base
        for rr, a in ((Rr, th - ba), (Ro, th - ta), (Ro, th + ta), (Rr, th + ba)):
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        a0, a1 = th + ba, th + pitch - ba
        for k in range(1, root_pts):
            a = a0 + (a1 - a0) * k / root_pts
            pts.append((cx + Rr * math.cos(a), cy + Rr * math.sin(a)))
    return pts


def teeth_soft(cx, cy, Ro, Rr, n, k=2.4, per=18):
    """Chunky round-tipped teeth: radius = root + height x a soft square wave (tanh of cos), densely sampled so
    the polygon is smooth without spline overshoot."""
    pts = []
    for j in range(n * per):
        a = 2 * math.pi * j / (n * per)
        w = 0.5 + 0.5 * math.tanh(k * math.cos(n * (a - math.pi / 2))) / math.tanh(k)
        rr = Rr + (Ro - Rr) * w
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def draw_rounded(r, J, P):
    cy = J["body"][1]
    part(r, J, "body")
    r.poly(teeth_soft(0, cy, P["Ro"], P["Rr"], P["n"]), "$metal", smooth=True)
    part(r, J, "shade")
    f = P["face"]
    r.ellipse(0, cy, f, f, "$metal.shade", stroke="none")
    r.ellipse(-1.5, cy - 1.5, f - 7, f - 7, "$metal", stroke="none")
    r.poly(crescent(-1.5, cy - 1.5, f - 9, f - 9, -10, 100, 8), "$metal.shade", smooth=True, stroke="none")
    r.ellipse(0, cy, P["hub"], P["hub"], "$hub", stroke="none")
    r.ellipse(0, cy, P["hole"], P["hole"], "$hole", stroke="none")


def draw_simple(r, J, P):
    cy = J["body"][1]
    part(r, J, "body")
    gear = teeth_trapezoid(0, cy, P["Ro"], P["Rr"], P["n"], P["tip"], P["base"])
    r.poly(gear, "$metal")
    part(r, J, "shade")
    disc = ngon(0, cy, P["Rr"] - 1.5, P["Rr"] - 1.5, 24, 7.5)
    a, b = (-P["Ro"] * 0.45, cy + P["Ro"] + 4), (P["Ro"] + 4, cy - P["Ro"] * 0.4)
    _lit, dark = chord_split(disc, a, b, least=6)
    if dark:
        r.poly(dark, "$metal.shade", stroke="none")
    f = P["face"]
    ring = ngon(0, cy, f, f, 12, 15)
    r.poly(ring, "$metal.shade", stroke="none")
    r.poly(ngon(0, cy, f - 7, f - 7, 12, 15), "$metal", stroke="none")
    hub = ngon(0, cy, P["hub"], P["hub"], 8, 22.5)
    r.poly(hub, "$hub", stroke="none")
    _hl, hd = chord_split(hub, (-P["hub"] * 0.3, cy + P["hub"] + 2), (P["hub"] + 2, cy - P["hub"] * 0.3), least=4)
    if hd:
        r.poly(hd, "$hub.shade", stroke="none")
    r.poly(ngon(0, cy, P["hole"], P["hole"], 8, 22.5), "$hole", stroke="none")


def draw_professional(r, J, P):
    cy = J["body"][1]
    part(r, J, "body")
    gear = teeth_trapezoid(0, cy, P["Ro"], P["Rr"], P["n"], P["tip"], P["base"], root_pts=2)
    r.poly(gear, "$metal")
    w = P["web"]
    r.ellipse(0, cy, w, w, "$web")
    hr = (w + P["hub"]) / 2 + 1
    for i in range(P["holes"]):
        a = math.radians(-90 + 360.0 * i / P["holes"])
        r.ellipse(hr * math.cos(a), cy + hr * math.sin(a), 8.5, 8.5, "$hole")
    h = P["hub"]
    r.ellipse(0, cy, h, h, "$metal")
    ho = P["hole"]
    bore = [(ho * math.cos(math.radians(a)), cy + ho * math.sin(math.radians(a))) for a in range(-62, 243, 12)]
    bore = [(-3.2, cy - ho - 3.5), (3.2, cy - ho - 3.5)] + bore
    r.poly(bore, "$hole")
    part(r, J, "shade")
    r.poly(crescent(0, cy, P["Rr"] - 2, P["Rr"] - 2, -25, 115, 7), "$metal.shade", smooth=True, stroke="none")
    r.poly(crescent(0, cy, w - 1, w - 1, 200, 330, 6), "$web.shade", smooth=True, stroke="none")
    r.poly(crescent(0, cy, h - 1.5, h - 1.5, -20, 110, 4), "$metal.shade", smooth=True, stroke="none")
    r.poly([(-P["Ro"] * 0.62, cy - P["Ro"] * 0.22), (-P["Ro"] * 0.5, cy - P["Ro"] * 0.48),
            (-P["Ro"] * 0.28, cy - P["Ro"] * 0.64), (-P["Ro"] * 0.31, cy - P["Ro"] * 0.58),
            (-P["Ro"] * 0.52, cy - P["Ro"] * 0.41), (-P["Ro"] * 0.6, cy - P["Ro"] * 0.2)],
           "#ffffff", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"metal": "#b8c4d2", "hub": "#9aa3ad", "hole": "#4a4f5a", "line": "#2c333c"},
    "simple": {"metal": "#9aa3ad", "hub": "#b8c4d2", "hole": "#4a4f5a", "line": "#4c535c"},
    "professional": {"metal": "#c4cad1", "web": "#a9b0b8", "hole": "#6b717a", "line": "#4a4f56"},
}
BRASS = {
    "rounded": {"metal": "#f0b040", "hub": "#d9963a", "hole": "#5d4037", "line": "#5a3a10"},
    "simple": {"metal": "#ffd23f", "hub": "#f0b040", "hole": "#5d4037", "line": "#8c6512"},
    "professional": {"metal": "#e2b843", "web": "#c99a2e", "hole": "#6a4e22", "line": "#5a4518"},
}
IRON = {
    "rounded": {"metal": "#6d7480", "hub": "#596069", "hole": "#3a3f47", "line": "#1f2329"},
    "simple": {"metal": "#6d7480", "hub": "#8a919b", "hole": "#3a3f47", "line": "#33383f"},
    "professional": {"metal": "#737a84", "web": "#5f666f", "hole": "#40454c", "line": "#2e3238"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "8 chunky round-tipped teeth, a sunk face ring and a round hub", "simple": "8 straight-sided "
        "trapezoid teeth, a faceted ring and an octagon hub", "professional": "14 slim teeth, a recessed web with "
        "lightening holes and a raised hub with a keyed bore"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = {"body": (0, centre(style, P))}
    r = Rig("Gear", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.variant("colour", "brass", colours=BRASS[style])
    r.variant("colour", "iron", colours=IRON[style])
    r.data["description"] = (f"{style.capitalize()} steel gear (cogwheel) seen face-on, standing on a tooth: "
                             f"{LOOK[style]}; spins about its axle; colour variants brass and iron.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "gear"),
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
        sheet.save(os.path.join(a.out, f"gear-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
