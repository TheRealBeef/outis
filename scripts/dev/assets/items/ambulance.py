#!/usr/bin/env python3
"""Ambulance in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root) + wheel_1 (rear) / wheel_2 (front) on their axles + ``lights`` (the roof beacons),
  the same in every style (vehicle_wheeled template: drive rolls the wheels);
- ``PROPS``: proportions per style (length, box / cab heights, wheel size, axles, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes (side view + the front view as swaps);
- ``build(style)``: skeleton + drawing + metadata + states off / on (beacons lit, two glows: flicker wavers them).

    python scripts/dev/assets/items/ambulance.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/ambulance.py --style simple --save

The look in every style: a white box ambulance facing right, a tall box body behind a lower cab, a red stripe
along the side, a red cross on the box, pale blue cab glass, a red beacon on the box's front corner and a blue
one on its rear corner. Styles differ by shape language: rounded = one soft toy hull with chunky wheels in front,
flat with a lower shade band; simple = crisp blocks with small corners, cut wheel arches, one straight-chord shade;
professional = real-ratio van with door creases, a lower shade band, a gloss streak on the glass.

Rig coords: facing right, y down, ground at y 0, x 0 under the body centre; light from the top left.
Real size about 2.9 m tall (beacons included), 6 m long, 2.4 m wide (a box-body ambulance).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, fillet, shade_split, soft, split_pieces  # noqa: E402

META = dict(id="ambulance", name="ambulance", emoji="1F691", group="travel_places", subgroup="transport-ground",
            tags=["ambulance", "vehicle", "emergency", "medical", "transport", "road", "van"], kind="vehicle",
            template="vehicle_wheeled", size_cm={"h": 290, "w": 600, "d": 240}, drawn="side", main="body", tier=1,
            aliases=["emergency vehicle", "paramedic van"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "lights": ("body", 1, None)}

PROPS = {
    "rounded": {"L": 232, "H": 120, "cab": 88, "boxf": 36, "wst": 66, "hood_x": 92, "hood": -60, "R": 24,
                "xr": -66, "xf": 70, "sill": 16, "W": 108},
    "simple": {"L": 240, "H": 112, "cab": 84, "boxf": 40, "wst": 70, "hood_x": 96, "hood": -54, "R": 20,
               "xr": -70, "xf": 76, "sill": 14, "W": 98},
    "professional": {"L": 252, "H": 106, "cab": 80, "boxf": 44, "wst": 74, "hood_x": 102, "hood": -50, "R": 18,
                     "xr": -76, "xf": 80, "sill": 12, "W": 92},
}
BEACON = {"rounded": (16, 10), "simple": (14, 8), "professional": (13, 7)}


def joints(P):
    return {"body": (0, -P["H"] * 0.45), "wheel_1": (P["xr"], -P["R"]), "wheel_2": (P["xf"], -P["R"]),
            "lights": (0, -P["H"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def beacon_spots(P, view="side"):
    """Lens centres: side = red on the box's front top corner, blue on its rear; front = red left, blue right."""
    bw, bh = P["bw"], P["bh"]
    y = -P["H"] - bh / 2 + 1
    if view == "front":
        w2 = P["W"] / 2
        return [(-w2 + bw / 2 + 4, y), (w2 - bw / 2 - 4, y)]
    return [(P["boxf"] - bw / 2 - 5, y), (-P["L"] / 2 + bw / 2 + 5, y)]


def side_corners(P):
    """The side silhouette corners (rear bottom -> box top -> step -> cab roof -> windshield -> hood -> nose)."""
    hx, H, cab, sill = P["L"] / 2, P["H"], P["cab"], P["sill"]
    return [(-hx, -sill), (-hx, -H), (P["boxf"], -H), (P["boxf"], -cab), (P["wst"], -cab),
            (P["hood_x"], P["hood"]), (hx - 3, P["hood"] + 5), (hx, -sill - 6), (hx - 3, -sill)]


