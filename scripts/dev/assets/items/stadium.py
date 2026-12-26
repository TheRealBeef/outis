#!/usr/bin/env python3
"""Stadium in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) + screen (the floodlight lamp faces: off = pale, on = warm), the same in
  every style; two glows (glow, glow_2) on the lamp heads in state on;
- ``PROPS``: proportions per style (bowl rim / base ellipses, mast x / top, lamp head);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states off / on (flicker wavers the glows).

    python scripts/dev/assets/items/stadium.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/stadium.py --style simple --save

The view: the long side seen a little from above (the bowl's rim, the far stands and the green pitch show, like the
emoji), floodlight masts rising behind the rim at both ends. Large scenery: no default motion but the lights.
Styles differ by shape language: rounded = one soft toy bowl hull, cream rim, round-topped gates, flat;
simple = faceted bowl (straight facets), straight-chord shade across the lower right, block gates;
professional = real-ratio bowl with a white roof ring, two seating tiers, a lined pitch, wall ribs, hard shade on
the right and a gloss streak on the wall.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, shade_split  # noqa: E402

META = dict(id="stadium", name="stadium", emoji="1F3DF FE0F", group="travel_places", subgroup="place-building",
            tags=["stadium", "arena", "sport", "sports ground", "match", "building", "floodlights"],
            kind="place", template="object_rigid", drawn="side", main="wall", tier=1,
            aliases=["arena", "sports ground", "football ground"])

SKELETON = {"body": (None, 0), "screen": ("body", 2)}

PROPS = {
    "rounded": {"A": 120, "T": -66, "B": 22, "a": 112, "b": 12, "M": 90, "L": -114, "hw": 17, "hh": 10},
    "simple": {"A": 120, "T": -64, "B": 20, "a": 114, "b": 10, "M": 92, "L": -114, "hw": 16, "hh": 9},
    "professional": {"A": 122, "T": -60, "B": 18, "a": 118, "b": 9, "M": 96, "L": -116, "hw": 15, "hh": 8},
}


def joints(P):
    return {"body": (0, 0), "screen": (0, P["L"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def arc(cx, cy, rx, ry, a0, a1, n):
    """Points on an ellipse from angle a0 to a1 (degrees; y down: 270 = top, 90 = bottom)."""
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def bowl(P, n_top=24, n_bot=16, inset=0.0):
    """The bowl outline: the rim's upper arc, the tapering sides, the base's lower arc (lowest point y 0)."""
    A, T, B, a, b = P["A"] - inset, P["T"], P["B"], P["a"] - inset, P["b"]
    return arc(0, T, A, B, 180, 360, n_top) + arc(0, -b, a, b, 0, 180, n_bot)


def band(P, y, h, half):
    """A wall stripe following the base curve: top edge at y, h tall, half width ``half``."""
    top = arc(0, y, half, P["b"] + 3, 0, 180, 16)
    return top + [(x, yy + h) for x, yy in reversed(top)]


def wall_x(P, y):
    """The wall's half width at height y (straight taper from rim to base)."""
    t = (y - P["T"]) / (-P["b"] - P["T"])
    return P["A"] + (P["a"] - P["A"]) * max(0.0, min(1.0, t))


def base_y(P, x):
    """The base's lowest y under x."""
    return -P["b"] + P["b"] * math.sqrt(max(0.0, 1 - (x / P["a"]) ** 2))


