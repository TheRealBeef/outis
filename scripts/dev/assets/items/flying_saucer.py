#!/usr/bin/env python3
"""Flying saucer in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root at the hull's middle: hull, rim band) + dome (glass, behind the hull's top) + lamps (the
  row on the rim band: plain / lit) + glow ... glow_4 (one halo per lamp, flashed in turn by the beacon clip) +
  emitter (ring under the hull) + legs (landing legs) + beam (light cone under the emitter) + seat (drawing-less spot
  in the dome: attach a pilot), the same in every style;
- ``PROPS``: proportions per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states (flying, lights, beam, landed) + colour variants.

    python scripts/dev/assets/items/flying_saucer.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/flying_saucer.py --style simple --save

The hull's lowest point rests on y 0; landed lifts it by the legs' length (feet on y 0). Legs and beam grow out from behind the hull (scale_y about a joint inside it). A saucer is round: one side view serves all round.
Rig coords: y down, x 0 under the middle; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]
sys.path.append(HERE)  # last: calendar.py here must not hide the standard library's

from outis_anim import (Rig, bounds, clip, ellipse_points, even, fillet, in_px, ribbon,  # noqa: E402
                        shade_split, split_pieces, spline)

META = dict(id="flying_saucer", name="flying saucer", emoji="1F6F8", group="travel_places", subgroup="transport-air",
            tags=["flying saucer", "ufo", "spaceship", "alien", "space", "airborne", "flying", "beacon"],
            kind="vehicle", template="object_rigid", drawn="side", main="hull", tier=2,
            aliases=["UFO", "alien spaceship", "alien ship", "spacecraft"])
H_CM = 400

SKELETON = {"body": (None, 0, "body"), "dome": ("body", -1, None), "lamps": ("body", 2, None),
            "emitter": ("body", -2, None), "legs": ("body", -3, None), "beam": ("body", -4, None),
            "seat": ("body", 3, None)}

# cy = the rim's height; w = half width; up / low = hull above / below the rim; band = rim band's half height;
# dome = (half width, height, y of its foot); lamp = radius; lx = lamp centres; em = (half width, y top, y bottom);
# leg = (x at the hull, x at the foot, thickness, foot half width); beam = (half width at the foot, length)
PROPS = {
    "rounded": {"cy": -62, "w": 112, "up": 30, "low": 30, "band": 10, "dome": (46, 58, -80), "lamp": 7.5,
                "lx": (-72, -25, 25, 72), "em": (34, -40, -24), "leg": (46, 66, 6, 12), "beam": (84, 150)},
    "simple": {"cy": -58, "w": 116, "up": 26, "low": 28, "band": 8, "dome": (42, 46, -78), "lamp": 6.5,
               "lx": (-72, -24, 24, 72), "em": (34, -36, -22), "leg": (48, 70, 5, 11), "beam": (80, 150)},
    "professional": {"cy": -50, "w": 113, "up": 24, "low": 22, "band": 5, "dome": (40, 38, -71), "lamp": 4.6,
                     "lx": (-77, -28, 28, 77), "em": (28, -31, -21), "leg": (46, 68, 2.6, 8), "beam": (76, 150)},
}


def joints(P):
    cy, (dw, dh, dy) = P["cy"], P["dome"]
    return {"body": (0, cy), "dome": (0, dy), "lamps": (0, cy), "emitter": (0, P["em"][1]), "legs": (0, cy),
            "beam": (0, cy), "seat": (0, dy + 2)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def lamps(r, J, P, shape):
    """The lamp row, dark-ish at rest and bright in "lit"; ``shape(x, fill)`` draws one."""
    part(r, J, "lamps")
    for x in P["lx"]:
        shape(x, "$lamp")
    r.draw("lit")
    for x in P["lx"]:
        shape(x, "$lamp_lit")
    r.draw()


def beam(r, J, P):
    """The light cone: a soft outer and a brighter inner one, from inside the hull down past y 0."""
    part(r, J, "beam")
    r.draw("on")
    w0, y0 = P["em"][0], P["cy"]
    w1, length = P["beam"]
    for k, a in ((1.0, 0.34), (0.6, 0.4)):
        r.poly([(-w0 * k * 0.8, y0), (w0 * k * 0.8, y0), (w1 * k, y0 + length), (-w1 * k, y0 + length)], "$beam",
               stroke="none", opacity=a)
    r.draw()


def moon(cx, cy, rx, ry, a0, a1, depth, n=36):
    """A smooth shade moon on an ellipse's rim from angle a0 to a1 (degrees, y down), deepest in the middle."""
    ang = [math.radians(a0 + (a1 - a0) * i / n) for i in range(n + 1)]
    rim = [(cx + rx * math.cos(a), cy + ry * math.sin(a)) for a in ang]
    inner = [(cx + (rx - depth * math.sin(math.pi * i / n)) * math.cos(a),
              cy + (ry - depth * math.sin(math.pi * i / n)) * math.sin(a)) for i, a in enumerate(ang)]
    return rim + inner[-2:0:-1]


