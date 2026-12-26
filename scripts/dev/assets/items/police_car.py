#!/usr/bin/env python3
"""Police car in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the car's shell) + wheel_1 (rear) / wheel_2 (front), each joint at its axle so the
  wheels roll in the drive clip + lightbar (roof light bar: off = dim beacons, on = lit red / blue); two glows
  (glow = red beacon, glow_2 = blue beacon) in state on, flicker wavers them;
- ``PROPS``: proportions per style (length, cabin, wheel size and x, front-view half widths);
- ``draw_<style>(r, J, P)``: that style's own shapes (side + front);
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states off / on.

    python scripts/dev/assets/items/police_car.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/police_car.py --style simple --save

Drawn side, facing right: a white saloon with a blue side stripe, a gold badge on the front door and a light bar
on the roof (red beacon at the rear, blue at the front). Front view: the nose, windscreen, headlights, grille and
the light bar across the roof (red on the viewer's left, blue on the right). Styles: rounded = one soft toy hull,
big wheels in front of it, flat; simple = straight-sided hull with faceted wheel arches and one straight-chord
shade; professional = real-ratio saloon contour, door creases, bumpers, rims with spokes, shade + gloss.
Rig coords: y down, ground at y 0, x 0 under the centre; light top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, fillet, shade_split, soft, split_pieces  # noqa: E402

META = dict(id="police_car", name="police car", emoji="1F693", group="travel_places", subgroup="transport-ground",
            tags=["police car", "police", "patrol car", "cop car", "emergency", "vehicle", "car", "siren"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 160, "w": 490, "d": 190}, drawn="side",
            main="body", tier=1, aliases=["patrol car", "squad car", "cop car"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", 1, "wheel_1"), "wheel_2": ("body", 1, "wheel_2"),
            "lightbar": ("body", 2, None)}

PROPS = {
    "rounded": {"L": 136, "R": 23, "wx": 70, "belt": -58, "roof": -96, "rr": -50, "rf": 30, "cr": -68, "cf": 56,
                "bar": (-34, 14, 11), "fw": 62, "fc": 44, "fwh": 46},
    "simple": {"L": 136, "R": 21, "wx": 78, "belt": -56, "roof": -94, "rr": -52, "rf": 30, "cr": -72, "cf": 60,
               "bar": (-34, 14, 10), "fw": 61, "fc": 43, "fwh": 47},
    "professional": {"L": 152, "R": 22, "wx": 94, "belt": -56, "roof": -93, "rr": -56, "rf": 30, "cr": -78,
                     "cf": 68, "bar": (-34, 12, 11), "fw": 59, "fc": 42, "fwh": 46},
}


def joints(P):
    x0, x1, h = P["bar"]
    return {"body": (0.0, 0.0), "wheel_1": (-P["wx"], -P["R"]), "wheel_2": (P["wx"], -P["R"]),
            "lightbar": ((x0 + x1) / 2, P["roof"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def arch(cx, cy, rad, y_bot, n):
    """Wheel arch round the axle (cx, cy): ``n`` facets from where the circle of radius ``rad`` meets the body's
    bottom line y_bot at the front, over the top, to the rear."""
    a0 = math.asin(max(-1.0, min(1.0, (y_bot - cy) / rad)))
    out = []
    for i in range(n + 1):
        t = a0 + (-math.pi - 2 * a0) * i / n
        out.append([round(cx + rad * math.cos(t), 2), round(cy + rad * math.sin(t), 2)])
    return out


def bottom_with_arches(P, y_bot, rad, n):
    """Bottom line from the front (x > 0) to the rear, with an arch over each wheel."""
    pts = []
    for cx in (P["wx"], -P["wx"]):
        pts += arch(cx, -P["R"], rad, y_bot, n)
    return pts


def lamp_colours(lit):
    return ("$beacon_r", "$beacon_b") if lit else ("$beacon_r.shade", "$beacon_b.shade")


def hull_rounded(P):
    L, belt, roof = P["L"], P["belt"], P["roof"]
    return soft([[-L, -18], [-L, belt + 8], [P["cr"], belt - 2], [P["rr"], roof], [P["rf"], roof],
                 [P["cf"], belt - 2], [L, belt + 10], [L, -18], [L - 10, -10], [-L + 10, -10]],
                [14, 14, 10, 16, 16, 10, 16, 14, 4, 4], count=48)


def lightbar_rounded(r, P, front=False, lit=False):
    x0, x1, h = P["bar"]
    roof = P["roof"]
    red, blue = lamp_colours(lit)
    if front:
        w = P["fc"] - 6
        r.rrect(-w, roof - h, 2 * w, h + 3, h / 2, "$bar")
        r.rrect(-w + 3, roof - h + 2.5, w - 5, h - 4, (h - 4) / 2, red, stroke="none")
        r.rrect(2, roof - h + 2.5, w - 5, h - 4, (h - 4) / 2, blue, stroke="none")
    else:
        r.rrect(x0, roof - h, x1 - x0, h + 3, h / 2, "$bar")
        m = (x0 + x1) / 2
        r.rrect(x0 + 3, roof - h + 2.5, m - x0 - 5, h - 4, (h - 4) / 2, red, stroke="none")
        r.rrect(m + 2, roof - h + 2.5, x1 - m - 5, h - 4, (h - 4) / 2, blue, stroke="none")


def draw_rounded(r, J, P):
    L, R, belt, roof = P["L"], P["R"], P["belt"], P["roof"]
    part(r, J, "body")
    r.poly(hull_rounded(P), "$body", smooth=True)
    r.poly(soft([[P["cr"] + 12, belt - 4], [P["rr"] + 6, roof + 8], [-8, roof + 8], [-8, belt - 4]], 5, count=20),
           "$window", smooth=True, stroke="none")
    r.poly(soft([[0, roof + 8], [P["rf"] - 4, roof + 8], [P["cf"] - 12, belt - 4], [0, belt - 4]], 5, count=20),
           "$window", smooth=True, stroke="none")
    r.rrect(-L + 6, -42, 2 * L - 12, 11, 5, "$stripe", stroke="none")
    r.poly(soft([[6, -54], [22, -54], [22, -48], [14, -44], [6, -48]], 2.5, count=16), "$badge", smooth=True,
           stroke="none")
    r.ellipse(L - 6, -50, 5, 5.5, "$lamp", stroke="none")
    r.ellipse(-L + 6, -50, 4.5, 5.5, "$tail", stroke="none")
    r.rrect(-L + 8, -24, 2 * L - 16, 9, 4.5, "$body.shade", stroke="none")
    r.draw("front")
    fw, fc = P["fw"], P["fc"]
    r.poly(soft([[-fw, -16], [-fw, belt + 6], [-fc - 4, belt - 2], [-fc, roof], [fc, roof], [fc + 4, belt - 2],
                 [fw, belt + 6], [fw, -16], [fw - 8, -10], [-fw + 8, -10]], [12, 12, 8, 12, 12, 8, 12, 12, 4, 4],
                count=44), "$body", smooth=True)
    r.poly(soft([[-fc + 2, belt - 4], [-fc + 6, roof + 8], [fc - 6, roof + 8], [fc - 2, belt - 4]], 5, count=20),
           "$window", smooth=True, stroke="none")
    r.rrect(-16, -46, 32, 11, 5, "$grille", stroke="none")
    for s in (-1, 1):
        r.ellipse(s * (fw - 13), -42, 7, 6, "$lamp", stroke="none")
    r.rrect(-fw + 6, -26, 2 * fw - 12, 10, 5, "$stripe", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.48, "$hub", stroke="none")
        r.circle(wx, wy, R * 0.16, "$hub.shade", stroke="none")
        s = -1 if k == 1 else 1
        r.draw("front").rrect(s * P["fwh"] - 8, -18, 16, 18, 6, "$tyre").draw()
    part(r, J, "lightbar")
    lightbar_rounded(r, P)
    r.draw("on")
    lightbar_rounded(r, P, lit=True)
    r.draw("front")
    lightbar_rounded(r, P, front=True)
    r.draw("on@front")
    lightbar_rounded(r, P, front=True, lit=True)
    r.draw()


def hull_simple(P):
    L, belt, roof = P["L"], P["belt"], P["roof"]
    top = [[-L + 6, -14], [-L, -22], [-L, belt + 6], [-L + 6, belt], [P["cr"], belt - 4], [P["rr"], roof + 2],
           [P["rr"] + 6, roof], [P["rf"] - 6, roof], [P["rf"], roof + 2], [P["cf"], belt - 4],
           [L - 10, belt + 2], [L, belt + 10], [L, -22], [L - 6, -14]]
    return top + bottom_with_arches(P, -14, P["R"] + 3, 6)


def lightbar_simple(r, P, front=False, lit=False):
    x0, x1, h = P["bar"]
    roof = P["roof"]
    red, blue = lamp_colours(lit)
    if front:
        x0, x1 = -P["fc"] + 6, P["fc"] - 6
    m = (x0 + x1) / 2
    r.poly([[x0 + 2, roof - h], [x1 - 2, roof - h], [x1, roof - h + 3], [x1, roof + 2], [x0, roof + 2],
            [x0, roof - h + 3]], "$bar")
    r.rect(x0 + 3, roof - h + 2.5, m - x0 - 4.5, h - 4.5, red, r=0.8, stroke="none")
    r.rect(m + 1.5, roof - h + 2.5, x1 - m - 4.5, h - 4.5, blue, r=0.8, stroke="none")


def draw_simple(r, J, P):
    L, R, belt, roof = P["L"], P["R"], P["belt"], P["roof"]
    part(r, J, "body")
    hull = hull_simple(P)
    r.poly(hull, "$body")
    _, dark = shade_split(hull, [-L - 4, -20], [L + 4, -34], least=6)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$body.shade", stroke="none")
    r.poly([[P["cr"] + 12, belt - 4], [P["rr"] + 4, roof + 7], [-8, roof + 7], [-8, belt - 4]], "$window",
           stroke="none")
    r.poly([[0, roof + 7], [P["rf"] - 4, roof + 7], [P["cf"] - 11, belt - 4], [0, belt - 4]], "$window",
           stroke="none")
    r.poly([[-L + 4, -53], [L - 4, -53], [L - 4, -46], [-L + 4, -46]], "$stripe", stroke="none")
    r.poly([[6, -40], [22, -40], [22, -34], [14, -29], [6, -34]], "$badge", stroke="none")
    r.rect(L - 10, -54, 8, 9, "$lamp", r=0.8, stroke="none")
    r.rect(-L + 2, -54, 7, 9, "$tail", r=0.8, stroke="none")
    r.draw("front")
    fw, fc = P["fw"], P["fc"]
    fr = [[-fw + 4, -12], [-fw, -20], [-fw, belt + 4], [-fw + 6, belt - 2], [-fc - 4, belt - 4], [-fc, roof + 2],
          [-fc + 4, roof], [fc - 4, roof], [fc, roof + 2], [fc + 4, belt - 4], [fw - 6, belt - 2], [fw, belt + 4],
          [fw, -20], [fw - 4, -12]]
    r.poly(fr, "$body")
    _, dark = shade_split(fr, [-fw - 2, -18], [fw + 2, -36], least=6)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$body.shade", stroke="none")
    r.poly([[-fc + 1, belt - 4], [-fc + 5, roof + 7], [fc - 5, roof + 7], [fc - 1, belt - 4]], "$window",
           stroke="none")
    r.rect(-16, -48, 32, 11, "$grille", r=1.5, stroke="none")
    for s in (-1, 1):
        r.rect(s * (fw - 13) - 7, -48, 14, 10, "$lamp", r=1.5, stroke="none")
    r.rect(-fw + 4, -28, 2 * fw - 8, 9, "$stripe", r=0.8, stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.5, "$hub", stroke="none")
        r.circle(wx, wy, R * 0.3, "$hub.shade", stroke="none")
        s = -1 if k == 1 else 1
        r.draw("front").rect(s * P["fwh"] - 8, -17, 16, 17, "$tyre", r=2).draw()
    part(r, J, "lightbar")
    lightbar_simple(r, P)
    r.draw("on")
    lightbar_simple(r, P, lit=True)
    r.draw("front")
    lightbar_simple(r, P, front=True)
    r.draw("on@front")
    lightbar_simple(r, P, front=True, lit=True)
    r.draw()


def hull_professional(P):
    L, belt, roof = P["L"], P["belt"], P["roof"]
    top = [[-L + 6, -14], [-L, -22], [-L - 2, -40], [-L, belt + 2], [-L + 30, belt - 2], [P["cr"], belt - 6],
           [P["rr"], roof + 2], [P["rr"] + 8, roof], [P["rf"] - 8, roof], [P["rf"], roof + 3], [P["cf"], belt - 6],
           [L - 30, belt], [L - 6, belt + 6], [L, belt + 16], [L, -22], [L - 6, -14]]
    return fillet(top, [3, 4, 6, 6, 6, 3, 10, 6, 6, 8, 3, 8, 6, 4, 4, 3], n=3) + \
        bottom_with_arches(P, -14, P["R"] + 3, 10)


def lightbar_professional(r, P, front=False, lit=False):
    x0, x1, h = P["bar"]
    roof = P["roof"]
    red, blue = lamp_colours(lit)
    if front:
        x0, x1 = -P["fc"] + 4, P["fc"] - 4
    m = (x0 + x1) / 2
    r.rect(x0 + 6, roof - 3, x1 - x0 - 12, 4, "$bar.shade", r=1, stroke="none")
    r.rrect(x0, roof - h - 1, x1 - x0, h, 2.5, "$bar")
    r.rrect(x0 + 2, roof - h + 1, m - x0 - 3, h - 4, 2, red)
    r.rrect(m + 1, roof - h + 1, x1 - m - 3, h - 4, 2, blue)
    r.rrect(x0 + 5, roof - h + 2.5, (m - x0) * 0.35, 2, 1, "#ffffff", stroke="none", opacity=0.7)


def draw_professional(r, J, P):
    L, R, belt, roof = P["L"], P["R"], P["belt"], P["roof"]
    part(r, J, "body")
    hull = hull_professional(P)
    r.poly(hull, "$body")
    _, dark = shade_split(hull, [-L - 4, -25], [L + 4, -25], least=4)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$body.shade", stroke="none")
    r.poly([[P["cr"] + 14, belt - 7], [P["rr"] + 5, roof + 6], [-12, roof + 6], [-12, belt - 7]], "$window")
    r.poly([[-6, roof + 6], [P["rf"] - 4, roof + 6], [P["cf"] - 14, belt - 7], [-6, belt - 7]], "$window")
    r.poly([[P["rf"] - 10, roof + 8], [P["rf"] - 4, roof + 8], [P["cf"] - 22, belt - 9], [P["cf"] - 30, belt - 9]],
           "#ffffff", stroke="none", opacity=0.6)
    r.poly([[-L + 4, -54], [L - 3, -54], [L - 2, -47], [-L + 3, -47]], "$stripe")
    for x in (-14, 52):
        r.rect(x - 2, belt - 6, 4, 42, "$body.shade", stroke="none")
    r.rect(-46, -44, 11, 4, "$metal.shade", r=1.5, stroke="none")
    r.rect(22, -44, 11, 4, "$metal.shade", r=1.5, stroke="none")
    r.poly([[2, -42], [16, -42], [16, -36], [9, -32], [2, -36]], "$badge")
    r.rrect(L - 9, -54, 8, 8, 2, "$badge")
    r.rrect(-L - 1, -54, 7, 9, 2, "$tail")
    r.rrect(L - 14, -26, 16, 8, 3, "$metal")
    r.rrect(-L - 2, -26, 16, 8, 3, "$metal")
    r.draw("front")
    fw, fc = P["fw"], P["fc"]
    fr = fillet([[-fw + 4, -12], [-fw, -20], [-fw, belt + 6], [-fw + 4, belt], [-fc - 6, belt - 6],
                 [-fc, roof + 2], [-fc + 6, roof], [fc - 6, roof], [fc, roof + 2], [fc + 6, belt - 6],
                 [fw - 4, belt], [fw, belt + 6], [fw, -20], [fw - 4, -12]], 3, n=3)
    r.poly(fr, "$body")
    _, dark = shade_split(fr, [-fw - 2, -24], [fw + 2, -24], least=4)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$body.shade", stroke="none")
    r.poly([[-fc + 1, belt - 7], [-fc + 6, roof + 6], [fc - 6, roof + 6], [fc - 1, belt - 7]], "$window")
    r.poly([[-fc + 10, roof + 8], [-fc + 16, roof + 8], [-fc + 9, belt - 9], [-fc + 3, belt - 9]], "#ffffff",
           stroke="none", opacity=0.6)
    r.rrect(-18, -50, 36, 11, 2, "$grille")
    for s in (-1, 1):
        r.rrect(s * (fw - 12) - 8, -50, 16, 9, 2, "$badge")
    r.rrect(-fw + 2, -30, 2 * fw - 4, 8, 3, "$metal")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.6, "$hub")
        for a in range(5):
            t = math.radians(a * 72 - 90)
            c, s_ = math.cos(t), math.sin(t)
            r.poly([[wx + c * 3 - s_ * 2, wy + s_ * 3 + c * 2], [wx + c * R * 0.52 - s_ * 2.8, wy + s_ * R * 0.52 + c * 2.8],
                    [wx + c * R * 0.52 + s_ * 2.8, wy + s_ * R * 0.52 - c * 2.8], [wx + c * 3 + s_ * 2, wy + s_ * 3 - c * 2]],
                   "$hub.shade", stroke="none")
        r.circle(wx, wy, R * 0.2, "$hub", stroke="none")
        r.ellipse(wx - R * 0.3, wy - R * 0.34, R * 0.22, R * 0.1, "#ffffff", rotate=-40, stroke="none",
                  opacity=0.8)
        s = -1 if k == 1 else 1
        r.draw("front").rrect(s * P["fwh"] - 8, -17, 16, 17, 2, "$tyre").draw()
    part(r, J, "lightbar")
    lightbar_professional(r, P)
    r.draw("on")
    lightbar_professional(r, P, lit=True)
    r.draw("front")
    lightbar_professional(r, P, front=True)
    r.draw("on@front")
    lightbar_professional(r, P, front=True, lit=True)
    r.draw()


COLOURS = {
    "rounded": {"body": "#f6f8fb", "window": "#bfe3ff", "stripe": "#3d8bff", "badge": "#f0b040", "bar": "#555a63",
                "beacon_r": "#e8443a", "beacon_b": "#3d8bff", "lamp": "#ffd23f", "tail": "#e8443a",
                "grille": "#4a4f5a", "tyre": "#555a63", "hub": "#d7dde4", "line": "#1d2e4f"},
    "simple": {"body": "#f4f6f9", "window": "#bfe3ff", "stripe": "#3d8bff", "badge": "#ffd23f", "bar": "#575d68",
               "beacon_r": "#e8443a", "beacon_b": "#3d8bff", "lamp": "#ffd23f", "tail": "#e8443a",
               "grille": "#575d68", "tyre": "#575d68", "hub": "#b8c4d2", "line": "#3a4a68"},
    "professional": {"body": "#f2f4f7", "window": "#b9d6ee", "stripe": "#2c4c7c", "badge": "#e2b843",
                     "bar": "#555a63", "beacon_r": "#c94a3f", "beacon_b": "#3a7cc4", 
                     "tail": "#c94a3f", "grille": "#555a63", "tyre": "#555a63", "hub": "#c4cad1",
                     "metal": "#c4cad1", "line": "#2f3a48"},
}
GLOW_R = {"rounded": 14, "simple": 13, "professional": 11}
GLOW_RAYS = {"rounded": 8, "simple": 8, "professional": 12}
GLOW_C = {"rounded": ("#ff5a4a", "#4a9bff"), "simple": ("#ff5a4a", "#4a9bff"),
          "professional": ("#e0574b", "#4f8fd6")}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft white toy car with big round wheels, a blue stripe and a gold badge",
        "simple": "a straight-sided white car with faceted wheel arches, a blue stripe, a gold badge and one "
                  "straight shade cut",
        "professional": "a real-ratio white saloon with a navy side stripe, a gold door badge, bumpers, spoked "
                        "rims and door creases"}


def build(style: str) -> Rig:
    """One style of the police car: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Police car", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.view("front", {"body": {"swap": "front"}, "wheel_1": {"swap": "front", "z": -1},
                     "wheel_2": {"swap": "front", "z": -1}, "lightbar": {"swap": "front"}})
    r.state("off", {"lightbar": {"swap": "plain"}})
    r.state("on", {"lightbar": {"swap": "on"}})
    r.state("off@front", {"lightbar": {"swap": "front"}})
    r.state("on@front", {"lightbar": {"swap": "on@front"}})
    x0, x1, h = P["bar"]
    y = P["roof"] - h / 2
    side = {"glow": (x0 + (x1 - x0) * 0.25, y), "glow_2": (x0 + (x1 - x0) * 0.75, y)}
    fx = (P["fc"] - 6) / 2
    front = {"glow": (-fx, y), "glow_2": (fx, y)}
    for pid, col in zip(("glow", "glow_2"), GLOW_C[style]):
        r.glow(side[pid], GLOW_R[style], col, states=("on",), rays=GLOW_RAYS[style], parent="lightbar", z=-5,
               pid=pid)
        r.glow(front[pid], GLOW_R[style], col, states=("on",), rays=GLOW_RAYS[style], pid=pid, view="front")
    r.data["description"] = (f"{style.capitalize()} police car, side view facing right: {LOOK[style]}; roof light "
                             "bar with a red and a blue beacon; front view; wheels roll in the drive clip; states "
                             "off / on (beacons lit and glowing, flicker wavers them).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "batch9", "police_car"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"police_car-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
