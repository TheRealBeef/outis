#!/usr/bin/env python3
""""bus" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the hull) + wheel_1 (rear axle) + wheel_2 (front axle) + door (the front folding
  door, hinge on its front edge: folds open with scale_x), the same in every style;
- ``PROPS``: proportions per style (length, height, tyre radius, axles, sill, window band, door, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes (rounded soft toy hull, simple cut-card blocks, professional
  real-ratio city bus) plus the front view;
- ``build(style)``: skeleton + drawing + metadata + front view + states (closed, open) + colour variants.

    python scripts/dev/assets/items/bus.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/bus.py --style simple --save

Vehicle template: drawn side facing right, wheels as parts that spin about their axles (drive clip), front view
as swaps. Real size: a single-deck city bus, 3.1 m tall, 11 m long, 2.55 m wide.
Rig coords: y down, ground at y 0, x 0 under the body centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet  # noqa: E402

META = dict(id="bus", name="bus", emoji="1F68C", group="travel_places", subgroup="transport-ground",
            tags=["bus", "city bus", "coach", "vehicle", "transport", "public transport", "road"], kind="vehicle",
            template="vehicle_wheeled", size_cm={"h": 310, "w": 1100, "d": 255}, drawn="side", main="body",
            tier=1, aliases=["city bus", "coach", "omnibus", "transit bus"])

SKELETON = {"body": (None, 0), "wheel_1": ("body", -1), "wheel_2": ("body", -1), "door": ("body", 3)}

PROPS = {
    "rounded": {"L": 300, "H": 104, "R": 22, "a1": -82, "a2": 66, "sill": 15, "wt": 88, "wb": 56,
                "d0": 94, "d1": 124, "W": 90},
    "simple": {"L": 340, "H": 100, "R": 19, "a1": -100, "a2": 82, "sill": 14, "wt": 86, "wb": 54,
               "d0": 112, "d1": 140, "W": 84},
    "professional": {"L": 380, "H": 100, "R": 17, "a1": -112, "a2": 108, "sill": 12, "wt": 88, "wb": 54,
                     "d0": 136, "d1": 164, "W": 82},
}
OPEN = 0.16


def joints(P):
    return {"body": (0, -P["H"] * 0.45), "wheel_1": (P["a1"], -P["R"]), "wheel_2": (P["a2"], -P["R"]),
            "door": (P["d1"], -P["sill"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def arch(cx, cy, rad, step):
    """Wheel-arch points from the rear round over the top to the front (as a bottom line runs front -> rear,
    reversed by the caller)."""
    return [[cx - rad * math.cos(math.radians(t)), cy - rad * math.sin(math.radians(t))]
            for t in range(0, 181, step)]


def bottom_line(P, gap, step):
    """The hull's bottom edge, front to rear, with both wheel arches cut in."""
    R, sill = P["R"], P["sill"]
    ar = R + gap
    out = []
    for ax in (P["a2"], P["a1"]):
        out += [[ax + ar, -sill]] + arch(ax, -R, ar, step)[::-1] + [[ax - ar, -sill]]
    return out


def panes(x0, x1, n, gap):
    """n equal window panes between x0 and x1 with ``gap`` px pillars: [(x, w), ...]."""
    w = (x1 - x0 - gap * (n - 1)) / n
    return [(x0 + i * (w + gap), w) for i in range(n)]


