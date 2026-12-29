#!/usr/bin/env python3
""""seat" (an airliner passenger seat) in every style (rounded, simple, professional) from one shared structure (the
asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: legs, frame, cushion, lap belt) + back (hinge at the cushion's rear) with headrest and
  tray (folded on the back's rear face, hinge at its lower edge) + arm_post / arm (arm pad, pivot at its rear end)
  + seat (drawing-less spot a passenger sits on), the same in every style;
- ``PROPS``: proportions per style (back / cushion thickness, arm, leg and tray widths);
- ``draw_<style>(r, J, P)``: that style's own shapes plus the front view;
- ``build(style)``: skeleton + drawing + metadata + front view + states + colour variants.

    python scripts/dev/assets/items/seat.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/seat.py --style simple --save

Drawn side facing right. Real size: an economy seat, 115 cm high, 73 cm deep with its raked back, 52 cm wide.
Rig coords: y down, ground at y 0, x 0 under the middle; light from the top left.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, even, fillet, shade_split  # noqa: E402

META = dict(id="seat", name="seat", emoji="1F4BA", group="travel_places", subgroup="transport-air", kind="object",
            template="object_rigid", drawn="side", main="fabric", tier=2, size_cm={"h": 115, "w": 73, "d": 52},
            aliases=["airplane seat", "aeroplane seat", "plane seat", "passenger seat"],
            tags=["seat", "chair", "airplane", "plane", "flight", "cabin", "passenger", "travel", "recline"])

SKELETON = {"body": (None, 0, "body"), "back": ("body", -1, None), "tray": ("back", -2, None),
            "headrest": ("back", 1, None), "arm_post": ("body", 2, None), "arm": ("body", 3, None),
            "seat": ("body", 4, None)}

TOP = -172.0        # top of the head rest
CUSH = -72.0        # top of the cushion
ARM_Y = -106.0      # middle of the arm pad
HINGE = (-34.0, -62.0)
TRAY = (-55.0, -94.0)
RECLINE, ARM_UP, TRAY_DOWN = -16, -100, -79

# B: back thickness; C: cushion depth; A: arm pad depth; L: leg width; T: tray thickness; W: half width (front)
PROPS = {
    "rounded": {"B": 27, "C": 25, "A": 13, "L": 11, "T": 10, "W": 30},
    "simple": {"B": 23, "C": 21, "A": 10, "L": 9, "T": 8, "W": 31},
    "professional": {"B": 18, "C": 17, "A": 7, "L": 6, "T": 5, "W": 32},
}


def joints(P):
    return {"body": (0, CUSH), "back": HINGE, "tray": TRAY, "headrest": (-56, -142), "arm_post": (-28, -60),
            "arm": (-28, ARM_Y), "seat": (4, CUSH)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def rear(y):
    """x of the back's rear edge at height y (raked about 11 degrees)."""
    return -47.0 + (y + 52.0) * 0.19


def raked(y0, y1, a, b):
    """A slab along the back from y0 (low) up to y1, from ``a`` to ``b`` px in front of its rear edge."""
    return [[rear(y0) + a, y0], [rear(y1) + a, y1], [rear(y1) + b, y1], [rear(y0) + b, y0]]