def arched(P, pts, gap=3, step=20):
    """Side corners with the wheel arches cut into the bottom line (front -> rear)."""
    import math
    R, sill = P["R"], P["sill"]
    ar = R + gap
    out = list(pts)
    for cx in (P["xf"], P["xr"]):
        arc = [(cx + ar * math.cos(math.radians(t)), -R - ar * math.sin(math.radians(t))) for t in range(0, 181, step)]
        out += [(cx + ar, -sill)] + [p for p in arc if p[1] < -sill] + [(cx - ar, -sill)]
    return out


def lens(r, P, view, lit, style):
    bw, bh = BEACON[style]
    for (cx, cy), slot in zip(beacon_spots(P, view), ("red", "blue")):
        fill = f"${slot}"
        if style == "simple":
            r.rrect(cx - bw / 2, cy - bh / 2, bw, bh + 1, 1.5, fill)
        else:
            r.rrect(cx - bw / 2, cy - bh / 2, bw, bh + 1, bh * (0.45 if style == "rounded" else 0.3), fill)
        if lit:
            r.rrect(cx - bw * 0.3, cy - bh * 0.25, bw * 0.6, max(bh * 0.5, 3.2 if style == "professional" else 6.2),
                    bh * 0.2, "#ffffff", stroke="none")
        elif style == "professional":
            r.rrect(cx - bw / 2 + 2, cy - bh / 2 + 1.4, bw * 0.35, 3, 1.2, "#ffffff", stroke="none", opacity=0.75)


def draw_lights(r, J, P, style):
    part(r, J, "lights")
    lens(r, P, "side", False, style)
    r.draw("on")
    lens(r, P, "side", True, style)
    r.draw("front")
    lens(r, P, "front", False, style)
    r.draw("on@front")
    lens(r, P, "front", True, style)
    r.draw()


def cross(cx, cy, s, t):
    return [(cx - t, cy - s), (cx + t, cy - s), (cx + t, cy - t), (cx + s, cy - t), (cx + s, cy + t),
            (cx + t, cy + t), (cx + t, cy + s), (cx - t, cy + s), (cx - t, cy + t), (cx - s, cy + t),
            (cx - s, cy - t), (cx - t, cy - t)]


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def pieces(hull, window):
    got = clip(hull, window)
    return split_pieces(got) if got else []


def window_side(P, inset=6):
    """The cab side window: under the cab roof, back from the windshield slope, down to the belt."""
    belt = P["hood"] - 2
    k = (belt - (-P["cab"] + inset)) / (P["hood"] - (-P["cab"]))
    xs_top = P["wst"] - inset * 0.6
    xs_bot = P["wst"] + (P["hood_x"] - P["wst"]) * k - inset
    return [(P["boxf"] + inset, -P["cab"] + inset), (xs_top, -P["cab"] + inset), (xs_bot, belt),
            (P["boxf"] + inset, belt)]