def draw_rounded(r, J, P):
    A, T, B, M, L, hw, hh = P["A"], P["T"], P["B"], P["M"], P["L"], P["hw"], P["hh"]
    part(r, J, "body")
    r.poly(even(bowl(P), 3), "$wall", smooth=True)
    for s in (-1, 1):
        r.capsule([s * M, T - 4], [s * M, L + hh], 5, 5, "$mast")
        r.rrect(s * M - hw, L - hh, hw * 2, hh * 2, 7, "$mast")
    r.ellipse(0, T, A - 10, B - 5, "$rim", stroke="none")
    r.ellipse(0, T + 1, A - 26, B - 10, "$wall.shade", stroke="none")
    r.ellipse(0, T + 2, 64, 6.5, "$pitch", stroke="none")
    r.rrect(-3, T - 3.5, 6, 11, 3, "$chalk", stroke="none")
    r.poly(band(P, -46, 9, A - 16), "$rim", stroke="none")
    for x in (-68, -34, 0, 34, 68):
        y = base_y(P, x) - 10
        r.path(f"M {x - 8} {y:.1f} L {x - 8} {y - 12:.1f} Q {x - 8} {y - 20:.1f} {x} {y - 20:.1f} "
               f"Q {x + 8} {y - 20:.1f} {x + 8} {y - 12:.1f} L {x + 8} {y:.1f} Z", "$gate", stroke="none")
    lamps(r, J, P, lambda x, y, w, h, c: r.rrect(x, y, w, h, 4, c, stroke="none"))


def draw_simple(r, J, P):
    A, T, B, M, L, hw, hh = P["A"], P["T"], P["B"], P["M"], P["L"], P["hw"], P["hh"]
    part(r, J, "body")
    hull = fillet(bowl(P, 6, 4), 3)
    r.poly(hull, "$wall")
    for s in (-1, 1):
        r.poly([(s * M - 5, T - 2), (s * M + 5, T - 2), (s * M + 3, L), (s * M - 3, L)], "$mast")
        r.rrect(s * M - hw, L - hh, hw * 2, hh * 2, 2, "$mast")
    a, b = (A * 0.2, 2), (A + 6, T + 6)
    lit, dark = shade_split(hull, a, b, least=6)
    if dark:
        r.poly(dark, "$wall.shade", stroke="none")
    r.poly(arc(0, T, A - 8, B - 4, 0, 360, 12)[:-1], "$rim", stroke="none")
    r.poly(arc(0, T + 1, A - 24, B - 9, 0, 360, 10)[:-1], "$wall.shade", stroke="none")
    r.poly(arc(0, T + 2, 62, 6, 0, 360, 8)[:-1], "$pitch", stroke="none")
    r.rect(-3, T - 3, 6, 10, "$chalk", stroke="none")
    stripe = band(P, -44, 8, A - 14)
    for k, pc in enumerate(shade_split(stripe, a, b, least=6)):
        if pc:
            r.poly(pc, "$rim" if k == 0 else "$rim.shade", stroke="none")
    for x in (-68, -34, 0, 34, 68):
        y = base_y(P, x) - 8
        r.rect(x - 8, y - 18, 16, 18, "$gate", r=2, stroke="none")
    lamps(r, J, P, lambda x, y, w, h, c: r.rect(x, y, w, h, c, r=1.5, stroke="none"))


