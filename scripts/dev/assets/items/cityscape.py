#!/usr/bin/env python3
"""cityscape (a city skyline) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the whole skyline, one rigid piece) + sky (drawing-less behind the towers; the
  setting sun in the time dusk variant) + glow (the spire's red aircraft beacon, shown in state lights);
- ``PROPS``: per style the towers (near row, far row), the spire and the street band;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states (off / lights) + variants (time dusk / night).

    python scripts/dev/assets/items/cityscape.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/cityscape.py --style simple --save

Large scenery: a skyline seen from afar, also a backdrop / far-plane piece (put it on a back layer). No default
motion; the natural state is the beacon (lights: blinks with flicker) and the time of day (variant).

Styles differ by shape language: rounded = chunky soft towers with pill window strips, a ball-topped antenna, flat
colours, the far row in the pale tone; simple = cut-card blocks with stepped tops and a pointed roof, floor ribbon
windows, one straight-chord shade on each tower; professional = slim real-ratio towers with shaded return faces,
glass curtain walls with floor bands, a gloss streak, a spire.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, shade_split  # noqa: E402

META = dict(id="cityscape", name="cityscape", emoji="1F3D9 FE0F", group="travel_places", subgroup="place-other",
            tags=["city", "skyline", "skyscrapers", "downtown", "buildings", "urban", "backdrop", "scenery"],
            kind="place", template="object_rigid", size_cm={"h": 18000, "w": 19500}, drawn="side", main="wall",
            tier=1, aliases=["city skyline", "skyline", "downtown", "cityscape at dusk"])

SKELETON = {"body": (None, 0), "sky": ("body", -10), "glow": ("body", 2)}

PROPS = {
    "rounded": {
        "far": [(-80, -48, -120), (20, 50, -146), (64, 92, -104)],
        "near": [(-98, -62, -82, "wall2"), (-68, -28, -134, "wall"), (-32, 10, -166, "wall2"),
                 (6, 38, -102, "wall"), (34, 70, -136, "wall2"), (66, 98, -70, "wall")],
        "spire": (-11, -166, -186), "street": 10, "sun": (-84, -98, 26)},
    "simple": {
        "far": [(-82, -50, -118), (16, 48, -146), (62, 90, -108)],
        "near": [(-96, -62, -86, "wall2"), (-66, -28, -132, "wall"), (-32, 8, -160, "wall2"),
                 (4, 36, -104, "wall"), (32, 68, -132, "wall2"), (64, 96, -72, "wall")],
        "spire": (-12, -160, -186), "street": 9, "sun": (-82, -100, 26)},
    "professional": {
        "far": [(-86, -60, -118), (-14, 8, -150), (34, 56, -156), (70, 90, -112)],
        "near": [(-98, -72, -78, "wall2"), (-76, -46, -128, "wall"), (-50, -18, -104, "wall2"),
                 (-22, 8, -170, "wall"), (4, 30, -96, "wall2"), (26, 52, -140, "wall"),
                 (48, 76, -88, "wall2"), (72, 98, -64, "wall")],
        "spire": (-7, -170, -192), "street": 7, "sun": (-86, -96, 24)},
}


def joints(P):
    sx, _, tip = P["spire"]
    cx, cy, _ = P["sun"]
    return {"body": (0, 0), "sky": (cx, cy), "glow": (sx, tip)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def draw_rounded(r, J, P):
    part(r, J, "body")
    st = P["street"]
    for x0, x1, top in P["far"]:
        r.rrect(x0, top, x1 - x0, -top - st + 4, 9, "$far")
    sx, base, tip = P["spire"]
    r.capsule([sx, base + 4], [sx, tip + 8], 3.5, 3.5, "$trim")
    r.circle(sx, tip + 6, 6.5, "$trim")
    for x0, x1, top, slot in P["near"]:
        r.rrect(x0, top, x1 - x0, -top, 10, f"${slot}")
    r.rrect(-102, -st, 204, st, 5, "$street")
    for x0, x1, top, slot in P["near"]:
        w = x1 - x0
        h = -top - st - 22
        if h < 18:
            continue
        sw = max(7.0, w * 0.22)
        for cx in (x0 + w * 0.3, x0 + w * 0.7):
            r.rrect(cx - sw / 2, top + 12, sw, h, sw / 2, "$window", stroke="none")


def draw_simple(r, J, P):
    part(r, J, "body")
    st = P["street"]
    for i, (x0, x1, top) in enumerate(P["far"]):
        if i == 1:
            r.poly([(x0, 0), (x0, top + 12), ((x0 + x1) / 2, top - 8), (x1, top + 12), (x1, 0)], "$far")
        else:
            r.rect(x0, top, x1 - x0, -top, "$far", r=2)
    sx, base, tip = P["spire"]
    r.poly([(sx - 4, base + 2), (sx + 4, base + 2), (sx + 1.5, tip), (sx - 1.5, tip)], "$trim")
    for x0, x1, top, slot in P["near"]:
        w = x1 - x0
        body = rect(x0, top, x1, 0)
        if -top > 120:
            r.rect(x0 + w * 0.2, top - 10, w * 0.6, 14, f"${slot}", r=1.5)
        r.rect(x0, top, w, -top, f"${slot}", r=2.5)
        lit, dark = shade_split(body, (x1, top * 0.5), (x0 + w * 0.45, 0), least=6)
        if dark:
            r.poly(dark, f"${slot}.shade", stroke="none")
        rows = max(2, int((-top - st - 16) // 26))
        for k in range(rows):
            y0 = top + 12 + k * 26
            band = rect(x0 + 6, y0, x1 - 6, y0 + 12)
            blit, bdark = shade_split(band, (x1, top * 0.5), (x0 + w * 0.45, 0), least=5)
            if blit:
                r.poly(blit, "$window", stroke="none")
            if bdark:
                r.poly(bdark, "$window.shade", stroke="none")
    r.rect(-100, -st, 200, st, "$street", r=1.5)


def draw_professional(r, J, P):
    part(r, J, "body")
    st = P["street"]
    for x0, x1, top in P["far"]:
        r.poly(rect(x0, top, x1, 0), "$far")
        r.poly(rect(x1 - (x1 - x0) * 0.3, top, x1, -st), "$far.shade", stroke="none")
    sx, base, tip = P["spire"]
    r.poly([(sx - 3, base + 1), (sx + 3, base + 1), (sx + 0.8, tip), (sx - 0.8, tip)], "$trim")
    for i, (x0, x1, top, slot) in enumerate(P["near"]):
        w = x1 - x0
        face = x1 - w * 0.26
        r.poly(rect(x0, top, x1, 0), f"${slot}")
        r.poly(rect(face, top, x1, -st), f"${slot}.shade", stroke="none")
        g0, g1 = top + 6, -st - 8
        if g1 - g0 > 16:
            r.poly(rect(x0 + 4, g0, face - 3, g1), "$window")
            span = g1 - g0
            n = max(2, int(span // 24))
            for k in range(1, n):
                y = g0 + span * k / n
                r.poly(rect(x0 + 4, y - 1.4, face - 3, y + 1.4), f"${slot}", stroke="none")
        if i == 3:
            r.poly(rect(x0 + 2, top - 6, x1 - 2, top + 1), "$trim")
            r.poly([(x0 + 6, g0 + 18), (x0 + 11, g0 + 6), (x0 + 14, g0 + 6), (x0 + 7, g0 + 36)], "#ffffff",
                   stroke="none")
    r.poly(rect(-100, -st, 100, 0), "$street")


SUN = {"rounded": "circle", "simple": "facets", "professional": "circle"}


def draw_sky(r, J, P, style):
    """The sky part: empty at rest; the dusk drawing = a setting sun behind the towers."""
    part(r, J, "sky")
    cx, cy, rad = P["sun"]
    r.draw("dusk")
    if style == "simple":
        import math
        r.poly([(round(cx + rad * math.cos(math.pi * k / 6), 2), round(cy + rad * math.sin(math.pi * k / 6), 2))
                for k in range(12)], "$sun")
    else:
        r.circle(cx, cy, rad, "$sun")
    r.draw()


COLOURS = {
    "rounded": {"wall": "#3d8bff", "wall2": "#9aa3ad", "far": "#8fc2ff", "window": "#dff1ff", "trim": "#b8c4d2",
                "street": "#5d636e", "sun": "#ff7a2e", "line": "#143468"},
    "simple": {"wall": "#3d8bff", "wall2": "#9aa3ad", "far": "#8fc2ff", "window": "#dff1ff", "trim": "#b8c4d2",
               "street": "#5d636e", "sun": "#ff9a2e", "line": "#1f4f99"},
    "professional": {"wall": "#3a7cc4", "wall2": "#9b9ea3", "far": "#a9c6e6", "window": "#cfe3f5",
                     "trim": "#c4cad1", "street": "#5d636e", "sun": "#d9843a", "line": "#173250"},
}
TIMES = {
    "dusk": {
        "rounded": {"wall": "#7a5cff", "wall2": "#9b6bff", "far": "#ff9fb8", "window": "#ffd23f", "line": "#271a5c"},
        "simple": {"wall": "#7a5cff", "wall2": "#9b6bff", "far": "#ff9fb8", "window": "#ffd23f", "line": "#3d2c8a"},
        "professional": {"wall": "#6a58b8", "wall2": "#7b5ea8", "far": "#d9a0b8", "window": "#e2b843",
                         "line": "#2a2350"},
    },
    "night": {
        "rounded": {"wall": "#3a4fa8", "wall2": "#4a5260", "far": "#5d6fb8", "window": "#ffd23f", "line": "#141c48"},
        "simple": {"wall": "#3a4fa8", "wall2": "#4a5260", "far": "#5d6fb8", "window": "#ffd23f", "line": "#232f6e"},
        "professional": {"wall": "#2c4c7c", "wall2": "#565c66", "far": "#4f6690", "window": "#e2b843",
                         "line": "#14243c"},
    },
}
BEACON = {"rounded": "#ff5a4a", "simple": "#ff5a4a", "professional": "#e05a4a"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky soft towers with pill window strips and a ball-topped antenna",
        "simple": "cut-card blocks with stepped tops, floor ribbon windows and one straight shade cut each",
        "professional": "slim towers with shaded side faces, glass curtain walls with floor bands and a spire"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Cityscape", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    draw_sky(r, J, P, style)
    r.view("side", {})
    r.state("off", {})
    sx, _, tip = P["spire"]
    r.glow((sx, tip), 6.5, BEACON[style], states=("lights",), rays=0, parent="body", z=2)
    r.variant("time", "dusk", colours=TIMES["dusk"][style], swaps={"sky": "dusk"})
    r.variant("time", "night", colours=TIMES["night"][style])
    r.data["description"] = (
        f"{style.capitalize()} cityscape, a city skyline seen from afar: {LOOK[style]}; blue and grey towers, a "
        "paler back row, pale blue glass. Large scenery (real size, about 180 m tall): stands on the ground line, "
        "or serves as a backdrop / far-plane piece on a back layer. No default motion; state lights = the spire's "
        "red aircraft beacon (blinks with flicker), off = dark. Variant time: dusk (violet towers, lit windows, an "
        "orange sun setting behind; the 'cityscape at dusk' emoji) / night (deep blue towers, lit windows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "cityscape"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"cityscape-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
