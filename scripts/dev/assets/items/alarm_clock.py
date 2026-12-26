#!/usr/bin/env python3
""""alarm clock" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the base: the case standing on its legs), legs, bells (the twin bells on
  top), hammer (std prop, pivot at its root on the case top: the shake clip rattles it between the bells), the
  hour and minute hands (pivots at the dial centre), the same in every style;
- ``PROPS``: proportions per style (case radius, dial inset, bell size / spread, leg splay, hand lengths);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded soft toy blobs, simple faceted cut card with
  chord shades, professional real-ratio contours with a bezel, shade and gloss);
- ``build(style)``: skeleton + drawing + metadata + the view + states (ten_past_ten = the drawn rest time,
  seven = 7:00, the alarm time: both hands turn forward about the centre).

    python scripts/dev/assets/items/alarm_clock.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/alarm_clock.py --style simple --save

Drawn side (template): the classic twin-bell clock face-on, the face it is known by. Rig coords: y down, ground
at y 0, x 0 under the centre; light from the top left. The shake motion (items row) rings it.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, even, fillet  # noqa: E402

META = dict(id="alarm_clock", name="alarm clock", emoji="23F0", group="travel_places", subgroup="time",
            tags=["alarm clock", "clock", "alarm", "time", "wake up", "morning", "ring", "bell", "twin bell"],
            kind="object", template="object_rigid", size_cm={"h": 17, "w": 14}, drawn="side", main="case",
            tier=1, aliases=["alarm", "clock", "wake-up clock", "twin bell clock"])

SKELETON = {"body": (None, 0, "body"), "legs": ("body", -2, None), "bells": ("body", -1, None),
            "hammer": ("body", -3, "prop"), "hand_hour": ("body", 2, None), "hand_minute": ("body", 3, None)}

PROPS = {
    "rounded": {"R": 56, "leg": 16, "dial": 41, "bell": 21, "ba": 42, "hh": 0.52, "hm": 0.78, "hw": 5.0},
    "simple": {"R": 54, "leg": 16, "dial": 41, "bell": 21, "ba": 42, "hh": 0.55, "hm": 0.8, "hw": 4.6},
    "professional": {"R": 52, "leg": 15, "dial": 42, "bell": 21, "ba": 44, "hh": 0.55, "hm": 0.82, "hw": 3.4},
}
TIME = (10, 10)


def hand_angles(h, m):
    """Clockwise degrees from 12 for the hour and minute hands."""
    return (h % 12) * 30 + m * 0.5, m * 6.0


def joints(P):
    cy = -(P["leg"] + P["R"])
    top = cy - P["R"]
    return {"body": (0.0, 0.0), "legs": (0.0, cy + P["R"] * 0.7), "bells": (0.0, top),
            "hammer": (0.0, top + 6), "hand_hour": (0.0, cy), "hand_minute": (0.0, cy), "centre": (0.0, cy)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def rot(pts, c, deg):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return [(c[0] + (x - c[0]) * ca - (y - c[1]) * sa, c[1] + (x - c[0]) * sa + (y - c[1]) * ca) for x, y in pts]


def ngon(cx, cy, rx, ry, n, rot0=0.0):
    return [(cx + rx * math.cos(math.radians(rot0 + 360.0 * i / n)), cy + ry * math.sin(math.radians(rot0 + 360.0 * i / n)))
            for i in range(n)]


def at_angle(c, rr, deg):
    """Point at clockwise ``deg`` from 12 o'clock, ``rr`` from ``c``."""
    a = math.radians(deg)
    return c[0] + rr * math.sin(a), c[1] - rr * math.cos(a)


def hand_shape(c, length, w, tail, deg, tip=0.0):
    """A hand pointing up from the centre (tapered quad, a short tail behind the pivot), turned to ``deg``."""
    x, y = c
    pts = [(x - w, y + tail), (x - w * 0.8, y - length * 0.75), (x - tip, y - length), (x + tip, y - length),
           (x + w * 0.8, y - length * 0.75), (x + w, y + tail)]
    if tip == 0.0:
        pts = pts[:2] + [(x, y - length)] + pts[4:]
    return rot(pts, c, deg)


def bell_centres(J, P):
    c = J["centre"]
    return [at_angle(c, P["R"] + P["bell"] * 0.35, s * P["ba"]) for s in (-1, 1)]


