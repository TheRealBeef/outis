#!/usr/bin/env python3
"""Office building in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, on y 0), the same in every style (one rigid piece: nothing moves);
- ``PROPS``: proportions per style (half width, height, floors, roof block);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the lights-on variant.

    python scripts/dev/assets/items/office_building.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/office_building.py --style simple --save

Styles differ by shape language: rounded = one soft toy hull, rounded window tiles in a grid, round-topped door, flat;
simple = crisp block with a stepped top, ribbon windows, one straight-chord shade across the lower right;
professional = slim real-ratio tower, glass curtain wall with floor bands and mullions, shaded return face, gloss
streak on the glass, entrance canopy.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="office_building", name="office building", emoji="1F3E2", group="travel_places",
            subgroup="place-building", tags=["office", "building", "tower", "work", "city", "business"],
            kind="place", template="object_rigid", size_cm={"h": 4000, "w": 2050, "d": 2050}, drawn="side",
            main="wall", tier=1, aliases=["office", "office block", "office tower"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"w": 56, "h": 168, "floors": 5, "top": (26, 24)},
    "simple": {"w": 52, "h": 164, "floors": 6, "top": (22, 22)},
    "professional": {"w": 46, "h": 186, "floors": 11, "top": (17, 12)},
}


def joints(P):
    return {"body": (0, 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def clip(poly, a, b, keep_left):
    """The part of poly on one side of the line a -> b (left = cross > 0): outis_anim.chord_split."""
    return chord_split(poly, a, b)[1 if keep_left else 0]


def big(poly, least=6.0):
    """A clipped piece wide and tall enough to survive the minimum feature size."""
    return len(poly) > 2 and min(max(p[k] for p in poly) - min(p[k] for p in poly) for k in (0, 1)) >= least


def draw_rounded(r, J, P):
    w, h, (tw, th) = P["w"], P["h"], P["top"]
    part(r, J, "body")
    r.rrect(-w, -h, w * 2, h, 18, "$wall")
    r.rrect(-tw, -h - th, tw * 2, th + 12, 10, "$wall")
    r.capsule([0, -h - th + 1], [0, -h - th - 12], 3.5, 3.5, "$roof")
    r.circle(0, -h - th - 14, 6, "$roof")
    cols, rows = (-31, 0, 31), P["floors"]
    gap = (h - 58) / rows
    for i in range(rows):
        y = -h + 16 + i * gap
        for x in cols:
            r.rrect(x - 11, y, 22, gap - 8, 6, "$window", stroke="none")
    r.path("M -15 0 L -15 -24 Q -15 -38 0 -38 Q 15 -38 15 -24 L 15 0 Z", "$door", stroke="none")
    r.rrect(-9, -30, 18, 10, 5, "$window", stroke="none")


def draw_simple(r, J, P):
    w, h, (tw, th) = P["w"], P["h"], P["top"]
    part(r, J, "body")
    body = rect(-w, -h + 2, w, 0)
    r.rrect(-w, -h + 2, w * 2, h - 2, 3, "$wall")
    r.rrect(-tw, -h - th - 6, tw * 2, th + 8, 2.5, "$wall")
    r.rrect(-w - 4, -h - 8, w * 2 + 8, 12, 1.6, "$roof")
    r.poly([(-4, -h - th - 6), (4, -h - th - 6), (3, -h - th - 24), (-3, -h - th - 24)], "$roof")
    a, b = (w, -h * 0.62), (-w * 0.25, 0)
    r.poly(clip(body, a, b, keep_left=False), "$wall.shade", stroke="none")
    rows = P["floors"]
    gap = (h - 54) / rows
    for i in range(rows):
        y0 = -h + 14 + i * gap
        win = rect(-w + 10, y0, w - 10, y0 + gap - 9)
        lit, dark = clip(win, a, b, True), clip(win, a, b, False)
        if not big(dark):  # a sliver of shade would drop under the minimum feature: the window stays lit
            lit, dark = win, []
        if big(lit):
            r.poly(lit, "$window", stroke="none")
        if dark:
            r.poly(dark, "$window.shade", stroke="none")
    r.poly([(-14, 0), (-14, -32), (14, -32), (14, 0)], "$door", stroke="none")
    r.poly([(-9, -26), (9, -26), (9, -18), (-9, -18)], "$window", stroke="none")


def draw_professional(r, J, P):
    w, h, (tw, th) = P["w"], P["h"], P["top"]
    face = w * 0.66
    part(r, J, "body")
    r.poly(rect(-w, -h + 2, face, 0), "$wall")
    r.rrect(-tw - 6, -h - th - 4, tw * 2, th + 6, 1.5, "$roof")
    r.rrect(-w - 2, -h - 5, w * 2 + 4, 7, 1.2, "$roof")
    r.poly(rect(face, -h + 2, w, 0), "$wall.shade", stroke="none")
    g0, g1 = -h + 10, -40
    r.poly(rect(-w + 6, g0, face - 6, g1), "$glass")
    rows = P["floors"]
    gap = (g1 - g0) / rows
    for i in range(1, rows):
        y = g0 + i * gap
        r.poly(rect(-w + 6, y - 1.8, face - 6, y + 1.8), "$wall", stroke="none")
    span = face - 6 - (-w + 6)
    for k in (1, 2, 3):
        x = -w + 6 + span * k / 4
        r.poly(rect(x - 1.6, g0, x + 1.6, g1), "$wall", stroke="none")
    for k in (0.3, 0.7):
        x = face + (w - face) * k
        r.poly(rect(x - 1.6, g0, x + 1.6, g1), "$glass.shade", stroke="none")
    r.poly([(-w + 9, g0 + 14), (-w + 17, g0 + 4), (-w + 21, g0 + 4), (-w + 9, g0 + 30)], "#ffffff",
           stroke="none")
    r.poly(rect(-w + 6, g1 + 12, face - 6, g1 + 16), "$roof")
    r.poly(rect(-16, g1 + 16, 10, 0), "$glass")
    r.poly(rect(-4.6, g1 + 17, -1.4, 0), "$door", stroke="none")


COLOURS = {
    "rounded": {"wall": "#3d8bff", "window": "#bfe3ff", "roof": "#b8c4d2", "door": "#4a4f5a", "line": "#143468"},
    "simple": {"wall": "#3d8bff", "window": "#bfe3ff", "roof": "#b8c4d2", "door": "#4a4f5a", "line": "#1f4f99"},
    "professional": {"wall": "#3a7cc4", "glass": "#a9cbe8", "roof": "#c4cad1", "door": "#2c4c7c",
                     "line": "#173250"},
}
LIGHTS = {
    "rounded": {"window": "#ffd23f"},
    "simple": {"window": "#ffd23f"},
    "professional": {"glass": "#e2b843"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft rounded toy tower with window tiles and a round-topped door",
        "simple": "a crisp block with a stepped top, ribbon windows and one straight shade cut",
        "professional": "a slim glass tower with floor bands, a shaded side face and an entrance canopy"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Office building", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} office building, front facade: {LOOK[style]}; "
                             "blue walls, light blue glass; variant lights on (warm windows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "office_building"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"office_building-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