def draw_rounded(r, J, P):
    B, C, A, L, T, W = (P[k] for k in "BCALTW")

    def soft_block(pts, rad, fill, **k):
        r.poly(even(fillet(pts, rad), 3), fill, smooth=True, **k)

    part(r, J, "body")
    r.capsule((-20, -48), (-26, -L / 2), L / 2, fill="$metal")
    r.capsule((22, -48), (29, -L / 2), L / 2, fill="$metal")
    r.capsule((-30, CUSH + C + 2), (30, CUSH + C + 2), 6, fill="$metal")
    r.capsule((-26, CUSH + C / 2), (31, CUSH + C / 2), C / 2, fill="$fabric")
    r.capsule((-14, CUSH + 9), (8, CUSH + 13), 3.6, fill="$belt", stroke="none")
    r.rrect(6, CUSH + 7, 15, 12, 4, "$metal", stroke="none")
    r.draw("front")
    for s in (-1, 1):
        r.capsule((s * 21, -48), (s * 23, -L / 2), L / 2, fill="$metal")
    r.rrect(-W, CUSH - 1, 2 * W, C + 4, 12, "$fabric")
    for s in (-1, 1):
        r.capsule((s * 24, CUSH + 9), (s * 8, CUSH + 14), 3.6, fill="$belt", stroke="none")
    r.rrect(-9, CUSH + 7, 18, 13, 4, "$metal", stroke="none")
    r.draw()
    part(r, J, "tray")
    x, y = J["tray"]
    soft_block([[x + 4, y + 5], [x - T + 3, y + 5], [x - T - 7, y - 42], [x - 5, y - 44]], 4, "$plastic")
    r.draw("front").draw()
    part(r, J, "back")
    soft_block(raked(-50, TOP + 5, 0, B), 12, "$fabric")
    r.draw("front")
    r.rrect(-W + 1, TOP + 4, 2 * W - 2, 118, 17, "$fabric")
    r.rrect(-W + 9, TOP, 2 * W - 18, 39, 13, "$cover")
    r.rrect(-W + 5, CUSH - 13, 2 * W - 10, 20, 6, "$fabric.shade", stroke="none")
    r.draw()
    part(r, J, "headrest")
    soft_block([[rear(-134) - 1, -134], [rear(TOP) - 1, TOP], [rear(TOP) + B + 8, TOP], [rear(-134) + B + 10, -134]],
               10, "$cover")
    r.draw("front").draw()
    part(r, J, "arm_post")
    r.capsule((-28, ARM_Y), (-24, CUSH + 10), 6, fill="$plastic")
    r.draw("front")
    for s in (-1, 1):
        r.capsule((s * (W + 4), ARM_Y + 4), (s * (W + 4), CUSH + C - 4), 5, fill="$plastic")
    r.draw()
    part(r, J, "arm")
    r.capsule((-28, ARM_Y), (30, ARM_Y), A / 2 + 0.5, fill="$plastic")
    r.draw("front")
    for s in (-1, 1):
        r.rrect(s * (W + 4) - 7.5, ARM_Y - 7, 15, 14, 6, "$plastic")
    r.draw("up@front")
    for s in (-1, 1):
        r.rrect(s * (W + 4) - 7.5, ARM_Y - 54, 15, 61, 6, "$plastic")
    r.draw()
    part(r, J, "seat")


