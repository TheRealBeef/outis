#!/usr/bin/env python3
""""airplane" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: fuselage) + fin (tail fin, livery colour) + wing (near wing) + wing_l (far wing tip
  peeking over the fuselage, shade) + stab / stab_l (near / far tailplane) + engine (nacelle under the near wing)
  + gear_nose / gear_main (landing gear struts: stowed in the belly at rest, a state swings them down) +
  wheel_1 / wheel_2 (the wheels on the struts: the drive clip turns them), the same in every style;
- ``PROPS``: proportions per style (fuselage length / height, fin, wings, engine, gear);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states (flying = rest, taxi, take-off, landing) + livery
  colour variants.

    python scripts/dev/assets/items/airplane.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/airplane.py --style simple --save

Airliner, drawn side, facing right (nose right). Rest = in flight, gear up (no ground shadow: items row);
take-off / landing pitch the nose up about the main wheels with the gear down, taxi = level on its wheels.
Rig coords: y down, belly at y 0 before r.ground(); light from the top left (shade lower right / underside).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, even, fillet, soft, split_pieces, _shape_pts, in_px  # noqa: E402

META = dict(id="airplane", name="airplane", emoji="2708 FE0F", group="travel_places", subgroup="transport-air",
            tags=["airplane", "aeroplane", "plane", "jet", "airliner", "aircraft", "airborne", "flying", "flight",
                  "travel", "transport", "sky"], kind="vehicle", template="object_rigid", drawn="side", main="hull",
            tier=1, aliases=["aeroplane", "plane", "jet", "airliner", "aircraft", "jet plane"])

SKELETON = {"body": (None, 2, "body"), "wing_l": ("body", -3, None), "stab_l": ("body", -2, None),
            "fin": ("body", 1, None), "gear_nose": ("body", -1, None), "wheel_1": ("gear_nose", -1, None),
            "gear_main": ("body", -1, None), "wheel_2": ("gear_main", -1, None), "stab": ("body", 3, None),
            "wing": ("body", 4, None), "engine": ("wing", 5, None)}

# rig px (belly at y 0, before ground): x0 / x1 tail tip / nose tip, T fuselage top, bx where the belly starts
# to rise to the tail, ty0 / ty1 tail cone top / bottom at x0; fin: fr0 / fr1 root front / back x, ft fin top
# y, fx0 / fx1 tip front / back x; wing: w = (root lead x, root trail x, root y, tip lead x, tip trail x, tip
# y); far wing tip wf = (lead x, trail x, tip y); tailplane s = (root lead x, root trail x, root y, tip lead
# x, tip trail x, tip y); engine e = (cx, cy, rx, ry); windows win = (y, x start, x end, count, half size);
# gear: gn / gm = nose / main pivot x, gy pivot y, gl leg length, rn / rm wheel radius
PROPS = {
    "rounded": {"x0": -128, "x1": 132, "T": -48, "bx": -40, "ty0": -50, "ty1": -32, "fr0": -86, "fr1": -126,
                "ft": -104, "fx0": -124, "fx1": -146, "w": (44, -14, -16, -46, -70, 20), "wf": (-34, -56, -70),
                "s": (-106, -134, -32, -150, -166, -16), "e": (22, 8, 26, 13), "win": (-28, -78, 82, 7, 5.5),
                "gn": 104, "gm": -8, "gy": -12, "gl": 30, "rn": 9.5, "rm": 10.5},
    "simple": {"x0": -150, "x1": 150, "T": -38, "bx": -50, "ty0": -40, "ty1": -28, "fr0": -106, "fr1": -146,
               "ft": -98, "fx0": -142, "fx1": -162, "w": (40, -16, -14, -52, -72, 14), "wf": (-46, -64, -62),
               "s": (-118, -146, -28, -158, -172, -12), "e": (18, 5, 24, 10), "win": (-24, -96, 100, 9, 4.3),
               "gn": 112, "gm": -8, "gy": -10, "gl": 28, "rn": 8.5, "rm": 9},
    "professional": {"x0": -160, "x1": 162, "T": -34, "bx": -58, "ty0": -36, "ty1": -26, "fr0": -112,
                     "fr1": -156, "ft": -96, "fx0": -150, "fx1": -170, "w": (36, -18, -12, -62, -80, 12),
                     "wf": (-56, -72, -56), "s": (-126, -154, -25, -166, -180, -12), "e": (16, 4, 22, 8.5),
                     "win": (-22, -108, 112, 14, 2.8), "gn": 124, "gm": -10, "gy": -9, "gl": 24, "rn": 5.5,
                     "rm": 7},
}
CM_PER_PX = 11.5
TAKE_OFF = -10
LANDING = -4
DEPLOY = -90


def joints(P):
    return {"body": (0.0, -P["T"] * 0.0 - 0.0), "wing_l": (P["wf"][0], P["T"] + 6), "stab_l": (P["s"][0], P["T"]),
            "fin": ((P["fr0"] + P["fr1"]) / 2, P["T"]), "gear_nose": (P["gn"], P["gy"]),
            "wheel_1": (P["gn"] - P["gl"], P["gy"]), "gear_main": (P["gm"], P["gy"]),
            "wheel_2": (P["gm"] - P["gl"], P["gy"]), "stab": (P["s"][0], P["s"][2]),
            "wing": (P["w"][0] - 10, P["w"][2]), "engine": (P["e"][0], P["e"][1])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def hull_corners(P):
    """The fuselage side outline as corner points (tail tip top -> nose -> belly -> tail tip bottom)."""
    x0, x1, T = P["x0"], P["x1"], P["T"]
    return [(x0, P["ty0"]), (x0 + 40, T), (x1 - 42, T), (x1 - 16, T * 0.8), (x1, T * 0.42), (x1 - 4, T * 0.14),
            (x1 - 24, 0), (P["bx"], 0), (x0, P["ty1"])]


def wing_pts(P):
    a, b, y, c, d, ty = P["w"]
    return [(a, y - 3), (b, y), (d, ty), (c, ty)]


def far_wing_pts(P):
    a, b, y, c, d, ty = P["w"]
    fl, ft, fy = P["wf"]
    return [(a - 6, P["T"] + 8), (b + 2, P["T"] + 8), (ft, fy), (fl, fy)]


def stab_pts(P):
    a, b, y, c, d, ty = P["s"]
    return [(a, y), (b, y + 1), (d, ty), (c, ty)]


def far_stab_pts(P):
    a, b, y, c, d, ty = P["s"]
    return [(a - 2, P["T"] + 4), (b, P["T"] + 4), (d + 4, P["T"] - 14), (c + 6, P["T"] - 14)]


def fin_pts(P):
    T = P["T"]
    return [(P["fr0"], T + 6), (P["fx0"], P["ft"]), (P["fx1"], P["ft"]), (P["fr1"] - 6, T + 8)]


def windows_x(P):
    y, xa, xb, n, h = P["win"]
    return [xa + (xb - xa) * i / (n - 1) for i in range(n)]


def gear(r, J, P, style):
    """Struts drawn stowed (lying back along the belly from their pivot); wheels at the strut ends."""
    for g, w, rad in (("gear_nose", "wheel_1", P["rn"]), ("gear_main", "wheel_2", P["rm"])):
        px, py = J[g]
        wx, wy = J[w]
        part(r, J, g)
        sw = 8.0 if style == "rounded" else (8.0 if style == "simple" else 4.4)
        if style == "rounded":
            r.capsule((px + 2, py), (wx, wy), sw / 2, fill="$metal")
        else:
            r.poly([(px + 2, py - sw / 2), (wx, wy - sw / 2), (wx, wy + sw / 2), (px + 2, py + sw / 2)], "$metal")
        part(r, J, w)
        r.circle(wx, wy, rad, "$tyre")
        r.circle(wx, wy, rad * (0.45 if style == "rounded" else 0.5), "$metal", stroke="none")


def draw_rounded(r, J, P):
    hull = soft(hull_corners(P), 18, 40)
    part(r, J, "body").poly(hull, "$hull", smooth=True)
    inner = [(x, y) for x, y in soft(hull_corners(P), 18, 40)]
    for pc in split_pieces(clip(inner, [(P["x0"] - 5, -10), (P["x1"] + 5, -6), (P["x1"] + 5, 5),
                                        (P["x0"] - 5, 5)])):
        r.poly(pc, "$hull.shade", stroke="none")
    for pc in split_pieces(clip(inner, [(P["x0"] + 20, -21), (P["x1"] + 5, -21), (P["x1"] + 5, -13),
                                        (P["x0"] + 20, -13)])):
        r.poly(pc, "$livery", stroke="none")
    y, *_, h = P["win"]
    for x in windows_x(P):
        r.circle(x, y, h, "$glass", stroke="none")
    x1, T = P["x1"], P["T"]
    r.poly(even(fillet([(x1 - 34, T * 0.74), (x1 - 15, T * 0.7), (x1 - 7, T * 0.5), (x1 - 34, T * 0.5)], 5), 2.5),
           "$glass", smooth=True, stroke="none")
    part(r, J, "wing_l").poly(soft(far_wing_pts(P), 9, 20), "$wing.shade", smooth=True)
    part(r, J, "stab_l").poly(soft(far_stab_pts(P), 7, 18), "$wing.shade", smooth=True)
    part(r, J, "fin").poly(soft(fin_pts(P), 12, 24), "$livery", smooth=True)
    gear(r, J, P, "rounded")
    part(r, J, "stab").poly(soft(stab_pts(P), 7, 18), "$wing", smooth=True)
    part(r, J, "wing").poly(soft(wing_pts(P), 9, 26), "$wing", smooth=True)
    cx, cy, rx, ry = P["e"]
    part(r, J, "engine").poly(soft([(cx - rx, cy - ry), (cx + rx, cy - ry), (cx + rx, cy + ry),
                                    (cx - rx, cy + ry)], ry * 0.9, 26), "$livery", smooth=True)
    r.ellipse(cx + rx - 6, cy, 4.5, ry - 4, "$livery.shade", stroke="none")


def draw_simple(r, J, P):
    x1, T = P["x1"], P["T"]
    hull = fillet(hull_corners(P), 4, 2)
    part(r, J, "body").poly(hull, "$hull")
    _, dark = chord_split(hull, (P["x0"] - 10, -9), (x1 + 10, -12), least=4)
    if dark:
        r.poly(dark, "$hull.shade", stroke="none")
    stripe = clip(hull, [(P["x0"] + 26, -17), (x1 + 5, -18), (x1 + 5, -8.5), (P["x0"] + 26, -8.5)])
    for pc in split_pieces(stripe):
        r.poly(pc, "$livery", stroke="none")
    y, *_, h = P["win"]
    for x in windows_x(P):
        r.rect(x - h, y - h * 1.1, 2 * h, 2.2 * h, "$glass", r=0.6, stroke="none")
    r.poly([(x1 - 32, T * 0.74), (x1 - 15, T * 0.72), (x1 - 8, T * 0.5), (x1 - 32, T * 0.5)], "$glass",
           stroke="none")
    part(r, J, "wing_l").poly(fillet(far_wing_pts(P), 2.5, 2), "$wing.shade")
    part(r, J, "stab_l").poly(fillet(far_stab_pts(P), 2, 2), "$wing.shade")
    fin = fillet(fin_pts(P), 3, 2)
    part(r, J, "fin").poly(fin, "$livery")
    _, fd = chord_split(fin, (P["fr0"] + 8, P["T"] + 8), (P["fx1"] - 4, P["ft"] - 4), least=4)
    if fd:
        r.poly(fd, "$livery.shade", stroke="none")
    gear(r, J, P, "simple")
    part(r, J, "stab").poly(fillet(stab_pts(P), 2, 2), "$wing")
    wing = fillet(wing_pts(P), 3, 2)
    part(r, J, "wing").poly(wing, "$wing")
    a, b, wy, c, d, ty = P["w"]
    _, wd = chord_split(wing, (b - 10, wy + 12), (a + 10, wy + 4), least=4)
    if wd:
        r.poly(wd, "$wing.shade", stroke="none")
    cx, cy, rx, ry = P["e"]
    eng = fillet([(cx - rx, cy - ry), (cx + rx - 3, cy - ry), (cx + rx, cy - ry + 4), (cx + rx, cy + ry - 4),
                  (cx + rx - 3, cy + ry), (cx - rx + 6, cy + ry), (cx - rx, cy + ry - 4)], 2, 2)
    part(r, J, "engine").poly(eng, "$livery")
    _, ed = chord_split(eng, (cx - rx - 2, cy - 1), (cx + rx + 2, cy), least=3)
    if ed:
        r.poly(ed, "$livery.shade", stroke="none")
    r.rect(cx + rx - 10, cy - ry + 3, 9, 2 * ry - 6, "$metal", stroke="none")


def draw_professional(r, J, P):
    x0, x1, T = P["x0"], P["x1"], P["T"]
    hull = even(fillet(hull_corners(P), 10, 6), 2.5)
    part(r, J, "body").poly(hull, "$hull", smooth=True)
    for pc in split_pieces(clip(hull, [(x0 - 5, -8), (x1 + 5, -9), (x1 + 5, 5), (x0 - 5, 5)])):
        r.poly(pc, "$hull.shade", stroke="none")
    for pc in split_pieces(clip(hull, [(x0 + 34, -15.5), (x1 + 5, -15.5), (x1 + 5, -11), (x0 + 34, -11)])):
        r.poly(pc, "$livery")
    y, *_, h = P["win"]
    for x in windows_x(P):
        r.rect(x - h * 0.85, y - h * 1.15, h * 1.7, h * 2.3, "$glass", r=h * 0.8)
    r.rect(x1 - 66, y - 5, 6, 15, "$hull.shade", r=1.5, stroke="none")
    r.poly([(x1 - 30, T * 0.74), (x1 - 15, T * 0.73), (x1 - 8, T * 0.52), (x1 - 30, T * 0.52)], "$glass")
    r.poly([(x0 + 60, T + 2.5), (x1 - 50, T + 2.5), (x1 - 56, T + 7), (x0 + 64, T + 7)], "#ffffff",
           stroke="none")
    part(r, J, "wing_l").poly(fillet(far_wing_pts(P), 2, 3), "$wing.shade")
    part(r, J, "stab_l").poly(fillet(far_stab_pts(P), 2, 3), "$wing.shade")
    fin = fillet(fin_pts(P), 3, 3)
    part(r, J, "fin").poly(fin, "$livery")
    _, fd = chord_split(fin, (P["fr1"] + 6, T + 6), (P["fx1"] + 2, P["ft"] + 2), least=3)
    if fd:
        r.poly(fd, "$livery.shade", stroke="none")
    gear(r, J, P, "professional")
    part(r, J, "stab").poly(fillet(stab_pts(P), 2, 3), "$wing")
    a, b, wy, c, d, ty = P["w"]
    wing = fillet(wing_pts(P), 2.5, 3)
    part(r, J, "wing").poly(wing, "$wing")
    r.poly([(b - 4, wy + 4), (b + 2, wy + 1), (d + 4, ty - 2), (d - 2, ty)], "$wing.shade", stroke="none")
    cx, cy, rx, ry = P["e"]
    eng = fillet([(cx - rx, cy - ry * 0.7), (cx + rx - 4, cy - ry), (cx + rx, cy - ry + 1), (cx + rx, cy + ry - 1),
                  (cx + rx - 4, cy + ry), (cx - rx, cy + ry * 0.6)], 3, 3)
    part(r, J, "engine").poly(eng, "$livery")
    r.poly([(cx - rx, cy + 2), (cx + rx, cy + 3), (cx + rx, cy + ry - 1), (cx + rx - 4, cy + ry),
            (cx - rx + 2, cy + ry * 0.6)], "$livery.shade", stroke="none")
    r.ellipse(cx + rx - 3, cy, 3, ry - 1.5, "$metal")
    r.poly([(cx - rx + 6, cy - ry * 0.6), (cx + rx - 10, cy - ry * 0.82), (cx + rx - 12, cy - ry * 0.2),
            (cx - rx + 8, cy - ry * 0.05)], "$livery.light", stroke="none")


COLOURS = {
    "rounded": {"hull": "#f4f6f8", "livery": "#3d8bff", "wing": "#b8c4d2", "glass": "#3f5f8f",
                "tyre": "#555a63", "metal": "#9aa3ad", "line": "#2f3a48"},
    "simple": {"hull": "#f4f6f8", "livery": "#3d8bff", "wing": "#b8c4d2", "glass": "#3f5f8f",
               "tyre": "#555a63", "metal": "#9aa3ad", "line": "#5f6672"},
    "professional": {"hull": "#eef0f2", "livery": "#3a7cc4", "wing": "#c4cad1", "glass": "#36506f",
                     "tyre": "#555a63", "metal": "#9b9ea3", "line": "#4a4f57"},
}
VARIANTS = {
    "blue": {"rounded": "#3d8bff", "simple": "#3d8bff", "professional": "#3a7cc4"},
    "red": {"rounded": "#e8443a", "simple": "#e8443a", "professional": "#c94a3f"},
    "green": {"rounded": "#5cc46a", "simple": "#5cc46a", "professional": "#4e9a58"},
    "orange": {"rounded": "#ff7a2e", "simple": "#ff9a2e", "professional": "#d9843a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "short fat toy jet with a soft hull, round windows, a big round-tipped fin and a fat engine pod",
        "simple": "straight-sided cut-card airliner with a faceted nose, square windows, block wings and a chord "
                  "shade",
        "professional": "long slim real-ratio airliner with a cheatline, window row, door, winglet, detailed "
                        "engine, underside shade and a gloss streak"}


def _rot(pts, c, deg):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return [(c[0] + (x - c[0]) * ca - (y - c[1]) * sa, c[1] + (x - c[0]) * sa + (y - c[1]) * ca) for x, y in pts]


def _lift(r, pitch, gear_down):
    """The state y that keeps the lowest point on y 0 with the root pitched by ``pitch`` and the gear down."""
    parts = {p["id"]: p for p in r.data["parts"]}
    pts = []
    for pid, p in parts.items():
        own = list(_shape_pts(p.get("shapes") or []))
        if pid in ("gear_nose", "wheel_1", "gear_main", "wheel_2"):
            g = pid if pid.startswith("gear") else ("gear_nose" if pid == "wheel_1" else "gear_main")
            if gear_down:
                own = _rot(own, parts[g]["joint"], DEPLOY)
        pts += own
    root = parts["body"]["joint"]
    return -max(y for _, y in _rot(pts, root, pitch))


def _size():
    """size_cm from the simple drawing's box (the middle style), at CM_PER_PX."""
    from src.gallery.visuals import rigs as R
    raw = _rig("simple").data
    x0, y0, x1, y1 = R.bounds(R.validate_rig(raw)[0])
    return {"h": round((y1 - y0) * CM_PER_PX), "w": round((x1 - x0) * CM_PER_PX)}


