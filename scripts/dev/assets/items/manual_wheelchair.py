#!/usr/bin/env python3
""""manual wheelchair" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: frame, seat, back, arm rest, push handle) + wheel_1 (big rear wheel with its hand rim)
  + wheel_2 (front castor) + legrest (leg tube and footplate, pivot at the seat's front edge) + seat / grip
  (drawing-less spots: a rider sits on the cushion, a helper holds the push handle), the same in every style;
- ``PROPS``: proportions per style (wheel radii, tyre width, tube width, cushion thickness);
- ``draw_<style>(r, J, P)``: that style's own shapes plus the front view;
- ``build(style)``: skeleton + drawing + metadata + front view + states (legs_down, legs_raised) + colour variants.

    python scripts/dev/assets/items/manual_wheelchair.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/manual_wheelchair.py --style simple --save

Vehicle template: drawn side facing right, wheels spin about their axles (drive clip); the front view is a swap
with the head-on wheels drawn on the body, so they never spin as slabs. Real size: an adult folding chair, 92 cm to
the push handles, 100 cm long with the footplate, 64 cm across the wheels.
Rig coords: y down, ground at y 0, x 0 under the body centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, shade_split, thick  # noqa: E402

META = dict(id="manual_wheelchair", name="manual wheelchair", emoji="1F9BD", group="travel_places",
            subgroup="transport-ground", kind="vehicle", template="vehicle_wheeled", drawn="side", main="seat",
            tier=2, size_cm={"h": 92, "w": 102, "d": 64}, aliases=["wheelchair", "push wheelchair"],
            tags=["wheelchair", "chair", "wheels", "mobility", "accessibility", "disability", "hospital", "care",
                  "vehicle", "transport"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", 3, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "legrest": ("body", 1, None), "seat": ("body", 4, None), "grip": ("body", 4, None)}

# R / r: rear wheel and castor radius; ax / cx: their axles; tw: tyre width; T: tube width; C: cushion thickness
PROPS = {
    "rounded": {"R": 45, "r": 14, "ax": -30, "cx": 43, "tw": 10, "T": 9, "C": 15},
    "simple": {"R": 48, "r": 14, "ax": -27, "cx": 37, "tw": 8, "T": 7, "C": 13},
    "professional": {"R": 49, "r": 12.5, "ax": -28, "cx": 35, "tw": 4.6, "T": 4.6, "C": 10},
}
SEAT = -78.0        # underside of the cushion
BACK = (-40.0, -46.0)  # x of the back post at the seat and at the top
TOP = -147.0        # push handle
ARM = -115.0        # arm pad
KNEE = (36.0, -74.0)
FOOT = (62.0, -17.0)
RAISED = -58


def joints(P):
    return {"body": (0, SEAT), "wheel_1": (P["ax"], -P["R"]), "wheel_2": (P["cx"], -P["r"]), "legrest": KNEE,
            "seat": (-6, SEAT - P["C"]), "grip": (-62, TOP)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def spots(r, J):
    for pid in ("seat", "grip"):
        part(r, J, pid)


def polar(c, rad, deg):
    a = math.radians(deg)
    return (c[0] + rad * math.cos(a), c[1] + rad * math.sin(a))


def draw_rounded(r, J, P):
    T, R, C = P["T"], P["R"], P["C"]
    h = T / 2
    part(r, J, "body")
    r.capsule((BACK[0], SEAT), (BACK[1], TOP), h, fill="$metal")
    r.capsule((BACK[1], TOP), (-60, TOP), h, fill="$metal")
    r.capsule((-54, TOP), (-64, TOP), h + 1.5, fill="$grip")
    r.capsule((BACK[0], SEAT + 2), KNEE, h, fill="$metal")
    r.capsule(KNEE, (P["cx"] - 2, -P["r"]), h, fill="$metal")
    r.capsule((24, SEAT), (24, ARM), h, fill="$metal")
    r.poly(even(fillet([[-36, ARM + 2], [20, ARM + 2], [20, SEAT - 4], [-36, SEAT - 4]], 6), 3), "$seat.shade",
           smooth=True)
    r.capsule((-34, ARM), (28, ARM), 6, fill="$grip")
    r.capsule((BACK[0] + 5, SEAT - 10), (BACK[1] + 6, TOP + 14), 8, fill="$seat")
    r.capsule((-32, SEAT - C / 2), (33, SEAT - C / 2), C / 2 + 1, fill="$seat")
    r.draw("front")
    for s in (-1, 1):
        r.capsule((s * 35, SEAT), (s * 35, TOP + 2), h, fill="$metal")
        r.capsule((s * 35, TOP + 4), (s * 35, TOP), h + 2, fill="$grip")
        r.capsule((s * 47, -2 * R + 6), (s * 47, -6), 6, fill="$tyre")
        r.capsule((s * 31, SEAT), (s * 31, -20), h, fill="$metal")
        r.capsule((s * 31, -2 * P["r"] + 6), (s * 31, -6), 6, fill="$tyre")
    r.capsule((-29, SEAT + 6), (29, -38), h * 0.9, fill="$metal")
    r.capsule((29, SEAT + 6), (-29, -38), h * 0.9, fill="$metal")
    r.poly(even(fillet([[-34, TOP + 8], [34, TOP + 8], [34, SEAT - 6], [-34, SEAT - 6]], 12), 3), "$seat.shade",
           smooth=True)
    for s in (-1, 1):
        r.capsule((s * 38, SEAT), (s * 38, ARM), h, fill="$metal")
        r.capsule((s * 38, ARM), (s * 38, ARM + 3), 7, fill="$grip")
    r.capsule((-32, SEAT - C / 2), (32, SEAT - C / 2), C / 2 + 1, fill="$seat")
    r.draw()
    c = J["wheel_1"]
    part(r, J, "wheel_1")
    r.ring(*c, R, R - P["tw"], "$tyre")
    for a in (0, 90):
        r.capsule(polar(c, R - P["tw"] + 1, a), polar(c, P["tw"] - R - 1, a), 2.6, fill="$metal", stroke="none")
    r.circle(*c, 7, "$metal", stroke="none")
    r.draw("front").draw()
    part(r, J, "wheel_2")
    r.circle(*J["wheel_2"], P["r"], "$tyre")
    r.circle(*J["wheel_2"], 6, "$metal", stroke="none")
    r.draw("front").draw()
    part(r, J, "legrest")
    r.capsule(KNEE, FOOT, h, fill="$metal")
    r.capsule((FOOT[0] - 2, FOOT[1] + 4), (FOOT[0] + 25, FOOT[1] + 1), 5.5, fill="$grip")
    r.draw("front")
    for s in (-1, 1):
        r.capsule((s * 17, SEAT + 2), (s * 17, -20), h, fill="$metal")
        r.capsule((s * 8, -14), (s * 21, -14), 6, fill="$grip")
    r.draw("raised@front")
    for s in (-1, 1):
        r.capsule((s * 17, SEAT + 2), (s * 17, SEAT - 4), h, fill="$metal")
        r.capsule((s * 15, SEAT - 18), (s * 15, SEAT + 2), 10, fill="$grip")
    r.draw()
    spots(r, J)


def draw_simple(r, J, P):
    T, R, C = P["T"], P["R"], P["C"]

    def bar(pts, w=T, fill="$metal", **k):
        r.poly(thick(pts, w, join="mitre", cap="butt"), fill, **k)

    def block(pts, fill, rad=2, cut=None):
        pts = fillet(pts, rad, 3)
        r.poly(pts, fill)
        if cut:
            _, dark = shade_split(pts, *cut)
            if dark:
                r.poly(dark, fill + ".shade", stroke="none")

    part(r, J, "body")
    bar([(BACK[0], SEAT + 4), (BACK[1], TOP), (-58, TOP)])
    block([[-66, TOP - 5], [-52, TOP - 5], [-52, TOP + 5], [-66, TOP + 5]], "$grip")
    bar([(BACK[0] - 3, SEAT + 2), (KNEE[0], SEAT + 2), (P["cx"], -P["r"])])
    bar([(BACK[0], SEAT), (BACK[0], -36), (P["cx"], -36)])
    bar([(24, SEAT), (24, ARM)])
    block([[-38, ARM], [20, ARM], [20, SEAT - 4], [-38, SEAT - 4]], "$seat.shade", 1)
    block([[-38, ARM - 5], [30, ARM - 5], [30, ARM + 5], [-38, ARM + 5]], "$grip")
    block([[BACK[0] - 1, SEAT - 4], [BACK[1] - 1, TOP + 8], [BACK[1] + 13, TOP + 8], [BACK[0] + 13, SEAT - 4]], "$seat",
          2, ((BACK[1] + 6, TOP + 6), (BACK[0] + 6, SEAT)))
    block([[-40, SEAT - C], [38, SEAT - C], [38, SEAT], [-40, SEAT]], "$seat", 2,
          ((-42, SEAT - 5), (40, SEAT - 5)))
    r.draw("front")
    for s in (-1, 1):
        r.rrect(s * 47 - 5, -2 * R, 10, 2 * R, 2, "$tyre")
        r.rrect(s * 35 - T / 2, TOP, T, SEAT - TOP, 1, "$metal")
        r.rrect(s * 35 - 5, TOP - 5, 10, 10, 1.5, "$grip")
        r.rrect(s * 31 - T / 2, SEAT, T, -20 - SEAT, 1, "$metal")
        r.rrect(s * 31 - 5, -2 * P["r"], 10, 2 * P["r"], 1.5, "$tyre")
    bar([(-29, SEAT + 6), (29, -38)], T * 0.85)
    bar([(29, SEAT + 6), (-29, -38)], T * 0.85)
    block([[-33, TOP + 8], [33, TOP + 8], [33, SEAT - 6], [-33, SEAT - 6]], "$seat", 3,
          ((36, TOP + 22), (4, SEAT)))
    for s in (-1, 1):
        r.rrect(s * 38 - T / 2, ARM, T, SEAT - ARM, 1, "$metal")
        r.rrect(s * 38 - 7, ARM - 5, 14, 10, 1.5, "$grip")
    block([[-34, SEAT - C], [34, SEAT - C], [34, SEAT + 1], [-34, SEAT + 1]], "$seat", 2,
          ((-36, SEAT - 5), (36, SEAT - 5)))
    r.draw()
    c = J["wheel_1"]
    part(r, J, "wheel_1")
    r.ring(*c, R, R - P["tw"], "$tyre")
    ri = R - P["tw"] + 0.5
    for a in (30, 90, 150):
        bar([polar(c, ri, a), polar(c, -ri, a)], 4.4, stroke="none")
    r.circle(*c, 6.5, "$metal", stroke="none")
    r.draw("front").draw()
    part(r, J, "wheel_2")
    r.circle(*J["wheel_2"], P["r"], "$tyre")
    r.circle(*J["wheel_2"], 5.5, "$metal", stroke="none")
    r.draw("front").draw()
    part(r, J, "legrest")
    bar([(KNEE[0] - 1, KNEE[1] - 2), FOOT])
    fx, fy = FOOT
    block([[fx - 6, fy - 1], [fx + 29, fy - 4], [fx + 29, fy + 4], [fx - 6, fy + 8]], "$grip")
    r.draw("front")
    for s in (-1, 1):
        r.rrect(s * 16 - T / 2, SEAT + 1, T, -18 - SEAT, 1, "$metal")
        r.rrect(s * 14 - 11, -20, 22, 10, 1.5, "$grip")
    r.draw("raised@front")
    for s in (-1, 1):
        r.rrect(s * 15 - T / 2, SEAT - 6, T, 18, 1, "$metal")
        r.rrect(s * 15 - 11, SEAT - 26, 22, 30, 2, "$grip")
    r.draw()
    spots(r, J)


def draw_professional(r, J, P):
    T, R, C = P["T"], P["R"], P["C"]

    def tube(pts, w=T, fill="$metal", cap="round", **k):
        r.poly(thick(pts, w, join="round", cap=cap), fill, **k)

    part(r, J, "body")
    tube([(BACK[0], -38), (BACK[0], SEAT), (BACK[1] + 1, TOP + 6), (BACK[1] - 2, TOP + 1), (BACK[1] - 6, TOP),
          (-58, TOP)])
    r.poly(fillet([[-67, TOP - 3.6], [-51, TOP - 3.2], [-51, TOP + 3.4], [-67, TOP + 3.6]], 2, 4), "$grip")
    tube([(BACK[0], SEAT + 2), (KNEE[0] - 4, SEAT + 2), (KNEE[0], SEAT + 6), (P["cx"], -36)])
    tube([(BACK[0], -38), (P["cx"], -38)])
    r.poly(fillet([[P["cx"] - 4, -40], [P["cx"] + 4, -40], [P["cx"] + 3, -P["r"] + 2], [P["cx"] - 3, -P["r"] + 2]], 1,
                  3), "$metal")
    tube([(26, SEAT), (26, ARM + 5), (22, ARM + 1), (-42, ARM + 1)])
    r.poly(fillet([[-37, ARM + 5], [21, ARM + 5], [21, SEAT - 6], [-37, SEAT - 6]], [2, 5, 2, 2], 4), "$seat.shade")
    r.poly(fillet([[-34, ARM - 5], [21, ARM - 5], [25, ARM - 1], [23, ARM + 2], [-34, ARM + 2]], 2, 4), "$grip")
    r.rect(-28, ARM - 3.8, 26, 2.4, "$grip.light", stroke="none")
    r.poly(fillet([[BACK[0] + 1, SEAT - 5], [BACK[1] + 1, TOP + 10], [BACK[1] + 8, TOP + 9], [BACK[0] + 9, SEAT - 40],
                   [BACK[0] + 8, SEAT - 5]], [1, 2, 3, 12, 1], 4), "$seat")
    cushion = fillet([[-39, SEAT - C], [31, SEAT - C - 1], [38, SEAT - C + 3], [37, SEAT], [-39, SEAT]],
                     [2, 4, 4, 2, 1], 4)
    r.poly(cushion, "$seat")
    r.poly([[-37, SEAT - 3.6], [36, SEAT - 3.6], [36, SEAT - 0.8], [-37, SEAT - 0.8]], "$seat.shade", stroke="none")
    r.poly([[4, SEAT - C + 1.6], [28, SEAT - C + 1], [28, SEAT - C + 3.6], [4, SEAT - C + 4.2]], "$seat.light",
           stroke="none")
    r.draw("front")
    for s in (-1, 1):
        r.rrect(s * 46 - 2.8, -2 * R, 5.6, 2 * R, 2.6, "$tyre")
        r.rrect(s * 51 - 1.3, -2 * R + 8, 2.6, 2 * R - 16, 1.2, "$metal")
        tube([(s * 46, -R), (s * 51, -R)], 5, cap="butt")
        tube([(s * 34, -38), (s * 34, TOP + 1)])
        r.rrect(s * 34 - 3.6, TOP - 4, 7.2, 8, 3, "$grip")
        tube([(s * 32, SEAT), (s * 32, -26)])
        r.rrect(s * 32 - 3, -2 * P["r"], 6, 2 * P["r"], 2.4, "$tyre")
    tube([(-32, SEAT + 5), (32, -36)], T * 0.8)
    tube([(32, SEAT + 5), (-32, -36)], T * 0.8)
    r.circle(0, (SEAT + 5 - 36) / 2, 2.6, "$metal.shade", stroke="none")
    r.poly(fillet([[-32, TOP + 9], [32, TOP + 9], [32, SEAT - 6], [-32, SEAT - 6]], 4, 4), "$seat")
    r.poly(fillet([[-29, SEAT - 22], [29, SEAT - 22], [29, SEAT - 8], [-29, SEAT - 8]], 1, 3), "$seat.shade",
           stroke="none")
    r.rrect(-27, TOP + 13, 22, 3, 1.4, "$seat.light", stroke="none")
    for s in (-1, 1):
        tube([(s * 38, SEAT), (s * 38, ARM + 2)])
        r.rrect(s * 38 - 4.6, ARM - 5, 9.2, 7.4, 2.4, "$grip")
    r.poly(fillet([[-35, SEAT - C], [35, SEAT - C], [35, SEAT + 1], [-35, SEAT + 1]], 3.5, 4), "$seat")
    r.rect(-33, SEAT - 3, 66, 2.6, "$seat.shade", stroke="none")
    r.draw()
    c = J["wheel_1"]
    part(r, J, "wheel_1")
    r.ring(*c, R, R - P["tw"], "$tyre")
    r.ring(*c, R - P["tw"], R - P["tw"] - 2.4, "$metal")
    ri = R - P["tw"] - 1.6
    for i in range(6):
        r.capsule(polar(c, ri, i * 30 + 15), polar(c, -ri, i * 30 + 15), 1.1, fill="$spoke", stroke="none")
    r.ring(*c, R - 11, R - 13.6, "$metal")
    r.circle(*c, 5, "$metal")
    r.circle(*c, 2, "$metal.shade", stroke="none")
    r.draw("front").draw()
    part(r, J, "wheel_2")
    r.circle(*J["wheel_2"], P["r"], "$tyre")
    r.circle(*J["wheel_2"], P["r"] - 4.6, "$metal")
    r.circle(*J["wheel_2"], 2.2, "$metal.shade", stroke="none")
    r.draw("front").draw()
    part(r, J, "legrest")
    fx, fy = FOOT
    tube([(KNEE[0] - 2, KNEE[1] - 1), (KNEE[0] + 6, KNEE[1] + 5), (fx - 1, fy - 3), (fx + 4, fy + 2), (fx + 16, fy + 1)])
    r.poly(fillet([[fx + 1, fy + 1], [fx + 27, fy - 3], [fx + 28, fy + 1], [fx + 2, fy + 5.6]], 1.4, 3), "$grip")
    r.draw("front")
    for s in (-1, 1):
        tube([(s * 20, SEAT + 2), (s * 20, -18)])
        r.rrect(s * 14 - 10, -19, 20, 6, 1.6, "$grip")
        r.rect(s * 14 - 7, -17.6, 14, 2.4, "$grip.light", stroke="none")
    r.draw("raised@front")
    for s in (-1, 1):
        tube([(s * 20, SEAT + 12), (s * 20, SEAT - 6)])
        r.rrect(s * 14 - 10, SEAT - 25, 20, 27, 2.5, "$grip")
        r.rect(s * 14 - 7, SEAT - 21, 14, 2.4, "$grip.light", stroke="none")
        r.rect(s * 14 - 7, SEAT - 15, 14, 2.4, "$grip.light", stroke="none")
    r.draw()
    spots(r, J)


COLOURS = {
    "rounded": {"seat": "#3d8bff", "metal": "#d7dde4", "tyre": "#575d68", "grip": "#5d636e", "line": "#143468"},
    "simple": {"seat": "#3d8bff", "metal": "#b8c4d2", "tyre": "#575d68", "grip": "#5d636e", "line": "#25549a"},
    "professional": {"seat": "#3a7cc4", "metal": "#c4cad1", "tyre": "#555a63", "grip": "#5b606a", "spoke": "#aeb5bf",
                     "line": "#173250"},
}
VARIANTS = {
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#891710"),
            "professional": ("#c94a3f", "#501d19")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2e7a38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "purple": {"rounded": ("#9b6bff", "#361a78"), "simple": ("#9b6bff", "#4a22a8"),
               "professional": ("#7b5ea8", "#35206a")},
    "grey": {"rounded": ("#9aa3ad", "#22386b"), "simple": ("#9aa3ad", "#2a3f66"),
             "professional": ("#a3a9b2", "#24365c")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat pill tubes, a cushiony seat and back and a chunky big wheel with four fat spokes",
        "simple": "straight cut-card tubes, block cushions with a hard shade and a big wheel with three-bar spokes",
        "professional": "slim real-ratio tubes, fabric seat and back, a spoked rear wheel with a steel hand rim"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Manual wheelchair", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.mark("seat", use="sit")
    r.view("front", {p: {"swap": "front"} for p in ("body", "wheel_1", "wheel_2", "legrest")})
    r.state("legs_down", {"legrest": {"rotate": 0}})
    r.state("legs_raised", {"legrest": {"rotate": RAISED}})
    r.state("legs_down@front", {"legrest": {"swap": "front", "rotate": 0}})
    r.state("legs_raised@front", {"legrest": {"swap": "raised@front", "rotate": 0}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        # a grey ink lifts to the tyres' own tone on the dark theme: the grey chair keeps a blue-black line
        r.variant("colour", name, colours={"seat": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} manual wheelchair with a blue seat, side view facing right: "
                             f"{LOOK[style]}; front view (upright back, arm pads, folding cross brace, two "
                             f"footplates); colour variants {', '.join(VARIANTS)}. States legs_down / legs_raised "
                             "swing the leg rest up to hold a leg out straight; drives with its wheels turning. "
                             "Spots: seat (a rider attaches with part seat), grip (a helper's hand on the push "
                             "handle).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "manual_wheelchair"),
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
        sheet.save(os.path.join(a.out, f"manual_wheelchair-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