def draw_rounded(r, J, P):
    L, H, R, sill = P["L"], P["H"], P["R"], P["sill"]
    hx = L / 2
    part(r, J, "body")
    hull = [[-hx, -sill], [-hx, -H], [hx - 10, -H], [hx, -H + 30], [hx, -sill]]
    r.poly(even(fillet(hull, [12, 22, 24, 30, 12], 6), 3), "$body", smooth=True)
    r.rrect(-hx + 8, -sill - 12, L - 16, 11, 5, "$body.shade", stroke="none")
    for x, w in panes(-hx + 14, P["d0"] - 10, 5, 9):
        r.rrect(x, -P["wt"], w, P["wt"] - P["wb"], 8, "$window", stroke="none")
    r.rrect(P["d1"] + 6, -P["wt"], hx - P["d1"] - 12, P["wt"] - P["wb"] + 8, 7, "$window", stroke="none")
    r.rrect(P["d0"], -P["wt"], P["d1"] - P["d0"], P["wt"] - sill - 4, 6, "$inside", stroke="none")
    r.ellipse(hx - 9, -sill - 20, 5, 6, "$lamp", stroke="none")
    r.ellipse(-hx + 8, -sill - 22, 4, 7, "$tail", stroke="none")
    r.rrect(hx - 24, -sill - 10, 21, 9, 4.5, "$bumper", stroke="none")
    r.rrect(-hx + 3, -sill - 10, 20, 9, 4.5, "$bumper", stroke="none")
    W = P["W"]
    w2 = W / 2
    r.draw("front")
    r.poly(even(fillet([[-w2, -sill], [-w2, -H], [w2, -H], [w2, -sill]], [10, 20, 20, 10], 6), 3), "$body",
           smooth=True)
    r.rrect(-w2 + 6, -sill - 12, W - 12, 11, 5, "$body.shade", stroke="none")
    r.rrect(-w2 + 14, -H + 8, W - 28, 10, 5, "$inside", stroke="none")
    r.rrect(-w2 + 8, -H + 23, W - 16, 42, 10, "$window", stroke="none")
    r.circle(-w2 + 14, -sill - 20, 6, "$lamp", stroke="none").circle(w2 - 14, -sill - 20, 6, "$lamp",
                                                                       stroke="none")
    r.rrect(-w2 + 3, -sill - 10, W - 6, 9, 4.5, "$bumper", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        r.part(f"wheel_{k}", [wx, wy], parent="body", std=f"wheel_{k}", z=2)
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.48, "$hub", stroke="none")
        r.capsule([wx - R * 0.3, wy], [wx + R * 0.3, wy], R * 0.19, R * 0.19, "$hub.shade", stroke="none")
        fx = (-1 if k == 1 else 1) * (w2 - 13)
        r.draw("front").rrect(fx - 8, -sill - 6, 16, sill + 6, 5, "$tyre").draw()
    part(r, J, "door")
    x0, x1, top = P["d0"], P["d1"], -P["wt"]
    r.rrect(x0, top, x1 - x0, P["wt"] - sill - 4, 6, "$body", stroke="none")
    r.rrect(x0 + 5, top + 5, x1 - x0 - 10, 26, 4, "$window", stroke="none")
    r.rrect(x0 + 5, top + 36, x1 - x0 - 10, P["wt"] - sill - 4 - 46, 4, "$window", stroke="none")
    r.draw("front").draw()


def draw_simple(r, J, P):
    L, H, R, sill = P["L"], P["H"], P["R"], P["sill"]
    hx = L / 2
    part(r, J, "body")
    top = [[-hx, -sill - 2], [-hx, -H], [hx - 8, -H], [hx, -H + 22], [hx, -sill - 2]]
    hull = top + bottom_line(P, 3, 30)
    r.poly(fillet(hull, [3, 5, 4, 3, 3] + [0] * (len(hull) - 5), 3), "$body")
    a1, a2, ar = P["a1"], P["a2"], R + 3
    for x0, x1 in ((-hx + 2, a1 - ar - 1), (a1 + ar + 1, a2 - ar - 1), (a2 + ar + 1, hx - 3)):
        r.poly([[x0 + 1, -sill - 11], [x1, -sill - 11], [x1, -sill - 1], [x0 + 1, -sill - 1]], "$body.shade", stroke="none")
    for x, w in panes(-hx + 12, P["d0"] - 8, 6, 7):
        r.rrect(x, -P["wt"], w, P["wt"] - P["wb"], 2, "$window", stroke="none")
    r.poly([[P["d1"] + 5, -P["wt"]], [hx - 9, -P["wt"]], [hx - 3, -P["wb"] + 4], [P["d1"] + 5, -P["wb"] + 4]],
           "$window", stroke="none")
    r.rrect(P["d0"], -P["wt"], P["d1"] - P["d0"], P["wt"] - sill - 3, 2, "$inside", stroke="none")
    r.rrect(hx - 11, -sill - 26, 8, 9, 1, "$lamp", stroke="none")
    r.rrect(-hx + 3, -sill - 28, 7, 12, 1, "$tail", stroke="none")
    r.rrect(hx - 18, -sill - 9, 18, 9, 1.5, "$bumper", stroke="none")
    r.rrect(-hx, -sill - 9, 16, 9, 1.5, "$bumper", stroke="none")
    W = P["W"]
    w2 = W / 2
    r.draw("front")
    r.poly(fillet([[-w2, -sill + 2], [-w2, -H], [w2, -H], [w2, -sill + 2]], [3, 6, 6, 3], 3), "$body")
    r.poly([[-w2 + 2, -sill - 11], [w2 - 2, -sill - 11], [w2 - 2, -sill], [-w2 + 2, -sill]], "$body.shade",
           stroke="none")
    r.rrect(-w2 + 12, -H + 7, W - 24, 10, 1.5, "$inside", stroke="none")
    r.poly([[-w2 + 7, -H + 22], [w2 - 7, -H + 22], [w2 - 7, -H + 62], [-w2 + 7, -H + 62]], "$window",
           stroke="none")
    r.rrect(-w2 + 7, -sill - 26, 12, 9, 1.5, "$lamp", stroke="none")
    r.rrect(w2 - 19, -sill - 26, 12, 9, 1.5, "$lamp", stroke="none")
    r.rrect(-w2 + 2, -sill - 10, W - 4, 9, 1.5, "$bumper", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.52, "$hub", stroke="none")
        r.rrect(wx - R * 0.36, wy - R * 0.08, R * 0.72, R * 0.16, 0.5, "$hub.shade", stroke="none")
        r.rrect(wx - R * 0.08, wy - R * 0.36, R * 0.16, R * 0.72, 0.5, "$hub.shade", stroke="none")
        fx = (-1 if k == 1 else 1) * (w2 - 13)
        r.draw("front").rrect(fx - 8, -sill - 4, 16, sill + 4, 2, "$tyre").draw()
    part(r, J, "door")
    x0, x1, top = P["d0"], P["d1"], -P["wt"]
    r.rrect(x0, top, x1 - x0, P["wt"] - sill - 3, 2, "$body", stroke="none")
    r.rrect(x0 + 4, top + 4, x1 - x0 - 8, 26, 1.5, "$window", stroke="none")
    r.rrect(x0 + 4, top + 34, x1 - x0 - 8, P["wt"] - sill - 3 - 42, 1.5, "$window", stroke="none")
    r.draw("front").draw()


