#!/usr/bin/env python3
""""racing car" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the open-wheel hull with airbox and number roundel), wheel_1 (rear) / wheel_2 (front)
  on the axles (the drive clip spins them), wing_rear and wing_front, driver (the helmet in the cockpit, gone in
  state empty), screen (the low windscreen) and seat (drawing-less spot in the cockpit a character attaches to);
  the same in every style;
- ``PROPS``: axles, tyre radii and front width per style;
- ``draw_<style>(r, J, P)``: that style's own construction (rounded a fat cigar hull on balloon tyres, simple
  straight-sided cut-card blocks with one chord shade, professional a real-ratio single-seater contour with sidepod,
  inlet and gloss) plus its front view;
- ``build(style)``: skeleton + drawing + metadata + front view + states (driver / empty) + colour variants.

    python scripts/dev/assets/items/racing_car.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/racing_car.py --style simple --save

Drawn side (vehicle template), facing right. Rig coords: y down, ground at y 0; light from the top left. The race
number is a plain 7: no team, maker or sponsor marks.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from _digits import block_digits, number_strokes  # noqa: E402
from outis_anim import Rig, bounds, clip, even, fillet, shade_split, soft, split_pieces  # noqa: E402

H_CM, D_CM = 110, 190
META = dict(id="racing_car", name="racing car", emoji="1F3CE FE0F", group="travel_places",
            subgroup="transport-ground", kind="vehicle", template="vehicle_wheeled", drawn="side", main="body", tier=2,
            tags=["racing car", "race car", "single-seater", "open-wheel", "motorsport", "race", "racing", "track",
                  "fast", "speed", "car", "vehicle", "driver", "helmet"],
            aliases=["race car", "racecar", "formula car", "single-seater"])

SKELETON = {"body": (None, 0, "body"), "wing_rear": ("body", -3, None), "wing_front": ("body", -1, None),
            "driver": ("body", -2, None), "screen": ("body", -1, "screen"), "seat": ("body", 1, None),
            "wheel_1": ("body", 2, "wheel_1"), "wheel_2": ("body", 2, "wheel_2")}

PROPS = {
    "rounded": {"x1": -104, "x2": 102, "R1": 37, "R2": 34, "head": (8, -78), "W": 172},
    "simple": {"x1": -116, "x2": 108, "R1": 36, "R2": 33, "head": (8, -76), "W": 172},
    "professional": {"x1": -134, "x2": 122, "R1": 34, "R2": 32, "head": (13, -73), "W": 172},
}


def joints(P):
    return {"body": (0.0, -40.0), "wing_rear": (P["x1"] - 20, -50.0), "wing_front": (P["x2"] + 40, -20.0),
            "driver": P["head"], "screen": (P["head"][0] + 24, -60.0), "seat": (P["head"][0] - 4, -34.0),
            "wheel_1": (P["x1"], -P["R1"]), "wheel_2": (P["x2"], -P["R2"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def soft_poly(r, pts, rad, fill, **kw):
    return r.poly(even(fillet(pts, rad, 6), 3), fill, smooth=True, **kw)


def lower(r, hull, x0, x1, y, fill="$body.shade"):
    """The hull below the line y between x0 and x1, as a shade area that shares the hull's edge."""
    for piece in split_pieces(clip(hull, [[x0, y], [x1, y], [x1, 20], [x0, 20]])):
        r.poly(piece, fill, stroke="none")


def mirror(half):
    """A symmetric outline from its right half, listed top to bottom."""
    return half + [[-x, y] for x, y in half[::-1]]


