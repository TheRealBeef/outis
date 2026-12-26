#!/usr/bin/env python3
""""taxi" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the sedan, pivot at its centre), wheel_1 (rear) / wheel_2 (front) with joints on the
  axles (the drive clip spins them), sign (the roof "for hire" light, pivot at its foot on the roof) and the glow
  part the "on" state shows; the same in every style;
- ``PROPS``: proportions per style (length, roof / belt / sill heights, wheel size, cabin, front width);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded one soft bubble hull with wheels laid on,
  simple crisp cut-card blocks with straight sides, professional a real-ratio three-box sedan contour with a
  shade band and a gloss streak) plus its front view;
- ``build(style)``: skeleton + drawing + metadata + the front view + states (off = the sign dark at rest, on =
  the sign lit with a glow: the taxi is for hire).

    python scripts/dev/assets/items/taxi.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/taxi.py --style simple --save

Drawn side (vehicle template), facing right: a yellow four-door sedan with a black-and-white checker band along
the doors and the roof sign centred over the cabin (x 0, so its glow sits right in the front view too). Rig
coords: y down, ground at y 0, x 0 under the body centre; light from the top left. No text in the drawing.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, soft  # noqa: E402

META = dict(id="taxi", name="taxi", emoji="1F695", group="travel_places", subgroup="transport-ground",
            tags=["taxi", "cab", "taxicab", "car", "vehicle", "transport", "road", "city", "for hire"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 165, "w": 440, "d": 185}, drawn="side",
            main="body", tier=1, aliases=["cab", "taxicab", "yellow cab"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "sign": ("body", 1, None)}

PROPS = {
    "rounded": {"L": 260, "H": 88, "R": 19, "base": 80, "sill": 12, "belt": 50, "sh": 17, "sw": 21, "W": 108},
    "simple": {"L": 264, "H": 90, "R": 21, "base": 82, "sill": 14, "belt": 54, "sh": 16, "sw": 21, "W": 116},
    "professional": {"L": 300, "H": 102, "R": 24, "base": 92, "sill": 15, "belt": 60, "sh": 16, "sw": 22,
                     "W": 132},
}


def joints(P):
    """Joint positions: body centre, wheel axles, the sign's foot on the roof (x 0)."""
    return {"body": (0.0, -P["H"] * 0.45), "wheel_1": (-P["base"], -P["R"]), "wheel_2": (P["base"], -P["R"]),
            "sign": (0.0, -P["H"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def arch(cx, cy, rad, step=20):
    """Wheel-arch points from the rear round over the top to the front (structure helper: where the wheel
    sits; each style draws its own body round it)."""
    return [[cx - rad * math.cos(math.radians(t)), cy - rad * math.sin(math.radians(t))]
            for t in range(0, 181, step)]


def checker_d(x0, x1, y0, rows, size):
    out = []
    n = int(round((x1 - x0) / size))
    for row in range(rows):
        y = y0 + row * size
        for i in range(row % 2, n, 2):
            x = x0 + i * size
            out.append(f"M {x:.2f} {y:.2f} L {x + size:.2f} {y:.2f} L {x + size:.2f} {y + size:.2f} "
                       f"L {x:.2f} {y + size:.2f} Z")
    return " ".join(out)


def draw_rounded(r, J, P):
    R, b, H = P["R"], P["base"], P["H"]
    part(r, J, "body")
    r.path(f"M -126 -18 Q -130 -45 -110 -47 L -66 -50 Q -50 -{H} 0 -{H} Q 48 -{H} 62 -52 L 112 -49 "
           "Q 132 -46 129 -20 Q 129 -12 120 -12 L -118 -12 Q -126 -12 -126 -18 Z", "$body")
    r.path(f"M -56 -54 Q -44 -{H - 8} -6 -{H - 8} L -6 -54 Z", "$window")
    r.path(f"M 4 -{H - 8} Q 40 -{H - 8} 52 -54 L 4 -54 Z", "$window")
    r.rrect(-60, -48, 120, 10, 3, "$check_light", stroke="none")
    r.path(checker_d(-60, 60, -48, 1, 10), "$check", stroke="none")
    r.path("M -122 -24 L 126 -24 Q 128 -14 120 -14 L -116 -14 Q -124 -14 -122 -24 Z", "$body.shade",
           stroke="none")
    r.ellipse(124, -36, 4, 5.5, "$lamp", stroke="none").ellipse(-123, -36, 3.5, 5.5, "$tail", stroke="none")
    w2 = P["W"] / 2
    r.draw("front")
    r.path(f"M -{w2 - 2} -14 Q -{w2 + 2} -48 -{w2 - 10} -52 Q -34 -{H} 0 -{H} Q 34 -{H} {w2 - 10} -52 "
           f"Q {w2 + 2} -48 {w2 - 2} -14 Z", "$body")
    r.path(f"M -33 -56 Q -27 -{H - 8} 0 -{H - 8} Q 27 -{H - 8} 33 -56 Z", "$window")
    r.rrect(-20, -46, 40, 11, 3, "$grille", stroke="none")
    r.ellipse(-36, -41, 6, 4.5, "$lamp", stroke="none").ellipse(36, -41, 6, 4.5, "$lamp", stroke="none")
    r.path(f"M -{w2} -27 L {w2} -27 Q {w2} -14 {w2 - 8} -14 L -{w2 - 8} -14 Q -{w2} -14 -{w2} -27 Z",
           "$body.shade", stroke="none")
    r.rrect(-11, -25, 22, 8, 2, "$plate", stroke="none")
    r.draw()
    sw, sh = P["sw"], P["sh"]
    part(r, J, "sign").rrect(-sw, -H - sh, 2 * sw, sh + 5, 6, "$sign")
    r.draw("lit").rrect(-sw, -H - sh, 2 * sw, sh + 5, 6, "$lit").draw()
    r.draw("front").rrect(-sw + 3, -H - sh, 2 * sw - 6, sh + 5, 6, "$sign").draw()
    r.draw("lit@front").rrect(-sw + 3, -H - sh, 2 * sw - 6, sh + 5, 6, "$lit").draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        r.part(f"wheel_{k}", [wx, wy], parent="body", std=f"wheel_{k}", z=2)
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.5, "$metal", stroke="none")
        r.capsule([wx - R * 0.34, wy], [wx + R * 0.34, wy], 3.8, 3.8, "$metal.shade", stroke="none")
        fx = -w2 + 6 if k == 1 else w2 - 18
        r.draw("front").rrect(fx, -20, 12, 20, 4, "$tyre").draw()


def draw_simple(r, J, P):
    L, H, R, b = P["L"], P["H"], P["R"], P["base"]
    hx, sill, belt = L / 2, P["sill"], P["belt"]
    ar = R + 3
    top = [[-hx + 4, -sill + 3], [-hx, -sill - 6], [-hx, -belt + 4], [-hx + 5, -belt], [-84, -belt - 1],
           [-62, -H + 2], [-56, -H], [46, -H], [52, -H + 2], [76, -belt - 1], [hx - 12, -belt + 3],
           [hx - 2, -belt + 9], [hx, -sill - 6], [hx - 4, -sill + 3]]
    front = arch(b, -R, ar, 30)[::-1]
    rear = arch(-b, -R, ar, 30)[::-1]
    bottom = ([[b + ar, -sill + 3]] + front + [[b - ar, -sill + 3], [-b + ar, -sill + 3]] + rear
              + [[-b - ar, -sill + 3]])
    part(r, J, "body").poly(top + bottom, "$body")
    for x0, x1 in ((-hx + 2, -b - ar - 1), (-b + ar + 1, b - ar - 1), (b + ar + 1, hx - 2)):
        r.poly([[x0, -sill - 9], [x1, -sill - 9], [x1, -sill + 2], [x0 + (3 if x0 < -hx + 5 else 0), -sill + 2]],
               "$body.shade", stroke="none")
    wt, wb = -H + 8, -belt - 6
    r.poly([[-74, wb], [-57, wt], [-6, wt], [-6, wb]], "$window", stroke="none")
    r.poly([[3, wt], [44, wt], [64, wb], [3, wb]], "$window", stroke="none")
    r.rect(-56, -belt + 2, 112, 10, "$check_light", r=1.2, stroke="none")
    r.path(checker_d(-56, 56, -belt + 2, 1, 10.1818), "$check", stroke="none")
    r.poly([[hx - 15, -sill - 8], [hx - 2, -sill - 8], [hx - 5, -sill + 1], [hx - 15, -sill + 1]], "$metal",
           stroke="none")
    r.poly([[-hx + 2, -sill - 8], [-hx + 15, -sill - 8], [-hx + 15, -sill + 1], [-hx + 5, -sill + 1]], "$metal",
           stroke="none")
    r.poly([[hx - 14, -belt + 7], [hx - 5, -belt + 10], [hx - 4, -belt + 18], [hx - 14, -belt + 16]], "$lamp",
           stroke="none")
    r.poly([[-hx + 3, -belt + 6], [-hx + 10, -belt + 6], [-hx + 10, -belt + 16], [-hx + 3, -belt + 16]],
           "$tail", stroke="none")
    w2 = P["W"] / 2
    r.draw("front").poly([[-w2 + 3, -sill + 3], [-w2, -sill - 6], [-w2, -belt + 4], [-w2 + 4, -belt - 2],
                          [-w2 + 15, -belt - 6], [-w2 + 24, -H + 2], [-w2 + 30, -H], [w2 - 30, -H],
                          [w2 - 24, -H + 2], [w2 - 15, -belt - 6], [w2 - 4, -belt - 2], [w2, -belt + 4],
                          [w2, -sill - 6], [w2 - 3, -sill + 3]], "$body")
    r.poly([[-w2 + 21, -belt - 7], [-w2 + 30, wt], [w2 - 30, wt], [w2 - 21, -belt - 7]], "$window",
           stroke="none")
    r.poly([[-w2 + 2, -sill - 9], [w2 - 2, -sill - 9], [w2 - 3, -sill + 2], [-w2 + 3, -sill + 2]],
           "$body.shade", stroke="none")
    r.rect(-w2 + 4, -sill - 8, P["W"] - 8, 8, "$metal", r=1.2, stroke="none")
    r.rect(-22, -belt + 10, 44, 12, "$grille", r=1.8, stroke="none")
    r.rect(-w2 + 6, -belt + 8, 18, 10, "$lamp", r=1.4, stroke="none")
    r.rect(w2 - 24, -belt + 8, 18, 10, "$lamp", r=1.4, stroke="none")
    r.draw()
    sw, sh = P["sw"], P["sh"]
    sign = [[-sw, -H + 4], [-sw + 4, -H - sh], [sw - 4, -H - sh], [sw, -H + 4]]
    part(r, J, "sign").poly(sign, "$sign")
    r.draw("lit").poly(sign, "$lit").draw()
    r.draw("front").poly(sign, "$sign").draw()
    r.draw("lit@front").poly(sign, "$lit").draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.52, "$metal", stroke="none")
        r.rrect(wx - R * 0.36, wy - R * 0.08, R * 0.72, R * 0.16, 0.5, "$metal.shade", stroke="none")
        r.rrect(wx - R * 0.08, wy - R * 0.36, R * 0.16, R * 0.72, 0.5, "$metal.shade", stroke="none")
        fx = s * (w2 - 14)
        r.draw("front").rrect(fx - 9, -sill - 2, 18, sill + 2, 2, "$tyre").draw()


def draw_professional(r, J, P):
    L, H, R, b = P["L"], P["H"], P["R"], P["base"]
    hx, sill, belt = L / 2, P["sill"], P["belt"]
    ar = R + 3
    top = [[-hx + 6, -sill + 4], [-hx, -sill - 6], [-hx + 1, -belt + 6], [-hx + 6, -belt - 1], [-86, -belt - 3],
           [-72, -belt - 9], [-56, -H + 4], [-48, -H], [36, -H], [46, -H + 3], [70, -belt - 6], [80, -belt - 3],
           [hx - 18, -belt + 2], [hx - 4, -belt + 8], [hx, -sill - 8], [hx - 6, -sill + 4]]
    front = arch(b, -R, ar, 20)[::-1]
    rear = arch(-b, -R, ar, 20)[::-1]
    bottom = ([[b + ar, -sill + 4]] + front + [[b - ar, -sill + 4], [-b + ar, -sill + 4]] + rear
              + [[-b - ar, -sill + 4]])
    part(r, J, "body").poly(top + bottom, "$body")
    for x0, x1 in ((-hx + 1, -b - ar - 1), (-b + ar + 1, b - ar - 1), (b + ar + 1, hx - 1)):
        r.poly([[x0, -sill - 12], [x1, -sill - 12], [x1, -sill + 3], [x0 + (5 if x0 < 0 and x0 < -hx + 5 else 0),
                -sill + 3]], "$body.shade", stroke="none")
    r.poly([[-hx + 8, -belt + 1], [-84, -belt - 2], [76, -belt - 2], [hx - 22, -belt + 3]], "$body.light",
           stroke="none")
    wt, wb = -H + 7, -belt - 8
    r.poly([[-66, wb], [-52, wt], [-5, wt], [-5, wb]], "$window")
    r.poly([[3, wt], [34, wt], [58, wb], [3, wb]], "$window")
    r.poly([[24, wt + 1], [31, wt + 1], [44, wb - 1], [37, wb - 1]], "#ffffff", stroke="none", opacity=0.7)
    r.poly([[-2, wb], [2, wb], [2, -sill - 13], [-2, -sill - 13]], "$body.shade", stroke="none")
    r.poly([[-63, -belt - 2], [-59, -belt - 2], [-59, -sill - 13], [-63, -sill - 13]], "$body.shade",
           stroke="none")
    r.poly([[60, -belt - 2], [64, -belt - 2], [64, -sill - 13], [60, -sill - 13]], "$body.shade",
           stroke="none")
    r.rect(-56, -belt + 6, 112, 12, "$check_light")
    r.path(checker_d(-56, 56, -belt + 6, 2, 6.0), "$check", stroke="none")
    r.poly([[hx - 20, -belt + 6], [hx - 10, -belt + 9], [hx - 9, -belt + 16], [hx - 19, -belt + 14]], "$lamp")
    r.poly([[-hx + 3, -belt + 5], [-hx + 10, -belt + 5], [-hx + 10, -belt + 15], [-hx + 3, -belt + 15]], "$tail")
    r.rrect(hx - 18, -sill - 9, 15, 9, 2, "$metal")
    r.rrect(-hx + 3, -sill - 9, 15, 9, 2, "$metal")
    W = P["W"]
    w2 = W / 2
    r.draw("front").poly([[-w2 + 3, -sill + 4], [-w2, -sill - 6], [-w2, -belt + 4], [-w2 + 5, -belt - 3],
                          [-w2 + 15, -belt - 7], [-w2 + 26, -H + 3], [-w2 + 32, -H], [w2 - 32, -H],
                          [w2 - 26, -H + 3], [w2 - 15, -belt - 7], [w2 - 5, -belt - 3], [w2, -belt + 4],
                          [w2, -sill - 6], [w2 - 3, -sill + 4]], "$body")
    r.poly([[-w2 + 19, -belt - 8], [-w2 + 29, wt], [w2 - 29, wt], [w2 - 19, -belt - 8]], "$window")
    r.poly([[-w2 + 33, wt + 1], [-w2 + 41, wt + 1], [-w2 + 32, -belt - 9], [-w2 + 24, -belt - 9]], "#ffffff",
           stroke="none", opacity=0.7)
    r.poly([[-w2, -sill - 12], [w2, -sill - 12], [w2, -sill - 6], [w2 - 3, -sill + 4], [-w2 + 3, -sill + 4],
            [-w2, -sill - 6]], "$body.shade", stroke="none")
    r.poly([[-w2 + 6, -belt - 2], [w2 - 6, -belt - 2], [w2 - 8, -belt + 1], [-w2 + 8, -belt + 1]], "$body.light",
           stroke="none")
    r.rrect(-22, -belt + 10, 44, 11, 2, "$grille")
    r.rrect(-w2 + 5, -belt + 8, 20, 9, 2, "$lamp")
    r.rrect(w2 - 25, -belt + 8, 20, 9, 2, "$lamp")
    r.rrect(-w2 + 3, -sill - 9, W - 6, 9, 2, "$metal")
    r.rrect(-11, -sill - 8, 22, 6, 1, "$plate")
    r.draw()
    sw, sh = P["sw"], P["sh"]
    sign = [[-sw, -H + 3], [-sw + 2, -H - sh + 3], [-sw + 5, -H - sh], [sw - 5, -H - sh], [sw - 2, -H - sh + 3],
            [sw, -H + 3]]
    gl = [[-sw + 5, -H - sh + 3], [sw - 8, -H - sh + 3], [sw - 9, -H - sh + 7], [-sw + 5, -H - sh + 7]]
    part(r, J, "sign").poly(sign, "$sign").poly(gl, "#ffffff", stroke="none", opacity=0.8)
    r.draw("lit").poly(sign, "$lit").poly(gl, "#ffffff", stroke="none", opacity=0.8).draw()
    r.draw("front").poly(sign, "$sign").poly(gl, "#ffffff", stroke="none", opacity=0.8).draw()
    r.draw("lit@front").poly(sign, "$lit").poly(gl, "#ffffff", stroke="none", opacity=0.8).draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.55, "$metal")
        for i in range(5):
            a = math.radians(90 + 72 * i)
            r.line([[wx + R * 0.14 * math.cos(a), wy - R * 0.14 * math.sin(a)],
                    [wx + R * 0.45 * math.cos(a), wy - R * 0.45 * math.sin(a)]], "$metal.shade", R * 0.11,
                   smooth=False)
        fx = s * (w2 - 14)
        r.draw("front").rrect(fx - 8, -sill - 2, 16, sill + 2, 2, "$tyre").draw()


