#!/usr/bin/env python3
""""telescope" (a refractor on a tripod) in every style (rounded, simple, professional) from one shared
structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the tripod's two near legs, spreader and mount head) + leg_far (the far leg,
  behind, shade tone) + tube (std prop: the optical tube, pivot on the mount; sway tilts it, states aim it) +
  finder (the small finder scope on top) + eyepiece (focuser + eyepiece at the back end), the same in every style;
- ``PROPS``: proportions per style (mount height, leg spread / width, tube radius / length, dew shield, tilt);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded soft toy hulls and pill legs, simple
  straight-sided blocks with a chord shade, professional real-ratio contours with an underside shade + gloss);
- ``build(style)``: skeleton + drawing + metadata + the side view + states (plain, low, high: the tube aimed).

    python scripts/dev/assets/items/telescope.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/telescope.py --style simple --save

Drawn side: the tube points up and right (objective / dew shield up-right, eyepiece low at the back). Rig coords:
y down, ground at y 0, x 0 under the mount; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, ellipse_points, fillet, shade_split, soft  # noqa: E402

META = dict(id="telescope", name="telescope", emoji="1F52D", group="objects", subgroup="science",
            tags=["telescope", "astronomy", "stargazing", "observatory", "refractor", "science", "space", "tripod"],
            kind="object", template="object_rigid", drawn="side", main="tube", tier=1,
            aliases=["spyglass", "refractor", "stargazing telescope"])
PX_PER_CM = 1.15

SKELETON = {"body": (None, 0, "body"), "leg_far": ("body", -2, None), "tube": ("body", 2, "prop"),
            "finder": ("tube", 3, None), "eyepiece": ("tube", 1, None)}

PROPS = {
    "rounded": {"my": -84, "fx": 50, "fw": 6, "lw0": 13, "lw1": 13, "sy": -34, "h": 16, "xb": -58, "xf": 76,
                "sl": 34, "sx": 4, "tilt": -28, "head": (17, 13)},
    "simple": {"my": -88, "fx": 52, "fw": 6, "lw0": 11, "lw1": 8, "sy": -34, "h": 14, "xb": -64, "xf": 82,
               "sl": 32, "sx": 3, "tilt": -28, "head": (15, 11)},
    "professional": {"my": -96, "fx": 54, "fw": 8, "lw0": 7, "lw1": 5, "sy": -36, "h": 10.5, "xb": -74,
                     "xf": 92, "sl": 30, "sx": 2.5, "tilt": -28, "head": (11, 8)},
}


def joints(P):
    my, h, tilt = P["my"], P["h"], P["tilt"]
    eb = rot_pt((P["xb"] + 4, -h - 2), tilt, (0, my))
    fb = rot_pt((-20, -2 * h - 6), tilt, (0, my))
    return {"body": (0.0, my / 2), "leg_far": (0.0, my + 6), "tube": (0.0, float(my)),
            "finder": fb, "eyepiece": eb}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, [round(J[pid][0], 2), round(J[pid][1], 2)], parent=parent, std=std, z=z)


def rot_pt(p, deg, c):
    a = math.radians(deg)
    return [round(c[0] + p[0] * math.cos(a) - p[1] * math.sin(a), 2),
            round(c[1] + p[0] * math.sin(a) + p[1] * math.cos(a), 2)]


def tube_frame(P):
    """Tube-local points (x along the axis, y down, the axis h above the pivot) -> rig px at the rest tilt."""
    return lambda pts: [rot_pt(p, P["tilt"], (0, P["my"])) for p in pts]


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def leg(top, foot, w0, w1):
    """A tapered leg quad from top (centre) to foot (centre)."""
    dx, dy = foot[0] - top[0], foot[1] - top[1]
    n = math.hypot(dx, dy)
    nx, ny = -dy / n, dx / n
    return [[top[0] + nx * w0 / 2, top[1] + ny * w0 / 2], [foot[0] + nx * w1 / 2, foot[1] + ny * w1 / 2],
            [foot[0] - nx * w1 / 2, foot[1] - ny * w1 / 2], [top[0] - nx * w0 / 2, top[1] - ny * w0 / 2]]


def tube_parts(P):
    """Tube-local outlines: main tube, dew shield, glass sliver (centre line at y = -h - 2)."""
    h, xb, xf, sl, sx = P["h"], P["xb"], P["xf"], P["sl"], P["sx"]
    cy = -h - 2
    main = box(xb, cy - h, xf - sl + 4, cy + h)
    shield = box(xf - sl, cy - h - sx, xf, cy + h + sx)
    return cy, main, shield


def draw_rounded(r, J, P):
    my, fx, lw = P["my"], P["fx"], P["lw0"]
    T = tube_frame(P)
    part(r, J, "body")
    top = (0, my + 8)
    r.capsule([top[0] - 4, top[1]], [-fx, -lw / 2 - 2], lw / 2, fill="$legs")
    r.capsule([top[0] + 4, top[1]], [fx, -lw / 2 - 2], lw / 2, fill="$legs")
    for sx in (-fx, fx):
        r.ellipse(sx + (6 if sx > 0 else -6), -6, 11, 6.5, "$dark")
    hw, hh = P["head"]
    r.poly(soft(box(-hw, my - 2, hw, my + 2 * hh), 10, 24), "$dark", smooth=True)
    part(r, J, "leg_far")
    r.capsule([0, my + 8], [P["fw"], -lw / 2 - 2], lw / 2, fill="$legs.shade")
    r.ellipse(P["fw"] + 2, -6, 10, 6, "$dark")
    part(r, J, "eyepiece")
    cy = -P["h"] - 2
    xb = P["xb"]
    r.poly(T(soft(box(xb - 14, cy - 8, xb + 6, cy + 8), 6, 20)), "$dark", smooth=True)
    r.poly(T(soft(box(xb - 26, cy - 10, xb - 11, cy + 10), 6, 20)), "$dark", smooth=True)
    part(r, J, "tube")
    cy, main, shield = tube_parts(P)
    r.poly(T(soft(main, 13, 32)), "$tube", smooth=True)
    r.poly(T(soft([[xb + 6, cy + 7], [P["xf"] - P["sl"], cy + 7], [P["xf"] - P["sl"], cy + P["h"] - 4],
                   [xb + 6, cy + P["h"] - 4]], 4, 16)), "$tube.shade", smooth=True, stroke="none")
    r.poly(T(soft(shield, 9, 28)), "$dark", smooth=True)
    r.poly(T(soft(box(P["xf"] - 9, cy - P["h"] - P["sx"] + 5, P["xf"] - 3, cy + P["h"] + P["sx"] - 5), 3, 14)),
           "$glass", smooth=True, stroke="none")
    r.poly(T(soft(box(-12, cy - P["h"] + 2, 6, cy + P["h"] - 2), 4, 18)), "$ring", smooth=True,
           stroke="none")
    part(r, J, "finder")
    fy = -2 * P["h"] - 12
    r.poly(T(soft(box(-36, fy - 6, -4, fy + 6), 6, 20)), "$dark", smooth=True)


def draw_simple(r, J, P):
    my, fx = P["my"], P["fx"]
    T = tube_frame(P)
    part(r, J, "body")
    top = (0, my + 8)
    for sx in (-1, 1):
        r.poly(leg((top[0] + 4 * sx, top[1]), (fx * sx, -4), P["lw0"], P["lw1"]), "$legs")
        r.poly(fillet(box(fx * sx - 9, -8, fx * sx + 9, 0), 2, 2), "$dark")
    r.poly(fillet(box(-fx * 0.62, P["sy"] - 3, fx * 0.62, P["sy"] + 3), 1.5, 2), "$legs")
    hw, hh = P["head"]
    r.poly(fillet(box(-hw, my - 2, hw, my + 2 * hh), 3, 2), "$dark")
    part(r, J, "leg_far")
    r.poly(leg((0, my + 8), (P["fw"], -4), P["lw0"], P["lw1"]), "$legs.shade")
    r.poly(fillet(box(P["fw"] - 8, -8, P["fw"] + 8, 0), 2, 2), "$dark")
    part(r, J, "eyepiece")
    cy, xb = -P["h"] - 2, P["xb"]
    r.poly(T(fillet(box(xb - 14, cy - 7, xb + 6, cy + 7), 2, 2)), "$dark")
    r.poly(T(fillet(box(xb - 25, cy - 9, xb - 12, cy + 9), 2.5, 2)), "$dark")
    part(r, J, "tube")
    cy, main, shield = tube_parts(P)
    hull = T(fillet(main, 3, 2))
    r.poly(hull, "$tube")
    _, dark = shade_split(hull, T([[xb, cy + 4]])[0], T([[P["xf"], cy + 2]])[0], least=5)
    if dark:
        r.poly(dark, "$tube.shade", stroke="none")
    sh = T(fillet(shield, 2.5, 2))
    r.poly(sh, "$dark")
    _, dark = shade_split(sh, T([[P["xf"] - P["sl"], cy + 6]])[0], T([[P["xf"], cy + 4]])[0], least=4)
    if dark:
        r.poly(dark, "$dark.shade", stroke="none")
    r.poly(T(box(P["xf"] - 8, cy - P["h"] - P["sx"] + 4, P["xf"] - 3, cy + P["h"] + P["sx"] - 4)), "$glass",
           stroke="none")
    r.poly(T(box(-11, cy - P["h"] + 2, 5, cy + P["h"] - 2)), "$ring", stroke="none")
    part(r, J, "finder")
    fy = -2 * P["h"] - 11
    r.poly(T(fillet(box(-38, fy - 5, -4, fy + 5), 2, 2)), "$dark")


def draw_professional(r, J, P):
    my, fx = P["my"], P["fx"]
    T = tube_frame(P)
    part(r, J, "body")
    top = (0, my + 8)
    for sx in (-1, 1):
        r.poly(fillet(leg((top[0] + 3 * sx, top[1]), (fx * sx, -3), P["lw0"], P["lw1"]), 1.5, 2), "$legs")
        r.poly(fillet(box(fx * sx - 5, -5, fx * sx + 5, 0), 1.5, 2), "$dark")
    r.poly(fillet(box(-fx * 0.62, P["sy"] - 2, fx * 0.62, P["sy"] + 2), 1, 2), "$legs")
    hw, hh = P["head"]
    r.poly(fillet(box(-hw, my - 2, hw, my + 2 * hh), 2, 2), "$dark")
    r.poly(box(-hw + 1, my + 2 * hh - 4, hw - 1, my + 2 * hh - 0.6), "$dark.shade", stroke="none")
    part(r, J, "leg_far")
    r.poly(fillet(leg((0, my + 8), (P["fw"], -3), P["lw0"], P["lw1"]), 1.5, 2), "$legs.shade")
    r.poly(fillet(box(P["fw"] - 4.5, -5, P["fw"] + 4.5, 0), 1.5, 2), "$dark")
    part(r, J, "eyepiece")
    cy, xb = -P["h"] - 2, P["xb"]
    r.poly(T(fillet(box(xb - 14, cy - 5.5, xb + 6, cy + 5.5), 1.5, 2)), "$dark")
    r.poly(T(fillet(box(xb - 26, cy - 7, xb - 13, cy + 7), 2, 2)), "$dark")
    r.poly(T(box(xb - 25, cy - 6, xb - 14, cy - 3.5)), "$dark.light", stroke="none")
    part(r, J, "tube")
    cy, main, shield = tube_parts(P)
    h = P["h"]
    r.poly(T(fillet(main, 2, 2)), "$tube")
    r.poly(T(box(xb + 1, cy + h * 0.35, P["xf"] - P["sl"], cy + h - 0.8)), "$tube.shade", stroke="none")
    r.poly(T(fillet(box(xb + 8, cy - h + 2.2, P["xf"] - P["sl"] - 8, cy - h + 5), 1.2, 2)), "$tube.light",
           stroke="none")
    r.poly(T(fillet(shield, 2, 2)), "$dark")
    r.poly(T(box(P["xf"] - P["sl"] + 1, cy + h * 0.4, P["xf"] - 1, cy + h + P["sx"] - 0.8)), "$dark.shade",
           stroke="none")
    r.poly(T(fillet(box(P["xf"] - P["sl"] + 5, cy - h - P["sx"] + 1.8, P["xf"] - 6, cy - h - P["sx"] + 4), 1, 2)),
           "$dark.light", stroke="none")
    r.poly(T(box(P["xf"] - 5, cy - h - P["sx"] + 2.5, P["xf"] - 1.5, cy + h + P["sx"] - 2.5)), "$glass")
    r.poly(T(box(-10, cy - h - 1.5, -2, cy + h + 1.5)), "$ring")
    r.poly(T(box(16, cy - h - 1.5, 24, cy + h + 1.5)), "$ring")
    part(r, J, "finder")
    fy = -2 * h - 9
    r.poly(T(fillet(box(-40, fy - 4, -6, fy + 4), 1.5, 2)), "$dark")
    r.poly(T(box(-34, fy + 3, -30, -2 * h - 2)), "$dark")
    r.poly(T(box(-18, fy + 3, -14, -2 * h - 2)), "$dark")


COLOURS = {
    "rounded": {"tube": "#3d8bff", "dark": "#5d636e", "legs": "#b8c4d2", "glass": "#bfe3ff", "ring": "#b8c4d2",
                "line": "#143468"},
    "simple": {"tube": "#3d8bff", "dark": "#5d636e", "legs": "#b8c4d2", "glass": "#bfe3ff", "ring": "#b8c4d2",
               "line": "#1f4f9e"},
    "professional": {"tube": "#3a7cc4", "dark": "#555a63", "legs": "#c4cad1", "glass": "#a9cfee",
                     "ring": "#c4cad1", "line": "#183454"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky toy telescope of soft pills on thick legs",
        "simple": "crisp cut-card blocks with a chord shade",
        "professional": "clean clipart at a real refractor's slim ratio with an underside shade and gloss"}
AIM = {"low": 16, "high": -20}


def build(style: str) -> Rig:
    """One style of the telescope: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Telescope", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, _ = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": round(-y0 / PX_PER_CM), "w": round((x1 - x0) / PX_PER_CM)}, **META)
    r.view("side", {})
    r.state("plain", {"tube": {"rotate": 0}})
    for name, deg in AIM.items():
        r.state(name, {"tube": {"rotate": deg}})
    r.data["description"] = (f"{style.capitalize()} blue refractor telescope on a silver tripod, side view, the tube "
                             "aimed up and right (dark dew shield and pale glass at the front, eyepiece low at the "
                             "back, a small finder scope on top); the tube is the prop part pivoting on the mount: "
                             "sway tilts it, states plain / low / high aim it; "
                             f"{LOOK[style]}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "telescope"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"telescope-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
