#!/usr/bin/env python3
""""tennis" (a tennis ball) in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root = the felt ball, pivot at its centre: spin rolls it in place), shade (steady: the shade
  and gloss stay lower right / top left while the ball turns), seam (the two white seam curves, turning with the
  ball) and grip (drawing-less, the ball's centre: the spot that sits in a person's hand), the same in every style;
- ``PROPS``: per style the ball radius and seam width;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + how it is held.

    python scripts/dev/assets/items/tennis.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/tennis.py --style simple --save

Drawn side (a ball looks the same from every side): an optic yellow-green felt ball with the two white seam curves
bowing towards each other, its lowest point on y 0. Rounded = a chunky toy ball, wide soft seams, a soft shade
crescent on the lower right; simple = a 14-facet ball, seams as straight-segment bands, a straight-chord shade on
the lower right; professional = a real ball, slim smooth seams, a hard shade crescent and a white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the ball centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, crescent, shade_split, split_pieces, thick  # noqa: E402

META = dict(id="tennis", name="tennis", emoji="1F3BE", group="activities", subgroup="sport",
            tags=["tennis", "tennis ball", "ball", "sport", "game", "holdable"],
            kind="object", template="object_rigid", drawn="side", main="felt", tier=1,
            aliases=["tennis ball", "ball"])
REAL_CM = 6.7

SKELETON = {"body": (None, 0, "body"), "shade": ("body", 1, None), "seam": ("body", 2, None),
            "gloss": ("body", 3, None), "grip": ("body", 4, None)}

PROPS = {
    "rounded": {"R": 70, "sw": 8.5, "off": 1.55, "rho": 1.17},
    "simple": {"R": 70, "sw": 7.0, "off": 1.58, "rho": 1.2},
    "professional": {"R": 70, "sw": 4.5, "off": 1.6, "rho": 1.22},
}

COLOURS = {
    "rounded": {"felt": "#d4ec2c", "seam": "#fffbea", "line": "#3c4508"},
    "simple": {"felt": "#cfe63a", "seam": "#fffbea", "line": "#68761a"},
    "professional": {"felt": "#c9d64e", "seam": "#f8f6e8", "line": "#50571c", "gloss": "#ffffff"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}

def joints(P):
    R = P["R"]
    return {pid: (0.0, -R) for pid in SKELETON}


def part(r, J, pid, steady=None):
    parent, z, std = SKELETON[pid]
    return r.part(pid, [round(J[pid][0], 2), round(J[pid][1], 2)], parent=parent, std=std, z=z, steady=steady)


def circle(cx, cy, rad, n=48, rot=0.0):
    return [(round(cx + rad * math.cos(math.radians(rot + 360.0 * i / n)), 2),
             round(cy + rad * math.sin(math.radians(rot + 360.0 * i / n)), 2)) for i in range(n)]


def seam_arc(P, side, n=24, span=62.0):
    """Centre line of one seam: an arc of a circle centred outside the ball (side -1 = left, bowing right)."""
    R = P["R"]
    cx, cy, rho = side * P["off"] * R, -R, P["rho"] * R
    base = 0.0 if side < 0 else 180.0
    return [(round(cx + rho * math.cos(math.radians(base + a)), 2), round(cy + rho * math.sin(math.radians(base + a)),
                                                                          2))
            for a in [-span + 2 * span * i / n for i in range(n + 1)]]


def seam_band(P, side, inset, n=24, join="round"):
    """One seam band (thick arc) kept inside the ball (window = the ball inset by ``inset``)."""
    R = P["R"]
    band = thick(seam_arc(P, side, n), P["sw"], join=join, cap="butt")
    return [pc for pc in split_pieces(clip(band, circle(0, -R, R - inset, 64))) if len(pc) >= 3]


def draw_rounded(r, J, P):
    R = P["R"]
    part(r, J, "body")
    r.ellipse(0, -R, R, R, "$felt")
    part(r, J, "shade", steady=True)
    r.poly(crescent(0, -R, R - 4, R - 4, -25, 125, 15), "$felt.shade", smooth=True, stroke="none")
    part(r, J, "seam")
    for side in (-1, 1):
        for pc in seam_band(P, side, 3.0):
            r.poly(pc, "$seam", stroke="none")


def draw_simple(r, J, P):
    R = P["R"]
    part(r, J, "body")
    r.poly(circle(0, -R, R, 14, -90.0), "$felt")
    part(r, J, "shade", steady=True)
    inner = circle(0, -R, R * math.cos(math.pi / 14) - 2.5, 14, -90.0)
    _, dark = shade_split(inner, (R * 0.98, -R * 1.62), (-R * 0.62, -R * 0.02), least=6)
    if dark:
        r.poly(dark, "$felt.shade", stroke="none")
    part(r, J, "seam")
    for side in (-1, 1):
        for pc in seam_band(P, side, 3.0, n=5, join="mitre"):
            r.poly(pc, "$seam", stroke="none")


def draw_professional(r, J, P):
    R = P["R"]
    part(r, J, "body")
    r.ellipse(0, -R, R, R, "$felt")
    part(r, J, "shade", steady=True)
    r.poly(crescent(0, -R, R - 1.5, R - 1.5, -20, 120, 12), "$felt.shade", stroke="none")
    part(r, J, "seam")
    for side in (-1, 1):
        for pc in seam_band(P, side, 1.5, n=32):
            r.poly(pc, "$seam", stroke="none")
    part(r, J, "gloss", steady=True)  # above the seams, so a seam turning past never cuts the streak
    r.ellipse(-R * 0.13, -R * 1.68, 4.5, 12, "$gloss", rotate=58, stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky toy ball with wide soft seams and a soft shade crescent",
        "simple": "a 14-facet cut-card ball with straight-segment seams and a straight-chord shade",
        "professional": "a real-ratio ball with slim seams, a hard shade crescent and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Tennis", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    if not any(p["id"] == "gloss" for p in r.data["parts"]):
        part(r, J, "gloss", steady=True)
    r.ground()
    r.asset(style=style, size_cm={"h": REAL_CM, "w": REAL_CM}, **META)
    r.view("side", {})
    r.wear("hand_r", "centre", fit="held", spot=(0.0, -P["R"]))
    r.data["description"] = (
        f"{style.capitalize()} tennis ball, optic yellow-green felt with two white seam curves, resting on the "
        f"ground line: {LOOK[style]}. Spin (default) rolls it in place (the shade and gloss stay put); float bobs "
        "it. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "tennis"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"tennis-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