def draw_professional(r, J, P):
    L, H, R, sill = P["L"], P["H"], P["R"], P["sill"]
    hx = L / 2
    part(r, J, "body")
    top = [[-hx + 2, -sill - 2], [-hx, -sill - 20], [-hx, -H + 4], [-hx + 6, -H], [hx - 12, -H], [hx - 4, -H + 6],
           [hx, -H + 40], [hx, -sill - 2]]
    hull = top + bottom_line(P, 2.5, 20)
    r.poly(fillet(hull, [2, 0, 4, 4, 6, 6, 3, 2] + [0] * (len(hull) - 8), 4), "$body")
    a1, a2, ar = P["a1"], P["a2"], R + 2.5
    for x0, x1 in ((-hx + 1, a1 - ar - 1), (a1 + ar + 1, a2 - ar - 1), (a2 + ar + 1, hx - 2)):
        r.poly([[x0 + 1, -sill - 13], [x1, -sill - 13], [x1, -sill - 1], [x0 + 1, -sill - 1]], "$body.shade", stroke="none")
    r.poly([[-hx + 6, -H + 3], [hx - 14, -H + 3], [hx - 12, -H + 8], [-hx + 6, -H + 8]], "$body.light",
           stroke="none")
    r.poly([[-hx + 1, -P["wb"] + 10], [P["d0"] - 4, -P["wb"] + 10], [P["d0"] - 4, -P["wb"] + 15],
            [-hx + 1, -P["wb"] + 15]], "$trim", stroke="none")
    for x, w in panes(-hx + 10, P["d0"] - 7, 7, 5):
        r.rrect(x, -P["wt"], w, P["wt"] - P["wb"], 2, "$window")
        r.poly([[x + 4, -P["wt"] + 3], [x + 9, -P["wt"] + 3], [x + 3, -P["wb"] - 4], [x - 1 + 3, -P["wb"] - 4]],
               "#ffffff", stroke="none", opacity=0.55)
    r.poly([[P["d1"] + 4, -P["wt"] - 4], [hx - 9, -P["wt"] - 4], [hx - 1, -P["wb"] + 8], [P["d1"] + 4, -P["wb"] + 8]],
           "$window")
    r.rrect(P["d0"], -P["wt"] - 2, P["d1"] - P["d0"], P["wt"] - sill, 2, "$inside", stroke="none")
    r.rrect(hx - 8, -sill - 24, 7, 8, 1.5, "$lamp")
    r.rrect(-hx + 1, -sill - 30, 5, 14, 1.5, "$tail")
    r.rrect(hx - 22, -sill - 9, 22, 8, 2, "$bumper")
    r.rrect(-hx, -sill - 9, 20, 8, 2, "$bumper")
    W = P["W"]
    w2 = W / 2
    r.draw("front")
    r.poly(fillet([[-w2 + 1, -sill + 2], [-w2, -H + 6], [-w2 + 5, -H], [w2 - 5, -H], [w2, -H + 6],
                   [w2 - 1, -sill + 2]], [2, 4, 3, 3, 4, 2], 4), "$body")
    r.poly([[-w2 + 1, -sill - 13], [w2 - 1, -sill - 13], [w2 - 1, -sill + 2], [-w2 + 1, -sill + 2]], "$body.shade",
           stroke="none")
    r.rrect(-w2 + 9, -H + 5, W - 18, 9, 1.5, "$inside")
    r.rrect(-w2 + 12, -H + 7, W - 24, 5, 1, "$sign", stroke="none")
    r.poly([[-w2 + 5, -H + 18], [w2 - 5, -H + 18], [w2 - 4, -H + 62], [-w2 + 4, -H + 62]], "$window")
    r.poly([[-w2 + 12, -H + 21], [-w2 + 20, -H + 21], [-w2 + 10, -H + 58], [-w2 + 6, -H + 58]], "#ffffff",
           stroke="none", opacity=0.6)
    r.rrect(-w2 + 6, -sill - 26, 12, 8, 2, "$lamp")
    r.rrect(w2 - 18, -sill - 26, 12, 8, 2, "$lamp")
    r.rrect(-12, -sill - 22, 24, 6, 1, "$plate")
    r.rrect(-w2, -sill - 10, W, 8, 2, "$bumper")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.56, "$hub")
        r.circle(wx, wy, R * 0.2, "$hub.shade", stroke="none")
        r.ellipse(wx - R * 0.2, wy - R * 0.28, R * 0.2, R * 0.14, "#ffffff", rotate=-35, stroke="none",
                  opacity=0.8)
        fx = (-1 if k == 1 else 1) * (w2 - 12)
        r.draw("front").rrect(fx - 7, -sill - 3, 14, sill + 3, 2, "$tyre").draw()
    part(r, J, "door")
    x0, x1, top = P["d0"], P["d1"], -P["wt"] - 2
    hgt = P["wt"] - sill
    r.rrect(x0, top, x1 - x0, hgt, 2, "$body")
    r.rrect(x0 + 3, top + 3, (x1 - x0) / 2 - 4.5, hgt - 10, 1.5, "$window")
    r.rrect(x0 + (x1 - x0) / 2 + 1.5, top + 3, (x1 - x0) / 2 - 4.5, hgt - 10, 1.5, "$window")
    r.draw("front").draw()