def _rig(style: str) -> Rig:
    P = PROPS[style]
    J = dict(joints(P))
    J["body"] = (P["gm"], P["gy"] + P["gl"] + P["rm"])
    r = Rig("Airplane", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.ground()
    return r


def build(style: str) -> Rig:
    r = _rig(style)
    r.asset(size_cm=_size())
    up = {"gear_nose": {"rotate": 0}, "gear_main": {"rotate": 0}}
    down = {"gear_nose": {"rotate": DEPLOY}, "gear_main": {"rotate": DEPLOY}}
    r.state("flying", {"body": {"rotate": 0, "y": 0}, **up})
    r.state("taxi", {"body": {"rotate": 0, "y": in_px(round(_lift(r, 0, True), 2))}, **down})
    r.state("take-off", {"body": {"rotate": TAKE_OFF, "y": in_px(round(_lift(r, TAKE_OFF, True), 2))}, **down})
    r.state("landing", {"body": {"rotate": LANDING, "y": in_px(round(_lift(r, LANDING, True), 2))}, **down})
    for name, per in VARIANTS.items():
        r.variant("colour", name, colours={"livery": per[style]})
    r.data["description"] = (f"{style.capitalize()} airliner in flight, side view facing right: {LOOK[style]}; "
                             f"white fuselage with a blue livery (fin, stripe, engine), livery variants "
                             f"{', '.join(VARIANTS)}. States: flying (rest, gear up), taxi (on its wheels, gear "
                             "down), take-off (nose up 10 degrees about the main wheels, gear down), landing (nose "
                             "up 4 degrees, gear down); the landing gear swings down out of the belly. No ground "
                             "shadow; drive (taxi) turns the wheels.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "airplane"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"airplane-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
