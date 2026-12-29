#!/usr/bin/env python3
"""Japanese castle (a tenshu keep) in every style from one shared structure (the asset prompt, Manual/Agent/Guides/
Making assets).

- ``SKELETON``: body (root, on y 0: flared stone base, three white storeys that shrink upwards, a wide roof with
  upturned eaves over each, a triangular gable on the lowest roof) + gate_l / gate_r (the two door leaves in the base,
  each jointed at its jamb: states closed / open) + finials (the golden fish on the ridge ends), the same in every style;
- ``PROPS``: proportions per style (base, storeys, eaves, gable, gate);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + gate states + the lit-windows variant.

    python scripts/dev/assets/items/japanese_castle.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/japanese_castle.py --style simple --save

Large scenery (place-building): no root motion; the gate leaves fold back against their jambs.

Styles differ by shape language: rounded = pillowy roofs with fat turned-up tips on soft blocks; simple = cut-card
roofs of straight facets, one straight-chord shade per block; professional = a slimmer keep at real ratios, concave
tiled roofs with descending ridges, a curved stone batter, timber band, barred windows.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, even, fillet, spline  # noqa: E402

META = dict(id="japanese_castle", name="Japanese castle", emoji="1F3EF", group="travel_places",
            subgroup="place-building", kind="place", template="object_rigid", size_cm={"h": 4000, "w": 3400},
            drawn="side", main="roof", tier=2,
            tags=["castle", "japanese", "japan", "tenshu", "keep", "fortress", "samurai", "building", "place"],
            aliases=["japanese fortress", "tenshu", "himeji castle", "osaka castle"])

SKELETON = {"body": (None, 0), "gate_l": ("body", 1), "gate_r": ("body", 1), "finials": ("body", -1)}

# base = (half width at the ground, at the top, height); a storey = (wall half width, eave half width, eave y,
# roof top y); gable = (half width, base y, apex y); gate = (half width, height)
PROPS = {
    "rounded": {"base": (80, 64, 46), "storeys": [(54, 78, -72, -96), (41, 63, -116, -138), (29, 50, -157, -186)],
                "gable": (25, -79, -108), "gate": (15, 34), "ridge": 26, "fin": 9},
    "simple": {"base": (80, 62, 46), "storeys": [(53, 77, -74, -96), (40, 62, -115, -136), (28, 48, -153, -180)],
               "gable": (24, -77, -106), "gate": (14, 33), "ridge": 26, "fin": 9},
    "professional": {"base": (82, 60, 52), "storeys": [(53, 72, -78, -98), (41, 59, -117, -135),
                                                       (30, 48, -153, -179)],
                     "gable": (22, -81, -106), "gate": (12, 30), "ridge": 27, "fin": 7},
}


def joints(P):
    gw, gh = P["gate"]
    return {"body": (0, 0), "gate_l": (-gw, -gh / 2), "gate_r": (gw, -gh / 2),
            "finials": (0, P["storeys"][-1][3])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, z=z)


def tops(P):
    """Half width of each roof's top edge: the wall it carries, the ridge for the last."""
    s = P["storeys"]
    return [s[i + 1][0] for i in range(len(s) - 1)] + [P["ridge"]]


def bottoms(P):
    """Where each storey's wall starts (a little inside what it stands on)."""
    s = P["storeys"]
    return [-P["base"][2] + 3] + [s[i][3] + 3 for i in range(len(s) - 1)]


def mirror(right):
    """Closed outline from its right half (top to bottom): the left half mirrored."""
    return [list(p) for p in right] + [[-x, y] for x, y in reversed(right)]


def puff(r, pts, rad, fill, **kw):
    r.poly(even(fillet(pts, rad), 3), fill, smooth=True, **kw)


# rounded ------------------------------------------------------------------------------------------------------------