def draw_rounded(r, J, P):
    x1, x2, (hx, hy), w = P["x1"], P["x2"], P["head"], P["W"] / 2
    hull = even(fillet([[-134, -18], [-142, -50], [-96, -62], [-62, -100], [-22, -100], [-16, -62], [34, -62],
                        [92, -56], [164, -34], [164, -14], [-134, -14]], [8, 14, 24, 18, 14, 8, 30, 40, 10, 10, 6], 6), 3)
    part(r, J, "body").poly(hull, "$body", smooth=True)
    lower(r, hull, -60, 62, -27)
    r.ellipse(-26, -48, 18, 18, "$trim", stroke="none")
    for s in number_strokes(-26, -48, 19, "7"):
        r.line(s, "$num", 7, smooth=False)
    r.draw("front")
    soft_poly(r, mirror([[15, -100], [19, -64], [50, -58], [50, -14]]), [13, 6, 16, 10, 10, 16, 6, 13], "$body")
    for sx in (-1, 1):
        r.ellipse(sx * 35, -40, 9, 9, "$visor", stroke="none")
    r.draw()
    part(r, J, "wing_rear")
    r.capsule((-134, -76), (-122, -40), 8, 8, "$body")
    r.rrect(-172, -100, 58, 25, 10, "$trim")
    r.draw("front").rrect(-54, -98, 108, 20, 9, "$trim").draw()
    part(r, J, "wing_front").rrect(134, -27, 42, 20, 9, "$trim")
    r.draw("front").rrect(-w + 4, -20, P["W"] - 8, 15, 7, "$trim").draw()
    part(r, J, "driver")
    r.circle(hx, hy, 20, "$helmet").rrect(hx + 1, hy - 7, 19, 13, 6, "$visor", stroke="none")
    r.draw("front").circle(0, -71, 20, "$helmet").rrect(-14, -78, 28, 14, 7, "$visor", stroke="none").draw()
    r.draw("empty").draw("empty@front").draw()
    part(r, J, "screen")
    soft_poly(r, [[hx + 22, -56], [hx + 27, -74], [hx + 34, -74], [hx + 50, -56]], [3, 4, 5, 4], "$window")
    r.draw("front").draw()
    for k, x, R in ((1, x1, P["R1"]), (2, x2, P["R2"])):
        part(r, J, f"wheel_{k}").circle(x, -R, R, "$tyre").circle(x, -R, R * 0.52, "$hub", stroke="none")
        r.capsule((x - R * 0.32, -R), (x + R * 0.32, -R), R * 0.14, R * 0.14, "$hub.shade", stroke="none")
        r.draw("front").rrect(-w if k == 1 else w - 36, -70, 36, 70, 14, "$tyre").draw()


def draw_simple(r, J, P):
    x1, x2, (hx, hy), w = P["x1"], P["x2"], P["head"], P["W"] / 2
    hull = fillet([[-150, -16], [-156, -46], [-104, -58], [-46, -100], [-22, -100], [-16, -60], [44, -58], [96, -50],
                   [174, -26], [176, -14], [168, -12], [-146, -12]], 2.5, 3)
    part(r, J, "body").poly(hull, "$body")
    lower(r, hull, -78, 74, -28)
    r.poly([[-30 + 18 * math.cos(math.radians(22.5 + 45 * i)), -48 + 18 * math.sin(math.radians(22.5 + 45 * i))]
            for i in range(8)], "$trim", stroke="none")
    r.poly([[-38, -59], [-21, -59], [-21, -53], [-28, -37], [-37, -37], [-30, -52], [-38, -52]], "$num", stroke="none")
    r.draw("front")
    front = fillet(mirror([[12, -100], [18, -62], [48, -54], [52, -12]]), 2.5, 3)
    r.poly(front, "$body")
    lit, dark = shade_split(front, [50, -46], [-30, -12], least=9)
    r.poly(dark, "$body.shade", stroke="none")
    for s in (-1, 1):
        r.poly([[s * 24, -45], [s * 43, -42], [s * 43, -29], [s * 24, -29]], "$visor", stroke="none")
    r.draw()
    part(r, J, "wing_rear")
    r.poly([[-154, -78], [-142, -78], [-130, -40], [-146, -40]], "$body")
    r.poly(fillet([[-182, -98], [-128, -98], [-132, -74], [-182, -74]], 2, 3), "$trim")
    r.draw("front").rect(-56, -96, 112, 17, "$trim", r=2).draw()
    part(r, J, "wing_front").poly(fillet([[146, -26], [186, -26], [190, -6], [146, -6]], 2, 3), "$trim")
    r.draw("front").rect(-w + 4, -19, P["W"] - 8, 14, "$trim", r=2).draw()
    part(r, J, "driver")
    helm = [[-17, 18], [-19, -6], [-11, -18], [8, -19], [18, -8], [19, 8], [12, 18]]
    r.poly(fillet([[hx + x, hy + y] for x, y in helm], 2, 3), "$helmet")
    r.poly([[hx + 1, hy - 6], [hx + 18, hy - 6], [hx + 18, hy + 6], [hx + 1, hy + 4]], "$visor", stroke="none")
    r.draw("front")
    r.poly(fillet([[-18, -58], [-19, -82], [-10, -94], [10, -94], [19, -82], [18, -58]], 2, 3), "$helmet")
    r.poly([[-14, -82], [14, -82], [13, -70], [-13, -70]], "$visor", stroke="none")
    r.draw("empty").draw("empty@front").draw()
    part(r, J, "screen").poly([[hx + 24, -56], [hx + 27, -74], [hx + 33, -74], [hx + 50, -56]], "$window")
    r.draw("front").draw()
    for k, x, R in ((1, x1, P["R1"]), (2, x2, P["R2"])):
        part(r, J, f"wheel_{k}").circle(x, -R, R, "$tyre").circle(x, -R, R * 0.52, "$hub", stroke="none")
        t = R * 0.14
        r.rect(x - R * 0.36, -R - t, R * 0.72, 2 * t, "$hub.shade", r=0.5, stroke="none")
        r.rect(x - t, -R - R * 0.36, 2 * t, R * 0.72, "$hub.shade", r=0.5, stroke="none")
        r.draw("front").rect(-w if k == 1 else w - 33, -68, 33, 68, "$tyre", r=4).draw()


