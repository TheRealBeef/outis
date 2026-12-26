#!/usr/bin/env python3
"""The automobile in every style (rounded, simple, professional) from ONE structure (the asset prompt's
layout): SKELETON (body + two wheels, the same in every style), PROPS per style (length, height, wheel size,
cabin), draw_<style>(r, J, P), build(style).

    python scripts/dev/assets/automobile.py                       # every style: check sheets (no save)
    python scripts/dev/assets/automobile.py --style simple --save # check, and save when the self-check is clear

Rig coords face right, y down, ground at y 0, x 0 under the body centre. Side view drawn; front view as swaps.
Real size 1.5 m tall, 4.2 m long, 1.8 m wide (a small family hatchback).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="automobile", name="automobile", emoji="1F697", group="travel_places", subgroup="transport-ground",
            tags=["car", "automobile", "vehicle", "transport", "road"], kind="vehicle", template="vehicle_wheeled",
            size_cm={"h": 150, "w": 420, "d": 180}, drawn="side", main="body", tier=1,
            aliases=["car", "hatchback"])

SKELETON = {"body": (None, 0), "wheel_1": ("body", -1), "wheel_2": ("body", -1)}
PROPS = {
    "rounded": {"L": 246, "H": 108, "R": 26, "base": 76, "sill": 17, "belt": 62, "cab0": -72, "cab1": 24,
                "ws": 58, "rear": -98, "W": 126},
    "simple": {"L": 236, "H": 104, "R": 25, "base": 72, "sill": 16, "belt": 58, "cab0": -78, "cab1": 22,
               "ws": 56, "rear": -98, "W": 124},
    "professional": {"L": 260, "H": 100, "R": 23, "base": 80, "sill": 15, "belt": 58, "cab0": -70, "cab1": 22,
                     "ws": 56, "rear": -108, "W": 120},
}


def joints(P):
    """Joint positions from the proportions: body centre, wheel axles."""
    return {"body": (0, -P["H"] * 0.45), "wheel_1": (-P["base"], -P["R"]), "wheel_2": (P["base"], -P["R"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def arch(cx, cy, rad, step=20):
    """Wheel-arch points from the rear (left) round over the top to the front, as the body outline runs."""
    return [[cx - rad * math.cos(math.radians(t)), cy - rad * math.sin(math.radians(t))]
            for t in range(0, 181, step)]


def body_outline(P, nose=0.0, tailp=0.0, arch_gap=3, step=20, cowl=False):
    """The side silhouette (rear bottom -> roof -> front bottom); arches cut round the wheels."""
    L, H, R, b = P["L"], P["H"], P["R"], P["base"]
    hx, sill, belt = L / 2, P["sill"], P["belt"]
    ar = R + arch_gap
    pts = [[-hx + 6, -sill + 4], [-hx, -sill - 6], [-hx, -belt + 4 + tailp], [-hx + 4, -belt - 2],
           [P["rear"] + 2, -belt - 6], [P["cab0"], -H + 2], [P["cab0"] + 8, -H], [P["cab1"], -H],
           [P["cab1"] + 8, -H + 3]] + (
        [[P["ws"] - 3, -belt - 4], [P["ws"] + 3, -belt - 1.5], [P["ws"] + 12, -belt]] if cowl
        else [[P["ws"], -belt - 2]]) + [[hx - 14, -belt + 4], [hx - 3, -belt + 10 + nose],
           [hx, -sill - 8], [hx - 6, -sill + 4]]
    front = [[p[0], p[1]] for p in arch(b, -R, ar, step)][::-1]
    rear = [[p[0], p[1]] for p in arch(-b, -R, ar, step)][::-1]
    bottom = [[b + ar, -sill + 4]] + front + [[b - ar, -sill + 4], [-b + ar, -sill + 4]] + rear + [[-b - ar, -sill + 4]]
    return pts + bottom


def front_view(r, wheel_z=-1):
    return r.view("front", {"body": {"swap": "front"}, "wheel_1": {"swap": "front", "z": wheel_z},
                            "wheel_2": {"swap": "front", "z": wheel_z}})


def draw_simple(r, J, P):
    L, H, R, b = P["L"], P["H"], P["R"], P["base"]
    hx, sill, belt = L / 2, P["sill"], P["belt"]
    part(r, J, "body").poly(body_outline(P, arch_gap=3, step=30), "$body")
    r.poly([[-hx + 2, -sill - 10], [-b - R - 4, -sill - 10], [-b - R - 3, -sill + 2], [-hx + 6, -sill + 2]],
           "$body.shade", stroke="none")
    r.poly([[-b + R + 4, -sill - 10], [b - R - 4, -sill - 10], [b - R - 3, -sill + 2], [-b + R + 3, -sill + 2]],
           "$body.shade", stroke="none")
    r.poly([[b + R + 4, -sill - 10], [hx - 2, -sill - 10], [hx - 6, -sill + 2], [b + R + 3, -sill + 2]],
           "$body.shade", stroke="none")
    top = -H + 8
    r.poly([[P["rear"] + 14, -belt - 6], [P["cab0"] + 7, top], [-12, top], [-12, -belt - 6]], "$window",
           stroke="none")
    r.poly([[-4, top], [P["cab1"] + 2, top], [P["ws"] - 12, -belt - 6], [-4, -belt - 6]], "$window",
           stroke="none")
    r.poly([[hx - 15, -sill - 8], [hx - 3, -sill - 8], [hx - 6, -sill + 1], [hx - 15, -sill + 1]], "$metal",
           stroke="none")
    r.poly([[-hx + 3, -sill - 8], [-hx + 15, -sill - 8], [-hx + 15, -sill + 1], [-hx + 6, -sill + 1]], "$metal",
           stroke="none")
    r.poly([[hx - 15, -belt + 8], [hx - 6, -belt + 11], [hx - 5, -belt + 19], [hx - 15, -belt + 17]], "$lamp",
           stroke="none")
    r.poly([[-hx + 4, -belt + 6], [-hx + 11, -belt + 6], [-hx + 11, -belt + 16], [-hx + 4, -belt + 16]], "$tail",
           stroke="none")
    r.rrect(-14, -belt + 4, 12, 5, 0.6, "$body.shade", stroke="none")
    W = P["W"]
    w2 = W / 2
    r.draw("front").poly([[-w2 + 3, -sill + 4], [-w2, -sill - 6], [-w2, -belt + 4], [-w2 + 4, -belt - 2],
                          [-w2 + 16, -belt - 6], [-w2 + 24, -H + 2], [-w2 + 30, -H], [w2 - 30, -H],
                          [w2 - 24, -H + 2], [w2 - 16, -belt - 6], [w2 - 4, -belt - 2], [w2, -belt + 4],
                          [w2, -sill - 6], [w2 - 3, -sill + 4]], "$body")
    r.poly([[-w2 + 22, -belt - 6], [-w2 + 30, top], [w2 - 30, top], [w2 - 22, -belt - 6]], "$window",
           stroke="none")
    r.poly([[-w2 + 2, -sill - 10], [w2 - 2, -sill - 10], [w2 - 3, -sill + 2], [-w2 + 3, -sill + 2]],
           "$body.shade", stroke="none")
    r.rrect(-w2 + 4, -sill - 9, W - 8, 9, 1.4, "$metal", stroke="none")
    r.rrect(-22, -belt + 10, 44, 12, 1.8, "$grille", stroke="none")
    r.rrect(-w2 + 6, -belt + 8, 18, 10, 1.4, "$lamp", stroke="none")
    r.rrect(w2 - 24, -belt + 8, 18, 10, 1.4, "$lamp", stroke="none")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.52, "$metal", stroke="none")
        r.rrect(wx - R * 0.36, wy - R * 0.08, R * 0.72, R * 0.16, 0.5, "$metal.shade", stroke="none")
        r.rrect(wx - R * 0.08, wy - R * 0.36, R * 0.16, R * 0.72, 0.5, "$metal.shade", stroke="none")
        fx = s * (W / 2 - 14)
        r.draw("front").rrect(fx - 9, -sill - 2, 18, sill + 2, 2, "$tyre").draw()


def draw_professional(r, J, P):
    L, H, R, b = P["L"], P["H"], P["R"], P["base"]
    hx, sill, belt = L / 2, P["sill"], P["belt"]
    part(r, J, "body").poly(body_outline(P, nose=1, arch_gap=3, step=20), "$body")
    r.poly([[-hx, -sill - 12], [-b - R - 4, -sill - 12], [-b - R - 3, -sill + 3], [-hx + 6, -sill + 4]],
           "$body.shade", stroke="none")
    r.poly([[-b + R + 4, -sill - 12], [b - R - 4, -sill - 12], [b - R - 3, -sill + 4], [-b + R + 3, -sill + 4]],
           "$body.shade", stroke="none")
    r.poly([[b + R + 4, -sill - 12], [hx, -sill - 12], [hx - 6, -sill + 4], [b + R + 3, -sill + 4]],
           "$body.shade", stroke="none")
    r.poly([[-hx + 8, -belt + 1], [P["rear"] + 30, -belt - 3], [P["ws"] - 4, -belt - 3], [P["ws"] - 8, -belt + 1]],
           "$body.light", stroke="none")
    top = -H + 7
    r.poly([[P["rear"] + 12, -belt - 5], [P["cab0"] + 6, top], [-14, top], [-14, -belt - 5]], "$window")
    r.poly([[-6, top], [P["cab1"] + 3, top], [P["ws"] - 10, -belt - 5], [-6, -belt - 5]], "$window")
    r.poly([[P["cab1"] - 8, top + 1], [P["cab1"] - 1, top + 1], [P["ws"] - 30, -belt - 6], [P["ws"] - 37, -belt - 6]],
           "#ffffff", stroke="none", opacity=0.7)
    r.line([[-10, -belt - 4], [-10, -sill - 2]], "$body.shade", 1.8, smooth=False)
    r.rrect(-6, -belt + 5, 12, 4, 1.5, "$body.shade", stroke="none")
    r.poly([[hx - 20, -belt + 8], [hx - 11, -belt + 11], [hx - 10, -belt + 17], [hx - 19, -belt + 15]], "$lamp")
    r.poly([[-hx + 7, -belt + 5], [-hx + 14, -belt + 5], [-hx + 14, -belt + 15], [-hx + 7, -belt + 15]], "$tail")
    r.rrect(hx - 18, -sill - 9, 13, 9, 2, "$metal")
    r.rrect(-hx + 4, -sill - 9, 13, 9, 2, "$metal")
    W = P["W"]
    w2 = W / 2
    r.draw("front").poly([[-w2 + 3, -sill + 4], [-w2, -sill - 6], [-w2, -belt + 4], [-w2 + 5, -belt - 3],
                          [-w2 + 16, -belt - 6], [-w2 + 24, -H + 2], [-w2 + 30, -H], [w2 - 30, -H],
                          [w2 - 24, -H + 2], [w2 - 16, -belt - 6], [w2 - 5, -belt - 3], [w2, -belt + 4],
                          [w2, -sill - 6], [w2 - 3, -sill + 4]], "$body")
    r.poly([[-w2 + 20, -belt - 6], [-w2 + 28, top], [w2 - 28, top], [w2 - 20, -belt - 6]], "$window")
    r.poly([[-w2 + 32, top + 1], [-w2 + 40, top + 1], [-w2 + 32, -belt - 7], [-w2 + 24, -belt - 7]],
           "#ffffff", stroke="none", opacity=0.7)
    r.poly([[-w2, -sill - 12], [w2, -sill - 12], [w2, -sill - 6], [w2 - 3, -sill + 4], [-w2 + 3, -sill + 4],
            [-w2, -sill - 6]], "$body.shade", stroke="none")
    r.poly([[-w2 + 6, -belt - 1], [w2 - 6, -belt - 1], [w2 - 8, -belt + 2], [-w2 + 8, -belt + 2]], "$body.light",
           stroke="none")
    r.rrect(-20, -belt + 10, 40, 10, 2, "$grille")
    r.rrect(-w2 + 5, -belt + 8, 18, 9, 2, "$lamp")
    r.rrect(w2 - 23, -belt + 8, 18, 9, 2, "$lamp")
    r.rrect(-w2 + 3, -sill - 9, W - 6, 9, 2, "$metal")
    r.rrect(-10, -sill - 8, 20, 6, 1, "$plate")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.55, "$metal")
        for i in range(4):
            a = math.radians(45 + 90 * i)
            r.line([[wx + R * 0.16 * math.cos(a), wy - R * 0.16 * math.sin(a)],
                    [wx + R * 0.46 * math.cos(a), wy - R * 0.46 * math.sin(a)]], "$metal.shade", R * 0.12,
                   smooth=False)
        r.ellipse(wx - R * 0.22, wy - R * 0.24, R * 0.14, R * 0.08, "#ffffff", rotate=-35, stroke="none",
                  opacity=0.8)
        fx = s * (w2 - 14)
        r.draw("front").rrect(fx - 8, -sill - 2, 16, sill + 2, 2, "$tyre").draw()


COLOURS = {
    "rounded": {"body": "#e8443a", "window": "#bfe3ff", "tyre": "#575d68", "metal": "#b8c4d2", "lamp": "#ffd23f",
                "tail": "#ff9a2e", "grille": "#575d68", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "window": "#bfe3ff", "tyre": "#575d68", "metal": "#b8c4d2", "lamp": "#ffd23f",
               "tail": "#ff9a2e", "grille": "#575d68", "line": "#891710"},
    "professional": {"body": "#c94a3f", "window": "#b9d6ee", "tyre": "#555a63", "metal": "#c4cad1",
                     "lamp": "#e2b843", "tail": "#d9843a", "grille": "#555a63", "plate": "#f8efdc",
                     "line": "#501d19"},
}
DRAW = {"rounded": None, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 4, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the automobile: the shared skeleton and metadata, that style's drawing."""
    if style == "rounded":
        sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
        import _rounded
        return _rounded.build("automobile")
    P = PROPS[style]
    J = joints(P)
    r = Rig("Automobile", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} red {'bubble car' if style == 'rounded' else 'hatchback'}, side view facing right; "
                             "front view; drives with spinning wheels.")
    return front_view(r)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23c",
                                                  "automobile"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"automobile-{name}-sheet.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
