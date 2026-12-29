#!/usr/bin/env python3
""""motorcycle" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: frame, tank, seat, engine, fork, fenders) + wheel_1 (rear axle) + wheel_2 (front
  axle) + lamp (the headlamp lens: lit in state on) + seat (drawing-less spot on the saddle a rider attaches
  to), the same in every style;
- ``PROPS``: proportions per style (top height, tyre radius, axles, front-view width);
- ``draw_<style>(r, J, P)``: that style's own shapes (rounded soft toy bike, simple cut-card blocks, professional
  real-ratio road bike) plus the front view;
- ``build(style)``: skeleton + drawing + metadata + front view + states (off, on: headlamp glow) + colour
  variants.

    python scripts/dev/assets/items/motorcycle.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/motorcycle.py --style simple --save

Vehicle template: drawn side facing right, wheels as parts that spin about their axles (drive clip), front view
as swaps. Real size: a road motorcycle, 1.1 m to the mirrors, 2.1 m long, 0.8 m across the bars.
Rig coords: y down, ground at y 0, x 0 under the body centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, shade_split, split_pieces, thick  # noqa: E402

META = dict(id="motorcycle", name="motorcycle", emoji="1F3CD FE0F", group="travel_places",
            subgroup="transport-ground", tags=["motorcycle", "motorbike", "bike", "vehicle", "transport", "road"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 110, "w": 210, "d": 80}, drawn="side",
            main="body", tier=1, aliases=["motorbike", "motor bike", "racing motorcycle"])

SKELETON = {"body": (None, 0), "wheel_1": ("body", -1), "wheel_2": ("body", -1), "lamp": ("body", 2),
            "seat": ("body", 1)}

PROPS = {
    "rounded": {"H": 118, "R": 30, "a1": -68, "a2": 68, "W": 84, "lamp": (52, -80), "seat": (-40, -78)},
    "simple": {"H": 112, "R": 29, "a1": -72, "a2": 72, "W": 80, "lamp": (52, -78), "seat": (-40, -76)},
    "professional": {"H": 110, "R": 31, "a1": -74, "a2": 74, "W": 78, "lamp": (50, -80), "seat": (-36, -75)},
}
GLOW = {"rounded": "#fffbe6", "simple": "#fff8dc", "professional": "#fffbe6"}
GLOW_RAYS = {"rounded": 8, "simple": 8, "professional": 12}
LAMP_R = {"rounded": 7.5, "simple": 7, "professional": 5.5}
GLOW_R = {"rounded": 7.5, "simple": 7, "professional": 7.5}
FRONT_LAMP_Y = {"rounded": -80, "simple": -78, "professional": -80}


def joints(P):
    return {"body": (0, -P["H"] * 0.45), "wheel_1": (P["a1"], -P["R"]), "wheel_2": (P["a2"], -P["R"]),
            "lamp": P["lamp"], "seat": P["seat"]}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=None if pid in ("lamp", "seat") else pid, z=z)


def arc_band(cx, cy, r0, r1, a0, a1, step=10):
    """A fender band round (cx, cy) between radii r0 < r1 from angle a0 to a1 (degrees, 0 = right, up)."""
    outer = [[cx + r1 * math.cos(math.radians(a)), cy - r1 * math.sin(math.radians(a))]
             for a in range(a0, a1 + 1, step)]
    inner = [[cx + r0 * math.cos(math.radians(a)), cy - r0 * math.sin(math.radians(a))]
             for a in range(a1, a0 - 1, -step)]
    return outer + inner


def rod(a, b, w0, w1=None):
    """A straight tapered quad from a to b."""
    w1 = w0 if w1 is None else w1
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / n, dx / n
    return [[a[0] + nx * w0 / 2, a[1] + ny * w0 / 2], [b[0] + nx * w1 / 2, b[1] + ny * w1 / 2],
            [b[0] - nx * w1 / 2, b[1] - ny * w1 / 2], [a[0] - nx * w0 / 2, a[1] - ny * w0 / 2]]


def draw_rounded(r, J, P):
    R, a1, a2 = P["R"], P["a1"], P["a2"]
    part(r, J, "body")
    r.capsule([a1, -R], [-14, -42], 6, 7, "$frame")
    r.capsule([-12, -28], [a1 - 16, -40], 7, 8, "$chrome")
    r.poly(even(fillet([[-44, -60], [44, -60], [42, -16], [-42, -16]], 12, 6), 3), "$engine", smooth=True)
    hull = [[-100, -74], [-92, -82], [-62, -84], [-24, -78], [-4, -88], [26, -96], [46, -90], [50, -72],
            [34, -58], [-24, -46], [-60, -58], [-98, -64]]
    r.poly(even(fillet(hull, [6, 8, 14, 10, 14, 14, 10, 8, 10, 10, 10, 6], 6), 3), "$body", smooth=True)
    r.capsule([40, -84], [a2, -R], 6, 6, "$chrome")
    r.poly(even(fillet(arc_band(a2, -R, R - 2, R + 8, 30, 150, 10), 3, 4), 2.5), "$body", smooth=True)
    r.capsule([40, -88], [22, -104], 4.5, 5, "$frame")
    r.circle(P["lamp"][0], P["lamp"][1], 11, "$chrome")
    r.poly(even(fillet([[-72, -80], [-62, -82], [-28, -77], [-28, -72], [-70, -74]], 4, 4), 2.5), "$seat",
           stroke="none", smooth=True)
    r.ellipse(-94, -72, 5, 4, "$tail", stroke="none")
    r.capsule([-6, -50], [12, -50], 3, 3, "$engine.shade", stroke="none")
    r.capsule([-6, -40], [12, -40], 3, 3, "$engine.shade", stroke="none")
    W = P["W"]
    w2 = W / 2
    r.draw("front")
    r.poly(even(fillet([[-22, -60], [22, -60], [20, -16], [-20, -16]], 10, 6), 3), "$engine", smooth=True)
    r.poly(even(fillet([[-18, -66], [18, -66], [20, -90], [-20, -90]], 9, 6), 3), "$body", smooth=True)
    r.capsule([-w2 + 6, -100], [w2 - 6, -100], 5, 5, "$frame")
    r.capsule([-12, -84], [-12, -40], 5, 5, "$chrome").capsule([12, -84], [12, -40], 5, 5, "$chrome")
    r.poly(even(fillet([[-14, -46], [14, -46], [14, -60], [-14, -60]], 6, 4), 2.5), "$body", smooth=True)
    r.circle(0, FRONT_LAMP_Y["rounded"], 12, "$chrome")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.5, "$hub", stroke="none")
        r.capsule([wx - R * 0.34, wy], [wx + R * 0.34, wy], R * 0.11, R * 0.11, "$hub.shade", stroke="none")
        r.draw("front")
        if k == 2:
            r.rrect(-8, -2 * R + 4, 16, 2 * R - 4, 8, "$tyre")
        r.draw()
    part(r, J, "lamp")
    lx, ly = P["lamp"]
    r.circle(lx + 1, ly, LAMP_R["rounded"], "$lamp", stroke="none")
    r.draw("lit").circle(lx + 1, ly, LAMP_R["rounded"], "$lit", stroke="none").draw()
    r.draw("front").circle(0, FRONT_LAMP_Y["rounded"], 8, "$lamp", stroke="none").draw()
    r.draw("lit@front").circle(0, FRONT_LAMP_Y["rounded"], 8, "$lit", stroke="none").draw()


def draw_simple(r, J, P):
    R, a1, a2 = P["R"], P["a1"], P["a2"]
    part(r, J, "body")
    r.poly(rod([a1, -R], [-14, -44], 9, 11), "$frame")
    r.poly(fillet([[-12, -18], [-12, -28], [a1 - 18, -46], [a1 - 22, -36]], 2, 3), "$chrome")
    eng = [[-30, -60], [20, -60], [22, -18], [-26, -16]]
    r.poly(fillet(eng, 3, 3), "$engine")
    hull = [[-100, -72], [-96, -80], [-62, -82], [-24, -76], [-6, -86], [24, -94], [46, -88], [50, -70],
            [34, -56], [-24, -44], [-60, -56], [-98, -62]]
    r.poly(fillet(hull, 3, 3), "$body")
    _, dark = shade_split(hull, [-110, -50], [60, -76], least=4)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$body.shade", stroke="none")
    r.poly(rod([40, -82], [a2, -R], 9, 8), "$chrome")
    band = []
    for a in range(30, 151, 30):
        band.append([a2 + (R + 8) * math.cos(math.radians(a)), -R - (R + 8) * math.sin(math.radians(a))])
    for a in range(150, 29, -30):
        band.append([a2 + (R - 1) * math.cos(math.radians(a)), -R - (R - 1) * math.sin(math.radians(a))])
    r.poly(band, "$body")
    r.poly(rod([40, -86], [22, -102], 7, 7), "$frame")
    lx, ly = P["lamp"]
    r.poly([[lx + 10 * math.cos(math.radians(a)), ly - 10 * math.sin(math.radians(a))]
            for a in range(0, 360, 45)], "$chrome")
    r.poly([[-72, -79], [-28, -75], [-28, -69], [-70, -72]], "$seat", stroke="none")
    r.rrect(-98, -74, 7, 7, 1, "$tail", stroke="none")
    for y in (-52, -40):
        r.rect(-8, y, 24, 6, "$engine.shade", stroke="none")
    W = P["W"]
    w2 = W / 2
    r.draw("front")
    r.poly(fillet([[-22, -60], [22, -60], [20, -16], [-20, -16]], 3, 3), "$engine")
    r.poly(fillet([[-18, -64], [18, -64], [20, -88], [-20, -88]], 3, 3), "$body")
    r.poly(fillet([[-w2 + 2, -102], [w2 - 2, -102], [w2 - 2, -95], [-w2 + 2, -95]], 2, 3), "$frame")
    r.poly(rod([-12, -80], [-12, -40], 8, 7), "$chrome").poly(rod([12, -80], [12, -40], 8, 7), "$chrome")
    r.poly(fillet([[-14, -46], [14, -46], [14, -58], [-14, -58]], 2, 3), "$body")
    fy = FRONT_LAMP_Y["simple"]
    r.poly([[11 * math.cos(math.radians(a)), fy - 11 * math.sin(math.radians(a))] for a in range(0, 360, 45)],
           "$chrome")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.55, "$hub", stroke="none")
        r.rrect(wx - R * 0.4, wy - R * 0.08, R * 0.8, R * 0.16, 0.5, "$hub.shade", stroke="none")
        r.rrect(wx - R * 0.08, wy - R * 0.4, R * 0.16, R * 0.8, 0.5, "$hub.shade", stroke="none")
        r.draw("front")
        if k == 2:
            r.rrect(-7, -2 * R + 4, 14, 2 * R - 4, 2, "$tyre")
        r.draw()
    part(r, J, "lamp")
    lx, ly = P["lamp"]
    oct_ = [[lx + 1 + LAMP_R["simple"] * math.cos(math.radians(a)), ly - LAMP_R["simple"] * math.sin(math.radians(a))]
            for a in range(0, 360, 45)]
    r.poly(oct_, "$lamp", stroke="none")
    r.draw("lit").poly(oct_, "$lit", stroke="none").draw()
    foct = [[7.5 * math.cos(math.radians(a)), fy - 7.5 * math.sin(math.radians(a))] for a in range(0, 360, 45)]
    r.draw("front").poly(foct, "$lamp", stroke="none").draw()
    r.draw("lit@front").poly(foct, "$lit", stroke="none").draw()


def draw_professional(r, J, P):
    R, a1, a2 = P["R"], P["a1"], P["a2"]
    part(r, J, "body")
    r.poly(rod([a1, -R], [-18, -44], 6, 8), "$frame")
    r.poly(fillet([[-4, -20], [-4, -27], [-42, -30], [-92, -44], [-96, -38], [-90, -32], [-44, -22]],
                  [1, 1, 3, 3, 2, 3, 3], 3), "$chrome")
    r.poly([[-44, -26], [-90, -38], [-90, -35], [-44, -23]], "$chrome.shade", stroke="none")
    eng = [[-28, -50], [-22, -60], [10, -60], [16, -48], [14, -22], [4, -14], [-20, -14], [-28, -24]]
    r.poly(fillet(eng, 3, 3), "$engine")
    r.poly([[-24, -24], [12, -24], [4, -16], [-20, -16]], "$engine.shade", stroke="none")
    for y in (-54, -47, -40):
        r.rect(-12, y, 24, 3.2, "$engine.shade", stroke="none")
    r.poly(thick([[42, -84], [16, -40]], 5), "$frame")
    r.poly([[-52, -62], [-8, -66], [-10, -50], [-22, -44], [-44, -48]], "$body")
    r.poly([[-58, -64], [-98, -74], [-102, -70], [-92, -60], [-48, -54]], "$body")
    r.poly([[-62, -70], [-58, -76], [-24, -77], [-6, -74], [-4, -66], [-58, -64]], "$seat")
    tank = [[-8, -66], [-2, -80], [18, -87], [38, -85], [46, -76], [36, -64]]
    r.poly(fillet(tank, [2, 6, 8, 6, 4, 2], 4), "$body")
    r.poly([[-4, -68], [36, -66], [42, -72], [40, -70], [0, -70]], "$body.shade", stroke="none")
    r.poly([[2, -80], [16, -85], [22, -85], [8, -80]], "$body.light", stroke="none")
    r.poly(rod([40, -86], [a2, -R], 5, 4.5), "$chrome")
    r.poly(rod([44, -80], [a2 - 2, -R - 8], 3, 3), "$chrome.shade", stroke="none")
    r.circle(a2, -R, 3.5, "$chrome")
    r.poly(arc_band(a2, -R, R + 1, R + 5, 20, 140, 10), "$body")
    r.poly(thick([[38, -88], [34, -96], [22, -100]], 3.5), "$frame")
    r.poly(thick([[34, -96], [36, -105]], 3), "$frame")
    r.ellipse(37, -106, 4.5, 3, "$chrome")
    lx, ly = P["lamp"]
    r.circle(lx, ly, 8, "$chrome")
    r.rrect(-102, -73, 5, 5, 1, "$tail")
    W = P["W"]
    w2 = W / 2
    r.draw("front")
    r.poly(fillet([[-20, -58], [20, -58], [16, -16], [-16, -16]], 3, 3), "$engine")
    r.poly([[-17, -27], [17, -27], [15, -20], [-15, -20]], "$engine.shade", stroke="none")
    r.poly(fillet([[-16, -64], [16, -64], [18, -84], [-18, -84]], [3, 3, 6, 6], 3), "$body")
    r.poly([[-14, -82], [-6, -82], [-10, -68], [-14, -68]], "$body.light", stroke="none")
    r.poly(thick([[-w2 + 4, -98], [-12, -94], [12, -94], [w2 - 4, -98]], 3.5), "$frame")
    r.poly(thick([[-w2 + 8, -98], [-w2 + 6, -106]], 3), "$frame")
    r.poly(thick([[w2 - 8, -98], [w2 - 6, -106]], 3), "$frame")
    r.ellipse(-w2 + 5, -107, 4.5, 3, "$chrome").ellipse(w2 - 5, -107, 4.5, 3, "$chrome")
    r.poly(rod([-10, -84], [-9, -40], 5, 4.5), "$chrome").poly(rod([10, -84], [9, -40], 5, 4.5), "$chrome")
    r.poly(fillet([[-12, -48], [12, -48], [12, -58], [-12, -58]], 3, 3), "$body")
    r.circle(0, FRONT_LAMP_Y["professional"], 9, "$chrome")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.8, "$chrome")
        r.circle(wx, wy, R * 0.7, "$rim", stroke="none")
        for i in range(3):
            a = math.radians(90 + 60 * i)
            dx, dy = R * 0.72 * math.cos(a), R * 0.72 * math.sin(a)
            r.poly(rod([wx - dx, wy - dy], [wx + dx, wy + dy], 3.2, 3.2), "$chrome", stroke="none")
        r.circle(wx, wy, R * 0.18, "$chrome")
        r.ellipse(wx - R * 0.5, wy - R * 0.5, R * 0.16, R * 0.06, "#ffffff", rotate=-45, stroke="none",
                  opacity=0.7)
        r.draw("front")
        if k == 2:
            r.rrect(-6, -2 * R + 4, 12, 2 * R - 4, 4, "$tyre")
        r.draw()
    part(r, J, "lamp")
    r.circle(lx + 1, ly, LAMP_R["professional"], "$lamp")
    r.draw("lit").circle(lx + 1, ly, LAMP_R["professional"], "$lit").draw()
    r.draw("front").circle(0, FRONT_LAMP_Y["professional"], 6.5, "$lamp").draw()
    r.draw("lit@front").circle(0, FRONT_LAMP_Y["professional"], 6.5, "$lit").draw()


COLOURS = {
    "rounded": {"body": "#e8443a", "chrome": "#d7dde4", "frame": "#6b7380", "engine": "#9aa3ad",
                "tyre": "#575d68", "hub": "#d7dde4", "seat": "#4a4f5a", "lamp": "#fff3dc", "lit": "#fff6b0",
                "tail": "#ff9a2e", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "chrome": "#b8c4d2", "frame": "#6b7380", "engine": "#9aa3ad",
               "tyre": "#575d68", "hub": "#b8c4d2", "seat": "#4a4f5a", "lamp": "#fff3dc", "lit": "#fff6b0",
               "tail": "#ffd23f", "line": "#891710"},
    "professional": {"body": "#c94a3f", "chrome": "#c4cad1", "frame": "#5d6470", "engine": "#9b9ea3",
                     "tyre": "#555a63", "rim": "#555a63", "seat": "#5a5e66", "lamp": "#f8efdc",
                     "lit": "#fff6c8", "tail": "#d9843a", "line": "#501d19"},
}
VARIANTS = {
    "black": {"rounded": ("#4a5260", "#1e232b"), "simple": ("#4a5260", "#2c323b"),
              "professional": ("#4a5260", "#1f242b")},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "orange": {"rounded": ("#ff7a2e", "#5a2410"), "simple": ("#ff9a2e", "#995a1a"),
               "professional": ("#d9843a", "#56341a")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2e7a38"),
              "professional": ("#4e9a58", "#1f3e23")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft toy hull (tank, saddle, tail) on pill fork, swing arm and exhaust, big chunky wheels",
        "simple": "cut-card blocks with a faceted tank, tapered-quad fork, straight chord shade and round wheels",
        "professional": "real-ratio road bike with finned engine, chrome silencer, tank gloss and spoked wheels"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Motorcycle", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    part(r, J, "seat")
    r.view("front", {"body": {"swap": "front"}, "wheel_1": {"swap": "front", "z": -1},
                     "wheel_2": {"swap": "front", "z": 1}, "lamp": {"swap": "front"}, "seat": {}})
    r.state("off", {"lamp": {"swap": "plain"}})
    r.state("on", {"lamp": {"swap": "lit"}})
    r.state("off@front", {"lamp": {"swap": "front"}})
    r.state("on@front", {"lamp": {"swap": "lit@front"}})
    lx, ly = P["lamp"]
    r.glow((lx + 1, ly), GLOW_R[style], GLOW[style], states=("on",), rays=GLOW_RAYS[style], parent="body", z=1)
    r.glow((0, FRONT_LAMP_Y[style]), LAMP_R[style] + 1, GLOW[style], states=("on",), rays=GLOW_RAYS[style],
           view="front")
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} red motorcycle, side view facing right: {LOOK[style]}; front "
                             f"view (narrow wheel, fork, round headlamp, wide bars); colour variants "
                             f"{', '.join(VARIANTS)}. States off / on light the headlamp (glow); drives with "
                             "spinning wheels; a drawing-less seat part on the saddle is the rider spot "
                             "(attach part seat).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "motorcycle"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"motorcycle-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