def draw_simple(r, J, P):
    B, C, A, L, T, W = (P[k] for k in "BCALTW")

    def block(pts, fill, rad=2, cut=None):
        pts = fillet(pts, rad, 3)
        r.poly(pts, fill)
        if cut:
            _, dark = shade_split(pts, *cut)
            if dark:
                r.poly(dark, fill + ".shade", stroke="none")

    part(r, J, "body")
    block([[-24, -50], [-24 + L, -50], [-28 + L, 0], [-30, 0]], "$metal", 1)
    block([[20, -50], [20 + L, -50], [27 + L, 0], [25, 0]], "$metal", 1)
    block([[-34, CUSH + C - 2], [32, CUSH + C - 2], [30, CUSH + C + 6], [-32, CUSH + C + 6]], "$metal", 1)
    block([[-31, CUSH], [36, CUSH - 2], [41, CUSH + 4], [38, CUSH + C], [-31, CUSH + C]], "$fabric", 2,
          ((-40, CUSH + C - 3), (42, CUSH + C * 0.42)))
    r.poly([[-20, CUSH + 5], [8, CUSH + 7], [8, CUSH + 13], [-20, CUSH + 11]], "$belt", stroke="none")
    r.rect(6, CUSH + 5, 13, 10, "$metal", r=1, stroke="none")
    r.draw("front")
    for s in (-1, 1):
        r.rect(s * 21 - L / 2, -50, L, 50, "$metal", r=1)
    block([[-W, CUSH - 2], [W, CUSH - 2], [W, CUSH + C + 3], [-W, CUSH + C + 3]], "$fabric", 3,
          ((-W, CUSH + C + 1), (W + 2, CUSH + C * 0.45)))
    for s in (-1, 1):
        r.poly([[s * (W - 3), CUSH + 5], [s * 6, CUSH + 8], [s * 6, CUSH + 14], [s * (W - 3), CUSH + 11]], "$belt",
               stroke="none")
    r.rect(-8, CUSH + 5, 16, 11, "$metal", r=1, stroke="none")
    r.draw()
    part(r, J, "tray")
    x, y = J["tray"]
    block([[x + 5, y + 3], [x - T + 2, y + 4], [x - T - 7, y - 42], [x - 4, y - 43]], "$plastic", 1)
    r.draw("front").draw()
    part(r, J, "back")
    block(raked(-50, TOP + 4, 0, B), "$fabric", 3, ((rear(TOP) + B + 6, TOP + 24), (rear(-50) + 6, -48)))
    r.draw("front")
    block([[-W + 1, -54], [-W + 1, TOP + 12], [-W + 9, TOP + 4], [W - 9, TOP + 4], [W - 1, TOP + 12], [W - 1, -54]],
          "$fabric", 2)
    r.poly([[-W + 3, CUSH], [-W + 3, CUSH - 5], [W - 3, CUSH - 22], [W - 3, CUSH]], "$fabric.shade", stroke="none")
    block([[-W + 9, TOP + 38], [-W + 9, TOP + 5], [-W + 14, TOP], [W - 14, TOP], [W - 9, TOP + 5], [W - 9, TOP + 38]],
          "$cover", 1.5, ((W - 6, TOP + 16), (-2, TOP + 40)))
    r.draw()
    part(r, J, "headrest")
    x0, x1 = rear(TOP), rear(-136)
    block([[x1 - 1, -136], [x0 - 1, TOP + 5], [x0 + 4, TOP], [x0 + B + 3, TOP], [x0 + B + 9, TOP + 6],
           [x1 + B + 8, -136]], "$cover", 1.5, ((x0 + B + 12, TOP + 14), (x1 + 12, -134)))
    r.draw("front").draw()
    part(r, J, "arm_post")
    block([[-33, ARM_Y], [-23, ARM_Y], [-18, CUSH + 10], [-30, CUSH + 10]], "$plastic", 1)
    r.draw("front")
    for s in (-1, 1):
        r.rect(s * (W + 4) - 4.5, ARM_Y, 9, CUSH + C - ARM_Y, "$plastic", r=1)
    r.draw()
    part(r, J, "arm")
    a = A / 2
    block([[-34, ARM_Y - a], [32, ARM_Y - a], [36, ARM_Y - a + 4], [36, ARM_Y + a], [-34, ARM_Y + a]], "$plastic", 1.5)
    r.draw("front")
    for s in (-1, 1):
        r.rect(s * (W + 4) - 6.5, ARM_Y - 6, 13, 12, "$plastic", r=1.5)
    r.draw("up@front")
    for s in (-1, 1):
        r.rect(s * (W + 4) - 6.5, ARM_Y - 54, 13, 60, "$plastic", r=1.5)
    r.draw()
    part(r, J, "seat")