def draw_rounded(r, J, P):
    hx, H, sill, W = P["L"] / 2, P["H"], P["sill"], P["W"]
    part(r, J, "body")
    hull = soft(side_corners(P), [12, 14, 12, 0, 10, 8, 10, 10, 10], count=96)
    r.poly(hull, "$body", smooth=True)
    for pc in pieces(hull, rect(-hx - 5, -sill - 14, hx + 5, -sill + 5)):
        r.poly(pc, "$body.shade", stroke="none")
    for pc in pieces(hull, rect(-hx - 5, -60, P["hood_x"] + 30, -50)):
        r.poly(pc, "$red", stroke="none")
    r.poly(soft(window_side(P, 7), 5, count=28), "$window", stroke="none", smooth=True)
    cx, cy = (-hx + P["boxf"]) / 2, (-H - 60) / 2 - 2
    r.circle(cx, cy, 21, "#ffffff", stroke="none")
    r.poly(soft(cross(cx, cy, 15, 5.5), 2.5, count=40), "$red", stroke="none", smooth=True)
    r.ellipse(hx - 6, P["hood"] + 14, 4, 6, "$lamp", stroke="none")
    r.ellipse(-hx + 5, -38, 3, 6, "$red", stroke="none")
    w2 = W / 2
    r.draw("front")
    fhull = soft([(-w2 + 4, -sill), (-w2, -P["cab"]), (-w2, -H), (w2, -H), (w2, -P["cab"]), (w2 - 4, -sill)],
                 [10, 0, 14, 14, 0, 10], count=72)
    r.poly(fhull, "$body", smooth=True)
    for pc in pieces(fhull, rect(-w2 - 5, -sill - 12, w2 + 5, -sill + 5)):
        r.poly(pc, "$body.shade", stroke="none")
    r.poly(soft(rect(-w2 + 9, -P["cab"] + 4, w2 - 9, P["hood"] - 4), 7, count=32), "$window", stroke="none",
           smooth=True)
    r.poly(soft(cross(0, (-H - P["cab"]) / 2, 11, 4), 2, count=36), "$red", stroke="none", smooth=True)
    r.poly(soft(rect(-w2 + 4, -54, w2 - 4, -47), 3, count=28), "$red", stroke="none", smooth=True)
    r.ellipse(-w2 + 13, -38, 6, 5, "$lamp", stroke="none").ellipse(w2 - 13, -38, 6, 5, "$lamp", stroke="none")
    r.poly(soft(rect(-15, -42, 15, -32), 4, count=24), "$grille", stroke="none", smooth=True)
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        R = P["R"]
        r.part(f"wheel_{k}", [wx, wy], parent="body", std=f"wheel_{k}", z=2)
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.5, "$hub", stroke="none")
        r.capsule([wx - R * 0.34, wy], [wx + R * 0.34, wy], R * 0.14, R * 0.14, "$hub.shade", stroke="none")
        fx = (-1 if k == 1 else 1) * (w2 - 16)
        r.draw("front").rrect(fx - 7, -sill - 4, 14, sill + 4, 5, "$tyre").draw()
    draw_lights(r, J, P, "rounded")


