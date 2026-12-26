#!/usr/bin/env python3
"""watch (wristwatch) in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, pivot at the case centre: strap + case + dial, standing on the strap end on y 0),
  hour / minute (the hands, pivots at the centre pin), the same in every style;
- ``PROPS``: proportions per style (case radius, strap width / length, hand lengths);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the time states (hands turn about the centre pin) + strap colour
  variants + how it is worn (on the wrist).

    python scripts/dev/assets/items/watch.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/watch.py --style simple --save

Styles differ by shape language: rounded = a soft round case on a fat pill strap, dot marks, fat soft hands, a
lower-right shade crescent on the case, no gloss; simple = a 14-facet case and dial, a straight-sided strap, block
marks, sharp hands, one straight-chord shade; professional = a real-ratio case with lugs and a bezel, a tapered
strap with holes and a keeper, twelve fine ticks, slim hands, hard shade + white gloss streak on the glass.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, even, fillet, thick  # noqa: E402

META = dict(id="watch", name="watch", emoji="231A", group="travel_places", subgroup="time",
            tags=["watch", "wristwatch", "time", "clock", "wrist", "hour", "minute", "accessory"], kind="object",
            template="object_rigid", drawn="side", main="strap", tier=1, aliases=["wristwatch", "wrist watch"])

SKELETON = {"body": (None, 0, "body"), "hour": ("body", 2, None), "minute": ("body", 3, None)}

PROPS = {
    "rounded": {"R": 44, "dr": 0.74, "sw": 54, "sl": 34, "hl": 0.52, "ml": 0.78, "hw": 4.6, "mw": 3.9,
                "size": {"h": 9.0, "w": 5.4}},
    "simple": {"R": 42, "dr": 0.76, "sw": 50, "sl": 36, "hl": 0.52, "ml": 0.8, "hw": 4.4, "mw": 3.6, "n": 14,
               "size": {"h": 9.0, "w": 5.2}},
    "professional": {"R": 40, "dr": 0.8, "sw": 44, "sl": 40, "hl": 0.55, "ml": 0.84, "hw": 2.6, "mw": 2.0,
                     "size": {"h": 9.0, "w": 4.6}},
}
HOUR0, MIN0 = 305.0, 60.0


def joints(P):
    cy = -(P["sl"] + P["R"])
    return {"body": (0, cy), "hour": (0, cy), "minute": (0, cy)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def ngon(cx, cy, rr, n, rot=-90.0):
    return [(cx + rr * math.cos(math.radians(rot + 360.0 * i / n)), cy + rr * math.sin(math.radians(rot + 360.0 * i / n)))
            for i in range(n)]


def at(cy, deg, d):
    """Point d from the dial centre at clock angle deg (0 = 12, clockwise)."""
    t = math.radians(deg)
    return d * math.sin(t), cy - d * math.cos(t)


def hand_pts(cy, deg, length, hw, tail=0.18, tip=0.35):
    """A hand from a short tail through the pin to a pointed tip, turned to clock angle deg."""
    t = math.radians(deg)
    ux, uy = math.sin(t), -math.cos(t)
    px, py = -uy, ux
    pts = [(-tail * length, -hw * 0.8), ((1 - tip) * length, -hw), (length, 0.0), ((1 - tip) * length, hw),
           (-tail * length, hw * 0.8)]
    return [(a * ux + b * px, cy + a * uy + b * py) for a, b in pts]


def chord(R, cy):
    """The simple style's shade line: lower left -> upper right, a quarter radius below right of the centre."""
    o = 0.34 * R
    return (o - 2 * R, cy + o + 2 * R), (o + 2 * R, cy + o - 2 * R)