COLOURS = {
    "rounded": {"body": "#ffd23f", "window": "#bfe3ff", "tyre": "#575d68", "metal": "#d7dde4", "lamp": "#fff1a8",
                "tail": "#ff7a2e", "grille": "#5a3a10", "plate": "#fff3dc", "check": "#4a4f5a",
                "check_light": "#fff3dc", "sign": "#fff3dc", "lit": "#ffb000", "line": "#5a3a10"},
    "simple": {"body": "#ffd23f", "window": "#bfe3ff", "tyre": "#575d68", "metal": "#b8c4d2", "lamp": "#fff1a8",
               "tail": "#ff9a2e", "grille": "#575d68", "check": "#4a4f5a", "check_light": "#fff3dc",
               "sign": "#fff3dc", "lit": "#ffb000", "line": "#8c6512"},
    "professional": {"body": "#e2b843", "window": "#b9d6ee", "tyre": "#555a63", "metal": "#c4cad1",
                     "lamp": "#fbe7a1", "tail": "#d9843a", "grille": "#555a63", "plate": "#f8efdc",
                     "check": "#3e434b", "check_light": "#f8efdc", "sign": "#f8efdc", "lit": "#f0a830", "line": "#5a4518"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
GLOW = "#ffe27a"


def build(style: str) -> Rig:
    """One style of the taxi: the shared skeleton and metadata, that style's drawing, front view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Taxi", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("front", {"body": {"swap": "front"}, "sign": {"swap": "front"},
                     "wheel_1": {"swap": "front", "z": -1}, "wheel_2": {"swap": "front", "z": -1}})
    r.state("off", {"sign": {"swap": "plain"}})
    r.state("on", {"sign": {"swap": "lit"}})
    r.state("off@front", {"sign": {"swap": "front"}})
    r.state("on@front", {"sign": {"swap": "lit@front"}})
    r.glow((0.0, -P["H"] - P["sh"] / 2 + 1), P["sw"] * 0.85, GLOW, states=("on",), parent="body", z=-2)
    look = {"rounded": "bubble", "simple": "cut-card", "professional": "sedan"}[style]
    r.data["description"] = (f"{style.capitalize()} yellow {look} taxi with a black-and-white checker band and a "
                             "roof sign, side view facing right; front view; drives with spinning wheels; state "
                             "on lights the roof sign (for hire, with a glow), off = dark sign.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "taxi"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"taxi-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