def draw_rounded(r, J, P):
    bw, bt, bh = P["base"]
    gw, gh = P["gate"]
    gx, gy, ga = P["gable"]
    part(r, J, "body")
    puff(r, mirror([[bt, -bh], [bw, 0]]), 9, "$stone")
    for x, y, rx, ry in ((-56, -14, 10, 7), (-38, -31, 9, 6), (42, -30, 10, 6), (58, -13, 10, 7), (32, -11, 8, 6)):
        r.ellipse(x, y, rx, ry, "$stone.shade", stroke="none")
    for (w, e, ye, yt), t, y0 in zip(P["storeys"], tops(P), bottoms(P)):
        r.rrect(-w, ye - 6, 2 * w, y0 - ye + 6, 6, "$wall")
        r.rrect(-w + 3, ye + 2, 2 * w - 6, 5, 2.5, "$wall.shade", stroke="none")
    for x in (-34, 34):
        r.rrect(x - 6, -64, 12, 12, 3, "$window", stroke="none")
    for i, ((w, e, ye, yt), t) in enumerate(zip(P["storeys"], tops(P))):
        half = [[t, yt], [t + (e - t) * 0.45, yt + (ye - yt) * 0.55], [e - 3, ye - 13], [e + 3, ye - 9],
                [e - 4, ye + 5]]
        puff(r, mirror(half), [4, 14, 4, 4, 9, 9, 4, 4, 14, 4], "$roof")
        r.poly(even(fillet([[-e + 7, ye - 2], [e - 7, ye - 2], [e - 9, ye + 3], [-e + 9, ye + 3]], 2), 3), "$roof.shade",
               stroke="none")
    for x in (-27, 27):
        r.rrect(x - 5, -110, 10, 9, 2.5, "$window", stroke="none")
    for x in (-11, 11):
        r.rrect(x - 5.5, -151, 11, 9, 2.5, "$window", stroke="none")
    puff(r, [[-gx - 5, gy + 3], [0, ga - 5], [gx + 5, gy + 3]], [5, 7, 5], "$roof", stroke="none")
    puff(r, [[-gx + 6, gy], [0, ga + 7], [gx - 6, gy]], [3, 4, 3], "$wall", stroke="none")
    r.circle(0, gy - 7, 4, "$gold", stroke="none")
    r.rrect(-gw - 5, -gh - 6, 2 * gw + 10, gh + 6, 5, "$wood.shade", stroke="none")
    r.rrect(-gw, -gh, 2 * gw, gh, 3, "$window", stroke="none")
    for s, pid in ((-1, "gate_l"), (1, "gate_r")):
        part(r, J, pid)
        r.rrect(min(0, s * gw), -gh, gw, gh, 0.5, "$wood", stroke="none")
        r.circle(s * 4.5, -gh * 0.48, 2.5, "$gold", stroke="none")
    part(r, J, "finials")
    yt, f, w = P["storeys"][-1][3], P["fin"], P["ridge"]
    for s in (-1, 1):
        puff(r, [[s * (w - 9), yt + 7], [s * (w - 7), yt - 3], [s * (w - 11), yt - f - 4], [s * (w - 1), yt - f],
                 [s * (w + 9), yt - f - 4], [s * (w + 5), yt - 3], [s * (w + 4), yt + 8]], 3.5, "$gold")


# simple -------------------------------------------------------------------------------------------------------------