def draw_rounded(r, J, P):
    R, sw, sl = P["R"], P["sw"], P["sl"]
    cy, rd = J["body"][1], R * P["dr"]
    part(r, J, "body")
    top, h = cy - R - sl, 2 * (R + sl)
    r.rrect(-sw / 2, top, sw, h, sw * 0.42, "$strap")
    r.rrect(R - 6, cy - 9, 15, 18, 6, "$case")
    r.circle(0, cy, R, "$case")
    r.poly(crescent(0, cy, R - 3, R - 3, -25, 115, R - rd - 4), "$case.shade", smooth=True, stroke="none")
    r.circle(0, cy, rd, "$dial", stroke="none")
    for a in (0, 90, 180, 270):
        x, y = at(cy, a, rd * 0.76)
        r.circle(x, y, 4.4, "$mark", stroke="none")
    for sgn in (-1, 1):
        y0 = cy + sgn * (R + 2)
        y1 = cy + sgn * (R + sl - 10)
        r.rrect(sw / 2 - 13, min(y0, y1), 9, abs(y1 - y0), 4.5, "$strap.shade", stroke="none")
    part(r, J, "hour")
    r.poly(even(fillet(hand_pts(cy, HOUR0, rd * P["hl"], P["hw"]), [2, 3, 3, 3, 2]), 2), "$hands", smooth=True,
           stroke="none")
    part(r, J, "minute")
    r.poly(even(fillet(hand_pts(cy, MIN0, rd * P["ml"], P["mw"]), [2, 3, 3, 3, 2]), 2), "$hands", smooth=True,
           stroke="none")
    r.circle(0, cy, 5.5, "$hands", stroke="none")


def draw_simple(r, J, P):
    R, sw, sl, n = P["R"], P["sw"], P["sl"], P["n"]
    cy, rd = J["body"][1], R * P["dr"]
    a, b = chord(R, cy)
    part(r, J, "body")
    top, bot = cy - R - sl, cy + R + sl
    strap = [(-sw / 2 + 3, top), (sw / 2 - 3, top), (sw / 2, cy), (sw / 2 - 3, bot), (-sw / 2 + 3, bot), (-sw / 2, cy)]
    r.poly(fillet(strap, [5, 5, 0, 5, 5, 0]), "$strap")
    r.rect(R - 6, cy - 8, 14, 16, "$case", r=2)
    case = ngon(0, cy, R, n)
    r.poly(case, "$case")
    for pts, slot in ((case, "$case.shade"),):
        _lit, dark = chord_split(pts, a, b, least=6)
        if dark:
            r.poly(dark, slot, stroke="none")
    for sgn in (-1, 1):
        y0, y1 = cy + sgn * (R - 4), cy + sgn * (R + sl)
        r.poly([(sw / 2 - 14, y0), (sw / 2 - 0.5 - 3 * (R - 4) / (R + sl), y0), (sw / 2 - 3.5, y1 - sgn * 4),
                (sw / 2 - 14, y1 - sgn * 4)], "$strap.shade", stroke="none")
    dial = ngon(0, cy, rd, n)
    r.poly(dial, "$dial", stroke="none")
    _lit, dark = chord_split(dial, a, b, least=6)
    if dark:
        r.poly(dark, "$dial.shade", stroke="none")
    for ang in range(0, 360, 90):
        t = math.radians(ang)
        ux, uy = math.sin(t), -math.cos(t)
        px, py = -uy, ux
        o, i, w = rd * 0.9, rd * 0.66, 3.2
        r.poly([(o * ux + w * px, cy + o * uy + w * py), (i * ux + w * px, cy + i * uy + w * py),
                (i * ux - w * px, cy + i * uy - w * py), (o * ux - w * px, cy + o * uy - w * py)], "$mark",
               stroke="none")
    part(r, J, "hour")
    r.poly(hand_pts(cy, HOUR0, rd * P["hl"], P["hw"]), "$hands", stroke="none")
    part(r, J, "minute")
    r.poly(hand_pts(cy, MIN0, rd * P["ml"], P["mw"]), "$hands", stroke="none")
    r.poly(ngon(0, cy, 5, 6), "$hands", stroke="none")