def draw_professional(r, J, P):
    x1, x2, (hx, hy), w = P["x1"], P["x2"], P["head"], P["W"] / 2
    hull = fillet([[-160, -20], [-166, -42], [-118, -52], [-72, -72], [-36, -98], [-18, -100], [-12, -94], [-8, -64],
                   [40, -60], [84, -53], [140, -36], [188, -20], [194, -14], [186, -11], [92, -10], [-150, -10]],
                  [3, 4, 20, 30, 12, 4, 3, 4, 10, 30, 30, 8, 3, 3, 3, 6], 5)
    part(r, J, "body").poly(hull, "$body")
    lower(r, hull, -98, 88, -21)
    pod = fillet([[-94, -24], [-84, -40], [-30, -50], [40, -50], [50, -46], [44, -24]], [4, 10, 16, 3, 3, 3], 4)
    r.poly(pod, "$body.shade", stroke="none")
    r.poly(fillet([[38, -47], [48, -45], [43, -27], [36, -27]], 1.5, 3), "$visor", stroke="none")
    r.poly([[-20, -95], [-14, -92], [-12, -80], [-20, -82]], "$visor", stroke="none")
    r.poly(soft([[-70, -67], [-38, -91], [-31, -91], [-60, -67]], 2), "$body.light", stroke="none")
    r.poly(soft([[70, -51], [84, -49], [140, -32], [134, -31], [84, -45]], 2), "$body.light", stroke="none")
    r.circle(-32, -48, 17, "$trim")
    for q in block_digits(-32, -48, 19, 5, "7"):
        r.poly(q, "$num", stroke="none")
    r.draw("front")
    r.poly(fillet(mirror([[8, -100], [12, -94], [16, -64], [44, -56], [50, -48], [50, -11]]),
                  [4, 4, 6, 6, 5, 3, 3, 5, 6, 6, 4, 4], 4), "$body")
    r.rect(-50, -21, 100, 10, "$body.shade", stroke="none")
    for s in (-1, 1):
        r.poly([[s * 22, -47], [s * 44, -47], [s * 45, -26], [s * 24, -26]], "$visor", stroke="none")
    r.poly(fillet([[-13, -58], [13, -58], [17, -20], [10, -14], [-10, -14], [-17, -20]], 3, 4), "$body")
    r.poly(soft([[-10, -54], [-5, -54], [-8, -26], [-13, -26]], 2), "$body.light", stroke="none")
    r.draw()
    part(r, J, "wing_rear")
    r.poly([[-172, -70], [-162, -70], [-148, -38], [-160, -38]], "$tyre")
    r.poly(fillet([[-200, -94], [-154, -94], [-154, -76], [-164, -64], [-200, -64]], 2.5, 4), "$trim")
    r.rect(-198, -73, 36, 6, "$body", stroke="none")
    r.draw("front").rrect(-56, -95, 112, 12, 2, "$trim")
    for s in (-1, 1):
        r.rrect(s * 56 - 3, -96, 6, 32, 2, "$body")
    r.draw()
    part(r, J, "wing_front").poly(fillet([[158, -13], [180, -25], [200, -25], [203, -5], [158, -5]], 2, 4), "$trim")
    r.rect(161, -11, 40, 5, "$body", stroke="none")
    r.draw("front").rrect(-w + 3, -14, P["W"] - 6, 9, 2, "$trim")
    for s in (-1, 1):
        r.rrect(s * (w - 5) - 3, -22, 6, 18, 2, "$body")
    r.draw()
    part(r, J, "driver")
    r.poly(soft([[hx - 14, hy + 16], [hx - 15, hy - 4], [hx - 8, hy - 15], [hx + 6, hy - 15], [hx + 14, hy - 5],
                 [hx + 16, hy + 8], [hx + 9, hy + 16]], 8, 40), "$helmet", smooth=True)
    r.poly(fillet([[hx + 1, hy - 6], [hx + 13, hy - 6], [hx + 14, hy + 2], [hx + 1, hy + 3]], 1.5, 3), "$visor", stroke="none")
    r.poly(soft([[hx - 9, hy - 7], [hx - 5, hy - 12], [hx + 2, hy - 12], [hx - 5, hy - 5]], 2), "#ffffff",
           stroke="none", opacity=0.7)
    r.draw("front")
    r.ellipse(0, -74, 14, 16, "$helmet")
    r.rrect(-11, -80, 22, 9, 3, "$visor", stroke="none")
    r.draw("empty").draw("empty@front").draw()
    part(r, J, "screen").poly([[hx + 20, -57], [hx + 24, -70], [hx + 28, -70], [hx + 44, -57]], "$window")
    r.draw("front").draw()
    for k, x, R in ((1, x1, P["R1"]), (2, x2, P["R2"])):
        part(r, J, f"wheel_{k}").circle(x, -R, R, "$tyre")
        r.ring(x, -R, R * 0.82, R * 0.67, "$hub", stroke="none")
        r.circle(x, -R, R * 0.52, "$metal")
        for i in range(5):
            a = math.radians(90 + 72 * i)
            r.line([[x + R * 0.12 * math.cos(a), -R - R * 0.12 * math.sin(a)],
                    [x + R * 0.42 * math.cos(a), -R - R * 0.42 * math.sin(a)]], "$metal.shade", R * 0.15,
                   smooth=False)
        cx = (w - 15) * (-1 if k == 1 else 1)
        r.draw("front").rrect(cx - 15, -66, 30, 66, 5, "$tyre")
        r.rect(cx - 9, -60, 5, 52, "$tyre.light", r=2, stroke="none").draw()