def draw_rounded(r, J, P):
    cy, w, b = P["cy"], P["w"], P["band"]
    dw, dh, dy = P["dome"]
    part(r, J, "dome")
    r.poly(even(clip(ellipse_points(0, dy, dw, dh, 60), [(-99, dy - 99), (99, dy - 99), (99, dy + 12),
                                                         (-99, dy + 12)]), 3), "$glass", smooth=True)
    r.poly(moon(0, dy, dw - 1, dh - 1, -72, 40, 13), "$glass.shade", stroke="none")
    part(r, J, "body")
    hull = ellipse_points(0, cy, w, P["up"], 72)
    r.poly(even(hull, 3), "$hull", smooth=True)
    band = clip(ellipse_points(0, cy, w - 7, P["up"] - 5, 72), [(-w, cy - b), (w, cy - b), (w, cy + b + 2),
                                                               (-w, cy + b + 2)])
    r.poly(even(band, 3), "$band", smooth=True, stroke="none")
    r.poly(moon(0, cy, w - 1, P["low"] - 1, 8, 118, 9), "$hull.shade", stroke="none")
    lamps(r, J, P, lambda x, f: r.circle(x, cy + 1, P["lamp"], f, stroke="none"))
    ew, e0, e1 = P["em"]
    part(r, J, "emitter")
    r.rrect(-ew, e0 - 6, ew * 2, e1 - e0 + 6, 9, "$metal")
    x0, x1, t, f = P["leg"]
    part(r, J, "legs")
    r.draw("out")
    for s in (-1, 1):
        r.capsule((s * x0, cy + 6), (s * x1, -8), t, t, "$metal")
        r.ellipse(s * x1, -7, f, 7, "$metal")
    r.draw()


def draw_simple(r, J, P):
    cy, w, b = P["cy"], P["w"], P["band"]
    dw, dh, dy = P["dome"]
    part(r, J, "dome")
    dome = [(-dw, dy + 10), (-dw, dy - dh * 0.35), (-dw * 0.62, dy - dh * 0.85), (-dw * 0.2, dy - dh),
            (dw * 0.2, dy - dh), (dw * 0.62, dy - dh * 0.85), (dw, dy - dh * 0.35), (dw, dy + 10)]
    r.poly(fillet(dome, 3, 3), "$glass")
    _, dark = shade_split(dome, (dw * 0.05, dy + 14), (dw * 0.72, dy - dh), least=6)
    if dark:
        r.poly(dark, "$glass.shade", stroke="none")
    part(r, J, "body")
    hull = [(-w, cy - b), (-w * 0.45, cy - P["up"]), (w * 0.45, cy - P["up"]), (w, cy - b), (w, cy + b),
            (w * 0.5, cy + P["low"]), (-w * 0.5, cy + P["low"]), (-w, cy + b)]
    r.poly(fillet(hull, 3, 3), "$hull")
    _, dark = shade_split(hull, (-w * 0.1, cy + P["low"] + 2), (w, cy - 2), least=6)
    if dark:
        r.poly(dark, "$hull.shade", stroke="none")
    r.poly(clip(fillet(hull, 3, 3), [(-w - 5, cy - b), (w + 5, cy - b), (w + 5, cy + b), (-w - 5, cy + b)]), "$band",
           stroke="none")
    k = P["lamp"]

    def lamp(x, f):
        c = k * 0.42
        r.poly([(x - k, cy - c), (x - c, cy - k), (x + c, cy - k), (x + k, cy - c), (x + k, cy + c),
                (x + c, cy + k), (x - c, cy + k), (x - k, cy + c)], f, stroke="none")
    lamps(r, J, P, lamp)
    ew, e0, e1 = P["em"]
    part(r, J, "emitter")
    r.poly(fillet([(-ew, e0 - 8), (ew, e0 - 8), (ew * 0.82, e1), (-ew * 0.82, e1)], 2, 3), "$metal")
    x0, x1, t, f = P["leg"]
    part(r, J, "legs")
    r.draw("out")
    for s in (-1, 1):
        r.poly([(s * x0 - t * 1.3, cy + 6), (s * x0 + t * 1.3, cy + 6), (s * x1 + t, -6), (s * x1 - t, -6)],
               "$metal")
        r.poly(fillet([(s * x1 - f, 0), (s * x1 - f * 0.7, -9), (s * x1 + f * 0.7, -9), (s * x1 + f, 0)], 1.5, 3),
               "$metal")
    r.draw()