def draw_simple(r, J, P):
    hx, H, sill, W = P["L"] / 2, P["H"], P["sill"], P["W"]
    part(r, J, "body")
    hull = fillet(arched(P, side_corners(P), gap=3, step=30), [4, 5, 5, 0, 4, 3, 3, 4, 3] + [0] * 40)
    r.poly(hull, "$body")
    a, b = (-hx * 0.5, 12), (hx + 12, -H * 0.78)
    _, dark = shade_split(hull, a, b, least=6)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$body.shade", stroke="none")
    for pc in pieces(hull, rect(-hx - 5, -52, P["hood_x"] + 30, -45)):
        r.poly(pc, "$red", stroke="none")
    win = window_side(P, 6)
    lit, dk = shade_split(win, a, b, least=6)
    r.poly(lit or win, "$window", stroke="none")
    if lit and dk:
        r.poly(dk, "$window.shade", stroke="none")
    cx, cy = (-hx + P["boxf"]) / 2, (-H - 52) / 2 - 2
    r.poly(cross(cx, cy, 15, 5.5), "$red", stroke="none")
    r.poly(rect(hx - 9, P["hood"] + 10, hx - 3, P["hood"] + 19), "$lamp", stroke="none")
    r.poly(rect(-hx + 3, -42, -hx + 10, -30), "$red", stroke="none")
    r.poly(rect(hx - 14, -sill - 8, hx - 2, -sill), "$metal", stroke="none")
    r.poly(rect(-hx + 2, -sill - 8, -hx + 12, -sill), "$metal", stroke="none")
    w2 = W / 2
    r.draw("front")
    fhull = fillet([(-w2 + 3, -sill), (-w2 + 1, -P["cab"]), (-w2, -P["cab"] - 3), (-w2, -H), (w2, -H),
                    (w2, -P["cab"] - 3), (w2 - 1, -P["cab"]), (w2 - 3, -sill)], [3, 0, 0, 5, 5, 0, 0, 3])
    r.poly(fhull, "$body")
    _, dark = shade_split(fhull, (-w2, 8), (w2 + 8, -H * 0.55), least=6)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$body.shade", stroke="none")
    r.poly(rect(-w2 + 8, -P["cab"] + 4, w2 - 8, P["hood"] - 3), "$window", stroke="none")
    r.poly(cross(0, (-H - P["cab"]) / 2, 10, 3.6), "$red", stroke="none")
    r.poly(rect(-w2 + 3, -51, w2 - 3, -44), "$red", stroke="none")
    r.poly(rect(-16, -38, 16, -28), "$grille", stroke="none")
    r.poly(rect(-w2 + 6, -40, -w2 + 18, -32), "$lamp", stroke="none")
    r.poly(rect(w2 - 18, -40, w2 - 6, -32), "$lamp", stroke="none")
    r.poly(rect(-w2 + 3, -sill - 8, w2 - 3, -sill), "$metal", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        R = P["R"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.52, "$metal", stroke="none")
        r.rrect(wx - R * 0.36, wy - R * 0.08, R * 0.72, R * 0.16, 0.5, "$metal.shade", stroke="none")
        r.rrect(wx - R * 0.08, wy - R * 0.36, R * 0.16, R * 0.72, 0.5, "$metal.shade", stroke="none")
        fx = (-1 if k == 1 else 1) * (w2 - 13)
        r.draw("front").rrect(fx - 7, -sill - 2, 14, sill + 2, 1.5, "$tyre").draw()
    draw_lights(r, J, P, "simple")


def draw_professional(r, J, P):
    hx, H, sill, W = P["L"] / 2, P["H"], P["sill"], P["W"]
    part(r, J, "body")
    hull = fillet(arched(P, side_corners(P), gap=3, step=20), [3, 4, 4, 0, 4, 3, 3, 3, 2] + [0] * 40)
    r.poly(hull, "$body")
    for pc in pieces(hull, rect(-hx - 5, -sill - 12, hx + 5, -sill + 5)):
        r.poly(pc, "$body.shade", stroke="none")
    for x in (-6, 26, P["boxf"] + 2):
        r.poly(rect(x - 1.6, -H + 10 if x < P["boxf"] else -P["cab"] + 2, x + 1.6, -sill - 12), "$body.shade",
               stroke="none")
    for pc in pieces(hull, rect(-hx - 5, -48, P["hood_x"] + 30, -42)):
        r.poly(pc, "$red")
    r.poly(window_side(P, 5), "$window")
    w = window_side(P, 5)
    r.poly([(w[1][0] - 10, w[1][1] + 2), (w[1][0] - 5, w[1][1] + 2), (w[2][0] - 16, w[2][1] - 3),
            (w[2][0] - 21, w[2][1] - 3)], "#ffffff", stroke="none", opacity=0.7)
    r.rrect(17, -65, 7, 3, 1, "$body.shade", stroke="none")
    r.rrect(P["boxf"] + 8, P["hood"] + 1, 8, 3, 1, "$body.shade", stroke="none")
    r.rrect(-hx + 8, -H + 14, 26, 18, 2, "$window")
    cx, cy = -38, (-H - 48) / 2 - 1
    r.poly(cross(cx, cy, 13, 4.5), "$red")
    r.poly(rect(hx - 9, P["hood"] + 8, hx - 2, P["hood"] + 16), "$lamp")
    r.poly(rect(-hx + 2, -36, -hx + 7, -26), "$red")
    r.rrect(hx - 15, -sill - 7, 14, 8, 2, "$metal")
    r.rrect(-hx - 1, -sill - 7, 12, 8, 2, "$metal")
    w2 = W / 2
    r.draw("front")
    fhull = fillet([(-w2 + 2, -sill), (-w2 + 1, -P["cab"]), (-w2, -P["cab"] - 3), (-w2, -H), (w2, -H),
                    (w2, -P["cab"] - 3), (w2 - 1, -P["cab"]), (w2 - 2, -sill)], [2, 0, 0, 4, 4, 0, 0, 2])
    r.poly(fhull, "$body")
    for pc in pieces(fhull, rect(-w2 - 5, -sill - 12, w2 + 5, -sill + 5)):
        r.poly(pc, "$body.shade", stroke="none")
    r.poly(rect(-w2 + 7, -P["cab"] + 3, w2 - 7, P["hood"] - 2), "$window")
    r.poly([(-w2 + 14, -P["cab"] + 5), (-w2 + 20, -P["cab"] + 5), (-w2 + 12, P["hood"] - 5),
            (-w2 + 6 + 3, P["hood"] - 5)], "#ffffff", stroke="none", opacity=0.7)
    r.poly(cross(0, (-H - P["cab"]) / 2, 9, 3.2), "$red")
    r.poly(rect(-w2 + 1, -46, w2 - 1, -41), "$red")
    r.rrect(-15, -36, 30, 10, 1.5, "$grille")
    r.rrect(-w2 + 5, -38, 12, 7, 1.5, "$lamp")
    r.rrect(w2 - 17, -38, 12, 7, 1.5, "$lamp")
    r.rrect(-w2 + 2, -sill - 7, W - 4, 8, 2, "$metal")
    r.rrect(-8, -sill - 6, 16, 5, 1, "$plate")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        R = P["R"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.55, "$metal")
        r.circle(wx, wy, R * 0.2, "$metal.shade", stroke="none")
        fx = (-1 if k == 1 else 1) * (w2 - 12)
        r.draw("front").rrect(fx - 6, -sill - 2, 12, sill + 2, 2, "$tyre").draw()
    draw_lights(r, J, P, "professional")


COLOURS = {
    "rounded": {"body": "#f4f6f9", "red": "#e8443a", "blue": "#3d8bff", "window": "#bfe3ff", "tyre": "#555a63",
                "hub": "#d7dde4", "lamp": "#ffd23f", "grille": "#9aa3ad", "line": "#2f3a48"},
    "simple": {"body": "#eef1f5", "red": "#e8443a", "blue": "#3d8bff", "window": "#bfe3ff", "tyre": "#575d68",
               "metal": "#b8c4d2", "lamp": "#ffd23f", "grille": "#9aa3ad", "line": "#4a5563"},
    "professional": {"body": "#eceff2", "red": "#c94a3f", "blue": "#3a7cc4", "window": "#a9cbe8",
                     "tyre": "#555a63", "metal": "#c4cad1", "lamp": "#e2b843", "grille": "#7d848e",
                     "plate": "#f8efdc", "line": "#3d4550"},
}
GLOW = {"rounded": ("#ff5a44", "#4d9bff"), "simple": ("#ff5a44", "#4d9bff"), "professional": ("#e8604f", "#5b9be0")}
GLOW_R = {"rounded": 0.85, "simple": 0.85, "professional": 0.75}
GLOW_RAYS = {"rounded": 8, "simple": 8, "professional": 12}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft toy van hull with chunky wheels, a round red-cross badge and round lamps",
        "simple": "crisp blocks with small corners, cut wheel arches and one straight shade cut",
        "professional": "a real-ratio box van with door creases, a rear box window, a lower shade band and glass "
                        "gloss"}