def draw_professional(r, J, P):
    A, T, B, M, L, hw, hh = P["A"], P["T"], P["B"], P["M"], P["L"], P["hw"], P["hh"]
    part(r, J, "body")
    hull = bowl(P, 32, 20)
    r.poly(hull, "$wall")
    for s in (-1, 1):
        r.poly([(s * M - 3.5, T - 2), (s * M + 3.5, T - 2), (s * M + 2, L), (s * M - 2, L)], "$mast")
        r.rrect(s * M - hw, L - hh, hw * 2, hh * 2, 1.5, "$mast")
    for x in (-90, -54, -18, 18, 54, 90):
        y0, y1 = T + B * math.sqrt(max(0.0, 1 - (x / A) ** 2)) + 3, base_y(P, x) - 4
        r.rect(x - 1.5, y0, 3, y1 - y0, "$wall.shade", stroke="none")
    lit, dark = shade_split(hull, (A * 0.55, 2), (A * 0.72, T - B), least=4)
    if dark:
        r.poly(dark, "$wall.shade", stroke="none")
    r.ellipse(0, T, A - 3, B - 1, "$roof")
    r.ellipse(0, T + 1, A - 16, B - 6, "$seat")
    r.ellipse(0, T + 2, A - 34, B - 10, "$seat.shade", stroke="none")
    r.ellipse(0, T + 3, 66, 5.5, "$pitch")
    r.rect(-1.5, T - 2.4, 3, 10.8, "$chalk", stroke="none")
    for s in (-1, 1):
        r.rect(s * 52 - 1.5, T - 0.6, 3, 7.2, "$chalk", stroke="none")
    r.poly([(-A + 12, T + 20), (-A + 24, T + 15), (-A + 22, T + 36), (-A + 12, T + 42)], "#ffffff",
           stroke="none")
    for x in (-72, -36, 0, 36, 72):
        y = base_y(P, x) - 4
        r.rect(x - 6, y - 14, 12, 14, "$gate", r=1, stroke="none")
    lamps(r, J, P, lambda x, y, w, h, c: r.rect(x, y, w, h, c, r=1, stroke="none"))


def lamps(r, J, P, face):
    """The lamp faces (part screen): plain = off (pale), "on" = warm; both lamp heads in one part."""
    M, L, hw, hh = P["M"], P["L"], P["hw"], P["hh"]
    part(r, J, "screen")
    for name, col in ((None, "$lamp"), ("on", "$lamp_on")):
        if name:
            r.draw(name)
        for s in (-1, 1):
            face(s * M - hw + 4, L - hh + 3.5, hw * 2 - 8, hh * 2 - 7, col)
        if name:
            r.draw()


COLOURS = {
    "rounded": {"wall": "#e8443a", "rim": "#fff3dc", "pitch": "#5cc46a", "chalk": "#ffffff", "mast": "#b8c4d2",
                "lamp": "#fff3dc", "lamp_on": "#ffd23f", "gate": "#4a4f5a", "line": "#5a1410"},
    "simple": {"wall": "#e8443a", "rim": "#fff3dc", "pitch": "#5cc46a", "chalk": "#ffffff", "mast": "#b8c4d2",
               "lamp": "#fff3dc", "lamp_on": "#ffd23f", "gate": "#4a4f5a", "line": "#8c2a22"},
    "professional": {"wall": "#c94a3f", "roof": "#eceff2", "seat": "#c94a3f", "pitch": "#4e9a58",
                     "chalk": "#f8f8f8", "mast": "#c4cad1", "lamp": "#f8efdc", "lamp_on": "#e2b843",
                     "gate": "#5a5f68", "line": "#521e19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
GLOW_R = {"rounded": 1.35, "simple": 1.1, "professional": 0.9}
GLOW_RAYS = {"rounded": 8, "simple": 8, "professional": 12}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"h": 6000, "w": 12500, "d": 10000}
LOOK = {"rounded": "a soft red toy bowl with a cream rim, round-topped gates and round lamp heads",
        "simple": "a faceted red bowl with straight facets, one straight shade cut and block gates",
        "professional": "a red bowl with a white roof ring, two seating tiers, a lined pitch, wall ribs and "
                        "slim floodlight masts"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Stadium", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("off", {"screen": {"swap": "plain"}})
    r.state("on", {"screen": {"swap": "on"}})
    for pid, s in (("glow", -1), ("glow_2", 1)):
        r.glow((s * P["M"], P["L"]), P["hw"] * GLOW_R[style], GLOW[style], states=("on",), rays=GLOW_RAYS[style],
               parent="body", z=-5, pid=pid)
    r.data["description"] = (f"{style.capitalize()} stadium, long side seen a little from above: {LOOK[style]}; "
                             "green pitch inside the bowl; large scenery (backdrop or far-plane piece); states "
                             "off / on (floodlights lit and glowing).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "batch9", "stadium"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"stadium-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