COLOURS = {
    "rounded": {"body": "#ffd23f", "window": "#bfe3ff", "tyre": "#575d68", "hub": "#d7dde4", "lamp": "#fff3dc",
                "tail": "#e8443a", "bumper": "#9aa3ad", "inside": "#4a4f5a", "line": "#5a4510"},
    "simple": {"body": "#ffd23f", "window": "#bfe3ff", "tyre": "#575d68", "hub": "#b8c4d2", "lamp": "#fff3dc",
               "tail": "#e8443a", "bumper": "#9aa3ad", "inside": "#4a4f5a", "line": "#8c6512"},
    "professional": {"body": "#e2b843", "window": "#b9d6ee", "tyre": "#555a63", "hub": "#c4cad1",
                     "lamp": "#f8efdc", "tail": "#c94a3f", "bumper": "#6b7078", "inside": "#555a63",
                     "sign": "#e2b843", "plate": "#f8efdc", "trim": "#c94a3f", "line": "#5a4518"},
}
VARIANTS = {
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#891710"),
            "professional": ("#c94a3f", "#501d19")},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2e7a38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "white": {"rounded": ("#f4f6f8", "#4a4f5a"), "simple": ("#f4f6f8", "#6b717c"),
              "professional": ("#eef0f2", "#4a4f57")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft toy hull with round-cornered windows and big chunky wheels",
        "simple": "cut-card block hull with crisp windows, cut wheel arches and a straight skirt shade",
        "professional": "real-ratio city bus with a pane row, livery stripe, roof gloss and spoked hubs"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bus", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("front", {"body": {"swap": "front"}, "wheel_1": {"swap": "front", "z": -1},
                     "wheel_2": {"swap": "front", "z": -1}, "door": {"swap": "front"}})
    r.state("closed", {"door": {"scale_x": 1}})
    r.state("open", {"door": {"scale_x": OPEN}})
    r.state("closed@front", {"door": {"swap": "front", "scale_x": 1}})
    r.state("open@front", {"door": {"swap": "front", "scale_x": 1}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} yellow city bus, side view facing right: {LOOK[style]}; front "
                             f"view (windscreen, destination sign, lamps, bumper); colour variants "
                             f"{', '.join(VARIANTS)}. States closed / open fold the front door against its post; "
                             "drives with spinning wheels.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "bus"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bus-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