def build(style: str) -> Rig:
    """One style of the ambulance: the shared skeleton and metadata, that style's drawing, views and states."""
    P = dict(PROPS[style])
    P["bw"], P["bh"] = BEACON[style]
    J = joints(P)
    r = Rig("Ambulance", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("front", {"body": {"swap": "front"}, "wheel_1": {"swap": "front", "z": -1},
                     "wheel_2": {"swap": "front", "z": -1}, "lights": {"swap": "front"}})
    r.state("off", {"lights": {"swap": "plain"}})
    r.state("on", {"lights": {"swap": "on"}})
    r.state("off@front", {"lights": {"swap": "front"}})
    r.state("on@front", {"lights": {"swap": "on@front"}})
    bw, bh = BEACON[style]
    side, front = beacon_spots(P, "side"), beacon_spots(P, "front")
    for i, (pid, col) in enumerate((("glow", GLOW[style][0]), ("glow_2", GLOW[style][1]))):
        r.glow(side[i], bw * GLOW_R[style], col, states=("on",), rays=GLOW_RAYS[style], parent="body", z=-5, pid=pid)
        r.glow(front[i], bw * GLOW_R[style], col, states=("on",), rays=GLOW_RAYS[style], pid=pid, view="front")
    r.data["description"] = (f"{style.capitalize()} white box ambulance, side view facing right: {LOOK[style]}; red "
                             "stripe and red cross, red and blue roof beacons; front view; drives with rolling "
                             "wheels; states off / on (beacons lit and glowing, flicker).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "ambulance"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"ambulance-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