def draw_rounded(r, J, P):
    c, R = J["centre"], P["R"]
    part(r, J, "body")
    r.circle(c[0], c[1], R, "$case")
    r.poly(crescent(c[0], c[1], R - 4, R - 4, -20, 110, 10), "$case.shade", smooth=True, stroke="none")
    d = P["dial"]
    r.circle(c[0], c[1], d, "$dial", stroke="none")
    for k in range(4):
        x, y = at_angle(c, d - 9, k * 90)
        r.circle(x, y, 4.2, "$mark", stroke="none")
    part(r, J, "legs")
    for s in (-1, 1):
        x0, y0 = at_angle(c, R * 0.82, s * 145)
        r.capsule((x0, y0), (s * R * 0.72, -6), 7.5, fill="$metal")
        r.ellipse(s * R * 0.76, -7, 12, 7, "$metal")
    part(r, J, "bells")
    for (bx, by), s in zip(bell_centres(J, P), (-1, 1)):
        b = P["bell"]
        arc = [(bx + b * math.cos(math.radians(a)), by + 6 - b * 1.15 * math.sin(math.radians(a)))
               for a in range(0, 181, 10)]
        dome = rot([(bx + b * 0.9, by + 12)] + arc + [(bx - b * 0.9, by + 12)],
                   (bx, by), s * P["ba"])
        r.poly(even(fillet(dome, 4), 3), "$metal", smooth=True)
    part(r, J, "hammer")
    top = J["bells"][1]
    r.capsule((0, top + 8), (0, top - 14), 4.5, fill="$metal")
    r.circle(0, top - 19, 8, "$metal")
    hh, hm = hand_angles(*TIME)
    part(r, J, "hand_hour")
    r.poly(even(fillet(hand_shape(c, d * P["hh"], P["hw"], 6, hh), 2.4), 2), "$hands", smooth=True, stroke="none")
    part(r, J, "hand_minute")
    r.poly(even(fillet(hand_shape(c, d * P["hm"], P["hw"] * 0.8, 6, hm), 2.0), 2), "$hands", smooth=True,
           stroke="none")
    r.circle(c[0], c[1], 6, "$hands", stroke="none")


def draw_simple(r, J, P):
    c, R = J["centre"], P["R"]
    part(r, J, "body")
    case = ngon(c[0], c[1], R, R, 14, -90 + 360 / 28)
    r.poly(fillet(case, 2), "$case")
    a, b = (c[0] - R * 0.55, c[1] + R + 4), (c[0] + R + 4, c[1] - R * 0.5)
    _lit, dark = chord_split(case, a, b, least=6)
    if dark:
        r.poly(dark, "$case.shade", stroke="none")
    d = P["dial"]
    dial = ngon(c[0], c[1], d, d, 12, -90 + 15)
    r.poly(dial, "$dial", stroke="none")
    _dl, dd = chord_split(dial, (c[0] + d * 0.05, c[1] + d + 3), (c[0] + d + 3, c[1] + d * 0.05), least=6)
    if dd:
        r.poly(dd, "$dial.shade", stroke="none")
    for k in range(4):
        pts = [(c[0] - 2.8, c[1] - d + 4), (c[0] + 2.8, c[1] - d + 4), (c[0] + 2.8, c[1] - d + 13),
               (c[0] - 2.8, c[1] - d + 13)]
        r.poly(rot(pts, c, k * 90), "$mark", stroke="none")
    part(r, J, "legs")
    for s in (-1, 1):
        x0, y0 = at_angle(c, R * 0.8, s * 148)
        fx = s * R * 0.74
        leg = [(x0 - 6, y0), (x0 + 6, y0), (fx + 9, 0), (fx - 9, 0)]
        r.poly(fillet(leg, [1, 1, 2, 2]), "$metal")
    part(r, J, "bells")
    for (bx, by), s in zip(bell_centres(J, P), (-1, 1)):
        b = P["bell"]
        dome = [(bx - b * 0.9, by + 12), (bx - b, by + 5), (bx - b * 0.82, by - b * 0.65),
                (bx - b * 0.35, by - b * 1.08), (bx + b * 0.35, by - b * 1.08), (bx + b * 0.82, by - b * 0.65),
                (bx + b, by + 5), (bx + b * 0.9, by + 12)]
        dome = rot(dome, (bx, by), s * P["ba"])
        r.poly(fillet(dome, 1.5), "$metal")
        _bl, bd = chord_split(dome, (bx - b * 0.2, by + b + 4), (bx + b + 4, by - b * 0.3), least=5)
        if bd:
            r.poly(bd, "$metal.shade", stroke="none")
    part(r, J, "hammer")
    top = J["bells"][1]
    r.poly([(-3.5, top + 8), (3.5, top + 8), (3.5, top - 12), (-3.5, top - 12)], "$metal")
    r.poly(fillet([(-8, top - 25), (8, top - 25), (8, top - 11), (-8, top - 11)], 2), "$metal")
    hh, hm = hand_angles(*TIME)
    part(r, J, "hand_hour")
    r.poly(hand_shape(c, d * P["hh"], P["hw"], 6, hh, tip=1.2), "$hands", stroke="none")
    part(r, J, "hand_minute")
    r.poly(hand_shape(c, d * P["hm"], P["hw"] * 0.8, 6, hm, tip=1.0), "$hands", stroke="none")
    r.poly(ngon(c[0], c[1], 6, 6, 8, 22.5), "$hands", stroke="none")