def draw_professional(r, J, P):
    cy, w, b = P["cy"], P["w"], P["band"]
    dw, dh, dy = P["dome"]
    part(r, J, "dome")
    r.poly(clip(ellipse_points(0, dy, dw, dh, 64), [(-99, dy - 99), (99, dy - 99), (99, dy + 8), (-99, dy + 8)]),
           "$glass")
    r.poly(moon(0, dy, dw - 0.5, dh - 0.5, -68, 14, 9), "$glass.shade", stroke="none")
    r.poly(ribbon([(-dw * 0.72, dy - dh * 0.32), (-dw * 0.55, dy - dh * 0.62), (-dw * 0.25, dy - dh * 0.82)],
                  3.6, 1.6, tip=3), "#ffffff", smooth=True, stroke="none")
    part(r, J, "body")
    up = spline([(-w, cy - 2), (-w * 0.72, cy - P["up"] * 0.42), (-w * 0.4, cy - P["up"] * 0.82),
                 (-dw - 5, cy - P["up"] - 1)], per=6, closed=False)
    top = up + [(-x, y) for x, y in up[::-1]]
    lo = spline([(w, cy + 2), (w * 0.72, cy + P["low"] * 0.5), (w * 0.4, cy + P["low"] * 0.9),
                 (P["em"][0], cy + P["low"])], per=6, closed=False)
    hull = top + lo + [(-x, y) for x, y in lo[::-1]]
    r.poly(hull, "$hull")
    under = clip(hull, [(-w - 5, cy + b), (w + 5, cy + b), (w + 5, 0), (-w - 5, 0)])
    for pc in split_pieces(under):
        r.poly(pc, "$hull.shade", stroke="none")
    band = clip(hull, [(-w - 5, cy - b), (w + 5, cy - b), (w + 5, cy + b), (-w - 5, cy + b)])
    for pc in split_pieces(band):
        r.poly(pc, "$band")
    r.poly(fillet([(-dw - 7, dy + 0.5), (dw + 7, dy + 0.5), (dw + 7, dy - 5), (-dw - 7, dy - 5)], 2, 3), "$metal")
    r.poly(ribbon([(-w * 0.72, cy - P["up"] * 0.42 + 4.5), (-w * 0.55, cy - P["up"] * 0.63 + 4.5),
                   (-w * 0.38, cy - P["up"] * 0.82 + 4.5)], 1.6, 3.2, tip=3), "#ffffff", smooth=True, stroke="none")
    lamps(r, J, P, lambda x, f: r.ellipse(x, cy, P["lamp"] * (1.5 if abs(x) < 50 else 1.1), P["lamp"] * 0.78, f,
                                          stroke="none"))
    ew, e0, e1 = P["em"]
    part(r, J, "emitter")
    r.poly(fillet([(-ew, e0 - 4), (ew, e0 - 4), (ew * 0.8, e1), (-ew * 0.8, e1)], 2, 3), "$metal")
    x0, x1, t, f = P["leg"]
    part(r, J, "legs")
    r.draw("out")
    for s in (-1, 1):
        r.poly([(s * x0 - t * 1.5, cy + 6), (s * x0 + t * 1.5, cy + 6), (s * x1 + t, -3), (s * x1 - t, -3)],
               "$metal")
        r.poly(fillet([(s * x1 - f, 0), (s * x1 - f * 0.6, -4.5), (s * x1 + f * 0.6, -4.5), (s * x1 + f, 0)], 1.2,
                      3), "$metal")
    r.draw()