COLOURS = {
    "rounded": {"body": "#e8443a", "trim": "#fff3dc", "tyre": "#575d68", "hub": "#ffd23f", "helmet": "#ffd23f",
                "visor": "#4a4f5a", "window": "#bfe3ff", "num": "#5a1410", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "trim": "#fff3dc", "tyre": "#575d68", "hub": "#ffd23f", "helmet": "#ffd23f",
               "visor": "#4a4f5a", "window": "#bfe3ff", "num": "#891710", "line": "#891710"},
    "professional": {"body": "#c94a3f", "trim": "#f8efdc", "tyre": "#555a63", "hub": "#e2b843", "helmet": "#e2b843",
                     "visor": "#3e434b", "window": "#b9d6ee", "metal": "#c4cad1", "num": "#3e434b", "line": "#501d19"},
}
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f7a3a"),
              "professional": ("#4e9a58", "#1f3d23")},
    "white": {"rounded": ("#f4f6f8", "#4a4f5a"), "simple": ("#f4f6f8", "#6b717c"),
              "professional": ("#eef0f2", "#4a4f57")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat soft cigar hull on balloon tyres", "simple": "a cut-card wedge with straight sides",
        "professional": "a real-ratio single-seater with sidepod inlet, winglets and yellow sidewall rings"}


# a white car swaps its white trim for red, so the wings and the roundel stay visible
WHITE_TRIM = {"rounded": ("#e8443a", "#fff3dc"), "simple": ("#e8443a", "#fff3dc"),
              "professional": ("#c94a3f", "#f8efdc")}


def _rig(style: str):
    P = PROPS[style]
    J = joints(P)
    r = Rig("Racing car", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    part(r, J, "seat")
    front = {pid: {"swap": "front"} for pid in SKELETON if pid != "seat"}
    front["driver"]["z"] = 1
    front["wing_front"]["z"] = 4
    r.view("front", front)
    return r, r.ground()


def _size(style="simple"):
    """size_cm from the simple drawing's box (the middle style): h = H_CM, w as drawn, d the real width."""
    x0, y0, x1, y1 = bounds(_rig(style)[0].shapes())
    return {"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0)), "d": D_CM}


def build(style: str) -> Rig:
    r, _ = _rig(style)
    r.asset(size_cm=_size())
    for name, side, front in (("driver", "plain", "front"), ("empty", "empty", "empty@front")):
        r.state(name, {"driver": {"swap": side}})
        r.state(f"{name}@front", {"driver": {"swap": front}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        trim = dict(zip(("trim", "num"), WHITE_TRIM[style])) if name == "white" else {"num": ink}
        r.variant("colour", name, colours={"body": fill, "line": ink, **trim})
    r.data["description"] = (
        f"{style.capitalize()} racing car (open-wheel single-seater), side view facing right: {LOOK[style]}; red "
        "body, white front and rear wings, number 7 roundel, driver in a yellow helmet; colour variants "
        f"{', '.join(VARIANTS)} (white has red wings); front view. Drives with spinning wheels (wheel_1 rear, wheel_2 front). States "
        "driver (rest) / empty (no driver in the cockpit). Drawing-less part seat in the cockpit: with state empty, "
        "attach a character there.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "racing_car"),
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
        sheet.save(os.path.join(a.out, f"racing_car-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
