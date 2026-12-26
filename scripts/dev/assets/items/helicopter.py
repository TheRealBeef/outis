#!/usr/bin/env python3
""""helicopter" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root at the cabin's middle: cabin + tail boom + fin, one hull) + skids (landing skids and
  their struts, behind the cabin) + mast (rotor mast and hub) + rotor (main blades, pivot on the hub: a rotor clip
  turns it) + tail_rotor (pivot on its hub on the fin) + seat (drawing-less spot in the cabin: attach a pilot), the
  same in every style;
- ``PROPS``: proportions per style (cabin, boom, fin, skid, rotor span);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states (parked, flying) + colour variants.

    python scripts/dev/assets/items/helicopter.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/helicopter.py --style simple --save

States: ``parked`` = the blades drawn (the rest drawing); ``flying`` = both rotors as pale spinning blur discs.
Airborne: no ground shadow, default motion float (hover; items row). Drawn side, facing right (nose right, tail
boom left); the skids stand on y 0. Rig coords: y down, x 0 under the middle; light from the top left.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import (Rig, bounds, chord_split, clip, crescent, ellipse_points, even, fillet,  # noqa: E402
                        ribbon, soft, spline, split_pieces)

META = dict(id="helicopter", name="helicopter", emoji="1F681", group="travel_places", subgroup="transport-air",
            tags=["helicopter", "chopper", "aircraft", "rotor", "transport", "airborne", "flying"], kind="vehicle",
            template="object_rigid", drawn="side", main="body", tier=1,
            aliases=["chopper", "copter", "heli", "rotorcraft"])
H_CM = 300

SKELETON = {"body": (None, 1, "body"), "skids": ("body", 0, None), "mast": ("body", 0, None),
            "rotor": ("mast", 3, None), "tail_rotor": ("body", 2, None), "seat": ("body", 4, None)}

PROPS = {
    "rounded": {"cx": 18, "cy": -62, "rx": 64, "ry": 40, "by": -70, "bx": -158, "bw0": 15, "bw1": 9, "fh": 46,
                "fw": 30, "sk": -7, "sl": -46, "sr": 74, "st": (-12, 46), "sw": 5.5, "ry_top": -128, "span": 150,
                "bt": 6, "tr": 19, "mh": 14},
    "simple": {"cx": 20, "cy": -58, "rx": 66, "ry": 36, "by": -66, "bx": -172, "bw0": 13, "bw1": 7, "fh": 40,
               "fw": 28, "sk": -6, "sl": -46, "sr": 78, "st": (-14, 48), "sw": 4.5, "ry_top": -118, "span": 160,
               "bt": 6, "tr": 17, "mh": 12},
    "professional": {"cx": 26, "cy": -52, "rx": 64, "ry": 30, "by": -62, "bx": -150, "bw0": 11, "bw1": 6,
                     "fh": 36, "fw": 26, "sk": -5, "sl": -52, "sr": 84, "st": (-16, 50), "sw": 3,
                     "ry_top": -100, "span": 150, "bt": 2.8, "tr": 18, "mh": 11},
}


def joints(P):
    tx, ty = P["bx"] + 8, P["by"] - P["fh"] * 0.45
    return {"body": (0.0, P["cy"]), "skids": (P["cx"], P["sk"]), "mast": (P["cx"] - 6, P["cy"] - P["ry"] + 2),
            "rotor": (P["cx"] - 6, P["ry_top"]), "tail_rotor": (tx, ty), "seat": (P["cx"] + 6, P["cy"] + 8)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def boom_pts(P, n=10):
    """Tail boom: from inside the cabin back to the fin, tapering; upper edge level, lower edge rising."""
    x0, x1 = P["cx"] - P["rx"] * 0.3, P["bx"]
    top0, top1 = P["by"] - P["bw0"], P["by"] - P["bw1"] * 1.2
    bot0, bot1 = P["by"] + P["bw0"] * 1.6, P["by"] + P["bw1"]
    up = [(x0 + (x1 - x0) * i / n, top0 + (top1 - top0) * i / n) for i in range(n + 1)]
    lo = [(x0 + (x1 - x0) * i / n, bot0 + (bot1 - bot0) * (i / n) ** 0.7) for i in range(n + 1)]
    return up + lo[::-1]


def fin_pts(P):
    """Vertical fin at the boom tip, swept back (to the left)."""
    bx, by, fh, fw = P["bx"], P["by"], P["fh"], P["fw"]
    return [(bx + fw * 0.7, by - 2), (bx - 2, by - fh), (bx - fw * 0.45, by - fh - 2), (bx - fw * 0.3, by + 8),
            (bx + 6, by + 10)]


def cabin_pts(P, n=40, inset=0.0):
    return ellipse_points(P["cx"], P["cy"], P["rx"] - inset, P["ry"] - inset, n)


def skid_y(P):
    return P["sk"]


def tail_rotor_blades(r, c, R, w, fill, **kw):
    """Two crossed blades (an X) on the tail rotor hub."""
    x, y = c
    for dx, dy in ((0.72, -0.7), (0.72, 0.7)):
        r.capsule((x - dx * R, y - dy * R), (x + dx * R, y + dy * R), w, w, fill, **kw)


def draw_rounded(r, J, P):
    part(r, J, "body")
    cab = cabin_pts(P, 48)
    r.poly(cab, "$body", smooth=True)
    r.capsule((P["cx"] - P["rx"] * 0.4, P["by"] + 3), (P["bx"] + 4, P["by"]), P["bw0"], P["bw1"], "$body")
    r.poly(even(soft(fin_pts(P), 7), 3), "$body", smooth=True)
    win = clip(cabin_pts(P, 48, 9), [(P["cx"] + 8, P["cy"] - 60), (P["cx"] + 90, P["cy"] - 60),
                                     (P["cx"] + 90, P["cy"] + 4), (P["cx"] + 8, P["cy"] + 4)])
    r.poly(even(fillet(win, 8, 6), 3), "$glass", smooth=True, stroke="none")
    r.ellipse(P["cx"] - 22, P["cy"] - 8, 14, 13, "$glass", stroke="none")
    band = clip(cabin_pts(P, 48, 6), [(P["cx"] - 90, P["cy"] + 14), (P["cx"] + 90, P["cy"] + 14),
                                      (P["cx"] + 90, P["cy"] + 24), (P["cx"] - 90, P["cy"] + 24)])
    r.poly(even(band, 3), "$trim", smooth=True, stroke="none")
    r.poly(crescent(P["cx"], P["cy"], P["rx"] - 6, P["ry"] - 6, 10, 120, 10), "$body.shade", smooth=True,
           stroke="none")
    part(r, J, "skids")
    y = skid_y(P)
    for sx in P["st"]:
        r.capsule((sx, y), (sx + 3, P["cy"] + P["ry"] - 8), 5, 5, "$metal")
    r.capsule((P["sl"], y), (P["sr"] - 8, y), P["sw"], P["sw"], "$metal")
    r.capsule((P["sr"] - 10, y), (P["sr"] + 4, y - 9), P["sw"], P["sw"], "$metal")
    part(r, J, "mast")
    mx, my = J["mast"]
    r.capsule((mx, my + 6), (mx, P["ry_top"] + 2), 7, 7, "$metal")
    part(r, J, "rotor")
    rx, ry = J["rotor"]
    r.capsule((rx - P["span"], ry), (rx + P["span"], ry), P["bt"], P["bt"], "$blade")
    r.ellipse(rx, ry, 13, 8, "$metal")
    r.draw("blur")
    r.ellipse(rx, ry, P["span"] + 6, 9, "$blur", opacity=0.55, stroke="none")
    r.ellipse(rx, ry, 13, 8, "$metal")
    r.draw()
    part(r, J, "tail_rotor")
    c = J["tail_rotor"]
    tail_rotor_blades(r, c, P["tr"], 4.5, "$blade")
    r.circle(c[0], c[1], 6, "$metal")
    r.draw("blur")
    r.circle(c[0], c[1], P["tr"] + 3, "$blur", opacity=0.55, stroke="none")
    r.circle(c[0], c[1], 6, "$metal")
    r.draw()
    part(r, J, "seat")


def cabin_simple(P):
    cx, cy, rx, ry = P["cx"], P["cy"], P["rx"], P["ry"]
    return [(cx - rx, cy - ry * 0.35), (cx - rx * 0.7, cy - ry), (cx + rx * 0.25, cy - ry),
            (cx + rx * 0.75, cy - ry * 0.6), (cx + rx, cy + ry * 0.05), (cx + rx * 0.82, cy + ry * 0.7),
            (cx + rx * 0.5, cy + ry), (cx - rx * 0.75, cy + ry), (cx - rx, cy + ry * 0.4)]


def draw_simple(r, J, P):
    part(r, J, "body")
    cab = cabin_simple(P)
    r.poly(fillet(cab, 4, 3), "$body")
    bp = boom_pts(P, 1)
    r.poly(fillet(bp, 3, 3), "$body")
    r.poly(fillet(fin_pts(P), 3, 3), "$body")
    cx, cy, rx, ry = P["cx"], P["cy"], P["rx"], P["ry"]
    win = [(cx + rx * 0.22, cy - ry + 8), (cx + rx * 0.64, cy - ry * 0.5), (cx + rx * 0.8, cy + 2),
           (cx + rx * 0.22, cy + 2)]
    r.poly(fillet(win, 3, 3), "$glass", stroke="none")
    r.poly(fillet([(cx - 36, cy - 20), (cx - 8, cy - 20), (cx - 8, cy + 2), (cx - 36, cy + 2)], 3, 3), "$glass",
           stroke="none")
    r.poly([(cx - rx + 10, cy + 12), (cx + rx * 0.86 - 4, cy + 12), (cx + rx * 0.72, cy + 23),
            (cx - rx + 12, cy + 23)], "$trim", stroke="none")
    _, dark = chord_split(cab, (cx - 10, cy + ry + 6), (cx + rx + 6, cy - 6), least=6)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    part(r, J, "skids")
    y = skid_y(P)
    for sx in P["st"]:
        r.poly([(sx - 3.5, y), (sx + 3.5, y), (sx + 6.5, cy + ry - 6), (sx - 0.5, cy + ry - 6)], "$metal")
    r.poly(fillet([(P["sl"], y - P["sw"]), (P["sr"] - 6, y - P["sw"]), (P["sr"] + 6, y - P["sw"] - 10),
                   (P["sr"] + 8, y - P["sw"] - 4), (P["sr"] - 4, y + P["sw"]), (P["sl"], y + P["sw"])], 2, 3),
           "$metal")
    part(r, J, "mast")
    mx, my = J["mast"]
    r.poly([(mx - 5, my + 6), (mx + 5, my + 6), (mx + 4, P["ry_top"] + 2), (mx - 4, P["ry_top"] + 2)], "$metal")
    part(r, J, "rotor")
    rx_, ry_ = J["rotor"]
    r.poly([(rx_ - P["span"], ry_ - P["bt"] * 0.6), (rx_ + P["span"], ry_ - P["bt"] * 0.6),
            (rx_ + P["span"], ry_ + P["bt"]), (rx_ - P["span"], ry_ + P["bt"])], "$blade")
    r.poly(fillet([(rx_ - 12, ry_ - 6), (rx_ + 12, ry_ - 6), (rx_ + 10, ry_ + 6), (rx_ - 10, ry_ + 6)], 2, 3),
           "$metal")
    r.draw("blur")
    r.poly([(rx_ - P["span"] - 6, ry_), (rx_ - P["span"] * 0.6, ry_ - 7), (rx_ + P["span"] * 0.6, ry_ - 7),
            (rx_ + P["span"] + 6, ry_), (rx_ + P["span"] * 0.6, ry_ + 7), (rx_ - P["span"] * 0.6, ry_ + 7)],
           "$blur", opacity=0.55, stroke="none")
    r.poly(fillet([(rx_ - 12, ry_ - 6), (rx_ + 12, ry_ - 6), (rx_ + 10, ry_ + 6), (rx_ - 10, ry_ + 6)], 2, 3),
           "$metal")
    r.draw()
    part(r, J, "tail_rotor")
    c = J["tail_rotor"]
    R = P["tr"]
    for sgn in (1, -1):
        r.poly([(c[0] - 0.7 * R - 2, c[1] + sgn * 0.7 * R - 2), (c[0] - 0.7 * R + 2, c[1] + sgn * 0.7 * R + 2),
                (c[0] + 0.7 * R + 2, c[1] - sgn * 0.7 * R + 2), (c[0] + 0.7 * R - 2, c[1] - sgn * 0.7 * R - 2)]
               if sgn > 0 else
               [(c[0] - 0.7 * R + 2, c[1] - 0.7 * R - 2), (c[0] - 0.7 * R - 2, c[1] - 0.7 * R + 2),
                (c[0] + 0.7 * R - 2, c[1] + 0.7 * R + 2), (c[0] + 0.7 * R + 2, c[1] + 0.7 * R - 2)], "$blade")
    r.circle(c[0], c[1], 5.5, "$metal")
    r.draw("blur")
    r.circle(c[0], c[1], R + 3, "$blur", opacity=0.55, stroke="none")
    r.circle(c[0], c[1], 5.5, "$metal")
    r.draw()
    part(r, J, "seat")


def fuselage_pro(P):
    cx, cy, rx, ry = P["cx"], P["cy"], P["rx"], P["ry"]
    by, bx = P["by"], P["bx"]
    ctrl = [(cx + rx, cy + ry * 0.15), (cx + rx * 0.82, cy + ry * 0.75), (cx + rx * 0.4, cy + ry),
            (cx - rx * 0.4, cy + ry), (cx - rx * 0.85, cy + ry * 0.55), (cx - rx * 1.25, by + P["bw0"] * 0.9),
            (bx + 30, by + P["bw1"] + 1), (bx, by + P["bw1"]), (bx, by - P["bw1"]),
            (bx + 30, by - P["bw1"] - 1), (cx - rx * 1.2, by - P["bw0"] - 2), (cx - rx * 0.75, cy - ry * 0.9),
            (cx - rx * 0.3, cy - ry * 1.12), (cx + rx * 0.2, cy - ry * 1.0), (cx + rx * 0.7, cy - ry * 0.62)]
    return spline(ctrl, per=5)


def draw_professional(r, J, P):
    cx, cy, rx, ry = P["cx"], P["cy"], P["rx"], P["ry"]
    part(r, J, "body")
    hull = fuselage_pro(P)
    r.poly(hull, "$body")
    r.poly(fillet(fin_pts(P), [2, 3, 3, 2, 2], 3), "$body")
    canopy = clip(hull, [(cx + rx * 0.18, cy - ry - 10), (cx + rx + 10, cy - ry - 10), (cx + rx + 10, cy + 3),
                         (cx + rx * 0.18, cy + 3)])
    canopy = [(x - 2 if x > cx + rx * 0.5 else x, y + 3 if y < cy - ry * 0.5 else y) for x, y in canopy]
    for pc in split_pieces(canopy):
        r.poly(pc, "$glass")
    r.poly(fillet([(cx - 40, cy - 22), (cx - 4, cy - 22), (cx - 4, cy + 2), (cx - 40, cy + 2)], 4, 3), "$glass")
    stripe = clip(hull, [(cx - rx - 20, cy + 12), (cx + rx + 10, cy + 12), (cx + rx + 10, cy + 18),
                         (cx - rx - 20, cy + 18)])
    for pc in split_pieces(stripe):
        r.poly(pc, "$trim")
    _, dark = chord_split(hull, (P["bx"], P["by"] + 3), (cx + rx + 10, cy + ry * 0.4), least=4)
    if dark:
        for pc in split_pieces(dark):
            r.poly(pc, "$body.shade", stroke="none")
    r.poly([(cx - 2.5, cy - 24), (cx + 2, cy - 24), (cx + 2, cy + 22), (cx - 2.5, cy + 22)], "$body.shade",
           stroke="none")
    r.poly(ribbon([(cx + rx * 0.4, cy - ry * 0.55), (cx + rx * 0.58, cy - ry * 0.4), (cx + rx * 0.7, cy - ry * 0.2)],
                  3.0, 1.5, tip=3), "#ffffff", smooth=True, stroke="none")
    r.poly(ribbon([(cx - rx * 0.6, cy - ry * 0.72), (cx - rx * 0.3, cy - ry * 0.9), (cx, cy - ry * 0.88)],
                  3.0, 1.5, tip=3), "$body.light", smooth=True, stroke="none")
    part(r, J, "skids")
    y = skid_y(P)
    for sx in P["st"]:
        r.poly([(sx - 2, y), (sx + 2, y), (sx + 6, cy + ry - 6), (sx + 2, cy + ry - 6)], "$metal")
    r.poly(fillet([(P["sl"], y - P["sw"]), (P["sr"] - 4, y - P["sw"]), (P["sr"] + 8, y - P["sw"] - 8),
                   (P["sr"] + 9, y - P["sw"] - 4), (P["sr"] - 2, y + P["sw"]), (P["sl"], y + P["sw"])], 2, 3),
           "$metal")
    part(r, J, "mast")
    mx, my = J["mast"]
    r.poly(fillet([(mx - 14, my + 6), (mx + 12, my + 6), (mx + 8, my - 6), (mx - 10, my - 6)], 3, 3), "$body")
    r.poly([(mx - 3, my - 4), (mx + 3, my - 4), (mx + 3, P["ry_top"] + 2), (mx - 3, P["ry_top"] + 2)], "$metal")
    part(r, J, "rotor")
    rx_, ry_ = J["rotor"]
    s, t = P["span"], P["bt"]
    r.poly([(rx_ - s, ry_ + 1), (rx_ - s + 4, ry_ - t), (rx_ + s - 4, ry_ - t), (rx_ + s, ry_ + 1),
            (rx_ + s - 4, ry_ + t), (rx_ - s + 4, ry_ + t)], "$blade")
    r.poly(fillet([(rx_ - 9, ry_ - 4), (rx_ + 9, ry_ - 4), (rx_ + 7, ry_ + 5), (rx_ - 7, ry_ + 5)], 2, 3), "$metal")
    r.draw("blur")
    r.ellipse(rx_, ry_, s + 4, 6, "$blur", opacity=0.5, stroke="none")
    r.poly(fillet([(rx_ - 9, ry_ - 4), (rx_ + 9, ry_ - 4), (rx_ + 7, ry_ + 5), (rx_ - 7, ry_ + 5)], 2, 3), "$metal")
    r.draw()
    part(r, J, "tail_rotor")
    c = J["tail_rotor"]
    R = P["tr"]
    tail_rotor_blades(r, c, R, 2.6, "$blade")
    r.circle(c[0], c[1], 4.5, "$metal")
    r.draw("blur")
    r.circle(c[0], c[1], R + 2, "$blur", opacity=0.5, stroke="none")
    r.circle(c[0], c[1], 4.5, "$metal")
    r.draw()
    part(r, J, "seat")


COLOURS = {
    "rounded": {"body": "#e8443a", "glass": "#bfe3ff", "metal": "#9aa3ad", "blade": "#6b7380", "trim": "#fff3dc",
                "blur": "#c9d2dc", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "glass": "#bfe3ff", "metal": "#9aa3ad", "blade": "#6b7380", "trim": "#fff3dc",
               "blur": "#c9d2dc", "line": "#8e2a22"},
    "professional": {"body": "#c94a3f", "glass": "#b9d6ee", "metal": "#9b9ea3", "blade": "#6b7380",
                     "trim": "#f8efdc", "blur": "#c4cad1", "line": "#521e19"},
}
VARIANTS = {
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"),
               "professional": ("#e2b843", "#5a4518")},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "white": {"rounded": ("#f4f6f8", "#4a4f5a"), "simple": ("#f4f6f8", "#6b717c"),
              "professional": ("#eef0f2", "#4a4f57")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky egg cabin with a big round glass bubble, pill tail boom and pill skids",
        "simple": "straight-sided cut-card cabin with a faceted window, a chord shade, tapered boom and block skids",
        "professional": "real-ratio light helicopter: framed canopy, long tapering boom with fin and stabiliser, "
                        "thin skids, long blades, gloss streak"}


def _size(style="simple"):
    """size_cm from the simple drawing's box (the middle style): h = H_CM, w as drawn."""
    rr = _rig(style)
    x0, y0, x1, y1 = bounds(rr.shapes())
    return {"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0))}


def _rig(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Helicopter", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.ground()
    return r


def build(style: str) -> Rig:
    r = _rig(style)
    r.asset(size_cm=_size())
    r.state("parked", {"rotor": {"swap": "plain"}, "tail_rotor": {"swap": "plain"}})
    r.state("flying", {"rotor": {"swap": "blur"}, "tail_rotor": {"swap": "blur"}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} helicopter, side view facing right: {LOOK[style]}; red body, "
                             f"colour variants {', '.join(VARIANTS)}. States parked (blades drawn) / flying (both "
                             "rotors a spinning blur); parts rotor (pivot on the hub) and tail_rotor (pivot on its "
                             "hub) for a rotor turn; part seat = the cabin spot a pilot attaches to; airborne: no "
                             "ground shadow, hovers (float).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "helicopter"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"helicopter-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