COLOURS = {
    "rounded": {"hull": "#b8c4d2", "glass": "#5cc46a", "band": "#9b6bff", "lamp": "#a8843c", "lamp_lit": "#fff6b8",
                "metal": "#6b7690", "beam": "#6fd66a", "line": "#2f3a48"},
    "simple": {"hull": "#b8c4d2", "glass": "#5cc46a", "band": "#9b6bff", "lamp": "#a8843c", "lamp_lit": "#fff6b8",
               "metal": "#7a859a", "beam": "#6fd66a", "line": "#465262"},
    "professional": {"hull": "#c4cad1", "glass": "#7fb98a", "band": "#7b5ea8", "lamp": "#9a7c42",
                     "lamp_lit": "#fbefb0", "metal": "#737b87", "beam": "#7cc47f", "line": "#434a55"},
}
VARIANTS = {
    "purple": {"rounded": ("#9b6bff", "#5b3a9e", "#33206b"), "simple": ("#9b6bff", "#5b3a9e", "#5b3a9e"),
               "professional": ("#7b5ea8", "#4a3670", "#352752")},
    "blue": {"rounded": ("#3d8bff", "#e8443a", "#143468"), "simple": ("#3d8bff", "#e8443a", "#25549a"),
             "professional": ("#3a7cc4", "#c94a3f", "#173250")},
    "red": {"rounded": ("#e8443a", "#3d5fb0", "#5a1410"), "simple": ("#e8443a", "#3d5fb0", "#8e2a22"),
            "professional": ("#c94a3f", "#2c4c7c", "#521e19")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a squeezy bun of a hull with a big bubble dome, round lamps, pill legs",
        "simple": "a cut-card hull with a faceted dome, eight-sided lamps and one straight-chord shade",
        "professional": "a slim lens-shaped hull with a sharp rim, a collar under the glass dome, gloss streaks "
                        "and a shaded underside"}
TUCKED = 0.05


def _rig(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Flying saucer", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    beam(r, J, P)
    part(r, J, "seat")
    r.view("side", {})
    r.ground()
    return r


def build(style: str) -> Rig:
    P = PROPS[style]
    r = _rig(style)
    x0, y0, x1, y1 = bounds(_rig("simple").shapes())
    r.asset(size_cm={"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0))})
    tucked = {"swap": "out", "scale_y": TUCKED}
    dark = {"swap": "on", "scale_y": TUCKED}
    down, up = {"y": 0}, {"y": in_px(P["em"][2])}  # landed: the hull rises by the legs' length, feet on y 0
    r.state("flying", {"body": down, "lamps": {"swap": "plain"}, "legs": tucked, "beam": dark})
    r.state("lights", {"body": down, "lamps": {"swap": "lit"}, "legs": tucked, "beam": dark})
    r.state("beam", {"body": down, "lamps": {"swap": "lit"}, "legs": tucked, "beam": {"swap": "on", "scale_y": 1}})
    r.state("landed", {"body": up, "lamps": {"swap": "plain"}, "legs": {"swap": "out", "scale_y": 1}, "beam": dark})
    for i, x in enumerate(P["lx"]):
        r.glow((x, P["cy"] - P["em"][2]), P["lamp"] * 1.7, "#ffe27a", states=("lights", "beam"), rays=0, parent="body", z=1,
               pid="glow" if not i else f"glow_{i + 1}")
    for name, per in VARIANTS.items():
        hull, band, ink = per[style]
        r.variant("colour", name, colours={"hull": hull, "band": band, "line": ink})
    r.data["description"] = (
        f"{style.capitalize()} flying saucer (UFO), side view, the same from all round: {LOOK[style]}; silver hull, "
        f"green glass dome, purple rim band with lamps, dull gold until lit; colour variants {', '.join(VARIANTS)}. States: flying "
        "(as at rest: legs and beam tucked in), lights (lamps lit; do beacon flashes them in turn), beam (lamps lit, "
        "a green light cone from the ring underneath, reaching about the saucer's own height below its ground "
        "point: place it that high above whatever it lifts), landed (legs out, feet on the ground point). Part seat = the spot in the dome for a pilot. Hovers (float), no ground shadow.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "flying_saucer"),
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
        sheet.save(os.path.join(a.out, f"flying_saucer-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
