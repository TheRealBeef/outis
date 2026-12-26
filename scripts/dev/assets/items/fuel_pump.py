#!/usr/bin/env python3
"""Fuel pump in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: plinth, red cabinet, header sign) + screen (std screen: the price display) +
  holster (the grey boot on the right side, in front of the spout) + prop (std prop: hose + nozzle, pivot where
  the hose leaves the cabinet), the same in every style;
- ``PROPS``: proportions per style (cabinet half width / top, header, screen box, hose loop);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states idle / pumping.

    python scripts/dev/assets/items/fuel_pump.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/fuel_pump.py --style simple --save

Drawn side (its known face): a tall red cabinet on a grey plinth, a white header sign with a red fuel drop, the
price display near the top, the nozzle hung in its holster on the right with the black hose looping down to the
cabinet. State pumping: the nozzle swings out (hose turns about its root) and the display lights up with digits.
Rig coords: y down, ground at y 0, x 0 under the cabinet centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, bounds, even, shade_split, soft, spline, thick  # noqa: E402
from _digits import block_digits, number_strokes  # noqa: E402

META = dict(id="fuel_pump", name="fuel pump", emoji="26FD", group="travel_places", subgroup="transport-ground",
            tags=["fuel pump", "petrol pump", "gas pump", "petrol station", "gas station", "fuel", "petrol",
                  "diesel", "nozzle", "hose"],
            kind="prop", template="object_rigid", drawn="side", main="body", tier=1,
            aliases=["petrol pump", "gas pump", "fuel dispenser", "gas station"])
REAL_H = 180

SKELETON = {"body": (None, 0), "screen": ("body", 1), "prop": ("body", -1), "holster": ("body", 2)}
PUMP_TURN = 34

PROPS = {
    "rounded": {"cw": 31, "ct": -142, "bw": 37, "bh": 13, "hw": 36, "ht": -170, "sx": -21, "sy": -128, "sw": 42,
                "sh": 30, "root": (27, -40), "hose": [(27, -40), (44, -30), (60, -46), (60, -78), (52, -94)],
                "grip": ((44, -122), (52, -96)), "gw": 12, "hol": (26, -122, 13, 18), "hosew": 7},
    "simple": {"cw": 30, "ct": -144, "bw": 35, "bh": 11, "hw": 34, "ht": -168, "sx": -20, "sy": -130, "sw": 40,
               "sh": 28, "root": (27, -40), "hose": [(27, -40), (42, -30), (56, -44), (56, -78), (50, -94)],
               "grip": ((43, -122), (50, -96)), "gw": 10, "hol": (27, -121, 11, 17), "hosew": 6},
    "professional": {"cw": 27, "ct": -150, "bw": 31, "bh": 8, "hw": 30, "ht": -170, "sx": -18, "sy": -138, "sw": 36,
                     "sh": 22, "root": (24, -40), "hose": [(24, -40), (36, -30), (48, -44), (48, -82), (42, -98)],
                     "grip": ((37, -124), (42, -99)), "gw": 7, "hol": (25, -122, 8, 15), "hosew": 4.5},
}


def joints(P):
    cx = P["sx"] + P["sw"] / 2
    hx, hy, hw, hh = P["hol"]
    return {"body": (0.0, 0.0), "screen": (cx, P["sy"] + P["sh"] / 2), "prop": tuple(P["root"]),
            "holster": (hx + hw / 2, hy + hh / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = {"body": "body", "screen": "screen", "prop": "prop"}.get(pid)
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def drop(cx, cy, h):
    """A fuel drop (pointed top, round bottom) centred on cx, cy, ``h`` tall."""
    import math
    rr = h * 0.36
    by = cy + h / 2 - rr
    pts = [(cx, cy - h / 2)]
    for i in range(13):
        a = math.radians(-30 + 240 * i / 12)
        pts.append((cx + rr * math.cos(a), by + rr * math.sin(a)))
    return [(round(x, 2), round(y, 2)) for x, y in pts]


def hose_line(P):
    return spline(P["hose"], per=6, closed=False)


def spout(P, k=1.0):
    """The spout: from the grip top, forward (left) and down into the holster."""
    (gx, gy), _ = P["grip"]
    hx, hy, hw, hh = P["hol"]
    return [(gx + 1, gy + 3), (hx + hw * 0.9, gy - 2 * k), (hx + hw * 0.45, hy + hh * 0.55)]


def draw_rounded(r, J, P):
    cw, ct, bw, bh = P["cw"], P["ct"], P["bw"], P["bh"]
    part(r, J, "prop")
    r.poly(even(thick(hose_line(P), P["hosew"]), 3), "$hose", smooth=True)
    r.poly(even(thick(spout(P), 6), 2.5), "$spout", smooth=True)
    (gx, gy), (bx, by) = P["grip"]
    r.capsule([gx, gy], [bx, by], P["gw"] / 2, P["gw"] / 2 + 1, "$hose")
    part(r, J, "body")
    r.poly(soft(rect(-cw, ct - 6, cw, -bh + 2), 12, 30), "$body", smooth=True)
    r.poly(soft(rect(-bw, -bh - 2, bw, 0), 6, 20), "$metal", smooth=True)
    r.poly(soft(rect(-P["hw"], P["ht"], P["hw"], ct + 2), 11, 28), "$sign", smooth=True)
    r.poly(drop(0, (P["ht"] + ct) / 2 + 1, 19), "$body", stroke="none")
    r.rrect(-cw + 9, -bh - 52, (cw - 9) * 2, 34, 7, "$body.shade", stroke="none")
    r.rrect(-cw + 12, P["sy"] + P["sh"] + 8, 24, 10, 5, "$metal", stroke="none")
    part(r, J, "screen")
    sx, sy, sw, sh = P["sx"], P["sy"], P["sw"], P["sh"]
    r.rrect(sx, sy, sw, sh, 8, "$screen", stroke="none")
    for s in number_strokes(sx + sw / 2, sy + sh / 2, 13, "00"):
        r.line(s, "$digit", 3.2)
    r.draw("on")
    r.rrect(sx, sy, sw, sh, 8, "$lit", stroke="none")
    for s in number_strokes(sx + sw / 2, sy + sh / 2, 15, "25"):
        r.line(s, "$line", 3.6)
    r.draw()
    part(r, J, "holster")
    hx, hy, hw, hh = P["hol"]
    r.poly(soft(rect(hx, hy, hx + hw, hy + hh), 5, 16), "$metal", smooth=True)


def draw_simple(r, J, P):
    cw, ct, bw, bh = P["cw"], P["ct"], P["bw"], P["bh"]
    a, b = (cw + 6, ct + 30), (-6, 0)

    def shaded(pts, fill, least=6):
        lit, dark = shade_split(pts, a, b, least)
        if dark and lit:
            r.poly(dark, f"{fill}.shade", stroke="none")

    part(r, J, "prop")
    r.poly(thick(hose_line(P), P["hosew"], join="mitre"), "$hose")
    r.poly(thick(spout(P), 5, join="mitre", cap="butt"), "$spout")
    (gx, gy), (bx, by) = P["grip"]
    r.poly([(gx - 5, gy - 2), (gx + 5, gy - 3), (bx + 5, by), (bx - 5, by + 1)], "$hose")
    part(r, J, "body")
    cab = rect(-cw, ct - 4, cw, -bh + 1)
    r.rrect(-cw, ct - 4, cw * 2, ct * -1 - bh + 5, 3, "$body")
    shaded(rect(-cw + 1, ct, cw - 1, -bh), "$body")
    r.rrect(-bw, -bh - 1, bw * 2, bh + 1, 1.5, "$metal")
    shaded(rect(-bw + 1, -bh, bw - 1, -1), "$metal", least=4)
    r.rrect(-P["hw"], P["ht"], P["hw"] * 2, ct - P["ht"] + 2, 3, "$sign")
    hd = [(0, P["ht"] + 5), (6.5, P["ht"] + 13), (6.5, P["ht"] + 17), (3, P["ht"] + 20), (-3, P["ht"] + 20),
          (-6.5, P["ht"] + 17), (-6.5, P["ht"] + 13)]
    r.poly(hd, "$body", stroke="none")
    r.rrect(-cw + 10, P["sy"] + P["sh"] + 7, 22, 8, 1, "$metal", stroke="none")
    del cab
    part(r, J, "screen")
    sx, sy, sw, sh = P["sx"], P["sy"], P["sw"], P["sh"]
    r.rrect(sx, sy, sw, sh, 2, "$screen", stroke="none")
    for q in block_digits(sx + sw / 2, sy + sh / 2, 17, 4.4, "00", aspect=0.8):
        r.poly(q, "$digit", stroke="none")
    r.draw("on")
    r.rrect(sx, sy, sw, sh, 2, "$lit", stroke="none")
    for q in block_digits(sx + sw / 2, sy + sh / 2, 18, 4.6, "47", aspect=0.8):
        r.poly(q, "$line", stroke="none")
    r.draw()
    part(r, J, "holster")
    hx, hy, hw, hh = P["hol"]
    r.rrect(hx, hy, hw, hh, 1.5, "$metal")


def draw_professional(r, J, P):
    cw, ct, bw, bh = P["cw"], P["ct"], P["bw"], P["bh"]
    part(r, J, "prop")
    r.poly(thick(hose_line(P), P["hosew"]), "$hose")
    r.poly(thick(spout(P), 3.2, cap="butt"), "$spout")
    (gx, gy), (bx, by) = P["grip"]
    r.poly([(gx - 4, gy - 3), (gx + 4, gy - 4), (bx + 3.5, by), (bx - 3.5, by + 1)], "$hose")
    r.poly([(gx - 4, gy + 6), (gx - 9, gy + 9), (bx - 8, by - 6), (bx - 3.5, by - 4)], "$metal",
           holes=[[(gx - 6, gy + 10), (bx - 6, by - 7), (bx - 4.5, by - 6)]])
    part(r, J, "body")
    r.rrect(-cw, ct - 3, cw * 2, -ct - bh + 4, 2, "$body")
    r.poly(rect(cw - 7, ct, cw - 0.8, -bh), "$body.shade", stroke="none")
    r.poly([(-cw + 3, ct + 3), (-cw + 6, ct + 3), (-cw + 6, ct + 60), (-cw + 3, ct + 64)], "$body.light",
           stroke="none")
    r.rrect(-cw + 6, -bh - 56, (cw - 6) * 2 - 6, 40, 1.5, "$body.shade", stroke="none")
    r.rrect(-cw + 7.5, -bh - 54.5, (cw - 6) * 2 - 9, 37, 1, "$body", stroke="none")
    r.rrect(-bw, -bh, bw * 2, bh, 1, "$metal")
    r.poly(rect(-bw + 1, -3, bw - 1, -0.6), "$metal.shade", stroke="none")
    r.rrect(-P["hw"], P["ht"], P["hw"] * 2, ct - P["ht"] + 1, 2, "$sign")
    r.poly(rect(-P["hw"] + 1, ct - 4, P["hw"] - 1, ct), "$sign.shade", stroke="none")
    r.poly(drop(0, (P["ht"] + ct) / 2 - 1, 13), "$body")
    r.rrect(P["sx"] - 3, P["sy"] - 3, P["sw"] + 6, P["sh"] + 6, 2, "$bezel")
    for i in range(3):
        r.rrect(-cw + 8 + i * 13, P["sy"] + P["sh"] + 9, 10, 6, 1, "$metal")
    part(r, J, "screen")
    sx, sy, sw, sh = P["sx"], P["sy"], P["sw"], P["sh"]
    r.rrect(sx, sy, sw, sh, 1, "$screen")
    for s in number_strokes(sx + sw / 2, sy + sh / 2, 11, "000"):
        r.line(s, "$digit", 1.8, smooth=False)
    r.draw("on")
    r.rrect(sx, sy, sw, sh, 1, "$lit")
    for s in number_strokes(sx + sw / 2, sy + sh / 2, 12, "250"):
        r.line(s, "$line", 2.0, smooth=False)
    r.poly([(sx + 2, sy + 2), (sx + 12, sy + 2), (sx + 10, sy + 4), (sx + 2, sy + 4)], "#ffffff", stroke="none")
    r.draw()
    part(r, J, "holster")
    hx, hy, hw, hh = P["hol"]
    r.rrect(hx, hy, hw, hh, 1, "$metal")
    r.poly(rect(hx + hw * 0.55, hy + 1, hx + hw - 0.8, hy + hh - 1), "$metal.shade", stroke="none")


COLOURS = {
    "rounded": {"body": "#e8443a", "sign": "#fff3dc", "metal": "#9aa3ad", "hose": "#555a63", "spout": "#b8c4d2",
                "screen": "#bfe3ff", "digit": "#7f9bb5", "lit": "#ffd23f", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "sign": "#fff3dc", "metal": "#9aa3ad", "hose": "#555a63", "spout": "#b8c4d2",
               "screen": "#bfe3ff", "digit": "#7f9bb5", "lit": "#ffd23f", "line": "#8b2923"},
    "professional": {"body": "#c94a3f", "sign": "#f8efdc", "metal": "#9b9ea3", "hose": "#585d66", "spout": "#c4cad1",
                     "screen": "#c9d6c4", "digit": "#8d9b88", "lit": "#e2b843", "bezel": "#5e636b",
                     "line": "#5a221d"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky toy", "simple": "crisp cut-card", "professional": "clean"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Fuel pump", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), -1)})
    r.view("side", {})
    r.state("idle", {"prop": {"rotate": 0}, "screen": {"swap": "plain"}})
    r.state("pumping", {"prop": {"rotate": PUMP_TURN}, "screen": {"swap": "on"}})
    r.data["description"] = (f"{style.capitalize()} {LOOK[style]} red fuel pump (petrol / gas pump), side view: "
                             "grey plinth, white header sign with a red fuel drop, price display, nozzle hung in "
                             "its holster with a black hose looping down; states idle / pumping (the nozzle swings "
                             "out on its hose and the display lights up with digits). Station scenery: no default "
                             "motion.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "fuel_pump"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"fuel_pump-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