def draw_simple(r, J, P):
    bw, bt, bh = P["base"]
    gw, gh = P["gate"]
    gx, gy, ga = P["gable"]
    part(r, J, "body")
    r.poly(mirror([[bt, -bh], [bt + 6, -bh * 0.5], [bw, 0]]), "$stone")
    r.poly([[bt - 28, 0], [bt + 6, -bh * 0.5], [bw, 0]], "$stone.shade", stroke="none")
    for x, y in ((-54, -10), (-34, -28), (38, -31)):
        r.poly([[x - 9, y + 5], [x - 7, y - 5], [x + 8, y - 5], [x + 9, y + 5]], "$stone.shade", stroke="none")
    for (w, e, ye, yt), y0 in zip(P["storeys"], bottoms(P)):
        r.rect(-w, ye - 4, 2 * w, y0 - ye + 4, "$wall")
        r.poly([[w - 15, y0], [w, ye + 2], [w, y0]], "$wall.shade", stroke="none")
    for x in (-34, 34):
        r.rect(x - 6, -65, 12, 11, "$window", r=1, stroke="none")
    for (w, e, ye, yt), t in zip(P["storeys"], tops(P)):
        kx, ky = t + (e - t) * 0.5, yt + (ye - yt) * 0.62
        r.poly(mirror([[t, yt], [kx, ky], [e, ye - 9], [e - 5, ye + 3]]), "$roof")
        r.poly([[t - 12, ye + 3], [kx, ky], [e, ye - 9], [e - 5, ye + 3]], "$roof.shade", stroke="none")
    for x in (-27, 27):
        r.rect(x - 5, -110, 10, 9, "$window", r=1, stroke="none")
    for x in (-11, 11):
        r.rect(x - 5, -148, 10, 9, "$window", r=1, stroke="none")
    r.poly([[-gx - 6, gy + 4], [0, ga - 5], [gx + 6, gy + 4]], "$roof", stroke="none")
    r.poly([[0, ga - 5], [gx + 6, gy + 4], [gx - 6, gy + 4], [0, ga + 6]], "$roof.shade", stroke="none")
    r.poly([[-gx + 6, gy + 1], [0, ga + 7], [gx - 6, gy + 1]], "$wall", stroke="none")
    r.poly([[0, gy - 12], [5, gy - 7], [0, gy - 2], [-5, gy - 7]], "$gold", stroke="none")
    r.poly([[-gw - 5, 0], [-gw - 5, -gh - 6], [gw + 5, -gh - 6], [gw + 5, 0]], "$wood.shade", stroke="none")
    r.rect(-gw, -gh, 2 * gw, gh, "$window", stroke="none")
    for s, pid in ((-1, "gate_l"), (1, "gate_r")):
        part(r, J, pid)
        r.rect(min(0, s * gw), -gh, gw, gh, "$wood", stroke="none")
        r.rect(s * 5 - 2.5, -gh * 0.6, 5, 8, "$gold", stroke="none")
    part(r, J, "finials")
    yt, f, w = P["storeys"][-1][3], P["fin"], P["ridge"]
    for s in (-1, 1):
        r.poly([[s * (w - 8), yt + 4], [s * (w - 5), yt - 4], [s * (w - 9), yt - f - 4], [s * (w - 1), yt - f],
                [s * (w + 7), yt - f - 4], [s * (w + 3), yt - 4], [s * (w + 3), yt + 6]], "$gold")


# professional -------------------------------------------------------------------------------------------------------