def draw_professional(r, J, P):
    B, C, A, L, T, W = (P[k] for k in "BCALTW")

    def shape(pts, rad, fill, **k):
        r.poly(fillet(pts, rad, 4), fill, **k)

    part(r, J, "body")
    shape([[-20, -50], [-20 + L, -50], [-27 + L, -3], [-27, -3]], 1, "$metal")
    shape([[22, -50], [22 + L, -50], [29 + L, -3], [29, -3]], 1, "$metal")
    shape([[-33, -4], [39, -4], [39, 0], [-33, 0]], 1.5, "$metal")
    shape([[-36, CUSH + C - 1], [32, CUSH + C - 1], [29, CUSH + C + 6], [-32, CUSH + C + 6]], 2, "$plastic")
    shape([[-30, CUSH + 1], [-6, CUSH + 1], [22, CUSH - 2], [40, CUSH], [39, CUSH + C], [-30, CUSH + C]],
          [1, 14, 14, 6, 5, 1], "$fabric")
    shape([[-28, CUSH + C - 4.5], [38, CUSH + C - 4.5], [36, CUSH + C - 1], [-28, CUSH + C - 1]], 1, "$fabric.shade",
          stroke="none")
    shape([[10, CUSH + 1.6], [32, CUSH + 1.4], [33, CUSH + 4], [10, CUSH + 4.2]], 1, "$fabric.light", stroke="none")
    shape([[-20, CUSH + 4], [4, CUSH + 6.5], [4, CUSH + 10.5], [-20, CUSH + 8]], 0.6, "$belt", stroke="none")
    shape([[3, CUSH + 5], [13, CUSH + 6], [13, CUSH + 12.2], [3, CUSH + 11.4]], 1, "$metal")
    r.draw("front")
    for s in (-1, 1):
        r.rect(s * 22 - L / 2, -50, L, 48, "$metal", r=1)
        r.rrect(s * 22 - 6, -4, 12, 4, 1.5, "$metal")
    r.rrect(-W + 3, CUSH + C - 1, 2 * W - 6, 7, 2, "$plastic")
    r.rrect(-W, CUSH - 2, 2 * W, C + 2, 5, "$fabric")
    r.rrect(-W + 2, CUSH + C - 4.5, 2 * W - 4, 3.5, 1.5, "$fabric.shade", stroke="none")
    for s in (-1, 1):
        r.poly([[s * (W - 2), CUSH + 2.5], [s * 5, CUSH + 5], [s * 5, CUSH + 9], [s * (W - 2), CUSH + 6.5]], "$belt",
               stroke="none")
    r.rrect(-7, CUSH + 3.4, 14, 7.6, 1.4, "$metal")
    r.draw()
    part(r, J, "tray")
    x, y = J["tray"]
    shape([[x + 3, y + 2], [x - T + 1.5, y + 2], [x - T - 7, y - 42], [x - 6, y - 42.5]], 1.4, "$plastic")
    r.draw("front").draw()
    part(r, J, "back")
    k = rear
    outline = [[k(-50), -50], [k(-95) - 1, -95], [k(TOP + 4), TOP + 4], [k(TOP + 4) + B - 2, TOP + 4],
               [k(-140) + B - 1, -140], [k(-98) + B + 5, -98], [k(-50) + B + 1, -50]]
    shape(outline, [2, 20, 5, 4, 14, 20, 2], "$fabric")
    shape([[k(-52) + 1.5, -52], [k(-132) + 1.5, -132], [k(-132) + 5, -132], [k(-52) + 5.5, -52]], 1, "$fabric.shade",
          stroke="none")
    shape([[k(-94) + B - 0.5, -94], [k(-128) + B - 3.2, -128], [k(-128) + B - 6.2, -128], [k(-94) + B - 3.5, -94]], 1,
          "$fabric.light", stroke="none")
    r.draw("front")
    shape([[-W + 1, -56], [-W + 1, TOP + 14], [-W + 7, TOP + 4], [W - 7, TOP + 4], [W - 1, TOP + 14], [W - 1, -56]],
          [2, 14, 8, 8, 14, 2], "$fabric")
    for s in (-1, 1):
        shape([[s * (W - 9), -64], [s * (W - 10), TOP + 44], [s * (W - 12), TOP + 44], [s * (W - 11.4), -64]], 0.8,
              "$fabric.shade", stroke="none")
    shape([[-W + 4, -100], [-W + 4, TOP + 46], [-W + 7, TOP + 46], [-W + 7, -100]], 1, "$fabric.light", stroke="none")
    r.rrect(-W + 8, TOP, 2 * W - 16, 36, 6, "$cover")
    r.rect(-W + 9.5, TOP + 30, 2 * W - 19, 4.5, "$cover.shade", stroke="none")
    r.draw()
    part(r, J, "headrest")
    shape([[k(-137) - 1.5, -137], [k(TOP) - 1.5, TOP], [k(TOP) + B + 1, TOP], [k(-158) + B + 7, -158],
           [k(-137) + B + 4, -137]], [1.5, 6, 6, 9, 3], "$cover")
    shape([[k(-142) - 0.5, -142], [k(-142) + B + 4, -142], [k(-138) + B + 3, -138], [k(-138) - 0.5, -138]], 0.6,
          "$cover.shade", stroke="none")
    r.draw("front").draw()
    part(r, J, "arm_post")
    shape([[-31.5, ARM_Y], [-24.5, ARM_Y], [-20, CUSH + 9], [-29, CUSH + 9]], 1.5, "$plastic")
    r.draw("front")
    for s in (-1, 1):
        r.rect(s * (W + 3.5) - 2.5, ARM_Y, 5, CUSH + C - ARM_Y, "$plastic", r=1)
    r.draw()
    part(r, J, "arm")
    a = A / 2
    shape([[-33, ARM_Y - a], [30, ARM_Y - a], [36, ARM_Y - a + 2], [35, ARM_Y + a], [-33, ARM_Y + a + 0.5]],
          [3, 6, 3, 3, 3], "$plastic")
    r.rect(-24, ARM_Y - a + 1.2, 34, 2.2, "$plastic.light", stroke="none")
    r.draw("front")
    for s in (-1, 1):
        r.rrect(s * (W + 3.5) - 4.5, ARM_Y - 4.5, 9, 9, 2.6, "$plastic")
    r.draw("up@front")
    for s in (-1, 1):
        r.rrect(s * (W + 3.5) - 4.5, ARM_Y - 54, 9, 58.5, 2.6, "$plastic")
    r.draw()
    part(r, J, "seat")