def draw_professional(r, J, P):
    c, R = J["centre"], P["R"]
    part(r, J, "body")
    r.circle(c[0], c[1], R, "$case")
    r.poly(crescent(c[0], c[1], R - 2, R - 2, -25, 115, 7), "$case.shade", smooth=True, stroke="none")
    r.poly([at_angle(c, R - 4, a) for a in range(292, 342, 5)] + [at_angle(c, R - 8.5, a) for a in range(337, 296, -5)],
           "#ffffff", smooth=True, stroke="none")
    bz = P["dial"] + 5
    r.circle(c[0], c[1], bz, "$metal")
    r.poly(crescent(c[0], c[1], bz - 1, bz - 1, 200, 330, 3), "$metal.shade", smooth=True, stroke="none")
    d = P["dial"]
    r.circle(c[0], c[1], d, "$dial")
    r.poly(crescent(c[0], c[1], d - 1, d - 1, 200, 330, 4), "$dial.shade", smooth=True, stroke="none")
    for k in range(12):
        ln, w = (9, 2.2) if k % 3 == 0 else (5, 1.4)
        pts = [(c[0] - w, c[1] - d + 3.5), (c[0] + w, c[1] - d + 3.5), (c[0] + w, c[1] - d + 3.5 + ln),
               (c[0] - w, c[1] - d + 3.5 + ln)]
        r.poly(rot(pts, c, k * 30), "$mark", stroke="none")
    part(r, J, "legs")
    for s in (-1, 1):
        x0, y0 = at_angle(c, R * 0.82, s * 150)
        fx = s * R * 0.78
        r.poly([(x0 - 4, y0), (x0 + 4, y0), (fx + 4.5, -4), (fx + 7, 0), (fx - 7, 0), (fx - 4.5, -4)], "$metal")
    part(r, J, "bells")
    for (bx, by), s in zip(bell_centres(J, P), (-1, 1)):
        b = P["bell"]
        arc = [(bx + b * math.cos(math.radians(a)), by + 4 - b * 0.95 * math.sin(math.radians(a)))
               for a in range(0, 181, 12)]
        dome = rot([(bx + b + 1.5, by + 7)] + arc + [(bx - b - 1.5, by + 7)], (bx, by), s * P["ba"])
        r.poly(dome, "$metal", smooth=True)
        g = rot([(bx - b * 0.62, by - 2), (bx - b * 0.45, by - b * 0.55), (bx - b * 0.15, by - b * 0.75),
                 (bx - b * 0.22, by - b * 0.6), (bx - b * 0.48, by - b * 0.3)], (bx, by), s * P["ba"])
        r.poly(g, "#ffffff", smooth=True, stroke="none")
        sh = rot([(bx + b * 0.55, by - b * 0.55), (bx + b * 0.92, by - 1), (bx + b, by + 5), (bx + b * 0.62, by + 5),
                  (bx + b * 0.68, by - 2)], (bx, by), s * P["ba"])
        r.poly(sh, "$metal.shade", smooth=True, stroke="none")
    part(r, J, "hammer")
    top = J["bells"][1]
    r.poly([(-2.2, top + 8), (2.2, top + 8), (2.2, top - 13), (-2.2, top - 13)], "$metal")
    r.ellipse(0, top - 17, 6.5, 5, "$metal")
    hh, hm = hand_angles(*TIME)
    part(r, J, "hand_hour")
    r.poly(hand_shape(c, d * P["hh"], P["hw"], 7, hh, tip=0.8), "$hands", stroke="none")
    part(r, J, "hand_minute")
    r.poly(hand_shape(c, d * P["hm"], P["hw"] * 0.75, 7, hm, tip=0.6), "$hands", stroke="none")
    r.circle(c[0], c[1], 4.2, "$metal", stroke="none")
    r.circle(c[0], c[1], 1.8, "$hands", stroke="none")


COLOURS = {
    "rounded": {"case": "#e8443a", "metal": "#b8c4d2", "dial": "#fff3dc", "mark": "#4a4f5a", "hands": "#4a4f5a",
                "line": "#5a1410"},
    "simple": {"case": "#e8443a", "metal": "#b8c4d2", "dial": "#fff3dc", "mark": "#4a4f5a", "hands": "#4a4f5a",
               "line": "#8c2a22"},
    "professional": {"case": "#c94a3f", "metal": "#c4cad1", "dial": "#fbf8f2", "mark": "#3a3f47",
                     "hands": "#2f343b", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a round red toy case, a cream dial with four dots, big round silver bells and oval feet",
        "simple": "a faceted red case with a straight-chord shade, a faceted dial with four hour bars and faceted "
                  "dome bells", "professional": "a red case with a silver bezel, a white dial with twelve marks, "
                  "domed bells with gloss and slim splayed legs"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Alarm clock", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    h0, m0 = hand_angles(*TIME)
    h7, m7 = hand_angles(7, 0)
    r.state("ten_past_ten", {"hand_hour": {"rotate": 0}, "hand_minute": {"rotate": 0}})
    r.state("seven", {"hand_hour": {"rotate": round((h7 - h0) % 360, 2)},
                      "hand_minute": {"rotate": round((m7 - m0) % 360, 2)}})
    r.data["description"] = (f"{style.capitalize()} classic twin-bell alarm clock seen face-on, standing on two "
                             f"legs: {LOOK[style]}; the hour and minute hands turn about the dial centre (states "
                             f"ten_past_ten = rest and seven = 7:00, the hands turning forward); shake rings it, the "
                             f"hammer rattling between the bells.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "alarm_clock"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"alarm_clock-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