def draw_professional(r, J, P):
    bw, bt, bh = P["base"]
    gw, gh = P["gate"]
    gx, gy, ga = P["gable"]
    part(r, J, "body")
    batter = spline([[bt, -bh], [bt + 5, -bh * 0.62], [bt + 12, -bh * 0.28], [bw, 0]], per=5, closed=False)
    r.poly(mirror(batter), "$stone")
    r.poly([[x, y] for x, y in batter] + [[bw - 14, 0], [bt + 2, -bh * 0.28], [bt - 6, -bh * 0.62], [bt - 9, -bh]],
           "$stone.shade", stroke="none")
    for x, y, w, tone in ((-60, -9, 9, "shade"), (-40, -9, 8, "light"), (-50, -22, 8, "light"), (-32, -23, 7, "shade"),
                          (-46, -37, 7, "shade"), (-25, -41, 8, "light"), (28, -10, 8, "shade"), (34, -25, 8, "light"),
                          (26, -40, 8, "shade")):
        r.poly([[x - w, y + 3], [x - w + 2, y - 4], [x + w - 3, y - 5], [x + w, y + 1], [x + w - 2, y + 4]],
               f"$stone.{tone}", stroke="none")
    for i, ((w, e, ye, yt), y0) in enumerate(zip(P["storeys"], bottoms(P))):
        r.rect(-w, ye - 3, 2 * w, y0 - ye + 3, "$wall")
        r.rect(-w, ye, 2 * w, 5, "$wall.shade", stroke="none")
        r.rect(w - 6, ye, 6, y0 - ye, "$wall.shade", stroke="none")
    r.rect(-53, -57, 106, 8, "$wood")
    bars = [(-40, -69), (-25, -69), (25, -69), (40, -69), (-29, -109), (29, -109), (-14, -145), (0, -145), (14, -145)]
    for (w, e, ye, yt), t in zip(P["storeys"], tops(P)):
        side = spline([[t, yt], [t + (e - t) * 0.42, yt + (ye - yt) * 0.6], [e - 3, ye - 5], [e + 2, ye - 9]], per=5,
                      closed=False)
        r.poly(mirror([*side, [e + 1, ye - 5], [e - 5, ye + 1], [w, ye + 2.5]]), "$roof")
        r.poly(mirror([[e - 1, ye - 5], [e - 5, ye + 1], [w, ye + 2.5]])[:3] +
               [[-w, ye + 2.5], [-e + 5, ye + 1], [-e + 1, ye - 5], [-w, ye - 1.5], [w, ye - 1.5]], "$roof.shade",
               stroke="none")
        r.poly([[-t + 3, yt + 3], [-t + 6.5, yt + 3], [-t - (e - t) * 0.4 + 6, ye - 4], [-t - (e - t) * 0.4 + 1, ye - 4]],
               "$roof.light", stroke="none")
        r.poly([[t - 6, yt + 3], [t - 3, yt + 3], [t + (e - t) * 0.4 - 1, ye - 4], [t + (e - t) * 0.4 - 5, ye - 4]],
               "$roof.shade", stroke="none")
    for x, y in bars:
        r.rect(x - 4.5, y - 1, 9, 9, "$window", stroke="none")
        r.rect(x - 1.2, y - 1, 2.4, 9, "$wall", stroke="none")
    yt, w = P["storeys"][-1][3], P["ridge"]
    r.rrect(-w - 2, yt - 3, 2 * w + 4, 5, 1, "$roof")
    r.poly(mirror([[0, ga - 4], [gx * 0.5, (ga + gy) / 2 + 1], [gx + 6, gy + 1], [gx + 2, gy + 4]]), "$roof")
    r.poly([[-gx + 5, gy + 2], [0, ga + 5], [gx - 5, gy + 2]], "$wall")
    r.circle(0, gy - 5, 3, "$gold", stroke="none")
    r.rect(-gw - 3.5, -gh - 4, 2 * gw + 7, gh + 4, "$wood")
    r.rect(-gw, -gh, 2 * gw, gh, "$window", stroke="none")
    for s, pid in ((-1, "gate_l"), (1, "gate_r")):
        part(r, J, pid)
        r.rect(min(0, s * gw), -gh, gw, gh, "$wood")
        for y in (-gh + 5, -8):
            r.rect(min(0, s * gw) + 0.5, y, gw - 1, 2.6, "$wood.shade", stroke="none")
        r.circle(s * 3, -gh * 0.48, 1.5, "$gold", stroke="none")
    part(r, J, "finials")
    f = P["fin"]
    for s in (-1, 1):
        r.poly([[s * x, y] for x, y in spline([[w - 6, yt + 1], [w - 5, yt - 5], [w - 1, yt - f], [w - 3, yt - f - 6],
                                               [w + 2, yt - f - 4], [w + 6, yt - f - 6], [w + 3, yt - f + 1],
                                               [w + 1, yt + 1]], per=4)], "$gold")


COLOURS = {
    "rounded": {"roof": "#3fb868", "wall": "#fff3dc", "stone": "#a3abb5", "wood": "#c98a4b", "gold": "#ffd23f",
                "window": "#4a4f5a", "line": "#16452a"},
    "simple": {"roof": "#47bb6a", "wall": "#fff3dc", "stone": "#9aa3ad", "wood": "#c98a4b", "gold": "#ffd23f",
               "window": "#4a4f5a", "line": "#2a6b3e"},
    "professional": {"roof": "#4b8a61", "wall": "#f8efdc", "stone": "#9b9ea3", "wood": "#7f573b", "gold": "#e2b843",
                     "window": "#3b4048", "line": "#26472f"},
}
LIGHTS = {"rounded": {"window": "#ffd23f"}, "simple": {"window": "#ffd23f"}, "professional": {"window": "#e2b843"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "pillowy roofs with fat turned-up tips on soft blocks",
        "simple": "cut-card roofs of straight facets, one straight-chord shade per block",
        "professional": "a slim keep at real ratios with concave roofs, a curved stone batter and barred windows"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Japanese castle", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, joints(P), P)
    r.view("side", {})
    r.state("closed", {"gate_l": {"scale_x": 1}, "gate_r": {"scale_x": 1}})
    r.state("open", {"gate_l": {"scale_x": 0.2}, "gate_r": {"scale_x": 0.2}})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} Japanese castle keep, front: {LOOK[style]}; three white storeys "
                             "under green tiled roofs with upturned eaves, a triangular gable, golden fish on the "
                             "ridge, a flared grey stone base with a double wooden gate (states closed / open); "
                             "variant lights on (warm windows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "japanese_castle"),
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
        sheet.save(os.path.join(a.out, f"japanese_castle-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