COLOURS = {
    "rounded": {"fabric": "#3d8bff", "cover": "#fff3dc", "plastic": "#8f9aa8", "metal": "#d7dde4", "belt": "#4a4f5a",
                "line": "#143468"},
    "simple": {"fabric": "#3d8bff", "cover": "#fff3dc", "plastic": "#8793a1", "metal": "#b8c4d2", "belt": "#4a4f5a",
               "line": "#25549a"},
    "professional": {"fabric": "#3a7cc4", "cover": "#f8efdc", "plastic": "#7f8893", "metal": "#c4cad1",
                     "belt": "#3c424c", "line": "#173250"},
}
VARIANTS = {
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#891710"),
            "professional": ("#c94a3f", "#501d19")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2e7a38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "purple": {"rounded": ("#9b6bff", "#361a78"), "simple": ("#9b6bff", "#4a22a8"),
               "professional": ("#7b5ea8", "#35206a")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat pill cushion and arm pad, a puffy back and a big soft head cover",
        "simple": "straight cut-card blocks with a hard shade on back, cushion and head cover",
        "professional": "a slim contoured back and cushion at real ratios, steel legs on a floor rail"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Seat", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, joints(P), P)
    r.mark("seat", use="sit").mark("arm", use="over").mark("arm_post", use="over")
    r.view("front", {p: {"swap": "front"} for p in SKELETON if p != "seat"})
    for name, back, arm, tray in (("upright", 0, 0, 0), ("reclined", RECLINE, 0, 0), ("arm_up", 0, ARM_UP, 0),
                                  ("tray_down", 0, 0, TRAY_DOWN)):
        r.state(name, {"back": {"rotate": back}, "arm": {"rotate": arm}, "tray": {"rotate": tray}})
        r.state(f"{name}@front", {"back": {"swap": "front", "rotate": 0, "scale_y": 0.93 if back else 1},
                                  "arm": {"swap": "up@front" if arm else "front", "rotate": 0},
                                  "tray": {"swap": "front", "rotate": 0}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"fabric": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} airliner passenger seat, blue with a cream head cover, side view "
                             f"facing right: {LOOK[style]}; lap belt, grey arm rest, folded tray on the rear of the "
                             f"back; front view with both arm rests. States upright, reclined (the back tilts), "
                             f"arm_up (arm rest folded up beside the back), tray_down (the tray for the passenger "
                             f"behind; seen from the side). Colour variants {', '.join(VARIANTS)}. Spot: seat (a "
                             "passenger attaches with part seat).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "seat"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"seat-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