def draw_professional(r, J, P):
    R, sw, sl = P["R"], P["sw"], P["sl"]
    cy, rd = J["body"][1], R * P["dr"]
    part(r, J, "body")
    top, bot = cy - R - sl, cy + R + sl
    nar = sw * 0.42
    strap = [(-nar, top), (nar, top), (sw / 2, cy - R * 0.55), (sw / 2, cy + R * 0.55), (nar, bot), (-nar, bot),
             (-sw / 2, cy + R * 0.55), (-sw / 2, cy - R * 0.55)]
    r.poly(fillet(strap, [6, 6, 0, 0, 6, 6, 0, 0]), "$strap")
    r.poly(fillet([(nar, top + 3), (nar, bot - 3), (nar - 6, bot - 3), (nar - 6, top + 3)], 2), "$strap.shade",
           stroke="none")
    for y in (cy + R + 20, cy + R + 30):
        r.ellipse(-2, y, 2.4, 2.4, "$strap.shade", stroke="none")
    r.rect(-sw * 0.46, cy - R - 13, sw * 0.92, 6, "$keeper", r=1.5)
    lug = [(-sw / 2 - 2, cy - R * 0.92), (sw / 2 + 2, cy - R * 0.92), (sw / 2 + 2, cy + R * 0.92),
           (-sw / 2 - 2, cy + R * 0.92)]
    r.poly(fillet(lug, 3), "$case")
    r.rect(R - 3, cy - 6, 9, 12, "$case", r=2)
    r.circle(0, cy, R, "$case")
    r.poly(crescent(0, cy, R - 1, R - 1, -30, 120, 5), "$case.shade", smooth=True, stroke="none")
    r.circle(0, cy, rd + 2.5, "$bezel")
    r.circle(0, cy, rd, "$dial")
    r.poly(crescent(0, cy, rd - 1, rd - 1, -20, 110, 4), "$dial.shade", smooth=True, stroke="none")
    for k in range(12):
        o, i = rd - 2.5, rd - (8 if k % 3 == 0 else 5)
        r.poly(thick([at(cy, 30 * k, o), at(cy, 30 * k, i)], 2.4 if k % 3 == 0 else 1.6, cap="butt"),
               "$mark", stroke="none")
    r.ellipse(-rd * 0.5, cy - rd * 0.5, 3.2, 11, "#ffffff", rotate=45, stroke="none")
    part(r, J, "hour")
    r.poly(hand_pts(cy, HOUR0, rd * P["hl"], P["hw"]), "$hands", stroke="none")
    part(r, J, "minute")
    r.poly(hand_pts(cy, MIN0, rd * P["ml"], P["mw"]), "$hands", stroke="none")
    r.circle(0, cy, 3.2, "$hands", stroke="none")


COLOURS = {
    "rounded": {"strap": "#3d8bff", "case": "#b8c4d2", "dial": "#ffffff", "mark": "#4a4f5a", "hands": "#4a4f5a",
                "line": "#143468"},
    "simple": {"strap": "#3d8bff", "case": "#b8c4d2", "dial": "#ffffff", "mark": "#4a4f5a", "hands": "#4a4f5a",
               "line": "#24518f"},
    "professional": {"strap": "#3a7cc4", "keeper": "#3a7cc4", "case": "#c4cad1", "bezel": "#a4abb4",
                     "dial": "#fbfaf6", "mark": "#262b33", "hands": "#2f3540", "line": "#1a3858"},
}
VARIANTS = {
    "brown": {"rounded": {"strap": "#c98a4b", "line": "#4a2c10"},
              "simple": {"strap": "#c98a4b", "line": "#7a5228"},
              "professional": {"strap": "#975f3c", "keeper": "#975f3c", "line": "#3e2718"}},
    "black": {"rounded": {"strap": "#5d6470", "line": "#2f3a48"},
              "simple": {"strap": "#5d6470", "line": "#3a414c"},
              "professional": {"strap": "#4a5260", "keeper": "#4a5260", "line": "#2f3a48"}},
}
TIMES = {"ten_past_ten": (HOUR0, MIN0), "noon": (0.0, 0.0), "three": (90.0, 0.0), "half_past_six": (195.0, 180.0),
         "quarter_to_nine": (262.5, 270.0)}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft round silver case on a fat blue pill strap, dot marks and fat soft hands",
        "simple": "faceted silver case and dial on a straight-sided blue strap, block marks and sharp hands",
        "professional": "silver case with lugs and a bezel, a tapered blue strap with holes and a keeper, twelve "
                        "fine ticks, slim hands and a glass gloss"}


def turn(deg):
    """Shortest turn from the drawn angle (degrees)."""
    return (deg + 180.0) % 360.0 - 180.0


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Watch", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    for name, (h, m) in TIMES.items():
        r.state(name, {"hour": {"rotate": round(turn(h - HOUR0), 1)}, "minute": {"rotate": round(turn(m - MIN0), 1)}})
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    r.ground()
    jx, jy = next(q for q in r.data["parts"] if q["id"] == "body")["joint"]
    r.wear("hand_r", "joint", fit={"rounded": 0.95}.get(style, 1.15), fit_to="arm_lower_r", spot=(jx, jy))
    r.data["description"] = (
        f"{style.capitalize()} wristwatch, dial face on with the strap above and below: {LOOK[style]}. The hour and "
        "minute hands are parts turning about the centre pin: time states ten_past_ten (as drawn) / noon / three / "
        "half_past_six / quarter_to_nine (a state change sweeps the hands); colour variants brown / black strap. "
        + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "watch"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"watch-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
